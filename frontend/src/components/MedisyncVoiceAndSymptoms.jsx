import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Mic,
  MicOff,
  PhoneCall,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { request, stamp } from '../api';
import { enqueueOfflineItem } from '../offlineStore';
import ActionPlanView from './ActionPlanView';
import InsuraAI from './InsuraAI';

const BCP47 = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN', ta: 'ta-IN' };
const LANG_NAMES = { en: 'English', hi: 'हिन्दी (Hindi)', mr: 'मराठी (Marathi)', ta: 'தமிழ் (Tamil)' };

const QUICK_SYMPTOMS = [
  'Fever', 'Cough', 'Headache', 'Body ache', 'Stomach pain',
  'Dizziness', 'Chest pain', 'Shortness of breath', 'Rash', 'Pregnancy checkup',
];

const DEMO_SCENARIOS = [
  { label: 'Marathi Fever & Schemes', lang: 'mr', text: 'मला तीन दिवसांपासून ताप आणि खोकला आहे, जवळचे PHC सांगा' },
  { label: 'Hindi PM-JAY Query', lang: 'hi', text: 'मुझे आयुष्मान भारत PM-JAY योजना की जानकारी चाहिए' },
  { label: 'Hindi Emergency Red Flag', lang: 'hi', text: 'मुझे सीने में तेज दर्द और सांस लेने में तकलीफ हो रही है' },
  { label: 'Marathi Voice Navigation', lang: 'mr', text: 'माझे आरोग्य पासपोर्ट उघडा' },
  { label: 'Tamil Greeting & Guidance', lang: 'ta', text: 'வணக்கம், எனக்கு காய்ச்சல் உள்ளது' },
];

export default function MedisyncVoiceAndSymptoms({ token, userId, dash, busy, run, setNotice, setView, onStateChanged, initialTab = 'insurabot', defaultLang = 'hi' }) {
  const [tab, setTab] = useState(initialTab); // insurabot | voice | symptoms | plan
  const [lang, setLang] = useState(defaultLang && BCP47[defaultLang] ? defaultLang : 'hi');
  const [lowLiteracy, setLowLiteracy] = useState(false);

  // Voice assistant state (real Web Speech API + Web Audio Waveform + text fallback)
  const [listening, setListening] = useState(false);
  const [handsFree, setHandsFree] = useState(false);
  const [muted, setMuted] = useState(false);
  const [micConsent, setMicConsent] = useState(true);
  const [liveTranscript, setLiveTranscript] = useState('');
  const [voiceInput, setVoiceInput] = useState('');
  const [voiceStatus, setVoiceStatus] = useState('');
  const [lastReply, setLastReply] = useState(null);
  const [voiceBusy, setVoiceBusy] = useState(false);

  // VoiceBack state
  const [vbPrompt, setVbPrompt] = useState(null);
  const [vbInput, setVbInput] = useState('');
  const [vbResult, setVbResult] = useState(null);

  // Symptom assessment state
  const [selectedSymptoms, setSelectedSymptoms] = useState([]);
  const [freeText, setFreeText] = useState('');
  const [duration, setDuration] = useState('2 days');
  const [severity, setSeverity] = useState('MODERATE');
  const [spo2, setSpo2] = useState('');
  const [sbp, setSbp] = useState('');
  const [tempF, setTempF] = useState('');
  const [autoPlan, setAutoPlan] = useState(true);
  const [symResult, setSymResult] = useState(null);
  const [symHistory, setSymHistory] = useState([]);

  const recRef = useRef(null);
  const canvasRef = useRef(null);
  const audioCtxRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const rafRef = useRef(null);

  const loadSymHistory = async () => {
    try {
      const data = await request('/api/symptoms/history', {}, token);
      setSymHistory(data.assessments || []);
    } catch {}
  };

  const stopWaveform = () => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
    try { mediaStreamRef.current?.getTracks().forEach((t) => t.stop()); } catch {}
    mediaStreamRef.current = null;
    try { audioCtxRef.current?.close(); } catch {}
    audioCtxRef.current = null;
  };

  const startLiveWaveform = async () => {
    if (!navigator.mediaDevices?.getUserMedia || !canvasRef.current) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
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
        if (!mediaStreamRef.current) return;
        analyser.getByteFrequencyData(dataArr);
        c2d.clearRect(0, 0, canvas.width, canvas.height);
        const barW = Math.max(4, Math.floor(canvas.width / dataArr.length));
        for (let i = 0; i < dataArr.length; i++) {
          const val = dataArr[i] / 255.0;
          const h = Math.max(4, val * canvas.height);
          c2d.fillStyle = '#0b988d';
          c2d.fillRect(i * barW, (canvas.height - h) / 2, barW - 2, h);
        }
        rafRef.current = requestAnimationFrame(draw);
      };
      draw();
    } catch {
      // Graceful fallback when mic stream isn't granted
    }
  };

  useEffect(() => {
    if (initialTab && ['insurabot', 'voice', 'symptoms', 'plan'].includes(initialTab)) {
      setTab(initialTab);
    }
  }, [initialTab]);

  useEffect(() => {
    loadSymHistory();
    return () => {
      try { recRef.current?.stop(); } catch {}
      try { window.speechSynthesis?.cancel(); } catch {}
      stopWaveform();
    };
  }, [token]);

  const speechAvailable = typeof window !== 'undefined' && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  const speakText = (text, langCode = lang) => {
    if (muted || !text || !window.speechSynthesis) return;
    // Prevent microphone from recording the assistant's own spoken playback
    try { recRef.current?.abort ? recRef.current.abort() : recRef.current?.stop(); } catch {}
    stopWaveform();
    setListening(false);
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = BCP47[langCode] || 'en-IN';
      const voices = window.speechSynthesis.getVoices?.() || [];
      const exact = voices.find((v) => v.lang?.toLowerCase().startsWith((BCP47[langCode] || 'en-IN').toLowerCase()))
        || voices.find((v) => v.lang?.toLowerCase().startsWith(langCode));
      if (exact) u.voice = exact;
      window.speechSynthesis.speak(u);
    } catch {}
  };

  const stopVoice = () => {
    try { recRef.current?.stop(); } catch {}
    try { window.speechSynthesis?.cancel(); } catch {}
    stopWaveform();
    setListening(false);
  };

  const submitVoicePrompt = async (promptText, forcedLang = lang) => {
    const clean = (promptText || voiceInput).trim();
    if (!clean) return;
    setVoiceBusy(true);
    try {
      const out = await request(
        '/api/chat',
        { method: 'POST', body: JSON.stringify({ question: clean, language: forcedLang }) },
        token
      );
      setLastReply(out);
      setVoiceInput('');
      setLiveTranscript('');
      speakText(out.answer, out.language || forcedLang);
      if (out.navigation_action?.target_view && setView) {
        setNotice(`Voice navigation: opening ${out.navigation_action.target_view}`);
        setView(out.navigation_action.target_view);
      }
      if (onStateChanged) onStateChanged();
    } catch (e) {
      setVoiceStatus(e.message || 'Voice query unavailable offline — use Symptom Drafts or Health Passport.');
    } finally {
      setVoiceBusy(false);
    }
  };

  const startListening = () => {
    if (!micConsent) {
      setVoiceStatus('Please tick microphone consent first.');
      return;
    }
    try { window.speechSynthesis?.cancel(); } catch {} // Voice interruption!
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setVoiceStatus('Browser SpeechRecognition is unavailable; use text input or documented regional demo prompts.');
      return;
    }
    try { recRef.current?.stop(); } catch {}
    const rec = new SpeechRec();
    rec.lang = BCP47[lang] || 'en-IN';
    rec.continuous = handsFree;
    rec.interimResults = true;
    rec.onstart = () => {
      setListening(true);
      setVoiceStatus(`Listening in ${LANG_NAMES[lang]} (zero audio stored)…`);
      startLiveWaveform();
    };
    rec.onresult = (e) => {
      let full = '';
      let isFinal = false;
      for (let i = 0; i < e.results.length; i++) {
        full += e.results[i][0].transcript + ' ';
        if (e.results[i].isFinal) isFinal = true;
      }
      const trimmed = full.trim();
      setLiveTranscript(trimmed);
      setVoiceInput(trimmed);
      if (isFinal && !handsFree) {
        setListening(false);
        stopWaveform();
        submitVoicePrompt(trimmed);
      }
    };
    rec.onerror = (e) => {
      setListening(false);
      stopWaveform();
      setVoiceStatus(`Speech engine fallback (${e.error || 'unavailable'}): type directly below.`);
    };
    rec.onend = () => {
      setListening(false);
      stopWaveform();
    };
    recRef.current = rec;
    rec.start();
  };

  const startVoiceBackCheck = async () => {
    try {
      const p = await request(
        '/api/voiceback/prompt',
        { method: 'POST', body: JSON.stringify({ language: lang, recommended_facility: 'Primary Health Centre (PHC)' }) },
        token
      );
      setVbPrompt(p);
      setVbResult(null);
      speakText(p.prompt_text, lang);
    } catch (e) {
      setVoiceStatus(e.message);
    }
  };

  const submitVoiceBackVerify = async (e) => {
    e.preventDefault();
    if (!vbInput.trim()) return;
    try {
      const res = await request(
        '/api/voiceback/verify',
        {
          method: 'POST',
          body: JSON.stringify({
            language: lang,
            recommended_facility: 'Primary Health Centre (PHC)',
            prompt_text: vbPrompt?.prompt_text || '',
            user_response: vbInput,
          }),
        },
        token
      );
      setVbResult(res);
      speakText(res.feedback_message, lang);
    } catch (err) {
      setVoiceStatus(err.message);
    }
  };

  const toggleSymptom = (s) => {
    setSelectedSymptoms((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]));
  };

  const runSymptomAssessment = async (e) => {
    e.preventDefault();
    if (!navigator.onLine) {
      const resQ = await enqueueOfflineItem(
        {
          type: 'symptom_draft',
          symptoms: selectedSymptoms,
          free_text: freeText,
          duration,
          severity,
          language: lang,
        },
        userId
      );
      if (!resQ.queued) {
        setNotice(`Offline save blocked (${resQ.reason}). Enable encrypted offline vault in Settings first.`);
        return;
      }
      setNotice(`Offline mode: Symptom draft queued & encrypted (${resQ.offline_client_id}). Will sync on reconnect.`);
      return;
    }
    const out = await run(() =>
      request(
        '/api/symptoms/assess',
        {
          method: 'POST',
          body: JSON.stringify({
            symptoms: selectedSymptoms,
            free_text: freeText,
            duration,
            severity,
            vitals: {
              ...(spo2 ? { spo2: Number(spo2) } : {}),
              ...(sbp ? { systolic_bp: Number(sbp) } : {}),
              ...(tempF ? { temperature_f: Number(tempF) } : {}),
            },
            language: lang,
            auto_generate_action_plan: autoPlan,
          }),
        },
        token
      )
    );
    if (out) {
      setSymResult(out);
      speakText(out.assessment?.guidance_message, lang);
      await loadSymHistory();
      setNotice(
        out.assessment?.is_emergency
          ? 'EMERGENCY RED FLAGS DETECTED — call 108 / 112 immediately!'
          : 'Symptom triage completed and saved to your Health Passport timeline.'
      );
    }
  };

  return (
    <>
      <div className="sectionhead">
        <div className="section-icon"><Bot size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>AI Health Assistant</h2>
          <p>Ask questions, talk naturally by voice, check symptoms, or review your personal care plan in your preferred language.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <button type="button" className="btn peach" onClick={() => setView('insuracall')}>
            <PhoneCall size={15} /> Call AI
          </button>
          <select value={lang} onChange={(e) => setLang(e.target.value)} style={{ width: 'auto', padding: '8px 12px' }} aria-label="Assistant language">
            <option value="en">English</option>
            <option value="hi">हिन्दी (Hindi)</option>
            <option value="mr">मराठी (Marathi)</option>
            <option value="ta">தமிழ் (Tamil)</option>
          </select>
          <button type="button" className={'btn secondary ' + (lowLiteracy ? 'active-outline' : '')} onClick={() => setLowLiteracy((v) => !v)}>
            {lowLiteracy ? 'Standard View' : 'Large Buttons'}
          </button>
        </div>
      </div>

      <div className="segmented-bar">
        <button type="button" className={tab === 'insurabot' ? 'active' : ''} onClick={() => setTab('insurabot')}>
          Ask AI (Chat)
        </button>
        <button type="button" className={tab === 'voice' ? 'active' : ''} onClick={() => setTab('voice')}>
          Talk by Voice
        </button>
        <button type="button" className={tab === 'symptoms' ? 'active' : ''} onClick={() => setTab('symptoms')}>
          Check Symptoms
        </button>
        <button type="button" className={tab === 'plan' ? 'active' : ''} onClick={() => setTab('plan')}>
          My Care Plan
        </button>
      </div>

      {tab === 'voice' && (
        <div className="two-cols">
          <div className="panel">
            <div className="panelhead">
              <h3>Voice Conversation ({LANG_NAMES[lang]})</h3>
              <span className={'badge ' + (speechAvailable ? 'good' : 'warn')}>
                {speechAvailable ? 'Voice Ready' : 'Type Mode Ready'}
              </span>
            </div>

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '0 0 10px', cursor: 'pointer' }}>
              <input type="checkbox" checked={micConsent} onChange={(e) => setMicConsent(e.target.checked)} style={{ width: 'auto' }} />
              <span>Microphone consent granted (audio processed live for transcription only; never retained)</span>
            </label>

            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12, padding: '16px 12px', background: '#f5faf9', borderRadius: 14, border: '1px solid #d9eeea' }}>
              <button
                type="button"
                onClick={listening ? stopVoice : startListening}
                style={{
                  width: lowLiteracy ? 110 : 80,
                  height: lowLiteracy ? 110 : 80,
                  borderRadius: '50%',
                  border: 0,
                  background: listening ? '#c95757' : '#0b988d',
                  color: '#fff',
                  display: 'grid',
                  placeItems: 'center',
                  boxShadow: listening ? '0 0 0 10px #c9575726' : '0 8px 24px #0b988d33',
                }}
              >
                {listening ? <MicOff size={lowLiteracy ? 36 : 28} /> : <Mic size={lowLiteracy ? 36 : 28} />}
              </button>
              <canvas ref={canvasRef} width={280} height={38} style={{ width: '100%', maxWidth: 280, height: 38, borderRadius: 8, background: '#e8f4f2' }} />
              <b style={{ fontSize: lowLiteracy ? 15 : 13 }}>
                {listening ? 'Listening… Speak to interrupt playback' : 'Tap Microphone (Push-to-Talk)'}
              </b>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                <button type="button" className={'btn secondary ' + (handsFree ? 'active-outline' : '')} onClick={() => setHandsFree((v) => !v)}>
                  Hands-free: {handsFree ? 'ON' : 'OFF'}
                </button>
                <button type="button" className="btn secondary" onClick={() => { setMuted((m) => !m); if (!muted) window.speechSynthesis?.cancel(); }}>
                  {muted ? <VolumeX size={14} /> : <Volume2 size={14} />} {muted ? 'Unmute' : 'Mute'}
                </button>
                <button type="button" className="btn secondary" onClick={stopVoice}>
                  <Square size={14} /> Stop
                </button>
                {lastReply?.answer && (
                  <button type="button" className="btn secondary" onClick={() => speakText(lastReply.answer, lastReply.language)}>
                    <RotateCcw size={14} /> Replay
                  </button>
                )}
              </div>
              {liveTranscript && <div className="subbox" style={{ width: '100%' }}><b>Live Transcript:</b> {liveTranscript}</div>}
              {voiceStatus && <span className="small muted">{voiceStatus}</span>}
            </div>

            <form style={{ display: 'flex', gap: 8, marginTop: 12 }} onSubmit={(e) => { e.preventDefault(); submitVoicePrompt(); }}>
              <input value={voiceInput} onChange={(e) => setVoiceInput(e.target.value)} placeholder={`Speak or type in ${LANG_NAMES[lang]}…`} />
              <button type="submit" className="btn" disabled={voiceBusy || !voiceInput.trim()}><Send size={15} /> Send</button>
            </form>

            <label style={{ marginTop: 14 }}>Marathi &amp; Hindi Demonstration Scenarios</label>
            <div className="chip-grid">
              {DEMO_SCENARIOS.map((sc) => (
                <button
                  key={sc.label}
                  type="button"
                  className="chip-btn"
                  onClick={() => {
                    setLang(sc.lang);
                    submitVoicePrompt(sc.text, sc.lang);
                  }}
                >
                  {sc.label}
                </button>
              ))}
            </div>
          </div>

          <div className="stack-lg">
            <div className="panel">
              <h3>Assistant Response</h3>
              {!lastReply ? (
                <div className="empty">
                  <Bot size={28} />
                  <p>Select a Marathi/Hindi scenario or speak into the microphone to test real-time regional voice guidance.</p>
                </div>
              ) : (
                <div className="stack-lg" style={{ gap: 10 }}>
                  <div className={lastReply.emergency_alert ? 'notice error-box' : 'notice ok'}>
                    {lastReply.emergency_alert ? <AlertTriangle size={18} /> : <CheckCircle2 size={18} />}
                    <span style={{ whiteSpace: 'pre-wrap' }}>{lastReply.answer}</span>
                  </div>
                  {lastReply.more_details && <p className="small muted">{lastReply.more_details}</p>}
                  {lastReply.navigation_action?.target_view && (
                    <button type="button" className="btn" onClick={() => setView(lastReply.navigation_action.target_view)}>
                      {lastReply.navigation_action.label}
                    </button>
                  )}
                </div>
              )}
            </div>

            <div className="panel highlight-panel">
              <div className="panelhead">
                <h3>VoiceBack AI — Patient Understanding Verification</h3>
                <button type="button" className="btn secondary" onClick={startVoiceBackCheck}>Ask Teach-Back Question</button>
              </div>
              {vbPrompt ? (
                <form onSubmit={submitVoiceBackVerify} className="stack-lg" style={{ gap: 10 }}>
                  <div className="subbox"><b>VoiceBack Prompt ({vbPrompt.language.toUpperCase()}):</b> {vbPrompt.prompt_text}</div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <input value={vbInput} onChange={(e) => setVbInput(e.target.value)} placeholder="Patient explains back in own words (or speak above)..." />
                    <button type="submit" className="btn">Verify</button>
                  </div>
                  {vbResult && (
                    <div className={vbResult.comprehension_status === 'UNDERSTOOD_CONFIRMED' ? 'notice ok' : 'notice error-box'}>
                      <CheckCircle2 size={16} />
                      <span>
                        <b>{vbResult.comprehension_status.replaceAll('_', ' ')}</b> (Score {Math.round(vbResult.match_score * 100)}%): {vbResult.feedback_message}
                      </span>
                    </div>
                  )}
                </form>
              ) : (
                <p className="small muted">Click <b>Ask Teach-Back Question</b> to verify that the patient understood where to go and when to call 108.</p>
              )}
            </div>
          </div>
        </div>
      )}

      {tab === 'symptoms' && (
        <div className="two-cols">
          <form className="panel" onSubmit={runSymptomAssessment}>
            <h3>Preliminary Symptom Assessment</h3>
            <div className="chip-grid">
              {QUICK_SYMPTOMS.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={'chip-btn ' + (selectedSymptoms.includes(s) ? 'active-outline' : '')}
                  style={selectedSymptoms.includes(s) ? { background: '#0b988d', color: '#fff' } : {}}
                  onClick={() => toggleSymptom(s)}
                >
                  {s}
                </button>
              ))}
            </div>
            <label>Describe Symptoms (EN / HI / MR / TA)</label>
            <textarea rows={3} value={freeText} onChange={(e) => setFreeText(e.target.value)} placeholder="e.g., High fever since 3 days..." />
            <div className="inline-form">
              <div><label>Duration</label><input value={duration} onChange={(e) => setDuration(e.target.value)} /></div>
              <div>
                <label>Severity</label>
                <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
                  <option value="MILD">Mild</option>
                  <option value="MODERATE">Moderate</option>
                  <option value="SEVERE">Severe</option>
                </select>
              </div>
            </div>
            <div className="inline-form">
              <div><label>SpO2 %</label><input type="number" value={spo2} onChange={(e) => setSpo2(e.target.value)} placeholder="98" /></div>
              <div><label>Systolic BP</label><input type="number" value={sbp} onChange={(e) => setSbp(e.target.value)} placeholder="120" /></div>
              <div><label>Temp °F</label><input type="number" step="0.1" value={tempF} onChange={(e) => setTempF(e.target.value)} placeholder="101.2" /></div>
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
              <input type="checkbox" checked={autoPlan} onChange={(e) => setAutoPlan(e.target.checked)} style={{ width: 'auto' }} />
              <span>Auto-generate Unified Healthcare Action Plan across 8 agents</span>
            </label>
            <button type="submit" className="btn full" style={{ marginTop: 14 }} disabled={busy}>
              <Activity size={16} /> {navigator.onLine ? 'Run Symptom Assessment' : 'Save Offline Symptom Draft'}
            </button>
          </form>

          <div className="panel">
            <h3>Triage Guidance &amp; History</h3>
            {symResult?.assessment ? (
              <div className="stack-lg" style={{ gap: 12 }}>
                <div className={symResult.assessment.is_emergency ? 'notice error-box' : 'notice ok'}>
                  {symResult.assessment.is_emergency ? <AlertTriangle size={18} /> : <CheckCircle2 size={18} />}
                  <span><b>{symResult.assessment.urgency_level.replaceAll('_', ' ')}:</b> {symResult.assessment.guidance_message}</span>
                </div>
                <div className="subbox">
                  <div><b>Recommended Facility:</b> {symResult.assessment.recommended_facility}</div>
                  <div><b>Specialist Type:</b> {symResult.assessment.professional_type}</div>
                </div>
              </div>
            ) : (
              <p className="small muted">Submit symptoms on the left for deterministic emergency red-flag screening &amp; triage.</p>
            )}
            {symHistory.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <h4>Recent Assessments ({symHistory.length})</h4>
                <div className="doclist">
                  {symHistory.slice(0, 5).map((h) => (
                    <div key={h.id} className="docrow">
                      <div className="docicon"><Activity size={16} /></div>
                      <div><b>{h.urgency_level.replaceAll('_', ' ')}</b><span>{h.summary_text.slice(0, 90)} · {stamp(h.created_at)}</span></div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'insurabot' && (
        <InsuraAI token={token} busy={busy} run={run} setNotice={setNotice} onStateChanged={onStateChanged} />
      )}

      {tab === 'plan' && (
        <ActionPlanView token={token} dash={dash} setView={setView} setNotice={setNotice} />
      )}
    </>
  );
}
