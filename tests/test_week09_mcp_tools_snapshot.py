"""MCP tool metadata must match the reviewed snapshot (tool-poisoning guard)."""

from __future__ import annotations

import json

from week09.mcp_server.tool_snapshot import (
    SNAPSHOT_PATH,
    build_snapshot,
    diff_snapshot,
    extract_tools,
)


def test_snapshot_matches_server_tools():
    assert SNAPSHOT_PATH.exists(), "run python week09/mcp_server/tool_snapshot.py --write"
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    current = build_snapshot()
    assert diff_snapshot(current, expected) == []
    assert current["combined_sha256"] == expected["combined_sha256"]


def test_snapshot_lists_three_readme_documented_tools():
    tools = extract_tools()
    assert [tool["name"] for tool in tools] == [
        "device_command",
        "read_serial_log",
        "search_datasheet",
    ]
    for tool in tools:
        assert tool["description"].strip()
        assert tool["parameters"]


def test_drift_detection_reports_changed_metadata():
    current = build_snapshot()
    tampered = json.loads(json.dumps(current))
    tampered["tools"][0]["description"] += " (rug pull)"
    tampered["tools"][0]["sha256"] = "0" * 64
    drift = diff_snapshot(current, tampered)
    assert any("changed tool metadata" in line for line in drift)
