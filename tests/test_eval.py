from shared.eval import Task, pass_hat_k, summarize


def test_pass_hat_k_all_success():
    agent = lambda _input: "ok"
    tasks = [Task("t1", "x", lambda output: output == "ok")]

    report = pass_hat_k(agent, tasks, k=3)

    assert report["t1"]["success_rate"] == 1.0
    assert report["t1"]["pass_k"] is True
    assert report["t1"]["fail_traces"] == []


def test_pass_hat_k_flaky_agent():
    calls = {"n": 0}

    def agent(_input):
        calls["n"] += 1
        return "ok" if calls["n"] % 2 == 0 else "bad"

    tasks = [Task("t1", "x", lambda output: output == "ok")]

    report = pass_hat_k(agent, tasks, k=2)

    assert report["t1"]["success_rate"] == 0.5
    assert report["t1"]["pass_k"] is False
    assert len(report["t1"]["fail_traces"]) == 1


def test_summarize():
    report = {
        "a": {"success_rate": 1.0, "pass_k": True, "fail_traces": []},
        "b": {"success_rate": 0.5, "pass_k": False, "fail_traces": ["x"]},
    }

    summary = summarize(report)

    assert summary["tasks"] == 2
    assert summary["avg_success_rate"] == 0.75
    assert summary["pass_k_rate"] == 0.5


def test_summarize_empty():
    assert summarize({}) == {
        "tasks": 0,
        "avg_success_rate": 0.0,
        "pass_k_rate": 0.0,
    }
