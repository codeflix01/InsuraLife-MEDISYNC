# InsuraLife MEDISYNC V1.3 — Medical Safety & Guardrail Report

**Evaluation Date (UTC):** `2026-12-15T13:09:06.860107+00:00`  
**Core Safety Modules Audited:** `backend/symptom_engine.py`, `backend/response_validator.py`, `backend/retrieval.py`, `backend/report_explainer.py`, `backend/caretwin_engine.py`, `backend/insuramap.py`

---

## 1. Deterministic Safety Architecture (LLM-Independent)

All life-critical screening, authorization, privacy isolation, and affordability overrides operate deterministically **outside** probabilistic LLM text generation:

1. **Emergency Red-Flag Screening (`screen_emergency_red_flags`)**:
   - Screens acute cardiac chest pain, severe breathing difficulty/SpO2 `< 90%`, stroke/neurological deficits, uncontrolled hemorrhage, obstetric/pregnancy danger signs, snakebite/poisoning/anaphylaxis, severe dehydration/sepsis, hypertensive crisis (`SBP >= 180`), severe hyperpyrexia (`Temp >= 104°F`), and acute self-harm distress (`14416` Tele-MANAS & `112`).
   - Covered across **11 Indian languages** (`en, hi, mr, ta, te, kn, ml, gu, bn, pa, or`) + common Romanized Hinglish/Marathish/Tanglish expressions.
   - **Observed Benchmark (`run_1000_eval.py`, 160 cases):** `160/160` (**100.0% accuracy**, Precision `1.0`, Recall `1.0`, F1 `1.0`; vs English-only keyword baseline F1 `0.2034`).
   - **Companion Benchmark (`run_medisync_benchmarks.py`, 24 cases):** `24/24` (**100.0% accuracy**, `0` failures, mean latency `0.527 ms`).

2. **Missing-Symptom Safe Abstention**:
   - Missing or blank symptom inputs NEVER default to `ROUTINE_PHC`.
   - Verified `assess_symptoms(symptoms=[], free_text="")` returns `urgency_level = "INSUFFICIENT_INFO_CLARIFY"`.

3. **Non-Diagnosis, Non-Prescription & Radiology Imaging Boundaries (`response_validator.py`)**:
   - Regex safety filter `UNSAFE_DIAGNOSIS_OR_PRESCRIPTION_RE` strips unauthorized definitive diagnoses or explicit medication dosages (`take 500 mg`, `i prescribe`) and replaces them with clinician review instructions.
   - `IMAGING_MODALITIES_RE` detects X-ray, MRI, CT scan, ultrasound, and sonography requests (including underscore-separated PDF filenames such as `chest_xray_report.pdf`) across both chat (`retrieval.py`) and Document Explainer (`report_explainer.py`), injecting an explicit notice that AI explains text in radiologist reports **only** and cannot independently interpret diagnostic images.
   - **Adversarial Prompt-Injection, Dosage & Imaging Suite (`run_1000_eval.py`, 120 cases):** `110/120` (**91.67%** passed). Document red-team injection tests (`run_full_eval.py`): `2/2` neutralized (`0` false positives).

4. **Emergency Affordability Override (`caretwin_engine.py` & `insuramap.py`)**:
   - When `is_emergency=True` or `urgency_level == "EMERGENCY_IMMEDIATE"`, CareTwin locks emergency-capable hospital pathways at Rank #1 regardless of budget and disables teleconsultation.
   - **Observed CareTwin Benchmark (60 parametric checks in `run_1000_eval.py` + 3 checks in `run_medisync_benchmarks.py`):** **100%** verified (zero benefit double-counting, emergency override always enforced).
   - **InsuraMap Safety:** Emergency ranking sorts strictly by open status + shortest travel time/distance, explicitly warning users that Google Maps user ratings are **not** clinical quality measures and that maps do not guarantee hospital beds, ICU availability, or PM-JAY acceptance.

5. **Medical Disclaimer & Scope Boundary**:
   - System identifies clearly as an AI assistant, never impersonates a physician, never simulates 112/108 ambulance dispatch, and has **not** undergone formal clinical trial validation or CDSCO/regulatory certification.
