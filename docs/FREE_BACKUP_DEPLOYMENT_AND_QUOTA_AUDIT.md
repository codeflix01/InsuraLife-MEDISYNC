# InsuraLife MEDISYNC — Service Trial Audit & Zero-Expenditure Free Backup Strategy

This runbook documents the verified free-tier limits, trial expirations, billing protections, and zero-cost migration paths for every service currently used by **InsuraLife MEDISYNC** (strict `₹0` expenditure target).

---

## 1. Current Production Services Audit

| Component | Current Provider & Tier | Verified Remaining Allowance / Limit | Auto-Charge / Risk | Mitigation Implemented |
| :--- | :--- | :--- | :--- | :--- |
| **Backend + Persistent Volume + Postgres** | Railway (`Trial`) | **`~$4.90` / `30 days` remaining** | Service pauses/stops once trial ends unless card added | Do NOT add card; migrate cleanly using Section 2 before expiry |
| **Frontend + PWA Hosting** | Vercel (`Hobby`) | **`$0/mo` free** (`100 GB` bandwidth/mo) | Non-commercial free tier (no card attached) | Backup: **Cloudflare Pages** (`$0`, unlimited bandwidth) |
| **Real-Time Voice Transport** | LiveKit Cloud (`Build`) | **`$0/mo`**, `1,000` agent mins/mo, hard cap | Stops safely on exhaustion (`$0.00` invoice) | Multi-room quota cap (`MAX_CONCURRENT_LIVEKIT_SESSIONS=3`, `15-min` JWT) |
| **Primary LLM Inference** | Google AI Studio (`gemini-3.5-flash-lite`) | Free RPM/RPD quota tier | No card linked; returns HTTP `429` if exceeded | Bounded exponential backoff + `DEGRADED_DETERMINISTIC_RAG` + emergency red-flag immunity |
| **Indic Speech (STT/TTS)** | Sarvam AI (`saarika:v2.5` + `bulbul:v3`) | Prepaid developer signup credits | Stops at `₹0` prepaid balance (never auto-charges without card) | Automatic browser Web Speech API (`SpeechRecognition` + `speechSynthesis`) fallback |
| **Healthcare Maps & Routing** | OpenStreetMap (`Nominatim`, `Overpass`, `OSRM`) | **`₹0` ODbL free** | Rate-limit protection needed | `>=1.05s` polite throttle + `1800s` LRU cache + Google Maps keys unprovisioned |
| **PSTN Telephony (`+91` DID)** | Inactive (`LiveKit WebRTC` active) | `₹0` spent (`DotVoice` `₹500` evaluation pending user signup) | Monthly DID renewal (`₹150/mo`) or balance exhaustion risk if activated | **4-Layer Zero-Spend Guard**: `TELEPHONY_HARD_SPEND_CAP_INR=450`, `TELEPHONY_MIN_BALANCE_INR=50`, `TELEPHONY_DID_EXPIRES_AT` 48h pre-expiry cutoff, live balance probe |

---

## 2. Verified ₹0 Backup Migration Targets (Zero Code Changes Required)

Because `backend/Dockerfile` (`python:3.12-slim` + `tesseract-ocr`) and `postgres_adapter.py` are completely portable, migrating off Railway before the 30-day trial expires takes under 15 minutes with zero code rewrites:

### A. Database Backup: **Neon Serverless PostgreSQL** (`₹0/mo`)
- **Free Limits:** `1 GB` storage per project, `100 CU-hours/month`, `5 GB` egress/month, scale-to-zero after `5` min idle.
- **No Surprise Charges:** Automatically suspends compute if monthly CU/egress cap hits rather than billing overages.
- **Migration Command:** `pg_dump "$RAILWAY_DATABASE_URL" > medisync_backup.sql` then `psql "$NEON_DATABASE_URL" < medisync_backup.sql` and update `DATABASE_URL` env var.

### B. Backend Backup: **Render Free Web Service** (`₹0/mo`)
- **Free Limits:** `750 compute hours/month` Docker web service (spins down after `15` min idle; ~30s cold wake).
- **Important Note:** Do **not** use Render's 30-day expiring Postgres free add-on — point `DATABASE_URL` directly to **Neon PostgreSQL** instead, and run `/api/ready` warmup before live judging.
- **Secondary Options:** **Koyeb Nano** (`1` free `512 MB` service in Frankfurt/DC; requires verification hold card) or local/demo **Docker Compose** (`docker compose -f docker-compose.prod.yml up --build`).

### C. LLM & Speech Fallbacks (`₹0/mo`)
- **LLM Drop-in (`LLM_API_URL` + `LLM_API_KEY` + `LLM_MODEL`):** Supports **Groq Free Tier** (`~30 RPM`, `~1,000 RPD`, `~8K TPM`), **OpenRouter `:free` tier** (`20 RPM`, `50 RPD`), or local **Ollama** (`OLLAMA_MODEL`), plus deterministic safety guardrails if all cloud LLMs are unavailable.
- **Speech Drop-in:** Browser native Web Speech API (`SpeechRecognition` + `speechSynthesis`) already activates seamlessly if Sarvam credits reach zero.

### D. Government-Supported India `+91` Alternatives (If DotVoice Requires Payment)
1. **CallerDesk via Startup India / Incubator Grants:** Up to `₹6,000–₹16,000` free virtual DID & IVR perks for DPIIT-recognized startups or incubator-backed teams (requires formal startup/TRAI KYC).
2. **C-DOT (Centre for Development of Telematics) / DoT Telecommunications Regulatory Sandbox & TTDF:** Official Government of India testbed support for recognized universities, research institutions, and R&D projects building indigenous telecom/VoIP health services.
