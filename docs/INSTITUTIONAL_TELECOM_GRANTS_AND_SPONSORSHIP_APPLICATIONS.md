# InsuraLife MEDISYNC — Zero-Cost Institutional Telecom, Sandbox & Healthcare Grant Applications

Strict Budget: **`₹0` expenditure** (no company registration, no commercial wallet recharges, no paid subscriptions).  
Preserved Architecture: LiveKit Cloud WebRTC (`insuralife-medisync` Build tier) + LiveKit SIP Dispatch Rule (`medisync-inbound-sip` → `medisync-sip-agent`) + Sarvam AI + Gemini + 8 MEDISYNC specialist agents.

---

## 1. Eligibility & Program Matrix (Verified)

| # | Pathway | Institution / Portal | Student Eligibility (No Pvt Ltd Required) | What It Covers | Direct Contact / Action |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **1** | **C-DOT Samarth Incubation** | Centre for Development of Telematics (`www.cdot.in`, `cdot.sayuj.net`) + STPI / TiE | **Yes.** Open to individual innovators and teams from recognized academic/research institutions (`TRL <= 3`) as well as DPIIT startups. | Up to **₹5 Lakh** financial grant, 6-month C-DOT Delhi/Bengaluru office & R&D telecom lab testbeds, mentorship. | Apply when Samarth cohort / problem statement opens on `cdot.in` (no Pvt Ltd required at TRL <= 3 stage). |
| **2** | **DoT Telecommunications Regulatory Sandbox** | Department of Telecommunications (`dot.gov.in` eServices Portal) | **Indirect via R&D Partner.** Rules cover Indian nationals, startups, and **DST-recognized R&D institutions**; requires prior offline/lab test results and prescribed processing fee unless waived/hosted by institutional R&D applicant. | Controlled live telecom test environment for novel VoIP / SIP / 5G healthcare services prior to VNO/UL licensing. | Best pursued **jointly through VIT / VIT-TBI** (DST-recognized academic R&D host) so students don't incorporate alone. |
| **3** | **VIT-TBI & DoT 5G Use Case Lab** | Vellore Institute of Technology (`vittbi.com`, `vit.ac.in`) | **Yes (Student Pre-Incubation & EiR).** VIT-TBI is backed by **DST, MeitY, and BIRAC** and hosts **MeitY TIDE 2.0**, **DST NIDHI-PRAYAS**, and **BIRAC BioNEST**; VIT also hosts a **DoT 5G Use Case Lab** (100 Labs initiative). | Pre-incubation, edge/5G testbed access, DST/MeitY prototyping grants (`₹4L–₹20L`), and institutional sponsorship for telecom sandbox trials. | Email `vittbi@vit.ac.in`, `tbicoordinator@vit.ac.in`, `vittbi.grants@vit.ac.in` (`+91 9566656777`, `0416-2243097` / `0416-2202301`). |
| **4** | **HACKTRON 2026 Organizer Telephony Sandbox** | Shree Venkateshwara Hi-Tech Engineering College (via Unstop) | **Yes (Participant Teams).** | Temporary organizer-sponsored sandbox Indian `+91` DID/IVR forwarding to `*.sip.livekit.cloud` during final judging. | Send Draft A below to Hacktron organizers / Unstop point of contact. |
| **5** | **Govt. Digital Health Grants & Sandboxes** | **MeitY TIDE 2.0 EiR** (`up to ₹4L`), **DST NIDHI-PRAYAS** (`₹10L–₹20L`), **BIRAC BIG** (`up to ₹50L`), **NHA ABDM Sandbox** | **Yes.** Students and academic researchers can apply **without an incorporated company** initially through a host TBI (`VIT-TBI` holds both TIDE 2.0 & NIDHI-PRAYAS). ABDM Sandbox is open free to developers for ABHA/health-locker testing. | Prototyping rural AI health software (`TIDE 2.0 EiR`), diagnostic hardware (`PRAYAS`/`BIG`), and ABHA-interoperable Rural Health Passports (`ABDM`). | Apply via host incubator **VIT-TBI** + register free in **ABDM Sandbox** (`abdm.gov.in`). |

---

## 2. Ready-to-Send Application & Sponsorship Requests

### Draft A — HACKTRON 2026 Organizer Sponsorship Request (Sponsored `+91` SIP Test Number)

**Subject:** Request for Hackathon Sponsor Telephony Sandbox Access (`+91` SIP Forwarding) — Team InsuraLife MEDISYNC (HACKTRON 2026)

Respected HACKTRON 2026 Organizing Committee (Shree Venkateshwara Hi-Tech Engineering College),

We are participating in **HACKTRON 2026** with **InsuraLife MEDISYNC** (`https://insuralife-medisync.vercel.app/` | `https://github.com/codeflix01/InsuraLife-MEDISYNC`), an agentic AI-powered rural healthcare platform featuring **InsuraCall AI**—multilingual voice healthcare guidance in Hindi, Marathi, English, Tamil, and 7 other Indian languages backed by Gemini LLM inference, Sarvam Indic speech synthesis/recognition, and deterministic clinical emergency red-flag screening.

Our real-time **LiveKit WebRTC** voice pipeline and **LiveKit Inbound SIP Dispatch worker** (`medisync-sip-agent` at `<project>.sip.livekit.cloud:5060;transport=tcp`) are already built, tested (`152/152` automated tests passing), and deployed. However, under TRAI/DoT telecom KYC regulations, student teams cannot provision a personal commercial `+91` DID without registered corporate GSTIN/COI documentation.

We respectfully request **temporary hackathon-sponsored sandbox access** (if supported by HACKTRON telecom/cloud partners) providing:
1. One temporary `+91` sandbox/test DID number restricted to verified judge/team mobile numbers for demonstration, configured with SIP INVITE forwarding to our LiveKit SIP origination URI (`insuralife-medisync-2pc42z85.sip.livekit.cloud:5060;transport=tcp`).
2. Or organizer partner sandbox credentials strictly for the HACKTRON 2026 evaluation window.

Our system enforces strict spending caps and fails closed automatically once demo minutes end. Thank you for considering this request to demonstrate zero-internet rural feature-phone access live during judging.

Warm regards,  
`<Your Name / Team Name>`  
InsuraLife MEDISYNC — HACKTRON 2026  
Live App: `https://insuralife-medisync.vercel.app/`  
Source Code: `https://github.com/codeflix01/InsuraLife-MEDISYNC`

---

### Draft B — VIT-TBI & VIT DoT 5G Use Case Lab Incubation / Grant Request

**To:** `vittbi@vit.ac.in`, `tbicoordinator@vit.ac.in`, `vittbi.grants@vit.ac.in`  
**Subject:** Student Innovation Pre-Incubation & Tele-Health SIP Testbed Request (`MeitY TIDE 2.0 EiR` / `DST NIDHI-PRAYAS` / `DoT 5G Lab`) — InsuraLife MEDISYNC

Dear VIT-TBI Team and Faculty Coordinators,

I am writing to apply for student **pre-incubation / Entrepreneur-in-Residence (EiR)** mentorship and institutional testbed access under **VIT-TBI (`MeitY TIDE 2.0` / `DST NIDHI-PRAYAS`)** and VIT's **DoT 5G Use Case Lab** for **InsuraLife MEDISYNC** (`https://insuralife-medisync.vercel.app/`).

**Project Summary:**
- **Problem:** Rural patients and feature-phone households face language, literacy, and connectivity barriers when interpreting lab reports, checking symptoms, finding PHCs/CHCs, and comparing affordable treatment pathways.
- **Built Prototype (`152` passing backend tests):**
  - **InsuraCall AI:** Multilingual voice-first healthcare assistant (`11` Indian languages) built on LiveKit WebRTC + LiveKit SIP (`medisync-sip-agent`), Sarvam Indic STT/TTS, Gemini + evidence-grounded medical RAG, and deterministic `112/108` emergency screening.
  - **Offline Medical Intelligence:** On-device/low-RAM (`305.8 MB` RSS) RapidOCR ONNX extraction (`HbA1c`, CBC, prescriptions) with PostgreSQL persistent medical passport storage.
  - **CareTwin & InsuraMap:** Transparent cost comparison across public/scheme/private care plus real OpenStreetMap PHC/CHC discovery.

**Support Requested from VIT-TBI & DoT 5G Lab:**
1. Consideration for **MeitY TIDE 2.0 EiR (`up to ₹4L`)** or **DST NIDHI-PRAYAS** pre-incubation cohort (no Pvt Ltd company formed yet).
2. Access to **VIT's DoT 5G Use Case Lab** / institutional telecom testbed (and, if applicable, **DoT Regulatory Sandbox** or **CallerDesk Startup India** institutional backing once formalized) to benchmark low-bandwidth SIP/VoIP audio healthcare access from rural test environments.
3. Guidance toward **NHA ABDM Sandbox** certification for rural patient health passports.

I would be grateful for a brief 15-minute review slot with the VIT-TBI / 5G Lab coordinator.

Sincerely,  
`<Your Name, Register No., Campus/Department>`  
`<Your Email & Phone Number>`  
Live Demo: `https://insuralife-medisync.vercel.app/`

---

### Draft C — C-DOT Samarth Incubation / Academic Innovator Abstract (`cdot.in`)

**Track:** Individual Innovator / Academic Team (`TRL <= 3` — AI & Telecom Software Application for Rural Healthcare)  
**Title:** Low-Bandwidth Multilingual SIP-to-Agentic-RAG Healthcare Helpline (*InsuraLife MEDISYNC*)

1. **Problem Statement:** Over 65% of rural India relies on basic mobile/feature phones or intermittent low-bandwidth connections, creating a sharp divide in timely triage, emergency escalation (`112`/`108`), and diagnostic report comprehension across regional languages.
2. **Proposed Telecom + AI Solution:** Lightweight WebRTC/SIP gateway (`8 kHz G.711 μ-law` & `Opus` LiveKit SIP Dispatch) coupled with Indic speech models (Sarvam `saarika:v2.5` / `bulbul:v3`), hybrid medical RAG (`WHO/ICMR/MoHFW`), deterministic emergency red-flag rules, and 8 collaborating clinical-support agents.
3. **Current TRL & Test Evidence:** Functional TRL-3 software prototype deployed and verified (`152/152` automated tests passed; `305.8 MB` OCR RAM footprint; live WebRTC speech loop operational).
4. **Requirement from C-DOT Samarth & DoT Sandbox:** Access to C-DOT indigenous VoIP/SIP R&D testbeds, regulatory sandbox interconnection guidance for non-commercial rural pilot testing, and incubation mentorship.
