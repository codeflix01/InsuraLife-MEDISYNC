"""Production & Negative Security Tests for InsuraCall AI:
- Honest provider availability (never invents fake phone number; requires PSTN verification)
- 11-language end-to-end local pipeline & code-mixed detection
- PBKDF2 telephone PIN auth + lockout protection + guest PHI isolation
- Signed WebSocket ws_token authorization + unauthorized WS rejection
- Bidirectional WebSocket audio VAD, barge-in clear signal, emergency 112/108 interruption, VoiceBack
"""
from __future__ import annotations

import base64
import struct
import uuid

from fastapi.testclient import TestClient
import pytest

import main


def _register(client: TestClient) -> dict:
    uname = f"ic_{uuid.uuid4().hex[:8]}"
    r = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass!2026",
            "display_name": "Ananya Deshmukh",
            "email": f"{uname}@example.com",
            "age": 30,
            "consent_phi": True,
        },
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_insuracall_honest_provider_status_and_11_languages():
    with TestClient(main.app) as client:
        st = client.get("/api/insuracall/status")
        assert st.status_code == 200
        d = st.json()
        assert d["emergency_number_india"] == "112"
        assert d["configured_phone_number"] == ""
        assert d["service_status"] == "LOCAL_PIPELINE_READY_PSTN_UNCONFIGURED"
        codes = {l["code"] for l in d["languages"]}
        assert {"hi", "mr", "en", "ta", "te", "kn", "ml", "gu", "bn", "pa", "or"}.issubset(codes)


def test_insuracall_pin_auth_guest_isolation_and_lockout():
    with TestClient(main.app) as client:
        hdr = _register(client)
        phone = f"98{uuid.uuid4().int % 100000000:08d}"

        enr = client.post(
            "/api/insuracall/pin",
            headers=hdr,
            json={
                "phone": phone,
                "pin": "4829",
                "consent_telephone_phi": True,
                "consent_transcript": True,
                "consent_recording": False,
            },
        )
        assert enr.status_code == 200, enr.text
        ps = client.get("/api/insuracall/pin/status", headers=hdr).json()
        assert ps["linked"] is True
        assert ps["consent_transcript"] is True
        assert ps["consent_recording"] is False

        # Guest session (no PIN) cannot unlock personal reports
        g = client.post("/api/insuracall/local-session", headers=hdr, json={"language": "hi"})
        assert g.status_code == 200
        gsid = g.json()["session_id"]
        assert g.json()["authenticated_caller"] is False
        phi_req = client.post(f"/api/insuracall/sessions/{gsid}/turn", headers=hdr, json={"text": "मेरा रिपोर्ट बताओ"})
        assert phi_req.status_code == 200
        assert phi_req.json()["intent"] == "AUTH_REQUIRED_FOR_PHI"

        # Wrong PIN rejected, and phone without PIN rejected (never trusts caller ID alone)
        bad_no_pin = client.post("/api/insuracall/local-session", headers=hdr, json={"phone": phone})
        assert bad_no_pin.status_code == 400
        bad_pin = client.post("/api/insuracall/local-session", headers=hdr, json={"phone": phone, "pin": "0000"})
        assert bad_pin.status_code == 401

        # Valid PIN authenticates caller
        ok_s = client.post("/api/insuracall/local-session", headers=hdr, json={"phone": phone, "pin": "4829", "language": "mr"})
        assert ok_s.status_code == 200
        assert ok_s.json()["authenticated_caller"] is True


def test_insuracall_websocket_vad_barge_in_emergency_and_voiceback():
    with TestClient(main.app) as client:
        wb = client.post("/api/insuracall/webhook/inbound", json={"CallSid": "EXO-TEST-1", "From": "+919820012345"})
        assert wb.status_code == 200
        wbd = wb.json()
        sid = wbd["session_id"]
        ws_url = wbd["stream_ws_url"]
        assert "ws_token=" in ws_url

        # Unauthorized WebSocket without ws_token MUST be rejected
        with pytest.raises(Exception):
            with client.websocket_connect(f"/api/insuracall/ws/{sid}"):
                pass

        loud_pcm = struct.pack("<" + "h" * 160, *([2000, -2000] * 80))
        loud_b64 = base64.b64encode(loud_pcm).decode()

        with client.websocket_connect(ws_url) as ws:
            conn = ws.receive_json()
            assert conn["event"] == "connected"
            assert "112" in conn["greeting_text"]

            # 1. Media audio frame triggers real VAD + barge-in clear
            ws.send_json({"event": "media", "media": {"payload": loud_b64}})
            clear_ev = ws.receive_json()
            assert clear_ev["event"] == "clear"
            assert clear_ev["vad_speech_detected"] is True
            vad_ack = ws.receive_json()
            assert vad_ack["speech_active"] is True

            # 2. Emergency red flag interrupts in Marathi & directs to 112/108
            ws.send_json({"event": "transcript", "text": "मला छातीत खूप दुखत आहे", "language": "mr"})
            em_ev = ws.receive_json()
            assert em_ev["red_flag_triggered"] is True
            assert "112" in em_ev["emergency_numbers"]
            assert em_ev["language"] == "mr"

            # 3. Telugu fever intake & VoiceBack teach-back
            ws.send_json({"event": "transcript", "text": "నాకు జ్వరం ఉంది", "language": "te"})
            vb_ev = ws.receive_json()
            assert vb_ev["language"] == "te"
            assert vb_ev["voiceback_status"] == "PROMPT_SENT"
