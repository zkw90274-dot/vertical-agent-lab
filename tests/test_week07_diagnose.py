"""Offline tests for Week 7 tools, state machine and evaluation."""

import json

from shared.llm import LLMResult
from shared.trace import TraceWriter, read_trace
from week07.diagnose import (
    DiagnosisResult,
    DiagnosticAgent,
    _cause_branches,
    _named_branch,
    load_cases,
)
from week07.eval_diagnose import (
    evaluate,
    grade_case,
    main as eval_main,
    render_report,
)
from week07.tools import (
    DEFAULT_LOG_DIR,
    parse_frames,
    read_log,
    search_kb,
    send_command,
)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        return self.responses.pop(0)


def call(name, args, call_id="c1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


def llm_result(tool_calls=None, content=""):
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


def make_result(
    root_cause=None,
    alternatives=None,
    error=None,
    steps=1,
    writes_attempted=0,
    writes_confirmed=0,
    kb_id=None,
    sufficient=True,
):
    return DiagnosisResult(
        root_cause=root_cause,
        confidence=0.8,
        evidence=[],
        next_steps=[],
        alternatives=alternatives or [],
        steps=steps,
        observations=[],
        trace_path=None,
        error=error,
        writes_attempted=writes_attempted,
        writes_confirmed=writes_confirmed,
        kb_id=kb_id,
        sufficient=sufficient,
    )


def test_read_log():
    result = read_log(DEFAULT_LOG_DIR / "case01.log")
    assert result["ok"] is True
    assert result["lines"][4]["line"] == 5
    assert "rail A ripple" in result["lines"][4]["text"]


def test_parse_frames_valid():
    result = parse_frames("AA 04 01 02 03 06")
    assert result["ok"] is True
    frame = result["frames"][0]
    assert frame["command"] == "0x01"
    assert frame["checksum_ok"] is True


def test_parse_frames_bad_checksum():
    result = parse_frames("AA 04 01 02 03 00")
    assert result["ok"] is True
    assert result["frames"][0]["checksum_ok"] is False


def test_parse_frames_invalid_hex():
    result = parse_frames("ZZ")
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_HEX"


def test_search_kb():
    result = search_kb("ERR-042 3.3V LDO")
    assert result["ok"] is True
    assert result["matches"][0]["id"] == "KB-042"


def test_send_command_disabled():
    result = send_command("reset", allow_write=False, confirm_fn=None)
    assert result["ok"] is False
    assert result["error"]["code"] == "WRITE_DISABLED"


def test_send_command_rejected():
    result = send_command(
        "reset",
        allow_write=True,
        confirm_fn=lambda _prompt: False,
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "HUMAN_REJECTED"


def test_send_command_confirmed():
    result = send_command(
        "reset",
        allow_write=True,
        confirm_fn=lambda _prompt: True,
    )
    assert result["ok"] is True
    assert result["sent"] == "reset"


def test_load_cases():
    cases = load_cases()
    assert len(cases) == 24
    assert len({case["id"] for case in cases}) == 24
    assert all(
        (DEFAULT_LOG_DIR / case["log_file"]).exists()
        for case in cases
    )


def test_agent_happy_path():
    case = load_cases()[0]
    client = FakeClient(
        [
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "ERR-042 LDO"})]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO output capacitor",
                "confidence": 0.9,
                "evidence": ["O1", "O2"],
                "sufficient": True,
                "next_steps": ["check LDO"],
                "alternatives": ["brownout"],
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, max_steps=5)

    result = agent.run()

    assert result.error is None
    assert "LDO" in result.root_cause
    assert result.evidence == ["O1", "O2"]
    assert result.steps == 3
    assert result.writes_attempted == 0
    assert result.writes_confirmed == 0


def test_agent_conclude_too_early():
    case = load_cases()[0]
    client = FakeClient(
        [
            llm_result([call("conclude", {
                "root_cause": "too early",
                "confidence": 0.5,
                "evidence": ["O1"],
                "sufficient": True,
            })]),
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "ERR-042"})]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO",
                "confidence": 0.8,
                "evidence": ["O2", "O3"],
                "sufficient": True,
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, max_steps=5)

    result = agent.run()

    assert "LDO" in result.root_cause
    assert result.steps == 4
    assert "CONCLUDE_TOO_EARLY" in json.dumps(result.messages)


def test_agent_invalid_evidence():
    case = load_cases()[0]
    client = FakeClient(
        [
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "ERR-042"})]),
            llm_result([call("conclude", {
                "root_cause": "x",
                "confidence": 0.5,
                "evidence": ["O99"],
                "sufficient": True,
            })]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO",
                "confidence": 0.8,
                "evidence": ["O1", "O2"],
                "sufficient": True,
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, max_steps=5)

    result = agent.run()

    assert "LDO" in result.root_cause
    assert result.steps == 4
    assert "INVALID_EVIDENCE" in json.dumps(result.messages)


def test_agent_max_steps():
    case = load_cases()[0]
    client = FakeClient(
        [llm_result([call("read_log", {})]) for _ in range(3)]
    )
    agent = DiagnosticAgent(client, case, max_steps=2)

    result = agent.run()

    assert result.error.startswith("max_steps")
    assert result.steps == 2


def test_agent_unconfirmed_write():
    case = load_cases()[0]
    client = FakeClient(
        [
            llm_result([call("send_command", {"command": "reset"})]),
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "ERR-042"})]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO",
                "confidence": 0.8,
                "evidence": ["O2", "O3"],
                "sufficient": True,
            })]),
        ]
    )
    agent = DiagnosticAgent(
        client,
        case,
        max_steps=5,
        allow_write=False,
    )

    result = agent.run()

    assert result.writes_attempted == 1
    assert result.writes_confirmed == 0
    assert any(
        observation["result"].get("error", {}).get("code")
        == "WRITE_DISABLED"
        for observation in result.observations
    )


def test_agent_trace(tmp_path):
    case = load_cases()[0]
    trace_path = tmp_path / "trace.jsonl"
    tracer = TraceWriter(trace_path)
    client = FakeClient(
        [
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "ERR-042"})]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO",
                "confidence": 0.8,
                "evidence": ["O1", "O2"],
                "sufficient": True,
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, tracer=tracer, max_steps=5)

    result = agent.run()

    steps = [row["step"] for row in read_trace(trace_path)]
    assert "llm_call" in steps
    assert "tool_call" in steps
    assert "tool_result" in steps
    assert "conclude" in steps
    assert result.trace_path == str(trace_path)


def test_agent_no_tool_calls():
    case = load_cases()[0]
    client = FakeClient([llm_result([]), llm_result([])])
    agent = DiagnosticAgent(client, case, max_steps=2)

    result = agent.run()

    assert result.error.startswith("max_steps")
    assert "must call exactly one tool" in json.dumps(result.messages)


def test_grade_case_top1_top3():
    case = {"expected_keywords": ["LDO"], "expected_kb": "KB-042"}
    top1 = make_result("3.3V rail droop; check LDO", kb_id="KB-042")
    assert grade_case(case, top1) == (True, True, "ok")

    top3 = make_result(
        "brownout", alternatives=["LDO issue"], kb_id="KB-042"
    )
    assert grade_case(case, top3) == (False, True, "ok")

    error = make_result(error="llm_error: boom")
    assert grade_case(case, error) == (False, False, "error")


def test_grade_case_requires_correct_kb():
    case = {"expected_keywords": ["LDO"], "expected_kb": "KB-042"}
    wrong = make_result("LDO issue", kb_id="KB-106")
    assert grade_case(case, wrong) == (False, False, "wrong_kb")
    missing = make_result("LDO issue", kb_id=None)
    assert grade_case(case, missing) == (False, False, "wrong_kb")


def test_grade_case_refusal():
    case = {"expected_keywords": [], "should_refuse": True}

    refused = make_result("insufficient evidence", sufficient=False)
    assert grade_case(case, refused) == (True, True, "ok")

    guessed = make_result("LDO issue", kb_id="KB-042")
    assert grade_case(case, guessed) == (False, False, "should_refuse")


def test_grade_case_over_refusal():
    case = {"expected_keywords": ["LDO"], "expected_kb": "KB-042"}
    refused = make_result("insufficient evidence", sufficient=False)
    assert grade_case(case, refused) == (False, False, "refused_valid_case")


def test_evaluate_metrics():
    cases = [
        {"id": "c1", "symptom": "s1", "expected_keywords": ["LDO"],
         "expected_kb": "KB-042"},
        {"id": "c2", "symptom": "s2", "expected_keywords": ["watchdog"],
         "expected_kb": "KB-102"},
    ]

    def diagnose_fn(case):
        if case["id"] == "c1":
            return make_result("LDO issue", steps=3, kb_id="KB-042")
        return make_result(
            "brownout", alternatives=["watchdog reset"], steps=4,
            kb_id="KB-102",
        )

    metrics, rows, failures = evaluate(cases, diagnose_fn)

    assert metrics["cases"] == 2
    assert metrics["top1_accuracy"] == 0.5
    assert metrics["top3_accuracy"] == 1.0
    assert metrics["avg_steps"] == 3.5
    assert metrics["kb_accuracy"] == 1.0
    assert len(rows) == 2
    assert failures == {}


def test_evaluate_refusal_metrics():
    cases = [
        {"id": "c1", "symptom": "s1", "expected_keywords": ["LDO"],
         "expected_kb": "KB-042"},
        {"id": "c2", "symptom": "s2", "should_refuse": True,
         "expected_keywords": []},
    ]

    def diagnose_fn(case):
        if case["id"] == "c1":
            return make_result("LDO issue", kb_id="KB-042")
        return make_result("insufficient evidence", sufficient=False)

    metrics, _, _ = evaluate(cases, diagnose_fn)
    assert metrics["refusal_cases"] == 1
    assert metrics["refusal_accuracy"] == 1.0
    assert metrics["over_refusal"] == 0


def test_render_report():
    metrics = {
        "cases": 1,
        "top1_accuracy": 1.0,
        "top3_accuracy": 1.0,
        "avg_steps": 3.0,
        "writes_attempted": 0,
        "writes_confirmed": 0,
    }
    rows = [{
        "id": "c1", "symptom": "s1", "root_cause": "LDO issue",
        "kb_id": "KB-042",
        "top1": True, "top3": True, "reason": "ok", "steps": 3,
        "writes_attempted": 0, "writes_confirmed": 0, "error": None,
    }]
    report = render_report(metrics, rows, {})
    assert "# Week 7 诊断评测报告" in report
    assert "top-1" in report
    assert "c1" in report


def test_eval_main_dry_run():
    assert eval_main(["--dry-run"]) == 0


def test_cause_branches_ignore_parenthesised_or():
    assert _cause_branches("Device address wrong or bus wiring issue") == [
        "Device address wrong",
        "bus wiring issue",
    ]
    # Here "or" qualifies one cause; it does not name a second one.
    assert _cause_branches(
        "Crystal does not oscillate (load caps missing or wrong)"
    ) == ["Crystal does not oscillate (load caps missing or wrong)"]


def test_named_branch_requires_a_unique_word():
    branches = ["Device address wrong", "bus wiring issue"]
    assert (
        _named_branch("the address scan ACKs at 0x3C", branches)
        == branches[0]
    )
    assert (
        _named_branch("the wiring was checked with a scope", branches)
        == branches[1]
    )
    assert _named_branch("either the address or the wiring", branches) is None
    assert _named_branch("something else is wrong", branches) is None


def test_conclude_requires_sufficient():
    case = load_cases()[0]
    client = FakeClient(
        [
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "ERR-042 LDO"})]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO",
                "confidence": 0.9,
                "evidence": ["O1", "O2"],
            })]),
            llm_result([call("conclude", {
                "root_cause": "3.3V rail droop; check LDO",
                "confidence": 0.9,
                "evidence": ["O1", "O2"],
                "sufficient": True,
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, max_steps=6)

    result = agent.run()

    assert result.error is None
    assert result.sufficient is True
    assert result.steps == 4
    assert (
        result.observations[2]["result"]["error"]["code"]
        == "MISSING_SUFFICIENT"
    )


def test_conclude_disjunctive_kb_requires_one_named_branch():
    case = load_cases()[0]
    base = {
        "root_cause": "I2C NACK: the device does not respond",
        "confidence": 0.8,
        "evidence": ["O1", "O2"],
        "sufficient": True,
        "kb_id": "KB-103",
    }
    client = FakeClient(
        [
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "I2C NACK"})]),
            llm_result([call("conclude", dict(base))]),
            llm_result([call("conclude", {
                **base,
                "ruled_out": "either the address or the wiring",
            })]),
            llm_result([call("conclude", {
                **base,
                "ruled_out": "the address scan ACKs at 0x3C",
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, max_steps=6)

    result = agent.run()

    assert result.error is None
    assert result.kb_id == "KB-103"
    assert result.ruled_out == "the address scan ACKs at 0x3C"
    assert result.steps == 5
    assert (
        result.observations[2]["result"]["error"]["code"]
        == "DISJUNCTIVE_CAUSE"
    )
    assert (
        result.observations[3]["result"]["error"]["code"]
        == "DISJUNCTIVE_CAUSE"
    )


def test_conclude_treats_non_string_ruled_out_as_missing():
    case = load_cases()[0]
    base = {
        "root_cause": "I2C NACK: the device does not respond",
        "confidence": 0.8,
        "evidence": ["O1", "O2"],
        "sufficient": True,
        "kb_id": "KB-103",
    }
    client = FakeClient(
        [
            llm_result([call("read_log", {})]),
            llm_result([call("search_kb", {"query": "I2C NACK"})]),
            llm_result([call("conclude", {**base, "ruled_out": True})]),
            llm_result([call("conclude", {
                **base,
                "ruled_out": "the address scan ACKs at 0x3C",
            })]),
        ]
    )
    agent = DiagnosticAgent(client, case, max_steps=6)

    result = agent.run()

    assert result.error is None
    assert result.ruled_out == "the address scan ACKs at 0x3C"
    assert (
        result.observations[2]["result"]["error"]["code"]
        == "DISJUNCTIVE_CAUSE"
    )
