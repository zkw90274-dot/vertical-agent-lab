"""Week 10 preflight: validate the ablation design WITHOUT an LLM.

Checks:
1. Each step changes only the documented dimensions.
2. The "full" config moves every optimization in the right direction.
3. Cache actually avoids a second tool call.
4. Budget cap stops spending.
5. Retry recovers from one transient tool failure.
6. Routing sends simple/complex questions to different models.
7. Metrics math (accuracy, p95, cache hit rate) is correct.
8. before/after rows compute signed deltas.

Run:
    python week10/preflight.py
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.llm import LLMResult  # noqa: E402
from week10.pipeline import (  # noqa: E402
    CONFIGS,
    DatasheetPipeline,
    PipelineConfig,
    TaskResult,
    before_after_rows,
    evaluate,
    is_simple_question,
)

DEFAULT_REPORT = ROOT / "week10" / "preflight.md"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


class FakeTool:
    def __init__(self, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.calls = 0

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        if self.calls <= self.fail_times:
            return {"ok": False, "error": {"code": "TRANSIENT"}}
        return {
            "ok": True,
            "count": 1,
            "hits": [
                {
                    "doc_id": "tps54331_datasheet",
                    "title": "TPS54331",
                    "page": 1,
                    "section": "Features",
                    "citation": "[TPS54331 p.1 §Features]",
                    "score": 0.9,
                    "text": "Input voltage 3.5-V to 28-V.",
                }
            ],
        }


class FakeLLM:
    def __init__(self, cost: float = 0.001) -> None:
        self.cost = cost
        self.models: list[str] = []

    def chat(self, messages, model=None, **kwargs) -> LLMResult:
        self.models.append(model or "")
        return LLMResult(
            content="3.5 V to 28 V",
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=self.cost,
            latency_ms=5.0,
        )


def _changed(a: PipelineConfig, b: PipelineConfig) -> set[str]:
    skipped = {"name"}
    return {
        field.name
        for field in dataclasses.fields(a)
        if field.name not in skipped
        and getattr(a, field.name) != getattr(b, field.name)
    }


def check_step_changes() -> list[Check]:
    baseline, cache, route, full = CONFIGS
    checks = []

    expected = [
        ("baseline->cache", baseline, cache, {"use_cache"}),
        (
            "cache->cache+route",
            cache,
            route,
            {"route_small_model"},
        ),
        (
            "cache+route->full",
            route,
            full,
            {
                "context_top_k",
                "context_char_limit",
                "max_budget_usd",
                "max_retries",
                "max_tool_calls",
            },
        ),
    ]
    for name, before, after, want in expected:
        got = _changed(before, after)
        checks.append(
            Check(
                f"ablation:{name}",
                got == want,
                f"expected {sorted(want)}, got {sorted(got)}",
            )
        )
    return checks


def check_optimization_direction() -> Check:
    baseline, _, _, full = CONFIGS
    problems = []
    if full.context_top_k > baseline.context_top_k:
        problems.append("context_top_k increased")
    if full.context_char_limit > baseline.context_char_limit:
        problems.append("context_char_limit increased")
    if full.max_retries > baseline.max_retries:
        problems.append("max_retries increased")
    if full.max_tool_calls > baseline.max_tool_calls:
        problems.append("max_tool_calls increased")
    if full.max_budget_usd is None:
        problems.append("max_budget_usd not set")
    if problems:
        return Check("optimization-direction", False, "; ".join(problems))
    return Check(
        "optimization-direction",
        True,
        "context/retries/steps shrink; budget set",
    )


def check_cache() -> Check:
    tool = FakeTool()
    pipeline = DatasheetPipeline(
        tool,
        FakeLLM(),
        PipelineConfig(name="cache", use_cache=True),
    )
    first = pipeline.run("q1", "What is the input voltage?", ["3.5"])
    second = pipeline.run("q2", "What is the input voltage?", ["3.5"])

    if first.error or second.error:
        return Check("cache", False, f"errors: {first.error}, {second.error}")
    if tool.calls != 1:
        return Check("cache", False, f"tool calls={tool.calls}, expected 1")
    if not second.cache_hit:
        return Check("cache", False, "second run not marked cache_hit")
    return Check("cache", True, "1 tool call, second hit cache")


def check_budget() -> Check:
    pipeline = DatasheetPipeline(
        FakeTool(),
        FakeLLM(cost=0.002),
        PipelineConfig(name="budget", max_budget_usd=0.001),
    )
    first = pipeline.run("q1", "input voltage?", ["3.5"])
    second = pipeline.run("q2", "input voltage?", ["3.5"])

    if first.error:
        return Check("budget", False, f"first run errored: {first.error}")
    if second.error != "BUDGET_EXCEEDED":
        return Check(
            "budget",
            False,
            f"second error={second.error!r}, expected BUDGET_EXCEEDED",
        )
    return Check("budget", True, "spend stops at cap")


def check_retry() -> Check:
    tool = FakeTool(fail_times=1)
    pipeline = DatasheetPipeline(
        tool,
        FakeLLM(),
        PipelineConfig(name="retry", max_retries=1, max_tool_calls=2),
    )
    result = pipeline.run("q1", "input voltage?", ["3.5"])

    if result.error:
        return Check("retry", False, f"still errored: {result.error}")
    if tool.calls != 2:
        return Check("retry", False, f"tool calls={tool.calls}, expected 2")
    return Check("retry", True, "recovered on second attempt")


def check_routing() -> Check:
    llm = FakeLLM()
    pipeline = DatasheetPipeline(
        FakeTool(),
        llm,
        PipelineConfig(
            name="route",
            route_small_model=True,
            router_model="SMALL",
            answer_model="LARGE",
        ),
    )
    simple = pipeline.run("s1", "What is the input voltage?", ["3.5"])
    complex_q = pipeline.run(
        "s2",
        "Compare the TPS54331 input voltage with the STM32F103 "
        "operating temperature.",
        ["3.5"],
    )

    if simple.error or complex_q.error:
        return Check("routing", False, "pipeline errored")
    if llm.models != ["SMALL", "LARGE"]:
        return Check(
            "routing",
            False,
            f"models used={llm.models}, expected ['SMALL', 'LARGE']",
        )
    if is_simple_question(
        "Compare the TPS54331 input voltage with the STM32F103 "
        "operating temperature."
    ):
        return Check("routing", False, "complex question classified as simple")
    return Check("routing", True, "simple->SMALL, complex->LARGE")


def check_metrics_math() -> Check:
    results = [
        TaskResult("q1", "q1", "ok", True, 0.001, 10.0, 1.0, False, "m"),
        TaskResult("q2", "q2", "ok", True, 0.003, 20.0, 2.0, True, "m"),
    ]
    metrics = evaluate(results)

    problems = []
    if metrics["accuracy"] != 1.0:
        problems.append(f"accuracy={metrics['accuracy']}")
    if metrics["avg_cost_usd"] != 0.002:
        problems.append(f"avg_cost={metrics['avg_cost_usd']}")
    if metrics["p95_latency_ms"] != 20.0:
        problems.append(f"p95={metrics['p95_latency_ms']}")
    if metrics["cache_hit_rate"] != 0.5:
        problems.append(f"cache_hit_rate={metrics['cache_hit_rate']}")
    if problems:
        return Check("metrics-math", False, "; ".join(problems))
    return Check("metrics-math", True, "accuracy/cost/p95/cache correct")


def check_before_after() -> Check:
    baseline = [
        TaskResult("q1", "q1", "ok", True, 0.002, 20.0, 2.0, False, "m")
    ]
    optimized = [
        TaskResult("q1", "q1", "ok", True, 0.001, 10.0, 1.0, True, "m")
    ]
    row = before_after_rows(baseline, optimized)[0]

    problems = []
    if row["delta_cost_usd"] != -0.001:
        problems.append(f"delta_cost={row['delta_cost_usd']}")
    if row["delta_latency_ms"] != -10.0:
        problems.append(f"delta_latency={row['delta_latency_ms']}")
    if problems:
        return Check("before-after", False, "; ".join(problems))
    return Check("before-after", True, "signed deltas correct")


def run_preflight() -> tuple[list[Check], dict[str, Any]]:
    checks = check_step_changes()
    checks += [
        check_optimization_direction(),
        check_cache(),
        check_budget(),
        check_retry(),
        check_routing(),
        check_metrics_math(),
        check_before_after(),
    ]
    metrics = {
        "checks": len(checks),
        "passed": sum(1 for check in checks if check.passed),
        "failed": sum(1 for check in checks if not check.passed),
        "configs": [config.name for config in CONFIGS],
    }
    return checks, metrics


def render(checks: list[Check], metrics: dict[str, Any]) -> str:
    lines = [
        "# Week 10 预检报告（无 LLM）",
        "",
        "> 本报告只验证消融设计与管线逻辑，**不是** 40 次真实运行的成本/延迟结果。",
        "",
        f"- 配置：{', '.join(metrics['configs'])}",
        f"- 检查项：{metrics['checks']}",
        f"- 通过：{metrics['passed']}",
        f"- 失败：{metrics['failed']}",
        "",
        "## 逐项结果",
        "",
        "| 检查 | 结果 | 说明 |",
        "|---|---|---|",
    ]
    for check in checks:
        lines.append(
            f"| {check.name} | {'PASS' if check.passed else 'FAIL'} | "
            f"{check.detail} |"
        )

    lines += [
        "",
        "## 这能证明什么、不能证明什么",
        "",
        "**能证明**：",
        "",
        "- 每一步消融只改了声明的维度，结果可归因。",
        "- 缓存、预算、重试、路由、指标、before/after 的计算逻辑正确。",
        "",
        "**不能证明**：",
        "",
        "- 成本或延迟真的下降 20%（需要真实 API 与真实模型单价）。",
        "- 路由启发式在真实问题上足够准（需要真实问题集）。",
        "- 缩短上下文不会损失准确率（需要真实评测）。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 10 preflight (no LLM calls)."
    )
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    checks, metrics = run_preflight()

    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render(checks, metrics), encoding="utf-8")

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report}")
    return 0 if metrics["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
