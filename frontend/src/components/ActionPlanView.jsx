import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Download,
  Edit3,
  FileCheck2,
  HeartPulse,
  Hospital,
  Save,
  ShieldCheck,
  Sparkles,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { apiUrl, fmt, request, stamp, tag } from '../api';
import { loadOfflineSnapshot, saveOfflineSnapshot } from '../offlineStore';

const BCP47 = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN', ta: 'ta-IN' };

export default function ActionPlanView({ token, dash, setView, setNotice }) {
  const [plans, setPlans] = useState([]);
  const [activePlan, setActivePlan] = useState(null);
  const [language, setLanguage] = useState('en');
  const [estBill, setEstBill] = useState(25000);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [notes, setNotes] = useState('');
  const [selectedFacility, setSelectedFacility] = useState('');
  const [speaking, setSpeaking] = useState(false);

  const loadPlans = async () => {
    try {
      const data = await request('/api/action-plan', {}, token);
      const list = data.action_plans || [];
      setPlans(list);
      await saveOfflineSnapshot('action_plans', list);
      if (list.length) {
        setActivePlan(list[0]);
        setNotes(list[0].user_edits?.patient_notes || '');
        setSelectedFacility(list[0].user_edits?.selected_facility || '');
      }
    } catch {
      const cached = await loadOfflineSnapshot('action_plans');
      if (cached?.data?.length) {
        setPlans(cached.data);
        setActivePlan(cached.data[0]);
      }
    }
  };

  useEffect(() => {
    loadPlans();
    return () => {
      try { window.speechSynthesis?.cancel(); } catch {}
    };
  }, [token]);

  const generatePlan = async () => {
    setBusy(true);
    try {
      const out = await request(
        '/api/action-plan/generate',
        {
          method: 'POST',
          body: JSON.stringify({
            trigger_source: 'MANUAL',
            estimated_bill: Number(estBill) || 25000,
            language,
          }),
        },
        token
      );
      setActivePlan(out);
      setPlans((p) => [out, ...p]);
      await saveOfflineSnapshot('action_plans', [out, ...plans]);
      setNotice('Unified Healthcare Action Plan generated across all 8 MEDISYNC specialist agents.');
    } catch (e) {
      setNotice(e.message || 'Failed to generate action plan.');
    } finally {
      setBusy(false);
    }
  };

  const saveEdits = async () => {
    if (!activePlan) return;
    setBusy(true);
    try {
      const res = await request(
        `/api/action-plan/${activePlan.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ patient_notes: notes, selected_facility: selectedFacility, custom_questions: [] }),
        },
        token
      );
      setActivePlan({ ...activePlan, user_edits: res.user_edits });
      setEditing(false);
      setNotice('Action Plan notes saved.');
    } finally {
      setBusy(false);
    }
  };

  const downloadPdf = async () => {
    if (!activePlan) return;
    const res = await fetch(apiUrl(`/api/action-plan/${activePlan.id}/pdf`), {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `medisync-action-plan-${activePlan.id.slice(0, 8)}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const speakPlan = () => {
    if (!activePlan?.plan?.voice_summary_script || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    if (speaking) {
      setSpeaking(false);
      return;
    }
    const u = new SpeechSynthesisUtterance(activePlan.plan.voice_summary_script);
    u.lang = BCP47[activePlan.plan.language || language] || 'en-IN';
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(u);
  };

  const p = activePlan?.plan;
  const urg = p?.preliminary_urgency_assessment;
  const aff = p?.affordability_and_schemes;
  const fac = p?.recommended_healthcare_facility;
  const docVer = p?.document_verification_status;
  const trace = p?.agent_trace;

  return (
    <div className="panel highlight-panel">
      <div className="panelhead">
        <div>
          <span className="kicker">FLAGSHIP INNOVATION · 8-AGENT COORDINATION</span>
          <h3 style={{ marginTop: 4 }}>Unified Healthcare Action Plan</h3>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select aria-label="Action Plan Language" value={language} onChange={(e) => setLanguage(e.target.value)} style={{ width: 'auto', padding: '8px 10px' }}>
            <option value="en">English</option>
            <option value="hi">हिन्दी (Hindi)</option>
            <option value="mr">मराठी (Marathi)</option>
            <option value="ta">தமிழ் (Tamil)</option>
          </select>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, margin: 0, fontSize: 12, fontWeight: 600 }}>
            <span>Est. Bill (INR ₹):</span>
            <input
              type="number"
              min="500"
              step="500"
              aria-label="Estimated Treatment Bill in INR"
              value={estBill}
              onChange={(e) => setEstBill(e.target.value)}
              title="Estimated healthcare treatment bill in Indian Rupees (INR)"
              style={{ width: 115, padding: '8px 10px' }}
            />
          </label>
          <button type="button" className="btn" disabled={busy} onClick={generatePlan}>
            <Sparkles size={15} /> {busy ? 'Coordinating Agents…' : 'Generate Unified Plan'}
          </button>
        </div>
      </div>

      {!p ? (
        <div className="empty" style={{ padding: '24px 12px' }}>
          <HeartPulse size={28} />
          <p>
            Click <b>Generate Unified Plan</b> to coordinate symptom triage, medical report findings, document verification,
            facility guidance, insurance cover, and PM-JAY/state government schemes into one actionable care roadmap.
          </p>
        </div>
      ) : (
        <div className="stack-lg" style={{ gap: 14 }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <BadgeLabel kind={urg?.is_emergency ? 'bad' : 'good'}>
                {urg?.urgency_level?.replaceAll('_', ' ')}
              </BadgeLabel>
              <BadgeLabel kind={tag(docVer?.status || 'PRELIMINARY')}>
                Doc: {(docVer?.status || 'NO_REPORT').replaceAll('_', ' ')}
              </BadgeLabel>
              <span className="small muted">Generated {stamp(activePlan.created_at)}</span>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="btn secondary" onClick={speakPlan}>
                {speaking ? <VolumeX size={14} /> : <Volume2 size={14} />} {speaking ? 'Stop Voice' : 'Listen'}
              </button>
              <button type="button" className="btn secondary" onClick={() => setEditing((v) => !v)}>
                <Edit3 size={14} /> {editing ? 'Cancel Edit' : 'Add Patient Notes'}
              </button>
              <button type="button" className="btn secondary" onClick={downloadPdf}>
                <Download size={14} /> Export PDF
              </button>
              <button type="button" className="btn secondary" onClick={() => setView('passport')}>
                Share via QR Passport
              </button>
            </div>
          </div>

          {urg?.is_emergency && (
            <div className="notice error-box">
              <AlertTriangle size={18} />
              <span><b>Emergency Warning Signs Detected:</b> {urg.guidance}</span>
              <button type="button" className="btn" style={{ background: '#c95757', borderColor: '#c95757' }} onClick={() => setView('emergency')}>
                Open SOS (108/112)
              </button>
            </div>
          )}

          <div className="two-cols" style={{ gap: 14 }}>
            <div className="subbox">
              <b>1. Triage &amp; Recommended Care Point</b>
              <p className="small" style={{ marginTop: 6 }}>{urg?.guidance}</p>
              <div className="small muted">
                <Hospital size={13} style={{ verticalAlign: 'middle' }} /> <b>Facility:</b> {fac?.recommended_facility_type} ({fac?.recommended_professional})
              </div>
              {fac?.nearby_facilities?.[0] && (
                <div className="small muted" style={{ marginTop: 4 }}>
                  <b>Nearest Reference:</b> {fac.nearby_facilities[0].name} ({fac.nearby_facilities[0].district})
                </div>
              )}
            </div>

            <div className="subbox">
              <b>2. Report Findings &amp; Verification Status</b>
              {p.medical_report_findings ? (
                <>
                  <p className="small" style={{ marginTop: 6 }}>{p.medical_report_findings.summary_text}</p>
                  <div className="small muted">{docVer?.authenticity_note}</div>
                </>
              ) : (
                <p className="small muted" style={{ marginTop: 6 }}>
                  No lab report attached yet. Upload a report to populate parameter-level explanations and DTI.
                </p>
              )}
            </div>
          </div>

          <div className="two-cols" style={{ gap: 14 }}>
            <div className="subbox">
              <b>3. Affordability &amp; Government Schemes</b>
              <div className="small" style={{ marginTop: 6 }}>
                Est. Episode Cost: <b>{fmt(aff?.estimated_expense_inr)}</b> · Est. Insurance Cover: <b>{fmt(aff?.potential_insurance_coverage_inr)}</b> · Est. OOP (pre-scheme): <b>{fmt(aff?.estimated_out_of_pocket_without_govt_scheme_inr)}</b>
              </div>
              <p className="small muted" style={{ marginTop: 4 }}>{aff?.insurance_note}</p>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 12 }}>
                {(aff?.relevant_schemes || []).map((s) => (
                  <li key={s.id}>
                    <b>{s.name}</b> — {s.preliminary_eligibility.replaceAll('_', ' ')} (verified {s.last_verified})
                  </li>
                ))}
              </ul>
            </div>

            <div className="subbox">
              <b>4. Questions for Your Doctor &amp; Follow-up</b>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 12 }}>
                {(p.questions_for_doctor || []).slice(0, 3).map((q, idx) => (
                  <li key={idx}>{q}</li>
                ))}
              </ul>
              <div className="small muted" style={{ marginTop: 6 }}>
                <b>Next:</b> {(p.follow_up_actions || [])[0]}
              </div>
            </div>
          </div>

          {editing && (
            <div className="subbox" style={{ background: '#fff' }}>
              <label style={{ marginTop: 0 }}>Preferred PHC / Hospital</label>
              <input value={selectedFacility} onChange={(e) => setSelectedFacility(e.target.value)} placeholder="e.g., Mulshi PHC" />
              <label>Personal Questions / Notes for Doctor</label>
              <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Add notes to include in exported PDF..." />
              <button type="button" className="btn" style={{ marginTop: 10 }} disabled={busy} onClick={saveEdits}>
                <Save size={14} /> Save Notes
              </button>
            </div>
          )}

          {activePlan.user_edits?.patient_notes && !editing && (
            <div className="hint" style={{ marginTop: 0 }}>
              <CheckCircle2 size={15} />
              <span><b>Saved Patient Note:</b> {activePlan.user_edits.patient_notes}</span>
            </div>
          )}

          {trace?.steps?.length > 0 && (
            <details>
              <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 800, color: '#0e7a72' }}>
                Multi-Agent Execution Trace ({trace.steps.length} agents executed · Trace {trace.trace_id.slice(0, 8)})
              </summary>
              <div className="agent-grid" style={{ marginTop: 10 }}>
                {trace.steps.map((st, idx) => (
                  <div key={idx} className="agent-chip">
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <b>{st.name.replaceAll('_', ' ')}</b>
                      <span className="small muted">{st.duration_ms} ms</span>
                    </div>
                    <span>Status: {st.status}</span>
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function BadgeLabel({ children, kind = 'neutral' }) {
  return <span className={'badge ' + kind}>{children}</span>;
}
