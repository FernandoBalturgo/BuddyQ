"""
Config Module - Centralized Settings and Configuration

What it does:
Stores all configurable values for BuddyQ.
Resolves the bundled Piper TTS executable and the bundled voice for the host OS
and the configured LANGUAGE, so TTS works with no global install, no PATH entry
and no runtime download.

What it reads:
- Filesystem: tts/bin/<os>/ (bundled Piper) and tts/voices/ (bundled voices)

What it writes:
- Nothing. Read-only after init.

How to replace/upgrade:
- Edit the constants section below for tuning.
- Portuguese (pt*) uses tts/voices/pt_BR-edresson-low.onnx; every other language
  uses tts/voices/default_voice.onnx. Replace either pair to swap that voice.
"""

import os
import re

# ============================================================================
# PATHS (all resolved from this file's location — never the current directory)
# ============================================================================

BASE_DIR             = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DIR             = os.path.join(BASE_DIR, "core", "temp")
HF_HOME              = os.path.join(BASE_DIR, "stt", "model_cache")
VOICE_DIR            = os.path.join(BASE_DIR, "tts", "voices")
SESSIONS_DIR         = os.path.join(BASE_DIR, "sessions")
CURRENT_SESSION_FILE = os.path.join(BASE_DIR, "sessions", "current_session.txt")
PROMPT_DIR           = os.path.join(BASE_DIR, "prompts")

# ── Bundled Piper TTS ───────────────────────────────────────────────────────
# Piper and its voices ship inside the project:
#   tts/bin/windows/piper.exe   (Windows, with bundled DLLs + espeak-ng-data)
#   tts/bin/linux/piper         (Linux x86_64, with bundled shared libraries)
#   tts/voices/default_voice.onnx(.json)          English (ljspeech) — fallback
#   tts/voices/pt_BR-edresson-low.onnx(.json)     Brazilian Portuguese (edresson)
# The executable is chosen from the host OS, so nothing has to be installed
# globally or placed on PATH, and no download happens at runtime.
IS_WINDOWS = os.name == "nt"


def _bundled_piper_executable() -> str:
    """Path to the Piper executable bundled for the current operating system."""
    if IS_WINDOWS:
        return os.path.join(BASE_DIR, "tts", "bin", "windows", "piper.exe")
    return os.path.join(BASE_DIR, "tts", "bin", "linux", "piper")


TTS_PIPER = _bundled_piper_executable()

# Bundled voices. VOICE_FILE / VOICE_JSON are chosen from LANGUAGE further down.
VOICE_DEFAULT     = os.path.join(VOICE_DIR, "default_voice.onnx")
VOICE_DEFAULT_JSON = os.path.join(VOICE_DIR, "default_voice.onnx.json")
VOICE_PT_BR       = os.path.join(VOICE_DIR, "pt_BR-edresson-low.onnx")
VOICE_PT_BR_JSON  = os.path.join(VOICE_DIR, "pt_BR-edresson-low.onnx.json")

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

WHISPER_MODEL   = "medium"  # tiny / base / small / medium (medium = best accuracy, slower on CPU)
WHISPER_COMPUTE = "int8"  # int8 = fastest on CPU
WHISPER_THREADS = 4       # match physical core count (i7-6700HQ = 4)

# Language Whisper transcribes in. Empty (default) follows LANGUAGE above (so
# LANGUAGE=pt-br -> Whisper uses "pt"). Set an ISO code (en, pt, es, ...) to
# force one, or "auto" to let Whisper detect (unreliable on the tiny model).
WHISPER_LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "").strip()

# Run Whisper's built-in (Silero) VAD filter on top of the RMS state machine.
# Default OFF: the RMS state machine already gates speech, and Silero can
# discard clear speech (empty/garbled transcripts). Enable only if needed.
WHISPER_VAD_FILTER = _env_bool("WHISPER_VAD_FILTER", False)

# ============================================================================
# LLM
# ============================================================================

# OpenAI-compatible endpoint. Defaults to a local LM Studio server on loopback.
# Set in .env as LLM_API_URL. Pointing this at a NON-loopback host transmits
# your prompts, conversations and (if the vision tool is on) screenshots to
# that remote server — see the privacy warning in validate().
LLM_API_URL = os.environ.get("LLM_API_URL", "http://127.0.0.1:1234/v1").strip()

# API key for the OpenAI-compatible endpoint. Local servers (LM Studio,
# llama.cpp) ignore this, so the default is a harmless placeholder. If you
# point LLM_API_URL at a provider that requires a real key, set LLM_API_KEY
# in .env — never hardcode the key in source.
LLM_API_KEY = os.environ.get("LLM_API_KEY", "no-key-needed").strip()

# Main chat/text model — must match the exact id shown in LM Studio server tab
# or at http://127.0.0.1:1234/v1/models
# Example for llama.cpp: "qwen"  |  Example for LM Studio: "qwen3.5-4b-instruct"
MODEL_NAME = os.environ.get("MODEL_NAME", "qwen3.5-4b-instruct").strip()

# Vision model for the screen tool — set to the same value if your main model
# is already a VL model (e.g. Qwen3-VL), otherwise point to a separate VL model id
VISION_MODEL_NAME = os.environ.get("VISION_MODEL_NAME", MODEL_NAME).strip()

# Generation limits (set in .env). Conciseness is enforced by the prompt, so the
# token cap is a high safety ceiling rather than the primary length control.
def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        print(f"[CONFIG] WARNING: {name} is not an integer — using {default}.", flush=True)
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        print(f"[CONFIG] WARNING: {name} is not a number — using {default}.", flush=True)
        return default


MAX_TOKENS  = _env_int("MAX_TOKENS", 1500)
TEMPERATURE = _env_float("TEMPERATURE", 0.35)


# ============================================================================
# FEATURE TOGGLES
# ============================================================================
#
# Every capability is independently switchable from .env. Tools that are off
# are never registered, so their keywords never trigger and their code paths
# (network calls, screen capture, file writes) never run.
#
# Defaults: search ON, vision OFF, everything else ON.

# Web search (DuckDuckGo) — network. Default ON.
ENABLE_WEB_SEARCH = _env_bool("ENABLE_WEB_SEARCH", True)

# Screen / vision tool — captures a screenshot and sends it to the vision model.
# Default OFF (privacy + needs a multimodal model + mss/Pillow).
ENABLE_VISION = _env_bool("ENABLE_VISION", False)

# Weather tool — Open-Meteo API (network, no key). Default ON.
ENABLE_WEATHER = _env_bool("ENABLE_WEATHER", True)

# Timer / alarm tool — local, speaks alerts via TTS. Default ON.
ENABLE_TIMER = _env_bool("ENABLE_TIMER", True)

# Notes / lists tool — local JSON file. Default ON.
ENABLE_NOTES = _env_bool("ENABLE_NOTES", True)

# Calculator tool — local, exact math + unit conversions. Default ON.
ENABLE_CALCULATOR = _env_bool("ENABLE_CALCULATOR", True)

# Date / time tool — local. Default ON.
ENABLE_DATETIME = _env_bool("ENABLE_DATETIME", True)

# System control tool — volume, apps, power, clipboard (each further gated by
# SYSTEM_APP_MODE / CLIPBOARD_MODE / SYSTEM_ACTIONS_MODE). Default ON.
ENABLE_SYSTEM = _env_bool("ENABLE_SYSTEM", True)

# Persistent cross-session memory (LLM-compressed at shutdown). Default ON.
ENABLE_MEMORY = _env_bool("ENABLE_MEMORY", True)

# Session transcript logging to sessions/. Default ON.
ENABLE_SESSION_LOGGING = _env_bool("ENABLE_SESSION_LOGGING", True)


# ============================================================================
# DISCORD VOICE MODE
# ============================================================================
#
# When DISCORD_ENABLED is true, BuddyQ joins a Discord voice channel and uses it
# as the audio source / sink instead of the local microphone and speakers.
# The whole STT -> tools -> LLM -> TTS pipeline is reused unchanged; only the
# audio I/O endpoints are swapped (see core/discord_voice.py).
#
# Requires the "discord.py" and "discord-ext-voice-recv" packages (with libopus)
# installed, plus a bot token in DISCORD_TOKEN. Never commit the token.

DISCORD_ENABLED = _env_bool("DISCORD_ENABLED", False)

# Bot token from the Discord Developer Portal. Required when DISCORD_ENABLED.
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()

# Optional: auto-join this voice channel id (snowflake as a string) on startup.
# If empty, the bot waits for a "!join" command in a text channel it can see.
DISCORD_VOICE_CHANNEL_ID = os.environ.get("DISCORD_VOICE_CHANNEL_ID", "").strip()

# Text command prefix used in the guild's text channels (!join, !leave, !stop).
DISCORD_PREFIX = os.environ.get("DISCORD_PREFIX", "!").strip() or "!"

# Seconds of no one speaking before the bot leaves the voice channel. 0 = never
# auto-leave on silence (it still leaves when the channel becomes empty).
DISCORD_IDLE_LEAVE_SECONDS = _env_int("DISCORD_IDLE_LEAVE_SECONDS", 300)

# Verbose Discord receive diagnostics: logs incoming audio level, STT transcripts,
# and a "no audio" heartbeat so you can see whether your voice is being received.
DISCORD_DEBUG = _env_bool("DISCORD_DEBUG", False)


# ============================================================================
# PRIVACY — LOOPBACK CHECK
# ============================================================================

def is_loopback_url(url: str) -> bool:
    """
    True when the URL host is loopback/local (127.0.0.0/8, ::1, localhost),
    i.e. traffic never leaves this machine. False for any remote host.
    """
    from urllib.parse import urlparse
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    if host in ("localhost", "::1"):
        return True
    if host.startswith("127."):
        return True
    return False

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


# ── Voice selection (bundled, language-based) ───────────────────────────────
# Portuguese (pt, pt-br, ...) uses the bundled Brazilian voice; every other
# language falls back to the bundled English voice. No download is involved.
def _select_voice():
    """Return (onnx_path, json_path) for the configured LANGUAGE."""
    if LANGUAGE_BASE == "pt":
        return VOICE_PT_BR, VOICE_PT_BR_JSON
    return VOICE_DEFAULT, VOICE_DEFAULT_JSON


VOICE_FILE, VOICE_JSON = _select_voice()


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

    # ── Bundled Piper TTS ───────────────────────────────────────────────────
    # Everything ships inside the project — nothing to install or download.
    if not os.path.isfile(TTS_PIPER):
        print(f"[CONFIG] ERROR: bundled Piper executable not found: {TTS_PIPER}",
              flush=True)
        ok = False
    else:
        print(f"[CONFIG] Piper exe   : {TTS_PIPER}", flush=True)

    if not os.path.isfile(VOICE_FILE):
        print(f"[CONFIG] ERROR: bundled voice model not found: {VOICE_FILE}",
              flush=True)
        ok = False
    if not os.path.isfile(VOICE_JSON):
        print(f"[CONFIG] ERROR: bundled voice config not found: {VOICE_JSON}",
              flush=True)
        ok = False
    if os.path.isfile(VOICE_FILE) and os.path.isfile(VOICE_JSON):
        print(f"[CONFIG] Voice file  : {VOICE_FILE}", flush=True)
        print(f"[CONFIG] Voice (lang): {LANGUAGE} -> "
              f"{os.path.basename(VOICE_FILE)}", flush=True)

    # Linux: the bundled executable must carry its executable bit.
    if not IS_WINDOWS and os.path.isfile(TTS_PIPER) and not os.access(TTS_PIPER, os.X_OK):
        print(f"[CONFIG] ERROR: {TTS_PIPER} is not executable — "
              f"run: chmod +x \"{TTS_PIPER}\"", flush=True)
        ok = False

    print(f"[CONFIG] Base dir    : {BASE_DIR}", flush=True)
    print(f"[CONFIG] HF cache    : {HF_HOME}", flush=True)
    print(f"[CONFIG] LLM URL    : {LLM_API_URL}", flush=True)
    print(f"[CONFIG] LLM model   : {MODEL_NAME}", flush=True)
    print(f"[CONFIG] Vision model: {VISION_MODEL_NAME}", flush=True)
    print(f"[CONFIG] Language    : {LANGUAGE} ({LANGUAGE_NAME})", flush=True)
    print(f"[CONFIG] App mode    : {SYSTEM_APP_MODE}", flush=True)
    print(f"[CONFIG] Clipboard   : {CLIPBOARD_MODE}", flush=True)
    print(f"[CONFIG] Actions     : {SYSTEM_ACTIONS_MODE}", flush=True)

    # ── Discord voice mode ──────────────────────────────────────────────────
    if DISCORD_ENABLED:
        tok = "set" if DISCORD_TOKEN else "MISSING"
        print(f"[CONFIG] Discord     : enabled (token: {tok})", flush=True)
        if not DISCORD_TOKEN:
            print("[CONFIG] ERROR: DISCORD_ENABLED is true but DISCORD_TOKEN is "
                  "empty — the bot cannot connect.", flush=True)
            ok = False
    else:
        print("[CONFIG] Discord     : disabled (using local microphone)", flush=True)

    # ── Feature states ──────────────────────────────────────────────────────
    def _on(flag: bool) -> str:
        return "on" if flag else "off"
    print(f"[CONFIG] Features    : search={_on(ENABLE_WEB_SEARCH)} "
          f"vision={_on(ENABLE_VISION)} weather={_on(ENABLE_WEATHER)} "
          f"timer={_on(ENABLE_TIMER)} notes={_on(ENABLE_NOTES)}", flush=True)
    print(f"[CONFIG]             calc={_on(ENABLE_CALCULATOR)} "
          f"datetime={_on(ENABLE_DATETIME)} system={_on(ENABLE_SYSTEM)} "
          f"memory={_on(ENABLE_MEMORY)} "
          f"session_log={_on(ENABLE_SESSION_LOGGING)}", flush=True)

    # ── Privacy: remote endpoint warning ────────────────────────────────────
    if not is_loopback_url(LLM_API_URL):
        print("[CONFIG] PRIVACY WARNING: LLM_API_URL points to a NON-loopback host "
              f"({LLM_API_URL}).", flush=True)
        print("          Prompts, full conversations and — if ENABLE_VISION is on — "
              "screenshots WILL be transmitted off this machine.", flush=True)
        print("          The 'nothing leaves your machine' claim only holds for a "
              "loopback (127.0.0.1 / localhost) endpoint.", flush=True)
    else:
        print("[CONFIG] Privacy    : loopback endpoint — nothing leaves this machine.",
              flush=True)

    return ok
