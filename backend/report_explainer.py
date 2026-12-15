"""AI Medical Report Explainer & Multilingual Summary PDF Generator.

Strictly grounded in extracted report values and laboratory-provided reference ranges.
NEVER fabricates missing medical values or missing reference ranges.
Distinguishes extraction confidence from independent document authenticity.
"""
from __future__ import annotations
from io import BytesIO
from typing import Any
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PARAMETER_PLAIN_HINTS: dict[str, dict[str, str]] = {
    "HB": {
        "en": "Haemoglobin carries oxygen in red blood cells. Low values can suggest anemia and require doctor review.",
        "hi": "हीमोग्लोबिन रक्त में ऑक्सीजन ले जाता है। कम स्तर एनीमिया का संकेत हो सकता है—डॉक्टर से परामर्श करें।",
        "mr": "हिमोग्लोबिन रक्तात ऑक्सिजन वाहून नेते. कमी पातळी असल्यास अ‍ॅनिमिया असू शकतो—डॉक्टरांचा सल्ला घ्या.",
        "ta": "ஹீமோகுளோபின் இரத்தத்தில் ஆக்சிஜனை எடுத்துச் செல்கிறது. குறைந்த அளவு இரத்த சோகையைக் குறிக்கலாம்—மருத்துவரை அணுகவும்.",
    },
    "HBA1C": {
        "en": "HbA1c reflects average blood sugar over 2–3 months.",
        "hi": "HbA1c पिछले 2–3 महीनों के औसत ब्लड शुगर को दर्शाता है।",
        "mr": "HbA1c मागील २–३ महिन्यांतील सरासरी रक्तातील साखर दाखवते.",
        "ta": "HbA1c கடந்த 2–3 மாதங்களின் சராசரி இரத்த சர்க்கரை அளவைக் காட்டுகிறது.",
    },
    "GLUCOSE_FASTING": {
        "en": "Fasting blood glucose measures sugar level after 8+ hours without food.",
        "hi": "फास्टिंग ब्लड ग्लूकोज खाली पेट रक्त शर्करा के स्तर को मापता है।",
        "mr": "फास्टिंग ब्लड ग्लुकोज उपाशीपोटी रक्तातील साखरेची पातळी मोजते.",
        "ta": "உணவுக்கு முன் இரத்த சர்க்கரை அளவு சோதனை.",
    },
    "CREATININE": {
        "en": "Serum creatinine helps evaluate kidney filtration function.",
        "hi": "सीरम क्रिएटिनिन किडनी के कार्य को समझने में मदद करता है।",
        "mr": "सिरम क्रिएटिनिन मूत्रपिंडाच्या (किडनी) कार्याची तपासणी करण्यासाठी वापरले जाते.",
        "ta": "சீரம் கிரியேட்டினின் சிறுநீரக செயல்பாட்டை மதிப்பிட உதவுகிறது.",
    },
    "PLATELETS": {
        "en": "Platelets help blood clot properly. Significant drops need timely medical follow-up.",
        "hi": "प्लेटलेट्स रक्त के थक्के बनाने में मदद करते हैं। बहुत कम होने पर तुरंत डॉक्टर को दिखाएं।",
        "mr": "प्लेटलेट्स रक्त गोठण्यास मदत करतात. प्रमाण खूप कमी असल्यास त्वरित डॉक्टरांना भेटा.",
        "ta": "பிளேட்லெட்டுகள் இரத்தம் உறைய உதவுகின்றன. குறைந்தால் உடனே மருத்துவரை அணுகவும்.",
    },
    "WBC": {
        "en": "White blood cells respond to infections or inflammation.",
        "hi": "श्वेत रक्त कोशिकाएं (WBC) संक्रमण या सूजन के प्रति प्रतिक्रिया दिखाती हैं।",
        "mr": "पांढऱ्या रक्तपेशी (WBC) संसर्ग किंवा सूज दर्शवू शकतात.",
        "ta": "வெள்ளை இரத்த அணுக்கள் (WBC) தொற்று அல்லது வீக்கத்திற்கு எதிர்வினையாற்றும்.",
    },
    "TSH": {
        "en": "TSH reflects thyroid gland hormone regulation.",
        "hi": "TSH थायरॉइड ग्रंथि के हार्मोन संतुलन को दर्शाता है।",
        "mr": "TSH थायरॉईड ग्रंथीच्या कार्याचे प्रमाण दर्शवते.",
        "ta": "TSH தைராய்டு சுரப்பி ஹார்மோன் சமநிலையைக் காட்டுகிறது.",
    },
    "MALARIA": {
        "en": "Malaria screening test checks for malaria parasites.",
        "hi": "मलेरिया जांच रक्त में मलेरिया परजीवी की उपस्थिति देखती है।",
        "mr": "मलेरिया चाचणी रक्तातील मलेरिया जंतू तपासते.",
        "ta": "மலேரியா பரிசோதனை இரத்தத்தில் மலேரியா ஒட்டுண்ணியைச் சரிபார்க்கிறது.",
    },
    "DENGUE": {
        "en": "Dengue serology checks markers for dengue viral infection.",
        "hi": "डेंगू जांच डेंगू वायरल संक्रमण के संकेत देखती है।",
        "mr": "डेंग्यू चाचणी डेंग्यू संसर्गाचे चिन्ह तपासते.",
        "ta": "டெங்கு பரிசோதனை டெங்கு வைரஸ் தொற்றைச் சரிபார்க்கிறது.",
    },
}


def _conf_ratio(raw: Any) -> float:
    """Normalize confidence scores stored as either 0..1 ratios or 0..100 percentages into 0.0..1.0."""
    try:
        v = float(raw or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if v <= 0.0:
        return 0.0
    if v > 1.0:
        v = min(100.0, v) / 100.0
    return round(min(1.0, v), 3)


def _flag_label(flag: str, lang: str) -> str:
    f = str(flag or "UNSPECIFIED").upper()
    labels = {
        "en": {"HIGH": "Above Lab Range", "LOW": "Below Lab Range", "ABNORMAL": "Flagged Abnormal", "NORMAL": "Within Lab Range", "UNSPECIFIED": "No Lab Range Provided"},
        "hi": {"HIGH": "सीमा से अधिक", "LOW": "सीमा से कम", "ABNORMAL": "असामान्य चिह्नित", "NORMAL": "सामान्य सीमा में", "UNSPECIFIED": "लैब सीमा उपलब्ध नहीं"},
        "mr": {"HIGH": "मर्यादेपेक्षा जास्त", "LOW": "मर्यादेपेक्षा कमी", "ABNORMAL": "असामान्य नोंद", "NORMAL": "सामान्य मर्यादेत", "UNSPECIFIED": "लॅब मर्यादा दिलेली नाही"},
        "ta": {"HIGH": "அளவை விட அதிகம்", "LOW": "அளவை விட குறைவு", "ABNORMAL": "அசாதாரணம்", "NORMAL": "இயல்பான அளவில்", "UNSPECIFIED": "ஆய்வக வரம்பு இல்லை"},
    }
    return labels.get(lang, labels["en"]).get(f, f)


def explain_medical_report(
    doc_row: dict,
    historical_docs: list[dict] | None = None,
    language: str = "en",
) -> dict[str, Any]:
    """Generate a structured, non-diagnostic, evidence-grounded explanation for a medical document."""
    lang = language if language in {"en", "hi", "mr", "ta", "te", "kn", "ml", "gu", "bn", "pa", "or"} else "en"
    ver = doc_row.get("verification") if isinstance(doc_row.get("verification"), dict) else {}
    meta = ver.get("metadata") or {}
    fields = ver.get("extracted_fields") or []
    dti = ver.get("dti") or {}
    ov = ver.get("offline_verification") or {}

    # Build historical lookup for longitudinal parameter comparison
    hist_by_code: dict[str, list[dict]] = {}
    for hdoc in historical_docs or []:
        if hdoc.get("id") == doc_row.get("id"):
            continue
        hver = hdoc.get("verification") if isinstance(hdoc.get("verification"), dict) else {}
        hdate = (hver.get("metadata") or {}).get("primary_report_date") or str(hdoc.get("uploaded_at") or "")[:10]
        for hf in hver.get("extracted_fields") or []:
            code = hf.get("canonical_code")
            if code and hf.get("numeric_value") is not None:
                hist_by_code.setdefault(code, []).append(
                    {
                        "document_id": hdoc.get("id"),
                        "document_name": hdoc.get("name") or hdoc.get("filename"),
                        "date": hdate,
                        "value": hf.get("numeric_value"),
                        "unit": hf.get("normalized_unit") or hf.get("source_unit") or "",
                        "abnormal_flag": hf.get("abnormal_flag") or "UNSPECIFIED",
                    }
                )

    explained_params: list[dict] = []
    out_of_range: list[dict] = []
    doctor_questions: list[str] = []

    for ef in fields:
        code = ef.get("canonical_code", "")
        name = ef.get("canonical_name") or ef.get("raw_name") or code
        val = ef.get("value")
        num_val = ef.get("numeric_value")
        unit = ef.get("source_unit") or ef.get("normalized_unit") or ""
        ref_range = ef.get("reference_interval") or ""
        flag = str(ef.get("abnormal_flag") or "UNSPECIFIED").upper()
        conf = _conf_ratio(ef.get("extraction_confidence", ef.get("confidence", ver.get("extraction_confidence", 0.0))))

        # Never fabricate reference ranges
        ref_display = ref_range if ref_range else "Not provided on original document"
        hint_key = "HBA1C" if code in {"HBA1C", "GLYCOSYLATEDHAEMOGLOBIN", "GLYCATEDHEMOGLOBIN"} else code
        hint_map = PARAMETER_PLAIN_HINTS.get(hint_key, {})
        plain = hint_map.get(lang) or hint_map.get("en") or (
            f"{name} was recorded as {val} {unit}".strip()
            + (f" (lab reference: {ref_range})." if ref_range else " (no lab reference range printed).")
        )

        hist_pts = sorted(hist_by_code.get(code, []), key=lambda x: x["date"])
        trend_note = None
        if hist_pts and num_val is not None:
            prev = hist_pts[-1]
            try:
                delta = round(float(num_val) - float(prev["value"]), 2)
                direction = "increased" if delta > 0 else ("decreased" if delta < 0 else "unchanged")
                trend_note = f"{direction} by {abs(delta)} {unit} vs {prev['value']} {prev['unit']} on {prev['date']}".strip()
            except Exception:
                trend_note = None

        item = {
            "canonical_code": code,
            "name": name,
            "category": ef.get("category", "GENERAL"),
            "original_value": val,
            "numeric_value": num_val,
            "unit": unit,
            "lab_reference_range": ref_display,
            "has_lab_reference_range": bool(ref_range),
            "abnormal_flag": flag,
            "flag_localized": _flag_label(flag, lang),
            "out_of_range": flag in {"HIGH", "LOW", "ABNORMAL"},
            "extraction_confidence": round(float(conf or 0.0), 3),
            "evidence_quote": ef.get("evidence_citation") or f"Page {ef.get('page', 1)}",
            "page": ef.get("page", 1),
            "plain_explanation": plain,
            "historical_values": hist_pts,
            "historical_comparison": trend_note,
        }
        explained_params.append(item)
        if item["out_of_range"]:
            out_of_range.append(item)

    for o in out_of_range[:5]:
        doctor_questions.append(
            f"My {o['name']} is {o['original_value']} {o['unit']} ({o['abnormal_flag']}, lab range: {o['lab_reference_range']}). What follow-up evaluation or treatment do you advise?"
        )
    if meta.get("medications_detected"):
        doctor_questions.append("Please review the medications listed in this document, confirm exact dosage schedule, and check for interactions.")
    if not doctor_questions:
        doctor_questions.append("Are these extracted report values within safe targets for my age and medical history?")

    ext_conf = _conf_ratio(ver.get("extraction_confidence", 0.0))
    auth_status = ver.get("status", "SOURCE_UNVERIFIED")
    authenticity_note = (
        "Source issuer independently verified."
        if auth_status == "SOURCE_VERIFIED"
        else "Extraction completed locally; independent lab source verification is pending/unavailable (this does NOT mean the document is fake)."
    )

    summary_lines = {
        "en": (
            f"Reviewed {len(explained_params)} extracted medical parameters from {doc_row.get('name') or 'report'}. "
            f"{len(out_of_range)} parameter(s) were flagged outside the lab-printed reference range. "
            f"Extraction confidence: {round(ext_conf * 100)}%. {authenticity_note}"
        ),
        "hi": (
            f"रिपोर्ट से {len(explained_params)} मेडिकल पैरामीटर निकाले गए। "
            f"{len(out_of_range)} मान लैब की संदर्भ सीमा से बाहर हैं। "
            f"यह केवल जानकारी के लिए है—निदान के लिए डॉक्टर से सलाह लें।"
        ),
        "mr": (
            f"अहवालातून {len(explained_params)} वैद्यकीय घटक काढण्यात आले. "
            f"{len(out_of_range)} घटक लॅबच्या सामान्य मर्यादेबाहेर आहेत. "
            f"ही केवळ माहिती आहे—निदानासाठी डॉक्टरांचा सल्ला घ्या."
        ),
        "ta": (
            f"அறிக்கையிலிருந்து {len(explained_params)} மருத்துவ அளவுகள் எடுக்கப்பட்டன. "
            f"{len(out_of_range)} அளவுகள் ஆய்வக வரம்புக்கு வெளியே உள்ளன. "
            f"மருத்துவ ஆலோசனைக்கு மருத்துவரை அணுகவும்."
        ),
        "te": (
            f"నివేదిక నుండి {len(explained_params)} వైద్య పారామితులు తీసుకోబడ్డాయి. "
            f"{len(out_of_range)} విలువలు ల్యాబ్ సాధారణ పరిధిలో లేవు. దయచేసి వైద్యుడిని సంప్రదించండి."
        ),
        "kn": (
            f"ವರದಿಯಿಂದ {len(explained_params)} ವೈದ್ಯಕೀಯ ಅಂಶಗಳನ್ನು ಪಡೆಯಲಾಗಿದೆ. "
            f"{len(out_of_range)} ಮೌಲ್ಯಗಳು ಲ್ಯಾಬ್ ಮಿತಿಯ ಹೊರಗಿವೆ. ದಯವಿಟ್ಟು ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
        ),
        "ml": (
            f"റിപ്പോർട്ടിൽ നിന്ന് {len(explained_params)} മെഡിക്കൽ ഘടകങ്ങൾ വേർതിരിച്ചു. "
            f"{len(out_of_range)} മൂല്യങ്ങൾ ലാബ് പരിധിക്ക് പുറത്താണ്. ഡോക്ടറെ സമീപിക്കുക."
        ),
        "gu": (
            f"રિપોર્ટમાંથી {len(explained_params)} મેડિકલ પેરામીટર મળ્યા છે. "
            f"{len(out_of_range)} મૂલ્યો લેબ મર્યાદાની બહાર છે. કૃપા કરીને ડૉક્ટરની સલાહ લો."
        ),
        "bn": (
            f"রিপোর্ট থেকে {len(explained_params)}টি মেডিকেল প্যারামিটার নেওয়া হয়েছে। "
            f"{len(out_of_range)}টি মান ল্যাব সীমার বাইরে। অনুগ্রহ করে ডাক্তারের পরামর্শ নিন।"
        ),
        "pa": (
            f"ਰਿਪੋਰਟ ਵਿੱਚੋਂ {len(explained_params)} ਮੈਡੀਕਲ ਪੈਰਾਮੀਟਰ ਮਿਲੇ ਹਨ। "
            f"{len(out_of_range)} ਮੁੱਲ ਲੈਬ ਸੀਮਾ ਤੋਂ ਬਾਹਰ ਹਨ। ਕਿਰਪਾ ਕਰਕੇ ਡਾਕਟਰ ਦੀ ਸਲਾਹ ਲਓ।"
        ),
        "or": (
            f"ରିପୋର୍ଟରୁ {len(explained_params)}ଟି ମେଡିକାଲ୍ ପାରାମିଟର ମିଳିଛି। "
            f"{len(out_of_range)}ଟି ମୂଲ୍ୟ ଲ୍ୟାବ୍ ସୀମା ବାହାରେ ଅଛି। ଦୟାକରି ଡାକ୍ତରଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ।"
        ),
    }

    from response_validator import IMAGING_LIMITATION_NOTE, IMAGING_MODALITIES_RE

    doc_label = f"{doc_row.get('name') or ''} {doc_row.get('filename') or ''} {meta.get('report_type') or ''}"
    imaging_note = None
    if IMAGING_MODALITIES_RE.search(doc_label):
        imaging_note = IMAGING_LIMITATION_NOTE.get(lang, IMAGING_LIMITATION_NOTE["en"])

    voice_script = summary_lines.get(lang, summary_lines["en"])
    if out_of_range:
        top_names = ", ".join(f"{o['name']} ({o['original_value']} {o['unit']})" for o in out_of_range[:3])
        voice_script += f" Key flagged items: {top_names}."
    if imaging_note:
        voice_script += f" {imaging_note}"

    return {
        "document_id": doc_row.get("id"),
        "filename": doc_row.get("name") or doc_row.get("filename"),
        "report_type": meta.get("report_type", "GENERAL_MEDICAL_DOCUMENT"),
        "report_date": meta.get("primary_report_date"),
        "issuer_detected": meta.get("detected_issuer_name") or "Not specified on report",
        "language": lang,
        "extraction_confidence": ext_conf,
        "dti_score": dti.get("dti_score"),
        "document_authenticity_status": auth_status,
        "offline_verification_passed": bool(ov.get("passed")),
        "authenticity_distinction_note": authenticity_note,
        "imaging_limitation_note": imaging_note,
        "summary_text": summary_lines.get(lang, summary_lines["en"]) + (f" {imaging_note}" if imaging_note else ""),
        "voice_explanation_script": voice_script,
        "parameters_count": len(explained_params),
        "out_of_range_count": len(out_of_range),
        "parameters": explained_params,
        "medications_detected": meta.get("medications_detected") or [],
        "doctor_questions": doctor_questions,
        "disclaimer": (
            "Informational medical report explanation grounded strictly in extracted text and printed lab reference ranges. "
            "Never replaces a qualified doctor's clinical diagnosis."
        ),
    }


def generate_medical_explainer_pdf(explanation: dict, patient_name: str = "") -> bytes:
    """Create a downloadable PDF summary of the AI Medical Report Explanation."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("<b>InsuraLife MEDISYNC — AI Medical Report Explanation Summary</b>", styles["Title"]),
        Spacer(1, 6),
        Paragraph(
            f"Patient: {patient_name or 'Authenticated Patient'} | File: {explanation.get('filename', '')} | "
            f"Type: {explanation.get('report_type', '')}",
            styles["Normal"],
        ),
        Paragraph(
            f"Extraction Confidence: {round(_conf_ratio(explanation.get('extraction_confidence', 0)) * 100)}% | "
            f"Authenticity Status: {explanation.get('document_authenticity_status', '')}",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph(f"<b>Summary:</b> {explanation.get('summary_text', '')}", styles["Normal"]),
        Spacer(1, 10),
    ]
    rows = [["Parameter", "Value & Unit", "Lab Reference", "Flag", "Confidence"]]
    for p in (explanation.get("parameters") or [])[:45]:
        rows.append([
            str(p.get("name", ""))[:32],
            f"{p.get('original_value', '')} {p.get('unit', '')}".strip()[:22],
            str(p.get("lab_reference_range", ""))[:26],
            str(p.get("abnormal_flag", "")),
            f"{round(_conf_ratio(p.get('extraction_confidence', 0)) * 100)}%",
        ])
    if len(rows) > 1:
        tbl = Table(rows, colWidths=[145, 95, 130, 75, 65])
        tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b988d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0dfe2")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ])
        )
        story.append(tbl)
        story.append(Spacer(1, 10))
    story.append(Paragraph("<b>Questions to Discuss With Your Doctor:</b>", styles["Heading3"]))
    for q in explanation.get("doctor_questions") or []:
        story.append(Paragraph(f"• {q}", styles["Normal"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph(f"<i>{explanation.get('disclaimer', '')}</i>", styles["Normal"]))
    doc.build(story)
    return buf.getvalue()
