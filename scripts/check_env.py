"""Check Python version, dependencies and .env settings.

ASCII-only output so it is readable in Windows PowerShell and cmd.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_VARS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")
REQUIRED_MODULES = ("httpx", "dotenv", "pydantic")


def main() -> int:
    print(f"Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        print("ERROR: Python 3.11+ is required.")
        return 1

    for module in REQUIRED_MODULES:
        if importlib.util.find_spec(module) is None:
            print(f"ERROR: missing package {module}.")
            print("Run: pip install -r requirements.txt")
            return 1

    env_path = ROOT / ".env"
    if not env_path.exists():
        print("ERROR: .env not found.")
        print("Copy .env.example to .env and fill in your API settings.")
        return 1

    from dotenv import load_dotenv

    load_dotenv(env_path)
    missing = []
    for name in REQUIRED_VARS:
        value = os.getenv(name, "").strip()
        if not value or "YOUR_" in value:
            missing.append(name)

    if missing:
        print("ERROR: missing or placeholder variables: " + ", ".join(missing))
        print("Edit .env and replace the YOUR_* values.")
        return 1

    print("OK: environment looks ready.")
    print('Next: python examples/minimal_chat.py "hello"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
