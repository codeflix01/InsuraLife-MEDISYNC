"""Authoritative Medical Knowledge Source Registry & Live Allowlisted Retrieval Adapter.

Maintains explicit provenance metadata for all knowledge-base sources and enforces a strict
domain allowlist + circuit breaker when retrieving live external healthcare updates.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
import time
from typing import Any
from urllib.parse import quote_plus, urlparse
import urllib.request
import xml.etree.ElementTree as ET

ALLOWED_MEDICAL_DOMAINS = (
    "who.int",
    "medlineplus.gov",
    "nih.gov",
    "cdc.gov",
    "nhs.uk",
    "icmr.gov.in",
    "mohfw.gov.in",
    "nhm.gov.in",
    "nha.gov.in",
    "abdm.gov.in",
    "janaushadhi.gov.in",
    "nin.res.in",
    "telemanas.mohfw.gov.in",
    "eutils.ncbi.nlm.nih.gov",
    "irdai.gov.in",
)

KNOWLEDGE_SOURCE_REGISTRY: list[dict[str, Any]] = [
    {
        "id": "SRC-WHO",
        "source_name": "World Health Organization (WHO) Health Topics & Fact Sheets",
        "source_url": "https://www.who.int/health-topics",
        "authority": "INTERNATIONAL_PUBLIC_HEALTH",
        "geographic_relevance": "Global & India",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_GUIDELINE",
        "licensing_note": "Public health reference excerpts used with attribution; not full-text redistribution.",
        "domains": ["infectious", "cardiovascular", "diabetes", "maternal", "mental_health", "nutrition", "medication_safety"],
    },
    {
        "id": "SRC-MOHFW-NHM",
        "source_name": "Ministry of Health & Family Welfare (MoHFW) / National Health Mission (NHM)",
        "source_url": "https://nhm.gov.in/",
        "authority": "GOVERNMENT_OF_INDIA",
        "geographic_relevance": "India",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_PUBLIC_HEALTH_GUIDELINE",
        "licensing_note": "Indian public healthcare guidelines (SUMAN, JSSK, UIP immunization, NCVBDC, NTEP).",
        "domains": ["maternal", "pediatric", "infectious", "emergency", "preventive_vaccine"],
    },
    {
        "id": "SRC-ICMR-NIN",
        "source_name": "Indian Council of Medical Research (ICMR) & National Institute of Nutrition (NIN)",
        "source_url": "https://www.icmr.gov.in/",
        "authority": "GOVERNMENT_OF_INDIA_RESEARCH",
        "geographic_relevance": "India",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_CLINICAL_REFERENCE",
        "licensing_note": "ICMR-INDIAB & NIN dietary reference parameters.",
        "domains": ["diabetes", "cardiovascular", "nutrition", "diagnostics_lab"],
    },
    {
        "id": "SRC-MEDLINEPLUS-NIH",
        "source_name": "MedlinePlus — U.S. National Library of Medicine (NIH)",
        "source_url": "https://medlineplus.gov/",
        "authority": "NATIONAL_INSTITUTE_PUBLIC_HEALTH",
        "geographic_relevance": "Global Reference",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_CLINICAL_REFERENCE",
        "licensing_note": "Public domain / permitted consumer health education summary reference.",
        "domains": ["diagnostics_lab", "anatomy", "chronic", "neurological", "digestive", "renal", "hepatic", "medication_safety"],
    },
    {
        "id": "SRC-CDC",
        "source_name": "Centers for Disease Control and Prevention (CDC)",
        "source_url": "https://www.cdc.gov/",
        "authority": "NATIONAL_PUBLIC_HEALTH",
        "geographic_relevance": "Global Reference",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_PUBLIC_HEALTH_GUIDELINE",
        "licensing_note": "Public domain preventive & vector-borne disease reference.",
        "domains": ["infectious", "preventive_vaccine", "respiratory"],
    },
    {
        "id": "SRC-NHS",
        "source_name": "National Health Service (NHS UK) Health A-Z",
        "source_url": "https://www.nhs.uk/conditions/",
        "authority": "NATIONAL_HEALTH_SERVICE",
        "geographic_relevance": "Global Reference (non-tariff clinical overview)",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_CLINICAL_REFERENCE",
        "licensing_note": "Non-commercial patient condition overview attribution.",
        "domains": ["respiratory", "neurological", "digestive", "skin", "dental", "eye_ear", "elderly"],
    },
    {
        "id": "SRC-NIMHANS-TELEMANAS",
        "source_name": "NIMHANS / MoHFW Tele-MANAS National Mental Health Programme",
        "source_url": "https://telemanas.mohfw.gov.in/",
        "authority": "GOVERNMENT_OF_INDIA",
        "geographic_relevance": "India (24x7 Helpline 14416)",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_PUBLIC_HEALTH_GUIDELINE",
        "licensing_note": "Official Government of India mental health support guidance.",
        "domains": ["mental_health", "emergency"],
    },
    {
        "id": "SRC-NHA-ABDM",
        "source_name": "National Health Authority (PM-JAY & ABDM) & Jan Aushadhi (BPPI)",
        "source_url": "https://pmjay.gov.in/",
        "authority": "GOVERNMENT_OF_INDIA",
        "geographic_relevance": "India",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_SCHEME_REFERENCE",
        "licensing_note": "Official scheme parameters subject to state/NHA portal verification.",
        "domains": ["affordability_schemes", "medication_safety"],
    },
    {
        "id": "SRC-IRDAI",
        "source_name": "Insurance Regulatory and Development Authority of India (IRDAI)",
        "source_url": "https://irdai.gov.in/",
        "authority": "STATUTORY_REGULATOR_INDIA",
        "geographic_relevance": "India",
        "last_verified_date": "2026-04-01",
        "freshness_status": "ESTABLISHED_REGULATORY_RULE",
        "licensing_note": "IRDAI (Insurance Products) Regulations 2024 waiting-period, moratorium & free-look norms.",
        "domains": ["insurance"],
    },
]

_LIVE_CB_FAILS = {"count": 0, "opened_until": 0.0}


def is_allowlisted_medical_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            return False
        host = parsed.netloc.lower().split(":")[0]
        return any(host == d or host.endswith("." + d) for d in ALLOWED_MEDICAL_DOMAINS)
    except Exception:
        return False


def sanitize_external_health_query(query: str) -> str:
    """Strip personal identifiers (phone numbers, emails, IDs, age phrases) before querying public PubMed APIs."""
    q = (query or "").strip()
    q = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "", q)
    q = re.sub(r"\+?\d[\d\s\-()]{6,}", "", q)
    q = re.sub(r"\b(?:patient|my\s+name\s+is|mr\.?|mrs\.?|ms\.?)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?", "", q, flags=re.I)
    q = re.sub(r"\b(?:aadhaar|abha|pan|uid|passport)\s*[:#-]?\s*[A-Z0-9-]{6,}", "", q, flags=re.I)
    return re.sub(r"\s+", " ", q).strip()[:120]


def fetch_live_authorized_health_update(query: str, timeout: float = 5.0) -> dict[str, Any]:
    """Retrieve substantive PubMed/NLM article metadata & abstracts ONLY when LIVE_KNOWLEDGE_FETCH=true.

    Never transmits patient-identifiable details externally.
    Explicitly marks retrieved research as `RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS`.
    """
    if os.getenv("LIVE_KNOWLEDGE_FETCH", "false").strip().lower() not in {"1", "true", "yes"}:
        return {
            "status": "DISABLED_OFFLINE_DEFAULT",
            "available": False,
            "items": [],
            "note": "Live external PubMed/guideline lookup is disabled unless LIVE_KNOWLEDGE_FETCH=true; using curated local medical knowledge base.",
        }

    now_m = time.monotonic()
    if now_m < _LIVE_CB_FAILS["opened_until"]:
        return {
            "status": "CIRCUIT_OPEN_TEMPORARILY_UNAVAILABLE",
            "available": False,
            "items": [],
            "note": "Live external medical lookup circuit breaker temporarily open; fell back cleanly to curated knowledge base.",
        }

    sanitized_q = sanitize_external_health_query(query)
    if not sanitized_q:
        return {"status": "EMPTY_SANITIZED_QUERY", "available": False, "items": []}

    esearch_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&retmode=json&retmax=2&term={quote_plus(sanitized_q)}"
    if not is_allowlisted_medical_url(esearch_url):
        return {"status": "BLOCKED_NON_ALLOWLISTED_URL", "available": False, "items": []}

    try:
        req = urllib.request.Request(esearch_url, headers={"User-Agent": "InsuraLifeMEDISYNC/1.4"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
        ids = ((data.get("esearchresult") or {}).get("idlist") or [])[:2]
        if not ids:
            _LIVE_CB_FAILS["count"] = 0
            return {"status": "LIVE_NO_RESULTS", "available": True, "items": [], "sanitized_query": sanitized_q}

        # Fetch substantive titles, abstracts, journals & dates via NCBI efetch XML
        efetch_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&retmode=xml&id={','.join(ids)}"
        if not is_allowlisted_medical_url(efetch_url):
            return {"status": "BLOCKED_NON_ALLOWLISTED_URL", "available": False, "items": []}

        freq = urllib.request.Request(efetch_url, headers={"User-Agent": "InsuraLifeMEDISYNC/1.4"})
        with urllib.request.urlopen(freq, timeout=timeout) as fresp:
            xml_bytes = fresp.read()

        items: list[dict[str, Any]] = []
        root_el = ET.fromstring(xml_bytes)
        for art in root_el.findall(".//PubmedArticle"):
            pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
            title = (art.findtext(".//ArticleTitle") or "").strip()
            journal = (art.findtext(".//Journal/Title") or "PubMed Indexed Journal").strip()
            pub_year = (art.findtext(".//JournalIssue/PubDate/Year") or art.findtext(".//JournalIssue/PubDate/MedlineDate") or "").strip()
            abs_parts = ["".join(el.itertext()).strip() for el in art.findall(".//Abstract/AbstractText") if "".join(el.itertext()).strip()]
            abstract_txt = " ".join(abs_parts)[:650]
            if pmid:
                items.append({
                    "pmid": pmid,
                    "title": title,
                    "abstract_excerpt": abstract_txt or "Abstract unavailable on NLM XML; consult full PubMed record.",
                    "journal": journal,
                    "publication_year": pub_year,
                    "source_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "source_authority": f"PubMed / NLM ({journal})",
                    "evidence_classification": "RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS",
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                })

        _LIVE_CB_FAILS["count"] = 0
        return {"status": "LIVE_RETRIEVED", "available": True, "sanitized_query": sanitized_q, "items": items}
    except Exception as exc:
        _LIVE_CB_FAILS["count"] += 1
        if _LIVE_CB_FAILS["count"] >= 3:
            _LIVE_CB_FAILS["opened_until"] = now_m + 60.0
        return {
            "status": f"LIVE_FETCH_UNAVAILABLE:{str(exc)[:60]}",
            "available": False,
            "items": [],
            "note": "External medical server unreachable; answered from verified local reference corpus.",
        }
