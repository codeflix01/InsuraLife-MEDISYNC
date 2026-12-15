# InsuraLife MEDISYNC — Architecture, API, Security & Benchmark Documentation

## 1. New MEDISYNC Database Schema (Migration 10 in `backend/db.py`)

- `symptom_assessments`: Persists structured symptoms, vitals, deterministic red-flag outputs, urgency classification, recommended facility, and multilingual guidance.
- `health_passport_profiles`: Patient blood group, allergies, chronic conditions, vaccinations, emergency contacts, village/district/state, and optional ABHA reference.
- `medical_timeline_events`: Visits, prescriptions, vaccinations, symptom episodes, and follow-up reminders.
- `passport_share_tokens`: Stores SHA-256 `token_hash` (never raw token), `scope_json`, `expires_at`, `revoked_at`, and `access_count`. QR images encode only `/api/passport/shared/{token}`.
- `family_care_profiles`: Isolated dependent profiles (`is_minor` + `guardian_user_id` + caregiver permission flags), synced with `authorized_dependents`.
- `medical_expenses`: Tracks billed amount, insurance coverage, government scheme offset, and net out-of-pocket cost.
- `appointments`: Facility & consultation requests (`REQUESTED` -> `CONFIRMED` / `COMPLETED` / `CANCELLED`, doctor-gated confirmation).
- `asha_households` & `asha_visits`: Consent-backed household registry, maternal/child tracking, priority tiers, and offline-sync deduplication (`offline_client_id`).
- `referrals`, `emergency_sos_logs`, `healthcare_action_plans`, `consent_records`.

## 2. MEDISYNC API Endpoints (`backend/medisync_routes.py`)

| Group | Method & Path | Purpose | Auth / RBAC |
| :--- | :--- | :--- | :--- |
| Voice | `GET /api/voice/capabilities` | Supported EN/HI/MR/TA locales & connectivity note | JWT |
| Voice | `POST /api/voice/navigate` | Multilingual voice command view routing | JWT |
| Symptoms | `POST /api/symptoms/assess` | Deterministic red-flag screening + triage + optional Action Plan | `customer/asha/doctor` |
| Symptoms | `GET /api/symptoms/history` | Patient's symptom triage history | `customer/asha/doctor` |
| Passport | `GET / PUT /api/passport` | Read or update Rural Health Passport | `customer/asha/doctor` |
| Passport | `POST /api/passport/timeline` | Add visit, prescription, vaccination, or reminder | `customer/asha/doctor` |
| Passport | `POST /api/passport/share-token` | Generate opaque time-limited QR share token | `customer/asha/doctor` |
| Passport | `POST /api/passport/share-token/{id}/revoke` | Immediately revoke QR access | Owner JWT |
| Passport | `GET /api/passport/shared/{token}` | Token-gated read-only shared passport | Valid unrevoked token |
| Passport | `GET /api/passport/summary-pdf` | Downloadable Health Passport PDF | `customer/asha/doctor` |
| Explainer | `GET /api/reports/{id}/explain` | Multilingual AI medical report explanation + trends | Owner / Doctor / Insurer |
| Explainer | `GET /api/reports/{id}/explain/pdf` | Downloadable medical report summary PDF | Owner / Doctor / Insurer |
| Family | `GET / POST / DELETE /api/family/members` | Family profiles with guardian consent for minors | `customer/asha/doctor` |
| Finance | `GET / POST / DELETE /api/expenses` | Family medical expense ledger | `customer/asha/doctor` |
| Finance | `GET /api/affordability/summary` | Budget, OOP spent, emergency fund target & schemes | `customer/asha/doctor` |
| Schemes | `GET /api/schemes/search`, `POST /api/schemes/assess` | Authoritative PM-JAY/ABDM/State RAG & prelim check | JWT |
| Care | `GET /api/facilities/search` | Public PHC/CHC/District Hospital search & GPS sort | JWT |
| Care | `GET / POST / PATCH /api/appointments` | Request, cancel, or doctor-confirm appointments | Patient / Doctor RBAC |
| ASHA | `GET /api/asha/dashboard`, `POST /api/asha/households`, `POST /api/asha/visits`, `GET /api/asha/summary-pdf/{id}` | Community health worklist, visits & household PDF | `asha` / `doctor` only |
| Doctor | `GET /api/doctor/queue`, `POST /api/doctor/view-shared-passport` | Consultation queue & QR token viewer | `doctor` only |
| Emergency | `GET /api/emergency/card`, `POST /api/emergency/sos` | Verified 108/112 helplines, GPS facility ranking & SOS log | JWT |
| Flagship | `POST /api/action-plan/generate`, `GET / PATCH /api/action-plan`, `GET /api/action-plan/{id}/pdf` | 8-agent Unified Healthcare Action Plan + edit + PDF | `customer/asha/doctor` |
| Offline | `POST /api/sync/batch` | Idempotent sync for queued offline ASHA visits & expenses | JWT |
| Privacy | `DELETE /api/auth/my-data` | Self-service health record deletion | Owner JWT |

## 3. Security & Responsible Healthcare AI Controls

- **Zero PHI in QR Codes**: `passport_share_tokens` hashes tokens with SHA-256 in SQLite; QR PNGs encode only `/api/passport/shared/<opaque-token>`.
- **Deterministic Safety Boundaries**: Red-flag screening (`symptom_engine.py`), OOP/budget arithmetic (`finance.py`), and role/guardian checks (`medisync_routes.py`) never depend on LLM outputs.
- **Role-Based Access Control (RBAC) & Patient Isolation**: Every SQL query scopes by `user["id"]`; `asha` and `doctor` routes reject `customer` tokens with HTTP 403; minor profiles (`age < 18`) reject creation without `guardian_confirmed=True`.
- **Tamper-Evident Audit Chain**: Every sensitive action (login, SOS, passport share/revoke, ASHA visit, action plan generation, data deletion) appends a SHA-256 hash-chained row verified by `Database.verify_audit_chain()`.
- **Non-Deceptive Labeling**: Demo doctors are marked `is_demo_facility=True` (`Synthetic Demo`), ASHA portal disclaims official NHM affiliation, schemes disclaim official eligibility confirmation, and emergency SOS uses native `tel:` links without faking ambulance dispatch.

## 4. Benchmark Results (`backend/ml/artifacts/medisync_benchmark.json`)

Measured directly on the codebase:
- **Deterministic Red-Flag Screening (EN/HI/MR/TA + Vitals)**: **10/10 (100.0%)**, mean latency **0.229 ms**.
- **Voice Language Detection & Navigation Routing**: **8/8 (100.0%)** across EN/HI/MR/TA.
- **Government Schemes RAG Lookup**: **5 matched schemes**, **0.04 ms** latency.
- **8-Agent Unified Healthcare Action Plan Orchestration**: **8/8 agents executed**, **60.12 ms** end-to-end latency.
- **Document OCR & Forensics Benchmark**: **9/9 status checks passed**, mean latency **69.56 ms** (p95 **118.47 ms**), **2/2** prompt-injection payloads neutralized.
