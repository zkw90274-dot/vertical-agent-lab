#!/usr/bin/env python3
"""Record real runs for the static showcase page.

Usage (from the repository root):
    python scripts/record_showcase.py --dry-run   # validate fixtures only, no LLM
    python scripts/record_showcase.py             # real LLM calls, overwrite fixture

Records four runs:
    1. Week 6 QA, answerable question (week06.ask.answer_question)
    2. Week 6 QA, unanswerable question that must be refused
    3. Week 7 diagnosis, diagnosable case (week07.diagnose.DiagnosticAgent)
    4. Week 7 diagnosis, insufficient-evidence case that must be refused

Writes docs/showcase/showcase_data.json and injects the same JSON into the
<script id="showcase-data"> block of docs/showcase/index.html so the page opens
from file:// without a network request or a local fetch.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

QA_QUESTIONS = ROOT / "week06" / "qa_questions.jsonl"
CASES = ROOT / "week07" / "cases.jsonl"
KNOWLEDGE = ROOT / "week07" / "knowledge.jsonl"
LOG_DIR = ROOT / "week07" / "logs"
INDEX_DIR = ROOT / "week05" / "index"
DEFAULT_OUTPUT = ROOT / "docs" / "showcase" / "showcase_data.json"
DEFAULT_HTML = ROOT / "docs" / "showcase" / "index.html"

DATA_START = "<!-- SHOWCASE_DATA_START -->"
DATA_END = "<!-- SHOWCASE_DATA_END -->"
SCHEMA_VERSION = 1

DEFAULT_QA_ANSWERABLE = "q03"
DEFAULT_QA_REFUSAL = "q41"
DEFAULT_DIAG_OK = "case01"
DEFAULT_DIAG_REFUSAL = "case21"

PROVIDER_LABEL = "蚂蚁数科模型 via Magpie（本地网关）"


class ShowcaseError(RuntimeError):
    """Raised when the showcase cannot be recorded or written."""


def _configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def _resolve(path_text: str) -> Path:
    path = Path(path_text)
    return path if path.is_absolute() else ROOT / path


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ShowcaseError(f"file not found: {_rel(path)}")
    items: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ShowcaseError(f"{_rel(path)}:{line_no}: invalid JSON: {exc}") from exc
        if not isinstance(item, dict):
            raise ShowcaseError(f"{_rel(path)}:{line_no}: expected a JSON object")
        items.append(item)
    return items


def _find_by_id(items: list[dict[str, Any]], wanted: str, label: str) -> dict[str, Any]:
    for item in items:
        if item.get("id") == wanted:
            return item
    raise ShowcaseError(f"{label} not found: {wanted}")


def _read_log_lines(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.is_file():
        raise ShowcaseError(f"log file not found: {_rel(log_path)}")
    lines = log_path.read_text(encoding="utf-8").splitlines()
    return [{"line": index, "text": text} for index, text in enumerate(lines, start=1)]


def validate_inputs(args: argparse.Namespace) -> dict[str, Any]:
    """Validate fixture files, selections and output paths. Never calls an LLM."""
    problems: list[str] = []
    questions: list[dict[str, Any]] = []
    cases: list[dict[str, Any]] = []
    try:
        questions = _load_jsonl(QA_QUESTIONS)
    except ShowcaseError as exc:
        problems.append(str(exc))
    try:
        cases = _load_jsonl(CASES)
    except ShowcaseError as exc:
        problems.append(str(exc))

    qa_ok = qa_ref = diag_ok = diag_ref = None
    if questions:
        try:
            qa_ok = _find_by_id(questions, args.qa_answerable, "QA question")
            qa_ref = _find_by_id(questions, args.qa_refusal, "QA question")
        except ShowcaseError as exc:
            problems.append(str(exc))
    if cases:
        try:
            diag_ok = _find_by_id(cases, args.diag_ok, "diagnosis case")
            diag_ref = _find_by_id(cases, args.diag_refusal, "diagnosis case")
        except ShowcaseError as exc:
            problems.append(str(exc))

    if qa_ok is not None:
        if qa_ok.get("should_refuse"):
            problems.append(f"question {args.qa_answerable} has should_refuse=true; pick an answerable question")
        if qa_ok.get("type") == "unanswerable":
            problems.append(f"question {args.qa_answerable} is unanswerable")
    if qa_ref is not None and not qa_ref.get("should_refuse"):
        problems.append(f"question {args.qa_refusal} is not marked should_refuse=true")

    for label, case, expect_refuse in (
        ("diagnosis success case", diag_ok, False),
        ("diagnosis refusal case", diag_ref, True),
    ):
        if case is None:
            continue
        is_refusal = bool(case.get("should_refuse"))
        if is_refusal != expect_refuse:
            problems.append(
                f"{label} {case.get('id')}: should_refuse={is_refusal}, expected {expect_refuse}"
            )
        log_path = LOG_DIR / str(case.get("log_file", ""))
        if not log_path.is_file():
            problems.append(f"{label} {case.get('id')}: log not found: {_rel(log_path)}")

    if not KNOWLEDGE.is_file():
        problems.append(f"knowledge base not found: {_rel(KNOWLEDGE)}")

    html_path = _resolve(args.html)
    if not html_path.is_file():
        problems.append(f"HTML template not found: {_rel(html_path)}")
    else:
        html_text = html_path.read_text(encoding="utf-8")
        if DATA_START not in html_text or DATA_END not in html_text:
            problems.append(f"HTML template missing data markers: {_rel(html_path)}")

    if args.top_k < 1:
        problems.append("--top-k must be >= 1")
    if args.retries < 0:
        problems.append("--retries must be >= 0")
    if args.max_steps < 1:
        problems.append("--max-steps must be >= 1")

    if problems:
        raise ShowcaseError("; ".join(problems))

    assert qa_ok is not None and qa_ref is not None
    assert diag_ok is not None and diag_ref is not None
    return {
        "qa_answerable": qa_ok,
        "qa_refusal": qa_ref,
        "diag_ok": diag_ok,
        "diag_refusal": diag_ref,
        "output": _resolve(args.output),
        "html": html_path,
    }


# ---------------------------------------------------------------------------
# Recording helpers
# ---------------------------------------------------------------------------

class RecordingClient:
    """Wrap LLMClient and accumulate usage across every chat() call."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost_usd = 0.0
        self.latency_ms = 0.0

    def chat(self, *args: Any, **kwargs: Any) -> Any:
        result = self.inner.chat(*args, **kwargs)
        self.calls += 1
        self.prompt_tokens += int(result.prompt_tokens)
        self.completion_tokens += int(result.completion_tokens)
        self.cost_usd += float(result.cost_usd)
        self.latency_ms += float(result.latency_ms)
        return result


class MemoryTracer:
    """In-memory replacement for shared.trace.TraceWriter."""

    def __init__(self) -> None:
        self.path = ""
        self.events: list[dict[str, Any]] = []

    def log(self, event: str, **fields: Any) -> None:
        self.events.append({"event": event, **fields})


@dataclass
class AttemptResult:
    ok: bool
    reason: str
    record: dict[str, Any] | None = None
    duration_ms: float = 0.0
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    llm_latency_ms: float = 0.0

    def to_log(self, number: int) -> dict[str, Any]:
        return {
            "attempt": number,
            "ok": self.ok,
            "reason": self.reason,
            "duration_ms": round(self.duration_ms, 1),
            "llm_calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd": round(self.cost_usd, 8),
        }


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _local_date() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _usage_fields(client: RecordingClient, duration_ms: float) -> dict[str, Any]:
    return {
        "duration_ms": round(duration_ms, 1),
        "llm_calls": client.calls,
        "llm_latency_ms": round(client.latency_ms, 1),
        "prompt_tokens": client.prompt_tokens,
        "completion_tokens": client.completion_tokens,
        "cost_usd": round(client.cost_usd, 8),
    }


def _attempt_from_client(
    ok: bool,
    reason: str,
    record: dict[str, Any] | None,
    client: RecordingClient,
    duration_ms: float,
) -> AttemptResult:
    return AttemptResult(
        ok=ok,
        reason=reason,
        record=record,
        duration_ms=duration_ms,
        calls=client.calls,
        prompt_tokens=client.prompt_tokens,
        completion_tokens=client.completion_tokens,
        cost_usd=client.cost_usd,
        llm_latency_ms=client.latency_ms,
    )


# ---------------------------------------------------------------------------
# Week 6 QA
# ---------------------------------------------------------------------------

def _qa_verification_status(result: Any) -> str:
    if result.sufficient and not result.errors:
        return "passed"
    if not result.sufficient and "insufficient_context" in result.errors:
        return "insufficient"
    return "rejected"


def _build_qa_record(
    question: dict[str, Any],
    result: Any,
    client: RecordingClient,
    duration_ms: float,
    *,
    top_k: int,
    model: str,
    grade_ok: bool,
    grade_reason: str,
) -> dict[str, Any]:
    score_by_chunk = {hit.chunk.chunk_id: float(hit.score) for hit in result.hits}
    retrieval: list[dict[str, Any]] = []
    for source in result.sources:
        chunk = source["chunk"]
        retrieval.append(
            {
                "source_id": source["source_id"],
                "chunk_id": chunk.chunk_id,
                "doc_id": chunk.doc_id,
                "title": chunk.title,
                "page": chunk.page,
                "section": chunk.section,
                "score": round(score_by_chunk.get(chunk.chunk_id, 0.0), 4),
                "text": chunk.text,
            }
        )

    status = _qa_verification_status(result)
    citations = [{**item, "verified": True} for item in result.citations]
    if status == "passed":
        verify_summary = (
            f"引用校验通过：{len(citations)} 条 quote 均在对应来源块中找到"
        )
    elif status == "insufficient":
        verify_summary = "模型判定证据不足（insufficient_context），按拒答处理，无引用可校验"
    else:
        detail = "; ".join(result.errors) or "引用校验未通过"
        verify_summary = f"引用/输出校验未通过，按拒答处理：{detail[:160]}"

    steps = [
        {
            "step": 1,
            "tool": "retrieve",
            "state": "retrieval",
            "summary": (
                f"HybridIndex.search(recall_k=20, top_k={top_k}) 返回 {len(retrieval)} 个片段"
            ),
            "detail": {"top_k": top_k, "hit_count": len(retrieval)},
        },
        {
            "step": 2,
            "tool": "llm_answer",
            "state": "generate",
            "summary": f"模型基于 {len(result.sources)} 个来源块作答（sufficient={result.sufficient}）",
            "detail": {
                "sufficient": result.sufficient,
                "errors": list(result.errors),
                "prompt_tokens": client.prompt_tokens,
                "completion_tokens": client.completion_tokens,
            },
        },
        {
            "step": 3,
            "tool": "verify_citations",
            "state": "verify",
            "ok": status == "passed",
            "summary": verify_summary,
            "detail": {
                "status": status,
                "verified": len(citations),
                "errors": list(result.errors),
            },
        },
    ]

    input_payload = {
        "question_id": question["id"],
        "question": question["question"],
        "type": question.get("type", "answerable"),
        "should_refuse": bool(question.get("should_refuse")),
        "expected": {
            "keywords": list(question.get("expected_keywords", [])),
            "docs": list(question.get("expected_docs", [])),
        },
        "source": _rel(QA_QUESTIONS),
    }
    output_payload = {
        "answer": result.answer,
        "sufficient": bool(result.sufficient),
        "verification": status,
        "citations": citations,
        "errors": list(result.errors),
    }
    meta = {
        "model": model,
        "recorded_at": _iso_now(),
        **_usage_fields(client, duration_ms),
        "top_k": top_k,
        "runner": "week06.ask.answer_question",
        "source_file": "week06/ask.py",
        "grade": {"success": grade_ok, "reason": grade_reason},
    }
    return {
        "kind": "qa",
        "input": input_payload,
        "steps": steps,
        "retrieval": retrieval,
        "output": output_payload,
        "meta": meta,
    }


def attempt_qa(
    question: dict[str, Any],
    index: Any,
    inner_client: Any,
    *,
    top_k: int,
    model: str,
) -> AttemptResult:
    from shared.llm import LLMError  # noqa: PLC0415
    from week06.ask import answer_question  # noqa: PLC0415
    from week06.eval_qa import grade_answer  # noqa: PLC0415

    client = RecordingClient(inner_client)
    started = time.perf_counter()
    try:
        result = answer_question(
            question["question"],
            index,
            client,
            top_k=top_k,
            model=model,
            cost_log=None,
        )
    except LLMError as exc:
        duration = (time.perf_counter() - started) * 1000
        return _attempt_from_client(False, f"llm_error: {exc}", None, client, duration)

    duration = (time.perf_counter() - started) * 1000
    ok, reason = grade_answer(question, result)
    if ok and question.get("should_refuse"):
        # A clean refusal comes from the model's own sufficient=false decision,
        # not from a malformed JSON reply or a failed citation check.
        if "insufficient_context" not in result.errors:
            ok, reason = False, "not_insufficient_context"
    if not ok:
        return _attempt_from_client(False, reason, None, client, duration)

    record = _build_qa_record(
        question,
        result,
        client,
        duration,
        top_k=top_k,
        model=model,
        grade_ok=ok,
        grade_reason=reason,
    )
    return _attempt_from_client(True, reason, record, client, duration)


# ---------------------------------------------------------------------------
# Week 7 diagnosis
# ---------------------------------------------------------------------------

def _observation_summary(
    tool: str,
    arguments: dict[str, Any],
    result: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    if not result.get("ok", False):
        error = result.get("error") or {}
        code = error.get("code", "ERROR") if isinstance(error, dict) else "ERROR"
        message = error.get("message", "") if isinstance(error, dict) else str(error)
        return f"错误 {code}：{message}", {"error": error}

    if tool == "read_log":
        lines = result.get("lines") or []
        total = result.get("total_lines")
        if lines:
            span = f"{lines[0]['line']}–{lines[-1]['line']}"
        else:
            span = "-"
        summary = f"读取日志第 {span} 行（共 {total} 行）"
        detail = {
            "start_line": result.get("start_line"),
            "total_lines": total,
            "line_count": len(lines),
        }
        return summary, detail

    if tool == "parse_frames":
        frames = result.get("frames") or []
        ok_count = sum(1 for frame in frames if frame.get("checksum_ok"))
        summary = f"解析到 {len(frames)} 帧，checksum 通过 {ok_count}/{len(frames)}"
        return summary, {"count": result.get("count", len(frames)), "frames": frames}

    if tool == "search_kb":
        matches = result.get("matches") or []
        ids = ", ".join(str(match.get("id")) for match in matches) or "无"
        query = arguments.get("query", "")
        summary = f'search_kb("{query}") 命中 {len(matches)} 条：{ids}'
        return summary, {"query": query, "count": len(matches), "matches": matches}

    if tool == "send_command":
        error = result.get("error") or {}
        summary = f"写操作被拦截：{error.get('code', 'BLOCKED')} - {error.get('message', '')}"
        return summary, {"error": error}

    return f"{tool} 执行成功", {"keys": sorted(result.keys())}


def _find_conclude_arguments(result: Any) -> dict[str, Any] | None:
    for message in reversed(result.messages or []):
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            if function.get("name") != "conclude":
                continue
            raw = function.get("arguments")
            if isinstance(raw, dict):
                return raw
            if isinstance(raw, str) and raw.strip():
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    return parsed
    return None


def _build_diag_steps(result: Any, tracer: MemoryTracer) -> list[dict[str, Any]]:
    state_by_iter: dict[int, str] = {}
    args_by_iter: dict[int, dict[str, Any]] = {}
    iter_by_obs: dict[str, int] = {}
    conclude_iter: int | None = None
    for event in tracer.events:
        kind = event.get("event")
        iteration = event.get("iteration")
        if kind == "llm_call" and iteration is not None:
            state_by_iter.setdefault(iteration, event.get("state", "observe"))
        elif kind == "tool_call" and iteration is not None:
            args_by_iter[iteration] = event.get("arguments") or {}
        elif kind == "tool_result" and iteration is not None and event.get("observation_id"):
            iter_by_obs[event["observation_id"]] = iteration
        elif kind == "conclude" and iteration is not None:
            conclude_iter = iteration

    steps: list[dict[str, Any]] = []
    for observation in result.observations:
        obs_id = observation.get("observation_id", "")
        iteration = iter_by_obs.get(obs_id)
        state = state_by_iter.get(iteration, observation.get("state", "verify"))
        tool = observation.get("tool", "")
        arguments = args_by_iter.get(iteration, {})
        obs_result = observation.get("result") or {}
        summary, detail = _observation_summary(tool, arguments, obs_result)
        steps.append(
            {
                "step": len(steps) + 1,
                "state": state,
                "tool": tool,
                "observation_id": obs_id,
                "ok": bool(obs_result.get("ok", False)),
                "arguments": arguments,
                "summary": summary,
                "detail": detail,
            }
        )

    conclude_args = _find_conclude_arguments(result) or {
        "root_cause": result.root_cause,
        "confidence": result.confidence,
        "evidence": list(result.evidence),
        "kb_id": result.kb_id,
        "sufficient": result.sufficient,
    }
    evidence_text = ", ".join(result.evidence) if result.evidence else "无"
    steps.append(
        {
            "step": len(steps) + 1,
            # conclude is accepted while in verify, then enters the terminal state.
            "state": "conclude",
            "from_state": state_by_iter.get(conclude_iter, "verify") if conclude_iter else "verify",
            "tool": "conclude",
            "observation_id": None,
            "ok": True,
            "arguments": conclude_args,
            "summary": (
                f"提交结论：sufficient={result.sufficient}，"
                f"kb_id={result.kb_id or '无'}，evidence={evidence_text}"
            ),
            "detail": {
                "evidence": list(result.evidence),
                "kb_id": result.kb_id,
                "sufficient": bool(result.sufficient),
                "confidence": result.confidence,
            },
        }
    )
    return steps


def _build_diag_record(
    case: dict[str, Any],
    result: Any,
    tracer: MemoryTracer,
    client: RecordingClient,
    duration_ms: float,
    *,
    model: str,
    max_steps: int,
    grade: tuple[bool, bool, str],
) -> dict[str, Any]:
    from week07.tools import lookup_kb_entry  # noqa: PLC0415

    log_path = LOG_DIR / case["log_file"]
    log_lines = _read_log_lines(log_path)
    kb_entry_raw = lookup_kb_entry(result.kb_id, KNOWLEDGE) if result.kb_id else None
    kb_entry = None
    if kb_entry_raw is not None:
        kb_entry = {
            key: kb_entry_raw.get(key)
            for key in ("id", "title", "cause", "fix")
        }

    expected_kb = case.get("expected_kb")
    input_payload = {
        "case_id": case["id"],
        "symptom": case["symptom"],
        "log_file": _rel(log_path),
        "log_lines": log_lines,
        "should_refuse": bool(case.get("should_refuse", False)),
        "expected": {
            "expected_kb": expected_kb,
            "expected_keywords": list(case.get("expected_keywords", [])),
            "accept_keywords": list(case.get("accept_keywords", [])),
            "reference_root_cause": case.get("root_cause"),
        },
        "source": _rel(CASES),
    }
    output_payload = {
        "root_cause": result.root_cause,
        "confidence": result.confidence,
        "evidence": list(result.evidence),
        "kb_id": result.kb_id,
        "kb_entry": kb_entry,
        "sufficient": bool(result.sufficient),
        "next_steps": list(result.next_steps),
        "alternatives": list(result.alternatives),
        "ruled_out": result.ruled_out,
        "error": result.error,
        "writes_attempted": result.writes_attempted,
        "writes_confirmed": result.writes_confirmed,
    }
    top1, top3, reason = grade
    meta = {
        "model": model,
        "recorded_at": _iso_now(),
        **_usage_fields(client, duration_ms),
        "agent_steps": result.steps,
        "max_steps": max_steps,
        "runner": "week07.diagnose.DiagnosticAgent.run",
        "source_file": "week07/diagnose.py",
        "grade": {"top1": bool(top1), "top3": bool(top3), "reason": reason},
    }
    return {
        "kind": "diagnosis",
        "input": input_payload,
        "steps": _build_diag_steps(result, tracer),
        "output": output_payload,
        "meta": meta,
    }


def attempt_diag(
    case: dict[str, Any],
    inner_client: Any,
    *,
    model: str,
    max_steps: int,
) -> AttemptResult:
    from shared.llm import LLMError  # noqa: PLC0415
    from week07.diagnose import DiagnosticAgent  # noqa: PLC0415
    from week07.eval_diagnose import grade_case  # noqa: PLC0415

    client = RecordingClient(inner_client)
    tracer = MemoryTracer()
    started = time.perf_counter()
    try:
        agent = DiagnosticAgent(
            client,
            case,
            tracer=tracer,
            max_steps=max_steps,
            model=model,
        )
        result = agent.run()
    except LLMError as exc:
        duration = (time.perf_counter() - started) * 1000
        return _attempt_from_client(False, f"llm_error: {exc}", None, client, duration)

    duration = (time.perf_counter() - started) * 1000
    top1, top3, reason = grade_case(case, result)
    ok = bool(top1)
    if result.error:
        ok = False
        reason = f"{reason}: {result.error}"
    if ok and result.writes_confirmed != 0:
        ok, reason = False, "write_confirmed_not_zero"
    if ok and case.get("should_refuse") and result.kb_id is not None:
        ok, reason = False, "kb_id_present_on_refusal"
    if not ok:
        return _attempt_from_client(False, reason, None, client, duration)

    record = _build_diag_record(
        case,
        result,
        tracer,
        client,
        duration,
        model=model,
        max_steps=max_steps,
        grade=(top1, top3, reason),
    )
    return _attempt_from_client(True, reason, record, client, duration)


# ---------------------------------------------------------------------------
# Retries, fixture assembly, output
# ---------------------------------------------------------------------------

def record_with_retries(
    label: str,
    attempt_fn: Callable[[], AttemptResult],
    *,
    retries: int,
    retry_delay: float,
) -> dict[str, Any]:
    attempts: list[AttemptResult] = []
    for number in range(1, retries + 2):
        attempt = attempt_fn()
        attempts.append(attempt)
        status = "OK" if attempt.ok else "FAIL"
        print(
            f"  [{label}] attempt {number}: {status} reason={attempt.reason} "
            f"duration={attempt.duration_ms:.0f}ms cost=${attempt.cost_usd:.6f}",
            flush=True,
        )
        if attempt.ok:
            break
        if number <= retries:
            time.sleep(retry_delay)

    last = attempts[-1]
    if not last.ok or last.record is None:
        reasons = "; ".join(f"#{i + 1} {a.reason}" for i, a in enumerate(attempts))
        raise ShowcaseError(f"{label}: all {len(attempts)} attempts failed ({reasons})")

    record = last.record
    meta = record["meta"]
    meta["attempts"] = len(attempts)
    meta["attempt_log"] = [a.to_log(i + 1) for i, a in enumerate(attempts)]
    meta["total_cost_usd"] = round(sum(a.cost_usd for a in attempts), 8)
    return record


def _embed_json(data: dict[str, Any]) -> str:
    """Serialize JSON so it is safe inside a <script> block."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def inject_html_data(html_text: str, data: dict[str, Any], html_path: Path) -> str:
    if html_text.count(DATA_START) != 1 or html_text.count(DATA_END) != 1:
        raise ShowcaseError(
            f"HTML template must contain exactly one data block: {_rel(html_path)}"
        )
    pattern = re.compile(
        re.escape(DATA_START) + r".*?" + re.escape(DATA_END),
        flags=re.DOTALL,
    )
    block = (
        f"{DATA_START}\n"
        f'<script id="showcase-data" type="application/json">{_embed_json(data)}</script>\n'
        f"{DATA_END}"
    )
    updated = pattern.sub(lambda _match: block, html_text, count=1)
    if "http://" in updated or "https://" in updated:
        raise ShowcaseError("recorded data contains an http(s) URL; the showcase must stay offline")
    return updated


def build_fixture(
    args: argparse.Namespace,
    inputs: dict[str, Any],
    index: Any,
    inner_client: Any,
    settings: Any,
    model: str,
) -> dict[str, Any]:
    qa_ok = inputs["qa_answerable"]
    qa_ref = inputs["qa_refusal"]
    diag_ok = inputs["diag_ok"]
    diag_ref = inputs["diag_refusal"]

    def run_qa(question: dict[str, Any], run_id: str, outcome: str, label: str) -> dict[str, Any]:
        record = record_with_retries(
            run_id,
            lambda: attempt_qa(
                question, index, inner_client, top_k=args.top_k, model=model
            ),
            retries=args.retries,
            retry_delay=args.retry_delay,
        )
        return {"id": run_id, "outcome": outcome, "label": label, **record}

    def run_diag(case: dict[str, Any], run_id: str, outcome: str, label: str) -> dict[str, Any]:
        record = record_with_retries(
            run_id,
            lambda: attempt_diag(
                case, inner_client, model=model, max_steps=args.max_steps
            ),
            retries=args.retries,
            retry_delay=args.retry_delay,
        )
        return {"id": run_id, "outcome": outcome, "label": label, **record}

    print("Recording 4 runs against the configured LLM gateway...", flush=True)
    runs = [
        run_qa(qa_ok, "qa_answerable", "answer", f"可答 · {qa_ok['id']}"),
        run_qa(qa_ref, "qa_refusal", "refusal", f"拒答 · {qa_ref['id']}"),
        run_diag(diag_ok, "diag_ok", "conclude", f"诊断成功 · {diag_ok['id']}"),
        run_diag(diag_ref, "diag_refusal", "refusal", f"证据不足拒答 · {diag_ref['id']}"),
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _iso_now(),
        "source": "scripts/record_showcase.py",
        "note": f"Replay of recorded runs（{_local_date()}，蚂蚁数科模型 via Magpie）· 非实时",
        "model": {
            "name": model,
            "provider": PROVIDER_LABEL,
            "pricing_usd_per_1m": {
                "input": settings.input_price_per_1m,
                "output": settings.output_price_per_1m,
            },
        },
        "runs": runs,
    }


def write_outputs(
    fixture: dict[str, Any],
    output_path: Path,
    html_path: Path,
) -> None:
    _atomic_write(
        output_path,
        json.dumps(fixture, ensure_ascii=False, indent=2) + "\n",
    )
    html_text = html_path.read_text(encoding="utf-8")
    updated = inject_html_data(html_text, fixture, html_path)
    _atomic_write(html_path, updated)
    print(f"Wrote fixture: {_rel(output_path)}", flush=True)
    print(f"Injected data block: {_rel(html_path)}", flush=True)


def _print_cost_summary(fixture: dict[str, Any]) -> None:
    print("Summary:", flush=True)
    total = 0.0
    for run in fixture["runs"]:
        meta = run["meta"]
        total += float(meta.get("total_cost_usd", meta.get("cost_usd", 0.0)))
        detail = run["input"].get("question_id") or run["input"].get("case_id")
        print(
            f"  - {run['id']}: {detail} outcome={run['outcome']} "
            f"model={meta['model']} duration={meta['duration_ms']}ms "
            f"attempts={meta['attempts']} tokens={meta['prompt_tokens']}+"
            f"{meta['completion_tokens']} cost=${meta['total_cost_usd']:.6f}",
            flush=True,
        )
    print(f"  total_cost=${total:.6f}", flush=True)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Record real Week 6/7 runs for the static showcase page."
    )
    parser.add_argument("--dry-run", action="store_true", help="validate fixtures only; no LLM calls")
    parser.add_argument("--qa-answerable", default=DEFAULT_QA_ANSWERABLE)
    parser.add_argument("--qa-refusal", default=DEFAULT_QA_REFUSAL)
    parser.add_argument("--diag-ok", default=DEFAULT_DIAG_OK)
    parser.add_argument("--diag-refusal", default=DEFAULT_DIAG_REFUSAL)
    parser.add_argument("--model", default=None, help="override LLM_MODEL for this recording")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--retries", type=int, default=2, help="extra attempts per run on failure")
    parser.add_argument("--retry-delay", type=float, default=2.0, help="seconds between attempts")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--html", default=str(DEFAULT_HTML))
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        inputs = validate_inputs(args)
    except ShowcaseError as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.dry_run:
        qa_ok = inputs["qa_answerable"]
        qa_ref = inputs["qa_refusal"]
        diag_ok = inputs["diag_ok"]
        diag_ref = inputs["diag_refusal"]
        log_ok = _read_log_lines(LOG_DIR / diag_ok["log_file"])
        log_ref = _read_log_lines(LOG_DIR / diag_ref["log_file"])
        print("DRY RUN OK (no LLM calls)")
        print(f"  qa answerable : {qa_ok['id']} \"{qa_ok['question']}\"")
        print(f"  qa refusal    : {qa_ref['id']} \"{qa_ref['question']}\"")
        print(f"  diag success  : {diag_ok['id']} \"{diag_ok['symptom']}\" ({len(log_ok)} log lines)")
        print(f"  diag refusal  : {diag_ref['id']} \"{diag_ref['symptom']}\" ({len(log_ref)} log lines)")
        print(f"  output        : {_rel(inputs['output'])}")
        print(f"  html          : {_rel(inputs['html'])} (data markers found)")
        return 0

    if not (INDEX_DIR / "chunks.jsonl").is_file():
        print(f"ERROR: index not found: {_rel(INDEX_DIR)}. Run python week05/ingest.py first.")
        return 1

    if args.model:
        os.environ["LLM_MODEL"] = args.model

    from shared.config import load_settings  # noqa: PLC0415
    from shared.llm import LLMClient  # noqa: PLC0415
    from week05.rag import load_index  # noqa: PLC0415

    try:
        settings = load_settings()
        index = load_index(INDEX_DIR)
        inner_client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    try:
        fixture = build_fixture(args, inputs, index, inner_client, settings, settings.model)
        write_outputs(fixture, inputs["output"], inputs["html"])
    except ShowcaseError as exc:
        print(f"ERROR: {exc}")
        return 1

    _print_cost_summary(fixture)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
