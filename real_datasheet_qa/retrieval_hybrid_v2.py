"""N1-P2 round-2 hybrid probe: instructed query embedding + duplicate-slot dense page fill.

Preregistered in ``docs/literature/n1-preregistration-p2-hybrid-round2.md``.
No default retrieval change, no answer LLM calls, no writes to the index.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np

from real_datasheet_qa.retrieval_hybrid import HybridRetriever
from real_datasheet_qa.retriever import match_query_docs

QUERY_INSTRUCTION = (
    "Instruct: Given a search query, retrieve relevant passages that answer the question\n"
    "Query: "
)
EMBED_BATCH_SIZE = 32


def embed_queries(
    embed_client: Any,
    questions: Iterable[str],
    *,
    batch_size: int = EMBED_BATCH_SIZE,
    expected_dim: int | None = None,
) -> list[np.ndarray]:
    """Embed questions with the Qwen3 query instruction prefix, unit-normalized."""
    items = list(questions)
    batch_size = max(1, int(batch_size))
    vectors: list[np.ndarray] = []
    for start in range(0, len(items), batch_size):
        prompts = [QUERY_INSTRUCTION + str(q) for q in items[start : start + batch_size]]
        response = embed_client.embed(prompts)
        arr = np.asarray(response.vectors, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] != len(prompts):
            raise ValueError("embedding response shape does not match batch")
        if expected_dim is not None and arr.shape[1] != expected_dim:
            raise ValueError(
                f"query embedding dim {arr.shape[1]} != expected {expected_dim}"
            )
        norms = np.maximum(np.linalg.norm(arr, axis=1, keepdims=True), 1e-12)
        arr = arr / norms
        vectors.extend(arr[i] for i in range(arr.shape[0]))
    return vectors


def dense_page_fill(
    hybrid: HybridRetriever,
    question: str,
    query_vec: Any,
    k: int = 5,
) -> list[dict[str, Any]]:
    """Keep base top-k and backfill missing dense top pages into duplicate slots."""
    base = hybrid.base.retrieve(question, k=k)
    if not base:
        return base
    matched = match_query_docs(question, hybrid.base.doc_identifiers)
    if not matched:
        return base
    scores = hybrid._dense_scores(query_vec)
    hits = list(base)
    pages = {(str(h["doc"]), int(h["page"])) for h in hits}
    for doc in matched:
        doc_indices = hybrid._doc_indices.get(doc)
        if not doc_indices:
            continue
        top_idx = max(doc_indices, key=lambda i: (float(scores[i]), -i))
        top_chunk = hybrid.base.chunks[top_idx]
        page_key = (str(top_chunk["doc"]), int(top_chunk["page"]))
        if page_key in pages:
            continue
        page_indices = hybrid._page_chunk_indices.get(page_key) or [top_idx]
        rep_idx = max(page_indices, key=lambda i: (float(scores[i]), -i))
        seen: set[tuple[str, int]] = set()
        duplicates: list[int] = []
        for i, hit in enumerate(hits):
            key = (str(hit["doc"]), int(hit["page"]))
            if key in seen:
                duplicates.append(i)
            else:
                seen.add(key)
        if not duplicates:
            continue
        evict = duplicates[-1]
        score = float(scores[rep_idx])
        hits[evict] = hybrid._fused_hit(rep_idx, score, dense_cosine=score)
        pages.add(page_key)
    return hits
