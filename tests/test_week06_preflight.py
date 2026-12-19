"""Offline tests for the Week 6 preflight (no LLM)."""

from week05.rag import Chunk, HybridIndex
from week06.preflight import check_question, main, render, summarize


def make_index():
    chunks = [
        Chunk(
            chunk_id="c1",
            doc_id="tps54331_datasheet",
            title="TPS54331",
            page=1,
            section="Features",
            text="TPS54331 input voltage range is 3.5 V to 28 V. Package SOIC-8.",
            source="test",
            version="unknown",
        ),
        Chunk(
            chunk_id="c2",
            doc_id="stm32f103_datasheet",
            title="STM32F103",
            page=1,
            section="Features",
            text="STM32F103 Cortex-M3 up to 72 MHz. LQFP-48 package.",
            source="test",
            version="unknown",
        ),
    ]
    return HybridIndex(chunks)


def test_check_question_hit():
    question = {
        "id": "q1",
        "type": "answerable",
        "question": "TPS54331 input voltage range",
        "expected_docs": ["tps54331_datasheet"],
    }

    row = check_question(question, make_index(), top_k=3)

    assert row["all_expected_found"] is True
    assert row["first_hit_rank"] == 1


def test_check_question_miss():
    question = {
        "id": "q2",
        "type": "answerable",
        "question": "TPS54331 input voltage range",
        "expected_docs": ["stm32f103_datasheet"],
    }

    row = check_question(question, make_index(), top_k=1)

    assert row["all_expected_found"] is False
    assert row["first_hit_rank"] is None


def test_check_question_unanswerable():
    question = {
        "id": "q3",
        "type": "unanswerable",
        "question": "price?",
        "expected_docs": [],
    }

    row = check_question(question, make_index(), top_k=3)

    assert row["all_expected_found"] is None


def test_summarize():
    rows = [
        {
            "id": "q1", "type": "answerable",
            "all_expected_found": True, "first_hit_rank": 1,
        },
        {
            "id": "q2", "type": "multi_hop",
            "all_expected_found": False, "first_hit_rank": 2,
        },
        {
            "id": "q3", "type": "unanswerable",
            "all_expected_found": None, "first_hit_rank": None,
        },
    ]

    metrics = summarize(rows)

    assert metrics["questions"] == 3
    assert metrics["answerable_and_multi_hop"] == 2
    assert metrics["unanswerable"] == 1
    assert metrics["doc_coverage_rate"] == 0.5
    assert metrics["answerable_hit_at_1"] == 0.5


def test_render_warns_when_coverage_low():
    metrics = {
        "questions": 2,
        "answerable_and_multi_hop": 1,
        "unanswerable": 1,
        "doc_coverage_rate": 0.5,
        "answerable_hit_at_1": 0.5,
    }
    rows = [{
        "id": "q1",
        "type": "answerable",
        "expected_docs": ["doc"],
        "retrieved_docs": ["other"],
        "all_expected_found": False,
    }]

    report = render(metrics, rows)

    assert "检索覆盖不足" in report
    assert "q1" in report


def test_main_runs():
    assert main(["--report", "week06/_preflight_test.md"]) == 0
    from pathlib import Path

    path = Path("week06/_preflight_test.md")
    assert path.exists()
    path.unlink()
