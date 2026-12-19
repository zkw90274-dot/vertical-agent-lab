from shared.trace import TraceWriter, read_trace


def test_write_and_read_trace(tmp_path):
    path = tmp_path / "trace.jsonl"
    writer = TraceWriter(path)

    writer.log("tool_call", tool="calc", ok=True)
    writer.log("answer", text="42")

    rows = read_trace(path)

    assert len(rows) == 2
    assert rows[0]["step"] == "tool_call"
    assert rows[0]["tool"] == "calc"
    assert rows[0]["ok"] is True
    assert rows[1]["step"] == "answer"
    assert "ts" in rows[0]


def test_read_missing_trace(tmp_path):
    assert read_trace(tmp_path / "missing.jsonl") == []
