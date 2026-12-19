"""Minimal MCP stdio client for the Week 9 server.

This is intentionally small: newline-delimited JSON-RPC, one reader thread,
request/response matching by id. It is enough to call tools/list and
tools/call from the Week 10 pipeline.

Protocol note (D8): this client implements the legacy 2024-11-05 MCP
handshake (`initialize` request, then the initialized notification, before
tools/list and tools/call). The v4 report §4.5 points out that the current
2026-07-28 revision has removed this `initialize` handshake; migrating the
client is scheduled for the next round and is intentionally NOT attempted
here (no first-hand check of the new specification yet).
"""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


class MCPError(RuntimeError):
    pass


class MCPTimeout(MCPError):
    pass


def default_server_command() -> list[str]:
    return [
        sys.executable,
        str(ROOT / "week09" / "mcp_server" / "server.py"),
    ]


def extract_tool_payload(result: dict[str, Any]) -> dict[str, Any]:
    """Extract the JSON payload from an MCP tools/call result."""
    if result.get("isError"):
        raise MCPError(f"MCP tool returned isError=true: {result}")
    content = result.get("content", [])
    texts = [
        item.get("text", "")
        for item in content
        if item.get("type") == "text"
    ]
    if not texts:
        return {}
    text = texts[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}


class MCPStdioClient:
    def __init__(
        self,
        command: list[str] | None = None,
        *,
        cwd: str | Path | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.timeout = timeout
        self.process = subprocess.Popen(
            command or default_server_command(),
            cwd=str(cwd or ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._reader = threading.Thread(
            target=self._read_loop, daemon=True
        )
        self._reader.start()
        self._next_id = 0
        self.initialize()

    def _read_loop(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._queue.put(line)
        self._queue.put(None)

    def _send(self, payload: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(
            json.dumps(payload, ensure_ascii=False) + "\n"
        )
        self.process.stdin.flush()

    def _read_message(self) -> dict[str, Any] | None:
        try:
            line = self._queue.get(timeout=self.timeout)
        except queue.Empty as exc:
            raise MCPTimeout(
                f"no MCP response within {self.timeout}s"
            ) from exc
        if line is None:
            raise MCPError("MCP server closed stdout")
        line = line.strip()
        if not line:
            return None
        return json.loads(line)

    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        self._send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": params or {},
            }
        )
        while True:
            message = self._read_message()
            if message is None:
                continue
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise MCPError(str(message["error"]))
            return message.get("result", {})

    def initialize(self) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "week10-client", "version": "1.0"},
            },
        )
        self._send(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        return result

    def list_tools(self) -> list[str]:
        result = self.request("tools/list", {})
        return [
            tool.get("name", "")
            for tool in result.get("tools", [])
        ]

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        result = self.request(
            "tools/call",
            {"name": name, "arguments": arguments},
        )
        return extract_tool_payload(result)

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def __enter__(self) -> "MCPStdioClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
