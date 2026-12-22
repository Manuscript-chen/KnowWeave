/* 知络 KnowWeave · 离线优先按需双向同步管理器（局域网瞬时直传 + 持久设备令牌 + 手机直连云同步 + 完整 Outbox 合并）
 * 支持 4 种跨端同步通道：
 *  1) 按需局域网瞬时双向同步（平时纯本地零断连；首次扫码签发持久设备令牌，支持多台手机与重装设备随时接入）
 *  2) 外部云存储 / 云数据库直连（WebDAV / Supabase / Turso / REST KV —— 手机端 4G/5G 脱离电脑也能直接推拉双向合并！）
 *  3) 学习账号同步（自托管服务端账号快照双向合并）
 *  4) 便携数据库快照包（.kwdb.json）离线导入导出与回滚
 * 严格安全约定：绝不同步或泄露任何 AI 模型 API Key、Token 或明文密码；敏感同步凭证仅存本机加密存储。
 */
import {
  api,
  cacheGet,
  cacheSet,
  disconnectLanPeer,
  discoverLanBackend,
  getApiBase,
  isLoopbackUrl,
  isMobileUnconfigured,
  isNativeMobileShell,
  listTrustedLanPeers,
  mergeUserPreferencesLww,
  normalizeBaseUrl,
  probeLanKnowWeave,
  resetLanCircuit,
  saveTrustedLanPeer,
  setApiBase,
} from './api.js?v=84';
import { retryLocalOp } from './boot_guard.js?v=84';
import {
  loadLocalLearnRules,
  nativeSecretGet,
  nativeSecretSet,
  saveLocalLearnRules,
} from './mobile_direct_llm.js?v=84';
import { registerSyncNoteOpHook } from './offline_api.js?v=84';
import { nativeSafeFetch, nativeStorageGet, nativeStorageSet } from './native_bridge.js?v=84';

const SYNC_META_KEY = 'kw_sync_meta_v2';
const SYNC_BUNDLE_KEY = 'kw_sync_bundle_v1';
const SYNC_OUTBOX_KEY = 'kw_sync_outbox_v1';
const SYNC_DEVICE_KEY = 'kw_sync_device_identity_v1';
const SYNC_CLOUD_CFG_KEY = 'kw_mobile_cloud_sync_cfg_v1';
const SYNC_AEAD_META_KEY = 'kw_sync_aead_meta_v1';
const SYNC_ACCOUNT_TOKEN_KEY = 'sync_account_token';
const IDB_NAME = 'knowweave_sync_db';
const IDB_STORE = 'bundles';

export const RELAY_PROTOCOL_VERSION = 'relay_protocol_v1';
export const RELAY_MIN_CLIENT_VERSION = '1.0';
export const AEAD_CIPHER = 'AES-256-GCM';

export function sanitizeNoLanIp(text) {
  return String(text || '').replace(/\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b/g, '局域网主机').trim();
}

/* ==================== 应用层 X25519 + HKDF-SHA256 + AES-256-GCM (relay_protocol_v1) 加密信封引擎 ==================== */
const _X25519_P = (1n << 255n) - 19n;
const _X25519_A24 = 121665n;

function _modP(x) {
  const r = x % _X25519_P;
  return r >= 0n ? r : r + _X25519_P;
}

function _modPowP(base, exp) {
  let result = 1n;
  let b = _modP(base);
  let e = exp;
  while (e > 0n) {
    if (e & 1n) result = (result * b) % _X25519_P;
    b = (b * b) % _X25519_P;
    e >>= 1n;
  }
  return result;
}

function _decodeLE(bytes) {
  let out = 0n;
  for (let i = 0; i < bytes.length; i++) {
    out |= BigInt(bytes[i]) << BigInt(8 * i);
  }
  return out;
}

function _encodeLE32(val) {
  let v = _modP(val);
  const out = new Uint8Array(32);
  for (let i = 0; i < 32; i++) {
    out[i] = Number(v & 0xffn);
    v >>= 8n;
  }
  return out;
}

function _x25519ScalarMult(scalarBytes, uBytes) {
  const kBytes = new Uint8Array(scalarBytes);
  kBytes[0] &= 248;
  kBytes[31] &= 127;
  kBytes[31] |= 64;
  const k = _decodeLE(kBytes);

  const uCopy = new Uint8Array(uBytes);
  uCopy[31] &= 127;
  const u = _modP(_decodeLE(uCopy));

  let x1 = u;
  let x2 = 1n;
  let z2 = 0n;
  let x3 = u;
  let z3 = 1n;
  let swap = 0n;

  for (let t = 254; t >= 0; t--) {
    const kt = (k >> BigInt(t)) & 1n;
    swap ^= kt;
    if (swap) {
      [x2, x3] = [x3, x2];
      [z2, z3] = [z3, z2];
    }
    swap = kt;
    const A = _modP(x2 + z2);
    const AA = _modP(A * A);
    const B = _modP(x2 - z2);
    const BB = _modP(B * B);
    const E = _modP(AA - BB);
    const C = _modP(x3 + z3);
    const D = _modP(x3 - z3);
    const DA = _modP(D * A);
    const CB = _modP(C * B);
    const sum = _modP(DA + CB);
    const diff = _modP(DA - CB);
    x3 = _modP(sum * sum);
    z3 = _modP(x1 * _modP(diff * diff));
    x2 = _modP(AA * BB);
    z2 = _modP(E * _modP(AA + _modP(_X25519_A24 * E)));
  }
  if (swap) {
    [x2, x3] = [x3, x2];
    [z2, z3] = [z3, z2];
  }
  return _encodeLE32(_modP(x2 * _modPowP(z2, _X25519_P - 2n)));
}

export function b64uEncodeBytes(bytes) {
  let bin = '';
  const u8 = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < u8.length; i++) bin += String.fromCharCode(u8[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function b64uDecodeBytes(str) {
  const s = String(str || '').trim();
  if (!s || !/^[A-Za-z0-9_-]+$/.test(s)) throw new Error('无效的 Base64URL 数据');
  const padded = s + '='.repeat((4 - (s.length % 4)) % 4);
  const bin = atob(padded.replace(/-/g, '+').replace(/_/g, '/'));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function x25519GenerateKeypair() {
  const priv = new Uint8Array(32);
  globalThis.crypto.getRandomValues(priv);
  const basePoint = new Uint8Array(32);
  basePoint[0] = 9;
  const pub = _x25519ScalarMult(priv, basePoint);
  return { privateKey: priv, publicKeyB64u: b64uEncodeBytes(pub) };
}

export function x25519SharedSecret(localPrivateKey, peerPublicKeyB64u) {
  const peerPub = b64uDecodeBytes(peerPublicKeyB64u);
  if (peerPub.length !== 32) throw new Error('对端 X25519 公钥长度无效');
  const shared = _x25519ScalarMult(localPrivateKey, peerPub);
  let zeroAcc = 0;
  for (let i = 0; i < shared.length; i++) zeroAcc |= shared[i];
  if (zeroAcc === 0) throw new Error('退化的 X25519 共享密钥已被拒绝');
  return shared;
}

async function _sha256Bytes(data) {
  const buf = await globalThis.crypto.subtle.digest('SHA-256', data);
  return new Uint8Array(buf);
}

function _bytesToHex(u8) {
  let out = '';
  for (let i = 0; i < u8.length; i++) out += u8[i].toString(16).padStart(2, '0');
  return out;
}

export async function computeAeadKeyId(sessionKeyBytes) {
  const h = await _sha256Bytes(sessionKeyBytes);
  return _bytesToHex(h).slice(0, 16);
}

export async function deriveAeadSessionKey({
  localPrivateKey,
  peerPublicKeyB64u,
  clientNonce,
  serverNonce,
  hostDeviceId,
  peerDeviceId,
}) {
  const shared = x25519SharedSecret(localPrivateKey, peerPublicKeyB64u);
  const enc = new TextEncoder();
  const salt = await _sha256Bytes(enc.encode(`${clientNonce}|${serverNonce}`));
  const info = enc.encode(`knowweave:${RELAY_PROTOCOL_VERSION}:aead:v1|${hostDeviceId}|${peerDeviceId}`);
  const hkdfKey = await globalThis.crypto.subtle.importKey('raw', shared, 'HKDF', false, ['deriveBits']);
  const bits = await globalThis.crypto.subtle.deriveBits(
    { name: 'HKDF', hash: 'SHA-256', salt, info },
    hkdfKey,
    256
  );
  return new Uint8Array(bits);
}

function _canonicalHeaderAad(header) {
  const sorted = {};
  for (const k of Object.keys(header).sort()) sorted[k] = header[k];
  return new TextEncoder().encode(JSON.stringify(sorted));
}

export async function sealAeadEnvelope(
  payload,
  { sessionKey, senderDeviceId, targetDeviceId, seq, ttl = 60, envelopeId = '', timestamp = null }
) {
  const keyU8 = sessionKey instanceof Uint8Array ? sessionKey : b64uDecodeBytes(sessionKey);
  const ts = timestamp == null ? Math.floor(Date.now() / 1000) : Math.floor(Number(timestamp));
  const rndEnv = new Uint8Array(8);
  globalThis.crypto.getRandomValues(rndEnv);
  const header = {
    protocol_version: RELAY_PROTOCOL_VERSION,
    min_client_version: RELAY_MIN_CLIENT_VERSION,
    envelope_id: envelopeId || `env_${_bytesToHex(rndEnv)}`,
    sender_device_id: String(senderDeviceId),
    target_device_id: String(targetDeviceId),
    key_id: await computeAeadKeyId(keyU8),
    seq: Number(seq),
    timestamp: ts,
    ttl: Number(ttl),
    cipher: AEAD_CIPHER,
  };
  const nonce = new Uint8Array(12);
  globalThis.crypto.getRandomValues(nonce);
  const aad = _canonicalHeaderAad(header);
  const plaintext = new TextEncoder().encode(JSON.stringify(payload));
  const aesKey = await globalThis.crypto.subtle.importKey('raw', keyU8, { name: 'AES-GCM' }, false, ['encrypt']);
  const ctAndTag = new Uint8Array(
    await globalThis.crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce, additionalData: aad, tagLength: 128 }, aesKey, plaintext)
  );
  const ciphertext = ctAndTag.subarray(0, ctAndTag.length - 16);
  const mac = ctAndTag.subarray(ctAndTag.length - 16);
  return {
    header,
    nonce: b64uEncodeBytes(nonce),
    ciphertext: b64uEncodeBytes(ciphertext),
    mac: b64uEncodeBytes(mac),
  };
}

export async function openAeadEnvelope(
  envelope,
  { sessionKey, expectedSenderDeviceId = '', expectedTargetDeviceId = '', minSeq = 1, enforceTtl = true }
) {
  const header = envelope?.header;
  if (!header || typeof header !== 'object') throw new Error('缺少加密信封路由头');
  if (header.protocol_version !== RELAY_PROTOCOL_VERSION) throw new Error('不支持的加密信封协议版本');
  if (header.cipher !== AEAD_CIPHER) throw new Error('不支持的加密套件');
  if (expectedSenderDeviceId && header.sender_device_id !== expectedSenderDeviceId) throw new Error('信封发送方标识不匹配');
  if (expectedTargetDeviceId && header.target_device_id !== expectedTargetDeviceId) throw new Error('信封目标标识不匹配');
  const seq = Number(header.seq);
  if (!Number.isInteger(seq) || seq < Number(minSeq)) throw new Error('检测到重放攻击：信封序号未单调递增');
  if (enforceTtl) {
    const nowTs = Math.floor(Date.now() / 1000);
    if (Math.abs(nowTs - Number(header.timestamp || 0)) > Number(header.ttl || 60)) {
      throw new Error('加密信封已过期');
    }
  }
  const keyU8 = sessionKey instanceof Uint8Array ? sessionKey : b64uDecodeBytes(sessionKey);
  const expectedKid = await computeAeadKeyId(keyU8);
  if (header.key_id !== expectedKid) throw new Error('会话密钥标识不匹配');

  const nonce = b64uDecodeBytes(envelope.nonce);
  const ct = b64uDecodeBytes(envelope.ciphertext);
  const mac = b64uDecodeBytes(envelope.mac);
  if (nonce.length !== 12 || mac.length !== 16) throw new Error('加密信封 Nonce 或认证标签受损');
  const combined = new Uint8Array(ct.length + mac.length);
  combined.set(ct, 0);
  combined.set(mac, ct.length);
  const aad = _canonicalHeaderAad(header);
  const aesKey = await globalThis.crypto.subtle.importKey('raw', keyU8, { name: 'AES-GCM' }, false, ['decrypt']);
  let plainBuf;
  try {
    plainBuf = await globalThis.crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: nonce, additionalData: aad, tagLength: 128 },
      aesKey,
      combined
    );
  } catch {
    throw new Error('加密信封验签失败：密文或路由头可能被篡改');
  }
  return JSON.parse(new TextDecoder().decode(plainBuf));
}

function _aeadSecretKey(serverKey) {
  const clean = String(serverKey || 'default')
    .toLowerCase()
    .replace(/[^a-z0-9._-]/g, '_')
    .slice(0, 48);
  return `sync_aead_key_${clean}`;
}

function _loadAllAeadMeta() {
  try {
    const raw = nativeStorageGet(SYNC_AEAD_META_KEY) || localStorage.getItem(SYNC_AEAD_META_KEY);
    return raw ? JSON.parse(raw) || {} : {};
  } catch {
    return {};
  }
}

function _saveAllAeadMeta(map) {
  try {
    const s = JSON.stringify(map);
    localStorage.setItem(SYNC_AEAD_META_KEY, s);
    nativeStorageSet(SYNC_AEAD_META_KEY, s);
  } catch {}
}

export async function derivePassphraseAeadKey(passphrase, namespace = 'default') {
  const cleanPass = String(passphrase || '').trim();
  if (cleanPass.length < 6) throw new Error('端到端加密口令至少需要 6 位字符');
  const enc = new TextEncoder();
  const salt = await _sha256Bytes(enc.encode(`knowweave:cloud_aead:v1:${namespace}`));
  const baseKey = await globalThis.crypto.subtle.importKey('raw', enc.encode(cleanPass), 'PBKDF2', false, ['deriveBits']);
  const bits = await globalThis.crypto.subtle.deriveBits(
    { name: 'PBKDF2', hash: 'SHA-256', salt, iterations: 200000 },
    baseKey,
    256
  );
  return new Uint8Array(bits);
}

export function getPeerAeadSession(serverNameOrUrl = '') {
  const metaMap = _loadAllAeadMeta();
  const trimmed = String(serverNameOrUrl || '').trim();
  const candidates = trimmed ? [trimmed] : [loadMeta().serverName, 'default'].filter(Boolean);
  for (const key of candidates) {
    const norm = _aeadSecretKey(key);
    const sessionKeyB64u = nativeSecretGet(norm) || '';
    const info = metaMap[norm];
    if (sessionKeyB64u && info?.hostDeviceId) {
      return { ...info, sessionKeyB64u };
    }
  }
  return null;
}

export function savePeerAeadSession(session, serverName = '', url = '') {
  if (!session?.sessionKeyB64u || !session?.hostDeviceId) return;
  const metaMap = _loadAllAeadMeta();
  const rawKeys = [];
  if (serverName) rawKeys.push(_aeadSecretKey(serverName));
  if (url) rawKeys.push(_aeadSecretKey(url));
  if (!rawKeys.length) rawKeys.push(_aeadSecretKey('default'));
  const keys = [...new Set(rawKeys)];
  const cleanMeta = {
    hostDeviceId: String(session.hostDeviceId),
    keyId: String(session.keyId || ''),
    txSeq: Number(session.txSeq || 0),
    rxSeq: Number(session.rxSeq || 0),
    protocolVersion: RELAY_PROTOCOL_VERSION,
  };
  const priorValues = new Map(keys.map((k) => [k, nativeSecretGet(k) || '']));
  const writtenKeys = [];
  for (const k of keys) {
    const ok = nativeSecretSet(k, session.sessionKeyB64u);
    if (!ok) {
      // Never wipe pre-existing valid encrypted keys on transient failure; restore prior values and only remove newly created keys
      for (const prevK of writtenKeys) {
        const prevVal = priorValues.get(prevK) || '';
        if (prevVal) nativeSecretSet(prevK, prevVal);
        else nativeSecretSet(prevK, '');
      }
      throw new Error('设备加密密钥库暂不可用，未能安全保存端到端同步会话密钥');
    }
    writtenKeys.push(k);
  }
  for (const k of keys) {
    metaMap[k] = cleanMeta;
  }
  _saveAllAeadMeta(metaMap);
}

export function clearPeerAeadSession(serverName = '', url = '') {
  const metaMap = _loadAllAeadMeta();
  const keys = [];
  if (serverName) keys.push(_aeadSecretKey(serverName));
  if (url) keys.push(_aeadSecretKey(url));
  if (!keys.length) keys.push(_aeadSecretKey('default'));
  for (const k of keys) {
    nativeSecretSet(k, '');
    delete metaMap[k];
  }
  _saveAllAeadMeta(metaMap);
}

function getAccountSyncToken() {
  return nativeSecretGet(SYNC_ACCOUNT_TOKEN_KEY) || '';
}

function loadMeta() {
  try {
    const raw = nativeStorageGet(SYNC_META_KEY) || localStorage.getItem(SYNC_META_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveMeta(patch) {
  const next = { ...loadMeta(), ...patch };
  // Never persist plaintext syncToken in localStorage or unencrypted SharedPreferences
  delete next.syncToken;
  try {
    const str = JSON.stringify(next);
    localStorage.setItem(SYNC_META_KEY, str);
    nativeStorageSet(SYNC_META_KEY, str);
  } catch {}
  return next;
}

/* ==================== 独立设备身份与持久设备令牌（支持多台手机 & 卸载重装独立识别） ==================== */
export function getLocalDeviceIdentity() {
  try {
    const raw = nativeStorageGet(SYNC_DEVICE_KEY) || localStorage.getItem(SYNC_DEVICE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed?.deviceId) {
        return {
          deviceId: String(parsed.deviceId),
          deviceName: String(parsed.deviceName || '知络手机端'),
        };
      }
    }
  } catch {}
  const rnd = Math.random().toString(36).slice(2, 6).toUpperCase() + Date.now().toString(36).slice(-2).toUpperCase();
  const isAndroid = typeof navigator !== 'undefined' && /Android/i.test(navigator.userAgent || '');
  const isIos = typeof navigator !== 'undefined' && /iPhone|iPad/i.test(navigator.userAgent || '');
  const prefix = isAndroid ? 'Android 手机' : isIos ? 'iOS 设备' : isNativeMobileShell() ? '知络手机' : '知络终端';
  const identity = {
    deviceId: `dev_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`,
    deviceName: `${prefix} · #${rnd.slice(0, 4)}`,
  };
  try {
    const s = JSON.stringify(identity);
    localStorage.setItem(SYNC_DEVICE_KEY, s);
    nativeStorageSet(SYNC_DEVICE_KEY, s);
  } catch {}
  return identity;
}

export function setLocalDeviceName(nextName) {
  const cur = getLocalDeviceIdentity();
  const clean = String(nextName || '').trim().slice(0, 48);
  if (!clean) return cur;
  const updated = { ...cur, deviceName: clean };
  try {
    const s = JSON.stringify(updated);
    localStorage.setItem(SYNC_DEVICE_KEY, s);
    nativeStorageSet(SYNC_DEVICE_KEY, s);
  } catch {}
  return updated;
}

function peerTokenKey(serverKey) {
  const clean = String(serverKey || 'default')
    .toLowerCase()
    .replace(/[^a-z0-9._-]/g, '_')
    .slice(0, 48);
  return `sync_dev_tok_${clean}`;
}

export function getPeerDeviceToken(serverNameOrUrl = '') {
  const meta = loadMeta();
  const k1 = serverNameOrUrl ? nativeSecretGet(peerTokenKey(serverNameOrUrl)) : '';
  if (k1) return k1;
  if (meta.serverName) {
    const k2 = nativeSecretGet(peerTokenKey(meta.serverName));
    if (k2) return k2;
  }
  return nativeSecretGet(peerTokenKey('default')) || '';
}

export function savePeerDeviceToken(token, serverName = '', url = '') {
  const clean = String(token || '').trim();
  if (!clean) return;
  const rawKeys = [peerTokenKey('default')];
  if (serverName) rawKeys.push(peerTokenKey(serverName));
  if (url) rawKeys.push(peerTokenKey(url));
  const keys = [...new Set(rawKeys)];
  const priorValues = new Map(keys.map((k) => [k, nativeSecretGet(k) || '']));
  const writtenKeys = [];
  for (const k of keys) {
    const ok = nativeSecretSet(k, clean);
    if (!ok) {
      for (const prevK of writtenKeys) {
        const prevVal = priorValues.get(prevK) || '';
        if (prevVal) nativeSecretSet(prevK, prevVal);
        else nativeSecretSet(prevK, '');
      }
      throw new Error('设备加密密钥库暂不可用，未能安全保存设备同步令牌');
    }
    writtenKeys.push(k);
  }
}

export function clearPeerDeviceTokens(serverName = '', url = '') {
  nativeSecretSet(peerTokenKey('default'), '');
  if (serverName) nativeSecretSet(peerTokenKey(serverName), '');
  if (url) nativeSecretSet(peerTokenKey(url), '');
}

/* ==================== 局域网连接策略：默认按需瞬时同步（ondemand），避免日常常驻频繁断连 ==================== */
export function getLanLinkPolicy() {
  const p = loadMeta().lanLinkPolicy;
  return p === 'live' ? 'live' : 'ondemand';
}

export function setLanLinkPolicy(policy = 'ondemand') {
  const next = policy === 'live' ? 'live' : 'ondemand';
  saveMeta({ lanLinkPolicy: next });
  if (isNativeMobileShell()) {
    if (next === 'ondemand') {
      disconnectLanPeer();
    } else {
      const lanUrl = loadMeta().lanUrl;
      if (lanUrl && !isLoopbackUrl(lanUrl)) {
        try {
          setApiBase(lanUrl);
        } catch {}
      }
    }
  }
  return next;
}

/* ==================== 本地离线 Outbox（记录删除墓碑 / 闪卡复习 / 做题与概念事件流水 / 变更统计） ==================== */
function loadOutbox() {
  try {
    const raw = nativeStorageGet(SYNC_OUTBOX_KEY) || localStorage.getItem(SYNC_OUTBOX_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    if (parsed && typeof parsed === 'object') {
      return {
        deleted_notes: Array.isArray(parsed.deleted_notes) ? parsed.deleted_notes : [],
        card_reviews: Array.isArray(parsed.card_reviews) ? parsed.card_reviews : [],
        attempts: Array.isArray(parsed.attempts) ? parsed.attempts : [],
        review_logs: Array.isArray(parsed.review_logs) ? parsed.review_logs : [],
        concept_behavior_events: Array.isArray(parsed.concept_behavior_events) ? parsed.concept_behavior_events : [],
        goals: Array.isArray(parsed.goals) ? parsed.goals : [],
        plan_completions: Array.isArray(parsed.plan_completions) ? parsed.plan_completions : [],
        prefs_dirty: Boolean(parsed.prefs_dirty),
        prefs_seq: Number(parsed.prefs_seq || 0),
      };
    }
  } catch {}
  return {
    deleted_notes: [],
    card_reviews: [],
    attempts: [],
    review_logs: [],
    concept_behavior_events: [],
    goals: [],
    plan_completions: [],
    prefs_dirty: false,
    prefs_seq: 0,
  };
}

function saveOutbox(ob) {
  const clean = {
    deleted_notes: Array.isArray(ob?.deleted_notes) ? ob.deleted_notes.slice(-200) : [],
    card_reviews: Array.isArray(ob?.card_reviews) ? ob.card_reviews.slice(-500) : [],
    attempts: Array.isArray(ob?.attempts) ? ob.attempts.slice(-500) : [],
    review_logs: Array.isArray(ob?.review_logs) ? ob.review_logs.slice(-500) : [],
    concept_behavior_events: Array.isArray(ob?.concept_behavior_events) ? ob.concept_behavior_events.slice(-500) : [],
    goals: Array.isArray(ob?.goals) ? ob.goals.slice(-100) : [],
    plan_completions: Array.isArray(ob?.plan_completions) ? ob.plan_completions.slice(-200) : [],
    prefs_dirty: Boolean(ob?.prefs_dirty),
    prefs_seq: Number(ob?.prefs_seq || 0),
  };
  try {
    const str = JSON.stringify(clean);
    localStorage.setItem(SYNC_OUTBOX_KEY, str);
    nativeStorageSet(SYNC_OUTBOX_KEY, str);
  } catch {}
  return clean;
}

function clearOutbox() {
  saveOutbox({
    deleted_notes: [],
    card_reviews: [],
    attempts: [],
    review_logs: [],
    concept_behavior_events: [],
    goals: [],
    plan_completions: [],
    prefs_dirty: false,
    prefs_seq: 0,
  });
}

function flushOutboxSnapshot(flushed, { fields = null } = {}) {
  if (!flushed || typeof flushed !== 'object') {
    clearOutbox();
    return;
  }
  const allow = Array.isArray(fields) ? new Set(fields) : null;
  const shouldFlush = (name) => !allow || allow.has(name);
  const cur = loadOutbox();
  const delKeys = new Set((flushed.deleted_notes || []).map((d) => `${d?.path || ''}|${d?.deleted_at || ''}`));
  const revKeys = new Set(
    (flushed.card_reviews || []).map((r) => String(r?.id || `${r?.card_id || ''}|${r?.rating || ''}|${r?.reviewed_at || ''}`))
  );
  const rlKeys = new Set(
    (flushed.review_logs || []).map((r) => String(r?.id || `${r?.card_id || ''}|${r?.rating || ''}|${r?.created || ''}`))
  );
  const attKeys = new Set((flushed.attempts || []).map((a) => `${a?.id || ''}|${a?.created || ''}|${a?.answer || ''}`));
  const cbeKeys = new Set((flushed.concept_behavior_events || []).map((e) => `${e?.id || ''}|${e?.created || ''}`));
  const goalSig = (g) =>
    `${g?.id || ''}|${g?.title || ''}|${g?.target_date || ''}|${g?.daily_minutes || ''}|${g?.active ?? ''}|${JSON.stringify(g?.concepts || [])}`;
  const goalKeys = new Set((flushed.goals || []).map(goalSig));
  const planKeys = new Set((flushed.plan_completions || []).map((p) => `${p?.index}|${p?.done ? 1 : 0}|${p?.date || ''}`));
  const curPrefsSeq = Number(cur.prefs_seq || 0);
  const flushedPrefsSeq = Number(flushed.prefs_seq || 0);
  saveOutbox({
    deleted_notes: shouldFlush('deleted_notes')
      ? (cur.deleted_notes || []).filter((d) => !delKeys.has(`${d?.path || ''}|${d?.deleted_at || ''}`))
      : cur.deleted_notes || [],
    card_reviews: shouldFlush('card_reviews')
      ? (cur.card_reviews || []).filter(
          (r) => !revKeys.has(String(r?.id || `${r?.card_id || ''}|${r?.rating || ''}|${r?.reviewed_at || ''}`))
        )
      : cur.card_reviews || [],
    attempts: shouldFlush('attempts')
      ? (cur.attempts || []).filter((a) => !attKeys.has(`${a?.id || ''}|${a?.created || ''}|${a?.answer || ''}`))
      : cur.attempts || [],
    review_logs: shouldFlush('review_logs')
      ? (cur.review_logs || []).filter(
          (r) => !rlKeys.has(String(r?.id || `${r?.card_id || ''}|${r?.rating || ''}|${r?.created || ''}`))
        )
      : cur.review_logs || [],
    concept_behavior_events: shouldFlush('concept_behavior_events')
      ? (cur.concept_behavior_events || []).filter((e) => !cbeKeys.has(`${e?.id || ''}|${e?.created || ''}`))
      : cur.concept_behavior_events || [],
    goals: shouldFlush('goals') ? (cur.goals || []).filter((g) => !goalKeys.has(goalSig(g))) : cur.goals || [],
    plan_completions: shouldFlush('plan_completions')
      ? (cur.plan_completions || []).filter((p) => !planKeys.has(`${p?.index}|${p?.done ? 1 : 0}|${p?.date || ''}`))
      : cur.plan_completions || [],
    prefs_dirty: shouldFlush('prefs_dirty')
      ? Boolean(cur.prefs_dirty && (!flushed.prefs_dirty || curPrefsSeq !== flushedPrefsSeq))
      : Boolean(cur.prefs_dirty),
    prefs_seq: curPrefsSeq,
  });
}

function collectLocalChatSessionsForSync() {
  const out = [];
  try {
    const cachedSess = cacheGet('/api/chat/sessions');
    const list = Array.isArray(cachedSess) ? cachedSess : [];
    for (const s of list.slice(0, 30)) {
      if (!s || !s.id || s.archived) continue;
      let msgs = [];
      try {
        const raw = nativeStorageGet(`kw_local_msgs_v1:${s.id}`);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (Array.isArray(parsed?.messages)) {
            msgs = parsed.messages
              .filter((m) => m && (m.role === 'user' || m.role === 'assistant') && String(m.content || '').trim())
              .slice(-40)
              .map((m, idx) => ({
                id: String(m.id || `${s.id}_m_${idx}`),
                role: m.role,
                content: String(m.content || '').slice(0, 12000),
                created: m.created || s.updated || new Date().toISOString(),
              }));
          }
        }
      } catch {}
      if (!msgs.length && !String(s.id).startsWith('local-')) continue;
      out.push({
        id: String(s.id),
        title: String(s.title || '手机同步对话').slice(0, 120),
        mode: String(s.mode || 'chat'),
        topic: String(s.topic || '').slice(0, 120),
        summary: String(s.summary || '').slice(0, 1500),
        created: s.created || new Date().toISOString(),
        updated: s.updated || new Date().toISOString(),
        pinned: s.pinned ? 1 : 0,
        messages: msgs,
      });
    }
  } catch {}
  return out;
}

function hydrateIncomingChatSessions(sessionsList = []) {
  if (!Array.isArray(sessionsList) || !sessionsList.length) return;
  try {
    const prev = Array.isArray(cacheGet('/api/chat/sessions')) ? cacheGet('/api/chat/sessions') : [];
    const byId = new Map();
    for (const s of prev) {
      if (s?.id) byId.set(String(s.id), { ...s });
    }
    for (const inc of sessionsList) {
      if (!inc?.id) continue;
      const sid = String(inc.id);
      const cur = byId.get(sid);
      if (!cur || String(inc.updated || '') >= String(cur.updated || '')) {
        byId.set(sid, {
          ...(cur || {}),
          id: sid,
          title: inc.title || cur?.title || '新对话',
          mode: inc.mode || cur?.mode || 'chat',
          topic: inc.topic || cur?.topic || '',
          summary: inc.summary || cur?.summary || '',
          created: inc.created || cur?.created || new Date().toISOString(),
          updated: inc.updated || cur?.updated || new Date().toISOString(),
          pinned: inc.pinned ? 1 : 0,
          archived: 0,
        });
      }
      if (Array.isArray(inc.messages) && inc.messages.length) {
        let localMsgs = [];
        try {
          const raw = nativeStorageGet(`kw_local_msgs_v1:${sid}`);
          if (raw) {
            const p = JSON.parse(raw);
            if (Array.isArray(p?.messages)) localMsgs = p.messages;
          }
        } catch {}
        const msgById = new Map();
        for (const m of localMsgs) {
          if (m?.id) msgById.set(String(m.id), m);
        }
        for (const m of inc.messages) {
          if (m?.id && !msgById.has(String(m.id))) msgById.set(String(m.id), m);
        }
        const mergedMsgs = [...msgById.values()].sort((a, b) => String(a.created || '').localeCompare(String(b.created || ''))).slice(-80);
        nativeStorageSet(`kw_local_msgs_v1:${sid}`, JSON.stringify({ messages: mergedMsgs }));
      }
    }
    const mergedList = [...byId.values()].sort((a, b) => String(b.updated || '').localeCompare(String(a.updated || ''))).slice(0, 60);
    cacheSet('/api/chat/sessions', mergedList);
  } catch {}
}

export async function getPendingOutboxCount() {
  const bundle = await getSyncedBundle();
  const dirtyNotePaths = new Set((bundle?.notes || []).filter((n) => n?.dirty && n?.path).map((n) => n.path));
  const locNotes = _readLocalJsonSync('kw_local_notes_v1', []);
  for (const n of Array.isArray(locNotes) ? locNotes : []) {
    if (n?.path && !/(?:^|\/)_private(?:\/|$)/i.test(String(n.path).replace(/\\/g, '/'))) dirtyNotePaths.add(n.path);
  }
  const dirtyNotes = dirtyNotePaths.size;
  const ob = loadOutbox();
  const locDelNotes = _readLocalJsonSync('kw_local_notes_deleted_v1', []);
  const delPaths = new Set([
    ...(ob.deleted_notes || []).map((d) => d?.path),
    ...(Array.isArray(locDelNotes) ? locDelNotes.map((d) => d?.path) : []),
  ].filter(Boolean));
  const deletedNotes = delPaths.size;
  const revKeySet = new Set();
  for (const cr of ob.card_reviews || []) {
    revKeySet.add(String(cr?.id || `${cr?.card_id || ''}|${cr?.rating || ''}|${cr?.reviewed_at || ''}`));
  }
  for (const rl of ob.review_logs || []) {
    revKeySet.add(String(rl?.id || `${rl?.card_id || ''}|${rl?.rating || ''}|${rl?.created || ''}`));
  }
  const cardReviews = revKeySet.size;
  const attempts = (ob.attempts || []).length;
  const conceptEvents = (ob.concept_behavior_events || []).length;
  const locGoals = _readLocalJsonSync('kw_local_goals_v1', []);
  const goals = Math.max((ob.goals || []).length, Array.isArray(locGoals) ? locGoals.length : 0);
  const planCompletions = (ob.plan_completions || []).length;
  const prefsDirty = ob.prefs_dirty ? 1 : 0;
  return {
    total: dirtyNotes + deletedNotes + cardReviews + attempts + conceptEvents + goals + planCompletions + prefsDirty,
    dirtyNotes,
    deletedNotes,
    cardReviews,
    attempts,
    conceptEvents,
    goals,
    planCompletions,
    prefsDirty,
  };
}

function _readLocalJsonSync(key, fallback) {
  try {
    const raw = nativeStorageGet(key) || (typeof localStorage !== 'undefined' ? localStorage.getItem(key) : '') || '';
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    return parsed ?? fallback;
  } catch {
    return fallback;
  }
}

function _collectAllDirtyNotesForSync(localBundle, effDevName) {
  const byPath = new Map();
  for (const n of localBundle?.notes || []) {
    if (!n?.path || !n.dirty) continue;
    if (/(?:^|\/)_private(?:\/|$)/i.test(String(n.path).replace(/\\/g, '/'))) continue;
    byPath.set(n.path, {
      path: n.path,
      content: n.content,
      base_sha256: n.base_sha256 || n.sha256 || '',
      base_hash: n.base_hash || n.hash || '',
      ...(n.base_mtime != null ? { base_mtime: n.base_mtime } : n.mtime != null ? { base_mtime: n.mtime } : {}),
      updated_at: n.updated || new Date().toISOString(),
      device_name: effDevName,
    });
  }
  const localNotes = _readLocalJsonSync('kw_local_notes_v1', []);
  for (const n of Array.isArray(localNotes) ? localNotes : []) {
    if (!n?.path || /(?:^|\/)_private(?:\/|$)/i.test(String(n.path).replace(/\\/g, '/'))) continue;
    const prev = byPath.get(n.path);
    if (!prev || String(n.updated || '') >= String(prev.updated_at || '')) {
      byPath.set(n.path, {
        path: n.path,
        content: String(n.content ?? n.body ?? ''),
        base_sha256: prev?.base_sha256 || '',
        base_hash: prev?.base_hash || '',
        updated_at: n.updated || new Date().toISOString(),
        device_name: effDevName,
      });
    }
  }
  return [...byPath.values()];
}

function _collectMergedDeletedNotesForSync(outbox) {
  const byPath = new Map();
  for (const d of outbox?.deleted_notes || []) {
    if (d?.path) byPath.set(d.path, { path: d.path, deleted_at: d.deleted_at || new Date().toISOString() });
  }
  const localDel = _readLocalJsonSync('kw_local_notes_deleted_v1', []);
  for (const d of Array.isArray(localDel) ? localDel : []) {
    if (!d?.path) continue;
    const prev = byPath.get(d.path);
    if (!prev || String(d.deleted_at || '') > String(prev.deleted_at || '')) {
      byPath.set(d.path, { path: d.path, deleted_at: d.deleted_at || new Date().toISOString() });
    }
  }
  return [...byPath.values()].slice(-200);
}

export function enqueueLocalNoteOpForSync(op = {}) {
  const type = String(op?.type || '').toLowerCase();
  const path = String(op?.path || '').trim();
  const oldPath = String(op?.old_path || '').trim();
  const now = op?.deleted_at || new Date().toISOString();
  if (!path && !oldPath) return null;

  if (type === 'delete') {
    recordLocalDeletedNoteForSync(path || oldPath).catch(() => {});
    return { type: 'delete', path: path || oldPath, deleted_at: now };
  }
  if (type === 'rename' && oldPath && oldPath !== path) {
    recordLocalDeletedNoteForSync(oldPath).catch(() => {});
  }
  if (path && op?.content !== undefined) {
    saveLocalDraftNoteForSync(path, String(op.content)).catch(() => {});
  }
  return { type: type || 'write', path, old_path: oldPath, updated_at: now };
}

registerSyncNoteOpHook(enqueueLocalNoteOpForSync);

export async function recordLocalPlanCompletionForSync(index, done = true, dateStr = '') {
  const idx = Number(index);
  if (!Number.isInteger(idx) || idx < 0) return null;
  const ob = loadOutbox();
  ob.plan_completions = [
    ...(ob.plan_completions || []).filter((x) => !(x.index === idx && (x.date || '') === (dateStr || ''))),
    { index: idx, done: Boolean(done), date: dateStr || new Date().toISOString().slice(0, 10) },
  ];
  saveOutbox(ob);
  const bundle = await getSyncedBundle();
  if (bundle?.learn?.plan && Array.isArray(bundle.learn.plan.blocks) && bundle.learn.plan.blocks[idx]) {
    bundle.learn.plan.blocks[idx] = { ...bundle.learn.plan.blocks[idx], done: Boolean(done) };
    const total = bundle.learn.plan.blocks.length;
    const doneCnt = bundle.learn.plan.blocks.filter((b) => b.done).length;
    bundle.learn.plan.progress = { done: doneCnt, total, ratio: total ? doneCnt / total : 0 };
    await idbSet('latest', bundle);
    cacheSet('/api/learn/plan', bundle.learn.plan);
    return bundle.learn.plan;
  }
  return null;
}

export async function recordLocalGoalForSync(goal) {
  if (!goal || !goal.title) return null;
  const g = {
    id: goal.id || `mob_goal_${Date.now().toString(36)}`,
    title: String(goal.title).trim(),
    target_date: goal.target_date || null,
    daily_minutes: Number(goal.daily_minutes || 60),
    concepts: Array.isArray(goal.concepts) ? goal.concepts : [],
    active: goal.active !== false ? 1 : 0,
    created: goal.created || new Date().toISOString(),
  };
  const ob = loadOutbox();
  ob.goals = [g, ...(ob.goals || []).filter((x) => x.id !== g.id)];
  saveOutbox(ob);
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  bundle.learn = bundle.learn || {};
  const curGoals = Array.isArray(bundle.learn.goals) ? bundle.learn.goals : [];
  bundle.learn.goals = [g, ...curGoals.filter((x) => x.id !== g.id)];
  await idbSet('latest', bundle);
  cacheSet('/api/learn/goals', bundle.learn.goals);
  cacheSet('daily_bundle', null);
  return g;
}

export async function recordLocalStudyPlanForSync({
  title,
  target_date = null,
  daily_minutes = 60,
  major = '',
  concepts = [],
  blocks = [],
} = {}) {
  const cleanTitle = String(title || '').trim();
  if (!cleanTitle) return null;
  const nowIso = new Date().toISOString();
  const todayIso = nowIso.slice(0, 10);
  const ts = Date.now().toString(36);
  const safeMinutes = Math.max(10, Math.min(720, Math.round(Number(daily_minutes) || 60)));

  const normConcepts = (Array.isArray(concepts) ? concepts : [])
    .map((c, idx) => {
      const name = String(c?.name || c?.title || '').trim();
      if (!name) return null;
      return {
        id: c?.id || `mob_c_${ts}_${idx}`,
        name,
        subject: String(c?.subject || major || '综合学习').trim(),
        summary: String(c?.summary || c?.detail || '').trim(),
        status: idx === 0 ? 'learning' : 'new',
        mastery: idx === 0 ? 0.15 : 0,
        kind: 'concept',
      };
    })
    .filter(Boolean);

  const g = {
    id: `mob_goal_${ts}`,
    title: cleanTitle,
    target_date: target_date || null,
    daily_minutes: safeMinutes,
    concepts: normConcepts.map((c) => c.name),
    active: 1,
    is_primary: true,
    created: nowIso,
  };

  const ob = loadOutbox();
  ob.goals = [g, ...(ob.goals || []).filter((x) => x.id !== g.id)];
  saveOutbox(ob);

  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {}, graph: { nodes: [], links: [] } };
  bundle.learn = bundle.learn || {};
  bundle.graph = bundle.graph || { nodes: [], links: [] };

  const curGoals = Array.isArray(bundle.learn.goals) ? bundle.learn.goals : [];
  bundle.learn.goals = [g, ...curGoals.filter((x) => x.id !== g.id)];

  const existingNodes = Array.isArray(bundle.graph.nodes) ? [...bundle.graph.nodes] : [];
  const byName = new Map(existingNodes.map((n) => [String(n?.name || '').trim().toLowerCase(), n]));
  const linkedIds = [];
  for (const nc of normConcepts) {
    const key = nc.name.toLowerCase();
    const hit = byName.get(key);
    if (hit) {
      linkedIds.push(hit.id);
    } else {
      existingNodes.push(nc);
      byName.set(key, nc);
      linkedIds.push(nc.id);
    }
  }
  bundle.graph.nodes = existingNodes;

  const existingLinks = Array.isArray(bundle.graph.links)
    ? [...bundle.graph.links]
    : Array.isArray(bundle.graph.edges)
      ? [...bundle.graph.edges]
      : [];
  const linkKey = (s, t) => `${s}-->${t}`;
  const seenLinks = new Set(existingLinks.map((e) => linkKey(e.source, e.target)));
  for (let i = 0; i < linkedIds.length - 1; i++) {
    const k = linkKey(linkedIds[i], linkedIds[i + 1]);
    if (!seenLinks.has(k)) {
      existingLinks.push({ source: linkedIds[i], target: linkedIds[i + 1], relation: 'prerequisite' });
      seenLinks.add(k);
    }
  }
  bundle.graph.links = existingLinks;
  bundle.graph.edges = existingLinks;
  bundle.graph.subjects = [...new Set(existingNodes.map((n) => String(n?.subject || '').trim()).filter(Boolean))];

  const normBlocks = (Array.isArray(blocks) && blocks.length
    ? blocks
    : normConcepts.slice(0, 4).map((c, idx) => ({
        kind: idx === 0 ? 'study' : 'practice',
        title: c.name,
        concept_id: linkedIds[idx] || c.id,
        concept_name: c.name,
        subject: c.subject,
        detail: c.summary || `围绕「${c.name}」完成直觉理解与例题检验`,
        minutes: Math.max(10, Math.round(safeMinutes / Math.max(1, Math.min(4, normConcepts.length)))),
        done: false,
      }))
  ).map((b, idx) => ({
    kind: b?.kind || 'study',
    title: String(b?.title || normConcepts[idx]?.name || cleanTitle).trim(),
    concept_id: b?.concept_id || linkedIds[idx] || '',
    concept_name: String(b?.concept_name || normConcepts[idx]?.name || b?.title || '').trim(),
    subject: String(b?.subject || normConcepts[idx]?.subject || major || '').trim(),
    detail: String(b?.detail || normConcepts[idx]?.summary || '').trim(),
    minutes: Math.max(5, Math.min(180, Math.round(Number(b?.minutes) || 20))),
    done: Boolean(b?.done),
  }));

  const minutesTotal = normBlocks.reduce((acc, b) => acc + Number(b.minutes || 0), 0) || safeMinutes;
  const firstNode = normConcepts[0] || null;
  const planObj = {
    date: todayIso,
    total_minutes: minutesTotal,
    blocks: normBlocks,
    progress: { done: 0, total: normBlocks.length, ratio: 0, minutes_total: minutesTotal },
    mainline: firstNode
      ? {
          topic: firstNode.name,
          concept_id: linkedIds[0] || firstNode.id,
          subject: firstNode.subject,
          summary: firstNode.summary || `围绕「${cleanTitle}」稳步推进今日主线`,
          source: 'goal',
        }
      : null,
  };
  bundle.learn.plan = planObj;

  await idbSet('latest', bundle);
  cacheSet('/api/learn/goals', bundle.learn.goals);
  cacheSet('/api/learn/plan', planObj);
  cacheSet('/api/graph', { nodes: bundle.graph.nodes, edges: existingLinks, links: existingLinks, subjects: bundle.graph.subjects });
  cacheSet('/api/graph/concepts', bundle.graph.nodes);
  cacheSet('daily_bundle', null);

  return {
    goal: g,
    concepts: normConcepts,
    plan: planObj,
    drafts_created: 0,
  };
}

export async function toggleLocalGoalForSync(goalId, active) {
  const gid = String(goalId || '').trim();
  if (!gid) return null;
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  bundle.learn = bundle.learn || {};
  const curGoals = Array.isArray(bundle.learn.goals) ? [...bundle.learn.goals] : [];
  let updated = null;
  bundle.learn.goals = curGoals.map((g) => {
    if (String(g?.id) !== gid) return g;
    updated = { ...g, active: active ? 1 : 0 };
    return updated;
  });
  const ob = loadOutbox();
  if (updated) {
    ob.goals = [updated, ...(ob.goals || []).filter((x) => String(x?.id) !== gid)];
    saveOutbox(ob);
  }
  await idbSet('latest', bundle);
  cacheSet('/api/learn/goals', bundle.learn.goals);
  cacheSet('daily_bundle', null);
  return updated;
}

export async function deleteLocalGoalForSync(goalId) {
  const gid = String(goalId || '').trim();
  if (!gid) return false;
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  bundle.learn = bundle.learn || {};
  bundle.learn.goals = (Array.isArray(bundle.learn.goals) ? bundle.learn.goals : []).filter((g) => String(g?.id) !== gid);
  if (!bundle.learn.goals.some((g) => g && g.active !== false)) {
    bundle.learn.plan = {
      date: new Date().toISOString().slice(0, 10),
      total_minutes: Number(bundle.learn.profile?.daily_minutes || 60),
      blocks: [],
      progress: { done: 0, total: 0, ratio: 0 },
    };
  }
  const ob = loadOutbox();
  ob.goals = (ob.goals || []).filter((x) => String(x?.id) !== gid);
  saveOutbox(ob);
  await idbSet('latest', bundle);
  cacheSet('/api/learn/goals', bundle.learn.goals);
  cacheSet('/api/learn/plan', bundle.learn.plan);
  cacheSet('daily_bundle', null);
  return true;
}

export async function saveLocalUserPreferencesForSync(patch = {}) {
  let cur = {};
  try {
    const raw = nativeStorageGet('kw_local_prefs_v1') || localStorage.getItem('kw_local_prefs_v1');
    if (raw) cur = JSON.parse(raw) || {};
  } catch {}
  const nowTs = Date.now();
  const next = {
    ...cur,
    ...(patch.appearance ? { appearance: { ...(cur.appearance || {}), ...patch.appearance }, appearance_updated_at: nowTs } : {}),
    ...(patch.profile ? { profile: { ...(cur.profile || {}), ...patch.profile }, profile_updated_at: nowTs } : {}),
    ...(patch.interaction ? { interaction: { ...(cur.interaction || {}), ...patch.interaction } } : {}),
  };
  try {
    const str = JSON.stringify(next);
    localStorage.setItem('kw_local_prefs_v1', str);
    nativeStorageSet('kw_local_prefs_v1', str);
    cacheSet('/api/system/preferences', next);
  } catch {}
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  bundle.user_preferences = next;
  if (patch.profile) {
    bundle.learn = bundle.learn || {};
    bundle.learn.profile = {
      ...(bundle.learn.profile || {}),
      name:
        patch.profile.display_name !== undefined
          ? String(next.profile?.display_name || '').trim()
          : bundle.learn.profile?.name,
      stage: next.profile?.stage ?? bundle.learn.profile?.stage,
      grade: next.profile?.grade ?? bundle.learn.profile?.grade,
      major: next.profile?.major ?? bundle.learn.profile?.major,
      learning_tracks: next.profile?.learning_tracks ?? bundle.learn.profile?.learning_tracks,
      daily_minutes: next.profile?.daily_minutes ?? bundle.learn.profile?.daily_minutes,
    };
    cacheSet('/api/learn/profile', bundle.learn.profile);
  }
  await idbSet('latest', bundle);
  const ob = loadOutbox();
  ob.prefs_dirty = true;
  ob.prefs_seq = Number(ob.prefs_seq || 0) + 1;
  saveOutbox(ob);
  return next;
}

export async function recordLocalDeletedNoteForSync(notePath) {
  const p = String(notePath || '').trim();
  if (!p) return null;
  const now = new Date().toISOString();
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  if (Array.isArray(bundle.notes)) {
    bundle.notes = bundle.notes.filter((n) => n?.path !== p);
    await idbSet('latest', bundle);
    saveMeta({ counts: summarizeBundleCounts(bundle) });
  }
  const ob = loadOutbox();
  ob.deleted_notes = [{ path: p, deleted_at: now }, ...ob.deleted_notes.filter((d) => d.path !== p)];
  saveOutbox(ob);
  return { path: p, deleted_at: now };
}

export async function recordLocalCardReviewForSync(cardId, rating) {
  const cid = String(cardId || '').trim();
  const r = Number(rating);
  if (!cid || ![1, 2, 3, 4].includes(r)) return null;
  const now = new Date().toISOString();
  const rid = `rl_mob_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
  const ob = loadOutbox();
  ob.card_reviews.push({ id: rid, card_id: cid, rating: r, reviewed_at: now });
  ob.review_logs = [...(ob.review_logs || []), { id: rid, card_id: cid, rating: r, elapsed_days: 0, created: now }];
  saveOutbox(ob);

  // 本地估算下次复习时间并更新离线缓存卡片（连回电脑/云端时由 FSRS 精确重放）
  const nextDays = r === 1 ? 0 : r === 2 ? 1 : r === 3 ? 3 : 7;
  const dueIso = new Date(Date.now() + nextDays * 86400000).toISOString();
  const bundle = await getSyncedBundle();
  if (bundle?.learn && Array.isArray(bundle.learn.cards)) {
    const idx = bundle.learn.cards.findIndex((c) => String(c.id) === cid);
    if (idx >= 0) {
      bundle.learn.cards[idx] = {
        ...bundle.learn.cards[idx],
        due: dueIso,
        last_review: now,
        reps: Number(bundle.learn.cards[idx].reps || 0) + 1,
      };
      bundle.learn.review_logs = [...(bundle.learn.review_logs || []), { id: rid, card_id: cid, rating: r, elapsed_days: 0, created: now }];
      await idbSet('latest', bundle);
    }
  }
  return { id: rid, card_id: cid, rating: r, due: dueIso, offline_queued: true };
}

export async function recordLocalAttemptForSync(attempt) {
  if (!attempt || !attempt.question_id) return null;
  const now = attempt.created || new Date().toISOString();
  const entry = {
    id: String(attempt.id || `att_mob_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`),
    question_id: String(attempt.question_id),
    session_id: attempt.session_id ? String(attempt.session_id) : null,
    answer: String(attempt.answer || ''),
    correct: attempt.correct ? 1 : 0,
    score: attempt.score != null ? Number(attempt.score) : attempt.correct ? 1.0 : 0.0,
    feedback: String(attempt.feedback || ''),
    cause: String(attempt.cause || ''),
    created: now,
  };
  const ob = loadOutbox();
  ob.attempts = [...(ob.attempts || []).filter((x) => x.id !== entry.id), entry];
  saveOutbox(ob);
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  bundle.learn = bundle.learn || {};
  const cur = Array.isArray(bundle.learn.attempts) ? bundle.learn.attempts : [];
  bundle.learn.attempts = [...cur.filter((x) => x.id !== entry.id), entry];
  await idbSet('latest', bundle);
  return entry;
}

export async function recordLocalConceptEventForSync(ev) {
  if (!ev || !ev.event_type) return null;
  const now = ev.created || new Date().toISOString();
  const entry = {
    id: String(ev.id || `cbe_mob_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`),
    concept_id: String(ev.concept_id || ''),
    concept_name: String(ev.concept_name || ''),
    concept_subject: ev.concept_subject ?? null,
    event_type: String(ev.event_type),
    payload: ev.payload && typeof ev.payload === 'object' ? { ...ev.payload } : {},
    created: now,
  };
  const ob = loadOutbox();
  ob.concept_behavior_events = [...(ob.concept_behavior_events || []).filter((x) => x.id !== entry.id), entry];
  saveOutbox(ob);
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], graph: {}, learn: {} };
  bundle.graph = bundle.graph || { nodes: [], edges: [], concept_behavior_events: [] };
  const cur = Array.isArray(bundle.graph.concept_behavior_events) ? bundle.graph.concept_behavior_events : [];
  bundle.graph.concept_behavior_events = [...cur.filter((x) => x.id !== entry.id), entry];
  if (entry.event_type === 'user_manual_mastery' && Array.isArray(bundle.graph.nodes)) {
    const idx = bundle.graph.nodes.findIndex((n) => n?.id && n.id === entry.concept_id);
    if (idx >= 0) {
      const mVal = entry.payload?.mastery != null ? Number(entry.payload.mastery) : bundle.graph.nodes[idx].mastery;
      const stVal = entry.payload?.status || (mVal >= 0.8 ? 'mastered' : mVal > 0 ? 'learning' : 'new');
      bundle.graph.nodes[idx] = { ...bundle.graph.nodes[idx], mastery: mVal, status: stVal, updated: now };
    }
  }
  await idbSet('latest', bundle);
  return entry;
}

/* ==================== IndexedDB 离线大包持久化 ==================== */
function openIDB() {
  return new Promise((resolve) => {
    if (typeof window === 'undefined' || !window.indexedDB) {
      resolve(null);
      return;
    }
    try {
      const req = indexedDB.open(IDB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(IDB_STORE)) {
          db.createObjectStore(IDB_STORE);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

function buildCompactLocalStorageMirror(bundle) {
  if (!bundle || typeof bundle !== 'object') return bundle;
  // localStorage 上限约 5MB：剥离超大知识库 PDF 正文（完整正文保存在 IndexedDB 与 window.__KW_SYNC_BUNDLE__ 中），
  // 确保专业设置、学习计划、聊天记录、笔记、记忆与图谱绝不会因 QuotaExceededError 被整包丢弃！
  return {
    ...bundle,
    kb_docs: Array.isArray(bundle.kb_docs)
      ? bundle.kb_docs.map((d) => ({
          ...d,
          text: String(d?.text || '').slice(0, 1200),
        }))
      : [],
    media_lessons: Array.isArray(bundle.media_lessons)
      ? bundle.media_lessons.map((m) => ({
          ...m,
          transcript: Array.isArray(m?.transcript) ? m.transcript.slice(0, 30) : [],
        }))
      : [],
  };
}

async function idbSet(key, value) {
  if (key === 'latest' && typeof window !== 'undefined') {
    window.__KW_SYNC_BUNDLE__ = value;
  }
  await retryLocalOp(async () => {
    const db = await openIDB();
    if (db) {
      await new Promise((resolve, reject) => {
        try {
          const tx = db.transaction(IDB_STORE, 'readwrite');
          tx.objectStore(IDB_STORE).put(value, key);
          tx.oncomplete = () => resolve();
          tx.onerror = () => reject(tx.error || new Error('idb_write_error'));
        } catch (err) {
          reject(err);
        }
      });
    }
    if (key === 'latest') {
      try {
        const fullStr = JSON.stringify(value);
        if (fullStr.length <= 2_200_000) {
          localStorage.setItem(SYNC_BUNDLE_KEY, fullStr);
        } else {
          localStorage.setItem(SYNC_BUNDLE_KEY, JSON.stringify(buildCompactLocalStorageMirror(value)));
        }
      } catch {
        try {
          const compact = buildCompactLocalStorageMirror(value);
          // 极端容量紧张时进一步裁剪知识库摘要，优先保证偏好/计划/会话/笔记 100% 留存
          compact.kb_docs = (compact.kb_docs || []).map((d) => ({ ...d, text: '' }));
          localStorage.setItem(SYNC_BUNDLE_KEY, JSON.stringify(compact));
        } catch {}
      }
    }
  }, 2, 80).catch(() => {});
}

export async function hydrateSyncedBundleToMemory() {
  const b = await idbGet('latest', { bypassMem: true });
  if (b && typeof window !== 'undefined') {
    window.__KW_SYNC_BUNDLE__ = b;
  }
  return b;
}

async function idbGet(key, { bypassMem = false } = {}) {
  if (key === 'latest' && !bypassMem && typeof window !== 'undefined' && window.__KW_SYNC_BUNDLE__) {
    return window.__KW_SYNC_BUNDLE__;
  }
  try {
    const dbVal = await retryLocalOp(async () => {
      const db = await openIDB();
      if (!db) return null;
      return await new Promise((resolve, reject) => {
        try {
          const tx = db.transaction(IDB_STORE, 'readonly');
          const req = tx.objectStore(IDB_STORE).get(key);
          req.onsuccess = () => resolve(req.result || null);
          req.onerror = () => reject(req.error || new Error('idb_read_error'));
        } catch (err) {
          reject(err);
        }
      });
    }, 2, 80);
    if (dbVal) {
      if (key === 'latest' && typeof window !== 'undefined') window.__KW_SYNC_BUNDLE__ = dbVal;
      return dbVal;
    }
  } catch {}
  if (key === 'latest') {
    try {
      const raw = localStorage.getItem(SYNC_BUNDLE_KEY);
      const parsed = raw ? JSON.parse(raw) : null;
      if (parsed && typeof window !== 'undefined') window.__KW_SYNC_BUNDLE__ = parsed;
      return parsed;
    } catch {
      return null;
    }
  }
  return null;
}

function summarizeBundleCounts(bundle) {
  return {
    notes: (bundle?.notes || []).filter((n) => !n.is_memory).length,
    memory_files: (bundle?.notes || []).filter((n) => n.is_memory).length,
    memories: (bundle?.memories || []).length,
    kb_docs: (bundle?.kb_docs || []).length,
    goals: (bundle?.learn?.goals || []).length,
    plan_blocks: (bundle?.learn?.plan?.blocks || []).length,
    questions: (bundle?.learn?.questions || []).length,
    chat_sessions: (bundle?.chat_sessions || []).length,
  };
}

/* ==================== 配对码编解码（紧凑二维码 URI + 兼容全量 KWPAIR 文本码） ==================== */
function compactHostPort(rawUrl) {
  try {
    const u = new URL(normalizeBaseUrl(rawUrl));
    return u.protocol === 'https:' ? `https://${u.host}` : u.host;
  } catch {
    return String(rawUrl || '').replace(/^https?:\/\//i, '').replace(/\/+$/, '');
  }
}

function _isRawPrivateIpv4Url(rawUrl) {
  try {
    const u = new URL(normalizeBaseUrl(rawUrl));
    return /^(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})$/.test(u.hostname);
  } catch {
    return false;
  }
}

export function encodeCompactQrPairUri(rawUrl, pin = '', extraUrls = [], serverName = '', { publicKey = '', hostDeviceId = '' } = {}) {
  const clean = normalizeBaseUrl(rawUrl);
  if (!clean) return '';
  const params = new URLSearchParams();
  params.set('u', compactHostPort(clean));
  const alts = [...new Set((extraUrls || []).map((x) => normalizeBaseUrl(x)).filter((u) => u && u !== clean && !isLoopbackUrl(u) && !_isRawPrivateIpv4Url(u)))].slice(0, 2);
  if (alts.length) params.set('a', alts.map(compactHostPort).join(','));
  if (pin) params.set('pin', String(pin).trim());
  if (publicKey) params.set('pk', String(publicKey).trim());
  if (hostDeviceId) params.set('did', String(hostDeviceId).trim());
  params.set('v', '1');
  if (serverName) params.set('n', sanitizeNoLanIp(serverName).slice(0, 16));
  return `knowweave://pair?${params.toString()}`;
}

export function encodeDevicePairCode(rawUrl, pin = '', ttlMinutes = 15, extraUrls = [], serverName = '', { publicKey = '', hostDeviceId = '' } = {}) {
  const clean = normalizeBaseUrl(rawUrl);
  if (!clean) return '';
  try {
    const alt = [...new Set([clean, ...(extraUrls || [])].map((u) => normalizeBaseUrl(u)).filter((u) => u && !isLoopbackUrl(u) && !_isRawPrivateIpv4Url(u)))].slice(0, 4);
    const exp = Date.now() + Math.max(1, Number(ttlMinutes || 15)) * 60 * 1000;
    const payload = JSON.stringify({
      u: clean,
      ...(alt.length > 1 ? { alt } : {}),
      ...(serverName ? { n: sanitizeNoLanIp(serverName).slice(0, 32) } : {}),
      ...(publicKey ? { pk: String(publicKey).trim() } : {}),
      ...(hostDeviceId ? { did: String(hostDeviceId).trim() } : {}),
      v: 1,
      p: pin || '',
      exp,
    });
    const b64 = btoa(unescape(encodeURIComponent(payload)))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '');
    return `KWPAIR-${b64}`;
  } catch {
    return '';
  }
}

export function parsePairInput(rawInput) {
  const raw = String(rawInput || '').trim();
  if (!raw) return { url: '', candidates: [], pin: '', publicKey: '', hostDeviceId: '', expired: false };
  if (/^KWPAIR-[A-Za-z0-9_-]+$/i.test(raw)) {
    try {
      let b64 = raw.slice(7).replace(/-/g, '+').replace(/_/g, '/');
      while (b64.length % 4) b64 += '=';
      const decoded = JSON.parse(decodeURIComponent(escape(atob(b64))));
      if (decoded?.u) {
        const primary = normalizeBaseUrl(decoded.u);
        const candidates = [...new Set([primary, ...((decoded.alt || []).map((x) => normalizeBaseUrl(x)))].filter(Boolean))];
        const pinExpired = Boolean(decoded.exp && Number(decoded.exp) < Date.now());
        return {
          url: primary,
          candidates,
          serverName: sanitizeNoLanIp(decoded.n || ''),
          pin: decoded.p || '',
          publicKey: decoded.pk || '',
          hostDeviceId: decoded.did || '',
          exp: decoded.exp || 0,
          pinExpired,
          expired: false,
        };
      }
    } catch {}
  }
  let pin = '';
  try {
    const fake = raw.startsWith('knowweave://') ? raw.replace(/^knowweave:\/\//i, 'http://kw.local/') : raw;
    if (/[?&](?:u|h|url|pair|p|pin|pk)=/i.test(fake)) {
      const u = new URL(fake, 'http://kw.local');
      pin = u.searchParams.get('pin') || u.searchParams.get('p') || '';
      const serverName = sanitizeNoLanIp(u.searchParams.get('n') || '');
      const publicKey = u.searchParams.get('pk') || '';
      const hostDeviceId = u.searchParams.get('did') || '';
      const inner = u.searchParams.get('url') || u.searchParams.get('pair') || u.searchParams.get('u') || u.searchParams.get('h');
      const altRaw = u.searchParams.get('a') || '';
      if (inner) {
        if (/^KWPAIR-/i.test(inner)) return parsePairInput(inner);
        const normInner = normalizeBaseUrl(inner);
        const altUrls = altRaw
          .split(',')
          .map((x) => normalizeBaseUrl(x.trim()))
          .filter(Boolean);
        const candidates = [...new Set([normInner, ...altUrls].filter(Boolean))];
        return { url: normInner, candidates, serverName, pin, publicKey, hostDeviceId, expired: false };
      }
    }
  } catch {}
  const norm = normalizeBaseUrl(raw);
  return { url: norm, candidates: norm ? [norm] : [], pin, publicKey: '', hostDeviceId: '', expired: false };
}

export function getSyncStatus() {
  const meta = loadMeta();
  const cleanAccountEp =
    isNativeMobileShell() && isLoopbackUrl(meta.accountEndpoint) ? '' : meta.accountEndpoint || getApiBase() || '';
  const lanUrl = (isNativeMobileShell() && isLoopbackUrl(meta.lanUrl) ? '' : meta.lanUrl) || getApiBase() || '';
  return {
    status: meta.status || 'idle', // idle | syncing | synced | error
    mode: meta.mode || 'lan', // lan | account | cloud_db | snapshot
    lanLinkPolicy: getLanLinkPolicy(), // ondemand | live
    username: meta.username || '',
    accountId: meta.accountId || '',
    syncToken: getAccountSyncToken(),
    accountEndpoint: cleanAccountEp,
    lanUrl,
    serverName: meta.serverName || '',
    hasDeviceToken: Boolean(getPeerDeviceToken(meta.serverName || lanUrl)),
    revision: meta.revision || 0,
    lastSyncAt: meta.lastSyncAt || '',
    lastError: meta.lastError || '',
    counts: meta.counts || null,
    conflicts: meta.conflicts || [],
  };
}

export function setSyncMode(mode) {
  saveMeta({ mode });
}

export async function getSyncedBundle() {
  return (await idbGet('latest')) || null;
}

export async function storeSyncedBundle(bundle, extraMeta = {}) {
  if (!bundle) return null;
  if (Array.isArray(bundle.notes)) {
    bundle.notes = bundle.notes.map((n) => ({ ...n, dirty: false }));
  }
  await idbSet('latest', bundle);

  // 1) 同步恢复用户档案 / 学段 / 专业 / 每日时长 / 称呼设置（合并保留本机较新外观）
  let mergedUserPrefs = null;
  if (bundle.user_preferences && typeof bundle.user_preferences === 'object') {
    try {
      let localP = {};
      const rawLp = nativeStorageGet('kw_local_prefs_v1') || localStorage.getItem('kw_local_prefs_v1');
      if (rawLp) localP = JSON.parse(rawLp) || {};
      mergedUserPrefs = mergeUserPreferencesLww(localP, bundle.user_preferences, { learnProfile: bundle.learn?.profile });
      const str = JSON.stringify(mergedUserPrefs);
      localStorage.setItem('kw_local_prefs_v1', str);
      nativeStorageSet('kw_local_prefs_v1', str);
      cacheSet('/api/system/preferences', mergedUserPrefs);
    } catch {}
  }

  // 2) 同步写入学习计划、目标、闪卡、推荐与周报离线缓存，清空旧 daily_bundle 迫使首页刷新
  if (bundle.learn && typeof bundle.learn === 'object') {
    try {
      if (bundle.learn.profile) cacheSet('/api/learn/profile', bundle.learn.profile);
      if (bundle.learn.plan) cacheSet('/api/learn/plan', bundle.learn.plan);
      if (Array.isArray(bundle.learn.goals)) cacheSet('/api/learn/goals', bundle.learn.goals);
      if (Array.isArray(bundle.learn.recommendations)) cacheSet('/api/learn/recommendations', bundle.learn.recommendations);
      if (Array.isArray(bundle.learn.parking)) cacheSet('/api/learn/parking', bundle.learn.parking);
      if (bundle.learn.report) cacheSet('/api/learn/report', bundle.learn.report);
      if (bundle.learn.adaptive_home) cacheSet('/api/learn/adaptive-home', bundle.learn.adaptive_home);
      if (Array.isArray(bundle.learn.cards)) cacheSet('/api/learn/cards/due?limit=20', bundle.learn.cards.slice(0, 20));
      cacheSet('daily_bundle', null);
    } catch {}
  }

  // 3) 双向同步后将云端/电脑侧的学习习惯规则与聊天会话落盘到移动端本地存储
  if (Array.isArray(bundle.learn_rules) && bundle.learn_rules.length) {
    try {
      const localRules = loadLocalLearnRules();
      const byId = new Map();
      for (const r of localRules) if (r?.id) byId.set(r.id, r);
      for (const r of bundle.learn_rules) if (r?.id && r?.text) byId.set(r.id, r);
      saveLocalLearnRules([...byId.values()]);
    } catch {}
  }
  if (Array.isArray(bundle.chat_sessions) && bundle.chat_sessions.length) {
    hydrateIncomingChatSessions(bundle.chat_sessions);
  }
  const counts = summarizeBundleCounts(bundle);
  const incomingConflicts = Array.isArray(extraMeta.conflicts) ? extraMeta.conflicts : null;
  saveMeta({
    status: 'synced',
    lastSyncAt: bundle.server_time || new Date().toISOString(),
    lastError: '',
    counts,
    ...extraMeta,
    ...(incomingConflicts !== null
      ? {
          conflicts: incomingConflicts.map((c, i) => ({
            id: c.id || `cf_${Date.now().toString(36)}_${i}`,
            resolved: false,
            ...c,
          })),
        }
      : {}),
  });
  try {
    window.dispatchEvent(new CustomEvent('kw:bundle-synced', { detail: { counts, extraMeta, user_preferences: mergedUserPrefs, bundle } }));
    window.dispatchEvent(new CustomEvent('kw:conflicts-changed', { detail: { count: getPendingSyncConflicts().length } }));
  } catch {}
  return counts;
}

export function getPendingSyncConflicts() {
  const list = loadMeta().conflicts || [];
  return Array.isArray(list) ? list.filter((c) => c && !c.resolved) : [];
}

export async function resolveSyncConflict(conflictIdOrObj, strategy = 'keep_both', mergedContent = '') {
  const meta = loadMeta();
  const list = Array.isArray(meta.conflicts) ? [...meta.conflicts] : [];
  const isObj = Boolean(conflictIdOrObj && typeof conflictIdOrObj === 'object');
  const lookupId = isObj ? conflictIdOrObj.id || conflictIdOrObj.conflict_copy || conflictIdOrObj.path : conflictIdOrObj;
  const idx = list.findIndex((c) => (c.id || c.path) === lookupId || c.conflict_copy === lookupId || c.path === lookupId);
  const target = isObj ? { ...(idx >= 0 ? list[idx] : {}), ...conflictIdOrObj } : idx >= 0 ? list[idx] : null;
  if (!target || !target.path) return { ok: false };

  if (!isNativeMobileShell() && !isMobileUnconfigured()) {
    await api.post('/api/sync/resolve-conflict', {
      path: target.path,
      conflict_copy: target.conflict_copy || '',
      strategy,
      local_content: target.local_content || '',
      remote_content: target.remote_content || '',
      merged_content: mergedContent || '',
      delete_conflict_copy: true,
      keep_as_note: strategy === 'keep_both',
    });
  }

  const bundle = await getSyncedBundle();
  if (bundle && Array.isArray(bundle.notes)) {
    const nIdx = bundle.notes.findIndex((n) => n.path === target.path);
    const chosen =
      strategy === 'keep_local'
        ? target.local_content
        : strategy === 'use_remote'
        ? target.remote_content
        : strategy === 'manual_merge'
        ? mergedContent
        : null;
    if (chosen && nIdx >= 0) {
      bundle.notes[nIdx] = { ...bundle.notes[nIdx], content: chosen, updated: new Date().toISOString(), dirty: true };
      await idbSet('latest', bundle);
    }
  }

  if (idx >= 0) {
    list[idx] = { ...target, resolved: true, resolved_strategy: strategy, resolved_at: new Date().toISOString() };
    saveMeta({ conflicts: list.filter((c) => !c.resolved) });
  }
  try {
    window.dispatchEvent(new CustomEvent('kw:conflicts-changed', { detail: { count: getPendingSyncConflicts().length } }));
  } catch {}
  return { ok: true, remaining: getPendingSyncConflicts().length };
}

export async function saveLocalPreRestoreSnapshot(label = '_pre_restore') {
  const cur = await getSyncedBundle();
  if (!cur) return null;
  const snap = { id: `local_pre_${Date.now().toString(36)}`, label, created: new Date().toISOString(), bundle: cur };
  await idbSet('pre_restore_latest', snap);
  return snap;
}

export async function getLocalPreRestoreSnapshot() {
  return await idbGet('pre_restore_latest');
}

export async function restoreLocalPreSnapshot() {
  const snap = await idbGet('pre_restore_latest');
  if (!snap?.bundle) throw new Error(isNativeMobileShell() ? '手机里还没有可回退的导入前备份' : '这台电脑里还没有可回退的导入前备份');
  await storeSyncedBundle(snap.bundle, { mode: 'snapshot' });
  return snap;
}

export function switchToStandaloneMobileMode() {
  disconnectLanPeer();
  saveMeta({ lanLinkPolicy: 'ondemand', lastError: '' });
}

/* ==================== 1. 按需局域网瞬时双向同步（传完即断，告别常驻断连） ==================== */
export async function connectAndSyncLan(targetInput, { deviceName = '', pin = '', linkPolicy = null } = {}) {
  const parsed = parsePairInput(targetInput);
  const metaBefore = loadMeta();
  const directNorm = parsed.url ? normalizeBaseUrl(parsed.url) : '';
  const matchedTrusted = directNorm
    ? listTrustedLanPeers().find((p) => p.primaryUrl === directNorm || (p.urls || []).includes(directNorm))
    : listTrustedLanPeers()[0] || null;
  const candidatePool = [
    ...(parsed.candidates || []),
    ...(parsed.url ? [parsed.url] : []),
    ...(matchedTrusted?.urls || []),
    ...(metaBefore.lanUrl ? [metaBefore.lanUrl] : []),
    ...(getApiBase() ? [getApiBase()] : []),
  ]
    .map((u) => normalizeBaseUrl(u))
    .filter((u) => u && !(isNativeMobileShell() && isLoopbackUrl(u)));
  const uniqueCandidates = [...new Set(candidatePool)];
  const usePin = pin || parsed.pin || '';
  if (!uniqueCandidates.length) {
    throw new Error('点一下找同一 Wi-Fi 下的电脑，或者扫电脑上的配对二维码');
  }

  saveMeta({ status: 'syncing', mode: 'lan', lastError: '' });

  let probe = null;
  if (uniqueCandidates.length === 1) {
    probe = await probeLanKnowWeave(uniqueCandidates[0], 3000);
  } else {
    try {
      probe = await Promise.any(
        uniqueCandidates.map(async (u) => {
          const r = await probeLanKnowWeave(u, 2800);
          if (!r?.ok) throw new Error(r?.error || 'unreachable');
          return r;
        })
      );
    } catch {
      probe = await probeLanKnowWeave(uniqueCandidates[0], 1800);
    }
  }

  if (!probe || !probe.ok) {
    const errMsg = `暂时没连上电脑（${probe?.error || '没响应'}）。请确认同一 Wi-Fi / 热点并关闭拦截局域网的代理；平时不影响手机离线使用。`;
    saveMeta({ status: 'error', lastError: errMsg });
    throw new Error(errMsg);
  }

  const cleanUrl = probe.url || uniqueCandidates[0];
  const resolvedServerName = probe.serverName || parsed.serverName || metaBefore.serverName || '知络电脑';
  saveTrustedLanPeer({
    serverName: resolvedServerName,
    primaryUrl: cleanUrl,
    urls: [...(probe.lanUrls || []), ...uniqueCandidates],
  });

  const devIdent = getLocalDeviceIdentity();
  const effDevName = (deviceName || devIdent.deviceName || '知络手机端').trim();
  const savedDevTok = getPeerDeviceToken(resolvedServerName) || getPeerDeviceToken(cleanUrl);
  const localBundle = await getSyncedBundle();
  const outbox = loadOutbox();
  const dirtyNotes = _collectAllDirtyNotesForSync(localBundle, effDevName);
  const mergedDeletedNotes = _collectMergedDeletedNotesForSync(outbox);
  const learnRules = loadLocalLearnRules();
  const localChats = collectLocalChatSessionsForSync();
  const localGoals = _readLocalJsonSync('kw_local_goals_v1', []);
  const mergedGoals = [
    ...(outbox.goals || []),
    ...(Array.isArray(localGoals) ? localGoals.filter((g) => g && g.id && !g._deleted) : []),
  ];
  const localCustomSkills = _readLocalJsonSync('kw_local_skills_v1', []);
  const localActivity = _readLocalJsonSync('kw_local_activity_v1', {});
  let localUserPrefs = null;
  if (outbox.prefs_dirty) {
    try {
      const rawP = nativeStorageGet('kw_local_prefs_v1') || localStorage.getItem('kw_local_prefs_v1');
      if (rawP) localUserPrefs = JSON.parse(rawP);
    } catch {}
  }

  const headers = { 'Content-Type': 'application/json' };
  if (usePin) headers['X-Sync-Pin'] = usePin;
  if (savedDevTok) headers['X-Device-Token'] = savedDevTok;

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 25000);
  try {
    const syncPayload = {
      notes: dirtyNotes,
      deleted_notes: mergedDeletedNotes,
      card_reviews: outbox.card_reviews,
      attempts: outbox.attempts || [],
      review_logs: outbox.review_logs || [],
      concept_behavior_events: outbox.concept_behavior_events || [],
      learn_rules: learnRules,
      chat_sessions: localChats,
      ...(localUserPrefs ? { user_preferences: localUserPrefs } : {}),
      goals: mergedGoals,
      plan_completions: outbox.plan_completions || [],
      ...(Array.isArray(localCustomSkills) && localCustomSkills.length ? { custom_skills: localCustomSkills.filter((s) => s && !s._deleted) } : {}),
      ...(localActivity && typeof localActivity === 'object' && Object.keys(localActivity).length ? { local_activity: localActivity } : {}),
      ...(Array.isArray(localBundle?.kbs) && localBundle.kbs.some((k) => k?.local_only) ? { kbs: localBundle.kbs.filter((k) => k?.local_only), kb_docs: (localBundle.kb_docs || []).filter((d) => d?.source === 'mobile_local') } : {}),
    };

    // 优先通过扫码密钥协商 + relay_protocol_v1 AES-256-GCM AEAD 加密信封执行双向同步（拒绝静默降级明文）
    let data = null;
    let usedAead = false;
    let legacyFallbackAllowed = false;
    let activeTok = savedDevTok;
    let aeadSess = getPeerAeadSession(resolvedServerName) || getPeerAeadSession(cleanUrl);
    const hasWebCrypto = Boolean(globalThis.crypto?.subtle);

    if (!hasWebCrypto && parsed.publicKey) {
      throw new Error('当前环境缺少 WebCrypto 加密能力，已拒绝降级为明文配对');
    }

    if (hasWebCrypto && (!aeadSess || (usePin && !savedDevTok) || parsed.publicKey)) {
      const kp = x25519GenerateKeypair();
      const cliNonceBytes = new Uint8Array(16);
      globalThis.crypto.getRandomValues(cliNonceBytes);
      const clientNonce = b64uEncodeBytes(cliNonceBytes);
      const exRes = await fetch(`${cleanUrl}/api/sync/pair/exchange`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(usePin ? { 'X-Sync-Pin': usePin } : {}) },
        signal: ctrl.signal,
        body: JSON.stringify({
          device_id: devIdent.deviceId,
          device_name: effDevName,
          pin: usePin,
          client_public_key: kp.publicKeyB64u,
          client_nonce: clientNonce,
          protocol_version: RELAY_PROTOCOL_VERSION,
        }),
      });
      if (exRes.ok) {
        const ex = await exRes.json();
        if (parsed.publicKey && ex.host_public_key && ex.host_public_key !== parsed.publicKey) {
          throw new Error('电脑端公钥指纹与二维码不匹配，已中止配对以防中间人攻击');
        }
        const sessionKey = await deriveAeadSessionKey({
          localPrivateKey: kp.privateKey,
          peerPublicKeyB64u: ex.host_public_key,
          clientNonce,
          serverNonce: ex.server_nonce,
          hostDeviceId: ex.host_device_id,
          peerDeviceId: ex.device_id || devIdent.deviceId,
        });
        activeTok = ex.device_token || activeTok;
        if (activeTok) savePeerDeviceToken(activeTok, ex.server_name || resolvedServerName, cleanUrl);
        aeadSess = {
          sessionKeyB64u: b64uEncodeBytes(sessionKey),
          hostDeviceId: ex.host_device_id,
          keyId: ex.key_id,
          txSeq: 0,
          rxSeq: 0,
        };
        savePeerAeadSession(aeadSess, ex.server_name || resolvedServerName, cleanUrl);
      } else if (exRes.status === 404 && !parsed.publicKey) {
        // 仅当目标为不支持 /pair/exchange 的旧版后端且非扫码加密配对时允许兼容回退
        legacyFallbackAllowed = true;
      } else {
        const errObj = await exRes.json().catch(() => ({}));
        throw new Error(sanitizeNoLanIp(errObj.detail || `配对密钥协商失败 (HTTP ${exRes.status})`));
      }
    }

    if (hasWebCrypto && aeadSess?.sessionKeyB64u && aeadSess?.hostDeviceId && activeTok) {
      const opened = await _postEncryptedEnvelope(cleanUrl, {
        action: 'lan_sync',
        payload: syncPayload,
        serverName: resolvedServerName,
        deviceId: devIdent.deviceId,
        deviceToken: activeTok,
        aeadSession: aeadSess,
        signal: ctrl.signal,
      });
      data = opened?.result || {};
      usedAead = true;
    }

    if (!usedAead) {
      if (!legacyFallbackAllowed && parsed.publicKey) {
        throw new Error('端到端加密通道未就绪，已拒绝降级为明文同步');
      }
      const res = await fetch(`${cleanUrl}/api/sync/lan-sync`, {
        method: 'POST',
        headers,
        signal: ctrl.signal,
        body: JSON.stringify({
          device_id: devIdent.deviceId,
          device_name: effDevName,
          device_token: savedDevTok,
          pin: usePin,
          ...syncPayload,
        }),
      });
      data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 401 && savedDevTok) {
          clearPeerDeviceTokens(resolvedServerName, cleanUrl);
          clearPeerAeadSession(resolvedServerName, cleanUrl);
        }
        throw new Error(sanitizeNoLanIp(data.detail || `和电脑同步没成功 (HTTP ${res.status})`));
      }
      if (data.device_token) {
        savePeerDeviceToken(data.device_token, data.server_name || resolvedServerName, cleanUrl);
      }
    }
    flushOutboxSnapshot(outbox);

    // 关键改进：按需瞬时同步模式下不长期绑定脆弱的局域网 kw_api_base，传完即回本地，彻底消除日常频繁断连！
    const effPolicy = linkPolicy || getLanLinkPolicy();
    if (isNativeMobileShell()) {
      if (effPolicy === 'live') {
        resetLanCircuit();
        setApiBase(cleanUrl);
      } else {
        disconnectLanPeer();
      }
    }

    const counts = await storeSyncedBundle(data.bundle, {
      mode: 'lan',
      lanUrl: cleanUrl,
      accountEndpoint: cleanUrl,
      serverName: sanitizeNoLanIp(data.server_name || resolvedServerName),
      conflicts: data.conflicts || [],
    });
    return {
      ...data,
      aead: usedAead,
      url: cleanUrl,
      counts,
      serverName: sanitizeNoLanIp(data.server_name || resolvedServerName),
      linkPolicy: effPolicy,
    };
  } catch (e) {
    const rawMsg = e?.name === 'AbortError' ? '同步超时了，看看 Wi-Fi 信号稳不稳再试一下' : e?.message || '和电脑同步没成功';
    const msg = sanitizeNoLanIp(rawMsg);
    saveMeta({ status: 'error', lastError: msg });
    throw new Error(msg);
  } finally {
    clearTimeout(timer);
  }
}

const _aeadQueueByUrl = new Map();

async function _postEncryptedEnvelope(
  cleanUrl,
  { action, payload = {}, serverName = '', deviceId = '', deviceToken = '', aeadSession = null, signal = undefined }
) {
  const queueKey = normalizeBaseUrl(cleanUrl) || 'default';
  const prevChain = _aeadQueueByUrl.get(queueKey) || Promise.resolve();
  const runOp = async () => {
    const devIdent = deviceId ? { deviceId } : getLocalDeviceIdentity();
    const persisted = getPeerAeadSession(serverName) || getPeerAeadSession(cleanUrl);
    const sess = persisted && (!aeadSession || persisted.keyId === aeadSession.keyId)
      ? {
          ...(aeadSession || {}),
          ...persisted,
          txSeq: Math.max(Number(aeadSession?.txSeq || 0), Number(persisted.txSeq || 0)),
          rxSeq: Math.max(Number(aeadSession?.rxSeq || 0), Number(persisted.rxSeq || 0)),
        }
      : aeadSession || persisted;
    const tok = deviceToken || getPeerDeviceToken(serverName) || getPeerDeviceToken(cleanUrl);
    if (!sess?.sessionKeyB64u || !sess?.hostDeviceId || !tok) {
      throw new Error('尚未完成扫码密钥协商，请重新扫码配对');
    }
    const nextTxSeq = Number(sess.txSeq || 0) + 1;
    // 先持久化已分配的 txSeq 再发包，防止并发/响应丢包时重用旧序号触发 replay_seq 死锁
    savePeerAeadSession({ ...sess, txSeq: nextTxSeq }, serverName, cleanUrl);

    const envReq = await sealAeadEnvelope(
      { action, payload },
      {
        sessionKey: sess.sessionKeyB64u,
        senderDeviceId: devIdent.deviceId,
        targetDeviceId: sess.hostDeviceId,
        seq: nextTxSeq,
      }
    );
    const res = await fetch(`${cleanUrl}/api/sync/envelope`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Device-Token': tok },
      ...(signal ? { signal } : {}),
      body: JSON.stringify(envReq),
    });
    const envData = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401) {
        clearPeerDeviceTokens(serverName, cleanUrl);
        clearPeerAeadSession(serverName, cleanUrl);
      }
      throw new Error(sanitizeNoLanIp(envData.detail || `加密信封通道请求失败 (HTTP ${res.status})`));
    }
    const opened = await openAeadEnvelope(envData, {
      sessionKey: sess.sessionKeyB64u,
      expectedSenderDeviceId: sess.hostDeviceId,
      expectedTargetDeviceId: devIdent.deviceId,
      minSeq: Number(sess.rxSeq || 0) + 1,
    });
    const latestAfter = getPeerAeadSession(serverName) || getPeerAeadSession(cleanUrl) || sess;
    const respSeq = Number(envData.header?.seq || Number(sess.rxSeq || 0) + 1);
    savePeerAeadSession(
      {
        ...sess,
        txSeq: Math.max(nextTxSeq, Number(latestAfter?.txSeq || 0)),
        rxSeq: Math.max(respSeq, Number(latestAfter?.rxSeq || 0)),
      },
      opened?.result?.server_name || serverName,
      cleanUrl
    );
    return opened;
  };
  const nextPromise = prevChain.then(runOp, runOp);
  _aeadQueueByUrl.set(
    queueKey,
    nextPromise.catch(() => {})
  );
  return await nextPromise;
}

export async function sendEncryptedRemoteAction(action, payload = {}, { targetUrl = '' } = {}) {
  const meta = loadMeta();
  const cleanUrl = normalizeBaseUrl(targetUrl || meta.lanUrl || getApiBase() || '');
  if (!cleanUrl) throw new Error('请先扫码配对电脑后再发起加密远控请求');
  return await _postEncryptedEnvelope(cleanUrl, {
    action,
    payload,
    serverName: meta.serverName || '',
  });
}

export function hasPairedRemoteTerminal(targetUrl = '') {
  const meta = loadMeta();
  const cleanUrl = normalizeBaseUrl(targetUrl || meta.lanUrl || getApiBase() || '');
  if (!cleanUrl || (isNativeMobileShell() && isLoopbackUrl(cleanUrl))) return false;
  const sess = getPeerAeadSession(meta.serverName || '') || getPeerAeadSession(cleanUrl);
  const tok = getPeerDeviceToken(meta.serverName || '') || getPeerDeviceToken(cleanUrl);
  return Boolean(sess?.sessionKeyB64u && sess?.hostDeviceId && tok);
}

export async function getRemoteDesktopPreferences({ targetUrl = '' } = {}) {
  const opened = await sendEncryptedRemoteAction('remote_prefs_get', {}, { targetUrl });
  return opened?.result || { preferences: {} };
}

export async function patchRemoteDesktopPreferences(patch = {}, { targetUrl = '' } = {}) {
  const opened = await sendEncryptedRemoteAction('remote_prefs_patch', patch || {}, { targetUrl });
  return opened?.result || { preferences: {}, updated: false };
}

export async function runRemoteSandboxedCodeCheck(
  { language = 'python', code = '', stdin = '', testCases = null, setupSql = '' } = {},
  { targetUrl = '' } = {}
) {
  const opened = await sendEncryptedRemoteAction(
    'remote_code_check',
    {
      language: String(language || 'python'),
      code: String(code || ''),
      stdin: String(stdin || ''),
      ...(Array.isArray(testCases) ? { test_cases: testCases } : {}),
      ...(setupSql ? { setup_sql: String(setupSql) } : {}),
    },
    { targetUrl }
  );
  return opened?.result || { ok: false, stage: 'error', language, stdout: '', stderr: '远程代码运行环境未返回结果' };
}

export async function autoDiscoverAndSyncLan({ onProgress, deviceName = '', pin = '' } = {}) {
  saveMeta({ status: 'syncing', mode: 'lan', lastError: '' });
  const found = await discoverLanBackend({ onProgress });
  if (!found || !found.ok) {
    const msg =
      '在当前 Wi-Fi 下没找到电脑。请确认手机和电脑在同一 Wi-Fi 或热点且电脑知络已打开；如果不在同一局域网，可切到“云端数据库”直连按需同步。';
    saveMeta({ status: 'error', lastError: msg });
    throw new Error(msg);
  }
  onProgress?.(`找到电脑 ${found.serverName || '知络电脑'}，正在双向同步数据…`);
  return await connectAndSyncLan(found.url, { deviceName, pin });
}

/* ==================== 2. 移动端直连跨公网云同步（WebDAV / Supabase / Turso / REST KV，无需电脑在线） ==================== */
export function getMobileCloudSyncConfig() {
  let cfg = {};
  try {
    const raw = nativeStorageGet(SYNC_CLOUD_CFG_KEY) || localStorage.getItem(SYNC_CLOUD_CFG_KEY);
    if (raw) cfg = JSON.parse(raw) || {};
  } catch {}
  return {
    provider: cfg.provider || 'webdav',
    endpoint_url: cfg.endpoint_url || '',
    namespace: cfg.namespace || 'default',
    table_name: cfg.table_name || 'knowweave_sync',
    username: cfg.username || '',
    encrypt_envelope: Boolean(cfg.encrypt_envelope),
    has_secret: Boolean(nativeSecretGet('sync_cloud_secret')),
    has_e2e_passphrase: Boolean(nativeSecretGet('sync_cloud_e2e_passphrase')),
  };
}

export function saveMobileCloudSyncConfig({
  provider,
  endpoint_url,
  namespace,
  table_name,
  username,
  secret,
  encrypt_envelope,
  e2e_passphrase,
} = {}) {
  const cleanUrl = String(endpoint_url || '').trim().replace(/\/+$/, '');
  const clean = {
    provider: ['supabase', 'turso', 'webdav', 'rest_kv'].includes(provider) ? provider : 'webdav',
    endpoint_url: cleanUrl,
    namespace: String(namespace || 'default').trim().slice(0, 64) || 'default',
    table_name: String(table_name || 'knowweave_sync').trim().replace(/[^A-Za-z0-9_]/g, '') || 'knowweave_sync',
    username: String(username || '').trim().slice(0, 120),
    encrypt_envelope: Boolean(encrypt_envelope),
  };
  if (e2e_passphrase !== undefined && String(e2e_passphrase).trim()) {
    if (String(e2e_passphrase).trim().length < 6) {
      throw new Error('端到端加密口令至少需要 6 位字符');
    }
  }
  const hasNewSecret = secret !== undefined && Boolean(String(secret).trim());
  const prevCloudSecret = hasNewSecret ? nativeSecretGet('sync_cloud_secret') || '' : '';
  if (hasNewSecret) {
    if (!nativeSecretSet('sync_cloud_secret', String(secret).trim())) {
      throw new Error('设备加密密钥库暂不可用，未能安全保存云同步密钥');
    }
  }
  if (e2e_passphrase !== undefined && String(e2e_passphrase).trim()) {
    if (!nativeSecretSet('sync_cloud_e2e_passphrase', String(e2e_passphrase).trim())) {
      if (hasNewSecret) {
        if (prevCloudSecret) nativeSecretSet('sync_cloud_secret', prevCloudSecret);
        else nativeSecretSet('sync_cloud_secret', '');
      }
      throw new Error('设备加密密钥库暂不可用，未能安全保存端到端加密口令');
    }
  }
  try {
    const s = JSON.stringify(clean);
    localStorage.setItem(SYNC_CLOUD_CFG_KEY, s);
    nativeStorageSet(SYNC_CLOUD_CFG_KEY, s);
  } catch {}
  return getMobileCloudSyncConfig();
}

async function _wrapMobileCloudPayloadIfEncrypted(cfg, bundle) {
  if (!cfg?.encrypt_envelope) return bundle;
  const ns = cfg.namespace || 'default';
  const pass = nativeSecretGet('sync_cloud_e2e_passphrase') || '';
  if (!pass) throw new Error('已启用云端 AEAD 端到端加密信封，请先设置至少 6 位的端到端加密口令');
  const key = await derivePassphraseAeadKey(pass, ns);
  const devIdent = getLocalDeviceIdentity();
  const meta = loadMeta();
  const nextSeq = Number(meta.cloudEnvSeq || 0) + 1;
  saveMeta({ cloudEnvSeq: nextSeq });
  return await sealAeadEnvelope(
    { bundle },
    {
      sessionKey: key,
      senderDeviceId: devIdent.deviceId,
      targetDeviceId: `cloud:${ns}`,
      seq: nextSeq,
    }
  );
}

async function _unwrapMobileCloudPayloadIfEncrypted(cfg, obj) {
  if (!obj || typeof obj !== 'object') {
    if (cfg?.encrypt_envelope) throw new Error('已启用云端 AEAD 端到端加密信封，远端返回了无效载荷');
    return null;
  }
  const isEnv = Boolean(obj.header && obj.header.protocol_version === RELAY_PROTOCOL_VERSION);
  if (!isEnv) {
    if (cfg?.encrypt_envelope) {
      throw new Error('已启用云端 AEAD 端到端加密信封，已拒绝未加密或协议头被篡改的远端载荷');
    }
    return obj;
  }
  const ns = cfg?.namespace || 'default';
  const pass = nativeSecretGet('sync_cloud_e2e_passphrase') || '';
  if (!pass) throw new Error('远端云同步包已启用端到端 AEAD 加密，请先填写端到端加密口令');
  const key = await derivePassphraseAeadKey(pass, ns);
  const meta = loadMeta();
  const minSeq = Math.max(1, Number((meta.cloudLastRxSeqByNs || {})[ns] || 0));
  const opened = await openAeadEnvelope(obj, {
    sessionKey: key,
    expectedTargetDeviceId: `cloud:${ns}`,
    minSeq,
    enforceTtl: false,
  });
  const accSeq = Number(obj.header?.seq || 1);
  if (accSeq > Number((meta.cloudLastRxSeqByNs || {})[ns] || 0)) {
    saveMeta({ cloudLastRxSeqByNs: { ...(meta.cloudLastRxSeqByNs || {}), [ns]: accSeq } });
  }
  return opened?.bundle && typeof opened.bundle === 'object' ? opened.bundle : opened;
}

function encodeBasicAuth(user, pass) {
  const str = `${user || ''}:${pass || ''}`;
  return `Basic ${btoa(unescape(encodeURIComponent(str)))}`;
}

async function mobileCloudPull(cfg, secret) {
  const prov = cfg.provider || 'webdav';
  const url = String(cfg.endpoint_url || '').trim().replace(/\/+$/, '');
  const ns = cfg.namespace || 'default';
  const tbl = cfg.table_name || 'knowweave_sync';
  if (!url) throw new Error('请先填好云同步服务地址');

  if (prov === 'supabase') {
    const headers = secret ? { apikey: secret, Authorization: `Bearer ${secret}` } : {};
    const r = await nativeSafeFetch({
      url: `${url}/rest/v1/${encodeURIComponent(tbl)}?id=eq.${encodeURIComponent(ns)}&select=bundle_json`,
      method: 'GET',
      headers,
    });
    if (!r.ok) throw new Error(`Supabase 读取失败 (HTTP ${r.status})`);
    const rows = JSON.parse(r.text || '[]');
    if (Array.isArray(rows) && rows[0]?.bundle_json) {
      const parsed = typeof rows[0].bundle_json === 'string' ? JSON.parse(rows[0].bundle_json) : rows[0].bundle_json;
      return await _unwrapMobileCloudPayloadIfEncrypted(cfg, parsed);
    }
    return null;
  }

  if (prov === 'turso') {
    const httpUrl = url.replace(/^libsql:\/\//i, 'https://');
    const headers = { 'Content-Type': 'application/json', ...(secret ? { Authorization: `Bearer ${secret}` } : {}) };
    const payload = {
      requests: [
        { type: 'execute', stmt: { sql: `CREATE TABLE IF NOT EXISTS ${tbl} (id TEXT PRIMARY KEY, bundle_json TEXT, updated_at TEXT)` } },
        { type: 'execute', stmt: { sql: `SELECT bundle_json FROM ${tbl} WHERE id = ?`, args: [{ type: 'text', value: ns }] } },
        { type: 'close' },
      ],
    };
    const r = await nativeSafeFetch({ url: `${httpUrl}/v2/pipeline`, method: 'POST', headers, body: JSON.stringify(payload) });
    if (!r.ok) throw new Error(`Turso 读取失败 (HTTP ${r.status})`);
    const res = JSON.parse(r.text || '{}');
    const rows = res?.results?.[1]?.response?.result?.rows || [];
    if (rows?.[0]?.[0]?.value) return await _unwrapMobileCloudPayloadIfEncrypted(cfg, JSON.parse(rows[0][0].value));
    return null;
  }

  if (prov === 'webdav') {
    const headers = cfg.username || secret ? { Authorization: encodeBasicAuth(cfg.username, secret) } : {};
    const r = await nativeSafeFetch({ url: `${url}/${encodeURIComponent(ns)}.kwdb.json`, method: 'GET', headers });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`WebDAV 读取失败 (HTTP ${r.status})`);
    return r.text ? await _unwrapMobileCloudPayloadIfEncrypted(cfg, JSON.parse(r.text)) : null;
  }

  // rest_kv
  const headers = secret ? { Authorization: `Bearer ${secret}` } : {};
  const r = await nativeSafeFetch({ url: `${url}/${encodeURIComponent(ns)}`, method: 'GET', headers });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`REST 云端读取失败 (HTTP ${r.status})`);
  const data = JSON.parse(r.text || '{}');
  const rawObj = typeof data?.result === 'string' ? JSON.parse(data.result) : data?.bundle || data;
  return await _unwrapMobileCloudPayloadIfEncrypted(cfg, rawObj);
}

async function mobileCloudPush(cfg, secret, bundle) {
  const prov = cfg.provider || 'webdav';
  const url = String(cfg.endpoint_url || '').trim().replace(/\/+$/, '');
  const ns = cfg.namespace || 'default';
  const tbl = cfg.table_name || 'knowweave_sync';
  const now = new Date().toISOString();
  const wireObj = await _wrapMobileCloudPayloadIfEncrypted(cfg, bundle);
  const bundleStr = JSON.stringify(wireObj);

  if (prov === 'supabase') {
    const headers = {
      'Content-Type': 'application/json',
      Prefer: 'resolution=merge-duplicates',
      ...(secret ? { apikey: secret, Authorization: `Bearer ${secret}` } : {}),
    };
    const r = await nativeSafeFetch({
      url: `${url}/rest/v1/${encodeURIComponent(tbl)}`,
      method: 'POST',
      headers,
      body: JSON.stringify({ id: ns, bundle_json: wireObj, updated_at: now }),
    });
    if (!r.ok) throw new Error(`Supabase 写入失败 (HTTP ${r.status})`);
    return;
  }

  if (prov === 'turso') {
    const httpUrl = url.replace(/^libsql:\/\//i, 'https://');
    const headers = { 'Content-Type': 'application/json', ...(secret ? { Authorization: `Bearer ${secret}` } : {}) };
    const payload = {
      requests: [
        { type: 'execute', stmt: { sql: `CREATE TABLE IF NOT EXISTS ${tbl} (id TEXT PRIMARY KEY, bundle_json TEXT, updated_at TEXT)` } },
        {
          type: 'execute',
          stmt: {
            sql: `INSERT OR REPLACE INTO ${tbl} (id, bundle_json, updated_at) VALUES (?, ?, ?)`,
            args: [
              { type: 'text', value: ns },
              { type: 'text', value: bundleStr },
              { type: 'text', value: now },
            ],
          },
        },
        { type: 'close' },
      ],
    };
    const r = await nativeSafeFetch({ url: `${httpUrl}/v2/pipeline`, method: 'POST', headers, body: JSON.stringify(payload) });
    if (!r.ok) throw new Error(`Turso 写入失败 (HTTP ${r.status})`);
    return;
  }

  if (prov === 'webdav') {
    const headers = {
      'Content-Type': 'application/json; charset=utf-8',
      ...(cfg.username || secret ? { Authorization: encodeBasicAuth(cfg.username, secret) } : {}),
    };
    const r = await nativeSafeFetch({
      url: `${url}/${encodeURIComponent(ns)}.kwdb.json`,
      method: 'PUT',
      headers,
      body: bundleStr,
    });
    if (!r.ok) throw new Error(`WebDAV 写入失败 (HTTP ${r.status})`);
    return;
  }

  const headers = { 'Content-Type': 'application/json', ...(secret ? { Authorization: `Bearer ${secret}` } : {}) };
  const r = await nativeSafeFetch({ url: `${url}/${encodeURIComponent(ns)}`, method: 'PUT', headers, body: bundleStr });
  if (!r.ok) throw new Error(`REST 云端写入失败 (HTTP ${r.status})`);
}

export function mergeBundlesClientSide(localBundle, remoteBundle, outbox = { deleted_notes: [], card_reviews: [] }) {
  const loc = localBundle || {};
  const rem = remoteBundle || {};
  const now = new Date().toISOString();
  const conflicts = [];

  // 1. 删除墓碑映射（本地删除 + 远端已有墓碑 + 离线本地删除列表）
  const locDelNotes = _readLocalJsonSync('kw_local_notes_deleted_v1', []);
  const tombMap = new Map();
  for (const d of [...(rem.deleted_notes || []), ...(outbox.deleted_notes || []), ...(Array.isArray(locDelNotes) ? locDelNotes : [])]) {
    if (!d?.path) continue;
    const prev = tombMap.get(d.path);
    if (!prev || String(d.deleted_at || '') > String(prev)) tombMap.set(d.path, String(d.deleted_at || now));
  }

  // 2. 合并笔记（LWW + 冲突保留，含 kw_local_notes_v1 本机新增/编辑笔记）
  const noteMap = new Map();
  for (const n of rem.notes || []) {
    if (n?.path && !/(?:^|\/)_private(?:\/|$)/i.test(String(n.path).replace(/\\/g, '/'))) {
      noteMap.set(n.path, { ...n, dirty: false });
    }
  }
  const extraLocNotes = _readLocalJsonSync('kw_local_notes_v1', []);
  const combinedLocNotes = [
    ...(loc.notes || []),
    ...(Array.isArray(extraLocNotes) ? extraLocNotes.map((n) => ({ ...n, dirty: true })) : []),
  ];
  for (const ln of combinedLocNotes) {
    if (!ln?.path || /(?:^|\/)_private(?:\/|$)/i.test(String(ln.path).replace(/\\/g, '/'))) continue;
    const rn = noteMap.get(ln.path);
    if (!rn) {
      if (ln.dirty || !rem.notes) noteMap.set(ln.path, { ...ln, dirty: false });
      continue;
    }
    if (!ln.dirty || ln.content === rn.content) continue;
    const lTs = String(ln.updated || '');
    const rTs = String(rn.updated || '');
    const baseMismatch =
      (ln.sha256 && rn.sha256 && ln.sha256 !== rn.sha256) ||
      (ln.hash && rn.hash && ln.hash !== rn.hash);
    if (baseMismatch) {
      const compactStamp = now.replace(/[-:TZ.]/g, '').slice(0, 14);
      const stamp = `${compactStamp.slice(0, 8)}-${compactStamp.slice(8, 14)}`;
      const slugifyDev = (raw, fb) =>
        sanitizeNoLanIp(raw || '')
          .toLowerCase()
          .replace(/[^a-z0-9_-]+/g, '-')
          .replace(/^[-_]+|[-_]+$/g, '')
          .slice(0, 24) || fb;
      const lMs = Date.parse(lTs) || 0;
      const rMs = Date.parse(rTs) || 0;
      if (lMs >= rMs) {
        const devSlug = slugifyDev(rem.server_name, 'remote');
        const conflictCopy = `${ln.path.replace(/\.md$/i, '')}.conflict-${devSlug}-${stamp}.md`;
        noteMap.set(ln.path, { ...ln, dirty: false });
        conflicts.push({
          id: `cf_${stamp}_${noteMap.size}`,
          path: ln.path,
          conflict_copy: conflictCopy,
          device: devSlug,
          timestamp: stamp,
          winner: 'local',
          local_content: ln.content,
          remote_content: rn.content,
          reason: '云端与本机都修改过此笔记，已暂保留本机较新版并记录冲突备份副本',
        });
      } else {
        const devSlug = slugifyDev(loc.server_name || getLocalDeviceIdentity().deviceName, 'mobile');
        const conflictCopy = `${ln.path.replace(/\.md$/i, '')}.conflict-${devSlug}-${stamp}.md`;
        conflicts.push({
          id: `cf_${stamp}_${noteMap.size}`,
          path: ln.path,
          conflict_copy: conflictCopy,
          device: devSlug,
          timestamp: stamp,
          winner: 'remote',
          local_content: ln.content,
          remote_content: rn.content,
          reason: '云端版本较新，已拉取云端版并完整保留本机版本作为冲突备份副本',
        });
      }
    } else if ((Date.parse(lTs) || 0) >= (Date.parse(rTs) || 0)) {
      noteMap.set(ln.path, { ...ln, dirty: false });
    }
  }
  // 应用删除墓碑（仅当删除时间晚于笔记更新时间）
  for (const [p, delTs] of tombMap.entries()) {
    const cur = noteMap.get(p);
    if (cur && (!cur.updated || delTs >= String(cur.updated))) {
      noteMap.delete(p);
    }
  }

  // 3. 合并按 id 去重的集合（记忆 / 资料 / 课程 / 规则 / 会话 / 学习数据）
  const mergeById = (remArr = [], locArr = [], idFn = (x) => x?.id) => {
    const m = new Map();
    for (const item of remArr) {
      const k = idFn(item);
      if (k) m.set(String(k), item);
    }
    for (const item of locArr) {
      const k = idFn(item);
      if (!k) continue;
      const prev = m.get(String(k));
      if (!prev || String(item.updated || item.last_review || '') > String(prev.updated || prev.last_review || '')) {
        m.set(String(k), item);
      }
    }
    return [...m.values()];
  };

  const localSessions = collectLocalChatSessionsForSync();
  const mergedSessions = mergeById(rem.chat_sessions || [], [...(loc.chat_sessions || []), ...localSessions]);
  const mergedRules = mergeById(rem.learn_rules || [], [...(loc.learn_rules || []), ...loadLocalLearnRules()]);
  const remLearn = rem.learn || {};
  const locLearn = loc.learn || {};
  let locPrefs = loc.user_preferences || {};
  try {
    const rawP = nativeStorageGet('kw_local_prefs_v1') || localStorage.getItem('kw_local_prefs_v1');
    if (rawP) locPrefs = { ...locPrefs, ...(JSON.parse(rawP) || {}) };
  } catch {}
  const remPrefs = rem.user_preferences || {};
  const locProfTs = Number(locPrefs.profile_updated_at || 0);
  const remProfTs = Number(remPrefs.profile_updated_at || 0);
  const locApTs = Number(locPrefs.appearance_updated_at || 0);
  const remApTs = Number(remPrefs.appearance_updated_at || 0);
  const preferLocProf = locProfTs > remProfTs || (Boolean(outbox.prefs_dirty) && locProfTs >= remProfTs);
  const preferLocAp = locApTs > remApTs || (Boolean(outbox.prefs_dirty) && locApTs >= remApTs);
  const mergedPrefs = {
    ...(preferLocProf ? remPrefs : locPrefs),
    ...(preferLocProf ? locPrefs : remPrefs),
    profile: preferLocProf
      ? { ...(remPrefs.profile || {}), ...(locPrefs.profile || {}) }
      : { ...(locPrefs.profile || {}), ...(remPrefs.profile || {}) },
    appearance: preferLocAp
      ? { ...(remPrefs.appearance || {}), ...(locPrefs.appearance || {}) }
      : { ...(locPrefs.appearance || {}), ...(remPrefs.appearance || {}) },
    ...(Math.max(locProfTs, remProfTs) ? { profile_updated_at: Math.max(locProfTs, remProfTs) } : {}),
    ...(Math.max(locApTs, remApTs) ? { appearance_updated_at: Math.max(locApTs, remApTs) } : {}),
  };
  const mergedPlan = remLearn.plan || locLearn.plan || null;
  if (mergedPlan && Array.isArray(mergedPlan.blocks) && Array.isArray(outbox.plan_completions)) {
    for (const pc of outbox.plan_completions) {
      if (mergedPlan.blocks[pc.index]) mergedPlan.blocks[pc.index] = { ...mergedPlan.blocks[pc.index], done: Boolean(pc.done) };
    }
  }
  const remGraph = rem.graph || {};
  const locGraph = loc.graph || {};
  const unionAppendOnly = (lists = [], idFn = (x) => x?.id) => {
    const m = new Map();
    for (const arr of lists) {
      for (const item of arr || []) {
        const k = idFn(item);
        if (k && !m.has(String(k))) m.set(String(k), item);
      }
    }
    return [...m.values()].sort((a, b) => {
      const ta = Date.parse(a?.created || '') || 0;
      const tb = Date.parse(b?.created || '') || 0;
      return ta !== tb ? ta - tb : String(a?.id || '').localeCompare(String(b?.id || ''));
    });
  };
  const mergedAttempts = unionAppendOnly([remLearn.attempts, locLearn.attempts, outbox.attempts]);
  const obCardRevLogs = (outbox.card_reviews || []).map((cr) => ({
    id: cr.id || `rl_${cr.card_id}_${cr.rating}_${cr.reviewed_at || ''}`,
    card_id: cr.card_id,
    rating: cr.rating,
    elapsed_days: cr.elapsed_days || 0,
    created: cr.reviewed_at || cr.created || now,
  }));
  const mergedReviewLogs = unionAppendOnly([remLearn.review_logs, locLearn.review_logs, outbox.review_logs, obCardRevLogs]);
  const mergedConceptEvents = unionAppendOnly([
    remGraph.concept_behavior_events,
    locGraph.concept_behavior_events,
    outbox.concept_behavior_events,
  ]);
  const mergedGraphNodes = mergeById(remGraph.nodes || [], locGraph.nodes || []);
  // 按完整 UTC 时间序重放手标掌握度与错题债事件（ADR-0002：LWW 手标收敛 + 新错题债强制降回 review）
  const eventsByConcept = new Map();
  for (const ev of mergedConceptEvents) {
    if (!ev?.concept_id) continue;
    const cid = String(ev.concept_id);
    if (!eventsByConcept.has(cid)) eventsByConcept.set(cid, []);
    eventsByConcept.get(cid).push(ev);
  }
  for (let i = 0; i < mergedGraphNodes.length; i++) {
    const n = mergedGraphNodes[i];
    const evs = eventsByConcept.get(String(n?.id || ''));
    if (!evs || !evs.length) continue;
    let curM = Number(n.mastery || 0);
    let curSt = String(n.status || 'new');
    let lastTs = n.updated || '';
    let latestManual = null;
    let touched = false;
    for (const ev of evs) {
      const et = String(ev?.event_type || '').toLowerCase();
      const pl = typeof ev?.payload === 'string' ? (() => { try { return JSON.parse(ev.payload); } catch { return {}; } })() : ev?.payload || {};
      if (et === 'user_manual_mastery') {
        const mVal = pl.mastery != null ? Math.max(0, Math.min(1, Number(pl.mastery))) : curM;
        const stVal = pl.status || (mVal >= 0.8 ? 'mastered' : mVal > 0 ? 'learning' : 'new');
        curM = Number(mVal.toFixed(3));
        curSt = stVal;
        latestManual = { mastery: curM, status: curSt };
        lastTs = ev.created || lastTs;
        touched = true;
      } else if (et === 'wrong_debt') {
        curM = curM > 0.45 ? 0.45 : curM > 0 ? Math.max(0.1, Number((curM - 0.05).toFixed(3))) : 0;
        curSt = 'review';
        lastTs = ev.created || lastTs;
        touched = true;
      } else if (et === 'debt_cleared') {
        if (latestManual) {
          curM = Math.max(curM, latestManual.mastery);
          curSt = latestManual.status === 'mastered' || curM >= 0.8 ? 'mastered' : latestManual.status;
        } else {
          curM = Math.min(0.72, Math.max(curM, 0.55));
          curSt = 'learning';
        }
        lastTs = ev.created || lastTs;
        touched = true;
      }
    }
    if (touched) {
      mergedGraphNodes[i] = { ...n, mastery: curM, status: curSt, updated: lastTs };
    }
  }

  const merged = {
    format: 'knowweave-sync-v4',
    server_time: now,
    server_name: rem.server_name || loc.server_name || 'KnowWeave-Cloud',
    user_preferences: mergedPrefs,
    notes: [...noteMap.values()],
    deleted_notes: [...tombMap.entries()].map(([path, deleted_at]) => ({ path, deleted_at })).slice(-200),
    card_reviews: [...(outbox.card_reviews || [])],
    attempts: mergedAttempts,
    review_logs: mergedReviewLogs,
    concept_behavior_events: mergedConceptEvents,
    plan_completions: [...(outbox.plan_completions || [])],
    memories: mergeById(rem.memories || [], loc.memories || []),
    kb_docs: mergeById(rem.kb_docs || [], loc.kb_docs || [], (d) => `${d?.kb_name || ''}::${d?.title || ''}`),
    media_lessons: mergeById(rem.media_lessons || [], loc.media_lessons || []),
    chat_sessions: mergedSessions,
    learn_rules: mergedRules,
    graph: {
      nodes: mergedGraphNodes,
      edges: mergeById(remGraph.edges || [], locGraph.edges || []),
      concept_behavior_events: mergedConceptEvents,
    },
    learn: {
      profile: { ...(locLearn.profile || {}), ...(remLearn.profile || {}), ...(mergedPrefs.profile?.major ? { major: mergedPrefs.profile.major, stage: mergedPrefs.profile.stage, grade: mergedPrefs.profile.grade } : {}) },
      goals: mergeById(remLearn.goals || [], [...(locLearn.goals || []), ...(outbox.goals || [])]),
      plan: mergedPlan,
      plans: mergeById(remLearn.plans || [], locLearn.plans || [], (p) => p?.date),
      recommendations: remLearn.recommendations || locLearn.recommendations || [],
      parking: mergeById(remLearn.parking || [], locLearn.parking || []),
      report: remLearn.report || locLearn.report || {},
      sprint_config: remLearn.sprint_config || locLearn.sprint_config || {},
      adaptive_home: remLearn.adaptive_home || locLearn.adaptive_home || null,
      question_sets: mergeById(remLearn.question_sets || [], locLearn.question_sets || []),
      questions: mergeById(remLearn.questions || [], locLearn.questions || []),
      attempts: mergedAttempts,
      wrong_book: mergeById(remLearn.wrong_book || [], locLearn.wrong_book || [], (w) => w?.question_id),
      cards: mergeById(remLearn.cards || [], locLearn.cards || []),
      review_logs: mergedReviewLogs,
    },
  };
  return { merged, conflicts };
}

export async function runCloudDbSync(direction = 'both') {
  saveMeta({ status: 'syncing', mode: 'cloud_db', lastError: '' });
  try {
    // 手机独立/按需模式：不依赖电脑后端，直接从手机端用原生无 CORS 通道连接 WebDAV / Supabase / Turso / REST KV！
    if (isNativeMobileShell() && isMobileUnconfigured()) {
      const cfg = getMobileCloudSyncConfig();
      if (!cfg.endpoint_url) {
        throw new Error('请先在下方填写并保存云同步地址与密钥（如坚果云 WebDAV / Supabase / Turso）');
      }
      const secret = nativeSecretGet('sync_cloud_secret') || '';
      const localBundle = await getSyncedBundle();
      const outbox = loadOutbox();
      let remoteBundle = null;
      if (direction === 'both' || direction === 'pull') {
        remoteBundle = await mobileCloudPull(cfg, secret);
      }
      const { merged, conflicts } = mergeBundlesClientSide(localBundle, remoteBundle, outbox);
      if (direction === 'both' || direction === 'push') {
        await mobileCloudPush(cfg, secret, merged);
        flushOutboxSnapshot(outbox);
      }
      const counts = await storeSyncedBundle(merged, { mode: 'cloud_db', conflicts });
      return { ok: true, direct_mobile: true, provider: cfg.provider, counts, conflicts, bundle: merged };
    }

    // 桌面端（或实时连电脑模式）：走本机 Python 后端云同步接口
    const res = await api.post('/api/sync/db-sync', { direction });
    if (res.bundle) {
      await storeSyncedBundle(res.bundle, {
        mode: 'cloud_db',
        conflicts: res.conflicts || [],
      });
    }
    return res;
  } catch (e) {
    saveMeta({ status: 'error', lastError: e?.message || '云同步失败' });
    throw e;
  }
}

/* ==================== 3. 学习账号注册/登录与双向同步 ==================== */
export async function registerOrLoginAccount({ action = 'login', username, password, endpoint = '', deviceName = '' }) {
  const parsed = endpoint ? parsePairInput(endpoint) : { url: '' };
  const base = (parsed.url || (endpoint ? normalizeBaseUrl(endpoint) : '')) || loadMeta().accountEndpoint || getApiBase() || '';
  if (isNativeMobileShell() && (!base || isLoopbackUrl(base))) {
    throw new Error('请先连上电脑，或者填好云端同步地址');
  }
  const effName = deviceName || getLocalDeviceIdentity().deviceName;
  const path = action === 'register' ? '/api/sync/account/register' : '/api/sync/account/login';
  const pairedTok = getPeerDeviceToken(loadMeta().serverName || base) || getPeerDeviceToken(base);
  const res = await fetch(`${base || ''}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(pairedTok ? { 'X-Device-Token': pairedTok } : {}) },
    body: JSON.stringify({ username: String(username || '').trim(), password: String(password || ''), device_name: effName }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data.detail || `${action === 'register' ? '注册' : '登录'}失败 (${res.status})`;
    saveMeta({ status: 'error', lastError: msg });
    throw new Error(msg);
  }
  if (!data.sync_token) {
    const errMsg = '服务端未返回有效同步令牌';
    saveMeta({ status: 'error', lastError: errMsg });
    throw new Error(errMsg);
  }
  const savedTok = nativeSecretSet(SYNC_ACCOUNT_TOKEN_KEY, data.sync_token);
  if (!savedTok) {
    const errMsg = '设备加密密钥库暂不可用，未能安全保存账号同步令牌';
    saveMeta({ status: 'error', lastError: errMsg });
    throw new Error(errMsg);
  }
  saveMeta({
    mode: 'account',
    username: data.username,
    accountId: data.account_id,
    accountEndpoint: base,
    revision: data.revision || 1,
    lastError: '',
  });
  return data;
}

export function logoutSyncAccount() {
  nativeSecretSet(SYNC_ACCOUNT_TOKEN_KEY, '');
  saveMeta({
    username: '',
    accountId: '',
    revision: 0,
    status: 'idle',
    lastError: '',
  });
}

export async function runAccountSync({ deviceName = '' } = {}) {
  const meta = loadMeta();
  const syncToken = getAccountSyncToken();
  if (!syncToken) {
    throw new Error(isNativeMobileShell() ? '请先在手机上登录或注册学习账号' : '请先登录或注册学习账号');
  }
  const base = meta.accountEndpoint || getApiBase() || '';
  if (isNativeMobileShell() && (!base || isLoopbackUrl(base))) {
    throw new Error('还没连上同步服务，先连一下电脑或者填好云端同步地址吧');
  }
  saveMeta({ status: 'syncing', lastError: '' });

  try {
    const localBundle = await getSyncedBundle();
    const outbox = loadOutbox();
    const effDev = deviceName || getLocalDeviceIdentity().deviceName;
    const dirtyNotes = _collectAllDirtyNotesForSync(localBundle, effDev);
    const mergedDeletedNotes = _collectMergedDeletedNotesForSync(outbox);

    let fullLocalBundle = null;
    if (!isNativeMobileShell() && base && base !== location.origin) {
      fullLocalBundle = await api.get('/api/sync/pull').catch(() => localBundle);
    } else if (isNativeMobileShell()) {
      const localGoals = _readLocalJsonSync('kw_local_goals_v1', []);
      const localSkills = _readLocalJsonSync('kw_local_skills_v1', []);
      const localAct = _readLocalJsonSync('kw_local_activity_v1', {});
      fullLocalBundle = {
        deleted_notes: mergedDeletedNotes,
        card_reviews: outbox.card_reviews,
        attempts: outbox.attempts || [],
        review_logs: outbox.review_logs || [],
        concept_behavior_events: outbox.concept_behavior_events || [],
        learn_rules: loadLocalLearnRules(),
        chat_sessions: collectLocalChatSessionsForSync(),
        goals: [...(outbox.goals || []), ...(Array.isArray(localGoals) ? localGoals.filter((g) => g && !g._deleted) : [])],
        custom_skills: Array.isArray(localSkills) ? localSkills.filter((s) => s && !s._deleted) : [],
        local_activity: localAct && typeof localAct === 'object' ? localAct : {},
      };
    }

    const res = await fetch(`${base || ''}/api/sync/account/sync`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${syncToken}`,
      },
      body: JSON.stringify({
        device_name: deviceName || getLocalDeviceIdentity().deviceName,
        notes: dirtyNotes,
        bundle: fullLocalBundle,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `账号同步失败 (${res.status})`);
    }
    if (isNativeMobileShell()) {
      flushOutboxSnapshot(outbox, {
        fields: ['deleted_notes', 'card_reviews', 'attempts', 'review_logs', 'concept_behavior_events'],
      });
    }

    if (!isNativeMobileShell() && base && base !== location.origin && data.bundle) {
      await api.post('/api/sync/import-db', { bundle: data.bundle }).catch(() => {});
    }

    await storeSyncedBundle(data.bundle, {
      revision: data.revision || meta.revision || 1,
      conflicts: data.conflicts || [],
    });
    return data;
  } catch (e) {
    saveMeta({ status: 'error', lastError: e?.message || '账号同步失败' });
    throw e;
  }
}

export async function runFullSync({ allowLanScan = false } = {}) {
  const meta = loadMeta();
  const syncToken = getAccountSyncToken();
  if (isNativeMobileShell()) {
    if (meta.mode === 'cloud_db' && getMobileCloudSyncConfig().endpoint_url) {
      return await runCloudDbSync('both');
    }
    if (meta.mode === 'account' && syncToken) {
      return await runAccountSync();
    }
    const target = meta.lanUrl || getApiBase() || listTrustedLanPeers()[0]?.primaryUrl || '';
    if (target) {
      try {
        return await connectAndSyncLan(target);
      } catch (err) {
        if (allowLanScan) {
          return await autoDiscoverAndSyncLan();
        }
        throw err;
      }
    }
    if (allowLanScan) {
      return await autoDiscoverAndSyncLan();
    }
    const msg = '尚未配对电脑端，请先到“设置 → 同步与备份”主动点击“查找同 Wi-Fi 电脑”连接。';
    saveMeta({ status: 'idle', lastError: '' });
    throw new Error(msg);
  }
  if (meta.mode === 'cloud_db') {
    return await runCloudDbSync('both');
  }
  if (syncToken) {
    return await runAccountSync();
  }
  saveMeta({ status: 'syncing', lastError: '' });
  try {
    const bundle = await api.get('/api/sync/pull');
    await storeSyncedBundle(bundle);
    return { bundle, status: getSyncStatus() };
  } catch (e) {
    saveMeta({ status: 'error', lastError: e?.message || '读取同步数据失败' });
    throw e;
  }
}

export async function getLocalSyncedNotes() {
  const bundle = await getSyncedBundle();
  return bundle?.notes || [];
}

export async function saveLocalDraftNoteForSync(path, content) {
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kb_docs: [], learn: {} };
  const notes = [...(bundle.notes || [])];
  const idx = notes.findIndex((n) => n.path === path);
  const entry = {
    ...(idx >= 0 ? notes[idx] : {}),
    path,
    title: path.split('/').pop().replace(/\.md$/i, ''),
    content,
    body: content.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, ''),
    updated: new Date().toISOString(),
    dirty: true,
  };
  if (idx >= 0) notes[idx] = entry;
  else notes.unshift(entry);
  bundle.notes = notes;
  await idbSet('latest', bundle);
  // 若此前删除过同名路径，移除旧墓碑
  const ob = loadOutbox();
  if (ob.deleted_notes.some((d) => d.path === path)) {
    ob.deleted_notes = ob.deleted_notes.filter((d) => d.path !== path);
    saveOutbox(ob);
  }
  const counts = summarizeBundleCounts(bundle);
  saveMeta({ counts });
  return entry;
}

export async function syncPendingLocalNotes() {
  return await runFullSync();
}

/* ==================== 移动端离线参考资料库（KB）本地读写与检索 ==================== */
export async function createLocalKbOffline(name, description = '') {
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kbs: [], kb_docs: [], learn: {} };
  const id = `local_kb_${Date.now().toString(36)}`;
  const kbItem = {
    id,
    name: String(name || '自定义资料库').trim(),
    description: String(description || '手机本机新建的离线参考资料库').trim(),
    doc_count: 0,
    chunk_count: 0,
    allow_cloud: true,
    local_only: true,
  };
  bundle.kbs = [kbItem, ...(Array.isArray(bundle.kbs) ? bundle.kbs : [])];
  await idbSet('latest', bundle);
  return kbItem;
}

export async function addLocalKbDocOffline(kbId, kbName, { title, text, source = 'mobile_local' }) {
  const bundle = (await getSyncedBundle()) || { notes: [], memories: [], kbs: [], kb_docs: [], learn: {} };
  const cleanText = String(text || '').trim();
  const docId = `local_doc_${Date.now().toString(36)}`;
  const doc = {
    kb_id: kbId,
    kb_name: kbName || '参考资料库',
    doc_id: docId,
    title: String(title || '未命名资料').trim(),
    source,
    added: new Date().toISOString(),
    chars: cleanText.length,
    chunk_count: Math.max(1, Math.ceil(cleanText.length / 600)),
    text: cleanText,
  };
  bundle.kb_docs = [doc, ...(Array.isArray(bundle.kb_docs) ? bundle.kb_docs : [])];
  await idbSet('latest', bundle);
  const counts = summarizeBundleCounts(bundle);
  saveMeta({ counts });
  return doc;
}

export async function deleteLocalKbOffline(kbId) {
  const bundle = await getSyncedBundle();
  if (!bundle) return false;
  bundle.kbs = (bundle.kbs || []).filter((k) => String(k.id) !== String(kbId));
  bundle.kb_docs = (bundle.kb_docs || []).filter((d) => String(d.kb_id || d.kb_name || 'synced-kb') !== String(kbId));
  await idbSet('latest', bundle);
  saveMeta({ counts: summarizeBundleCounts(bundle) });
  return true;
}

export async function deleteLocalKbDocOffline(docId) {
  const bundle = await getSyncedBundle();
  if (!bundle) return false;
  bundle.kb_docs = (bundle.kb_docs || []).filter((d) => String(d.doc_id || d.title) !== String(docId));
  await idbSet('latest', bundle);
  saveMeta({ counts: summarizeBundleCounts(bundle) });
  return true;
}

export async function searchLocalKbOffline(query, { k = 6, includeNotes = true } = {}) {
  const bundle = (await getSyncedBundle()) || {};
  const q = String(query || '').trim().toLowerCase();
  if (!q) return { query: '', results: [], fallback_mode: false, offline_local: true };
  const rawTerms = q.split(/[\s,，、;；]+/).filter(Boolean);
  const bigrams = new Set();
  for (const t of rawTerms) {
    bigrams.add(t);
    if (t.length >= 2) {
      for (let i = 0; i < t.length - 1; i++) bigrams.add(t.slice(i, i + 2));
    }
  }
  const scoreText = (title, body) => {
    const tl = String(title || '').toLowerCase();
    const bl = String(body || '').toLowerCase();
    let sc = 0;
    if (tl.includes(q)) sc += 20;
    if (bl.includes(q)) sc += 14;
    for (const tk of rawTerms) {
      if (tl.includes(tk)) sc += 6;
      if (bl.includes(tk)) sc += 4;
    }
    for (const bg of bigrams) {
      if (bg.length >= 2 && (tl.includes(bg) || bl.includes(bg))) sc += 1;
    }
    return sc;
  };
  const excerpt = (txt) => {
    const s = String(txt || '');
    const idx = rawTerms.reduce((pos, tk) => (pos >= 0 ? pos : s.toLowerCase().indexOf(tk)), -1);
    if (idx < 0) return s.slice(0, 220);
    const start = Math.max(0, idx - 60);
    return (start > 0 ? '…' : '') + s.slice(start, start + 240) + (start + 240 < s.length ? '…' : '');
  };

  const candidates = [];
  const kbDocs = Array.isArray(bundle.kb_docs) ? bundle.kb_docs : [];
  for (const d of kbDocs) {
    const sc = scoreText(d.title, d.text);
    if (sc > 0) {
      candidates.push({
        id: d.doc_id || d.title,
        title: `${d.title || '未命名资料'}${d.kb_name ? ` · ${d.kb_name}` : ''}`,
        text: excerpt(d.text || ''),
        source_type: 'kb',
        ref: d.doc_id || d.title,
        score: sc,
      });
    }
  }
  if (includeNotes || !kbDocs.length) {
    for (const n of Array.isArray(bundle.notes) ? bundle.notes : []) {
      const relPath = String(n.path || '').replace(/\\/g, '/');
      if (n.is_memory || /(?:^|\/)(?:_private|_memories|_inbox)(?:\/|$)/i.test(relPath) || /\.conflict-[^/]+\.md$/i.test(relPath)) {
        continue;
      }
      const body = n.body || n.content || '';
      const sc = scoreText(n.title || n.path, body);
      if (sc > 0) {
        candidates.push({
          id: `note:${n.path}`,
          title: n.title || n.path,
          text: excerpt(body),
          source_type: 'note',
          ref: n.path,
          score: sc * 0.9,
        });
      }
    }
    for (const m of Array.isArray(bundle.memories) ? bundle.memories : []) {
      const sc = scoreText(m.key, m.content);
      if (sc > 0) {
        candidates.push({
          id: `mem:${m.id}`,
          title: m.key || `学习记忆 (${m.kind || 'fact'})`,
          text: excerpt(m.content || ''),
          source_type: 'memory',
          ref: m.id,
          score: sc * 0.8,
        });
      }
    }
  }
  candidates.sort((a, b) => b.score - a.score);
  return {
    query,
    results: candidates.slice(0, k),
    fallback_mode: kbDocs.length === 0,
    offline_local: true,
    kb_count: new Set(kbDocs.map((d) => d.kb_id || d.kb_name)).size,
  };
}
