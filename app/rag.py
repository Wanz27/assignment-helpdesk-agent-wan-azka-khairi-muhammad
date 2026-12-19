import os
import logging
import threading
from pathlib import Path

import pandas as pd
import numpy as np
import faiss
from google import genai

from app.llm import LLMError, embed_texts, generate_text

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_BASE_PATH = Path(
    os.environ.get("KNOWLEDGE_BASE_PATH", BASE_DIR / "data" / "it_helpdesk_knowledge_base.csv")
)
TOP_K = int(os.environ.get("RAG_TOP_K", 3))


_index = None
_documents = None
_df = None
_lock = threading.Lock()


def _build_document(row: pd.Series) -> str:
    """
    Unit Retrievable: menggabungkan 1 baris FAQ menjadi 1 teks 
    agar embedding langsung menangkap maksud pertanyaan dan jawabannya.
    """
    return (
        f"Kategori: {row['category']}\n"
        f"Pertanyaan: {row['question']}\n"
        f"Jawaban: {row['answer']}"
    )

def _normalize(vectors) -> np.ndarray:
    arr = np.asarray(vectors, dtype="float32")
    faiss.normalize_L2(arr)
    return arr


def build_index():
    """
    Memuat knowledge base dari CSV, membangun embedding, dan menyimpan ke dalam FAISS index.
    """
    global _index, _documents, _df

    with _lock:
        if _index is not None:
            return _index

        df = pd.read_csv(KNOWLEDGE_BASE_PATH)
        df = df.dropna(subset=["question", "answer"]).reset_index(drop=True)
        documents = [_build_document(row) for _, row in df.iterrows()]

        vectors = _normalize(embed_texts(documents, task_type="RETRIEVAL_DOCUMENT"))
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)

        _df, _documents, _index = df, documents, index
        logger.info("Index FAISS berhasil dibangun: %d dokumen, dimensi embedding %d", index.ntotal, index.d)
        return _index


def is_ready() -> bool:
    return _index is not None


def semantic_search(query: str, top_k: int = TOP_K) -> list[dict]:
    """
    Mencari top-k FAQ yang paling relevan dengan query menggunakan FAISS index.
    Mengembalikan list dict berisi faq_id, category, question, answer, dan score (cosine similarity).
    """
    if _index is None:
        build_index()

    query_vec = _normalize(embed_texts([query], task_type="RETRIEVAL_QUERY"))
    top_k = min(top_k, _index.ntotal)
    scores, ids = _index.search(query_vec, top_k)

    results = []
    for score, idx in zip(scores[0], ids[0]):
        if idx == -1:
            continue
        row = _df.iloc[idx]
        results.append({
            "faq_id": int(row["faq_id"]),
            "category": row["category"],
            "question": row["question"],
            "answer": row["answer"],
            "score": round(float(score), 4),
        })
    return results


def build_prompt(query: str, contexts: list[dict]) -> str:
    """
    Menyusun prompt dengan struktur Persona / Task / Context / Format.
    """
    context_text = "\n\n".join(
        f"[FAQ #{c['faq_id']} | {c['category']}]\n"
        f"Pertanyaan: {c['question']}\n"
        f"Jawaban: {c['answer']}"
        for c in contexts
    )
    return f"""PERSONA:
    Anda adalah AI Helpdesk Assistant milik tim People & IT Operations perusahaan 
    yang membantu menjawab pertanyaan terkait IT Helpdesk dengan ramah, sopan, 
    serta dapat menjawab secara ringkas dalam Bahasa Indonesia.
    
    TASK:
    Jawab pertanyaan karyawan HANYA berdasarkan informasi pada bagian CONTEXT.
    Jangan menambahkan kebijakan, angka, atau prosedur yang tidak tertulis di CONTEXT.
    Jika pada CONTEXT tidak ada jawaban yang relevan dan tidak ada informasi yang cukup
    untuk menjawab pertanyaan, katakan dengan jujur bahwa informasi tersebut tidak tersedia
    dalam knowledge base, lalu menyarankan karyawan untuk menghubungi tim HR atau IT Support
    melalui tiket.
    
    CONTEXT:
    {context_text}

    FORMAT:
    Jawaban harus langsung pada intinya dalam 1-3 kalimat tanpa kalimat sapaan pembuka
    atau kalimat basa-basi lainnya.
    Jika jawaban terdapat langkah-langkah, gunakan poin-poin atau numbering agar mudah diikuti.
    Jangan menyebut kata "CONTEXT" atau nomor FAQ di dalam jawaban.
    
    PERTANYAAN KARYAWAN:
    {query}

    JAWABAN:"""


async def answer_from_knowledge_base(query: str) -> dict:
    """
    Fungsi yang dipanggil router.py ketika intent = 'faq'.
    Menjalankan semantic search, menyusun prompt dengan context hasil retrieval,
    lalu memanggil LLM untuk menghasilkan jawaban.

    Mengembalikan dict berisi jawaban dari sumber retrieval.
    Melempar LLMError jika terjadi kesalahan saat memanggil LLM.
    """
    contexts = semantic_search(query)
    if not contexts:
        raise LLMError("Tidak ada konteks yang relevan ditemukan dalam knowledge base.")

    answer = await generate_text(build_prompt(query, contexts))
    return {
        "answer": answer,
        "sources": [
            {"faq_id": c["faq_id"], "question": c["question"], "score": c["score"]}
            for c in contexts
        ],
    }
