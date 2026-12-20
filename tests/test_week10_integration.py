"""Offline tests for Week 10 MCP integration and cost/latency ablation."""

import dataclasses
import importlib.util
import json
from pathlib import Path

import pytest

import week10.experiment as experiment_module
from shared.config import Settings
from shared.llm import LLMResult
from week10.experiment import (
    build_experiment_meta,
    main as experiment_main,
)
from week10.mcp_client import (
    CLIENT_CAPABILITIES_META_KEY,
    MCPError,
    MCPStdioClient,
    PROTOCOL_VERSION,
    PROTOCOL_VERSION_META_KEY,
    default_server_command,
    extract_tool_payload,
    request_meta,
)
from week10.pipeline import (
    CONFIGS,
    PipelineConfig,
    TaskResult,
    DatasheetPipeline,
    before_after_rows,
    evaluate,
    is_simple_question,
    load_questions,
    render_integration_md,
    run_ablation,
)

ROOT = Path(__file__).resolve().parents[1]


def make_hit():
    return {
        "doc_id": "tps54331_datasheet",
        "title": "TPS54331",
        "page": 1,
        "section": "Features",
        "citation": "[TPS54331 p.1 §Features]",
        "score": 0.9,
        "text": "Input voltage range 3.5-V to 28-V.",
    }


class FakeToolClient:
    def __init__(self, fail_times=0):
        self.fail_times = fail_times
        self.calls = 0

    def call_tool(self, name, arguments):
        self.calls += 1
        if self.calls <= self.fail_times:
            return {
                "ok": False,
                "error": {"code": "TEMPORARY", "message": "try again"},
            }
        return {"ok": True, "count": 1, "hits": [make_hit()]}


class FakeLLM:
    def __init__(self, content="3.5 V to 28 V", cost=0.001):
        self.content = content
        self.cost = cost
        self.models = []

    def chat(self, messages, model=None, temperature=0.2, **kwargs):
        self.models.append(model)
        return LLMResult(
            content=self.content,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=self.cost,
            latency_ms=5.0,
        )


def _changed_fields(a, b):
    return {
        field.name
        for field in dataclasses.fields(a)
        if field.name != "name"
        and getattr(a, field.name) != getattr(b, field.name)
    }


def _settings(prices=(0.0, 0.0), model="fallback-model"):
    return Settings(
        base_url="http://example.invalid/v1",
        api_key="test-key-not-real",
        model=model,
        input_price_per_1m=prices[0],
        output_price_per_1m=prices[1],
    )


def test_is_simple_question():
    assert is_simple_question("What is the input voltage?") is True
    assert (
        is_simple_question(
            "Compare the TPS54331 input voltage with the STM32F103 "
            "operating temperature."
        )
        is False
    )


def test_config_ladder_is_single_step():
    assert [config.name for config in CONFIGS] == [
        "baseline",
        "cache",
        "cache+route",
        "cache+route+context",
        "cache+route+context+budget-retry",
    ]
    diffs = [
        _changed_fields(CONFIGS[index], CONFIGS[index + 1])
        for index in range(len(CONFIGS) - 1)
    ]
    assert diffs == [
        {"use_cache"},
        {"route_small_model"},
        {"context_top_k", "context_char_limit"},
        {"max_budget_usd", "max_retries", "max_tool_calls"},
    ]


def test_cache_hit():
    config = PipelineConfig(name="cache", use_cache=True)
    tool = FakeToolClient()
    pipeline = DatasheetPipeline(tool, FakeLLM(), config)

    first = pipeline.run("q1", "What is the input voltage?", ["3.5"])
    second = pipeline.run("q2", "What is the input voltage?", ["3.5"])

    assert first.error is None
    assert second.cache_hit is True
    assert tool.calls == 1


def test_cache_hits_cold_then_hot_with_repeats():
    questions = [
        {
            "id": "q1",
            "question": "What is the input voltage?",
            "expected_keywords": ["3.5"],
        },
        {
            "id": "q2",
            "question": "What is the output current?",
            "expected_keywords": ["3.5"],
        },
    ]

    tool = FakeToolClient()
    pipeline = DatasheetPipeline(
        tool, FakeLLM(), PipelineConfig(name="cache", use_cache=True)
    )
    results = pipeline.run_batch(questions, repeats=2)

    assert len(results) == 4
    assert [result.repeat_index for result in results] == [0, 0, 1, 1]
    assert [result.cache_hit for result in results] == [
        False,
        False,
        True,
        True,
    ]
    assert tool.calls == 2
    metrics = evaluate(results)
    assert metrics["cache_hit_rate"] == 0.5
    assert (
        metrics["cache_hit_avg_tool_latency_ms"]
        <= metrics["cache_miss_avg_tool_latency_ms"]
    )
    assert metrics["cache_hit_avg_cost_usd"] == metrics["cache_miss_avg_cost_usd"]

    baseline_tool = FakeToolClient()
    baseline_pipeline = DatasheetPipeline(
        baseline_tool, FakeLLM(), PipelineConfig(name="baseline")
    )
    baseline_results = baseline_pipeline.run_batch(questions, repeats=2)
    assert baseline_tool.calls == 4
    assert evaluate(baseline_results)["cache_hit_rate"] == 0.0


def test_routing():
    config = PipelineConfig(
        name="route",
        route_small_model=True,
        router_model="small",
        answer_model="large",
    )
    llm = FakeLLM()
    pipeline = DatasheetPipeline(FakeToolClient(), llm, config)

    pipeline.run("s1", "What is the input voltage?", ["3.5"])
    pipeline.run(
        "s2",
        "Compare the TPS54331 input voltage with the STM32F103 "
        "operating temperature.",
        ["3.5"],
    )

    assert llm.models == ["small", "large"]


def test_routing_uses_both_models_on_question_set():
    questions = load_questions(ROOT / "week10" / "questions.jsonl")
    simple = [
        question for question in questions
        if is_simple_question(question["question"])
    ]
    assert len(questions) == 12
    assert len(simple) == 10

    config = PipelineConfig(
        name="route",
        route_small_model=True,
        router_model="small",
        answer_model="large",
    )
    llm = FakeLLM()
    pipeline = DatasheetPipeline(FakeToolClient(), llm, config)
    results = pipeline.run_batch(questions, repeats=1)
    metrics = evaluate(results)

    assert metrics["model_calls"] == {"small": 10, "large": 2}
    assert llm.models.count("large") == 2


def test_budget_cap():
    config = PipelineConfig(name="budget", max_budget_usd=0.001)
    pipeline = DatasheetPipeline(
        FakeToolClient(),
        FakeLLM(cost=0.002),
        config,
    )

    first = pipeline.run("q1", "What is the input voltage?", ["3.5"])
    second = pipeline.run("q2", "What is the input voltage?", ["3.5"])

    assert first.error is None
    assert second.error == "BUDGET_EXCEEDED"


def test_retry():
    config = PipelineConfig(
        name="retry",
        max_retries=2,
        max_tool_calls=2,
    )
    tool = FakeToolClient(fail_times=1)
    pipeline = DatasheetPipeline(tool, FakeLLM(), config)

    result = pipeline.run("q1", "What is the input voltage?", ["3.5"])

    assert result.error is None
    assert tool.calls == 2


def test_metrics():
    results = [
        TaskResult("q1", "q1", "3.5", True, 0.001, 10.0, 1.0, False, "m"),
        TaskResult("q2", "q2", "no", False, 0.003, 20.0, 2.0, True, "m"),
    ]

    metrics = evaluate(results)

    assert metrics["tasks"] == 2
    assert metrics["accuracy"] == 0.5
    assert metrics["avg_cost_usd"] == 0.002
    assert metrics["p95_latency_ms"] == 20.0
    assert metrics["avg_latency_ms"] == 15.0
    assert metrics["median_latency_ms"] == 15.0
    assert metrics["cache_hit_rate"] == 0.5


def test_metrics_median_and_bootstrap_ci_are_deterministic():
    results = [
        TaskResult("q1", "q1", "ok", True, 0.01, 10.0, 1.0, False, "m"),
        TaskResult("q2", "q2", "ok", True, 0.01, 30.0, 1.0, False, "m"),
        TaskResult("q3", "q3", "ok", True, 0.01, 20.0, 1.0, False, "m"),
    ]

    metrics = evaluate(results)
    low, high = metrics["latency_ci95_ms"]

    assert metrics["avg_latency_ms"] == 20.0
    assert metrics["median_latency_ms"] == 20.0
    assert low <= metrics["avg_latency_ms"] <= high
    assert metrics["required_n_for_20pct_latency"] >= 2
    assert evaluate(results)["latency_ci95_ms"] == metrics["latency_ci95_ms"]


def test_before_after_rows():
    baseline = [
        TaskResult("q1", "q1", "3.5", True, 0.002, 20.0, 2.0, False, "m")
    ]
    optimized = [
        TaskResult("q1", "q1", "3.5", True, 0.001, 10.0, 1.0, True, "m")
    ]

    rows = before_after_rows(baseline, optimized)

    assert rows[0]["question_id"] == "q1"
    assert rows[0]["repeat_index"] == 0
    assert rows[0]["phase"] == "cold"
    assert rows[0]["delta_cost_usd"] == -0.001
    assert rows[0]["delta_latency_ms"] == -10.0


def test_before_after_rows_pairs_repeats():
    baseline = [
        TaskResult("q1", "q1", "ok", True, 0.002, 20.0, 2.0, False, "m", repeat_index=0),
        TaskResult("q1", "q1", "ok", True, 0.002, 5.0, 0.0, True, "m", repeat_index=1),
    ]
    optimized = [
        TaskResult("q1", "q1", "ok", True, 0.001, 12.0, 1.0, False, "m", repeat_index=0),
        TaskResult("q1", "q1", "ok", True, 0.001, 4.0, 0.0, True, "m", repeat_index=1),
    ]

    rows = before_after_rows(baseline, optimized)

    assert [row["repeat_index"] for row in rows] == [0, 1]
    assert [row["phase"] for row in rows] == ["cold", "hot"]
    assert rows[1]["delta_latency_ms"] == -1.0


def test_render_integration():
    baseline_config = PipelineConfig(name="baseline")
    full_config = PipelineConfig(
        name="full",
        use_cache=True,
        route_small_model=True,
        context_top_k=3,
        context_char_limit=500,
    )
    baseline_metrics = {
        "tasks": 1,
        "accuracy": 1.0,
        "avg_cost_usd": 0.002,
        "median_cost_usd": 0.002,
        "avg_latency_ms": 20.0,
        "median_latency_ms": 20.0,
        "latency_ci95_ms": [20.0, 20.0],
        "p95_latency_ms": 20.0,
        "avg_tool_latency_ms": 2.0,
        "cache_hit_rate": 0.0,
        "cache_hit_avg_cost_usd": 0.0,
        "cache_hit_avg_tool_latency_ms": 0.0,
        "cache_miss_avg_cost_usd": 0.002,
        "cache_miss_avg_tool_latency_ms": 2.0,
        "budget_errors": 0,
        "errors": 0,
        "model_calls": {},
        "required_n_for_20pct_latency": 25,
    }
    full_metrics = {
        **baseline_metrics,
        "avg_cost_usd": 0.001,
        "avg_latency_ms": 10.0,
        "median_latency_ms": 10.0,
        "latency_ci95_ms": [10.0, 10.0],
        "p95_latency_ms": 10.0,
        "avg_tool_latency_ms": 1.0,
        "cache_hit_rate": 1.0,
    }
    results = [
        TaskResult("q1", "q1", "3.5", True, 0.002, 20.0, 2.0, False, "m")
    ]
    rows = [{
        "question_id": "q1",
        "repeat_index": 0,
        "phase": "cold",
        "baseline_cost_usd": 0.002,
        "optimized_cost_usd": 0.001,
        "baseline_latency_ms": 20.0,
        "optimized_latency_ms": 10.0,
        "baseline_correct": True,
        "optimized_correct": True,
    }]

    report = render_integration_md(
        [
            (baseline_config, baseline_metrics, results),
            (full_config, full_metrics, results),
        ],
        rows,
        "small",
        "large",
    )

    assert "# Week 10" in report
    assert "哪个优化贡献最大" in report
    assert "bootstrap" in report
    assert "样本量" in report
    assert "q1" in report


def test_extract_tool_payload():
    payload = {
        "isError": False,
        "content": [
            {"type": "text", "text": json.dumps({"ok": True, "count": 1})}
        ],
    }
    assert extract_tool_payload(payload)["count"] == 1


def test_extract_tool_payload_error():
    with pytest.raises(MCPError):
        extract_tool_payload({"isError": True, "content": []})


@pytest.mark.skipif(
    importlib.util.find_spec("mcp") is None
    or not (ROOT / "week05" / "index" / "chunks.jsonl").exists(),
    reason="MCP SDK or Week 5 index not available",
)
def test_mcp_client_integration():
    with MCPStdioClient(
        default_server_command(),
        cwd=ROOT,
        timeout=20.0,
    ) as client:
        assert PROTOCOL_VERSION in client.server_info.get(
            "supportedVersions", []
        )
        tools = client.list_tools()
        assert "search_datasheet" in tools

        payload = client.call_tool(
            "search_datasheet",
            {"query": "TPS54331 input voltage", "top_k": 1},
        )
        assert payload["ok"] is True
        assert payload["count"] >= 1


def test_load_questions():
    questions = load_questions(ROOT / "week10" / "questions.jsonl")
    assert len(questions) == 12
    assert len({question["id"] for question in questions}) == 12
    simple = [
        question for question in questions
        if is_simple_question(question["question"])
    ]
    assert len(simple) == 10


def test_experiment_dry_run():
    assert experiment_main(["--dry-run"]) == 0


def test_dry_run_reports_invalid_experiment_without_artifacts(
    tmp_path, monkeypatch, capsys
):
    for name in ("WEEK10_SMALL_MODEL", "WEEK10_LARGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        experiment_module,
        "load_settings",
        lambda: _settings(prices=(0.0, 0.0), model="fallback-model"),
    )
    report = tmp_path / "integration.md"
    csv_path = tmp_path / "cost_latency.csv"

    code = experiment_main(
        [
            "--dry-run",
            "--report",
            str(report),
            "--csv",
            str(csv_path),
        ]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "实验不成立" in out
    assert "单价为 0" in out
    assert "双模型" in out
    assert "simple=10" in out
    assert "complex=2" in out
    assert "fallback-model" not in out
    assert not report.exists()
    assert not csv_path.exists()
    assert not (tmp_path / "experiment_meta.json").exists()


def test_dry_run_reports_ready_when_prerequisites_met(
    tmp_path, monkeypatch, capsys
):
    for name in ("WEEK10_SMALL_MODEL", "WEEK10_LARGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        experiment_module,
        "load_settings",
        lambda: _settings(prices=(1.0, 2.0)),
    )
    report = tmp_path / "integration.md"

    code = experiment_main(
        [
            "--dry-run",
            "--small-model",
            "small-test",
            "--large-model",
            "large-test",
            "--report",
            str(report),
        ]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "实验成立" in out
    assert "实验不成立" not in out
    assert "simple=10" in out
    assert "complex=2" in out
    assert not report.exists()


def test_dry_run_treats_placeholder_models_as_unset(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("WEEK10_SMALL_MODEL", "YOUR_WEEK10_SMALL_MODEL_HERE")
    monkeypatch.setenv("WEEK10_LARGE_MODEL", "YOUR_WEEK10_LARGE_MODEL_HERE")
    monkeypatch.setattr(
        experiment_module,
        "load_settings",
        lambda: _settings(prices=(1.0, 2.0)),
    )

    code = experiment_main(
        ["--dry-run", "--report", str(tmp_path / "r.md")]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "实验不成立" in out
    assert "双模型" in out
    assert "YOUR_WEEK10" not in out


def test_real_run_refused_when_invalid(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        experiment_module,
        "load_settings",
        lambda: _settings(prices=(0.0, 0.0)),
    )

    class _NeverClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("LLMClient must not be created")

    monkeypatch.setattr(experiment_module, "LLMClient", _NeverClient)
    report = tmp_path / "integration.md"
    csv_path = tmp_path / "cost_latency.csv"

    code = experiment_main(
        [
            "--small-model",
            "small-test",
            "--large-model",
            "large-test",
            "--report",
            str(report),
            "--csv",
            str(csv_path),
        ]
    )
    out = capsys.readouterr().out

    assert code == 1
    assert "实验不成立" in out
    assert "拒绝真实运行" in out
    assert "单价为 0" in out
    assert not report.exists()
    assert not csv_path.exists()
    assert not (tmp_path / "experiment_meta.json").exists()


def test_build_experiment_meta_qualification():
    questions = load_questions(ROOT / "week10" / "questions.jsonl")
    configs = [
        PipelineConfig(
            name="baseline",
            router_model="small-test",
            answer_model="large-test",
        ),
        PipelineConfig(
            name="cache",
            use_cache=True,
            router_model="small-test",
            answer_model="large-test",
        ),
        PipelineConfig(
            name="cache+route",
            use_cache=True,
            route_small_model=True,
            router_model="small-test",
            answer_model="large-test",
        ),
    ]

    zero_outputs = run_ablation(
        FakeToolClient(),
        FakeLLM(cost=0.0),
        questions,
        configs,
        repeats=2,
    )
    zero_meta = build_experiment_meta(
        zero_outputs,
        questions,
        2,
        "small-test",
        "large-test",
        0.0,
        0.0,
    )
    assert zero_meta["qualified"] is False
    assert zero_meta["cache"]["effective"] is True
    assert zero_meta["routing"]["effective"] is True
    assert zero_meta["routing"]["small_model_calls"] == 20
    assert zero_meta["routing"]["large_model_calls"] == 4
    assert any("成本" in item or "单价" in item for item in zero_meta["blockers"])

    paid_outputs = run_ablation(
        FakeToolClient(),
        FakeLLM(cost=0.002),
        questions,
        configs,
        repeats=2,
    )
    paid_meta = build_experiment_meta(
        paid_outputs,
        questions,
        2,
        "small-test",
        "large-test",
        1.0,
        2.0,
    )
    assert paid_meta["qualified"] is True
    assert paid_meta["blockers"] == []
    assert paid_meta["cache"]["cache_hit_rate"] == 0.5


def test_llm_client_per_model_price_overrides_and_fallback(monkeypatch):
    from shared.llm import LLMClient

    class FakeResponse:
        status_code = 200
        text = ""

        def json(self):
            return {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {
                    "prompt_tokens": 1_000_000,
                    "completion_tokens": 1_000_000,
                },
            }

    class FakeHttpClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json=None, headers=None):
            return FakeResponse()

    monkeypatch.setattr("shared.llm.httpx.Client", FakeHttpClient)
    settings = _settings(prices=(1.0, 2.0))
    client = LLMClient(
        settings,
        price_overrides={
            "model-a": (0.15, 0.60),
            "model-b": (1.413, 4.24),
        },
    )
    messages = [{"role": "user", "content": "hi"}]

    assert client.chat(messages, model="model-a").cost_usd == pytest.approx(0.75)
    assert client.chat(messages, model="model-b").cost_usd == pytest.approx(
        5.653
    )
    # Unknown model and legacy constructor fall back to settings prices.
    assert client.chat(messages, model="other").cost_usd == pytest.approx(3.0)
    legacy = LLMClient(settings)
    assert legacy.chat(messages, model="model-a").cost_usd == pytest.approx(
        3.0
    )


def test_experiment_meta_records_per_model_pricing():
    questions = load_questions(ROOT / "week10" / "questions.jsonl")
    configs = [
        PipelineConfig(
            name="baseline",
            router_model="small-test",
            answer_model="large-test",
        ),
        PipelineConfig(
            name="cache",
            use_cache=True,
            router_model="small-test",
            answer_model="large-test",
        ),
        PipelineConfig(
            name="cache+route",
            use_cache=True,
            route_small_model=True,
            router_model="small-test",
            answer_model="large-test",
        ),
    ]
    outputs = run_ablation(
        FakeToolClient(),
        FakeLLM(cost=0.002),
        questions,
        configs,
        repeats=2,
    )

    meta = build_experiment_meta(
        outputs,
        questions,
        2,
        "small-test",
        "large-test",
        0.0,
        0.0,
        small_prices=(0.15, 0.60),
        large_prices=(1.413, 4.24),
        price_sources={
            "summary": "命令行参数",
            "small": "命令行参数",
            "large": "命令行参数",
        },
    )

    pricing = meta["pricing"]
    assert pricing["currency"] == "USD"
    assert pricing["unit"] == "per_1m_tokens"
    assert pricing["source"] == "命令行参数"
    assert pricing["input_price_per_1m"] == 0.0
    assert pricing["output_price_per_1m"] == 0.0
    assert pricing["models"]["small"]["input_price_per_1m"] == 0.15
    assert pricing["models"]["small"]["output_price_per_1m"] == 0.60
    assert pricing["models"]["large"]["input_price_per_1m"] == 1.413
    assert pricing["models"]["large"]["output_price_per_1m"] == 4.24
    assert pricing["models"]["small"]["source"] == "命令行参数"
    assert not any("单价" in item for item in meta["blockers"])
    assert meta["qualified"] is True


def test_dry_run_accepts_per_model_prices_with_zero_settings(
    tmp_path, monkeypatch, capsys
):
    for name in ("WEEK10_SMALL_MODEL", "WEEK10_LARGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        experiment_module,
        "load_settings",
        lambda: _settings(prices=(0.0, 0.0)),
    )
    report = tmp_path / "integration.md"
    csv_path = tmp_path / "cost_latency.csv"

    code = experiment_main(
        [
            "--dry-run",
            "--small-model",
            "small-test",
            "--large-model",
            "large-test",
            "--small-input-price",
            "0.15",
            "--small-output-price",
            "0.60",
            "--large-input-price",
            "1.413",
            "--large-output-price",
            "4.24",
            "--report",
            str(report),
            "--csv",
            str(csv_path),
        ]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "实验成立" in out
    assert "small 输入 0.15 / 输出 0.6" in out
    assert "large 输入 1.413 / 输出 4.24" in out
    assert "命令行参数" in out
    assert not report.exists()
    assert not csv_path.exists()


def test_dry_run_blocks_when_one_model_price_incomplete(
    tmp_path, monkeypatch, capsys
):
    for name in ("WEEK10_SMALL_MODEL", "WEEK10_LARGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        experiment_module,
        "load_settings",
        lambda: _settings(prices=(0.0, 0.0)),
    )

    code = experiment_main(
        [
            "--dry-run",
            "--small-model",
            "small-test",
            "--large-model",
            "large-test",
            "--small-input-price",
            "0.15",
            "--small-output-price",
            "0.60",
        ]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "实验不成立" in out
    assert "large 单价为 0" in out


def test_env_example_has_week10_model_placeholders():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "WEEK10_SMALL_MODEL=YOUR_" in text
    assert "WEEK10_LARGE_MODEL=YOUR_" in text


def test_mcp_client_uses_stateless_2026_07_28_protocol():
    text = (ROOT / "week10" / "mcp_client.py").read_text(encoding="utf-8")
    head = "\n".join(text.splitlines()[:20])
    assert "2026-07-28" in head
    assert "server/discover" in text
    # The legacy handshake must not appear in the code (docstring excluded).
    body = text.split('"""', 2)[2]
    assert "initialize" not in body
    assert "notifications/initialized" not in body
    assert not hasattr(MCPStdioClient, "initialize")

    meta = request_meta()
    assert meta[PROTOCOL_VERSION_META_KEY] == "2026-07-28"
    assert meta[CLIENT_CAPABILITIES_META_KEY] == {}
    assert PROTOCOL_VERSION == "2026-07-28"
