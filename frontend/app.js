/**
 * app.js – Frontend SSE Client & Chat Logic
 * ==========================================
 * Xử lý:
 *  - SSE EventSource stream từ FastAPI backend
 *  - Render markdown messages
 *  - Tool badge display (executing / completed / error)
 *  - Auto-resize textarea
 *  - Upload PDF lên knowledge base
 *  - Model selection modal
 */

/* ──────────────────────────────────────────────
   CONFIG
   ────────────────────────────────────────────── */
const API_BASE = "http://localhost:8000";

const MODELS = [
  { id: "llama-3.3-70b-versatile", name: "Llama 3.3 70B",     icon: "🦙", desc: "Groq · Mien phi · Nhanh · Khuyen dung" },
  { id: "llama-3.1-8b-instant",    name: "Llama 3.1 8B",      icon: "⚡", desc: "Groq · Sieu nhanh · Mien phi" },
  { id: "mixtral-8x7b-32768",      name: "Mixtral 8x7B",      icon: "🌀", desc: "Groq · Context 32k · Mien phi" },
  { id: "gpt-4o-mini",             name: "GPT-4o Mini",       icon: "✨", desc: "OpenAI · Can credits" },
  { id: "gpt-4o",                  name: "GPT-4o",            icon: "🧠", desc: "OpenAI · Thong minh nhat" },
  { id: "claude-3-5-sonnet-20241022", name: "Claude 3.5 Sonnet", icon: "🎭", desc: "Anthropic · Can API key" },
];

const TOOL_CONFIG = {
  get_weather:          { icon: "🌤️", label: "Tra cứu thời tiết" },
  calculate:            { icon: "🧮", label: "Tính toán" },
  search_knowledge_base:{ icon: "📚", label: "Tìm trong tài liệu" },
  get_current_datetime: { icon: "🕒", label: "Xem giờ hiện tại" },
};

/* ──────────────────────────────────────────────
   STATE
   ────────────────────────────────────────────── */
let chatHistory = [];
let selectedModel = "llama-3.3-70b-versatile";
let isStreaming = false;
let currentController = null;

/* ──────────────────────────────────────────────
   DOM REFERENCES
   ────────────────────────────────────────────── */
const messagesContainer = document.getElementById("messages-container");
const welcomeScreen     = document.getElementById("welcome-screen");
const messageInput      = document.getElementById("message-input");
const sendBtn           = document.getElementById("send-btn");
const modelBtn          = document.getElementById("model-btn");
const modelBtnLabel     = document.getElementById("model-btn-label");
const uploadBtn         = document.getElementById("upload-btn");
const clearBtn          = document.getElementById("clear-btn");
const kbBanner          = document.getElementById("kb-banner");
const kbBannerText      = document.getElementById("kb-banner-text");
const statusDot         = document.getElementById("status-dot");
const statusText        = document.getElementById("status-text");
const toastContainer    = document.getElementById("toast-container");

// Modals
const modelModal        = document.getElementById("model-modal");
const uploadModal       = document.getElementById("upload-modal");
const uploadZone        = document.getElementById("upload-zone");
const uploadFileInput   = document.getElementById("upload-file-input");
const uploadProgress    = document.getElementById("upload-progress");
const uploadProgressText= document.getElementById("upload-progress-text");
const progressFill      = document.getElementById("progress-fill");

/* ──────────────────────────────────────────────
   INIT
   ────────────────────────────────────────────── */
document.addEventListener("DOMContentLoaded", async () => {
  populateModelOptions();
  setupEventListeners();
  await checkHealth();
  await loadKBStats();
  autoResize();
});

/* ──────────────────────────────────────────────
   HEALTH CHECK
   ────────────────────────────────────────────── */
async function checkHealth() {
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    if (res.ok) {
      statusDot.classList.remove("offline");
      statusText.textContent = "Online";
    } else {
      setOffline();
    }
  } catch {
    setOffline();
  }
}

function setOffline() {
  statusDot.classList.add("offline");
  statusText.textContent = "Offline";
}

/* ──────────────────────────────────────────────
   KNOWLEDGE BASE STATS
   ────────────────────────────────────────────── */
async function loadKBStats() {
  try {
    const res = await fetch(`${API_BASE}/api/kb-stats`);
    const data = await res.json();
    if (data.total_chunks > 0) {
      kbBanner.classList.remove("empty");
      kbBannerText.textContent =
        `📚 Knowledge Base: ${data.total_chunks} chunks từ ${data.sources.length} tài liệu (${data.sources.join(", ")})`;
    } else {
      kbBanner.classList.add("empty");
      kbBannerText.textContent = "⚠️ Knowledge Base trống – Upload PDF để AI trả lời dựa trên tài liệu nội bộ";
    }
  } catch {
    kbBanner.classList.add("empty");
    kbBannerText.textContent = "⚠️ Không thể kết nối Knowledge Base";
  }
}

/* ──────────────────────────────────────────────
   SEND MESSAGE
   ────────────────────────────────────────────── */
async function sendMessage(text) {
  const userText = (text || messageInput.value).trim();
  if (!userText) return;

  // Neu dang stream -> huy stream cu, bat dau cai moi
  if (isStreaming && currentController) {
    currentController.abort();
    isStreaming = false;
  }
  // Clear input
  messageInput.value = "";
  autoResize();

  // Hide welcome screen
  if (welcomeScreen) welcomeScreen.style.display = "none";

  // Add user message
  chatHistory.push({ role: "user", content: userText });
  appendUserMessage(userText);

  // Start streaming
  setStreaming(true);
  const { bubbleEl, badgesEl } = appendAssistantPlaceholder();

  let fullText = "";
  const activeBadges = new Map(); // call_id → badgeEl

  // Use fetch + ReadableStream for better control
  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: chatHistory,
        model: selectedModel,
      }),
      signal: (currentController = new AbortController()).signal,
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop(); // Keep incomplete line

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const jsonStr = line.slice(6).trim();
        if (!jsonStr) continue;

        try {
          const event = JSON.parse(jsonStr);
          handleSSEEvent(event, bubbleEl, badgesEl, activeBadges, (t) => { fullText += t; });
        } catch {}
      }
    }
  } catch (err) {
    if (err.name !== "AbortError") {
      bubbleEl.innerHTML = `<span style="color:var(--accent-danger)">❌ Lỗi kết nối: ${err.message}</span>`;
      showToast("Lỗi kết nối backend. Đảm bảo server đang chạy.", "error");
    }
  } finally {
    // Save assistant message to history
    if (fullText) {
      chatHistory.push({ role: "assistant", content: fullText });
    }
    setStreaming(false);
    addMessageTimestamp(bubbleEl);
  }
}

/* ──────────────────────────────────────────────
   SSE EVENT HANDLER
   ────────────────────────────────────────────── */
function handleSSEEvent(event, bubbleEl, badgesEl, activeBadges, onText) {
  switch (event.type) {
    case "text":
    case "text_delta":
      onText(event.content);
      // Render markdown progressively
      bubbleEl.innerHTML = renderMarkdown(bubbleEl._rawText = (bubbleEl._rawText || "") + event.content);
      bubbleEl.closest(".messages-container")?.scrollTo(0, 99999);
      messagesContainer.scrollTop = messagesContainer.scrollHeight;
      break;

    case "tool_call": {
      const cfg = TOOL_CONFIG[event.name] || { icon: "🔧", label: event.name };
      const badge = createToolBadge("executing", cfg.icon, `${cfg.label}...`, event.args);
      badgesEl.appendChild(badge);
      activeBadges.set(event.call_id, badge);
      messagesContainer.scrollTop = messagesContainer.scrollHeight;
      break;
    }

    case "tool_result": {
      const badge = activeBadges.get(event.call_id);
      if (badge) {
        const cfg = TOOL_CONFIG[event.name] || { icon: "🔧", label: event.name };
        const hasError = event.result?.error;
        updateToolBadge(badge, hasError ? "error" : "completed", cfg.icon, hasError ? `❌ ${event.name}: ${event.result.error}` : `✅ ${cfg.label} hoàn thành`);
      }
      break;
    }

    case "done":
      break;

    case "error":
      bubbleEl.innerHTML += `<br><span style="color:var(--accent-danger);font-size:13px">⚠️ ${event.message}</span>`;
      break;
  }
}

/* ──────────────────────────────────────────────
   TOOL BADGES
   ────────────────────────────────────────────── */
function createToolBadge(state, icon, text, args) {
  const badge = document.createElement("div");
  badge.className = `tool-badge ${state}`;

  const spinner = state === "executing"
    ? `<div class="tool-badge-spinner"></div>`
    : `<span class="tool-badge-icon">${icon}</span>`;

  const argsPreview = args && Object.keys(args).length
    ? `<span style="opacity:0.6; font-size:11px; margin-left:auto">${JSON.stringify(args).slice(0, 60)}</span>`
    : "";

  badge.innerHTML = `${spinner}<span>${text}</span>${argsPreview}`;
  return badge;
}

function updateToolBadge(badge, state, icon, text) {
  badge.className = `tool-badge ${state}`;
  badge.innerHTML = `<span class="tool-badge-icon">${icon}</span><span>${text}</span>`;
}

/* ──────────────────────────────────────────────
   MESSAGE RENDERING
   ────────────────────────────────────────────── */
function appendUserMessage(text) {
  const div = document.createElement("div");
  div.className = "message user";
  div.innerHTML = `
    <div class="msg-avatar">👤</div>
    <div class="msg-content-wrapper">
      <div class="msg-bubble">${escapeHtml(text)}</div>
      <div class="msg-time">${getTimeString()}</div>
    </div>
  `;
  messagesContainer.appendChild(div);
  messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

function appendAssistantPlaceholder() {
  const wrapDiv = document.createElement("div");
  wrapDiv.style.display = "flex";
  wrapDiv.style.flexDirection = "column";
  wrapDiv.style.gap = "8px";

  // Tool badges container
  const badgesEl = document.createElement("div");
  badgesEl.className = "tool-badges";
  wrapDiv.appendChild(badgesEl);

  // Message
  const msgDiv = document.createElement("div");
  msgDiv.className = "message assistant";
  msgDiv.innerHTML = `
    <div class="msg-avatar">🤖</div>
    <div class="msg-content-wrapper">
      <div class="msg-bubble typing-placeholder">
        <div class="typing-dots"><span></span><span></span><span></span></div>
      </div>
    </div>
  `;

  const bubbleEl = msgDiv.querySelector(".msg-bubble");
  bubbleEl._rawText = "";

  wrapDiv.appendChild(msgDiv);
  messagesContainer.appendChild(wrapDiv);
  messagesContainer.scrollTop = messagesContainer.scrollHeight;

  return { bubbleEl, badgesEl };
}

function addMessageTimestamp(bubbleEl) {
  const wrapper = bubbleEl.closest(".msg-content-wrapper");
  if (wrapper && !wrapper.querySelector(".msg-time")) {
    const time = document.createElement("div");
    time.className = "msg-time";
    time.textContent = getTimeString();
    wrapper.appendChild(time);
  }
}

/* ──────────────────────────────────────────────
   MARKDOWN RENDERER (Lightweight)
   ────────────────────────────────────────────── */
function renderMarkdown(text) {
  let html = escapeHtml(text);

  // Code blocks
  html = html.replace(/```(\w+)?\n([\s\S]*?)```/g, (_, lang, code) =>
    `<pre><code class="lang-${lang || "text"}">${code.trim()}</code></pre>`
  );
  // Inline code
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  // Bold
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  // Italic
  html = html.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  // Headers
  html = html.replace(/^### (.+)$/gm, "<h3>$1</h3>");
  html = html.replace(/^## (.+)$/gm, "<h2>$1</h2>");
  html = html.replace(/^# (.+)$/gm, "<h1>$1</h1>");
  // Bullet lists
  html = html.replace(/^\s*[-*] (.+)$/gm, "<li>$1</li>");
  html = html.replace(/(<li>.*<\/li>)/s, "<ul>$1</ul>");
  // Numbered lists
  html = html.replace(/^\d+\. (.+)$/gm, "<li>$1</li>");
  // Line breaks
  html = html.replace(/\n\n/g, "</p><p>");
  html = html.replace(/\n/g, "<br>");
  html = `<p>${html}</p>`;
  // Clean up empty <p> wrapping block elements
  html = html.replace(/<p>(<(?:h[123]|ul|pre)[^>]*>)/g, "$1");
  html = html.replace(/(<\/(?:h[123]|ul|pre)>)<\/p>/g, "$1");

  return html;
}

/* ──────────────────────────────────────────────
   STREAMING STATE
   ────────────────────────────────────────────── */
function setStreaming(active) {
  isStreaming = active;
  sendBtn.disabled = active;

  if (active) {
    sendBtn.innerHTML = "⏹";
    sendBtn.classList.add("streaming");
    sendBtn.title = "Dừng";
    sendBtn.onclick = stopStream;
  } else {
    sendBtn.innerHTML = "➤";
    sendBtn.classList.remove("streaming");
    sendBtn.title = "Gửi";
    sendBtn.onclick = () => sendMessage();
  }
}

function stopStream() {
  if (currentController) {
    currentController.abort();
    currentController = null;
  }
  setStreaming(false);
}

/* ──────────────────────────────────────────────
   MODEL MODAL
   ────────────────────────────────────────────── */
function populateModelOptions() {
  const container = document.getElementById("model-options");
  container.innerHTML = "";
  MODELS.forEach((m) => {
    const div = document.createElement("div");
    div.className = `model-option ${m.id === selectedModel ? "selected" : ""}`;
    div.dataset.modelId = m.id;
    div.innerHTML = `
      <span class="model-icon">${m.icon}</span>
      <div>
        <div class="model-name">${m.name}</div>
        <div class="model-desc">${m.desc}</div>
      </div>
    `;
    div.onclick = () => {
      container.querySelectorAll(".model-option").forEach(el => el.classList.remove("selected"));
      div.classList.add("selected");
      selectedModel = m.id;
    };
    container.appendChild(div);
  });
}

/* ──────────────────────────────────────────────
   PDF UPLOAD
   ────────────────────────────────────────────── */
async function uploadPDF(file) {
  if (!file || !file.name.endsWith(".pdf")) {
    showToast("Vui lòng chọn file .pdf", "error");
    return;
  }

  uploadProgress.style.display = "block";
  uploadProgressText.textContent = `Đang upload "${file.name}"...`;
  progressFill.style.width = "30%";

  const formData = new FormData();
  formData.append("file", file);

  try {
    progressFill.style.width = "70%";
    const res = await fetch(`${API_BASE}/api/index-pdf`, {
      method: "POST",
      body: formData,
    });
    progressFill.style.width = "100%";

    const data = await res.json();
    if (data.success) {
      showToast(`✅ Đã index ${data.chunks_indexed} chunks từ "${file.name}"`, "success");
      closeModal("upload-modal");
      await loadKBStats();
    } else {
      showToast(`Lỗi: ${data.detail || "Upload thất bại"}`, "error");
    }
  } catch (err) {
    showToast(`Lỗi kết nối: ${err.message}`, "error");
  } finally {
    uploadProgress.style.display = "none";
    progressFill.style.width = "0%";
  }
}

/* ──────────────────────────────────────────────
   MODAL HELPERS
   ────────────────────────────────────────────── */
function openModal(id) {
  document.getElementById(id).classList.remove("hidden");
}

function closeModal(id) {
  document.getElementById(id).classList.add("hidden");
}

/* ──────────────────────────────────────────────
   TOAST NOTIFICATIONS
   ────────────────────────────────────────────── */
function showToast(message, type = "info", duration = 4000) {
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  toastContainer.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateX(30px)";
    toast.style.transition = "0.3s ease";
    setTimeout(() => toast.remove(), 300);
  }, duration);
}

/* ──────────────────────────────────────────────
   CLEAR CHAT
   ────────────────────────────────────────────── */
function clearChat() {
  chatHistory = [];
  messagesContainer.innerHTML = "";
  if (welcomeScreen) {
    messagesContainer.appendChild(welcomeScreen);
    welcomeScreen.style.display = "";
  }
  showToast("Đã xóa lịch sử hội thoại", "info", 2000);
}

/* ──────────────────────────────────────────────
   UTILITY HELPERS
   ────────────────────────────────────────────── */
function escapeHtml(text) {
  const d = document.createElement("div");
  d.textContent = text;
  return d.innerHTML;
}

function getTimeString() {
  return new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

function autoResize() {
  messageInput.style.height = "auto";
  messageInput.style.height = Math.min(messageInput.scrollHeight, 180) + "px";
}

/* ──────────────────────────────────────────────
   EVENT LISTENERS
   ────────────────────────────────────────────── */
function setupEventListeners() {
  // Send on Enter (Shift+Enter = newline)
  messageInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  messageInput.addEventListener("input", autoResize);

  // Send button
  sendBtn.addEventListener("click", () => sendMessage());

  // Model button
  modelBtn?.addEventListener("click", () => {
    populateModelOptions();
    openModal("model-modal");
  });

  // Model modal confirm
  document.getElementById("confirm-model")?.addEventListener("click", () => {
    const selected = document.querySelector(".model-option.selected");
    if (selected) {
      selectedModel = selected.dataset.modelId;
      const model = MODELS.find(m => m.id === selectedModel);
      if (modelBtnLabel) modelBtnLabel.textContent = model?.name || selectedModel;
    }
    closeModal("model-modal");
  });

  document.getElementById("cancel-model")?.addEventListener("click", () => closeModal("model-modal"));

  // Upload button
  uploadBtn?.addEventListener("click", () => openModal("upload-modal"));
  document.getElementById("kb-upload-btn")?.addEventListener("click", () => openModal("upload-modal"));

  document.getElementById("cancel-upload")?.addEventListener("click", () => closeModal("upload-modal"));

  // Upload zone click
  uploadZone?.addEventListener("click", () => uploadFileInput?.click());
  uploadFileInput?.addEventListener("change", (e) => {
    if (e.target.files[0]) uploadPDF(e.target.files[0]);
  });

  // Drag & Drop
  uploadZone?.addEventListener("dragover", (e) => {
    e.preventDefault();
    uploadZone.classList.add("drag-over");
  });
  uploadZone?.addEventListener("dragleave", () => uploadZone.classList.remove("drag-over"));
  uploadZone?.addEventListener("drop", (e) => {
    e.preventDefault();
    uploadZone.classList.remove("drag-over");
    const file = e.dataTransfer.files[0];
    if (file) uploadPDF(file);
  });

  // Clear button
  clearBtn?.addEventListener("click", clearChat);

  // Close modals on overlay click
  document.querySelectorAll(".modal-overlay").forEach(overlay => {
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) overlay.classList.add("hidden");
    });
  });

  // Suggestion buttons
  document.querySelectorAll(".suggestion-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const text = btn.dataset.prompt;
      if (text) sendMessage(text);
    });
  });
}
