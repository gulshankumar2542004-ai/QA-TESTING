/* QA Sentinel — shared client core: API, DOM helpers, toasts, modals, theme. */

export const state = {
  user: null,
  meta: null,
  authConfig: null,
  route: { name: "dashboard", params: {} },
};

export class ApiError extends Error {
  constructor(message, status, requestId) {
    super(message);
    this.status = status;
    this.requestId = requestId;
  }
}

const listeners = new Set();
export function onAuthChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
export function setUser(user) {
  state.user = user;
  listeners.forEach((fn) => fn(user));
}

export async function api(path, { method = "GET", body } = {}) {
  const options = {
    method,
    headers: { "X-QS-Client": "web" },
    credentials: "same-origin",
  };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(`/api${path}`, options);
  } catch {
    throw new ApiError("Network unreachable. Check your connection and retry.", 0, "");
  }
  let payload = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const detail = payload && payload.detail ? payload.detail : `Request failed (${response.status}).`;
    throw new ApiError(
      typeof detail === "string" ? detail : "That request was rejected.",
      response.status,
      response.headers.get("X-Request-ID") || (payload && payload.request_id) || ""
    );
  }
  return payload;
}

/* --------------------------------------------------------------------- dom */
export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export const icon = {
  gauge: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z"/><path d="M13.4 10.6 19 5"/><path d="M20.4 16.5A9 9 0 1 0 3.6 16.5"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7.5A1.5 1.5 0 0 1 4.5 6h4l2 2.5h7A1.5 1.5 0 0 1 19 10v7a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 3 17V7.5Z"/></svg>`,
  play: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M8 5.5v13l10-6.5-10-6.5Z"/></svg>`,
  list: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/></svg>`,
  pulse: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l2.5-7 4 14L16 12h5"/></svg>`,
  user: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="3.5"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/></svg>`,
  plus: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>`,
  arrow: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`,
  chev: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>`,
  search: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg>`,
  sun: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19"/></svg>`,
  moon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z"/></svg>`,
  bolt: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M13 3 5 14h6l-1 7 8-11h-6l1-7Z"/></svg>`,
  check: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="m5 13 4 4L19 7"/></svg>`,
  x: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg>`,
  download: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v10m0 0 4-4m-4 4-4-4M5 19h14"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V5h6v2M6 7l1 13h10l1-13"/></svg>`,
  back: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 6l-6 6 6 6"/></svg>`,
  menu: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>`,
  info: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/></svg>`,
};

export function initials(name) {
  return String(name || "?")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0] || "")
    .join("")
    .toUpperCase();
}

export function fmtDate(iso, withTime = true) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const base = date.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
  return withTime ? `${base}, ${date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}` : base;
}

export function fmtDuration(ms) {
  const value = Number(ms) || 0;
  if (value < 1000) return `${value}ms`;
  if (value < 60000) return `${(value / 1000).toFixed(1)}s`;
  const minutes = Math.floor(value / 60000);
  const seconds = Math.round((value % 60000) / 1000);
  return `${minutes}m ${seconds}s`;
}

export function statusChip(status) {
  const map = {
    passed: ["chip-pass", "passed"],
    failed: ["chip-fail", "failed"],
    error: ["chip-err", "runner error"],
    running: ["chip-warn", "running"],
    queued: ["chip-quiet", "queued"],
    approved: ["chip-pass", "approved"],
    draft: ["chip-warn", "draft"],
    rejected: ["chip-quiet", "rejected"],
  };
  const [cls, label] = map[status] || ["chip-quiet", String(status || "unknown")];
  return `<span class="chip ${cls}"><i class="chip-dot"></i>${esc(label)}</span>`;
}

export function severityChip(severity) {
  if (!severity) return `<span class="chip chip-quiet">none</span>`;
  return `<span class="chip chip-${esc(severity)}">${esc(severity)}</span>`;
}

/* ------------------------------------------------------------------ toasts */
export function toast(message, { type = "ok", requestId = "" } = {}) {
  let stack = document.querySelector(".toasts");
  if (!stack) {
    stack = document.createElement("div");
    stack.className = "toasts";
    stack.setAttribute("role", "status");
    stack.setAttribute("aria-live", "polite");
    document.body.appendChild(stack);
  }
  const node = document.createElement("div");
  node.className = `toast${type === "error" ? " error" : ""}`;
  node.innerHTML = `<div><div>${esc(message)}</div>${
    requestId ? `<code>ref ${esc(requestId)}</code>` : ""
  }</div>`;
  stack.appendChild(node);
  setTimeout(() => {
    node.style.opacity = "0";
    node.style.transform = "translateY(6px)";
    node.style.transition = "opacity .25s, transform .25s";
    setTimeout(() => node.remove(), 260);
  }, type === "error" ? 6400 : 3400);
}

/* ------------------------------------------------------------------ modals */
export function openModal({ title, body, footer = "", wide = false, onMount }) {
  const backdrop = document.createElement("div");
  backdrop.className = "modal-backdrop";
  backdrop.innerHTML = `
    <div class="modal${wide ? " wide" : ""}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal-head">
        <h2>${esc(title)}</h2>
        <div class="spacer"></div>
        <button class="btn btn-ghost btn-sm btn-icon" data-close aria-label="Close dialog">${icon.x}</button>
      </div>
      <div class="modal-body">${body}</div>
      ${footer ? `<div class="modal-foot">${footer}</div>` : ""}
    </div>`;
  document.body.appendChild(backdrop);
  document.body.style.overflow = "hidden";

  const close = () => {
    backdrop.remove();
    document.body.style.overflow = "";
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (event) => {
    if (event.key === "Escape") close();
    if (event.key === "Tab") {
      const focusables = backdrop.querySelectorAll(
        'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
      );
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  };
  backdrop.addEventListener("mousedown", (event) => {
    if (event.target === backdrop) close();
  });
  backdrop.querySelectorAll("[data-close]").forEach((btn) => btn.addEventListener("click", close));
  document.addEventListener("keydown", onKey);
  if (onMount) onMount(backdrop.querySelector(".modal"));
  const focusTarget = backdrop.querySelector("input, textarea, select, button:not([data-close])");
  if (focusTarget) setTimeout(() => focusTarget.focus(), 40);
  return { close, root: backdrop.querySelector(".modal") };
}

export function confirmDialog({ title, message, confirmLabel = "Confirm", danger = true }) {
  return new Promise((resolve) => {
    const modal = openModal({
      title,
      body: `<p style="margin:0">${esc(message)}</p>`,
      footer: `<button class="btn btn-ghost" data-close>Cancel</button>
        <button class="btn ${danger ? "btn-danger" : "btn-primary"}" data-confirm>${esc(confirmLabel)}</button>`,
    });
    modal.root.querySelector("[data-confirm]").addEventListener("click", () => {
      resolve(true);
      modal.close();
    });
    modal.root.querySelectorAll("[data-close]").forEach((btn) =>
      btn.addEventListener("click", () => resolve(false))
    );
    modal.root.closest(".modal-backdrop").addEventListener("mousedown", (event) => {
      if (event.target.classList.contains("modal-backdrop")) resolve(false);
    });
  });
}

/* ------------------------------------------------------------------- theme */
export function currentTheme() {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

export function applyTheme(theme, persist = true) {
  document.documentElement.dataset.theme = theme;
  if (persist) {
    try {
      localStorage.setItem("qs-theme", theme);
    } catch {
      /* storage may be blocked; the theme still applies */
    }
  }
  document.querySelectorAll("[data-theme-btn]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.themeBtn === theme));
  });
  document.dispatchEvent(new CustomEvent("qs:theme", { detail: theme }));
}

export function initTheme() {
  let stored = null;
  try {
    stored = localStorage.getItem("qs-theme");
  } catch {
    stored = null;
  }
  const preferred = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  applyTheme(stored || preferred, false);
}

export function themeToggle() {
  return `<div class="theme-toggle" role="group" aria-label="Colour theme">
    <button data-theme-btn="light" aria-pressed="${currentTheme() === "light"}" title="Light theme" aria-label="Light theme">${icon.sun}</button>
    <button data-theme-btn="dark" aria-pressed="${currentTheme() === "dark"}" title="Dark theme" aria-label="Dark theme">${icon.moon}</button>
  </div>`;
}

export function bindThemeToggles(root = document) {
  root.querySelectorAll("[data-theme-btn]").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.dataset.themeBtn));
  });
}

/* ---------------------------------------------------------------- progress */
let progressTimer = null;
export function startLoading() {
  let bar = document.querySelector(".loading-bar");
  if (!bar) {
    bar = document.createElement("div");
    bar.className = "loading-bar";
    document.body.appendChild(bar);
  }
  bar.style.opacity = "1";
  bar.style.width = "12%";
  clearInterval(progressTimer);
  progressTimer = setInterval(() => {
    const width = parseFloat(bar.style.width) || 0;
    if (width < 88) bar.style.width = `${width + Math.random() * 9}%`;
  }, 220);
}
export function stopLoading() {
  const bar = document.querySelector(".loading-bar");
  if (!bar) return;
  clearInterval(progressTimer);
  bar.style.width = "100%";
  setTimeout(() => {
    bar.style.opacity = "0";
    setTimeout(() => {
      bar.style.width = "0";
    }, 240);
  }, 160);
}

export function navigate(hash) {
  if (window.location.hash === hash) {
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } else {
    window.location.hash = hash;
  }
}

export function safeArray(value) {
  return Array.isArray(value) ? value : [];
}

export function plural(count, single, many) {
  return `${count} ${count === 1 ? single : many}`;
}
