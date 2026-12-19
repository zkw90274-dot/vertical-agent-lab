"""Blind LLM adjudication for keyword-grader misses.

The keyword grader in ``eval_diagnose`` is literal: a correct diagnosis that
says "no working voltage reference" instead of "reference input" scores zero.
Adding a synonym after every observed miss turns the grader into a fit to the
model's wording.

This module is the escape hatch.  It is called only when

- the mechanical grader says ``wrong_root_cause``,
- the run produced a conclusion (``sufficient``), and
- the KB gate passed.

The judge sees the case's gold root cause, its decisive observation, and the
candidate answers numbered 1..n.  It does not see the arm, the trial number or
the mechanical verdict.  It answers with the first matching candidate number,
or ``NONE``.
"""

from __future__ import annotations

import re
from typing import Any

from shared.llm import LLMClient

JUDGE_SYSTEM = (
    "You are a strict hardware-diagnosis grader. You compare candidate "
    "answers with a reference root cause. Reply with the number of the "
    "first matching candidate, or NONE."
)

JUDGE_TEMPLATE = """Case symptom: {symptom}
Reference root cause: {root_cause}
Decisive observation: {discriminator}
Candidate answers:
{candidates}

Which candidate, if any, identifies the SAME physical root cause as the reference?
Wording may differ. Do NOT accept a candidate that names a different cause,
a downstream symptom, or only restates the log.
Reply with the first matching number (1, 2, 3, ...) or NONE. Nothing else."""


def _candidates(result: Any) -> list[str]:
    texts = [result.root_cause or ""]
    texts.extend(alternative for alternative in result.alternatives[:2])
    return texts


def judge_root_cause(
    client: LLMClient,
    case: dict[str, Any],
    result: Any,
    model: str | None = None,
) -> tuple[int | None, str]:
    """Return (candidate index or None, raw verdict text).

    The caller decides whether the verdict changes the score.  A malformed
    answer returns ``(None, "unparsed: ...")``; it is logged, not guessed.
    """
    candidates = _candidates(result)
    numbered = "\n".join(
        f"{index}. {text}" for index, text in enumerate(candidates, start=1)
    )
    prompt = JUDGE_TEMPLATE.format(
        symptom=case.get("symptom", ""),
        root_cause=case.get("root_cause", ""),
        discriminator=case.get("discriminator", ""),
        candidates=numbered,
    )
    response = client.chat(
        [
            {"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        temperature=0.0,
        # The gateway counts hidden reasoning against max_tokens. 8 and 256
        # were both spent before the one-word verdict (finish_reason=length),
        # so use the same budget as the diagnosis call.
        max_tokens=1024,
        model=model,
    )
    text = (response.content or "").strip()
    match = re.search(r"\b([1-9])\b", text)
    if match:
        index = int(match.group(1))
        if 1 <= index <= len(candidates):
            return index, text[:120]
        return None, f"out-of-range: {text[:120]}"
    if text.upper().startswith("NONE"):
        return None, text[:120]
    return None, f"unparsed: {text[:120]}"
