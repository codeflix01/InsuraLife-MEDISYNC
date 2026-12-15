import React, { useEffect, useRef, useState } from 'react';
import {
  ChevronDown,
  LockKeyhole,
  Mic,
  MicOff,
  Phone,
  PhoneCall,
  PhoneOff,
  Send,
  ShieldAlert,
  Square,
  Trash2,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { request, stamp } from '../api';

const PRIMARY_LANGS = [
  { code: 'en', label: 'English', bcp47: 'en-IN' },
  { code: 'hi', label: 'हिन्दी (Hindi)', bcp47: 'hi-IN' },
  { code: 'mr', label: 'मराठी (Marathi)', bcp47: 'mr-IN' },
  { code: 'ta', label: 'தமிழ் (Tamil)', bcp47: 'ta-IN' },
];

const EXTRA_LANGS = [
  { code: 'te', label: 'తెలుగు (Telugu)', bcp47: 'te-IN' },
  { code: 'kn', label: 'ಕನ್ನಡ (Kannada)', bcp47: 'kn-IN' },
  { code: 'ml', label: 'മലയാളം (Malayalam)', bcp47: 'ml-IN' },
  { code: 'gu', label: 'ગુજરાતી (Gujarati)', bcp47: 'gu-IN' },
  { code: 'bn', label: 'বাংলা (Bengali)', bcp47: 'bn-IN' },
  { code: 'pa', label: 'ਪੰਜਾਬੀ (Punjabi)', bcp47: 'pa-IN' },
  { code: 'or', label: 'ଓଡ଼ିଆ (Odia)', bcp47: 'or-IN' },
];

const ALL_LANGS = [...PRIMARY_LANGS, ...EXTRA_LANGS];

const GREETINGS = {
  en: 'Hello. Tell me your health concern or question whenever you are ready.',
  hi: 'नमस्ते। अपनी स्वास्थ्य समस्या या सवाल बोलिए, मैं सुन रहा हूँ।',
  mr: 'नमस्कार. तुमची आरोग्य समस्या किंवा प्रश्न सांगा, मी ऐकत आहे.',
  ta: 'வணக்கம். உங்கள் உடல்நலக் கேள்வியைச் சொல்லுங்கள், நான் கேட்கிறேன்.',
  te: 'నమస్కారం. మీ ఆరోగ్య సమస్యను చెప్పండి, నేను వింటున్నాను.',
  kn: 'ನಮಸ್ಕಾರ. ನಿಮ್ಮ ಆರೋಗ್ಯ ಪ್ರಶ್ನೆಯನ್ನು ಹೇಳಿ, ನಾನು ಕೇಳುತ್ತಿದ್ದೇನೆ.',
  ml: 'നമസ്കാരം. നിങ്ങളുടെ ആരോഗ്യ ചോദ്യം പറയൂ, ഞാൻ കേൾക്കുന്നു.',
  gu: 'નમસ્તે. તમારો સ્વાસ્થ્ય પ્રશ્ન કહો, હું સાંભળી રહ્યો છું.',
  bn: 'নমস্কার। আপনার স্বাস্থ্য প্রশ্ন বলুন, আমি শুনছি।',
  pa: 'ਸਤ ਸ੍ਰੀ ਅਕਾਲ। ਆਪਣਾ ਸਿਹਤ ਸਵਾਲ ਦੱਸੋ, ਮੈਂ ਸੁਣ ਰਿਹਾ ਹਾਂ।',
  or: 'ନମସ୍କାର। ଆପଣଙ୍କ ସ୍ୱାସ୍ଥ୍ୟ ପ୍ରશ્ନ କୁହନ୍ତୁ, ମୁଁ ଶୁଣୁଛି।',
};

export default function InsuraCallView({ token, setNotice, setView, defaultLang = 'en' }) {
  const [status, setStatus] = useState(null);
  const [pinStatus, setPinStatus] = useState(null);
  const [sessions, setSessions] = useState([]);

  // Language & active online voice conversation state
  const [lang, setLang] = useState(ALL_LANGS.some((l) => l.code === defaultLang) ? defaultLang : 'en');
  const [showMoreLangs, setShowMoreLangs] = useState(false);
  const [callActive, setCallActive] = useState(false);
  const [callPhase, setCallPhase] = useState('idle'); // idle | listening | thinking | speaking
  const [handsFree, setHandsFree] = useState(true);
  const [muted, setMuted] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState('');
  const [typedTurn, setTypedTurn] = useState('');
  const [voiceNote, setVoiceNote] = useState('');
  const [convId, setConvId] = useState(null);
  const [dialogue, setDialogue] = useState([]);
  const [isOffline, setIsOffline] = useState(() => (typeof navigator !== 'undefined' ? !navigator.onLine : false));
  const [failedTurn, setFailedTurn] = useState(null);

  // Optional record-linking (Phone + OTP + PIN) collapsed by default
  const [showLinking, setShowLinking] = useState(false);
  const [phone, setPhone] = useState('');
  const [pin, setPin] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [otpNotice, setOtpNotice] = useState('');
  const [consentPhi, setConsentPhi] = useState(true);
  const [consentTranscript, setConsentTranscript] = useState(false);
  const [consentRec, setConsentRec] = useState(false);
  const [busy, setBusy] = useState(false);

  const recRef = useRef(null);
  const canvasRef = useRef(null);
  const audioCtxRef = useRef(null);
  const streamRef = useRef(null);
  const rafRef = useRef(null);
  const callActiveRef = useRef(false);
  const handsFreeRef = useRef(true);
  const mutedRef = useRef(false);
  const isSpeakingRef = useRef(false);
  const resumeTimerRef = useRef(null);
  const audioPlayerRef = useRef(null);

  useEffect(() => { callActiveRef.current = callActive; }, [callActive]);
  useEffect(() => { handsFreeRef.current = handsFree; }, [handsFree]);
  useEffect(() => { mutedRef.current = muted; }, [muted]);
  useEffect(() => {
    const onOff = () => {
      setIsOffline(true);
      setVoiceNote('Internet connection lost. Wait for signal or type once reconnected.');
    };
    const onOn = () => {
      setIsOffline(false);
      setVoiceNote((prev) => (prev?.includes('connection') ? 'Connection restored — ready to continue.' : prev));
    };
    window.addEventListener('offline', onOff);
    window.addEventListener('online', onOn);
    return () => {
      window.removeEventListener('offline', onOff);
      window.removeEventListener('online', onOn);
    };
  }, []);

  const loadAll = async () => {
    try {
      const [st, ps, ss] = await Promise.all([
        request('/api/insuracall/status', {}, token),
        request('/api/insuracall/pin/status', {}, token),
        request('/api/insuracall/sessions', {}, token),
      ]);
      setStatus(st);
      setPinStatus(ps);
      setSessions(ss.sessions || []);
    } catch {}
  };

  const stopWaveform = () => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
    try { streamRef.current?.getTracks().forEach((t) => t.stop()); } catch {}
    streamRef.current = null;
    try { audioCtxRef.current?.close(); } catch {}
    audioCtxRef.current = null;
  };

  useEffect(() => {
    loadAll();
    return () => {
      callActiveRef.current = false;
      isSpeakingRef.current = false;
      if (resumeTimerRef.current) clearTimeout(resumeTimerRef.current);
      try { recRef.current?.abort ? recRef.current.abort() : recRef.current?.stop(); } catch {}
      try { audioPlayerRef.current?.pause(); audioPlayerRef.current = null; } catch {}
      try { window.speechSynthesis?.cancel(); } catch {}
      stopWaveform();
    };
  }, [token]);

  const currentLangMeta = ALL_LANGS.find((l) => l.code === lang) || PRIMARY_LANGS[0];
  const speechRecAvailable = typeof window !== 'undefined' && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const isLivePstn = Boolean(status?.telephony_configured && status?.configured_phone_number);

  const startWaveform = async () => {
    if (!navigator.mediaDevices?.getUserMedia || !canvasRef.current) return;
    if (streamRef.current) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 64;
      src.connect(analyser);
      const dataArr = new Uint8Array(analyser.frequencyBinCount);
      const canvas = canvasRef.current;
      const c2d = canvas.getContext('2d');
      const draw = () => {
        if (!streamRef.current || !c2d) return;
        analyser.getByteFrequencyData(dataArr);
        c2d.clearRect(0, 0, canvas.width, canvas.height);
        const barW = Math.max(4, Math.floor(canvas.width / dataArr.length));
        for (let i = 0; i < dataArr.length; i++) {
          const val = dataArr[i] / 255.0;
          const h = Math.max(4, val * canvas.height);
          c2d.fillStyle = '#478F8E';
          c2d.fillRect(i * barW, (canvas.height - h) / 2, barW - 2, h);
        }
        rafRef.current = requestAnimationFrame(draw);
      };
      draw();
    } catch {
      // Microphone visualization unavailable; voice fallback works via text
    }
  };

  const stopListeningSilently = () => {
    try { recRef.current?.abort ? recRef.current.abort() : recRef.current?.stop(); } catch {}
    stopWaveform();
  };

  const stopSpeaking = () => {
    isSpeakingRef.current = false;
    if (resumeTimerRef.current) clearTimeout(resumeTimerRef.current);
    try { audioPlayerRef.current?.pause(); audioPlayerRef.current = null; } catch {}
    try { window.speechSynthesis?.cancel(); } catch {}
    if (callPhase === 'speaking') setCallPhase('idle');
  };

  const listenOnce = (targetLang = lang) => {
    if (!callActiveRef.current) return;
    if (isSpeakingRef.current) {
      stopSpeaking();
    }
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setCallPhase('idle');
      setVoiceNote('Live speech recognition is unavailable in this browser. You can type below anytime.');
      return;
    }
    stopListeningSilently();
    const meta = ALL_LANGS.find((l) => l.code === targetLang) || currentLangMeta;
    const rec = new SpeechRec();
    rec.lang = meta.bcp47;
    rec.continuous = false;
    rec.interimResults = true;
    rec.onstart = () => {
      if (isSpeakingRef.current) {
        stopListeningSilently();
        return;
      }
      setCallPhase('listening');
      setVoiceNote('');
      startWaveform();
    };
    rec.onresult = (e) => {
      let full = '';
      let isFinal = false;
      for (let i = 0; i < e.results.length; i++) {
        full += e.results[i][0].transcript + ' ';
        if (e.results[i].isFinal) isFinal = true;
      }
      const clean = full.trim();
      setLiveTranscript(clean);
      if (isFinal && clean) {
        try { rec.stop(); } catch {}
        handleUserUtterance(clean, targetLang);
      }
    };
    rec.onerror = (e) => {
      stopWaveform();
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        setVoiceNote('Microphone access was blocked. Allow mic permission or type your question below.');
        setCallPhase('idle');
      } else if (e.error === 'no-speech' && callActiveRef.current && handsFreeRef.current) {
        setCallPhase('idle');
        setVoiceNote('No speech detected. Tap "Speak" or type below.');
      } else {
        setCallPhase('idle');
      }
    };
    rec.onend = () => {
      stopWaveform();
      setCallPhase((prev) => (prev === 'listening' ? 'idle' : prev));
    };
    recRef.current = rec;
    try {
      rec.start();
    } catch {
      setCallPhase('idle');
    }
  };

  const speakReply = async (text, replyLang, resumeListening = true) => {
    // Prevent microphone from capturing the assistant's own spoken audio
    stopListeningSilently();
    if (resumeTimerRef.current) clearTimeout(resumeTimerRef.current);
    try { audioPlayerRef.current?.pause(); audioPlayerRef.current = null; } catch {}
    if (mutedRef.current || !text) {
      isSpeakingRef.current = false;
      if (resumeListening && callActiveRef.current && handsFreeRef.current && speechRecAvailable) {
        resumeTimerRef.current = setTimeout(() => listenOnce(replyLang || lang), 260);
      } else {
        setCallPhase('idle');
      }
      return;
    }

    const finishPlayback = () => {
      isSpeakingRef.current = false;
      if (resumeListening && callActiveRef.current && handsFreeRef.current && speechRecAvailable) {
        resumeTimerRef.current = setTimeout(() => listenOnce(replyLang || lang), 280);
      } else {
        setCallPhase('idle');
      }
    };

    // Try Sarvam AI neural Indian voice first when online, seamlessly falling back to browser SpeechSynthesis
    if (navigator.onLine) {
      try {
        isSpeakingRef.current = true;
        setCallPhase('speaking');
        const ttsRes = await request(
          '/api/insuracall/tts',
          { method: 'POST', body: JSON.stringify({ text: text.slice(0, 600), language: replyLang || lang, voice_gender: 'female' }) },
          token
        );
        if (ttsRes?.available && ttsRes.audio_b64 && callActiveRef.current && !mutedRef.current) {
          const aud = new Audio(`data:${ttsRes.content_type || 'audio/wav'};base64,${ttsRes.audio_b64}`);
          audioPlayerRef.current = aud;
          aud.onended = finishPlayback;
          aud.onerror = finishPlayback;
          await aud.play();
          return;
        }
      } catch {}
    }

    if (!window.speechSynthesis) {
      finishPlayback();
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const meta = ALL_LANGS.find((l) => l.code === (replyLang || lang)) || currentLangMeta;
      const u = new SpeechSynthesisUtterance(text);
      u.lang = meta.bcp47;
      const voices = window.speechSynthesis.getVoices?.() || [];
      const exact =
        voices.find((v) => v.lang?.toLowerCase().startsWith(meta.bcp47.toLowerCase())) ||
        voices.find((v) => v.lang?.toLowerCase().startsWith(meta.code));
      if (exact) u.voice = exact;
      u.onstart = () => {
        isSpeakingRef.current = true;
        stopListeningSilently();
        setCallPhase('speaking');
      };
      u.onend = finishPlayback;
      u.onerror = () => {
        isSpeakingRef.current = false;
        setCallPhase('idle');
      };
      isSpeakingRef.current = true;
      setCallPhase('speaking');
      window.speechSynthesis.speak(u);
    } catch {
      isSpeakingRef.current = false;
      setCallPhase('idle');
    }
  };

  const handleUserUtterance = async (text, selectedLang = lang) => {
    const clean = (text || '').trim();
    if (!clean) return;
    stopSpeaking();
    stopListeningSilently();
    setFailedTurn(null);
    setLiveTranscript('');
    setTypedTurn('');
    setDialogue((prev) => [...prev, { speaker: 'user', text: clean, lang: selectedLang }]);
    setCallPhase('thinking');
    const ctrl = new AbortController();
    const tmo = setTimeout(() => ctrl.abort(), 20000);
    try {
      const out = await request(
        '/api/chat',
        {
          method: 'POST',
          signal: ctrl.signal,
          body: JSON.stringify({
            question: clean,
            language: selectedLang,
            conversation_id: convId,
            voice_mode: true,
          }),
        },
        token
      );
      if (out.conversation_id) setConvId(out.conversation_id);
      setDialogue((prev) => [
        ...prev,
        {
          speaker: 'assistant',
          text: out.answer,
          lang: out.language || selectedLang,
          emergency: Boolean(out.emergency_alert),
          nav: out.navigation_action || null,
        },
      ]);
      speakReply(out.answer, out.language || selectedLang, true);
    } catch (e) {
      setFailedTurn({ text: clean, lang: selectedLang });
      setVoiceNote(
        isOffline
          ? 'You appear to be offline. Reconnect and tap Retry to continue.'
          : e?.name === 'AbortError'
          ? 'Response timed out over a slow network. Tap Retry below.'
          : e.message || 'Voice turn failed. Tap Retry or try again.'
      );
      setCallPhase('idle');
    } finally {
      clearTimeout(tmo);
    }
  };

  const switchActiveLang = (nextLang) => {
    setLang(nextLang);
    if (callActiveRef.current) {
      stopSpeaking();
      stopListeningSilently();
      if (speechRecAvailable) {
        resumeTimerRef.current = setTimeout(() => listenOnce(nextLang), 180);
      }
    }
  };

  const startVoiceCall = () => {
    const greeting = GREETINGS[lang] || GREETINGS.en;
    setCallActive(true);
    callActiveRef.current = true;
    setVoiceNote('');
    setDialogue([{ speaker: 'assistant', text: greeting, lang }]);
    if (!speechRecAvailable) {
      setVoiceNote('Browser voice input is limited here — spoken audio & text replies are ready below.');
    }
    speakReply(greeting, lang, speechRecAvailable);
  };

  const endVoiceCall = () => {
    callActiveRef.current = false;
    setCallActive(false);
    setCallPhase('idle');
    try { recRef.current?.stop(); } catch {}
    try { window.speechSynthesis?.cancel(); } catch {}
    stopWaveform();
  };

  const sendPhoneOtp = async () => {
    if (!phone.trim()) return;
    setBusy(true);
    try {
      const res = await request('/api/insuracall/pin/send-otp', { method: 'POST', body: JSON.stringify({ phone }) }, token);
      setOtpNotice(
        res.otp_sent
          ? `Verification code sent to ${res.masked_phone}.`
          : `SMS delivery requires provider setup (${res.delivery_status})${res.dev_test_otp ? ` — Test code: ${res.dev_test_otp}` : ''}`
      );
    } catch (err) {
      setOtpNotice(err.message || 'Could not send verification code.');
    } finally {
      setBusy(false);
    }
  };

  const savePin = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await request(
        '/api/insuracall/pin',
        {
          method: 'POST',
          body: JSON.stringify({
            phone,
            pin,
            otp_code: otpCode,
            consent_telephone_phi: consentPhi,
            consent_transcript: consentTranscript,
            consent_recording: consentRec,
          }),
        },
        token
      );
      setNotice(res.notice);
      setPin('');
      setOtpCode('');
      setOtpNotice('');
      await loadAll();
    } catch (err) {
      setNotice(err.message || 'Could not save telephone link.');
    } finally {
      setBusy(false);
    }
  };

  const deleteSession = async (id) => {
    await request(`/api/insuracall/sessions/${id}`, { method: 'DELETE' }, token);
    await loadAll();
    setNotice('Call entry deleted.');
  };

  return (
    <div className="stack-lg">
      <div className="insuracall-card">
        <h2 style={{ fontSize: 28, color: '#246563', marginBottom: 6 }}>InsuraCall AI</h2>
        <p className="muted" style={{ fontSize: 15, marginBottom: 4 }}>Healthcare is one call away.</p>

        <div className={'insuracall-orb ' + (callActive ? 'live' : '')}>
          <PhoneCall size={34} />
        </div>

        {!callActive ? (
          <>
            <p style={{ fontSize: 17, fontWeight: 700, marginBottom: 14 }}>Choose your language and start talking.</p>

            <div className="lang-pill-group" role="radiogroup" aria-label="Choose speaking language">
              {PRIMARY_LANGS.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  className={'lang-pill-btn ' + (lang === l.code ? 'active' : '')}
                  onClick={() => setLang(l.code)}
                >
                  {l.label.split(' ')[0]}
                </button>
              ))}
              <button
                type="button"
                className={'lang-pill-btn ' + (EXTRA_LANGS.some((x) => x.code === lang) ? 'active' : '')}
                onClick={() => setShowMoreLangs((s) => !s)}
              >
                + More
              </button>
            </div>

            {showMoreLangs && (
              <div style={{ marginBottom: 14 }}>
                <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Additional Indian languages">
                  {ALL_LANGS.map((l) => (
                    <option key={l.code} value={l.code}>{l.label}</option>
                  ))}
                </select>
              </div>
            )}

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {isLivePstn && (
                <a
                  href={`tel:${status.configured_phone_number}`}
                  className="insuracall-primary-btn"
                  style={{ background: '#F6A17C', color: '#1E282C', textDecoration: 'none' }}
                >
                  <Phone size={18} /> Call Helpline ({status.configured_phone_number})
                </a>
              )}

              <button type="button" className="insuracall-primary-btn" onClick={startVoiceCall}>
                <Mic size={18} /> Start voice conversation
              </button>
            </div>

            <p className="small muted" style={{ marginTop: 12, marginBottom: 0 }}>
              {isLivePstn
                ? 'Tap Call Helpline for an ordinary phone call, or use the online voice assistant anytime.'
                : 'Online voice assistant (requires internet). Direct phone dialing awaits carrier activation.'}
            </p>
          </>
        ) : (
          <div className="stack-lg" style={{ gap: 14, textAlign: 'left', marginTop: 8 }}>
            <div className="lang-pill-group" role="radiogroup" aria-label="Switch active call language" style={{ marginBottom: 4 }}>
              {PRIMARY_LANGS.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  className={'lang-pill-btn ' + (lang === l.code ? 'active' : '')}
                  onClick={() => switchActiveLang(l.code)}
                >
                  {l.label.split(' ')[0]}
                </button>
              ))}
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <span className={'badge ' + (callPhase === 'listening' ? 'good' : callPhase === 'thinking' ? 'warn' : 'info')}>
                {callPhase === 'listening'
                  ? `Listening (${currentLangMeta.label})…`
                  : callPhase === 'thinking'
                  ? 'Thinking…'
                  : callPhase === 'speaking'
                  ? 'Speaking…'
                  : 'Ready — tap Speak or type below'}
              </span>
              <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                <button type="button" className="btn secondary" style={{ padding: '7px 11px' }} onClick={() => setMuted((m) => !m)}>
                  {muted ? <VolumeX size={14} /> : <Volume2 size={14} />} {muted ? 'Unmute' : 'Mute'}
                </button>
                {callPhase === 'speaking' && (
                  <button
                    type="button"
                    className="btn secondary"
                    style={{ padding: '7px 11px' }}
                    onClick={() => {
                      stopSpeaking();
                      if (speechRecAvailable) listenOnce(lang);
                    }}
                  >
                    <Square size={14} /> Interrupt
                  </button>
                )}
                {callPhase !== 'listening' && speechRecAvailable && (
                  <button
                    type="button"
                    className="btn"
                    style={{ padding: '7px 12px' }}
                    onClick={() => {
                      stopSpeaking();
                      listenOnce(lang);
                    }}
                  >
                    <Mic size={14} /> Speak
                  </button>
                )}
                {callPhase === 'listening' && (
                  <button type="button" className="btn secondary" style={{ padding: '7px 12px' }} onClick={() => { try { recRef.current?.stop(); } catch {} }}>
                    <MicOff size={14} /> Stop Mic
                  </button>
                )}
                <button type="button" className="btn" style={{ background: '#B91C1C', borderColor: '#B91C1C', padding: '7px 12px' }} onClick={endVoiceCall}>
                  <PhoneOff size={14} /> End Call
                </button>
              </div>
            </div>

            <canvas
              ref={canvasRef}
              width={540}
              height={42}
              style={{ width: '100%', height: 42, background: '#F4F9F9', borderRadius: 10, border: '1px solid #E3ECEE' }}
            />

            {liveTranscript && (
              <div className="subbox" style={{ background: '#F0F8F7' }}>
                <b>Listening:</b> {liveTranscript}
              </div>
            )}

            {voiceNote && (
              <div className="subbox" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <span className="small muted">{voiceNote}</span>
                {failedTurn && (
                  <button
                    type="button"
                    className="btn secondary"
                    style={{ padding: '4px 10px', fontSize: 12 }}
                    onClick={() => handleUserUtterance(failedTurn.text, failedTurn.lang)}
                  >
                    Retry
                  </button>
                )}
              </div>
            )}

            <div className="doclist" style={{ maxHeight: 260, overflowY: 'auto' }}>
              {dialogue.map((d, i) => (
                <div key={i} className={d.emergency ? 'notice error-box' : 'subbox'} style={{ textAlign: 'left' }}>
                  <div>
                    <b>{d.speaker === 'user' ? 'You' : 'MEDISYNC AI'}:</b> {d.text}
                  </div>
                  {d.nav?.target_view && setView && (
                    <button
                      type="button"
                      className="btn secondary"
                      style={{ marginTop: 8, padding: '5px 10px', fontSize: 12 }}
                      onClick={() => setView(d.nav.target_view)}
                    >
                      {d.nav.label || `Open ${d.nav.target_view}`}
                    </button>
                  )}
                </div>
              ))}
            </div>

            <form
              style={{ display: 'flex', gap: 8 }}
              onSubmit={(e) => {
                e.preventDefault();
                handleUserUtterance(typedTurn, lang);
              }}
            >
              <input
                value={typedTurn}
                onChange={(e) => setTypedTurn(e.target.value)}
                placeholder="Or type your question here…"
                disabled={callPhase === 'thinking'}
              />
              <button type="submit" className="btn" disabled={callPhase === 'thinking' || !typedTurn.trim()}>
                <Send size={15} /> Send
              </button>
            </form>

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, cursor: 'pointer' }}>
              <input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} style={{ width: 'auto' }} />
              <span>Keep listening automatically for follow-up questions</span>
            </label>
          </div>
        )}

        <hr style={{ border: 0, borderTop: '1px solid #E6EEF0', margin: '22px 0 14px' }} />

        <div style={{ textAlign: 'left' }}>
          <button
            type="button"
            className="textbtn"
            style={{ width: '100%', display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 6, padding: '6px 0', fontSize: 13.5 }}
            aria-expanded={showLinking}
            onClick={() => setShowLinking((s) => !s)}
          >
            <LockKeyhole size={14} /> Optional: Link personal medical records {pinStatus?.linked ? `(${pinStatus.masked_phone})` : ''}
            <ChevronDown size={14} style={{ transform: showLinking ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
          </button>

          {showLinking && (
            <div className="stack-lg" style={{ marginTop: 14, gap: 14 }}>
              <form className="subbox" style={{ background: '#F8FBFC' }} onSubmit={savePin}>
                <p className="small muted" style={{ marginBottom: 10 }}>
                  Optional: link your mobile number and create a 4–6 digit PIN if you ever want to unlock personal Health Passport or lab summaries on a regular phone call. General health questions work without linking.
                </p>
                <div className="inline-form">
                  <div>
                    <label style={{ marginTop: 0 }}>Mobile Number</label>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98XXXXXXXX" required />
                      <button type="button" className="btn secondary" onClick={sendPhoneOtp} disabled={busy || !phone.trim()}>Send OTP</button>
                    </div>
                  </div>
                  <div>
                    <label style={{ marginTop: 0 }}>OTP Code</label>
                    <input value={otpCode} onChange={(e) => setOtpCode(e.target.value)} placeholder="6-digit OTP" maxLength={8} />
                  </div>
                  <div>
                    <label style={{ marginTop: 0 }}>4–6 Digit Call PIN</label>
                    <input type="password" pattern="\d{4,6}" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value)} placeholder="4–6 digits" required />
                  </div>
                </div>
                {otpNotice && <p className="small muted" style={{ marginBottom: 8 }}>{otpNotice}</p>}
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', marginTop: 6 }}>
                  <input type="checkbox" checked={consentPhi} onChange={(e) => setConsentPhi(e.target.checked)} style={{ width: 'auto' }} />
                  <span>Allow sharing personal medical summaries after PIN check</span>
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', marginTop: 6 }}>
                  <input type="checkbox" checked={consentTranscript} onChange={(e) => setConsentTranscript(e.target.checked)} style={{ width: 'auto' }} />
                  <span>Save text summaries of my calls in account history</span>
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', marginTop: 6 }}>
                  <input type="checkbox" checked={consentRec} onChange={(e) => setConsentRec(e.target.checked)} style={{ width: 'auto' }} />
                  <span>Allow audio recording retention (off by default)</span>
                </label>
                <button type="submit" className="btn" style={{ marginTop: 12 }} disabled={busy}>Save Phone &amp; PIN Settings</button>
              </form>

              {sessions.length > 0 && (
                <div>
                  <b className="small">Saved Phone Call History ({sessions.length})</b>
                  <div className="doclist" style={{ marginTop: 8 }}>
                    {sessions.map((s) => (
                      <div key={s.id} className="docrow">
                        <div className="docicon"><PhoneCall size={15} /></div>
                        <div>
                          <b>{s.language.toUpperCase()} Call · {s.status}</b>
                          <span>{stamp(s.started_at)} · {s.summary || `${(s.turns || []).length} turn(s)`}</span>
                        </div>
                        <button type="button" className="icon-del" onClick={() => deleteSession(s.id)} title="Delete call"><Trash2 size={14} /></button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <button
          type="button"
          className="sos-banner-btn"
          style={{ marginTop: 16, justifyContent: 'center', gap: 8 }}
          onClick={() => (setView ? setView('emergency') : (window.location.href = 'tel:112'))}
        >
          <ShieldAlert size={16} /> Emergency SOS — 112
        </button>
      </div>
    </div>
  );
}
