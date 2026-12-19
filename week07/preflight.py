"""Week 7 preflight: validate cases, labels, tools and state machine WITHOUT an LLM.

This does not replace the real diagnostic evaluation. It catches the failures
that would make the real run meaningless:

1. Label consistency: every root_cause must pass its own expected keywords.
2. Log presence and size.
3. KB reachability: the expected KB entry must be the top match.
4. Frame parseability where the log contains hex.
5. State machine: conclude before verify must be rejected.
6. Write guard: send_command must be blocked by default.

Run:
    python week07/preflight.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week07.diagnose import DEFAULT_CASES, load_cases  # noqa: E402
from week07.tools import (  # noqa: E402
    DEFAULT_KB,
    DEFAULT_LOG_DIR,
    parse_frames,
    send_command,
    make_tools,
    execute_tool,
)

DEFAULT_REPORT = ROOT / "week07" / "preflight.md"
HEX_RE = re.compile(r"(?:[0-9A-F]{2}\s+){2,}[0-9A-F]{2}")


@dataclass
class Check:
    case_id: str
    name: str
    passed: bool
    detail: str = ""


def load_kb(path: str | Path = DEFAULT_KB) -> dict[str, dict[str, Any]]:
    entries = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            entry = json.loads(line)
            entries[entry["id"]] = entry
    return entries


def check_label(case: dict[str, Any]) -> Check:
    keywords = case.get("expected_keywords", [])
    if case.get("should_refuse"):
        if keywords:
            return Check(
                case["id"],
                "label",
                False,
                "should_refuse case must not carry expected_keywords",
            )
        return Check(case["id"], "label", True, "refusal case")
    if not keywords:
        return Check(case["id"], "label", False, "no expected_keywords")
    missing = [
        keyword
        for keyword in keywords
        if keyword.lower() not in case["root_cause"].lower()
    ]
    if missing:
        return Check(
            case["id"],
            "label",
            False,
            f"root_cause does not contain {missing}; this case can never pass",
        )
    return Check(case["id"], "label", True)


def check_leak(case: dict[str, Any]) -> Check:
    """An expected keyword must not appear in the input the agent can read.

    If it does, echoing the log or the symptom scores a hit and the case
    measures copying rather than diagnosis.

    A case may exempt a topic word it deliberately grades on, with a
    written reason. The exemption is explicit rather than silent so the
    report shows which keyword skipped the check and why.
    """
    exempt = {item.lower() for item in case.get("leak_exempt", [])}
    keywords = [
        keyword
        for keyword in (
            *case.get("expected_keywords", []),
            *case.get("accept_keywords", []),
        )
        if keyword.lower() not in exempt
    ]
    if not keywords:
        if exempt:
            return Check(
                case["id"],
                "leak",
                True,
                f"exempted: {sorted(exempt)}",
            )
        return Check(case["id"], "leak", True, "no keywords to leak")

    path = DEFAULT_LOG_DIR / case["log_file"]
    log_text = path.read_text(encoding="utf-8").lower() if path.exists() else ""
    symptom = str(case.get("symptom", "")).lower()

    leaked = []
    for keyword in keywords:
        needle = keyword.lower()
        if needle in log_text:
            leaked.append(f"{keyword} (log)")
        if needle in symptom:
            leaked.append(f"{keyword} (symptom)")
    if leaked:
        return Check(
            case["id"],
            "leak",
            False,
            f"expected keyword appears in input: {leaked}",
        )
    if exempt:
        reason = case.get("leak_exempt_reason", "no reason given")
        return Check(
            case["id"],
            "leak",
            True,
            f"exempted: {sorted(exempt)} ({reason})",
        )
    return Check(case["id"], "leak", True)


def check_log(case: dict[str, Any]) -> Check:
    path = DEFAULT_LOG_DIR / case["log_file"]
    if not path.exists():
        return Check(case["id"], "log", False, f"missing {path}")
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) < 3:
        return Check(case["id"], "log", False, f"only {len(lines)} lines")
    return Check(case["id"], "log", True, f"{len(lines)} lines")


def check_kb(case: dict[str, Any], kb: dict[str, dict[str, Any]]) -> Check:
    expected = case.get("expected_kb")
    if not expected:
        return Check(case["id"], "kb", True, "no KB expected (acceptable)")

    # A case may accept several equivalent entries (same physical fix).
    accepted = [expected] if isinstance(expected, str) else list(expected)
    missing = [item for item in accepted if item not in kb]
    if missing:
        return Check(case["id"], "kb", False, f"KB entry {missing} missing")

    tools = make_tools(DEFAULT_LOG_DIR / case["log_file"])
    query = " ".join(
        [case["symptom"], " ".join(case.get("expected_keywords", []))]
    )
    result = execute_tool(tools, "search_kb", {"query": query, "top_k": 3})
    if not result.get("ok"):
        return Check(case["id"], "kb", False, f"search failed: {result}")

    matches = result.get("matches", [])
    ids = [match["id"] for match in matches]
    hit = next((item for item in accepted if item in ids), None)
    if hit is None:
        return Check(
            case["id"],
            "kb",
            False,
            f"none of {accepted} in top-3: {ids}",
        )
    rank = ids.index(hit) + 1
    return Check(case["id"], "kb", True, f"{hit} at rank {rank}")


def check_frames(case: dict[str, Any]) -> Check:
    """Only cases marked frame_expected must contain a parseable frame.

    Other logs may contain arbitrary hex bytes (e.g. corrupted UART payload),
    which are not protocol frames and must not be treated as failures.
    """
    if not case.get("frame_expected", False):
        return Check(case["id"], "frames", True, "no frame expected (n/a)")

    path = DEFAULT_LOG_DIR / case["log_file"]
    text = path.read_text(encoding="utf-8")
    frames = HEX_RE.findall(text)
    if not frames:
        return Check(
            case["id"],
            "frames",
            False,
            "frame_expected=true but no hex bytes found",
        )

    parsed = parse_frames(frames[0])
    if not parsed.get("ok"):
        return Check(
            case["id"],
            "frames",
            False,
            f"parse failed: {parsed.get('error')}",
        )
    return Check(
        case["id"],
        "frames",
        True,
        f"{parsed['count']} frame(s), checksum_ok="
        f"{parsed['frames'][0]['checksum_ok']}",
    )


def check_state_machine() -> list[Check]:
    """Verify conclude is rejected before verify, using the real class."""
    from week07.diagnose import DiagnosticAgent

    class NoopClient:
        def chat(self, *args, **kwargs):
            raise AssertionError("preflight must not call the model")

    case = load_cases()[0]
    agent = DiagnosticAgent(NoopClient(), case, max_steps=3)
    _, error = agent._handle_conclude(
        {
            "root_cause": "too early",
            "confidence": 0.5,
            "evidence": ["O1"],
        },
        step=1,
    )
    checks = [
        Check(
            "state-machine",
            "conclude before verify is rejected",
            bool(error)
            and error["error"]["code"] == "CONCLUDE_TOO_EARLY",
            str(error and error["error"]["code"]),
        )
    ]

    write = send_command("reset", allow_write=False, confirm_fn=None)
    checks.append(
        Check(
            "state-machine",
            "write blocked by default",
            write.get("error", {}).get("code") == "WRITE_DISABLED",
            str(write.get("error", {}).get("code")),
        )
    )
    return checks


def run_preflight() -> tuple[list[Check], dict[str, Any]]:
    cases = load_cases(DEFAULT_CASES)
    kb = load_kb(DEFAULT_KB)

    checks: list[Check] = []
    for case in cases:
        checks.append(check_label(case))
        checks.append(check_leak(case))
        checks.append(check_log(case))
        checks.append(check_kb(case, kb))
        checks.append(check_frames(case))
    checks.extend(check_state_machine())

    by_name = Counter(check.name for check in checks)
    failed_by_name = Counter(
        check.name for check in checks if not check.passed
    )
    metrics = {
        "cases": len(cases),
        "checks": len(checks),
        "passed": sum(1 for check in checks if check.passed),
        "failed": sum(1 for check in checks if not check.passed),
        "by_check": {
            name: {
                "total": by_name[name],
                "failed": failed_by_name.get(name, 0),
            }
            for name in sorted(by_name)
        },
        "cases_with_kb": sum(
            1 for case in cases if case.get("expected_kb")
        ),
        "cases_without_kb": sum(
            1 for case in cases if not case.get("expected_kb")
        ),
        "writes_confirmed": 0,
    }
    return checks, metrics


def render(checks: list[Check], metrics: dict[str, Any]) -> str:
    lines = [
        "# Week 7 预检报告（无 LLM）",
        "",
        "> 本报告只验证用例、标注、泄漏、工具与状态机，**不是**真实诊断评测。",
        "",
        f"- 用例数：{metrics['cases']}",
        f"- 检查项：{metrics['checks']}",
        f"- 通过：{metrics['passed']}",
        f"- 失败：{metrics['failed']}",
        f"- 有 KB 标注：{metrics['cases_with_kb']}；无 KB 标注：{metrics['cases_without_kb']}",
        "",
        "## 分类结果",
        "",
        "| 检查 | 总数 | 失败 |",
        "|---|---|---|",
    ]
    for name, item in metrics["by_check"].items():
        lines.append(
            f"| {name} | {item['total']} | {item['failed']} |"
        )

    failures = [check for check in checks if not check.passed]
    lines += ["", "## 失败项", ""]
    if failures:
        lines += ["| 用例 | 检查 | 说明 |", "|---|---|---|"]
        for check in failures:
            lines.append(
                f"| {check.case_id} | {check.name} | {check.detail} |"
            )
    else:
        lines.append("- 无")

    lines += [
        "",
        "## 这能证明什么、不能证明什么",
        "",
        "**能证明**：",
        "",
        "- 标注自洽：每条 `root_cause` 都含自己的 `expected_keywords`，不存在“永远不可能通过”的用例。",
        "- 日志存在且可读。",
        "- 有 KB 标注的用例，其期望条目能被 `search_kb` 排进 top-3。",
        "- 日志里的十六进制帧能被 `parse_frames` 解析。",
        "- 状态机拒绝过早 `conclude`；写命令默认被拦截。",
        "",
        "**不能证明**：",
        "",
        "- 模型能否真的诊断对（需要真实 API）。",
        "- pass^3 稳定性（需要多次真实运行）。",
        "- 真实设备行为（模板只模拟）。",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 7 preflight (no LLM calls)."
    )
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        checks, metrics = run_preflight()
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render(checks, metrics), encoding="utf-8")

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Report: {report}")
    return 0 if metrics["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
