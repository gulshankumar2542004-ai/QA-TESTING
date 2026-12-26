/* QA Sentinel — sign-in / sign-up experience. */

import { api, applyTheme, bindThemeToggles, esc, icon, openModal, setUser, state, themeToggle, toast } from "./core.js";

let mode = "signin"; // signin | signup
let googleScriptLoading = null;

function googleLogo() {
  return `<svg width="17" height="17" viewBox="0 0 48 48" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.9 2.4 30.4 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.2C12.4 13.6 17.7 9.5 24 9.5Z"/><path fill="#4285F4" d="M46.1 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.4c-.5 2.9-2.2 5.3-4.7 7l7.7 6c4.4-4.1 6.7-10.2 6.7-17.5Z"/><path fill="#FBBC05" d="M10.5 28.6A14.5 14.5 0 0 1 9.7 24c0-1.6.3-3.1.8-4.6l-7.9-6.2A24 24 0 0 0 0 24c0 3.9.9 7.5 2.6 10.8l7.9-6.2Z"/><path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.9l-7.7-6c-2.1 1.4-4.9 2.3-8.2 2.3-6.3 0-11.6-4.1-13.5-9.8l-7.9 6.2C6.5 42.6 14.6 48 24 48Z"/></svg>`;
}

function googleButton() {
  return `<button class="btn btn-block" data-google>
      ${googleLogo()}<span>Continue with Google</span>
    </button>`;
}

export function renderAuthShell(inner) {
  document.getElementById("root").innerHTML = `
  <div class="auth">
    <section class="auth-brand">
      <div class="mark">
        <div class="rail-mark">QS</div>
        <span>qa&nbsp;sentinel&nbsp;/&nbsp;field&nbsp;unit</span>
      </div>
      <div>
        <p class="eyebrow" style="color:var(--accent);opacity:1">Automated testing · evidence-first</p>
        <h2>Test the flow.<br/>Then explain<br/><em>why it broke.</em></h2>
        <p>Generate cases from requirements, execute them in a real browser, and get root-cause
           suggestions built only from what the run actually captured.</p>
        <div class="auth-features">
          <div class="auth-feature"><b>01</b><span>Requirements in, reviewable test steps out.</span></div>
          <div class="auth-feature"><b>02</b><span>Playwright executes; nothing runs before you approve it.</span></div>
          <div class="auth-feature"><b>03</b><span>Console, network and screenshot evidence, every failure.</span></div>
        </div>
      </div>
      <div class="auth-foot">QA Sentinel · deterministic runs · sqlite ledger</div>
    </section>
    <section class="auth-panel">
      <div class="auth-card">${inner}</div>
    </section>
  </div>`;
  bindThemeToggles(document);
}

function strength(password) {
  let score = 0;
  if (password.length >= 8) score += 1;
  if (password.length >= 12) score += 1;
  if (/[0-9]/.test(password) && /[a-zA-Z]/.test(password)) score += 1;
  if (/[^a-zA-Z0-9]/.test(password)) score += 1;
  return Math.min(score, 4);
}

export function renderAuth() {
  const config = state.authConfig || {};
  const isSignup = mode === "signup";
  renderAuthShell(`
    <p class="eyebrow">${isSignup ? "Create your workspace" : "QA workspace"}</p>
    <h1>${isSignup ? "Start a testing desk" : "Welcome back"}</h1>
    <p class="sub">${
      isSignup
        ? "Sign up with an email address or a phone number — whichever your team uses."
        : "Sign in with the email or phone number attached to your account."
    }</p>

    <div class="seg" role="tablist" aria-label="Authentication mode">
      <button role="tab" aria-selected="${!isSignup}" data-mode="signin">Sign in</button>
      <button role="tab" aria-selected="${isSignup}" data-mode="signup">Create account</button>
    </div>

    <form class="form-grid" id="auth-form" novalidate>
      ${
        isSignup
          ? `<div class="field">
              <label for="name">Full name</label>
              <input class="input" id="name" name="name" autocomplete="name" placeholder="Ravi Sharma" required />
            </div>
            <div class="form-grid two">
              <div class="field">
                <label for="email">Email</label>
                <input class="input" id="email" name="email" type="email" autocomplete="email" placeholder="you@studio.dev" />
              </div>
              <div class="field">
                <label for="phone">Phone</label>
                <input class="input" id="phone" name="phone" type="tel" autocomplete="tel" placeholder="+91 98765 43210" />
              </div>
            </div>
            <p class="hint" style="margin:-6px 0 0">Use one, or both. Either can be used to sign in later.</p>`
          : `<div class="field">
              <label for="identifier">Email or phone number</label>
              <input class="input" id="identifier" name="identifier" autocomplete="username"
                     placeholder="you@studio.dev or +91 98765 43210" required />
            </div>`
      }

      <div class="field">
        <label for="password">Password</label>
        <input class="input" id="password" name="password" type="password"
               autocomplete="${isSignup ? "new-password" : "current-password"}"
               placeholder="${isSignup ? "At least 8 characters" : "Your password"}" required />
        <div id="pw-wrap" class="${isSignup ? "" : "hide"}">
          <div class="pw-meter" data-score="0" id="pw-meter"><i></i><i></i><i></i><i></i></div>
          <p class="hint" id="pw-hint">Mix letters, digits and a symbol.</p>
        </div>
      </div>

      <div id="auth-error" class="alert hide" role="alert"></div>

      <button class="btn btn-primary btn-block" type="submit" id="auth-submit">
        ${isSignup ? "Create account" : "Sign in"} ${icon.arrow}
      </button>
    </form>

    <div class="divider">or</div>

    <div class="google-slot" id="google-slot">
      ${config.google_client_id ? `<div id="gsi-button" style="min-height:40px"></div>` : googleButton()}
    </div>
    <p class="google-note">
      ${
        config.google_client_id
          ? "Google Sign-In verifies your ID token on the server."
          : config.google_demo_enabled
          ? "Demo Google identity — no client configured. Set <code>GOOGLE_CLIENT_ID</code> to use a real Google account."
          : "Google Sign-In is disabled until <code>GOOGLE_CLIENT_ID</code> is configured."
      }
    </p>

    <div class="demo-accounts" id="demo-accounts">
      <p class="eyebrow" style="font-size:11.5px;text-transform:uppercase;letter-spacing:.14em">Demo accounts (pre-seeded)</p>
      <div class="demo-list" id="demo-list"><div class="skeleton" style="width:100%;height:14px;margin:6px 0"></div></div>
    </div>

    <div class="row" style="justify-content:space-between;margin-top:26px">
      ${themeToggle()}
      <button class="btn btn-ghost btn-sm" data-demo-sandbox>Try the sandbox</button>
    </div>
  `);

  const form = document.getElementById("auth-form");
  const errorBox = document.getElementById("auth-error");
  const submit = document.getElementById("auth-submit");

  const showError = (message, requestId) => {
    errorBox.className = "alert";
    errorBox.innerHTML = `<span>${esc(message)}</span>${
      requestId ? `<code style="margin-left:auto">${esc(requestId)}</code>` : ""
    }`;
  };

  document.querySelectorAll("[data-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      mode = button.dataset.mode;
      renderAuth();
    });
  });

  const passwordInput = document.getElementById("password");
  passwordInput.addEventListener("input", () => {
    const meter = document.getElementById("pw-meter");
    if (meter) meter.dataset.score = String(strength(passwordInput.value));
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.className = "alert hide";
    submit.disabled = true;
    submit.textContent = isSignup ? "Creating account…" : "Signing in…";
    try {
      let payload;
      if (isSignup) {
        const name = document.getElementById("name").value.trim();
        const email = document.getElementById("email").value.trim();
        const phone = document.getElementById("phone").value.trim();
        if (name.length < 2) throw new Error("Add your full name.");
        if (!email && !phone) throw new Error("Add an email address or a phone number.");
        payload = await api("/auth/signup", {
          method: "POST",
          body: { name, email: email || null, phone: phone || null, password: passwordInput.value },
        });
        toast(`Welcome aboard, ${payload.user.name.split(" ")[0]}.`);
      } else {
        payload = await api("/auth/login", {
          method: "POST",
          body: {
            identifier: document.getElementById("identifier").value.trim(),
            password: passwordInput.value,
          },
        });
        toast("Signed in. Session secured.");
      }
      setUser(payload.user);
    } catch (error) {
      showError(error.message, error.requestId);
      submit.disabled = false;
      submit.innerHTML = `${isSignup ? "Create account" : "Sign in"} ${icon.arrow}`;
    }
  });

  const googleSlot = document.getElementById("google-slot");
  if (config.google_client_id) {
    initGoogle(config.google_client_id, showError);
  } else {
    const button = googleSlot.querySelector("[data-google]");
    if (button) {
      button.addEventListener("click", async () => {
        if (!config.google_demo_enabled) {
          openModal({
            title: "Google Sign-In not configured",
            body: `<p style="margin:0 0 10px">Add OAuth credentials to enable real Google accounts:</p>
              <ol style="margin:0;padding-left:18px;font-size:13px;color:var(--muted)">
                <li>Create an OAuth client in Google Cloud Console.</li>
                <li>Add this origin to the authorised JavaScript origins.</li>
                <li>Set <code>GOOGLE_CLIENT_ID</code> in your environment and restart.</li>
              </ol>`,
          });
          return;
        }
        button.disabled = true;
        try {
          const payload = await api("/auth/google/demo", { method: "POST" });
          toast("Signed in with the demo Google identity.");
          setUser(payload.user);
        } catch (error) {
          showError(error.message, error.requestId);
          button.disabled = false;
        }
      });
    }
  }

  document.querySelector("[data-demo-sandbox]").addEventListener("click", () => {
    openModal({
      title: "About the sandbox",
      body: `<p style="margin:0 0 10px">QA Sentinel ships a small storefront at <code>/sandbox/</code>
        with two deliberate defects. It is a real page executed by a real browser, so you can
        watch pass and fail evidence appear without pointing the tool at your own product.</p>
        <p style="margin:0;color:var(--muted);font-size:13px">Create an account first — the sandbox is
        seeded per user, and runs are recorded against it.</p>`,
      footer: `<button class="btn btn-primary" data-close>Got it</button>`,
    });
  });

  fetchDemoAccounts();
  bindThemeToggles(document);
}

async function fetchDemoAccounts() {
  const list = document.getElementById("demo-list");
  if (!list) return;
  try {
    const { demo_accounts } = await api("/auth/demo-accounts");
    list.innerHTML = demo_accounts
      .map(
        (acc) => `<div class="demo-row">
          <div class="demo-acc">
            <div class="demo-name">${esc(acc.name)}</div>
            <div class="demo-email">${esc(acc.email)}</div>
          </div>
          <div class="demo-pw">${esc(acc.password)}</div>
        </div>`
      )
      .join("");
  } catch {
    list.innerHTML = `<div class="muted" style="font-size:12px">Demo accounts unavailable.</div>`;
  }
}
function loadGoogleScript() {
  if (window.google && window.google.accounts) return Promise.resolve();
  if (googleScriptLoading) return googleScriptLoading;
  googleScriptLoading = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = resolve;
    script.onerror = () => reject(new Error("Google script blocked."));
    document.head.appendChild(script);
  });
  return googleScriptLoading;
}

async function initGoogle(clientId, showError) {
  try {
    await loadGoogleScript();
    const target = document.getElementById("gsi-button");
    if (!target) return;
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: async (response) => {
        try {
          const payload = await api("/auth/google", { method: "POST", body: { credential: response.credential } });
          toast("Signed in with Google.");
          setUser(payload.user);
        } catch (error) {
          showError(error.message, error.requestId);
        }
      },
    });
    window.google.accounts.id.renderButton(target, {
      theme: document.documentElement.dataset.theme === "dark" ? "filled_black" : "outline",
      size: "large",
      shape: "rectangular",
      text: "continue_with",
      width: 340,
    });
  } catch {
    const slot = document.getElementById("google-slot");
    if (slot) {
      slot.innerHTML = `<button class="btn btn-block" disabled>${googleLogo()}<span>Google unavailable</span></button>`;
      showError("Google Sign-In could not load. Use email or phone to continue.");
    }
  }
}

export function signOutHandler() {
  return async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      /* session may already be gone */
    }
    setUser(null);
    mode = "signin";
    toast("Signed out.");
  };
}

export function resetAuthMode() {
  mode = "signin";
}

export function paintAuthTheme() {
  applyTheme(document.documentElement.dataset.theme || "light", false);
}
