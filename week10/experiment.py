"""Run the Week 10 ablation: MCP + baseline vs optimized pipeline.

Run:
    python week10/experiment.py --dry-run
    python week10/experiment.py --limit 3
    python week10/experiment.py

Outputs:
    week10/integration.md
    week10/cost_latency.csv
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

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
    before_after_rows,
    load_questions,
    render_integration_md,
    run_ablation,
    write_csv,
)

DEFAULT_REPORT = ROOT / "week10" / "integration.md"
DEFAULT_CSV = ROOT / "week10" / "cost_latency.csv"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 10 MCP integration + cost/latency ablation."
    )
    parser.add_argument("--questions", default=str(ROOT / "week10" / "questions.jsonl"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--small-model", default=None)
    parser.add_argument("--large-model", default=None)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--csv", default=str(DEFAULT_CSV))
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

    if args.dry_run:
        print(
            f"OK: {len(questions)} questions x {len(CONFIGS)} configs = "
            f"{len(questions) * len(CONFIGS)} pipeline runs."
        )
        for config in CONFIGS:
            print(f"  - {config.name}")
        return 0

    try:
        settings = load_settings()
        llm_client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    small_model = (
        args.small_model
        or os.getenv("WEEK10_SMALL_MODEL")
        or settings.model
    )
    large_model = (
        args.large_model
        or os.getenv("WEEK10_LARGE_MODEL")
        or settings.model
    )
    configs = [
        replace(
            config,
            router_model=small_model,
            answer_model=large_model,
        )
        for config in CONFIGS
    ]

    print(
        f"Running {len(questions)} questions x {len(configs)} configs. "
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
