/* 知络 KnowWeave · 启动守卫、连崩自动修复模式、持久化存储申请与脱敏诊断包
 *
 * 设计思路（原创实现）：
 * 1. 启动「未就绪」标记 + 4 秒稳定窗口清零；正常退出/切后台清除标记不计失败；连续 2 次异常启动自动进入安全修复模式；
 * 2. 修复模式下停用高开销着色器与自定义扩展/最近模型，仅保留核心功能，绝不删除任何学习数据；
 * 3. 配置 JSON 损坏时先自动备份旧文本再重建干净配置；
 * 4. 首启申请浏览器/WebView 持久化存储 (navigator.storage.persist)，遭拒则展示非阻塞备份提醒横幅；
 * 5. 一键导出严格脱敏的诊断 JSON 包（自动剥离 API Key、Bearer Token、绝对路径、内网 IP、完整会话 UUID）。
 */
import { isNativeMobileShell } from './api.js?v=84';
import { nativeStorageGet, nativeStorageSet, setActiveDirectModelId } from './mobile_direct_llm.js?v=84';
import { esc, toast, openModal } from './ui.js?v=84';

const WEB_BOOT_GUARD_KEY = 'kw_web_boot_guard_v1';
const PERSIST_BANNER_DISMISSED_KEY = 'kw_persist_banner_dismissed_v1';
const UI_LAYOUT_CACHE_KEYS = [
  'kw_corner_dial_v3',
  'kw_code_sheet_h_v1',
  'kw_insp_custom_w_v1',
  'kw_dsh_runner_mode_v1',
];
const _runtimeLogBuffer = [];
let _bootState = {
  safeMode: false,
  consecutiveFailures: 0,
  rendererRecoveries: 0,
  stableCleared: false,
  storagePersisted: null,
};

export function recordRuntimeEvent(level, message) {
  const safeMsg = sanitizeDiagnosticText(String(message || ''));
  _runtimeLogBuffer.push({
    ts: new Date().toISOString(),
    level: String(level || 'info'),
    msg: safeMsg.slice(0, 320),
  });
  if (_runtimeLogBuffer.length > 80) _runtimeLogBuffer.shift();
}

export function sanitizeDiagnosticText(input) {
  let s = String(input || '');
  // 剥离常见 API Key / Bearer Token / 密码键值
  s = s.replace(/\bsk-[A-Za-z0-9_-]{8,}\b/gi, '[REDACTED_KEY]');
  s = s.replace(/\b(?:Bearer|Token|Basic)\s+[A-Za-z0-9._~+/=-]{8,}/gi, 'Bearer [REDACTED]');
  s = s.replace(/(["']?(?:api[_-]?key|secret|password|token|authorization)["']?\s*[:=]\s*["']?)([^"',\s}]+)/gi, '$1[REDACTED]');
  // 剥离 Windows / Unix 本机绝对路径
  s = s.replace(/[A-Za-z]:\\[^\s"'<>]+/g, '[LOCAL_PATH]');
  s = s.replace(/\/(?:Users|home|var|data|storage|sdcard|Android)\/[^\s"'<>]+/g, '[LOCAL_PATH]');
  // 剥离局域网与回环 IPv4（含端口）
  s = s.replace(/\b(?:127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)(?::\d{2,5})?\b/g, '[REDACTED_LAN]');
  // 剥离完整 UUID（仅保留前 6 位短码）
  s = s.replace(/\b([0-9a-f]{6})[0-9a-f]{2}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, '$1…');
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

export function initBootGuard() {
  const qs = new URLSearchParams(window.location.search);
  const forcedSafe = qs.get('safe') === '1' || qs.get('repair') === '1';

  // 1) 优先读取 Android 原生启动守卫状态
  if (window.KnowWeaveNative?.getBootDiagnostics) {
    try {
      const diag = JSON.parse(window.KnowWeaveNative.getBootDiagnostics() || '{}');
      _bootState.safeMode = Boolean(diag.safeMode || forcedSafe);
      _bootState.consecutiveFailures = Number(diag.consecutiveFailures || 0);
      _bootState.rendererRecoveries = Number(diag.rendererRecoveries || 0);
    } catch {}
  } else {
    // 2) Web / 桌面端基于 localStorage 记录启动未就绪标记
    try {
      const prev = JSON.parse(localStorage.getItem(WEB_BOOT_GUARD_KEY) || '{}');
      let failures = Number(prev.consecutiveFailures || 0);
      let safeMode = Boolean(prev.safeMode || forcedSafe);
      if (prev.bootPending) {
        failures += 1;
        if (failures >= 2) safeMode = true;
      }
      _bootState.safeMode = safeMode;
      _bootState.consecutiveFailures = failures;
      localStorage.setItem(
        WEB_BOOT_GUARD_KEY,
        JSON.stringify({ bootPending: true, consecutiveFailures: failures, safeMode, ts: Date.now() })
      );
    } catch {}
  }

  if (forcedSafe) {
    setSafeMode(true);
  }

  // 正常退出或切后台时不计入启动失败
  const markCleanExit = () => {
    try {
      const prev = JSON.parse(localStorage.getItem(WEB_BOOT_GUARD_KEY) || '{}');
      localStorage.setItem(WEB_BOOT_GUARD_KEY, JSON.stringify({ ...prev, bootPending: false }));
    } catch {}
  };
  window.addEventListener('pagehide', markCleanExit);
  window.addEventListener('beforeunload', markCleanExit);
  window.addEventListener('error', (ev) => {
    recordRuntimeEvent('error', ev?.message || 'runtime_error');
  });
  window.addEventListener('unhandledrejection', (ev) => {
    recordRuntimeEvent('error', ev?.reason?.message || String(ev?.reason || 'promise_rejection'));
  });

  if (_bootState.safeMode) {
    document.documentElement.dataset.safeMode = '1';
    recordRuntimeEvent('warn', `已进入安全修复模式（连续异常次数: ${_bootState.consecutiveFailures}）`);
  }

  return getBootGuardState();
}

export function scheduleBootStabilityClear(delayMs = 4000) {
  setTimeout(() => {
    _bootState.stableCleared = true;
    try {
      window.KnowWeaveNative?.markBootReady?.();
    } catch {}
    try {
      const prev = JSON.parse(localStorage.getItem(WEB_BOOT_GUARD_KEY) || '{}');
      localStorage.setItem(
        WEB_BOOT_GUARD_KEY,
        JSON.stringify({ ...prev, bootPending: false, consecutiveFailures: 0 })
      );
    } catch {}
  }, delayMs);
}

export function isSafeModeActive() {
  return Boolean(_bootState.safeMode);
}

export function getBootGuardState() {
  return { ..._bootState };
}

export function setSafeMode(enabled) {
  _bootState.safeMode = Boolean(enabled);
  if (enabled) document.documentElement.dataset.safeMode = '1';
  else delete document.documentElement.dataset.safeMode;
  try {
    window.KnowWeaveNative?.setSafeMode?.(Boolean(enabled));
  } catch {}
  try {
    const prev = JSON.parse(localStorage.getItem(WEB_BOOT_GUARD_KEY) || '{}');
    localStorage.setItem(
      WEB_BOOT_GUARD_KEY,
      JSON.stringify({
        ...prev,
        safeMode: Boolean(enabled),
        bootPending: false,
        consecutiveFailures: enabled ? prev.consecutiveFailures || 0 : 0,
      })
    );
  } catch {}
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
  nativeStorageSet('kw_custom_modules_paused_v1', '1');
  recordRuntimeEvent('info', '已停用最近默认模型与自定义模块');
}

export function buildSanitizedDiagnosticsBundle() {
  const safeKeys = [
    'kw_local_prefs_v1',
    'kw_sync_meta_v2',
    'kw_local_learn_rules_v1',
    'kw_corner_dial_v3',
    'kw_web_boot_guard_v1',
  ];
  const configSummary = {};
  for (const k of safeKeys) {
    const v = nativeStorageGet(k);
    configSummary[k] = v ? sanitizeDiagnosticText(v).slice(0, 600) : null;
  }
  let directModelsCount = 0;
  try {
    directModelsCount = JSON.parse(nativeStorageGet('kw_direct_models_v1') || '[]').length;
  } catch {}

  const payload = {
    app: 'KnowWeave',
    generated_at: new Date().toISOString(),
    privacy_notice: '本诊断包已自动剥离 API Key、令牌、本机绝对路径、内网 IP 与完整会话 UUID，不含笔记与对话正文。',
    runtime: {
      isNativeMobile: isNativeMobileShell(),
      viewport: `${window.innerWidth || 0}x${window.innerHeight || 0}`,
      dpr: window.devicePixelRatio || 1,
      theme: document.documentElement.dataset.theme || 'light',
      palette: document.documentElement.dataset.palette || 'amber',
      bootGuard: getBootGuardState(),
      directModelsConfigured: directModelsCount,
    },
    config_summary: configSummary,
    recent_events: _runtimeLogBuffer.slice(-40),
  };
  return JSON.parse(sanitizeDiagnosticText(JSON.stringify(payload)));
}

export function downloadSanitizedDiagnostics() {
  const bundle = buildSanitizedDiagnosticsBundle();
  const text = JSON.stringify(bundle, null, 2);
  const blob = new Blob([text], { type: 'application/json;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `knowweave-diagnostics-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  toast('已导出诊断日志（不含任何密钥、路径与局域网地址）', '✓');
}

export function mountSafeModeBanner(app) {
  document.getElementById('kwSafeModeBanner')?.remove();
  if (!_bootState.safeMode) return;
  const isMob = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
  const bar = document.createElement('div');
  bar.id = 'kwSafeModeBanner';
  bar.className = 'kw-guard-banner is-safe-mode';
  bar.innerHTML = `
    <div class="kw-gb-main">
      <b>${isMob ? '手机正在安全修复模式里' : '当前处于安全修复模式'}</b>
      <span>${
        isMob
          ? '为了帮你排查卡顿或闪退，暂时只开基础功能；你的笔记、聊天记录、题库和密钥都在手机里好好的，放心。'
          : '为了帮你排查异常，暂时只加载基础功能；你的笔记、对话、题库和密钥都好好的，放心。'
      }</span>
    </div>
    <div class="kw-gb-acts">
      <button type="button" class="btn sm" id="btnGbRepairPanel">${isMob ? '打开修复' : '打开修复工具'}</button>
      <button type="button" class="btn sm primary" id="btnGbExitSafe">${isMob ? '切回正常使用' : '恢复正常使用'}</button>
    </div>
  `;
  document.body.prepend(bar);
  bar.querySelector('#btnGbRepairPanel')?.addEventListener('click', () => openRepairModeModal(app));
  bar.querySelector('#btnGbExitSafe')?.addEventListener('click', () => {
    setSafeMode(false);
    nativeStorageSet('kw_custom_modules_paused_v1', '');
    toast('已恢复正常启动模式', '✓');
    location.reload();
  });
}

export function openRepairModeModal(app) {
  const st = getBootGuardState();
  const isMob = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
  openModal({
    title: isMob ? '手机修复与诊断（不动你的学习数据）' : '界面修复与诊断（不会动你的学习数据）',
    width: 500,
    bodyHTML: `
      <div style="display:grid;gap:12px">
        <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
          <div style="font-size:13px;font-weight:600">当前状态：${st.safeMode ? '安全修复模式' : '正常运行中'}</div>
          <div class="tiny" style="margin-top:4px;line-height:1.55">
            连续未就绪重启：${st.consecutiveFailures} 次 · ${isMob ? '手机页面恢复' : '页面渲染恢复'}：${st.rendererRecoveries} 次 · ${isMob ? '手机存储保护' : '本地存储保护'}：${
              st.storagePersisted === true ? '已开启' : st.storagePersisted === false ? '未开启（记得常备份）' : '检测中'
            }
          </div>
        </div>
        <div style="display:grid;gap:8px">
          <button type="button" class="btn" id="btnRepResetUi" style="justify-content:flex-start">${
            isMob ? '1. 恢复底部圆环与页面默认位置（不动笔记和聊天）' : '1. 恢复默认窗口与浮盘位置（不会动任何笔记和对话）'
          }</button>
          <button type="button" class="btn" id="btnRepDisableRecent" style="justify-content:flex-start">2. 暂停最近改过的模型与自定义扩展（排查异常卡顿）</button>
          <button type="button" class="btn" id="btnRepBackupPrefs" style="justify-content:flex-start">3. 备份并恢复默认界面外观（颜色或主题显示异常时用）</button>
          <button type="button" class="btn" id="btnRepExportDiag" style="justify-content:flex-start">${
            isMob ? '4. 导出诊断日志（自动抹掉密钥、手机路径和局域网地址）' : '4. 导出诊断日志（自动抹掉密钥、本机路径和局域网地址）'
          }</button>
          <button type="button" class="btn ${st.safeMode ? 'primary' : ''}" id="btnRepToggleSafe" style="justify-content:flex-start">
            ${st.safeMode ? '5. 退出修复模式，重新正常打开' : '5. 切到安全修复模式排查问题'}
          </button>
        </div>
      </div>
    `,
    onMount: (mRoot, close) => {
      mRoot.querySelector('#btnRepResetUi')?.addEventListener('click', () => {
        resetUiLayoutCachesOnly();
        toast(isMob ? '圆环与页面位置已恢复默认，学习数据都在' : '窗口与浮盘位置已恢复默认，学习数据没有变动', '✓');
      });
      mRoot.querySelector('#btnRepDisableRecent')?.addEventListener('click', () => {
        disableRecentModelAndCustomModules();
        toast('已暂停最近使用的默认模型与自定义扩展', '✓');
      });
      mRoot.querySelector('#btnRepBackupPrefs')?.addEventListener('click', () => {
        backupAndResetCorruptConfig('kw_local_prefs_v1');
        toast('原配置已备份，界面外观已恢复默认', '✓');
      });
      mRoot.querySelector('#btnRepExportDiag')?.addEventListener('click', () => {
        downloadSanitizedDiagnostics();
      });
      mRoot.querySelector('#btnRepToggleSafe')?.addEventListener('click', () => {
        const next = !isSafeModeActive();
        setSafeMode(next);
        if (!next) nativeStorageSet('kw_custom_modules_paused_v1', '');
        close();
        location.reload();
      });
    },
  });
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
    if (!granted && isNativeMobileShell() && !sessionStorage.getItem(PERSIST_BANNER_DISMISSED_KEY)) {
      mountStorageWarnBanner(app);
    }
  } catch {
    _bootState.storagePersisted = false;
  }
}

function mountStorageWarnBanner(app) {
  if (document.getElementById('kwStorageWarnBanner')) return;
  const bar = document.createElement('div');
  bar.id = 'kwStorageWarnBanner';
  bar.className = 'kw-guard-banner is-warn';
  bar.innerHTML = `
    <div class="kw-gb-main">
      <b>手机离线缓存提醒</b>
      <span>手机空间快满时，系统可能会清掉离线缓存，记得常连电脑同步或导出一份备份包。</span>
    </div>
    <div class="kw-gb-acts">
      <button type="button" class="btn sm primary" id="btnSwGoSync">去同步备份</button>
      <button type="button" class="icon-btn" id="btnSwDismiss" aria-label="关闭提醒" style="width:24px;height:24px">×</button>
    </div>
  `;
  document.body.prepend(bar);
  bar.querySelector('#btnSwGoSync')?.addEventListener('click', () => {
    bar.remove();
    app?.switchView?.('studio', 'sync', null, { fast: true });
  });
  bar.querySelector('#btnSwDismiss')?.addEventListener('click', () => {
    sessionStorage.setItem(PERSIST_BANNER_DISMISSED_KEY, '1');
    bar.remove();
  });
}
