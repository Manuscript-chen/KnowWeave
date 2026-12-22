/* 知络 KnowWeave · 启动守卫、两连崩自动安全自愈模式、持久化存储申请与脱敏故障包导出
 *
 * 设计不变量（ADR-0008 / Ticket 25）：
 * 1. 启动前立即置位「未就绪握手」标记；仅当主入口完成交互就绪并调用 markBootReady() 时才清除；
 *    未完成就绪即中断/闪退不清除标记，连续 2 次未就绪启动后第 3 次自动进入安全修复模式；
 * 2. 安全修复模式强制静置高阶 WebGL 着色器（motion=0，零 rAF 循环）并临时停用第三方自定义插件
 *    （前后端联动暂停、绝不删除），100% 保护用户笔记库、SQLite 学习数据与系统密钥零损；
 * 3. 脱敏故障包（Sanitized Crash Bundle）仅在用户自愿手动触发时于本机回环打包导出 .zip，
 *    自动擦除笔记正文、对话正文、API 密钥令牌、系统用户名/路径与局域网私网 IP，全程零静默遥测上报。
 */
import { api, apiUrl, cacheGet, getApiBase, isMobileUnconfigured, isNativeMobileShell, listTrustedLanPeers } from './api.js?v=84';
import { nativeStorageGet, nativeStorageSet, setActiveDirectModelId } from './mobile_direct_llm.js?v=84';
import { esc, toast, openModal } from './ui.js?v=84';

const WEB_BOOT_GUARD_KEY = 'kw_web_boot_guard_v1';
const PERSIST_BANNER_DISMISSED_KEY = 'kw_persist_banner_dismissed_v1';
const CUSTOM_MODULES_PAUSED_KEY = 'kw_custom_modules_paused_v1';
const UI_LAYOUT_CACHE_KEYS = [
  'kw_corner_dial_v3',
  'kw_corner_dial_v9',
  'kw_code_sheet_h_v1',
  'kw_insp_custom_w_v1',
  'kw_dsh_runner_mode_v1',
];
const SAFE_APPEARANCE_DEFAULTS = {
  theme: 'light',
  ui_skin: 'atelier',
  palette: 'amber',
  custom_accent: '',
  font_body: 'sans',
  font_size: 15,
  math_scale: 1.04,
  density: 'comfortable',
  motion: 0,
  mobile_motion: 0,
  canvas_motif: 'inversion_grid',
};
const VALID_LANGS = new Set(['zh-CN', 'en', 'ja']);

function _isMobileViewport() {
  return isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
}

function _isEn() {
  return (document.documentElement?.lang || '').toLowerCase().startsWith('en');
}

function _readLocalDisplayName() {
  try {
    const raw = nativeStorageGet('kw_local_prefs_v1');
    if (!raw) return '';
    const parsed = JSON.parse(raw);
    const name = String(parsed?.profile?.display_name || '').trim();
    return name.length >= 2 ? name : '';
  } catch {
    return '';
  }
}

function _escapeRegex(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function _syncToastClearance(liftForDesktopBanner) {
  const toastRoot = document.getElementById('toastRoot');
  if (!toastRoot) return;
  toastRoot.style.bottom = liftForDesktopBanner ? '100px' : '';
}

const _runtimeLogBuffer = [];
let _bootState = {
  safeMode: false,
  consecutiveFailures: 0,
  rendererRecoveries: 0,
  bootPending: false,
  bootReady: false,
  stableCleared: false,
  storagePersisted: null,
  thirdPartyPluginsPaused: false,
  enteredReason: '',
};
let _listenersBound = false;

export function recordRuntimeEvent(level, message) {
  const safeMsg = sanitizeDiagnosticText(String(message || ''));
  _runtimeLogBuffer.push({
    ts: new Date().toISOString(),
    level: String(level || 'info'),
    msg: safeMsg.slice(0, 240),
  });
  if (_runtimeLogBuffer.length > 80) _runtimeLogBuffer.shift();
}

export function sanitizeDiagnosticText(input, { extraNames = [] } = {}) {
  let s = String(input || '');
  if (!s) return '';
  // 1) 剥离各类 API Key、设备令牌、智谱 id.secret、JWT、Authorization 与 URI 凭据
  s = s.replace(/\bsk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{8,}\b/gi, '[REDACTED_KEY]');
  s = s.replace(/\bAIza[0-9A-Za-z_-]{16,}\b/g, '[REDACTED_KEY]');
  s = s.replace(/\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})\b/g, '[REDACTED_KEY]');
  s = s.replace(/\bkw(?:dev|syn|tok|pair)_[A-Za-z0-9._-]{6,}\b/gi, '[REDACTED_KEY]');
  s = s.replace(/\b(?:hf_[A-Za-z0-9]{16,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})\b/g, '[REDACTED_KEY]');
  s = s.replace(/\b[0-9a-f]{20,40}\.[A-Za-z0-9_-]{12,40}\b/gi, '[REDACTED_KEY]');
  s = s.replace(/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, '[REDACTED_TOKEN]');
  s = s.replace(/\b(?:Bearer|Token|Basic)\s+[A-Za-z0-9._~+/=-]{6,}/gi, '[REDACTED_AUTH]');
  s = s.replace(/\b((?:https?|wss?|ftp|sftp):\/\/)[^/\s:@"'<>]+:[^/\s@"'<>]+@/gi, '$1[REDACTED_AUTH]@');
  s = s.replace(
    /(["']?(?:api[_-]?key|secret|password|passphrase|access[_-]?token|refresh[_-]?token|device[_-]?token|token|authorization)["']?\s*[:=]\s*["']?)([^"',\s}\]]+)/gi,
    '$1[REDACTED]'
  );
  // 收集本机昵称/用户名（优先替换含空格名称，避免切碎含空格的本机路径）
  const names = [];
  const localName = _readLocalDisplayName();
  if (localName) names.push(localName);
  for (const n of extraNames || []) {
    const trimmed = String(n || '').trim();
    if (trimmed.length >= 2 && !names.includes(trimmed)) names.push(trimmed);
  }
  names.sort((a, b) => b.length - a.length);
  let hasSpacedSentinel = false;
  for (const nm of names) {
    if (nm.includes(' ')) {
      const next = s.replace(new RegExp(`(?<![A-Za-z0-9_])${_escapeRegex(nm)}(?![A-Za-z0-9_])`, 'gi'), '__KW_OS_USER__');
      if (next !== s) {
        hasSpacedSentinel = true;
        s = next;
      }
    }
  }
  // 2) 剥离 file://、Windows / UNC / Unix 本机绝对路径（含带空格的用户名/文件夹路径）
  s = s.replace(/\bfile:\/\/[^\s"'<>|,;)}\]]+(?:(?: +[^\s"'<>|,;)}\]\\/:]+){1,3}\/[^\s"'<>|,;)}\]]*)*/gi, '[LOCAL_PATH]');
  s = s.replace(/[A-Za-z]:\\[^\s"'<>|,;)}\]]+(?:(?: +[^\s"'<>|,;)}\]\\/:]+){1,3}\\[^\s"'<>|,;)}\]]*)*/g, '[LOCAL_PATH]');
  s = s.replace(
    /[A-Za-z]:\/(?:Users|Documents|ProgramData|AppData|Windows|Temp|tmp|home|var|data)[^\s"'<>|,;)}\]]*(?:(?: +[^\s"'<>|,;)}\]\\/:]+){1,3}\/[^\s"'<>|,;)}\]]*)*/gi,
    '[LOCAL_PATH]'
  );
  s = s.replace(/\\\\[A-Za-z0-9._-]+\\[^\s"'<>|,;)}\]]+(?:(?: +[^\s"'<>|,;)}\]\\/:]+){1,3}\\[^\s"'<>|,;)}\]]*)*/g, '[LOCAL_PATH]');
  s = s.replace(
    /\/(?:Users|home|var|data|storage|sdcard|Android|private\/var|mnt\/[a-zA-Z])\/[^\s"'<>|,;)}\]]+(?:(?: +[^\s"'<>|,;)}\]\\/:]+){1,3}\/[^\s"'<>|,;)}\]]*)*/g,
    '[LOCAL_PATH]'
  );
  if (hasSpacedSentinel) {
    s = s.replace(/__KW_OS_USER__/g, '[OS_USER]');
  }
  // 3) 剥离全部局域网私网、CGNAT、链路本地与回环 IPv4（含端口）
  s = s.replace(
    /\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}|169\.254\.\d{1,3}\.\d{1,3}|127\.\d{1,3}\.\d{1,3}\.\d{1,3})(?::\d{1,5})?\b/g,
    '[REDACTED_LAN]'
  );
  // 4) 剥离完整 UUID（仅保留前 6 位短码）
  s = s.replace(/\b([0-9a-f]{6})[0-9a-f]{2}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, '$1…');
  // 5) 剥离独立出现的本地昵称/用户名（标识符边界避免误伤 JSON 键名）
  for (const nm of names) {
    s = s.replace(new RegExp(`(?<![A-Za-z0-9_])${_escapeRegex(nm)}(?![A-Za-z0-9_])`, 'gi'), '[OS_USER]');
  }
  return s;
}

export async function retryLocalOp(fn, maxRetries = 2, delayMs = 90) {
  let lastErr = null;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      return await fn(attempt);
    } catch (err) {
      lastErr = err;
      if (attempt < maxRetries) {
        await new Promise((r) => setTimeout(r, delayMs * (attempt + 1)));
      }
    }
  }
  throw lastErr;
}

export function safeParseStoredJson(key, fallback = null) {
  const raw = nativeStorageGet(key);
  if (!raw) return fallback;
  try {
    return JSON.parse(raw);
  } catch {
    backupAndResetCorruptConfig(key, raw);
    recordRuntimeEvent('warn', `检测到损坏配置并已自动备份重建: ${key}`);
    return fallback;
  }
}

export function backupAndResetCorruptConfig(key, rawOverride = null) {
  try {
    if (window.KnowWeaveNative?.backupAndResetCorruptConfig) {
      window.KnowWeaveNative.backupAndResetCorruptConfig(key);
    }
  } catch {}
  try {
    const raw = rawOverride !== null ? rawOverride : localStorage.getItem(key);
    if (raw) {
      localStorage.setItem(`kw_corrupt_backup:${key}:${Date.now()}`, String(raw).slice(0, 12000));
    }
    localStorage.removeItem(key);
  } catch {}
}

function _readWebGuardRecord() {
  try {
    const parsed = JSON.parse(localStorage.getItem(WEB_BOOT_GUARD_KEY) || '{}');
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function _writeWebGuardRecord(patch) {
  try {
    const prev = _readWebGuardRecord();
    localStorage.setItem(WEB_BOOT_GUARD_KEY, JSON.stringify({ ...prev, ...patch, ts: Date.now() }));
  } catch {}
}

function _applySafeModeDomFlags(active) {
  const root = document.documentElement;
  if (active) {
    root.dataset.safeMode = '1';
    root.dataset.motion = '0';
    root.dataset.pluginsPaused = '1';
    nativeStorageSet(CUSTOM_MODULES_PAUSED_KEY, '1');
    _bootState.thirdPartyPluginsPaused = true;
  } else {
    delete root.dataset.safeMode;
    delete root.dataset.pluginsPaused;
    _bootState.thirdPartyPluginsPaused = nativeStorageGet(CUSTOM_MODULES_PAUSED_KEY) === '1';
  }
}

export async function syncSafeModeToBackend(enabled, { consecutiveFailures, reason = '', restorePlugins = true } = {}) {
  if (isMobileUnconfigured()) return null;
  try {
    return await api.post('/api/system/safe-mode', {
      enabled: Boolean(enabled),
      consecutive_failures:
        typeof consecutiveFailures === 'number' ? consecutiveFailures : Number(_bootState.consecutiveFailures || 0),
      reason: String(reason || _bootState.enteredReason || ''),
      restore_plugins: Boolean(restorePlugins),
    });
  } catch {
    return null;
  }
}

export function initBootGuard() {
  const qs = new URLSearchParams(window.location.search);
  const forcedSafe = qs.get('safe') === '1' || qs.get('repair') === '1';

  _bootState.bootReady = false;
  _bootState.bootPending = true;
  _bootState.stableCleared = false;

  // 1) 优先读取 Android 原生启动守卫状态
  if (window.KnowWeaveNative?.getBootDiagnostics) {
    try {
      const diag = JSON.parse(window.KnowWeaveNative.getBootDiagnostics() || '{}');
      _bootState.safeMode = Boolean(diag.safeMode || forcedSafe);
      _bootState.consecutiveFailures = Number(diag.consecutiveFailures || 0);
      _bootState.rendererRecoveries = Number(diag.rendererRecoveries || 0);
      _bootState.enteredReason = forcedSafe
        ? 'url_forced_safe_mode'
        : _bootState.safeMode
          ? 'native_consecutive_failures'
          : '';
    } catch {}
  } else {
    // 2) Web / 桌面端：启动前记录未就绪握手标记，连续 2 次未完成就绪即在第 3 次切入安全修复模式
    const prev = _readWebGuardRecord();
    let failures = Number(prev.consecutiveFailures || 0);
    let safeMode = Boolean(prev.safeMode || forcedSafe);
    let reason = String(prev.enteredReason || '');
    if (prev.bootPending === true) {
      failures += 1;
      if (failures >= 2) {
        safeMode = true;
        reason = reason || 'two_consecutive_unready_boots';
      }
    }
    if (forcedSafe) {
      safeMode = true;
      reason = 'url_forced_safe_mode';
    }
    _bootState.safeMode = safeMode;
    _bootState.consecutiveFailures = failures;
    _bootState.enteredReason = reason;
    _writeWebGuardRecord({
      bootPending: true,
      consecutiveFailures: failures,
      safeMode,
      enteredReason: reason,
    });
  }

  if (forcedSafe) {
    _applySafeModeDomFlags(true);
    try {
      window.KnowWeaveNative?.setSafeMode?.(true);
    } catch {}
  } else {
    _applySafeModeDomFlags(_bootState.safeMode);
  }

  if (!_listenersBound) {
    _listenersBound = true;
    // bootPending 仅在 markBootReady() 完成就绪握手后清除；不在 pagehide/beforeunload 覆盖，
    // 防止启动中途中断被误判为正常退出，亦避免覆盖跨标签/诊断写入的启动守卫状态。
    window.addEventListener('error', (ev) => {
      recordRuntimeEvent('error', ev?.message || 'runtime_error');
    });
    window.addEventListener('unhandledrejection', (ev) => {
      recordRuntimeEvent('error', ev?.reason?.message || String(ev?.reason || 'promise_rejection'));
    });
  }

  if (_bootState.safeMode) {
    recordRuntimeEvent('warn', `已自动进入安全修复模式（连续未就绪启动: ${_bootState.consecutiveFailures}）`);
  }

  return getBootGuardState();
}

export function markBootReady() {
  _bootState.bootReady = true;
  _bootState.bootPending = false;
  try {
    window.KnowWeaveNative?.markBootReady?.();
  } catch {}
  if (_bootState.safeMode) {
    // 安全模式下保留 safeMode 与计数，直到用户显式点击自愈或退出
    _writeWebGuardRecord({
      bootPending: false,
      safeMode: true,
      consecutiveFailures: _bootState.consecutiveFailures,
      enteredReason: _bootState.enteredReason,
    });
  } else {
    _bootState.consecutiveFailures = 0;
    _bootState.enteredReason = '';
    _writeWebGuardRecord({
      bootPending: false,
      safeMode: false,
      consecutiveFailures: 0,
      enteredReason: '',
    });
  }
  return getBootGuardState();
}

export function recordBootFailure(err) {
  _bootState.bootReady = false;
  _bootState.bootPending = true;
  const msg = err?.message || String(err || 'boot_failure');
  recordRuntimeEvent('error', `boot_failed: ${msg}`);
  _writeWebGuardRecord({
    bootPending: true,
    consecutiveFailures: _bootState.consecutiveFailures,
    safeMode: _bootState.safeMode,
  });
}

export function scheduleBootStabilityClear(delayMs = 4000) {
  setTimeout(() => {
    if (!_bootState.bootReady) return;
    _bootState.stableCleared = true;
    try {
      window.KnowWeaveNative?.markBootReady?.();
    } catch {}
    if (!_bootState.safeMode) {
      _bootState.consecutiveFailures = 0;
      _writeWebGuardRecord({ bootPending: false, consecutiveFailures: 0, safeMode: false });
    }
  }, delayMs);
}

export function isSafeModeActive() {
  return Boolean(_bootState.safeMode);
}

export function getBootGuardState() {
  return { ..._bootState };
}

export function setSafeMode(enabled, { syncBackend = false, restorePlugins = true, reason = '' } = {}) {
  const on = Boolean(enabled);
  _bootState.safeMode = on;
  if (!on) {
    _bootState.consecutiveFailures = 0;
    _bootState.enteredReason = '';
    _bootState.bootPending = false;
  } else if (reason) {
    _bootState.enteredReason = reason;
  }
  _applySafeModeDomFlags(on);
  try {
    window.KnowWeaveNative?.setSafeMode?.(on);
  } catch {}
  _writeWebGuardRecord({
    safeMode: on,
    bootPending: false,
    consecutiveFailures: on ? _bootState.consecutiveFailures : 0,
    enteredReason: on ? _bootState.enteredReason : '',
  });
  if (syncBackend) {
    return syncSafeModeToBackend(on, {
      consecutiveFailures: _bootState.consecutiveFailures,
      reason: _bootState.enteredReason,
      restorePlugins,
    });
  }
  return Promise.resolve(null);
}

export function resetUiLayoutCachesOnly() {
  try {
    window.KnowWeaveNative?.resetUiLayoutCache?.();
  } catch {}
  for (const k of UI_LAYOUT_CACHE_KEYS) {
    try {
      localStorage.removeItem(k);
    } catch {}
  }
  recordRuntimeEvent('info', '已清理界面布局缓存（学习数据完整保留）');
}

export function disableRecentModelAndCustomModules() {
  setActiveDirectModelId('');
  nativeStorageSet(CUSTOM_MODULES_PAUSED_KEY, '1');
  _bootState.thirdPartyPluginsPaused = true;
  document.documentElement.dataset.pluginsPaused = '1';
  recordRuntimeEvent('info', '已暂停最近默认模型与第三方自定义扩展');
}

export async function oneClickSelfHeal(app) {
  // 1) 备份现有本地外观偏好并恢复安全默认外观与静置动效（绝不动个人资料、笔记、题库、对话与密钥）
  let preservedPrefs = {};
  try {
    const raw = nativeStorageGet('kw_local_prefs_v1');
    if (raw) {
      localStorage.setItem(`kw_corrupt_backup:kw_local_prefs_v1:${Date.now()}`, String(raw).slice(0, 12000));
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') preservedPrefs = parsed;
    }
  } catch {}

  const preservedLang = VALID_LANGS.has(preservedPrefs?.appearance?.language)
    ? preservedPrefs.appearance.language
    : 'zh-CN';
  // 全量替换为干净外观默认集，彻底清掉异常 font_size / math_scale / density 等配置，防止后端 422
  const healedPrefs = {
    ...preservedPrefs,
    appearance: {
      ...SAFE_APPEARANCE_DEFAULTS,
      language: preservedLang,
    },
    appearance_updated_at: Date.now(),
  };
  nativeStorageSet('kw_local_prefs_v1', JSON.stringify(healedPrefs));
  resetUiLayoutCachesOnly();

  // 2) 通知后端退出安全模式但保持异常第三方插件处于暂停态（绝不删除插件或任何用户数据），并同步安全外观
  if (!isMobileUnconfigured()) {
    await Promise.allSettled([
      api.put('/api/system/preferences', {
        appearance: healedPrefs.appearance,
        appearance_updated_at: healedPrefs.appearance_updated_at,
      }),
      syncSafeModeToBackend(false, { restorePlugins: false }),
    ]);
  }

  nativeStorageSet(CUSTOM_MODULES_PAUSED_KEY, '');
  _syncToastClearance(false);
  setSafeMode(false);
  recordRuntimeEvent('info', '已完成一键安全自愈（外观与动效已复位，笔记、数据库与密钥完整保留）');
  toast(
    _isEn()
      ? 'Safe self-heal complete. Reloading in normal mode (notes, database & keys intact).'
      : '已完成安全自愈，正在以正常模式重新打开（学习数据与密钥完好无损）',
    '✓'
  );
  location.reload();
}

export async function exitSafeMode({ restorePlugins = true } = {}) {
  await syncSafeModeToBackend(false, { restorePlugins });
  nativeStorageSet(CUSTOM_MODULES_PAUSED_KEY, '');
  _syncToastClearance(false);
  setSafeMode(false);
  toast(_isEn() ? 'Exited Safe Recovery Mode. Reloading normally.' : '已退出安全修复模式，正在恢复正常启动', '✓');
  location.reload();
}

export function buildSanitizedDiagnosticsBundle(app = null) {
  // 严格白名单采集：绝不导出 profile.display_name / bio、web_search 内网地址或 kw_local_learn_rules_v1
  let safeAppearance = null;
  try {
    const rawPrefs = nativeStorageGet('kw_local_prefs_v1');
    const parsedPrefs = rawPrefs ? JSON.parse(rawPrefs) : null;
    const ap = parsedPrefs?.appearance;
    if (ap && typeof ap === 'object') {
      safeAppearance = {
        theme: sanitizeDiagnosticText(String(ap.theme || '')) || 'light',
        ui_skin: sanitizeDiagnosticText(String(ap.ui_skin || '')) || 'atelier',
        palette: sanitizeDiagnosticText(String(ap.palette || '')) || 'amber',
        motion: typeof ap.motion === 'number' ? ap.motion : null,
        mobile_motion: typeof ap.mobile_motion === 'number' ? ap.mobile_motion : null,
        canvas_motif: sanitizeDiagnosticText(String(ap.canvas_motif || '')) || 'inversion_grid',
        language: VALID_LANGS.has(ap.language) ? ap.language : 'zh-CN',
      };
    }
  } catch {}
  const webGuard = _readWebGuardRecord();
  const configSummary = {
    appearance: safeAppearance,
    boot_guard_stored: {
      safeMode: Boolean(webGuard.safeMode),
      consecutiveFailures: Number(webGuard.consecutiveFailures || 0),
      bootPending: Boolean(webGuard.bootPending),
    },
  };
  const shaderState =
    app?.shader?.getDebugState?.() ||
    window.KWApp?.shader?.getDebugState?.() ||
    null;

  const payload = {
    app: 'KnowWeave',
    generated_at: new Date().toISOString(),
    telemetry_policy: 'zero_background_telemetry_manual_local_export_only',
    privacy_notice:
      '本故障包仅在本地手动导出、绝不自动上传；已自动剥离笔记正文、对话正文、API 密钥令牌、本机用户名与路径、局域网私网 IP。',
    isNativeMobile: isNativeMobileShell(),
    viewport: `${window.innerWidth || 0}x${window.innerHeight || 0}`,
    dpr: window.devicePixelRatio || 1,
    theme: document.documentElement.dataset.theme || 'light',
    skin: document.documentElement.dataset.skin || 'atelier',
    palette: document.documentElement.dataset.palette || 'amber',
    language: document.documentElement.lang || 'zh-CN',
    bootGuard: getBootGuardState(),
    shaderState,
    config_summary: configSummary,
    recent_events: _runtimeLogBuffer.slice(-40).map((ev) => ({
      ts: sanitizeDiagnosticText(ev.ts),
      level: sanitizeDiagnosticText(ev.level),
      msg: sanitizeDiagnosticText(ev.msg),
    })),
  };
  return JSON.parse(sanitizeDiagnosticText(JSON.stringify(payload)));
}

function _triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    a.remove();
    URL.revokeObjectURL(url);
  }, 2000);
}

export async function exportSanitizedCrashBundle(app = null) {
  const clientDiag = buildSanitizedDiagnosticsBundle(app);
  // 优先调用本机回环后端生成标准脱敏 .zip 故障包（零外联、零静默上传）
  if (!isMobileUnconfigured()) {
    try {
      const resp = await fetch(apiUrl('/api/system/diagnostics/crash-bundle'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_diagnostics: clientDiag }),
      });
      if (resp.ok) {
        const blob = await resp.blob();
        const cd = resp.headers.get('content-disposition') || '';
        const m = cd.match(/filename="?([^";]+)"?/i);
        const filename = m ? m[1] : `knowweave-crash-bundle-${new Date().toISOString().slice(0, 10)}.zip`;
        _triggerBlobDownload(blob, filename);
        toast(
          _isEn()
            ? 'Exported local Sanitized Crash Bundle (.zip) — zero notes, chats, keys, paths, or LAN IPs.'
            : '已导出本地脱敏故障包 (.zip)（不含笔记、对话、密钥、本机路径与内网地址）',
          '✓',
          3400
        );
        return { ok: true, format: 'zip', filename };
      }
    } catch (err) {
      recordRuntimeEvent('warn', `crash_bundle_zip_fallback: ${err?.message || err}`);
    }
  }
  // 离线纯手机壳无后端时的本地兜底导出
  const text = JSON.stringify(clientDiag, null, 2);
  const blob = new Blob([text], { type: 'application/json;charset=utf-8' });
  const filename = `knowweave-crash-bundle-${new Date().toISOString().slice(0, 10)}.json`;
  _triggerBlobDownload(blob, filename);
  toast(
    _isEn()
      ? 'Exported local sanitized diagnostics (.json) — zero secrets, paths, or LAN IPs.'
      : '已导出本地脱敏诊断日志（不含任何密钥、路径与局域网地址）',
    '✓',
    3400
  );
  return { ok: true, format: 'json', filename };
}

export function mountSafeModeBanner(app) {
  document.getElementById('kwSafeModeBanner')?.remove();
  if (!_bootState.safeMode) {
    _syncToastClearance(false);
    return;
  }
  const isMob = _isMobileViewport();
  const en = _isEn();
  const bar = document.createElement('div');
  bar.id = 'kwSafeModeBanner';
  bar.className = 'kw-guard-banner is-safe-mode';
  bar.setAttribute('role', 'region');
  bar.setAttribute('aria-label', en ? 'Safe Recovery Mode notice' : '安全修复模式通知');
  // 底部安全停靠：手机端保留 >= 96px 底距与 10px 侧距（DESIGN.md），桌面端上抬 #toastRoot 防止遮挡按钮
  const applyDockLayout = () => {
    const mobNow = _isMobileViewport();
    bar.style.top = 'auto';
    if (mobNow) {
      bar.style.bottom = 'calc(96px + env(safe-area-inset-bottom, 0px))';
      bar.style.left = '10px';
      bar.style.right = '10px';
      bar.style.width = 'auto';
      bar.style.transform = 'none';
      _syncToastClearance(false);
    } else {
      bar.style.bottom = '14px';
      bar.style.left = '50%';
      bar.style.right = 'auto';
      bar.style.width = 'min(740px, calc(100vw - 32px))';
      bar.style.transform = 'translateX(-50%)';
      _syncToastClearance(true);
    }
  };
  applyDockLayout();
  const titleTxt = en ? 'Safe Recovery Mode active' : '已自动进入安全修复模式';
  const descTxt = en
    ? isMob
      ? 'Background shaders silenced & third-party plugins paused; notes, DB & keys intact.'
      : 'Repeated unready boots detected. Shaders silenced & third-party plugins paused; notes, database & keys are 100% intact.'
    : isMob
      ? '已静置动效并暂停第三方插件；笔记、数据库与密钥完好无损。'
      : '检测到连续启动未完成就绪握手，已静置背景动效并暂停第三方插件；笔记仓库、数据库与密钥 100% 完好无损。';
  bar.innerHTML = `
    <div class="kw-gb-main">
      <b>${titleTxt}</b>
      <span>${descTxt}</span>
    </div>
    <div class="kw-gb-acts">
      <button type="button" class="btn sm primary" id="btnGbOneClickHeal">${en ? (isMob ? 'Self-Heal' : 'One-Click Self-Heal') : isMob ? '一键自愈' : '一键安全自愈'}</button>
      <button type="button" class="btn sm" id="btnGbRepairPanel">${en ? (isMob ? 'Diagnostics' : 'Repair & Diagnostics') : isMob ? '诊断工具' : '修复与诊断'}</button>
      <button type="button" class="btn sm" id="btnGbExitSafe">${en ? 'Exit Safe Mode' : '退出安全模式'}</button>
    </div>
  `;
  document.body.prepend(bar);
  const onResizeDock = () => {
    if (!bar.isConnected) {
      _syncToastClearance(false);
      window.removeEventListener('resize', onResizeDock);
      return;
    }
    applyDockLayout();
  };
  window.addEventListener('resize', onResizeDock, { passive: true });
  bar.querySelector('#btnGbOneClickHeal')?.addEventListener('click', () => {
    oneClickSelfHeal(app);
  });
  bar.querySelector('#btnGbRepairPanel')?.addEventListener('click', () => openRepairModeModal(app));
  bar.querySelector('#btnGbExitSafe')?.addEventListener('click', () => {
    exitSafeMode({ restorePlugins: true });
  });
}

export function openRepairModeModal(app) {
  const st = getBootGuardState();
  const isMob = _isMobileViewport();
  const en = _isEn();
  const persistTxt = en
    ? st.storagePersisted === true
      ? 'Enabled'
      : st.storagePersisted === false
        ? 'Not enabled (back up regularly)'
        : 'Checking'
    : st.storagePersisted === true
      ? '已开启'
      : st.storagePersisted === false
        ? '未开启（记得常备份）'
        : '检测中';
  openModal({
    title: en
      ? 'Safe Recovery & Sanitized Diagnostics (Your data stays untouched)'
      : isMob
        ? '手机安全修复与诊断（不动你的学习数据）'
        : '安全修复与脱敏诊断（不会动你的学习数据与密钥）',
    width: 520,
    bodyHTML: `
      <div style="display:grid;gap:12px">
        <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
          <div style="font-size:13px;font-weight:600">${
            en
              ? `Status: ${st.safeMode ? 'Safe Recovery Mode (shaders silenced · third-party plugins paused)' : 'Running normally'}`
              : `当前状态：${st.safeMode ? '安全修复模式（背景动效已静置 · 第三方插件已暂停）' : '正常运行中'}`
          }</div>
          <div class="tiny" style="margin-top:4px;line-height:1.55">
            ${
              en
                ? `Unready boots: ${st.consecutiveFailures} · Renderer recoveries: ${st.rendererRecoveries} · Persistent storage: ${persistTxt}`
                : `连续未就绪重启：${st.consecutiveFailures} 次 · ${isMob ? '页面渲染恢复' : '渲染进程恢复'}：${st.rendererRecoveries} 次 · 存储保护：${persistTxt}`
            }
          </div>
          <div class="tiny" style="margin-top:4px;color:var(--ink-2)">
            ${
              en
                ? 'Privacy promise: local manual export only, zero silent telemetry; notes, SQLite DB & keys are never modified.'
                : '隐私承诺：纯本地诊断导出、绝不后台静默上传遥测；笔记仓库、SQLite 数据库与系统密钥全程零改动。'
            }
          </div>
        </div>
        <div class="kw-modal-action-list">
          <button type="button" class="btn primary kw-msb-btn" id="btnRepOneClickHeal">
            <span class="kw-msb-title">${en ? '0. One-Click Safe Self-Heal' : '0. 一键安全自愈'}</span>
            <span class="kw-msb-sub">${
              en
                ? 'Reset appearance & motion, keep faulty plugins paused, zero data or key loss'
                : '复位外观与动效、保持异常插件停用，零损笔记与密钥'
            }</span>
          </button>
          <button type="button" class="btn kw-msb-btn" id="btnRepResetUi">
            <span class="kw-msb-title">${
              en
                ? '1. Reset layout & floating dial positions'
                : isMob
                  ? '1. 恢复底部圆环与页面默认位置'
                  : '1. 恢复默认窗口与浮盘位置'
            }</span>
            <span class="kw-msb-sub">${
              en ? 'Notes & chats stay untouched' : '不动任何笔记和聊天记录'
            }</span>
          </button>
          <button type="button" class="btn kw-msb-btn" id="btnRepDisableRecent">
            <span class="kw-msb-title">${
              en ? '2. Pause recent default model & custom plugins' : '2. 暂停最近默认模型与第三方自定义插件'
            }</span>
            <span class="kw-msb-sub">${
              en ? 'Enter Safe Mode to isolate crashes or freezes' : '切入安全模式排查异常卡顿'
            }</span>
          </button>
          <button type="button" class="btn kw-msb-btn" id="btnRepBackupPrefs">
            <span class="kw-msb-title">${
              en ? '3. Backup & reset local appearance preferences' : '3. 备份并恢复默认界面外观'
            }</span>
            <span class="kw-msb-sub">${
              en ? 'Use when theme or colors render abnormally' : '颜色或主题显示异常时使用'
            }</span>
          </button>
          <button type="button" class="btn kw-msb-btn" id="btnRepExportDiag">
            <span class="kw-msb-title">${
              en ? '4. Export Sanitized Crash Bundle (.zip)' : '4. 手动导出脱敏故障包 (.zip)'
            }</span>
            <span class="kw-msb-sub">${
              en
                ? 'Local only — automatically scrubs notes, chats, keys, paths & LAN IPs'
                : '纯本地导出，自动清除笔记、对话、密钥、路径与内网 IP'
            }</span>
          </button>
          <button type="button" class="btn kw-msb-btn" id="btnRepToggleSafe">
            <span class="kw-msb-title">${
              en
                ? st.safeMode
                  ? '5. Exit Safe Recovery Mode'
                  : '5. Enter Safe Recovery Mode manually'
                : st.safeMode
                  ? '5. 退出安全修复模式'
                  : '5. 手动切入安全修复模式'
            }</span>
            <span class="kw-msb-sub">${
              en
                ? st.safeMode
                  ? 'Resume normal startup & plugins'
                  : 'Silence shaders & custom plugins for diagnosis'
                : st.safeMode
                  ? '恢复正常启动与扩展加载'
                  : '静置动效与第三方插件排查问题'
            }</span>
          </button>
        </div>
      </div>
    `,
    onMount: (mRoot, close) => {
      mRoot.querySelector('#btnRepOneClickHeal')?.addEventListener('click', () => {
        close();
        oneClickSelfHeal(app);
      });
      mRoot.querySelector('#btnRepResetUi')?.addEventListener('click', () => {
        resetUiLayoutCachesOnly();
        toast(
          en
            ? 'Layout positions reset. Learning data untouched.'
            : isMob
              ? '圆环与页面位置已恢复默认，学习数据都在'
              : '窗口与浮盘位置已恢复默认，学习数据没有变动',
          '✓'
        );
      });
      mRoot.querySelector('#btnRepDisableRecent')?.addEventListener('click', async () => {
        disableRecentModelAndCustomModules();
        await setSafeMode(true, { syncBackend: true, reason: 'manual_pause_custom_plugins' });
        mountSafeModeBanner(app);
        toast(
          en
            ? 'Paused recent default model & third-party custom plugins (Safe Mode active).'
            : '已暂停最近使用的默认模型与第三方自定义插件',
          '✓'
        );
      });
      mRoot.querySelector('#btnRepBackupPrefs')?.addEventListener('click', () => {
        backupAndResetCorruptConfig('kw_local_prefs_v1');
        toast(en ? 'Backed up preferences and restored defaults.' : '原配置已备份，界面外观已恢复默认', '✓');
      });
      mRoot.querySelector('#btnRepExportDiag')?.addEventListener('click', () => {
        exportSanitizedCrashBundle(app);
      });
      mRoot.querySelector('#btnRepToggleSafe')?.addEventListener('click', async () => {
        const next = !isSafeModeActive();
        close();
        if (next) {
          await setSafeMode(true, { syncBackend: true, reason: 'manual_safe_mode' });
          location.reload();
        } else {
          await exitSafeMode({ restorePlugins: true });
        }
      });
    },
  });
}

const PERSIST_BANNER_DISMISS_MS = 7 * 24 * 60 * 60 * 1000;

function _isStorageWarnDismissed() {
  try {
    const raw = localStorage.getItem(PERSIST_BANNER_DISMISSED_KEY);
    if (!raw) return false;
    const ts = Number(raw);
    if (Number.isFinite(ts) && ts > 1e11) {
      return Date.now() - ts < PERSIST_BANNER_DISMISS_MS;
    }
  } catch {
    // ignore storage read error
  }
  return false;
}

function _markStorageWarnDismissed() {
  try {
    localStorage.setItem(PERSIST_BANNER_DISMISSED_KEY, String(Date.now()));
  } catch {
    // ignore storage write error
  }
}

function _countLocalArrayKey(key) {
  try {
    const raw = nativeStorageGet(key) || localStorage.getItem(key);
    if (!raw) return 0;
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.length : 0;
  } catch {
    return 0;
  }
}

function _hasBackupWorthyLocalData() {
  try {
    if (!isMobileUnconfigured() || getApiBase() || listTrustedLanPeers().length > 0) {
      return true;
    }
  } catch {
    // ignore peer lookup error
  }
  const cachedSessions = cacheGet('/api/chat/sessions');
  const sessionCount = Array.isArray(cachedSessions) ? cachedSessions.length : 0;
  const total =
    _countLocalArrayKey('kw_local_notes_v1') +
    _countLocalArrayKey('kw_study_drafts_v1') +
    _countLocalArrayKey('kw_local_cards_v1') +
    _countLocalArrayKey('kw_local_goals_v1') +
    sessionCount;
  return total >= 3;
}

export async function requestPersistentStorageAndWarn(app) {
  if (!navigator?.storage?.persist) return;
  try {
    const already = (await navigator.storage.persisted?.()) || false;
    let granted = already;
    if (!already) {
      granted = Boolean(await navigator.storage.persist());
    }
    _bootState.storagePersisted = granted;
    if (!granted && isNativeMobileShell() && !_isStorageWarnDismissed() && _hasBackupWorthyLocalData()) {
      mountStorageWarnBanner(app);
    }
  } catch {
    _bootState.storagePersisted = false;
  }
}

function mountStorageWarnBanner(app) {
  if (document.getElementById('kwStorageWarnBanner')) return;
  const en = _isEn();
  const bar = document.createElement('div');
  bar.id = 'kwStorageWarnBanner';
  bar.className = 'kw-guard-banner is-warn';
  bar.innerHTML = `
    <div class="kw-gb-main">
      <b>${en ? 'Offline Cache Notice' : '离线缓存提醒'}</b>
      <span>${
        en
          ? 'When device storage runs low, the OS may clear local cache. Export a backup or sync regularly.'
          : '空间紧张时系统可能清理本地缓存，建议定期导出备份或同步。'
      }</span>
    </div>
    <div class="kw-gb-acts">
      <button type="button" class="btn sm primary" id="btnSwGoSync">${en ? 'Backup' : '去备份'}</button>
      <button type="button" class="icon-btn" id="btnSwDismiss" aria-label="${en ? 'Dismiss notice' : '关闭提醒'}" style="min-width:32px;min-height:32px;width:32px;height:32px">×</button>
    </div>
  `;
  document.body.prepend(bar);
  bar.querySelector('#btnSwGoSync')?.addEventListener('click', () => {
    _markStorageWarnDismissed();
    bar.remove();
    app?.switchView?.('studio', 'sync', null, { fast: true });
  });
  bar.querySelector('#btnSwDismiss')?.addEventListener('click', () => {
    _markStorageWarnDismissed();
    bar.remove();
  });
}
