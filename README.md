# QA Sentinel

AI-assisted website testing: generate test cases from requirements, execute them
in a real Chromium browser with Playwright, then investigate failures using the
evidence that was actually collected (step log, console output, network
responses, screenshot) instead of guesswork.

## What is in the box

| Area | Implementation |
| --- | --- |
| API | FastAPI + Uvicorn (`app/`) |
| Storage | SQLite (WAL), auto-migrated on boot (`data/qa_sentinel.db`) |
| Browser engine | Playwright Chromium, deterministic context (fixed viewport, UTC, reduced motion) |
| Test generation | LLM engine when `OPENAI_API_KEY` is set, deterministic requirement parser otherwise |
| Failure analysis | Rule engine over collected evidence, optionally enriched by the LLM |
| Reports | Self-contained HTML (screenshots embedded) + JSON |
| UI | Hand-built responsive SPA (`web/`) with light/dark themes |
| Auth | Email or phone + password, HTTP-only session cookies, Google Sign-In |
| Trackbacks | `audit_log` (who did what) and `error_log` (unhandled tracebacks + request ids) |

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium   # real browser runs
cp .env.example .env                              # optional
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000>. API docs live at `/api/docs`.

On minimal Linux images where `playwright install-deps` cannot run (no root),
`scripts/fetch-browser-deps.sh` extracts the required shared libraries into
`runtime/sysroot`; `app/config.py` puts that sysroot on `LD_LIBRARY_PATH`
automatically, so Chromium still launches. `run.sh` orchestrates all of the
above (it uses `PORT`, default 8000).

## Configuration

All optional — see `.env.example`.

* `GOOGLE_CLIENT_ID` — enables real Google Sign-In (Google Identity Services).
  Without it the sign-in card offers a clearly labelled **demo** identity so the
  flow can still be exercised locally.
* `OPENAI_API_KEY` + `OPENAI_BASE_URL` + `LLM_MODEL` — any OpenAI-compatible
  endpoint. Without a key everything still works: generation falls back to the
  deterministic parser and analysis stays on the rule engine.
* `PLAYWRIGHT_TIMEOUT_MS`, `HEADLESS`, `COOKIE_SECURE`, `SESSION_TTL_HOURS`, `PORT`.

The seeded sandbox project points the browser engine at loopback, so runs work
even when you open the UI through a proxy or preview hostname.

## Try it in 20 seconds

1. Create an account (or use the demo Google identity).
2. On the dashboard press **Load sandbox project**.
3. Open the project → **Run approved suite**. The bundled demo storefront at
   `/sandbox/` has two genuine defects, so you get real passes and real failures
   with evidence and root-cause suggestions.
4. Open a failed result, then download the report.

## Design rules honoured

* Only `approved` test cases execute.
* Results come from the browser, never from the model. The LLM only writes test
  *plans* and explains *collected* evidence.
* Every mutation is session-authenticated, ownership-checked and audit logged.
* Passwords use PBKDF2-SHA256 (210k rounds); sessions are random 320-bit tokens
  stored hashed.

## Layout

```
app/
  config.py db.py dependencies security.py main.py
  routers/   auth.py projects.py tests.py runs.py insights.py
  services/  runner.py generator.py analyzer.py reporter.py llm.py
web/
  index.html  static/app.css  static/js/*.js  sandbox/index.html
```
