"""Evaluate EE-Datasheet-QA on the 120-question benchmark.

Metrics: retrieval recall@1/@5 (chunk-level gold page and document-level),
answer accuracy (expected keywords + verified citations), citation validity,
refusal accuracy on unanswerable questions, over-refusal on answerable ones,
per-type breakdown, average latency and USD cost.

Run:
    python real_datasheet_qa/eval.py --dry-run          # no LLM calls
    python real_datasheet_qa/eval.py --limit 10 --report real_datasheet_qa/report_partial.md
    python real_datasheet_qa/eval.py                    # full 120 questions (calls LLM)
    python real_datasheet_qa/eval.py --report-only      # regenerate report.md from results
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.ask import answer_question  # noqa: E402
from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    PKG_DIR,
    load_jsonl,
    load_manifest,
    locate_quote,
    match_text,
    squash,
    write_json,
    write_jsonl,
)
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from real_datasheet_qa.verify_questions import validate_questions  # noqa: E402
from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402

TYPES = ("simple", "multi_hop", "table_timing", "unanswerable")
RETRIEVAL_KEYS = (
    "chunk_recall@1",
    "chunk_recall@5",
    "doc_recall@1",
    "doc_recall@5",
    "hit@1",
    "hit@5",
    "full_hit@1",
    "full_hit@5",
)


# --------------------------------------------------------------------------- #
# Scoring (shared with baseline.py)
# --------------------------------------------------------------------------- #
def verify_returned_citations(
    citations: list[dict[str, Any]], page_lookup: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Independently re-verify returned citations against page text."""
    valid: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    for cit in citations or []:
        if not isinstance(cit, dict):
            invalid.append({"citation": cit, "reason": "not an object"})
            continue
        doc, page, quote = cit.get("doc"), cit.get("page"), cit.get("quote")
        if not isinstance(doc, str) or not isinstance(page, int) or not isinstance(quote, str):
            invalid.append({"citation": cit, "reason": "missing doc/page/quote"})
            continue
        text = page_lookup(doc, page) if page_lookup else ""
        if (
            text
            and len(squash(quote)) >= 8
            and (quote in text or locate_quote(text, quote) is not None)
        ):
            valid.append(cit)
        else:
            invalid.append({"citation": cit, "reason": "quote not a substring of page text"})
    return valid, invalid


def score_answer(
    item: dict[str, Any],
    result: dict[str, Any],
    page_lookup: Any = None,
) -> dict[str, Any]:
    """Score one answer. Same scorer for LLM pipeline and degraded baseline."""
    is_unanswerable = item["type"] == "unanswerable"
    refused = bool(result.get("refused"))
    citations = list(result.get("citations") or [])
    rejected = list(result.get("rejected_citations") or [])
    valid, invalid = verify_returned_citations(citations, page_lookup)
    proposed = len(citations) + len(rejected)
    base: dict[str, Any] = {
        "refused": refused,
        "citation_valid_count": len(valid),
        "citation_invalid_count": len(invalid),
        "citation_proposed": proposed,
        "citations_verified": valid,
        "citations_invalid": invalid,
    }
    if is_unanswerable:
        return {
            **base,
            "correct": refused,
            "over_refusal": False,
            "kw_ok": None,
            "matched_keywords": [],
            "missing_keywords": [],
        }
    keywords = list(item.get("expected_keywords") or [])
    answer_norm = match_text(str(result.get("answer", "")))
    matched = [kw for kw in keywords if match_text(kw) in answer_norm]
    missing = [kw for kw in keywords if kw not in matched]
    kw_ok = bool(keywords) and not missing
    has_valid_citation = len(valid) > 0
    correct = (not refused) and kw_ok and has_valid_citation
    return {
        **base,
        "correct": correct,
        "over_refusal": refused,
        "kw_ok": kw_ok,
        "matched_keywords": matched,
        "missing_keywords": missing,
    }


def retrieval_metrics(
    item: dict[str, Any], hits: list[dict[str, Any]], ks: tuple[int, ...] = (1, 5)
) -> dict[str, float] | None:
    if item["type"] == "unanswerable":
        return None
    gold_pages = {(g["doc"], int(g["page"])) for g in item["gold_pages"]}
    gold_docs = set(item["expected_docs"])
    out: dict[str, float] = {}
    for k in ks:
        top = hits[:k]
        top_pairs = {(h["doc"], int(h["page"])) for h in top}
        top_docs = {h["doc"] for h in top}
        out[f"chunk_recall@{k}"] = (
            len(gold_pages & top_pairs) / len(gold_pages) if gold_pages else 0.0
        )
        out[f"doc_recall@{k}"] = (
            len(gold_docs & top_docs) / len(gold_docs) if gold_docs else 0.0
        )
        out[f"hit@{k}"] = 1.0 if (gold_pages & top_pairs) else 0.0
        out[f"full_hit@{k}"] = 1.0 if gold_pages and gold_pages <= top_pairs else 0.0
    return out


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #
def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return ordered[idx]


def aggregate(records: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {"all": records}
    for t in TYPES:
        groups[t] = [r for r in records if r["type"] == t]
    summary: dict[str, Any] = {}
    for name, rows in groups.items():
        answerable = [r for r in rows if not r["should_refuse"]]
        unanswerable = [r for r in rows if r["should_refuse"]]
        ret_vals = {
            key: _mean([r["retrieval"][key] for r in answerable if r.get("retrieval")])
            for key in RETRIEVAL_KEYS
        }
        latencies = [float(r["latency_ms"]) for r in rows]
        proposed = sum(int(r["citation_proposed"]) for r in rows)
        valid = sum(int(r["citation_valid_count"]) for r in rows)
        summary[name] = {
            "n": len(rows),
            "n_answerable": len(answerable),
            "n_unanswerable": len(unanswerable),
            "answer_correct": sum(1 for r in answerable if r["correct"]),
            "answer_accuracy": (
                _mean([1.0 if r["correct"] else 0.0 for r in answerable]) if answerable else None
            ),
            "refusal_correct": sum(1 for r in unanswerable if r["refused"]),
            "refusal_accuracy": (
                _mean([1.0 if r["refused"] else 0.0 for r in unanswerable]) if unanswerable else None
            ),
            "over_refusal_count": sum(1 for r in answerable if r["refused"]),
            "over_refusal_rate": (
                _mean([1.0 if r["refused"] else 0.0 for r in answerable]) if answerable else None
            ),
            "parse_error_rate": _mean([1.0 if r.get("parse_error") else 0.0 for r in rows]),
            "model_error_rate": _mean([1.0 if r.get("model_error") else 0.0 for r in rows]),
            "citation_valid_citations": valid,
            "citation_proposed": proposed,
            "citation_valid_rate": (valid / proposed) if proposed else None,
            "answers_with_valid_citation_rate": (
                _mean([1.0 if r["citation_valid_count"] > 0 else 0.0 for r in rows]) if rows else None
            ),
            "retrieval": ret_vals,
            "latency_ms_mean": _mean(latencies),
            "latency_ms_median": statistics.median(latencies) if latencies else 0.0,
            "latency_ms_p95": _p95(latencies),
            "retrieval_ms_mean": _mean([float(r["retrieval_ms"]) for r in rows]),
            "prompt_tokens": sum(int(r["prompt_tokens"]) for r in rows),
            "completion_tokens": sum(int(r["completion_tokens"]) for r in rows),
            "cost_usd_total": sum(float(r["cost_usd"]) for r in rows),
            "cost_usd_mean": _mean([float(r["cost_usd"]) for r in rows]),
        }
    return summary


# --------------------------------------------------------------------------- #
# Pricing / LLM plumbing
# --------------------------------------------------------------------------- #
def gateway_pricing(settings: Any, model: str) -> tuple[float, float] | None:
    """Read per-token pricing from the local gateway /models/<id> endpoint."""
    import httpx

    url = f"{settings.base_url.rstrip('/')}/models/{model}"
    try:
        resp = httpx.get(
            url, headers={"Authorization": f"Bearer {settings.api_key}"}, timeout=10.0
        )
        if resp.status_code != 200:
            return None
        pricing = resp.json().get("pricing") or {}
        prompt = float(pricing.get("prompt"))
        completion = float(pricing.get("completion"))
        if prompt > 0 and completion > 0:
            return (prompt * 1e6, completion * 1e6)
    except Exception:  # noqa: BLE001 - pricing probe is best-effort
        return None
    return None


# --------------------------------------------------------------------------- #
# Failure examples + report rendering
# --------------------------------------------------------------------------- #
def failure_cause(record: dict[str, Any]) -> str:
    if record["should_refuse"]:
        return "未拒答（should_refuse=true 但模型给出 sufficient=true）"
    ret = record.get("retrieval") or {}
    if ret.get("chunk_recall@5", 0.0) == 0.0:
        return "检索未命中（top-5 不含任何 gold 页）"
    if record.get("refused"):
        return "过度拒答（gold 页已在 top-5 内但仍拒答）"
    if record.get("kw_ok") is False:
        return "答案缺少关键词: " + ", ".join(record.get("missing_keywords", []))
    if not record.get("citation_valid_count"):
        return "缺少通过校验的引用"
    if ret.get("full_hit@5", 1.0) < 1.0:
        return "多跳证据仅部分被检索到"
    return "其他"


def select_failure_examples(records: list[dict[str, Any]], limit_answerable: int = 5, limit_unanswerable: int = 3) -> list[dict[str, Any]]:
    failed_ans = [r for r in records if not r["should_refuse"] and not r["correct"]]
    failed_una = [r for r in records if r["should_refuse"] and not r["refused"]]

    def priority(r: dict[str, Any]) -> tuple[int, str]:
        ret = r.get("retrieval") or {}
        if ret.get("chunk_recall@5", 0.0) == 0.0:
            return (0, r["id"])
        if r.get("refused"):
            return (1, r["id"])
        if r.get("kw_ok") is False:
            return (2, r["id"])
        return (3, r["id"])

    chosen = sorted(failed_ans, key=priority)[:limit_answerable] + failed_una[:limit_unanswerable]
    return chosen


def _pct(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.{digits}f}%"


def _render_failure(record: dict[str, Any], tag: str) -> list[str]:
    lines = [f"### {tag} {record['id']}（{record['type']}）—— {failure_cause(record)}"]
    lines.append(f"- 问题：{record['question']}")
    if record["should_refuse"]:
        lines.append("- 预期：拒答（语料中查无答案）")
    else:
        gold_pages = ", ".join(f"{g['doc']} p.{g['page']}" for g in record["gold_pages"])
        lines.append(f"- gold 页：{gold_pages}")
        lines.append(
            f"- 期望关键词：{', '.join(record.get('missing_keywords', [])) or '（已全部命中）'}"
            f"；实际命中：{', '.join(record.get('matched_keywords', [])) or '无'}"
        )
        hits = record.get("hits") or []
        hits_str = ", ".join(f"{h['doc']} p.{h['page']}" for h in hits[:5]) or "无"
        lines.append(f"- 检索 top-5：{hits_str}")
    lines.append(
        f"- 模型输出：sufficient={record.get('sufficient')} refused={record.get('refused')} "
        f"citation_valid={record.get('citation_valid_count')}/{record.get('citation_proposed')}"
    )
    if record.get("errors"):
        lines.append(f"- errors：{'; '.join(str(e) for e in record['errors'][:3])}")
    if record.get("model_error"):
        lines.append(f"- model_error：{record['model_error']}")
    answer = squash(str(record.get("answer", "")))
    lines.append(f"- 答案摘录：{answer[:260]}{'…' if len(answer) > 260 else ''}")
    lines.append("")
    return lines


def render_report(
    summary: dict[str, Any],
    records: list[dict[str, Any]],
    meta: dict[str, Any],
    baseline: dict[str, Any] | None,
    failure_analysis_md: str | None,
) -> str:
    lines: list[str] = []
    lines.append("# EE-Datasheet-QA v0.1 评测报告")
    lines.append("")
    lines.append("> 本文件由 `real_datasheet_qa/eval.py` 根据 `eval_results.jsonl` 生成；所有数字均可回溯到逐题结果。")
    lines.append("")
    lines.append("## 0. 运行信息")
    lines.append("")
    lines.append(f"- 运行时间（UTC）：{meta.get('started_at_utc')} → {meta.get('finished_at_utc')}，墙钟 {meta.get('duration_s')} s")
    lines.append(f"- 模型：`{meta.get('model')}`（本地 Magpie 网关，`shared.llm.LLMClient`）")
    pricing = meta.get("pricing_usd_per_1m") or {}
    lines.append(
        f"- 计价（USD / 1M tokens）：input={pricing.get('input')}，output={pricing.get('output')} "
        f"（来源：{meta.get('pricing_source')}）"
    )
    lines.append(
        f"- 题目数：{meta.get('questions_run')} / {meta.get('questions_total_in_file')}，top-k={meta.get('k')}，"
        f"temperature={meta.get('temperature')}"
    )
    idx = meta.get("index") or {}
    lines.append(
        f"- 索引：{idx.get('documents')} 份文档 / {idx.get('pages')} 页 / {idx.get('chunks')} chunks；"
        f"BM25 k1={idx.get('k1')} b={idx.get('b')} vocab={idx.get('vocab_size')}"
    )
    lines.append(f"- 失败分析来源：`real_datasheet_qa/failure_analysis.md`（如存在，由人工基于逐题结果整理）")
    lines.append("")

    all_s = summary["all"]
    lines.append("## 1. 总览（真实全量）")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---|")
    lines.append(
        f"| 答案准确率（可答题，{all_s['answer_correct']}/{all_s['n_answerable']}） | "
        f"{_pct(all_s['answer_accuracy'])} |"
    )
    lines.append(
        f"| 拒答准确率（不可答题，{all_s['refusal_correct']}/{all_s['n_unanswerable']}） | "
        f"{_pct(all_s['refusal_accuracy'])} |"
    )
    lines.append(
        f"| 过度拒答率（可答题，{all_s['over_refusal_count']}/{all_s['n_answerable']}） | "
        f"{_pct(all_s['over_refusal_rate'])} |"
    )
    lines.append(
        f"| 引用有效率（有效引用/模型给出引用，{all_s['citation_valid_citations']}/{all_s['citation_proposed']}） | "
        f"{_pct(all_s['citation_valid_rate'])} |"
    )
    lines.append(
        f"| 含有效引用的回答占比 | {_pct(all_s['answers_with_valid_citation_rate'])} |"
    )
    lines.append(f"| 解析失败率 | {_pct(all_s['parse_error_rate'])} |")
    lines.append(f"| 模型调用失败率 | {_pct(all_s['model_error_rate'])} |")
    lines.append(f"| 平均延迟 / 中位数 / P95（ms） | {all_s['latency_ms_mean']:.0f} / {all_s['latency_ms_median']:.0f} / {all_s['latency_ms_p95']:.0f} |")
    lines.append(f"| 平均检索延迟（ms） | {all_s['retrieval_ms_mean']:.1f} |")
    lines.append(f"| 总成本 / 平均每题（USD） | {all_s['cost_usd_total']:.4f} / {all_s['cost_usd_mean']:.5f} |")
    lines.append(f"| tokens（prompt / completion） | {all_s['prompt_tokens']} / {all_s['completion_tokens']} |")
    lines.append("")

    lines.append("## 2. 分类型指标")
    lines.append("")
    lines.append("| 类型 | N | 答案准确率 | 拒答准确率 | 过度拒答率 | 引用有效率 | chunk recall@1 | chunk recall@5 | doc recall@1 | doc recall@5 | 平均延迟 ms |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for name in TYPES:
        s = summary[name]
        ans_cell = _pct(s["answer_accuracy"]) if s["answer_accuracy"] is not None else "—"
        ref_cell = _pct(s["refusal_accuracy"]) if s["refusal_accuracy"] is not None else "—"
        over_cell = _pct(s["over_refusal_rate"]) if s["over_refusal_rate"] is not None else "—"
        cit_cell = _pct(s["citation_valid_rate"]) if s["citation_valid_rate"] is not None else "—"
        r = s["retrieval"]
        if s["n_answerable"]:
            ret_cells = [f"{r['chunk_recall@1']:.3f}", f"{r['chunk_recall@5']:.3f}", f"{r['doc_recall@1']:.3f}", f"{r['doc_recall@5']:.3f}"]
        else:
            ret_cells = ["—", "—", "—", "—"]
        lines.append(
            f"| {name} | {s['n']} | {ans_cell} | {ref_cell} | {over_cell} | {cit_cell} | "
            + " | ".join(ret_cells)
            + f" | {s['latency_ms_mean']:.0f} |"
        )
    lines.append("")
    lines.append("口径：答案准确率 = 未拒答 且 expected_keywords 全部出现在答案中 且 至少一条引用通过原文子串校验；"
                 "chunk recall@k = top-k 中命中的 gold (doc,page) 比例（可答题平均）；doc recall@k = top-k 中命中的 expected_docs 比例。")
    lines.append("")

    lines.append("## 3. 检索覆盖（可答题，含多跳全命中）")
    lines.append("")
    lines.append("| 类型 | hit@1 | hit@5 | full_hit@1 | full_hit@5 |")
    lines.append("|---|---|---|---|---|")
    for name in ("simple", "multi_hop", "table_timing", "all"):
        s = summary[name]
        r = s["retrieval"]
        if not s["n_answerable"]:
            continue
        lines.append(
            f"| {name} | {r['hit@1']:.3f} | {r['hit@5']:.3f} | {r['full_hit@1']:.3f} | {r['full_hit@5']:.3f} |"
        )
    lines.append("")

    lines.append("## 4. 与退化基线对比")
    lines.append("")
    if baseline:
        lines.append("基线定义：不调用模型、不检索，直接把问题原文当作答案（`real_datasheet_qa/baseline.py`），走同一评分器。")
        lines.append("")
        lines.append("| 指标 | 退化基线 (echo question) | RAG 管道（真实全量） |")
        lines.append("|---|---|---|")
        b_ans = baseline.get("summary", {}).get("all", {})
        lines.append(
            f"| 可答题答案准确率（top-1） | {_pct(b_ans.get('answer_accuracy'))} | {_pct(all_s['answer_accuracy'])} |"
        )
        lines.append(
            f"| 不可答题拒答准确率 | {_pct(b_ans.get('refusal_accuracy'))} | {_pct(all_s['refusal_accuracy'])} |"
        )
        lines.append(
            f"| 可答题过度拒答率 | {_pct(b_ans.get('over_refusal_rate'))} | {_pct(all_s['over_refusal_rate'])} |"
        )
        lines.append(
            f"| 引用有效率 | {_pct(b_ans.get('citation_valid_rate'))} | {_pct(all_s['citation_valid_rate'])} |"
        )
        verdict = "PASS" if (b_ans.get("answer_accuracy") or 0.0) < 0.30 else "FAIL"
        lines.append("")
        lines.append(f"- 基线 top-1 < 30% 约束：**{verdict}**（{_pct(b_ans.get('answer_accuracy'))}）")
    else:
        lines.append("未找到 `baseline_summary.json`，请先运行 `python real_datasheet_qa/baseline.py`。")
    lines.append("")

    lines.append("## 5. 失败例（自动抽取）")
    lines.append("")
    examples = select_failure_examples(records)
    if not examples:
        lines.append("无失败例。")
    else:
        for i, rec in enumerate(examples, start=1):
            lines.extend(_render_failure(rec, f"F{i}"))
    lines.append("")

    lines.append("## 6. 失败分析")
    lines.append("")
    if failure_analysis_md and failure_analysis_md.strip():
        lines.append(failure_analysis_md.strip())
    else:
        counts = Counter(failure_cause(r) for r in records if not r["correct"])
        lines.append("自动分类统计（未提供 failure_analysis.md）：")
        for cause, cnt in counts.most_common():
            lines.append(f"- {cause}: {cnt}")
    lines.append("")
    return "\n".join(lines)


def _failure_category_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    return dict(Counter(failure_cause(r) for r in records if not r["correct"]))


# --------------------------------------------------------------------------- #
# Main flows
# --------------------------------------------------------------------------- #
def _index_info(retriever: DatasheetRetriever) -> dict[str, Any]:
    meta = retriever.meta or {}
    bm25 = meta.get("bm25") or {}
    return {
        "documents": meta.get("documents", len({c["doc"] for c in retriever.chunks})),
        "pages": meta.get("pages", len(retriever.pages)),
        "chunks": len(retriever.chunks),
        "vocab_size": meta.get("vocab_size", len(retriever.bm25.postings)),
        "k1": bm25.get("k1", retriever.bm25.k1),
        "b": bm25.get("b", retriever.bm25.b),
    }


def run_dry(args: argparse.Namespace) -> int:
    questions = load_jsonl(args.questions)
    manifest = load_manifest(args.manifest)
    retriever = DatasheetRetriever(args.index)
    pages = retriever.pages or None
    errors, _, stats = validate_questions(questions, manifest, pages)
    print(f"manifest selected: {len(manifest['selected'])}")
    print(f"questions: {stats['total']} {stats['type_counts']}")
    print(f"gold quote substring checks: {stats['gold_quotes_substring_ok']}/{stats['gold_quotes_total']}")
    info = _index_info(retriever)
    print(f"index: {info['documents']} docs, {info['pages']} pages, {info['chunks']} chunks, vocab={info['vocab_size']}")
    # retrieval smoke test (no LLM)
    answerable = [q for q in questions if not q["should_refuse"]]
    probe = answerable[0] if answerable else {"question": "test"}
    hits = retriever.retrieve(probe["question"], k=args.k)
    print(f"retrieval smoke: '{probe['question'][:40]}' -> {[h['citation'] for h in hits[:3]]}")
    if manifest.get("counts", {}).get("selected") != 30 or len(manifest["selected"]) != 30:
        errors.append("manifest must contain exactly 30 selected documents")
    if errors:
        print(f"DRY-RUN FAILED: {len(errors)} errors")
        for err in errors[:20]:
            print(f"  - {err}")
        return 1
    print("DRY-RUN OK (no LLM calls made)")
    return 0


def build_record(item: dict[str, Any], result: dict[str, Any], page_lookup: Any) -> dict[str, Any]:
    scored = score_answer(item, result, page_lookup)
    retrieval = retrieval_metrics(item, result.get("hits") or [])
    return {
        "id": item["id"],
        "type": item["type"],
        "question": item["question"],
        "should_refuse": item["type"] == "unanswerable",
        "expected_docs": item["expected_docs"],
        "gold_pages": item["gold_pages"],
        "expected_keywords": item["expected_keywords"],
        "retrieval": retrieval,
        "hits": result.get("hits") or [],
        "answer": result.get("answer", ""),
        "sufficient": result.get("sufficient", False),
        "refused": scored["refused"],
        "parse_error": bool(result.get("parse_error", False)),
        "model_error": result.get("model_error"),
        "errors": result.get("errors") or [],
        "missing": result.get("missing") or [],
        "citations": result.get("citations") or [],
        "rejected_citations": result.get("rejected_citations") or [],
        "citation_valid_count": scored["citation_valid_count"],
        "citation_invalid_count": scored["citation_invalid_count"],
        "citation_proposed": scored["citation_proposed"],
        "matched_keywords": scored["matched_keywords"],
        "missing_keywords": scored["missing_keywords"],
        "kw_ok": scored["kw_ok"],
        "correct": scored["correct"],
        "over_refusal": scored["over_refusal"],
        "prompt_tokens": int(result.get("prompt_tokens", 0)),
        "completion_tokens": int(result.get("completion_tokens", 0)),
        "cost_usd": float(result.get("cost_usd", 0.0)),
        "retrieval_ms": float(result.get("retrieval_ms", 0.0)),
        "llm_ms": float(result.get("llm_ms", 0.0)),
        "latency_ms": float(result.get("latency_ms", 0.0)),
        "raw_answer": result.get("raw_answer", ""),
    }


def _load_baseline(report_dir: Path) -> dict[str, Any] | None:
    path = report_dir / "baseline_summary.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def _failure_analysis_md(report_dir: Path) -> str | None:
    path = report_dir / "failure_analysis.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return None


def regenerate_report(
    results_path: Path,
    summary_path: Path,
    report_path: Path,
    meta_override: dict[str, Any] | None = None,
) -> int:
    records = load_jsonl(results_path)
    meta = json.loads(summary_path.read_text(encoding="utf-8")).get("meta", {})
    if meta_override:
        meta.update(meta_override)
    summary = aggregate(records)
    summary["failure_categories"] = _failure_category_counts(records)
    baseline = _load_baseline(report_path.parent)
    report = render_report(
        summary, records, meta, baseline, _failure_analysis_md(report_path.parent)
    )
    report_path.write_text(report, encoding="utf-8")
    summary_doc = {"meta": meta, "summary": summary}
    summary_path.write_text(json.dumps(summary_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report regenerated: {report_path} ({len(records)} records)")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate EE-Datasheet-QA.")
    parser.add_argument("--dry-run", action="store_true", help="validate inputs, no LLM calls")
    parser.add_argument("--report-only", action="store_true", help="regenerate report from existing results")
    parser.add_argument("--limit", type=int, default=None, help="run only the first N questions")
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--model", default=None)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--results", default=None)
    parser.add_argument("--summary", default=None)
    parser.add_argument("--report", default=None)
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.dry_run:
        return run_dry(args)

    if args.report_only:
        results_path = Path(args.results or (PKG_DIR / "eval_results.jsonl"))
        summary_path = Path(args.summary or (PKG_DIR / "eval_summary.json"))
        report_path = Path(args.report or (PKG_DIR / "report.md"))
        return regenerate_report(results_path, summary_path, report_path)

    partial = args.limit is not None
    results_path = Path(
        args.results or (PKG_DIR / ("eval_results_partial.jsonl" if partial else "eval_results.jsonl"))
    )
    summary_path = Path(
        args.summary or (PKG_DIR / ("eval_summary_partial.json" if partial else "eval_summary.json"))
    )
    report_path = Path(args.report or (PKG_DIR / ("report_partial.md" if partial else "report.md")))

    questions = load_jsonl(args.questions)
    manifest = load_manifest(args.manifest)
    retriever = DatasheetRetriever(args.index)
    pages = retriever.pages

    def page_lookup(doc: str, page: int) -> str:
        return pages.get((doc, int(page)), "")

    errors, _, stats = validate_questions(questions, manifest, pages or None)
    if errors:
        print(f"ERROR: questions validation failed ({len(errors)} errors)")
        for err in errors[:10]:
            print(f"  - {err}")
        return 1

    try:
        settings = load_settings()
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 2
    model = args.model or settings.model
    gw = gateway_pricing(settings, model)
    if gw:
        price_override = {model: gw}
        pricing_source = f"gateway /v1/models/{model} pricing.prompt/completion × 1e6"
        in_price, out_price = gw
    else:
        price_override = None
        pricing_source = ".env LLM_INPUT_PRICE_PER_1M / LLM_OUTPUT_PRICE_PER_1M"
        in_price, out_price = settings.input_price_per_1m, settings.output_price_per_1m
    client = LLMClient(settings, price_overrides=price_override)

    run_items = questions[: args.limit] if args.limit is not None else questions
    started_at = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    records: list[dict[str, Any]] = []
    print(f"Running {len(run_items)} questions with model={model} k={args.k} (pricing: ${in_price}/1M in, ${out_price}/1M out)")
    with results_path.open("w", encoding="utf-8", newline="\n") as fh:
        for idx, item in enumerate(run_items, start=1):
            try:
                result = answer_question(
                    item["question"],
                    retriever,
                    client,
                    k=args.k,
                    model=args.model,
                    temperature=args.temperature,
                )
            except LLMError as exc:
                result = {
                    "question": item["question"],
                    "answer": "",
                    "sufficient": False,
                    "refused": False,
                    "parse_error": False,
                    "citations": [],
                    "rejected_citations": [],
                    "missing": [],
                    "errors": [f"llm_error: {exc}"],
                    "model_error": str(exc),
                    "hits": retriever.retrieve(item["question"], k=args.k),
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cost_usd": 0.0,
                    "retrieval_ms": 0.0,
                    "llm_ms": 0.0,
                    "latency_ms": 0.0,
                    "raw_answer": "",
                }
            record = build_record(item, result, page_lookup)
            records.append(record)
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            if idx % 10 == 0 or idx == len(run_items):
                acc = sum(1 for r in records if r["correct"] and not r["should_refuse"])
                n_ans = sum(1 for r in records if not r["should_refuse"])
                ref = sum(1 for r in records if r["refused"] and r["should_refuse"])
                n_una = sum(1 for r in records if r["should_refuse"])
                print(
                    f"  [{idx}/{len(run_items)}] correct={acc}/{n_ans} refused_una={ref}/{n_una} "
                    f"elapsed={time.perf_counter() - t0:.1f}s",
                    flush=True,
                )
    finished_at = datetime.now(timezone.utc)
    duration = time.perf_counter() - t0

    summary = aggregate(records)
    summary["failure_categories"] = _failure_category_counts(records)
    meta = {
        "model": model,
        "gateway": settings.base_url,
        "pricing_usd_per_1m": {"input": in_price, "output": out_price},
        "pricing_source": pricing_source,
        "started_at_utc": started_at.isoformat(timespec="seconds"),
        "finished_at_utc": finished_at.isoformat(timespec="seconds"),
        "duration_s": round(duration, 1),
        "questions_run": len(records),
        "questions_total_in_file": len(questions),
        "k": args.k,
        "temperature": args.temperature,
        "index": _index_info(retriever),
        "limit": args.limit,
    }
    summary_path.write_text(
        json.dumps({"meta": meta, "summary": summary}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    baseline = _load_baseline(report_path.parent)
    report = render_report(summary, records, meta, baseline, _failure_analysis_md(report_path.parent))
    report_path.write_text(report, encoding="utf-8")
    print(f"Wrote {results_path}, {summary_path}, {report_path} in {duration:.1f}s")
    all_s = summary["all"]
    print(
        f"accuracy={_pct(all_s['answer_accuracy'])} refusal={_pct(all_s['refusal_accuracy'])} "
        f"over_refusal={_pct(all_s['over_refusal_rate'])} citation_valid={_pct(all_s['citation_valid_rate'])} "
        f"cost_usd={all_s['cost_usd_total']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
