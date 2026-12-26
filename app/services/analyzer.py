"""Evidence-driven root cause analysis and severity suggestion.

The rule engine is the source of truth. The optional LLM layer receives the
same evidence payload and may add a human-readable explanation, but its output
is validated and never used to decide whether a test passed or failed.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..config import settings
from ..services.llm import LLMUnavailable, chat_json

log = logging.getLogger("qa.analyzer")

SEVERITY_LEVELS = ["low", "medium", "high", "critical"]

SYSTEM_PROMPT = """You are a QA failure investigator. You receive structured evidence
collected by a headless browser run. Explain the most likely cause using ONLY the
evidence. Do not invent stack traces, HTTP codes or elements that are not present.
Return JSON only:
{"root_cause":"one or two sentences","severity":"low|medium|high|critical",
"confidence":0.0,"remediation":"one concrete next step","factors":["evidence-based bullet"]}"""


def _net_summary(evidence: dict) -> tuple[int, int]:
    bad = evidence.get("network") or []
    server = sum(1 for r in bad if 500 <= int(r.get("status") or 0) < 600)
    client = sum(1 for r in bad if 400 <= int(r.get("status") or 0) < 500)
    return server, client


def _rule_analysis(evidence: dict, error_message: str, failure_step: int | None) -> dict:
    console = evidence.get("console") or []
    failed_requests = evidence.get("failed_requests") or []
    steps = evidence.get("steps") or []
    server_errors, client_errors = _net_summary(evidence)
    step_label = f"step {failure_step}" if failure_step else "the final step"
    error_low = (error_message or "").lower()

    def result(cause: str, severity: str, confidence: float, remediation: str, factors: list[str]) -> dict:
        return {
            "root_cause": cause,
            "severity": severity,
            "confidence": round(confidence, 2),
            "remediation": remediation,
            "factors": factors[:6],
            "source": "rules",
        }

    refused = [
        r for r in failed_requests
        if any(token in str(r.get("failure", "")).upper() for token in ("CONNECTION_REFUSED", "NAME_NOT_RESOLVED", "ERR_ABORTED", "ERR_CONNECTION"))
    ]
    if refused:
        target = refused[0].get("url", "the target route")
        return result(
            f"The browser could not establish a connection to {target}. The host refused the request "
            "or the DNS entry does not resolve, so the page never had a chance to render.",
            "critical",
            0.9,
            "Confirm the URL is publicly reachable (curl the route from the runner host) and that the "
            "server is listening on the expected port.",
            [f"{len(refused)} failed network request(s)", f"First failure: {refused[0].get('failure')}"],
        )

    if server_errors:
        first = next(r for r in (evidence.get("network") or []) if 500 <= int(r.get("status") or 0) < 600)
        return result(
            f"The server returned HTTP {first.get('status')} for {first.get('url')}, so the page could not "
            f"render the state {step_label} expected. This is a backend failure, not a selector problem.",
            "critical",
            0.85,
            f"Reproduce the {first.get('method', 'GET')} request to {first.get('url')} and read the server "
            "logs for the 5xx cause before re-running the suite.",
            [f"HTTP {first.get('status')} on {first.get('url')}", f"{server_errors} server error response(s)"],
        )

    if client_errors and any(401 == int(r.get("status") or 0) or 403 == int(r.get("status") or 0) for r in (evidence.get("network") or [])):
        return result(
            "The product rejected the request with 401/403, so the session or permission context was missing "
            "when the step executed.",
            "high",
            0.8,
            "Make the test sign in first, or use a dedicated QA account with the required role.",
            ["Authentication/authorisation response detected"],
        )

    js_errors = [c for c in console if c.get("type") == "error"]
    fatals = [
        c for c in js_errors
        if any(token in str(c.get("text", "")) for token in ("is not a function", "undefined", "Cannot read", "Uncaught", "TypeError", "ReferenceError"))
    ]
    if fatals:
        return result(
            "An uncaught JavaScript exception fired before the assertion could be satisfied: "
            f"“{str(fatals[0].get('text'))[:180]}”. The UI state the test waits for is never produced.",
            "high",
            0.8,
            "Open the page with the browser devtools console, fix the failing handler, and add a guard "
            "so a script error cannot blank the view.",
            [f"{len(js_errors)} console error(s)", "Runtime exception captured"],
        )

    if "strict mode violation" in error_low:
        return result(
            "The locator matched more than one element, so Playwright refused to guess which one to use.",
            "medium",
            0.9,
            "Tighten the selector (add a data-testid or scope it to the form) so exactly one node matches.",
            ["Ambiguous selector"],
        )

    if "timeout" in error_low and any(word in error_low for word in ("locator", "waiting for", "element", "visible")):
        selector_hint = ""
        for step in reversed(steps):
            if step.get("status") == "failed":
                selector_hint = step.get("detail", "")
                break
        return result(
            "The element the test waits for never became visible or attached. Either the selector no longer "
            "matches the DOM (UI refactor / renamed class) or the component failed to mount. "
            + (f"Evidence: {selector_hint[:160]}" if selector_hint else ""),
            "high",
            0.75,
            "Re-record the selector against the live DOM, then check whether the component renders at all "
            "without JavaScript automation.",
            ["Timeout waiting for an element", "No 5xx response captured"],
        )

    if "expect_text" in error_low or "text" in error_low and "expected" in error_low:
        return result(
            f"The page rendered, but its text did not match the approved expectation at {step_label}. "
            "This is usually changed copy, a locale switch, or data that differs from the fixture.",
            "medium",
            0.7,
            "Diff the rendered text against the expected string; if the content change is intentional, "
            "update the approved test case.",
            ["Rendered text mismatch", "Network responses healthy"],
        )

    if not steps:
        return result(
            "The run failed before any step could execute: " + (error_message[:200] or "unknown engine error"),
            "high",
            0.6,
            "Check the runner logs and confirm the browser engine is installed.",
            ["No step evidence recorded"],
        )

    return result(
        f"The assertion at {step_label} did not hold: {error_message[:220] or 'no detail captured'}. "
        "No server error, network failure or console exception was recorded alongside it.",
        "medium",
        0.5,
        "Inspect the captured screenshot and step log, then reproduce the flow manually to confirm the defect.",
        ["Assertion failure without correlated system error"],
    )


def _ai_analysis(evidence: dict, error_message: str, basis: dict) -> dict | None:
    if not settings.llm_enabled:
        return None
    payload = {
        "error_message": error_message[:1200],
        "failed_step": evidence.get("failed_step"),
        "step_log": evidence.get("steps", [])[:12],
        "console": evidence.get("console", [])[:12],
        "network": evidence.get("network", [])[:12],
        "failed_requests": evidence.get("failed_requests", [])[:8],
        "page_title": evidence.get("page_title", ""),
        "final_url": evidence.get("final_url", ""),
        "rule_engine_hypothesis": basis["root_cause"],
    }
    try:
        data = chat_json(SYSTEM_PROMPT, json.dumps(payload, indent=2)[:7000], max_tokens=700)
    except LLMUnavailable as exc:
        log.info("AI analysis unavailable: %s", exc)
        return None
    if not isinstance(data, dict):
        return None
    cause = str(data.get("root_cause", "")).strip()
    if len(cause) < 12:
        return None
    severity = str(data.get("severity", "")).strip().lower()
    factors = [str(f)[:220] for f in (data.get("factors") or []) if str(f).strip()][:6]
    return {
        "root_cause": cause[:900],
        "severity": severity if severity in SEVERITY_LEVELS else basis["severity"],
        "confidence": basis["confidence"],
        "remediation": str(data.get("remediation", "")).strip()[:500] or basis["remediation"],
        "factors": factors or basis["factors"],
        "source": "ai",
    }


def analyse(evidence: dict, error_message: str, failure_step: int | None) -> dict:
    basis = _rule_analysis(evidence, error_message, failure_step)
    enriched = _ai_analysis(evidence, error_message, basis)
    return enriched or basis


def severity_for_priority(priority: str) -> str:
    return {
        "critical": "critical",
        "high": "high",
        "medium": "medium",
        "low": "low",
    }.get(priority, "medium")


def severity_rank(severity: str) -> int:
    try:
        return SEVERITY_LEVELS.index(severity)
    except ValueError:
        return 1
