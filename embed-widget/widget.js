/**
 * widget.js – AI Assistant Embeddable Widget SDK
 * ================================================
 * Nhúng AI Assistant vào bất kỳ website nào chỉ với 1 dòng:
 *
 *   <script src="widget.js" data-api="http://localhost:8000"></script>
 *
 * Tính năng:
 *  - Floating chat bubble (góc phải màn hình)
 *  - Pop-up chat panel với SSE streaming
 *  - Tool badges tự động
 *  - Page context: tự động gửi URL + Title của trang host
 *  - Unread badge notification
 *  - Tùy chỉnh qua data attributes
 *  - Zero dependencies – hoạt động độc lập, không cần React/Vue
 *  - Shadow DOM để cách ly CSS với trang host
 */

(function () {
  "use strict";

  /* ── Đọc config từ script tag ── */
  const currentScript =
    document.currentScript ||
    (function () {
      const scripts = document.getElementsByTagName("script");
      return scripts[scripts.length - 1];
    })();

  const CONFIG = {
    apiBase:     currentScript.getAttribute("data-api")     || "http://localhost:8000",
    position:    currentScript.getAttribute("data-position") || "bottom-right",
    primaryColor:currentScript.getAttribute("data-color")   || "#6366f1",
    title:       currentScript.getAttribute("data-title")   || "AI Assistant",
    placeholder: currentScript.getAttribute("data-placeholder") || "Hỏi tôi bất kỳ điều gì...",
    welcomeMsg:  currentScript.getAttribute("data-welcome") || "Xin chào! 👋 Tôi có thể giúp gì cho bạn?",
    model:       currentScript.getAttribute("data-model")   || "gpt-4o-mini",
    zIndex:      parseInt(currentScript.getAttribute("data-z-index") || "99999"),
  };

  /* ── Widget CSS (injected into Shadow DOM) ── */
  const WIDGET_CSS = `
    :host {
      all: initial;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }

    /* ─ Bubble Button ─ */
    #wgt-bubble {
      position: fixed;
      ${CONFIG.position.includes("right") ? "right: 24px;" : "left: 24px;"}
      ${CONFIG.position.includes("bottom") ? "bottom: 24px;" : "top: 24px;"}
      width: 60px;
      height: 60px;
      border-radius: 50%;
      background: linear-gradient(135deg, ${CONFIG.primaryColor}, #8b5cf6);
      border: none;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 26px;
      box-shadow: 0 8px 32px rgba(99, 102, 241, 0.5);
      transition: all 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
      z-index: ${CONFIG.zIndex};
      outline: none;
    }

    #wgt-bubble:hover {
      transform: scale(1.1);
      box-shadow: 0 12px 40px rgba(99, 102, 241, 0.7);
    }

    #wgt-bubble.open {
      transform: scale(0.9) rotate(45deg);
    }

    #wgt-bubble-icon { transition: all 0.3s ease; }
    #wgt-bubble.open #wgt-bubble-icon { content: "✕"; }

    /* Unread badge */
    #wgt-unread {
      position: absolute;
      top: -4px;
      right: -4px;
      width: 20px;
      height: 20px;
      border-radius: 50%;
      background: #ef4444;
      color: white;
      font-size: 11px;
      font-weight: 700;
      display: flex;
      align-items: center;
      justify-content: center;
      opacity: 0;
      transform: scale(0);
      transition: all 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
    }
    #wgt-unread.visible { opacity: 1; transform: scale(1); }

    /* ─ Chat Panel ─ */
    #wgt-panel {
      position: fixed;
      ${CONFIG.position.includes("right") ? "right: 24px;" : "left: 24px;"}
      ${CONFIG.position.includes("bottom") ? "bottom: 96px;" : "top: 96px;"}
      width: 380px;
      max-width: calc(100vw - 48px);
      height: 560px;
      max-height: calc(100vh - 120px);
      background: #0f0f1f;
      border: 1px solid rgba(255,255,255,0.1);
      border-radius: 20px;
      box-shadow: 0 24px 80px rgba(0,0,0,0.6), 0 0 60px rgba(99,102,241,0.15);
      display: flex;
      flex-direction: column;
      overflow: hidden;
      z-index: ${CONFIG.zIndex};
      transform: scale(0.85) translateY(20px);
      opacity: 0;
      pointer-events: none;
      transform-origin: ${CONFIG.position.includes("right") ? "bottom right" : "bottom left"};
      transition: all 0.35s cubic-bezier(0.34, 1.56, 0.64, 1);
    }

    #wgt-panel.open {
      transform: scale(1) translateY(0);
      opacity: 1;
      pointer-events: all;
    }

    /* ─ Header ─ */
    #wgt-header {
      padding: 16px 18px;
      background: linear-gradient(135deg, ${CONFIG.primaryColor}22, #8b5cf622);
      border-bottom: 1px solid rgba(255,255,255,0.08);
      display: flex;
      align-items: center;
      gap: 12px;
      flex-shrink: 0;
    }

    #wgt-avatar {
      width: 36px;
      height: 36px;
      border-radius: 10px;
      background: linear-gradient(135deg, ${CONFIG.primaryColor}, #8b5cf6);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 18px;
      box-shadow: 0 0 16px ${CONFIG.primaryColor}66;
      flex-shrink: 0;
    }

    #wgt-title {
      font-size: 15px;
      font-weight: 700;
      color: #f0f0ff;
    }

    #wgt-subtitle {
      font-size: 11.5px;
      color: rgba(240,240,255,0.5);
    }

    #wgt-status {
      margin-left: auto;
      display: flex;
      align-items: center;
      gap: 5px;
      font-size: 11px;
      color: rgba(240,240,255,0.5);
    }

    #wgt-status-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #10b981;
      box-shadow: 0 0 6px #10b981;
      animation: wgt-pulse 2s ease-in-out infinite;
    }

    #wgt-status-dot.offline { background: #ef4444; box-shadow: 0 0 6px #ef4444; animation: none; }

    @keyframes wgt-pulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.5; }
    }

    /* ─ Messages ─ */
    #wgt-messages {
      flex: 1;
      overflow-y: auto;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      scrollbar-width: thin;
      scrollbar-color: rgba(99,102,241,0.3) transparent;
    }

    #wgt-messages::-webkit-scrollbar { width: 4px; }
    #wgt-messages::-webkit-scrollbar-thumb { background: rgba(99,102,241,0.3); border-radius: 2px; }

    .wgt-msg {
      display: flex;
      gap: 8px;
      animation: wgt-msg-in 0.3s ease;
    }

    .wgt-msg.user { flex-direction: row-reverse; }

    @keyframes wgt-msg-in {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
    }

    .wgt-bubble {
      padding: 10px 13px;
      border-radius: 14px;
      font-size: 13.5px;
      line-height: 1.6;
      max-width: 78%;
      word-wrap: break-word;
    }

    .wgt-msg.user .wgt-bubble {
      background: linear-gradient(135deg, ${CONFIG.primaryColor}, #8b5cf6);
      color: white;
      border-bottom-right-radius: 4px;
    }

    .wgt-msg.assistant .wgt-bubble {
      background: rgba(255,255,255,0.05);
      border: 1px solid rgba(255,255,255,0.08);
      color: #e8e8f8;
      border-bottom-left-radius: 4px;
    }

    .wgt-bubble strong { font-weight: 600; }
    .wgt-bubble code {
      font-family: 'Fira Code', monospace;
      font-size: 12px;
      background: rgba(0,0,0,0.3);
      padding: 1px 5px;
      border-radius: 4px;
    }

    .wgt-avatar-sm {
      width: 28px; height: 28px;
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 14px;
      flex-shrink: 0;
      align-self: flex-end;
    }

    .wgt-msg.user .wgt-avatar-sm {
      background: linear-gradient(135deg, ${CONFIG.primaryColor}, #8b5cf6);
    }

    .wgt-msg.assistant .wgt-avatar-sm {
      background: rgba(255,255,255,0.05);
      border: 1px solid rgba(255,255,255,0.1);
    }

    /* Tool badge */
    .wgt-tool-badge {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 6px 10px;
      border-radius: 8px;
      font-size: 11.5px;
      color: rgba(240,240,255,0.6);
      background: rgba(99,102,241,0.08);
      border: 1px solid rgba(99,102,241,0.2);
      margin-bottom: 4px;
      animation: wgt-msg-in 0.25s ease;
    }

    .wgt-tool-badge.done { border-color: rgba(16,185,129,0.3); background: rgba(16,185,129,0.06); color: #10b981; }
    .wgt-tool-badge.error { border-color: rgba(239,68,68,0.3); background: rgba(239,68,68,0.06); color: #ef4444; }

    .wgt-spinner {
      width: 10px; height: 10px;
      border: 2px solid currentColor;
      border-top-color: transparent;
      border-radius: 50%;
      animation: wgt-spin 0.6s linear infinite;
    }

    @keyframes wgt-spin { to { transform: rotate(360deg); } }

    /* Typing dots */
    .wgt-typing {
      display: flex;
      gap: 4px;
      padding: 12px 14px;
      background: rgba(255,255,255,0.05);
      border: 1px solid rgba(255,255,255,0.08);
      border-radius: 14px;
      border-bottom-left-radius: 4px;
      width: fit-content;
    }

    .wgt-typing span {
      width: 6px; height: 6px;
      border-radius: 50%;
      background: ${CONFIG.primaryColor};
      animation: wgt-typing 1.2s ease-in-out infinite;
    }

    .wgt-typing span:nth-child(2) { animation-delay: 0.2s; }
    .wgt-typing span:nth-child(3) { animation-delay: 0.4s; }

    @keyframes wgt-typing {
      0%, 60%, 100% { transform: translateY(0); opacity: 0.4; }
      30% { transform: translateY(-6px); opacity: 1; }
    }

    /* ─ Input Area ─ */
    #wgt-input-area {
      padding: 12px 14px;
      border-top: 1px solid rgba(255,255,255,0.08);
      flex-shrink: 0;
      background: rgba(0,0,0,0.2);
    }

    #wgt-input-wrapper {
      display: flex;
      align-items: flex-end;
      gap: 8px;
      background: rgba(255,255,255,0.06);
      border: 1px solid rgba(255,255,255,0.1);
      border-radius: 14px;
      padding: 9px 10px 9px 14px;
      transition: all 0.2s ease;
    }

    #wgt-input-wrapper:focus-within {
      border-color: ${CONFIG.primaryColor};
      box-shadow: 0 0 0 3px ${CONFIG.primaryColor}22;
    }

    #wgt-input {
      flex: 1;
      background: transparent;
      border: none;
      outline: none;
      color: #f0f0ff;
      font-family: inherit;
      font-size: 13.5px;
      line-height: 1.5;
      resize: none;
      max-height: 100px;
      min-height: 22px;
    }

    #wgt-input::placeholder { color: rgba(240,240,255,0.3); }

    #wgt-send {
      width: 34px; height: 34px;
      border-radius: 50%;
      background: linear-gradient(135deg, ${CONFIG.primaryColor}, #8b5cf6);
      border: none;
      color: white;
      font-size: 15px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: all 0.2s ease;
      flex-shrink: 0;
      box-shadow: 0 0 14px ${CONFIG.primaryColor}66;
    }

    #wgt-send:hover:not(:disabled) {
      transform: scale(1.1);
      box-shadow: 0 0 20px ${CONFIG.primaryColor}99;
    }

    #wgt-send:disabled { opacity: 0.4; cursor: not-allowed; transform: none; box-shadow: none; }

    #wgt-branding {
      text-align: center;
      font-size: 10.5px;
      color: rgba(240,240,255,0.25);
      margin-top: 8px;
    }

    /* ─ Context Banner ─ */
    #wgt-context {
      padding: 6px 14px;
      background: rgba(99,102,241,0.06);
      border-bottom: 1px solid rgba(255,255,255,0.05);
      font-size: 11px;
      color: rgba(240,240,255,0.4);
      display: flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
      overflow: hidden;
      white-space: nowrap;
      text-overflow: ellipsis;
    }
  `;

  /* ── Build Widget HTML ── */
  const TOOL_ICONS = {
  get_current_weather:  "🌤️",
  get_weather:          "🌤️",
  calculate_expression: "🧮",
  calculate:            "🧮",
  search_knowledge_base:"📚",
  get_current_datetime: "🕒",
};

  /* ── Create Shadow Host ── */
  const host = document.createElement("div");
  host.id = "ai-widget-host";
  host.style.cssText = "position:fixed;z-index:0;pointer-events:none;";
  document.body.appendChild(host);

  const shadow = host.attachShadow({ mode: "open" });

  shadow.innerHTML = `
    <style>${WIDGET_CSS}</style>

    <!-- Floating Bubble Button -->
    <button id="wgt-bubble" aria-label="Mở chat AI Assistant" title="${CONFIG.title}">
      <span id="wgt-bubble-icon">🤖</span>
      <div id="wgt-unread" aria-hidden="true"></div>
    </button>

    <!-- Chat Panel -->
    <div id="wgt-panel" role="dialog" aria-modal="true" aria-label="${CONFIG.title}">

      <!-- Header -->
      <div id="wgt-header">
        <div id="wgt-avatar">🤖</div>
        <div>
          <div id="wgt-title">${CONFIG.title}</div>
          <div id="wgt-subtitle">Powered by AI · Tool Calling · RAG</div>
        </div>
        <div id="wgt-status">
          <div id="wgt-status-dot" class="offline"></div>
          <span id="wgt-status-text">Checking</span>
        </div>
      </div>

      <!-- Page Context Banner -->
      <div id="wgt-context">
        🔗 <span id="wgt-context-text">Đang đọc context trang...</span>
      </div>

      <!-- Messages -->
      <div id="wgt-messages" role="log" aria-live="polite">
        <div class="wgt-msg assistant">
          <div class="wgt-avatar-sm">🤖</div>
          <div class="wgt-bubble" id="wgt-welcome-msg">${CONFIG.welcomeMsg}</div>
        </div>
      </div>

      <!-- Input -->
      <div id="wgt-input-area">
        <div id="wgt-input-wrapper">
          <textarea
            id="wgt-input"
            placeholder="${CONFIG.placeholder}"
            rows="1"
            aria-label="Nhập tin nhắn"
          ></textarea>
          <button id="wgt-send" title="Gửi (Enter)" aria-label="Gửi tin nhắn">➤</button>
        </div>
        <div id="wgt-branding">Powered by AI Assistant Workshop</div>
      </div>

    </div>
  `;

  /* ── DOM References inside Shadow ── */
  const $  = (sel) => shadow.querySelector(sel);
  const bubble       = $("#wgt-bubble");
  const panel        = $("#wgt-panel");
  const messages     = $("#wgt-messages");
  const input        = $("#wgt-input");
  const sendBtn      = $("#wgt-send");
  const statusDot    = $("#wgt-status-dot");
  const statusText   = $("#wgt-status-text");
  const unreadBadge  = $("#wgt-unread");
  const contextText  = $("#wgt-context-text");

  /* ── State ── */
  let isOpen      = false;
  let isStreaming = false;
  let chatHistory = [];
  let unreadCount = 0;
  let controller  = null;

  /* ── Page Context ── */
  const pageContext = {
    url:   window.location.href,
    title: document.title,
  };
  contextText.textContent = `📄 ${document.title} · ${window.location.hostname}`;

  /* ── Toggle Panel ── */
  bubble.addEventListener("click", () => {
    isOpen = !isOpen;
    bubble.classList.toggle("open", isOpen);
    panel.classList.toggle("open", isOpen);
    bubble.setAttribute("aria-expanded", isOpen);

    if (isOpen) {
      unreadCount = 0;
      unreadBadge.classList.remove("visible");
      setTimeout(() => input.focus(), 400);
    }
  });

  /* ── Health Check ── */
  async function checkHealth() {
    try {
      const res = await fetch(`${CONFIG.apiBase}/api/health`);
      if (res.ok) {
        statusDot.classList.remove("offline");
        statusText.textContent = "Online";
      } else {
        throw new Error();
      }
    } catch {
      statusDot.classList.add("offline");
      statusText.textContent = "Offline";
    }
  }

  /* ── Send Message ── */
  async function sendMessage() {
    const text = input.value.trim();
    if (!text || isStreaming) return;

    input.value = "";
    autoResize();

    chatHistory.push({ role: "user", content: text });
    appendMsg("user", text);

    setStreaming(true);
    const { bubbleEl, badgesEl } = appendAssistant();

    let fullText = "";
    const activeBadges = new Map();

    try {
      const response = await fetch(`${CONFIG.apiBase}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          messages: chatHistory,
          model: CONFIG.model,
          page_context: pageContext,
        }),
        signal: (controller = new AbortController()).signal,
      });

      if (!response.ok) throw new Error(`HTTP ${response.status}`);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop();

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const ev = JSON.parse(line.slice(6));
            handleEvent(ev, bubbleEl, badgesEl, activeBadges, (t) => { fullText += t; });
          } catch {}
        }
      }
    } catch (err) {
      if (err.name !== "AbortError") {
        bubbleEl.innerHTML = `<span style="color:#ef4444">❌ Lỗi: ${err.message}</span>`;
      }
    } finally {
      if (fullText) chatHistory.push({ role: "assistant", content: fullText });
      setStreaming(false);

      if (!isOpen) {
        unreadCount++;
        unreadBadge.textContent = unreadCount;
        unreadBadge.classList.add("visible");
      }
    }
  }

  function handleEvent(ev, bubbleEl, badgesEl, activeBadges, onText) {
    if (ev.type === "text" || ev.type === "text_delta") {
      onText(ev.content);
      bubbleEl._raw = (bubbleEl._raw || "") + ev.content;
      bubbleEl.innerHTML = simpleMarkdown(bubbleEl._raw);
      messages.scrollTop = messages.scrollHeight;
    } else if (ev.type === "tool_call") {
      const icon = TOOL_ICONS[ev.name] || "🔧";
      const badge = createBadge("pending", icon, ev.name.replace(/_/g, " ") + "...");
      badgesEl.appendChild(badge);
      activeBadges.set(ev.call_id, badge);
      messages.scrollTop = messages.scrollHeight;
    } else if (ev.type === "tool_result") {
      const badge = activeBadges.get(ev.call_id);
      if (badge) {
        const icon = TOOL_ICONS[ev.name] || "🔧";
        badge.className = `wgt-tool-badge ${ev.result?.error ? "error" : "done"}`;
        badge.innerHTML = `<span>${icon}</span> ${ev.result?.error ? "❌ Lỗi" : "✅ Xong"}: ${ev.name.replace(/_/g, " ")}`;
      }
    }
  }

  function createBadge(state, icon, text) {
    const el = document.createElement("div");
    el.className = "wgt-tool-badge";
    el.innerHTML = `<div class="wgt-spinner"></div> <span>${icon} ${text}</span>`;
    return el;
  }

  function appendMsg(role, text) {
    const div = document.createElement("div");
    div.className = `wgt-msg ${role}`;
    div.innerHTML = `
      <div class="wgt-avatar-sm">${role === "user" ? "👤" : "🤖"}</div>
      <div class="wgt-bubble">${role === "user" ? escHtml(text) : simpleMarkdown(text)}</div>
    `;
    messages.appendChild(div);
    messages.scrollTop = messages.scrollHeight;
  }

  function appendAssistant() {
    const wrap = document.createElement("div");
    wrap.style.cssText = "display:flex;flex-direction:column;gap:6px;";

    const badgesEl = document.createElement("div");
    badgesEl.style.cssText = "display:flex;flex-direction:column;gap:4px;margin-left:36px;";
    wrap.appendChild(badgesEl);

    const msgDiv = document.createElement("div");
    msgDiv.className = "wgt-msg assistant";
    const bubbleEl = document.createElement("div");
    bubbleEl.className = "wgt-bubble";
    bubbleEl._raw = "";
    bubbleEl.innerHTML = `<div class="wgt-typing"><span></span><span></span><span></span></div>`;
    msgDiv.innerHTML = `<div class="wgt-avatar-sm">🤖</div>`;
    msgDiv.appendChild(bubbleEl);
    wrap.appendChild(msgDiv);

    messages.appendChild(wrap);
    messages.scrollTop = messages.scrollHeight;
    return { bubbleEl, badgesEl };
  }

  function setStreaming(active) {
    isStreaming = active;
    sendBtn.disabled = active;
    sendBtn.innerHTML = active ? "⏹" : "➤";
    if (!active) sendBtn.onclick = sendMessage;
    else sendBtn.onclick = () => { controller?.abort(); setStreaming(false); };
  }

  function autoResize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 100) + "px";
  }

  function escHtml(t) {
    const d = document.createElement("div");
    d.textContent = t;
    return d.innerHTML;
  }

  function simpleMarkdown(text) {
    let h = escHtml(text);
    h = h.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    h = h.replace(/`([^`]+)`/g, "<code>$1</code>");
    h = h.replace(/\n/g, "<br>");
    return h;
  }

  /* ── Input Events ── */
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });
  input.addEventListener("input", autoResize);
  sendBtn.addEventListener("click", sendMessage);

  /* ── Init ── */
  checkHealth();
  setInterval(checkHealth, 30000);

  /* ── Expose global API ── */
  window.AIWidget = {
    open:  () => { if (!isOpen) bubble.click(); },
    close: () => { if (isOpen) bubble.click(); },
    send:  (msg) => { if (!isOpen) bubble.click(); setTimeout(() => { input.value = msg; sendMessage(); }, 450); },
    setModel: (m) => { CONFIG.model = m; },
  };

  console.log(`%c🤖 AI Widget Loaded | API: ${CONFIG.apiBase}`, "color:#6366f1;font-weight:bold;");
})();
