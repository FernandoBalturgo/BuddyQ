"""
Discord Voice Module - BuddyQ Voice Assistant

What it does:
    Joins a Discord voice channel and swaps the audio I/O endpoints of the
    existing pipeline:
        - IN : Discord voice receive (48 kHz / 16-bit / stereo)
               -> downmix + resample to 16 kHz mono
               -> 100 ms float32 chunks -> stt_worker external source
        - OUT: tts_worker external sink (float32 mono + rate)
               -> resample to 48 kHz stereo s16 -> voice client playback

    The STT (Whisper) + VAD, tool router, LLM and Piper TTS are all reused
    unchanged. Only the microphone and speakers are replaced.

How to enable:
    Set DISCORD_ENABLED=true and DISCORD_TOKEN in .env (see .env.example).
    Requires the "discord.py" and "discord-ext-voice-recv" packages plus libopus.

How to replace/upgrade:
    - Swap the resamplers in _to_mono_16k() / _to_stereo_48k_bytes().
    - Change the control commands in BuddyBot.on_message().
"""

import os
import sys
import threading
import time
from queue import Queue, Empty

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import stt_worker
import tts_worker

import discord
from discord.ext import voice_recv

# ============================================================================
# AUDIO FORMAT CONSTANTS
# ============================================================================

DISCORD_RATE     = 48000                       # Discord voice is always 48 kHz
DISCORD_CHANNELS = 2                           # stereo
STT_RATE         = config.SAMPLE_RATE          # 16000 — what Whisper / VAD want
STT_CHUNK_SAMPLES = int(STT_RATE * 100 / 1000)  # 100 ms of 16 kHz mono = 1600
FRAME_MS         = 20
FRAME_BYTES      = int(DISCORD_RATE * FRAME_MS / 1000) * DISCORD_CHANNELS * 2  # 3840

# Set while the bot is playing / has queued audio, so the STT source can drop
# incoming speech and never transcribe the bot's own voice.
SPEAKING = threading.Event()

_interrupt_event = None      # wired from main.py (shared stop/cancel flag)
_audio_in_queue = None       # 16 kHz mono float32 chunks -> stt_worker
_play_queue    = None        # 48 kHz stereo s16 bytes -> voice client
_bot           = None        # BuddyBot instance (set in run())

_stop = threading.Event()


# ============================================================================
# RESAMPLERS
# ============================================================================

def _to_mono_16k(data: bytes) -> np.ndarray:
    """48 kHz stereo s16 bytes -> 16 kHz mono float32."""
    pcm = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
    if DISCORD_CHANNELS == 2:
        pcm = pcm.reshape(-1, 2).mean(axis=1)
    # 48000 / 16000 = 3 exactly -> box-filter decimation by 3
    n = (len(pcm) // 3) * 3
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    return pcm[:n].reshape(-1, 3).mean(axis=1)


def _to_stereo_48k_bytes(mono: np.ndarray, rate: int) -> bytes:
    """float32 mono (any rate) -> 48 kHz stereo s16 bytes."""
    if rate != DISCORD_RATE and len(mono) > 1:
        duration = len(mono) / float(rate)
        n_out = int(duration * DISCORD_RATE)
        if n_out <= 0:
            return b""
        x_old = np.linspace(0.0, 1.0, num=len(mono), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        mono = np.interp(x_new, x_old, mono)
    stereo = np.repeat(mono[:, None], DISCORD_CHANNELS, axis=1)
    pcm = np.clip(stereo, -1.0, 1.0)
    return (pcm * 32767.0).astype(np.int16).tobytes()


# ============================================================================
# HELPERS
# ============================================================================

def _drain(q):
    if q is None:
        return
    while True:
        try:
            q.get_nowait()
        except Empty:
            break


def _self_user_id():
    try:
        return _bot.user.id if (_bot and _bot.user) else None
    except Exception:
        return None


def _rms(data: np.ndarray) -> float:
    if len(data) == 0:
        return 0.0
    return float(np.sqrt(np.mean(data ** 2)))


# ============================================================================
# RECEIVE SINK  (Discord -> STT)
# ============================================================================

class _RecvSink(voice_recv.AudioSink):
    """Decodes Discord PCM, resamples, and feeds 100 ms chunks to stt_worker."""

    def __init__(self):
        self._buf = np.zeros(0, dtype=np.float32)
        self.last_voice = time.time()
        self._dbg_pkts = 0
        self._dbg_last = 0.0

    def write(self, user, data):
        # voice_recv hands us a VoiceData object; the decoded PCM is in .pcm.
        # (Older/other sinks may pass raw bytes — tolerate both.)
        pcm = getattr(data, "pcm", data)

        # Ignore our own playback (and any bot) to avoid self-transcription.
        uid = getattr(user, "id", None)
        if uid is None or uid == _self_user_id() or getattr(user, "bot", False):
            return

        self.last_voice = time.time()

        # Don't transcribe while Buddy is talking.
        if SPEAKING.is_set():
            return

        if not pcm:
            return

        mono = _to_mono_16k(pcm)
        if len(mono) == 0:
            return

        if config.DISCORD_DEBUG:
            self._dbg_pkts += 1
            now = time.time()
            if now - self._dbg_last >= 1.0:
                self._dbg_last = now
                print(f"[DISCORD RX] {self._dbg_pkts} pkts/s  rms={_rms(mono):.4f}  "
                      f"buffer={len(self._buf)}", flush=True)

        self._buf = np.concatenate([self._buf, mono])

        while len(self._buf) >= STT_CHUNK_SAMPLES:
            chunk = self._buf[:STT_CHUNK_SAMPLES]
            self._buf = self._buf[STT_CHUNK_SAMPLES:]
            if _audio_in_queue is not None and not SPEAKING.is_set():
                _audio_in_queue.put(chunk.copy())

    def wants_opus(self) -> bool:
        # Ask voice_recv to decode Opus to PCM for us.
        return False

    def cleanup(self):
        # Called by voice_recv when the sink is detached / connection closes.
        self._buf = np.zeros(0, dtype=np.float32)


# ============================================================================
# PLAYBACK SOURCE  (TTS -> Discord)
# ============================================================================

class _QueueAudioSource(discord.AudioSource):
    """Streams 20 ms 48 kHz stereo s16 frames from a queue into the voice client."""

    def __init__(self, q: Queue):
        self._q = q
        self._buf = b""
        self._stop = False

    def read(self) -> bytes:
        global _tx_sent_bytes
        while len(self._buf) < FRAME_BYTES:
            try:
                chunk = self._q.get(timeout=0.5)
            except Empty:
                if self._stop:
                    return None
                # Keep the connection alive with silence.
                self._buf += b"\x00" * (FRAME_BYTES - len(self._buf))
                break
            if chunk is None:      # explicit stop sentinel
                self._stop = True
                return None
            self._buf += chunk

        out = self._buf[:FRAME_BYTES]
        self._buf = self._buf[FRAME_BYTES:]
        if config.DISCORD_DEBUG and any(out):
            _tx_sent_bytes += len(out)
        return out

    def cleanup(self):
        pass


def _tts_sink(audio: np.ndarray, rate: int):
    """tts_worker external sink: resample and enqueue for the voice client."""
    if _play_queue is None:
        return
    data = _to_stereo_48k_bytes(audio, rate)
    if data:
        _play_queue.put(data)
        SPEAKING.set()
        if config.DISCORD_DEBUG:
            print(f"[DISCORD TX] queued {len(data)} bytes @ {rate}Hz "
                  f"(q={_play_queue.qsize()})", flush=True)


# ============================================================================
# BOT
# ============================================================================

class BuddyBot(discord.Client):
    # NOTE: BuddyBot is the Discord *client* (gateway + message events), so it
    # must inherit from discord.Client. voice_recv.VoiceRecvClient is a *voice
    # connection* object (created per channel via channel.connect(cls=...)) and
    # does not accept `intents`, so inheriting from it raised
    # "VoiceRecvClient.__init__() got an unexpected keyword argument 'intents'".

    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.voice_states = True
        super().__init__(intents=intents)
        self.vc = None
        self.sink = _RecvSink()
        self._playback_started = False

    # ── lifecycle ────────────────────────────────────────────────────────────
    async def on_ready(self):
        print(f"[DISCORD] Logged in as {self.user} (id {self.user.id})", flush=True)
        if config.DISCORD_VOICE_CHANNEL_ID:
            await self._join_channel(config.DISCORD_VOICE_CHANNEL_ID)

    async def on_message(self, message):
        if message.author.bot:
            return
        if not message.content.startswith(config.DISCORD_PREFIX):
            return

        cmd = message.content[len(config.DISCORD_PREFIX):].strip().lower()

        if cmd == "join":
            await self._join_author(message)
        elif cmd in ("leave", "quit", "disconnect"):
            await self._leave()
            await message.channel.send("Left the voice channel.")
        elif cmd == "stop":
            _drain(_play_queue)
            SPEAKING.clear()
            if _interrupt_event is not None:
                _interrupt_event.set()
            await message.channel.send("Stopped.")
        elif cmd in ("help", "commands"):
            await message.channel.send(
                f"{config.DISCORD_PREFIX}join — join your voice channel\n"
                f"{config.DISCORD_PREFIX}leave — leave the voice channel\n"
                f"{config.DISCORD_PREFIX}stop — stop speaking now"
            )

    # ── voice connection ─────────────────────────────────────────────────────
    async def _join_author(self, message):
        if not message.author.voice:
            await message.channel.send("You are not in a voice channel.")
            return
        await self._join_channel(str(message.author.voice.channel.id))

    async def _join_channel(self, channel_id):
        global _leaving
        try:
            channel = self.get_channel(int(channel_id))
        except (TypeError, ValueError):
            channel = None
        if channel is None:
            print(f"[DISCORD] Voice channel {channel_id} not found.", flush=True)
            return
        _leaving = False

        if self.vc and self.vc.is_connected():
            await self.vc.move_to(channel)
        else:
            self.vc = await channel.connect(cls=voice_recv.VoiceRecvClient)
            # Attach the receive sink once, on a fresh connection only.
            try:
                self.vc.listen(self.sink)
            except Exception as e:
                print(f"[DISCORD] Could not attach receive sink: {e}", flush=True)

        self.sink.last_voice = time.time()

        if not self._playback_started:
            try:
                self.vc.play(_QueueAudioSource(_play_queue))
                self._playback_started = True
                print("[DISCORD] Playback source attached.", flush=True)
            except Exception as e:
                print(f"[DISCORD] Could not attach playback source: {e}", flush=True)

        print(f"[DISCORD] Joined voice channel '{channel.name}'.", flush=True)

    async def _leave(self):
        global _leaving
        if self.vc and self.vc.is_connected():
            await self.vc.disconnect()
        self.vc = None
        self._playback_started = False
        _drain(_play_queue)
        SPEAKING.clear()
        _leaving = False
        print("[DISCORD] Left voice channel.", flush=True)


# ============================================================================
# MONITOR  (speaking flag + idle leave)
# ============================================================================

def _monitor_loop():
    global _dbg_last_hb
    while not _stop.is_set():
        try:
            vc = getattr(_bot, "vc", None) if _bot else None

            if vc is not None and vc.is_connected():
                # Honour stop/cancel: flush queued audio.
                if _interrupt_event is not None and _interrupt_event.is_set():
                    if config.DISCORD_DEBUG:
                        print("[DISCORD] Interrupt event set — draining playback.",
                              flush=True)
                    _drain(_play_queue)
                    _interrupt_event.clear()

                # The playback source emits silence whenever the queue is empty
                # (to keep the voice connection warm), so vc.is_playing() stays
                # True forever. Derive "speaking" from real queued audio / TTS
                # activity instead — otherwise SPEAKING never clears and the
                # receive sink drops every incoming chunk (bot goes deaf).
                queued = _play_queue is not None and not _play_queue.empty()
                busy = queued or tts_worker.IS_SPEAKING.is_set()
                if busy:
                    SPEAKING.set()
                else:
                    SPEAKING.clear()

                # Auto-leave when the channel is empty of humans, or idle too long.
                # NB: VoiceChannel exposes .members (there is no .voice_members).
                humans = [m for m in vc.channel.members if not m.bot]
                if not humans:
                    _leave_async()
                elif config.DISCORD_IDLE_LEAVE_SECONDS > 0:
                    idle = time.time() - _bot.sink.last_voice
                    if idle > config.DISCORD_IDLE_LEAVE_SECONDS and not busy:
                        print("[DISCORD] Idle timeout — leaving.", flush=True)
                        _leave_async()

                if config.DISCORD_DEBUG:
                    now = time.time()
                    if now - _dbg_last_hb >= 2.0:
                        _dbg_last_hb = now
                        age = now - _bot.sink.last_voice
                        qsize = _play_queue.qsize() if _play_queue is not None else 0
                        dave = "none"
                        try:
                            ds = getattr(vc._connection, "dave_session", None)
                            if ds is not None:
                                dave = f"ready={getattr(ds, 'ready', None)}"
                        except Exception:
                            pass
                        print(f"[DISCORD RX] heartbeat: last voice {age:.1f}s ago  "
                              f"speaking={busy}  queued={qsize}  "
                              f"tx_sent={_tx_sent_bytes}  dave={dave}", flush=True)
            else:
                SPEAKING.clear()
        except Exception as e:
            # A single bad iteration must never kill the monitor thread.
            print(f"[DISCORD] Monitor loop error: {e}", flush=True)

        time.sleep(0.1)


_leaving = False
_dbg_last_hb = 0.0
_tx_sent_bytes = 0

def _leave_async():
    """Schedule BuddyBot._leave() once on the bot's event loop (from monitor)."""
    global _leaving
    if _bot is None or _leaving:
        return
    _leaving = True
    try:
        loop = _bot.loop
        if loop and loop.is_running():
            import asyncio
            asyncio.run_coroutine_threadsafe(_bot._leave(), loop)
        else:
            _leaving = False
    except Exception as e:
        _leaving = False
        print(f"[DISCORD] Auto-leave failed: {e}", flush=True)


# ============================================================================
# VOICE_RECV PATCH  (DAVE E2EE decryption + keep the router alive)
# ============================================================================

def _patch_voice_recv_opus():
    """
    Two problems with the stock discord-ext-voice-recv 0.5.2a179 on discord.py
    2.7+:

    1. DAVE (Discord Audio & Video End-to-End Encryption). Incoming Opus frames
       are still E2EE-encrypted, so the Opus decoder produces pure noise (and
       sometimes raises OpusError: corrupted stream). The stock extension has no
       DAVE support, so the bot "hears" garbage. We decrypt each frame with the
       voice client's own DaveSession before decoding (mirrors upstream PR #54).

    2. A single bad packet raises out of PacketDecoder.pop_data(), escapes the
       PacketRouter thread and kills it (bot goes permanently deaf). We swallow
       decode errors so the router keeps running.

    Idempotent and version-tolerant. No site-packages are modified.
    """
    try:
        from discord.ext.voice_recv import opus as _vr_opus
    except Exception as e:  # optional dependency / layout changed
        print(f"[DISCORD] Could not patch voice_recv opus module: {e}", flush=True)
        return

    # 0.5.2a179 names it PacketDecoder; older builds used OpusDecoder.
    cls = getattr(_vr_opus, "PacketDecoder", None) or getattr(_vr_opus, "OpusDecoder", None)
    if cls is None:
        print("[DISCORD] voice_recv PacketDecoder not found — patches skipped.", flush=True)
        return

    # ── 1) Keep the router alive on any decode/decrypt failure ────────────────
    pop = getattr(cls, "pop_data", None)
    if pop is not None and not getattr(pop, "_buddyq_patched", False):
        _orig_pop = pop

        def pop_data(self, *args, **kwargs):
            try:
                return _orig_pop(self, *args, **kwargs)
            except Exception:
                # Corrupt/undecryptable packet: skip it, keep the router alive.
                return None
        pop_data._buddyq_patched = True
        cls.pop_data = pop_data

    # ── 2) DAVE (E2EE) inbound decryption ────────────────────────────────────
    try:
        from davey import MediaType as _MediaType
        _has_dave = True
    except Exception:
        _has_dave = False

    process = getattr(cls, "_process_packet", None)
    if _has_dave and process is not None and not getattr(process, "_buddyq_dave", False):
        _VoiceData = _vr_opus.VoiceData

        def _process_packet(self, packet):
            pcm = None

            member = self._get_cached_member()
            if member is None:
                self._cached_id = self.sink.voice_client._get_id_from_ssrc(self.ssrc)  # type: ignore
                member = self._get_cached_member()

            # Decrypt DAVE frames with the connection's own session (discord.py
            # 2.7 exposes it on the voice state). Non-E2EE calls have no session.
            try:
                vc = self.sink.voice_client
                dave_session = getattr(vc._connection, "dave_session", None)
                if dave_session is not None and packet.decrypted_data is not None:
                    if not getattr(dave_session, "ready", False):
                        # E2EE handshake not finished yet: bytes are still
                        # encrypted. Emit silence instead of decoding garbage
                        # (which would otherwise be transcribed as noise).
                        self._last_seq = packet.sequence
                        self._last_ts = packet.timestamp
                        return _VoiceData(packet, None, pcm=b"")
                    if not (hasattr(packet, "is_silence") and packet.is_silence()):
                        if not getattr(self, "_buddyq_passthrough", False):
                            try:
                                dave_session.set_passthrough_mode(True, 10)
                            except Exception:
                                pass
                            self._buddyq_passthrough = True
                        if member is not None:
                            packet.decrypted_data = dave_session.decrypt(
                                member.id, _MediaType.audio, bytes(packet.decrypted_data))  # type: ignore
            except Exception:
                # Counted by callers as a dead DAVE session; emit silence.
                self._last_seq = packet.sequence
                self._last_ts = packet.timestamp
                return _VoiceData(packet, None, pcm=b"")

            if not self.sink.wants_opus():
                packet, pcm = self._decode_packet(packet)

            data = _VoiceData(packet, member, pcm=pcm)
            self._last_seq = packet.sequence
            self._last_ts = packet.timestamp
            return data

        _process_packet._buddyq_dave = True
        cls._process_packet = _process_packet

    if not _has_dave:
        print("[DISCORD] davey not installed — DAVE/E2EE audio cannot be "
              "decrypted (install davey).", flush=True)


# ============================================================================
# PUBLIC API
# ============================================================================

def set_interrupt_event(event):
    global _interrupt_event
    _interrupt_event = event


def configure():
    """
    Create the audio queues and register them with stt_worker / tts_worker.
    Must be called BEFORE stt_worker.start() / tts_worker.start().
    """
    global _audio_in_queue, _play_queue
    _audio_in_queue = Queue()
    _play_queue    = Queue()
    _stop.clear()
    SPEAKING.clear()

    stt_worker.set_external_source(_audio_in_queue)
    tts_worker.set_external_sink(_tts_sink)


def run():
    """Start the monitor thread and run the Discord client (blocks)."""
    global _bot

    if not config.DISCORD_TOKEN:
        print("[DISCORD] DISCORD_ENABLED is true but DISCORD_TOKEN is empty — "
              "cannot connect. Set DISCORD_TOKEN in .env.", flush=True)
        return

    _patch_voice_recv_opus()

    # Silence the harmless per-packet INFO chatter (RTCP sender reports, "WS
    # payload has extra keys", "unknown ssrc"). Errors still surface.
    import logging
    logging.getLogger("discord.ext.voice_recv").setLevel(logging.WARNING)

    if config.DISCORD_DEBUG:
        print("[DISCORD] Debug diagnostics ON (DISCORD_DEBUG=true).", flush=True)

    threading.Thread(target=_monitor_loop, daemon=True, name="DiscordMonitor").start()

    _bot = BuddyBot()
    try:
        _bot.run(config.DISCORD_TOKEN)
    finally:
        _stop.set()
        _drain(_play_queue)
        SPEAKING.clear()