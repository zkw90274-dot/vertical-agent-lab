"""Offline tests for the P1 claim-level support checker.

All LLM calls use test doubles / httpx.MockTransport; no network is touched.
"""

from __future__ import annotations

import copy
import json

import httpx

from real_datasheet_qa.support_check import (
    JUDGE_MAX_TOKENS,
    contains_identifier,
    contains_number,
    evaluate_answer,
    evaluate_answer_with_judge,
    extract_anchors,
    judge_claim,
    norm_spaced,
    parse_judge_payload,
    split_claims,
)
from shared.config import Settings
from shared.llm import LLMClient, LLMError, LLMResult


class FakeClient:
    def __init__(self, content: str | None = None, error: Exception | None = None) -> None:
        self.content = content
        self.error = error
        self.calls: list[tuple[list[dict[str, str]], dict]] = []
        self.settings = Settings(
            base_url="http://mock.local/v1",
            api_key="sk-test-secret",
            model="mock-judge",
            input_price_per_1m=0.15,
            output_price_per_1m=0.6,
        )

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if self.error is not None:
            raise self.error
        return LLMResult(
            content=self.content or "",
            prompt_tokens=11,
            completion_tokens=7,
            cost_usd=0.000001,
            latency_ms=12.5,
        )


def _result(**overrides):
    base = {
        "id": "t001",
        "type": "simple",
        "question": "STM32WB 的 ESR 最大允许值是多少？",
        "answer": "ESR 的 Max 值为 100 Ω。",
        "refused": False,
        "citations": [
            {
                "source_id": "S1",
                "doc": "STM32WB.pdf",
                "page": 119,
                "quote": "ESR\nEquivalent series resistance\n-\n-\n-\n100\nΩ",
            }
        ],
        "rejected_citations": [],
        "hits": [{"doc": "STM32WB.pdf", "page": 119}],
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------- #
# Splitting / anchors / boundaries
# --------------------------------------------------------------------------- #
def test_split_claims_enumeration_newlines_and_semicolons():
    answer = "1）增益步长为 3.00 dB。\n2）R/W 位应设为 0；同时不要改动其它位"
    assert split_claims(answer) == [
        "增益步长为 3.00 dB",
        "R/W 位应设为 0",
        "同时不要改动其它位",
    ]


def test_split_claims_keeps_decimals_and_ascii_periods():
    answer = "Table 54. HSE crystal 的值为 3.00 dB，约 1.8V。"
    claims = split_claims(answer)
    assert len(claims) == 1
    assert "3.00" in claims[0] and "1.8V" in claims[0]
    assert split_claims("") == []
    assert split_claims("   \n。 ") == []


def test_extract_anchors_masks_locators_footnotes_and_source_ids():
    text = "Table 54. 表19、第 3 页、S1、第15通道、±0.25(2) ns、100 Ω、1000 mA、MAG_OFFY_[7:0]"
    anchors = extract_anchors(text)
    numbers = [a["norm"] for a in anchors if a["kind"] == "number"]
    idents = [a["norm"] for a in anchors if a["kind"] == "identifier"]
    assert "54" not in numbers and "19" not in numbers and "3" not in numbers
    assert "2" not in numbers  # footnote marker (2)
    assert "15" in numbers and "±0.25" in numbers and "100" in numbers and "1000" in numbers
    assert "s1" not in idents
    assert "mag_offy_" in idents
    assert "r/w" in extract_anchors("R/W 位")[0]["norm"] or any(
        a["norm"] == "r/w" for a in extract_anchors("R/W 位")
    )


def test_number_boundaries_and_whitespace_cells():
    quote = norm_spaced("–25.00\n0\n20.00\ndBm\n0.15 0.5 Ω\n–40 to 125 °C")
    assert contains_number(quote, "0")
    assert contains_number(quote, "0.15")
    assert contains_number(quote, "0.5")
    assert contains_number(quote, "-40")
    assert contains_number(quote, "125")
    assert not contains_number(quote, "25")  # inside -25.00
    assert not contains_number(quote, "1")  # not a standalone token
    assert not contains_number(norm_spaced("0x58 0.5"), "0")
    assert contains_number(norm_spaced("0x58 0.5"), "0x58")
    assert contains_number(norm_spaced("Default: 00111100 AD0"), "00111100")
    assert not contains_number(norm_spaced("00011100"), "00111100")


def test_identifier_boundaries():
    quote = norm_spaced("MAG_SI_XX_[15:8]\nDefault value: 00111100")
    assert contains_identifier(quote, "mag_si_xx_")
    assert not contains_identifier(norm_spaced("HDIO pin"), "io")
    assert not contains_identifier(norm_spaced("ES83160"), "es8316")


# --------------------------------------------------------------------------- #
# Deterministic statuses
# --------------------------------------------------------------------------- #
def test_supported_with_newline_separated_number_and_unit():
    out = evaluate_answer(_result())
    claim = out["claims"][0]
    assert claim["status"] == "supported"
    assert claim["support_kind"] == "anchors"
    assert claim["evidence"][0]["source_id"] == "S1"
    assert claim["evidence"][0]["doc"] == "STM32WB.pdf"
    assert claim["evidence"][0]["page"] == 119
    assert claim["evidence"][0]["quote"].startswith("ESR")
    assert out["overall"]["recommendation"] == "accepted"


def test_question_context_numbers_are_not_required():
    result = _result(
        question="When VIN=5V, what is the maximum output?",
        answer="在 VIN=5V 时最大输出为 7V",
        citations=[{"source_id": "S1", "doc": "d.pdf", "page": 1, "quote": "max 7 V"}],
    )
    out = evaluate_answer(result)
    anchors = {a["text"]: a for a in out["claims"][0]["anchors"]}
    assert anchors["5"]["in_question"] is True
    assert anchors["7"]["in_question"] is False
    assert out["claims"][0]["status"] == "supported"


def test_missing_required_number_is_unsupported():
    result = _result(
        question="溢出前计数多久？",
        answer="SENSORTIME_1 每 10 ms 递增一次",
        citations=[
            {
                "source_id": "S1",
                "doc": "bmi088.pdf",
                "page": 27,
                "quote": "SENSORTIME_1 is incremented every 39.0625 µs.",
            }
        ],
    )
    out = evaluate_answer(result)
    claim = out["claims"][0]
    assert claim["status"] == "unsupported"
    assert claim["reason"] == "missing_required_anchors"
    assert claim["required_missing"] == ["10"]
    assert out["overall"]["recommendation"] == "refused"


def test_rejected_citation_dominant_claim_unsupported():
    result = {
        "id": "q054-like",
        "type": "multi_hop",
        "question": "ES8316 的 I2C 模式下 Chip Address 之后的 R/W 位应设为多少？",
        "answer": "1）增益步长典型值为 3.00 dB。\n2）Chip Address 之后的 R/W 位应设为 0。",
        "refused": False,
        "citations": [
            {
                "source_id": "S3",
                "doc": "ESP32.pdf",
                "page": 19,
                "quote": "增益控制步长\n—\n3.00\n—\ndB\n射频功率控制范围\n–25.00\n0\n20.00\ndBm",
            }
        ],
        "rejected_citations": [
            {
                "source_id": "S2",
                "doc": "ES8316.pdf",
                "page": 6,
                "quote": "Table 1 Write Data to Register in I2C Interface Mode Chip Address R/W 001000 AD0 0 ACK",
                "reason": "quote is not a substring of cited page text",
            }
        ],
        "hits": [],
    }
    out = evaluate_answer(result)
    assert out["claims"][0]["status"] == "supported"
    claim2 = out["claims"][1]
    assert claim2["status"] == "unsupported"
    assert claim2["reason"] == "rejected_citation_dominant"
    assert any(e["valid"] is False and e["source_id"] == "S2" for e in claim2["evidence"])
    assert out["overall"]["recommendation"] == "refused"


def test_lexical_support_marked_and_no_citations_is_no_evidence():
    lexical = _result(
        question="Pin 31 属于哪个 power domain？",
        answer="Pin 31 属于 Analog power domain",
        citations=[
            {
                "source_id": "S1",
                "doc": "esp32.pdf",
                "page": 22,
                "quote": "Analog power domain\nInput",
            }
        ],
    )
    out = evaluate_answer(lexical)
    assert out["claims"][0]["status"] == "supported"
    assert out["claims"][0]["support_kind"] == "lexical"

    no_cit = _result(
        answer="Typical value is 5 V.",
        citations=[],
        rejected_citations=[],
    )
    out2 = evaluate_answer(no_cit)
    assert out2["claims"][0]["status"] == "no_evidence"
    assert out2["overall"]["recommendation"] == "refused"


def test_empty_answer_flagged_and_refused_preserved():
    empty = _result(answer="", citations=[])
    out = evaluate_answer(empty)
    assert out["claims"] == []
    assert out["overall"]["recommendation"] == "flagged"
    assert out["overall"]["reason"] == "empty_answer"

    refused = _result(
        answer="无法回答：检索片段未提供该参数。",
        citations=[],
        refused=True,
    )
    out2 = evaluate_answer(refused)
    assert out2["overall"]["recommendation"] == "refused"
    assert out2["overall"]["reason"] == "already_refused"
    assert out2["claims"] and out2["claims"][0]["status"] == "no_evidence"


def test_evaluate_answer_does_not_mutate_input():
    result = _result()
    snapshot = copy.deepcopy(result)
    evaluate_answer(result)
    assert result == snapshot


# --------------------------------------------------------------------------- #
# Optional LLM judge
# --------------------------------------------------------------------------- #
def _evidence_items():
    return [
        {
            "source_id": "S1",
            "doc": "STM32WB.pdf",
            "page": 119,
            "quote": "100 Ω",
            "valid": True,
        }
    ]


def test_parse_judge_payload_strict():
    ok = parse_judge_payload(
        '{"verdict": "supported", "evidence_index": 1, "reason": "quote has 100"}', 1
    )
    assert ok["verdict"] == "supported" and ok["evidence_index"] == 1
    none = parse_judge_payload(
        '{"verdict": "no_evidence", "evidence_index": null, "reason": "none"}', 0
    )
    assert none["evidence_index"] is None
    bad_payloads = [
        '```json\n{"verdict": "supported", "evidence_index": 1, "reason": "x"}\n```',
        '{"verdict": "supported", "evidence_index": 1, "reason": "x", "extra": 1}',
        '{"verdict": "maybe", "evidence_index": 1, "reason": "x"}',
        '{"verdict": "supported", "evidence_index": 2, "reason": "x"}',
        '{"verdict": "supported", "evidence_index": true, "reason": "x"}',
        '{"verdict": "supported", "evidence_index": 1, "reason": ""}',
    ]
    for payload in bad_payloads:
        try:
            parse_judge_payload(payload, 1)
        except (ValueError, json.JSONDecodeError):
            continue
        raise AssertionError(f"payload should be rejected: {payload}")


def test_judge_claim_uses_untrusted_boundary_and_strict_settings():
    client = FakeClient(
        '{"verdict": "supported", "evidence_index": 1, "reason": "100 in quote"}'
    )
    res = judge_claim(client, "ESR max?", "ESR 最大 100 Ω", _evidence_items())
    assert res["verdict"] == "supported"
    messages, kwargs = client.calls[0]
    assert kwargs["temperature"] == 0.0
    assert kwargs["max_tokens"] == JUDGE_MAX_TOKENS
    joined = "\n".join(m["content"] for m in messages)
    assert "<untrusted_data" in joined and "</untrusted_data>" in joined
    assert "100 Ω" in joined
    assert "sk-test-secret" not in json.dumps(res)


def test_judge_failure_falls_back_and_keeps_deterministic_status():
    client = FakeClient(error=LLMError("gateway down"))
    out = evaluate_answer_with_judge(_result(), client)
    claim = out["claims"][0]
    assert claim["status"] == "supported"  # deterministic verdict untouched
    assert out["overall"]["recommendation"] == "accepted"
    assert claim["judge"]["verdict"] is None
    assert "gateway down" in claim["judge"]["error"]
    assert out["meta"]["llm_calls"] == 1
    assert out["meta"]["llm_errors"] == 1


def test_judge_parse_error_and_claim_index_restriction():
    client = FakeClient("not json at all")
    result = _result(answer="第一条 100 Ω。第二步看 7 V。")
    out = evaluate_answer_with_judge(result, client, claim_indices=[1])
    assert "judge" not in out["claims"][0]
    assert out["claims"][1]["judge"]["verdict"] is None
    assert out["claims"][1]["judge"]["reason"] == "judge_parse_error"
    assert out["meta"]["llm_calls"] == 1
    assert out["meta"]["llm_errors"] == 1
    assert out["claims"][0]["status"] == "supported"


def test_real_llm_client_with_mock_transport_hides_key_and_tracks_cost():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "verdict": "supported",
                                    "evidence_index": 1,
                                    "reason": "ok",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )

    settings = Settings(
        base_url="http://mock.local/v1",
        api_key="sk-very-secret-key",
        model="mock-judge",
        input_price_per_1m=0.15,
        output_price_per_1m=0.6,
    )
    client = LLMClient(settings, transport=httpx.MockTransport(handler))
    res = judge_claim(client, "Q", "claim 100 Ω", _evidence_items())
    assert res["verdict"] == "supported"
    assert captured["auth"] == "Bearer sk-very-secret-key"
    assert captured["body"]["model"] == "mock-judge"
    assert captured["body"]["temperature"] == 0.0
    assert captured["body"]["max_tokens"] == 512
    assert res["prompt_tokens"] == 100 and res["completion_tokens"] == 20
    assert abs(res["cost_usd"] - (100 / 1e6 * 0.15 + 20 / 1e6 * 0.6)) < 1e-12
    assert "sk-very-secret-key" not in json.dumps(res)
    assert "sk-very-secret-key" not in json.dumps(captured["body"])


# --------------------------------------------------------------------------- #
# Checker v2 normalization fixes (round 2)
# --------------------------------------------------------------------------- #
def test_checker_v2_slash_group_identifier_matches_comma_listed_quote():
    result = _result(
        question="ES7210 的模拟麦克风输入引脚是什么？",
        answer="ES7210 的模拟麦克风输入为 MIC1P/MIC1N 与 MIC2P/MIC2N。",
        citations=[
            {
                "source_id": "S1",
                "doc": "ES7210.pdf",
                "page": 1,
                "quote": "MIC1P, MIC1N\nMIC2P, MIC2N\nAnalog MIC input",
            }
        ],
    )
    out = evaluate_answer(result)
    assert out["claims"][0]["status"] == "supported"
    assert out["overall"]["recommendation"] == "accepted"


def test_checker_v2_generic_uppercase_words_are_not_required_identifiers():
    result = _result(
        question="WM8978 的 TMCLKY 数值是多少？",
        answer="在 S1 的 SYSTEM CLOCK TIMING 测试条件下，TMCLKY 的数值为 81.38 ns。",
        citations=[
            {
                "source_id": "S1",
                "doc": "WM8978.pdf",
                "page": 15,
                "quote": "TMCLKY\nMCLK=SYSCLK (=256fs)\n81.38\n\nns",
            }
        ],
    )
    out = evaluate_answer(result)
    assert out["claims"][0]["status"] == "supported"
    assert out["overall"]["recommendation"] == "accepted"
