"""Week 2 reference implementation: structured output + validation + cost log.

Features:
- Pydantic models for component specs and question classification
- JSON extraction (handles markdown fences and surrounding text)
- one retry with validation feedback
- CSV cost log per call

Run:
    python week02/structured.py extract "TPS54331: 4.5-28V input, 3A output, SOIC-8"
    python week02/structured.py classify "我的板子上电后串口没有输出，怎么排查？"
    python week02/structured.py extract --file sample.txt
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError, model_validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError, LLMResult  # noqa: E402

DEFAULT_COST_LOG = ROOT / "logs" / "week02_costs.csv"
T = TypeVar("T", bound=BaseModel)


class StructuredOutputError(RuntimeError):
    """Raised when the model cannot produce valid structured output."""

    def __init__(self, message: str, last_error: Exception | None = None) -> None:
        super().__init__(message)
        self.last_error = last_error


class PartSpec(BaseModel):
    """A deliberately small component specification model."""

    part_number: str | None = None
    manufacturer: str | None = None
    package: str | None = None
    vin_min_v: float | None = None
    vin_max_v: float | None = None
    iout_max_a: float | None = None
    temp_min_c: float | None = None
    temp_max_c: float | None = None
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_ranges(self) -> "PartSpec":
        if (
            self.vin_min_v is not None
            and self.vin_max_v is not None
            and self.vin_min_v > self.vin_max_v
        ):
            raise ValueError("vin_min_v must be <= vin_max_v")
        if self.iout_max_a is not None and self.iout_max_a < 0:
            raise ValueError("iout_max_a must be >= 0")
        if (
            self.temp_min_c is not None
            and self.temp_max_c is not None
            and self.temp_min_c > self.temp_max_c
        ):
            raise ValueError("temp_min_c must be <= temp_max_c")
        return self


class ClassifyResult(BaseModel):
    category: Literal["datasheet_qa", "troubleshooting", "selection", "other"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


class CostLog:
    """Append-only CSV cost log."""

    FIELDS = [
        "ts",
        "operation",
        "model",
        "prompt_tokens",
        "completion_tokens",
        "cost_usd",
        "latency_ms",
        "ok",
    ]

    def __init__(self, path: str | Path = DEFAULT_COST_LOG) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists() or self.path.stat().st_size == 0:
            with self.path.open("w", newline="", encoding="utf-8") as handle:
                csv.DictWriter(handle, fieldnames=self.FIELDS).writeheader()

    def add(
        self,
        operation: str,
        model: str,
        result: LLMResult,
        ok: bool,
    ) -> None:
        with self.path.open("a", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=self.FIELDS).writerow(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "operation": operation,
                    "model": model,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "cost_usd": round(result.cost_usd, 8),
                    "latency_ms": round(result.latency_ms, 1),
                    "ok": str(ok).lower(),
                }
            )


def parse_json(text: str) -> dict:
    """Parse JSON from plain text, markdown fences, or surrounding prose."""
    cleaned = text.strip()

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        data = json.loads(cleaned[start : end + 1])

    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def call_json_with_meta(
    client: LLMClient,
    messages: list[dict[str, str]],
    model_cls: type[T],
    *,
    operation: str,
    model: str = "unknown",
    cost_log: CostLog | None = None,
    json_mode: bool = True,
    max_retries: int = 1,
    temperature: float = 0.0,
    max_tokens: int = 800,
) -> tuple[T, list[LLMResult]]:
    """Call the model, parse JSON, validate, and return the parsed object
    plus every LLMResult (including retries)."""
    convo = list(messages)
    last_error: Exception | None = None
    results: list[LLMResult] = []

    for attempt in range(max_retries + 1):
        result = client.chat(
            convo,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"} if json_mode else None,
        )
        results.append(result)

        try:
            data = parse_json(result.content)
            parsed = model_cls.model_validate(data)
        except (ValueError, ValidationError) as exc:
            last_error = exc
            if cost_log is not None:
                cost_log.add(operation, model, result, ok=False)
            if attempt >= max_retries:
                break
            convo = convo + [
                {"role": "assistant", "content": result.content},
                {
                    "role": "user",
                    "content": (
                        f"Your previous answer was invalid: {exc}. "
                        "Return ONLY a valid JSON object matching the schema. "
                        "No markdown, no commentary."
                    ),
                },
            ]
            continue

        if cost_log is not None:
            cost_log.add(operation, model, result, ok=True)
        return parsed, results

    raise StructuredOutputError(
        f"{operation} failed after {max_retries + 1} attempt(s): {last_error}",
        last_error=last_error,
    )


def call_json(
    client: LLMClient,
    messages: list[dict[str, str]],
    model_cls: type[T],
    **kwargs,
) -> T:
    """Backward-compatible wrapper that discards per-call metadata."""
    parsed, _ = call_json_with_meta(
        client, messages, model_cls, **kwargs
    )
    return parsed


def extract_spec(
    text: str,
    client: LLMClient,
    *,
    operation: str = "extract_spec",
    model: str = "unknown",
    cost_log: CostLog | None = None,
    json_mode: bool = True,
    max_retries: int = 1,
) -> PartSpec:
    schema = json.dumps(PartSpec.model_json_schema(), ensure_ascii=False)
    messages = [
        {
            "role": "system",
            "content": (
                "You extract electronic component specifications. "
                "Return JSON only. Use null for missing values; never invent data."
            ),
        },
        {"role": "user", "content": f"Schema:\n{schema}\n\nText:\n{text}"},
    ]
    return call_json(
        client,
        messages,
        PartSpec,
        operation=operation,
        model=model,
        cost_log=cost_log,
        json_mode=json_mode,
        max_retries=max_retries,
    )


def classify_question(
    text: str,
    client: LLMClient,
    *,
    operation: str = "classify_question",
    model: str = "unknown",
    cost_log: CostLog | None = None,
    json_mode: bool = True,
    max_retries: int = 1,
) -> ClassifyResult:
    messages = [
        {
            "role": "system",
            "content": (
                "Classify the user question into exactly one of: "
                "datasheet_qa, troubleshooting, selection, other. "
                "Return JSON only with category, confidence (0-1), and reason."
            ),
        },
        {"role": "user", "content": text},
    ]
    return call_json(
        client,
        messages,
        ClassifyResult,
        operation=operation,
        model=model,
        cost_log=cost_log,
        json_mode=json_mode,
        max_retries=max_retries,
    )


def _read_text(args: argparse.Namespace) -> str:
    if args.file:
        return Path(args.file).read_text(encoding="utf-8")
    if args.text:
        return " ".join(args.text).strip()
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    return ""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 2 structured-output reference implementation."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("extract", "extract a PartSpec from text"),
        ("classify", "classify a question"),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("text", nargs="*", help="input text")
        sub.add_argument("--file", help="read input from a UTF-8 file")
        sub.add_argument(
            "--no-json-mode",
            action="store_true",
            help="do not send response_format={'type': 'json_object'}",
        )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        text = _read_text(args)
    except OSError as exc:
        print(f"ERROR: cannot read input: {exc}")
        return 1

    if not text:
        print("ERROR: no input text. Pass text, --file, or pipe via stdin.")
        return 2

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    cost_log = CostLog(DEFAULT_COST_LOG)
    json_mode = not args.no_json_mode

    try:
        if args.command == "extract":
            result = extract_spec(
                text,
                client,
                model=settings.model,
                cost_log=cost_log,
                json_mode=json_mode,
            )
        else:
            result = classify_question(
                text,
                client,
                model=settings.model,
                cost_log=cost_log,
                json_mode=json_mode,
            )
    except LLMError as exc:
        print(f"ERROR: LLM call failed: {exc}")
        if "response_format" in str(exc).lower():
            print("Hint: retry with --no-json-mode.")
        return 1
    except StructuredOutputError as exc:
        print(f"ERROR: {exc}")
        return 1

    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
