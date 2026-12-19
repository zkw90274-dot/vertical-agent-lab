"""Minimal OpenAI-compatible chat client.

This module intentionally assumes the service exposes POST /chat/completions
with the common OpenAI request/response shape. If your provider uses a
different protocol, adapt only this file.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import Settings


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
    ) -> None:
        self.settings = settings
        self.price_overrides = dict(price_overrides or {})

    def _prices_for(self, model: str) -> tuple[float, float]:
        """Return (input, output) USD/1M prices for a model."""
        override = self.price_overrides.get(model)
        if override is not None:
            return override
        return (
            self.settings.input_price_per_1m,
            self.settings.output_price_per_1m,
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

        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.settings.timeout_s) as client:
                response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMError(
                f"Request timed out after {self.settings.timeout_s:g}s"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"HTTP error: {exc}") from exc

        latency_ms = (time.perf_counter() - started) * 1000

        if response.status_code != 200:
            body = response.text[:500]
            raise LLMError(
                f"API returned HTTP {response.status_code}: {body}",
                status_code=response.status_code,
            )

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
