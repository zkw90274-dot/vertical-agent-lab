"""Minimal OpenAI-compatible chat client.

This module intentionally assumes the service exposes POST /chat/completions
with the common OpenAI request/response shape. If your provider uses a
different protocol, adapt only this file.

Resilience (optional, off by default): when ``Settings.max_retries > 0`` the
client retries only transient failures (HTTP 429/5xx, timeouts, connection
errors) with exponential backoff plus full jitter, honours ``Retry-After``
(capped by ``retry_max_delay_s``), and stops before ``retry_deadline_s`` is
exceeded. Non-retryable 4xx responses and malformed/empty 200 responses are
raised immediately. ``max_retries`` defaults to 0 so evaluation runs keep
reproducible single-attempt semantics.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import Settings


def is_loopback_url(url: str) -> bool:
    """True for localhost targets, which must bypass system HTTP proxies."""
    host = (urlparse(str(url)).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


class LLMError(RuntimeError):
    """Raised when the model call fails."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class LLMResult:
    content: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: float
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_message: dict[str, Any] = field(default_factory=dict)


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        price_overrides: dict[str, tuple[float, float]] | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        rng: random.Random | None = None,
        clock_fn: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings
        self.price_overrides = dict(price_overrides or {})
        self._transport = transport
        self._sleep = sleep_fn or time.sleep
        self._rng = rng or random.Random()
        self._clock = clock_fn or time.monotonic

    def _prices_for(self, model: str) -> tuple[float, float]:
        """Return (input, output) USD/1M prices for a model."""
        override = self.price_overrides.get(model)
        if override is not None:
            return override
        return (
            self.settings.input_price_per_1m,
            self.settings.output_price_per_1m,
        )

    def _post_once(
        self, url: str, payload: dict[str, object], headers: dict[str, str]
    ) -> tuple[httpx.Response | None, tuple[LLMError, BaseException] | None]:
        try:
            with httpx.Client(
                timeout=self.settings.timeout_s,
                transport=self._transport,
                trust_env=not is_loopback_url(url),
            ) as client:
                response = client.post(url, json=payload, headers=headers)
            return response, None
        except httpx.TimeoutException as exc:
            error = LLMError(f"Request timed out after {self.settings.timeout_s:g}s")
            return None, (error, exc)
        except httpx.HTTPError as exc:
            return None, (LLMError(f"HTTP error: {exc}"), exc)

    @staticmethod
    def _retryable_status(status_code: int) -> bool:
        return status_code == 429 or 500 <= status_code < 600

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        headers = getattr(response, "headers", None) or {}
        raw = headers.get("Retry-After")
        if not raw:
            return None
        raw = str(raw).strip()
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
        try:
            when = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, when.timestamp() - time.time())

    def _backoff_delay(self, attempt: int, retry_after: float | None) -> float:
        """Delay before retry number `attempt + 1` (full jitter)."""
        max_delay = max(0.0, self.settings.retry_max_delay_s)
        if retry_after is not None:
            return min(retry_after, max_delay)
        base = max(0.0, self.settings.retry_base_delay_s)
        if base <= 0 or max_delay <= 0:
            return 0.0
        cap = min(max_delay, base * (2**attempt))
        return self._rng.uniform(0.0, cap)

    def _can_retry(self, attempt: int, max_retries: int, deadline_at: float | None) -> bool:
        if attempt >= max_retries:
            return False
        if deadline_at is not None and self._clock() >= deadline_at:
            return False
        return True

    def _wait(self, delay: float, deadline_at: float | None) -> bool:
        if deadline_at is not None and self._clock() + delay >= deadline_at:
            return False
        if delay > 0:
            self._sleep(delay)
        return True

    @staticmethod
    def _final_error(error: LLMError, attempts: int) -> LLMError:
        if attempts <= 1:
            return error
        return LLMError(
            f"{error} (after {attempts} attempts)",
            status_code=error.status_code,
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 1024,
        response_format: dict | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        model: str | None = None,
    ) -> LLMResult:
        url = f"{self.settings.base_url.rstrip('/')}/chat/completions"
        selected_model = model or self.settings.model
        payload: dict[str, object] = {
            "model": selected_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if tools is not None:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        headers = {
            "Authorization": f"Bearer {self.settings.api_key}",
            "Content-Type": "application/json",
        }

        max_retries = max(0, int(self.settings.max_retries))
        deadline_at: float | None = None
        if self.settings.retry_deadline_s > 0:
            deadline_at = self._clock() + self.settings.retry_deadline_s

        started = time.perf_counter()
        attempt = 0
        while True:
            response, network_error = self._post_once(url, payload, headers)
            if network_error is not None:
                error, cause = network_error
                if not self._can_retry(attempt, max_retries, deadline_at):
                    raise self._final_error(error, attempt + 1) from cause
                delay = self._backoff_delay(attempt, None)
                if not self._wait(delay, deadline_at):
                    raise self._final_error(error, attempt + 1) from cause
                attempt += 1
                continue

            assert response is not None
            if response.status_code != 200:
                body = response.text[:500]
                error = LLMError(
                    f"API returned HTTP {response.status_code}: {body}",
                    status_code=response.status_code,
                )
                if not self._retryable_status(response.status_code) or not self._can_retry(
                    attempt, max_retries, deadline_at
                ):
                    raise self._final_error(error, attempt + 1)
                delay = self._backoff_delay(
                    attempt, self._retry_after_seconds(response)
                )
                if not self._wait(delay, deadline_at):
                    raise self._final_error(error, attempt + 1)
                attempt += 1
                continue

            latency_ms = (time.perf_counter() - started) * 1000
            return self._parse_response(response, selected_model, latency_ms)

    def _parse_response(
        self, response: httpx.Response, selected_model: str, latency_ms: float
    ) -> LLMResult:
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMError(
                f"API returned non-JSON content: {response.text[:500]}"
            ) from exc

        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(
                f"Unexpected response shape: {str(data)[:500]}"
            ) from exc

        content = message.get("content") or ""
        tool_calls = message.get("tool_calls") or []

        if not content and not tool_calls:
            # Include the choice so finish_reason (length vs stop) tells a
            # truncated answer apart from a model that simply said nothing.
            raise LLMError(
                f"API returned empty content: {str(data.get('choices'))[:500]}"
            )

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        input_price, output_price = self._prices_for(selected_model)
        cost_usd = (
            prompt_tokens / 1_000_000 * input_price
            + completion_tokens / 1_000_000 * output_price
        )

        return LLMResult(
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            tool_calls=tool_calls,
            raw_message=message,
        )
