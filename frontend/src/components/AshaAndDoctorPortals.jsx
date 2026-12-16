import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, ClipboardList, Download, Plus, QrCode, RefreshCw, Stethoscope, Users, WifiOff } from 'lucide-react';
import { apiUrl, request, stamp } from '../api';
import { enqueueOfflineItem, getSyncQueue, removeSyncedFromQueue } from '../offlineStore';

export function AshaPortal({ token, busy, run, setNotice }) {
  const [data, setData] = useState(null);
  const [queue, setQueue] = useState([]);
  const [hhForm, setHhForm] = useState({
    head_name: '',
    village_or_ward: '',
    block_district: 'Mulshi, Pune',
    phone: '',
    consent_recorded: true,
    maternal_child_flag: false,
    maternal_child_notes: '',
    risk_priority: 'MEDIUM',
    next_followup_date: '',
  });
  const [visitForm, setVisitForm] = useState({
    household_id: '',
    visit_type: 'FOLLOWUP',
    symptoms_notes: '',
    referral_needed: false,
    referral_facility: 'Baramati Community Health Centre (CHC)',
  });

  const load = async () => {
    try {
      const q = await getSyncQueue();
      setQueue(q.filter((i) => i.type === 'asha_visit'));
      const res = await request('/api/asha/dashboard', {}, token);
      setData(res);
      if (!visitForm.household_id && res.households?.length) {
        setVisitForm((v) => ({ ...v, household_id: res.households[0].id }));
      }
    } catch {}
  };

  useEffect(() => {
    load();
  }, [token]);

  const registerHousehold = async (e) => {
    e.preventDefault();
    const out = await run(() => request('/api/asha/households', { method: 'POST', body: JSON.stringify(hhForm) }, token));
    if (out) {
      setHhForm({ ...hhForm, head_name: '', village_or_ward: '', phone: '', maternal_child_notes: '' });
      await load();
      setNotice('Consent-backed household registered in ASHA worklist.');
    }
  };

  const logVisit = async (e) => {
    e.preventDefault();
    if (!navigator.onLine) {
      const resQ = await enqueueOfflineItem({ type: 'asha_visit', ...visitForm, visit_date: new Date().toISOString().slice(0, 10) });
      if (!resQ.queued) {
        setNotice(`Offline save blocked: ${resQ.reason}. Enable encrypted offline vault in Settings first.`);
        return;
      }
      setQueue((await getSyncQueue()).filter((i) => i.type === 'asha_visit'));
      setNotice(`Offline mode: visit queued & encrypted (${resQ.offline_client_id}). Will sync on reconnect.`);
      return;
    }
    const out = await run(() => request('/api/asha/visits', { method: 'POST', body: JSON.stringify(visitForm) }, token));
    if (out) {
      setVisitForm({ ...visitForm, symptoms_notes: '' });
      await load();
      setNotice(out.referral ? 'Visit saved and referral created for facility review.' : 'Community visit recorded.');
    }
  };

  const syncOfflineVisits = async () => {
    const items = (await getSyncQueue()).filter((i) => i.type === 'asha_visit');
    if (!items.length) return;
    const out = await run(() => request('/api/sync/batch', { method: 'POST', body: JSON.stringify({ items }) }, token));
    if (out?.synced) {
      await removeSyncedFromQueue(out.synced.map((s) => s.offline_client_id));
      setQueue((await getSyncQueue()).filter((i) => i.type === 'asha_visit'));
      await load();
      setNotice(`Synced ${out.synced.length} offline visit record(s).`);
    }
  };

  const downloadSummary = async (hid) => {
    const res = await fetch(apiUrl(`/api/asha/summary-pdf/${hid}`), { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `asha-household-${hid.slice(0, 8)}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const an = data?.analytics || {};
  return (
    <>
      <div className="sectionhead">
        <div className="section-icon"><Users size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>ASHA / Community Health Worker Portal (Demo)</h2>
          <p>{data?.affiliation_disclaimer || 'Authorized community household tracking, maternal/child follow-up, offline visits, and facility referrals.'}</p>
        </div>
        {queue.length > 0 && (
          <button type="button" className="btn" onClick={syncOfflineVisits} disabled={busy}>
            <RefreshCw size={14} /> Sync {queue.length} Offline Visit(s)
          </button>
        )}
      </div>

      <div className="stats">
        <div className="statcard"><div className="muted small">Households</div><div className="statvalue">{an.total_households ?? 0}</div><div className="small muted">Consent recorded</div></div>
        <div className="statcard"><div className="muted small">High-Priority Follow-ups</div><div className="statvalue">{an.high_priority_followups ?? 0}</div><div className="small muted">Prioritized worklist</div></div>
        <div className="statcard"><div className="muted small">Maternal / Child</div><div className="statvalue">{an.maternal_child_households ?? 0}</div><div className="small muted">ANC / immunization tracking</div></div>
        <div className="statcard"><div className="muted small">Open Referrals</div><div className="statvalue">{an.open_referrals ?? 0}</div><div className="small muted">Offline synced: {an.offline_synced_visits ?? 0}</div></div>
      </div>

      <div className="two-cols">
        <form className="panel" onSubmit={registerHousehold}>
          <h3>Register Household (Consent-Based)</h3>
          <div className="inline-form">
            <div><label style={{ marginTop: 0 }}>Head / Patient Name</label><input value={hhForm.head_name} onChange={(e) => setHhForm({ ...hhForm, head_name: e.target.value })} required /></div>
            <div><label style={{ marginTop: 0 }}>Village / Ward</label><input value={hhForm.village_or_ward} onChange={(e) => setHhForm({ ...hhForm, village_or_ward: e.target.value })} required /></div>
          </div>
          <div className="inline-form">
            <div><label>Block / District</label><input value={hhForm.block_district} onChange={(e) => setHhForm({ ...hhForm, block_district: e.target.value })} required /></div>
            <div>
              <label>Follow-up Priority</label>
              <select value={hhForm.risk_priority} onChange={(e) => setHhForm({ ...hhForm, risk_priority: e.target.value })}>
                <option value="HIGH">HIGH Priority</option>
                <option value="MEDIUM">MEDIUM Priority</option>
                <option value="ROUTINE">ROUTINE</option>
              </select>
            </div>
            <div><label>Next Follow-up</label><input type="date" value={hhForm.next_followup_date} onChange={(e) => setHhForm({ ...hhForm, next_followup_date: e.target.value })} /></div>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={hhForm.maternal_child_flag} onChange={(e) => setHhForm({ ...hhForm, maternal_child_flag: e.target.checked })} style={{ width: 'auto' }} />
            <span>Maternal / Child Health Support Required</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={hhForm.consent_recorded} onChange={(e) => setHhForm({ ...hhForm, consent_recorded: e.target.checked })} style={{ width: 'auto' }} />
            <span>Patient / Household verbal or written consent obtained</span>
          </label>
          <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}><Plus size={15} /> Register Household</button>
        </form>

        <form className="panel" onSubmit={logVisit}>
          <h3>Log Community Visit (Offline-Ready)</h3>
          <label style={{ marginTop: 0 }}>Household</label>
          <select value={visitForm.household_id} onChange={(e) => setVisitForm({ ...visitForm, household_id: e.target.value })} required>
            <option value="">Select household</option>
            {(data?.households || []).map((h) => (
              <option key={h.id} value={h.id}>[{h.risk_priority}] {h.head_name} — {h.village_or_ward}</option>
            ))}
          </select>
          <div className="inline-form">
            <div>
              <label>Visit Type</label>
              <select value={visitForm.visit_type} onChange={(e) => setVisitForm({ ...visitForm, visit_type: e.target.value })}>
                <option value="FOLLOWUP">Follow-up</option>
                <option value="MATERNAL">Maternal Care (ANC/PNC)</option>
                <option value="CHILD">Child / Immunization</option>
                <option value="NCD">NCD (BP / Diabetes)</option>
                <option value="REFERRAL">Referral Visit</option>
              </select>
            </div>
            <div>
              <label>Referral Facility (if needed)</label>
              <input value={visitForm.referral_facility} onChange={(e) => setVisitForm({ ...visitForm, referral_facility: e.target.value })} />
            </div>
          </div>
          <label>Observations &amp; Symptoms</label>
          <textarea rows={2} value={visitForm.symptoms_notes} onChange={(e) => setVisitForm({ ...visitForm, symptoms_notes: e.target.value })} required placeholder="Vitals, fever/BP status, adherence notes..." />
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={visitForm.referral_needed} onChange={(e) => setVisitForm({ ...visitForm, referral_needed: e.target.checked })} style={{ width: 'auto' }} />
            <span>Create PHC/CHC Referral</span>
          </label>
          <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}>
            <ClipboardList size={15} /> {navigator.onLine ? 'Save Visit & Referral' : 'Queue Visit Offline'}
          </button>
        </form>
      </div>

      <div className="panel">
        <h3>Prioritized Household Follow-Up Worklist ({(data?.households || []).length})</h3>
        {!(data?.households || []).length ? (
          <p className="small muted">No households registered yet.</p>
        ) : (
          <div className="doclist">
            {data.households.map((h) => (
              <div key={h.id} className="docrow">
                <div className="docicon"><Users size={16} /></div>
                <div>
                  <b>{h.head_name} — {h.village_or_ward}, {h.block_district}</b>
                  <span>
                    {h.maternal_child_flag ? 'Maternal/Child · ' : ''}
                    Next follow-up: {h.next_followup_date || 'Not scheduled'} · Last visit: {h.last_visit_at || 'Pending'}
                  </span>
                </div>
                <span className={'badge ' + (h.risk_priority === 'HIGH' ? 'bad' : h.risk_priority === 'MEDIUM' ? 'warn' : 'good')}>
                  {h.risk_priority}
                </span>
                <button type="button" className="textbtn" onClick={() => downloadSummary(h.id)}>
                  <Download size={14} /> Summary PDF
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

export function DoctorPortal({ token, busy, run, setNotice, onOpenClinicalReview }) {
  const [queue, setQueue] = useState({ appointments: [], referrals: [] });
  const [shareToken, setShareToken] = useState('');
  const [sharedPassport, setSharedPassport] = useState(null);

  const load = async () => {
    try {
      const res = await request('/api/doctor/queue', {}, token);
      setQueue(res);
    } catch {}
  };

  useEffect(() => {
    load();
  }, [token]);

  const updateAppt = async (id, status) => {
    const out = await run(() => request(`/api/appointments/${id}`, { method: 'PATCH', body: JSON.stringify({ status, notes: `Updated by PHC Doctor Demo (${status})` }) }, token));
    if (out) {
      await load();
      setNotice(`Appointment marked ${status}.`);
    }
  };

  const updateRef = async (id, status) => {
    const out = await run(() => request(`/api/referrals/${id}`, { method: 'PATCH', body: JSON.stringify({ status, doctor_notes: `Reviewed by PHC Doctor Demo (${status})` }) }, token));
    if (out) {
      await load();
      setNotice(`Referral marked ${status}.`);
    }
  };

  const lookupPassport = async (e) => {
    e.preventDefault();
    const out = await run(() => request('/api/doctor/view-shared-passport', { method: 'POST', body: JSON.stringify({ share_token: shareToken.trim() }) }, token));
    if (out) {
      setSharedPassport(out);
      setNotice('Authorized patient Health Passport loaded (logged in audit trail).');
    }
  };

  return (
    <>
      <div className="sectionhead">
        <div className="section-icon"><Stethoscope size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>Doctor / PHC Consultation Dashboard</h2>
          <p>Manage patient appointment requests, community referrals, patient-authorized Health Passport QR tokens, and independent clinical AI safety review.</p>
        </div>
        {onOpenClinicalReview && (
          <button type="button" className="btn" onClick={onOpenClinicalReview}>
            Open Physician Case Audit (27 Cases)
          </button>
        )}
      </div>

      <div className="panel">
        <h3><QrCode size={17} style={{ verticalAlign: 'middle' }} /> View Patient-Authorized Health Passport</h3>
        <form className="inline-form" onSubmit={lookupPassport} style={{ marginBottom: 0 }}>
          <div>
            <input value={shareToken} onChange={(e) => setShareToken(e.target.value)} placeholder="Paste MEDISYNC-... share token from patient QR" required />
          </div>
          <button type="submit" className="btn" disabled={busy}>Open Authorized Record</button>
        </form>
        {sharedPassport && (
          <div className="subbox" style={{ marginTop: 12 }}>
            <b>{sharedPassport.patient?.name}</b> ({sharedPassport.patient?.patient_id}) · Blood Group: <b>{sharedPassport.patient?.blood_group || '—'}</b>
            <div className="small">Allergies: {(sharedPassport.allergies || []).join(', ') || 'None'} · Conditions: {(sharedPassport.chronic_conditions || []).join(', ') || 'None'}</div>
            <div className="small muted">Recent timeline items: {(sharedPassport.timeline || []).length} · Reports: {(sharedPassport.documents || []).length}</div>
          </div>
        )}
      </div>

      <div className="two-cols">
        <div className="panel">
          <h3>Patient Appointment Requests ({queue.appointments.length})</h3>
          {!queue.appointments.length ? (
            <p className="small muted">No patient appointment requests yet.</p>
          ) : (
            <div className="doclist">
              {queue.appointments.map((a) => (
                <div key={a.id} className="docrow">
                  <div className="docicon"><Stethoscope size={16} /></div>
                  <div>
                    <b>{a.patient_name || a.patient_id} — {a.facility_name}</b>
                    <span>{a.requested_date} · {a.preferred_slot} · {a.reason || a.specialty}</span>
                  </div>
                  <span className={'badge ' + (a.status === 'CONFIRMED' ? 'good' : 'warn')}>{a.status}</span>
                  {a.status === 'REQUESTED' && (
                    <button type="button" className="btn secondary" onClick={() => updateAppt(a.id, 'CONFIRMED')} disabled={busy}>Confirm</button>
                  )}
                  {a.status === 'CONFIRMED' && (
                    <button type="button" className="btn" onClick={() => updateAppt(a.id, 'COMPLETED')} disabled={busy}>Complete</button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="panel">
          <h3>ASHA &amp; Community Referrals ({queue.referrals.length})</h3>
          {!queue.referrals.length ? (
            <p className="small muted">No community referrals yet.</p>
          ) : (
            <div className="doclist">
              {queue.referrals.map((r) => (
                <div key={r.id} className="docrow">
                  <div className="docicon"><Activity size={16} /></div>
                  <div>
                    <b>[{r.urgency}] {r.to_facility_name}</b>
                    <span>{r.summary} · {r.reason}</span>
                  </div>
                  <span className={'badge ' + (r.status === 'ACCEPTED' || r.status === 'COMPLETED' ? 'good' : 'warn')}>{r.status}</span>
                  {r.status === 'PENDING' && (
                    <button type="button" className="btn secondary" onClick={() => updateRef(r.id, 'ACCEPTED')} disabled={busy}>Accept</button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
