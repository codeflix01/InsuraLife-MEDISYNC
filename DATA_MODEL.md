# InsuraLife MEDISYNC V1.1 — Data Model & Persistence Architecture

InsuraLife MEDISYNC persists application state in a relational database supporting:
- **SQLite (`WAL` mode + `PRAGMA foreign_keys = ON`)** as the local/embedded default ([backend/db.py](file:///backend/db.py)).
- **PostgreSQL (`DATABASE_URL=postgresql://...`)** via `PostgresPoolManager` ([backend/postgres_adapter.py](file:///backend/postgres_adapter.py)) with `psycopg_pool`, transactional rollbacks, DDL/SQL dialect translation, and [scripts/migrate_sqlite_to_postgres.py](file:///scripts/migrate_sqlite_to_postgres.py). *(Note: SQLite WAL execution is fully verified locally; live PostgreSQL execution requires a running PostgreSQL server.)*

Managed via incremental idempotent migrations (`schema_migrations` versions `1` through `14`):

## Core & MEDISYNC Tables

| Table | Migration | Purpose | Key Invariants |
| :--- | :--- | :--- | :--- |
| `users` | Base + v1 | Patient, ASHA, doctor & ops accounts (`PBKDF2-SHA256` passwords, `consent_phi`) | Strict tenant scoping (`user_id`); real registration sets `is_demo=0` |
| `customer_profiles` & `user_preferences` | v3, v13 | Demographics, budget, preferred language, large text, notification prefs, legal disclosures, onboarding state | Real accounts start with zero policies (`NO_POLICY`) and empty medical records |
| `documents` & `extracted_field_corrections` | Base, v3 | Private uploaded medical reports (`private_uploads/`), extracted observations, DTI, patient issue notes | Extraction confidence separated strictly from issuer verification |
| `risks` & `provisional_assessments` | Base, v4 | Verified baseline (`SOURCE_VERIFIED` only) vs dynamically evaluated provisional risk snapshots | Unverified reports never overwrite `risks` |
| `health_passport_profiles`, `medical_timeline_events`, `passport_share_tokens` | v10 | Rural Health Passport, allergies, vaccinations, reminders & time-limited QR share tokens | QR tokens store only `SHA-256(token)` hashes (zero PHI in QR) and revoke anytime |
| `symptom_assessments`, `healthcare_action_plans` | v10 | Deterministic emergency screening, clarifications (`INSUFFICIENT_INFO_CLARIFY`), editable 8-agent plans | Missing symptoms never default to `ROUTINE_PHC` |
| `family_care_profiles`, `authorized_dependents`, `medical_expenses` | v4, v10 | Isolated dependent records & episode expense tracking | Minor dependents require `guardian_confirmed=True` |
| `asha_households`, `asha_visits`, `referrals`, `appointments` | v10 | Role-scoped ASHA household/visit worklists, referrals & clinic appointment requests | RBAC enforced per role; offline deduplication via `offline_client_id` |
| `caretwin_simulations`, `voiceback_checks`, `careloop_events`, `product_feedback` | v11 | CareTwin OOP comparisons, VoiceBack comprehension verification, CareLoop journeys, clinician reviews | Double-counting prevented; external review status defaults to `Awaiting external review` |
| `caller_phone_pins`, `insuracall_sessions`, `insuracall_turns`, `insuracall_webhook_nonces` | v12, v14 | PBKDF2 telephone PINs, bidirectional call metadata, separate transcript/recording consents & webhook replay nonces | Verbatim transcripts redacted unless `consent_transcript=1`; raw audio never retained without explicit consent |
| `agent_traces`, `workflow_runs`, `workflow_steps` | v2, v4 | Live 8-agent orchestration logs & SSE execution telemetry | Records real executed steps cleanly without secrets/CoT exposure |
| `audit`, `notifications`, `support`, `consent_records`, `idempotency_keys` | Base, v2, v10 | Tamper-evident SHA-256 hash-chained audit trail (`GET /api/audit/verify`), in-app alerts, support desk | Audited via `Database.verify_audit_chain()` |
