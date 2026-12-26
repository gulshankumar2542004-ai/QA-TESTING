"""Runtime configuration for QA Sentinel.

Everything is environment driven so the same code runs locally and on a server
without edits. No secrets are ever written to logs or returned by the API.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _secret_key() -> str:
    """Stable pepper for session tokens, persisted with 0600 permissions."""
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    key_file = BASE_DIR / "data" / "secret.key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        existing = key_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    generated = secrets.token_hex(48)
    key_file.write_text(generated, encoding="utf-8")
    try:
        key_file.chmod(0o600)
    except OSError:
        pass
    return generated


class Settings:
    app_name = "QA Sentinel"
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    is_production = app_env == "production"
    version = "1.0.0"

    base_dir = BASE_DIR
    data_dir = BASE_DIR / "data"
    web_dir = BASE_DIR / "web"
    screenshot_dir = data_dir / "screenshots"
    log_dir = BASE_DIR / "logs"

    database_path = Path(os.getenv("DATABASE_PATH", str(data_dir / "qa_sentinel.db")))
    if not database_path.is_absolute():
        database_path = BASE_DIR / database_path

    secret_key = _secret_key()
    session_ttl_hours = _int("SESSION_TTL_HOURS", 24 * 7)
    cookie_name = "qs_session"
    cookie_secure = _bool("COOKIE_SECURE", False)

    google_client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    # Real Google Sign-In needs a client id. Without one we expose a demo
    # identity that is labelled as such in the UI — never disguised as Google.
    google_demo_enabled = (not google_client_id) and not is_production

    llm_api_key = os.getenv("OPENAI_API_KEY", "").strip()
    llm_base_url = os.getenv("OPENAI_BASE_URL", "https://freebuff.com/api/v1/paid").rstrip("/")
    llm_model = os.getenv("LLM_MODEL", "gpt-4o-mini").strip()
    llm_timeout = _int("LLM_TIMEOUT_SECONDS", 75)

    playwright_timeout_ms = _int("PLAYWRIGHT_TIMEOUT_MS", 15000)
    headless = _bool("HEADLESS", True)
    # Port the app is served on; used to give the bundled sandbox a URL the
    # runner can reach even when the UI is opened through a proxy hostname.
    server_port = _int("PORT", 8000)

    max_projects_per_user = _int("MAX_PROJECTS_PER_USER", 25)
    max_tests_per_project = _int("MAX_TESTS_PER_PROJECT", 120)
    max_generate_count = 12

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key)


settings = Settings()

for _dir in (settings.data_dir, settings.screenshot_dir, settings.log_dir):
    _dir.mkdir(parents=True, exist_ok=True)


def _register_local_sysroot() -> None:
    """Allow Chromium to run on hosts where system libraries are missing.

    ``scripts/fetch-browser-deps.sh`` extracts the required Debian packages into
    ``runtime/sysroot``. When that directory exists we put it on the loader path
    for every child process (including the Playwright browser).
    """
    sysroot = BASE_DIR / "runtime" / "sysroot"
    candidates = [
        sysroot / "usr" / "lib" / "x86_64-linux-gnu",
        sysroot / "lib" / "x86_64-linux-gnu",
        sysroot / "usr" / "lib",
    ]
    existing = [str(path) for path in candidates if path.is_dir()]
    if not existing:
        return
    current = os.environ.get("LD_LIBRARY_PATH", "")
    joined = ":".join(existing + ([current] if current else []))
    os.environ["LD_LIBRARY_PATH"] = joined
    fonts = sysroot / "usr" / "share" / "fonts"
    if fonts.is_dir():
        os.environ.setdefault("XDG_DATA_DIRS", f"{sysroot / 'usr' / 'share'}:/usr/local/share:/usr/share")


_register_local_sysroot()
