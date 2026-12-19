import os
import logging
from functools import lru_cache
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
MOCK_TICKETS_PATH = Path(
    os.environ.get("MOCK_TICKETS_PATH", BASE_DIR / "data" / "mock_tickets.csv")
)


@lru_cache(maxsize=1)
def _load_tickets() -> pd.DataFrame:
    """Memuat data tiket sekali lalu menyimpannya di cache memori."""
    df = pd.read_csv(MOCK_TICKETS_PATH, dtype=str)
    df["ticket_id"] = df["ticket_id"].str.strip().str.upper()
    return df.set_index("ticket_id", drop=False)


def get_ticket_status(ticket_id: str) -> dict:
    """Mencari status tiket berdasarkan ticket_id pada data mock_tickets.csv.

    Tidak pernah melempar exception ke pemanggil. Hasil selalu berupa dict:
      - found (bool)  : apakah tiket ditemukan
      - message (str) : kalimat jawaban yang siap ditampilkan ke user
      - ticket (dict) : detail tiket (hanya jika found = True)
    """
    if not ticket_id or not str(ticket_id).strip():
        return {
            "found": False,
            "message": "Nomor tiket tidak disertakan. Mohon sebutkan nomor tiket "
                       "dengan format TICKET-XXXX, misalnya TICKET-0005.",
        }

    ticket_id = str(ticket_id).strip().upper()

    try:
        tickets = _load_tickets()
    except Exception:
        logger.exception("Gagal memuat data tiket")
        return {
            "found": False,
            "message": "Data tiket sedang tidak dapat diakses. Silakan coba beberapa saat lagi.",
        }

    if ticket_id not in tickets.index:
        return {
            "found": False,
            "message": f"Tiket {ticket_id} tidak ditemukan. Pastikan nomor tiket sudah benar "
                       "atau hubungi tim IT Support untuk bantuan lebih lanjut.",
        }

    row = tickets.loc[ticket_id]
    ticket = {
        "ticket_id": row["ticket_id"],
        "employee_name": row["employee_name"],
        "category": row["category"],
        "subject": row["subject"],
        "status": row["status"],
        "last_update": row["last_update"],
    }
    message = (
        f"Tiket {ticket['ticket_id']} atas nama {ticket['employee_name']} "
        f"dengan subjek \"{ticket['subject']}\" (kategori {ticket['category']}) "
        f"saat ini berstatus {ticket['status']}. "
        f"Pembaruan terakhir pada {ticket['last_update']}."
    )
    return {"found": True, "message": message, "ticket": ticket}
