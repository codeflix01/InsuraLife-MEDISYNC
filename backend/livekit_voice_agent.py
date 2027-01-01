"""InsuraCall Real-Time LiveKit WebRTC Voice Agent (Gemini + 8 Specialist Agents + Sarvam AI).

Audio Streaming Model (explicit distinction):
- WebRTC transport (`livekit.rtc`): continuous bidirectional 20ms PCM audio streaming with live RMS
  Voice Activity Detection (VAD), end-of-utterance (EOU) silence detection (~440ms), and hardware
  playback queue cancellation (`clear_queue`) for caller barge-in.
- Speech Recognition (Sarvam `saarika:v2.5`): **buffered turn-by-turn streaming** (each complete
  VAD utterance is flushed to Sarvam WSS/HTTP upon EOU detection), NOT continuous word-by-word ASR.
"""
from __future__ import annotations

import asyncio
import base64
from io import BytesIO
import json
import time
from typing import Any, Callable
import wave

import numpy as np
from livekit import rtc

from config import Settings
from db import Database, now_iso
from insuracall import (
    SPOKEN_GREETINGS,
    SUPPORTED_LANG_CODES,
    call_sarvam_stt_async,
    call_sarvam_tts_async,
    clear_temp_call_context,
    hash_phone,
    pcm_rms_energy,
    process_insuracall_turn,
)

AGENT_SAMPLE_RATE = 24000
AGENT_NUM_CHANNELS = 1
FRAME_MS = 20
SAMPLES_PER_FRAME = (AGENT_SAMPLE_RATE * FRAME_MS) // 1000  # 480 samples
INGEST_SAMPLE_RATE = 16000


def decode_wav_b64_to_pcm24k_frames(wav_b64: str) -> list[bytes]:
    """Decode WAV base64 audio into 20ms mono PCM16 frames @ 24kHz for LiveKit AudioSource."""
    if not wav_b64:
        return []
    raw_wav = base64.b64decode(wav_b64)
    with wave.open(BytesIO(raw_wav), "rb") as wf:
        nchannels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        src_rate = wf.getframerate()
        pcm_raw = wf.readframes(wf.getnframes())

    if not pcm_raw or sampwidth != 2:
        return []

    samples = np.frombuffer(pcm_raw, dtype=np.int16).astype(np.float32)
    if nchannels > 1:
        samples = samples.reshape(-1, nchannels).mean(axis=1)

    if src_rate != AGENT_SAMPLE_RATE and len(samples) > 1:
        target_len = max(1, int(round(len(samples) * AGENT_SAMPLE_RATE / src_rate)))
        x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
        samples = np.interp(x_new, x_old, samples)

    pcm_i16 = np.clip(np.round(samples), -32768, 32767).astype(np.int16)
    frames: list[bytes] = []
    for idx in range(0, len(pcm_i16), SAMPLES_PER_FRAME):
        chunk = pcm_i16[idx : idx + SAMPLES_PER_FRAME]
        if len(chunk) < SAMPLES_PER_FRAME:
            pad = np.zeros(SAMPLES_PER_FRAME - len(chunk), dtype=np.int16)
            chunk = np.concatenate([chunk, pad])
        frames.append(chunk.tobytes())
    return frames


class LiveKitVoiceSessionAgent:
    """Real-time bidirectional WebRTC room participant for an InsuraCall voice session."""

    def __init__(
        self,
        *,
        session_id: str,
        room_name: str,
        livekit_url: str,
        agent_token: str,
        database: Database,
        orchestrator: Any,
        settings: Settings,
        language: str = "hi",
        voice_gender: str = "female",
        build_dashboard_fn: Callable[[dict], dict] | None = None,
        on_close: Callable[[str], None] | None = None,
        max_duration_seconds: int = 600,
        abandoned_join_timeout_seconds: int = 45,
        on_room_cleanup: Callable[[str], Any] | None = None,
        wait_for_caller_before_greeting: bool = False,
        greeting_override: str = "",
        already_connected: bool = False,
    ) -> None:
        self.session_id = session_id
        self.room_name = room_name
        self.livekit_url = livekit_url
        self.agent_token = agent_token
        self.database = database
        self.orchestrator = orchestrator
        self.settings = settings
        self.language = language if language in SUPPORTED_LANG_CODES else "hi"
        self.voice_gender = voice_gender
        self.build_dashboard_fn = build_dashboard_fn
        self.on_close = on_close
        self.max_duration_seconds = max_duration_seconds
        self.abandoned_join_timeout_seconds = abandoned_join_timeout_seconds
        self.on_room_cleanup = on_room_cleanup
        self.wait_for_caller_before_greeting = wait_for_caller_before_greeting
        self.greeting_override = greeting_override
        self.already_connected = already_connected

        self.room = rtc.Room()
        self.audio_source = rtc.AudioSource(AGENT_SAMPLE_RATE, AGENT_NUM_CHANNELS)
        self.local_track: rtc.LocalAudioTrack | None = None

        self._stop_event = asyncio.Event()
        self._playback_cancel = asyncio.Event()
        self._caller_ready_event = asyncio.Event()
        self._playback_task: asyncio.Task | None = None
        self._playback_gen = 0
        self._track_tasks: set[asyncio.Task] = set()
        self._is_speaking = False
        self._turn_lock = asyncio.Lock()
        self._started_at = time.monotonic()
        self._last_activity = time.monotonic()
        self._caller_joined = False
        self._last_utterance_text = ""
        self._last_utterance_ts = 0.0
        self.telemetry: dict[str, Any] = {
            "turns": [],
            "barge_in_count": 0,
            "language_switches": [],
            "audio_frames_sent": 0,
            "tts_fallbacks": 0,
        }

    async def _emit_data(self, payload: dict[str, Any]) -> None:
        """Send JSON state or live transcript updates over the LiveKit data channel."""
        try:
            if not self.room.isconnected():
                return
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            await self.room.local_participant.publish_data(data, reliable=True, topic="insuracall")
        except Exception:
            pass

    async def _set_state(self, state: str, **extra: Any) -> None:
        await self._emit_data({"type": "state", "state": state, "language": self.language, **extra})

    async def cancel_playback(self, notify_barge_in: bool = False) -> None:
        """Interrupt active TTS audio playback cleanly on caller speech or hangup."""
        self._playback_gen += 1
        self._playback_cancel.set()
        self._is_speaking = False
        try:
            self.audio_source.clear_queue()
        except Exception:
            pass
        if self._playback_task and not self._playback_task.done():
            self._playback_task.cancel()
            try:
                await self._playback_task
            except (asyncio.CancelledError, Exception):
                pass
        self._playback_task = None
        if notify_barge_in:
            self.telemetry["barge_in_count"] = int(self.telemetry.get("barge_in_count", 0)) + 1
            await self._set_state("listening", barge_in=True)
            await self._emit_data({"type": "metrics", "event": "barge_in", "barge_in_count": self.telemetry["barge_in_count"]})

    async def _speak_text(self, text: str, lang: str, playback_gen: int, turn_timing: dict[str, Any] | None = None) -> None:
        """Synthesize Sarvam AI voice audio and stream 20ms frames into LiveKit AudioSource."""
        self._playback_cancel.clear()
        self._is_speaking = True
        await self._set_state("speaking")
        t_tts0 = time.perf_counter()
        tts_b64, tts_status = await call_sarvam_tts_async(text, lang, self.voice_gender, self.settings)
        tts_ms = int((time.perf_counter() - t_tts0) * 1000)
        if turn_timing is not None:
            turn_timing["tts_ms"] = tts_ms
            turn_timing["tts_status"] = tts_status
            turn_timing["e2e_ms"] = int(turn_timing.get("stt_ms", 0)) + int(turn_timing.get("ai_ms", 0)) + tts_ms
            await self._emit_data({
                "type": "metrics",
                **turn_timing,
                "barge_in_count": self.telemetry["barge_in_count"],
                "language_switches": len(self.telemetry["language_switches"]),
            })
        if playback_gen != self._playback_gen or self._playback_cancel.is_set() or self._stop_event.is_set():
            self._is_speaking = False
            return

        if not tts_b64:
            self.telemetry["tts_fallbacks"] = int(self.telemetry.get("tts_fallbacks", 0)) + 1
            await self._emit_data({"type": "tts_fallback", "text": text, "language": lang, "status": tts_status})
            self._is_speaking = False
            await self._set_state("listening")
            return

        frames = await asyncio.to_thread(decode_wav_b64_to_pcm24k_frames, tts_b64)
        try:
            for pcm_frame in frames:
                if playback_gen != self._playback_gen or self._playback_cancel.is_set() or self._stop_event.is_set():
                    break
                frame = rtc.AudioFrame(
                    data=pcm_frame,
                    sample_rate=AGENT_SAMPLE_RATE,
                    num_channels=AGENT_NUM_CHANNELS,
                    samples_per_channel=SAMPLES_PER_FRAME,
                )
                await self.audio_source.capture_frame(frame)
                self.telemetry["audio_frames_sent"] = int(self.telemetry.get("audio_frames_sent", 0)) + 1
                await asyncio.sleep(0)
        except asyncio.CancelledError:
            raise
        finally:
            self._is_speaking = False
            if playback_gen == self._playback_gen and not self._playback_cancel.is_set() and not self._stop_event.is_set():
                await self._set_state("listening")

    def _start_playback(self, text: str, lang: str, turn_timing: dict[str, Any] | None = None) -> None:
        self._playback_gen += 1
        gen = self._playback_gen
        if self._playback_task and not self._playback_task.done():
            self._playback_task.cancel()
        self._playback_task = asyncio.create_task(self._speak_text(text, lang, gen, turn_timing=turn_timing))

    async def handle_user_utterance(
        self,
        user_text: str,
        lang_hint: str | None = None,
        *,
        stt_ms: int = 0,
        stt_status: str = "TEXT_OR_MANUAL",
    ) -> None:
        """Execute safety screening + 8-agent RAG turn and stream spoken reply back."""
        clean = (user_text or "").strip()
        if not clean or self._stop_event.is_set():
            return
        now_m = time.monotonic()
        # Prevent duplicate turns from double-taps or back-to-back identical buffers
        if clean == self._last_utterance_text and (now_m - self._last_utterance_ts) < 1.5:
            return
        self._last_utterance_text = clean
        self._last_utterance_ts = now_m
        self._last_activity = now_m
        self._caller_joined = True
        req_lang = lang_hint if (lang_hint in SUPPORTED_LANG_CODES) else self.language

        async with self._turn_lock:
            await self.cancel_playback()
            await self._emit_data({"type": "transcript", "speaker": "user", "text": clean, "language": req_lang})
            await self._set_state("thinking")
            t_ai0 = time.perf_counter()
            try:
                out = await asyncio.to_thread(
                    process_insuracall_turn,
                    database=self.database,
                    orchestrator=self.orchestrator,
                    session_id=self.session_id,
                    caller_text=clean,
                    requested_language=req_lang,
                    build_dashboard_fn=self.build_dashboard_fn,
                )
            except Exception as exc:
                await self._emit_data({"type": "error", "detail": f"Turn processing failed: {str(exc)[:100]}"})
                await self._set_state("listening")
                return
            ai_ms = int((time.perf_counter() - t_ai0) * 1000)

            prev_lang = self.language
            self.language = out.get("language") or req_lang
            if self.language != prev_lang:
                self.telemetry["language_switches"].append({"from": prev_lang, "to": self.language})
                await self._emit_data({"type": "language_updated", "language": self.language})

            turn_timing = {
                "stt_ms": int(stt_ms),
                "stt_status": stt_status,
                "ai_ms": ai_ms,
                "ai_mode": out.get("ai_mode", ""),
                "language": self.language,
                "emergency": bool(out.get("red_flag_triggered")),
            }
            self.telemetry["turns"].append(turn_timing)
            if len(self.telemetry["turns"]) > 25:
                self.telemetry["turns"] = self.telemetry["turns"][-25:]

            await self._emit_data({
                "type": "transcript",
                "speaker": "assistant",
                "text": out["reply_text"],
                "language": self.language,
                "emergency": bool(out.get("red_flag_triggered")),
                "intent": out.get("intent", ""),
                "ai_mode": out.get("ai_mode", ""),
            })
            self._start_playback(out["reply_text"], self.language, turn_timing=turn_timing)

    async def _consume_remote_audio_track(self, track: rtc.Track) -> None:
        """Read 20ms caller microphone audio frames, run VAD/barge-in, and stream through Sarvam STT."""
        stream = rtc.AudioStream(
            track,
            sample_rate=INGEST_SAMPLE_RATE,
            num_channels=1,
            frame_size_ms=FRAME_MS,
        )
        speech_buffer = bytearray()
        in_speech = False
        speech_frames = 0
        barge_frames = 0
        silence_frames = 0

        try:
            async for event in stream:
                if self._stop_event.is_set():
                    break
                pcm_bytes = bytes(event.frame.data)
                if not pcm_bytes:
                    continue
                rms = pcm_rms_energy(pcm_bytes)

                # While AI is speaking, require stronger voice energy + 4 frames (~80ms) to trigger barge-in
                if self._is_speaking:
                    if rms >= 750.0:
                        barge_frames += 1
                        if barge_frames >= 4:
                            await self.cancel_playback(notify_barge_in=True)
                            in_speech = True
                            speech_frames = barge_frames
                            silence_frames = 0
                            speech_buffer.extend(pcm_bytes)
                            barge_frames = 0
                    else:
                        barge_frames = 0
                    continue

                if rms >= 380.0:
                    if not in_speech:
                        in_speech = True
                        speech_frames = 0
                        silence_frames = 0
                        await self._set_state("listening", vad_active=True)
                    speech_frames += 1
                    silence_frames = 0
                    speech_buffer.extend(pcm_bytes)
                    self._last_activity = time.monotonic()
                elif in_speech:
                    silence_frames += 1
                    speech_buffer.extend(pcm_bytes)

                # Flush utterance after ~440ms natural silence OR 12s max turn length
                should_flush = in_speech and (
                    (speech_frames >= 8 and silence_frames >= 22)
                    or len(speech_buffer) >= INGEST_SAMPLE_RATE * 2 * 12
                )
                if should_flush:
                    raw_pcm = bytes(speech_buffer)
                    speech_buffer = bytearray()
                    in_speech = False
                    speech_frames = 0
                    silence_frames = 0
                    if len(raw_pcm) < 3200:  # <100ms noise click
                        continue
                    await self._set_state("thinking")
                    b64_pcm = base64.b64encode(raw_pcm).decode("ascii")
                    t_stt0 = time.perf_counter()
                    transcript, stt_status = await call_sarvam_stt_async(b64_pcm, self.language, self.settings, codec="pcm16")
                    stt_ms = int((time.perf_counter() - t_stt0) * 1000)
                    if transcript and transcript.strip():
                        await self.handle_user_utterance(transcript, self.language, stt_ms=stt_ms, stt_status=stt_status)
                    else:
                        await self._emit_data({"type": "stt_status", "status": stt_status, "stt_ms": stt_ms})
                        await self._set_state("listening")
        except asyncio.CancelledError:
            pass
        finally:
            await stream.aclose()

    async def set_language(self, next_lang: str) -> None:
        if next_lang in SUPPORTED_LANG_CODES:
            self.language = next_lang
            with self.database.connect() as con:
                con.execute("UPDATE insuracall_sessions SET language=? WHERE id=?", (next_lang, self.session_id))
            await self._emit_data({"type": "language_updated", "language": next_lang})

    async def run(self) -> None:
        """Connect to the LiveKit room, greet caller, and process bidirectional audio until end/disconnect."""
        @self.room.on("participant_connected")
        def _on_participant_joined(_participant: rtc.RemoteParticipant):
            self._caller_joined = True
            self._last_activity = time.monotonic()
            self._caller_ready_event.set()

        @self.room.on("track_subscribed")
        def _on_track_subscribed(track: rtc.Track, publication: rtc.RemoteTrackPublication, participant: rtc.RemoteParticipant):
            self._caller_joined = True
            self._caller_ready_event.set()
            if track.kind == rtc.TrackKind.KIND_AUDIO:
                t = asyncio.create_task(self._consume_remote_audio_track(track))
                self._track_tasks.add(t)
                t.add_done_callback(self._track_tasks.discard)

        @self.room.on("data_received")
        def _on_data_received(packet: rtc.DataPacket):
            try:
                msg = json.loads(packet.data.decode("utf-8"))
            except Exception:
                return
            mtype = msg.get("type")
            if mtype == "set_language" and msg.get("language"):
                asyncio.create_task(self.set_language(str(msg["language"])))
            elif mtype == "user_text" and msg.get("text"):
                asyncio.create_task(self.handle_user_utterance(str(msg["text"]), msg.get("language") or self.language))
            elif mtype == "interrupt":
                asyncio.create_task(self.cancel_playback(notify_barge_in=True))
            elif mtype == "end_call":
                asyncio.create_task(self.stop())

        @self.room.on("participant_disconnected")
        def _on_participant_left(_participant: rtc.RemoteParticipant):
            asyncio.create_task(self.stop())

        try:
            if not self.already_connected or not self.room.isconnected():
                await self.room.connect(self.livekit_url, self.agent_token)
            # Attach already-present SIP/WebRTC remote tracks if agent joined after caller
            for rp in list(self.room.remote_participants.values()):
                self._caller_joined = True
                self._caller_ready_event.set()
                for pub in list(rp.track_publications.values()):
                    if pub.track is not None and pub.track.kind == rtc.TrackKind.KIND_AUDIO:
                        t = asyncio.create_task(self._consume_remote_audio_track(pub.track))
                        self._track_tasks.add(t)
                        t.add_done_callback(self._track_tasks.discard)

            self.local_track = rtc.LocalAudioTrack.create_audio_track("medisync-ai-voice", self.audio_source)
            await self.room.local_participant.publish_track(self.local_track)

            with self.database.connect() as con:
                con.execute("UPDATE insuracall_sessions SET status='LIVEKIT_CONNECTED' WHERE id=?", (self.session_id,))

            if self.wait_for_caller_before_greeting and not self._caller_ready_event.is_set():
                try:
                    await asyncio.wait_for(self._caller_ready_event.wait(), timeout=4.0)
                    await asyncio.sleep(0.25)
                except asyncio.TimeoutError:
                    pass

            greeting = self.greeting_override or SPOKEN_GREETINGS.get(self.language, SPOKEN_GREETINGS["en"])
            await self._emit_data({"type": "transcript", "speaker": "assistant", "text": greeting, "language": self.language})
            self._start_playback(greeting, self.language)

            while not self._stop_event.is_set():
                now_m = time.monotonic()
                if (not self._caller_joined) and (now_m - self._started_at > self.abandoned_join_timeout_seconds):
                    await self._emit_data({"type": "call_ended_limit", "reason": "abandoned_no_caller"})
                    break
                if now_m - self._started_at > self.max_duration_seconds:
                    await self._emit_data({"type": "call_ended_limit", "reason": "max_duration_reached"})
                    break
                if now_m - self._last_activity > 300:  # 5m inactivity safeguard
                    await self._emit_data({"type": "call_ended_limit", "reason": "idle_timeout"})
                    break
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            with self.database.connect() as con:
                con.execute("UPDATE insuracall_sessions SET status='LIVEKIT_ERROR' WHERE id=?", (self.session_id,))
            await self._emit_data({"type": "error", "detail": str(exc)[:120]})
        finally:
            await self.stop()

    async def stop(self) -> None:
        if self._stop_event.is_set():
            return
        self._stop_event.set()
        await self.cancel_playback()
        for t in list(self._track_tasks):
            t.cancel()
        try:
            await self.room.disconnect()
        except Exception:
            pass
        with self.database.connect() as con:
            con.execute(
                "UPDATE insuracall_sessions SET status=CASE WHEN status='ENDED' THEN 'ENDED' ELSE 'DISCONNECTED' END, ended_at=COALESCE(NULLIF(ended_at,''), ?) WHERE id=?",
                (now_iso(), self.session_id),
            )
        clear_temp_call_context(self.session_id)
        if self.on_room_cleanup:
            try:
                maybe_coro = self.on_room_cleanup(self.room_name)
                if asyncio.iscoroutine(maybe_coro):
                    await maybe_coro
            except Exception:
                pass
        if self.on_close:
            try:
                self.on_close(self.session_id)
            except Exception:
                pass


def ensure_sip_room_session(
    *,
    database: Database,
    room_name: str,
    caller_phone: str = "",
    sip_call_id: str = "",
    language: str = "hi",
) -> str:
    """Create or reuse an isolated guest call session row for an inbound LiveKit SIP/Phone room."""
    import uuid
    from datetime import datetime, timedelta, timezone

    clean_room = (room_name or "").strip()[:120]
    with database.connect() as con:
        existing = con.execute(
            "SELECT id FROM insuracall_sessions WHERE provider_call_sid=? AND status NOT IN ('ENDED','DISCONNECTED') ORDER BY started_at DESC LIMIT 1",
            (clean_room,),
        ).fetchone()
        if existing:
            return str(existing["id"])

        sid = str(uuid.uuid4())
        ts = now_iso()
        exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        digits = "".join(c for c in (caller_phone or "") if c.isdigit())
        p_hash = hash_phone(caller_phone) if len(digits) >= 10 else ""
        con.execute(
            """
            INSERT INTO insuracall_sessions(
                id, provider_call_sid, provider_name, caller_phone_hash, is_guest, auth_verified,
                language, voice_gender, status, started_at, expires_at, consent_transcript, consent_recording, is_local_pipeline_test
            ) VALUES (?,?,?,?,1,0,?,'female','LIVEKIT_SIP_CONNECTED',?,?,0,0,0)
            """,
            (sid, clean_room or (sip_call_id or sid), "LIVEKIT_PHONE_SIP", p_hash, language if language in SUPPORTED_LANG_CODES else "hi", ts, exp_ts),
        )
    return sid


def create_livekit_agents_worker_entrypoint(
    database: Database,
    orchestrator: Any,
    settings: Settings,
    build_dashboard_fn: Callable[[dict], dict] | None = None,
    agent_name: str = "medisync-sip-agent",
):
    """Build a thread-safe `livekit-agents` AgentServer entrypoint for inbound SIP phone dispatch."""
    from livekit.agents import AgentServer, JobContext, JobExecutorType

    server = AgentServer(
        ws_url=settings.livekit_url or None,
        api_key=settings.livekit_api_key or None,
        api_secret=settings.livekit_api_secret or None,
        host="127.0.0.1",
        port=0,
        prometheus_port=None,
        job_executor_type=JobExecutorType.THREAD,
        num_idle_processes=0,
    )

    @server.rtc_session(agent_name=agent_name)
    async def medisync_rtc_session(ctx: JobContext):
        await ctx.connect()
        meta: dict[str, Any] = {}
        try:
            meta = json.loads(ctx.room.metadata or "{}") if ctx.room.metadata else {}
        except Exception:
            meta = {}

        caller_phone = ""
        sip_call_id = ""
        for rp in ctx.room.remote_participants.values():
            attrs = getattr(rp, "attributes", None) or {}
            if attrs.get("sip.phoneNumber"):
                caller_phone = str(attrs["sip.phoneNumber"])
            if attrs.get("sip.callID"):
                sip_call_id = str(attrs["sip.callID"])

        lang = str(meta.get("language") or "hi")
        session_id = str(meta.get("session_id") or "")
        if not session_id:
            session_id = ensure_sip_room_session(
                database=database,
                room_name=ctx.room.name,
                caller_phone=caller_phone,
                sip_call_id=sip_call_id,
                language=lang,
            )

        agent = LiveKitVoiceSessionAgent(
            session_id=session_id,
            room_name=ctx.room.name,
            livekit_url=settings.livekit_url,
            agent_token="",
            database=database,
            orchestrator=orchestrator,
            settings=settings,
            language=lang,
            build_dashboard_fn=build_dashboard_fn,
            wait_for_caller_before_greeting=True,
            greeting_override=(
                "Namaste, welcome to InsuraLife MEDISYNC AI. "
                "Aap Hindi, Marathi, Tamil ya English mein baat kar sakte hain. How can I help you today?"
            ),
            already_connected=True,
        )
        agent.room = ctx.room
        await agent.run()

    return server
