"""Tests for shared/config.py env-file updates and reload semantics."""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.config import load_settings, update_env_file  # noqa: E402


def test_update_env_file_preserves_comments_and_other_keys(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# header comment\n"
        "LLM_BASE_URL=http://old.test/v1\n"
        "LLM_API_KEY='old key'\n"
        "WEEK11_RATE_LIMIT_PER_MINUTE=60\n"
        "\n"
        "LLM_MODEL=old-model\n",
        encoding="utf-8",
    )
    returned = update_env_file(
        {
            "LLM_BASE_URL": "http://127.0.0.1:3424/v1",
            "LLM_MODEL": "group/claude-chain",
            "LLM_API_KEY": "new key with space",
            "LLM_TIMEOUT_SECONDS": "120",
        },
        env_file,
    )
    assert returned == env_file
    text = env_file.read_text(encoding="utf-8")
    assert "# header comment" in text
    assert "LLM_BASE_URL=http://127.0.0.1:3424/v1" in text
    assert "LLM_MODEL=group/claude-chain" in text
    assert "LLM_API_KEY=\"new key with space\"" in text
    assert "WEEK11_RATE_LIMIT_PER_MINUTE=60" in text
    assert text.rstrip().endswith("LLM_TIMEOUT_SECONDS=120")
    values = dotenv_values(env_file)
    assert values["LLM_API_KEY"] == "new key with space"
    assert values["LLM_TIMEOUT_SECONDS"] == "120"
    assert values["WEEK11_RATE_LIMIT_PER_MINUTE"] == "60"


def test_update_env_file_creates_missing_file(tmp_path):
    env_file = tmp_path / "nested" / ".env"
    update_env_file({"LLM_MODEL": "group/claude-chain"}, env_file)
    assert env_file.read_text(encoding="utf-8") == "LLM_MODEL=group/claude-chain\n"


def test_load_settings_override_reloads_changed_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_BASE_URL=http://old.test/v1\nLLM_API_KEY=old\nLLM_MODEL=old-model\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_BASE_URL", "http://old.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "old")
    monkeypatch.setenv("LLM_MODEL", "old-model")
    update_env_file(
        {
            "LLM_BASE_URL": "http://127.0.0.1:3424/v1",
            "LLM_API_KEY": "new-key",
            "LLM_MODEL": "group/claude-chain",
        },
        env_file,
    )
    stale = load_settings(env_file)
    assert stale.model == "old-model"
    fresh = load_settings(env_file, override=True)
    assert fresh.base_url == "http://127.0.0.1:3424/v1"
    assert fresh.api_key == "new-key"
    assert fresh.model == "group/claude-chain"
