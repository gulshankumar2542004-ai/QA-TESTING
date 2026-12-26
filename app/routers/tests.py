"""Test case management: generation, review, approval, editing."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import settings
from ..db import execute, log_event, new_id, query, query_one, utc_now
from ..deps import owned_project
from ..security import client_ip
from ..deps import require_user
from ..services.generator import generate, normalise_steps

router = APIRouter(prefix="/api", tags=["tests"])

STATUSES = {"draft", "approved", "rejected"}
PRIORITIES = {"low", "medium", "high", "critical"}


class GenerateIn(BaseModel):
    requirements: str | None = Field(default=None, max_length=20000)
    count: int = 5


class StepIn(BaseModel):
    action: str
    selector: str = ""
    value: str = ""
    note: str = ""


class TestIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    intent: str = Field(default="", max_length=400)
    expected: str = Field(default="", max_length=400)
    priority: str = "medium"
    status: str = "draft"
    steps: list[StepIn] = Field(default_factory=list)


class StatusIn(BaseModel):
    status: str


def _case_payload(row: dict) -> dict:
    try:
        steps = json.loads(row.get("steps") or "[]")
    except ValueError:
        steps = []
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "title": row["title"],
        "intent": row.get("intent") or "",
        "expected": row.get("expected") or "",
        "steps": steps,
        "priority": row.get("priority") or "medium",
        "status": row.get("status") or "draft",
        "origin": row.get("origin") or "manual",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _owned_test(test_id: str, user: dict) -> tuple[dict, dict]:
    row = query_one("SELECT * FROM test_cases WHERE id=?", (test_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Test case not found.")
    project = owned_project(row["project_id"], user)
    return row, project


@router.get("/projects/{project_id}/tests")
def list_tests(project_id: str, request: Request) -> dict:
    user = require_user(request)
    owned_project(project_id, user)
    rows = query(
        "SELECT * FROM test_cases WHERE project_id=? ORDER BY"
        " CASE priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,"
        " created_at",
        (project_id,),
    )
    return {"tests": [_case_payload(r) for r in rows]}


@router.post("/projects/{project_id}/tests")
def create_test(project_id: str, payload: TestIn, request: Request) -> dict:
    user = require_user(request)
    project = owned_project(project_id, user)
    steps = normalise_steps([s.model_dump() for s in payload.steps])
    if len(steps) < 1:
        raise HTTPException(status_code=422, detail="A test case needs at least one valid step.")
    now = utc_now()
    test_id = new_id("tst")
    execute(
        "INSERT INTO test_cases (id, project_id, title, intent, expected, steps, priority, status, origin,"
        " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            test_id,
            project_id,
            payload.title.strip(),
            payload.intent.strip(),
            payload.expected.strip(),
            json.dumps(steps),
            payload.priority if payload.priority in PRIORITIES else "medium",
            payload.status if payload.status in STATUSES else "draft",
            "manual",
            now,
            now,
        ),
    )
    execute("UPDATE projects SET updated_at=? WHERE id=?", (now, project["id"]))
    log_event("test.created", user["id"], "test", test_id, payload.title, ip=client_ip(request))
    return {"test": _case_payload(query_one("SELECT * FROM test_cases WHERE id=?", (test_id,)))}


@router.post("/projects/{project_id}/generate")
def generate_tests(project_id: str, payload: GenerateIn, request: Request) -> dict:
    user = require_user(request)
    project = owned_project(project_id, user)
    existing = query_one("SELECT COUNT(*) AS c FROM test_cases WHERE project_id=?", (project_id,)) or {"c": 0}
    if int(existing["c"]) >= settings.max_tests_per_project:
        raise HTTPException(status_code=429, detail="This project has reached its test case limit.")

    requirements = (payload.requirements or project.get("requirements") or "").strip()
    if len(requirements) < 10:
        raise HTTPException(
            status_code=422,
            detail="Add requirements (one behaviour per line) before generating test cases.",
        )
    cases, engine, note = generate(requirements, project["base_url"], payload.count)
    created = []
    now = utc_now()
    for case in cases:
        test_id = new_id("tst")
        execute(
            "INSERT INTO test_cases (id, project_id, title, intent, expected, steps, priority, status, origin,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                test_id,
                project_id,
                case["title"],
                case["intent"],
                case["expected"],
                json.dumps(case["steps"]),
                case["priority"],
                "draft",
                case["origin"],
                now,
                now,
            ),
        )
        created.append(_case_payload(query_one("SELECT * FROM test_cases WHERE id=?", (test_id,))))
    execute("UPDATE projects SET requirements=?, updated_at=? WHERE id=?", (requirements, now, project_id))
    log_event(
        "tests.generated",
        user["id"],
        "project",
        project_id,
        f"{len(created)} cases via {engine}",
        ip=client_ip(request),
    )
    return {"tests": created, "engine": engine, "note": note}


@router.put("/tests/{test_id}")
def update_test(test_id: str, payload: TestIn, request: Request) -> dict:
    user = require_user(request)
    row, _ = _owned_test(test_id, user)
    steps = normalise_steps([s.model_dump() for s in payload.steps])
    if not steps:
        raise HTTPException(status_code=422, detail="Keep at least one valid step.")
    execute(
        "UPDATE test_cases SET title=?, intent=?, expected=?, steps=?, priority=?, status=?, updated_at=?"
        " WHERE id=?",
        (
            payload.title.strip(),
            payload.intent.strip(),
            payload.expected.strip(),
            json.dumps(steps),
            payload.priority if payload.priority in PRIORITIES else "medium",
            payload.status if payload.status in STATUSES else row["status"],
            utc_now(),
            test_id,
        ),
    )
    log_event("test.updated", user["id"], "test", test_id, payload.title, ip=client_ip(request))
    return {"test": _case_payload(query_one("SELECT * FROM test_cases WHERE id=?", (test_id,)))}


@router.post("/tests/{test_id}/status")
def set_status(test_id: str, payload: StatusIn, request: Request) -> dict:
    user = require_user(request)
    row, project = _owned_test(test_id, user)
    if payload.status not in STATUSES:
        raise HTTPException(status_code=422, detail="Unknown status.")
    execute(
        "UPDATE test_cases SET status=?, updated_at=? WHERE id=?",
        (payload.status, utc_now(), test_id),
    )
    execute("UPDATE projects SET updated_at=? WHERE id=?", (utc_now(), project["id"]))
    log_event(
        f"test.{payload.status}", user["id"], "test", test_id, row["title"], ip=client_ip(request)
    )
    return {"test": _case_payload(query_one("SELECT * FROM test_cases WHERE id=?", (test_id,)))}


@router.delete("/tests/{test_id}")
def delete_test(test_id: str, request: Request) -> dict:
    user = require_user(request)
    row, _ = _owned_test(test_id, user)
    execute("DELETE FROM test_cases WHERE id=?", (test_id,))
    log_event("test.deleted", user["id"], "test", test_id, row["title"], ip=client_ip(request))
    return {"ok": True}
