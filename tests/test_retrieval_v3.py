"""Offline tests for N1-P1 round-2 multi-hop retrieval (retrieval_v3).

No LLM calls, no real PDFs/index: each test builds a tiny synthetic index and
monkeypatches ``retrieval_v2.doc_ranked`` where a focused ranking is needed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import common, retrieval_v2, retrieval_v3
from real_datasheet_qa.retriever import BM25Index, DatasheetRetriever

DOC_A = "AAA111.pdf"
DOC_B = "BBB222.pdf"
QUERY_TWO = "AAA111 BBB222 voltage current"
QUERY_ONE = "AAA111 voltage current"


def _chunk(doc: str, page: int, index: int, text: str) -> dict:
    return {
        "chunk_id": f"{doc}::p{page}::c{index}",
        "doc": doc,
        "page": page,
        "chunk_index": index,
        "text": text,
    }


def _setup(tmp_path: Path):
    chunks = [
        _chunk(DOC_A, 1, 0, "voltage current output voltage"),
        _chunk(DOC_A, 2, 0, "voltage regulator"),
        _chunk(DOC_A, 3, 0, "voltage enable current"),
        _chunk(DOC_A, 4, 0, "voltage current limit"),
        _chunk(DOC_B, 1, 0, "voltage current input"),
        _chunk(DOC_B, 2, 0, "voltage current"),
        _chunk(DOC_B, 3, 0, "voltage"),
        _chunk(DOC_B, 4, 0, "voltage current enable"),
    ]
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    common.write_jsonl(index_dir / "chunks.jsonl", chunks)
    common.write_jsonl(index_dir / "pages.jsonl", [])
    common.write_json(index_dir / "bm25.json", BM25Index.from_chunks(chunks).to_dict())
    common.write_json(index_dir / "index_meta.json", {"chunks": len(chunks)})
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "selected": [
                    {"filename": DOC_A, "title": "AAA111"},
                    {"filename": DOC_B, "title": "BBB222"},
                ]
            }
        ),
        encoding="utf-8",
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    return retriever, chunks


def _ids_by_chunk(chunks: list[dict]) -> dict[str, int]:
    return {c["chunk_id"]: i for i, c in enumerate(chunks)}


def _fake_rankings(retriever, chunks, top_by_doc: dict[str, str]):
    """Return rankings with the chosen chunk first for each doc, others by index."""
    idx_by_id = _ids_by_chunk(chunks)
    out = {}
    for doc, top_id in top_by_doc.items():
        ids = [c["chunk_id"] for c in chunks if c["doc"] == doc]
        order = [top_id] + [cid for cid in ids if cid != top_id]
        scores = [100.0 - n for n in range(len(order))]
        out[doc] = [(idx_by_id[cid], sc) for cid, sc in zip(order, scores)]
    return out


def _patch_rankings(monkeypatch, rankings):
    seen = {}

    def fake(retriever, question, doc, identifiers):
        seen.setdefault("docs", []).append(doc)
        return rankings[doc]

    monkeypatch.setattr(retrieval_v2, "doc_ranked", fake)
    return seen


def test_round2_adds_missing_focused_page_and_keeps_anchors(tmp_path, monkeypatch):
    retriever, chunks = _setup(tmp_path)
    base = retriever._retrieve_baseline(QUERY_TWO, k=5)
    base_pages = {(h["doc"], h["page"]) for h in base}

    def pick_missing(doc: str) -> dict:
        return next(
            c
            for c in chunks
            if c["doc"] == doc and (c["doc"], c["page"]) not in base_pages
        )

    miss_a, miss_b = pick_missing(DOC_A), pick_missing(DOC_B)
    rankings = _fake_rankings(
        retriever, chunks, {DOC_A: miss_a["chunk_id"], DOC_B: miss_b["chunk_id"]}
    )
    _patch_rankings(monkeypatch, rankings)
    hits = retrieval_v3.retrieve_v3(retriever, QUERY_TWO, k=5)

    got = [h["chunk_id"] for h in hits]
    assert len(hits) == 5
    assert miss_a["chunk_id"] in got and miss_b["chunk_id"] in got
    # protected anchors: first baseline hit of each doc stays
    for doc in (DOC_A, DOC_B):
        anchor = next(h for h in base if h["doc"] == doc)
        assert anchor["chunk_id"] in got
    # no sibling expansion: exactly one hit on each freshly added focused page
    page_a = (miss_a["doc"], miss_a["page"])
    page_b = (miss_b["doc"], miss_b["page"])
    assert sum(1 for h in hits if (h["doc"], h["page"]) == page_a) == 1
    assert sum(1 for h in hits if (h["doc"], h["page"]) == page_b) == 1


def test_round2_unchanged_when_focused_pages_already_in_baseline(tmp_path, monkeypatch):
    retriever, chunks = _setup(tmp_path)
    base = retriever._retrieve_baseline(QUERY_TWO, k=5)
    first_by_doc = {}
    for doc in (DOC_A, DOC_B):
        first_by_doc[doc] = next(h["chunk_id"] for h in base if h["doc"] == doc)
    rankings = _fake_rankings(retriever, chunks, first_by_doc)
    _patch_rankings(monkeypatch, rankings)

    hits = retrieval_v3.retrieve_v3(retriever, QUERY_TWO, k=5)
    assert [h["chunk_id"] for h in hits] == [h["chunk_id"] for h in base]


def test_round2_single_doc_falls_back_to_baseline(tmp_path, monkeypatch):
    retriever, _ = _setup(tmp_path)

    def boom(*args, **kwargs):
        raise AssertionError("doc_ranked must not be called for <2 matched docs")

    monkeypatch.setattr(retrieval_v2, "doc_ranked", boom)
    expected = retriever._retrieve_baseline(QUERY_ONE, k=5)
    assert retrieval_v3.retrieve_v3(retriever, QUERY_ONE, k=5) == expected


def test_round2_is_deterministic(tmp_path, monkeypatch):
    retriever, chunks = _setup(tmp_path)
    base = retriever._retrieve_baseline(QUERY_TWO, k=5)
    base_pages = {(h["doc"], h["page"]) for h in base}
    miss_a = next(
        c for c in chunks if c["doc"] == DOC_A and (c["doc"], c["page"]) not in base_pages
    )
    first_b = next(h["chunk_id"] for h in base if h["doc"] == DOC_B)
    rankings = _fake_rankings(
        retriever, chunks, {DOC_A: miss_a["chunk_id"], DOC_B: first_b}
    )
    _patch_rankings(monkeypatch, rankings)

    first = retrieval_v3.retrieve_v3(retriever, QUERY_TWO, k=5)
    second = retrieval_v3.retrieve_v3(retriever, QUERY_TWO, k=5)
    assert [h["chunk_id"] for h in first] == [h["chunk_id"] for h in second]


def test_retriever_retrieve_delegates_multi_doc_to_round2(tmp_path, monkeypatch):
    retriever, _ = _setup(tmp_path)
    calls = []

    def fake_v3(retriever_arg, query, k=5, matched=None):
        calls.append((query, list(matched or [])))
        return [{"sentinel": True}]

    monkeypatch.setattr(retrieval_v3, "retrieve_v3", fake_v3)
    out = retriever.retrieve(QUERY_TWO, k=5)
    assert out == [{"sentinel": True}]
    assert calls and set(calls[0][1]) == {DOC_A, DOC_B}

    calls.clear()
    single = retriever.retrieve(QUERY_ONE, k=5)
    assert calls == []
    assert [h["chunk_id"] for h in single] == [
        h["chunk_id"] for h in retriever._retrieve_baseline(QUERY_ONE, k=5)
    ]
