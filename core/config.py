"""
Config Module - Centralized Settings and Configuration

What it does:
Stores all configurable values for BuddyQ.
Auto-detects voice file at runtime so no hardcoded filenames needed.

What it reads:
- Filesystem: tts/voices/ for .onnx files

What it writes:
- Nothing. Read-only after init.

How to replace/upgrade:
- Edit the constants section below for tuning.
- Drop a new .onnx voice into tts/voices/ and it will be picked up automatically.
"""

import os
import re

# ============================================================================
# PATHS (all relative to T:/BuddyQ)
# ============================================================================

BASE_DIR             = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DIR             = os.path.join(BASE_DIR, "core", "temp")
HF_HOME              = os.path.join(BASE_DIR, "stt", "model_cache")
TTS_PIPER            = os.path.join(BASE_DIR, "tts", "piper.exe")
VOICE_DIR            = os.path.join(BASE_DIR, "tts", "voices")
SESSIONS_DIR         = os.path.join(BASE_DIR, "sessions")
CURRENT_SESSION_FILE = os.path.join(BASE_DIR, "sessions", "current_session.txt")

# ============================================================================
# ENV / .env LOADER (dependency-free — python-dotenv not required)
# ============================================================================

def _load_env_file(path: str = None):
    """
    Minimal .env loader.

    Reads KEY=VALUE lines from BASE_DIR/.env and exposes them via os.environ.
    Existing real environment variables are NOT overwritten (env wins over file).
    Lines starting with '#' and blank lines are ignored. Surrounding quotes on
    values are stripped. An optional leading 'export ' is tolerated.
    """
    if path is None:
        path = os.path.join(BASE_DIR, ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                if key:
                    os.environ.setdefault(key, val)
    except Exception as e:
        print(f"[CONFIG] WARNING: could not read .env: {e}", flush=True)


_load_env_file()


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on", "y", "t")

# ============================================================================
# WAKE WORD
# ============================================================================

# When enabled, no transcribed command is dispatched until the wake word is heard.
WAKE_WORD_ENABLED = _env_bool("WAKE_WORD_ENABLED", False)

# Phrase the user must say first. Matched case-insensitively as a whole phrase.
WAKE_WORD = os.environ.get("WAKE_WORD", "hey buddy").strip()


def _compile_wake_word(word: str):
    """Compile the wake word into a case-insensitive, whole-phrase regex."""
    if not word:
        return None
    parts = [re.escape(p) for p in word.split()]
    body = r"\s+".join(parts)
    return re.compile(rf"\b(?:{body})\b", re.IGNORECASE)


WAKE_WORD_PATTERN = _compile_wake_word(WAKE_WORD)

if WAKE_WORD_ENABLED and not WAKE_WORD_PATTERN:
    print("[CONFIG] WARNING: WAKE_WORD_ENABLED is true but WAKE_WORD is empty "
          "— wake word gating is effectively disabled.", flush=True)


def match_wake_word(text: str):
    """
    Gate a transcribed utterance on the wake word.

    Returns (matched, command):
      - Wake word disabled      → (True, text) unchanged.
      - Enabled and phrase found → (True, text with the wake word stripped).
      - Enabled and phrase absent→ (False, text) — caller should ignore it.
    """
    if not WAKE_WORD_ENABLED or not WAKE_WORD_PATTERN:
        return True, text
    m = WAKE_WORD_PATTERN.search(text)
    if not m:
        return False, text
    command = (text[:m.start()] + " " + text[m.end():]).strip()
    return True, command

# ============================================================================
# AUDIO SETTINGS
# ============================================================================

SAMPLE_RATE       = 16000  # Hz — do not change (Whisper expects 16k)
SILENCE_THRESHOLD = 0.015  # RMS level below which = silence
SILENCE_DURATION  = 2.1    # seconds of silence before recording ends
MAX_RECORD_SECONDS = 90    # hard cap on one recording

# ============================================================================
# WHISPER SETTINGS
# ============================================================================

WHISPER_MODEL   = "tiny"  # tiny / base / small
WHISPER_COMPUTE = "int8"  # int8 = fastest on CPU
WHISPER_THREADS = 4       # match physical core count (i7-6700HQ = 4)

# ============================================================================
# LLM
# ============================================================================

LLM_API_URL = "http://127.0.0.1:1234/v1"

# Main chat/text model — must match the exact id shown in LM Studio server tab
# or at http://127.0.0.1:1234/v1/models
# Example for llama.cpp: "qwen"  |  Example for LM Studio: "qwen3.5-4b-instruct"
MODEL_NAME = "qwen3.5-4b-instruct"  # <-- check exact id at /v1/models and paste here

# Vision model for the screen tool — set to the same value if your main model
# is already a VL model (e.g. Qwen3-VL), otherwise point to a separate VL model id
VISION_MODEL_NAME = "qwen3.5-4b-instruct"  # <-- change to VL model id when you load one

# ============================================================================
# AUTO-DETECT VOICE FILE
# ============================================================================

def _auto_detect_voice_file() -> str:
    # Return path to first .onnx file found in voices/. Prefers 'lessac'.
    if not os.path.isdir(VOICE_DIR):
        return ""
    onnx = [f for f in os.listdir(VOICE_DIR) if f.endswith(".onnx")]
    if not onnx:
        return ""
    for f in onnx:
        if "lessac" in f.lower():
            return os.path.join(VOICE_DIR, f)
    return os.path.join(VOICE_DIR, sorted(onnx)[0])

VOICE_FILE = _auto_detect_voice_file()

# ============================================================================
# STARTUP VALIDATION
# ============================================================================

def validate():
    ok = True
    if not os.path.isfile(TTS_PIPER):
        print(f"[CONFIG] WARNING: piper.exe not found at {TTS_PIPER}", flush=True)
        ok = False
    if not VOICE_FILE:
        print(f"[CONFIG] WARNING: no .onnx voice file found in {VOICE_DIR}", flush=True)
        ok = False
    else:
        print(f"[CONFIG] Voice file  : {VOICE_FILE}", flush=True)
    print(f"[CONFIG] Base dir    : {BASE_DIR}", flush=True)
    print(f"[CONFIG] HF cache    : {HF_HOME}", flush=True)
    print(f"[CONFIG] LLM model   : {MODEL_NAME}", flush=True)
    print(f"[CONFIG] Vision model: {VISION_MODEL_NAME}", flush=True)
    return ok
