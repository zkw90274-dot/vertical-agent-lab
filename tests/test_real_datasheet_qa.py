"""Offline tests for real_datasheet_qa (EE-Datasheet-QA v0.1).

No LLM calls. Tests that need real PDFs skip when no datasheet PDF directory
is available (DATASHEET_PDF_DIR or the local Desktop datasheet folder).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import ask, baseline, common, ingest, retriever  # noqa: E402
from real_datasheet_qa import eval as ds_eval  # noqa: E402
from real_datasheet_qa import verify_questions as vq  # noqa: E402
from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    load_jsonl,
    load_manifest,
    locate_quote,
    normalize_page_text,
    squash,
)
from real_datasheet_qa.retriever import BM25Index, DatasheetRetriever, tokenize  # noqa: E402
from shared.llm import LLMResult  # noqa: E402

PKG_DIR = ROOT / "real_datasheet_qa"
MANIFEST_PATH = PKG_DIR / "manifest.json"
QUESTIONS_PATH = PKG_DIR / "questions.jsonl"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _pdf_dir() -> Path | None:
    env = os.environ.get("DATASHEET_PDF_DIR", "").strip()
    if env:
        p = Path(env).expanduser()
        if p.is_dir():
            return p
    candidate = Path.home() / "Desktop" / "数据手册"
    return candidate if candidate.is_dir() else None


def _make_index(tmp_path: Path, chunks: list[dict], pages: list[dict]) -> Path:
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    common.write_jsonl(index_dir / "chunks.jsonl", chunks)
    common.write_jsonl(index_dir / "pages.jsonl", pages)
    bm25 = BM25Index.from_chunks(chunks)
    common.write_json(index_dir / "bm25.json", bm25.to_dict())
    common.write_json(
        index_dir / "index_meta.json",
        {"documents": len({c["doc"] for c in chunks}), "pages": len(pages), "chunks": len(chunks)},
    )
    return index_dir


class _FakeLLMClient:
    def __init__(self, content: str | Exception, model: str = "fake-model") -> None:
        self._content = content
        self.settings = type("S", (), {"model": model})()
        self.calls: list[dict] = []

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls.append({"messages": messages, **kwargs})
        if isinstance(self._content, Exception):
            raise self._content
        return LLMResult(
            content=self._content,
            prompt_tokens=100,
            completion_tokens=50,
            cost_usd=0.0001,
            latency_ms=12.5,
        )


class _FakeRetriever:
    def __init__(self, doc: str, page: int, text: str) -> None:
        self.doc = doc
        self.page = page
        self.text = text

    def retrieve(self, query: str, k: int = 5):  # noqa: ANN001
        return [
            {
                "chunk_id": f"demo::p{self.page}::c0",
                "doc": self.doc,
                "page": self.page,
                "score": 9.0,
                "text": self.text,
                "citation": f"{self.doc} p.{self.page}",
            }
        ]

    def page_text(self, doc: str, page: int) -> str:
        return self.text if (doc == self.doc and page == self.page) else ""


# --------------------------------------------------------------------------- #
# Manifest
# --------------------------------------------------------------------------- #
def test_manifest_has_30_unique_docs_and_exclusions():
    manifest = load_manifest(MANIFEST_PATH)
    selected = manifest["selected"]
    assert len(selected) == 30
    assert len({e["filename"] for e in selected}) == 30
    assert len({e["sha256"] for e in selected}) == 30
    for entry in selected:
        for field in ("filename", "sha256", "pages", "text_chars", "title", "category", "id"):
            assert field in entry
        assert entry["pages"] > 0 and entry["text_chars"] > 0
        assert len(entry["sha256"]) == 64
    assert manifest["counts"]["selected"] == 30
    assert manifest["counts"]["files_seen"] == 51
    assert manifest["counts"]["unique_sha256"] == 49
    assert manifest["counts"]["duplicate_file_entries"] == 2
    assert manifest["counts"]["files_without_extractable_text"] == 2
    assert len({e["sha256"] for e in selected}) == 30
    excluded = manifest["excluded"]
    assert len(excluded) == 21
    selected_names = {e["filename"] for e in selected}
    excluded_names = {e["filename"] for e in excluded}
    assert selected_names.isdisjoint(excluded_names)
    reasons = {e["reason_code"] for e in excluded}
    assert {"duplicate_file", "no_extractable_text", "not_datasheet", "duplicate_model"} <= reasons
    categories = {e["category"] for e in selected}
    assert {"MCU/无线", "传感器", "电源/电池", "音频", "接口/显示", "电机驱动"} <= categories


def test_committed_files_have_no_personal_path():
    forbidden = ["C:" + "\\" + "Users", "www" + "zk", "/" + "Desktop/"]
    for path in sorted(PKG_DIR.iterdir()):
        if not path.is_file() or path.suffix.lower() in {".pyc"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for marker in forbidden:
            assert marker not in text, f"personal path marker {marker!r} found in {path.name}"


# --------------------------------------------------------------------------- #
# Text normalization / quotes
# --------------------------------------------------------------------------- #
def test_normalize_and_squash():
    raw = "  Line one  \r\nLine two\r\n\r\n\r\n\r\nLine three   \r\n"
    norm = normalize_page_text(raw)
    assert norm == "Line one\nLine two\n\nLine three"
    assert squash(" a \n\t b  c ") == "a b c"


def test_locate_quote_whitespace_insensitive_returns_exact_slice():
    page = "Features\nSupply voltage: 2.7 V to\n5.5 V max.\nCurrent 100 mA."
    located = locate_quote(page, "Supply voltage: 2.7 V to 5.5 V max.")
    assert located == "Supply voltage: 2.7 V to\n5.5 V max."
    assert located in page
    assert locate_quote(page, "not in page") is None
    assert locate_quote(page, "   ") is None
    # CJK line break: PDF has a newline where the LLM writes no space
    cjk_page = "请注意，这些数据与显示值存在大约±25 %\n偏差。"
    located_cjk = locate_quote(cjk_page, "这些数据与显示值存在大约±25 %偏差。")
    assert located_cjk == "这些数据与显示值存在大约±25 %\n偏差。"
    assert located_cjk in cjk_page


def test_match_text_normalizes_units_and_spacing():
    assert common.match_text("80 MHz") == common.match_text("80MHz")
    assert common.match_text("18 μA") == common.match_text("18uA")
    assert common.match_text("18 µA") == common.match_text("18uA")
    assert common.match_text("100 Ω") == common.match_text("100 Ω")
    assert common.match_text("260 ℃") == common.match_text("260 °C")
    assert common.match_text("-40 to 125 °C") == common.match_text("–40 to 125 °C")


# --------------------------------------------------------------------------- #
# Chunking / ingest
# --------------------------------------------------------------------------- #
def test_chunk_page_constraints_and_ids():
    paragraphs = [f"Paragraph {i}: " + ("spec value 3.3 V " * 25) for i in range(8)]
    text = "\n\n".join(paragraphs)
    chunks = ingest.chunk_page("demo.pdf", "demo", 4, text, min_chars=500, max_chars=800)
    assert len(chunks) >= 2
    for i, chunk in enumerate(chunks):
        assert chunk["chunk_id"] == f"demo::p4::c{i}"
        assert chunk["doc"] == "demo.pdf"
        assert chunk["doc_id"] == "demo"
        assert chunk["page"] == 4
        assert chunk["chunk_index"] == i
        assert chunk["char_count"] == len(chunk["text"])
        assert 0 < chunk["char_count"] <= 800
    assert ingest.chunk_page("demo.pdf", "demo", 1, "", 500, 800) == []


def test_chunk_page_short_page_and_long_block():
    short = ingest.chunk_page("d.pdf", "d", 1, "Only one line.", 500, 800)
    assert len(short) == 1 and short[0]["char_count"] == len("Only one line.")
    long_block = " ".join(["word"] * 500)  # ~2499 chars, no punctuation
    chunks = ingest.chunk_page("d.pdf", "d", 2, long_block, 500, 800)
    assert len(chunks) >= 4
    assert all(c["char_count"] <= 800 for c in chunks)
    with pytest.raises(ValueError):
        ingest.chunk_page("d.pdf", "d", 1, "x", min_chars=0, max_chars=800)


def test_ingest_build_index_on_synthetic_pdf(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    pdf_path = pdf_dir / "demo_ic.pdf"
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "DEMO123 Datasheet. Supply voltage range is 2.7 V to 5.5 V. "
        "Maximum output current is 500 mA. Operating temperature -40 C to 85 C.",
    )
    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        "Timing table: startup time 2 ms typical, switching frequency 1.2 MHz.",
    )
    doc.save(str(pdf_path))
    doc.close()
    sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    manifest = {
        "selected": [
            {
                "id": "demo-ic",
                "filename": "demo_ic.pdf",
                "sha256": sha,
                "pages": 2,
                "text_chars": 1,
                "title": "Demo IC",
                "category": "MCU/无线",
            }
        ]
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    out_dir = tmp_path / "index"
    summary = ingest.build_index(pdf_dir, manifest_path=manifest_path, out_dir=out_dir)
    assert summary["documents"] == 1
    assert summary["pages"] == 2
    assert summary["chunks"] >= 2
    assert (out_dir / "bm25.json").is_file()
    r = DatasheetRetriever(out_dir)
    hits = r.retrieve("supply voltage range", k=3)
    assert hits and hits[0]["doc"] == "demo_ic.pdf"
    assert hits[0]["page"] in (1, 2)
    assert "p." in hits[0]["citation"]
    assert "500 mA" in r.page_text("demo_ic.pdf", 1)


# --------------------------------------------------------------------------- #
# Tokenizer / BM25 / retriever
# --------------------------------------------------------------------------- #
def test_tokenizer_ascii_and_cjk_bigrams():
    tokens = tokenize("STM32WB 最大主频 3.3V, 1000mA")
    assert "stm32wb" in tokens
    assert "3.3" in tokens
    assert "1000ma" in tokens
    for bigram in ("最大", "大主", "主频"):
        assert bigram in tokens
    assert tokenize("单") == ["单"]


def test_bm25_ranks_relevant_chunk_first_and_roundtrips():
    chunks = [
        {"chunk_id": "a::p1::c0", "doc": "a.pdf", "page": 1, "text": "TP4056 charging current is 1000 mA maximum."},
        {"chunk_id": "b::p2::c0", "doc": "b.pdf", "page": 2, "text": "BMI270 accelerometer range and gyroscope data."},
        {"chunk_id": "c::p3::c0", "doc": "c.pdf", "page": 3, "text": "充电电流由外部电阻设定，最大可达 1000mA。"},
    ]
    index = BM25Index.from_chunks(chunks)
    top = index.search("TP4056 charging current", k=2)
    assert top and top[0][0] == 0
    zh_top = index.search("充电电流 最大", k=2)
    assert zh_top and zh_top[0][0] == 2
    assert index.search("nonexistenttokenxyz", k=3) == []
    assert index.search("TP4056", k=0) == []
    restored = BM25Index.from_dict(index.to_dict(), chunks)
    assert [i for i, _ in restored.search("TP4056 charging current", k=2)] == [i for i, _ in top]


def test_retriever_returns_required_fields(tmp_path):
    chunks = [
        {"chunk_id": "a::p1::c0", "doc": "a.pdf", "page": 1, "text": "TP4056 maximum charging current 1000mA."},
        {"chunk_id": "a::p2::c0", "doc": "a.pdf", "page": 2, "text": "Other content about packaging."},
    ]
    pages = [
        {"doc": "a.pdf", "doc_id": "a", "page": 1, "text": "TP4056 maximum charging current 1000mA."},
        {"doc": "a.pdf", "doc_id": "a", "page": 2, "text": "Other content about packaging."},
    ]
    index_dir = _make_index(tmp_path, chunks, pages)
    r = DatasheetRetriever(index_dir)
    hits = r.retrieve("TP4056 charging current", k=5)
    assert hits[0]["doc"] == "a.pdf" and hits[0]["page"] == 1
    for key in ("chunk_id", "doc", "page", "score", "text", "citation"):
        assert key in hits[0]
    assert hits[0]["citation"] == "a.pdf p.1"
    assert r.page_text("a.pdf", 1).startswith("TP4056")
    with pytest.raises(FileNotFoundError):
        DatasheetRetriever(tmp_path / "missing")


# --------------------------------------------------------------------------- #
# Citation verification / ask pipeline (fake LLM)
# --------------------------------------------------------------------------- #
def test_verify_citations_grounded_and_rejected():
    page = "Supply voltage: 2.7 V to\n5.5 V max. Current 100 mA."
    sources = [
        {
            "source_id": "S1",
            "hit": {
                "chunk_id": "d::p1::c0",
                "doc": "d.pdf",
                "page": 1,
                "score": 1.0,
                "text": "Supply voltage: 2.7 V to 5.5 V max. Current 100 mA.",
                "citation": "d.pdf p.1",
            },
        }
    ]

    def lookup(doc, pg):
        return page if (doc, pg) == ("d.pdf", 1) else ""

    raw = [
        {"source_id": "S1", "quote": "Supply voltage: 2.7 V to 5.5 V max."},
        {"source_id": "S1", "quote": "Supply voltage: 2.7 V to 5.5 V max."},  # duplicate
        {"source_id": "S1", "quote": "Maximum frequency is 64 MHz."},  # fabricated
        {"source_id": "S9", "quote": "Current 100 mA."},  # unknown source
        {"source_id": "S1", "quote": "abc"},  # too short
    ]
    valid, rejected = ask.verify_citations(raw, sources, lookup)
    assert len(valid) == 1
    assert valid[0]["quote"] in page
    assert "\n" in valid[0]["quote"]  # exact slice from page, not the flattened quote
    assert len(rejected) == 3  # duplicate valid citation is silently deduped
    reasons = " | ".join(r["reason"] for r in rejected)
    assert "not a substring" in reasons and "unknown source_id" in reasons and "too short" in reasons


def test_parse_json_payload_handles_fences_and_prose():
    assert ask.parse_json_payload('{"a": 1}') == {"a": 1}
    assert ask.parse_json_payload("```json\n{\"a\": 2}\n```") == {"a": 2}
    assert ask.parse_json_payload('prefix {"a": 3} suffix') == {"a": 3}
    with pytest.raises((json.JSONDecodeError, ValueError)):
        ask.parse_json_payload("not json at all")


def test_answer_question_with_fake_llm_accepts_grounded_citation():
    page = "TP4056 datasheet.\nThe maximum charging current can reach 1000mA."
    r = _FakeRetriever("tp4056.pdf", 11, squash(page))
    payload = {
        "answer": "TP4056 最大充电电流可达 1000mA。",
        "sufficient": True,
        "citations": [{"source_id": "S1", "quote": "maximum charging current can reach 1000mA"}],
        "missing": [],
    }
    client = _FakeLLMClient(json.dumps(payload))
    result = ask.answer_question("TP4056 最大充电电流？", r, client, k=3)
    assert result["sufficient"] is True and result["refused"] is False
    assert len(result["citations"]) == 1
    assert result["citations"][0]["quote"] in page
    assert result["citations"][0]["doc"] == "tp4056.pdf"
    assert result["citations"][0]["page"] == 11
    assert result["rejected_citations"] == []
    assert result["prompt_tokens"] == 100 and result["completion_tokens"] == 50
    assert result["cost_usd"] == pytest.approx(0.0001)
    assert result["latency_ms"] >= result["retrieval_ms"]


def test_answer_question_drops_fabricated_quote_and_refuses():
    page = "TP4056 datasheet. Maximum charging current 1000mA."
    r = _FakeRetriever("tp4056.pdf", 11, page)
    payload = {
        "answer": "TP4056 最大充电电流 2A。",
        "sufficient": True,
        "citations": [{"source_id": "S1", "quote": "maximum charging current is 2000mA"}],
        "missing": [],
    }
    client = _FakeLLMClient(json.dumps(payload))
    result = ask.answer_question("TP4056 最大充电电流？", r, client)
    assert result["citations"] == []
    assert len(result["rejected_citations"]) == 1
    assert result["sufficient"] is False and result["refused"] is True
    assert result["answer"] == ask.REFUSAL_NO_CITATION


def test_answer_question_refusal_and_parse_error():
    page = "Irrelevant content about packaging."
    r = _FakeRetriever("d.pdf", 1, page)
    refuse = {"answer": "片段不包含该信息。", "sufficient": False, "citations": [], "missing": ["price"]}
    result = ask.answer_question("price?", r, _FakeLLMClient(json.dumps(refuse)))
    assert result["refused"] is True and result["sufficient"] is False
    assert result["missing"] == ["price"]
    bad = ask.answer_question("price?", r, _FakeLLMClient("not json"))
    assert bad["parse_error"] is True
    assert bad["refused"] is False  # parse errors are tracked separately from refusals


def test_answer_question_reports_optional_phases():
    page = "TP4056 datasheet.\nThe maximum charging current can reach 1000mA."
    r = _FakeRetriever("tp4056.pdf", 11, squash(page))
    payload = {
        "answer": "TP4056 最大充电电流可达 1000mA。",
        "sufficient": True,
        "citations": [{"source_id": "S1", "quote": "maximum charging current can reach 1000mA"}],
        "missing": [],
    }
    phases: list[tuple[str, str]] = []
    result = ask.answer_question(
        "TP4056 最大充电电流？",
        r,
        _FakeLLMClient(json.dumps(payload)),
        k=3,
        on_phase=lambda phase, detail: phases.append((phase, detail)),
    )
    assert result["citations"]  # default behavior unchanged
    assert [phase for phase, _detail in phases] == [
        "retrieve",
        "generate",
        "verify",
        "verify",
        "done",
    ]
    assert "top-3" in phases[0][1]
    assert "命中 1 个片段" in phases[1][1]
    assert "模型已返回" in phases[2][1]
    assert "1 通过 / 0 被拒" in phases[3][1]
    assert phases[4] == ("done", "完成")


def test_answer_question_phase_callback_on_no_hits_and_llm_error():
    class _EmptyRetriever(_FakeRetriever):
        def retrieve(self, query, k=5):
            return []

    phases: list[tuple[str, str]] = []
    result = ask.answer_question(
        "q",
        _EmptyRetriever("d.pdf", 1, "x"),
        _FakeLLMClient("{}"),
        on_phase=lambda phase, detail: phases.append((phase, detail)),
    )
    assert result["errors"] == ["no_hits"]
    assert [phase for phase, _detail in phases] == ["retrieve", "done"]
    assert phases[-1][1] == "未检索到相关片段"

    phases = []
    with pytest.raises(RuntimeError, match="gateway down"):
        ask.answer_question(
            "q",
            _FakeRetriever("d.pdf", 1, "some page text"),
            _FakeLLMClient(RuntimeError("gateway down")),
            on_phase=lambda phase, detail: phases.append((phase, detail)),
        )
    assert [phase for phase, _detail in phases] == ["retrieve", "generate", "done"]
    assert phases[-1][1] == "模型调用失败"


def test_answer_question_ignores_phase_callback_errors():
    page = "TP4056 datasheet.\nThe maximum charging current can reach 1000mA."
    r = _FakeRetriever("tp4056.pdf", 11, squash(page))
    payload = {
        "answer": "TP4056 最大充电电流可达 1000mA。",
        "sufficient": True,
        "citations": [{"source_id": "S1", "quote": "maximum charging current can reach 1000mA"}],
        "missing": [],
    }

    def boom(_phase: str, _detail: str) -> None:
        raise RuntimeError("progress UI failed")

    result = ask.answer_question("q", r, _FakeLLMClient(json.dumps(payload)), on_phase=boom)
    assert result["sufficient"] is True and len(result["citations"]) == 1


# --------------------------------------------------------------------------- #
# Scorer / baseline / retrieval metrics
# --------------------------------------------------------------------------- #
def test_score_answer_shared_scorer():
    pages = {("tp4056.pdf", 11): "The maximum charging current can reach 1000mA."}
    lookup = lambda doc, pg: pages.get((doc, int(pg)), "")  # noqa: E731
    item = {
        "id": "q001",
        "type": "simple",
        "question": "TP4056 最大充电电流是多少？",
        "expected_docs": ["tp4056.pdf"],
        "gold_pages": [{"doc": "tp4056.pdf", "page": 11}],
        "gold_quotes": [{"doc": "tp4056.pdf", "page": 11, "quote": "maximum charging current can reach 1000mA"}],
        "expected_keywords": ["1000mA"],
        "should_refuse": False,
    }
    good = {
        "answer": "最大可达 1000mA。",
        "sufficient": True,
        "refused": False,
        "citations": [{"doc": "tp4056.pdf", "page": 11, "quote": "maximum charging current can reach 1000mA"}],
        "rejected_citations": [],
    }
    scored = ds_eval.score_answer(item, good, lookup)
    assert scored["correct"] is True and scored["kw_ok"] is True
    assert scored["citation_valid_count"] == 1 and scored["citation_proposed"] == 1

    bad_quote = copy.deepcopy(good)
    bad_quote["citations"] = [{"doc": "tp4056.pdf", "page": 11, "quote": "charging current is 3A"}]
    assert ds_eval.score_answer(item, bad_quote, lookup)["correct"] is False

    missing_kw = copy.deepcopy(good)
    missing_kw["answer"] = "最大可达 2A。"
    assert ds_eval.score_answer(item, missing_kw, lookup)["correct"] is False

    refused = {"answer": "无法回答", "sufficient": False, "refused": True, "citations": [], "rejected_citations": []}
    refused_score = ds_eval.score_answer(item, refused, lookup)
    assert refused_score["correct"] is False and refused_score["over_refusal"] is True

    una = {
        "id": "q091",
        "type": "unanswerable",
        "question": "NE555 价格？",
        "expected_docs": [],
        "gold_pages": [],
        "gold_quotes": [],
        "expected_keywords": [],
        "should_refuse": True,
    }
    assert ds_eval.score_answer(una, refused, lookup)["correct"] is True
    assert ds_eval.score_answer(una, good, lookup)["correct"] is False


def test_retrieval_metrics_chunk_and_doc_level():
    item = {
        "type": "multi_hop",
        "expected_docs": ["a.pdf", "b.pdf"],
        "gold_pages": [{"doc": "a.pdf", "page": 3}, {"doc": "b.pdf", "page": 7}],
    }
    hits_full = [
        {"doc": "a.pdf", "page": 3},
        {"doc": "b.pdf", "page": 7},
        {"doc": "c.pdf", "page": 1},
    ]
    m = ds_eval.retrieval_metrics(item, hits_full)
    assert m["chunk_recall@1"] == 0.5
    assert m["chunk_recall@5"] == 1.0
    assert m["doc_recall@5"] == 1.0
    assert m["hit@1"] == 1.0 and m["full_hit@1"] == 0.0
    assert m["full_hit@5"] == 1.0
    hits_partial = [{"doc": "a.pdf", "page": 3}, {"doc": "x.pdf", "page": 1}]
    m2 = ds_eval.retrieval_metrics(item, hits_partial)
    assert m2["chunk_recall@5"] == 0.5
    assert m2["doc_recall@5"] == 0.5
    assert m2["full_hit@5"] == 0.0
    assert ds_eval.retrieval_metrics({"type": "unanswerable"}, hits_full) is None


def test_baseline_echo_top1_below_30_percent():
    questions = load_jsonl(QUESTIONS_PATH)
    records, summary = baseline.run_baseline(questions)
    all_s = summary["all"]
    assert len(records) == 120
    assert all_s["answer_accuracy"] < 0.30
    assert all_s["refusal_accuracy"] == 0.0  # echo never refuses
    assert all_s["over_refusal_rate"] == 0.0
    report = baseline.render_baseline_report(summary, records)
    assert "退化基线" in report and "PASS" in report


def test_baseline_tiny_example_uses_same_scorer():
    questions = [
        {
            "id": "q001",
            "type": "simple",
            "question": "TP4056 最大充电电流？",
            "expected_docs": ["tp4056.pdf"],
            "gold_pages": [{"doc": "tp4056.pdf", "page": 11}],
            "gold_quotes": [{"doc": "tp4056.pdf", "page": 11, "quote": "maximum charging current can reach 1000mA"}],
            "expected_keywords": ["1000mA"],
            "should_refuse": False,
        },
        {
            "id": "q002",
            "type": "unanswerable",
            "question": "NE555 的价格？",
            "expected_docs": [],
            "gold_pages": [],
            "gold_quotes": [],
            "expected_keywords": [],
            "should_refuse": True,
        },
    ]
    records, summary = baseline.run_baseline(questions)
    assert summary["all"]["n"] == 2
    assert records[0]["correct"] is False
    assert records[1]["correct"] is False  # unanswerable echo does not refuse


# --------------------------------------------------------------------------- #
# Question bank validation
# --------------------------------------------------------------------------- #
def test_questions_file_schema_quota_and_provenance():
    questions = load_jsonl(QUESTIONS_PATH)
    manifest = load_manifest(MANIFEST_PATH)
    errors, warnings, stats = vq.validate_questions(questions, manifest, pages=None)
    assert errors == []
    assert stats["total"] == 120
    assert stats["type_counts"] == {"simple": 50, "multi_hop": 20, "table_timing": 20, "unanswerable": 30}
    assert stats["unique_ids"] == 120
    assert stats["multi_hop_min_distinct_pages"] >= 2
    for item in questions:
        assert list(item.keys()) == list(vq.REQUIRED_FIELDS)
    provenance = json.loads((PKG_DIR / "questions_provenance.json").read_text(encoding="utf-8"))
    assert provenance["counts"] == stats["type_counts"]
    assert provenance["model"]
    assert provenance["built_at_utc"]
    assert "NOT manually reviewed" in provenance["generation_method"]


def test_verify_questions_detects_mutations():
    questions = load_jsonl(QUESTIONS_PATH)
    manifest = load_manifest(MANIFEST_PATH)
    bad = copy.deepcopy(questions)
    bad[1]["id"] = bad[0]["id"]  # duplicate id
    errors, _, _ = vq.validate_questions(bad, manifest, pages=None)
    assert any("duplicate id" in e for e in errors)

    bad = copy.deepcopy(questions)
    kw = bad[0]["expected_keywords"][0]
    bad[0]["question"] = bad[0]["question"] + " " + kw  # keyword leaks into question
    errors, _, _ = vq.validate_questions(bad, manifest, pages=None)
    assert any("appears in the question itself" in e for e in errors)

    bad = copy.deepcopy(questions)
    mh = next(q for q in bad if q["type"] == "multi_hop")
    mh["gold_pages"] = mh["gold_pages"][:1]
    errors, _, _ = vq.validate_questions(bad, manifest, pages=None)
    assert any("multi_hop needs" in e for e in errors)

    bad = copy.deepcopy(questions)
    una = next(q for q in bad if q["type"] == "unanswerable")
    una["expected_docs"] = [manifest["selected"][0]["filename"]]
    errors, _, _ = vq.validate_questions(bad, manifest, pages=None)
    assert any("unanswerable must have empty" in e for e in errors)

    bad = copy.deepcopy(questions)
    q0 = bad[0]
    gq = q0["gold_quotes"][0]
    fake_pages = {(gq["doc"], gq["page"]): "completely unrelated page text"}
    errors, _, _ = vq.validate_questions(bad, manifest, pages=fake_pages)
    assert any("gold_quote not found" in e for e in errors)

    bad = copy.deepcopy(questions)
    bad[0]["gold_quotes"][0]["quote"] = "fabricated quote text that is not on the page"
    errors, _, _ = vq.validate_questions(bad, manifest, pages=None)
    assert any("not grounded in any gold_quote" in e for e in errors)


@pytest.mark.skipif(
    not (DEFAULT_INDEX_DIR / "pages.jsonl").is_file(),
    reason="local derived index (index/real_datasheet/pages.jsonl) not built",
)
def test_questions_gold_quotes_are_exact_page_substrings():
    questions = load_jsonl(QUESTIONS_PATH)
    manifest = load_manifest(MANIFEST_PATH)
    pages = vq.load_page_lookup(DEFAULT_INDEX_DIR)
    assert pages is not None and len(pages) > 0
    errors, _, stats = vq.validate_questions(questions, manifest, pages=pages)
    assert errors == []
    assert stats["gold_quotes_substring_ok"] == stats["gold_quotes_total"] > 0


# --------------------------------------------------------------------------- #
# Real-PDF dependent (skip when the local datasheet directory is absent)
# --------------------------------------------------------------------------- #
def test_real_pdf_extract_and_chunk_if_available():
    pdf_dir = _pdf_dir()
    if pdf_dir is None:
        pytest.skip("datasheet PDF directory not available")
    manifest = load_manifest(MANIFEST_PATH)
    entry = next(
        (e for e in manifest["selected"] if (pdf_dir / e["filename"]).is_file()), None
    )
    if entry is None:
        pytest.skip("none of the manifest PDFs found in the local PDF directory")
    pdf_path = pdf_dir / entry["filename"]
    assert hashlib.sha256(pdf_path.read_bytes()).hexdigest() == entry["sha256"]
    pages = ingest.extract_pdf_pages(pdf_path)
    assert len(pages) == entry["pages"]
    chars = sum(len(t) for t in pages)
    assert chars > 0
    assert abs(chars - entry["text_chars"]) <= 0.05 * entry["text_chars"]
    chunks = []
    for page_no, text in enumerate(pages, start=1):
        chunks.extend(
            ingest.chunk_page(entry["filename"], entry["id"], page_no, text, 500, 800)
        )
    assert chunks
    assert all(1 <= c["char_count"] <= 800 for c in chunks)
    assert all(c["doc"] == entry["filename"] for c in chunks)
    assert len({c["chunk_id"] for c in chunks}) == len(chunks)
