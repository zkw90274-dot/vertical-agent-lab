"""Grounded QA over retrieved datasheet chunks with strict quote verification.

Pipeline:
    question -> BM25 top-k chunks -> LLM (Ant model via shared.llm) -> JSON answer
    -> every citation.quote must be an exact substring of the cited page text
    -> invalid quotes are dropped; if no verified citation remains, refuse.

Run:
    python real_datasheet_qa/ask.py "What is the TP4056 charging current range?"
    python real_datasheet_qa/ask.py --json "STM32WB 最大主频是多少？"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    PHASE_DONE,
    PHASE_GENERATE,
    PHASE_RETRIEVE,
    PHASE_VERIFY,
    locate_quote,
    squash,
)
from real_datasheet_qa.retriever import DatasheetRetriever  # noqa: E402
from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402

MIN_QUOTE_CHARS = 8
MAX_QUOTE_CHARS = 400
REFUSAL_NO_CITATION = "证据不足：未能给出可核验的原文引用，无法确认答案。"
REFUSAL_NO_HITS = "证据不足：检索未找到相关数据手册片段。"
REFUSAL_PARSE_ERROR = "证据不足：模型输出无法解析，已按拒答处理。"


class QuestionCancelled(Exception):
    """Raised when a caller cancels a question at a phase boundary."""


class QuestionDeadlineExceeded(Exception):
    """Raised when the whole question exceeds its wall-clock budget."""

SYSTEM_PROMPT = (
    "你是电子元器件数据手册问答助手。你只能依据用户提供的检索片段回答，"
    "并必须为每个结论给出可核验的原文引用。"
)


def build_context(hits: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    blocks: list[str] = []
    sources: list[dict[str, Any]] = []
    for i, hit in enumerate(hits, start=1):
        sid = f"S{i}"
        sources.append({"source_id": sid, "hit": hit})
        blocks.append(f"[{sid}] doc={hit['doc']} page={hit['page']}\n{hit['text']}")
    return "\n\n".join(blocks), sources


def build_messages(
    question: str, hits: list[dict[str, Any]]
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    context, sources = build_context(hits)
    user = (
        "请仅依据下面检索到的数据手册片段回答问题。\n\n"
        f"问题：{question}\n\n"
        f"检索片段：\n{context}\n\n"
        "输出要求：\n"
        "1. 只使用片段中的信息作答。若片段不足以回答问题，设置 sufficient=false，"
        "answer 说明无法回答，citations 为空数组。\n"
        "2. 每个引用必须给出 source_id 和 quote。quote 必须是该片段原文中逐字连续的子串，"
        "不要改写、不要使用省略号、不要翻译、不要加引号；长度 10~200 字符，"
        "只摘录支撑答案的最短关键句。\n"
        "3. 答案中提到的每个关键数值都应能在所给 quote 中找到。\n"
        "4. 只输出一个 JSON 对象，不要 markdown 代码块，格式："
        '{"answer": string, "sufficient": boolean, '
        '"citations": [{"source_id": "S1", "quote": string}], "missing": [string]}\n'
        "5. 如果问题包含多个小问，请按问题中出现的顺序逐项作答，每个小问给出明确结论，"
        "不要只回答其中一部分。\n"
        "6. 回答时必须保留所引片段中的英文原术语、参数名/标签、表头/行名以及数值、单位和符号的原始写法："
        "不要把原文英文术语替换成中文转述，不要改写数值、单位或符号；"
        "若片段以表格形式列出多个取值，请按原文顺序与原文格式列出。\n"
        "7. 若答案涉及公式或计算，请先写出片段给出的中间量或原文依据，再给出最终结果；"
        "中间量与结果都应能在所给 quote 中找到。\n"
        "8. 保持 answer 简洁，只写回答问题所需的内容，避免冗长复述或无关展开，以免输出过长被截断。\n"
        "9. 以上格式要求不改变拒答规则：若片段不足以回答问题，仍须设置 sufficient=false，"
        "answer 说明无法回答，citations 为空数组；不得为满足格式而猜测或补全片段中没有的信息。"
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
    return messages, sources


def parse_json_payload(content: str) -> dict[str, Any]:
    """Parse a JSON object from model output (tolerates code fences / prose)."""
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("model payload is not a JSON object")
    return data


def verify_citations(
    raw_citations: Any,
    sources: list[dict[str, Any]],
    page_lookup: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Verify quotes against page text.

    ``page_lookup(doc, page) -> str`` returns the extracted page text.
    Returns (valid_citations, rejected_citations).
    """
    source_map = {s["source_id"]: s["hit"] for s in sources}
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    if not isinstance(raw_citations, list):
        return valid, rejected
    for item in raw_citations:
        if not isinstance(item, dict):
            rejected.append({"source_id": None, "quote": None, "reason": "citation is not an object"})
            continue
        sid = item.get("source_id")
        quote_raw = item.get("quote")
        if not isinstance(sid, str) or sid not in source_map:
            rejected.append(
                {"source_id": str(sid), "quote": quote_raw, "reason": "unknown source_id"}
            )
            continue
        hit = source_map[sid]
        if not isinstance(quote_raw, str):
            rejected.append({"source_id": sid, "quote": None, "reason": "quote is not a string"})
            continue
        quote = quote_raw.strip()
        if len(squash(quote)) < MIN_QUOTE_CHARS:
            rejected.append({"source_id": sid, "quote": quote, "reason": "quote too short"})
            continue
        if len(squash(quote)) > MAX_QUOTE_CHARS:
            rejected.append({"source_id": sid, "quote": quote[:120], "reason": "quote too long"})
            continue
        doc, page = hit["doc"], int(hit["page"])
        page_text = page_lookup(doc, page)
        # Match whitespace-insensitively (chunks join PDF lines with spaces),
        # then store the exact slice from the cited page text.
        exact = locate_quote(page_text, quote) if page_text else None
        if exact is None:
            rejected.append(
                {
                    "source_id": sid,
                    "quote": quote,
                    "doc": doc,
                    "page": page,
                    "reason": "quote is not a substring of cited page text",
                }
            )
            continue
        key = (doc, page, exact)
        if key in seen:
            continue
        seen.add(key)
        valid.append({"doc": doc, "page": page, "quote": exact, "source_id": sid})
    return valid, rejected


def _normalize_missing(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def answer_question(
    question: str,
    retriever: DatasheetRetriever,
    client: LLMClient,
    k: int = 5,
    model: str | None = None,
    temperature: float = 0.0,
    max_tokens: int = 4096,
    *,
    on_phase: Callable[[str, str], None] | None = None,
    cancel_event: Any | None = None,
    deadline: float | None = None,
) -> dict[str, Any]:
    """Retrieve, ask the LLM, verify citations and return a structured result.

    ``on_phase(phase, detail)`` is an optional progress callback for UIs; phases
    are reported as ``retrieve`` / ``generate`` / ``verify`` / ``done``. Callback
    errors are ignored so progress reporting never affects the answer.
    ``cancel_event`` (a ``threading.Event``) is checked at phase boundaries; a
    set event raises :class:`QuestionCancelled` before further work starts.
    ``deadline`` is an optional ``time.monotonic()`` timestamp; exceeding it
    raises :class:`QuestionDeadlineExceeded` at the same boundaries.
    """

    def check_guards() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise QuestionCancelled("question cancelled")
        if deadline is not None and time.monotonic() > deadline:
            raise QuestionDeadlineExceeded("ask deadline exceeded")

    def emit(phase: str, detail: str = "") -> None:
        if on_phase is not None:
            try:
                on_phase(phase, detail)
            except (QuestionCancelled, QuestionDeadlineExceeded):
                raise  # control signals raised by the caller's guard must not be swallowed
            except Exception:  # progress callbacks must not break QA
                pass

    started = time.perf_counter()
    check_guards()
    emit(PHASE_RETRIEVE, f"检索 top-{k} 片段")
    hits = retriever.retrieve(question, k=k)
    check_guards()
    retrieval_ms = (time.perf_counter() - started) * 1000

    def _page_lookup(doc: str, page: int) -> str:
        text = retriever.page_text(doc, page)
        if text:
            return text
        for hit in hits:
            if hit["doc"] == doc and int(hit["page"]) == int(page):
                return hit["text"]
        return ""

    base: dict[str, Any] = {
        "question": question,
        "model": model or client.settings.model,
        "hits": [
            {
                "chunk_id": h["chunk_id"],
                "doc": h["doc"],
                "page": h["page"],
                "score": h["score"],
                "citation": h["citation"],
            }
            for h in hits
        ],
        "retrieval_ms": round(retrieval_ms, 1),
    }

    if not hits:
        emit(PHASE_DONE, "未检索到相关片段")
        return {
            **base,
            "answer": REFUSAL_NO_HITS,
            "sufficient": False,
            "refused": True,
            "citations": [],
            "rejected_citations": [],
            "missing": ["retrieved context"],
            "errors": ["no_hits"],
            "parse_error": False,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
            "llm_ms": 0.0,
            "latency_ms": round(retrieval_ms, 1),
            "raw_answer": "",
        }

    emit(PHASE_GENERATE, f"检索命中 {len(hits)} 个片段，等待模型返回")
    messages, sources = build_messages(question, hits)
    try:
        llm_result = client.chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            model=model,
        )
    except Exception:
        emit(PHASE_DONE, "模型调用失败")
        raise
    check_guards()
    emit(PHASE_VERIFY, "模型已返回，校验引用原文")
    total_ms = retrieval_ms + llm_result.latency_ms
    errors: list[str] = []
    raw_answer = llm_result.content or ""
    payload: dict[str, Any]
    parse_error = False
    try:
        payload = parse_json_payload(raw_answer)
        if not isinstance(payload.get("sufficient", False), bool):
            raise ValueError("sufficient must be boolean")
        if not isinstance(payload.get("answer", ""), str):
            raise ValueError("answer must be string")
    except (json.JSONDecodeError, ValueError) as exc:
        parse_error = True
        errors.append(f"invalid_json: {exc}")
        payload = {"answer": REFUSAL_PARSE_ERROR, "sufficient": False, "citations": [], "missing": []}

    sufficient = bool(payload.get("sufficient", False))
    answer = str(payload.get("answer", "")).strip()
    missing = _normalize_missing(payload.get("missing"))
    valid_cits, rejected_cits = verify_citations(
        payload.get("citations", []), sources, _page_lookup
    )
    check_guards()
    emit(PHASE_VERIFY, f"校验完成：{len(valid_cits)} 通过 / {len(rejected_cits)} 被拒")
    for rej in rejected_cits:
        errors.append(f"rejected citation ({rej.get('source_id')}): {rej.get('reason')}")

    refused = False
    if parse_error:
        refused = True  # treat unparsable output as a safe refusal, flagged via parse_error
    elif not sufficient:
        refused = True
        if not answer:
            answer = REFUSAL_NO_CITATION
    elif not valid_cits:
        # model claimed an answer but none of its citations survived verification
        sufficient = False
        refused = True
        answer = REFUSAL_NO_CITATION
        if "verified citation" not in missing:
            missing.append("verified citation")

    emit("done", "完成")
    return {
        **base,
        "answer": answer,
        "sufficient": sufficient,
        "refused": refused and not parse_error,
        "parse_error": parse_error,
        "citations": valid_cits,
        "rejected_citations": rejected_cits,
        "missing": missing,
        "errors": errors,
        "prompt_tokens": llm_result.prompt_tokens,
        "completion_tokens": llm_result.completion_tokens,
        "cost_usd": llm_result.cost_usd,
        "llm_ms": round(llm_result.latency_ms, 1),
        "latency_ms": round(total_ms, 1),
        "raw_answer": raw_answer,
    }


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grounded datasheet QA with verified citations.")
    parser.add_argument("question", help="question text")
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--model", default=None, help="override LLM model id")
    parser.add_argument("--max-tokens", type=int, default=4096, help="completion token budget")
    parser.add_argument("--json", action="store_true", help="print raw JSON result")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        settings = load_settings()
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 2
    client = LLMClient(settings)
    retriever = DatasheetRetriever(args.index)
    try:
        result = answer_question(
            args.question,
            retriever,
            client,
            k=args.k,
            model=args.model,
            max_tokens=args.max_tokens,
        )
    except LLMError as exc:
        print(f"ERROR: LLM call failed: {exc}")
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"model: {result['model']}")
    print(f"sufficient: {result['sufficient']}  refused: {result['refused']}")
    print(f"answer: {result['answer']}")
    if result["citations"]:
        print("citations:")
        for cit in result["citations"]:
            print(f"  - {cit['doc']} p.{cit['page']}: \"{squash(cit['quote'])[:140]}\"")
    if result["missing"]:
        print("missing:", "; ".join(result["missing"]))
    if result["errors"]:
        print("errors:")
        for err in result["errors"]:
            print(f"  - {err}")
    print(
        f"tokens: prompt={result['prompt_tokens']} completion={result['completion_tokens']} "
        f"cost_usd={result['cost_usd']:.6f} latency_ms={result['latency_ms']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
