# InsuraLife MEDISYNC V1.3 — Knowledge Source & Integration Registry

All medical and scheme knowledge references carry explicit authority, URL, verification date, freshness grade, and licensing metadata (`backend/knowledge_registry.py`).

## 1. Curated Public Health & Regulatory Sources

| Registry ID | Source Name | Official URL | Authority Tier | Geographic Relevance | Last Verified | Freshness Grade |
|---|---|---|---|---|---|---|
| `SRC-WHO` | World Health Organization (WHO) Health Topics | https://www.who.int/health-topics | `INTERNATIONAL_PUBLIC_HEALTH` | Global & India | `2026-04-01` | `ESTABLISHED_GUIDELINE` |
| `SRC-MOHFW-NHM` | Ministry of Health & Family Welfare / NHM | https://nhm.gov.in/ | `GOVERNMENT_OF_INDIA` | India | `2026-04-01` | `ESTABLISHED_PUBLIC_HEALTH_GUIDELINE` |
| `SRC-ICMR-NIN` | Indian Council of Medical Research / NIN | https://www.icmr.gov.in/ | `GOVERNMENT_OF_INDIA_RESEARCH` | India | `2026-04-01` | `ESTABLISHED_CLINICAL_REFERENCE` |
| `SRC-MEDLINEPLUS-NIH` | MedlinePlus — U.S. NLM / NIH | https://medlineplus.gov/ | `NATIONAL_INSTITUTE_PUBLIC_HEALTH` | Global Reference | `2026-04-01` | `ESTABLISHED_CLINICAL_REFERENCE` |
| `SRC-CDC` | Centers for Disease Control and Prevention | https://www.cdc.gov/ | `NATIONAL_PUBLIC_HEALTH` | Global Reference | `2026-04-01` | `ESTABLISHED_CLINICAL_REFERENCE` |
| `SRC-NHS` | NHS Health A to Z | https://www.nhs.uk/conditions/ | `NATIONAL_PUBLIC_HEALTH` | Global Reference | `2026-04-01` | `ESTABLISHED_CLINICAL_REFERENCE` |
| `SRC-TELEMANAS` | Tele-MANAS (MoHFW / NIMHANS `14416`) | https://telemanas.mohfw.gov.in/ | `GOVERNMENT_OF_INDIA` | India | `2026-04-01` | `VERIFIED_PUBLIC_HELPLINE` |
| `SRC-NHA-JANAUSHADHI` | NHA PM-JAY / ABDM & Jan Aushadhi | https://nha.gov.in/ | `GOVERNMENT_OF_INDIA` | India | `2026-04-01` | `VERIFIED_GOVERNMENT_SCHEME_REF` |
| `SRC-IRDAI` | Insurance Regulatory and Development Authority of India | https://irdai.gov.in/ | `STATUTORY_REGULATOR_INDIA` | India | `2026-04-01` | `ESTABLISHED_REGULATORY_RULE` |

---

## 2. Live Facility & External Data Compliance

- **InsuraMap (Google Maps Platform):**
  - Uses ephemeral transient memory caching (`<= 1800s`) for Geocoding, Places API (New), and Routes API v2 responses; **never** permanently archives restricted bulk Google Places data.
  - Persistent `saved_facilities` SQL table stores **only** user-selected `place_id`, display name, category, and permitted Google Maps URL.
  - Clearly distinguishes `GOOGLE_ROUTES_API` road distance/time from `HAVERSINE_STRAIGHT_LINE` fallback and marks Google user ratings strictly non-clinical.
- **Allowlisted Live Research (`fetch_live_authorized_health_update`):**
  - Restricted strictly to `eutils.ncbi.nlm.nih.gov` and curated government/public-health domains listed in `ALLOWED_MEDICAL_DOMAINS`, tagging PubMed abstracts `RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS`.
