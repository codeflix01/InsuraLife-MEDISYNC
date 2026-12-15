import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bookmark,
  BookmarkCheck,
  Clock,
  ExternalLink,
  Globe,
  Hospital,
  MapPin,
  Navigation,
  PhoneCall,
  Search,
  ShieldAlert,
  Star,
} from 'lucide-react';
import { request } from '../api';

const CATEGORIES = [
  { id: 'all', label: 'All Facilities' },
  { id: 'emergency', label: 'Emergency' },
  { id: 'government_hospital', label: 'Govt Hospital' },
  { id: 'phc', label: 'PHC' },
  { id: 'chc', label: 'CHC' },
  { id: 'private_hospital', label: 'Private' },
  { id: 'multispecialty_hospital', label: 'Multispecialty' },
  { id: 'maternity', label: 'Maternity' },
  { id: 'pediatric', label: 'Pediatric' },
  { id: 'clinic', label: 'Clinic' },
  { id: 'diagnostic_lab', label: 'Diagnostics Lab' },
  { id: 'pharmacy', label: 'Pharmacy' },
];

export default function InsuraMapView({ token, setNotice, onSelectForAppointment }) {
  const [config, setConfig] = useState(null);
  const [locationQuery, setLocationQuery] = useState('');
  const [queryText, setQueryText] = useState('');
  const [category, setCategory] = useState('all');
  const [radiusM, setRadiusM] = useState(10000);
  const [gpsConsent, setGpsConsent] = useState(false);
  const [coords, setCoords] = useState({ lat: null, lng: null });
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [saved, setSaved] = useState([]);
  const [expandedPlace, setExpandedPlace] = useState(null);
  const [focusedFacility, setFocusedFacility] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const markersRef = useRef([]);

  const jsKey = config?.js_api_key || import.meta.env.VITE_GOOGLE_MAPS_JS_API_KEY || '';

  const loadInitial = async () => {
    try {
      const [cfg, sv] = await Promise.all([
        request('/api/insuramap/config', {}, token),
        request('/api/insuramap/saved', {}, token),
      ]);
      setConfig(cfg);
      setSaved(sv.saved_facilities || []);
    } catch {}
  };

  useEffect(() => {
    loadInitial();
  }, [token]);

  // Dynamically load Google Maps JS API ONLY when restricted browser key is configured
  useEffect(() => {
    if (!jsKey || !mapContainerRef.current) return;
    const renderMap = () => {
      if (!window.google?.maps || !mapContainerRef.current) return;
      const center = result?.resolved_location
        ? { lat: result.resolved_location.lat, lng: result.resolved_location.lng }
        : coords.lat !== null
        ? { lat: coords.lat, lng: coords.lng }
        : { lat: 18.5204, lng: 73.8567 };

      if (!mapInstanceRef.current) {
        mapInstanceRef.current = new window.google.maps.Map(mapContainerRef.current, {
          center,
          zoom: 12,
          mapTypeControl: false,
          streetViewControl: false,
        });
      } else {
        mapInstanceRef.current.setCenter(center);
      }

      markersRef.current.forEach((m) => m.setMap(null));
      markersRef.current = [];
      (result?.facilities || []).forEach((f) => {
        if (f.lat != null && f.lng != null) {
          const marker = new window.google.maps.Marker({
            position: { lat: f.lat, lng: f.lng },
            map: mapInstanceRef.current,
            title: f.name,
          });
          markersRef.current.push(marker);
        }
      });
    };

    if (window.google?.maps) {
      renderMap();
      return;
    }
    const existing = document.getElementById('insuramap-gmaps-js');
    if (existing) {
      existing.addEventListener('load', renderMap, { once: true });
      return;
    }
    const script = document.createElement('script');
    script.id = 'insuramap-gmaps-js';
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(jsKey)}&libraries=places`;
    script.async = true;
    script.defer = true;
    script.onload = renderMap;
    document.head.appendChild(script);
  }, [jsKey, result, coords]);

  const requestGps = () => {
    if (!navigator.geolocation) {
      setErrorMsg('Browser geolocation is unavailable. Enter your village, city, or 6-digit PIN code instead.');
      return;
    }
    setErrorMsg('');
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const next = { lat: pos.coords.latitude, lng: pos.coords.longitude };
        setCoords(next);
        setGpsConsent(true);
        runDiscovery({ lat: next.lat, lng: next.lng, consent_location: true });
      },
      () => {
        setErrorMsg('Location permission declined or unavailable. Enter your village, city, or 6-digit PIN code.');
      },
      { timeout: 7000 }
    );
  };

  const runDiscovery = async (override = {}) => {
    setLoading(true);
    setErrorMsg('');
    try {
      const payload = {
        lat: override.lat ?? (gpsConsent ? coords.lat : null),
        lng: override.lng ?? (gpsConsent ? coords.lng : null),
        consent_location: override.consent_location ?? gpsConsent,
        location_query: override.location_query ?? locationQuery,
        query_text: override.query_text ?? queryText,
        category: override.category ?? category,
        radius_m: Number(override.radius_m ?? radiusM),
        is_emergency: (override.category ?? category) === 'emergency',
        include_routes: true,
      };
      const res = await request('/api/insuramap/discover', { method: 'POST', body: JSON.stringify(payload) }, token);
      setResult(res);
      setFocusedFacility((res.facilities && res.facilities[0]) || null);
      setConfig((prev) => (prev ? { ...prev, quota: res.quota || prev.quota } : prev));
    } catch (e) {
      setErrorMsg(e.message || 'Unable to query healthcare discovery right now.');
    } finally {
      setLoading(false);
    }
  };

  const toggleSaveFacility = async (fac) => {
    if (!fac.place_id) return;
    const isSaved = saved.some((s) => s.place_id === fac.place_id);
    try {
      if (isSaved) {
        await request(`/api/insuramap/saved/${encodeURIComponent(fac.place_id)}`, { method: 'DELETE' }, token);
        setSaved((prev) => prev.filter((s) => s.place_id !== fac.place_id));
        setNotice?.('Removed facility from saved places.');
      } else {
        await request(
          '/api/insuramap/saved',
          {
            method: 'POST',
            body: JSON.stringify({
              place_id: fac.place_id,
              facility_name: fac.name,
              category: fac.category || 'hospital',
              google_maps_uri: fac.google_maps_uri || '',
              phone: fac.phone || '',
            }),
          },
          token
        );
        await loadInitial();
        setNotice?.(`Saved ${fac.name} (place ID only per privacy compliance).`);
      }
    } catch (e) {
      setNotice?.(e.message || 'Could not update saved facility.');
    }
  };

  const loadPlaceDetails = async (placeId) => {
    if (!placeId) return;
    if (expandedPlace?.place_id === placeId) {
      setExpandedPlace(null);
      return;
    }
    try {
      const det = await request(`/api/insuramap/place/${encodeURIComponent(placeId)}`, {}, token);
      setExpandedPlace(det);
    } catch {}
  };

  const fallbackExternalUrl =
    result?.external_google_maps_search_url ||
    `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
      `${queryText || category.replaceAll('_', ' ')} near ${locationQuery || (coords.lat ? `${coords.lat},${coords.lng}` : 'India')}`
    )}`;

  const facilities = result?.facilities || [];
  const mapTarget = focusedFacility || facilities[0] || result?.resolved_location || null;
  const osmEmbedUrl =
    mapTarget?.lat != null && mapTarget?.lng != null
      ? `https://www.openstreetmap.org/export/embed.html?bbox=${(mapTarget.lng - 0.03).toFixed(5)}%2C${(mapTarget.lat - 0.025).toFixed(5)}%2C${(mapTarget.lng + 0.03).toFixed(5)}%2C${(mapTarget.lat + 0.025).toFixed(5)}&layer=mapnik&marker=${mapTarget.lat.toFixed(5)}%2C${mapTarget.lng.toFixed(5)}`
      : null;

  return (
    <div className="stack-lg">
      <div className="panel" style={{ borderColor: '#C5DCDC', background: 'linear-gradient(135deg,#ffffff 0%,#f5f8f9 100%)' }}>
        <div className="panelhead" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div>
            <h3 style={{ margin: 0, color: '#246563' }}>InsuraMap — Live Healthcare Facility Discovery</h3>
            <p className="small muted" style={{ marginTop: 4 }}>
              Discover genuine nearby Government hospitals, PHCs, CHCs, maternity, pediatric, diagnostic labs &amp; pharmacies via Google Maps Platform or OpenStreetMap (Nominatim, Overpass &amp; OSRM).
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className={`badge ${config?.server_api_configured ? 'good' : config?.osm_fallback_enabled ? 'info' : 'warn'}`}>
              {config?.server_api_configured
                ? 'Live Google Maps API Configured'
                : config?.osm_fallback_enabled
                ? 'OpenStreetMap Live Discovery Ready'
                : 'API Key Unconfigured — External Fallback Ready'}
            </span>
            {config?.quota && (
              <span className="badge info">Quota: {config.quota.calls_used_today}/{config.quota.daily_limit}</span>
            )}
          </div>
        </div>

        <div className="inline-form" style={{ marginTop: 12 }}>
          <div>
            <label style={{ marginTop: 0 }}>Village, District, City or 6-Digit PIN Code</label>
            <input
              value={locationQuery}
              onChange={(e) => setLocationQuery(e.target.value)}
              placeholder="e.g., Baramati 413102, Mulshi, Pune..."
            />
          </div>
          <div>
            <label style={{ marginTop: 0 }}>Symptom or Healthcare Need (AI Intent)</label>
            <input
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              placeholder="e.g., child fever, pregnancy checkup, blood test, chest pain..."
            />
          </div>
          <div>
            <label style={{ marginTop: 0 }}>Search Radius (expands in rural areas)</label>
            <select value={radiusM} onChange={(e) => setRadiusM(Number(e.target.value))}>
              <option value={5000}>5 km</option>
              <option value={10000}>10 km</option>
              <option value={25000}>25 km</option>
              <option value={50000}>50 km (Rural Max)</option>
            </select>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
          {CATEGORIES.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setCategory(c.id)}
              className="btn secondary"
              style={{
                padding: '6px 12px',
                fontSize: 12,
                background: category === c.id ? (c.id === 'emergency' ? '#B91C1C' : '#246563') : '#FFFFFF',
                color: category === c.id ? '#FFFFFF' : '#20292D',
                borderColor: category === c.id ? 'transparent' : '#D5E1E3',
              }}
            >
              {c.label}
            </button>
          ))}
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 14, alignItems: 'center' }}>
          <button type="button" className="btn" onClick={() => runDiscovery()} disabled={loading}>
            <Search size={15} /> {loading ? 'Searching Google Maps…' : 'Search Healthcare Nearby'}
          </button>
          <button type="button" className="btn secondary" onClick={requestGps} disabled={loading}>
            <MapPin size={15} /> {gpsConsent ? 'Refresh My GPS Location' : 'Use My GPS (Consent)'}
          </button>
          <a href={fallbackExternalUrl} target="_blank" rel="noopener noreferrer" className="btn secondary" style={{ textDecoration: 'none' }}>
            <ExternalLink size={15} /> Open in Google Maps
          </a>
          <a href="tel:112" className="btn" style={{ background: '#B91C1C', borderColor: '#B91C1C', textDecoration: 'none' }}>
            <PhoneCall size={15} /> Emergency 112
          </a>
        </div>

        {errorMsg && (
          <div className="notice error-box" style={{ marginTop: 12 }}>
            <AlertTriangle size={16} /> <span>{errorMsg}</span>
          </div>
        )}

        {result && !result.live_maps_available && (
          <div className="notice" style={{ marginTop: 12, background: '#FFF4EE', borderColor: '#F6A17C', color: '#20292D' }}>
            <ShieldAlert size={17} style={{ color: '#C25E3B', flexShrink: 0 }} />
            <span>
              <b>Status ({result.status}):</b> {result.notice}{' '}
              <a href={fallbackExternalUrl} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 700, color: '#246563' }}>
                Launch Google Maps directly →
              </a>
            </span>
          </div>
        )}
      </div>

      {/* Interactive Map Canvas (only renders Google Map when JS key configured; honest empty notice otherwise) */}
      <div className="panel">
        <div className="panelhead">
          <h3 style={{ margin: 0 }}>Interactive Map &amp; Verification Boundaries</h3>
          {result?.radius_expanded && (
            <span className="badge warn">Expanded rural search radius to {Math.round(result.radius_used_m / 1000)} km</span>
          )}
        </div>
        {jsKey ? (
          <div ref={mapContainerRef} style={{ width: '100%', height: 280, borderRadius: 12, marginTop: 10, border: '1px solid #DCE7E8' }} />
        ) : osmEmbedUrl ? (
          <div style={{ marginTop: 10 }}>
            {facilities.length > 0 && (
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
                {facilities.slice(0, 5).map((f, idx) => (
                  <button
                    key={f.place_id || f.name}
                    type="button"
                    className="btn secondary"
                    style={{
                      padding: '4px 10px',
                      fontSize: 12,
                      background: (mapTarget?.place_id && mapTarget.place_id === f.place_id) ? '#246563' : '#FFFFFF',
                      color: (mapTarget?.place_id && mapTarget.place_id === f.place_id) ? '#FFFFFF' : '#20292D',
                    }}
                    onClick={() => setFocusedFacility(f)}
                  >
                    {idx + 1}. {f.name.slice(0, 28)}{f.distance_km != null ? ` (${f.distance_km} km)` : ''}
                  </button>
                ))}
              </div>
            )}
            <iframe
              title="OpenStreetMap Healthcare Discovery"
              src={osmEmbedUrl}
              style={{ width: '100%', height: 280, borderRadius: 12, border: '1px solid #DCE7E8' }}
              loading="lazy"
            />
            <div className="small muted" style={{ marginTop: 6 }}>
              Live map data: {result?.attribution || '© OpenStreetMap contributors (ODbL)'}
            </div>
          </div>
        ) : (
          <div className="empty" style={{ padding: 18, marginTop: 10 }}>
            <MapPin size={22} style={{ color: '#478F8E' }} />
            <p className="small muted" style={{ margin: '6px 0 0' }}>
              Search by village, PIN code, or share GPS above to display live OpenStreetMap pins directly inside the app (Google Maps JS widget activates once <code>VITE_GOOGLE_MAPS_JS_API_KEY</code> is added).
            </p>
          </div>
        )}
        <p className="small muted" style={{ marginTop: 10 }}>
          <b>Safety &amp; Compliance Note:</b> Map results do NOT guarantee live hospital beds, ICU/emergency availability, or PM-JAY/insurer cashless acceptance. Google user ratings are NOT medical quality measures.
        </p>
      </div>

      {/* Facility List */}
      <div className="panel">
        <div className="panelhead">
          <h3 style={{ margin: 0 }}>Discovered Healthcare Facilities ({facilities.length})</h3>
          {result?.resolved_location?.formatted_address && (
            <span className="small muted">Origin: {result.resolved_location.formatted_address}</span>
          )}
        </div>
        {facilities.length === 0 ? (
          <div className="empty" style={{ padding: 20 }}>
            <Hospital size={22} />
            <p className="small muted">
              {result
                ? `No verified facilities returned (${result.status}). Try expanding radius to 50 km or opening Google Maps directly.`
                : 'Enter a village, city, PIN code, or share GPS location to search genuine healthcare facilities.'}
            </p>
          </div>
        ) : (
          <div className="doclist" style={{ marginTop: 10 }}>
            {facilities.map((f) => {
              const isSaved = saved.some((s) => s.place_id === f.place_id);
              const isExpanded = expandedPlace?.place_id === f.place_id;
              return (
                <div key={f.place_id || f.name} className="docrow" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                    <div>
                      <b style={{ fontSize: 15, color: '#20292D' }}>{f.name}</b>
                      <div className="small muted">{f.address}</div>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                        <span className="badge info">{f.category_label}</span>
                        {f.open_now === true && <span className="badge good">Open Now</span>}
                        {f.open_now === false && <span className="badge warn">Currently Closed</span>}
                        {f.distance_km != null && (
                          <span className="badge">
                            {f.distance_km} km
                            {f.travel_duration_min != null ? ` · ~${f.travel_duration_min} min (${f.distance_source === 'GOOGLE_ROUTES_API' ? 'Google Routes' : f.distance_source === 'OSRM_DRIVING_ROUTE' ? 'OSM Route' : 'Est.'})` : ''}
                          </span>
                        )}
                        {f.google_maps_rating != null && (
                          <span className="badge" title={result?.rating_disclaimer || 'User review rating only, not clinical quality'}>
                            <Star size={11} /> {f.google_maps_rating} ({f.review_count || 0} reviews · non-clinical)
                          </span>
                        )}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      {f.phone ? (
                        <a href={`tel:${f.phone}`} className="btn secondary" style={{ textDecoration: 'none' }}>
                          <PhoneCall size={14} /> Call
                        </a>
                      ) : (
                        <span className="badge muted">No phone listed</span>
                      )}
                      <a href={f.directions_url} target="_blank" rel="noopener noreferrer" className="btn secondary" style={{ textDecoration: 'none' }}>
                        <Navigation size={14} /> Directions
                      </a>
                      <button type="button" className="btn secondary" onClick={() => toggleSaveFacility(f)}>
                        {isSaved ? <BookmarkCheck size={14} /> : <Bookmark size={14} />} {isSaved ? 'Saved' : 'Save'}
                      </button>
                      {onSelectForAppointment && (
                        <button type="button" className="btn secondary" onClick={() => onSelectForAppointment(f)}>
                          Request Appt
                        </button>
                      )}
                      <button type="button" className="btn secondary" onClick={() => loadPlaceDetails(f.place_id)}>
                        <Clock size={14} /> {isExpanded ? 'Hide Details' : 'Hours & Info'}
                      </button>
                    </div>
                  </div>
                  {isExpanded && expandedPlace && (
                    <div style={{ background: '#F5F8F9', borderRadius: 10, padding: 10, fontSize: 12.5 }}>
                      {expandedPlace.opening_hours?.length > 0 && (
                        <div><b>Hours:</b> {expandedPlace.opening_hours.join(' | ')}</div>
                      )}
                      {expandedPlace.website && (
                        <div>
                          <b>Website:</b>{' '}
                          <a href={expandedPlace.website} target="_blank" rel="noopener noreferrer">
                            <Globe size={12} /> {expandedPlace.website}
                          </a>
                        </div>
                      )}
                      <div className="muted">Retrieved: {expandedPlace.retrieved_at}</div>
                    </div>
                  )}
                  <div className="small muted">Retrieved: {f.retrieved_at} · Source: {f.data_source}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Saved Facilities (place_id only per compliance) */}
      {saved.length > 0 && (
        <div className="panel">
          <h3>Saved Healthcare Places ({saved.length})</h3>
          <div className="doclist" style={{ marginTop: 8 }}>
            {saved.map((s) => (
              <div key={s.place_id} className="docrow">
                <div className="docicon"><BookmarkCheck size={15} /></div>
                <div style={{ flex: 1 }}>
                  <b>{s.facility_name}</b>
                  <span className="small muted">{s.category} · Saved {s.saved_at?.slice(0, 10)}</span>
                </div>
                {s.phone && (
                  <a href={`tel:${s.phone}`} className="btn secondary" style={{ textDecoration: 'none' }}>
                    <PhoneCall size={14} /> Call
                  </a>
                )}
                {s.google_maps_uri && (
                  <a href={s.google_maps_uri} target="_blank" rel="noopener noreferrer" className="btn secondary" style={{ textDecoration: 'none' }}>
                    <ExternalLink size={14} /> Map
                  </a>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
