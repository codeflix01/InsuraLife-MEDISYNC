# InsuraLife MEDISYNC — Security, Privacy & Responsible AI Verification

## Controls Implemented

1. **Authentication & RBAC (`backend/main.py`, `backend/medisync_routes.py`)**:
   - HS256 JWT tokens with PBKDF2-SHA256 (260,000 iterations) salted password hashes.
   - `PRODUCTION` mode rejects demo accounts (`HTTP 403`) and requires a `>=32`-char non-default `INSURALIFE_JWT_SECRET`.
   - Role guards separate `customer`, `asha`, `doctor`, and `insurer` endpoints (`HTTP 403` on unauthorized access).
2. **Patient-Level Isolation & Minor Protection**:
   - All SQL queries filter strictly by `user["id"]` (`user_id = ?`).
   - Minor family profiles (`age < 18`) require `guardian_confirmed=True` (`HTTP 400` otherwise).
   - Browser offline cache keys are prefixed with `medisync_vault_<userId>_` and cleared on logout (`clearUserOfflineVault`).
3. **Zero PHI in QR Codes**:
   - `POST /api/passport/share-token` stores only `SHA-256(raw_token)` in `passport_share_tokens`.
   - QR PNGs encode only `/api/passport/shared/<opaque-token>`, supporting time expiration and instant patient revocation (`POST /api/passport/share-token/{id}/revoke`).
4. **Tamper-Evident Audit Chain (`backend/db.py`)**:
   - Hash-chained SHA-256 `audit` rows verified by `Database.verify_audit_chain()`.
5. **Deterministic Safety & Prompt-Injection Guardrails**:
   - Emergency red-flag screening (`symptom_engine.py`), CareTwin OOP math (`caretwin_engine.py`), and scheme/eligibility rules run deterministically independent of LLMs.
   - Untrusted document text and InsuraBot inputs pass through prompt-injection filters (`agent_runtime/tools.py`, `retrieval.py`).
6. **Self-Service Data Export & Deletion**:
   - `GET /api/auth/export` (DPDP JSON export) and `DELETE /api/auth/my-data`.
