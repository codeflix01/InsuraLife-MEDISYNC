import React, { useEffect, useRef, useState } from 'react';
import { Room, RoomEvent, Track } from 'livekit-client';
import { LiveKitRoom, RoomAudioRenderer } from '@livekit/components-react';
import {
  ChevronDown,
  LockKeyhole,
  MessageSquare,
  Mic,
  MicOff,
  Phone,
  PhoneCall,
  PhoneOff,
  Send,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { apiUrl, request, stamp } from '../api';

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

function formatDuration(totalSec) {
  const mins = String(Math.floor(totalSec / 60)).padStart(2, '0');
  const secs = String(totalSec % 60).padStart(2, '0');
  return `${mins}:${secs}`;
}

export default function InsuraCallView({ token, setNotice, setView, defaultLang = 'en' }) {
  const [status, setStatus] = useState(null);
  const [pinStatus, setPinStatus] = useState(null);
  const [sessions, setSessions] = useState([]);

  // Active call state: LiveKit WebRTC primary, Browser Speech + Sarvam TTS fallback
  const [lang, setLang] = useState(ALL_LANGS.some((l) => l.code === defaultLang) ? defaultLang : 'en');
  const [showMoreLangs, setShowMoreLangs] = useState(false);
  const [callActive, setCallActive] = useState(false);
  const [callMode, setCallMode] = useState('idle'); // idle | livekit | browser_fallback
  const [callPhase, setCallPhase] = useState('idle'); // idle | connecting | listening | thinking | speaking
  const [muted, setMuted] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [lkSession, setLkSession] = useState(null);
  const [lkRoom, setLkRoom] = useState(null);
  const [showTextPanel, setShowTextPanel] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState('');
  const [typedTurn, setTypedTurn] = useState('');
  const [voiceNote, setVoiceNote] = useState('');
  const [convId, setConvId] = useState(null);
  const [dialogue, setDialogue] = useState([]);
  const [voiceMetrics, setVoiceMetrics] = useState(null);
  const [isOffline, setIsOffline] = useState(() => (typeof navigator !== 'undefined' ? !navigator.onLine : false));
  const [failedTurn, setFailedTurn] = useState(null);

  // Optional record-linking (Phone + OTP + PIN) collapsed outside active call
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
  const ownsWaveformTracksRef = useRef(false);
  const rafRef = useRef(null);
  const callActiveRef = useRef(false);
  const callPhaseRef = useRef('idle');
  const lkConnectedRef = useRef(false);
  const mutedRef = useRef(false);
  const isSpeakingRef = useRef(false);
  const resumeTimerRef = useRef(null);
  const audioPlayerRef = useRef(null);
  const lkSessionRef = useRef(null);
  const lkRoomRef = useRef(null);
  const startingCallRef = useRef(false);

  useEffect(() => { callActiveRef.current = callActive; }, [callActive]);
  useEffect(() => { callPhaseRef.current = callPhase; }, [callPhase]);
  useEffect(() => { mutedRef.current = muted; }, [muted]);
  useEffect(() => { lkSessionRef.current = lkSession; }, [lkSession]);
  useEffect(() => { lkRoomRef.current = lkRoom; }, [lkRoom]);

  // Call duration timer
  useEffect(() => {
    if (!callActive) {
      setElapsedSec(0);
      return undefined;
    }
    const id = setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [callActive]);

  useEffect(() => {
    const onOff = () => {
      setIsOffline(true);
      setVoiceNote('Internet connection lost. Waiting to reconnect...');
    };
    const onOn = () => {
      setIsOffline(false);
      setVoiceNote((prev) => (prev?.includes('connection') ? 'Connection restored.' : prev));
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
      const st = await request('/api/insuracall/status', {}, token);
      setStatus(st);
      if (token) {
        const [ps, ss] = await Promise.all([
          request('/api/insuracall/pin/status', {}, token),
          request('/api/insuracall/sessions', {}, token),
        ]);
        setPinStatus(ps);
        setSessions(ss.sessions || []);
      }
    } catch {}
  };

  const stopWaveform = () => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
    if (ownsWaveformTracksRef.current) {
      try { streamRef.current?.getTracks().forEach((t) => t.stop()); } catch {}
    }
    ownsWaveformTracksRef.current = false;
    streamRef.current = null;
    try { audioCtxRef.current?.close(); } catch {}
    audioCtxRef.current = null;
  };

  const drawWaveformFromStream = (mediaStream, ownTracks = false) => {
    if (!mediaStream || !canvasRef.current) return;
    stopWaveform();
    try {
      ownsWaveformTracksRef.current = ownTracks;
      streamRef.current = mediaStream;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      if (ctx.state === 'suspended') {
        ctx.resume().catch(() => {});
      }
      audioCtxRef.current = ctx;
      const src = ctx.createMediaStreamSource(mediaStream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 64;
      src.connect(analyser);
      const dataArr = new Uint8Array(analyser.frequencyBinCount);
      const canvas = canvasRef.current;
      const c2d = canvas.getContext('2d');
      const draw = () => {
        if (!c2d || !callActiveRef.current) return;
        analyser.getByteFrequencyData(dataArr);
        c2d.clearRect(0, 0, canvas.width, canvas.height);
        const bars = 28;
        const step = canvas.width / bars;
        for (let i = 0; i < bars; i++) {
          const val = (dataArr[i % dataArr.length] || 0) / 255.0;
          const phase = callPhaseRef.current;
          const h = Math.max(4, (mutedRef.current && phase !== 'speaking' ? 0.08 : val) * (canvas.height - 6));
          c2d.fillStyle = phase === 'speaking' ? '#246563' : '#478F8E';
          c2d.fillRect(i * step + 2, (canvas.height - h) / 2, Math.max(3, step - 5), h);
        }
        rafRef.current = requestAnimationFrame(draw);
      };
      draw();
    } catch {}
  };

  const startMicWaveform = async (roomOverride = null) => {
    if (streamRef.current) return;
    const activeRoom = roomOverride || lkRoomRef.current;
    try {
      const micPub = activeRoom?.localParticipant?.getTrackPublication?.(Track.Source.Microphone);
      const liveTrack = micPub?.track?.mediaStreamTrack;
      if (liveTrack) {
        drawWaveformFromStream(new MediaStream([liveTrack]), false);
        return;
      }
    } catch {}
    if (callMode === 'livekit' || !navigator.mediaDevices?.getUserMedia) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      drawWaveformFromStream(stream, true);
    } catch {}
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

  const releaseLiveKitMicTracks = (room) => {
    if (!room) return;
    try {
      room.localParticipant?.setMicrophoneEnabled?.(false);
    } catch {}
    try {
      room.localParticipant?.audioTrackPublications?.forEach((pub) => {
        try { pub.track?.stop?.(); } catch {}
        try { pub.track?.mediaStreamTrack?.stop?.(); } catch {}
      });
    } catch {}
  };

  const cleanupLiveKit = async () => {
    const sess = lkSessionRef.current;
    const room = lkRoomRef.current;
    lkSessionRef.current = null;
    lkRoomRef.current = null;
    if (room) {
      releaseLiveKitMicTracks(room);
      try { await room.disconnect(); } catch {}
    }
    setLkRoom(null);
    if (sess?.session_id) {
      try {
        await request(
          `/api/insuracall/livekit/session/${sess.session_id}/end`,
          {
            method: 'POST',
            headers: sess.control_token ? { 'X-Call-Control-Token': sess.control_token } : {},
          },
          token
        );
      } catch {}
    }
    setLkSession(null);
  };

  useEffect(() => {
    loadAll();
    const onPageHide = () => {
      const sess = lkSessionRef.current;
      const room = lkRoomRef.current;
      if (room) {
        releaseLiveKitMicTracks(room);
        try { room.disconnect(); } catch {}
      }
      if (sess?.session_id) {
        const hdrs = {};
        if (token) hdrs.Authorization = `Bearer ${token}`;
        if (sess.control_token) hdrs['X-Call-Control-Token'] = sess.control_token;
        try {
          fetch(apiUrl(`/api/insuracall/livekit/session/${sess.session_id}/end`), {
            method: 'POST',
            headers: hdrs,
            keepalive: true,
          });
        } catch {}
      }
    };
    const onVisibility = () => {
      if (document.visibilityState === 'visible' && callActiveRef.current && lkRoomRef.current) {
        const st = lkRoomRef.current.state;
        if (st === 'reconnecting') {
          setCallPhase('connecting');
          setVoiceNote('Resuming voice connection after screen unlock...');
        } else if (st === 'connected') {
          setCallPhase((prev) => (prev === 'connecting' ? 'listening' : prev));
          setVoiceNote('');
          startMicWaveform();
        }
      }
    };
    window.addEventListener('pagehide', onPageHide);
    window.addEventListener('beforeunload', onPageHide);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      window.removeEventListener('pagehide', onPageHide);
      window.removeEventListener('beforeunload', onPageHide);
      document.removeEventListener('visibilitychange', onVisibility);
      callActiveRef.current = false;
      isSpeakingRef.current = false;
      if (resumeTimerRef.current) clearTimeout(resumeTimerRef.current);
      try { recRef.current?.abort ? recRef.current.abort() : recRef.current?.stop(); } catch {}
      try { audioPlayerRef.current?.pause(); audioPlayerRef.current = null; } catch {}
      try { window.speechSynthesis?.cancel(); } catch {}
      stopWaveform();
      onPageHide();
    };
  }, [token]);

  const currentLangMeta = ALL_LANGS.find((l) => l.code === lang) || PRIMARY_LANGS[0];
  const speechRecAvailable = typeof window !== 'undefined' && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const isLivePstn = Boolean(status?.telephony_configured && status?.configured_phone_number);

  const speakBrowserFallback = async (text, replyLang, resumeListening = true) => {
    stopListeningSilently();
    if (resumeTimerRef.current) clearTimeout(resumeTimerRef.current);
    try { audioPlayerRef.current?.pause(); audioPlayerRef.current = null; } catch {}
    if (mutedRef.current || !text) {
      isSpeakingRef.current = false;
      if (resumeListening && callActiveRef.current && speechRecAvailable) {
        resumeTimerRef.current = setTimeout(() => listenOnceFallback(replyLang || lang), 260);
      } else {
        setCallPhase('idle');
      }
      return;
    }

    const finishPlayback = () => {
      isSpeakingRef.current = false;
      if (resumeListening && callActiveRef.current && speechRecAvailable) {
        resumeTimerRef.current = setTimeout(() => listenOnceFallback(replyLang || lang), 280);
      } else {
        setCallPhase('idle');
      }
    };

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
      u.onerror = finishPlayback;
      isSpeakingRef.current = true;
      setCallPhase('speaking');
      window.speechSynthesis.speak(u);
    } catch {
      finishPlayback();
    }
  };

  const listenOnceFallback = (targetLang = lang) => {
    if (!callActiveRef.current || mutedRef.current) return;
    if (isSpeakingRef.current) stopSpeaking();
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setCallPhase('idle');
      setShowTextPanel(true);
      setVoiceNote('Live speech recognition is unavailable here. Use text chat below.');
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
      startMicWaveform();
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
        handleFallbackUtterance(clean, targetLang);
      }
    };
    rec.onerror = (e) => {
      stopWaveform();
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        setShowTextPanel(true);
        setVoiceNote('Microphone access denied. Allow mic permission or type below.');
      } else if (e.error === 'no-speech' && callActiveRef.current) {
        setVoiceNote('No speech detected. Speak clearly or use text.');
      }
      setCallPhase('idle');
    };
    rec.onend = () => {
      stopWaveform();
      setCallPhase((prev) => (prev === 'listening' ? 'idle' : prev));
    };
    recRef.current = rec;
    try { rec.start(); } catch { setCallPhase('idle'); }
  };

  const handleFallbackUtterance = async (text, selectedLang = lang) => {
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
        },
      ]);
      speakBrowserFallback(out.answer, out.language || selectedLang, true);
    } catch (e) {
      setFailedTurn({ text: clean, lang: selectedLang });
      setShowTextPanel(true);
      setVoiceNote(e.message || 'Voice turn failed. Tap Retry.');
      setCallPhase('idle');
    } finally {
      clearTimeout(tmo);
    }
  };

  const startBrowserFallbackCall = (note = '') => {
    const greeting = GREETINGS[lang] || GREETINGS.en;
    setCallMode('browser_fallback');
    setCallActive(true);
    callActiveRef.current = true;
    setVoiceNote(note);
    setDialogue([{ speaker: 'assistant', text: greeting, lang }]);
    if (!speechRecAvailable) setShowTextPanel(true);
    speakBrowserFallback(greeting, lang, speechRecAvailable);
  };

  const attachLiveKitRoomHandlers = (room) => {
    lkConnectedRef.current = false;
    room.on(RoomEvent.Connected, () => {
      lkConnectedRef.current = true;
      setCallPhase('listening');
      room.startAudio?.().catch(() => {});
      startMicWaveform(room);
    });
    room.on(RoomEvent.LocalTrackPublished, (pub) => {
      if (pub?.source === Track.Source.Microphone) {
        startMicWaveform(room);
      }
    });
    room.on(RoomEvent.Reconnecting, () => {
      setCallPhase('connecting');
      setVoiceNote('Reconnecting voice call...');
    });
    room.on(RoomEvent.Reconnected, () => {
      setCallPhase('listening');
      setVoiceNote('');
    });
    room.on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind === Track.Kind.Audio && track.mediaStreamTrack) {
        try {
          room.startAudio?.().catch(() => {});
          const remoteStream = new MediaStream([track.mediaStreamTrack]);
          drawWaveformFromStream(remoteStream, false);
        } catch {}
      }
    });
    room.on(RoomEvent.DataReceived, (payload) => {
      try {
        const msg = JSON.parse(new TextDecoder().decode(payload));
        if (msg.type === 'state' && msg.state) {
          setCallPhase(msg.state);
          if (msg.barge_in) setVoiceNote('');
        } else if (msg.type === 'metrics') {
          console.info('[MEDISYNC_VOICE_TELEMETRY]', msg);
          setVoiceMetrics((prev) => ({ ...(prev || {}), ...msg }));
        } else if (msg.type === 'language_updated' && msg.language) {
          setLang(msg.language);
        } else if (msg.type === 'transcript' && msg.text) {
          const spk = msg.speaker === 'user' ? 'user' : 'assistant';
          setDialogue((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.speaker === spk && last.text === msg.text) return prev;
            return [
              ...prev,
              {
                speaker: spk,
                text: msg.text,
                lang: msg.language || lang,
                emergency: Boolean(msg.emergency),
              },
            ];
          });
        } else if (msg.type === 'call_ended_limit') {
          setVoiceNote('Call ended automatically after inactivity or max session time limit.');
          endVoiceCall();
        } else if (msg.type === 'tts_fallback' && msg.text && !mutedRef.current) {
          speakBrowserFallback(msg.text, msg.language || lang, false);
        }
      } catch {}
    });
    room.on(RoomEvent.Disconnected, () => {
      if (callActiveRef.current) {
        if (!lkConnectedRef.current) {
          cleanupLiveKit();
          startBrowserFallbackCall('WebRTC unavailable on this network — switched to browser voice mode.');
        } else {
          endVoiceCall();
        }
      }
    });
  };

  const startVoiceCall = async () => {
    if (startingCallRef.current || callActiveRef.current) return;
    startingCallRef.current = true;
    try {
      setCallActive(true);
      callActiveRef.current = true;
      setCallPhase('connecting');
      setMuted(false);
      setDialogue([]);
      setVoiceNote('');

      if (status?.livekit_enabled) {
        try {
          const lk = await request(
            '/api/insuracall/livekit/session',
            {
              method: 'POST',
              body: JSON.stringify({
                language: lang,
                voice_gender: 'female',
                consent_transcript: Boolean(consentTranscript),
              }),
            },
            token
          );
          const room = new Room({
            audioCaptureDefaults: {
              echoCancellation: true,
              noiseSuppression: true,
              autoGainControl: true,
            },
            adaptiveStream: true,
            dynacast: true,
          });
          // Unlock WebKit/iOS & Android autoplay inside the direct user tap gesture
          room.startAudio?.().catch(() => {});
          attachLiveKitRoomHandlers(room);
          setLkSession(lk);
          setLkRoom(room);
          setCallMode('livekit');
          return;
        } catch (err) {
          const msg = err?.message || '';
          startBrowserFallbackCall(
            msg.includes('capacity') || msg.includes('Too many')
              ? `${msg} Switched to browser voice fallback.`
              : msg.includes('LiveKit')
              ? 'Using browser voice mode while LiveKit Cloud setup is pending.'
              : 'WebRTC unavailable — using browser voice fallback.'
          );
          return;
        }
      }

      startBrowserFallbackCall('');
    } finally {
      startingCallRef.current = false;
    }
  };

  const endVoiceCall = async () => {
    callActiveRef.current = false;
    setCallActive(false);
    setCallMode('idle');
    setCallPhase('idle');
    stopSpeaking();
    stopListeningSilently();
    await cleanupLiveKit();
    loadAll();
  };

  const toggleMute = async () => {
    const nextMuted = !muted;
    setMuted(nextMuted);
    if (callMode === 'livekit' && lkRoom) {
      try {
        await lkRoom.localParticipant.setMicrophoneEnabled(!nextMuted);
      } catch {}
    } else if (nextMuted) {
      stopSpeaking();
      stopListeningSilently();
    } else if (callActive && speechRecAvailable) {
      listenOnceFallback(lang);
    }
  };

  const switchActiveLang = async (nextLang) => {
    setLang(nextLang);
    if (!callActiveRef.current) return;
    if (callMode === 'livekit' && lkSession) {
      try {
        if (lkRoom?.localParticipant) {
          const enc = new TextEncoder().encode(JSON.stringify({ type: 'set_language', language: nextLang }));
          await lkRoom.localParticipant.publishData(enc, { reliable: true, topic: 'insuracall' });
        }
        await request(
          `/api/insuracall/livekit/session/${lkSession.session_id}/language`,
          {
            method: 'POST',
            headers: lkSession.control_token ? { 'X-Call-Control-Token': lkSession.control_token } : {},
            body: JSON.stringify({ language: nextLang }),
          },
          token
        );
      } catch {}
    } else {
      stopSpeaking();
      stopListeningSilently();
      if (speechRecAvailable) {
        resumeTimerRef.current = setTimeout(() => listenOnceFallback(nextLang), 180);
      }
    }
  };

  const submitTypedMessage = async (e) => {
    e.preventDefault();
    const txt = typedTurn.trim();
    if (!txt) return;
    if (callMode === 'livekit' && lkSession) {
      setTypedTurn('');
      setCallPhase('thinking');
      try {
        await request(
          `/api/insuracall/livekit/session/${lkSession.session_id}/text`,
          {
            method: 'POST',
            headers: lkSession.control_token ? { 'X-Call-Control-Token': lkSession.control_token } : {},
            body: JSON.stringify({ text: txt, language: lang }),
          },
          token
        );
      } catch (err) {
        setVoiceNote(err.message || 'Could not send message.');
        setCallPhase('listening');
      }
    } else {
      await handleFallbackUtterance(txt, lang);
    }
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

  const stateLabel =
    callPhase === 'connecting'
      ? 'Connecting…'
      : callPhase === 'listening'
      ? 'Listening'
      : callPhase === 'thinking'
      ? 'Thinking…'
      : callPhase === 'speaking'
      ? 'Speaking'
      : 'Ready';

  return (
    <div className="stack-lg">
      <div className="insuracall-card">
        <h2 style={{ fontSize: 28, color: '#246563', marginBottom: 6 }}>InsuraCall AI</h2>
        <p className="muted" style={{ fontSize: 15, marginBottom: 4 }}>
          {callActive ? currentLangMeta.label : 'Healthcare is one call away.'}
        </p>

        <div className={'insuracall-orb ' + (callActive ? callPhase : '')}>
          <PhoneCall size={34} />
        </div>

        {!callActive ? (
          <>
            <p style={{ fontSize: 17, fontWeight: 700, marginBottom: 14 }}>Choose your language and call AI.</p>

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
                <>
                  <a
                    href={`tel:${status.configured_phone_number}`}
                    className="insuracall-primary-btn"
                    style={{ background: '#F6A17C', color: '#1E282C', textDecoration: 'none' }}
                  >
                    <Phone size={18} /> Call Phone Helpline ({status.configured_phone_number})
                  </a>
                  {status?.international_calling_disclosure && (
                    <div className="subbox" style={{ background: '#FFF7ED', borderColor: '#FDBA74', textAlign: 'left', fontSize: 12.5, lineHeight: 1.45 }}>
                      <b>International Call Notice (US +1 Helpline):</b> {status.international_calling_disclosure}
                    </div>
                  )}
                </>
              )}

              <button type="button" className="insuracall-primary-btn" onClick={startVoiceCall}>
                <Mic size={18} /> Call AI (Voice Call)
              </button>
            </div>

            <p className="small muted" style={{ marginTop: 12, marginBottom: 0 }}>
              {isLivePstn
                ? 'By calling, you consent to real-time AI voice processing. Use Call AI above when online, or dial via your phone network. In emergencies, dial 112.'
                : 'Starts a real-time internet voice conversation after microphone permission & voice consent. Not a substitute for medical care — dial 112 in emergencies.'}
            </p>
          </>
        ) : (
          <div className="stack-lg" style={{ gap: 14, marginTop: 4 }}>
            {callMode === 'livekit' && lkSession && lkRoom && (
              <LiveKitRoom
                room={lkRoom}
                serverUrl={lkSession.livekit_url}
                token={lkSession.token}
                connect={true}
                audio={{ echoCancellation: true, noiseSuppression: true, autoGainControl: true }}
                video={false}
                onMediaDeviceFailure={() => {
                  setShowTextPanel(true);
                  setVoiceNote('Microphone access denied or unavailable on this device. Allow mic access or type below.');
                }}
                onError={(e) => setVoiceNote(e?.message || 'Voice connection error')}
              >
                <RoomAudioRenderer muted={muted} />
              </LiveKitRoom>
            )}

            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 10 }}>
              <span className={'badge ' + (callPhase === 'listening' ? 'good' : callPhase === 'thinking' ? 'warn' : 'info')}>
                {stateLabel}
              </span>
              <span className="insuracall-timer">{formatDuration(elapsedSec)}</span>
            </div>

            <canvas
              ref={canvasRef}
              width={540}
              height={46}
              style={{ width: '100%', height: 46, background: '#F4F9F9', borderRadius: 12, border: '1px solid #E3ECEE' }}
            />

            <div className="lang-pill-group" role="radiogroup" aria-label="Switch call language" style={{ marginBottom: 2 }}>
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

            <div className="insuracall-controls">
              <button
                type="button"
                className={'insuracall-circle-btn ' + (muted ? 'active' : '')}
                onClick={toggleMute}
                aria-label={muted ? 'Unmute microphone' : 'Mute microphone'}
                title={muted ? 'Unmute' : 'Mute'}
              >
                {muted ? <MicOff size={22} /> : <Mic size={22} />}
              </button>

              <button
                type="button"
                className="insuracall-circle-btn end"
                onClick={endVoiceCall}
                aria-label="End call"
                title="End call"
              >
                <PhoneOff size={24} />
              </button>

              <button
                type="button"
                className={'insuracall-circle-btn ' + (showTextPanel ? 'active' : '')}
                onClick={async () => {
                  const nextOpen = !showTextPanel;
                  setShowTextPanel(nextOpen);
                  if (nextOpen && callMode === 'livekit' && lkSession?.session_id) {
                    try {
                      const m = await request(
                        `/api/insuracall/livekit/session/${lkSession.session_id}/metrics`,
                        { headers: lkSession.control_token ? { 'X-Call-Control-Token': lkSession.control_token } : {} },
                        token
                      );
                      console.info('[MEDISYNC_VOICE_METRICS_POLL]', m);
                      const lastTurn = (m?.turns || []).at(-1) || {};
                      setVoiceMetrics((prev) => ({
                        ...(prev || {}),
                        ...lastTurn,
                        barge_in_count: m?.barge_in_count ?? prev?.barge_in_count ?? 0,
                      }));
                    } catch {}
                  }
                }}
                aria-label="Text / Transcript"
                title="Text / Transcript"
              >
                <MessageSquare size={20} />
              </button>
            </div>

            {voiceNote && (
              <div className="subbox" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, textAlign: 'left' }}>
                <span className="small muted">{voiceNote}</span>
                {failedTurn && (
                  <button
                    type="button"
                    className="btn secondary"
                    style={{ padding: '4px 10px', fontSize: 12 }}
                    onClick={() => handleFallbackUtterance(failedTurn.text, failedTurn.lang)}
                  >
                    Retry
                  </button>
                )}
              </div>
            )}

            {(showTextPanel || dialogue.some((d) => d.emergency)) && (
              <div className="stack-lg" style={{ gap: 10, textAlign: 'left' }}>
                {voiceMetrics && (
                  <div className="subbox" style={{ background: '#F4F9F9', fontSize: 12, display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                    {voiceMetrics.stt_ms != null && <span>STT: <b>{voiceMetrics.stt_ms} ms</b></span>}
                    {voiceMetrics.ai_ms != null && <span>AI: <b>{voiceMetrics.ai_ms} ms</b></span>}
                    {voiceMetrics.tts_ms != null && <span>TTS: <b>{voiceMetrics.tts_ms} ms</b></span>}
                    {voiceMetrics.e2e_ms != null && <span>Total Turn: <b>{voiceMetrics.e2e_ms} ms</b></span>}
                    <span>Interruptions: <b>{voiceMetrics.barge_in_count || 0}</b></span>
                    {voiceMetrics.stt_status && <span className="muted">({voiceMetrics.stt_status})</span>}
                  </div>
                )}
                {liveTranscript && (
                  <div className="subbox" style={{ background: '#F0F8F7' }}>
                    <b>Listening:</b> {liveTranscript}
                  </div>
                )}
                {dialogue.length > 0 && (
                  <div className="doclist" style={{ maxHeight: 200, overflowY: 'auto' }}>
                    {dialogue.map((d, i) => (
                      <div key={i} className={d.emergency ? 'notice error-box' : 'subbox'}>
                        <b>{d.speaker === 'user' ? 'You' : 'MEDISYNC AI'}:</b> {d.text}
                      </div>
                    ))}
                  </div>
                )}
                <form style={{ display: 'flex', gap: 8 }} onSubmit={submitTypedMessage}>
                  <input
                    value={typedTurn}
                    onChange={(e) => setTypedTurn(e.target.value)}
                    placeholder="Type a message or fallback question…"
                    disabled={callPhase === 'thinking'}
                  />
                  <button type="submit" className="btn" disabled={callPhase === 'thinking' || !typedTurn.trim()}>
                    <Send size={15} />
                  </button>
                </form>
              </div>
            )}
          </div>
        )}

        {!callActive && (
          <>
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
                      Optional: link your mobile number and create a 4–6 digit PIN to unlock personal Health Passport or lab summaries over phone calls. General health questions work without linking.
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
                      <b className="small">Saved Call History ({sessions.length})</b>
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
          </>
        )}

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
