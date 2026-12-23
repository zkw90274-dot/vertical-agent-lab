"""Offline tests for the Tern console (real_datasheet_qa/tern_app.py).

No Tern terminal or LLM call is needed: the views are built from the committed
evaluation summaries and fake result dicts, and the worker is driven by an
injected runner.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import tern_app  # noqa: E402

pytestmark = pytest.mark.skipif(
    not tern_app.HAS_TERN_SDK, reason="tern-sdk not installed (requirements-ui.txt)"
)


def view_json(nodes: list) -> str:
    return json.dumps([node.to_json() for node in nodes], ensure_ascii=False)


def find_nodes(node, kind: str) -> list:
    found = [node] if node.kind == kind else []
    for child in node.children:
        found.extend(find_nodes(child, kind))
    return found


def make_console(runner=None, snippets=None) -> tern_app.Console:
    return tern_app.Console(
        tern_app.load_overview(),
        tern_app.load_examples(),
        runner=runner,
        snippets=snippets or {},
    )


def sample_result(**overrides) -> dict:
    result = {
        "question": "TP4056 充电电流范围？",
        "model": "maas-api-antdigital/deepseek-v4.1-flash-1214",
        "hits": [
            {
                "chunk_id": "tp4056.pdf:11:0",
                "doc": "tp4056.pdf",
                "page": 11,
                "score": 9.25,
                "citation": "tp4056.pdf p.11",
            },
            {
                "chunk_id": "tp4056.pdf:1:0",
                "doc": "tp4056.pdf",
                "page": 1,
                "score": 10.97,
                "citation": "tp4056.pdf p.1",
            },
        ],
        "retrieval_ms": 0.2,
        "answer": "最大充电电流可达 **1000 mA**。",
        "sufficient": True,
        "refused": False,
        "parse_error": False,
        "citations": [
            {
                "source_id": "S5",
                "doc": "tp4056.pdf",
                "page": 11,
                "quote": "maximum charging current can reach 1000mA",
            }
        ],
        "rejected_citations": [
            {"source_id": "S2", "quote": "bogus quote", "reason": "quote not found on page"}
        ],
        "missing": ["minimum charge current"],
        "errors": [
            "rejected citation (S2): quote not found on page",
            "invalid_json: example",
        ],
        "prompt_tokens": 1562,
        "completion_tokens": 100,
        "cost_usd": 0.0004,
        "llm_ms": 3158.4,
        "latency_ms": 3159.0,
        "raw_answer": "",
    }
    result.update(overrides)
    return result


def key(name: str, text: str | None = None, **mods) -> SimpleNamespace:
    fields = {"name": name, "text": text, "ctrl": False, "alt": False, "shift": False, "meta": False}
    fields.update(mods)
    return SimpleNamespace(**fields)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


def test_overview_loads_committed_summaries():
    overview = tern_app.load_overview()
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
    overview = tern_app.load_overview(tmp_path)
    assert overview.history == []
    assert overview.current is None


def test_examples_one_per_type_from_question_bank():
    examples = tern_app.load_examples()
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
    assert tern_app.load_examples(tmp_path / "missing.jsonl") == []


def test_format_helpers():
    assert tern_app.pct(0.6888888888888889) == "68.9%"
    assert tern_app.pct(0.9789473684210527, 2) == "97.89%"
    assert tern_app.pct(None) == "—"
    assert tern_app.pct(True) == "—"
    assert tern_app.ratio(62, 90) == "62/90"
    assert tern_app.ratio(None, 3) == "—"
    assert tern_app.ratio(True, 3) == "—"
    assert tern_app.short_text("  a   b  ") == "a b"
    assert tern_app.short_text("x" * 50, limit=10) == "xxxxxxxxx…"


# ---------------------------------------------------------------------------
# Draft editing and key handling
# ---------------------------------------------------------------------------


def test_utf16_len_and_edit_keys():
    assert tern_app.utf16_len("A中😀") == 4
    assert tern_app.insert_text("ab", 1, "X") == ("aXb", 2)

    draft, cursor = tern_app.apply_edit_key("ab", 2, key("paste", "充电"))
    assert (draft, cursor) == ("ab充电", 4)
    draft, cursor = tern_app.apply_edit_key(draft, cursor, key("backspace"))
    assert (draft, cursor) == ("ab充", 3)
    draft, cursor = tern_app.apply_edit_key("abc", 1, key("delete"))
    assert (draft, cursor) == ("ac", 1)
    assert tern_app.apply_edit_key("abc", 1, key("left")) == ("abc", 0)
    assert tern_app.apply_edit_key("abc", 1, key("right")) == ("abc", 2)
    assert tern_app.apply_edit_key("abc", 2, key("home")) == ("abc", 0)
    assert tern_app.apply_edit_key("abc", 0, key("end")) == ("abc", 3)
    assert tern_app.apply_edit_key("abc", 1, key("u", ctrl=True)) == ("bc", 0)
    assert tern_app.apply_edit_key("abc", 1, key("x", text="X", ctrl=True)) == ("abc", 1)
    assert tern_app.apply_edit_key("abc", 1, key("中", text="中")) == ("a中bc", 2)


def test_handle_key_editing_tabs_and_quit():
    console = make_console(runner=lambda _q: sample_result())
    assert console.handle_key(key("a", "a")) is False
    assert console.handle_key(key("中", "中")) is False
    assert console.draft == "a中"
    assert console.cursor == 2
    assert console.handle_key(key("tab")) is False
    assert console.tab == "eval"
    assert console.handle_key(key("tab")) is False
    assert console.tab == "settings"
    assert console.handle_key(key("tab")) is False
    assert console.form.focus == "model"
    assert console.handle_key(key("backtab")) is False
    assert console.form.focus == "base_url"
    assert console.handle_key(key("escape")) is False
    assert console.tab == "ask"
    assert console.draft == "a中"  # switching tabs keeps the draft
    assert console.handle_key(key("escape")) is False
    assert console.draft == "" and console.cursor == 0
    assert console.handle_key(key("escape")) is False  # Esc never quits
    assert console.handle_key(key("c", ctrl=True)) is True
    assert console.handle_key(key("d", ctrl=True)) is True


def test_eval_tab_keys_return_to_ask():
    console = make_console(runner=lambda _q: sample_result())
    console.switch_tab("eval")
    assert console.handle_key(key("q")) is False
    assert console.tab == "ask"
    console.switch_tab("eval")
    assert console.handle_key(key("escape")) is False
    assert console.tab == "ask"


# ---------------------------------------------------------------------------
# Worker and state transitions
# ---------------------------------------------------------------------------


def test_submit_runs_worker_and_sets_result():
    console = make_console(runner=lambda q: sample_result(question=q))
    console.draft = "TP4056 充电电流范围？"
    console.cursor = len(console.draft)
    console.submit(console.draft)
    assert console.loading is True
    assert console.draft == "" and console.cursor == 0
    assert console._thread is not None
    console._thread.join(timeout=5)
    assert console.poll_worker() is True
    assert console.loading is False
    assert console.result is not None
    assert console.result["question"] == "TP4056 充电电流范围？"
    assert console.error is None
    assert console.elapsed_ms is not None
    assert console.poll_worker() is False


def test_submit_error_sets_error_state():
    def failing(_question: str) -> dict:
        raise RuntimeError("网关不可用")

    console = make_console(runner=failing)
    console.submit("TP4056")
    console._thread.join(timeout=5)
    assert console.poll_worker() is True
    assert console.loading is False
    assert console.result is None
    assert console.error == "网关不可用"
    text = view_json(console.view()["main"])
    assert "调用失败" in text and "重试" in text and "网关不可用" in text


def test_submit_ignores_blank_and_busy():
    calls: list[str] = []

    def runner(question: str) -> dict:
        calls.append(question)
        return sample_result(question=question)

    console = make_console(runner=runner)
    console.submit("   ")
    assert console._thread is None
    console.submit("first")
    console.submit("second")  # busy: ignored
    console._thread.join(timeout=5)
    console.poll_worker()
    assert calls == ["first"]


def test_escape_cancels_loading_and_ignores_late_result():
    import threading

    gate = threading.Event()

    def runner(question: str) -> dict:
        gate.wait(timeout=5)
        return sample_result(question=question)

    console = make_console(runner=runner)
    console.submit("TP4056")
    assert console.loading is True
    assert console.handle_key(key("escape")) is False
    assert console.loading is False and console.cancelled is True
    gate.set()
    console._thread.join(timeout=5)
    assert console.poll_worker() is False  # a late result is discarded
    assert console.result is None and console.error is None
    text = view_json(console.view()["main"])
    assert "已取消" in text and "TP4056" in text
    console.retry()
    console._thread.join(timeout=5)
    assert console.poll_worker() is True
    assert console.result is not None


def test_retry_resubmits_last_question():
    calls: list[str] = []

    def runner(question: str) -> dict:
        calls.append(question)
        if len(calls) == 1:
            raise RuntimeError("first fails")
        return sample_result(question=question)

    console = make_console(runner=runner)
    console.submit("TP4056")
    console._thread.join(timeout=5)
    console.poll_worker()
    assert console.error == "first fails"
    console.retry()
    console._thread.join(timeout=5)
    console.poll_worker()
    assert console.result is not None and console.error is None
    assert calls == ["TP4056", "TP4056"]


def test_ask_sync_and_plain_nodes():
    console = make_console(runner=lambda _q: sample_result())
    console.ask_sync("TP4056 充电电流范围？")
    assert console.result is not None and console.error is None
    plain = tern_app.tern_sdk.plain(console.result_plain_nodes())
    assert "1000 mA" in plain
    assert "maximum charging current can reach 1000mA" in plain
    assert "检索命中" in plain

    failing = make_console(runner=lambda _q: (_ for _ in ()).throw(RuntimeError("boom")))
    failing.ask_sync("q")
    assert "调用失败：boom" in tern_app.tern_sdk.plain(failing.result_plain_nodes())


def test_activate_suggestion_fills_composer_without_submitting():
    console = make_console(runner=lambda q: sample_result(question=q))
    qid, _qtype, question = console.examples[0]
    console._activate_suggestion(SimpleNamespace(item=qid))
    assert console.draft == question and console.cursor == len(question)
    assert console.loading is False and console.result is None
    assert console.handle_key(key("enter")) is False
    console._thread.join(timeout=5)
    console.poll_worker()
    assert console.result is not None
    assert console.result["question"] == question
    assert console.question == question


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def test_idle_view_has_composer_and_clickable_suggestions():
    console = make_console(runner=lambda _q: sample_result())
    main = console.view()["main"]
    text = view_json(main)
    assert "问数据手册" in text
    assert "示例问题 · 按 1–4 或点击填入" in text
    assert '"k": "input"' in text or '"k":"input"' in text
    assert "ask.input" in text
    assert '"act": "submit"' in text
    assert '"disabled": "先输入问题"' in text
    assert "ask-col" in text and "ask-stage" in text
    for _qid, _qtype, question in console.examples:
        assert question in text
    suggestions = find_nodes(main[0], "suggestions")[0]
    assert suggestions.props["variant"] == "cards"
    details = [item["detail"] for item in suggestions.props["items"]]
    assert details == ["单跳", "多跳", "表格 / 时序", "不可答"]  # internal question ids stay hidden
    assert "单跳" in text and "多跳" in text and "不可答" in text
    assert "评测" in text
    assert "Tern 控制台" not in text
    assert "68.9%" not in text  # evaluation stats live on the eval tab only


def test_composer_embedded_actions_submit_and_clear():
    console = make_console(runner=lambda _q: sample_result())
    composer = console._composer()
    assert composer.kind == "input"
    assert composer.props["clear"] is True
    assert composer.props["buttons"][0]["act"] == "submit"
    assert composer.props["buttons"][0]["disabled"] == "先输入问题"
    console.draft, console.cursor = "TP4056", 6
    assert "disabled" not in console._composer().props["buttons"][0]
    composer.handlers["action:submit"](SimpleNamespace())
    assert console.loading is True and console.draft == ""
    console._thread.join(timeout=5)
    console.poll_worker()
    console.draft, console.cursor = "abc", 3
    console._composer().handlers["action:clear"](SimpleNamespace())
    assert console.draft == "" and console.cursor == 0


def test_loading_view_shows_spinner_and_disables_submit():
    console = make_console(runner=lambda _q: sample_result())
    console.loading = True
    console.question = "TP4056"
    text = view_json(console.view()["main"])
    assert "正在检索并生成回答" in text
    assert "TP4056" in text  # the question stays visible while waiting
    assert "停止" in text
    assert "ask.loading.skeleton" in text
    assert '"busy": true' in text or '"busy":true' in text
    assert '"k":"spinner"' in text or '"k": "spinner"' in text
    assert "Running" not in text and "Failed" not in text


def test_loading_view_shows_elapsed_seconds_and_view_is_scrollable():
    console = make_console(runner=lambda _q: sample_result())
    assert console.loading_seconds() == 0
    console.loading = True
    console._started = time.perf_counter() - 2.2
    assert console.loading_seconds() == 2
    console.loading_seconds = lambda: 3  # type: ignore[method-assign]
    main = console.view()["main"]
    assert len(main) == 1 and main[0].kind == "scroll"
    assert "已等待 3 s" in view_json(main)


def test_result_view_contains_answer_citations_hits_and_trace():
    console = make_console(runner=lambda _q: sample_result())
    console.ask_sync("TP4056 充电电流范围？")
    text = view_json(console.view()["main"])
    assert "TP4056 充电电流范围？" in text  # the question stays paired with the answer
    assert "ask.question" in text
    assert "最大充电电流可达" in text
    assert "已回答" in text
    assert "通过校验的引用（1）" in text
    assert "maximum charging current can reach 1000mA" in text
    assert "被拒引用（1）" in text
    assert "错误与告警" in text and "invalid_json: example" in text
    assert "rejected citation (S2)" not in text  # shown in the rejected table instead
    assert "检索命中（top-2" in text
    assert "1 通过 / 1 被拒" in text
    assert "缺少证据" in text and "minimum charge current" in text
    assert "3159 ms" in text and "1662 tok" in text
    assert '"k": "section"' not in text  # controlled disclosure replaces native sections
    assert "ask.rejected.toggle" in text and "ask.diagnostics.toggle" in text
    assert "quote not found on page" not in text  # collapsed by default
    console.toggle_details()
    expanded = view_json(console.view()["main"])
    assert "quote not found on page" in expanded
    assert "ask.trace" in expanded
    assert "1 通过 / 1 被拒" in expanded
    console.toggle_details()
    assert "quote not found on page" not in view_json(console.view()["main"])


def test_keyboard_selects_example_and_toggles_details():
    console = make_console(runner=lambda _q: sample_result())
    qid, _qtype, question = console.examples[0]
    assert console.handle_key(key("1", "1")) is False
    assert console.draft == question and console.example_filled is True
    assert console.loading is False
    assert "已填入 · Enter 提问" in view_json(console.view()["main"])
    console.clear()
    assert console.example_filled is False
    console.ask_sync("TP4056")
    assert console.handle_key(key("d", "d")) is False
    assert console.show_rejected is True and console.show_diagnostics is True
    assert console.handle_key(key("d", "d")) is False
    assert console.show_rejected is False and console.show_diagnostics is False
    # while typing a draft, d and digits stay text input
    console.draft, console.cursor = "a", 1
    assert console.handle_key(key("d", "d")) is False
    assert console.draft == "ad"
    assert console.handle_key(key("1", "1")) is False
    assert console.draft == "ad1"


def test_refused_result_view():
    result = sample_result(
        answer="证据不足，无法回答。",
        sufficient=False,
        refused=True,
        citations=[],
        rejected_citations=[],
        errors=[],
        missing=["NE555 datasheet"],
    )
    console = make_console(runner=lambda _q: result)
    console.ask_sync("NE555?")
    text = view_json(console.view()["main"])
    assert "拒答" in text and "证据不足，无法回答。" in text
    assert "通过校验的引用" not in text
    assert "缺少证据" in text


def test_parse_error_result_view():
    result = sample_result(
        answer="证据不足：模型输出无法解析，已按拒答处理。",
        sufficient=False,
        refused=False,
        parse_error=True,
        citations=[],
        rejected_citations=[],
        errors=["invalid_json: bad"],
    )
    console = make_console(runner=lambda _q: result)
    console.ask_sync("q")
    text = view_json(console.view()["main"])
    assert "拒答（解析失败）" in text
    assert "解析失败 · 已拒答" in text
    console.toggle_diagnostics()
    assert "解析失败（按拒答）" in view_json(console.view()["main"])


def test_eval_view_contains_type_and_history_tables():
    console = make_console(runner=lambda _q: sample_result())
    console.switch_tab("eval")
    text = view_json(console.view()["main"])
    assert "68.9%" in text  # evaluation stats belong to the eval tab
    assert "当前默认分题型（H6 max_tokens 4096）" in text
    assert "多跳 multi_hop" in text
    assert "20.0%（4/20）" in text
    assert "实验历程" in text
    assert "原始基线" in text and "46.7%" in text
    assert "H3 实体路由" in text and "58.9%" in text
    assert "探索性" in text
    plain = tern_app.tern_sdk.plain(console.overview_plain_nodes())
    assert "68.9%" in plain and "原始基线" in plain


def test_stats_are_not_shown_on_ask_or_settings():
    console = make_console(runner=lambda _q: sample_result())
    assert "68.9%" not in view_json(console.view()["main"])
    console.switch_tab("settings")
    assert "68.9%" not in view_json(console.view()["main"])
    console.switch_tab("ask")
    assert "68.9%" not in view_json(console.view()["main"])


def test_views_reconcile_without_errors():
    from tern_sdk import reconcile

    console = make_console(runner=lambda _q: sample_result())
    views = [console.view()]
    console.loading = True
    console.question = "q"
    views.append(console.view())
    console.loading = False
    console.error = "boom"
    views.append(console.view())
    console.error = None
    console.ask_sync("TP4056")
    views.append(console.view())
    console.switch_tab("eval")
    views.append(console.view())
    for view in views:
        ops = reconcile.reconcile(None, view, "s1")
        assert ops


def test_enable_utf8_console_returns_restore():
    restore = tern_app.enable_utf8_console()
    assert callable(restore)
    restore()


# ---------------------------------------------------------------------------
# Settings tab
# ---------------------------------------------------------------------------


def settings_values(**overrides) -> dict[str, str]:
    values = {
        "base_url": "http://127.0.0.1:3424/v1",
        "model": "group/claude-chain",
        "api_key": "test-key",
        "input_price": "0",
        "output_price": "0",
        "timeout_s": "30",
    }
    values.update(overrides)
    return values


def test_settings_form_validation():
    form = tern_app.SettingsForm(settings_values())
    updates, error = form.validate()
    assert error is None and updates is not None
    assert updates["LLM_MODEL"] == "group/claude-chain"
    assert updates["LLM_TIMEOUT_SECONDS"] == "30"

    assert tern_app.SettingsForm(settings_values(base_url="gateway:3424")).validate()[1]
    assert tern_app.SettingsForm(settings_values(model="")).validate()[1]
    assert tern_app.SettingsForm(settings_values(api_key="  ")).validate()[1]
    assert tern_app.SettingsForm(settings_values(input_price="abc")).validate()[1]
    assert tern_app.SettingsForm(settings_values(output_price="-1")).validate()[1]
    assert tern_app.SettingsForm(settings_values(timeout_s="0")).validate()[1]
    assert tern_app.SettingsForm(settings_values(input_price="nan")).validate()[1]


def test_settings_form_key_editing_and_focus():
    form = tern_app.SettingsForm(settings_values())
    assert form.focus == "base_url"
    assert form.focus_from_id("settings.api_key") is True
    assert form.focus == "api_key"
    assert form.focus_from_id("ask.input") is False
    form.values["api_key"] = "abc"
    form.cursors["api_key"] = 3
    assert form.handle_key(key("x", "x")) is True
    assert form.values["api_key"] == "abcx" and form.cursors["api_key"] == 4
    assert form.handle_key(key("backspace")) is True
    assert form.values["api_key"] == "abc"
    assert form.cycle(1) == "timeout_s"
    assert form.cycle(-1) == "api_key"
    assert form.cycle(1) == "timeout_s" and form.cycle(1) == "input_price"
    assert form.cycle(1) == "output_price" and form.cycle(1) == "base_url"


def test_settings_save_applies_updates():
    saved: dict[str, str] = {}

    def saver(updates: dict[str, str]) -> str | None:
        saved.update(updates)
        return None

    console = tern_app.Console(
        tern_app.load_overview(),
        tern_app.load_examples(),
        runner=lambda _q: sample_result(),
        settings=settings_values(),
        save_settings=saver,
    )
    console.switch_tab("settings")
    assert console.focus_id() == "settings.base_url"
    console.handle_focus("settings.model")
    assert console.focus_id() == "settings.model"
    assert console.handle_key(key("tab")) is False
    assert console.form.focus == "api_key"
    # Edit base_url indirectly: return to it and append ""
    console.handle_focus("settings.base_url")
    console.handle_key(key("end"))
    assert console.settings_dirty is False
    console.handle_key(key("x", "x"))
    assert console.settings_dirty is True
    assert console.handle_key(key("enter")) is False
    assert saved["LLM_BASE_URL"] == "http://127.0.0.1:3424/v1x"
    assert console.save_error is False
    assert console.settings_dirty is False
    assert "已保存" in (console.save_message or "")
    assert console.take_dirty() is True
    assert console.take_dirty() is False

    console.form.values["base_url"] = "not a url"
    console.save_form()
    assert console.save_error is True
    assert console.settings_dirty is True
    assert "保存失败" in (console.save_message or "")
    assert console.form.focus == "base_url"
    assert "base_url" in console.form_errors
    settings_text = view_json(console.view()["main"])
    assert "未保存的更改" in settings_text
    assert "本地路由地址需以 http:// 或 https:// 开头" in settings_text


def test_settings_test_connection_worker():
    calls: list[dict[str, str]] = []

    def tester(updates: dict[str, str]) -> str:
        calls.append(updates)
        return "连接成功：HTTP 200，1 个模型，已包含 group/claude-chain"

    console = tern_app.Console(
        tern_app.load_overview(),
        tern_app.load_examples(),
        settings=settings_values(),
        test_connection=tester,
    )
    console.switch_tab("settings")
    console.test_form()
    assert console.testing is True
    assert console._test_thread is not None
    console._test_thread.join(timeout=5)
    assert console.poll_worker() is True
    assert console.testing is False
    assert console.test_error is False
    assert "连接成功" in (console.test_message or "")
    assert calls and calls[0]["LLM_MODEL"] == "group/claude-chain"

    def failing(_updates: dict[str, str]) -> str:
        raise RuntimeError("boom")

    console.test_connection = failing
    console.test_form()
    console._test_thread.join(timeout=5)
    assert console.poll_worker() is True
    assert console.test_error is True
    assert "测试失败" in (console.test_message or "")
    console.handle_key(key("t", ctrl=True))
    assert console.testing is True
    console._test_thread.join(timeout=5)
    console.poll_worker()
    assert console.test_error is True


def test_settings_dirty_escape_requires_confirmation():
    console = tern_app.Console(
        tern_app.load_overview(),
        tern_app.load_examples(),
        settings=settings_values(),
    )
    console.switch_tab("settings")
    console.form.values["model"] = "group/other"
    assert console.settings_dirty is True
    assert console.handle_key(key("escape")) is False
    assert console.tab == "settings" and console.settings_leave_confirm is True
    assert "确认离开？" in view_json(console.view()["main"])
    assert console.handle_key(key("escape")) is False
    assert console.tab == "ask"
    assert console.form.values["model"] == "group/other"  # draft is preserved
    console.switch_tab("settings")
    assert console.settings_dirty is True
    assert "未保存的更改" in view_json(console.view()["main"])


def test_settings_env_mapping_is_controlled_disclosure():
    console = tern_app.Console(
        tern_app.load_overview(),
        tern_app.load_examples(),
        settings=settings_values(),
    )
    console.switch_tab("settings")
    text = view_json(console.view()["main"])
    assert "settings.env.toggle" in text
    assert "settings.env.table" not in text
    console.toggle_env()
    expanded = view_json(console.view()["main"])
    assert "settings.env.table" in expanded and "LLM_BASE_URL" in expanded
    console.toggle_env()
    assert "settings.env.table" not in view_json(console.view()["main"])


def test_error_view_uses_code_and_recovery_actions():
    console = make_console(runner=lambda _q: (_ for _ in ()).throw(RuntimeError("boom")))
    console.ask_sync("TP4056")
    text = view_json(console.view()["main"])
    assert "调用失败" in text and "boom" in text
    assert "ask.error.code" in text
    assert "重试" in text and "打开配置" in text
    assert "Failed" not in text and "Running" not in text
    assert "ask-col" in text


def test_eval_history_marks_current_row():
    console = make_console(runner=lambda _q: sample_result())
    console.switch_tab("eval")
    text = view_json(console.view()["main"])
    assert '"selected": "hist4"' in text
    assert "eval-col" in text


def test_settings_view_and_reconcile():
    from tern_sdk import reconcile

    console = tern_app.Console(
        tern_app.load_overview(),
        tern_app.load_examples(),
        settings=settings_values(),
    )
    console.switch_tab("settings")
    view = console.view()
    text = view_json(view["main"])
    assert "本地路由地址" in text
    assert "group/claude-chain" in text
    assert '"secret": true' in text
    assert "测试连接" in text
    assert "模型连接" in text and "成本估算（可选）" in text
    assert "环境变量对照" in text
    assert "settings.reveal" not in text  # one reveal control, built into the input
    assert "未保存的更改" not in text
    assert "ctrl+t" in view_json(view["dock"])
    assert "切换字段" in view_json(view["dock"])
    assert reconcile.reconcile(None, view, "s1")
    console.toggle_reveal()
    console.key_revealed = False
    assert console.handle_action(SimpleNamespace(id="settings.api_key", act="reveal")) is True
    assert console.key_revealed is True
    assert console.handle_action(SimpleNamespace(id="ask.input", act="reveal")) is False


def test_probe_gateway_with_mock_transport():
    import httpx

    seen: dict[str, str] = {}

    def ok(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization", "")
        return httpx.Response(200, json={"data": [{"id": "group/claude-chain"}]})

    updates = settings_values()
    env_updates, error = tern_app.SettingsForm(updates).validate()
    assert error is None and env_updates is not None
    message = tern_app.probe_gateway(env_updates, transport=httpx.MockTransport(ok))
    assert "连接成功" in message and "group/claude-chain" in message
    assert seen["url"] == "http://127.0.0.1:3424/v1/models"
    assert seen["auth"] == "Bearer test-key"

    missing = tern_app.probe_gateway(
        {**env_updates, "LLM_MODEL": "missing"},
        transport=httpx.MockTransport(ok),
    )
    assert "未找到 missing" in missing

    unauthorized = tern_app.probe_gateway(
        env_updates,
        transport=httpx.MockTransport(lambda _request: httpx.Response(401, text="no")),
    )
    assert "HTTP 401" in unauthorized

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    failed = tern_app.probe_gateway(env_updates, transport=httpx.MockTransport(fail))
    assert "连接失败" in failed
