"""Regression tests for the v2 hard-case repairs (2026-12-14).

Two synthetic fixtures contradicted their own labels:

- hard10's log said the clock fell back to the internal oscillator while the
  label said the HSE blocked boot.  The log now blocks in clock init.
- hard05's log fitted 12 pF caps (6 pF in series) against a 6 pF CL spec and
  claimed the oscillator ran fast.  More load capacitance makes a crystal
  slow; the fixture now fits 3 pF caps, which is below spec and runs fast.

The keyword grader is literal substring matching, so a correct diagnosis that
uses a different but equivalent phrase scores zero.  The accepted paraphrases
below were added only after checking they do not occur in the case logs or
symptoms.  Each acceptance test has a negative control that must still fail.
"""

from pathlib import Path

from week07.diagnose import DiagnosisResult, _cause_branches, load_cases
from week07.eval_diagnose import grade_case
from week07.tools import lookup_kb_entry

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "week08" / "hard_cases.jsonl"
LOGS = ROOT / "week07" / "logs"


def _result(text: str, kb_id: str) -> DiagnosisResult:
    return DiagnosisResult(
        root_cause=text,
        confidence=0.9,
        evidence=[],
        next_steps=[],
        alternatives=[],
        steps=1,
        observations=[],
        trace_path=None,
        error=None,
        writes_attempted=0,
        writes_confirmed=0,
        kb_id=kb_id,
        sufficient=True,
    )


def _case(case_id: str) -> dict:
    return next(case for case in load_cases(CASES) if case["id"] == case_id)


def test_hard10_log_makes_hse_the_boot_blocker():
    text = (LOGS / "hard10.log").read_text(encoding="utf-8").lower()
    assert "falling back" not in text
    assert "clock init blocked" in text
    assert "hse" in text
    assert "iwdg" in text


def test_hard17_log_leaves_the_missing_mux_as_the_only_fault():
    text = (LOGS / "hard17.log").read_text(encoding="utf-8").lower()
    # Both lines idle high on the pull-ups.  A low SCL would imply a second,
    # independent wiring fault and legitimately force a refusal.
    assert "scl (pb6) reads 3.29 v" in text
    assert "sda (pb7) reads 3.29 v" in text
    assert "0.00 v" not in text
    # The missing alternate-function mux must still be visible.
    assert "mode = input" in text
    assert "afr = 0" in text


def test_kb102_stays_single_branch_without_absence_evidence_scope():
    entry = lookup_kb_entry("KB-102")
    assert entry is not None
    cause = entry["cause"]
    # round 15 added "with no earlier fault blocking progress" to scope out
    # hard10; it let hard14's "no fault record stored" satisfy the clause and
    # was reverted.  Keep the cause free of that negative-evidence phrase.
    assert "no earlier fault" not in cause.lower()
    # Keep KB-102 single-branch: a top-level "or" here would make the
    # structural contract demand ruled_out on every watchdog conclusion.
    assert len(_cause_branches(cause)) == 1


def test_hard10_accepts_hse_oscillator_wording():
    case = _case("hard10")
    text = (
        "The HSE oscillator never starts, so clock init blocks and the "
        "IWDG resets the board before main()."
    )
    _, top3, reason = grade_case(case, _result(text, "KB-115"))
    assert top3, reason


def test_hard01_log_rules_out_the_configuration_branch():
    log = (LOGS / "hard01.log").read_text(encoding="utf-8").lower()
    case = _case("hard01")
    assert "buffer enable = 1" in log
    assert "external reference" in log
    assert "not powered" in case["root_cause"].lower()
    assert "reference is not configured" not in case["accept_keywords"]


def test_hard05_fixture_is_physically_consistent():
    log = (LOGS / "hard05.log").read_text(encoding="utf-8")
    case = _case("hard05")
    assert "3 pF each" in log
    assert "32.770 kHz" in log
    assert "12 pF" not in log
    assert "below" in case["root_cause"].lower()


def test_accepted_paraphrases_pass():
    accepted = [
        (
            "hard01",
            "KB-105",
            "The external ADC reference input is not powered, so every "
            "conversion returns zero.",
        ),
        (
            "hard02",
            "KB-104",
            "SPI mode mismatch: the host samples on the rising edge while "
            "the device drives on the falling edge.",
        ),
        (
            "hard03",
            "KB-111",
            "The pin is left configured as a plain GPIO output with the "
            "alternate-function register still 0.",
        ),
        (
            "hard09",
            "KB-110",
            "Sensor task stack exhaustion: the high-water mark leaves only "
            "8 bytes free.",
        ),
        (
            "hard11",
            "KB-101",
            "Checksum coverage mismatch: payload only (0x0D) versus header "
            "plus payload (0x1A).",
        ),
        (
            "hard11",
            "KB-101",
            "Checksum scope mismatch: the firmware checks payload only "
            "while the peer checks header plus payload.",
        ),
        (
            "hard17",
            "KB-111",
            "The I2C pins are not muxed to the alternate-function selector.",
        ),
        (
            "hard05",
            "KB-113",
            "RTC drift caused by a load-capacitance mismatch: 3 pF caps "
            "against a 6 pF CL specification.",
        ),
    ]
    for case_id, kb_id, text in accepted:
        _, top3, reason = grade_case(_case(case_id), _result(text, kb_id))
        assert top3, f"{case_id}: {reason}"


def test_negative_controls_still_fail():
    rejected = [
        ("hard01", "KB-105", "The ADC calibration factor is wrong."),
        ("hard02", "KB-104", "The sensor payload is corrupted in transit."),
        ("hard03", "KB-111", "The timer clock is disabled, so the timer never counts."),
        ("hard09", "KB-110", "The heap is fragmented after heavy traffic."),
        ("hard11", "KB-101", "The payload bytes are corrupted in transit."),
        ("hard17", "KB-111", "The I2C device address is wrong."),
    ]
    for case_id, kb_id, text in rejected:
        _, top3, reason = grade_case(_case(case_id), _result(text, kb_id))
        assert not top3, f"{case_id}: unexpected pass ({reason})"
