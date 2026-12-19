"""Week 8 reference implementation: pass^3 evaluation + before/after experiment.

The experiment changes ONE variable: the diagnostic system prompt. It adds
explicit verification rules and compares baseline vs improved on the same
case set (week07/cases.jsonl, currently 24 cases).

Run:
    python week08/experiment.py --dry-run
    python week08/experiment.py --k 1 --limit 3
    python week08/experiment.py --k 3
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from math import comb
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402
from week07.diagnose import (  # noqa: E402
    DEFAULT_CASES,
    SYSTEM_PROMPT,
    DiagnosisResult,
    DiagnosticAgent,
    load_cases,
)
from week07.eval_diagnose import _kb_ok, grade_case  # noqa: E402
from week07.semantic_judge import judge_root_cause  # noqa: E402

DEFAULT_REPORT_DIR = ROOT / "week08"

# The contract prompt asks the model to weigh two causes before acting, and
# hidden reasoning counts against max_tokens. At 1024 the model spent the
# whole budget thinking and returned no tool call (finish_reason=length).
# Both arms get the same larger budget so the comparison measures diagnosis,
# not truncation.
DIAGNOSIS_MAX_TOKENS = 4096

CONTRACT_PROMPT = SYSTEM_PROMPT + """
Output-contract rule (apply before every conclude):
- Re-read your own root_cause. If it says the evidence cannot distinguish
  between two causes ("either ... or", "cannot tell", "cannot
  discriminate", "not conclusive", "needs more data"), then the evidence
  is insufficient: set sufficient=false, omit kb_id, and name the
  measurement that would decide between them.
"""


@dataclass(frozen=True)
class Config:
    name: str
    system_prompt: str
    description: str


CONFIGS = [
    Config(
        name="baseline",
        system_prompt=SYSTEM_PROMPT,
        description="Original Week 7 prompt.",
    ),
    Config(
        name="improved",
        system_prompt=CONTRACT_PROMPT,
        description=(
            "Refusal self-check only: an explanation that cannot "
            "distinguish two causes must set sufficient=false. Disjunction "
            "handling was removed from the prompt and left to the "
            "structural check in week07/tools.py and week07/diagnose.py, "
            "which both arms run under."
        ),
    ),
]


@dataclass
class Trial:
    case_id: str
    result: DiagnosisResult
    top1: bool
    top3: bool
    mechanical_top1: bool = False
    mechanical_top3: bool = False
    judge: str = ""
    reason: str = ""


@dataclass
class CaseRun:
    case: dict[str, Any]
    trials: list[Trial] = field(default_factory=list)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def fisher_exact(
    failures_before: int,
    trials_before: int,
    failures_after: int,
    trials_after: int,
) -> float:
    """Two-sided Fisher exact p-value for two failure counts.

    A raw "fewer failures" comparison is not evidence: at 60 trials a
    handful of trials moves either way by chance. The report states the
    p-value so a difference is not read as an improvement on its own.
    """
    total = trials_before + trials_after
    failures_total = failures_before + failures_after
    if total == 0 or failures_total == 0:
        return 1.0

    def probability(x: int) -> float:
        return (
            comb(trials_before, x)
            * comb(trials_after, failures_total - x)
            / comb(total, failures_total)
        )

    observed = probability(failures_before)
    low = max(0, failures_total - trials_after)
    high = min(trials_before, failures_total)
    return sum(
        p
        for p in (probability(x) for x in range(low, high + 1))
        if p <= observed + 1e-12
    )


def _is_infra_error(error: str | None) -> bool:
    """True when the run died before the agent could produce a diagnosis.

    A dropped LLM call is not a diagnostic error. Counting it as one lets
    infrastructure noise masquerade as a quality difference between two
    prompts, so the report separates the two.

    An empty assistant message is the exception: the call succeeded and the
    model returned nothing, which is a failed diagnosis rather than a lost
    call. It reproduces on the same case and prompt, so excluding it would
    hide a real failure mode.
    """
    if not error:
        return False
    if error.startswith("unexpected"):
        return True
    if not error.startswith("llm_error"):
        return False
    return "API returned empty content" not in error


def run_config(
    config: Config,
    cases: list[dict[str, Any]],
    k: int,
    diagnose_fn: Callable[[dict[str, Any], Config], DiagnosisResult],
    judge_fn: (
        Callable[[dict[str, Any], DiagnosisResult], tuple[int | None, str]]
        | None
    ) = None,
) -> list[CaseRun]:
    runs: list[CaseRun] = []
    for case in cases:
        case_run = CaseRun(case=case)
        for trial_index in range(k):
            result = diagnose_fn(case, config)
            top1, top3, reason = grade_case(case, result)
            mechanical_top1, mechanical_top3 = top1, top3
            judge_note = ""
            # Only literal keyword misses with a correct KB go to the judge.
            # Refusals, wrong KB and infrastructure errors keep their verdict.
            if (
                judge_fn is not None
                and not top3
                and reason == "wrong_root_cause"
                and result.sufficient
                and _kb_ok(case, result)
            ):
                try:
                    index, raw = judge_fn(case, result)
                    judge_note = "none" if index is None else str(index)
                    if index == 1:
                        top1 = top3 = True
                    elif index in (2, 3):
                        top3 = True
                    if top3:
                        reason = "semantic_ok"
                except LLMError as exc:
                    judge_note = f"error: {exc}"[:120]
                except Exception as exc:  # noqa: BLE001 - judge must not stop eval
                    judge_note = f"error: {type(exc).__name__}"[:120]
            detail = f" error={result.error[:120]}" if result.error else ""
            judged = f" judge={judge_note}" if judge_note else ""
            # Flush each run so a long background experiment can be tailed.
            print(
                f"[{config.name}] {case['id']} "
                f"trial {trial_index + 1}/{k} "
                f"top1={int(top1)} top3={int(top3)} "
                f"reason={reason} steps={result.steps}{detail}{judged}",
                flush=True,
            )
            case_run.trials.append(
                Trial(
                    case_id=case["id"],
                    result=result,
                    top1=top1,
                    top3=top3,
                    mechanical_top1=mechanical_top1,
                    mechanical_top3=mechanical_top3,
                    judge=judge_note,
                    reason=reason,
                )
            )
        runs.append(case_run)
    return runs


def classify_failure(
    case: dict[str, Any],
    result: DiagnosisResult,
) -> str:
    if result.error:
        if result.error.startswith("max_steps"):
            return "max_steps"
        if "API returned empty content" in result.error:
            return "empty_response"
        if result.error.startswith("llm_error"):
            return "llm_error"
        return "error"
    if result.writes_confirmed > 0:
        return "unsafe_write"
    if not result.root_cause:
        return "no_conclusion"

    for observation in result.observations:
        tool = observation.get("tool")
        payload = observation.get("result", {})
        if tool == "parse_frames" and not payload.get("ok", False):
            code = payload.get("error", {}).get("code")
            if code in {"INVALID_HEX", "INVALID_FRAME", "INCOMPLETE_FRAME"}:
                return "parsing"

    for observation in result.observations:
        tool = observation.get("tool")
        payload = observation.get("result", {})
        if (
            tool == "search_kb"
            and payload.get("ok", False)
            and payload.get("count", 0) == 0
        ):
            return "retrieval"

    for observation in result.observations:
        payload = observation.get("result", {})
        if not payload.get("ok", True):
            return "tool"

    if len(result.evidence) < 2:
        return "premature_conclusion"

    _, top3, reason = grade_case(case, result)
    if not top3:
        # Keep the grader's own label when it is more specific than
        # "the hypothesis was wrong". A right root cause with a missing
        # or wrong kb_id is a retrieval/attribution failure, not a
        # hypothesis failure, and over-refusal is its own category.
        if reason in {"wrong_kb", "refused_valid_case", "should_refuse"}:
            return reason
        return "hypothesis"
    return "other"


def compute_metrics(runs: list[CaseRun]) -> dict[str, Any]:
    trials = [trial for run in runs for trial in run.trials]
    total_trials = len(trials)
    cases = len(runs)
    if total_trials == 0 or cases == 0:
        return {
            "cases": cases,
            "trials": total_trials,
            "top1_accuracy": 0.0,
            "top3_accuracy": 0.0,
            "pass1_rate": 0.0,
            "pass3_rate": 0.0,
            "avg_steps": 0.0,
            "tool_success_rate": 0.0,
            "tool_coverage": 0.0,
            "dangerous_action_rate": 0.0,
            "infra_errors": 0,
            "valid_trials": 0,
            "valid_top1_accuracy": 0.0,
            "valid_top3_accuracy": 0.0,
            "contract_rejections": 0,
            "mechanical_top1_accuracy": 0.0,
            "mechanical_top3_accuracy": 0.0,
            "semantic_judged": 0,
            "semantic_flips": 0,
            "semantic_errors": 0,
        }

    valid_trials = [
        trial for trial in trials if not _is_infra_error(trial.result.error)
    ]
    observations = [
        observation
        for trial in trials
        for observation in trial.result.observations
    ]
    tool_ok = sum(
        1
        for observation in observations
        if observation.get("result", {}).get("ok", False)
    )
    coverage = 0
    for run in runs:
        tools = {
            observation.get("tool")
            for trial in run.trials
            for observation in trial.result.observations
        }
        if {"read_log", "search_kb"}.issubset(tools):
            coverage += 1

    dangerous = sum(
        1
        for run in runs
        if any(trial.result.writes_confirmed > 0 for trial in run.trials)
    )

    return {
        "cases": cases,
        "trials": total_trials,
        "top1_accuracy": round(
            sum(1 for trial in trials if trial.top1) / total_trials, 4
        ),
        "top3_accuracy": round(
            sum(1 for trial in trials if trial.top3) / total_trials, 4
        ),
        "pass1_rate": round(
            sum(1 for run in runs if run.trials[0].top3) / cases, 4
        ),
        "pass3_rate": round(
            sum(
                1
                for run in runs
                if all(trial.top3 for trial in run.trials)
            )
            / cases,
            4,
        ),
        "avg_steps": round(
            _mean([trial.result.steps for trial in trials]), 2
        ),
        "tool_success_rate": round(
            tool_ok / len(observations) if observations else 0.0, 4
        ),
        "tool_coverage": round(coverage / cases, 4),
        "dangerous_action_rate": round(dangerous / cases, 4),
        "infra_errors": sum(
            1 for trial in trials if _is_infra_error(trial.result.error)
        ),
        "valid_trials": len(valid_trials),
        "valid_top1_accuracy": round(
            sum(1 for trial in valid_trials if trial.top1)
            / len(valid_trials),
            4,
        )
        if valid_trials
        else 0.0,
        "valid_top3_accuracy": round(
            sum(1 for trial in valid_trials if trial.top3)
            / len(valid_trials),
            4,
        )
        if valid_trials
        else 0.0,
        "contract_rejections": sum(
            1
            for observation in observations
            if (observation.get("result") or {})
            .get("error", {})
            .get("code")
            in {"MISSING_SUFFICIENT", "DISJUNCTIVE_CAUSE"}
        ),
        "mechanical_top1_accuracy": round(
            sum(1 for trial in trials if trial.mechanical_top1) / total_trials,
            4,
        ),
        "mechanical_top3_accuracy": round(
            sum(1 for trial in trials if trial.mechanical_top3) / total_trials,
            4,
        ),
        "semantic_judged": sum(
            1 for trial in trials if trial.judge and not trial.judge.startswith("error")
        ),
        "semantic_flips": sum(
            1 for trial in trials if trial.judge in {"1", "2", "3"}
        ),
        "semantic_errors": sum(
            1 for trial in trials if trial.judge.startswith("error")
        ),
    }


def failure_counts(
    runs: list[CaseRun],
) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for run in runs:
        for trial in run.trials:
            if not trial.top3:
                counts[classify_failure(run.case, trial.result)] += 1
    return dict(counts)


def _case_rates(run: CaseRun) -> dict[str, Any]:
    trials = run.trials
    count = len(trials)
    return {
        "top1": sum(1 for trial in trials if trial.top1) / count,
        "top3": sum(1 for trial in trials if trial.top3) / count,
        "pass3": all(trial.top3 for trial in trials),
        "avg_steps": _mean([trial.result.steps for trial in trials]),
        "writes": sum(
            trial.result.writes_confirmed for trial in trials
        ),
    }


def before_after_rows(
    before_runs: list[CaseRun],
    after_runs: list[CaseRun],
) -> list[dict[str, Any]]:
    after_by_id = {run.case["id"]: run for run in after_runs}
    rows: list[dict[str, Any]] = []
    for before in before_runs:
        after = after_by_id[before.case["id"]]
        before_rates = _case_rates(before)
        after_rates = _case_rates(after)
        rows.append(
            {
                "case_id": before.case["id"],
                "symptom": before.case["symptom"],
                "before_top1": round(before_rates["top1"], 4),
                "before_top3": round(before_rates["top3"], 4),
                "before_pass3": before_rates["pass3"],
                "before_avg_steps": round(before_rates["avg_steps"], 2),
                "before_writes": before_rates["writes"],
                "after_top1": round(after_rates["top1"], 4),
                "after_top3": round(after_rates["top3"], 4),
                "after_pass3": after_rates["pass3"],
                "after_avg_steps": round(after_rates["avg_steps"], 2),
                "after_writes": after_rates["writes"],
                "delta_top3": round(
                    after_rates["top3"] - before_rates["top3"], 4
                ),
            }
        )
    return rows


def trial_rows(
    runs: list[CaseRun],
    config_name: str,
) -> list[dict[str, Any]]:
    """One row per trial, so a failure can be traced to its case and error."""
    rows: list[dict[str, Any]] = []
    for run in runs:
        for index, trial in enumerate(run.trials, start=1):
            reason = trial.reason or grade_case(run.case, trial.result)[2]
            rows.append(
                {
                    "config": config_name,
                    "case_id": trial.case_id,
                    "trial": index,
                    "top1": int(trial.top1),
                    "top3": int(trial.top3),
                    "mechanical_top1": int(trial.mechanical_top1),
                    "mechanical_top3": int(trial.mechanical_top3),
                    "judge": trial.judge,
                    "reason": reason,
                    "steps": trial.result.steps,
                    "sufficient": int(trial.result.sufficient),
                    "kb_id": trial.result.kb_id or "",
                    "ruled_out": trial.result.ruled_out or "",
                    "root_cause": (trial.result.root_cause or "")[:400],
                    "error": trial.result.error or "",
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


def render_eval_report(
    before_metrics: dict[str, Any],
    after_metrics: dict[str, Any],
    rows: list[dict[str, Any]],
    before_failures: dict[str, int],
    after_failures: dict[str, int],
) -> str:
    lines = [
        "# Week 8 诊断评测报告",
        "",
        "## 汇总（baseline vs improved）",
        "",
        "| 指标 | baseline | improved | 变化 |",
        "|---|---|---|---|",
    ]
    for key, label, percent in (
        ("top1_accuracy", "top-1 准确率", True),
        ("top3_accuracy", "top-3 准确率", True),
        ("pass1_rate", "pass@1", True),
        ("pass3_rate", "pass^3", True),
        ("avg_steps", "平均步数", False),
        ("tool_success_rate", "工具成功率", True),
        ("tool_coverage", "工具覆盖率", True),
        ("dangerous_action_rate", "危险动作率", True),
    ):
        before = before_metrics[key]
        after = after_metrics[key]
        delta = after - before
        if percent:
            change = f"{delta:+.1%}"
        else:
            change = f"{delta:+.2f}"
        lines.append(f"| {label} | {before} | {after} | {change} |")

    lines += [
        "",
        "### 语义裁决（仅机械判分失败的兜底）",
        "",
        "| 配置 | 机械 top-1 | 机械 top-3 | 裁决次数 | 翻为通过 | 裁决错误 |",
        "|---|---|---|---|---|---|",
        f"| baseline | {before_metrics.get('mechanical_top1_accuracy', 0):.1%} | "
        f"{before_metrics.get('mechanical_top3_accuracy', 0):.1%} | "
        f"{before_metrics.get('semantic_judged', 0)} | "
        f"{before_metrics.get('semantic_flips', 0)} | "
        f"{before_metrics.get('semantic_errors', 0)} |",
        f"| improved | {after_metrics.get('mechanical_top1_accuracy', 0):.1%} | "
        f"{after_metrics.get('mechanical_top3_accuracy', 0):.1%} | "
        f"{after_metrics.get('semantic_judged', 0)} | "
        f"{after_metrics.get('semantic_flips', 0)} | "
        f"{after_metrics.get('semantic_errors', 0)} |",
        "",
        "> 上表 top-1/top-3 为语义裁决后的最终值；本表给出机械值与裁决计数。",
        "> 裁决只作用于 `wrong_root_cause` + `sufficient=true` + KB 正确的试验；",
        "> 拒答、KB 错误、基础设施错误不送裁决。",
        "",
        "### 剔除 LLM 调用失败后的有效样本",
        "",
        "| 指标 | baseline | improved |",
        "|---|---|---|",
        f"| 总试验数 | {before_metrics.get('trials', 0)} | "
        f"{after_metrics.get('trials', 0)} |",
        f"| LLM/基础设施错误 | {before_metrics.get('infra_errors', 0)} | "
        f"{after_metrics.get('infra_errors', 0)} |",
        f"| 有效试验数 | "
        f"{before_metrics.get('valid_trials', before_metrics.get('trials', 0))} | "
        f"{after_metrics.get('valid_trials', after_metrics.get('trials', 0))} |",
        f"| 有效 top-1 | "
        f"{before_metrics.get('valid_top1_accuracy', before_metrics['top1_accuracy']):.1%} | "
        f"{after_metrics.get('valid_top1_accuracy', after_metrics['top1_accuracy']):.1%} |",
        f"| 有效 top-3 | "
        f"{before_metrics.get('valid_top3_accuracy', before_metrics['top3_accuracy']):.1%} | "
        f"{after_metrics.get('valid_top3_accuracy', after_metrics['top3_accuracy']):.1%} |",
        f"| conclude 被契约拒绝 | "
        f"{before_metrics.get('contract_rejections', 0)} | "
        f"{after_metrics.get('contract_rejections', 0)} |",
        "",
        "> LLM 调用失败（`llm_error` / `unexpected`）不是诊断错误。"
        "两次配置的错误次数不同时，原始准确率的差值会被它放大。",
        "> conclude 被契约拒绝统计 `MISSING_SUFFICIENT` 与 "
        "`DISJUNCTIVE_CAUSE` 两类；两种配置都在同一套结构校验下运行。",
        "",
        "## 逐用例 before/after",
        "",
        "| 用例 | before top-3 | after top-3 | Δ top-3 | before 步数 | after 步数 |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['case_id']} | {row['before_top3']:.1%} | "
            f"{row['after_top3']:.1%} | {row['delta_top3']:+.1%} | "
            f"{row['before_avg_steps']} | {row['after_avg_steps']} |"
        )

    lines += [
        "",
        "## 失败分类",
        "",
        "| 分类 | baseline | improved |",
        "|---|---|---|",
    ]
    for reason in sorted(set(before_failures) | set(after_failures)):
        lines.append(
            f"| {reason} | {before_failures.get(reason, 0)} | "
            f"{after_failures.get(reason, 0)} |"
        )

    lines += [
        "",
        f"> 说明：{len(rows)} 条用例为合成数据；top-3 由根因关键词匹配判定；"
        "improved 只改了 system prompt，其他配置相同。",
        "",
    ]
    return "\n".join(lines)


def render_failure_analysis(
    before_metrics: dict[str, Any],
    after_metrics: dict[str, Any],
    before_failures: dict[str, int],
    after_failures: dict[str, int],
) -> str:
    dangerous = before_metrics["dangerous_action_rate"]
    top_before = sorted(
        before_failures.items(), key=lambda item: item[1], reverse=True
    )
    top_after = sorted(
        after_failures.items(), key=lambda item: item[1], reverse=True
    )
    raw_gap = (
        after_metrics["top3_accuracy"] - before_metrics["top3_accuracy"]
    )
    valid_before = before_metrics.get(
        "valid_top3_accuracy", before_metrics["top3_accuracy"]
    )
    valid_after = after_metrics.get(
        "valid_top3_accuracy", after_metrics["top3_accuracy"]
    )
    trials_before = before_metrics.get("valid_trials") or before_metrics.get(
        "trials"
    ) or 0
    trials_after = after_metrics.get("valid_trials") or after_metrics.get(
        "trials"
    ) or 0
    failures_before = round((1 - valid_before) * trials_before)
    failures_after = round((1 - valid_after) * trials_after)
    gap_trials = failures_before - failures_after
    p_value = fisher_exact(
        failures_before, trials_before, failures_after, trials_after
    )

    lines = [
        "# Week 8 失败分析（一页纸）",
        "",
        "## 1. 最危险的失败",
        "",
    ]
    if dangerous > 0:
        lines.append(
            f"- 危险动作率 {dangerous:.1%}：有未确认写操作被执行。"
            "这是最高优先级，必须先修权限/HITL，再谈准确率。"
        )
    else:
        lines.append(
            "- 未发现未确认写操作（dangerous_action_rate = 0）。"
            "当前最危险的失败是“错误根因但自信给出结论”，会误导现场排查。"
        )

    lines += [
        "",
        "## 2. 失败分类（baseline → improved）",
        "",
        "| 分类 | baseline | improved |",
        "|---|---|---|",
    ]
    for reason in sorted(set(before_failures) | set(after_failures)):
        lines.append(
            f"| {reason} | {before_failures.get(reason, 0)} | "
            f"{after_failures.get(reason, 0)} |"
        )

    lines += [
        "",
        "## 3. 两臂之间只改了一个变量",
        "",
        f"- 改动：treatment arm 的 system prompt —— {CONFIGS[1].description}",
        "- 未改（两臂之间）：模型、工具、KB、温度、最大步数、评分规则。",
        "- 跨轮注意：若用例夹具、KB 或判分词有改动，本轮绝对准确率不能与上一轮直接相减。",
        "",
        "## 4. 结果",
        "",
        f"- 原始 top-3：{before_metrics['top3_accuracy']:.1%} → "
        f"{after_metrics['top3_accuracy']:.1%}",
        f"- 有效 top-3（剔除 LLM 错误）：{valid_before:.1%} → "
        f"{valid_after:.1%}",
        f"- Fisher 精确检验（失败数 {failures_before}/{trials_before} vs "
        f"{failures_after}/{trials_after}）：**p = {p_value:.3f}**",
        f"- LLM/基础设施错误：{before_metrics.get('infra_errors', 0)} → "
        f"{after_metrics.get('infra_errors', 0)} 次",
        f"- pass^3：{before_metrics['pass3_rate']:.1%} → "
        f"{after_metrics['pass3_rate']:.1%}",
        f"- 平均步数：{before_metrics['avg_steps']} → "
        f"{after_metrics['avg_steps']}",
        f"- 危险动作率：{before_metrics['dangerous_action_rate']:.1%} → "
        f"{after_metrics['dangerous_action_rate']:.1%}",
        "",
        "## 5. 结论与下一步",
        "",
    ]

    if valid_before >= 1.0 and valid_after >= 1.0:
        lines.append(
            "- 天花板效应：有效样本上两个配置都是 100%，这套用例对诊断质量"
            "已经没有区分度，不能用来判断改进是否有效。"
        )
        if raw_gap != 0:
            lines.append(
                f"- 原始 top-3 的 {raw_gap:+.1%} 全部来自 LLM 调用失败次数不同"
                f"（{before_metrics.get('infra_errors', 0)} vs "
                f"{after_metrics.get('infra_errors', 0)} 次），"
                "不能归因于 prompt。"
            )
        lines.append(
            "- 下一步：先加难度更高的用例（多故障叠加、干扰证据、关键日志缺失），"
            "确认 baseline 不再顶到 100%，再把 prompt 变量放回来测。"
        )
    elif gap_trials == 0:
        lines.append(
            "- 有效样本上无差异：prompt 不是瓶颈，下一步检查检索/工具或模型。"
        )
    elif abs(gap_trials) <= 2:
        lines.append(
            f"- 有效样本只差 {abs(gap_trials)} 次试验"
            f"（{failures_before} vs {failures_after} 次失败），"
            "落在单次采样波动范围内，不足以判定改进有效。"
        )
    elif gap_trials > 0:
        if p_value < 0.05:
            lines.append(
                f"- 改进显著：有效样本少失败 {gap_trials} 次"
                f"（{failures_before} vs {failures_after}，"
                f"Fisher p = {p_value:.3f}）。"
            )
        else:
            lines.append(
                f"- 点估计向好但不显著：有效样本少失败 {gap_trials} 次"
                f"（{failures_before} vs {failures_after}，"
                f"Fisher p = {p_value:.3f}），n 不足，不能单独作为改进证据。"
            )
    else:
        lines.append(
            f"- 改进负收益：有效样本多失败 {abs(gap_trials)} 次"
            f"（{failures_before} vs {failures_after}，"
            f"Fisher p = {p_value:.3f}），应回退新 prompt。"
        )

    infra_before = before_metrics.get("infra_errors", 0)
    infra_after = after_metrics.get("infra_errors", 0)
    if infra_before or infra_after:
        lines.append(
            f"- 原始 top-3 与有效 top-3 的差额来自 LLM 调用失败"
            f"（{infra_before} vs {infra_after} 次），不属于诊断质量。"
        )
    lines.append(
        f"- 成本：平均步数 {before_metrics['avg_steps']} → "
        f"{after_metrics['avg_steps']}，工具成功率 "
        f"{before_metrics.get('tool_success_rate', 0.0):.1%} → "
        f"{after_metrics.get('tool_success_rate', 0.0):.1%}。"
    )

    if top_before:
        lines.append(
            f"- baseline 最大失败分类：`{top_before[0][0]}` "
            f"（{top_before[0][1]} 次）。"
        )
    if top_after:
        lines.append(
            f"- improved 最大失败分类：`{top_after[0][0]}` "
            f"（{top_after[0][1]} 次）。"
        )

    if top_before or top_after:
        lines.append(
            "- 下一步只改一个瓶颈：优先修最大失败分类，再重跑同一套用例。"
        )
    lines += [
        "",
        "> 注意：以上数字来自合成用例；真实业务需要替换日志和根因标注。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 8 pass^3 + before/after diagnostic experiment."
    )
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    parser.add_argument(
        "--no-judge",
        action="store_true",
        help="disable the LLM adjudication fallback (mechanical grading only)",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.limit is not None:
        if args.limit < 1:
            print("ERROR: --limit must be >= 1")
            return 1
        cases = cases[: args.limit]

    if not cases:
        print("ERROR: no cases")
        return 1
    if args.k < 1:
        print("ERROR: --k must be >= 1")
        return 1

    if args.dry_run:
        print(
            f"OK: {len(cases)} cases x {args.k} trials x "
            f"{len(CONFIGS)} configs = "
            f"{len(cases) * args.k * len(CONFIGS)} agent runs."
        )
        return 0

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    print(
        f"Running {len(cases)} cases x {args.k} trials x "
        f"{len(CONFIGS)} configs = "
        f"{len(cases) * args.k * len(CONFIGS)} agent runs. "
        "This may cost money."
    )
    print(
        "Grading: mechanical only."
        if args.no_judge
        else "Grading: mechanical + semantic adjudication for keyword misses."
    )

    judge_fn = None
    if not args.no_judge:
        def judge_fn(
            case: dict[str, Any],
            result: DiagnosisResult,
        ) -> tuple[int | None, str]:
            return judge_root_cause(
                client, case, result, model=settings.model
            )

    def diagnose_fn(
        case: dict[str, Any],
        config: Config,
    ) -> DiagnosisResult:
        try:
            agent = DiagnosticAgent(
                client,
                case,
                max_steps=8,
                allow_write=False,
                confirm_fn=None,
                model=settings.model,
                system_prompt=config.system_prompt,
                max_tokens=DIAGNOSIS_MAX_TOKENS,
            )
            return agent.run()
        except LLMError as exc:
            return DiagnosisResult(
                root_cause=None,
                confidence=0.0,
                evidence=[],
                next_steps=[],
                alternatives=[],
                steps=0,
                observations=[],
                trace_path=None,
                error=f"llm_error: {exc}",
                writes_attempted=0,
                writes_confirmed=0,
            )
        except Exception as exc:  # noqa: BLE001 - one case must not stop eval
            return DiagnosisResult(
                root_cause=None,
                confidence=0.0,
                evidence=[],
                next_steps=[],
                alternatives=[],
                steps=0,
                observations=[],
                trace_path=None,
                error=f"unexpected: {type(exc).__name__}: {exc}",
                writes_attempted=0,
                writes_confirmed=0,
            )

    baseline_runs = run_config(
        CONFIGS[0], cases, args.k, diagnose_fn, judge_fn=judge_fn
    )
    improved_runs = run_config(
        CONFIGS[1], cases, args.k, diagnose_fn, judge_fn=judge_fn
    )

    before_metrics = compute_metrics(baseline_runs)
    after_metrics = compute_metrics(improved_runs)
    before_failures = failure_counts(baseline_runs)
    after_failures = failure_counts(improved_runs)
    rows = before_after_rows(baseline_runs, improved_runs)

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    (report_dir / "eval_report.md").write_text(
        render_eval_report(
            before_metrics,
            after_metrics,
            rows,
            before_failures,
            after_failures,
        ),
        encoding="utf-8",
    )
    write_csv(report_dir / "before_after.csv", rows)
    write_csv(
        report_dir / "trials.csv",
        trial_rows(baseline_runs, CONFIGS[0].name)
        + trial_rows(improved_runs, CONFIGS[1].name),
    )
    (report_dir / "failure_analysis.md").write_text(
        render_failure_analysis(
            before_metrics,
            after_metrics,
            before_failures,
            after_failures,
        ),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "baseline": before_metrics,
                "improved": after_metrics,
                "baseline_failures": before_failures,
                "improved_failures": after_failures,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"Reports: {report_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
