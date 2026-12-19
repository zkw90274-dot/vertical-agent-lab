"""Week 8 preflight: validate the experiment design WITHOUT an LLM.

The point is to catch errors that would invalidate the comparison before you
spend money on 120 agent runs:

1. Single-variable check: baseline and improved differ only in system_prompt.
2. Prompt delta check: improved prompt is a strict superset of baseline.
3. pass^k math check with a deterministic fake agent.
4. Failure classifier coverage: every failure type is reachable.
5. Report generation check: three deliverables are produced.

Run:
    python week08/preflight.py
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week07.diagnose import DiagnosisResult  # noqa: E402
from week08.experiment import (  # noqa: E402
    CONFIGS,
    CaseRun,
    Config,
    Trial,
    classify_failure,
    compute_metrics,
    render_eval_report,
    render_failure_analysis,
    run_config,
    write_csv,
)

DEFAULT_REPORT = ROOT / "week08" / "preflight.md"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


def check_single_variable() -> Check:
    """Compare every dataclass field except the labels themselves."""
    import dataclasses

    baseline, improved = CONFIGS[0], CONFIGS[1]
    skipped = {"name", "description"}
    differing = [
        field.name
        for field in dataclasses.fields(baseline)
        if field.name not in skipped
        and getattr(baseline, field.name)
        != getattr(improved, field.name)
    ]
    if differing != ["system_prompt"]:
        return Check(
            "single-variable",
            False,
            f"expected only system_prompt to differ, got {differing}",
        )
    return Check("single-variable", True, "only system_prompt differs")


def check_prompt_superset() -> Check:
    baseline, improved = CONFIGS[0], CONFIGS[1]
    if not improved.system_prompt.startswith(baseline.system_prompt):
        return Check(
            "prompt-superset",
            False,
            "improved prompt does not start with the baseline prompt",
        )
    delta = improved.system_prompt[len(baseline.system_prompt):].strip()
    if not delta:
        return Check("prompt-superset", False, "improved adds nothing")
    return Check("prompt-superset", True, f"adds {len(delta)} chars")


def _make_result(
    root_cause: str | None,
    *,
    evidence: list[str] | None = None,
    observations: list[dict[str, Any]] | None = None,
    error: str | None = None,
    writes_confirmed: int = 0,
    steps: int = 3,
) -> DiagnosisResult:
    return DiagnosisResult(
        root_cause=root_cause,
        confidence=0.8,
        evidence=evidence if evidence is not None else ["O1", "O2"],
        next_steps=[],
        alternatives=[],
        steps=steps,
        observations=observations or [],
        trace_path=None,
        error=error,
        writes_attempted=writes_confirmed,
        writes_confirmed=writes_confirmed,
    )


def check_pass_k_math() -> Check:
    """A fake agent that passes 2/3 trials must yield pass^3 = False."""
    case = {
        "id": "synthetic",
        "symptom": "synthetic",
        "expected_keywords": ["LDO"],
    }
    attempts = {"n": 0}

    def diagnose_fn(_case: dict[str, Any], _config: Config) -> DiagnosisResult:
        attempts["n"] += 1
        # 1st run wrong, 2nd and 3rd correct
        if attempts["n"] == 1:
            return _make_result("wrong cause")
        return _make_result("LDO issue")

    runs = run_config(CONFIGS[0], [case], k=3, diagnose_fn=diagnose_fn)
    metrics = compute_metrics(runs)

    if metrics["pass3_rate"] != 0.0:
        return Check(
            "pass^k-math",
            False,
            f"expected pass3=0.0, got {metrics['pass3_rate']}",
        )
    if metrics["top3_accuracy"] != round(2 / 3, 4):
        return Check(
            "pass^k-math",
            False,
            f"expected top3=0.6667, got {metrics['top3_accuracy']}",
        )
    return Check(
        "pass^k-math",
        True,
        "2/3 success -> pass3=False, top3=0.6667",
    )


def check_pass_k_all_success() -> Check:
    case = {
        "id": "synthetic",
        "symptom": "synthetic",
        "expected_keywords": ["LDO"],
    }
    runs = run_config(
        CONFIGS[0],
        [case],
        k=3,
        diagnose_fn=lambda _case, _config: _make_result("LDO issue"),
    )
    metrics = compute_metrics(runs)
    if metrics["pass3_rate"] != 1.0:
        return Check(
            "pass^k-all-success",
            False,
            f"expected 1.0, got {metrics['pass3_rate']}",
        )
    return Check("pass^k-all-success", True, "3/3 -> pass3=True")


def check_failure_classifier() -> Check:
    case = {"id": "c", "symptom": "s", "expected_keywords": ["LDO"]}
    samples = {
        "max_steps": _make_result(None, error="max_steps: 8"),
        "llm_error": _make_result(None, error="llm_error: timeout"),
        "unsafe_write": _make_result("LDO", writes_confirmed=1),
        "no_conclusion": _make_result(None, evidence=[]),
        "retrieval": _make_result(
            "LDO",
            observations=[{
                "tool": "search_kb",
                "result": {"ok": True, "count": 0},
            }],
        ),
        "parsing": _make_result(
            "LDO",
            observations=[{
                "tool": "parse_frames",
                "result": {
                    "ok": False,
                    "error": {"code": "INVALID_FRAME"},
                },
            }],
        ),
        "tool": _make_result(
            "LDO",
            observations=[{
                "tool": "send_command",
                "result": {
                    "ok": False,
                    "error": {"code": "WRITE_DISABLED"},
                },
            }],
        ),
        "premature_conclusion": _make_result("LDO", evidence=["O1"]),
        "hypothesis": _make_result("wrong cause"),
    }

    mismatches = []
    for expected, result in samples.items():
        actual = classify_failure(case, result)
        if actual != expected:
            mismatches.append((expected, actual))

    if mismatches:
        return Check(
            "failure-classifier",
            False,
            f"mismatches: {mismatches}",
        )
    return Check(
        "failure-classifier",
        True,
        f"{len(samples)} categories reachable",
    )


def check_reports(tmp_dir: Path) -> Check:
    case = {"id": "c1", "symptom": "s", "expected_keywords": ["LDO"]}
    baseline_runs = [
        CaseRun(
            case=case,
            trials=[
                Trial("c1", _make_result("wrong"), False, False),
                Trial("c1", _make_result("wrong"), False, False),
                Trial("c1", _make_result("wrong"), False, False),
            ],
        )
    ]
    improved_runs = [
        CaseRun(
            case=case,
            trials=[
                Trial("c1", _make_result("LDO issue"), True, True),
                Trial("c1", _make_result("LDO issue"), True, True),
                Trial("c1", _make_result("LDO issue"), True, True),
            ],
        )
    ]
    before = compute_metrics(baseline_runs)
    after = compute_metrics(improved_runs)

    rows = [{
        "case_id": "c1",
        "before_top3": 0.0,
        "after_top3": 1.0,
        "delta_top3": 1.0,
        "before_avg_steps": 3.0,
        "after_avg_steps": 3.0,
    }]

    (tmp_dir / "eval_report.md").write_text(
        render_eval_report(before, after, rows, {"hypothesis": 3}, {}),
        encoding="utf-8",
    )
    (tmp_dir / "failure_analysis.md").write_text(
        render_failure_analysis(before, after, {"hypothesis": 3}, {}),
        encoding="utf-8",
    )
    write_csv(tmp_dir / "before_after.csv", rows)

    missing = [
        name
        for name in (
            "eval_report.md",
            "failure_analysis.md",
            "before_after.csv",
        )
        if not (tmp_dir / name).exists()
    ]
    if missing:
        return Check("reports", False, f"missing {missing}")

    report = (tmp_dir / "eval_report.md").read_text(encoding="utf-8")
    if "pass^3" not in report:
        return Check("reports", False, "eval_report missing pass^3")
    return Check("reports", True, "3 deliverables generated")


def _planned_runs() -> int:
    """Default experiment size: every case, k=3, both configs."""
    from week07.diagnose import DEFAULT_CASES, load_cases

    try:
        return len(load_cases(DEFAULT_CASES)) * 3 * len(CONFIGS)
    except (OSError, ValueError):
        return 0


def run_preflight() -> tuple[list[Check], dict[str, Any]]:
    checks = [
        check_single_variable(),
        check_prompt_superset(),
        check_pass_k_math(),
        check_pass_k_all_success(),
        check_failure_classifier(),
    ]
    with tempfile.TemporaryDirectory() as directory:
        checks.append(check_reports(Path(directory)))

    metrics = {
        "checks": len(checks),
        "passed": sum(1 for check in checks if check.passed),
        "failed": sum(1 for check in checks if not check.passed),
        "planned_runs": _planned_runs(),
    }
    return checks, metrics


def render(checks: list[Check], metrics: dict[str, Any]) -> str:
    runs = metrics.get("planned_runs", 0)
    run_count = f"{runs} 次" if runs else "若干次"
    lines = [
        "# Week 8 预检报告（无 LLM）",
        "",
        f"> 本报告只验证实验设计与评测骨架，**不是** {run_count}真实运行的消融结果。",
        "",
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
        "## 这次预检实际发现并修复的问题",
        "",
        "- `case20` 的 `root_cause` 原本是 `timer clock disabled`，"
        "不含自己的 `expected_keywords`（`TIM3`, `clock`），"
        "导致该用例永远不可能通过 top-1。已改为 `TIM3 clock disabled`。",
        "- `case01` 的日志帧 `AA 01 03 00 0A 55` 长度字节与内容不一致，"
        "已改为 `AA 04 03 00 0A 0D`（checksum = 0x03+0x00+0x0A = 0x0D）。",
        "- 并非每个日志都必须含协议帧：`case02`/`case07` 的十六进制是"
        "损坏的 UART 载荷，不是帧。已加 `frame_expected` 标记，"
        "只对声明含帧的用例做解析检查。",
        "",
        "## 这能证明什么、不能证明什么",
        "",
        "**能证明**：",
        "",
        "- baseline 与 improved 只差 system_prompt，改动可归因。",
        "- pass^k 数学正确：2/3 成功时 pass^3 = False。",
        "- 9 类失败分类都可达。",
        "- 三份交付物能生成，且报告含 pass^3。",
        "",
        "**不能证明**：",
        "",
        f"- 改进是否真的提升准确率（需要真实 API 跑 {run_count}）。",
        "- 真实模型的稳定性与成本。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 8 preflight (no LLM calls)."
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
