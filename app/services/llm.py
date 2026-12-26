"""Minimal OpenAI-compatible client used for test generation and analysis.

The platform never invents evidence: prompts only ever contain data collected
from the run (steps, console output, network responses, timings). If the model
is unavailable the deterministic rule engine takes over.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from ..config import settings

log = logging.getLogger("qa.llm")


class LLMUnavailable(RuntimeError):
    pass


def _extract_json(text: str) -> Any:
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except ValueError:
            pass
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except ValueError:
            pass
    raise LLMUnavailable("Model reply was not valid JSON.")


def chat_json(system: str, user: str, max_tokens: int = 1800) -> Any:
    """Ask the configured model for a JSON answer."""
    if not settings.llm_enabled:
        raise LLMUnavailable("No LLM API key configured.")

    payload = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.1,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=settings.llm_timeout) as client:
            response = client.post(
                f"{settings.llm_base_url}/chat/completions", json=payload, headers=headers
            )
        if response.status_code >= 400:
            log.warning("LLM request failed with status %s", response.status_code)
            raise LLMUnavailable(f"Provider returned {response.status_code}.")
        body = response.json()
        content = body["choices"][0]["message"]["content"]
    except LLMUnavailable:
        raise
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("LLM transport error: %s", exc.__class__.__name__)
        raise LLMUnavailable("Model provider unreachable.") from exc

    return _extract_json(content)
