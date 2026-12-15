# InsuraLife MEDISYNC V1.4 — Live API Setup & Activation Guide

Configure credentials **strictly inside local protected environment files** (`backend/.env` or Docker/cloud secret manager). Never commit `.env` files or place server keys inside frontend bundles.

---

## 1. Advanced Live AI (LLM Provider)

Choose **one** configured provider in `backend/.env`:

| Provider | Official Registration / Source | Required Variables in `backend/.env` | Recommended Model |
|---|---|---|---|
| **Google Gemini API** | https://aistudio.google.com/apikey | `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-2.0-flash` | `gemini-2.0-flash` |
| **OpenAI-Compatible API** | https://platform.openai.com/api-keys | `LLM_API_URL=https://api.openai.com/v1`, `LLM_API_KEY`, `LLM_MODEL=gpt-4o-mini` | `gpt-4o-mini` |
| **Local Ollama (Zero-Cloud)** | https://ollama.com/download | `OLLAMA_MODEL=llama3.1`, `OLLAMA_URL=http://127.0.0.1:11434` | `llama3.1` / `qwen2.5:7b` |

---

## 2. Sarvam AI Speech Streaming (11-Language STT & TTS)

- **Official Console:** https://dashboard.sarvam.ai/
- **Setup:** Register, generate API subscription key, fund API quota if required.
- **Variables in `backend/.env`:**
  - `SPEECH_PROVIDER=sarvam`
  - `SPEECH_API_KEY=<your-sarvam-subscription-key>`
- **Active Interfaces:** Official WSS streaming `wss://api.sarvam.ai/speech-to-text/ws` (`saarika:v2.5`) with explicit HTTP chunked fallback, plus ordered multi-chunk `bulbul:v2` TTS concatenation.

---

## 3. Exotel Programmable Telephony (InsuraCall AI)

- **Official Portal:** https://my.exotel.com/
- **Requirements:** Entity KYC verification, virtual DID number purchase/activation, and public HTTPS + WSS reverse proxy (TLS).
- **Variables in `backend/.env`:**
  - `TELEPHONY_PROVIDER=exotel`
  - `INSURACALL_PHONE_NUMBER=+91<verified-did>`
  - `TELEPHONY_ACCOUNT_ID=<exotel-sid>`
  - `TELEPHONY_API_KEY=<exotel-api-key>`
  - `TELEPHONY_API_SECRET=<exotel-api-secret>`
  - `PUBLIC_WEBHOOK_URL=https://<your-domain>/api/insuracall/webhook/inbound`
  - `PUBLIC_AUDIO_WEBSOCKET_URL=wss://<your-domain>/api/insuracall/ws`

---

## 4. Google Maps Platform (InsuraMap)

- **Official Cloud Console:** https://console.cloud.google.com/google/maps-apis/
- **Enable 4 APIs:** `Geocoding API`, `Places API (New)`, `Routes API`, and `Maps JavaScript API`.
- **Key Separation Security Rule:**
  1. `GOOGLE_MAPS_SERVER_API_KEY` (in `backend/.env`, IP-restricted to backend host — NEVER exposed to frontend)
  2. `VITE_GOOGLE_MAPS_JS_API_KEY` (in `frontend/.env` or Docker `--build-arg`, HTTP-referrer restricted to exact web domain)
  3. Optional `GOOGLE_MAPS_BROWSER_API_KEY` (only if serving restricted browser key via authenticated `/api/insuramap/config`)
  4. Cost guardrails: `GOOGLE_MAPS_PLACES_ENABLED=true`, `GOOGLE_MAPS_DAILY_QUOTA_LIMIT=500`

---

## 5. Live Medical Literature & Notifications

- **NCBI PubMed (`efetch` + `esearch`):** Set `LIVE_KNOWLEDGE_FETCH=true` in `backend/.env` (free public NLM E-utilities; automatically strips PII before queries).
- **SMTP Email & SMS OTP:** Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` and `SMS_API_URL`, `SMS_API_KEY` (e.g., https://www.msg91.com/ or AWS SES/SNS).

---

## 6. Production PostgreSQL & Docker Compose

1. Generate strong `INSURALIFE_JWT_SECRET` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
2. Set `POSTGRES_PASSWORD`, `INSURALIFE_CORS_ORIGINS=https://your-domain.com`, and required API keys inside root `.env`.
3. Build & start:
   ```powershell
   docker compose -f docker-compose.prod.yml up -d --build
   ```
4. Verify admin readiness matrix (`insurer` role only): `GET /api/admin/integrations/status?verify_live=true`.
