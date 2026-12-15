"""Server-Side LiveKit Room Provisioning, Quota Protection, AccessToken Minting & Cleanup."""
from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import time
from typing import Any, Callable
import uuid

from livekit import api as livekit_api

from config import Settings
from db import Database, now_iso
from insuracall import SUPPORTED_LANG_CODES, clear_temp_call_context
from livekit_voice_agent import LiveKitVoiceSessionAgent


LIVEKIT_TOKEN_TTL_MINUTES = 15
MAX_LIVEKIT_SESSION_SECONDS = 600
MAX_CONCURRENT_LIVEKIT_SESSIONS = 3
GUEST_SESSIONS_PER_10M = 5
AUTH_SESSIONS_PER_10M = 12
RATE_WINDOW_SECONDS = 600.0

# Active embedded room agents keyed by session_id
_ACTIVE_LK_AGENTS: dict[str, LiveKitVoiceSessionAgent] = {}
_ACTIVE_LK_TASKS: dict[str, asyncio.Task] = {}
_LK_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


class LiveKitQuotaError(Exception):
    """Raised when concurrency or per-caller rate limits protect LiveKit/Gemini/Sarvam quotas."""


def reset_livekit_rate_limits_for_tests() -> None:
    _LK_RATE_BUCKETS.clear()


def is_livekit_configured(settings: Settings) -> bool:
    """Return True only when LiveKit server URL, API key, and secret are all present."""
    return bool(
        (settings.livekit_url or "").strip()
        and (settings.livekit_api_key or "").strip()
        and (settings.livekit_api_secret or "").strip()
    )


def get_livekit_status(settings: Settings) -> dict[str, Any]:
    """Return non-secret LiveKit capability & resource-guard summary."""
    configured = is_livekit_configured(settings)
    url = (settings.livekit_url or "").strip()
    return {
        "livekit_enabled": configured,
        "livekit_url": url if configured else "",
        "transport": "LIVEKIT_WEBRTC" if configured else "BROWSER_SPEECH_FALLBACK",
        "asr_streaming_mode": "BUFFERED_TURN_STREAMING_OVER_WEBRTC",
        "active_sessions": len(_ACTIVE_LK_AGENTS),
        "max_concurrent_sessions": MAX_CONCURRENT_LIVEKIT_SESSIONS,
        "token_ttl_minutes": LIVEKIT_TOKEN_TTL_MINUTES,
        "max_session_seconds": MAX_LIVEKIT_SESSION_SECONDS,
        "setup_required": [] if configured else [
            "Sign in at https://cloud.livekit.io/ (free Build tier) and create a project API key.",
            "Set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET in backend/Railway environment variables.",
        ],
    }


def _check_and_record_session_quota(user_row: dict[str, Any] | None, client_ip: str = "unknown") -> None:
    """Protect free-tier LiveKit, Gemini, and Sarvam quotas against guest abuse or abandoned-room exhaustion."""
    # Prune completed/done agent entries first so finished calls never block slots
    for sid, t in list(_ACTIVE_LK_TASKS.items()):
        if t.done():
            _ACTIVE_LK_TASKS.pop(sid, None)
            _ACTIVE_LK_AGENTS.pop(sid, None)

    if len(_ACTIVE_LK_AGENTS) >= MAX_CONCURRENT_LIVEKIT_SESSIONS:
        raise LiveKitQuotaError(
            "Voice calling is temporarily at safe capacity. Wait a moment, use text chat, or call 112 / 108 in an emergency."
        )

    now_m = time.monotonic()
    if user_row and user_row.get("id"):
        key = f"user:{user_row['id']}"
        limit = AUTH_SESSIONS_PER_10M
    else:
        key = f"guest:{(client_ip or 'unknown').strip()[:64]}"
        limit = GUEST_SESSIONS_PER_10M

    dq = _LK_RATE_BUCKETS[key]
    while dq and (now_m - dq[0]) > RATE_WINDOW_SECONDS:
        dq.popleft()
    if len(dq) >= limit:
        raise LiveKitQuotaError(
            "Too many voice call attempts in a short window. Please pause a few minutes, use text fallback, or dial 112 for emergencies."
        )
    dq.append(now_m)


def mint_livekit_participant_token(
    *,
    settings: Settings,
    room_name: str,
    identity: str,
    display_name: str,
    metadata: dict[str, Any] | None = None,
    is_agent: bool = False,
    ttl_minutes: int = LIVEKIT_TOKEN_TTL_MINUTES,
) -> str:
    """Mint a short-lived signed LiveKit AccessToken on the server; secret never leaves backend."""
    if not is_livekit_configured(settings):
        raise ValueError("LiveKit credentials are not configured on the server.")
    grants = livekit_api.VideoGrants(
        room_join=True,
        room=room_name,
        can_publish=True,
        can_subscribe=True,
        can_publish_data=True,
        agent=True if is_agent else None,
    )
    token_builder = (
        livekit_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(display_name)
        .with_ttl(timedelta(minutes=ttl_minutes))
        .with_grants(grants)
    )
    if metadata is not None:
        token_builder = token_builder.with_metadata(json.dumps(metadata, ensure_ascii=False))
    return token_builder.to_jwt()


def create_session_control_token(session_id: str, secret: str, ttl_minutes: int = 20) -> str:
    """HMAC-signed control token allowing the caller browser (including guest mode) to manage only its own call."""
    exp = int((datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).timestamp())
    msg = f"{session_id}:{exp}"
    sig = hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_session_control_token(token: str, session_id: str, secret: str) -> bool:
    if not token or "." not in token:
        return False
    try:
        exp_str, sig = token.split(".", 1)
        if int(exp_str) < int(datetime.now(timezone.utc).timestamp()):
            return False
        expected = hmac.new(secret.encode("utf-8"), f"{session_id}:{exp_str}".encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig.strip())
    except Exception:
        return False


def _cleanup_agent_entry(session_id: str) -> None:
    _ACTIVE_LK_AGENTS.pop(session_id, None)
    _ACTIVE_LK_TASKS.pop(session_id, None)


async def _delete_livekit_cloud_room(settings: Settings, room_name: str) -> None:
    """Best-effort LiveKit room deletion so ended or abandoned sessions never linger."""
    if not room_name or not is_livekit_configured(settings):
        return
    try:
        async with livekit_api.LiveKitAPI(
            settings.livekit_url,
            settings.livekit_api_key,
            settings.livekit_api_secret,
        ) as lk_client:
            await asyncio.wait_for(
                lk_client.room.delete_room(livekit_api.DeleteRoomRequest(room=room_name)),
                timeout=4.0,
            )
    except Exception:
        pass


async def start_livekit_call_session(
    *,
    database: Database,
    orchestrator: Any,
    settings: Settings,
    user_row: dict[str, Any] | None,
    language: str = "hi",
    voice_gender: str = "female",
    consent_transcript: bool = False,
    build_dashboard_fn: Callable[[dict], dict] | None = None,
    spawn_agent: bool = True,
    client_ip: str = "unknown",
) -> dict[str, Any]:
    """Provision a short-lived LiveKit WebRTC voice room, mint JWTs, and launch the AI voice agent."""
    if not is_livekit_configured(settings):
        raise ValueError("LiveKit Cloud credentials (LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET) are not configured.")

    _check_and_record_session_quota(user_row, client_ip=client_ip)

    lang = language if language in SUPPORTED_LANG_CODES else "hi"
    v_gender = "male" if voice_gender == "male" else "female"
    session_id = str(uuid.uuid4())
    room_name = f"medisync-{session_id[:12]}"
    ts = now_iso()
    exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=LIVEKIT_TOKEN_TTL_MINUTES)).isoformat()
    uid = user_row["id"] if user_row else None
    is_guest = 0 if uid else 1
    auth_verified = 1 if uid else 0
    caller_identity = f"patient-{uid}" if uid else f"guest-{session_id[:8]}"
    caller_name = (user_row.get("display_name") or "Patient") if user_row else "Guest Caller"

    with database.connect() as con:
        con.execute(
            """
            INSERT INTO insuracall_sessions(
                id, provider_call_sid, provider_name, caller_phone_hash, user_id,
                is_guest, auth_verified, language, voice_gender, status, started_at, expires_at,
                consent_transcript, consent_recording, is_local_pipeline_test
            ) VALUES (?,?,?,?,?,?,?,?,?,'LIVEKIT_CONNECTING',?,?,?,?,0)
            """,
            (
                session_id, room_name, "LIVEKIT_WEBRTC", "", uid,
                is_guest, auth_verified, lang, v_gender, ts, exp_ts,
                1 if consent_transcript else 0, 0,
            ),
        )
        if uid:
            database.append_audit(con, uid, "INSURACALL_LIVEKIT_SESSION_CREATED", {"session_id": session_id, "room": room_name, "language": lang})

    caller_jwt = mint_livekit_participant_token(
        settings=settings,
        room_name=room_name,
        identity=caller_identity,
        display_name=caller_name,
        metadata={"session_id": session_id, "language": lang, "role": "caller"},
        is_agent=False,
        ttl_minutes=LIVEKIT_TOKEN_TTL_MINUTES,
    )
    agent_jwt = mint_livekit_participant_token(
        settings=settings,
        room_name=room_name,
        identity=f"medisync-ai-{session_id[:8]}",
        display_name="InsuraLife MEDISYNC AI",
        metadata={"session_id": session_id, "language": lang, "role": "ai_agent"},
        is_agent=True,
        ttl_minutes=LIVEKIT_TOKEN_TTL_MINUTES,
    )
    control_token = create_session_control_token(session_id, settings.jwt_secret, ttl_minutes=20)

    if spawn_agent:
        agent = LiveKitVoiceSessionAgent(
            session_id=session_id,
            room_name=room_name,
            livekit_url=settings.livekit_url,
            agent_token=agent_jwt,
            database=database,
            orchestrator=orchestrator,
            settings=settings,
            language=lang,
            voice_gender=v_gender,
            build_dashboard_fn=build_dashboard_fn,
            on_close=_cleanup_agent_entry,
            max_duration_seconds=MAX_LIVEKIT_SESSION_SECONDS,
            on_room_cleanup=lambda rn: _delete_livekit_cloud_room(settings, rn),
        )
        _ACTIVE_LK_AGENTS[session_id] = agent
        _ACTIVE_LK_TASKS[session_id] = asyncio.create_task(agent.run())

    return {
        "session_id": session_id,
        "room_name": room_name,
        "livekit_url": settings.livekit_url,
        "token": caller_jwt,
        "participant_identity": caller_identity,
        "control_token": control_token,
        "language": lang,
        "transport": "LIVEKIT_WEBRTC",
        "asr_streaming_mode": "BUFFERED_TURN_STREAMING_OVER_WEBRTC",
        "max_session_seconds": MAX_LIVEKIT_SESSION_SECONDS,
        "authenticated_caller": bool(uid),
        "expires_at": exp_ts,
    }


async def stop_livekit_call_session(database: Database, session_id: str, settings: Settings | None = None) -> dict[str, Any]:
    """Terminate an active LiveKit room agent, delete cloud room, and persist ENDED summary."""
    agent = _ACTIVE_LK_AGENTS.pop(session_id, None)
    task = _ACTIVE_LK_TASKS.pop(session_id, None)
    room_name = agent.room_name if agent is not None else ""
    if agent is not None:
        await agent.stop()
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass

    ts = now_iso()
    summary = "LiveKit voice call ended."
    with database.connect() as con:
        sess = con.execute("SELECT * FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
        if sess:
            if not room_name:
                room_name = sess["provider_call_sid"] or ""
            turns = con.execute("SELECT speaker, text FROM insuracall_turns WHERE session_id=? ORDER BY turn_index ASC", (session_id,)).fetchall()
            if sess["consent_transcript"] and turns:
                summary = f"{len(turns)} turn(s) completed. Last reply: {turns[-1]['text'][:140]}"
            else:
                summary = f"{len(turns)} turn(s) completed (transcript not retained per privacy setting)."
            con.execute("UPDATE insuracall_sessions SET status='ENDED', ended_at=?, summary=? WHERE id=?", (ts, summary, session_id))
    if settings and room_name:
        await _delete_livekit_cloud_room(settings, room_name)
    clear_temp_call_context(session_id)
    return {"ok": True, "session_id": session_id, "status": "ENDED", "summary": summary}


def get_active_livekit_agent(session_id: str) -> LiveKitVoiceSessionAgent | None:
    return _ACTIVE_LK_AGENTS.get(session_id)
