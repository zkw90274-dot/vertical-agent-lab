"""Offline tests for the browser UI backend (real_datasheet_qa/web_app.py)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from real_datasheet_qa import web_app  # noqa: E402
from shared.config import Settings  # noqa: E402
from shared.llm import is_loopback_url  # noqa: E402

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
    return TestClient(app)


def test_static_index_and_assets(client):
    index = client.get("/")
    assert index.status_code == 200
    assert "问数据手册" in index.text
    js = client.get("/static/app.js")
    css = client.get("/static/styles.css")
    assert js.status_code == 200 and "submitQuestion" in js.text
    assert css.status_code == 200 and "--accent" in css.text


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

    client = TestClient(web_app.create_app(make_service(tmp_path, runner=boom)))
    with client.stream("POST", "/api/ask", json={"question": "q"}) as response:
        events = [json.loads(line[5:].strip()) for line in response.iter_lines() if line.startswith("data:")]
    assert events[-1]["type"] == "error"
    assert "超时" in events[-1]["message"]


def test_ask_rejects_empty_question(client):
    assert client.post("/api/ask", json={"question": "   "}).status_code == 422
    assert client.post("/api/ask", json={"question": ""}).status_code == 422


def test_enhance_endpoint_and_errors(tmp_path):
    service = make_service(tmp_path, enhancer=lambda text: {"original": text, "enhanced": text + "（优化）", "notes": ["改写"], "model": "m"})
    client = TestClient(web_app.create_app(service))
    res = client.post("/api/enhance", json={"draft": "ESP32 主频多少"})
    assert res.status_code == 200
    assert res.json()["enhanced"].endswith("（优化）")

    def failing(_):
        raise RuntimeError("网关 429 rate limit")

    client2 = TestClient(web_app.create_app(make_service(tmp_path, enhancer=failing)))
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
        headers={"Origin": "http://testserver"},
    )
    assert same.status_code == 200


def test_settings_put_test_and_page_endpoints(tmp_path):
    config = FakeConfig()
    service = make_service(tmp_path, config=config, gateway_probe=lambda u: "连接失败：HTTP 500")
    client = TestClient(web_app.create_app(service))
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
