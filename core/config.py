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
PROMPT_DIR           = os.path.join(BASE_DIR, "prompts")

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
# LANGUAGE / SYSTEM PROMPT
# ============================================================================

# Short code the user wants Buddy to speak/understand. Set in .env as LANGUAGE.
# Examples: en, es, fr, de, it, pt, pt-br, ru, hi, zh, ja, ... (ISO 639-1 code,
# optionally with a region suffix like -br).
LANGUAGE = os.environ.get("LANGUAGE", "en").strip().lower()

# Base code without region (e.g. "pt-br" -> "pt") for engines that only accept
# a plain ISO 639-1 code (Whisper/faster-whisper).
LANGUAGE_BASE = LANGUAGE.split("-")[0]

# Human-readable language name inserted into the system prompt.
# Unknown codes fall back to the code itself (e.g. "xx" -> "Xx").
LANGUAGE_NAMES = {
    "en": "English", "es": "Spanish", "fr": "French", "de": "German",
    "it": "Italian", "pt": "Portuguese", "pt-br": "português brasileiro",
    "nl": "Dutch", "ru": "Russian",
    "uk": "Ukrainian", "pl": "Polish", "tr": "Turkish", "ar": "Arabic",
    "hi": "Hindi", "bn": "Bengali", "zh": "Chinese", "ja": "Japanese",
    "ko": "Korean", "vi": "Vietnamese", "th": "Thai", "id": "Indonesian",
    "sv": "Swedish", "no": "Norwegian", "da": "Danish", "fi": "Finnish",
    "cs": "Czech", "el": "Greek", "he": "Hebrew", "fa": "Persian",
    "ro": "Romanian", "hu": "Hungarian", "bg": "Bulgarian", "sk": "Slovak",
    "ca": "Catalan", "et": "Estonian", "lv": "Latvian", "lt": "Lithuanian",
    "sl": "Slovenian", "hr": "Croatian", "sr": "Serbian", "ms": "Malay",
    "tl": "Tagalog", "sw": "Swahili",
}

LANGUAGE_NAME = LANGUAGE_NAMES.get(LANGUAGE, LANGUAGE[:1].upper() + LANGUAGE[1:])


def _prompt_file_for_language(code: str) -> str:
    """
    Pick the prompt template for a language code.

    Prefers a language-specific file (prompts/default_prompt_<code>.txt) and
    falls back to the English template (prompts/default_prompt_en.txt) so a
    single template works for every language via the {language} placeholder.
    """
    specific = os.path.join(PROMPT_DIR, f"default_prompt_{code}.txt")
    if os.path.isfile(specific):
        return specific
    return os.path.join(PROMPT_DIR, "default_prompt_en.txt")


def load_system_prompt() -> str:
    """
    Load the system prompt template and inject the configured language name.

    The template uses the literal placeholder {language} wherever the spoken
    language is referenced. It is replaced with LANGUAGE_NAME at load time, so
    changing LANGUAGE in .env is enough to switch languages.
    """
    path = _prompt_file_for_language(LANGUAGE)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            template = fh.read()
    except Exception as e:
        print(f"[CONFIG] WARNING: could not read prompt file {path}: {e}", flush=True)
        return ""
    return template.replace("{language}", LANGUAGE_NAME)


# ============================================================================
# SYSTEM TOOL SAFETY — APP LAUNCHING  ("open" / "launch" / "start <app>")
# ============================================================================
#
# Three modes, from safest to most dangerous. The default is the safest.
#
#   blocked   (DEFAULT)  Refuse every app-launch request. Nothing is opened or
#                        run. Voice app control is fully off until you opt in.
#
#   whitelist            Only launch apps listed in SYSTEM_APP_WHITELIST below.
#                        No raw paths and no shell. Anything not on the list is
#                        refused. Recommended for normal day-to-day use.
#
#   shell                Whitelist PLUS a raw fallback that hands the spoken
#                        text straight to the OS shell (os.startfile / `start`).
#                        DANGEROUS: a spoken phrase can run any program and
#                        chain commands with & | > <. Keep OFF unless you fully
#                        trust every voice/text input. Off by default.
#
# Change the mode in .env:   SYSTEM_APP_MODE=blocked   (or whitelist / shell)
#
SYSTEM_APP_MODE = os.environ.get("SYSTEM_APP_MODE", "blocked").strip().lower()

# Whitelist for the "whitelist" and "shell" modes:  spoken name -> launch target.
# Edit freely — add or remove lines. Keep targets to known executables or URI
# handlers (e.g. "ms-settings:", "outlookcal:"). Names are matched
# case-insensitively after trimming.
SYSTEM_APP_WHITELIST = {
    "chrome":             "chrome.exe",
    "google chrome":      "chrome.exe",
    "firefox":            "firefox.exe",
    "edge":               "msedge.exe",
    "microsoft edge":     "msedge.exe",
    "notepad":            "notepad.exe",
    "calculator":         "calc.exe",
    "calendar":           "outlookcal:",
    "explorer":           "explorer.exe",
    "file explorer":      "explorer.exe",
    "task manager":       "taskmgr.exe",
    "word":               "winword.exe",
    "excel":              "excel.exe",
    "powerpoint":         "powerpnt.exe",
    "outlook":            "outlook.exe",
    "vs code":            "code.exe",
    "visual studio code": "code.exe",
    "spotify":            "spotify.exe",
    "discord":            "discord.exe",
    "steam":              "steam.exe",
    "paint":              "mspaint.exe",
    "snipping tool":      "snippingtool.exe",
    "settings":           "ms-settings:",
    "control panel":      "control.exe",
    "terminal":           "wt.exe",
    "cmd":                "cmd.exe",
    "powershell":         "powershell.exe",
}

# Anything unrecognised falls back to the safest option ("blocked").
_VALID_APP_MODES = ("blocked", "whitelist", "shell")
if SYSTEM_APP_MODE not in _VALID_APP_MODES:
    print(f"[CONFIG] WARNING: SYSTEM_APP_MODE='{SYSTEM_APP_MODE}' is not one of "
          f"{_VALID_APP_MODES} — falling back to 'blocked'.", flush=True)
    SYSTEM_APP_MODE = "blocked"

if SYSTEM_APP_MODE == "shell":
    print("[CONFIG] SECURITY WARNING: SYSTEM_APP_MODE='shell' — app launching can "
          "run arbitrary programs and chain shell commands from voice/text input. "
          "Only use this if you trust all input.", flush=True)

# ============================================================================
# SYSTEM TOOL SAFETY — CLIPBOARD  ("what's in my clipboard" / "copy that")
# ============================================================================
#
# Four modes, safest first. The default is the safest.
#
#   blocked  (DEFAULT)  Refuse all clipboard access. Nothing is read or written.
#
#   read                Allow reading the clipboard, block writing to it.
#                       Reading can expose sensitive data (passwords, tokens,
#                       private messages) that happens to be copied.
#
#   write               Allow writing to the clipboard, block reading.
#                       Writing can overwrite something the user copied.
#
#   full                Allow both reading and writing. No restriction.
#
# Change the mode in .env:   CLIPBOARD_MODE=blocked   (read / write / full)
#
CLIPBOARD_MODE = os.environ.get("CLIPBOARD_MODE", "blocked").strip().lower()

# Anything unrecognised falls back to the safest option ("blocked").
_VALID_CLIPBOARD_MODES = ("blocked", "read", "write", "full")
if CLIPBOARD_MODE not in _VALID_CLIPBOARD_MODES:
    print(f"[CONFIG] WARNING: CLIPBOARD_MODE='{CLIPBOARD_MODE}' is not one of "
          f"{_VALID_CLIPBOARD_MODES} — falling back to 'blocked'.", flush=True)
    CLIPBOARD_MODE = "blocked"

# ============================================================================
# SYSTEM TOOL SAFETY — SYSTEM ACTIONS  (power / screen)
# ============================================================================
#
# Three modes, safest first. The default is the safest.
#
#   blocked  (DEFAULT)  Refuse every power/screen action (shutdown, restart,
#                       sleep, lock, turn off screen). Nothing happens.
#
#   safe                Allow the non-destructive actions — lock screen, turn
#                       off screen, sleep, cancel shutdown. Shutdown and
#                       restart stay blocked.
#
#   full                Allow everything, including shutdown and restart.
#
# Change the mode in .env:   SYSTEM_ACTIONS_MODE=blocked   (safe / full)
#
SYSTEM_ACTIONS_MODE = os.environ.get("SYSTEM_ACTIONS_MODE", "blocked").strip().lower()

# Anything unrecognised falls back to the safest option ("blocked").
_VALID_ACTIONS_MODES = ("blocked", "safe", "full")
if SYSTEM_ACTIONS_MODE not in _VALID_ACTIONS_MODES:
    print(f"[CONFIG] WARNING: SYSTEM_ACTIONS_MODE='{SYSTEM_ACTIONS_MODE}' is not one "
          f"of {_VALID_ACTIONS_MODES} — falling back to 'blocked'.", flush=True)
    SYSTEM_ACTIONS_MODE = "blocked"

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
    print(f"[CONFIG] Language    : {LANGUAGE} ({LANGUAGE_NAME})", flush=True)
    print(f"[CONFIG] App mode    : {SYSTEM_APP_MODE}", flush=True)
    print(f"[CONFIG] Clipboard   : {CLIPBOARD_MODE}", flush=True)
    print(f"[CONFIG] Actions     : {SYSTEM_ACTIONS_MODE}", flush=True)
    return ok
