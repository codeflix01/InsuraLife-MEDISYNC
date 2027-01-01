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
    assert any("Plivo" in p["provider"] for p in ev["evaluation"])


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


def test_livekit_guest_rate_limit_and_short_ttl(tmp_path):
    from livekit_service import (
        GUEST_SESSIONS_PER_10M,
        LIVEKIT_TOKEN_TTL_MINUTES,
        LiveKitQuotaError,
        reset_livekit_rate_limits_for_tests,
    )

    reset_livekit_rate_limits_for_tests()
    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_quota.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
        jwt_secret="jwt-secret-for-test-only",
    )
    db = Database(s)
    assert LIVEKIT_TOKEN_TTL_MINUTES == 15

    async def _run():
        created = []
        for _ in range(GUEST_SESSIONS_PER_10M):
            out = await start_livekit_call_session(
                database=db,
                orchestrator=None,
                settings=s,
                user_row=None,
                language="hi",
                spawn_agent=False,
                client_ip="198.51.100.42",
            )
            created.append(out)
        with pytest.raises(LiveKitQuotaError):
            await start_livekit_call_session(
                database=db,
                orchestrator=None,
                settings=s,
                user_row=None,
                language="hi",
                spawn_agent=False,
                client_ip="198.51.100.42",
            )
        for item in created:
            await stop_livekit_call_session(db, item["session_id"])

    asyncio.run(_run())


def test_duplicate_utterance_and_emergency_during_llm_outage(tmp_path, monkeypatch):
    from insuracall import process_insuracall_turn
    from response_validator import invoke_configured_llm

    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_dedup.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
        jwt_secret="jwt-secret-for-test-only",
    )
    db = Database(s)

    # Simulate LLM outage cleanly — emergency screening must still trigger 112/108
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")

    async def _run():
        sess = await start_livekit_call_session(
            database=db, orchestrator=None, settings=s, user_row=None, language="en", spawn_agent=False, client_ip="198.51.100.99"
        )
        agent = LiveKitVoiceSessionAgent(
            session_id=sess["session_id"],
            room_name=sess["room_name"],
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
        await agent.handle_user_utterance("severe chest pain and unconscious", "en")
        # Immediate duplicate within 1.5s must be ignored cleanly
        await agent.handle_user_utterance("severe chest pain and unconscious", "en")

        user_msgs = [m for m in emitted if m.get("type") == "transcript" and m.get("speaker") == "user"]
        bot_msgs = [m for m in emitted if m.get("type") == "transcript" and m.get("speaker") == "assistant"]
        assert len(user_msgs) == 1
        assert len(bot_msgs) == 1
        assert bot_msgs[0]["emergency"] is True
        assert "112" in bot_msgs[0]["text"]

        # Unauthenticated session attempting private records must be blocked cleanly
        phi_attempt = process_insuracall_turn(
            database=db,
            orchestrator=None,
            session_id=sess["session_id"],
            caller_text="read my medical report and passport",
            requested_language="en",
        )
        assert phi_attempt["intent"] == "AUTH_REQUIRED_FOR_PHI"

        # Cache bypass check: allow_cache=False never writes to global LLM cache
        _txt, method, _mdl, _live = invoke_configured_llm(
            system_prompt="s", user_prompt="private-patient-unique-test-991", allow_cache=False
        )
        assert "cached" not in method
        await stop_livekit_call_session(db, sess["session_id"])

    asyncio.run(_run())


def test_cross_user_isolation_in_livekit_conversations(tmp_path):
    from db import hash_password, now_iso
    from insuracall import get_temp_call_context, process_insuracall_turn

    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_iso.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
        jwt_secret="jwt-secret-for-test-only",
    )
    db = Database(s)
    with db.connect() as con:
        con.execute(
            "INSERT INTO users(id, username, passhash, role, display_name, created_at) VALUES (?,?,?,?,?,?)",
            (101, "alice_lk", hash_password("AlicePass#123"), "customer", "Alice", now_iso()),
        )
        con.execute(
            "INSERT INTO users(id, username, passhash, role, display_name, created_at) VALUES (?,?,?,?,?,?)",
            (202, "bob_lk", hash_password("BobPass#123"), "customer", "Bob", now_iso()),
        )

    async def _run():
        s1 = await start_livekit_call_session(
            database=db, orchestrator=None, settings=s, user_row={"id": 101, "display_name": "Alice"}, language="en", spawn_agent=False
        )
        s2 = await start_livekit_call_session(
            database=db, orchestrator=None, settings=s, user_row={"id": 202, "display_name": "Bob"}, language="hi", spawn_agent=False
        )
        process_insuracall_turn(
            database=db,
            orchestrator=None,
            session_id=s1["session_id"],
            caller_text="I have mild fever",
            requested_language="en",
        )
        ctx2 = get_temp_call_context(s2["session_id"])
        assert ctx2 == []
        # Cross-session control tokens must NOT cross-authorize
        assert not verify_session_control_token(s1["control_token"], s2["session_id"], s.jwt_secret)
        await stop_livekit_call_session(db, s1["session_id"])
        await stop_livekit_call_session(db, s2["session_id"])

    asyncio.run(_run())


def test_livekit_sip_dispatch_and_international_disclosure():
    from livekit_service import (
        LIVEKIT_SIP_AGENT_NAME,
        LIVEKIT_SIP_DISPATCH_RULE_NAME,
        LIVEKIT_SIP_ROOM_PREFIX,
        build_livekit_sip_dispatch_request,
    )

    req = build_livekit_sip_dispatch_request()
    assert req.name == LIVEKIT_SIP_DISPATCH_RULE_NAME
    assert req.rule.dispatch_rule_individual.room_prefix == LIVEKIT_SIP_ROOM_PREFIX
    assert req.room_config.agents[0].agent_name == LIVEKIT_SIP_AGENT_NAME

    s = _dummy_settings(
        livekit_url="wss://insuralife-medisync-2pc42z85.livekit.cloud",
        livekit_api_key="APIkeyTest",
        livekit_api_secret="SecretValueMustBeLongEnough123456",
        speech_provider="sarvam",
        speech_api_key="sarvam_test",
        telephony_provider="livekit_phone",
        insuracall_phone_number="+12402127053",
        telephony_zero_spend_fail_closed=False,
    )
    st = get_insuracall_provider_status(s)
    assert st["telephony_configured"] is True
    assert st["configured_phone_number"] == "+12402127053"
    assert st["is_us_international_number"] is True
    assert "international" in st["international_calling_disclosure"].lower()
    assert st["livekit_sip_agent_name"] == LIVEKIT_SIP_AGENT_NAME


def test_livekit_sip_worker_entrypoint_and_session(tmp_path):
    from livekit_voice_agent import create_livekit_agents_worker_entrypoint, ensure_sip_room_session

    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "sip_worker.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
    )
    db = Database(s)
    sid1 = ensure_sip_room_session(
        database=db,
        room_name="call-medisync-sip-01",
        caller_phone="+919800000123",
        sip_call_id="SCL_test_01",
        language="hi",
    )
    # Reusing the same active SIP room returns the same session_id without duplicating rows
    sid2 = ensure_sip_room_session(
        database=db,
        room_name="call-medisync-sip-01",
        caller_phone="+919800000123",
        sip_call_id="SCL_test_01",
        language="hi",
    )
    assert sid1 == sid2
    server = create_livekit_agents_worker_entrypoint(db, None, s)
    assert server is not None


def test_livekit_webhook_rejects_bad_signature(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_wh.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
    )
    db = Database(s)
    app = FastAPI()
    app.include_router(build_insuracall_router(db, None, s, lambda: {}, lambda _u: {}))
    client = TestClient(app)
    r = client.post(
        "/api/insuracall/livekit/webhook",
        content=b'{"event":"room_started","room":{"name":"call-medisync-1"}}',
        headers={"Authorization": "Bearer invalid.jwt.sig"},
    )
    assert r.status_code == 401


def test_livekit_agent_auto_language_switch_and_med_safety_routing(tmp_path):
    s = _dummy_settings(
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_lang.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
        jwt_secret="jwt-secret-for-test-only",
    )
    db = Database(s)

    async def _run():
        sess = await start_livekit_call_session(
            database=db, orchestrator=None, settings=s, user_row=None, language="en", spawn_agent=False
        )
        agent = LiveKitVoiceSessionAgent(
            session_id=sess["session_id"],
            room_name=sess["room_name"],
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
        # Spoken Marathi switch even though session started in English
        await agent.handle_user_utterance("मला खूप ताप आहे आणि मला थोडी माहिती पाहिजे", "en")
        assert agent.language == "mr"
        assert any(m.get("type") == "language_updated" and m.get("language") == "mr" for m in emitted)

        # Medication safety question mentioning pain/fever must route through RAG safety pipeline, not plain symptom card
        await agent.handle_user_utterance("Can a 5 year old child with dengue fever take aspirin tablet for pain?", "en")
        bot_replies = [m for m in emitted if m.get("type") == "transcript" and m.get("speaker") == "assistant"]
        assert "SYMPTOM_ASSESSMENT" not in (bot_replies[-1].get("intent") or "")
        await stop_livekit_call_session(db, sess["session_id"])

    asyncio.run(_run())


def test_livekit_authenticated_bearer_session_ownership(monkeypatch):
    import uuid
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import main as app_main

    lk_settings = replace(
        app_main.SETTINGS,
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest123",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
    )
    monkeypatch.setattr(LiveKitVoiceSessionAgent, "run", lambda self: asyncio.sleep(0))
    monkeypatch.setattr("livekit_service._delete_livekit_cloud_room", lambda *a, **kw: asyncio.sleep(0))

    lk_app = FastAPI()
    lk_app.include_router(
        build_insuracall_router(app_main.DATABASE, None, lk_settings, app_main.user_from_token, lambda _u: {})
    )
    auth_client = TestClient(app_main.app)
    lk_client = TestClient(lk_app)

    u1 = f"lk_owner_{uuid.uuid4().hex[:8]}"
    u2 = f"lk_other_{uuid.uuid4().hex[:8]}"
    p = "LkOwnerPass!123"
    r1 = auth_client.post("/api/auth/register", json={"username": u1, "password": p, "display_name": "LK Owner", "consent_phi": True})
    r2 = auth_client.post("/api/auth/register", json={"username": u2, "password": p, "display_name": "LK Other", "consent_phi": True})
    assert r1.status_code == 200 and r2.status_code == 200
    hdr1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    hdr2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    try:
        r_sess = lk_client.post("/api/insuracall/livekit/session", json={"language": "hi", "consent_transcript": True}, headers=hdr1)
        assert r_sess.status_code == 200, r_sess.text
        sess_data = r_sess.json()
        sid = sess_data["session_id"]
        assert sess_data["authenticated_caller"] is True

        # Cross-account access using second user's Bearer token must fail closed with 403
        assert lk_client.get(f"/api/insuracall/livekit/session/{sid}/metrics", headers=hdr2).status_code == 403
        assert lk_client.post(f"/api/insuracall/livekit/session/{sid}/end", headers=hdr2).status_code == 403

        # Owning user's Bearer token cleanly authorizes language switch, metrics, and session end
        assert lk_client.post(f"/api/insuracall/livekit/session/{sid}/language", json={"language": "mr"}, headers=hdr1).status_code == 200
        assert lk_client.get(f"/api/insuracall/livekit/session/{sid}/metrics", headers=hdr1).status_code == 200
        assert lk_client.post(f"/api/insuracall/livekit/session/{sid}/end", headers=hdr1).status_code == 200
    finally:
        auth_client.post("/api/auth/delete-account", json={"confirm_text": "DELETE", "password": p}, headers=hdr1)
        auth_client.post("/api/auth/delete-account", json={"confirm_text": "DELETE", "password": p}, headers=hdr2)
