"""Week 6 reference implementation: evidence-grounded answer + citations.

Pipeline:
    question -> retrieve top-k chunks -> LLM answers with source IDs + quotes
    -> verify every quote exists in the cited chunk -> answer or refuse

Run:
    python week06/ask.py "What is the input voltage range of TPS54331?"
    python week06/ask.py --json "What package does STM32F103 use?"
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402
from week02.structured import (  # noqa: E402
    CostLog,
    StructuredOutputError,
    call_json_with_meta,
)
from week05.rag import (  # noqa: E402
    HybridIndex,
    SearchHit,
    citation,
    load_index,
)

DEFAULT_INDEX = ROOT / "week05" / "index"
DEFAULT_COST_LOG = ROOT / "logs" / "week06_costs.csv"


class Citation(BaseModel):
    source_id: str
    quote: str


class AnswerPayload(BaseModel):
    answer: str
    sufficient: bool
    citations: list[Citation] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


@dataclass
class RAGAnswer:
    answer: str
    sufficient: bool
    citations: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    hits: list[SearchHit] = field(default_factory=list)


def build_context(
    hits: list[SearchHit],
) -> tuple[str, list[dict[str, Any]]]:
    """Build numbered source blocks and a source map."""
    sources: list[dict[str, Any]] = []
    blocks: list[str] = []

    for index, hit in enumerate(hits, start=1):
        source_id = f"S{index}"
        chunk = hit.chunk
        sources.append({"source_id": source_id, "chunk": chunk})
        blocks.append(
            f"[{source_id}] "
            f"[{chunk.title} p.{chunk.page} §{chunk.section}]\n"
            f"{chunk.text}"
        )
    return "\n\n".join(blocks), sources


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def verify_citations(
    payload: AnswerPayload,
    sources: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Verify each quote exists in the cited source chunk."""
    source_map = {
        source["source_id"]: source["chunk"] for source in sources
    }
    records: list[dict[str, Any]] = []
    errors: list[str] = []

    for citation_item in payload.citations:
        chunk = source_map.get(citation_item.source_id)
        if chunk is None:
            errors.append(f"unknown source_id: {citation_item.source_id}")
            continue

        quote = citation_item.quote.strip()
        if len(quote) < 5:
            errors.append(f"quote too short: {citation_item.source_id}")
            continue
        if _normalize(quote) not in _normalize(chunk.text):
            errors.append(
                f"quote not found in {citation_item.source_id}: {quote[:80]}"
            )
            continue

        records.append(
            {
                "source_id": citation_item.source_id,
                "doc_id": chunk.doc_id,
                "title": chunk.title,
                "page": chunk.page,
                "section": chunk.section,
                "quote": quote,
                "citation": citation(chunk),
            }
        )

    if payload.sufficient and not records:
        errors.append("sufficient=true but no valid citations")

    return records, errors


def _aggregate_usage(results: list[Any]) -> dict[str, float]:
    return {
        "prompt_tokens": sum(result.prompt_tokens for result in results),
        "completion_tokens": sum(
            result.completion_tokens for result in results
        ),
        "cost_usd": sum(result.cost_usd for result in results),
        "latency_ms": sum(result.latency_ms for result in results),
    }


def _refusal(
    message: str,
    *,
    errors: list[str],
    sources: list[dict[str, Any]] | None = None,
    hits: list[SearchHit] | None = None,
    usage: dict[str, float] | None = None,
) -> RAGAnswer:
    usage = usage or {}
    return RAGAnswer(
        answer=message,
        sufficient=False,
        citations=[],
        sources=sources or [],
        errors=errors,
        prompt_tokens=int(usage.get("prompt_tokens", 0)),
        completion_tokens=int(usage.get("completion_tokens", 0)),
        cost_usd=float(usage.get("cost_usd", 0.0)),
        latency_ms=float(usage.get("latency_ms", 0.0)),
        hits=hits or [],
    )


def answer_question(
    question: str,
    index: HybridIndex,
    client: LLMClient,
    *,
    top_k: int = 5,
    model: str = "unknown",
    cost_log: CostLog | None = None,
    json_mode: bool = True,
) -> RAGAnswer:
    hits = index.search(
        question,
        recall_k=max(20, top_k),
        top_k=top_k,
    )
    if not hits:
        return _refusal(
            "资料不足：没有检索到相关内容。",
            errors=["no_hits"],
        )

    context, sources = build_context(hits)
    schema = json.dumps(
        AnswerPayload.model_json_schema(),
        ensure_ascii=False,
    )
    messages = [
        {
            "role": "system",
            "content": (
                "You answer questions about electronic components using ONLY "
                "the provided sources. Return JSON only. For every factual "
                "claim, cite a source_id and an exact quote from that source. "
                "If the sources do not contain enough evidence, set "
                "sufficient=false and list what is missing. Never use "
                "outside knowledge and never invent quotes.\n\n"
                f"JSON schema:\n{schema}"
            ),
        },
        {
            "role": "user",
            "content": f"Question:\n{question}\n\nSources:\n{context}",
        },
    ]

    try:
        payload, results = call_json_with_meta(
            client,
            messages,
            AnswerPayload,
            operation="answer_question",
            model=model,
            cost_log=cost_log,
            json_mode=json_mode,
            max_retries=1,
            temperature=0.0,
            max_tokens=1200,
        )
    except StructuredOutputError as exc:
        return _refusal(
            "资料不足或引用无法验证，暂不回答。",
            errors=[f"structured_output_error: {exc}"],
            sources=sources,
            hits=hits,
        )

    usage = _aggregate_usage(results)

    if not payload.sufficient:
        missing = "；".join(payload.missing) if payload.missing else "证据不足"
        return _refusal(
            f"资料不足：{missing}",
            errors=["insufficient_context"],
            sources=sources,
            hits=hits,
            usage=usage,
        )

    if not payload.answer.strip():
        return _refusal(
            "资料不足：模型没有给出有效答案。",
            errors=["empty_answer"],
            sources=sources,
            hits=hits,
            usage=usage,
        )

    records, errors = verify_citations(payload, sources)
    if errors:
        return _refusal(
            "资料不足或引用无法验证，暂不回答。",
            errors=errors,
            sources=sources,
            hits=hits,
            usage=usage,
        )

    answer = payload.answer.strip()
    if records:
        answer += "\n\nSources: " + "; ".join(
            record["citation"] for record in records
        )

    return RAGAnswer(
        answer=answer,
        sufficient=True,
        citations=records,
        sources=sources,
        errors=[],
        prompt_tokens=int(usage["prompt_tokens"]),
        completion_tokens=int(usage["completion_tokens"]),
        cost_usd=float(usage["cost_usd"]),
        latency_ms=float(usage["latency_ms"]),
        hits=hits,
    )


def answer_to_dict(result: RAGAnswer) -> dict[str, Any]:
    return {
        "answer": result.answer,
        "sufficient": result.sufficient,
        "citations": result.citations,
        "errors": result.errors,
        "metrics": {
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "cost_usd": round(result.cost_usd, 8),
            "latency_ms": round(result.latency_ms, 1),
        },
        "sources": [
            {
                "source_id": source["source_id"],
                "doc_id": source["chunk"].doc_id,
                "title": source["chunk"].title,
                "page": source["chunk"].page,
                "section": source["chunk"].section,
            }
            for source in result.sources
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 6 evidence-grounded answer (reference implementation)."
    )
    parser.add_argument("question", nargs="*", help="user question")
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-cost-log", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    question = " ".join(args.question).strip()
    if not question:
        parser.print_help()
        return 2
    if args.top_k < 1:
        print("ERROR: --top-k must be >= 1")
        return 1

    try:
        index = load_index(args.index)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        print("Hint: run python week05/ingest.py first.")
        return 1

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    cost_log = (
        None
        if args.no_cost_log
        else CostLog(DEFAULT_COST_LOG)
    )

    try:
        result = answer_question(
            question,
            index,
            client,
            top_k=args.top_k,
            model=settings.model,
            cost_log=cost_log,
        )
    except LLMError as exc:
        print(f"ERROR: LLM call failed: {exc}")
        return 1

    if args.json:
        print(json.dumps(answer_to_dict(result), ensure_ascii=False, indent=2))
        return 0

    print(result.answer)
    print(
        f"\n[sufficient={result.sufficient}, "
        f"citations={len(result.citations)}, "
        f"cost=${result.cost_usd:.6f}, "
        f"latency={result.latency_ms:.0f} ms]"
    )
    if result.errors:
        print("Errors: " + "; ".join(result.errors))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
