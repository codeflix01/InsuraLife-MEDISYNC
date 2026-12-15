# InsuraLife MEDISYNC V1.4 — Centralized Integration Status Matrix

Generated from real host runtime audit (`get_admin_integrations_report(..., verify_live=True)`):

| Integration ID | Category | Verified Status | Active Implementation / Config | Secret Redaction |
|---|---|---|---|---|
| `database` | Persistent Healthcare DB | **LIVE_VERIFIED** (SQLite WAL; Postgres Docker Compose ready) | `backend/.env`, `docker-compose.prod.yml` | Strong `POSTGRES_PASSWORD` generated in `.env` |
| `llm_inference` | Local / Cloud LLM | **LIVE_VERIFIED** (Local Ollama `qwen2.5:3b`; Cloud Gemini optional) | `OLLAMA_MODEL=qwen2.5:3b` (free local); `GEMINI_API_KEY` optional | Never exposed |
| `pubmed_knowledge_fetch` | Live Biomedical Literature | **LIVE_VERIFIED** | `LIVE_KNOWLEDGE_FETCH=true` (`esearch` + `efetch` XML) | PII-stripped queries |
| `google_maps_insuramap` | Google Maps Platform | **UNCONFIGURED** (External fallback active, 0 fake hospitals) | `GOOGLE_MAPS_SERVER_API_KEY`, `VITE_GOOGLE_MAPS_JS_API_KEY` | Server key backend-only |
| `sarvam_speech` | Regional Voice AI (11 Langs) | **EXTERNALLY_BLOCKED** | `SPEECH_PROVIDER=sarvam`, `SPEECH_API_KEY` | Never exposed |
| `exotel_telephony` | PSTN Calling & Audio WS | **EXTERNALLY_BLOCKED** (`cloudflared` CLI available for WSS) | `TELEPHONY_*`, `INSURACALL_PHONE_NUMBER`, `PUBLIC_*_URL` | Never exposed |
| `smtp_email` | Email Verification & Recovery | **UNCONFIGURED** | `SMTP_HOST`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` | Never exposed |
| `sms_otp` | Phone Ownership OTP | **UNCONFIGURED** | `SMS_API_URL`, `SMS_API_KEY` | Never exposed |
| `abdm_digilocker_tpa` | DPI & Partner Feeds | **UNCONFIGURED** | Institutional onboarding required | Never exposed |

Run masked local setup wizard anytime:
```powershell
backend\.venv\Scripts\python.exe backend\setup_live_apis.py
```
