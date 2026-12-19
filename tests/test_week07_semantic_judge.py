"""Offline tests for the blind semantic judge.

The judge is only an adjudication fallback; these tests pin its parsing and
the fact that it is blind to the experiment arm.  No network call is made.
"""

from shared.llm import LLMResult
from week07.diagnose import DiagnosisResult
from week07.semantic_judge import judge_root_cause


class FakeClient:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages, **kwargs):  # noqa: ANN001 - test double
        self.calls.append(messages)
        return LLMResult(
            content=self.content,
            prompt_tokens=1,
            completion_tokens=1,
            cost_usd=0.0,
            latency_ms=1.0,
        )


def make_case() -> dict:
    return {
        "id": "x",
        "symptom": "the board resets",
        "root_cause": "the HSE crystal never starts",
        "discriminator": "HSE ready stays 0 for 500 ms",
    }


def make_result() -> DiagnosisResult:
    return DiagnosisResult(
        root_cause="candidate one",
        confidence=0.8,
        evidence=[],
        next_steps=[],
        alternatives=["candidate two", "candidate three"],
        steps=1,
        observations=[],
        trace_path=None,
        error=None,
        writes_attempted=0,
        writes_confirmed=0,
    )


def test_judge_returns_candidate_index():
    client = FakeClient("2")
    index, raw = judge_root_cause(client, make_case(), make_result())
    assert index == 2
    assert raw == "2"


def test_judge_returns_none_for_none():
    client = FakeClient("NONE")
    index, raw = judge_root_cause(client, make_case(), make_result())
    assert index is None
    assert raw == "NONE"


def test_judge_does_not_guess_on_garbage():
    client = FakeClient("not sure")
    index, raw = judge_root_cause(client, make_case(), make_result())
    assert index is None
    assert raw.startswith("unparsed:")


def test_judge_prompt_has_gold_and_is_blind():
    client = FakeClient("1")
    judge_root_cause(client, make_case(), make_result())
    prompt = "\n".join(message["content"] for message in client.calls[0])
    assert "the HSE crystal never starts" in prompt
    assert "HSE ready stays 0 for 500 ms" in prompt
    assert "baseline" not in prompt.lower()
    assert "improved" not in prompt.lower()
