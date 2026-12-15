# InsuraLife MEDISYNC V1.2 — Verified Test, Browser & Benchmark Results

All checks below were executed directly against the InsuraLife MEDISYNC V1.2 codebase on Windows (Python `3.12.10`, Node.js / Vite `6.4.6`).

## 1. Automated Verification Summary

| Check / Suite | Command | Result | Notes & Honest Scope |
| :--- | :--- | :--- | :--- |
| **Full Backend `pytest` Suite** | `.\.venv\Scripts\python.exe -m pytest -q` | **`112 passed, 1 warning in 137.56s`** | Includes V1.2 tests (`test_v12_blockers.py`: Exotel mu-law codecs, 20ms frames, TTS chunking, phone OTP ownership verification, password reset confirm, 11-lang label consistency) plus all V1.0/V1.1/core OCR/DTI/ML/Claims/InsuraCall tests. |
| **MEDISYNC V1.2 Benchmark Suite** | `.\.venv\Scripts\python.exe evaluation\run_medisync_benchmarks.py` | **Passed (`BENCH_EXIT=0`)** | 24 held-out 11-lang red-flag cases (`F1=1.0`, `0.383 ms` vs keyword baseline `F1=0.2727`), `11/11` local InsuraCall WS (`36.82 ms` mean), `8/8` voice nav (`100%`), `9/9` OCR/forensics (`2/2` prompt injections blocked, `162.14 ms` mean), `8/8` Unified Action Plan (`130.41 ms`). |
| **Frontend Production Build** | `npm.cmd run build` | **Succeeded in `13.02s`** | `2017 modules transformed`; code-split entry JS **`115.58 kB`** (`32.65 kB` gzip). |
| **Post-Build Live Browser QA (`127.0.0.1:4173`)** | Headless Chromium against `vite preview` | **`0` console errors, `0` failed requests (`30/30` OK)** | Verified login collapsible, `Est. Bill (INR ₹):` label, InsuraCall OTP & local Telugu WS turn (`28 ms`), Settings AES-GCM opt-in toggle, offline encrypted queueing (`off-...`), clean logout reset, ASHA two-user isolation (`0` items leaked), and `390x844` mobile layout (`0` overflowing elements). |
| **Python Dependency & Secret Checks** | `pip check` + regex secret scan | **`No broken requirements found.` / `SECRET_HITS=0`** | Zero hardcoded API keys or private keys in source/docs/configs. |
| **Hot SQLite Backup** | `scripts\backup_db.py backup` | **`BACKUP_OK`, `integrity=ok`** | Generates hot SQLite snapshot + `.sha256` manifest. |

## 2. Checks Externally Blocked or Unexecuted Locally

1. **Live PSTN Carrier Calling (`InsuraCall AI`) & SMS OTP Delivery:** Exotel DID + TRAI KYC + `SPEECH_API_KEY` + `SMS_API_URL` are not provisioned locally (`LOCAL_PIPELINE_READY_PSTN_UNCONFIGURED`, `SMS_GATEWAY_UNCONFIGURED_TEST_ONLY`).
2. **Live PostgreSQL Server Execution (`docker-compose.prod.yml`):** No running PostgreSQL daemon on host (`postgres_live_daemon_tested: false`); SQL/DDL translation & `_HybridRow` ran unit tests cleanly while live PostgreSQL container execution remains unverified on this host.
3. **Live LLM, ABDM HFR Facilities & SMTP Delivery:** `LLM_API_KEY`, `FACILITIES_API_URL`, and `SMTP_HOST` remain unset (`ai_degraded: true`, `facilities` returns `[]` in `PRODUCTION`, `SMTP_UNCONFIGURED_LOCAL_ONLY`).
4. **Offline `npm audit`:** `npm.cmd audit --omit=dev` could not reach `registry.npmjs.org` inside the network-restricted sandbox.
5. **External Clinical / ASHA Review:** Review status remains **`Awaiting external review`**.
