import re
import logging

from app.llm import LLMError, generate_text
from app.rag import answer_from_knowledge_base
from app.tools import get_ticket_status

logger = logging.getLogger(__name__)

VALID_INTENTS = ("faq", "ticket_status", "unknown")

# Pola nomor tiket (menerima variasi penulisan seperti "TICKET-0042",
# "ticket 42", "Ticket_0042", "tiket nomor 42", atau "tiket #42").
_TICKET_PATTERNS = [
    re.compile(r"\bTICKET[\s\-_#:]*(\d+)\b", re.IGNORECASE),
    re.compile(r"\btiket\s*(?:no(?:mor)?\.?\s*|#\s*)?(\d+)\b", re.IGNORECASE),
]

# Kata kunci untuk keyword baseline (cadangan ketika LLM tidak tersedia).
_TICKET_KEYWORDS = ("tiket", "ticket")
_TICKET_ACTION_KEYWORDS = ("status", "cek", "progres", "progress", "update", "sudah sampai", "lacak")
_FAQ_KEYWORDS = (
    "cuti", "izin", "sakit", "absen", "libur", "password", "vpn", "login", "email", "akses",
    "laptop", "perangkat", "software", "monitor", "rusak", "gaji", "payroll", "rekening",
    "asuransi", "reimburse", "onboarding", "karyawan", "hybrid", "wfh", "jam kerja", "lembur",
    "melahirkan", "paternity", "slack", "google", "pelatihan", "resign", "kebijakan", "atasan",
)

INTENT_PROMPT = """PERSONA:
Anda adalah komponen router pada AI Helpdesk Assistant internal perusahaan
(tim People & IT Operations).

TASK:
Klasifikasikan pesan karyawan ke dalam TEPAT SATU kategori berikut.
- faq           : pertanyaan informasi, prosedur, atau kebijakan umum terkait HR, IT,
                  perangkat kerja, akses/password, cuti, payroll, tools kerja, dan sejenisnya.
- ticket_status : permintaan untuk mengecek status, progres, atau perkembangan sebuah
                  tiket helpdesk tertentu milik karyawan.
- unknown       : pesan di luar cakupan HR/IT perusahaan (misal cuaca, olahraga, resep,
                  pengetahuan umum), sapaan tanpa permintaan, atau pesan yang terlalu
                  ambigu sehingga tidak jelas apa yang diminta.

CONTOH:
- "Berapa hari jatah cuti tahunan?" -> faq
- "Bagaimana cara melaporkan laptop yang rusak?" -> faq
- "Tolong cek progres tiket saya yang kemarin" -> ticket_status
- "Tiket saya sudah sampai mana ya?" -> ticket_status
- "Siapa juara Piala Dunia 2022?" -> unknown
- "Halo" -> unknown

FORMAT:
Jawab hanya dengan satu kata: faq, ticket_status, atau unknown. Tanpa penjelasan.

PESAN KARYAWAN:
{query}

KATEGORI:"""


def extract_ticket_id(query: str) -> str | None:
    """Mengekstrak ticket_id dari teks query dan menormalkannya ke format
    'TICKET-XXXX' (4 digit, zero padded) sesuai format pada mock_tickets.csv.
    Mengembalikan None jika tidak ada nomor tiket di dalam query."""
    for pattern in _TICKET_PATTERNS:
        match = pattern.search(query)
        if match:
            return f"TICKET-{int(match.group(1)):04d}"
    return None


def _keyword_intent(query: str) -> str:
    """Baseline sederhana berbasis keyword."""
    q = query.lower()
    if any(k in q for k in _TICKET_KEYWORDS) and any(k in q for k in _TICKET_ACTION_KEYWORDS):
        return "ticket_status"
    if any(k in q for k in _FAQ_KEYWORDS):
        return "faq"
    return "unknown"


def _parse_label(raw: str) -> str:
    label = raw.strip().lower().strip(" .'\"`*")
    if label in VALID_INTENTS:
        return label
    # Toleransi jika LLM menambahkan kata lain di sekitar label.
    for intent in ("ticket_status", "faq", "unknown"):
        if intent in label:
            return intent
    return "unknown"


async def _detect_intent_with_method(query: str) -> tuple[str, str]:
    """Mengembalikan (intent, metode yang dipakai: rule / llm / keyword_fallback)."""
    if extract_ticket_id(query):
        return "ticket_status", "rule"

    try:
        raw = await generate_text(INTENT_PROMPT.format(query=query), temperature=0.0, max_tokens=64)
        return _parse_label(raw), "llm"
    except LLMError as exc:
        logger.warning("Intent detection via LLM gagal, memakai keyword baseline: %s", exc)
        return _keyword_intent(query), "keyword_fallback"


async def detect_intent(query: str) -> str:
    """Menentukan intent dari query user. Mengembalikan salah satu dari
    'faq', 'ticket_status', atau 'unknown'."""
    intent, _ = await _detect_intent_with_method(query)
    return intent


async def handle_query(query: str) -> dict:
    """Fungsi utama yang dipanggil oleh endpoint /ask.
    Menjalankan intent detection, lalu merutekan ke RAG atau tool call yang sesuai.

    Melempar LLMError jika jalur RAG gagal memanggil LLM (ditangani di main.py).
    """
    intent, method = await _detect_intent_with_method(query)
    logger.info("Intent=%s (via %s) | query=%r", intent, method, query)

    if intent == "ticket_status":
        ticket_id = extract_ticket_id(query)
        result = get_ticket_status(ticket_id)
        if result["found"]:
            status = "success"
        elif ticket_id is None:
            status = "need_clarification"  # in case intent jelas, tetapi nomor tiket tidak disebutkan
        else:
            status = "not_found"
        return {
            "status": status,
            "intent": "ticket_status",
            "data": result["message"],
            "metadata": {
                "route": "tool_call:get_ticket_status",
                "router_method": method,
                "ticket_id": ticket_id,
                "ticket": result.get("ticket"),
            },
        }

    if intent == "faq":
        result = await answer_from_knowledge_base(query)
        return {
            "status": "success",
            "intent": "faq",
            "data": result["answer"],
            "metadata": {
                "route": "rag",
                "router_method": method,
                "sources": result["sources"],
            },
        }

    return {
        "status": "error",
        "intent": "unknown",
        "data": "Maaf, permintaan Anda berada di luar cakupan layanan Helpdesk. "
                "Saya dapat membantu menjawab pertanyaan seputar kebijakan HR dan IT "
                "perusahaan, atau mengecek status tiket dengan format TICKET-XXXX.",
        "metadata": {"route": "none", "router_method": method},
    }
