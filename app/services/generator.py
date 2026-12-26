"""Test case generation.

Two engines:
  * ``ai``        — the configured LLM, constrained to a strict step schema.
  * ``heuristic`` — deterministic requirement parser that always works offline.

Generated cases always land in ``draft`` status: nothing runs until a human
approves it (see brain.md development rules).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from ..config import settings
from ..services.llm import LLMUnavailable, chat_json

log = logging.getLogger("qa.generator")

ALLOWED_ACTIONS = {
    "goto",
    "click",
    "fill",
    "press",
    "expect_visible",
    "expect_text",
    "expect_url",
    "wait",
}

PRIORITIES = {"low", "medium", "high", "critical"}

SYSTEM_PROMPT = """You are a senior QA engineer writing browser test steps.
Return JSON only, shaped exactly like:
{"cases":[{"title":"...","intent":"...","expected":"...","priority":"high",
"steps":[{"action":"goto","selector":"/","value":"","note":"..."}]}]}

Rules:
- Allowed actions: goto, click, fill, press, expect_visible, expect_text, expect_url, wait.
- goto: selector = path or absolute URL. click/fill/expect_*: selector = CSS selector.
- expect_text: selector plus value (expected substring). expect_url: value is a URL fragment.
- fill/press: value holds the input value or key name.
- Use realistic, conventional selectors (input[type=email], button[type=submit], h1...).
- 3 to 6 steps per case, one clear assertion minimum.
- Never claim a test passed. You are only writing the plan.
- Do not invent product features that are absent from the requirements."""


# --------------------------------------------------------------------------- #
# normalisation
# --------------------------------------------------------------------------- #
def _clean_step(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    action = str(raw.get("action", "")).strip().lower()
    if action not in ALLOWED_ACTIONS:
        return None
    selector = str(raw.get("selector") or raw.get("target") or "").strip()[:400]
    value = raw.get("value", "")
    if isinstance(value, (int, float)):
        value = str(value)
    value = str(value or "").strip()[:400]
    note = str(raw.get("note", "")).strip()[:240]
    if action == "goto" and not selector:
        selector = "/"
    if action != "goto" and not selector:
        return None
    if action in {"expect_text", "expect_url"} and not value:
        return None
    if action == "wait" and not value:
        value = "500"
    return {"action": action, "selector": selector, "value": value, "note": note}


def normalise_steps(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    steps = [s for s in (_clean_step(item) for item in raw) if s]
    return steps[:20]


def _clean_case(raw: dict, origin: str) -> dict | None:
    title = str(raw.get("title", "")).strip()
    if not title:
        return None
    steps = normalise_steps(raw.get("steps"))
    if len(steps) < 2:
        return None
    priority = str(raw.get("priority", "")).strip().lower()
    return {
        "title": title[:160],
        "intent": str(raw.get("intent", "")).strip()[:400],
        "expected": str(raw.get("expected", "")).strip()[:400],
        "priority": priority if priority in PRIORITIES else "medium",
        "steps": steps,
        "origin": origin,
    }


# --------------------------------------------------------------------------- #
# AI engine
# --------------------------------------------------------------------------- #
def generate_with_ai(requirements: str, base_url: str, count: int) -> list[dict]:
    user_prompt = (
        f"Product under test: {base_url}\n"
        f"Write up to {count} browser test cases covering these requirements.\n\n"
        f"Requirements:\n{requirements[:6000]}"
    )
    data = chat_json(SYSTEM_PROMPT, user_prompt)
    cases_raw: Any = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases_raw, list):
        raise LLMUnavailable("Model reply did not contain a cases array.")
    cases = [c for c in (_clean_case(item, "ai") for item in cases_raw if isinstance(item, dict)) if c]
    if not cases:
        raise LLMUnavailable("Model reply contained no usable test cases.")
    return cases[:count]


# --------------------------------------------------------------------------- #
# heuristic engine
# --------------------------------------------------------------------------- #
LOGIN_WORDS = ("login", "log in", "sign in", "signin", "authenticate", "credential")
SIGNUP_WORDS = ("signup", "sign up", "register", "create account", "onboard")
SEARCH_WORDS = ("search", "filter", "query", "find", "lookup")
FORM_WORDS = ("contact", "enquiry", "inquiry", "feedback", "submit", "apply", "subscribe")
CART_WORDS = ("cart", "checkout", "payment", "order", "purchase", "billing", "pay")
NAV_WORDS = ("navigate", "navigation", "menu", "link", "header", "footer")
VALIDATION_WORDS = ("validation", "invalid", "required", "error message", "empty")
A11Y_WORDS = ("accessib", "alt text", "contrast", "screen reader", "keyboard")
PERF_WORDS = ("performance", "load", "fast", "speed", "latency", "responsive", "mobile")

HIGH_PRIORITY = ("payment", "checkout", "login", "password", "security", "privacy", "data loss")
LOW_PRIORITY = ("style", "tooltip", "footer", "colour", "copy", "typo")


def _pick_priority(text: str) -> str:
    low = text.lower()
    if any(word in low for word in HIGH_PRIORITY):
        return "high"
    if any(word in low for word in LOW_PRIORITY):
        return "low"
    return "medium"


def _requirement_lines(requirements: str) -> list[str]:
    lines: list[str] = []
    for raw in re.split(r"[\n\r]+", requirements or ""):
        line = re.sub(r"^\s*(?:[-*•●>]|\d+[.)])\s*", "", raw).strip()
        if len(line) >= 8:
            lines.append(line)
    if not lines and (requirements or "").strip():
        sentences = re.split(r"(?<=[.!?])\s+", requirements.strip())
        lines = [s.strip() for s in sentences if len(s.strip()) >= 8]
    return lines[:40]


def _kind(text: str) -> str:
    low = text.lower()
    if any(w in low for w in LOGIN_WORDS):
        return "login"
    if any(w in low for w in SIGNUP_WORDS):
        return "signup"
    if any(w in low for w in CART_WORDS):
        return "checkout"
    if any(w in low for w in FORM_WORDS):
        return "form"
    if any(w in low for w in SEARCH_WORDS):
        return "search"
    if any(w in low for w in A11Y_WORDS):
        return "a11y"
    if any(w in low for w in VALIDATION_WORDS):
        return "validation"
    if any(w in low for w in PERF_WORDS):
        return "smoke"
    if any(w in low for w in NAV_WORDS):
        return "navigation"
    return "smoke"


def _steps_for(kind: str) -> list[dict]:
    def step(action: str, selector: str, value: str = "", note: str = "") -> dict:
        return {"action": action, "selector": selector, "value": value, "note": note}

    if kind == "login":
        return [
            step("goto", "/login", note="Adjust the path to the real sign-in route"),
            step("expect_visible", "form", note="The sign-in form must render"),
            step("fill", 'input[type="email"], input[name="email"]', "qa.tester@example.com"),
            step("fill", 'input[type="password"]', "QaSentinel!2026"),
            step("click", 'button[type="submit"]'),
            step("expect_visible", "body", note="Replace with the post-login marker"),
        ]
    if kind == "signup":
        return [
            step("goto", "/signup"),
            step("expect_visible", "form"),
            step("fill", 'input[name="name"]', "QA Tester"),
            step("fill", 'input[type="email"]', "new.tester@example.com"),
            step("fill", 'input[type="password"]', "QaSentinel!2026"),
            step("click", 'button[type="submit"]'),
            step("expect_visible", "body"),
        ]
    if kind == "checkout":
        return [
            step("goto", "/"),
            step("click", '[data-testid="add-to-cart"], button.add-to-cart'),
            step("goto", "/cart"),
            step("expect_visible", '[data-testid="cart-line"], .cart-item'),
            step("click", 'button[data-testid="checkout"], a.checkout'),
            step("expect_visible", '[data-testid="payment-form"]'),
        ]
    if kind == "form":
        return [
            step("goto", "/contact"),
            step("expect_visible", "form"),
            step("fill", 'textarea, input[name="message"]', "Automated QA enquiry"),
            step("fill", 'input[type="email"]', "qa.tester@example.com"),
            step("click", 'button[type="submit"]'),
            step("expect_visible", '[role="status"], .success, .confirmation'),
        ]
    if kind == "search":
        return [
            step("goto", "/"),
            step("fill", 'input[type="search"], input[name="q"]', "test"),
            step("press", 'input[type="search"], input[name="q"]', "Enter"),
            step("expect_visible", '[data-testid="results"], .results, .search-results'),
        ]
    if kind == "validation":
        return [
            step("goto", "/contact"),
            step("expect_visible", "form"),
            step("click", 'button[type="submit"]', note="Submit while the form is still empty"),
            step("expect_text", "body", "required", note="Look for an inline validation message"),
        ]
    if kind == "a11y":
        return [
            step("goto", "/"),
            step("expect_visible", "main, #main, body"),
            step("expect_visible", "img[alt], header, nav", note="Check landmark markup exists"),
            step("press", "body", "Tab"),
            step("expect_visible", ":focus", note="Keyboard focus must be visible"),
        ]
    if kind == "navigation":
        return [
            step("goto", "/"),
            step("expect_visible", "nav a, header a"),
            step("click", "nav a, header a"),
            step("expect_url", "body", note="Confirm the click changed the URL or content"),
        ]
    return [
        step("goto", "/"),
        step("expect_visible", "body"),
        step("expect_text", "h1", "", note="Fill in the expected heading text"),
        step("wait", "body", "400"),
    ]


def generate_heuristic(requirements: str, base_url: str, count: int) -> list[dict]:
    lines = _requirement_lines(requirements)
    if not lines:
        lines = [
            "Home page responds and renders primary heading",
            "Sign in form is reachable and accepts credentials",
            "Primary search control returns results",
            "Contact form confirms submission",
            "Main navigation links resolve without errors",
        ]
    cases: list[dict] = []
    for line in lines:
        kind = _kind(line)
        steps = _steps_for(kind)
        cases.append(
            {
                "title": line[:160],
                "intent": f"Verify the requirement: {line[:260]}",
                "expected": f"The product behaves as described: {line[:200]}",
                "priority": _pick_priority(line),
                "steps": steps,
                "origin": "heuristic",
            }
        )
        if len(cases) >= count:
            break
    if not cases:
        cases = [
            {
                "title": "Home page loads without browser errors",
                "intent": "Smoke-check the entry point of the product.",
                "expected": "The landing page renders a body element.",
                "priority": "high",
                "steps": _steps_for("smoke"),
                "origin": "heuristic",
            }
        ]
    return cases


def generate(requirements: str, base_url: str, count: int) -> tuple[list[dict], str, str]:
    """Return (cases, engine, note)."""
    count = max(1, min(int(count or 5), settings.max_generate_count))
    requirements = (requirements or "").strip()[:8000]
    if settings.llm_enabled and requirements:
        try:
            cases = generate_with_ai(requirements, base_url, count)
            return cases, "ai", f"Generated by {settings.llm_model}."
        except LLMUnavailable as exc:
            log.info("AI generation fell back to heuristics: %s", exc)
            return (
                generate_heuristic(requirements, base_url, count),
                "heuristic",
                f"AI model unavailable ({exc}). Deterministic requirement parser used instead.",
            )
    note = (
        "Deterministic requirement parser used. Add OPENAI_API_KEY for AI-authored steps."
        if not settings.llm_enabled
        else "Add requirements text so the AI can write steps."
    )
    return generate_heuristic(requirements, base_url, count), "heuristic", note
