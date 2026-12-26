"""QA Sentinel — FastAPI application entry point."""

from __future__ import annotations

import logging
import traceback
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import execute, init_db, log_error, log_event, new_id, query_one, utc_now
from .deps import require_client
from .routers import auth, insights, projects, runs, tests
from .security import DEMO_ACCOUNTS, hash_password, purge_expired_sessions

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s :: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(settings.log_dir / "app.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("qa")


def seed_demo_accounts() -> None:
    """Ensure the seeded demo accounts exist so reviewers can sign in without signing up."""
    for account in DEMO_ACCOUNTS:
        existing = query_one(
            "SELECT id FROM users WHERE email=? COLLATE NOCASE", (account["email"],)
        )
        if existing:
            continue
        user_id = new_id("usr")
        execute(
            "INSERT INTO users (id, email, name, password_hash, provider, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (
                user_id,
                account["email"],
                account["name"],
                hash_password(account["password"]),
                "password",
                utc_now(),
            ),
        )
        log_event(
            "account.created",
            user_id,
            "user",
            user_id,
            "provider=password demo=true",
            ip="system",
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_demo_accounts()
    purge_expired_sessions()
    log.info("QA Sentinel %s ready · db=%s · ai=%s", settings.version, settings.database_path, settings.llm_enabled)
    yield


app = FastAPI(
    title="QA Sentinel API",
    version=settings.version,
    description="AI-assisted website testing, failure investigation and reporting.",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def observability(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    request.state.request_id = request_id
    try:
        response = await call_next(request)
    except Exception as exc:  # unhandled error → persisted trackback
        tb = traceback.format_exc()
        log.exception("Unhandled error on %s %s [%s]", request.method, request.url.path, request_id)
        log_error(
            message=f"{exc.__class__.__name__}: {exc}",
            tb=tb,
            request_id=request_id,
            path=request.url.path,
            method=request.method,
            status=500,
            user_id=None,
            ip=request.headers.get("x-forwarded-for", "").split(",")[0].strip(),
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Something broke on our side. The traceback was logged.",
                "request_id": request_id,
            },
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://accounts.google.com https://apis.google.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: blob: https:; "
        "connect-src 'self' https://accounts.google.com; "
        "form-action 'self'; base-uri 'self'"
    )
    if request.url.path.startswith("/api/") and response.status_code < 500:
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# Every mutating route on these routers must present the client marker and a
# same-host Origin header (see deps.require_client). Safe methods pass through.
guarded = [Depends(require_client)]
app.include_router(auth.router)
app.include_router(projects.router, dependencies=guarded)
app.include_router(tests.router, dependencies=guarded)
app.include_router(runs.router, dependencies=guarded)
app.include_router(insights.router, dependencies=guarded)


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True, "app": settings.app_name, "version": settings.version}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(settings.web_dir / "index.html")


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(settings.web_dir / "favicon.svg", media_type="image/svg+xml")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(settings.web_dir / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/demo", include_in_schema=False)
def demo_redirect():
    return RedirectResponse("/sandbox/")


app.mount("/sandbox", StaticFiles(directory=settings.web_dir / "sandbox", html=True), name="sandbox")
app.mount("/static", StaticFiles(directory=settings.web_dir / "static"), name="static")
