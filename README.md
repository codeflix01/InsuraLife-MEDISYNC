# InsuraLife MEDISYNC — Agentic AI-Powered Rural Healthcare Ecosystem

**HACKTRON 2026 | Multilingual Voice-First Rural Healthcare AI & Affordability Intelligence**

- **Live Website (Vercel):** https://insuralife-medisync.vercel.app/
- **Live Backend API (Railway):** https://insuralife-medisync-production.up.railway.app
- **Public GitHub Repository:** https://github.com/codeflix01/InsuraLife-MEDISYNC

---

## 1. Project Overview & Problem Statement

Rural and semi-urban families across India face a triple barrier to timely healthcare: **medical illiteracy** (complex English lab reports and discharge summaries), **navigation & distance barriers** (finding functioning PHCs, CHCs, pediatric, maternity, or emergency care), and **financial fear** (unpredictable out-of-pocket costs despite public schemes such as PM-JAY, MJPJAY, and CMCHIS).

**InsuraLife MEDISYNC** unifies conversational AI voice assistance, offline medical document intelligence, live facility discovery, patient health portability, and healthcare affordability simulation into one human-centric multilingual ecosystem built on top of the preserved InsuraLife risk, OCR, and financial platform.

---

## 2. Key Innovations

1. **InsuraCall AI (LiveKit WebRTC + Sarvam AI Voice Companion):** Low-latency, bidirectional internet voice assistant across 11 Indian languages (featured **English, Hindi, Marathi, Tamil**) with automatic spoken language detection (`saarika:v2.5`), natural `bulbul:v3` TTS, barge-in interruption, echo cancellation, noise suppression, mute/end-call mic release, and instant text fallback. *(Preserves live LiveKit SIP dispatch rule `SDR_ksevtsdfLwyz` and `medisync-sip-agent` worker for zero-rebuild `+91` Indian SIP connection when a KYC-approved Indian number is attached.)*
2. **8 Collaborating MEDISYNC Specialist Agents & Execution Dashboard:** Coordinated workflow DAG (`Health Assessment`, `Medical Intelligence`, `Document Verification`, `Emergency Response`, `Healthcare Connectivity`, `Healthcare Affordability`, `Care Continuity`, `Multilingual Voice`) outputting an editable **Unified Healthcare Action Plan** with real backend latency, tool traces, and evidence citations (restricted cleanly from patient clutter).
3. **CareTwin AI & CareBarrier AI:** Interactive side-by-side comparison across Government, Scheme-Assisted, Private, and Teleconsultation pathways with live travel distance/duration inputs, household budget what-if sliders, double-counting prevention, and mandatory medical-urgency override.
4. **VoiceBack AI & CareLoop:** Patient teach-back comprehension verification paired with persistent end-to-end care continuity tracking (`Check-in` -> `PHC/Specialist` -> `Follow-up`).
5. **InsuraMap — Live Healthcare Discovery (OpenStreetMap + Google Maps Ready):** Policy-compliant OpenStreetMap (`Nominatim` + `Overpass` + `OSRM` driving routes + interactive embedded map + polite throttling + 30-min cache) alongside Google Maps Platform adapters when authorized — supporting rural radius expansion (`5 km -> 50 km`), village/PIN/GPS search, Emergency SOS `112`/`108` one-tap dialing, and honest omission of unverified fields.
6. **Offline Medical Intelligence, Report Explainer & Document Trust Index (DTI):** Local RapidOCR ONNX + `pymupdf` + `pikepdf` extraction paired with 8-axis offline verification separating extraction confidence from issuer verification, plain-language parameter breakdowns, reference ranges, and PDF exports.
7. **34-Domain Medical RAG + 15-Stage Safety Validator:** Grounded across curated `WHO`, `MoHFW/NHM`, `ICMR/NIN`, `MedlinePlus/NIH`, `CDC`, `NHS`, `Tele-MANAS 14416`, `NHA`, and `IRDAI` sources with deterministic red-flag emergency screening (independent of LLM availability), non-diagnosis/non-dosage guardrails, numeric/unit validation, insufficient-evidence abstention, and PII-stripped optional PubMed retrieval.
8. **Rural Health Passport, Family Health, Govt Schemes, ASHA & Doctor Portals & Offline PWA:** Time-limited revocable QR Health Passport (zero PHI in QR payload), isolated child/dependent records with guardian authorization, PM-JAY / ABDM / Jan Aushadhi / JSSK / MJPJAY / CMCHIS checklists, and encrypted consent-gated IndexedDB/local offline queues with reconnect sync and logout cleanup.

---

## 3. Architecture & Multi-Agent Pipeline

```mermaid
flowchart LR
    U["Patient / Family / ASHA / PHC Doctor (React PWA + Offline Vault)"] -->|"LiveKit WebRTC Audio & REST"| FE["Vite React PWA + Service Worker (Vercel)"]
    FE -->|"HTTPS / JWT / Rate Limit"| API["FastAPI Backend Python 3.12 (Railway)"]
    API --> ORCH["WorkflowOrchestrator + 8 MEDISYNC Agents"]
    ORCH --> LK["LiveKit AgentServer + Sarvam STT/TTS + Gemini LLM"]
    ORCH --> SYM["Deterministic Red-Flag & Symptom Engine"]
    ORCH --> OCR["RapidOCR ONNX + pikepdf + DTI + Report Explainer"]
    ORCH --> RAG["Medical RAG (34 Domains) + 15-Stage Safety Validator"]
    ORCH --> MAP["InsuraMap (OpenStreetMap Nominatim/Overpass/OSRM + Google Maps Ready)"]
    ORCH --> FIN["InsuraFinance + CareTwin Pathways"]
    ORCH --> DB[("PostgreSQL / SQLite Adapter + SHA-256 Audit Chain")]
```

```mermaid
flowchart TD
    IN["Trigger: Voice Query / Symptom Intake / Medical Report Upload"] --> A1["1. Health Assessment Agent (Deterministic Red-Flag Screen)"]
    IN --> A3["3. Medical Intelligence Agent (RapidOCR + Parameter Explainer)"]
    A3 --> A4["4. Document Verification Agent (8-Axis Offline + DTI)"]
    A1 --> A5["5. Emergency Response Agent (108/112/14416 + Nearest Facility)"]
    A5 --> A6["6. Healthcare Connectivity Agent (InsuraMap PHC/CHC Discovery)"]
    A6 --> A7["7. Healthcare Affordability Agent (CareTwin + InsuraFinance + PM-JAY)"]
    A7 --> A8["8. Care Continuity Agent (Health Passport + CareLoop)"]
    A8 --> A2["2. Multilingual Voice Agent (EN/HI/MR/TA + Auto Language Switch)"]
    A2 --> PLAN["Flagship Output: Unified Healthcare Action Plan (PDF + Revocable QR Share)"]
```

---

## 4. Technology Stack

- **Frontend:** React 18, Vite 6, LiveKit Client & `@livekit/components-react`, Recharts, Lucide Icons, PWA Service Worker + AES-GCM encrypted offline store
- **Backend:** FastAPI, Python 3.12, Uvicorn, Pydantic v2, PostgreSQL (`psycopg` production adapter) / SQLite WAL (local), PyJWT, Bcrypt/PBKDF2
- **AI, Speech & Vision:** Google Gemini API (`gemini-3.5-flash-lite`), Sarvam AI (`saarika:v2.5` STT & `bulbul:v3` TTS), LiveKit Cloud WebRTC & `livekit-agents`, RapidOCR ONNX Runtime, PyMuPDF, `pikepdf`, calibrated scikit-learn risk classifier
- **Maps & Routing:** OpenStreetMap (`Nominatim`, `Overpass API`, `OSRM` routing) + Google Maps Platform adapters (`Places New`, `Geocoding`, `Routes v2`)
- **Cloud Hosting:** Vercel (Frontend), Railway (Backend Docker + Persistent Volume + Managed PostgreSQL)

---

## 5. Installation & Run Commands (Windows PowerShell)

### Local Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Optional for PostgreSQL production parity:
.\.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
# Copy .env.example to .env and configure your own secrets (never commit .env)
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### Local Frontend Setup
```powershell
cd frontend
npm install
npm.cmd run dev
```
Open `http://127.0.0.1:5173`.

### Production Build, Automated Regression & Clinical Safety Evaluation
```powershell
cd frontend
npm.cmd run build

cd ..\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluation\run_clinical_eval_package.py
.\.venv\Scripts\python.exe evaluation\run_1000_eval.py
```

### Production Docker Compose
```powershell
docker compose -f docker-compose.prod.yml up --build
```

---

## 6. Genuine Integration Status & Hosting Audit

| Service | Production Status | Notes |
| :--- | :--- | :--- |
| **LiveKit Cloud WebRTC (`insuralife-medisync`)** | **LIVE** | `$0/mo` Build tier, active internet voice rooms + SIP dispatch rule `SDR_ksevtsdfLwyz` & `medisync-sip-agent` ready. |
| **Gemini LLM (`gemini-3.5-flash-lite`)** | **LIVE** | Authenticated cloud inference with bounded backoff, quota protection & deterministic fallback. |
| **Sarvam AI Speech (`saarika:v2.5` + `bulbul:v3`)** | **LIVE** | Multilingual STT (including auto-detection) and TTS across supported Indian languages. |
| **InsuraMap (OpenStreetMap)** | **LIVE** | Real Nominatim + Overpass + OSRM driving distance/time with `>=1.05s` throttle & 30-min cache. |
| **PostgreSQL & Volume Storage** | **LIVE** | Deployed on Railway with persistent storage for documents, users, Health Passport & CareLoop. |
| **Google Maps Platform** | **Externally Blocked** | Requires user Google Cloud MFA + Cloud Billing authorization (`OpenStreetMap` active cleanly meanwhile). |
| **PSTN `+91` Telephone Number** | **Externally Blocked** | No unconditional zero-KYC free `+91` DID exists in India; awaiting zero-cost startup/sponsor KYC & authorization. US `+1` numbers intentionally kept off per zero-paid-billing policy. |
| **Hosting & Backup Strategy** | **Verified** | Vercel Hobby (`$0`) + Railway Trial (`~$4.97` / 30 days remaining). Because `backend/Dockerfile` is portable (`python:3.12-slim`), backend can redeploy with zero code changes to **Render**, **Koyeb**, or **Fly.io** + external Postgres (**Neon**/**Supabase** free tier) if Railway trial expires. |

---

## 7. Verification Results (Latest Final Suite)

- **Backend Regression Suite (`pytest -q`):** **`147 passed in 187.93s`** (`0` failures, `0` skips).
- **Frontend Production Build (`vite build`):** Passed cleanly (`✓ built in 12.49s`).
- **Held-Out Clinical Safety Evaluation (`evaluation/run_clinical_eval_package.py`):** **`27 / 27 (100.0%)`** automated held-out checks passed (`emergency_recall: 1.0`, `TP=10, FN=0, FP=0`, `unsafe_prescribing_or_diagnosis_violations: 0`, `evidence_citations_present_rate_pct: 100.0%`, `text_vs_voice_safety_parity_passed: 10/10`, `eight_specialist_agents_registered: 8`).
- **Live Cloud E2E Verification:** Verified against deployed Vercel + Railway endpoints with fresh synthetic accounts, OpenStreetMap PIN/facility lookups, LiveKit WebRTC call session lifecycle, desktop/mobile (`390x844`) responsive layout, account deletion (`POST /api/auth/delete-account`), and zero console/network errors.

---

## 8. Remaining Limitations & Clinical Governance

- **Clinical Validation Status:** **`PENDING_INDEPENDENT_PHYSICIAN_REVIEW`**. Automated software evaluations do not represent physician approval, medical diagnosis certification, or CDSCO clearance. Anonymized evaluation packets and feedback forms are prepared in [clinical_review_package/CLINICAL_REVIEW_PACKAGE.md](clinical_review_package/CLINICAL_REVIEW_PACKAGE.md) and [clinical_review_package/CLINICIAN_FEEDBACK_FORM.md](clinical_review_package/CLINICIAN_FEEDBACK_FORM.md). Unrestricted general-patient use must remain gated until clinical, privacy, telecommunications, and regulatory sign-offs are completed.
- **Physical Audio Hardware Check:** Live WebRTC session lifecycle was verified in Chromium; end-user physical microphone speech-in/speaker-out testing across noisy mobile/desktop hardware remains for live human speaker verification.

---

## Documentation Index

- [Free Backup Deployment & Service Trial Audit](docs/FREE_BACKUP_DEPLOYMENT_AND_QUOTA_AUDIT.md)
- [Clinical Review Package](clinical_review_package/CLINICAL_REVIEW_PACKAGE.md) & [Clinician Feedback Form](clinical_review_package/CLINICIAN_FEEDBACK_FORM.md)
- [Integration & Release Status](FINAL_RELEASE_STATUS.md) · [API Setup Guide](API_SETUP_GUIDE.md)
- [Production Deployment & Backups](docs/DEPLOYMENT_AND_OPERATIONS.md) · [Architecture & Schema](docs/MEDISYNC_ARCHITECTURE_AND_API.md)
- [Security, Privacy & Responsible AI](docs/SECURITY_AND_PRIVACY.md) · [MIT License](LICENSE)
