"""Offline tests for shared presentation helpers (real_datasheet_qa/desk.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import desk  # noqa: E402


def settings_values(**overrides) -> dict[str, str]:
    values = {
        "base_url": "http://127.0.0.1:3424/v1",
        "model": "group/claude-chain",
        "api_key": "test-key",
        "input_price": "0.15",
        "output_price": "0.6",
        "timeout_s": "30",
    }
    values.update(overrides)
    return values


def state_result(state: str) -> dict:
    base = {
        "question": "q",
        "model": "test/model",
        "hits": [{"chunk_id": "c1", "doc": "a.pdf", "page": 1, "score": 1.0, "citation": "a.pdf p.1"}],
        "citations": [{"source_id": "S1", "doc": "a.pdf", "page": 1, "quote": "100 Ω"}],
        "rejected_citations": [],
        "missing": [],
        "errors": [],
        "answer": "100 Ω。",
        "sufficient": True,
        "refused": False,
        "parse_error": False,
        "raw_answer": "{}",
    }
    if state == "no_hits":
        return {**base, "hits": [], "citations": [], "sufficient": False, "refused": True,
                "answer": "证据不足：检索未找到相关数据手册片段。"}
    if state == "insufficient":
        return {**base, "citations": [], "sufficient": False, "refused": True, "answer": ""}
    if state == "citations_rejected":
        return {**base, "citations": [], "sufficient": False, "refused": True,
                "rejected_citations": [{"source_id": "S1", "quote": "bad", "reason": "not a substring"}]}
    if state == "parse_error":
        return {**base, "parse_error": True, "refused": False, "citations": [], "sufficient": False}
    return base


def test_overview_loads_committed_summaries():
    overview = desk.load_overview()
    labels = [item.label for item in overview.history]
    assert labels == ["原始基线", "H2 Unicode 引用", "H3 实体路由", "H5 提示词", "H6 max_tokens 4096"]
    current = overview.current
    assert current is not None
    assert current.all["answer_correct"] == 62
    assert current.all["n_answerable"] == 90
    assert current.all["citation_valid_citations"] == 93
    assert current.all["citation_proposed"] == 95
    assert "deepseek" in current.model
    assert set(current.by_type) == {"simple", "multi_hop", "table_timing", "unanswerable"}


def test_overview_tolerates_missing_summaries(tmp_path):
    overview = desk.load_overview(tmp_path)
    assert overview.history == []
    assert overview.current is None


def test_examples_one_per_type_from_question_bank():
    examples = desk.load_examples()
    assert [qtype for _qid, qtype, _question in examples] == [
        "simple",
        "multi_hop",
        "table_timing",
        "unanswerable",
    ]
    assert [qid for qid, _qtype, _question in examples] == ["q001", "q051", "q071", "q091"]
    bank_ids = {
        json.loads(line)["id"]
        for line in (ROOT / "real_datasheet_qa" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    assert {qid for qid, _t, _q in examples} <= bank_ids


def test_examples_tolerates_missing_file(tmp_path):
    assert desk.load_examples(tmp_path / "missing.jsonl") == []


def test_settings_validation_reports_fields_and_builds_env_updates():
    updates, errors = desk.validate_settings_fields(settings_values())
    assert errors == {} and updates is not None
    assert updates["LLM_MODEL"] == "group/claude-chain"
    assert updates["LLM_TIMEOUT_SECONDS"] == "30"
    assert updates["LLM_INPUT_PRICE_PER_1M"] == "0.15"

    for bad, field in (
        ({"base_url": "gateway:3424"}, "base_url"),
        ({"model": ""}, "model"),
        ({"api_key": "  "}, "api_key"),
        ({"input_price": "abc"}, "input_price"),
        ({"output_price": "-1"}, "output_price"),
        ({"timeout_s": "0"}, "timeout_s"),
        ({"input_price": "nan"}, "input_price"),
    ):
        result, field_errors = desk.validate_settings_fields(settings_values(**bad))
        assert result is None and field in field_errors


def test_probe_gateway_with_mock_transport():
    import httpx

    seen: dict[str, str] = {}

    def ok(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization", "")
        return httpx.Response(200, json={"data": [{"id": "group/claude-chain"}]})

    env_updates, _ = desk.validate_settings_fields(settings_values())
    assert env_updates is not None
    message = desk.probe_gateway(env_updates, transport=httpx.MockTransport(ok))
    assert "连接成功" in message and "group/claude-chain" in message
    assert seen["url"] == "http://127.0.0.1:3424/v1/models"
    assert seen["auth"] == "Bearer test-key"

    missing = desk.probe_gateway(
        {**env_updates, "LLM_MODEL": "missing"}, transport=httpx.MockTransport(ok)
    )
    assert "未找到 missing" in missing
    unauthorized = desk.probe_gateway(
        env_updates, transport=httpx.MockTransport(lambda _r: httpx.Response(401, text="no"))
    )
    assert "HTTP 401" in unauthorized

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    assert "连接失败" in desk.probe_gateway(env_updates, transport=httpx.MockTransport(fail))


def test_result_state_classifies_five_states():
    for state in ("answered", "no_hits", "insufficient", "citations_rejected", "parse_error"):
        assert desk.result_state(state_result(state)) == state
    labels = {desk.RESULT_STATE_COPY[state]["label"] for state in desk.RESULT_STATE_COPY}
    assert len(labels) == 5
    assert desk.short_label("H6 max_tokens 4096") == "H6"
    assert desk.short_label("原始基线") == "原始基线"


def test_error_hint_classifies_common_failures():
    assert "超时" in desk.error_hint("ReadTimeout: timed out")
    assert "API Key" in desk.error_hint("HTTP 401: unauthorized")
    assert "模型" in desk.error_hint("HTTP 404 not found")
    assert "限流" in desk.error_hint("HTTP 429")
    assert "暂时不可用" in desk.error_hint("HTTP 502: bad gateway")
    assert "Magpie" in desk.error_hint("Connection refused")
    assert "重试" in desk.error_hint("something odd")


def test_build_export_markdown_contains_quotes_and_validation_note():
    markdown = desk.build_export_markdown("ESR 最大允许值？", state_result("answered"), exported_at="t")
    assert "# 数据手册问答" in markdown
    assert "ESR 最大允许值？" in markdown
    assert "100 Ω" in markdown
    assert "a.pdf · p.1" in markdown
    assert desk.VALIDATION_SCOPE_NOTE in markdown

    rejected = desk.build_export_markdown("q", state_result("citations_rejected"))
    assert "被拒引用（1）" in rejected and "not a substring" in rejected
    no_hits = desk.build_export_markdown("q", state_result("no_hits"))
    assert "缺少证据" not in no_hits and "检索无命中" in no_hits


def test_phases_single_source_matches_common():
    from real_datasheet_qa import common

    assert desk.PHASES is common.PHASES
    assert [key for key, _ in desk.PHASES] == ["retrieve", "generate", "verify", "done"]


def test_load_kb_snapshot_reports_counts_and_missing_pdfs(tmp_path):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "bm25.json").write_text("{}", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"selected": [{"filename": "a.pdf"}, {"filename": "b.pdf"}]}),
        encoding="utf-8",
    )
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    (pdf_dir / "a.pdf").write_bytes(b"%PDF")
    ok = desk.load_kb_snapshot(index_dir, manifest, pdf_dir)
    assert ok["available"] is False and "index_meta.json" in ok["reason"]

    (index_dir / "index_meta.json").write_text(
        json.dumps(
            {
                "documents": 2,
                "pages": 20,
                "chunks": 40,
                "built_at_utc": "2026-12-20T04:42:04+00:00",
                "vocab_size": 1000,
                "chunk_chars_mean": 55.55,
            }
        ),
        encoding="utf-8",
    )
    ok = desk.load_kb_snapshot(index_dir, manifest, pdf_dir)
    assert ok["available"] is True
    assert (ok["documents"], ok["pages"], ok["chunks"]) == (2, 20, 40)
    assert ok["manifest_documents"] == 2
    assert ok["pdf_dir_configured"] is True and ok["missing_pdfs"] == 1
    assert str(tmp_path) not in json.dumps(ok, ensure_ascii=False)

    unknown_dir = desk.load_kb_snapshot(index_dir, manifest, None)
    assert unknown_dir["pdf_dir_configured"] is False and unknown_dir["missing_pdfs"] is None

    (index_dir / "bm25.json").unlink()
    broken = desk.load_kb_snapshot(index_dir, manifest, pdf_dir)
    assert broken["available"] is False and "bm25.json" in broken["reason"]

    (index_dir / "bm25.json").write_text("{}", encoding="utf-8")
    (index_dir / "index_meta.json").write_text("{not json", encoding="utf-8")
    corrupt = desk.load_kb_snapshot(index_dir, manifest, pdf_dir)
    assert corrupt["available"] is False


def test_validate_settings_fields_rejects_malformed_urls():
    for bad in ("http://[", "http://[::1", "http://a b", "http://127.0.0.1:bad/v1"):
        _updates, errors = desk.validate_settings_fields(settings_values(base_url=bad))
        assert "base_url" in errors, bad


def test_load_kb_snapshot_ignores_unsafe_manifest_filenames(tmp_path):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "bm25.json").write_text("{}", encoding="utf-8")
    (index_dir / "index_meta.json").write_text(
        json.dumps({"documents": 1, "pages": 1, "chunks": 1}), encoding="utf-8"
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"selected": [{"filename": "../missing.pdf"}]}), encoding="utf-8"
    )
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    snapshot = desk.load_kb_snapshot(index_dir, manifest, pdf_dir)
    assert snapshot["available"] is True
    assert snapshot["manifest_documents"] == 1
    assert snapshot["missing_pdfs"] == 0
