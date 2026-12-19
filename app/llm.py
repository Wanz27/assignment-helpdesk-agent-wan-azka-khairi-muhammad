import os
import logging

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_THINKING_LEVEL = "minimal"
REQUEST_TIMEOUT_MS = 30_000
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIM = 768

_client = None


class LLMError(Exception):
    """Dilempar ketika LLM / embedding API gagal merespons atau belum terkonfigurasi."""


def chat_model() -> str:
    return os.environ.get("GEMINI_MODEL", DEFAULT_CHAT_MODEL)


def thinking_level() -> str:
    return os.environ.get("GEMINI_THINKING_LEVEL", DEFAULT_THINKING_LEVEL)


def embedding_model() -> str:
    return os.environ.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)


def embedding_dim() -> int:
    return int(os.environ.get("EMBEDDING_DIM", DEFAULT_EMBEDDING_DIM))


def get_client() -> genai.Client:
    """Membuat client Gemini secara lazy agar aplikasi tetap bisa start
    (dan /health tetap bisa diakses) walaupun API key belum diisi."""
    global _client
    if _client is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise LLMError(
                "GEMINI_API_KEY belum diatur. Salin .env.example menjadi .env "
                "lalu isi dengan API key milik Anda."
            )
        _client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT_MS,
                # Retry otomatis untuk error sementara (kuota limit / server sibuk).
                retry_options=types.HttpRetryOptions(
                    attempts=3, http_status_codes=[429, 500, 503]
                ),
            ),
        )
    return _client


def embed_texts(texts: list[str], task_type: str) -> list[list[float]]:
    """Menghasilkan embedding untuk sekumpulan teks dalam satu panggilan API.

    task_type: 'RETRIEVAL_DOCUMENT' untuk isi knowledge base,
               'RETRIEVAL_QUERY' untuk pertanyaan user.
    """
    try:
        result = get_client().models.embed_content(
            model=embedding_model(),
            contents=texts,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=embedding_dim(),
            ),
        )
    except LLMError:
        raise
    except Exception as exc:
        logger.exception("Embedding API gagal")
        raise LLMError(f"Embedding API gagal merespons: {exc}") from exc
    return [e.values for e in result.embeddings]


async def generate_text(prompt: str, temperature: float = 0.2, max_tokens: int = 1024) -> str:
    """Memanggil model chat Gemini secara async dan mengembalikan teks jawaban."""
    try:
        response = await get_client().aio.models.generate_content(
            model=chat_model(),
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=temperature,
                max_output_tokens=max_tokens,
                # Thinking level "minimal" agar respons cepat dan hemat token untuk tugas sederhana.
                thinking_config=types.ThinkingConfig(thinking_level=thinking_level()),
            ),
        )
    except LLMError:
        raise
    except Exception as exc:
        logger.exception("LLM API gagal")
        raise LLMError(f"LLM gagal merespons: {exc}") from exc

    text = (response.text or "").strip()
    if not text:
        raise LLMError("LLM mengembalikan respons kosong.")
    return text
