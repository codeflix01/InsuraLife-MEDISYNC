# InsuraLife MEDISYNC V1.1 — Production Readiness, Honest Boundaries & Launch Blockers

## Verdict

InsuraLife MEDISYNC V1.1 is an **engineered, tested full-stack rural healthcare & affordability platform** (`FastAPI` + `React 18 PWA` + `RapidOCR ONNX` + `8 coordinated agents` + `InsuraCall AI` webhook/WebSocket audio pipeline). It enforces strict patient-level isolation, zero-mock production facility rules, encrypted consent-gated offline vaults, deterministic emergency screening, and tamper-evident audit logging.

**Critical Disclosure:** While engineering infrastructure is verified in local/demo tests, the platform is **NOT cleared for unregulated public clinical or telecom rollout** until the external launch blockers below are resolved.

---

## Verified Capabilities vs. External Launch Blockers

### 1. Verified Local Engineering Functionality
- **Patient Onboarding, RBAC & Isolation:** Registration (`is_demo=0`, `NO_POLICY`), onboarding persistence (`user_preferences`), password recovery logging, DPDP JSON export/delete, and strict `user_id` isolation across patient/ASHA/doctor roles.
- **InsuraCall Security & Streaming Pipeline:** Fail-closed HMAC webhook signature verification in `PRODUCTION`, replay nonce tracking, signed short-lived `ws_token` WebSocket auth, pure-Python mu-law/PCM16 codecs, speech buffering + EOU detection, async Sarvam AI adapters, separated `consent_transcript` / `consent_recording` flags, and 11-language local orchestration.
- **Medical Intelligence & Safety:** RapidOCR ONNX + PyMuPDF extraction, 8-axis offline forensics + DTI, non-fabrication report explainer, deterministic 11-language + vitals emergency screener, and safe missing-symptom abstention (`INSUFFICIENT_INFO_CLARIFY`).
- **Offline Security:** Service worker excludes `/api/*` from shared caches; patient snapshots require explicit consent and Web Crypto AES-GCM-256 encryption with 24h expiry, logout cleanup, and account-switch purge.
- **CareTwin, CareBarrier, VoiceBack, CareLoop & InsuraFinance:** Decimal-safe constraint pathway comparisons with urgency override and zero double-counting.

### 2. External Blockers & Unexecuted Environment Dependencies (Must Complete Before Live Launch)
1. **PSTN Telephony & Streaming Speech Keys:** Provision Exotel AgentStream DID (with TRAI KYC) and Sarvam AI production API keys (`TELEPHONY_*`, `SPEECH_API_KEY`) and execute real PSTN carrier test calls.
2. **External LLM Provider:** Set `LLM_API_URL` / `LLM_API_KEY` (or local `OLLAMA_MODEL`) for live natural-language phrasing (`ai_degraded: true` deterministic fallback active until configured).
3. **Authorized Facility & Insurer APIs:** Connect ABDM HFR / state HMIS (`FACILITIES_API_URL`) and licensed insurer/TPA endpoints (`INSURER_PROVIDER_API_URL`).
4. **Live PostgreSQL Server Verification:** Provision managed PostgreSQL (`DATABASE_URL`), install `backend/requirements-postgres.txt`, run `scripts/migrate_sqlite_to_postgres.py`, and verify against live Postgres.
5. **Clinical Validation & Regulatory Compliance:** Obtain qualified physician/ASHA external validation (status: `Awaiting external review`), DPDP Act legal governance review, and IRDAI compliance review where applicable.
