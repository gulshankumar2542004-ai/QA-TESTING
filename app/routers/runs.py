"""Run orchestration, run detail, screenshots and report downloads."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response

from ..config import settings
from ..db import execute, log_event, new_id, query, query_one, utc_now
from ..deps import owned_project
from ..security import client_ip, run_limiter
from ..deps import require_user
from ..services.reporter import build_payload, render_html
from ..services.runner import engine_status, start_run

router = APIRouter(prefix="/api", tags=["runs"])


def _run_payload(row: dict) -> dict:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "engine": row.get("engine") or "playwright",
        "total": row.get("total") or 0,
        "passed": row.get("passed") or 0,
        "failed": row.get("failed") or 0,
        "errored": row.get("errored") or 0,
        "skipped": row.get("skipped") or 0,
        "duration_ms": row.get("duration_ms") or 0,
        "note": row.get("note") or "",
        "started_at": row.get("started_at"),
        "finished_at": row.get("finished_at"),
        "created_at": row["created_at"],
    }


def _owned_run(run_id: str, user: dict) -> tuple[dict, dict]:
    run = query_one("SELECT * FROM runs WHERE id=?", (run_id,))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    project = query_one("SELECT * FROM projects WHERE id=?", (run["project_id"],))
    if not project or project["user_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run, project


@router.get("/runs")
def list_all_runs(request: Request, limit: int = 40) -> dict:
    user = require_user(request)
    rows = query(
        "SELECT r.*, p.name AS project_name FROM runs r JOIN projects p ON p.id = r.project_id"
        " WHERE r.user_id=? ORDER BY r.created_at DESC LIMIT ?",
        (user["id"], max(1, min(limit, 100))),
    )
    return {"runs": [{**_run_payload(r), "project_name": r["project_name"]} for r in rows]}


@router.get("/projects/{project_id}/runs")
def list_runs(project_id: str, request: Request) -> dict:
    user = require_user(request)
    owned_project(project_id, user)
    rows = query("SELECT * FROM runs WHERE project_id=? ORDER BY created_at DESC LIMIT 40", (project_id,))
    return {"runs": [_run_payload(r) for r in rows]}


@router.post("/projects/{project_id}/runs")
def create_run(project_id: str, request: Request) -> dict:
    user = require_user(request)
    project = owned_project(project_id, user)
    run_limiter.hit(user["id"])

    approved = query_one(
        "SELECT COUNT(*) AS c FROM test_cases WHERE project_id=? AND status='approved'", (project_id,)
    ) or {"c": 0}
    if int(approved["c"]) == 0:
        raise HTTPException(
            status_code=422,
            detail="Approve at least one test case before starting a run.",
        )
    if engine_status()["ok"] is False and settings.app_env != "development":
        status = engine_status()
        raise HTTPException(status_code=503, detail=f"Browser engine unavailable. {status['reason']}")

    run_id = new_id("run")
    execute(
        "INSERT INTO runs (id, project_id, user_id, status, engine, total, created_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (run_id, project_id, user["id"], "queued", "playwright", int(approved["c"]), utc_now()),
    )
    log_event("run.queued", user["id"], "run", run_id, project["name"], ip=client_ip(request))
    start_run(run_id)
    return {"run": _run_payload(query_one("SELECT * FROM runs WHERE id=?", (run_id,)))}


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict:
    user = require_user(request)
    run, project = _owned_run(run_id, user)
    rows = query("SELECT * FROM results WHERE run_id=? ORDER BY created_at", (run_id,))
    results = []
    for row in rows:
        try:
            evidence = json.loads(row.get("evidence") or "{}")
        except ValueError:
            evidence = {}
        results.append(
            {
                "id": row["id"],
                "title": row["title"],
                "status": row["status"],
                "duration_ms": row["duration_ms"],
                "failure_step": row["failure_step"],
                "error_message": row["error_message"],
                "traceback": row["traceback"],
                "evidence": evidence,
                "root_cause": row["root_cause"],
                "severity": row["severity"],
                "screenshot": row["screenshot"],
                "test_case_id": row["test_case_id"],
            }
        )
    return {
        "run": _run_payload(run),
        "project": {"id": project["id"], "name": project["name"], "base_url": project["base_url"]},
        "results": results,
        "engine_status": engine_status(),
    }


@router.get("/runs/{run_id}/report")
def get_report(run_id: str, request: Request, format: str = "html"):
    user = require_user(request)
    run, project = _owned_run(run_id, user)
    payload = build_payload(run, project, user)
    stamp = (run.get("finished_at") or run["created_at"])[:10]
    safe_name = "".join(ch for ch in project["name"] if ch.isalnum() or ch in "-_ ").strip().replace(" ", "-") or "report"

    if format == "json":
        log_event("report.downloaded", user["id"], "run", run_id, "json", ip=client_ip(request))
        return Response(
            content=json.dumps(payload, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="qa-report-{safe_name}-{stamp}.json"'
            },
        )
    html = render_html(payload)
    log_event("report.downloaded", user["id"], "run", run_id, "html", ip=client_ip(request))
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="qa-report-{safe_name}-{stamp}.html"'},
    )


@router.get("/runs/{run_id}/screenshot/{result_id}")
def get_screenshot(run_id: str, result_id: str, request: Request):
    user = require_user(request)
    _owned_run(run_id, user)
    row = query_one("SELECT screenshot FROM results WHERE id=? AND run_id=?", (result_id, run_id))
    if not row or not row.get("screenshot"):
        raise HTTPException(status_code=404, detail="No screenshot for this result.")
    root = settings.screenshot_dir.resolve()
    target = (settings.screenshot_dir / row["screenshot"]).resolve()
    if root not in target.parents or not target.exists():
        raise HTTPException(status_code=404, detail="Screenshot file missing.")
    return Response(content=target.read_bytes(), media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.delete("/runs/{run_id}")
def delete_run(run_id: str, request: Request) -> dict:
    user = require_user(request)
    _owned_run(run_id, user)
    for row in query("SELECT screenshot FROM results WHERE run_id=?", (run_id,)):
        if row.get("screenshot"):
            path = settings.screenshot_dir / row["screenshot"]
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
    execute("DELETE FROM runs WHERE id=?", (run_id,))
    log_event("run.deleted", user["id"], "run", run_id, "", ip=client_ip(request))
    return {"ok": True}
