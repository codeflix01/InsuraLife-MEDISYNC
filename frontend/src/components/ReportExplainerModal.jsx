import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, FileText, Volume2, VolumeX, X } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { apiUrl, request, tag } from '../api';

const BCP47 = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN', ta: 'ta-IN' };

function fmtPct(raw) {
  const n = Number(raw || 0);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return Math.round(n > 1 ? Math.min(100, n) : n * 100);
}

export default function ReportExplainerModal({ docId, token, onClose }) {
  const [lang, setLang] = useState('en');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [speaking, setSpeaking] = useState(false);

  const load = async (selectedLang = lang) => {
    setLoading(true);
    setErr('');
    try {
      const res = await request(`/api/reports/${docId}/explain?language=${selectedLang}`, {}, token);
      setData(res);
    } catch (e) {
      setErr(e.message || 'Could not load medical report explanation.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(lang);
    return () => {
      try { window.speechSynthesis?.cancel(); } catch {}
    };
  }, [docId, lang]);

  const speak = () => {
    if (!data?.voice_explanation_script || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    if (speaking) {
      setSpeaking(false);
      return;
    }
    const u = new SpeechSynthesisUtterance(data.voice_explanation_script);
    u.lang = BCP47[lang] || 'en-IN';
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(u);
  };

  const downloadPdf = async () => {
    const res = await fetch(apiUrl(`/api/reports/${docId}/explain/pdf?language=${lang}`), {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `medisync-report-explanation-${docId.slice(0, 8)}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const chartData = (data?.parameters || [])
    .filter((p) => p.numeric_value !== null && p.numeric_value !== undefined)
    .slice(0, 8)
    .map((p) => ({ name: p.name.slice(0, 14), value: Number(p.numeric_value) }));

  return (
    <div className="handoff-backdrop" onClick={onClose}>
      <div className="handoff-modal" style={{ width: 'min(920px, 100%)' }} onClick={(e) => e.stopPropagation()}>
        <div className="panelhead">
          <div>
            <span className="kicker">AI MEDICAL REPORT EXPLAINER</span>
            <h3 style={{ marginTop: 4 }}>{data?.filename || 'Medical Report Explanation'}</h3>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <select value={lang} onChange={(e) => setLang(e.target.value)} style={{ width: 'auto', padding: '7px 10px' }}>
              <option value="en">English</option>
              <option value="hi">हिन्दी (Hindi)</option>
              <option value="mr">मराठी (Marathi)</option>
              <option value="ta">தமிழ் (Tamil)</option>
            </select>
            <button type="button" className="btn secondary" onClick={speak} disabled={!data}>
              {speaking ? <VolumeX size={14} /> : <Volume2 size={14} />} {speaking ? 'Stop' : 'Speak'}
            </button>
            <button type="button" className="btn secondary" onClick={downloadPdf} disabled={!data}>
              <Download size={14} /> PDF Summary
            </button>
            <button type="button" className="icon-btn" onClick={onClose} title="Close"><X size={16} /></button>
          </div>
        </div>

        {loading && <p className="small muted">Analyzing extracted values and lab reference ranges…</p>}
        {err && <div className="notice error-box"><AlertTriangle size={16} /> {err}</div>}

        {data && !loading && (
          <div className="stack-lg" style={{ gap: 14 }}>
            <div className="notice ok">
              <CheckCircle2 size={16} />
              <span>{data.summary_text}</span>
            </div>

            <div className="dti-strip" style={{ gridTemplateColumns: 'repeat(4, minmax(0, 1fr))' }}>
              <div><span>Extraction Confidence</span><b>{fmtPct(data.extraction_confidence)}%</b></div>
              <div><span>DTI Score</span><b>{data.dti_score ?? '—'}/100</b></div>
              <div><span>Out-of-Range Items</span><b>{data.out_of_range_count} / {data.parameters_count}</b></div>
              <div><span>Document Authenticity</span><b>{data.document_authenticity_status}</b></div>
            </div>

            {chartData.length > 0 && (
              <div style={{ height: 200 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e6edf0" />
                    <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Bar dataKey="value" fill="#0b988d" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Parameter</th>
                    <th>Value &amp; Unit</th>
                    <th>Lab Reference Range</th>
                    <th>Status</th>
                    <th>Explanation &amp; Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {(data.parameters || []).map((p, idx) => (
                    <tr key={idx}>
                      <td>
                        <b>{p.name}</b>
                        <div className="small muted">Conf: {fmtPct(p.extraction_confidence)}%</div>
                      </td>
                      <td><b>{p.original_value} {p.unit}</b></td>
                      <td className="small">{p.lab_reference_range}</td>
                      <td>
                        <span className={'badge ' + (p.out_of_range ? 'warn' : p.abnormal_flag === 'NORMAL' ? 'good' : tag(p.abnormal_flag))}>
                          {p.flag_localized}
                        </span>
                      </td>
                      <td className="small">
                        <div>{p.plain_explanation}</div>
                        {p.historical_comparison && <div className="muted" style={{ marginTop: 3 }}><b>Trend:</b> {p.historical_comparison}</div>}
                        <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>Source: {p.evidence_quote}</div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {data.medications_detected?.length > 0 && (
              <div className="subbox">
                <b>Medications / Prescription Lines Detected:</b>
                <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {data.medications_detected.map((m, i) => <li key={i} className="small">{m}</li>)}
                </ul>
              </div>
            )}

            <div className="subbox">
              <b>Questions to Discuss With Your Doctor:</b>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {(data.doctor_questions || []).map((q, i) => <li key={i} className="small">{q}</li>)}
              </ul>
            </div>

            <p className="small muted" style={{ margin: 0 }}>{data.disclaimer}</p>
          </div>
        )}
      </div>
    </div>
  );
}
