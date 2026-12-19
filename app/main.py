import logging
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.concurrency import run_in_threadpool  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from app import rag  # noqa: E402
from app.llm import LLMError, chat_model, embedding_model  # noqa: E402
from app.router import handle_query  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("helpdesk")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Membangun index FAISS satu kali saat aplikasi startup.
    Jika gagal (misal API key belum diisi), aplikasi tetap berjalan dan
    index akan dicoba dibangun ulang saat ada request FAQ berikutnya."""
    try:
        await run_in_threadpool(rag.build_index)
    except Exception as exc:
        logger.error("Index FAISS belum dapat dibangun saat startup: %s", exc)
    yield


app = FastAPI(
    title="IT Helpdesk Assistant API",
    description="AI Helpdesk Assistant berbasis RAG + mini-agent router (tool call status tiket).",
    version="1.0.0",
    lifespan=lifespan,
)


class AskRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000,
                       examples=["Berapa jatah cuti tahunan karyawan tetap?"])


class AskResponse(BaseModel):
    status: str   # success | not_found | need_clarification | error
    intent: str   # faq | ticket_status | unknown
    data: str     # jawaban yang siap ditampilkan ke user
    metadata: dict[str, Any] | None = None  # info tambahan untuk observasi (sumber RAG, detail tiket)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    """Request tidak valid (body kosong, query bukan string, dll.) tetap
    dibalas dengan format response yang sama."""
    return JSONResponse(
        status_code=422,
        content={
            "status": "error",
            "intent": "unknown",
            "data": "Request tidak valid. Kirim JSON dengan format {\"query\": \"pertanyaan Anda\"}.",
            "metadata": {"detail": exc.errors()[0].get("msg") if exc.errors() else None},
        },
    )


@app.get("/health")
async def health():
    """Endpoint sederhana untuk memastikan service berjalan."""
    return {
        "status": "ok",
        "index_ready": rag.is_ready(),
        "chat_model": chat_model(),
        "embedding_model": embedding_model(),
    }


@app.post("/ask", response_model=AskResponse)
async def ask(request: AskRequest):
    """Endpoint utama. Menerima pertanyaan bebas dari user (pertanyaan
    informasi/kebijakan ATAU permintaan cek status tiket), lalu meneruskannya
    ke router untuk diproses."""
    query = request.query.strip()
    if not query:
        return JSONResponse(
            status_code=422,
            content=AskResponse(status="error", intent="unknown",
                                data="Query tidak boleh kosong.").model_dump(),
        )

    try:
        result = await handle_query(query)
    except LLMError as exc:
        # LLM / embedding gagal merespons (key salah, kuota habis, jaringan putus, dsb.)
        logger.error("LLM error: %s", exc)
        return JSONResponse(
            status_code=503,
            content=AskResponse(
                status="error",
                intent="faq",
                data="Maaf, layanan AI sedang tidak dapat merespons. Silakan coba beberapa saat "
                     "lagi atau hubungi tim IT Support secara langsung.",
                metadata={"error": "llm_unavailable"},
            ).model_dump(),
        )
    except Exception:
        logger.exception("Kesalahan tak terduga saat memproses query")
        return JSONResponse(
            status_code=500,
            content=AskResponse(
                status="error",
                intent="unknown",
                data="Terjadi kesalahan internal saat memproses permintaan Anda.",
                metadata={"error": "internal_error"},
            ).model_dump(),
        )

    return AskResponse(**result)
