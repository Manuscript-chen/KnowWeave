/* 知络 KnowWeave · 完整后端 API、无线自动发现与离线回退客户端（桌面同源 / 手机局域网断路器与独立离线回退） */
import { formatApiError, getUiLang } from './i18n.js?v=84';
import { streamHttpLines } from './native_bridge.js?v=84';
import { synthesizeOfflineFallback as _synthesizeOfflineFallback } from './offline_api.js?v=84';
export { formatApiError };

const STORAGE_BASE_KEY = 'kw_api_base';
const LAST_LAN_KEY = 'kw_last_lan_url';
const TRUSTED_PEERS_KEY = 'kw_trusted_peers_v1';
const CACHE_PREFIX = 'kw_cache:';

let _lanCircuitDownUntil = 0;
let _lanRecoveryProbeInFlight = false;
let _directAiProbe = null;

export function registerDirectAiProbe(fn) { _directAiProbe = typeof fn === 'function' ? fn : null; }
export function resetLanCircuit() { _lanCircuitDownUntil = 0; }
export function isLanCircuitOpen() { return Date.now() < _lanCircuitDownUntil; }
export function isDesktopConnected() { return !isMobileUnconfigured() && !isLanCircuitOpen(); }

export function hasLocalOrDirectAi(directReadyFn = null) {
  if (isDesktopConnected()) return true;
  try {
    const fn = typeof directReadyFn === 'function' ? directReadyFn : _directAiProbe;
    return Boolean(fn ? fn() : false);
  } catch {
    return false;
  }
}

export function needsDesktopCompute(feature) {
  if (isDesktopConnected()) return false;
  return feature === 'native_code_sandbox' || feature === 'project_workspace' || feature === 'whisper_media';
}

export function listTrustedLanPeers() {
  try {
    const raw = localStorage.getItem(TRUSTED_PEERS_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr)
      ? arr
          .filter((x) => x && ((Array.isArray(x.urls) && x.urls.length) || x.primaryUrl || x.url))
          .map((x) => {
            const u0 = x.primaryUrl || x.url || x.urls?.[0] || '';
            return { ...x, primaryUrl: u0, url: u0, urls: Array.isArray(x.urls) && x.urls.length ? x.urls : [u0] };
          })
      : [];
  } catch {
    return [];
  }
}

export function saveTrustedLanPeer(opts = {}) {
  const { serverName = '', name: aliasName = '', primaryUrl = '', url = '', urls = [], altUrls = [] } = opts || {};
  const allUrls = [
    ...new Set(
      [primaryUrl, url, ...(urls || []), ...(altUrls || [])]
        .map((u) => normalizeBaseUrl(u))
        .filter((u) => u && !isLoopbackUrl(u))
    ),
  ];
  if (!allUrls.length) return;
  const name = String(serverName || aliasName || '知络电脑').trim() || '知络电脑';
  const id = opts.id || `peer-${name.toLowerCase().replace(/[^a-z0-9\u4e00-\u9fa5_-]/g, '') || 'pc'}`;
  const prev = listTrustedLanPeers().filter((p) => p.id !== id && !p.urls.some((u) => allUrls.includes(u)));
  const merged = [
    {
      id,
      name,
      primaryUrl: allUrls[0],
      url: allUrls[0],
      urls: allUrls.slice(0, 6),
      lastSeen: new Date().toISOString(),
    },
    ...prev,
  ].slice(0, 6);
  try {
    localStorage.setItem(TRUSTED_PEERS_KEY, JSON.stringify(merged));
  } catch {}
}

export function disconnectLanPeer() {
  try {
    localStorage.removeItem(STORAGE_BASE_KEY);
  } catch {}
  resetLanCircuit();
}

export function isNativeMobileShell() {
  if (typeof window === 'undefined' || typeof location === 'undefined') return false;
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent : '';
  return Boolean(
    window.Capacitor?.isNativePlatform?.() ||
      location.protocol === 'capacitor:' ||
      location.protocol === 'file:' ||
      (location.hostname === 'localhost' && !location.port && /Android|iPhone|iPad/i.test(ua))
  );
}

export function isLoopbackUrl(url) {
  const s = String(url || '').trim();
  if (!s) return false;
  return /^(?:https?:\/\/)?(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])(?::\d+)?(?:\/|$)/i.test(s);
}

export function normalizeBaseUrl(url) {
  let raw = String(url || '').trim();
  if (!raw) return '';
  if (/^KWPAIR-/i.test(raw)) {
    try {
      const b64 = raw.replace(/^KWPAIR-/i, '').trim().replace(/-/g, '+').replace(/_/g, '/');
      const padded = b64 + '==='.slice((b64.length + 3) % 4);
      const decoded = decodeURIComponent(escape(atob(padded)));
      if (decoded) {
        const trimmed = decoded.trim();
        if (trimmed.startsWith('{')) {
          const obj = JSON.parse(trimmed);
          if (obj?.u) raw = String(obj.u).trim();
        } else {
          raw = trimmed;
        }
      }
    } catch {}
  }
  // 支持粘贴 knowweave://pair?url=... 或带 ?pair= 的配对链接
  if (/^knowweave:\/\//i.test(raw) || /[?&](?:url|pair)=/i.test(raw)) {
    try {
      const fake = raw.startsWith('knowweave://') ? raw.replace(/^knowweave:\/\//i, 'http://kw.local/') : raw;
      const u = new URL(fake, 'http://kw.local');
      const inner = u.searchParams.get('url') || u.searchParams.get('pair');
      if (inner) raw = inner.trim();
    } catch {}
  }
  let clean = raw.replace(/\/+$/, '');
  if (!/^https?:\/\//i.test(clean)) clean = `http://${clean}`;
  // 若仅输入了纯 IPv4 地址未带端口，自动补齐默认服务端口 :8765
  try {
    const parsed = new URL(clean);
    if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(parsed.hostname) && !parsed.port && !/:80$|\/.+/.test(raw)) {
      parsed.port = '8765';
    }
    clean = `${parsed.protocol}//${parsed.host}`;
  } catch {}
  return clean;
}

export function getApiBase() {
  try {
    const saved = localStorage.getItem(STORAGE_BASE_KEY);
    if (saved && saved.trim()) {
      const norm = normalizeBaseUrl(saved);
      // 手机真机壳上若历史缓存了本机回环地址，指向的是手机自身，必须自动清除
      if (isNativeMobileShell() && isLoopbackUrl(norm)) {
        localStorage.removeItem(STORAGE_BASE_KEY);
        return '';
      }
      return norm;
    }
  } catch {}
  // 手机端未配置配对电脑前返回空串并交由离线回退或手机独立直连处理
  return '';
}

export function isMobileUnconfigured() {
  return isNativeMobileShell() && !getApiBase();
}

export function setApiBase(url) {
  const clean = normalizeBaseUrl(url);
  if (isNativeMobileShell() && isLoopbackUrl(clean)) {
    const err = new Error(formatApiError({ error_code: 'ERR_MOBILE_LOOPBACK' }, getUiLang()));
    err.errorCode = 'ERR_MOBILE_LOOPBACK';
    throw err;
  }
  try {
    if (clean) {
      localStorage.setItem(STORAGE_BASE_KEY, clean);
      if (!isLoopbackUrl(clean)) localStorage.setItem(LAST_LAN_KEY, clean);
      resetLanCircuit();
    } else {
      localStorage.removeItem(STORAGE_BASE_KEY);
      resetLanCircuit();
    }
  } catch {}
  return getApiBase();
}

export function apiUrl(path) {
  if (!path || /^https?:\/\//i.test(path)) return path;
  const base = getApiBase();
  return base ? `${base}${path.startsWith('/') ? path : '/' + path}` : path;
}

const _MEM_CACHE = new Map();

export function cacheSet(key, value) {
  try {
    const raw = JSON.stringify({ ts: Date.now(), data: value });
    _MEM_CACHE.set(key, { raw, data: value });
    localStorage.setItem(CACHE_PREFIX + key, raw);
  } catch {}
}

export function cacheGet(key) {
  try {
    const raw = localStorage.getItem(CACHE_PREFIX + key);
    if (!raw) { _MEM_CACHE.delete(key); return null; }
    const hit = _MEM_CACHE.get(key);
    if (hit && hit.raw === raw) return hit.data ?? null;
    const data = JSON.parse(raw)?.data ?? null;
    _MEM_CACHE.set(key, { raw, data });
    return data;
  } catch {
    return null;
  }
}

/**
 * 统一客户端偏好 LWW 合并真值（main.js / api.js / sync_manager.js / studio_view.js 共用）：
 * - forceRemote=true（服务端重置 epoch）时以远端为准；
 * - appearance/interaction 与 profile 各自按 timestamp LWW 收敛，同时间戳本地优先（>=）防本机刚改设置被覆盖；
 * - profile 缺失的身份字段自动用对端与 learnProfile 补全。
 */
export function mergeUserPreferencesLww(localPrefs, remotePrefs, { learnProfile = null, forceRemote = false } = {}) {
  const loc = localPrefs && typeof localPrefs === 'object' ? localPrefs : {};
  const rem = remotePrefs && typeof remotePrefs === 'object' ? remotePrefs : {};
  if (forceRemote) {
    return {
      ...rem,
      appearance_updated_at: Number(rem.appearance_updated_at || 0),
      profile_updated_at: Number(rem.profile_updated_at || 0),
    };
  }
  const locApTs = Number(loc.appearance_updated_at || 0);
  const remApTs = Number(rem.appearance_updated_at || 0);
  const keepLocAp = Boolean(loc.appearance && locApTs > 0 && locApTs >= remApTs);

  const locProfTs = Number(loc.profile_updated_at || 0);
  const remProfTs = Number(rem.profile_updated_at || 0);
  const locProf = loc.profile && typeof loc.profile === 'object' ? loc.profile : {};
  const remProf = rem.profile && typeof rem.profile === 'object' ? rem.profile : {};
  const locHasId = Boolean(locProf.major || locProf.stage || locProf.display_name);
  const keepLocProf = Boolean(locHasId && locProfTs > 0 && locProfTs >= remProfTs);
  const mergedProfile = keepLocProf ? { ...remProf, ...locProf } : { ...locProf, ...remProf };
  const fillSource = keepLocProf ? remProf : locProf;
  for (const k of ['stage', 'grade', 'major', 'display_name', 'daily_minutes', 'learning_tracks', 'bio', 'tutor_name', 'onboarded']) {
    const empty = mergedProfile[k] === undefined || mergedProfile[k] === null || mergedProfile[k] === '' || (Array.isArray(mergedProfile[k]) && !mergedProfile[k].length);
    if (empty && fillSource[k] !== undefined && fillSource[k] !== null && fillSource[k] !== '') {
      mergedProfile[k] = fillSource[k];
    }
  }
  if (learnProfile && typeof learnProfile === 'object') {
    if (!mergedProfile.stage && learnProfile.stage) mergedProfile.stage = learnProfile.stage;
    if (!mergedProfile.grade && learnProfile.grade) mergedProfile.grade = learnProfile.grade;
    if (!mergedProfile.major && learnProfile.major) mergedProfile.major = learnProfile.major;
    if (!mergedProfile.display_name && learnProfile.name) mergedProfile.display_name = learnProfile.name;
    if (!mergedProfile.daily_minutes && learnProfile.daily_minutes) mergedProfile.daily_minutes = learnProfile.daily_minutes;
    if ((!mergedProfile.learning_tracks || !mergedProfile.learning_tracks.length) && Array.isArray(learnProfile.learning_tracks) && learnProfile.learning_tracks.length) {
      mergedProfile.learning_tracks = learnProfile.learning_tracks;
    }
  }
  if (mergedProfile.stage || mergedProfile.major) mergedProfile.onboarded = true;

  const base = keepLocAp ? { ...rem, ...loc } : { ...loc, ...rem };
  return {
    ...base,
    profile: mergedProfile,
    appearance: keepLocAp
      ? { ...(rem.appearance || {}), ...(loc.appearance || {}) }
      : { ...(loc.appearance || {}), ...(rem.appearance || {}) },
    interaction: keepLocAp
      ? { ...(rem.interaction || {}), ...(loc.interaction || {}) }
      : { ...(loc.interaction || {}), ...(rem.interaction || {}) },
    teaching_style: keepLocAp
      ? { ...(rem.teaching_style || {}), ...(loc.teaching_style || {}) }
      : { ...(loc.teaching_style || {}), ...(rem.teaching_style || {}) },
    appearance_updated_at: Math.max(locApTs, remApTs),
    profile_updated_at: Math.max(locProfTs, remProfTs),
  };
}

function synthesizeOfflineFallback(method, path, body = undefined) {
  return _synthesizeOfflineFallback(method, path, { cacheGet, mergeUserPreferencesLww, body });
}

export async function loadLanHints() {
  return { hints: [], subnets: [] };
}

export async function probeLanKnowWeave(baseUrl, timeoutMs = 650) {
  const clean = normalizeBaseUrl(baseUrl);
  const lang = getUiLang();
  if (!clean || (isNativeMobileShell() && isLoopbackUrl(clean))) {
    return { ok: false, url: clean, error: formatApiError({ error_code: 'ERR_LAN_ADDRESS_INVALID' }, lang) };
  }
  const t0 = performance.now();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(`${clean}/api/sync/ping`, { signal: ctrl.signal, cache: 'no-store' });
    const ms = Math.round(performance.now() - t0);
    if (!res.ok) {
      // 兼容旧版未升级 /api/sync/ping 的后端：回退测 /api/health
      const h = await fetch(`${clean}/api/health`, { signal: ctrl.signal, cache: 'no-store' });
      if (!h.ok) return { ok: false, url: clean, latencyMs: ms, error: `HTTP ${res.status}` };
      const hd = await h.json();
      if (hd?.ok) {
        return { ok: true, url: clean, latencyMs: ms, serverName: 'KnowWeave-PC', counts: null };
      }
      return { ok: false, url: clean, latencyMs: ms, error: formatApiError({ error_code: 'ERR_LAN_NOT_KNOWWEAVE' }, lang) };
    }
    const data = await res.json();
    if (data?.ok && (data?.app === 'knowweave' || data?.server_name)) {
      return {
        ok: true,
        url: clean,
        recommendedUrl: data.recommended_url || clean,
        serverName: data.server_name || 'KnowWeave-PC',
        counts: data.counts || null,
        lanUrls: data.lan_urls || [clean],
        latencyMs: ms,
      };
    }
    return { ok: false, url: clean, latencyMs: ms, error: formatApiError({ error_code: 'ERR_LAN_NOT_KNOWWEAVE' }, lang) };
  } catch (e) {
    return {
      ok: false,
      url: clean,
      error:
        e?.name === 'AbortError'
          ? formatApiError({ error_code: 'ERR_LAN_TIMEOUT' }, lang)
          : e?.message || formatApiError({ error_code: 'ERR_LAN_UNREACHABLE' }, lang),
    };
  } finally {
    clearTimeout(timer);
  }
}

const _COMMON_LAN_SUBNETS = [
  [192, 168, 0], [192, 168, 1], [192, 168, 31], [192, 168, 43],
  [192, 168, 137], [172, 20, 10], [192, 168, 2], [192, 168, 3],
  [192, 168, 5], [192, 168, 10], [192, 168, 50], [192, 168, 100],
  [192, 168, 123], [192, 168, 124],
];

const _PRIORITY_HOST_ORDER = (() => {
  const order = [];
  const add = (n) => {
    if (n >= 1 && n <= 254 && !order.includes(n)) order.push(n);
  };
  for (let i = 2; i <= 45; i++) add(i);
  for (let i = 100; i <= 145; i++) add(i);
  add(1);
  for (let i = 46; i <= 99; i++) add(i);
  for (let i = 146; i <= 254; i++) add(i);
  return order;
})();

async function _scanLanTargets({
  onProgress,
  port = 8765,
  stopOnFirst = false,
  includeTrustedPeers = true,
  fastTimeoutMs = 750,
  scanTimeoutMs = 420,
  batchSize = 36,
  maxSubnets = 9,
  fullScanSubnets = 4,
  fastLabel = '正在快速重连已信任的电脑…',
  scanLabel = '正在同一 Wi-Fi 下扫描知络电脑',
} = {}) {
  const tried = new Set();
  const hits = [];
  const seenKeys = new Set();
  const report = (msg) => {
    try {
      onProgress?.(msg);
    } catch {}
  };
  const recordHit = (res) => {
    if (!res?.ok || !res.url) return null;
    const key = res.recommendedUrl || res.url;
    if (seenKeys.has(key)) return null;
    seenKeys.add(key);
    hits.push(res);
    return res;
  };

  const curBase = getApiBase();
  const fastCandidates = [];
  try {
    const lastLan = localStorage.getItem(LAST_LAN_KEY);
    if (lastLan) fastCandidates.push(normalizeBaseUrl(lastLan));
  } catch {}
  if (curBase && !isLoopbackUrl(curBase)) fastCandidates.push(curBase);
  if (includeTrustedPeers) {
    for (const peer of listTrustedLanPeers()) {
      for (const u of peer.urls || []) {
        if (u && !isLoopbackUrl(u)) fastCandidates.push(u);
      }
    }
  }
  const hintData = await loadLanHints();
  for (const h of hintData.hints || []) {
    if (h && !isLoopbackUrl(h)) fastCandidates.push(h);
  }
  const uniqueFast = [...new Set(fastCandidates.filter(Boolean))];
  if (uniqueFast.length) {
    report(fastLabel);
    const fastRes = await Promise.all(
      uniqueFast.map((u) => {
        tried.add(u);
        return probeLanKnowWeave(u, fastTimeoutMs);
      })
    );
    fastRes.forEach(recordHit);
    if (stopOnFirst && hits.length) return hits;
  }

  const subnets = [];
  const pushSubnet = (s) => {
    if (s && /^\d+\.\d+\.\d+$/.test(s) && !subnets.includes(s)) subnets.push(s);
  };
  for (const u of uniqueFast) {
    const m = u.match(/http:\/\/(\d+\.\d+\.\d+)\.\d+/);
    if (m) pushSubnet(m[1]);
  }
  for (const octs of _COMMON_LAN_SUBNETS) pushSubnet(octs.join('.'));

  const quickHosts = _PRIORITY_HOST_ORDER.slice(0, 72);
  const targetSubnets = subnets.slice(0, hits.length && !stopOnFirst ? 2 : maxSubnets);
  for (let sIdx = 0; sIdx < targetSubnets.length; sIdx++) {
    const sub = targetSubnets[sIdx];
    const hosts = sub.startsWith('172.')
      ? Array.from({ length: 16 }, (_, idx) => idx + 1)
      : stopOnFirst || (sIdx < fullScanSubnets && !hits.length)
      ? _PRIORITY_HOST_ORDER
      : quickHosts;
    report(`${scanLabel}（第 ${sIdx + 1}/${targetSubnets.length} 组）…`);
    for (let i = 0; i < hosts.length; i += batchSize) {
      const urls = hosts
        .slice(i, i + batchSize)
        .map((h) => `http://${sub}.${h}:${port}`)
        .filter((u) => {
          if (tried.has(u)) return false;
          tried.add(u);
          return true;
        });
      if (!urls.length) continue;
      if (stopOnFirst) {
        const firstHit = await new Promise((resolve) => {
          let pending = urls.length;
          let settled = false;
          urls.forEach((u) => {
            probeLanKnowWeave(u, scanTimeoutMs).then((res) => {
              if (settled) return;
              if (res.ok) {
                settled = true;
                resolve(res);
                return;
              }
              pending -= 1;
              if (pending <= 0) resolve(null);
            });
          });
        });
        if (firstHit) {
          recordHit(firstHit);
          return hits;
        }
      } else {
        const resList = await Promise.all(urls.map((u) => probeLanKnowWeave(u, scanTimeoutMs)));
        resList.forEach(recordHit);
        if (hits.length > 0 && i >= batchSize) break;
      }
    }
  }
  return hits;
}

export async function discoverLanDevices({ onProgress, port = 8765 } = {}) {
  const curBase = getApiBase();
  const makeDevId = (u) => {
    let h = 2166136261;
    for (let i = 0; i < u.length; i++) {
      h ^= u.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return `dev-${(h >>> 0).toString(16).slice(0, 6)}`;
  };
  const hits = await _scanLanTargets({
    onProgress,
    port,
    stopOnFirst: false,
    includeTrustedPeers: true,
    fastTimeoutMs: 750,
    scanTimeoutMs: 400,
    batchSize: 36,
    maxSubnets: 9,
    fullScanSubnets: 4,
    fastLabel: '正在快速重连已信任的电脑…',
    scanLabel: '正在同一 Wi-Fi 下扫描知络电脑',
  });
  return hits.map((res) => {
    const key = res.recommendedUrl || res.url;
    const isCur = Boolean(curBase && normalizeBaseUrl(curBase) === normalizeBaseUrl(key));
    return {
      id: makeDevId(key),
      name: res.serverName || '知络电脑',
      role: '电脑',
      url: key,
      latencyMs: res.latencyMs ?? null,
      lastSeen: new Date().toISOString(),
      state: isCur ? 'connected' : 'pending_pair',
      counts: res.counts || null,
    };
  });
}

export async function discoverLanBackend({ onProgress, port = 8765 } = {}) {
  const hits = await _scanLanTargets({
    onProgress,
    port,
    stopOnFirst: true,
    includeTrustedPeers: false,
    fastTimeoutMs: 850,
    scanTimeoutMs: 460,
    batchSize: 32,
    maxSubnets: 7,
    fullScanSubnets: 7,
    fastLabel: '正在连上次配对的电脑…',
    scanLabel: '正在同一 Wi-Fi 下找知络电脑',
  });
  return hits[0] || null;
}

export async function testBackendHealth(baseUrl = getApiBase()) {
  const clean = normalizeBaseUrl(baseUrl);
  const lang = getUiLang();
  if (isNativeMobileShell() && !clean) {
    return {
      ok: false,
      unconfigured: true,
      error: formatApiError({ error_code: 'ERR_LAN_UNPAIRED_HINT' }, lang),
    };
  }
  if (isNativeMobileShell() && isLoopbackUrl(clean)) {
    return {
      ok: false,
      error: formatApiError({ error_code: 'ERR_LAN_LOOPBACK_HINT' }, lang),
    };
  }
  const url = (clean || '') + '/api/health';
  const t0 = performance.now();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 3800);
  try {
    const res = await fetch(url, { signal: ctrl.signal, cache: 'no-store' });
    const ms = Math.round(performance.now() - t0);
    if (!res.ok) return { ok: false, latencyMs: ms, error: `HTTP ${res.status}` };
    const data = await res.json();
    return { ok: Boolean(data?.ok), version: data?.version || '-', latencyMs: ms, url: clean || location.origin };
  } catch (e) {
    const timeoutCode = isNativeMobileShell() ? 'ERR_LAN_TIMEOUT' : 'ERR_LOCAL_BACKEND_TIMEOUT';
    return {
      ok: false,
      error:
        e?.name === 'AbortError'
          ? formatApiError({ error_code: timeoutCode }, lang)
          : e?.message || formatApiError({ error_code: 'ERR_LAN_UNREACHABLE' }, lang),
    };
  } finally {
    clearTimeout(timer);
  }
}

async function request(method, path, body, isForm = false, reqOpts = null) {
  // 手机端尚未绑定电脑 IP 时立即优先走离线同步缓存，不向手机自身发起无效请求
  if (isMobileUnconfigured()) {
    const offline = synthesizeOfflineFallback(method, path, body);
    if (offline !== undefined) return offline;
    const err = new Error(formatApiError({ error_code: 'ERR_OFFLINE_UNCONFIGURED' }, getUiLang()));
    err.errorCode = 'ERR_OFFLINE_UNCONFIGURED';
    err.isOffline = true;
    throw err;
  }

  // 移动端局域网断路器已开启时：所有本地已支持的读写请求 0ms 立即走本地离线存储，后台单次静默探测电脑是否恢复在线
  if (isNativeMobileShell() && isLanCircuitOpen()) {
    if (!_lanRecoveryProbeInFlight) {
      _lanRecoveryProbeInFlight = true;
      const curBase = getApiBase();
      if (curBase) {
        probeLanKnowWeave(curBase, 950)
          .then((r) => {
            if (r?.ok) resetLanCircuit();
          })
          .catch(() => {})
          .finally(() => {
            _lanRecoveryProbeInFlight = false;
          });
      } else {
        _lanRecoveryProbeInFlight = false;
      }
    }
    const offlineFast = synthesizeOfflineFallback(method, path, body);
    if (offlineFast !== undefined) return offlineFast;
  }

  const ctrl = new AbortController();
  const extSignal = reqOpts?.signal || null;
  const onExtAbort = () => ctrl.abort();
  if (extSignal) {
    if (extSignal.aborted) {
      const abErr = new DOMException('Aborted', 'AbortError');
      throw abErr;
    }
    extSignal.addEventListener('abort', onExtAbort, { once: true });
  }
  const timeoutMs = isNativeMobileShell() ? (isForm ? 60000 : method === 'GET' ? 2800 : 12000) : 0;
  const timer = timeoutMs ? setTimeout(() => ctrl.abort(), timeoutMs) : null;

  const opts = { method, headers: {}, signal: ctrl.signal };
  if (body !== undefined) {
    if (isForm) {
      opts.body = body;
    } else {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
  }

  try {
    const res = await fetch(apiUrl(path), opts);
    if (isNativeMobileShell()) resetLanCircuit();
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      let errData = null;
      try {
        errData = await res.json();
        msg = formatApiError(errData, getUiLang()) || errData?.detail || errData?.message || msg;
      } catch {}
      const httpErr = new Error(msg);
      httpErr.status = res.status;
      if (errData && typeof errData === 'object') {
        if (errData.error_code) httpErr.errorCode = errData.error_code;
        if (errData.params && typeof errData.params === 'object') httpErr.params = errData.params;
        if (errData.detail !== undefined) httpErr.detail = errData.detail;
      }
      throw httpErr;
    }
    const ct = res.headers.get('content-type') || '';
    const data = ct.includes('application/json') ? await res.json() : await res.text();
    if (method === 'GET' && ct.includes('application/json')) {
      const skipBigGraphCache =
        path.startsWith('/api/graph') &&
        data &&
        typeof data === 'object' &&
        ((Array.isArray(data.note_links) && data.note_links.length > 400) ||
          (Array.isArray(data.note_nodes) && data.note_nodes.length > 220));
      if (!skipBigGraphCache) {
        cacheSet(path, data);
      }
    }
    return data;
  } catch (e) {
    if (extSignal?.aborted) {
      throw e;
    }
    // 手机访问局域网电脑发生网络中断/超时，或命中桌面回环安全墙 HTTP 403（非同步路由按 ADR-0011 拒绝远程调用）时，立即开启断路保护并切回手机离线自治层
    const isLanLoopbackBlocked =
      isNativeMobileShell() &&
      (e?.status === 403 || e?.errorCode === 'ERR_FORBIDDEN' || e?.errorCode === 'ERR_LOCAL_CLIENT_ONLY');
    if (isNativeMobileShell() && (!e?.status || isLanLoopbackBlocked)) {
      _lanCircuitDownUntil = Date.now() + 18000;
      const offline = synthesizeOfflineFallback(method, path, body);
      if (offline !== undefined) return offline;
    } else if (method === 'GET') {
      const offline = synthesizeOfflineFallback('GET', path);
      if (offline !== undefined) return offline;
    }
    if (e?.name === 'AbortError') {
      const code = isNativeMobileShell() ? 'ERR_LAN_TIMEOUT' : 'ERR_LOCAL_BACKEND_TIMEOUT';
      const timeoutErr = new Error(formatApiError({ error_code: code }, getUiLang()));
      timeoutErr.errorCode = code;
      timeoutErr.isOffline = true;
      throw timeoutErr;
    }
    throw e;
  } finally {
    if (timer) clearTimeout(timer);
    if (extSignal) extSignal.removeEventListener('abort', onExtAbort);
  }
}

export const api = {
  get: (p, reqOpts) => request('GET', p, undefined, false, reqOpts),
  post: (p, b) => request('POST', p, b ?? {}),
  put: (p, b) => request('PUT', p, b ?? {}),
  patch: (p, b) => request('PATCH', p, b ?? {}),
  del: (p) => request('DELETE', p),
  upload: (p, formData) => request('POST', p, formData, true),

  async streamSSE(path, body, onEvent, signal) {
    if (isMobileUnconfigured()) {
      const err = new Error(formatApiError({ error_code: 'ERR_OFFLINE_UNCONFIGURED' }, getUiLang()));
      err.errorCode = 'ERR_OFFLINE_UNCONFIGURED';
      err.isOffline = true;
      throw err;
    }
    const emitBlock = (raw) => {
      if (!raw || !raw.trim()) return;
      let evType = 'message';
      const dataLines = [];
      for (const rawLn of raw.split(/\r?\n/)) {
        if (rawLn.startsWith('event:')) evType = rawLn.slice(6).trim();
        else if (rawLn.startsWith('data:')) dataLines.push(rawLn.slice(5).trim());
      }
      if (!dataLines.length) return;
      try {
        const payload = JSON.parse(dataLines.join('\n'));
        const kind = payload?.type || evType;
        if (payload && typeof payload === 'object' && (payload.error_code || payload.notice_code)) {
          const formatted = formatApiError(payload, getUiLang());
          if (formatted) {
            if (payload.message !== undefined && payload.raw_message === undefined) {
              payload.raw_message = payload.message;
            }
            payload.message = formatted;
          }
        }
        onEvent(kind, payload);
      } catch {}
    };

    // 手机原生壳下优先走 Java 原生后台流通道 + 前台保活服务，切后台或息屏时连接不断、事件完整缓存，切回即刻回放
    const targetUrl = apiUrl(path);
    if (
      isNativeMobileShell() &&
      /^https?:\/\//i.test(targetUrl) &&
      typeof window !== 'undefined' &&
      Boolean(window.KnowWeaveNative?.startStream)
    ) {
      let curBlockLines = [];
      await streamHttpLines({
        url: targetUrl,
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify(body ?? {}),
        signal,
        onLine: (ln) => {
          if (ln === '') {
            if (curBlockLines.length) {
              emitBlock(curBlockLines.join('\n'));
              curBlockLines = [];
            }
          } else {
            curBlockLines.push(ln);
          }
        },
      });
      if (curBlockLines.length) {
        emitBlock(curBlockLines.join('\n'));
      }
      return;
    }

    const res = await fetch(targetUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body ?? {}),
      signal,
    });
    if (!res.ok) {
      const txt = await res.text();
      let msg = txt || `HTTP ${res.status}`;
      let errData = null;
      try {
        errData = JSON.parse(txt);
        if (errData && typeof errData === 'object') {
          msg = formatApiError(errData, getUiLang()) || errData.detail || errData.message || msg;
        }
      } catch {}
      const sseErr = new Error(msg);
      sseErr.status = res.status;
      if (errData && typeof errData === 'object') {
        if (errData.error_code) sseErr.errorCode = errData.error_code;
        if (errData.params && typeof errData.params === 'object') sseErr.params = errData.params;
        if (errData.detail !== undefined) sseErr.detail = errData.detail;
      }
      throw sseErr;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    const drainEvents = () => {
      while (true) {
        const m = /\r?\n\r?\n/.exec(buf);
        if (!m) break;
        const raw = buf.slice(0, m.index);
        buf = buf.slice(m.index + m[0].length);
        emitBlock(raw);
      }
    };
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          buf += decoder.decode();
          drainEvents();
          if (buf.trim()) {
            emitBlock(buf);
            buf = '';
          }
          break;
        }
        buf += decoder.decode(value, { stream: true });
        drainEvents();
      }
    } finally {
      try {
        reader.releaseLock();
      } catch {}
    }
  },
};
