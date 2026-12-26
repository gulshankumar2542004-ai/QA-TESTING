"""Playwright execution engine.

Design rules (from brain.md):
  * only approved test cases execute;
  * execution is deterministic: fixed viewport, UTC clock, reduced motion,
    fixed timeouts, no random data;
  * every failure captures evidence — step log, console output, network
    responses, final URL and a screenshot — and that evidence is what the
    analyser reasons over. Nothing is fabricated.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import urljoin

from ..config import settings
from ..db import execute, new_id, query, query_one, utc_now
from .analyzer import analyse

log = logging.getLogger("qa.runner")

_engine_lock = threading.Lock()
_engine_state: dict = {"checked": False, "ok": False, "reason": ""}

MAX_CONSOLE = 25
MAX_NETWORK = 30


def _resolve(base_url: str, target: str) -> str:
    """Resolve a step target against the project base URL.

    ``/`` means "the project root" (the base URL itself), so a project seeded as
    ``https://host/sandbox/`` stays inside that path. Absolute paths such as
    ``/login`` still resolve against the site origin.
    """
    if target.startswith(("http://", "https://")):
        return target
    if target.strip() in ("", "/"):
        return base_url
    base = base_url if base_url.endswith("/") else base_url + "/"
    if target.startswith("/"):
        return urljoin(base, target)
    return urljoin(base, target.lstrip("./"))


def engine_status(force: bool = False) -> dict:
    """Is a real browser available on this host?"""
    with _engine_lock:
        if _engine_state["checked"] and not force:
            return dict(_engine_state)
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except Exception as exc:  # pragma: no cover - depends on host
            _engine_state.update(
                checked=True,
                ok=False,
                reason=f"Playwright is not installed on the runner ({exc.__class__.__name__}).",
            )
            return dict(_engine_state)
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
                browser.close()
            _engine_state.update(checked=True, ok=True, reason="")
        except Exception as exc:  # pragma: no cover - depends on host
            _engine_state.update(
                checked=True,
                ok=False,
                reason=(
                    "Chromium is not available to Playwright. Run "
                    "`python -m playwright install chromium` on the runner. "
                    f"({str(exc).splitlines()[0][:160]})"
                ),
            )
        return dict(_engine_state)


def _step_detail(action: str, selector: str, value: str) -> str:
    if action == "goto":
        return selector
    if action in ("fill", "press"):
        return f"{selector} ← {value if action == 'fill' else value}"
    if action == "expect_text":
        return f"{selector} contains “{value}”"
    if action == "expect_url":
        return f"URL contains “{value}”"
    if action == "wait":
        return f"{value}ms"
    return selector


def _execute_steps(page, steps: list[dict], base_url: str) -> dict:
    from playwright.sync_api import Error as PWError

    log_entries: list[dict] = []
    timeout = settings.playwright_timeout_ms
    for index, step in enumerate(steps, start=1):
        action = step["action"]
        selector = step["selector"]
        value = step.get("value", "")
        detail = _step_detail(action, selector, value)
        started = time.perf_counter()
        try:
            if action == "goto":
                url = _resolve(base_url, selector)
                response = page.goto(url, wait_until="domcontentloaded", timeout=timeout)
                if response is not None and response.status >= 400:
                    # A hard navigation failure is a defect, not a selector issue.
                    raise PWError(f"Navigation to {url} returned HTTP {response.status}")
                detail = f"{url} → {response.status if response else 'no response'}"
            elif action == "click":
                page.locator(selector).first.click(timeout=timeout)
                page.wait_for_timeout(180)
            elif action == "fill":
                page.locator(selector).first.fill(value, timeout=timeout)
            elif action == "press":
                page.locator(selector).first.press(value or "Enter", timeout=timeout)
                page.wait_for_timeout(180)
            elif action == "expect_visible":
                page.locator(selector).first.wait_for(state="visible", timeout=timeout)
            elif action == "expect_text":
                locator = page.locator(selector).first
                locator.wait_for(state="visible", timeout=timeout)
                actual = " ".join((locator.inner_text(timeout=timeout) or "").split())
                if value.strip().lower() not in actual.lower():
                    raise PWError(
                        f"expect_text failed for {selector}: expected to contain “{value}”, "
                        f"rendered “{actual[:180]}”"
                    )
                detail = f"{selector} → “{actual[:120]}”"
            elif action == "expect_url":
                page.wait_for_timeout(120)
                current = page.url
                if value.strip().lower() not in current.lower():
                    raise PWError(
                        f"expect_url failed: expected “{value}” in URL, currently {current}"
                    )
                detail = current
            elif action == "wait":
                try:
                    ms = max(0, min(int(float(value or 500)), 5000))
                except ValueError:
                    ms = 500
                page.wait_for_timeout(ms)
                detail = f"{ms}ms"
            else:
                raise PWError(f"Unsupported action: {action}")
            log_entries.append(
                {
                    "index": index,
                    "action": action,
                    "selector": selector,
                    "detail": detail[:400],
                    "status": "ok",
                    "ms": int((time.perf_counter() - started) * 1000),
                }
            )
        except Exception as exc:
            log_entries.append(
                {
                    "index": index,
                    "action": action,
                    "selector": selector,
                    "detail": f"{detail[:300]} — {str(exc).splitlines()[0][:280]}",
                    "status": "failed",
                    "ms": int((time.perf_counter() - started) * 1000),
                }
            )
            return {
                "ok": False,
                "failure_step": index,
                "error_message": str(exc).splitlines()[0][:900] or exc.__class__.__name__,
                "traceback": "".join(traceback.format_exception_only(type(exc), exc))[:6000],
                "steps": log_entries,
            }
    return {"ok": True, "failure_step": None, "error_message": "", "traceback": "", "steps": log_entries}


def _new_evidence() -> dict:
    return {
        "steps": [],
        "console": [],
        "network": [],
        "failed_requests": [],
        "page_title": "",
        "final_url": "",
        "failed_step": None,
    }


def _attach_listeners(page, evidence: dict) -> None:
    def on_console(message):
        try:
            kind = message.type
        except Exception:
            kind = "log"
        if kind in ("error", "warning") and len(evidence["console"]) < MAX_CONSOLE:
            evidence["console"].append({"type": kind, "text": str(message.text)[:600]})

    def on_pageerror(error):
        if len(evidence["console"]) < MAX_CONSOLE:
            evidence["console"].append(
                {"type": "error", "text": f"Uncaught page error: {str(error)[:560]}"}
            )

    def on_requestfailed(request):
        if len(evidence["failed_requests"]) < MAX_NETWORK:
            evidence["failed_requests"].append(
                {
                    "url": request.url[:400],
                    "method": request.method,
                    "failure": str(request.failure or "unknown")[:200],
                }
            )

    def on_response(response):
        try:
            status = response.status
        except Exception:
            return
        if status >= 400 and len(evidence["network"]) < MAX_NETWORK:
            evidence["network"].append(
                {"url": response.url[:400], "status": status, "method": response.request.method}
            )

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("requestfailed", on_requestfailed)
    page.on("response", on_response)


def _run_single(context, project: dict, case: dict, run_id: str) -> dict:
    evidence = _new_evidence()
    steps = case.get("steps") or []
    page = context.new_page()
    page.set_default_timeout(settings.playwright_timeout_ms)
    page.set_default_navigation_timeout(settings.playwright_timeout_ms)
    _attach_listeners(page, evidence)
    result = {
        "status": "passed",
        "duration_ms": 0,
        "failure_step": None,
        "error_message": "",
        "traceback": "",
        "evidence": evidence,
        "screenshot": None,
    }
    started = time.perf_counter()
    try:
        outcome = _execute_steps(page, steps, project["base_url"])
        evidence["steps"] = outcome["steps"]
        evidence["failed_step"] = outcome["failure_step"]
        if not outcome["ok"]:
            result.update(
                status="failed",
                failure_step=outcome["failure_step"],
                error_message=outcome["error_message"],
                traceback=outcome["traceback"],
            )
        evidence["page_title"] = _safe(lambda: page.title(), "")
        evidence["final_url"] = _safe(lambda: page.url, "")
        if result["status"] == "failed":
            result["screenshot"] = _capture(page, run_id)
    except Exception as exc:
        evidence["console"].append({"type": "error", "text": f"Runner error: {str(exc)[:560]}"})
        result.update(
            status="error",
            error_message=str(exc).splitlines()[0][:900],
            traceback=traceback.format_exc()[:6000],
        )
        result["screenshot"] = _capture(page, run_id)
    finally:
        result["duration_ms"] = int((time.perf_counter() - started) * 1000)
        try:
            page.close()
        except Exception:
            pass
    return result


def _safe(fn, fallback):
    try:
        return fn() or fallback
    except Exception:
        return fallback


def _capture(page, run_id: str) -> str | None:
    try:
        target_dir = settings.screenshot_dir / run_id
        target_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{new_id('shot')}.png"
        page.screenshot(path=str(target_dir / filename), full_page=True)
        return f"{run_id}/{filename}"
    except Exception:
        return None


def _record_failure(
    run_id: str, case: dict, message: str, tb: str, status: str = "error"
) -> None:
    evidence = _new_evidence()
    evidence["steps"] = []
    evidence["console"] = [{"type": "error", "text": message[:560]}]
    analysis = analyse(evidence, message, None)
    execute(
        "INSERT INTO results (id, run_id, test_case_id, title, status, duration_ms, failure_step,"
        " error_message, traceback, evidence, root_cause, severity, screenshot, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            new_id("res"),
            run_id,
            case["id"],
            case["title"],
            status,
            0,
            None,
            message[:900],
            tb[:6000],
            json.dumps(evidence, ensure_ascii=False),
            analysis["root_cause"],
            analysis["severity"],
            None,
            utc_now(),
        ),
    )


def execute_run(run_id: str) -> None:
    run = query_one("SELECT * FROM runs WHERE id=?", (run_id,))
    if not run:
        log.warning("Run %s disappeared before execution", run_id)
        return
    project = query_one("SELECT * FROM projects WHERE id=?", (run["project_id"],))
    if not project:
        execute(
            "UPDATE runs SET status='error', note=?, finished_at=? WHERE id=?",
            ("Project was deleted before the run started.", utc_now(), run_id),
        )
        return

    cases = query(
        "SELECT * FROM test_cases WHERE project_id=? AND status='approved' ORDER BY created_at",
        (project["id"],),
    )
    for case in cases:
        try:
            case["steps"] = json.loads(case.get("steps") or "[]")
        except ValueError:
            case["steps"] = []

    started = time.perf_counter()
    execute(
        "UPDATE runs SET status='running', engine='playwright', total=?, started_at=? WHERE id=?",
        (len(cases), utc_now(), run_id),
    )

    if not cases:
        message = "No approved test cases — approve at least one case before running."
        execute(
            "UPDATE runs SET status='error', note=?, finished_at=?, duration_ms=? WHERE id=?",
            (message, utc_now(), int((time.perf_counter() - started) * 1000), run_id),
        )
        return

    status = engine_status()
    if not status["ok"]:
        for case in cases:
            _record_failure(run_id, case, f"Browser engine unavailable. {status['reason']}", "")
        execute(
            "UPDATE runs SET status='error', errored=?, note=?, finished_at=?, duration_ms=? WHERE id=?",
            (
                len(cases),
                f"Browser engine unavailable. {status['reason']}",
                utc_now(),
                int((time.perf_counter() - started) * 1000),
                run_id,
            ),
        )
        return

    from playwright.sync_api import sync_playwright

    passed = failed = errored = 0
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=settings.headless,
                # --no-sandbox keeps the bundled Chromium working inside
                # containers and CI images that disallow user namespaces.
                args=["--disable-dev-shm-usage", "--no-sandbox"],
            )
            try:
                for case in cases:
                    context = browser.new_context(
                        viewport={"width": 1366, "height": 900},
                        locale="en-US",
                        timezone_id="UTC",
                        color_scheme="light",
                        reduced_motion="reduce",
                        ignore_https_errors=True,
                        user_agent=(
                            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 QASentinel/1.0"
                        ),
                    )
                    try:
                        outcome = _run_single(context, project, case, run_id)
                    finally:
                        try:
                            context.close()
                        except Exception:
                            pass

                    if outcome["status"] == "passed":
                        passed += 1
                        analysis = {
                            "root_cause": "All approved steps completed and every assertion held.",
                            "severity": "",
                            "source": "rules",
                        }
                    elif outcome["status"] == "error":
                        errored += 1
                        analysis = analyse(
                            outcome["evidence"], outcome["error_message"], outcome["failure_step"]
                        )
                    else:
                        failed += 1
                        analysis = analyse(
                            outcome["evidence"], outcome["error_message"], outcome["failure_step"]
                        )

                    execute(
                        "INSERT INTO results (id, run_id, test_case_id, title, status, duration_ms,"
                        " failure_step, error_message, traceback, evidence, root_cause, severity,"
                        " screenshot, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            new_id("res"),
                            run_id,
                            case["id"],
                            case["title"],
                            outcome["status"],
                            outcome["duration_ms"],
                            outcome["failure_step"],
                            outcome["error_message"][:900],
                            outcome["traceback"][:6000],
                            json.dumps(outcome["evidence"], ensure_ascii=False),
                            analysis["root_cause"],
                            analysis["severity"],
                            outcome["screenshot"],
                            utc_now(),
                        ),
                    )
                    execute(
                        "UPDATE runs SET passed=?, failed=?, errored=? WHERE id=?",
                        (passed, failed, errored, run_id),
                    )
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
    except Exception as exc:
        log.exception("Run %s crashed", run_id)
        execute(
            "UPDATE runs SET status='error', note=?, finished_at=?, duration_ms=? WHERE id=?",
            (
                f"Runner crashed: {str(exc)[:400]}",
                utc_now(),
                int((time.perf_counter() - started) * 1000),
                run_id,
            ),
        )
        return

    final_status = "passed" if failed == 0 and errored == 0 else "failed"
    execute(
        "UPDATE runs SET status=?, finished_at=?, duration_ms=? WHERE id=?",
        (final_status, utc_now(), int((time.perf_counter() - started) * 1000), run_id),
    )


def start_run(run_id: str) -> None:
    thread = threading.Thread(target=_guarded_execute, args=(run_id,), daemon=True, name=f"run-{run_id}")
    thread.start()


def _guarded_execute(run_id: str) -> None:
    try:
        execute_run(run_id)
    except Exception as exc:  # last-resort safety net
        log.exception("Unhandled runner failure for %s", run_id)
        execute(
            "UPDATE runs SET status='error', note=?, finished_at=? WHERE id=?",
            (f"Unhandled runner failure: {str(exc)[:300]}", utc_now(), run_id),
        )
