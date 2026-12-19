"""Week 1 reference implementation: CLI chatbot.

Features:
- single-turn and interactive multi-turn modes
- bounded history (keeps the last N user turns)
- friendly error mapping for 401 / 429 / 5xx / timeout
- per-call JSONL logging (tokens, cost, latency)
- no hard-coded secrets

Run:
    python week01/chat.py "用一句话解释什么是 Agent"
    python week01/chat.py --interactive
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError, LLMResult  # noqa: E402
from shared.trace import TraceWriter  # noqa: E402

DEFAULT_MAX_TURNS = 4
DEFAULT_LOG_PATH = ROOT / "logs" / "week01_calls.jsonl"


def build_messages(
    system: str | None,
    history: list[dict[str, str]],
    user_input: str,
) -> list[dict[str, str]]:
    """Build the message list sent to the model."""
    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.extend(history)
    messages.append({"role": "user", "content": user_input})
    return messages


def trim_history(
    history: list[dict[str, str]],
    max_turns: int = DEFAULT_MAX_TURNS,
) -> list[dict[str, str]]:
    """Keep the last `max_turns` user turns (plus their replies).

    A "turn" starts at a user message. This avoids cutting a user/assistant
    pair in half.
    """
    if max_turns <= 0:
        return []

    user_indices = [
        index for index, message in enumerate(history)
        if message.get("role") == "user"
    ]
    if len(user_indices) <= max_turns:
        return list(history)

    start = user_indices[-max_turns]
    return list(history[start:])


def friendly_error(exc: LLMError) -> str:
    """Map an LLMError to an actionable Chinese message."""
    if exc.status_code == 401:
        return "API key 无效或未授权（401）。检查 .env 里的 LLM_API_KEY。"
    if exc.status_code == 429:
        return "请求被限流（429）。等一会儿再试，或降低并发/频率。"
    if exc.status_code and 500 <= exc.status_code < 600:
        return f"服务端错误（{exc.status_code}）。稍后重试；如果持续，检查服务状态。"

    text = str(exc).lower()
    if "timed out" in text or "timeout" in text:
        return "请求超时。检查网络，或调大 LLM_TIMEOUT_SECONDS。"
    return f"调用失败：{exc}"


def log_call(writer: TraceWriter, model: str, result: LLMResult) -> None:
    """Append one call record to the JSONL log."""
    writer.log(
        "llm_call",
        model=model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        cost_usd=round(result.cost_usd, 8),
        latency_ms=round(result.latency_ms, 1),
    )


def run_single(
    client: LLMClient,
    prompt: str,
    system: str | None = None,
    history: list[dict[str, str]] | None = None,
    max_turns: int = DEFAULT_MAX_TURNS,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    writer: TraceWriter | None = None,
    model: str = "unknown",
) -> LLMResult:
    """Run one turn and optionally log the call."""
    messages = build_messages(
        system,
        trim_history(history or [], max_turns),
        prompt,
    )
    result = client.chat(
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if writer is not None:
        log_call(writer, model, result)
    return result


def run_interactive(
    client: LLMClient,
    system: str | None = None,
    max_turns: int = DEFAULT_MAX_TURNS,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    writer: TraceWriter | None = None,
    model: str = "unknown",
    input_fn=input,
    output_fn=print,
) -> None:
    """Interactive REPL. Commands: /exit, /reset, /history."""
    history: list[dict[str, str]] = []
    output_fn("Interactive mode. Commands: /exit, /reset, /history")

    while True:
        try:
            user_input = input_fn("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            output_fn("\nbye")
            return

        if not user_input:
            continue
        if user_input in {"/exit", "/quit"}:
            output_fn("bye")
            return
        if user_input == "/reset":
            history.clear()
            output_fn("history cleared")
            continue
        if user_input == "/history":
            if not history:
                output_fn("(empty)")
            for message in history:
                output_fn(f"{message['role']}: {message['content']}")
            continue

        try:
            result = run_single(
                client,
                user_input,
                system=system,
                history=history,
                max_turns=max_turns,
                temperature=temperature,
                max_tokens=max_tokens,
                writer=writer,
                model=model,
            )
        except LLMError as exc:
            output_fn(friendly_error(exc))
            continue

        output_fn(f"assistant> {result.content}")
        output_fn(
            f"[tokens {result.prompt_tokens}+{result.completion_tokens}, "
            f"${result.cost_usd:.6f}, {result.latency_ms:.0f} ms]"
        )
        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": result.content})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 1 CLI chatbot (reference implementation)."
    )
    parser.add_argument(
        "prompt",
        nargs="*",
        help="single-turn prompt; omit with --interactive",
    )
    parser.add_argument(
        "--interactive", "-i", action="store_true",
        help="start an interactive multi-turn session",
    )
    parser.add_argument("--system", default=None, help="optional system prompt")
    parser.add_argument(
        "--max-turns", type=int, default=DEFAULT_MAX_TURNS,
        help=f"keep the last N user turns (default: {DEFAULT_MAX_TURNS})",
    )
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument(
        "--no-log", action="store_true",
        help="do not write logs/week01_calls.jsonl",
    )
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

    writer = None if args.no_log else TraceWriter(DEFAULT_LOG_PATH)
    model = settings.model

    try:
        if args.interactive:
            run_interactive(
                client,
                system=args.system,
                max_turns=args.max_turns,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
                writer=writer,
                model=model,
            )
            return 0

        prompt = " ".join(args.prompt).strip()
        if not prompt:
            parser.print_help()
            return 2

        result = run_single(
            client,
            prompt,
            system=args.system,
            max_turns=args.max_turns,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            writer=writer,
            model=model,
        )
    except LLMError as exc:
        print(f"ERROR: {friendly_error(exc)}")
        return 1

    print(result.content)
    print(
        f"\n[tokens {result.prompt_tokens}+{result.completion_tokens}, "
        f"${result.cost_usd:.6f}, {result.latency_ms:.0f} ms]"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
