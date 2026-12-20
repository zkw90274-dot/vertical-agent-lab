"""Offline tests for the static showcase page and its recorded fixture."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SHOWCASE_DIR = ROOT / "docs" / "showcase"
FIXTURE = SHOWCASE_DIR / "showcase_data.json"
HTML = SHOWCASE_DIR / "index.html"
ENTRY = ROOT / "docs" / "index.html"
SCRIPT = ROOT / "scripts" / "record_showcase.py"

REQUIRED_RUN_KEYS = {"id", "kind", "outcome", "label", "input", "steps", "output", "meta"}
REQUIRED_META_KEYS = {
    "model",
    "recorded_at",
    "duration_ms",
    "llm_calls",
    "prompt_tokens",
    "completion_tokens",
    "cost_usd",
    "attempts",
    "runner",
    "source_file",
}
VALID_STATES = {"observe", "hypothesize", "verify", "conclude"}


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing fixture: {FIXTURE}"
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _runs_by_kind(data: dict, kind: str) -> list[dict]:
    return [run for run in data["runs"] if run["kind"] == kind]


def _load_script_module():
    spec = importlib.util.spec_from_file_location("record_showcase", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["record_showcase"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop("record_showcase", None)
    return module


def test_fixture_has_four_recorded_runs():
    data = _fixture()
    assert data["schema_version"] == 1
    assert data["source"] == "scripts/record_showcase.py"
    assert "Replay of recorded runs" in data["note"]
    assert "非实时" in data["note"]
    assert "via Magpie" in data["note"]
    assert data["model"]["name"].startswith("maas-api-antdigital/")

    runs = data["runs"]
    assert len(runs) == 4
    qa_runs = _runs_by_kind(data, "qa")
    diag_runs = _runs_by_kind(data, "diagnosis")
    assert len(qa_runs) == 2
    assert len(diag_runs) == 2
    assert sorted(run["outcome"] for run in qa_runs) == ["answer", "refusal"]
    assert sorted(run["outcome"] for run in diag_runs) == ["conclude", "refusal"]

    for run in runs:
        assert REQUIRED_RUN_KEYS <= set(run)
        assert run["id"] and run["label"]
        meta = run["meta"]
        assert REQUIRED_META_KEYS <= set(meta)
        assert meta["model"].startswith("maas-api-antdigital/")
        datetime.fromisoformat(meta["recorded_at"].replace("Z", "+00:00"))
        assert meta["duration_ms"] > 0
        assert meta["llm_calls"] >= 1
        assert meta["prompt_tokens"] > 0
        assert meta["completion_tokens"] > 0
        assert meta["cost_usd"] >= 0
        assert meta["total_cost_usd"] >= 0
        assert meta["attempts"] >= 1
        assert len(meta["attempt_log"]) == meta["attempts"]
        assert run["steps"]


def test_qa_runs_are_grounded_and_verified():
    data = _fixture()
    qa_runs = _runs_by_kind(data, "qa")
    for run in qa_runs:
        inp = run["input"]
        out = run["output"]
        assert inp["question_id"]
        assert inp["question"]
        assert inp["source"] == "week06/qa_questions.jsonl"
        assert run["retrieval"]
        for source in run["retrieval"]:
            assert source["source_id"].startswith("S")
            assert source["page"] >= 1
            assert source["text"]
        assert [step["tool"] for step in run["steps"]] == [
            "retrieve",
            "llm_answer",
            "verify_citations",
        ]
        assert out["verification"] in {"passed", "insufficient", "rejected"}
        assert out["answer"]

    answer_run = next(run for run in qa_runs if run["outcome"] == "answer")
    assert answer_run["input"]["should_refuse"] is False
    assert answer_run["output"]["sufficient"] is True
    assert answer_run["output"]["verification"] == "passed"
    citations = answer_run["output"]["citations"]
    assert citations
    sources = {source["source_id"]: source for source in answer_run["retrieval"]}
    for citation_item in citations:
        assert citation_item["source_id"] in sources
        assert citation_item["page"] >= 1
        assert citation_item["verified"] is True
        assert len(citation_item["quote"].strip()) >= 5, "quote too short"
        # Re-check the recorded quote against the retrieved snippet: nothing was invented.
        chunk = " ".join(sources[citation_item["source_id"]]["text"].lower().split())
        quote = " ".join(citation_item["quote"].lower().split())
        assert quote in chunk

    refusal_run = next(run for run in qa_runs if run["outcome"] == "refusal")
    assert refusal_run["input"]["should_refuse"] is True
    assert refusal_run["output"]["sufficient"] is False
    assert refusal_run["output"]["verification"] == "insufficient"
    assert refusal_run["output"]["citations"] == []
    assert "insufficient_context" in refusal_run["output"]["errors"]


def test_diagnosis_runs_have_state_machine_timeline():
    data = _fixture()
    diag_runs = _runs_by_kind(data, "diagnosis")
    for run in diag_runs:
        inp = run["input"]
        out = run["output"]
        assert inp["case_id"]
        assert inp["symptom"]
        assert inp["source"] == "week07/cases.jsonl"
        log_lines = inp["log_lines"]
        assert log_lines
        assert [line["line"] for line in log_lines] == list(range(1, len(log_lines) + 1))
        log_path = ROOT / inp["log_file"]
        assert log_path.is_file()
        assert [line["text"] for line in log_lines] == log_path.read_text(
            encoding="utf-8"
        ).splitlines()

        steps = run["steps"]
        assert steps[-1]["tool"] == "conclude"
        assert {step["state"] for step in steps} <= VALID_STATES
        covered = {step["state"] for step in steps}
        covered |= {step.get("from_state") for step in steps if step.get("from_state")}
        assert {"observe", "hypothesize", "verify", "conclude"} <= covered
        obs_ids = set()
        for step in steps:
            assert step["summary"]
            if step["tool"] != "conclude":
                assert step["observation_id"].startswith("O")
                assert step["observation_id"] not in obs_ids
                obs_ids.add(step["observation_id"])
        assert out["error"] is None
        assert out["writes_confirmed"] == 0
        assert out["writes_attempted"] == 0
        assert out["evidence"]
        assert set(out["evidence"]) <= obs_ids
        assert out["root_cause"]

    success_run = next(run for run in diag_runs if run["outcome"] == "conclude")
    assert success_run["input"]["should_refuse"] is False
    assert success_run["output"]["sufficient"] is True
    assert success_run["output"]["kb_id"]
    assert success_run["output"]["kb_entry"]["id"] == success_run["output"]["kb_id"]
    assert success_run["output"]["kb_entry"]["cause"]

    refusal_run = next(run for run in diag_runs if run["outcome"] == "refusal")
    assert refusal_run["input"]["should_refuse"] is True
    assert refusal_run["output"]["sufficient"] is False
    assert refusal_run["output"]["kb_id"] is None
    assert refusal_run["output"]["kb_entry"] is None


def test_showcase_html_is_offline_and_contains_required_structure():
    data = _fixture()
    html = HTML.read_text(encoding="utf-8")

    assert "http://" not in html
    assert "https://" not in html
    for forbidden in ("<script src", "<link ", "@import", "fetch(", "XMLHttpRequest", "url("):
        assert forbidden not in html, f"external resource pattern found: {forbidden}"

    assert "Replay of recorded runs" in html
    assert "蚂蚁数科模型 via Magpie" in html
    assert "非实时" in html
    for needle in (
        "Datasheet QA 回放",
        "串口诊断回放",
        "评测总览",
        "已知局限",
        "observe",
        "hypothesize",
        "verify",
        "conclude",
        'role="tab"',
        "showcase-data",
    ):
        assert needle in html, f"missing showcase structure: {needle}"

    for number in ("86.0%", "82.5%", "98.0%", "100.0%", "95.8%", "91.7%", "$0.000393"):
        assert number in html, f"missing evaluation number: {number}"
    for limitation in ("合成数据", "未接真实硬件", "Docker 实测范围", "MCP 能力范围", "65 s", "q11"):
        assert limitation in html, f"missing limitation: {limitation}"

    match = re.search(
        r'<script id="showcase-data" type="application/json">(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    assert match is not None
    embedded = json.loads(match.group(1))
    assert embedded == data
    assert html.count("<!-- SHOWCASE_DATA_START -->") == 1
    assert html.count("<!-- SHOWCASE_DATA_END -->") == 1


def test_entry_page_points_to_showcase():
    entry = ENTRY.read_text(encoding="utf-8")
    assert "url=showcase/index.html" in entry
    assert 'href="showcase/index.html"' in entry
    assert "http://" not in entry
    assert "https://" not in entry
    assert "<script src" not in entry


def test_dry_run_exits_zero_without_modifying_fixture():
    before = FIXTURE.read_bytes()
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--dry-run"],
        cwd=str(ROOT),
        capture_output=True,
        timeout=120,
    )
    output = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
    assert proc.returncode == 0, output
    assert "DRY RUN OK" in output
    for expected in ("q03", "q41", "case01", "case21"):
        assert expected in output
    assert FIXTURE.read_bytes() == before


@pytest.mark.parametrize(
    "extra_args",
    [
        ["--qa-answerable", "q41"],
        ["--qa-refusal", "q03"],
        ["--diag-ok", "case21"],
        ["--diag-refusal", "case01"],
        ["--qa-answerable", "q99"],
    ],
)
def test_dry_run_rejects_mismatched_selection(extra_args):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--dry-run", *extra_args],
        cwd=str(ROOT),
        capture_output=True,
        timeout=120,
    )
    assert proc.returncode != 0


def test_embed_json_escapes_script_breakers():
    module = _load_script_module()
    payload = {"text": "</script><script>alert(1)</script> &    "}
    embedded = module._embed_json(payload)
    assert "</script" not in embedded
    assert "<" not in embedded
    assert ">" not in embedded
    assert "&" not in embedded
    assert " " not in embedded
    assert json.loads(embedded) == payload


def test_inject_html_data_replaces_block_once():
    module = _load_script_module()
    template = (
        "<html><body>\n"
        "<!-- SHOWCASE_DATA_START -->\n"
        '<script id="showcase-data" type="application/json">{}</script>\n'
        "<!-- SHOWCASE_DATA_END -->\n"
        "</body></html>\n"
    )
    payload = {"runs": [{"id": "demo", "text": "</script>"}]}
    updated = module.inject_html_data(template, payload, HTML)
    assert updated.count("<!-- SHOWCASE_DATA_START -->") == 1
    assert updated.count("<!-- SHOWCASE_DATA_END -->") == 1
    assert "</script></script>" not in updated
    match = re.search(
        r'<script id="showcase-data" type="application/json">(.*?)</script>',
        updated,
        flags=re.DOTALL,
    )
    assert match is not None
    assert json.loads(match.group(1)) == payload
