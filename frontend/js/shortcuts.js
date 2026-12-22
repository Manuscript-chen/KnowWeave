/* 知络 KnowWeave · 快捷键单一真源、最近访问记录 (LRU) 与 Ctrl+/ 速查浮层 */
import { translateUiString } from './i18n.js?v=84';
import { esc, openModal } from './ui.js?v=84';

const RECENT_NAV_KEY = 'kw_recent_nav_v1';
const MAX_RECENT_ITEMS = 8;

const IS_MAC = typeof navigator !== 'undefined' && /mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent || '');

export function formatShortcutKeys(raw) {
  if (!raw) return '';
  return String(raw)
    .split('+')
    .map((part) => {
      const p = part.trim().toLowerCase();
      if (p === 'mod' || p === 'ctrl') return IS_MAC ? '⌘' : 'Ctrl';
      if (p === 'alt') return IS_MAC ? '⌥' : 'Alt';
      if (p === 'shift') return IS_MAC ? '⇧' : 'Shift';
      if (p === 'esc' || p === 'escape') return 'Esc';
      if (p === 'enter') return 'Enter';
      if (p === 'slash' || p === '/') return '/';
      return part.trim().toUpperCase();
    })
    .join(IS_MAC ? '' : '+');
}

export function renderKbdHTML(raw) {
  if (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860) return '';
  const formatted = formatShortcutKeys(raw);
  if (!formatted) return '';
  return `<kbd class="kw-kbd">${esc(formatted)}</kbd>`;
}

export const SHORTCUT_GROUPS = Object.freeze([
  {
    id: 'global',
    title: '全局导航与窗口',
    items: [
      { id: 'palette', label: '打开快捷命令面板', keys: 'Mod+K', keywords: ['command', 'palette', 'search', 'mingling', 'ml', 'kuaijie', 'kj'] },
      { id: 'shortcuts', label: '打开快捷键速查表', keys: 'Mod+/', keywords: ['shortcut', 'help', 'key', 'kuaijiejian', 'kjj', 'bangzhu'] },
      { id: 'sidebar', label: '折叠或展开桌面侧栏', keys: 'Mod+B', keywords: ['sidebar', 'collapse', 'celan', 'cl', 'zhedie'] },
      { id: 'split', label: '开启或关闭左右双栏对话', keys: 'Mod+\\', keywords: ['split', 'dual', 'shuanglan', 'sl'] },
      { id: 'nav-1', label: '前往“今日”', keys: 'Mod+1', keywords: ['today', 'daily', 'jinri', 'jr'] },
      { id: 'nav-2', label: '前往“对话”', keys: 'Mod+2', keywords: ['chat', 'duihua', 'dh'] },
      { id: 'nav-3', label: '前往“笔记”', keys: 'Mod+3', keywords: ['notes', 'vault', 'biji', 'bj'] },
      { id: 'nav-4', label: '前往“知识网”', keys: 'Mod+4', keywords: ['graph', 'zhishiwang', 'zsw', 'tupu'] },
      { id: 'nav-5', label: '前往“练习”', keys: 'Mod+5', keywords: ['learn', 'practice', 'lianxi', 'lx', 'shuati'] },
      { id: 'nav-6', label: '前往“网课”', keys: 'Mod+6', keywords: ['media', 'course', 'wangke', 'wk'] },
      { id: 'nav-7', label: '前往“设置”', keys: 'Mod+7', keywords: ['settings', 'studio', 'shezhi', 'sz'] },
      { id: 'spiro', label: '显示或隐藏桌面圆盘导航', keys: 'Alt+S', keywords: ['spiro', 'ball', 'yuanpan', 'yp'] },
      { id: 'escape', label: '逐层关闭浮层、弹窗或抽屉', keys: 'Esc', keywords: ['close', 'cancel', 'guanbi', 'gb'] },
    ],
  },
  {
    id: 'notes',
    title: '笔记与内容编辑',
    items: [
      { id: 'note-save', label: '立即保存当前笔记', keys: 'Mod+S', keywords: ['save', 'baocun', 'bc'] },
      { id: 'note-slash', label: '行首输入 / 呼出块级插入菜单', keys: '/', keywords: ['slash', 'menu', 'xiegang', 'xg', 'charu'] },
      { id: 'note-bubble', label: '选中文本弹出格式化与转公式气泡条', keys: 'Select', keywords: ['bubble', 'math', 'latex', 'gongshi', 'gs', 'huaci'] },
      { id: 'note-paste', label: '剪贴板粘贴图片自动落盘并插入链接', keys: 'Mod+V', keywords: ['paste', 'image', 'zhantie', 'zt', 'tupian'] },
    ],
  },
  {
    id: 'chat',
    title: '对话与列表浏览',
    items: [
      { id: 'chat-send', label: '发送当前对话消息', keys: 'Enter', keywords: ['send', 'fasong', 'fs'] },
      { id: 'pal-nav', label: '命令面板上下选择与回车执行', keys: '↑/↓', keywords: ['arrow', 'select', 'xuanze', 'xz'] },
    ],
  },
]);

export function recordRecentItem(entry) {
  if (!entry || !entry.kind || !entry.id || !entry.title) return;
  try {
    const cur = getRecentItems();
    const key = `${entry.kind}:${entry.id}`;
    const next = [
      {
        kind: String(entry.kind),
        id: String(entry.id),
        title: String(entry.title).slice(0, 120),
        sub: String(entry.sub || '').slice(0, 80),
        view: String(entry.view || (entry.kind === 'note' ? 'notes' : 'chat')),
        param: entry.param ?? entry.id,
        ts: Date.now(),
      },
      ...cur.filter((it) => `${it.kind}:${it.id}` !== key),
    ].slice(0, MAX_RECENT_ITEMS);
    localStorage.setItem(RECENT_NAV_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota or private mode issues.
  }
}

export function getRecentItems() {
  try {
    const raw = localStorage.getItem(RECENT_NAV_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x) => x && x.kind && x.id && x.title) : [];
  } catch {
    return [];
  }
}

/** 清理或同步重写最近访问（LRU）中已删除、重命名或移目录的笔记路径，防止 Ctrl+K 残留僵尸路径。 */
export function pruneRecentNoteItems({ livePaths = null, pathMap = null, removedPaths = null, removedPrefix = '' } = {}) {
  try {
    const cur = getRecentItems();
    if (!cur.length) return [];
    const liveSet = livePaths instanceof Set ? livePaths : Array.isArray(livePaths) ? new Set(livePaths) : null;
    const rmSet = removedPaths instanceof Set ? removedPaths : Array.isArray(removedPaths) ? new Set(removedPaths) : null;
    const prefLow = String(removedPrefix || '').replace(/^\/+|\/+$/g, '').toLowerCase();
    const mapObj = pathMap && typeof pathMap === 'object' ? pathMap : null;
    const next = [];
    const seen = new Set();
    for (const item of cur) {
      if (item.kind !== 'note') {
        const k = `${item.kind}:${item.id}`;
        if (!seen.has(k)) {
          seen.add(k);
          next.push(item);
        }
        continue;
      }
      let p = String(item.id || item.param || '').trim();
      if (!p) continue;
      if (mapObj && mapObj[p]) {
        p = String(mapObj[p]).trim();
      } else if (prefLow && p.toLowerCase().startsWith(`${prefLow}/`)) {
        continue;
      }
      if (rmSet && rmSet.has(p)) continue;
      if (liveSet && !liveSet.has(p)) continue;
      const k = `note:${p}`;
      if (seen.has(k)) continue;
      seen.add(k);
      const baseName = p.split('/').pop()?.replace(/\.md$/i, '') || item.title;
      next.push({
        ...item,
        id: p,
        param: p,
        title: item.title || baseName,
        sub: p,
      });
    }
    localStorage.setItem(RECENT_NAV_KEY, JSON.stringify(next.slice(0, MAX_RECENT_ITEMS)));
    return next;
  } catch {
    return getRecentItems();
  }
}

/** 轻量级中英/拼音关键词模糊匹配（支持空格分词 AND 匹配）。 */
export function matchCommandQuery(item, rawQuery) {
  const q = String(rawQuery || '').trim().toLowerCase();
  if (!q) return true;
  const label = String(item.label || '');
  const tr = translateUiString(label);
  const sub = String(item.sub || '');
  const subTr = sub ? translateUiString(sub) : '';
  const kws = Array.isArray(item.keywords) ? item.keywords.join(' ') : String(item.keywords || '');
  const keys = item.keys ? formatShortcutKeys(item.keys) : '';
  const haystack = `${label} ${tr} ${sub} ${subTr} ${kws} ${keys}`.toLowerCase();
  return q.split(/\s+/).every((tok) => haystack.includes(tok));
}

export function renderShortcutsListHTML(query = '') {
  const q = String(query || '').trim().toLowerCase();
  const blocks = [];
  for (const grp of SHORTCUT_GROUPS) {
    const matched = grp.items.filter((it) => !q || matchCommandQuery(it, q));
    if (!matched.length) continue;
    const rows = matched
      .map(
        (it) => `<div class="kw-shortcut-row">
          <span class="kw-shortcut-lbl">${esc(translateUiString(it.label))}</span>
          <span class="kw-shortcut-keys">${renderKbdHTML(it.keys)}</span>
        </div>`
      )
      .join('');
    blocks.push(`<div class="kw-shortcut-group">
      <div class="kw-cmd-group-hd">${esc(translateUiString(grp.title))}</div>
      <div class="kw-shortcut-list">${rows}</div>
    </div>`);
  }
  if (!blocks.length) {
    return `<div class="tiny" style="padding:18px 8px;text-align:center">${esc(translateUiString('没有匹配的快捷键'))}</div>`;
  }
  return `<div class="kw-shortcuts-grid">${blocks.join('')}</div>`;
}

export function openShortcutsModal() {
  openModal({
    title: '快捷键速查',
    width: 560,
    bodyHTML: `
      <input class="input" id="kwShortcutsFilter" placeholder="${esc(translateUiString('搜索快捷键或操作…'))}" style="margin-bottom:10px">
      <div id="kwShortcutsBody">${renderShortcutsListHTML('')}</div>
    `,
    onMount: (mRoot) => {
      const inp = mRoot.querySelector('#kwShortcutsFilter');
      const body = mRoot.querySelector('#kwShortcutsBody');
      if (inp && body) {
        inp.focus();
        inp.addEventListener('input', () => {
          body.innerHTML = renderShortcutsListHTML(inp.value);
        });
      }
    },
  });
}
