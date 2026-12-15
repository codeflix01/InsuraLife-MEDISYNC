import React, { useEffect, useState } from 'react';
import { CheckCircle2, ClipboardCheck, Plus, RefreshCw, Sparkles, Wifi, WifiOff } from 'lucide-react';
import { request, stamp } from '../api';
import { enqueueOfflineItem, getSyncQueue, listCachedKeysForUser, loadOfflineSnapshot, removeSyncedFromQueue, saveOfflineSnapshot } from '../offlineStore';

const DEMO_STAGES = [
  ['1. Speak in Marathi or Hindi', 'assistant', 'Test live microphone / regional voice query in Marathi or Hindi.'],
  ['2. Preliminary Symptom Assessment', 'assistant', 'Run structured triage with deterministic red-flag screening.'],
  ['3–5. Upload Report, OCR & DTI Verification', 'documents', 'Run RapidOCR ONNX + 8-axis offline verification + AI Report Explainer.'],
  ['6–7. CareBarrier & CareTwin Comparison', 'caretwin', 'Compare PHC, CHC, PM-JAY, private & teleconsultation with live sliders.'],
  ['8–9. InsuraFinance & Govt Schemes', 'finance', 'Simulate OOP affordability and inspect PM-JAY / MJPJAY / Jan Aushadhi options.'],
  ['10. VoiceBack Comprehension Check', 'assistant', 'Verify patient understanding in Marathi/Hindi via teach-back.'],
  ['11. Rural Health Passport & QR', 'passport', 'Generate revocable QR token (zero PHI embedded in QR).'],
  ['12. ASHA Worker Referral Review', 'careloop', 'Review referrals & CareLoop follow-ups (or sign in as ASHA Demo).'],
  ['13–14. Offline Access & Reconnect Sync', 'careloop', 'Queue an offline entry, inspect local vault, and sync cleanly on reconnect.'],
  ['15–16. Live Evidence-Linked Agent DAG', 'agents', 'Stream all 8 agents over SSE and inspect supporting citations.'],
];

export default function CareLoopAndDemoView({ token, userId, isOnline, simulatedOffline = false, setSimulatedOffline, setView, setNotice }) {
  const [careloop, setCareloop] = useState(null);
  const [queue, setQueue] = useState([]);
  const [cachedKeys, setCachedKeys] = useState(() => listCachedKeysForUser(userId));
  const [title, setTitle] = useState('');
  const [status, setStatus] = useState('IN_PROGRESS');
  const [nextAction, setNextAction] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [busy, setBusy] = useState(false);

  const refreshLoop = async () => {
    setQueue(await getSyncQueue(userId));
    setCachedKeys(listCachedKeysForUser(userId));
    if (!isOnline) {
      const cached = await loadOfflineSnapshot('careloop', userId);
      if (cached?.data) setCareloop(cached.data);
      return;
    }
    try {
      const data = await request('/api/careloop', {}, token);
      setCareloop(data);
      await saveOfflineSnapshot('careloop', data, userId);
      setCachedKeys(listCachedKeysForUser(userId));
    } catch {
      const cached = await loadOfflineSnapshot('careloop', userId);
      if (cached?.data) setCareloop(cached.data);
    }
  };

  useEffect(() => {
    refreshLoop();
  }, [token, isOnline]);

  const addCheckin = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    if (!isOnline) {
      const resQ = await enqueueOfflineItem(
        { type: 'careloop_checkin', title: title.trim(), status, next_action: nextAction, due_date: dueDate },
        userId
      );
      if (!resQ.queued) {
        setNotice(`Offline save blocked (${resQ.reason}). Enable encrypted offline vault in Settings first.`);
        return;
      }
      setQueue(await getSyncQueue(userId));
      setTitle('');
      setNextAction('');
      setNotice(`Offline mode: CareLoop check-in queued & encrypted (${resQ.offline_client_id}). Reconnect to sync.`);
      return;
    }
    setBusy(true);
    try {
      await request('/api/careloop/checkin', { method: 'POST', body: JSON.stringify({ title: title.trim(), status, next_action: nextAction, due_date: dueDate }) }, token);
      setTitle('');
      setNextAction('');
      await refreshLoop();
      setNotice('CareLoop follow-up check-in saved.');
    } catch (err) {
      setNotice(err.message || 'Could not save CareLoop entry.');
    } finally {
      setBusy(false);
    }
  };

  const syncNow = async () => {
    const items = await getSyncQueue(userId);
    if (!items.length) return;
    setBusy(true);
    try {
      const out = await request('/api/sync/batch', { method: 'POST', body: JSON.stringify({ items }) }, token);
      if (out?.synced) {
        await removeSyncedFromQueue(out.synced.map((s) => s.offline_client_id), userId);
        await refreshLoop();
        setNotice(`Synchronized ${out.synced.length} offline record(s) with duplicate prevention.`);
      }
    } catch (err) {
      setNotice(err.message || 'Sync failed — check connectivity.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack-lg">
      <div className="sectionhead">
        <div className="section-icon"><RefreshCw size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>CareLoop Continuity, Offline Sync &amp; Competition Demo Guide</h2>
          <p>Closed-loop follow-up tracking, patient-isolated offline vault &amp; reconnect sync, and the 16-stage end-to-end demo roadmap.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className={'badge ' + (isOnline ? 'good' : 'warn')}>
            {isOnline ? <><Wifi size={12} style={{ marginRight: 4 }} /> Online</> : <><WifiOff size={12} style={{ marginRight: 4 }} /> {simulatedOffline ? 'Simulated Offline' : 'Offline'}</>}
          </span>
          {setSimulatedOffline && (
            <button
              type="button"
              className="btn secondary"
              onClick={() => {
                const next = !simulatedOffline;
                setSimulatedOffline(next);
                setNotice(next ? 'Simulated Offline Test enabled — entries will queue locally.' : 'Reconnected to live backend — click Sync to flush queued entries.');
              }}
            >
              {simulatedOffline ? 'Reconnect Online' : 'Simulate Offline Mode'}
            </button>
          )}
          {queue.length > 0 && (
            <button type="button" className="btn" onClick={syncNow} disabled={busy || !isOnline}>
              <RefreshCw size={14} /> Sync {queue.length} Queued
            </button>
          )}
        </div>
      </div>

      <div className="two-cols">
        <div className="panel">
          <h3>Offline Vault &amp; Sync Verification</h3>
          <div className="details">
            <div><span>Connection Status</span><strong>{isOnline ? 'Connected (Live API + Local Vault)' : 'Offline (PWA Cache + Local Queue)'}</strong></div>
            <div><span>Patient-Isolated Cached Modules</span><strong>{cachedKeys.length ? cachedKeys.join(', ') : 'Visit Passport / Action Plan online to cache'}</strong></div>
            <div><span>Pending Offline Sync Queue</span><strong>{queue.length} item(s)</strong></div>
          </div>
          <div className="hint">
            <CheckCircle2 size={15} />
            <span>
              <b>Capability Boundary:</b> Dashboard shell, cached Health Passport, Emergency Card, Symptom Drafts, ASHA Visits &amp; CareLoop check-ins work in browser offline mode; RapidOCR ONNX requires the local FastAPI backend, and browser Web Speech STT uses browser speech services when online.
            </span>
          </div>
        </div>

        <form className="panel" onSubmit={addCheckin}>
          <h3>Log CareLoop Follow-Up Check-in</h3>
          <label style={{ marginTop: 0 }}>Follow-up / Referral Milestone</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g., Visit Mulshi PHC for Hb repeat test" required />
          <div className="inline-form">
            <div>
              <label>Loop Status</label>
              <select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="OPEN">OPEN</option>
                <option value="IN_PROGRESS">IN PROGRESS</option>
                <option value="FOLLOWUP_DUE">FOLLOW-UP DUE</option>
                <option value="CLOSED">CLOSED</option>
              </select>
            </div>
            <div>
              <label>Due Date</label>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </div>
          </div>
          <label>Next Action</label>
          <input value={nextAction} onChange={(e) => setNextAction(e.target.value)} placeholder="Carry Health Passport QR & Jan Aushadhi prescription" />
          <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}>
            <Plus size={15} /> {isOnline ? 'Save CareLoop Check-in' : 'Queue Check-in Offline'}
          </button>
        </form>
      </div>

      <div className="panel">
        <h3>Active CareLoop Items ({(careloop?.careloop_events || []).length + (careloop?.referrals || []).length + (careloop?.appointments || []).length})</h3>
        <div className="doclist">
          {(careloop?.careloop_events || []).map((ev) => (
            <div key={ev.id} className="docrow">
              <div className="docicon"><ClipboardCheck size={16} /></div>
              <div>
                <b>{ev.title}</b>
                <span>{ev.next_action || 'Follow-up tracked'} {ev.due_date ? `· Due ${ev.due_date}` : ''} {ev.offline_client_id ? '· Synced from offline' : ''}</span>
              </div>
              <span className={'badge ' + (ev.status === 'CLOSED' ? 'good' : 'warn')}>{ev.status}</span>
            </div>
          ))}
          {(careloop?.appointments || []).map((ap) => (
            <div key={ap.id} className="docrow">
              <div className="docicon"><ClipboardCheck size={16} /></div>
              <div>
                <b>Appointment: {ap.facility_name}</b>
                <span>Date: {ap.requested_date}</span>
              </div>
              <span className="badge neutral">{ap.status}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="panel highlight-panel">
        <div className="panelhead">
          <h3><Sparkles size={17} style={{ verticalAlign: 'middle' }} /> 16-Stage Flagship Competition Demonstration Roadmap</h3>
          <span className="badge good">ALL REAL BACKEND EXECUTION</span>
        </div>
        <div className="agent-grid">
          {DEMO_STAGES.map(([titleTxt, targetView, desc]) => (
            <div key={titleTxt} className="agent-chip" style={{ justifyContent: 'space-between' }}>
              <div>
                <b>{titleTxt}</b>
                <div className="small muted" style={{ marginTop: 4 }}>{desc}</div>
              </div>
              <button type="button" className="textbtn" style={{ textAlign: 'left', marginTop: 8, padding: 0 }} onClick={() => setView(targetView)}>
                Open Module →
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
