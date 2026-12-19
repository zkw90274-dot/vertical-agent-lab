"""Week 3 reference implementation: ReAct-style tool loop with trace.

Run:
    python week03/agent.py "2+2 等于多少？"
    python week03/agent.py "查一下本地资料里有没有 TPS54331"
    python week03/agent.py --interactive
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402
from shared.trace import TraceWriter  # noqa: E402
from week03.tools import execute_tool, openai_tools  # noqa: E402

DEFAULT_MAX_STEPS = 6
DEFAULT_TRACE = ROOT / "logs" / "week03_trace.jsonl"
DEFAULT_SANDBOX = ROOT / "data" / "raw"
DEFAULT_SYSTEM = (
    "You are a careful engineering assistant. Use tools when needed. "
    "If a tool fails, explain and try another approach. "
    "Never invent tool results."
)


class AgentMaxStepsError(RuntimeError):
    """Raised when the agent does not finish within max_steps."""


@dataclass
class AgentResult:
    content: str
    steps: int
    tool_calls: int
    messages: list[dict[str, Any]] = field(default_factory=list)
    trace_path: str | None = None
    error: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


class ReActAgent:
    def __init__(
        self,
        client: LLMClient,
        *,
        max_steps: int = DEFAULT_MAX_STEPS,
        tracer: TraceWriter | None = None,
        model: str = "unknown",
        system_prompt: str = DEFAULT_SYSTEM,
        sandbox: str | Path | None = None,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        self.client = client
        self.max_steps = max_steps
        self.tracer = tracer
        self.model = model
        self.system_prompt = system_prompt
        self.sandbox = sandbox or DEFAULT_SANDBOX

    def run(self, user_input: str) -> AgentResult:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_input},
        ]
        tool_call_count = 0
        total_prompt = 0
        total_completion = 0
        total_cost = 0.0
        total_latency = 0.0

        for step in range(1, self.max_steps + 1):
            if self.tracer is not None:
                self.tracer.log("llm_call", iteration=step, message_count=len(messages))

            result = self.client.chat(
                messages,
                tools=openai_tools(),
                tool_choice="auto",
                temperature=0.0,
            )
            total_prompt += result.prompt_tokens
            total_completion += result.completion_tokens
            total_cost += result.cost_usd
            total_latency += result.latency_ms

            if not result.tool_calls:
                if self.tracer is not None:
                    self.tracer.log("final", iteration=step, content=result.content)
                return AgentResult(
                    content=result.content,
                    steps=step,
                    tool_calls=tool_call_count,
                    messages=messages,
                    trace_path=(
                        str(getattr(self.tracer, "path", ""))
                        if self.tracer is not None
                        else None
                    ),
                    prompt_tokens=total_prompt,
                    completion_tokens=total_completion,
                    cost_usd=total_cost,
                    latency_ms=total_latency,
                )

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
                raw_args = function.get("arguments") or "{}"

                try:
                    arguments = (
                        raw_args if isinstance(raw_args, dict)
                        else json.loads(raw_args)
                    )
                except (json.JSONDecodeError, TypeError) as exc:
                    arguments = None
                    observation = {
                        "ok": False,
                        "error": {
                            "code": "INVALID_ARGUMENTS_JSON",
                            "message": str(exc),
                        },
                    }
                else:
                    if not isinstance(arguments, dict):
                        observation = {
                            "ok": False,
                            "error": {
                                "code": "INVALID_ARGS",
                                "message": "arguments must be a JSON object",
                            },
                        }
                    else:
                        observation = execute_tool(
                            name,
                            arguments,
                            sandbox=self.sandbox,
                        )

                if self.tracer is not None:
                    self.tracer.log(
                        "tool_call",
                        iteration=step,
                        tool=name,
                        args=arguments if arguments is not None else raw_args,
                    )
                    self.tracer.log(
                        "tool_result",
                        iteration=step,
                        tool=name,
                        ok=observation.get("ok", False),
                        result=observation,
                    )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "name": name,
                        "content": json.dumps(observation, ensure_ascii=False),
                    }
                )
                tool_call_count += 1

        if self.tracer is not None:
            self.tracer.log("max_steps", steps=self.max_steps)
        error = AgentMaxStepsError(
            f"Agent exceeded max_steps={self.max_steps} without a final answer"
        )
        error.steps = self.max_steps
        error.tool_calls = tool_call_count
        error.prompt_tokens = total_prompt
        error.completion_tokens = total_completion
        error.cost_usd = total_cost
        error.latency_ms = total_latency
        raise error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 3 ReAct-style tool loop (reference implementation)."
    )
    parser.add_argument("prompt", nargs="*", help="user question")
    parser.add_argument("--interactive", "-i", action="store_true")
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    parser.add_argument("--sandbox", default=str(DEFAULT_SANDBOX))
    parser.add_argument("--trace", default=str(DEFAULT_TRACE))
    parser.add_argument("--no-trace", action="store_true")
    parser.add_argument("--system", default=DEFAULT_SYSTEM)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
        client = LLMClient(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1

    tracer = None if args.no_trace else TraceWriter(args.trace)
    agent = ReActAgent(
        client,
        max_steps=args.max_steps,
        tracer=tracer,
        model=settings.model,
        system_prompt=args.system,
        sandbox=args.sandbox,
    )

    def run_one(text: str) -> int:
        try:
            result = agent.run(text)
        except (LLMError, AgentMaxStepsError) as exc:
            print(f"ERROR: {exc}")
            return 1
        print(result.content)
        print(
            f"\n[steps={result.steps}, tool_calls={result.tool_calls}, "
            f"trace={result.trace_path or 'disabled'}]"
        )
        return 0

    if args.interactive:
        print("Interactive mode. Commands: /exit")
        while True:
            try:
                text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nbye")
                return 0
            if text in {"/exit", "/quit"}:
                print("bye")
                return 0
            if text:
                run_one(text)

    prompt = " ".join(args.prompt).strip()
    if not prompt:
        parser.print_help()
        return 2
    return run_one(prompt)


if __name__ == "__main__":
    raise SystemExit(main())
