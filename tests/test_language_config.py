"""
Tests for externalized system prompt + configurable LANGUAGE
(commit "Make assistant language configurable via .env").

Verifies:
  * Changing LANGUAGE in a .env file changes the loaded prompt's language
    (the {language} placeholder is filled from LANGUAGE_NAME at load time).
  * When no prompt file exists for the configured language, load_system_prompt()
    falls back to prompts/default_prompt_en.txt (the default).
  * LANGUAGE / LANGUAGE_BASE / LANGUAGE_NAME derivation.
  * Graceful empty result when the prompt directory has no template at all.

config.py only imports os + re, so it is loaded directly from its file path.
Each load re-executes the file to pick up the current os.environ / .env values.
os.environ is snapshotted/restored so tests do not leak LANGUAGE into others.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "core" / "config.py"


def _load_config():
    """(Re)execute config.py from its path as module 'config' and return it."""
    spec = importlib.util.spec_from_file_location("config", CONFIG_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _restore_language_env():
    saved = os.environ.get("LANGUAGE")
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("LANGUAGE", None)
        else:
            os.environ["LANGUAGE"] = saved


# ── .env change drives the prompt language ────────────────────────────────────

def test_env_file_changes_prompt_language(tmp_path):
    pt_env = tmp_path / "pt.env"
    en_env = tmp_path / "en.env"
    pt_env.write_text("LANGUAGE=pt-br\n", encoding="utf-8")
    en_env.write_text("LANGUAGE=en\n", encoding="utf-8")

    # Load pt-br from a .env file.
    os.environ.pop("LANGUAGE", None)
    config = _load_config()
    config._load_env_file(str(pt_env))
    config = _load_config()  # re-read globals with pt-br in os.environ
    prompt_pt = config.load_system_prompt()

    assert config.LANGUAGE == "pt-br"
    assert "português brasileiro" in prompt_pt
    assert "{language}" not in prompt_pt

    # Switch the .env to en and reload.
    os.environ.pop("LANGUAGE", None)
    config._load_env_file(str(en_env))
    config = _load_config()
    prompt_en = config.load_system_prompt()

    assert config.LANGUAGE == "en"
    assert "English" in prompt_en
    assert "{language}" not in prompt_en

    # The two prompts are genuinely different.
    assert prompt_pt != prompt_en


def test_placeholder_is_replaced_in_both_templates():
    for code, expected_name in (("en", "English"), ("pt-br", "português brasileiro")):
        os.environ["LANGUAGE"] = code
        config = _load_config()
        prompt = config.load_system_prompt()
        assert "{language}" not in prompt, f"{code} template still has placeholder"
        assert expected_name in prompt


# ── default / fallback when no language-specific file exists ──────────────────

def test_unknown_language_falls_back_to_english_template():
    # "xx" has no prompts/default_prompt_xx.txt in the repo.
    os.environ["LANGUAGE"] = "xx"
    config = _load_config()

    path = config._prompt_file_for_language("xx")
    assert path.endswith("default_prompt_en.txt")
    assert os.path.isfile(path)

    prompt = config.load_system_prompt()
    # English template body, with the unknown code humanised to "Xx".
    assert "You are Buddy" in prompt
    assert "Xx" in prompt
    assert "{language}" not in prompt


def test_known_language_file_is_selected():
    os.environ["LANGUAGE"] = "pt-br"
    config = _load_config()
    path = config._prompt_file_for_language("pt-br")
    assert path.endswith("default_prompt_pt-br.txt")
    assert os.path.isfile(path)


def test_missing_prompt_dir_returns_empty_string(tmp_path):
    os.environ["LANGUAGE"] = "en"
    config = _load_config()

    # Point at an empty directory: no en template to fall back to.
    config.PROMPT_DIR = str(tmp_path)
    assert config.load_system_prompt() == ""


# ── language code / name derivation ───────────────────────────────────────────

def test_language_derivation():
    os.environ["LANGUAGE"] = "pt-br"
    config = _load_config()
    assert config.LANGUAGE == "pt-br"
    assert config.LANGUAGE_BASE == "pt"          # region stripped for Whisper
    assert config.LANGUAGE_NAME == "português brasileiro"

    os.environ["LANGUAGE"] = "EN"                # normalised to lower case
    config = _load_config()
    assert config.LANGUAGE == "en"
    assert config.LANGUAGE_BASE == "en"
    assert config.LANGUAGE_NAME == "English"