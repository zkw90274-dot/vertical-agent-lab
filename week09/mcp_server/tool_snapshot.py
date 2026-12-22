"""Tool-metadata snapshot for the Week 9 MCP server.

Tool descriptions are model-visible instructions and therefore part of the
security boundary (a changed description is a classic tool-poisoning / rug-pull
vector). This module extracts tool names, descriptions, parameter schemas and
return annotations from ``server.py`` with ``ast`` (no MCP SDK needed) and
compares a hash against the committed snapshot.

Run from the repository root:
    python week09/mcp_server/tool_snapshot.py          # check (exit 1 on drift)
    python week09/mcp_server/tool_snapshot.py --write  # review the diff, then update
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
from typing import Any

SERVER_PATH = Path(__file__).resolve().parent / "server.py"
SNAPSHOT_PATH = Path(__file__).resolve().parent / "tools_snapshot.json"


def _unparse(node: ast.AST | None) -> str | None:
    return None if node is None else ast.unparse(node)


def _is_tool_decorator(node: ast.AST) -> bool:
    if isinstance(node, ast.Call):
        node = node.func
    return isinstance(node, ast.Attribute) and node.attr == "tool"


def extract_tools(server_path: str | Path = SERVER_PATH) -> list[dict[str, Any]]:
    """Return tool metadata in stable name order (AST only, never executes the server)."""
    source = Path(server_path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    tools: list[dict[str, Any]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(_is_tool_decorator(dec) for dec in node.decorator_list):
            continue
        positional = node.args.args
        defaults = node.args.defaults
        required_count = len(positional) - len(defaults)
        parameters: list[dict[str, Any]] = []
        for index, arg in enumerate(positional):
            parameter: dict[str, Any] = {
                "name": arg.arg,
                "annotation": _unparse(arg.annotation),
                "required": index < required_count,
            }
            if index >= required_count:
                parameter["default"] = _unparse(defaults[index - required_count])
            parameters.append(parameter)
        for kwarg, default in zip(node.args.kwonlyargs, node.args.kw_defaults, strict=False):
            parameters.append(
                {
                    "name": kwarg.arg,
                    "annotation": _unparse(kwarg.annotation),
                    "required": default is None,
                    **({"default": _unparse(default)} if default is not None else {}),
                }
            )
        tools.append(
            {
                "name": node.name,
                "description": ast.get_docstring(node) or "",
                "parameters": parameters,
                "returns": _unparse(node.returns),
            }
        )
    return sorted(tools, key=lambda item: item["name"])


def _digest(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_snapshot(server_path: str | Path = SERVER_PATH) -> dict[str, Any]:
    tools = []
    for tool in extract_tools(server_path):
        tools.append({**tool, "sha256": _digest(tool)})
    return {
        "note": (
            "Tool metadata is part of the security boundary. Review any change "
            "to descriptions or schemas before updating this snapshot."
        ),
        "server": "week09/mcp_server/server.py",
        "tools": tools,
        "combined_sha256": _digest([tool["sha256"] for tool in tools]),
    }


def diff_snapshot(current: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Human-readable drift lines between two snapshots."""
    drift: list[str] = []
    current_by_name = {tool["name"]: tool for tool in current.get("tools", [])}
    expected_by_name = {tool["name"]: tool for tool in expected.get("tools", [])}
    for name in sorted(set(current_by_name) | set(expected_by_name)):
        if name not in expected_by_name:
            drift.append(f"new tool: {name}")
        elif name not in current_by_name:
            drift.append(f"removed tool: {name}")
        elif current_by_name[name]["sha256"] != expected_by_name[name]["sha256"]:
            drift.append(f"changed tool metadata: {name}")
    if not drift and current.get("combined_sha256") != expected.get("combined_sha256"):
        drift.append("combined_sha256 differs")
    return drift


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check MCP tool metadata against the committed snapshot.")
    parser.add_argument("--write", action="store_true", help="overwrite the snapshot after review")
    args = parser.parse_args(argv)
    current = build_snapshot()
    if args.write:
        SNAPSHOT_PATH.write_text(
            json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Wrote {SNAPSHOT_PATH} (combined {current['combined_sha256'][:12]})")
        return 0
    if not SNAPSHOT_PATH.exists():
        print(f"Snapshot missing: {SNAPSHOT_PATH}. Run with --write after review.")
        return 1
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    drift = diff_snapshot(current, expected)
    if drift:
        print("Tool metadata drifted (review before accepting):")
        for line in drift:
            print(f"  - {line}")
        return 1
    print(f"OK: {len(current['tools'])} MCP tools match the committed snapshot.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
