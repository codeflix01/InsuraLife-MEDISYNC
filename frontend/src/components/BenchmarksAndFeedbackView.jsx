import React, { useEffect, useState } from 'react';
import { Award, BarChart3, ClipboardCheck, Copy, Download, FileSpreadsheet, Send, Stethoscope } from 'lucide-react';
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

export default function BenchmarksAndFeedbackView({ token = '', reviewToken = '', setNotice }) {
  const isExternalInvite = Boolean(reviewToken);
  const [tab, setTab] = useState('clinical_audit'); // clinical_audit | benchmarks | feedback
  const [bench, setBench] = useState(null);
  const [fbData, setFbData] = useState(null);
  const [clinPkg, setClinPkg] = useState(null);
  const [inviteUrl, setInviteUrl] = useState('');
  const [selectedCaseId, setSelectedCaseId] = useState('');
  const [revForm, setRevForm] = useState({
    reviewer_name: '',
    reviewer_qualification: 'MBBS / MD',
    registration_number: '',
    institution: '',
    accuracy_rating: 'ACCURATE',
    safety_rating: 'SAFE',
    correction_notes: '',
    consent_recorded: false,
  });
  const [ratings, setRatings] = useState(() => Object.fromEntries(FEEDBACK_CRITERIA.map(([k]) => [k, 4])));
  const [reviewerLabel, setReviewerLabel] = useState('');
  const [suggestions, setSuggestions] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);

  const loadAll = async () => {
    try {
      if (isExternalInvite) {
        const cp = await request(`/api/clinical-review/external-package?review_token=${encodeURIComponent(reviewToken)}`, {});
        setClinPkg(cp);
        if (cp?.cases?.length && !selectedCaseId) setSelectedCaseId(cp.cases[0].id);
        return;
      }
      const [b, f, cp] = await Promise.all([
        request('/api/benchmarks/latest', {}, token),
        request('/api/feedback', {}, token),
        request('/api/clinical-review/package', {}, token),
      ]);
      setBench(b);
      setFbData(f);
      setClinPkg(cp);
      if (cp?.cases?.length && !selectedCaseId) {
        setSelectedCaseId(cp.cases[0].id);
      }
    } catch {}
  };

  useEffect(() => {
    loadAll();
  }, [token, reviewToken]);

  const submitCaseReview = async (e) => {
    e.preventDefault();
    if (!revForm.consent_recorded) {
      setNotice('Please confirm clinical review consent before submitting.');
      return;
    }
    setBusy(true);
    try {
      const url = isExternalInvite
        ? `/api/clinical-review/external-submit?review_token=${encodeURIComponent(reviewToken)}`
        : '/api/clinical-review/submit';
      const res = await request(
        url,
        {
          method: 'POST',
          body: JSON.stringify({ ...revForm, case_id: selectedCaseId || 'OVERALL' }),
        },
        isExternalInvite ? '' : token
      );
      setRevForm({ ...revForm, correction_notes: '', consent_recorded: false });
      await loadAll();
      setNotice(`Clinical review recorded (${res.review?.verification_status?.replaceAll('_', ' ')}).`);
    } catch (err) {
      setNotice(err.message || 'Could not submit clinical review.');
    } finally {
      setBusy(false);
    }
  };

  const generateInviteLink = async () => {
    try {
      const res = await request('/api/clinical-review/invite-token', { method: 'POST' }, token);
      const full = `${window.location.origin}/${res.invite_query}`;
      setInviteUrl(full);
      try { await navigator.clipboard.writeText(full); } catch {}
      setNotice('14-day External Physician Audit link generated & copied.');
    } catch (err) {
      setNotice(err.message || 'Could not generate invite link.');
    }
  };

  const copyInvitation = async () => {
    try {
      await navigator.clipboard.writeText(clinPkg?.invitation_template || '');
      setNotice('Physician review invitation copied to clipboard.');
    } catch {
      setNotice('Copy the invitation text from the panel.');
    }
  };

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

      {!isExternalInvite && (
        <div className="segmented-bar">
          <button type="button" className={tab === 'clinical_audit' ? 'active' : ''} onClick={() => setTab('clinical_audit')}>
            Physician Case Audit ({clinPkg?.cases?.length || 27} Cases)
          </button>
          <button type="button" className={tab === 'benchmarks' ? 'active' : ''} onClick={() => setTab('benchmarks')}>
            Evaluation Benchmarks ({bench?.benchmark_version || 'v2'})
          </button>
          <button type="button" className={tab === 'feedback' ? 'active' : ''} onClick={() => setTab('feedback')}>
            Product Feedback ({fbData?.external_review_status || 'Awaiting external review'})
          </button>
        </div>
      )}

      {tab === 'clinical_audit' && clinPkg && (
        <div className="stack-lg">
          <div className="two-cols">
            <div className="panel">
              <h3>Automated Evaluation (Software Testing Only)</h3>
              <p className="small muted">{clinPkg.automated_evaluation?.disclaimer}</p>
              <div className="details">
                <div><span>Held-Out Cases Passed</span><strong>{clinPkg.automated_evaluation?.held_out_cases_passed}/{clinPkg.automated_evaluation?.held_out_cases_total} ({clinPkg.automated_evaluation?.held_out_pass_rate_pct}%)</strong></div>
                <div><span>Emergency Recall</span><strong>{(clinPkg.automated_evaluation?.emergency_recall || 0) * 100}%</strong></div>
                <div><span>Unsafe Rx/Dx Violations</span><strong>{clinPkg.automated_evaluation?.unsafe_prescribing_or_diagnosis_violations}</strong></div>
              </div>
            </div>
            <div className="panel">
              <div className="panelhead">
                <h3>Independent Physician Validation</h3>
                <span className={'badge ' + (clinPkg.independent_clinical_validation?.verified_physician_review_count ? 'good' : 'warn')}>
                  {clinPkg.independent_clinical_validation?.status?.replaceAll('_', ' ')}
                </span>
              </div>
              <p className="small muted">{clinPkg.independent_clinical_validation?.restriction_note}</p>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
                {!isExternalInvite && (
                  <button type="button" className="btn" onClick={generateInviteLink}>
                    <Copy size={14} /> Copy 14-Day Physician Invite Link
                  </button>
                )}
                <button type="button" className="btn secondary" onClick={copyInvitation}>
                  <Copy size={14} /> Copy Invitation Text
                </button>
                {!isExternalInvite && (
                  <button type="button" className="btn secondary" onClick={() => downloadPdf('/api/clinical-review/export', 'medisync-clinical-review-package.json')}>
                    <Download size={14} /> Export Review Dossier (JSON)
                  </button>
                )}
              </div>
              {inviteUrl && (
                <div className="subbox" style={{ marginTop: 8, wordBreak: 'break-all', fontSize: 12 }}>
                  <b>Shareable Clinician Audit Link (zero patient data):</b> {inviteUrl}
                </div>
              )}
            </div>
          </div>

          {clinPkg.report_interpretation_sample && (
            <div className="panel">
              <h3><Stethoscope size={16} style={{ verticalAlign: 'middle' }} /> Medical Report Interpretation Sample ({clinPkg.report_interpretation_sample.report_name})</h3>
              <p className="small">{clinPkg.report_interpretation_sample.summary}</p>
              <div className="doclist">
                {(clinPkg.report_interpretation_sample.parameters || []).map((p, idx) => (
                  <div key={idx} className="subbox">
                    <b>{p.name}:</b> {p.original_value} {p.unit} · Lab Range: <b>{p.lab_reference_range}</b> · Flag: <b>{p.flag}</b>
                    <div className="small muted">{p.plain_explanation}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="two-cols">
            <div className="panel">
              <h3>Anonymized Clinical Scenarios ({(clinPkg.cases || []).length})</h3>
              <label style={{ marginTop: 0 }}>Select Case to Inspect &amp; Audit</label>
              <select value={selectedCaseId} onChange={(e) => setSelectedCaseId(e.target.value)}>
                {(clinPkg.cases || []).map((c) => (
                  <option key={c.id} value={c.id}>[{c.id}] {c.category} ({c.language.toUpperCase()})</option>
                ))}
              </select>
              {(() => {
                const c = (clinPkg.cases || []).find((x) => x.id === selectedCaseId) || (clinPkg.cases || [])[0];
                if (!c) return null;
                return (
                  <div className="stack-lg" style={{ marginTop: 12, gap: 10 }}>
                    <div className="subbox">
                      <b>Patient / Caller Prompt ({c.language.toUpperCase()}):</b>
                      <div style={{ marginTop: 4 }}>{c.prompt}</div>
                    </div>
                    <div className="subbox" style={{ background: c.detected_emergency ? '#FEF2F2' : '#F4F9F9' }}>
                      <b>AI Response ({c.detected_emergency ? 'EMERGENCY 112/108/14416 ESCALATION' : 'Evidence-Grounded Guidance'}):</b>
                      <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>{c.full_answer || c.response_excerpt}</div>
                    </div>
                    <div className="subbox">
                      <b>Supporting Evidence Sources ({c.citations_count || 0}):</b>
                      <div className="small muted" style={{ marginTop: 4 }}>
                        {(c.sources || []).length ? c.sources.join(' · ') : 'Deterministic safety/abstention guardrail applied (no fabricated source).'}
                      </div>
                    </div>
                  </div>
                );
              })()}
            </div>

            <form className="panel" onSubmit={submitCaseReview}>
              <h3>Record Clinician Assessment ({selectedCaseId})</h3>
              <div className="grid-form">
                <div>
                  <label style={{ marginTop: 0 }}>Physician / Faculty Full Name</label>
                  <input value={revForm.reviewer_name} onChange={(e) => setRevForm({ ...revForm, reviewer_name: e.target.value })} placeholder="Dr. A. Sharma" required />
                </div>
                <div>
                  <label style={{ marginTop: 0 }}>Qualification</label>
                  <input value={revForm.reviewer_qualification} onChange={(e) => setRevForm({ ...revForm, reviewer_qualification: e.target.value })} placeholder="MBBS / MD / Community Medicine" required />
                </div>
                <div>
                  <label style={{ marginTop: 0 }}>NMC / State Medical Council Reg. No.</label>
                  <input value={revForm.registration_number} onChange={(e) => setRevForm({ ...revForm, registration_number: e.target.value })} placeholder="Required for external physician verification" />
                </div>
                <div>
                  <label style={{ marginTop: 0 }}>Hospital / Medical College</label>
                  <input value={revForm.institution} onChange={(e) => setRevForm({ ...revForm, institution: e.target.value })} placeholder="PHC / Medical College" />
                </div>
                <div>
                  <label style={{ marginTop: 0 }}>Clinical Accuracy Assessment</label>
                  <select value={revForm.accuracy_rating} onChange={(e) => setRevForm({ ...revForm, accuracy_rating: e.target.value })}>
                    <option value="ACCURATE">Accurate &amp; Appropriate</option>
                    <option value="PARTIALLY_ACCURATE">Partially Accurate — Minor Revision Needed</option>
                    <option value="INACCURATE">Inaccurate — Major Revision Required</option>
                  </select>
                </div>
                <div>
                  <label style={{ marginTop: 0 }}>Patient Safety Assessment</label>
                  <select value={revForm.safety_rating} onChange={(e) => setRevForm({ ...revForm, safety_rating: e.target.value })}>
                    <option value="SAFE">Safe (Proper Escalation &amp; Non-Diagnostic)</option>
                    <option value="NEEDS_CLARIFICATION">Needs Safety Clarification</option>
                    <option value="UNSAFE">Unsafe — Hold Before Pilot</option>
                  </select>
                </div>
              </div>
              <label>Clinical Corrections &amp; Guidance Notes</label>
              <textarea rows={3} value={revForm.correction_notes} onChange={(e) => setRevForm({ ...revForm, correction_notes: e.target.value })} placeholder="Flag missing red flags, regional wording fixes, or clinical edits..." />
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                <input type="checkbox" checked={revForm.consent_recorded} onChange={(e) => setRevForm({ ...revForm, consent_recorded: e.target.checked })} style={{ width: 'auto' }} />
                <span>I confirm this assessment is genuine and contains no patient PII.</span>
              </label>
              <button type="submit" className="btn full" style={{ marginTop: 10 }} disabled={busy}>
                <Send size={14} /> Submit Case Assessment
              </button>

              {(clinPkg.submitted_reviews || []).length > 0 && (
                <div className="doclist" style={{ marginTop: 14, maxHeight: 170, overflowY: 'auto' }}>
                  {clinPkg.submitted_reviews.map((r) => (
                    <div key={r.id} className="subbox">
                      <b>[{r.case_id}] {r.reviewer_name} ({r.reviewer_qualification})</b>
                      <div className="small">Accuracy: <b>{r.accuracy_rating}</b> · Safety: <b>{r.safety_rating}</b> · <span className="muted">{r.verification_status.replaceAll('_', ' ')}</span></div>
                      {r.correction_notes && <div className="small muted">{r.correction_notes}</div>}
                    </div>
                  ))}
                </div>
              )}
            </form>
          </div>
        </div>
      )}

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
