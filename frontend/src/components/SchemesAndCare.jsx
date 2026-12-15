import React, { useEffect, useState } from 'react';
import { Building2, Calendar, CheckCircle2, ExternalLink, Hospital, Landmark, MapPin, Search } from 'lucide-react';
import { request, stamp } from '../api';
import { loadOfflineSnapshot, saveOfflineSnapshot } from '../offlineStore';
import InsuraMapView from './InsuraMapView';

export default function SchemesAndCare({ token, busy, run, setNotice, initialTab = 'care' }) {
  const [tab, setTab] = useState(initialTab); // care | schemes
  const [lang, setLang] = useState('en');
  const [stateFilter, setStateFilter] = useState('Maharashtra');
  const [income, setIncome] = useState('180000');
  const [rationCard, setRationCard] = useState('yes');
  const [maternal, setMaternal] = useState(false);
  const [query, setQuery] = useState('');
  const [schemeRes, setSchemeRes] = useState(null);

  // Facilities & Appointments
  const [facType, setFacType] = useState('ALL');
  const [specialty, setSpecialty] = useState('');
  const [facilities, setFacilities] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [apptForm, setApptForm] = useState({
    facility_id: '',
    facility_name: '',
    doctor_name: '',
    specialty: 'General Medicine',
    requested_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
    preferred_slot: 'Morning (9 AM - 12 PM)',
    reason: '',
  });

  const loadSchemes = async () => {
    try {
      const data = await request(
        '/api/schemes/assess',
        {
          method: 'POST',
          body: JSON.stringify({
            state: stateFilter,
            annual_income: income ? Number(income) : null,
            has_ration_card: rationCard === 'yes' ? true : rationCard === 'no' ? false : null,
            is_pregnant_or_infant: maternal,
            query,
            language: lang,
          }),
        },
        token
      );
      setSchemeRes(data);
      await saveOfflineSnapshot('govt_schemes', data);
    } catch {
      const cached = await loadOfflineSnapshot('govt_schemes');
      if (cached?.data) setSchemeRes(cached.data);
    }
  };

  const loadCare = async () => {
    try {
      const [fRes, aRes] = await Promise.all([
        request(`/api/facilities/search?state=${encodeURIComponent(stateFilter)}&facility_type=${encodeURIComponent(facType)}&specialty=${encodeURIComponent(specialty)}`, {}, token),
        request('/api/appointments', {}, token),
      ]);
      setFacilities(fRes.facilities || []);
      setAppointments(aRes.appointments || []);
      await saveOfflineSnapshot('facilities_list', fRes.facilities || []);
    } catch {
      const cached = await loadOfflineSnapshot('facilities_list');
      if (cached?.data) setFacilities(cached.data);
    }
  };

  useEffect(() => {
    if (initialTab === 'care' || initialTab === 'schemes') {
      setTab(initialTab);
    }
  }, [initialTab]);

  useEffect(() => {
    loadSchemes();
    loadCare();
  }, [token]);

  const requestAppointment = async (e) => {
    e.preventDefault();
    const out = await run(() =>
      request('/api/appointments', { method: 'POST', body: JSON.stringify(apptForm) }, token)
    );
    if (out) {
      setNotice(out.notice || 'Appointment request submitted.');
      setApptForm({ ...apptForm, reason: '' });
      await loadCare();
    }
  };

  return (
    <>
      <div className="sectionhead">
        <div className="section-icon"><Landmark size={21} /></div>
        <div style={{ flex: 1 }}>
          <h2>{tab === 'care' ? 'Find Hospitals, Doctors & Clinics' : 'Government Health Schemes'}</h2>
          <p>{tab === 'care' ? 'Search nearby hospitals and clinics on Google Maps, view directions, and request appointments.' : 'Check PM-JAY, ABDM, Jan Aushadhi, and state schemes with official source links.'}</p>
        </div>
        <select value={lang} onChange={(e) => setLang(e.target.value)} style={{ width: 'auto', padding: '8px 10px' }}>
          <option value="en">English</option>
          <option value="hi">हिन्दी (Hindi)</option>
          <option value="mr">मराठी (Marathi)</option>
          <option value="ta">தமிழ் (Tamil)</option>
        </select>
      </div>

      <div className="segmented-bar">
        <button type="button" className={tab === 'care' ? 'active' : ''} onClick={() => setTab('care')}>
          Nearby Hospitals &amp; Appointments
        </button>
        <button type="button" className={tab === 'schemes' ? 'active' : ''} onClick={() => setTab('schemes')}>
          Government Health Schemes
        </button>
      </div>

      {tab === 'schemes' && (
        <>
          <div className="panel">
            <h3>Preliminary Government Scheme Eligibility Checker</h3>
            <div className="inline-form">
              <div>
                <label style={{ marginTop: 0 }}>State</label>
                <select value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
                  <option value="">All India</option>
                  <option value="Maharashtra">Maharashtra</option>
                  <option value="Tamil Nadu">Tamil Nadu</option>
                  <option value="Uttar Pradesh">Uttar Pradesh</option>
                </select>
              </div>
              <div>
                <label style={{ marginTop: 0 }}>Annual Family Income (₹)</label>
                <input type="number" value={income} onChange={(e) => setIncome(e.target.value)} />
              </div>
              <div>
                <label style={{ marginTop: 0 }}>Ration Card / SECC Listed?</label>
                <select value={rationCard} onChange={(e) => setRationCard(e.target.value)}>
                  <option value="yes">Yes / Yellow / Orange</option>
                  <option value="no">No</option>
                  <option value="unsure">Not sure</option>
                </select>
              </div>
              <div>
                <label style={{ marginTop: 0 }}>Keyword Search</label>
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="PM-JAY, Jan Aushadhi, maternal..." />
              </div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, cursor: 'pointer' }}>
                <input type="checkbox" checked={maternal} onChange={(e) => setMaternal(e.target.checked)} style={{ width: 'auto' }} />
                <span>Maternal / Pregnant / Newborn care needed</span>
              </label>
              <button type="button" className="btn" onClick={loadSchemes}><Search size={15} /> Check Preliminary Matches</button>
            </div>
            {schemeRes?.disclaimer && <p className="small muted" style={{ marginTop: 10, marginBottom: 0 }}>{schemeRes.disclaimer}</p>}
          </div>

          <div className="insurer-grid">
            {(schemeRes?.schemes || []).map((s) => (
              <div key={s.id} className="insurer-card">
                <div className="insurer-card-head">
                  <div>
                    <div className="insurer-name">{s.category.replaceAll('_', ' ')}</div>
                    <h4 className="plan-title">{s.name}</h4>
                  </div>
                  <span className={'badge ' + (s.preliminary_eligibility.includes('LIKELY') ? 'good' : 'warn')}>
                    {s.preliminary_eligibility.replaceAll('_', ' ')}
                  </span>
                </div>
                <p className="card-price-note">{s.indicative_benefit}</p>
                <div className="small">{s.localized_note}</div>
                <div className="small muted">
                  <b>Required Documents:</b> {(s.required_documents || []).join(' · ')}
                </div>
                <div className="small muted">
                  <b>Source:</b> {s.source_citation} · <b>Last verified:</b> {s.last_verified} · <b>Helpline:</b> {s.helpline}
                </div>
                <div className="card-actions">
                  <a href={s.official_url} target="_blank" rel="noopener noreferrer" className="btn secondary">
                    <ExternalLink size={14} /> Official Portal
                  </a>
                  <a href={s.beneficiary_check_url} target="_blank" rel="noopener noreferrer" className="btn">
                    Verify / Apply Officially
                  </a>
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      {tab === 'care' && (
        <div className="stack-lg">
          <InsuraMapView
            token={token}
            setNotice={setNotice}
            onSelectForAppointment={(fac) => {
              setApptForm({
                ...apptForm,
                facility_id: fac.place_id || fac.id || '',
                facility_name: fac.name || '',
                specialty: fac.category_label || 'General Medicine',
              });
              setNotice?.(`Selected ${fac.name} for appointment request below.`);
            }}
          />
          <div className="two-cols">
          <div className="panel">
            <h3>Public PHC, CHC &amp; Hospital Discovery</h3>
            <div className="inline-form">
              <div>
                <label style={{ marginTop: 0 }}>State</label>
                <select value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
                  <option value="">All States</option>
                  <option value="Maharashtra">Maharashtra</option>
                  <option value="Tamil Nadu">Tamil Nadu</option>
                  <option value="Uttar Pradesh">Uttar Pradesh</option>
                </select>
              </div>
              <div>
                <label style={{ marginTop: 0 }}>Facility Type</label>
                <select value={facType} onChange={(e) => setFacType(e.target.value)}>
                  <option value="ALL">All Types</option>
                  <option value="PHC">Primary Health Centre (PHC)</option>
                  <option value="CHC">Community Health Centre (CHC)</option>
                  <option value="DISTRICT_HOSPITAL">District Hospital</option>
                </select>
              </div>
              <div>
                <label style={{ marginTop: 0 }}>Specialty Filter</label>
                <input value={specialty} onChange={(e) => setSpecialty(e.target.value)} placeholder="Maternal, Pediatrics, NCD..." />
              </div>
            </div>
            <button type="button" className="btn secondary" onClick={loadCare}><Search size={14} /> Filter Facilities</button>

            <div className="doclist" style={{ marginTop: 14 }}>
              {facilities.length === 0 ? (
                <div className="empty" style={{ padding: 18 }}>
                  <Hospital size={22} />
                  <p className="small muted">
                    Live healthcare facility directory is unconfigured or no facilities matched. Use official PM-JAY hospital search (<a href="https://hospitals.pmjay.gov.in/" target="_blank" rel="noreferrer">hospitals.pmjay.gov.in</a>) or enter your preferred hospital below.
                  </p>
                </div>
              ) : (
                facilities.map((f) => (
                <div key={f.id} className="docrow">
                  <div className="docicon"><Hospital size={16} /></div>
                  <div>
                    <b>{f.name}</b>
                    <span>{f.address} · {f.specialties.join(', ')}</span>
                    <span className="small muted">
                      {f.demo_doctor ? `${f.demo_doctor} · ` : ''}
                      {f.doctor_roster_note || 'Public reference facility (live slot API unavailable)'} · Verified {f.last_verified_date || '2026-04-01'}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn secondary"
                    onClick={() =>
                      setApptForm({
                        ...apptForm,
                        facility_id: f.id,
                        facility_name: f.name,
                        doctor_name: f.demo_doctor || '',
                        specialty: f.specialties[0] || 'General Medicine',
                      })
                    }
                  >
                    Select
                  </button>
                </div>
              )))}
            </div>
          </div>

          <div className="stack-lg">
            <form className="panel" onSubmit={requestAppointment}>
              <h3>Request Consultation Appointment</h3>
              <label style={{ marginTop: 0 }}>Selected Facility</label>
              <input value={apptForm.facility_name} onChange={(e) => setApptForm({ ...apptForm, facility_name: e.target.value })} required placeholder="Pick a PHC/CHC on left or enter facility" />
              <div className="inline-form">
                <div>
                  <label>Preferred Date</label>
                  <input type="date" value={apptForm.requested_date} onChange={(e) => setApptForm({ ...apptForm, requested_date: e.target.value })} required />
                </div>
                <div>
                  <label>Slot</label>
                  <select value={apptForm.preferred_slot} onChange={(e) => setApptForm({ ...apptForm, preferred_slot: e.target.value })}>
                    <option value="Morning (9 AM - 12 PM)">Morning (9 AM - 12 PM)</option>
                    <option value="Afternoon (2 PM - 5 PM)">Afternoon (2 PM - 5 PM)</option>
                  </select>
                </div>
              </div>
              <label>Reason / Symptoms Summary</label>
              <textarea rows={2} value={apptForm.reason} onChange={(e) => setApptForm({ ...apptForm, reason: e.target.value })} placeholder="Brief reason for doctor review" />
              <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}>
                <Calendar size={15} /> Submit Appointment Request
              </button>
              <p className="small muted" style={{ marginTop: 8, marginBottom: 0 }}>
                Requests start as <b>REQUESTED</b> — never falsely auto-confirmed without doctor/facility action.
              </p>
            </form>

            <div className="panel">
              <h3>My Appointment Requests ({appointments.length})</h3>
              {!appointments.length ? (
                <p className="small muted">No appointment requests yet.</p>
              ) : (
                <div className="doclist">
                  {appointments.map((a) => (
                    <div key={a.id} className="docrow">
                      <div className="docicon"><Building2 size={16} /></div>
                      <div>
                        <b>{a.facility_name}</b>
                        <span>{a.requested_date} · {a.preferred_slot} · {a.doctor_name || a.specialty}</span>
                      </div>
                      <span className={'badge ' + (a.status === 'CONFIRMED' || a.status === 'COMPLETED' ? 'good' : 'warn')}>{a.status}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
        </div>
      )}
    </>
  );
}
