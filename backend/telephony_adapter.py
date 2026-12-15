"""Provider-Independent Telephony & SIP Adapter for InsuraCall AI (Exotel, Plivo, LiveKit SIP).

Keeps internet WebRTC voice (LiveKit + Sarvam) decoupled from Indian PSTN telecom carrier
activation while supporting compliant webhook verification, payload normalization, and
bi-directional audio XML/stream responses for Exotel and Plivo.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape as xml_escape

from config import Settings


SUPPORTED_TELEPHONY_PROVIDERS = ("exotel", "plivo", "livekit_sip")


def normalize_inbound_telephony_payload(
    raw_body: bytes,
    provider: str = "exotel",
) -> dict[str, str]:
    """Parse JSON or form-encoded inbound call webhooks from Exotel, Plivo, or LiveKit SIP."""
    payload: dict[str, Any] = {}
    text = raw_body.decode("utf-8", errors="ignore").strip()
    if text:
        try:
            loaded = json.loads(text)
            if isinstance(loaded, dict):
                payload = loaded
        except Exception:
            try:
                parsed = parse_qs(text)
                payload = {k: v[0] for k, v in parsed.items() if v}
            except Exception:
                payload = {}

    prov = (provider or str(payload.get("provider") or "exotel")).strip().lower()
    if prov not in SUPPORTED_TELEPHONY_PROVIDERS:
        prov = "exotel"

    call_sid = str(
        payload.get("CallUUID")
        or payload.get("CallSid")
        or payload.get("call_sid")
        or payload.get("sip_call_id")
        or ""
    ).strip()
    caller_from = str(
        payload.get("From")
        or payload.get("from")
        or payload.get("CLID")
        or ""
    ).strip()
    called_to = str(
        payload.get("To")
        or payload.get("to")
        or ""
    ).strip()

    return {
        "provider": prov,
        "call_sid": call_sid,
        "caller_from": caller_from,
        "called_to": called_to,
        "direction": str(payload.get("Direction") or payload.get("direction") or "inbound").strip(),
    }


def verify_plivo_signature_v2(
    full_url: str,
    nonce: str,
    signature_header: str,
    auth_token: str,
    mode: str = "PUBLIC_DEMO",
) -> bool:
    """Verify Plivo X-Plivo-Signature-V2 (`Base64(HMAC-SHA256(auth_token, url_no_query + nonce))`)."""
    if not auth_token:
        return str(mode).upper() != "PRODUCTION"
    if not signature_header or not nonce:
        return False
    parsed = urlsplit(full_url)
    base_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed.scheme else parsed.path
    msg = f"{base_url}{nonce}".encode("utf-8")
    digest = hmac.new(auth_token.encode("utf-8"), msg, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature_header.strip())


def verify_plivo_signature_v3(
    method: str,
    full_url: str,
    nonce: str,
    signature_header: str,
    auth_token: str,
    params: dict[str, Any] | None = None,
    mode: str = "PUBLIC_DEMO",
) -> bool:
    """Verify Plivo X-Plivo-Signature-V3 (`Base64(HMAC-SHA256(auth_token, canonical))`)."""
    if not auth_token:
        return str(mode).upper() != "PRODUCTION"
    if not signature_header or not nonce:
        return False
    parsed = urlsplit(full_url)
    base_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed.scheme else parsed.path
    sorted_suffix = ""
    if params:
        pairs = sorted((str(k), str(v)) for k, v in params.items())
        sorted_suffix = "".join(f"{k}{v}" for k, v in pairs)
    # Check both query/body-canonicalized and base+nonce formats used across Plivo SDK versions
    candidates = [
        f"{method.upper()}{base_url}{sorted_suffix}.{nonce}",
        f"{base_url}{sorted_suffix}.{nonce}",
    ]
    for cand in candidates:
        digest = hmac.new(auth_token.encode("utf-8"), cand.encode("utf-8"), hashlib.sha256).digest()
        expected = base64.b64encode(digest).decode("ascii")
        if hmac.compare_digest(expected, signature_header.strip()):
            return True
    return False


def build_plivo_stream_xml(ws_url: str, bidirectional: bool = True) -> str:
    """Return Plivo XML instructing bidirectional 8kHz mu-law WebSocket streaming."""
    escaped_url = xml_escape(ws_url.strip())
    bi = "true" if bidirectional else "false"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f'  <Stream streamTimeout="3600" bidirectional="{bi}" audioTrack="inbound" '
        f'contentType="audio/x-mulaw;rate=8000" keepCallAlive="true">{escaped_url}</Stream>\n'
        "</Response>"
    )


def evaluate_indian_pstn_providers(settings: Settings) -> dict[str, Any]:
    """Honest comparison of Indian PSTN providers; never marks any provider live without credentials + KYC."""
    active_provider = (settings.telephony_provider or "").strip().lower()
    has_tel = bool(
        active_provider
        and settings.insuracall_phone_number
        and settings.telephony_api_secret
        and (settings.telephony_api_key or settings.telephony_account_id)
    )
    return {
        "active_provider": active_provider or "NONE",
        "pstn_configured": has_tel,
        "internet_webrtc_decoupled": True,
        "evaluation": [
            {
                "provider": "Plivo",
                "role": "Recommended Exotel alternative for REST + Bidirectional <Stream> XML or SIP Trunk to LiveKit",
                "indian_did_status": "REQUIRES_BUSINESS_KYC_AND_PAYMENT",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Self-serve API console with instant Zentrunk SIP trunking & XML <Stream> support",
                    "Can route directly into LiveKit SIP Ingress or MEDISYNC /api/insuracall/plivo/inbound",
                ],
                "blockers": [
                    "Indian (+91) DID provisioning requires business/entity KYC, TRAI registration, and paid credit.",
                ],
            },
            {
                "provider": "Exotel (AgentStream)",
                "role": "Primary India enterprise virtual number + WebSocket stream provider",
                "indian_did_status": "REQUIRES_CORPORATE_KYC_AND_APPROVAL",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Direct Indian telecom connectivity and local Exotel virtual numbers (+91).",
                ],
                "blockers": [
                    "Strict corporate KYC, manual AgentStream team enablement, and paid plan required.",
                ],
            },
            {
                "provider": "LiveKit WebRTC (Primary Internet Calling)",
                "role": "Immediate zero-carrier-blocker two-way voice AI calling in browser/mobile",
                "indian_did_status": "NOT_NEEDED_FOR_INTERNET_CALLS",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Real-time WebRTC audio with echo cancellation, noise suppression, VAD, and barge-in",
                    "Ready for Exotel/Plivo SIP bridge later without rewriting AI voice pipeline",
                ],
                "blockers": [],
            },
        ],
    }
