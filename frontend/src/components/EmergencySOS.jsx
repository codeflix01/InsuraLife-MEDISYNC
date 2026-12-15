import React, { useEffect, useState } from 'react';
import { AlertTriangle, Hospital, MapPin, PhoneCall, ShieldAlert } from 'lucide-react';
import { request } from '../api';
import { loadOfflineSnapshot, saveOfflineSnapshot } from '../offlineStore';

export default function EmergencySOS({ token, setNotice }) {
  const [cardData, setCardData] = useState(null);
  const [sosResult, setSosResult] = useState(null);
  const [shareLoc, setShareLoc] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    request('/api/emergency/card', {}, token)
      .then(async (d) => {
        setCardData(d);
        await saveOfflineSnapshot('emergency_card', d);
      })
      .catch(async () => {
        const cached = await loadOfflineSnapshot('emergency_card');
        if (cached?.data) setCardData(cached.data);
      });
  }, [token]);

  const activateSos = async () => {
    setBusy(true);
    let coords = { lat: null, lng: null };
    if (shareLoc && navigator.geolocation) {
      coords = await new Promise((resolve) => {
        navigator.geolocation.getCurrentPosition(
          (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
          () => resolve({ lat: null, lng: null }),
          { timeout: 5000 }
        );
      });
    }
    try {
      const res = await request(
        '/api/emergency/sos',
        {
          method: 'POST',
          body: JSON.stringify({
            location_lat: coords.lat,
            location_lng: coords.lng,
            location_consent: Boolean(shareLoc && coords.lat !== null),
          }),
        },
        token
      );
      setSosResult(res);
      setNotice('Emergency Card prepared. Tap 108 or 112 below to place a real call from your phone.');
    } catch (e) {
      setNotice(e.message || 'Offline: use verified helpline numbers below directly.');
    } finally {
      setBusy(false);
    }
  };

  const helplines = sosResult?.verified_helplines || cardData?.verified_helplines || [
    { number: '108', name: 'National Emergency Ambulance', scope: '24x7 Medical Emergency' },
    { number: '112', name: 'National Emergency Helpline', scope: 'Police, Fire & Medical' },
    { number: '104', name: 'State Health Helpline', scope: 'Medical guidance' },
    { number: '102', name: 'Maternal & Infant Ambulance', scope: 'Pregnant women & newborns' },
  ];
  const card = sosResult?.patient_emergency_card || cardData?.patient_emergency_card;
  const facilities = sosResult?.insuramap_emergency_facilities?.length
    ? sosResult.insuramap_emergency_facilities
    : (sosResult?.nearest_facilities || cardData?.facilities || []);
  const externalSosMapUrl = sosResult?.external_google_maps_search_url || 'https://www.google.com/maps/search/?api=1&query=emergency+hospital+near+me';

  return (
    <>
      <div className="sectionhead">
        <div className="section-icon" style={{ background: '#ffebeb', color: '#c95757' }}>
          <ShieldAlert size={21} />
        </div>
        <div>
          <h2>Emergency SOS &amp; Rapid Access</h2>
          <p>Verified national emergency phone links, consent-based nearby facility lookup, and your critical medical summary card.</p>
        </div>
      </div>

      <div className="notice error-box">
        <AlertTriangle size={18} />
        <span>
          <b>Honest Safety Notice:</b> InsuraLife MEDISYNC NEVER simulates ambulance dispatch or fake emergency calls. Tapping a helpline opens your device’s native phone dialer directly.
        </span>
      </div>

      <div className="two-cols">
        <div className="panel" style={{ borderColor: '#f1bcbc' }}>
          <h3>One-Tap Verified National Helplines</h3>
          <div className="insurer-grid" style={{ gap: 10 }}>
            {helplines.map((h) => (
              <a
                key={h.number}
                href={`tel:${h.number}`}
                className="btn"
                style={{
                  background: h.number === '108' || h.number === '112' ? '#c95757' : '#0b988d',
                  borderColor: h.number === '108' || h.number === '112' ? '#c95757' : '#0b988d',
                  textDecoration: 'none',
                  padding: '14px 12px',
                  flexDirection: 'column',
                  alignItems: 'flex-start',
                  gap: 4,
                }}
              >
                <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 16 }}>
                  <PhoneCall size={17} /> Call {h.number}
                </span>
                <span style={{ fontSize: 11, fontWeight: 500, opacity: 0.92 }}>{h.name}</span>
              </a>
            ))}
          </div>

          <div style={{ marginTop: 16, paddingTop: 12, borderTop: '1px solid #eef2f3' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '0 0 10px', cursor: 'pointer' }}>
              <input type="checkbox" checked={shareLoc} onChange={(e) => setShareLoc(e.target.checked)} style={{ width: 'auto' }} />
              <span>Share my current GPS location (with consent) to rank nearest PHCs/CHCs</span>
            </label>
            <button type="button" className="btn secondary full" onClick={activateSos} disabled={busy}>
              <MapPin size={15} /> {busy ? 'Preparing Emergency Card…' : 'Prepare Emergency Card & Find Nearest Hospitals'}
            </button>
          </div>
        </div>

        <div className="stack-lg">
          <div className="panel">
            <h3>Patient Emergency Information Card</h3>
            {card ? (
              <div className="details">
                <div><span>Patient</span><strong>{card.name} ({card.patient_id})</strong></div>
                <div><span>Blood Group</span><strong>{card.blood_group || 'Not set'}</strong></div>
                <div><span>Allergies</span><strong>{(card.allergies || []).join(', ') || 'None recorded'}</strong></div>
                <div><span>Chronic Conditions</span><strong>{(card.chronic_conditions || []).join(', ') || 'None recorded'}</strong></div>
                <div>
                  <span>Emergency Contacts</span>
                  <strong>
                    {(card.emergency_contacts || []).map((c) => `${c.name}: ${c.phone}`).join(' | ') || 'Add in Health Passport'}
                  </strong>
                </div>
              </div>
            ) : (
              <p className="small muted">Loading emergency card…</p>
            )}
          </div>

          <div className="panel">
            <div className="panelhead">
              <h3>Nearby Emergency Facilities ({facilities.length})</h3>
              <a href={externalSosMapUrl} target="_blank" rel="noopener noreferrer" className="btn secondary" style={{ textDecoration: 'none', fontSize: 12 }}>
                <MapPin size={14} /> Google Maps Emergency Search
              </a>
            </div>
            <div className="doclist">
              {facilities.length === 0 ? (
                <p className="small muted">
                  Share GPS consent above or use the Google Maps Emergency Search button. Always dial <b>112</b> or <b>108</b> immediately without waiting.
                </p>
              ) : (
                facilities.map((f) => (
                  <div key={f.place_id || f.id || f.name} className="docrow">
                    <div className="docicon"><Hospital size={16} /></div>
                    <div>
                      <b>{f.name}</b>
                      <span>
                        {f.address}
                        {f.distance_km !== undefined && f.distance_km !== null ? ` · ~${f.distance_km} km` : ''}
                        {f.travel_duration_min ? ` (~${f.travel_duration_min} min)` : ''}
                      </span>
                    </div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      {f.phone && (
                        <a href={`tel:${f.phone}`} className="btn secondary" style={{ textDecoration: 'none' }}>
                          <PhoneCall size={14} /> {f.phone}
                        </a>
                      )}
                      {f.directions_url && (
                        <a href={f.directions_url} target="_blank" rel="noopener noreferrer" className="btn secondary" style={{ textDecoration: 'none' }}>
                          <MapPin size={14} /> Directions
                        </a>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
