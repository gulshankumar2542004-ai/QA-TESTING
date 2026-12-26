"""Password hashing, sessions, rate limiting and identity helpers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response

from .config import settings
from .db import execute, get_conn, new_id, query_one, utc_now

PBKDF2_ROUNDS = 210_000
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{6,19}$")


# --------------------------------------------------------------------------- #
# passwords
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algorithm, rounds, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def password_problem(password: str) -> str | None:
    if len(password) < 8:
        return "Password needs at least 8 characters."
    if len(password) > 200:
        return "Password is too long."
    if password.isalpha():
        return "Add a number or symbol to the password."
    return None


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #
def normalise_email(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if not EMAIL_RE.match(cleaned) or len(cleaned) > 254:
        raise HTTPException(status_code=422, detail="That email address does not look valid.")
    return cleaned


def normalise_phone(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not PHONE_RE.match(cleaned):
        raise HTTPException(status_code=422, detail="Use a phone number with 7 to 15 digits.")
    digits = re.sub(r"[^0-9+]", "", cleaned)
    if digits.count("+") > 1 or not 7 <= len(digits.lstrip("+")) <= 15:
        raise HTTPException(status_code=422, detail="Use a phone number with 7 to 15 digits.")
    return digits


def mask_identifier(value: str | None) -> str:
    if not value:
        return ""
    if "@" in value:
        name, _, domain = value.partition("@")
        return f"{name[:2]}{'•' * max(1, len(name) - 2)}@{domain}"
    return f"{value[:3]}{'•' * max(0, len(value) - 5)}{value[-2:]}"


# --------------------------------------------------------------------------- #
# sessions
# --------------------------------------------------------------------------- #
def token_digest(token: str) -> str:
    return hmac.new(settings.secret_key.encode(), token.encode(), hashlib.sha256).hexdigest()


def start_session(user_id: str, request: Request, response: Response) -> None:
    token = secrets.token_urlsafe(40)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=settings.session_ttl_hours)
    execute(
        "INSERT INTO sessions (id, user_id, created_at, expires_at, last_seen_at, user_agent, ip)"
        " VALUES (?,?,?,?,?,?,?)",
        (
            token_digest(token),
            user_id,
            now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
            now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            request.headers.get("user-agent", "")[:300],
            client_ip(request),
        ),
    )
    execute("UPDATE users SET last_login_at=? WHERE id=?", (utc_now(), user_id))
    # The UI is often embedded in an https preview iframe (third-party context),
    # where a SameSite=Lax cookie is withheld. On https we therefore use
    # SameSite=None+Secure, and keep the stricter Lax cookie on plain http.
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    is_https = forwarded == "https" or request.url.scheme == "https" or settings.cookie_secure
    response.set_cookie(
        settings.cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
        path="/",
    )


def end_session(request: Request, response: Response) -> None:
    token = request.cookies.get(settings.cookie_name)
    if token:
        execute("DELETE FROM sessions WHERE id=?", (token_digest(token),))
    response.delete_cookie(settings.cookie_name, path="/")


def public_user(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row.get("email"),
        "phone": row.get("phone"),
        "provider": row.get("provider", "password"),
        "avatar_url": row.get("avatar_url"),
        "created_at": row.get("created_at"),
        "last_login_at": row.get("last_login_at"),
        "has_password": bool(row.get("password_hash")),
    }


def session_user(request: Request) -> dict | None:
    token = request.cookies.get(settings.cookie_name)
    if not token:
        return None
    row = query_one(
        "SELECT u.*, s.expires_at AS session_expires_at FROM sessions s"
        " JOIN users u ON u.id = s.user_id WHERE s.id=?",
        (token_digest(token),),
    )
    if not row:
        return None
    expires_raw = row.get("session_expires_at") or ""
    try:
        expires = datetime.strptime(expires_raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    if expires < datetime.now(timezone.utc):
        execute("DELETE FROM sessions WHERE id=?", (token_digest(token),))
        return None
    if secrets.randbelow(20) == 0:
        execute("UPDATE sessions SET last_seen_at=? WHERE id=?", (utc_now(), token_digest(token)))
    return row


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


# --------------------------------------------------------------------------- #
# rate limiting (in-process, deliberately simple)
# --------------------------------------------------------------------------- #
class RateLimiter:
    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = [t for t in self._hits.get(key, []) if now - t < self.window]
            if len(bucket) >= self.limit:
                retry = int(self.window - (now - bucket[0])) + 1
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many attempts. Try again in {retry}s.",
                    headers={"Retry-After": str(retry)},
                )
            bucket.append(now)
            self._hits[key] = bucket
            if len(self._hits) > 4000:
                for stale in [k for k, v in self._hits.items() if not v or now - v[-1] > self.window]:
                    self._hits.pop(stale, None)


auth_limiter = RateLimiter(limit=12, window_seconds=60)
signup_limiter = RateLimiter(limit=6, window_seconds=300)
run_limiter = RateLimiter(limit=8, window_seconds=60)


def active_session_count(user_id: str) -> int:
    row = query_one("SELECT COUNT(*) AS c FROM sessions WHERE user_id=?", (user_id,))
    return int(row["c"]) if row else 0


def purge_expired_sessions() -> None:
    execute("DELETE FROM sessions WHERE expires_at < ?", (utc_now(),))


# --------------------------------------------------------------------------- #
# demo accounts (seeded into the database on startup for reviewers / demos)
# --------------------------------------------------------------------------- #
DEMO_ACCOUNTS: list[dict[str, str]] = [
    {"email": "ankit@gmail.com", "password": "ankit8000", "name": "Ankit"},
    {"email": "gulshankumar2542004@gmail.com", "password": "Kumar@123", "name": "Gulshan Kumar"},
    {"email": "ravi.sharma@example.com", "password": "Ravi@2024", "name": "Ravi Sharma"},
    {"email": "priya.mehta@example.com", "password": "Priya#9988", "name": "Priya Mehta"},
]


def new_user_id() -> str:
    return new_id("usr")


def get_conn_safe():
    return get_conn()
