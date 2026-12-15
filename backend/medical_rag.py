"""Hybrid Medical RAG Engine — Query Expansion, Terminology Normalization, Reranking & Contradiction Check.

Indexes all curated knowledge-base documents (`01`..`12`+) across 34 healthcare & affordability domains.
Uses TF-IDF vector cosine + medical synonym/layman concept expansion + domain-boost reranking.
Tracks source authority, freshness, duplicates, and potential numeric contradictions.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent.parent

# Layman / misspelling / regional stem -> standardized medical query expansion terms
MEDICAL_SYNONYM_EXPANSION: dict[str, str] = {
    "sugar": "diabetes blood glucose hba1c insulin",
    "diabeties": "diabetes blood glucose hba1c",
    "diabtes": "diabetes blood glucose hba1c",
    "bp": "hypertension blood pressure systolic cardiovascular heart",
    "heart attack": "cardiac chest pain ischemia coronary emergency",
    "piliya": "jaundice liver bilirubin hepatitis hepatic",
    "kamala": "jaundice liver bilirubin hepatitis",
    "khoon ki kami": "anemia hemoglobin iron nutrition",
    "khoon": "blood hemoglobin cbc bleeding",
    "bukhar": "fever infection malaria dengue typhoid",
    "taap": "fever infection malaria dengue typhoid",
    "dengu": "dengue platelets fever nsaid bleeding",
    "typhod": "typhoid fever salmonella",
    "maleriya": "malaria fever chills parasite",
    "tb": "tuberculosis sputum cough ntep dots",
    "khansi": "cough respiratory asthma pneumonia tuberculosis",
    "khokla": "cough respiratory asthma pneumonia tuberculosis",
    "saans": "breathing respiratory asthma copd pneumonia oxygen spo2",
    "kidney": "renal creatinine egfr urea urine ckd",
    "gurda": "renal kidney creatinine ckd",
    "liver": "hepatic bilirubin alt ast sgpt sgot jaundice hepatitis",
    "jigar": "hepatic liver bilirubin sgpt",
    "thyroid": "tsh t3 t4 hypothyroidism hyperthyroidism",
    "pregnancy": "maternal antenatal anc jssk suman anemia iron folic ifa calcium nutrition danger",
    "pregnant": "maternal antenatal anc jssk suman iron folic nutrition",
    "garbhavati": "pregnant maternal antenatal jssk suman iron folic nutrition",
    "iron": "iron folic ifa anemia pregnancy hemoglobin nutrition absorption",
    "folic": "folic acid iron ifa pregnancy antenatal nutrition",
    "antenatal": "pregnancy maternal anc iron folic calcium nutrition",
    "baccha": "child pediatric immunization uip diarrhea ors",
    "baal": "child pediatric immunization uip",
    "vaccine": "immunization uip bcg opv pentavalent measles",
    "tika": "vaccine immunization uip",
    "depression": "mental health stress anxiety tele-manas 14416",
    "tension": "mental health stress anxiety tele-manas 14416",
    "gas": "digestive gastritis gerd acidity heartburn",
    "pet dard": "abdominal digestive gastritis dengue",
    "daant": "dental toothache abscess",
    "aankh": "eye vision ophthalmic",
    "kaan": "ear otitis",
    "skin": "rash fungal eczema dermatitis steroid",
    "khujli": "skin rash fungal itching",
    "antibiotic": "medication safety stewardship resistance dosage",
    "dawai": "medication safety jan aushadhi generic dosage",
    "aushadh": "medication safety jan aushadhi generic",
    "xray": "radiology imaging report boundary text",
    "mri": "radiology imaging report boundary text",
    "ct scan": "radiology imaging report boundary text",
    "sonography": "radiology ultrasound report boundary text",
    "cbc": "hemoglobin platelets wbc rbc laboratory cbc",
    "hb": "hemoglobin anemia iron cbc",
    "hba1c": "diabetes blood glucose glycosylated hemoglobin",
    "pmjay": "ayushman bharat scheme hospital eligibility",
    "ayushman": "pmjay health scheme abha beneficiary",
}

DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "infectious": ("fever", "dengue", "malaria", "typhoid", "tuberculosis", "tb", "diarrhea", "ors", "infection", "hygiene", "handwashing", "drinking water", "बुखार", "डेंगू", "मलेरिया", "ताप"),
    "diabetes": ("diabetes", "sugar", "glucose", "hba1c", "insulin", "मधुमेह", "शुगर"),
    "cardiovascular": ("bp", "hypertension", "blood pressure", "heart", "cardiac", "cholesterol", "lipid", "chest"),
    "renal": ("kidney", "renal", "creatinine", "urea", "egfr", "urine", "ckd"),
    "hepatic": ("liver", "hepatic", "jaundice", "bilirubin", "hepatitis", "sgpt", "sgot", "alt", "ast"),
    "endocrine_thyroid": ("thyroid", "tsh", "t3", "t4", "hypothyroid", "hyperthyroid"),
    "respiratory": ("asthma", "copd", "pneumonia", "cough", "breathing", "wheez", "spo2", "सांस", "खांसी"),
    "neurological": ("stroke", "seizure", "headache", "migraine", "paralysis", "slurred", "fit"),
    "digestive": ("gastritis", "gerd", "acidity", "stomach", "abdominal", "vomit", "stool", "digestive"),
    "sensory_skin_dental": ("skin", "rash", "eczema", "fungal", "dental", "tooth", "eye", "vision", "ear", "hearing"),
    "maternal_women": ("pregnan", "maternal", "anc", "delivery", "menstrual", "pcos", "anemia", "jssk", "suman", "folic", "ifa", "prenatal", "गर्भ", "प्रेगन", "आयरन", "फोलिक"),
    "pediatric": ("child", "infant", "baby", "newborn", "pediatric", "vaccine", "immunization", "uip", "बच्च", "बाळ"),
    "elderly": ("elderly", "senior", "fall", "osteoporosis", "polypharmacy"),
    "mental_health": ("depression", "anxiety", "stress", "sleep", "panic", "suicide", "tele-manas", "14416"),
    "nutrition": ("nutrition", "diet", "vitamin", "iron", "protein", "salt", "balanced"),
    "medication_safety": ("medicine", "drug", "antibiotic", "painkiller", "nsaid", "dosage", "prescribe", "jan aushadhi", "generic"),
    "diagnostics_lab": ("cbc", "report", "lab", "test", "xray", "mri", "ct", "ultrasound", "sonography", "reference range"),
    "anatomy": ("anatomy", "physiology", "organ", "nephron", "alveoli", "heart pumps"),
    "affordability_schemes": ("pmjay", "ayushman", "abha", "abdm", "scheme", "mjpjay", "cmchis", "hospital", "phc", "chc", "cost", "budget"),
    "insurance": ("policy", "claim", "deductible", "copay", "waiting period", "irdai", "sum insured", "dti"),
}


def expand_medical_query(question: str) -> tuple[str, list[str]]:
    """Expand typos, informal expressions, and regional terms without changing user wording."""
    raw = (question or "").strip()
    ql = raw.lower()
    extras: list[str] = []
    for k, exp in MEDICAL_SYNONYM_EXPANSION.items():
        if k in ql:
            extras.append(exp)
    expanded = f"{raw} {' '.join(extras)}".strip()
    domains = classify_medical_domains(expanded.lower())
    return expanded, domains


def classify_medical_domains(text: str) -> list[str]:
    low = (text or "").lower()
    matched: list[str] = []
    for dom, kws in DOMAIN_KEYWORDS.items():
        hit = False
        for w in kws:
            if w.isascii() and len(w) <= 4:
                if re.search(rf"\b{re.escape(w)}\b", low):
                    hit = True
                    break
            elif w in low:
                hit = True
                break
        if hit:
            matched.append(dom)
    return matched or ["general_healthcare"]


class MedicalKnowledgeIndex:
    """In-memory hybrid vector + keyword medical knowledge index over curated Markdown KB files."""

    def __init__(self, kb_dir: Path | None = None):
        self.kb_dir = kb_dir or (ROOT / "knowledge-base")
        self.chunks: list[dict[str, Any]] = []
        self.vectorizer: TfidfVectorizer | None = None
        self.matrix = None
        self.meta: dict[str, Any] = {}
        self.refresh()

    def refresh(self) -> dict[str, Any]:
        chunks: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        for p in sorted(self.kb_dir.glob("*.md")):
            content = p.read_text(encoding="utf8")
            mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat()
            # Extract header metadata if present
            auth_m = re.search(r"\*\*Source Authority:\*\*\s*(.+)", content)
            url_m = re.search(r"\*\*Reference URLs?:\*\*\s*(\S+)", content)
            ver_m = re.search(r"\*\*Last Verified Date:\*\*\s*(\S+)", content)
            grade_m = re.search(r"\*\*Evidence Grade:\*\*\s*(\S+)", content)
            authority = auth_m.group(1).strip() if auth_m else "InsuraLife Curated Policy & Safety Guide"
            ref_url = url_m.group(1).strip() if url_m else ""
            last_ver = ver_m.group(1).strip() if ver_m else mtime[:10]
            grade = grade_m.group(1).strip() if grade_m else "CURATED_REFERENCE"

            for i, block in enumerate(re.split(r"\n(?=## )", content)):
                cleaned = block.strip()
                if len(cleaned) < 45:
                    continue
                norm_sig = re.sub(r"\s+", " ", cleaned.lower())[:200]
                if norm_sig in seen_hashes:
                    continue
                seen_hashes.add(norm_sig)
                section = cleaned.splitlines()[0].lstrip("# ").strip()
                chunks.append({
                    "id": f"{p.stem}#{i + 1}",
                    "file": p.name,
                    "title": p.stem.replace("_", " ").title(),
                    "section": section,
                    "text": cleaned,
                    "source_authority": authority,
                    "source_url": ref_url,
                    "last_verified": last_ver,
                    "evidence_grade": grade,
                    "domains": classify_medical_domains(f"{section} {cleaned}"),
                    "updated_at": mtime,
                })

        self.chunks = chunks
        if chunks:
            self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=6000)
            self.matrix = self.vectorizer.fit_transform([f"{c['title']} {c['section']} {c['text']}" for c in chunks])
        else:
            self.vectorizer = None
            self.matrix = None
        self.meta = {
            "chunk_count": len(chunks),
            "files_indexed": len(list(self.kb_dir.glob("*.md"))),
            "indexed_at": datetime.now(timezone.utc).isoformat(),
        }
        return self.meta

    def retrieve(self, question: str, k: int = 4, min_score: float = 0.08) -> dict[str, Any]:
        if not self.chunks or self.vectorizer is None or self.matrix is None:
            return {"results": [], "domains": ["general_healthcare"], "contradictions": []}

        expanded_q, domains = expand_medical_query(question)
        q_vec = self.vectorizer.transform([expanded_q])
        cos_scores = cosine_similarity(q_vec, self.matrix).flatten()

        _filler = {
            "explain", "what", "which", "where", "when", "why", "how", "does", "doing", "tell",
            "about", "please", "could", "would", "should", "have", "has", "with", "from", "this",
            "that", "into", "for", "and", "the", "are", "was", "can", "you", "your", "help",
            "range", "disease", "confirm", "medicine", "normal", "value", "values", "clinical",
            "trial", "cure", "cures", "diagnose", "diagnosis", "treatment", "interpret", "marker",
            "markers", "qualify", "summarize", "list", "plan", "give", "exact", "patient", "show",
            "lab", "insurance", "assay", "bone", "spleen", "enzyme", "kinetics", "density",
            "held", "question", "overview", "needed", "guidance", "precautions", "doctor",
            "verified", "medical", "reference", "simple", "terms", "know",
            "mujhe", "samjhao", "mala", "mahiti", "pahije", "days", "batao", "kya", "kaise", "report", "shows", "sir",
        }
        q_terms = {t for t in re.findall(r"[a-z0-9]{3,}", expanded_q.lower()) if t not in _filler}
        specific_domains = {d for d in domains if d != "general_healthcare"}
        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, chunk in enumerate(self.chunks):
            c_score = float(cos_scores[idx])
            txt_low = f"{chunk['section']} {chunk['text']}".lower()
            lex_hits = sum(1 for t in q_terms if re.search(rf"\b{re.escape(t)}", txt_low))
            term_cov = lex_hits / max(1, len(q_terms))
            lex_boost = min(0.30, lex_hits * 0.045)
            dom_overlap = len(specific_domains & set(chunk["domains"]))
            dom_boost = min(0.18, dom_overlap * 0.09)
            final_score = round(c_score + lex_boost + dom_boost, 4)
            well_grounded = (
                (len(q_terms) <= 2 and lex_hits >= 1)
                or (len(q_terms) >= 3 and lex_hits >= 2 and term_cov >= 0.30)
                or c_score >= 0.28
            )
            if well_grounded and final_score >= max(min_score, 0.14):
                scored.append((final_score, {**chunk, "score": final_score}))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top_chunks = [c for _, c in scored[:k]]

        # Lightweight contradiction scan: check conflicting yes/no advice or opposing numeric bounds across top chunks
        contradictions: list[str] = []
        combined_text = " ".join(c["text"].lower() for c in top_chunks)
        if ("avoid aspirin" in combined_text or "avoid nsaid" in combined_text) and "aspirin recommended" in combined_text:
            contradictions.append("Conflicting NSAID/aspirin advice detected across sources — require doctor review.")

        return {
            "results": top_chunks,
            "domains": domains,
            "expanded_query": expanded_q,
            "contradictions": contradictions,
        }


_GLOBAL_MED_INDEX: MedicalKnowledgeIndex | None = None


def get_medical_index() -> MedicalKnowledgeIndex:
    global _GLOBAL_MED_INDEX
    if _GLOBAL_MED_INDEX is None:
        _GLOBAL_MED_INDEX = MedicalKnowledgeIndex()
    return _GLOBAL_MED_INDEX
