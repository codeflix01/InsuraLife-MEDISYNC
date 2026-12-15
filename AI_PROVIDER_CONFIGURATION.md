# InsuraLife MEDISYNC V1.3 — AI & Google Maps Provider Configuration Guide

## 1. Active Runtime Detection (`detect_configured_llm_provider`)

InsuraLife MEDISYNC **never** simulates live LLM connectivity or reports a cloud model as active when keys are unconfigured:

- **Current Verified Environment State:**
  - `configured`: `false`
  - `provider`: `NONE_UNCONFIGURED`
  - `ai_mode`: `DEGRADED_DETERMINISTIC_RAG` (`ai_degraded: true`)
  - Local Ollama check: `OLLAMA_UNAVAILABLE` (not running in local verification environment)
- **Supported Provider Backends (via `backend/.env`):**
  1. **OpenAI-Compatible Endpoint**: Set `LLM_API_URL`, `LLM_API_KEY`, and `LLM_MODEL` (e.g., `gpt-4o-mini`).
  2. **Google Gemini API**: Set `GEMINI_API_KEY` and optional `GEMINI_MODEL` (default `gemini-2.0-flash`).
  3. **Local Ollama Inference**: Run `ollama serve`, pull model, set `OLLAMA_MODEL` and `OLLAMA_URL` (`http://127.0.0.1:11434`).

---

## 2. InsuraMap Google Maps Platform Configuration (`backend/config.py`)

Keys are strictly separated between backend server APIs and browser JS rendering:

| Variable | Side | Purpose | Cost & Compliance Guard |
|---|---|---|---|
| `GOOGLE_MAPS_SERVER_API_KEY` | **Backend ONLY** (never in frontend bundle or `/api/insuramap/config`) | Geocoding API, Places API (New) Nearby/Text/Details, Routes API v2 (`computeRoutes`) | Daily quota cap (`GOOGLE_MAPS_DAILY_QUOTA_LIMIT=500`), route lookup limited to top 5 results, circuit breaker on repeated errors |
| `GOOGLE_MAPS_BROWSER_API_KEY` | Frontend (optional runtime feed) | Interactive Google Maps JavaScript widget | Restrict via HTTP referrer allowlist in Google Cloud Console |
| `VITE_GOOGLE_MAPS_JS_API_KEY` | Frontend `.env` | Build-time Maps JS key alternative | Restricted browser key only |
| `GOOGLE_MAPS_PLACES_ENABLED` | Backend (`true`/`false`) | Feature toggle for Google Places calls | Set `false` to operate in zero-cost external-link fallback mode |
| `GOOGLE_MAPS_DAILY_QUOTA_LIMIT` | Backend (`500`) | Hard daily API request cap per UTC day | Returns `QUOTA_EXCEEDED` cleanly without surprise charges |

---

## 3. Telephony, Speech, Database & Knowledge Fetch Flags

- **InsuraCall Telephony/Speech:** `TELEPHONY_PROVIDER`, `INSURACALL_PHONE_NUMBER`, `TELEPHONY_ACCOUNT_ID`, `TELEPHONY_API_KEY`, `TELEPHONY_API_SECRET`, `PUBLIC_WEBHOOK_URL`, `PUBLIC_AUDIO_WEBSOCKET_URL`, `SPEECH_PROVIDER`, `SPEECH_API_KEY`.
- **Database:** Embedded SQLite WAL by default (`INSURALIFE_STATE_DIR`); optional PostgreSQL via `DATABASE_URL` (`postgres_adapter.py`).
- **Live Literature Lookup:** `LIVE_KNOWLEDGE_FETCH=false` (default offline/curated; enable `true` only with verified internet egress).
