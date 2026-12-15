import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Compass, MapPin, Scale, ShieldAlert } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts';
import { fmt, request } from '../api';

export default function CareTwinView({ token, dash }) {
  const [inputs, setInputs] = useState({
    estimated_treatment_cost: 18000,
    household_budget: 4000,
    transport_cost_override: '',
    has_active_insurance: Boolean(dash?.policy),
    insurance_sum_insured: dash?.policy?.sum_insured || 500000,
    insurance_deductible: dash?.policy?.deductible || 5000,
    insurance_copay_pct: dash?.policy?.copay_pct || 10,
    scheme_likely_eligible: true,
    urgency_level: 'ROUTINE_PHC',
    is_emergency: false,
    state: dash?.profile?.state || 'Maharashtra',
    location_query: '',
    lat: null,
    lng: null,
  });
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  const runCompare = async (nextInputs = inputs) => {
    setBusy(true);
    try {
      const payload = {
        ...nextInputs,
        estimated_treatment_cost: Number(nextInputs.estimated_treatment_cost) || 15000,
        household_budget: Number(nextInputs.household_budget) || 0,
        transport_cost_override: nextInputs.transport_cost_override === '' ? null : Number(nextInputs.transport_cost_override),
        insurance_sum_insured: Number(nextInputs.insurance_sum_insured) || 0,
        insurance_deductible: Number(nextInputs.insurance_deductible) || 0,
        insurance_copay_pct: Number(nextInputs.insurance_copay_pct) || 0,
      };
      const out = await request('/api/caretwin/compare', { method: 'POST', body: JSON.stringify(payload) }, token);
      setResult(out);
    } catch {} finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    runCompare(inputs);
  }, [token]);

  const updateAndRun = (patch) => {
    const merged = { ...inputs, ...patch };
    setInputs(merged);
    runCompare(merged);
  };

  const shareLocationForDistance = () => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      updateAndRun({ lat: pos.coords.latitude, lng: pos.coords.longitude });
    });
  };

  const CHART_LABELS = {
    GOVT_PHC: 'Govt PHC',
    GOVT_CHC_DH: 'Govt CHC/DH',
    SCHEME_EMPANELLED_PRIVATE: 'Scheme Hosp.',
    PRIVATE_FACILITY: 'Private',
    TELECONSULTATION: 'Teleconsult',
  };
  const chartData = (result?.pathways || []).map((p) => ({
    name: CHART_LABELS[p.id] || p.id.replaceAll('_', ' ').slice(0, 14),
    'Net Out-of-Pocket': p.total_estimated_oop,
    'Scheme / Insurer Offset': p.potential_scheme_assistance + p.potential_insurance_coverage,
  }));

  return (
    <div className="stack-lg">
      <div className="sectionhead">
        <div className="section-icon"><Scale size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>CareTwin AI — Side-by-Side Pathway &amp; CareBarrier Simulator</h2>
          <p>Constraint-based comparison across public PHC/CHC, PM-JAY scheme hospitals, private facilities, and teleconsultation. Medical urgency always overrides cost.</p>
        </div>
        <button type="button" className="btn secondary" onClick={shareLocationForDistance}>
          <MapPin size={14} /> Use GPS for Travel Distance
        </button>
      </div>

      <div className="panel">
        <h3>Interactive What-If Controls</h3>
        <div className="inline-form">
          <div>
            <label style={{ marginTop: 0 }}>Est. Treatment Cost: <b>{fmt(inputs.estimated_treatment_cost)}</b></label>
            <input type="range" min="1000" max="200000" step="1000" value={inputs.estimated_treatment_cost} onChange={(e) => updateAndRun({ estimated_treatment_cost: Number(e.target.value) })} />
          </div>
          <div>
            <label style={{ marginTop: 0 }}>Household Budget: <b>{fmt(inputs.household_budget)}</b></label>
            <input type="range" min="500" max="100000" step="500" value={inputs.household_budget} onChange={(e) => updateAndRun({ household_budget: Number(e.target.value) })} />
          </div>
          <div>
            <label style={{ marginTop: 0 }}>Transport Cost Override (₹)</label>
            <input type="number" min="0" placeholder="Auto" value={inputs.transport_cost_override} onChange={(e) => updateAndRun({ transport_cost_override: e.target.value })} />
          </div>
          <div>
            <label style={{ marginTop: 0 }}>Village / City / PIN Code (InsuraMap)</label>
            <input placeholder="e.g., 413102 or Baramati" value={inputs.location_query} onChange={(e) => setInputs({ ...inputs, location_query: e.target.value })} onBlur={() => runCompare(inputs)} />
          </div>
          <div>
            <label style={{ marginTop: 0 }}>Clinical Urgency Level</label>
            <select
              value={inputs.is_emergency ? 'EMERGENCY_IMMEDIATE' : inputs.urgency_level}
              onChange={(e) => {
                const v = e.target.value;
                updateAndRun({ urgency_level: v, is_emergency: v === 'EMERGENCY_IMMEDIATE' });
              }}
            >
              <option value="ROUTINE_PHC">Routine / Mild</option>
              <option value="URGENT_TODAY">Urgent Today</option>
              <option value="EMERGENCY_IMMEDIATE">Emergency Immediate (Red Flag)</option>
            </select>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', alignItems: 'center' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, cursor: 'pointer' }}>
            <input type="checkbox" checked={inputs.scheme_likely_eligible} onChange={(e) => updateAndRun({ scheme_likely_eligible: e.target.checked })} style={{ width: 'auto' }} />
            <span>Eligible for PM-JAY / State Scheme</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, cursor: 'pointer' }}>
            <input type="checkbox" checked={inputs.has_active_insurance} onChange={(e) => updateAndRun({ has_active_insurance: e.target.checked })} style={{ width: 'auto' }} />
            <span>Active Private Health Insurance ({fmt(inputs.insurance_sum_insured)})</span>
          </label>
          {busy && <span className="small muted">Recalculating…</span>}
        </div>
      </div>

      {result?.urgency_override_applied && (
        <div className="notice error-box">
          <ShieldAlert size={18} />
          <span>{result.ranking_rationale}</span>
        </div>
      )}

      {result && !result.urgency_override_applied && (
        <div className="notice ok">
          <CheckCircle2 size={17} />
          <span><b>Transparent Ranking Rationale:</b> {result.ranking_rationale}</span>
        </div>
      )}

      {(result?.care_barriers || []).length > 0 && (
        <div className="panel">
          <h3>CareBarrier AI — Identified Accessibility Obstacles</h3>
          <div className="agent-grid">
            {result.care_barriers.map((b) => (
              <div key={b.code} className="agent-chip">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <b>{b.title}</b>
                  <span className={'badge ' + (b.severity === 'HIGH' ? 'bad' : b.severity === 'MEDIUM' ? 'warn' : 'neutral')}>{b.severity}</span>
                </div>
                <span className="small">{b.evidence}</span>
                <span className="small muted"><b>Mitigation:</b> {b.mitigation}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {chartData.length > 0 && (
        <div className="panel">
          <h3>Out-of-Pocket vs Coverage Offset Across Pathways</h3>
          <div style={{ height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e6edf0" />
                <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} />
                <Tooltip formatter={(v) => fmt(v)} />
                <Legend />
                <Bar dataKey="Net Out-of-Pocket" fill="#0b988d" radius={[6, 6, 0, 0]} />
                <Bar dataKey="Scheme / Insurer Offset" fill="#7966bd" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="insurer-grid">
        {(result?.pathways || []).map((p) => (
          <div key={p.id} className="insurer-card" style={p.recommended ? { borderColor: '#0b988d', background: '#f7fdfb' } : {}}>
            <div className="insurer-card-head">
              <div>
                <div className="insurer-name">Rank #{p.rank} · {p.data_source_status.replaceAll('_', ' ')}</div>
                <h4 className="plan-title">{p.name}</h4>
              </div>
              <div className="card-badges">
                {p.recommended && <span className="badge good">TOP MATCH</span>}
                <span className={'badge ' + (p.clinically_appropriate ? (p.within_budget ? 'good' : 'warn') : 'bad')}>
                  {!p.clinically_appropriate ? 'NOT ADVISED NOW' : p.within_budget ? 'WITHIN BUDGET' : 'FUNDING GAP'}
                </span>
              </div>
            </div>
            <p className="card-price-note">{p.appropriateness_note}</p>
            <div className="card-facts-grid">
              <div><span>Treatment Est.</span><b>{fmt(p.estimated_treatment_cost)}</b></div>
              <div><span>Transport Est.</span><b>{fmt(p.estimated_transport_cost)}</b></div>
              <div><span>Insurance / Scheme</span><b>{fmt(p.potential_insurance_coverage + p.potential_scheme_assistance)}</b></div>
              <div><span>Total Est. OOP</span><b>{fmt(p.total_estimated_oop)}</b></div>
              <div><span>Funding Gap</span><b>{fmt(p.funding_gap)}</b></div>
              <div>
                <span>Distance / Time</span>
                <b>{p.travel_distance_km !== null ? `${p.travel_distance_km} km (~${p.estimated_travel_minutes}m)` : 'Location not shared'}</b>
              </div>
            </div>
            <div className="small muted">{p.benefit_overlap_rule}</div>
            <div className="small"><b>Pros:</b> {p.advantages.join(' · ')}</div>
            <div className="small muted"><b>Limits:</b> {p.limitations.join(' · ')}</div>
          </div>
        ))}
      </div>

      {result?.capability_verification_note && (
        <p className="small muted"><b>InsuraMap Boundary ({result.insuramap_status}):</b> {result.capability_verification_note}</p>
      )}
      {result?.disclaimer && <p className="small muted">{result.disclaimer}</p>}
    </div>
  );
}
