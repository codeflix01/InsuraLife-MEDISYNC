"""Provider-Independent Telephony & SIP Adapter for InsuraCall AI (Vobiz, Plivo, Twilio, Exotel, LiveKit SIP).

Keeps internet WebRTC voice (LiveKit + Sarvam) decoupled from Indian PSTN telecom carrier
activation while supporting compliant webhook verification, payload normalization, bi-directional
WebSocket XML (<Stream>), and LiveKit SIP Inbound Trunk bridging.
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


SUPPORTED_TELEPHONY_PROVIDERS = ("exotel", "plivo", "twilio", "vobiz", "livekit_sip")


def normalize_inbound_telephony_payload(
    raw_body: bytes,
    provider: str = "exotel",
) -> dict[str, str]:
    """Parse JSON or form-encoded inbound call webhooks from Exotel, Plivo, Twilio, Vobiz, or LiveKit SIP."""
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
        or payload.get("room_name")
        or ""
    ).strip()
    caller_from = str(
        payload.get("From")
        or payload.get("from")
        or payload.get("Caller")
        or payload.get("CLID")
        or ""
    ).strip()
    called_to = str(
        payload.get("To")
        or payload.get("to")
        or payload.get("Called")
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


def verify_twilio_signature(
    full_url: str,
    params: dict[str, Any] | None,
    signature_header: str,
    auth_token: str,
    mode: str = "PUBLIC_DEMO",
) -> bool:
    """Verify Twilio X-Twilio-Signature (`Base64(HMAC-SHA1(auth_token, full_url + sorted params))`)."""
    if not auth_token:
        return str(mode).upper() != "PRODUCTION"
    if not signature_header:
        return False
    s = full_url
    if params:
        for k in sorted(params.keys()):
            s += f"{k}{params[k]}"
    digest = hmac.new(auth_token.encode("utf-8"), s.encode("utf-8"), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature_header.strip())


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


def build_twilio_stream_twiml(ws_url: str) -> str:
    """Return Twilio TwiML connecting an ordinary phone call to bidirectional WebSocket Media Stream."""
    escaped_url = xml_escape(ws_url.strip())
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        "  <Connect>\n"
        f'    <Stream url="{escaped_url}" />\n'
        "  </Connect>\n"
        "</Response>"
    )


def build_livekit_sip_bridge_spec(settings: Settings) -> dict[str, Any]:
    """Derive exact LiveKit SIP Inbound Trunk & Dispatch Rule configuration from configured LiveKit URL."""
    lk_url = (settings.livekit_url or "").strip()
    sip_domain = ""
    if ".livekit.cloud" in lk_url:
        host = lk_url.replace("wss://", "").replace("https://", "").split("/")[0]
        subdomain = host.split(".")[0]
        if subdomain:
            sip_domain = f"{subdomain}.sip.livekit.cloud"
    return {
        "livekit_sip_configured": bool(sip_domain and settings.insuracall_phone_number),
        "livekit_sip_origination_uri": f"{sip_domain}:5060;transport=tcp" if sip_domain else "",
        "recommended_trunk_provider": "Vobiz India (or Plivo Zentrunk)",
        "dispatch_rule": {
            "room_prefix": "pstn-medisync-",
            "agent_name": "InsuraLife MEDISYNC AI",
            "supported_codecs": ["PCMU/8000", "PCMA/8000", "Opus"],
            "india_region_pinning_required": True,
        },
        "setup_steps": [
            "1. Complete digital KYC & purchase a +91 DID on Vobiz (https://console.vobiz.ai/) or Plivo Zentrunk (https://console.plivo.com/).",
            f"2. Configure Inbound Origination SIP URI to `{sip_domain or '<project>.sip.livekit.cloud'}:5060;transport=tcp` with India region pinning.",
            "3. Set INSURACALL_PHONE_NUMBER and TELEPHONY_PROVIDER (vobiz/plivo) in Railway env vars and run a live phone test.",
        ],
    }


def evaluate_indian_pstn_providers(settings: Settings) -> dict[str, Any]:
    """Honest, current evaluation of Indian PSTN/SIP providers for LiveKit + InsuraCall."""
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
        "recommended_pstn_alternative": "Vobiz India (+ LiveKit SIP Inbound) or Plivo Zentrunk",
        "livekit_sip_bridge": build_livekit_sip_bridge_spec(settings),
        "evaluation": [
            {
                "provider": "Vobiz India (+ LiveKit SIP Inbound)",
                "rank": 1,
                "role": "Easiest India-first SIP trunking built specifically for AI voice agents (Airtel/Jio/VIL routing)",
                "indian_did_status": "REQUIRES_DIGITAL_KYC_AND_INR_PAYMENT",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Automated online digital KYC (PAN/GST/CIN/DigiLocker Aadhaar), INR billing with GST invoices",
                    "Native LiveKit SIP inbound origination (`<project>.sip.livekit.cloud`) with India region pinning",
                ],
                "blockers": [
                    "Indian (+91) DID assignment requires business/developer KYC verification and paid number rental.",
                ],
            },
            {
                "provider": "Plivo (Zentrunk SIP + Voice <Stream> XML)",
                "rank": 2,
                "role": "Global CPaaS supporting both LiveKit SIP trunking and `/api/insuracall/plivo/inbound` <Stream> XML",
                "indian_did_status": "REQUIRES_BUSINESS_KYC_AND_PAYMENT",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Pay-as-you-go domestic +91 DID (~INR 200-250/mo) and SIP usage (~INR 0.38-0.60/min)",
                    "Supports both native LiveKit SIP trunking and `<Stream bidirectional=\"true\">` WebSocket",
                ],
                "blockers": [
                    "Indian (+91) domestic numbers require Indian business registration docs, TRAI compliance, and credit balance.",
                ],
            },
            {
                "provider": "Twilio India (Elastic SIP / Programmable Voice)",
                "rank": 3,
                "role": "Enterprise CPaaS (`POST /api/insuracall/twilio/inbound` TwiML `<Connect><Stream>` ready)",
                "indian_did_status": "HEAVY_COMPLIANCE_AND_HIGHER_COST",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Mature global TwiML `<Connect><Stream>` and Elastic SIP trunking",
                ],
                "blockers": [
                    "High compliance/approval overhead for Indian local DIDs, strict CPS/routing gates, higher minimum spend.",
                ],
            },
            {
                "provider": "Exotel (AgentStream)",
                "rank": 4,
                "role": "Legacy India enterprise telephony webhook (`POST /api/insuracall/webhook/inbound`)",
                "indian_did_status": "BLOCKED_CORPORATE_KYC_REQUIRED",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Local Indian virtual numbers when corporate account is approved",
                ],
                "blockers": [
                    "Requires corporate KYC, manual AgentStream provisioning, and paid enterprise plan (activation unsuccessful).",
                ],
            },
            {
                "provider": "LiveKit WebRTC (Active Internet Voice Calling)",
                "rank": 0,
                "role": "Operational zero-carrier-blocker two-way voice AI in browser/mobile",
                "indian_did_status": "ACTIVE_NO_DID_REQUIRED",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Currently LIVE on Free Build tier ($0/mo, 1,000 agent mins/mo, wss://insuralife-medisync-2pc42z85.livekit.cloud)",
                ],
                "blockers": [],
            },
        ],
    }
