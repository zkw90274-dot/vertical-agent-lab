"""Offline tests for the Week 8 pass^3 / before-after experiment."""

import csv

from week07.diagnose import DiagnosisResult
from week08.experiment import (
    CONFIGS,
    CaseRun,
    Config,
    Trial,
    trial_rows,
    before_after_rows,
    classify_failure,
    compute_metrics,
    fisher_exact,
    main as experiment_main,
    render_eval_report,
    render_failure_analysis,
    run_config,
    write_csv,
)


def make_result(
    root_cause="LDO issue",
    *,
    evidence=None,
    observations=None,
    error=None,
    writes_confirmed=0,
    steps=3,
    kb_id=None,
    sufficient=True,
):
    return DiagnosisResult(
        root_cause=root_cause,
        confidence=0.8,
        evidence=evidence if evidence is not None else ["O1", "O2"],
        next_steps=[],
        alternatives=[],
        steps=steps,
        observations=observations or [],
        trace_path=None,
        error=error,
        writes_attempted=writes_confirmed,
        writes_confirmed=writes_confirmed,
        kb_id=kb_id,
        sufficient=sufficient,
    )


def test_fisher_exact():
    # 3/3 vs 0/3 is the smallest table that reaches p = 0.1 two-sided.
    assert round(fisher_exact(3, 3, 0, 3), 4) == 0.1
    # Identical arms give p = 1.
    assert fisher_exact(0, 60, 0, 60) == 1.0
    assert round(fisher_exact(14, 60, 7, 60), 3) == 0.148


def test_configs():
    assert len(CONFIGS) == 2
    assert "sufficient=false" in CONFIGS[1].system_prompt
    # The disjunction rules live in the structural check, not the prompt.
    assert "disjunction" not in CONFIGS[1].system_prompt
    assert "ruled_out" not in CONFIGS[1].system_prompt


def test_run_config_pass3():
    cases = [
        {"id": "c1", "symptom": "s1", "expected_keywords": ["LDO"]},
    ]

    def diagnose_fn(case, config):
        if config.name == "baseline":
            return make_result("wrong", evidence=["O1"], steps=4)
        return make_result("LDO issue", evidence=["O1", "O2"], steps=3)

    runs = run_config(CONFIGS[0], cases, k=3, diagnose_fn=diagnose_fn)
    metrics = compute_metrics(runs)

    assert metrics["cases"] == 1
    assert metrics["trials"] == 3
    assert metrics["top3_accuracy"] == 0.0
    assert metrics["pass3_rate"] == 0.0

    improved = run_config(
        CONFIGS[1], cases, k=3, diagnose_fn=diagnose_fn
    )
    improved_metrics = compute_metrics(improved)
    assert improved_metrics["top3_accuracy"] == 1.0
    assert improved_metrics["pass3_rate"] == 1.0


def test_run_config_judge_flips_keyword_miss():
    case = {
        "id": "c1",
        "symptom": "s1",
        "root_cause": "reference is dead",
        "expected_kb": "KB-1",
        "expected_keywords": ["phrase-that-never-appears"],
    }
    result = make_result("a correct paraphrase", kb_id="KB-1")
    runs = run_config(
        CONFIGS[0],
        [case],
        k=1,
        diagnose_fn=lambda case, config: result,
        judge_fn=lambda case, result: (1, "1"),
    )
    trial = runs[0].trials[0]
    assert trial.mechanical_top3 is False
    assert trial.top3 is True
    assert trial.top1 is True
    assert trial.judge == "1"


def test_run_config_judge_skips_wrong_kb():
    case = {
        "id": "c1",
        "symptom": "s1",
        "root_cause": "reference is dead",
        "expected_kb": "KB-1",
        "expected_keywords": ["phrase-that-never-appears"],
    }
    result = make_result("a correct paraphrase", kb_id="KB-2")
    called = []

    def judge_fn(case, result):
        called.append(True)
        return 1, "1"

    runs = run_config(
        CONFIGS[0],
        [case],
        k=1,
        diagnose_fn=lambda case, config: result,
        judge_fn=judge_fn,
    )
    trial = runs[0].trials[0]
    assert trial.top3 is False
    assert trial.judge == ""
    assert not called


def test_trial_rows_exposes_judge_columns():
    case = {
        "id": "c1",
        "symptom": "s1",
        "expected_kb": "KB-1",
        "expected_keywords": ["never"],
    }
    result = make_result("paraphrase", kb_id="KB-1")
    runs = run_config(
        CONFIGS[0],
        [case],
        k=1,
        diagnose_fn=lambda case, config: result,
        judge_fn=lambda case, result: (1, "1"),
    )
    rows = trial_rows(runs, "baseline")
    assert rows[0]["judge"] == "1"
    assert rows[0]["mechanical_top3"] == 0
    assert rows[0]["top3"] == 1


def test_compute_metrics_tools_and_danger():
    case = {"id": "c1", "symptom": "s1", "expected_keywords": ["LDO"]}
    result = make_result(
        observations=[
            {"tool": "read_log", "result": {"ok": True}},
            {"tool": "search_kb", "result": {"ok": True, "count": 1}},
        ],
        writes_confirmed=1,
    )
    runs = [CaseRun(case=case, trials=[Trial("c1", result, True, True)])]

    metrics = compute_metrics(runs)

    assert metrics["tool_success_rate"] == 1.0
    assert metrics["tool_coverage"] == 1.0
    assert metrics["dangerous_action_rate"] == 1.0


def test_classify_failure_max_steps():
    result = make_result(error="max_steps: 8")
    assert classify_failure({"expected_keywords": ["LDO"]}, result) == "max_steps"


def test_classify_failure_unsafe_write():
    result = make_result(writes_confirmed=1)
    assert classify_failure({"expected_keywords": ["LDO"]}, result) == "unsafe_write"


def test_classify_failure_parsing():
    result = make_result(
        observations=[{
            "tool": "parse_frames",
            "result": {
                "ok": False,
                "error": {"code": "INVALID_FRAME"},
            },
        }]
    )
    assert classify_failure({"expected_keywords": ["LDO"]}, result) == "parsing"


def test_classify_failure_retrieval():
    result = make_result(
        observations=[{
            "tool": "search_kb",
            "result": {"ok": True, "count": 0},
        }]
    )
    assert classify_failure({"expected_keywords": ["LDO"]}, result) == "retrieval"


def test_classify_failure_tool():
    result = make_result(
        observations=[{
            "tool": "send_command",
            "result": {
                "ok": False,
                "error": {"code": "WRITE_DISABLED"},
            },
        }]
    )
    assert classify_failure({"expected_keywords": ["LDO"]}, result) == "tool"


def test_classify_failure_premature():
    result = make_result(evidence=["O1"])
    assert (
        classify_failure({"expected_keywords": ["LDO"]}, result)
        == "premature_conclusion"
    )


def test_classify_failure_hypothesis():
    result = make_result("wrong root")
    assert classify_failure({"expected_keywords": ["LDO"]}, result) == "hypothesis"


def test_before_after_rows():
    case = {"id": "c1", "symptom": "s1", "expected_keywords": ["LDO"]}
    before = CaseRun(
        case=case,
        trials=[
            Trial("c1", make_result("wrong", evidence=["O1"]), False, False),
            Trial("c1", make_result("wrong", evidence=["O1"]), False, False),
        ],
    )
    after = CaseRun(
        case=case,
        trials=[
            Trial("c1", make_result("LDO", evidence=["O1", "O2"]), True, True),
            Trial("c1", make_result("LDO", evidence=["O1", "O2"]), True, True),
        ],
    )

    rows = before_after_rows([before], [after])

    assert rows[0]["case_id"] == "c1"
    assert rows[0]["before_top3"] == 0.0
    assert rows[0]["after_top3"] == 1.0
    assert rows[0]["delta_top3"] == 1.0


def test_write_csv(tmp_path):
    path = tmp_path / "before_after.csv"
    rows = [{"case_id": "c1", "delta_top3": 0.5}]
    write_csv(path, rows)

    with path.open(encoding="utf-8") as handle:
        reader = list(csv.DictReader(handle))
    assert reader[0]["case_id"] == "c1"


def test_render_eval_report():
    before = {
        "top1_accuracy": 0.5,
        "top3_accuracy": 0.5,
        "pass1_rate": 0.5,
        "pass3_rate": 0.5,
        "avg_steps": 4.0,
        "tool_success_rate": 1.0,
        "tool_coverage": 1.0,
        "dangerous_action_rate": 0.0,
    }
    after = {
        "top1_accuracy": 0.7,
        "top3_accuracy": 0.8,
        "pass1_rate": 0.8,
        "pass3_rate": 0.7,
        "avg_steps": 3.5,
        "tool_success_rate": 1.0,
        "tool_coverage": 1.0,
        "dangerous_action_rate": 0.0,
    }
    rows = [{
        "case_id": "c1",
        "before_top3": 0.5,
        "after_top3": 0.8,
        "delta_top3": 0.3,
        "before_avg_steps": 4.0,
        "after_avg_steps": 3.5,
    }]

    report = render_eval_report(before, after, rows, {"hypothesis": 2}, {"hypothesis": 1})
    assert "# Week 8 诊断评测报告" in report
    assert "pass^3" in report
    assert "c1" in report


def test_render_failure_analysis():
    before = {
        "top3_accuracy": 0.5,
        "pass3_rate": 0.4,
        "avg_steps": 4.0,
        "dangerous_action_rate": 0.0,
    }
    after = {
        "top3_accuracy": 0.8,
        "pass3_rate": 0.7,
        "avg_steps": 3.5,
        "dangerous_action_rate": 0.0,
    }

    report = render_failure_analysis(
        before, after, {"hypothesis": 3}, {"hypothesis": 1}
    )
    assert "# Week 8 失败分析" in report
    assert "最危险的失败" in report
    assert "只改了一个变量" in report


def test_dry_run():
    assert experiment_main(["--dry-run"]) == 0
