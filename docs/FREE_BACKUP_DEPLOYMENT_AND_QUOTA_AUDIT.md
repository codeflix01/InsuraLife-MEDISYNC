# InsuraLife MEDISYNC — Service Trial Audit, OCR RAM Benchmark & Verified ₹0 Backup Strategy

This runbook documents the verified free-tier limits, trial expirations, fail-closed billing protections, actual measured OCR RSS memory, PostgreSQL medical blob persistence, and zero-cost migration paths for **InsuraLife MEDISYNC** (strict `₹0` expenditure target).

---

## 1. Current Production Services Audit

| Component | Current Provider & Tier | Verified Remaining Allowance / Limit | Auto-Charge / Risk | Mitigation Implemented |
| :--- | :--- | :--- | :--- | :--- |
| **Backend + Persistent Volume + Postgres** | Railway (`Trial`) | **`~$4.90` / `30 days` remaining** | Service pauses/stops once trial ends unless card added | Verified backup (`render.yaml` + Neon + DB blob store); **do NOT migrate until Neon/Render passes end-to-end staging** |
| **Frontend + PWA Hosting** | Vercel (`Hobby`) | **`$0/mo` free** (`100 GB` bandwidth/mo) | Non-commercial free tier (no card attached) | Backup: **Cloudflare Pages** (`$0`) |
| **Real-Time Voice Transport** | LiveKit Cloud (`Build`) | **`$0/mo`**, `1,000` agent mins/mo, hard cap | Stops safely on exhaustion (`$0.00` invoice) | `MAX_CONCURRENT_LIVEKIT_SESSIONS=3`, `15-min` JWT, `medisync-sip-agent` thread worker |
| **Primary LLM Inference** | Google AI Studio (`gemini-3.5-flash-lite`) | Free RPM/RPD quota tier | No card linked; returns HTTP `429` if exceeded | Exponential backoff + `DEGRADED_DETERMINISTIC_RAG` + emergency red-flag immunity |
| **Indic Speech (STT/TTS)** | Sarvam AI (`saarika:v2.5` + `bulbul:v3`) | Prepaid developer signup credits | Stops at `₹0` prepaid balance (never auto-charges without card) | Automatic browser Web Speech API (`SpeechRecognition` + `speechSynthesis`) fallback |
| **Healthcare Maps & Routing** | OpenStreetMap (`Nominatim`, `Overpass`, `OSRM`) | **`₹0` ODbL free** | Rate-limit protection needed | `>=1.05s` polite throttle + `1800s` LRU cache |
| **PSTN Telephony (`+91` DID)** | **FAIL-CLOSED (`DISABLED`)** | `₹0` spent | Potential silent DID auto-renewal or balance drain | **Fail-closed BY DEFAULT**: requires `TELEPHONY_PROMO_CREDITS_VERIFIED=true`, live `TELEPHONY_BALANCE_API_URL`, AND verified `TELEPHONY_DID_EXPIRES_AT` > 48h away alongside `₹450` hard promo cap |

---

## 2. Actual Backup Hosting Compatibility & Measured RAM Proof

### A. Measured Memory Footprint vs. Render Free `512 MB` Limit
Measured directly using `psutil` on Python 3.12 (`task-3356` / `task-3363`):
- **Process Baseline:** `17.0 MB` RSS
- **After Loading FastAPI + All 8 Agents + RAG + ML Registry (`import main`):** **`257.6 MB` RSS**
- **After Digital PDF Extraction (`01_verified_baseline.pdf` via PyMuPDF/pikepdf):** **`264.7 MB` RSS**
- **After Scanned Image RapidOCR ONNX Inference (`scan.png` extracting `HbA1c 7.4 %`):** **`305.8 MB` RSS** (`~206 MB` headroom below Render Free's `512 MB` cap)
- **Production Concurrency Guard (`render.yaml`):** Enforces `WEB_CONCURRENCY=1` and `OMP_NUM_THREADS=1` so concurrent requests stay safely below `512 MB`.

### B. Ephemeral-Disk-Safe Document Storage (`document_blobs` in PostgreSQL)
Free web hosting (Render Free) uses **ephemeral container disks** that wipe on spin-down. To preserve uploaded medical reports cleanly with `₹0` external object storage fees:
- Database migration `19` adds `document_blobs` (`ON DELETE CASCADE` with user deletion).
- Setting `INSURALIFE_PERSIST_BLOBS_IN_DB=true` (default) persists uploaded PDFs/images inside PostgreSQL (`Neon` free `1 GB` tier — zero card needed) and transparently restores downloads and re-analysis when local disk is wiped.

### C. Backup Deployment Procedure (Pre-Migration Verification Required)
1. Provision a free **Neon Serverless PostgreSQL** project (`1 GB` storage, `100 CU-hours/mo` free, auto-suspends instead of charging overages).
2. Create a **Render Free Web Service** from [`render.yaml`](../render.yaml) (`WEB_CONCURRENCY=1`, `OMP_NUM_THREADS=1`) pointing `DATABASE_URL` to Neon and copying non-paid env keys (`LIVEKIT_*`, `GEMINI_API_KEY`, `SPEECH_*`).
3. Verify `/api/ready`, OCR upload + sleep/restart blob recovery, PostgreSQL persistence, and LiveKit WebRTC call session **before** touching DNS/Vercel `VITE_API_BASE` or retiring Railway.

---

## 3. Authenticated DotVoice Audit & Government/Student `+91` Alternatives

### A. DotVoice Portal Audit (`V3955FBA` — **Abandoned at ₹0 Spent**)
1. **Wallet (`?p=wallet`):** Grants only **`Rs.20.00`** (`Total Recharged: Rs.20.00`), with no automatic `₹500` developer credit path (`Redeem Coupon` + `+ Recharge Wallet` only).
2. **DID Inventory (`?p=dids`):** `0` Free (`1st month free`) and `0` Standard numbers available; cheapest listed `+917969812xxx` number costs **`Rs.199.00/mo`** (plus `Rs.399.00/mo`, `Rs.499.00/mo`) and requires immediate recharge.
3. **KYC (`?p=kyc`):** Restricted to **registered businesses only** (`Proprietorship / Partnership / LLP / Private Limited` with `PAN + GSTIN + Aadhaar via DigiLocker`); personal/student accounts are explicitly ineligible, and KYC alone does not unlock `₹500` credits or free DIDs.
4. **LiveKit SIP Incompatibility (`?p=sip`):** Inbound trunks have **no SIP URI origination field** for `*.sip.livekit.cloud` and exclusively stream `8 kHz G.711 μ-law` over proprietary WebSocket (`wss://voice.mindserv.co/vendor/stream`).

### B. Government-Supported & Student `+91` Alternatives (Zero-Cash Pathways)
1. **CallerDesk via Startup India / DPIIT Hub (`startupindia.gov.in` Perks):**
   - **Startup India Hub users:** `₹6,000` usage credits (valid `6` months) + `6,000` SMS + **`1` free deskphone/virtual DID**.
   - **DPIIT Tax-Exempt startups:** `₹10,000` usage credits (valid `8` months) + `8,000` SMS + **`1` free deskphone/virtual DID**.
   - *Requirement:* DPIIT recognition certificate + standard business KYC.
2. **C-DOT Samarth Incubation & DoT Regulatory Sandbox (`cdot.in`, `dot.gov.in`):**
   - **C-DOT Samarth (with STPI/TiE):** Open to DPIIT startups and student/academic innovator teams (`TRL <= 3`), offering up to `₹5 Lakh` grant, C-DOT Delhi/Bengaluru lab testbeds, and mentorship via cohort calls.
   - **DoT Telecommunications Regulatory Sandbox & Academic 5G Use Case Labs:** Sanctioned experimental SIP/VoIP testbed route via partner R&D institutions, campus TBIs, or hackathon telecom sponsors (LiveKit SIP worker `medisync-sip-agent` remains ready without code rebuilds).
