import React, { useEffect, useState } from 'react';
import { Bell, Download, Eye, FileText, HelpCircle, LockKeyhole, Settings, ShieldCheck, Trash2, WifiOff } from 'lucide-react';
import { request } from '../api';
import { getOfflineConsent, setOfflineConsent } from '../offlineStore';

export default function SettingsAndPrivacy({
  token,
  identity,
  appLang,
  setAppLang,
  largeText,
  setLargeText,
  setNotice,
  onDataCleared,
  onAccountDeleted,
  setView,
}) {
  const [confirmDel, setConfirmDel] = useState(false);
  const [showAcctDel, setShowAcctDel] = useState(false);
  const [delPassword, setDelPassword] = useState('');
  const [delPhrase, setDelPhrase] = useState('');
  const [delError, setDelError] = useState('');
  const [busy, setBusy] = useState(false);
  const [offlineVaultConsent, setOfflineVaultConsent] = useState(() => getOfflineConsent(identity?.id));
  const [prefs, setPrefs] = useState({
    preferred_language: appLang || 'en',
    accessibility_large_text: Boolean(largeText),
    notify_followups: true,
    notify_appointments: true,
    notify_security: true,
    accepted_terms_at: '',
    accepted_privacy_at: '',
    accepted_medical_disclaimer_at: '',
    onboarding_completed: false,
  });

  useEffect(() => {
    request('/api/auth/preferences', {}, token)
      .then((p) => {
        if (p) setPrefs(p);
      })
      .catch(() => {});
  }, [token]);

  const savePrefs = async (patch, msg = 'Preferences saved.') => {
    setBusy(true);
    try {
      const updated = await request('/api/auth/preferences', { method: 'PUT', body: JSON.stringify(patch) }, token);
      setPrefs(updated);
      if (patch.preferred_language && setAppLang) setAppLang(patch.preferred_language);
      if (typeof patch.accessibility_large_text === 'boolean' && setLargeText) {
        setLargeText(patch.accessibility_large_text);
      }
      setNotice(msg);
    } finally {
      setBusy(false);
    }
  };

  const exportMyData = async () => {
    setBusy(true);
    try {
      const data = await request('/api/auth/export', {}, token);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `medisync-dpdp-export-${identity?.username || 'user'}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice('Exported your complete DPDP health & audit record JSON.');
    } finally {
      setBusy(false);
    }
  };

  const deleteMyData = async () => {
    setBusy(true);
    try {
      const res = await request('/api/auth/my-data', { method: 'DELETE' }, token);
      setConfirmDel(false);
      setNotice(res.notice || 'Personal health records cleared.');
      if (onDataCleared) onDataCleared();
    } finally {
      setBusy(false);
    }
  };

  const deleteMyAccount = async (e) => {
    e.preventDefault();
    setDelError('');
    setBusy(true);
    try {
      const res = await request(
        '/api/auth/delete-account',
        { method: 'POST', body: JSON.stringify({ password: delPassword, confirm_text: delPhrase }) },
        token
      );
      if (res?.account_deleted) {
        setShowAcctDel(false);
        setNotice(res.notice || 'Account permanently deleted.');
        if (onAccountDeleted) onAccountDeleted();
      }
    } catch (err) {
      setDelError(err.message || 'Could not delete account.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack-lg">
      <div className="sectionhead">
        <div className="section-icon"><Settings size={21} /></div>
        <div>
          <h2>Settings, Privacy &amp; Accessibility</h2>
          <p>Manage regional language, accessible large text, notification settings, legal disclosures, support, and DPDP data controls.</p>
        </div>
      </div>

      <div className="two-cols">
        <div className="panel">
          <h3><Eye size={16} style={{ verticalAlign: 'middle' }} /> Language &amp; Accessibility</h3>
          <label style={{ marginTop: 0 }}>Preferred Interface &amp; Voice Language</label>
          <select
            value={prefs.preferred_language || appLang}
            onChange={(e) => savePrefs({ preferred_language: e.target.value }, 'Preferred language updated.')}
            disabled={busy}
          >
            <option value="en">English (India)</option>
            <option value="hi">हिन्दी (Hindi)</option>
            <option value="mr">मराठी (Marathi)</option>
            <option value="ta">தமிழ் (Tamil)</option>
          </select>
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 12, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={Boolean(prefs.accessibility_large_text)}
              onChange={(e) => savePrefs({ accessibility_large_text: e.target.checked }, 'Accessibility typography updated.')}
              style={{ width: 'auto' }}
            />
            <span>Large readable font size for low-vision &amp; elderly users</span>
          </label>
          <div className="btn-row" style={{ marginTop: 14 }}>
            <button type="button" className="btn secondary" onClick={() => setView('insuracall')}>
              <LockKeyhole size={14} /> InsuraCall Telephone PIN
            </button>
            <button type="button" className="btn secondary" onClick={() => setView('passport')}>
              <ShieldCheck size={14} /> QR Sharing &amp; Revocations
            </button>
          </div>
        </div>

        <div className="panel">
          <h3><Bell size={16} style={{ verticalAlign: 'middle' }} /> Notification Preferences</h3>
          <p className="small muted">Control in-app reminders and account alerts. Notifications never expose sensitive diagnostic details.</p>
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={Boolean(prefs.notify_followups)}
              onChange={(e) => savePrefs({ notify_followups: e.target.checked }, 'Follow-up alert preference saved.')}
              style={{ width: 'auto' }}
            />
            <span>CareLoop &amp; health follow-up reminders</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={Boolean(prefs.notify_appointments)}
              onChange={(e) => savePrefs({ notify_appointments: e.target.checked }, 'Appointment alert preference saved.')}
              style={{ width: 'auto' }}
            />
            <span>Appointment &amp; ASHA referral status updates</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={Boolean(prefs.notify_security)}
              onChange={(e) => savePrefs({ notify_security: e.target.checked }, 'Security alert preference saved.')}
              style={{ width: 'auto' }}
            />
            <span>Account, consent &amp; share-token security alerts</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer', marginTop: 10, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
            <input
              type="checkbox"
              checked={offlineVaultConsent}
              onChange={(e) => {
                const granted = e.target.checked;
                setOfflineConsent(granted, identity?.id);
                setOfflineVaultConsent(granted);
                setNotice(
                  granted
                    ? 'Encrypted offline vault enabled (AES-GCM 256-bit, 24h auto-expiry, wiped on logout).'
                    : 'Offline PHI storage revoked and local encrypted snapshots cleared.'
                );
              }}
              style={{ width: 'auto' }}
            />
            <span><WifiOff size={13} style={{ verticalAlign: 'middle' }} /> Explicitly allow AES-GCM encrypted offline caching of Passport &amp; Action Plans</span>
          </label>
          <div className="btn-row" style={{ marginTop: 14 }}>
            <button type="button" className="btn secondary" onClick={() => setView('support')}>
              <HelpCircle size={14} /> Help &amp; Support Desk
            </button>
          </div>
        </div>
      </div>

      <div className="two-cols">
        <div className="panel">
          <h3><FileText size={16} style={{ verticalAlign: 'middle' }} /> Terms, Privacy &amp; Medical Limitations</h3>
          <p className="small muted" style={{ lineHeight: 1.55 }}>
            <b>Medical Limitations:</b> InsuraLife MEDISYNC provides preliminary AI decision support, OCR report extraction, and healthcare navigation. It is <b>not</b> a substitute for qualified medical professionals, emergency services (112/108), or clinical validation.
          </p>
          <p className="small muted" style={{ lineHeight: 1.55 }}>
            <b>Privacy &amp; Terms:</b> Records are stored isolated per user ID. QR shares store SHA-256 opaque hashes and expire/revoke anytime. Telephone audio recordings are off by default unless consented.
          </p>
          <div className="small muted">
            Disclosure status:{' '}
            {prefs.accepted_medical_disclaimer_at
              ? `Accepted on ${String(prefs.accepted_medical_disclaimer_at).slice(0, 10)}`
              : 'Pending explicit acknowledgment'}
          </div>
          {!prefs.accepted_medical_disclaimer_at && (
            <div className="btn-row" style={{ marginTop: 10 }}>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() =>
                  savePrefs(
                    { accept_terms: true, accept_privacy: true, accept_medical_disclaimer: true, onboarding_completed: true },
                    'Privacy, Terms & Medical Limitations accepted.',
                  )
                }
              >
                Acknowledge Terms, Privacy &amp; Medical Notice
              </button>
            </div>
          )}
        </div>

        <div className="panel">
          <h3>DPDP Self-Service Data Export &amp; Deletion</h3>
          <p className="small muted">
            Download a portable JSON archive of your health passport, reports, action plans, and SHA-256 audit chain, or permanently clear your stored personal health records.
          </p>
          <div className="btn-row">
            <button type="button" className="btn" onClick={exportMyData} disabled={busy}>
              <Download size={14} /> Export My Data (JSON)
            </button>
            {!confirmDel ? (
              <button type="button" className="btn secondary" style={{ color: '#B91C1C', borderColor: '#F3CDCD' }} onClick={() => setConfirmDel(true)}>
                <Trash2 size={14} /> Delete My Health Records
              </button>
            ) : (
              <button type="button" className="btn" style={{ background: '#B91C1C', borderColor: '#B91C1C' }} onClick={deleteMyData} disabled={busy}>
                Confirm Permanent Deletion
              </button>
            )}
          </div>
          {!identity?.is_demo && (
            <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
              {!showAcctDel ? (
                <button type="button" className="textbtn" style={{ color: '#B91C1C' }} onClick={() => setShowAcctDel(true)}>
                  Permanently close &amp; delete my user account…
                </button>
              ) : (
                <form className="subbox" style={{ background: '#FEF5F5', borderColor: '#F3CDCD' }} onSubmit={deleteMyAccount}>
                  <p className="small muted" style={{ marginBottom: 8 }}>
                    Permanent erasure deletes your login profile, uploaded documents, lab records, chats, and tokens. An anonymized audit checksum is retained for compliance.
                  </p>
                  <label style={{ marginTop: 0 }}>Confirm Password (Reauthentication Required)</label>
                  <input type="password" value={delPassword} onChange={(e) => setDelPassword(e.target.value)} required placeholder="Enter current password" />
                  <label>Type DELETE to confirm</label>
                  <input value={delPhrase} onChange={(e) => setDelPhrase(e.target.value)} required placeholder="DELETE" />
                  {delError && <p className="small" style={{ color: '#B91C1C', margin: '8px 0 0' }}>{delError}</p>}
                  <div className="btn-row" style={{ marginTop: 10 }}>
                    <button type="submit" className="btn" style={{ background: '#B91C1C', borderColor: '#B91C1C' }} disabled={busy}>
                      Delete Account Permanently
                    </button>
                    <button type="button" className="btn secondary" onClick={() => { setShowAcctDel(false); setDelError(''); }}>
                      Cancel
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
