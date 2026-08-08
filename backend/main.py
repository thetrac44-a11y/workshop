"""
main.py – FastAPI Server chính của AI Assistant Workshop
=========================================================
Endpoints:
  GET  /              → Health check + info
  GET  /api/health    → JSON health status
  POST /api/chat      → SSE streaming chat (main endpoint)
  POST /api/index-pdf → Upload & index PDF vào ChromaDB
  GET  /api/kb-stats  → Thống kê Knowledge Base
  DELETE /api/kb      → Xóa toàn bộ Knowledge Base

Chạy server:
  uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import os
import sys
import json
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse, HTMLResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()

# Local modules
from ai_engine import run_ai_stream
from rag_engine import index_pdf, get_collection_stats, get_chroma_collection, index_all_pdfs

# ────────────────────────────────────────────────────────────
#  CONFIG
# ────────────────────────────────────────────────────────────

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
PDF_DATA_DIR = os.getenv("PDF_DATA_DIR", "../data")


# ────────────────────────────────────────────────────────────
#  LIFESPAN – Khởi động server
# ────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Chạy khi server khởi động và tắt."""
    print("\n" + "=" * 60)
    print("[AI] AI ASSISTANT WORKSHOP - Server dang khoi dong...")
    print("=" * 60)

    # Pre-load ChromaDB collection
    try:
        collection = get_chroma_collection()
        print(f"[OK] ChromaDB: {collection.count()} chunks san sang")
    except Exception as e:
        print(f"[WARN] ChromaDB init warning: {e}")

    # Auto-index PDFs trong thu muc data
    data_path = Path(PDF_DATA_DIR)
    if data_path.exists():
        pdf_files = list(data_path.glob("*.pdf"))
        if pdf_files:
            print(f"[PDF] Tu dong index {len(pdf_files)} file PDF...")
            try:
                results = index_all_pdfs(PDF_DATA_DIR)
                for r in results:
                    print(f"   -> {r}")
            except Exception as e:
                print(f"   [ERR] Loi auto-index: {e}")

    print(f"[OK] Server san sang tai http://{HOST}:{PORT}")
    print(f"[DOC] API Docs: http://{HOST}:{PORT}/docs")
    print("=" * 60 + "\n")

    yield

    print("\n[STOP] Server dang tat...")


# ────────────────────────────────────────────────────────────
#  APP SETUP
# ────────────────────────────────────────────────────────────

app = FastAPI(
    title="AI Assistant Workshop API",
    description="Backend API cho Workshop 'Build Your Own AI Assistant'",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS – Cho phép frontend và widget gọi API
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ────────────────────────────────────────────────────────────
#  MODELS – Pydantic request/response schemas
# ────────────────────────────────────────────────────────────


class Message(BaseModel):
    role: str = Field(..., description="'user' hoặc 'assistant'")
    content: str = Field(..., description="Nội dung tin nhắn")


class PageContext(BaseModel):
    url: Optional[str] = None
    title: Optional[str] = None


class ChatRequest(BaseModel):
    messages: list[Message] = Field(..., description="Lịch sử hội thoại")
    model: Optional[str] = Field(None, description="Model override (vd: gpt-4o, claude-3-5-sonnet)")
    page_context: Optional[PageContext] = Field(None, description="Context trang web từ widget")

    class Config:
        json_schema_extra = {
            "example": {
                "messages": [{"role": "user", "content": "Thời tiết Hà Nội hôm nay thế nào?"}],
                "model": "gpt-4o-mini",
                "page_context": {"url": "https://example.com", "title": "Example Page"},
            }
        }


# ────────────────────────────────────────────────────────────
#  ROUTES
# ────────────────────────────────────────────────────────────


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def root():
    """Trang chủ đơn giản."""
    return """
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8">
        <title>AI Assistant Workshop API</title>
        <style>
            body { font-family: Arial, sans-serif; max-width: 600px; margin: 80px auto; padding: 20px; }
            h1 { color: #6366f1; }
            a { color: #6366f1; }
            code { background: #f1f5f9; padding: 2px 6px; border-radius: 4px; }
            .badge { background: #6366f1; color: white; padding: 4px 10px; border-radius: 12px; font-size: 13px; }
        </style>
    </head>
    <body>
        <h1>🤖 AI Assistant Workshop API</h1>
        <p><span class="badge">v1.0.0</span> Server đang chạy!</p>
        <h3>Endpoints chính:</h3>
        <ul>
            <li><code>POST /api/chat</code> – Chat với AI (SSE Stream)</li>
            <li><code>POST /api/index-pdf</code> – Upload PDF vào Knowledge Base</li>
            <li><code>GET /api/kb-stats</code> – Thống kê Knowledge Base</li>
            <li><a href="/docs">📖 Swagger UI Docs</a></li>
            <li><a href="/redoc">📄 ReDoc Docs</a></li>
        </ul>
    </body>
    </html>
    """


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    try:
        kb_stats = get_collection_stats()
    except Exception:
        kb_stats = {"status": "unavailable"}

    return {
        "status": "ok",
        "service": "AI Assistant Workshop API",
        "version": "1.0.0",
        "knowledge_base": kb_stats,
        "model": os.getenv("LLM_MODEL", "gpt-4o-mini"),
    }


@app.post("/api/chat")
async def chat_endpoint(request: ChatRequest):
    """
    Main chat endpoint. Trả về SSE stream.

    Client cần:
    - Gửi POST request với header `Accept: text/event-stream`
    - Đọc SSE events theo format: `data: {json}\\n\\n`

    SSE Event types:
    - `text`: Nội dung text streaming
    - `tool_call`: AI đang gọi tool
    - `tool_result`: Kết quả tool
    - `done`: Hoàn thành
    - `error`: Lỗi xảy ra
    """
    # Validate
    if not request.messages:
        raise HTTPException(status_code=400, detail="Messages không được rỗng")

    # Convert Pydantic models → dicts
    messages_dict = [{"role": m.role, "content": m.content} for m in request.messages]
    page_context_dict = request.page_context.model_dump() if request.page_context else None

    async def event_generator():
        try:
            async for event in run_ai_stream(
                messages=messages_dict,
                model=request.model,
                page_context=page_context_dict,
            ):
                yield event
        except asyncio.CancelledError:
            # Client disconnected
            pass
        except Exception as e:
            error_event = f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
            yield error_event

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/api/index-pdf")
async def index_pdf_endpoint(file: UploadFile = File(...)):
    """
    Upload và index file PDF vào ChromaDB Knowledge Base.
    Hỗ trợ file .pdf, tối đa 50MB.
    """
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file .pdf")

    # Lưu file tạm
    upload_dir = Path(PDF_DATA_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    save_path = upload_dir / file.filename

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:  # 50MB
        raise HTTPException(status_code=413, detail="File quá lớn. Tối đa 50MB.")

    with open(save_path, "wb") as f:
        f.write(content)

    # Index vào ChromaDB
    try:
        result = index_pdf(str(save_path), force_reindex=True)
        return JSONResponse(content={"success": True, **result})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi index PDF: {str(e)}")


@app.get("/api/kb-stats")
async def knowledge_base_stats():
    """Trả về thống kê về Knowledge Base (ChromaDB)."""
    try:
        stats = get_collection_stats()
        return stats
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/kb")
async def clear_knowledge_base():
    """Xóa toàn bộ dữ liệu trong Knowledge Base."""
    try:
        collection = get_chroma_collection()
        all_docs = collection.get()
        if all_docs["ids"]:
            collection.delete(ids=all_docs["ids"])
        return {"success": True, "message": f"Đã xóa {len(all_docs['ids'])} chunks"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ────────────────────────────────────────────────────────────
#  ENTRY POINT
# ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
