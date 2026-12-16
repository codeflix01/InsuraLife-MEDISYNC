"""Provider-Independent Telephony & SIP Adapter for InsuraCall AI (DotVoice, Plivo, Twilio, Exotel, LiveKit SIP).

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


SUPPORTED_TELEPHONY_PROVIDERS = ("dotvoice", "livekit_phone", "livekit_sip", "plivo", "twilio", "exotel")


def normalize_inbound_telephony_payload(
    raw_body: bytes,
    provider: str = "exotel",
) -> dict[str, str]:
    """Parse JSON or form-encoded inbound call webhooks from DotVoice, Plivo, Twilio, Exotel, or LiveKit SIP."""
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
    """Derive LiveKit Phone Numbers & SIP Inbound Dispatch Rule configuration from configured LiveKit URL."""
    lk_url = (settings.livekit_url or "").strip()
    sip_domain = ""
    if ".livekit.cloud" in lk_url:
        host = lk_url.replace("wss://", "").replace("https://", "").split("/")[0]
        subdomain = host.split(".")[0]
        if subdomain:
            sip_domain = f"{subdomain}.sip.livekit.cloud"
    has_num = bool((settings.insuracall_phone_number or "").strip())
    is_us_intl = (settings.insuracall_phone_number or "").strip().startswith("+1")
    return {
        "livekit_sip_configured": bool(sip_domain and has_num),
        "livekit_sip_origination_uri": f"{sip_domain}:5060;transport=tcp" if sip_domain else "",
        "recommended_trunk_provider": "LiveKit WebRTC (Active ₹0); PSTN +91 SIP awaits CallerDesk Startup India / C-DOT / Academic grant",
        "dispatch_rule": {
            "name": "medisync-inbound-sip",
            "room_prefix": "call-medisync-",
            "agent_name": "medisync-sip-agent",
            "supported_codecs": ["PCMU/8000", "PCMA/8000", "Opus"],
            "india_region_pinning_required": True,
        },
        "international_calling_disclosure": (
            "Indian callers dialing a US (+1) telephone number incur carrier international/ISD calling charges. "
            "Use free in-app Call AI (Voice Call) over internet whenever online."
            if (is_us_intl or not has_num)
            else ""
        ),
        "setup_steps": [
            "1. Apply via CallerDesk Startup India / DPIIT Perks (₹6,000–₹10,000 credits + 1 free +91 DID) OR C-DOT Samarth / DoT Regulatory Sandbox / Campus 5G Use Case Lab.",
            f"2. Configure approved +91 SIP trunk origination to `{sip_domain or '<project>.sip.livekit.cloud'}:5060;transport=tcp` (auto-routes to `medisync-sip-agent`).",
            "3. Set TELEPHONY_ZERO_SPEND_FAIL_CLOSED=true, TELEPHONY_PROMO_CREDITS_VERIFIED=true, TELEPHONY_BALANCE_API_URL, and TELEPHONY_DID_EXPIRES_AT before enabling PSTN.",
        ],
    }


def evaluate_indian_pstn_providers(settings: Settings) -> dict[str, Any]:
    """Honest, current evaluation of zero-cost India +91 SIP options & LiveKit WebRTC."""
    active_provider = (settings.telephony_provider or "").strip().lower()
    has_lk = bool(settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret)
    has_lk_sip_num = active_provider in {"dotvoice", "livekit_phone", "livekit_sip"} and bool(settings.insuracall_phone_number) and has_lk
    has_tel = has_lk_sip_num or bool(
        active_provider
        and settings.insuracall_phone_number
        and settings.telephony_api_secret
        and (settings.telephony_api_key or settings.telephony_account_id)
    )
    return {
        "active_provider": active_provider or "NONE",
        "pstn_configured": has_tel,
        "internet_webrtc_decoupled": True,
        "recommended_pstn_alternative": "CallerDesk Startup India / C-DOT Samarth / DoT Regulatory Sandbox (DotVoice rejected after ₹20 + no-SIP inspection)",
        "livekit_sip_bridge": build_livekit_sip_bridge_spec(settings),
        "evaluation": [
            {
                "provider": "LiveKit WebRTC (Active Internet Voice Calling)",
                "rank": 0,
                "role": "Operational ₹0 two-way voice AI across mobile & desktop browsers",
                "indian_did_status": "ACTIVE_NO_DID_REQUIRED",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": ["Currently LIVE on Free Build tier ($0/mo, Gemini + Sarvam + 8 MEDISYNC agents)."],
                "blockers": [],
            },
            {
                "provider": "CallerDesk — Startup India / DPIIT Perks",
                "rank": 1,
                "role": "Govt-backed startup grant: ₹6,000 credits (6 mo) + 1 free +91 DID for Startup India Hub, or ₹10,000 credits (8 mo) + 1 free +91 DID for DPIIT Tax-Exempt startups",
                "indian_did_status": "ELIGIBLE_WITH_DPIIT_AND_BUSINESS_KYC",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Includes 1 complimentary Indian deskphone/virtual DID + ₹6,000–₹10,000 usage credits.",
                    "Redeemable via Startup India Hub Perks portal with DPIIT recognition certificate.",
                ],
                "blockers": [
                    "Requires Startup India Hub / DPIIT startup recognition + TRAI business KYC.",
                ],
            },
            {
                "provider": "C-DOT Samarth Incubation & DoT Telecommunications Regulatory Sandbox",
                "rank": 2,
                "role": "Govt R&D incubation (up to ₹5L grant, C-DOT testbeds) & DoT Regulatory Sandbox for student teams / academic labs / DPIIT startups",
                "indian_did_status": "REQUIRES_COHORT_OR_INSTITUTIONAL_APPROVAL",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": [
                    "Open to individual innovators/student teams from recognized academic institutions (TRL <= 3) and DPIIT startups.",
                    "DoT Regulatory Sandbox + campus DoT 5G Use Case Labs provide sanctioned lab/testbed paths.",
                ],
                "blockers": [
                    "Cohort/proposal approval timeline (not instant self-serve hackathon provisioning); live +91 numbering still requires licensed telecom partner/sandbox sign-off.",
                ],
            },
            {
                "provider": "Plivo (Zentrunk SIP — Preserved Optional Adapter)",
                "rank": 3,
                "role": "Preserved adapter (`POST /api/insuracall/plivo/inbound`); paid India DID intentionally not pursued",
                "indian_did_status": "OPTIONAL_NOT_PURSUED_PAID",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": ["Adapter preserved for future enterprise +91 DID if funded."],
                "blockers": ["Requires Company COI + GST KYC & paid DID rental (₹200/mo + ₹0.38/min)."],
            },
            {
                "provider": "Twilio / Exotel (Preserved Adapters — Not Activated)",
                "rank": 3,
                "role": "Preserved webhook adapters (`POST /api/insuracall/twilio/inbound`, `/webhook/inbound`)",
                "indian_did_status": "NOT_ACTIVATED_REQUIRES_PAID_KYC",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": True,
                "pros": ["Webhook & TwiML/AgentStream adapters intact."],
                "blockers": ["Requires paid plan/business KYC (excluded by zero-expenditure policy)."],
            },
            {
                "provider": "DotVoice India (ABANDONED After Portal Verification)",
                "rank": 99,
                "role": "Evaluated & rejected after authenticated portal audit (Vendor Code V3955FBA): ₹20 granted instead of ₹500, zero free DIDs, business-only KYC, and no SIP URI forwarding",
                "indian_did_status": "ABANDONED_NOT_FREE_AND_NO_SIP_URI",
                "supports_bidirectional_ws": True,
                "supports_sip_trunk_to_livekit": False,
                "pros": [],
                "blockers": [
                    "Portal credits only Rs.20.00 (no ₹500 credit path); Free/Standard DID inventory is 0 and cheapest +91 DID is Rs.199/mo (requires paid recharge).",
                    "Business-only KYC (PAN + GSTIN + DigiLocker Aadhaar required; personal/student accounts rejected).",
                    "Inbound trunks lack external SIP URI forwarding to *.sip.livekit.cloud (proprietary WebSocket wss://voice.mindserv.co/vendor/stream only).",
                ],
            },
        ],
    }
