"""Offline evaluation for P1 claim-level support checking + refusal calibration.

Runs only on the frozen H6 120-question result file.  Does not call the answer
model, does not modify ``ask.py`` / ``eval.py`` / any existing artifact.
Optional LLM judge calls (``--llm-judge``) are secondary only and use the
existing gateway through ``shared.llm.LLMClient`` without printing secrets.

Stages:
    1. deterministic evaluation of all 120 H6 result rows;
    2. deterministic stratified claim sample for AI-assisted gold labelling
       (written blind: no auto status in the labeling file);
    3. merge AI labels (``gold_labels_ai.json``) into gold/artifacts + metrics;
    4. optional LLM judge on the sampled claims;
    5. refusal-policy simulation under H6 scoring + preregistered gates;
    6. summary.json / report.md / human_review.csv / claim_gold_ai.jsonl.

Run:
    python real_datasheet_qa/experiments/p1_claim_support/evaluate_p1.py
    python real_datasheet_qa/experiments/p1_claim_support/evaluate_p1.py --llm-judge
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import load_jsonl, write_json  # noqa: E402
from real_datasheet_qa.stats_intervals import wilson_interval  # noqa: E402
from real_datasheet_qa.support_check import (  # noqa: E402
    CHECKER_VERSION,
    evaluate_answer,
    evaluate_answer_with_judge,
    split_claims,
)

DEFAULT_RESULTS = (
    ROOT / "real_datasheet_qa" / "experiments" / "h6_max_tokens" / "eval_results.jsonl"
)
DEFAULT_H6_SUMMARY = DEFAULT_RESULTS.with_name("eval_summary.json")
SEED = 20261224
LABELER = "ai-assisted (NOT human)"

SAMPLE_QUOTAS = {"simple": 24, "multi_hop": 12, "table_timing": 18}
REFUSED_SAMPLE_PER_KIND = 6
STATUSES = ("supported", "unsupported", "no_evidence")
POLICIES = (
    "audit_only",
    "strict_any_unsupported",
    "strict_any_non_supported",
    "all_claims_unsupported",
)
POLICY_ZH = {
    "audit_only": "仅审计（不新增拒答）",
    "strict_any_unsupported": "严格：任一 unsupported 即拒答",
    "strict_any_non_supported": "更严：非 accepted 即拒答",
    "all_claims_unsupported": "保守：全部 claim 均 unsupported 才拒答",
}


def _sha_key(*parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _pct(num: int, den: int) -> float | None:
    return (num / den) if den else None


def _fmt_pct(num: int, den: int) -> str:
    p = _pct(num, den)
    return "—" if p is None else f"{p * 100:.1f}%"


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(1, math.ceil(0.95 * len(ordered))) - 1]


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )


# --------------------------------------------------------------------------- #
# 1. Deterministic run
# --------------------------------------------------------------------------- #
def run_deterministic(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[float]]:
    checked: list[dict[str, Any]] = []
    timings_ms: list[float] = []
    for row in rows:
        t0 = time.perf_counter()
        out = evaluate_answer(row)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        timings_ms.append(elapsed_ms)
        out["deterministic_ms"] = round(elapsed_ms, 4)
        checked.append(out)
    return checked, timings_ms


# --------------------------------------------------------------------------- #
# 2. Stratified sample (blind file) + AI gold merge
# --------------------------------------------------------------------------- #
def build_sample(
    rows: list[dict[str, Any]], checked: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_id = {c["id"]: c for c in checked}
    sample: list[dict[str, Any]] = []
    used: set[str] = set()

    def add(claim_id: str, stratum: str, row: dict[str, Any], claim_index: int) -> None:
        if claim_id in used:
            return
        claim = next(
            (c for c in by_id[row["id"]]["claims"] if c["index"] == claim_index), None
        )
        if claim is None:
            return
        used.add(claim_id)
        item: dict[str, Any] = {
            "claim_id": claim_id,
            "question_id": row["id"],
            "type": row["type"],
            "stratum": stratum,
            "question": row["question"],
            "claim_text": claim["text"],
            "citations": [
                {
                    "source_id": c.get("source_id"),
                    "doc": c.get("doc"),
                    "page": c.get("page"),
                    "quote": c.get("quote"),
                }
                for c in (row.get("citations") or [])
            ],
            "rejected_citations": [
                {
                    "source_id": c.get("source_id"),
                    "doc": c.get("doc"),
                    "page": c.get("page"),
                    "quote": c.get("quote"),
                    "reason": c.get("reason"),
                }
                for c in (row.get("rejected_citations") or [])
            ],
        }
        sample.append(item)

    # S-A: answered answerable, no rejected citations; quota per type.
    for qtype in ("simple", "multi_hop", "table_timing"):
        candidates: list[tuple[str, str, dict[str, Any], int]] = []
        for row in rows:
            if row["should_refuse"] or row["refused"]:
                continue
            if row.get("rejected_citations") or row["type"] != qtype:
                continue
            for claim in by_id[row["id"]]["claims"]:
                key = _sha_key(SEED, "S-A", row["id"], claim["index"])
                candidates.append((key, row["id"], row, claim["index"]))
        candidates.sort(key=lambda x: x[0])
        for _, qid, row, idx in candidates[: SAMPLE_QUOTAS[qtype]]:
            add(f"{qid}#{idx}", "S-A_answered_answerable", row, idx)

    # S-B: all claims from records with rejected citations (census).
    for row in rows:
        if not row.get("rejected_citations"):
            continue
        for claim in by_id[row["id"]]["claims"]:
            add(f"{row['id']}#{claim['index']}", "S-B_rejected_citation", row, claim["index"])

    # S-C: refused records, 6 over-refusal + 6 unanswerable, one claim per record.
    refused_over = [
        r for r in rows if r["refused"] and not r["should_refuse"]
    ]
    refused_una = [r for r in rows if r["refused"] and r["should_refuse"]]
    for kind, pool in (("over_refusal", refused_over), ("unanswerable", refused_una)):
        ordered = sorted(pool, key=lambda r: _sha_key(SEED, "S-C", kind, r["id"]))
        taken = 0
        for row in ordered:
            if taken >= REFUSED_SAMPLE_PER_KIND:
                break
            claims = by_id[row["id"]]["claims"]
            if not claims:
                continue
            add(
                f"{row['id']}#{claims[0]['index']}",
                f"S-C_refused_{kind}",
                row,
                claims[0]["index"],
            )
            taken += 1
    return sample


def load_ai_labels(path: Path) -> dict[str, dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("labels") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("gold labels file must be a list or {'labels': [...]}")
    labels: dict[str, dict[str, Any]] = {}
    for item in items:
        cid = item.get("claim_id")
        label = item.get("label")
        if not isinstance(cid, str) or label not in STATUSES:
            raise ValueError(f"invalid label entry: {item!r}")
        conf = item.get("confidence")
        if conf not in ("high", "medium", "low"):
            raise ValueError(f"invalid confidence for {cid}: {conf!r}")
        labels[cid] = {
            "label": label,
            "confidence": conf,
            "reason": str(item.get("reason", "")),
            "labeler": LABELER,
        }
    return labels


def merge_gold(
    sample: list[dict[str, Any]],
    checked: list[dict[str, Any]],
    labels: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    by_id = {c["id"]: c for c in checked}
    missing = [s["claim_id"] for s in sample if s["claim_id"] not in labels]
    if missing:
        raise ValueError(f"missing AI labels for {len(missing)} claims: {missing[:5]}")
    merged: list[dict[str, Any]] = []
    for item in sample:
        row_out = by_id[item["question_id"]]
        claim = next(
            c for c in row_out["claims"] if f"{item['question_id']}#{c['index']}" == item["claim_id"]
        )
        lab = labels[item["claim_id"]]
        merged.append(
            {
                **item,
                "auto_status": claim["status"],
                "auto_reason": claim["reason"],
                "auto_support_kind": claim["support_kind"],
                "ai_label": lab["label"],
                "ai_confidence": lab["confidence"],
                "ai_reason": lab["reason"],
                "labeler": LABELER,
            }
        )
    return merged


def write_human_review_csv(path: Path, gold: list[dict[str, Any]]) -> None:
    fields = [
        "claim_id", "question_id", "type", "stratum", "question", "claim",
        "valid_quotes", "rejected_quotes", "auto_status", "ai_label",
        "ai_confidence", "ai_reason", "human_label", "human_notes", "reviewer",
        "review_date",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for g in gold:
            valid_quotes = " || ".join(
                f"[{c['source_id']}] {c['doc']} p.{c['page']}: {c['quote']}"
                for c in g["citations"]
            )
            rejected_quotes = " || ".join(
                f"[{c['source_id']}] {c['doc']} p.{c['page']}: {c['quote']} "
                f"(rejected: {c['reason']})"
                for c in g["rejected_citations"]
            )
            writer.writerow(
                {
                    "claim_id": g["claim_id"],
                    "question_id": g["question_id"],
                    "type": g["type"],
                    "stratum": g["stratum"],
                    "question": g["question"],
                    "claim": g["claim_text"],
                    "valid_quotes": valid_quotes,
                    "rejected_quotes": rejected_quotes,
                    "auto_status": g["auto_status"],
                    "ai_label": g["ai_label"],
                    "ai_confidence": g["ai_confidence"],
                    "ai_reason": g["ai_reason"],
                    "human_label": "",
                    "human_notes": "",
                    "reviewer": "",
                    "review_date": "",
                }
            )


# --------------------------------------------------------------------------- #
# 3. Metrics
# --------------------------------------------------------------------------- #
def _status_counts(claims: list[dict[str, Any]]) -> dict[str, int]:
    counts = {s: 0 for s in STATUSES}
    for c in claims:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    return counts


def gold_metrics(gold: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    if not gold:
        return None
    n = len(gold)
    correct = sum(1 for g in gold if g["auto_status"] == g["ai_label"])
    lo, hi = wilson_interval(correct, n)
    matrix = {a: {b: 0 for b in STATUSES} for a in STATUSES}
    for g in gold:
        matrix[g["auto_status"]][g["ai_label"]] += 1
    per_label: dict[str, dict[str, Any]] = {}
    for label in STATUSES:
        tp = matrix[label][label]
        fn = sum(matrix[a][label] for a in STATUSES if a != label)
        fp = sum(matrix[label][p] for p in STATUSES if p != label)
        support = tp + fn
        precision = tp / (tp + fp) if (tp + fp) else None
        recall = tp / support if support else None
        per_label[label] = {
            "support_ai": support,
            "precision": precision,
            "recall": recall,
        }
    by_stratum: dict[str, dict[str, Any]] = {}
    strata = sorted({g["stratum"] for g in gold})
    for stratum in strata:
        items = [g for g in gold if g["stratum"] == stratum]
        ok = sum(1 for g in items if g["auto_status"] == g["ai_label"])
        s_lo, s_hi = wilson_interval(ok, len(items))
        by_stratum[stratum] = {
            "n": len(items),
            "agree": ok,
            "agreement": ok / len(items) if items else None,
            "wilson_95": [s_lo, s_hi],
            "auto_counts": {s: sum(1 for g in items if g["auto_status"] == s) for s in STATUSES},
            "ai_counts": dict(Counter(g["ai_label"] for g in items)),
        }
    return {
        "n": n,
        "agree": correct,
        "agreement": correct / n if n else None,
        "wilson_95": [lo, hi],
        "confusion_auto_rows_ai_cols": matrix,
        "per_label": per_label,
        "by_stratum": by_stratum,
        "labeler": LABELER,
        "ai_label_counts": dict(Counter(g["ai_label"] for g in gold)),
        "auto_status_counts": dict(Counter(g["auto_status"] for g in gold)),
        "low_or_medium_confidence": sum(
            1 for g in gold if g["ai_confidence"] in ("low", "medium")
        ),
    }


def simulate_policy(
    rows: list[dict[str, Any]], checked: list[dict[str, Any]], policy: str
) -> dict[str, Any]:
    by_id = {c["id"]: c for c in checked}
    answerable_total = sum(1 for r in rows if not r["should_refuse"])
    unanswerable_total = sum(1 for r in rows if r["should_refuse"])
    refused_out: list[str] = []
    answerable_correct = 0
    unanswerable_refused = 0
    over_refusal = 0
    refused_answerable = 0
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
                new_refused = bool(claims) and all(
                    c["status"] == "unsupported" for c in claims
                )
            else:  # pragma: no cover - guarded by argparse choices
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
                refused_answerable += 1
                over_refusal += 1
            else:
                kw_ok = bool(row.get("kw_ok"))
                has_valid = int(row.get("citation_valid_count") or 0) > 0
                if kw_ok and has_valid:
                    answerable_correct += 1
    metrics = {
        "policy": policy,
        "policy_zh": POLICY_ZH[policy],
        "answerable_n": answerable_total,
        "unanswerable_n": unanswerable_total,
        "answerable_correct": answerable_correct,
        "answer_accuracy": _pct(answerable_correct, answerable_total),
        "over_refusal_count": over_refusal,
        "over_refusal_rate": _pct(over_refusal, answerable_total),
        "refused_answerable": refused_answerable,
        "unanswerable_refused": unanswerable_refused,
        "refusal_accuracy": _pct(unanswerable_refused, unanswerable_total),
        "new_refusals": refused_out,
    }
    gates = {
        "G1_over_refusal_not_above_19_of_90": over_refusal <= 19,
        "G2_answer_accuracy_at_least_62_of_90": answerable_correct >= 62,
        "G3_unanswerable_refusal_not_below_30_of_30": unanswerable_refused == 30,
    }
    metrics["gates"] = gates
    metrics["all_gates_pass"] = all(gates.values())
    return metrics


def judge_metrics(
    gold: list[dict[str, Any]] | None, judge_rows: list[dict[str, Any]] | None
) -> dict[str, Any] | None:
    if not judge_rows:
        return None
    ok_rows = [r for r in judge_rows if r.get("verdict") in STATUSES]
    errors = len(judge_rows) - len(ok_rows)
    latencies = [float(r.get("latency_ms") or 0.0) for r in judge_rows]
    prompt_tokens = sum(int(r.get("prompt_tokens") or 0) for r in judge_rows)
    completion_tokens = sum(int(r.get("completion_tokens") or 0) for r in judge_rows)
    cost = sum(float(r.get("cost_usd") or 0.0) for r in judge_rows)
    verdict_counts = Counter(r.get("verdict") for r in judge_rows if r.get("verdict"))
    out: dict[str, Any] = {
        "calls": len(judge_rows),
        "errors": errors,
        "error_ids": [r.get("claim_id") for r in judge_rows if r.get("verdict") is None],
        "error_details": [
            {"claim_id": r.get("claim_id"), "error": str(r.get("error") or "")[:220]}
            for r in judge_rows
            if r.get("verdict") is None
        ],
        "verdict_counts": dict(verdict_counts),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": cost if cost > 0 else None,
        "cost_note": (
            None
            if cost > 0
            else "pricing unavailable (settings prices 0 and no gateway pricing); "
            "cost not computed - $0.0 must not be read as free"
        ),
        "latency_ms": {
            "total": sum(latencies),
            "mean": statistics.mean(latencies) if latencies else None,
            "median": statistics.median(latencies) if latencies else None,
            "p95": _p95(latencies),
        },
        "model": next((r.get("model") for r in judge_rows if r.get("model")), None),
    }
    if gold:
        gold_by_id = {g["claim_id"]: g for g in gold}
        agree_ai = 0
        agree_auto = 0
        n = 0
        matrix_ai = {a: {b: 0 for b in STATUSES} for a in STATUSES}
        for r in ok_rows:
            g = gold_by_id.get(r.get("claim_id"))
            if not g:
                continue
            n += 1
            agree_ai += int(r["verdict"] == g["ai_label"])
            agree_auto += int(r["verdict"] == g["auto_status"])
            matrix_ai[g["ai_label"]][r["verdict"]] += 1
        out["vs_ai_gold"] = {
            "n": n,
            "agree": agree_ai,
            "agreement": agree_ai / n if n else None,
        }
        out["vs_deterministic"] = {
            "n": n,
            "agree": agree_auto,
            "agreement": agree_auto / n if n else None,
        }
        out["confusion_ai_rows_judge_cols"] = matrix_ai
        out["disagreements_vs_ai"] = [
            {
                "claim_id": r.get("claim_id"),
                "ai_label": gold_by_id[r["claim_id"]]["ai_label"],
                "judge_verdict": r["verdict"],
                "reason": r.get("reason"),
            }
            for r in ok_rows
            if r.get("claim_id") in gold_by_id
            and r["verdict"] != gold_by_id[r["claim_id"]]["ai_label"]
        ]
    return out


# --------------------------------------------------------------------------- #
# 4. Optional LLM judge
# --------------------------------------------------------------------------- #
def run_llm_judge(
    rows_by_id: dict[str, dict[str, Any]],
    sample: list[dict[str, Any]],
    h6_meta: dict[str, Any],
) -> list[dict[str, Any]]:
    from shared.config import load_settings
    from shared.llm import LLMClient

    settings = load_settings()
    model = settings.model or h6_meta.get("model")
    pricing = (h6_meta.get("pricing_usd_per_1m") or {})
    price = pricing if model == h6_meta.get("model") else None
    price_overrides = None
    if isinstance(price, dict):
        price_overrides = {
            model: (float(price.get("input", 0.0)), float(price.get("output", 0.0)))
        }
    client = LLMClient(settings, price_overrides=price_overrides)
    out: list[dict[str, Any]] = []
    for item in sample:
        row = rows_by_id[item["question_id"]]
        index = int(item["claim_id"].split("#", 1)[1])
        checked = evaluate_answer_with_judge(
            row, client, model=model, claim_indices=[index]
        )
        claim = next(
            c for c in checked["claims"] if c["index"] == index
        )
        judge = dict(claim["judge"])
        judge["claim_id"] = item["claim_id"]
        judge["model"] = judge.get("model") or model
        out.append(judge)
        print(
            f"judge {item['claim_id']}: {judge.get('verdict')} "
            f"({judge.get('latency_ms', 0):.0f} ms)",
            flush=True,
        )
    return out


# --------------------------------------------------------------------------- #
# 5. Rendering
# --------------------------------------------------------------------------- #
def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def render_report(summary: dict[str, Any]) -> str:
    det = summary["deterministic"]
    policies = summary["policies"]
    gm = summary.get("gold_metrics")
    jm = summary.get("judge_metrics")
    lines: list[str] = []
    lines.append("# N1-P1 claim 级支持校验 + 拒答校准：离线评估报告")
    lines.append("")
    lines.append(
        "> 本报告由 `real_datasheet_qa/experiments/p1_claim_support/evaluate_p1.py` "
        "在冻结的 H6 120 题结果上离线生成。**不是新的 H6 成绩**，不改 `ask.py` / "
        "`eval.py` 默认行为，不改任何既有产物。"
    )
    lines.append(
        f"> 预注册：`docs/literature/n1-preregistration-p1-claim-support.md`；"
        f"checker：`{CHECKER_VERSION}`。"
    )
    lines.append("")
    lines.append("## 1. 基线与范围")
    lines.append("")
    h6 = summary["h6_baseline"]
    lines.append(
        f"- H6 基线：可答准确率 {h6['answer_correct']}/90（{h6['answer_accuracy']*100:.1f}%）、"
        f"过度拒答 {h6['over_refusal_count']}/90（{h6['over_refusal_rate']*100:.1f}%）、"
        f"不可答拒答 {h6['refusal_correct']}/30（{h6['refusal_accuracy']*100:.1f}%）、"
        f"有效引用 {h6['citation_valid']}/{h6['citation_proposed']}。"
    )
    lines.append(
        "- 本任务只做 claim 级支持校验与拒答策略离线模拟；不改默认行为、不做 git 写、"
        "不读 PDF、不声称人工金标。"
    )
    lines.append("")
    lines.append("## 2. 确定性 checker 运行情况")
    lines.append("")
    rt = det["runtime_ms"]
    lines.append(
        f"- 处理 {det['records']} 题结果，总耗时 {rt['total']:.1f} ms，"
        f"每题均值 {rt['mean']:.3f} ms，P95 {rt['p95']:.3f} ms（本地 CPU、纯函数）。"
    )
    lines.append(
        f"- 共切分 {det['claims_total']} 条 claims；全部 {det['records']} 题中 "
        f"supported={det['all_status']['supported']} / unsupported={det['all_status']['unsupported']} / "
        f"no_evidence={det['all_status']['no_evidence']}。"
    )
    us = det.get("unsupported_answerable_claims") or []
    if us:
        lines.append(
            "- 非拒答可答作答中的 unsupported claims："
            + "；".join(
                f"`{u['question_id']}#{u['index']}`（{u['reason']}"
                + (f"，缺 {', '.join(u['required_missing'])}" if u["required_missing"] else "")
                + "）"
                for u in us
            )
            + "。"
        )
    lines.append("")
    lines.append("### 2.1 各群体 claim 状态（非拒答作答 vs 拒答文本）")
    lines.append("")
    rows = []
    for name, block in det["groups"].items():
        n = block["claims"]
        sc = block["status"]
        rows.append(
            [
                name,
                str(n),
                f"{sc['supported']} ({_fmt_pct(sc['supported'], n)})",
                f"{sc['unsupported']} ({_fmt_pct(sc['unsupported'], n)})",
                f"{sc['no_evidence']} ({_fmt_pct(sc['no_evidence'], n)})",
                json.dumps(block["support_kind"], ensure_ascii=False),
            ]
        )
    lines.append(
        _table(
            ["群体", "claims", "supported", "unsupported", "no_evidence", "support_kind"],
            rows,
        )
    )
    lines.append("")
    lines.append("### 2.2 按题型（非拒答作答中的可答题）")
    lines.append("")
    rows = []
    for qtype, block in det["answered_answerable_by_type"].items():
        n = block["claims"]
        sc = block["status"]
        rows.append(
            [
                qtype,
                str(n),
                f"{sc['supported']} ({_fmt_pct(sc['supported'], n)})",
                f"{sc['unsupported']} ({_fmt_pct(sc['unsupported'], n)})",
                f"{sc['no_evidence']} ({_fmt_pct(sc['no_evidence'], n)})",
            ]
        )
    lines.append(_table(["题型", "claims", "supported", "unsupported", "no_evidence"], rows))
    lines.append("")
    lines.append("### 2.3 整体建议分布（120 题）")
    lines.append("")
    rec = det["recommendations"]
    lines.append(
        _table(
            ["建议", "全量", "可答作答", "可答已拒答（过度拒答）", "不可答拒答"],
            [
                [
                    k,
                    str(rec["all"].get(k, 0)),
                    str(rec["answered_answerable"].get(k, 0)),
                    str(rec["over_refused"].get(k, 0)),
                    str(rec["unanswerable"].get(k, 0)),
                ]
                for k in ("accepted", "refused", "flagged")
            ],
        )
    )
    lines.append("")
    lines.append("## 3. 拒答策略模拟与预注册门禁")
    lines.append("")
    lines.append(
        "门禁（预注册）：G1 过度拒答 ≤ 19/90（21.1%）、G2 可答准确率 ≥ 62/90（68.9%，"
        "H6 口径）、G3 不可答拒答 = 30/30。"
    )
    lines.append("")
    rows = []
    for p in policies:
        gates = p["gates"]
        rows.append(
            [
                f"`{p['policy']}`<br>{p['policy_zh']}",
                str(p["answerable_correct"]),
                f"{p['answer_accuracy']*100:.1f}%",
                str(p["over_refusal_count"]),
                f"{p['over_refusal_rate']*100:.1f}%",
                str(p["unanswerable_refused"]),
                "✅" if gates["G1_over_refusal_not_above_19_of_90"] else "❌",
                "✅" if gates["G2_answer_accuracy_at_least_62_of_90"] else "❌",
                "✅" if gates["G3_unanswerable_refusal_not_below_30_of_30"] else "❌",
                "通过" if p["all_gates_pass"] else "未通过",
            ]
        )
    lines.append(
        _table(
            ["策略", "可答正确", "准确率", "过度拒答", "过度拒答率", "不可答拒答",
             "G1", "G2", "G3", "总判定"],
            rows,
        )
    )
    lines.append("")
    for p in policies:
        if p["new_refusals"]:
            lines.append(
                f"- `{p['policy']}` 新增拒答题：{', '.join(p['new_refusals'])}"
            )
    lines.append("")
    lines.append("## 4. AI 辅助 claim 金标（**非人工**）")
    lines.append("")
    if gm is None:
        lines.append("- 未提供 `gold_labels_ai.json`，本轮未计算金标对照。")
    else:
        lines.append(
            f"- 标注者：`{gm['labeler']}`（LLM 代理在本会话按固定规则标注，"
            "**不是人工金标**，未做多人一致性）。"
        )
        lines.append(
            f"- 分层抽样 {gm['n']} 条 claims；确定性判定与 AI 标签一致 "
            f"{gm['agree']}/{gm['n']} = {gm['agreement']*100:.1f}% "
            f"（Wilson 95% CI {gm['wilson_95'][0]*100:.1f}%–{gm['wilson_95'][1]*100:.1f}%）；"
            f"中/低置信度 AI 标签 {gm['low_or_medium_confidence']} 条。"
        )
        lines.append(
            f"- AI 标签分布：{json.dumps(gm['ai_label_counts'], ensure_ascii=False)}；"
            f"自动状态分布（样本内）：{json.dumps(gm['auto_status_counts'], ensure_ascii=False)}。"
        )
        lines.append("")
        lines.append("### 4.1 自动状态 × AI 标签 混淆矩阵")
        lines.append("")
        m = gm["confusion_auto_rows_ai_cols"]
        lines.append(
            _table(
                ["auto \\ AI", *STATUSES],
                [[a, *[str(m[a][b]) for b in STATUSES]] for a in STATUSES],
            )
        )
        lines.append("")
        rows = []
        for stratum, block in gm["by_stratum"].items():
            lo, hi = block["wilson_95"]
            rows.append(
                [
                    stratum,
                    str(block["n"]),
                    f"{block['agree']}/{block['n']}",
                    f"{block['agreement']*100:.1f}%",
                    f"{lo*100:.1f}%–{hi*100:.1f}%",
                    json.dumps(block["auto_counts"], ensure_ascii=False),
                    json.dumps(block["ai_counts"], ensure_ascii=False),
                ]
            )
        lines.append(_table(["分层", "n", "一致", "一致率", "Wilson 95%", "auto 分布", "AI 分布"], rows))
        lines.append("")
        lines.append("### 4.2 各状态 precision / recall（以 AI 标签为参照，非人工金标）")
        lines.append("")
        rows = []
        for label in STATUSES:
            b = gm["per_label"][label]
            p = "—" if b["precision"] is None else f"{b['precision']*100:.1f}%"
            r = "—" if b["recall"] is None else f"{b['recall']*100:.1f}%"
            rows.append([label, str(b["support_ai"]), p, r])
        lines.append(_table(["状态", "AI 支持数", "precision", "recall"], rows))
    lines.append("")
    lines.append("## 5. 可选 LLM 裁判（二级对照，不参与门禁）")
    lines.append("")
    if jm is None:
        lines.append("- 本轮未运行 LLM 裁判（未传 `--llm-judge`）。")
    else:
        lat = jm["latency_ms"]
        cost_txt = (
            f"${jm['cost_usd']:.6f}"
            if jm.get("cost_usd") is not None
            else "未计算（无可用定价；`$0` 不得解读为免费）"
        )
        lines.append(
            f"- 模型：`{jm.get('model')}`；调用 {jm['calls']} 次，失败/解析失败 {jm['errors']} 次"
            f"（{', '.join(str(x) for x in jm.get('error_ids', [])) or '无'}）；"
            f"延迟合计 {lat['total']:.1f} ms，均值 {lat['mean']:.1f} ms，"
            f"P95 {lat['p95']:.1f} ms；tokens prompt={jm['prompt_tokens']} / "
            f"completion={jm['completion_tokens']}；成本 {cost_txt}。"
        )
        lines.append(f"- 裁判 verdict 分布：{json.dumps(jm['verdict_counts'], ensure_ascii=False)}。")
        for err in jm.get("error_details") or []:
            lines.append(f"- 失败详情 `{err['claim_id']}`：`{err['error']}`（按预注册不调大预算/不重跑）。")
        if "vs_ai_gold" in jm:
            lines.append(
                f"- 与 AI 辅助金标一致 {jm['vs_ai_gold']['agree']}/{jm['vs_ai_gold']['n']} = "
                f"{jm['vs_ai_gold']['agreement']*100:.1f}%；"
                f"与确定性 checker 一致 {jm['vs_deterministic']['agree']}/"
                f"{jm['vs_deterministic']['n']} = {jm['vs_deterministic']['agreement']*100:.1f}%。"
            )
            m = jm["confusion_ai_rows_judge_cols"]
            lines.append("")
            lines.append(_table(["AI \\ judge", *STATUSES], [[a, *[str(m[a][b]) for b in STATUSES]] for a in STATUSES]))
            dis = jm.get("disagreements_vs_ai") or []
            if dis:
                lines.append("")
                lines.append("与 AI 辅助金标的分歧（供人工复核）：")
                lines.append("")
                for d in dis[:8]:
                    lines.append(
                        f"- `{d['claim_id']}`：AI=`{d['ai_label']}`，judge=`{d['judge_verdict']}` — {d['reason']}"
                    )
        same_model = summary["meta"].get("judge_same_model_as_answer")
        if same_model:
            bias_note = (
                "裁判与 H6 答案模型相同，存在同源自偏好风险；"
            )
        else:
            bias_note = (
                f"裁判模型（`{jm.get('model')}`）与 H6 答案模型"
                f"（`{summary['meta'].get('h6_answer_model')}`）不同，同源自我偏好风险不适用；"
            )
        lines.append(
            "- 披露：单次调用、无自一致投票、无人工校准；" + bias_note
            + "仍存在位置/冗长/跨语言/提示敏感与推理型模型 token 预算风险（本轮 1 次空回复），"
            "且每条 claim 1 次调用带来额外延迟与 token 成本；仅作诊断，不用于门禁。"
        )
    lines.append("")
    lines.append("## 6. 关键样例与能力边界")
    lines.append("")
    ev = summary.get("examples", [])
    for ex in ev:
        lines.append(
            f"- **{ex['id']}**（{ex['type']}，H6 refused={ex['h6_refused']}，"
            f"checker 建议={ex['recommendation']}，H6 correct={ex['correct']}）：{ex['note']}"
        )
    lines.append("")
    lines.append("## 7. 结论与建议")
    lines.append("")
    for sentence in summary["conclusion"]:
        lines.append(f"- {sentence}")
    lines.append("")
    lines.append("## 8. 局限与未做事项")
    lines.append("")
    for item in summary["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 6. Main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--llm-judge", action="store_true", help="run optional LLM judge on sampled claims")
    args = parser.parse_args(argv)

    rows = [
        json.loads(line)
        for line in args.results.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(rows) != 120:
        raise SystemExit(f"expected 120 H6 rows, got {len(rows)}")
    rows_by_id = {r["id"]: r for r in rows}
    h6_meta = json.loads(DEFAULT_H6_SUMMARY.read_text(encoding="utf-8"))["meta"]

    checked, timings = run_deterministic(rows)
    _write_jsonl(HERE / "eval_results_auto.jsonl", checked)

    sample = build_sample(rows, checked)
    _write_jsonl(HERE / "sample_for_ai_labeling.jsonl", sample)

    gold_labels_path = HERE / "gold_labels_ai.json"
    gold: list[dict[str, Any]] | None = None
    if gold_labels_path.exists():
        labels = load_ai_labels(gold_labels_path)
        gold = merge_gold(sample, checked, labels)
        _write_jsonl(HERE / "claim_gold_ai.jsonl", gold)
        write_human_review_csv(HERE / "human_review.csv", gold)

    judge_rows_path = HERE / "judge_results.jsonl"
    if args.llm_judge:
        judge_rows = run_llm_judge(rows_by_id, sample, h6_meta)
        _write_jsonl(judge_rows_path, judge_rows)
    elif judge_rows_path.exists():
        judge_rows = load_jsonl(judge_rows_path)
    else:
        judge_rows = None

    # Aggregate deterministic metrics.
    claims_total = sum(len(c["claims"]) for c in checked)
    all_status = Counter()
    for c in checked:
        for cl in c["claims"]:
            all_status[cl["status"]] += 1
    answered_aa = [
        c for c in checked if not rows_by_id[c["id"]]["should_refuse"] and not rows_by_id[c["id"]]["refused"]
    ]
    answered_aa_claims = [cl for c in answered_aa for cl in c["claims"]]
    refused_claims = [
        cl for c in checked if rows_by_id[c["id"]]["refused"] for cl in c["claims"]
    ]
    answered_aa_by_type: dict[str, dict[str, Any]] = {}
    for qtype in ("simple", "multi_hop", "table_timing"):
        items = [c for c in answered_aa if c["type"] == qtype]
        cl = [x for c in items for x in c["claims"]]
        answered_aa_by_type[qtype] = {
            "claims": len(cl),
            "status": dict(_status_counts(cl)),
        }
    rec_all = Counter(c["overall"]["recommendation"] for c in checked)
    rec_groups = {
        "all": dict(rec_all),
        "answered_answerable": dict(
            Counter(c["overall"]["recommendation"] for c in answered_aa)
        ),
        "over_refused": dict(
            Counter(
                c["overall"]["recommendation"]
                for c in checked
                if rows_by_id[c["id"]]["refused"] and not rows_by_id[c["id"]]["should_refuse"]
            )
        ),
        "unanswerable": dict(
            Counter(
                c["overall"]["recommendation"]
                for c in checked
                if rows_by_id[c["id"]]["should_refuse"]
            )
        ),
    }
    h6_summary = json.loads(DEFAULT_H6_SUMMARY.read_text(encoding="utf-8"))["summary"]["all"]
    h6_baseline = {
        "answer_correct": h6_summary["answer_correct"],
        "answer_accuracy": h6_summary["answer_accuracy"],
        "over_refusal_count": h6_summary["over_refusal_count"],
        "over_refusal_rate": h6_summary["over_refusal_rate"],
        "refusal_correct": h6_summary["refusal_correct"],
        "refusal_accuracy": h6_summary["refusal_accuracy"],
        "citation_valid": h6_summary["citation_valid_citations"],
        "citation_proposed": h6_summary["citation_proposed"],
    }
    policies = [simulate_policy(rows, checked, p) for p in POLICIES]
    gm = gold_metrics(gold)
    jm = judge_metrics(gold, judge_rows)

    # Key examples for the report.
    checked_by_id = {c["id"]: c for c in checked}
    examples = []
    for qid, note in (
        ("q054", "第二小问引用被拒；checker 将第 2 条 claim 标为 unsupported（被拒引文主导），整体建议 refused。"),
        ("q063", "第一小问关键数值仅在被拒引文中；checker 标 unsupported，整体建议 refused；原 H6 判对。"),
        ("q007", "推导值 10 ms 未出现在任何有效引文中，被标 unsupported——确定性 checker 的已知假阴性类型。"),
        ("q033", "答案补充了未出现在引文（仅 'data rate up to 150 Mbps'）中的 802.11n/MCS0-7/20/40 MHz 细节，被标 unsupported——对“未引用细节”的合理严格判定。"),
        ("q035", "答案补充 10K 上拉电阻不在所引引文中，被标 unsupported——同样是对未引用细节的严格判定。"),
        ("q043", "答案与所选引文（p.17 100mA）自洽但选错页（gold 为 p.1 200mA）；checker 无法发现来源选择错误。"),
        ("q060", "答案引用了含 40V 刻度值的有效引文但把坐标刻度当测试条件；checker token 覆盖判 supported（漏检），AI 辅助金标判 unsupported，LLM 裁判也判 supported——语义误读的典型盲区。"),
        ("q085", "模型调用失败导致空答案；无 claims，整体建议 flagged。"),
    ):
        c = checked_by_id.get(qid)
        if not c:
            continue
        examples.append(
            {
                "id": qid,
                "type": c["type"],
                "recommendation": c["overall"]["recommendation"],
                "h6_refused": bool(rows_by_id[qid].get("refused")),
                "correct": rows_by_id[qid]["correct"],
                "note": note,
            }
        )

    passing_policies = [p["policy"] for p in policies if p["all_gates_pass"] and p["policy"] != "audit_only"]
    conclusion: list[str] = []
    aa_supported = sum(v["status"]["supported"] for v in answered_aa_by_type.values())
    aa_unsupported = sum(v["status"]["unsupported"] for v in answered_aa_by_type.values())
    aa_no_evidence = sum(v["status"]["no_evidence"] for v in answered_aa_by_type.values())
    conclusion.append(
        f"确定性 claim 支持率（非拒答可答作答，n={len(answered_aa_claims)}）："
        f"supported {aa_supported}/{len(answered_aa_claims)}"
        f"（{_fmt_pct(aa_supported, len(answered_aa_claims))}），"
        f"unsupported {aa_unsupported}/{len(answered_aa_claims)}"
        f"（{_fmt_pct(aa_unsupported, len(answered_aa_claims))}），"
        f"no_evidence {aa_no_evidence}/{len(answered_aa_claims)}"
        f"（{_fmt_pct(aa_no_evidence, len(answered_aa_claims))}）。"
    )
    if passing_policies:
        conclusion.append(
            f"门禁通过的非审计策略：{', '.join(passing_policies)}（仅为离线模拟，仍需人工/留出集复核后才可讨论接入）。"
        )
    else:
        conclusion.append(
            "所有会新增拒答的策略均未同时通过 G1–G3：本 120 题基线的过度拒答已恰为 19/90（21.1%），"
            "**没有任何新增拒答余量**；任何新增拒答都会使 G1 破线（多数还会使 G2 下降）。"
            "因此结论是**暂缓启用自动拒答/claim 级拦截**，最多以 audit-only 方式记录 flagged/refused 建议供人工复核。"
        )
    conclusion.append(
        "`audit_only` 通过 G1–G3 但只是不新增拒答、指标与 H6 完全相同，不能作为改进证据。"
    )
    conclusion.append(
        "确定性 checker 能抓住 q054 式“某条断言仅由被拒引文支撑”的缺陷，但也会误伤正确断言"
        "（推导值 q007 的 10 ms、未引用细节 q033/q035；q063 亦为原判正确的题目），"
        "且不能发现选错来源（q043）或语义误读（q060 把刻度 40 当测试条件）。"
    )
    conclusion.append(
        "AI 辅助金标与可选的 LLM 裁判均不是人工金标；若要用于上线决策，需先完成 `human_review.csv` 的人工复核及新留出集验证。"
    )

    limitations = [
        "AI 辅助金标 `labeler = \"ai-assisted (NOT human)\"`，由 LLM 代理标注，非人工、非多人、无 IAA；标注者非盲（已读 n1-v0.1-keyword-review.md），且可选裁判同样由本会话/同网关 LLM 调用，二者相关性可能抬高表面一致；不能当人工金标。",
        "确定性 checker 基于 token 覆盖，不懂语义等价、中文同义改写、简单推导或数值单位换算；会把部分正确但需推理的断言（如 q007 的 10 ms）判为 unsupported；也会因引文未包含被补充的细节（q033/q035）而严格标 unsupported；中文纯转述且无锚点的断言只能弱支持或 no_evidence。",
        "无法发现选错页面/来源（q043）或把坐标刻度误当测试条件（q060，token 均在引文中但语义错）；单位只记录不门禁；引文被拒与有效引文无关时 unsupported/no_evidence 边界存在分类歧义（AI 标 unsupported、LLM 裁判标 no_evidence 如 q054#1）。",
        "样本为部分抽样（实际 67 条：S-A 51、S-B 4、S-C 12），且多数为明显 supported/拒绝文本 no_evidence，一致率 98.5% 被容易样本抬高，不能代表 120 题全量；refused 分层的拒答文本按其元断言标 no_evidence，不混入支持率主指标。",
        "LLM 裁判单次、无投票、无人工校准；实际模型 `group/claude-chain` 与 H6 答案模型 `deepseek-v4.1-flash` 不同（同源自我偏好风险不适用），但仍有位置/冗长/跨语言/提示敏感偏差；推理型模型在 max_tokens=512 下出现 1 次空回复（q055#1）；成本因无可用定价未计算（tokens 已报）；延迟均值约 3.34 s/claim，随 claim 数线性增加，本轮仅在样本上测量。",
        "本轮未修改 ask.py，未在真实服务接入；未读取 PDF；未做 v0.2 留出集确认。",
    ]

    unsupported_answerable_claims = [
        {
            "question_id": c["id"],
            "index": cl["index"],
            "reason": cl["reason"],
            "required_missing": cl["required_missing"],
            "text": cl["text"],
        }
        for c in answered_aa
        for cl in c["claims"]
        if cl["status"] == "unsupported"
    ]

    summary = {
        "meta": {
            "checker_version": CHECKER_VERSION,
            "seed": SEED,
            "labeler": LABELER,
            "frozen_results": str(args.results.relative_to(ROOT)),
            "h6_answer_model": h6_meta.get("model"),
            "judge_model": jm.get("model") if jm else None,
            "judge_same_model_as_answer": bool(
                jm and jm.get("model") and jm.get("model") == h6_meta.get("model")
            ),
            "llm_judge_ran_this_call": args.llm_judge,
            "llm_judge_used": judge_rows is not None,
            "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "h6_baseline": h6_baseline,
        "deterministic": {
            "records": len(checked),
            "claims_total": claims_total,
            "all_status": dict(_status_counts([cl for c in checked for cl in c["claims"]])),
            "runtime_ms": {
                "total": sum(timings),
                "mean": statistics.mean(timings) if timings else None,
                "median": statistics.median(timings) if timings else None,
                "p95": _p95(timings),
            },
            "groups": {
                "answered_answerable": {
                    "claims": len(answered_aa_claims),
                    "status": dict(_status_counts(answered_aa_claims)),
                    "support_kind": dict(Counter(cl["support_kind"] for cl in answered_aa_claims)),
                },
                "refused_answer_text": {
                    "claims": len(refused_claims),
                    "status": dict(_status_counts(refused_claims)),
                    "support_kind": dict(Counter(cl["support_kind"] for cl in refused_claims)),
                },
            },
            "answered_answerable_by_type": answered_aa_by_type,
            "unsupported_answerable_claims": unsupported_answerable_claims,
            "recommendations": rec_groups,
        },
        "policies": policies,
        "sample": {
            "n": len(sample),
            "strata": dict(Counter(s["stratum"] for s in sample)),
            "types": dict(Counter(s["type"] for s in sample)),
        },
        "gold_metrics": gm,
        "judge_metrics": jm,
        "examples": examples,
        "conclusion": conclusion,
        "limitations": limitations,
    }
    write_json(HERE / "summary.json", summary)
    (HERE / "report.md").write_text(render_report(summary), encoding="utf-8")

    print(f"records={len(checked)} claims={claims_total}")
    print(f"all_status={summary['deterministic']['all_status']}")
    print(f"answered_answerable={summary['deterministic']['groups']['answered_answerable']['status']}")
    for p in policies:
        print(
            f"policy {p['policy']}: correct={p['answerable_correct']}/90 "
            f"over_refusal={p['over_refusal_count']}/90 "
            f"unans_refused={p['unanswerable_refused']}/30 "
            f"gates={p['gates']} all_pass={p['all_gates_pass']}"
        )
    if gm:
        print(
            f"gold n={gm['n']} agree={gm['agree']} ({gm['agreement']*100:.1f}%) "
            f"wilson={gm['wilson_95']}"
        )
    if jm:
        cost_dbg = f"${jm['cost_usd']:.6f}" if jm.get("cost_usd") is not None else "n/a"
        print(
            f"judge calls={jm['calls']} errors={jm['errors']} "
            f"verdicts={jm['verdict_counts']} cost={cost_dbg} "
            f"latency_mean={jm['latency_ms']['mean']:.1f}ms"
        )
    print(f"sample n={len(sample)} strata={summary['sample']['strata']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
