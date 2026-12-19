"""Offline tests for the Week 3 tool loop and tools."""

import json

import pytest

from shared.llm import LLMResult
from shared.trace import TraceWriter, read_trace
from week03.agent import AgentMaxStepsError, ReActAgent
from week03.tools import (
    TOOLS,
    calculator,
    current_time,
    execute_tool,
    openai_tools,
)


def make_call(name, args, call_id="call_1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(args),
        },
    }


def llm_result(content="", tool_calls=None):
    calls = tool_calls or []
    return LLMResult(
        content=content,
        prompt_tokens=10,
        completion_tokens=5,
        cost_usd=0.001,
        latency_ms=12.0,
        tool_calls=calls,
        raw_message={"role": "assistant", "content": content, "tool_calls": calls},
    )


class FakeToolClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(
        self,
        messages,
        temperature=0.2,
        max_tokens=1024,
        response_format=None,
        tools=None,
        tool_choice=None,
    ):
        self.calls.append(
            {"messages": messages, "tools": tools, "tool_choice": tool_choice}
        )
        return self.responses.pop(0)


def test_calculator_add():
    assert calculator("2+2") == {"ok": True, "value": 4.0}


def test_calculator_parentheses():
    assert calculator("(4.5*3)/2")["value"] == 6.75


def test_calculator_division_by_zero():
    result = calculator("1/0")
    assert result["ok"] is False
    assert result["error"]["code"] == "DIVISION_BY_ZERO"


def test_calculator_invalid_expression():
    result = calculator("__import__('os').system('echo hi')")
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_EXPRESSION"


def test_current_time():
    result = current_time()
    assert result["ok"] is True
    assert "utc" in result
    assert "local" in result
    assert "timezone" in result


def test_search_files_match(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "notes.txt").write_text(
        "TPS54331 buck converter\n", encoding="utf-8"
    )

    result = execute_tool(
        "search_files", {"query": "tps54331"}, sandbox=sandbox
    )

    assert result["ok"] is True
    assert result["count"] == 1
    assert result["matches"][0]["file"] == "notes.txt"


def test_search_files_no_match(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "notes.txt").write_text("hello\n", encoding="utf-8")

    result = execute_tool(
        "search_files", {"query": "not-there"}, sandbox=sandbox
    )

    assert result["ok"] is True
    assert result["count"] == 0


def test_search_files_path_traversal(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()

    result = execute_tool(
        "search_files",
        {"query": "x", "scope": "../.."},
        sandbox=sandbox,
    )

    assert result["ok"] is False
    assert result["error"]["code"] == "PATH_OUTSIDE_SANDBOX"


def test_search_files_scope(tmp_path):
    sandbox = tmp_path / "sandbox"
    sub = sandbox / "logs"
    sub.mkdir(parents=True)
    (sub / "a.log").write_text("error 42\n", encoding="utf-8")

    result = execute_tool(
        "search_files",
        {"query": "error", "scope": "logs"},
        sandbox=sandbox,
    )

    assert result["count"] == 1
    assert result["matches"][0]["file"] == "logs/a.log"


def test_execute_unknown_tool():
    result = execute_tool("does_not_exist", {})
    assert result["ok"] is False
    assert result["error"]["code"] == "UNKNOWN_TOOL"


def test_execute_invalid_args():
    result = execute_tool("calculator", {})
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_ARGS"


def test_openai_tools_shape():
    tools = openai_tools()
    assert len(tools) == 3
    assert set(TOOLS) == {"calculator", "current_time", "search_files"}
    for item in tools:
        assert item["type"] == "function"
        function = item["function"]
        assert function["name"]
        assert function["description"]
        assert function["parameters"]["type"] == "object"


def test_agent_single_tool_then_final():
    client = FakeToolClient(
        [
            llm_result(
                tool_calls=[make_call("calculator", {"expression": "2+2"})]
            ),
            llm_result("答案是 4"),
        ]
    )
    agent = ReActAgent(client, max_steps=4)

    result = agent.run("2+2 等于多少？")

    assert result.content == "答案是 4"
    assert result.steps == 2
    assert result.tool_calls == 1


def test_agent_multi_step():
    client = FakeToolClient(
        [
            llm_result(
                tool_calls=[
                    make_call("calculator", {"expression": "2+2"}, "c1")
                ]
            ),
            llm_result(tool_calls=[make_call("current_time", {}, "c2")]),
            llm_result("done"),
        ]
    )
    agent = ReActAgent(client, max_steps=4)

    result = agent.run("do two things")

    assert result.content == "done"
    assert result.steps == 3
    assert result.tool_calls == 2


def test_agent_max_steps():
    client = FakeToolClient(
        [
            llm_result(tool_calls=[make_call("current_time", {}, f"c{i}")])
            for i in range(3)
        ]
    )
    agent = ReActAgent(client, max_steps=2)

    with pytest.raises(AgentMaxStepsError):
        agent.run("loop forever")


def test_agent_tool_error_recovery():
    client = FakeToolClient(
        [
            llm_result(tool_calls=[make_call("unknown_tool", {})]),
            llm_result("那个工具不可用，我直接回答。"),
        ]
    )
    agent = ReActAgent(client, max_steps=3)

    result = agent.run("use a missing tool")

    assert "直接回答" in result.content
    assert result.tool_calls == 1
    assert "UNKNOWN_TOOL" in json.dumps(result.messages)


def test_agent_no_tool_calls():
    client = FakeToolClient([llm_result("你好")])
    agent = ReActAgent(client, max_steps=3)

    result = agent.run("hi")

    assert result.content == "你好"
    assert result.steps == 1
    assert result.tool_calls == 0


def test_agent_passes_tools_and_tool_choice():
    client = FakeToolClient([llm_result("ok")])
    agent = ReActAgent(client, max_steps=2)

    agent.run("hi")

    assert len(client.calls[0]["tools"]) == 3
    assert client.calls[0]["tool_choice"] == "auto"


def test_agent_trace_records(tmp_path):
    trace_path = tmp_path / "trace.jsonl"
    tracer = TraceWriter(trace_path)
    client = FakeToolClient(
        [
            llm_result(
                tool_calls=[make_call("calculator", {"expression": "2+2"})]
            ),
            llm_result("4"),
        ]
    )
    agent = ReActAgent(client, max_steps=3, tracer=tracer)

    result = agent.run("2+2")

    rows = read_trace(trace_path)
    steps = [row["step"] for row in rows]
    assert "llm_call" in steps
    assert "tool_call" in steps
    assert "tool_result" in steps
    assert "final" in steps
    assert result.trace_path == str(trace_path)


def test_agent_messages_include_tool_result():
    client = FakeToolClient(
        [
            llm_result(
                tool_calls=[make_call("calculator", {"expression": "2+2"})]
            ),
            llm_result("4"),
        ]
    )
    agent = ReActAgent(client, max_steps=3)

    result = agent.run("2+2")

    tool_messages = [
        message for message in result.messages if message.get("role") == "tool"
    ]
    assert len(tool_messages) == 1
    payload = json.loads(tool_messages[0]["content"])
    assert payload["ok"] is True
    assert payload["value"] == 4.0
