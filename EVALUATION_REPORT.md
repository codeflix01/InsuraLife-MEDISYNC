# InsuraLife MEDISYNC — Automated Evaluation & Benchmark Report

- **Evaluated At:** `2026-12-15T13:23:42.860772+00:00`
- **Environment:** Python `3.12.10` on `Windows-11-10.0.26300-SP0` (`PUBLIC_DEMO`)
- **Reproducible Command:** `cd backend && .\.venv\Scripts\python.exe evaluation\run_medisync_benchmarks.py`

## Benchmark Summary Table

| Evaluation Suite | Cases | Observed Result | Mean Latency |
| :--- | :--- | :--- | :--- |
| Deterministic Red-Flag Screening (EN/HI/MR/TA + Vitals) | 24 | 100.0% (Precision 1.0, Recall 1.0, F1 1.0) | 0.36 ms |
| Baseline Comparison: English Keyword-Only Red-Flag | 24 | Precision 1.0, Recall 0.1579, F1 0.2727 | — |
| Voice Language & Navigation Routing (EN/HI/MR/TA) | 8 | 100.0% | — |
| CareTwin Financial & Urgency Override Guard | 3 | 100.0% | 0.071 ms |
| CareBarrier Identification | 4 | 100.0% | — |
| VoiceBack Patient Understanding Check | 3 | 100.0% | — |
| Document OCR, Forensics & Prompt Injection Defense | 9 | All status checks passed: `True` (Injections blocked: `2/2`) | 154.45 ms (p95: 265.01 ms) |
| 8-Agent Unified Action Plan Execution | 8 agents | Completed (`8/8`) | 149.61 ms |
| Offline Sync Deduplication & RBAC Isolation | 2 checks | Dedup: `True`, RBAC: `True` | — |
| InsuraCall 11-Language Local WebSocket Pipeline | 11 langs | Passed: `11/11` | 47.54 ms (local WS) |
| Missing-Symptom Abstention & Postgres DDL Guard | 2 checks | Abstention: `True`, PG Live: `False` | — |

## Baseline Comparison Notes

1. **Multilingual + Vitals Red-Flag Screener vs. English Keyword-Only Baseline**: Recall improved from `0.1579` to `1.0` across `24` held-out 11-language + malformed + vitals cases.
2. **8-Agent Unified Action Plan vs. Single-Agent Chatbot**: Produces coordinated triage, DTI verification status, CareTwin cost comparison, and scheme matching in `149.61 ms` with full step auditability.

## Known Limitations

- All evaluation cases use synthetic or de-identified fixtures; software accuracy does **not** represent clinical validation.
- Speech recognition WER (`[{'lang': 'hi', 'wer': 0.0}, {'lang': 'mr', 'wer': 0.1667}]`) is computed on documented regional transcript pairs; live microphone & PSTN audio accuracy require configured carrier credentials.
- Live PostgreSQL execution (`postgres_live_daemon_tested: False`) is unexecuted locally when no PostgreSQL server is running (`DATABASE_URL` unset).
