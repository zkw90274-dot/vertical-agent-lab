"""Environment-backed configuration."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_MARKER = "YOUR_"
DEFAULT_WEB_MAX_RETRIES = 2
DEFAULT_WEB_ASK_DEADLINE_S = 120.0
DEFAULT_WEB_MAX_CONCURRENT_ASKS = 2


@dataclass(frozen=True)
class Settings:
    base_url: str
    api_key: str
    model: str
    timeout_s: float = 30.0
    input_price_per_1m: float = 0.0
    output_price_per_1m: float = 0.0
    # Retries are off by default so evaluation runs stay reproducible;
    # interactive callers (芯典 web UI, services) opt in explicitly.
    max_retries: int = 0
    retry_base_delay_s: float = 0.5
    retry_max_delay_s: float = 8.0
    retry_deadline_s: float = 20.0  # total budget for one chat() call; <= 0 disables
    # 芯典 browser UI retry policy (WEB_MAX_RETRIES); evaluation keeps max_retries=0.
    web_max_retries: int = DEFAULT_WEB_MAX_RETRIES
    # 芯典 browser UI turn limits: total wall-clock deadline and concurrent asks.
    web_ask_deadline_s: float = DEFAULT_WEB_ASK_DEADLINE_S
    web_max_concurrent_asks: int = DEFAULT_WEB_MAX_CONCURRENT_ASKS


def _read_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = str(env.get(name, "") or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number, got: {raw!r}") from exc
    if not math.isfinite(value):
        raise RuntimeError(f"{name} must be a finite number, got: {raw!r}")
    return value


def _read_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = str(env.get(name, "") or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer, got: {raw!r}") from exc


_ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _format_env_value(value: str) -> str:
    """Write a plain value when safe, otherwise JSON-quote it for dotenv."""
    if value == "":
        return ""
    if any(ch.isspace() or ch in "#\"'" for ch in value):
        return json.dumps(value, ensure_ascii=False)
    return value


def update_env_file(updates: Mapping[str, str], env_file: str | Path | None = None) -> Path:
    """Update or append keys in ``.env`` while preserving comments and order.

    Writes atomically (temp file + replace). Only the given keys change.
    """
    path = Path(env_file) if env_file is not None else ROOT / ".env"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    found: set[str] = set()
    rendered: list[str] = []
    for line in lines:
        match = _ENV_KEY_RE.match(line)
        if match and match.group(1) in updates:
            key = match.group(1)
            found.add(key)
            rendered.append(f"{key}={_format_env_value(str(updates[key]))}")
        else:
            rendered.append(line)
    for key, value in updates.items():
        if key not in found:
            rendered.append(f"{key}={_format_env_value(str(value))}")
    text = "\n".join(rendered)
    if rendered:
        text += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return path


def read_env_file(env_file: str | Path | None = None) -> dict[str, str]:
    """Parse ``.env`` without mutating ``os.environ`` (values may include secrets)."""
    path = Path(env_file) if env_file is not None else ROOT / ".env"
    if not path.exists():
        return {}
    parsed = dotenv_values(path, encoding="utf-8-sig")
    return {key: value for key, value in parsed.items() if value is not None}


def load_settings(env_file: str | Path | None = None, *, override: bool = False) -> Settings:
    """Load settings from .env and validate required values.

    The file is parsed into a private mapping; ``os.environ`` is never modified.
    ``override=True`` lets ``.env`` values win over existing process variables
    (used after the settings page saves the file).

    Raises:
        RuntimeError: if a required value is missing or still a placeholder.
    """
    env: dict[str, str] = dict(os.environ)
    file_values = read_env_file(env_file)
    if override:
        env.update(file_values)
    else:
        for key, value in file_values.items():
            env.setdefault(key, value)

    base_url = str(env.get("LLM_BASE_URL", "") or "").strip()
    api_key = str(env.get("LLM_API_KEY", "") or "").strip()
    model = str(env.get("LLM_MODEL", "") or "").strip()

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
        timeout_s=_read_float(env, "LLM_TIMEOUT_SECONDS", 30.0),
        input_price_per_1m=_read_float(env, "LLM_INPUT_PRICE_PER_1M", 0.0),
        output_price_per_1m=_read_float(env, "LLM_OUTPUT_PRICE_PER_1M", 0.0),
        max_retries=max(0, _read_int(env, "LLM_MAX_RETRIES", 0)),
        retry_base_delay_s=max(0.0, _read_float(env, "LLM_RETRY_BASE_DELAY_SECONDS", 0.5)),
        retry_max_delay_s=max(0.0, _read_float(env, "LLM_RETRY_MAX_DELAY_SECONDS", 8.0)),
        retry_deadline_s=_read_float(env, "LLM_RETRY_DEADLINE_SECONDS", 20.0),
        web_max_retries=max(0, _read_int(env, "WEB_MAX_RETRIES", DEFAULT_WEB_MAX_RETRIES)),
        web_ask_deadline_s=max(
            0.01, _read_float(env, "WEB_ASK_DEADLINE_SECONDS", DEFAULT_WEB_ASK_DEADLINE_S)
        ),
        web_max_concurrent_asks=max(
            1, _read_int(env, "WEB_MAX_CONCURRENT_ASKS", DEFAULT_WEB_MAX_CONCURRENT_ASKS)
        ),
    )
