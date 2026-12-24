"""N1-P1 claim-support round 2: checker v2 policy simulation on the new snapshot.

Primary input: experiments/p1_multihop_round2_full/eval_results.jsonl (120 rows).
Secondary reference (no gate): experiments/h6_max_tokens/eval_results.jsonl.
No LLM calls, no network, no mutation of inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import support_check as sc

HERE = Path(__file__).resolve().parent
DEFAULT_RESULTS = ROOT / "real_datasheet_qa" / "experiments" / "p1_multihop_round2_full" / "eval_results.jsonl"
DEFAULT_REFERENCE = ROOT / "real_datasheet_qa" / "experiments" / "h6_max_tokens" / "eval_results.jsonl"
POLICY_ZH = {
    "audit_only": "仅审计（不新增拒答）",
    "strict_any_unsupported": "严格：任一 unsupported 即拒答",
    "strict_any_non_supported": "更严：非 accepted 即拒答",
    "all_claims_unsupported": "保守：全部 claim 均 unsupported 才拒答",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_rows(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) != 120:
        raise SystemExit(f"expected 120 rows in {path}, got {len(rows)}")
    return rows


def simulate_policy(rows: list[dict[str, Any]], checked: list[dict[str, Any]], policy: str) -> dict[str, Any]:
    by_id = {c["id"]: c for c in checked}
    answerable_total = sum(1 for r in rows if not r["should_refuse"])
    unanswerable_total = sum(1 for r in rows if r["should_refuse"])
    refused_out: list[str] = []
    answerable_correct = 0
    unanswerable_refused = 0
    over_refusal = 0
    for row in rows:
        refused = bool(row.get("refused"))
        out = by_id[row["id"]]
        recommendation = out["overall"]["recommendation"]
        claims = out["claims"]
        if not refused:
            if policy == "audit_only":
                new_refused = False
            elif policy == "strict_any_unsupported":
                new_refused = recommendation == "refused"
            elif policy == "strict_any_non_supported":
                new_refused = recommendation in ("refused", "flagged")
            elif policy == "all_claims_unsupported":
                new_refused = bool(claims) and all(c["status"] == "unsupported" for c in claims)
            else:
                raise ValueError(policy)
        else:
            new_refused = True
        if new_refused and not refused:
            refused_out.append(row["id"])
        if row["should_refuse"]:
            if new_refused:
                unanswerable_refused += 1
        else:
            if new_refused:
                over_refusal += 1
            elif bool(row.get("kw_ok")) and int(row.get("citation_valid_count") or 0) > 0:
                answerable_correct += 1
    gates = {
        "G1_over_refusal_not_above_19_of_90": over_refusal <= 19,
        "G2_answer_accuracy_at_least_62_of_90": answerable_correct >= 62,
        "G3_unanswerable_refusal_not_below_30_of_30": unanswerable_refused >= 30,
    }
    return {
        "policy": policy,
        "policy_zh": POLICY_ZH[policy],
        "answerable_n": answerable_total,
        "unanswerable_n": unanswerable_total,
        "answerable_correct": answerable_correct,
        "answer_accuracy": answerable_correct / answerable_total,
        "over_refusal_count": over_refusal,
        "over_refusal_rate": over_refusal / answerable_total,
        "refused_answerable": over_refusal,
        "unanswerable_refused": unanswerable_refused,
        "refusal_accuracy": unanswerable_refused / unanswerable_total,
        "new_refusals": refused_out,
        "gates": gates,
        "all_gates_pass": all(gates.values()),
    }


def baseline_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ans = [r for r in rows if not r["should_refuse"]]
    una = [r for r in rows if r["should_refuse"]]
    correct = sum(
        1 for r in ans
        if not r.get("refused") and bool(r.get("kw_ok")) and int(r.get("citation_valid_count") or 0) > 0
    )
    over = sum(1 for r in ans if r.get("refused"))
    return {
        "answerable_correct": correct,
        "answer_accuracy": correct / len(ans),
        "over_refusal_count": over,
        "over_refusal_rate": over / len(ans),
        "unanswerable_refused": sum(1 for r in una if r.get("refused")),
        "citation_valid": sum(int(r.get("citation_valid_count") or 0) for r in rows),
        "citation_proposed": sum(int(r.get("citation_proposed") or 0) for r in rows),
    }


def run(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[float]]:
    checked: list[dict[str, Any]] = []
    timings: list[float] = []
    for row in rows:
        t0 = time.perf_counter()
        checked.append(sc.evaluate_answer(row))
        timings.append((time.perf_counter() - t0) * 1000.0)
    return checked, timings


def summarize(rows: list[dict[str, Any]], checked: list[dict[str, Any]], timings: list[float]) -> dict[str, Any]:
    status = Counter(cl["status"] for c in checked for cl in c["claims"])
    rec = Counter(c["overall"]["recommendation"] for c in checked)
    unsupported: list[dict[str, Any]] = []
    for row, c in zip(rows, checked):
        for cl in c["claims"]:
            if cl["status"] == "unsupported":
                unsupported.append({
                    "id": row["id"], "type": row["type"], "claim_index": cl["index"],
                    "reason": cl["reason"], "required_missing": cl.get("required_missing", []),
                })
    return {
        "records": len(rows),
        "claims_total": sum(status.values()),
        "status": dict(status),
        "recommendations": dict(rec),
        "runtime_ms": {
            "total": round(sum(timings), 3),
            "mean": round(sum(timings) / len(timings), 4),
            "p95": round(sorted(timings)[max(0, round(0.95 * (len(timings) - 1)))], 4),
        },
        "unsupported": unsupported,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    args = parser.parse_args(argv)

    rows = _load_rows(args.results)
    checked, timings = run(rows)
    with (HERE / "eval_results_auto.jsonl").open("w", encoding="utf-8") as handle:
        for c in checked:
            handle.write(json.dumps(c, ensure_ascii=False) + "\n")
    policies = [simulate_policy(rows, checked, p) for p in POLICY_ZH]
    primary = summarize(rows, checked, timings)
    base = baseline_metrics(rows)

    ref_rows = _load_rows(args.reference)
    ref_checked, _ = run(ref_rows)
    ref_policies = [simulate_policy(ref_rows, ref_checked, p) for p in POLICY_ZH]

    failed_before = {"strict_any_unsupported", "strict_any_non_supported", "all_claims_unsupported"}
    passed_non_audit = [
        p for p in policies if p["policy"] in failed_before and p["all_gates_pass"]
    ]
    summary = {
        "meta": {
            "checker_version": sc.CHECKER_VERSION,
            "primary_results": str(args.results.relative_to(ROOT)).replace("\\", "/"),
            "primary_sha256": _sha256(args.results),
            "reference_results": str(args.reference.relative_to(ROOT)).replace("\\", "/"),
            "reference_sha256": _sha256(args.reference),
            "support_check_sha256": _sha256(Path(sc.__file__)),
            "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "llm_judge_used": False,
        },
        "baseline": base,
        "deterministic": primary,
        "policies": policies,
        "reference_h6_policies": ref_policies,
        "conclusion": {
            "non_audit_policies_passing": [p["policy"] for p in passed_non_audit],
            "note": "absolute H6-era gate thresholds on a different snapshot (group/claude-chain + round2 retrieval); not a no-regression claim",
        },
    }
    (HERE / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# N1-P1 claim 支持校验 round 2（checker v2 + 新快照策略复核）",
        "",
        f"- 预注册：`docs/literature/n1-preregistration-p1-claim-support-round2.md`；checker：`{sc.CHECKER_VERSION}`",
        f"- primary 快照：`{summary['meta']['primary_results']}`（sha256 `{summary['meta']['primary_sha256']}`）",
        "- reference：H6 快照（只作对照，不改写其门禁结论）",
        f"- 生成时间（UTC）：{summary['meta']['generated_at_utc']}；无 LLM 调用",
        "",
        "## 1. 基线（primary 快照，未应用策略）",
        "",
        (
            f"- 可答正确 {base['answerable_correct']}/90（{base['answer_accuracy']*100:.1f}%）、过度拒答 {base['over_refusal_count']}/90"
            f"（{base['over_refusal_rate']*100:.1f}%）、不可答拒答 {base['unanswerable_refused']}/30、引用有效 {base['citation_valid']}/{base['citation_proposed']}"
        ),
        "",
        "## 2. 确定性 checker 结果",
        "",
        f"- claims {primary['claims_total']}；状态 {json.dumps(primary['status'], ensure_ascii=False)}；建议 {json.dumps(primary['recommendations'], ensure_ascii=False)}；耗时合计 {primary['runtime_ms']['total']} ms（均值 {primary['runtime_ms']['mean']} ms）",
        "",
        "### 2.1 unsupported claims",
        "",
        "| 题号 | 类型 | claim | reason | 缺失锚点 |",
        "|---|---|---|---|---|",
    ]
    for u in primary["unsupported"]:
        lines.append(f"| {u['id']} | {u['type']} | #{u['claim_index']} | {u['reason']} | {', '.join(u['required_missing'])} |")
    lines += ["", "## 3. 策略模拟与门禁（G1 ≤19/90、G2 ≥62/90、G3 30/30）", "",
              "| 策略 | 可答正确 | 准确率 | 过度拒答 | 不可答拒答 | G1 | G2 | G3 | 总判定 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for p in policies:
        g = p["gates"]
        lines.append(
            f"| `{p['policy']}` | {p['answerable_correct']} | {p['answer_accuracy']*100:.1f}% | {p['over_refusal_count']} | {p['unanswerable_refused']} | "
            f"{'✅' if g['G1_over_refusal_not_above_19_of_90'] else '❌'} | {'✅' if g['G2_answer_accuracy_at_least_62_of_90'] else '❌'} | "
            f"{'✅' if g['G3_unanswerable_refusal_not_below_30_of_30'] else '❌'} | {'通过' if p['all_gates_pass'] else '未通过'} |"
        )
    lines += ["", "新增拒答题："]
    for p in policies:
        if p["new_refusals"]:
            lines.append(f"- `{p['policy']}`：{', '.join(p['new_refusals'])}")
    lines += ["", "## 4. H6 快照对照（checker v2；不参与本轮门禁判定）", "",
              "| 策略 | 可答正确 | 过度拒答 | 不可答拒答 | G1 | G2 | G3 | 总判定 |",
              "|---|---|---|---|---|---|---|---|"]
    for p in ref_policies:
        g = p["gates"]
        lines.append(
            f"| `{p['policy']}` | {p['answerable_correct']} | {p['over_refusal_count']} | {p['unanswerable_refused']} | "
            f"{'✅' if g['G1_over_refusal_not_above_19_of_90'] else '❌'} | {'✅' if g['G2_answer_accuracy_at_least_62_of_90'] else '❌'} | "
            f"{'✅' if g['G3_unanswerable_refusal_not_below_30_of_30'] else '❌'} | {'通过' if p['all_gates_pass'] else '未通过'} |"
        )
    lines += [
        "",
        "## 5. 结论与限制",
        "",
        f"- 通过门禁的新增拒答策略：{', '.join(summary['conclusion']['non_audit_policies_passing']) or '无'}（`audit_only` 继续通过）。",
        "- 这是沿用 H6 绝对阈值在新快照（round 2 检索 + `group/claude-chain` 模型）上的复核；新快照基线 64/90、14/90 本身高于阈值，策略相对新基线有退化（见 §3 对比 §1），**不构成启用自动拒答的依据**；不自动修改默认行为。",
        "- 非盲、同 120 题、无人工金标、无独立留出集；不外推。",
    ]
    (HERE / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for p in policies:
        print(f"{p['policy']:26s} correct={p['answerable_correct']} over={p['over_refusal_count']} una={p['unanswerable_refused']} pass={p['all_gates_pass']} new={p['new_refusals']}")
    print(f"checker={sc.CHECKER_VERSION} passing_non_audit={summary['conclusion']['non_audit_policies_passing']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
