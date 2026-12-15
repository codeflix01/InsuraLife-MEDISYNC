# InsuraLife MEDISYNC V1.3 — Multilingual Voice & Text Accuracy Report

**Evaluation Date (UTC):** `2026-12-15T13:09:06.860107+00:00`  
**Supported Language Codes (11):** `en`, `hi`, `mr`, `ta`, `te`, `kn`, `ml`, `gu`, `bn`, `pa`, `or`

---

## 1. End-to-End 11-Language Capability Matrix

| Code | Language | Script Detection | Chat & Symptom Guidance | InsuraCall Local WS Turn | Voice Pacing (`format_for_voice`) | Medical Report Explainer (Summary + Imaging Note) | Live Cloud STT/TTS (Sarvam) |
|---|---|---|---|---|---|---|---|
| `en` | English | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `hi` | Hindi (`हिन्दी`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `mr` | Marathi (`मराठी`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `ta` | Tamil (`தமிழ்`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `te` | Telugu (`తెలుగు`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `kn` | Kannada (`ಕನ್ನಡ`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `ml` | Malayalam (`മലയാളം`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `gu` | Gujarati (`ગુજરાતી`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `bn` | Bengali (`বাংলা`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `pa` | Punjabi (`ਪੰਜਾਬੀ`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |
| `or` | Odia (`ଓଡ଼ିଆ`) | Verified | Verified | Verified | Verified | Verified | Requires external `SPEECH_API_KEY` |

---

## 2. Observed Benchmark Results

1. **165-Case Multilingual Suite (`run_1000_eval.py`, Category 4):**
   - **165/165 passed (100.0%)**, P50 `0.097 ms`, P95 `28.689 ms`.
   - Covers Unicode script detection, Marathi Devanagari disambiguation, native-script clinical guidance synthesis (`NATIVE_DOMAIN_GUIDANCE`), `voice_mode` URL stripping across both general medical and government-scheme paths, `detect_call_language`, and 11-language `explain_medical_report` summaries.
2. **InsuraCall 11-Language Local WebSocket Test (`run_medisync_benchmarks.py` & `run_1000_eval.py`):**
   - **11/11 languages passed** (`en, hi, mr, ta, te, kn, ml, gu, bn, pa, or`).
   - Mean turn latency: **`39.37 ms`** (`max: 48.35 ms`).
3. **Code-Mixed Hinglish & Marathish Query Expansion (`run_1000_eval.py`, Category 2):**
   - **140/140 passed (100.0%)** (`piliya`, `sugar`, `khoon ki kami`, `dengu`, `saans phoolna`, `gurda`, `jigar`, `garbhavati`, `tika`, `khujli`, `daant`).
4. **Voice-Navigation Intent & Transcript WER Pairs (`run_medisync_benchmarks.py`):**
   - Navigation intent routing: **8/8 (100.0%)**.
   - Sample transcript reference vs hypothesis WER: `hi` = `0.0`, `mr` = `0.1667` (measures documented reference/hypothesis string pairs; **not** live noisy cellular microphone audio).

---

## 3. Honest Speech Engine Limitations

- In-app browser speech recognition (`Web Speech API`) depends on the user's browser engine and active internet access.
- Telephone PSTN bidirectional streaming speech recognition/synthesis (`Sarvam AI` / `Exotel AgentStream`) is implemented programmatically in `backend/insuracall.py` and `backend/insuracall_routes.py`, and remains honestly gated behind external API credentials (`SPEECH_API_KEY`, `TELEPHONY_*`).
