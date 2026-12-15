"""VoiceBack AI — Regional-Language Patient Understanding (Teach-Back) Verification Engine.

Generates simple, culturally clear teach-back prompts in EN / HI / MR / TA and
verifies whether the patient accurately recalls critical care instructions
(where to go, emergency warning signs, and follow-up/medicine steps).
"""
from __future__ import annotations
import re
from typing import Any


PROMPT_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "prompt": "To make sure this plan is clear: in your own words, which facility should you visit, what emergency sign means call 108 immediately, and what is your next step?",
        "simple_reexplain": "Simple summary: Visit {facility}. Call 108 immediately if chest pain or trouble breathing occurs. Carry your Health Passport and ask your doctor about generic medicines.",
    },
    "hi": {
        "prompt": "यह सुनिश्चित करने के लिए कि जानकारी स्पष्ट है: अपने शब्दों में बताइए—आपको किस अस्पताल/PHC जाना है, किस आपातकालीन संकेत पर तुरंत 108 कॉल करना है, और अगला कदम क्या है?",
        "simple_reexplain": "सरल सारांश: {facility} जाएं। सीने में दर्द या सांस की तकलीफ होने पर तुरंत 108 पर कॉल करें। अपना हेल्थ पासपोर्ट और रिपोर्ट साथ ले जाएं।",
    },
    "mr": {
        "prompt": "ही माहिती स्पष्ट झाली आहे का हे तपासण्यासाठी: तुमच्या शब्दांत सांगा—तुम्ही कोणत्या PHC/रुग्णालयात जाणार आहात, कोणते धोक्याचे लक्षण दिसल्यास ताबडतोब 108 वर कॉल कराल, आणि पुढचे पाऊल काय आहे?",
        "simple_reexplain": "सोपा सारांश: {facility} येथे जा. छातीत दुखणे किंवा श्वास घेण्यास त्रास झाल्यास लगेच 108 वर कॉल करा. तुमचे हेल्थ पासपोर्ट आणि अहवाल सोबत ठेवा.",
    },
    "ta": {
        "prompt": "இந்தத் தகவல் தெளிவாக உள்ளதா என்பதை உறுதிப்படுத்த: உங்கள் சொந்த வார்த்தைகளில் சொல்லுங்கள்—நீங்கள் எந்த மருத்துவமனை/PHC செல்ல வேண்டும், எந்த அவசர அறிகுறிக்கு 108 அழைக்க வேண்டும்?",
        "simple_reexplain": "எளிய சுருக்கம்: {facility} செல்லவும். நெஞ்சு வலி அல்லது மூச்சுத் திணறல் ஏற்பட்டால் உடனே 108 ஐ அழைக்கவும்.",
    },
    "te": {
        "prompt": "సమాచారం స్పష్టంగా ఉందో లేదో నిర్ధారించడానికి: మీరు ఏ PHC/ఆసుపత్రికి వెళ్ళాలి మరియు అత్యవసరమైతే ఏ నంబర్ (108/112) కు కాల్ చేయాలి?",
        "simple_reexplain": "సరళమైన సారాంశం: {facility} ని సందర్శించండి. అత్యవసర పరిస్థితిలో వెంటనే 108 కు కాల్ చేయండి.",
    },
    "kn": {
        "prompt": "ಮಾಹಿತಿ ಸ್ಪಷ್ಟವಾಗಿದೆ ಎಂದು ಖಚಿತಪಡಿಸಲು: ನೀವು ಯಾವ PHC/ಆಸ್ಪತ್ರೆಗೆ ಭೇಟಿ ನೀಡಬೇಕು ಮತ್ತು ತುರ್ತು ಸಂದರ್ಭದಲ್ಲಿ 108 ಗೆ ಕರೆ ಮಾಡುವ ಬಗ್ಗೆ ಹೇಳಿ.",
        "simple_reexplain": "ಸರಳ ಸಾರಾಂಶ: {facility} ಗೆ ಭೇಟಿ ನೀಡಿ. ತುರ್ತು ಲಕ್ಷಣಗಳಿದ್ದರೆ ತಕ್ಷಣ 108 ಗೆ ಕರೆ ಮಾಡಿ.",
    },
    "ml": {
        "prompt": "ഈ വിവരം വ്യക്തമാണോ എന്ന് ഉറപ്പാക്കാൻ: നിങ്ങൾ ഏത് ആശുപത്രി/PHC സന്ദർശിക്കണം, അടിയന്തര സാഹചര്യത്തിൽ 108 വിളിക്കേണ്ടതെപ്പോൾ എന്ന് പറയുക.",
        "simple_reexplain": "ലളിതമായ സംഗ്രഹം: {facility} സന്ദർശിക്കുക. അടിയന്തര ലക്ഷണമുണ്ടെങ്കിൽ ഉടൻ 108 വിളിക്കുക.",
    },
    "gu": {
        "prompt": "માહિતી સ્પષ્ટ છે તેની ખાતરી કરવા માટે: તમારા શબ્દોમાં કહો કે તમારે કઈ હોસ્પિટલ/PHC જવું જોઈએ અને કટોકટીમાં 108 પર ક્યારે કૉલ કરવો જોઈએ?",
        "simple_reexplain": "સરળ સારાંશ: {facility} ની મુલાકાત લો. છાતીમાં દુખાવો કે શ્વાસની તકલીફ હોય તો તરત 108 પર કૉલ કરો.",
    },
    "bn": {
        "prompt": "তথ্যটি স্পষ্ট হয়েছে তা নিশ্চিত করতে: নিজের ভাষায় বলুন—আপনাকে কোন PHC/হাসপাতালে যেতে হবে এবং জরুরি অবস্থায় কখন 108-এ কল করতে হবে?",
        "simple_reexplain": "সহজ সারসংক্ষেপ: {facility}-এ যান। জরুরি লক্ষণ দেখা দিলে সঙ্গে সঙ্গে 108-এ কল করুন।",
    },
    "pa": {
        "prompt": "ਇਹ ਯਕੀਨੀ ਬਣਾਉਣ ਲਈ ਕਿ ਜਾਣਕਾਰੀ ਸਪਸ਼ਟ ਹੈ: ਆਪਣੇ ਸ਼ਬਦਾਂ ਵਿੱਚ ਦੱਸੋ ਕਿ ਤੁਸੀਂ ਕਿਸ ਹਸਪਤਾਲ/PHC ਜਾਣਾ ਹੈ ਅਤੇ ਐਮਰਜੈਂਸੀ ਵਿੱਚ 108 'ਤੇ ਕਦੋਂ ਕਾਲ ਕਰਨੀ ਹੈ?",
        "simple_reexplain": "ਸੌਖਾ ਸਾਰ: {facility} ਜਾਓ। ਐਮਰਜੈਂਸੀ ਲੱਛਣ ਹੋਣ 'ਤੇ ਤੁਰੰਤ 108 'ਤੇ ਕਾਲ ਕਰੋ।",
    },
    "or": {
        "prompt": "ତଥ୍ୟ ସ୍ପଷ୍ଟ ଅଛି କି ନାହିଁ ନିଶ୍ଚିତ କରିବାକୁ: ଆପଣ କେଉଁ PHC/ହସ୍ପିଟାଲକୁ ଯିବେ ଏବଂ ଜରୁରୀକାଳୀନ ପରିସ୍ଥିତିରେ 108 କୁ କେବେ କଲ୍ କରିବେ କୁହନ୍ତୁ?",
        "simple_reexplain": "ସରଳ ସାରାଂଶ: {facility} କୁ ଯାଆନ୍ତୁ। ଜରୁରୀ ଲକ୍ଷଣ ଦେଖାଗଲେ ତୁରନ୍ତ 108 କୁ କଲ୍ କରନ୍ତୁ।",
    },
}

CONCEPT_KEYWORDS: dict[str, list[str]] = {
    "care_facility": [
        "phc", "chc", "hospital", "doctor", "clinic", "emergency", "centre", "center",
        "अस्पताल", "डॉक्टर", "केंद्र", "रुग्णालय", "डॉक्टर", "प्राथमिक", "மருத்துவமனை", "மருத்துவர்",
    ],
    "red_flag_action": [
        "108", "112", "chest", "breath", "bleeding", "ambulance", "emergency", "urgent", "immediately",
        "सीने", "सांस", "तुरंत", "आपात", "छातीत", "श्वास", "लगेच", "तात्काळ", "நெஞ்சு", "மூச்சு", "அவசர",
    ],
    "followup_or_records": [
        "report", "passport", "qr", "medicine", "generic", "jan aushadhi", "pmjay", "ayushman", "follow", "test", "visit",
        "रिपोर्ट", "पासपोर्ट", "दवा", "जांच", "योजना", "अहवाल", "औषध", "तपासणी", "अर्ज", "அறிக்கை", "மருந்து",
    ],
}


def build_voiceback_prompt(
    *,
    language: str = "en",
    recommended_facility: str = "Primary Health Centre (PHC)",
    topic: str = "action_plan",
) -> dict[str, str]:
    lang = language if language in PROMPT_TEMPLATES else "en"
    tpl = PROMPT_TEMPLATES[lang]
    return {
        "language": lang,
        "topic": topic,
        "prompt_text": tpl["prompt"],
        "reference_simple_explanation": tpl["simple_reexplain"].format(facility=recommended_facility),
    }


def verify_voiceback_understanding(
    *,
    user_response: str,
    language: str = "en",
    recommended_facility: str = "Primary Health Centre (PHC)",
) -> dict[str, Any]:
    lang = language if language in PROMPT_TEMPLATES else "en"
    txt = (user_response or "").strip().lower()
    matched_concepts: list[str] = []
    missing_concepts: list[str] = []

    for concept, kws in CONCEPT_KEYWORDS.items():
        if any(k in txt for k in kws) or (concept == "care_facility" and any(w in txt for w in re.findall(r"[a-z]{3,}", recommended_facility.lower()))):
            matched_concepts.append(concept)
        else:
            missing_concepts.append(concept)

    score = round(len(matched_concepts) / len(CONCEPT_KEYWORDS), 2)
    if len(txt) < 4:
        status = "RE_EXPLAIN_SIMPLY"
    elif score >= 0.65:
        status = "UNDERSTOOD_CONFIRMED"
    elif score >= 0.30:
        status = "PARTIAL_CLARIFICATION_NEEDED"
    else:
        status = "RE_EXPLAIN_SIMPLY"

    simple = PROMPT_TEMPLATES[lang]["simple_reexplain"].format(facility=recommended_facility)
    feedback_msg = {
        "en": {
            "UNDERSTOOD_CONFIRMED": "Great — you accurately recalled the key care steps and emergency action.",
            "PARTIAL_CLARIFICATION_NEEDED": f"You captured part of the plan. Key reminder: {simple}",
            "RE_EXPLAIN_SIMPLY": f"Let us simplify this together: {simple}",
        },
        "hi": {
            "UNDERSTOOD_CONFIRMED": "बहुत बढ़िया — आपने मुख्य अस्पताल, आपातकालीन नंबर 108 और अगला कदम सही समझा है।",
            "PARTIAL_CLARIFICATION_NEEDED": f"आपने कुछ बिंदु सही बताए। मुख्य बात याद रखें: {simple}",
            "RE_EXPLAIN_SIMPLY": f"आइए इसे और सरल भाषा में समझते हैं: {simple}",
        },
        "mr": {
            "UNDERSTOOD_CONFIRMED": "खूप छान — तुम्ही रुग्णालय, १०८ आपत्कालीन मदत आणि पुढील पाऊल अचूक सांगितले.",
            "PARTIAL_CLARIFICATION_NEEDED": f"काही मुद्दे बरोबर आहेत. महत्त्वाची आठवण: {simple}",
            "RE_EXPLAIN_SIMPLY": f"चला सोप्या भाषेत पुन्हा पाहूया: {simple}",
        },
        "ta": {
            "UNDERSTOOD_CONFIRMED": "நன்று — முக்கிய மருத்துவமனை மற்றும் 108 அவசர தகவலை சரியாகப் புரிந்துகொண்டீர்கள்.",
            "PARTIAL_CLARIFICATION_NEEDED": f"சில தகவல்கள் சரியாக உள்ளன. நினைவூட்டல்: {simple}",
            "RE_EXPLAIN_SIMPLY": f"எளிமையாக மீண்டும் பார்ப்போம்: {simple}",
        },
    }.get(lang, {
        "UNDERSTOOD_CONFIRMED": f"Confirmed — thank you for repeating the key steps cleanly ({simple}).",
        "PARTIAL_CLARIFICATION_NEEDED": f"Reminder: {simple}",
        "RE_EXPLAIN_SIMPLY": f"{simple}",
    })[status]

    return {
        "language": lang,
        "comprehension_status": status,
        "match_score": score,
        "matched_concepts": matched_concepts,
        "missing_concepts": missing_concepts,
        "feedback_message": feedback_msg,
        "simplified_followup": simple if status != "UNDERSTOOD_CONFIRMED" else "",
    }
