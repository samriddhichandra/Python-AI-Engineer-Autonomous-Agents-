"""
LLM client with RETRY & FALLBACK LOGIC.

This is the mandatory "one real engineering improvement" for the assignment.

Why this improvement:
  Free-tier LLM APIs (Groq/Gemini/etc.) are flaky in practice: rate limits,
  transient 5xx errors, timeouts, or simply no API key being configured in
  the grading environment. An agent that just crashes whenever the LLM
  hiccups is not "autonomous" -- it is brittle. So every call to the model
  goes through:

    1. RETRY: up to `LLM_MAX_RETRIES` attempts with exponential backoff
       + jitter, for transient errors (timeouts, connection errors, 429/5xx).
    2. FALLBACK: if all retries are exhausted (or no API key is present at
       all), the agent transparently switches to a deterministic, rule-based
       local generator so the end-to-end flow ALWAYS completes and always
       returns a valid, schema-conformant result -- never a 500 error.

The rest of the codebase (planner.py, executor.py) does not know or care
whether a given piece of text came from the live LLM or the fallback path;
it only cares that `LLMClient.complete_json(...)` / `complete_text(...)`
return validated data. The response also reports which mode was used
(`llm_mode: "live" | "fallback"`) for observability.
"""
from __future__ import annotations

import json
import random
import time
from typing import Optional

import requests

from app.config import settings


class LLMUnavailableError(Exception):
    """Raised internally when the live LLM cannot be used after all retries."""


class LLMClient:
    def __init__(self) -> None:
        self.api_key = settings.GROQ_API_KEY
        self.model = settings.GROQ_MODEL
        self.url = settings.GROQ_BASE_URL
        self.max_retries = settings.LLM_MAX_RETRIES
        self.backoff_base = settings.LLM_BACKOFF_BASE_SECONDS
        self.timeout = settings.LLM_TIMEOUT_SECONDS
        # Flipped to True the first time we fall back, so the API response
        # can be honest with the caller about degraded mode.
        self.used_fallback = False

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def complete_text(self, system_prompt: str, user_prompt: str, fallback_fn):
        """
        Return (content, used_fallback_for_this_call). `self.used_fallback` is
        also set to True (and stays True) the moment ANY call in this
        client's lifetime falls back, so the overall response can report
        llm_mode="fallback" if even one step degraded.
        """
        try:
            content = self._call_with_retry(system_prompt, user_prompt)
            return content, False
        except LLMUnavailableError:
            self.used_fallback = True
            return fallback_fn(), True

    def complete_json(self, system_prompt: str, user_prompt: str, fallback_fn):
        """
        Return (parsed_json, used_fallback_for_this_call).
        Falls back to `fallback_fn()` (which must return already-valid data)
        if the live call fails OR the model returns unparsable JSON.
        """
        try:
            raw = self._call_with_retry(system_prompt, user_prompt)
            return self._extract_json(raw), False
        except (LLMUnavailableError, ValueError):
            self.used_fallback = True
            return fallback_fn(), True

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _call_with_retry(self, system_prompt: str, user_prompt: str) -> str:
        if not self.api_key:
            # No point retrying network calls we know will 401 -- go straight
            # to fallback, but through the same exception path so callers
            # have one place to handle it.
            raise LLMUnavailableError("No GROQ_API_KEY configured; using fallback mode.")

        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return self._call_groq(system_prompt, user_prompt)
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = exc
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                last_error = exc
                # Do not waste retries on permanent errors (bad request, auth).
                if status is not None and status not in (429, 500, 502, 503, 504):
                    break
            except Exception as exc:  # noqa: BLE001 - last line of defense
                last_error = exc

            if attempt < self.max_retries:
                sleep_for = self.backoff_base * (2 ** (attempt - 1)) + random.uniform(0, 0.25)
                time.sleep(sleep_for)

        raise LLMUnavailableError(f"LLM call failed after {self.max_retries} attempts: {last_error}")

    def _call_groq(self, system_prompt: str, user_prompt: str) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.4,
        }
        resp = requests.post(self.url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    @staticmethod
    def _extract_json(raw: str):
        """Model output sometimes wraps JSON in markdown fences or prose."""
        text = raw.strip()
        if "```" in text:
            parts = text.split("```")
            for part in parts:
                part = part.strip()
                if part.startswith("json"):
                    part = part[4:].strip()
                if part.startswith("{") or part.startswith("["):
                    text = part
                    break
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("No JSON object found in model output")
        return json.loads(text[start : end + 1])
