"""Anti-false-green guard tests for Week 10 in week12/eval_summary.py.

All fixtures are written under tmp_path; the real repository artifacts are
never modified.
"""

import csv
import json
from pathlib import Path

from week12.eval_summary import (
    build_parser,
    collect,
    render_markdown,
    week10_eligibility,
)

ROOT = Path(__file__).resolve().parents[1]

CSV_HEADER = [
    "question_id",
    "question",
    "repeat_index",
    "phase",
    "baseline_cost_usd",
    "baseline_latency_ms",
    "baseline_correct",
    "optimized_cost_usd",
    "optimized_latency_ms",
    "optimized_correct",
    "delta_cost_usd",
    "delta_latency_ms",
]


def _row(cost=0.002, optimized_cost=0.001, question_id="q01"):
    return {
        "question_id": question_id,
        "question": "What is the input voltage?",
        "repeat_index": 0,
        "phase": "cold",
        "baseline_cost_usd": cost,
        "baseline_latency_ms": 20.0,
        "baseline_correct": True,
        "optimized_cost_usd": optimized_cost,
        "optimized_latency_ms": 10.0,
        "optimized_correct": True,
        "delta_cost_usd": round(optimized_cost - cost, 8),
        "delta_latency_ms": -10.0,
    }


def _write_csv(root: Path, rows: list[dict]) -> None:
    path = root / "week10" / "cost_latency.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADER)
        writer.writeheader()
        writer.writerows(rows)


def _qualified_meta() -> dict:
    return {
        "schema": 1,
        "questions": 12,
        "repeats": 2,
        "runs_per_config": 24,
        "configs": ["baseline", "cache", "cache+route"],
        "models": {
            "small": "small-test",
            "large": "large-test",
            "distinct": True,
        },
        "pricing": {
            "input_price_per_1m": 1.0,
            "output_price_per_1m": 2.0,
        },
        "metrics": {
            "baseline": {
                "avg_cost_usd": 0.002,
                "cache_hit_rate": 0.0,
                "model_calls": {"small-test": 20, "large-test": 4},
            },
            "cache": {
                "avg_cost_usd": 0.002,
                "cache_hit_rate": 0.5,
                "model_calls": {"small-test": 20, "large-test": 4},
            },
            "cache+route": {
                "avg_cost_usd": 0.001,
                "cache_hit_rate": 0.5,
                "model_calls": {"small-test": 20, "large-test": 4},
            },
        },
        "cache": {
            "arm": "cache",
            "cache_hit_rate": 0.5,
            "effective": True,
        },
        "routing": {
            "effective": True,
            "small_model_calls": 20,
            "large_model_calls": 4,
            "simple_questions": 10,
            "complex_questions": 2,
        },
        "qualified": True,
        "blockers": [],
    }


def _write_meta(root: Path, meta: dict) -> None:
    path = root / "week10" / "experiment_meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def _week10_row(root: Path, **kwargs):
    rows = collect(root, **kwargs)
    return next(
        row for row in rows if row["artifact"] == "week10/cost_latency.csv"
    )


def _qualified_root(tmp_path: Path) -> Path:
    _write_csv(tmp_path, [_row()])
    _write_meta(tmp_path, _qualified_meta())
    return tmp_path


def test_qualified_week10_data_becomes_ready(tmp_path):
    root = _qualified_root(tmp_path)

    row = _week10_row(root)

    assert row["status"] == "ready"
    assert row["value"] == "已生成"


def test_csv_rows_without_meta_stay_pending(tmp_path):
    _write_csv(tmp_path, [_row()])

    row = _week10_row(tmp_path)

    assert row["status"] == "pending"
    assert "experiment_meta.json" in row["value"]


def test_zero_cost_rows_stay_pending(tmp_path):
    _write_csv(tmp_path, [_row(cost=0.0, optimized_cost=0.0)])
    meta = _qualified_meta()
    meta["pricing"] = {"input_price_per_1m": 0.0, "output_price_per_1m": 0.0}
    for metrics in meta["metrics"].values():
        metrics["avg_cost_usd"] = 0.0
    meta["qualified"] = False
    meta["blockers"] = ["单价为 0 或未完整配置", "实测平均成本为 0"]
    _write_meta(tmp_path, meta)

    row = _week10_row(tmp_path)

    assert row["status"] == "pending"
    assert "成本" in row["value"] or "单价" in row["value"]


def test_zero_cost_requires_explicit_allow_flag(tmp_path):
    _write_csv(tmp_path, [_row(cost=0.0, optimized_cost=0.0)])
    meta = _qualified_meta()
    meta["pricing"] = {"input_price_per_1m": 0.0, "output_price_per_1m": 0.0}
    for metrics in meta["metrics"].values():
        metrics["avg_cost_usd"] = 0.0
    meta["qualified"] = False
    meta["blockers"] = ["单价为 0 或未完整配置", "实测平均成本为 0"]
    _write_meta(tmp_path, meta)

    default_row = _week10_row(tmp_path)
    allowed_row = _week10_row(tmp_path, allow_zero_cost=True)

    assert default_row["status"] == "pending"
    assert allowed_row["status"] == "ready"
    assert build_parser().parse_args([]).allow_zero_cost is False
    assert build_parser().parse_args(["--allow-zero-cost"]).allow_zero_cost is True


def test_zero_cache_hit_stays_pending(tmp_path):
    _write_csv(tmp_path, [_row()])
    meta = _qualified_meta()
    meta["cache"]["cache_hit_rate"] = 0.0
    meta["metrics"]["cache"]["cache_hit_rate"] = 0.0
    meta["qualified"] = False
    meta["blockers"] = ["缓存命中率为 0（cache 臂未命中）"]
    _write_meta(tmp_path, meta)

    row = _week10_row(tmp_path)

    assert row["status"] == "pending"
    assert "缓存命中率" in row["value"]


def test_missing_cache_hit_rate_stays_pending(tmp_path):
    _write_csv(tmp_path, [_row()])
    meta = _qualified_meta()
    del meta["cache"]
    del meta["metrics"]["cache"]
    _write_meta(tmp_path, meta)

    row = _week10_row(tmp_path)

    assert row["status"] == "pending"
    assert "缓存命中率" in row["value"]


def test_ineffective_routing_stays_pending(tmp_path):
    _write_csv(tmp_path, [_row()])
    meta = _qualified_meta()
    meta["routing"]["effective"] = False
    meta["routing"]["large_model_calls"] = 0
    meta["metrics"]["cache+route"]["model_calls"] = {"small-test": 24}
    meta["qualified"] = False
    meta["blockers"] = ["模型路由未生效（未同时调用 small 与 large 模型）"]
    _write_meta(tmp_path, meta)

    row = _week10_row(tmp_path)

    assert row["status"] == "pending"
    assert "路由" in row["value"]


def test_same_models_stay_pending(tmp_path):
    _write_csv(tmp_path, [_row()])
    meta = _qualified_meta()
    meta["models"] = {
        "small": "same-model",
        "large": "same-model",
        "distinct": False,
    }
    meta["metrics"]["cache+route"]["model_calls"] = {"same-model": 24}
    meta["qualified"] = False
    meta["blockers"] = ["未配置两个不同模型（small/large）"]
    _write_meta(tmp_path, meta)

    row = _week10_row(tmp_path)

    assert row["status"] == "pending"
    assert "模型" in row["value"]


def test_markdown_lists_reason_and_drops_stale_api_key_wording(tmp_path):
    _write_csv(tmp_path, [_row()])

    ready, reasons = week10_eligibility(tmp_path)
    markdown = render_markdown(collect(tmp_path))

    assert ready is False
    assert reasons
    assert "待真实运行" in markdown
    assert "缺 API key" not in markdown


def test_real_repo_week10_is_ready():
    row = _week10_row(ROOT)

    assert row["status"] == "ready"
    meta = json.loads(
        (ROOT / "week10" / "experiment_meta.json").read_text(encoding="utf-8")
    )
    assert meta["qualified"] is True
    assert meta["blockers"] == []
    assert meta["cache"]["cache_hit_rate"] == 0.5
    csv_lines = (
        ROOT / "week10" / "cost_latency.csv"
    ).read_text(encoding="utf-8").splitlines()
    assert len(csv_lines) == 25  # header + 12 questions x 2 repeats


def _model_pricing_meta() -> dict:
    """Real-run shape: per-model pricing with zero legacy top-level pair."""
    meta = _qualified_meta()
    meta["pricing"] = {
        "currency": "USD",
        "unit": "per_1m_tokens",
        "source": "命令行参数",
        "input_price_per_1m": 0.0,
        "output_price_per_1m": 0.0,
        "models": {
            "small": {
                "model": "small-test",
                "input_price_per_1m": 0.15,
                "output_price_per_1m": 0.60,
                "source": "命令行参数",
            },
            "large": {
                "model": "large-test",
                "input_price_per_1m": 1.413,
                "output_price_per_1m": 4.24,
                "source": "命令行参数",
            },
        },
    }
    return meta


def test_model_pricing_becomes_ready_even_with_zero_legacy_prices(tmp_path):
    _write_csv(tmp_path, [_row(cost=0.001, optimized_cost=0.001)])
    _write_meta(tmp_path, _model_pricing_meta())

    ready, reasons = week10_eligibility(tmp_path)
    row = _week10_row(tmp_path)

    assert ready is True
    assert reasons == []
    assert row["status"] == "ready"


def test_model_pricing_zero_large_output_stays_pending(tmp_path):
    _write_csv(tmp_path, [_row(cost=0.001, optimized_cost=0.001)])
    meta = _model_pricing_meta()
    meta["pricing"]["models"]["large"]["output_price_per_1m"] = 0.0
    _write_meta(tmp_path, meta)

    ready, reasons = week10_eligibility(tmp_path)
    row = _week10_row(tmp_path)

    assert ready is False
    assert any(
        "large" in reason and ("单价" in reason or "成本" in reason)
        for reason in reasons
    )
    assert row["status"] == "pending"


def test_model_pricing_zero_small_input_stays_pending(tmp_path):
    _write_csv(tmp_path, [_row(cost=0.001, optimized_cost=0.001)])
    meta = _model_pricing_meta()
    meta["pricing"]["models"]["small"]["input_price_per_1m"] = 0.0
    _write_meta(tmp_path, meta)

    ready, reasons = week10_eligibility(tmp_path)

    assert ready is False
    assert any("small" in reason for reason in reasons)


def test_model_pricing_missing_entry_stays_pending(tmp_path):
    _write_csv(tmp_path, [_row(cost=0.001, optimized_cost=0.001)])
    meta = _model_pricing_meta()
    del meta["pricing"]["models"]["large"]
    _write_meta(tmp_path, meta)

    ready, reasons = week10_eligibility(tmp_path)

    assert ready is False
    assert any("large" in reason for reason in reasons)


def test_zero_csv_costs_stay_pending_even_if_meta_claims_positive(tmp_path):
    """Independent sources: zero CSV costs cannot be masked by meta text."""
    _write_csv(tmp_path, [_row(cost=0.0, optimized_cost=0.0)])
    _write_meta(tmp_path, _qualified_meta())

    ready, reasons = week10_eligibility(tmp_path)

    assert ready is False
    assert any("CSV" in reason for reason in reasons)
