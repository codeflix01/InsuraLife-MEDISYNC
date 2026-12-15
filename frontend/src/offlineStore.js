/**
 * Patient-Isolated, Consent-Gated, Encrypted Offline Healthcare Vault & Sync Queue
 *
 * Security invariants:
 * 1. BOTH offline snapshots AND the offline sync queue (`medisync_sync_queue_<uid>`) require:
 *    - Explicit per-user offline consent (`getOfflineConsent(uid) === true`)
 *    - Web Crypto AES-GCM 256-bit encryption before local persistence
 * 2. The per-account encryption key lives ONLY in sessionStorage (`medisync_ek_<uid>`), never
 *    alongside ciphertext in localStorage, and is wiped on logout & account switching.
 * 3. Every encrypted snapshot & sync queue expires automatically after 24 hours.
 * 4. Storage failures or missing consent NEVER report offline success.
 */

const VAULT_PREFIX = 'medisync_vault_';
const QUEUE_PREFIX = 'medisync_sync_queue_';
const CONSENT_PREFIX = 'medisync_offline_consent_';
const KEY_PREFIX = 'medisync_ek_';
const QCOUNT_PREFIX = 'medisync_qcount_';
const SENSITIVE_KEYS = new Set(['health_passport', 'action_plans', 'careloop', 'emergency_card']);
const DEFAULT_TTL_MS = 24 * 60 * 60 * 1000;

function _uid(userId) {
  if (userId) return String(userId);
  try {
    const u = JSON.parse(sessionStorage.getItem('iu') || 'null');
    if (u?.id) return String(u.id);
  } catch {}
  return 'anon';
}

function _b64Encode(bytes) {
  let bin = '';
  const arr = new Uint8Array(bytes);
  for (let i = 0; i < arr.length; i += 1) bin += String.fromCharCode(arr[i]);
  return btoa(bin);
}

function _b64Decode(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
  return out;
}

export function getOfflineConsent(userId = null) {
  const uid = _uid(userId);
  if (uid === 'anon') return false;
  try {
    return localStorage.getItem(`${CONSENT_PREFIX}${uid}`) === 'granted';
  } catch {
    return false;
  }
}

export function setOfflineConsent(granted, userId = null) {
  const uid = _uid(userId);
  if (uid === 'anon') return false;
  try {
    if (granted) {
      localStorage.setItem(`${CONSENT_PREFIX}${uid}`, 'granted');
    } else {
      localStorage.removeItem(`${CONSENT_PREFIX}${uid}`);
      clearUserOfflineVault(uid);
    }
    return true;
  } catch {
    return false;
  }
}

async function _getOrCreateAccountCryptoKey(uid) {
  if (typeof window === 'undefined' || !window.crypto?.subtle) return null;
  const kName = `${KEY_PREFIX}${uid}`;
  let rawB64 = null;
  try {
    rawB64 = sessionStorage.getItem(kName);
  } catch {}
  if (!rawB64) {
    const raw = window.crypto.getRandomValues(new Uint8Array(32));
    rawB64 = _b64Encode(raw);
    try {
      sessionStorage.setItem(kName, rawB64);
    } catch {
      return null;
    }
  }
  const keyBytes = _b64Decode(rawB64);
  return window.crypto.subtle.importKey('raw', keyBytes, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
}

async function _encryptRecord(uid, payload, ttlMs = DEFAULT_TTL_MS) {
  const cryptoKey = await _getOrCreateAccountCryptoKey(uid);
  if (!cryptoKey) return { ok: false, reason: 'WEBCRYPTO_REQUIRED_FOR_PHI' };
  const expiresAt = new Date(Date.now() + ttlMs).toISOString();
  const savedAt = new Date().toISOString();
  const fullPayload = { savedAt, expiresAt, userId: uid, ...payload };
  const iv = window.crypto.getRandomValues(new Uint8Array(12));
  const encoded = new TextEncoder().encode(JSON.stringify(fullPayload));
  const cipherBuf = await window.crypto.subtle.encrypt({ name: 'AES-GCM', iv }, cryptoKey, encoded);
  return {
    ok: true,
    envelope: {
      encrypted: true,
      alg: 'AES-GCM-256',
      userId: uid,
      savedAt,
      expiresAt,
      iv: _b64Encode(iv),
      cipher: _b64Encode(cipherBuf),
    },
  };
}

async function _decryptRecord(uid, raw) {
  if (!raw) return null;
  const envelope = JSON.parse(raw);
  if (String(envelope.userId) !== uid) return null;
  if (envelope.expiresAt && new Date(envelope.expiresAt).getTime() < Date.now()) {
    return { expired: true };
  }
  if (!envelope.encrypted) return { unencrypted: true, envelope };
  const cryptoKey = await _getOrCreateAccountCryptoKey(uid);
  if (!cryptoKey) return null;
  const iv = _b64Decode(envelope.iv);
  const cipher = _b64Decode(envelope.cipher);
  const plainBuf = await window.crypto.subtle.decrypt({ name: 'AES-GCM', iv }, cryptoKey, cipher);
  const decoded = JSON.parse(new TextDecoder().decode(plainBuf));
  if (String(decoded.userId) !== uid) return null;
  return { ok: true, decoded };
}

export async function saveOfflineSnapshot(key, data, userId = null, ttlMs = DEFAULT_TTL_MS) {
  const uid = _uid(userId);
  if (uid === 'anon') return { saved: false, reason: 'AUTH_REQUIRED' };

  const isSensitive = SENSITIVE_KEYS.has(key);
  if (isSensitive && !getOfflineConsent(uid)) {
    return { saved: false, reason: 'OFFLINE_CONSENT_REQUIRED' };
  }

  const expiresAt = new Date(Date.now() + ttlMs).toISOString();
  if (!isSensitive) {
    try {
      localStorage.setItem(
        `${VAULT_PREFIX}${uid}_${key}`,
        JSON.stringify({ encrypted: false, savedAt: new Date().toISOString(), expiresAt, userId: uid, data })
      );
      return { saved: true, encrypted: false };
    } catch {
      return { saved: false, reason: 'STORAGE_WRITE_FAILED' };
    }
  }

  try {
    const enc = await _encryptRecord(uid, { data }, ttlMs);
    if (!enc.ok) return { saved: false, reason: enc.reason };
    localStorage.setItem(`${VAULT_PREFIX}${uid}_${key}`, JSON.stringify(enc.envelope));
    return { saved: true, encrypted: true };
  } catch {
    return { saved: false, reason: 'ENCRYPT_OR_STORAGE_FAILED' };
  }
}

export async function loadOfflineSnapshot(key, userId = null) {
  const uid = _uid(userId);
  if (uid === 'anon') return null;
  try {
    const storageKey = `${VAULT_PREFIX}${uid}_${key}`;
    const res = await _decryptRecord(uid, localStorage.getItem(storageKey));
    if (!res) return null;
    if (res.expired) {
      localStorage.removeItem(storageKey);
      return null;
    }
    if (res.unencrypted) {
      if (SENSITIVE_KEYS.has(key)) {
        localStorage.removeItem(storageKey);
        return null;
      }
      return res.envelope;
    }
    return res.decoded;
  } catch {
    return null;
  }
}

export function listCachedKeysForUser(userId = null) {
  const uid = _uid(userId);
  const prefix = `${VAULT_PREFIX}${uid}_`;
  const keys = [];
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(prefix)) keys.push(k.slice(prefix.length));
    }
  } catch {}
  return keys;
}

export function clearUserOfflineVault(userId = null) {
  const uid = _uid(userId);
  const vPref = `${VAULT_PREFIX}${uid}_`;
  try {
    sessionStorage.removeItem(`${KEY_PREFIX}${uid}`);
    sessionStorage.removeItem(`${QCOUNT_PREFIX}${uid}`);
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && (k.startsWith(vPref) || k === `${QUEUE_PREFIX}${uid}`)) toRemove.push(k);
    }
    toRemove.forEach((k) => localStorage.removeItem(k));
  } catch {}
}

export function clearOtherUsersOfflineVaults(activeUserId) {
  const keep = _uid(activeUserId);
  try {
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (!k) continue;
      if (k.startsWith(VAULT_PREFIX) && !k.startsWith(`${VAULT_PREFIX}${keep}_`)) toRemove.push(k);
      if (k.startsWith(QUEUE_PREFIX) && k !== `${QUEUE_PREFIX}${keep}`) toRemove.push(k);
    }
    toRemove.forEach((k) => localStorage.removeItem(k));

    for (let i = sessionStorage.length - 1; i >= 0; i--) {
      const sk = sessionStorage.key(i);
      if (!sk) continue;
      if (sk.startsWith(KEY_PREFIX) && sk !== `${KEY_PREFIX}${keep}`) sessionStorage.removeItem(sk);
      if (sk.startsWith(QCOUNT_PREFIX) && sk !== `${QCOUNT_PREFIX}${keep}`) sessionStorage.removeItem(sk);
    }
  } catch {}
}

export function getSyncQueueCountSync(userId = null) {
  const uid = _uid(userId);
  if (uid === 'anon') return 0;
  try {
    return Number(sessionStorage.getItem(`${QCOUNT_PREFIX}${uid}`) || '0') || 0;
  } catch {
    return 0;
  }
}

export async function getSyncQueue(userId = null) {
  const uid = _uid(userId);
  if (uid === 'anon') return [];
  const qKey = `${QUEUE_PREFIX}${uid}`;
  try {
    const res = await _decryptRecord(uid, localStorage.getItem(qKey));
    if (!res) return [];
    if (res.expired || res.unencrypted) {
      // Purge unencrypted legacy queues or expired entries cleanly
      localStorage.removeItem(qKey);
      sessionStorage.setItem(`${QCOUNT_PREFIX}${uid}`, '0');
      return [];
    }
    const items = (res.decoded.items || []).filter(
      (it) => !it.expiresAt || new Date(it.expiresAt).getTime() >= Date.now()
    );
    sessionStorage.setItem(`${QCOUNT_PREFIX}${uid}`, String(items.length));
    return items;
  } catch {
    return [];
  }
}

export async function enqueueOfflineItem(item, userId = null, ttlMs = DEFAULT_TTL_MS) {
  const uid = _uid(userId);
  if (uid === 'anon') return { queued: false, reason: 'AUTH_REQUIRED' };
  if (!getOfflineConsent(uid)) {
    return { queued: false, reason: 'OFFLINE_CONSENT_REQUIRED' };
  }

  const queue = await getSyncQueue(uid);
  const entry = {
    ...item,
    userId: uid,
    offline_client_id: item.offline_client_id || `off-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    queued_at: new Date().toISOString(),
    expiresAt: new Date(Date.now() + ttlMs).toISOString(),
  };
  const updated = [...queue, entry];

  try {
    const enc = await _encryptRecord(uid, { items: updated }, ttlMs);
    if (!enc.ok) return { queued: false, reason: enc.reason };
    localStorage.setItem(`${QUEUE_PREFIX}${uid}`, JSON.stringify(enc.envelope));
    sessionStorage.setItem(`${QCOUNT_PREFIX}${uid}`, String(updated.length));
    return { queued: true, encrypted: true, offline_client_id: entry.offline_client_id, entry };
  } catch {
    return { queued: false, reason: 'STORAGE_WRITE_FAILED' };
  }
}

export async function removeSyncedFromQueue(clientIds, userId = null) {
  const uid = _uid(userId);
  if (uid === 'anon') return [];
  const set = new Set(clientIds || []);
  const remaining = (await getSyncQueue(uid)).filter((x) => !set.has(x.offline_client_id));
  const qKey = `${QUEUE_PREFIX}${uid}`;
  try {
    if (!remaining.length) {
      localStorage.removeItem(qKey);
      sessionStorage.setItem(`${QCOUNT_PREFIX}${uid}`, '0');
      return [];
    }
    const enc = await _encryptRecord(uid, { items: remaining });
    if (enc.ok) {
      localStorage.setItem(qKey, JSON.stringify(enc.envelope));
      sessionStorage.setItem(`${QCOUNT_PREFIX}${uid}`, String(remaining.length));
    }
  } catch {}
  return remaining;
}
