# InsuraLife MEDISYNC — 16-Stage HACKTRON 2026 Live Competition Demo Script

**Demo Mode Accounts (Clearly Labeled Synthetic Demo):**
- Patient: `customer` / `Demo@123` (or register a fresh account)
- ASHA Worker (Demo): `asha` / `Demo@123`
- PHC Doctor (Demo): `doctor` / `Demo@123`

## End-to-End Walkthrough (3–5 Minutes)

1. **Stage 1 — Marathi/Hindi Live Voice (`Voice AI & Symptoms`)**: Select `मराठी (Marathi)` or `हिन्दी (Hindi)`, click **Tap Microphone** (live Web Audio waveform responds to voice) or click `"Marathi Fever & Schemes"` / `"मुझे आयुष्मान भारत PM-JAY योजना की जानकारी चाहिए"`.
2. **Stage 2 — Symptom Assessment & Red-Flag Screening**: Open **Symptom Assessment & Red Flags**, enter fever + cough (or test deterministic emergency red-flag trigger with chest pain / SpO2 < 90).
3. **Stages 3–5 — Report Upload, RapidOCR & DTI Verification (`Reports & AI Explainer`)**: Upload a medical lab PDF/photo -> inspect **Offline Verification Passed**, DTI score, extraction confidence vs issuer status separation, and click **AI Explain Report** to view Marathi/Hindi/Tamil explanations + Recharts chart + PDF export.
4. **Stages 6–7 — CareBarrier AI & CareTwin Pathways (`CareTwin Pathways`)**: Adjust Treatment Cost / Household Budget sliders and toggle Emergency Urgency Override to see CareBarrier alerts and side-by-side PHC/CHC/PM-JAY/Private/Teleconsultation comparison without benefit double-counting.
5. **Stages 8–9 — InsuraFinance & Govt Schemes (`InsuraFinance`, `Govt Schemes & Care`)**: Inspect family budget vs OOP ledger, 3/5/10-year projections, and Maharashtra/Tamil Nadu PM-JAY/MJPJAY/Jan Aushadhi RAG matches with verified official links.
6. **Stage 10 — VoiceBack Teach-Back (`Voice AI & Symptoms`)**: Click **Ask Teach-Back Question**, speak/enter patient recall in Marathi or Hindi, and verify comprehension status.
7. **Stage 11 — Rural Health Passport & QR (`Rural Health Passport`)**: Generate a time-limited QR share token (QR encodes `/api/passport/shared/<token>`, zero PHI), test revocation, and download Passport PDF.
8. **Stage 12 — ASHA Worker Portal**: Sign in as `asha` / `Demo@123` -> inspect prioritized maternal/child household worklist and log/refer a visit.
9. **Stages 13–14 — Offline Access & Reconnect Sync (`CareLoop & Offline Sync`)**: Switch browser DevTools Network to **Offline**, verify cached Health Passport / Emergency Card / CareLoop access, queue an offline CareLoop check-in or ASHA visit, return **Online**, and verify deduplicated sync to SQLite.
10. **Stages 15–16 — CareLoop & Real-Time SSE Agent Execution (`AI Execution Dashboard`)**: Click **Run Live SSE Pipeline** to watch all 8 specialist agents stream real execution timings, dependency handoffs, and supporting evidence citations.
