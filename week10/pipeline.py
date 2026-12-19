"""Week 10: MCP-integrated datasheet QA with cost/latency optimizations.

Configurations:
- baseline: no cache, no routing, top-5 context, retries allowed
- cache: add retrieval cache
- cache+route: add heuristic model routing (small model for simple questions)
- full: add shorter context + budget cap + tighter retry/step caps

The MCP tool is Week 9's `search_datasheet`; the LLM is any
OpenAI-compatible endpoint from `shared.llm`.
"""

from __future__ import annotations

import csv
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS = ROOT / "week10" / "questions.jsonl"

COMPLEX_MARKERS = (
    "compare",
    "difference",
    "why",
    "troubleshoot",
    "both",
    " vs ",
    "versus",
    " and the ",
    "以及",
    "对比",
    "为什么",
    "排查",
)


@dataclass(frozen=True)
class PipelineConfig:
    name: str
    use_cache: bool = False
    route_small_model: bool = False
    context_top_k: int = 5
    context_char_limit: int = 900
    max_budget_usd: float | None = None
    max_retries: int = 2
    max_tool_calls: int = 2
    router_model: str = "small-model"
    answer_model: str = "large-model"


CONFIGS = [
    PipelineConfig(name="baseline"),
    PipelineConfig(name="cache", use_cache=True),
    PipelineConfig(
        name="cache+route",
        use_cache=True,
        route_small_model=True,
    ),
    PipelineConfig(
        name="full",
        use_cache=True,
        route_small_model=True,
        context_top_k=3,
        context_char_limit=500,
        max_budget_usd=0.05,
        max_retries=1,
        max_tool_calls=1,
    ),
]


@dataclass
class TaskResult:
    question_id: str
    question: str
    answer: str
    correct: bool
    cost_usd: float
    latency_ms: float
    tool_latency_ms: float
    cache_hit: bool
    model_used: str
    error: str | None = None


def is_simple_question(question: str) -> bool:
    """Heuristic router. Replace with a small-model classifier in production."""
    text = question.lower()
    if len(text) > 90:
        return False
    return not any(marker in text for marker in COMPLEX_MARKERS)


class DatasheetPipeline:
    def __init__(self, tool_client: Any, llm_client: Any, config: PipelineConfig):
        self.tool_client = tool_client
        self.llm_client = llm_client
        self.config = config
        self.cache: dict[str, list[dict[str, Any]]] = {}
        self.total_cost = 0.0

    def _search(
        self,
        question: str,
    ) -> tuple[list[dict[str, Any]], float, str | None]:
        attempts_limit = min(
            self.config.max_tool_calls,
            self.config.max_retries + 1,
        )
        tool_latency = 0.0
        last_error: str | None = None

        for _ in range(max(1, attempts_limit)):
            started = time.perf_counter()
            try:
                payload = self.tool_client.call_tool(
                    "search_datasheet",
                    {
                        "query": question,
                        "top_k": self.config.context_top_k,
                    },
                )
                tool_latency += (time.perf_counter() - started) * 1000
                if payload.get("ok"):
                    return payload.get("hits", []), tool_latency, None
                last_error = payload.get("error", {}).get(
                    "code", "TOOL_ERROR"
                )
            except Exception as exc:  # noqa: BLE001 - tool boundary
                tool_latency += (time.perf_counter() - started) * 1000
                last_error = f"{type(exc).__name__}: {exc}"
        return [], tool_latency, last_error or "TOOL_ERROR"

    def run(
        self,
        question_id: str,
        question: str,
        expected_keywords: list[str] | None = None,
    ) -> TaskResult:
        started = time.perf_counter()

        if (
            self.config.max_budget_usd is not None
            and self.total_cost >= self.config.max_budget_usd
        ):
            return TaskResult(
                question_id=question_id,
                question=question,
                answer="",
                correct=False,
                cost_usd=0.0,
                latency_ms=(time.perf_counter() - started) * 1000,
                tool_latency_ms=0.0,
                cache_hit=False,
                model_used="",
                error="BUDGET_EXCEEDED",
            )

        cache_hit = False
        tool_latency = 0.0

        if self.config.use_cache and question in self.cache:
            hits = self.cache[question]
            cache_hit = True
        else:
            hits, tool_latency, tool_error = self._search(question)
            if tool_error:
                return TaskResult(
                    question_id=question_id,
                    question=question,
                    answer="",
                    correct=False,
                    cost_usd=0.0,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    tool_latency_ms=tool_latency,
                    cache_hit=False,
                    model_used="",
                    error=f"tool_error: {tool_error}",
                )
            if self.config.use_cache:
                self.cache[question] = hits

        if not hits:
            return TaskResult(
                question_id=question_id,
                question=question,
                answer="",
                correct=False,
                cost_usd=0.0,
                latency_ms=(time.perf_counter() - started) * 1000,
                tool_latency_ms=tool_latency,
                cache_hit=cache_hit,
                model_used="",
                error="NO_HITS",
            )

        context = "\n\n".join(
            f"[{index}] {hit['citation']}\n{hit['text'][: self.config.context_char_limit]}"
            for index, hit in enumerate(hits, start=1)
        )
        model = (
            self.config.router_model
            if (
                self.config.route_small_model
                and is_simple_question(question)
            )
            else self.config.answer_model
        )

        messages = [
            {
                "role": "system",
                "content": (
                    "Answer using ONLY the provided sources. Cite the source "
                    "number. If the sources are insufficient, say so."
                ),
            },
            {
                "role": "user",
                "content": f"Question:\n{question}\n\nSources:\n{context}",
            },
        ]

        try:
            llm_result = self.llm_client.chat(
                messages,
                model=model,
                temperature=0.0,
            )
        except Exception as exc:  # noqa: BLE001 - LLM boundary
            return TaskResult(
                question_id=question_id,
                question=question,
                answer="",
                correct=False,
                cost_usd=0.0,
                latency_ms=(time.perf_counter() - started) * 1000,
                tool_latency_ms=tool_latency,
                cache_hit=cache_hit,
                model_used=model,
                error=f"llm_error: {type(exc).__name__}: {exc}",
            )

        self.total_cost += llm_result.cost_usd
        content = llm_result.content
        keywords = expected_keywords or []
        correct = all(
            keyword.lower() in content.lower() for keyword in keywords
        )

        return TaskResult(
            question_id=question_id,
            question=question,
            answer=content,
            correct=correct,
            cost_usd=llm_result.cost_usd,
            latency_ms=(time.perf_counter() - started) * 1000,
            tool_latency_ms=tool_latency,
            cache_hit=cache_hit,
            model_used=model,
        )

    def run_batch(
        self,
        questions: list[dict[str, Any]],
    ) -> list[TaskResult]:
        return [
            self.run(
                question["id"],
                question["question"],
                question.get("expected_keywords", []),
            )
            for question in questions
        ]


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def evaluate(results: list[TaskResult]) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {
            "tasks": 0,
            "accuracy": 0.0,
            "avg_cost_usd": 0.0,
            "p95_latency_ms": 0.0,
            "avg_tool_latency_ms": 0.0,
            "cache_hit_rate": 0.0,
            "budget_errors": 0,
            "errors": 0,
        }
    return {
        "tasks": total,
        "accuracy": round(
            sum(1 for result in results if result.correct) / total, 4
        ),
        "avg_cost_usd": round(
            sum(result.cost_usd for result in results) / total, 8
        ),
        "p95_latency_ms": round(
            _p95([result.latency_ms for result in results]), 1
        ),
        "avg_tool_latency_ms": round(
            sum(result.tool_latency_ms for result in results) / total, 1
        ),
        "cache_hit_rate": round(
            sum(1 for result in results if result.cache_hit) / total, 4
        ),
        "budget_errors": sum(
            1 for result in results if result.error == "BUDGET_EXCEEDED"
        ),
        "errors": sum(1 for result in results if result.error),
    }


def run_ablation(
    tool_client: Any,
    llm_client: Any,
    questions: list[dict[str, Any]],
    configs: list[PipelineConfig] | None = None,
) -> list[tuple[PipelineConfig, dict[str, Any], list[TaskResult]]]:
    outputs = []
    for config in configs or CONFIGS:
        pipeline = DatasheetPipeline(tool_client, llm_client, config)
        results = pipeline.run_batch(questions)
        outputs.append((config, evaluate(results), results))
    return outputs


def before_after_rows(
    baseline: list[TaskResult],
    optimized: list[TaskResult],
) -> list[dict[str, Any]]:
    optimized_by_id = {
        result.question_id: result for result in optimized
    }
    rows: list[dict[str, Any]] = []
    for base in baseline:
        opt = optimized_by_id[base.question_id]
        rows.append(
            {
                "question_id": base.question_id,
                "question": base.question,
                "baseline_cost_usd": round(base.cost_usd, 8),
                "baseline_latency_ms": round(base.latency_ms, 1),
                "baseline_correct": base.correct,
                "optimized_cost_usd": round(opt.cost_usd, 8),
                "optimized_latency_ms": round(opt.latency_ms, 1),
                "optimized_correct": opt.correct,
                "delta_cost_usd": round(
                    opt.cost_usd - base.cost_usd, 8
                ),
                "delta_latency_ms": round(
                    opt.latency_ms - base.latency_ms, 1
                ),
            }
        )
    return rows


def write_csv(path: str | Path, rows: list[dict[str, Any]]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        output.write_text("", encoding="utf-8")
        return
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _pct_delta(before: float, after: float) -> str:
    if before == 0:
        return "n/a"
    return f"{(after - before) / before:+.1%}"


def render_integration_md(
    outputs: list[tuple[PipelineConfig, dict[str, Any], list[TaskResult]]],
    rows: list[dict[str, Any]],
    small_model: str,
    large_model: str,
) -> str:
    baseline_metrics = outputs[0][1]
    full_metrics = outputs[-1][1]

    lines = [
        "# Week 10 集成与成本/延迟优化",
        "",
        "## 1. 架构",
        "",
        "```text\n"
        "Question\n"
        "   │\n"
        "   ▼\n"
        "DatasheetPipeline ──► MCPStdioClient ──► Week 9 MCP server\n"
        "   │                                      └─ search_datasheet\n"
        "   ├─ retrieval cache (optional)\n"
        "   ├─ heuristic model routing (optional)\n"
        "   ├─ context top-k / char limit\n"
        "   └─ LLM answer ──► shared.llm.LLMClient\n"
        "```",
        "",
        "## 2. 配置",
        "",
        f"- small / router model：`{small_model}`",
        f"- large / answer model：`{large_model}`",
        "",
        "| 配置 | cache | 路由 | top-k | 上下文字符 | 预算 | 重试/步数上限 |",
        "|---|---|---|---|---|---|---|",
    ]
    for config, _, _ in outputs:
        lines.append(
            f"| {config.name} | {config.use_cache} | "
            f"{config.route_small_model} | {config.context_top_k} | "
            f"{config.context_char_limit} | {config.max_budget_usd} | "
            f"{config.max_retries}/{config.max_tool_calls} |"
        )

    lines += [
        "",
        "## 3. 结果",
        "",
        "| 配置 | 准确率 | 平均成本 | P95 延迟 | 平均工具延迟 | 缓存命中 | 预算错误 |",
        "|---|---|---|---|---|---|---|",
    ]
    for config, metrics, _ in outputs:
        lines.append(
            f"| {config.name} | {metrics['accuracy']:.1%} | "
            f"${metrics['avg_cost_usd']:.6f} | "
            f"{metrics['p95_latency_ms']} ms | "
            f"{metrics['avg_tool_latency_ms']} ms | "
            f"{metrics['cache_hit_rate']:.1%} | "
            f"{metrics['budget_errors']} |"
        )

    lines += [
        "",
        "## 4. 哪个优化贡献最大",
        "",
    ]
    for index in range(1, len(outputs)):
        previous_config, previous_metrics, _ = outputs[index - 1]
        current_config, current_metrics, _ = outputs[index]
        lines.append(
            f"- {previous_config.name} → {current_config.name}："
            f"成本 {_pct_delta(previous_metrics['avg_cost_usd'], current_metrics['avg_cost_usd'])}，"
            f"P95 延迟 {_pct_delta(previous_metrics['p95_latency_ms'], current_metrics['p95_latency_ms'])}，"
            f"准确率 {previous_metrics['accuracy']:.1%} → {current_metrics['accuracy']:.1%}"
        )

    lines += [
        "",
        "## 5. 结论与限制",
        "",
        f"- baseline → full：成本 {_pct_delta(baseline_metrics['avg_cost_usd'], full_metrics['avg_cost_usd'])}，"
        f"P95 延迟 {_pct_delta(baseline_metrics['p95_latency_ms'], full_metrics['p95_latency_ms'])}，"
        f"准确率 {baseline_metrics['accuracy']:.1%} → {full_metrics['accuracy']:.1%}。",
        "- 如果准确率下降超过 2 个百分点，先回退上下文压缩，再检查路由。",
        "- 预算上限按累计成本执行；命中后后续问题直接返回 BUDGET_EXCEEDED。",
        "- 路由是启发式的，生产环境可换小模型分类器；模型名必须由环境变量/参数配置，不能写死。",
        "",
        "## 6. 逐题 before/after",
        "",
        "| 问题 | baseline 成本 | full 成本 | baseline 延迟 | full 延迟 | 正确性变化 |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        correctness = (
            f"{row['baseline_correct']} → {row['optimized_correct']}"
        )
        lines.append(
            f"| {row['question_id']} | ${row['baseline_cost_usd']:.6f} | "
            f"${row['optimized_cost_usd']:.6f} | "
            f"{row['baseline_latency_ms']} ms | "
            f"{row['optimized_latency_ms']} ms | {correctness} |"
        )

    lines += [
        "",
        "> 说明：10 条问题为合成示例；真实业务请替换问题集和模型名。",
        "",
    ]
    return "\n".join(lines)


def load_questions(path: str | Path = DEFAULT_QUESTIONS) -> list[dict[str, Any]]:
    question_path = Path(path)
    questions: list[dict[str, Any]] = []
    for line_no, line in enumerate(
        question_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            question = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{question_path}:{line_no}: invalid JSON: {exc}"
            ) from exc
        for key in ("id", "question"):
            if key not in question:
                raise ValueError(
                    f"{question_path}:{line_no}: missing {key!r}"
                )
        questions.append(question)
    return questions
