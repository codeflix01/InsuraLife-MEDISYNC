import React, { useEffect, useState } from 'react';
import { Award, BarChart3, CheckCircle2, ClipboardCheck, Download, FileSpreadsheet, Send } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts';
import { apiUrl, request, stamp } from '../api';

const FEEDBACK_CRITERIA = [
  ['workflow_usefulness', 'Healthcare workflow usefulness'],
  ['medical_clarity', 'Medical information & disclaimer clarity'],
  ['voice_accessibility', 'Regional voice accessibility (HI/MR/TA)'],
  ['patient_safety', 'Patient safety & emergency red-flag escalation'],
  ['rural_usability', 'Rural usability & low-connectivity/offline fit'],
  ['asha_workflow', 'ASHA worker household & referral fit'],
  ['report_explanations', 'AI Medical Report Explainer accuracy'],
  ['affordability_assistance', 'CareTwin & InsuraFinance affordability clarity'],
  ['privacy_consent', 'Privacy, QR token revocation & consent'],
  ['overall_usability', 'Overall product readiness'],
];

export default function BenchmarksAndFeedbackView({ token, setNotice }) {
  const [tab, setTab] = useState('benchmarks'); // benchmarks | feedback
  const [bench, setBench] = useState(null);
  const [fbData, setFbData] = useState(null);
  const [ratings, setRatings] = useState(() => Object.fromEntries(FEEDBACK_CRITERIA.map(([k]) => [k, 4])));
  const [reviewerLabel, setReviewerLabel] = useState('');
  const [suggestions, setSuggestions] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);

  const loadAll = async () => {
    try {
      const [b, f] = await Promise.all([
        request('/api/benchmarks/latest', {}, token),
        request('/api/feedback', {}, token),
      ]);
      setBench(b);
      setFbData(f);
    } catch {}
  };

  useEffect(() => {
    loadAll();
  }, [token]);

  const downloadPdf = async (url, filename) => {
    const res = await fetch(apiUrl(url), { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) return;
    const blob = await res.blob();
    const u = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = u;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(u);
  };

  const submitFeedback = async (e) => {
    e.preventDefault();
    if (!consent) {
      setNotice('Please confirm reviewer consent before submitting feedback.');
      return;
    }
    setBusy(true);
    try {
      await request(
        '/api/feedback',
        {
          method: 'POST',
          body: JSON.stringify({
            reviewer_label: reviewerLabel || 'Internal Account Evaluation',
            consent_recorded: true,
            is_external_clinical_reviewer: false,
            ratings,
            suggestions,
          }),
        },
        token
      );
      setSuggestions('');
      setConsent(false);
      await loadAll();
      setNotice('Feedback recorded with verification status preserved honestly.');
    } catch (e2) {
      setNotice(e2.message || 'Could not submit feedback.');
    } finally {
      setBusy(false);
    }
  };

  const rf = bench?.red_flag_screening;
  const baselineChart = rf
    ? [
        {
          metric: 'Precision (%)',
          MEDISYNC: Math.round(rf.precision * 100),
          'English Keyword Baseline': Math.round((rf.baseline_english_keyword_only?.precision || 0) * 100),
        },
        {
          metric: 'Recall (%)',
          MEDISYNC: Math.round(rf.recall * 100),
          'English Keyword Baseline': Math.round((rf.baseline_english_keyword_only?.recall || 0) * 100),
        },
        {
          metric: 'F1 Score (%)',
          MEDISYNC: Math.round(rf.f1_score * 100),
          'English Keyword Baseline': Math.round((rf.baseline_english_keyword_only?.f1_score || 0) * 100),
        },
      ]
    : [];

  return (
    <div className="stack-lg">
      <div className="sectionhead">
        <div className="section-icon"><BarChart3 size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>Automated Benchmarks &amp; Clinician / ASHA Feedback</h2>
          <p>Reproducible software evaluation metrics (never fabricated or equated to clinical validation) plus structured external review workflow.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn secondary" onClick={() => downloadPdf('/api/benchmarks/pdf', 'medisync-evaluation-summary.pdf')}>
            <Download size={14} /> Benchmark PDF
          </button>
          <button type="button" className="btn secondary" onClick={() => downloadPdf('/api/feedback/questionnaire-pdf', 'medisync-clinician-feedback-questionnaire.pdf')}>
            <FileSpreadsheet size={14} /> Review Questionnaire PDF
          </button>
        </div>
      </div>

      <div className="segmented-bar">
        <button type="button" className={tab === 'benchmarks' ? 'active' : ''} onClick={() => setTab('benchmarks')}>
          Evaluation Benchmarks ({bench?.benchmark_version || 'v2'})
        </button>
        <button type="button" className={tab === 'feedback' ? 'active' : ''} onClick={() => setTab('feedback')}>
          Clinician &amp; ASHA Feedback ({fbData?.external_review_status || 'Awaiting external review'})
        </button>
      </div>

      {tab === 'benchmarks' && bench && (
        <>
          <div className="stats">
            <div className="statcard"><div className="muted small">Red-Flag Screening</div><div className="statvalue">{rf?.accuracy_pct}%</div><div className="small muted">F1: {rf?.f1_score} · {rf?.mean_latency_ms} ms</div></div>
            <div className="statcard"><div className="muted small">Multilingual Routing</div><div className="statvalue">{bench.voice_language_and_routing?.accuracy_pct}%</div><div className="small muted">{bench.voice_language_and_routing?.cases_tested} EN/HI/MR/TA cases</div></div>
            <div className="statcard"><div className="muted small">CareTwin &amp; CareBarrier</div><div className="statvalue">{bench.caretwin_affordability?.accuracy_pct}%</div><div className="small muted">Double-counting &amp; urgency guards</div></div>
            <div className="statcard"><div className="muted small">8-Agent Action Plan</div><div className="statvalue">{bench.unified_action_plan_8_agents?.latency_ms} ms</div><div className="small muted">p95 API: {bench.api_latency_ms?.p95} ms</div></div>
          </div>

          <div className="two-cols">
            <div className="panel">
              <h3>MEDISYNC vs. English Keyword-Only Baseline</h3>
              <div style={{ height: 220 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={baselineChart}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e6edf0" />
                    <XAxis dataKey="metric" tick={{ fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="MEDISYNC" fill="#0b988d" radius={[6, 6, 0, 0]} />
                    <Bar dataKey="English Keyword Baseline" fill="#94a3b8" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="panel">
              <h3>Detailed Suite Measurements</h3>
              <div className="details">
                <div><span>VoiceBack Comprehension</span><strong>{bench.voiceback_comprehension?.accuracy_pct}% ({bench.voiceback_comprehension?.correct}/{bench.voiceback_comprehension?.cases_tested})</strong></div>
                <div><span>Document OCR &amp; Forensics</span><strong>{bench.document_ocr_and_forensics?.all_status_checks_passed ? 'All 9 Passed' : 'Partial'} ({bench.document_ocr_and_forensics?.mean_latency_ms} ms)</strong></div>
                <div><span>Prompt Injection Blocked</span><strong>{bench.document_ocr_and_forensics?.prompt_injection_neutralized}</strong></div>
                <div><span>Offline Sync Dedup &amp; RBAC</span><strong>{bench.offline_sync_and_rbac?.offline_dedup_verified && bench.offline_sync_and_rbac?.rbac_isolation_verified ? 'Verified' : 'Check'}</strong></div>
                <div><span>Sample HI / MR Transcript WER</span><strong>HI: {bench.voice_language_and_routing?.sample_transcript_wer?.[0]?.wer} · MR: {bench.voice_language_and_routing?.sample_transcript_wer?.[1]?.wer}</strong></div>
              </div>
              <ul className="small muted" style={{ marginTop: 10, paddingLeft: 18 }}>
                {(bench.known_limitations || []).map((l, i) => <li key={i}>{l}</li>)}
              </ul>
            </div>
          </div>
        </>
      )}

      {tab === 'feedback' && (
        <div className="two-cols">
          <form className="panel" onSubmit={submitFeedback}>
            <div className="panelhead">
              <h3>Submit Structured Product Evaluation</h3>
              <span className="badge warn">{fbData?.external_review_status || 'Awaiting external review'}</span>
            </div>
            <p className="small muted">{fbData?.honesty_note}</p>
            <label style={{ marginTop: 0 }}>Reviewer Label / Role Context</label>
            <input value={reviewerLabel} onChange={(e) => setReviewerLabel(e.target.value)} placeholder="e.g., Internal QA / PHC Doctor Review" required />
            <div className="grid-form" style={{ marginTop: 10 }}>
              {FEEDBACK_CRITERIA.map(([key, label]) => (
                <div key={key}>
                  <label style={{ marginTop: 6 }}>{label} ({ratings[key]}/5)</label>
                  <select value={ratings[key]} onChange={(e) => setRatings({ ...ratings, [key]: Number(e.target.value) })}>
                    <option value={5}>5 - Excellent</option>
                    <option value={4}>4 - Good</option>
                    <option value={3}>3 - Adequate</option>
                    <option value={2}>2 - Needs Work</option>
                    <option value={1}>1 - Poor</option>
                  </select>
                </div>
              ))}
            </div>
            <label>Written Suggestions &amp; Safety Observations</label>
            <textarea rows={3} value={suggestions} onChange={(e) => setSuggestions(e.target.value)} placeholder="Record workflow improvements or clinical clarity notes..." />
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} style={{ width: 'auto' }} />
              <span>Reviewer consents to recording this anonymized product evaluation feedback</span>
            </label>
            <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}><Send size={15} /> Record Feedback</button>
          </form>

          <div className="panel">
            <h3>Recorded Feedback Log ({(fbData?.feedback_items || []).length})</h3>
            {!(fbData?.feedback_items || []).length ? (
              <div className="empty">
                <ClipboardCheck size={28} />
                <p>Status: <b>Awaiting external review</b>. Download the Review Questionnaire PDF above to share with doctors or ASHA workers.</p>
              </div>
            ) : (
              <div className="doclist">
                {fbData.feedback_items.map((item) => (
                  <div key={item.id} className="docrow">
                    <div className="docicon"><Award size={16} /></div>
                    <div>
                      <b>{item.reviewer_label} ({item.reviewer_role})</b>
                      <span>{stamp(item.created_at)} · {item.suggestions || 'Structured ratings saved'}</span>
                    </div>
                    <span className="badge warn">{item.verification_status.replaceAll('_', ' ')}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
