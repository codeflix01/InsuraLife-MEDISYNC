import React, { useEffect, useState } from 'react';
import { Calendar, CheckCircle2, Download, LockKeyhole, Plus, QrCode, ShieldCheck, Trash2, WifiOff } from 'lucide-react';
import { apiUrl, request, stamp } from '../api';
import { loadOfflineSnapshot, saveOfflineSnapshot } from '../offlineStore';

export default function HealthPassport({ token, busy, run, setNotice }) {
  const [passport, setPassport] = useState(null);
  const [offlineMode, setOfflineMode] = useState(!navigator.onLine);
  const [profileForm, setProfileForm] = useState({
    blood_group: '',
    allergies_text: '',
    conditions_text: '',
    emergency_contact_name: '',
    emergency_contact_phone: '',
    village_or_town: '',
    district: '',
    state: '',
    abha_address_ref: '',
  });
  const [eventForm, setEventForm] = useState({
    event_type: 'VISIT',
    title: '',
    facility_name: '',
    doctor_name: '',
    notes: '',
    event_date: new Date().toISOString().slice(0, 10),
    follow_up_date: '',
  });
  const [shareLabel, setShareLabel] = useState('PHC Consulting Doctor');
  const [shareHours, setShareHours] = useState(24);
  const [qrResult, setQrResult] = useState(null);

  const loadPassport = async () => {
    try {
      const data = await request('/api/passport', {}, token);
      setPassport(data);
      setOfflineMode(false);
      await saveOfflineSnapshot('health_passport', data);
      const ec = (data.emergency_contacts || [])[0] || {};
      setProfileForm({
        blood_group: data.patient?.blood_group || '',
        allergies_text: (data.allergies || []).join(', '),
        conditions_text: (data.chronic_conditions || []).join(', '),
        emergency_contact_name: ec.name || '',
        emergency_contact_phone: ec.phone || '',
        village_or_town: data.patient?.village_or_town || '',
        district: data.patient?.district || '',
        state: data.patient?.state || '',
        abha_address_ref: data.patient?.abha_address_ref || '',
      });
    } catch {
      const cached = await loadOfflineSnapshot('health_passport');
      if (cached?.data) {
        setPassport(cached.data);
        setOfflineMode(true);
      }
    }
  };

  useEffect(() => {
    loadPassport();
  }, [token]);

  const savePassport = async (e) => {
    e.preventDefault();
    const out = await run(() =>
      request(
        '/api/passport',
        {
          method: 'PUT',
          body: JSON.stringify({
            blood_group: profileForm.blood_group,
            allergies: profileForm.allergies_text.split(',').map((s) => s.trim()).filter(Boolean),
            chronic_conditions: profileForm.conditions_text.split(',').map((s) => s.trim()).filter(Boolean),
            vaccinations: passport?.vaccinations || [],
            emergency_contacts: profileForm.emergency_contact_phone
              ? [{ name: profileForm.emergency_contact_name || 'Primary Contact', phone: profileForm.emergency_contact_phone }]
              : [],
            village_or_town: profileForm.village_or_town,
            district: profileForm.district,
            state: profileForm.state,
            abha_address_ref: profileForm.abha_address_ref,
          }),
        },
        token
      )
    );
    if (out) {
      setPassport(out);
      await saveOfflineSnapshot('health_passport', out);
      setNotice('Rural Health Passport updated and cached for offline viewing.');
    }
  };

  const addTimelineEvent = async (e) => {
    e.preventDefault();
    const out = await run(() =>
      request('/api/passport/timeline', { method: 'POST', body: JSON.stringify(eventForm) }, token)
    );
    if (out) {
      setEventForm({ ...eventForm, title: '', facility_name: '', doctor_name: '', notes: '', follow_up_date: '' });
      await loadPassport();
      setNotice('Timeline entry added to Health Passport.');
    }
  };

  const createQrShare = async () => {
    const out = await run(() =>
      request(
        '/api/passport/share-token',
        { method: 'POST', body: JSON.stringify({ recipient_label: shareLabel, expires_hours: Number(shareHours) || 24 }) },
        token
      )
    );
    if (out) {
      setQrResult(out);
      await loadPassport();
      setNotice('Time-limited QR share token created. QR encodes opaque token only (no PHI).');
    }
  };

  const revokeToken = async (tid) => {
    const out = await run(() => request(`/api/passport/share-token/${tid}/revoke`, { method: 'POST' }, token));
    if (out) {
      await loadPassport();
      setNotice('Share access revoked immediately.');
    }
  };

  const downloadPdf = async () => {
    const res = await fetch(apiUrl('/api/passport/summary-pdf'), { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'medisync-health-passport.pdf';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <div className="sectionhead">
        <div className="section-icon"><ShieldCheck size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>Rural Health Passport</h2>
          <p>Portable medical history, allergies, vaccinations, follow-up reminders, and consent-revokable QR sharing.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {offlineMode && <span className="badge warn"><WifiOff size={12} /> Offline Cached Copy</span>}
          <button type="button" className="btn secondary" onClick={downloadPdf} disabled={offlineMode}>
            <Download size={14} /> Download Summary PDF
          </button>
        </div>
      </div>

      <div className="two-cols">
        <form className="panel" onSubmit={savePassport}>
          <h3>Patient Passport Profile</h3>
          <div className="inline-form">
            <div>
              <label style={{ marginTop: 0 }}>Blood Group</label>
              <input value={profileForm.blood_group} onChange={(e) => setProfileForm({ ...profileForm, blood_group: e.target.value })} placeholder="e.g. B+" />
            </div>
            <div>
              <label style={{ marginTop: 0 }}>ABHA Address (Optional)</label>
              <input value={profileForm.abha_address_ref} onChange={(e) => setProfileForm({ ...profileForm, abha_address_ref: e.target.value })} placeholder="name@abdm" />
            </div>
          </div>
          <label>Known Allergies (comma-separated)</label>
          <input value={profileForm.allergies_text} onChange={(e) => setProfileForm({ ...profileForm, allergies_text: e.target.value })} placeholder="e.g. Penicillin, Peanuts" />
          <label>Existing Conditions</label>
          <input value={profileForm.conditions_text} onChange={(e) => setProfileForm({ ...profileForm, conditions_text: e.target.value })} placeholder="e.g. Hypertension, Type 2 Diabetes" />
          <div className="inline-form">
            <div>
              <label>Village / Town</label>
              <input value={profileForm.village_or_town} onChange={(e) => setProfileForm({ ...profileForm, village_or_town: e.target.value })} placeholder="Mulshi" />
            </div>
            <div>
              <label>District</label>
              <input value={profileForm.district} onChange={(e) => setProfileForm({ ...profileForm, district: e.target.value })} placeholder="Pune" />
            </div>
            <div>
              <label>State</label>
              <input value={profileForm.state} onChange={(e) => setProfileForm({ ...profileForm, state: e.target.value })} placeholder="Maharashtra" />
            </div>
          </div>
          <div className="inline-form">
            <div>
              <label>Emergency Contact Name</label>
              <input value={profileForm.emergency_contact_name} onChange={(e) => setProfileForm({ ...profileForm, emergency_contact_name: e.target.value })} placeholder="Spouse / Parent" />
            </div>
            <div>
              <label>Emergency Contact Phone</label>
              <input value={profileForm.emergency_contact_phone} onChange={(e) => setProfileForm({ ...profileForm, emergency_contact_phone: e.target.value })} placeholder="+91 98XXXXXXXX" />
            </div>
          </div>
          <button type="submit" className="btn full" disabled={busy || offlineMode}>Save Health Passport</button>
        </form>

        <div className="panel">
          <h3><QrCode size={18} style={{ verticalAlign: 'middle' }} /> Time-Limited QR Record Sharing</h3>
          <p className="small muted">
            Generate a temporary sharing token for doctors or clinics. The QR encodes ONLY a revocable token URL — private health data is never stored inside the QR.
          </p>
          <div className="inline-form">
            <div>
              <label style={{ marginTop: 0 }}>Recipient Label</label>
              <input value={shareLabel} onChange={(e) => setShareLabel(e.target.value)} />
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Expires In (Hours)</label>
              <select value={shareHours} onChange={(e) => setShareHours(e.target.value)}>
                <option value={1}>1 Hour</option>
                <option value={24}>24 Hours</option>
                <option value={72}>72 Hours</option>
              </select>
            </div>
          </div>
          <button type="button" className="btn" onClick={createQrShare} disabled={busy || offlineMode}>
            <QrCode size={15} /> Generate Secure QR Token
          </button>

          {qrResult && (
            <div className="subbox" style={{ marginTop: 12, display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
              <img src={qrResult.qr_png_data_url} alt="MEDISYNC Passport Share QR" style={{ width: 120, height: 120, borderRadius: 8, border: '1px solid #d5e5e7' }} />
              <div style={{ flex: 1, minWidth: 200 }}>
                <b>Share Token (Give to Doctor):</b>
                <div><code className="uin-code">{qrResult.share_token}</code></div>
                <div className="small muted" style={{ marginTop: 4 }}>Expires: {stamp(qrResult.expires_at)}</div>
                <div className="small muted" style={{ marginTop: 4 }}>{qrResult.security_note}</div>
              </div>
            </div>
          )}

          {(passport?.share_tokens || []).length > 0 && (
            <div style={{ marginTop: 14 }}>
              <h4>Active &amp; Past Share Grants</h4>
              <div className="doclist">
                {passport.share_tokens.slice(0, 5).map((t) => (
                  <div key={t.id} className="docrow">
                    <div className="docicon"><LockKeyhole size={16} /></div>
                    <div>
                      <b>{t.recipient_label}</b>
                      <span>Expires {stamp(t.expires_at)} · Accessed {t.access_count}x</span>
                    </div>
                    {t.revoked_at ? (
                      <span className="badge bad">REVOKED</span>
                    ) : (
                      <button type="button" className="btn secondary" onClick={() => revokeToken(t.id)} disabled={busy}>
                        Revoke
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="two-cols">
        <form className="panel" onSubmit={addTimelineEvent}>
          <h3>Add Visit, Prescription or Vaccination</h3>
          <div className="inline-form">
            <div>
              <label style={{ marginTop: 0 }}>Event Type</label>
              <select value={eventForm.event_type} onChange={(e) => setEventForm({ ...eventForm, event_type: e.target.value })}>
                <option value="VISIT">Hospital / PHC Visit</option>
                <option value="PRESCRIPTION">Prescription</option>
                <option value="VACCINATION">Vaccination</option>
                <option value="FOLLOWUP">Follow-up Reminder</option>
              </select>
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Event Date</label>
              <input type="date" value={eventForm.event_date} onChange={(e) => setEventForm({ ...eventForm, event_date: e.target.value })} required />
            </div>
          </div>
          <label>Title</label>
          <input value={eventForm.title} onChange={(e) => setEventForm({ ...eventForm, title: e.target.value })} placeholder="e.g., Tetanus Booster / PHC OPD Visit" required />
          <div className="inline-form">
            <div>
              <label>Facility / Clinic</label>
              <input value={eventForm.facility_name} onChange={(e) => setEventForm({ ...eventForm, facility_name: e.target.value })} placeholder="Mulshi PHC" />
            </div>
            <div>
              <label>Follow-up Reminder Date (Optional)</label>
              <input type="date" value={eventForm.follow_up_date} onChange={(e) => setEventForm({ ...eventForm, follow_up_date: e.target.value })} />
            </div>
          </div>
          <label>Notes</label>
          <textarea rows={2} value={eventForm.notes} onChange={(e) => setEventForm({ ...eventForm, notes: e.target.value })} placeholder="Medicines, dosage, or doctor instructions" />
          <button type="submit" className="btn" style={{ marginTop: 12 }} disabled={busy || offlineMode}><Plus size={15} /> Add to Timeline</button>
        </form>

        <div className="panel">
          <h3>Medical History Timeline ({(passport?.timeline || []).length})</h3>
          {!(passport?.timeline || []).length ? (
            <p className="small muted">No timeline events recorded yet.</p>
          ) : (
            <div className="doclist">
              {passport.timeline.map((ev) => (
                <div key={ev.id} className="docrow">
                  <div className="docicon"><Calendar size={16} /></div>
                  <div>
                    <b>[{ev.event_type}] {ev.title}</b>
                    <span>{ev.event_date} {ev.facility_name ? `· ${ev.facility_name}` : ''}</span>
                    {ev.notes && <span style={{ color: '#465e69' }}>{ev.notes}</span>}
                    {ev.follow_up_date && (
                      <span className="small">Follow-up: {ev.follow_up_date} ({ev.reminder_status})</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
