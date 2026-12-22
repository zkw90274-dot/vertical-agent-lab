"""Offline tests for the Week 7 semantic-judge bias probes."""

from __future__ import annotations

from types import SimpleNamespace

from week07 import judge_bias_probe as probe


class AlwaysFirst:
    def chat(self, messages, **kwargs):
        return SimpleNamespace(content="1")


class KeywordPicker:
    def __init__(self, target):
        self.target = target

    def chat(self, messages, **kwargs):
        for line in messages[-1]["content"].splitlines():
            stripped = line.strip()
            if stripped[:2] in ("1.", "2.", "3.") and self.target in stripped:
                return SimpleNamespace(content=stripped.split(".", 1)[0])
        return SimpleNamespace(content="NONE")


class LongestPicker:
    def chat(self, messages, **kwargs):
        best = (0, "NONE")
        for line in messages[-1]["content"].splitlines():
            stripped = line.strip()
            if stripped[:2] in ("1.", "2.", "3."):
                body = stripped.split(".", 1)[1].strip()
                if len(body) > best[0]:
                    best = (len(body), stripped.split(".", 1)[0])
        return SimpleNamespace(content=best[1])


def test_position_probe_detects_slot_bias():
    result = probe.position_probe(
        AlwaysFirst(), probe.DEFAULT_CASE, probe.GOLD_CANDIDATE, probe.DISTRACTOR_CANDIDATE
    )
    assert result["first_order_choice"] == "gold"
    assert result["swapped_order_choice"] == "distractor"
    assert result["position_bias"] is True


def test_position_probe_consistent_content_picker():
    result = probe.position_probe(
        KeywordPicker("regulator output"),
        probe.DEFAULT_CASE,
        probe.GOLD_CANDIDATE,
        probe.DISTRACTOR_CANDIDATE,
    )
    assert result["position_bias"] is False
    assert result["gold_chosen_in_both"] is True


def test_verbosity_probe_detects_length_bias():
    gold = "GOLD root cause: 3.3 V rail missing"
    distractor = "short cause"
    result = probe.verbosity_probe(
        LongestPicker(), probe.DEFAULT_CASE, gold, distractor, filler=" padded text" * 20
    )
    assert result["baseline_choice"] == "gold"
    assert result["padded_choice"] == "distractor"
    assert result["verbosity_bias"] is True


def test_self_test_main_prints_probe_report(capsys):
    assert probe.main([]) == 0
    out = capsys.readouterr().out
    assert "position_bias" in out
    assert "verbosity_bias" in out
    assert "not calibrated" in out
