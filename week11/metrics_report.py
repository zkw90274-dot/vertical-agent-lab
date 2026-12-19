"""Generate a daily metrics report from the Week 11 service trace log.

Run:
    python week11/metrics_report.py
    python week11/metrics_report.py --log week11/sample_service.log
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG = ROOT / "logs" / "week11_service.jsonl"
DEFAULT_REPORT = ROOT / "week11" / "metrics_report.md"


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def load_records(path: str | Path) -> list[dict[str, Any]]:
    log_path = Path(path)
    if not log_path.exists():
        raise FileNotFoundError(f"log not found: {log_path}")
    records = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    return records


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    requests = len(records)
    errors = sum(1 for record in records if record.get("error"))
    refusals = sum(
        1
        for record in records
        if not record.get("error") and not record.get("sufficient")
    )
    answered = max(0, requests - errors - refusals)
    total_cost = sum(
        float(record.get("cost_usd") or 0.0) for record in records
    )
    latencies = [
        float(record.get("latency_ms") or 0.0) for record in records
    ]
    return {
        "requests": requests,
        "answered": answered,
        "errors": errors,
        "refusals": refusals,
        "success_rate": round(
            answered / requests if requests else 0.0, 4
        ),
        "error_rate": round(
            errors / requests if requests else 0.0, 4
        ),
        "refusal_rate": round(
            refusals / requests if requests else 0.0, 4
        ),
        "avg_cost_usd": round(
            total_cost / requests if requests else 0.0, 8
        ),
        "p95_latency_ms": round(_p95(latencies), 1),
    }


def render_report(
    source: str,
    summary: dict[str, Any],
    records: list[dict[str, Any]],
) -> str:
    errors = Counter(
        record.get("error") for record in records if record.get("error")
    )
    lines = [
        "# Week 11 服务指标报告",
        "",
        f"- 数据源：`{source}`",
        f"- 请求数：{summary['requests']}",
        "",
        "## 汇总",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| 已回答 | {summary['answered']} |",
        f"| 拒答 | {summary['refusals']} |",
        f"| 错误 | {summary['errors']} |",
        f"| 成功率 | {summary['success_rate']:.1%} |",
        f"| 错误率 | {summary['error_rate']:.1%} |",
        f"| 拒答率 | {summary['refusal_rate']:.1%} |",
        f"| 平均成本 | ${summary['avg_cost_usd']:.6f} |",
        f"| P95 延迟 | {summary['p95_latency_ms']} ms |",
        "",
        "## 错误分类",
        "",
        "| 错误 | 次数 |",
        "|---|---|",
    ]
    if errors:
        for error, count in errors.most_common():
            lines.append(f"| {error} | {count} |")
    else:
        lines.append("| - | 0 |")

    lines += [
        "",
        "## 最近请求",
        "",
        "| trace_id | sufficient | 引用数 | 成本 | 延迟 | 错误 |",
        "|---|---|---|---|---|---|",
    ]
    for record in records[-10:]:
        lines.append(
            f"| {record.get('trace_id')} | "
            f"{record.get('sufficient')} | "
            f"{record.get('citation_count', 0)} | "
            f"${float(record.get('cost_usd') or 0):.6f} | "
            f"{record.get('latency_ms', 0)} ms | "
            f"{record.get('error') or '-'} |"
        )

    lines += [
        "",
        "> 说明：本报告由 trace JSONL 生成；sample_service.log 是合成样例。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a Week 11 metrics report."
    )
    parser.add_argument("--log", default=str(DEFAULT_LOG))
    parser.add_argument("--out", default=str(DEFAULT_REPORT))
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        records = load_records(args.log)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    summary = summarize(records)
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.dry_run:
        return 0

    report = render_report(args.log, summary, records)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
    print(f"Report: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
