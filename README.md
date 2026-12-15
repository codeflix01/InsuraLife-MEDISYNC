# InsuraLife MEDISYNC — Agentic AI-Powered Rural Healthcare Ecosystem

**HACKTRON 2026 | Rural Healthcare AI + Supporting Affordability Intelligence**

InsuraLife MEDISYNC upgrades the InsuraLife platform into an end-to-end **Agentic AI-Powered Rural Healthcare Ecosystem** while preserving every existing InsuraLife capability (Open-World RapidOCR + ONNX extraction, 8-axis Offline Document Verification & DTI, Longitudinal Risk Analysis, InsuraFinance, Claims Pre-Check, InsuraBot RAG, JWT Auth, and SHA-256 hash-chained audit logs).

---

## System Architecture Diagram

```mermaid
flowchart LR
    U["Patient / Family / ASHA / PHC Doctor (React PWA + Offline Vault)"] -->|"Voice EN/HI/MR/TA & UI"| FE["Vite React PWA + Service Worker"]
    FE -->|"REST / JWT / Rate Limit"| API["FastAPI Backend (Python 3.12)"]
    API --> ORCH["WorkflowOrchestrator + 8 MEDISYNC Agents"]
    ORCH --> SYM["Deterministic Red-Flag & Symptom Engine"]
    ORCH --> OCR["RapidOCR ONNX + pikepdf + DTI + Report Explainer"]
    ORCH --> RAG["Medical RAG (34 Domains) + 15-Stage Safety Validator"]
    ORCH --> MAP["InsuraMap Engine (Google Geocoding, Places New, Routes v2)"]
    ORCH --> FIN["InsuraFinance + CareTwin Pathways"]
    ORCH --> DB[("SQLite / PostgreSQL Adapter + SHA-256 Audit Chain")]
```

## Multi-Agent Unified Action Plan Workflow

```mermaid
flowchart TD
    IN["Trigger: Voice Query / Symptom Intake / Medical Report Upload"] --> A1["1. Health Assessment Agent (Deterministic Red-Flag Screen)"]
    IN --> A3["3. Medical Intelligence Agent (RapidOCR + Parameter Explainer)"]
    A3 --> A4["4. Document Verification Agent (8-Axis Offline + DTI)"]
    A1 --> A5["5. Emergency Response Agent (108/112 + Nearest Facility)"]
    A5 --> A6["6. Healthcare Connectivity Agent (PHC/CHC/Doctor Discovery)"]
    A6 --> A7["7. Healthcare Affordability Agent (InsuraFinance + PM-JAY/State RAG)"]
    A7 --> A8["8. Care Continuity Agent (Health Passport + Follow-ups)"]
    A8 --> A2["2. Multilingual Voice Agent (EN/HI/MR/TA Script & Navigation)"]
    A2 --> PLAN["Flagship Output: Unified Healthcare Action Plan (Editable + PDF + QR Share)"]
```

---

## Key Capabilities Implemented

1. **InsuraCall AI — Multilingual Telephone Healthcare Assistant**: Inbound telephony webhook & bidirectional audio WebSocket (`Exotel AgentStream` + `Sarvam AI` adapters) across 11 Indian languages (`hi`, `mr`, `en`, `ta`, `te`, `kn`, `ml`, `gu`, `bn`, `pa`, `or`), OTP phone verification + PBKDF2 PIN auth, deterministic `112`/`108` emergency interruption, VoiceBack over phone, spoken InsuraMap village/PIN hospital discovery, and voice-paced responses (`format_for_voice`).
2. **InsuraMap — Live Google Maps Healthcare Discovery**: Integrates Google Maps JavaScript API, Geocoding API (village, district, Indian 6-digit PIN), Places API (New) Nearby/Text/Details, and Routes API v2 (`computeRoutes`) with AI clinical capability intent mapping, urgency-first ranking, automatic rural radius expansion (`5 km -> 10 km -> 25 km -> 50 km`), separated server/browser keys, daily quota limits, ToS-compliant `place_id`-only saving, and direct external Google Maps fallback when unconfigured (zero hardcoded/fake hospitals).
3. **34-Domain Medical RAG & 15-Stage Validation Engine (`V1.4`)**: Covers 79 deduplicated sections across 12 curated public-health documents (`WHO`, `MoHFW/NHM`, `ICMR/NIN`, `MedlinePlus/NIH`, `CDC`, `NHS`, `Tele-MANAS 14416`, `NHA`, `IRDAI`), typo & Hinglish/Marathish query expansion, word-boundary domain classification, native 11-language fallback guidance, deterministic non-diagnosis/non-dosage & radiology text-only imaging limits, honest insufficient-evidence abstention, and optional `LIVE_KNOWLEDGE_FETCH=true` PII-stripped PubMed `efetch` abstract retrieval. See [API_SETUP_GUIDE.md](API_SETUP_GUIDE.md), [INTEGRATION_STATUS.md](INTEGRATION_STATUS.md), and [FINAL_RELEASE_STATUS.md](FINAL_RELEASE_STATUS.md).
4. **Voice-First Multilingual AI Assistant (EN / HI / MR / TA + 11-Lang Chat/Explainer)**: Real browser `SpeechRecognition` + Web Audio live microphone waveform + `speechSynthesis` + VoiceBack AI teach-back verification + cross-channel conversation memory.
5. **CareTwin AI & CareBarrier AI**: Side-by-side constraint-based pathway comparison using InsuraMap real distances/road durations when available, double-counting prevention, and mandatory medical urgency override.
4. **Real-Time Evidence-Linked AI Execution Dashboard**: Live SSE streaming (`POST /api/action-plan/stream`), 8-agent dependency DAG, real step latencies, and sanitized evidence citations.
5. **Rural Health Passport & Revocable QR Sharing**: Patient profile, allergies, conditions, vaccinations, timeline & reminders, downloadable summary PDF, and time-limited QR tokens (zero PHI in QR).
6. **Offline Medical Intelligence & AI Report Explainer**: RapidOCR ONNX + `pymupdf` + `pikepdf` extraction, 8-axis offline forensics & DTI separating extraction confidence from issuer verification, plain-language EN/HI/MR/TA parameter explanations, charts, and PDFs.
7. **Family Health Dashboard & InsuraFinance**: Isolated dependent profiles with minor guardian authorization, expense ledger, OOP simulator, and 3/5/10-year projections.
8. **Government Health Schemes RAG & Healthcare Connectivity**: Preliminary eligibility & checklists for PM-JAY, ABDM/ABHA, Jan Aushadhi, JSY/JSSK, MJPJAY, and CMCHIS, plus PHC/CHC discovery and appointments.
9. **ASHA Worker, Doctor & CareLoop Portals + Offline PWA**: Consent-backed households, offline visit & CareLoop queuing with deduplicated reconnect sync, and patient-isolated browser cache cleared on logout.
10. **Benchmarks & Clinician/ASHA Feedback Module**: Automated JSON/CSV/`EVALUATION_REPORT.md`/PDF benchmark suite plus structured 10-criteria review workflow (`Awaiting external review` until genuine external validation).

---

## Synthetic Demo Accounts

> **Disclaimer**: All demo accounts are clearly labeled **Synthetic Demo** (`is_demo=1`) and are automatically disabled when `INSURALIFE_ENV=production`.

| Role | Username | Password | Portal View |
| :--- | :--- | :--- | :--- |
| Patient / Family | `customer` | `Demo@123` | Patient Dashboard, Action Plan, Passport, Family, Finance |
| ASHA / Community Worker | `asha` | `Demo@123` | ASHA Prioritized Worklist, Households, Offline Visit Sync |
| PHC Doctor | `doctor` | `Demo@123` | Appointment Queue, Referrals, QR Passport Viewer |
| Insurer Governance (API) | `insurer` | `Demo@123` | Insurer Underwriting & Evidence Governance APIs |

---

## Exact VS Code Run Commands (Windows PowerShell)

### 1. Start Backend (FastAPI + SQLite + RapidOCR ONNX)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Start Frontend (Vite + React PWA)
```powershell
cd frontend
npm.cmd run dev
```
Open `http://127.0.0.1:5173` in your browser.

### 3. Production Frontend Build & Backend Test Suite
```powershell
cd frontend
npm.cmd run build

cd ..\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluation\run_1000_eval.py
.\.venv\Scripts\python.exe evaluation\run_medisync_benchmarks.py
```

### 4. Docker Deployment
```powershell
docker compose up --build
```

---

## Documentation & Reports

- [Evaluation & Benchmark Report](EVALUATION_REPORT.md) (`backend/ml/artifacts/medisync_benchmark.json` & `.csv`)
- [Production Deployment, Backups & Regulatory Checklist](docs/DEPLOYMENT_AND_OPERATIONS.md)
- [InsuraCall AI Telephony Setup & Costs](docs/INSURACALL_DEPLOYMENT_AND_COSTS.md)
- [16-Stage Competition Demo Script](docs/COMPETITION_DEMO_SCRIPT.md)
- [Architecture, API & Database Schema](docs/MEDISYNC_ARCHITECTURE_AND_API.md)
- [Security, Privacy & Responsible AI](docs/SECURITY_AND_PRIVACY.md)
- [MIT License & Attributions](LICENSE)

---

## Unstop Submission Summary

### Unstop Project Description
**InsuraLife MEDISYNC** is an Agentic AI-powered rural healthcare and affordability ecosystem built for underserved Indian communities. Instead of fragmented point chatbots, MEDISYNC coordinates **8 deterministic & RAG-grounded specialist agents** (`Health Assessment`, `Multilingual Voice`, `Medical Intelligence`, `Document Verification`, `Emergency Response`, `Healthcare Connectivity`, `Healthcare Affordability`, and `Care Continuity`) to transform a patient's voice query (English, Hindi, Marathi, Tamil) or photographed lab report into a **Unified Healthcare Action Plan** — complete with deterministic emergency red-flag screening, plain-language lab parameter explanations, revocable QR Rural Health Passport sharing, ASHA offline visit sync, PM-JAY/MJPJAY/CMCHIS government scheme matching, and real out-of-pocket affordability modeling via InsuraFinance.

### Unstop Technology Stack
React 18, Vite 6, PWA (Service Worker + Offline Vault), Recharts, Lucide Icons, FastAPI, Python 3.12, SQLite (WAL + SHA-256 Hash-Chained Audit Log), RapidOCR ONNX Runtime, OpenCV, PyMuPDF, pikepdf (libqpdf), ReportLab, scikit-learn (TF-IDF Hybrid RAG + Calibrated UCI Cardiac ML), PyJWT, Web Speech API (STT/TTS), Docker.
