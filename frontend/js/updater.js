/* 知络 KnowWeave · 克制的应用内检查更新、双通道管理、更新日志渲染与诊断摘要 (updater.js)
 * - 启动后延后 3 秒、12 小时冷却静默检查（开发态 / 离线模式 / 手机未连电脑时自动跳过，零打扰）
 * - 支持稳定版 / 预览版双通道切换；只读安装或移动端引导至对应 GitHub Release 页
 * - 轻量级 Keep-a-Changelog Markdown 渲染器（纯转义安全输出，不引入重解析器）
 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang, translateUiString } from './i18n.js?v=84';
import { esc, safeHttpUrl } from './ui.js?v=84';

const UPDATER_PREFS_KEY = 'kw_updater_prefs_v1';
export const STARTUP_CHECK_DELAY_MS = 3000;
export const STARTUP_CHECK_COOLDOWN_MS = 12 * 60 * 60 * 1000;

let _cachedUpdateInfo = null;
let _startupScheduled = false;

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
  if (isMobileUnconfigured()) {
    return { ok: true, status: 'skipped', reason: 'mobile_offline', update_available: false };
  }
  const ch = channel === 'preview' ? 'preview' : 'stable';
  const res = await api.get(`/api/system/update/check?channel=${encodeURIComponent(ch)}&force=${force ? '1' : '0'}`);
  if (res && typeof res === 'object') {
    _cachedUpdateInfo = res;
    window.dispatchEvent(new CustomEvent('kw:update-status-changed', { detail: res }));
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

/** 启动延后 3s + 12h 冷却静默检查更新（开发态与纯断网模式由后端直接返回 skipped，零打扰）。 */
export function scheduleStartupUpdateCheck() {
  if (_startupScheduled || typeof window === 'undefined') return;
  _startupScheduled = true;
  if (isMobileUnconfigured() || isNativeMobileShell()) return;

  window.setTimeout(async () => {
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
    `KnowWeave Version: v${about?.version || '0.4.0'}${about?.is_dev ? ' (dev)' : ''}`,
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
  const cand = info?.release_url || about?.release_url || 'https://github.com/Manuscript-chen/1/releases';
  return safeHttpUrl(cand) || 'https://github.com/Manuscript-chen/1/releases';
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
