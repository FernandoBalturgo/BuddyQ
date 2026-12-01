"""
Tests for the optional wake-word gate (commit "Add optional wake-word gate").

Two layers:

1. config.match_wake_word() — the pure gating logic:
   - disabled  -> (True, text) unchanged
   - enabled + phrase present -> (True, text with phrase stripped)
   - enabled + phrase absent  -> (False, text)  [caller must ignore]

2. stt_worker._transcribe() — the dispatch gate:
   - when the wake word is ENABLED and the phrase is NOT spoken, nothing is
     logged and nothing is put on the output queue (the assistant never answers);
   - when the phrase IS spoken, the stripped command is dispatched;
   - when disabled, behaviour is unchanged.

config.py and stt_worker.py are loaded from their file paths with lightweight
stubs for numpy / sounddevice / session so the tests do not need the real
audio stack (no microphone, no Whisper model, no display).
"""

import importlib.util
import sys
import types
from pathlib import Path
from queue import Queue

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "core" / "config.py"
STT_PATH = ROOT / "core" / "stt_worker.py"


# ── module loading helpers ────────────────────────────────────────────────────

def _load_config():
    spec = importlib.util.spec_from_file_location("config", CONFIG_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


def _install_stubs():
    """Install fake numpy / sounddevice / session modules for stt_worker import."""
    np = types.ModuleType("numpy")
    np.ndarray = object
    np.float32 = float
    np.zeros = lambda *a, **k: None
    np.concatenate = lambda *a, **k: None
    np.sqrt = lambda x: x
    np.mean = lambda x: x
    sys.modules.setdefault("numpy", np)

    sd = types.ModuleType("sounddevice")
    sd.InputStream = object
    sys.modules.setdefault("sounddevice", sd)

    session = types.ModuleType("session")
    session.log_user = lambda *a, **k: None
    sys.modules.setdefault("session", session)


def _load_stt_worker(config_mod):
    _install_stubs()
    sys.modules["config"] = config_mod
    spec = importlib.util.spec_from_file_location("stt_worker", STT_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["stt_worker"] = mod
    spec.loader.exec_module(mod)
    return mod


config = _load_config()


def _set_wake(enabled, word="hey buddy"):
    """Configure the wake-word gate on the loaded config module."""
    config.WAKE_WORD_ENABLED = enabled
    config.WAKE_WORD = word
    config.WAKE_WORD_PATTERN = config._compile_wake_word(word)


# ── 1. match_wake_word() ──────────────────────────────────────────────────────

class TestMatchWakeWord:
    def test_disabled_passes_text_through(self):
        _set_wake(enabled=False)
        matched, command = config.match_wake_word("what is the weather")
        assert matched is True
        assert command == "what is the weather"

    def test_enabled_without_phrase_is_dropped(self):
        _set_wake(enabled=True)
        matched, command = config.match_wake_word("what is the weather")
        assert matched is False
        assert command == "what is the weather"

    def test_enabled_with_phrase_is_stripped(self):
        _set_wake(enabled=True)
        matched, command = config.match_wake_word("hey buddy what is the weather")
        assert matched is True
        assert command == "what is the weather"

    def test_match_is_case_insensitive(self):
        _set_wake(enabled=True)
        matched, command = config.match_wake_word("HEY BUDDY what is the weather")
        assert matched is True
        assert command == "what is the weather"

    def test_match_tolerates_extra_spacing(self):
        _set_wake(enabled=True)
        matched, command = config.match_wake_word("hey    buddy   what is up")
        assert matched is True
        assert command == "what is up"

    def test_phrase_may_appear_mid_sentence(self):
        _set_wake(enabled=True)
        matched, command = config.match_wake_word("so hey buddy tell me a joke")
        assert matched is True
        # Wake word removed; compare on tokens (spacing is cosmetic).
        assert command.split() == ["so", "tell", "me", "a", "joke"]

    def test_only_wake_word_leaves_empty_command(self):
        _set_wake(enabled=True)
        matched, command = config.match_wake_word("hey buddy")
        assert matched is True
        assert command == ""

    def test_partial_phrase_does_not_match(self):
        _set_wake(enabled=True)
        # "hey" alone is not the full phrase "hey buddy"
        matched, _ = config.match_wake_word("hey what is up")
        assert matched is False

    def test_empty_wake_word_disables_gate(self):
        _set_wake(enabled=True, word="")
        matched, command = config.match_wake_word("what is the weather")
        assert matched is True
        assert command == "what is the weather"


# ── 2. stt_worker._transcribe() dispatch gate ─────────────────────────────────

class _FakeModel:
    def __init__(self, text):
        self._text = text

    def transcribe(self, audio, **kwargs):
        seg = types.SimpleNamespace(text=self._text)
        return [seg], None


@pytest.fixture
def stt():
    mod = _load_stt_worker(config)
    # Fresh output queue + log recorder for every test.
    mod._output_queue = Queue()
    logged = []
    sys.modules["session"].log_user = lambda text: logged.append(text)
    mod._logged = logged
    return mod


def _say(stt, text):
    stt._model = _FakeModel(text)
    stt._transcribe(object())


def test_enabled_without_wake_word_does_not_answer(stt):
    """The core guarantee: wake word ON, name NOT called -> no dispatch."""
    _set_wake(enabled=True)
    _say(stt, "what is the weather today")

    assert stt._output_queue.empty(), "command must not be dispatched"
    assert stt._logged == [], "user utterance must not be logged"


def test_enabled_with_wake_word_dispatches_stripped_command(stt):
    _set_wake(enabled=True)
    _say(stt, "hey buddy what is the weather today")

    assert stt._output_queue.get_nowait() == "what is the weather today"
    assert stt._logged == ["what is the weather today"]


def test_enabled_only_wake_word_is_ignored(stt):
    _set_wake(enabled=True)
    _say(stt, "hey buddy")

    assert stt._output_queue.empty()
    assert stt._logged == []


def test_disabled_dispatches_normally(stt):
    _set_wake(enabled=False)
    _say(stt, "what is the weather today")

    assert stt._output_queue.get_nowait() == "what is the weather today"
    assert stt._logged == ["what is the weather today"]


def test_short_utterance_is_ignored_regardless_of_wake_word(stt):
    """Fewer than two words is dropped before the wake-word gate."""
    _set_wake(enabled=True)
    _say(stt, "hello")

    assert stt._output_queue.empty()
    assert stt._logged == []