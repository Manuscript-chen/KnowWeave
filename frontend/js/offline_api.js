/* 知络 KnowWeave · 离线读写与本地全生命周期合成深模块
 * - 手机独立直连 / 断网 / 局域网断路器开启时，完整承接笔记、文件夹、双链、图谱、技能、人格、习惯、记忆、目标、计划、停车场、FSRS 闪卡、草稿箱、月历统计与资料商城种子包
 * - 严格零循环依赖：不导入 api.js / sync_manager.js，通过 registerSyncNoteOpHook 与共享存储键无缝联动双向同步 Outbox
 */

const SYNC_BUNDLE_LS_KEY = 'kw_sync_bundle_v1';
const SYNC_OUTBOX_KEY = 'kw_sync_outbox_v1';

const LOCAL_NOTES_KEY = 'kw_local_notes_v1';
const LOCAL_NOTES_DEL_KEY = 'kw_local_notes_deleted_v1';
const LOCAL_FOLDERS_KEY = 'kw_local_folders_v1';
const LOCAL_GRAPH_KEY = 'kw_local_graph_v1';
const LOCAL_SKILLS_KEY = 'kw_local_skills_v1';
const LOCAL_PERSONAS_KEY = 'kw_local_personas_v1';
const LOCAL_PLUGINS_KEY = 'kw_local_plugins_state_v1';
const LOCAL_LEARN_RULES_KEY = 'kw_local_learn_rules_v1';
const LOCAL_PROFILE_KEY = 'kw_local_profile_v1';
const LOCAL_MEMORIES_KEY = 'kw_local_memories_v1';
const LOCAL_MEMORY_MD_KEY = 'kw_local_memory_md_v1';
const LOCAL_GOALS_KEY = 'kw_local_goals_v1';
const LOCAL_PARKING_KEY = 'kw_local_parking_v1';
const LOCAL_PLAN_KEY = 'kw_local_plan_v1';
const LOCAL_ACTIVITY_KEY = 'kw_local_activity_v1';
const LOCAL_CARDS_KEY = 'kw_local_cards_v1';
const LOCAL_SETS_KEY = 'kw_local_sets_v1';
const LOCAL_WRONG_KEY = 'kw_local_wrong_v1';
const LOCAL_DRAFTS_KEY = 'kw_study_drafts_v1';
const LOCAL_PREFS_KEY = 'kw_local_prefs_v1';
const LOCAL_STORE_INSTALLED_KEY = 'kw_local_store_installed_v1';

let _syncNoteOpHook = null;
const _nativeJsonCache = new Map();
let _syncedBundleCacheRaw = '';
let _syncedBundleCacheObj = null;

export function registerSyncNoteOpHook(fn) {
  _syncNoteOpHook = typeof fn === 'function' ? fn : null;
}

function _cloneFast(val) {
  if (!val || typeof val !== 'object') return val;
  if (typeof structuredClone === 'function') {
    try { return structuredClone(val); } catch {}
  }
  return JSON.parse(JSON.stringify(val));
}

function _readNativeJson(key, fallback) {
  try {
    const raw =
      (typeof window !== 'undefined' && window.KnowWeaveNative?.getItem?.(key)) ||
      (typeof localStorage !== 'undefined' ? localStorage.getItem(key) : '') ||
      '';
    if (!raw) {
      _nativeJsonCache.delete(key);
      return fallback;
    }
    const hit = _nativeJsonCache.get(key);
    if (hit && hit.raw === raw) {
      return hit.parsed !== undefined && hit.parsed !== null ? _cloneFast(hit.parsed) : fallback;
    }
    const parsed = JSON.parse(raw);
    _nativeJsonCache.set(key, { raw, parsed });
    return parsed ?? fallback;
  } catch {
    return fallback;
  }
}

function _writeNativeJson(key, val) {
  try {
    const str = JSON.stringify(val);
    _nativeJsonCache.set(key, { raw: str, parsed: _cloneFast(val) });
    if (typeof localStorage !== 'undefined') localStorage.setItem(key, str);
    if (typeof window !== 'undefined' && window.KnowWeaveNative?.setItem) {
      window.KnowWeaveNative.setItem(key, str);
    }
  } catch {}
}

export function readSyncedBundleSync() {
  if (typeof window !== 'undefined' && window.__KW_SYNC_BUNDLE__) {
    return window.__KW_SYNC_BUNDLE__;
  }
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(SYNC_BUNDLE_LS_KEY) : '';
    if (!raw) {
      _syncedBundleCacheRaw = '';
      _syncedBundleCacheObj = null;
      return null;
    }
    if (raw === _syncedBundleCacheRaw && _syncedBundleCacheObj) {
      return _syncedBundleCacheObj;
    }
    _syncedBundleCacheRaw = raw;
    _syncedBundleCacheObj = JSON.parse(raw);
    return _syncedBundleCacheObj;
  } catch {
    return null;
  }
}

function _todayIso() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function _uid(prefix) {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
}

function _notifyNoteOp(op) {
  try {
    if (_syncNoteOpHook) _syncNoteOpHook(op);
  } catch {}
  try {
    // 兜底直接同步写入 Outbox 墓碑，防止 sync_manager 尚未加载时遗失删除记录
    const ob = _readNativeJson(SYNC_OUTBOX_KEY, {});
    const safeOb = ob && typeof ob === 'object' ? ob : {};
    const delList = Array.isArray(safeOb.deleted_notes) ? safeOb.deleted_notes : [];
    const now = new Date().toISOString();
    if (op?.type === 'delete' && op.path) {
      safeOb.deleted_notes = [{ path: op.path, deleted_at: op.deleted_at || now }, ...delList.filter((d) => d?.path !== op.path)].slice(0, 200);
      _writeNativeJson(SYNC_OUTBOX_KEY, safeOb);
    } else if (op?.type === 'rename' && op.old_path && op.old_path !== op.path) {
      safeOb.deleted_notes = [
        { path: op.old_path, deleted_at: now },
        ...delList.filter((d) => d?.path !== op.old_path && d?.path !== op.path),
      ].slice(0, 200);
      _writeNativeJson(SYNC_OUTBOX_KEY, safeOb);
    } else if ((op?.type === 'create' || op?.type === 'write') && op.path) {
      if (delList.some((d) => d?.path === op.path)) {
        safeOb.deleted_notes = delList.filter((d) => d?.path !== op.path);
        _writeNativeJson(SYNC_OUTBOX_KEY, safeOb);
      }
    }
  } catch {}
}

function _dispatchLocalEvent(name, detail = {}) {
  try {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent(name, { detail }));
    }
  } catch {}
}

/* ==================== 纯前端笔记元数据扫描（Frontmatter / [[双链]] / #Tag） ==================== */
const _CODE_DIRECTIVE_TAGS = new Set([
  'define', 'include', 'ifdef', 'ifndef', 'endif', 'pragma', 'else', 'elif', 'undef', 'error', 'line', 'import', 'region', 'endregion',
]);

export function parseLocalNoteMeta(md = '') {
  const raw = String(md || '');
  const frontmatter = {};
  let body = raw;

  const fmMatch = raw.match(/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/);
  if (fmMatch) {
    body = raw.slice(fmMatch[0].length);
    const lines = fmMatch[1].split(/\r?\n/);
    let curListKey = '';
    for (const ln of lines) {
      const listItem = ln.match(/^\s*-\s+(.+)$/);
      if (listItem && curListKey) {
        if (!Array.isArray(frontmatter[curListKey])) frontmatter[curListKey] = [];
        frontmatter[curListKey].push(listItem[1].trim().replace(/^['"]|['"]$/g, ''));
        continue;
      }
      curListKey = '';
      const kv = ln.match(/^([A-Za-z0-9_-]+)\s*:\s*(.*)$/);
      if (!kv) continue;
      const k = kv[1].trim();
      let v = kv[2].trim();
      if (!v) {
        curListKey = k;
        frontmatter[k] = [];
        continue;
      }
      if (v.startsWith('[') && v.endsWith(']')) {
        frontmatter[k] = v
          .slice(1, -1)
          .split(/[,，]/)
          .map((s) => s.trim().replace(/^['"]|['"]$/g, ''))
          .filter(Boolean);
      } else if (/^(?:true|false)$/i.test(v)) {
        frontmatter[k] = v.toLowerCase() === 'true';
      } else if (/^-?\d+(?:\.\d+)?$/.test(v)) {
        frontmatter[k] = Number(v);
      } else {
        frontmatter[k] = v.replace(/^['"]|['"]$/g, '');
      }
    }
  }

  // 清除围栏代码块、缩进代码块、行内代码与 URL，避免误把代码宏和锚点当 #tag 或双链
  const cleaned = body
    .replace(/```[\s\S]*?```/g, '\n')
    .replace(/~~~[\s\S]*?~~~/g, '\n')
    .replace(/^(?: {4}|\t).*$/gm, '')
    .replace(/`[^`\n]+`/g, ' ')
    .replace(/https?:\/\/[^\s)>\]]+/gi, ' ');

  const links = [];
  const linkSet = new Set();
  const wlRe = /\[\[([^\]\r\n]+)\]\]/g;
  let wm;
  while ((wm = wlRe.exec(cleaned)) !== null) {
    const rawTarget = wm[1].split('|')[0].split('#')[0].trim();
    if (rawTarget && !linkSet.has(rawTarget)) {
      linkSet.add(rawTarget);
      links.push(rawTarget);
    }
  }

  const tagSet = new Set();
  const addTag = (t) => {
    const clean = String(t || '').replace(/^#+/, '').trim();
    if (!clean) return;
    if (/^[0-9a-f]{3,8}$/i.test(clean) && /^[0-9]/.test(clean)) return;
    if (/^(?:[0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(clean) && !/[\u4e00-\u9fa5]/.test(clean) && clean.length >= 6) return;
    if (_CODE_DIRECTIVE_TAGS.has(clean.toLowerCase())) return;
    if (/^\d+$/.test(clean)) return;
    tagSet.add(clean);
  };
  if (Array.isArray(frontmatter.tags)) frontmatter.tags.forEach(addTag);
  else if (typeof frontmatter.tags === 'string') {
    frontmatter.tags.split(/[,，\s]+/).forEach(addTag);
  }

  const tagRe = /(^|[\s,，;；(（\[【])#([\u4e00-\u9fa5A-Za-z_][\u4e00-\u9fa5A-Za-z0-9_/\-.]*(?:\([^)\r\n]{1,30}\))?)/g;
  let tm;
  while ((tm = tagRe.exec(cleaned)) !== null) {
    addTag(tm[2]);
  }

  const headings = [];
  const hRe = /^(#{1,6})\s+(.+?)\s*$/gm;
  let hm;
  while ((hm = hRe.exec(body)) !== null) {
    headings.push({ level: hm[1].length, text: hm[2].trim() });
  }

  return {
    frontmatter,
    body,
    links,
    tags: [...tagSet],
    headings,
    subject: String(frontmatter.subject || '').trim(),
  };
}

function _serializeFrontmatter(fm = {}, body = '') {
  const keys = Object.keys(fm).filter((k) => fm[k] !== undefined && fm[k] !== null && fm[k] !== '');
  if (!keys.length) return String(body || '');
  const lines = ['---'];
  for (const k of keys) {
    const v = fm[k];
    if (Array.isArray(v)) {
      lines.push(`${k}: [${v.map((x) => JSON.stringify(String(x))).join(', ')}]`);
    } else if (typeof v === 'boolean' || typeof v === 'number') {
      lines.push(`${k}: ${v}`);
    } else {
      const s = String(v);
      lines.push(`${k}: ${/[:#\n"'[\]{}]/.test(s) ? JSON.stringify(s) : s}`);
    }
  }
  lines.push('---', '');
  return lines.join('\n') + String(body || '').replace(/^\r?\n/, '');
}

/* ==================== 本地笔记合并读写底座 ==================== */
function _getDeletedNoteMap() {
  const arr = _readNativeJson(LOCAL_NOTES_DEL_KEY, []);
  const m = new Map();
  for (const d of Array.isArray(arr) ? arr : []) {
    if (d?.path) m.set(String(d.path), String(d.deleted_at || ''));
  }
  return m;
}

function _markNoteDeleted(notePath) {
  const p = String(notePath || '').trim();
  if (!p) return;
  const now = new Date().toISOString();
  const arr = _readNativeJson(LOCAL_NOTES_DEL_KEY, []);
  const next = [{ path: p, deleted_at: now }, ...(Array.isArray(arr) ? arr.filter((x) => x?.path !== p) : [])].slice(0, 300);
  _writeNativeJson(LOCAL_NOTES_DEL_KEY, next);
  const localNotes = _readNativeJson(LOCAL_NOTES_KEY, []);
  if (Array.isArray(localNotes)) {
    _writeNativeJson(LOCAL_NOTES_KEY, localNotes.filter((n) => n?.path !== p));
  }
  _notifyNoteOp({ type: 'delete', path: p, deleted_at: now });
}

function _unmarkNoteDeleted(notePath) {
  const p = String(notePath || '').trim();
  if (!p) return;
  const arr = _readNativeJson(LOCAL_NOTES_DEL_KEY, []);
  if (Array.isArray(arr) && arr.some((x) => x?.path === p)) {
    _writeNativeJson(LOCAL_NOTES_DEL_KEY, arr.filter((x) => x?.path !== p));
  }
}

function _getMergedNotesAll(bundle) {
  const delMap = _getDeletedNoteMap();
  const byPath = new Map();
  const synced = Array.isArray(bundle?.notes) ? bundle.notes.filter((n) => n?.path && !n.is_memory) : [];
  for (const n of synced) {
    const delAt = delMap.get(n.path);
    if (delAt && (!n.updated || delAt >= String(n.updated))) continue;
    const content = String(n.content ?? n.body ?? '');
    const meta = parseLocalNoteMeta(content);
    byPath.set(n.path, {
      ...n,
      path: n.path,
      title: n.title || n.path.split('/').pop().replace(/\.md$/i, ''),
      folder: n.path.includes('/') ? n.path.slice(0, n.path.lastIndexOf('/')) : '',
      content,
      body: meta.body,
      frontmatter: meta.frontmatter,
      subject: meta.subject || n.subject || (n.path.includes('/') ? n.path.split('/')[0] : ''),
      tags: meta.tags.length ? meta.tags : Array.isArray(n.tags) ? n.tags : [],
      links: meta.links,
      headings: meta.headings,
      updated: n.updated || bundle?.server_time || '',
      created: meta.frontmatter.created || n.created || n.updated || '',
      size: n.size || content.length,
      offline_synced: true,
    });
  }
  const localNotes = _readNativeJson(LOCAL_NOTES_KEY, []);
  for (const n of Array.isArray(localNotes) ? localNotes : []) {
    if (!n?.path) continue;
    const delAt = delMap.get(n.path);
    if (delAt && (!n.updated || delAt > String(n.updated))) continue;
    const content = String(n.content ?? n.body ?? '');
    const meta = parseLocalNoteMeta(content);
    byPath.set(n.path, {
      ...n,
      path: n.path,
      title: n.title || n.path.split('/').pop().replace(/\.md$/i, ''),
      folder: n.path.includes('/') ? n.path.slice(0, n.path.lastIndexOf('/')) : '',
      content,
      body: meta.body,
      frontmatter: meta.frontmatter,
      subject: meta.subject || n.subject || (n.path.includes('/') ? n.path.split('/')[0] : ''),
      tags: meta.tags.length ? meta.tags : Array.isArray(n.tags) ? n.tags : [],
      links: meta.links,
      headings: meta.headings,
      updated: n.updated || new Date().toISOString(),
      created: meta.frontmatter.created || n.created || n.updated || '',
      size: content.length,
      local_only: true,
    });
  }
  return [...byPath.values()];
}

function _upsertLocalNoteRec(targetPath, content, extra = {}) {
  const cleanPath = String(targetPath || '').trim().replace(/^\/+/, '');
  if (!cleanPath) return null;
  _unmarkNoteDeleted(cleanPath);
  const nowIso = new Date().toISOString();
  const title = extra.title || cleanPath.split('/').pop().replace(/\.md$/i, '') || cleanPath;
  const folder = cleanPath.includes('/') ? cleanPath.slice(0, cleanPath.lastIndexOf('/')) : '';
  const meta = parseLocalNoteMeta(content);
  const rec = {
    path: cleanPath,
    title,
    folder,
    content: String(content ?? ''),
    body: meta.body,
    frontmatter: meta.frontmatter,
    subject: meta.subject || extra.subject || (folder ? folder.split('/')[0] : ''),
    tags: meta.tags,
    links: meta.links,
    created: extra.created || meta.frontmatter.created || nowIso,
    updated: nowIso,
    size: String(content ?? '').length,
    local_only: true,
  };
  const list = _readNativeJson(LOCAL_NOTES_KEY, []);
  const arr = Array.isArray(list) ? list.filter((n) => n && n.path !== cleanPath) : [];
  arr.unshift(rec);
  _writeNativeJson(LOCAL_NOTES_KEY, arr.slice(0, 300));
  if (folder) _ensureLocalFolder(folder);
  _notifyNoteOp({ type: extra._opType || 'write', path: cleanPath, content: rec.content, old_path: extra._oldPath || '' });
  return rec;
}

function _ensureLocalFolder(folder) {
  const clean = String(folder || '').trim().replace(/^\/+|\/+$/g, '');
  if (!clean) return;
  const folders = _readNativeJson(LOCAL_FOLDERS_KEY, []);
  const set = new Set(Array.isArray(folders) ? folders : []);
  set.add(clean);
  _writeNativeJson(LOCAL_FOLDERS_KEY, [...set].sort());
}

function _computeNoteBacklinks(targetNote, allNotes) {
  const targetTitle = String(targetNote?.title || '').trim().toLowerCase();
  const targetPathNoExt = String(targetNote?.path || '').replace(/\.md$/i, '').toLowerCase();
  const backlinks = [];
  const unlinked = [];
  for (const n of allNotes) {
    if (!n || n.path === targetNote.path) continue;
    const hitLink = (n.links || []).some((l) => {
      const low = String(l || '').trim().toLowerCase();
      return low === targetTitle || low === targetPathNoExt;
    });
    if (hitLink) {
      backlinks.push({ path: n.path, title: n.title, snippet: String(n.body || '').slice(0, 120) });
    } else if (targetTitle.length >= 2 && String(n.body || '').toLowerCase().includes(targetTitle)) {
      unlinked.push({ path: n.path, title: n.title, snippet: String(n.body || '').slice(0, 120) });
    }
  }
  return {
    outlinks: targetNote.links || [],
    backlinks,
    unlinked: unlinked.slice(0, 10),
  };
}

function _rewriteWikilinksAcrossNotes(oldTitle, newTitle, allNotes) {
  const oldT = String(oldTitle || '').trim();
  const newT = String(newTitle || '').trim();
  if (!oldT || !newT || oldT === newT) return 0;
  const escaped = oldT.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const re = new RegExp(`\\[\\[${escaped}(?=[\\]|#])`, 'g');
  let changed = 0;
  for (const n of allNotes) {
    if (!n?.path || !n.content || !re.test(n.content)) continue;
    re.lastIndex = 0;
    const updatedContent = n.content.replace(re, `[[${newT}`);
    if (updatedContent !== n.content) {
      _upsertLocalNoteRec(n.path, updatedContent, { title: n.title, created: n.created });
      changed += 1;
    }
  }
  return changed;
}

/* ==================== 本地活动分钟数与月历统计 ==================== */
export function recordLocalActivityMinutes(minutes = 2, { dateIso = '', kind = 'study', title = '' } = {}) {
  const day = dateIso || _todayIso();
  const mins = Math.max(1, Math.min(240, Math.round(Number(minutes) || 2)));
  const act = _readNativeJson(LOCAL_ACTIVITY_KEY, {});
  const map = act && typeof act === 'object' ? { ...act } : {};
  const prev = map[day] && typeof map[day] === 'object' ? map[day] : { date: day, minutes: 0, reviews: 0, attempts: 0, items: [] };
  const next = {
    ...prev,
    date: day,
    minutes: Number(prev.minutes || 0) + mins,
    reviews: Number(prev.reviews || 0) + (kind === 'review' ? 1 : 0),
    attempts: Number(prev.attempts || 0) + (kind === 'attempt' ? 1 : 0),
    items: [
      ...(Array.isArray(prev.items) ? prev.items.slice(-30) : []),
      { kind, title: String(title || '').slice(0, 60), minutes: mins, at: new Date().toISOString() },
    ],
  };
  map[day] = next;
  _writeNativeJson(LOCAL_ACTIVITY_KEY, map);
  return next;
}

/* ==================== 纯前端 FSRS-4.5 间隔复习引擎 ==================== */
const _FSRS_W = [0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046, 1.54575, 0.1192, 1.01925, 1.9395, 0.11, 0.29605, 2.2698, 0.2315, 2.9898, 0.51655, 0.6621];

export function computeFsrs45Step(card = {}, rating = 3, nowMs = Date.now()) {
  const r = Math.max(1, Math.min(4, Math.round(Number(rating) || 3)));
  const reps = Number(card.reps || 0);
  const lapses = Number(card.lapses || 0);
  const prevS = Math.max(0.1, Number(card.stability || 0));
  const prevD = Number(card.difficulty || 0);
  const lastMs = card.last_review ? Date.parse(card.last_review) : 0;
  const elapsedDays = lastMs > 0 ? Math.max(0, (nowMs - lastMs) / 86400000) : 0;

  let S;
  let D;
  let nextLapses = lapses;
  let state = 'review';

  if (reps <= 0 || !prevD) {
    S = _FSRS_W[r - 1];
    D = Math.max(1, Math.min(10, _FSRS_W[4] - Math.exp(_FSRS_W[5] * (r - 1)) + 1));
    if (r === 1) {
      nextLapses += 1;
      state = 'relearning';
    }
  } else {
    const R = Math.pow(1 + (19 / 81) * (elapsedDays / Math.max(0.1, prevS)), -0.5);
    const d0Easy = _FSRS_W[4] - Math.exp(_FSRS_W[5] * 3) + 1;
    const nextD = prevD - _FSRS_W[6] * (r - 3);
    D = Math.max(1, Math.min(10, _FSRS_W[7] * d0Easy + (1 - _FSRS_W[7]) * nextD));
    if (r === 1) {
      nextLapses += 1;
      state = 'relearning';
      S = Math.max(
        0.1,
        Math.min(
          prevS,
          _FSRS_W[11] * Math.pow(D, -_FSRS_W[12]) * (Math.pow(prevS + 1, _FSRS_W[13]) - 1) * Math.exp(_FSRS_W[14] * (1 - R))
        )
      );
    } else {
      const hardPenalty = r === 2 ? _FSRS_W[15] : 1;
      const easyBonus = r === 4 ? _FSRS_W[16] : 1;
      const inc =
        Math.exp(_FSRS_W[8]) *
        (11 - D) *
        Math.pow(prevS, -_FSRS_W[9]) *
        (Math.exp(_FSRS_W[10] * (1 - R)) - 1) *
        hardPenalty *
        easyBonus;
      S = Math.max(0.2, prevS * (1 + Math.max(0, inc)));
    }
  }

  const intervalDays = r === 1 ? 0 : Math.max(1, Math.min(365, Math.round(S)));
  const dueMs = r === 1 ? nowMs + 10 * 60 * 1000 : nowMs + intervalDays * 86400000;
  return {
    stability: Number(S.toFixed(3)),
    difficulty: Number(D.toFixed(3)),
    reps: reps + 1,
    lapses: nextLapses,
    state,
    interval_days: intervalDays,
    last_review: new Date(nowMs).toISOString(),
    due: new Date(dueMs).toISOString(),
  };
}

/* ==================== 本地知识网合并与增改 ==================== */
function _readLocalGraph() {
  const g = _readNativeJson(LOCAL_GRAPH_KEY, { nodes: [], edges: [], deleted_ids: [] });
  return {
    nodes: Array.isArray(g?.nodes) ? g.nodes : [],
    edges: Array.isArray(g?.edges) ? g.edges : [],
    deleted_ids: Array.isArray(g?.deleted_ids) ? g.deleted_ids : [],
  };
}

function _writeLocalGraph(g) {
  _writeNativeJson(LOCAL_GRAPH_KEY, {
    nodes: (Array.isArray(g?.nodes) ? g.nodes : []).slice(0, 600),
    edges: (Array.isArray(g?.edges) ? g.edges : []).slice(0, 1200),
    deleted_ids: (Array.isArray(g?.deleted_ids) ? g.deleted_ids : []).slice(-200),
  });
}

function _buildMergedGraph(bundle) {
  const loc = _readLocalGraph();
  const deletedSet = new Set(loc.deleted_ids || []);
  const nodeById = new Map();
  const nodeByName = new Map();
  const addNode = (n) => {
    if (!n) return;
    const name = String(n.name || n.label || '').trim();
    if (!name) return;
    const id = String(n.id || `c_${name.toLowerCase().replace(/\s+/g, '_')}`);
    if (deletedSet.has(id)) return;
    const prev = nodeById.get(id) || nodeByName.get(name.toLowerCase());
    const merged = {
      ...(prev || {}),
      ...n,
      id: prev?.id || id,
      name,
      subject: String(n.subject || prev?.subject || '综合学习').trim() || '综合学习',
      mastery: Number.isFinite(Number(n.mastery)) ? Number(n.mastery) : Number(prev?.mastery || 0),
      status: n.status || prev?.status || 'new',
      source_kind: n.source_kind || prev?.source_kind || (n.note_path ? 'note' : null),
    };
    nodeById.set(merged.id, merged);
    nodeByName.set(name.toLowerCase(), merged);
  };

  const bg = bundle?.graph || {};
  for (const n of Array.isArray(bg.nodes) ? bg.nodes : []) addNode(n);
  for (const n of loc.nodes) addNode(n);

  const edgeKey = (s, t, rel) => `${s}-->${t}::${rel || 'related'}`;
  const edgeMap = new Map();
  const addEdge = (e) => {
    const s = String(e?.source || e?.from || '').trim();
    const t = String(e?.target || e?.to || '').trim();
    if (!s || !t || s === t || deletedSet.has(s) || deletedSet.has(t)) return;
    const rel = String(e.relation || e.type || 'related');
    const k = edgeKey(s, t, rel);
    if (!edgeMap.has(k)) edgeMap.set(k, { id: e.id || `e_${edgeMap.size}`, source: s, target: t, relation: rel, confirmed: e.confirmed !== false });
  };

  for (const e of Array.isArray(bg.links) ? bg.links : Array.isArray(bg.edges) ? bg.edges : []) addEdge(e);
  for (const e of loc.edges) addEdge(e);

  // 将手机本机新建/编辑笔记的双链和 #Tag 自动融入本地知识网，让手机端自生长
  const allNotes = _getMergedNotesAll(bundle);
  for (const note of allNotes) {
    if (!note?.path || /(?:^|\/)_private(?:\/|$)/i.test(note.path)) continue;
    const noteNodeId = `note::${note.path}`;
    const noteSubject = note.subject || (note.folder ? note.folder.split('/')[0] : '未分类');
    if (note.local_only && !nodeById.has(noteNodeId)) {
      addNode({
        id: noteNodeId,
        name: note.title,
        subject: noteSubject,
        kind: 'note',
        source_kind: 'note',
        note_path: note.path,
        tags: note.tags || [],
        mastery: Number(note.frontmatter?.mastery ?? 0.35),
        status: note.frontmatter?.status || 'learning',
        created: note.created || note.updated,
        updated: note.updated,
      });
    }
    const anchor = nodeById.get(noteNodeId) || nodeByName.get(String(note.title || '').toLowerCase());
    if (anchor) {
      for (const lTarget of note.links || []) {
        const hit = nodeByName.get(String(lTarget).toLowerCase());
        if (hit && hit.id !== anchor.id) addEdge({ source: anchor.id, target: hit.id, relation: 'wikilink' });
      }
      for (const tg of note.tags || []) {
        const hit = nodeByName.get(String(tg).toLowerCase());
        if (hit && hit.id !== anchor.id) addEdge({ source: anchor.id, target: hit.id, relation: 'tag' });
      }
    }
  }

  const nodes = [...nodeById.values()];
  const validIds = new Set(nodes.map((n) => n.id));
  const edges = [...edgeMap.values()].filter((e) => validIds.has(e.source) && validIds.has(e.target));
  const subjects = [...new Set(nodes.map((n) => String(n.subject || '').trim()).filter(Boolean))];
  return { nodes, edges, links: edges, subjects };
}

/* ==================== 离线资料商城种子目录（懒加载 + 缓存） ==================== */
let _seedCatalogPromise = null;

function _filterSeedCatalog(rawCat, params) {
  const installedMap = _readNativeJson(LOCAL_STORE_INSTALLED_KEY, {});
  const allItems = Array.isArray(rawCat?.items) ? rawCat.items : Array.isArray(rawCat?.packs) ? rawCat.packs : [];
  const q = String(params.get('q') || '').trim().toLowerCase();
  const kind = String(params.get('kind') || '').trim().toLowerCase();
  const stage = String(params.get('stage') || '').trim().toLowerCase();
  const subject = String(params.get('subject') || '').trim().toLowerCase();
  const difficulty = String(params.get('difficulty') || '').trim().toLowerCase();
  const language = String(params.get('language') || '').trim().toLowerCase();

  const decorated = allItems.map((p) => {
    const inst = installedMap[p.id] || null;
    return {
      ...p,
      installed: Boolean(inst),
      installed_info: inst || undefined,
    };
  });

  const filtered = decorated.filter((p) => {
    if (kind && kind !== 'all' && String(p.kind || '').toLowerCase() !== kind) return false;
    if (stage && String(p.stage || '').toLowerCase() !== stage) return false;
    if (subject && !String(p.subject || '').toLowerCase().includes(subject)) return false;
    if (difficulty && String(p.difficulty || '').toLowerCase() !== difficulty) return false;
    if (language && String(p.language || '').toLowerCase() !== language) return false;
    if (q) {
      const hay = `${p.title || ''} ${p.description || ''} ${p.subject || ''} ${(p.tags || []).join(' ')}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const subjects = [...new Set(decorated.map((p) => p.subject).filter(Boolean))];
  const stages = [...new Set(decorated.map((p) => p.stage).filter(Boolean))];
  const kinds = [...new Set(decorated.map((p) => p.kind).filter(Boolean))];
  return {
    items: filtered,
    packs: filtered,
    filtered_count: filtered.length,
    total_count: decorated.length,
    installed_ids: Object.keys(installedMap),
    facets: rawCat?.facets || { subject: subjects, stage: stages, kind: kinds },
    stats: {
      total_packs: decorated.length,
      installed_packs: Object.keys(installedMap).length,
      offline_seed: true,
    },
    offline_seed: true,
  };
}

async function _loadMobileSeedCatalog() {
  if (typeof window !== 'undefined' && window.__KW_MOBILE_SEED_CATALOG__) {
    return window.__KW_MOBILE_SEED_CATALOG__;
  }
  if (!_seedCatalogPromise) {
    _seedCatalogPromise = (async () => {
      const urls = ['/assets/data/mobile_seed_catalog.json', 'data/mobile_seed_catalog.json', '/data/mobile_seed_catalog.json'];
      for (const u of urls) {
        try {
          const res = await fetch(u, { cache: 'force-cache' });
          if (res.ok) {
            const data = await res.json();
            if (typeof window !== 'undefined') window.__KW_MOBILE_SEED_CATALOG__ = data;
            return data;
          }
        } catch {}
      }
      const fallback = { items: [], facets: {}, offline_seed: true };
      if (typeof window !== 'undefined') window.__KW_MOBILE_SEED_CATALOG__ = fallback;
      return fallback;
    })();
  }
  return await _seedCatalogPromise;
}

/* ==================== 默认内置技能 / 人格 / 习惯 ==================== */
const _DEFAULT_BUILTIN_SKILLS = [
  { id: 'visual', name: '分步白板与交互图解', builtin: 1, enabled: 1, trigger: '白板|图解|示意图|原理图|时间轴', description: '边讲边画可翻页 SVG 互动白板、原理剖面图与可视化复述纠偏' },
  { id: 'socratic', name: '引导式教学（先问再讲）', builtin: 1, enabled: 1, trigger: '引导|启发|提示|别直接给答案', description: '先用提问连接旧知识、单步启发，不一口气倒答案' },
  { id: 'math', name: '数学推导与验算', builtin: 1, enabled: 1, trigger: '公式|定理|积分|矩阵|特征值|证明', description: '分步公式推导、严谨证明与边界验算' },
  { id: 'code', name: '代码讲解与验证', builtin: 1, enabled: 1, trigger: '代码|算法|函数|指针|复杂度|排错', description: '写代码、逐行拆解、排错与复杂度分析' },
  { id: 'quiz_check', name: '出题与错题核对', builtin: 1, enabled: 1, trigger: '出题|刷题|考考我|测验|错题', description: '出变式题或核对答案，点明错因与避坑法' },
  { id: 'summary_outline', name: '总结入库与逻辑链梳理', builtin: 1, enabled: 1, trigger: '总结|梳理|复盘|提纲', description: '梳理本轮因果主线、薄弱点与 Markdown 提纲' },
  { id: 'research', name: '资料精读与溯源', builtin: 1, enabled: 1, trigger: '精读|教材|资料库|出处', description: '对照笔记或参考资料逐段拆解并注明依据' },
  { id: 'exam', name: '考研真题风格', builtin: 1, enabled: 1, trigger: '考研|真题|408|数一|数二', description: '按真题高频考点、常规通法与提速避坑讲解' },
];

const _DEFAULT_BUILTIN_PERSONAS = [
  { id: 'tutor', name: '循序启发导师', builtin: true, description: '从已掌握的前置概念出发，结合直观例子与小步提问循序带学', system_prompt: '从学习者熟悉的前置概念切入，先给直观例子再给定义与推导。' },
  { id: 'assistant', name: '精炼直答助手', builtin: true, description: '结论先行、层次清晰，适合快速查漏补缺与概念辨析', system_prompt: '结论先行，用简洁自然的中文直接回答核心问题。' },
  { id: 'student', name: '费曼求知同伴', builtin: true, description: '认真倾听你的讲解，针对跳步与模糊边界温和追问', system_prompt: '扮演认真好学的同伴，听用户讲解概念并追问隐含前提。' },
  { id: 'quizmaster', name: '专项出题教练', builtin: true, description: '围绕目标考点生成针对性练习题与错因拆解', system_prompt: '围绕当前知识点设计高质量检测题，作答后再给详细解析。' },
];

function _mergedSkills(cached) {
  const custom = _readNativeJson(LOCAL_SKILLS_KEY, []);
  const byId = new Map();
  const base = Array.isArray(cached) && cached.length ? cached : _DEFAULT_BUILTIN_SKILLS;
  for (const s of base) if (s?.id) byId.set(String(s.id), { ...s });
  for (const s of Array.isArray(custom) ? custom : []) {
    if (!s?.id) continue;
    if (s._deleted) {
      byId.delete(String(s.id));
      continue;
    }
    const prev = byId.get(String(s.id));
    byId.set(String(s.id), prev ? { ...prev, ...s } : { ...s, builtin: s.builtin ? 1 : 0 });
  }
  return [...byId.values()];
}

function _mergedPersonas(cached) {
  const custom = _readNativeJson(LOCAL_PERSONAS_KEY, []);
  const byId = new Map();
  const base = Array.isArray(cached) && cached.length ? cached : _DEFAULT_BUILTIN_PERSONAS;
  for (const p of base) if (p?.id) byId.set(String(p.id), { ...p });
  for (const p of Array.isArray(custom) ? custom : []) {
    if (!p?.id) continue;
    if (p._deleted) {
      byId.delete(String(p.id));
      continue;
    }
    const prev = byId.get(String(p.id));
    byId.set(String(p.id), prev ? { ...prev, ...p } : { ...p, builtin: Boolean(p.builtin) });
  }
  return [...byId.values()];
}

function _mergedGoals(bundle) {
  const local = _readNativeJson(LOCAL_GOALS_KEY, null);
  const synced = Array.isArray(bundle?.learn?.goals) ? bundle.learn.goals : [];
  if (!Array.isArray(local)) return synced;
  const byId = new Map();
  for (const g of synced) if (g?.id) byId.set(String(g.id), g);
  for (const g of local) {
    if (!g?.id) continue;
    if (g._deleted) byId.delete(String(g.id));
    else byId.set(String(g.id), g);
  }
  return [...byId.values()];
}

function _mergedParking(bundle) {
  const local = _readNativeJson(LOCAL_PARKING_KEY, null);
  const synced = Array.isArray(bundle?.learn?.parking) ? bundle.learn.parking : [];
  const byId = new Map();
  for (const p of synced) if (p?.id) byId.set(String(p.id), p);
  for (const p of Array.isArray(local) ? local : []) {
    if (!p?.id) continue;
    if (p._deleted) byId.delete(String(p.id));
    else byId.set(String(p.id), p);
  }
  return [...byId.values()].filter((p) => !p.done);
}

function _mergedCards(bundle) {
  const local = _readNativeJson(LOCAL_CARDS_KEY, []);
  const synced = Array.isArray(bundle?.learn?.cards) ? bundle.learn.cards : [];
  const byId = new Map();
  for (const c of synced) if (c?.id) byId.set(String(c.id), c);
  for (const c of Array.isArray(local) ? local : []) if (c?.id) byId.set(String(c.id), { ...(byId.get(String(c.id)) || {}), ...c });
  return [...byId.values()];
}

function _buildDynamicPlan(bundle) {
  const today = _todayIso();
  const saved = _readNativeJson(LOCAL_PLAN_KEY, null);
  if (saved && typeof saved === 'object' && saved.date === today && Array.isArray(saved.blocks)) {
    return saved;
  }
  if (bundle?.learn?.plan && bundle.learn.plan.date === today && Array.isArray(bundle.learn.plan.blocks) && bundle.learn.plan.blocks.length) {
    return bundle.learn.plan;
  }
  const goals = _mergedGoals(bundle).filter((g) => g && g.active !== false && g.active !== 0);
  const nowMs = Date.now();
  const cards = _mergedCards(bundle).filter((c) => !c.due || Date.parse(c.due) <= nowMs + 86400000);
  const wrong = _readNativeJson(LOCAL_WRONG_KEY, []);
  const blocks = [];
  if (cards.length) {
    blocks.push({ kind: 'review', title: `到期闪卡复习 (${Math.min(cards.length, 15)} 张)`, minutes: 15, done: false });
  }
  if (Array.isArray(wrong) && wrong.length) {
    blocks.push({ kind: 'wrong', title: `错题巩固 (${Math.min(wrong.length, 5)} 题)`, minutes: 15, done: false });
  }
  for (const g of goals.slice(0, 3)) {
    blocks.push({ kind: 'study', title: g.title, minutes: Math.min(35, Number(g.daily_minutes || 25)), done: false, goal_id: g.id });
  }
  const minutesTotal = blocks.reduce((acc, b) => acc + Number(b.minutes || 0), 0) || Number(bundle?.learn?.profile?.daily_minutes || 60);
  const doneCnt = blocks.filter((b) => b.done).length;
  return {
    date: today,
    logical_today: today,
    total_minutes: minutesTotal,
    blocks,
    progress: { done: doneCnt, total: blocks.length, ratio: blocks.length ? doneCnt / blocks.length : 0, minutes_total: minutesTotal },
  };
}

function _commitSingleDraft(draft, overrideBody = {}) {
  if (!draft) return { ok: false };
  const kind = String(draft.kind || 'note').toLowerCase();
  const payload = { ...(draft.payload || {}), ...(overrideBody && typeof overrideBody === 'object' ? overrideBody : {}) };
  if (kind === 'card') {
    const front = String(payload.front || draft.title || '').trim();
    const back = String(payload.back || payload.content || '').trim();
    if (front) {
      const nowIso = new Date().toISOString();
      const card = { id: _uid('lcard'), kind: 'concept', ref_id: payload.concept || 'local', front, back: back || '（待补充）', due: nowIso, created: nowIso };
      const cards = _readNativeJson(LOCAL_CARDS_KEY, []);
      _writeNativeJson(LOCAL_CARDS_KEY, [card, ...(Array.isArray(cards) ? cards : [])].slice(0, 300));
      return { ok: true, kind: 'card', item: card };
    }
  } else if (kind === 'question') {
    const sets = _readNativeJson(LOCAL_SETS_KEY, []);
    const arr = Array.isArray(sets) ? [...sets] : [];
    const targetName = String(payload.set_name || payload.subject || '草稿归档题集').trim();
    let setIdx = arr.findIndex((s) => s?.name === targetName);
    const qObj = {
      id: _uid('lq'),
      stem: String(payload.stem || payload.question || draft.title || '').trim(),
      qtype: payload.qtype || (Array.isArray(payload.options) && payload.options.length ? 'choice' : 'short'),
      options: Array.isArray(payload.options) ? payload.options : [],
      answer: String(payload.answer ?? payload.answer_text ?? '').trim(),
      explanation: String(payload.explanation || '').trim(),
      concepts: Array.isArray(payload.concepts) ? payload.concepts : payload.concept ? [payload.concept] : [],
      created: new Date().toISOString(),
    };
    if (setIdx >= 0) {
      qObj.set_id = arr[setIdx].id;
      const qs = [...(arr[setIdx].questions || []), qObj];
      arr[setIdx] = { ...arr[setIdx], questions: qs, count: qs.length, question_count: qs.length, updated: new Date().toISOString() };
    } else {
      const sid = _uid('lset');
      qObj.set_id = sid;
      arr.unshift({ id: sid, name: targetName, source: 'draft_commit', created: new Date().toISOString(), updated: new Date().toISOString(), questions: [qObj], count: 1, question_count: 1 });
    }
    _writeNativeJson(LOCAL_SETS_KEY, arr.slice(0, 80));
    return { ok: true, kind: 'question', item: qObj };
  } else if (kind === 'graph_patch') {
    const g = _readLocalGraph();
    const ops = Array.isArray(payload.ops) ? payload.ops : Array.isArray(payload.patches) ? payload.patches : [];
    for (const op of ops) {
      if (!op || typeof op !== 'object') continue;
      if (op.type === 'add_concept' || op.action === 'add_concept' || op.name) {
        const name = String(op.name || op.concept || '').trim();
        if (!name) continue;
        if (!g.nodes.some((n) => String(n.name || '').toLowerCase() === name.toLowerCase())) {
          g.nodes.push({
            id: _uid('lc'),
            name,
            subject: String(op.subject || payload.subject || '综合学习').trim(),
            summary: String(op.summary || '').trim(),
            mastery: Number(op.mastery || 0.2),
            status: op.status || 'learning',
            created: new Date().toISOString(),
          });
        }
      }
      if (op.source && op.target) {
        g.edges.push({ id: _uid('le'), source: String(op.source), target: String(op.target), relation: op.relation || 'related', confirmed: true });
      }
    }
    _writeLocalGraph(g);
    return { ok: true, kind: 'graph_patch', applied: ops.length };
  } else {
    const rawTitle = String(payload.title || draft.title || '学习笔记').trim().replace(/[\\/:*?"<>|]/g, '_').slice(0, 80) || '学习笔记';
    const folder = String(payload.folder || payload.subject || '').trim().replace(/^\/+|\/+$/g, '');
    const finalPath = String(payload.path || (folder ? `${folder}/${rawTitle}.md` : `${rawTitle}.md`)).trim();
    const content = String(payload.content || payload.markdown || `# ${rawTitle}\n\n`);
    const rec = _upsertLocalNoteRec(finalPath, content, { title: rawTitle, subject: payload.subject || folder, _opType: 'create' });
    return { ok: true, kind: 'note', path: rec?.path || finalPath, note: rec };
  }
  return { ok: true, kind };
}

/* ==================== 写路由分发器（严格对齐 FastAPI OpenAPI 静态表 + 动态参数路由） ==================== */
function _renameOrMoveNoteLocal(b, bundle) {
  const oldPath = String(b.old_path || b.src || b.path || b.old || '').trim();
  let newPath = String(b.new_path || b.dst || b.target || b.new || '').trim();
  if (!newPath && (b.folder !== undefined || b.new_title || b.title)) {
    const oldTitle = oldPath.split('/').pop().replace(/\.md$/i, '');
    const nextTitle = String(b.new_title || b.title || oldTitle).trim().replace(/[\\/:*?"<>|]/g, '_');
    const nextFolder = String(b.folder ?? (oldPath.includes('/') ? oldPath.slice(0, oldPath.lastIndexOf('/')) : '')).trim().replace(/^\/+|\/+$/g, '');
    newPath = nextFolder ? `${nextFolder}/${nextTitle}.md` : `${nextTitle}.md`;
  }
  if (!oldPath || !newPath) return undefined;
  if (!/\.md$/i.test(newPath)) newPath += '.md';
  const all = _getMergedNotesAll(bundle);
  const hit = all.find((n) => n.path === oldPath);
  if (!hit) return { ok: false, error: 'note_not_found' };
  const oldStem = oldPath.split('/').pop().replace(/\.md$/i, '');
  const oldTitle = hit.title || oldStem;
  const newTitle = newPath.split('/').pop().replace(/\.md$/i, '');
  const rec = _upsertLocalNoteRec(newPath, hit.content, { title: newTitle, created: hit.created, _opType: 'rename', _oldPath: oldPath });
  if (oldPath !== newPath) _markNoteDeleted(oldPath);
  let updatedLinks = _rewriteWikilinksAcrossNotes(oldStem, newTitle, all.filter((n) => n.path !== oldPath));
  if (oldTitle && oldTitle !== oldStem) {
    updatedLinks += _rewriteWikilinksAcrossNotes(oldTitle, newTitle, _getMergedNotesAll(bundle).filter((n) => n.path !== newPath));
  }
  return { ok: true, old_path: oldPath, new_path: newPath, path: newPath, note: rec, backlinks_updated: updatedLinks };
}

function _adjustOrPinPlanLocal(b, bundle) {
  const plan = _buildDynamicPlan(bundle);
  if (b.pinned !== undefined) plan.pinned = b.pinned;
  if (b.action === 'promote_drawer' && b.target) {
    plan.blocks = [{ kind: 'study', title: String(b.target), minutes: 20, done: false }, ...(plan.blocks || [])];
  }
  _writeNativeJson(LOCAL_PLAN_KEY, plan);
  return { ok: true, plan };
}

const _LOCAL_WRITE_HANDLERS = {
  'POST /api/notes/create': ({ b }) => {
    const rawPath = String(b.path || '').trim().replace(/^\/+/, '');
    const pathStem = rawPath ? rawPath.split('/').pop().replace(/\.md$/i, '') : '';
    const title = String(b.title || b.name || pathStem || '未命名笔记').trim().replace(/[\\/:*?"<>|]/g, '_').slice(0, 80) || '未命名笔记';
    const folder = String(b.folder || (rawPath.includes('/') ? rawPath.slice(0, rawPath.lastIndexOf('/')) : '')).trim().replace(/^\/+|\/+$/g, '');
    const finalPath = rawPath || (folder ? `${folder}/${title}.md` : `${title}.md`);
    const content = String(b.content ?? `# ${title}\n\n`);
    const rec = _upsertLocalNoteRec(finalPath, content, { title, subject: b.subject || folder, _opType: 'create' });
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_note_create', path: finalPath });
    return { ...rec, links: rec.links || [], backlinks: [] };
  },
  'PUT /api/notes/write': ({ b }) => {
    const targetPath = String(b.path || '').trim();
    if (!targetPath) return undefined;
    const content = String(b.content ?? '');
    const rec = _upsertLocalNoteRec(targetPath, content, { _opType: 'write' });
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_note_write', path: targetPath });
    return { ok: true, ...rec, links: rec.links || [], backlinks: [] };
  },
  'POST /api/notes/append': ({ b, bundle }) => {
    const targetPath = String(b.path || '').trim();
    if (!targetPath) return undefined;
    const all = _getMergedNotesAll(bundle);
    const hit = all.find((n) => n.path === targetPath);
    const addText = String(b.content || b.text || b.append || '');
    const merged = hit ? `${hit.content.replace(/\s+$/, '')}\n\n${addText}` : addText;
    const rec = _upsertLocalNoteRec(targetPath, merged, { title: hit?.title, created: hit?.created, _opType: 'append' });
    return { ok: true, ...rec };
  },
  'DELETE /api/notes': ({ b, params }) => {
    const targetPath = String(params.get('path') || b.path || '').trim();
    if (!targetPath) return undefined;
    _markNoteDeleted(targetPath);
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_note_delete', path: targetPath });
    return { ok: true, deleted: targetPath };
  },
  'POST /api/notes/rename': ({ b, bundle }) => _renameOrMoveNoteLocal(b, bundle),
  'POST /api/notes/move': ({ b, bundle }) => _renameOrMoveNoteLocal(b, bundle),
  'PATCH /api/notes/frontmatter': ({ b, bundle }) => {
    const targetPath = String(b.path || '').trim();
    if (!targetPath) return undefined;
    const all = _getMergedNotesAll(bundle);
    const hit = all.find((n) => n.path === targetPath);
    if (!hit) return undefined;
    const nextFm = { ...(hit.frontmatter || {}), ...(b.updates || b.frontmatter || {}) };
    if (b.tags !== undefined) nextFm.tags = b.tags;
    if (b.subject !== undefined) nextFm.subject = b.subject;
    const nextContent = _serializeFrontmatter(nextFm, hit.body);
    const rec = _upsertLocalNoteRec(targetPath, nextContent, { title: hit.title, created: hit.created, _opType: 'write' });
    return { ok: true, ...rec };
  },
  'POST /api/notes/review': ({ b, bundle }) => {
    const targetPath = String(b.path || '').trim();
    if (!targetPath) return undefined;
    const all = _getMergedNotesAll(bundle);
    const hit = all.find((n) => n.path === targetPath);
    if (!hit) return { ok: true, path: targetPath };
    const nextFm = { ...(hit.frontmatter || {}) };
    if (b.mastery_state) nextFm.status = b.mastery_state;
    if (b.mastery !== undefined) nextFm.mastery = Number(b.mastery);
    else if (b.mastery_state === 'mastered') nextFm.mastery = 0.92;
    else if (b.mastery_state === 'learning') nextFm.mastery = 0.45;
    if (b.days !== undefined) {
      const nextDue = new Date(Date.now() + Math.max(1, Number(b.days) || 3) * 86400000).toISOString().slice(0, 10);
      nextFm.next_review = nextDue;
    }
    const nextContent = _serializeFrontmatter(nextFm, hit.body);
    const rec = _upsertLocalNoteRec(targetPath, nextContent, { title: hit.title, created: hit.created, _opType: 'write' });
    recordLocalActivityMinutes(2, { kind: 'review', title: hit.title });
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_note_review', path: targetPath });
    return { ok: true, ...rec, frontmatter: nextFm };
  },
  'POST /api/notes/folders': ({ b }) => {
    const folder = String(b.folder || b.name || '').trim().replace(/^\/+|\/+$/g, '');
    if (!folder) return { ok: false };
    _ensureLocalFolder(folder);
    return { ok: true, folder, folders: _readNativeJson(LOCAL_FOLDERS_KEY, []) };
  },
  'POST /api/notes/folders/rename': ({ b, bundle }) => {
    const oldF = String(b.old || b.old_folder || b.from || '').trim().replace(/^\/+|\/+$/g, '');
    const newF = String(b.new || b.new_folder || b.to || '').trim().replace(/^\/+|\/+$/g, '');
    if (!oldF || !newF) return { ok: false };
    const all = _getMergedNotesAll(bundle);
    const pathMap = {};
    for (const n of all) {
      if (n.path === oldF || n.path.startsWith(`${oldF}/`)) {
        const dst = `${newF}${n.path.slice(oldF.length)}`;
        const nextFm = { ...(n.frontmatter || {}) };
        if (!nextFm.subject || nextFm.subject === oldF) nextFm.subject = newF.split('/')[0];
        const nextContent = _serializeFrontmatter(nextFm, n.body);
        _upsertLocalNoteRec(dst, nextContent, { title: n.title, created: n.created, _opType: 'rename', _oldPath: n.path });
        _markNoteDeleted(n.path);
        pathMap[n.path] = dst;
      }
    }
    const folders = _readNativeJson(LOCAL_FOLDERS_KEY, []);
    const nextFolders = [...new Set([...(Array.isArray(folders) ? folders : []).map((f) => (f === oldF || f.startsWith(`${oldF}/`) ? `${newF}${f.slice(oldF.length)}` : f)), newF])].sort();
    _writeNativeJson(LOCAL_FOLDERS_KEY, nextFolders);
    return { ok: true, old: oldF, new: newF, moved: Object.keys(pathMap).length, path_map: pathMap };
  },
  'DELETE /api/notes/folders': ({ b, params, bundle }) => {
    const folder = String(params.get('folder') || b.folder || '').trim().replace(/^\/+|\/+$/g, '');
    const mode = String(params.get('mode') || b.mode || 'empty_only');
    if (!folder) return { ok: false };
    const all = _getMergedNotesAll(bundle);
    const inside = all.filter((n) => n.path.startsWith(`${folder}/`));
    if (mode === 'empty_only' && inside.length) {
      return { ok: false, error: 'folder_not_empty', count: inside.length };
    }
    for (const n of inside) {
      if (mode === 'move_root' || mode === 'flatten') {
        const baseName = n.path.split('/').pop();
        _upsertLocalNoteRec(baseName, n.content, { title: n.title, created: n.created, _opType: 'rename', _oldPath: n.path });
        _markNoteDeleted(n.path);
      } else {
        _markNoteDeleted(n.path);
      }
    }
    const folders = _readNativeJson(LOCAL_FOLDERS_KEY, []);
    _writeNativeJson(LOCAL_FOLDERS_KEY, (Array.isArray(folders) ? folders : []).filter((f) => f !== folder && !f.startsWith(`${folder}/`)));
    return { ok: true, folder, mode, affected: inside.length };
  },
  'POST /api/notes/organize-plan': ({ b, bundle }) => {
    const onlyRoot = Boolean(b.only_root);
    const all = _getMergedNotesAll(bundle);
    const moves = [];
    for (const n of all) {
      const p = String(n?.path || '');
      if (!p || p.startsWith('_')) continue;
      const inRoot = !p.includes('/');
      if (onlyRoot && !inRoot) continue;
      if (inRoot) {
        const folder = String(n.subject || (Array.isArray(n.tags) && n.tags[0] ? String(n.tags[0]).split('/')[0] : '') || '').trim();
        if (folder && folder !== '未分类') {
          moves.push({ path: p, title: n.title || p, target_folder: folder, reason: '按笔记学科或首标签归入对应目录' });
        }
      }
    }
    return { ok: true, total_notes: all.length, moves, count: moves.length, offline_local: true };
  },
  'POST /api/notes/organize-apply': ({ b, bundle }) => {
    const moves = Array.isArray(b.moves) ? b.moves : [];
    let moved = 0;
    for (const m of moves) {
      const oldP = String(m?.path || '').trim();
      const targetF = String(m?.target_folder || '').trim().replace(/^\/+|\/+$/g, '');
      if (!oldP) continue;
      const baseName = oldP.split('/').pop();
      const newP = targetF ? `${targetF}/${baseName}` : baseName;
      if (newP === oldP) continue;
      const res = _renameOrMoveNoteLocal({ old: oldP, new: newP }, bundle);
      if (res?.ok) moved += 1;
    }
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_organize_apply', moved });
    return { ok: true, moved, skipped: Math.max(0, moves.length - moved) };
  },
  'POST /api/notes/ai-audit': ({ bundle }) => {
    const all = _getMergedNotesAll(bundle);
    const rootLoose = all.filter((n) => n?.path && !String(n.path).includes('/') && !String(n.path).startsWith('_'));
    const untagged = all.filter((n) => !Array.isArray(n?.tags) || n.tags.length === 0);
    return {
      ok: true,
      offline_local: true,
      total_notes: all.length,
      broken_links: [],
      unlinked_mentions: [],
      noisy_tags: [],
      duplicate_notes: [],
      empty_folders: [],
      nested_single_folders: [],
      root_loose_count: rootLoose.length,
      untagged_count: untagged.length,
      suggestions: [],
    };
  },
  'POST /api/notes/ai-apply': () => ({ ok: true, applied: 0, offline_local: true }),
  'POST /api/notes/import': async ({ b, rawBody }) => {
    const fd = typeof FormData !== 'undefined' && rawBody instanceof FormData ? rawBody : null;
    if (!fd) {
      return { ok: true, imported_notes: 0, copied_assets: 0, skipped: 0, notes: [] };
    }
    const targetFolder = String(fd.get('target_folder') || b.target_folder || '').trim().replace(/^\/+|\/+$/g, '');
    const rawFiles = fd.getAll('files');
    const relPaths = fd.getAll('rel_paths').map((x) => String(x || ''));
    const imported = [];
    let skipped = 0;
    for (let i = 0; i < rawFiles.length; i++) {
      const f = rawFiles[i];
      if (!f || typeof f.text !== 'function') {
        skipped += 1;
        continue;
      }
      const rawName = String(relPaths[i] || f.webkitRelativePath || f.name || `导入笔记_${i + 1}.md`)
        .replace(/\\/g, '/')
        .replace(/^\/+/, '');
      if (!/\.(md|markdown|txt|csv|json)$/i.test(rawName)) {
        skipped += 1;
        continue;
      }
      const text = await f.text();
      const mdPath = /\.(md|markdown)$/i.test(rawName) ? rawName : `${rawName.replace(/\.[^.]+$/, '')}.md`;
      const finalPath = targetFolder && !mdPath.startsWith(`${targetFolder}/`) ? `${targetFolder}/${mdPath}` : mdPath;
      const stem = finalPath.split('/').pop().replace(/\.md$/i, '');
      const content = /\.(md|markdown)$/i.test(rawName) ? text : `# ${stem}\n\n\`\`\`\n${text}\n\`\`\`\n`;
      const rec = _upsertLocalNoteRec(finalPath, content, { title: stem, subject: targetFolder || finalPath.split('/')[0], _opType: 'create' });
      imported.push(rec?.path || finalPath);
    }
    if (imported.length) {
      _dispatchLocalEvent('kw:learning-updated', { source: 'local_note_import', count: imported.length });
    }
    return {
      ok: true,
      imported_notes: imported.length,
      copied_assets: 0,
      skipped,
      notes: imported,
      offline_local: true,
    };
  },
  'POST /api/graph/concepts/event-by-name': ({ b, bundle, nowIso }) => {
    const cname = String(b.concept_name || b.name || '').trim();
    if (!cname) return { ok: false, matched: false };
    const g = _readLocalGraph();
    const merged = _buildMergedGraph(bundle).nodes;
    let idx = g.nodes.findIndex((n) => String(n?.name || '').toLowerCase() === cname.toLowerCase());
    if (idx < 0) {
      const hit = merged.find((n) => String(n?.name || '').toLowerCase() === cname.toLowerCase());
      if (!hit) return { ok: true, matched: false };
      g.nodes.unshift({ ...hit, updated: nowIso });
      idx = 0;
    }
    if (b.mastery !== undefined) g.nodes[idx].mastery = Math.max(0, Math.min(1, Number(b.mastery) || 0));
    if (b.status) g.nodes[idx].status = String(b.status);
    g.nodes[idx].updated = nowIso;
    _writeLocalGraph(g);
    return { ok: true, matched: true, concept: g.nodes[idx] };
  },
  'POST /api/graph/suggest-tags': ({ b, bundle }) => {
    const targetPath = String(b.path || '').trim();
    const all = _getMergedNotesAll(bundle);
    const hit = all.find((n) => n.path === targetPath);
    const existing = new Set((hit?.tags || []).map((t) => String(t).toLowerCase()));
    const pool = new Map();
    for (const n of all) {
      for (const tg of n.tags || []) {
        const clean = String(tg || '').trim();
        if (clean && !existing.has(clean.toLowerCase())) {
          pool.set(clean, (pool.get(clean) || 0) + 1);
        }
      }
    }
    const tags = [...pool.entries()]
      .sort((a, b2) => b2[1] - a[1])
      .slice(0, 6)
      .map(([tag]) => tag);
    return { ok: true, tags, suggested: tags };
  },
  'POST /api/store/downloads/clear': () => ({ ok: true, cleared: 0 }),
  'PUT /api/harness/settings': ({ b }) => {
    const cur = _readNativeJson('kw_local_harness_settings_v1', {});
    const next = { ...(cur && typeof cur === 'object' ? cur : {}), ...b };
    _writeNativeJson('kw_local_harness_settings_v1', next);
    return { ok: true, ...next };
  },
  'PUT /api/system/budget': ({ b }) => {
    const cur = _readNativeJson('kw_local_budget_v1', {});
    const next = { ...(cur && typeof cur === 'object' ? cur : {}), ...b };
    _writeNativeJson('kw_local_budget_v1', next);
    return { ok: true, ...next };
  },
  'POST /api/graph/concepts': ({ b, nowIso }) => {
    const name = String(b.name || '').trim();
    if (!name) return undefined;
    const g = _readLocalGraph();
    const rec = {
      id: b.id || _uid('lc'),
      name,
      subject: String(b.subject || '综合学习').trim() || '综合学习',
      summary: String(b.summary || '').trim(),
      status: b.status || 'learning',
      mastery: Number.isFinite(Number(b.mastery)) ? Number(b.mastery) : 0.2,
      note_path: b.note_path || '',
      created: nowIso,
      updated: nowIso,
    };
    g.nodes = [rec, ...g.nodes.filter((n) => n.id !== rec.id)];
    g.deleted_ids = g.deleted_ids.filter((id) => id !== rec.id);
    _writeLocalGraph(g);
    return rec;
  },
  'POST /api/graph/links': ({ b, nowIso }) => {
    const source = String(b.source || b.from || '').trim();
    const target = String(b.target || b.to || '').trim();
    if (!source || !target || source === target) return { ok: false };
    const g = _readLocalGraph();
    const edge = { id: _uid('le'), source, target, relation: b.relation || b.type || 'related', confirmed: true, created: nowIso };
    g.edges.push(edge);
    _writeLocalGraph(g);
    return edge;
  },
  'POST /api/graph/patches/apply': ({ b }) => _commitSingleDraft({ kind: 'graph_patch', payload: b }),
  'POST /api/graph/sync-sources': ({ bundle }) => {
    const merged = _buildMergedGraph(bundle);
    return { ok: true, synced: merged.nodes.length, nodes: merged.nodes.length, edges: merged.edges.length };
  },
  'POST /api/harness/skills': ({ b, nowIso }) => {
    const name = String(b.name || '').trim();
    if (!name) return undefined;
    const list = _readNativeJson(LOCAL_SKILLS_KEY, []);
    const rec = {
      id: b.id || _uid('lsk'),
      name,
      description: String(b.description || '').trim(),
      trigger: String(b.trigger || b.triggers || '').trim(),
      instructions: String(b.instructions || b.prompt || b.content || '').trim(),
      enabled: b.enabled === 0 || b.enabled === false ? 0 : 1,
      builtin: 0,
      origin: 'user',
      updated: nowIso,
    };
    _writeNativeJson(LOCAL_SKILLS_KEY, [rec, ...(Array.isArray(list) ? list.filter((x) => x?.id !== rec.id) : [])]);
    return rec;
  },
  'POST /api/harness/personas': ({ b, nowIso }) => {
    const name = String(b.name || '').trim();
    if (!name) return undefined;
    const list = _readNativeJson(LOCAL_PERSONAS_KEY, []);
    const rec = {
      id: b.id || _uid('lper'),
      name,
      description: String(b.description || '').trim(),
      system_prompt: String(b.system_prompt || b.prompt || '').trim(),
      builtin: false,
      updated: nowIso,
    };
    _writeNativeJson(LOCAL_PERSONAS_KEY, [rec, ...(Array.isArray(list) ? list.filter((x) => x?.id !== rec.id) : [])]);
    return rec;
  },
  'PUT /api/learn/profile': ({ b, bundle }) => {
    const cur = _readNativeJson(LOCAL_PROFILE_KEY, bundle?.learn?.profile || { name: '学习者', daily_minutes: 60, prefs: {} });
    const next = {
      ...cur,
      ...b,
      prefs: { ...(cur?.prefs || {}), ...(b.prefs || {}) },
    };
    if (Array.isArray(b.prefs?.custom_rules)) {
      _writeNativeJson(LOCAL_LEARN_RULES_KEY, b.prefs.custom_rules);
    }
    _writeNativeJson(LOCAL_PROFILE_KEY, next);
    return next;
  },
  'POST /api/learn/habits/adapt': ({ b, nowIso }) => {
    const rules = _readNativeJson(LOCAL_LEARN_RULES_KEY, []);
    const arr = Array.isArray(rules) ? [...rules] : [];
    if (b.text) {
      arr.unshift({
        id: _uid('hr'),
        subject: String(b.subject || 'global').trim() || 'global',
        category: String(b.category || '专属习惯').trim(),
        text: String(b.text).trim(),
        enabled: true,
        origin: 'manual',
        pinned: Boolean(b.pinned),
        updated_at: nowIso,
      });
      _writeNativeJson(LOCAL_LEARN_RULES_KEY, arr);
    }
    return { ok: true, rules: arr };
  },
  'POST /api/learn/habits/dedupe': () => {
    const rules = _readNativeJson(LOCAL_LEARN_RULES_KEY, []);
    const seen = new Set();
    const deduped = (Array.isArray(rules) ? rules : []).filter((r) => {
      const k = `${String(r?.subject || 'global').toLowerCase()}::${String(r?.text || '').trim().toLowerCase()}`;
      if (!r?.text || seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    _writeNativeJson(LOCAL_LEARN_RULES_KEY, deduped);
    return { ok: true, removed: Math.max(0, (rules?.length || 0) - deduped.length), rules: deduped };
  },
  'PUT /api/learn/profile-summary/markdown': ({ b, nowIso }) => {
    const md = String(b.markdown || '').trim();
    const rec = { markdown: md, is_user_edited: !b.reset_to_auto, updated_at: nowIso };
    _writeNativeJson(LOCAL_MEMORY_MD_KEY, rec);
    return { ok: true, ...rec };
  },
  'POST /api/learn/profile-summary/update': ({ b, nowIso }) => {
    const cur = _readNativeJson(LOCAL_MEMORY_MD_KEY, { markdown: '' });
    const instr = String(b.instruction || '').trim();
    const nextMd = b.markdown !== undefined
      ? String(b.markdown)
      : cur.markdown
        ? `${cur.markdown.trim()}\n\n- ${instr}`
        : `# 我的学习画像\n\n- ${instr}`;
    const rec = { markdown: nextMd.trim(), is_user_edited: true, updated_at: nowIso };
    _writeNativeJson(LOCAL_MEMORY_MD_KEY, rec);
    return { ok: true, ...rec };
  },
  'POST /api/learn/goals': ({ b, nowIso }) => {
    const title = String(b.title || '').trim();
    if (!title) return undefined;
    const g = {
      id: b.id || _uid('lgoal'),
      title,
      target_date: b.target_date || null,
      daily_minutes: Number(b.daily_minutes || 60),
      concepts: Array.isArray(b.concepts) ? b.concepts : [],
      active: b.active === 0 || b.active === false ? 0 : 1,
      created: nowIso,
      updated: nowIso,
    };
    const arr = _readNativeJson(LOCAL_GOALS_KEY, []);
    _writeNativeJson(LOCAL_GOALS_KEY, [g, ...(Array.isArray(arr) ? arr.filter((x) => x?.id !== g.id) : [])]);
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_goal_create' });
    return g;
  },
  'POST /api/learn/parking': ({ b, nowIso }) => {
    const text = String(b.question || b.text || b.title || '').trim();
    if (!text) return undefined;
    const item = { id: _uid('lpk'), question: text, topic: b.topic || '', done: 0, created: nowIso };
    const arr = _readNativeJson(LOCAL_PARKING_KEY, []);
    _writeNativeJson(LOCAL_PARKING_KEY, [item, ...(Array.isArray(arr) ? arr : [])].slice(0, 120));
    return item;
  },
  'POST /api/learn/plan/complete': ({ b, bundle }) => {
    const plan = _buildDynamicPlan(bundle);
    const idx = Number(b.index);
    if (Number.isInteger(idx) && idx >= 0 && Array.isArray(plan.blocks) && plan.blocks[idx]) {
      const done = b.done !== undefined ? Boolean(b.done) : !plan.blocks[idx].done;
      plan.blocks[idx] = { ...plan.blocks[idx], done };
      if (done) recordLocalActivityMinutes(plan.blocks[idx].minutes || 15, { kind: 'study', title: plan.blocks[idx].title });
      const doneCnt = plan.blocks.filter((x) => x.done).length;
      plan.progress = {
        done: doneCnt,
        total: plan.blocks.length,
        ratio: plan.blocks.length ? doneCnt / plan.blocks.length : 0,
        minutes_total: plan.blocks.reduce((a, x) => a + Number(x.minutes || 0), 0),
      };
      _writeNativeJson(LOCAL_PLAN_KEY, plan);
    }
    return plan;
  },
  'POST /api/learn/plan/pin': ({ b, bundle }) => _adjustOrPinPlanLocal(b, bundle),
  'POST /api/learn/plan/adjust': ({ b, bundle }) => _adjustOrPinPlanLocal(b, bundle),
  'POST /api/learn/cards': ({ b, nowIso }) => {
    const front = String(b.front || '').trim();
    if (!front) return undefined;
    const rec = {
      id: _uid('lcard'),
      kind: b.kind || 'concept',
      ref_id: b.ref_id || 'local',
      front,
      back: String(b.back || '').trim() || '（待补充）',
      due: nowIso,
      created: nowIso,
      stability: 0,
      difficulty: 0,
      reps: 0,
      lapses: 0,
    };
    const arr = _readNativeJson(LOCAL_CARDS_KEY, []);
    _writeNativeJson(LOCAL_CARDS_KEY, [rec, ...(Array.isArray(arr) ? arr : [])].slice(0, 300));
    return rec;
  },
  'POST /api/learn/drafts': ({ b, nowIso }) => {
    const rawItems = Array.isArray(b.items) ? b.items : [b];
    const existing = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    const arr = Array.isArray(existing) ? existing : [];
    const created = [];
    for (let i = 0; i < rawItems.length; i++) {
      const it = rawItems[i];
      if (!it || typeof it !== 'object') continue;
      const rec = {
        id: _uid(`ldr${i}`),
        kind: it.kind || 'note',
        status: 'pending',
        title: String(it.title || it.payload?.title || it.payload?.front || '学习草稿').slice(0, 80),
        source_type: it.source_type || 'chat_message',
        source_ref: it.source_ref || '',
        source_label: it.source_label || '手机本机草稿',
        created: nowIso,
        payload: it.payload || {},
      };
      arr.unshift(rec);
      created.push(rec);
    }
    _writeNativeJson(LOCAL_DRAFTS_KEY, arr.slice(0, 120));
    _dispatchLocalEvent('kw:drafts-changed', { count: arr.filter((d) => d?.status === 'pending').length });
    _dispatchLocalEvent('kw:draft-status-changed', { count: arr.filter((d) => d?.status === 'pending').length });
    return { ok: true, items: created, created: created.length };
  },
  'POST /api/learn/drafts/commit-all': ({ b, nowIso }) => {
    const existing = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    const arr = Array.isArray(existing) ? [...existing] : [];
    const filterIds = Array.isArray(b.ids) && b.ids.length ? new Set(b.ids.map(String)) : null;
    const results = [];
    for (let i = 0; i < arr.length; i++) {
      const d = arr[i];
      if (!d || d.status !== 'pending') continue;
      if (filterIds && !filterIds.has(String(d.id))) continue;
      results.push(_commitSingleDraft(d));
      arr[i] = { ...d, status: 'committed', committed_at: nowIso };
    }
    _writeNativeJson(LOCAL_DRAFTS_KEY, arr);
    _dispatchLocalEvent('kw:drafts-changed', { count: arr.filter((d) => d?.status === 'pending').length });
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_drafts_commit_all' });
    return { ok: true, committed: results.length, results };
  },
  'POST /api/learn/drafts/discard-batch': ({ b }) => {
    const existing = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    const filterIds = new Set((Array.isArray(b.ids) ? b.ids : []).map(String));
    const arr = (Array.isArray(existing) ? existing : []).filter((d) => !filterIds.has(String(d?.id)));
    _writeNativeJson(LOCAL_DRAFTS_KEY, arr);
    _dispatchLocalEvent('kw:drafts-changed', { count: arr.filter((d) => d?.status === 'pending').length });
    return { ok: true, discarded: filterIds.size };
  },
  'PUT /api/system/preferences': ({ b }) => {
    const cur = _readNativeJson(LOCAL_PREFS_KEY, {});
    const merged = {
      ...cur,
      ...b,
      profile: { ...(cur.profile || {}), ...(b.profile || {}) },
      appearance: { ...(cur.appearance || {}), ...(b.appearance || {}) },
      interaction: { ...(cur.interaction || {}), ...(b.interaction || {}) },
      privacy: { ...(cur.privacy || {}), ...(b.privacy || {}) },
      teaching_style: { ...(cur.teaching_style || {}), ...(b.teaching_style || {}) },
    };
    _writeNativeJson(LOCAL_PREFS_KEY, merged);
    return merged;
  },
  'PUT /api/learn/sprint-config': ({ b }) => {
    const cur = _readNativeJson(LOCAL_PREFS_KEY, {});
    const next = { ...cur, sprint_config: { ...(cur.sprint_config || {}), ...b } };
    _writeNativeJson(LOCAL_PREFS_KEY, next);
    return next.sprint_config;
  },
};

function _handleLocalWrite(method, pathname, params, body, bundle) {
  const b = body && typeof body === 'object' ? body : {};
  const nowIso = new Date().toISOString();
  const normPath = pathname
    .replace(/^\/api\/notes\/delete$/, '/api/notes')
    .replace(/^\/api\/graph\/edges$/, '/api/graph/links')
    .replace(/^\/api\/graph\/curate\/apply$/, '/api/graph/patches/apply');
  const normMethod = normPath.endsWith('/folders/rename') && method === 'PUT' ? 'POST' : method;
  const staticFn = _LOCAL_WRITE_HANDLERS[`${normMethod} ${normPath}`];
  if (staticFn) return staticFn({ b, params, bundle, nowIso, rawBody: body });

  // 动态路径写路由
  const conceptMasteryM = normPath.match(/^\/api\/graph\/concepts\/([^/]+)\/mastery$/);
  if (method === 'PUT' && conceptMasteryM) {
    const cid = decodeURIComponent(conceptMasteryM[1]);
    const g = _readLocalGraph();
    const mVal = b.mastery != null ? Math.max(0, Math.min(1, Number(b.mastery))) : b.status === 'mastered' ? 0.92 : 0.4;
    const stVal = b.status || (mVal >= 0.8 ? 'mastered' : mVal > 0 ? 'learning' : 'new');
    const idx = g.nodes.findIndex((n) => String(n.id) === cid);
    if (idx >= 0) {
      g.nodes[idx] = { ...g.nodes[idx], mastery: mVal, status: stVal, updated: nowIso };
    } else {
      const merged = _buildMergedGraph(bundle).nodes.find((n) => String(n.id) === cid);
      g.nodes.unshift({ ...(merged || { id: cid, name: cid }), mastery: mVal, status: stVal, updated: nowIso });
    }
    _writeLocalGraph(g);
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_mastery', concept_id: cid });
    return { ok: true, id: cid, mastery: mVal, status: stVal };
  }
  const conceptIdM = normPath.match(/^\/api\/graph\/concepts\/([^/]+)$/);
  if (conceptIdM) {
    const cid = decodeURIComponent(conceptIdM[1]);
    const g = _readLocalGraph();
    if (method === 'PUT') {
      const idx = g.nodes.findIndex((n) => String(n.id) === cid);
      const base = idx >= 0 ? g.nodes[idx] : _buildMergedGraph(bundle).nodes.find((n) => String(n.id) === cid) || { id: cid, name: b.name || cid };
      const updated = { ...base, ...b, id: cid, updated: nowIso };
      if (idx >= 0) g.nodes[idx] = updated;
      else g.nodes.unshift(updated);
      _writeLocalGraph(g);
      return updated;
    }
    if (method === 'DELETE') {
      g.nodes = g.nodes.filter((n) => String(n.id) !== cid);
      g.edges = g.edges.filter((e) => String(e.source) !== cid && String(e.target) !== cid);
      if (!g.deleted_ids.includes(cid)) g.deleted_ids.push(cid);
      _writeLocalGraph(g);
      return { ok: true, deleted: cid };
    }
  }
  const skillIdM = normPath.match(/^\/api\/harness\/skills\/([^/]+)$/);
  if (skillIdM) {
    const sid = decodeURIComponent(skillIdM[1]);
    const list = _readNativeJson(LOCAL_SKILLS_KEY, []);
    const arr = Array.isArray(list) ? [...list] : [];
    const idx = arr.findIndex((x) => String(x?.id) === sid);
    if (method === 'PUT') {
      const next = { ...(idx >= 0 ? arr[idx] : { id: sid }), ...b, id: sid, updated: nowIso };
      if (idx >= 0) arr[idx] = next;
      else arr.unshift(next);
      _writeNativeJson(LOCAL_SKILLS_KEY, arr);
      return next;
    }
    if (method === 'DELETE') {
      const next = arr.filter((x) => String(x?.id) !== sid);
      next.push({ id: sid, _deleted: true });
      _writeNativeJson(LOCAL_SKILLS_KEY, next);
      return { ok: true, deleted: sid };
    }
  }
  const personaIdM = normPath.match(/^\/api\/harness\/personas\/([^/]+)$/);
  if (personaIdM) {
    const pid = decodeURIComponent(personaIdM[1]);
    const list = _readNativeJson(LOCAL_PERSONAS_KEY, []);
    const arr = Array.isArray(list) ? [...list] : [];
    const idx = arr.findIndex((x) => String(x?.id) === pid);
    if (method === 'PUT') {
      const next = { ...(idx >= 0 ? arr[idx] : { id: pid }), ...b, id: pid, updated: nowIso };
      if (idx >= 0) arr[idx] = next;
      else arr.unshift(next);
      _writeNativeJson(LOCAL_PERSONAS_KEY, arr);
      return next;
    }
    if (method === 'DELETE') {
      const next = arr.filter((x) => String(x?.id) !== pid);
      next.push({ id: pid, _deleted: true });
      _writeNativeJson(LOCAL_PERSONAS_KEY, next);
      return { ok: true, deleted: pid };
    }
  }
  const pluginToggleM = normPath.match(/^\/api\/harness\/plugins\/([^/]+)\/toggle$/);
  if (method === 'PUT' && pluginToggleM) {
    const pid = decodeURIComponent(pluginToggleM[1]);
    const st = _readNativeJson(LOCAL_PLUGINS_KEY, {});
    st[pid] = Boolean(b.enabled);
    _writeNativeJson(LOCAL_PLUGINS_KEY, st);
    return { ok: true, id: pid, enabled: st[pid] };
  }
  if (method === 'POST' && /^\/api\/memory\/(?:[^/]+\/ingest|items)$/.test(normPath)) {
    const content = String(b.content || b.text || '').trim();
    if (!content) return { ok: false };
    const list = _readNativeJson(LOCAL_MEMORIES_KEY, []);
    const rec = { id: _uid('lmem'), kind: b.kind || 'fact', key: b.key || content.slice(0, 24), content, created: nowIso, updated: nowIso };
    _writeNativeJson(LOCAL_MEMORIES_KEY, [rec, ...(Array.isArray(list) ? list : [])].slice(0, 200));
    return { ok: true, item: rec, id: rec.id };
  }
  const memItemM = normPath.match(/^\/api\/memory\/(?:[^/]+\/)?items\/([^/]+)$/);
  if (memItemM) {
    const mid = decodeURIComponent(memItemM[1]);
    const list = _readNativeJson(LOCAL_MEMORIES_KEY, []);
    const arr = Array.isArray(list) ? [...list] : [];
    const idx = arr.findIndex((m) => String(m?.id) === mid);
    if (method === 'PUT') {
      const next = { ...(idx >= 0 ? arr[idx] : { id: mid }), ...b, id: mid, updated: nowIso };
      if (idx >= 0) arr[idx] = next;
      else arr.unshift(next);
      _writeNativeJson(LOCAL_MEMORIES_KEY, arr);
      return next;
    }
    if (method === 'DELETE') {
      const next = arr.filter((m) => String(m?.id) !== mid);
      next.push({ id: mid, _deleted: true });
      _writeNativeJson(LOCAL_MEMORIES_KEY, next);
      return { ok: true, deleted: mid };
    }
  }
  const goalIdM = normPath.match(/^\/api\/learn\/goals\/([^/]+)$/);
  if (goalIdM) {
    const gid = decodeURIComponent(goalIdM[1]);
    const arr = _readNativeJson(LOCAL_GOALS_KEY, []);
    const list = Array.isArray(arr) ? [...arr] : [];
    const idx = list.findIndex((x) => String(x?.id) === gid);
    if (method === 'PUT') {
      const base = idx >= 0 ? list[idx] : _mergedGoals(bundle).find((x) => String(x?.id) === gid) || { id: gid };
      const next = { ...base, ...b, id: gid, updated: nowIso };
      if (idx >= 0) list[idx] = next;
      else list.unshift(next);
      _writeNativeJson(LOCAL_GOALS_KEY, list);
      _dispatchLocalEvent('kw:learning-updated', { source: 'local_goal_update' });
      return next;
    }
    if (method === 'DELETE') {
      const next = list.filter((x) => String(x?.id) !== gid);
      next.push({ id: gid, _deleted: true });
      _writeNativeJson(LOCAL_GOALS_KEY, next);
      _dispatchLocalEvent('kw:learning-updated', { source: 'local_goal_delete' });
      return { ok: true, deleted: gid };
    }
  }
  const parkDoneM = normPath.match(/^\/api\/learn\/parking\/([^/]+)\/done$/);
  if (method === 'PUT' && parkDoneM) {
    const pid = decodeURIComponent(parkDoneM[1]);
    const arr = _readNativeJson(LOCAL_PARKING_KEY, []);
    const list = Array.isArray(arr) ? [...arr] : [];
    const idx = list.findIndex((p) => String(p?.id) === pid);
    if (idx >= 0) list[idx] = { ...list[idx], done: 1, updated: nowIso };
    else list.unshift({ id: pid, done: 1, updated: nowIso });
    _writeNativeJson(LOCAL_PARKING_KEY, list);
    return { ok: true, id: pid, done: 1 };
  }
  const parkIdM = normPath.match(/^\/api\/learn\/parking\/([^/]+)$/);
  if (parkIdM) {
    const pid = decodeURIComponent(parkIdM[1]);
    const arr = _readNativeJson(LOCAL_PARKING_KEY, []);
    const list = Array.isArray(arr) ? [...arr] : [];
    const idx = list.findIndex((p) => String(p?.id) === pid);
    if (method === 'PUT') {
      const next = { ...(idx >= 0 ? list[idx] : { id: pid }), ...b, id: pid, updated: nowIso };
      if (idx >= 0) list[idx] = next;
      else list.unshift(next);
      _writeNativeJson(LOCAL_PARKING_KEY, list);
      return next;
    }
    if (method === 'DELETE') {
      const next = list.filter((p) => String(p?.id) !== pid);
      next.push({ id: pid, _deleted: true });
      _writeNativeJson(LOCAL_PARKING_KEY, next);
      return { ok: true, deleted: pid };
    }
  }
  const cardRevM = normPath.match(/^\/api\/learn\/cards\/([^/]+)\/review$/);
  if (method === 'POST' && cardRevM) {
    const cid = decodeURIComponent(cardRevM[1]);
    const rating = Number(b.rating || 3);
    const allCards = _mergedCards(bundle);
    const hit = allCards.find((c) => String(c.id) === cid) || { id: cid };
    const step = computeFsrs45Step(hit, rating);
    const updatedCard = { ...hit, ...step };
    const localCards = _readNativeJson(LOCAL_CARDS_KEY, []);
    const nextCards = [updatedCard, ...(Array.isArray(localCards) ? localCards.filter((c) => String(c?.id) !== cid) : [])].slice(0, 300);
    _writeNativeJson(LOCAL_CARDS_KEY, nextCards);
    recordLocalActivityMinutes(2, { kind: 'review', title: hit.front || '闪卡复习' });
    if (hit.ref_id && hit.ref_id !== 'local') {
      const g = _readLocalGraph();
      const ci = g.nodes.findIndex((n) => String(n.id) === String(hit.ref_id) || String(n.name) === String(hit.ref_id));
      if (ci >= 0) {
        const delta = rating === 1 ? -0.08 : rating === 2 ? 0.04 : rating === 3 ? 0.1 : 0.16;
        const nm = Math.max(0.05, Math.min(1, Number(g.nodes[ci].mastery || 0.2) + delta));
        g.nodes[ci] = { ...g.nodes[ci], mastery: Number(nm.toFixed(3)), status: nm >= 0.8 ? 'mastered' : 'learning', updated: nowIso };
        _writeLocalGraph(g);
      }
    }
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_card_review', card_id: cid });
    return { ok: true, card: updatedCard, ...step };
  }
  const draftCommitM = normPath.match(/^\/api\/learn\/drafts\/([^/]+)\/commit$/);
  if (method === 'POST' && draftCommitM) {
    const did = decodeURIComponent(draftCommitM[1]);
    const existing = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    const arr = Array.isArray(existing) ? [...existing] : [];
    const idx = arr.findIndex((d) => String(d?.id) === did);
    if (idx < 0) return { ok: false, error: 'draft_not_found' };
    const res = _commitSingleDraft(arr[idx], b);
    arr[idx] = { ...arr[idx], status: 'committed', committed_at: nowIso };
    _writeNativeJson(LOCAL_DRAFTS_KEY, arr);
    _dispatchLocalEvent('kw:drafts-changed', { count: arr.filter((d) => d?.status === 'pending').length });
    _dispatchLocalEvent('kw:learning-updated', { source: 'local_draft_commit' });
    return res;
  }
  const draftIdM = normPath.match(/^\/api\/learn\/drafts\/([^/]+)$/);
  if (draftIdM) {
    const did = decodeURIComponent(draftIdM[1]);
    const existing = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    const arr = Array.isArray(existing) ? [...existing] : [];
    const idx = arr.findIndex((d) => String(d?.id) === did);
    if (method === 'PUT' && idx >= 0) {
      arr[idx] = {
        ...arr[idx],
        ...(b.title !== undefined ? { title: b.title } : {}),
        payload: { ...(arr[idx].payload || {}), ...(b.payload || b) },
        updated: nowIso,
      };
      _writeNativeJson(LOCAL_DRAFTS_KEY, arr);
      return arr[idx];
    }
    if (method === 'DELETE') {
      const next = arr.filter((d) => String(d?.id) !== did);
      _writeNativeJson(LOCAL_DRAFTS_KEY, next);
      _dispatchLocalEvent('kw:drafts-changed', { count: next.filter((d) => d?.status === 'pending').length });
      return { ok: true, deleted: did };
    }
  }
  const storePackInstallM = normPath.match(/^\/api\/store\/packs\/([^/]+)\/install$/);
  if (storePackInstallM) {
    const packId = decodeURIComponent(storePackInstallM[1]);
    if (method === 'DELETE') {
      const inst = _readNativeJson(LOCAL_STORE_INSTALLED_KEY, {});
      delete inst[packId];
      _writeNativeJson(LOCAL_STORE_INSTALLED_KEY, inst);
      return { ok: true, removed: packId };
    }
    if (method === 'POST') {
      return _loadMobileSeedCatalog().then((cat) => {
        const all = Array.isArray(cat?.items) ? cat.items : Array.isArray(cat?.packs) ? cat.packs : [];
        const pack = all.find((p) => String(p?.id) === packId);
        if (!pack) return { ok: false, error: 'pack_not_found' };
        const isDoc = ['notes', 'worksheet', 'reference'].includes(String(pack.kind || '').toLowerCase());
        const inst = _readNativeJson(LOCAL_STORE_INSTALLED_KEY, {});
        if (isDoc) {
          const docs = Array.isArray(pack.sample_docs) ? pack.sample_docs : Array.isArray(pack.items) ? pack.items : [];
          let imported = 0;
          for (const doc of docs) {
            const title = String(doc?.title || pack.title || '学习资料').trim().replace(/[\\/:*?"<>|]/g, '_');
            const folder = String(pack.subject || '资料商城').trim();
            _upsertLocalNoteRec(`${folder}/${title}.md`, String(doc?.content || doc?.text || `# ${title}\n\n${pack.description || ''}`), { title, subject: folder, _opType: 'create' });
            imported += 1;
          }
          if (!imported) {
            const folder = String(pack.subject || '资料商城').trim();
            const title = String(pack.title || packId).replace(/[\\/:*?"<>|]/g, '_');
            _upsertLocalNoteRec(`${folder}/${title}.md`, `# ${pack.title}\n\n${pack.description || ''}\n`, { title, subject: folder, _opType: 'create' });
            imported = 1;
          }
          inst[packId] = { installed_at: nowIso, target_type: 'kb', target_name: pack.title, imported };
          _writeNativeJson(LOCAL_STORE_INSTALLED_KEY, inst);
          return { ok: true, target_type: 'kb', target_name: pack.title, imported, inserted: imported, skipped: 0 };
        }
        const qs = Array.isArray(pack.sample_questions) ? pack.sample_questions : Array.isArray(pack.questions) ? pack.questions : [];
        const sets = _readNativeJson(LOCAL_SETS_KEY, []);
        const sid = `seed_${packId}`;
        const normQs = qs.map((q, idx) => ({
          id: `${sid}_q${idx}`,
          set_id: sid,
          stem: String(q.stem || q.question || '').trim(),
          qtype: q.qtype || (Array.isArray(q.options) && q.options.length ? 'choice' : 'short'),
          options: Array.isArray(q.options) ? q.options : [],
          answer: String(q.answer ?? '').trim(),
          explanation: String(q.explanation || '').trim(),
          concepts: Array.isArray(q.concepts) ? q.concepts : [],
        })).filter((q) => q.stem);
        const newSet = {
          id: sid,
          name: pack.title || packId,
          source: 'store_seed',
          description: pack.description || '',
          created: nowIso,
          updated: nowIso,
          questions: normQs,
          count: normQs.length,
          question_count: normQs.length,
        };
        const nextSets = [newSet, ...(Array.isArray(sets) ? sets.filter((s) => String(s?.id) !== sid) : [])].slice(0, 80);
        _writeNativeJson(LOCAL_SETS_KEY, nextSets);
        inst[packId] = { installed_at: nowIso, target_type: 'set', target_id: sid, target_name: pack.title, imported: normQs.length };
        _writeNativeJson(LOCAL_STORE_INSTALLED_KEY, inst);
        return { ok: true, target_type: 'set', target_id: sid, target_name: pack.title, imported: normQs.length, inserted: normQs.length, skipped: 0 };
      });
    }
  }

  return undefined;
}

export function synthesizeOfflineFallback(method, path, { cacheGet, mergeUserPreferencesLww, body = undefined }) {
  const [pathname, qs = ''] = String(path || '').split('?');
  const params = new URLSearchParams(qs);
  const bundle = readSyncedBundleSync();

  // 独立手机端安全本地写入
  if (method !== 'GET') {
    return _handleLocalWrite(method, pathname, params, body, bundle);
  }

  const cached = cacheGet(path);
  const localSets = _readNativeJson(LOCAL_SETS_KEY, []);
  const localWrong = _readNativeJson(LOCAL_WRONG_KEY, []);
  const allNotes = _getMergedNotesAll(bundle);
  const mergedCards = _mergedCards(bundle);

  // -------- 系统偏好与个人档案 --------
  if (pathname === '/api/system/preferences') {
    const localP = _readNativeJson(LOCAL_PREFS_KEY, {});
    return mergeUserPreferencesLww(localP, bundle?.user_preferences || {}, { learnProfile: bundle?.learn?.profile });
  }
  if (pathname === '/api/learn/profile') {
    const locProf = _readNativeJson(LOCAL_PROFILE_KEY, null);
    const rules = _readNativeJson(LOCAL_LEARN_RULES_KEY, null);
    const base = locProf || bundle?.learn?.profile || cached || { name: '学习者', daily_minutes: 60, prefs: {} };
    return {
      ...base,
      prefs: {
        ...(base?.prefs || {}),
        ...(Array.isArray(rules) ? { custom_rules: rules } : {}),
      },
    };
  }
  if (pathname === '/api/learn/profile-summary') {
    const mem = _readNativeJson(LOCAL_MEMORY_MD_KEY, null);
    if (mem && typeof mem.markdown === 'string') return { ...mem, ok: true };
    const memNote = (bundle?.notes || []).find((n) => n && (n.is_memory || /memory\.md$/i.test(String(n.path || ''))));
    return { ok: true, markdown: String(memNote?.content || memNote?.body || ''), is_user_edited: false, updated_at: memNote?.updated || '' };
  }
  if (pathname === '/api/learn/habits/subjects') {
    const rules = _readNativeJson(LOCAL_LEARN_RULES_KEY, []);
    const g = _buildMergedGraph(bundle);
    const subjs = [...new Set([...(g.subjects || []), ...(Array.isArray(rules) ? rules.map((r) => r?.subject).filter((s) => s && s !== 'global') : [])])];
    return { subjects: subjs };
  }

  // -------- 资料商城离线种子目录 --------
  if (pathname === '/api/store/catalog') {
    if (typeof window !== 'undefined' && window.__KW_MOBILE_SEED_CATALOG__) {
      return _filterSeedCatalog(window.__KW_MOBILE_SEED_CATALOG__, params);
    }
    return _loadMobileSeedCatalog().then((cat) => _filterSeedCatalog(cat, params));
  }
  if (pathname === '/api/store/packs/upgrade-status') {
    return { pending_upgrades: [], up_to_date: true, offline_seed: true };
  }
  if (pathname === '/api/store/downloads') {
    return { jobs: [], active_count: 0 };
  }
  const storePackDetailM = pathname.match(/^\/api\/store\/packs\/([^/]+)$/);
  if (storePackDetailM) {
    const pid = decodeURIComponent(storePackDetailM[1]);
    return _loadMobileSeedCatalog().then((cat) => {
      const all = Array.isArray(cat?.items) ? cat.items : Array.isArray(cat?.packs) ? cat.packs : [];
      return all.find((p) => String(p?.id) === pid) || { id: pid, title: pid, items: [] };
    });
  }

  // -------- 笔记读 / 列表 / 文件夹 / 索引 / 双链 / 标签 / 全文搜索 --------
  if (pathname === '/api/notes/list') {
    return allNotes.map((n) => ({
      path: n.path,
      title: n.title,
      folder: n.folder,
      subject: n.subject,
      updated: n.updated || '',
      created: n.created || '',
      size: n.size || 0,
      tags: n.tags || [],
      local_only: Boolean(n.local_only),
      offline_synced: Boolean(n.offline_synced),
    }));
  }
  if (pathname === '/api/notes/read') {
    const target = params.get('path') || '';
    const hit = allNotes.find((n) => n.path === target);
    if (hit) {
      const bl = _computeNoteBacklinks(hit, allNotes);
      return {
        path: hit.path,
        title: hit.title,
        content: hit.content,
        body: hit.body,
        frontmatter: hit.frontmatter,
        subject: hit.subject,
        tags: hit.tags,
        updated: hit.updated || '',
        created: hit.created || '',
        links: bl.outlinks,
        backlinks: bl.backlinks,
        local_only: Boolean(hit.local_only),
        offline_synced: Boolean(hit.offline_synced),
      };
    }
  }
  if (pathname === '/api/notes/backlinks') {
    const target = params.get('path') || '';
    const hit = allNotes.find((n) => n.path === target);
    return hit ? _computeNoteBacklinks(hit, allNotes) : { backlinks: [], unlinked: [], outlinks: [] };
  }
  if (pathname === '/api/notes/folders') {
    const folders = new Set(_readNativeJson(LOCAL_FOLDERS_KEY, []));
    for (const n of allNotes) {
      if (n.folder) folders.add(n.folder);
    }
    return { folders: [...folders].filter(Boolean).sort() };
  }
  if (pathname === '/api/notes/index') {
    const tagMap = new Map();
    const headings = {};
    const allHeadings = [];
    for (const n of allNotes) {
      for (const tg of n.tags || []) {
        if (!tagMap.has(tg)) tagMap.set(tg, []);
        tagMap.get(tg).push({ path: n.path, title: n.title });
      }
      if (Array.isArray(n.headings) && n.headings.length) {
        headings[n.path] = n.headings;
        for (const h of n.headings) allHeadings.push({ path: n.path, title: n.title, ...h });
      }
    }
    const tags = [...tagMap.entries()]
      .map(([tag, notesList]) => ({ tag, count: notesList.length, notes: notesList }))
      .sort((a, b) => b.count - a.count);
    return { tags, headings, all_headings: allHeadings.slice(0, 300), heading_links: [] };
  }
  if (pathname === '/api/notes/by-tag') {
    const qTag = String(params.get('tag') || '').replace(/^#+/, '').trim().toLowerCase();
    const matched = allNotes
      .filter((n) => (n.tags || []).some((t) => String(t).toLowerCase() === qTag))
      .map((n) => ({ path: n.path, title: n.title, tags: n.tags, updated: n.updated, excerpt: String(n.body || '').slice(0, 140) }));
    return { tag: params.get('tag') || '', notes: matched, items: matched, count: matched.length, subtags: [] };
  }
  if (pathname === '/api/notes/search') {
    const q = String(params.get('q') || '').trim().toLowerCase();
    const lim = Math.max(1, Math.min(50, Number(params.get('limit') || 20)));
    if (!q) return { query: '', results: [] };
    const terms = q.split(/\s+/).filter(Boolean);
    const hits = [];
    for (const n of allNotes) {
      const tl = String(n.title || '').toLowerCase();
      const bl = String(n.body || '').toLowerCase();
      const tagStr = (n.tags || []).join(' ').toLowerCase();
      let score = 0;
      if (tl.includes(q)) score += 12;
      if (bl.includes(q)) score += 8;
      for (const tk of terms) {
        if (tl.includes(tk)) score += 5;
        if (tagStr.includes(tk)) score += 4;
        if (bl.includes(tk)) score += 2;
      }
      if (score > 0) {
        const idx = bl.indexOf(terms[0] || q);
        const start = idx > 40 ? idx - 40 : 0;
        hits.push({
          path: n.path,
          title: n.title,
          subject: n.subject,
          tags: n.tags,
          score,
          snippet: String(n.body || '').slice(start, start + 180),
        });
      }
    }
    hits.sort((a, b) => b.score - a.score);
    return { query: params.get('q') || '', results: hits.slice(0, lim) };
  }

  // -------- 知识网读 --------
  if (pathname === '/api/graph') {
    return _buildMergedGraph(bundle);
  }
  if (pathname === '/api/graph/concepts') {
    return _buildMergedGraph(bundle).nodes;
  }
  if (pathname === '/api/graph/tags') {
    const counts = new Map();
    for (const n of allNotes) for (const tg of n.tags || []) counts.set(tg, (counts.get(tg) || 0) + 1);
    return { tags: [...counts.entries()].map(([tag, count]) => ({ tag, count })).sort((a, b) => b.count - a.count) };
  }
  if (pathname === '/api/graph/for-note') {
    const targetPath = params.get('path') || '';
    const g = _buildMergedGraph(bundle);
    const focusIds = new Set(g.nodes.filter((n) => n.note_path === targetPath || n.id === `note::${targetPath}`).map((n) => n.id));
    const relEdges = g.edges.filter((e) => focusIds.has(e.source) || focusIds.has(e.target));
    for (const e of relEdges) {
      focusIds.add(e.source);
      focusIds.add(e.target);
    }
    return { nodes: g.nodes.filter((n) => focusIds.has(n.id)), links: relEdges };
  }
  if (pathname === '/api/graph/path') {
    const target = params.get('target') || '';
    const g = _buildMergedGraph(bundle);
    const hit = g.nodes.find((n) => String(n.id) === target || String(n.name) === target);
    return { target, nodes: hit ? [hit] : [], steps: hit ? [hit] : [] };
  }
  if (pathname === '/api/graph/insights') {
    return [];
  }
  if (pathname === '/api/graph/health') {
    const g = _buildMergedGraph(bundle);
    return {
      ok: true,
      concept_count: (g.nodes || []).length,
      link_count: (g.edges || []).length,
      orphan_count: 0,
      unconfirmed_links: 0,
      offline_local: true,
    };
  }
  if (pathname === '/api/graph/summaries') {
    return [];
  }
  if (pathname === '/api/graph/confusable-pairs') {
    return { experimental: true, pairs: [] };
  }
  if (pathname === '/api/media/capabilities') {
    return cached || {
      ffmpeg: false,
      yt_dlp: false,
      whisper_local: false,
      cloud_asr: false,
      offline_local: true,
    };
  }
  if (pathname === '/api/media/lessons') {
    return Array.isArray(cached) ? cached : cached?.lessons ? cached : [];
  }

  // -------- 草稿 / 题集 / 错题 / 闪卡 / 目标 / 停车场 / 计划 / 月历 / 周报 --------
  if (pathname === '/api/learn/question-banks') {
    return cached || { banks: [] };
  }
  if (pathname === '/api/learn/drafts') {
    const drafts = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    const st = params.get('status') || 'pending';
    return Array.isArray(drafts) ? drafts.filter((d) => d && (!st || d.status === st)) : [];
  }
  const singleDraftM = pathname.match(/^\/api\/learn\/drafts\/([^/]+)$/);
  if (singleDraftM) {
    const did = decodeURIComponent(singleDraftM[1]);
    const drafts = _readNativeJson(LOCAL_DRAFTS_KEY, []);
    return (Array.isArray(drafts) ? drafts : []).find((d) => String(d?.id) === did) || null;
  }
  if (pathname === '/api/learn/sets') {
    const syncedSets = Array.isArray(bundle?.learn?.question_sets) ? bundle.learn.question_sets : [];
    const byId = new Map();
    for (const s of syncedSets) if (s?.id) byId.set(String(s.id), s);
    for (const s of Array.isArray(localSets) ? localSets : []) {
      if (s?.id) byId.set(String(s.id), { ...s, count: Number(s.count ?? s.questions?.length ?? 0), question_count: Number(s.question_count ?? s.questions?.length ?? 0) });
    }
    return [...byId.values()];
  }
  const singleSetMatch = pathname.match(/^\/api\/learn\/sets\/([^/]+)$/);
  if (singleSetMatch) {
    const sid = decodeURIComponent(singleSetMatch[1]);
    const localHit = (Array.isArray(localSets) ? localSets : []).find((s) => String(s?.id) === sid);
    if (localHit) return localHit;
    const syncedHit = (Array.isArray(bundle?.learn?.question_sets) ? bundle.learn.question_sets : []).find((s) => String(s?.id) === sid);
    if (syncedHit) {
      const qsList = (Array.isArray(bundle?.learn?.questions) ? bundle.learn.questions : []).filter((q) => String(q.set_id) === sid);
      return { ...syncedHit, questions: qsList };
    }
  }
  if (pathname === '/api/learn/questions') {
    const sid = params.get('set_id');
    const syncedQs = Array.isArray(bundle?.learn?.questions) ? bundle.learn.questions : [];
    const localQs = (Array.isArray(localSets) ? localSets : []).flatMap((s) => (Array.isArray(s?.questions) ? s.questions : []));
    const merged = [...localQs, ...syncedQs];
    return sid ? merged.filter((q) => String(q.set_id) === String(sid)) : merged;
  }
  if (pathname === '/api/learn/wrong') {
    const syncedW = Array.isArray(bundle?.learn?.wrong_book) ? bundle.learn.wrong_book : [];
    const byQid = new Map();
    for (const w of syncedW) if (w?.question_id) byQid.set(String(w.question_id), w);
    for (const w of Array.isArray(localWrong) ? localWrong : []) if (w?.question_id) byQid.set(String(w.question_id), w);
    return [...byQid.values()];
  }
  if (pathname === '/api/learn/cards/due') {
    const lim = Number(params.get('limit') || 50) || 50;
    const nowMs = Date.now();
    const due = mergedCards.filter((c) => !c.due || Date.parse(c.due) <= nowMs + 15 * 60 * 1000);
    return due.slice(0, lim);
  }
  if (pathname === '/api/learn/due') {
    const nowMs = Date.now();
    const due = mergedCards.filter((c) => !c.due || Date.parse(c.due) <= nowMs + 15 * 60 * 1000);
    return { cards: due, count: due.length };
  }
  if (pathname === '/api/learn/goals') {
    return _mergedGoals(bundle);
  }
  if (pathname === '/api/learn/parking') {
    return _mergedParking(bundle);
  }
  if (pathname === '/api/learn/plan') {
    return _buildDynamicPlan(bundle);
  }
  if (pathname === '/api/learn/calendar') {
    const rawMonth = String(params.get('month') || _todayIso().slice(0, 7)).trim();
    const mMatch = rawMonth.match(/^(\d{4})-(\d{2})$/);
    const nowD = new Date();
    const y = mMatch ? Number(mMatch[1]) : nowD.getFullYear();
    const m = mMatch && Number(mMatch[2]) >= 1 && Number(mMatch[2]) <= 12 ? Number(mMatch[2]) : nowD.getMonth() + 1;
    const month = `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}`;
    const daysInMonth = new Date(y, m, 0).getDate();
    const act = _readNativeJson(LOCAL_ACTIVITY_KEY, {});
    const noteCntByDay = new Map();
    for (const n of allNotes) {
      const p = String(n?.path || '');
      if (!p || p.startsWith('_private') || p.includes('_memory')) continue;
      const dStr = String(n?.updated || n?.created || '').slice(0, 10);
      if (dStr.startsWith(month)) noteCntByDay.set(dStr, (noteCntByDay.get(dStr) || 0) + 1);
    }
    const days = [];
    let activeDays = 0;
    let totalMinutes = 0;
    for (let day = 1; day <= daysInMonth; day++) {
      const iso = `${month}-${String(day).padStart(2, '0')}`;
      const rec = act && typeof act === 'object' ? act[iso] : null;
      const rCnt = Number(rec?.reviews || 0);
      const aCnt = Number(rec?.attempts || 0);
      const nCnt = noteCntByDay.get(iso) || 0;
      let mins = Number(rec?.minutes || 0);
      if (mins === 0 && nCnt > 0) mins = 5;
      const level = mins <= 0 ? 0 : mins < 15 ? 1 : mins < 35 ? 2 : mins < 60 ? 3 : 4;
      if (mins > 0) {
        activeDays += 1;
        totalMinutes += mins;
      }
      days.push({
        date: iso,
        minutes: mins,
        chat_minutes: 0,
        activity_minutes: mins,
        reviews: rCnt,
        attempts: aCnt,
        level,
        counts: { sessions: 0, reviews: rCnt, attempts: aCnt, notes: nCnt },
      });
    }
    return { month, year: y, month_num: m, logical_today: _todayIso(), days, active_days: activeDays, total_minutes: totalMinutes };
  }
  const dayLedgerM = pathname.match(/^\/api\/learn\/day\/([^/]+)$/);
  if (dayLedgerM) {
    const iso = decodeURIComponent(dayLedgerM[1]);
    const act = _readNativeJson(LOCAL_ACTIVITY_KEY, {});
    const rec = act && typeof act === 'object' ? act[iso] : null;
    const dayNotes = allNotes
      .filter((n) => {
        const p = String(n?.path || '');
        if (!p || p.startsWith('_private') || p.includes('_memory')) return false;
        return String(n?.updated || n?.created || '').slice(0, 10) === iso;
      })
      .slice(0, 8)
      .map((n) => ({ path: n.path, title: n.title || n.path }));
    const rCnt = Number(rec?.reviews || 0);
    const aCnt = Number(rec?.attempts || 0);
    let mins = Number(rec?.minutes || 0);
    if (mins === 0 && dayNotes.length > 0) mins = 5;
    return {
      date: iso,
      minutes: mins,
      chat_minutes: 0,
      activity_minutes: mins,
      plan_minutes: 0,
      sessions: [],
      concepts: [],
      reviews: { total: rCnt, good: rCnt, again: 0, items: [] },
      attempts: { total: aCnt, correct: 0, wrong: 0, items: [] },
      notes: dayNotes,
      is_empty: mins === 0 && dayNotes.length === 0 && rCnt === 0 && aCnt === 0,
    };
  }
  if (pathname === '/api/learn/report') {
    const act = _readNativeJson(LOCAL_ACTIVITY_KEY, {});
    const daily = Object.values(act || {})
      .filter((d) => d && typeof d === 'object' && d.date)
      .sort((a, b) => String(a?.date || '').localeCompare(String(b?.date || '')))
      .slice(-14);
    const totalMins = daily.reduce((acc, d) => acc + Number(d?.minutes || 0), 0);
    const totalRevs = daily.reduce((acc, d) => acc + Number(d?.reviews || 0), 0);
    const totalAtts = daily.reduce((acc, d) => acc + Number(d?.attempts || 0), 0);
    const baseRep = bundle?.learn?.report && typeof bundle.learn.report === 'object' ? bundle.learn.report : {};
    return {
      minutes: totalMins || Number(baseRep.minutes || 0),
      attempts: totalAtts || Number(baseRep.attempts || 0),
      correct: Number(baseRep.correct || 0),
      accuracy: baseRep.accuracy ?? null,
      reviews: totalRevs || Number(baseRep.reviews || 0),
      review_again: Number(baseRep.review_again || 0),
      wrong: { active: Array.isArray(localWrong) ? localWrong.length : (bundle?.learn?.wrong_book || []).length, graduated: 0, new_this_week: 0 },
      causes: baseRep.causes && typeof baseRep.causes === 'object' ? baseRep.causes : {},
      concepts: baseRep.concepts && typeof baseRep.concepts === 'object' ? baseRep.concepts : {},
      daily: daily.length ? daily : Array.isArray(baseRep.daily) ? baseRep.daily : [],
      suggestions: Array.isArray(baseRep.suggestions) ? baseRep.suggestions : [],
    };
  }
  if (pathname === '/api/learn/recommendations') {
    const r = Array.isArray(bundle?.learn?.recommendations) ? bundle.learn.recommendations : Array.isArray(cached) ? cached : [];
    return r;
  }
  if (pathname === '/api/learn/cross-insights') return [];
  if (pathname === '/api/learn/extensions') return [];
  if (pathname === '/api/learn/prereq-diagnostics') {
    return { anchor: null, nodes: [], red_nodes: [], yellow_nodes: [], green_nodes: [], proposed_nodes: [], gaps: [], items: [] };
  }
  if (pathname === '/api/learn/bandit') {
    return cached || { strategies: {} };
  }
  if (pathname === '/api/learn/profile/snapshots') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/kb/embed-status') {
    return cached || { active: false, pending: 0, embedded: 0, total: 0 };
  }
  if (pathname === '/api/harness/commands') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/harness/templates') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/harness/settings') {
    return _readNativeJson('kw_local_harness_settings_v1', cached || { max_tool_steps: 8, strict_citations: false });
  }
  if (pathname === '/api/harness/protocols') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/harness/hooks') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/harness/traces') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/system/models') {
    return Array.isArray(cached) ? cached : [];
  }
  if (pathname === '/api/system/budget') {
    return _readNativeJson('kw_local_budget_v1', cached || {
      subscription_daily_call_limit: 0,
      subscription_daily_token_limit: 0,
      payg_daily_usd_limit: 0,
      aux_daily_call_limit: 0,
      aux_use_paid_model: true,
      price_table: {},
    });
  }
  if (pathname === '/api/system/usage') {
    return cached || { today: { calls: 0, tokens_in: 0, tokens_out: 0, cost_usd: 0 }, by_model: [], daily: [] };
  }
  if (pathname === '/api/system/about') {
    return cached || { name: 'KnowWeave', cn_name: '知络', version: '0.4.1', offline_local: true };
  }
  if (pathname === '/api/system/stack') {
    return cached || { ok: true, version: '0.4.1', offline_local: true, capabilities: {} };
  }

  // -------- Harness 技能 / 人格 / 插件 / 工具 / 记忆 --------
  if (pathname === '/api/harness/skills') {
    return _mergedSkills(cached);
  }
  if (pathname === '/api/harness/personas') {
    return _mergedPersonas(cached);
  }
  if (pathname === '/api/harness/plugins') {
    const st = _readNativeJson(LOCAL_PLUGINS_KEY, {});
    const base = cached || [
      { id: 'knowledge-logic-dag', name: '知识逻辑链画布', version: '2.1.0', author: '知络内置', builtin: true, enabled: true, symbol: '⑂', description: '随每轮对话自动提炼关键逻辑节点，支持展开详细推导链与跨会话分支关联。', manifest: { ui_mount: 'chat_logic_dag' } },
      { id: 'vault-linker', name: '双链笔记归档', version: '1.4.0', author: '知络内置', builtin: true, enabled: true, symbol: '⊞', description: '将对话中的重要推导一键沉淀为结构化笔记并自动关联既有概念。', manifest: {} },
      { id: 'fsrs-flashcard', name: '间隔复习记忆卡', version: '1.3.0', author: '知络内置', builtin: true, enabled: true, symbol: '⧖', description: '按遗忘曲线安排每日到期记忆卡与薄弱点抽背复习。', manifest: {} },
      { id: 'feynman-coach', name: '费曼复述对练', version: '1.2.0', author: '知络内置', builtin: true, enabled: true, symbol: '⇄', description: '由你主讲概念核心逻辑，AI 扮演求知同伴追问隐含条件与边界反例。', manifest: {} },
    ];
    return base.map((p) => (st[p.id] !== undefined ? { ...p, enabled: Boolean(st[p.id]) } : p));
  }
  if (pathname === '/api/harness/tools') {
    return cached || [
      { name: 'search_notes', category: '本地笔记检索', builtin: true, policy: 'auto', description: '在已保存的学习笔记与同步资料中检索相关段落' },
      { name: 'audit_vault', category: '笔记', builtin: true, policy: 'auto', read_only: true, description: '只读体检笔记库：扫描目录树、断链、未链接概念、噪点标签与重复副本' },
      { name: 'curate_vault', category: '笔记', builtin: true, policy: 'ask', description: '批量修复断链、补全自动双链、清理噪点标签与套娃/空目录并同步知识网' },
      { name: 'manage_vault_folders', category: '笔记', builtin: true, policy: 'ask', description: '列出、新建、重命名、移动笔记或安全删除笔记库空文件夹' },
      { name: 'build_quiz_card', category: '互动练习', builtin: true, policy: 'auto', description: '生成可交互选择题与随堂检验卡片' },
      { name: 'code_sandbox', category: '代码编译沙箱', builtin: true, policy: 'auto', description: '连接电脑后端时调用隔离编译环境验证多语言代码输出' },
    ];
  }
  if (pathname === '/api/memory/items' || pathname === '/api/memory/inspect' || /^\/api\/memory\/[^/]+\/items$/.test(pathname)) {
    const syncedM = Array.isArray(bundle?.memories) ? bundle.memories : [];
    const localM = _readNativeJson(LOCAL_MEMORIES_KEY, []);
    const byId = new Map();
    for (const m of syncedM) if (m?.id) byId.set(String(m.id), m);
    for (const m of Array.isArray(localM) ? localM : []) {
      if (!m?.id) continue;
      if (m._deleted) byId.delete(String(m.id));
      else byId.set(String(m.id), m);
    }
    const mergedM = [...byId.values()];
    return /^\/api\/memory\/[^/]+\/items$/.test(pathname) ? mergedM : { active: 'v6', items: mergedM, strategies: [] };
  }

  // -------- Synced bundle 专属读路由（KB / 会话 / 学习路径 / 今日队列） --------
  if (bundle) {
    const kbDocs = Array.isArray(bundle.kb_docs) ? bundle.kb_docs : [];
    const learn = bundle.learn || {};

    if (pathname === '/api/kb') {
      const map = new Map();
      for (const k of Array.isArray(bundle.kbs) ? bundle.kbs : []) {
        if (!k?.id) continue;
        map.set(k.id, {
          id: k.id,
          name: k.name || '参考资料库',
          description: k.description || '从电脑同步到手机里的离线资料',
          doc_count: Number(k.doc_count || 0),
          chunk_count: Number(k.chunk_count || 0),
          total_chars: 0,
          allow_cloud: k.allow_cloud !== false,
        });
      }
      const docCountByKb = new Map();
      const chunkCountByKb = new Map();
      const charsByKb = new Map();
      for (const d of kbDocs) {
        const id = d.kb_id || d.kb_name || 'synced-kb';
        if (!map.has(id)) {
          map.set(id, {
            id,
            name: d.kb_name || '同步过来的参考资料',
            description: '从电脑同步到手机里的离线资料',
            doc_count: 0,
            chunk_count: 0,
            total_chars: 0,
            allow_cloud: true,
          });
        }
        docCountByKb.set(id, (docCountByKb.get(id) || 0) + 1);
        const dc = Number(d.chunk_count || Math.max(1, Math.ceil(Number(d.chars || (d.text || '').length || 0) / 600)));
        chunkCountByKb.set(id, (chunkCountByKb.get(id) || 0) + dc);
        charsByKb.set(id, (charsByKb.get(id) || 0) + Number(d.chars || (d.text || '').length || 0));
      }
      for (const [id, item] of map.entries()) {
        if (docCountByKb.has(id)) {
          item.doc_count = docCountByKb.get(id);
          item.chunk_count = chunkCountByKb.get(id);
          item.total_chars = charsByKb.get(id);
        }
      }
      return [...map.values()];
    }
    if (pathname === '/api/kb/catalog') return [];
    const kbDocsMatch = pathname.match(/^\/api\/kb\/([^/]+)\/(?:docs|documents)$/);
    if (kbDocsMatch) {
      const kid = decodeURIComponent(kbDocsMatch[1]);
      return kbDocs
        .filter((d) => (d.kb_id || d.kb_name || 'synced-kb') === kid)
        .map((d) => {
          const chars = Number(d.chars || (d.text || '').length || 0);
          return {
            id: d.doc_id || d.title,
            title: d.title || '未命名资料',
            source: d.source || 'lan_sync',
            added: d.added || '',
            chars,
            chunk_count: Number(d.chunk_count || Math.max(1, Math.ceil(chars / 600))),
            text: d.text || '',
          };
        });
    }
    if (pathname === '/api/chat/sessions') {
      const wantArchived = params.get('archived') === 'true' || params.get('archived') === '1';
      if (wantArchived) return [];
      const q = (params.get('q') || '').trim().toLowerCase();
      const cachedList = Array.isArray(cacheGet('/api/chat/sessions')) ? cacheGet('/api/chat/sessions') : [];
      const syncedList = Array.isArray(bundle.chat_sessions) ? bundle.chat_sessions : [];
      const byId = new Map();
      for (const s of syncedList) if (s?.id) byId.set(String(s.id), { ...s, messages: undefined });
      for (const s of cachedList) {
        if (!s?.id) continue;
        const prev = byId.get(String(s.id));
        if (!prev || String(s.updated || '') >= String(prev.updated || '')) {
          byId.set(String(s.id), { ...(prev || {}), ...s });
        }
      }
      let merged = [...byId.values()].filter((s) => !s.archived);
      if (q) {
        merged = merged.filter(
          (s) =>
            String(s.title || '').toLowerCase().includes(q) ||
            String(s.topic || '').toLowerCase().includes(q) ||
            String(s.summary || '').toLowerCase().includes(q)
        );
      }
      merged.sort((a, b) => String(b.updated || '').localeCompare(String(a.updated || '')));
      return merged;
    }
    const chatMsgMatch = pathname.match(/^\/api\/chat\/sessions\/([^/]+)\/messages$/);
    if (chatMsgMatch) {
      const sid = decodeURIComponent(chatMsgMatch[1]);
      let localMsgs = [];
      try {
        const rawM =
          (typeof window !== 'undefined' && window.KnowWeaveNative?.getItem?.(`kw_local_msgs_v1:${sid}`)) ||
          (typeof localStorage !== 'undefined' ? localStorage.getItem(`kw_local_msgs_v1:${sid}`) : '') ||
          '';
        if (rawM) {
          const parsedM = JSON.parse(rawM);
          if (Array.isArray(parsedM?.messages)) localMsgs = parsedM.messages;
        }
      } catch {}
      const syncedSess = (Array.isArray(bundle.chat_sessions) ? bundle.chat_sessions : []).find((s) => String(s?.id) === sid);
      const syncedMsgs = Array.isArray(syncedSess?.messages) ? syncedSess.messages : [];
      const byMid = new Map();
      for (const m of syncedMsgs) if (m?.id) byMid.set(String(m.id), m);
      for (const m of localMsgs) if (m?.id) byMid.set(String(m.id), m);
      const out = [...byMid.values()].sort((a, b) => String(a.created || '').localeCompare(String(b.created || '')));
      if (out.length || syncedSess) return out;
    }
    if (pathname === '/api/learn/sprint-config') {
      const locSp = _readNativeJson(LOCAL_PREFS_KEY, {})?.sprint_config;
      if (locSp) return locSp;
      return learn.sprint_config && typeof learn.sprint_config === 'object'
        ? learn.sprint_config
        : { daily_minutes: Number(learn.profile?.daily_minutes || 60), rollover_hour: 0 };
    }
    if (pathname === '/api/learn/adaptive-home' && learn.adaptive_home) {
      return learn.adaptive_home;
    }
    if (pathname === '/api/learn/learning-paths') {
      if (learn.learning_paths && typeof learn.learning_paths === 'object') return learn.learning_paths;
      const gNodes = _buildMergedGraph(bundle).nodes.filter((n) => n && n.kind !== 'idea');
      if (!gNodes.length) return { tracks: [], total_tracks: 0, active_id: '', active_path: null };
      const bySubj = new Map();
      for (const n of gNodes) {
        const subj = String(n.subject || '综合学习').trim() || '综合学习';
        if (!bySubj.has(subj)) bySubj.set(subj, []);
        bySubj.get(subj).push(n);
      }
      const tracks = [];
      let idx = 0;
      for (const [subj, list] of bySubj.entries()) {
        const tid = `mob_track_${idx++}`;
        const nodes = list.slice(0, 6).map((n, i) => ({
          id: n.id || `${tid}_${i}`,
          name: n.name,
          full_name: n.name,
          subject: subj,
          summary: n.summary || '',
          mastery: Number(n.mastery || 0),
          status: n.status || (i === 0 ? 'learning' : 'new'),
          zone: i === 0 ? 'anchor' : 'next',
        }));
        tracks.push({ id: tid, label: subj, subject: subj, count: nodes.length, nodes, anchor: nodes[0] || null });
      }
      const first = tracks[0] || null;
      return {
        tracks,
        total_tracks: tracks.length,
        active_id: first?.id || '',
        active_path: first ? { anchor: first.anchor, nodes: first.nodes, diagnostics: null } : null,
      };
    }
    if (pathname === '/api/learn/today-queue') {
      const plan = _buildDynamicPlan(bundle);
      const items = [];
      for (const c of mergedCards.slice(0, 10)) {
        items.push({ kind: 'card', id: c.id, title: c.front || '闪卡复习', ref_id: c.id, priority: 90, done: false });
      }
      for (const w of (Array.isArray(localWrong) ? localWrong : []).slice(0, 8)) {
        items.push({ kind: 'wrong', id: w.question_id, title: w.stem || w.cause || '错题巩固', ref_id: w.question_id, priority: 85, done: false });
      }
      for (const b of (plan.blocks || []).slice(0, 6)) {
        items.push({ kind: 'plan', title: b.title || b.topic || '今日学习块', minutes: b.minutes || 20, priority: 70, done: Boolean(b.done) });
      }
      return { date: _todayIso(), total: items.length, items, plan };
    }
  } else {
    if (pathname === '/api/kb') return [];
    if (pathname === '/api/kb/catalog') return [];
    if (pathname === '/api/learn/learning-paths') {
      const gNodes = _buildMergedGraph(null).nodes.filter((n) => n && n.kind !== 'idea');
      if (!gNodes.length) return { tracks: [], total_tracks: 0, active_id: '', active_path: null };
      const nodes = gNodes.slice(0, 6).map((n, i) => ({ ...n, full_name: n.name, zone: i === 0 ? 'anchor' : 'next' }));
      return { tracks: [{ id: 'mob_track_0', label: nodes[0].subject || '综合学习', subject: nodes[0].subject || '综合学习', count: nodes.length, nodes, anchor: nodes[0] }], total_tracks: 1, active_id: 'mob_track_0', active_path: { anchor: nodes[0], nodes } };
    }
    if (pathname === '/api/learn/today-queue') {
      const plan = _buildDynamicPlan(null);
      return { date: _todayIso(), total: (plan.blocks || []).length, items: (plan.blocks || []).map((b) => ({ kind: 'plan', title: b.title, minutes: b.minutes || 20, done: Boolean(b.done) })), plan };
    }
    if (pathname === '/api/learn/sprint-config') {
      return _readNativeJson(LOCAL_PREFS_KEY, {})?.sprint_config || { daily_minutes: 60, rollover_hour: 0 };
    }
  }

  if (cached !== null) return cached;
  return undefined;
}
