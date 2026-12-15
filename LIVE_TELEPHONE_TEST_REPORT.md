# InsuraLife MEDISYNC V1.3 — InsuraCall AI Live Telephone & Connectivity Report

**Audited Modules:** `backend/insuracall.py`, `backend/insuracall_routes.py`, `backend/insuramap.py`  
**Honest Carrier Status:** **EXTERNALLY_BLOCKED_PENDING_CARRIER_CREDENTIALS** (Real PSTN calling and live Exotel/Sarvam carrier audio are **never** fabricated or marked `LIVE` without verified live credentials and network reachability).

---

## 1. Implemented Telephone Architecture

1. **Inbound Webhook & Security Hardening**:
   - Mandatory webhook signature/token authentication with **fail-closed behavior in `PRODUCTION` mode** when telephony secrets are absent.
   - Nonce replay protection persisted in `insuracall_webhook_nonces`.
   - Short-lived signed audio WebSocket tokens (`create_ws_audio_token`), session expiration (`expires_at`), and strict session ownership enforcement on PIN verification, turns, and call termination.
2. **Bidirectional Streaming & Voice Pacing**:
   - Supports Exotel AgentStream binary/base64 8kHz PCM µ-law frame decoding and outgoing frame encoding, speech turn buffering, end-of-utterance detection, and natural barge-in interruption hooks.
   - Connected directly to the unified `retrieval.answer(..., voice_mode=True)` and `run_validated_medical_intelligence(..., voice_mode=True)` pipeline so callers receive the same grounded intelligence, emergency screening, and safety validation as in-app users (via `format_for_voice`, omitting URLs/markdown while always preserving `112`/`108`/`14416`).
3. **Telephone Memory, Privacy & OTP Ownership Verification**:
   - Never trusts Caller ID alone for PHI: unregistered callers receive general guidance, emergency triage, or facility location prompts only.
   - Phone ownership requires explicit OTP challenge (`phone_otp_challenges`) + PIN lockout (5 failed attempts -> 15 min lock).
   - Separate explicit consent controls for raw audio recording vs transcript retention (`consent_recording` vs `consent_transcript`). When transcript consent is `False`, caller utterances are stored as `[TRANSCRIPT_NOT_RETAINED_CONSENT_REQUIRED]`.
4. **InsuraMap Over Telephone**:
   - When a caller asks *"Find a hospital near me"*, InsuraCall **never assumes a mobile/feature phone shares GPS**. Instead, it asks in the caller's language for their village, city, or 6-digit Indian PIN code (`INSURAMAP_ASK_LOCATION`), and when given (or authorized on profile), routes through `insuramap.discover_healthcare_facilities(...)`.

---

## 2. Observed Local Pipeline & Integration Test Results

- **Local WebSocket 11-Language Benchmark (`run_medisync_benchmarks.py`):** `11/11` languages passed (`en, hi, mr, ta, te, kn, ml, gu, bn, pa, or`), mean turn latency **`39.37 ms`**, max **`48.35 ms`** (measures local WebSocket text/agent loop — explicitly excludes PSTN telecom latency).
- **End-to-End 1,064 Eval WS Turns (`run_1000_eval.py`):** `11/11` WS turns passed with verified URL-stripping (`https://` omitted from spoken output).
- **Security & Auth Regression Tests (`test_v11_audit_fixes.py`, `test_insuracall_v12.py`, `test_insuramap.py`):** Verify production webhook fail-closed rejection, replay nonce blocking, cross-account hijack protection, PIN lockout, redacted transcript persistence on `consent_transcript=False`, and location prompt on `"Find a hospital near me"`.

---

## 3. External Launch Requirements (Blocked Outside Sandbox Without Purchase)

To accept real inbound mobile/feature-phone calls in production:
1. Configure a verified Exotel / Twilio virtual DID (`INSURACALL_PHONE_NUMBER`, `TELEPHONY_PROVIDER=exotel`, `TELEPHONY_ACCOUNT_ID`, `TELEPHONY_API_KEY`, `TELEPHONY_API_SECRET`).
2. Expose public TLS endpoints (`PUBLIC_WEBHOOK_URL`, `PUBLIC_AUDIO_WEBSOCKET_URL`).
3. Configure streaming STT/TTS credentials (`SPEECH_PROVIDER=sarvam`, `SPEECH_API_KEY`).
4. Complete live test calls from feature/smartphones and verify carrier audio codecs & barge-in in live traffic.
