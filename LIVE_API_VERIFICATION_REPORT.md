# InsuraLife MEDISYNC V1.4 — Live API Verification Report

**Verification Timestamp (UTC):** `2026-12-15T13:37:10Z`  
**Audit Method:** Direct runtime probes via `GET /api/admin/integrations/status?verify_live=true` on local host + offline sandbox `pytest` (`129 passed`) + `npm.cmd run build`.  
**Honesty Policy:** No paid subscription or unconfigured credential is claimed active. Services are strictly labeled from actual verification results.

---

## 1. Live Verification Results per Integration

| Integration | Verification Method Executed | Observed Status | Evidence / Current State |
|---|---|---|---|
| **Embedded Database (SQLite WAL)** | Executed `SELECT 1` + migrations `1..16` + 129 backend tests | **LIVE_VERIFIED** | Operational local healthcare persistence, saved places, call turns, hash-chained audit logs |
| **Local LLM Inference (`Ollama qwen2.5:3b`)** | Real host HTTP probe (`http://127.0.0.1:11434/api/generate`) + real grounded queries (`EN` / `HI`) | **LIVE_VERIFIED** | Configured automatically via free local Ollama (`OLLAMA_MODEL=qwen2.5:3b`). Note: falls back automatically to `DEGRADED_DETERMINISTIC_RAG` if Ollama stops or times out. |
| **NCBI PubMed Live Knowledge (`efetch`)** | Live outbound HTTPS `esearch` + `efetch` XML retrieval (`LIVE_KNOWLEDGE_FETCH=true`) | **LIVE_VERIFIED** | Retrieved real abstracts with PII stripping & `RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS` tag |
| **Cloud Gemini / OpenAI LLM** | Checked OS & `.env` (`GEMINI_API_KEY`, `LLM_API_KEY`) | **UNCONFIGURED** | Free tier available via Google AI Studio; awaiting user API key for higher multilingual fidelity than 3B local model |
| **PostgreSQL Production Container** | DDL/cursor tests + `backend/Dockerfile` (`requirements-postgres.txt`) + `docker-compose.prod.yml` | **CONFIGURED_BUT_UNVERIFIED** | `POSTGRES_PASSWORD` & strong `INSURALIFE_JWT_SECRET` generated in root `.env`; Docker Desktop Linux engine daemon not running (`//./pipe/dockerDesktopLinuxEngine` not started) |
| **Google Maps Platform (InsuraMap)** | Checked keys + unconfigured fallback + mocked HTTP transport (`test_insuramap.py`) | **UNCONFIGURED** | `GOOGLE_MAPS_SERVER_API_KEY` & `VITE_GOOGLE_MAPS_JS_API_KEY` unset; `0` fake hospitals returned; external Google Maps links active |
| **Sarvam AI Speech (STT / TTS)** | Verified 50fps WS audio + multi-chunk WAV merge (`test_v14_patch.py`) | **EXTERNALLY_BLOCKED** | `SPEECH_PROVIDER` & `SPEECH_API_KEY` unset; awaiting user Sarvam key |
| **Exotel PSTN Telephony** | Verified webhook HMAC, replay nonces & 50fps 20ms µ-law framing; `cloudflared` binary present | **EXTERNALLY_BLOCKED** | Requires user Exotel KYC, DID activation & TLS webhook/WSS URL |
| **SMTP Email & SMS OTP Gateways** | Checked config + OTP challenge generation | **UNCONFIGURED** | `SMTP_*` and `SMS_*` empty; awaiting user provider credentials |
| **ABDM / DigiLocker / NABL / Insurer / TPA** | Inspected `connectors.py` adapters | **UNCONFIGURED** | Partner onboarding / institutional credentials required |
