"""Offline tests for the Week 2 structured-output reference implementation."""

import csv
import json

import pytest
from pydantic import ValidationError

from shared.llm import LLMResult
from week02.structured import (
    ClassifyResult,
    CostLog,
    PartSpec,
    StructuredOutputError,
    classify_question,
    extract_spec,
    parse_json,
)


class FakeClient:
    def __init__(self, contents):
        self.contents = list(contents)
        self.calls = []

    def chat(self, messages, temperature=0.2, max_tokens=1024, response_format=None):
        self.calls.append(
            {"messages": messages, "response_format": response_format}
        )
        content = self.contents.pop(0)
        return LLMResult(
            content=content,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=0.001,
            latency_ms=12.0,
        )


VALID_SPEC = {
    "part_number": "TPS54331",
    "manufacturer": "Texas Instruments",
    "package": "SOIC-8",
    "vin_min_v": 4.5,
    "vin_max_v": 28.0,
    "iout_max_a": 3.0,
    "temp_min_c": -40,
    "temp_max_c": 125,
    "notes": ["3A buck converter"],
}


def test_parse_plain_json():
    assert parse_json('{"a": 1}') == {"a": 1}


def test_parse_fenced_json():
    text = '```json\n{"a": 1}\n```'
    assert parse_json(text) == {"a": 1}


def test_parse_json_with_surrounding_text():
    text = 'Here is the result: {"a": 1} - done.'
    assert parse_json(text) == {"a": 1}


def test_part_spec_valid():
    spec = PartSpec.model_validate(VALID_SPEC)
    assert spec.part_number == "TPS54331"
    assert spec.vin_max_v == 28.0
    assert spec.notes == ["3A buck converter"]


def test_part_spec_invalid_range():
    with pytest.raises(ValidationError):
        PartSpec.model_validate(
            {
                "part_number": "BAD",
                "vin_min_v": 30.0,
                "vin_max_v": 5.0,
            }
        )


def test_extract_spec_valid(tmp_path):
    client = FakeClient([json.dumps(VALID_SPEC)])
    cost_log = CostLog(tmp_path / "costs.csv")

    spec = extract_spec(
        "TPS54331: 4.5-28V input, 3A output, SOIC-8",
        client,
        model="fake-model",
        cost_log=cost_log,
    )

    assert spec.part_number == "TPS54331"
    assert spec.iout_max_a == 3.0

    rows = list(csv.DictReader((tmp_path / "costs.csv").open(encoding="utf-8")))
    assert len(rows) == 1
    assert rows[0]["ok"] == "true"
    assert rows[0]["operation"] == "extract_spec"


def test_extract_spec_missing_fields():
    client = FakeClient([json.dumps({"part_number": None})])

    spec = extract_spec("no useful data", client)

    assert spec.part_number is None
    assert spec.manufacturer is None
    assert spec.notes == []


def test_extract_spec_retries_on_invalid_json(tmp_path):
    client = FakeClient(["not json", json.dumps(VALID_SPEC)])
    cost_log = CostLog(tmp_path / "costs.csv")

    spec = extract_spec("text", client, cost_log=cost_log, model="fake-model")

    assert spec.part_number == "TPS54331"
    assert len(client.calls) == 2
    assert "invalid" in client.calls[1]["messages"][-1]["content"].lower()

    rows = list(csv.DictReader((tmp_path / "costs.csv").open(encoding="utf-8")))
    assert [row["ok"] for row in rows] == ["false", "true"]


def test_extract_spec_raises_after_retries(tmp_path):
    client = FakeClient(["not json", "still not json"])
    cost_log = CostLog(tmp_path / "costs.csv")

    with pytest.raises(StructuredOutputError):
        extract_spec("text", client, cost_log=cost_log)

    rows = list(csv.DictReader((tmp_path / "costs.csv").open(encoding="utf-8")))
    assert [row["ok"] for row in rows] == ["false", "false"]


def test_classify_question_valid():
    client = FakeClient(
        [json.dumps(
            {
                "category": "troubleshooting",
                "confidence": 0.9,
                "reason": "board does not boot",
            }
        )]
    )

    result = classify_question("板子上电后串口没有输出", client)

    assert isinstance(result, ClassifyResult)
    assert result.category == "troubleshooting"
    assert result.confidence == 0.9


def test_classify_question_retries_on_bad_category():
    client = FakeClient(
        [
            json.dumps(
                {"category": "billing", "confidence": 0.9, "reason": "wrong"}
            ),
            json.dumps(
                {
                    "category": "troubleshooting",
                    "confidence": 0.8,
                    "reason": "debug request",
                }
            ),
        ]
    )

    result = classify_question("怎么排查", client)

    assert result.category == "troubleshooting"
    assert len(client.calls) == 2


def test_classify_confidence_out_of_range_retries():
    client = FakeClient(
        [
            json.dumps(
                {"category": "other", "confidence": 1.5, "reason": "too high"}
            ),
            json.dumps(
                {"category": "other", "confidence": 0.5, "reason": "fallback"}
            ),
        ]
    )

    result = classify_question("随便问问", client)

    assert result.confidence == 0.5
    assert len(client.calls) == 2


def test_cost_log_header_and_rows(tmp_path):
    path = tmp_path / "costs.csv"
    cost_log = CostLog(path)
    result = LLMResult(
        content="ok",
        prompt_tokens=100,
        completion_tokens=20,
        cost_usd=0.00042,
        latency_ms=123.4,
    )

    cost_log.add("extract_spec", "fake-model", result, ok=True)
    cost_log.add("extract_spec", "fake-model", result, ok=False)

    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert len(rows) == 2
    assert rows[0]["prompt_tokens"] == "100"
    assert rows[0]["ok"] == "true"
    assert rows[1]["ok"] == "false"


def test_json_mode_default():
    client = FakeClient([json.dumps(VALID_SPEC)])

    extract_spec("text", client)

    assert client.calls[0]["response_format"] == {"type": "json_object"}


def test_no_json_mode():
    client = FakeClient([json.dumps(VALID_SPEC)])

    extract_spec("text", client, json_mode=False)

    assert client.calls[0]["response_format"] is None
