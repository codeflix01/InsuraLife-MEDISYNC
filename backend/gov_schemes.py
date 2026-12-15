"""Evidence-Grounded Indian Government Health Scheme RAG & Preliminary Eligibility Engine.

Uses curated authoritative scheme records with official source citations and
last-verified dates. NEVER fabricates official eligibility confirmation,
government approval, or guaranteed benefit payouts.
"""
from __future__ import annotations
from typing import Any
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

LAST_VERIFIED_DATE = "2026-01-15"

SCHEMES_CATALOG: list[dict[str, Any]] = [
    {
        "id": "PMJAY",
        "name": "Ayushman Bharat — PM-JAY",
        "short_name": "Ayushman Bharat PM-JAY",
        "category": "HOSPITALIZATION_COVER",
        "states": ["ALL_INDIA"],
        "max_income_threshold": 250000,
        "indicative_benefit": "Up to ₹5,00,000 per family per year for empanelled secondary & tertiary inpatient care (per NHA norms)",
        "official_url": "https://pmjay.gov.in/",
        "beneficiary_check_url": "https://beneficiary.nha.gov.in/",
        "helpline": "14555",
        "last_verified": LAST_VERIFIED_DATE,
        "source_citation": "National Health Authority (NHA) — pmjay.gov.in",
        "required_documents": [
            "Aadhaar Card or Government Photo ID",
            "Ration Card / SECC Family ID",
            "Active Mobile Number for e-KYC OTP",
        ],
        "eligibility_notes": {
            "en": "Preliminary eligibility applies to SECC-listed rural/urban deprived households, eligible ration-card categories (state-notified), and seniors 70+ under Vaya Vandana extension.",
            "hi": "प्रारंभिक पात्रता SECC सूचीबद्ध परिवारों, राज्य-अधिसूचित राशन कार्ड धारकों और 70+ वरिष्ठ नागरिकों (वया वंदना) के लिए है।",
            "mr": "प्राथमिक पात्रता SECC यादीतील कुटुंबे, पात्र रेशन कार्डधारक आणि ७०+ ज्येष्ठ नागरिकांसाठी (वया वंदना) लागू होते.",
            "ta": "SECC குடும்பங்கள், தகுதியான ரேஷன் கார்டு வைத்திருப்பவர்கள் மற்றும் 70+ மூத்த குடிமக்களுக்கு முதன்மை தகுதி பொருந்தும்.",
        },
    },
    {
        "id": "ABDM",
        "name": "Ayushman Bharat Digital Mission (ABHA)",
        "short_name": "ABDM / ABHA Health ID",
        "category": "DIGITAL_HEALTH_ID",
        "states": ["ALL_INDIA"],
        "max_income_threshold": None,
        "indicative_benefit": "Free 14-digit ABHA Health ID & consent-based digital health record linking across hospitals and labs",
        "official_url": "https://abdm.gov.in/",
        "beneficiary_check_url": "https://abha.abdm.gov.in/",
        "helpline": "1800-11-4477",
        "last_verified": LAST_VERIFIED_DATE,
        "source_citation": "National Health Authority — abdm.gov.in",
        "required_documents": ["Aadhaar Card or Driving Licence", "Mobile Number"],
        "eligibility_notes": {
            "en": "Open to all Indian residents on a voluntary basis.",
            "hi": "सभी भारतीय निवासियों के लिए स्वैच्छिक रूप से उपलब्ध।",
            "mr": "सर्व भारतीय रहिवाशांसाठी ऐच्छिक स्वरूपात उपलब्ध.",
            "ta": "அனைத்து இந்திய குடியிருப்பாளர்களுக்கும் விருப்பத்தின் அடிப்படையில் கிடைக்கும்.",
        },
    },
    {
        "id": "JANAUSHADHI",
        "name": "Pradhan Mantri Bhartiya Janaushadhi Pariyojana",
        "short_name": "Jan Aushadhi Generic Medicines",
        "category": "LOW_COST_MEDICINES",
        "states": ["ALL_INDIA"],
        "max_income_threshold": None,
        "indicative_benefit": "Affordable quality generic medicines at Jan Aushadhi Kendras (typically 50%–90% lower than branded MRP)",
        "official_url": "https://janaushadhi.gov.in/",
        "beneficiary_check_url": "https://janaushadhi.gov.in/KendraDetails.aspx",
        "helpline": "1800-180-8080",
        "last_verified": LAST_VERIFIED_DATE,
        "source_citation": "Pharmaceuticals & Medical Devices Bureau of India (PMBI) — janaushadhi.gov.in",
        "required_documents": ["Valid Doctor Prescription"],
        "eligibility_notes": {
            "en": "Available to every citizen at any Jan Aushadhi Kendra with a valid prescription.",
            "hi": "वैध डॉक्टर की पर्ची के साथ किसी भी जन औषधि केंद्र पर सभी नागरिकों के लिए उपलब्ध।",
            "mr": "वैध डॉक्टरांच्या प्रिस्क्रिप्शनसह कोणत्याही जन औषधी केंद्रावर सर्वांसाठी उपलब्ध.",
            "ta": "மருத்துவர் சீட்டுடன் அனைத்து குடிமக்களும் ஜன அவ்ஷதி மையங்களில் பெறலாம்.",
        },
    },
    {
        "id": "JSY_JSSK",
        "name": "Janani Suraksha Yojana (JSY) & JSSK",
        "short_name": "JSY & JSSK Maternal/Child",
        "category": "MATERNAL_CHILD",
        "states": ["ALL_INDIA"],
        "max_income_threshold": None,
        "indicative_benefit": "Free institutional delivery, diagnostics, medicines & transport (JSSK) plus conditional cash assistance (JSY)",
        "official_url": "https://nhm.gov.in/",
        "beneficiary_check_url": "https://nhm.gov.in/",
        "helpline": "104 / 102",
        "last_verified": LAST_VERIFIED_DATE,
        "source_citation": "National Health Mission (NHM), MoHFW — nhm.gov.in",
        "required_documents": ["MCP Card", "Aadhaar Card", "Aadhaar-linked Bank Passbook"],
        "eligibility_notes": {
            "en": "For pregnant women delivering in government or accredited private health facilities (JSSK free services apply at all public hospitals).",
            "hi": "सरकारी अस्पतालों में प्रसव कराने वाली गर्भवती महिलाओं और नवजात शिशुओं के लिए।",
            "mr": "शासकीय रुग्णालयात प्रसूती होणाऱ्या गर्भवती महिला आणि नवजात बालकांसाठी.",
            "ta": "அரசு மருத்துவமனைகளில் பிரசவம் பெறும் கர்ப்பிணிப் பெண்கள் மற்றும் சிசுக்களுக்கு.",
        },
    },
    {
        "id": "MJPJAY",
        "name": "Mahatma Jyotirao Phule Jan Arogya Yojana (Maharashtra)",
        "short_name": "MJPJAY Maharashtra",
        "category": "STATE_HEALTH_SCHEME",
        "states": ["MAHARASHTRA"],
        "max_income_threshold": 300000,
        "indicative_benefit": "State cashless hospitalization cover integrated with PM-JAY across Maharashtra empanelled hospitals",
        "official_url": "https://www.jeevandayee.gov.in/",
        "beneficiary_check_url": "https://www.jeevandayee.gov.in/",
        "helpline": "155388 / 1800-233-2200",
        "last_verified": LAST_VERIFIED_DATE,
        "source_citation": "State Health Assurance Society, Maharashtra — jeevandayee.gov.in",
        "required_documents": ["Maharashtra Ration Card (Yellow/Orange/Antyodaya) or Domicile Proof", "Aadhaar Card"],
        "eligibility_notes": {
            "en": "Applicable to residents of Maharashtra meeting notified ration-card / farmer / state criteria.",
            "hi": "महाराष्ट्र के पात्र राशन कार्ड धारकों और अधिसूचित निवासियों के लिए।",
            "mr": "महाराष्ट्रातील पात्र पिवळे/केशरी रेशन कार्डधारक आणि अधिसूचित नागरिकांसाठी.",
            "ta": "மகாராஷ்டிரா மாநில தகுதியான குடியிருப்பாளர்களுக்கு.",
        },
    },
    {
        "id": "CMCHIS",
        "name": "Chief Minister's Comprehensive Health Insurance Scheme (Tamil Nadu)",
        "short_name": "CMCHIS Tamil Nadu",
        "category": "STATE_HEALTH_SCHEME",
        "states": ["TAMIL NADU"],
        "max_income_threshold": 120000,
        "indicative_benefit": "State cashless surgical & medical hospitalization cover for eligible Tamil Nadu families",
        "official_url": "https://www.cmchistn.com/",
        "beneficiary_check_url": "https://www.cmchistn.com/",
        "helpline": "1800-425-3993",
        "last_verified": LAST_VERIFIED_DATE,
        "source_citation": "Tamil Nadu Health Systems Project — cmchistn.com",
        "required_documents": ["Tamil Nadu Smart Family Ration Card", "Income Certificate", "Aadhaar Card"],
        "eligibility_notes": {
            "en": "Applicable to Tamil Nadu resident families meeting state annual income criteria (verify threshold on cmchistn.com).",
            "hi": "तमिलनाडु के पात्र कम आय वाले परिवारों के लिए (आय सीमा cmchistn.com पर सत्यापित करें)।",
            "mr": "तामिळनाडूतील पात्र कमी उत्पन्न असलेल्या कुटुंबांसाठी.",
            "ta": "தமிழ்நாட்டில் நிர்ணயிக்கப்பட்ட ஆண்டு வருமான வரம்புக்குள் உள்ள குடும்பங்களுக்கு.",
        },
    },
]

_VEC = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
_MAT = _VEC.fit_transform(
    [f"{s['name']} {s['category']} {' '.join(s['states'])} {s['indicative_benefit']} {s['eligibility_notes']['en']}" for s in SCHEMES_CATALOG]
)


def assess_government_schemes(
    *,
    state: str = "",
    annual_income: int | None = None,
    has_ration_card: bool | None = None,
    is_pregnant_or_infant: bool = False,
    age: int | None = None,
    query: str = "",
    language: str = "en",
) -> dict[str, Any]:
    """Return RAG-grounded government scheme matches and strictly preliminary eligibility hints."""
    lang = language if language in {"en", "hi", "mr", "ta"} else "en"
    st_norm = (state or "").strip().upper()
    q_scores = [0.0] * len(SCHEMES_CATALOG)
    if query.strip():
        qv = _VEC.transform([query])
        q_scores = [float(x) for x in cosine_similarity(qv, _MAT)[0]]

    matches = []
    for idx, sch in enumerate(SCHEMES_CATALOG):
        states = sch["states"]
        state_match = ("ALL_INDIA" in states) or (st_norm and any(s in st_norm or st_norm in s for s in states))
        if st_norm and not state_match and not query.strip():
            # Keep out-of-state schemes lower priority unless explicitly queried
            continue

        prelim_status = "OPEN_TO_ALL_VERIFY_DOCS"
        reasons = []
        if sch["id"] == "PMJAY":
            if (age and age >= 70) or has_ration_card is True or (annual_income is not None and annual_income <= 250000):
                prelim_status = "LIKELY_ELIGIBLE_VERIFY_ON_PORTAL"
                reasons.append("Matches preliminary income/ration-card/70+ senior indicator (requires official NHA beneficiary portal check).")
            else:
                prelim_status = "CHECK_OFFICIAL_PORTAL"
                reasons.append("Verify family inclusion on beneficiary.nha.gov.in using Ration Card / Aadhaar.")
        elif sch["id"] == "JSY_JSSK":
            if is_pregnant_or_infant:
                prelim_status = "LIKELY_ELIGIBLE_VERIFY_ON_PORTAL"
                reasons.append("Maternal / newborn care context indicated.")
            else:
                prelim_status = "APPLICABLE_FOR_MATERNAL_CHILD"
                reasons.append("Applies to pregnant women and infants in public health facilities.")
        elif sch["category"] == "STATE_HEALTH_SCHEME":
            if state_match:
                if annual_income is not None and sch["max_income_threshold"] and annual_income <= sch["max_income_threshold"]:
                    prelim_status = "LIKELY_ELIGIBLE_VERIFY_ON_PORTAL"
                    reasons.append(f"State matches ({st_norm}) and income is within reference threshold.")
                else:
                    prelim_status = "CHECK_OFFICIAL_PORTAL"
                    reasons.append(f"State matches ({st_norm}); confirm ration card & income criteria on state portal.")
            else:
                prelim_status = "STATE_SPECIFIC_OTHER_REGION"

        matches.append(
            {
                "id": sch["id"],
                "name": sch["name"],
                "short_name": sch["short_name"],
                "category": sch["category"],
                "states": sch["states"],
                "preliminary_eligibility": prelim_status,
                "eligibility_reasons": reasons,
                "localized_note": sch["eligibility_notes"].get(lang, sch["eligibility_notes"]["en"]),
                "indicative_benefit": sch["indicative_benefit"],
                "required_documents": sch["required_documents"],
                "official_url": sch["official_url"],
                "beneficiary_check_url": sch["beneficiary_check_url"],
                "helpline": sch["helpline"],
                "source_citation": sch["source_citation"],
                "last_verified": sch["last_verified"],
                "relevance_score": round(q_scores[idx] + (0.25 if state_match else 0.0), 4),
            }
        )

    matches.sort(key=lambda m: (m["preliminary_eligibility"] == "LIKELY_ELIGIBLE_VERIFY_ON_PORTAL", m["relevance_score"]), reverse=True)
    return {
        "query": query,
        "state_filter": state,
        "language": lang,
        "last_verified_reference": LAST_VERIFIED_DATE,
        "schemes": matches,
        "disclaimer": (
            "Preliminary informational assessment only. InsuraLife MEDISYNC is NOT affiliated with NHA/ABDM/NHM and NEVER confirms official government eligibility or benefit approval."
        ),
    }
