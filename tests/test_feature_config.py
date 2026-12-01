"""
Tests for the .env-driven configuration added in core/config.py:

  * Feature toggle defaults (search ON, vision OFF, everything else ON) and
    how real environment variables override them.
  * _env_bool truthy / falsy parsing and its default fallback.
  * LLM endpoint / model / generation settings read from the environment,
    including VISION_MODEL_NAME defaulting to MODEL_NAME and graceful fallback
    when MAX_TOKENS / TEMPERATURE are not valid numbers.
  * is_loopback_url() — the privacy guard that decides whether traffic stays
    on this machine.

config.py is copied into a throwaway project root with an EMPTY .env so the
tests exercise the *code* defaults and the real environment, never the repo's
own .env. That keeps them deterministic even if the developer edits .env.
"""

import importlib.util
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "core" / "config.py"

_TOGGLE_KEYS = (
    "ENABLE_WEB_SEARCH", "ENABLE_VISION", "ENABLE_WEATHER", "ENABLE_TIMER",
    "ENABLE_NOTES", "ENABLE_CALCULATOR", "ENABLE_DATETIME", "ENABLE_SYSTEM",
    "ENABLE_MEMORY", "ENABLE_SESSION_LOGGING",
)
_LLM_KEYS = (
    "LLM_API_URL", "MODEL_NAME", "VISION_MODEL_NAME", "MAX_TOKENS",
    "TEMPERATURE", "LANGUAGE",
)


def _load_isolated_config(tmp_path, monkeypatch, env=None):
    """Copy config.py to a temp project with an empty .env, then execute it.

    Real environment variables (optionally set via ``env``) are the only input,
    so the result reflects code defaults plus the given overrides.
    """
    core = tmp_path / "core"
    core.mkdir(exist_ok=True)
    shutil.copy(CONFIG_PATH, core / "config.py")
    (tmp_path / ".env").write_text("", encoding="utf-8")

    for key in _TOGGLE_KEYS + _LLM_KEYS:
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


# ── 1. Feature toggle defaults ────────────────────────────────────────────────

def test_default_toggles(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    assert cfg.ENABLE_WEB_SEARCH is True
    assert cfg.ENABLE_VISION is False
    assert cfg.ENABLE_WEATHER is True
    assert cfg.ENABLE_TIMER is True
    assert cfg.ENABLE_NOTES is True
    assert cfg.ENABLE_CALCULATOR is True
    assert cfg.ENABLE_DATETIME is True
    assert cfg.ENABLE_SYSTEM is True
    assert cfg.ENABLE_MEMORY is True
    assert cfg.ENABLE_SESSION_LOGGING is True


def test_env_overrides_toggles(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "ENABLE_WEB_SEARCH": "false",
        "ENABLE_VISION": "true",
        "ENABLE_WEATHER": "false",
        "ENABLE_TIMER": "false",
        "ENABLE_NOTES": "false",
        "ENABLE_CALCULATOR": "false",
        "ENABLE_DATETIME": "false",
        "ENABLE_SYSTEM": "false",
        "ENABLE_MEMORY": "false",
        "ENABLE_SESSION_LOGGING": "false",
    })
    assert cfg.ENABLE_WEB_SEARCH is False
    assert cfg.ENABLE_VISION is True
    assert cfg.ENABLE_WEATHER is False
    assert cfg.ENABLE_TIMER is False
    assert cfg.ENABLE_NOTES is False
    assert cfg.ENABLE_CALCULATOR is False
    assert cfg.ENABLE_DATETIME is False
    assert cfg.ENABLE_SYSTEM is False
    assert cfg.ENABLE_MEMORY is False
    assert cfg.ENABLE_SESSION_LOGGING is False


# ── 2. _env_bool parsing ──────────────────────────────────────────────────────

@pytest.mark.parametrize("val", ["1", "true", "TRUE", "yes", "on", "y", "t"])
def test_env_bool_truthy(tmp_path, monkeypatch, val):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    monkeypatch.setenv("SOME_FLAG", val)
    # default deliberately the opposite to prove the env value wins
    assert cfg._env_bool("SOME_FLAG", False) is True


@pytest.mark.parametrize("val", ["0", "false", "no", "off", "n", "f", "", "maybe"])
def test_env_bool_falsy(tmp_path, monkeypatch, val):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    monkeypatch.setenv("SOME_FLAG", val)
    assert cfg._env_bool("SOME_FLAG", True) is False


def test_env_bool_uses_default_when_absent(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    monkeypatch.delenv("SOME_FLAG", raising=False)
    assert cfg._env_bool("SOME_FLAG", True) is True
    assert cfg._env_bool("SOME_FLAG", False) is False


# ── 3. LLM / generation settings from env ─────────────────────────────────────

def test_llm_settings_from_env(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "LLM_API_URL": "https://api.example.com/v1",
        "MODEL_NAME": "my-text-model",
        "VISION_MODEL_NAME": "my-vl-model",
        "MAX_TOKENS": "2048",
        "TEMPERATURE": "0.7",
    })
    assert cfg.LLM_API_URL == "https://api.example.com/v1"
    assert cfg.MODEL_NAME == "my-text-model"
    assert cfg.VISION_MODEL_NAME == "my-vl-model"
    assert cfg.MAX_TOKENS == 2048
    assert cfg.TEMPERATURE == 0.7


def test_vision_model_defaults_to_text_model(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {"MODEL_NAME": "solo-model"})
    # VISION_MODEL_NAME not set -> mirrors MODEL_NAME
    assert cfg.VISION_MODEL_NAME == "solo-model"


def test_invalid_numbers_fall_back_to_defaults(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "MAX_TOKENS": "not-a-number",
        "TEMPERATURE": "hot",
    })
    assert cfg.MAX_TOKENS == 1500
    assert cfg.TEMPERATURE == 0.35


def test_loopback_endpoint_is_default(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    assert cfg.LLM_API_URL == "http://127.0.0.1:1234/v1"


# ── 4. is_loopback_url privacy guard ──────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "http://127.0.0.1:1234/v1",
    "http://127.10.20.30:8080",
    "http://localhost:1234/v1",
    "http://[::1]:8080/v1",
    "https://127.0.0.1/v1",
])
def test_is_loopback_url_true(tmp_path, monkeypatch, url):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    assert cfg.is_loopback_url(url) is True


@pytest.mark.parametrize("url", [
    "https://api.openai.com/v1",
    "http://192.168.1.10:1234",
    "http://10.0.0.5:8080",
    "https://my-server.example.com/v1",
    "",
    "not a url",
])
def test_is_loopback_url_false(tmp_path, monkeypatch, url):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    assert cfg.is_loopback_url(url) is False


def test_validate_warns_on_remote_endpoint(tmp_path, monkeypatch, capsys):
    """validate() must emit a PRIVACY WARNING for a non-loopback endpoint."""
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "LLM_API_URL": "https://remote.example.com/v1",
    })
    cfg.validate()
    out = capsys.readouterr().out
    assert "PRIVACY WARNING" in out
    assert "remote.example.com" in out


def test_validate_reports_loopback_privacy(tmp_path, monkeypatch, capsys):
    cfg = _load_isolated_config(tmp_path, monkeypatch)  # default loopback
    cfg.validate()
    out = capsys.readouterr().out
    assert "loopback endpoint" in out
    assert "PRIVACY WARNING" not in out