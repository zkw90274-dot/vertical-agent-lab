"""Collect evaluation artifacts into one table.

Run:
    python week12/eval_summary.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "week12"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _week5_rows(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    patterns = [
        ("top-1 准确率", r"top-1 准确率：([\d.]+)%", "%"),
        ("top-5 准确率", r"top-k 准确率：([\d.]+)%", "%"),
        ("MRR", r"MRR：([\d.]+)", ""),
    ]
    for metric, pattern, suffix in patterns:
        match = re.search(pattern, text)
        if match:
            rows.append(
                {
                    "area": "RAG 检索",
                    "artifact": "week05/retrieval_eval.md",
                    "metric": metric,
                    "value": f"{match.group(1)}{suffix}",
                    "status": "sample dataset",
                }
            )
    return rows


def _week11_rows(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    patterns = [
        ("请求数", r"请求数：(\d+)", ""),
        ("成功率", r"成功率 \| ([\d.]+)%", "%"),
        ("错误率", r"错误率 \| ([\d.]+)%", "%"),
        ("P95 延迟", r"P95 延迟 \| ([\d.]+) ms", " ms"),
        ("平均成本", r"平均成本 \| \$([\d.]+)", " USD"),
    ]
    for metric, pattern, suffix in patterns:
        match = re.search(pattern, text)
        if match:
            rows.append(
                {
                    "area": "服务指标",
                    "artifact": "week11/metrics_report.md",
                    "metric": metric,
                    "value": f"{match.group(1)}{suffix}",
                    "status": "sample log",
                }
            )
    return rows


def _week6_rows(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    patterns = [
        ("总体准确率", r"\| 总体准确率 \| ([\d.]+)% \|", "%"),
        ("可答题准确率", r"\| 可答题准确率 \| ([\d.]+)% \|", "%"),
        ("拒答准确率", r"\| 拒答准确率 \| ([\d.]+)% \|", "%"),
        ("引用有效率", r"\| 引用有效率 \| ([\d.]+)% \|", "%"),
        ("P95 延迟", r"\| P95 延迟 \| ([\d.]+) ms \|", " ms"),
    ]
    for metric, pattern, suffix in patterns:
        match = re.search(pattern, text)
        if match:
            rows.append(
                {
                    "area": "Week 6 QA",
                    "artifact": "week06/qa_eval_report.md",
                    "metric": metric,
                    "value": f"{match.group(1)}{suffix}",
                    "status": "real run",
                }
            )
    return rows


def _week7_rows(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    patterns = [
        ("top-1 准确率", r"top-1 准确率：([\d.]+)%", "%"),
        ("top-3 准确率", r"top-3 准确率：([\d.]+)%", "%"),
        ("平均步数", r"平均步数：([\d.]+)", ""),
        ("写操作尝试", r"写操作尝试：(\d+)", ""),
        ("KB 命中率", r"KB 命中率 ([\d.]+)%", "%"),
        ("拒答准确率", r"正确拒答 ([\d.]+)%", "%"),
    ]
    for metric, pattern, suffix in patterns:
        match = re.search(pattern, text)
        if match:
            rows.append(
                {
                    "area": "Week 7 诊断",
                    "artifact": "week07/diagnosis_eval.md",
                    "metric": metric,
                    "value": f"{match.group(1)}{suffix}",
                    "status": "real run",
                }
            )
    return rows


def _week7_passk_rows(text: str) -> list[dict[str, Any]]:
    """Read the pass^k summary produced by week07/pass_k_report.py."""
    rows: list[dict[str, Any]] = []
    patterns = [
        ("pass^k（每次都过）", r"pass\^(\d+)（每次都过）\*\*：([\d.]+)%", "%"),
        ("pass@k（至少过一次）", r"pass@(\d+)（至少过一次）：([\d.]+)%", "%"),
    ]
    for metric, pattern, suffix in patterns:
        match = re.search(pattern, text)
        if match:
            rows.append(
                {
                    "area": "Week 7 诊断",
                    "artifact": "week07/pass_k.md",
                    "metric": f"{metric} (k={match.group(1)})",
                    "value": f"{match.group(2)}{suffix}",
                    "status": "real run",
                }
            )
    return rows


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _csv_data_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                return []
            return [
                row
                for row in reader
                if any((value or "").strip() for value in row.values())
            ]
    except OSError:
        return []


def _pricing_issues(pricing: dict[str, Any]) -> list[str]:
    """Return per-model pricing problems (or legacy top-level problems)."""
    issues: list[str] = []
    models = pricing.get("models")
    if isinstance(models, dict) and models:
        for role in ("small", "large"):
            entry = models.get(role)
            if not isinstance(entry, dict):
                issues.append(f"{role} 单价缺失（pricing.models.{role}）")
                continue
            input_price = _float(entry.get("input_price_per_1m"))
            output_price = _float(entry.get("output_price_per_1m"))
            if input_price <= 0 and output_price <= 0:
                issues.append(f"{role} 单价为 0（成本恒为 0）")
            elif input_price <= 0 or output_price <= 0:
                issues.append(
                    f"{role} 输入或输出单价为 0（成本估算不完整）"
                )
        return issues
    input_price = _float(pricing.get("input_price_per_1m"))
    output_price = _float(pricing.get("output_price_per_1m"))
    if input_price <= 0 and output_price <= 0:
        issues.append("单价为 0（成本恒为 0）")
    elif input_price <= 0 or output_price <= 0:
        issues.append("输入或输出单价为 0（成本估算不完整）")
    return issues


def week10_eligibility(
    base: Path,
    *,
    allow_zero_cost: bool = False,
) -> tuple[bool, list[str]]:
    """Decide whether Week 10 artifacts may flip from pending to ready.

    Having data rows in cost_latency.csv is NOT enough. The experiment must
    also carry experiment_meta.json with distinct small/large models,
    non-zero pricing/cost (unless allow_zero_cost), non-zero cache hit rate,
    and effective routing (both small and large models actually called).
    """
    reasons: list[str] = []
    rows = _csv_data_rows(base / "week10" / "cost_latency.csv")
    if not rows:
        return False, ["CSV 无数据行，未真实运行"]

    meta = _read_json(base / "week10" / "experiment_meta.json")
    if meta is None:
        return False, ["缺 week10/experiment_meta.json"]

    meta_blockers = [
        str(item).strip()
        for item in meta.get("blockers", []) or []
        if str(item).strip()
    ]
    if allow_zero_cost:
        meta_blockers = [
            item
            for item in meta_blockers
            if "成本" not in item and "单价" not in item
        ]
    reasons.extend(meta_blockers)

    models = meta.get("models") or {}
    small_model = str(models.get("small") or "").strip()
    large_model = str(models.get("large") or "").strip()
    if not small_model or not large_model:
        reasons.append("未配置双模型（small/large 缺失）")
    elif small_model == large_model or not models.get("distinct", True):
        reasons.append("未配置两个不同模型（small == large）")

    metrics = meta.get("metrics") or {}
    pricing = meta.get("pricing") or {}
    csv_cost_total = sum(
        _float(row.get("baseline_cost_usd"))
        + _float(row.get("optimized_cost_usd"))
        for row in rows
    )
    meta_avg_costs = [
        _float(item.get("avg_cost_usd"))
        for item in metrics.values()
        if isinstance(item, dict)
    ]
    if not allow_zero_cost:
        reasons.extend(_pricing_issues(pricing))
        if csv_cost_total <= 0:
            reasons.append("平均成本为 0（CSV 成本列全为 0）")
        if meta_avg_costs and not any(cost > 0 for cost in meta_avg_costs):
            reasons.append("平均成本为 0（experiment_meta 所有配置均为 0）")

    cache = meta.get("cache") or {}
    cache_hit_rate = _float(cache.get("cache_hit_rate"))
    cache_metrics = metrics.get("cache") if isinstance(metrics, dict) else None
    metric_hit_rate = (
        _float(cache_metrics.get("cache_hit_rate"))
        if isinstance(cache_metrics, dict)
        else 0.0
    )
    if cache_hit_rate <= 0 or metric_hit_rate <= 0:
        reasons.append("缓存命中率为 0 或缺失")

    routing = meta.get("routing") or {}
    small_calls = int(_float(routing.get("small_model_calls")))
    large_calls = int(_float(routing.get("large_model_calls")))
    routing_metrics = (
        metrics.get("cache+route") if isinstance(metrics, dict) else None
    )
    route_model_calls = (
        routing_metrics.get("model_calls", {})
        if isinstance(routing_metrics, dict)
        else {}
    )
    metrics_show_both = (
        isinstance(route_model_calls, dict)
        and bool(small_model)
        and bool(large_model)
        and int(_float(route_model_calls.get(small_model))) > 0
        and int(_float(route_model_calls.get(large_model))) > 0
    )
    if (
        not routing.get("effective")
        or small_calls <= 0
        or large_calls <= 0
        or not metrics_show_both
    ):
        reasons.append("模型路由未生效（未同时调用 small 与 large 模型）")

    if (
        meta.get("qualified") is False
        and not reasons
        and not allow_zero_cost
    ):
        reasons.append("experiment_meta.qualified=false")

    unique_reasons = list(dict.fromkeys(reasons))
    return not unique_reasons, unique_reasons


def collect(
    root: str | Path = ROOT,
    *,
    allow_zero_cost: bool = False,
) -> list[dict[str, Any]]:
    base = Path(root)
    rows: list[dict[str, Any]] = []
    rows.extend(
        _week5_rows(_read(base / "week05" / "retrieval_eval.md"))
    )
    rows.extend(
        _week11_rows(_read(base / "week11" / "metrics_report.md"))
    )
    rows.extend(
        _week6_rows(_read(base / "week06" / "qa_eval_report.md"))
    )
    rows.extend(
        _week7_rows(_read(base / "week07" / "diagnosis_eval.md"))
    )
    rows.extend(
        _week7_passk_rows(_read(base / "week07" / "pass_k.md"))
    )

    pending = [
        ("Week 6 QA", "week06/qa_eval_report.md"),
        ("Week 7 诊断", "week07/diagnosis_eval.md"),
        ("Week 8 消融", "week08/eval_report.md"),
        ("Week 8 难例集", "week08/hard/eval_report.md"),
        ("Week 10 成本/延迟", "week10/cost_latency.csv"),
    ]
    for area, relative in pending:
        path = base / relative
        ready = False
        reason = ""
        if relative == "week10/cost_latency.csv":
            ready, reasons = week10_eligibility(
                base, allow_zero_cost=allow_zero_cost
            )
            reason = "；".join(reasons)
        elif path.exists():
            ready = bool(path.read_text(encoding="utf-8").strip())
        # Already reported row-by-row above; do not repeat the same artifact.
        if ready and any(row["artifact"] == relative for row in rows):
            continue
        value = "已生成" if ready else "待真实运行"
        if not ready and reason:
            value = f"待真实运行（{reason}）"
        rows.append(
            {
                "area": area,
                "artifact": relative,
                "metric": "完整评测结果",
                "value": value,
                "status": "ready" if ready else "pending",
            }
        )
    return rows


def render_markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Week 12 评测汇总",
        "",
        "| 领域 | 指标 | 数值 | 来源 | 状态 |",
        "|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['area']} | {row['metric']} | {row['value']} | "
            f"`{row['artifact']}` | {row['status']} |"
        )

    pending = [row for row in rows if row["status"] == "pending"]
    lines += [
        "",
        "## 待真实运行",
        "",
    ]
    if pending:
        for row in pending:
            lines.append(f"- {row['area']}：`{row['artifact']}`")
    else:
        lines.append("- 无")

    lines += [
        "",
        "> 说明：Week 5 / Week 11 的数字来自合成样例；Week 6 / Week 7 是真实运行结果；",
        "> Week 7 的 top-1 只来自单次运行；抖动见 `week07/pass_k.md`"
        "（同一套用例跑 3 次的 pass^3 低于单次平均）。",
        "> Week 7 的评测集已重做：关键词不再出现在日志里，"
        "退化基线（复印日志）top-1 = 0.0%，见 `week07/baseline_report.md`。",
        "> Week 8 主集两轮：准确率差异不显著（p ≈ 0.50），唯一稳定的差异是 improved 多约 14% 步数，"
        "见 `week08/README.md` 与 `week08/eval_runs/`；根目录 `eval_report.md` 为 run1（run2 报告在 "
        "2026-12-14 的误覆盖中丢失，原始 `eval_runs/run2.log` 仍在）。",
        "> Week 8 难例集（20 条）：v1 七轮 + v2 九轮（round 8–11、13–17；round 12 作废）。"
        "round 7 单轮 75.0% → 90.0%（p=0.053）；"
        "round 8 修夹具/判分词后两臂均 90.0%（p=1.0），+15.0 未复现；"
        "round 9 补 KB-107 写保护支路后 88.3% vs 91.7%（p=0.762），"
        "round 10 判分 v3 后两臂均 93.3%（p=1.0）；"
        "round 11 补 KB-107 时钟支路后 91.7% vs 90.0%（p=1.0）；"
        "round 13 判分 v4 语义裁决后 88.3% vs 93.3%（p=0.529）；"
        "round 14 hard01 夹具 v3 后 90.0% vs 95.0%（p=0.491）；"
        "round 15 KB-102 作用域后 90.0% vs 95.0%（p=0.491，机械 86.7% vs 93.3%）；"
        "round 16 hard17 夹具 v4 后两臂均 93.3%（p=1.0，机械 90.0% vs 93.3%），"
        "两臂剩余失败全部落在拒答边界，42 次可诊断试验两臂 0 失败；"
        "round 17 回退 KB-102 后原始 91.7% vs 96.7%（p=0.439）、有效 94.8% vs 96.7%（p=0.677），"
        "baseline 2 次 LLM 超时放大了原始差；hard14 回归消失（两臂 3/3），hard10 两臂 2/3。"
        "round 8–11、13–17 九轮都没有显著净改进，错误结构持续转移。"
        "试验层合并存在伪重复：ICC≈0.31–0.41，v1 case 层 13/20 vs 9/20（p=0.344），"
        "拒答 4/6 vs 2/6（p=0.567）；round 9 case 层 5/20 vs 4/20（McNemar p=1.0）；"
        "round 11 case 层 3/20 vs 6/20（McNemar p=0.375）；"
        "round 13 case 层 5/20 vs 3/20（McNemar p=0.625）；"
        "round 14 case 层 4/20 vs 3/20（McNemar p=1.0）；"
        "round 15 case 层 5/20 vs 3/20（McNemar p=0.688）；"
        "round 16 case 层 2/20 vs 2/20（McNemar p=1.0）；"
        "round 17 case 层 3/20 vs 2/20（McNemar p=1.0）。"
        "见 `week08/hard/audit/statistics_audit.md` 与 `kb107_hard06_fix.md`。",
    ]
    week10_rows = [
        row for row in rows if row["artifact"] == "week10/cost_latency.csv"
    ]
    week10_ready = bool(week10_rows) and all(
        row["status"] == "ready" for row in week10_rows
    )
    if week10_ready:
        lines.append(
            "> Week 10 ready：真实运行完成，`week10/experiment_meta.json` 记录了"
            "两个不同模型、各自输入/输出单价、缓存命中与路由调用；"
            "逐配置数字见 `week10/integration.md` 与 `week10/cost_latency.csv`。"
        )
    else:
        lines += [
            "> Week 10 保持 pending：真实运行尚未完成（前置条件见 "
            "`week10/README.md` 的 U2：两个不同模型、真实非零输入/输出单价）。"
            "即使 `week10/cost_latency.csv` 有数据行，若缺少 "
            "`week10/experiment_meta.json`、单价或平均成本为 0、缓存命中率为 0、"
            "模型路由未同时调用 small/large，`week12/eval_summary.py` 仍判 pending。",
        ]
    lines.append("")
    return "\n".join(lines)


def write_csv(path: str | Path, rows: list[dict[str, Any]]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Collect Week 5-11 evaluation artifacts."
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument(
        "--allow-zero-cost",
        action="store_true",
        help="Allow zero-cost Week 10 data to count as ready (off by default).",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    rows = collect(ROOT, allow_zero_cost=args.allow_zero_cost)
    if args.dry_run:
        for row in rows:
            print(
                f"{row['area']}: {row['metric']}={row['value']} "
                f"({row['status']})"
            )
        return 0

    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    (output / "eval_summary.md").write_text(
        render_markdown(rows), encoding="utf-8"
    )
    write_csv(output / "eval_table.csv", rows)
    print(f"Report: {output / 'eval_summary.md'}")
    print(f"CSV: {output / 'eval_table.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
