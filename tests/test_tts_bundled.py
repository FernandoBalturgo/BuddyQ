"""
Tests for the bundled Piper TTS (no install, no PATH entry, no download).

Verifies:
  * The bundled executables and default voice actually ship in tts/.
  * The bundled voice model is a real (non-placeholder) file and its
    .onnx.json is valid and describes a usable model.
  * core/config.py resolves TTS_PIPER / VOICE_FILE / VOICE_JSON to the
    bundled paths for the host OS.
  * Path resolution is independent of the current working directory
    (launching from any folder / shortcut still finds the bundled files).
  * validate() returns True when the bundle is present, and returns False
    with a clear ERROR when a bundled file is missing.
  * validate() flags a non-executable Linux binary (simulated).

config.py only imports os + re, so it is loaded directly from its file path.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "core" / "config.py"
TTS_DIR = ROOT / "tts"
VOICES = TTS_DIR / "voices"


def _load_config():
    """(Re)execute config.py from its path as module 'config' and return it."""
    spec = importlib.util.spec_from_file_location("config", CONFIG_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def config():
    return _load_config()


# ── Bundled files are present ────────────────────────────────────────────────

def test_windows_executable_bundled():
    assert (TTS_DIR / "bin" / "windows" / "piper.exe").is_file()


def test_linux_executable_bundled():
    assert (TTS_DIR / "bin" / "linux" / "piper").is_file()


def test_default_voice_bundled():
    assert (VOICES / "default_voice.onnx").is_file()
    assert (VOICES / "default_voice.onnx.json").is_file()


def test_ptbr_voice_bundled():
    assert (VOICES / "pt_BR-edresson-low.onnx").is_file()
    assert (VOICES / "pt_BR-edresson-low.onnx.json").is_file()


def test_voice_models_are_not_placeholders():
    # Real medium/low voices are tens of MB; guard against empty/corrupt files.
    assert (VOICES / "default_voice.onnx").stat().st_size > 1_000_000
    assert (VOICES / "pt_BR-edresson-low.onnx").stat().st_size > 1_000_000


def test_voice_json_is_valid_and_describes_a_model():
    data = json.loads((VOICES / "default_voice.onnx.json").read_text(encoding="utf-8"))
    assert data["audio"]["sample_rate"] > 0
    assert data["espeak"]["voice"]


# ── config.py resolves the bundled paths for the host OS ─────────────────────

def test_piper_resolves_to_bundled_path_for_os(config):
    sub = "windows" if os.name == "nt" else "linux"
    exe = "piper.exe" if os.name == "nt" else "piper"
    expected = ROOT / "tts" / "bin" / sub / exe
    assert Path(config.TTS_PIPER) == expected
    assert config.IS_WINDOWS == (os.name == "nt")


def _load_config_with_lang(monkeypatch, lang):
    monkeypatch.setenv("LANGUAGE", lang)
    return _load_config()


@pytest.mark.parametrize("lang,expected", [
    ("en", "default_voice.onnx"),
    ("en-US", "default_voice.onnx"),
    ("pt-br", "pt_BR-edresson-low.onnx"),
    ("pt", "pt_BR-edresson-low.onnx"),
    ("fr", "default_voice.onnx"),
    ("de", "default_voice.onnx"),
])
def test_voice_selection_by_language(monkeypatch, lang, expected):
    cfg = _load_config_with_lang(monkeypatch, lang)
    assert Path(cfg.VOICE_FILE).name == expected
    assert Path(cfg.VOICE_JSON).name == expected + ".json"
    # Selected voice must actually exist in the bundle.
    assert Path(cfg.VOICE_FILE).is_file()
    assert Path(cfg.VOICE_JSON).is_file()


def test_voice_paths_are_absolute_and_under_base_dir(config):
    assert Path(config.VOICE_FILE).is_absolute()
    assert str(config.VOICE_FILE).startswith(str(ROOT))


def test_paths_are_absolute_and_under_base_dir(config):
    assert Path(config.TTS_PIPER).is_absolute()
    assert Path(config.VOICE_FILE).is_absolute()
    assert Path(config.BASE_DIR) == ROOT
    assert str(config.TTS_PIPER).startswith(str(ROOT))


# ── Path resolution is independent of the current working directory ──────────

def test_resolution_is_cwd_independent(tmp_path, monkeypatch):
    before = _load_config()
    monkeypatch.chdir(tmp_path)          # launch from a totally different dir
    after = _load_config()
    assert Path(after.BASE_DIR) == ROOT
    assert Path(after.TTS_PIPER) == Path(before.TTS_PIPER)
    assert Path(after.VOICE_FILE) == Path(before.VOICE_FILE)


# ── validate() behaviour ─────────────────────────────────────────────────────

def test_validate_ok_with_bundled_files(config, capsys):
    ok = config.validate()
    out = capsys.readouterr().out
    assert ok is True
    assert "ERROR" not in out
    assert "Piper exe" in out


def test_validate_reports_missing_files(config, monkeypatch, capsys):
    monkeypatch.setattr(config, "TTS_PIPER", str(ROOT / "does_not_exist" / "piper.exe"))
    monkeypatch.setattr(config, "VOICE_FILE", str(ROOT / "does_not_exist" / "default_voice.onnx"))
    monkeypatch.setattr(config, "VOICE_JSON", str(ROOT / "does_not_exist" / "default_voice.onnx.json"))

    ok = config.validate()
    out = capsys.readouterr().out
    assert ok is False
    assert "ERROR" in out
    assert "not found" in out


def test_validate_flags_non_executable_linux_binary(config, monkeypatch, tmp_path, capsys):
    # Simulate Linux with an existing binary that lacks the executable bit.
    fake_bin = tmp_path / "piper"
    fake_bin.write_bytes(b"\x7fELF")
    monkeypatch.setattr(config, "IS_WINDOWS", False)
    monkeypatch.setattr(config, "TTS_PIPER", str(fake_bin))
    # Force os.access(..., X_OK) to report "not executable".
    monkeypatch.setattr(config.os, "access", lambda *a, **k: False)

    ok = config.validate()
    out = capsys.readouterr().out
    assert ok is False
    assert "not executable" in out