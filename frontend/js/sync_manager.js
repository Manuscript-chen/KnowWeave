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
  normalizeBaseUrl,
  probeLanKnowWeave,
  resetLanCircuit,
  saveTrustedLanPeer,
  setApiBase,
} from './api.js?v=84';
import { retryLocalOp } from './boot_guard.js?v=84';
import {
  loadLocalLearnRules,
  nativeSafeFetch,
  nativeSecretGet,
  nativeSecretSet,
  nativeStorageGet,
  nativeStorageSet,
  saveLocalLearnRules,
} from './mobile_direct_llm.js?v=84';

const SYNC_META_KEY = 'kw_sync_meta_v2';
const SYNC_BUNDLE_KEY = 'kw_sync_bundle_v1';
const SYNC_OUTBOX_KEY = 'kw_sync_outbox_v1';
const SYNC_DEVICE_KEY = 'kw_sync_device_identity_v1';
const SYNC_CLOUD_CFG_KEY = 'kw_mobile_cloud_sync_cfg_v1';
const IDB_NAME = 'knowweave_sync_db';
const IDB_STORE = 'bundles';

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
  nativeSecretSet(peerTokenKey('default'), clean);
  if (serverName) nativeSecretSet(peerTokenKey(serverName), clean);
  if (url) nativeSecretSet(peerTokenKey(url), clean);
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

/* ==================== 本地离线 Outbox（记录删除墓碑 / 闪卡复习 / 变更统计） ==================== */
function loadOutbox() {
  try {
    const raw = nativeStorageGet(SYNC_OUTBOX_KEY) || localStorage.getItem(SYNC_OUTBOX_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    if (parsed && typeof parsed === 'object') {
      return {
        deleted_notes: Array.isArray(parsed.deleted_notes) ? parsed.deleted_notes : [],
        card_reviews: Array.isArray(parsed.card_reviews) ? parsed.card_reviews : [],
        goals: Array.isArray(parsed.goals) ? parsed.goals : [],
        plan_completions: Array.isArray(parsed.plan_completions) ? parsed.plan_completions : [],
        prefs_dirty: Boolean(parsed.prefs_dirty),
      };
    }
  } catch {}
  return { deleted_notes: [], card_reviews: [], goals: [], plan_completions: [], prefs_dirty: false };
}

function saveOutbox(ob) {
  const clean = {
    deleted_notes: Array.isArray(ob?.deleted_notes) ? ob.deleted_notes.slice(-200) : [],
    card_reviews: Array.isArray(ob?.card_reviews) ? ob.card_reviews.slice(-500) : [],
    goals: Array.isArray(ob?.goals) ? ob.goals.slice(-100) : [],
    plan_completions: Array.isArray(ob?.plan_completions) ? ob.plan_completions.slice(-200) : [],
    prefs_dirty: Boolean(ob?.prefs_dirty),
  };
  try {
    const str = JSON.stringify(clean);
    localStorage.setItem(SYNC_OUTBOX_KEY, str);
    nativeStorageSet(SYNC_OUTBOX_KEY, str);
  } catch {}
  return clean;
}

function clearOutbox() {
  saveOutbox({ deleted_notes: [], card_reviews: [], goals: [], plan_completions: [], prefs_dirty: false });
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
  const dirtyNotes = (bundle?.notes || []).filter((n) => n?.dirty).length;
  const ob = loadOutbox();
  const deletedNotes = ob.deleted_notes.length;
  const cardReviews = ob.card_reviews.length;
  const goals = (ob.goals || []).length;
  const planCompletions = (ob.plan_completions || []).length;
  const prefsDirty = ob.prefs_dirty ? 1 : 0;
  return {
    total: dirtyNotes + deletedNotes + cardReviews + goals + planCompletions + prefsDirty,
    dirtyNotes,
    deletedNotes,
    cardReviews,
    goals,
    planCompletions,
    prefsDirty,
  };
}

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
      name: next.profile?.display_name || bundle.learn.profile?.name,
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
  const ob = loadOutbox();
  ob.card_reviews.push({ card_id: cid, rating: r, reviewed_at: now });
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
      await idbSet('latest', bundle);
    }
  }
  return { card_id: cid, rating: r, due: dueIso, offline_queued: true };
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

export function encodeCompactQrPairUri(rawUrl, pin = '', extraUrls = [], serverName = '') {
  const clean = normalizeBaseUrl(rawUrl);
  if (!clean) return '';
  const params = new URLSearchParams();
  params.set('u', compactHostPort(clean));
  const alts = [...new Set((extraUrls || []).map((x) => normalizeBaseUrl(x)).filter((u) => u && u !== clean && !isLoopbackUrl(u)))].slice(0, 2);
  if (alts.length) params.set('a', alts.map(compactHostPort).join(','));
  if (pin) params.set('p', String(pin).trim());
  if (serverName) params.set('n', String(serverName).trim().slice(0, 20));
  return `knowweave://pair?${params.toString()}`;
}

export function encodeDevicePairCode(rawUrl, pin = '', ttlMinutes = 15, extraUrls = [], serverName = '') {
  const clean = normalizeBaseUrl(rawUrl);
  if (!clean) return '';
  try {
    const alt = [...new Set([clean, ...(extraUrls || [])].map((u) => normalizeBaseUrl(u)).filter((u) => u && !isLoopbackUrl(u)))].slice(0, 4);
    const exp = Date.now() + Math.max(1, Number(ttlMinutes || 15)) * 60 * 1000;
    const payload = JSON.stringify({
      u: clean,
      ...(alt.length > 1 ? { alt } : {}),
      ...(serverName ? { n: String(serverName).slice(0, 32) } : {}),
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
  if (!raw) return { url: '', candidates: [], pin: '', expired: false };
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
          serverName: decoded.n || '',
          pin: decoded.p || '',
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
    if (/[?&](?:u|url|pair|p|pin)=/i.test(fake)) {
      const u = new URL(fake, 'http://kw.local');
      pin = u.searchParams.get('pin') || u.searchParams.get('p') || '';
      const serverName = u.searchParams.get('n') || '';
      const inner = u.searchParams.get('url') || u.searchParams.get('pair') || u.searchParams.get('u');
      const altRaw = u.searchParams.get('a') || '';
      if (inner) {
        if (/^KWPAIR-/i.test(inner)) return parsePairInput(inner);
        const normInner = normalizeBaseUrl(inner);
        const altUrls = altRaw
          .split(',')
          .map((x) => normalizeBaseUrl(x.trim()))
          .filter(Boolean);
        const candidates = [...new Set([normInner, ...altUrls].filter(Boolean))];
        return { url: normInner, candidates, serverName, pin, expired: false };
      }
    }
  } catch {}
  const norm = normalizeBaseUrl(raw);
  return { url: norm, candidates: norm ? [norm] : [], pin, expired: false };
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
    syncToken: meta.syncToken || '',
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
      const incP = bundle.user_preferences;
      const locAppearTs = Number(localP.appearance_updated_at || 0);
      const incAppearTs = Number(incP.appearance_updated_at || 0);
      const keepLocAppear = Boolean(localP.appearance && locAppearTs > incAppearTs);
      const mergedProfile = { ...(localP.profile || {}), ...(incP.profile || {}) };
      if (bundle.learn?.profile) {
        const lp = bundle.learn.profile;
        if (!mergedProfile.stage && lp.stage) mergedProfile.stage = lp.stage;
        if (!mergedProfile.grade && lp.grade) mergedProfile.grade = lp.grade;
        if (!mergedProfile.major && lp.major) mergedProfile.major = lp.major;
        if (!mergedProfile.display_name && lp.name) mergedProfile.display_name = lp.name;
        if (!mergedProfile.daily_minutes && lp.daily_minutes) mergedProfile.daily_minutes = lp.daily_minutes;
        if ((!mergedProfile.learning_tracks || !mergedProfile.learning_tracks.length) && Array.isArray(lp.learning_tracks) && lp.learning_tracks.length) {
          mergedProfile.learning_tracks = lp.learning_tracks;
        }
      }
      if (mergedProfile.stage || mergedProfile.major) mergedProfile.onboarded = true;
      mergedUserPrefs = {
        ...localP,
        ...incP,
        profile: mergedProfile,
        appearance: keepLocAppear ? { ...(incP.appearance || {}), ...(localP.appearance || {}) } : { ...(localP.appearance || {}), ...(incP.appearance || {}) },
        appearance_updated_at: Math.max(locAppearTs, incAppearTs) || Date.now(),
        profile_updated_at: Math.max(Number(localP.profile_updated_at || 0), Number(incP.profile_updated_at || 0)) || Date.now(),
      };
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

export async function resolveSyncConflict(conflictId, strategy = 'keep_both', mergedContent = '') {
  const meta = loadMeta();
  const list = Array.isArray(meta.conflicts) ? [...meta.conflicts] : [];
  const idx = list.findIndex((c) => (c.id || c.path) === conflictId || c.path === conflictId);
  if (idx < 0) return { ok: false };
  const target = list[idx];

  if (!isMobileUnconfigured()) {
    await api
      .post('/api/sync/resolve-conflict', {
        path: target.path,
        conflict_copy: target.conflict_copy || '',
        strategy,
        local_content: target.local_content || '',
        remote_content: target.remote_content || '',
        merged_content: mergedContent || '',
      })
      .catch(() => {});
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

  list[idx] = { ...target, resolved: true, resolved_strategy: strategy, resolved_at: new Date().toISOString() };
  saveMeta({ conflicts: list.filter((c) => !c.resolved) });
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
  const dirtyNotes = (localBundle?.notes || [])
    .filter((n) => n.dirty)
    .map((n) => ({
      path: n.path,
      content: n.content,
      base_hash: n.hash || '',
      updated_at: n.updated || new Date().toISOString(),
    }));
  const learnRules = loadLocalLearnRules();
  const localChats = collectLocalChatSessionsForSync();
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
    const res = await fetch(`${cleanUrl}/api/sync/lan-sync`, {
      method: 'POST',
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({
        device_id: devIdent.deviceId,
        device_name: effDevName,
        device_token: savedDevTok,
        pin: usePin,
        notes: dirtyNotes,
        deleted_notes: outbox.deleted_notes,
        card_reviews: outbox.card_reviews,
        learn_rules: learnRules,
        chat_sessions: localChats,
        ...(localUserPrefs ? { user_preferences: localUserPrefs } : {}),
        goals: outbox.goals || [],
        plan_completions: outbox.plan_completions || [],
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401 && savedDevTok) {
        clearPeerDeviceTokens(resolvedServerName, cleanUrl);
      }
      throw new Error(data.detail || `和电脑同步没成功 (HTTP ${res.status})`);
    }
    if (data.device_token) {
      savePeerDeviceToken(data.device_token, data.server_name || resolvedServerName, cleanUrl);
    }
    clearOutbox();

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
      serverName: data.server_name || resolvedServerName,
      conflicts: data.conflicts || [],
    });
    return { ...data, url: cleanUrl, counts, serverName: data.server_name || resolvedServerName, linkPolicy: effPolicy };
  } catch (e) {
    const msg = e?.name === 'AbortError' ? '同步超时了，看看 Wi-Fi 信号稳不稳再试一下' : e?.message || '和电脑同步没成功';
    saveMeta({ status: 'error', lastError: msg });
    throw new Error(msg);
  } finally {
    clearTimeout(timer);
  }
}

export async function autoDiscoverAndSyncLan({ onProgress, deviceName = '', pin = '' } = {}) {
  saveMeta({ status: 'syncing', mode: 'lan', lastError: '' });
  const found = await discoverLanBackend({ onProgress });
  if (!found || !found.ok) {
    const msg =
      '在当前 Wi-Fi 下没找到电脑。请确认手机和电脑在同一 Wi-Fi/热点且电脑知络已打开；如果不在同一局域网，可切到「云端数据库」直连按需同步。';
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
    has_secret: Boolean(nativeSecretGet('sync_cloud_secret')),
  };
}

export function saveMobileCloudSyncConfig({ provider, endpoint_url, namespace, table_name, username, secret } = {}) {
  const cleanUrl = String(endpoint_url || '').trim().replace(/\/+$/, '');
  const clean = {
    provider: ['supabase', 'turso', 'webdav', 'rest_kv'].includes(provider) ? provider : 'webdav',
    endpoint_url: cleanUrl,
    namespace: String(namespace || 'default').trim().slice(0, 64) || 'default',
    table_name: String(table_name || 'knowweave_sync').trim().replace(/[^A-Za-z0-9_]/g, '') || 'knowweave_sync',
    username: String(username || '').trim().slice(0, 120),
  };
  try {
    const s = JSON.stringify(clean);
    localStorage.setItem(SYNC_CLOUD_CFG_KEY, s);
    nativeStorageSet(SYNC_CLOUD_CFG_KEY, s);
  } catch {}
  if (secret !== undefined && String(secret).trim()) {
    nativeSecretSet('sync_cloud_secret', String(secret).trim());
  }
  return getMobileCloudSyncConfig();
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
      return typeof rows[0].bundle_json === 'string' ? JSON.parse(rows[0].bundle_json) : rows[0].bundle_json;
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
    if (rows?.[0]?.[0]?.value) return JSON.parse(rows[0][0].value);
    return null;
  }

  if (prov === 'webdav') {
    const headers = cfg.username || secret ? { Authorization: encodeBasicAuth(cfg.username, secret) } : {};
    const r = await nativeSafeFetch({ url: `${url}/${encodeURIComponent(ns)}.kwdb.json`, method: 'GET', headers });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`WebDAV 读取失败 (HTTP ${r.status})`);
    return r.text ? JSON.parse(r.text) : null;
  }

  // rest_kv
  const headers = secret ? { Authorization: `Bearer ${secret}` } : {};
  const r = await nativeSafeFetch({ url: `${url}/${encodeURIComponent(ns)}`, method: 'GET', headers });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`REST 云端读取失败 (HTTP ${r.status})`);
  const data = JSON.parse(r.text || '{}');
  if (typeof data?.result === 'string') return JSON.parse(data.result);
  return data?.bundle || data;
}

async function mobileCloudPush(cfg, secret, bundle) {
  const prov = cfg.provider || 'webdav';
  const url = String(cfg.endpoint_url || '').trim().replace(/\/+$/, '');
  const ns = cfg.namespace || 'default';
  const tbl = cfg.table_name || 'knowweave_sync';
  const now = new Date().toISOString();
  const bundleStr = JSON.stringify(bundle);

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
      body: JSON.stringify({ id: ns, bundle_json: bundle, updated_at: now }),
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

  // 1. 删除墓碑映射（本地删除 + 远端已有墓碑）
  const tombMap = new Map();
  for (const d of [...(rem.deleted_notes || []), ...(outbox.deleted_notes || [])]) {
    if (!d?.path) continue;
    const prev = tombMap.get(d.path);
    if (!prev || String(d.deleted_at || '') > String(prev)) tombMap.set(d.path, String(d.deleted_at || now));
  }

  // 2. 合并笔记（LWW + 冲突保留）
  const noteMap = new Map();
  for (const n of rem.notes || []) {
    if (n?.path && !/(?:^|\/)_private(?:\/|$)/i.test(String(n.path).replace(/\\/g, '/'))) {
      noteMap.set(n.path, { ...n, dirty: false });
    }
  }
  for (const ln of loc.notes || []) {
    if (!ln?.path || /(?:^|\/)_private(?:\/|$)/i.test(String(ln.path).replace(/\\/g, '/'))) continue;
    const rn = noteMap.get(ln.path);
    if (!rn) {
      if (ln.dirty || !rem.notes) noteMap.set(ln.path, { ...ln, dirty: false });
      continue;
    }
    if (!ln.dirty || ln.content === rn.content) continue;
    const lTs = String(ln.updated || '');
    const rTs = String(rn.updated || '');
    if (ln.hash && rn.hash && ln.hash !== rn.hash) {
      const stamp = now.replace(/[-:TZ.]/g, '').slice(0, 14);
      const conflictCopy = `${ln.path.replace(/\.md$/i, '')}.conflict-${stamp}.md`;
      if (lTs >= rTs) {
        noteMap.set(ln.path, { ...ln, dirty: false });
        conflicts.push({
          id: `cf_${stamp}_${noteMap.size}`,
          path: ln.path,
          conflict_copy: conflictCopy,
          winner: 'local',
          local_content: ln.content,
          remote_content: rn.content,
          reason: '云端与本机都修改过此笔记，已暂保留本机较新版并记录冲突项',
        });
      } else {
        conflicts.push({
          id: `cf_${stamp}_${noteMap.size}`,
          path: ln.path,
          conflict_copy: conflictCopy,
          winner: 'remote',
          local_content: ln.content,
          remote_content: rn.content,
          reason: '云端版本较新，已拉取云端版并保留冲突选择',
        });
      }
    } else if (lTs >= rTs) {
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

  const merged = {
    format: 'knowweave-sync-v4',
    server_time: now,
    server_name: rem.server_name || loc.server_name || 'KnowWeave-Cloud',
    user_preferences: mergedPrefs,
    notes: [...noteMap.values()],
    deleted_notes: [...tombMap.entries()].map(([path, deleted_at]) => ({ path, deleted_at })).slice(-200),
    card_reviews: [...(outbox.card_reviews || [])],
    plan_completions: [...(outbox.plan_completions || [])],
    memories: mergeById(rem.memories || [], loc.memories || []),
    kb_docs: mergeById(rem.kb_docs || [], loc.kb_docs || [], (d) => `${d?.kb_name || ''}::${d?.title || ''}`),
    media_lessons: mergeById(rem.media_lessons || [], loc.media_lessons || []),
    chat_sessions: mergedSessions,
    learn_rules: mergedRules,
    graph: {
      nodes: mergeById(remGraph.nodes || [], locGraph.nodes || []),
      edges: mergeById(remGraph.edges || [], locGraph.edges || []),
    },
    learn: {
      profile: { ...(locLearn.profile || {}), ...(remLearn.profile || {}), ...(mergedPrefs.profile?.major ? { major: mergedPrefs.profile.major, stage: mergedPrefs.profile.stage, grade: mergedPrefs.profile.grade } : {}) },
      goals: mergeById(remLearn.goals || [], [...(locLearn.goals || []), ...(outbox.goals || [])]),
      plan: mergedPlan,
      recommendations: remLearn.recommendations || locLearn.recommendations || [],
      parking: mergeById(remLearn.parking || [], locLearn.parking || []),
      report: remLearn.report || locLearn.report || {},
      sprint_config: remLearn.sprint_config || locLearn.sprint_config || {},
      adaptive_home: remLearn.adaptive_home || locLearn.adaptive_home || null,
      question_sets: mergeById(remLearn.question_sets || [], locLearn.question_sets || []),
      questions: mergeById(remLearn.questions || [], locLearn.questions || []),
      wrong_book: mergeById(remLearn.wrong_book || [], locLearn.wrong_book || [], (w) => w?.question_id),
      cards: mergeById(remLearn.cards || [], locLearn.cards || []),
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
      const { merged, conflicts } =
        direction === 'pull' && remoteBundle
          ? mergeBundlesClientSide(localBundle, remoteBundle, outbox)
          : mergeBundlesClientSide(localBundle, remoteBundle, outbox);
      if (direction === 'both' || direction === 'push') {
        await mobileCloudPush(cfg, secret, merged);
        clearOutbox();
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
  const res = await fetch(`${base || ''}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: String(username || '').trim(), password: String(password || ''), device_name: effName }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data.detail || `${action === 'register' ? '注册' : '登录'}失败 (${res.status})`;
    saveMeta({ status: 'error', lastError: msg });
    throw new Error(msg);
  }
  saveMeta({
    mode: 'account',
    username: data.username,
    accountId: data.account_id,
    syncToken: data.sync_token,
    accountEndpoint: base,
    revision: data.revision || 1,
    lastError: '',
  });
  return data;
}

export function logoutSyncAccount() {
  saveMeta({
    username: '',
    accountId: '',
    syncToken: '',
    revision: 0,
    status: 'idle',
    lastError: '',
  });
}

export async function runAccountSync({ deviceName = '' } = {}) {
  const meta = loadMeta();
  if (!meta.syncToken) {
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
    const dirtyNotes = (localBundle?.notes || [])
      .filter((n) => n.dirty)
      .map((n) => ({
        path: n.path,
        content: n.content,
        base_hash: n.hash || '',
        updated_at: n.updated || new Date().toISOString(),
      }));

    let fullLocalBundle = null;
    if (!isNativeMobileShell() && base && base !== location.origin) {
      fullLocalBundle = await api.get('/api/sync/pull').catch(() => localBundle);
    } else if (isNativeMobileShell()) {
      fullLocalBundle = {
        deleted_notes: outbox.deleted_notes,
        card_reviews: outbox.card_reviews,
        learn_rules: loadLocalLearnRules(),
        chat_sessions: collectLocalChatSessionsForSync(),
      };
    }

    const res = await fetch(`${base || ''}/api/sync/account/sync`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${meta.syncToken}`,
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
    clearOutbox();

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

export async function runFullSync() {
  const meta = loadMeta();
  if (isNativeMobileShell()) {
    if (meta.mode === 'cloud_db' && getMobileCloudSyncConfig().endpoint_url) {
      return await runCloudDbSync('both');
    }
    if (meta.mode === 'account' && meta.syncToken) {
      return await runAccountSync();
    }
    const target = meta.lanUrl || getApiBase() || listTrustedLanPeers()[0]?.primaryUrl || '';
    if (target) {
      try {
        return await connectAndSyncLan(target);
      } catch {
        return await autoDiscoverAndSyncLan();
      }
    }
    return await autoDiscoverAndSyncLan();
  }
  if (meta.mode === 'cloud_db') {
    return await runCloudDbSync('both');
  }
  if (meta.syncToken) {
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
      if (n.is_memory) continue;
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
