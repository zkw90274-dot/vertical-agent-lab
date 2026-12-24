"""N1-P1 round-2 deterministic multi-hop retrieval (baseline-anchored page fill).

Preregistered in ``docs/literature/n1-preregistration-p1-multihop-round2.md``.
Reuses ``retrieval_v2.doc_ranked`` unchanged for per-document focused ranking,
keeps the baseline top-k as anchors, and only swaps unprotected tail slots for
missing focused top pages. No sibling expansion, no LLM, no network, no PDF.
Does not change ``retriever.py`` defaults.
"""

from __future__ import annotations

from typing import Any

from real_datasheet_qa import retrieval_v2
from real_datasheet_qa.retriever import (
    DatasheetRetriever,
    match_query_docs,
)

K = 5


def retrieve_v3(
    retriever: DatasheetRetriever,
    question: str,
    k: int = K,
    matched: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return k hits: baseline anchors + missing focused top pages (round 2)."""
    baseline_fn = getattr(retriever, "_retrieve_baseline", None)

    def run_base() -> list[dict[str, Any]]:
        if baseline_fn is not None:
            return baseline_fn(question, k=k)
        return retriever.retrieve(question, k=k)

    if k <= 0:
        return []
    if not isinstance(question, str):
        return []
    if not question.strip():
        return run_base()
    if matched is None:
        matched = match_query_docs(question, retriever.doc_identifiers)
    if len(matched) < 2:
        return run_base()

    base = run_base()
    if not base:
        return base

    per_doc: dict[str, list[tuple[int, float]]] = {}
    for doc in matched:
        ranked = retrieval_v2.doc_ranked(
            retriever, question, doc, retriever.doc_identifiers
        )
        if ranked:
            per_doc[doc] = ranked
    if not per_doc:
        return base

    doc_order = sorted(per_doc, key=lambda d: (-per_doc[d][0][1], d))

    def page_of(idx: int) -> tuple[str, int]:
        chunk = retriever.chunks[idx]
        return (chunk["doc"], int(chunk["page"]))

    focused_page = {doc: page_of(per_doc[doc][0][0]) for doc in doc_order}
    base_pages = {(h["doc"], int(h["page"])) for h in base}

    protected: set[int] = set()
    anchored_docs: set[str] = set()
    for i, hit in enumerate(base):
        doc = hit["doc"]
        if doc in per_doc and doc not in anchored_docs:
            protected.add(i)
            anchored_docs.add(doc)
    for i, hit in enumerate(base):
        fp = focused_page.get(hit["doc"])
        if fp is not None and fp == (hit["doc"], int(hit["page"])):
            protected.add(i)

    additions: list[tuple[int, float]] = []
    for doc in doc_order:
        if focused_page[doc] in base_pages:
            continue
        idx, score = per_doc[doc][0]
        additions.append((idx, score))

    evictable = [i for i in range(len(base) - 1, -1, -1) if i not in protected]
    kept = set(range(len(base)))
    added: list[tuple[int, float]] = []
    for idx, score in additions:
        if len(kept) + len(added) < k:
            added.append((idx, score))
            continue
        if not evictable:
            break
        kept.discard(evictable.pop(0))
        added.append((idx, score))

    hits = [base[i] for i in sorted(kept)]
    hits.extend(retriever._make_hit(idx, score) for idx, score in added)
    return hits[:k]
