"""Projects under test."""

from __future__ import annotations

import json
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import settings
from ..db import execute, log_event, new_id, query, query_one, utc_now
from ..deps import owned_project
from ..security import client_ip
from ..deps import require_user

router = APIRouter(prefix="/api", tags=["projects"])

MUTATE = Depends(require_user)


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    base_url: str = Field(min_length=4, max_length=500)
    description: str = Field(default="", max_length=800)
    requirements: str = Field(default="", max_length=20000)


def _clean_url(raw: str) -> str:
    candidate = raw.strip()
    if not candidate.startswith(("http://", "https://")):
        candidate = "https://" + candidate.lstrip("/")
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=422, detail="Enter a full http(s) URL for the site under test.")
    return candidate.rstrip("/")


def _project_payload(row: dict) -> dict:
    counts = query_one(
        "SELECT"
        " SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved,"
        " SUM(CASE WHEN status='draft' THEN 1 ELSE 0 END) AS draft,"
        " COUNT(*) AS total FROM test_cases WHERE project_id=?",
        (row["id"],),
    ) or {}
    last_run = query_one(
        "SELECT id, status, passed, failed, total, finished_at FROM runs WHERE project_id=?"
        " ORDER BY created_at DESC LIMIT 1",
        (row["id"],),
    )
    return {
        "id": row["id"],
        "name": row["name"],
        "base_url": row["base_url"],
        "description": row.get("description") or "",
        "requirements": row.get("requirements") or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "tests": {
            "total": int(counts.get("total") or 0),
            "approved": int(counts.get("approved") or 0),
            "draft": int(counts.get("draft") or 0),
        },
        "last_run": last_run,
    }


@router.get("/projects")
def list_projects(request: Request) -> dict:
    user = require_user(request)
    rows = query("SELECT * FROM projects WHERE user_id=? ORDER BY updated_at DESC", (user["id"],))
    return {"projects": [_project_payload(r) for r in rows]}


@router.post("/projects")
def create_project(payload: ProjectIn, request: Request) -> dict:
    user = require_user(request)
    count = query_one("SELECT COUNT(*) AS c FROM projects WHERE user_id=?", (user["id"],)) or {"c": 0}
    if int(count["c"]) >= settings.max_projects_per_user:
        raise HTTPException(status_code=429, detail="Project limit reached for this account.")
    project_id = new_id("prj")
    now = utc_now()
    execute(
        "INSERT INTO projects (id, user_id, name, base_url, description, requirements, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (
            project_id,
            user["id"],
            payload.name.strip(),
            _clean_url(payload.base_url),
            payload.description.strip(),
            payload.requirements.strip(),
            now,
            now,
        ),
    )
    log_event("project.created", user["id"], "project", project_id, payload.name, ip=client_ip(request))
    return {"project": _project_payload(query_one("SELECT * FROM projects WHERE id=?", (project_id,)))}


@router.get("/projects/{project_id}")
def get_project(project_id: str, request: Request) -> dict:
    user = require_user(request)
    return {"project": _project_payload(owned_project(project_id, user))}


@router.put("/projects/{project_id}")
def update_project(project_id: str, payload: ProjectIn, request: Request) -> dict:
    user = require_user(request)
    owned_project(project_id, user)
    execute(
        "UPDATE projects SET name=?, base_url=?, description=?, requirements=?, updated_at=? WHERE id=?",
        (
            payload.name.strip(),
            _clean_url(payload.base_url),
            payload.description.strip(),
            payload.requirements.strip(),
            utc_now(),
            project_id,
        ),
    )
    log_event("project.updated", user["id"], "project", project_id, payload.name, ip=client_ip(request))
    return {"project": _project_payload(query_one("SELECT * FROM projects WHERE id=?", (project_id,)))}


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, request: Request) -> dict:
    user = require_user(request)
    project = owned_project(project_id, user)
    execute("DELETE FROM runs WHERE project_id=?", (project_id,))
    execute("DELETE FROM test_cases WHERE project_id=?", (project_id,))
    execute("DELETE FROM projects WHERE id=?", (project_id,))
    log_event("project.deleted", user["id"], "project", project_id, project["name"], ip=client_ip(request))
    return {"ok": True}


@router.post("/demo/sandbox")
def create_sandbox(request: Request) -> dict:
    """Seed a real project that points at the bundled deliberately-buggy demo site."""
    user = require_user(request)
    # The runner lives on this host, so point it at loopback whenever the UI is
    # opened through a proxy hostname that the browser engine may not resolve.
    origin = str(request.base_url).rstrip("/")
    host = request.url.hostname or ""
    if host not in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}:
        origin = f"http://127.0.0.1:{settings.server_port}"

    project_id = new_id("prj")
    now = utc_now()
    execute(
        "INSERT INTO projects (id, user_id, name, base_url, description, requirements, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (
            project_id,
            user["id"],
            "Sandbox storefront",
            f"{origin}/sandbox/",
            "Bundled demo shop with intentional defects — a safe target for real Playwright runs.",
            "The sandbox home page renders its hero headline.\n"
            "Signing in with invalid details shows an inline error.\n"
            "Searching for a product returns matching result cards.\n"
            "The newsletter form confirms a successful subscription.",
            now,
            now,
        ),
    )

    cases = [
        {
            "title": "Sandbox hero headline renders",
            "intent": "Smoke-check that the storefront home page mounts.",
            "expected": "The h1 reads “Fieldnote Supply”.",
            "priority": "high",
            "steps": [
                {"action": "goto", "selector": "/", "value": "", "note": "Landing page"},
                {"action": "expect_text", "selector": "h1", "value": "Fieldnote Supply", "note": ""},
            ],
        },
        {
            "title": "Invalid sign-in shows an inline error",
            "intent": "Negative-path check on the account form.",
            "expected": "An alert appears explaining the credentials were rejected.",
            "priority": "medium",
            "steps": [
                {"action": "goto", "selector": "/", "value": "", "note": ""},
                {"action": "fill", "selector": "#signin-email", "value": "wrong@example.com", "note": ""},
                {"action": "fill", "selector": "#signin-password", "value": "nottherightone", "note": ""},
                {"action": "click", "selector": "#signin-submit", "value": "", "note": ""},
                {"action": "expect_visible", "selector": "#signin-error", "value": "", "note": ""},
            ],
        },
        {
            "title": "Search returns product cards",
            "intent": "Cover the catalogue search flow.",
            "expected": "Typing a query and pressing Enter renders matching cards.",
            "priority": "high",
            "steps": [
                {"action": "goto", "selector": "/", "value": "", "note": ""},
                {"action": "fill", "selector": "#search-input", "value": "canvas", "note": ""},
                {"action": "press", "selector": "#search-input", "value": "Enter", "note": ""},
                {"action": "expect_visible", "selector": "#results .product-card", "value": "", "note": ""},
            ],
            "status": "approved",
        },
        {
            "title": "Newsletter signup confirms subscription",
            "intent": "Verify the marketing form completes without console errors.",
            "expected": "A confirmation notice replaces the form.",
            "priority": "high",
            "steps": [
                {"action": "goto", "selector": "/", "value": "", "note": ""},
                {"action": "fill", "selector": "#newsletter-email", "value": "qa.tester@example.com", "note": ""},
                {"action": "click", "selector": "#newsletter-submit", "value": "", "note": ""},
                {"action": "expect_visible", "selector": "#newsletter-success", "value": "", "note": ""},
            ],
        },
    ]
    for case in cases:
        case_id = new_id("tst")
        execute(
            "INSERT INTO test_cases (id, project_id, title, intent, expected, steps, priority, status, origin,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                case_id,
                project_id,
                case["title"],
                case["intent"],
                case["expected"],
                json.dumps(case["steps"]),
                case["priority"],
                case.get("status", "approved"),
                "manual",
                now,
                now,
            ),
        )
    log_event("project.created", user["id"], "project", project_id, "sandbox seed", ip=client_ip(request))
    return {"project": _project_payload(query_one("SELECT * FROM projects WHERE id=?", (project_id,)))}
