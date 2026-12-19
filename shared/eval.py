"""Minimal evaluation harness: run tasks k times and compute pass^k."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class Task:
    id: str
    input: Any
    grade: Callable[[Any], bool]


def run_once(agent: Callable[[Any], Any], task: Task) -> tuple[bool, Any]:
    """Run one trial and return (success, trace)."""
    trace = agent(task.input)
    return bool(task.grade(trace)), trace


def pass_hat_k(
    agent: Callable[[Any], Any],
    tasks: list[Task],
    k: int = 5,
) -> dict[str, dict[str, Any]]:
    """Run each task k times.

    Returns a report with per-task success_rate, pass_k (all k succeeded),
    and the traces that failed.
    """
    if k < 1:
        raise ValueError("k must be >= 1")

    report: dict[str, dict[str, Any]] = {}
    for task in tasks:
        runs = [run_once(agent, task) for _ in range(k)]
        outcomes = [ok for ok, _ in runs]
        report[task.id] = {
            "success_rate": sum(outcomes) / k,
            "pass_k": all(outcomes),
            "fail_traces": [trace for ok, trace in runs if not ok],
            "traces": [trace for _, trace in runs],
            "outcomes": outcomes,
        }
    return report


def summarize(report: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Aggregate a pass_hat_k report."""
    total = len(report)
    if total == 0:
        return {"tasks": 0, "avg_success_rate": 0.0, "pass_k_rate": 0.0}
    return {
        "tasks": total,
        "avg_success_rate": sum(
            item["success_rate"] for item in report.values()
        ) / total,
        "pass_k_rate": sum(
            1 for item in report.values() if item["pass_k"]
        ) / total,
    }
