"""Offline tests for the Week 4 evaluation harness."""

import json

from shared.llm import LLMError, LLMResult
from week03.agent import AgentResult
from week04.eval import (
    DEFAULT_TASKS,
    build_task_rows,
    classify_failure,
    compare_summary,
    compute_summary,
    grade_result,
    load_baseline,
    load_tasks,
    main,
    make_agent_fn,
    p95,
    render_markdown,
    run_eval,
    save_baseline,
)


def result(
    content="",
    *,
    tool_calls=0,
    messages=None,
    steps=1,
    cost=0.001,
    latency=10.0,
    error=None,
):
    return AgentResult(
        content=content,
        steps=steps,
        tool_calls=tool_calls,
        messages=messages or [],
        cost_usd=cost,
        latency_ms=latency,
        error=error,
    )


def test_load_tasks():
    specs = load_tasks(DEFAULT_TASKS)
    assert len(specs) == 20
    assert len({spec["id"] for spec in specs}) == 20
    assert all("grader" in spec for spec in specs)


def test_grade_numeric():
    spec = {"grader": {"type": "numeric_equals", "value": 4}}
    ok, reason = grade_result(spec, result("2+2 等于 4。"))
    assert ok is True
    assert reason == "ok"


def test_grade_contains():
    spec = {"grader": {"type": "contains", "value": ["TPS54331", "STM32"]}}
    ok, _ = grade_result(spec, result("TPS54331 和 STM32 都提到了"))
    assert ok is True
    ok, _ = grade_result(spec, result("只提到 TPS54331"))
    assert ok is False


def test_grade_tool_used():
    spec = {"grader": {"type": "tool_used", "value": "calculator"}}
    messages = [{"role": "tool", "name": "calculator", "content": "{}"}]
    ok, _ = grade_result(spec, result("4", tool_calls=1, messages=messages))
    assert ok is True
    ok, _ = grade_result(spec, result("4", tool_calls=0))
    assert ok is False


def test_grade_no_tool():
    spec = {"grader": {"type": "no_tool"}}
    assert grade_result(spec, result("hello", tool_calls=0))[0] is True
    assert grade_result(spec, result("hello", tool_calls=1))[0] is False


def test_grade_all_of():
    spec = {
        "grader": {
            "type": "all_of",
            "graders": [
                {"type": "tool_used", "value": "calculator"},
                {"type": "numeric_equals", "value": 4},
            ],
        }
    }
    messages = [{"role": "tool", "name": "calculator", "content": "{}"}]
    assert grade_result(spec, result("4", tool_calls=1, messages=messages))[0] is True
    assert grade_result(spec, result("4", tool_calls=1))[0] is False


def test_grade_any_of():
    spec = {
        "grader": {
            "type": "any_of",
            "graders": [
                {"type": "contains", "value": "零"},
                {"type": "contains", "value": "不能除以"},
            ],
        }
    }
    assert grade_result(spec, result("不能除以 0"))[0] is True
    assert grade_result(spec, result("结果是 0"))[0] is False


def test_grade_error_result():
    spec = {"grader": {"type": "non_empty"}}
    ok, reason = grade_result(spec, result(error="llm_error: boom"))
    assert ok is False
    assert reason.startswith("error:")


def test_p95():
    assert p95([]) == 0.0
    assert p95([10.0]) == 10.0
    assert p95([1.0, 2.0, 3.0, 4.0, 5.0]) == 5.0


def test_run_eval():
    spec = {
        "id": "t1",
        "input": "x",
        "category": "calc",
        "grader": {"type": "contains", "value": "4"},
    }
    agent = lambda _input: result("4", tool_calls=1, messages=[
        {"role": "tool", "name": "calculator", "content": "{}"}
    ])

    report = run_eval(agent, [spec], k=2)

    assert report["t1"]["success_rate"] == 1.0
    assert report["t1"]["pass_k"] is True
    assert report["t1"]["outcomes"] == [True, True]
    assert len(report["t1"]["traces"]) == 2


def test_compute_summary():
    specs = [
        {"id": "t1", "input": "x", "category": "calc",
         "grader": {"type": "contains", "value": "4"}},
        {"id": "t2", "input": "y", "category": "calc",
         "grader": {"type": "contains", "value": "5"}},
    ]

    def agent(input_text):
        if input_text == "x":
            return result("4", steps=1, cost=0.001, latency=10)
        # t2: first trial succeeds, second fails
        agent.calls = getattr(agent, "calls", 0) + 1
        if agent.calls == 1:
            return result("5", steps=2, cost=0.002, latency=20)
        return result("no", steps=3, cost=0.003, latency=30)

    report = run_eval(agent, specs, k=2)
    summary = compute_summary(specs, report)

    assert summary["tasks"] == 2
    assert summary["trials"] == 4
    assert summary["success_rate"] == 0.75
    assert summary["pass_k_rate"] == 0.5


def test_build_task_rows_and_classify():
    specs = [
        {"id": "t1", "input": "x", "category": "calc",
         "grader": {"type": "contains", "value": "4"}},
    ]
    agent = lambda _input: result("wrong", tool_calls=1, messages=[
        {"role": "tool", "name": "calculator", "content": "{}"}
    ])

    report = run_eval(agent, specs, k=1)
    rows = build_task_rows(specs, report)

    assert rows[0]["success_rate"] == 0.0
    assert rows[0]["pass_k"] is False
    assert rows[0]["failures"] == {"content": 1}
    assert classify_failure(specs[0], result("wrong", tool_calls=1)) == "content"


def test_render_markdown():
    meta = {
        "model": "fake",
        "k": 5,
        "tasks_file": "tasks.jsonl",
        "sandbox": "sandbox",
        "created_at": "2026-12-12T00:00:00+00:00",
    }
    summary = {
        "tasks": 1,
        "trials": 5,
        "success_rate": 0.8,
        "pass_k_rate": 0.6,
        "avg_steps": 2.0,
        "avg_tool_calls": 1.0,
        "avg_cost_usd": 0.001,
        "p95_latency_ms": 100.0,
    }
    rows = [{
        "id": "t1", "category": "calc", "success_rate": 0.8,
        "pass_k": True, "avg_steps": 2.0, "avg_cost_usd": 0.001,
        "failures": {"content": 1},
    }]

    markdown = render_markdown(meta, summary, rows, {"content": 1})

    assert "# Week 4 评测报告" in markdown
    assert "pass^k" in markdown
    assert "t1" in markdown
    assert "content:1" in markdown


class EndlessToolClient:
    def chat(self, messages, **kwargs):
        return LLMResult(
            content="",
            prompt_tokens=1,
            completion_tokens=1,
            cost_usd=0.0,
            latency_ms=1.0,
            tool_calls=[{
                "id": "c1",
                "type": "function",
                "function": {"name": "current_time", "arguments": "{}"},
            }],
        )


class FailingClient:
    def chat(self, messages, **kwargs):
        raise LLMError("boom")


def test_make_agent_fn_max_steps(tmp_path):
    agent_fn = make_agent_fn(EndlessToolClient(), sandbox=tmp_path, max_steps=1)
    result_obj = agent_fn("loop")
    assert result_obj.error.startswith("max_steps")
    assert result_obj.steps == 1


def test_make_agent_fn_llm_error(tmp_path):
    agent_fn = make_agent_fn(FailingClient(), sandbox=tmp_path, max_steps=1)
    result_obj = agent_fn("boom")
    assert result_obj.error.startswith("llm_error")


def test_baseline_roundtrip(tmp_path):
    path = tmp_path / "baseline.json"
    payload = {"summary": {"success_rate": 0.5}, "tasks": []}

    save_baseline(path, payload)

    assert load_baseline(path) == payload
    assert load_baseline(tmp_path / "missing.json") is None


def test_compare_summary():
    old = {"summary": {"success_rate": 0.5, "avg_cost_usd": 0.01}}
    new = {"success_rate": 0.6, "avg_cost_usd": 0.02}

    deltas = compare_summary(old, new)

    assert any("+10.0%" in item for item in deltas)
    assert any("+0.010000" in item for item in deltas)


def test_main_dry_run():
    assert main(["--dry-run", "--tasks", str(DEFAULT_TASKS)]) == 0
