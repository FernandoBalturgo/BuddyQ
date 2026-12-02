"""
Tests for the pure audio helpers in core/discord_voice.py (Discord mode).

These exercise the 48 kHz <-> 16 kHz resamplers and the queue-backed playback
source without ever connecting to Discord. The whole module is skipped when the
optional Discord dependencies (discord.py + discord-ext-voice-recv) are not
installed, so mic-only installs are unaffected.

discord_voice is imported against an isolated config and a stubbed session module
so importing it never touches the repo's real .env or sessions/ folder.
"""

import importlib.util
import shutil
import sys
import types
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("discord")
pytest.importorskip("discord.ext.voice_recv")

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
CONFIG_PATH = CORE / "config.py"
DISCORD_PATH = CORE / "discord_voice.py"


def _load_isolated_config(tmp_path):
    core = tmp_path / "core"
    core.mkdir(exist_ok=True)
    shutil.copy(CONFIG_PATH, core / "config.py")
    (tmp_path / ".env").write_text("", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("config", core / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_discord_voice():
    for name in ("discord_voice", "stt_worker", "tts_worker"):
        sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location("discord_voice", DISCORD_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["discord_voice"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _isolate(tmp_path):
    _load_isolated_config(tmp_path)
    stub = types.ModuleType("session")
    stub.log_user = lambda *a, **k: None
    stub.log_assistant = lambda *a, **k: None
    sys.modules["session"] = stub
    yield
    for name in ("discord_voice", "stt_worker", "tts_worker", "session", "config"):
        sys.modules.pop(name, None)


# ── 1. 48 kHz stereo s16 -> 16 kHz mono float32 ───────────────────────────────

def test_to_mono_16k_halves_length_by_three():
    dv = _load_discord_voice()

    frames = 960                                   # 20 ms @ 48 kHz
    stereo = np.zeros(frames * 2, dtype=np.int16)  # L,R interleaved
    data = stereo.tobytes()

    mono = dv._to_mono_16k(data)
    assert mono.dtype == np.float32
    assert len(mono) == frames // 3               # 48k -> 16k is exactly /3


def test_to_mono_16k_downmixes_channels():
    dv = _load_discord_voice()

    frames = 960
    stereo = np.zeros(frames * 2, dtype=np.int16)
    stereo[0::2] = 16384                           # left channel only
    mono = dv._to_mono_16k(stereo.tobytes())
    # A single-channel signal is halved by the stereo->mono mean.
    assert np.isclose(mono[0], (16384 / 32768.0) / 2.0, atol=1e-3)


# ── 2. float32 mono -> 48 kHz stereo s16 bytes ────────────────────────────────

def test_to_stereo_48k_bytes_resamples_length():
    dv = _load_discord_voice()

    mono = np.zeros(1600, dtype=np.float32)        # 100 ms @ 16 kHz
    data = dv._to_stereo_48k_bytes(mono, 16000)
    # 0.1 s * 48000 = 4800 frames * 2 ch * 2 bytes = 19200 bytes
    assert len(data) == 4800 * 2 * 2


def test_to_stereo_48k_bytes_passthrough_at_48k():
    dv = _load_discord_voice()

    mono = np.zeros(960, dtype=np.float32)         # already 48 kHz
    data = dv._to_stereo_48k_bytes(mono, 48000)
    assert len(data) == 960 * 2 * 2


# ── 3. Queue-backed playback source emits fixed-size frames ───────────────────

def test_queue_audio_source_returns_frame_bytes():
    dv = _load_discord_voice()

    q = dv.Queue()
    q.put(b"\x01" * dv.FRAME_BYTES)
    src = dv._QueueAudioSource(q)

    frame = src.read()
    assert len(frame) == dv.FRAME_BYTES

    # With the queue drained and stop set, read() signals end-of-stream.
    src._stop = True
    assert src.read() is None


# ── 4. BuddyBot inheritance (regression: 'intents' TypeError) ─────────────────

def test_buddybot_inherits_discord_client_not_voice_recv_client():
    dv = _load_discord_voice()

    # BuddyBot is the Discord *client* (gateway + message events). Inheriting
    # voice_recv.VoiceRecvClient (a per-channel voice connection) made
    # super().__init__(intents=...) raise:
    #   VoiceRecvClient.__init__() got an unexpected keyword argument 'intents'
    assert issubclass(dv.BuddyBot, dv.discord.Client)
    assert not issubclass(dv.BuddyBot, dv.voice_recv.VoiceRecvClient)