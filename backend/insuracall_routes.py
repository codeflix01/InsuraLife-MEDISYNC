"""FastAPI REST & Hardened Bidirectional Audio WebSocket Router for InsuraCall AI."""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
import time
from typing import Any
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from db import hash_password, now_iso
from livekit_service import (
    LiveKitQuotaError,
    ensure_livekit_sip_dispatch_rule,
    get_active_livekit_agent,
    get_livekit_status,
    handle_livekit_webhook_event,
    is_livekit_configured,
    start_livekit_call_session,
    stop_livekit_call_session,
    verify_session_control_token,
)
from telephony_adapter import (
    build_livekit_sip_bridge_spec,
    build_plivo_stream_xml,
    build_twilio_stream_twiml,
    evaluate_indian_pstn_providers,
    normalize_inbound_telephony_payload,
    verify_plivo_signature_v2,
    verify_plivo_signature_v3,
    verify_twilio_signature,
)
from insuracall import (
    SPOKEN_GREETINGS,
    call_sarvam_stt_async,
    call_sarvam_tts_async,
    check_and_record_webhook_nonce,
    clear_temp_call_context,
    create_ws_audio_token,
    enforce_pstn_free_credit_guard,
    get_insuracall_provider_status,
    hash_phone,
    issue_phone_otp,
    normalize_phone_e164,
    pcm_rms_energy,
    probe_provider_reachability,
    process_insuracall_turn,
    ulaw_to_pcm16,
    verify_caller_pin,
    verify_phone_otp,
    verify_telephony_webhook_signature,
    verify_ws_audio_token,
    wav_b64_to_exotel_mulaw_frames,
)


class PhoneOtpSendBody(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class PinEnrollBody(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    pin: str = Field(min_length=4, max_length=6, pattern=r"^\d{4,6}$")
    otp_code: str = Field(default="", max_length=8)
    consent_telephone_phi: bool = True
    consent_transcript: bool = False
    consent_recording: bool = False


class StartCallTestBody(BaseModel):
    language: str = Field(default="hi", max_length=10)
    voice_gender: str = Field(default="female", pattern=r"^(female|male)$")
    phone: str = Field(default="", max_length=20)
    pin: str = Field(default="", max_length=6)
    consent_transcript: bool = False


class CallTurnBody(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    language: str | None = Field(default=None, max_length=10)


class VerifyCallerPinBody(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    pin: str = Field(min_length=4, max_length=6, pattern=r"^\d{4,6}$")


class VoiceTtsBody(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    language: str = Field(default="hi", max_length=10)
    voice_gender: str = Field(default="female", pattern=r"^(female|male)$")


class LiveKitSessionStartBody(BaseModel):
    language: str = Field(default="hi", max_length=10)
    voice_gender: str = Field(default="female", pattern=r"^(female|male)$")
    consent_transcript: bool = False


class LiveKitLanguageBody(BaseModel):
    language: str = Field(min_length=2, max_length=10)


def build_insuracall_router(database, orchestrator, settings, user_from_token, build_dashboard_fn) -> APIRouter:
    router = APIRouter()

    @router.get("/api/insuracall/status")
    def insuracall_status():
        return get_insuracall_provider_status(settings, database=database)

    @router.get("/api/insuracall/telephony/budget-status")
    def telephony_zero_spend_budget_status():
        return {
            "zero_expenditure_policy": True,
            "telephony_provider": settings.telephony_provider or "NONE",
            "livekit_webrtc_active": is_livekit_configured(settings),
            **enforce_pstn_free_credit_guard(database, settings),
        }

    @router.post("/api/insuracall/tts")
    async def insuracall_web_tts(body: VoiceTtsBody, user: dict = Depends(user_from_token)):
        audio_b64, st = await call_sarvam_tts_async(body.text, body.language, body.voice_gender, settings)
        if not audio_b64:
            return {"available": False, "status": st}
        return {"available": True, "status": st, "content_type": "audio/wav", "audio_b64": audio_b64}

    @router.post("/api/insuracall/probe")
    async def insuracall_probe(user: dict = Depends(user_from_token)):
        if user["role"] not in ("asha", "doctor", "insurer"):
            raise HTTPException(403, "Provider reachability probe restricted to clinical/ops roles.")
        return await probe_provider_reachability(settings)

    @router.post("/api/insuracall/pin/send-otp")
    async def send_phone_ownership_otp(body: PhoneOtpSendBody, user: dict = Depends(user_from_token)):
        try:
            return await issue_phone_otp(database, user["id"], body.phone, settings)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/api/insuracall/pin")
    def enroll_telephone_pin(body: PinEnrollBody, user: dict = Depends(user_from_token)):
        if not body.consent_telephone_phi:
            raise HTTPException(400, "Explicit consent is required to link your phone for InsuraCall AI.")
        try:
            norm_phone = normalize_phone_e164(body.phone)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        otp_verified = False
        if body.otp_code.strip():
            ok_otp, reason_otp = verify_phone_otp(database, user["id"], norm_phone, body.otp_code)
            if not ok_otp:
                raise HTTPException(400, f"Phone OTP verification failed ({reason_otp})")
            otp_verified = True
        elif settings.mode == "PRODUCTION":
            raise HTTPException(400, "OTP phone ownership verification is required in PRODUCTION mode.")

        ts = now_iso()
        with database.connect() as con:
            existing = con.execute("SELECT user_id FROM caller_phone_pins WHERE phone_e164=? AND user_id != ?", (norm_phone, user["id"])).fetchone()
            if existing:
                raise HTTPException(409, "This phone number is already linked to another account.")
            con.execute(
                """
                INSERT INTO caller_phone_pins(
                    user_id, phone_e164, pin_hash, failed_attempts, locked_until,
                    consent_telephone_phi, consent_transcript, consent_recording, phone_verified_via_otp, verified_at, updated_at
                ) VALUES (?,?,?,0,'',1,?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    phone_e164=excluded.phone_e164,
                    pin_hash=excluded.pin_hash,
                    failed_attempts=0,
                    locked_until='',
                    consent_telephone_phi=1,
                    consent_transcript=excluded.consent_transcript,
                    consent_recording=excluded.consent_recording,
                    phone_verified_via_otp=excluded.phone_verified_via_otp,
                    updated_at=excluded.updated_at
                """,
                (
                    user["id"],
                    norm_phone,
                    hash_password(body.pin),
                    1 if body.consent_transcript else 0,
                    1 if body.consent_recording else 0,
                    1 if otp_verified else 0,
                    ts,
                    ts,
                ),
            )
            database.append_audit(
                con,
                user["id"],
                "INSURACALL_PIN_ENROLLED",
                {
                    "phone_hash": hash_phone(norm_phone),
                    "phone_verified_via_otp": otp_verified,
                    "consent_transcript": body.consent_transcript,
                    "consent_recording": body.consent_recording,
                },
            )
        return {
            "ok": True,
            "masked_phone": norm_phone[:4] + "****" + norm_phone[-4:],
            "phone_verified_via_otp": otp_verified,
            "consent_transcript": body.consent_transcript,
            "consent_recording": body.consent_recording,
            "notice": (
                "Phone ownership OTP verified & telephone PIN saved securely."
                if otp_verified
                else "Telephone PIN saved in non-production mode (OTP phone ownership verification pending)."
            ),
        }

    @router.get("/api/insuracall/pin/status")
    def get_pin_status(user: dict = Depends(user_from_token)):
        with database.connect() as con:
            row = con.execute(
                "SELECT phone_e164, consent_telephone_phi, consent_transcript, consent_recording, phone_verified_via_otp, updated_at FROM caller_phone_pins WHERE user_id=?",
                (user["id"],),
            ).fetchone()
        if not row:
            return {"linked": False}
        p = row["phone_e164"]
        return {
            "linked": True,
            "masked_phone": p[:4] + "****" + p[-4:],
            "phone_verified_via_otp": bool(row["phone_verified_via_otp"] if "phone_verified_via_otp" in row.keys() else 0),
            "consent_telephone_phi": bool(row["consent_telephone_phi"]),
            "consent_transcript": bool(row["consent_transcript"]),
            "consent_recording": bool(row["consent_recording"]),
            "updated_at": row["updated_at"],
        }

    @router.post("/api/insuracall/webhook/inbound")
    async def inbound_telephony_webhook(
        request: Request,
        x_exotel_signature: str = Header(default="", alias="X-Exotel-Signature"),
        x_exotel_timestamp: str = Header(default="", alias="X-Exotel-Timestamp"),
    ):
        """Inbound telephony webhook (Exotel AgentStream JSON/form) with fail-closed HMAC + replay guard."""
        raw = await request.body()
        if not verify_telephony_webhook_signature(raw, x_exotel_signature, settings.telephony_api_secret, mode=settings.mode):
            raise HTTPException(401, "Unauthorized or missing telephony webhook signature")

        # Parse JSON or form-encoded Exotel payload
        payload: dict[str, Any] = {}
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            try:
                from urllib.parse import parse_qs
                parsed = parse_qs(raw.decode("utf-8"))
                payload = {k: v[0] for k, v in parsed.items() if v}
            except Exception:
                payload = {}

        if x_exotel_timestamp:
            try:
                ts_num = float(x_exotel_timestamp)
                if abs(time.time() - ts_num) > 300:
                    raise HTTPException(401, "Stale telephony webhook timestamp")
            except ValueError:
                pass
        replay_key = f"{x_exotel_signature}:{payload.get('CallSid', '')}" if x_exotel_signature else ""
        if replay_key and not check_and_record_webhook_nonce(database, replay_key):
            raise HTTPException(409, "Duplicate telephony webhook delivery rejected (replay protection)")

        call_sid = str(payload.get("CallSid") or payload.get("call_sid") or uuid.uuid4())
        caller_from = str(payload.get("From") or payload.get("from") or "")
        sid = str(uuid.uuid4())
        ts = now_iso()
        exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=45)).isoformat()
        p_hash = hash_phone(caller_from) if len("".join(c for c in caller_from if c.isdigit())) >= 10 else ""

        with database.connect() as con:
            con.execute(
                """
                INSERT INTO insuracall_sessions(
                    id, provider_call_sid, provider_name, caller_phone_hash, is_guest, auth_verified,
                    language, status, started_at, expires_at, consent_transcript, consent_recording, is_local_pipeline_test
                ) VALUES (?,?,?,?,1,0,'hi','RINGING',?,?,0,0,0)
                """,
                (sid, call_sid, settings.telephony_provider or "EXOTEL_COMPAT", p_hash, ts, exp_ts),
            )
        ws_tok = create_ws_audio_token(sid, settings.jwt_secret, user_id=None, ttl_minutes=45)
        base_ws = (settings.public_audio_websocket_url or "").rstrip("/")
        ws_url = f"{base_ws}/{sid}?ws_token={ws_tok}" if base_ws else f"/api/insuracall/ws/{sid}?ws_token={ws_tok}"
        return {
            "session_id": sid,
            "call_sid": call_sid,
            "stream_ws_url": ws_url,
            "ws_token": ws_tok,
            "expires_at": exp_ts,
            "greeting": SPOKEN_GREETINGS["en"],
        }

    @router.post("/api/insuracall/plivo/inbound")
    async def plivo_inbound_telephony_webhook(
        request: Request,
        x_plivo_signature_v3: str = Header(default="", alias="X-Plivo-Signature-V3"),
        x_plivo_signature_v3_nonce: str = Header(default="", alias="X-Plivo-Signature-V3-Nonce"),
        x_plivo_signature_v2: str = Header(default="", alias="X-Plivo-Signature-V2"),
        x_plivo_signature_v2_nonce: str = Header(default="", alias="X-Plivo-Signature-V2-Nonce"),
    ):
        """Provider-independent Plivo Voice XML inbound webhook with bidirectional <Stream> audio."""
        raw = await request.body()
        norm = normalize_inbound_telephony_payload(raw, provider="plivo")
        full_url = str(request.url)

        sig_ok = False
        if x_plivo_signature_v3:
            sig_ok = verify_plivo_signature_v3(
                request.method,
                full_url,
                x_plivo_signature_v3_nonce,
                x_plivo_signature_v3,
                settings.telephony_api_secret,
                mode=settings.mode,
            )
        elif x_plivo_signature_v2:
            sig_ok = verify_plivo_signature_v2(
                full_url,
                x_plivo_signature_v2_nonce,
                x_plivo_signature_v2,
                settings.telephony_api_secret,
                mode=settings.mode,
            )
        elif not settings.telephony_api_secret and str(settings.mode).upper() != "PRODUCTION":
            sig_ok = True

        if not sig_ok:
            raise HTTPException(401, "Unauthorized or missing Plivo webhook signature")

        nonce_key = f"plivo:{x_plivo_signature_v3 or x_plivo_signature_v2}:{norm['call_sid']}"
        if (x_plivo_signature_v3 or x_plivo_signature_v2) and not check_and_record_webhook_nonce(database, nonce_key):
            raise HTTPException(409, "Duplicate Plivo webhook delivery rejected")

        call_sid = norm["call_sid"] or str(uuid.uuid4())
        caller_from = norm["caller_from"]
        sid = str(uuid.uuid4())
        ts = now_iso()
        exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=45)).isoformat()
        p_hash = hash_phone(caller_from) if len("".join(c for c in caller_from if c.isdigit())) >= 10 else ""

        with database.connect() as con:
            con.execute(
                """
                INSERT INTO insuracall_sessions(
                    id, provider_call_sid, provider_name, caller_phone_hash, is_guest, auth_verified,
                    language, status, started_at, expires_at, consent_transcript, consent_recording, is_local_pipeline_test
                ) VALUES (?,?,?,?,1,0,'hi','RINGING',?,?,0,0,0)
                """,
                (sid, call_sid, "PLIVO", p_hash, ts, exp_ts),
            )
        ws_tok = create_ws_audio_token(sid, settings.jwt_secret, user_id=None, ttl_minutes=45)
        base_ws = (settings.public_audio_websocket_url or "").rstrip("/")
        if not base_ws:
            base_ws = f"wss://{request.url.netloc}/api/insuracall/ws"
        ws_url = f"{base_ws}/{sid}?ws_token={ws_tok}"
        xml_body = build_plivo_stream_xml(ws_url, bidirectional=True)
        return Response(content=xml_body, media_type="application/xml")

    @router.post("/api/insuracall/twilio/inbound")
    async def twilio_inbound_telephony_webhook(
        request: Request,
        x_twilio_signature: str = Header(default="", alias="X-Twilio-Signature"),
    ):
        """Twilio Programmable Voice TwiML webhook routing inbound phone calls into InsuraCall WebSocket."""
        raw = await request.body()
        from urllib.parse import parse_qs

        params = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", errors="ignore")).items() if v}
        if not verify_twilio_signature(str(request.url), params, x_twilio_signature, settings.telephony_api_secret, mode=settings.mode):
            raise HTTPException(401, "Unauthorized or missing Twilio signature")
        norm = normalize_inbound_telephony_payload(raw, provider="twilio")
        nonce_key = f"twilio:{x_twilio_signature}:{norm['call_sid']}"
        if x_twilio_signature and not check_and_record_webhook_nonce(database, nonce_key):
            raise HTTPException(409, "Duplicate Twilio webhook delivery rejected")

        sid = str(uuid.uuid4())
        ts = now_iso()
        exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        caller_from = norm["caller_from"]
        p_hash = hash_phone(caller_from) if len("".join(c for c in caller_from if c.isdigit())) >= 10 else ""
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO insuracall_sessions(
                    id, provider_call_sid, provider_name, caller_phone_hash, is_guest, auth_verified,
                    language, status, started_at, expires_at, consent_transcript, consent_recording, is_local_pipeline_test
                ) VALUES (?,?,?,?,1,0,'hi','RINGING',?,?,0,0,0)
                """,
                (sid, norm["call_sid"] or str(uuid.uuid4()), "TWILIO", p_hash, ts, exp_ts),
            )
        ws_tok = create_ws_audio_token(sid, settings.jwt_secret, user_id=None, ttl_minutes=30)
        base_ws = (settings.public_audio_websocket_url or "").rstrip("/") or f"wss://{request.url.netloc}/api/insuracall/ws"
        ws_url = f"{base_ws}/{sid}?ws_token={ws_tok}"
        return Response(content=build_twilio_stream_twiml(ws_url), media_type="application/xml")

    @router.post("/api/insuracall/sip/inbound")
    async def livekit_sip_inbound_webhook(
        request: Request,
        x_sip_signature: str = Header(default="", alias="X-SIP-Signature"),
    ):
        """DotVoice / LiveKit SIP Inbound call-event webhook with fail-closed HMAC check in PRODUCTION & free-credit guard."""
        raw = await request.body()
        if not verify_telephony_webhook_signature(raw, x_sip_signature, settings.telephony_api_secret, mode=settings.mode):
            raise HTTPException(401, "Unauthorized or missing SIP webhook signature")
        guard = enforce_pstn_free_credit_guard(database, settings)
        if guard["free_credits_exhausted"]:
            raise HTTPException(503, "Free PSTN credits exhausted; paid telephone calls auto-disabled to avoid charges.")
        norm = normalize_inbound_telephony_payload(raw, provider="dotvoice")
        sid = str(uuid.uuid4())
        ts = now_iso()
        exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        caller_from = norm["caller_from"]
        p_hash = hash_phone(caller_from) if len("".join(c for c in caller_from if c.isdigit())) >= 10 else ""
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO insuracall_sessions(
                    id, provider_call_sid, provider_name, caller_phone_hash, is_guest, auth_verified,
                    language, status, started_at, expires_at, consent_transcript, consent_recording, is_local_pipeline_test
                ) VALUES (?,?,?,?,1,0,'hi','SIP_CONNECTED',?,?,0,0,0)
                """,
                (sid, norm["call_sid"] or str(uuid.uuid4()), norm["provider"].upper(), p_hash, ts, exp_ts),
            )
        return {
            "session_id": sid,
            "provider": norm["provider"],
            "sip_bridge": build_livekit_sip_bridge_spec(settings),
        }

    @router.get("/api/insuracall/telephony/providers")
    def telephony_providers_evaluation():
        return evaluate_indian_pstn_providers(settings)

    @router.get("/api/insuracall/livekit/status")
    def livekit_status_endpoint():
        return get_livekit_status(settings)

    @router.get("/api/insuracall/livekit/sip/status")
    async def livekit_sip_status_endpoint():
        return await ensure_livekit_sip_dispatch_rule(settings, create_if_missing=False)

    @router.post("/api/insuracall/livekit/sip/provision-dispatch")
    async def livekit_sip_provision_dispatch(user: dict = Depends(user_from_token)):
        if user["role"] not in ("asha", "doctor", "insurer"):
            raise HTTPException(403, "SIP dispatch provisioning restricted to ops/clinical roles.")
        return await ensure_livekit_sip_dispatch_rule(settings, create_if_missing=True)

    @router.post("/api/insuracall/livekit/webhook")
    async def livekit_cloud_webhook(request: Request, authorization: str = Header(default="")):
        """Verified LiveKit Cloud webhook spawning MEDISYNC AI for inbound SIP phone rooms."""
        if not is_livekit_configured(settings):
            raise HTTPException(503, "LiveKit credentials are not configured.")
        raw = await request.body()
        try:
            return await handle_livekit_webhook_event(
                raw,
                authorization,
                database=database,
                orchestrator=orchestrator,
                settings=settings,
                build_dashboard_fn=build_dashboard_fn,
            )
        except Exception as exc:
            raise HTTPException(401, f"Invalid LiveKit webhook signature or payload: {str(exc)[:80]}") from exc

    def _optional_caller_user(authorization: str) -> dict[str, Any] | None:
        if not authorization or not authorization.startswith("Bearer "):
            return None
        token = authorization.split(" ", 1)[1].strip()
        if not token:
            return None
        try:
            from fastapi.security import HTTPAuthorizationCredentials

            return user_from_token(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        except Exception:
            try:
                return user_from_token(authorization)
            except Exception:
                return None

    def _authorize_livekit_session(session_id: str, authorization: str, control_token: str) -> dict[str, Any]:
        with database.connect() as con:
            sess = con.execute("SELECT * FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(404, "LiveKit session not found")
        if control_token and verify_session_control_token(control_token, session_id, settings.jwt_secret):
            return dict(sess)
        caller = _optional_caller_user(authorization)
        if caller and sess["user_id"] and int(caller["id"]) == int(sess["user_id"]):
            return dict(sess)
        raise HTTPException(403, "Valid session control token or owning account Bearer token required.")

    @router.post("/api/insuracall/livekit/session")
    async def create_livekit_voice_session(
        body: LiveKitSessionStartBody,
        request: Request,
        authorization: str = Header(default=""),
    ):
        """Provision a short-lived LiveKit WebRTC voice room + JWT without forcing registration."""
        if not is_livekit_configured(settings):
            raise HTTPException(
                503,
                detail={
                    "error": "LiveKit Cloud credentials are not configured.",
                    "status": get_livekit_status(settings),
                },
            )
        user_row = _optional_caller_user(authorization)
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        client_ip = fwd or (request.client.host if request.client else "unknown")
        try:
            return await start_livekit_call_session(
                database=database,
                orchestrator=orchestrator,
                settings=settings,
                user_row=user_row,
                language=body.language,
                voice_gender=body.voice_gender,
                consent_transcript=bool(body.consent_transcript and user_row),
                build_dashboard_fn=build_dashboard_fn,
                spawn_agent=True,
                client_ip=client_ip,
            )
        except LiveKitQuotaError as exc:
            raise HTTPException(429, str(exc)) from exc

    @router.post("/api/insuracall/livekit/session/{session_id}/language")
    async def switch_livekit_session_language(
        session_id: str,
        body: LiveKitLanguageBody,
        authorization: str = Header(default=""),
        x_call_control_token: str = Header(default="", alias="X-Call-Control-Token"),
    ):
        _authorize_livekit_session(session_id, authorization, x_call_control_token)
        agent = get_active_livekit_agent(session_id)
        if agent is not None:
            await agent.set_language(body.language)
        else:
            with database.connect() as con:
                con.execute("UPDATE insuracall_sessions SET language=? WHERE id=?", (body.language, session_id))
        return {"ok": True, "session_id": session_id, "language": body.language}

    @router.post("/api/insuracall/livekit/session/{session_id}/text")
    async def send_livekit_text_fallback(
        session_id: str,
        body: CallTurnBody,
        authorization: str = Header(default=""),
        x_call_control_token: str = Header(default="", alias="X-Call-Control-Token"),
    ):
        _authorize_livekit_session(session_id, authorization, x_call_control_token)
        agent = get_active_livekit_agent(session_id)
        if agent is not None:
            await agent.handle_user_utterance(body.text, body.language)
            return {"ok": True, "session_id": session_id, "dispatched_to_room_agent": True}
        out = process_insuracall_turn(
            database=database,
            orchestrator=orchestrator,
            session_id=session_id,
            caller_text=body.text,
            requested_language=body.language,
            build_dashboard_fn=build_dashboard_fn,
        )
        return {"ok": True, "session_id": session_id, "dispatched_to_room_agent": False, **out}

    @router.post("/api/insuracall/livekit/session/{session_id}/end")
    async def end_livekit_voice_session(
        session_id: str,
        authorization: str = Header(default=""),
        x_call_control_token: str = Header(default="", alias="X-Call-Control-Token"),
    ):
        _authorize_livekit_session(session_id, authorization, x_call_control_token)
        return await stop_livekit_call_session(database, session_id, settings=settings)

    @router.get("/api/insuracall/livekit/session/{session_id}/metrics")
    def get_livekit_session_metrics(
        session_id: str,
        authorization: str = Header(default=""),
        x_call_control_token: str = Header(default="", alias="X-Call-Control-Token"),
    ):
        _authorize_livekit_session(session_id, authorization, x_call_control_token)
        agent = get_active_livekit_agent(session_id)
        if not agent:
            return {"session_id": session_id, "active": False, "turns": [], "barge_in_count": 0, "language_switches": []}
        return {"session_id": session_id, "active": True, **agent.telemetry}

    @router.post("/api/insuracall/local-session")
    def start_local_pipeline_session(body: StartCallTestBody, user: dict = Depends(user_from_token)):
        """Local WebSocket/agent pipeline test endpoint — strictly restricted outside demo/sandbox mode."""
        if settings.mode == "PRODUCTION" and not settings.demo_mode:
            raise HTTPException(403, "Local pipeline test endpoint is disabled in PRODUCTION mode.")

        auth_verified = 0
        is_guest = 1
        uid = user["id"]
        consent_tx = 1 if body.consent_transcript else 0
        if body.phone and body.pin:
            ver = verify_caller_pin(database, body.phone, body.pin)
            if not ver["verified"]:
                raise HTTPException(401, f"Telephone PIN verification failed ({ver['reason']})")
            if ver["user"]["id"] != user["id"]:
                raise HTTPException(403, "Phone PIN does not belong to the signed-in account.")
            auth_verified = 1
            is_guest = 0
            uid = ver["user"]["id"]
            if ver.get("consent_transcript"):
                consent_tx = 1 if body.consent_transcript else 0
        elif body.phone and not body.pin:
            raise HTTPException(400, "PIN is required to authenticate as a registered caller (caller ID alone is never trusted).")

        sid = str(uuid.uuid4())
        ts = now_iso()
        exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=45)).isoformat()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO insuracall_sessions(
                    id, provider_call_sid, provider_name, caller_phone_hash, user_id,
                    is_guest, auth_verified, language, voice_gender, status, started_at, expires_at,
                    consent_transcript, consent_recording, is_local_pipeline_test
                ) VALUES (?,?,?,?,?,?,?,?,?,'CONNECTED_LOCAL_TEST',?,?,?,?,1)
                """,
                (
                    sid, f"LOCAL-{sid[:8]}", "LOCAL_AUDIO_PIPELINE_TEST",
                    hash_phone(body.phone) if body.phone else "", uid, is_guest, auth_verified,
                    body.language, body.voice_gender, ts, exp_ts, consent_tx, 0,
                ),
            )
        ws_tok = create_ws_audio_token(sid, settings.jwt_secret, user_id=uid, ttl_minutes=45)
        return {
            "session_id": sid,
            "is_local_pipeline_test": True,
            "authenticated_caller": bool(auth_verified),
            "transcript_retention_consented": bool(consent_tx),
            "ws_token": ws_tok,
            "ws_path": f"/api/insuracall/ws/{sid}?ws_token={ws_tok}",
            "expires_at": exp_ts,
            "notice": "Local WebSocket/agent pipeline test session started (not a PSTN telecom call).",
        }

    @router.post("/api/insuracall/sessions/{session_id}/verify-pin")
    def verify_session_pin(
        session_id: str,
        body: VerifyCallerPinBody,
        x_ws_token: str = Header(default="", alias="X-WS-Token"),
        authorization: str = Header(default=""),
    ):
        """Authenticate a caller into an active session; binds to ws_token or JWT and prevents hijacking."""
        with database.connect() as con:
            row = con.execute("SELECT * FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Session not found")
        if row["status"] in {"ENDED", "DISCONNECTED"}:
            raise HTTPException(410, "Session already ended")
        if row["auth_verified"] and row["user_id"]:
            raise HTTPException(409, "Session already authenticated; cannot reassign ownership.")

        ws_ok = bool(x_ws_token and verify_ws_audio_token(x_ws_token, session_id, settings.jwt_secret))
        if not ws_ok and not authorization.startswith("Bearer "):
            raise HTTPException(401, "Signed session ws_token or caller Bearer token required to verify PIN.")

        ver = verify_caller_pin(database, body.phone, body.pin)
        if not ver["verified"]:
            raise HTTPException(401, f"Authentication failed: {ver['reason']}")
        if row["caller_phone_hash"] and row["caller_phone_hash"] != ver["phone_hash"]:
            raise HTTPException(403, "Submitted phone number does not match the active call's caller phone.")

        with database.connect() as con:
            con.execute(
                "UPDATE insuracall_sessions SET user_id=?, is_guest=0, auth_verified=1, consent_transcript=? WHERE id=?",
                (ver["user"]["id"], 1 if ver.get("consent_transcript") else 0, session_id),
            )
        return {"verified": True, "session_id": session_id, "caller_name": ver["user"]["display_name"]}

    @router.post("/api/insuracall/sessions/{session_id}/turn")
    def run_local_turn(session_id: str, body: CallTurnBody, user: dict = Depends(user_from_token)):
        with database.connect() as con:
            sess = con.execute("SELECT user_id FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
            if not sess:
                raise HTTPException(404, "Session not found")
            if sess["user_id"] is None or sess["user_id"] != user["id"]:
                raise HTTPException(403, "Access denied")
        try:
            return process_insuracall_turn(
                database=database,
                orchestrator=orchestrator,
                session_id=session_id,
                caller_text=body.text,
                requested_language=body.language,
                build_dashboard_fn=build_dashboard_fn,
            )
        except ValueError as exc:
            raise HTTPException(410, str(exc)) from exc

    @router.post("/api/insuracall/sessions/{session_id}/end")
    def end_call_session(session_id: str, user: dict = Depends(user_from_token)):
        ts = now_iso()
        with database.connect() as con:
            sess = con.execute("SELECT * FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
            if not sess:
                raise HTTPException(404, "Session not found")
            if sess["user_id"] is None or sess["user_id"] != user["id"]:
                raise HTTPException(403, "Access denied")
            turns = con.execute("SELECT speaker, text, intent FROM insuracall_turns WHERE session_id=? ORDER BY turn_index ASC", (session_id,)).fetchall()
            if sess["consent_transcript"]:
                summary = f"{len(turns)} turn(s) completed." + (f" Last reply: {turns[-1]['text'][:140]}" if turns else "")
            else:
                summary = f"{len(turns)} turn(s) completed (transcript not retained per user consent preference)."
            con.execute("UPDATE insuracall_sessions SET status='ENDED', ended_at=?, summary=? WHERE id=?", (ts, summary, session_id))
        clear_temp_call_context(session_id)
        return {"ok": True, "session_id": session_id, "status": "ENDED", "summary": summary}

    @router.get("/api/insuracall/sessions")
    def list_my_call_sessions(user: dict = Depends(user_from_token)):
        with database.connect() as con:
            sessions = [
                dict(r)
                for r in con.execute(
                    "SELECT * FROM insuracall_sessions WHERE user_id=? ORDER BY started_at DESC LIMIT 20",
                    (user["id"],),
                ).fetchall()
            ]
            for s in sessions:
                s["turns"] = [
                    dict(t)
                    for t in con.execute("SELECT * FROM insuracall_turns WHERE session_id=? ORDER BY turn_index ASC", (s["id"],)).fetchall()
                ]
        return {"sessions": sessions}

    @router.get("/api/insuracall/export")
    def export_call_data(user: dict = Depends(user_from_token)):
        with database.connect() as con:
            sessions = [
                dict(r)
                for r in con.execute("SELECT * FROM insuracall_sessions WHERE user_id=? ORDER BY started_at DESC", (user["id"],)).fetchall()
            ]
            for s in sessions:
                s["turns"] = [
                    dict(t)
                    for t in con.execute("SELECT * FROM insuracall_turns WHERE session_id=? ORDER BY turn_index ASC", (s["id"],)).fetchall()
                ]
        return {"exported_at": now_iso(), "user_id": user["id"], "insuracall_sessions": sessions}

    @router.delete("/api/insuracall/sessions/{session_id}")
    def delete_call_session(session_id: str, user: dict = Depends(user_from_token)):
        with database.connect() as con:
            res = con.execute("DELETE FROM insuracall_sessions WHERE id=? AND user_id=?", (session_id, user["id"]))
            if res.rowcount == 0:
                raise HTTPException(404, "Call session not found")
            database.append_audit(con, user["id"], "INSURACALL_SESSION_DELETED", {"session_id": session_id})
        clear_temp_call_context(session_id)
        return {"ok": True}

    @router.websocket("/api/insuracall/ws/{session_id}")
    async def insuracall_audio_websocket(websocket: WebSocket, session_id: str, ws_token: str = ""):
        """Hardened bidirectional audio WebSocket with signed token auth, EOU speech buffering & spoken greeting."""
        tok = ws_token or websocket.query_params.get("ws_token", "")
        tok_payload = verify_ws_audio_token(tok, session_id, settings.jwt_secret)
        if not tok_payload:
            await websocket.close(code=4401)
            return

        with database.connect() as con:
            sess = con.execute("SELECT * FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
            if not sess or sess["status"] in {"ENDED", "DISCONNECTED"}:
                await websocket.close(code=4404)
                return
            if sess["expires_at"]:
                try:
                    if datetime.fromisoformat(sess["expires_at"]) < datetime.now(timezone.utc):
                        await websocket.close(code=4401)
                        return
                except ValueError:
                    pass
            con.execute("UPDATE insuracall_sessions SET status='ACTIVE_STREAM' WHERE id=?", (session_id,))
            sess_lang = sess["language"] or "hi"
            voice_gender = sess["voice_gender"] or "female"

        await websocket.accept()
        greeting_txt = SPOKEN_GREETINGS.get(sess_lang, SPOKEN_GREETINGS["en"])
        greeting_b64, greeting_tts_status = await call_sarvam_tts_async(greeting_txt, sess_lang, voice_gender, settings)
        await websocket.send_json({
            "event": "connected",
            "session_id": session_id,
            "vad_threshold_rms": 350,
            "speech_provider_configured": bool(settings.speech_provider and settings.speech_api_key),
            "greeting_text": greeting_txt,
            "greeting_audio_b64": greeting_b64,
            "greeting_tts_status": greeting_tts_status,
        })

        # Per-call audio buffer, EOU & concurrent barge-in playback state
        speech_buffer = bytearray()
        in_speech = False
        speech_frames_count = 0
        trailing_silence = 0
        stream_sid = ""
        audio_frame_timestamps: list[float] = []
        control_timestamps: list[float] = []
        last_codec = "pcm16"
        playback_task: asyncio.Task | None = None
        playback_cancel = asyncio.Event()

        async def _cancel_active_playback() -> None:
            nonlocal playback_task
            playback_cancel.set()
            if playback_task and not playback_task.done():
                playback_task.cancel()
                try:
                    await playback_task
                except (asyncio.CancelledError, Exception):
                    pass
            playback_task = None

        async def _stream_tts_outbound(text_out: str, lang_out: str, out_payload: dict | None = None) -> None:
            playback_cancel.clear()
            tts_b64, tts_status = await call_sarvam_tts_async(text_out, lang_out, voice_gender, settings)
            if playback_cancel.is_set():
                return
            if tts_b64 and stream_sid:
                for f_b64 in wav_b64_to_exotel_mulaw_frames(tts_b64):
                    if playback_cancel.is_set():
                        return
                    await websocket.send_json({"event": "media", "streamSid": stream_sid, "media": {"payload": f_b64}})
                    await asyncio.sleep(0)  # Yield to RX loop so caller barge-in interrupts promptly
            if out_payload is not None and not playback_cancel.is_set():
                await websocket.send_json({"event": "assistant_response", **out_payload, "tts_audio_b64": tts_b64, "tts_status": tts_status})

        async def _run_turn_and_play(caller_txt: str, req_lang: str) -> None:
            out = await asyncio.to_thread(
                process_insuracall_turn,
                database=database,
                orchestrator=orchestrator,
                session_id=session_id,
                caller_text=caller_txt,
                requested_language=req_lang,
                build_dashboard_fn=build_dashboard_fn,
            )
            await _stream_tts_outbound(out["reply_text"], out["language"], out_payload=out)

        async def _flush_buffer_and_respond(codec_used: str) -> None:
            nonlocal speech_buffer, in_speech, speech_frames_count, trailing_silence, playback_task
            raw_pcm = bytes(speech_buffer)
            speech_buffer = bytearray()
            in_speech = False
            speech_frames_count = 0
            trailing_silence = 0
            if not raw_pcm:
                return
            b64_buf = base64.b64encode(raw_pcm).decode("ascii")
            transcript, stt_status = await call_sarvam_stt_async(b64_buf, sess_lang, settings, codec=codec_used)
            if not transcript:
                await websocket.send_json({"event": "stt_status", "status": stt_status})
                return
            await _cancel_active_playback()
            playback_task = asyncio.create_task(_run_turn_and_play(transcript, sess_lang))

        try:
            while True:
                raw_msg = await websocket.receive_text()
                if len(raw_msg) > 96_000:
                    await websocket.send_json({"event": "error", "detail": "WebSocket frame size exceeded 96KB limit"})
                    continue
                try:
                    msg = json.loads(raw_msg)
                except Exception:
                    continue
                ev = msg.get("event") or msg.get("type") or ""
                now_m = time.monotonic()

                # Separate Exotel 20ms telephony media rate limit (75 fps allows 50 fps + jitter) from control limit (20/s)
                if ev in {"media", "audio_pcm"}:
                    audio_frame_timestamps = [t for t in audio_frame_timestamps if (now_m - t) <= 1.0]
                    if len(audio_frame_timestamps) >= 75:
                        await websocket.send_json({"event": "rate_limit", "detail": "Audio frame rate exceeded (75 fps cap)"})
                        continue
                    audio_frame_timestamps.append(now_m)
                else:
                    control_timestamps = [t for t in control_timestamps if (now_m - t) <= 1.0]
                    if len(control_timestamps) >= 20:
                        await websocket.send_json({"event": "rate_limit", "detail": "Control event rate exceeded (20/s cap)"})
                        continue
                    control_timestamps.append(now_m)

                if ev == "start":
                    stream_sid = str((msg.get("start") or {}).get("streamSid") or msg.get("streamSid") or session_id)
                    if greeting_b64:
                        for gf_b64 in wav_b64_to_exotel_mulaw_frames(greeting_b64):
                            await websocket.send_json({"event": "media", "streamSid": stream_sid, "media": {"payload": gf_b64}})

                elif ev in {"media", "audio_pcm"}:
                    media_obj = msg.get("media") or {}
                    stream_sid = str(msg.get("streamSid") or media_obj.get("streamSid") or stream_sid)
                    b64 = media_obj.get("payload") or msg.get("payload") or ""
                    last_codec = "mulaw" if media_obj.get("track") == "inbound" or msg.get("codec") == "mulaw" else "pcm16"
                    try:
                        raw_bytes = base64.b64decode(b64) if b64 else b""
                    except Exception:
                        raw_bytes = b""
                    pcm = ulaw_to_pcm16(raw_bytes) if last_codec == "mulaw" else raw_bytes
                    rms = pcm_rms_energy(pcm)
                    speech_active = rms >= 350.0

                    if speech_active:
                        in_speech = True
                        speech_frames_count += 1
                        trailing_silence = 0
                        speech_buffer.extend(raw_bytes)
                        await _cancel_active_playback()
                        await websocket.send_json({"event": "clear", "streamSid": stream_sid, "vad_speech_detected": True, "rms": round(rms, 1)})
                    elif in_speech:
                        trailing_silence += 1
                        speech_buffer.extend(raw_bytes)

                    transcript = msg.get("transcript")
                    if transcript:
                        await _cancel_active_playback()
                        await _run_turn_and_play(str(transcript), msg.get("language") or sess_lang)
                    elif in_speech and speech_frames_count >= 5 and trailing_silence >= 18:
                        # 18 * 20ms = 360ms natural trailing silence avoids premature cut-off during natural speech
                        await _flush_buffer_and_respond(last_codec)
                    else:
                        await websocket.send_json({"event": "vad_ack", "speech_active": speech_active, "rms": round(rms, 1)})

                elif ev == "end_of_utterance":
                    await _flush_buffer_and_respond(last_codec)

                elif ev == "transcript" and msg.get("text"):
                    await _cancel_active_playback()
                    await _run_turn_and_play(str(msg["text"]), msg.get("language") or sess_lang)

                elif ev in {"stop", "hangup"}:
                    await _cancel_active_playback()
                    with database.connect() as con:
                        con.execute("UPDATE insuracall_sessions SET status='ENDED', ended_at=? WHERE id=?", (now_iso(), session_id))
                    clear_temp_call_context(session_id)
                    await websocket.send_json({"event": "ended", "session_id": session_id})
                    break
        except WebSocketDisconnect:
            await _cancel_active_playback()
            with database.connect() as con:
                con.execute("UPDATE insuracall_sessions SET status='DISCONNECTED', ended_at=? WHERE id=? AND ended_at=''", (now_iso(), session_id))
            clear_temp_call_context(session_id)

    return router
