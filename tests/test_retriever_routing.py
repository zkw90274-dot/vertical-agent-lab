"""Offline tests for N1-H3 entity routing in real_datasheet_qa.retriever.

No LLM calls and no real PDFs/index: each test builds a tiny chunks/bm25 index
and manifest under ``tmp_path``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import common  # noqa: E402
from real_datasheet_qa.retriever import (  # noqa: E402
    BM25Index,
    DatasheetRetriever,
    build_doc_identifiers,
    match_query_docs,
    normalize_entity_text,
)

HIT_KEYS = {"chunk_id", "doc", "page", "score", "text", "citation"}


def _write_manifest(path: Path, selected: list[dict]) -> Path:
    path.write_text(json.dumps({"selected": selected}, ensure_ascii=False), encoding="utf-8")
    return path


def _write_manifest_docs(path: Path, docs: list[tuple[str, str]]) -> Path:
    return _write_manifest(
        path, [{"filename": filename, "title": title} for filename, title in docs]
    )


def _make_index(tmp_path: Path, chunks: list[dict]) -> Path:
    index_dir = tmp_path / "index"
    index_dir.mkdir(exist_ok=True)
    common.write_jsonl(index_dir / "chunks.jsonl", chunks)
    common.write_jsonl(index_dir / "pages.jsonl", [])
    bm25 = BM25Index.from_chunks(chunks)
    common.write_json(index_dir / "bm25.json", bm25.to_dict())
    common.write_json(index_dir / "index_meta.json", {"chunks": len(chunks)})
    return index_dir


def _chunk(doc: str, page: int, index: int, text: str) -> dict:
    return {
        "chunk_id": f"{doc}::p{page}::c{index}",
        "doc": doc,
        "page": page,
        "chunk_index": index,
        "text": text,
    }


def _expected_hit(chunk: dict, score: float) -> dict:
    return {
        "chunk_id": chunk["chunk_id"],
        "doc": chunk["doc"],
        "page": int(chunk["page"]),
        "score": round(float(score), 4),
        "text": chunk["text"],
        "citation": f"{chunk['doc']} p.{int(chunk['page'])}",
    }


def _per_doc_ranked(retriever: DatasheetRetriever, query: str) -> dict[str, list[tuple[int, float]]]:
    per_doc: dict[str, list[tuple[int, float]]] = {}
    for idx, score in retriever.bm25.search(query, k=retriever.bm25.n_docs):
        doc = retriever.chunks[idx]["doc"]
        per_doc.setdefault(doc, []).append((idx, score))
    return per_doc


# --------------------------------------------------------------------------- #
# Identifier table / entity matching (§3.1-§3.2)
# --------------------------------------------------------------------------- #
def test_normalize_entity_text_lowercases_and_keeps_alnum():
    assert normalize_entity_text("ICM-42688-P / 3D") == "icm42688p3d"
    assert normalize_entity_text("轴 A1.5V") == "轴a15v"


def test_build_doc_identifiers_filters_and_normalizes(tmp_path):
    manifest = _write_manifest(
        tmp_path / "manifest.json",
        [
            {
                "filename": "ICM-42688-P_规格书.PDF",
                "title": "ICM-42688-P 6 轴 MEMS 运动传感器数据手册",
            },
            {"filename": "demo.pdf", "title": "Demo IC rev 1.5 750mA"},
            {"filename": "abc.pdf", "title": "ABC only"},
        ],
    )
    table = build_doc_identifiers(manifest)
    assert table["ICM-42688-P_规格书.PDF"] == {"icm42688p"}
    assert table["demo.pdf"] == {"750ma"}
    assert "abc.pdf" not in table


def test_build_doc_identifiers_missing_or_empty_manifest(tmp_path):
    assert build_doc_identifiers(tmp_path / "missing.json") == {}
    empty = _write_manifest(tmp_path / "empty.json", [])
    assert build_doc_identifiers(empty) == {}
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert build_doc_identifiers(broken) == {}


def test_match_query_docs_substring_prefix_and_length_gate():
    table = {
        "esp32-s3-module.pdf": {"esp32s3wroom11u"},
        "icm-42688-p.pdf": {"icm42688p"},
        "lt3092.pdf": {"lt3092", "lt3092ets8trpbf"},
    }
    # (a) identifier substring of normalized query (punctuation stripped)
    assert match_query_docs("ICM-42688-P 的 FIFO 容量", table) == ["icm-42688-p.pdf"]
    # (b) normalized query token of length >= 6 is a prefix of an identifier
    assert match_query_docs("ESP32-S3 模组峰值电流", table) == ["esp32-s3-module.pdf"]
    # prefix token shorter than 6 chars does not match
    assert match_query_docs("ESP32 模组", table) == []
    # token is not a prefix
    assert match_query_docs("ESP32-C3 模组", table) == []
    # manifest order is preserved for multiple hits
    assert match_query_docs("LT3092 和 ICM-42688-P 对比", table) == [
        "icm-42688-p.pdf",
        "lt3092.pdf",
    ]
    assert match_query_docs("最大工作频率是多少？", table) == []


# --------------------------------------------------------------------------- #
# Routing behaviour (§3.3)
# --------------------------------------------------------------------------- #
def test_retrieve_unmatched_query_equals_global_bm25(tmp_path):
    chunks = [
        _chunk("misc.pdf", 1, 0, "switching regulator maximum output current"),
        _chunk("XYZ123.pdf", 2, 0, "regulator feedback voltage reference"),
        _chunk("ABC456.pdf", 3, 0, "charger input voltage limit"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [("XYZ123.pdf", "XYZ123 regulator"), ("ABC456.pdf", "ABC456 charger")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "maximum switching current of regulator"
    assert match_query_docs(query, retriever.doc_identifiers) == []
    hits = retriever.retrieve(query, k=5)
    expected = [
        _expected_hit(chunks[idx], score)
        for idx, score in retriever.bm25.search(query, k=5)
    ]
    assert expected
    assert hits == expected


def test_retrieve_without_manifest_or_default_manifest_is_global(tmp_path):
    chunks = [
        _chunk("XYZ123.pdf", 1, 0, "voltage regulator output current"),
        _chunk("misc.pdf", 2, 0, "voltage regulator feedback divider"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    query = "XYZ123 voltage regulator"
    global_expected = None
    for manifest_arg in ({}, {"manifest_path": tmp_path / "missing.json"}):
        retriever = DatasheetRetriever(index_dir, **manifest_arg)
        hits = retriever.retrieve(query, k=5)
        if global_expected is None:
            global_expected = [
                _expected_hit(chunks[idx], score)
                for idx, score in retriever.bm25.search(query, k=5)
            ]
        assert hits == global_expected
        assert hits
    # Default manifest (real repository manifest) has no XYZ123.pdf identifier.
    default_retriever = DatasheetRetriever(index_dir)
    assert default_retriever.retrieve(query, k=5) == global_expected


def test_retrieve_single_doc_routes_within_matched_doc(tmp_path):
    entity = "ICM-42688-P_规格书.PDF"
    chunks = [
        _chunk("other.pdf", 1, 0, "fifo fifo fifo buffer buffer buffer capacity capacity"),
        _chunk("other.pdf", 2, 0, "fifo buffer capacity fifo buffer capacity"),
        _chunk(entity, 10, 0, "fifo buffer capacity"),
        _chunk(entity, 11, 0, "fifo buffer"),
        _chunk(entity, 12, 0, "fifo buffer capacity fifo buffer"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [("other.pdf", "OTHER999 sensor"), (entity, "ICM-42688-P 6 轴传感器")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "ICM-42688-P FIFO buffer capacity"
    assert match_query_docs(query, retriever.doc_identifiers) == [entity]

    ranked = retriever.bm25.search(query, k=retriever.bm25.n_docs)
    expected = [
        _expected_hit(chunks[idx], score)
        for idx, score in ranked
        if chunks[idx]["doc"] == entity
    ][:5]
    hits = retriever.retrieve(query, k=5)
    assert hits == expected
    assert len(hits) == 3
    assert all(h["doc"] == entity for h in hits)
    # Global BM25 would have ranked other.pdf chunks first.
    assert ranked[0][0] < 3 or chunks[ranked[0][0]]["doc"] != entity


def test_retrieve_two_docs_round_robin_by_first_hit_score(tmp_path):
    doc_a = "AAA111.pdf"
    doc_b = "BBB222.pdf"
    chunks = [
        _chunk(doc_a, 1, 0, "voltage"),
        _chunk(doc_a, 2, 0, "voltage"),
        _chunk(doc_a, 3, 0, "voltage"),
        _chunk(doc_b, 1, 0, "voltage voltage voltage voltage"),
        _chunk(doc_b, 2, 0, "voltage voltage"),
        _chunk(doc_b, 3, 0, "voltage"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [(doc_a, "AAA111 chip"), (doc_b, "BBB222 chip")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "AAA111 BBB222 voltage"
    assert match_query_docs(query, retriever.doc_identifiers) == [doc_a, doc_b]
    per_doc = _per_doc_ranked(retriever, query)
    assert len(per_doc[doc_a]) == 3 and len(per_doc[doc_b]) == 3
    assert per_doc[doc_b][0][1] > per_doc[doc_a][0][1]
    assert [s for _, s in per_doc[doc_b]] == sorted(
        (s for _, s in per_doc[doc_b]), reverse=True
    )

    hits = retriever.retrieve(query, k=5)
    expected_pairs = [
        per_doc[doc_b][0],
        per_doc[doc_a][0],
        per_doc[doc_b][1],
        per_doc[doc_a][1],
        per_doc[doc_b][2],
    ]
    assert hits == [_expected_hit(chunks[i], s) for i, s in expected_pairs]
    assert [h["doc"] for h in hits] == [doc_b, doc_a, doc_b, doc_a, doc_b]


def test_retrieve_two_docs_tie_breaks_by_filename_ascending(tmp_path):
    doc_z = "zeta.pdf"
    doc_a = "alpha.pdf"
    chunks = [
        _chunk(doc_z, 1, 0, "voltage regulation circuit"),
        _chunk(doc_z, 2, 0, "voltage regulation circuit"),
        _chunk(doc_z, 3, 0, "voltage regulation circuit"),
        _chunk(doc_a, 1, 0, "voltage regulation circuit"),
        _chunk(doc_a, 2, 0, "voltage regulation circuit"),
        _chunk(doc_a, 3, 0, "voltage regulation circuit"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    # Manifest lists zeta first; tie must still sort alpha first by filename.
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [(doc_z, "ZZZ999 chip"), (doc_a, "AAA111 chip")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "AAA111 ZZZ999 voltage"
    assert match_query_docs(query, retriever.doc_identifiers) == [doc_z, doc_a]
    per_doc = _per_doc_ranked(retriever, query)
    assert per_doc[doc_z][0][1] == per_doc[doc_a][0][1]

    hits = retriever.retrieve(query, k=4)
    assert [h["doc"] for h in hits] == [doc_a, doc_z, doc_a, doc_z]
    # Global BM25 tie-break uses chunk index, so zeta chunks come first there.
    global_top = retriever.bm25.search(query, k=4)
    assert [chunks[idx]["doc"] for idx, _ in global_top] == [doc_z] * 3 + [doc_a]


def test_retrieve_two_docs_skips_exhausted_list(tmp_path):
    doc_a = "AAA111.pdf"
    doc_b = "BBB222.pdf"
    chunks = [
        _chunk(doc_a, 1, 0, "regulator regulator regulator regulator"),
        _chunk(doc_a, 2, 0, "regulator regulator"),
        _chunk(doc_a, 3, 0, "regulator"),
        _chunk(doc_b, 1, 0, "regulator"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [(doc_a, "AAA111 chip"), (doc_b, "BBB222 chip")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "AAA111 BBB222 regulator"
    assert match_query_docs(query, retriever.doc_identifiers) == [doc_a, doc_b]
    per_doc = _per_doc_ranked(retriever, query)
    assert per_doc[doc_a][0][1] > per_doc[doc_b][0][1]
    assert len(per_doc[doc_b]) == 1

    hits = retriever.retrieve(query, k=4)
    assert [h["doc"] for h in hits] == [doc_a, doc_b, doc_a, doc_a]
    expected_pairs = [
        per_doc[doc_a][0],
        per_doc[doc_b][0],
        per_doc[doc_a][1],
        per_doc[doc_a][2],
    ]
    assert hits == [_expected_hit(chunks[i], s) for i, s in expected_pairs]


def test_retrieve_all_matched_lists_empty_falls_back_to_global(tmp_path):
    chunks = [
        _chunk("AAA111.pdf", 1, 0, "thermal resistance junction temperature"),
        _chunk("BBB222.pdf", 1, 0, "package outline dimensions"),
        _chunk("misc.pdf", 1, 0, "voltage regulator output voltage"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [("AAA111.pdf", "AAA111 chip"), ("BBB222.pdf", "BBB222 chip")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "AAA111 BBB222 voltage regulator"
    assert match_query_docs(query, retriever.doc_identifiers) == [
        "AAA111.pdf",
        "BBB222.pdf",
    ]
    hits = retriever.retrieve(query, k=5)
    expected = [
        _expected_hit(chunks[idx], score)
        for idx, score in retriever.bm25.search(query, k=5)
    ]
    assert hits == expected
    assert [h["doc"] for h in hits] == ["misc.pdf"]


# --------------------------------------------------------------------------- #
# Hit structure / score precision
# --------------------------------------------------------------------------- #
def test_retrieve_hit_fields_and_score_rounding(tmp_path):
    entity = "ICM-42688-P.pdf"
    chunks = [
        _chunk(entity, 7, 0, "ICM-42688-P fifo buffer capacity detail"),
        _chunk(entity, 8, 0, "ICM-42688-P fifo buffer"),
        _chunk("other.pdf", 1, 0, "fifo buffer capacity capacity"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _write_manifest_docs(
        tmp_path / "manifest.json",
        [(entity, "ICM-42688-P sensor")],
    )
    retriever = DatasheetRetriever(index_dir, manifest_path=manifest)
    query = "ICM-42688-P fifo buffer capacity"
    hits = retriever.retrieve(query, k=5)
    assert hits
    raw_scores = dict(retriever.bm25.search(query, k=retriever.bm25.n_docs))
    by_idx = {c["chunk_id"]: i for i, c in enumerate(chunks)}
    for hit in hits:
        assert set(hit) == HIT_KEYS
        assert isinstance(hit["page"], int)
        assert hit["citation"] == f"{hit['doc']} p.{hit['page']}"
        assert hit["score"] == round(hit["score"], 4)
        assert hit["score"] == round(float(raw_scores[by_idx[hit["chunk_id"]]]), 4)
