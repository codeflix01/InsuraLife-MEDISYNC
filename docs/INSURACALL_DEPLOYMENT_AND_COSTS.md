# InsuraCall AI — Exact Exotel AgentStream & Sarvam AI Activation Guide

## 1. Telephony Provider Protocol (Exotel AgentStream)

- **Inbound Call Webhook (`POST /api/insuracall/webhook/inbound`)**:
  - Verifies `X-Exotel-Signature` HMAC-SHA256 (`TELEPHONY_API_SECRET`, **fail-closed in `PRODUCTION`**), optional `X-Exotel-Timestamp` (±300s window), and deduplicates webhook nonces (`insuracall_webhook_nonces`).
  - Returns `stream_ws_url` containing a signed short-lived session token (`?ws_token=...`).
- **Bidirectional Audio Stream (`WS /api/insuracall/ws/{session_id}?ws_token=...`)**:
  - **Codec & Frame Rate**: 8 kHz mono G.711 mu-law (`audio/x-mulaw`) 20 ms chunks (`160 bytes` mu-law -> `320 bytes` PCM16 per frame) matching Exotel AgentStream `media` JSON frames (`event: "start" | "media" | "clear" | "stop"`).
  - **Outbound TTS Frames**: Synthesized TTS audio is downsampled and mu-law encoded (`pcm16_to_ulaw`, `wav_b64_to_exotel_mulaw_frames`) into 160-byte 20 ms Exotel `media` frames, while spoken instructions split strictly on sentence boundaries (`chunk_speech_for_tts`) so emergency `112`/`108` warnings are never truncated.
  - **Barge-In**: Active caller speech (`rms >= 350`) immediately transmits `{ "event": "clear", "streamSid": ... }` to interrupt outbound playback.

## 2. Exact Activation Steps (Exotel + Sarvam AI)

1. **Provision Exotel Account & DID**: Complete Indian business & TRAI telephony KYC on Exotel, purchase a virtual DID/toll-free number, and enable **AgentStream (Bidirectional WebSocket)**.
2. **Configure Exotel Call Flow**: Point incoming call flow `Passthru` / `Voicebot` applet at `https://<your-domain>/api/insuracall/webhook/inbound` and stream target to `wss://<your-domain>/api/insuracall/ws/{session_id}?ws_token=...`.
3. **Provision Sarvam AI Keys**: Create an API key on `dashboard.sarvam.ai` for **Saarika v2 STT** (`POST https://api.sarvam.ai/speech-to-text`) and **Bulbul v2 TTS** (`POST https://api.sarvam.ai/text-to-speech`, headers: `api-subscription-key`), supporting all 11 Indian languages (`hi-IN`, `mr-IN`, `en-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `gu-IN`, `bn-IN`, `pa-IN`, `od-IN`).
4. **Provision SMS OTP Gateway** (`SMS_API_URL`, `SMS_API_KEY`): Required in `PRODUCTION` before callers can complete `POST /api/insuracall/pin/send-otp` -> phone ownership verification (`phone_verified_via_otp=1`).
5. **Production Environment (`backend/.env` or `docker-compose.prod.yml`)**:
   ```env
   INSURALIFE_MODE=PRODUCTION
   TELEPHONY_PROVIDER=exotel
   INSURACALL_PHONE_NUMBER=+91XXXXXXXXXX
   TELEPHONY_ACCOUNT_ID=<exotel_sid>
   TELEPHONY_API_KEY=<exotel_key>
   TELEPHONY_API_SECRET=<exotel_hmac_secret>
   PUBLIC_WEBHOOK_URL=https://api.your-domain.in/api/insuracall/webhook/inbound
   PUBLIC_AUDIO_WEBSOCKET_URL=wss://api.your-domain.in/api/insuracall/ws
   SPEECH_PROVIDER=sarvam
   SPEECH_API_KEY=<sarvam_api_subscription_key>
   SMS_API_URL=https://api.your-sms-gateway.in/v1/send
   SMS_API_KEY=<sms_bearer_key>
   CALL_RECORDING_ENABLED=false
   ```
6. **Pre-Launch Live Verification**: Run a real mobile phone call to `INSURACALL_PHONE_NUMBER` over HTTPS/WSS (`POST /api/insuracall/probe` + end-to-end audio check) before switching public banners to live. Local `LOCAL_AUDIO_PIPELINE_TEST` sessions verify WebSocket/agent logic only and never count as live PSTN verification.
