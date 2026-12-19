#!/usr/bin/env python3
"""Offline documentation consistency checks for vertical-agent-lab-template.

Run from the repository root:
    python scripts/verify_docs_consistency.py

Prints one `PASS/FAIL <name>` line per check and exits 0 only if every check
passes. Uses only the standard library, never calls an LLM, and never writes
to any repository file. Output is deterministic between runs.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
OLD_OWASP = "genai.owasp.org/top-10-for-agentic-applications-2026"
NEW_OWASP = "genai.owasp.org/download/52117/"
DOC_GLOBS = [
    "README.md",
    "docs/*.md",
    "week*/README.md",
    "week*/*.md",
    "week*/mcp_server/README.md",
]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def doc_files() -> list[Path]:
    found: dict[str, Path] = {}
    for pattern in DOC_GLOBS:
        for p in ROOT.glob(pattern):
            if not p.is_file():
                continue
            parts = {part.lower() for part in p.relative_to(ROOT).parts}
            if "audit" in parts or "archive" in parts:
                continue
            found[p.relative_to(ROOT).as_posix()] = p
    return [found[k] for k in sorted(found)]


def headings(report_text: str) -> tuple[set[str], set[str]]:
    top = set(re.findall(r"^## (\d+)[.\s]", report_text, flags=re.M))
    sub = set(re.findall(r"^### (\d+\.\d+)\s", report_text, flags=re.M))
    return top, sub


def expand_ref(token: str) -> list[str]:
    parts = re.split(r"\s*[–—\-~]\s*", token)
    if len(parts) == 1:
        return [token.strip()]
    left, right = parts[0].strip(), parts[1].strip()
    if "." in left and "." in right:
        major_l, minor_l = left.split(".", 1)
        major_r, minor_r = right.split(".", 1)
        if major_l == major_r and minor_l.isdigit() and minor_r.isdigit():
            return [f"{major_l}.{m}" for m in range(int(minor_l), int(minor_r) + 1)]
    return [left, right]


def check_report_is_v4() -> tuple[bool, str]:
    text = read(ROOT / "docs" / "REPORT.md")
    ok = (
        "**版本**：v4.0" in text
        and "2026-12-12" in text
        and "重新取证" in text
        and "操作口径" in text
        and "docs/PLAN.md" in text
        and "**版本**：v3.0" not in text
    )
    return ok, "docs/REPORT.md 为 v4.0（2026-12-12 重新取证版）" if ok else (
        "docs/REPORT.md 缺少 v4 版本说明或仍标 v3"
    )


def check_v4_9_2_note() -> tuple[bool, str]:
    report = read(ROOT / "docs" / "REPORT.md")
    idx = report.find("### 9.2 12 周计划")
    ok = idx != -1
    if ok:
        window = report[idx: idx + 400]
        ok = "建议路径" in window and "docs/PLAN.md" in window
    parent = ROOT.parent / "垂类智能体设计与落地调研报告_v4.md"
    if ok and parent.is_file():
        p_text = read(parent)
        p_idx = p_text.find("### 9.2 12 周计划")
        ok = p_idx != -1 and "建议路径" in p_text[p_idx: p_idx + 400]
    return ok, "§9.2 含“建议路径/操作口径以 docs/PLAN.md 为准”注记" if ok else (
        "§9.2 缺少注记或 v4 原文未同步"
    )


def check_no_old_owasp_url() -> tuple[bool, str]:
    files = [ROOT / "docs" / "PLAN.md", ROOT / "README.md"]
    files += [p for p in doc_files() if p.name == "README.md" or p.name == "PLAN.md"]
    bad = []
    for p in sorted(set(files)):
        if not p.is_file():
            continue
        if OLD_OWASP in read(p):
            bad.append(p.relative_to(ROOT).as_posix())
    plan = read(ROOT / "docs" / "PLAN.md")
    ok = not bad and NEW_OWASP in plan
    if bad:
        return False, f"旧 OWASP URL 仍出现在: {', '.join(bad)}"
    if NEW_OWASP not in plan:
        return False, "docs/PLAN.md 未使用 v4 附录 B 的 PDF 地址"
    return True, "PLAN/README 无旧 OWASP URL，PLAN 使用 genai.owasp.org/download/52117/"


def check_plan_report_refs() -> tuple[bool, str]:
    plan = read(ROOT / "docs" / "PLAN.md")
    report = read(ROOT / "docs" / "REPORT.md")
    top, sub = headings(report)
    ref_re = re.compile(
        r"报告\s*§?\s*(?:第\s*)?("
        r"\d+(?:\.\d+)?(?:\s*[–—\-~]\s*\d+(?:\.\d+)?)?"
        r"(?:\s*[、,，]\s*\d+(?:\.\d+)?(?:\s*[–—\-~]\s*\d+(?:\.\d+)?)?)*"
        r")"
    )
    refs: list[str] = []
    unresolved: list[str] = []
    for m in ref_re.finditer(plan):
        blob = m.group(1)
        for token in re.split(r"\s*[、,，]\s*", blob):
            for sec in expand_ref(token):
                refs.append(sec)
                if "." in sec:
                    if sec not in sub:
                        unresolved.append(sec)
                elif sec not in top:
                    unresolved.append(sec)
    if not refs:
        return False, "PLAN 中未解析到任何“报告 X.Y”引用"
    if unresolved:
        return False, f"无法在 REPORT.md 找到: {', '.join(sorted(set(unresolved)))}"
    return True, f"{len(refs)} 个“报告 X.Y”引用全部解析到 REPORT.md 标题"


def check_python_commands_exist() -> tuple[bool, str]:
    cmd_re = re.compile(r"\bpython(?:3)?(?:\s+-\w+)*\s+([A-Za-z0-9_./-]+\.py)")
    missing: list[str] = []
    count = 0
    for p in doc_files():
        text = read(p)
        for m in cmd_re.finditer(text):
            rel = m.group(1)
            if "/" not in rel:
                continue  # bare exercise filenames such as `python chat.py`
            count += 1
            if not (ROOT / rel).is_file():
                missing.append(f"{p.relative_to(ROOT).as_posix()} -> {rel}")
    if missing:
        return False, f"缺失脚本: {', '.join(sorted(set(missing)))}"
    return True, f"{count} 条 python 命令引用的脚本均存在"


def collected_test_count() -> int | None:
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "--collect-only", "-q",
             "-p", "no:cacheprovider"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=120,
        )
    except Exception:
        return None
    m = re.search(r"(\d+)\s+tests?\s+collected", proc.stdout)
    return int(m.group(1)) if m else None


def check_test_counts() -> tuple[bool, str]:
    stale_re = re.compile(r"\b(183|304|309)\s+passed\b")
    passed_re = re.compile(r"(\d+)\s+passed(?:[^\n]*?(\d+)\s+skipped)?")
    stale: list[str] = []
    mismatched: list[str] = []
    collected = collected_test_count()
    for p in doc_files():
        rel = p.relative_to(ROOT).as_posix()
        if rel == "docs/VERIFICATION.md":
            continue  # historical run snapshot, not a current expectation
        text = read(p)
        if stale_re.search(text):
            stale.append(rel)
        if collected is not None:
            for m in passed_re.finditer(text):
                n = int(m.group(1))
                skipped = int(m.group(2)) if m.group(2) else 0
                if n + skipped != collected:
                    mismatched.append(f"{rel}: {m.group(0).strip()!r} vs collected {collected}")
    if stale:
        return False, f"出现过期计数 183/304/309 passed: {', '.join(sorted(set(stale)))}"
    if collected is None:
        return False, "无法运行 pytest --collect-only 获取收集数"
    if mismatched:
        return False, "; ".join(mismatched)
    plan = read(ROOT / "docs" / "PLAN.md")
    if "eval_set.jsonl" in plan:
        return False, "PLAN 仍引用旧文件名 eval_set.jsonl"
    return True, f"无过期测试计数；pytest --collect-only 收集 {collected} 条"


def check_eval_summary_state() -> tuple[bool, str]:
    summary = read(ROOT / "week12" / "eval_summary.md")
    pending_rows = [
        line for line in summary.splitlines()
        if re.search(r"\|\s*pending\s*\|", line)
    ]
    if pending_rows:
        return False, f"eval_summary.md 仍有 pending 行：{len(pending_rows)} 条"
    week10_ready = [
        line for line in summary.splitlines()
        if "Week 10 成本/延迟" in line and "| ready |" in line
    ]
    if not week10_ready:
        return False, "eval_summary.md 中 Week 10 应为 ready"
    csv_path = ROOT / "week10" / "cost_latency.csv"
    lines = [ln for ln in read(csv_path).splitlines() if ln.strip()]
    if len(lines) <= 1:
        return False, f"week10/cost_latency.csv 应有数据行，实际 {len(lines)} 行"
    if not lines[0].startswith("question_id,"):
        return False, "week10/cost_latency.csv 表头异常"
    meta_path = ROOT / "week10" / "experiment_meta.json"
    if not meta_path.is_file():
        return False, "缺 week10/experiment_meta.json"
    try:
        meta = json.loads(read(meta_path))
    except json.JSONDecodeError:
        return False, "week10/experiment_meta.json 无法解析"
    if meta.get("qualified") is not True or meta.get("blockers"):
        return False, "experiment_meta.json 未 qualified"
    return True, (
        f"eval_summary.md 无 pending（Week 10 ready）；"
        f"cost_latency.csv {len(lines) - 1} 条数据行；meta qualified"
    )


def load_recompute():
    path = ROOT / "week08" / "hard" / "audit" / "recompute_round11.py"
    spec = importlib.util.spec_from_file_location("recompute_round11", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def check_round11() -> tuple[bool, str]:
    mod = load_recompute()
    r = mod.compute()
    t3 = r["top3"]
    p = f"{t3['mcnemar_p']:.3f}"
    expected = (t3["counts"]["fixed"], t3["counts"]["broken"], t3["counts"]["both"])
    if expected != (1, 4, 2) or t3["failed_case_count"] != {"baseline": 3, "improved": 6}:
        return False, f"trials.csv 复算结果异常: {expected}, {t3['failed_case_count']}"

    w8 = read(ROOT / "week08" / "README.md")
    fr = read(ROOT / "week12" / "final_report.md")
    fa = read(ROOT / "week08" / "failure_analysis.md")

    problems = []
    if "3 修好" in w8 or "6 弄坏" in w8 or "3 条修好、6 条弄坏" in w8:
        problems.append("week08/README.md 仍有旧 case 层表述")
    if not all(s in w8 for s in ("1 修好", "4 弄坏", "2 两臂都失败")):
        problems.append("week08/README.md 缺少 1 修好 / 4 弄坏 / 2 两臂都失败")
    if f"McNemar p={p}" not in w8:
        problems.append(f"week08/README.md 缺少 McNemar p={p}")
    if "3 修好 / 6 弄坏" in fr or "3 修好" in fr:
        problems.append("week12/final_report.md 仍有旧 case 层表述")
    if f"1 修好 / 4 弄坏 / 2 两臂都失败（McNemar p={p}）" not in fr:
        problems.append("week12/final_report.md 缺少复核后的 case 层结论")
    if re.search(r"^\s*-\s*改进有效[:：]", fa, flags=re.M):
        problems.append("week08/failure_analysis.md 仍有“改进有效”旧结论")
    if not all(s in fa for s in ("不显著", "p ≈ 0.50", "+14%")):
        problems.append("week08/failure_analysis.md 缺少“不显著 / p ≈ 0.50 / +14%”结论")
    if problems:
        return False, "; ".join(problems)
    return True, (
        f"复算: baseline 失败 {t3['failed_case_count']['baseline']}/20, "
        f"improved 失败 {t3['failed_case_count']['improved']}/20, "
        f"1 修好/4 弄坏/2 两臂都失败, McNemar p={p}，与文档一致"
    )


def check_log() -> tuple[bool, str]:
    text = read(ROOT / "docs" / "LOG.md")
    problems = []
    if "__ h" in text or "__h" in text:
        problems.append("仍有 __ h 空占位")
    for needle in ("AI 协作", "未记录个人学习工时", "2026-12-12", "2026-12-16"):
        if needle not in text:
            problems.append(f"缺少“{needle}”")
    weeks = {int(x) for x in re.findall(r"^## Week (\d+)\s*$", text, flags=re.M)}
    if weeks != set(range(13)):
        problems.append(f"Week 0–12 不全: {sorted(weeks)}")
    status_count = text.count("**状态**")
    if status_count != 13:
        problems.append(f"逐周状态 13 条应有，实际 {status_count}")
    if "未记录" not in text:
        problems.append("时间栏未写“未记录”")
    if problems:
        return False, "; ".join(problems)
    return True, "LOG 为 AI 协作重建日志，Week 0–12 含状态，无 __ h 占位"


def check_final_report() -> tuple[bool, str]:
    text = read(ROOT / "week12" / "final_report.md")
    problems = []
    if re.search(r"(?:Week\s*[678]|6/7/8)[^\n]{0,30}(?:待真实运行|待运行)", text):
        problems.append("仍写 Week 6/7/8 待运行")
    if re.search(r"^###\s*4\.2\s*待真实运行", text, flags=re.M):
        problems.append("4.2 节标题仍是“待真实运行”")
    for needle in ("### 4.2 真实运行结果与待运行项", "Week 6：Datasheet QA",
                   "Week 7：串口诊断", "Week 8：pass^3", "2026-07-28"):
        if needle not in text:
            problems.append(f"缺少“{needle}”")
    author_lines = [ln for ln in text.splitlines() if ln.startswith("**作者**")]
    expected_author = "zkw90274-dot（AI 协作生成，见 docs/LOG.md）"
    if not author_lines or expected_author not in author_lines[0]:
        problems.append(
            "作者处应为 zkw90274-dot（AI 协作生成，见 docs/LOG.md）"
        )
    if problems:
        return False, "; ".join(problems)
    return True, "final_report 已含 Week 6/7/8 真实结果、如实署名与 MCP 局限，无“6/7/8 待运行”"


def check_checklist_synced() -> tuple[bool, str]:
    plan_path = ROOT / "docs" / "PLAN.md"
    root_checklist = ROOT.parent / "垂类智能体12周学习检查清单.md"
    if not root_checklist.is_file():
        return True, "父目录无根清单，跳过同步比对"
    a = read(plan_path).splitlines()
    b = read(root_checklist).splitlines()
    if len(a) != len(b):
        return False, f"PLAN({len(a)}) 与根清单({len(b)}) 行数不一致"
    diffs = [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if diffs != [3]:
        return False, f"PLAN 与根清单差异行应只有第 3 行，实际 {diffs}"
    if "v4" not in a[2] or "v4" not in b[2]:
        return False, "第 3 行配套报告未指向 v4"
    return True, "docs/PLAN.md 与根清单仅第 3 行不同，且均指向 v4"


def check_version_hints() -> tuple[bool, str]:
    plan = read(ROOT / "docs" / "PLAN.md")
    readme = read(ROOT / "README.md")
    problems = []
    if plan.count("2026-07-28") < 2 or plan.count("§4.5") < 2:
        problems.append("PLAN 的 MCP 处缺少“规范 2026-07-28，见报告 §4.5”提示（应两处）")
    if "调研报告 v3" in readme or "REPORT.md               # 调研报告 v4" not in readme:
        problems.append("README 对 REPORT.md 的版本描述不是 v4")
    if "垂类智能体设计与落地调研报告_v3" in plan:
        problems.append("PLAN 仍引用 v3 配套报告")
    if problems:
        return False, "; ".join(problems)
    return True, "MCP 版本提示（两处）与 README/PLAN 的 v4 描述一致"


def check_docs_pointers() -> tuple[bool, str]:
    template = read(ROOT / "docs" / "final_report.md")
    arch = read(ROOT / "docs" / "architecture.md")
    problems = []
    if "模板" not in template or "week12/final_report.md" not in template:
        problems.append("docs/final_report.md 缺少模板说明/已填版指针")
    for needle in ("README.md", "week10/integration.md", "week12/final_report.md"):
        if needle not in arch:
            problems.append(f"docs/architecture.md 缺少指针 {needle}")
    if problems:
        return False, "; ".join(problems)
    return True, "docs/final_report.md 与 docs/architecture.md 指针齐全"


def check_no_stale_paths() -> tuple[bool, str]:
    stale_literals = (
        "week05/retrieval_eval.py",
        "eval_set.jsonl",
        "10 条注入/越权测试",
        "2 pending item(s)",
        "week06/eval_report.md",
    )
    bad: list[str] = []
    for p in doc_files():
        rel = p.relative_to(ROOT).as_posix()
        if rel == "docs/VERIFICATION.md":
            continue
        text = read(p)
        for lit in stale_literals:
            if lit in text:
                bad.append(f"{rel}: {lit}")
    if bad:
        return False, "; ".join(sorted(set(bad)))
    return True, "无失效命令名/旧文件名/旧 preflight 文案"


CHECKS = [
    ("report-is-v4", check_report_is_v4),
    ("v4-9.2-note", check_v4_9_2_note),
    ("no-old-owasp-url", check_no_old_owasp_url),
    ("plan-report-refs-resolve", check_plan_report_refs),
    ("python-commands-exist", check_python_commands_exist),
    ("test-counts", check_test_counts),
    ("eval-summary-state", check_eval_summary_state),
    ("round11-recompute", check_round11),
    ("log-rebuilt", check_log),
    ("final-report-consistent", check_final_report),
    ("checklist-synced", check_checklist_synced),
    ("version-hints", check_version_hints),
    ("docs-pointers", check_docs_pointers),
    ("no-stale-paths", check_no_stale_paths),
]


def main() -> int:
    passed = failed = 0
    for name, fn in CHECKS:
        try:
            ok, detail = fn()
        except Exception as exc:  # a broken check must not be reported as PASS
            ok, detail = False, f"异常: {type(exc).__name__}: {exc}"
        if ok:
            passed += 1
            print(f"PASS {name} - {detail}")
        else:
            failed += 1
            print(f"FAIL {name} - {detail}")
    print(f"SUMMARY: {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
