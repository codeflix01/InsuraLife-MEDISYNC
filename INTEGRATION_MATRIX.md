# InsuraLife MEDISYNC V1.1 — External Integration & Connector Matrix

Unconfigured external services always report `UNCONFIGURED` or `UNAVAILABLE` (never simulated as `LIVE`). Live status is exposed cleanly via `GET /api/health`, `GET /api/ready`, `GET /api/insuracall/status`, and `GET /api/connectors/status`.

| Integration / Capability | Default Dev/Demo (`PUBLIC_DEMO`) | Production (`INSURALIFE_MODE=PRODUCTION`) | Env Configuration | Honest Boundary |
| :--- | :--- | :--- | :--- | :--- |
| **Knowledge Base RAG** | `LIVE` | `LIVE` | `knowledge-base/*.md` | Grounded TF-IDF retrieval + prompt injection guardrails |
| **Configured LLM Inference** | `UNCONFIGURED` (degraded RAG active) | `UNCONFIGURED` unless key set | `LLM_API_URL`, `LLM_API_KEY`, `LLM_MODEL` or `OLLAMA_MODEL` | Explicitly sets `ai_degraded: true` when using deterministic fallback |
| **InsuraCall Telephony (Exotel)** | `LOCAL_PIPELINE_READY_PSTN_UNCONFIGURED` | `UNCONFIGURED` / `FAIL_CLOSED` | `TELEPHONY_PROVIDER`, `INSURACALL_PHONE_NUMBER`, `TELEPHONY_API_KEY`, `TELEPHONY_API_SECRET`, `PUBLIC_WEBHOOK_URL`, `PUBLIC_AUDIO_WEBSOCKET_URL` | Missing webhook secret fails closed (`401`) in production; PSTN requires DID + KYC verification |
| **Streaming Speech (Sarvam AI)** | `UNCONFIGURED` (local text/VAD active) | `UNCONFIGURED` | `SPEECH_PROVIDER=sarvam`, `SPEECH_API_KEY` | Live microphone & telephone STT/TTS across 11 Indian languages require API key |
| **Healthcare Facility Directory** | `SYNTHETIC_DEMO_ONLY` (`6` synthetic PHCs) | `UNAVAILABLE` (`returns []` if unset) | `FACILITIES_API_URL`, `FACILITIES_API_KEY` | Zero demo facilities or demo doctors exposed in `PRODUCTION` |
| **PostgreSQL Adapter** | SQLite WAL (local dev) | Configurable (`DATABASE_URL`) | `DATABASE_URL=postgresql://...` | SQL dialect/pool implemented; live daemon tests unexecuted without Postgres server |
| **Lab / Issuer Verification API** | `SANDBOX` fixture check only | `UNCONFIGURED` | `EXTERNAL_ISSUER_API_URL`, `EXTERNAL_ISSUER_API_KEY` | Unverified lab reports remain `SOURCE_UNVERIFIED` / `AUTHENTICITY_PENDING` |
| **Insurer Product & Claims API** | `SANDBOX` sample catalogue | `UNCONFIGURED` | `INSURER_PROVIDER_API_URL`, `INSURER_PROVIDER_API_KEY` | No binding quotes, underwriting, or claim settlement without licensed API |
| **Antivirus Upload Scanner** | Static MIME/PDF/macro hygiene | Same + optional external AV | `MALWARE_SCAN_CMD` | External daemon scanner optional; built-in magic-byte hygiene active |
