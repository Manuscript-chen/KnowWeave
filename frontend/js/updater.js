/* 知络 KnowWeave · 克制的应用内检查更新、双通道管理、更新日志渲染与诊断摘要 (updater.js)
 * - 启动后延后 3 秒、12 小时冷却静默检查（开发态 / 离线模式 / 手机未连电脑时自动跳过，零打扰）
 * - 支持稳定版 / 预览版双通道切换；只读安装或移动端引导至对应 GitHub Release 页
 * - 轻量级 Keep-a-Changelog Markdown 渲染器（纯转义安全输出，不引入重解析器）
 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang, translateUiString } from './i18n.js?v=84';
import { esc, safeHttpUrl } from './ui.js?v=84';

const UPDATER_PREFS_KEY = 'kw_updater_prefs_v1';
const LOCAL_PREFS_KEY = 'kw_local_prefs_v1';
const GITHUB_RELEASES_API_BASE = 'https://api.github.com/repos/Manuscript-chen/KnowWeave/releases';
const GITHUB_RELEASES_PAGE_URL = 'https://github.com/Manuscript-chen/KnowWeave/releases';

export const APP_VERSION = '0.4.1';
export const STARTUP_CHECK_DELAY_MS = 3000;
export const STARTUP_CHECK_COOLDOWN_MS = 12 * 60 * 60 * 1000;

let _cachedUpdateInfo = null;
let _startupScheduled = false;
let _activeUpdateJob = null;
let _activeUpdateMeta = null;
let _activeApkReqId = '';
const _updateStageListeners = new Set();

const SEMVER_RE = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/;

export function parseSemver(raw) {
  const m = String(raw || '').trim().match(SEMVER_RE);
  if (!m) return null;
  const major = Number(m[1]);
  const minor = Number(m[2]);
  const patch = Number(m[3]);
  const pre = m[4] ?? null;
  if (pre === null) return { major, minor, patch, isRelease: 1, preParts: [] };
  const preParts = pre.split('.').map((p) => (/^\d+$/.test(p) ? [0, Number(p), ''] : [1, 0, p]));
  return { major, minor, patch, isRelease: 0, preParts };
}

export function isNewerVersion(candidate, current) {
  const a = parseSemver(candidate);
  const b = parseSemver(current);
  if (!a || !b) return false;
  for (const key of ['major', 'minor', 'patch', 'isRelease']) {
    if (a[key] !== b[key]) return a[key] > b[key];
  }
  const len = Math.max(a.preParts.length, b.preParts.length);
  for (let i = 0; i < len; i++) {
    if (i >= a.preParts.length) return false;
    if (i >= b.preParts.length) return true;
    const [at, an, as] = a.preParts[i];
    const [bt, bn, bs] = b.preParts[i];
    if (at !== bt) return at > bt;
    if (at === 0 && an !== bn) return an > bn;
    if (at === 1 && as !== bs) return as > bs;
  }
  return false;
}

export function getCurrentAppVersion(about = null) {
  const fromAbout = String(about?.version || '').trim().replace(/^v/i, '');
  if (fromAbout) return fromAbout;
  try {
    const fromNative = String(typeof window !== 'undefined' ? window.KnowWeaveNative?.getAppVersion?.() || '' : '')
      .trim()
      .replace(/^v/i, '');
    if (fromNative) return fromNative;
  } catch {
    // ignore native bridge read error
  }
  return APP_VERSION;
}

export function isNativeAndroidApkUpdaterAvailable() {
  return Boolean(
    isNativeMobileShell() &&
      typeof window !== 'undefined' &&
      typeof window.KnowWeaveNative?.downloadAndInstallApk === 'function'
  );
}

function _isLocalAirgappedOffline() {
  try {
    const raw =
      (typeof window !== 'undefined' && window.KnowWeaveNative?.getItem?.(LOCAL_PREFS_KEY)) ||
      (typeof localStorage !== 'undefined' ? localStorage.getItem(LOCAL_PREFS_KEY) : '');
    if (!raw) return false;
    const parsed = JSON.parse(raw);
    const priv = parsed?.privacy || {};
    return Boolean(priv.airgapped_offline || priv.local_only);
  } catch {
    return false;
  }
}

function _pickAndroidApkAsset(assets) {
  const list = Array.isArray(assets) ? assets : [];
  const apks = list.filter((a) => /\.apk$/i.test(String(a?.name || '')) && safeHttpUrl(a?.browser_download_url));
  if (!apks.length) return null;
  const releaseApk = apks.find((a) => !/debug/i.test(String(a.name || '')));
  return releaseApk || apks[0];
}

function _extractSha256Digest(raw) {
  const txt = String(raw || '').trim();
  if (!txt) return '';
  const cleaned = txt.replace(/^sha256:/i, '').trim().toLowerCase();
  return /^[a-f0-9]{64}$/.test(cleaned) ? cleaned : '';
}

async function _checkMobileDirectGithubRelease({ channel = 'stable', currentVersion = getCurrentAppVersion() } = {}) {
  const ch = channel === 'preview' ? 'preview' : 'stable';
  const curVer = String(currentVersion || APP_VERSION).trim().replace(/^v/i, '') || APP_VERSION;
  if (_isLocalAirgappedOffline()) {
    return {
      ok: true,
      status: 'skipped',
      reason: 'airgapped_offline',
      update_available: false,
      current_version: curVer,
      channel: ch,
      release_url: GITHUB_RELEASES_PAGE_URL,
      is_mobile_direct: true,
    };
  }
  const url = ch === 'preview' ? `${GITHUB_RELEASES_API_BASE}?per_page=8` : `${GITHUB_RELEASES_API_BASE}/latest`;
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 12000) : 0;
  try {
    const resp = await fetch(url, {
      method: 'GET',
      headers: { Accept: 'application/vnd.github+json' },
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
    if (resp.status === 404) {
      return {
        ok: true,
        status: 'up_to_date',
        reason: 'no_published_manifest',
        update_available: false,
        current_version: curVer,
        channel: ch,
        release_url: GITHUB_RELEASES_PAGE_URL,
        is_mobile_direct: true,
      };
    }
    if (!resp.ok) {
      throw new Error(`GitHub Releases HTTP ${resp.status}`);
    }
    const data = await resp.json();
    let rel = null;
    if (ch === 'preview' && Array.isArray(data)) {
      rel = data.find((r) => r && !r.draft && String(r.tag_name || '').trim() !== 'update-preview') || null;
    } else if (data && typeof data === 'object' && !data.draft) {
      rel = data;
    }
    if (!rel) {
      return {
        ok: true,
        status: 'up_to_date',
        reason: 'no_published_manifest',
        update_available: false,
        current_version: curVer,
        channel: ch,
        release_url: GITHUB_RELEASES_PAGE_URL,
        is_mobile_direct: true,
      };
    }
    const latestVer = String(rel.tag_name || '').trim().replace(/^v/i, '');
    const releaseUrl = safeHttpUrl(rel.html_url) || GITHUB_RELEASES_PAGE_URL;
    const apkAsset = _pickAndroidApkAsset(rel.assets);
    const apkUrl = apkAsset ? safeHttpUrl(apkAsset.browser_download_url) : '';
    const apkSize = apkAsset ? Math.max(0, Number(apkAsset.size || 0) || 0) : 0;
    const apkName = apkAsset ? String(apkAsset.name || '').trim() : '';
    const apkSha = _extractSha256Digest(apkAsset?.digest || '');
    const newer = isNewerVersion(latestVer, curVer);
    return {
      ok: true,
      status: newer ? 'available' : 'up_to_date',
      update_available: newer,
      current_version: curVer,
      latest_version: latestVer || curVer,
      channel: ch,
      pub_date: String(rel.published_at || rel.created_at || ''),
      notes: String(rel.body || ''),
      release_url: releaseUrl,
      platform_key: 'android-apk',
      download_url: apkUrl,
      android_download_url: apkUrl,
      android_size_bytes: apkSize,
      android_sha256: apkSha,
      size_bytes: apkSize,
      apk_name: apkName,
      sha256: apkSha,
      verified: false,
      is_mobile_direct: true,
      can_install: false,
      can_install_apk: Boolean(apkUrl && isNativeAndroidApkUpdaterAvailable()),
    };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

function _notifyUpdateStageListeners() {
  for (const fn of _updateStageListeners) {
    try {
      fn(_activeUpdateJob, _activeUpdateMeta);
    } catch {
      // ignore listener errors
    }
  }
}

export function getActiveUpdateStageJob() {
  return _activeUpdateJob;
}

export function getActiveUpdateStageMeta() {
  return _activeUpdateMeta;
}

export function subscribeUpdateStageJob(listener) {
  if (typeof listener !== 'function') return () => {};
  _updateStageListeners.add(listener);
  return () => _updateStageListeners.delete(listener);
}

export function clearActiveUpdateStageJob() {
  _activeUpdateJob = null;
  _notifyUpdateStageListeners();
}

export function readUpdaterPrefs() {
  try {
    const raw = localStorage.getItem(UPDATER_PREFS_KEY);
    if (!raw) return { previewChannel: false, lastStartupCheckAt: 0 };
    const parsed = JSON.parse(raw);
    return {
      previewChannel: Boolean(parsed?.previewChannel),
      lastStartupCheckAt: Number(parsed?.lastStartupCheckAt || 0) || 0,
    };
  } catch {
    return { previewChannel: false, lastStartupCheckAt: 0 };
  }
}

export function writeUpdaterPrefs(patch = {}) {
  const next = { ...readUpdaterPrefs(), ...patch };
  try {
    localStorage.setItem(UPDATER_PREFS_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota errors.
  }
  return next;
}

export function getCachedUpdateInfo() {
  return _cachedUpdateInfo;
}

export function getActiveUpdateChannel() {
  return readUpdaterPrefs().previewChannel ? 'preview' : 'stable';
}

export function setPreviewUpdateChannel(enabled) {
  return writeUpdaterPrefs({
    previewChannel: Boolean(enabled),
    ...(enabled ? { lastStartupCheckAt: 0 } : {}),
  });
}

export async function fetchAboutInfo() {
  if (isMobileUnconfigured()) return null;
  return api.get('/api/system/about').catch(() => null);
}

export async function checkForUpdates({ channel = getActiveUpdateChannel(), force = false } = {}) {
  const ch = channel === 'preview' ? 'preview' : 'stable';
  const curVer = getCurrentAppVersion(null);
  let res = null;
  if (isMobileUnconfigured()) {
    res = await _checkMobileDirectGithubRelease({ channel: ch, currentVersion: curVer });
  } else {
    try {
      res = await api.get(`/api/system/update/check?channel=${encodeURIComponent(ch)}&force=${force ? '1' : '0'}`);
      if (res && typeof res === 'object') {
        const apkUrl = safeHttpUrl(
          res.android_download_url || (/\.apk$/i.test(String(res.download_url || '')) ? res.download_url : '')
        );
        const apkSize = Math.max(0, Number(res.android_size_bytes || (apkUrl ? res.size_bytes : 0) || 0) || 0);
        const apkSha = _extractSha256Digest(res.android_sha256 || (apkUrl ? res.sha256 : ''));
        if (apkUrl || isNativeMobileShell()) {
          res = {
            ...res,
            android_download_url: apkUrl || res.android_download_url || '',
            android_size_bytes: apkSize,
            android_sha256: apkSha || res.android_sha256 || '',
            can_install_apk: Boolean(apkUrl && isNativeAndroidApkUpdaterAvailable()),
            ...(isNativeMobileShell() && apkUrl
              ? {
                  platform_key: 'android-apk',
                  download_url: apkUrl,
                  size_bytes: apkSize || Number(res.size_bytes || 0) || 0,
                }
              : {}),
          };
        }
      }
    } catch (err) {
      if (isNativeMobileShell()) {
        res = await _checkMobileDirectGithubRelease({ channel: ch, currentVersion: curVer });
      } else {
        throw err;
      }
    }
  }
  if (res && typeof res === 'object') {
    _cachedUpdateInfo = res;
    if (typeof window !== 'undefined' && typeof CustomEvent !== 'undefined') {
      window.dispatchEvent(new CustomEvent('kw:update-status-changed', { detail: res }));
    }
  }
  return res;
}

export async function stageDesktopUpdate(info) {
  if (!info || !info.download_url || !info.sha256) {
    throw new Error('missing_update_package_metadata');
  }
  return api.post('/api/system/update/stage', {
    download_url: info.download_url,
    sha256: info.sha256,
    version: info.latest_version || 'next',
  });
}

export async function startDesktopUpdateStage(info) {
  if (!info || !info.download_url || !info.sha256) {
    throw new Error('missing_update_package_metadata');
  }
  _activeUpdateMeta = { ...info };
  const res = await api.post('/api/system/update/stage/start', {
    download_url: info.download_url,
    sha256: info.sha256,
    version: info.latest_version || info.version || 'next',
    size_bytes: Math.max(0, Number(info.size_bytes || info.size || 0) || 0),
  });
  const job = res?.job || res || null;
  if (job && typeof job === 'object') {
    _activeUpdateJob = job;
    _notifyUpdateStageListeners();
  }
  return job;
}

export async function pollDesktopUpdateStage(jobId) {
  const id = String(jobId || _activeUpdateJob?.job_id || '').trim();
  if (!id) return null;
  const res = await api.get(`/api/system/update/stage/${encodeURIComponent(id)}`);
  const job = res?.job || res || null;
  if (job && typeof job === 'object') {
    _activeUpdateJob = job;
    _notifyUpdateStageListeners();
  }
  return job;
}

export async function cancelDesktopUpdateStage(jobId) {
  const id = String(jobId || _activeUpdateJob?.job_id || '').trim();
  if (!id) return null;
  const res = await api.post(`/api/system/update/stage/${encodeURIComponent(id)}/cancel`, {});
  const job = res?.job || res || null;
  if (job && typeof job === 'object') {
    _activeUpdateJob = job;
    _notifyUpdateStageListeners();
  }
  return job;
}

/* ==================== 原生 Android 应用内 APK 下载安装桥接 ==================== */
function _handleNativeApkUpdateEvent(reqId, kind, payloadJson) {
  if (_activeApkReqId && reqId && String(reqId) !== _activeApkReqId) return;
  let payload = {};
  if (payloadJson && typeof payloadJson === 'object') {
    payload = payloadJson;
  } else if (typeof payloadJson === 'string' && payloadJson.trim()) {
    try {
      payload = JSON.parse(payloadJson);
    } catch {
      payload = { message: payloadJson };
    }
  }
  const k = String(kind || payload.status || payload.phase || '').trim().toLowerCase();
  const prev = _activeUpdateJob && _activeUpdateJob.is_apk ? _activeUpdateJob : {};
  const hasBytesDone =
    (payload.bytes_done !== undefined && payload.bytes_done !== null) ||
    (payload.bytesDone !== undefined && payload.bytesDone !== null);
  let bytesDone = Number(payload.bytes_done ?? payload.bytesDone ?? prev.bytes_done ?? 0) || 0;
  const bytesTotal = Number(payload.bytes_total ?? payload.bytesTotal ?? prev.bytes_total ?? 0) || 0;
  const computedPct = bytesTotal > 0 ? Math.min(99, Math.round((bytesDone / bytesTotal) * 100)) : Number(prev.pct || 0);
  const rawPct = payload.pct !== undefined && payload.pct !== null ? Number(payload.pct) : computedPct;
  const speedBps = Number(payload.speed_bps ?? payload.speedBps ?? (k === 'progress' || k === 'downloading' ? prev.speed_bps : 0) ?? 0) || 0;
  const etaRaw = payload.eta_sec ?? payload.etaSec;
  const etaSec = etaRaw !== undefined && etaRaw !== null && Number.isFinite(Number(etaRaw)) ? Number(etaRaw) : speedBps > 0 && bytesTotal > bytesDone ? Math.ceil((bytesTotal - bytesDone) / speedBps) : null;
  const apkFile = String(payload.apk_file || payload.apkFile || payload.fileName || payload.file || prev.apk_file || '').trim();
  const sha = _extractSha256Digest(payload.sha256 || prev.sha256 || '') || String(payload.sha256 || prev.sha256 || '').trim();
  const mirrorLabel = String(payload.mirror_label || payload.mirrorLabel || prev.mirror_label || 'GitHub Releases').trim();

  let status = prev.status || 'downloading';
  let phase = prev.phase || 'downloading';
  let pct = Math.max(0, Math.min(100, Math.round(rawPct || 0)));
  let errMsg = String(payload.error_message || payload.message || payload.error || '').trim();

  if (k === 'progress' || k === 'downloading') {
    status = 'downloading';
    phase = 'downloading';
    errMsg = '';
  } else if (k === 'verifying') {
    status = 'verifying';
    phase = 'verifying';
    pct = Math.max(93, Math.min(99, pct || 95));
    errMsg = '';
  } else if (k === 'ready') {
    status = 'ready';
    phase = 'ready';
    pct = 100;
    errMsg = '';
  } else if (k === 'permission_required') {
    status = 'permission_required';
    phase = 'permission_required';
    pct = 100;
    errMsg = '';
  } else if (k === 'installing') {
    status = 'installing';
    phase = 'installing';
    pct = 100;
    errMsg = '';
  } else if (k === 'done') {
    status = 'done';
    phase = 'done';
    pct = 100;
    errMsg = '';
  } else if (k === 'cancelled') {
    status = 'cancelled';
    phase = 'cancelled';
    errMsg = '';
  } else if (k === 'error') {
    status = 'error';
    phase = 'error';
  }

  if (!hasBytesDone && pct === 100 && bytesTotal > 0) {
    bytesDone = bytesTotal;
  }

  _activeUpdateJob = {
    ...prev,
    job_id: String(reqId || prev.job_id || _activeApkReqId || 'apk_upd'),
    is_apk: true,
    version: String(payload.version || prev.version || _activeUpdateMeta?.latest_version || ''),
    status,
    phase,
    pct,
    bytes_done: bytesDone,
    bytes_total: bytesTotal,
    speed_bps: status === 'downloading' ? speedBps : 0,
    eta_sec: status === 'downloading' ? etaSec : null,
    mirror_label: mirrorLabel,
    apk_file: apkFile,
    sha256: sha,
    error_code: String(payload.error_code || '').trim(),
    error_message: errMsg,
  };
  _notifyUpdateStageListeners();
}

if (typeof window !== 'undefined') {
  window.__kwOnNativeApkUpdate = _handleNativeApkUpdateEvent;
}

export function startAndroidApkUpdate(info) {
  if (!isNativeAndroidApkUpdaterAvailable()) {
    throw new Error('android_apk_updater_unavailable');
  }
  const apkUrl = safeHttpUrl(info?.android_download_url || info?.download_url);
  if (!apkUrl) {
    throw new Error('missing_android_apk_url');
  }
  const ver = String(info?.latest_version || info?.version || 'next').trim().replace(/^v/i, '');
  const sha = _extractSha256Digest(info?.android_sha256 || info?.sha256 || '');
  const fileName = String(info?.apk_name || `knowweave-${ver}.apk`).trim();
  const reqId = `apk_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
  _activeApkReqId = reqId;
  _activeUpdateMeta = { ...info };
  _activeUpdateJob = {
    job_id: reqId,
    is_apk: true,
    version: ver,
    status: 'queued',
    phase: 'queued',
    pct: 0,
    bytes_done: 0,
    bytes_total: Math.max(0, Number(info?.android_size_bytes || info?.size_bytes || 0) || 0),
    speed_bps: 0,
    eta_sec: null,
    mirror_label: 'GitHub Releases',
    apk_file: fileName,
    sha256: sha,
    error_code: '',
    error_message: '',
  };
  _notifyUpdateStageListeners();
  window.KnowWeaveNative.downloadAndInstallApk(reqId, apkUrl, fileName, sha);
  return _activeUpdateJob;
}

export function cancelAndroidApkUpdate(reqId = '') {
  const id = String(reqId || _activeApkReqId || _activeUpdateJob?.job_id || '').trim();
  if (typeof window !== 'undefined') {
    try {
      if (typeof window.KnowWeaveNative?.cancelApkDownload === 'function') {
        window.KnowWeaveNative.cancelApkDownload(id);
      } else if (typeof window.KnowWeaveNative?.cancelDownloadApk === 'function') {
        window.KnowWeaveNative.cancelDownloadApk(id);
      }
    } catch {
      // ignore bridge cancel failure
    }
  }
  if (_activeUpdateJob && _activeUpdateJob.is_apk) {
    _activeUpdateJob = {
      ..._activeUpdateJob,
      status: 'cancelled',
      phase: 'cancelled',
      speed_bps: 0,
      eta_sec: null,
      error_message: '',
    };
    _notifyUpdateStageListeners();
  }
  return _activeUpdateJob;
}

export function installStagedAndroidApk(fileName = '') {
  const target = String(fileName || _activeUpdateJob?.apk_file || '').trim();
  if (typeof window === 'undefined' || !window.KnowWeaveNative) return false;
  try {
    if (typeof window.KnowWeaveNative.installStagedApk === 'function') {
      const res = window.KnowWeaveNative.installStagedApk(target);
      return res !== false;
    }
    if (typeof window.KnowWeaveNative.installApk === 'function') {
      const res = window.KnowWeaveNative.installApk(target);
      return res !== false;
    }
  } catch {
    return false;
  }
  return false;
}

export function openAndroidInstallSettings() {
  if (typeof window === 'undefined' || !window.KnowWeaveNative) return false;
  try {
    if (typeof window.KnowWeaveNative.openInstallPermissionSettings === 'function') {
      window.KnowWeaveNative.openInstallPermissionSettings();
      return true;
    }
    if (typeof window.KnowWeaveNative.openInstallSettings === 'function') {
      window.KnowWeaveNative.openInstallSettings();
      return true;
    }
  } catch {
    return false;
  }
  return false;
}

/** 启动延后 3s + 12h 冷却静默检查更新（桌面与手机独立端均支持；开发态与纯断网模式自动跳过，零打扰）。 */
export function scheduleStartupUpdateCheck() {
  if (_startupScheduled || typeof window === 'undefined') return;
  _startupScheduled = true;

  window.setTimeout(async () => {
    if (_isLocalAirgappedOffline()) return;
    const prefs = readUpdaterPrefs();
    const now = Date.now();
    if (prefs.lastStartupCheckAt > 0 && now >= prefs.lastStartupCheckAt && now - prefs.lastStartupCheckAt < STARTUP_CHECK_COOLDOWN_MS) {
      return;
    }
    writeUpdaterPrefs({ lastStartupCheckAt: now });
    try {
      await checkForUpdates({ channel: prefs.previewChannel ? 'preview' : 'stable', force: false });
    } catch {
      // Quiet startup check never nags on transient offline errors.
    }
  }, STARTUP_CHECK_DELAY_MS);
}

function renderInlineChangelog(raw) {
  let out = esc(raw);
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/`([^`]+)`/g, '<code class="kw-cl-code">$1</code>');
  return out;
}

/** 轻量 Keep-a-Changelog Markdown 渲染（支持 ### 小节、一级/二级列表、**加粗** 与 `行内代码`）。 */
export function renderChangelogNotesHTML(rawNotes) {
  const text = String(rawNotes || '').replace(/\r\n/g, '\n').trim();
  if (!text) return '';
  const lines = text.split('\n');
  const html = [];
  let inList = false;

  const closeList = () => {
    if (inList) {
      html.push('</ul>');
      inList = false;
    }
  };

  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    const trimmed = line.trim();
    if (!trimmed) {
      closeList();
      continue;
    }
    const h3 = trimmed.match(/^###\s+(.+)$/);
    if (h3) {
      closeList();
      html.push(`<div class="kw-cl-h3">${renderInlineChangelog(h3[1])}</div>`);
      continue;
    }
    const subBullet = line.match(/^\s{2,}[-*]\s+(.+)$/);
    if (subBullet) {
      if (!inList) {
        html.push('<ul class="kw-cl-list">');
        inList = true;
      }
      html.push(`<li class="is-sub">${renderInlineChangelog(subBullet[1])}</li>`);
      continue;
    }
    const bullet = trimmed.match(/^[-*]\s+(.+)$/);
    if (bullet) {
      if (!inList) {
        html.push('<ul class="kw-cl-list">');
        inList = true;
      }
      html.push(`<li>${renderInlineChangelog(bullet[1])}</li>`);
      continue;
    }
    closeList();
    html.push(`<p class="kw-cl-p">${renderInlineChangelog(trimmed)}</p>`);
  }
  closeList();
  return html.join('');
}

export function buildDiagnosticSummaryText({ about, diagStatus } = {}) {
  const root = typeof document !== 'undefined' ? document.documentElement : null;
  const lines = [
    `KnowWeave Version: v${getCurrentAppVersion(about)}${about?.is_dev ? ' (dev)' : ''}`,
    `Platform: ${about?.platform || (typeof navigator !== 'undefined' ? navigator.platform : 'unknown')}`,
    `Python: ${about?.python_version || '-'} (${about?.python_mode || 'unknown'})`,
    `UI: lang=${getUiLang()} theme=${root?.dataset?.theme || '-'} skin=${root?.dataset?.skin || '-'} motion=${root?.dataset?.motion ?? '-'}`,
    `Viewport: ${typeof window !== 'undefined' ? `${window.innerWidth}x${window.innerHeight}` : '-'}`,
    `SQLite: schema=v${diagStatus?.sqlite_user_version ?? '-'} integrity=${diagStatus?.sqlite_quick_check || 'ok'}`,
    `SafeMode: ${diagStatus?.safe_mode?.active ? 'active' : 'off'}`,
  ];
  return lines.join('\n');
}

export function resolveSafeReleaseHref(info, about) {
  const cand = info?.release_url || about?.release_url || 'https://github.com/Manuscript-chen/KnowWeave/releases';
  return safeHttpUrl(cand) || 'https://github.com/Manuscript-chen/KnowWeave/releases';
}

export function formatRuntimeModeBadge(mode) {
  const map = {
    bundled: translateUiString('内置独立 Python'),
    venv: translateUiString('本地虚拟环境'),
    dev: translateUiString('源码开发态'),
    system: translateUiString('系统 Python'),
  };
  return map[mode] || translateUiString('本机运行');
}
