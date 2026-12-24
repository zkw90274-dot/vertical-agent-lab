"""Offline tests for P2 round-2 hybrid dense page fill (no network, no real index)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import common
from real_datasheet_qa.retrieval_hybrid import HybridRetriever
from real_datasheet_qa.retrieval_hybrid_v2 import (
    QUERY_INSTRUCTION,
    dense_page_fill,
    embed_queries,
)
from real_datasheet_qa.retriever import BM25Index

DOC_A = "AAA111.pdf"
DOC_B = "BBB222.pdf"
QUERY = "AAA111 BBB222 voltage current"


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
        _chunk(DOC_A, 1, 0, "voltage current output"),
        _chunk(DOC_A, 1, 1, "voltage regulator"),
        _chunk(DOC_A, 2, 0, "voltage enable"),
        _chunk(DOC_A, 4, 0, "voltage limit"),
        _chunk(DOC_B, 1, 0, "voltage input"),
        _chunk(DOC_B, 2, 0, "voltage current"),
        _chunk(DOC_B, 3, 0, "voltage"),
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
                    {"filename": DOC_A, "title": "AAA111 chip"},
                    {"filename": DOC_B, "title": "BBB222 chip"},
                ]
            }
        ),
        encoding="utf-8",
    )
    hr = HybridRetriever(index_dir, manifest_path=manifest)
    return hr, chunks


def _ids(chunks: list[dict]) -> dict[str, int]:
    return {c["chunk_id"]: i for i, c in enumerate(chunks)}


def _patch_base(monkeypatch, hr, chunks, base_ids: list[str]):
    idx = _ids(chunks)
    hits = [hr.base._make_hit(idx[cid], 1.0) for cid in base_ids]

    def fake_retrieve(query: str, k: int = 5):
        return list(hits)

    monkeypatch.setattr(hr.base, "retrieve", fake_retrieve)


def test_dense_page_fill_replaces_lowest_duplicate_slot(tmp_path, monkeypatch):
    hr, chunks = _setup(tmp_path)
    idx = _ids(chunks)
    base_ids = [
        f"{DOC_A}::p1::c0",
        f"{DOC_A}::p1::c1",  # duplicate page slot (lowest-ranked duplicate)
        f"{DOC_B}::p1::c0",
        f"{DOC_A}::p2::c0",
        f"{DOC_B}::p2::c0",
    ]
    _patch_base(monkeypatch, hr, chunks, base_ids)
    scores = np.zeros(len(chunks), dtype=np.float32)
    scores[idx[f"{DOC_A}::p4::c0"]] = 0.9
    scores[idx[f"{DOC_B}::p3::c0"]] = 0.8
    monkeypatch.setattr(hr, "_dense_scores", lambda vec: scores)

    hits = dense_page_fill(hr, QUERY, np.zeros(4, dtype=np.float32), k=5)
    assert len(hits) == 5
    # doc_a's dense top page (p4) replaces the duplicate p1 slot; anchor stays
    assert (hits[0]["doc"], hits[0]["page"]) == (DOC_A, 1)
    assert (hits[1]["doc"], hits[1]["page"]) == (DOC_A, 4)
    assert sum(1 for h in hits if (h["doc"], h["page"]) == (DOC_A, 4)) == 1
    # doc_b has no duplicate slot left after the first replacement -> unchanged
    assert [h["chunk_id"] for h in hits if h["doc"] == DOC_B] == [
        f"{DOC_B}::p1::c0",
        f"{DOC_B}::p2::c0",
    ]


def test_dense_page_fill_without_duplicate_slot_keeps_base(tmp_path, monkeypatch):
    hr, chunks = _setup(tmp_path)
    idx = _ids(chunks)
    base_ids = [
        f"{DOC_A}::p1::c0",
        f"{DOC_A}::p2::c0",
        f"{DOC_B}::p1::c0",
        f"{DOC_B}::p2::c0",
        f"{DOC_B}::p3::c0",
    ]
    _patch_base(monkeypatch, hr, chunks, base_ids)
    scores = np.zeros(len(chunks), dtype=np.float32)
    scores[idx[f"{DOC_A}::p1::c1"]] = 0.9
    scores[idx[f"{DOC_A}::p4::c0"]] = 0.95  # dense top page missing, but no duplicate slot
    monkeypatch.setattr(hr, "_dense_scores", lambda vec: scores)

    hits = dense_page_fill(hr, QUERY, np.zeros(4, dtype=np.float32), k=5)
    assert [h["chunk_id"] for h in hits] == base_ids


def test_dense_page_fill_keeps_base_when_dense_top_page_present(tmp_path, monkeypatch):
    hr, chunks = _setup(tmp_path)
    idx = _ids(chunks)
    base_ids = [
        f"{DOC_A}::p1::c0",
        f"{DOC_A}::p1::c1",
        f"{DOC_B}::p1::c0",
        f"{DOC_A}::p2::c0",
        f"{DOC_B}::p2::c0",
    ]
    _patch_base(monkeypatch, hr, chunks, base_ids)
    scores = np.zeros(len(chunks), dtype=np.float32)
    scores[idx[f"{DOC_A}::p1::c0"]] = 0.9
    scores[idx[f"{DOC_B}::p1::c0"]] = 0.8
    monkeypatch.setattr(hr, "_dense_scores", lambda vec: scores)

    hits = dense_page_fill(hr, QUERY, np.zeros(4, dtype=np.float32), k=5)
    assert [h["chunk_id"] for h in hits] == base_ids


def test_dense_page_fill_is_deterministic(tmp_path, monkeypatch):
    hr, chunks = _setup(tmp_path)
    idx = _ids(chunks)
    base_ids = [
        f"{DOC_A}::p1::c0",
        f"{DOC_A}::p1::c1",
        f"{DOC_B}::p1::c0",
        f"{DOC_A}::p2::c0",
        f"{DOC_B}::p2::c0",
    ]
    _patch_base(monkeypatch, hr, chunks, base_ids)
    scores = np.zeros(len(chunks), dtype=np.float32)
    scores[idx[f"{DOC_A}::p4::c0"]] = 0.7
    scores[idx[f"{DOC_A}::p1::c0"]] = 0.7  # tie -> smaller chunk index wins in doc max
    monkeypatch.setattr(hr, "_dense_scores", lambda vec: scores)
    vec = np.ones(4, dtype=np.float32)

    first = dense_page_fill(hr, QUERY, vec, k=5)
    second = dense_page_fill(hr, QUERY, vec, k=5)
    assert [h["chunk_id"] for h in first] == [h["chunk_id"] for h in second]


class _FakeResponse:
    def __init__(self, vectors):
        self.vectors = vectors


class _FakeEmbed:
    def __init__(self):
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]):
        self.calls.append(list(texts))
        return _FakeResponse([[3.0, 4.0] for _ in texts])


def test_embed_queries_prepends_instruction_and_normalizes():
    fake = _FakeEmbed()
    vecs = embed_queries(fake, ["q1", "q2"], batch_size=1)
    assert fake.calls == [[QUERY_INSTRUCTION + "q1"], [QUERY_INSTRUCTION + "q2"]]
    assert len(vecs) == 2
    assert np.allclose(vecs[0], [0.6, 0.8])
    assert np.allclose(vecs[1], [0.6, 0.8])
