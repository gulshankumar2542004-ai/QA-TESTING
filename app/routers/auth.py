"""Authentication: email/password, phone/password and Google Sign-In."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..config import settings
from ..db import execute, log_event, new_id, query_one, utc_now
from ..deps import current_user, require_user
from ..security import (
    DEMO_ACCOUNTS,
    auth_limiter,
    client_ip,
    end_session,
    hash_password,
    mask_identifier,
    normalise_email,
    normalise_phone,
    password_problem,
    public_user,
    session_user,
    signup_limiter,
    start_session,
    verify_password,
)

log = logging.getLogger("qa.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str | None = None
    phone: str | None = None
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    email: str | None = None
    phone: str | None = None
    current_password: str | None = None
    new_password: str | None = Field(default=None, max_length=200)


class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=6000)


def _client_marker(request: Request) -> None:
    if request.headers.get("x-qs-client") != "web":
        raise HTTPException(status_code=403, detail="Missing client marker.")


def _identity_conflict(email: str | None, phone: str | None, exclude_id: str | None = None) -> None:
    if email:
        row = query_one("SELECT id FROM users WHERE email = ? COLLATE NOCASE", (email,))
        if row and row["id"] != exclude_id:
            raise HTTPException(status_code=409, detail="An account already uses that email.")
    if phone:
        row = query_one("SELECT id FROM users WHERE phone = ?", (phone,))
        if row and row["id"] != exclude_id:
            raise HTTPException(status_code=409, detail="An account already uses that phone number.")


@router.post("/signup")
def signup(payload: SignupIn, request: Request, response: Response) -> dict:
    _client_marker(request)
    signup_limiter.hit(client_ip(request))
    email = normalise_email(payload.email)
    phone = normalise_phone(payload.phone)
    if not email and not phone:
        raise HTTPException(status_code=422, detail="Add an email address or a phone number to sign in with.")
    problem = password_problem(payload.password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    _identity_conflict(email, phone)

    user_id = new_id("usr")
    execute(
        "INSERT INTO users (id, email, phone, name, password_hash, provider, created_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (user_id, email, phone, payload.name.strip(), hash_password(payload.password), "password", utc_now()),
    )
    user = query_one("SELECT * FROM users WHERE id=?", (user_id,))
    start_session(user_id, request, response)
    log_event("account.created", user_id, "user", user_id, f"provider=password id={mask_identifier(email or phone)}", ip=client_ip(request))
    return {"user": public_user(user)}


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response) -> dict:
    _client_marker(request)
    identifier = payload.identifier.strip()
    ip = client_ip(request)
    auth_limiter.hit(f"{ip}:{identifier.lower()}")

    email: str | None = None
    phone: str | None = None
    try:
        email = normalise_email(identifier) if "@" in identifier else None
        phone = None if email else normalise_phone(identifier)
    except HTTPException:
        raise HTTPException(status_code=401, detail="Those details do not match an account.")

    user = None
    if email:
        user = query_one("SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,))
    elif phone:
        user = query_one("SELECT * FROM users WHERE phone = ?", (phone,))

    if not user or not verify_password(payload.password, user.get("password_hash")):
        raise HTTPException(status_code=401, detail="Those details do not match an account.")
    start_session(user["id"], request, response)
    log_event("auth.login", user["id"], "user", user["id"], "method=password", ip=ip)
    return {"user": public_user(user)}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    _client_marker(request)
    user = session_user(request)
    end_session(request, response)
    if user:
        log_event("auth.logout", user["id"], "user", user["id"], ip=client_ip(request))
    return {"ok": True}


@router.get("/me")
def me(request: Request) -> dict:
    user = current_user(request)
    return {"user": public_user(user) if user else None}


@router.get("/config")
def auth_config() -> dict:
    return {
        "google_client_id": settings.google_client_id,
        "google_demo_enabled": settings.google_demo_enabled,
        "llm_enabled": settings.llm_enabled,
        "llm_model": settings.llm_model if settings.llm_enabled else None,
        "environment": settings.app_env,
    }


@router.get("/demo-accounts")
def demo_accounts() -> dict:
    """List the seeded demo accounts (demo / development only).

    Intended to be displayed on the sign-in page so reviewers can pick a
    pre-seeded account instead of signing up. Passwords are included because
    these are throwaway demo credentials, not real user accounts.
    """
    return {"demo_accounts": [dict(account) for account in DEMO_ACCOUNTS]}


@router.put("/profile")
def update_profile(payload: ProfileIn, request: Request) -> dict:
    _client_marker(request)
    user = require_user(request)
    email = normalise_email(payload.email) if payload.email is not None else None
    phone = normalise_phone(payload.phone) if payload.phone is not None else None
    _identity_conflict(email, phone, exclude_id=user["id"])

    updates: list[str] = []
    params: list = []
    if payload.name is not None:
        name = payload.name.strip()
        if len(name) < 2:
            raise HTTPException(status_code=422, detail="Name is too short.")
        updates.append("name=?")
        params.append(name[:80])
    if payload.email is not None:
        updates.append("email=?")
        params.append(email)
    if payload.phone is not None:
        updates.append("phone=?")
        params.append(phone)

    if payload.new_password:
        if not payload.current_password or not verify_password(payload.current_password, user.get("password_hash")):
            raise HTTPException(status_code=403, detail="Current password is incorrect.")
        problem = password_problem(payload.new_password)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        updates.append("password_hash=?")
        params.append(hash_password(payload.new_password))

    if not updates:
        raise HTTPException(status_code=422, detail="Nothing to update.")
    params.append(user["id"])
    execute(f"UPDATE users SET {', '.join(updates)} WHERE id=?", params)
    fresh = query_one("SELECT * FROM users WHERE id=?", (user["id"],))
    log_event("account.updated", user["id"], "user", user["id"], ",".join(updates), ip=client_ip(request))
    return {"user": public_user(fresh)}


@router.post("/google")
def google_signin(payload: GoogleIn, request: Request, response: Response) -> dict:
    """Verify a Google Identity Services ID token server-side, then sign in."""
    _client_marker(request)
    if not settings.google_client_id:
        raise HTTPException(
            status_code=503,
            detail="Google Sign-In is not configured. Set GOOGLE_CLIENT_ID to enable it.",
        )
    try:
        with httpx.Client(timeout=12) as client:
            res = client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": payload.credential})
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Could not reach Google to verify the token.") from exc
    if res.status_code != 200:
        raise HTTPException(status_code=401, detail="Google rejected that sign-in token.")
    info = res.json()

    if info.get("aud") != settings.google_client_id:
        raise HTTPException(status_code=401, detail="Token was issued for a different application.")
    if info.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}:
        raise HTTPException(status_code=401, detail="Unexpected token issuer.")
    if str(info.get("email_verified", "")).lower() not in {"true", "1"}:
        raise HTTPException(status_code=401, detail="Your Google email is not verified.")
    try:
        if int(info.get("exp", "0")) < int(time.time()):
            raise HTTPException(status_code=401, detail="That Google token has expired.")
    except ValueError:
        raise HTTPException(status_code=401, detail="Malformed Google token.")

    email = normalise_email(info.get("email"))
    sub = str(info.get("sub") or "")
    if not email or not sub:
        raise HTTPException(status_code=401, detail="Google did not return usable account details.")

    user = query_one("SELECT * FROM users WHERE google_sub=?", (sub,)) or query_one(
        "SELECT * FROM users WHERE email=? COLLATE NOCASE", (email,)
    )
    if user:
        execute(
            "UPDATE users SET google_sub=?, provider='google', avatar_url=?, name=COALESCE(NULLIF(name,''), ?)"
            " WHERE id=?",
            (sub, info.get("picture"), info.get("name") or email.split("@")[0], user["id"]),
        )
        user_id = user["id"]
    else:
        user_id = new_id("usr")
        execute(
            "INSERT INTO users (id, email, name, provider, google_sub, avatar_url, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (
                user_id,
                email,
                info.get("name") or email.split("@")[0],
                "google",
                sub,
                info.get("picture"),
                utc_now(),
            ),
        )
    start_session(user_id, request, response)
    log_event("auth.login", user_id, "user", user_id, "method=google", ip=client_ip(request))
    return {"user": public_user(query_one("SELECT * FROM users WHERE id=?", (user_id,)))}


@router.post("/google/demo")
def google_demo(request: Request, response: Response) -> dict:
    """Local fallback identity used only when no Google client id is configured."""
    _client_marker(request)
    if not settings.google_demo_enabled:
        raise HTTPException(status_code=404, detail="Demo sign-in is disabled.")
    email = "demo.tester@qa-sentinel.dev"
    user = query_one("SELECT * FROM users WHERE email=? COLLATE NOCASE", (email,))
    if not user:
        user_id = new_id("usr")
        execute(
            "INSERT INTO users (id, email, name, provider, created_at) VALUES (?,?,?,?,?)",
            (user_id, email, "Demo Tester", "google-demo", utc_now()),
        )
        user = query_one("SELECT * FROM users WHERE id=?", (user_id,))
    start_session(user["id"], request, response)
    log_event("auth.login", user["id"], "user", user["id"], "method=google-demo", ip=client_ip(request))
    return {"user": public_user(user), "demo": True}
