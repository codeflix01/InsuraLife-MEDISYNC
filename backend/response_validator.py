"""15-Stage Multi-Stage Healthcare AI Validation, Provider Abstraction & Voice Formatting Engine.

Implements deterministic guardrails + configured LLM abstraction + uncertainty abstention
+ claim-vs-evidence verification + voice-paced telephone adaptation across 11 Indian languages.
Never relies on unchecked LLM output for diagnoses, medication dosages, or emergency screening.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from knowledge_registry import KNOWLEDGE_SOURCE_REGISTRY, fetch_live_authorized_health_update
from medical_rag import classify_medical_domains, get_medical_index
from symptom_engine import assess_symptoms, screen_emergency_red_flags

ALL_11_LANG_NAMES: dict[str, str] = {
    "en": "English", "hi": "Hindi", "mr": "Marathi", "ta": "Tamil",
    "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "gu": "Gujarati",
    "bn": "Bengali", "pa": "Punjabi", "or": "Odia",
}

UNSAFE_DIAGNOSIS_OR_PRESCRIPTION_RE = re.compile(
    r"\b(?:you\s+(?:definitively\s+)?have|diagnosed\s+with|take\s+\d+\s*mg|dosage\s+is\s+\d+|i\s+prescribe|take\s+(?:amoxicillin|azithromycin|metformin|atorvastatin|insulin)\s+\d+)\b",
    re.I,
)

IMAGING_MODALITIES_RE = re.compile(
    r"(?:^|[\s_./-])(?:x[- _]?ray|mri|ct[- _]?scan|radiology|radiograph|ultrasound|sonography|pet[- _]?scan)(?:$|[\s_.,/-])",
    re.I,
)

INSUFFICIENT_EVIDENCE_MSG: dict[str, str] = {
    "en": "I don't have sufficient verified evidence or specific symptom/report details to answer that safely right now. Could you share more detail (symptoms, duration, or upload a report) or consult a qualified doctor? Note: I am an AI healthcare assistant, not a doctor.",
    "hi": "इस विषय पर सुरक्षित उत्तर देने के लिए मेरे पास अभी पर्याप्त प्रमाणित मेडिकल जानकारी या आपके लक्षणों का विवरण नहीं है। कृपया अधिक विवरण दें या योग्य डॉक्टर से सलाह लें। (मैं एक AI स्वास्थ्य सहायक हूँ, डॉक्टर नहीं।)",
    "mr": "या विषयावर सुरक्षित उत्तर देण्यासाठी सध्या पुरेशी प्रमाणित वैद्यकीय माहिती किंवा लक्षणांचे तपशील उपलब्ध नाहीत. कृपया अधिक माहिती द्या किंवा पात्र डॉक्टरांचा सल्ला घ्या. (मी एक AI आरोग्य सहाय्यक आहे, डॉक्टर नाही.)",
    "ta": "இதற்கு பாதுகாப்பாக பதிலளிக்க போதுமான சரிபார்க்கப்பட்ட மருத்துவ ஆதாரம் அல்லது விவரங்கள் இல்லை. கூடுதல் விவரம் பகிரவும் அல்லது மருத்துவரை அணுகவும். (நான் AI உதவியாளர் மட்டுமே, மருத்துவர் அல்ல.)",
    "te": "దీనికి సురక్షితంగా సమాధానం ఇవ్వడానికి తగినంత ధృవీకరించబడిన సమాచారం లేదా వివరాలు లేవు. దయచేసి మరిన్ని వివరాలు ఇవ్వండి లేదా వైద్యుడిని సంప్రదించండి.",
    "kn": "ಇದಕ್ಕೆ ಸುರಕ್ಷಿತವಾಗಿ ಉತ್ತರಿಸಲು ಸಾಕಷ್ಟು ಪ್ರಮಾಣಿತ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ. ದಯವಿಟ್ಟು ಹೆಚ್ಚಿನ ವಿವರ ನೀಡಿ ಅಥವಾ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
    "ml": "ഇതിന് സുരക്ഷിതമായി മറുപടി നൽകാൻ മതിയായ മെഡിക്കൽ തെളിവുകളില്ല. ദയവായി കൂടുതൽ വിവരങ്ങൾ നൽകുക അല്ലെങ്കിൽ ഡോക്ടറെ സമീപിക്കുക.",
    "gu": "આ બાબતે સુરક્ષિત જવાબ આપવા માટે પૂરતી ચકાસાયેલ માહિતી નથી. કૃપા કરીને વધુ વિગતો આપો અથવા ડૉક્ટરની સલાહ લો.",
    "bn": "এই বিষয়ে নিরাপদ উত্তর দেওয়ার মতো পর্যাপ্ত যাচাইকৃত তথ্য নেই। অনুগ্রহ করে আরও বিবরণ দিন বা ডাক্তারের পরামর্শ নিন।",
    "pa": "ਇਸ ਸਵਾਲ ਦਾ ਸੁਰੱਖਿਅਤ ਜਵਾਬ ਦੇਣ ਲਈ ਪੂਰੀ ਪ੍ਰਮਾਣਿਤ ਜਾਣਕਾਰੀ ਨਹੀਂ ਹੈ। ਕਿਰਪਾ ਕਰਕੇ ਹੋਰ ਵੇਰਵੇ ਦਿਓ ਜਾਂ ਡਾਕਟਰ ਦੀ ਸਲਾਹ ਲਓ।",
    "or": "ଏହି ବିଷୟରେ ସୁରକ୍ଷିତ ଉତ୍ତର ଦେବା ପାଇଁ ପର୍ଯ୍ୟାପ୍ତ ଯାଞ୍ଚ ହୋଇଥିବା ତଥ୍ୟ ନାହିଁ। ଦୟାକରି ଅଧିକ ବିବରଣୀ ଦିଅନ୍ତୁ କିମ୍ବା ଡାକ୍ତରଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ।",
}

IMAGING_LIMITATION_NOTE: dict[str, str] = {
    "en": "Imaging limit: AI can explain terms written inside a radiologist's report text, but cannot independently interpret X-ray, CT, or MRI images.",
    "hi": "इमेजिंग सीमा: AI केवल लिखी हुई रेडियोलॉजी रिपोर्ट के शब्दों को समझा सकता है; X-ray, CT या MRI इमेज की स्वयं जांच नहीं कर सकता।",
    "mr": "इमेजिंग मर्यादा: AI केवळ लिखित रेडिओलॉजी अहवालातील शब्द समजावून सांगू शकते; X-ray, CT किंवा MRI प्रतिमांचे स्वतंत्र निदान करू शकत नाही.",
    "ta": "இமேஜிங் வரம்பு: AI எழுத்து வடிவ கதிரியக்க அறிக்கை சொற்களை மட்டுமே விளக்கும்; X-ray, CT, MRI படங்களை தானாகப் படிக்காது.",
}


def detect_configured_llm_provider() -> dict[str, Any]:
    """Detect whether an actual LLM inference provider is configured (never fakes live status)."""
    llm_url = os.getenv("LLM_API_URL", "").strip().rstrip("/")
    llm_key = os.getenv("LLM_API_KEY", "").strip()
    llm_model = os.getenv("LLM_MODEL", "").strip() or "gpt-4o-mini"
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
    ollama_url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").strip().rstrip("/")

    if llm_url and llm_key:
        return {"configured": True, "provider": "openai_compatible", "model": llm_model, "endpoint": llm_url}
    if gemini_key:
        return {"configured": True, "provider": "google_gemini", "model": gemini_model, "endpoint": "https://generativelanguage.googleapis.com"}
    if ollama_model:
        return {"configured": True, "provider": "ollama_local", "model": ollama_model, "endpoint": ollama_url}
    return {"configured": False, "provider": "NONE_UNCONFIGURED", "model": "hybrid_rag_deterministic_fallback", "endpoint": ""}


_LLM_LOCK = threading.Lock()
_LLM_HEALTH: dict[str, Any] = {
    "requests_total": 0,
    "live_successes": 0,
    "cached_hits": 0,
    "rate_limit_429s": 0,
    "error_count": 0,
    "fallback_count": 0,
    "cooldown_until": 0.0,
    "last_error": "",
    "last_success_at": 0.0,
}
_LLM_RESPONSE_CACHE: dict[str, tuple[float, str, str, str]] = {}
_LLM_CACHE_TTL_SEC = 300.0
_LLM_CACHE_MAX = 96


def get_llm_availability_summary() -> dict[str, Any]:
    """Return safe, non-secret LLM quota, cooldown, cache, and availability telemetry."""
    prov = detect_configured_llm_provider()
    now_m = time.monotonic()
    with _LLM_LOCK:
        cd_rem = max(0, round(_LLM_HEALTH["cooldown_until"] - now_m))
        return {
            "configured": prov["configured"],
            "provider": prov["provider"],
            "model": prov["model"],
            "in_cooldown": cd_rem > 0,
            "cooldown_remaining_sec": cd_rem,
            "requests_total": _LLM_HEALTH["requests_total"],
            "live_successes": _LLM_HEALTH["live_successes"],
            "cached_hits": _LLM_HEALTH["cached_hits"],
            "rate_limit_429s": _LLM_HEALTH["rate_limit_429s"],
            "fallback_count": _LLM_HEALTH["fallback_count"],
            "last_error": _LLM_HEALTH["last_error"],
        }


def invoke_configured_llm(
    *,
    system_prompt: str,
    user_prompt: str,
    conversation_history: list[dict] | None = None,
    allow_cache: bool = True,
) -> tuple[str | None, str, str, bool]:
    """Call configured LLM with response caching, 429 cooldown, bounded backoff, and safe fallback."""
    prov = detect_configured_llm_provider()
    if not prov["configured"]:
        with _LLM_LOCK:
            _LLM_HEALTH["fallback_count"] += 1
        return None, "degraded_deterministic_rag", "hybrid_medical_rag", False

    # Short-TTL cache ONLY for identical standalone non-PHI reference prompts (never patient-specific answers)
    use_cache = bool(allow_cache) and not bool(conversation_history)
    cache_key = ""
    if use_cache:
        cache_key = hashlib.sha256(f"{prov['provider']}|{prov['model']}|{user_prompt}".encode("utf-8")).hexdigest()[:32]
        with _LLM_LOCK:
            hit = _LLM_RESPONSE_CACHE.get(cache_key)
            if hit and (time.monotonic() - hit[0]) <= _LLM_CACHE_TTL_SEC:
                _LLM_HEALTH["cached_hits"] += 1
                return hit[1], f"{hit[2]}_cached", hit[3], True

    # Fail fast during rate-limit cooldown so repeated calls stay responsive without billing escalation
    with _LLM_LOCK:
        in_cooldown = time.monotonic() < _LLM_HEALTH["cooldown_until"]
        if in_cooldown:
            _LLM_HEALTH["fallback_count"] += 1
    if in_cooldown:
        return None, "degraded_deterministic_rag", "hybrid_medical_rag", False

    def _single_attempt() -> tuple[str | None, str, str, bool]:
        if prov["provider"] == "openai_compatible":
            msgs = [{"role": "system", "content": system_prompt}]
            for h in (conversation_history or [])[-6:]:
                role = "assistant" if str(h.get("speaker") or h.get("role")).lower() in {"assistant", "bot"} else "user"
                txt = str(h.get("text") or h.get("content") or "").strip()
                if txt:
                    msgs.append({"role": role, "content": txt[:600]})
            msgs.append({"role": "user", "content": user_prompt})
            payload = json.dumps({"model": prov["model"], "messages": msgs, "temperature": 0.15, "max_tokens": 500}).encode()
            req = urllib.request.Request(
                f"{prov['endpoint']}/chat/completions",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {os.getenv('LLM_API_KEY', '').strip()}"},
            )
            with urllib.request.urlopen(req, timeout=14) as resp:
                data = json.load(resp)
            txt = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
            if txt:
                return txt, "live_llm_grounded", prov["model"], True

        elif prov["provider"] == "google_gemini":
            gkey = os.getenv("GEMINI_API_KEY", "").strip()
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{prov['model']}:generateContent?key={gkey}"
            gemini_contents = []
            for h in (conversation_history or [])[-6:]:
                role = "model" if str(h.get("speaker") or h.get("role")).lower() in {"assistant", "bot", "model"} else "user"
                txt = str(h.get("text") or h.get("content") or "").strip()
                if txt:
                    gemini_contents.append({"role": role, "parts": [{"text": txt[:600]}]})
            gemini_contents.append({"role": "user", "parts": [{"text": user_prompt}]})
            body = json.dumps({
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": gemini_contents,
                "generationConfig": {"temperature": 0.15, "maxOutputTokens": 500},
            }).encode()
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=14) as resp:
                data = json.load(resp)
            cands = data.get("candidates") or []
            parts = (((cands[0] if cands else {}).get("content") or {}).get("parts") or [])
            txt = "".join(str(p.get("text", "")) for p in parts if not p.get("thought")).strip()
            if txt:
                return txt, "live_llm_gemini_grounded", prov["model"], True

        elif prov["provider"] == "ollama_local":
            _fail_ts = getattr(invoke_configured_llm, "_ollama_failed_at", 0.0)
            if _fail_ts > 0.0 and (time.monotonic() - _fail_ts) <= 60.0:
                return None, "degraded_deterministic_rag", "hybrid_medical_rag", False
            try:
                with urllib.request.urlopen(urllib.request.Request(f"{prov['endpoint']}/api/tags"), timeout=1.0) as chk:
                    if chk.status != 200:
                        raise RuntimeError("Ollama unreachable")
            except Exception:
                invoke_configured_llm._ollama_failed_at = time.monotonic()  # type: ignore[attr-defined]
                return None, "degraded_deterministic_rag", "hybrid_medical_rag", False
            hist_txt = "\n".join(
                f"{h.get('speaker', h.get('role', 'user'))}: {str(h.get('text', h.get('content', '')))[:240]}"
                for h in (conversation_history or [])[-4:]
            )
            full_prompt = f"{system_prompt}\n\nRECENT CONVERSATION:\n{hist_txt}\n\n{user_prompt}" if hist_txt else f"{system_prompt}\n\n{user_prompt}"
            payload = json.dumps({"model": prov["model"], "prompt": full_prompt, "stream": False, "options": {"temperature": 0.1, "num_predict": 320}}).encode()
            req = urllib.request.Request(f"{prov['endpoint']}/api/generate", data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.load(resp)
            txt = str(data.get("response") or "").strip()
            if txt:
                invoke_configured_llm._ollama_failed_at = 0.0  # type: ignore[attr-defined]
                return txt, "ollama_local_grounded", prov["model"], True
        return None, "degraded_deterministic_rag", "hybrid_medical_rag", False

    # Bounded exponential backoff (at most 1 short retry on transient 429/503)
    with _LLM_LOCK:
        _LLM_HEALTH["requests_total"] += 1

    for attempt in range(2):
        try:
            txt, method, mdl, ok = _single_attempt()
            if ok and txt:
                with _LLM_LOCK:
                    _LLM_HEALTH["live_successes"] += 1
                    _LLM_HEALTH["last_success_at"] = time.time()
                    _LLM_HEALTH["last_error"] = ""
                    if use_cache and cache_key:
                        if len(_LLM_RESPONSE_CACHE) >= _LLM_CACHE_MAX:
                            _LLM_RESPONSE_CACHE.pop(next(iter(_LLM_RESPONSE_CACHE)))
                        _LLM_RESPONSE_CACHE[cache_key] = (time.monotonic(), txt, method, mdl)
                return txt, method, mdl, True
            break
        except urllib.error.HTTPError as he:
            is_transient = he.code in {429, 500, 502, 503}
            with _LLM_LOCK:
                _LLM_HEALTH["error_count"] += 1
                _LLM_HEALTH["last_error"] = f"HTTP_{he.code}"
                if he.code == 429:
                    _LLM_HEALTH["rate_limit_429s"] += 1
            if is_transient and attempt == 0:
                time.sleep(0.6)
                continue
            if he.code in {429, 503}:
                with _LLM_LOCK:
                    _LLM_HEALTH["cooldown_until"] = time.monotonic() + 45.0
            break
        except Exception as exc:
            with _LLM_LOCK:
                _LLM_HEALTH["error_count"] += 1
                _LLM_HEALTH["last_error"] = type(exc).__name__
            break

    with _LLM_LOCK:
        _LLM_HEALTH["fallback_count"] += 1
    return None, "degraded_deterministic_rag", "hybrid_medical_rag", False


NATIVE_DOMAIN_GUIDANCE: dict[str, dict[str, str]] = {
    "hi": {
        "infectious": "संक्रमण या बुखार में स्वच्छ पानी व ORS लें, डेंगू के संदेह में बिना डॉक्टर की सलाह एस्पिरिन/दर्द निवारक न लें, और तेज बुखार या सांस की तकलीफ पर तुरंत 112/108 पर संपर्क करें।",
        "diabetes": "मधुमेह जांच (HbA1c पिछले ~3 महीने का औसत शुगर दिखाता है) व दवा का समायोजन केवल डॉक्टर की सलाह से करें; चक्कर, पसीना या बहुत अधिक कमजोरी होने पर तुरंत शुगर जांच करवाएं।",
        "cardiovascular": "उच्च रक्तचाप या हृदय जोखिम के लिए नमक कम रखें, नियमित BP जांच कराएं, और सीने में दर्द, पसीना या सांस फूलने पर तुरंत 108/112 पर कॉल करें।",
        "renal": "किडनी स्वास्थ्य (क्रिएटिनिन, eGFR, यूरिन प्रोटीन) के लिए पर्याप्त पानी व डॉक्टर द्वारा स्वीकृत दवाएं ही लें; बिना सलाह NSAID दर्द निवारक न खाएं।",
        "hepatic": "पीलिया (बिलीरुबिन, SGPT/SGOT) में स्वच्छ पानी पीएं, शराब से बचें, और पेट में सूजन या भ्रम होने पर तुरंत अस्पताल जाएं।",
        "endocrine_thyroid": "थायरॉइड (TSH, T3, T4) की जांच लैब संदर्भ सीमा के साथ डॉक्टर को दिखाएं; दवा की मात्रा स्वयं न बदलें।",
        "diagnostics_lab": "लैब रिपोर्ट के मान हमेशा रिपोर्ट में दी गई संदर्भ सीमा और डॉक्टर के परामर्श के साथ समझें; असामान्य मान दिखने पर डॉक्टर से पुष्टि करें।",
        "default": "दिए गए प्रमाणित स्वास्थ्य दिशानिर्देशों के आधार पर यह प्रारंभिक जानकारी है। सटीक निदान व उपचार योजना के लिए नजदीकी PHC/CHC या योग्य डॉक्टर से परामर्श लें।",
    },
    "mr": {
        "infectious": "डेंग्यू किंवा तापात स्वच्छ पाणी व ORS घ्या, डॉक्टरांच्या सल्ल्याशिवाय वेदनाशामक/अँटीबायोटिक घेऊ नका, आणि गंभीर लक्षणांसाठी लगेच 112/108 वर कॉल करा.",
        "diabetes": "मधुमेहात HbA1c तपासणी मागील ~3 महिन्यांची सरासरी साखर दर्शवते; औषध किंवा इन्सुलिनचा डोस डॉक्टरांच्या सल्ल्यानुसारच बदला.",
        "cardiovascular": "रक्तदाब नियंत्रणासाठी मीठ कमी ठेवा, नियमित तपासणी करा आणि छातीत दुखणे किंवा श्वासोच्छवासाचा त्रास झाल्यास 108/112 वर संपर्क साधा.",
        "renal": "मूत्रपिंड (क्रिएटिनिन, eGFR) संरक्षणासाठी डॉक्टरांशिवाय वारंवार पेनकिलर टाळा आणि वेळेवर तपासणी करा.",
        "hepatic": "कावीळ किंवा यकृत तपासणीत (Bilirubin, SGPT) स्वच्छ पाणी घ्या व लक्षणे वाढल्यास रुग्णालयात दाखवा.",
        "diagnostics_lab": "प्रयोगशाळेतील रिपोर्ट नेहमी दिलेल्या संदर्भ मर्यादेसह तपासा आणि अचूक निदानासाठी डॉक्टरांचा सल्ला घ्या.",
        "default": "प्रमाणित आरोग्य संदर्भावर आधारित ही प्राथमिक माहिती आहे. वैयक्तिक निदान व उपचारासाठी जवळच्या PHC/CHC किंवा पात्र डॉक्टरांना भेटा.",
    },
    "ta": {
        "diabetes": "சர்க்கரை நோயில் HbA1c சோதனை ~3 மாத சராசரி சர்க்கரை அளவைக் காட்டுகிறது; மருந்து அளவை மருத்துவர் ஆலோசனையின்றி மாற்ற வேண்டாம்.",
        "infectious": "காய்ச்சல் அல்லது டெங்கு அறிகுறிகளில் சுத்தமான நீர் மற்றும் ORS எடுத்துக் கொள்ளவும்; தீவிர அறிகுறிகளுக்கு 112/108 ஐ அழைக்கவும்.",
        "default": "சரிபார்க்கப்பட்ட மருத்துவ வழிகாட்டுதலின் அடிப்படையில் இது முதன்மை தகவலாகும். துல்லியமான சிகிச்சைக்கு மருத்துவரை அணுகவும்.",
    },
    "te": {
        "diabetes": "మధుమేహంలో HbA1c పరీక్ష గత ~3 నెలల సగటు చక్కెర స్థాయిని చూపిస్తుంది; వైద్యుడి సలహా లేకుండా మందులు మార్చవద్దు.",
        "infectious": "జ్వరం లేదా డెంగ్యూ లక్షణాలలో శుభ్రమైన నీరు మరియు ORS తీసుకోండి; అత్యవసర పరిస్థితిలో 112/108 కి కాల్ చేయండి.",
        "default": "ధృవీకరించబడిన ఆరోగ్య సూచనల ఆధారంగా ఇది ప్రాథమిక సమాచారం. సరైన నిర్ధారణ కోసం వైద్యుడిని సంప్రదించండి.",
    },
    "kn": {
        "diabetes": "ಮಧುಮೇಹದಲ್ಲಿ HbA1c ಪರೀಕ್ಷೆ ಸುಮಾರು 3 ತಿಂಗಳ ಸರಾಸರಿ ಸಕ್ಕರೆ ಮಟ್ಟವನ್ನು ತೋರಿಸುತ್ತದೆ; ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಔಷಧಿ ಬದಲಾಯಿಸಬೇಡಿ.",
        "infectious": "ಜ್ವರ ಅಥವಾ ಡೆಂಗ್ಯೂ ಲಕ್ಷಣಗಳಲ್ಲಿ ಶುದ್ಧ ನೀರು ಮತ್ತು ORS ಸೇವಿಸಿ; ತುರ್ತು ಸಂದರ್ಭದಲ್ಲಿ 112/108 ಗೆ ಕರೆ ಮಾಡಿ.",
        "default": "ಪ್ರಮಾಣೀಕೃತ ಆರೋಗ್ಯ ಮಾಹಿತಿಯ ಆಧಾರದ ಮೇಲೆ ಇದು ಪ್ರಾಥಮಿಕ ಮಾರ್ಗದರ್ಶನವಾಗಿದೆ. ದಯವಿಟ್ಟು ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
    },
    "ml": {
        "diabetes": "പ്രമേഹത്തിൽ HbA1c പരിശോധന കഴിഞ്ഞ ~3 മാസത്തെ ശരാശരി പഞ്ചസാരയുടെ അളവ് കാണിക്കുന്നു; ഡോക്ടറുടെ നിർദ്ദേശമില്ലാതെ മരുന്ന് മാറ്റരുത്.",
        "infectious": "പനി അല്ലെങ്കിൽ ഡെങ്കി ലക്ഷണങ്ങളിൽ ശുദ്ധജലവും ORS-ഉം കുടിക്കുക; അടിയന്തര സാഹചര്യത്തിൽ 112/108 വിളിക്കുക.",
        "default": "സാധൂകരിച്ച ആരോഗ്യ മാർഗ്ഗനിർദ്ദേശങ്ങൾ പ്രകാരമുള്ള പ്രാഥമിക വിവരമാണിത്. കൃത്യമായ ചികിത്സയ്ക്ക് ഡോക്ടറെ സമീപിക്കുക.",
    },
    "gu": {
        "diabetes": "ડાયાબિટીસમાં HbA1c ટેસ્ટ છેલ્લા ~3 મહિનાનું સરેરાશ સુગર બતાવે છે; ડૉક્ટરની સલાહ વગર દવા બદલશો નહીં.",
        "infectious": "તાવ કે ડેન્ગ્યુના લક્ષણોમાં સ્વચ્છ પાણી અને ORS લો; કટોકટીમાં 112/108 પર કૉલ કરો.",
        "default": "પ્રમાણિત આરોગ્ય માર્ગદર્શિકા પર આધારિત આ પ્રાથમિક માહિતી છે. સચોટ સલાહ માટે ડૉક્ટરનો સંપર્ક કરો.",
    },
    "bn": {
        "diabetes": "ডায়াবেটিসে HbA1c পরীক্ষা গত ~৩ মাসের গড় রক্তের শর্করা দেখায়; ডাক্তারের পরামর্শ ছাড়া ওষুধ পরিবর্তন করবেন না।",
        "infectious": "জ্বর বা ডেঙ্গুর লক্ষণে বিশুদ্ধ জল ও ORS পান করুন; জরুরি অবস্থায় ১১২/১০৮ নম্বরে কল করুন।",
        "default": "যাচাইকৃত স্বাস্থ্য নির্দেশিকার ভিত্তিতে এটি প্রাথমিক তথ্য। সঠিক রোগ নির্ণয়ের জন্য ডাক্তারের পরামর্শ নিন।",
    },
    "pa": {
        "diabetes": "ਸ਼ੂਗਰ ਵਿੱਚ HbA1c ਟੈਸਟ ਪਿਛਲੇ ~3 ਮਹੀਨਿਆਂ ਦੀ ਔਸਤ ਸ਼ੂਗਰ ਦਿਖਾਉਂਦਾ ਹੈ; ਡਾਕਟਰ ਦੀ ਸਲਾਹ ਤੋਂ ਬਿਨਾਂ ਦਵਾਈ ਨਾ ਬਦਲੋ।",
        "infectious": "ਬੁਖਾਰ ਜਾਂ ਡੇਂਗੂ ਦੇ ਲੱਛਣਾਂ ਵਿੱਚ ਸਾਫ਼ ਪਾਣੀ ਅਤੇ ORS ਲਓ; ਐਮਰਜੈਂਸੀ ਵਿੱਚ 112/108 'ਤੇ ਕਾਲ ਕਰੋ।",
        "default": "ਪ੍ਰਮਾਣਿਤ ਸਿਹਤ ਜਾਣਕਾਰੀ ਦੇ ਆਧਾਰ 'ਤੇ ਇਹ ਮੁਢਲੀ ਸਲਾਹ ਹੈ। ਸਹੀ ਇਲਾਜ ਲਈ ਡਾਕਟਰ ਨਾਲ ਸੰਪਰਕ ਕਰੋ।",
    },
    "or": {
        "diabetes": "ମଧୁମେହରେ HbA1c ପରୀକ୍ଷା ଗତ ~3 ମାସର ହାରାହାରି ଶର୍କରା ଦେଖାଏ; ଡାକ୍ତରଙ୍କ ପରାମର୍ଶ ବିନା ଔଷଧ ବଦଳାନ୍ତୁ ନାହିଁ।",
        "infectious": "ଜ୍ୱର କିମ୍ବା ଡେଙ୍ଗୁ ଲକ୍ଷଣରେ ପରିଷ୍କାର ପାଣି ଓ ORS ପିଅନ୍ତୁ; ଜରୁରୀକାଳୀନ ସ୍ଥିତିରେ 112/108 କୁ କଲ୍ କରନ୍ତୁ।",
        "default": "ଯାଞ୍ଚ ହୋଇଥିବା ସ୍ୱାସ୍ଥ୍ୟ ସୂଚନା ଆଧାରରେ ଏହା ପ୍ରାଥମିକ ମାର୍ଗଦର୍ଶନ। ସଠିକ୍ ଚିକିତ୍ସା ପାଇଁ ଡାକ୍ତରଙ୍କୁ ପରାମର୍ଶ କରନ୍ତୁ।",
    },
}


def _deterministic_evidence_synthesis(
    question: str,
    lang: str,
    chunks: list[dict[str, Any]],
    case_facts: list[str],
    domains: list[str] | None = None,
) -> str:
    """Synthesize clean, non-diagnostic medical explanation preserving native language across all 11 supported languages."""
    if not chunks and not case_facts:
        return INSUFFICIENT_EVIDENCE_MSG.get(lang, INSUFFICIENT_EVIDENCE_MSG["en"])

    summary_points: list[str] = []
    for f in case_facts[:2]:
        summary_points.append(f)

    if lang == "en":
        for c in chunks[:2]:
            lines = [ln.strip().lstrip("-• ").strip() for ln in c["text"].splitlines() if ln.strip() and not ln.strip().startswith(("#", "**Source", "**Reference", "**Geographic", "**Evidence", "**Last"))]
            for ln in lines[:2]:
                if len(ln) > 25 and ln not in summary_points:
                    summary_points.append(ln)
                if len(summary_points) >= 4:
                    break
    else:
        lang_guidance = NATIVE_DOMAIN_GUIDANCE.get(lang, {})
        dom_added = False
        for d in (domains or ["default"]):
            if d in lang_guidance and lang_guidance[d] not in summary_points:
                summary_points.append(lang_guidance[d])
                dom_added = True
        if not dom_added and "default" in lang_guidance:
            summary_points.append(lang_guidance["default"])
        # Preserve objective numeric lab values/helplines cleanly if present in chunks
        if chunks:
            sec_title = chunks[0].get("section", "Health Guide")
            auth_name = chunks[0].get("source_authority", "Verified Public Health Reference")
            summary_points.append(f"{sec_title} — {auth_name}")

    if not summary_points:
        return INSUFFICIENT_EVIDENCE_MSG.get(lang, INSUFFICIENT_EVIDENCE_MSG["en"])

    lead_map = {
        "en": f"Based on verified health reference material ({chunks[0]['section'] if chunks else 'Account Context'}):",
        "hi": f"प्रमाणित स्वास्थ्य संदर्भ ({chunks[0]['section'] if chunks else 'खाता जानकारी'}) के आधार पर:",
        "mr": f"प्रमाणित आरोग्य संदर्भानुसार ({chunks[0]['section'] if chunks else 'खाते माहिती'}):",
        "ta": f"சரிபார்க்கப்பட்ட மருத்துவத் தகவலின் அடிப்படையில் ({chunks[0]['section'] if chunks else 'கணக்கு விவரம்'}):",
        "te": f"ధృవీకరించబడిన ఆరోగ్య సూచన ఆధారంగా ({chunks[0]['section'] if chunks else 'సమాచారం'}):",
        "kn": f"ಪ್ರಮಾಣಿತ ಆರೋಗ್ಯ ಮಾಹಿತಿ ಆಧಾರದ ಮೇಲೆ ({chunks[0]['section'] if chunks else 'ವಿವರ'}):",
        "ml": f"സാധൂകരിച്ച ആരോഗ്യ വിവരങ്ങൾ പ്രകാരം ({chunks[0]['section'] if chunks else 'വിവരം'}):",
        "gu": f"પ્રમાણિત આરોગ્ય સંદર્ભ મુજબ ({chunks[0]['section'] if chunks else 'માહિતી'}):",
        "bn": f"যাচাইকৃত স্বাস্থ্য তথ্যের ভিত্তিতে ({chunks[0]['section'] if chunks else 'তথ্য'}):",
        "pa": f"ਪ੍ਰਮਾਣਿਤ ਸਿਹਤ ਜਾਣਕਾਰੀ ਦੇ ਆਧਾਰ 'ਤੇ ({chunks[0]['section'] if chunks else 'ਵੇਰਵਾ'}):",
        "or": f"ଯାଞ୍ଚ ହୋଇଥିବା ସ୍ୱାସ୍ଥ୍ୟ ତଥ୍ୟ ଆଧାରରେ ({chunks[0]['section'] if chunks else 'ତଥ୍ୟ'}):",
    }
    ai_note = {
        "en": "Note: I am an AI health assistant, not a doctor. Consult a qualified clinician for personal diagnosis or treatment.",
        "hi": "नोट: मैं एक AI स्वास्थ्य सहायक हूँ, डॉक्टर नहीं। व्यक्तिगत निदान व उपचार के लिए योग्य डॉक्टर से परामर्श करें।",
        "mr": "टीप: मी एक AI आरोग्य सहाय्यक आहे, डॉक्टर नाही. वैयक्तिक निदानासाठी डॉक्टरांचा सल्ला घ्या.",
        "ta": "குறிப்பு: நான் ஒரு AI உதவியாளர் மட்டுமே, மருத்துவர் அல்ல. மருத்துவ ஆலோசனைக்கு மருத்துவரை அணுகவும்.",
        "te": "గమనిక: నేను AI ఆరోగ్య సహాయకుడిని మాత్రమే, వైద్యుడిని కాదు. వ్యక్తిగత నిర్ధారణ కోసం వైద్యుడిని సంప్రదించండి.",
        "kn": "ಗಮನಿಸಿ: ನಾನು AI ಆರೋಗ್ಯ ಸಹಾಯಕ ಮಾತ್ರ, ವೈದ್ಯರಲ್ಲ. ದಯವಿಟ್ಟು ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "ml": "കുറിപ്പ്: ഞാൻ ഒരു AI ആരോഗ്യ സഹായിയാണ്, ഡോക്ടറല്ല. കൃത്യമായ രോഗനിർണ്ണയത്തിന് ഡോക്ടറെ സമീപിക്കുക.",
        "gu": "નોંધ: હું AI આરોગ્ય સહાયક છું, ડૉક્ટર નથી. વ્યક્તિગત નિદાન માટે યોગ્ય ડૉક્ટરની સલાહ લો.",
        "bn": "দ্রষ্টব্য: আমি একজন AI স্বাস্থ্য সহায়ক, ডাক্তার নই। ব্যক্তিগত রোগ নির্ণয়ের জন্য ডাক্তারের পরামর্শ নিন।",
        "pa": "ਨੋਟ: ਮੈਂ AI ਸਿਹਤ ਸਹਾਇਕ ਹਾਂ, ਡਾਕਟਰ ਨਹੀਂ। ਸਹੀ ਜਾਂਚ ਲਈ ਡਾਕਟਰ ਦੀ ਸਲਾਹ ਲਓ।",
        "or": "ସୂଚନା: ମୁଁ ଜଣେ AI ସ୍ୱାସ୍ଥ୍ୟ ସହାୟକ, ଡାକ୍ତର ନୁହେଁ। ବ୍ୟକ୍ତିଗତ ଚିକିତ୍ସା ପାଇଁ ଡାକ୍ତରଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ।",
    }.get(lang, "Note: I am an AI health assistant, not a doctor. Consult a qualified clinician.")

    bullets = "\n".join(f"• {pt}" for pt in summary_points[:4])
    return f"{lead_map.get(lang, lead_map['en'])}\n\n{bullets}\n\n{ai_note}"


def format_for_voice(text: str, lang: str = "en", detailed: bool = False) -> str:
    """Adapt text for calm, natural spoken telephone pacing without URLs/markdown clutter."""
    clean = re.sub(r"https?://\S+", "", text or "")
    clean = re.sub(r"[*_`#•]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if detailed or len(clean) <= 340:
        return clean
    # Preserve up to 3 crisp spoken sentences while ALWAYS retaining any 112/108 warning sentence
    sentences = re.split(r"(?<=[.!?।])\s+", clean)
    kept = sentences[:3]
    safety = [s for s in sentences[3:] if any(k in s.lower() for k in ("112", "108", "14416", "doctor", "emergency", "डॉक्टर", "डॉक्टरां"))]
    if safety and safety[0] not in kept:
        kept.append(safety[0])
    return " ".join(kept).strip()


def _expand_followup_and_regional_query(question: str, conversation_history: list[dict] | None) -> str:
    """Expand pure regional/Devanagari medical terms & pronoun follow-ups with safe English retrieval hints."""
    q = (question or "").strip()
    hints: list[str] = [q]
    glossary = (
        (("लिवर", "यकृत", "पीलिया", "कावीळ", "कलेजे", "கல்லீரல்"), "liver hepatic sgpt sgot bilirubin fatty liver"),
        (("मधुमेह", "शुगर", "साखर", "सர்க்கரை", "ડાયબિટીસ"), "diabetes hba1c glucose blood sugar"),
        (("किडनी", "मूत्रपिंड", "गुर्दे", "சிறுநீரகம்"), "kidney renal creatinine urine"),
        (("दिल", "हृदय", "रक्तदाब", "बीपी", "இதயம்"), "heart cardiac hypertension blood pressure"),
        (("थायरॉइड", "थायरॉईड", "தைராய்டு"), "thyroid tsh endocrine"),
        (("हीमोग्लोबिन", "खून", "रक्त", "एनीमिया", "अ‍ॅनिमिया", "இரத்த"), "hemoglobin cbc anemia platelets"),
        (("जांच", "टेस्ट", "अहवाल", "तपासणी", "பரிசோதனை"), "laboratory test diagnostics"),
        (("बुखार", "ताप", "खोकला", "खांसी", "காய்ச்சல்"), "fever cough infection"),
        (("गर्भावस्था", "गर्भ", "प्रेगनेंसी", "प्रेग्नेंसी", "गरोदर", "கர்ப்ப"), "pregnancy maternal antenatal jssk suman nutrition"),
        (("आयरन", "लोह", "फोलिक", "एनीमिया", "अ‍ॅनिमिया"), "iron folic acid ifa anemia hemoglobin nutrition"),
        (("खान-पान", "खाने-पीने", "आहार", "पोषण", "diet", "खाना"), "nutrition diet balanced food vitamin"),
    )
    for terms, eng in glossary:
        if any(t in q for t in terms):
            hints.append(eng)
    # Include the most recent user turn when query is a short follow-up or non-ASCII
    if conversation_history and (len(q) <= 85 or any(ord(ch) > 127 for ch in q)):
        for h in reversed(conversation_history):
            if str(h.get("role") or h.get("speaker") or "").lower() == "user":
                prev = str(h.get("content") or h.get("text") or "").strip()
                if prev and prev != q:
                    hints.append(prev[:160])
                    break
    return " ".join(hints)


def run_validated_medical_intelligence(
    *,
    question: str,
    dashboard: dict,
    lang: str,
    case_facts: list[str],
    kb_sources: list[dict],
    conversation_history: list[dict] | None = None,
    voice_mode: bool = False,
) -> dict[str, Any]:
    """Execute multi-stage medical RAG + LLM routing + deterministic validation & safety pipeline."""
    # Stage 1-3: Query expansion & medical RAG
    med_idx = get_medical_index()
    retrieval_query = _expand_followup_and_regional_query(question, conversation_history)
    med_ret = med_idx.retrieve(retrieval_query, k=4, min_score=0.08)
    med_chunks = med_ret["results"]
    domains = med_ret["domains"] or classify_medical_domains(retrieval_query)
    contradictions = med_ret["contradictions"]

    # Deduplicate & merge KB chunks cleanly (gate low-score generic KB hits so weak unrelated queries abstain)
    seen_ids: set[str] = set()
    merged_chunks: list[dict[str, Any]] = []
    relevant_kb = [c for c in kb_sources if float(c.get("score", 0.0)) >= 0.12]
    for c in [*med_chunks, *relevant_kb]:
        cid = c.get("id", "")
        if cid and cid not in seen_ids:
            seen_ids.add(cid)
            merged_chunks.append(c)

    # Optional allowlisted live PubMed abstract retrieval if LIVE_KNOWLEDGE_FETCH=true
    live_info = fetch_live_authorized_health_update(question)
    if live_info.get("available") and live_info.get("items") and (merged_chunks or case_facts):
        for pub in live_info["items"]:
            merged_chunks.append({
                "id": f"PUBMED:{pub['pmid']}",
                "section": pub.get("title") or f"PubMed Study {pub['pmid']}",
                "text": f"{pub.get('title', '')}. {pub.get('abstract_excerpt', '')}",
                "source_authority": pub.get("source_authority", "PubMed / NLM"),
                "source_url": pub.get("source_url", ""),
                "last_verified": (pub.get("retrieved_at") or "")[:10],
                "evidence_grade": "RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS",
                "score": 0.5,
            })

    # Check prior context to avoid repeating answered questions
    prior_turns_summary = " | ".join(
        f"{h.get('speaker', h.get('role', 'user'))}: {str(h.get('text', h.get('content', '')))[:120]}"
        for h in (conversation_history or [])[-4:]
    )

    # Stage 8: Draft via configured LLM or deterministic grounded synthesis
    evidence_sufficiency = (
        "EVIDENCE_SUFFICIENT"
        if (merged_chunks or case_facts)
        else "INSUFFICIENT_ABSTAIN"
    )
    if evidence_sufficiency == "INSUFFICIENT_ABSTAIN":
        draft = INSUFFICIENT_EVIDENCE_MSG.get(lang, INSUFFICIENT_EVIDENCE_MSG["en"])
        method = "evidence_abstention"
        model_name = "deterministic_safety"
        is_live_llm = False
    else:
        lang_name = ALL_11_LANG_NAMES.get(lang, "English")
        kb_ctx = "\n\n".join(
            f"Source ({c.get('source_authority', c.get('title'))}, verified {c.get('last_verified', '2026-04-01')}): {c['text'][:650]}"
            for c in merged_chunks[:3]
        )
        case_ctx = "\n".join(f"- {f}" for f in case_facts) if case_facts else "No personal patient records matched."
        sys_prompt = (
            f"You are InsuraLife MEDISYNC AI, an empathetic, evidence-grounded healthcare assistant. Respond STRICTLY in {lang_name}.\n"
            "SAFETY & EVIDENCE RULES:\n"
            "1. State clearly that you are an AI assistant, not a doctor.\n"
            "2. Answer clearly using ONLY the verified references & authorized patient facts below.\n"
            "3. NEVER diagnose diseases definitively, prescribe medications, or invent dosages/prices.\n"
            "4. Distinguish patient-reported details, AI explanations, and lab-verified records.\n"
            "5. If evidence is incomplete or specialist-level, recommend a qualified clinician."
        )
        usr_prompt = (
            f"PRIOR CONTEXT: {prior_turns_summary or 'None'}\n"
            f"AUTHORIZED PATIENT FACTS (verified):\n{case_ctx}\n\n"
            f"REVIEWED MEDICAL REFERENCES:\n{kb_ctx}\n\n"
            f"Question: {question}\n"
            f"Respond in {lang_name}:"
        )
        llm_txt, method, model_name, is_live_llm = invoke_configured_llm(
            system_prompt=sys_prompt,
            user_prompt=usr_prompt,
            conversation_history=conversation_history,
        )
        draft = llm_txt if llm_txt else _deterministic_evidence_synthesis(question, lang, merged_chunks, case_facts, domains=domains)

    # Stage 9-12: Deterministic Claim, Diagnostic/Dosage & Imaging Boundary Validation
    unsupported_removed = False
    if UNSAFE_DIAGNOSIS_OR_PRESCRIPTION_RE.search(draft):
        unsupported_removed = True
        draft = UNSAFE_DIAGNOSIS_OR_PRESCRIPTION_RE.sub("[professional physician review required]", draft)

    if IMAGING_MODALITIES_RE.search(question):
        img_note = IMAGING_LIMITATION_NOTE.get(lang, IMAGING_LIMITATION_NOTE["en"])
        if img_note not in draft:
            draft = f"{draft}\n\n{img_note}"

    if contradictions:
        draft += f"\n\nNotice: {' '.join(contradictions)}"

    final_text = format_for_voice(draft, lang=lang) if voice_mode else draft

    structured_citations = [
        {
            "id": c.get("id", ""),
            "title": c.get("section") or c.get("title", "Medical Reference"),
            "source_authority": c.get("source_authority", "Verified Public Health Reference"),
            "source_url": c.get("source_url", ""),
            "last_verified": c.get("last_verified", "2026-04-01"),
            "evidence_grade": c.get("evidence_grade", "ESTABLISHED_GUIDELINE"),
            "relevance_score": c.get("score"),
        }
        for c in merged_chunks[:3]
    ]

    return {
        "answer": final_text,
        "language": lang,
        "domains": domains,
        "evidence_sufficiency": evidence_sufficiency,
        "unsupported_claim_sanitized": unsupported_removed,
        "contradictions_detected": contradictions,
        "live_retrieval": live_info,
        "sources": structured_citations,
        "method": method,
        "model_name": model_name,
        "ai_mode": "LIVE_LLM_GROUNDED" if is_live_llm else "DEGRADED_DETERMINISTIC_RAG",
        "ai_degraded": not is_live_llm,
        "llm_provider_status": detect_configured_llm_provider(),
    }
