"""
rag_engine.py – RAG (Retrieval-Augmented Generation) Engine
============================================================
Module này xử lý:
  1. Đọc và phân đoạn (chunk) file PDF
  2. Tạo embedding và lưu vào ChromaDB
  3. Truy vấn (query) semantic search từ ChromaDB

Quy trình:
  PDF → Extract Text → Chunk → Embed (sentence-transformers) → ChromaDB
  Query → Embed Query → Similarity Search → Return Top-K Chunks
"""

import os
import re
import asyncio
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

# ChromaDB
import chromadb
from chromadb.config import Settings

# PDF reading
try:
    from pypdf import PdfReader
except ImportError:
    from PyPDF2 import PdfReader

# Embedding model (chạy local, không cần API key)
from sentence_transformers import SentenceTransformer

# ────────────────────────────────────────────────────────────
#  CONFIG
# ────────────────────────────────────────────────────────────

CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "workshop_knowledge")
PDF_DATA_DIR = os.getenv("PDF_DATA_DIR", "../data")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K_RESULTS = int(os.getenv("TOP_K_RESULTS", "4"))

# ────────────────────────────────────────────────────────────
#  SINGLETON INSTANCES
# ────────────────────────────────────────────────────────────

_chroma_client: Optional[chromadb.PersistentClient] = None
_collection = None
_embed_model: Optional[SentenceTransformer] = None


def get_embed_model() -> SentenceTransformer:
    """Load embedding model (cached singleton)."""
    global _embed_model
    if _embed_model is None:
        print("📦 Đang load Embedding Model (lần đầu có thể mất vài giây)...")
        # Model nhẹ, đa ngôn ngữ, hỗ trợ tiếng Việt
        _embed_model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
        print("✅ Embedding Model loaded!")
    return _embed_model


def get_chroma_collection():
    """Khởi tạo ChromaDB client và collection (cached singleton)."""
    global _chroma_client, _collection
    if _collection is None:
        os.makedirs(CHROMA_PERSIST_DIR, exist_ok=True)
        _chroma_client = chromadb.PersistentClient(
            path=CHROMA_PERSIST_DIR,
            settings=Settings(anonymized_telemetry=False),
        )
        _collection = _chroma_client.get_or_create_collection(
            name=CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
        print(f"✅ ChromaDB collection '{CHROMA_COLLECTION}' sẵn sàng. Số docs: {_collection.count()}")
    return _collection


# ────────────────────────────────────────────────────────────
#  TEXT PROCESSING
# ────────────────────────────────────────────────────────────


def extract_text_from_pdf(pdf_path: str) -> str:
    """Trích xuất toàn bộ text từ file PDF."""
    reader = PdfReader(pdf_path)
    pages_text = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        # Thêm số trang vào đầu để dễ trích dẫn
        pages_text.append(f"[Trang {i + 1}]\n{text}")
    return "\n\n".join(pages_text)


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """
    Chia text thành các đoạn nhỏ (chunks) với overlap.
    Strategy: chia theo câu/đoạn văn trước, sau đó merge đến đủ chunk_size.
    """
    # Làm sạch whitespace thừa
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" {2,}", " ", text)

    # Tách theo câu / đoạn văn
    sentences = re.split(r"(?<=[.!?।])\s+|\n\n", text)
    sentences = [s.strip() for s in sentences if s.strip()]

    chunks = []
    current_chunk = []
    current_len = 0

    for sentence in sentences:
        sent_len = len(sentence)

        if current_len + sent_len > chunk_size and current_chunk:
            chunk_text = " ".join(current_chunk)
            chunks.append(chunk_text)

            # Overlap: giữ lại một số câu cuối
            overlap_text = []
            overlap_len = 0
            for s in reversed(current_chunk):
                if overlap_len + len(s) <= overlap:
                    overlap_text.insert(0, s)
                    overlap_len += len(s)
                else:
                    break
            current_chunk = overlap_text
            current_len = overlap_len

        current_chunk.append(sentence)
        current_len += sent_len

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    return chunks


# ────────────────────────────────────────────────────────────
#  INDEXING – Đưa PDF vào ChromaDB
# ────────────────────────────────────────────────────────────


def index_pdf(pdf_path: str, force_reindex: bool = False) -> dict:
    """
    Đọc file PDF, chunk text, tạo embedding và lưu vào ChromaDB.

    Args:
        pdf_path: Đường dẫn tới file PDF
        force_reindex: Nếu True, xóa dữ liệu cũ và index lại

    Returns:
        dict với thông tin kết quả indexing
    """
    collection = get_chroma_collection()
    embed_model = get_embed_model()

    file_name = Path(pdf_path).name
    source_id = re.sub(r"[^a-zA-Z0-9]", "_", file_name)

    # Kiểm tra đã index chưa
    if not force_reindex:
        existing = collection.get(where={"source": file_name})
        if existing["ids"]:
            return {
                "status": "already_indexed",
                "file": file_name,
                "existing_chunks": len(existing["ids"]),
            }

    # Xóa dữ liệu cũ nếu force_reindex
    if force_reindex:
        existing = collection.get(where={"source": file_name})
        if existing["ids"]:
            collection.delete(ids=existing["ids"])

    print(f"📄 Đang đọc PDF: {file_name}")
    full_text = extract_text_from_pdf(pdf_path)

    print(f"✂️  Đang chia thành chunks (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})...")
    chunks = chunk_text(full_text)
    print(f"   → Tạo được {len(chunks)} chunks")

    print("🔢 Đang tạo embeddings...")
    embeddings = embed_model.encode(chunks, show_progress_bar=True).tolist()

    # Tạo IDs và metadata
    ids = [f"{source_id}_chunk_{i}" for i in range(len(chunks))]
    metadatas = [
        {
            "source": file_name,
            "chunk_index": i,
            "total_chunks": len(chunks),
        }
        for i in range(len(chunks))
    ]

    # Upsert vào ChromaDB (batch 100)
    batch_size = 100
    for i in range(0, len(chunks), batch_size):
        collection.upsert(
            ids=ids[i : i + batch_size],
            documents=chunks[i : i + batch_size],
            embeddings=embeddings[i : i + batch_size],
            metadatas=metadatas[i : i + batch_size],
        )

    print(f"✅ Đã index {len(chunks)} chunks từ '{file_name}' vào ChromaDB!")
    return {
        "status": "success",
        "file": file_name,
        "chunks_indexed": len(chunks),
        "total_chars": len(full_text),
    }


def index_all_pdfs(data_dir: str = PDF_DATA_DIR) -> list[dict]:
    """Scan thư mục data và index tất cả file PDF."""
    data_path = Path(data_dir)
    if not data_path.exists():
        print(f"⚠️  Thư mục data không tồn tại: {data_dir}")
        return []

    pdf_files = list(data_path.glob("*.pdf"))
    if not pdf_files:
        print(f"⚠️  Không tìm thấy file PDF nào trong: {data_dir}")
        return []

    results = []
    for pdf_file in pdf_files:
        result = index_pdf(str(pdf_file))
        results.append(result)

    return results


# ────────────────────────────────────────────────────────────
#  QUERYING – Tìm kiếm trong ChromaDB
# ────────────────────────────────────────────────────────────



async def query_knowledge_base(
    query: str,
    top_k: int = None,
) -> dict:
    """Tim kiem trong ChromaDB. Tra ve ngay neu KB trong."""
    try:
        collection = get_chroma_collection()
        doc_count = collection.count()

        # Skip embedding neu KB trong - tranh load sentence-transformers
        if doc_count == 0:
            return {
                "found": False,
                "message": "Knowledge base trong. Hay upload file PDF de AI tra loi tu tai lieu noi bo.",
                "results": [],
                "total_docs": 0,
            }

        embed_model = get_embed_model()
        k = min(top_k or TOP_K_RESULTS, doc_count)

        # Embed query
        query_embedding = embed_model.encode([query]).tolist()[0]

        # Similarity search
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )

        # Format ket qua
        formatted_results = []
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for doc, meta, dist in zip(docs, metas, distances):
            similarity = round(1 - dist, 4)
            if similarity > 0.3:
                formatted_results.append(
                    {
                        "content": doc,
                        "source": meta.get("source", "unknown"),
                        "chunk_index": meta.get("chunk_index", 0),
                        "similarity_score": similarity,
                    }
                )

        if not formatted_results:
            return {
                "status": "no_relevant_results",
                "query": query,
                "message": "Khong tim thay thong tin lien quan trong co so tri thuc.",
                "results": [],
            }

        return {
            "status": "success",
            "query": query,
            "results": formatted_results,
        }

    except Exception as e:
        return {"error": str(e), "results": []}


def get_collection_stats() -> dict:
    """Trả về thống kê về ChromaDB collection hiện tại."""
    collection = get_chroma_collection()
    count = collection.count()

    if count == 0:
        return {"total_chunks": 0, "sources": [], "status": "empty"}

    all_docs = collection.get(include=["metadatas"])
    sources = list(set(m.get("source", "unknown") for m in all_docs["metadatas"]))

    return {
        "total_chunks": count,
        "sources": sources,
        "status": "ready",
    }
