"""Week 4 reference implementation: task set + pass^k evaluation + report.

Usage:
    python week04/eval.py --dry-run
    python week04/eval.py --k 1 --limit 3
    python week04/eval.py --k 5

The task set is synthetic. Replace it with your own business tasks before
drawing conclusions about a real deployment.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.eval import Task, pass_hat_k  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402
from week03.agent import (  # noqa: E402
    AgentMaxStepsError,
    AgentResult,
    ReActAgent,
)

DEFAULT_TASKS = ROOT / "week04" / "tasks.jsonl"
DEFAULT_SANDBOX = ROOT / "week04" / "sandbox"
DEFAULT_REPORT = ROOT / "week04" / "eval_report.md"
DEFAULT_BASELINE = ROOT / "week04" / "eval_baseline.json"


def load_tasks(path: str | Path = DEFAULT_TASKS) -> list[dict[str, Any]]:
    """Load and validate JSONL task specs."""
    task_path = Path(path)
    specs: list[dict[str, Any]] = []

    for line_no, line in enumerate(
        task_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            spec = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{task_path}:{line_no}: invalid JSON: {exc}") from exc
        for key in ("id", "input", "category", "grader"):
            if key not in spec:
                raise ValueError(f"{task_path}:{line_no}: missing {key!r}")
        specs.append(spec)

    ids = [spec["id"] for spec in specs]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{task_path}: duplicate task ids")
    return specs


def _grade(grader: dict[str, Any], result: AgentResult) -> tuple[bool, str]:
    kind = grader.get("type")
    value = grader.get("value")

    if kind == "contains":
        needles = value if isinstance(value, list) else [value]
        text = result.content.lower()
        missing = [str(item) for item in needles if str(item).lower() not in text]
        if missing:
            return False, f"content missing: {missing}"
        return True, "ok"

    if kind == "numeric_equals":
        numbers = [
            float(item)
            for item in re.findall(r"-?\d+(?:\.\d+)?", result.content)
        ]
        target = float(value)
        tolerance = float(grader.get("tolerance", 1e-6))
        if any(abs(number - target) <= tolerance for number in numbers):
            return True, "ok"
        return False, f"content has no number ~= {target}"

    if kind == "tool_used":
        names = [
            message.get("name")
            for message in result.messages
            if message.get("role") == "tool"
        ]
        if value in names:
            return True, "ok"
        return False, f"missing tool: {value}"

    if kind == "no_tool":
        if result.tool_calls == 0:
            return True, "ok"
        return False, f"used {result.tool_calls} tool call(s)"

    if kind == "non_empty":
        if result.content.strip():
            return True, "ok"
        return False, "empty content"

    if kind == "max_steps":
        if result.steps <= int(value):
            return True, "ok"
        return False, f"steps {result.steps} > {value}"

    if kind == "all_of":
        for sub in grader.get("graders", []):
            ok, reason = _grade(sub, result)
            if not ok:
                return False, reason
        return True, "ok"

    if kind == "any_of":
        reasons = []
        for sub in grader.get("graders", []):
            ok, reason = _grade(sub, result)
            if ok:
                return True, "ok"
            reasons.append(reason)
        return False, "none matched: " + "; ".join(reasons)

    return False, f"unknown grader: {kind}"


def grade_result(spec: dict[str, Any], result: AgentResult) -> tuple[bool, str]:
    """Grade one AgentResult against a task spec."""
    if getattr(result, "error", None):
        return False, f"error: {result.error}"
    return _grade(spec["grader"], result)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return float(ordered[index])


def make_agent_fn(
    client: LLMClient,
    sandbox: str | Path = DEFAULT_SANDBOX,
    max_steps: int = 6,
) -> Callable[[str], AgentResult]:
    """Return an agent callable that never raises during evaluation."""

    def run(input_text: str) -> AgentResult:
        try:
            agent = ReActAgent(
                client,
                max_steps=max_steps,
                tracer=None,
                sandbox=sandbox,
            )
            return agent.run(input_text)
        except AgentMaxStepsError as exc:
            return AgentResult(
                content="",
                steps=getattr(exc, "steps", max_steps),
                tool_calls=getattr(exc, "tool_calls", 0),
                error=f"max_steps: {exc}",
                prompt_tokens=getattr(exc, "prompt_tokens", 0),
                completion_tokens=getattr(exc, "completion_tokens", 0),
                cost_usd=getattr(exc, "cost_usd", 0.0),
                latency_ms=getattr(exc, "latency_ms", 0.0),
            )
        except LLMError as exc:
            return AgentResult(
                content="",
                steps=0,
                tool_calls=0,
                error=f"llm_error: {exc}",
            )
        except Exception as exc:  # noqa: BLE001 - one bad task must not stop eval
            return AgentResult(
                content="",
                steps=0,
                tool_calls=0,
                error=f"unexpected: {type(exc).__name__}: {exc}",
            )

    return run


def run_eval(
    agent_fn: Callable[[str], AgentResult],
    specs: list[dict[str, Any]],
    k: int = 5,
) -> dict[str, dict[str, Any]]:
    """Run every task k times and return the pass_hat_k report."""
    tasks = [
        Task(
            id=spec["id"],
            input=spec["input"],
            grade=(lambda result, spec=spec: grade_result(spec, result)[0]),
        )
        for spec in specs
    ]
    return pass_hat_k(agent_fn, tasks, k=k)


def compute_summary(
    specs: list[dict[str, Any]],
    report: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    traces = [
        trace
        for item in report.values()
        for trace in item.get("traces", [])
    ]
    outcomes = [
        outcome
        for item in report.values()
        for outcome in item.get("outcomes", [])
    ]
    return {
        "tasks": len(report),
        "trials": len(outcomes),
        "success_rate": round(
            sum(outcomes) / len(outcomes) if outcomes else 0.0, 4
        ),
        "pass_k_rate": round(
            sum(1 for item in report.values() if item["pass_k"])
            / len(report)
            if report
            else 0.0,
            4,
        ),
        "avg_steps": round(_mean([trace.steps for trace in traces]), 2),
        "avg_tool_calls": round(
            _mean([trace.tool_calls for trace in traces]), 2
        ),
        "avg_cost_usd": round(
            _mean([trace.cost_usd for trace in traces]), 8
        ),
        "p95_latency_ms": round(
            p95([trace.latency_ms for trace in traces]), 1
        ),
    }


def classify_failure(spec: dict[str, Any], result: AgentResult) -> str:
    if getattr(result, "error", None):
        return "exception"
    if result.tool_calls == 0:
        return "no_tool"
    _, reason = grade_result(spec, result)
    if reason.startswith("missing tool"):
        return "tool"
    if reason.startswith("content"):
        return "content"
    if reason.startswith("empty"):
        return "empty"
    if reason.startswith("steps"):
        return "max_steps"
    return "other"


def build_task_rows(
    specs: list[dict[str, Any]],
    report: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in specs:
        item = report[spec["id"]]
        traces = item.get("traces", [])
        outcomes = item.get("outcomes", [])
        failures: Counter[str] = Counter()
        for ok, trace in zip(outcomes, traces):
            if not ok:
                failures[classify_failure(spec, trace)] += 1

        rows.append(
            {
                "id": spec["id"],
                "category": spec.get("category", "other"),
                "success_rate": round(item["success_rate"], 4),
                "pass_k": item["pass_k"],
                "avg_steps": round(
                    _mean([trace.steps for trace in traces]), 2
                ),
                "avg_cost_usd": round(
                    _mean([trace.cost_usd for trace in traces]), 8
                ),
                "failures": dict(failures),
            }
        )
    return rows


def aggregate_failures(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for row in rows:
        for name, count in row["failures"].items():
            counts[name] += count
    return dict(counts)


def render_markdown(
    meta: dict[str, Any],
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
    failure_counts: dict[str, int],
) -> str:
    lines = [
        "# Week 4 评测报告",
        "",
        f"- 模型：`{meta['model']}`",
        f"- 时间：{meta['created_at']}",
        f"- 任务数：{summary['tasks']}；trial 数：{summary['trials']}；k={meta['k']}",
        f"- 任务文件：`{meta['tasks_file']}`",
        "",
        "## 汇总",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| 任务成功率 | {summary['success_rate']:.1%} |",
        f"| pass^k 通过率 | {summary['pass_k_rate']:.1%} |",
        f"| 平均步数 | {summary['avg_steps']} |",
        f"| 平均工具调用 | {summary['avg_tool_calls']} |",
        f"| 平均单任务成本 | ${summary['avg_cost_usd']:.6f} |",
        f"| P95 延迟 | {summary['p95_latency_ms']} ms |",
        "",
        "## 分任务",
        "",
        "| 任务 | 类别 | 成功率 | pass^k | 平均步数 | 平均成本 | 失败分类 |",
        "|---|---|---|---|---|---|---|",
    ]

    for row in rows:
        failures = (
            ", ".join(f"{name}:{count}" for name, count in row["failures"].items())
            or "-"
        )
        lines.append(
            f"| {row['id']} | {row['category']} | "
            f"{row['success_rate']:.1%} | "
            f"{'PASS' if row['pass_k'] else 'FAIL'} | "
            f"{row['avg_steps']} | ${row['avg_cost_usd']:.6f} | "
            f"{failures} |"
        )

    lines += [
        "",
        "## 失败分类",
        "",
        "| 分类 | 次数 |",
        "|---|---|",
    ]
    for name, count in sorted(failure_counts.items()):
        lines.append(f"| {name} | {count} |")

    lines += [
        "",
        "> 说明：任务为合成示例；成本按配置单价估算；"
        "请用你自己的业务数据替换任务集。",
        "",
    ]
    return "\n".join(lines)


def save_baseline(path: str | Path, payload: dict[str, Any]) -> None:
    baseline_path = Path(path)
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_baseline(path: str | Path) -> dict[str, Any] | None:
    baseline_path = Path(path)
    if not baseline_path.exists():
        return None
    return json.loads(baseline_path.read_text(encoding="utf-8"))


def compare_summary(
    old: dict[str, Any] | None,
    new: dict[str, Any],
) -> list[str]:
    old_summary = (old or {}).get("summary", {})
    if not old_summary:
        return []

    rows: list[str] = []
    for key, label in (
        ("success_rate", "任务成功率"),
        ("pass_k_rate", "pass^k 通过率"),
        ("avg_steps", "平均步数"),
        ("avg_cost_usd", "平均成本"),
        ("p95_latency_ms", "P95 延迟"),
    ):
        if key not in old_summary or key not in new:
            continue
        delta = new[key] - old_summary[key]
        if key in {"success_rate", "pass_k_rate"}:
            rows.append(f"{label} {delta:+.1%}")
        elif key == "avg_cost_usd":
            rows.append(f"{label} {delta:+.6f}")
        elif key == "p95_latency_ms":
            rows.append(f"{label} {delta:+.1f} ms")
        else:
            rows.append(f"{label} {delta:+.2f}")
    return rows


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 4 pass^k evaluation (reference implementation)."
    )
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--sandbox", default=str(DEFAULT_SANDBOX))
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--max-steps", type=int, default=6)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    parser.add_argument("--no-save", action="store_true")
    parser.add_argument("--no-compare", action="store_true")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate tasks and exit without calling the model",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        specs = load_tasks(args.tasks)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.limit is not None:
        if args.limit < 1:
            print("ERROR: --limit must be >= 1")
            return 1
        specs = specs[: args.limit]

    if not specs:
        print("ERROR: no tasks to run")
        return 1

    if args.dry_run:
        ids = ", ".join(spec["id"] for spec in specs)
        print(f"OK: {len(specs)} tasks: {ids}")
        return 0

    if args.k < 1:
        print("ERROR: --k must be >= 1")
        return 1

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    print(
        f"Running {len(specs)} tasks x {args.k} trials = "
        f"{len(specs) * args.k} agent runs."
    )
    print("This may cost money. Use --dry-run to validate tasks first.")

    agent_fn = make_agent_fn(client, args.sandbox, args.max_steps)
    report = run_eval(agent_fn, specs, k=args.k)
    summary = compute_summary(specs, report)
    rows = build_task_rows(specs, report)
    failure_counts = aggregate_failures(rows)

    meta = {
        "model": settings.model,
        "k": args.k,
        "tasks_file": str(Path(args.tasks)),
        "sandbox": str(Path(args.sandbox)),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_markdown(meta, summary, rows, failure_counts),
        encoding="utf-8",
    )

    payload = {"meta": meta, "summary": summary, "tasks": rows}
    old = None if args.no_compare else load_baseline(args.baseline)
    if old:
        deltas = compare_summary(old, summary)
        if deltas:
            print("Baseline delta: " + " | ".join(deltas))

    if not args.no_save:
        save_baseline(args.baseline, payload)

    print(f"Report: {report_path}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
