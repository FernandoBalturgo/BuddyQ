<div align="center">

<br/>

```
██████╗ ██╗   ██╗██████╗ ██████╗ ██╗   ██╗ ██████╗
██╔══██╗██║   ██║██╔══██╗██╔══██╗╚██╗ ██╔╝██╔═══██╗
██████╔╝██║   ██║██║  ██║██║  ██║ ╚████╔╝ ██║   ██║
██╔══██╗██║   ██║██║  ██║██║  ██║  ╚██╔╝  ██║▄▄ ██║
██████╔╝╚██████╔╝██████╔╝██████╔╝   ██║   ╚██████╔╝
╚═════╝  ╚═════╝ ╚═════╝ ╚═════╝   ╚═╝    ╚══▀▀═╝
```

**A local-first, privacy-first voice assistant — no cloud LLM, no subscriptions.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python)](https://python.org)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-lightgrey?style=flat-square&logo=linux)](.)
[![Backend](https://img.shields.io/badge/Backend-LM%20Studio%20%2F%20llama.cpp-green?style=flat-square)](https://lmstudio.ai)
[![STT](https://img.shields.io/badge/STT-faster--whisper-orange?style=flat-square)](https://github.com/SYSTRAN/faster-whisper)
[![TTS](https://img.shields.io/badge/TTS-Piper-purple?style=flat-square)](https://github.com/rhasspy/piper)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

<br/>

> *Speak. See. Search. Respond. Local by default — but it does make network requests (see [Network / external requests](#-network--external-requests)).*

<br/>

</div>

> **⚠️ Personal changes — not the original project.** This copy contains **my own personal modifications**, made for my personal needs. They may **not** reflect the best path for the software as originally designed by the author. For the canonical, author-maintained version, see the original repository: **[jaknak13-source/BuddyQ](https://github.com/jaknak13-source/BuddyQ)**.

> **⚠️ Security / AI-use warning.** I develop these extra changes **with the help of AI**. I try to take care on the security side, but I do **not** review every single line of code, so I **cannot guarantee the full safety** of this copy — I can only try my best. What I consider safe may not be safe for you or your environment. **Please do your own security review before using this software**, and never run it in a context where a mistake could cause real harm.

---

## What is BuddyQ?

BuddyQ is a **privacy-first voice assistant** that runs on your local hardware. By default it talks to a **local** LM Studio (or llama.cpp-compatible) server over HTTP — no cloud LLM account required. It is **not fully offline**, though: it makes network requests to search, weather and (on first run) model-download services, and to whatever LLM endpoint you configure. See [Network / external requests](#-network--external-requests) for the full list.

It listens continuously, understands natural speech, can **see your screen via local vision models**, thinks with a local language model, searches the web for current information when needed, remembers things across sessions, and speaks back in a natural voice — all in real time on a regular laptop.

Every component is modular and independently replaceable. Swap the STT engine, change the TTS voice, swap the LLM backend (LM Studio, pure llama.cpp server, or any OpenAI-compatible endpoint), or add new tools without touching the core pipeline.

> **Status:** Early alpha — the core pipeline, web search, and vision tooling work, but APIs, prompts, and configs may still change.

<br/>

## 🌐 Network / external requests

BuddyQ is **local-first, not fully offline**. Depending on your configuration and which features you enable, it makes the following external requests:

| Service | When | What is sent |
|---|---|---|
| **LLM endpoint** (`LLM_API_URL`) | Every chat / search / vision call | Your prompts, full conversation history, and — if `ENABLE_VISION=true` — screenshots. **Local by default** (LM Studio / llama.cpp on loopback). If you set a **remote** OpenAI-compatible provider, all of this is transmitted to that provider. |
| **DuckDuckGo** (`html.duckduckgo.com`) | Web search (`ENABLE_WEB_SEARCH=true`) | Your search query. May also fetch the result pages it summarises. |
| **Open-Meteo** (`geocoding-api.open-meteo.com`, `api.open-meteo.com`) | Weather tool (`ENABLE_WEATHER=true`) | The location you ask about (city name / coordinates). |
| **Hugging Face** (`huggingface.co`) | First STT run | Downloads the Whisper model into `stt/model_cache/` (faster-whisper). |
| **Your default browser** | System tool "open \<site\>" | Opens the requested site/URL — nothing is sent by BuddyQ itself, but the browser then contacts that site. |
| **Piper TTS** | Text-to-speech | **None** — runs locally. Piper and the default voice are bundled in `tts/`; no download is needed. |

> **Privacy:** the "nothing leaves your machine" claim only holds while `LLM_API_URL` points at a **loopback** host (`127.0.0.1` / `localhost` / `::1`) **and** you accept that search/weather/model-download requests still go out. BuddyQ prints a `PRIVACY WARNING` at startup for non-loopback LLM endpoints. What counts as "safe" for you may differ from what is safe for someone else — do your own review.

<br/>

## ✨ Features

| Feature | Details |
|---|---|
| 🎙️ **Always-on voice input** | VAD-based continuous microphone listening — records full utterances, triggers on speech, stops on natural silence |
| 🧠 **Local LLM via LM Studio / llama.cpp** | Uses the OpenAI SDK pointed at `LLM_API_URL` — works with Qwen3.5, Qwen3-VL, Gemma, Llama, Mistral and other GGUF / LM Studio models |
| 👀 **Screen / vision tool** *(off by default)* | Takes a full-screen screenshot and sends it to a local vision-capable model (e.g. Qwen3-VL-4B) to describe what is on your screen, explain code, or judge whether a website looks suspicious (visually only). Enable with `ENABLE_VISION=true` |
| 🔊 **Natural TTS** | Piper TTS — fast, clear, fully offline, real-time on CPU |
| 🌐 **Smart web search** | Five-step DuckDuckGo pipeline: query optimiser → search with retries → fast-path regex extraction → optional page fetch → LLM summariser, with a hard 30s wall-clock limit for the entire search |
| 🔍 **Credible source filtering** | Search results from Wikipedia, Reuters, BBC, AP, CoinGecko, and 40+ trusted domains are prioritised over random pages |
| 🧠 **Persistent memory** | Remembers facts about you and past sessions across restarts — compressed and stored locally as JSON |
| ⏹️ **Voice interrupt** | Say "stop" or "cancel" at any time to immediately halt TTS playback and LLM generation |
| 📅 **Always date-aware** | Current date and time injected into every LLM prompt — never claims it doesn't know what day it is |
| 💬 **STT error recovery** | Detects garbled transcriptions and uses conversation history to infer intent — asks for clarification when genuinely unclear |
| 🚫 **No reasoning tokens** | Thinking/chain-of-thought is disabled via `extra_body={"chat_template_kwargs": {"thinking": False}}` for both normal and web-search LLM calls — faster, more concise responses on models that support it |
| 📁 **Session logging** | Every conversation saved as structured JSON with timestamps |
| 🔒 **Local-first privacy (not fully offline)** | LLM traffic stays on your machine **while `LLM_API_URL` points at a loopback host** (`127.0.0.1` / `localhost`). Point it at a remote OpenAI-compatible server and prompts, conversations and (with vision on) screenshots are sent there — BuddyQ prints a startup privacy warning. Web search hits DuckDuckGo, weather hits Open-Meteo, and the first STT run downloads a Whisper model from Hugging Face. STT/TTS run locally. See [Network / external requests](#-network--external-requests). |
| 🧩 **Modular tools** | Each tool is its own file implementing a small `BaseTool` interface (web search, weather, system control, notes, timers, screen/vision, etc.) |

<br/>

## 🏗️ Architecture

```text
  🎤 Microphone
       │
       ▼
  ┌──────────┐   VAD + silence detection
  │  STT     │──────────────────────────────▶  transcribed text
  │ Whisper  │
  └──────────┘
       │
       ▼
  ┌──────────────────┐
  │  Interrupt check  │──── "stop" / "cancel" ──▶  halt pipeline
  └──────────────────┘
       │
       ▼
  ┌──────────────────┐   Tool + search router
  │  Tool Router     │──── "on my screen" ─────▶  Screen / vision tool
  │                  │──── live data ─────────▶  Web search tool
  │                  │──── instant tools ─────▶  timer / notes / system
  │                  │──── pure chat ─────────▶  LLM directly
  └──────────────────┘
       │
       ▼ (tool results injected when used)
  ┌──────────┐   OpenAI-compatible client   ┌─────────────────────────┐
  │   LLM    │─────────────────────────────▶│ system prompt + date +  │
  │ LM Studio│                              │ memory + history        │
  │ / llama  │                              └─────────────────────────┘
  └──────────┘
       │
       │ sentence by sentence
       ▼
  ┌──────────┐   speech normalizer   ┌────────────────┐
  │   TTS    │──────────────────────▶│  🔊 Speaker     │
  │  Piper   │  ($95k → "95 thousand │                │
  └──────────┘   US dollars", etc.)  └────────────────┘
       │
       ▼
  ┌──────────┐
  │  Memory  │──── session end ──────▶  facts + episodes → memory.json
  │ (JSON)   │
  └──────────┘
       │
       ▼
  ┌──────────┐
  │ Session  │──────────────────────▶  📄 sessions/YYYY-MM-DD/transcript.json
  │  Logger  │
  └──────────┘
```

<br/>

## 📁 Project Structure

```text
BuddyQ/
│
├── start.bat                    ← Single launch file — runs everything
├── requirements.txt             ← Python dependencies
├── README.md
│
├── core/                        ← Main application logic
│   ├── main.py                  ← Orchestrator, pipeline, search engine, speech normalizer, tool router
│   ├── config.py                ← All settings in one place (LLM_API_URL, model names, audio config)
│   ├── memory.py                ← Persistent memory — facts + episode storage
│   ├── session.py               ← Session management + JSON logging
│   ├── stt_worker.py            ← Speech-to-text (faster-whisper)
│   ├── tts_worker.py            ← Text-to-speech (Piper)
│   ├── temp/                    ← Temporary audio files (auto-managed)
│   │
│   └── tools/                   ← Tool modules — add new tools here
│       ├── __init__.py          ← Tool registry + helper functions
│       ├── base.py              ← BaseTool interface
│       ├── web_search.py        ← DuckDuckGo search with credible source filtering + LLM summariser
│       ├── weather_tool.py      ← Weather via free Open-Meteo API (no scraping, no API key)
│       ├── system_tool.py       ← System actions ("copy that", "save that", etc.)
│       ├── notes_tool.py        ← Local note storage and recall
│       ├── timer_tool.py        ← Timers and alarms wired into TTS
│       └── screen_tool.py       ← Screen / vision tool using local LM Studio vision model
│
├── stt/                         ← STT environment
│   ├── venv/                    ← Python virtual environment
│   └── model_cache/             ← Whisper model files (auto-downloaded on first run)
│
├── tts/                         ← Bundled Piper TTS (no install needed)
│   ├── bin/
│   │   ├── windows/             ← piper.exe + runtime DLLs + espeak-ng-data/
│   │   └── linux/               ← piper + shared libraries + espeak-ng-data/
│   ├── voices/                  ← Bundled voices (chosen by LANGUAGE)
│   │   ├── default_voice.onnx         ← English (fallback for other languages)
│   │   ├── default_voice.onnx.json
│   │   ├── pt_BR-edresson-low.onnx    ← Portuguese (pt / pt-BR)
│   │   └── pt_BR-edresson-low.onnx.json
│   └── NOTICE.md                ← Bundled versions & licenses
│
├── models/                      ← LLM files (if you run llama.cpp directly)
│   ├── llama-server.exe         ← (optional) llama.cpp server binary
│   └── *.gguf                   ← Your GGUF model file
│
├── memory/                      ← Persistent memory (auto-created)
│   └── memory.json              ← Facts and session episodes
│
└── sessions/                    ← Conversation history (auto-created)
    └── YYYY-MM-DD_HH-MM/
        ├── transcript.json      ← Full conversation as JSON
        └── latest.txt           ← Most recent user utterance
```

<br/>

## 🧩 Bundled TTS components & licenses

BuddyQ ships Piper and a default voice inside `tts/`, so text-to-speech works with **no install and no network**. These are **external third-party files**, and each comes with its own license:

| File(s) | What it is | License |
|---|---|---|
| `tts/bin/*/piper[.exe]` | Piper TTS engine | **MIT** — https://github.com/rhasspy/piper |
| `tts/bin/*/piper_phonemize*` | Piper phonemizer | **MIT** — https://github.com/rhasspy/piper-phonemize |
| `tts/bin/*/onnxruntime*` | ONNX Runtime (inference) | **MIT** — https://github.com/microsoft/onnxruntime |
| `tts/bin/*/espeak-ng*` + `espeak-ng-data/` | eSpeak NG phoneme data | **GPLv3** — https://github.com/espeak-ng/espeak-ng |
| `tts/bin/*/libtashkeel_model.ort` | Arabic diacritics model | **MIT** — https://github.com/mush42/libtashkeel |
| `tts/bin/windows/*140.dll` | Microsoft VC++ runtime (app-local) | **Microsoft Software License Terms** (redistributable, app-local) |
| `tts/voices/default_voice.onnx(.json)` | Default voice (LJSpeech, English) | **Public domain** (LJSpeech dataset) |
| `tts/voices/pt_BR-edresson-low.onnx(.json)` | Portuguese (pt-BR) voice | **CC BY 4.0** — https://github.com/Edresson/TTS-Portuguese-Corpus |

**Voice is chosen from `LANGUAGE`** (`.env`): `pt` / `pt-br` → the bundled Brazilian voice (`pt_BR-edresson-low`); every other language → the bundled English voice (`default_voice`). No download is involved — both voices ship in `tts/voices/`.

> **You can delete `tts/` if you want — but BuddyQ's TTS depends on Piper, so removing it breaks text-to-speech.** If you remove these files you must either supply your own Piper build + voice, **or** replace `core/tts_worker.py` with a different speech engine. The bundled files are not required by any other part of the app.
>
> These components are **not covered by BuddyQ's MIT license** — they keep their own licenses above. Full details, including the GPLv3 source offer for eSpeak NG, are in [`tts/NOTICE.md`](tts/NOTICE.md).

<br/>

## 🖥️ Hardware Requirements

BuddyQ is designed to run on everyday laptops. A discrete GPU (e.g. GTX 1660) helps a lot for larger vision models in LM Studio, but CPU-only still works with small models.

| Component | Minimum | Recommended |
|---|---|---|
| CPU | 4-core with AVX2 | Intel i5/i7 6th gen+ or AMD Ryzen 5+ |
| RAM | 8 GB | 16 GB |
| Storage | 5 GB free | 10 GB free |
| GPU | Not required | 6 GB+ VRAM if you want fast vision (Qwen3-VL-4B, etc.) |
| OS | Windows 10/11 or Linux x86_64 | Windows 10/11 or Linux x86_64 |
| Microphone | Any USB or built-in | Headset for best STT accuracy |

> Tested on: Intel i7-6700HQ · 16 GB RAM · GTX 1660 · Windows 11 · LM Studio with Qwen3.5-4B and Qwen3-VL-4B.

<br/>

## ⚡ Installation

### Step 1 — Clone the repository

```powershell
git clone https://github.com/jaknak13-source/BuddyQ.git
cd BuddyQ
```

### Step 2 — Create the Python virtual environment

```powershell
python -m venv stt\venv
stt\venv\Scripts\python.exe -m pip install --upgrade pip
stt\venv\Scripts\python.exe -m pip install -r requirements.txt
```

> All dependencies in `requirements.txt` are **pinned to exact versions** for reproducible installs. Bump them deliberately and re-test.

### Step 2b — Create your `.env`

```powershell
copy .env.example .env
```

`.env` holds your LLM endpoint, model names and feature toggles. `.env.example` is a safe template — edit the copy for your setup. If you use a real provider that needs an API key, set `LLM_API_KEY` there (never hardcode it in source).

### Step 3 — Piper TTS (already included)

Piper TTS and its voice models are bundled with BuddyQ. No separate installation, downloads, or manual configuration are required.

The bundled files live in `tts/` (`bin/windows/`, `bin/linux/`, and `voices/`). `core/config.py` selects the correct executable for your operating system and picks the voice from `LANGUAGE` (`pt`/`pt-br` → `pt_BR-edresson-low`; anything else → `default_voice`), resolving everything relative to the project folder so TTS works no matter which directory you launch from.

### Step 4 — Choose your LLM backend

BuddyQ expects an OpenAI-compatible HTTP endpoint configured in `.env` (loaded at startup by `core/config.py`):

```ini
# .env
LLM_API_URL        = http://127.0.0.1:1234/v1   # LM Studio default (loopback)
LLM_API_KEY        = no-key-needed              # placeholder for local servers
MODEL_NAME         = qwen3.5-4b-instruct          # main text model
VISION_MODEL_NAME  = qwen3.5-4b-instruct          # vision / screen model
```

> **Privacy:** the "nothing leaves your machine" guarantee holds only for a **loopback** endpoint (`127.0.0.1` / `localhost`). If you point `LLM_API_URL` at a remote server, BuddyQ prints a `PRIVACY WARNING` at startup because prompts, conversations and (with `ENABLE_VISION=true`) screenshots are transmitted off your machine.

**Option A — LM Studio (recommended)**

1. Install [LM Studio](https://lmstudio.ai).
2. Download a text model (e.g. `qwen3.5-4b`) and a vision model (e.g. `qwen3-vl-4b-instruct`).
3. Start the LM Studio local server on port 1234 with both models available.
4. Copy the model IDs from LM Studio into `MODEL_NAME` and `VISION_MODEL_NAME`.

**Option B — Raw llama.cpp server**

Set `LLM_API_URL` to `http://127.0.0.1:8080/v1` and start `llama-server.exe` with OpenAI-compatible endpoints enabled.

### Step 5 — Start your backend

- **LM Studio:** click "Start Server" and wait until `/v1/chat/completions` is available.
- **llama.cpp:** run:

```powershell
models\llama-server.exe --model models\your-model.gguf --port 8080 --ctx-size 4096 --threads 4
```

### Step 6 — Launch BuddyQ

```powershell
start.bat
```

<br/>

## ⚙️ Configuration

All settings live in `.env` (parsed at startup by `core/config.py`; real environment variables win over the file).

```ini
# .env (excerpt)

# ── LLM backend ───────────────────────────────────────────────
LLM_API_URL        = http://127.0.0.1:1234/v1
LLM_API_KEY        = no-key-needed
MODEL_NAME         = qwen3.5-4b-instruct
VISION_MODEL_NAME  = qwen3.5-4b-instruct
MAX_TOKENS         = 1500
TEMPERATURE        = 0.35

# ── Feature toggles (search ON, vision OFF, rest ON) ──────────
ENABLE_WEB_SEARCH       = true
ENABLE_VISION           = false
ENABLE_WEATHER          = true
ENABLE_TIMER            = true
ENABLE_NOTES            = true
ENABLE_CALCULATOR       = true
ENABLE_DATETIME         = true
ENABLE_SYSTEM           = true
ENABLE_MEMORY           = true
ENABLE_SESSION_LOGGING  = true
```

### Feature toggles

Every capability is independently switchable. A tool that is off is never registered — its keywords never trigger and its code path (network, screen capture, file writes) never runs.

| Toggle | Default | What it controls |
|---|---|---|
| `ENABLE_WEB_SEARCH` | **on** | DuckDuckGo web search (network) |
| `ENABLE_VISION` | **off** | Screen capture + vision model (needs `mss` + `Pillow` + a multimodal model) |
| `ENABLE_WEATHER` | on | Open-Meteo weather (network, no key) |
| `ENABLE_TIMER` | on | Timers / alarms (local, speaks via TTS) |
| `ENABLE_NOTES` | on | Notes and lists (local JSON) |
| `ENABLE_CALCULATOR` | on | Exact math + unit conversions (local) |
| `ENABLE_DATETIME` | on | Date / time (local) |
| `ENABLE_SYSTEM` | on | Volume, apps, power, clipboard (further gated by the `*_MODE` settings) |
| `ENABLE_MEMORY` | on | Cross-session memory (LLM-compressed at shutdown) |
| `ENABLE_SESSION_LOGGING` | on | Transcript logging to `sessions/` |

### Audio / STT tuning

```ini
# .env (these currently live in core/config.py — see the file to change them)
SAMPLE_RATE        = 16000
SILENCE_THRESHOLD  = 0.015
SILENCE_DURATION   = 2.1
MAX_RECORD_SECONDS = 90

WHISPER_MODEL      = tiny
WHISPER_COMPUTE    = int8
WHISPER_THREADS    = 4
```

```python
# core/main.py (top)

MODEL_NAME  = config.MODEL_NAME
MAX_TOKENS  = config.MAX_TOKENS
TEMPERATURE = config.TEMPERATURE

_NO_THINKING = {"chat_template_kwargs": {"thinking": False}}

llm = OpenAI(base_url=config.LLM_API_URL, api_key=config.LLM_API_KEY)
_ws_set_llm(llm, MODEL_NAME, _NO_THINKING)
```

<br/>

## 🎮 Discord Voice Mode

BuddyQ can join a Discord voice channel and use it as its **microphone and speaker** instead of the local ones. The entire STT → tools → LLM → TTS pipeline is reused unchanged — only the audio I/O endpoints are swapped (`core/discord_voice.py`).

**Enable it** in `.env`:

```ini
DISCORD_ENABLED=true
DISCORD_TOKEN=your-bot-token        # from the Discord Developer Portal
DISCORD_VOICE_CHANNEL_ID=           # optional: auto-join this voice channel id
DISCORD_PREFIX=!
```

**Requirements:** the `discord.py` and `discord-ext-voice-recv` packages (with libopus) from `requirements.txt`. In Discord mode the **system and vision tools are automatically disabled** (the input is untrusted and those tools act on the host machine).

**Control commands** (in a text channel the bot can see):

| Command | Action |
|---|---|
| `!join` | Join the voice channel you are currently in |
| `!leave` | Leave the voice channel |
| `!stop` | Stop speaking immediately |

Audio flow: Discord receive (48 kHz stereo) → downmix + resample to 16 kHz mono → the existing VAD/Whisper STT → the existing pipeline → Piper TTS → resample to 48 kHz stereo → voice client playback. The bot ignores its own voice and pauses listening while it talks, so it never transcribes itself.

<br/>

## 👀 Screen / Vision Tool

The screen tool lets the assistant see your current desktop:

- Summarise the page on screen.
- Describe UI elements and diagrams.
- Explain code shown in your editor.
- Comment on obvious visual red flags on websites (typos, mismatched logos, weird URLs).

**Implementation highlights** (`core/tools/screen_tool.py`):

- Uses `mss` to capture the primary monitor.
- Encodes the screenshot as base64 PNG.
- Calls the vision model via the OpenAI-compatible LM Studio API:

```python
resp = client.chat.completions.create(
    model=VISION_MODEL_NAME,
    messages=[
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": full_text},
                {"type": "input_image",
                 "image_url": {"url": "data:image/png;base64," + b64_image}},
            ],
        }
    ],
    max_tokens=320,
    temperature=0.3,
    stream=False,
    extra_body=_NO_THINKING,
)
```

**Example phrases:**
- *"What's on my screen?"*
- *"Summarise this page."*
- *"Explain this code on screen."*
- *"Does this website look legit visually?"*

<br/>

## 🌐 Web Search

`core/tools/web_search.py` implements a five-step DuckDuckGo pipeline:

1. **Optional query optimiser** — uses the main LLM to refine the query (skipped for simple lookups).
2. **DuckDuckGo HTML search** — up to 10 snippets, 8s timeout, 3 retries.
3. **Regex fast-path extraction** — instantly handles prices, officeholders, and basic stats.
4. **Page fetch** — only triggered when snippets are thin (< 60 words).
5. **LLM summariser** — `max_tokens=120`, thinking disabled.

A credible-domain list prioritises sites like:

- `wikipedia.org`, `britannica.com`
- `reuters.com`, `apnews.com`, `bbc.com`
- `coinmarketcap.com`, `coingecko.com`, `coindesk.com`
- `nature.com`, `nih.gov`, `nasa.gov`
- …and many others

<br/>

## 🧠 Memory System

Memory is stored in `memory/memory.json` as:

- **`facts`** — stable personal info (name, location, preferences).
- **`episodes`** — short summaries of notable conversations.

Both are loaded on startup and injected into a single combined system message so Qwen-style chat templates are respected.

<br/>

## 🗣️ Voice Commands

| Phrase | Action |
|---|---|
| Any question | Normal answer |
| `stop`, `cancel`, `shut up`, `forget it`, `stop talking` | Immediately abort TTS and LLM generation |

<br/>

## 🧩 Adding a New Tool

Create `core/tools/my_tool.py` implementing `BaseTool`, then register it in `core/tools/__init__.py`. The orchestrator discovers tools by name and keyword list — you don't need to change the main pipeline.

<br/>

## 🔧 Troubleshooting

| Symptom | Fix |
|---|---|
| No audio output | Check the default audio device and Piper logs |
| Linux: "piper is not executable" | Run `chmod +x tts/bin/linux/piper` once (see `tts/NOTICE.md`) |
| Linux: missing shared library | Ensure the bundled `tts/bin/linux/*.so*` files are present and readable |
| Model not found / 404 | Verify `LLM_API_URL` and `MODEL_NAME` against LM Studio server logs |
| Vision very slow | Downscale screenshots in `screen_tool.py` and keep LM Studio context length reasonable (e.g. 8k–12k) |
| Search too slow | DDG and summariser have hard timeouts; ensure network is OK and reduce `MAX_TOTAL_SECS` if desired |

<br/>

## 🗺️ Roadmap

- [x] Continuous VAD-based listening
- [x] Local LLM via LM Studio / llama.cpp
- [x] Web search with credible source filtering
- [x] Persistent cross-session memory
- [x] Voice interrupt (stop/cancel)
- [x] Speech normalizer (currencies, units, abbreviations)
- [x] Thinking / reasoning token suppression
- [x] Screen / vision tool using local models
- [ ] Wake word detection
- [ ] Calendar and reminders tool
- [ ] Smart home / Home Assistant integration
- [ ] Multi-language STT and TTS
- [x] Linux support (bundled Piper binary for x86_64)
- [ ] macOS support
- [ ] Simple GUI / tray icon
- [ ] Possible robotics application / mobile assistant

<br/>

## 🤝 Contributing

Fork, create a branch, commit, and open a PR. Good first issues:

- New tools (calendar, browser automation, IDE helpers).
- Performance improvements for screen / vision and search.
- Extended credible-domain list.
- Cross-platform audio support.

<br/>

## 🙏 Credits

BuddyQ was created by **[jaknak13-source](https://github.com/jaknak13-source)** — original author and maintainer of the project. This repository is a personal copy with my own modifications; all credit for the original design and implementation goes to the author.

- Original project: **https://github.com/jaknak13-source/BuddyQ**

<br/>

## 📄 License

MIT License — see [LICENSE](LICENSE) for full text.

---

<div align="center">

Built to run anywhere. Designed to stay private.

⭐ Star the repo if you find it useful · Issues and PRs welcome

</div>
