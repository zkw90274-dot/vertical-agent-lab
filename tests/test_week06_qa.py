"""Offline tests for Week 6 evidence-grounded answering."""

import json

from shared.llm import LLMResult
from week05.rag import Chunk, HybridIndex
from week06.ask import (
    AnswerPayload,
    Citation,
    RAGAnswer,
    answer_question,
    build_context,
    verify_citations,
)
from week06.eval_qa import (
    DEFAULT_QUESTIONS,
    evaluate,
    grade_answer,
    load_questions,
    main as eval_main,
    render_report,
)


class FakeLLM:
    def __init__(self, contents):
        self.contents = list(contents)
        self.calls = []

    def chat(self, messages, temperature=0.2, max_tokens=1024, response_format=None):
        self.calls.append(
            {
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "response_format": response_format,
            }
        )
        content = self.contents.pop(0)
        return LLMResult(
            content=content,
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=0.001,
            latency_ms=12.0,
        )


def make_index():
    chunk = Chunk(
        chunk_id="c1",
        doc_id="tps54331_datasheet",
        title="TPS54331",
        page=1,
        section="Features",
        text=(
            "The TPS54331 input voltage range is 3.5-V to 28-V. "
            "The output current is 3-A. The package is SOIC-8."
        ),
        source="test",
        version="unknown",
    )
    return HybridIndex([chunk])


def valid_payload():
    return json.dumps(
        {
            "answer": "The input voltage range is 3.5 V to 28 V.",
            "sufficient": True,
            "citations": [
                {"source_id": "S1", "quote": "3.5-V to 28-V"}
            ],
            "missing": [],
        }
    )


def test_load_questions():
    questions = load_questions(DEFAULT_QUESTIONS)
    assert len(questions) == 50
    assert sum(1 for q in questions if q["type"] == "answerable") == 30
    assert sum(1 for q in questions if q["type"] == "multi_hop") == 10
    assert sum(1 for q in questions if q["type"] == "unanswerable") == 10


def test_build_context():
    index = make_index()
    hits = index.search("input voltage range", top_k=1)
    context, sources = build_context(hits)

    assert "[S1]" in context
    assert "3.5-V to 28-V" in context
    assert sources[0]["source_id"] == "S1"
    assert sources[0]["chunk"].doc_id == "tps54331_datasheet"


def test_verify_citations_valid():
    index = make_index()
    _, sources = build_context(index.search("input voltage", top_k=1))
    payload = AnswerPayload(
        answer="3.5 V to 28 V",
        sufficient=True,
        citations=[Citation(source_id="S1", quote="3.5-V to 28-V")],
    )

    records, errors = verify_citations(payload, sources)

    assert errors == []
    assert records[0]["doc_id"] == "tps54331_datasheet"
    assert records[0]["page"] == 1


def test_verify_citations_unknown_source():
    payload = AnswerPayload(
        answer="x",
        sufficient=True,
        citations=[Citation(source_id="S9", quote="anything")],
    )
    records, errors = verify_citations(payload, [])
    assert records == []
    assert any("unknown source_id" in error for error in errors)


def test_verify_citations_quote_not_found():
    index = make_index()
    _, sources = build_context(index.search("input voltage", top_k=1))
    payload = AnswerPayload(
        answer="x",
        sufficient=True,
        citations=[Citation(source_id="S1", quote="not in the chunk")],
    )
    records, errors = verify_citations(payload, sources)
    assert records == []
    assert any("quote not found" in error for error in errors)


def test_answer_question_sufficient():
    client = FakeLLM([valid_payload()])
    result = answer_question("input voltage range", make_index(), client)

    assert result.sufficient is True
    assert result.citations[0]["doc_id"] == "tps54331_datasheet"
    assert "Sources:" in result.answer
    assert result.prompt_tokens == 10
    assert result.cost_usd == 0.001


def test_answer_question_refuses_when_insufficient():
    payload = json.dumps(
        {
            "answer": "",
            "sufficient": False,
            "citations": [],
            "missing": ["price"],
        }
    )
    result = answer_question("price", make_index(), FakeLLM([payload]))

    assert result.sufficient is False
    assert "资料不足" in result.answer
    assert "price" in result.answer
    assert result.errors == ["insufficient_context"]


def test_answer_question_refuses_invalid_citation():
    payload = json.dumps(
        {
            "answer": "3.5 V",
            "sufficient": True,
            "citations": [{"source_id": "S1", "quote": "not in chunk"}],
            "missing": [],
        }
    )
    result = answer_question("input voltage", make_index(), FakeLLM([payload]))

    assert result.sufficient is False
    assert result.citations == []
    assert any("quote not found" in error for error in result.errors)


def test_answer_question_no_hits():
    result = answer_question(
        "anything",
        HybridIndex([]),
        FakeLLM([]),
    )
    assert result.sufficient is False
    assert result.errors == ["no_hits"]


def test_answer_question_empty_answer():
    payload = json.dumps(
        {
            "answer": "",
            "sufficient": True,
            "citations": [{"source_id": "S1", "quote": "3.5-V to 28-V"}],
            "missing": [],
        }
    )
    result = answer_question("input voltage", make_index(), FakeLLM([payload]))
    assert result.sufficient is False
    assert result.errors == ["empty_answer"]


def test_grade_answerable_success():
    question = {
        "type": "answerable",
        "should_refuse": False,
        "expected_keywords": ["3.5"],
        "expected_docs": ["tps54331_datasheet"],
    }
    result = RAGAnswer(
        answer="The input voltage is 3.5 V.",
        sufficient=True,
        citations=[{"doc_id": "tps54331_datasheet"}],
    )
    assert grade_answer(question, result) == (True, "ok")


def test_grade_unanswerable_false_answer():
    question = {"type": "unanswerable", "should_refuse": True}
    result = RAGAnswer(answer="It costs $1.", sufficient=True)
    assert grade_answer(question, result) == (False, "false_answer")


def test_grade_unanswerable_system_error():
    question = {"type": "unanswerable", "should_refuse": True}
    result = RAGAnswer(
        answer="",
        sufficient=False,
        errors=["llm_error: boom"],
    )
    assert grade_answer(question, result) == (False, "system_error")


def test_grade_multi_hop_missing_doc():
    question = {
        "type": "multi_hop",
        "should_refuse": False,
        "expected_keywords": ["3.5", "72"],
        "expected_docs": ["tps54331_datasheet", "stm32f103_datasheet"],
    }
    result = RAGAnswer(
        answer="3.5 V and 72 MHz",
        sufficient=True,
        citations=[{"doc_id": "tps54331_datasheet"}],
    )
    assert grade_answer(question, result) == (False, "citation_miss")


def test_grade_over_refusal():
    question = {
        "type": "answerable",
        "should_refuse": False,
        "expected_keywords": ["3.5"],
        "expected_docs": ["doc"],
    }
    result = RAGAnswer(answer="资料不足", sufficient=False)
    assert grade_answer(question, result) == (False, "over_refusal")


def test_evaluate_metrics():
    questions = [
        {
            "id": "a1", "question": "q1", "type": "answerable",
            "should_refuse": False, "expected_keywords": ["3.5"],
            "expected_docs": ["doc"],
        },
        {
            "id": "u1", "question": "q2", "type": "unanswerable",
            "should_refuse": True, "expected_keywords": [],
            "expected_docs": [],
        },
        {
            "id": "a2", "question": "q3", "type": "answerable",
            "should_refuse": False, "expected_keywords": ["28"],
            "expected_docs": ["doc"],
        },
    ]

    def answer_fn(question):
        if question["id"] == "a1":
            return RAGAnswer(
                answer="3.5 V", sufficient=True,
                citations=[{"doc_id": "doc"}],
            )
        if question["id"] == "u1":
            return RAGAnswer(answer="资料不足", sufficient=False)
        return RAGAnswer(answer="no", sufficient=True, citations=[])

    metrics, rows, failures = evaluate(questions, answer_fn)

    assert metrics["questions"] == 3
    assert metrics["overall_accuracy"] == round(2 / 3, 4)
    assert metrics["answer_accuracy"] == 0.5
    assert metrics["refusal_accuracy"] == 1.0
    assert len(rows) == 3
    assert failures


def test_render_report():
    metrics = {
        "questions": 1,
        "answerable": 1,
        "multi_hop": 0,
        "unanswerable": 0,
        "overall_accuracy": 1.0,
        "answer_accuracy": 1.0,
        "refusal_accuracy": 0.0,
        "citation_valid_rate": 1.0,
        "avg_latency_ms": 10.0,
        "p95_latency_ms": 10.0,
        "avg_cost_usd": 0.001,
        "by_type": {
            "answerable": {"count": 1, "success_rate": 1.0},
            "multi_hop": {"count": 0, "success_rate": 0.0},
            "unanswerable": {"count": 0, "success_rate": 0.0},
        },
    }
    rows = [{
        "id": "q1", "type": "answerable", "success": True,
        "reason": "ok", "sufficient": True, "citations": 1,
    }]
    report = render_report(metrics, rows, {})
    assert "# Week 6 QA 评测报告" in report
    assert "总体准确率" in report
    assert "q1" in report


def test_eval_main_dry_run():
    assert eval_main(["--dry-run"]) == 0
