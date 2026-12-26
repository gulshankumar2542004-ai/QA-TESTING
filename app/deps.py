"""Shared FastAPI dependencies and small helpers."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request

from .db import query_one
from .security import session_user


def current_user(request: Request) -> dict | None:
    return session_user(request)


def require_user(request: Request) -> dict:
    user = session_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


def _request_hostnames(request: Request) -> set[str]:
    """Host names this request legitimately arrived on, proxy headers included."""
    names: set[str] = set()
    for raw in (
        request.headers.get("x-forwarded-host", ""),
        request.headers.get("host", ""),
        request.url.hostname or "",
    ):
        candidate = raw.split(",")[0].strip()
        if not candidate:
            continue
        hostname = candidate.split(":")[0].strip("[]").lower()
        if hostname:
            names.add(hostname)
    return names


def require_client(request: Request) -> None:
    """Cheap CSRF guard: state-changing calls must come from our own UI.

    Two independent checks: a marker header that a plain HTML form cannot set,
    and a same-host Origin. Combined with the session cookie's SameSite policy,
    cross-site form posts cannot mutate anything.
    """
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    marker = request.headers.get("x-qs-client", "")
    if marker != "web":
        raise HTTPException(status_code=403, detail="Missing client marker.")

    # Browsers label the relationship between document and request themselves.
    # That signal survives reverse proxies, which rewrite Host/Origin but not
    # this header, so it is the most reliable same-origin test we have.
    fetch_site = request.headers.get("sec-fetch-site", "").lower()
    if fetch_site:
        if fetch_site not in {"same-origin", "none"}:
            raise HTTPException(status_code=403, detail="Cross-site request refused.")
        return

    # Non-browser clients (curl, scripts) fall back to comparing Origin hosts.
    origin = request.headers.get("origin", "").strip()
    if origin and origin != "null":
        origin_host = (urlparse(origin).hostname or "").lower()
        if origin_host and origin_host not in _request_hostnames(request):
            raise HTTPException(status_code=403, detail="Cross-origin request refused.")


def owned_project(project_id: str, user: dict) -> dict:
    project = query_one("SELECT * FROM projects WHERE id=?", (project_id,))
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project["user_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def loads(raw: Any, fallback: Any) -> Any:
    if raw in (None, ""):
        return fallback
    if isinstance(raw, (list, dict)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


ClientGuard = Depends(require_client)
CurrentUser = Depends(require_user)
