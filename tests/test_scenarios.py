"""
Skrip pengujian end-to-end endpoint /ask untuk 5 skenario wajib 
+ skenario tambahan untuk menguji penanganan error.

File pengujian ini hanya memakai library standar Python sehingga dapat dijalankan dari mana saja,
baik terhadap aplikasi lokal (uvicorn) maupun container Docker.

Cara menggunakannya:
    python tests/test_scenarios.py                         # default http://127.0.0.1:8000
    python tests/test_scenarios.py --base-url http://127.0.0.1:8000 --out docs/test_results.json
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SCENARIOS = [
    # (id, kategori uji, query, intent yang diharapkan)
    ("S1", "RAG - kebijakan cuti", "Berapa jatah cuti tahunan untuk karyawan tetap?", "faq"),
    ("S2", "RAG - reset password VPN", "Bagaimana cara reset password VPN kalau akun saya terkunci?", "faq"),
    ("S3", "Tool call - tiket ada", "Apa status tiket TICKET-0005 saya?", "ticket_status"),
    ("S4", "Tool call - tiket tidak ada", "Tolong cek status tiket TICKET-0042", "ticket_status"),
    ("S5", "Di luar cakupan", "Coba sebutkan judul tugas akhir yang saya ajukan tahun ini apa?", "unknown"),
    # Skenario tambahan
    ("X1", "Tambahan - topik HR yang tidak ada di knowledge base", "Berapa uang makan harian untuk karyawan?", "faq"),
    ("X2", "Tambahan - cek tiket tanpa nomor", "Tiket saya yang kemarin sudah sampai mana prosesnya ya?", "ticket_status"),
    ("X3", "Tambahan - variasi penulisan nomor tiket", "cek progres tiket nomor 11 dong", "ticket_status"),
    ("X4", "Tambahan - query kosong", "   ", "unknown"),
]


def call_ask(base_url: str, query: str) -> tuple[int, dict, float]:
    body = json.dumps({"query": query}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/ask", data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            code, payload = resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        code, payload = err.code, json.loads(err.read().decode("utf-8"))
    return code, payload, time.perf_counter() - start


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=None, help="Simpan hasil lengkap ke file JSON")
    args = parser.parse_args()

    results, passed = [], 0
    for sid, category, query, expected in SCENARIOS:
        code, payload, elapsed = call_ask(args.base_url, query)
        ok = payload.get("intent") == expected
        passed += ok
        results.append({
            "id": sid, "category": category, "query": query, "expected_intent": expected,
            "http_status": code, "elapsed_s": round(elapsed, 2), "routed_correctly": ok,
            "response": payload,
        })
        print(f"[{'OK' if ok else 'FAIL'}] {sid} {category}")
        print(f"     query    : {query!r}")
        print(f"     http     : {code} | intent={payload.get('intent')} (expected {expected}) "
              f"| status={payload.get('status')} | {elapsed:.2f}s")
        print(f"     data     : {payload.get('data')}")
        meta = payload.get("metadata") or {}
        if meta.get("sources"):
            print("     sources  : " + ", ".join(f"FAQ#{s['faq_id']}({s['score']})" for s in meta["sources"]))
        print()

    print(f"Router mengarahkan {passed}/{len(SCENARIOS)} skenario ke komponen yang tepat.")

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Hasil lengkap disimpan di {args.out}")

    return 0 if passed == len(SCENARIOS) else 1


if __name__ == "__main__":
    sys.exit(main())
