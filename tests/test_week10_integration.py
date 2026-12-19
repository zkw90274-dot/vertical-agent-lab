"""Offline tests for Week 10 MCP integration and cost/latency ablation."""

import importlib.util
import json
from pathlib import Path

import pytest

from shared.llm import LLMResult
from week10.experiment import main as experiment_main
from week10.mcp_client import (
    MCPError,
    MCPStdioClient,
    default_server_command,
    extract_tool_payload,
)
from week10.pipeline import (
    PipelineConfig,
    TaskResult,
    DatasheetPipeline,
    before_after_rows,
    evaluate,
    is_simple_question,
    load_questions,
    render_integration_md,
)

ROOT = Path(__file__).resolve().parents[1]


def make_hit():
    return {
        "doc_id": "tps54331_datasheet",
        "title": "TPS54331",
        "page": 1,
        "section": "Features",
        "citation": "[TPS54331 p.1 §Features]",
        "score": 0.9,
        "text": "Input voltage range 3.5-V to 28-V.",
    }


class FakeToolClient:
    def __init__(self, fail_times=0):
        self.fail_times = fail_times
        self.calls = 0

    def call_tool(self, name, arguments):
        self.calls += 1
        if self.calls <= self.fail_times:
            return {
                "ok": False,
                "error": {"code": "TEMPORARY", "message": "try again"},
            }
        return {"ok": True, "count": 1, "hits": [make_hit()]}


class FakeLLM:
    def __init__(self, content="3.5 V to 28 V", cost=0.001):
        self.content = content
        self.cost = cost
        self.models = []

    def chat(self, messages, model=None, temperature=0.2, **kwargs):
        self.models.append(model)
        return LLMResult(
            content=self.content,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=self.cost,
            latency_ms=5.0,
        )


def test_is_simple_question():
    assert is_simple_question("What is the input voltage?") is True
    assert (
        is_simple_question(
            "Compare the TPS54331 input voltage with the STM32F103 "
            "operating temperature."
        )
        is False
    )


def test_cache_hit():
    config = PipelineConfig(name="cache", use_cache=True)
    tool = FakeToolClient()
    pipeline = DatasheetPipeline(tool, FakeLLM(), config)

    first = pipeline.run("q1", "What is the input voltage?", ["3.5"])
    second = pipeline.run("q2", "What is the input voltage?", ["3.5"])

    assert first.error is None
    assert second.cache_hit is True
    assert tool.calls == 1


def test_routing():
    config = PipelineConfig(
        name="route",
        route_small_model=True,
        router_model="small",
        answer_model="large",
    )
    llm = FakeLLM()
    pipeline = DatasheetPipeline(FakeToolClient(), llm, config)

    pipeline.run("s1", "What is the input voltage?", ["3.5"])
    pipeline.run(
        "s2",
        "Compare the TPS54331 input voltage with the STM32F103 "
        "operating temperature.",
        ["3.5"],
    )

    assert llm.models == ["small", "large"]


def test_budget_cap():
    config = PipelineConfig(name="budget", max_budget_usd=0.001)
    pipeline = DatasheetPipeline(
        FakeToolClient(),
        FakeLLM(cost=0.002),
        config,
    )

    first = pipeline.run("q1", "What is the input voltage?", ["3.5"])
    second = pipeline.run("q2", "What is the input voltage?", ["3.5"])

    assert first.error is None
    assert second.error == "BUDGET_EXCEEDED"


def test_retry():
    config = PipelineConfig(
        name="retry",
        max_retries=2,
        max_tool_calls=2,
    )
    tool = FakeToolClient(fail_times=1)
    pipeline = DatasheetPipeline(tool, FakeLLM(), config)

    result = pipeline.run("q1", "What is the input voltage?", ["3.5"])

    assert result.error is None
    assert tool.calls == 2


def test_metrics():
    results = [
        TaskResult("q1", "q1", "3.5", True, 0.001, 10.0, 1.0, False, "m"),
        TaskResult("q2", "q2", "no", False, 0.003, 20.0, 2.0, True, "m"),
    ]

    metrics = evaluate(results)

    assert metrics["tasks"] == 2
    assert metrics["accuracy"] == 0.5
    assert metrics["avg_cost_usd"] == 0.002
    assert metrics["p95_latency_ms"] == 20.0
    assert metrics["cache_hit_rate"] == 0.5


def test_before_after_rows():
    baseline = [
        TaskResult("q1", "q1", "3.5", True, 0.002, 20.0, 2.0, False, "m")
    ]
    optimized = [
        TaskResult("q1", "q1", "3.5", True, 0.001, 10.0, 1.0, True, "m")
    ]

    rows = before_after_rows(baseline, optimized)

    assert rows[0]["question_id"] == "q1"
    assert rows[0]["delta_cost_usd"] == -0.001
    assert rows[0]["delta_latency_ms"] == -10.0


def test_render_integration():
    baseline_config = PipelineConfig(name="baseline")
    full_config = PipelineConfig(
        name="full",
        use_cache=True,
        route_small_model=True,
        context_top_k=3,
        context_char_limit=500,
    )
    baseline_metrics = {
        "tasks": 1,
        "accuracy": 1.0,
        "avg_cost_usd": 0.002,
        "p95_latency_ms": 20.0,
        "avg_tool_latency_ms": 2.0,
        "cache_hit_rate": 0.0,
        "budget_errors": 0,
        "errors": 0,
    }
    full_metrics = {
        "tasks": 1,
        "accuracy": 1.0,
        "avg_cost_usd": 0.001,
        "p95_latency_ms": 10.0,
        "avg_tool_latency_ms": 1.0,
        "cache_hit_rate": 1.0,
        "budget_errors": 0,
        "errors": 0,
    }
    results = [
        TaskResult("q1", "q1", "3.5", True, 0.002, 20.0, 2.0, False, "m")
    ]
    rows = [{
        "question_id": "q1",
        "baseline_cost_usd": 0.002,
        "optimized_cost_usd": 0.001,
        "baseline_latency_ms": 20.0,
        "optimized_latency_ms": 10.0,
        "baseline_correct": True,
        "optimized_correct": True,
    }]

    report = render_integration_md(
        [
            (baseline_config, baseline_metrics, results),
            (full_config, full_metrics, results),
        ],
        rows,
        "small",
        "large",
    )

    assert "# Week 10" in report
    assert "哪个优化贡献最大" in report
    assert "q1" in report


def test_extract_tool_payload():
    payload = {
        "isError": False,
        "content": [
            {"type": "text", "text": json.dumps({"ok": True, "count": 1})}
        ],
    }
    assert extract_tool_payload(payload)["count"] == 1


def test_extract_tool_payload_error():
    with pytest.raises(MCPError):
        extract_tool_payload({"isError": True, "content": []})


@pytest.mark.skipif(
    importlib.util.find_spec("mcp") is None
    or not (ROOT / "week05" / "index" / "chunks.jsonl").exists(),
    reason="MCP SDK or Week 5 index not available",
)
def test_mcp_client_integration():
    with MCPStdioClient(
        default_server_command(),
        cwd=ROOT,
        timeout=20.0,
    ) as client:
        tools = client.list_tools()
        assert "search_datasheet" in tools

        payload = client.call_tool(
            "search_datasheet",
            {"query": "TPS54331 input voltage", "top_k": 1},
        )
        assert payload["ok"] is True
        assert payload["count"] >= 1


def test_load_questions():
    questions = load_questions(ROOT / "week10" / "questions.jsonl")
    assert len(questions) == 10
    assert len({question["id"] for question in questions}) == 10


def test_experiment_dry_run():
    assert experiment_main(["--dry-run"]) == 0
