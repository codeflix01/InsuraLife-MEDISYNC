# InsuraLife MEDISYNC V1.0 — Production Deployment, Database, Backup & Regulatory Readiness Guide

## 1. Environments & Required Configuration

Configure `backend/.env` from [backend/.env.example](../backend/.env.example).

| Variable | Development / Demo | Production Requirement |
| :--- | :--- | :--- |
| `INSURALIFE_MODE` | `PUBLIC_DEMO` | `PRODUCTION` (disables demo users & sandbox issuance `HTTP 403`) |
| `INSURALIFE_ENV` | `demo` | `production` |
| `INSURALIFE_ALLOW_DEMO_MODE` | `true` | `false` |
| `INSURALIFE_JWT_SECRET` | dev fallback | Mandatory `>=32`-char cryptographically random secret |
| `INSURALIFE_CORS_ORIGINS` | `http://127.0.0.1:5173` | Exact deployed HTTPS origins only |
| `TELEPHONY_*` & `INSURACALL_PHONE_NUMBER` | blank (`UNCONFIGURED`) | Authorized Exotel / Indian DID credentials + public `HTTPS`/`WSS` URLs |
| `SPEECH_PROVIDER` & `SPEECH_API_KEY` | blank | Sarvam AI (`saarika` STT + `bulbul` TTS) subscription key |

## 2. Database Architecture, Migrations & Hot Backups

- **Embedded Active Relational Engine**: SQLite with WAL journaling (`PRAGMA journal_mode=WAL`), foreign keys enforced (`PRAGMA foreign_keys=ON`), versioned idempotent schema migrations (`schema_migrations` versions `1` through `13` in [backend/db.py](../backend/db.py)), and a tamper-evident SHA-256 hash chain on audit logs (`DATABASE.verify_audit_chain()`).
- **Horizontal Multi-Worker Production Scale (PostgreSQL Path)**: Deploy single-writer SQLite on persistent volume (`insuralife_data:/data/runtime`) for vertical single-node setups, or provision managed PostgreSQL (`DATABASE_URL=postgresql+psycopg://...`) with identical schema tables when scaling across multiple stateless containers.
- **Hot Online Backup & Verification**:
  ```powershell
  python scripts/backup_db.py backup
  ```
  Creates a transactionally consistent snapshot via `sqlite3.Connection.backup`, runs `PRAGMA integrity_check`, and writes a `.sha256` checksum manifest.
- **Restore & Rollback**:
  ```powershell
  python scripts/backup_db.py restore backend/runtime/backups/<backup_file>.db
  ```

## 3. Health, Readiness & Observability Probes

- **Liveness**: `GET /api/health`
- **Readiness**: `GET /api/ready` (verifies database `SELECT 1`, writable upload directory, OCR runtime, ML registry, and telephony/speech configuration status; returns `503` when DB or storage is unavailable).
- **Authenticated Ops Telemetry**: `GET /api/ops/metrics` (`asha` / `doctor` / `insurer` roles) returns real SQLite row counts and live SHA-256 audit chain verification.

## 4. Docker Compose Startup & Public TLS Reverse Proxy

```powershell
docker compose up --build
```
In public production, terminate HTTPS/WSS in front of `uvicorn` (port `8000`) and Nginx (port `80`) using TLS 1.2+ (Caddy / Nginx / Cloudflare / cloud ingress) so WebSocket audio frames (`wss://.../api/insuracall/ws/{session_id}`) and webhook HMAC signatures (`X-Exotel-Signature`) operate exclusively over encrypted transport.

## 5. Clinical, Telecom & Regulatory Launch Blockers (Before Public Patient Rollout)

1. **Clinical Validation & Physician Sign-Off**: Software evaluation on synthetic/de-identified benchmarks does not constitute clinical safety certification. External clinician & ASHA worker validation remains **`Awaiting external review`**.
2. **Telecom KYC & Carrier Provisioning**: Purchase and TRAI/telephony KYC verification for an Indian DID + Exotel AgentStream + Sarvam AI production quota (not purchased without owner authorization).
3. **Privacy & Healthcare Compliance**: DPDP Act (India) DPO governance, clinical establishment disclosures, and ABDM HFR/HIU onboarding audit if integrating official ABDM APIs.
