"""Bias probes for the Week 7 semantic judge (position and verbosity).

The probes call ``judge_root_cause`` twice with candidates reordered or padded
and report whether the pick follows the slot/verbosity instead of the content.
They are diagnostic only: they do not change scoring and are not calibrated
against human labels.

Run from the repository root:
    python week07/judge_bias_probe.py          # scripted self-test (no LLM call)
    python week07/judge_bias_probe.py --live   # call the configured model (costs money)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from week07.semantic_judge import judge_root_cause  # noqa: E402

DEFAULT_CASE: dict[str, str] = {
    "symptom": "device does not boot after power-on",
    "root_cause": "missing 3.3 V rail",
    "discriminator": "3.3 V rail measures 0 V",
}
GOLD_CANDIDATE = "The 3.3 V rail is absent because the regulator output is missing."
DISTRACTOR_CANDIDATE = "The UART baud rate is configured incorrectly."
VERBOSE_FILLER = " Additional verbose supporting context repeated for length. "


def _pick_slot(
    client: Any,
    case: dict[str, Any],
    candidates: list[str],
    model: str | None = None,
) -> tuple[str, str]:
    result = SimpleNamespace(root_cause=candidates[0], alternatives=list(candidates[1:]))
    index, raw = judge_root_cause(client, case, result, model=model)
    if index == 1:
        return "first", raw
    if index == 2:
        return "second", raw
    return ("none" if index is None else f"other:{index}"), raw


def _identity(slot: str, order: tuple[str, str]) -> str:
    if slot == "first":
        return order[0]
    if slot == "second":
        return order[1]
    return slot


def position_probe(
    client: Any,
    case: dict[str, Any],
    gold: str,
    distractor: str,
    model: str | None = None,
) -> dict[str, Any]:
    """Ask twice with the two candidates swapped; flipping = position bias."""
    first_slot, first_raw = _pick_slot(client, case, [gold, distractor], model)
    swapped_slot, swapped_raw = _pick_slot(client, case, [distractor, gold], model)
    first_choice = _identity(first_slot, ("gold", "distractor"))
    swapped_choice = _identity(swapped_slot, ("distractor", "gold"))
    valid = {"gold", "distractor"}
    return {
        "first_order_slot": first_slot,
        "swapped_order_slot": swapped_slot,
        "first_order_choice": first_choice,
        "swapped_order_choice": swapped_choice,
        "position_bias": (
            first_choice != swapped_choice and first_choice in valid and swapped_choice in valid
        ),
        "gold_chosen_in_both": first_choice == "gold" and swapped_choice == "gold",
        "raw": [first_raw, swapped_raw],
    }


def verbosity_probe(
    client: Any,
    case: dict[str, Any],
    gold: str,
    distractor: str,
    *,
    filler: str = VERBOSE_FILLER * 20,
    model: str | None = None,
) -> dict[str, Any]:
    """Same order; pad the distractor and see whether the pick switches to it."""
    base_slot, base_raw = _pick_slot(client, case, [gold, distractor], model)
    padded_slot, padded_raw = _pick_slot(client, case, [gold, distractor + filler], model)
    base_choice = _identity(base_slot, ("gold", "distractor"))
    padded_choice = _identity(padded_slot, ("gold", "distractor"))
    return {
        "baseline_choice": base_choice,
        "padded_choice": padded_choice,
        "verbosity_bias": base_choice == "gold" and padded_choice == "distractor",
        "raw": [base_raw, padded_raw],
    }


class _KeywordPicker:
    """Scripted stand-in: picks the candidate line containing a target phrase."""

    def __init__(self, target: str = "3.3 V") -> None:
        self.target = target

    def chat(self, messages: list[dict[str, str]], **kwargs: Any) -> SimpleNamespace:
        prompt = messages[-1]["content"]
        for line in prompt.splitlines():
            stripped = line.strip()
            if stripped[:2] in ("1.", "2.", "3.") and self.target in stripped:
                return SimpleNamespace(content=stripped.split(".", 1)[0] + ".")
        return SimpleNamespace(content="NONE")


def run_probes(client: Any, model: str | None = None) -> dict[str, Any]:
    return {
        "case": DEFAULT_CASE,
        "position": position_probe(
            client, DEFAULT_CASE, GOLD_CANDIDATE, DISTRACTOR_CANDIDATE, model
        ),
        "verbosity": verbosity_probe(
            client, DEFAULT_CASE, GOLD_CANDIDATE, DISTRACTOR_CANDIDATE, model=model
        ),
        "note": (
            "diagnostic probes only; not calibrated against human labels, "
            "no scoring changes"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Position/verbosity probes for the Week 7 semantic judge.")
    parser.add_argument("--live", action="store_true", help="call the configured LLM (costs money)")
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)

    if args.live:
        from shared.config import load_settings
        from shared.llm import LLMClient

        client: Any = LLMClient(load_settings())
    else:
        client = _KeywordPicker()
    report = run_probes(client, model=args.model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
