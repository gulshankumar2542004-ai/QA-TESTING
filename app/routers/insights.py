"""Dashboard overview, audit trail and error log ("trackbacks")."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from ..config import settings
from ..db import query, query_one
from ..deps import owned_project
from ..deps import require_user
from ..services.runner import engine_status

router = APIRouter(prefix="/api", tags=["insights"])


@router.get("/meta")
def meta() -> dict:
    status = engine_status()
    return {
        "app": settings.app_name,
        "version": settings.version,
        "environment": settings.app_env,
        "engine": {
            "name": "playwright-chromium",
            "ready": status["ok"],
            "reason": status["reason"],
        },
        "ai": {
            "enabled": settings.llm_enabled,
            "model": settings.llm_model if settings.llm_enabled else None,
        },
        "google": {
            "configured": bool(settings.google_client_id),
            "client_id": settings.google_client_id,
            "demo_enabled": settings.google_demo_enabled,
        },
    }


@router.get("/overview")
def overview(request: Request) -> dict:
    user = require_user(request)
    uid = user["id"]

    projects = query_one("SELECT COUNT(*) AS c FROM projects WHERE user_id=?", (uid,)) or {"c": 0}
    cases = query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved,"
        " SUM(CASE WHEN status='draft' THEN 1 ELSE 0 END) AS draft"
        " FROM test_cases WHERE project_id IN (SELECT id FROM projects WHERE user_id=?)",
        (uid,),
    ) or {}
    run_totals = query_one(
        "SELECT COUNT(*) AS runs, SUM(passed) AS passed, SUM(failed) AS failed, SUM(errored) AS errored"
        " FROM runs WHERE user_id=?",
        (uid,),
    ) or {}

    recent_runs = query(
        "SELECT r.*, p.name AS project_name FROM runs r JOIN projects p ON p.id = r.project_id"
        " WHERE r.user_id=? ORDER BY r.created_at DESC LIMIT 10",
        (uid,),
    )

    trend = [
        {
            "id": row["id"],
            "label": (row.get("finished_at") or row["created_at"] or "")[5:16].replace("T", " "),
            "project": row["project_name"],
            "passed": row.get("passed") or 0,
            "failed": (row.get("failed") or 0) + (row.get("errored") or 0),
            "total": row.get("total") or 0,
            "rate": round(((row.get("passed") or 0) / row["total"]) * 100, 1) if row.get("total") else 0,
            "status": row["status"],
        }
        for row in reversed(recent_runs)
    ]

    failures = query(
        "SELECT res.id, res.title, res.severity, res.status, res.root_cause, res.run_id, res.created_at,"
        " p.name AS project_name FROM results res"
        " JOIN runs r ON r.id = res.run_id JOIN projects p ON p.id = r.project_id"
        " WHERE r.user_id=? AND res.status IN ('failed','error')"
        " ORDER BY res.created_at DESC LIMIT 8",
        (uid,),
    )

    severity_rows = query(
        "SELECT res.severity AS severity, COUNT(*) AS count FROM results res"
        " JOIN runs r ON r.id = res.run_id WHERE r.user_id=? AND res.status IN ('failed','error')"
        " GROUP BY res.severity",
        (uid,),
    )
    severity = {"critical": 0, "high": 0, "medium": 0, "low": 0, "": 0}
    for row in severity_rows:
        severity[row["severity"] if row["severity"] in severity else ""] += int(row["count"])

    total_attempts = int(run_totals.get("passed") or 0) + int(run_totals.get("failed") or 0) + int(run_totals.get("errored") or 0)
    pass_rate = round((int(run_totals.get("passed") or 0) / total_attempts) * 100, 1) if total_attempts else 0.0

    return {
        "stats": {
            "projects": int(projects["c"]),
            "tests": int(cases.get("total") or 0),
            "approved": int(cases.get("approved") or 0),
            "drafts": int(cases.get("draft") or 0),
            "runs": int(run_totals.get("runs") or 0),
            "pass_rate": pass_rate,
            "open_failures": int(severity["critical"] + severity["high"] + severity["medium"] + severity["low"]),
        },
        "trend": trend,
        "recent_runs": [
            {
                "id": row["id"],
                "project_id": row["project_id"],
                "project_name": row["project_name"],
                "status": row["status"],
                "passed": row.get("passed") or 0,
                "failed": (row.get("failed") or 0) + (row.get("errored") or 0),
                "total": row.get("total") or 0,
                "duration_ms": row.get("duration_ms") or 0,
                "created_at": row["created_at"],
            }
            for row in recent_runs[:6]
        ],
        "failures": failures,
        "severity": severity,
        "engine": engine_status(),
    }


@router.get("/activity")
def activity(request: Request, limit: int = 40) -> dict:
    user = require_user(request)
    limit = max(1, min(limit, 120))
    audit = query(
        "SELECT * FROM audit_log WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
        (user["id"], limit),
    )
    errors = query(
        "SELECT id, request_id, path, method, status, message, user_id, created_at FROM error_log"
        " WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
        (user["id"], limit),
    )
    return {"audit": audit, "errors": errors}


@router.get("/activity/errors/{error_id}")
def error_traceback(error_id: str, request: Request) -> dict:
    user = require_user(request)
    row = query_one("SELECT * FROM error_log WHERE id=?", (error_id,))
    if not row or row.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail="Log entry not found.")
    return {"error": row}
