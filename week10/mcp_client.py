"""Minimal MCP stdio client for the Week 9 server (protocol 2026-07-28).

The 2026-07-28 revision makes MCP stateless:

- no ``initialize`` / ``notifications/initialized`` handshake;
- every request carries its protocol version and client capabilities in
  ``params._meta``:
    ``io.modelcontextprotocol/protocolVersion`` = ``"2026-07-28"``
    ``io.modelcontextprotocol/clientCapabilities`` = ``{}``
- the client calls ``server/discover`` first and requires the server's
  ``supportedVersions`` to include our protocol version;
- every result carries ``resultType``; this minimal client accepts only
  ``"complete"`` (MRTR ``inputRequired`` rounds are not implemented).

Wire shape verified against the official ``mcp`` SDK 2.4.0 server
(``week09/mcp_server/server.py``) on 2026-12-20. The legacy 2024-11-05
handshake that the v4 report §4.5 flagged as removed is no longer used.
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

PROTOCOL_VERSION = "2026-07-28"
PROTOCOL_VERSION_META_KEY = "io.modelcontextprotocol/protocolVersion"
CLIENT_CAPABILITIES_META_KEY = "io.modelcontextprotocol/clientCapabilities"


class MCPError(RuntimeError):
    pass


class MCPTimeout(MCPError):
    pass


def default_server_command() -> list[str]:
    return [
        sys.executable,
        str(ROOT / "week09" / "mcp_server" / "server.py"),
    ]


def request_meta() -> dict[str, Any]:
    """Per-request envelope metadata required by the 2026-07-28 spec."""
    return {
        PROTOCOL_VERSION_META_KEY: PROTOCOL_VERSION,
        CLIENT_CAPABILITIES_META_KEY: {},
    }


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
        self.server_info: dict[str, Any] = {}
        try:
            self.discover()
        except Exception:
            self.close()
            raise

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
        request_params: dict[str, Any] = dict(params or {})
        request_params["_meta"] = request_meta()
        self._send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": request_params,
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
            result = message.get("result", {})
            result_type = result.get("resultType")
            if result_type != "complete":
                raise MCPError(
                    f"unsupported MCP resultType: {result_type!r}"
                )
            return result

    def discover(self) -> dict[str, Any]:
        result = self.request("server/discover")
        supported = result.get("supportedVersions") or []
        if PROTOCOL_VERSION not in supported:
            raise MCPError(
                f"server does not support MCP {PROTOCOL_VERSION}; "
                f"supportedVersions={supported}"
            )
        self.server_info = result
        return result

    def list_tools(self) -> list[str]:
        result = self.request("tools/list")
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
