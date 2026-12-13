/* 知络 KnowWeave · 完整后端 API、无线自动发现与离线回退客户端
 * - 桌面端默认同源请求 ('')
 * - 手机 Capacitor 壳绝不默认填回环地址，并自动清理历史残留的回环配置
 * - 支持同一无线网络或热点下自动发现电脑后端，绝不在前端界面暴露内网数字地址
 * - 成功同步后提供离线只读回退缓存，断网或未连电脑时仍可浏览已同步的笔记、记忆、资料库、目标与题库
 */

import { formatApiError, getUiLang } from './i18n.js?v=84';

export { formatApiError };

const STORAGE_BASE_KEY = 'kw_api_base';
const LAST_LAN_KEY = 'kw_last_lan_url';
const TRUSTED_PEERS_KEY = 'kw_trusted_peers_v1';
const CACHE_PREFIX = 'kw_cache:';
const SYNC_BUNDLE_LS_KEY = 'kw_sync_bundle_v1';

// 移动端局域网断路器（借鉴 LocalSend / LiveSync 容错模式）：电脑休眠或离开 Wi-Fi 时立即走本地离线缓存，零卡顿不挂起，后台静默探测自动恢复
let _lanCircuitDownUntil = 0;
let _lanRecoveryProbeInFlight = false;

export function resetLanCircuit() {
  _lanCircuitDownUntil = 0;
}

export function isLanCircuitOpen() {
  return Date.now() < _lanCircuitDownUntil;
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

export function cacheSet(key, value) {
  try {
    localStorage.setItem(CACHE_PREFIX + key, JSON.stringify({ ts: Date.now(), data: value }));
  } catch {}
}

export function cacheGet(key) {
  try {
    const raw = localStorage.getItem(CACHE_PREFIX + key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed?.data ?? null;
  } catch {
    return null;
  }
}

function readSyncedBundleSync() {
  if (typeof window !== 'undefined' && window.__KW_SYNC_BUNDLE__) {
    return window.__KW_SYNC_BUNDLE__;
  }
  try {
    const raw = localStorage.getItem(SYNC_BUNDLE_LS_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function synthesizeOfflineFallback(method, path) {
  if (method !== 'GET') return undefined;
  const cached = cacheGet(path);
  const bundle = readSyncedBundleSync();

  const [pathname, qs = ''] = String(path || '').split('?');
  const params = new URLSearchParams(qs);

  if (bundle) {
    const allNotes = Array.isArray(bundle.notes) ? bundle.notes : [];
    const userNotes = allNotes.filter((n) => !n.is_memory);
    const kbDocs = Array.isArray(bundle.kb_docs) ? bundle.kb_docs : [];
    const memories = Array.isArray(bundle.memories) ? bundle.memories : [];
    const learn = bundle.learn || {};

    if (pathname === '/api/notes/list') {
      return userNotes.map((n) => ({
        path: n.path,
        title: n.title || n.path.split('/').pop().replace(/\.md$/i, ''),
        updated: n.updated || bundle.server_time || '',
        size: n.size || (n.content || '').length,
        tags: n.tags || [],
        offline_synced: true,
      }));
    }
    if (pathname === '/api/notes/read') {
      const target = params.get('path') || '';
      const found = allNotes.find((n) => n.path === target);
      if (found) {
        return {
          path: found.path,
          title: found.title || found.path,
          content: found.content ?? found.body ?? '',
          body: found.body ?? found.content ?? '',
          updated: found.updated || '',
          links: [],
          backlinks: [],
          offline_synced: true,
        };
      }
    }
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
    if (pathname === '/api/kb/catalog') {
      return [];
    }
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
    if (pathname === '/api/system/preferences') {
      let localP = {};
      try {
        const rawP =
          (window.KnowWeaveNative?.getItem?.('kw_local_prefs_v1') || '') ||
          localStorage.getItem('kw_local_prefs_v1') ||
          '';
        if (rawP) localP = JSON.parse(rawP) || {};
      } catch {}
      const syncedP = bundle.user_preferences || {};
      const mergedProfile = { ...(syncedP.profile || {}), ...(localP.profile || {}) };
      // 补齐学段/专业字段：若本地缺失则采用同步包中的电脑设置
      for (const k of ['stage', 'grade', 'major', 'display_name', 'daily_minutes', 'learning_tracks', 'bio', 'tutor_name', 'onboarded']) {
        if ((!mergedProfile[k] || (Array.isArray(mergedProfile[k]) && !mergedProfile[k].length)) && syncedP.profile?.[k]) {
          mergedProfile[k] = syncedP.profile[k];
        }
      }
      if (learn.profile) {
        if (!mergedProfile.stage && learn.profile.stage) mergedProfile.stage = learn.profile.stage;
        if (!mergedProfile.grade && learn.profile.grade) mergedProfile.grade = learn.profile.grade;
        if (!mergedProfile.major && learn.profile.major) mergedProfile.major = learn.profile.major;
        if (!mergedProfile.display_name && learn.profile.name) mergedProfile.display_name = learn.profile.name;
        if (!mergedProfile.daily_minutes && learn.profile.daily_minutes) mergedProfile.daily_minutes = learn.profile.daily_minutes;
      }
      return {
        ...syncedP,
        ...localP,
        profile: mergedProfile,
        appearance: { ...(syncedP.appearance || {}), ...(localP.appearance || {}) },
        interaction: { ...(syncedP.interaction || {}), ...(localP.interaction || {}) },
      };
    }

    if (pathname === '/api/chat/sessions') {
      const wantArchived = params.get('archived') === 'true' || params.get('archived') === '1';
      if (wantArchived) return [];
      const q = (params.get('q') || '').trim().toLowerCase();
      const cachedList = Array.isArray(cacheGet('/api/chat/sessions')) ? cacheGet('/api/chat/sessions') : [];
      const syncedList = Array.isArray(bundle.chat_sessions) ? bundle.chat_sessions : [];
      const byId = new Map();
      for (const s of syncedList) {
        if (s?.id) byId.set(String(s.id), { ...s, messages: undefined });
      }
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
          (window.KnowWeaveNative?.getItem?.(`kw_local_msgs_v1:${sid}`) || '') ||
          localStorage.getItem(`kw_local_msgs_v1:${sid}`) ||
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

    if (pathname === '/api/learn/profile' && learn.profile) return learn.profile;
    if (pathname === '/api/learn/goals') return Array.isArray(learn.goals) ? learn.goals : [];
    if (pathname === '/api/learn/plan') {
      if (learn.plan && typeof learn.plan === 'object') return learn.plan;
      const goals = Array.isArray(learn.goals) ? learn.goals.filter((g) => g.active !== false) : [];
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      const blocks = [];
      if (cards.length) blocks.push({ kind: 'review', title: `到期闪卡复习 (${Math.min(cards.length, 15)} 张)`, minutes: 15, done: false });
      for (const g of goals.slice(0, 3)) {
        blocks.push({ kind: 'study', title: g.title, minutes: Math.min(30, Number(g.daily_minutes || 25)), done: false });
      }
      return {
        date: new Date().toISOString().slice(0, 10),
        total_minutes: Number(learn.profile?.daily_minutes || 60),
        blocks,
        progress: { done: 0, total: blocks.length, ratio: 0 },
      };
    }
    if (pathname === '/api/learn/cards/due') {
      const lim = Number(params.get('limit') || 50) || 50;
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      return cards.slice(0, lim);
    }
    if (pathname === '/api/learn/recommendations') {
      return Array.isArray(learn.recommendations) ? learn.recommendations : [];
    }
    if (pathname === '/api/learn/parking') {
      return Array.isArray(learn.parking) ? learn.parking : [];
    }
    if (pathname === '/api/learn/report') {
      return learn.report && typeof learn.report === 'object'
        ? learn.report
        : { minutes: 0, attempts: 0, correct: 0, accuracy: null, reviews: 0, wrong: { active: (learn.wrong_book || []).length, graduated: 0 }, daily: [], suggestions: [] };
    }
    if (pathname === '/api/learn/sprint-config') {
      return learn.sprint_config && typeof learn.sprint_config === 'object'
        ? learn.sprint_config
        : { daily_minutes: Number(learn.profile?.daily_minutes || 60), rollover_hour: 0 };
    }
    if (pathname === '/api/learn/adaptive-home' && learn.adaptive_home) {
      return learn.adaptive_home;
    }
    if (pathname === '/api/learn/today-queue') {
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      const wrong = Array.isArray(learn.wrong_book) ? learn.wrong_book : [];
      const planBlocks = Array.isArray(learn.plan?.blocks) ? learn.plan.blocks : [];
      const items = [];
      for (const c of cards.slice(0, 10)) {
        items.push({ kind: 'card', id: c.id, title: c.front || '闪卡复习', ref_id: c.id, priority: 90, done: false });
      }
      for (const w of wrong.slice(0, 8)) {
        items.push({ kind: 'wrong', id: w.question_id, title: w.stem || w.cause || '错题巩固', ref_id: w.question_id, priority: 85, done: false });
      }
      for (const b of planBlocks.slice(0, 6)) {
        items.push({ kind: 'plan', title: b.title || b.topic || '今日学习块', minutes: b.minutes || 20, priority: 70, done: Boolean(b.done) });
      }
      return {
        date: new Date().toISOString().slice(0, 10),
        total: items.length,
        items,
        plan: learn.plan || { total_minutes: Number(learn.profile?.daily_minutes || 60), blocks: planBlocks },
      };
    }
    if (pathname === '/api/graph') {
      const g = bundle.graph || {};
      const nodes = (Array.isArray(g.nodes) ? g.nodes : []).map((n) => ({
        ...n,
        source_kind: n.source_kind || (n.note_path ? 'note' : null),
      }));
      const edges = Array.isArray(g.links) ? g.links : Array.isArray(g.edges) ? g.edges : [];
      const subjects = Array.isArray(g.subjects) && g.subjects.length
        ? g.subjects
        : [...new Set(nodes.map((n) => String(n.subject || '').trim()).filter(Boolean))];
      return { nodes, edges, links: edges, subjects };
    }
    if (pathname === '/api/graph/concepts') {
      const g = bundle.graph || {};
      return Array.isArray(g.nodes) ? g.nodes : [];
    }
    if (pathname === '/api/graph/insights') {
      return [];
    }
    if (pathname === '/api/learn/sets') return Array.isArray(learn.question_sets) ? learn.question_sets : [];
    if (pathname === '/api/learn/questions') {
      const sid = params.get('set_id');
      const qsList = Array.isArray(learn.questions) ? learn.questions : [];
      return sid ? qsList.filter((q) => q.set_id === sid) : qsList;
    }
    if (pathname === '/api/learn/wrong') return Array.isArray(learn.wrong_book) ? learn.wrong_book : [];
    if (pathname === '/api/learn/due') {
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      return { cards, count: cards.length };
    }
    if (pathname === '/api/memory/items' || pathname === '/api/memory/inspect' || /^\/api\/memory\/[^/]+\/items$/.test(pathname)) {
      return Array.isArray(memories) && /^\/api\/memory\/[^/]+\/items$/.test(pathname)
        ? memories
        : { active: 'v6', items: memories, strategies: [] };
    }
    if (pathname === '/api/daily') {
      return {
        offline_mode: true,
        profile: learn.profile || { name: '学习者', daily_minutes: 45 },
        goals: Array.isArray(learn.goals) ? learn.goals : [],
        due_cards_count: Array.isArray(learn.cards) ? learn.cards.length : 0,
        wrong_count: Array.isArray(learn.wrong_book) ? learn.wrong_book.length : 0,
        notes_count: userNotes.length,
        kb_docs_count: kbDocs.length,
        recent_notes: userNotes.slice(0, 6).map((n) => ({ path: n.path, title: n.title || n.path, updated: n.updated })),
        plan: learn.plan || { total_minutes: learn.profile?.daily_minutes || 45, blocks: [] },
      };
    }
  }

  if (pathname === '/api/harness/plugins') {
    return cached || [
      { id: 'knowledge-logic-dag', name: '知识逻辑链画布', version: '2.1.0', author: '知络内置', builtin: true, enabled: true, symbol: '⑂', description: '随每轮对话自动提炼关键逻辑节点，支持展开详细推导链与跨会话分支关联。', manifest: { ui_mount: 'chat_logic_dag' } },
      { id: 'vault-linker', name: '双链笔记归档', version: '1.4.0', author: '知络内置', builtin: true, enabled: true, symbol: '⊞', description: '将对话中的重要推导一键沉淀为结构化笔记并自动关联既有概念。', manifest: {} },
      { id: 'fsrs-flashcard', name: '间隔复习记忆卡', version: '1.3.0', author: '知络内置', builtin: true, enabled: true, symbol: '⧖', description: '按遗忘曲线安排每日到期记忆卡与薄弱点抽背复习。', manifest: {} },
      { id: 'feynman-coach', name: '费曼复述对练', version: '1.2.0', author: '知络内置', builtin: true, enabled: true, symbol: '⇄', description: '由你主讲概念核心逻辑，AI 扮演求知同伴追问隐含条件与边界反例。', manifest: {} },
    ];
  }
  if (pathname === '/api/harness/personas') {
    return cached || [
      { id: 'tutor', name: '循序启发导师', builtin: true, description: '从已掌握的前置概念出发，结合直观例子与小步提问循序带学', system_prompt: '从学习者熟悉的前置概念切入，先给直观例子再给定义与推导。' },
      { id: 'assistant', name: '精炼直答助手', builtin: true, description: '结论先行、层次清晰，适合快速查漏补缺与概念辨析', system_prompt: '结论先行，用简洁自然的中文直接回答核心问题。' },
      { id: 'student', name: '费曼求知同伴', builtin: true, description: '认真倾听你的讲解，针对跳步与模糊边界温和追问', system_prompt: '扮演认真好学的同伴，听用户讲解概念并追问隐含前提。' },
      { id: 'quizmaster', name: '专项出题教练', builtin: true, description: '围绕目标考点生成针对性练习题与错因拆解', system_prompt: '围绕当前知识点设计高质量检测题，作答后再给详细解析。' },
    ];
  }
  if (pathname === '/api/harness/skills') {
    return cached || [
      { id: 'sk_code_trace', name: '代码边界与复杂度剖析', builtin: true, enabled: 1, trigger: '代码|算法|函数|指针|复杂度', description: '讲解程序代码时自动梳理状态变化、边界输入与时间空间复杂度' },
      { id: 'sk_math_intuition', name: '公式几何直觉拆解', builtin: true, enabled: 1, trigger: '公式|定理|积分|矩阵|特征值', description: '遇到数学公式时先解释物理或几何意义，再展开代数变形' },
      { id: 'sk_hw_timing', name: '硬件时序与寄存器机理', builtin: true, enabled: 1, trigger: '嵌入式|中断|总线|寄存器|电路', description: '结合信号流向与工程常见误区解释底层硬件工作过程' },
    ];
  }
  if (pathname === '/api/harness/tools') {
    return cached || [
      { name: 'search_notes', category: '本地笔记检索', builtin: true, policy: 'auto', description: '在已保存的学习笔记与同步资料中检索相关段落' },
      { name: 'build_quiz_card', category: '互动练习', builtin: true, policy: 'auto', description: '生成可交互选择题与随堂检验卡片' },
      { name: 'code_sandbox', category: '代码编译沙箱', builtin: true, policy: 'auto', description: '连接电脑后端时调用隔离编译环境验证多语言代码输出' },
    ];
  }
  if (cached !== null) return cached;
  return undefined;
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

export async function discoverLanDevices({ onProgress, port = 8765 } = {}) {
  const tried = new Set();
  const foundMap = new Map();
  const curBase = getApiBase();
  const report = (msg) => {
    try {
      onProgress?.(msg);
    } catch {}
  };
  const makeDevId = (u) => {
    let h = 2166136261;
    for (let i = 0; i < u.length; i++) {
      h ^= u.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return `dev-${(h >>> 0).toString(16).slice(0, 6)}`;
  };
  const recordHit = (res) => {
    if (!res?.ok || !res.url) return;
    const key = res.recommendedUrl || res.url;
    if (foundMap.has(key)) return;
    const isCur = Boolean(curBase && normalizeBaseUrl(curBase) === normalizeBaseUrl(key));
    foundMap.set(key, {
      id: makeDevId(key),
      name: res.serverName || '知络电脑',
      role: '电脑',
      url: key,
      latencyMs: res.latencyMs ?? null,
      lastSeen: new Date().toISOString(),
      state: isCur ? 'connected' : 'pending_pair',
      counts: res.counts || null,
    });
  };

  const fastCandidates = [];
  try {
    const lastLan = localStorage.getItem(LAST_LAN_KEY);
    if (lastLan) fastCandidates.push(normalizeBaseUrl(lastLan));
  } catch {}
  if (curBase && !isLoopbackUrl(curBase)) fastCandidates.push(curBase);
  for (const peer of listTrustedLanPeers()) {
    for (const u of peer.urls || []) {
      if (u && !isLoopbackUrl(u)) fastCandidates.push(u);
    }
  }
  const hintData = await loadLanHints();
  for (const h of hintData.hints || []) {
    if (h && !isLoopbackUrl(h)) fastCandidates.push(h);
  }
  const uniqueFast = [...new Set(fastCandidates.filter(Boolean))];
  if (uniqueFast.length) {
    report('正在快速重连已信任的电脑…');
    const fastRes = await Promise.all(
      uniqueFast.map((u) => {
        tried.add(u);
        return probeLanKnowWeave(u, 750);
      })
    );
    fastRes.forEach(recordHit);
  }

  // 借鉴 LocalSend HTTP Target Discovery：覆盖完整常见无线路由与手机热点网段，并对优先网段扫描完整 1..254 主机位（分批并发不阻塞）
  const subnets = [];
  const pushSubnet = (s) => {
    if (s && /^\d+\.\d+\.\d+$/.test(s) && !subnets.includes(s)) subnets.push(s);
  };
  for (const u of uniqueFast) {
    const m = u.match(/http:\/\/(\d+\.\d+\.\d+)\.\d+/);
    if (m) pushSubnet(m[1]);
  }
  for (const octs of [
    [192, 168, 0],
    [192, 168, 1],
    [192, 168, 2],
    [192, 168, 3],
    [192, 168, 5],
    [192, 168, 10],
    [192, 168, 31],
    [192, 168, 43],
    [192, 168, 50],
    [192, 168, 100],
    [192, 168, 123],
    [192, 168, 124],
    [192, 168, 137],
    [172, 20, 10],
  ]) {
    pushSubnet(octs.join('.'));
  }

  const fullHostOrder = [];
  const addH = (n) => {
    if (n >= 1 && n <= 254 && !fullHostOrder.includes(n)) fullHostOrder.push(n);
  };
  for (let i = 2; i <= 45; i++) addH(i);
  for (let i = 100; i <= 145; i++) addH(i);
  addH(1);
  for (let i = 46; i <= 99; i++) addH(i);
  for (let i = 146; i <= 254; i++) addH(i);
  const quickHosts = fullHostOrder.slice(0, 72);

  const targetSubnets = subnets.slice(0, foundMap.size ? 2 : 9);
  const BATCH = 36;
  for (let sIdx = 0; sIdx < targetSubnets.length; sIdx++) {
    const sub = targetSubnets[sIdx];
    // 前 4 个高频网段做完整 1..254 扫描（消除 DHCP 分配高位 IP 搜不到的盲区），其余网段做 72 位高频主机快扫
    const hosts = sub.startsWith('172.')
      ? Array.from({ length: 16 }, (_, i) => i + 1)
      : sIdx < 4 && !foundMap.size
      ? fullHostOrder
      : quickHosts;
    report(`正在同一 Wi-Fi 下扫描知络电脑（第 ${sIdx + 1}/${targetSubnets.length} 组）…`);
    for (let i = 0; i < hosts.length; i += BATCH) {
      const urls = hosts
        .slice(i, i + BATCH)
        .map((h) => `http://${sub}.${h}:${port}`)
        .filter((u) => {
          if (tried.has(u)) return false;
          tried.add(u);
          return true;
        });
      if (!urls.length) continue;
      const resList = await Promise.all(urls.map((u) => probeLanKnowWeave(u, 400)));
      resList.forEach(recordHit);
      if (foundMap.size > 0 && i >= BATCH) break;
    }
  }
  return Array.from(foundMap.values());
}

export async function discoverLanBackend({ onProgress, port = 8765 } = {}) {
  const tried = new Set();
  const report = (msg) => {
    try {
      onProgress?.(msg);
    } catch {}
  };

  // 1) 快速候选：历史已连通地址、当前配置地址、APK 打包时写入的电脑真实 Wi-Fi IP 提示
  const fastCandidates = [];
  try {
    const lastLan = localStorage.getItem(LAST_LAN_KEY);
    if (lastLan) fastCandidates.push(normalizeBaseUrl(lastLan));
  } catch {}
  const cur = getApiBase();
  if (cur && !isLoopbackUrl(cur)) fastCandidates.push(cur);

  const hintData = await loadLanHints();
  for (const h of hintData.hints || []) {
    if (h && !isLoopbackUrl(h)) fastCandidates.push(h);
  }

  const uniqueFast = [...new Set(fastCandidates.filter(Boolean))];
  if (uniqueFast.length) {
    report('正在连上次配对的电脑…');
    const fastResults = await Promise.all(
      uniqueFast.map((u) => {
        tried.add(u);
        return probeLanKnowWeave(u, 850);
      })
    );
    const hit = fastResults.find((r) => r.ok);
    if (hit) return hit;
  }

  // 2) 子网并发扫描（内部自动探测常见无线路由与手机热点网段，不在界面回显任何网段或 IP）
  const subnets = [];
  const pushSubnet = (s) => {
    if (s && /^\d+\.\d+\.\d+$/.test(s) && !subnets.includes(s)) subnets.push(s);
  };
  for (const u of uniqueFast) {
    const m = u.match(/http:\/\/(\d+\.\d+\.\d+)\.\d+/);
    if (m) pushSubnet(m[1]);
  }
  for (const octs of [
    [192, 168, 0],
    [192, 168, 1],
    [192, 168, 31],
    [192, 168, 43],
    [192, 168, 137],
    [172, 20, 10],
    [192, 168, 3],
    [192, 168, 2],
    [192, 168, 10],
    [192, 168, 50],
  ]) {
    pushSubnet(octs.join('.'));
  }

  const hostOrder = [];
  const addHost = (n) => {
    if (n >= 1 && n <= 254 && !hostOrder.includes(n)) hostOrder.push(n);
  };
  for (let i = 2; i <= 45; i++) addHost(i);
  for (let i = 100; i <= 140; i++) addHost(i);
  addHost(1);
  for (let i = 46; i <= 99; i++) addHost(i);
  for (let i = 141; i <= 254; i++) addHost(i);

  const BATCH = 32;
  const targetSubnets = subnets.slice(0, 7);
  for (let sIdx = 0; sIdx < targetSubnets.length; sIdx++) {
    const sub = targetSubnets[sIdx];
    const isHotspot172 = sub.startsWith('172.');
    const maxHosts = isHotspot172 ? 16 : hostOrder.length;
    const hosts = isHotspot172 ? Array.from({ length: 15 }, (_, idx) => idx + 1) : hostOrder.slice(0, maxHosts);
    report(`正在同一 Wi-Fi 下找知络电脑（第 ${sIdx + 1}/${targetSubnets.length} 组）…`);
    for (let i = 0; i < hosts.length; i += BATCH) {
      const slice = hosts.slice(i, i + BATCH);
      const urls = slice
        .map((h) => `http://${sub}.${h}:${port}`)
        .filter((u) => {
          if (tried.has(u)) return false;
          tried.add(u);
          return true;
        });
      if (!urls.length) continue;
      const found = await new Promise((resolve) => {
        let pending = urls.length;
        let settled = false;
        urls.forEach((u) => {
          probeLanKnowWeave(u, 460).then((res) => {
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
      if (found) return found;
    }
  }

  return null;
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

async function request(method, path, body, isForm = false) {
  // 手机端尚未绑定电脑 IP 时立即优先走离线同步缓存，不向手机自身发起无效请求
  if (isMobileUnconfigured()) {
    const offline = synthesizeOfflineFallback(method, path);
    if (offline !== undefined) return offline;
    const err = new Error(formatApiError({ error_code: 'ERR_OFFLINE_UNCONFIGURED' }, getUiLang()));
    err.errorCode = 'ERR_OFFLINE_UNCONFIGURED';
    err.isOffline = true;
    throw err;
  }

  // 移动端局域网断路器已开启时：所有 GET 请求 0ms 立即走本地离线缓存，后台单次静默探测电脑是否恢复在线
  if (isNativeMobileShell() && method === 'GET' && isLanCircuitOpen()) {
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
    const offlineFast = synthesizeOfflineFallback('GET', path);
    if (offlineFast !== undefined) return offlineFast;
  }

  const ctrl = new AbortController();
  const timeoutMs = isNativeMobileShell() ? (method === 'GET' ? 2800 : 12000) : 0;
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
      cacheSet(path, data);
    }
    return data;
  } catch (e) {
    // 手机访问局域网电脑发生网络中断或超时（非 HTTP 4xx/5xx 业务错误）时，开启 18 秒断路保护，避免后续多个请求连续卡顿
    if (isNativeMobileShell() && !e?.status) {
      _lanCircuitDownUntil = Date.now() + 18000;
    }
    if (method === 'GET') {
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
  }
}

export const api = {
  get: (p) => request('GET', p),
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
    const res = await fetch(apiUrl(path), {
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
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) !== -1) {
        const raw = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        let evType = 'message';
        const dataLines = [];
        for (const ln of raw.split('\n')) {
          if (ln.startsWith('event:')) evType = ln.slice(6).trim();
          else if (ln.startsWith('data:')) dataLines.push(ln.slice(5).trim());
        }
        if (dataLines.length) {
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
        }
      }
    }
  },
};
