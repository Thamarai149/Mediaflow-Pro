/* ==========================================================
   MediaFlow Pro - Shared API Client, Auth & UI Helpers
   ========================================================== */

const MediaFlowAPI = (() => {
  const TOKEN_KEY = "mediaflow_jwt_token";
  const USER_KEY = "mediaflow_user";
  const THEME_KEY = "mediaflow_theme";
  const PREFS_KEY = "mediaflow_prefs";

  // Same-origin API when served over HTTP/HTTPS (Render, localhost:8000); fallback for file:// or Live Server (:5500).
  const BASE_URL =
    window.location.protocol.startsWith("http") && window.location.port !== "5500"
      ? ""
      : "http://127.0.0.1:8000";

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  function setSession(token, user) {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
  }

  function clearSession() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  }

  function getUser() {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY) || "null");
    } catch {
      return null;
    }
  }

  function getPrefs() {
    try {
      return Object.assign(
        {
          audioFormat: "mp3",
          audioBitrate: "192k",
          videoQuality: "720p",
          autoQr: false,
        },
        JSON.parse(localStorage.getItem(PREFS_KEY) || "{}")
      );
    } catch {
      return { audioFormat: "mp3", audioBitrate: "192k", videoQuality: "720p", autoQr: false };
    }
  }

  function savePrefs(prefs) {
    localStorage.setItem(PREFS_KEY, JSON.stringify(Object.assign(getPrefs(), prefs)));
  }

  async function request(path, options = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    const isAuthEntry = path.startsWith("/api/auth/login") || path.startsWith("/api/auth/register");
    const token = getToken();
    if (token && !isAuthEntry) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    let res;
    const controller = new AbortController();
    const timeoutMs = options.timeoutMs || (path === "/api/media/info" ? 35000 : 30000);
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      res = await fetch(`${BASE_URL}${path}`, {
        ...options,
        headers,
        signal: controller.signal,
      });
    } catch (err) {
      if (err && err.name === "AbortError") {
        throw new Error("Request timed out. The media source took too long to respond — please try again.");
      }
      const target = BASE_URL || window.location.origin;
      throw new Error(
        BASE_URL
          ? `Cannot connect to local backend (${target}). Make sure Uvicorn is running.`
          : `Cannot connect to backend server (${target}). If the app is waking up on Render, wait a few seconds and try again.`
      );
    } finally {
      clearTimeout(timer);
    }

    let data = null;
    const contentType = res.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      data = await res.json();
    } else {
      data = await res.text();
    }

    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      if (data && typeof data === "object") {
        if (Array.isArray(data.detail)) {
          detail = data.detail.map((e) => e.msg || String(e)).join(" • ");
        } else if (typeof data.detail === "string") {
          detail = data.detail;
        } else if (typeof data.message === "string") {
          detail = data.message;
        }
      }
      throw new Error(detail);
    }
    return data;
  }

  function wsUrl(jobId) {
    if (BASE_URL) {
      return BASE_URL.replace(/^http/, "ws") + `/ws/jobs/${jobId}`;
    }
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    return `${proto}://${window.location.host}/ws/jobs/${jobId}`;
  }

  function watchJob(jobId, onUpdate) {
    let closed = false;
    let pollTimer = null;
    let ws = null;

    const startPolling = () => {
      if (pollTimer || closed) return;
      pollTimer = setInterval(async () => {
        if (closed) {
          clearInterval(pollTimer);
          return;
        }
        try {
          const job = await request(`/api/download/${jobId}`);
          onUpdate(job);
          if (["completed", "failed", "cancelled"].includes(job.status)) {
            closed = true;
            clearInterval(pollTimer);
          }
        } catch {
          clearInterval(pollTimer);
        }
      }, 1000);
    };

    try {
      ws = new WebSocket(wsUrl(jobId));
      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          onUpdate(payload);
          if (["completed", "failed", "cancelled"].includes(payload.status)) {
            closed = true;
            ws.close();
          }
        } catch {
          // ignore malformed frame
        }
      };
      ws.onerror = () => startPolling();
      ws.onclose = () => {
        if (!closed) startPolling();
      };
    } catch {
      startPolling();
    }

    return () => {
      closed = true;
      if (pollTimer) clearInterval(pollTimer);
      if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    };
  }

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (n <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
    return `${(n / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 2)} ${units[i]}`;
  }

  function formatDuration(sec) {
    const total = Math.max(0, Math.floor(Number(sec || 0)));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return iso;
    }
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getTheme() {
    return localStorage.getItem(THEME_KEY) || "dark";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_KEY, theme);
    const icon = document.querySelector("#themeToggle i");
    if (icon) {
      icon.className = theme === "light" ? "fa-solid fa-moon" : "fa-solid fa-sun";
    }
  }

  function toast(message, type = "info") {
    let container = document.getElementById("toastContainer");
    if (!container) {
      container = document.createElement("div");
      container.id = "toastContainer";
      container.className = "toast-container";
      document.body.appendChild(container);
    }
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    const iconMap = {
      success: "fa-circle-check",
      error: "fa-circle-exclamation",
      warning: "fa-triangle-exclamation",
      info: "fa-circle-info",
    };
    el.innerHTML = `<i class="fa-solid ${iconMap[type] || iconMap.info}"></i><span>${escapeHtml(message)}</span>`;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      setTimeout(() => el.remove(), 250);
    }, 3600);
  }

  async function showQrModal(text, title = "Share QR Code") {
    let backdrop = document.getElementById("qrModal");
    if (!backdrop) {
      backdrop = document.createElement("div");
      backdrop.id = "qrModal";
      backdrop.className = "modal-backdrop";
      backdrop.innerHTML = `
        <div class="modal-box">
          <div class="flex justify-between items-center mb-2">
            <h3 id="qrModalTitle" style="font-size:1.05rem;font-weight:700;">QR Code</h3>
            <button class="icon-btn" id="qrModalClose" aria-label="Close"><i class="fa-solid fa-xmark"></i></button>
          </div>
          <div class="qr-frame"><img id="qrModalImg" alt="QR Code" width="210" height="210"/></div>
          <p id="qrModalText" class="text-muted text-sm" style="word-break:break-all;margin-bottom:14px;"></p>
          <a id="qrModalDownload" class="btn btn-primary btn-sm" download="mediaflow-qr.png">
            <i class="fa-solid fa-download"></i> Save QR PNG
          </a>
        </div>`;
      document.body.appendChild(backdrop);
      backdrop.querySelector("#qrModalClose").addEventListener("click", () => backdrop.classList.remove("show"));
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) backdrop.classList.remove("show");
      });
    }
    try {
      const fullUrl = text.startsWith("/") ? `${window.location.origin}${text}` : text;
      const res = await request("/api/qr", {
        method: "POST",
        body: JSON.stringify({ text: fullUrl }),
      });
      backdrop.querySelector("#qrModalTitle").textContent = title;
      backdrop.querySelector("#qrModalImg").src = res.data_url;
      backdrop.querySelector("#qrModalDownload").href = res.data_url;
      backdrop.querySelector("#qrModalText").textContent = fullUrl;
      backdrop.classList.add("show");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  return {
    BASE_URL,
    getToken,
    setSession,
    clearSession,
    getUser,
    getPrefs,
    savePrefs,
    request,
    watchJob,
    formatBytes,
    formatDuration,
    formatDate,
    escapeHtml,
    getTheme,
    applyTheme,
    toast,
    showQrModal,
  };
})();
