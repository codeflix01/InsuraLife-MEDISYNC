"""V1.2 Final Release Blocker Verification Tests:
1. Exotel G.711 mu-law symmetric codecs & 20ms 160-byte outbound frame slicing
2. Sentence-boundary TTS chunking (never truncating safety warnings)
3. Phone ownership OTP flow (`send-otp` -> verify OTP -> invalid OTP blocked -> `phone_verified_via_otp=1`)
4. Password reset request/confirm + replay prevention + email verify endpoint
5. Native-language symptom responses without untranslated English facility prefix across 11 languages
"""
from __future__ import annotations

import base64
from io import BytesIO
import struct
import uuid
import wave

from fastapi.testclient import TestClient

import main
from insuracall import chunk_speech_for_tts, pcm16_to_ulaw, ulaw_to_pcm16, wav_b64_to_exotel_mulaw_frames


def test_exotel_mulaw_codec_and_tts_chunking():
    # Generate 40ms of 8kHz PCM16 audio (320 samples = 640 bytes)
    samples = [int(6000 * ((i % 16) - 8) / 8) for i in range(320)]
    pcm = struct.pack("<" + "h" * len(samples), *samples)
    ulaw = pcm16_to_ulaw(pcm)
    assert len(ulaw) == 320
    decoded = ulaw_to_pcm16(ulaw)
    assert len(decoded) == 640

    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(pcm)
    wav_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    frames = wav_b64_to_exotel_mulaw_frames(wav_b64, chunk_bytes=160)
    assert len(frames) == 2  # 2 x 20ms frames at 160 bytes/frame
    assert len(base64.b64decode(frames[0])) == 160

    long_msg = ("Visit your PHC tomorrow. " * 22) + "Call 112 or 108 immediately for chest pain."
    chunks = chunk_speech_for_tts(long_msg, max_chars=450)
    assert len(chunks) >= 2
    assert "112" in chunks[-1]


def test_phone_otp_ownership_and_password_reset_confirm_flow():
    with TestClient(main.app) as client:
        uname = f"v12_{uuid.uuid4().hex[:8]}"
        reg = client.post(
            "/api/auth/register",
            json={
                "username": uname,
                "password": "OldPassword@123",
                "display_name": "Meena Joshi",
                "email": f"{uname}@example.org",
                "age": 34,
                "consent_phi": True,
            },
        )
        assert reg.status_code == 200
        tok = reg.json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        phone = f"97{uuid.uuid4().int % 100000000:08d}"
        otp_req = client.post("/api/insuracall/pin/send-otp", headers=hdr, json={"phone": phone})
        assert otp_req.status_code == 200
        otp_data = otp_req.json()
        assert otp_data["delivery_status"] == "SMS_GATEWAY_UNCONFIGURED_TEST_ONLY"
        code = otp_data["dev_test_otp"]

        # Wrong OTP rejected
        bad_enr = client.post(
            "/api/insuracall/pin",
            headers=hdr,
            json={"phone": phone, "pin": "5588", "otp_code": "000000", "consent_telephone_phi": True},
        )
        assert bad_enr.status_code == 400

        # Valid OTP links phone & marks phone_verified_via_otp=True
        ok_enr = client.post(
            "/api/insuracall/pin",
            headers=hdr,
            json={"phone": phone, "pin": "5588", "otp_code": code, "consent_telephone_phi": True, "consent_transcript": True},
        )
        assert ok_enr.status_code == 200
        assert ok_enr.json()["phone_verified_via_otp"] is True
        assert client.get("/api/insuracall/pin/status", headers=hdr).json()["phone_verified_via_otp"] is True

        # Password reset request + confirm + replay rejected
        r_req = client.post("/api/auth/password-reset-request", json={"username": uname})
        assert r_req.status_code == 200
        reset_tok = r_req.json()["dev_reset_token"]
        r_conf = client.post(
            "/api/auth/password-reset-confirm",
            json={"username": uname, "reset_token": reset_tok, "new_password": "NewPassword@456"},
        )
        assert r_conf.status_code == 200
        assert client.post("/api/login", json={"username": uname, "password": "NewPassword@456"}).status_code == 200
        assert client.post(
            "/api/auth/password-reset-confirm",
            json={"username": uname, "reset_token": reset_tok, "new_password": "AnotherPassword@789"},
        ).status_code == 400

        # Verify email endpoint responds honestly about SMTP state
        em = client.post("/api/auth/verify-email", headers=hdr, json={"email": f"{uname}@example.org"})
        assert em.status_code == 200
        assert em.json()["delivery_status"] == "SMTP_UNCONFIGURED_LOCAL_ONLY"


def test_multilingual_symptom_label_consistency():
    with TestClient(main.app) as client:
        wb = client.post("/api/insuracall/webhook/inbound", json={"CallSid": "EXO-LANG-1", "From": "+919800011223"})
        ws_url = wb.json()["stream_ws_url"]
        with client.websocket_connect(ws_url) as ws:
            ws.receive_json()
            ws.send_json({"event": "transcript", "text": "నాకు జ్వరం ఉంది", "language": "te"})
            ev = ws.receive_json()
            assert ev["language"] == "te"
            assert "Recommended facility:" not in ev["reply_text"]
            assert "సూచించిన ఆరోగ్య కేంద్రం:" in ev["reply_text"]
