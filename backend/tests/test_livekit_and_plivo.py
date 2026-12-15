"""Tests for LiveKit WebRTC token provisioning, voice agent safety/PCM helpers, and Plivo telephony adapter."""
from __future__ import annotations

import asyncio
import base64
from dataclasses import replace
from io import BytesIO
import struct
import sys
from pathlib import Path
import wave

import jwt
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import load_settings  # noqa: E402
from db import Database  # noqa: E402
from insuracall import get_insuracall_provider_status  # noqa: E402
from insuracall_routes import build_insuracall_router  # noqa: E402
from livekit_service import (  # noqa: E402
    create_session_control_token,
    get_livekit_status,
    mint_livekit_participant_token,
    start_livekit_call_session,
    stop_livekit_call_session,
    verify_session_control_token,
)
from livekit_voice_agent import LiveKitVoiceSessionAgent, decode_wav_b64_to_pcm24k_frames  # noqa: E402
from telephony_adapter import (  # noqa: E402
    build_plivo_stream_xml,
    evaluate_indian_pstn_providers,
    normalize_inbound_telephony_payload,
    verify_plivo_signature_v2,
    verify_plivo_signature_v3,
)


def _dummy_settings(**overrides):
    return replace(load_settings(), **overrides)


def test_livekit_status_unconfigured_honest():
    s = _dummy_settings(livekit_url="", livekit_api_key="", livekit_api_secret="")
    st = get_livekit_status(s)
    assert st["livekit_enabled"] is False
    assert st["transport"] == "BROWSER_SPEECH_FALLBACK"
    assert st["livekit_url"] == ""


def test_livekit_jwt_minting_excludes_api_secret():
    s = _dummy_settings(
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
    )
    tok = mint_livekit_participant_token(
        settings=s,
        room_name="medisync-room-1",
        identity="patient-42",
        display_name="Asha",
        metadata={"session_id": "sess-1", "language": "hi"},
        is_agent=False,
    )
    assert s.livekit_api_secret not in tok
    decoded = jwt.decode(tok, s.livekit_api_secret, algorithms=["HS256"])
    assert decoded["iss"] == s.livekit_api_key
    assert decoded["sub"] == "patient-42"
    assert decoded["video"]["room"] == "medisync-room-1"
    assert decoded["video"]["roomJoin"] is True


def test_livekit_session_guest_and_end_lifecycle(tmp_path):
    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_test.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
        jwt_secret="jwt-secret-for-test-only",
    )
    db = Database(s)

    async def _run():
        res = await start_livekit_call_session(
            database=db,
            orchestrator=None,
            settings=s,
            user_row=None,  # Guest caller allowed without phone PIN
            language="mr",
            spawn_agent=False,
        )
        assert res["transport"] == "LIVEKIT_WEBRTC"
        assert res["livekit_url"] == "wss://medisync-test.livekit.cloud"
        assert res["authenticated_caller"] is False
        assert verify_session_control_token(res["control_token"], res["session_id"], s.jwt_secret)
        assert not verify_session_control_token("tampered", res["session_id"], s.jwt_secret)

        # Guest caller cannot disclose PHI via voice agent turn without authentication
        agent = LiveKitVoiceSessionAgent(
            session_id=res["session_id"],
            room_name=res["room_name"],
            livekit_url=s.livekit_url,
            agent_token="unused",
            database=db,
            orchestrator=None,
            settings=s,
            language="en",
        )
        emitted: list[dict] = []

        async def _capture(payload: dict):
            emitted.append(payload)

        agent._emit_data = _capture  # type: ignore[method-assign]
        await agent.handle_user_utterance("I have severe chest pain and difficulty breathing", "en")
        replies = [m for m in emitted if m.get("type") == "transcript" and m.get("speaker") == "assistant"]
        assert replies, "Assistant emergency reply must be emitted"
        assert replies[-1]["emergency"] is True
        assert "112" in replies[-1]["text"]

        ended = await stop_livekit_call_session(db, res["session_id"])
        assert ended["status"] == "ENDED"

    asyncio.run(_run())


def test_decode_wav_b64_to_24k_livekit_frames():
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<" + "h" * 1600, *([1000] * 1600)))  # 100ms @ 16kHz
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    frames = decode_wav_b64_to_pcm24k_frames(b64)
    assert len(frames) == 5  # 100ms / 20ms
    assert all(len(f) == 960 for f in frames)  # 480 samples * 2 bytes @ 24kHz


def test_plivo_signature_and_stream_xml():
    import hashlib
    import hmac

    token = "plivo_test_auth_token"
    url = "https://medisync.example/api/insuracall/plivo/inbound"
    nonce = "nonce-9981"
    sig_v2 = base64.b64encode(hmac.new(token.encode(), f"{url}{nonce}".encode(), hashlib.sha256).digest()).decode()
    assert verify_plivo_signature_v2(url, nonce, sig_v2, token, mode="PRODUCTION") is True
    assert verify_plivo_signature_v2(url, nonce, "bad", token, mode="PRODUCTION") is False
    assert verify_plivo_signature_v3("POST", url, nonce, "", "", mode="PRODUCTION") is False

    norm = normalize_inbound_telephony_payload(b"CallUUID=plivo-123&From=%2B919800000001&To=%2B912200000002", provider="plivo")
    assert norm["provider"] == "plivo"
    assert norm["call_sid"] == "plivo-123"
    assert norm["caller_from"] == "+919800000001"

    xml = build_plivo_stream_xml("wss://medisync.example/api/insuracall/ws/s1?ws_token=abc&x=1")
    assert '<Stream streamTimeout="3600" bidirectional="true"' in xml
    assert "&amp;x=1</Stream>" in xml


def test_provider_status_and_pstn_evaluation_honest():
    s = _dummy_settings(
        livekit_url="wss://medisync.livekit.cloud",
        livekit_api_key="APIkeyTest",
        livekit_api_secret="SecretValue",
        speech_provider="sarvam",
        speech_api_key="sarvam_test_key",
        telephony_provider="",
        insuracall_phone_number="",
    )
    st = get_insuracall_provider_status(s)
    assert st["livekit_enabled"] is True
    assert st["internet_voice_transport"] == "LIVEKIT_WEBRTC"
    assert st["telephony_configured"] is False
    assert st["pstn_network_verified"] is False
    assert st["configured_phone_number"] == ""
    ev = evaluate_indian_pstn_providers(s)
    assert ev["internet_webrtc_decoupled"] is True
    assert any(p["provider"] == "Plivo" for p in ev["evaluation"])


def test_cors_allows_livekit_call_control_header():
    from fastapi.testclient import TestClient
    import main as app_main

    client = TestClient(app_main.app)
    resp = client.options(
        "/api/insuracall/livekit/session/test-session-1/text",
        headers={
            "Origin": "https://insuralife-medisync.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,x-call-control-token",
        },
    )
    # In local demo env without Vercel origin in CORS_ORIGINS, fallback to allowed localhost origin to verify allow_headers explicitly
    if resp.status_code != 200:
        resp = client.options(
            "/api/insuracall/livekit/session/test-session-1/text",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type,x-call-control-token",
            },
        )
    assert resp.status_code == 200
    allowed = resp.headers.get("access-control-allow-headers", "").lower()
    assert "x-call-control-token" in allowed
