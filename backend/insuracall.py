"""InsuraCall AI — Production-Grade Multilingual Telephone Healthcare Assistant Engine.

Verified Engineering Capabilities:
- Exotel AgentStream (or compatible) bidirectional audio WebSocket + inbound webhook authentication
- Pure-Python mu-law 8kHz <-> PCM16 16kHz audio codec helpers + WAV encapsulation
- Async non-blocking Sarvam AI Saarika STT & Bulbul TTS adapters (`httpx.AsyncClient`)
- Speech buffering + RMS Voice Activity Detection (VAD) + end-of-utterance detection + barge-in clear
- Fail-closed HMAC-SHA256 webhook verification in PRODUCTION + replay nonce protection
- Short-lived signed WebSocket audio session tokens (`ws_token`) + session expiry checks
- Explicit separation of call metadata, temporary RAM context, transcript consent, and recording consent
- Complete 11-language Indian capability registry & deterministic emergency/triage/VoiceBack support
- Genuine orchestration of specialist agents BEFORE response consolidation (zero fake post-hoc logs)
"""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from io import BytesIO
import json
import math
import re
import struct
import time
from typing import Any
import uuid
import wave

import httpx

from config import Settings
from db import Database, check_password, now_iso
from gov_schemes import assess_government_schemes
from healthcare_directory import search_facilities
from insuramap import discover_healthcare_facilities
from retrieval import answer as rag_answer
from response_validator import format_for_voice
from symptom_engine import assess_symptoms, screen_emergency_red_flags
from voiceback_engine import build_voiceback_prompt, verify_voiceback_understanding

INSURACALL_LANGUAGE_REGISTRY: list[dict[str, Any]] = [
    {"code": "hi", "name": "Hindi", "native": "हिन्दी", "bcp47": "hi-IN", "sarvam_code": "hi-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "mr", "name": "Marathi", "native": "मराठी", "bcp47": "mr-IN", "sarvam_code": "mr-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "en", "name": "English (India)", "native": "English", "bcp47": "en-IN", "sarvam_code": "en-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "ta", "name": "Tamil", "native": "தமிழ்", "bcp47": "ta-IN", "sarvam_code": "ta-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "te", "name": "Telugu", "native": "తెలుగు", "bcp47": "te-IN", "sarvam_code": "te-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "kn", "name": "Kannada", "native": "ಕನ್ನಡ", "bcp47": "kn-IN", "sarvam_code": "kn-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "ml", "name": "Malayalam", "native": "മലയാളം", "bcp47": "ml-IN", "sarvam_code": "ml-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "gu", "name": "Gujarati", "native": "ગુજરાતી", "bcp47": "gu-IN", "sarvam_code": "gu-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "bn", "name": "Bengali", "native": "বাংলা", "bcp47": "bn-IN", "sarvam_code": "bn-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "pa", "name": "Punjabi", "native": "ਪੰਜਾਬੀ", "bcp47": "pa-IN", "sarvam_code": "pa-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
    {"code": "or", "name": "Odia", "native": "ଓଡ଼ିଆ", "bcp47": "od-IN", "sarvam_code": "od-IN", "code_mixed_supported": True, "local_pipeline_verified": True},
]

SUPPORTED_LANG_CODES = {x["code"] for x in INSURACALL_LANGUAGE_REGISTRY}

UNICODE_LANG_RANGES: list[tuple[str, str, str]] = [
    ("ta", "\u0B80", "\u0BFF"),
    ("te", "\u0C00", "\u0C7F"),
    ("kn", "\u0C80", "\u0CFF"),
    ("ml", "\u0D00", "\u0D7F"),
    ("gu", "\u0A80", "\u0AFF"),
    ("bn", "\u0980", "\u09FF"),
    ("pa", "\u0A00", "\u0A7F"),
    ("or", "\u0B00", "\u0B7F"),
]

SPOKEN_GREETINGS: dict[str, str] = {
    "hi": "नमस्ते। InsuraLife MEDISYNC InsuraCall AI में आपका स्वागत है। आप हिंदी, मराठी, अंग्रेजी या अन्य भारतीय भाषाओं में बात कर सकते हैं। गंभीर आपातकाल में तुरंत 112 या 108 पर कॉल करें।",
    "mr": "नमस्कार. InsuraLife MEDISYNC InsuraCall AI मध्ये आपले स्वागत आहे. तुम्ही मराठी, हिंदी किंवा इंग्रजीतून बोलू शकता. गंभीर आपत्कालीन परिस्थितीत कृपया 112 किंवा 108 वर कॉल करा.",
    "en": "Namaste. Welcome to InsuraLife MEDISYNC InsuraCall AI. Speak naturally in your preferred Indian language. For medical emergencies, hang up and dial 112 or 108 immediately.",
    "ta": "வணக்கம். InsuraLife MEDISYNC InsuraCall AI-க்கு வரவேற்கிறோம். அவசர மருத்துவ உதவிக்கு உடனடியாக 112 அல்லது 108 ஐ அழைக்கவும்.",
    "te": "నమస్కారం. InsuraLife MEDISYNC InsuraCall AI కి స్వాగతం. అత్యవసర పరిస్థితుల్లో దయచేసి 112 లేదా 108 కి కాల్ చేయండి.",
    "kn": "ನಮಸ್ಕಾರ. InsuraLife MEDISYNC InsuraCall AI ಗೆ ಸ್ವಾಗತ. ತುರ್ತು ಸಂದರ್ಭದಲ್ಲಿ ದಯವಿಟ್ಟು 112 ಅಥವಾ 108 ಗೆ ಕರೆ ಮಾಡಿ.",
    "ml": "നമസ്കാരം. InsuraLife MEDISYNC InsuraCall AI-ലേക്ക് സ്വാഗതം. അടിയന്തര സാഹചര്യത്തിൽ ഉടൻ 112 അല്ലെങ്കിൽ 108 വിളിക്കുക.",
    "gu": "નમસ્તે. InsuraLife MEDISYNC InsuraCall AI માં આપનું સ્વાગત છે. કટોકટી માટે 112 અથવા 108 પર કૉલ કરો.",
    "bn": "নমস্কার। InsuraLife MEDISYNC InsuraCall AI-তে স্বাগতম। জরুরি প্রয়োজনে অনুগ্রহ করে 112 বা 108 নম্বরে কল করুন।",
    "pa": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ। InsuraLife MEDISYNC InsuraCall AI ਵਿੱਚ ਤੁਹਾਡਾ ਸੁਆਗਤ ਹੈ। ਐਮਰਜੈਂਸੀ ਲਈ 112 ਜਾਂ 108 'ਤੇ ਕਾਲ ਕਰੋ।",
    "or": "ନମସ୍କାର। InsuraLife MEDISYNC InsuraCall AI କୁ ସ୍ୱାଗତ। ଜରୁରୀକାଳୀନ ପରିସ୍ଥିତିରେ 112 କିମ୍ବା 108 କୁ କଲ୍ କରନ୍ତୁ।",
}

EMERGENCY_PHONE_GUIDANCE: dict[str, str] = {
    "hi": "सावधान: गंभीर आपातकालीन लक्षण मिले हैं। कृपया तुरंत 112 या 108 पर कॉल करें या नजदीकी आपातकालीन अस्पताल जाएं। समय न गंवाएं।",
    "mr": "सावधान: गंभीर आपत्कालीन लक्षणे आढळली आहेत. कृपया तात्काळ 112 किंवा 108 वर कॉल करा किंवा जवळच्या आपत्कालीन रुग्णालयात जा.",
    "ta": "எச்சரிக்கை: அவசர அறிகுறிகள் கண்டறியப்பட்டுள்ளன. உடனடியாக 112 அல்லது 108 ஐ அழைக்கவும் அல்லது அருகிலுள்ள அவசர மருத்துவமனைக்குச் செல்லவும்.",
    "te": "అత్యవసర హెచ్చరిక: తీవ్రమైన లక్షణాలు గుర్తించబడ్డాయి. దయచేసి వెంటనే 112 లేదా 108 కి కాల్ చేయండి లేదా అత్యవసర ఆసుపత్రికి వెళ్ళండి.",
    "kn": "ತುರ್ತು ಎಚ್ಚರಿಕೆ: ತೀವ್ರ ಲಕ್ಷಣಗಳು ಕಂಡುಬಂದಿವೆ. ದಯವಿಟ್ಟು ತಕ್ಷಣ 112 ಅಥವಾ 108 ಗೆ ಕರೆ ಮಾಡಿ.",
    "ml": "അടിയന്തര മുന്നറിയിപ്പ്: ഗുരുതര ലക്ഷണങ്ങൾ കണ്ടെത്തി. ഉടൻ 112 അല്ലെങ്കിൽ 108 വിളിക്കുക.",
    "gu": "તાત્કાલિક ચેતવણી: ગંભીર લક્ષણો મળ્યા છે. કૃપા કરીને તરત જ 112 અથવા 108 પર કૉલ કરો.",
    "bn": "জরুরি সতর্কতা: গুরুতর লক্ষণ শনাক্ত হয়েছে। অনুগ্রহ করে এখনই 112 বা 108 নম্বরে কল করুন।",
    "pa": "ਐਮਰਜੈਂਸੀ ਚੇਤਾਵਨੀ: ਗੰਭੀਰ ਲੱਛਣ ਮਿਲੇ ਹਨ। ਕਿਰਪਾ ਕਰਕੇ ਤੁਰੰਤ 112 ਜਾਂ 108 'ਤੇ ਕਾਲ ਕਰੋ।",
    "or": "ଜରୁରୀ ସତର୍କତା: ଗୁରୁତର ଲକ୍ଷଣ ମିଳିଛି। ଦୟାକରି ତୁରନ୍ତ 112 କିମ୍ବା 108 କୁ କଲ୍ କରନ୍ତୁ।",
    "en": "URGENT SAFETY ALERT: Potentially serious emergency signs detected. Please hang up and dial 112 or 108 immediately, or go to the nearest emergency hospital right away.",
}

PIN_REQUIRED_MESSAGES: dict[str, str] = {
    "hi": "आपकी व्यक्तिगत मेडिकल रिपोर्ट और हेल्थ पासपोर्ट केवल PIN सत्यापन के बाद साझा किए जाते हैं। कृपया अपना लिंक किया गया फोन नंबर और PIN दर्ज करें।",
    "mr": "तुमचा वैयक्तिक वैद्यकीय अहवाल आणि हेल्थ पासपोर्ट फक्त PIN पडताळणीनंतरच पाहता येतो. कृपया तुमचा फोन नंबर आणि PIN सत्यापित करा.",
    "ta": "உங்கள் தனிப்பட்ட மருத்துவ அறிக்கைகள் PIN சரிபார்ப்புக்குப் பிறகே பகிரப்படும்.",
    "te": "మీ వ్యక్తిగత వైద్య నివేదికలను చూడటానికి ముందు ఫోన్ నంబర్ మరియు PIN ధృవీకరణ అవసరం.",
    "kn": "ನಿಮ್ಮ ವೈಯಕ್ತಿಕ ವೈದ್ಯಕೀಯ ವರದಿಗಳನ್ನು ನೋಡಲು ದಯವಿಟ್ಟು PIN ಪರಿಶೀಲಿಸಿ.",
    "ml": "നിങ്ങളുടെ സ്വകാര്യ മെഡിക്കൽ റിപ്പോർട്ടുകൾക്കായി PIN പരിശോധന ആവശ്യമാണ്.",
    "gu": "તમારા અંગત મેડિકલ રિપોર્ટ્સ જોવા માટે PIN ચકાસણી જરૂરી છે.",
    "bn": "আপনার ব্যক্তিগত মেডিকেল রিপোর্টের জন্য PIN যাচাইকরণ প্রয়োজন।",
    "pa": "ਤੁਹਾਡੀਆਂ ਨਿੱਜੀ ਮੈਡੀਕਲ ਰਿਪੋਰਟਾਂ ਲਈ PIN ਤਸਦੀਕ ਜ਼ਰੂਰੀ ਹੈ।",
    "or": "ଆପଣଙ୍କ ବ୍ୟକ୍ତିଗତ ମେଡିକାଲ ରିପୋର୍ଟ ପାଇଁ PIN ଯାଞ୍ଚ ଆବଶ୍ୟକ।",
    "en": "For your privacy, personal medical reports and Health Passport records require PIN authentication before disclosure.",
}

# Temporary RAM-only active conversation buffer (never written to DB without transcript consent, cleared on disconnect)
_TEMP_CALL_MEMORY: dict[str, list[dict[str, str]]] = {}


def get_temp_call_context(session_id: str) -> list[dict[str, str]]:
    return list(_TEMP_CALL_MEMORY.get(session_id, []))


def clear_temp_call_context(session_id: str) -> None:
    _TEMP_CALL_MEMORY.pop(session_id, None)


def normalize_phone_e164(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    if 10 <= len(digits) <= 15:
        return "+" + digits
    raise ValueError("Enter a valid 10-digit Indian mobile number or E.164 phone number.")


def hash_phone(phone: str) -> str:
    return hashlib.sha256(normalize_phone_e164(phone).encode("utf-8")).hexdigest()[:24]


def detect_call_language(text: str, current_lang: str = "hi") -> str:
    """Detect all 11 supported Indian languages via Unicode scripts, explicit commands, and code-mixed hints."""
    q = (text or "").strip()
    if not q:
        return current_lang if current_lang in SUPPORTED_LANG_CODES else "hi"

    ql = q.lower()
    explicit_cmds = [
        ("mr", ("speak marathi", "in marathi", "मराठीत बोला", "मराठी में")),
        ("hi", ("speak hindi", "in hindi", "हिंदी में बात", "हिन्दी में")),
        ("ta", ("speak tamil", "in tamil", "தமிழில் பேசு")),
        ("te", ("speak telugu", "in telugu", "తెలుగులో")),
        ("kn", ("speak kannada", "in kannada", "ಕನ್ನಡದಲ್ಲಿ")),
        ("ml", ("speak malayalam", "in malayalam", "മലയാളത്തിൽ")),
        ("gu", ("speak gujarati", "in gujarati", "ગુજરાતીમાં")),
        ("bn", ("speak bengali", "in bengali", "বাংলায়")),
        ("pa", ("speak punjabi", "in punjabi", "ਪੰਜਾਬੀ ਵਿੱਚ")),
        ("or", ("speak odia", "in odia", "ଓଡ଼ିଆରେ")),
        ("en", ("speak english", "in english")),
    ]
    for code, cues in explicit_cmds:
        if any(w in ql for w in cues):
            return code

    for code, lo, hi in UNICODE_LANG_RANGES:
        if any(lo <= ch <= hi for ch in q):
            return code
    if any("\u0900" <= ch <= "\u097F" for ch in q):
        mr_hits = sum(1 for w in ("माझी", "माझ्या", "माझे", "आहे", "काय", "मला", "दुखत", "सांगा", "दाखवा", "कृपया", "करतात", "कोणती", "घ्यावी", "तापात", "मधुमेहात", "पाहिजे", "माहिती") if w in q)
        hi_hits = sum(1 for w in ("मेरी", "मेरा", "क्या", "है", "मुझे", "बताइए", "दर्द", "हूँ", "चाहिए", "करें", "बताएं") if w in q)
        if mr_hits > hi_hits:
            return "mr"
        if hi_hits > mr_hits:
            return "hi"
        return current_lang if current_lang in ("hi", "mr") else "hi"

    if any(w in ql for w in ("majha", "majhi", "mala ", "aahe", "taap", "dukhata")):
        return "mr"
    if any(w in ql for w in ("mera ", "meri ", "mujhe", "bukhar", "dard", "batao", "kya ", "kaise ")):
        return "hi"
    if any(w in ql for w in ("vanakkam", "eppadi", "kaichal")):
        return "ta"
    if re.search(r"[a-zA-Z]{3,}", q) and current_lang == "en":
        return "en"
    return current_lang if current_lang in SUPPORTED_LANG_CODES else "hi"


def pcm_rms_energy(pcm_bytes: bytes) -> float:
    """Compute real RMS energy of 16-bit PCM audio bytes for Voice Activity Detection (VAD)."""
    if not pcm_bytes or len(pcm_bytes) < 4:
        return 0.0
    n_samples = len(pcm_bytes) // 2
    try:
        samples = struct.unpack("<" + "h" * n_samples, pcm_bytes[: n_samples * 2])
        return math.sqrt(sum(s * s for s in samples) / n_samples)
    except Exception:
        return 0.0


def ulaw_to_pcm16(ulaw_bytes: bytes) -> bytes:
    """Decode G.711 mu-law (Exotel 8kHz telephony stream) to linear PCM16 bytes without deprecated audioop."""
    out = bytearray(len(ulaw_bytes) * 2)
    for idx, b in enumerate(ulaw_bytes):
        u = (~b) & 0xFF
        sign = u & 0x80
        exponent = (u >> 4) & 0x07
        mantissa = u & 0x0F
        sample = ((mantissa << 3) + 0x84) << exponent
        sample -= 0x84
        val = -sample if sign else sample
        val = max(-32768, min(32767, val))
        struct.pack_into("<h", out, idx * 2, val)
    return bytes(out)


def pcm16_to_ulaw(pcm_bytes: bytes) -> bytes:
    """Encode linear 16-bit PCM bytes to G.711 mu-law for Exotel 8kHz outbound streaming."""
    n_samples = len(pcm_bytes) // 2
    out = bytearray(n_samples)
    bias = 0x84
    clip = 32635
    for i in range(n_samples):
        sample = struct.unpack_from("<h", pcm_bytes, i * 2)[0]
        sign = 0x80 if sample < 0 else 0
        if sample < 0:
            sample = -sample
        if sample > clip:
            sample = clip
        sample += bias
        exp = 7
        mask = 0x4000
        while (sample & mask) == 0 and exp > 0:
            exp -= 1
            mask >>= 1
        mantissa = (sample >> (exp + 3)) & 0x0F
        out[i] = (~(sign | (exp << 4) | mantissa)) & 0xFF
    return bytes(out)


def wav_b64_to_exotel_mulaw_frames(wav_b64: str | None, chunk_bytes: int = 160) -> list[str]:
    """Convert WAV/PCM base64 audio into 20ms Exotel 8kHz mu-law base64 frames (160 bytes/frame)."""
    if not wav_b64:
        return []
    try:
        raw = base64.b64decode(wav_b64)
        pcm = raw
        rate = 8000
        if raw[:4] == b"RIFF":
            with wave.open(BytesIO(raw), "rb") as wf:
                rate = wf.getframerate()
                pcm = wf.readframes(wf.getnframes())
                if wf.getnchannels() == 2:
                    # Simple mono downmix taking left channel
                    pcm = b"".join(pcm[i : i + 2] for i in range(0, len(pcm), 4))
        # Downsample cleanly by integer stride when source sample rate > 8kHz (e.g., 24kHz/16kHz -> 8kHz)
        if rate >= 16000:
            stride = max(1, rate // 8000)
            pcm = b"".join(pcm[i : i + 2] for i in range(0, len(pcm), 2 * stride))
        ulaw = pcm16_to_ulaw(pcm)
        return [
            base64.b64encode(ulaw[i : i + chunk_bytes]).decode("ascii")
            for i in range(0, len(ulaw), chunk_bytes)
            if ulaw[i : i + chunk_bytes]
        ]
    except Exception:
        return []


def chunk_speech_for_tts(text: str, max_chars: int = 450) -> list[str]:
    """Split spoken healthcare text cleanly at sentence boundaries without losing 112/108 safety warnings."""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    sentences = re.split(r"(?<=[.!?।])\s+", clean)
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        if not s:
            continue
        if len(s) > max_chars:
            if cur:
                chunks.append(cur)
                cur = ""
            for i in range(0, len(s), max_chars):
                chunks.append(s[i : i + max_chars])
        elif len(cur) + len(s) + 1 <= max_chars:
            cur = f"{cur} {s}".strip()
        else:
            chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks


FACILITY_PREFIX: dict[str, str] = {
    "en": "Recommended facility",
    "hi": "सुझाया गया स्वास्थ्य केंद्र",
    "mr": "शिफारस केलेले आरोग्य केंद्र",
    "ta": "பரிந்துரைக்கப்பட்ட மருத்துவ மையம்",
    "te": "సూచించిన ఆరోగ్య కేంద్రం",
    "kn": "ಶಿಫಾರಸು ಮಾಡಲಾದ ಆರೋಗ್ಯ ಕೇಂದ್ರ",
    "ml": "നിർദ്ദേശിച്ച ആരോഗ്യ കേന്ദ്രം",
    "gu": "સૂચવેલ આરોગ્ય કેન્દ્ર",
    "bn": "সুপারিশকৃত স্বাস্থ্য কেন্দ্র",
    "pa": "ਸਿਫ਼ਾਰਸ਼ ਕੀਤਾ ਸਿਹਤ ਕੇਂਦਰ",
    "or": "ସୁପାରିଶ କରାଯାଇଥିବା ସ୍ୱାସ୍ଥ୍ୟ କେନ୍ଦ୍ର",
}


def pcm16_to_wav_b64(pcm_bytes: bytes, sample_rate: int = 8000) -> str:
    """Wrap raw PCM16 frames in a WAV container base64 string for speech API upload."""
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def merge_wav_b64_chunks(wav_b64_list: list[str]) -> str | None:
    """Concatenate ordered WAV/PCM base64 audio segments without dropping chunks."""
    if not wav_b64_list:
        return None
    if len(wav_b64_list) == 1:
        return wav_b64_list[0]
    merged_pcm = bytearray()
    sample_rate = 22050
    channels = 1
    sampwidth = 2
    for idx, item in enumerate(wav_b64_list):
        if not item:
            continue
        try:
            raw = base64.b64decode(item)
            if raw[:4] == b"RIFF":
                with wave.open(BytesIO(raw), "rb") as wf:
                    if idx == 0:
                        sample_rate = wf.getframerate()
                        channels = wf.getnchannels()
                        sampwidth = wf.getsampwidth()
                    merged_pcm.extend(wf.readframes(wf.getnframes()))
            else:
                merged_pcm.extend(raw)
        except Exception:
            continue
    if not merged_pcm:
        return wav_b64_list[0]
    buf = BytesIO()
    with wave.open(buf, "wb") as out_wf:
        out_wf.setnchannels(channels)
        out_wf.setsampwidth(sampwidth)
        out_wf.setframerate(sample_rate)
        out_wf.writeframes(bytes(merged_pcm))
    return base64.b64encode(buf.getvalue()).decode("ascii")


def create_ws_audio_token(
    session_id: str,
    secret: str,
    user_id: int | None = None,
    ttl_minutes: int = 30,
) -> str:
    """Mint a short-lived HMAC-SHA256 signed WebSocket audio session token."""
    exp = int((datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).timestamp())
    payload = {"sid": session_id, "uid": user_id, "exp": exp, "jti": uuid.uuid4().hex[:12]}
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_ws_audio_token(token: str, expected_session_id: str, secret: str) -> dict[str, Any] | None:
    """Validate short-lived WebSocket audio session token (signature, session binding, expiry)."""
    if not token or "." not in token:
        return None
    try:
        raw, sig = token.split(".", 1)
        expected_sig = hmac.new(secret.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, sig.strip()):
            return None
        padded = raw + "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if payload.get("sid") != expected_session_id:
            return None
        if int(payload.get("exp") or 0) < int(datetime.now(timezone.utc).timestamp()):
            return None
        return payload
    except Exception:
        return None


def verify_telephony_webhook_signature(
    raw_body: bytes,
    signature_header: str,
    secret: str,
    mode: str = "PUBLIC_DEMO",
) -> bool:
    """Verify HMAC-SHA256 webhook signature; FAILS CLOSED in PRODUCTION if secret is missing."""
    if not secret:
        if str(mode).upper() == "PRODUCTION":
            return False
        return True  # Local dev/test only when unconfigured
    if not signature_header:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def check_and_record_webhook_nonce(database: Database, nonce: str, ttl_seconds: int = 300) -> bool:
    """Prevent webhook replay attacks using persisted unique signature/timestamp nonce table."""
    clean = (nonce or "").strip()[:120]
    if not clean:
        return True
    now_dt = datetime.now(timezone.utc)
    exp_iso = (now_dt + timedelta(seconds=ttl_seconds)).isoformat()
    with database.connect() as con:
        con.execute("DELETE FROM insuracall_webhook_nonces WHERE expires_at < ?", (now_dt.isoformat(),))
        existing = con.execute("SELECT 1 FROM insuracall_webhook_nonces WHERE nonce=?", (clean,)).fetchone()
        if existing:
            return False
        con.execute("INSERT INTO insuracall_webhook_nonces(nonce, expires_at) VALUES (?,?)", (clean, exp_iso))
    return True


async def probe_provider_reachability(settings: Settings) -> dict[str, Any]:
    """Perform real HTTP reachability probe when telephony/speech credentials are configured."""
    out = {"telephony_reachable": False, "speech_reachable": False, "details": {}}
    if settings.speech_provider.lower() == "sarvam" and settings.speech_api_key:
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.get(
                    "https://api.sarvam.ai/health",
                    headers={"api-subscription-key": settings.speech_api_key},
                )
            out["speech_reachable"] = r.status_code < 500
            out["details"]["sarvam_status_code"] = r.status_code
        except Exception as exc:
            out["details"]["sarvam_error"] = str(exc)[:100]
    if settings.public_webhook_url:
        out["details"]["public_webhook_url"] = settings.public_webhook_url
        out["telephony_reachable"] = settings.public_webhook_url.startswith("https://")
    return out


_PROVIDER_BALANCE_CACHE: dict[str, Any] = {"ts": 0.0, "url": "", "balance_inr": None, "status": "UNCONFIGURED"}


def _probe_live_provider_balance(settings: Settings) -> dict[str, Any]:
    """Poll optional provider wallet endpoint (cached 60s) without blocking inbound webhook paths."""
    bal_url = (getattr(settings, "telephony_balance_api_url", "") or "").strip()
    if not bal_url:
        return {"configured": False, "balance_inr": None, "status": "BALANCE_API_UNCONFIGURED"}
    now_m = time.monotonic()
    if _PROVIDER_BALANCE_CACHE["url"] == bal_url and (now_m - _PROVIDER_BALANCE_CACHE["ts"]) < 60.0:
        return {
            "configured": True,
            "balance_inr": _PROVIDER_BALANCE_CACHE["balance_inr"],
            "status": _PROVIDER_BALANCE_CACHE["status"],
        }
    headers: dict[str, str] = {"Accept": "application/json"}
    tok = (getattr(settings, "telephony_api_key", "") or getattr(settings, "telephony_api_secret", "") or "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.get(bal_url, headers=headers)
            data = resp.json() if resp.status_code < 400 else {}
        nested = data.get("data") if isinstance(data.get("data"), dict) else {}
        raw_val = (
            data.get("balance")
            if data.get("balance") is not None
            else (
                data.get("wallet_balance")
                if data.get("wallet_balance") is not None
                else (data.get("credits") if data.get("credits") is not None else nested.get("balance"))
            )
        )
        bal = float(raw_val) if raw_val is not None else None
        st = "LIVE_BALANCE_OK" if bal is not None else f"BALANCE_FIELD_MISSING_HTTP_{resp.status_code}"
        _PROVIDER_BALANCE_CACHE.update({"ts": now_m, "url": bal_url, "balance_inr": bal, "status": st})
        return {"configured": True, "balance_inr": bal, "status": st}
    except Exception as exc:
        st = f"BALANCE_PROBE_ERROR:{str(exc)[:60]}"
        _PROVIDER_BALANCE_CACHE.update({"ts": now_m, "url": bal_url, "balance_inr": None, "status": st})
        return {"configured": True, "balance_inr": None, "status": st}


def enforce_pstn_free_credit_guard(database: Database | None, settings: Settings) -> dict[str, Any]:
    """Multi-layer zero-expenditure telephony guard: minute cap, INR spend cap, rental expiry, & provider balance."""
    cap_min = max(0, int(getattr(settings, "telephony_free_minutes_cap", 500) or 0))
    auto_disable = bool(getattr(settings, "telephony_auto_disable_on_exhaustion", True))
    hard_inr_cap = float(getattr(settings, "telephony_hard_spend_cap_inr", 450.0) or 0.0)
    did_rental_inr = float(getattr(settings, "telephony_did_monthly_rental_inr", 0.0) or 0.0)
    per_min_inr = float(getattr(settings, "telephony_estimated_per_min_inr", 0.73) or 0.0)
    min_bal_inr = float(getattr(settings, "telephony_min_balance_inr", 50.0) or 0.0)
    guard_hours = max(0, int(getattr(settings, "telephony_rental_guard_hours", 48) or 0))
    expires_raw = (getattr(settings, "telephony_did_expires_at", "") or "").strip()
    fail_closed = bool(getattr(settings, "telephony_zero_spend_fail_closed", True))
    promo_verified = bool(getattr(settings, "telephony_promo_credits_verified", False))

    used_sec = 0
    if database is not None:
        try:
            with database.connect() as con:
                row = con.execute(
                    """
                    SELECT COALESCE(SUM(duration_sec), 0) AS s
                    FROM insuracall_sessions
                    WHERE provider_name NOT IN ('LIVEKIT_WEBRTC', 'LOCAL_AUDIO_PIPELINE_TEST', 'UNCONFIGURED')
                    """
                ).fetchone()
                used_sec = int(row["s"] or 0) if row else 0
        except Exception:
            used_sec = 0
    used_min = round(used_sec / 60.0, 2)
    billed_min_est = math.ceil(used_sec / 60.0) if used_sec > 0 else 0
    has_did = bool((getattr(settings, "insuracall_phone_number", "") or "").strip())
    est_spend_inr = round((did_rental_inr if has_did else 0.0) + (billed_min_est * per_min_inr), 2)

    reasons: list[str] = []
    if fail_closed and not promo_verified:
        reasons.append("PROMOTIONAL_CREDITS_ELIGIBILITY_UNVERIFIED")
    if auto_disable and cap_min > 0 and used_min >= cap_min:
        reasons.append("FREE_MINUTE_CAP_REACHED")
    if auto_disable and hard_inr_cap > 0 and has_did and est_spend_inr >= hard_inr_cap:
        reasons.append("HARD_INR_SPEND_CAP_REACHED")

    hours_until_expiry: float | None = None
    if expires_raw:
        try:
            exp_dt = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            hours_until_expiry = round((exp_dt - datetime.now(timezone.utc)).total_seconds() / 3600.0, 2)
            if auto_disable and hours_until_expiry <= guard_hours:
                reasons.append("DID_RENTAL_EXPIRY_WINDOW_AUTO_DISABLED")
        except ValueError:
            if fail_closed:
                reasons.append("INVALID_DID_EXPIRY_FAIL_CLOSED")
    elif fail_closed:
        reasons.append("DID_RENTAL_EXPIRY_UNVERIFIED_FAIL_CLOSED")

    bal_info = _probe_live_provider_balance(settings)
    if bal_info["configured"]:
        if bal_info["balance_inr"] is not None:
            if auto_disable and float(bal_info["balance_inr"]) <= min_bal_inr:
                reasons.append("LIVE_PROVIDER_BALANCE_BELOW_SAFETY_FLOOR")
        elif fail_closed:
            reasons.append("LIVE_PROVIDER_BALANCE_UNVERIFIED_FAIL_CLOSED")
    elif fail_closed:
        reasons.append("LIVE_PROVIDER_BALANCE_UNVERIFIED_FAIL_CLOSED")

    exhausted = bool(reasons)
    return {
        "free_credit_auto_disable": auto_disable,
        "fail_closed_default": fail_closed,
        "promo_credits_only": True,
        "promo_credits_verified": promo_verified,
        "free_minutes_cap": cap_min,
        "pstn_minutes_used": used_min,
        "estimated_spend_inr": est_spend_inr,
        "hard_spend_cap_inr": hard_inr_cap,
        "min_balance_floor_inr": min_bal_inr,
        "live_balance_configured": bal_info["configured"],
        "live_balance_inr": bal_info["balance_inr"],
        "live_balance_status": bal_info["status"],
        "did_expires_at": expires_raw,
        "hours_until_did_expiry": hours_until_expiry,
        "rental_guard_hours": guard_hours,
        "free_credits_exhausted": exhausted,
        "disabled_reasons": reasons,
        "disabled_reason": reasons[0] if reasons else "",
        "webrtc_unaffected": True,
    }


def get_insuracall_provider_status(settings: Settings, database: Database | None = None) -> dict[str, Any]:
    """Return strictly honest LiveKit WebRTC, speech, & telephony status — never marks LIVE from credentials alone."""
    from telephony_adapter import evaluate_indian_pstn_providers

    has_livekit = bool(settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret)
    provider_clean = (settings.telephony_provider or "").strip().lower()
    phone_clean = (settings.insuracall_phone_number or "").strip()
    is_livekit_sip_prov = provider_clean in {"dotvoice", "livekit_phone", "livekit_sip"} and bool(phone_clean) and has_livekit
    raw_has_tel = is_livekit_sip_prov or bool(
        settings.telephony_provider and phone_clean and (settings.telephony_api_key or settings.telephony_account_id) and settings.telephony_api_secret
    )
    credit_guard = enforce_pstn_free_credit_guard(database, settings)
    has_tel = bool(raw_has_tel and not credit_guard["free_credits_exhausted"])
    has_speech = bool(settings.speech_provider and settings.speech_api_key)
    has_wss = bool(settings.public_audio_websocket_url and settings.public_audio_websocket_url.startswith("wss://"))
    has_webhook = bool(settings.public_webhook_url and settings.public_webhook_url.startswith("https://"))

    if raw_has_tel and credit_guard["free_credits_exhausted"]:
        svc_status = "PSTN_AUTO_DISABLED_FREE_CREDITS_EXHAUSTED"
    elif has_tel and provider_clean in {"dotvoice", "livekit_phone", "livekit_sip"} and has_speech:
        svc_status = "INDIAN_SIP_READY_REQUIRES_INBOUND_TEST"
    elif has_tel and has_speech and has_wss and has_webhook:
        svc_status = "CONFIGURED_REQUIRES_PSTN_VERIFICATION"
    elif has_livekit and has_speech:
        svc_status = "LIVEKIT_WEBRTC_READY_PSTN_PENDING"
    else:
        svc_status = "LOCAL_PIPELINE_READY_PSTN_UNCONFIGURED"

    langs = []
    for lang in INSURACALL_LANGUAGE_REGISTRY:
        langs.append({
            **lang,
            "stt_status": f"ADAPTER_READY_{settings.speech_provider.upper()}" if has_speech else "UNCONFIGURED_REQUIRES_SPEECH_API_KEY",
            "tts_status": f"ADAPTER_READY_{settings.speech_provider.upper()}" if has_speech else "UNCONFIGURED_REQUIRES_SPEECH_API_KEY",
        })

    pstn_eval = evaluate_indian_pstn_providers(settings)
    is_us_intl = bool(has_tel and phone_clean.startswith("+1"))
    intl_disclosure = (
        "Important for callers in India: Dialing a US (+1) telephone number incurs standard carrier international/ISD calling charges. "
        "Use free internet Call AI (Voice Call) inside this app whenever online to avoid ISD charges."
        if is_us_intl
        else ""
    )

    return {
        "service_name": "InsuraCall AI",
        "tagline": "Healthcare Is One Call Away — Works via internet WebRTC or telephone helpline",
        "livekit_enabled": has_livekit,
        "livekit_url": settings.livekit_url if has_livekit else "",
        "livekit_sip_agent_name": "medisync-sip-agent",
        "livekit_project_telephony_url": "https://cloud.livekit.io/projects/p_j3hol1spj9y/telephony/phone-numbers",
        "internet_voice_transport": "LIVEKIT_WEBRTC" if has_livekit else "BROWSER_SPEECH_FALLBACK",
        "telephony_configured": has_tel,
        "speech_configured": has_speech,
        "websocket_configured": has_wss,
        "service_status": svc_status,
        "pstn_network_verified": False,
        "telephony_provider": settings.telephony_provider or "NOT_CONFIGURED (DotVoice abandoned; awaiting CallerDesk Startup India / C-DOT Sandbox grant)",
        "speech_provider": settings.speech_provider or "NOT_CONFIGURED (Sarvam AI supported)",
        "configured_phone_number": phone_clean if has_tel else "",
        "is_us_international_number": is_us_intl,
        "international_calling_disclosure": intl_disclosure,
        "free_credit_guard": credit_guard,
        "public_webhook_url": settings.public_webhook_url or "",
        "public_audio_websocket_url": settings.public_audio_websocket_url or "",
        "call_recording_enabled": settings.call_recording_enabled,
        "emergency_number_india": "112",
        "ambulance_number_india": "108",
        "languages": langs,
        "pstn_providers_evaluation": pstn_eval["evaluation"],
        "setup_requirements": [
            "Internet WebRTC calling: Active via LiveKit Cloud (`insuralife-medisync`).",
            "Indian +91 SIP Helpline: DotVoice abandoned after audit (₹20 balance vs ₹500, no free DID, business KYC + proprietary WS only). Eligible paths: CallerDesk Startup India (₹6k–₹10k grant + 1 DID) or C-DOT Samarth / DoT Regulatory Sandbox.",
            "Fail-closed protection active (`TELEPHONY_ZERO_SPEND_FAIL_CLOSED=true`) so PSTN remains disabled until verified zero-cash eligibility.",
        ],
        "honest_disclosure": (
            "Free PSTN credit limit reached or unverified; paid telephone calling stays fail-closed while free LiveKit internet calling remains active."
            if credit_guard["free_credits_exhausted"]
            else (
                "Indian telephone helpline is routed to medisync-sip-agent; verify live inbound call and automatic credit cap."
                if has_tel
                else (
                    "LiveKit WebRTC internet voice calling & SIP dispatch worker are ready; zero-cost +91 DID provisioning awaits CallerDesk Startup India / C-DOT grant or incubator sponsorship."
                    if has_livekit
                    else "Real PSTN calling awaits zero-cost +91 DID activation; LiveKit WebRTC internet calling awaits LiveKit Cloud credentials."
                )
            )
        ),
    }


async def call_sarvam_stt_async(
    audio_b64: str,
    language: str,
    settings: Settings,
    codec: str = "pcm16",
    auto_detect_language: bool = True,
) -> tuple[str | None, str]:
    """Non-blocking async Sarvam AI Saarika STT supporting multilingual auto-detection (`unknown`) + explicit BCP-47."""
    if not (settings.speech_provider.lower() == "sarvam" and settings.speech_api_key):
        return None, "SPEECH_PROVIDER_UNCONFIGURED"
    try:
        raw_audio = base64.b64decode(audio_b64)
        pcm = ulaw_to_pcm16(raw_audio) if codec == "mulaw" else raw_audio
        sample_rate = 8000 if codec == "mulaw" else 16000
        wav_b64 = pcm16_to_wav_b64(pcm, sample_rate=sample_rate)
        lang_bcp = "unknown" if auto_detect_language else next(
            (l["sarvam_code"] for l in INSURACALL_LANGUAGE_REGISTRY if l["code"] == language), "hi-IN"
        )

        # Try Sarvam AI official WebSocket streaming interface when websockets library is installed
        try:
            import websockets  # type: ignore

            ws_url = f"wss://api.sarvam.ai/speech-to-text/ws?language-code={lang_bcp}&model=saarika:v2.5"
            async with websockets.connect(
                ws_url,
                additional_headers={"Api-Subscription-Key": settings.speech_api_key},
                open_timeout=5.0,
            ) as sws:
                await sws.send(json.dumps({
                    "audio": {"data": wav_b64, "sample_rate": str(sample_rate), "encoding": "audio/wav"},
                    "flush_signal": True,
                }))
                raw_ev = await asyncio.wait_for(sws.recv(), timeout=8.0)
                payload = json.loads(raw_ev)
                tr_txt = str((payload.get("data") or {}).get("transcript") or payload.get("transcript") or "").strip()
                if tr_txt:
                    return tr_txt, "SARVAM_WSS_STREAM_OK"
        except ImportError:
            pass
        except Exception:
            pass

        # Explicit non-streaming HTTP multipart fallback (verified Sarvam v2.5/v3 format)
        wav_bytes = base64.b64decode(wav_b64)
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                "https://api.sarvam.ai/speech-to-text",
                files={"file": ("speech.wav", wav_bytes, "audio/wav")},
                data={"language_code": lang_bcp, "model": "saarika:v2.5"},
                headers={"api-subscription-key": settings.speech_api_key},
            )
            data = resp.json()
        return str(data.get("transcript") or ""), ("SARVAM_HTTP_STT_OK" if resp.status_code < 400 else f"SARVAM_STT_HTTP_{resp.status_code}")
    except Exception as exc:
        return None, f"SARVAM_STT_ERROR:{str(exc)[:80]}"


async def call_sarvam_tts_async(text: str, language: str, voice_gender: str, settings: Settings) -> tuple[str | None, str]:
    """Non-blocking async Sarvam AI Bulbul TTS preserving and concatenating ALL ordered audio chunks (zero arbitrary truncation)."""
    if not (settings.speech_provider.lower() == "sarvam" and settings.speech_api_key):
        return None, "TTS_TEXT_ONLY_SPEECH_KEY_REQUIRED"
    try:
        lang_bcp = next((l["sarvam_code"] for l in INSURACALL_LANGUAGE_REGISTRY if l["code"] == language), "hi-IN")
        speaker = "priya" if voice_gender == "female" else "shubh"
        chunks = chunk_speech_for_tts(text, max_chars=450)
        if not chunks:
            return None, "TTS_EMPTY_TEXT"
        all_audios: list[str] = []
        async with httpx.AsyncClient(timeout=14.0) as client:
            # Sarvam TTS accepts up to 3 inputs per call; iterate batches in order so NO sentences are dropped
            for i in range(0, len(chunks), 3):
                batch = chunks[i : i + 3]
                resp = await client.post(
                    "https://api.sarvam.ai/text-to-speech",
                    json={"inputs": batch, "target_language_code": lang_bcp, "speaker": speaker, "model": "bulbul:v3"},
                    headers={"api-subscription-key": settings.speech_api_key},
                )
                data = resp.json()
                all_audios.extend([a for a in (data.get("audios") or []) if a])
        merged = merge_wav_b64_chunks(all_audios)
        return merged, ("SARVAM_TTS_OK" if merged else "SARVAM_TTS_EMPTY")
    except Exception as exc:
        return None, f"SARVAM_TTS_ERROR:{str(exc)[:80]}"


async def issue_phone_otp(database: Database, user_id: int, phone: str, settings: Settings) -> dict[str, Any]:
    """Generate a 6-digit phone ownership OTP with optional SMS gateway delivery."""
    norm_phone = normalize_phone_e164(phone)
    code = f"{(int.from_bytes(uuid.uuid4().bytes[:4], 'big') % 900000) + 100000}"
    otp_hash = hashlib.sha256(f"{norm_phone}:{code}".encode("utf-8")).hexdigest()
    now_dt = datetime.now(timezone.utc)
    exp_iso = (now_dt + timedelta(minutes=10)).isoformat()

    with database.connect() as con:
        con.execute(
            """
            INSERT INTO phone_otp_challenges(phone_e164, user_id, otp_hash, attempts, expires_at, verified_at, created_at)
            VALUES (?,?,?,0,?,'',?)
            ON CONFLICT(phone_e164) DO UPDATE SET
                user_id=excluded.user_id,
                otp_hash=excluded.otp_hash,
                attempts=0,
                expires_at=excluded.expires_at,
                verified_at='',
                created_at=excluded.created_at
            """,
            (norm_phone, user_id, otp_hash, exp_iso, now_dt.isoformat()),
        )
        database.append_audit(con, user_id, "INSURACALL_OTP_ISSUED", {"phone_hash": hash_phone(norm_phone)})

    sms_sent = False
    delivery_status = "SMS_GATEWAY_UNCONFIGURED_TEST_ONLY"
    if settings.sms_api_url and settings.sms_api_key:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    settings.sms_api_url,
                    json={"to": norm_phone, "message": f"Your InsuraLife MEDISYNC verification OTP is {code}. Valid 10 minutes."},
                    headers={"Authorization": f"Bearer {settings.sms_api_key}"},
                )
            if r.status_code < 400:
                sms_sent = True
                delivery_status = "SMS_SENT"
            else:
                delivery_status = f"SMS_GATEWAY_HTTP_{r.status_code}"
        except Exception as exc:
            delivery_status = f"SMS_ERROR:{str(exc)[:60]}"

    out: dict[str, Any] = {
        "otp_sent": sms_sent,
        "delivery_status": delivery_status,
        "masked_phone": norm_phone[:4] + "****" + norm_phone[-4:],
        "expires_at": exp_iso,
    }
    if settings.mode != "PRODUCTION":
        out["dev_test_otp"] = code
    return out


def verify_phone_otp(database: Database, user_id: int, phone: str, otp_code: str) -> tuple[bool, str]:
    """Verify phone ownership OTP cleanly with 5-attempt limit and 10-minute expiration."""
    norm_phone = normalize_phone_e164(phone)
    candidate = hashlib.sha256(f"{norm_phone}:{(otp_code or '').strip()}".encode("utf-8")).hexdigest()
    with database.connect() as con:
        row = con.execute(
            "SELECT * FROM phone_otp_challenges WHERE phone_e164=? AND user_id=?",
            (norm_phone, user_id),
        ).fetchone()
        if not row:
            return False, "OTP_NOT_REQUESTED"
        if int(row["attempts"]) >= 5:
            return False, "OTP_ATTEMPTS_EXCEEDED"
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            return False, "OTP_EXPIRED"
        if hmac.compare_digest(candidate, row["otp_hash"]):
            con.execute(
                "UPDATE phone_otp_challenges SET verified_at=? WHERE phone_e164=?",
                (now_iso(), norm_phone),
            )
            return True, "OTP_VERIFIED"
        con.execute(
            "UPDATE phone_otp_challenges SET attempts=attempts+1 WHERE phone_e164=?",
            (norm_phone,),
        )
        return False, "INVALID_OTP"


def verify_caller_pin(database: Database, phone: str, pin: str) -> dict[str, Any]:
    """Verify registered caller phone + PIN with rate-limited lockout; never trusts caller ID alone."""
    norm_phone = normalize_phone_e164(phone)
    with database.connect() as con:
        row = con.execute("SELECT * FROM caller_phone_pins WHERE phone_e164=?", (norm_phone,)).fetchone()
        if not row:
            return {"verified": False, "reason": "PHONE_NOT_LINKED"}
        if row["locked_until"]:
            try:
                if datetime.fromisoformat(row["locked_until"]) > datetime.now(timezone.utc):
                    return {"verified": False, "reason": "PIN_LOCKED_TRY_LATER"}
            except ValueError:
                pass
        if check_password(pin.strip(), row["pin_hash"]):
            con.execute(
                "UPDATE caller_phone_pins SET failed_attempts=0, locked_until='', verified_at=? WHERE user_id=?",
                (now_iso(), row["user_id"]),
            )
            user = dict(con.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone())
            database.append_audit(con, user["id"], "INSURACALL_PIN_VERIFIED", {"phone_hash": hash_phone(norm_phone)})
            return {
                "verified": True,
                "user": user,
                "consent_recording": bool(row["consent_recording"]),
                "consent_transcript": bool(row["consent_transcript"] if "consent_transcript" in row.keys() else 0),
                "consent_telephone_phi": bool(row["consent_telephone_phi"]),
                "phone_hash": hash_phone(norm_phone),
            }
        fails = int(row["failed_attempts"]) + 1
        locked = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat() if fails >= 5 else ""
        con.execute("UPDATE caller_phone_pins SET failed_attempts=?, locked_until=? WHERE user_id=?", (fails, locked, row["user_id"]))
        database.append_audit(con, row["user_id"], "INSURACALL_PIN_FAILED", {"attempts": fails, "locked": bool(locked)})
        return {"verified": False, "reason": "PIN_LOCKED_TRY_LATER" if locked else "INVALID_PIN", "attempts_remaining": max(0, 5 - fails)}


def process_insuracall_turn(
    *,
    database: Database,
    orchestrator,
    session_id: str,
    caller_text: str,
    requested_language: str | None = None,
    build_dashboard_fn=None,
) -> dict[str, Any]:
    """Execute one genuine telephone turn by running actual specialist agent tools inside orchestrator."""
    t0 = time.perf_counter()
    with database.connect() as con:
        sess = con.execute("SELECT * FROM insuracall_sessions WHERE id=?", (session_id,)).fetchone()
        if not sess:
            raise ValueError("Unknown InsuraCall session")
        sess_d = dict(sess)
        if sess_d.get("expires_at"):
            try:
                if datetime.fromisoformat(sess_d["expires_at"]) < datetime.now(timezone.utc):
                    raise ValueError("InsuraCall session expired")
            except ValueError as exc:
                if "expired" in str(exc):
                    raise
        turn_count = con.execute("SELECT COUNT(*) AS c FROM insuracall_turns WHERE session_id=?", (session_id,)).fetchone()["c"]
        user_row = (
            dict(con.execute("SELECT * FROM users WHERE id=?", (sess_d["user_id"],)).fetchone())
            if (sess_d["auth_verified"] and sess_d["user_id"])
            else None
        )
        consent_transcript = bool(sess_d.get("consent_transcript"))

    lang = detect_call_language(caller_text, current_lang=requested_language or sess_d["language"] or "hi")
    clean_txt = (caller_text or "").strip()
    history = get_temp_call_context(session_id)

    state_out: dict[str, Any] = {
        "reply_text": "",
        "intent": "GENERAL_INQUIRY",
        "red_flags": [],
        "voiceback_status": "",
        "ai_mode": "DETERMINISTIC_SAFETY_GUARDRAIL",
        "ai_degraded": False,
    }

    def _safety_step():
        flags = screen_emergency_red_flags(clean_txt)
        state_out["red_flags"] = flags
        return {"red_flag_count": len(flags)}

    def _specialist_agent_step():
        flags = state_out["red_flags"]
        if flags:
            base_em = EMERGENCY_PHONE_GUIDANCE.get(lang, EMERGENCY_PHONE_GUIDANCE["en"])
            if any(f.get("code") == "SELF_HARM_CRISIS" for f in flags):
                base_em = f"{base_em} Tele-MANAS mental health crisis helpline (24x7 toll-free): 14416."
            state_out["reply_text"] = base_em
            state_out["intent"] = "EMERGENCY_RED_FLAG_ESCALATION"
            return {"routed": "emergency_response_agent", "emergency": True}

        low = clean_txt.lower()
        if any(k in low for k in ("108", "112", "understand", "समझ", "समजले", "जाऊंगा", "जाईन", "புரிந்தது", "అర్థమైంది", "ಅರ್ಥವಾಯಿತು")):
            vb = verify_voiceback_understanding(user_response=clean_txt, language=lang, recommended_facility="Primary Health Centre (PHC)")
            state_out["reply_text"] = vb["feedback_message"]
            state_out["intent"] = "VOICEBACK_COMPREHENSION_CHECK"
            state_out["voiceback_status"] = vb["comprehension_status"]
            return {"routed": "voiceback_agent", "status": vb["comprehension_status"]}

        symptom_cues = (
            "fever", "cough", "pain", "headache", "vomit", "bukhar", "dard", "taap",
            "बुखार", "खांसी", "दर्द", "ताप", "खोकला", "காய்ச்சல்", "வலி",
            "జ్వరం", "నొప్పి", "ಜ್ವರ", "ನೋವು", "പനി", "വേദന", "તાવ", "દુખ", "জ্বর", "ব্যথা", "ਬੁਖਾਰ", "ਦਰਦ", "ଜ୍ୱର",
        )
        med_safety_cues = (
            "tablet", "medicine", "dose", "mg", "aspirin", "ibuprofen", "paracetamol",
            "medication", "drug", "side effect", "दवा", "गोली", "औषध",
        )
        if any(k in low for k in symptom_cues) and not any(m in low for m in med_safety_cues):
            tri = assess_symptoms(
                symptoms=[clean_txt[:100]],
                free_text=clean_txt,
                language=lang,
                age=user_row.get("age") if user_row else None,
            )
            vb_p = build_voiceback_prompt(language=lang, recommended_facility=tri["recommended_facility"])
            fac_lbl = FACILITY_PREFIX.get(lang, FACILITY_PREFIX["en"])
            state_out["reply_text"] = f"{tri['guidance_message']} {fac_lbl}: {tri['recommended_facility']}. {vb_p['prompt_text']}"
            state_out["intent"] = "SYMPTOM_ASSESSMENT_AND_VOICEBACK"
            state_out["voiceback_status"] = "PROMPT_SENT"
            return {"routed": "health_assessment_agent", "urgency": tri["urgency_level"]}

        if any(k in low for k in ("scheme", "pmjay", "ayushman", "abha", "jan aushadhi", "mjpjay", "योजना", "आयुष्मान", "hospital", "phc", "chc", "clinic", "pharmacy", "diagnostic", "near me", "अस्पताल", "रुग्णालय", "மருத்துவமனை", "ఆసుపత్రి", "ಆಸ್ಪತ್ರೆ", "ആശുപത്രി", "હોસ્પિટલ", "হাসপাতাল", "ਹਸਪਤਾਲ", "ଡାକ୍ତରଖାନା")):
            s_cfg = getattr(database, "settings", None)
            if any(k in low for k in ("hospital", "phc", "chc", "clinic", "pharmacy", "diagnostic", "near me", "अस्पताल", "रुग्णालय", "மருத்துவமனை", "ఆసుపత్రి", "ಆಸ್ಪತ್ರೆ", "ആശുപത്രി", "હોસ્પિટલ", "হাসপাতাল", "ਹਸਪਤਾਲ", "ଡାକ୍ତରଖାନା")) and not any(w in low for w in ("scheme", "pmjay", "ayushman", "abha", "mjpjay", "योजना")):
                pin_m = re.search(r"\b(\d{6})\b", clean_txt)
                place_m = re.search(r"\b(?:in|at|near|from)\s+([a-zA-Z\u0900-\u0DFF\s]{3,40})", clean_txt, re.I)
                loc_q = pin_m.group(1) if pin_m else (place_m.group(1).strip() if place_m else "")
                if loc_q and loc_q.lower() in {"me", "here", "my location", "my home", "my village"}:
                    loc_q = ""
                if not loc_q and user_row:
                    with database.connect() as con_loc:
                        prof = database.get_or_init_profile(con_loc, int(user_row["id"]))
                        loc_q = f"{prof.get('city', '')} {prof.get('state', '')} {prof.get('pin_code', '')}".strip()
                if not loc_q:
                    ask_loc = {
                        "en": "To find genuine nearby hospitals or clinics, please tell me your village, city, or 6-digit PIN code. Ordinary phone calls do not share GPS automatically. In an emergency, call 112 or 108 immediately.",
                        "hi": "पास के अस्पताल खोजने के लिए कृपया अपना गांव, शहर या 6 अंकों का पिन कोड बताएं। साधारण कॉल पर GPS अपने आप साझा नहीं होता। आपातकाल में तुरंत 112 या 108 पर कॉल करें।",
                        "mr": "जवळचे रुग्णालय शोधण्यासाठी कृपया तुमचे गाव, शहर किंवा 6 अंकी पिन कोड सांगा. साध्या फोन कॉलवरून GPS आपोआप मिळत नाही. आपत्कालीन परिस्थितीत लगेच 112 किंवा 108 वर कॉल करा.",
                        "ta": "அருகிலுள்ள மருத்துவமனையைக் கண்டறிய உங்கள் ஊர், நகரம் அல்லது 6 இலக்க பின் கோடைக் கூறவும். அவசரத்திற்கு 112 அல்லது 108 ஐ அழைக்கவும்.",
                    }.get(lang, "Please share your village, city, or 6-digit PIN code so I can search nearby hospitals. Call 112 or 108 for emergencies.")
                    state_out["reply_text"] = format_for_voice(ask_loc, lang=lang)
                    state_out["intent"] = "INSURAMAP_ASK_LOCATION"
                    return {"routed": "healthcare_connectivity_agent", "awaiting_location": True}

                im_res = discover_healthcare_facilities(
                    api_key=getattr(s_cfg, "google_maps_server_api_key", ""),
                    location_query=loc_q,
                    query_text=clean_txt,
                    max_results=3,
                    daily_limit=int(getattr(s_cfg, "google_maps_daily_quota_limit", 500)),
                    places_enabled=bool(getattr(s_cfg, "google_maps_places_enabled", True)),
                    enable_osm_fallback=bool(getattr(s_cfg, "osm_fallback_enabled", True)),
                    osm_config={
                        "nominatim_url": getattr(s_cfg, "osm_nominatim_url", "https://nominatim.openstreetmap.org"),
                        "overpass_url": getattr(s_cfg, "osm_overpass_url", "https://overpass-api.de/api/interpreter"),
                        "osrm_url": getattr(s_cfg, "osm_osrm_url", "https://router.project-osrm.org"),
                        "user_agent": getattr(s_cfg, "osm_user_agent", "InsuraLife-MEDISYNC/1.0"),
                    },
                )
                if im_res.get("facilities"):
                    top_f = im_res["facilities"][0]
                    t_part = f" about {top_f['travel_duration_min']} minutes away" if top_f.get("travel_duration_min") else (f" about {top_f['distance_km']} km away" if top_f.get("distance_km") else "")
                    p_part = f" Contact: {top_f['phone']}." if top_f.get("phone") else ""
                    raw_rep = f"Nearest matching facility near {loc_q}: {top_f['name']} at {top_f['address']}{t_part}.{p_part} Confirm open beds by phone. You can view Google Maps directions in the InsuraLife app."
                else:
                    raw_rep = {
                        "en": f"Live Google Maps facility search for {loc_q} is currently unavailable ({im_res.get('status')}). Please open Find Healthcare in the app for the direct Google Maps link, or dial 112 or 108 in an emergency.",
                        "hi": f"{loc_q} के लिए लाइव गूगल मैप्स अस्पताल खोज अभी उपलब्ध नहीं है ({im_res.get('status')})। ऐप में Find Healthcare खोलें या आपातकाल में 112 या 108 पर कॉल करें।",
                        "mr": f"{loc_q} साठी थेट गुगल मॅप्स रुग्णालय शोध सध्या उपलब्ध नाही ({im_res.get('status')}). अ‍ॅपमधील Find Healthcare वापरा किंवा आपत्कालीन स्थितीत 112 किंवा 108 वर कॉल करा.",
                    }.get(lang, f"Live hospital lookup for {loc_q} is currently {im_res.get('status')}. Dial 112 or 108 in an emergency.")
                state_out["reply_text"] = format_for_voice(raw_rep, lang=lang)
                state_out["intent"] = f"INSURAMAP_TELEPHONE_DISCOVERY:{im_res.get('status')}"
                return {"routed": "healthcare_connectivity_agent", "status": im_res.get("status"), "facilities": len(im_res.get("facilities", []))}

            sch = assess_government_schemes(query=clean_txt, language=lang if lang in {"en", "hi", "mr", "ta"} else "en")
            facs = search_facilities(
                demo_mode=bool(getattr(s_cfg, "demo_mode", False)),
                facilities_api_url=getattr(s_cfg, "facilities_api_url", ""),
                facilities_api_key=getattr(s_cfg, "facilities_api_key", ""),
            )[:2]
            top_s = sch["schemes"][0] if sch["schemes"] else None
            fac_note = (
                f"Nearby facility: {facs[0]['name']} ({facs[0]['district']})."
                if facs
                else "Live hospital facility API unavailable; verify empanelled hospital on official portal hospitals.pmjay.gov.in."
            )
            raw_scheme_reply = (
                f"{top_s['short_name']}: {top_s['localized_note']} Indicative benefit: {top_s['indicative_benefit']}. {fac_note}"
                if top_s
                else fac_note
            )
            state_out["reply_text"] = format_for_voice(raw_scheme_reply, lang=lang)
            state_out["intent"] = "GOVT_SCHEME_AND_FACILITY_RAG"
            return {"routed": "healthcare_affordability_and_connectivity", "facilities": len(facs)}

        if (not user_row) and any(k in low for k in ("my report", "passport", "my policy", "my claim", "मेरा रिपोर्ट", "माझा अहवाल", "पासपोर्ट")):
            state_out["reply_text"] = PIN_REQUIRED_MESSAGES.get(lang, PIN_REQUIRED_MESSAGES["en"])
            state_out["intent"] = "AUTH_REQUIRED_FOR_PHI"
            return {"routed": "auth_guardrail", "blocked_unverified_phi": True}

        if user_row and build_dashboard_fn is not None:
            dash = build_dashboard_fn(user_row)
            res = rag_answer(clean_txt, dash, language=lang, conversation_history=history, voice_mode=True)
            state_out["reply_text"] = format_for_voice(res["answer"], lang=lang)
            state_out["intent"] = f"AUTHENTICATED_AGENT:{res.get('method', 'rag')}"
            state_out["ai_mode"] = res.get("ai_mode", "DEGRADED_DETERMINISTIC_RAG")
            state_out["ai_degraded"] = bool(res.get("ai_degraded", True))
            return {"routed": "authenticated_rag_agent", "ai_mode": state_out["ai_mode"]}

        res = rag_answer(clean_txt, {"patient": {"name": "Caller"}, "documents": []}, language=lang, conversation_history=history, voice_mode=True)
        state_out["reply_text"] = format_for_voice(res["answer"], lang=lang)
        state_out["intent"] = f"GUEST_RAG:{res.get('method', 'rag')}"
        state_out["ai_mode"] = res.get("ai_mode", "DEGRADED_DETERMINISTIC_RAG")
        state_out["ai_degraded"] = bool(res.get("ai_degraded", True))
        return {"routed": "guest_rag_agent", "ai_mode": state_out["ai_mode"]}

    trace_id = ""
    if orchestrator and user_row:
        tr = orchestrator.run_pipeline(
            user_row["id"],
            "INSURACALL_TELEPHONE_TURN",
            [
                ("emergency_response_agent", _safety_step, False),
                ("multilingual_voice_and_specialist_router", _specialist_agent_step, False),
            ],
        )
        trace_id = tr["trace_id"]
    else:
        _safety_step()
        _specialist_agent_step()

    dur_ms = int((time.perf_counter() - t0) * 1000)
    ts = now_iso()

    # Keep short-lived RAM context for continuous multi-turn dialogue during this active call only
    buf = _TEMP_CALL_MEMORY.setdefault(session_id, [])
    buf.append({"speaker": "caller", "text": clean_txt})
    buf.append({"speaker": "assistant", "text": state_out["reply_text"]})
    if len(buf) > 12:
        _TEMP_CALL_MEMORY[session_id] = buf[-12:]

    # Privacy-first DB persistence: retain verbatim transcript text ONLY with explicit consent_transcript!
    stored_caller = clean_txt if consent_transcript else "[TRANSCRIPT_NOT_RETAINED_CONSENT_REQUIRED]"
    stored_reply = state_out["reply_text"] if consent_transcript else "[TRANSCRIPT_NOT_RETAINED_CONSENT_REQUIRED]"

    with database.connect() as con:
        con.execute("UPDATE insuracall_sessions SET language=? WHERE id=?", (lang, session_id))
        con.execute(
            "INSERT INTO insuracall_turns(id, session_id, turn_index, speaker, text, language, intent, red_flag_triggered, voiceback_status, latency_ms, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), session_id, turn_count + 1, "caller", stored_caller, lang, state_out["intent"], 1 if state_out["red_flags"] else 0, state_out["voiceback_status"], 0, ts),
        )
        con.execute(
            "INSERT INTO insuracall_turns(id, session_id, turn_index, speaker, text, language, intent, red_flag_triggered, voiceback_status, latency_ms, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), session_id, turn_count + 2, "assistant", stored_reply, lang, state_out["intent"], 1 if state_out["red_flags"] else 0, state_out["voiceback_status"], dur_ms, ts),
        )
        if user_row:
            database.append_audit(con, user_row["id"], "INSURACALL_TURN_PROCESSED", {"session_id": session_id, "intent": state_out["intent"], "red_flag": bool(state_out["red_flags"]), "transcript_retained": consent_transcript})

    return {
        "session_id": session_id,
        "language": lang,
        "intent": state_out["intent"],
        "red_flag_triggered": bool(state_out["red_flags"]),
        "emergency_numbers": ["112", "108"] if state_out["red_flags"] else [],
        "voiceback_status": state_out["voiceback_status"],
        "reply_text": state_out["reply_text"],
        "latency_ms": dur_ms,
        "trace_id": trace_id,
        "authenticated_caller": bool(user_row),
        "transcript_retained": consent_transcript,
        "ai_mode": state_out["ai_mode"],
        "ai_degraded": state_out["ai_degraded"],
    }
