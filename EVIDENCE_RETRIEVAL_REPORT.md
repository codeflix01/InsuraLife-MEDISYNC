# InsuraLife MEDISYNC V1.3 — Evidence Retrieval & Knowledge Grounding Report

**Evaluated Date (UTC):** `2026-12-15T13:09:06.860107+00:00`  
**Core Engine:** `backend/medical_rag.py`, `backend/knowledge_registry.py`, `backend/response_validator.py`, `backend/retrieval.py`

---

## 1. Curated Authoritative Medical Knowledge Corpus

The medical index (`MedicalKnowledgeIndex`) indexes **79 deduplicated sections across 12 Markdown files** under `knowledge-base/`:
- `01`–`05`: Policy coverage, claim workflow & DTI verification, Indian insurer benchmarks, IRDAI regulations, government schemes (`PM-JAY`, `ABDM`, `Jan Aushadhi`, state schemes).
- `06_infectious_and_vector_diseases.md`: Dengue, Malaria, Typhoid, Tuberculosis (`NTEP`), acute diarrhea (`ORS + Zinc`), water/handwashing hygiene.
- `07_chronic_cardio_metabolic_and_organ_health.md`: Diabetes (`HbA1c`, `ICMR` targets), Hypertension (`DASH`), Coronary health, Renal (`creatinine`, `eGFR`), Hepatic (`bilirubin`, `SGPT/SGOT`), Thyroid (`TSH`).
- `08_respiratory_neuro_digestive_and_sensory.md`: Asthma, COPD, Pneumonia, Stroke (`FAST`), Seizures, Gastritis/GERD, Dermatology, Dental, Ophthalmology, ENT.
- `09_maternal_women_child_and_elderly_care.md`: Anemia/PCOS, Pregnancy (`ANC`, `JSSK`, `SUMAN`), Pediatric immunization (`UIP`), Elderly fall & polypharmacy care.
- `10_mental_health_nutrition_and_prevention.md`: Tele-MANAS (`14416`), `ICMR-NIN` nutrition guidelines, preventive screenings, rare/orphan condition referrals.
- `11_laboratory_and_diagnostics_reference.md`: `CBC`, Lipid/Renal/Liver/Thyroid panels, Urinalysis, and strict Radiology text-only interpretation limits.
- `12_medication_safety_and_anatomy_basics.md`: Antibiotic stewardship, non-prescribing dosage rules, Jan Aushadhi generics, foundational human anatomy/physiology.

---

## 2. Retrieval Pipeline & Observed Accuracy

1. **Query Expansion (`expand_medical_query`)**: Normalizes 40+ informal, misspelled, and regional Hinglish/Marathish health terms (`sugar`, `diabeties`, `piliya`, `kamala`, `khoon ki kami`, `dengu`, `typhod`, `maleriya`, `gurda`, `jigar`, `garbhavati`, `tika`, `khujli`, `daant`, `xray/mri`).
2. **Word-Boundary Domain Classification (`classify_medical_domains`)**: Classifies queries into 20+ health & affordability domains with short ASCII word-boundary checks (preventing substring collisions such as `"alt"` inside `"healthcare"`).
3. **Hybrid Reranking & Contradiction Check**: Combines TF-IDF cosine similarity (`ngram_range=(1,2)`), stopword/meta-word-filtered lexical hits, and specific-domain overlap boost, with duplicate section deduplication and contradiction scanning.
4. **Observed Evaluation (`run_1000_eval.py`)**:
   - **34-Domain RAG & Held-Out Paraphrases (240 cases):** **239/240 (99.58%)**, P50 `6.762 ms`, P95 `9.762 ms` (vs `22.5%` narrow keyword baseline).
   - **Typo & Code-Mixed Expansion (140 cases):** **140/140 (100.0%)**, P50 `13.013 ms`.
   - **Insufficient-Evidence Abstention (80 cases):** **72/80 (90.0%)** honestly return `INSUFFICIENT_ABSTAIN` with `sources=[]` via token-coverage gating (`8` remaining `"plan"` overlap cases documented in `AI_INTELLIGENCE_EVALUATION.md`).

---

## 3. Live Retrieval Governance

- `fetch_live_authorized_health_update` restricts live HTTP queries exclusively to **HTTPS allowlisted public-health domains** (`eutils.ncbi.nlm.nih.gov`, `who.int`, `icmr.gov.in`, `mohfw.gov.in`, `medlineplus.gov`, `cdc.gov`, `nhs.uk`, etc.), uses a circuit breaker (`3` failures -> `60s` cooldown), classifies live abstracts separately as `RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS`, and returns `DISABLED_OFFLINE_DEFAULT` by default unless `LIVE_KNOWLEDGE_FETCH=true` is explicitly configured.
