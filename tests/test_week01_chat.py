"""Offline tests for the Week 1 reference implementation.

No network calls: a FakeClient replaces LLMClient.
"""

from shared.llm import LLMError, LLMResult
from shared.trace import TraceWriter, read_trace
from week01.chat import (
    build_messages,
    friendly_error,
    run_single,
    trim_history,
)


class FakeClient:
    def __init__(self, content: str = "ok"):
        self.content = content
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages, temperature=0.2, max_tokens=1024):
        self.calls.append(messages)
        return LLMResult(
            content=self.content,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=0.001,
            latency_ms=12.0,
        )


def test_build_messages_with_system():
    messages = build_messages("be brief", [], "hello")
    assert messages == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "hello"},
    ]


def test_build_messages_without_system():
    messages = build_messages(None, [], "hello")
    assert messages == [{"role": "user", "content": "hello"}]


def test_trim_history_keeps_last_turns():
    history = []
    for index in range(6):
        history.append({"role": "user", "content": f"u{index}"})
        history.append({"role": "assistant", "content": f"a{index}"})

    trimmed = trim_history(history, max_turns=2)

    assert len(trimmed) == 4
    assert trimmed[0]["content"] == "u4"
    assert trimmed[-1]["content"] == "a5"


def test_trim_history_noop_when_short():
    history = [
        {"role": "user", "content": "u0"},
        {"role": "assistant", "content": "a0"},
    ]
    assert trim_history(history, max_turns=3) == history


def test_trim_history_zero_turns():
    history = [{"role": "user", "content": "u0"}]
    assert trim_history(history, max_turns=0) == []


def test_friendly_error_401():
    message = friendly_error(LLMError("unauthorized", status_code=401))
    assert "401" in message
    assert "LLM_API_KEY" in message


def test_friendly_error_429():
    message = friendly_error(LLMError("rate limited", status_code=429))
    assert "429" in message
    assert "限流" in message


def test_friendly_error_timeout():
    message = friendly_error(LLMError("Request timed out after 30s"))
    assert "超时" in message


def test_friendly_error_generic():
    message = friendly_error(LLMError("something else", status_code=400))
    assert "调用失败" in message


def test_run_single_calls_client_and_logs(tmp_path):
    client = FakeClient(content="answer")
    writer = TraceWriter(tmp_path / "calls.jsonl")

    result = run_single(
        client,
        "hello",
        system="be brief",
        history=[],
        writer=writer,
        model="fake-model",
    )

    assert result.content == "answer"
    assert client.calls == [[
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "hello"},
    ]]

    rows = read_trace(tmp_path / "calls.jsonl")
    assert len(rows) == 1
    assert rows[0]["step"] == "llm_call"
    assert rows[0]["model"] == "fake-model"
    assert rows[0]["prompt_tokens"] == 10
    assert rows[0]["completion_tokens"] == 5


def test_run_single_trims_history():
    history = []
    for index in range(6):
        history.append({"role": "user", "content": f"u{index}"})
        history.append({"role": "assistant", "content": f"a{index}"})

    client = FakeClient()
    run_single(client, "now", history=history, max_turns=2)

    sent = client.calls[0]
    assert len(sent) == 5  # 4 trimmed messages + current user message
    assert sent[0]["content"] == "u4"
    assert sent[-1] == {"role": "user", "content": "now"}
