"""Offline tests for the local API backend (real_datasheet_qa/web_app.py)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from real_datasheet_qa import web_app  # noqa: E402
from shared.config import Settings  # noqa: E402
from shared.llm import is_loopback_url  # noqa: E402
from shared.trace import read_trace  # noqa: E402

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError:  # optional web extra not installed
    TestClient = None  # type: ignore[assignment,misc]

pytestmark = pytest.mark.skipif(
    not web_app.HAS_WEB_DEPS or TestClient is None,
    reason="web extras not installed (requirements-web.txt)",
)

PAGE_TEXT = "STM32WB datasheet\nESR\nEquivalent series resistance\n-\n-\n-\n100\nΩ\nend"
QUOTE = "ESR\nEquivalent series resistance\n-\n-\n-\n100\nΩ"


def make_settings(**overrides) -> Settings:
    values = {
        "base_url": "http://127.0.0.1:3424/v1",
        "api_key": "test-secret-key",
        "model": "test/model-a",
        "timeout_s": 30.0,
        "input_price_per_1m": 0.15,
        "output_price_per_1m": 0.6,
    }
    values.update(overrides)
    return Settings(**values)


def make_result(**overrides) -> dict:
    result = {
        "question": "STM32WB ESR 最大允许值？",
        "model": "test/model-a",
        "hits": [
            {
                "chunk_id": "c1",
                "doc": "STM32WB.pdf",
                "page": 119,
                "score": 1.25,
                "citation": "STM32WB.pdf p.119",
            }
        ],
        "citations": [
            {
                "source_id": "S1",
                "doc": "STM32WB.pdf",
                "page": 119,
                "quote": QUOTE,
            }
        ],
        "rejected_citations": [],
        "missing": [],
        "errors": [],
        "answer": "最大允许值是 100 Ω。",
        "sufficient": True,
        "refused": False,
        "parse_error": False,
        "retrieval_ms": 1.2,
        "llm_ms": 100.0,
        "latency_ms": 101.2,
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "cost_usd": 0.0,
        "raw_answer": '{"sufficient": true}',
    }
    result.update(overrides)
    return result


class FakeConfig:
    """In-memory stand-in for load_settings + update_env_file."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or make_settings()
        self.updates: list[dict[str, str]] = []

    def load(self, override: bool = False) -> Settings:
        return self.settings

    def update(self, updates: dict[str, str]) -> None:
        self.updates.append(dict(updates))
        mapping = {
            "LLM_BASE_URL": "base_url",
            "LLM_MODEL": "model",
            "LLM_API_KEY": "api_key",
            "LLM_INPUT_PRICE_PER_1M": "input_price_per_1m",
            "LLM_OUTPUT_PRICE_PER_1M": "output_price_per_1m",
            "LLM_TIMEOUT_SECONDS": "timeout_s",
        }
        changes = {}
        for env_key, field in mapping.items():
            if env_key in updates:
                value = updates[env_key]
                changes[field] = value if field in ("base_url", "model", "api_key") else float(value)
        self.settings = replace(self.settings, **changes)


def make_service(tmp_path: Path, config: FakeConfig | None = None, **kwargs) -> web_app.WebService:
    config = config or FakeConfig()
    defaults = {
        "settings_loader": config.load,
        "env_updater": config.update,
        "gateway_probe": lambda updates: "连接成功：HTTP 200，1 个模型",
        "history_dir": tmp_path / "history",
        "trace_path": tmp_path / "qa_trace.jsonl",
        "page_lookup": lambda doc, page: PAGE_TEXT,
    }
    defaults.update(kwargs)
    return web_app.WebService(**defaults)


def fake_runner(phases: list[tuple[str, str]] | None = None, result: dict | None = None):
    phases = phases or [("retrieve", "检索 top-5 片段"), ("generate", "生成"), ("verify", "校验")]

    def run(question, on_phase=None):
        for phase, detail in phases:
            if on_phase:
                on_phase(phase, detail)
        return result if result is not None else make_result(question=question)

    return run


# --------------------------------------------------------------- pure helpers


def test_parse_enhance_payload_accepts_json_and_extracts_fences():
    parsed = web_app.parse_enhance_payload(
        '{"enhanced": "STM32WB 的 HSE ESR 最大允许值是多少？", "notes": ["补充了对象"]}',
        "STM32WB ESR 多少",
    )
    assert parsed["enhanced"].startswith("STM32WB")
    assert parsed["notes"] == ["补充了对象"]

    parsed2 = web_app.parse_enhance_payload(
        '这是结果：{"enhanced": "改写后的问题", "notes": []}', "原问题"
    )
    assert parsed2["enhanced"] == "改写后的问题"
    assert parsed2["notes"]  # falls back to a generic note when changed


def test_parse_enhance_payload_plain_text_and_invalid():
    assert web_app.parse_enhance_payload("  plain rewrite  ", "orig")["enhanced"] == "plain rewrite"
    with pytest.raises(ValueError):
        web_app.parse_enhance_payload("", "orig")
    with pytest.raises(ValueError):
        web_app.parse_enhance_payload('{"notes": ["x"]}', "orig")


def test_enhance_prompt_uses_json_mode_and_never_answers():
    calls = []

    class FakeClient:
        settings = SimpleNamespace(model="test/model-a")

        def chat(self, messages, **kwargs):
            calls.append((messages, kwargs))
            return SimpleNamespace(
                content='{"enhanced": "STM32WB 的 HSE ESR 最大允许值是多少 Ω？", "notes": ["补充单位"]}'
            )

    out = web_app.enhance_prompt("STM32WB ESR 多少", FakeClient())
    assert out["enhanced"].endswith("Ω？")
    assert out["notes"] == ["补充单位"]
    assert out["model"] == "test/model-a"
    messages, kwargs = calls[0]
    assert messages[0]["role"] == "system"
    assert "不要回答问题" in messages[0]["content"]
    assert kwargs["response_format"] == {"type": "json_object"}


def test_public_settings_never_leaks_api_key():
    payload = web_app.public_settings(make_settings(api_key="super-secret"))
    assert payload["api_key_set"] is True
    assert "super-secret" not in json.dumps(payload, ensure_ascii=False)
    assert "api_key" not in payload
    missing = web_app.public_settings(None)
    assert missing["config_ok"] is False and missing["api_key_set"] is False


def test_validate_settings_update_keeps_blank_key_and_reports_errors():
    updates, errors = web_app.validate_settings_update(
        {
            "base_url": "http://127.0.0.1:3424/v1",
            "model": "group/new",
            "api_key": "",
            "input_price": "0.2",
            "output_price": "0.8",
            "timeout_s": "45",
        },
        current_api_key="existing-key",
    )
    assert errors == {}
    assert "LLM_API_KEY" not in updates
    assert updates["LLM_MODEL"] == "group/new"
    assert updates["LLM_TIMEOUT_SECONDS"] == "45"

    bad_updates, bad_errors = web_app.validate_settings_update(
        {
            "base_url": "ftp://bad",
            "model": "",
            "api_key": "",
            "input_price": "-1",
            "output_price": "x",
            "timeout_s": "0",
        },
        current_api_key="",
    )
    assert bad_updates is None
    assert set(bad_errors) == {
        "base_url",
        "model",
        "api_key",
        "input_price",
        "output_price",
        "timeout_s",
    }


def test_public_result_covers_all_five_states():
    base = make_result()
    answered = web_app.public_result("q", base)
    assert answered["state"] == "answered"
    assert answered["state_tone"] == "success"
    assert "最大允许值" in answered["display_answer"]
    assert "export_markdown" in answered

    no_hits = web_app.public_result("q", make_result(hits=[], citations=[], refused=True, sufficient=False))
    assert no_hits["state"] == "no_hits" and no_hits["state_tone"] == "warning"

    insufficient = web_app.public_result("q", make_result(citations=[], refused=True, sufficient=False))
    assert insufficient["state"] == "insufficient"

    rejected = web_app.public_result(
        "q",
        make_result(
            citations=[],
            rejected_citations=[{"source_id": "S1", "quote": "bad", "reason": "not a substring"}],
            refused=True,
            sufficient=False,
        ),
    )
    assert rejected["state"] == "citations_rejected"

    parse_error = web_app.public_result(
        "q", make_result(parse_error=True, refused=False, citations=[], sufficient=False)
    )
    assert parse_error["state"] == "parse_error"
    assert "无法解析" in parse_error["display_answer"]


# --------------------------------------------------------------- service layer


def test_service_ask_enriches_and_persists_history(tmp_path):
    service = make_service(tmp_path, runner=fake_runner())
    result = service.ask("STM32WB ESR？")
    assert result["state"] == "answered"
    assert result["history_id"]
    assert result["saved_at"]
    assert "export_markdown" in result

    history_file = tmp_path / "history" / "history.json"
    assert history_file.is_file()
    raw = json.loads(history_file.read_text(encoding="utf-8"))
    assert raw["version"] == 1
    assert raw["items"][0]["question"] == "STM32WB ESR？"
    assert raw["items"][0]["result"]["answer"] == "最大允许值是 100 Ω。"

    items = service.history_items()
    assert len(items) == 1 and items[0]["result"]["state"] == "answered"
    assert service.delete_history(items[0]["id"]) is True
    assert service.history_items() == []
    service.history.add("q", make_result())
    service.clear_history()
    assert service.history_items() == []


def test_service_ask_rejects_empty_and_oversized_question(tmp_path):
    service = make_service(tmp_path, runner=fake_runner())
    with pytest.raises(ValueError):
        service.ask("   ")
    with pytest.raises(ValueError):
        service.ask("x" * (web_app.MAX_QUESTION_CHARS + 1))


def test_service_failed_ask_is_not_recorded(tmp_path):
    def boom(question, on_phase=None):
        raise RuntimeError("网关不可用")

    service = make_service(tmp_path, runner=boom)
    with pytest.raises(RuntimeError):
        service.ask("q")
    assert service.history_items() == []


def test_service_enhance_and_validation(tmp_path):
    seen = []

    def enhancer(text):
        seen.append(text)
        return {"original": text, "enhanced": text + " ？", "notes": ["n"], "model": "m", "latency_ms": 1.0}

    service = make_service(tmp_path, enhancer=enhancer)
    out = service.enhance("  ESP32 主频 ")
    assert seen == ["ESP32 主频"]
    assert out["enhanced"].endswith("？")
    with pytest.raises(ValueError):
        service.enhance("  ")
    with pytest.raises(ValueError):
        service.enhance("x" * (web_app.MAX_DRAFT_CHARS + 1))


def test_service_settings_save_and_probe(tmp_path):
    config = FakeConfig()
    probed: list[dict] = []

    def probe(updates):
        probed.append(dict(updates))
        return "连接成功：HTTP 200，2 个模型，已包含 group/new"

    service = make_service(tmp_path, config=config, gateway_probe=probe)
    current = service.settings()
    assert current["config_ok"] is True and current["model"] == "test/model-a"
    assert current["api_key_set"] is True
    assert "test-secret-key" not in json.dumps(current, ensure_ascii=False)

    saved = service.save_settings(
        {
            "base_url": "http://127.0.0.1:3424/v1",
            "model": "group/new",
            "api_key": "",
            "input_price": "0.2",
            "output_price": "0.8",
            "timeout_s": "45",
        }
    )
    assert saved["ok"] is True
    assert saved["settings"]["model"] == "group/new"
    assert saved["settings"]["timeout_s"] == "45"
    assert saved["settings"]["api_key_set"] is True
    assert config.settings.api_key == "test-secret-key"  # blank key keeps existing
    assert "test-secret-key" not in json.dumps(config.updates, ensure_ascii=False)

    valid = service.save_settings(
        {
            "base_url": "not-a-url",
            "model": "",
            "api_key": "new-key",
            "input_price": "0",
            "output_price": "0",
            "timeout_s": "30",
        }
    )
    assert valid["ok"] is False
    assert "base_url" in valid["errors"]

    tested = service.test_settings({"base_url": "http://127.0.0.1:3424/v1", "model": "group/new"})
    assert tested["ok"] is True
    assert probed and probed[-1]["LLM_API_KEY"] == "test-secret-key"
    assert "test-secret-key" not in json.dumps(tested, ensure_ascii=False)


def test_page_context_locates_quote_and_falls_back(tmp_path):
    service = make_service(tmp_path)
    page = service.page_context("STM32WB.pdf", 119, QUOTE)
    assert page["found"] is True
    assert "100" in page["match"]
    context = page["before"] + page["match"] + page["after"]
    assert "Equivalent series resistance" in context

    whole = service.page_context("STM32WB.pdf", 119, "")
    assert whole["found"] is False
    assert "STM32WB datasheet" in whole["after"]

    with pytest.raises(KeyError):
        make_service(tmp_path, page_lookup=lambda doc, page: "").page_context("x.pdf", 1)


def test_eval_overview_reads_committed_summaries(tmp_path):
    overview = make_service(tmp_path).eval_overview()
    assert len(overview["history"]) >= 5
    current = overview["current"]
    assert "answer_accuracy" in current["all"]
    assert current["by_type"]


# ------------------------------------------------------------------- HTTP API

TEST_BASE_URL = "http://127.0.0.1:8765"


def make_client(app) -> TestClient:
    return TestClient(app, base_url=TEST_BASE_URL)


@pytest.fixture()
def client(tmp_path):
    service = make_service(
        tmp_path,
        runner=fake_runner(),
        enhancer=lambda text: {
            "original": text,
            "enhanced": text + "（优化）",
            "notes": ["改写"],
            "model": "test/model-a",
        },
    )
    app = web_app.create_app(service)
    return make_client(app)


def test_web_ui_removed_but_api_still_served(client):
    assert client.get("/").status_code == 404
    assert client.get("/static/app.js").status_code == 404
    assert client.get("/static/styles.css").status_code == 404
    meta = client.get("/api/meta")
    assert meta.status_code == 200 and meta.json()["app"] == "芯典"
    assert meta.headers["x-frame-options"] == "DENY"
    assert meta.headers["x-content-type-options"] == "nosniff"
    assert meta.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert meta.headers["cache-control"] == "no-store"


def test_meta_settings_and_no_secret_leak(client, tmp_path):
    meta = client.get("/api/meta").json()
    assert meta["app"] == "芯典"
    assert len(meta["examples"]) == 4
    assert meta["states"]["answered"]["label"] == "已回答"
    settings = client.get("/api/settings")
    assert settings.status_code == 200
    assert "test-secret-key" not in settings.text
    assert settings.json()["api_key_set"] is True


def test_ask_streams_phases_and_result_and_records_history(client):
    with client.stream("POST", "/api/ask", json={"question": "STM32WB ESR？"}) as response:
        assert response.status_code == 200
        events = []
        for line in response.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))
    types = [e["type"] for e in events]
    assert "phase" in types and types[-1] == "result"
    phases = [e["phase"] for e in events if e["type"] == "phase"]
    assert phases[:3] == ["retrieve", "generate", "verify"]
    result = events[-1]["result"]
    assert result["state"] == "answered"
    assert result["history_id"]

    history = client.get("/api/history").json()["items"]
    assert len(history) == 1 and history[0]["question"] == "STM32WB ESR？"
    item_id = history[0]["id"]
    assert client.delete(f"/api/history/{item_id}").status_code == 200
    assert client.get("/api/history").json()["items"] == []


def test_ask_streams_error_event(tmp_path):
    def boom(question, on_phase=None):
        raise RuntimeError("连接超时：gateway timeout")

    client = make_client(web_app.create_app(make_service(tmp_path, runner=boom)))
    with client.stream("POST", "/api/ask", json={"question": "q"}) as response:
        events = [json.loads(line[5:].strip()) for line in response.iter_lines() if line.startswith("data:")]
    assert events[-1]["type"] == "error"
    assert "超时" in events[-1]["message"]


def test_ask_rejects_empty_question(client):
    assert client.post("/api/ask", json={"question": "   "}).status_code == 422
    assert client.post("/api/ask", json={"question": ""}).status_code == 422


def test_enhance_endpoint_and_errors(tmp_path):
    service = make_service(tmp_path, enhancer=lambda text: {"original": text, "enhanced": text + "（优化）", "notes": ["改写"], "model": "m"})
    client = make_client(web_app.create_app(service))
    res = client.post("/api/enhance", json={"draft": "ESP32 主频多少"})
    assert res.status_code == 200
    assert res.json()["enhanced"].endswith("（优化）")

    def failing(_):
        raise RuntimeError("网关 429 rate limit")

    client2 = make_client(web_app.create_app(make_service(tmp_path, enhancer=failing)))
    res2 = client2.post("/api/enhance", json={"draft": "q"})
    assert res2.status_code == 502
    assert "限流" in res2.json()["detail"]


def test_origin_check_rejects_cross_site_writes(client):
    res = client.put(
        "/api/settings",
        json={"base_url": "http://127.0.0.1:3424/v1", "model": "m", "api_key": "k"},
        headers={"Origin": "http://evil.example"},
    )
    assert res.status_code == 403
    same = client.post(
        "/api/enhance",
        json={"draft": "q"},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert same.status_code == 200


def test_settings_put_test_and_page_endpoints(tmp_path):
    config = FakeConfig()
    service = make_service(tmp_path, config=config, gateway_probe=lambda u: "连接失败：HTTP 500")
    client = make_client(web_app.create_app(service))
    bad = client.put(
        "/api/settings",
        json={"base_url": "ftp://x", "model": "", "api_key": "", "input_price": "0", "output_price": "0", "timeout_s": "30"},
    )
    assert bad.status_code == 200
    assert bad.json()["ok"] is False and "base_url" in bad.json()["errors"]

    ok = client.put(
        "/api/settings",
        json={"base_url": "http://127.0.0.1:3424/v1", "model": "group/new", "api_key": "", "input_price": "0", "output_price": "0", "timeout_s": "30"},
    )
    assert ok.json()["ok"] is True
    assert ok.json()["settings"]["model"] == "group/new"

    tested = client.post(
        "/api/settings/test",
        json={"base_url": "http://127.0.0.1:3424/v1", "model": "group/new", "api_key": "", "input_price": "0", "output_price": "0", "timeout_s": "30"},
    ).json()
    assert tested == {"ok": False, "message": "连接失败：HTTP 500"}

    page = client.get("/api/page", params={"doc": "STM32WB.pdf", "page": 119, "quote": QUOTE})
    assert page.status_code == 200 and page.json()["found"] is True


def test_is_loopback_url_only_matches_local_hosts():
    assert is_loopback_url("http://127.0.0.1:3424/v1/chat/completions")
    assert is_loopback_url("http://localhost:8000/v1")
    assert is_loopback_url("http://[::1]:3424/v1")
    assert not is_loopback_url("https://api.example.com/v1/chat/completions")
    assert not is_loopback_url("http://127.0.0.1.evil.example/v1")


# ------------------------------------------------- P0 lifecycle / trace tests


def test_ask_sse_events_carry_turn_id_and_monotonic_seq(client):
    with client.stream("POST", "/api/ask", json={"question": "STM32WB ESR？"}) as response:
        events = [json.loads(line[5:].strip()) for line in response.iter_lines() if line.startswith("data:")]
    assert events and all("turn_id" in e and "seq" in e for e in events)
    assert len({e["turn_id"] for e in events}) == 1
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


def test_answer_question_checks_cancel_event_at_boundaries():
    import threading

    from real_datasheet_qa.ask import QuestionCancelled, answer_question
    from shared.llm import LLMResult

    class BoomRetriever:
        def retrieve(self, *args, **kwargs):
            raise AssertionError("retrieval must not start after cancel")

    cancel = threading.Event()
    cancel.set()
    with pytest.raises(QuestionCancelled):
        answer_question("q", BoomRetriever(), None, cancel_event=cancel)

    class TinyRetriever:
        def retrieve(self, question, k=5):
            return [
                {
                    "chunk_id": "c1",
                    "doc": "a.pdf",
                    "page": 1,
                    "score": 1.0,
                    "text": "hello world",
                    "citation": "a.pdf p.1",
                }
            ]

    class CancellingClient:
        settings = SimpleNamespace(model="test/model")

        def chat(self, *args, **kwargs):
            cancel.set()
            return LLMResult(
                content='{"sufficient": true, "answer": "x", "citations": []}',
                prompt_tokens=1,
                completion_tokens=1,
                cost_usd=0.0,
                latency_ms=1.0,
            )

    cancel.clear()
    with pytest.raises(QuestionCancelled):
        answer_question("q", TinyRetriever(), CancellingClient(), cancel_event=cancel)


def test_service_cancel_event_skips_history_and_traces_cancelled(tmp_path):
    import threading

    from real_datasheet_qa.ask import QuestionCancelled

    cancel = threading.Event()
    seen = []

    def runner(question, on_phase=None):
        on_phase("retrieve", "检索")
        seen.append("retrieve")
        cancel.set()
        on_phase("generate", "生成")
        seen.append("generate")
        return make_result()

    service = make_service(tmp_path, runner=runner)
    with pytest.raises(QuestionCancelled):
        service.ask("q", cancel_event=cancel)
    assert seen == ["retrieve"]
    assert service.history_items() == []
    rows = read_trace(service.trace_path)
    assert rows[0]["step"] == "qa_start"
    assert any(row["step"] == "qa_end" and row["outcome"] == "cancelled" for row in rows)


def test_cancel_endpoint_marks_active_turn(tmp_path):
    service = make_service(tmp_path)
    turn_id, cancel_event = service.begin_turn()
    test_client = make_client(web_app.create_app(service))
    res = test_client.post(f"/api/ask/{turn_id}/cancel")
    assert res.status_code == 200
    assert res.json() == {"ok": True, "cancelled": True}
    assert cancel_event.is_set()
    assert test_client.post("/api/ask/unknown/cancel").json()["cancelled"] is False
    service.end_turn(turn_id)
    assert test_client.post(f"/api/ask/{turn_id}/cancel").json()["cancelled"] is False
    evil = test_client.post(f"/api/ask/{turn_id}/cancel", headers={"Origin": "http://evil.example"})
    assert evil.status_code == 403


def test_each_question_writes_structured_trace(tmp_path):
    service = make_service(tmp_path, runner=fake_runner())
    service.ask("trace me", turn_id="turn-abc")
    rows = read_trace(service.trace_path)
    assert rows[0]["step"] == "qa_start" and rows[0]["request_id"] == "turn-abc"
    assert sum(1 for row in rows if row["step"] == "qa_phase") >= 3
    end = rows[-1]
    assert end["step"] == "qa_end" and end["request_id"] == "turn-abc"
    assert end["outcome"] == "result" and end["state"] == "answered"
    assert end["prompt_tokens"] == 10 and end["completion_tokens"] == 5
    assert "question" not in end


def test_retriever_refreshes_when_index_meta_changes(tmp_path, monkeypatch):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    meta = index_dir / "index_meta.json"
    meta.write_text('{"built_at": "1"}', encoding="utf-8")
    created = []

    class FakeRetriever:
        def __init__(self, path):
            self.path = path
            created.append(self)

    monkeypatch.setattr(web_app, "DatasheetRetriever", FakeRetriever)
    service = make_service(tmp_path, index_path=index_dir)
    first = service._get_retriever()
    assert service._get_retriever() is first
    meta.write_text('{"built_at": "2", "extra": true}', encoding="utf-8")
    refreshed = service._get_retriever()
    assert refreshed is not first and len(created) == 2


def test_meta_includes_knowledge_base_snapshot(tmp_path):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "index_meta.json").write_text(
        json.dumps(
            {
                "documents": 2,
                "pages": 20,
                "chunks": 40,
                "built_at_utc": "2026-12-20T04:42:04+00:00",
                "vocab_size": 100,
                "chunk_chars_mean": 55.55,
            }
        ),
        encoding="utf-8",
    )
    (index_dir / "bm25.json").write_text("{}", encoding="utf-8")
    service = make_service(tmp_path, index_path=index_dir)
    kb = service.meta()["knowledge_base"]
    assert kb["available"] is True
    assert kb["documents"] == 2 and kb["pages"] == 20 and kb["chunks"] == 40
    assert kb["built_at"] == "2026-12-20T04:42:04+00:00"
    assert kb["chunk_chars_mean"] == 55.5
    assert str(index_dir) not in json.dumps(kb, ensure_ascii=False)
    assert isinstance(kb.get("check"), dict) and kb["check"]["checks"]


def test_web_client_uses_configured_retry_policy(tmp_path):
    captured = {}
    config = FakeConfig(make_settings(web_max_retries=4))

    def factory(settings):
        captured["settings"] = settings
        return settings

    service = make_service(tmp_path, config=config, client_factory=factory)
    assert service._get_client() is captured["settings"]
    assert captured["settings"].max_retries == 4


# --------------------------------------------------------- P1/P2 limits/history


def test_ask_concurrency_limit_returns_busy(tmp_path):
    import threading

    started = threading.Event()
    release = threading.Event()

    def runner(question, on_phase=None):
        started.set()
        release.wait(timeout=5)
        return make_result(question=question)

    config = FakeConfig(make_settings(web_max_concurrent_asks=1))
    service = make_service(tmp_path, config=config, runner=runner)
    box = {}
    thread = threading.Thread(target=lambda: box.setdefault("first", service.ask("first")))
    thread.start()
    assert started.wait(timeout=5)
    with pytest.raises(web_app.AskBusy):
        service.ask("second")
    release.set()
    thread.join(timeout=5)
    assert box["first"]["question"] == "first"
    assert service.ask("third")["question"] == "third"


def test_ask_deadline_stops_turn_and_skips_history(tmp_path):
    import time

    from real_datasheet_qa.ask import QuestionDeadlineExceeded

    def runner(question, on_phase=None):
        on_phase("retrieve", "检索")
        time.sleep(0.15)
        on_phase("generate", "生成")
        return make_result()

    config = FakeConfig(make_settings(web_ask_deadline_s=0.05))
    service = make_service(tmp_path, config=config, runner=runner)
    with pytest.raises(QuestionDeadlineExceeded):
        service.ask("slow question")
    assert service.history_items() == []
    rows = read_trace(service.trace_path)
    assert any(row["step"] == "qa_end" and row["outcome"] == "timeout" for row in rows)


def test_history_patch_rename_pin_and_order(tmp_path):
    service = make_service(tmp_path, runner=fake_runner())
    service.ask("first question")
    second = service.ask("second question")
    test_client = make_client(web_app.create_app(service))
    rid = second["history_id"]

    res = test_client.patch(f"/api/history/{rid}", json={"title": "重要结论", "pinned": True})
    assert res.status_code == 200
    item = res.json()["item"]
    assert item["title"] == "重要结论" and item["pinned"] is True
    assert item["result"]["history_id"] == rid and item["result"]["saved_at"]
    items = test_client.get("/api/history").json()["items"]
    assert items[0]["id"] == rid and items[0]["title"] == "重要结论"
    assert items[0]["result"]["history_id"] == rid

    cleared = test_client.patch(f"/api/history/{rid}", json={"title": "", "pinned": False})
    assert cleared.json()["item"]["title"] == "" and cleared.json()["item"]["pinned"] is False
    assert test_client.patch("/api/history/missing", json={"pinned": True}).status_code == 404
    assert test_client.patch(f"/api/history/{rid}", json={}).status_code == 422
    evil = test_client.patch(
        f"/api/history/{rid}", json={"pinned": True}, headers={"Origin": "http://evil.example"}
    )
    assert evil.status_code == 403


def test_history_pinned_entry_survives_limit_eviction(tmp_path):
    store = web_app.HistoryStore(tmp_path / "history", limit=2)
    service = make_service(tmp_path, runner=fake_runner(), history_store=store)
    first = service.ask("first")
    service.ask("second")
    store.update(first["history_id"], {"pinned": True})
    service.ask("third")
    questions = [item["question"] for item in service.history_items()]
    assert len(questions) == 2 and "first" in questions and "third" in questions


def test_answer_question_propagates_cancel_signal_from_callback():
    from real_datasheet_qa.ask import QuestionCancelled, answer_question

    class NoRetrieve:
        def retrieve(self, *args, **kwargs):
            raise AssertionError("retrieval must not run after callback cancel")

    seen = []

    def on_phase(phase, detail):
        seen.append(phase)
        raise QuestionCancelled("cancelled from callback")

    with pytest.raises(QuestionCancelled):
        answer_question("q", NoRetrieve(), None, on_phase=on_phase)
    assert seen == ["retrieve"]


def test_meta_survives_damaged_index_files(tmp_path):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "index_meta.json").write_text(
        json.dumps({"documents": 1, "pages": 1, "chunks": 1, "built_at_utc": "2026-12-20T04:42:04+00:00"}),
        encoding="utf-8",
    )
    (index_dir / "bm25.json").write_text("{}", encoding="utf-8")
    (index_dir / "pages.jsonl").write_bytes(b"\xff\xfe not utf8")
    (index_dir / "chunks.jsonl").write_bytes(b"\xff\xfe not utf8")
    service = make_service(tmp_path, index_path=index_dir)
    meta = service.meta()
    check = meta["knowledge_base"]["check"]
    assert check["ok"] is False
    statuses = {item["name"]: item["status"] for item in check["checks"]}
    assert statuses["row_counts"] == "fail"


def test_saved_settings_override_process_env_on_later_reads(tmp_path):
    env_old = make_settings(model="env/old")
    file_state = {"settings": make_settings()}
    captured: list = []

    def loader(override: bool = False):
        return file_state["settings"] if override else env_old

    def updater(updates):
        current = file_state["settings"]
        changes = {}
        if "LLM_BASE_URL" in updates:
            changes["base_url"] = updates["LLM_BASE_URL"]
        if "LLM_MODEL" in updates:
            changes["model"] = updates["LLM_MODEL"]
        if "LLM_API_KEY" in updates:
            changes["api_key"] = updates["LLM_API_KEY"]
        file_state["settings"] = replace(current, **changes)

    service = make_service(
        tmp_path,
        settings_loader=loader,
        env_updater=updater,
        client_factory=lambda settings: (captured.append(settings), object())[1],
    )
    assert service.settings()["model"] == "env/old"
    saved = service.save_settings(
        {
            "base_url": env_old.base_url,
            "model": "group/saved",
            "api_key": "",
            "input_price": "0",
            "output_price": "0",
            "timeout_s": "30",
        }
    )
    assert saved["ok"] is True and saved["settings"]["model"] == "group/saved"
    assert service.settings()["model"] == "group/saved"
    service._get_client()
    assert captured and captured[-1].model == "group/saved"


def test_settings_origin_change_requires_new_api_key():
    base = {
        "base_url": "http://127.0.0.1:9999/v1",
        "model": "m",
        "api_key": "",
        "input_price": "0",
        "output_price": "0",
        "timeout_s": "30",
    }
    updates, errors = web_app.validate_settings_update(
        base, current_api_key="existing-key", current_base_url="http://127.0.0.1:3424/v1"
    )
    assert updates is None and "api_key" in errors
    same_origin = {**base, "base_url": "http://127.0.0.1:3424/v2"}
    updates2, errors2 = web_app.validate_settings_update(
        same_origin, current_api_key="existing-key", current_base_url="http://127.0.0.1:3424/v1"
    )
    assert errors2 == {} and "LLM_API_KEY" not in updates2
    with_key = {**base, "api_key": "new-key"}
    updates3, errors3 = web_app.validate_settings_update(
        with_key, current_api_key="existing-key", current_base_url="http://127.0.0.1:3424/v1"
    )
    assert errors3 == {} and updates3["LLM_API_KEY"] == "new-key"


def test_invalid_base_url_is_a_field_error_not_500(tmp_path):
    config = FakeConfig()
    service = make_service(tmp_path, config=config)
    for bad in ("http://[", "http://a b"):
        result = service.save_settings(
            {
                "base_url": bad,
                "model": "m",
                "api_key": "k",
                "input_price": "0",
                "output_price": "0",
                "timeout_s": "30",
            }
        )
        assert result["ok"] is False and "base_url" in result["errors"]
    client = make_client(web_app.create_app(service))
    res = client.put(
        "/api/settings",
        json={"base_url": "http://[", "model": "m", "api_key": "k"},
    )
    assert res.status_code == 200 and res.json()["ok"] is False


def test_host_allowlist_body_limit_and_security_headers(tmp_path, client):
    res = client.get("/api/meta")
    assert res.status_code == 200
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["content-security-policy"] == "frame-ancestors 'none'"

    app = web_app.create_app(make_service(tmp_path))
    evil = TestClient(app, base_url="http://evil.example:8765")
    assert evil.get("/api/meta").status_code == 403
    big = client.post(
        "/api/ask",
        content=b"{" + b" " * (web_app.MAX_REQUEST_BYTES + 10) + b"}",
        headers={"content-type": "application/json"},
    )
    assert big.status_code == 413


def test_meta_kb_check_is_cached_until_index_changes(tmp_path, monkeypatch):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    meta_file = index_dir / "index_meta.json"
    meta_file.write_text('{"built_at": "1", "documents": 1}', encoding="utf-8")
    calls: list[int] = []

    def fake_checks(*args, **kwargs):
        calls.append(1)
        return {"ok": True, "checked_at": "now", "deep": False, "checks": []}

    monkeypatch.setattr(web_app.kb_check, "run_checks", fake_checks)
    monkeypatch.setattr(web_app, "_configured_pdf_dir", lambda: "")
    service = make_service(tmp_path, index_path=index_dir)
    assert service.meta()["knowledge_base"]["check"]["ok"] is True
    assert service.meta()["knowledge_base"]["check"]["ok"] is True
    assert len(calls) == 1
    meta_file.write_text('{"built_at": "2", "documents": 2}', encoding="utf-8")
    service.meta()
    assert len(calls) == 2


def test_retriever_survives_transient_missing_index_meta(tmp_path, monkeypatch):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    meta = index_dir / "index_meta.json"
    meta.write_text('{"built_at": "1"}', encoding="utf-8")
    created: list = []

    class FakeRetriever:
        def __init__(self, path):
            self.path = path
            created.append(self)

    monkeypatch.setattr(web_app, "DatasheetRetriever", FakeRetriever)
    service = make_service(tmp_path, index_path=index_dir)
    first = service._get_retriever()
    meta.unlink()  # window between atomic swap renames
    assert service._get_retriever() is first
    meta.write_text('{"built_at": "2", "extra": true}', encoding="utf-8")
    refreshed = service._get_retriever()
    assert refreshed is not first and len(created) == 2
