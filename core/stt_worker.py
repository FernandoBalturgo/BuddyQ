"""
STT Worker Module - Speech-to-Text Processing

What it does:
    Captures audio from microphone, detects speech using VAD,
    records until the speaker has been silent for SILENCE_DURATION,
    then transcribes the full utterance as one message.

What it reads:
    - Audio from the default microphone
    - Configuration from config.py

What it writes:
    - Transcribed text to session latest.txt
    - Transcript entries to transcript.json
    - Full utterance as one string to output Queue

How to replace/upgrade:
    - Adjust SILENCE_DURATION in config.py to tune when recording stops
    - Adjust SILENCE_THRESHOLD in config.py to tune mic sensitivity
    - Swap faster-whisper by replacing _transcribe() only
"""

import os
import sys
import threading
import wave
import numpy as np
import sounddevice as sd
from queue import Queue, Empty
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import session

# ============================================================================
# GLOBAL STATE
# ============================================================================

_stopped = False
_output_queue: Optional[Queue] = None
_model = None
_is_speaking_event: Optional[threading.Event] = None

# When set (Discord mode), the listen loop pulls 100 ms float32 mono chunks from
# this queue instead of opening the microphone. The VAD / transcription logic is
# identical either way.
_external_source: Optional[Queue] = None

# ============================================================================
# MODEL LOADING
# ============================================================================

def _preload_model():
    from faster_whisper import WhisperModel

    os.environ["HF_HOME"] = config.HF_HOME
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

    print(f"      Loading Whisper '{config.WHISPER_MODEL}' ({config.WHISPER_COMPUTE}) ...", flush=True)
    model = WhisperModel(
        config.WHISPER_MODEL,
        device="cpu",
        compute_type=config.WHISPER_COMPUTE,
        cpu_threads=config.WHISPER_THREADS,
    )

    # Warm-up pass
    dummy = np.zeros(config.SAMPLE_RATE, dtype=np.float32)
    list(model.transcribe(dummy, beam_size=1)[0])
    print("      Whisper model warmed up.", flush=True)
    return model


# ============================================================================
# AUDIO HELPER
# ============================================================================

def _rms(data: np.ndarray) -> float:
    return float(np.sqrt(np.mean(data ** 2)))


# ============================================================================
# LISTENING LOOP
# ============================================================================

def _run_state_machine(read_chunk, chunk_ms: int):
    """
    VAD state machine shared by the microphone and Discord sources.

    ``read_chunk()`` must return a float32 mono numpy array of exactly
    ``chunk_samples`` samples, or ``None`` when no audio is available yet
    (the loop simply skips that iteration).

    State machine:
        WAITING  — listening for speech to begin
        RECORDING — speech detected, accumulating audio
        SILENCE  — speech stopped, counting silence chunks
                   if silence exceeds SILENCE_DURATION → transcribe
                   if speech resumes → back to RECORDING

    This means Buddy waits for a full natural pause before transcribing,
    so long sentences and mid-sentence pauses are captured as one message.
    """
    # How many silent chunks before we consider the utterance done
    silence_chunks_needed = int(config.SILENCE_DURATION * 1000 / chunk_ms)

    # Minimum speech chunks before we bother transcribing (avoids noise blips)
    min_speech_chunks = 3   # 300ms minimum utterance

    STATE_WAITING   = 0
    STATE_RECORDING = 1
    STATE_SILENCE   = 2

    state         = STATE_WAITING
    buffer        = []       # accumulated speech audio
    silence_count = 0
    speech_count  = 0
    prebuffer     = []       # last few chunks before speech (so the start isn't clipped)
    PREBUFFER_CHUNKS = 5     # ~500 ms of lead-in

    while not _stopped:
        chunk = read_chunk()
        if chunk is None:
            continue
        is_loud = _rms(chunk) > config.SILENCE_THRESHOLD

        # ── WAITING: look for speech to start ───────────────────
        if state == STATE_WAITING:
            if is_loud:
                buffer       = prebuffer + [chunk]
                speech_count = 1
                silence_count = 0
                state        = STATE_RECORDING
                prebuffer    = []
                if config.DISCORD_DEBUG:
                    print("[STT] Speech detected — recording.", flush=True)
            else:
                prebuffer.append(chunk)
                if len(prebuffer) > PREBUFFER_CHUNKS:
                    prebuffer.pop(0)

        # ── RECORDING: accumulate audio ──────────────────────────
        elif state == STATE_RECORDING:
            buffer.append(chunk)

            if is_loud:
                speech_count  += 1
                silence_count  = 0
            else:
                silence_count += 1
                if silence_count >= silence_chunks_needed:
                    # Pause detected — move to silence state
                    state = STATE_SILENCE

            # Hard cap to avoid endless recording
            if len(buffer) > int(config.MAX_RECORD_SECONDS * 1000 / chunk_ms):
                state = STATE_SILENCE

        # ── SILENCE: decide whether to transcribe or resume ──────
        elif state == STATE_SILENCE:
            if is_loud:
                # Speaker resumed — keep recording
                buffer.append(chunk)
                speech_count  += 1
                silence_count  = 0
                state         = STATE_RECORDING
            else:
                # Still silent — transcribe now
                if speech_count >= min_speech_chunks:
                    # Skip if TTS is currently playing
                    if not (_is_speaking_event and _is_speaking_event.is_set()):
                        audio = np.concatenate(buffer, axis=0).flatten()
                        if config.DISCORD_DEBUG:
                            print(f"[STT] Transcribing {len(audio)} samples "
                                  f"({len(audio) / config.SAMPLE_RATE:.1f}s) "
                                  f"rms={_rms(audio):.4f}", flush=True)
                        _transcribe(audio)

                # Reset for next utterance
                buffer        = []
                speech_count  = 0
                silence_count = 0
                prebuffer     = []
                state         = STATE_WAITING


def _listen_loop():
    """Read audio (microphone or Discord external source) and run the VAD."""
    chunk_ms      = 100                                        # ms per chunk
    chunk_samples = int(config.SAMPLE_RATE * chunk_ms / 1000) # samples per chunk

    if _external_source is not None:
        print("      Discord audio source active.", flush=True)

        def _read():
            try:
                return _external_source.get(timeout=0.1)
            except Empty:
                # Discord sends no packets while the user is silent. Feed a
                # silent chunk (instead of None) so the VAD can count trailing
                # silence and finalize the utterance — otherwise it waits
                # forever for silent chunks that never arrive.
                return np.zeros(chunk_samples, dtype=np.float32)

        _run_state_machine(_read, chunk_ms)
        return

    print("      Microphone listening started.", flush=True)

    with sd.InputStream(
        samplerate=config.SAMPLE_RATE,
        channels=1,
        dtype="float32",
        blocksize=chunk_samples,
        device=None,
    ) as stream:

        def _read():
            data, _ = stream.read(chunk_samples)
            return data.copy()

        _run_state_machine(_read, chunk_ms)


def _transcribe(audio: np.ndarray):
    """Transcribe audio and push result to output queue."""
    # Empty -> follow the configured LANGUAGE (LANGUAGE_BASE); "auto" -> detect;
    # a code -> force it. tiny misdetects, so following LANGUAGE is the default.
    wl = config.WHISPER_LANGUAGE.strip()
    if wl.lower() == "auto":
        lang = None
    elif wl:
        lang = wl
    else:
        lang = config.LANGUAGE_BASE

    # Debug: dump the exact audio being transcribed so you can listen to it.
    if config.DISCORD_DEBUG:
        try:
            os.makedirs(config.TEMP_DIR, exist_ok=True)
            path = os.path.join(config.TEMP_DIR, "last_stt.wav")
            pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
            with wave.open(path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(config.SAMPLE_RATE)
                wf.writeframes(pcm16.tobytes())
        except Exception:
            pass

    try:
        segments, _ = _model.transcribe(
            audio,
            beam_size=5,
            language=lang,
            vad_filter=config.WHISPER_VAD_FILTER,
        )
        text = " ".join(s.text for s in segments).strip()
    except Exception as e:
        print(f"[STT] Transcription error: {e}", flush=True)
        return

    print(f"[STT] Transcribed: '{text}'", flush=True)

    # Ignore very short results — likely noise or a single filler sound
    if not text or len(text.split()) < 2:
        return

    # Wake word gate: when enabled, drop anything not preceded by the wake word.
    matched, command = config.match_wake_word(text)
    if not matched:
        print(f"[STT] Wake word not detected — ignoring: '{text}'", flush=True)
        return

    # Nothing left after stripping the wake word (e.g. user only said the wake word)
    if not command or len(command.split()) < 1:
        return

    session.log_user(command)
    _output_queue.put(command)


# ============================================================================
# PUBLIC API
# ============================================================================

def set_is_speaking_event(event: threading.Event):
    global _is_speaking_event
    _is_speaking_event = event


def set_external_source(source: Optional[Queue]):
    """
    Feed the listen loop from an external queue instead of the microphone.

    ``source`` must yield float32 mono numpy arrays of exactly
    ``SAMPLE_RATE * 0.1`` samples (100 ms). Call before ``start()``.
    Pass ``None`` to restore microphone input.
    """
    global _external_source
    _external_source = source


def start():
    global _output_queue, _stopped, _model

    _stopped      = False
    _output_queue = Queue()
    _model        = _preload_model()

    t = threading.Thread(target=_listen_loop, daemon=True, name="STTWorker")
    t.start()


def stop():
    global _stopped
    _stopped = True


def get_output_queue() -> Queue:
    return _output_queue
