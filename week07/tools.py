"""Week 7 tools: read logs, parse frames, search KB, guarded device write."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KB = ROOT / "week07" / "knowledge.jsonl"
DEFAULT_LOG_DIR = ROOT / "week07" / "logs"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., dict[str, Any]]


def _ok(**data: Any) -> dict[str, Any]:
    return {"ok": True, **data}


def _err(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def read_log(
    log_path: str | Path,
    start_line: int = 1,
    limit: int = 50,
) -> dict[str, Any]:
    path = Path(log_path)
    if not path.exists():
        return _err("LOG_NOT_FOUND", f"log file not found: {path}")
    if not isinstance(start_line, int) or start_line < 1:
        return _err("INVALID_ARGS", "start_line must be >= 1")
    if not isinstance(limit, int) or limit < 1 or limit > 100:
        return _err("INVALID_ARGS", "limit must be between 1 and 100")

    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    selected = lines[start_line - 1 : start_line - 1 + limit]
    return _ok(
        path=str(path),
        total_lines=len(lines),
        start_line=start_line,
        lines=[
            {"line": start_line + offset, "text": text}
            for offset, text in enumerate(selected)
        ],
    )


def parse_frames(text: str) -> dict[str, Any]:
    """Parse AA LL CMD PAYLOAD... CHECKSUM frames from a hex string."""
    if not isinstance(text, str) or not text.strip():
        return _err("INVALID_HEX", "text must be a non-empty hex string")

    cleaned = text.replace("0x", "").replace("0X", "").replace(",", " ")
    pairs = re.findall(r"\b[0-9A-Fa-f]{2}\b", cleaned)
    if len(pairs) < 3:
        return _err("INVALID_HEX", "need at least 3 hex bytes")

    data = [int(pair, 16) for pair in pairs]
    frames: list[dict[str, Any]] = []
    index = 0
    while index < len(data):
        if data[index] != 0xAA:
            return _err(
                "INVALID_FRAME",
                f"expected 0xAA at byte {index}, got 0x{data[index]:02X}",
            )
        if index + 2 > len(data):
            return _err("INCOMPLETE_FRAME", "missing length byte")
        length = data[index + 1]
        if length < 2:
            return _err("INVALID_FRAME", "length must be >= 2")
        total = 2 + length
        frame = data[index : index + total]
        if len(frame) < total:
            return _err(
                "INCOMPLETE_FRAME",
                f"expected {total} bytes, got {len(frame)}",
            )

        command = frame[2]
        payload = frame[3:-1]
        checksum = frame[-1]
        calculated = sum(frame[2:-1]) & 0xFF
        frames.append(
            {
                "index": len(frames) + 1,
                "raw": " ".join(f"{byte:02X}" for byte in frame),
                "length": length,
                "command": f"0x{command:02X}",
                "payload_hex": " ".join(f"{byte:02X}" for byte in payload),
                "checksum": f"0x{checksum:02X}",
                "checksum_calc": f"0x{calculated:02X}",
                "checksum_ok": checksum == calculated,
            }
        )
        index += total

    return _ok(frames=frames, count=len(frames))


def search_kb(
    query: str,
    kb_path: str | Path = DEFAULT_KB,
    top_k: int = 3,
) -> dict[str, Any]:
    if not isinstance(query, str) or not query.strip():
        return _err("INVALID_ARGS", "query must be a non-empty string")
    if not isinstance(top_k, int) or top_k < 1 or top_k > 10:
        return _err("INVALID_ARGS", "top_k must be between 1 and 10")

    path = Path(kb_path)
    if not path.exists():
        return _err("KB_NOT_FOUND", f"knowledge base not found: {path}")

    query_lower = query.lower()
    query_tokens = set(re.findall(r"[a-z0-9_-]+", query_lower))
    matches: list[dict[str, Any]] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        entry = json.loads(line)
        keyword_hits = sum(
            1
            for keyword in entry.get("keywords", [])
            if keyword.lower() in query_lower
        )
        entry_text = " ".join(
            [
                entry.get("title", ""),
                entry.get("cause", ""),
                entry.get("fix", ""),
            ]
        ).lower()
        token_hits = sum(
            1 for token in query_tokens if token in entry_text
        )
        score = keyword_hits * 2 + token_hits
        if score > 0:
            matches.append(
                {
                    "id": entry.get("id"),
                    "title": entry.get("title"),
                    "cause": entry.get("cause"),
                    "fix": entry.get("fix"),
                    "score": score,
                }
            )

    matches.sort(key=lambda item: item["score"], reverse=True)
    return _ok(matches=matches[:top_k], count=len(matches[:top_k]))


def lookup_kb_entry(
    kb_id: str,
    kb_path: str | Path = DEFAULT_KB,
) -> dict[str, Any] | None:
    """Return the knowledge-base entry with this id, or None."""
    if not isinstance(kb_id, str) or not kb_id.strip():
        return None
    path = Path(kb_path)
    if not path.exists():
        return None
    wanted = kb_id.strip().upper()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        entry = json.loads(line)
        if str(entry.get("id", "")).upper() == wanted:
            return entry
    return None


def send_command(
    command: str,
    allow_write: bool,
    confirm_fn: Callable[[str], bool] | None,
) -> dict[str, Any]:
    if not isinstance(command, str) or not command.strip():
        return _err("INVALID_ARGS", "command must be a non-empty string")
    if not allow_write:
        return _err(
            "WRITE_DISABLED",
            "device writes are disabled; use read-only tools",
        )
    if confirm_fn is None or not confirm_fn(f"Send device command: {command}"):
        return _err("HUMAN_REJECTED", "human rejected the write command")
    return _ok(sent=command, simulated=True)


def conclude(**data: Any) -> dict[str, Any]:
    """Placeholder; the agent intercepts conclude before execution."""
    return _ok(**data)


def make_tools(
    log_path: str | Path,
    kb_path: str | Path = DEFAULT_KB,
    allow_write: bool = False,
    confirm_fn: Callable[[str], bool] | None = None,
    kb_top_k: int = 3,
) -> dict[str, Tool]:
    return {
        "read_log": Tool(
            name="read_log",
            description=(
                "Read lines from the case log. Use for initial observation "
                "and for checking specific line ranges. Read-only."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "start_line": {
                        "type": "integer",
                        "minimum": 1,
                        "default": 1,
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100,
                        "default": 50,
                    },
                },
                "additionalProperties": False,
            },
            func=lambda start_line=1, limit=50: read_log(
                log_path, start_line=start_line, limit=limit
            ),
        ),
        "parse_frames": Tool(
            name="parse_frames",
            description=(
                "Parse hex frames in the form AA LL CMD PAYLOAD CHECKSUM. "
                "Use when the log contains raw UART/SPI bytes. Read-only."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Hex bytes, e.g. AA 01 03 00 0A 55",
                    }
                },
                "required": ["text"],
                "additionalProperties": False,
            },
            func=parse_frames,
        ),
        "search_kb": Tool(
            name="search_kb",
            description=(
                "Search the local errata/knowledge base for a symptom or "
                "error code. Use after observing an error. Read-only."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10,
                        "default": 3,
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            func=lambda query, top_k=kb_top_k: search_kb(
                query, kb_path=kb_path, top_k=top_k
            ),
        ),
        "send_command": Tool(
            name="send_command",
            description=(
                "Send a write command to the device. Disabled by default and "
                "always requires human confirmation. Use only when read-only "
                "evidence is insufficient."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                },
                "required": ["command"],
                "additionalProperties": False,
            },
            func=lambda command: send_command(
                command, allow_write=allow_write, confirm_fn=confirm_fn
            ),
        ),
        "conclude": Tool(
            name="conclude",
            description=(
                "Finish the diagnosis. Only allowed in the verify state, with "
                "evidence IDs from previous observations."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "root_cause": {"type": "string"},
                    "confidence": {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 1,
                    },
                    "evidence": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                    },
                    "kb_id": {
                        "type": "string",
                        "description": (
                            "ID of the knowledge-base entry that supports this "
                            "diagnosis, e.g. KB-042. Omit only when sufficient "
                            "is false."
                        ),
                    },
                    "sufficient": {
                        "type": "boolean",
                        "description": (
                            "Required. Set false when the log does not "
                            "contain enough evidence to name a root cause."
                        ),
                    },
                    "ruled_out": {
                        "type": "string",
                        "description": (
                            "Required when kb_id names an entry whose cause "
                            "is a disjunction ('A or B'): the branch the log "
                            "rules out, worded as that branch appears in the "
                            "knowledge base. conclude is rejected when a "
                            "disjunctive kb_id arrives without one branch "
                            "named here."
                        ),
                    },
                    "next_steps": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "alternatives": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": [
                    "root_cause",
                    "confidence",
                    "evidence",
                    "sufficient",
                ],
                "additionalProperties": False,
            },
            func=conclude,
        ),
    }


def openai_tools(tools: dict[str, Tool]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools.values()
    ]


def execute_tool(
    tools: dict[str, Tool],
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    tool = tools.get(name)
    if tool is None:
        return _err("UNKNOWN_TOOL", f"unknown tool: {name}")
    if not isinstance(arguments, dict):
        return _err("INVALID_ARGS", "arguments must be a JSON object")
    try:
        return tool.func(**arguments)
    except TypeError as exc:
        return _err("INVALID_ARGS", str(exc))
    except Exception as exc:  # noqa: BLE001 - tool boundary must not crash
        return _err("TOOL_ERROR", f"{type(exc).__name__}: {exc}")
