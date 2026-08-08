# 🤖 Build Your Own AI Assistant Workshop

**AnhNH136 + HungNQ** | Workshop "Build Your Own AI Assistant"

> Xây dựng Trợ lý AI Thông minh từ A-Z với **Tool Calling**, **Memory**, **RAG**, **Embeddable Web Widget** & **Real-time SSE Stream**

---

## 📁 Cấu Trúc Dự Án

```
ai-assistant-workshop/
├── backend/
│   ├── main.py           # FastAPI server chính + SSE endpoint
│   ├── ai_engine.py      # ReAct Loop AI (OpenAI / Claude)
│   ├── tools.py          # Tool Calling (weather, calculator, datetime, RAG)
│   ├── rag_engine.py     # PDF ingestion + ChromaDB Vector Store
│   ├── requirements.txt  # Python dependencies
│   └── .env.example      # Template biến môi trường
├── frontend/
│   ├── index.html        # Glassmorphism Web UI
│   ├── style.css         # Premium Vanilla CSS
│   └── app.js            # SSE EventSource client
├── embed-widget/
│   ├── widget.js         # Floating Bubble SDK (Shadow DOM)
│   └── demo_embed.html   # Demo nhúng widget
└── data/
    └── (chép file PDF vào đây)
```

---

## 🚀 Quick Start

### 1. Cài đặt môi trường

```bash
cd backend
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Cấu hình API Key

```bash
# Sao chép template
cp .env.example .env

# Mở .env và điền API key
# OPENAI_API_KEY=sk-proj-...
```

### 3. Chạy Backend Server

```bash
cd backend
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Server sẽ chạy tại: `http://localhost:8000`
- API Docs: `http://localhost:8000/docs`

### 4. Mở Frontend

Mở file `frontend/index.html` trực tiếp trong trình duyệt (không cần web server).

### 5. Test Widget Embed

Mở file `embed-widget/demo_embed.html` trong trình duyệt. Bạn sẽ thấy chat bubble ở góc phải màn hình.

---

## 🔑 API Keys

| Provider | Lấy tại | Biến môi trường |
|----------|---------|-----------------|
| OpenAI   | https://platform.openai.com/api-keys | `OPENAI_API_KEY` |
| Anthropic (Claude) | https://console.anthropic.com/ | `ANTHROPIC_API_KEY` |

---

## 🛠️ Tools Có Sẵn

| Tool | Mô tả | Ví dụ câu hỏi |
|------|-------|---------------|
| `get_weather` | Thời tiết theo thành phố (Open-Meteo API) | "Thời tiết Hà Nội hôm nay?" |
| `calculate` | Tính toán toán học | "Tính căn bậc 2 của 144" |
| `get_current_datetime` | Ngày giờ hiện tại | "Bây giờ là mấy giờ?" |
| `search_knowledge_base` | Tìm trong PDF nội bộ | "Chính sách nghỉ phép là gì?" |

---

## 📚 Upload Tài Liệu PDF (RAG)

**Cách 1:** Chép file PDF vào thư mục `data/` → server tự động index khi khởi động

**Cách 2:** Upload qua Web UI → click nút 📄 → kéo thả file PDF

**Cách 3:** API trực tiếp:
```bash
curl -X POST http://localhost:8000/api/index-pdf \
  -F "file=@company_policy.pdf"
```

---

## 🌐 Nhúng Widget vào Website

Thêm 1 dòng vào trước `</body>`:

```html
<script
  src="./embed-widget/widget.js"
  data-api="http://localhost:8000"
  data-title="AI Assistant"
  data-color="#6366f1"
  data-model="gpt-4o-mini"
></script>
```

### Tùy chỉnh Widget

| Attribute | Mặc định | Mô tả |
|-----------|----------|-------|
| `data-api` | `http://localhost:8000` | URL backend API |
| `data-title` | `AI Assistant` | Tiêu đề widget |
| `data-color` | `#6366f1` | Màu chủ đạo (hex) |
| `data-model` | `gpt-4o-mini` | Model AI |
| `data-welcome` | (mặc định) | Lời chào mừng |
| `data-placeholder` | (mặc định) | Placeholder input |
| `data-position` | `bottom-right` | Vị trí: `bottom-right`, `bottom-left` |

### JavaScript API

```javascript
window.AIWidget.open()           // Mở widget
window.AIWidget.close()          // Đóng widget
window.AIWidget.send("Xin chào") // Gửi tin nhắn tự động
window.AIWidget.setModel("gpt-4o") // Đổi model
```

---

## 📡 API Endpoints

| Method | Endpoint | Mô tả |
|--------|---------|-------|
| GET | `/api/health` | Health check |
| POST | `/api/chat` | Chat (SSE Stream) |
| POST | `/api/index-pdf` | Upload & index PDF |
| GET | `/api/kb-stats` | Thống kê Knowledge Base |
| DELETE | `/api/kb` | Xóa Knowledge Base |

### SSE Event Format

```json
{"type": "text",        "content": "Hôm nay trời đẹp..."}
{"type": "tool_call",   "name": "get_weather", "args": {"location": "Hà Nội"}}
{"type": "tool_result", "name": "get_weather", "result": {"temperature": 28}}
{"type": "done"}
{"type": "error",       "message": "..."}
```

---

## 🏗️ Kiến Trúc Hệ Thống

```
[ User (Website / Widget) ]
          │
          ▼ HTTP POST /api/chat (SSE Stream)
[ FastAPI Server ] ◄── Retrieval ──► [ ChromaDB Vector Store ]
          │                           (File PDF Internal Docs)
          ▼ Prompt + Memory + Tools
[ LLM Engine (GPT-4o / Claude) ]
          │
          ├─► Tool Call → Execute Python → Return JSON → LLM
          │
          └─► Stream Text → SSE → Widget
```

---

## 🧩 Models Hỗ Trợ

**OpenAI:**
- `gpt-4o` – Mạnh nhất, đa năng
- `gpt-4o-mini` – Nhanh, tiết kiệm chi phí *(khuyến nghị)*
- `gpt-3.5-turbo` – Siêu nhanh, rẻ nhất

**Anthropic (Claude):**
- `claude-3-5-sonnet-20241022` – Tốt nhất về code & analysis
- `claude-3-haiku-20240307` – Nhanh và tiết kiệm

---

## ☁️ Deployment (Module 7)

### Render.com (Backend)
1. Push code lên GitHub
2. Tạo Web Service mới trên Render
3. Build command: `pip install -r requirements.txt`
4. Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Thêm environment variables (OPENAI_API_KEY, v.v.)

### Vercel (Frontend Widget)
1. Đặt `widget.js` và `demo_embed.html` vào thư mục public
2. `vercel --prod`

---

## 👨‍💻 Tác Giả

Workshop **"Build Your Own AI Assistant"**
- **AnhNH136** – AI Architecture & Backend
- **HungNQ** – Frontend & Widget SDK

---

*Được tạo trong workshop thực hành. Happy coding! 🚀*
