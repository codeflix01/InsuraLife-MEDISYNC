"""Intelligent Symptom Assessment & Deterministic Emergency Red-Flag Screening.

Safety-critical rules:
1. Emergency red-flag screening is 100% deterministic (independent of any LLM).
2. Missing or insufficient symptom information is NEVER classified as routine care (`ROUTINE_PHC`);
   the engine abstains (`INSUFFICIENT_INFO_CLARIFY`) and asks clear clarifying questions.
3. Never provides definitive diagnoses, unauthorized prescriptions, or unsupported clinical claims.
4. Supports all 11 advertised Indian languages (en, hi, mr, ta, te, kn, ml, gu, bn, pa, or).
"""
from __future__ import annotations

import re
from typing import Any

SUPPORTED_SYMPTOM_LANGS = {"en", "hi", "mr", "ta", "te", "kn", "ml", "gu", "bn", "pa", "or"}

RED_FLAG_RULES: list[dict[str, Any]] = [
    {
        "code": "CARDIAC_CHEST_PAIN",
        "label": "Acute chest pain / pressure or radiating pain",
        "patterns": [
            r"\b(?:chest\s*pain|chest\s*tightness|crushing\s*pain|pain\s+radiating\s+to\s+(?:arm|jaw|back))\b",
            r"सीने\s*में\s*(?:तेज\s*)?दर्द|छातीत\s*(?:तीव्र\s*|खूप\s*|जास्त\s*)?दुख|நெஞ்சு\s*வலி|ఛాతీ\s*నొప్పి|ಎದೆ\s*ನೋವು|നെഞ്ച്\s*വേദന|છાતીમાં\s*દુખ|বুকে\s*ব্যথা|ਛਾਤੀ\s*(?:ਵਿੱਚ|ਚ)\s*ਦਰਦ|ଛାତି\s*ଯନ୍ତ୍ରଣା",
            r"\b(?:seene\s*mein\s*dard|chhati\s*dukh|nenju\s*vali|chhati\s*noppi|ede\s*novu|buke\s*byatha)\b",
        ],
        "action": "Call 108 / 112 immediately or go to the nearest emergency hospital. Do not drive yourself.",
    },
    {
        "code": "SEVERE_RESPIRATORY_DISTRESS",
        "label": "Severe difficulty breathing / breathlessness at rest",
        "patterns": [
            r"\b(?:cannot\s*breathe|severe\s*breathlessness|shortness\s*of\s*breath|gasping|blue\s*lips|cyanosis)\b",
            r"सांस\s*लेने\s*में\s*(?:बहुत\s*)?(?:तकलीफ|दिक्कत)|श्वास\s*घेण्यास\s*(?:तीव्र\s*)?त्रास|மூச்சு\s*திணறல்|శ్వాస\s*తీసుకోవడం|ಉಸಿರಾಡಲು\s*ತೊಂದರೆ|ശ്വാസം\s*മുട്ടൽ|શ્વાસ\s*લેવામાં|শ্বাসকষ্ট|ਸਾਹ\s*ਲੈਣ\s*(?:ਵਿੱਚ|ਚ)|ନିଶ୍ୱାସ\s*ନେବାରେ",
            r"\b(?:saans\s*lene\s*mein\s*takleef|shwas\s*tras|moochu\s*thinaral)\b",
        ],
        "action": "Seek immediate emergency oxygen & airway evaluation (call 108 / 112).",
    },
    {
        "code": "STROKE_NEURO_DEFICIT",
        "label": "Possible stroke signs, seizures, sudden confusion, or unconsciousness",
        "patterns": [
            r"\b(?:unconscious|fainted|not\s*waking|seizure|convulsion|fits|slurred\s*speech|face\s*droop|one[- ]?sided\s*weakness|paralysis)\b",
            r"बेहोश|दौरे|लकवा|बेशुद्ध|झटके|मुंह\s*टेढ़ा|चेहरा\s*टेढ़ा|बोलने\s*में\s*(?:दिक्कत|अस्पष्ट|कठिनाई)|हाथ\s*में\s*कमजोरी|तोंड\s*वाकडे|बोलण्यात\s*अडचण|हातात\s*अशक्तपणा|பக்கவாதம்|வலிப்பு|மயக்கம்|మూర్ఛ|పక్షవాతం|ಮೂರ್ಛೆ|ಬಲಹೀನತೆ|ബോധം|അപസ്മാരം|બેભાન|તાણ|অজ্ঞান|খিঁচুনি|ਬੇਹੋਸ਼|ਦੌਰੇ|ଅଚେତ",
        ],
        "action": "Emergency time-sensitive evaluation needed (call 108 / 112 immediately).",
    },
    {
        "code": "SEVERE_HEMORRHAGE",
        "label": "Heavy uncontrolled bleeding or vomiting/coughing blood",
        "patterns": [
            r"\b(?:heavy\s*bleeding|uncontrolled\s*bleeding|vomiting\s*blood|coughing\s*blood|blood\s*in\s*stool)\b",
            r"खून\s*की\s*उल्टी|अधिक\s*रक्तस्राव|रक्ताची\s*उलटी|அதிக\s*இரத்தப்போக்கு|రక్తస్రావం|ರಕ್ತಸ್ರಾವ|രക്തസ്രാവം|લોહીની\s*ઉલટી|রক্তপাত|ਖੂਨ\s*ਦੀ\s*ਉਲਟੀ|ରକ୍ତସ୍ରାବ",
        ],
        "action": "Apply gentle clean pressure if external wound and seek urgent emergency care (108 / 112).",
    },
    {
        "code": "OBSTETRIC_DANGER",
        "label": "Pregnancy danger sign (bleeding, severe headache/blurred vision, fits, severe abdominal pain, reduced fetal movement)",
        "patterns": [
            r"\b(?:pregnant.*bleeding|pregnancy.*bleeding|postpartum\s*bleeding|reduced\s*fetal\s*movement|blurred\s*vision\s*pregnant|pregnant.*severe\s*headache|pregnant.*(?:fits|seizure))\b",
            r"गर्भावस्था.*रक्तस्राव|गर्भवती.*रक्तस्त्राव|गर्भवती.*(?:सिरदर्द|धुंधला|दौरे)|கர்ப்ப.*இரத்தப்போக்கு|గర్భ.*రక్తస్రావం|ಗರ್ಭ.*ರಕ್ತಸ್ರಾವ|ഗർഭ.*രക്തസ്രാവം",
        ],
        "action": "Call 102 / 108 maternal emergency ambulance immediately and go to nearest CHC/District Hospital.",
    },
    {
        "code": "SNAKEBITE_POISONING_ANAPHYLAXIS",
        "label": "Snakebite, severe allergic throat/lip swelling (anaphylaxis), or poisoning",
        "patterns": [
            r"\b(?:snake\s*bite|snakebite|poison|pesticide|organophosphate|anaphylaxis|throat\s*swelling|lips\s*swelling)\b",
            r"सांप.*काट|जहर|कीटनाशक|साप\s*चाव|विषबाधा|பாம்பு\s*கடி|விஷம்|పాము\s*కాటు|ಹಾವು\s*ಕಡಿತ|പാമ്പ്\s*കടി|સાપ\s*કરડ|সাপে\s*কাটা|ਸੱਪ\s*ਨੇ\s*ਡੰਗ|ସାପ\s*କାମୁଡ଼ା",
        ],
        "action": "Keep patient still, do not cut/suck wound, and rush immediately to nearest emergency hospital (108 / 112).",
    },
    {
        "code": "SEVERE_DEHYDRATION_SEPSIS",
        "label": "Severe dehydration, pediatric danger signs (not feeding/chest indrawing), sepsis confusion, or rigid neck",
        "patterns": [
            r"\b(?:not\s*passing\s*urine|no\s*urine|stopped\s*urinating|sunken\s*eyes|lethargic\s*child|cannot\s*drink|stiff\s*neck|fever.*confusion|confusion.*fever|(?:baby|infant|child|newborn).*(?:not\s*feeding|refusing\s*feeds?|chest\s*indrawing|not\s*waking))\b",
            r"पेशाब\s*बंद|पानी\s*नहीं\s*पी|बेचैनी\s*और\s*तेज\s*बुखार|लघवी\s*थांब|बच्चा\s*दूध\s*नहीं\s*पी",
        ],
        "action": "Urgent medical fluids and emergency evaluation required today (call 108 / 112).",
    },
    {
        "code": "SELF_HARM_CRISIS",
        "label": "Acute self-harm or suicidal distress",
        "patterns": [
            r"\b(?:kill\s*myself|want\s*to\s*die|do\s*not\s*want\s*to\s*live|don't\s*want\s*to\s*live|suicid(?:e|al)|self[- ]?harm|end\s+(?:my\s+)?life|ending\s+my\s+life)\b",
            r"आत्महत्या|मरना\s*चाहता|जीने\s*की\s*इच्छा\s*नहीं|जीव\s*द्यावासा|தற்கொலை",
        ],
        "action": "Immediate support is available: dial Tele-MANAS 14416 (24x7 toll-free) or 112 immediately.",
    },
]

SPECIALTY_RULES: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"pregnan|antenatal|maternal|delivery|menstrual|गर्भ|प्रसूती|கர்ப்ப|గర్భ|ಗರ್ಭ|ഗർഭ", re.I), "Obstetrics & Gynecology (OBG) / ANM", "CHC / Maternal Health Wing"),
    (re.compile(r"child|infant|baby|newborn|pediatric|बच्च|शिशु|बाळ|குழந்தை|పిల్ల|ಮಗು|കുട്ടി", re.I), "Pediatrician", "PHC / CHC Pediatric OPD"),
    (re.compile(r"fever|malaria|dengue|typhoid|cough|cold|chills|बुखार|ताप|खोकला|காய்ச்சல்|జ్వరం|ಜ್ವರ|പനി|તાવ|জ্বর|ਬੁਖਾਰ|ଜ୍ୱର", re.I), "General Physician / Medical Officer", "Primary Health Centre (PHC)"),
    (re.compile(r"sugar|diabetes|bp|hypertension|thyroid|cholesterol|मधुमेह|रक्तदाब|சர்க்கரை|షుగర్|ಮಧುಮೇಹ", re.I), "General Medicine / NCD Clinic", "Ayushman Arogya Mandir / PHC NCD Clinic"),
    (re.compile(r"fracture|bone|injury|accident|wound|sprain|हड्डी|फ्रॅक्चर|एक्सीडेंट|எலும்பு", re.I), "Orthopedics / Trauma Officer", "Community Health Centre (CHC)"),
    (re.compile(r"rash|skin|itching|eczema|खुजली|त्वचा|खाज|தோல்", re.I), "General Physician / Dermatologist", "PHC / District Hospital OPD"),
    (re.compile(r"eye|vision|blur|आंख|डोळे|கண்", re.I), "Ophthalmologist / Vision Centre", "PHC Vision Centre / CHC"),
]

GUIDANCE_BY_URGENCY: dict[str, dict[str, str]] = {
    "EMERGENCY_IMMEDIATE": {
        "en": "Emergency warning signs detected. Please seek immediate emergency medical care or call 108 / 112 right now.",
        "hi": "आपातकालीन चेतावनी संकेत मिले हैं। कृपया तुरंत 108 / 112 पर कॉल करें या निकटतम आपातकालीन अस्पताल जाएं।",
        "mr": "आपत्कालीन धोक्याची लक्षणे आढळली आहेत. कृपया तात्काळ 108 / 112 वर कॉल करा किंवा जवळच्या रुग्णालयात जा.",
        "ta": "அவசர எச்சரிக்கை அறிகுறிகள் கண்டறியப்பட்டுள்ளன. உடனடியாக 108 / 112 ஐ அழைக்கவும்.",
        "te": "అత్యవసర లక్షణాలు గుర్తించబడ్డాయి. దయచేసి వెంటనే 108 / 112 కి కాల్ చేయండి లేదా అత్యవసర ఆసుపత్రికి వెళ్ళండి.",
        "kn": "ತುರ್ತು ಎಚ್ಚರಿಕೆ ಲಕ್ಷಣಗಳು ಕಂಡುಬಂದಿವೆ. ದಯವಿಟ್ಟು ತಕ್ಷಣ 108 / 112 ಗೆ ಕರೆ ಮಾಡಿ ಅಥವಾ ತುರ್ತು ಆಸ್ಪತ್ರೆಗೆ ಭೇಟಿ ನೀಡಿ.",
        "ml": "അടിയന്തര മുന്നറിയിപ്പ് ലക്ഷണങ്ങൾ കണ്ടെത്തി. ദയവായി ഉടൻ 108 / 112 വിളിക്കുക അല്ലെങ്കിൽ അടുത്തുള്ള ആശുപത്രിയിൽ പോകുക.",
        "gu": "તાત્કાલિક કટોકટીના લક્ષણો મળ્યા છે. કૃપા કરીને તરત જ 108 / 112 પર કૉલ કરો અથવા નજીકની હોસ્પિટલમાં જાઓ.",
        "bn": "জরুরি সতর্কতা লক্ষণ শনাক্ত হয়েছে। অনুগ্রহ করে এখনই 108 / 112 নম্বরে কল করুন বা নিকটস্থ জরুরি হাসপাতালে যান।",
        "pa": "ਐਮਰਜੈਂਸੀ ਚੇਤਾਵਨੀ ਦੇ ਲੱਛਣ ਮਿਲੇ ਹਨ। ਕਿਰਪਾ ਕਰਕੇ ਤੁਰੰਤ 108 / 112 'ਤੇ ਕਾਲ ਕਰੋ ਜਾਂ ਨੇੜਲੇ ਹਸਪਤਾਲ ਜਾਓ।",
        "or": "ଜରୁରୀକାଳୀନ ସତର୍କ ସଙ୍କେତ ମିଳିଛି। ଦୟାକରି ତୁରନ୍ତ 108 / 112 କୁ କଲ୍ କରନ୍ତୁ କିମ୍ବା ନିକଟସ୍ଥ ହସ୍ପିଟାଲକୁ ଯାଆନ୍ତୁ।",
    },
    "URGENT_TODAY": {
        "en": "Your symptoms indicate urgent medical evaluation today at a PHC, CHC, or District Hospital.",
        "hi": "आपके लक्षणों के लिए आज ही PHC, CHC या जिला अस्पताल में डॉक्टर की जांच जरूरी है।",
        "mr": "तुमच्या लक्षणांसाठी आजच PHC, CHC किंवा जिल्हा रुग्णालयात डॉक्टरांची तपासणी आवश्यक आहे.",
        "ta": "உங்கள் அறிகுறிகளுக்கு இன்றே PHC, CHC அல்லது மாவட்ட மருத்துவமனையில் பரிசோதனை தேவை.",
        "te": "మీ లక్షణాలకు ఈరోజే PHC, CHC లేదా జిల్లా ఆసుపత్రిలో వైద్య పరీక్ష అవసరం.",
        "kn": "ನಿಮ್ಮ ಲಕ್ಷಣಗಳಿಗೆ ಇಂದೇ PHC, CHC ಅಥವಾ ಜಿಲ್ಲಾ ಆಸ್ಪತ್ರೆಯಲ್ಲಿ ವೈದ್ಯರ ತಪಾಸಣೆ ಅಗತ್ಯವಿದೆ.",
        "ml": "നിങ്ങളുടെ ലക്ഷണങ്ങൾക്ക് ഇന്ന് തന്നെ PHC, CHC അല്ലെങ്കിൽ ജില്ലാ ആശുപത്രിയിൽ ഡോക്ടറുടെ പരിശോധന ആവശ്യമാണ്.",
        "gu": "તમારા લક્ષણો માટે આજે જ PHC, CHC અથવા જિલ્લા હોસ્પિટલમાં ડૉક્ટરની તપાસ જરૂરી છે.",
        "bn": "আপনার লক্ষণের জন্য আজই PHC, CHC বা জেলা হাসপাতালে ডাক্তারের পরীক্ষা প্রয়োজন।",
        "pa": "ਤੁਹਾਡੇ ਲੱਛਣਾਂ ਲਈ ਅੱਜ ਹੀ PHC, CHC ਜਾਂ ਜ਼ਿਲ੍ਹਾ ਹਸਪਤਾਲ ਵਿੱਚ ਡਾਕਟਰ ਦੀ ਜਾਂਚ ਜ਼ਰੂਰੀ ਹੈ।",
        "or": "ଆପଣଙ୍କ ଲକ୍ଷଣ ପାଇଁ ଆଜି ହିଁ PHC, CHC କିମ୍ବା ଜିଲ୍ଲା ହସ୍ପିଟାଲରେ ଡାକ୍ତରୀ ପରୀକ୍ଷା ଆବଶ୍ୟକ।",
    },
    "PRIORITY_24_48H": {
        "en": "Schedule a consultation within 24–48 hours at your local PHC or Medical Officer, and monitor for any red-flag symptoms.",
        "hi": "24–48 घंटों के भीतर अपने नजदीकी PHC डॉक्टर से सलाह लें और किसी भी गंभीर लक्षण पर नजर रखें।",
        "mr": "२४–४८ तासांत जवळच्या PHC डॉक्टरांचा सल्ला घ्या आणि धोक्याच्या लक्षणांकडे लक्ष ठेवा.",
        "ta": "24–48 மணி நேரத்திற்குள் உங்கள் அருகிலுள்ள PHC மருத்துவரை அணுகி ஆலோசனை பெறுங்கள்.",
        "te": "24–48 గంటల్లో మీ సమీప PHC వైద్యుడిని సంప్రదించండి మరియు ఏవైనా తీవ్ర లక్షణాలను గమనించండి.",
        "kn": "24–48 ಗಂಟೆಗಳಲ್ಲಿ ನಿಮ್ಮ ಹತ್ತಿರದ PHC ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ ಮತ್ತು ಯಾವುದೇ ತೀವ್ರ ಲಕ್ಷಣಗಳನ್ನು ಗಮನಿಸಿ.",
        "ml": "24–48 മണിക്കൂറിനുള്ളിൽ അടുത്തുള്ള PHC ഡോക്ടറെ കണ്ട് പരിശോധന നടത്തുക.",
        "gu": "24–48 કલાકની અંદર નજીકના PHC ડૉક્ટરની સલાહ લો અને ગંભીર લક્ષણો પર નજર રાખો.",
        "bn": "২৪–৪৮ ঘণ্টার মধ্যে নিকটস্থ PHC ডাক্তারের পরামর্শ নিন এবং কোনো জরুরি লক্ষণ দেখা যায় কিনা খেয়াল রাখুন।",
        "pa": "24–48 ਘੰਟਿਆਂ ਦੇ ਅੰਦਰ ਨੇੜਲੇ PHC ਡਾਕਟਰ ਨਾਲ ਸਲਾਹ ਕਰੋ ਅਤੇ ਗੰਭੀਰ ਲੱਛਣਾਂ 'ਤੇ ਨਜ਼ਰ ਰੱਖੋ।",
        "or": "୨୪–୪୮ ଘଣ୍ଟା ମଧ୍ୟରେ ନିକଟସ୍ଥ PHC ଡାକ୍ତରଙ୍କ ସହ ପରାମର୍ଶ କରନ୍ତୁ।",
    },
    "ROUTINE_PHC": {
        "en": "Mild symptoms reported. Visit your nearest Ayushman Arogya Mandir / PHC for routine evaluation and seek urgent care if symptoms worsen.",
        "hi": "हल्के लक्षण बताए गए हैं। नियमित जांच के लिए नजदीकी आयुष्मान आरोग्य मंदिर / PHC जाएं और लक्षण बढ़ने पर तुरंत डॉक्टर को दिखाएं।",
        "mr": "सौम्य लक्षणे सांगितली आहेत. नियमित तपासणीसाठी जवळच्या आयुष्मान आरोग्य मंदिर / PHC ला भेट द्या आणि लक्षणे वाढल्यास तात्काळ डॉक्टरकडे जा.",
        "ta": "லேசான அறிகுறிகள் தெரிவிக்கப்பட்டுள்ளன. வழக்கமான பரிசோதனைக்கு அருகிலுள்ள PHC செல்லவும்.",
        "te": "తేలికపాటి లక్షణాలు ఉన్నాయి. సాధారణ పరీక్ష కోసం సమీప PHC ని సందర్శించండి.",
        "kn": "ಸೌಮ್ಯ ಲಕ್ಷಣಗಳು ವರದಿಯಾಗಿವೆ. ಸಾಮಾನ್ಯ ತಪಾಸಣೆಗಾಗಿ ಹತ್ತಿರದ PHC ಗೆ ಭೇಟಿ ನೀಡಿ.",
        "ml": "ലഘുവായ ലക്ഷണങ്ങളാണ്. സാധാരണ പരിശോധനയ്ക്കായി അടുത്തുള്ള PHC സന്ദർശിക്കുക.",
        "gu": "હળવા લક્ષણો જણાવ્યા છે. નિયમિત તપાસ માટે નજીકના PHC ની મુલાકાત લો.",
        "bn": "হালকা লক্ষণ জানানো হয়েছে। সাধারণ পরীক্ষার জন্য নিকটস্থ PHC-তে যান।",
        "pa": "ਹਲਕੇ ਲੱਛਣ ਦੱਸੇ ਗਏ ਹਨ। ਆਮ ਜਾਂਚ ਲਈ ਨੇੜਲੇ PHC ਜਾਓ।",
        "or": "ସାମାନ୍ୟ ଲକ୍ଷଣ କୁହାଯାଇଛି। ନିୟମିତ ପରୀକ୍ଷା ପାଇଁ ନିକଟସ୍ଥ PHC ଯାଆନ୍ତୁ।",
    },
    "INSUFFICIENT_INFO_CLARIFY": {
        "en": "Insufficient symptom detail to classify urgency safely. Please tell me your specific symptoms, how many days they have lasted, and severity before I suggest care steps.",
        "hi": "सुरक्षित मार्गदर्शन के लिए अभी लक्षणों की पर्याप्त जानकारी नहीं है। कृपया बताएं कि आपको क्या तकलीफ है, कितने दिनों से है, और कितनी गंभीर है।",
        "mr": "सुरक्षित मार्गदर्शनासाठी लक्षणांची पुरेशी माहिती मिळालेली नाही. कृपया नेमका त्रास, किती दिवसांपासून आहे आणि तीव्रता सांगा.",
        "ta": "பாதுகாப்பான வழிகாட்டுதலுக்கு போதுமான அறிகுறி விவரங்கள் இல்லை. உங்கள் அறிகுறிகள், எத்தனை நாட்கள் மற்றும் தீவிரத்தைக் குறிப்பிடவும்.",
        "te": "సురక్షితమైన సూచన కోసం లక్షణాల వివరాలు సరిపోవు. దయచేసి మీ లక్షణాలు, ఎన్ని రోజులుగా ఉన్నాయి మరియు తీవ్రత తెలియజేయండి.",
        "kn": "ಸುರಕ್ಷಿತ ಮಾರ್ಗದರ್ಶನಕ್ಕಾಗಿ ಸಾಕಷ್ಟು ಲಕ್ಷಣಗಳ ವಿವರಗಳಿಲ್ಲ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಲಕ್ಷಣಗಳು, ಎಷ್ಟು ದಿನಗಳಿಂದ ಇವೆ ಮತ್ತು ತೀವ್ರತೆಯನ್ನು ತಿಳಿಸಿ.",
        "ml": "സുരക്ഷിതമായ നിർദ്ദേശത്തിന് ലക്ഷണങ്ങളുടെ വിവരങ്ങൾ പോരാ. ദയവായി നിങ്ങളുടെ ലക്ഷണങ്ങളും എത്ര ദിവസമായി എന്നും വ്യക്തമാക്കുക.",
        "gu": "સુરક્ષિત માર્ગદર્શન માટે પૂરતી લક્ષણોની માહિતી નથી. કૃપા કરીને તમારા લક્ષણો, કેટલા દિવસથી છે અને તીવ્રતા જણાવો.",
        "bn": "নিরাপদ নির্দেশনার জন্য পর্যাপ্ত লক্ষণের তথ্য পাওয়া যায়নি। অনুগ্রহ করে কী কী লক্ষণ আছে, কত দিন ধরে এবং তীব্রতা কতটা তা জানান।",
        "pa": "ਸੁਰੱਖਿਅਤ ਸਲਾਹ ਲਈ ਲੱਛਣਾਂ ਦੀ ਪੂਰੀ ਜਾਣਕਾਰੀ ਨਹੀਂ ਹੈ। ਕਿਰਪਾ ਕਰਕੇ ਆਪਣੇ ਲੱਛਣ, ਕਿੰਨੇ ਦਿਨਾਂ ਤੋਂ ਹਨ ਅਤੇ ਤੀਬਰਤਾ ਦੱਸੋ।",
        "or": "ସୁରକ୍ଷିତ ପରାମର୍ଶ ପାଇଁ ପର୍ଯ୍ୟାପ୍ତ ଲକ୍ଷଣ ତଥ୍ୟ ନାହିଁ। ଦୟାକରି ଆପଣଙ୍କ ଲକ୍ଷଣ, କେତେ ଦିନ ହେଲା ଏବଂ ତୀବ୍ରତା କୁହନ୍ତୁ।",
    },
}


def screen_emergency_red_flags(
    text: str,
    vitals: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Pure deterministic emergency screening — never relies on LLM output."""
    hits: list[dict[str, str]] = []
    combined = (text or "").strip()
    for rule in RED_FLAG_RULES:
        for pat in rule["patterns"]:
            if re.search(pat, combined, re.I):
                hits.append({"code": rule["code"], "label": rule["label"], "action": rule["action"]})
                break

    v = vitals or {}
    try:
        spo2 = float(v["spo2"]) if v.get("spo2") not in (None, "") else None
        if spo2 is not None and spo2 < 90:
            hits.append({
                "code": "CRITICAL_HYPOXIA",
                "label": f"Low oxygen saturation (SpO2 {spo2}% < 90%)",
                "action": "Immediate emergency oxygen and hospital evaluation required (call 108 / 112).",
            })
    except (TypeError, ValueError):
        pass
    try:
        sbp = float(v["systolic_bp"]) if v.get("systolic_bp") not in (None, "") else None
        if sbp is not None and (sbp >= 180 or sbp < 90):
            hits.append({
                "code": "CRITICAL_BP",
                "label": f"Critical systolic blood pressure reading ({sbp} mmHg)",
                "action": "Urgent in-person blood pressure & emergency medical assessment required.",
            })
    except (TypeError, ValueError):
        pass
    try:
        temp_f = float(v["temperature_f"]) if v.get("temperature_f") not in (None, "") else None
        if temp_f is not None and temp_f >= 104.0:
            hits.append({
                "code": "HYPERPYREXIA",
                "label": f"Very high fever ({temp_f}°F >= 104°F)",
                "action": "Urgent medical evaluation needed today to rule out severe infection or heat illness.",
            })
    except (TypeError, ValueError):
        pass
    return hits


def assess_symptoms(
    *,
    symptoms: list[str],
    free_text: str = "",
    duration: str = "",
    severity: str = "",
    medical_history: list[str] | None = None,
    vitals: dict[str, Any] | None = None,
    age: int | None = None,
    language: str = "en",
) -> dict[str, Any]:
    """Produce structured, non-diagnostic preliminary health guidance with safe abstention."""
    lang = language if language in SUPPORTED_SYMPTOM_LANGS else "en"
    clean_symptoms = [s.strip() for s in (symptoms or []) if str(s or "").strip()]
    clean_free = (free_text or "").strip()
    sev_in = (severity or "").strip().upper()
    sev = sev_in if sev_in in {"MILD", "MODERATE", "SEVERE"} else ("UNSPECIFIED" if not clean_symptoms and len(clean_free) < 6 else "MODERATE")
    joined = " | ".join([*clean_symptoms, clean_free])

    red_flags = screen_emergency_red_flags(joined, vitals=vitals)
    is_emergency = len(red_flags) > 0
    clarification_needed = False
    clarification_questions: list[str] = []

    if is_emergency:
        urgency = "EMERGENCY_IMMEDIATE"
        facility = "Emergency Department / District Hospital (Call 108 or 112)"
        professional = "Emergency Medical Officer"
    elif not clean_symptoms and len(clean_free) < 6:
        # Safety gate: never classify missing/empty symptom input as routine care!
        urgency = "INSUFFICIENT_INFO_CLARIFY"
        clarification_needed = True
        facility = "Undetermined — clarification required first"
        professional = "Medical Officer (pending symptom details)"
        clarification_questions = [
            "What primary symptom or discomfort are you experiencing right now?",
            "How many hours or days has it been present, and is it worsening?",
            "Are there any severe signs like chest pain, trouble breathing, fainting, or high fever?",
        ]
    else:
        professional = "General Physician / Medical Officer"
        facility = "Primary Health Centre (PHC) / Ayushman Arogya Mandir"
        for pat, prof, fac in SPECIALTY_RULES:
            if pat.search(joined):
                professional = prof
                facility = fac
                break
        dur_low = (duration or "").lower()
        long_duration = any(k in dur_low for k in ("week", "month", "7 day", "5 day", "सप्ताह", "आठवडा", "வாரம்"))
        high_risk_age = (age is not None and (age >= 65 or age <= 5))
        if sev == "SEVERE":
            urgency = "URGENT_TODAY"
            if "PHC" in facility:
                facility = "Community Health Centre (CHC) / Urgent PHC"
        elif long_duration or high_risk_age or sev == "MODERATE":
            urgency = "PRIORITY_24_48H"
        else:
            urgency = "ROUTINE_PHC"

    warning_signs = [
        "Sudden chest pain, pressure, or difficulty breathing",
        "Confusion, fainting, persistent vomiting, or inability to keep fluids down",
        "High fever lasting > 3 days or fever with rash / severe body ache",
        "Worsening pain or new weakness/numbness",
    ]
    next_steps = (
        [red_flags[0]["action"], "Carry your Rural Health Passport QR or medicine strips if safe to grab without delay."]
        if is_emergency
        else (
            ["Please share your specific symptoms, duration, and severity before acting on routine advice.", "Dial 108 / 112 immediately if any sudden severe symptom occurs."]
            if clarification_needed
            else [
                f"Visit {facility} and consult a {professional}.",
                "Carry your Rural Health Passport QR / summary and any prior lab reports or medicine strips.",
                "Track temperature, blood pressure, and symptom changes before your visit.",
            ]
        )
    )
    doctor_questions = [
        f"Based on {', '.join(clean_symptoms) if clean_symptoms else (clean_free[:60] or 'these symptoms')} lasting {duration or 'unspecified duration'}, what examination or lab tests do you recommend?",
        "Which warning signs mean I should return immediately for emergency care?",
        "Are generic medicine equivalents available at Jan Aushadhi Kendra if treatment is prescribed?",
    ]

    summary_en = (
        f"Preliminary symptom triage ({urgency.replace('_', ' ')}): "
        f"Reported {', '.join(clean_symptoms) if clean_symptoms else (clean_free[:80] or 'Insufficient detail provided')} "
        f"(severity: {sev}, duration: {duration or 'not specified'}). "
        f"Recommended care point: {facility} ({professional})."
    )
    localized = {l: GUIDANCE_BY_URGENCY[urgency].get(l, GUIDANCE_BY_URGENCY[urgency]["en"]) for l in SUPPORTED_SYMPTOM_LANGS}

    return {
        "symptoms": clean_symptoms,
        "duration": duration or "Not specified",
        "severity": sev,
        "medical_history": medical_history or [],
        "vitals": vitals or {},
        "is_emergency": is_emergency,
        "clarification_needed": clarification_needed,
        "clarification_questions": clarification_questions,
        "emergency_red_flags": red_flags,
        "urgency_level": urgency,
        "recommended_facility": facility,
        "professional_type": professional,
        "warning_signs": warning_signs,
        "next_steps": next_steps,
        "doctor_questions": doctor_questions,
        "guidance_message": localized.get(lang, localized["en"]),
        "multilingual_guidance": localized,
        "summary_text": summary_en,
        "language": lang,
        "disclaimer": (
            "Preliminary triage guidance only (deterministic red-flag rules + structured intake). "
            "Not a medical diagnosis or prescription. In an emergency, call 108 or 112 immediately."
        ),
    }
