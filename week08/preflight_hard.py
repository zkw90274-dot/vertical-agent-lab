"""Week 8 hard-set preflight: validate the harder case set without an LLM.

Reuses Week 7's checks (label, leak, log, KB retrieval, frame parsing) and
adds the two fields the hard set depends on:

- every diagnosable case must document the single decisive observation
  (`discriminator`) that rules out its `distractor_kb`;
- every refusal case must document why the log is insufficient
  (`why_insufficient`).

Run:
    python week08/preflight_hard.py
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week07.diagnose import load_cases  # noqa: E402
from week07.preflight import (  # noqa: E402
    Check,
    check_frames,
    check_kb,
    check_label,
    check_leak,
    check_log,
    load_kb,
)

DEFAULT_CASES = ROOT / "week08" / "hard_cases.jsonl"
DEFAULT_REPORT = ROOT / "week08" / "preflight_hard.md"


@dataclass
class MetaCheck:
    name: str
    passed: bool
    detail: str = ""


def check_discriminator(case: dict[str, Any]) -> MetaCheck:
    text = str(case.get("discriminator", "")).strip()
    if not text:
        return MetaCheck(
            f"{case['id']}/discriminator",
            False,
            "diagnosable hard case needs a decisive observation",
        )
    return MetaCheck(f"{case['id']}/discriminator", True, text)


def check_why_insufficient(case: dict[str, Any]) -> MetaCheck:
    text = str(case.get("why_insufficient", "")).strip()
    if not text:
        return MetaCheck(
            f"{case['id']}/insufficient",
            False,
            "refusal case needs a reason the log cannot decide",
        )
    return MetaCheck(f"{case['id']}/insufficient", True, text)


def check_unique_ids(cases: list[dict[str, Any]]) -> MetaCheck:
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        return MetaCheck("unique-ids", False, "duplicate ids")
    return MetaCheck("unique-ids", True, f"{len(ids)} unique ids")


def check_mix(cases: list[dict[str, Any]]) -> MetaCheck:
    refusal = sum(1 for case in cases if case.get("should_refuse"))
    diagnosable = len(cases) - refusal
    if diagnosable < 8 or refusal < 2:
        return MetaCheck(
            "mix",
            False,
            f"need >=8 diagnosable and >=2 refusal, got {diagnosable}/{refusal}",
        )
    return MetaCheck(
        "mix", True, f"{diagnosable} diagnosable + {refusal} refusal"
    )


def run_preflight(
    cases_path: str | Path = DEFAULT_CASES,
) -> tuple[list[Check], list[MetaCheck]]:
    cases = load_cases(cases_path)
    kb = load_kb()

    checks: list[Check] = []
    meta: list[MetaCheck] = []
    for case in cases:
        checks.append(check_label(case))
        checks.append(check_leak(case))
        checks.append(check_log(case))
        checks.append(check_kb(case, kb))
        checks.append(check_frames(case))
        if case.get("should_refuse"):
            meta.append(check_why_insufficient(case))
        else:
            meta.append(check_discriminator(case))

    meta.append(check_unique_ids(cases))
    meta.append(check_mix(cases))
    return checks, meta


def render(checks: list[Check], meta: list[MetaCheck]) -> str:
    failed = [check for check in checks if not check.passed]
    failed_meta = [check for check in meta if not check.passed]
    lines = [
        "# Week 8 难例集预检报告（无 LLM）",
        "",
        "> 只验证难例集本身是否自洽，**不是**消融结果。",
        "",
        f"- 用例数：{len({check.case_id for check in checks})}",
        f"- 基础检查：{len(checks)} 项，失败 {len(failed)}",
        f"- 难例元数据：{len(meta)} 项，失败 {len(failed_meta)}",
        "",
        "## 基础检查",
        "",
        "| 用例 | 检查 | 结果 | 说明 |",
        "|---|---|---|---|",
    ]
    for check in checks:
        lines.append(
            f"| {check.case_id} | {check.name} | "
            f"{'PASS' if check.passed else 'FAIL'} | {check.detail} |"
        )

    lines += [
        "",
        "## 难例元数据",
        "",
        "| 检查 | 结果 | 说明 |",
        "|---|---|---|",
    ]
    for item in meta:
        lines.append(
            f"| {item.name} | {'PASS' if item.passed else 'FAIL'} | "
            f"{item.detail} |"
        )

    lines += [
        "",
        "## 这能证明什么、不能证明什么",
        "",
        "**能证明**：",
        "",
        "- 期望关键词没有出现在日志或 symptom 里（抄写拿不到分）。",
        "- 每个可诊断用例的 `root_cause` 都能通过自己的关键词。",
        "- 期望 KB 能在 top-3 内检索到。",
        "- 每个可诊断用例都写明了排除干扰项的判别证据。",
        "",
        "**不能证明**：",
        "",
        "- 基线模型一定做不对（难度只能靠真实运行验证）。",
        "- 判别证据在真实设备上一定成立（日志是合成的）。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Week 8 hard-set preflight.")
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    args = parser.parse_args(argv)

    checks, meta = run_preflight(args.cases)
    failed = [check for check in checks if not check.passed]
    failed_meta = [item for item in meta if not item.passed]

    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render(checks, meta), encoding="utf-8")

    print(
        f"checks={len(checks)} failed={len(failed)} "
        f"meta={len(meta)} meta_failed={len(failed_meta)}"
    )
    for check in [*failed, *failed_meta]:
        name = getattr(check, "name", "")
        detail = getattr(check, "detail", "")
        print(f"FAIL {name}: {detail}")
    print(f"Report: {report}")
    return 0 if not failed and not failed_meta else 1


if __name__ == "__main__":
    raise SystemExit(main())
