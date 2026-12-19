# AI Helpdesk Assistant dengan RAG dan Mini-Agent Router

Repositori ini berisi pengerjaan Individual Assignment **End-to-End RAG & AI Agent Development** pada program AI Engineering Bootcamp. Proyek ini membangun prototipe *backend* API bernama AI Helpdesk Assistant yang menggabungkan dua kemampuan dalam satu sistem. Kemampuan pertama adalah menjawab pertanyaan kebijakan perusahaan melalui *Retrieval-Augmented Generation* (RAG). Kemampuan kedua adalah mengecek status tiket helpdesk melalui *tool call* yang dipilih secara otomatis oleh sebuah *router* sederhana (mini-agent). Seluruh alur dibungkus dalam FastAPI, dikonfigurasi melalui *environment variables*, dan dijalankan di dalam *container* Docker.

## Daftar Isi

1. [Problem Statement](#1-problem-statement)
2. [Desain Workflow Aplikasi](#2-desain-workflow-aplikasi)
3. [Teknologi yang Digunakan](#3-teknologi-yang-digunakan)
4. [Struktur Proyek](#4-struktur-proyek)
5. [Implementasi Komponen](#5-implementasi-komponen)
6. [Menjalankan Aplikasi Secara Lokal (Tanpa Docker)](#6-menjalankan-aplikasi-secara-lokal-tanpa-docker)
7. [Menjalankan Aplikasi dengan Docker](#7-menjalankan-aplikasi-dengan-docker)
8. [Pengujian Endpoint](#8-pengujian-endpoint)
9. [Hasil Pengujian dan Observasi](#9-hasil-pengujian-dan-observasi)
10. [Keterbatasan Sistem](#10-keterbatasan-sistem)
11. [Keamanan Konfigurasi](#11-keamanan-konfigurasi)

---

## 1. Problem Statement

### 1.1 Latar Belakang

Tim People & IT Operations di sebuah perusahaan menerima ratusan pertanyaan berulang dari karyawan setiap hari. Sebagian besar pertanyaan tersebut menyangkut kebijakan umum, misalnya jatah cuti atau cara mereset *password* VPN. Sebagian lainnya merupakan permintaan spesifik yang memerlukan pengecekan data secara langsung, misalnya menanyakan status sebuah tiket. Kedua jenis permintaan ini selama ini ditangani secara manual sehingga menyita waktu tim.

### 1.2 Objective

Tujuan dari *use case* ini adalah membangun asisten AI internal yang mampu menangani kedua jenis permintaan tersebut secara otomatis melalui satu *endpoint* yang sama. Sistem harus dapat mengenali maksud (*intent*) pengguna, lalu memilih cara penanganan yang tepat. Pertanyaan kebijakan dijawab berdasarkan *knowledge base* resmi perusahaan, sedangkan permintaan status tiket dijawab berdasarkan data tiket yang akurat, bukan berdasarkan kemiripan makna. Prototipe ini juga harus dikemas dalam *container* Docker agar siap diserahkan kepada tim infrastruktur.

### 1.3 Jenis Permintaan Pengguna

| Jenis Permintaan | Intent | Komponen Penanganan | Contoh Query |
|---|---|---|---|
| Pertanyaan informasi atau kebijakan umum terkait HR dan IT | `faq` | RAG (FAISS dan Gemini) | "Berapa jatah cuti tahunan untuk karyawan tetap?" dan "Bagaimana cara reset password VPN?" |
| Permintaan pengecekan status tiket tertentu | `ticket_status` | *Tool call* `get_ticket_status` | "Apa status tiket TICKET-0005 saya?" dan "Tolong cek status tiket TICKET-0042" |

Selain kedua jenis tersebut, sistem juga menyediakan intent `unknown` untuk pesan yang berada di luar cakupan layanan, seperti pertanyaan pengetahuan umum atau sapaan tanpa permintaan. Pesan dengan intent ini ditolak secara sopan tanpa memanggil RAG maupun *tool*.

### 1.4 Batasan dan Asumsi

1. *Knowledge base* yang digunakan hanya berasal dari berkas `data/it_helpdesk_knowledge_base.csv` yang berisi 31 FAQ. Sistem tidak menjawab di luar informasi yang tercantum pada berkas tersebut.
2. Data tiket berasal dari berkas tiruan `data/mock_tickets.csv` yang berisi 15 tiket. Berkas ini dianggap mewakili basis data tiket perusahaan.
3. Nomor tiket mengikuti format `TICKET-XXXX` dengan empat digit angka. Penulisan lain seperti "ticket 42" atau "tiket nomor 11" dinormalkan ke format tersebut.
4. Sistem bersifat *stateless*. Setiap permintaan diproses secara mandiri tanpa mengingat percakapan sebelumnya.
5. Satu query dianggap hanya memiliki satu intent utama.
6. Belum ada mekanisme autentikasi pengguna. Siapa pun yang dapat mengakses API diasumsikan sebagai karyawan yang berwenang.
7. Bahasa yang digunakan pengguna dan sistem adalah Bahasa Indonesia.
8. Aplikasi hanya dijalankan secara lokal di dalam *container* dan tidak di-*deploy* ke layanan *cloud*.

---

## 2. Desain Workflow Aplikasi

### 2.1 Alur Sistem

Alur utama sistem dimulai dari query yang masuk, dilanjutkan dengan deteksi intent, kemudian diarahkan ke RAG atau *tool call*, dan diakhiri dengan *response* terstruktur.

```mermaid
flowchart TD
    A[Client mengirim POST /ask] --> B{Validasi query}
    B -- kosong atau tidak valid --> E1[HTTP 422<br/>status error]
    B -- valid --> C{Intent Detection}

    C -- "Tahap 1 Rule<br/>pola TICKET-XXXX ditemukan" --> T
    C -- "Tahap 2 LLM Gemini<br/>klasifikasi faq, ticket_status, unknown" --> D{Intent}
    C -. "Tahap 3 keyword baseline<br/>jika LLM gagal" .-> D

    D -- ticket_status --> T[Tool Call Path<br/>ekstraksi ticket_id lalu get_ticket_status]
    D -- faq --> R[RAG Path<br/>semantic search FAISS top-3]
    D -- unknown --> U[Pesan di luar cakupan]

    R --> P[Susun prompt<br/>Persona, Task, Context, Format]
    P --> L[Gemini menghasilkan jawaban]
    L -- gagal --> E2[HTTP 503<br/>status error]

    T --> O[Response JSON<br/>status, intent, data, metadata]
    L --> O
    U --> O
```



| Tahap | Proses |
|---|---|
| Intent Detection | Router menentukan apakah query membutuhkan informasi kebijakan (RAG), pengecekan tiket (*tool call*), atau berada di luar cakupan. |
| RAG Path | Query diubah menjadi *embedding*, dicari tiga FAQ yang paling mirip di indeks FAISS, lalu FAQ tersebut disisipkan sebagai konteks ke dalam *prompt* untuk Gemini. |
| Tool Call Path | Nomor tiket diekstrak dari query menggunakan *regular expression*, kemudian dicari secara *exact match* pada data tiket. |
| API Layer | FastAPI menerima permintaan, memanggil router, menangani kesalahan, dan mengembalikan *response* terstruktur. |
| Deployment | API key dibaca dari *environment variables* dan aplikasi dijalankan di dalam *container* Docker. |

### 2.2 Kriteria Pembeda Intent

Router menggunakan pendekatan *hybrid* bertingkat agar keputusan tetap cepat, akurat, dan tahan terhadap kegagalan LLM.

**Tahap 1 (aturan berbasis pola).** Apabila query mengandung pola nomor tiket seperti `TICKET-0042`, `ticket 42`, `tiket nomor 11`, atau `tiket #7`, intent langsung ditetapkan sebagai `ticket_status`. Nomor tiket merupakan penanda yang paling kuat bahwa pengguna meminta pengecekan data spesifik. Tahap ini tidak memerlukan pemanggilan LLM sehingga hasilnya instan dan deterministik.

**Tahap 2 (klasifikasi oleh LLM).** Apabila tidak ada nomor tiket, Gemini mengklasifikasikan query dengan *structured prompt* yang memuat definisi setiap kategori beserta contoh. Kriteria yang digunakan adalah sebagai berikut.

| Intent | Kriteria | Contoh |
|---|---|---|
| `faq` | Pengguna menanyakan informasi, prosedur, atau kebijakan yang berlaku umum bagi karyawan. Jawabannya sama untuk semua orang dan dapat ditemukan di *knowledge base*. | "Bagaimana cara mengajukan cuti?" |
| `ticket_status` | Pengguna meminta progres atau status sebuah tiket miliknya. Jawabannya bergantung pada data satu tiket tertentu, bukan pada kebijakan umum. | "Tiket saya yang kemarin sudah sampai mana ya?" |
| `unknown` | Pesan berada di luar ranah HR dan IT perusahaan, hanya berupa sapaan, atau terlalu ambigu untuk dipahami. | "Siapa pemenang Piala Dunia 2022?" |

**Tahap 3 (cadangan berbasis kata kunci).** Apabila LLM gagal merespons, router beralih ke pencocokan kata kunci sederhana. Query yang memuat kata "tiket" bersama kata seperti "status", "cek", atau "progres" diarahkan ke `ticket_status`. Query yang memuat kata kunci topik HR dan IT seperti "cuti", "password", atau "laptop" diarahkan ke `faq`. Selain itu, query dianggap `unknown`.

Jika intent `ticket_status` terdeteksi tetapi pengguna tidak menyebutkan nomor tiket, sistem tidak menebak nomor tersebut. Sistem mengembalikan status `need_clarification` dan meminta pengguna menyebutkan nomor tiketnya.

### 2.3 Format Response

Endpoint `/ask` selalu mengembalikan struktur JSON yang sama, termasuk ketika terjadi kesalahan.

```json
{
  "status": "success",
  "intent": "faq",
  "data": "Karyawan tetap mendapat jatah 12 hari cuti tahunan ...",
  "metadata": {
    "route": "rag",
    "router_method": "llm",
    "sources": [{"faq_id": 1, "question": "Berapa jatah cuti tahunan karyawan tetap?", "score": 0.8208}]
  }
}
```

| Field | Keterangan |
|---|---|
| `status` | Bernilai `success`, `not_found` (tiket tidak ditemukan), `need_clarification` (nomor tiket belum disebutkan), atau `error`. |
| `intent` | Bernilai `faq`, `ticket_status`, atau `unknown`. |
| `data` | Jawaban dalam bentuk kalimat yang siap ditampilkan kepada pengguna. |
| `metadata` | Informasi tambahan untuk keperluan observasi, seperti jalur yang dipilih, metode router, sumber FAQ beserta skor kemiripannya, atau detail tiket. |

---

## 3. Teknologi yang Digunakan

| Komponen | Teknologi |
|---|---|
| Bahasa pemrograman | Python 3.11 (di dalam *container*) |
| Kerangka kerja API | FastAPI dan Uvicorn |
| Validasi data | Pydantic |
| Pengolahan data | Pandas dan NumPy |
| *Vector store* | FAISS (`IndexFlatIP` dengan vektor ternormalisasi sehingga setara *cosine similarity*) |
| Model *embedding* | `gemini-embedding-001` dengan dimensi 768 |
| Model bahasa | `gemini-3.5-flash-lite` melalui library `google-genai` |
| Konfigurasi | `python-dotenv` dan *environment variables* |
| Kontainerisasi | Docker |


---

## 4. Struktur Proyek

```
it-helpdesk-assignment/
├── app/
│   ├── __init__.py
│   ├── main.py          # Entry point FastAPI, endpoint /ask dan /health, penanganan error
│   ├── router.py        # Intent detection, ekstraksi ticket_id, dan routing
│   ├── rag.py           # Embedding, indeks FAISS, semantic search, dan jawaban LLM
│   ├── tools.py         # Tool call pengecekan status tiket
│   └── llm.py           # Akses terpusat ke Gemini API (chat dan embedding)
├── data/
│   ├── it_helpdesk_knowledge_base.csv
│   └── mock_tickets.csv
├── docs/
│   ├── test_results.json          # Hasil lengkap pengujian pada aplikasi lokal
│   └── test_results_docker.json   # Hasil lengkap pengujian di dalam container
├── tests/
│   └── test_scenarios.py          # Skrip pengujian end-to-end endpoint /ask
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── requirements.txt
└── README.md
```

Berkas `app/llm.py` ditambahkan di luar struktur *starter repository*. Berkas ini menjadi satu-satunya tempat pembuatan *client* Gemini sehingga konfigurasi model, batas waktu, dan mekanisme percobaan ulang cukup diatur di satu lokasi.

---

## 5. Implementasi Komponen

### 5.1 RAG System (`app/rag.py`)

1. **Memuat data.** Berkas CSV *knowledge base* dibaca menggunakan Pandas.
2. **Menyusun unit yang dapat dicari.** Setiap baris FAQ digabungkan menjadi satu teks yang berisi kategori, pertanyaan, dan jawaban. Penggabungan ini membuat *embedding* menangkap makna pertanyaan sekaligus isi jawabannya.
3. **Membuat embedding.** Seluruh 31 dokumen dikirim dalam satu panggilan API dengan `task_type` bernilai `RETRIEVAL_DOCUMENT`. Query pengguna menggunakan `RETRIEVAL_QUERY` agar keduanya dioptimalkan untuk proses pencarian.
4. **Menyimpan ke FAISS.** Vektor dinormalisasi lalu disimpan di `IndexFlatIP`. Indeks dibangun satu kali saat aplikasi mulai berjalan melalui mekanisme *lifespan* FastAPI, bukan pada setiap permintaan. Apabila pembangunan indeks gagal saat *startup*, indeks akan dicoba dibangun ulang pada permintaan FAQ berikutnya.
5. **Semantic search.** Fungsi `semantic_search()` mengembalikan tiga FAQ teratas beserta skor kemiripannya.
6. **Menyusun prompt dan memanggil LLM.** Fungsi `build_prompt()` menyusun *prompt* dengan struktur **Persona** (asisten helpdesk internal yang sopan), **Task** (menjawab hanya berdasarkan konteks dan mengakui jika informasi tidak tersedia), **Context** (tiga FAQ hasil pencarian), dan **Format** (jawaban singkat satu sampai tiga kalimat). Fungsi `answer_from_knowledge_base()` menjalankan seluruh alur tersebut.

### 5.2 Tool Call (`app/tools.py`)

Fungsi `get_ticket_status()` mencari tiket secara *exact match* berdasarkan `ticket_id`. Pencarian semantik tidak digunakan karena nomor tiket merupakan pengenal yang harus cocok persis. Data tiket dimuat sekali lalu disimpan di *cache* memori. Fungsi ini tidak pernah melempar *exception* kepada pemanggilnya. Apabila nomor tiket tidak ditemukan, tidak disebutkan, atau berkas data gagal dibaca, fungsi tetap mengembalikan pesan yang informatif sehingga aplikasi tidak berhenti.

### 5.3 Router (`app/router.py`)

Fungsi `detect_intent()` menerapkan tiga tahap deteksi intent yang dijelaskan pada bagian 2.2. Fungsi `extract_ticket_id()` mengekstrak nomor tiket menggunakan *regular expression* yang toleran terhadap variasi penulisan, kemudian menormalkannya ke format `TICKET-XXXX`. Fungsi `handle_query()` menjalankan deteksi intent dan meneruskan query ke RAG, *tool call*, atau pesan penolakan sesuai hasilnya.

### 5.4 Backend API (`app/main.py`)

| Endpoint | Metode | Fungsi |
|---|---|---|
| `/ask` | POST | Menerima `{"query": "..."}` dan mengembalikan *response* terstruktur. |
| `/health` | GET | Memeriksa kondisi layanan, kesiapan indeks FAISS, dan model yang digunakan. |
| `/docs` | GET | Dokumentasi interaktif Swagger UI bawaan FastAPI. |

Penanganan kesalahan yang diterapkan pada API dirangkum dalam tabel berikut.

| Kondisi | Kode HTTP | Response |
|---|---|---|
| Body tidak valid atau field `query` tidak ada | 422 | `status` bernilai `error` dengan petunjuk format request |
| Query kosong atau hanya berisi spasi | 422 | `status` bernilai `error` dengan pesan "Query tidak boleh kosong." |
| Intent tidak dikenali (di luar cakupan) | 200 | `status` bernilai `error` dan `intent` bernilai `unknown` dengan penjelasan cakupan layanan |
| LLM atau *embedding* gagal merespons | 503 | `status` bernilai `error` dengan pesan bahwa layanan AI sedang tidak tersedia |
| LLM gagal saat deteksi intent | 200 | Router beralih ke *keyword baseline* sehingga permintaan tetap diproses |
| Kesalahan lain yang tidak terduga | 500 | `status` bernilai `error` dengan pesan kesalahan internal |

Setiap panggilan ke Gemini dibatasi waktu 30 detik dan dicoba ulang otomatis hingga tiga kali apabila server mengembalikan kode 429, 500, atau 503.

---

## 6. Menjalankan Aplikasi Secara Lokal (Tanpa Docker)

Prasyarat yang dibutuhkan adalah Python 3.11 atau yang lebih baru serta API key Gemini dari [Google AI Studio](https://aistudio.google.com/apikey).

**Langkah 1.** Buat dan aktifkan *virtual environment*, kemudian pasang seluruh dependensi.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Pengguna macOS atau Linux dapat mengaktifkan *virtual environment* dengan perintah `source .venv/bin/activate`.

**Langkah 2.** Salin berkas `.env.example` menjadi `.env`, lalu isi `GEMINI_API_KEY` dengan API key milik Anda sendiri. Berkas `.env` tidak boleh di-*commit* ke repositori.

```powershell
Copy-Item .env.example .env
```

**Langkah 3.** Jalankan server.

```powershell
uvicorn app.main:app --reload --port 8000
```

API dapat diakses melalui `http://127.0.0.1:8000` dan dokumentasi interaktifnya tersedia di `http://127.0.0.1:8000/docs`. Log akan menampilkan pesan `Index FAISS siap: 31 dokumen, dimensi 768` apabila indeks berhasil dibangun.

---

## 7. Menjalankan Aplikasi dengan Docker

Dockerfile disusun mengikuti pola yang dipelajari pada Sesi 14.2, yaitu `FROM`, `WORKDIR`, `COPY requirements.txt`, `RUN pip install`, `COPY` kode aplikasi, `EXPOSE`, dan `CMD`. Berkas `requirements.txt` disalin dan dipasang lebih dahulu sebelum kode aplikasi agar lapisan dependensi dapat memanfaatkan *cache* Docker. Dengan demikian, *build* ulang setelah perubahan kode menjadi jauh lebih cepat.

Berkas `.dockerignore` mencegah `.env`, *virtual environment*, dan berkas yang tidak dibutuhkan ikut masuk ke dalam *image*. Berbeda dengan contoh pada materi Sesi 14, folder `data/` sengaja tidak dikecualikan karena *knowledge base* dan data tiket dibutuhkan aplikasi saat berjalan.

**Langkah 1.** Pastikan Docker Desktop sudah aktif.

```powershell
docker --version
```

**Langkah 2.** Bangun *image* dari Dockerfile.

```powershell
docker build -t it-helpdesk-assistant .
```

**Langkah 3.** Jalankan *container* dengan memetakan port 8000 dan menyuntikkan API key dari berkas `.env` pada saat *runtime*.

```powershell
docker run -d --name helpdesk -p 8000:8000 --env-file .env it-helpdesk-assistant
```

**Langkah 4.** Periksa apakah layanan sudah siap diakses dari luar *container*.

```powershell
curl.exe http://127.0.0.1:8000/health
```

Response yang diharapkan memuat `"index_ready": true`. Log *container* dapat dilihat dengan perintah `docker logs helpdesk`, sedangkan *container* dapat dihentikan dan dihapus dengan perintah `docker rm -f helpdesk`.

API key tidak pernah ditanam di dalam *image*. Hal ini telah diverifikasi dengan memeriksa isi direktori `/app` di dalam *container* yang hanya berisi folder `app`, folder `data`, dan berkas `requirements.txt`.

---

## 8. Pengujian Endpoint

### 8.1 Pengujian Manual

Pengujian manual dapat dilakukan melalui Swagger UI di `http://127.0.0.1:8000/docs`, Postman, atau `curl`. Contoh permintaan menggunakan `curl` di PowerShell adalah sebagai berikut.

```powershell
curl.exe -X POST http://127.0.0.1:8000/ask -H "Content-Type: application/json" -d '{\"query\": \"Berapa jatah cuti tahunan saya?\"}'
```

Pada terminal macOS atau Linux, gunakan perintah berikut.

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"query": "Berapa jatah cuti tahunan saya?"}'
```

### 8.2 Pengujian Otomatis

Skrip `tests/test_scenarios.py` mengirimkan seluruh skenario uji ke endpoint `/ask`, membandingkan intent yang dihasilkan dengan intent yang diharapkan, dan menyimpan hasil lengkapnya ke berkas JSON. Skrip ini hanya menggunakan library standar Python sehingga dapat dijalankan terhadap aplikasi lokal maupun *container*.

Perintah untuk menguji aplikasi lokal adalah sebagai berikut.

```powershell
python tests/test_scenarios.py --base-url http://127.0.0.1:8000 --out docs/test_results.json
```

Perintah untuk menguji aplikasi di dalam *container* adalah sebagai berikut.

```powershell
python tests/test_scenarios.py --base-url http://127.0.0.1:8000 --out docs/test_results_docker.json
```

Apabila aplikasi lokal dan *container* dijalankan bersamaan, petakan *container* ke port lain, misalnya `-p 8010:8000`, lalu sesuaikan nilai `--base-url`.

### 8.3 Pengujian API Key Tidak Valid

Penanganan kegagalan LLM diuji dengan menjalankan *container* terpisah yang nilai `GEMINI_API_KEY`-nya ditimpa dengan nilai yang tidak valid. Berkas `.env` tidak perlu diubah.

```powershell
docker run -d --name helpdesk-badkey -p 8011:8000 --env-file .env -e GEMINI_API_KEY=invalid-key-for-test it-helpdesk-assistant
```

---

## 9. Hasil Pengujian dan Observasi

Pengujian dilakukan dengan menjalankan skrip `tests/test_scenarios.py` terhadap endpoint `/ask` menggunakan model `gemini-3.5-flash-lite` dan `gemini-embedding-001`. Sembilan skenario yang sama dijalankan pada dua lingkungan, yaitu aplikasi lokal dan *container* Docker. Intent, status, kode HTTP, dan metode router yang dihasilkan identik pada kedua lingkungan. Hasil lengkap setiap *response* tersimpan di [docs/test_results.json](docs/test_results.json) untuk aplikasi lokal dan [docs/test_results_docker.json](docs/test_results_docker.json) untuk *container*. Kolom waktu menunjukkan durasi satu kali permintaan yang diukur dari sisi klien.

### 9.1 Lima Skenario Utama

| No | Kategori Uji | Query | Intent Diharapkan | Intent Hasil | Status | Metode Router | Waktu (Lokal) | Waktu (Docker) |
|---|---|---|---|---|---|---|---|---|
| S1 | RAG (kebijakan cuti) | Berapa jatah cuti tahunan untuk karyawan tetap? | `faq` | `faq` | `success` | LLM | 5,00 detik | 3,20 detik |
| S2 | RAG (reset password VPN) | Bagaimana cara reset password VPN kalau akun saya terkunci? | `faq` | `faq` | `success` | LLM | 2,89 detik | 2,92 detik |
| S3 | Tool call (tiket tersedia) | Apa status tiket TICKET-0005 saya? | `ticket_status` | `ticket_status` | `success` | Rule | 0,07 detik | 0,01 detik |
| S4 | Tool call (tiket tidak tersedia) | Tolong cek status tiket TICKET-0042 | `ticket_status` | `ticket_status` | `not_found` | Rule | < 0,01 detik | < 0,01 detik |
| S5 | Di luar cakupan | Coba sebutkan judul tugas akhir yang saya ajukan tahun ini apa? | `unknown` | `unknown` | `error` | LLM | 0,44 detik | 0,70 detik |

Jawaban yang dihasilkan sistem untuk setiap skenario adalah sebagai berikut. Jawaban pada kedua lingkungan sama persis, kecuali S2 yang sedikit berbeda redaksinya. Pada *container*, S2 dijawab dengan "Silakan menghubungi tim IT Support untuk melakukan reset password VPN jika akun Anda terkunci."

| No | Jawaban Sistem (`data`) | Sumber atau Data yang Digunakan |
|---|---|---|
| S1 | Karyawan tetap mendapat jatah 12 hari cuti tahunan yang dapat diambil setelah masa kerja minimal 3 bulan. | FAQ #1 (skor 0,82), FAQ #7 (0,73), FAQ #3 (0,72) |
| S2 | Anda dapat menghubungi tim IT Support untuk melakukan reset password VPN jika akun Anda terkunci. | FAQ #8 (skor 0,78), FAQ #9 (0,69), FAQ #12 (0,69) |
| S3 | Tiket TICKET-0005 atas nama Dedi Kurniawan dengan subjek "Reset password VPN gagal terus" (kategori Access) saat ini berstatus Diproses. Pembaruan terakhir pada 2026-08-27. | Baris TICKET-0005 pada `mock_tickets.csv` |
| S4 | Tiket TICKET-0042 tidak ditemukan. Pastikan nomor tiket sudah benar atau hubungi tim IT Support untuk bantuan lebih lanjut. | Tidak ada baris yang cocok |
| S5 | Maaf, permintaan Anda berada di luar cakupan layanan Helpdesk. Saya dapat membantu menjawab pertanyaan seputar kebijakan HR dan IT perusahaan, atau mengecek status tiket dengan format TICKET-XXXX. | Tidak ada (RAG dan *tool* tidak dipanggil) |

### 9.2 Skenario Tambahan

Empat skenario tambahan dijalankan untuk menguji perilaku sistem pada kondisi yang lebih menantang.

| No | Kategori Uji | Query | Intent Hasil | Status | Metode Router | Waktu (Lokal) | Waktu (Docker) | Jawaban Sistem |
|---|---|---|---|---|---|---|---|---|
| X1 | Topik HR yang tidak ada di *knowledge base* | Berapa uang makan harian untuk karyawan? | `faq` | `success` | LLM | 1,81 detik | 9,96 detik | Sistem menyatakan bahwa informasi uang makan harian tidak tersedia di *knowledge base* dan menyarankan pengguna menghubungi tim HR atau IT Support melalui tiket. |
| X2 | Cek tiket tanpa nomor | Tiket saya yang kemarin sudah sampai mana prosesnya ya? | `ticket_status` | `need_clarification` | LLM | 0,42 detik | 1,02 detik | Sistem meminta pengguna menyebutkan nomor tiket dengan format TICKET-XXXX. |
| X3 | Variasi penulisan nomor tiket | cek progres tiket nomor 11 dong | `ticket_status` | `success` | Rule | < 0,01 detik | 0,01 detik | Sistem menampilkan status tiket TICKET-0011 atas nama Rudi Hartono (Menunggu Persetujuan). |
| X4 | Query kosong | (hanya berisi spasi) | `unknown` | `error` | Tidak dijalankan | < 0,01 detik | < 0,01 detik | Sistem mengembalikan HTTP 422 dengan pesan "Query tidak boleh kosong." |

### 9.3 Pengujian API Key Tidak Valid

Pengujian ini dijalankan pada *container* dengan API key yang tidak valid seperti dijelaskan pada bagian 8.3. Gemini API menolak key tersebut dengan kode 400 (`API key not valid`). Perilaku aplikasi dirangkum dalam tabel berikut.

| No | Permintaan | Kode HTTP | Intent | Status | Metode Router | Hasil |
|---|---|---|---|---|---|---|
| K1 | `GET /health` | 200 | - | `ok` | - | Aplikasi tetap berjalan dengan `index_ready` bernilai `false` karena indeks FAISS gagal dibangun. |
| K2 | Berapa jatah cuti tahunan? | 503 | `faq` | `error` | Keyword | "Maaf, layanan AI sedang tidak dapat merespons. Silakan coba beberapa saat lagi atau hubungi tim IT Support secara langsung." |
| K3 | Status TICKET-0001? | 200 | `ticket_status` | `success` | Rule | Sistem menampilkan status tiket TICKET-0001 atas nama Andi Pratama (Selesai). |
| K4 | Siapa pemenang Piala Dunia 2022? | 200 | `unknown` | `error` | Keyword | Sistem menolak secara sopan karena permintaan berada di luar cakupan layanan. |

Aplikasi tidak berhenti selama pengujian. Endpoint `/health` tetap merespons dengan kode 200 setelah seluruh permintaan di atas dikirim.

### 9.4 Observasi

1. **Akurasi router.** Router mengarahkan seluruh skenario ke komponen yang tepat, yaitu 5 dari 5 skenario utama dan 9 dari 9 skenario secara keseluruhan, baik pada aplikasi lokal maupun *container*. Query yang memuat nomor tiket (S3, S4, dan X3) diputuskan oleh tahap aturan tanpa memanggil LLM. Query lainnya diputuskan oleh LLM, kecuali query kosong (X4) yang ditolak pada tahap validasi sebelum mencapai router.
2. **Relevansi retrieval.** Pada S1 dan S2, FAQ yang paling relevan selalu berada di peringkat pertama dengan skor kemiripan 0,78 sampai 0,82. Skor ini terlihat jelas lebih tinggi dibandingkan dokumen peringkat berikutnya yang berada di kisaran 0,69 sampai 0,73.
3. **Kesetiaan jawaban terhadap konteks.** Jawaban S1 sesuai dengan isi FAQ #1 tanpa tambahan informasi. Pada S2, LLM memilih bagian FAQ #8 yang paling sesuai dengan situasi pengguna (akun terkunci), yaitu menghubungi tim IT Support, dan tidak menyebutkan opsi portal *self-service*.
4. **Kemampuan mengakui ketidaktahuan.** Sistem merespons ketidaktahuannya melalui dua lapisan. Pertanyaan yang sepenuhnya di luar ranah HR dan IT (S5) ditolak oleh router sebelum mencapai RAG. Pertanyaan yang masih berada di ranah HR tetapi tidak tercakup *knowledge base* (X1) tetap diarahkan ke RAG, namun LLM menolak mengarang jawaban. Skor kemiripan tertinggi pada X1 hanya 0,67, lebih rendah dibandingkan S1 dan S2.
5. **Ketangguhan tool call.** Nomor tiket yang tidak ada (S4) dan nomor tiket yang tidak disebutkan (X2) ditangani dengan pesan yang jelas tanpa menyebabkan aplikasi berhenti.
6. **Waktu respons.** Jalur *tool call* yang diputuskan oleh aturan (S3, S4, dan X3) selesai dalam waktu kurang dari 0,1 detik pada kedua lingkungan. Query yang hanya membutuhkan klasifikasi intent oleh LLM (S5 dan X2) selesai dalam 0,42 sampai 0,44 detik secara lokal dan 0,70 sampai 1,02 detik di *container*. Jalur RAG (S1, S2, dan X1) membutuhkan 1,81 sampai 5,00 detik secara lokal dan 2,92 sampai 9,96 detik di *container* karena melibatkan tiga panggilan API, yaitu klasifikasi intent, *embedding* query, dan pembuatan jawaban. Berdasarkan log *container*, hampir seluruh waktu pada X1 (9,96 detik) dihabiskan untuk menunggu respons Gemini API. Karena setiap skenario hanya dijalankan satu kali pada tiap lingkungan, angka tersebut merupakan gambaran awal dan tidak dapat digunakan untuk menyimpulkan bahwa salah satu lingkungan lebih cepat.
7. **Ketahanan terhadap kegagalan LLM.** Ketika API key tidak valid, router beralih ke pencocokan kata kunci (K2 dan K4) dan tetap menghasilkan intent yang tepat. Jalur *tool call* (K3) tidak terpengaruh karena tidak bergantung pada LLM, sedangkan jalur RAG (K2) mengembalikan pesan kesalahan yang jelas dengan kode 503.

---

## 10. Keterbatasan Sistem

1. **Belum ada autentikasi dan otorisasi.** Setiap pengguna dapat mengecek tiket milik karyawan lain selama mengetahui nomornya. Pada sistem produksi, akses tiket perlu dibatasi berdasarkan identitas pengguna.
2. **Tidak memiliki memori percakapan.** Ketika sistem meminta nomor tiket (X2), pengguna harus mengirim ulang permintaan lengkap beserta nomornya karena konteks percakapan sebelumnya tidak disimpan.
3. **Satu intent per query.** Query gabungan seperti "cek TICKET-0005 dan berapa jatah cuti saya?" hanya diproses sebagai `ticket_status` karena tahap aturan memprioritaskan keberadaan nomor tiket. Bagian pertanyaan kebijakan pada query tersebut tidak dijawab.
4. **Aturan nomor tiket cukup longgar.** Setiap angka yang langsung mengikuti kata "tiket" dianggap sebagai nomor tiket. Kalimat yang tidak lazim dapat memicu kesalahan ekstraksi.
5. **Belum ada ambang batas kemiripan.** Sistem tidak menolak pertanyaan berdasarkan skor *retrieval* yang rendah, melainkan mengandalkan instruksi *prompt* agar LLM mengakui ketidaktahuannya. Pendekatan ini bergantung pada kepatuhan LLM terhadap instruksi.
6. **Ketergantungan pada layanan eksternal.** Jalur RAG dan klasifikasi intent membutuhkan Gemini API. Selama pengembangan, model `gemini-2.5-flash` yang semula direncanakan ternyata sudah tidak tersedia untuk akun baru sehingga model diganti menjadi `gemini-3.5-flash-lite`. Untuk mengantisipasi hal serupa, nama model dapat diubah melalui *environment variables* tanpa mengubah kode.
7. **Indeks disimpan di memori.** Indeks FAISS dibangun ulang setiap kali aplikasi dijalankan sehingga setiap *startup* memerlukan satu panggilan API *embedding*. Cara ini memadai untuk 31 dokumen, tetapi perlu diganti dengan indeks yang disimpan permanen apabila *knowledge base* berukuran besar.
8. **Data tiket bersifat statis.** Data tiket dibaca dari berkas CSV tiruan sehingga perubahan status tidak tercermin secara langsung. Integrasi dengan basis data atau sistem tiket sungguhan diperlukan untuk penggunaan nyata.
9. **Hasil LLM tidak sepenuhnya deterministik.** Redaksi jawaban RAG dapat sedikit berbeda antara satu permintaan dan permintaan lain meskipun isi informasinya tetap sama.

---

## 11. Keamanan Konfigurasi

1. API key tidak ditulis di dalam kode. Seluruh konfigurasi sensitif dibaca dari *environment variables* melalui `os.environ`.
2. Berkas `.env` tercantum di `.gitignore` sehingga tidak ikut ter-*commit*, dan tercantum di `.dockerignore` sehingga tidak ikut masuk ke dalam *image*.
3. Berkas `.env.example` disediakan sebagai templat tanpa nilai rahasia.
4. Di dalam Docker, API key disuntikkan pada saat *runtime* melalui opsi `--env-file .env`. Dengan cara ini, *image* aman untuk dibagikan tanpa membocorkan kredensial.
5. Aplikasi tetap dapat berjalan walaupun API key belum diatur. Endpoint `/health` dan jalur *tool call* tetap berfungsi, sedangkan jalur yang membutuhkan LLM mengembalikan pesan kesalahan yang jelas.

Variabel konfigurasi yang tersedia dirangkum dalam tabel berikut.

| Variabel | Wajib | Nilai Bawaan | Keterangan |
|---|---|---|---|
| `GEMINI_API_KEY` | Ya | Tidak ada | API key dari Google AI Studio |
| `GEMINI_MODEL` | Tidak | `gemini-3.5-flash-lite` | Model untuk klasifikasi intent dan pembuatan jawaban |
| `GEMINI_THINKING_LEVEL` | Tidak | `minimal` | Tingkat penalaran model agar respons tetap cepat |
| `EMBEDDING_MODEL` | Tidak | `gemini-embedding-001` | Model *embedding* |
| `EMBEDDING_DIM` | Tidak | `768` | Dimensi vektor *embedding* |
| `RAG_TOP_K` | Tidak | `3` | Jumlah FAQ yang diambil sebagai konteks |
