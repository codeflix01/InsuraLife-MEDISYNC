import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Globe,
  LockKeyhole,
  Phone,
  PhoneCall,
  PhoneOff,
  Radio,
  Send,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { apiUrl, request, stamp, wsUrl } from '../api';

export default function InsuraCallView({ token, setNotice, setView }) {
  const [status, setStatus] = useState(null);
  const [pinStatus, setPinStatus] = useState(null);
  const [sessions, setSessions] = useState([]);

  // PIN form
  const [phone, setPhone] = useState('');
  const [pin, setPin] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [otpNotice, setOtpNotice] = useState('');
  const [consentPhi, setConsentPhi] = useState(true);
  const [consentTranscript, setConsentTranscript] = useState(false);
  const [consentRec, setConsentRec] = useState(false);

  // Local WebSocket pipeline tester (explicitly labeled non-PSTN)
  const [testLang, setTestLang] = useState('hi');
  const [voiceGender, setVoiceGender] = useState('female');
  const [authMode, setAuthMode] = useState('guest'); // guest | pin
  const [verifyPin, setVerifyPin] = useState('');
  const [activeWsSession, setActiveWsSession] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [turnInput, setTurnInput] = useState('');
  const [turnsLog, setTurnsLog] = useState([]);
  const [busy, setBusy] = useState(false);
  const wsRef = useRef(null);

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

  useEffect(() => {
    loadAll();
    return () => {
      try { wsRef.current?.close(); } catch {}
    };
  }, [token]);

  const sendPhoneOtp = async () => {
    if (!phone.trim()) return;
    setBusy(true);
    try {
      const res = await request('/api/insuracall/pin/send-otp', { method: 'POST', body: JSON.stringify({ phone }) }, token);
      setOtpNotice(
        res.otp_sent
          ? `OTP sent via SMS to ${res.masked_phone}.`
          : `SMS gateway unconfigured (${res.delivery_status})${res.dev_test_otp ? ` — Test OTP: ${res.dev_test_otp}` : ''}`
      );
    } catch (err) {
      setOtpNotice(err.message || 'Could not send phone OTP.');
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
      setNotice(err.message || 'Could not save telephone PIN.');
    } finally {
      setBusy(false);
    }
  };

  const copyPhone = () => {
    if (!status?.configured_phone_number) return;
    navigator.clipboard?.writeText(status.configured_phone_number);
    setNotice(`Copied ${status.configured_phone_number}`);
  };

  const startLocalPipelineTest = async () => {
    setBusy(true);
    try {
      const payload = {
        language: testLang,
        voice_gender: voiceGender,
        consent_transcript: consentTranscript,
        ...(authMode === 'pin' ? { phone, pin: verifyPin } : {}),
      };
      const out = await request('/api/insuracall/local-session', { method: 'POST', body: JSON.stringify(payload) }, token);
      setActiveWsSession(out);
      setTurnsLog([]);

      const wsPath = out.ws_path || `/api/insuracall/ws/${out.session_id}?ws_token=${encodeURIComponent(out.ws_token || '')}`;
      const ws = new WebSocket(wsUrl(wsPath));
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => setWsConnected(false);
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.event === 'connected' && msg.greeting_text) {
            setTurnsLog((prev) => [...prev, { speaker: 'assistant', reply_text: msg.greeting_text, language: testLang, intent: 'SPOKEN_GREETING' }]);
          } else if (msg.event === 'assistant_response') {
            setTurnsLog((prev) => [...prev, { speaker: 'assistant', ...msg }]);
          }
        } catch {}
      };
      wsRef.current = ws;
      setNotice(out.notice);
    } catch (err) {
      setNotice(err.message || 'Could not start local InsuraCall pipeline test.');
    } finally {
      setBusy(false);
    }
  };

  const sendTurn = async (textOverride = null) => {
    const text = (textOverride || turnInput).trim();
    if (!text || !activeWsSession) return;
    setTurnsLog((prev) => [...prev, { speaker: 'caller', text, language: testLang }]);
    setTurnInput('');
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ event: 'transcript', text, language: testLang }));
    } else {
      const res = await request(
        `/api/insuracall/sessions/${activeWsSession.session_id}/turn`,
        { method: 'POST', body: JSON.stringify({ text, language: testLang }) },
        token
      );
      setTurnsLog((prev) => [...prev, { speaker: 'assistant', ...res }]);
    }
  };

  const endTestSession = async () => {
    if (!activeWsSession) return;
    try {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ event: 'stop' }));
        wsRef.current.close();
      }
      await request(`/api/insuracall/sessions/${activeWsSession.session_id}/end`, { method: 'POST' }, token);
    } catch {}
    setActiveWsSession(null);
    setWsConnected(false);
    await loadAll();
  };

  const deleteSession = async (id) => {
    await request(`/api/insuracall/sessions/${id}`, { method: 'DELETE' }, token);
    await loadAll();
    setNotice('Call session deleted.');
  };

  const isLivePstn = Boolean(status?.telephony_configured && status?.configured_phone_number);

  return (
    <div className="stack-lg">
      <div className="voice-hero">
        <div>
          <span className="kicker">INSURACALL AI · HEALTHCARE IS ONE CALL AWAY</span>
          <h2>Multilingual AI Healthcare Over Any Basic Phone</h2>
          <p>
            No smartphone or mobile internet required for callers. Dial from any feature phone or mobile to connect with our 8 MEDISYNC healthcare agents, deterministic 112/108 safety layer, and VoiceBack verification.
          </p>
          <div className="voice-hero-actions">
            {isLivePstn ? (
              <>
                <a href={`tel:${status.configured_phone_number}`} className="btn peach" style={{ textDecoration: 'none' }}>
                  <PhoneCall size={15} /> Call {status.configured_phone_number}
                </a>
                <button type="button" className="btn secondary" onClick={copyPhone}>
                  <Copy size={14} /> Copy Number
                </button>
              </>
            ) : (
              <span className="badge warn" style={{ fontSize: 11, padding: '8px 14px' }}>
                PSTN TELEPHONY UNCONFIGURED — NO FAKE PHONE NUMBER DISPLAYED
              </span>
            )}
            <a href="tel:112" className="btn" style={{ background: '#B91C1C', borderColor: '#B91C1C', textDecoration: 'none' }}>
              <ShieldAlert size={15} /> Emergency 112
            </a>
          </div>
        </div>
        <div className="voice-mic-orb">
          <div className="voice-mic-orb-inner">
            <PhoneCall size={32} />
          </div>
        </div>
      </div>

      <div className="two-cols">
        <div className="panel">
          <div className="panelhead">
            <h3>Provider &amp; Language Capability Registry</h3>
            <span className={'badge ' + (isLivePstn ? 'good' : 'warn')}>
              {status?.service_status || 'CHECKING'}
            </span>
          </div>
          <div className="details">
            <div><span>Telephony Provider</span><strong>{status?.telephony_provider || 'Not configured'}</strong></div>
            <div><span>Streaming Speech Engine</span><strong>{status?.speech_provider || 'Not configured'}</strong></div>
            <div><span>Configured Hotline</span><strong>{isLivePstn ? status.configured_phone_number : 'Not provisioned (requires Exotel/provider credentials)'}</strong></div>
            <div><span>Emergency Number (India)</span><strong>112 (Emergency) / 108 (Ambulance)</strong></div>
          </div>
          <p className="small muted" style={{ marginTop: 10 }}>{status?.honest_disclosure}</p>
          <div style={{ marginTop: 12 }}>
            <b className="small">Verified Language Capabilities ({(status?.languages || []).length} Indian Languages):</b>
            <div className="chip-grid" style={{ marginTop: 8 }}>
              {(status?.languages || []).map((l) => (
                <span key={l.code} className="badge neutral" style={{ textTransform: 'none', fontSize: 11 }}>
                  <Globe size={11} style={{ marginRight: 4 }} /> {l.name} ({l.native})
                </span>
              ))}
            </div>
          </div>
        </div>

        <form className="panel" onSubmit={savePin}>
          <div className="panelhead">
            <h3><LockKeyhole size={17} style={{ verticalAlign: 'middle' }} /> Caller PIN &amp; Privacy Settings</h3>
            <span className={'badge ' + (pinStatus?.linked ? 'good' : 'neutral')}>
              {pinStatus?.linked ? `Linked: ${pinStatus.masked_phone}` : 'Guest Mode Only'}
            </span>
          </div>
          <p className="small muted">
            Caller ID alone is NEVER trusted. Enroll a 4–6 digit PIN to unlock personal Health Passport &amp; medical report summaries over telephone.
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
              <label style={{ marginTop: 0 }}>OTP Code (Phone Ownership)</label>
              <input value={otpCode} onChange={(e) => setOtpCode(e.target.value)} placeholder="6-digit OTP (required in prod)" maxLength={8} />
            </div>
            <div>
              <label style={{ marginTop: 0 }}>4–6 Digit Telephone PIN</label>
              <input type="password" pattern="\d{4,6}" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value)} placeholder="e.g. 4829" required />
            </div>
          </div>
          {otpNotice && <p className="small muted" style={{ marginBottom: 8 }}>{otpNotice}</p>}
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={consentPhi} onChange={(e) => setConsentPhi(e.target.checked)} style={{ width: 'auto' }} />
            <span>Consent to sharing authorized medical summaries after PIN check</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={consentTranscript} onChange={(e) => setConsentTranscript(e.target.checked)} style={{ width: 'auto' }} />
            <span>Explicitly consent to retain text call transcript summaries in account history (otherwise redacted)</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={consentRec} onChange={(e) => setConsentRec(e.target.checked)} style={{ width: 'auto' }} />
            <span>Permit raw audio recording retention (OFF by default; raw audio is never persisted without opt-in)</span>
          </label>
          <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}>Save Telephone PIN</button>
        </form>
      </div>

      <div className="panel highlight-panel">
        <div className="panelhead">
          <div>
            <span className="kicker">LOCAL AUDIO WEBSOCKET &amp; AGENT PIPELINE VERIFIER</span>
            <h3 style={{ marginTop: 4 }}>Test Bidirectional WebSocket Call Pipeline (Local Integration Test — Not PSTN)</h3>
          </div>
          <span className={'badge ' + (wsConnected ? 'good' : 'neutral')}>
            {wsConnected ? <><Radio size={11} style={{ marginRight: 4 }} /> WS STREAM ACTIVE</> : 'WS IDLE'}
          </span>
        </div>

        {!activeWsSession ? (
          <div className="inline-form" style={{ marginBottom: 0 }}>
            <div>
              <label style={{ marginTop: 0 }}>Initial Language</label>
              <select value={testLang} onChange={(e) => setTestLang(e.target.value)}>
                <option value="hi">Hindi (हिन्दी)</option>
                <option value="mr">Marathi (मराठी)</option>
                <option value="en">English</option>
                <option value="ta">Tamil (தமிழ்)</option>
                <option value="te">Telugu (తెలుగు)</option>
                <option value="kn">Kannada (ಕನ್ನಡ)</option>
                <option value="ml">Malayalam (മലയാളം)</option>
                <option value="gu">Gujarati (ગુજરાતી)</option>
                <option value="bn">Bengali (বাংলা)</option>
                <option value="pa">Punjabi (ਪੰਜਾਬੀ)</option>
                <option value="or">Odia (ଓଡ଼ିଆ)</option>
              </select>
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Voice Preference</label>
              <select value={voiceGender} onChange={(e) => setVoiceGender(e.target.value)}>
                <option value="female">Natural Female</option>
                <option value="male">Natural Male</option>
              </select>
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Caller Auth Mode</label>
              <select value={authMode} onChange={(e) => setAuthMode(e.target.value)}>
                <option value="guest">Guest Caller (No PHI)</option>
                <option value="pin">Registered Caller (Phone + PIN)</option>
              </select>
            </div>
            {authMode === 'pin' && (
              <div>
                <label style={{ marginTop: 0 }}>Enter PIN</label>
                <input type="password" value={verifyPin} onChange={(e) => setVerifyPin(e.target.value)} placeholder="4–6 digit PIN" />
              </div>
            )}
            <button type="button" className="btn" onClick={startLocalPipelineTest} disabled={busy}>
              <Phone size={15} /> Start Local WS Pipeline Test
            </button>
          </div>
        ) : (
          <div className="stack-lg" style={{ gap: 12 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <span className="small">
                Session <code>{activeWsSession.session_id.slice(0, 8)}</code> · Mode: <b>{activeWsSession.authenticated_caller ? 'PIN Verified' : 'Guest (No PHI)'}</b>
              </span>
              <button type="button" className="btn" style={{ background: '#B91C1C', borderColor: '#B91C1C' }} onClick={endTestSession}>
                <PhoneOff size={14} /> End Test Session
              </button>
            </div>

            <div className="chip-grid">
              {[
                'मुझे दो दिन से तेज बुखार और खांसी है',
                'छातीत खूप दुखत आहे आणि श्वास घेण्यास त्रास होतोय',
                'मुझे आयुष्मान भारत PM-JAY योजना बताओ',
                'मेरा रिपोर्ट बताओ',
              ].map((q) => (
                <button key={q} type="button" className="chip-btn" onClick={() => sendTurn(q)}>{q}</button>
              ))}
            </div>

            <form style={{ display: 'flex', gap: 8 }} onSubmit={(e) => { e.preventDefault(); sendTurn(); }}>
              <input value={turnInput} onChange={(e) => setTurnInput(e.target.value)} placeholder="Simulate caller utterance over WebSocket..." />
              <button type="submit" className="btn"><Send size={14} /> Send Turn</button>
            </form>

            {turnsLog.length > 0 && (
              <div className="doclist">
                {turnsLog.map((t, i) => (
                  <div key={i} className={t.red_flag_triggered ? 'notice error-box' : 'subbox'}>
                    <div>
                      <b>{t.speaker === 'caller' ? 'Caller' : 'InsuraCall AI'} ({t.language?.toUpperCase()}):</b> {t.speaker === 'caller' ? t.text : t.reply_text}
                    </div>
                    {t.intent && (
                      <div className="small muted" style={{ marginTop: 4 }}>
                        Intent: <code>{t.intent}</code> · Latency: {t.latency_ms} ms {t.voiceback_status ? `· VoiceBack: ${t.voiceback_status}` : ''}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="panel">
        <h3>Authorized Call History ({sessions.length})</h3>
        {!sessions.length ? (
          <p className="small muted">No InsuraCall sessions recorded yet.</p>
        ) : (
          <div className="doclist">
            {sessions.map((s) => (
              <div key={s.id} className="docrow">
                <div className="docicon"><PhoneCall size={16} /></div>
                <div>
                  <b>{s.is_local_pipeline_test ? 'Local Pipeline Test' : 'Inbound Call'} ({s.language.toUpperCase()}) · {s.status}</b>
                  <span>{stamp(s.started_at)} · {s.summary || `${(s.turns || []).length} turn(s)`}</span>
                </div>
                <span className={'badge ' + (s.auth_verified ? 'good' : 'neutral')}>{s.auth_verified ? 'PIN VERIFIED' : 'GUEST'}</span>
                <button type="button" className="icon-del" onClick={() => deleteSession(s.id)} title="Delete session"><Trash2 size={15} /></button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
