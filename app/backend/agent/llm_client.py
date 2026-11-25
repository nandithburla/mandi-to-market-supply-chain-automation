"""
OpenRouter client with defensive error handling.

* The API key is read ONLY from the OPENROUTER_API_KEY environment variable (on the server it is
  injected by systemd from a root-only file that Ansible Vault writes). It is never logged.
* Short timeouts, one retry for temporary failures (timeouts, HTTP 429/5xx).
* Circuit breaker: after repeated failures the LLM is skipped for a cool-down period, so users get
  the database answer immediately instead of waiting on a dead service.
"""

from __future__ import annotations

import logging
import os
import threading
import time

import requests

logger = logging.getLogger("agent.llm")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openrouter/free"


class LLMError(Exception):
    """Raised for any LLM failure. `reason` is short and safe to log (never contains the key)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _Breaker:
    def __init__(self):
        self.failures = 0
        self.open_until = 0.0
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            return time.monotonic() >= self.open_until

    def success(self):
        with self.lock:
            self.failures = 0
            self.open_until = 0.0

    def failure(self, threshold: int, cooldown: float):
        with self.lock:
            self.failures += 1
            if self.failures >= threshold:
                self.open_until = time.monotonic() + cooldown
                self.failures = 0
                logger.warning("LLM circuit breaker opened for %.0fs after repeated failures", cooldown)


_breaker = _Breaker()


def reset_breaker() -> None:
    _breaker.success()


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


class LLMClient:
    def __init__(self, session: requests.Session | None = None):
        self.api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip() or None
        self.model = (os.getenv("OPENROUTER_MODEL") or DEFAULT_MODEL).strip()
        self.connect_timeout = _env_float("OPENROUTER_CONNECT_TIMEOUT", 5.0)
        self.read_timeout = _env_float("OPENROUTER_READ_TIMEOUT", 20.0)
        self.max_retries = int(_env_float("OPENROUTER_MAX_RETRIES", 1))
        self.breaker_threshold = int(_env_float("OPENROUTER_BREAKER_THRESHOLD", 3))
        self.breaker_cooldown = _env_float("OPENROUTER_BREAKER_COOLDOWN", 60.0)
        self.session = session or requests

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def complete(self, messages: list[dict], max_tokens: int = 500, temperature: float = 0.0) -> str:
        if not self.configured:
            raise LLMError("not_configured")
        if not _breaker.allow():
            raise LLMError("circuit_open")

        payload = {"model": self.model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-Title": "Mandi-to-Market Supply Chain Automation",
        }
        last_reason = "unknown"
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.session.post(OPENROUTER_URL, headers=headers, json=payload,
                                         timeout=(self.connect_timeout, self.read_timeout))
            except requests.Timeout:
                last_reason = "timeout"
            except requests.RequestException as exc:
                last_reason = f"network_error:{type(exc).__name__}"
            else:
                if resp.status_code == 200:
                    try:
                        content = resp.json()["choices"][0]["message"]["content"]
                    except (ValueError, KeyError, IndexError, TypeError):
                        last_reason = "bad_response_format"
                    else:
                        if isinstance(content, str) and content.strip():
                            _breaker.success()
                            return content.strip()
                        last_reason = "empty_response"
                    break  # a malformed 200 will not improve on retry
                last_reason = f"http_{resp.status_code}"
                if resp.status_code not in (408, 429, 500, 502, 503, 504):
                    break  # 401/403/404 etc. are not temporary
            if attempt < self.max_retries:
                time.sleep(min(1.0 * (attempt + 1), 2.0))

        _breaker.failure(self.breaker_threshold, self.breaker_cooldown)
        logger.warning("LLM call failed (%s, model=%s)", last_reason, self.model)
        raise LLMError(last_reason)


def get_client() -> LLMClient:
    """A fresh client each call so configuration changes (e.g. in tests) take effect immediately."""
    return LLMClient()
