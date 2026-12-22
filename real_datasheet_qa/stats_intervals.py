"""Confidence intervals and paired tests for the committed N1 evaluations.

Reads the original baseline run (``eval_results.jsonl``) and the current H6 run
(``experiments/h6_max_tokens/eval_results.jsonl``), computes Wilson 95%
intervals and an exact paired McNemar test, and writes ``stats_intervals.md``.
No model calls and no score changes: the numbers are recomputed from the
committed per-question records.

Run:
    python real_datasheet_qa/stats_intervals.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_BASELINE = BASE_DIR / "eval_results.jsonl"
DEFAULT_CURRENT = BASE_DIR / "experiments" / "h6_max_tokens" / "eval_results.jsonl"
DEFAULT_OUT = BASE_DIR / "stats_intervals.md"
Z_95 = 1.959963984540054
TYPE_LABELS = (
    ("simple", "单跳 simple"),
    ("multi_hop", "多跳 multi_hop"),
    ("table_timing", "表格/时序 table_timing"),
)


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion (clamped to [0, 1])."""
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return (max(0.0, center - half), min(1.0, center + half))


def exact_mcnemar(baseline_only: int, current_only: int) -> float:
    """Two-sided exact McNemar p-value from the two discordant counts."""
    n = baseline_only + current_only
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(baseline_only, current_only) + 1))
    return min(1.0, 2 * tail / (2**n))


def load_records(path: str | Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [r for r in records if not r.get("should_refuse")]
    unanswerable = [r for r in records if r.get("should_refuse")]
    return {
        "n": len(records),
        "answerable": len(answerable),
        "answer_correct": sum(1 for r in answerable if r.get("correct")),
        "over_refusal": sum(1 for r in answerable if r.get("refused")),
        "unanswerable": len(unanswerable),
        "refusal_correct": sum(1 for r in unanswerable if r.get("refused")),
        "citation_valid": sum(int(r.get("citation_valid_count") or 0) for r in records),
        "citation_proposed": sum(int(r.get("citation_proposed") or 0) for r in records),
        "all_correct": sum(1 for r in records if r.get("correct")),
    }


def paired_table(
    baseline: list[dict[str, Any]],
    current: list[dict[str, Any]],
    *,
    only_answerable: bool,
) -> dict[str, Any]:
    base_by_id = {r["id"]: r for r in baseline}
    counts = {"both": 0, "baseline_only": 0, "current_only": 0, "neither": 0}
    baseline_only_ids: list[str] = []
    current_only_ids: list[str] = []
    for row in current:
        if only_answerable and row.get("should_refuse"):
            continue
        other = base_by_id.get(row["id"])
        if other is None:
            continue
        before = bool(other.get("correct"))
        after = bool(row.get("correct"))
        if before and after:
            counts["both"] += 1
        elif before and not after:
            counts["baseline_only"] += 1
            baseline_only_ids.append(row["id"])
        elif after:
            counts["current_only"] += 1
            current_only_ids.append(row["id"])
        else:
            counts["neither"] += 1
    return {
        **counts,
        "baseline_only_ids": baseline_only_ids,
        "current_only_ids": current_only_ids,
        "discordant": counts["baseline_only"] + counts["current_only"],
        "p_value": exact_mcnemar(counts["baseline_only"], counts["current_only"]),
    }


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _ci_cell(successes: int, n: int) -> str:
    if n <= 0:
        return f"{successes}/{n} —"
    low, high = wilson_interval(successes, n)
    return f"{successes}/{n}（{_pct(successes / n)}，95% CI {_pct(low)}–{_pct(high)}）"


def render_report(
    baseline: list[dict[str, Any]],
    current: list[dict[str, Any]],
    *,
    baseline_path: str = str(DEFAULT_BASELINE.relative_to(BASE_DIR.parent)),
    current_path: str = str(DEFAULT_CURRENT.relative_to(BASE_DIR.parent)),
) -> str:
    summary = summarize(current)
    paired_answerable = paired_table(baseline, current, only_answerable=True)
    paired_all = paired_table(baseline, current, only_answerable=False)

    lines = [
        "# N1 统计区间与配对检验（从已提交 JSONL 复算）",
        "",
        f"- 基线：`{baseline_path}`；当前：`{current_path}`。",
        "- 由 `real_datasheet_qa/stats_intervals.py` 生成：不改评分口径、不调用模型；百分比的 95% 区间用 Wilson 方法，基线→当前用配对精确 McNemar 检验（双侧）。",
        "- 口径提醒：同一 120 题被 H1–H6 反复使用（探索性、无独立留出集）；题库为 AI 起草 + 机器校验，未逐条人工复核；temperature=0 仍观察过波动。以下区间与 p 值只描述该题集。",
        "",
        "## 1. 当前默认（H6）主要指标",
        "",
        "| 指标 | 计数与 Wilson 95% CI |",
        "|---|---|",
        f"| 可答题准确率 | {_ci_cell(summary['answer_correct'], summary['answerable'])} |",
        f"| 过度拒答率（可答题被拒） | {_ci_cell(summary['over_refusal'], summary['answerable'])} |",
        f"| 不可答拒答率 | {_ci_cell(summary['refusal_correct'], summary['unanswerable'])} |",
        f"| 引用有效率（按引用条数聚合，非独立，近似） | {_ci_cell(summary['citation_valid'], summary['citation_proposed'])} |",
        "",
        "## 2. 分题型（H6）",
        "",
        "| 题型 | 可答题准确率 | 过度拒答 |",
        "|---|---|---|",
    ]
    for qtype, label in TYPE_LABELS:
        rows = [r for r in current if r.get("type") == qtype and not r.get("should_refuse")]
        correct = sum(1 for r in rows if r.get("correct"))
        refused = sum(1 for r in rows if r.get("refused"))
        lines.append(f"| {label} | {_ci_cell(correct, len(rows))} | {_ci_cell(refused, len(rows))} |")
    unanswerable = [r for r in current if r.get("should_refuse")]
    lines += [
        f"| 不可答 unanswerable（拒答率） | — | 拒答 {_ci_cell(sum(1 for r in unanswerable if r.get('refused')), len(unanswerable))} |",
        "",
        "## 3. 原始基线 → H6 配对比较",
        "",
        "| 口径 | 两者都对 | 仅基线对 | 仅 H6 对 | 两者都错 | 不一致对数 | 精确 McNemar p |",
        "|---|---|---|---|---|---|---|",
    ]
    for label, table in (
        ("可答题 90 题", paired_answerable),
        ("全部 120 题（可答答对 + 不可答拒答）", paired_all),
    ):
        lines.append(
            f"| {label} | {table['both']} | {table['baseline_only']} | "
            f"{table['current_only']} | {table['neither']} | {table['discordant']} | "
            f"{table['p_value']:.3g} |"
        )
    lines += [
        "",
        "## 4. 解读与限制",
        "",
        f"- 可答题 +{summary['answer_correct'] - summarize(baseline)['answer_correct']} 题："
        f"其中 {paired_answerable['current_only']} 题由错转对、"
        f"{paired_answerable['baseline_only']} 题由对转错"
        + (
            f"（{', '.join(paired_answerable['baseline_only_ids'])}；temperature=0 仍有波动，见 `failure_analysis.md`）"
            if paired_answerable["baseline_only_ids"]
            else ""
        )
        + "。",
        f"- 精确 McNemar p = {paired_answerable['p_value']:.3g}（未做多重比较校正）；这说明 H6 相对原始基线在该 120 题上的配对差异不太可能仅由逐题随机翻转解释，但不能替代独立留出集验证。",
        "- 区间宽度随样本量变化：multi_hop 仅 20 题，20.0% 的 95% 区间约 8%–42%，不能外推到总体。",
        "- 引用有效率按引用条数聚合，同一回答内多条引用并不独立，区间仅作近似；逐回答粒度的引用指标见 `eval_summary.json`。",
        "- 下一步的独立验证协议见 `docs/literature/n1-holdout-v0.2-protocol.md`。",
        "",
    ]
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wilson intervals and paired McNemar for N1 results.")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    parser.add_argument("--current", default=str(DEFAULT_CURRENT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(list(argv) if argv is not None else None)

    baseline = load_records(args.baseline)
    current = load_records(args.current)
    report = render_report(baseline, current)
    Path(args.out).write_text(report, encoding="utf-8")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
