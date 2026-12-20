"""Week 9 MCP server: exposes guarded datasheet/log tools.

Run from the repository root:
    pip install -r requirements-mcp.txt
    python week09/mcp_server/server.py

The server speaks the stateless MCP 2026-07-28 revision over stdio
(``server/discover``; every request carries protocol version and client
capabilities in ``params._meta``; results carry ``resultType``). The
official SDK (mcp 2.4.0) also answers the legacy 2024-11-05 initialize
handshake for older clients. All tools go through week09.guardrails:
allowlist, argument validation, rate limit, audit log, dry-run.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    # MCP 1.x exposes FastMCP; MCP 2.x renamed it to MCPServer.
    try:
        from mcp.server.fastmcp import FastMCP as MCPServer
    except ImportError:
        from mcp.server.mcpserver import MCPServer
except ImportError as exc:  # pragma: no cover - environment dependent
    raise SystemExit(
        "MCP SDK is not installed. Run: "
        "pip install -r requirements-mcp.txt"
    ) from exc

from week09.guardrails import Guardrails, policy_from_env  # noqa: E402

mcp = MCPServer("vertical-agent-lab")
guardrails = Guardrails(policy_from_env())


@mcp.tool()
def search_datasheet(
    query: str,
    top_k: int = 5,
    doc_prefix: str = "",
) -> dict:
    """Search the local datasheet index. Read-only."""
    return guardrails.call(
        "search_datasheet",
        {
            "query": query,
            "top_k": top_k,
            "doc_prefix": doc_prefix,
        },
    )


@mcp.tool()
def read_serial_log(
    case_id: str,
    start_line: int = 1,
    limit: int = 50,
) -> dict:
    """Read a whitelisted serial log case. Read-only."""
    return guardrails.call(
        "read_serial_log",
        {
            "case_id": case_id,
            "start_line": start_line,
            "limit": limit,
        },
    )


@mcp.tool()
def device_command(
    command: str,
    dry_run: bool = True,
    confirm_token: str | None = None,
) -> dict:
    """Simulate a device command. Real writes are disabled by default."""
    return guardrails.call(
        "device_command",
        {
            "command": command,
            "dry_run": dry_run,
            "confirm_token": confirm_token,
        },
    )


if __name__ == "__main__":
    mcp.run()
