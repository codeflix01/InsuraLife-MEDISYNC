import React, { useEffect, useState } from 'react';
import { Activity, ArrowRight, CheckCircle2, Cpu, FileCheck2, Play, RefreshCw, ShieldCheck, Zap } from 'lucide-react';
import { apiUrl, request, stamp, tag } from '../api';

const AGENT_LABELS = {
  health_assessment_agent: '1. Health Assessment',
  medical_intelligence_agent: '2. Medical Intelligence',
  document_verification_agent: '3. Document Verification',
  emergency_response_agent: '4. Emergency Response',
  healthcare_connectivity_agent: '5. Connectivity',
  healthcare_affordability_agent: '6. Affordability',
  care_continuity_agent: '7. Care Continuity',
  multilingual_voice_agent: '8. Multilingual Voice',
};

export default function AgentExecutionDashboard({ token, setNotice }) {
  const [telemetry, setTelemetry] = useState(null);
  const [streaming, setStreaming] = useState(false);
  const [liveSteps, setLiveSteps] = useState([]);
  const [streamLang, setStreamLang] = useState('en');
  const [estBill, setEstBill] = useState(25000);
  const [selectedEvidence, setSelectedEvidence] = useState(null);

  const loadTelemetry = async () => {
    try {
      const data = await request('/api/agents/live-telemetry', {}, token);
      setTelemetry(data);
    } catch {}
  };

  useEffect(() => {
    loadTelemetry();
  }, [token]);

  const runLiveStream = async () => {
    setStreaming(true);
    setLiveSteps([]);
    try {
      const res = await fetch(apiUrl('/api/action-plan/stream'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ trigger_source: 'MANUAL', estimated_bill: Number(estBill) || 25000, language: streamLang }),
      });
      if (!res.ok || !res.body) throw new Error('Unable to start live agent stream.');
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split('\n\n');
        buf = parts.pop() || '';
        for (const chunk of parts) {
          const line = chunk.trim();
          if (!line.startsWith('data:')) continue;
          try {
            const ev = JSON.parse(line.slice(5).trim());
            if (ev.event === 'agent_step_completed') {
              setLiveSteps((prev) => [...prev, ev]);
            } else if (ev.event === 'plan_ready') {
              setNotice(`Live SSE pipeline finished in ${ev.total_ms} ms across 8 agents.`);
              await loadTelemetry();
            }
          } catch {}
        }
      }
    } catch (e) {
      setNotice(e.message || 'Live stream failed.');
    } finally {
      setStreaming(false);
    }
  };

  const latestTrace = telemetry?.recent_traces?.[0];
  const shownSteps = liveSteps.length
    ? liveSteps.map((s) => ({ name: s.agent, status: s.status, duration_ms: s.duration_ms, summary: s.summary }))
    : latestTrace?.steps || [];

  const stepMap = Object.fromEntries(shownSteps.map((s) => [s.name, s]));
  const conf = telemetry?.confidence_indicators || {};
  const fmtPct = (raw) => {
    const n = Number(raw || 0);
    if (!Number.isFinite(n) || n <= 0) return 0;
    return Math.round(n > 1 ? Math.min(100, n) : n * 100);
  };

  return (
    <div className="stack-lg">
      <div className="sectionhead">
        <div className="section-icon"><Cpu size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>Real-Time Evidence-Linked AI Execution Dashboard</h2>
          <p>Live Server-Sent Events (SSE) execution across 8 specialist agents, inter-agent dependency DAG, real latencies, and source evidence citations.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select value={streamLang} onChange={(e) => setStreamLang(e.target.value)} style={{ width: 'auto', padding: '8px 10px' }}>
            <option value="en">English</option>
            <option value="hi">Hindi</option>
            <option value="mr">Marathi</option>
            <option value="ta">Tamil</option>
          </select>
          <input type="number" min="500" value={estBill} onChange={(e) => setEstBill(e.target.value)} style={{ width: 110, padding: '8px 10px' }} title="Estimated Bill (₹)" />
          <button type="button" className="btn" disabled={streaming} onClick={runLiveStream}>
            <Play size={14} /> {streaming ? 'Streaming Agents…' : 'Run Live SSE Pipeline'}
          </button>
          <button type="button" className="btn secondary" onClick={loadTelemetry}><RefreshCw size={14} /></button>
        </div>
      </div>

      <div className="stats">
        <div className="statcard">
          <div className="muted small">Last Trace Status</div>
          <div className="statvalue">{latestTrace?.status || 'READY'}</div>
          <div className="small muted">Total latency: {latestTrace?.total_duration_ms ?? 0} ms</div>
        </div>
        <div className="statcard">
          <div className="muted small">OCR Extraction Confidence</div>
          <div className="statvalue">{conf.ocr_extraction_confidence != null ? `${fmtPct(conf.ocr_extraction_confidence)}%` : 'No Report'}</div>
          <div className="small muted">DTI Score: {conf.dti_score ?? '—'}/100</div>
        </div>
        <div className="statcard">
          <div className="muted small">Red-Flag Screening</div>
          <div className="statvalue">Deterministic</div>
          <div className="small muted">{conf.red_flag_screening || 'Rule-based safety gate'}</div>
        </div>
        <div className="statcard">
          <div className="muted small">VoiceBack Comprehension</div>
          <div className="statvalue">{conf.voiceback_last_score != null ? `${Math.round(conf.voiceback_last_score * 100)}%` : 'Not Run'}</div>
          <div className="small muted">Patient teach-back check</div>
        </div>
      </div>

      <div className="panel">
        <div className="panelhead">
          <h3>Agent Workflow Graph &amp; Real-Time Execution Status</h3>
          <span className="badge good">{streaming ? 'SSE STREAMING LIVE' : '8 COORDINATED AGENTS'}</span>
        </div>
        <div className="agent-grid">
          {Object.entries(AGENT_LABELS).map(([key, label]) => {
            const st = stepMap[key];
            const ok = st && (st.status === 'OK' || st.status === 'AWAITING_HUMAN_GATE');
            return (
              <div
                key={key}
                className="agent-chip"
                style={{
                  borderColor: ok ? '#0b988d' : '#dfe9ec',
                  background: ok ? '#eefaf7' : '#f9fdfd',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                  <b>{label}</b>
                  <span className={'badge ' + (ok ? 'good' : st?.status === 'FAILED' ? 'bad' : 'neutral')}>
                    {st?.status || 'STANDBY'}
                  </span>
                </div>
                <span className="small muted">
                  Latency: <b>{st ? `${st.duration_ms} ms` : '—'}</b>
                </span>
                {st?.summary && (
                  <code style={{ fontSize: 10.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: '#244b54' }}>
                    {JSON.stringify(st.summary)}
                  </code>
                )}
              </div>
            );
          })}
        </div>

        {(telemetry?.dag_edges || []).length > 0 && (
          <div className="subbox" style={{ marginTop: 14 }}>
            <b>Inter-Agent Handoff Dependencies:</b>
            <div className="chip-grid" style={{ marginTop: 8 }}>
              {telemetry.dag_edges.map((e, idx) => (
                <span key={idx} className="badge neutral" style={{ textTransform: 'none', fontSize: 11 }}>
                  {AGENT_LABELS[e.from] || e.from} <ArrowRight size={11} style={{ margin: '0 4px' }} /> {AGENT_LABELS[e.to] || e.to} ({e.label})
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="two-cols">
        <div className="panel">
          <h3>Supporting Evidence &amp; Verification Citations ({(telemetry?.evidence_links || []).length})</h3>
          {!(telemetry?.evidence_links || []).length ? (
            <p className="small muted">Upload a medical report or run a symptom assessment to inspect linked evidence.</p>
          ) : (
            <div className="doclist">
              {telemetry.evidence_links.map((ev) => (
                <div key={ev.id} className="docrow" style={{ cursor: 'pointer' }} onClick={() => setSelectedEvidence(ev)}>
                  <div className="docicon"><FileCheck2 size={16} /></div>
                  <div>
                    <b>[{ev.type}] {ev.label}</b>
                    <span>Status: {ev.verification_status} {ev.dti_score != null ? `· DTI ${ev.dti_score}/100` : ''}</span>
                  </div>
                  <span className={'badge ' + tag(ev.verification_status)}>{ev.verification_status}</span>
                </div>
              ))}
            </div>
          )}
          {selectedEvidence && (
            <div className="subbox" style={{ marginTop: 10 }}>
              <b>Selected Evidence Metadata:</b>
              <pre style={{ margin: '6px 0 0', fontSize: 11, whiteSpace: 'pre-wrap' }}>{JSON.stringify(selectedEvidence, null, 2)}</pre>
            </div>
          )}
        </div>

        <div className="panel">
          <h3>Execution Trace History ({(telemetry?.recent_traces || []).length})</h3>
          <p className="small muted">{telemetry?.privacy_guarantee}</p>
          <div className="doclist">
            {(telemetry?.recent_traces || []).slice(0, 6).map((tr) => (
              <div key={tr.trace_id} className="docrow">
                <div className="docicon"><Zap size={16} /></div>
                <div>
                  <b>{tr.trigger_event}</b>
                  <span>{stamp(tr.created_at)} · {tr.steps.length} steps · {tr.total_duration_ms} ms</span>
                </div>
                <span className={'badge ' + (tr.status === 'COMPLETED' ? 'good' : 'warn')}>{tr.status}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
