"""Week 10: MCP-integrated datasheet QA with cost/latency optimizations.

Ablation ladder (each step only adds one optimization dimension):

- baseline: no cache, no routing, top-5 context, retries allowed
- cache: + retrieval cache (repeated questions hit on the second pass)
- cache+route: + heuristic model routing (simple -> small, complex -> large)
- cache+route+context: + shorter context (top-k and char limit)
- cache+route+context+budget-retry: + budget cap and tighter retry/step caps

The MCP tool is Week 9's `search_datasheet`; the LLM is any
OpenAI-compatible endpoint from `shared.llm`.

Statistics: with small n (e.g. 9-12 questions) P95 degenerates to the max,
so reports use mean/median latency plus a deterministic bootstrap 95% CI
and note the required sample size instead of treating P95 as a conclusion.
"""

from __future__ import annotations

import csv
import json
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS = ROOT / "week10" / "questions.jsonl"
DEFAULT_REPEATS = 2
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 0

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
        name="cache+route+context",
        use_cache=True,
        route_small_model=True,
        context_top_k=3,
        context_char_limit=500,
    ),
    PipelineConfig(
        name="cache+route+context+budget-retry",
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
    repeat_index: int = 0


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
        repeat_index: int = 0,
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
                repeat_index=repeat_index,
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
                    repeat_index=repeat_index,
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
                repeat_index=repeat_index,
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
                repeat_index=repeat_index,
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
            repeat_index=repeat_index,
        )

    def run_batch(
        self,
        questions: list[dict[str, Any]],
        repeats: int = 1,
    ) -> list[TaskResult]:
        """Run every question `repeats` times (repeat 0 = cold pass)."""
        results: list[TaskResult] = []
        for repeat_index in range(max(1, repeats)):
            for question in questions:
                results.append(
                    self.run(
                        question["id"],
                        question["question"],
                        question.get("expected_keywords", []),
                        repeat_index=repeat_index,
                    )
                )
        return results


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def bootstrap_mean_ci(
    values: list[float],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Deterministic percentile bootstrap 95% CI for the mean."""
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return values[0], values[0]
    rng = random.Random(seed)
    count = len(values)
    means = sorted(
        sum(rng.choice(values) for _ in range(count)) / count
        for _ in range(resamples)
    )
    low_index = max(0, int(alpha / 2 * resamples))
    high_index = min(resamples - 1, int((1 - alpha / 2) * resamples))
    return means[low_index], means[high_index]


def required_sample_size(
    values: list[float],
    effect_ratio: float = 0.2,
) -> int:
    """Approximate per-arm n to detect a relative mean change.

    Two-sided alpha=0.05, power=0.8, normal approximation:
    n = 2 * (z_{1-alpha/2} + z_{1-beta})^2 * (sd / delta)^2.
    """
    if len(values) < 2:
        return 0
    mean = _mean(values)
    if mean <= 0:
        return 0
    variance = sum((value - mean) ** 2 for value in values) / (
        len(values) - 1
    )
    sd = math.sqrt(variance)
    delta = mean * effect_ratio
    if delta <= 0:
        return 0
    z = 1.959964 + 0.841621
    return max(2, math.ceil(2 * (z ** 2) * (sd / delta) ** 2))


def evaluate(results: list[TaskResult]) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {
            "tasks": 0,
            "accuracy": 0.0,
            "avg_cost_usd": 0.0,
            "median_cost_usd": 0.0,
            "avg_latency_ms": 0.0,
            "median_latency_ms": 0.0,
            "latency_ci95_ms": [0.0, 0.0],
            "p95_latency_ms": 0.0,
            "avg_tool_latency_ms": 0.0,
            "cache_hit_rate": 0.0,
            "cache_hit_avg_cost_usd": 0.0,
            "cache_hit_avg_tool_latency_ms": 0.0,
            "cache_miss_avg_cost_usd": 0.0,
            "cache_miss_avg_tool_latency_ms": 0.0,
            "budget_errors": 0,
            "errors": 0,
            "model_calls": {},
            "required_n_for_20pct_latency": 0,
        }

    latencies = [result.latency_ms for result in results]
    costs = [result.cost_usd for result in results]
    hits = [result for result in results if result.cache_hit]
    misses = [result for result in results if not result.cache_hit]
    ci_low, ci_high = bootstrap_mean_ci(latencies)
    model_calls: dict[str, int] = {}
    for result in results:
        if result.model_used:
            model_calls[result.model_used] = (
                model_calls.get(result.model_used, 0) + 1
            )

    return {
        "tasks": total,
        "accuracy": round(
            sum(1 for result in results if result.correct) / total, 4
        ),
        "avg_cost_usd": round(_mean(costs), 8),
        "median_cost_usd": round(_median(costs), 8),
        "avg_latency_ms": round(_mean(latencies), 1),
        "median_latency_ms": round(_median(latencies), 1),
        "latency_ci95_ms": [round(ci_low, 1), round(ci_high, 1)],
        "p95_latency_ms": round(_p95(latencies), 1),
        "avg_tool_latency_ms": round(
            _mean([result.tool_latency_ms for result in results]), 1
        ),
        "cache_hit_rate": round(len(hits) / total, 4),
        "cache_hit_avg_cost_usd": round(
            _mean([result.cost_usd for result in hits]), 8
        ),
        "cache_hit_avg_tool_latency_ms": round(
            _mean([result.tool_latency_ms for result in hits]), 1
        ),
        "cache_miss_avg_cost_usd": round(
            _mean([result.cost_usd for result in misses]), 8
        ),
        "cache_miss_avg_tool_latency_ms": round(
            _mean([result.tool_latency_ms for result in misses]), 1
        ),
        "budget_errors": sum(
            1 for result in results if result.error == "BUDGET_EXCEEDED"
        ),
        "errors": sum(1 for result in results if result.error),
        "model_calls": model_calls,
        "required_n_for_20pct_latency": required_sample_size(latencies),
    }


def run_ablation(
    tool_client: Any,
    llm_client: Any,
    questions: list[dict[str, Any]],
    configs: list[PipelineConfig] | None = None,
    repeats: int = 1,
) -> list[tuple[PipelineConfig, dict[str, Any], list[TaskResult]]]:
    outputs = []
    for config in configs or CONFIGS:
        pipeline = DatasheetPipeline(tool_client, llm_client, config)
        results = pipeline.run_batch(questions, repeats=repeats)
        outputs.append((config, evaluate(results), results))
    return outputs


def before_after_rows(
    baseline: list[TaskResult],
    optimized: list[TaskResult],
) -> list[dict[str, Any]]:
    optimized_by_key = {
        (result.question_id, result.repeat_index): result
        for result in optimized
    }
    rows: list[dict[str, Any]] = []
    for base in baseline:
        opt = optimized_by_key.get((base.question_id, base.repeat_index))
        if opt is None:
            continue
        rows.append(
            {
                "question_id": base.question_id,
                "question": base.question,
                "repeat_index": base.repeat_index,
                "phase": "cold" if base.repeat_index == 0 else "hot",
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


def _paired_latency_ci(
    before: list[TaskResult],
    after: list[TaskResult],
) -> tuple[float, float]:
    after_by_key = {
        (result.question_id, result.repeat_index): result
        for result in after
    }
    deltas = []
    for base in before:
        opt = after_by_key.get((base.question_id, base.repeat_index))
        if opt is not None:
            deltas.append(opt.latency_ms - base.latency_ms)
    return bootstrap_mean_ci(deltas)


def render_integration_md(
    outputs: list[tuple[PipelineConfig, dict[str, Any], list[TaskResult]]],
    rows: list[dict[str, Any]],
    small_model: str,
    large_model: str,
) -> str:
    baseline_metrics = outputs[0][1]
    full_metrics = outputs[-1][1]
    baseline_results = outputs[0][2]
    repeats = (
        1 + max((result.repeat_index for result in baseline_results), default=0)
        if baseline_results
        else 1
    )
    run_count = baseline_metrics.get("tasks", 0)
    question_count = run_count // repeats if repeats else run_count

    lines = [
        "# Week 10 集成与成本/延迟优化",
        "",
        "> 真实运行结果。配置为单变量阶梯：每一步只增加一类优化。",
        "",
        "## 1. 架构",
        "",
        "```text\n"
        "Question\n"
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
        f"- 问题数：{question_count}，重复次数：{repeats}，每组运行 n={run_count}",
        "",
        "| 配置 | cache | 路由 | top-k | 上下文字符 | 预算 | 重试/步数上限 |",
        "|---|---|---|---|---|---|---|",
    ]
    for config, _, _ in outputs:
        lines.append(
            f"| {config.name} | {'是' if config.use_cache else '否'} | "
            f"{'是' if config.route_small_model else '否'} | "
            f"{config.context_top_k} | {config.context_char_limit} | "
            f"{config.max_budget_usd} | {config.max_retries}/{config.max_tool_calls} |"
        )

    lines += [
        "",
        "## 3. 结果",
        "",
        "| 配置 | n | 准确率 | 平均成本 | 延迟均值 (bootstrap 95% CI) | 延迟中位数 | 平均工具延迟 | 缓存命中率 | 预算错误 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for config, metrics, _ in outputs:
        ci = metrics.get("latency_ci95_ms") or [0.0, 0.0]
        mean_latency = metrics.get(
            "avg_latency_ms", metrics.get("p95_latency_ms", 0.0)
        )
        median_latency = metrics.get("median_latency_ms", mean_latency)
        lines.append(
            f"| {config.name} | {metrics.get('tasks', 0)} | "
            f"{metrics['accuracy']:.1%} | "
            f"${metrics['avg_cost_usd']:.6f} | "
            f"{mean_latency} ms [{ci[0]}, {ci[1]}] | "
            f"{median_latency} ms | "
            f"{metrics.get('avg_tool_latency_ms', 0.0)} ms | "
            f"{metrics.get('cache_hit_rate', 0.0):.1%} | "
            f"{metrics.get('budget_errors', 0)} |"
        )

    lines += [
        "",
        "### 3.1 缓存命中 / 未命中",
        "",
        "| 配置 | 命中率 | 命中平均成本 | 命中平均工具延迟 | 未命中平均成本 | 未命中平均工具延迟 |",
        "|---|---|---|---|---|---|",
    ]
    for config, metrics, _ in outputs:
        lines.append(
            f"| {config.name} | {metrics.get('cache_hit_rate', 0.0):.1%} | "
            f"${metrics.get('cache_hit_avg_cost_usd', 0.0):.6f} | "
            f"{metrics.get('cache_hit_avg_tool_latency_ms', 0.0)} ms | "
            f"${metrics.get('cache_miss_avg_cost_usd', 0.0):.6f} | "
            f"{metrics.get('cache_miss_avg_tool_latency_ms', 0.0)} ms |"
        )

    lines += [
        "",
        "### 3.2 样本量与统计口径",
        "",
        f"- 样本量 n={run_count}（{question_count} 题 × {repeats} 次重复）。"
        "n<20 时 P95 退化为最大值，不作为结论；改用均值/中位数与 "
        "bootstrap 95% CI。",
        f"- 按当前延迟变异，若要检出均值下降 20%（α=0.05 双侧、power=0.8），"
        f"每组约需 n≈{baseline_metrics.get('required_n_for_20pct_latency', 0)}"
        f"（当前 n={run_count}）。",
        "",
        "## 4. 哪个优化贡献最大",
        "",
    ]
    for index in range(1, len(outputs)):
        previous_config, previous_metrics, previous_results = outputs[index - 1]
        current_config, current_metrics, current_results = outputs[index]
        previous_mean = previous_metrics.get(
            "avg_latency_ms",
            previous_metrics.get("p95_latency_ms", 0.0),
        )
        current_mean = current_metrics.get(
            "avg_latency_ms",
            current_metrics.get("p95_latency_ms", 0.0),
        )
        delta_low, delta_high = _paired_latency_ci(
            previous_results, current_results
        )
        lines.append(
            f"- {previous_config.name} → {current_config.name}："
            f"成本 {_pct_delta(previous_metrics['avg_cost_usd'], current_metrics['avg_cost_usd'])}，"
            f"延迟均值 {previous_mean} → {current_mean} ms"
            f"（配对 bootstrap 95% CI 差值 [{delta_low:.1f}, {delta_high:.1f}] ms），"
            f"延迟中位数 "
            f"{previous_metrics.get('median_latency_ms', previous_mean)} → "
            f"{current_metrics.get('median_latency_ms', current_mean)} ms，"
            f"准确率 {previous_metrics['accuracy']:.1%} → {current_metrics['accuracy']:.1%}"
        )

    full_mean = full_metrics.get(
        "avg_latency_ms", full_metrics.get("p95_latency_ms", 0.0)
    )
    baseline_mean = baseline_metrics.get(
        "avg_latency_ms", baseline_metrics.get("p95_latency_ms", 0.0)
    )
    lines += [
        "",
        "## 5. 结论与限制",
        "",
        f"- baseline → {outputs[-1][0].name}：成本 "
        f"{_pct_delta(baseline_metrics['avg_cost_usd'], full_metrics['avg_cost_usd'])}，"
        f"延迟均值 {baseline_mean} → {full_mean} ms"
        f"（{_pct_delta(baseline_mean, full_mean)}），"
        f"准确率 {baseline_metrics['accuracy']:.1%} → {full_metrics['accuracy']:.1%}。",
        "- 如果准确率下降超过 2 个百分点，先回退上下文压缩，再检查路由。",
        "- 预算上限按累计成本执行；命中后后续问题直接返回 BUDGET_EXCEEDED。",
        "- 路由是启发式的，生产环境可换小模型分类器；模型名必须由环境变量/参数配置，不能写死。",
        "- retrieval cache 只缓存检索结果（降低重复检索的工具延迟），不缓存 LLM 回答；命中/未命中的 LLM 成本预期相同。",
        "",
        "## 6. 逐题 before/after",
        "",
        "| 问题 | 轮次 | baseline 成本 | optimized 成本 | baseline 延迟 | optimized 延迟 | 正确性变化 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        correctness = (
            f"{row['baseline_correct']} → {row['optimized_correct']}"
        )
        repeat_index = row.get("repeat_index", 0)
        phase = row.get("phase", "cold" if repeat_index == 0 else "hot")
        lines.append(
            f"| {row['question_id']} | {repeat_index}/{phase} | "
            f"${row['baseline_cost_usd']:.6f} | "
            f"${row['optimized_cost_usd']:.6f} | "
            f"{row['baseline_latency_ms']} ms | "
            f"{row['optimized_latency_ms']} ms | {correctness} |"
        )

    lines += [
        "",
        f"> 说明：{question_count} 条问题为合成示例；真实业务请替换问题集和模型名。",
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
