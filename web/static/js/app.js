/* QA Sentinel — app shell, router and bootstrap. */

import {
  api,
  bindThemeToggles,
  esc,
  icon,
  initTheme,
  onAuthChange,
  setUser,
  startLoading,
  state,
  stopLoading,
  toast,
  themeToggle,
} from "./core.js";
import { renderAuth, resetAuthMode, signOutHandler } from "./auth.js";
import * as V from "./views.js";

const NAV = [
  { key: "dashboard", label: "Desk", hash: "#/dashboard", icon: icon.gauge },
  { key: "projects", label: "Projects", hash: "#/projects", icon: icon.folder },
  { key: "runs", label: "Runs", hash: "#/runs", icon: icon.play },
  { key: "activity", label: "Activity", hash: "#/activity", icon: icon.pulse },
  { key: "account", label: "Account", hash: "#/account", icon: icon.user },
];

const VIEWS = {
  dashboard: V.Dashboard,
  projects: V.Projects,
  project: V.Project,
  runs: V.Runs,
  run: V.Run,
  activity: V.Activity,
  account: V.Account,
};

let currentView = null;
let mobileNavOpen = false;

function parseRoute() {
  const raw = (window.location.hash || "#/dashboard").replace(/^#/, "");
  const parts = raw.split("/").filter(Boolean);
  if (parts[0] === "projects" && parts[1]) return { name: "project", params: { id: parts[1] }, nav: "projects" };
  if (parts[0] === "projects") return { name: "projects", params: {}, nav: "projects" };
  if (parts[0] === "runs" && parts[1]) return { name: "run", params: { id: parts[1] }, nav: "runs" };
  if (parts[0] === "runs") return { name: "runs", params: {}, nav: "runs" };
  if (parts[0] === "activity") return { name: "activity", params: {}, nav: "activity" };
  if (parts[0] === "account") return { name: "account", params: {}, nav: "account" };
  return { name: "dashboard", params: {}, nav: "dashboard" };
}

function navHtml() {
  return NAV.map(
    (item) => `<a class="nav-btn" href="${item.hash}" data-nav="${item.key}">
      ${item.icon}<span>${esc(item.label)}</span>
    </a>`
  ).join("");
}

function shellHtml() {
  const user = state.user || {};
  const avatar = user.avatar_url
    ? `<img src="${esc(user.avatar_url)}" alt="" referrerpolicy="no-referrer" />`
    : esc(
        String(user.name || "?")
          .split(/\s+/)
          .slice(0, 2)
          .map((part) => part[0] || "")
          .join("")
          .toUpperCase() || "?"
      );

  document.getElementById("root").innerHTML = `
    <div class="shell">
      <aside class="rail" aria-label="Primary">
        <a href="#/dashboard" class="rail-mark" aria-label="QA Sentinel home">QS</a>
        <div class="rail-word">qa sentinel</div>
        <nav class="rail-nav">${navHtml()}</nav>
        <div class="rail-foot">
          ${themeToggle()}
          <a class="rail-avatar" href="#/account" title="${esc(user.name || "")}">${avatar}</a>
          <button class="btn btn-ghost btn-sm btn-icon" data-sign-out title="Sign out" aria-label="Sign out">${icon.back}</button>
        </div>
      </aside>

      <main class="main">
        <header class="topbar">
          <button class="btn btn-ghost btn-sm btn-icon" data-menu aria-label="Open navigation">${icon.menu}</button>
          <a href="#/dashboard" class="rail-mark" style="width:32px;height:32px;font-size:14px">QS</a>
          <span class="eyebrow" style="margin-left:2px">qa sentinel</span>
          <span class="spacer"></span>
          ${themeToggle()}
          <a class="rail-avatar" href="#/account" style="width:32px;height:32px;font-size:12px">${avatar}</a>
        </header>
        <div class="canvas" id="canvas" role="main"></div>
      </main>
    </div>`;

  bindThemeToggles(document);
  document.querySelector("[data-sign-out]")?.addEventListener("click", signOutHandler());
  document.querySelector("[data-menu]")?.addEventListener("click", openMobileNav);
}

function openMobileNav() {
  if (mobileNavOpen) return;
  mobileNavOpen = true;
  const user = state.user || {};
  const sheet = document.createElement("div");
  sheet.className = "mobile-nav";
  sheet.innerHTML = `<div class="mobile-nav-inner" role="dialog" aria-label="Navigation">
    <div class="row" style="padding:6px 6px 12px">
      <div class="rail-avatar">${esc((user.name || "?").slice(0, 2).toUpperCase())}</div>
      <div><div style="font-weight:600;font-size:13.5px">${esc(user.name || "")}</div>
      <div class="mono muted" style="font-size:10.5px">${esc(user.email || user.phone || "")}</div></div>
      <span class="spacer"></span>
      <button class="btn btn-ghost btn-sm btn-icon" data-close aria-label="Close navigation">${icon.x}</button>
    </div>
    ${navHtml()}
    <button class="nav-btn" data-sign-out style="color:var(--crit)">${icon.back}<span>Sign out</span></button>
  </div>`;
  document.body.appendChild(sheet);
  const close = () => {
    sheet.remove();
    mobileNavOpen = false;
  };
  sheet.addEventListener("click", (event) => {
    if (event.target === sheet || event.target.closest("[data-close]")) close();
    if (event.target.closest("[data-nav]")) close();
    if (event.target.closest("[data-sign-out]")) {
      close();
      signOutHandler()();
    }
  });
}

function markActive(navKey) {
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === navKey) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

async function route() {
  if (!state.user) return;
  const parsed = parseRoute();
  state.route = parsed;
  markActive(parsed.nav);
  const canvas = document.getElementById("canvas");
  if (!canvas) return;
  try {
    currentView?.teardown?.();
  } catch {
    /* view cleanup must not block navigation */
  }
  currentView = VIEWS[parsed.name] || VIEWS.dashboard;
  startLoading();
  canvas.innerHTML = `<div class="stack" style="max-width:520px;padding:28px 0">
    <div class="skeleton" style="width:38%;height:10px"></div>
    <div class="skeleton" style="width:64%;height:30px"></div>
    <div class="skeleton" style="width:88%"></div>
    <div class="skeleton" style="width:76%"></div>
  </div>`;
  try {
    const html = await currentView.render(parsed);
    canvas.innerHTML = html;
    currentView.mount?.(canvas, { signOut: signOutHandler() });
    bindThemeToggles(canvas);
  } catch (error) {
    if (error.status === 401) {
      setUser(null);
      return;
    }
    canvas.innerHTML = `<div class="empty" style="margin-top:40px">
      <div class="empty-mark">request failed</div>
      <h3>${esc(error.status ? `Error ${error.status}` : "Could not load this view")}</h3>
      <p>${esc(error.message)}</p>
      ${error.requestId ? `<p class="mono muted" style="font-size:11px">reference ${esc(error.requestId)}</p>` : ""}
      <button class="btn btn-primary" onclick="location.reload()">Retry</button>
    </div>`;
  } finally {
    stopLoading();
  }
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
}

function renderShell() {
  shellHtml();
  route();
}

async function boot() {
  initTheme();
  try {
    const [me, meta, authConfig] = await Promise.all([
      api("/auth/me"),
      api("/meta"),
      api("/auth/config"),
    ]);
    state.user = me.user;
    state.meta = meta;
    state.authConfig = authConfig;
  } catch {
    state.meta = { ai: {}, engine: { ready: false }, version: "1.0.0", environment: "unknown" };
    state.authConfig = { google_demo_enabled: false };
  }
  if (state.user) renderShell();
  else {
    resetAuthMode();
    renderAuth();
  }
}

onAuthChange((user) => {
  if (user) {
    resetAuthMode();
    if (!document.querySelector(".shell")) renderShell();
    else {
      shellHtml();
      route();
    }
  } else {
    resetAuthMode();
    renderAuth();
  }
});

window.addEventListener("hashchange", route);
document.addEventListener("qs:theme", () => {
  const account = state.route?.name === "account";
  if (account) route();
});

boot();
