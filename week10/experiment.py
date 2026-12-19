"""Run the Week 10 ablation: single-variable ladder with cold/hot repeats.

Run:
    python week10/experiment.py --dry-run
    python week10/experiment.py

Ablation ladder (see week10/pipeline.py CONFIGS):
    baseline -> cache -> cache+route -> cache+route+context
    -> cache+route+context+budget-retry

Each config runs every question `--repeats` times (default 2) so the
retrieval cache is structurally able to hit on the second pass.

`--dry-run` never calls a model or writes artifacts; it prints the setup
diagnosis and, when prerequisites are missing (two distinct models,
non-zero prices, repeats >= 2, both simple and complex questions), it
prints "实验不成立" with the missing items. A real run refuses to start
unless the same prerequisites hold, so it cannot emit zero-cost /
zero-cache-hit artifacts that only look like results.

Outputs:
    week10/integration.md
    week10/cost_latency.csv
    week10/experiment_meta.json (next to --csv)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient  # noqa: E402
from week10.mcp_client import (  # noqa: E402
    MCPError,
    MCPStdioClient,
    default_server_command,
)
from week10.pipeline import (  # noqa: E402
    CONFIGS,
    DEFAULT_REPEATS,
    before_after_rows,
    is_simple_question,
    load_questions,
    render_integration_md,
    run_ablation,
    write_csv,
)

DEFAULT_REPORT = ROOT / "week10" / "integration.md"
DEFAULT_CSV = ROOT / "week10" / "cost_latency.csv"
PLACEHOLDER_MARKER = "YOUR_"


@dataclass
class SetupDiagnosis:
    small_model: str | None
    large_model: str | None
    small_source: str
    large_source: str
    input_price: float | None
    output_price: float | None
    simple_questions: int
    complex_questions: int
    repeats: int
    blockers: list[str]


def _clean_model(value: str | None) -> str | None:
    """Return a usable model name; empty/placeholder values count as unset."""
    if not value:
        return None
    cleaned = value.strip()
    if not cleaned or PLACEHOLDER_MARKER in cleaned:
        return None
    return cleaned


def _resolve_model(
    cli_value: str | None,
    env_name: str,
    settings: Any | None,
) -> tuple[str | None, str]:
    cleaned = _clean_model(cli_value)
    if cleaned:
        return cleaned, "命令行参数"
    env_value = _clean_model(os.getenv(env_name))
    if env_value:
        return env_value, f"环境变量 {env_name}"
    if settings is not None:
        return settings.model, "回退 LLM_MODEL"
    return None, "未配置"


def diagnose_setup(
    questions: list[dict[str, Any]],
    args: argparse.Namespace,
    *,
    repeats: int,
) -> SetupDiagnosis:
    settings = None
    settings_error: str | None = None
    try:
        settings = load_settings()
    except RuntimeError as exc:
        settings_error = str(exc)

    small_model, small_source = _resolve_model(
        args.small_model, "WEEK10_SMALL_MODEL", settings
    )
    large_model, large_source = _resolve_model(
        args.large_model, "WEEK10_LARGE_MODEL", settings
    )

    simple_questions = sum(
        1 for question in questions
        if is_simple_question(question["question"])
    )
    complex_questions = len(questions) - simple_questions

    blockers: list[str] = []
    if settings_error:
        blockers.append(f"LLM 基础配置未就绪：{settings_error}")

    if small_model is None or large_model is None:
        blockers.append(
            "双模型未配置：需要 WEEK10_SMALL_MODEL 与 "
            "WEEK10_LARGE_MODEL（或 --small-model/--large-model）"
        )
    elif small_model == large_model:
        if "回退" in small_source or "回退" in large_source:
            blockers.append(
                "双模型未配置：small/large 均回退到 LLM_MODEL，"
                "路由无差异"
            )
        else:
            blockers.append(
                "双模型配置无效：small 与 large 模型相同（路由无差异）"
            )

    input_price = settings.input_price_per_1m if settings else None
    output_price = settings.output_price_per_1m if settings else None
    if settings is None:
        blockers.append("单价无法校验（LLM 基础配置未就绪）")
    elif input_price <= 0 and output_price <= 0:
        blockers.append(
            "单价为 0（LLM_INPUT_PRICE_PER_1M 与 "
            "LLM_OUTPUT_PRICE_PER_1M 均为 0，成本恒为 0）"
        )
    elif input_price <= 0 or output_price <= 0:
        blockers.append(
            "输入或输出单价为 0（LLM_INPUT_PRICE_PER_1M / "
            "LLM_OUTPUT_PRICE_PER_1M 未完整配置，成本估算不完整）"
        )

    if questions and simple_questions == 0:
        blockers.append("问题集没有简单题（路由不会走小模型）")
    if complex_questions == 0:
        blockers.append(
            "问题集全部判为 simple（路由不会切到大模型，路由不可测）"
        )
    if repeats < 2:
        blockers.append(
            "repeats < 2：缓存结构上不会命中（cache 臂等同 baseline）"
        )

    return SetupDiagnosis(
        small_model=small_model,
        large_model=large_model,
        small_source=small_source,
        large_source=large_source,
        input_price=input_price,
        output_price=output_price,
        simple_questions=simple_questions,
        complex_questions=complex_questions,
        repeats=repeats,
        blockers=blockers,
    )


def _price_status(diagnosis: SetupDiagnosis) -> str:
    if diagnosis.input_price is None or diagnosis.output_price is None:
        return "未校验（LLM 配置未就绪）"
    if diagnosis.input_price > 0 and diagnosis.output_price > 0:
        return "已配置（输入/输出均 >0）"
    if diagnosis.input_price <= 0 and diagnosis.output_price <= 0:
        return "为 0（未配置，成本恒为 0）"
    return "不完整（输入或输出为 0）"


def format_dry_run(
    diagnosis: SetupDiagnosis,
    *,
    question_count: int,
    config_count: int,
) -> str:
    total_runs = question_count * config_count * diagnosis.repeats
    lines = [
        f"DRY-RUN: {question_count} 题 × {config_count} 配置 × "
        f"{diagnosis.repeats} 次重复 = {total_runs} 次 pipeline 运行"
        "（不调用模型，不写产物）。",
        f"配置：{', '.join(config.name for config in CONFIGS)}",
        f"问题分布：simple={diagnosis.simple_questions}, "
        f"complex={diagnosis.complex_questions}",
        f"模型来源：small={diagnosis.small_source}；"
        f"large={diagnosis.large_source}",
        f"单价状态：{_price_status(diagnosis)}",
    ]
    if diagnosis.blockers:
        lines.append(
            f"实验不成立（缺失/不满足项 {len(diagnosis.blockers)} 项）："
        )
        for blocker in diagnosis.blockers:
            lines.append(f"  - {blocker}")
    else:
        lines.append(
            "实验成立：配置满足真实运行前置条件（dry-run 不产生调用/产物）。"
        )
    return "\n".join(lines)


def build_experiment_meta(
    outputs: list[tuple[Any, dict[str, Any], list[Any]]],
    questions: list[dict[str, Any]],
    repeats: int,
    small_model: str | None,
    large_model: str | None,
    input_price_per_1m: float,
    output_price_per_1m: float,
    *,
    setup_blockers: list[str] | None = None,
) -> dict[str, Any]:
    """Build experiment_meta.json from facts (used by eval_summary guard)."""
    metrics_by_config = {
        config.name: metrics for config, metrics, _ in outputs
    }
    simple_questions = sum(
        1 for question in questions
        if is_simple_question(question["question"])
    )
    complex_questions = len(questions) - simple_questions

    routing_results = None
    for config, _, results in outputs:
        if config.route_small_model:
            routing_results = results
            break
    if routing_results is None:
        small_calls = 0
        large_calls = 0
    else:
        small_calls = sum(
            1 for result in routing_results
            if result.model_used == small_model
        )
        large_calls = sum(
            1 for result in routing_results
            if result.model_used == large_model
        )
    routing_effective = (
        bool(small_model)
        and bool(large_model)
        and small_model != large_model
        and small_calls > 0
        and large_calls > 0
    )

    cache_metrics = metrics_by_config.get("cache")
    if cache_metrics is None:
        cache_metrics = next(
            (
                metrics
                for config, metrics, _ in outputs
                if config.use_cache and not config.route_small_model
            ),
            {},
        )
    cache_hit_rate = float(cache_metrics.get("cache_hit_rate", 0.0))
    cache_effective = cache_hit_rate > 0

    avg_costs = [
        float(metrics.get("avg_cost_usd", 0.0))
        for metrics in metrics_by_config.values()
    ]
    zero_cost = not any(cost > 0 for cost in avg_costs)

    blockers = list(setup_blockers or [])
    if input_price_per_1m <= 0 or output_price_per_1m <= 0:
        blockers.append("单价为 0 或未完整配置")
    if (
        not small_model
        or not large_model
        or small_model == large_model
    ):
        blockers.append("未配置两个不同模型（small/large）")
    if zero_cost:
        blockers.append("实测平均成本为 0")
    if not cache_effective:
        blockers.append("缓存命中率为 0（cache 臂未命中）")
    if not routing_effective:
        blockers.append("模型路由未生效（未同时调用 small 与 large 模型）")
    unique_blockers = list(dict.fromkeys(blockers))

    return {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "questions": len(questions),
        "repeats": repeats,
        "runs_per_config": len(questions) * repeats,
        "configs": [config.name for config, _, _ in outputs],
        "models": {
            "small": small_model,
            "large": large_model,
            "distinct": bool(
                small_model and large_model and small_model != large_model
            ),
        },
        "pricing": {
            "input_price_per_1m": input_price_per_1m,
            "output_price_per_1m": output_price_per_1m,
        },
        "metrics": metrics_by_config,
        "cache": {
            "arm": "cache",
            "cache_hit_rate": cache_hit_rate,
            "effective": cache_effective,
        },
        "routing": {
            "effective": routing_effective,
            "small_model_calls": small_calls,
            "large_model_calls": large_calls,
            "simple_questions": simple_questions,
            "complex_questions": complex_questions,
        },
        "qualified": not unique_blockers,
        "blockers": unique_blockers,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 10 MCP integration + cost/latency ablation."
    )
    parser.add_argument("--questions", default=str(ROOT / "week10" / "questions.jsonl"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument("--small-model", default=None)
    parser.add_argument("--large-model", default=None)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--csv", default=str(DEFAULT_CSV))
    parser.add_argument(
        "--meta",
        default=None,
        help="experiment_meta.json path (default: next to --csv).",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        questions = load_questions(args.questions)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.limit is not None:
        if args.limit < 1:
            print("ERROR: --limit must be >= 1")
            return 1
        questions = questions[: args.limit]

    if not questions:
        print("ERROR: no questions")
        return 1

    if args.repeats < 1:
        print("ERROR: --repeats must be >= 1")
        return 1

    diagnosis = diagnose_setup(questions, args, repeats=args.repeats)

    if args.dry_run:
        print(
            format_dry_run(
                diagnosis,
                question_count=len(questions),
                config_count=len(CONFIGS),
            )
        )
        return 0

    if diagnosis.blockers:
        print(
            "实验不成立，拒绝真实运行（未调用模型，未写入报告/CSV/meta）。"
        )
        for blocker in diagnosis.blockers:
            print(f"  - {blocker}")
        print("Hint: python week10/experiment.py --dry-run")
        return 1

    try:
        settings = load_settings()
        llm_client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    small_model = diagnosis.small_model
    large_model = diagnosis.large_model
    assert small_model is not None and large_model is not None
    configs = [
        replace(
            config,
            router_model=small_model,
            answer_model=large_model,
        )
        for config in CONFIGS
    ]

    print(
        f"Running {len(questions)} questions x {len(configs)} configs x "
        f"{args.repeats} repeats. "
        "This calls the MCP server and the model, and may cost money."
    )

    try:
        with MCPStdioClient(
            default_server_command(),
            cwd=ROOT,
        ) as tool_client:
            outputs = run_ablation(
                tool_client,
                llm_client,
                questions,
                configs,
                repeats=args.repeats,
            )
    except (MCPError, OSError) as exc:
        print(f"ERROR: MCP integration failed: {exc}")
        print("Hint: pip install -r requirements-mcp.txt")
        print("Hint: python week05/ingest.py")
        return 1

    baseline_results = outputs[0][2]
    full_results = outputs[-1][2]
    rows = before_after_rows(baseline_results, full_results)
    write_csv(args.csv, rows)

    report = render_integration_md(
        outputs,
        rows,
        small_model,
        large_model,
    )
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")

    meta = build_experiment_meta(
        outputs,
        questions,
        args.repeats,
        small_model,
        large_model,
        settings.input_price_per_1m,
        settings.output_price_per_1m,
        setup_blockers=diagnosis.blockers,
    )
    meta_path = (
        Path(args.meta)
        if args.meta
        else Path(args.csv).with_name("experiment_meta.json")
    )
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                config.name: metrics
                for config, metrics, _ in outputs
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"Report: {report_path}")
    print(f"CSV: {args.csv}")
    print(f"Meta: {meta_path}")
    if not meta["qualified"]:
        print(
            "WARNING: 实测数据不满足资格条件（"
            + "；".join(meta["blockers"])
            + "）；week12/eval_summary.py 将保持 pending。"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
