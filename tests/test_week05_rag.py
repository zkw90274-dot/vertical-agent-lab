"""Offline tests for Week 5 ingestion and hybrid retrieval."""

from pathlib import Path

import pytest

from week05.eval_retrieval import (
    DEFAULT_QUERIES,
    evaluate,
    load_queries,
    render_report,
)
from week05.ingest import DEFAULT_DOCS, main as ingest_main
from week05.rag import (
    Chunk,
    HashingEmbedder,
    HybridIndex,
    build_chunks,
    build_index_from_docs,
    chunk_text,
    citation,
    extract_version,
    load_chunks,
    load_index,
    parse_text_file,
    save_index,
    split_sections,
    tokenize,
)


def test_tokenize_mixed():
    tokens = tokenize("TPS54331 3.5-V input, 3-A output")
    assert "tps54331" in tokens
    assert "3.5-v" in tokens
    assert "3-a" in tokens


def test_chunk_text_overlap():
    text = " ".join(f"w{index}" for index in range(1200))
    chunks = chunk_text(text, max_tokens=500, overlap=70)

    assert len(chunks) > 1
    assert all(len(chunk.split()) <= 500 for chunk in chunks)
    assert chunks[0].split()[-70:] == chunks[1].split()[:70]


def test_chunk_text_invalid_overlap():
    with pytest.raises(ValueError):
        chunk_text("a b c", max_tokens=10, overlap=10)


def test_split_sections():
    text = "Features\n- input voltage\nElectrical Characteristics\n- 3.5 V"
    sections = split_sections(text)
    names = [name for name, _ in sections]
    assert "Features" in names
    assert "Electrical Characteristics" in names


def test_parse_text_pages():
    path = DEFAULT_DOCS / "tps54331_datasheet.txt"
    pages = parse_text_file(path, source="test")
    assert [page.page for page in pages] == [1, 2, 3]
    assert all(page.doc_id == "tps54331_datasheet" for page in pages)


def test_build_chunks_metadata():
    pages = parse_text_file(
        DEFAULT_DOCS / "tps54331_datasheet.txt",
        source="test",
    )
    chunks = build_chunks(pages, max_tokens=500, overlap=70)

    assert chunks
    assert all(chunk.doc_id == "tps54331_datasheet" for chunk in chunks)
    assert all(chunk.page in {1, 2, 3} for chunk in chunks)
    assert all(len(chunk.text.split()) >= 8 for chunk in chunks)
    assert any("SOIC-8" in chunk.text for chunk in chunks)


def test_hashing_embedder_deterministic():
    embedder = HashingEmbedder(dim=64)
    first = embedder.embed("TPS54331 input voltage")
    second = embedder.embed("TPS54331 input voltage")
    assert first == second
    assert len(first) == 64
    assert abs(sum(value * value for value in first) - 1.0) < 1e-9


def test_build_index_and_search():
    chunks, documents = build_index_from_docs(DEFAULT_DOCS)
    index = HybridIndex(chunks)

    hits = index.search("TPS54331 input voltage range", top_k=5)

    assert hits
    assert hits[0].chunk.doc_id == "tps54331_datasheet"
    assert "p." in citation(hits[0].chunk)
    assert len(documents) == 3


def test_save_load_index(tmp_path):
    chunks, _ = build_index_from_docs(DEFAULT_DOCS)
    save_index(
        chunks,
        tmp_path,
        {"chunk_count": len(chunks), "documents": []},
    )

    assert (tmp_path / "chunks.jsonl").exists()
    assert (tmp_path / "manifest.json").exists()

    loaded = load_chunks(tmp_path)
    assert len(loaded) == len(chunks)

    index = load_index(tmp_path)
    hits = index.search("STM32F103 ADC resolution", top_k=3)
    assert hits


def test_extract_version():
    assert extract_version(Path("tps54331_v2.pdf")) == "v2"
    assert extract_version(Path("tps54331.pdf")) == "unknown"


def test_citation():
    chunk = Chunk(
        chunk_id="c1",
        doc_id="doc",
        title="TPS54331",
        page=2,
        section="Electrical Characteristics",
        text="3.5 V to 28 V",
        source="test",
        version="unknown",
    )
    assert citation(chunk) == "[TPS54331 p.2 §Electrical Characteristics]"


def test_evaluate_sample_queries():
    chunks, _ = build_index_from_docs(DEFAULT_DOCS)
    index = HybridIndex(chunks)
    queries = load_queries(DEFAULT_QUERIES)

    metrics, rows = evaluate(index, queries, top_k=5)

    assert metrics["queries"] == 20
    assert metrics["top_k_accuracy"] >= 0.8
    assert len(rows) == 20


def test_render_report():
    metrics = {
        "queries": 1,
        "top_k": 5,
        "top1_accuracy": 1.0,
        "top_k_accuracy": 1.0,
        "mrr": 1.0,
    }
    rows = [{
        "id": "q1",
        "query": "test",
        "rank": 1,
        "top_citation": "[doc p.1]",
        "top_score": 1.0,
    }]
    report = render_report(metrics, rows)
    assert "# Week 5 检索评测报告" in report
    assert "top-1 准确率" in report
    assert "q1" in report


def test_ingest_cli(tmp_path):
    out = tmp_path / "index"
    assert ingest_main([
        "--docs", str(DEFAULT_DOCS),
        "--out", str(out),
    ]) == 0
    assert len(load_chunks(out)) > 0
