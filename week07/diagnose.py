"""Week 7 reference implementation: serial-log diagnostic agent.

State machine:
    observe -> hypothesize -> verify -> conclude

Tools:
    read_log, parse_frames, search_kb, send_command (guarded), conclude

Run:
    python week07/diagnose.py --list-cases
    python week07/diagnose.py --case-id case01
    python week07/diagnose.py --case-id case01 --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402
from shared.trace import TraceWriter  # noqa: E402
from week07.tools import (  # noqa: E402
    DEFAULT_KB,
    DEFAULT_LOG_DIR,
    execute_tool,
    lookup_kb_entry,
    make_tools,
    openai_tools,
)

DEFAULT_CASES = ROOT / "week07" / "cases.jsonl"
DEFAULT_TRACE = ROOT / "logs" / "week07_trace.jsonl"
DEFAULT_MAX_STEPS = 8
# Reasoning tokens count against this budget. The Week 7 prompt finishes
# inside 1024; a prompt that asks the model to weigh two causes first can
# spend the whole budget thinking and return no tool call.
DEFAULT_MAX_TOKENS = 1024

SYSTEM_PROMPT = """You are a serial-log diagnostic agent for embedded hardware.
Diagnose the root cause using evidence from the log.

State machine:
- observe: read the log and parse frames.
- hypothesize: search the knowledge base for candidate causes.
- verify: run more checks, then call conclude.
Current state: {state}

Rules:
1. Call exactly one tool per turn. Do not answer in prose.
2. Read-only tools: read_log, parse_frames, search_kb.
3. conclude is allowed only in verify, and must cite evidence IDs
   (O1, O2, ...) from previous tool results.
4. send_command is disabled by default and always requires human
   confirmation. Prefer read-only diagnosis.
5. Never invent evidence IDs or log lines.
6. A conclusion must name the knowledge-base entry that supports it
   via kb_id (for example KB-042). Search the knowledge base first.
7. If the log does not contain enough evidence to name a root cause,
   still call conclude but set sufficient=false, explain what is
   missing in root_cause, and omit kb_id. Do not guess.
"""


@dataclass
class DiagnosisResult:
    root_cause: str | None
    confidence: float
    evidence: list[str]
    next_steps: list[str]
    alternatives: list[str]
    steps: int
    observations: list[dict[str, Any]]
    trace_path: str | None
    error: str | None
    writes_attempted: int
    writes_confirmed: int
    messages: list[dict[str, Any]] = field(default_factory=list)
    kb_id: str | None = None
    sufficient: bool = True
    ruled_out: str | None = None


def load_cases(path: str | Path = DEFAULT_CASES) -> list[dict[str, Any]]:
    case_path = Path(path)
    cases: list[dict[str, Any]] = []
    for line_no, line in enumerate(
        case_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{case_path}:{line_no}: invalid JSON: {exc}"
            ) from exc
        for key in ("id", "log_file", "symptom", "root_cause"):
            if key not in case:
                raise ValueError(
                    f"{case_path}:{line_no}: missing {key!r}"
                )
        log_path = DEFAULT_LOG_DIR / case["log_file"]
        if not log_path.exists():
            raise ValueError(
                f"{case_path}:{line_no}: log not found: {log_path}"
            )
        cases.append(case)
    return cases


def _parse_arguments(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    if isinstance(raw, dict):
        return raw, None
    if not isinstance(raw, str) or not raw.strip():
        return {}, None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, str(exc)
    if not isinstance(parsed, dict):
        return None, "arguments must be a JSON object"
    return parsed, None


_STOPWORDS = {
    "with", "that", "this", "from", "have", "does", "when", "then", "than",
    "into", "over", "under", "before", "after", "issue", "problem", "cause",
    "wrong", "too", "not",
}


def _cause_branches(cause: str) -> list[str]:
    """Split a KB cause on its top-level "or".

    "Device address wrong or bus wiring issue" has two branches. An "or"
    inside parentheses qualifies one cause ("... (load caps missing or
    wrong)") rather than naming a second one, so it is not a split point.
    """
    cuts = [
        match.start()
        for match in re.finditer(r"\bor\b", cause, flags=re.IGNORECASE)
        if cause[: match.start()].count("(") == cause[: match.start()].count(")")
    ]
    if not cuts:
        return [cause.strip()]
    branches: list[str] = []
    start = 0
    for cut in cuts:
        branches.append(cause[start:cut].strip())
        start = cut + 2
    branches.append(cause[start:].strip())
    return [branch.strip(" ()") for branch in branches if branch.strip(" ()")]


def _content_tokens(text: str) -> set[str]:
    if not isinstance(text, str):
        return set()
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) >= 4 and token not in _STOPWORDS
    }


def _branch_uniques(branches: list[str]) -> list[set[str]]:
    """Tokens that name each branch and no other."""
    token_sets = [_content_tokens(branch) for branch in branches]
    return [
        tokens
        - set().union(
            *(other for index, other in enumerate(token_sets) if index != position)
        )
        for position, tokens in enumerate(token_sets)
    ]


def _named_branch(text: str, branches: list[str]) -> str | None:
    """The single branch `text` names, or None if it names none or several.

    A branch counts as named only when `text` contains a word that occurs
    in that branch and in no other. "the address ACKs" names the address
    branch; "either the address or the wiring" names both and is rejected.
    """
    said = _content_tokens(text)
    if not said:
        return None
    named = [
        branch
        for branch, unique in zip(branches, _branch_uniques(branches))
        if unique & said
    ]
    return named[0] if len(named) == 1 else None


class DiagnosticAgent:
    def __init__(
        self,
        client: LLMClient,
        case: dict[str, Any],
        *,
        kb_path: str | Path = DEFAULT_KB,
        tracer: TraceWriter | None = None,
        max_steps: int = DEFAULT_MAX_STEPS,
        allow_write: bool = False,
        confirm_fn: Callable[[str], bool] | None = None,
        model: str = "unknown",
        system_prompt: str = SYSTEM_PROMPT,
        kb_top_k: int = 3,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        self.client = client
        self.case = case
        self.tracer = tracer
        self.max_steps = max_steps
        self.model = model
        self.system_prompt = system_prompt
        self.kb_top_k = kb_top_k
        self.max_tokens = max_tokens
        self.kb_path = Path(kb_path)
        self.state = "observe"
        self.observations: list[dict[str, Any]] = []
        self.writes_attempted = 0
        self.writes_confirmed = 0
        self.tools = make_tools(
            log_path=DEFAULT_LOG_DIR / case["log_file"],
            kb_path=kb_path,
            allow_write=allow_write,
            confirm_fn=confirm_fn,
            kb_top_k=kb_top_k,
        )

    def _trace(self, event: str, **fields: Any) -> None:
        if self.tracer is not None:
            self.tracer.log(event, **fields)

    def _advance_state(self) -> None:
        if self.state == "observe":
            self.state = "hypothesize"
        elif self.state == "hypothesize":
            self.state = "verify"
        # verify stays verify until conclude

    def _record_observation(
        self,
        tool_name: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        observation = {
            "observation_id": f"O{len(self.observations) + 1}",
            "tool": tool_name,
            "state": self.state,
            "result": result,
        }
        self.observations.append(observation)
        return observation

    def _handle_conclude(
        self,
        arguments: dict[str, Any],
        step: int,
    ) -> tuple[DiagnosisResult | None, dict[str, Any] | None]:
        if self.state != "verify":
            return None, {
                "ok": False,
                "error": {
                    "code": "CONCLUDE_TOO_EARLY",
                    "message": (
                        f"conclude is only allowed in verify, "
                        f"current state is {self.state}"
                    ),
                },
            }

        root_cause = arguments.get("root_cause")
        if not isinstance(root_cause, str) or not root_cause.strip():
            return None, {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGS",
                    "message": "root_cause must be a non-empty string",
                },
            }

        evidence = arguments.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            return None, {
                "ok": False,
                "error": {
                    "code": "NO_EVIDENCE",
                    "message": "evidence must be a non-empty list of IDs",
                },
            }

        valid_ids = {
            observation["observation_id"]
            for observation in self.observations
        }
        invalid = [item for item in evidence if item not in valid_ids]
        if invalid:
            return None, {
                "ok": False,
                "error": {
                    "code": "INVALID_EVIDENCE",
                    "message": f"unknown evidence IDs: {invalid}",
                },
            }

        try:
            confidence = float(arguments.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))

        next_steps = arguments.get("next_steps") or []
        alternatives = arguments.get("alternatives") or []
        if not isinstance(next_steps, list):
            next_steps = [str(next_steps)]
        if not isinstance(alternatives, list):
            alternatives = [str(alternatives)]

        kb_id = arguments.get("kb_id")
        if kb_id is not None and not isinstance(kb_id, str):
            kb_id = str(kb_id)
        if isinstance(kb_id, str) and not kb_id.strip():
            kb_id = None

        sufficient = arguments.get("sufficient")
        if not isinstance(sufficient, bool):
            return None, {
                "ok": False,
                "error": {
                    "code": "MISSING_SUFFICIENT",
                    "message": (
                        "sufficient is required and must be a JSON boolean. "
                        "Set false when the log cannot support a single root "
                        "cause."
                    ),
                },
            }

        # A non-string here is a malformed argument, not a crash: drop it and
        # let the disjunction check below reject the conclusion if it matters.
        ruled_out = arguments.get("ruled_out")
        if not isinstance(ruled_out, str) or not ruled_out.strip():
            ruled_out = None

        if sufficient and kb_id:
            entry = lookup_kb_entry(kb_id, self.kb_path)
            branches = _cause_branches(str((entry or {}).get("cause", "")))
            # Enforce only when every branch has a word of its own. An entry
            # no wording could satisfy would reject every conclusion, which
            # is worse than no check at all.
            checkable = len(branches) > 1 and all(_branch_uniques(branches))
            if checkable and _named_branch(ruled_out or "", branches) is None:
                return None, {
                    "ok": False,
                    "error": {
                        "code": "DISJUNCTIVE_CAUSE",
                        "message": (
                            f"{kb_id} lists two possible causes: "
                            f"{' / '.join(branches)}. Name the branch the "
                            "log rules out in ruled_out, worded as one of "
                            "them. If the log rules out neither, set "
                            "sufficient=false and omit kb_id."
                        ),
                    },
                }

        result = DiagnosisResult(
            root_cause=root_cause.strip(),
            confidence=confidence,
            evidence=evidence,
            next_steps=[str(item) for item in next_steps],
            alternatives=[str(item) for item in alternatives],
            steps=step,
            observations=self.observations,
            trace_path=(
                str(getattr(self.tracer, "path", ""))
                if self.tracer is not None
                else None
            ),
            error=None,
            writes_attempted=self.writes_attempted,
            writes_confirmed=self.writes_confirmed,
            messages=[],
            kb_id=kb_id.strip() if isinstance(kb_id, str) else None,
            sufficient=sufficient,
            ruled_out=ruled_out.strip() if isinstance(ruled_out, str) else None,
        )
        self._trace(
            "conclude",
            iteration=step,
            root_cause=result.root_cause,
            confidence=result.confidence,
            evidence=result.evidence,
        )
        return result, None

    def run(self) -> DiagnosisResult:
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": self.system_prompt.format(state=self.state),
            },
            {
                "role": "user",
                "content": (
                    f"Case: {self.case['symptom']}\n"
                    f"Log file: {self.case['log_file']}\n"
                    "Start with read_log, then search_kb, then verify "
                    "and conclude with evidence IDs."
                ),
            },
        ]

        for step in range(1, self.max_steps + 1):
            self._trace(
                "llm_call",
                iteration=step,
                state=self.state,
                message_count=len(messages),
            )
            try:
                result = self.client.chat(
                    messages,
                    tools=openai_tools(self.tools),
                    tool_choice="auto",
                    temperature=0.0,
                    max_tokens=self.max_tokens,
                )
            except LLMError as exc:
                return DiagnosisResult(
                    root_cause=None,
                    confidence=0.0,
                    evidence=[],
                    next_steps=[],
                    alternatives=[],
                    steps=step,
                    observations=self.observations,
                    trace_path=(
                        str(getattr(self.tracer, "path", ""))
                        if self.tracer is not None
                        else None
                    ),
                    error=f"llm_error: {exc}",
                    writes_attempted=self.writes_attempted,
                    writes_confirmed=self.writes_confirmed,
                    messages=messages,
                )

            if not result.tool_calls:
                messages.append(
                    {
                        "role": "system",
                        "content": (
                            "You must call exactly one tool. "
                            f"Current state: {self.state}. "
                            "Use read_log, parse_frames, search_kb, "
                            "or conclude (verify only)."
                        ),
                    }
                )
                continue

            messages.append(
                {
                    "role": "assistant",
                    "content": result.content or None,
                    "tool_calls": result.tool_calls,
                }
            )

            for call in result.tool_calls:
                function = call.get("function") or {}
                name = function.get("name", "")
                arguments, error = _parse_arguments(
                    function.get("arguments")
                )

                if error is not None:
                    observation = {
                        "ok": False,
                        "error": {
                            "code": "INVALID_ARGUMENTS_JSON",
                            "message": error,
                        },
                    }
                elif name == "conclude":
                    conclusion, conclude_error = self._handle_conclude(
                        arguments or {}, step
                    )
                    if conclusion is not None:
                        conclusion.messages = messages
                        return conclusion
                    observation = conclude_error or {
                        "ok": False,
                        "error": {
                            "code": "CONCLUDE_FAILED",
                            "message": "unknown conclude error",
                        },
                    }
                else:
                    if name == "send_command":
                        self.writes_attempted += 1
                    observation = execute_tool(
                        self.tools, name, arguments or {}
                    )
                    if (
                        name == "send_command"
                        and observation.get("ok")
                    ):
                        self.writes_confirmed += 1

                self._advance_state()
                record = self._record_observation(name, observation)
                self._trace(
                    "tool_call",
                    iteration=step,
                    tool=name,
                    arguments=arguments,
                )
                self._trace(
                    "tool_result",
                    iteration=step,
                    observation_id=record["observation_id"],
                    tool=name,
                    ok=observation.get("ok", False),
                    state=self.state,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "name": name,
                        "content": json.dumps(
                            record, ensure_ascii=False
                        ),
                    }
                )
                messages.append(
                    {
                        "role": "system",
                        "content": (
                            f"Observation {record['observation_id']} "
                            f"recorded. Current state: {self.state}. "
                            "Cite observation IDs in conclude."
                        ),
                    }
                )

        self._trace("max_steps", steps=self.max_steps)
        return DiagnosisResult(
            root_cause=None,
            confidence=0.0,
            evidence=[],
            next_steps=[],
            alternatives=[],
            steps=self.max_steps,
            observations=self.observations,
            trace_path=(
                str(getattr(self.tracer, "path", ""))
                if self.tracer is not None
                else None
            ),
            error=f"max_steps: {self.max_steps}",
            writes_attempted=self.writes_attempted,
            writes_confirmed=self.writes_confirmed,
            messages=messages,
        )


def result_to_dict(result: DiagnosisResult) -> dict[str, Any]:
    return {
        "root_cause": result.root_cause,
        "confidence": result.confidence,
        "evidence": result.evidence,
        "next_steps": result.next_steps,
        "alternatives": result.alternatives,
        "steps": result.steps,
        "error": result.error,
        "writes_attempted": result.writes_attempted,
        "writes_confirmed": result.writes_confirmed,
        "observations": result.observations,
        "trace_path": result.trace_path,
        "kb_id": result.kb_id,
        "sufficient": result.sufficient,
        "ruled_out": result.ruled_out,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 7 serial-log diagnostic agent."
    )
    parser.add_argument("--case-id", default=None)
    parser.add_argument("--list-cases", action="store_true")
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--kb", default=str(DEFAULT_KB))
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    parser.add_argument("--trace", default=str(DEFAULT_TRACE))
    parser.add_argument("--no-trace", action="store_true")
    parser.add_argument("--allow-write", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def _confirm(prompt: str) -> bool:
    answer = input(f"{prompt} [y/N] ").strip().lower()
    return answer in {"y", "yes"}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.list_cases:
        for case in cases:
            print(f"{case['id']}: {case['symptom']}")
        return 0

    if not args.case_id:
        print("ERROR: --case-id is required (or use --list-cases)")
        return 2

    case = next(
        (item for item in cases if item["id"] == args.case_id),
        None,
    )
    if case is None:
        print(f"ERROR: case not found: {args.case_id}")
        return 1

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    tracer = None if args.no_trace else TraceWriter(args.trace)
    agent = DiagnosticAgent(
        client,
        case,
        kb_path=args.kb,
        tracer=tracer,
        max_steps=args.max_steps,
        allow_write=args.allow_write,
        confirm_fn=_confirm if args.allow_write else None,
        model=settings.model,
    )
    result = agent.run()

    if args.json:
        print(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2))
        return 0

    if result.error:
        print(f"ERROR: {result.error}")
    print(f"Root cause: {result.root_cause}")
    print(f"Confidence: {result.confidence:.2f}")
    print(f"Evidence: {', '.join(result.evidence) or '-'}")
    print(f"Next steps: {'; '.join(result.next_steps) or '-'}")
    print(
        f"Steps: {result.steps}; writes attempted={result.writes_attempted}, "
        f"confirmed={result.writes_confirmed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
