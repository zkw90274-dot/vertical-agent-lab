"""Validate questions.jsonl: schema, quotas, substring-grounded gold quotes, duplicates.

Run:
    python real_datasheet_qa/verify_questions.py
    python real_datasheet_qa/verify_questions.py --index index/real_datasheet

Gold quotes must be exact substrings of the extracted page text stored in
``index/real_datasheet/pages.jsonl`` (built by ingest.py). If the index is
missing but the PDF directory is available (``--pdf-dir`` or
``DATASHEET_PDF_DIR``), page text is extracted on the fly.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_QUESTIONS,
    load_jsonl,
    locate_quote,
    load_manifest,
    match_text,
    squash,
)
from real_datasheet_qa.retriever import tokenize  # noqa: E402

TYPE_QUOTAS = {"simple": 50, "multi_hop": 20, "table_timing": 20, "unanswerable": 30}
TOTAL_QUESTIONS = sum(TYPE_QUOTAS.values())
REQUIRED_FIELDS = (
    "id",
    "type",
    "question",
    "expected_docs",
    "gold_pages",
    "gold_quotes",
    "expected_keywords",
    "should_refuse",
)
NEAR_DUP_JACCARD = 0.8
MIN_KEYWORD_CHARS = 1


def _tokens(text: str) -> set[str]:
    return set(tokenize(text))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / max(1, len(a | b))


def validate_questions(
    questions: list[dict[str, Any]],
    manifest: dict[str, Any] | None = None,
    pages: dict[tuple[str, int], str] | None = None,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Return (errors, warnings, stats). ``pages`` enables substring checks."""
    errors: list[str] = []
    warnings: list[str] = []
    stats: dict[str, Any] = {}

    manifest_docs = (
        {entry["filename"] for entry in manifest["selected"]} if manifest else None
    )

    if len(questions) != TOTAL_QUESTIONS:
        errors.append(f"expected {TOTAL_QUESTIONS} questions, got {len(questions)}")
    type_counts = Counter(q.get("type") for q in questions)
    for qtype, quota in TYPE_QUOTAS.items():
        if type_counts.get(qtype, 0) != quota:
            errors.append(f"type {qtype!r}: expected {quota}, got {type_counts.get(qtype, 0)}")
    for qtype in type_counts:
        if qtype not in TYPE_QUOTAS:
            errors.append(f"unknown type: {qtype!r}")

    ids: set[str] = set()
    seen_questions: dict[str, str] = {}
    question_token_sets: list[tuple[str, set[str], str]] = []
    seen_quotes: dict[str, str] = {}
    quote_total = 0
    quote_substring_ok = 0
    multi_hop_distinct: Counter[str] = Counter()

    for i, q in enumerate(questions):
        qid = str(q.get("id", f"#{i}"))
        if not isinstance(q, dict):
            errors.append(f"{qid}: not an object")
            continue
        missing = [f for f in REQUIRED_FIELDS if f not in q]
        if missing:
            errors.append(f"{qid}: missing fields {missing}")
            continue
        if not isinstance(q["id"], str) or not q["id"].strip():
            errors.append(f"{qid}: id must be a non-empty string")
        elif q["id"] in ids:
            errors.append(f"{qid}: duplicate id")
        ids.add(str(q["id"]))
        qtype = q["type"]
        if qtype not in TYPE_QUOTAS:
            continue
        question = q["question"]
        if not isinstance(question, str) or len(question.strip()) < 5:
            errors.append(f"{qid}: question text too short")
            continue
        if not isinstance(q["should_refuse"], bool):
            errors.append(f"{qid}: should_refuse must be bool")
            continue
        expected_docs = q["expected_docs"]
        gold_pages = q["gold_pages"]
        gold_quotes = q["gold_quotes"]
        keywords = q["expected_keywords"]
        for field_name, value, typ in (
            ("expected_docs", expected_docs, list),
            ("gold_pages", gold_pages, list),
            ("gold_quotes", gold_quotes, list),
            ("expected_keywords", keywords, list),
        ):
            if not isinstance(value, typ):
                errors.append(f"{qid}: {field_name} must be a list")
        if any(not isinstance(x, str) for x in expected_docs):
            errors.append(f"{qid}: expected_docs must be strings")
            expected_docs = [str(x) for x in expected_docs]
        if any(not isinstance(x, str) for x in keywords):
            errors.append(f"{qid}: expected_keywords must be strings")
            keywords = [str(x) for x in keywords]
        if any(not isinstance(x, dict) for x in gold_pages):
            errors.append(f"{qid}: gold_pages entries must be objects {{doc, page}}")
            gold_pages = []
        if any(not isinstance(x, dict) for x in gold_quotes):
            errors.append(f"{qid}: gold_quotes entries must be objects {{doc, page, quote}}")
            gold_quotes = []

        if manifest_docs is not None:
            for doc in expected_docs:
                if doc not in manifest_docs:
                    errors.append(f"{qid}: expected doc not in manifest: {doc}")

        # duplicate question text
        norm_q = squash(question).lower()
        if norm_q in seen_questions:
            errors.append(f"{qid}: duplicate question text of {seen_questions[norm_q]}")
        else:
            seen_questions[norm_q] = qid
        toks = _tokens(question)
        for other_id, other_toks, _ in question_token_sets:
            if _jaccard(toks, other_toks) >= NEAR_DUP_JACCARD:
                errors.append(f"{qid}: near-duplicate question of {other_id}")
        question_token_sets.append((qid, toks, norm_q))

        if qtype == "unanswerable":
            if q["should_refuse"] is not True:
                errors.append(f"{qid}: unanswerable must have should_refuse=true")
            if expected_docs or gold_pages or gold_quotes or keywords:
                errors.append(
                    f"{qid}: unanswerable must have empty expected_docs/gold_pages/gold_quotes/expected_keywords"
                )
            continue

        if q["should_refuse"] is not False:
            errors.append(f"{qid}: answerable type must have should_refuse=false")
        if qtype == "multi_hop":
            distinct_pairs = {(g.get("doc"), g.get("page")) for g in gold_pages}
            multi_hop_distinct[qid] = len(distinct_pairs)
            if len(distinct_pairs) < 2:
                errors.append(f"{qid}: multi_hop needs >=2 distinct (doc, page) in gold_pages")
        if not expected_docs:
            errors.append(f"{qid}: expected_docs is empty")
        if not gold_pages:
            errors.append(f"{qid}: gold_pages is empty")
        if not gold_quotes:
            errors.append(f"{qid}: gold_quotes is empty")
        if not keywords:
            errors.append(f"{qid}: expected_keywords is empty")

        page_pairs: set[tuple[str, int]] = set()
        for gp in gold_pages:
            doc, page = gp.get("doc"), gp.get("page")
            if not isinstance(doc, str) or not isinstance(page, int) or page < 1:
                errors.append(f"{qid}: invalid gold_page entry {gp!r}")
                continue
            page_pairs.add((doc, page))
            if doc not in expected_docs:
                errors.append(f"{qid}: gold_page doc {doc!r} not in expected_docs")

        quote_texts: list[str] = []
        for gq in gold_quotes:
            doc, page, quote = gq.get("doc"), gq.get("page"), gq.get("quote")
            if (
                not isinstance(doc, str)
                or not isinstance(page, int)
                or not isinstance(quote, str)
                or len(quote.strip()) < 8
            ):
                errors.append(f"{qid}: invalid gold_quote entry (need doc, int page, quote>=8 chars)")
                continue
            if (doc, page) not in page_pairs:
                errors.append(f"{qid}: gold_quote ({doc}, p.{page}) not declared in gold_pages")
            if quote in seen_quotes and seen_quotes[quote] != qid:
                errors.append(f"{qid}: gold_quote duplicated from {seen_quotes[quote]}")
            seen_quotes.setdefault(quote, qid)
            quote_texts.append(quote)
            quote_total += 1
            if pages is not None:
                page_text = pages.get((doc, int(page)))
                if page_text is None:
                    errors.append(f"{qid}: no extracted text for {doc} p.{page}")
                elif quote not in page_text:
                    located = locate_quote(page_text, quote)
                    if located is None:
                        errors.append(
                            f"{qid}: gold_quote not found on {doc} p.{page}: {squash(quote)[:60]!r}"
                        )
                    else:
                        errors.append(
                            f"{qid}: gold_quote is not an exact substring on {doc} p.{page} "
                            f"(whitespace-normalized match only): {squash(quote)[:60]!r}"
                        )
                else:
                    quote_substring_ok += 1

        quotes_blob = " ".join(match_text(t) for t in quote_texts)
        question_blob = match_text(question)
        for kw in keywords:
            if not kw.strip():
                errors.append(f"{qid}: empty keyword")
                continue
            kw_norm = match_text(kw)
            if not kw_norm:
                errors.append(f"{qid}: keyword {kw!r} normalizes to empty string")
                continue
            if kw_norm in question_blob:
                errors.append(f"{qid}: keyword {kw!r} appears in the question itself")
            if quotes_blob and kw_norm not in quotes_blob:
                errors.append(f"{qid}: keyword {kw!r} not grounded in any gold_quote")

    stats.update(
        {
            "total": len(questions),
            "type_counts": {t: type_counts.get(t, 0) for t in TYPE_QUOTAS},
            "unique_ids": len(ids),
            "gold_quotes_total": quote_total,
            "gold_quotes_substring_ok": quote_substring_ok if pages is not None else None,
            "multi_hop_min_distinct_pages": (
                min(multi_hop_distinct.values()) if multi_hop_distinct else None
            ),
        }
    )
    return errors, warnings, stats


def load_page_lookup(
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    pdf_dir: str | None = None,
    manifest_path: str | Path = DEFAULT_MANIFEST,
) -> dict[tuple[str, int], str] | None:
    """Load page text from the built index, or extract from PDFs on demand."""
    pages_path = Path(index_dir) / "pages.jsonl"
    if pages_path.is_file():
        pages: dict[tuple[str, int], str] = {}
        for row in load_jsonl(pages_path):
            pages[(row["doc"], int(row["page"]))] = row["text"]
        return pages
    import os

    raw = (pdf_dir or os.getenv("DATASHEET_PDF_DIR", "")).strip()
    if not raw:
        return None
    pdf_path = Path(raw).expanduser()
    if not pdf_path.is_dir():
        return None
    from real_datasheet_qa.ingest import extract_pdf_pages

    manifest = load_manifest(manifest_path)
    pages = {}
    for entry in manifest["selected"]:
        file_path = pdf_path / entry["filename"]
        if not file_path.is_file():
            continue
        for page_no, text in enumerate(extract_pdf_pages(file_path), start=1):
            pages[(entry["filename"], page_no)] = text
    return pages


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate questions.jsonl.")
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--pdf-dir", default=None)
    parser.add_argument(
        "--no-substrings",
        action="store_true",
        help="skip gold_quote substring checks (schema/quota only)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    questions = load_jsonl(args.questions)
    manifest = load_manifest(args.manifest)
    pages = None if args.no_substrings else load_page_lookup(args.index, args.pdf_dir, args.manifest)
    if not args.no_substrings and pages is None:
        print(
            "ERROR: page text not found (index/real_datasheet/pages.jsonl missing and no PDF dir). "
            "Run ingest.py first or pass --pdf-dir."
        )
        return 1
    errors, warnings, stats = validate_questions(questions, manifest, pages)
    print(f"questions: {stats['total']} ({', '.join(f'{k}={v}' for k, v in stats['type_counts'].items())})")
    print(f"unique ids: {stats['unique_ids']}")
    if pages is not None:
        print(
            f"gold_quotes exact substrings: {stats['gold_quotes_substring_ok']}/{stats['gold_quotes_total']}"
        )
    else:
        print("gold_quotes substring check: skipped (--no-substrings)")
    print(f"multi_hop min distinct (doc,page): {stats['multi_hop_min_distinct_pages']}")
    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        print(f"errors: {len(errors)}")
        for err in errors[:50]:
            print(f"  - {err}")
        if len(errors) > 50:
            print(f"  ... and {len(errors) - 50} more")
        return 1
    print("OK: all question validations passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
