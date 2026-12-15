# InsuraLife MEDISYNC V1.0 — Cloud Deployment, Security & Cost Guide

**Repository Name Target:** `InsuraLife-MEDISYNC` (Independent repository; zero connection or push target to original InsuraLife repo)  
**Target Topology:** Vercel (React PWA Frontend) + Railway (FastAPI Docker Backend + Managed PostgreSQL + Persistent Volume `/data/runtime`)

---

## 1. Deployment Topology & Verified Config Files

1. **Frontend (Vercel — `frontend/` root directory):**
   - Config: [frontend/vercel.json](frontend/vercel.json) (SPA client-side routing fallback, `sw.js` `no-cache`, `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`).
   - All API calls (`request()`, SSE streams, PDF downloads) and WebSocket connections (`InsuraCallView.jsx`) resolve dynamically through `apiUrl()` / `wsUrl()` in [frontend/src/api.js](frontend/src/api.js) using `VITE_API_BASE_URL` and optional `VITE_WS_BASE_URL`.
   - Build variables in Vercel Project Settings:
     - `VITE_API_BASE_URL=https://<your-railway-backend>.up.railway.app`
     - `VITE_GOOGLE_MAPS_JS_API_KEY=<HTTP-referrer restricted browser key>` (NEVER place server keys in Vercel `VITE_*` variables!)
2. **Backend (Railway — Root `railway.toml` + `backend/Dockerfile`):**
   - Builds via [backend/Dockerfile](backend/Dockerfile) on Python `3.12-slim` with Tesseract OCR, RapidOCR ONNX, `requirements.txt`, and `requirements-postgres.txt`.
   - Dynamically binds Railway's `$PORT` (`uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}`).
   - Healthcheck: `GET /api/ready` (`railway.toml`).
   - **Persistent Storage:** Attach a Railway persistent Volume mounted at **`/data/runtime`** and set `INSURALIFE_STATE_DIR=/data/runtime` so uploaded medical reports remain durable across container rebuilds & restarts.
3. **Managed Production Database (Railway PostgreSQL):**
   - Attach Railway PostgreSQL plugin -> link `DATABASE_URL=${{Postgres.DATABASE_URL}}` via private internal networking.
   - `postgres_adapter.py` executes versioned schema migrations `1..16` automatically on startup with connection handling & constraints.
   - Required production backend variables:
     - `INSURALIFE_MODE=PRODUCTION`
     - `INSURALIFE_ENV=production`
     - `INSURALIFE_ALLOW_DEMO_MODE=false`
     - `INSURALIFE_JWT_SECRET=<48-byte random URL-safe token>`
     - `INSURALIFE_CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
     - External API keys (`GEMINI_API_KEY`, `GOOGLE_MAPS_SERVER_API_KEY`, `SPEECH_PROVIDER=sarvam`, `SPEECH_API_KEY`, `TELEPHONY_*`, `SMTP_*`, `SMS_*`, `LIVE_KNOWLEDGE_FETCH=true`)

---

## 2. Security & Healthcare Staging Restrictions

- **Deploy Restricted Staging First:** Keep `INSURALIFE_MODE=PRODUCTION` (disables `/api/login` synthetic `Demo@123` accounts with HTTP `403` and enforces >= 32-char JWT secrets), register only synthetic test accounts, and verify incognito public accessibility before connecting real patient traffic.
- **Zero Public Clinical Claims:** Public deployment does **NOT** constitute clinical validation, CDSCO medical device approval, TRAI/DoT telecom clearance, or official PM-JAY/ASHA affiliation. Real patients require regulatory/privacy legal sign-off (DPDP Act 2023 compliance, Data Fiduciary consent notices, encrypted S3/object storage & DLT SMS approval).

---

## 3. Estimated Recurring Monthly Cloud Infrastructure Costs (Indicative Public Tiers)

> **Honest Note:** Actual usage fees depend on call minutes, Places queries, and traffic volume. Nothing has been billed or subscribed automatically.

| Service | Tier Option | Indicative Monthly Estimate | Notes |
|---|---|---|---|
| **GitHub** (`InsuraLife-MEDISYNC` private/public repo) | Free Tier | **\$0 / mo** | Unlimited repos |
| **Vercel** (Frontend React PWA) | Hobby (non-commercial hackathon) / Pro | **\$0 / mo** (Hobby) or **\$20 / mo** (Pro team) | HTTPS CDN + automatic SPA deploys |
| **Railway** (Backend Docker + PostgreSQL + `/data/runtime` volume) | Trial (\$5 credit) -> Hobby/Pro usage-based | **~\$5 – \$20 / mo** | 1–2 GB RAM recommended for RapidOCR ONNX + FastAPI + Postgres volume |
| **Google Gemini API** | Free tier / Pay-as-you-go | **\$0** (free tier) up to **~\$2–\$10 / mo** | `gemini-2.0-flash` metered per token beyond free RPM/RPD |
| **Google Maps Platform** | Free monthly credit (\$200 credit tier) | **\$0** within free tier (billing card required) | Daily quota cap (`GOOGLE_MAPS_DAILY_QUOTA_LIMIT=500`) prevents overages |
| **Sarvam AI (STT/TTS)** | Starter trial -> Pay-as-you-go | Usage-based (~₹1–₹3 / min audio est.) | Confirm live tariff inside `dashboard.sarvam.ai` |
| **Exotel PSTN + DID** | Paid Indian business plan + KYC | Paid plan (varies by DID & call minutes) | Mandatory Indian telecom KYC required |
| **NCBI PubMed (`efetch`)** | Public NLM API | **\$0 / mo** | Rate-limited free public API |
