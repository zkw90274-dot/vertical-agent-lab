"""Week 3 tools with explicit schemas and sandboxed file access.

Each tool documents five things:
1. name
2. description: when to use / when NOT to use
3. parameters: JSON schema with types and ranges
4. return: a JSON-serializable dict, always with an "ok" field
5. errors: stable error codes such as UNKNOWN_TOOL / INVALID_ARGS
"""

from __future__ import annotations

import ast
import operator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SANDBOX = ROOT / "data" / "raw"
TEXT_SUFFIXES = {".txt", ".md", ".log", ".csv", ".json"}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., dict[str, Any]]


def _ok(**data: Any) -> dict[str, Any]:
    return {"ok": True, **data}


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_node(node: ast.AST) -> int | float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent too large")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    raise ValueError("unsupported expression")


def _safe_eval(expression: str) -> int | float:
    if not isinstance(expression, str):
        raise TypeError("expression must be a string")
    if len(expression) > 200:
        raise ValueError("expression too long")
    tree = ast.parse(expression, mode="eval")
    return _eval_node(tree)


def calculator(expression: str) -> dict[str, Any]:
    """Evaluate basic arithmetic. Never uses eval()."""
    try:
        value = _safe_eval(expression)
    except ZeroDivisionError:
        return _error("DIVISION_BY_ZERO", "Division by zero")
    except (SyntaxError, ValueError) as exc:
        return _error("INVALID_EXPRESSION", str(exc))
    return _ok(value=float(value))


def current_time() -> dict[str, Any]:
    """Return current UTC and local time."""
    now_utc = datetime.now(timezone.utc)
    local = now_utc.astimezone()
    return _ok(
        utc=now_utc.isoformat(),
        local=local.isoformat(),
        timezone=local.tzname() or "local",
    )


def search_files(
    query: str,
    scope: str = "",
    max_results: int = 5,
    sandbox: str | Path | None = None,
) -> dict[str, Any]:
    """Search text files inside a sandbox directory, never outside it."""
    if not isinstance(query, str) or not query.strip():
        return _error("INVALID_ARGS", "query must be a non-empty string")
    if not isinstance(scope, str):
        return _error("INVALID_ARGS", "scope must be a string")
    if not isinstance(max_results, int) or isinstance(max_results, bool):
        return _error("INVALID_ARGS", "max_results must be an integer")
    if max_results < 1 or max_results > 20:
        return _error("INVALID_ARGS", "max_results must be between 1 and 20")

    root = Path(sandbox or DEFAULT_SANDBOX).resolve()
    target = (root / scope).resolve()
    if target != root and root not in target.parents:
        return _error(
            "PATH_OUTSIDE_SANDBOX",
            f"scope escapes the sandbox: {scope!r}",
        )
    if not target.exists():
        return _ok(matches=[], count=0, note="scope does not exist")

    matches: list[dict[str, Any]] = []
    needle = query.lower()
    for path in sorted(target.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                matches.append(
                    {
                        "file": path.relative_to(root).as_posix(),
                        "line": line_no,
                        "text": line.strip()[:200],
                    }
                )
                if len(matches) >= max_results:
                    return _ok(matches=matches, count=len(matches))
    return _ok(matches=matches, count=len(matches))


TOOLS: dict[str, Tool] = {
    "calculator": Tool(
        name="calculator",
        description=(
            "Evaluate a basic arithmetic expression with + - * / ** % and "
            "parentheses. Use for numeric calculations. Do NOT use for "
            "symbolic math, unit conversion, or data lookup."
        ),
        parameters={
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Arithmetic expression, e.g. (4.5*3)/2",
                }
            },
            "required": ["expression"],
            "additionalProperties": False,
        },
        func=calculator,
    ),
    "current_time": Tool(
        name="current_time",
        description=(
            "Return the current UTC and local time. Use when the user asks "
            "for the current date or time. Do NOT use for converting arbitrary "
            "timestamps or time zones."
        ),
        parameters={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        func=current_time,
    ),
    "search_files": Tool(
        name="search_files",
        description=(
            "Search text files inside the local sandbox. Use for local notes, "
            "logs, and small text datasets. Do NOT use for web search, PDFs, "
            "or files outside the sandbox."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Case-insensitive text to find",
                },
                "scope": {
                    "type": "string",
                    "description": (
                        "Relative subdirectory inside the sandbox; "
                        "default is the sandbox root"
                    ),
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 5,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        func=search_files,
    ),
}


def openai_tools(tools: dict[str, Tool] | None = None) -> list[dict[str, Any]]:
    """Return OpenAI-compatible tool definitions."""
    selected = tools or TOOLS
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in selected.values()
    ]


def execute_tool(
    name: str,
    arguments: dict[str, Any],
    sandbox: str | Path | None = None,
) -> dict[str, Any]:
    """Execute a tool and always return a JSON-serializable dict."""
    tool = TOOLS.get(name)
    if tool is None:
        return _error("UNKNOWN_TOOL", f"Unknown tool: {name}")
    if not isinstance(arguments, dict):
        return _error("INVALID_ARGS", "arguments must be a JSON object")

    try:
        if tool.name == "search_files":
            return tool.func(**arguments, sandbox=sandbox)
        return tool.func(**arguments)
    except TypeError as exc:
        return _error("INVALID_ARGS", str(exc))
    except Exception as exc:  # noqa: BLE001 - tool boundary must not crash
        return _error("TOOL_ERROR", f"{type(exc).__name__}: {exc}")
