"""
Tests for the Discord voice-mode configuration added in core/config.py:

  * Defaults (DISCORD_ENABLED off, empty token, "!" prefix, 300 s idle).
  * Real environment variables override the .env / code defaults.
  * DISCORD_IDLE_LEAVE_SECONDS is parsed as an int with a safe fallback.
  * validate() reports the Discord state and errors when enabled without a token.

config.py is copied into a throwaway project root with an EMPTY .env so the
tests exercise the *code* defaults plus the real environment, never the repo's
own .env (mirrors test_feature_config.py).
"""

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "core" / "config.py"

_DISCORD_KEYS = (
    "DISCORD_ENABLED", "DISCORD_TOKEN", "DISCORD_VOICE_CHANNEL_ID",
    "DISCORD_PREFIX", "DISCORD_IDLE_LEAVE_SECONDS",
)


def _load_isolated_config(tmp_path, monkeypatch, env=None):
    core = tmp_path / "core"
    core.mkdir(exist_ok=True)
    shutil.copy(CONFIG_PATH, core / "config.py")
    (tmp_path / ".env").write_text("", encoding="utf-8")

    for key in _DISCORD_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, val in (env or {}).items():
        monkeypatch.setenv(key, val)

    spec = importlib.util.spec_from_file_location("config", core / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _cleanup_config_module():
    yield
    sys.modules.pop("config", None)


# ── 1. Defaults ───────────────────────────────────────────────────────────────

def test_discord_defaults(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    assert cfg.DISCORD_ENABLED is False
    assert cfg.DISCORD_TOKEN == ""
    assert cfg.DISCORD_VOICE_CHANNEL_ID == ""
    assert cfg.DISCORD_PREFIX == "!"
    assert cfg.DISCORD_IDLE_LEAVE_SECONDS == 300


# ── 2. Env overrides ──────────────────────────────────────────────────────────

def test_discord_env_overrides(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "DISCORD_ENABLED": "true",
        "DISCORD_TOKEN": "secret-token",
        "DISCORD_VOICE_CHANNEL_ID": "123456789012345678",
        "DISCORD_PREFIX": "?",
        "DISCORD_IDLE_LEAVE_SECONDS": "60",
    })
    assert cfg.DISCORD_ENABLED is True
    assert cfg.DISCORD_TOKEN == "secret-token"
    assert cfg.DISCORD_VOICE_CHANNEL_ID == "123456789012345678"
    assert cfg.DISCORD_PREFIX == "?"
    assert cfg.DISCORD_IDLE_LEAVE_SECONDS == 60


def test_discord_prefix_empty_falls_back_to_bang(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {"DISCORD_PREFIX": ""})
    assert cfg.DISCORD_PREFIX == "!"


def test_discord_idle_seconds_invalid_falls_back(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "DISCORD_IDLE_LEAVE_SECONDS": "not-a-number",
    })
    assert cfg.DISCORD_IDLE_LEAVE_SECONDS == 300


# ── 3. validate() reporting ───────────────────────────────────────────────────

def test_validate_reports_disabled_by_default(tmp_path, monkeypatch, capsys):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    cfg.validate()
    out = capsys.readouterr().out
    assert "Discord     : disabled" in out


def test_validate_reports_enabled_with_token(tmp_path, monkeypatch, capsys):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "DISCORD_ENABLED": "true",
        "DISCORD_TOKEN": "abc",
    })
    cfg.validate()
    out = capsys.readouterr().out
    assert "Discord     : enabled (token: set)" in out


def test_validate_errors_when_enabled_without_token(tmp_path, monkeypatch, capsys):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {"DISCORD_ENABLED": "true"})
    ok = cfg.validate()
    out = capsys.readouterr().out
    assert "DISCORD_TOKEN is empty" in out
    assert ok is False