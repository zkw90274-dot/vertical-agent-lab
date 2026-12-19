"""Minimal CLI chat example.

This is a reference implementation for Week 1. Write your own version first,
then compare. It assumes an OpenAI-compatible /chat/completions endpoint.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient, LLMError  # noqa: E402


def main() -> int:
    prompt = " ".join(sys.argv[1:]).strip()
    if not prompt:
        print('Usage: python examples/minimal_chat.py "your question"')
        return 2

    try:
        settings = load_settings()
        client = LLMClient(settings)
        result = client.chat([{"role": "user", "content": prompt}])
    except (RuntimeError, LLMError) as exc:
        print(f"ERROR: {exc}")
        return 1

    print(result.content)
    print(
        "\n[tokens: "
        f"{result.prompt_tokens}+{result.completion_tokens}, "
        f"cost: ${result.cost_usd:.6f}, "
        f"latency: {result.latency_ms:.0f} ms]"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
