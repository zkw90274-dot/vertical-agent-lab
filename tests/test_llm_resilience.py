"""Offline tests for shared.llm retries/backoff/jitter and retry settings."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.config import Settings, load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402


def make_settings(**overrides) -> Settings:
    values = {
        "base_url": "http://llm.test/v1",
        "api_key": "test-key",
        "model": "test-model",
        "timeout_s": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


class FixedRng:
    """Return the upper bound of each jitter interval (deterministic)."""

    def uniform(self, low: float, high: float) -> float:
        return high


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def ok_response(content: str = "ok") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        },
    )


def make_client(settings: Settings, items: list, clock: FakeClock):
    """Build an LLMClient whose transport plays back `items` (responses or exceptions)."""
    calls: list[httpx.Request] = []
    queue = list(items)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    transport = httpx.MockTransport(handler)
    client = LLMClient(
        settings,
        transport=transport,
        rng=FixedRng(),
        clock_fn=clock.clock,
        sleep_fn=clock.sleep,
    )
    return client, calls


def test_no_retry_by_default(clock):
    client, calls = make_client(make_settings(), [httpx.Response(500, text="boom")], clock)
    with pytest.raises(LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert "API returned HTTP 500" in str(excinfo.value)
    assert excinfo.value.status_code == 500
    assert len(calls) == 1
    assert clock.sleeps == []


def test_retries_429_and_honours_retry_after(clock):
    settings = make_settings(max_retries=2)
    client, calls = make_client(
        settings,
        [
            httpx.Response(429, headers={"Retry-After": "0.75"}, text="slow down"),
            ok_response("recovered"),
        ],
        clock,
    )
    result = client.chat([{"role": "user", "content": "hi"}])
    assert result.content == "recovered"
    assert len(calls) == 2
    assert clock.sleeps == [pytest.approx(0.75)]


def test_5xx_uses_exponential_backoff_with_full_jitter(clock):
    settings = make_settings(
        max_retries=2, retry_base_delay_s=0.5, retry_max_delay_s=8.0
    )
    client, calls = make_client(
        settings,
        [
            httpx.Response(500, text="e1"),
            httpx.Response(503, text="e2"),
            ok_response("done"),
        ],
        clock,
    )
    result = client.chat([{"role": "user", "content": "hi"}])
    assert result.content == "done"
    assert len(calls) == 3
    assert clock.sleeps == [pytest.approx(0.5), pytest.approx(1.0)]


def test_retry_after_is_capped_by_max_delay(clock):
    settings = make_settings(max_retries=1, retry_max_delay_s=2.0)
    client, calls = make_client(
        settings,
        [
            httpx.Response(429, headers={"Retry-After": "60"}, text="slow"),
            ok_response("done"),
        ],
        clock,
    )
    assert client.chat([{"role": "user", "content": "hi"}]).content == "done"
    assert len(calls) == 2
    assert clock.sleeps == [pytest.approx(2.0)]


def test_non_retryable_4xx_is_not_retried(clock):
    settings = make_settings(max_retries=2)
    client, calls = make_client(
        settings, [httpx.Response(400, text="bad request"), ok_response()], clock
    )
    with pytest.raises(LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert excinfo.value.status_code == 400
    assert len(calls) == 1
    assert clock.sleeps == []


def test_timeout_and_connection_errors_are_retried_until_exhausted(clock):
    settings = make_settings(
        max_retries=2, retry_base_delay_s=0.25, retry_max_delay_s=8.0
    )
    raised: list[httpx.Request] = []

    def raising_handler(request: httpx.Request) -> httpx.Response:
        raised.append(request)
        if len(raised) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        if len(raised) == 2:
            raise httpx.ConnectError("refused", request=request)
        raise httpx.ConnectError("still down", request=request)

    client = LLMClient(
        settings,
        transport=httpx.MockTransport(raising_handler),
        rng=FixedRng(),
        clock_fn=clock.clock,
        sleep_fn=clock.sleep,
    )
    with pytest.raises(LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert len(raised) == 3
    assert clock.sleeps == [pytest.approx(0.25), pytest.approx(0.5)]
    assert "(after 3 attempts)" in str(excinfo.value)


def test_empty_content_and_parse_errors_are_not_retried(clock):
    settings = make_settings(max_retries=2)
    client, calls = make_client(
        settings, [ok_response(""), ok_response("never")], clock
    )
    with pytest.raises(LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert "empty content" in str(excinfo.value)
    assert len(calls) == 1
    assert clock.sleeps == []

    client2, calls2 = make_client(
        settings, [httpx.Response(200, text="not json"), ok_response()], clock
    )
    with pytest.raises(LLMError) as excinfo2:
        client2.chat([{"role": "user", "content": "hi"}])
    assert "non-JSON" in str(excinfo2.value)
    assert len(calls2) == 1


def test_deadline_stops_before_exceeding_budget(clock):
    settings = make_settings(
        max_retries=3,
        retry_base_delay_s=0.5,
        retry_max_delay_s=8.0,
        retry_deadline_s=0.2,
    )
    client, calls = make_client(settings, [httpx.Response(500, text="x")], clock)
    with pytest.raises(LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert len(calls) == 1
    assert clock.sleeps == []
    assert "(after" not in str(excinfo.value)


def test_deadline_allows_retries_within_budget_then_stops(clock):
    settings = make_settings(
        max_retries=3,
        retry_base_delay_s=0.5,
        retry_max_delay_s=8.0,
        retry_deadline_s=0.8,
    )
    client, calls = make_client(
        settings,
        [
            httpx.Response(500, text="e1"),
            httpx.Response(500, text="e2"),
            ok_response("never"),
        ],
        clock,
    )
    with pytest.raises(LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert len(calls) == 2
    assert clock.sleeps == [pytest.approx(0.5)]
    assert "(after 2 attempts)" in str(excinfo.value)


def test_settings_reads_retry_env(tmp_path, monkeypatch):
    names = [
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_TIMEOUT_SECONDS",
        "LLM_MAX_RETRIES",
        "LLM_RETRY_BASE_DELAY_SECONDS",
        "LLM_RETRY_MAX_DELAY_SECONDS",
        "LLM_RETRY_DEADLINE_SECONDS",
    ]
    for name in names:
        monkeypatch.delenv(name, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_BASE_URL=http://gateway.test/v1\n"
        "LLM_API_KEY=k\n"
        "LLM_MODEL=m\n",
        encoding="utf-8",
    )
    defaults = load_settings(env_file)
    assert defaults.max_retries == 0
    assert defaults.retry_base_delay_s == 0.5
    assert defaults.retry_max_delay_s == 8.0
    assert defaults.retry_deadline_s == 20.0

    for name in names:
        monkeypatch.delenv(name, raising=False)
    env_file.write_text(
        "LLM_BASE_URL=http://gateway.test/v1\n"
        "LLM_API_KEY=k\n"
        "LLM_MODEL=m\n"
        "LLM_MAX_RETRIES=2\n"
        "LLM_RETRY_BASE_DELAY_SECONDS=0.25\n"
        "LLM_RETRY_MAX_DELAY_SECONDS=2\n"
        "LLM_RETRY_DEADLINE_SECONDS=7.5\n",
        encoding="utf-8",
    )
    loaded = load_settings(env_file)
    assert loaded.max_retries == 2
    assert loaded.retry_base_delay_s == 0.25
    assert loaded.retry_max_delay_s == 2.0
    assert loaded.retry_deadline_s == 7.5

    for name in names:
        monkeypatch.delenv(name, raising=False)
    env_file.write_text(
        "LLM_BASE_URL=http://gateway.test/v1\n"
        "LLM_API_KEY=k\n"
        "LLM_MODEL=m\n"
        "LLM_MAX_RETRIES=x\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="LLM_MAX_RETRIES must be an integer"):
        load_settings(env_file)
