"""Offline tests for Week 12 eval summary and worst-case drill."""

import csv
from pathlib import Path

from week12.eval_summary import (
    _week6_rows,
    collect,
    main as summary_main,
    render_markdown,
    write_csv,
)
from week12.worst_case_drill import main as drill_main, render_report, run_drill

ROOT = Path(__file__).resolve().parents[1]


def test_collect_includes_week5_and_week11():
    rows = collect(ROOT)
    areas = {row["area"] for row in rows}

    assert "RAG 检索" in areas
    assert "服务指标" in areas
    assert any(row["metric"] == "top-5 准确率" for row in rows)


def test_collect_marks_pending(tmp_path):
    """On an empty root every artifact is pending — including Week 6."""
    rows = collect(tmp_path)
    pending = [
        row for row in rows
        if row["status"] == "pending"
    ]
    artifacts = {row["artifact"] for row in pending}

    assert "week06/qa_eval_report.md" in artifacts
    assert "week07/diagnosis_eval.md" in artifacts
    assert "week08/eval_report.md" in artifacts


def test_collect_parses_week6_report():
    """A real Week 6 report becomes per-metric rows, not one `已生成` row."""
    report = (
        "| 指标 | 数值 |\n"
        "|---|---|\n"
        "| 总体准确率 | 86.0% |\n"
        "| 可答题准确率 | 82.5% |\n"
        "| 拒答准确率 | 100.0% |\n"
        "| 引用有效率 | 82.5% |\n"
        "| P95 延迟 | 4915.0 ms |\n"
    )
    rows = _week6_rows(report)
    values = {row["metric"]: row["value"] for row in rows}

    assert values["总体准确率"] == "86.0%"
    assert values["P95 延迟"] == "4915.0 ms"
    assert all(row["status"] == "real run" for row in rows)


def test_collect_does_not_duplicate_week6(tmp_path):
    week06 = tmp_path / "week06"
    week06.mkdir()
    (week06 / "qa_eval_report.md").write_text(
        "| 指标 | 数值 |\n|---|---|\n| 总体准确率 | 86.0% |\n",
        encoding="utf-8",
    )
    rows = collect(tmp_path)
    week6 = [row for row in rows if row["artifact"] == "week06/qa_eval_report.md"]

    assert week6
    assert not any(row["metric"] == "完整评测结果" for row in week6)


def test_render_markdown():
    rows = [
        {
            "area": "RAG 检索",
            "artifact": "week05/retrieval_eval.md",
            "metric": "top-5 准确率",
            "value": "95.0%",
            "status": "sample dataset",
        },
        {
            "area": "Week 6 QA",
            "artifact": "week06/qa_eval_report.md",
            "metric": "完整评测结果",
            "value": "待真实运行",
            "status": "pending",
        },
    ]

    report = render_markdown(rows)

    assert "# Week 12 评测汇总" in report
    assert "top-5 准确率" in report
    assert "待真实运行" in report


def test_write_csv(tmp_path):
    rows = collect(ROOT)
    path = tmp_path / "eval_table.csv"
    write_csv(path, rows)

    with path.open(encoding="utf-8") as handle:
        reader = list(csv.DictReader(handle))

    assert len(reader) == len(rows)
    assert "area" in reader[0]


def test_summary_cli(tmp_path):
    assert summary_main(["--out", str(tmp_path)]) == 0
    assert (tmp_path / "eval_summary.md").exists()
    assert (tmp_path / "eval_table.csv").exists()


def test_drill_all_pass(tmp_path):
    results = run_drill(tmp_path)

    assert len(results) == 6
    assert all(result.passed for result in results)

    names = {result.name for result in results}
    assert "提示注入" in names
    assert "工具失败" in names
    assert "模型超时" in names
    assert "预算超支" in names
    assert "未确认写操作" in names
    assert "间接注入与重复写" in names


def test_render_drill_report():
    from week12.worst_case_drill import DrillResult

    results = [
        DrillResult("提示注入", "BLOCK", "BLOCK", True, "ok"),
        DrillResult("工具失败", "error", "no error", False, "bad"),
    ]

    report = render_report(results)

    assert "# Week 12 最坏情况演练" in report
    assert "PASS" in report
    assert "FAIL" in report


def test_drill_cli(tmp_path):
    out = tmp_path / "worst_case_drill.md"
    assert drill_main(out) == 0
    assert out.exists()
    assert "# Week 12 最坏情况演练" in out.read_text(encoding="utf-8")
