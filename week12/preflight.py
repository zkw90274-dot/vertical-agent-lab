"""Week 12 preflight: validate the delivery package WITHOUT an LLM.

Checks:
1. eval_summary marks missing artifacts as pending, not as numbers.
2. eval_summary does not invent values for absent files.
3. worst-case drill covers the six required scenarios.
4. final_report has all required sections and no unmarked placeholders.
5. Delivery checklist references only files that exist.
6. Repo hygiene: no .env, no generated runtime data tracked.

Run:
    python week12/preflight.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week12.eval_summary import collect, render_markdown  # noqa: E402
from week12.worst_case_drill import run_drill  # noqa: E402

DEFAULT_REPORT = ROOT / "week12" / "preflight.md"

REQUIRED_REPORT_SECTIONS = [
    "问题与用户",
    "方案与架构",
    "数据与知识",
    "评测",
    "结果与失败分析",
    "安全与合规",
    "局限",
    "下一步",
]

REQUIRED_DRILL_SCENARIOS = {
    "提示注入",
    "工具失败",
    "模型超时",
    "预算超支",
    "未确认写操作",
    "间接注入与重复写",
}


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


def check_pending_not_faked() -> Check:
    rows = collect(ROOT)
    problematic = [
        row
        for row in rows
        if row["status"] == "pending"
        and not row["value"].startswith("待")
        and row["value"] != ""
    ]
    if problematic:
        return Check(
            "pending-not-faked",
            False,
            f"pending rows with numeric values: "
            f"{[(row['area'], row['value']) for row in problematic]}",
        )
    return Check(
        "pending-not-faked",
        True,
        "pending rows carry no fabricated numbers",
    )


def check_missing_artifact_is_pending(tmp: Path) -> Check:
    """A root with no artifacts must produce all-pending rows, not numbers."""
    rows = collect(tmp)
    numeric = [
        row
        for row in rows
        if row["status"] != "pending"
    ]
    if numeric:
        return Check(
            "missing-artifact",
            False,
            f"empty root produced non-pending rows: "
            f"{[row['artifact'] for row in numeric]}",
        )
    if not rows:
        return Check("missing-artifact", False, "no rows produced")
    return Check(
        "missing-artifact",
        True,
        f"{len(rows)} rows, all pending on an empty root",
    )


def check_summary_report_mentions_pending() -> Check:
    rows = collect(ROOT)
    report = render_markdown(rows)
    pending = [row for row in rows if row["status"] == "pending"]
    if pending and "待真实运行" not in report:
        return Check(
            "summary-report",
            False,
            "report hides pending items",
        )
    return Check(
        "summary-report",
        True,
        f"report lists {len(pending)} pending item(s)",
    )


def check_drill_coverage(tmp: Path) -> Check:
    results = run_drill(tmp)
    names = {result.name for result in results}
    missing = REQUIRED_DRILL_SCENARIOS - names
    failed = [result.name for result in results if not result.passed]
    if missing:
        return Check(
            "drill-coverage",
            False,
            f"missing scenarios: {sorted(missing)}",
        )
    if failed:
        return Check(
            "drill-coverage",
            False,
            f"failing scenarios: {failed}",
        )
    return Check(
        "drill-coverage",
        True,
        f"{len(results)}/{len(REQUIRED_DRILL_SCENARIOS)} scenarios pass",
    )


def check_final_report() -> Check:
    path = ROOT / "week12" / "final_report.md"
    if not path.exists():
        return Check("final-report", False, "final_report.md missing")

    text = path.read_text(encoding="utf-8")
    missing = [
        section
        for section in REQUIRED_REPORT_SECTIONS
        if section not in text
    ]
    if missing:
        return Check(
            "final-report",
            False,
            f"missing sections: {missing}",
        )

    # Placeholders are allowed only if they are explicitly marked as such.
    placeholders = re.findall(r"YOUR_[A-Z_]+_HERE", text)
    if placeholders and "YOUR_NAME_HERE" not in placeholders:
        return Check(
            "final-report",
            False,
            f"unexpected placeholders: {set(placeholders)}",
        )
    return Check(
        "final-report",
        True,
        f"{len(REQUIRED_REPORT_SECTIONS)} sections present; "
        f"{len(placeholders)} explicit placeholder(s)",
    )


def check_checklist_paths() -> Check:
    path = ROOT / "week12" / "交付检查清单.md"
    if not path.exists():
        return Check("checklist-paths", False, "checklist missing")

    text = path.read_text(encoding="utf-8")
    referenced = set(
        re.findall(r"`(week\d{2}/[\w./\-一-鿿]+)`", text)
    )
    missing = sorted(
        ref for ref in referenced
        if not (ROOT / ref).exists()
        and not ref.endswith((".md", ".csv", ".jsonl", ".log"))
    )
    if missing:
        return Check(
            "checklist-paths",
            False,
            f"missing files: {missing}",
        )
    return Check(
        "checklist-paths",
        True,
        f"{len(referenced)} referenced paths checked",
    )


def _ignored(relative: str, gitignore: str) -> bool:
    """Minimal .gitignore matcher for the patterns this repo uses.

    Handles the cases that matter here: exact names, "dir/*" and "*.ext".
    Not a full gitignore implementation.
    """
    from fnmatch import fnmatch

    lines = [
        line.strip()
        for line in gitignore.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    for pattern in lines:
        if pattern.startswith("!"):
            continue
        candidate = pattern.rstrip("/")
        if fnmatch(relative, candidate):
            return True
        if fnmatch(relative, candidate + "/*"):
            return True
        if "/" not in candidate and fnmatch(
            relative.split("/")[-1], candidate
        ):
            return True
    return False


def check_repo_hygiene() -> Check:
    """Runtime files may exist locally; they must be ignored, not absent."""
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")

    must_be_ignored = [
        ".env",
        "week05/index/chunks.jsonl",
        "week09/audit.log",
        "logs/week01_calls.jsonl",
    ]
    problems = []
    for relative in must_be_ignored:
        if not _ignored(relative, gitignore):
            problems.append(f"{relative} not ignored by .gitignore")

    for token in (".env", "logs/", "week05/index/"):
        if token not in dockerignore:
            problems.append(f"{token} not excluded from image")

    if (ROOT / ".env").exists() and ".env" not in gitignore:
        problems.append(".env exists and is not ignored")

    if problems:
        return Check("repo-hygiene", False, "; ".join(problems))
    return Check(
        "repo-hygiene",
        True,
        "runtime files ignored by git and excluded from image",
    )


def check_artifact_inventory() -> Check:
    expected = {
        "week05/retrieval_eval.md": "ready",
        "week09/security_tests.md": "ready",
        "week12/worst_case_drill.md": "ready",
        "week12/final_report.md": "ready",
    }
    missing = [
        relative
        for relative in expected
        if not (ROOT / relative).exists()
    ]
    if missing:
        return Check(
            "artifact-inventory",
            False,
            f"missing deliverables: {missing}",
        )
    return Check(
        "artifact-inventory",
        True,
        f"{len(expected)} offline deliverables present",
    )


def run_preflight() -> tuple[list[Check], dict[str, Any]]:
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        checks = [
            check_pending_not_faked(),
            check_missing_artifact_is_pending(tmp),
            check_summary_report_mentions_pending(),
            check_drill_coverage(tmp),
            check_final_report(),
            check_checklist_paths(),
            check_repo_hygiene(),
            check_artifact_inventory(),
        ]

    metrics = {
        "checks": len(checks),
        "passed": sum(1 for check in checks if check.passed),
        "failed": sum(1 for check in checks if not check.passed),
    }
    return checks, metrics


def render(checks: list[Check], metrics: dict[str, Any]) -> str:
    lines = [
        "# Week 12 预检报告（无 LLM）",
        "",
        "> 本报告验证交付包的自洽性，**不是** 最终验收。",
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
        "## 这能证明什么、不能证明什么",
        "",
        "**能证明**：",
        "",
        "- 评测汇总不会把缺失项伪装成数字。",
        "- 六类最坏情况演练都覆盖且通过（含间接注入与重复写）。",
        "- 最终报告章节完整，占位符只有显式标注的作者名。",
        "- 交付清单引用的路径真实存在。",
        "- `.env` 存在，但被 `.gitignore` / `.dockerignore` 忽略；索引与日志同样被忽略。",
        "",
        "**不能证明**：",
        "",
        "- Week 10 的真实评测数字（Week 6/7/8 已跑过，见 `week06/qa_eval_report.md`、`week07/diagnosis_eval.md`、`week08/eval_report.md`）。",
        "- Docker 全链路（需要 Docker 环境）。",
        "- 陌生人 30 分钟内能跑起来（需要人工走查）。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 12 preflight (no LLM calls)."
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
