"""Environment-backed configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_MARKER = "YOUR_"


@dataclass(frozen=True)
class Settings:
    base_url: str
    api_key: str
    model: str
    timeout_s: float = 30.0
    input_price_per_1m: float = 0.0
    output_price_per_1m: float = 0.0


def _read_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number, got: {raw!r}") from exc


def load_settings(env_file: str | Path | None = None) -> Settings:
    """Load settings from .env and validate required values.

    Raises:
        RuntimeError: if a required value is missing or still a placeholder.
    """
    load_dotenv(env_file or ROOT / ".env")

    base_url = os.getenv("LLM_BASE_URL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()

    values = {
        "LLM_BASE_URL": base_url,
        "LLM_API_KEY": api_key,
        "LLM_MODEL": model,
    }
    missing = [
        name
        for name, value in values.items()
        if not value or PLACEHOLDER_MARKER in value
    ]
    if missing:
        joined = ", ".join(missing)
        raise RuntimeError(
            f"Missing or placeholder environment variables: {joined}. "
            "Copy .env.example to .env and fill in your API settings."
        )

    return Settings(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_s=_read_float("LLM_TIMEOUT_SECONDS", 30.0),
        input_price_per_1m=_read_float("LLM_INPUT_PRICE_PER_1M", 0.0),
        output_price_per_1m=_read_float("LLM_OUTPUT_PRICE_PER_1M", 0.0),
    )
