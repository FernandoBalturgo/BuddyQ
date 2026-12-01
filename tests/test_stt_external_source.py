"""
Tests for the external audio-source path in core/stt_worker.py (Discord mode).

The VAD state machine was extracted into _run_state_machine() so the microphone
and the Discord voice-receive source share it. These tests drive that function
directly with synthetic 100 ms chunks and assert it still transcribes a full
utterance after a natural pause.

stt_worker is imported against an isolated config and a stubbed session module
so importing it never touches the repo's real .env or sessions/ folder.
"""

import importlib.util
import shutil
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
CONFIG_PATH = CORE / "config.py"
STT_PATH = CORE / "stt_worker.py"


def _load_isolated_config(tmp_path, monkeypatch):
    core = tmp_path / "core"
    core.mkdir(exist_ok=True)
    shutil.copy(CONFIG_PATH, core / "config.py")
    (tmp_path / ".env").write_text("", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("config", core / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_stt_worker():
    sys.modules.pop("stt_worker", None)
    spec = importlib.util.spec_from_file_location("stt_worker", STT_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["stt_worker"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    _load_isolated_config(tmp_path, monkeypatch)
    # Stub session so importing stt_worker does not create a sessions/ dir.
    stub = types.ModuleType("session")
    stub.log_user = lambda *a, **k: None
    stub.log_assistant = lambda *a, **k: None
    sys.modules["session"] = stub
    yield
    for name in ("stt_worker", "session", "config"):
        sys.modules.pop(name, None)


# ── 1. set_external_source wiring ─────────────────────────────────────────────

def test_set_external_source_roundtrip():
    from queue import Queue
    stt = _load_stt_worker()

    q = Queue()
    stt.set_external_source(q)
    assert stt._external_source is q

    stt.set_external_source(None)
    assert stt._external_source is None


# ── 2. VAD transcribes a full utterance from external chunks ──────────────────

def test_vad_transcribes_after_silence(monkeypatch):
    stt = _load_stt_worker()

    chunk = int(stt.config.SAMPLE_RATE * 100 / 1000)   # 1600 samples = 100 ms
    loud = np.full(chunk, 0.5, dtype=np.float32)       # above threshold
    silence = np.zeros(chunk, dtype=np.float32)        # below threshold

    # 5 loud chunks (500 ms speech) then plenty of silence to trigger the pause.
    chunks = [loud] * 5 + [silence] * 40
    it = iter(chunks)

    def read():
        try:
            return next(it)
        except StopIteration:
            stt._stopped = True   # end the state-machine loop
            return None

    captured = []
    monkeypatch.setattr(stt, "_transcribe", lambda audio: captured.append(audio))

    stt._stopped = False
    stt._run_state_machine(read, 100)

    assert len(captured) == 1, "exactly one utterance should be transcribed"
    # The recording keeps the trailing silence chunks that preceded the pause
    # (silence_chunks_needed of them) plus the 5 loud chunks.
    silence_chunks = int(stt.config.SILENCE_DURATION * 1000 / 100)
    assert len(captured[0]) == (5 + silence_chunks) * chunk


# ── 3. Silence alone never transcribes ────────────────────────────────────────

def test_vad_ignores_pure_silence(monkeypatch):
    stt = _load_stt_worker()

    chunk = int(stt.config.SAMPLE_RATE * 100 / 1000)
    silence = np.zeros(chunk, dtype=np.float32)
    chunks = [silence] * 60
    it = iter(chunks)

    def read():
        try:
            return next(it)
        except StopIteration:
            stt._stopped = True
            return None

    captured = []
    monkeypatch.setattr(stt, "_transcribe", lambda audio: captured.append(audio))

    stt._stopped = False
    stt._run_state_machine(read, 100)

    assert captured == [], "silence must not produce a transcription"