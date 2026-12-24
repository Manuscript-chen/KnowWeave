/* 主界面一体化工作台：每日推荐形态 ⇄ AI 对话工作台形态（同屏图形伸缩变形转化）+ 多会话标签 + 双栏并排 + 透视栏 */
import { api, apiUrl, cacheSet, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { setNativeBackgroundWork, drainNativeStreamEvents } from './native_bridge.js?v=84';
import { formatApiError, getUiLang, t } from './i18n.js?v=84';
import { autoDiscoverAndSyncLan, getPendingSyncConflicts } from './sync_manager.js?v=84';
import { listDirectModels, listDirectProviders, buildAdhocSessionModel, getActiveDirectModel, hasConfiguredDirectModel, streamDirectChatTurn, DIRECT_BUILTIN_SKILLS, loadLocalLearnRules, saveLocalLearnRules, filterLocalLearnRulesForSession, nativeStorageGet, nativeStorageSet } from './mobile_direct_llm.js?v=84';
import { MATH_META, CHEV_SVG, esc, qsAttr, toast, playSoundCue, openPopover, closePopover, openModal, enhanceSelects, mountEpicycleSpinner, renderStatusMark, renderMobTopbarHTML } from './ui.js?v=84';
import { renderMarkdown, renderInlineMath, hydrateInteractiveBlocks, extractThinkingSegments, isValidVisualCacheUrl, isAllowedFigureUrl } from './markdown.js?v=84';
import { DailyHomeController } from './daily_home.js?v=84';
import { openGoalPlannerModal } from './onboarding_goals.js?v=84';
import { runMorphTransition, cancelMorphTransition, getOriginFromEvent } from './transitions.js?v=84';
import { isReducedMotion, scaledMs } from './motion.js?v=84';
import { openUnderstandSynthesisModal } from './note_understand.js?v=84';
import { mountEmptyStarfield } from './starfield_empty.js?v=84';
import { toggleLiveVoiceDictation, openFeynmanOralRecallModal } from './media_view.js?v=84';
import { buildUnifiedTodayRecs, saveTodayClaim, recordConceptBehaviorEvent } from './today_rec_store.js?v=84';
import { ICONS } from './icons.js?v=84';
import { KnowledgeLogicDagPlugin } from './plugins/logic_dag_plugin.js?v=84';
import { DEFAULT_CODE_EXERCISES, detectInlineCodeCard } from './code_practice_deck.js?v=84';
import { mountVSCodeIDE } from './code_ide.js?v=84';
import { openReasoningAndContextPopover, getRememberedModelEffort, getRememberedModelContextWindow, formatCtxShort } from './reasoning_context_panel.js?v=84';
import { MEM_PLAIN_LABELS, attachChatInspectorPanel } from './chat_inspector_panel.js?v=84';
import { attachChatSummaryKbPanel } from './chat_summary_kb_panel.js?v=84';
import { fetchActiveProjectStatus, getApprovalTierLabel, getTeachModeLabel, openProjectWorkspaceModal } from './project_panel.js?v=84';

export { MEM_PLAIN_LABELS };

const PROJECT_MODE_META = {
 value: 'project',
 sym: '⊞',
 icon: ICONS.folder,
 label: '工程项目模式',
 sub: '单会话隔离挂载本地项目目录，红绿差异审批并支持一键撤回',
};
if (Array.isArray(MATH_META.modes) && !MATH_META.modes.some((m) => m.value === 'project')) {
 MATH_META.modes.push(PROJECT_MODE_META);
}
const MODE_MAP = Object.fromEntries(MATH_META.modes.map((m) => [m.value, m]));
const STRICT_MAP = Object.fromEntries(MATH_META.strictness.map((s) => [s.value, s]));
const VIS_MAP = Object.fromEntries(MATH_META.visual.map((v) => [v.value, v]));

export class ChatController {
 constructor(app) {
  this.app = app;
  this.root = document.getElementById('view-chat');
  this.sessions = [];
  this.archivedSessions = [];
  this.openTabs = [];
  this.activeSid = null;
  this.splitSid = null;
  this.focusedSlot = 0; // 0: 左/主会话, 1: 右并排会话
  this.inspectorOpen = typeof window !== 'undefined' ? window.innerWidth >= 1220 : false;
  this.inspectorWide = typeof window !== 'undefined' ? window.innerWidth >= 1360 : false;
  this.inspectorDesktopCollapsed = false;
  this._inspUserExpanded = false;
  this.inspectorMobileSplit = true;
  this.inspectorMobileCollapsed = false;
  this.inspectorMobileHeightVh = (() => {
   try {
    const v = Number(localStorage.getItem('kw_code_sheet_h_v1'));
    if (Number.isFinite(v) && v >= 90 && v <= 100) return 100;
    if (Number.isFinite(v) && v >= 32 && v <= 66) return v;
    return 54;
   } catch {
    return 54;
   }
  })();
  this._prevSheetVh = this.inspectorMobileHeightVh >= 90 ? 54 : this.inspectorMobileHeightVh;
  this.inspectorCustomWidth = (() => {
   try {
    const w = Number(localStorage.getItem('kw_insp_custom_w_v1'));
    return Number.isFinite(w) && w >= 280 && w <= 960 ? w : 360;
   } catch {
    return 360;
   }
  })();
  this._sessionCreateSeq = 0;
  this._lastCreatedTs = 0;
  this.inspectorTab = 'logic';
  this.starterOffset = 0;
  this.learnerProfile = null;
  this.homeMode = 'daily'; // 'daily' | 'chat' —— 同一个主界面的两种可互相转化形态
  this.daily = new DailyHomeController(this);
  this.cache = new Map(); // sid -> { messages, context, lesson, subsessions, traces, streaming }
  this._cleanAnswers = new Map(); // mid -> cleaned final answer prose
  this.meta = { models: [], personas: [], strategies: [], kbs: [], commands: [], skills: [], styles: [], plugins: [] };
  this.logicDagPlugin = new KnowledgeLogicDagPlugin(this);
  this.codeDeck = DEFAULT_CODE_EXERCISES.map((x) => ({ ...x }));
  this.codeDeckIdx = 0;
  this._codeDeckBankLoaded = false;
  this._codeDrafts = new Map();
  this._inlineCodeCards = new Map();
  this._inlineCodeResults = new Map();
  this._inlineCodeOpen = new Set();
  this._chatDrafts = (() => {
   const m = new Map();
   try {
    const raw = JSON.parse(localStorage.getItem('kw_chat_drafts_v1') || '{}');
    if (raw && typeof raw === 'object') {
     Object.entries(raw).forEach(([k, v]) => {
      if (typeof v === 'string' && v) m.set(k, v);
     });
    }
   } catch {}
   return m;
  })();
  this._autoCodeDismissedIds = new Set();
  this._autoCodeTriggeredBy = '';
  if (typeof window !== 'undefined' && !window.__kwChatDraftEventsBound) {
   window.__kwChatDraftEventsBound = true;
   window.addEventListener('kw:draft-status-changed', (ev) => {
    const det = ev?.detail || {};
    if (!det.id) return;
    this._patchDraftRefChipDOM(det.id, det.status || 'accepted', det.notePath || '', det.title || '');
   });
   window.addEventListener('kw:drafts-changed', () => {
    this.refreshSessions()
     .then(() => this._syncMountedDraftRefBars())
     .catch(() => {});
   });
   window.addEventListener('kw:learning-updated', () => {
    if (this._welcomeDueRefreshTimer) clearTimeout(this._welcomeDueRefreshTimer);
    this._welcomeDueRefreshTimer = setTimeout(() => {
     if (this.homeMode !== 'chat' || this.app?.currentView !== 'chat') return;
     const curSid = this.activeSid;
     if (!curSid) return;
     const curSt = this.cache.get(curSid);
     if (curSt && (!curSt.messages || curSt.messages.length === 0) && !curSt.streaming) {
      Promise.resolve(this.daily?.load?.(false))
       .then(() => {
        const liveSt = this.cache.get(this.activeSid);
        if (this.homeMode === 'chat' && this.activeSid === curSid && liveSt && (!liveSt.messages || !liveSt.messages.length) && !liveSt.streaming) {
         this.mountPaneMessages(curSid, 0);
        }
       })
       .catch(() => {});
     }
    }, 350);
   });
  }
 }

 collapseInspectorForNarrowViewport() {
  if (!this.inspectorOpen) return;
  this.inspectorOpen = false;
  this.inspectorMobileCollapsed = true;
  if (this.app?.currentView === 'chat' && this.homeMode === 'chat') {
   this.render();
  }
 }

 _isOverlappingAnswer(prevTxt, nextTxt) {
  const cleanNorm = (s) =>
   String(s || '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/[#>*`\-_\[\]()（）【】“”"'：:，,。！？!\s]+/g, '')
    .toLowerCase();
  const a = cleanNorm(prevTxt);
  const b = cleanNorm(nextTxt);
  if (a.length < 36 || b.length < 36) return false;
  if (b.includes(a.slice(0, Math.min(60, a.length)))) return true;
  const firstLine = (s) =>
   String(s || '')
    .split(/\r?\n/)
    .map((l) => l.replace(/^[#>*\-\s]+/, '').trim())
    .find((l) => l.length >= 8) || '';
  const fa = firstLine(prevTxt);
  const fb = firstLine(nextTxt);
  if (fa && fb && fa === fb) return true;
  const toBigrams = (s) => {
   const set = new Set();
   const lim = Math.min(s.length - 1, 800);
   for (let i = 0; i < lim; i++) set.add(s.slice(i, i + 2));
   return set;
  };
  const sa = toBigrams(a);
  const sb = toBigrams(b);
  if (!sa.size || !sb.size) return false;
  let inter = 0;
  for (const bg of sa) if (sb.has(bg)) inter += 1;
  return inter / (sa.size + sb.size - inter) >= 0.45;
 }

 _patchDraftRefChipDOM(draftId, status = 'accepted', notePath = '', title = '') {
  if (!draftId) return;
  const did = String(draftId);
  const cleanStatus = status === 'committed' ? 'accepted' : String(status || 'pending');
  for (const s of this.sessions || []) {
   if (!Array.isArray(s?.meta?.draft_refs)) continue;
   let changed = false;
   const nextRefs = s.meta.draft_refs.map((r) => {
    if (!r || String(r.id) !== did) return r;
    changed = true;
    return {
     ...r,
     status: cleanStatus,
     ...(notePath ? { note_path: notePath } : {}),
     ...(title ? { title } : {}),
    };
   });
   if (changed) s.meta = { ...(s.meta || {}), draft_refs: nextRefs };
  }
  const escDid = typeof CSS !== 'undefined' && typeof CSS.escape === 'function' ? CSS.escape(did) : did.replace(/"/g, '\\"');
  document.querySelectorAll(`[data-open-draft-ref="${escDid}"]`).forEach((btn) => {
   btn.dataset.draftStatus = cleanStatus;
   if (notePath) btn.dataset.notePath = notePath;
   const dot = btn.querySelector('.kw-draft-dot');
   if (dot) dot.className = `kw-draft-dot is-${cleanStatus}`;
   const stateEl = btn.querySelector('.chat-draft-chip-state');
   const stateTxt = cleanStatus === 'accepted' ? '已入库' : cleanStatus === 'rejected' ? '已丢弃' : '待确认';
   if (stateEl) stateEl.textContent = stateTxt;
   const titleTxt = title || btn.querySelector('.chat-draft-chip-title')?.textContent || '笔记草稿';
   if (btn.classList.contains('chat-draft-chip')) {
    btn.title = cleanStatus === 'accepted' ? `点击打开已入库笔记：${titleTxt}` : `点击审阅草稿：${titleTxt}`;
   }
  });
 }

 _syncMountedDraftRefBars() {
  for (const s of this.sessions || []) {
   if (!Array.isArray(s?.meta?.draft_refs)) continue;
   for (const dr of s.meta.draft_refs) {
    if (dr?.id) this._patchDraftRefChipDOM(dr.id, dr.status || 'pending', dr.note_path || '', dr.title || '');
   }
  }
 }

 _getComposerDraft(sid) {
  if (!sid) return '';
  return this._chatDrafts?.get(String(sid)) || '';
 }

 _setComposerDraft(sid, val) {
  if (!sid) return;
  const key = String(sid);
  const text = String(val || '');
  if (text) this._chatDrafts.set(key, text);
  else this._chatDrafts.delete(key);
  try {
   const entries = Array.from(this._chatDrafts.entries()).slice(-40);
   localStorage.setItem('kw_chat_drafts_v1', JSON.stringify(Object.fromEntries(entries)));
  } catch {}
 }

 _snapshotLiveComposerDrafts() {
  if (!this.root) return;
  [0, 1].forEach((slotIdx) => {
   const el = this.root.querySelector(`#input-${slotIdx}`);
   const targetSid = slotIdx === 1 ? this.splitSid : this.activeSid;
   if (el && targetSid) {
    this._setComposerDraft(targetSid, el.value);
   }
  });
 }

 _getOrMakeDraftSession() {
  if (!this._draftSession) {
   this._draftSession = {
    id: 'local-draft-1',
    title: '新对话',
    mode: 'chat',
    kb_ids: [],
    settings: {},
    meta: {},
    offline_local: true,
    ephemeral_draft: true,
   };
  }
  return this._draftSession;
 }

 _ensureFallbackLocalSession() {
  if (!Array.isArray(this.sessions)) this.sessions = [];
  if (!this.sessions.length) {
   const draft = this._getOrMakeDraftSession();
   this.activeSid = draft.id;
   this.openTabs = [draft.id];
   if (typeof window !== 'undefined' && window.innerWidth <= 860) {
    this.splitSid = null;
   }
   return;
  }
  this._draftSession = null;
  if (!this.activeSid || !this.getSession(this.activeSid) || this.activeSid === 'local-draft-1') {
   this.activeSid = this.sessions[0].id;
  }
  this.openTabs = this.openTabs.filter((id) => id !== 'local-draft-1' && this.getSession(id));
  if (!this.openTabs.includes(this.activeSid)) {
   this.openTabs = [this.activeSid, ...this.openTabs];
  }
  if (typeof window !== 'undefined' && window.innerWidth <= 860) {
   this.splitSid = null;
  }
 }

 async init() {
  await Promise.allSettled([this.refreshMeta(), this.refreshSessions(), this.daily.load()]);
  this._ensureFallbackLocalSession();
  if ((window.innerWidth || 1280) <= 860 && this.splitSid) {
   this.splitSid = null;
   this.focusedSlot = 0;
  }
  await this.ensureLoaded(this.activeSid).catch(() => {});
  this.ensureStructure();
  this.render();
  this.renderSidebarSessions();
 }

 ensureStructure() {
  if (this.root.querySelector('#homeDailyLayer') && this.root.querySelector('#homeChatLayer')) return;
  this.root.innerHTML = `
   <div class="home-morph-host">
    <div class="home-layer ${this.homeMode === 'daily' ? 'active' : ''}" id="homeDailyLayer"></div>
    <div class="home-layer ${this.homeMode === 'chat' ? 'active' : ''}" id="homeChatLayer"></div>
   </div>
  `;
 }

 async setHomeMode(nextMode, originEvOrEl = null, { skipAnim = false, refreshDaily = false } = {}) {
  closePopover();
  this.ensureStructure();
  const dailyEl = this.root.querySelector('#homeDailyLayer');
  const chatEl = this.root.querySelector('#homeChatLayer');
  const isMob = (window.innerWidth || 1280) <= 860;
  const triggerBgDailyRefresh = () => {
   this.daily._dirty = false;
   Promise.resolve(this.daily.load(true))
    .then(() => {
     const liveDailyEl = this.root?.querySelector('#homeDailyLayer');
     if (this.app.currentView === 'chat' && this.homeMode === 'daily' && liveDailyEl?.isConnected) {
      this.daily.renderInto(liveDailyEl);
     }
    })
    .catch(() => {});
  };
  if (this.app.currentView !== 'chat') {
   this.homeMode = nextMode;
   const needBg = nextMode === 'daily' && (refreshDaily || this.daily._dirty || !this.daily.data);
   if (needBg) this.daily._dirty = false;
   await this.app.switchView('chat', null, originEvOrEl, { fast: Boolean(skipAnim || isMob) });
   if (needBg) triggerBgDailyRefresh();
   return;
  }
  if (this.homeMode === nextMode) {
   this.render();
   if (nextMode === 'daily' && (refreshDaily || this.daily._dirty || !this.daily.data)) {
    triggerBgDailyRefresh();
   }
   return;
  }
  const homeSeq = (this._homeModeSeq = (this._homeModeSeq || 0) + 1);
  const prevMode = this.homeMode;
  const outgoingEl = prevMode === 'daily' ? dailyEl : chatEl;
  const incomingEl = nextMode === 'daily' ? dailyEl : chatEl;
  const needBg = nextMode === 'daily' && (refreshDaily || this.daily._dirty || !this.daily.data);
  if (needBg) this.daily._dirty = false;

  const commit = () => {
   if (homeSeq !== this._homeModeSeq) return;
   this.homeMode = nextMode;
   dailyEl?.classList.toggle('active', nextMode === 'daily');
   chatEl?.classList.toggle('active', nextMode === 'chat');
   this.render();
   this.app.syncNavShape?.();
  };

  if (skipAnim || isMob) {
   cancelMorphTransition();
   commit();
  } else {
   const { x, y } = getOriginFromEvent(originEvOrEl);
   await runMorphTransition({
    fromShape: prevMode,
    toShape: nextMode,
    originX: x,
    originY: y,
    outgoingEl,
    incomingEl,
    onCommit: commit,
    useViewTransition: false,
   });
  }
  if (homeSeq === this._homeModeSeq && needBg) triggerBgDailyRefresh();
 }

 async refreshMeta() {
  const directModels = listDirectModels();
  if (isMobileUnconfigured()) {
   const [kbs, pluginsRes, personas, skills, lp] = await Promise.all([
    api.get('/api/kb').catch(() => []),
    api.get('/api/harness/plugins').catch(() => []),
    api.get('/api/harness/personas').catch(() => []),
    api.get('/api/harness/skills').catch(() => []),
    api.get('/api/learn/profile').catch(() => null),
   ]);
   if (lp) this.learnerProfile = lp;
   const activeDirect = getActiveDirectModel();
   this.meta = {
    models: [
     ...directModels,
     { id: 'mock', name: '离线演示模型', provider: 'mock', model: 'mock', context_window: 32000 },
    ],
    routes: activeDirect ? { chat: activeDirect.id, tutor: activeDirect.id, quiz: activeDirect.id } : {},
    personas: personas || [],
    strategies: [],
    kbs: kbs || [],
    commands: [],
    skills: skills || [],
    styles: [],
    plugins: pluginsRes || [],
   };
   return;
  }
  const [mRes, personas, strategies, kbs, commands, skills, styles, lp, pluginsRes] = await Promise.all([
   api.get('/api/system/models').catch(() => ({ models: [], routes: {} })),
   api.get('/api/harness/personas').catch(() => []),
   api.get('/api/memory/strategies').catch(() => []),
   api.get('/api/kb').catch(() => []),
   api.get('/api/harness/commands').catch(() => []),
   api.get('/api/harness/skills').catch(() => []),
   api.get('/api/harness/templates?kind=note_style').catch(() => []),
   api.get('/api/learn/profile').catch(() => null),
   api.get('/api/harness/plugins').catch(() => []),
  ]);
  if (lp) this.learnerProfile = lp;
  this.meta = {
   models: [...directModels, ...(mRes.models || [])],
   routes: mRes.routes || {},
   personas: personas || [],
   strategies: strategies || [],
   kbs: kbs || [],
   commands: commands || [],
   skills: skills || [],
   styles: styles || [],
   plugins: pluginsRes || [],
  };
 }

 async refreshSessions(q = '') {
  const localFilesMap = this._loadLocalSessFilesMap();
  const applyLocalFiles = (item) => {
   if (!item || typeof item !== 'object') return item;
   const lf = localFilesMap[item.id];
   const serverFiles = Array.isArray(item.meta?.session_files) ? item.meta.session_files : [];
   if (!lf?.length && !serverFiles.length) return item;
   const byKey = new Map();
   [...serverFiles, ...(lf || [])].forEach((f) => {
    if (f && (f.path || f.id)) byKey.set(f.path || f.id, f);
   });
   return { ...item, meta: { ...(item.meta || {}), session_files: [...byKey.values()] } };
  };
  try {
   const [list, archList] = await Promise.all([
    api.get(`/api/chat/sessions${q ? `?q=${encodeURIComponent(q)}` : ''}`),
    api.get(`/api/chat/sessions?archived=true${q ? `&q=${encodeURIComponent(q)}` : ''}`).catch(() => null),
   ]);
   if (Array.isArray(archList)) {
    const localArch = this._loadLocalArchivedSessions();
    const archIds = new Set(archList.map((x) => x.id));
    this.archivedSessions = [
     ...archList.map((x) => applyLocalFiles({ ...x, archived: 1 })),
     ...localArch.filter((x) => !archIds.has(x.id)).map((x) => applyLocalFiles({ ...x, archived: 1 })),
    ];
   } else {
    this.archivedSessions = this._loadLocalArchivedSessions().map(applyLocalFiles);
   }
   if (Array.isArray(list) && list.length) {
    const prevMap = new Map((this.sessions || []).map((x) => [x.id, x]));
    const pendingLocals = !q ? (this.sessions || []).filter((x) => String(x.id || '').startsWith('local-') && x._syncing) : [];
    const merged = list.map((item) => {
     const prev = prevMap.get(item.id);
     if (!prev) return applyLocalFiles(item);
     const mergedMeta = { ...(item.meta || {}) };
     if (prev.meta?.sort_order !== undefined && mergedMeta.sort_order === undefined) {
      mergedMeta.sort_order = prev.meta.sort_order;
     }
     if (prev.meta?._createdSeq) mergedMeta._createdSeq = prev.meta._createdSeq;
     if (Array.isArray(prev.meta?.session_files) && !Array.isArray(mergedMeta.session_files)) {
      mergedMeta.session_files = prev.meta.session_files;
     }
     return applyLocalFiles({ ...item, meta: mergedMeta });
    });
    this.sessions = [...pendingLocals.map(applyLocalFiles), ...merged];
    this._sortSessionsInPlace();
    if (!q) this._persistOfflineSessionsCache();
    if (String(this.activeSid || '').startsWith('local-') && !pendingLocals.some((x) => x.id === this.activeSid)) {
     this.activeSid = this.sessions[0].id;
     this.openTabs = [this.activeSid];
    }
   } else if (Array.isArray(list) && !isMobileUnconfigured()) {
    this.sessions = list.map(applyLocalFiles);
    this._ensureFallbackLocalSession();
   }
  } catch {
   this._ensureFallbackLocalSession();
   this.sessions = (this.sessions || []).map(applyLocalFiles);
   this.archivedSessions = this._loadLocalArchivedSessions().map(applyLocalFiles);
   if ((window.innerWidth || 1280) <= 860 && this.splitSid) {
    this.splitSid = null;
    this.focusedSlot = 0;
   }
  }
  this._sortSessionsInPlace();
  this.renderSidebarSessions();
 }

 getSession(sid) {
  return (
   this.sessions.find((s) => s.id === sid) ||
   this.archivedSessions.find((s) => s.id === sid) ||
   (this._draftSession && this._draftSession.id === sid ? this._draftSession : null)
  );
 }

 _loadLocalArchivedSessions() {
  try {
   const raw = localStorage.getItem('kw_archived_sessions_v1');
   const arr = raw ? JSON.parse(raw) : [];
   return Array.isArray(arr) ? arr : [];
  } catch {
   return [];
  }
 }

 _saveLocalArchivedSessions() {
  try {
   const locals = (this.archivedSessions || []).filter((x) => String(x?.id || '').startsWith('local-') || isMobileUnconfigured());
   localStorage.setItem('kw_archived_sessions_v1', JSON.stringify(locals.slice(0, 80)));
  } catch {}
 }

 _loadLocalSessFilesMap() {
  try {
   const raw = localStorage.getItem('kw_sess_files_v1');
   const obj = raw ? JSON.parse(raw) : {};
   return obj && typeof obj === 'object' ? obj : {};
  } catch {
   return {};
  }
 }

 _saveLocalSessFiles(sid, files) {
  try {
   const map = this._loadLocalSessFilesMap();
   if (Array.isArray(files) && files.length) map[sid] = files;
   else delete map[sid];
   localStorage.setItem('kw_sess_files_v1', JSON.stringify(map));
  } catch {}
 }

 getSessionFiles(sOrSid) {
  const s = typeof sOrSid === 'string' ? this.getSession(sOrSid) : sOrSid;
  if (!s) return [];
  const arr = Array.isArray(s.meta?.session_files) ? s.meta.session_files : [];
  return arr.filter((f) => f && (f.title || f.path));
 }

 async _persistSessionFiles(s, files) {
  if (!s) return;
  s.meta = { ...(s.meta || {}), session_files: files };
  this._saveLocalSessFiles(s.id, files);
  this._persistOfflineSessionsCache();
  if (!String(s.id).startsWith('local-') && !isMobileUnconfigured()) {
   try {
    const updated = await api.put(`/api/chat/sessions/${s.id}`, { meta: { session_files: files } });
    if (updated && typeof updated === 'object') {
     s.meta = { ...(updated.meta || {}), session_files: files };
    }
   } catch {}
  }
 }

 openCreateSessionFileModal(sid) {
  const s = this.getSession(sid || this.focusedSessionId());
  if (!s) return;
  const baseTitle = s.title && s.title !== '新对话' ? s.title.replace(/[\\/:*?"<>|]/g, '').slice(0, 28) : '会话记录';
  const existingCount = this.getSessionFiles(s).length;
  const suggestName = `${baseTitle}-${existingCount ? `笔记${existingCount + 1}` : '学习记录'}.md`;
  openModal({
   title: `在 ${s.title || '新对话'} 里新建文件`,
   width: 480,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny" style="line-height:1.55;color:var(--ink-2)">
      新建的文件会挂在当前对话下面和顶栏里，也会存在笔记库的 会话文件 目录中（和右侧代码练习的临时脚本分开）。
     </div>
     <div class="m-field">
      <label for="sessNewFileName">文件名</label>
      <input class="input" id="sessNewFileName" value="${esc(suggestName)}" placeholder="例如：核心推导纪要.md">
     </div>
     <div class="m-field">
      <label for="sessNewFileBody">初始内容（选填，创建后可随时点开编辑）</label>
      <textarea class="textarea" id="sessNewFileBody" rows="5" placeholder="# ${esc(s.title || '会话要点')}\n\n在此记录本段对话的问题脉络、公式结论或待查资料…"></textarea>
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn" id="btnCancelSessFile">取消</button>
    <button type="button" class="btn primary" id="btnConfirmSessFile">${ICONS.filePlus}<span>创建会话文件</span></button>
   `,
   onMount: (mRoot, close) => {
    const nameInp = mRoot.querySelector('#sessNewFileName');
    const bodyInp = mRoot.querySelector('#sessNewFileBody');
    nameInp?.focus();
    nameInp?.select();
    mRoot.querySelector('#btnCancelSessFile').onclick = close;
    mRoot.querySelector('#btnConfirmSessFile').onclick = async () => {
     const rawName = (nameInp?.value || '').trim();
     if (!rawName) {
      toast('请填写文件名', '△');
      nameInp?.focus();
      return;
     }
     const hasExt = /\.[a-z0-9]{1,6}$/i.test(rawName);
     const displayTitle = hasExt ? rawName : `${rawName}.md`;
     const noteStem = displayTitle.replace(/\.md$/i, '');
     const initBody = (bodyInp?.value || '').trim() || `# ${noteStem}\n\n> 所属会话：${s.title || '新对话'}\n\n`;
     const btn = mRoot.querySelector('#btnConfirmSessFile');
     btn.disabled = true;
     let notePath = `会话文件/${noteStem}.md`;
     let localOnly = false;
     if (!isMobileUnconfigured()) {
      try {
       const created = await api.post('/api/notes/create', {
        title: noteStem,
        body: initBody,
        folder: '会话文件',
        frontmatter: { session_id: s.id, session_title: s.title || '新对话' },
       });
       if (created?.path) notePath = created.path;
      } catch {
       localOnly = true;
      }
     } else {
      localOnly = true;
     }
     try {
      const cacheBodies = JSON.parse(localStorage.getItem('kw_sess_file_bodies_v1') || '{}');
      cacheBodies[notePath] = initBody;
      localStorage.setItem('kw_sess_file_bodies_v1', JSON.stringify(cacheBodies));
     } catch {}
     const curFiles = this.getSessionFiles(s);
     const fileEntry = {
      id: `sf-${Date.now().toString(36)}`,
      title: displayTitle,
      path: notePath,
      created: new Date().toISOString(),
      localOnly,
     };
     const nextFiles = [...curFiles.filter((f) => f.path !== notePath), fileEntry];
     await this._persistSessionFiles(s, nextFiles);
     close();
     this.renderSidebarSessions();
     this.render();
     toast(`已新建文件 ${displayTitle}`, '✓', 2600);
    };
   },
  });
 }

 async openSessionFileEditorModal(sid, pathOrId) {
  const s = this.getSession(sid);
  if (!s) return;
  const files = this.getSessionFiles(s);
  const fileObj = files.find((f) => f.path === pathOrId || f.id === pathOrId);
  if (!fileObj) return;
  let content = '';
  let loadedFromServer = false;
  if (!isMobileUnconfigured() && fileObj.path) {
   try {
    const note = await api.get(`/api/notes/read?path=${encodeURIComponent(fileObj.path)}`);
    if (note && typeof (note.body ?? note.content) === 'string') {
     content = note.body ?? note.content;
     loadedFromServer = true;
    }
   } catch {}
  }
  if (!loadedFromServer) {
   try {
    const cacheBodies = JSON.parse(localStorage.getItem('kw_sess_file_bodies_v1') || '{}');
    content = cacheBodies[fileObj.path] || `# ${fileObj.title.replace(/\.md$/i, '')}\n\n`;
   } catch {}
  }
  openModal({
   title: `${fileObj.title} · 来自 ${s.title || '新对话'}`,
   width: 620,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
      <span class="tiny mono" style="color:var(--ink-3)">${esc(fileObj.path)}</span>
      <div style="display:flex;gap:6px">
       <button type="button" class="btn sm" id="btnQuoteSessFileToInput">引用到输入框</button>
       <button type="button" class="btn sm" id="btnOpenSessFileInVault">在笔记库打开</button>
      </div>
     </div>
     <textarea class="textarea mono" id="sessFileEditArea" rows="12" style="font-size:13px;line-height:1.65">${esc(content)}</textarea>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost danger" id="btnDetachSessFile" style="margin-right:auto">移出此会话</button>
    <button type="button" class="btn" id="btnCloseSessFile">关闭</button>
    <button type="button" class="btn primary" id="btnSaveSessFile">保存修改</button>
   `,
   onMount: (mRoot, close) => {
    const ta = mRoot.querySelector('#sessFileEditArea');
    mRoot.querySelector('#btnCloseSessFile').onclick = close;
    mRoot.querySelector('#btnOpenSessFileInVault').onclick = () => {
     close();
     this.app.openNoteByPath?.(fileObj.path);
    };
    mRoot.querySelector('#btnQuoteSessFileToInput').onclick = () => {
     const inp = this.root.querySelector(`#input-${this.focusedSlot}`) || this.root.querySelector('#input-0');
     if (inp) {
      const snippet = (ta?.value || '').trim().slice(0, 600);
      inp.value = `${inp.value ? inp.value + '\n' : ''}参考会话文件《${fileObj.title}》：\n${snippet}\n`;
      inp.dispatchEvent(new Event('input'));
      inp.focus();
     }
     close();
     toast('已引用会话文件到当前输入框', '✓', 1800);
    };
    mRoot.querySelector('#btnDetachSessFile').onclick = async () => {
     const next = this.getSessionFiles(s).filter((f) => f.path !== fileObj.path && f.id !== fileObj.id);
     await this._persistSessionFiles(s, next);
     close();
     this.renderSidebarSessions();
     this.render();
     toast('已从当前会话移出文件关联（原笔记仍保留在笔记库）', '✓', 2400);
    };
    mRoot.querySelector('#btnSaveSessFile').onclick = async () => {
     const nextText = ta?.value ?? '';
     try {
      const cacheBodies = JSON.parse(localStorage.getItem('kw_sess_file_bodies_v1') || '{}');
      cacheBodies[fileObj.path] = nextText;
      localStorage.setItem('kw_sess_file_bodies_v1', JSON.stringify(cacheBodies));
     } catch {}
     if (!isMobileUnconfigured() && fileObj.path) {
      try {
       await api.put('/api/notes/write', { path: fileObj.path, body: nextText });
      } catch {}
     }
     close();
     toast(`已保存 ${fileObj.title}`, '✓', 1800);
    };
   },
  });
 }

 isProjectModeSession(sOrSid) {
  const s = typeof sOrSid === 'string' ? this.getSession(sOrSid) : sOrSid;
  if (!s) return false;
  return String(s.mode || 'chat').toLowerCase() === 'project';
 }

 getSessionProjectStatus(sid) {
  const s = this.getSession(sid);
  if (!s || !this.isProjectModeSession(s)) {
   return { session_id: sid || null, project_mode: false, bound: false, project: null, approval_tier: 'ask' };
  }
  const st = this.slotState(sid);
  if (st.projectStatus && st.projectStatus.session_id === sid) {
   return st.projectStatus;
  }
  const pw = s.settings?.project_workspace;
  const rootPath = pw?.root_path || s.settings?.project_root || '';
  const tier = s.settings?.project_approval_tier || pw?.approval_tier || 'ask';
  if (rootPath) {
   return {
    session_id: sid,
    project_mode: true,
    bound: true,
    approval_tier: tier,
    project: {
     session_id: sid,
     root_path: rootPath,
     name: pw?.name || String(rootPath).split(/[\\/]/).filter(Boolean).pop() || '项目',
     teach_mode: pw?.teach_mode || 'co_build',
     source: pw?.source || 'local',
     approval_tier: tier,
    },
   };
  }
  return { session_id: sid, project_mode: true, bound: false, project: null, approval_tier: tier };
 }

 slotState(sid) {
  if (!this.cache.has(sid)) {
   this.cache.set(sid, {
    messages: [],
    context: null,
    contextUsage: null,
    logicChain: null,
    workspaceFiles: null,
    activeCodeFile: null,
    lesson: null,
    subsessions: [],
    traces: [],
    streaming: null,
    planState: null,
    projectStatus: null,
    runCheckpoints: {},
    pinnedSkills: [],
    activeSkills: [],
    quickToggles: { guided_learning: false, visual_examples: false },
    userScrolledUp: false,
    _progScrollUntil: 0,
   });
  }
  return this.cache.get(sid);
 }

 _saveLocalSessionState(sid) {
  if (!sid) return;
  const st = this.cache.get(sid);
  if (!st) return;
  try {
   const payload = {
    messages: (st.messages || []).filter((m) => m.id !== 'temp-u').slice(-80),
    logicChain: st.logicChain || null,
    contextUsage: st.contextUsage || null,
   };
   nativeStorageSet(`kw_local_msgs_v1:${sid}`, JSON.stringify(payload));
  } catch {}
 }

 _loadLocalSessionState(sid) {
  if (!sid) return false;
  try {
   const raw = nativeStorageGet(`kw_local_msgs_v1:${sid}`);
   if (!raw) return false;
   const parsed = JSON.parse(raw);
   const st = this.slotState(sid);
   if (Array.isArray(parsed.messages)) st.messages = parsed.messages;
   if (parsed.logicChain) st.logicChain = parsed.logicChain;
   if (parsed.contextUsage) st.contextUsage = parsed.contextUsage;
   st._cachedHistChars = undefined;
   st._loaded = true;
   return true;
  } catch {
   return false;
  }
 }

 async ensureLoaded(sid, { force = false } = {}) {
  if (!sid) return;
  const st = this.slotState(sid);
  if (!force && st._loaded) return;
  if (String(sid).startsWith('local-') || isMobileUnconfigured()) {
   this._loadLocalSessionState(sid);
   const syncedMsgs = await api.get(`/api/chat/sessions/${sid}/messages`).catch(() => null);
   if (Array.isArray(syncedMsgs) && syncedMsgs.length) {
    const byId = new Map();
    for (const m of st.messages || []) {
     if (m?.id) byId.set(String(m.id), m);
    }
    for (const m of syncedMsgs) {
     if (m?.id && !byId.has(String(m.id))) byId.set(String(m.id), m);
    }
    if (byId.size > (st.messages || []).length) {
     st.messages = [...byId.values()]
      .sort((a, b) => String(a.created || '').localeCompare(String(b.created || '')))
      .slice(-80);
     st._cachedHistChars = undefined;
     this._saveLocalSessionState(sid);
    }
   }
   const sLoc = this.getSession(sid);
   const localPlan = this.getSessionPlanState(sid);
   if (localPlan) {
    st.planState = localPlan;
    if (sLoc) sLoc.meta = { ...(sLoc.meta || {}), plan_state: localPlan };
   }
   st._loaded = true;
   return;
  }
  const sCurLoad = this.getSession(sid);
  const wantProjStatus = this.isProjectModeSession(sCurLoad);
  const [msgs, ctx, subs, logic, planRes, cpsRes, projRes] = await Promise.all([
   api.get(`/api/chat/sessions/${sid}/messages`).catch(() => null),
   api.get(`/api/chat/sessions/${sid}/context`).catch(() => ({})),
   api.get(`/api/chat/sessions/${sid}/subsessions`).catch(() => []),
   api.get(`/api/chat/sessions/${sid}/logic-chain`).catch(() => null),
   api.get(`/api/chat/sessions/${sid}/plan`).catch(() => null),
   api.get(`/api/chat/sessions/${sid}/checkpoints`).catch(() => null),
   wantProjStatus ? fetchActiveProjectStatus(sid).catch(() => null) : Promise.resolve(null),
  ]);
  if (Array.isArray(msgs)) {
   st.messages = msgs;
   st._cachedHistChars = undefined;
  } else {
   this._loadLocalSessionState(sid);
  }
  if (ctx && ctx.stages) st.context = ctx;
  st.subsessions = subs || [];
  if (logic) {
   st.logicChain = logic;
   if (logic.context_usage) st.contextUsage = logic.context_usage;
  }
  if (cpsRes && typeof cpsRes.by_run === 'object' && cpsRes.by_run) {
   st.runCheckpoints = { ...(st.runCheckpoints || {}), ...cpsRes.by_run };
  }
  if (projRes && typeof projRes === 'object') {
   st.projectStatus = projRes;
   const sProjSync = this.getSession(sid);
   if (sProjSync) {
    sProjSync.settings = {
     ...(sProjSync.settings || {}),
     project_mode: Boolean(projRes.project_mode),
     project_approval_tier: projRes.approval_tier || 'ask',
     ...(projRes.bound && projRes.project
      ? { project_workspace: projRes.project, project_root: projRes.project.root_path }
      : {}),
    };
   }
  }
  if (planRes && typeof planRes === 'object') {
   st.planState = planRes.active && Array.isArray(planRes.steps) && planRes.steps.length >= 3 ? planRes : null;
   const sForPlan = this.getSession(sid);
   if (sForPlan) {
    sForPlan.meta = { ...(sForPlan.meta || {}), plan_state: st.planState };
   }
  }
  if (!st.contextUsage) {
   const s = this.getSession(sid);
   if (s?.meta?.context_usage) {
    st.contextUsage = s.meta.context_usage;
   } else {
    const lastAiWithUsage = [...st.messages].reverse().find((m) => m.role === 'assistant' && m.meta?.usage);
    if (lastAiWithUsage) st.contextUsage = lastAiWithUsage.meta.usage;
   }
  }
  st._loaded = true;
 }

 /* ==================== 左侧栏会话列表 ==================== */
 _sortSessionsInPlace() {
  if (!Array.isArray(this.sessions)) return;
  this.sessions.sort((a, b) => {
   const pa = a?.pinned ? 1 : 0;
   const pb = b?.pinned ? 1 : 0;
   if (pa !== pb) return pb - pa;
   const oa = Number(a?.meta?.sort_order ?? 0) || 0;
   const ob = Number(b?.meta?.sort_order ?? 0) || 0;
   if (oa !== ob) return oa - ob;
   const sa = Number(a?.meta?._createdSeq ?? 0) || 0;
   const sb = Number(b?.meta?._createdSeq ?? 0) || 0;
   if (sa !== sb) return sb - sa;
   const ua = String(a?.updated || a?.created || '');
   const ub = String(b?.updated || b?.created || '');
   if (ua && ub && ua !== ub) return ub.localeCompare(ua);
   return 0;
  });
 }

 _persistOfflineSessionsCache() {
  try {
   cacheSet('/api/chat/sessions', this.sessions);
  } catch {}
 }

 async togglePinSession(sid) {
  const s = this.getSession(sid);
  if (!s) return;
  const nextPinned = s.pinned ? 0 : 1;
  s.pinned = nextPinned;
  if (!String(sid).startsWith('local-')) {
   try {
    const updated = await api.put(`/api/chat/sessions/${sid}`, { pinned: nextPinned });
    if (updated && typeof updated === 'object') Object.assign(s, updated);
    await this.refreshSessions();
    toast(nextPinned ? '已置顶会话' : '已取消置顶', '✓', 1800);
    return;
   } catch {}
  }
  this._sortSessionsInPlace();
  this._persistOfflineSessionsCache();
  this.renderSidebarSessions();
  toast(nextPinned ? '已置顶会话' : '已取消置顶', '✓', 1800);
 }

 async moveSessionOrder(sid, delta) {
  const s = this.getSession(sid);
  if (!s) return;
  const isPinned = Boolean(s.pinned);
  const roots = this.sessions.filter((x) => {
   const pid = x.meta?.parent_session_id || x.meta?.branch_origin?.parent_session_id;
   const isChild = pid && this.sessions.some((p) => p.id === pid);
   return !isChild && Boolean(x.pinned) === isPinned;
  });
  const idx = roots.findIndex((x) => x.id === sid);
  const targetIdx = idx + delta;
  if (idx < 0 || targetIdx < 0 || targetIdx >= roots.length) {
   toast(delta < 0 ? '已在当前分组最上方' : '已在当前分组最下方', '·', 1400);
   return;
  }
  const tmp = roots[idx];
  roots[idx] = roots[targetIdx];
  roots[targetIdx] = tmp;

  const updates = [];
  roots.forEach((item, i) => {
   const orderVal = (i + 1) * 10;
   item.meta = { ...(item.meta || {}), sort_order: orderVal };
   if (!String(item.id).startsWith('local-')) {
    updates.push(api.put(`/api/chat/sessions/${item.id}`, { meta: { sort_order: orderVal } }).catch(() => null));
   }
  });
  this._sortSessionsInPlace();
  this._persistOfflineSessionsCache();
  this.renderSidebarSessions();
  if (updates.length) await Promise.all(updates);
 }

 openSessionMorePopover(anchorBtn, sid) {
  const s = this.getSession(sid);
  if (!s) return;
  const isMob = (window.innerWidth || 1280) <= 860;
  const isArch = Boolean(s.archived) || this.archivedSessions.some((x) => x.id === sid);
  const items = isArch
   ? [
      { value: 'unarchive', icon: ICONS.unarchive, label: '恢复到会话列表' },
      { value: 'rename', icon: ICONS.edit, label: '重命名会话' },
      { value: 'del', icon: ICONS.trash, label: '永久删除此会话…' },
     ]
   : [
      { value: 'new-file', icon: ICONS.filePlus, label: '在此会话下新建文件…' },
      { value: 'archive', icon: ICONS.archive, label: '归档会话（可随时找回）' },
      { value: 'pin', icon: s.pinned ? ICONS.pinFilled : ICONS.pin, label: s.pinned ? '取消置顶' : '置顶会话' },
      { value: 'up', icon: ICONS.arrowUp, label: '上移一位' },
      { value: 'down', icon: ICONS.down, label: '下移一位' },
      { value: 'rename', icon: ICONS.edit, label: '重命名会话' },
      ...(!String(sid).startsWith('local-') ? [{ value: 'fork', icon: ICONS.branch, label: '分出新对话' }] : []),
      ...(!isMob ? [{ value: 'split', icon: ICONS.split, label: '右侧双栏并排打开' }] : []),
      { value: 'del', icon: ICONS.trash, label: '永久删除此会话…' },
     ];
  openPopover(
   anchorBtn,
   items,
   null,
   async (act) => {
    if (act === 'new-file') this.openCreateSessionFileModal(sid);
    else if (act === 'archive') await this.archiveSession(sid);
    else if (act === 'unarchive') await this.unarchiveSession(sid);
    else if (act === 'pin') await this.togglePinSession(sid);
    else if (act === 'up') await this.moveSessionOrder(sid, -1);
    else if (act === 'down') await this.moveSessionOrder(sid, 1);
    else if (act === 'rename') this.openRenameSessionModal?.(s);
    else if (act === 'fork') await this.forkSession(sid);
    else if (act === 'split') await this.openInSplit(sid);
    else if (act === 'del') this.confirmDeleteSession(sid);
   },
   { width: 204 }
  );
 }

 renderSidebarSessions() {
  const box = document.getElementById('sessionList');
  if (!box) return;
  const byParent = new Map();
  const roots = [];
  for (const s of this.sessions) {
   const pid = s.meta?.parent_session_id || s.meta?.branch_origin?.parent_session_id;
   if (pid && this.sessions.some((x) => x.id === pid)) {
    if (!byParent.has(pid)) byParent.set(pid, []);
    byParent.get(pid).push(s);
   } else {
    roots.push(s);
   }
  }
  const pinned = roots.filter((s) => s.pinned);
  const normal = roots.filter((s) => !s.pinned);
  const archived = Array.isArray(this.archivedSessions) ? this.archivedSessions : [];

  const renderFilesSubtree = (s) => {
   const files = this.getSessionFiles(s);
   if (!files.length) return '';
   return `
    <div class="sess-files-tree" data-files-for="${esc(s.id)}">
     ${files
      .map(
       (f) => `
       <button type="button" class="sess-file-row" data-sess-file="${esc(f.path || f.id)}" data-sid="${esc(s.id)}" title="点击查看或编辑会话文件：${esc(f.title)}">
        <span class="sess-file-ico">${ICONS.file}</span>
        <span class="sess-file-name">${esc(f.title)}</span>
       </button>`
      )
      .join('')}
    </div>`;
  };

  const itemHTML = (s, isSub = false) => {
   const m = MODE_MAP[s.mode] || MODE_MAP.chat;
   const isAct = s.id === this.activeSid || s.id === this.splitSid;
   const isIncog = Boolean(s.meta?.incognito);
   const iconHTML = isSub ? ICONS.subSession : (isIncog ? ICONS.incognito : (s.meta?.subagent_role ? ICONS.branch : (m.icon || m.sym)));
   const children = byParent.get(s.id) || [];
   const fileCount = this.getSessionFiles(s).length;
   return `
    <div class="sess-item-block">
     <div class="sess-item ${isAct ? 'active' : ''} ${isSub ? 'sub' : ''} ${s.pinned ? 'is-pinned-row' : ''} ${isIncog ? 'is-incognito-row' : ''}" data-sid="${esc(s.id)}">
      <span class="sess-sym" style="display:inline-grid;place-items:center" title="${esc(isIncog ? '临时无痕对话' : isSub ? `分叉子会话 · ${m.label}` : m.label)}">${iconHTML}</span>
      <span class="sess-title">${esc(s.title || '新对话')}</span>
      ${isIncog ? '<span class="sess-incog-tag" title="临时无痕对话 · 不参考也不写入个人记忆与知识网">无痕</span>' : ''}
      ${fileCount ? `<span class="sess-file-cnt mono" title="此会话下含 ${fileCount} 个关联文件">${fileCount}</span>` : ''}
      <span class="sess-acts">
       <button type="button" class="sess-pin-btn ${s.pinned ? 'is-pinned' : ''}" data-act="pin" title="${s.pinned ? '取消置顶' : '置顶会话'}" aria-label="${s.pinned ? '取消置顶' : '置顶会话'}">${s.pinned ? ICONS.pinFilled : ICONS.pin}</button>
       <button type="button" class="sess-more-btn" data-act="more" title="更多操作（新建文件、归档、重命名、分叉或永久删除）" aria-label="更多会话操作">${ICONS.more}</button>
      </span>
     </div>
     ${renderFilesSubtree(s)}
    </div>
    ${children.map((c) => itemHTML(c, true)).join('')}
   `;
  };

  const archivedItemHTML = (s) => {
   const m = MODE_MAP[s.mode] || MODE_MAP.chat;
   const fileCount = this.getSessionFiles(s).length;
   return `
    <div class="sess-item sess-archived-row" data-sid="${esc(s.id)}" data-archived-row="1">
     <span class="sess-sym" style="display:inline-grid;place-items:center" title="已归档 · ${esc(m.label)}">${ICONS.archive}</span>
     <span class="sess-title">${esc(s.title || '新对话')}${fileCount ? ` (${fileCount}文件)` : ''}</span>
     <span class="sess-acts is-arch-acts">
      <button type="button" class="sess-restore-btn" data-act="unarchive" title="恢复此会话到会话列表" aria-label="恢复会话">${ICONS.unarchive}<span>恢复</span></button>
      <button type="button" class="sess-more-btn" data-act="more" title="重命名或永久删除" aria-label="更多归档会话操作">${ICONS.more}</button>
     </span>
    </div>`;
  };

  const maxNormal = this._sidebarSessionLimit || 30;
  const visibleNormal = normal.slice(0, maxNormal);
  const moreNormal = normal.length - visibleNormal.length;
  const loadFold = (k, defVal = false) => {
   try {
    const v = localStorage.getItem(k);
    if (v === null) return defVal;
    return v === '1';
   } catch {
    return defVal;
   }
  };
  const pinFold = loadFold('kw_sb_fold_pin', false);
  const normFold = loadFold('kw_sb_fold_sess', false);
  const archFold = loadFold('kw_sb_fold_arch', archived.length === 0);

  box.innerHTML =
   (pinned.length
    ? `<div class="kw-sb-grp ${pinFold ? 'is-folded' : ''}" data-sb-grp="pin">
        <button type="button" class="sb-group-label kw-sb-grp-btn" data-sb-fold="kw_sb_fold_pin" aria-expanded="${pinFold ? 'false' : 'true'}">
         <span class="kw-sb-chev">${ICONS.chevRight}</span>
         <span>${esc(t('sidebar.pinned'))}</span>
         <span class="kw-num" style="margin-left:auto">${pinned.length}</span>
        </button>
        <div class="kw-sb-grp-body">${pinned.map((s) => itemHTML(s)).join('')}</div>
       </div>`
    : '') +
   `<div class="kw-sb-grp ${normFold ? 'is-folded' : ''}" data-sb-grp="sess">
     <button type="button" class="sb-group-label kw-sb-grp-btn" data-sb-fold="kw_sb_fold_sess" aria-expanded="${normFold ? 'false' : 'true'}">
      <span class="kw-sb-chev">${ICONS.chevRight}</span>
      <span>${esc(t('sidebar.sessions'))}</span>
      <span class="kw-num" style="margin-left:auto">${normal.length}</span>
     </button>
     <div class="kw-sb-grp-body">
      ${visibleNormal.length ? visibleNormal.map((s) => itemHTML(s)).join('') : `<div class="tiny" style="padding:8px">${esc(t('sidebar.no_sessions'))}</div>`}
      ${moreNormal > 0 ? `<button type="button" class="btn sm ghost" id="btnSbLoadMoreSess" style="width:100%;margin-top:6px;justify-content:center">展开更多历史会话（剩余 ${moreNormal} 条）</button>` : ''}
     </div>
    </div>` +
   `<div class="kw-sb-grp ${archFold ? 'is-folded' : ''}" data-sb-grp="archived">
     <button type="button" class="sb-group-label kw-sb-grp-btn" data-sb-fold="kw_sb_fold_arch" aria-expanded="${archFold ? 'false' : 'true'}">
      <span class="kw-sb-chev">${ICONS.chevRight}</span>
      <span>${esc(t('sidebar.archived'))}</span>
      <span class="kw-num" style="margin-left:auto">${archived.length}</span>
     </button>
     <div class="kw-sb-grp-body">
      ${
       archived.length
        ? archived.map((s) => archivedItemHTML(s)).join('')
        : `<div class="tiny" style="padding:8px;color:var(--ink-3)">归档后的会话会安静保存在此，随时可一键恢复，避免误删。</div>`
      }
     </div>
    </div>`;

  box.querySelectorAll('[data-sb-fold]').forEach((btn) => {
   btn.onclick = () => {
    const grp = btn.closest('.kw-sb-grp');
    const folded = grp.classList.toggle('is-folded');
    btn.setAttribute('aria-expanded', folded ? 'false' : 'true');
    try { localStorage.setItem(btn.dataset.sbFold, folded ? '1' : '0'); } catch {}
   };
  });

  box.querySelector('#btnSbLoadMoreSess')?.addEventListener('click', () => {
   this._sidebarSessionLimit = (this._sidebarSessionLimit || 30) + 30;
   this.renderSidebarSessions();
  });

  box.querySelectorAll('[data-sess-file]').forEach((fBtn) => {
   fBtn.onclick = (e) => {
    e.stopPropagation();
    this.openSessionFileEditorModal(fBtn.dataset.sid, fBtn.dataset.sessFile);
   };
  });

  box.querySelectorAll('.sess-item').forEach((row) => {
   row.onclick = async (e) => {
    const actBtn = e.target.closest('[data-act]');
    const sid = row.dataset.sid;
    if (actBtn) {
     e.stopPropagation();
     const act = actBtn.dataset.act;
     if (act === 'new-file') this.openCreateSessionFileModal(sid);
     else if (act === 'archive') await this.archiveSession(sid);
     else if (act === 'unarchive') await this.unarchiveSession(sid);
     else if (act === 'split') await this.openInSplit(sid);
     else if (act === 'fork') await this.forkSession(sid);
     else if (act === 'pin') await this.togglePinSession(sid);
     else if (act === 'del') this.confirmDeleteSession(sid);
     else if (act === 'more') this.openSessionMorePopover(actBtn, sid);
     return;
    }
    if (row.dataset.archivedRow === '1') {
     await this.unarchiveSession(sid);
     return;
    }
    if (this.app.currentView !== 'chat') {
     this.homeMode = 'chat';
     await this.app.switchView('chat', null, e);
    } else if (this.homeMode !== 'chat') {
     await this.setHomeMode('chat', e);
    }
    await this.selectSession(sid, e);
    if ((window.innerWidth || 1280) <= 860) {
     document.getElementById('sidebar')?.classList.remove('mobile-open');
    }
   };
  });
 }

 async createNewSession(mode = 'chat', initialPrompt = '', title = '', originEvOrEl = null, opts = {}) {
  const now = performance.now();
  const targetSlot = opts?.targetSlot === 1 && (window.innerWidth || 1280) > 860 ? 1 : 0;
  // 短防抖（180ms 拦截误触双击，包括带初始提示词的按钮）
  if (this._creatingSessLock || now < (this._createSessCooldownUntil || 0)) {
   return this.getSession(targetSlot === 1 && this.splitSid ? this.splitSid : this.activeSid);
  }
  const topic = String(opts?.topic || '').trim();
  const reuseExisting = Boolean(opts?.reuseExisting);
  if (reuseExisting && (topic || title)) {
   const needle = (topic || title).toLowerCase();
   const existing = (this.sessions || []).find((s) => {
    if (s.archived || s.ended) return false;
    if (mode && s.mode && s.mode !== mode) return false;
    const st = String(s.topic || '').trim().toLowerCase();
    const stitle = String(s.title || '').trim().toLowerCase();
    return (st && st === needle) || (title && stitle === title.toLowerCase()) || (topic && stitle.endsWith(`· ${needle}`));
   });
   if (existing) {
    await this.selectSession(existing.id, originEvOrEl, opts?.targetSlot !== undefined ? { targetSlot } : {});
    return existing;
   }
  }
  this._creatingSessLock = true;
  this._createSessCooldownUntil = now + 180;

  try {
   closePopover();
   this.app?.closeAllMobileDrawers?.();

   const isEn = getUiLang() === 'en';
   const isIncognito = Boolean(opts?.incognito);
   const fallbackTitle =
    title ||
    (isIncognito
     ? isEn
       ? 'Temporary Incognito Chat'
       : '临时无痕对话'
     : mode === 'project'
       ? isEn
         ? 'Project Mode Chat'
         : '工程项目对话'
       : mode === 'chat'
         ? isEn
           ? 'New Chat'
           : '新对话'
         : `${MODE_MAP[mode]?.label || '学习'}会话`);
   const unpinnedOrders = (this.sessions || [])
    .filter((x) => !x?.pinned)
    .map((x) => Number(x?.meta?.sort_order ?? 0) || 0);
   const nextSortOrder = (unpinnedOrders.length ? Math.min(0, ...unpinnedOrders) : 0) - 1;
   this._sessionCreateSeq = (this._sessionCreateSeq || 0) + 1;
   const seq = this._sessionCreateSeq;
   const tsMs = Math.max(Date.now(), (this._lastCreatedTs || 0) + 2);
   this._lastCreatedTs = tsMs;
   const isoNow = new Date(tsMs).toISOString();

   const tempId = `local-${tsMs}-${seq}-${Math.random().toString(36).slice(2, 5)}`;
   const localSess = {
    id: tempId,
    mode,
    title: fallbackTitle,
    pinned: 0,
    kb_ids: [],
    settings: mode === 'project' ? { project_mode: true, project_approval_tier: 'ask' } : {},
    meta: { sort_order: nextSortOrder, _createdSeq: seq, ...(isIncognito ? { incognito: true } : {}) },
    created: isoNow,
    updated: isoNow,
    offline_local: true,
    _syncing: true,
   };
   // 1) 乐观零延迟建窗：立刻置顶于普通会话第一位并打开进入，不阻塞主线程
   this.sessions.unshift(localSess);
   this._sortSessionsInPlace();
   this._persistOfflineSessionsCache();
   if (!this.openTabs.includes(tempId)) this.openTabs.unshift(tempId);
   if (targetSlot === 1) {
    this.splitSid = tempId;
    this.focusedSlot = 1;
   } else {
    this.activeSid = tempId;
    this.focusedSlot = 0;
   }
   this._highlightCiteNum = null;
   this._highlightCiteMid = null;
   const st = this.slotState(tempId);
   st._loaded = true;

   this.homeMode = 'chat';
   if ((window.innerWidth || 1280) <= 920) {
    this.inspectorOpen = false;
   }
   if (this.app.currentView !== 'chat') {
    await this.app.switchView('chat', null, originEvOrEl);
   } else {
    this.render();
    this.app.syncNavShape?.();
    this._animateActiveChatPane(targetSlot === 1 ? 1 : 0);
   }
   this.renderSidebarSessions();
   const sbList = document.getElementById('sessionList');
   if (sbList) sbList.scrollTop = 0;

   // 2) 若已连接电脑后端，后台静默升级为服务端持久化会话 ID，并保留置顶顺序不跳动
   const syncToBackend = async () => {
    if (isMobileUnconfigured()) {
     localSess._syncing = false;
     return localSess;
    }
    try {
     const created = await api.post('/api/chat/sessions', {
      mode,
      title: fallbackTitle,
      ...(topic ? { topic } : {}),
      ...(reuseExisting ? { reuse_existing: true } : {}),
      ...(isIncognito ? { incognito: true } : {}),
     });
     if (created?.id) {
      const oldId = localSess.id;
      const curSt = this.cache.get(oldId);
      const keepOrder = localSess.meta?.sort_order;
      const keepSeq = localSess.meta?._createdSeq;
      if (curSt && (curSt.streaming || curSt.messages?.length > 0)) {
       localSess._pendingServerId = created.id;
       localSess._syncing = false;
       return localSess;
      }
      const keepMode = localSess.mode;
      const nextMeta = { ...(localSess.meta || {}), ...(created.meta || {}), sort_order: keepOrder, _createdSeq: keepSeq };
      const nextSettings = { ...(created.settings || {}), ...(localSess.settings || {}) };
      Object.assign(localSess, created, {
       mode: keepMode || created.mode,
       meta: nextMeta,
       settings: nextSettings,
       updated: isoNow,
       offline_local: false,
       _syncing: false,
      });
      const patch = { meta: { sort_order: keepOrder, ...(isIncognito ? { incognito: true } : {}) } };
      if (keepMode && keepMode !== created.mode) patch.mode = keepMode;
      api.put(`/api/chat/sessions/${created.id}`, patch).catch(() => {});
      if (this.cache.has(oldId)) {
       const cachedSt = this.cache.get(oldId);
       this.cache.delete(oldId);
       this.cache.set(created.id, cachedSt);
      }
      this.openTabs = this.openTabs.map((id) => (id === oldId ? created.id : id));
      if (this.activeSid === oldId) this.activeSid = created.id;
      if (this.splitSid === oldId) this.splitSid = created.id;
      this._sortSessionsInPlace();
      this._persistOfflineSessionsCache();
      this.renderSidebarSessions();
      qsAttr(this.root, 'data-pane-sid', oldId).forEach((el) => {
       el.dataset.paneSid = created.id;
      });
      qsAttr(this.root, 'data-send-btn', oldId).forEach((el) => {
       el.dataset.sendBtn = created.id;
      });
      qsAttr(this.root, 'data-effort-pill', oldId).forEach((el) => {
       el.dataset.effortPill = created.id;
      });
      qsAttr(this.root, 'data-ctx-ring', oldId).forEach((el) => {
       el.dataset.ctxRing = created.id;
      });
      qsAttr(this.root, 'data-project-mode-banner', oldId).forEach((el) => {
       el.dataset.projectModeBanner = created.id;
      });
      qsAttr(this.root, 'data-project-mode-toolbar', oldId).forEach((el) => {
       el.dataset.projectModeToolbar = created.id;
      });
      qsAttr(this.root, 'data-proj-tier-badge', oldId).forEach((el) => {
       el.dataset.projTierBadge = created.id;
      });
      qsAttr(this.root, 'data-reset-proj-tier', oldId).forEach((el) => {
       el.dataset.resetProjTier = created.id;
      });
      qsAttr(this.root, 'data-incognito-bar', oldId).forEach((el) => {
       el.dataset.incognitoBar = created.id;
      });
      qsAttr(this.root, 'data-exit-incognito', oldId).forEach((el) => {
       el.dataset.exitIncognito = created.id;
      });
     }
    } catch {}
    localSess._syncing = false;
    return localSess;
   };

   localSess._syncPromise = syncToBackend();
   if (initialPrompt) {
    await localSess._syncPromise;
    await this.sendMessage(localSess.id, initialPrompt);
   }
   return localSess;
  } finally {
   this._creatingSessLock = false;
  }
 }

 async selectSession(sid, originEvOrEl = null, opts = {}) {
  if (!sid) return;
  this._snapshotLiveComposerDrafts();
  closePopover();
  document.getElementById('sidebar')?.classList.remove('mobile-open');
  if (!this.openTabs.includes(sid)) this.openTabs.push(sid);
  const hasExplicitSlot = opts && (opts.targetSlot === 0 || opts.targetSlot === 1);
  if (hasExplicitSlot) {
   if (opts.targetSlot === 1) {
    if (this.splitSid && sid === this.activeSid) {
     const prevSplit = this.splitSid;
     this.activeSid = prevSplit;
     this.splitSid = sid;
    } else {
     this.splitSid = sid;
    }
    this.focusedSlot = 1;
   } else {
    if (this.splitSid && sid === this.splitSid) {
     const prevActive = this.activeSid;
     this.splitSid = prevActive;
     this.activeSid = sid;
    } else {
     this.activeSid = sid;
    }
    this.focusedSlot = 0;
   }
  } else if (this.splitSid) {
   if (sid === this.activeSid) {
    this.focusedSlot = 0;
   } else if (sid === this.splitSid) {
    this.focusedSlot = 1;
   } else if (this.focusedSlot === 1) {
    this.splitSid = sid;
   } else {
    this.activeSid = sid;
   }
  } else {
   this.activeSid = sid;
   this.focusedSlot = 0;
  }
  this._highlightCiteNum = null;
  this._highlightCiteMid = null;
  const st = this.slotState(sid);
  const needAsyncLoad = !st._loaded;
  if (needAsyncLoad && (String(sid).startsWith('local-') || isMobileUnconfigured())) {
   this._loadLocalSessionState(sid);
   st._loaded = false;
  }
  this.homeMode = 'chat';
  if (this.app.currentView !== 'chat') {
   await this.app.switchView('chat', null, originEvOrEl);
  } else {
   this.render();
   this.app.syncNavShape?.();
   this._animateActiveChatPane(this.focusedSlot || 0);
  }
  this.renderSidebarSessions();
  if (needAsyncLoad) {
   this.ensureLoaded(sid)
    .then(() => {
     if (this.activeSid === sid || this.splitSid === sid) {
      this.render();
     }
    })
    .catch(() => {});
  }
 }

 _animateActiveChatPane(slotIdx = 0) {
  if (isReducedMotion() || document.documentElement.dataset.uiMotion === '0') return;
  const host = document.getElementById(`msgs-${slotIdx}`) || this.root?.querySelector(`.chat-pane[data-slot="${slotIdx}"] .messages-scroll`);
  if (!host || typeof host.animate !== 'function') return;
  host.animate(
   [
    { opacity: 0, transform: 'translate3d(0, 7px, 0)' },
    { opacity: 1, transform: 'translate3d(0, 0, 0)' },
   ],
   { duration: scaledMs(220), easing: 'cubic-bezier(0.16, 1, 0.3, 1)' }
  );
 }

 async openSubSessionInSplit(childId, originEvOrEl = null) {
  const cleanId = String(childId || '').trim();
  if (!cleanId) return;
  try {
   if (!this.getSession(cleanId)) {
    await this.refreshSessions().catch(() => {});
   }
   if (!this.getSession(cleanId) && !isMobileUnconfigured()) {
    const detail = await api.get(`/api/chat/sessions/${encodeURIComponent(cleanId)}`).catch(() => null);
    const sessObj = detail?.session || (detail && detail.id ? detail : null);
    if (sessObj?.id) {
     if (!this.sessions.some((x) => x.id === sessObj.id)) {
      this.sessions.unshift(sessObj);
     }
     if (Array.isArray(detail?.messages)) {
      const stSub = this.slotState(sessObj.id);
      stSub.messages = detail.messages;
      stSub._loaded = true;
     }
    }
   }
   if (!this.getSession(cleanId)) {
    toast('未找到该子会话记录，请刷新后重试', '△');
    return;
   }
   await this.openInSplit(cleanId, originEvOrEl);
  } catch (e) {
   toast(e?.message || '打开子会话失败', '✕');
  }
 }

 _inferSessionSubjectFolder(s) {
  const genericSet = new Set(['学习笔记', '综合笔记', '未分类', '通用', '其他', '默认']);
  const metaSubj = String(s?.meta?.subject || '').trim();
  if (metaSubj && !genericSet.has(metaSubj)) return metaSubj;
  const text = `${s?.topic || ''} ${s?.title || ''}`.trim();
  if (!text) return '';
  const rules = [
   [/英语|雅思|托福|四级|六级|长难句|阅读理解|完形填空|翻译|作文|词汇|English|IELTS|TOEFL/i, '英语'],
   [/政治|马原|毛中特|史纲|思修|肖秀荣|唯物|辩证|矛盾|剩余价值|思想政治/, '政治'],
   [/操作系统|虚拟内存|页表|进程|线程|死锁|调度|信号量|PV操作|页面置换|CLOCK|LRU|物理地址|逻辑地址|\bEAT\b|有效访问时间/i, '操作系统'],
   [/计算机组成|计组|Cache|缓存|流水线|指令系统|总线|ALU|补码|IEEE\s*754|存储层次|组相联|主存地址|行列遍历/i, '计算机组成原理'],
   [/数据结构|算法|二叉树|红黑树|B树|图遍历|BFS|DFS|Dijkstra|动态规划|排序|哈希表|链表|图论/i, '数据结构与算法'],
   [/计算机网络|计网|TCP|UDP|HTTP|IP协议|路由|拥塞控制|滑动窗口|OSI|DNS|ARP/i, '计算机网络'],
   [/高数|高等数学|微积分|线代|线性代数|概率论|数理统计|二重积分|换序|微分方程|级数|极限|中值定理|特征值|矩阵/, '高等数学'],
   [/嵌入式|STM32|单片机|寄存器|中断|NVIC|UART|I2C|SPI|DMA|PWM|RTOS|FreeRTOS|模拟电路|数字电路/i, '嵌入式与电子'],
   [/数据库|SQL|索引|事务|B\+树|范式|锁机制/i, '数据库'],
   [/物理|力学|电磁|热力学|量子|光学/, '物理'],
  ];
  for (const [re, subj] of rules) {
   if (re.test(text)) return subj;
  }
  return '';
 }

 _buildCleanQuoteSnippet(rawText, maxLen = 110) {
  const stripped = String(rawText || '')
   .replace(/```[\s\S]*?```/g, ' ')
   .replace(/^\s*\|.*$/gm, ' ')
   .replace(/^\s*#{1,6}\s*/gm, '')
   .replace(/^\s*>\s*/gm, '')
   .replace(/[*_`~]+/g, '')
   .replace(/\s+/g, ' ')
   .trim();
  if (!stripped) return '';
  const sentences = stripped.match(/[^。！？.!?]+[。！？.!?]?/g) || [stripped];
  let out = '';
  for (const seg of sentences) {
   const s = seg.trim();
   if (!s) continue;
   if (!out) {
    out = s;
   } else if ((out + ' ' + s).length <= maxLen) {
    out = `${out} ${s}`;
   } else {
    break;
   }
   if (out.length >= 64) break;
  }
  if (out.length > maxLen) {
   const cut = out.slice(0, maxLen);
   const lastPunc = Math.max(cut.lastIndexOf('，'), cut.lastIndexOf('；'), cut.lastIndexOf('：'), cut.lastIndexOf(','), cut.lastIndexOf(' '));
   out = `${(lastPunc > 40 ? cut.slice(0, lastPunc) : cut).trim()}…`;
  }
  return out;
 }

 async openInSplit(sid, originEvOrEl = null) {
  // 手机/窄屏（<=860px）彻底禁用多栏与分屏，绝不写入 splitSid 也不弹误导提示
  if ((window.innerWidth || 1280) <= 860) {
   this.splitSid = null;
   this.focusedSlot = 0;
   if (sid && sid !== this.activeSid) {
    await this.selectSession(sid, originEvOrEl);
   }
   return;
  }
  if (sid === this.activeSid) {
   const other = this.sessions.find((s) => s.id !== sid);
   if (other) sid = other.id;
   else {
    try {
     const created = await api.post('/api/chat/sessions', { mode: 'chat', title: '并排对照会话' });
     await this.refreshSessions();
     sid = created.id;
    } catch {
     const localId = `local-split-${Date.now()}`;
     const isoNow = new Date().toISOString();
     this.sessions.push({
      id: localId,
      mode: 'chat',
      title: '并排对照会话',
      pinned: 0,
      kb_ids: [],
      settings: {},
      meta: {},
      created: isoNow,
      updated: isoNow,
      offline_local: true,
     });
     this._persistOfflineSessionsCache();
     sid = localId;
    }
   }
  }
  if (!this.openTabs.includes(sid)) this.openTabs.push(sid);
  this.splitSid = sid;
  this.focusedSlot = 1;
  await this.ensureLoaded(sid);
  await this.setHomeMode('chat', originEvOrEl);
  this.renderSidebarSessions();
  toast('已开启多栏并排会话对照', '⫿');
 }

 async forkSession(sid, uptoMsgId = null, anchorEl = null) {
  const execFork = async (compact = true) => {
   if (compact) toast('正在浓缩前文为精炼承接摘要并分叉…', '⑂');
   let forked = null;
   if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
    forked = await api
     .post(`/api/chat/sessions/${sid}/fork`, {
      upto_message_id: uptoMsgId,
      compact,
     })
     .catch(() => null);
   }
   if (forked?.id) {
    await this.refreshSessions();
    if (!this.openTabs.includes(forked.id)) this.openTabs.push(forked.id);
    this.activeSid = forked.id;
    await this.ensureLoaded(forked.id);
   } else {
    // 手机独立直连/离线模式本地精炼分叉回退
    const src = this.getSession(sid);
    const srcSt = this.slotState(sid);
    const allMsgs = srcSt?.messages || [];
    const cutIdx = uptoMsgId ? allMsgs.findIndex((m) => m.id === uptoMsgId) : allMsgs.length - 1;
    const keptAll = cutIdx >= 0 ? allMsgs.slice(0, cutIdx + 1) : allMsgs;
    const digestLines = keptAll
     .filter((m) => m.role === 'user' || m.role === 'assistant')
     .slice(-6)
     .map((m) => `${m.role === 'user' ? '问' : '答'}：${String(m.content || '').replace(/<uploaded_file[\s\S]*?<\/uploaded_file>/gi, '[附件已提炼]').replace(/\s+/g, ' ').trim().slice(0, 88)}`);
    const digest = `核心议题：${src?.title || '分支探讨'}\n${digestLines.join('\n')}`.slice(0, 420);
    const localId = `local-fork-${Date.now().toString(36)}`;
    forked = {
     id: localId,
     title: `${src?.title || '分支探讨'} · 分支`,
     mode: src?.mode || 'chat',
     parent_id: sid,
     summary: compact ? digest : src?.summary || '',
     meta: {
      branch_origin: {
       parent_id: sid,
       parent_title: src?.title || '原会话',
       compact,
       summary_digest: compact ? digest : '',
       source_msg_count: keptAll.length,
      },
     },
     updated: new Date().toISOString(),
     offline_local: true,
    };
    this.sessions.unshift(forked);
    this.cache.set(localId, {
     messages: compact ? keptAll.slice(-2) : keptAll.slice(),
     pendingUploads: [],
     streaming: false,
    });
    if (!this.openTabs.includes(localId)) this.openTabs.push(localId);
    this.activeSid = localId;
    this._persistOfflineSessionsCache();
   }
   this.render();
   this.renderSidebarSessions();
   toast(
    compact ? `已精炼分叉：${forked.title}（已浓缩前文，省去冗长上下文）` : `已完整分叉：${forked.title}`,
    '⑂'
   );
  };
  if (anchorEl && typeof anchorEl.getBoundingClientRect === 'function') {
   openPopover(
    anchorEl,
    [
     {
      value: 'compact',
      icon: ICONS.branch,
      label: '精炼分叉（推荐 · 省上下文）',
      sub: '将前文与附件浓缩为 ~350 字承接摘要，仅保留锚点轮次，速度更快、缓存命中更高',
     },
     {
      value: 'full',
      icon: ICONS.notes,
      label: '完整原文分叉',
      sub: '完整复制该节点前的全部历史原文消息',
     },
    ],
    'compact',
    (choice) => execFork(choice !== 'full'),
    { headerTitle: '选择分叉继承方式', width: 310 }
   );
   return;
  }
  await execFork(true);
 }

 async archiveSession(sid) {
  const s = this.sessions.find((x) => x.id === sid);
  if (!s) return;
  const archItem = { ...s, archived: 1, pinned: 0 };
  if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
   try {
    const updated = await api.put(`/api/chat/sessions/${sid}`, { archived: 1, pinned: 0 });
    if (updated && typeof updated === 'object') Object.assign(archItem, updated, { archived: 1 });
   } catch {}
  }
  this.sessions = this.sessions.filter((x) => x.id !== sid);
  this.archivedSessions = [archItem, ...(this.archivedSessions || []).filter((x) => x.id !== sid)];
  this._saveLocalArchivedSessions();
  try { localStorage.setItem('kw_sb_fold_arch', '0'); } catch {}
  this.openTabs = this.openTabs.filter((id) => id !== sid);
  if (this.splitSid === sid) this.splitSid = null;
  if (!this.sessions.length) {
   this._ensureFallbackLocalSession();
  }
  this._persistOfflineSessionsCache();
  if (this.activeSid === sid || !this.sessions.some((x) => x.id === this.activeSid)) {
   this.activeSid = this.openTabs[0] || this.sessions[0]?.id || this._getOrMakeDraftSession().id;
   if (!this.openTabs.includes(this.activeSid)) this.openTabs.unshift(this.activeSid);
   await this.ensureLoaded(this.activeSid).catch(() => {});
  }
  this.render();
  this.renderSidebarSessions();
  toast(`已归档 ${s.title || '新对话'}，在侧栏底部的 已归档 里随时能恢复`, '✓', 2800);
 }

 async unarchiveSession(sid) {
  const s = (this.archivedSessions || []).find((x) => x.id === sid);
  if (!s) return;
  const restored = { ...s, archived: 0 };
  if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
   try {
    const updated = await api.put(`/api/chat/sessions/${sid}`, { archived: 0 });
    if (updated && typeof updated === 'object') Object.assign(restored, updated, { archived: 0 });
   } catch {}
  }
  this.archivedSessions = (this.archivedSessions || []).filter((x) => x.id !== sid);
  this._saveLocalArchivedSessions();
  this.sessions = [restored, ...this.sessions.filter((x) => x.id !== sid)];
  this._sortSessionsInPlace();
  this._persistOfflineSessionsCache();
  if (!this.openTabs.includes(restored.id)) this.openTabs.unshift(restored.id);
  this.activeSid = restored.id;
  await this.ensureLoaded(restored.id).catch(() => {});
  if (this.app.currentView !== 'chat') {
   this.homeMode = 'chat';
   await this.app.switchView('chat', null);
  } else if (this.homeMode !== 'chat') {
   await this.setHomeMode('chat');
  } else {
   this.render();
  }
  this.renderSidebarSessions();
  toast(`已恢复对话 ${restored.title || '新对话'}`, '✓', 2200);
 }

 confirmDeleteSession(sid) {
  const s = this.getSession(sid);
  if (!s) return;
  const isArch = Boolean(s.archived) || this.archivedSessions.some((x) => x.id === sid);
  const files = this.getSessionFiles(s);
  openModal({
   title: '确认永久删除此会话？',
   width: 440,
   bodyHTML: `
    <div style="display:grid;gap:10px;line-height:1.6">
     <div style="font-size:13.5px;color:var(--ink)">
      将永久删除对话 <strong>${esc(s.title || '新对话')}</strong> 和里面的聊天记录，删掉后无法恢复。
     </div>
     ${
      files.length
       ? `<div class="tiny" style="color:var(--ink-2)">提示：这段对话里的 ${files.length} 个文件还会留在笔记库的 会话文件 目录中，不会被删掉。</div>`
       : ''
     }
     ${
      !isArch
       ? `<div class="tiny" style="padding:8px 10px;border:1px solid var(--line-2);border-radius:8px;background:var(--bg-subtle);color:var(--ink-2)">
           如果只是暂时不看，可以先选 <strong>归档保留</strong>——从列表收起，随时能在侧栏底部的 已归档 里一键找回。
          </div>`
       : ''
     }
    </div>
   `,
   footHTML: `
    <button type="button" class="btn" id="btnCancelDelSess">取消</button>
    ${!isArch ? `<button type="button" class="btn accent" id="btnArchiveInstead">${ICONS.archive}<span>改为归档保留</span></button>` : ''}
    <button type="button" class="btn danger" id="btnConfirmPermanentDel">确认永久删除</button>
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCancelDelSess').onclick = close;
    const archBtn = mRoot.querySelector('#btnArchiveInstead');
    if (archBtn) {
     archBtn.onclick = async () => {
      close();
      await this.archiveSession(sid);
     };
    }
    mRoot.querySelector('#btnConfirmPermanentDel').onclick = async () => {
     close();
     await this.deleteSession(sid);
    };
   },
  });
 }

 async deleteSession(sid, opts = {}) {
  let backendSynced = false;
  if (!String(sid).startsWith('local-')) {
   try {
    await api.del(`/api/chat/sessions/${sid}`);
    backendSynced = true;
   } catch {}
  }
  this.sessions = this.sessions.filter((x) => x.id !== sid);
  this.archivedSessions = (this.archivedSessions || []).filter((x) => x.id !== sid);
  this._saveLocalArchivedSessions();
  this._saveLocalSessFiles(sid, []);
  this.cache.delete(sid);
  this.openTabs = this.openTabs.filter((id) => id !== sid);
  if (this.splitSid === sid) this.splitSid = null;
  if (backendSynced) {
   await this.refreshSessions();
  }
  if (!this.sessions.length) {
   this._ensureFallbackLocalSession();
  }
  this._persistOfflineSessionsCache();
  if (this.activeSid === sid || !this.getSession(this.activeSid)) {
   this.activeSid = this.openTabs[0] || this.sessions[0]?.id || this._getOrMakeDraftSession().id;
   if (!this.openTabs.includes(this.activeSid)) this.openTabs.unshift(this.activeSid);
   await this.ensureLoaded(this.activeSid).catch(() => {});
  }
  this.render();
  this.renderSidebarSessions();
  toast(opts?.toastText || '已删除会话', '✓', opts?.toastText ? 2200 : 1800);
 }

 async _openInsertFigureToNoteModal(sid, fig) {
  const url = String(fig?.url || '').trim();
  if (!isAllowedFigureUrl(url)) {
   toast('仅支持将已核验的事例实图插入笔记', '△', 2400);
   return;
  }
  const previewSrc = url.startsWith('https://') ? url : apiUrl(url);
  const s = this.getSession(sid);
  const title = String(fig?.title || '事例实图').trim();
  const caption = String(fig?.caption || '').trim();
  const source = String(fig?.source || 'Wikimedia Commons').trim();
  const license = String(fig?.license || '').trim();
  const srcMeta = [source, license].filter(Boolean).join(' · ');
  const altSafe = title.replace(/[\[\]]/g, '');
  const mdBlock = `\n\n![${altSafe}](${url})\n> 图注：${caption || title}${srcMeta ? `（来源：${srcMeta}）` : ''}\n`;
  const inferredFolder = this._inferSessionSubjectFolder(s);
  const notesList = await api.get('/api/notes/list').catch(() => []);
  const notes = Array.isArray(notesList) ? notesList.filter((n) => n && n.path) : [];
  const defaultMode = notes.length ? 'append' : 'create';
  const noteOptsHTML = notes
   .slice(0, 120)
   .map((n) => `<option value="${esc(n.path)}">${esc(n.title || n.path)}${n.folder ? `（${esc(n.folder)}）` : ''}</option>`)
   .join('');

  openModal({
   title: '将事例实图插入笔记',
   width: 500,
   bodyHTML: `
    <div class="kw-fig-insert-preview">
     <img src="${esc(previewSrc)}" alt="${esc(title)}" class="kw-fig-insert-thumb" referrerpolicy="no-referrer" />
     <div class="kw-fig-insert-info">
      <div class="kw-fig-insert-title">${esc(title)}</div>
      ${caption ? `<div class="tiny kw-fig-insert-cap">${esc(caption)}</div>` : ''}
      ${srcMeta ? `<div class="tiny" style="color:var(--ink-3)">${esc(srcMeta)}</div>` : ''}
     </div>
    </div>
    <div class="seg" id="figInsertModeSeg" style="margin:12px 0 10px">
     <button type="button" data-fig-mode="append" class="${defaultMode === 'append' ? 'on' : ''}" ${notes.length ? '' : 'disabled'}>追加到已有笔记</button>
     <button type="button" data-fig-mode="create" class="${defaultMode === 'create' ? 'on' : ''}">新建一篇笔记</button>
    </div>
    <div id="figAppendBox" class="${defaultMode === 'append' ? '' : 'hidden'}">
     <label class="tiny" for="figNoteTargetSelect" style="display:block;margin-bottom:5px;color:var(--ink-2)">选择目标笔记</label>
     <select class="input" id="figNoteTargetSelect">${noteOptsHTML}</select>
    </div>
    <div id="figCreateBox" class="${defaultMode === 'create' ? '' : 'hidden'}">
     <div style="display:grid;gap:8px">
      <div>
       <label class="tiny" for="figNewNoteTitle" style="display:block;margin-bottom:4px;color:var(--ink-2)">笔记标题</label>
       <input class="input" id="figNewNoteTitle" value="${esc(title)}" placeholder="输入新笔记标题" />
      </div>
      <div>
       <label class="tiny" for="figNewNoteFolder" style="display:block;margin-bottom:4px;color:var(--ink-2)">所属学科文件夹（可留空）</label>
       <input class="input" id="figNewNoteFolder" value="${esc(inferredFolder)}" placeholder="例如：生物学 / 地理 / 计算机" />
      </div>
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost" id="figInsertCancel">取消</button>
    <button type="button" class="btn primary" id="figInsertConfirm">确认插入笔记</button>
   `,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    let mode = defaultMode;
    const appendBox = mRoot.querySelector('#figAppendBox');
    const createBox = mRoot.querySelector('#figCreateBox');
    mRoot.querySelectorAll('#figInsertModeSeg [data-fig-mode]').forEach((btn) => {
     btn.addEventListener('click', () => {
      if (btn.disabled) return;
      mode = btn.dataset.figMode || 'create';
      mRoot.querySelectorAll('#figInsertModeSeg [data-fig-mode]').forEach((b) => b.classList.toggle('on', b === btn));
      appendBox?.classList.toggle('hidden', mode !== 'append');
      createBox?.classList.toggle('hidden', mode !== 'create');
     });
    });
    mRoot.querySelector('#figInsertCancel')?.addEventListener('click', close);
    const confirmBtn = mRoot.querySelector('#figInsertConfirm');
    confirmBtn?.addEventListener('click', async () => {
     confirmBtn.disabled = true;
     try {
      if (mode === 'append') {
       const targetPath = mRoot.querySelector('#figNoteTargetSelect')?.value || '';
       if (!targetPath) {
        toast('请先选择要追加的目标笔记', '△', 2200);
        confirmBtn.disabled = false;
        return;
       }
       await api.post('/api/notes/append', { path: targetPath, text: mdBlock });
       toast('已将事例实图追加到笔记', '✓', 2600);
      } else {
       const newTitle = (mRoot.querySelector('#figNewNoteTitle')?.value || '').trim() || title;
       const newFolder = (mRoot.querySelector('#figNewNoteFolder')?.value || '').trim();
       const fm = { origin: 'figure_card' };
       if (newFolder) fm.subject = newFolder;
       if (sid && !String(sid).startsWith('local-')) fm.source = sid;
       await api.post('/api/notes/create', {
        title: newTitle,
        folder: newFolder,
        body: mdBlock.trimStart(),
        frontmatter: fm,
       });
       toast('已新建笔记并插入事例实图', '✓', 2600);
      }
      window.dispatchEvent(new CustomEvent('kw:notes-changed'));
      window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'figure_note' } }));
      close();
     } catch (err) {
      toast(`插入笔记失败：${formatApiError(err)}`, '△', 3200);
      confirmBtn.disabled = false;
     }
    });
   },
  });
 }

 focusedSessionId() {
  return this.splitSid && this.focusedSlot === 1 ? this.splitSid : this.activeSid;
 }

 slotOf(sid) {
  return this.splitSid && sid === this.splitSid ? 1 : 0;
 }

 /* ==================== 主视图渲染（每日推荐 ⇄ 对话工作台） ==================== */
 render() {
  this.ensureStructure();
  const dailyEl = this.root.querySelector('#homeDailyLayer');
  const chatEl = this.root.querySelector('#homeChatLayer');
  dailyEl?.classList.toggle('active', this.homeMode === 'daily');
  chatEl?.classList.toggle('active', this.homeMode === 'chat');

  if (this.homeMode === 'daily') {
   this.daily.renderInto(dailyEl);
   if (this.daily?._dirty) {
    this.daily._dirty = false;
    Promise.resolve(this.daily.load(true))
     .then(() => {
      const liveDailyEl = this.root?.querySelector('#homeDailyLayer');
      if (this.homeMode === 'daily' && liveDailyEl?.isConnected) {
       this.daily.renderInto(liveDailyEl);
      }
     })
     .catch(() => {});
   }
   return;
  }

  this._ensureFallbackLocalSession();
  if ((window.innerWidth || 1280) <= 860 && this.splitSid) {
   this.splitSid = null;
   this.focusedSlot = 0;
  }

  const focusedSid = this.focusedSessionId();
  const focusedSt = focusedSid ? this.slotState(focusedSid) : null;
  const logicNodeCount = (focusedSt?.logicChain?.nodes || []).filter((n) => n.stage !== 'session_branch').length;
  const inspCount =
   logicNodeCount ||
   (focusedSt?.lesson ? 1 : 0) +
    (focusedSt?.subsessions?.length || 0) +
    (focusedSt?.messages || []).reduce((acc, m) => acc + ((m.meta?.sources || []).length ? 1 : 0), 0);

  const tabsHTML = this.openTabs
   .map((tid) => {
    const s = this.getSession(tid);
    if (!s) return '';
    const m = MODE_MAP[s.mode] || MODE_MAP.chat;
    const isIncog = Boolean(s.meta?.incognito);
    const on = tid === this.activeSid || tid === this.splitSid;
    return `<div class="sess-tab ${on ? 'active' : ''}" data-tab-sid="${esc(tid)}" title="双击可重命名会话">
     <span style="display:inline-grid;place-items:center;color:var(--accent)">${isIncog ? ICONS.incognito : (m.icon || m.sym)}</span>
     <span class="t-name">${esc(s.title || '新对话')}</span>
     ${this.openTabs.length > 1 ? `<button type="button" class="t-close" data-close-tab="${esc(tid)}" title="关闭标签" aria-label="关闭标签">${ICONS.close}</button>` : ''}
    </div>`;
   })
   .join('');

  const isEmptyLogicPanel = this.inspectorOpen && this.inspectorTab === 'logic' && logicNodeCount === 0;
  const conflictCnt = getPendingSyncConflicts().length;
  const isMobSheetOpen = this.inspectorOpen && (window.innerWidth || 1280) <= 860;
  const isDeskCollapsed = this.inspectorOpen && !isMobSheetOpen && (this.inspectorDesktopCollapsed || (isEmptyLogicPanel && !this._inspUserExpanded));
  const isFullscreenSheet = isMobSheetOpen && !this.inspectorMobileCollapsed && this.inspectorMobileHeightVh >= 90;
  // 非全屏半屏对照模式下始终透出上方聊天区（不盖灰遮罩、可自由滚动看对话）
  const isPassThrough = this.inspectorMobileCollapsed || !isFullscreenSheet;
  const activeSheetH = !isMobSheetOpen
   ? '0px'
   : this.inspectorMobileCollapsed
   ? 'calc(48px + var(--kw-safe-bottom))'
   : isFullscreenSheet
   ? '100dvh'
   : `${Math.round(this.inspectorMobileHeightVh || 54)}dvh`;

  if (Array.isArray(this._toolbarCleanups)) {
   this._toolbarCleanups.forEach((fn) => { try { fn(); } catch {} });
  }
  this._toolbarCleanups = [];

  const renderSnap = this._captureChatRenderSnapshot(chatEl);
  const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  const activeSessForMob = this.getSession(this.activeSid) || {};
  const mobTopRightHTML = `<button type="button" class="icon-btn kw-mob-circle-btn" id="btnChatMobMore" title="更多会话操作" aria-label="更多会话操作">${ICONS.more}</button>`;
  chatEl.innerHTML = `
   ${renderMobTopbarHTML({
    title: activeSessForMob.title || '新对话',
    titleId: 'chatMobTitle',
    titleAttr: `data-edit-title="${esc(this.activeSid || '')}"`,
    rightHTML: mobTopRightHTML,
    extraClass: 'kw-chat-mob-topbar',
   })}
   <div class="session-tabs-bar hide-on-mobile">
    <div class="chat-tabs-row">
     <button type="button" class="icon-btn kw-expand-sb-btn hide-on-mobile" id="btnChatExpandSb" title="展开对话侧栏 (Ctrl+B)" aria-label="展开对话侧栏">
      ${ICONS.sidebarToggle}
     </button>
     <div class="chat-tabs-scroll" id="chatTabsScroll" data-edge-fade="x">${tabsHTML}</div>
     <div class="chat-tabs-tail">
      ${
       this.openTabs.length > 1
        ? `<button type="button" class="btn sm ghost chat-tabs-overflow-btn" id="btnTabOverflow" title="查看已打开的对话 (${this.openTabs.length})"><span class="mono">${this.openTabs.length}</span>${CHEV_SVG}</button>`
        : ''
      }
      <button type="button" class="icon-btn" id="btnTabAdd" title="${isMob ? '新开一轮对话' : '新建会话标签'}" aria-label="${isMob ? '新开一轮对话' : '新建会话标签'}" style="width:28px;height:28px">${ICONS.plus}</button>
     </div>
    </div>
    <button type="button" class="btn sm kw-conflict-badge" id="btnTopSyncConflicts" style="${conflictCnt ? '' : 'display:none'}" title="有待处理的同步冲突">${ICONS.alert}<span>${conflictCnt} ${isMob ? '处冲突' : '组冲突'}</span></button>
    <!-- 顶部会话快捷操作：4 枚核心键 + 更多菜单（新建文件/资料库等收进更多，1180-1359px 下双栏与代码自动图标化防拥挤） -->
    <div class="chat-top-four-keys" id="chatTopFourKeys">
     <button type="button" class="hidden" id="btnTopNewSessFile" aria-hidden="true" tabindex="-1"></button>
     <button type="button" class="btn sm ghost" id="btnTopSummarize" title="${isMob ? '聊完把重点存成手机笔记，顺便更新掌握进度' : '聊完把重点整理成笔记存入本机库，并更新掌握进度'}">
      ${ICONS.archive}<span>${isMob ? '存笔记' : '存成笔记'}</span>
     </button>
     <button type="button" class="btn sm ghost ${this.inspectorOpen && this.inspectorTab === 'logic' ? 'on' : ''}" id="btnToggleInsp" title="${isMob ? '展开或收起下方知识逻辑链' : '展开或收起右侧知识逻辑链（没节点时会自动收窄不挡视线）'}">
      ${ICONS.drawer}<span>逻辑链</span>${logicNodeCount ? `<span class="mono">(${logicNodeCount})</span>` : ''}
     </button>
     <button type="button" class="btn sm ghost hide-on-mobile ${this.splitSid ? 'accent' : ''}" id="btnToggleSplit" title="左右双栏并排看两段对话，方便读资料对照提问或对比两种解法">
      ${ICONS.split}<span>${this.splitSid ? '退出双栏' : '双栏对照'}</span>
     </button>
     <button type="button" class="btn sm ghost ${this.inspectorOpen && this.inspectorTab === 'code' ? 'on' : ''} ${this._hasPendingAutoCode && !this.inspectorOpen ? 'accent' : ''}" id="btnToggleCodeWs" title="${isMob ? '打开下方代码练习面板，边聊边写代码' : '打开右侧代码练习器，边看讲解边写代码试运行'}">
      ${ICONS.code}<span>${isMob ? '代码' : '代码练习'}</span>
     </button>
     <button type="button" class="icon-btn" id="btnChatTopMore" title="更多会话操作" aria-label="更多会话操作" style="width:30px;height:30px">
      ${ICONS.more}
     </button>
    </div>
   </div>

   <div class="chat-workspace ${this.inspectorOpen ? 'with-inspector' : ''} ${
    this.inspectorOpen && !isDeskCollapsed && (this.inspectorWide || this.inspectorTab === 'code' || this.inspectorTab === 'logic') ? 'wide-inspector' : ''
   } ${isDeskCollapsed ? 'is-insp-collapsed' : ''} ${this.inspectorOpen && this.logicDagPlugin.splitStage ? 'dag-split-stage' : ''} ${
    isMobSheetOpen ? 'has-mobile-sheet is-sheet-open' : ''
   }" style="${this.inspectorCustomWidth && !isDeskCollapsed ? `--insp-custom-w:${Math.round(this.inspectorCustomWidth)}px;` : ''}--kw-active-sheet-h:${activeSheetH}">
    <div class="chat-panes ${this.splitSid ? 'split' : ''}">
     ${this.renderPaneHTML(this.activeSid, 0)}
     ${this.splitSid ? this.renderPaneHTML(this.splitSid, 1) : ''}
    </div>
    ${
     this.inspectorOpen
      ? `<div class="insp-backdrop ${isPassThrough ? 'is-split-pass' : ''}" id="inspBackdrop"></div><aside class="inspector chat-inspector open is-open is-mobile-sheet ${
         this.inspectorMobileCollapsed ? 'is-collapsed-bar' : ''
        } ${isFullscreenSheet ? 'is-fullscreen-sheet' : ''} ${!isFullscreenSheet && !this.inspectorMobileCollapsed ? 'is-mobile-split' : ''}" id="chatInspector" style="--kw-sheet-h:${Math.round(
         this.inspectorMobileHeightVh || 54
        )}dvh">${this.renderInspectorHTML(focusedSid)}</aside>`
      : ''
    }
   </div>
  `;

  this.bindWorkspaceEvents();
  if (this._pendingInspectorEnterAnim) {
   this._pendingInspectorEnterAnim = false;
   this._inspAnimSeq = (this._inspAnimSeq || 0) + 1;
   try { this._inspCloseAnim?.cancel?.(); } catch {}
   this._inspCloseAnim = null;
   const inspEl = document.getElementById('chatInspector');
   const bdEl = document.getElementById('inspBackdrop');
   if (isMobSheetOpen && !isFullscreenSheet) {
    requestAnimationFrame(() => {
     const scEl = document.getElementById('scroll-0');
     if (scEl) scEl.scrollTop = scEl.scrollHeight;
    });
   }
   if (inspEl && !isReducedMotion() && typeof inspEl.animate === 'function') {
    const isDeskEnter = (window.innerWidth || 1280) > 860;
    inspEl.animate(
     isDeskEnter
      ? [
         { opacity: 0, transform: 'translate3d(34px, 0, 0) scale(0.99)' },
         { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
        ]
      : [
         { transform: 'translate3d(0, 100%, 0)' },
         { transform: 'translate3d(0, 0, 0)' },
        ],
     {
      duration: scaledMs(isDeskEnter ? 250 : 320),
      easing: isDeskEnter ? 'cubic-bezier(0.22, 1, 0.36, 1)' : 'cubic-bezier(0.32, 0.72, 0, 1)',
     }
    );
    if (bdEl && !bdEl.classList.contains('is-split-pass') && typeof bdEl.animate === 'function') {
     bdEl.animate([{ opacity: 0 }, { opacity: 1 }], {
      duration: scaledMs(260),
      easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
     });
    }
   }
  }
  this.mountPaneMessages(this.activeSid, 0, { deferScroll: Boolean(renderSnap?.panes?.[0]) });
  if (this.splitSid) this.mountPaneMessages(this.splitSid, 1, { deferScroll: Boolean(renderSnap?.panes?.[1]) });
  this._restoreChatRenderSnapshot(renderSnap);
  requestAnimationFrame(() => this.app?.petalOrb?.sync?.());
 }

 _capturePaneScrollSnapshot(slotIdx, sid) {
  const scrollBox = document.getElementById(`scroll-${slotIdx}`);
  const msgsBox = document.getElementById(`msgs-${slotIdx}`);
  const paneEl = scrollBox?.closest('.chat-pane');
  const paneSid = paneEl?.dataset?.paneSid || sid || '';
  if (!scrollBox || !msgsBox || !paneSid) return null;
  const scrollTop = scrollBox.scrollTop;
  const distBottom = scrollBox.scrollHeight - scrollTop - scrollBox.clientHeight;
  const wasNearBottom = distBottom <= 72;
  const scRect = scrollBox.getBoundingClientRect();
  let anchorMid = '';
  let anchorOffsetTop = 0;
  let anchorIsStream = false;
  const rows = msgsBox.querySelectorAll('.msg-row[data-mid], .msg-row[id^="stream-row-"]');
  for (const row of rows) {
   const r = row.getBoundingClientRect();
   if (r.bottom > scRect.top + 8) {
    if (row.dataset.mid) {
     anchorMid = row.dataset.mid;
     anchorOffsetTop = r.top - scRect.top;
    } else if (row.id && row.id.startsWith('stream-row-')) {
     anchorIsStream = true;
     anchorOffsetTop = r.top - scRect.top;
    }
    break;
   }
  }
  const openTraceMids = new Set();
  const openAttrMids = new Set();
  msgsBox.querySelectorAll('.msg-row[data-mid]').forEach((row) => {
   const mid = row.dataset.mid;
   if (!mid) return;
   if (row.querySelector('details.think-trace-box')?.open) openTraceMids.add(mid);
   if (row.querySelector('details.kw-mem-attr')?.open) openAttrMids.add(mid);
  });
  const streamTrace = msgsBox.querySelector(`#stream-row-${slotIdx} details.think-trace-box`);
  const streamTraceUserOpen = Boolean(streamTrace?.open && streamTrace?.dataset?.userToggled === '1');
  const inp = document.getElementById(`input-${slotIdx}`);
  const hasVal = Boolean(inp && inp.value);
  const inputSnap = inp
   ? {
      value: inp.value,
      height: hasVal ? (inp.style.height || '') : '',
      wasFocused: document.activeElement === inp,
      selStart: typeof inp.selectionStart === 'number' ? inp.selectionStart : null,
      selEnd: typeof inp.selectionEnd === 'number' ? inp.selectionEnd : null,
     }
   : null;
  return {
   slotIdx,
   sid: paneSid,
   scrollTop,
   wasNearBottom,
   anchorMid,
   anchorOffsetTop,
   anchorIsStream,
   openTraceMids,
   openAttrMids,
   streamTraceUserOpen,
   inputSnap,
  };
 }

 _captureChatRenderSnapshot(chatEl) {
  if (!chatEl || !chatEl.querySelector('.chat-pane')) return null;
  const panes = {};
  for (const slotIdx of [0, 1]) {
   const snap = this._capturePaneScrollSnapshot(slotIdx);
   if (snap) panes[slotIdx] = snap;
  }
  const inspBody = chatEl.querySelector('#chatInspector .insp-body');
  return {
   panes,
   inspScrollTop: inspBody ? inspBody.scrollTop : 0,
  };
 }

 _restorePaneScrollSnapshot(snap, sid, { keepLastTraceOpen = false } = {}) {
  if (!snap) return;
  const slotIdx = snap.slotIdx;
  const scrollBox = document.getElementById(`scroll-${slotIdx}`);
  const msgsBox = document.getElementById(`msgs-${slotIdx}`);
  const st = sid ? this.slotState(sid) : null;
  if (!scrollBox || !msgsBox || !st) return;

  if (snap.sid === sid) {
   // 先恢复展开中的思考过程与记忆归因折叠框，确保高度还原后再计算滚动锚点
   msgsBox.querySelectorAll('.msg-row[data-mid]').forEach((row) => {
    const mid = row.dataset.mid;
    if (!mid) return;
    if (snap.openTraceMids?.has(mid)) {
     const d = row.querySelector('details.think-trace-box');
     if (d) d.open = true;
    }
    if (snap.openAttrMids?.has(mid)) {
     const d = row.querySelector('details.kw-mem-attr');
     if (d) d.open = true;
    }
   });
   if (keepLastTraceOpen || snap.streamTraceUserOpen) {
    const allAi = msgsBox.querySelectorAll('.msg-row.ai');
    const lastAi = allAi.length ? allAi[allAi.length - 1] : null;
    const d = lastAi?.querySelector('details.think-trace-box');
    if (d) d.open = true;
   }

   const pill = document.getElementById(`scrollBottomBtn-${slotIdx}`);
   if (st._forceScrollBottomOnce) {
    st._forceScrollBottomOnce = false;
    this.scrollToBottomIfPinned(scrollBox, st, slotIdx, true);
   } else if (st.userScrolledUp || !snap.wasNearBottom) {
    st._progScrollUntil = performance.now() + 140;
    let restored = false;
    if (snap.anchorMid) {
     const escMid = typeof CSS !== 'undefined' && typeof CSS.escape === 'function' ? CSS.escape(snap.anchorMid) : snap.anchorMid.replace(/"/g, '\\"');
     const anchorRow = msgsBox.querySelector(`.msg-row[data-mid="${escMid}"]`);
     if (anchorRow) {
      const scRect = scrollBox.getBoundingClientRect();
      const rRect = anchorRow.getBoundingClientRect();
      const targetTop = scrollBox.scrollTop + (rRect.top - scRect.top) - snap.anchorOffsetTop;
      scrollBox.scrollTop = Math.max(0, targetTop);
      restored = true;
     }
    } else if (snap.anchorIsStream) {
     const allAi = msgsBox.querySelectorAll('.msg-row.ai');
     const lastAi = allAi.length ? allAi[allAi.length - 1] : null;
     if (lastAi) {
      const scRect = scrollBox.getBoundingClientRect();
      const rRect = lastAi.getBoundingClientRect();
      const targetTop = scrollBox.scrollTop + (rRect.top - scRect.top) - snap.anchorOffsetTop;
      scrollBox.scrollTop = Math.max(0, targetTop);
      restored = true;
     }
    }
    if (!restored) {
     scrollBox.scrollTop = Math.min(snap.scrollTop, Math.max(0, scrollBox.scrollHeight - scrollBox.clientHeight));
    }
    const dist = scrollBox.scrollHeight - scrollBox.scrollTop - scrollBox.clientHeight;
    st.userScrolledUp = dist > 68;
    pill?.classList.toggle('hidden', !st.userScrolledUp);
   } else {
    this.scrollToBottomIfPinned(scrollBox, st, slotIdx, true);
   }

   if (snap.inputSnap) {
    const inp = document.getElementById(`input-${slotIdx}`);
    if (inp) {
     if (snap.inputSnap.value && !inp.value) inp.value = snap.inputSnap.value;
     const bounds = this._getComposerBounds();
     if (!inp.value) {
      inp.style.height = `${bounds.minH}px`;
      this.syncComposerLayout(slotIdx, { allowShrink: true, forceReset: true });
     } else {
      if (snap.inputSnap.height) inp.style.height = snap.inputSnap.height;
      this.syncComposerLayout(slotIdx, { allowShrink: true });
     }
     if (snap.inputSnap.wasFocused) {
      try {
       inp.focus({ preventScroll: true });
       if (snap.inputSnap.selStart !== null && snap.inputSnap.selEnd !== null) {
        inp.setSelectionRange(snap.inputSnap.selStart, snap.inputSnap.selEnd);
       }
      } catch {}
     }
    }
   }
  } else {
   this.scrollToBottomIfPinned(scrollBox, st, slotIdx, false);
  }
 }

 _restoreChatRenderSnapshot(snap) {
  if (!snap) return;
  if (snap.panes?.[0]) this._restorePaneScrollSnapshot(snap.panes[0], this.activeSid);
  if (this.splitSid && snap.panes?.[1]) this._restorePaneScrollSnapshot(snap.panes[1], this.splitSid);
  if (snap.inspScrollTop > 0) {
   const nextInspBody = document.querySelector('#chatInspector .insp-body');
   if (nextInspBody) nextInspBody.scrollTop = snap.inspScrollTop;
  }
 }

 resolveSessionModel(s) {
  const cleanName = (raw) =>
   String(raw || '')
    .replace(/\s*[\(（]\s*(?:Token\s*Plan|按量接口|均衡主力|主力模型|极速轻量|极速直出|深度思考|轻量极速|主力|极速|轻量)\s*[\)）]/gi, '')
    .trim();
  const directList = listDirectModels();
  const usableDirectList = directList.filter((m) => m.has_key || m.isOnDevice);
  const allModels = [
   ...directList,
   ...(this.meta.models || []).filter((m) => !directList.some((d) => d.id === m.id)),
  ];
  const activeDirect = getActiveDirectModel();
  const usableActiveDirect =
   activeDirect && (activeDirect.has_key || activeDirect.isOnDevice)
    ? activeDirect
    : usableDirectList[0] || null;
  const isMobClient =
   isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
  const taskKey = s?.mode === 'chat' ? 'chat' : s?.mode === 'quiz' ? 'quiz' : 'tutor';
  let routedId = this.meta.routes?.[taskKey] || this.meta.routes?.chat || '';
  // 手机端本地直连优先：只要手机自身已配好可用模型，即使连着电脑也默认直接用手机本机直连（零电脑中转延迟）；仅在手机未配模型时自动用电脑模型兜底
  if (isMobClient && usableActiveDirect) {
   routedId = usableActiveDirect.id;
  } else if ((!routedId || routedId === 'mock' || isMobileUnconfigured()) && (usableActiveDirect || activeDirect)) {
   routedId = (usableActiveDirect || activeDirect).id;
  }
  if (!routedId) routedId = 'mock';
  const rawRouted = allModels.find((m) => m.id === routedId) || usableActiveDirect || activeDirect || { id: 'mock', name: '离线演示模型' };
  const routedModel = { ...rawRouted, name: cleanName(rawRouted.name) || rawRouted.model || '默认模型' };
  let rawExplicit = s?.model_id ? allModels.find((m) => m.id === s.model_id) : null;
  if (!rawExplicit && s?.model_id && String(s.model_id).startsWith('prov:')) {
   const [pid, mid] = String(s.model_id).slice(5).split('::');
   rawExplicit = buildAdhocSessionModel(pid, mid);
  }
  // 若旧会话缓存了电脑端同款模型 ID，而手机自身已配置了该同款直连模型，在手机端自动无缝走手机直连以消除中转延迟
  if (isMobClient && rawExplicit && !rawExplicit.direct_local && rawExplicit.model) {
   const localSame = usableDirectList.find(
    (d) => String(d.model || '').trim().toLowerCase() === String(rawExplicit.model || '').trim().toLowerCase()
   );
   if (localSame) rawExplicit = localSame;
  }
  const explicitModel = rawExplicit ? { ...rawExplicit, name: cleanName(rawExplicit.name) || rawExplicit.model } : null;
  return {
   routedId,
   routedModel,
   explicitModel,
   activeModel: explicitModel || routedModel,
   allModels,
  };
 }

 _stripPlanSummaryMarker(raw) {
  return String(raw || '').replace(/\n?<!--kw_plan:\{[\s\S]*?\}-->/g, '').trim();
 }

 _decodePlanFromSummary(summaryText) {
  const m = String(summaryText || '').match(/<!--kw_plan:(\{[\s\S]*?\})-->/);
  if (!m) return null;
  try {
   const obj = JSON.parse(m[1]);
   if (!obj || !Array.isArray(obj.s)) return null;
   const codeMap = { p: 'pending', i: 'in_progress', d: 'done', k: 'skipped', f: 'failed' };
   const steps = obj.s
    .filter((row) => Array.isArray(row) && row.length >= 3 && String(row[1] || '').trim())
    .slice(0, 12)
    .map((row, idx) => ({
     id: String(row[0] || `step_${idx + 1}`).slice(0, 24),
     title: String(row[1] || '').trim().slice(0, 80),
     status: codeMap[String(row[2] || 'p').toLowerCase()] || 'pending',
     note: String(row[3] || '').trim().slice(0, 140),
    }));
   if (steps.length < 3) return null;
   return {
    version: Number(obj.v || 1),
    active: true,
    steps,
    focus: String(obj.f || '').slice(0, 100),
    collapsed: Boolean(obj.c),
    updated: String(obj.u || ''),
   };
  } catch {
   return null;
  }
 }

 getSessionPlanState(sid) {
  const s = this.getSession(sid);
  const st = sid ? this.cache.get(sid) : null;
  const raw =
   (st?.planState && Array.isArray(st.planState.steps) && st.planState.steps.length >= 3 ? st.planState : null) ||
   (s?.meta?.plan_state && Array.isArray(s.meta.plan_state.steps) && s.meta.plan_state.steps.length >= 3 ? s.meta.plan_state : null) ||
   this._decodePlanFromSummary(s?.summary);
  if (!raw || raw.active === false) return null;
  const steps = (raw.steps || []).filter((x) => x && String(x.title || '').trim());
  if (steps.length < 3) return null;
  return {
   ...raw,
   active: true,
   steps,
   collapsed: Boolean(raw.collapsed),
   focus: String(raw.focus || '').trim() || steps.find((x) => x.status === 'in_progress')?.title || steps.find((x) => x.status === 'pending')?.title || steps[0].title,
  };
 }

 renderPlanStateBarHTML(sid) {
  const plan = this.getSessionPlanState(sid);
  if (!plan || !plan.active || !Array.isArray(plan.steps) || plan.steps.length < 3) return '';
  const total = plan.steps.length;
  const doneCnt = plan.steps.filter((x) => x.status === 'done').length;
  const pct = Math.round((doneCnt / Math.max(1, total)) * 100);
  const labels = { done: '已完成', in_progress: '进行中', pending: '待办', skipped: '已跳过', failed: '待排查' };
  const rowsHTML = plan.steps
   .map((step, idx) => {
    const stCode = step.status || 'pending';
    const isDone = stCode === 'done';
    const isCur = stCode === 'in_progress';
    const isFail = stCode === 'failed';
    const markState = isDone ? 'done' : isCur ? 'running' : 'pending';
    const numStr = String(idx + 1).padStart(2, '0');
    const stateColor = isDone ? 'var(--ok)' : isCur ? 'var(--accent)' : isFail ? 'var(--danger)' : 'var(--ink-3)';
    const rowBg = isCur
     ? 'color-mix(in srgb, var(--accent-soft) 56%, transparent)'
     : 'transparent';
    const titleStyle = isDone
     ? 'text-decoration:line-through;color:var(--ink-3);'
     : isCur
     ? 'font-weight:600;color:var(--ink);'
     : 'color:var(--ink-2);';
    const noteHTML = step.note
     ? `<span style="font-size:12px;color:var(--ink-3);margin-left:6px;word-break:break-word">· ${esc(step.note)}</span>`
     : '';
    return `<button type="button" data-plan-step-item="${esc(step.id)}" data-plan-step-toggle="${esc(step.id)}" data-plan-sid="${esc(sid)}" data-step-status="${esc(stCode)}" title="点击切换该步骤状态（当前：${labels[stCode] || '待办'}）" style="display:flex;align-items:center;gap:8px;width:100%;max-width:100%;box-sizing:border-box;text-align:left;padding:7px 8px;min-height:36px;border:0;border-top:1px solid var(--line);border-radius:${isCur ? '6px' : '0'};background:${rowBg};cursor:pointer;font-size:13px;line-height:1.45;min-width:0">
      <span style="flex:none;display:inline-flex;align-items:center">${renderStatusMark(markState, labels[stCode] || '待办')}</span>
      <span class="mono" style="flex:none;font-size:12px;font-variant-numeric:tabular-nums;color:${isCur ? 'var(--accent)' : 'var(--ink-3)'}">${numStr}</span>
      <span style="flex:1 1 auto;min-width:0;word-break:break-word;${titleStyle}">${esc(step.title)}${noteHTML}</span>
      <span style="flex:none;white-space:nowrap;font-size:12px;color:${stateColor}">${labels[stCode] || '待办'}</span>
     </button>`;
   })
   .join('');

  return `<details class="chat-handoff-bar" data-plan-state-bar="${esc(sid)}" data-plan-steps="${total}" ${plan.collapsed ? '' : 'open'} style="padding:8px 14px;border-bottom:1px solid var(--line);background:color-mix(in srgb, var(--accent-soft) 22%, var(--bg-elev));max-width:100%;box-sizing:border-box">
    <summary data-plan-toggle-summary="${esc(sid)}" style="cursor:pointer;list-style:none;display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;max-width:100%">
     <span style="flex:none;font-size:12px;font-weight:600;color:var(--accent)">任务进度</span>
     <span class="mono" data-plan-progress-badge="${esc(sid)}" style="flex:none;font-size:12px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--accent)">${doneCnt}/${total}</span>
     <span data-plan-focus-text="${esc(sid)}" style="flex:1 1 120px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13px;color:var(--ink)">焦点：${esc(plan.focus)}</span>
     <span data-plan-fold-label="${esc(sid)}" style="flex:none;white-space:nowrap;font-size:12px;color:var(--ink-3);margin-left:auto">${plan.collapsed ? '展开清单' : '收起清单'}</span>
    </summary>
    <div data-plan-step-list="${esc(sid)}" style="margin-top:8px;display:flex;flex-direction:column;max-width:100%;box-sizing:border-box">
     <div style="height:2px;border-radius:6px;background:var(--line);overflow:hidden;margin-bottom:4px">
      <div style="height:100%;width:${pct}%;background:var(--accent);transition:width 0.2s ease"></div>
     </div>
     ${rowsHTML}
    </div>
   </details>`;
 }

 _bindPlanStateBar(pane, sid) {
  if (!pane || !sid) return;
  const bar = pane.querySelector(`details[data-plan-state-bar="${CSS.escape(sid)}"]`);
  if (!bar || bar.dataset.planBound === '1') return;
  bar.dataset.planBound = '1';

  bar.addEventListener('toggle', () => {
   const isCollapsed = !bar.open;
   const lbl = bar.querySelector('[data-plan-fold-label]');
   if (lbl) lbl.textContent = isCollapsed ? '展开清单' : '收起清单';
   const st = this.slotState(sid);
   const s = this.getSession(sid);
   const curPlan = this.getSessionPlanState(sid);
   if (curPlan) {
    const nextPlan = { ...curPlan, collapsed: isCollapsed };
    st.planState = nextPlan;
    if (s) s.meta = { ...(s.meta || {}), plan_state: nextPlan };
   }
   if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
    api.put(`/api/chat/sessions/${sid}/plan`, { collapsed: isCollapsed }).catch(() => null);
   }
  });

  bar.querySelectorAll('[data-plan-step-toggle]').forEach((btn) => {
   btn.addEventListener('click', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const stepId = btn.dataset.planStepToggle;
    const curStatus = btn.dataset.stepStatus || 'pending';
    const nextStatus =
     curStatus === 'in_progress'
      ? 'done'
      : curStatus === 'pending'
      ? 'in_progress'
      : curStatus === 'done'
      ? 'pending'
      : 'in_progress';
    const st = this.slotState(sid);
    const s = this.getSession(sid);
    if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
     try {
      const updated = await api.patch(`/api/chat/sessions/${sid}/plan/steps/${encodeURIComponent(stepId)}`, {
       status: nextStatus,
       auto_advance: true,
      });
      if (updated && typeof updated === 'object') {
       st.planState = updated.active ? updated : null;
       if (s) s.meta = { ...(s.meta || {}), plan_state: st.planState };
       this._refreshPanePlanBar(sid);
      }
     } catch (err) {
      toast(err.message || '更新步骤进度失败', '△');
     }
    } else {
     const curPlan = this.getSessionPlanState(sid);
     if (!curPlan) return;
     const targetIdx = curPlan.steps.findIndex((x) => x.id === stepId);
     const nextSteps = curPlan.steps.map((x) => (x.id === stepId ? { ...x, status: nextStatus } : { ...x }));
     if ((nextStatus === 'done' || nextStatus === 'skipped') && !nextSteps.some((x) => x.status === 'in_progress')) {
      const nxt =
       (targetIdx >= 0 ? nextSteps.slice(targetIdx + 1).find((x) => x.status === 'pending') : null) ||
       nextSteps.find((x) => x.status === 'pending');
      if (nxt) nxt.status = 'in_progress';
     }
     const nextFocus = nextSteps.find((x) => x.status === 'in_progress')?.title || nextSteps.find((x) => x.status === 'pending')?.title || '全部步骤已完成';
     const nextPlan = { ...curPlan, steps: nextSteps, focus: nextFocus };
     st.planState = nextPlan;
     if (s) s.meta = { ...(s.meta || {}), plan_state: nextPlan };
     this._persistOfflineSessionsCache();
     this._refreshPanePlanBar(sid);
    }
   });
  });
 }

 _refreshPanePlanBar(sid) {
  if (!this.root || !sid) return;
  const pane = this.root.querySelector(`.chat-pane[data-pane-sid="${CSS.escape(sid)}"]`);
  if (!pane) return;
  const existing = pane.querySelector(`details[data-plan-state-bar="${CSS.escape(sid)}"]`);
  const html = this.renderPlanStateBarHTML(sid);
  if (!html) {
   existing?.remove();
   return;
  }
  const tpl = document.createElement('template');
  tpl.innerHTML = html.trim();
  const nextEl = tpl.content.firstElementChild;
  if (!nextEl) return;
  if (existing) {
   existing.replaceWith(nextEl);
  } else {
   const scrollEl = pane.querySelector('.messages-scroll');
   if (scrollEl) pane.insertBefore(nextEl, scrollEl);
   else pane.prepend(nextEl);
  }
  this._bindPlanStateBar(pane, sid);
 }

 renderPaneHTML(sid, slotIdx) {
  const s = this.getSession(sid);
  if (!s) return `<div class="chat-pane"></div>`;
  const st = this.slotState(sid);
  const modeObj = MODE_MAP[s.mode] || MODE_MAP.chat;
  const { activeModel, explicitModel } = this.resolveSessionModel(s);
  const kbCount = (s.kb_ids || []).length;
  const isFocused = this.focusedSlot === slotIdx;

  const customSettingsCount =
   (s.persona_id && !['assistant', 'tutor', 'student', 'quizmaster'].includes(s.persona_id) ? 1 : 0) +
   (s.settings?.strictness && s.settings.strictness !== 'balanced' ? 1 : 0) +
   (s.settings?.visual_level !== undefined && Number(s.settings.visual_level) !== 1 ? 1 : 0) +
   (st.pinnedSkills.length ? 1 : 0);

  const quickContextActions =
   s.mode === 'tutor'
    ? `<button type="button" class="btn sm ghost" data-quick="没听懂，请换一个直观生活类比放慢讲">换个类比</button>
      <button type="button" class="btn sm ghost" data-quick="这部分掌握了，请讲深一点或展开拓展应用">深入展开</button>
      <button type="button" class="btn sm ghost" data-quick="/出题 当前概念">随堂一题</button>`
    : s.mode === 'feynman'
    ? `<button type="button" class="btn sm accent" data-open-feynman-oral="${esc(sid)}" title="语音或文字复述并对照原笔记做三栏体检">口语复述体检</button>
      <button type="button" class="btn sm ghost" data-quick="我讲完了，请给我费曼自测评估与漏洞指出">生成评估</button>`
    : s.mode === 'quiz'
    ? `<button type="button" class="btn sm ghost" data-quick="请围绕当前知识点再出一道变式题并附完整解析">再来一题</button>`
    : `<button type="button" class="btn sm ghost hide-on-mobile" data-subagent="solver" title="开启独立子会话完成复杂推导，不打乱当前主线">${ICONS.branch}<span>解题分支</span></button>`;

  return `
   <div class="chat-pane ${isFocused ? 'focused-pane' : ''}" data-pane-sid="${esc(sid)}" data-slot="${slotIdx}">
    ${
     this.splitSid
      ? `<header class="chat-header" style="min-height:36px;padding:4px 12px">
         <span class="chip ${isFocused ? 'accent' : ''}">${slotIdx === 0 ? '主栏' : '对照栏'}</span>
         <span class="chat-title-edit" data-edit-title="${esc(sid)}" title="点击重命名会话">${esc(s.title || '新对话')}</span>
         <div style="margin-left:auto;display:flex;align-items:center;gap:4px">
          <button type="button" class="btn sm ghost" data-switch-split-pane="${slotIdx}" title="切换此栏显示的会话"><span>切换会话</span>${CHEV_SVG}</button>
          <button type="button" class="btn sm ghost" data-fork-here="${esc(sid)}" title="从当前会话分叉">${ICONS.branch}<span>分叉</span></button>
          <button type="button" class="btn sm ghost" data-end-summarize="${esc(sid)}" title="把这段对话整理并存成 Markdown 笔记">存成笔记</button>
         </div>
        </header>`
      : ''
    }
    ${
     this.getSessionFiles(s).length
      ? `<div class="chat-sess-files-bar" data-pane-files="${esc(sid)}">
          <span class="chat-sess-files-lbl">本会话文件</span>
          <div class="chat-sess-files-list">
           ${this.getSessionFiles(s)
            .map(
             (f) => `<button type="button" class="chat-sess-file-chip" data-open-sess-file="${esc(f.path || f.id)}" data-sid="${esc(sid)}" title="点击查看或编辑：${esc(f.title)}">${ICONS.file}<span>${esc(f.title)}</span></button>`
            )
            .join('')}
           <button type="button" class="chat-sess-file-add" data-new-sess-file="${esc(sid)}" title="继续在此会话下新建文件">+ 新建文件</button>
          </div>
         </div>`
      : ''
    }

    ${
     Array.isArray(s.meta?.draft_refs) && s.meta.draft_refs.length
      ? `<details class="chat-draft-fold" data-draft-index-bar="${esc(sid)}">
          <summary class="chat-draft-fold-sum">
           <span class="chat-draft-index-lbl">草稿箱 (${s.meta.draft_refs.length})</span>
           <span class="tiny">${esc(s.meta.draft_refs[0]?.title || '笔记草稿')}</span>
           <span class="chat-draft-fold-hint">展开</span>
          </summary>
          <div class="chat-draft-index-bar">
           <div class="chat-draft-index-list" data-edge-fade="x">
            ${s.meta.draft_refs
             .slice(0, 6)
             .map(
              (dr) => `<button type="button" class="chat-draft-chip" data-open-draft-ref="${esc(dr.id)}" data-draft-sid="${esc(sid)}" data-draft-status="${esc(dr.status || 'pending')}" data-note-path="${esc(dr.note_path || '')}" title="${dr.status === 'accepted' ? `点击打开已入库笔记：${esc(dr.title)}` : `点击审阅草稿：${esc(dr.title)}`}">
               <span class="kw-draft-dot is-${esc(dr.status || 'pending')}"></span>
               <span class="chat-draft-chip-title">${esc(dr.title || '笔记草稿')}</span>
               <span class="chat-draft-chip-state">${dr.status === 'accepted' ? '已入库' : '待确认'}</span>
              </button>`
             )
             .join('')}
           </div>
           <button type="button" class="btn sm ghost chat-draft-box-link" data-goto-drafts-box="1" title="前往笔记库草稿箱查看全部待确认草稿">草稿箱 →</button>
          </div>
         </details>`
      : ''
    }

    ${
     s.meta?.incognito
      ? `<div class="kw-incognito-bar" data-incognito-bar="${esc(sid)}">
          <span class="kw-incognito-badge">${ICONS.incognito}<span>无痕模式</span></span>
          <span class="kw-incognito-txt">临时无痕对话 · 不参考也不写入个人记忆、历史记录与知识网</span>
          <button type="button" class="btn sm ghost kw-incognito-exit" data-exit-incognito="${esc(sid)}" title="永久删除此无痕会话并离开">清空并退出</button>
         </div>`
      : ''
    }

    ${
     s.meta?.prereq_mode
      ? `<div class="chat-prereq-bar" data-prereq-bar="${esc(sid)}">
          <span class="chat-prereq-badge">前置巩固</span>
          <span class="chat-clarify-txt">正在补齐前置：${esc(s.meta.prereq_missing || s.topic || '基础概念')}${s.meta.return_topic ? `（补稳后接回 ${esc(s.meta.return_topic)}）` : ''}</span>
          ${
           s.meta.return_session_id
            ? `<button type="button" class="btn sm primary" data-return-prereq-main="${esc(s.meta.return_session_id)}">巩固好了，回到主线 →</button>`
            : ''
          }
         </div>`
      : ''
    }

    ${
     s.meta?.logic_clarify_mode || s.settings?.logic_clarify_mode
      ? `<div class="chat-clarify-bar" data-clarify-bar="${esc(sid)}">
          <span class="chat-clarify-badge">逻辑梳理会话</span>
          <span class="chat-clarify-txt">已承接精炼脉络，先和导师把因果与个人理解聊透，再一键沉淀为深度笔记</span>
          <button type="button" class="btn sm primary" data-clarify-gen="${esc(sid)}">聊透了，立即生成深度笔记 →</button>
         </div>`
      : ''
    }

    ${(() => {
     const hDigest = this._stripPlanSummaryMarker(s.meta?.branch_origin?.summary_digest || s.meta?.carried_summary || s.summary || '');
     if (!hDigest || (!s.meta?.compact_fork && !s.meta?.logic_clarify_mode)) return '';
     const savedHint = s.meta?.handoff_saved_chars ? ` · 已省约 ${Math.round(Number(s.meta.handoff_saved_chars) / 100) / 10}k 字冗长原文` : '';
     return `<details class="chat-handoff-bar" data-handoff-bar="${esc(sid)}">
       <summary><span class="chip">精炼承接摘要</span><span>已浓缩原会话核心脉络（点击展开查看${savedHint}）</span></summary>
       <div class="chat-handoff-body">${esc(hDigest)}</div>
      </details>`;
    })()}
    ${(() => {
     if (!this.isProjectModeSession(s)) return '';
     const pSt = this.getSessionProjectStatus(sid);
     const pj = pSt?.bound ? pSt.project : null;
     const tier = pSt?.approval_tier || pj?.approval_tier || 'ask';
     const safeSid = esc(sid);
     const isNarrow = typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860;
     const compactBarStyle = isNarrow
      ? 'flex-wrap:nowrap;gap:6px;padding:5px 10px;min-width:0;max-width:100%;overflow:hidden'
      : 'flex-wrap:wrap;gap:6px 8px;min-width:0;max-width:100%';
     const infoTitle = pj ? `${pj.name} (${getTeachModeLabel(pj.teach_mode)}) · ${pj.root_path}` : '单会话隔离：尚未挂载本地项目目录';
     const infoHtml = pj
      ? isNarrow
       ? `<b>${esc(pj.name)}</b>（${esc(getTeachModeLabel(pj.teach_mode))}）`
       : `已隔离绑定：<b>${esc(pj.name)}</b>（${esc(getTeachModeLabel(pj.teach_mode))}） · <span class="mono tiny">${esc(pj.root_path)}</span>`
      : isNarrow
      ? '尚未绑定项目目录'
      : '单会话隔离：尚未挂载本地项目目录（.env / 私钥 / .git 永久物理屏蔽）';
     return `<div class="chat-prereq-bar" data-project-mode-banner="${safeSid}" style="${compactBarStyle}">
       <span class="chip accent" style="display:inline-flex;align-items:center;gap:4px;flex:none">${ICONS.folder}<span>工程项目模式</span></span>
       <span class="chat-clarify-txt" title="${esc(infoTitle)}" style="${
        isNarrow
         ? 'min-width:0;flex:1 1 auto;overflow:hidden;text-overflow:ellipsis;white-space:nowrap'
         : 'min-width:0;word-break:break-word'
       }">${infoHtml}</span>
       <span class="chip ${tier === 'allow_session' ? 'accent' : ''}" data-proj-tier-badge="${safeSid}" style="flex:none">${esc(getApprovalTierLabel(tier))}</span>
       ${
        tier === 'allow_session'
         ? `<button type="button" class="btn sm ghost" data-reset-proj-tier="${safeSid}" style="flex:none" title="恢复为每次写盘前都需要红绿差异确认">恢复每次确认</button>`
         : ''
       }
       <button type="button" class="btn sm" data-open-project-ws="${slotIdx}" style="flex:none">${pj ? (isNarrow ? '管理' : '管理项目目录') : '选择 / 绑定项目目录'}</button>
      </div>`;
    })()}

    ${this.renderPlanStateBarHTML(sid)}
    <div class="messages-scroll" id="scroll-${slotIdx}">
     <div class="messages-inner" id="msgs-${slotIdx}"></div>
    </div>

    <div class="composer-dock">
     <div class="composer-inner">
      <button type="button" class="scroll-bottom-pill ${st.userScrolledUp ? '' : 'hidden'}" id="scrollBottomBtn-${slotIdx}">
       ${ICONS.down}<span>回到最新生成</span>
      </button>
      <div class="slash-popup hidden" id="slash-${slotIdx}"></div>

      <!-- 极简活跃上下文胶囊（仅当挂载资料库、开启引导学/特殊模式/专项技能或项目目录时才轻巧出现，静息态零干扰） -->
      ${(() => {
       const qt = st.quickToggles || {};
       const guidedOn = Boolean(qt.guided_learning);
       const isProjSess = this.isProjectModeSession(s);
       const pSt = isProjSess ? this.getSessionProjectStatus(sid) : null;
       const pj = pSt?.bound ? pSt.project : null;
       const activeSkillHtml = this.renderActiveSkillPillsHTML(st, sid);
       const pills = [];
       if (kbCount) {
        pills.push(`<button type="button" class="kw-comp-active-chip is-accent" id="btnKbPick-${slotIdx}" data-open-kb-pick="${slotIdx}" title="管理已挂载的参考资料库">${ICONS.kb}<span>参考库 (${kbCount})</span></button>`);
       }
       if (isProjSess) {
        pills.push(`<button type="button" class="kw-comp-active-chip ${pj ? 'is-accent' : ''}" id="btnProjWs-${slotIdx}" data-open-project-ws="${slotIdx}" data-project-mode-toolbar="${esc(sid)}">${ICONS.folder}<span>${pj ? esc(pj.name) : '绑定项目目录'}</span></button>`);
       }
       if (guidedOn) {
        pills.push(`<span class="kw-comp-active-chip is-accent"><span>${ICONS.modeTutor}</span><span>引导学</span><button type="button" class="kw-comp-chip-x" data-dismiss-quick="guided_learning" data-quick-slot="${slotIdx}" aria-label="关闭引导学">×</button></span>`);
       }
       if (activeSkillHtml) pills.push(activeSkillHtml);
       return `<div class="composer-active-pills ${pills.length ? '' : 'hidden'}" id="composerToolbarScroll-${slotIdx}" data-edge-fade="x">${pills.join('')}</div>`;
      })()}

      <div id="ldag-banner-host-${slotIdx}">${this.logicDagPlugin.renderComposerFocusBannerHTML(sid)}</div>
      <div class="kb-rec-strip hidden" id="kb-rec-strip-${slotIdx}" aria-live="polite"></div>
      <div class="composer-box" id="cbox-${slotIdx}">
       <div class="composer-att-strip" id="att-strip-${slotIdx}"></div>
       <div class="composer-quote-bar hidden" id="quote-strip-${slotIdx}"></div>
       <div class="composer-main-row">
        <div class="composer-plus-wrap">
         <input type="file" id="photo-inp-${slotIdx}" accept="image/*" capture="environment" style="display:none">
         <input type="file" id="gallery-inp-${slotIdx}" accept="image/*" style="display:none" multiple>
         <input type="file" id="file-inp-${slotIdx}" ${isNativeMobileShell() ? 'accept="*/*"' : 'accept="image/*,.txt,.md,.markdown,.pdf,.docx,.csv,.json,.html,.htm,.py,.c,.cpp,.cc,.h,.hpp,.js,.mjs,.ts,.tsx,.sql,.java,.rs,.go,.yaml,.yml,.tex,.log"'} style="display:none" multiple>
         <button type="button" class="composer-plus-btn" id="btnComposerPlus-${slotIdx}" data-composer-plus="${slotIdx}" title="上传附件、切换模式与技能" aria-label="更多输入与模式选项">
          <svg viewBox="0 0 18 18" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M9 3.5v11M3.5 9h11"/></svg>
         </button>
        </div>
        <textarea id="input-${slotIdx}" rows="1" enterkeyhint="${this.app?.interactionPrefs?.send_on_enter !== false ? 'send' : 'enter'}" placeholder="${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '问个问题或贴段代码…' : '输入问题、题目或代码…'}">${esc(this._getComposerDraft(sid))}</textarea>
        <button type="button" class="composer-model-subtle hide-on-mobile" data-pop="model" title="${explicitModel ? '切换当前模型' : '切换路由模型'}">
         <span class="pill-lbl">${esc(activeModel.name)}</span>
         ${CHEV_SVG}
        </button>
        <div class="composer-foot-right">
         ${this.renderContextRingButtonHTML(sid, slotIdx)}
         <button type="button" class="icon-btn voice-btn composer-voice-btn" id="btnComposerVoice-${slotIdx}" data-composer-voice="${slotIdx}" title="语音输入" aria-label="语音输入">
          <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="7" y="2.8" width="6" height="9.4" rx="3"/><path d="M4.6 9.8a5.4 5.4 0 0 0 10.8 0"/><path d="M10 15.2v2.4M7.2 17.6h5.6"/></svg>
         </button>
         ${
          st.streaming
           ? `<button type="button" class="btn sm danger composer-stop-btn" data-stop-run="${esc(sid)}" title="停止生成" aria-label="停止生成">停止</button>`
           : `<button type="button" class="btn primary composer-send-btn" data-send-btn="${esc(sid)}" title="发送 (Enter)" aria-label="发送">${ICONS.send}</button>`
         }
        </div>
       </div>
      </div>
     </div>
    </div>
   </div>
  `;
 }

 formatTokenShort(n) {
  const v = Math.max(0, Number(n || 0));
  if (v >= 1000) return `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}K`;
  return `${v}`;
 }

 _isCustomSkill(sk) {
  if (!sk) return false;
  if (sk.builtin === 1 || sk.builtin === true || sk.is_builtin === 1 || sk.is_builtin === true) return false;
  if (sk.builtin === 0 || sk.builtin === false || sk.is_builtin === 0 || sk.is_builtin === false) return true;
  return sk.origin === 'agent' || sk.origin === 'user' || sk.origin === 'custom';
 }

 getAvailableSkills() {
  const fromMeta = (this.meta?.skills || []).filter((x) => x && x.enabled !== 0 && x.enabled !== false);
  const src = fromMeta.length ? fromMeta : DIRECT_BUILTIN_SKILLS;
  const rank = (sk) => {
   if (this._isCustomSkill(sk)) return 0;
   const id = sk?.id;
   if (id === 'visual') return 1;
   if (id === 'socratic') return 2;
   if (id === 'math') return 3;
   if (id === 'code') return 4;
   return 10;
  };
  return [...src].sort((a, b) => rank(a) - rank(b));
 }

 skillIconFor(id) {
  if (id === 'visual') return ICONS.stepboard;
  if (id === 'socratic') return ICONS.modeTutor;
  if (id === 'math') return ICONS.pluginEuler;
  if (id === 'code') return ICONS.code;
  if (id === 'quiz_check' || id === 'exam') return ICONS.modeQuiz;
  if (id === 'research') return ICONS.modeReading;
  if (id === 'summary_outline') return ICONS.pluginLogicDag;
  return ICONS.skill;
 }

 syncSkillToolbarUI(sid, slotIdx) {
  const st = this.slotState(sid);
  const barScroll = document.getElementById(`composerToolbarScroll-${slotIdx}`);
  if (!barScroll) return;
  const pinned = st.pinnedSkills || [];
  const visualOn = pinned.includes('visual');
  const otherPinnedCnt = pinned.filter((x) => x !== 'visual').length;

  const visBtn = barScroll.querySelector(`[data-toggle-skill="visual"]`);
  if (visBtn) {
   visBtn.classList.toggle('is-skill-on', visualOn);
   visBtn.setAttribute('aria-pressed', visualOn ? 'true' : 'false');
   const lbl = visBtn.querySelector('.skill-btn-lbl');
   if (lbl) lbl.textContent = visualOn ? '分步白板 · 开' : '分步白板';
  }
  const pickBtn = barScroll.querySelector(`[data-open-skills-pick]`);
  if (pickBtn) {
   pickBtn.classList.toggle('is-skill-on', otherPinnedCnt > 0);
   const lbl = pickBtn.querySelector('.skill-btn-lbl');
   if (lbl) lbl.textContent = otherPinnedCnt ? `技能 (${otherPinnedCnt})` : '技能';
  }
  const qt = st.quickToggles || {};
  const guidedBtn = barScroll.querySelector(`[data-toggle-quick="guided_learning"]`);
  if (guidedBtn) {
   const on = Boolean(qt.guided_learning);
   guidedBtn.classList.toggle('is-skill-on', on);
   guidedBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
   const lbl = guidedBtn.querySelector('.quick-btn-lbl');
   if (lbl) lbl.textContent = on ? '引导学 · 开' : '引导学';
  }
  const visualExBtn = barScroll.querySelector(`[data-toggle-quick="visual_examples"]`);
  if (visualExBtn) {
   const on = Boolean(qt.visual_examples);
   visualExBtn.classList.toggle('is-skill-on', on);
   visualExBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
   const lbl = visualExBtn.querySelector('.quick-btn-lbl');
   if (lbl) lbl.textContent = on ? '配事例图 · 开' : '配事例图';
  }

  barScroll.querySelectorAll('.kw-active-skill-pill').forEach((el) => el.remove());
  const html = this.renderActiveSkillPillsHTML(st, sid);
  if (html) {
   barScroll.insertAdjacentHTML('beforeend', html);
   barScroll.querySelectorAll('[data-dismiss-skill]').forEach((btn) => {
    btn.onclick = (e) => {
     e.stopPropagation();
     const rmId = btn.dataset.dismissSkill;
     st.pinnedSkills = (st.pinnedSkills || []).filter((x) => x !== rmId);
     st.activeSkills = (st.activeSkills || []).filter((x) => (x?.id || x?.name) !== rmId);
     this.syncSkillToolbarUI(sid, slotIdx);
    };
   });
  }
  barScroll._syncComposerScroll?.();
 }

 _bindComposerToolbarScroll(pane, slot) {
  const toolbar = pane.querySelector(`#composerToolbar-${slot}`);
  const scrollEl = pane.querySelector(`#composerToolbarScroll-${slot}`);
  if (!toolbar || !scrollEl) return;

  const syncScrollState = () => {
   if (!toolbar.isConnected || !scrollEl.isConnected) return;
   const maxScroll = Math.max(0, scrollEl.scrollWidth - scrollEl.clientWidth);
   const isScrollable = maxScroll > 2;
   const canLeft = isScrollable && scrollEl.scrollLeft > 2;
   const canRight = isScrollable && scrollEl.scrollLeft < maxScroll - 2;
   toolbar.classList.toggle('is-scrollable', isScrollable);
   toolbar.classList.toggle('can-scroll-left', canLeft);
   toolbar.classList.toggle('can-scroll-right', canRight);
  };
  scrollEl._syncComposerScroll = syncScrollState;

  scrollEl.addEventListener('scroll', syncScrollState, { passive: true });
  toolbar.addEventListener(
   'wheel',
   (ev) => {
    if (scrollEl.scrollWidth <= scrollEl.clientWidth + 2) return;
    const delta = Math.abs(ev.deltaX) > Math.abs(ev.deltaY) ? ev.deltaX : ev.deltaY;
    if (!delta) return;
    ev.preventDefault();
    scrollEl.scrollLeft += delta;
    syncScrollState();
   },
   { passive: false }
  );

  // 鼠标按住左右拖动滑动（像手机端手势一样顺滑，不干扰正常点击胶囊）
  let suppressClick = false;
  scrollEl.addEventListener(
   'click',
   (ev) => {
    if (!suppressClick) return;
    ev.preventDefault();
    ev.stopPropagation();
    suppressClick = false;
   },
   true
  );
  scrollEl.addEventListener('pointerdown', (ev) => {
   if (ev.pointerType !== 'mouse' || ev.button !== 0) return;
   if (scrollEl.scrollWidth <= scrollEl.clientWidth + 2) return;
   const startX = ev.clientX;
   const startScroll = scrollEl.scrollLeft;
   let dragged = false;
   const onMove = (me) => {
    const dx = me.clientX - startX;
    if (!dragged && Math.abs(dx) > 5) {
     dragged = true;
     toolbar.classList.add('is-dragging');
    }
    if (dragged) {
     scrollEl.scrollLeft = startScroll - dx;
     syncScrollState();
    }
   };
   const onUp = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onUp);
    toolbar.classList.remove('is-dragging');
    if (dragged) {
     suppressClick = true;
     setTimeout(() => {
      suppressClick = false;
     }, 60);
    }
   };
   window.addEventListener('pointermove', onMove);
   window.addEventListener('pointerup', onUp);
   window.addEventListener('pointercancel', onUp);
  });

  toolbar.querySelectorAll('[data-tb-scroll]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    const dir = Number(btn.dataset.tbScroll) || 1;
    const step = Math.max(150, Math.round(scrollEl.clientWidth * 0.58));
    scrollEl.scrollBy({ left: dir * step, behavior: 'smooth' });
   });
  });

  const cleanups = [];
  if (typeof ResizeObserver !== 'undefined') {
   const ro = new ResizeObserver(syncScrollState);
   ro.observe(toolbar);
   ro.observe(scrollEl);
   cleanups.push(() => ro.disconnect());
  }
  if (typeof MutationObserver !== 'undefined') {
   const mo = new MutationObserver(() => requestAnimationFrame(syncScrollState));
   mo.observe(scrollEl, { childList: true, subtree: true, characterData: true });
   cleanups.push(() => mo.disconnect());
  }
  const onWinResize = () => syncScrollState();
  window.addEventListener('resize', onWinResize);
  cleanups.push(() => window.removeEventListener('resize', onWinResize));
  if (!Array.isArray(this._toolbarCleanups)) this._toolbarCleanups = [];
  this._toolbarCleanups.push(() => cleanups.forEach((fn) => fn()));

  requestAnimationFrame(syncScrollState);
  setTimeout(syncScrollState, 180);
 }

 renderActiveSkillPillsHTML(st, sid) {
  const seen = new Set();
  const list = [];
  const metaSkills = this.getAvailableSkills();
  const visualPinned = (st?.pinnedSkills || []).includes('visual');
  for (const id of st?.pinnedSkills || []) {
   if (!id || seen.has(id)) continue;
   seen.add(id);
   if (id === 'visual') continue; // 「分步白板」已由工具条常驻开关承载，避免重复胶囊
   const found = metaSkills.find((x) => x.id === id);
   list.push({ id, name: found?.name || id, pinned: true });
  }
  for (const sk of st?.activeSkills || []) {
   const id = sk?.id || sk?.name;
   if (!id || seen.has(id)) continue;
   if (id === 'visual' && visualPinned) continue;
   seen.add(id);
   list.push({ id, name: sk?.name || id, pinned: false });
  }
  if (!list.length) return '';
  return list
   .slice(0, 3)
   .map(
    (sk) =>
     `<span class="kw-active-skill-pill" title="本会话已激活技能（点击 × 可取消）"><span>技能：${esc(sk.name)}</span><button type="button" class="kw-sk-x" data-dismiss-skill="${esc(sk.id)}" data-dismiss-sid="${esc(sid)}" aria-label="取消激活技能 ${esc(sk.name)}">×</button></span>`
   )
   .join('');
 }

 computeContextMetrics(sid, draftText = '', windowOverride = 0) {
  const s = this.getSession(sid);
  const st = this.slotState(sid);
  const { activeModel } = this.resolveSessionModel(s);
  const u = st.contextUsage || s?.meta?.context_usage || null;
  const modelNativeWin = Math.max(4096, Math.round(Number(activeModel?.context_window || 128000)));
  const rawSessWin = Number(s?.settings?.context_window || 0);
  const clampedSessWin = rawSessWin > 0 ? Math.min(rawSessWin, modelNativeWin) : 0;
  const rawUsageWin = Number(u?.window_limit || 0);
  const clampedUsageWin = rawUsageWin > 0 ? Math.min(rawUsageWin, modelNativeWin) : 0;
  const overrideWin = Number(windowOverride || 0) > 0 ? Math.min(Number(windowOverride), modelNativeWin) : 0;
  const windowLimit = Math.max(4096, overrideWin || clampedSessWin || clampedUsageWin || modelNativeWin);
  const budgetLimit = Math.min(windowLimit, Number(s?.settings?.context_budget || u?.context_budget || Math.round(windowLimit * 0.65)));

  const attChars = (st.pendingUploads || []).reduce(
   (acc, it) => acc + Number(it.chars || (it.kind === 'image' ? 1100 : 0)),
   0
  );
  const draftTokens = Math.ceil((String(draftText || '').length + attChars) * 0.65);

  const staticPrefix = Number(u?.breakdown?.static_prefix || 1420);
  const memAndRag = Number(u?.breakdown?.memory_and_rag ?? st.context?.used_tokens ?? 280);
  if (st._cachedHistChars === undefined || st._cachedHistLen !== st.messages.length) {
   st._cachedHistChars = st.messages.reduce((acc, m) => acc + String(m.content || '').length, 0);
   st._cachedHistLen = st.messages.length;
  }
  const histChars = st._cachedHistChars;
  const estHistTokens = Math.ceil(histChars * 0.6);
  const historyTokens = Number(u?.breakdown?.history ?? estHistTokens) + draftTokens;
  const outputTokens = Number(u?.breakdown?.output ?? u?.output ?? 0);

  const baseUsed = u?.input
   ? Number(u.input) + Number(u.output || 0) + draftTokens
   : st.messages.length || draftTokens
   ? staticPrefix + memAndRag + historyTokens
   : staticPrefix;
  const usedTokens = Math.max(staticPrefix, baseUsed);
  const pctRaw = Math.min(100, (usedTokens / windowLimit) * 100);
  const pctLabel = pctRaw < 10 ? `${pctRaw.toFixed(1)}%` : `${Math.round(pctRaw)}%`;

  const providerCached = Number(u?.provider_cached ?? u?.cached ?? 0);
  const prefixReused = Boolean(u?.prefix_reused);
  const prefixTokens = Number(u?.prefix_tokens || staticPrefix);
  const cachedTokens = providerCached;
  const ragCached = Boolean(u?.ctx_cache_hit || st.context?.cached);
  const hasProviderHit = providerCached > 0;
  const hasCacheHit = hasProviderHit || ragCached;
  const cacheHitPct =
   usedTokens > 0 && providerCached > 0
    ? Math.min(98, Math.max(1, Math.round((providerCached / Math.max(usedTokens, providerCached)) * 100)))
    : 0;

  return {
   usedTokens,
   windowLimit,
   budgetLimit,
   pctRaw,
   pctLabel,
   cachedTokens,
   providerCached,
   prefixReused,
   prefixTokens,
   ragCached,
   hasProviderHit,
   hasCacheHit,
   cacheHitPct,
   draftTokens,
   breakdown: {
    staticPrefix,
    memAndRag,
    historyTokens,
    outputTokens,
   },
   modelName: u?.model || activeModel?.name || '当前模型',
  };
 }

 renderContextRingInnerHTML(m) {
  const r = 7.6;
  const circ = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, Math.round(m.pctRaw || 0)));
  const visualPct = Math.max(7, pct);
  const dashOffset = (circ * (1 - visualPct / 100)).toFixed(2);
  return `
   <span class="ctx-ring-svg-wrap" aria-hidden="true">
    <svg class="ctx-ring-svg" viewBox="0 0 20 20" width="18" height="18">
     <circle class="ctx-ring-track" cx="10" cy="10" r="${r}" />
     <circle class="ctx-ring-prog" cx="10" cy="10" r="${r}" stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${dashOffset}" />
    </svg>
   </span>
  `;
 }

 renderContextRingButtonHTML(sid, slotIdx) {
  const inp = document.getElementById(`input-${slotIdx}`);
  const m = this.computeContextMetrics(sid, inp?.value || '');
  const stateCls = `${m.hasCacheHit ? 'is-cached' : ''} ${m.pctRaw >= 85 ? 'is-high' : m.pctRaw >= 65 ? 'is-mid' : ''}`.trim();
  const pct = Math.max(0, Math.min(100, Math.round(m.pctRaw || 0)));
  return `
   <button type="button" class="ctx-usage-ring-btn is-pure-dot ${stateCls}" id="ctx-ring-${slotIdx}" data-ctx-ring="${esc(sid)}" data-ctx-slot="${slotIdx}" aria-label="上下文与思考调节 (${pct}%)" title="上下文 ${pct}% · ${m.usedTokens.toLocaleString()} / ${m.windowLimit.toLocaleString()} Tokens（点击查看详情与思考强度）">
    ${this.renderContextRingInnerHTML(m)}
   </button>
  `;
 }

 updateComposerContextRing(sid, slotIdx) {
  const btn = document.getElementById(`ctx-ring-${slotIdx}`);
  if (!btn) return;
  const inp = document.getElementById(`input-${slotIdx}`);
  const m = this.computeContextMetrics(sid, inp?.value || '');
  const pct = Math.max(0, Math.min(100, Math.round(m.pctRaw || 0)));
  btn.classList.toggle('is-cached', m.hasCacheHit);
  btn.classList.toggle('is-high', m.pctRaw >= 85);
  btn.classList.toggle('is-mid', m.pctRaw >= 65 && m.pctRaw < 85);
  btn.setAttribute('aria-label', `上下文与思考调节 (${pct}%)`);
  btn.setAttribute('data-kw-tip', `上下文 ${pct}% · ${m.usedTokens.toLocaleString()} / ${m.windowLimit.toLocaleString()} Tokens`);
  const prog = btn.querySelector('.ctx-ring-prog');
  if (prog) {
   const r = 7.6;
   const circ = 2 * Math.PI * r;
   const visualPct = Math.max(7, pct);
   const dashOffset = (circ * (1 - visualPct / 100)).toFixed(2);
   prog.setAttribute('stroke-dashoffset', dashOffset);
  } else {
   btn.innerHTML = this.renderContextRingInnerHTML(m);
  }
  try {
   document.querySelector('.kw-ctx-effort-pop')?._updateLiveMetrics?.();
  } catch {}
 }

 openContextUsagePopover(anchorBtn, sid, slotIdx) {
  openReasoningAndContextPopover({ anchorBtn, chat: this, sid, slotIdx });
 }

 buildAdaptiveStarterCards(s) {
  // 与首页「今日推荐」严格共用同一推荐池与同一回写状态
  const genericRe = /^(?:新对话|学习会话|对照推演会话|AI\s*对话|对话)$/i;
  const hasHistory = (this.sessions || []).some(
   (x) => Number(x.message_count || 0) > 0 || (x.title && !genericRe.test(String(x.title).trim()))
  );
  const bundle = buildUnifiedTodayRecs({
   dailyData: this.daily?.data || {},
   session: s,
   kbs: this.meta?.kbs || [],
   userTracks: this.app?.userTracks || [],
   offset: this.starterOffset || 0,
   hasHistory,
  });
  const modeIconMap = {
   tutor: ICONS.modeTutor,
   quiz: ICONS.modeQuiz,
   feynman: ICONS.modeFeynman,
   reading: ICONS.modeReading,
   chat: ICONS.modeChat,
  };
  return {
   isEmptyUser: Boolean(bundle.isEmptyUser),
   contextHint: bundle.contextHint,
   cards: bundle.top4.map((item) => ({
    id: item.id,
    conceptId: item.conceptId || '',
    rawTitle: item.title,
    subject: item.subject || '今日推荐',
    kind: item.kind || 'concept',
    claimed: item.claimed,
    mode: item.mode || 'tutor',
    icon: item.isCode ? ICONS.code : modeIconMap[item.mode] || ICONS.modeTutor,
    title: item.title,
    desc: item.claimed ? `今天聊过了 · ${item.reason}` : item.reason,
    prompt: item.prompt,
   })),
  };
 }

 mountPaneMessages(sid, slotIdx, { deferScroll = false, keepLastTraceOpen = false, animateStartersIn = false } = {}) {
  const container = document.getElementById(`msgs-${slotIdx}`);
  const scrollBox = document.getElementById(`scroll-${slotIdx}`);
  if (!container) return;
  const st = this.slotState(sid);
  const s = this.getSession(sid);
  const inlineSnap =
   !deferScroll && container.querySelector('.msg-row')
    ? this._capturePaneScrollSnapshot(slotIdx, sid)
    : null;

  const isLocalPreviewHost = typeof location !== 'undefined' && (location.hostname === '127.0.0.1' || location.hostname === 'localhost');
  const forcePreviewEmpty = isLocalPreviewHost && new URLSearchParams(location.search || '').get('kw_preview_empty') === '1';
  const forcePreviewBanner = isLocalPreviewHost && new URLSearchParams(location.search || '').get('kw_preview_banner') === '1';
  if ((!st.messages.length || forcePreviewEmpty) && !st.streaming) {
   const built = this.buildAdaptiveStarterCards(s);
   const isEmptyUser = forcePreviewEmpty ? true : built.isEmptyUser;
   const contextHint = built.contextHint;
   const cards = forcePreviewEmpty ? [] : built.cards;
   const hideChatOffline = sessionStorage.getItem('kw_hide_chat_offline') === '1';
   const hasDirect = hasConfiguredDirectModel();
   const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
   const mobOfflineBanner =
    forcePreviewBanner || (isMobileUnconfigured() && !hasDirect && !hideChatOffline)
     ? `<div class="kw-slim-banner info is-floating-strip" id="chatOfflineSlimBanner">
         <span class="kw-slim-ico" aria-hidden="true">${ICONS.link || ICONS.info}</span>
         <span class="kw-slim-txt" id="chatOfflineStatusTxt">${
          isMob
           ? '配好模型即可直聊，也可连电脑同步'
           : '本机服务未响应，可配直连模型或检查连接'
         }</span>
         <div class="kw-slim-acts">
          <button type="button" class="kw-slim-link" data-chat-goto-models="1">配模型</button>
          ${
           isMob
            ? `<button type="button" class="kw-slim-link is-muted" data-chat-lan-discover="1">连电脑</button>`
            : `<button type="button" class="kw-slim-link is-muted" data-chat-goto-sync="1">连手机</button>`
          }
          <button type="button" class="kw-slim-close" data-chat-dismiss-offline="1" title="收起提示" aria-label="关闭提示">×</button>
         </div>
        </div>`
     : '';
   const headingTxt =
    s?.mode === 'tutor'
     ? '从你已经懂的地方一步步往下聊'
     : s?.mode === 'feynman'
     ? '试着把你的理解讲给我听，一起查漏补缺'
     : s?.mode === 'quiz'
     ? '挑个知识点做几道题检验一下'
     : '今天想弄懂哪个问题？';
   const isIncognitoEmpty = Boolean(s?.meta?.incognito);
   const neutralIncogStarters = [
    { title: '用直观类比解释一个抽象概念', desc: '不带任何历史偏好，从零清晰拆解原理', prompt: '请用生活类比和最小步骤，清晰讲透香农信息熵的物理直觉。' },
    { title: '帮我推导并验证一道数学或物理题', desc: '逐步演算每一步依据，可交互画图验证', prompt: '请推导一阶 RC 低通滤波器的幅频响应，并用可调截止频率的函数图展示。' },
    { title: '审阅一段思路或代码边界', desc: '独立临时讨论，结束后不写入记忆与知识网', prompt: '请帮我分析二分查找中左右闭区间与左闭右开写法的循环不变量区别。' },
   ];
   container.innerHTML = isIncognitoEmpty
    ? `
    ${mobOfflineBanner}
    <div class="welcome is-incognito-welcome">
     <div class="kw-incog-welcome-ico" aria-hidden="true">${ICONS.incognito}</div>
     <h1>临时无痕对话</h1>
     <p class="welcome-empty-desc">本次对话不读取也不写入你的个人学习画像、长期记忆、历史记录与知识网，退出清空后不留痕迹。</p>
     <div class="starter-grid">
      ${neutralIncogStarters
       .map(
        (c) => `<button type="button" class="starter-card" data-starter-mode="chat" data-starter="${esc(c.prompt)}">
         <div class="starter-card-body">
          <div class="s-title">${esc(c.title)}</div>
          <div class="s-desc">${esc(c.desc)}</div>
         </div>
        </button>`
       )
       .join('')}
     </div>
    </div>
   `
    : isEmptyUser || !cards.length
     ? `
    ${mobOfflineBanner}
    <div class="welcome is-empty-user">
     <h1>${esc(headingTxt)}</h1>
     <p class="welcome-empty-desc">直接输入任何问题、题目或代码即可开聊；也可以先导入开放题库或定个小目标。</p>
     <div class="welcome-empty-actions">
      <button type="button" class="btn sm primary" data-welcome-focus-input="1">直接开始提问</button>
      <button type="button" class="btn sm" data-welcome-open-store="1">↓ 导入题库或资料</button>
      <button type="button" class="btn sm ghost" data-welcome-set-goal="1">◎ 定个学习目标</button>
     </div>
    </div>
   `
     : `
    ${mobOfflineBanner}
    <div class="welcome">
     <div class="welcome-head-row">
      <h1>${esc(headingTxt)}</h1>
      <button type="button" class="btn sm ghost starter-refresh-btn" data-refresh-starters="${slotIdx}" aria-label="换一批">${ICONS.refresh}<span>换一批</span></button>
     </div>
     <div class="starter-grid">
      ${cards
       .map(
        (c) => `<button type="button" class="starter-card ${c.claimed ? 'is-claimed' : ''} is-kind-${esc(c.kind || 'concept')}" data-starter-id="${esc(c.id || '')}" data-starter-concept="${esc(c.conceptId || '')}" data-starter-title="${esc(c.rawTitle || c.title)}" data-starter-mode="${esc(c.mode)}" data-starter="${esc(c.prompt)}">
         <div class="starter-card-head">
          <span class="s-sym">${c.icon}</span>
          <span class="starter-card-tag is-${c.kind === 'wrong' ? 'err' : c.kind === 'review' ? 'warn' : 'muted'}">${esc(c.subject || '今日推荐')}</span>
          <span class="starter-card-go">${c.claimed ? '已学' : '→'}</span>
         </div>
         <div class="starter-card-body">
          <div class="s-title">${renderInlineMath(c.title)}</div>
          <div class="s-desc">${renderInlineMath(c.desc)}</div>
         </div>
        </button>`
       )
       .join('')}
     </div>
    </div>
   `;
   const welcomeBox = container.querySelector('.welcome');
   if (welcomeBox) mountEmptyStarfield(welcomeBox);
   if (animateStartersIn && !isReducedMotion()) {
    const freshCards = Array.from(container.querySelectorAll('.starter-grid .starter-card'));
    const inDur = scaledMs(240);
    const inStagger = scaledMs(32);
    freshCards.forEach((c, idx) => {
     c.animate?.(
      [
       { opacity: 0, transform: 'translate3d(0, 14px, 0) scale(0.98)' },
       { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
      ],
      {
       duration: inDur,
       delay: idx * inStagger,
       easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
       fill: 'backwards',
      }
     );
    });
   }
   container.querySelector('[data-welcome-focus-input]')?.addEventListener('click', () => {
    const ta = document.getElementById(`input-${slotIdx}`);
    ta?.focus();
   });
   container.querySelector('[data-welcome-open-store]')?.addEventListener('click', (e) => {
    this.app.switchView('store', { fullView: true, tab: 'all', returnView: 'daily' }, e);
   });
   container.querySelector('[data-welcome-set-goal]')?.addEventListener('click', () => {
    openGoalPlannerModal(this.app, async () => {
     await this.daily?.load?.(true);
     this.mountPaneMessages(sid, slotIdx);
    });
   });
   container.querySelector('[data-chat-dismiss-offline]')?.addEventListener('click', () => {
    sessionStorage.setItem('kw_hide_chat_offline', '1');
    container.querySelector('#chatOfflineSlimBanner')?.remove();
   });
   container.querySelector('[data-chat-goto-models]')?.addEventListener('click', () => {
    this.app.switchView('studio', 'models');
   });
   container.querySelector('[data-chat-lan-discover]')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    const stEl = container.querySelector('#chatOfflineStatusTxt');
    btn.disabled = true;
    btn.textContent = '正在找…';
    try {
     const res = await autoDiscoverAndSyncLan({
      onProgress: (txt) => {
       if (stEl) stEl.textContent = txt;
      },
     });
     toast(`连上电脑了，已把 ${res.counts?.notes ?? 0} 篇笔记同步到手机`, '✓', 3600);
     await this.refreshMeta().catch(() => {});
     await this.refreshSessions().catch(() => {});
     this.render();
    } catch (e) {
     toast(e.message || '没找到同一 Wi-Fi 下的电脑', '△', 4200);
     if (stEl) stEl.textContent = '没找到电脑，推荐点去配模型直接在手机上聊';
     btn.disabled = false;
     btn.textContent = '连电脑';
    }
   });
   container.querySelector('[data-chat-goto-sync]')?.addEventListener('click', () => {
    this.app.switchView('studio', 'sync');
   });
   container.querySelector('[data-refresh-starters]')?.addEventListener('click', (ev) => {
    if (this._swappingStarters) return;
    const btn = ev.currentTarget;
    const ico = btn?.querySelector('svg');
    const oldCards = Array.from(container.querySelectorAll('.starter-grid .starter-card'));
    const animateSwap = !isReducedMotion() && oldCards.length > 0 && typeof oldCards[0].animate === 'function';
    if (!animateSwap) {
     this.starterOffset = (this.starterOffset || 0) + 4;
     this.mountPaneMessages(sid, slotIdx);
     return;
    }
    this._swappingStarters = true;
    ico?.animate?.([{ transform: 'rotate(0deg)' }, { transform: 'rotate(360deg)' }], {
     duration: scaledMs(380),
     easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
    });
    const outDur = scaledMs(150);
    const outStagger = scaledMs(20);
    const anims = oldCards.map((c, idx) =>
     c.animate(
      [
       { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
       { opacity: 0, transform: 'translate3d(0, 12px, 0) scale(0.98)' },
      ],
      {
       duration: outDur,
       delay: idx * outStagger,
       easing: 'cubic-bezier(0.4, 0, 1, 1)',
       fill: 'forwards',
      }
     )
    );
    Promise.allSettled(anims.map((a) => a.finished)).finally(() => {
     this._swappingStarters = false;
     this.starterOffset = (this.starterOffset || 0) + 4;
     this.mountPaneMessages(sid, slotIdx, { animateStartersIn: true });
    });
   });
   container.querySelectorAll('[data-starter]').forEach((card) => {
    card.onclick = async () => {
     const targetMode = card.dataset.starterMode;
     const prompt = card.dataset.starter;
     const recId = card.dataset.starterId || '';
     const recTitle = card.dataset.starterTitle || '';
     const conceptId = card.dataset.starterConcept || '';
     if (recId) saveTodayClaim(recId, { status: 'claimed', title: recTitle, sessionId: sid });
     if (recTitle || conceptId) {
      recordConceptBehaviorEvent({ conceptId, conceptName: recTitle, eventType: 'dialogue_learning', payload: { session_id: sid, source: 'chat_starter' } });
     }
     if (s && s.mode !== targetMode) {
      if (String(sid).startsWith('local-')) {
       s.mode = targetMode;
      } else {
       const updated = await api.put(`/api/chat/sessions/${sid}`, { mode: targetMode }).catch(() => ({ mode: targetMode }));
       Object.assign(s, updated);
      }
     }
     await this.sendMessage(sid, prompt);
    };
   });
   return;
  }

  // 将每轮对话中连续的 assistant + tool 消息合并为【唯一一个 AI 导师回复块】，思考与工具执行统一收纳在同一个灰色折叠框中
  if (this._cleanAnswers.size > 400) {
   this._cleanAnswers.clear();
  }
  const htmlParts = [];
  let lastUserContent = '';
  for (let i = 0; i < st.messages.length; i++) {
   const m = st.messages[i];
   if (m.role === 'user') {
    lastUserContent = m.content || '';
    const cmd = m.meta?.command;
    const rawUserContent = String(m.content || '');
    let displayUserContent = rawUserContent;
    if (cmd) {
     const cmdClean = String(cmd).trim();
     const escCmd = cmdClean.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
     const stripped = rawUserContent.replace(new RegExp(`^\\s*${escCmd}(?=$|[\\s:：,，;；/\\-])\\s*`), '');
     if (stripped !== rawUserContent) displayUserContent = stripped;
    }
    const imgs = Array.isArray(m.meta?.images) ? m.meta.images : [];
    const atts = Array.isArray(m.meta?.attachments) ? m.meta.attachments : [];
    const imgsHTML = imgs.length
     ? `<div class="msg-img-grid">${imgs.map((u) => `<img src="${esc(u)}" alt="上传图片" data-zoom-img="${esc(u)}">`).join('')}</div>`
     : '';
    const attsHTML = atts.length
     ? `<div class="msg-file-list">${atts
       .map(
        (a, aIdx) =>
         `<div class="msg-file-card file-copy-host" data-copy-text="${esc(a.text || '')}"><div class="msg-file-main"><span class="msg-file-ic">${ICONS.file}</span><div class="msg-file-info"><div class="msg-file-name" title="${esc(a.filename || '上传文件')}">${esc(a.filename || '上传文件')}</div><div class="msg-file-meta">${a.chars ? `${a.chars.toLocaleString()} 字` : `${Math.max(1, Math.round((a.size || 0) / 1024))} KB`}</div></div></div><div class="msg-file-acts">${a.text ? `<button type="button" class="btn sm ghost" data-prev-att="${esc(m.id)}:${aIdx}" data-att-idx="${aIdx}">查看</button>` : ''}${a.text ? `<button type="button" class="btn sm ghost copy-file-btn" data-copy-text="${esc(a.text)}">复制文件</button>` : ''}</div></div>`
       )
       .join('')}</div>`
     : '';
    htmlParts.push(`
     <div class="msg-row user" data-mid="${esc(m.id)}">
      <div class="msg-user-bubble">${imgsHTML}${cmd ? `<span class="msg-cmd-tag">${esc(cmd)}</span>` : ''}${renderInlineMath(displayUserContent)}${attsHTML}</div>
      <div class="msg-hover-bar">
       <button type="button" class="msg-act-ico" data-msg-act="copy" data-mid="${esc(m.id)}" title="复制" aria-label="复制">${ICONS.copy}</button>
       <button type="button" class="msg-act-ico" data-msg-act="edit" data-mid="${esc(m.id)}" title="编辑重发" aria-label="编辑重发">${ICONS.edit}</button>
       <button type="button" class="msg-act-ico" data-msg-act="fork" data-mid="${esc(m.id)}" title="从此分叉" aria-label="从此分叉">${ICONS.branch}</button>
      </div>
     </div>
    `);
    continue;
   }

   // 收集本轮所有连续非 user 消息（多步思考、多次工具调用、最终解答合并为一个整体）
   const turnMsgs = [m];
   while (i + 1 < st.messages.length && st.messages[i + 1].role !== 'user') {
    turnMsgs.push(st.messages[++i]);
   }

   const toolResultsById = new Map();
   const unpairedToolQueue = [];
   for (const tm of turnMsgs) {
    if (tm.role === 'tool') {
     if (tm.tool_call_id) toolResultsById.set(tm.tool_call_id, tm);
     else unpairedToolQueue.push(tm);
    }
   }
   const consumedToolMsgs = new Set();
   const assistantIndices = turnMsgs
    .map((tm, idx) => (tm.role === 'assistant' ? idx : -1))
    .filter((idx) => idx >= 0);
   const lastAssistantIdx = assistantIndices.length ? assistantIndices[assistantIndices.length - 1] : -1;

   const traceItems = [];
   const answerParts = [];
   const mergedSources = [];
   const usageTotal = { input: 0, output: 0 };
   let totalThinkingMs = 0;
   let primaryMid = turnMsgs[turnMsgs.length - 1]?.id || m.id;

   turnMsgs.forEach((tm, idx) => {
    if (tm.role === 'assistant') {
     primaryMid = tm.id;
     for (const src of tm.meta?.sources || []) {
      if (!mergedSources.some((x) => x.n === src.n && x.title === src.title)) {
       mergedSources.push(src);
      }
     }
     if (tm.meta?.usage) {
      usageTotal.input += Number(tm.meta.usage.input || 0);
      usageTotal.output += Number(tm.meta.usage.output || 0);
     }
     if (Number(tm.meta?.thinking_ms || 0) > 0) {
      totalThinkingMs += Number(tm.meta.thinking_ms);
     }
     const { thoughts, cleanText } = extractThinkingSegments(tm.content || '');
     const seenThink = new Set();
     const metaThink = typeof tm.meta?.thinking === 'string' ? tm.meta.thinking.trim() : '';
     if (metaThink) {
      seenThink.add(metaThink);
      traceItems.push({ kind: 'think', text: metaThink });
     }
     for (const th of thoughts) {
      const thTxt = String(th.text || '').trim();
      if (thTxt && !seenThink.has(thTxt)) {
       seenThink.add(thTxt);
       traceItems.push({ kind: 'think', text: thTxt });
      }
     }
     const isSubstantive = Boolean(
      cleanText && (
       cleanText.length >= 140 ||
       /```(?:stepboard|whiteboard|plot|quiz|mermaid|svg|code|[a-z]*)/i.test(cleanText) ||
       /^#{1,4}\s/m.test(cleanText) ||
       /^\|.+\|/m.test(cleanText) ||
       /\$\$[\s\S]+\$\$/.test(cleanText)
      )
     );
     const isSuperseded = Boolean(tm.meta?.superseded_by_final);
     const isIntermediateStep = idx < lastAssistantIdx || Boolean(tm.tool_calls?.length && idx < turnMsgs.length - 1);
     if (cleanText) {
      if (isSuperseded || (isIntermediateStep && !isSubstantive)) {
       traceItems.push({ kind: 'think', text: cleanText });
      } else {
       if (answerParts.length && answerParts.some((prev) => this._isOverlappingAnswer(prev, cleanText))) {
        while (answerParts.length) {
         const oldPart = answerParts.shift();
         if (oldPart) traceItems.push({ kind: 'think', text: oldPart });
        }
       }
       answerParts.push(cleanText);
      }
     }
     for (const tc of tm.tool_calls || []) {
      let matched = tc.id ? toolResultsById.get(tc.id) : null;
      if (!matched && unpairedToolQueue.length) matched = unpairedToolQueue.shift();
      if (matched) consumedToolMsgs.add(matched);
      traceItems.push({
       kind: 'tool',
       name: tc.name || matched?.name || 'tool',
       args: tc.arguments,
       result: matched?.content || '',
      });
     }
    } else if (tm.role === 'tool' && !consumedToolMsgs.has(tm)) {
     // 若未被 tool_call_id 预消费，检查是否属于后续未配对项
     if (!tm.tool_call_id || !turnMsgs.some((a) => a.role === 'assistant' && (a.tool_calls || []).some((c) => c.id === tm.tool_call_id))) {
      consumedToolMsgs.add(tm);
      traceItems.push({
       kind: 'tool',
       name: tm.name || 'tool',
       args: null,
       result: tm.content || '',
      });
     }
    }
   });

   const finalAnswer = answerParts.filter(Boolean).join('\n\n').trim();
   this._cleanAnswers.set(primaryMid, finalAnswer);
   const tutorTitle = this.app.tutorName || 'AI 导师';
   const traceHTML = traceItems.length
    ? this.renderUnifiedTraceBoxHTML(traceItems, { open: false, streaming: false, elapsedMs: totalThinkingMs })
    : '';
   const answerHTML = finalAnswer
    ? renderMarkdown(finalAnswer, { sources: mergedSources })
    : traceHTML
    ? `<div class="tiny kw-blank-reply-fb"><span>本轮思考未输出正文</span><button type="button" class="btn sm ghost" data-msg-act="regen" data-mid="${esc(primaryMid)}">点击重新生成</button></div>`
    : '<span class="tiny">（已完成处理）</span>';

   const turnMidList = turnMsgs.map((tm) => tm.id).filter(Boolean);
   const turnMidsAttr = turnMidList.join(',');
   const turnRunId = turnMsgs.map((tm) => tm?.meta?.run_id).find(Boolean) || '';
   const runCps = turnRunId && st.runCheckpoints ? st.runCheckpoints[turnRunId] : null;
   const activeCps = Array.isArray(runCps) ? runCps.filter((c) => !c.reverted) : [];
   const undoRunHTML = activeCps.length
    ? `<button type="button" class="msg-draft-ref-pill" data-revert-run="${esc(turnRunId)}" title="一键撤回本轮修改并还原原文件（${esc(activeCps.map((x) => x.display_path || x.path).join('、'))}）">↶ 一键撤回 (${activeCps.length} 项：${esc(activeCps.map((x) => x.display_path || x.path).slice(0, 2).join('、'))}${activeCps.length > 2 ? '…' : ''})</button>`
    : Array.isArray(runCps) && runCps.length
    ? `<span class="tiny" data-reverted-run="${esc(turnRunId)}" style="color:var(--ink-3);margin-left:4px">已一键撤回本轮文件修改</span>`
    : '';
   const sCurForTurn = this.getSession(sid);
   const turnDraftRefs = (sCurForTurn?.meta?.draft_refs || []).filter(
    (dr) => dr?.message_id && turnMidList.includes(dr.message_id)
   );
   const turnDraftRowHTML = turnDraftRefs.length
    ? `<div class="msg-draft-ref-row">${turnDraftRefs
       .map(
        (dr) =>
         `<button type="button" class="msg-draft-ref-pill" data-open-draft-ref="${esc(dr.id)}" data-draft-sid="${esc(sid)}" data-draft-status="${esc(dr.status || 'pending')}" data-note-path="${esc(dr.note_path || '')}" title="点击直达草稿箱对应条目">${dr.status === 'accepted' ? `已入库：${esc(dr.title || '查看笔记')}` : `草稿箱索引：${esc(dr.title || '点击审阅')} →`}</button>`
       )
       .join('')}<button type="button" class="msg-draft-ref-goto" data-goto-drafts-box="1">前往草稿箱</button></div>`
    : '';
   const rawAppliedHabits = Array.isArray(st.context?.applied_habits)
    ? st.context.applied_habits
    : filterLocalLearnRulesForSession(loadLocalLearnRules(), sCurForTurn);
   const enabledRules = rawAppliedHabits.filter((r) => r && r.enabled !== false && String(r.text || '').trim());
   const memStrat = st.context?.memory?.strategy || 'v6';
   const memHits = (st.context?.memory?.items || []).filter((it) => it && (it.content || it.key || it.title)).slice(0, 3);
   const attrCount = enabledRules.length + memHits.length;
   const attrSummaryTxt =
    getUiLang() === 'en'
     ? `Used ${enabledRules.length} teaching habit(s)${memHits.length ? ` & ${memHits.length} memory item(s)` : ''} for this reply (click to inspect)`
     : `本次回答参考了 ${enabledRules.length} 条讲解习惯${memHits.length ? `与 ${memHits.length} 条学习记忆` : ''}（点击查看或一键忘掉）`;
   const attrHTML = attrCount
    ? `<details class="kw-mem-attr">
        <summary>${esc(attrSummaryTxt)}</summary>
        <div class="kw-mem-attr-list">
         ${enabledRules
          .map(
           (r) => `<div class="kw-mem-attr-row">
            <span class="chip">${esc(r.category || '习惯')}${r.subject && r.subject !== 'global' ? ` · ${esc(r.subject)}` : ''}</span>
            <span class="kw-mem-attr-txt">${esc(r.text)}</span>
            <button type="button" class="btn sm ghost danger" data-forget-rule="${esc(r.id || r.text)}">忘掉这条</button>
           </div>`
          )
          .join('')}
         ${memHits
          .map(
           (mh) => `<div class="kw-mem-attr-row">
            <span class="chip accent">记忆</span>
            <span class="kw-mem-attr-txt">${esc(mh.content || mh.title || mh.key || '关联背景')}</span>
            ${mh.id ? `<button type="button" class="btn sm ghost danger" data-forget-mem="${esc(mh.id)}" data-forget-mem-strat="${esc(mh.strategy || memStrat)}">忘掉这条</button>` : ''}
           </div>`
          )
          .join('')}
        </div>
       </details>`
    : '';
   const inlineCodeCard = finalAnswer
    ? detectInlineCodeCard(finalAnswer, lastUserContent, sCurForTurn?.title || '')
    : null;
   let inlineCodeHTML = '';
   if (inlineCodeCard) {
    const inlineCardKey = `${sid}:${primaryMid}:inline-code`;
    this._inlineCodeCards.set(inlineCardKey, inlineCodeCard);
    const isCardOpen = this._inlineCodeOpen.has(inlineCardKey);
    const runBadge =
     inlineCodeCard.lang === 'javascript'
      ? '隔离沙箱直跑'
      : isMobileUnconfigured()
      ? '未连电脑 · 可切换 JS 沙箱或请 AI 批改'
      : `${inlineCodeCard.lang.toUpperCase()} · 原地可运行`;
    const hostDomId = `inline-code-host-${inlineCardKey.replace(/[^a-zA-Z0-9_-]/g, '_')}`;
    inlineCodeHTML = `
     <details class="code-precheck-details" data-inline-code-card="${esc(inlineCardKey)}" data-inline-code-lang="${esc(inlineCodeCard.lang)}" ${isCardOpen ? 'open' : ''} style="margin-top:10px">
      <summary class="code-precheck-summary">
       <span class="code-precheck-title">${ICONS.code}<span>展开代码练习卡 · ${esc(inlineCodeCard.title || '随堂写码')}</span></span>
       <span class="chip accent" style="font-size:11px;margin-left:auto">${esc(runBadge)}</span>
      </summary>
      <div class="code-precheck-body" id="${esc(hostDomId)}" data-inline-code-host="${esc(inlineCardKey)}"></div>
     </details>
    `;
   }
   htmlParts.push(`
    <div class="msg-row ai" data-mid="${esc(primaryMid)}" data-turn-mids="${esc(turnMidsAttr)}">
     <div class="msg-ai-head">
      <span class="msg-ai-mark">${ICONS.tutorMark}</span>
      <span style="font-weight:500;color:var(--ink-2);cursor:pointer" data-edit-tutor-name="1" title="点击可自定义导师称呼">${esc(tutorTitle)}</span>
      ${usageTotal.input ? `<span class="tiny mono">${usageTotal.input} 输入 · ${usageTotal.output} 输出</span>` : ''}
     </div>
     <div class="msg-ai-body prose">
      ${traceHTML}
      <div class="msg-ai-answer" data-answer-mid="${esc(primaryMid)}">${answerHTML}</div>
      ${inlineCodeHTML}
      ${attrHTML}
      ${turnDraftRowHTML}
      ${undoRunHTML ? `<div class="msg-draft-ref-row">${undoRunHTML}</div>` : ''}
     </div>
     <div class="msg-hover-bar">
      <button type="button" class="msg-act-ico" data-msg-act="copy" data-mid="${esc(primaryMid)}" title="复制回答" aria-label="复制回答">${ICONS.copy}</button>
      <button type="button" class="msg-act-ico" data-msg-act="regen" data-mid="${esc(primaryMid)}" title="重新生成" aria-label="重新生成">${ICONS.refresh}</button>
      <button type="button" class="msg-act-ico" data-msg-more="1" data-mid="${esc(primaryMid)}" data-used-bg="${st.context?.used_learning_bg !== false ? '1' : '0'}" title="更多操作" aria-label="更多操作">${ICONS.more}</button>
     </div>
    </div>
   `);
  }

  // 正在流式生成的消息槽（单轮始终只有一个 AI 导师头部 + 一个统一思考与工具收纳框）
  if (st.streaming) {
   const sm = st.streaming;
   const { traceItems, liveAnswer } = this.partitionStreamingTimeline(sm.timeline || []);
   const traceOpen = !liveAnswer;
   htmlParts.push(`
    <div class="msg-row ai" id="stream-row-${slotIdx}">
     <div class="msg-ai-head">
      <canvas class="epicycle-spin"></canvas>
      <span style="font-weight:500;color:var(--ink)">${esc(this.app.tutorName || 'AI 导师')} · 正在回答</span>
      <span class="tiny mono" id="stream-stage-${slotIdx}">${esc(sm.stageText || '')}</span>
     </div>
     <div class="msg-ai-body prose">
      <div id="stream-trace-host-${slotIdx}">${
       traceItems.length
        ? this.renderUnifiedTraceBoxHTML(traceItems, {
           open: traceOpen,
           streaming: !liveAnswer,
           elapsedMs: sm.thinkElapsedMs || (sm.thinkStartTs ? performance.now() - sm.thinkStartTs : 0),
          })
        : ''
      }</div>
      <div class="msg-ai-answer" id="stream-prose-${slotIdx}">${renderMarkdown(liveAnswer || '', {
       sources: sm.sources || [],
       streaming: true,
      })}</div>
      <div id="stream-perm-${slotIdx}"></div>
     </div>
    </div>
   `);
  }

  // 若有记忆策略降级提示或切换提示，显示在对话末尾上方
  if (st.memoryNotice) {
   const mn = st.memoryNotice;
   htmlParts.push(`
    <div class="callout-box ${mn.kind === 'warn' ? 'warning' : ''}" style="margin:4px 0;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
     <div style="font-size:13px">${esc(mn.text)}</div>
     <div style="display:flex;gap:6px">
      ${mn.retryable ? `<button type="button" class="btn sm" data-retry-mem="${esc(sid)}">重试原策略</button>` : ''}
      <button type="button" class="btn sm ghost" data-dismiss-mem="${esc(sid)}">知道了</button>
     </div>
    </div>
   `);
  }

  container.innerHTML = htmlParts.join('');
  if (st.streaming) {
   mountEpicycleSpinner(container.querySelector('.epicycle-spin'));
  }

  const curSessForHydrate = this.getSession(sid);
  hydrateInteractiveBlocks(container, {
   completedPrereqs: Array.isArray(curSessForHydrate?.meta?.completed_prereqs)
    ? curSessForHydrate.meta.completed_prereqs
    : [],
   onQuizSignal: async (kind, concept) => {
    const res = await api.post(`/api/chat/sessions/${sid}/signal`, { kind, concept });
    toast(
     `${kind === 'quiz_correct' ? '回答正确' : '已记录薄弱点'} · 节奏：${res.adapt?.label || '自适应'}`,
     kind === 'quiz_correct' ? '✓' : '△'
    );
   },
   onSaveQuiz: async (quizPayload) => {
    const res = await api.post('/api/learn/questions/from-chat', { ...quizPayload, session_id: sid });
    if (!quizPayload.silent) {
     toast(quizPayload.add_to_wrong ? '已收入题库并记入错题本' : '已收入 对话随堂题库 ', '✓');
    }
    return res;
   },
   onGradeQuiz: async ({ question_id, answer, reasoning = '' }) => {
    if (!question_id) return null;
    const res = await api.post('/api/learn/grade', {
     question_id,
     answer: String(answer || ''),
     reasoning: String(reasoning || ''),
     session_id: sid,
    });
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'chat_quiz' } }));
    return res;
   },
   onLessonParsed: (lesson) => {
    st.lesson = lesson;
    if (this.inspectorOpen && this.focusedSessionId() === sid && this.inspectorTab === 'lesson') {
     this.refreshInspector();
    }
   },
   onOpenNote: (target) => this.app.openNoteByTitle(target),
   onAskCodeHelp: ({ language, code, lastResult, questionContext }) => {
    const diag = lastResult
     ? `\n\n沙箱试运行结果（${lastResult.ok ? '运行通过' : '报错'}）：\n\`\`\`\n${
       lastResult.stderr || lastResult.stdout || '(无输出)'
      }\n\`\`\``
     : '';
    const msg = `我在做上面的题目时写了下面这段 ${language.toUpperCase()} 试运行代码，请帮我看看哪里有问题或可以优化（先引导我排查，不要直接剧透最终标准答案）：\n\`\`\`${language}\n${code}\n\`\`\`${diag}`;
    this.sendMessage(sid, msg);
   },
   onJumpSession: (targetSid) => {
    if (targetSid) this.selectSession(targetSid);
   },
   onAskLogicNode: (nd) => {
    this.sendMessage(sid, `请围绕逻辑节点“${nd.title}”（${nd.summary || ''}）继续深入展开推导与实例检验。`);
   },
   onCollectModel: async ({ title, alt, raw }) => {
    const s = this.getSession(sid);
    const bodyMd = `> [!abstract] 思维模型摘要\n> ${alt || title}\n\n${raw}`;
    const inferredFolder = this._inferSessionSubjectFolder(s);
    const draft = await api.post(`/api/chat/sessions/${sid}/message-draft`, {
     title: `思维模型 · ${title || s?.title || '白板图解'}`,
     body: bodyMd,
     folder: inferredFolder,
     subject: inferredFolder,
    });
    window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'chat_note' } }));
    this._syncLocalDraftRef(sid, draft, {});
    toast('已将这张白板模型收入笔记草稿箱', '✓', 3200);
   },
   onInsertFigureToNote: (fig) => this._openInsertFigureToNoteModal(sid, fig),
  });

  this._bindInlineCodeCards(container, sid);
  this.bindMessageActions(container, sid);
  this._restoreMessageHighlights(container, sid);
  this._bindSelectionPopover(container, sid, slotIdx);
  this._renderQuoteStrip(sid, slotIdx);
  if (!deferScroll) {
   if (inlineSnap) {
    this._restorePaneScrollSnapshot(inlineSnap, sid, { keepLastTraceOpen });
   } else {
    this.scrollToBottomIfPinned(scrollBox, st, slotIdx, false);
   }
  }
 }

 _bindInlineCodeCards(container, sid) {
  if (!container) return;
  container.querySelectorAll('details[data-inline-code-card]').forEach((detailsEl) => {
   const cardKey = detailsEl.dataset.inlineCodeCard;
   const card = cardKey ? this._inlineCodeCards.get(cardKey) : null;
   const host = detailsEl.querySelector('[data-inline-code-host]');
   if (!card || !host) return;

   const mountEditorIfNeeded = () => {
    if (host.dataset.mounted === '1') return;
    host.dataset.mounted = '1';
    const savedDraft = this._codeDrafts.get(cardKey);
    const savedRes = this._inlineCodeResults.get(cardKey) || null;
    mountVSCodeIDE(host, {
     compact: true,
     initialLanguage: card.lang || 'javascript',
     initialCode: typeof savedDraft === 'string' ? savedDraft : card.starterCode || '',
     initialStdin: card.stdin || '',
     initialResult: savedRes,
     showSave: false,
     showAskAi: true,
     askAiLabel: '请 AI 逐行批改',
     onCodeChange: (codeVal) => {
      const nextCode = typeof codeVal === 'string' ? codeVal : codeVal?.code;
      if (typeof nextCode === 'string') {
       this._codeDrafts.set(cardKey, nextCode);
      }
     },
     onRunComplete: (res) => {
      this._inlineCodeResults.set(cardKey, res);
      requestAnimationFrame(() => {
       try {
        host.querySelector('.vsc-term-body')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
       } catch {}
      });
     },
     onAskAi: ({ language, code, lastResult }) => {
      const diag = lastResult
       ? `\n\n运行结果（${lastResult.ok ? '运行通过' : '运行异常'}）：\n\`\`\`\n${
          lastResult.stderr || lastResult.stdout || '(无输出)'
         }\n\`\`\``
       : '';
      const prompt = `请对我刚在消息流代码练习卡里写的这段 ${String(language || card.lang || 'javascript').toUpperCase()} 代码逐行批改，先指出潜在问题与边界情况，并给我改进方向（不要直接整段剧透标准答案）：\n\`\`\`${language || card.lang || 'javascript'}\n${code}\n\`\`\`${diag}`;
      this.sendMessage(sid, prompt);
     },
    });
   };

   detailsEl.addEventListener('toggle', () => {
    if (detailsEl.open) {
     this._inlineCodeOpen.add(cardKey);
     mountEditorIfNeeded();
    } else {
     this._inlineCodeOpen.delete(cardKey);
    }
   });
   if (detailsEl.open) {
    mountEditorIfNeeded();
   }
  });
 }

 _hideSelFloatBar() {
  document.getElementById('kwSelFloatBar')?.remove();
 }

 _renderQuoteStrip(sid, slotIdx = 0) {
  const strip = document.getElementById(`quote-strip-${slotIdx}`);
  if (!strip) return;
  const st = this.slotState(sid);
  const q = st?.quotedSelection?.text ? String(st.quotedSelection.text).trim() : '';
  if (!q) {
   strip.classList.add('hidden');
   strip.innerHTML = '';
   this.syncComposerLayout(slotIdx);
   return;
  }
  strip.classList.remove('hidden');
  strip.innerHTML = `
   <span class="composer-quote-tag">↳ 追问摘录</span>
   <span class="composer-quote-txt" title="${esc(q)}">“${esc(q.slice(0, 96))}${q.length > 96 ? '…' : ''}”</span>
   <button type="button" class="composer-quote-x" data-clear-quote="${slotIdx}" aria-label="取消引用" title="取消引用">×</button>
  `;
  strip.querySelector('[data-clear-quote]')?.addEventListener('click', () => {
   st.quotedSelection = null;
   this._renderQuoteStrip(sid, slotIdx);
  });
  this.syncComposerLayout(slotIdx);
 }

 _applyHighlightSpan(answerEl, hl) {
  if (!answerEl || !hl?.text) return false;
  const needle = String(hl.text).trim();
  if (needle.length < 2) return false;
  const walker = document.createTreeWalker(answerEl, NodeFilter.SHOW_TEXT, {
   acceptNode: (node) => {
    if (!node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
    const p = node.parentElement;
    if (!p || p.closest('.kw-block, .katex, pre, code, button, mark.kw-hl-mark, script, style')) {
     return NodeFilter.FILTER_REJECT;
    }
    return NodeFilter.FILTER_ACCEPT;
   },
  });
  let curNode;
  while ((curNode = walker.nextNode())) {
   const idx = curNode.nodeValue.indexOf(needle);
   if (idx >= 0) {
    try {
     const range = document.createRange();
     range.setStart(curNode, idx);
     range.setEnd(curNode, idx + needle.length);
     const mark = document.createElement('mark');
     mark.className = 'kw-hl-mark';
     mark.dataset.hlId = hl.id || '';
     mark.dataset.hlText = needle;
     mark.title = '点击追问或取消标黄（生成深度笔记时自动重点参考）';
     range.surroundContents(mark);
     return true;
    } catch {
     return false;
    }
   }
  }
  return false;
 }

 _restoreMessageHighlights(container, sid) {
  if (!container) return;
  const st = this.slotState(sid);
  const msgMap = new Map((st?.messages || []).map((m) => [m.id, m]));
  container.querySelectorAll('.msg-ai-answer[data-answer-mid]').forEach((ansEl) => {
   const mid = ansEl.dataset.answerMid;
   const msg = msgMap.get(mid);
   const hls = msg?.meta?.highlights;
   if (Array.isArray(hls) && hls.length) {
    hls.forEach((hl) => this._applyHighlightSpan(ansEl, hl));
   }
  });
 }

 async _persistMessageHighlights(sid, mid, highlights) {
  const st = this.slotState(sid);
  const msg = (st?.messages || []).find((m) => m.id === mid);
  if (msg) {
   msg.meta = { ...(msg.meta || {}), highlights };
  }
  if (!String(mid || '').startsWith('local-') && !String(mid || '').startsWith('temp-') && !isMobileUnconfigured()) {
   await api.patch(`/api/chat/messages/${mid}/highlights`, { highlights }).catch(() => null);
  } else {
   this._persistOfflineSessionsCache();
  }
 }

 _bindSelectionPopover(container, sid, slotIdx) {
  if (!container || container.dataset.selBound === '1') return;
  container.dataset.selBound = '1';

  // 点击已标黄的重点片段：提供「追问这段」或「取消标黄」
  container.addEventListener('click', (ev) => {
   const mk = ev.target.closest('mark.kw-hl-mark');
   if (!mk) return;
   const ansEl = mk.closest('.msg-ai-answer[data-answer-mid]');
   const mid = ansEl?.dataset.answerMid;
   const hlId = mk.dataset.hlId || '';
   const hlTxt = mk.dataset.hlText || mk.textContent || '';
   if (!mid || !hlTxt) return;
   openPopover(
    mk,
    [
     { value: 'ask', icon: ICONS.modeChat, label: '追问这段重点', sub: '带入输入框轻量追问，省上下文' },
     { value: 'remove', icon: ICONS.trash, label: '取消荧光标黄', sub: '移除该条高亮标记' },
    ],
    null,
    async (act) => {
     if (act === 'ask') {
      const st = this.slotState(sid);
      st.quotedSelection = { mid, text: hlTxt.slice(0, 260) };
      this._renderQuoteStrip(sid, slotIdx);
      const inp = document.getElementById(`input-${slotIdx}`);
      inp?.focus();
     } else if (act === 'remove') {
      const st = this.slotState(sid);
      const msg = (st?.messages || []).find((m) => m.id === mid);
      const next = ((msg?.meta?.highlights || []).filter((h) => h.id !== hlId && h.text !== hlTxt));
      await this._persistMessageHighlights(sid, mid, next);
      const parent = mk.parentNode;
      if (parent) {
       parent.replaceChild(document.createTextNode(mk.textContent || ''), mk);
       parent.normalize();
      }
      toast('已取消该处标黄', '✓', 1400);
     }
    },
    { preferTop: true, width: 230 }
   );
  });

  const handleSelectionEnd = () => {
   setTimeout(() => {
    const sel = window.getSelection?.();
    if (!sel || sel.isCollapsed || !sel.rangeCount) {
     this._hideSelFloatBar();
     return;
    }
    const rawTxt = String(sel.toString() || '').replace(/\s+/g, ' ').trim();
    if (rawTxt.length < 2 || rawTxt.length > 360) {
     this._hideSelFloatBar();
     return;
    }
    const range = sel.getRangeAt(0);
    const anc = range.commonAncestorContainer;
    const ancEl = anc.nodeType === 1 ? anc : anc.parentElement;
    if (!ancEl || !container.contains(ancEl)) return;
    if (ancEl.closest('.kw-block, pre, code, button, input, textarea')) {
     this._hideSelFloatBar();
     return;
    }
    const ansEl = ancEl.closest('.msg-ai-answer[data-answer-mid]');
    if (!ansEl) {
     this._hideSelFloatBar();
     return;
    }
    const mid = ansEl.dataset.answerMid;
    const rect = range.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) return;

    this._hideSelFloatBar();
    const bar = document.createElement('div');
    bar.id = 'kwSelFloatBar';
    bar.className = 'kw-sel-bar';
    bar.innerHTML = `
     <button type="button" class="kw-sel-btn is-ask" data-sel-act="ask">追问这句</button>
     <span class="kw-sel-sep" aria-hidden="true"></span>
     <button type="button" class="kw-sel-btn is-hl" data-sel-act="hl">标黄重点</button>
    `;
    document.body.appendChild(bar);
    const bw = bar.offsetWidth || 164;
    const bh = bar.offsetHeight || 34;
    const left = Math.max(10, Math.min((window.innerWidth || 1280) - bw - 10, rect.left + rect.width / 2 - bw / 2));
    const top = Math.max(10, rect.top - bh - 10);
    bar.style.left = `${Math.round(left)}px`;
    bar.style.top = `${Math.round(top)}px`;

    bar.addEventListener('pointerdown', (e) => e.preventDefault());
    bar.querySelector('[data-sel-act="ask"]')?.addEventListener('click', () => {
     const st = this.slotState(sid);
     st.quotedSelection = { mid, text: rawTxt.slice(0, 260) };
     this._renderQuoteStrip(sid, slotIdx);
     this._hideSelFloatBar();
     try { window.getSelection()?.removeAllRanges(); } catch {}
     const inp = document.getElementById(`input-${slotIdx}`);
     inp?.focus();
    });
    bar.querySelector('[data-sel-act="hl"]')?.addEventListener('click', async () => {
     const st = this.slotState(sid);
     const msg = (st?.messages || []).find((m) => m.id === mid);
     const prev = Array.isArray(msg?.meta?.highlights) ? [...msg.meta.highlights] : [];
     const hlObj = { id: `hl_${Date.now().toString(36)}`, text: rawTxt.slice(0, 260), color: 'amber' };
     if (!prev.some((x) => x.text === hlObj.text)) {
      prev.push(hlObj);
      await this._persistMessageHighlights(sid, mid, prev);
      this._applyHighlightSpan(ansEl, hlObj);
      toast('已标黄重点（整理深度笔记时会自动纳入）', '✓', 1800);
     }
     this._hideSelFloatBar();
     try { window.getSelection()?.removeAllRanges(); } catch {}
    });
   }, 20);
  };

  container.addEventListener('mouseup', handleSelectionEnd);
  container.addEventListener('touchend', handleSelectionEnd);
  if (!window.__kwSelDismissBound) {
   window.__kwSelDismissBound = true;
   document.addEventListener('pointerdown', (e) => {
    const bar = document.getElementById('kwSelFloatBar');
    if (bar && !bar.contains(e.target)) bar.remove();
   });
  }
 }

 _buildTraceTitle(traceItems = [], { streaming = false, elapsedMs = 0 } = {}) {
  const toolSteps = traceItems.filter((x) => x.kind === 'tool');
  const secStr = elapsedMs > 0 ? (elapsedMs / 1000).toFixed(1) : '';
  const stepCount = traceItems.length;
  if (streaming) {
   const runningTool = [...toolSteps].reverse().find((t) => t.running);
   return runningTool
    ? `调用 ${runningTool.name} · ${secStr || '0.0'} 秒`
    : `思考中 · ${secStr || '0.0'} 秒`;
  }
  return secStr ? `思考 ${secStr} 秒 · ${stepCount} 步` : `思考过程 · ${stepCount} 步`;
 }

 _renderSingleTraceStepHTML(it) {
  if (it.kind === 'think') {
   const inner = renderMarkdown(it.text || '', { _insideThink: true });
   return `<div class="think-trace-step" data-trace-kind="think">${inner || '<span class="tiny">思考中…</span>'}</div>`;
  }
  const subMatch = String(it.result || '').match(/\[子会话 #([a-z0-9_-]+)/i);
  const argBrief =
   it.args && Object.keys(it.args).length ? esc(JSON.stringify(it.args)).slice(0, 84) : '';
  return `<div class="think-trace-step" data-trace-kind="tool">
   <div class="trace-tool-pill">
    <div class="trace-tool-head">
     ${renderStatusMark(it.running ? 'running' : 'done', it.running ? '执行中' : '已完成')}
     <span>${it.running ? '调用工具' : '工具执行'}</span>
     <span class="trace-tool-name">${esc(it.name || 'tool')}</span>
     ${argBrief ? `<span class="tiny mono" style="opacity:.8">${argBrief}</span>` : ''}
     ${
      subMatch
       ? `<button type="button" class="btn sm ghost" data-open-sub="${esc(subMatch[1])}" style="margin-left:auto">${ICONS.split}<span>并排查看子会话</span></button>`
       : ''
     }
    </div>
    ${it.result ? `<div class="trace-tool-res">${esc(it.result)}</div>` : ''}
   </div>
  </div>`;
 }

 renderUnifiedTraceBoxHTML(traceItems = [], { open = false, streaming = false, elapsedMs = 0 } = {}) {
  if (!traceItems.length) return '';
  const title = this._buildTraceTitle(traceItems, { streaming, elapsedMs });
  const stepsHTML = traceItems.map((it) => this._renderSingleTraceStepHTML(it)).join('');

  return `<details class="think-trace-box kw-thought-line ${streaming ? 'is-streaming' : 'is-settled'}" ${open ? 'open' : ''}>
   <summary>
    ${streaming ? '<span class="kw-thought-dot" aria-hidden="true"></span>' : '<span class="kw-thought-done-dot" aria-hidden="true"></span>'}
    <span class="kw-thought-lbl kw-num">${esc(title)}</span>
    <span class="think-chev">${ICONS.chevDown}</span>
   </summary>
   <div class="think-trace-collapse"><div class="think-trace-body">${stepsHTML}</div></div>
  </details>`;
 }

 partitionStreamingTimeline(timeline = []) {
  const traceItems = [];
  const liveAnswerParts = [];
  for (let idx = 0; idx < timeline.length; idx++) {
   const it = timeline[idx];
   const hasLaterTool = timeline.slice(idx + 1).some((x) => x.kind === 'tool');
   if (it.kind === 'text') {
    const { thoughts, cleanText } = extractThinkingSegments(it.raw || '');
    for (const th of thoughts) {
     traceItems.push({ kind: 'think', text: th.text, closed: th.closed });
    }
    if (cleanText) {
     const isSubstantive =
      cleanText.length >= 140 ||
      /```(?:stepboard|whiteboard|plot|quiz|mermaid|svg|code|[a-z]*)/i.test(cleanText) ||
      /^#{1,4}\s/m.test(cleanText) ||
      /^\|.+\|/m.test(cleanText) ||
      /\$\$[\s\S]+\$\$/.test(cleanText);
     if (hasLaterTool && !isSubstantive) {
      traceItems.push({ kind: 'think', text: cleanText, closed: true });
     } else {
      if (liveAnswerParts.length && liveAnswerParts.some((prev) => this._isOverlappingAnswer(prev, cleanText))) {
       while (liveAnswerParts.length) {
        const oldDraft = liveAnswerParts.shift();
        if (oldDraft) traceItems.push({ kind: 'think', text: oldDraft, closed: true });
       }
      }
      liveAnswerParts.push(cleanText);
     }
    }
   } else if (it.kind === 'tool') {
    traceItems.push({
     kind: 'tool',
     name: it.name,
     args: it.args,
     result: it.result,
     running: it.result === null,
    });
   }
  }
  return {
   traceItems,
   liveAnswer: liveAnswerParts.filter(Boolean).join('\n\n').trim(),
  };
 }

 scrollToBottomIfPinned(scrollBox, st, slotIdx, force = false) {
  if (!scrollBox) return;
  const pill = document.getElementById(`scrollBottomBtn-${slotIdx}`);
  if (!force && st.userScrolledUp) {
   pill?.classList.remove('hidden');
   return;
  }
  st.userScrolledUp = false;
  st._progScrollUntil = performance.now() + 90;
  scrollBox.scrollTop = scrollBox.scrollHeight;
  pill?.classList.add('hidden');
 }

 bindMessageActions(container, sid) {
  container.querySelector('[data-dismiss-mem]')?.addEventListener('click', () => {
   this.slotState(sid).memoryNotice = null;
   this.mountPaneMessages(sid, sid === this.splitSid ? 1 : 0);
  });
  container.querySelector('[data-retry-mem]')?.addEventListener('click', async () => {
   const st = this.slotState(sid);
   const lastUser = [...st.messages].reverse().find((m) => m.role === 'user');
   st.memoryNotice = null;
   if (lastUser) {
    await this.streamTurn(sid, `/api/chat/sessions/${sid}/regenerate`, {});
   }
  });

  container.querySelectorAll('[data-cite]').forEach((citeEl) => {
   citeEl.onclick = (e) => {
    e.preventDefault();
    e.stopPropagation();
    const rowEl = citeEl.closest('[data-mid]');
    this.focusedSlot = this.slotOf(sid);
    this._highlightCiteNum = Number(citeEl.dataset.cite || 0) || null;
    this._highlightCiteMid = rowEl?.dataset?.mid || null;
    this.inspectorOpen = true;
    this.inspectorDesktopCollapsed = false;
    this.inspectorMobileCollapsed = false;
    this._inspUserExpanded = true;
    this.inspectorTab = 'sources';
    this.render();
   };
  });

  // [data-open-sub] 由 bindWorkspaceEvents() 统一在 .chat-workspace 上委托监听，流式更新与静态内容均稳定响应

  container.querySelectorAll('[data-edit-tutor-name]').forEach((el) => {
   el.onclick = () => {
    openModal({
     title: '自定义 AI 导师称呼',
     width: 420,
     bodyHTML: `
      <div style="display:grid;gap:10px">
       <div class="tiny">你可以把助手称呼改为 AI 导师 或你喜欢的任意名字，切换不同模型时都会统一显示该称呼。</div>
       <input class="input" id="customTutorNameInp" value="${esc(this.app.tutorName || 'AI 导师')}" placeholder="例如：AI 导师">
      </div>
     `,
     footHTML: `<button type="button" class="btn primary" id="saveTutorNameBtn">保存称呼</button>`,
     onMount: (mRoot, close) => {
      const inp = mRoot.querySelector('#customTutorNameInp');
      inp.focus();
      inp.select();
      mRoot.querySelector('#saveTutorNameBtn').onclick = async () => {
       const nextName = inp.value.trim() || 'AI 导师';
       const updated = await api.put('/api/system/preferences', { profile: { tutor_name: nextName } });
       this.app.applyUserPreferences(updated);
       close();
       toast(`导师称呼已更新为：${nextName}`, '✓');
       this.render();
      };
     },
    });
   };
  });

  container.querySelectorAll('[data-zoom-img]').forEach((imgEl) => {
   imgEl.onclick = () => {
    openModal({
     title: '查看上传图片',
     width: 780,
     bodyHTML: `<div style="text-align:center"><img src="${esc(imgEl.dataset.zoomImg)}" alt="图片预览" style="max-width:100%;max-height:72vh;border-radius:12px"></div>`,
     footHTML: `<button type="button" class="btn primary" id="closeZoomImg">关闭</button>`,
     onMount: (mRoot, close) => { mRoot.querySelector('#closeZoomImg').onclick = close; },
    });
   };
  });

  container.querySelectorAll('[data-prev-att]').forEach((btn) => {
   btn.onclick = () => {
    const [mid, aIdxRaw] = (btn.dataset.prevAtt || '').split(':');
    const aIdx = Number(btn.dataset.attIdx ?? aIdxRaw ?? 0);
    const msgs = this.slotState(sid).messages || [];
    let msg = msgs.find((x) => x.id === mid);
    if (!msg) {
     const rowMid = btn.closest('.msg-row')?.dataset?.mid;
     if (rowMid) msg = msgs.find((x) => x.id === rowMid);
    }
    let att = msg?.meta?.attachments?.[aIdx];
    if (!att) {
     const host = btn.closest('.msg-file-card');
     const fallbackTxt = host?.dataset?.copyText || '';
     const fallbackName = host?.querySelector('.msg-file-name')?.textContent?.trim() || '上传文件';
     if (fallbackTxt) att = { filename: fallbackName, text: fallbackTxt };
    }
    if (!att) {
     toast('暂未读取到附件正文，请刷新会话后重试', '△');
     return;
    }
    const rawText = String(att.text || '');
    const isMd = /\.(?:md|markdown|txt)$/i.test(att.filename || '') || /^#{1,3}\s/m.test(rawText);
    const mdBodyOnly = rawText.replace(/^---\r?\n[\s\S]*?\r?\n---\s*(?:\r?\n)?/, '');
    let showingSource = !isMd;
    openModal({
     title: `文件内容 · ${att.filename || '上传文件'}`,
     width: 780,
     bodyHTML: `<div id="attPrevRender" class="card prose" style="max-height:62vh;overflow:auto;${showingSource ? 'display:none' : ''}">${isMd ? renderMarkdown(mdBodyOnly) : ''}</div><pre id="attPrevSource" class="mono" style="margin:0;padding:12px;border-radius:12px;background:var(--bg-subtle);max-height:62vh;overflow:auto;white-space:pre-wrap;font-size:12.5px;line-height:1.65;${showingSource ? '' : 'display:none'}">${esc(rawText)}</pre>`,
     footHTML: `
      ${isMd ? `<button type="button" class="btn ghost" id="toggleAttPrevMode">查看源码</button>` : ''}
      <button type="button" class="btn copy-file-btn" data-copy-text="${esc(att.text || '')}">复制全文</button>
      <button type="button" class="btn primary" id="closeAttPrev">关闭</button>
     `,
     onMount: (mRoot, close) => {
      const renderBox = mRoot.querySelector('#attPrevRender');
      const srcBox = mRoot.querySelector('#attPrevSource');
      const toggleBtn = mRoot.querySelector('#toggleAttPrevMode');
      if (toggleBtn && renderBox && srcBox) {
       toggleBtn.onclick = () => {
        showingSource = !showingSource;
        renderBox.style.display = showingSource ? 'none' : '';
        srcBox.style.display = showingSource ? '' : 'none';
        toggleBtn.textContent = showingSource ? '排版预览' : '查看源码';
       };
      }
      mRoot.querySelector('#closeAttPrev').onclick = close;
     },
    });
   };
  });

  container.querySelectorAll('[data-forget-rule]').forEach((btn) => {
   btn.onclick = async () => {
    const key = btn.dataset.forgetRule;
    let baseRules = loadLocalLearnRules();
    if (!isMobileUnconfigured()) {
     try {
      const prof = await api.get('/api/learn/profile');
      if (Array.isArray(prof?.prefs?.rules)) baseRules = prof.prefs.rules;
     } catch {}
    }
    const rules = baseRules.map((r) =>
     r.id === key || r.text === key ? { ...r, enabled: false } : r
    );
    saveLocalLearnRules(rules);
    if (!isMobileUnconfigured()) {
     const active = rules.filter((r) => r.enabled !== false && String(r.text || '').trim());
     const mergedNote = active.map((r, i) => `${i + 1}. [${r.category || '习惯'}] ${r.text}`).join('；');
     await api.put('/api/learn/profile', { prefs: { rules, custom_note: mergedNote } }).catch(() => {});
    }
    const stCur = this.slotState(sid);
    if (Array.isArray(stCur.context?.applied_habits)) {
     stCur.context.applied_habits = stCur.context.applied_habits.filter((r) => r.id !== key && r.text !== key);
    }
    btn.closest('.kw-mem-attr-row')?.remove();
    toast('已停用该条讲解规则（可在设置中随时恢复或回滚快照）', '✓');
   };
  });

  container.querySelectorAll('[data-forget-mem]').forEach((btn) => {
   btn.onclick = async () => {
    const memId = btn.dataset.forgetMem;
    const memStrat = btn.dataset.forgetMemStrat || '';
    try {
     if (memStrat) {
      await api.del(`/api/memory/${encodeURIComponent(memStrat)}/items/${encodeURIComponent(memId)}`);
     } else {
      await api.del(`/api/memory/items/${encodeURIComponent(memId)}`);
     }
     btn.closest('.kw-mem-attr-row')?.remove();
     toast('已将该条记忆移出后续参考', '✓');
    } catch {
     try {
      await api.del(`/api/memory/items/${encodeURIComponent(memId)}`);
      btn.closest('.kw-mem-attr-row')?.remove();
      toast('已将该条记忆移出后续参考', '✓');
     } catch {
      toast('移除记忆失败，请稍后重试', '✕');
     }
    }
   };
  });

  const runMessageAction = async (act, mid, btn) => {
    const st = this.slotState(sid);
    const msg = st.messages.find((x) => x.id === mid);
    if (!msg) return;
    if (act === 'copy') {
     const cleanTxt = msg.role === 'assistant' ? (this._cleanAnswers.get(mid) ?? extractThinkingSegments(msg.content || '').cleanText) : (msg.content || '');
     navigator.clipboard?.writeText(cleanTxt || msg.content || '');
     if (btn && btn.classList.contains('msg-act-ico')) {
      const origHtml = btn.innerHTML;
      btn.classList.add('is-copied');
      btn.innerHTML = ICONS.check;
      setTimeout(() => {
       if (btn.isConnected) {
        btn.classList.remove('is-copied');
        btn.innerHTML = origHtml;
       }
      }, 1400);
     }
     toast('已复制', '✓', 1400);
    } else if (act === 'regen') {
     await this.streamTurn(sid, `/api/chat/sessions/${sid}/regenerate`, {});
    } else if (act === 'fork') {
     await this.forkSession(sid, mid, btn);
    } else if (act === 'retell') {
     const cleanOrig = this._cleanAnswers.get(mid) ?? extractThinkingSegments(msg.content || '').cleanText;
     const origPlain = String(cleanOrig || '')
      .replace(/```(?:stepboard|whiteboard)[\s\S]*?```/gi, '[含白板图解]')
      .trim()
      .slice(0, 1200);
     openModal({
      title: '用自己的话复述检验（AI 画图对比纠偏）',
      width: 600,
      bodyHTML: `
       <div style="display:grid;gap:12px">
        <div class="tiny" style="line-height:1.65;color:var(--ink-2)">
         原回答已为你自动遮住——凭自己的记忆把核心规律、因果过程或关键边界讲一遍。提交后，AI 会把<strong>你讲的模型</strong>画出来（讲错处标红、漏掉处画虚线空框），再按同一布局画出<strong>修正后的完整模型</strong>。
        </div>
        <textarea class="textarea" id="kwRetellArea" rows="6" placeholder="试着用自己的大白话讲一遍：这里有哪几样东西、它们怎么连、背后是哪条规律？"></textarea>
        <details style="font-size:12.5px;color:var(--ink-3)">
         <summary style="cursor:pointer;user-select:none">实在卡壳？偷看一眼原回答摘要</summary>
         <div style="margin-top:8px;padding:10px 12px;border-radius:8px;background:var(--bg-subtle);border:1px solid var(--line);color:var(--ink-2);white-space:pre-wrap;max-height:180px;overflow:auto;line-height:1.6">${esc(origPlain)}</div>
        </details>
       </div>
      `,
      footHTML: `
       <button type="button" class="btn ghost sm" id="btnRetellVoice" title="口述复述">语音口述</button>
       <button type="button" class="btn primary" id="btnRetellSubmit">提交复述，画对比模型 →</button>
      `,
      onMount: (mRoot, close) => {
       const area = mRoot.querySelector('#kwRetellArea');
       const vBtn = mRoot.querySelector('#btnRetellVoice');
       setTimeout(() => area?.focus(), 40);
       vBtn?.addEventListener('click', () => {
        toggleLiveVoiceDictation({
         buttonEl: vBtn,
         targetInputEl: area,
         hotwords: this.getSession(sid)?.title || '',
        });
       });
       mRoot.querySelector('#btnRetellSubmit').onclick = async () => {
        const retellTxt = (area?.value || '').trim();
        if (!retellTxt) {
         toast('先用自己的话写几句复述吧', '△');
         return;
        }
        close();
        const hadVisual = (st.pinnedSkills || []).includes('visual');
        if (!hadVisual) {
         st.pinnedSkills = ['visual', ...(st.pinnedSkills || [])];
         this.syncSkillToolbarUI(sid, this.slotOf(sid));
        }
        const promptText =
         `复述检验：以下是我凭记忆用自己的话对刚才内容的复述，请严格按复述可视化纠偏规则点评，先用 1–2 句指出对错，再画两张同布局对比白板（第一张“你讲的模型”红标偏差与虚线空框遗漏，第二张“修正后的完整模型”亮黄点出改动）：\n\n${retellTxt}`;
        try {
         await this.sendMessage(sid, promptText);
        } finally {
         if (!hadVisual) {
          const liveSt = this.slotState(sid);
          liveSt.pinnedSkills = (liveSt.pinnedSkills || []).filter((x) => x !== 'visual');
          liveSt.activeSkills = (liveSt.activeSkills || []).filter((x) => (x?.id || x?.name) !== 'visual');
          this.syncSkillToolbarUI(sid, this.slotOf(sid));
         }
        }
       };
      },
     });
    } else if (act === 'quick-thought') {
     const s = this.getSession(sid);
     const cleanBody = this._cleanAnswers.get(mid) ?? extractThinkingSegments(msg.content || '').cleanText;
     const snippet = this._buildCleanQuoteSnippet(cleanBody || msg.content || '', 110);
     const inferredFolder = this._inferSessionSubjectFolder(s);
     const defaultTag = String(s?.topic || s?.title || '')
      .replace(/^(?:学习|对话|精读|提问|想法|顿悟)[：:\s·-]*/g, '')
      .replace(/(?:求助|讲解|问题|如何|怎么办|是什么|怎么学|分析|详解)$/g, '')
      .trim()
      .slice(0, 18);
     const THOUGHT_KINDS = [
      { id: 'insight', label: '顿悟灵感', callout: 'tip' },
      { id: 'question', label: '疑问待查', callout: 'question' },
      { id: 'pitfall', label: '易错提醒', callout: 'warning' },
      { id: 'critique', label: '反驳补充', callout: 'note' },
     ];
     let pickedKind = THOUGHT_KINDS[0];
     openModal({
      title: '记一句想法',
      width: 480,
      bodyHTML: `
       <div style="display:grid;gap:10px">
        <div class="seg" id="kwThoughtKindSeg" role="group" aria-label="想法类型">
         ${THOUGHT_KINDS.map((k, idx) => `<button type="button" data-tkind="${esc(k.id)}" class="${idx === 0 ? 'on' : ''}">${esc(k.label)}</button>`).join('')}
        </div>
        <textarea class="textarea" id="kwQuickThoughtInp" rows="4" placeholder="${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '随手记下此刻的顿悟、反例、疑问或吐槽…' : '随手记下此刻的顿悟、反例、疑问或吐槽…（Ctrl+Enter 快速记下）'}"></textarea>
        <div style="display:flex;align-items:center;gap:8px">
         <span class="tiny" style="flex:none;min-width:68px">归属目录</span>
         <input class="input" id="kwQuickThoughtFolder" value="${esc(inferredFolder)}" placeholder="留空自动按会话学科归类（如 英语、政治、操作系统）" style="flex:1;height:30px;font-size:12.5px">
        </div>
        <div style="display:flex;align-items:center;gap:8px">
         <span class="tiny" style="flex:none;min-width:68px">关联 #标签</span>
         <input class="input" id="kwQuickThoughtTag" value="${esc(defaultTag)}" placeholder="可选：如 虚拟内存 或 矛盾转化" style="flex:1;height:30px;font-size:12.5px">
        </div>
       </div>
      `,
      footHTML: `
       <button type="button" class="btn ghost" id="btnThoughtCancel">取消</button>
       <button type="button" class="btn primary" id="btnThoughtSave">存入草稿箱</button>
      `,
      onMount: (mRoot, close) => {
       const inp = mRoot.querySelector('#kwQuickThoughtInp');
       const folderInp = mRoot.querySelector('#kwQuickThoughtFolder');
       const tagInp = mRoot.querySelector('#kwQuickThoughtTag');
       const saveBtn = mRoot.querySelector('#btnThoughtSave');
       setTimeout(() => inp?.focus(), 40);
       mRoot.querySelector('#kwThoughtKindSeg')?.addEventListener('click', (ev) => {
        const b = ev.target.closest('[data-tkind]');
        if (!b) return;
        const found = THOUGHT_KINDS.find((x) => x.id === b.dataset.tkind);
        if (!found) return;
        pickedKind = found;
        mRoot.querySelectorAll('#kwThoughtKindSeg button').forEach((x) => x.classList.toggle('on', x === b));
       });
       mRoot.querySelector('#btnThoughtCancel').onclick = close;
       const doSave = async () => {
        const thoughtTxt = String(inp?.value || '').trim();
        if (!thoughtTxt) {
         toast('先写下你的想法吧', '△');
         inp?.focus();
         return;
        }
        const folderClean = String(folderInp?.value || '').trim().replace(/^\/+|\/+$/g, '');
        const tagClean = String(tagInp?.value || '')
         .trim()
         .replace(/^#+/, '')
         .replace(/^(?:想法|顿悟|疑问|易错)\s*[·：:\-]\s*/, '')
         .trim();
        saveBtn.disabled = true;
        try {
         const quotedThought = thoughtTxt.split(/\r?\n/).map((ln) => `> ${ln}`).join('\n');
         const bodyMd = [
          `> [!${pickedKind.callout}] ${pickedKind.label}`,
          quotedThought,
          tagClean ? `\n#${tagClean}` : '',
          snippet ? `\n> [!quote]- 关联回答摘录\n> ${snippet}` : '',
         ]
          .filter(Boolean)
          .join('\n');
         const draft = await api.post(`/api/chat/sessions/${sid}/message-draft`, {
          message_id: mid,
          title: `想法 · ${tagClean || s?.title || '学习灵感'}`,
          body: bodyMd,
          folder: folderClean,
          subject: folderClean,
          is_idea: true,
         });
         this._syncLocalDraftRef(sid, draft, { messageId: mid });
         window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
         window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'chat_note' } }));
         close();
         this.render();
         toast('已记下你的想法并存入草稿箱', '✓', 3200);
        } catch (e) {
         saveBtn.disabled = false;
         toast(e?.message || '保存想法失败', '✕');
        }
       };
       saveBtn.onclick = doSave;
       inp?.addEventListener('keydown', (ev) => {
        if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
         ev.preventDefault();
         doSave();
        }
       });
      },
     });
    } else if (act === 'save-note') {
     const s = this.getSession(sid);
     const cleanBody = this._cleanAnswers.get(mid) ?? extractThinkingSegments(msg.content || '').cleanText;
     const inferredFolder = this._inferSessionSubjectFolder(s);
     try {
      const draft = await api.post(`/api/chat/sessions/${sid}/message-draft`, {
       message_id: mid,
       title: `${s?.title || '对话摘录'}`,
       body: cleanBody || msg.content || '',
       folder: inferredFolder,
       subject: inferredFolder,
      });
      this._syncLocalDraftRef(sid, draft, { messageId: mid });
      window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
      this.render();
      toast('已放进草稿箱，点消息旁或顶部的 草稿箱索引 就能随时查看和保存', '□', 3800);
     } catch (e) {
      toast(e.message || '存入草稿箱失败', '✕');
     }
    } else if (act === 'edit') {
     openModal({
      title: '编辑消息并重新推演后续分支',
      width: 600,
      bodyHTML: `<textarea class="textarea" id="editMsgArea" rows="5">${esc(msg.content)}</textarea>`,
      footHTML: `<button type="button" class="btn primary" id="confirmEditMsg">重新发送 →</button>`,
      onMount: (root, close) => {
       root.querySelector('#confirmEditMsg').onclick = async () => {
        const newTxt = root.querySelector('#editMsgArea').value.trim();
        close();
        if (newTxt) {
         await this.streamTurn(sid, `/api/chat/sessions/${sid}/edit`, { message_id: mid, content: newTxt });
        }
       };
      },
     });
    }
  };

  container.querySelectorAll('[data-msg-act]').forEach((btn) => {
   btn.onclick = () => runMessageAction(btn.dataset.msgAct, btn.dataset.mid, btn);
  });

  container.querySelectorAll('[data-msg-more]').forEach((btn) => {
   btn.onclick = () => {
    const mid = btn.dataset.mid;
    const usedBg = btn.dataset.usedBg === '1';
    const items = [
     { value: 'save-note', icon: ICONS.archive, label: '存为笔记草稿' },
     { value: 'quick-thought', icon: ICONS.sparkles, label: '记一句想法' },
     { value: 'retell', icon: ICONS.oralRecall, label: '复述检验' },
     { value: 'fork', icon: ICONS.branch, label: '从此分叉探讨' },
    ];
    if (usedBg) {
     items.push({ value: 'open-bg-mem', icon: ICONS.memory, label: '查看参考记忆' });
    }
    openPopover(
     btn,
     items,
     null,
     async (act) => {
      if (act === 'open-bg-mem') {
       if (typeof this.app?.openStudioOverlay === 'function' && (window.innerWidth || 1280) > 860) {
        this.app.openStudioOverlay('custom_profile');
       } else {
        this.app.switchView('studio', 'custom_profile');
       }
       return;
      }
      await runMessageAction(act, mid, btn);
     },
     { width: 184, compact: true }
    );
   };
  });
 }

 /* ==================== 发送、附件上传与 SSE 流式处理 ==================== */
 async _parseSingleFileLocally(file) {
  const name = String(file?.name || 'attachment');
  const mime = String(file?.type || '').toLowerCase();
  const isImage = mime.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp|heic|heif)$/i.test(name);
  if (isImage) {
   const rawDataUrl = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('读取图片失败'));
    reader.readAsDataURL(file);
   });
   let finalUrl = rawDataUrl;
   try {
    const img = await new Promise((resolve, reject) => {
     const el = new Image();
     el.onload = () => resolve(el);
     el.onerror = () => reject(new Error('decode'));
     el.src = rawDataUrl;
    });
    const maxSide = 1600;
    const nw = img.naturalWidth || img.width || 0;
    const nh = img.naturalHeight || img.height || 0;
    if (nw > 0 && nh > 0 && (Math.max(nw, nh) > maxSide || rawDataUrl.length > 900_000)) {
     const scale = Math.min(1, maxSide / Math.max(nw, nh));
     const cv = document.createElement('canvas');
     cv.width = Math.max(1, Math.round(nw * scale));
     cv.height = Math.max(1, Math.round(nh * scale));
     const ctx = cv.getContext('2d');
     if (ctx) {
      ctx.drawImage(img, 0, 0, cv.width, cv.height);
      finalUrl = cv.toDataURL('image/jpeg', 0.86);
     }
    }
   } catch {}
   return {
    id: `local-img-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    kind: 'image',
    filename: name || 'photo.jpg',
    mime: finalUrl.startsWith('data:image/png') ? 'image/png' : 'image/jpeg',
    data_url: finalUrl,
    chars: 1100,
   };
  }
  const isTextLike =
   mime.startsWith('text/') ||
   /\.(txt|md|markdown|json|csv|xml|html?|css|js|mjs|ts|tsx|py|c|cpp|cc|h|hpp|java|rs|go|sql|yaml|yml|tex|log)$/i.test(name);
  if (isTextLike && file.size <= 1_500_000) {
   const rawTxt = await file.text();
   const clipped = String(rawTxt || '').slice(0, 24000);
   return {
    id: `local-txt-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    kind: 'text',
    filename: name,
    text: clipped,
    chars: clipped.length,
   };
  }
  throw new Error('离线模式下支持拍照/图片与常见文本源码文件，PDF/Word 请连接电脑后解析');
 }

 async uploadFilesForSlot(sid, slotIdx, fileList) {
  const files = Array.from(fileList || []).filter(Boolean);
  if (!files.length) return;
  const st = this.slotState(sid);
  if (!st.pendingUploads) st.pendingUploads = [];
  const lang = getUiLang();
  const isEn = lang === 'en';

  const runLocalFallback = async () => {
   let added = 0;
   const errs = [];
   for (const f of files) {
    try {
     const item = await this._parseSingleFileLocally(f);
     st.pendingUploads.push(item);
     added += 1;
    } catch (err) {
     errs.push(err?.message || f.name || 'unsupported');
    }
   }
   this.renderPendingUploads(sid, slotIdx);
   if (errs.length && added > 0) {
    toast(isEn ? `Added ${added}, some failed: ${errs[0]}` : `已添加 ${added} 个，部分未成功：${errs[0]}`, '△', 3400);
   } else if (errs.length) {
    toast(errs[0], '△', 3400);
   } else if (added > 0) {
    toast(isEn ? `Added ${added} attachment(s)` : `已添加 ${added} 个附件`, '✓');
   }
  };

  if (isMobileUnconfigured()) {
   toast(isEn ? `Preparing ${files.length} file(s)…` : `正在读取 ${files.length} 个文件…`, '◎');
   await runLocalFallback();
   return;
  }

  const fd = new FormData();
  files.forEach((f) => fd.append('files', f));
  toast(`正在解析 ${files.length} 个文件…`, '◎');
  try {
   const base = (await import('./api.js?v=84')).getApiBase();
   const res = await fetch(`${base || ''}/api/chat/upload-attachment`, {
    method: 'POST',
    body: fd,
   });
   const data = await res.json().catch(() => ({}));
   if (!res.ok) throw new Error(formatApiError(data, lang) || (isEn ? `Upload failed (${res.status})` : `上传失败 (${res.status})`));
   for (const it of data.items || []) {
    st.pendingUploads.push(it);
   }
   if (data.errors?.length) {
    const firstErr = formatApiError(data.errors[0], lang) || data.errors[0]?.error || '';
    toast(isEn ? `Some files failed: ${firstErr}` : `部分文件未成功：${firstErr}`, '△', 3600);
   } else {
    toast(isEn ? `Added ${data.items?.length || 0} attachment(s)` : `已添加 ${data.items?.length || 0} 个附件`, '✓');
   }
   this.renderPendingUploads(sid, slotIdx);
  } catch (e) {
   // 若手机未连上电脑端后端，降级到本地图片压缩与文本解析，确保拍照识图始终可用
   if (isNativeMobileShell() || /Failed to fetch|NetworkError|Load failed/i.test(String(e?.message || ''))) {
    await runLocalFallback();
    return;
   }
   toast(e?.message || (isEn ? 'Upload parsing failed' : '上传解析失败'), '✕');
  }
 }

 renderPendingUploads(sid, slotIdx) {
  const strip = document.getElementById(`att-strip-${slotIdx}`);
  this.updateComposerContextRing(sid, slotIdx);
  if (!strip) return;
  const st = this.slotState(sid);
  const list = st.pendingUploads || [];
  if (!list.length) {
   strip.innerHTML = '';
   this.syncComposerLayout(slotIdx);
   return;
  }
  strip.innerHTML = list
   .map((it, idx) =>
    it.kind === 'image'
     ? `<div class="att-thumb-item" title="${esc(it.filename)}">
        <img src="${esc(it.data_url)}" alt="${esc(it.filename)}">
        <button type="button" class="att-remove-btn" data-rm-att="${idx}" aria-label="移除附件">×</button>
       </div>`
     : `<div class="att-file-item" title="${esc(it.filename)}">
        <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:500">${esc(it.filename)}</span>
        <span class="tiny">${it.chars || 0}字</span>
        <button type="button" class="att-remove-btn" data-rm-att="${idx}" aria-label="移除附件">×</button>
       </div>`
   )
   .join('');
  strip.querySelectorAll('[data-rm-att]').forEach((btn) => {
   btn.onclick = () => {
    list.splice(Number(btn.dataset.rmAtt), 1);
    this.renderPendingUploads(sid, slotIdx);
   };
  });
  this.syncComposerLayout(slotIdx);
 }

 collectDialogTextWithAttachments(sid) {
  const st = this.slotState(sid);
  return (st.messages || [])
   .filter((m) => m.role === 'user' || m.role === 'assistant')
   .map((m) => {
    const roleLbl = m.role === 'user' ? '我' : '导师';
    let blk = `${roleLbl}：${m.content || ''}`;
    const atts = Array.isArray(m.meta?.attachments) ? m.meta.attachments : [];
    for (const a of atts) {
     if (a?.text) {
      blk += `\n\n[上传附件：${a.filename || '附件'}]\n${String(a.text).slice(0, 5000)}\n[/附件]`;
     }
    }
    return blk;
   })
   .join('\n\n');
 }

 async startPrereqBoostSession({ missing = '前置基础', currentTopic = '', reason = '', prompt = '', returnSid = '' } = {}) {
  const cleanMissing = String(missing || '前置基础').trim().slice(0, 26);
  const cleanTopic = String(currentTopic || '').trim().slice(0, 26);
  const prereqRule =
   `前置知识巩固模式：学习者在学习 ${cleanTopic || '主线概念'} 时发现前置概念 ${cleanMissing} 还不够稳（原因：${reason || '需要夯实基础'}）。\n` +
   '要求：1) 聚焦 ' +
   cleanMissing +
   ' 本身，控制在 3–5 轮短节奏讲透直觉与核心机制；2) 每步只讲 1 个小点并用 1 个具体小例子或 1 道小题检验；3) 确认掌握后，主动提示学习者点顶部 巩固好了，回到主线 按钮返回原会话。';
  let newSess = null;
  if (!isMobileUnconfigured()) {
   try {
    const created = await api.post('/api/chat/sessions', {
     mode: 'tutor',
     title: `补前置 · ${cleanMissing}`,
     topic: cleanMissing,
     settings: { custom_instructions: prereqRule, prereq_mode: true },
    });
    if (created?.id) {
     const nextMeta = {
      ...(created.meta || {}),
      prereq_mode: true,
      prereq_missing: cleanMissing,
      return_session_id: returnSid || '',
      return_topic: cleanTopic || '',
      parent_session_id: returnSid || '',
     };
     const updated = await api
      .put(`/api/chat/sessions/${created.id}`, {
       settings: { ...(created.settings || {}), custom_instructions: prereqRule, prereq_mode: true },
       meta: nextMeta,
      })
      .catch(() => ({ ...created, meta: nextMeta }));
     newSess = { ...created, ...updated, meta: nextMeta, settings: { ...(updated.settings || {}), custom_instructions: prereqRule, prereq_mode: true } };
     this.sessions = [newSess, ...(this.sessions || []).filter((x) => x.id !== newSess.id)];
     if (!this.openTabs.includes(newSess.id)) this.openTabs.unshift(newSess.id);
     this.activeSid = newSess.id;
     this.homeMode = 'chat';
    }
   } catch {}
  }
  if (!newSess?.id) {
   newSess = await this.createNewSession('tutor', '', `补前置 · ${cleanMissing}`, null, { topic: cleanMissing });
   if (!newSess?.id) return null;
   newSess.meta = {
    ...(newSess.meta || {}),
    prereq_mode: true,
    prereq_missing: cleanMissing,
    return_session_id: returnSid || '',
    return_topic: cleanTopic || '',
   };
  }
  const sid = newSess.id;
  this.slotState(sid)._loaded = true;
  this.render();
  this.renderSidebarSessions();
  toast(`已开启前置巩固会话：${cleanMissing}（补稳后可一键返回主线）`, '◎');
  const starter =
   String(prompt || '').trim() ||
   `请先带我从零巩固前置概念 ${cleanMissing}，用具体小例子讲清核心规律并配 1 道小测，巩固完后我再回到 ${cleanTopic || '原主线'}。`;
  await this.sendMessage(sid, starter);
  return newSess;
 }

 async startLogicClarifySession(sourceSid) {
  const srcSess = this.getSession(sourceSid);
  const srcSt = this.slotState(sourceSid);
  if (!srcSt.messages.length) {
   toast('当前会话还没有内容可梳理', '△');
   return null;
  }
  toast('正在提炼原会话与附件核心脉络（省上下文）…', '◎');
  let distilled = null;
  if (!String(sourceSid).startsWith('local-') && !isMobileUnconfigured()) {
   distilled = await api.post(`/api/chat/sessions/${sourceSid}/distill-handoff`, { focus: 'logic' }).catch(() => null);
  }
  const cleanTopic = String(distilled?.topic || srcSess?.title || '本节核心主题')
   .replace(/^(?:逻辑梳理|学习|补短板)\s*[·：:]\s*/, '')
   .slice(0, 26);
  const compactDigest = String(
   distilled?.digest ||
    this.collectDialogTextWithAttachments(sourceSid)
     .replace(/\s+/g, ' ')
     .slice(0, 460)
  ).trim();
  const savedChars = Number(distilled?.saved_chars || 0);
  let finChain = srcSt.logicChain;
  if ((!finChain || !finChain.nodes?.length) && !String(sourceSid).startsWith('local-') && !isMobileUnconfigured()) {
   finChain = await api.get(`/api/chat/sessions/${sourceSid}/logic-chain`).catch(() => null);
   if (finChain) srcSt.logicChain = finChain;
  }

  const clarifyRule =
   '逻辑梳理新会话模式：你已在系统上下文 <conversation_summary> 中拿到学习者上一场对话与上传资料的精炼摘要。目标是在生成深度 Markdown 笔记之前，帮学习者把底层因果链彻底讲透并提炼出个人核心洞察。\n' +
   '要求：1) 开场先用 3 句极简概括已有脉络与尚未打通的 1–2 个关键因果缺口；2) 每次只围绕 1 个核心因果、前提条件或反例边界提 1 个具体追问，等学习者回答后再推进；3) 若发现某个前置知识不牢，输出 ```prereq 建议先巩固前置；4) 因果都讲透后提示点击顶部 聊透了，立即生成深度笔记。';

  let newSess = null;
  if (!isMobileUnconfigured()) {
   try {
    const created = await api.post('/api/chat/sessions', {
     mode: 'tutor',
     title: `逻辑梳理 · ${cleanTopic}`,
     topic: cleanTopic,
     settings: { custom_instructions: clarifyRule, logic_clarify_mode: true },
    });
    if (created?.id) {
     const nextMeta = {
      ...(created.meta || {}),
      logic_clarify_mode: true,
      compact_fork: true,
      source_session_id: sourceSid,
      source_topic: cleanTopic,
      carried_summary: compactDigest,
      handoff_saved_chars: savedChars,
      branch_origin: {
       parent_session_id: sourceSid,
       parent_session_title: srcSess?.title || cleanTopic,
       summary_digest: compactDigest,
       compact: true,
      },
     };
     const updated = await api
      .put(`/api/chat/sessions/${created.id}`, {
       settings: { ...(created.settings || {}), custom_instructions: clarifyRule, logic_clarify_mode: true },
       meta: nextMeta,
       summary: compactDigest,
      })
      .catch(() => ({ ...created, meta: nextMeta, summary: compactDigest }));
     newSess = {
      ...created,
      ...updated,
      summary: compactDigest,
      meta: nextMeta,
      settings: { ...(updated.settings || {}), custom_instructions: clarifyRule, logic_clarify_mode: true },
     };
     this.sessions = [newSess, ...(this.sessions || []).filter((x) => x.id !== newSess.id)];
     if (!this.openTabs.includes(newSess.id)) this.openTabs.unshift(newSess.id);
     this.activeSid = newSess.id;
     this.homeMode = 'chat';
    }
   } catch {}
  }
  if (!newSess?.id) {
   newSess = await this.createNewSession('tutor', '', `逻辑梳理 · ${cleanTopic}`, null, { topic: cleanTopic });
   if (!newSess?.id) return null;
   newSess.summary = compactDigest;
   newSess.settings = { ...(newSess.settings || {}), custom_instructions: clarifyRule, logic_clarify_mode: true };
   newSess.meta = {
    ...(newSess.meta || {}),
    logic_clarify_mode: true,
    compact_fork: true,
    source_session_id: sourceSid,
    source_topic: cleanTopic,
    carried_summary: compactDigest,
    handoff_saved_chars: savedChars,
   };
  }
  const sid = newSess.id;
  const st = this.slotState(sid);
  st._loaded = true;
  if (finChain) st.logicChain = finChain;
  this.render();
  this.renderSidebarSessions();
  toast(
   savedChars > 400
    ? `已开启精炼逻辑梳理会话（已浓缩原内容省去约 ${(savedChars / 1000).toFixed(1)}k 字上下文）`
    : '已开启逻辑梳理新会话，承接精炼摘要…',
   '◎'
  );
  // 极简用户开场白：精炼摘要已放在 Layer 2 <conversation_summary>（可缓存），绝不再把数千字原文贴进聊天消息！
  const kickPrompt = `请承接关于 ${cleanTopic} 的精炼脉络，先简明指出最核心的因果主线与 1–2 处值得深挖的节点，再向我抛出第 1 个直击本质的追问（不要一次全讲完）。`;
  await this.sendMessage(sid, kickPrompt);
  return newSess;
 }

 openSummarizeChoicePopover(anchor, sid) {
  const st = this.slotState(sid);
  const s = this.getSession(sid);
  if (!st.messages.length) {
   toast('当前会话尚无对话内容可梳理入库', '△');
   return;
  }
  openPopover(
   anchor,
   [
    {
     value: 'logic_session',
     icon: ICONS.branch,
     label: '进入新会话 · 梳理完整逻辑再生成笔记',
     sub: '推荐：带入原对话与附件，先逐点聊透因果与个人理解，再一键生成深度笔记',
    },
    {
     value: 'direct_summary',
     icon: ICONS.notes,
     label: '直接深度生成笔记（含附件与对话）',
     sub: '立即由当前模型提炼因果推导、算例、双链与复习卡，支持切换多种笔记风格重排',
    },
    {
     value: 'quick_qa',
     icon: ICONS.modeTutor,
     label: '两题快问快答梳理（弹窗）',
     sub: '在弹窗中回答 2 道理解题，核对修正后融合生成专属笔记',
    },
   ],
   null,
   async (act) => {
    if (act === 'logic_session') {
     await this.startLogicClarifySession(sid);
    } else if (act === 'direct_summary') {
     await this.openSummaryModal(sid);
    } else if (act === 'quick_qa') {
     let finChain = st.logicChain;
     if ((!finChain || !finChain.nodes?.length) && !String(sid).startsWith('local-') && !isMobileUnconfigured()) {
      finChain = await api.get(`/api/chat/sessions/${sid}/logic-chain`).catch(() => null);
      if (finChain) st.logicChain = finChain;
     }
     const dialogTxt = this.collectDialogTextWithAttachments(sid);
     openUnderstandSynthesisModal({
      title: s?.title || '本次学习梳理',
      content: dialogTxt,
      defaultFolder: this.app.defaultNoteFolder?.() || '学习梳理',
      modalLabel: '总结入库 · 对答梳理',
      sessionId: sid,
      finalizedChain: finChain || null,
      onSaved: (p) => this.app.openNoteByPath(p),
      onCarryToNewSession: ({ title: sumT, summaryMarkdown, notePath, finalizedChain }) =>
       this.startSessionWithSummaryContext({
        title: `${sumT || s?.title || '知识点'} · 续学`,
        summaryMarkdown,
        sourceSessionId: sid,
        focusTopic: sumT || s?.title || '',
        notePath: notePath || '',
        finalizedChain: finalizedChain || finChain || null,
       }),
      onDirectArchive: () => this.openSummaryModal(sid),
     });
    }
   },
   { headerTitle: '选择梳理与生成笔记的方式', width: 326 }
  );
 }

 async startSessionWithSummaryContext({ title = '知识梳理新会话', summaryMarkdown = '', sourceSessionId = '', focusTopic = '', notePath = '', finalizedChain = null } = {}) {
  const newSess = await this.createNewSession('tutor', '', title);
  if (!newSess?.id) return null;
  const sid = newSess.id;
  const progressiveTutorRule =
   '承接总结追问要求：你已拿到上一轮梳理入库的知识点摘要与定稿逻辑链。请不要一次抛出多道问题或长篇复述；每次只围绕 1 个核心因果或边界条件提 1 个简短追问，等学习者用自己的话说清楚后，再推进下一个薄弱点。';
  newSess.settings = {
   ...(newSess.settings || {}),
   custom_instructions: newSess.settings?.custom_instructions
    ? `${newSess.settings.custom_instructions}\n\n${progressiveTutorRule}`
    : progressiveTutorRule,
  };
  newSess.meta = {
   ...(newSess.meta || {}),
   carried_summary: String(summaryMarkdown || '').slice(0, 3200),
   parent_session_id: sourceSessionId || newSess.meta?.parent_session_id || '',
   carried_note_path: notePath || '',
   focus_topic: focusTopic || title,
   summary_finalized: true,
  };
  const st = this.slotState(sid);
  st._loaded = true;

  let persistedByBackend = false;
  if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
   try {
    const carried = await api.post(`/api/chat/sessions/${sid}/carry-summary`, {
     summary_markdown: summaryMarkdown || '',
     focus_topic: focusTopic || title,
     source_session_id: sourceSessionId || '',
     note_path: notePath || '',
     finalized_chain: finalizedChain || null,
     ask_ai_opening: true,
    });
    if (carried?.ok) {
     persistedByBackend = true;
     if (carried.session) Object.assign(newSess, carried.session);
     if (carried.message) st.messages = [carried.message];
     if (carried.logic_chain) st.logicChain = carried.logic_chain;
    }
   } catch {}
  }

  if (!persistedByBackend && summaryMarkdown) {
   const topicLbl = focusTopic || title || '本知识点';
   const noteHint = notePath ? `\n\n> 已保存 Markdown 笔记：\`${notePath}\`` : '';
   const openingPrompt =
    `### 已承接本轮总结入库 · ${topicLbl}\n\n${summaryMarkdown}${noteHint}\n\n---\n\n` +
    `**渐进追问（第 1 步）**：上面已经把刚整理好的知识摘要和逻辑链带过来了。我们先从最关键的一处对一对——用你自己的话简单说说，**${topicLbl}里最核心的前提条件，或者最容易踩坑的一步是什么？**`;
   st.messages = [
    {
     id: `ctx-seed-${Date.now()}`,
     role: 'assistant',
     content: openingPrompt,
     created: new Date().toISOString(),
     meta: { carried_summary_seed: true, source_session_id: sourceSessionId, note_path: notePath, summary_finalized: true },
    },
   ];
   const srcNodes = Array.isArray(finalizedChain?.nodes) && finalizedChain.nodes.length ? finalizedChain.nodes : null;
   st.logicChain = srcNodes
    ? {
       topic: focusTopic || title,
       finalized: true,
       nodes: srcNodes.map((n) => ({ ...n, finalized: true })),
       edges: Array.isArray(finalizedChain.edges) ? finalizedChain.edges : [],
       active_lineage_ids: srcNodes.map((n) => n.id),
      }
    : {
       topic: focusTopic || title,
       finalized: true,
       nodes: [
        {
         id: `nd_seed_${Date.now().toString(36)}`,
         stage: 'session_origin',
         relation: '定稿总结',
         title: focusTopic || title,
         summary: String(summaryMarkdown).replace(/[#>*`\n]+/g, ' ').trim().slice(0, 110),
         finalized: true,
         x: 40,
         y: 26,
        },
       ],
       edges: [],
       active_lineage_ids: [],
      };
  }
  this._persistOfflineSessionsCache();
  this._saveLocalSessionState(sid);
  this.splitSid = null;
  this.focusedSlot = 0;
  this.inspectorOpen = false;
  this.render();
  toast(`已保存定稿梳理并进入新会话逐点追问：${title}`, '✓', 3200);
  const inp = document.getElementById('input-0');
  if (inp) {
   inp.placeholder = `已带上 ${focusTopic || title} 的整理摘要，接着问你想深挖的细节…`;
   inp.focus();
  }
  return newSess;
 }

 async sendMessage(sid, content) {
  const curS = this.getSession(sid);
  const st = this.slotState(sid);
  // 若当前正在流式生成且持有 runId，允许学习者直接中途插话纠偏，无需强停丢掉已检索上下文
  if (st.streaming?.runId && (content || '').trim()) {
   const steerText = String(content).trim();
   try {
    const res = await api.post(`/api/chat/runs/${st.streaming.runId}/steer`, { text: steerText });
    if (res?.ok) {
     toast('已中途补充要求，将在当前步骤完成后平滑转向', '↪', 2800);
     return;
    }
   } catch {}
  }
  const hasLayer2Summary = Boolean(this._stripPlanSummaryMarker(curS?.summary || ''));
  const carried = !hasLayer2Summary && curS?.meta?.carried_summary && !st._carriedInjected ? String(curS.meta.carried_summary).trim() : '';
  const uploads = st.pendingUploads || [];
  const images = uploads.filter((u) => u.kind === 'image' && u.data_url).map((u) => u.data_url);
  const attachments = uploads
   .filter((u) => u.kind !== 'image')
   .map((u) => ({ filename: u.filename, kind: u.kind, size: u.size, chars: u.chars, text: u.text }));
  if (carried) {
   st._carriedInjected = true;
   attachments.unshift({
    filename: '前序知识点总结.md',
    kind: 'text',
    size: carried.length,
    chars: carried.length,
    text: carried.slice(0, 2000),
   });
  }
  let text = (content || '').trim();
  const quoted = st.quotedSelection?.text ? String(st.quotedSelection.text).trim() : '';
  if (quoted) {
   text = text
    ? `针对刚才提到的“${quoted}”：${text}`
    : `请针对刚才提到的“${quoted}”，用更直观的因果逻辑和一个最小具体例子进一步讲透。`;
   st.quotedSelection = null;
   this._renderQuoteStrip(sid, this.slotOf(sid));
  }
  if (!text && !images.length && !attachments.length) return;
  // 防御兜底：确保任何发送路径触发后，已清空的输入框立即复位为单行紧凑高度，绝不残留多行空白
  const liveSlot = this.slotOf(sid);
  if (liveSlot >= 0) {
   const liveInp = document.getElementById(`input-${liveSlot}`);
   if (liveInp && !liveInp.value) {
    this.syncComposerLayout(liveSlot, { allowShrink: true, forceReset: true });
   }
  }
  playSoundCue('send');
  st.pendingUploads = [];
  const logicParentId = st.logicChain?.focus_node_id || undefined;
  const qt = st.quickToggles || {};
  const tsPrefs = this.app?.teachingStylePrefs || {};
  const effectiveSkills = Array.from(
   new Set([
    ...(st.pinnedSkills || []),
    ...(tsPrefs.stepboard_enabled !== false && tsPrefs.visual_density === 'rich' ? ['visual'] : []),
   ])
  );
  const quickToggles = {
   guided_learning: Boolean(qt.guided_learning),
   visual_examples: Boolean(
    tsPrefs.figure_cards_enabled !== false &&
     tsPrefs.visual_density !== 'minimal' &&
     (qt.visual_examples || tsPrefs.visual_density === 'rich' || tsPrefs.visual_examples === 'more')
   ),
  };
  await this.streamTurn(sid, `/api/chat/sessions/${sid}/send`, {
   content: text,
   images: images.length ? images : undefined,
   attachments: attachments.length ? attachments : undefined,
   skills: effectiveSkills,
   logic_parent_id: logicParentId,
   quick_toggles: quickToggles,
  });
 }

 async streamTurn(sid, endpoint, payload) {
  if (String(sid).startsWith('local-')) {
   const curS = this.getSession(sid);
   if (curS?.ephemeral_draft && isMobileUnconfigured()) {
    const promoted = { ...curS, id: `local-${Date.now()}`, ephemeral_draft: false };
    this._draftSession = null;
    this.sessions.unshift(promoted);
    if (this.splitSid === sid) this.splitSid = promoted.id;
    else this.activeSid = promoted.id;
    this.openTabs = this.openTabs.map((id) => (id === sid ? promoted.id : id));
    if (!this.openTabs.includes(promoted.id)) this.openTabs.unshift(promoted.id);
    if (this.cache.has(sid)) {
     const oldSt = this.cache.get(sid);
     this.cache.delete(sid);
     this.cache.set(promoted.id, oldSt);
    }
    this._persistOfflineSessionsCache();
    endpoint = endpoint.replace(sid, promoted.id);
    sid = promoted.id;
   }
  }
  if (String(sid).startsWith('local-') && !isMobileUnconfigured()) {
   try {
    const curS = this.getSession(sid);
    if (curS?._syncPromise) {
     await Promise.race([curS._syncPromise, new Promise((r) => setTimeout(r, 900))]);
     if (curS.id && !String(curS.id).startsWith('local-')) {
      endpoint = endpoint.replace(sid, curS.id);
      sid = curS.id;
     }
    }
    if (String(sid).startsWith('local-')) {
     const created = await api.post('/api/chat/sessions', {
      mode: curS?.mode || 'chat',
      title: curS?.title || '新对话',
      ...(curS?.meta?.incognito ? { incognito: true } : {}),
      ...(curS?.persona_id ? { persona_id: curS.persona_id } : {}),
      ...(curS?.memory_strategy ? { memory_strategy: curS.memory_strategy } : {}),
      ...(curS?.model_id ? { model_id: curS.model_id } : {}),
      ...(Array.isArray(curS?.kb_ids) && curS.kb_ids.length ? { kb_ids: curS.kb_ids } : {}),
      ...(curS?.settings && Object.keys(curS.settings).length ? { settings: curS.settings } : {}),
     });
     if (created?.id) {
      const oldId = sid;
      if (this.cache.has(oldId)) {
       const oldSt = this.cache.get(oldId);
       this.cache.delete(oldId);
       this.cache.set(created.id, oldSt);
      }
      if (this._draftSession?.id === oldId) {
       this._draftSession = null;
      }
      await this.refreshSessions();
      if (this.splitSid === oldId) {
       this.splitSid = created.id;
      } else if (this.activeSid === oldId || !this.activeSid) {
       this.activeSid = created.id;
      }
      this.openTabs = this.openTabs.map((id) => (id === oldId ? created.id : id));
      if (!this.openTabs.includes(created.id)) this.openTabs.unshift(created.id);
      endpoint = endpoint.replace(oldId, created.id);
      sid = created.id;
     }
    }
   } catch {}
  }
  const st = this.slotState(sid);
  if (st.streaming) return;
  const prevLastAiId = [...(st.messages || [])].reverse().find((m) => m.role === 'assistant')?.id || null;
  const prevLogicNodeCount = (st.logicChain?.nodes || []).filter((n) => n && n.stage !== 'session_branch').length;
  let turnSucceeded = false;
  let streamHadCancelOrErr = false;
  let streamStagedDraft = false;
  const rollbackUncommittedQuotaTurn = (errText) => {
   const hadReply = (st.streaming?.timeline || []).some((it) => it.kind === 'text' && extractThinkingSegments(it.raw || '').cleanText);
   if (hadReply) return;
   const uIdx = st.messages.findIndex((m) => m.id === 'temp-u');
   if (uIdx >= 0) st.messages.splice(uIdx, 1);
   const rawOrig = String(payload?.content || '').trim();
   if (rawOrig) {
    this._setComposerDraft(sid, rawOrig);
    const liveInp = document.getElementById(`input-${sid === this.splitSid ? 1 : 0}`);
    if (liveInp && !liveInp.value) liveInp.value = rawOrig;
   }
   st.memoryNotice = { kind: 'warn', text: errText, retryable: false, isQuota: true };
  };
  const ctrl = new AbortController();
  st.userScrolledUp = false;
  st._forceScrollBottomOnce = true;
  st.streaming = {
   runId: null,
   ctrl,
   timeline: [],
   sources: [],
   stageText: '准备关联上下文…',
   thinkStartTs: performance.now(),
   thinkElapsedMs: 0,
  };

  if ((payload.content || payload.images?.length || payload.attachments?.length) && endpoint.endsWith('/send')) {
   st.messages.push({
    id: 'temp-u',
    role: 'user',
    content: payload.content || (payload.images?.length ? '请帮我查看并分析上传的图片内容。' : '请阅读并分析上传的文件。'),
    meta: { images: payload.images, attachments: payload.attachments },
   });
  }
  this.render();

  let rafPending = false;
  let flushTimer = 0;
  const slotIdx = sid === this.splitSid ? 1 : 0;
  const flushStream = () => {
   rafPending = false;
   if (flushTimer) {
    clearTimeout(flushTimer);
    flushTimer = 0;
   }
   if (!st.streaming) return;
   const sm = st.streaming;
   const proseEl = document.getElementById(`stream-prose-${slotIdx}`);
   const traceHost = document.getElementById(`stream-trace-host-${slotIdx}`);
   const sc = document.getElementById(`scroll-${slotIdx}`);
   const savedTop = sc ? sc.scrollTop : 0;

   const { traceItems, liveAnswer } = this.partitionStreamingTimeline(sm.timeline);
   const isThinkingNow = !liveAnswer;
   if (isThinkingNow && sm.thinkStartTs) {
    sm.thinkElapsedMs = performance.now() - sm.thinkStartTs;
   }

   if (traceHost) {
    const prevDetails = traceHost.querySelector('details.think-trace-box');
    if (!traceItems.length) {
     if (prevDetails) traceHost.innerHTML = '';
    } else if (!prevDetails) {
     // 首次出现思考/工具步骤时创建一次 <details>，后续全量原地补丁，彻底杜绝重建闪烁
     traceHost.innerHTML = this.renderUnifiedTraceBoxHTML(traceItems, {
      open: isThinkingNow,
      streaming: isThinkingNow,
      elapsedMs: sm.thinkElapsedMs || 0,
     });
     const createdDetails = traceHost.querySelector('details.think-trace-box');
     if (createdDetails) {
      createdDetails.querySelector('summary')?.addEventListener('click', () => {
       createdDetails.dataset.userToggled = '1';
      });
      createdDetails.addEventListener('toggle', () => {
       if (createdDetails.open && createdDetails.dataset.traceBodyDirty === '1') {
        createdDetails.dataset.traceBodyDirty = '0';
        flushStream();
       }
      });
     }
     sm._traceStepSigs = traceItems.map((it) =>
      it.kind === 'think' ? `t:${it.text || ''}` : `u:${it.name}|${it.running ? 1 : 0}|${it.result || ''}`
     );
     sm._lastTraceStreaming = isThinkingNow;
     sm._lastTitleTs = performance.now();
    } else {
     // 原地更新 <details> 状态、标题与变更的步骤节点（绝不销毁外层 <details>）
     const userToggled = prevDetails.dataset.userToggled === '1';
     if (!isThinkingNow && !userToggled && !prevDetails.dataset.autoCollapsed) {
      prevDetails.dataset.autoCollapsed = '1';
      prevDetails.open = false;
     }
     if (sm._lastTraceStreaming !== isThinkingNow) {
      sm._lastTraceStreaming = isThinkingNow;
      prevDetails.classList.toggle('is-streaming', isThinkingNow);
      prevDetails.classList.toggle('is-settled', !isThinkingNow);
      const dot = prevDetails.querySelector('summary > .kw-thought-dot, summary > .kw-thought-done-dot');
      if (dot) dot.className = isThinkingNow ? 'kw-thought-dot' : 'kw-thought-done-dot';
     }
     const nowTs = performance.now();
     const lbl = prevDetails.querySelector('.kw-thought-lbl');
     if (lbl && (!isThinkingNow || nowTs - (sm._lastTitleTs || 0) >= 180 || traceItems.length !== (sm._traceStepSigs?.length || 0))) {
      const nextTitle = this._buildTraceTitle(traceItems, { streaming: isThinkingNow, elapsedMs: sm.thinkElapsedMs || 0 });
      if (lbl.textContent !== nextTitle) lbl.textContent = nextTitle;
      sm._lastTitleTs = nowTs;
     }
     const bodyEl = prevDetails.querySelector('.think-trace-body');
     if (bodyEl) {
      // 思考框折叠态跳过隐藏 DOM 的 Markdown+KaTeX 全量重渲染，大幅节省手机主线程算力；用户点开瞬间按需补绘
      if (!prevDetails.open) {
       prevDetails.dataset.traceBodyDirty = '1';
      } else {
       prevDetails.dataset.traceBodyDirty = '0';
       const prevBodyNearBottom = bodyEl.scrollHeight - bodyEl.scrollTop - bodyEl.clientHeight <= 28;
       const prevBodyScroll = bodyEl.scrollTop;
       const prevSigs = Array.isArray(sm._traceStepSigs) ? sm._traceStepSigs : [];
       let bodyChanged = false;
       for (let i = 0; i < traceItems.length; i++) {
        const it = traceItems[i];
        const sig = it.kind === 'think' ? `t:${it.text || ''}` : `u:${it.name}|${it.running ? 1 : 0}|${it.result || ''}`;
        const existingStep = bodyEl.children[i];
        if (!existingStep) {
         bodyEl.insertAdjacentHTML('beforeend', this._renderSingleTraceStepHTML(it));
         bodyChanged = true;
        } else if (prevSigs[i] !== sig) {
         if (it.kind === 'think' && existingStep.dataset.traceKind === 'think') {
          existingStep.innerHTML = renderMarkdown(it.text || '', { _insideThink: true }) || '<span class="tiny">思考中…</span>';
         } else {
          existingStep.outerHTML = this._renderSingleTraceStepHTML(it);
         }
         bodyChanged = true;
        }
       }
       while (bodyEl.children.length > traceItems.length) {
        bodyEl.lastElementChild?.remove();
        bodyChanged = true;
       }
       if (bodyChanged) {
        sm._traceStepSigs = traceItems.map((it) =>
         it.kind === 'think' ? `t:${it.text || ''}` : `u:${it.name}|${it.running ? 1 : 0}|${it.result || ''}`
        );
        if (prevBodyNearBottom) bodyEl.scrollTop = bodyEl.scrollHeight;
        else bodyEl.scrollTop = prevBodyScroll;
       }
      }
     }
    }
   }

   if (proseEl && liveAnswer !== (sm._lastAnswerRaw ?? '')) {
    sm._lastAnswerRaw = liveAnswer;
    proseEl.innerHTML = renderMarkdown(liveAnswer, {
     sources: sm.sources,
     streaming: true,
    });
   }

   if (st.userScrolledUp && sc) {
    sc.scrollTop = savedTop;
    document.getElementById(`scrollBottomBtn-${slotIdx}`)?.classList.remove('hidden');
   } else {
    this.scrollToBottomIfPinned(sc, st, slotIdx, false);
   }
  };
  const scheduleFlush = () => {
   if (rafPending || flushTimer) return;
   const isMobFlush = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
   const ansLen = (st.streaming?._lastAnswerRaw || '').length;
   const flushGapMs = isMobFlush ? (ansLen > 1600 ? 110 : 75) : 45;
   const sinceLast = performance.now() - (st.streaming?._lastFlushAt || 0);
   if (sinceLast < flushGapMs) {
    flushTimer = setTimeout(() => {
     flushTimer = 0;
     if (!rafPending) {
      rafPending = true;
      requestAnimationFrame(() => {
       if (st.streaming) st.streaming._lastFlushAt = performance.now();
       flushStream();
      });
     }
    }, flushGapMs - sinceLast);
    return;
   }
   rafPending = true;
   requestAnimationFrame(() => {
    if (st.streaming) st.streaming._lastFlushAt = performance.now();
    flushStream();
   });
  };

   const curSess = this.getSession(sid);
   const { activeModel } = this.resolveSessionModel(curSess);
   const handleSseEvent = (type, ev) => {
     if (!st.streaming) return;
     if (type === 'run') {
      st.streaming.runId = ev.run_id;
     } else if (type === 'user_message') {
      const idx = st.messages.findIndex((m) => m.id === 'temp-u');
      if (idx >= 0) st.messages[idx] = ev.message;
      const realId = ev.message?.id;
      if (realId) {
       const msgsHost = document.getElementById(`msgs-${slotIdx}`);
       const rowEl = msgsHost?.querySelector('.msg-row.user[data-mid="temp-u"]');
       if (rowEl) {
        rowEl.dataset.mid = realId;
        rowEl.querySelectorAll('[data-mid="temp-u"]').forEach((el) => {
         el.dataset.mid = realId;
        });
        rowEl.querySelectorAll('[data-prev-att^="temp-u:"]').forEach((el) => {
         const aIdx = (el.dataset.prevAtt || '').split(':')[1] || '0';
         el.dataset.prevAtt = `${realId}:${aIdx}`;
        });
       }
      }
     } else if (type === 'skills_active') {
      const incoming = Array.isArray(ev.skills) ? ev.skills : [];
      const pinnedSet = new Set(st.pinnedSkills || []);
      st.activeSkills = incoming;
      st.autoAttachedSkills = incoming
       .map((x) => (typeof x === 'string' ? x : (x?.id || x?.name || '')))
       .filter((id) => id && !pinnedSet.has(id));
      this.syncSkillToolbarUI(sid, slotIdx);
     } else if (type === 'plan_state') {
      const nextPlan = ev.plan && ev.plan.active && Array.isArray(ev.plan.steps) && ev.plan.steps.length >= 3 ? ev.plan : null;
      st.planState = nextPlan;
      const sPlanObj = this.getSession(sid);
      if (sPlanObj) sPlanObj.meta = { ...(sPlanObj.meta || {}), plan_state: nextPlan };
      this._refreshPanePlanBar(sid);
     } else if (type === 'context') {
      st.context = ev.report;
      st.streaming.stageText = `知识包就绪 (${ev.report?.ms || 0} ms)`;
      const stg = document.getElementById(`stream-stage-${slotIdx}`);
      if (stg) stg.textContent = st.streaming.stageText;
      this.updateComposerContextRing(sid, slotIdx);
      if (this.inspectorOpen && !this.inspectorDesktopCollapsed && (this.inspectorTab === 'sources' || this.inspectorTab === 'lesson')) {
       this.refreshInspector();
      }
     } else if (type === 'usage') {
      st.contextUsage = ev;
      const sObj = this.getSession(sid);
      if (sObj) sObj.meta = { ...(sObj.meta || {}), context_usage: ev };
      this.updateComposerContextRing(sid, slotIdx);
     } else if (type === 'daily_dirty') {
      if (this.daily) this.daily._dirty = true;
      try {
       window.dispatchEvent(new CustomEvent('kw:daily-dirty', { detail: ev }));
      } catch {}
      if (ev.plan_adjusted || (Array.isArray(ev.auto_prereqs_added) && ev.auto_prereqs_added.length)) {
       toast(ev.reason || '今日计划已随对话动态更新', '✓', 3400);
      }
     } else if (type === 'habit_updated') {
      try {
       window.dispatchEvent(new CustomEvent('kw:habit-updated', { detail: ev }));
      } catch {}
      toast(ev.summary || 'AI 已按学科记录一条讲解习惯（可在设置中锁定或撤销）', '✓', 3800);
     } else if (type === 'thinking') {
      const thTxt = String(ev.delta || ev.text || '').replace(/<\/?(?:think|thinking|thought|reasoning)>/gi, '');
      if (thTxt) {
       const tl = st.streaming.timeline;
       if (!tl.length || tl[tl.length - 1].kind !== 'text') {
        tl.push({ kind: 'text', raw: '' });
       }
       tl[tl.length - 1].raw += `<think>${thTxt}</think>`;
       scheduleFlush();
      }
     } else if (type === 'text') {
      const tl = st.streaming.timeline;
      if (!tl.length || tl[tl.length - 1].kind !== 'text') {
       tl.push({ kind: 'text', raw: '' });
      }
      tl[tl.length - 1].raw += ev.delta || '';
      scheduleFlush();
     } else if (type === 'tool_call') {
      // 工具调用前若上一文本段存在未闭合的 <think>/<thought>，主动闭合，避免跨工具步错配泄进正文输出框
      const tlPrev = st.streaming.timeline;
      if (tlPrev.length && tlPrev[tlPrev.length - 1].kind === 'text') {
       const prevRaw = tlPrev[tlPrev.length - 1].raw || '';
       const opens = (prevRaw.match(/<(?:think|thinking|thought|reasoning)>/gi) || []).length;
       const closes = (prevRaw.match(/<\/(?:think|thinking|thought|reasoning)>/gi) || []).length;
       if (opens > closes) {
        tlPrev[tlPrev.length - 1].raw = `${prevRaw}</think>\n`;
       }
      }
      st.streaming.stageText = `调用工具 ${ev.name}…`;
      const stg = document.getElementById(`stream-stage-${slotIdx}`);
      if (stg) stg.textContent = st.streaming.stageText;
      st.streaming.timeline.push({
       kind: 'tool',
       id: ev.id,
       name: ev.name,
       args: ev.args || {},
       result: null,
      });
      scheduleFlush();
     } else if (type === 'permission') {
      const permEl = document.getElementById(`stream-perm-${slotIdx}`);
      if (permEl) {
       const pDiv = document.createElement('div');
       pDiv.className = 'perm-card';
       pDiv.dataset.callId = String(ev.id || '');
       const pv = ev.preview && typeof ev.preview === 'object' ? ev.preview : null;
       const hasDiffPreview = Boolean(pv && Array.isArray(pv.diff_lines));
       if (hasDiffPreview) {
        pDiv.dataset.diffApprovalCard = '1';
        const diffRowsHTML = (pv.diff_lines || [])
         .filter((ln) => ln.kind !== 'meta')
         .map((ln) => {
          const isDel = ln.kind === 'del';
          const isAdd = ln.kind === 'add';
          const isHunk = ln.kind === 'hunk';
          const rowStyle = isDel
           ? 'background:color-mix(in srgb,var(--danger) 14%,transparent);color:var(--danger);'
           : isAdd
           ? 'background:color-mix(in srgb,var(--ok) 15%,transparent);color:var(--ok);'
           : isHunk
           ? 'background:var(--bg-subtle);color:var(--accent);font-weight:600;'
           : 'color:var(--ink-2);';
          const sign = isDel ? '-' : isAdd ? '+' : isHunk ? '@' : ' ';
          const oldNum = ln.old_line != null ? String(ln.old_line) : '';
          const newNum = ln.new_line != null ? String(ln.new_line) : '';
          return `<div class="kw-diff-line is-${esc(ln.kind)}" data-diff-kind="${esc(ln.kind)}" style="display:grid;grid-template-columns:34px 34px 16px minmax(0,1fr);gap:4px;padding:1px 8px;font-family:var(--font-mono);font-size:12px;line-height:1.55;white-space:pre;font-variant-numeric:tabular-nums;${rowStyle}"><span style="opacity:0.65;text-align:right;user-select:none">${esc(oldNum)}</span><span style="opacity:0.65;text-align:right;user-select:none">${esc(newNum)}</span><span style="text-align:center;font-weight:700;user-select:none">${esc(sign)}</span><span>${esc(ln.text || '')}</span></div>`;
         })
         .join('');
        pDiv.classList.add('kw-harness-perm-card');
        pDiv.innerHTML = `
         <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0">
           <span class="chip accent">${pv.created ? '新建文件审批' : '红绿差异审批'}</span>
           <b class="mono kw-break-anywhere" style="font-size:12.5px">${esc(pv.path || ev.args?.path || '')}</b>
          </div>
          <div class="mono tiny" style="display:flex;gap:8px;flex:none;font-variant-numeric:tabular-nums">
           <span style="color:var(--ok);font-weight:600">+${Number(pv.added_lines || 0)}</span>
           <span style="color:var(--danger);font-weight:600">-${Number(pv.removed_lines || 0)}</span>
          </div>
         </div>
         <div data-diff-reason="1" style="margin-bottom:8px;padding:6px 10px;border-radius:6px;background:var(--bg-subtle);font-size:12.5px;line-height:1.55;color:var(--ink)">
          <span style="font-weight:600;color:var(--ink-2)">修改理由：</span>${esc(pv.reason || ev.reason || '按当前工程对话需求精准修改源码')}
         </div>
         <div data-diff-preview="1" style="max-height:260px;max-width:100%;overflow:auto;border-radius:6px;border:1px solid var(--line);background:var(--bg-elev);margin-bottom:8px;padding:4px 0">
          ${diffRowsHTML || `<div class="tiny" style="padding:8px 10px">（内容无文本行差异）</div>`}
         </div>
         <div class="tiny" style="margin-bottom:8px;color:var(--ink-2)">
          未经批准前，硬盘原文件不会被改动；批准后系统会自动留存修改前快照，支持一键撤回。
         </div>
         <div class="perm-actions-row" style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
          <button type="button" class="btn sm primary" data-decision="approve_once" data-allow="1">批准本次</button>
          <button type="button" class="btn sm" data-decision="allow_session" data-allow="1" title="仅对当前工程会话免重复确认（不影响其他会话，.env、私钥与 .git 仍永久受保护）">本场免重复确认</button>
          <button type="button" class="btn sm ghost danger" data-decision="reject" data-allow="0">拒绝</button>
         </div>`;
       } else {
        pDiv.classList.add('kw-harness-perm-card');
        pDiv.innerHTML = `<div style="font-weight:600;margin-bottom:4px">工具权限确认：${esc(ev.name)}</div>
         <div class="tiny mono kw-break-anywhere" style="margin-bottom:8px">${esc(JSON.stringify(ev.args || {}))}</div>
         <div class="perm-actions-row" style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="btn sm primary" data-decision="approve_once" data-allow="1">批准本次</button>
          <button type="button" class="btn sm" data-decision="allow_session" data-allow="1">本场免重复确认</button>
          <button type="button" class="btn sm ghost danger" data-decision="reject" data-allow="0">拒绝</button>
         </div>`;
       }
       pDiv.querySelectorAll('[data-decision]').forEach((b) => {
        b.onclick = async () => {
         const decision = b.dataset.decision || (b.dataset.allow === '1' ? 'approve_once' : 'reject');
         const allow = decision !== 'reject';
         const btns = pDiv.querySelectorAll('[data-decision]');
         btns.forEach((x) => { x.disabled = true; });
         try {
          const res = await api.post(`/api/chat/runs/${st.streaming.runId}/approve`, {
           call_id: ev.id,
           allow,
           decision,
          });
          if (res && res.ok === false) {
           btns.forEach((x) => { x.disabled = false; });
           toast(res.error || '权限确认已过期或失败，请重试', '△');
           return;
          }
          const statusMsg =
           decision === 'allow_session'
            ? '已批准并开启本场免重复确认（仅限当前会话）'
            : decision === 'approve_once'
            ? hasDiffPreview
              ? '已批准本次修改并写入磁盘（已留存修改前快照，可一键撤回）'
              : '已批准本次工具执行'
            : hasDiffPreview
            ? '已拒绝本次修改，硬盘原文件保持不变'
            : '已拒绝本次工具执行';
          const actRow = pDiv.querySelector('.perm-actions-row');
          if (actRow) {
           actRow.innerHTML = `<span class="tiny" data-diff-decision-result="${esc(decision)}" style="font-weight:600;color:${allow ? 'var(--ok)' : 'var(--danger)'}">${statusMsg}</span>`;
          } else {
           pDiv.innerHTML = `<span class="tiny">${statusMsg}</span>`;
          }
         } catch (err) {
          btns.forEach((x) => { x.disabled = false; });
          toast(err.message || '提交权限确认失败，请重试', '△');
         }
        };
       });
       permEl.appendChild(pDiv);
       const stgP = document.getElementById(`stream-stage-${slotIdx}`);
       if (stgP) stgP.textContent = hasDiffPreview ? '等待红绿差异审批确认…' : `等待确认工具 ${ev.name}…`;
       this.scrollToBottomIfPinned(document.getElementById(`scroll-${slotIdx}`), st, slotIdx, false);
       requestAnimationFrame(() => {
        try {
         pDiv.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        } catch {}
       });
      }
     } else if (type === 'project_approval_tier') {
      const sTier = this.getSession(sid);
      const nextTier = ev.tier || 'ask';
      if (sTier) {
       sTier.settings = { ...(sTier.settings || {}), project_approval_tier: nextTier };
      }
      if (st.projectStatus) {
       st.projectStatus = { ...st.projectStatus, approval_tier: nextTier };
      }
      const escAttrSid = typeof CSS !== 'undefined' && typeof CSS.escape === 'function' ? CSS.escape(String(sid)) : String(sid).replace(/"/g, '\\"');
      const badge = this.root?.querySelector(`[data-proj-tier-badge="${escAttrSid}"]`);
      if (badge) {
       badge.textContent = getApprovalTierLabel(nextTier);
       badge.classList.toggle('accent', nextTier === 'allow_session');
      }
     } else if (type === 'tool_result') {
      const hit = [...st.streaming.timeline].reverse().find((x) => x.kind === 'tool' && (x.id === ev.id || x.result === null));
      if (hit) hit.result = ev.result || '';
      else st.streaming.timeline.push({ kind: 'tool', id: ev.id, name: ev.name || 'tool', args: {}, result: ev.result || '' });
      const resolvedToolName = String(ev.name || hit?.name || '').trim();
      if (/^(?:stage_draft|create_quiz|create_card|save_note|write_note|append_note|generate_quiz)$/i.test(resolvedToolName)) {
       streamStagedDraft = true;
       window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
      }
      if (/^(?:curate_vault|manage_vault_folders|create_note|update_note|append_note)$/i.test(resolvedToolName)) {
       window.dispatchEvent(new CustomEvent('kw:notes-changed'));
      }
      if (resolvedToolName === 'manage_skill') {
       this.refreshMeta()
        .then(() => {
         if (this.activeSid) this.syncSkillToolbarUI(this.activeSid, 0);
         if (this.splitSid) this.syncSkillToolbarUI(this.splitSid, 1);
        })
        .catch(() => {});
      }
      scheduleFlush();
     } else if (type === 'vault_updated') {
      window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     } else if (type === 'skills_updated') {
      this.refreshMeta()
       .then(() => {
        if (this.activeSid) this.syncSkillToolbarUI(this.activeSid, 0);
        if (this.splitSid) this.syncSkillToolbarUI(this.splitSid, 1);
       })
       .catch(() => {});
     } else if (type === 'text_replace') {
      const nextTxt = String(ev.text ?? '');
      const tl = st.streaming.timeline;
      let replaced = false;
      for (let i = tl.length - 1; i >= 0; i--) {
       if (tl[i].kind === 'text') {
        // 保留已收到的 <think>...</think> 推理段，避免后置文本清洗把思考框洗掉
        const prevThoughts = extractThinkingSegments(tl[i].raw || '').thoughts || [];
        const thoughtPrefix = prevThoughts
         .map((th) => (th.text ? `<think>${th.text}</think>` : ''))
         .filter(Boolean)
         .join('\n');
        tl[i].raw = thoughtPrefix && !/<think(?:ing)?>/i.test(nextTxt) ? `${thoughtPrefix}\n\n${nextTxt}` : nextTxt;
        replaced = true;
        break;
       }
      }
      if (!replaced) tl.push({ kind: 'text', raw: nextTxt });
      scheduleFlush();
     } else if (type === 'sources') {
      st.streaming.sources = ev.sources || [];
     } else if (type === 'run_checkpoints') {
      st.runCheckpoints = st.runCheckpoints || {};
      if (ev.run_id) st.runCheckpoints[ev.run_id] = ev.items || [];
     } else if (type === 'steered') {
      const stg = document.getElementById(`stream-stage-${slotIdx}`);
      if (stg) stg.textContent = '已收到中途补充，正在调整方向…';
      toast('已按你的中途补充调整后续讲解', '↪', 2400);
     } else if (type === 'citations') {
      st.streaming.citations = ev;
      const badRefs = Array.isArray(ev.out_of_range) && ev.out_of_range.length
       ? ev.out_of_range
       : Array.isArray(ev.missing) && ev.missing.length
       ? ev.missing
       : [];
      const curSessCit = this.getSession(sid);
      const isStrictWithKb =
       (curSessCit?.settings?.strictness || curSessCit?.strictness) === 'strict' &&
       Array.isArray(curSessCit?.kb_ids) &&
       curSessCit.kb_ids.length > 0;
      if (badRefs.length) {
       toast(`回答中发现越界或未匹配参考编号：[${badRefs.join(', ')}]`, '△', 3400);
      } else if (ev.missing === true && isStrictWithKb && (st.streaming.sources || []).length) {
       toast(
        isNativeMobileShell() || (window.innerWidth || 1280) <= 860
         ? '本轮回答未附带显式来源编号，可点右上角菜单查看参考来源'
         : '本轮回答未附带显式来源编号，可点击右侧参考来源核对',
        '◎',
        3000
       );
      }
     } else if (type === 'verify') {
      st.streaming.verify = ev;
      const stg = document.getElementById(`stream-stage-${slotIdx}`);
      if (ev.ok === false && ev.note) {
       if (stg) stg.textContent = String(ev.note);
      } else if (typeof ev.supported_ratio === 'number' && Array.isArray(ev.claims) && ev.claims.length) {
       const pct = Math.round(ev.supported_ratio * 100);
       if (stg && pct < 80) stg.textContent = `事后资料核查完成：${pct}% 论断有直接出处支撑`;
      }
     } else if (type === 'notice') {
      const nMsg = (ev.notice_code || ev.error_code) ? formatApiError(ev, getUiLang()) : (ev.message || '');
      if (nMsg) toast(String(nMsg), '◎', 3800);
     } else if (type === 'cancelled') {
      streamHadCancelOrErr = true;
      const stg = document.getElementById(`stream-stage-${slotIdx}`);
      if (stg) stg.textContent = '已停止生成';
      toast('已停止本轮回答生成', '◎', 2400);
     } else if (type === 'guard') {
      toast(`已将进阶术语${(ev.terms || []).join('、')}收入稍后待学清单`, '◎');
     } else if (type === 'compacted') {
      toast(`已自动压缩早期 ${ev.messages} 条消息以保持上下文轻盈`, '⧖');
     } else if (type === 'memory_fallback') {
      const msg = (ev.notice_code || ev.error_code)
       ? formatApiError(ev, getUiLang())
       : ev.reason || formatApiError({ notice_code: 'ERR_MEM_FALLBACK_INGEST', params: { from: String(ev.from || '').toUpperCase(), to: String(ev.to || 'v0').toUpperCase(), error_type: ev.error_type || '' } }, getUiLang());
      st.memoryNotice = { kind: 'warn', text: msg, retryable: Boolean(ev.retryable) };
      toast(msg, '△', 4800);
     } else if (type === 'hook_error') {
      const readable = (ev.error_code || ev.notice_code)
       ? formatApiError(ev, getUiLang())
       : formatApiError({ error_code: 'ERR_HOOK_EXECUTION_FAILED', params: { hook: ev.hook || 'memory', reason: String(ev.message || '') } }, getUiLang());
      st.memoryNotice = { kind: 'warn', text: readable, retryable: true };
      toast(readable, '△', 4200);
     } else if (type === 'title') {
      const s = this.getSession(sid);
      if (s) {
       s.title = ev.title;
       this._persistOfflineSessionsCache();
      }
      this.renderSidebarSessions();
     } else if (type === 'error') {
      streamHadCancelOrErr = true;
      const formatted = (ev.error_code || ev.notice_code) ? formatApiError(ev, getUiLang()) : '';
      const raw = String(formatted || ev.message || formatApiError({ error_code: 'ERR_UNKNOWN' }, getUiLang()));
      const readable = (!formatted && raw.includes('ConnectError'))
       ? formatApiError({ error_code: 'ERR_CHAT_MODEL_CONNECT_FAILED', params: { error_type: 'ConnectError' } }, getUiLang())
       : raw;
      const isQuota = Boolean(
       String(ev.error_code || '').toLowerCase().includes('quota') ||
        /额度|配额|quota|rate.?limit|余额不足|达到上限/i.test(readable)
      );
      if (isQuota) {
       rollbackUncommittedQuotaTurn(readable);
      }
      toast(readable, '✕', 4500);
     }
   };

   let usedDirectEngine = false;
   let sseEventCursor = 0;
   const trackedHandleSseEvent = (type, ev) => {
    sseEventCursor += 1;
    handleSseEvent(type, ev);
   };
   const resumeBackendRunIfDetached = async (origErr) => {
    if (ctrl.signal.aborted || origErr?.name === 'AbortError' || origErr?.status) return false;
    let resumeRunId = st.streaming?.runId || '';
    if (!resumeRunId && !String(sid).startsWith('local-')) {
     try {
      const act = await api.get(`/api/chat/sessions/${encodeURIComponent(sid)}/active-run`);
      if (act?.run_id) resumeRunId = String(act.run_id);
     } catch {}
    }
    if (!resumeRunId) return false;
    const waitMs = (ms) =>
     new Promise((resolve) => {
      if (ctrl.signal.aborted) return resolve();
      const tid = setTimeout(() => {
       ctrl.signal.removeEventListener('abort', onAb);
       document.removeEventListener('visibilitychange', onVis);
       resolve();
      }, ms);
      const onAb = () => {
       clearTimeout(tid);
       document.removeEventListener('visibilitychange', onVis);
       resolve();
      };
      const onVis = () => {
       if (document.visibilityState === 'visible') {
        clearTimeout(tid);
        ctrl.signal.removeEventListener('abort', onAb);
        document.removeEventListener('visibilitychange', onVis);
        resolve();
       }
      };
      ctrl.signal.addEventListener('abort', onAb, { once: true });
      document.addEventListener('visibilitychange', onVis);
     });
    const deadline = Date.now() + 240000;
    let consecutiveFail = 0;
    while (!ctrl.signal.aborted && Date.now() < deadline) {
     if (document.visibilityState === 'hidden') {
      await waitMs(2500);
      continue;
     }
     try {
      const poll = await api.get(`/api/chat/runs/${encodeURIComponent(resumeRunId)}/events?after=${sseEventCursor}`);
      consecutiveFail = 0;
      if (!poll?.found) {
       // 后端运行已完成并被清理或已落盘，直接回拉最新会话消息即可无缝收口
       return true;
      }
      const evs = Array.isArray(poll.events) ? poll.events : [];
      for (const item of evs) {
       if (item && typeof item === 'object') {
        handleSseEvent(item.type || 'message', item);
       }
      }
      if (typeof poll.next_cursor === 'number' && poll.next_cursor > sseEventCursor) {
       sseEventCursor = poll.next_cursor;
      } else {
       sseEventCursor += evs.length;
      }
      if (poll.done) {
       return true;
      }
      await waitMs(evs.length ? 300 : 850);
     } catch {
      consecutiveFail += 1;
      if (consecutiveFail >= 12) return false;
      await waitMs(1200);
     }
    }
    return false;
   };
   const onStreamVisibilityResume = () => {
    if (document.visibilityState === 'visible') {
     drainNativeStreamEvents();
    }
   };
   this._activeBgStreams = (this._activeBgStreams || 0) + 1;
   setNativeBackgroundWork(true, 'AI 正在后台思考回答，切回即可查看…');
   document.addEventListener('visibilitychange', onStreamVisibilityResume);
   try {
    if (activeModel?.direct_local) {
     usedDirectEngine = true;
     const uIdx = st.messages.findIndex((m) => m.id === 'temp-u');
     const uMsgId = `local-u-${Date.now()}`;
     if (uIdx >= 0) st.messages[uIdx] = { ...st.messages[uIdx], id: uMsgId, created: new Date().toISOString() };
     const effortId = getRememberedModelEffort(activeModel, curSess?.settings || {});
     const directSess = curSess ? { ...curSess, summary: this._stripPlanSummaryMarker(curSess.summary || '') } : curSess;
     const directRes = await streamDirectChatTurn({
      session: directSess,
      historyMessages: st.messages.slice(0, -1),
      userContent: payload.content || '',
      images: payload.images || [],
      attachments: payload.attachments || [],
      skills: st.pinnedSkills || [],
      quickToggles: payload.quick_toggles || null,
      modelEntry: activeModel,
      tutorName: this.app?.tutorName || 'AI 导师',
      effort: effortId,
      logicChain: st.logicChain,
      signal: ctrl.signal,
      onEvent: handleSseEvent,
     });
     const aiMsgId = `local-a-${Date.now()}`;
     st.messages.push({
      id: aiMsgId,
      role: 'assistant',
      content: directRes.assistantContent,
      created: new Date().toISOString(),
      meta: { sources: directRes.sources, usage: directRes.usage, thinking: directRes.thinking || '' },
     });
     // 自动在手机本地生长关键逻辑链节点（日常闲聊不凭空造节点，保持逻辑画布克制忠实）
     const prevNodes = st.logicChain?.nodes || [];
     const prevEdges = st.logicChain?.edges || [];
     const rawPrompt = String(payload.content || '').trim();
     const isCasualDirect = /(?:你好|您好|嗨|哈喽|hello|hi|hey|早上好|中午好|下午好|晚上好|晚安|在吗|谢谢|感谢|辛苦了|好的|嗯嗯|再见|拜拜|哈哈|天气|午饭|晚饭|吃饭|散步|心情|好累|休息一下|随便聊聊|听歌|电影|咖啡|奶茶|周末)/i.test(rawPrompt);
     const hasStudySignal = /(?:讲讲|讲解|解释|推导|证明|原理|机制|定义|定理|公式|算法|复杂度|数据结构|代码|编程|函数|例题|题目|笔记|总结|逻辑链|脉络|如何实现|怎么算|为什么|区别|联系|复习|测验|练习|debug|报错)/i.test(rawPrompt) || /```(?:stepboard|whiteboard|quiz|lesson|python|javascript|cpp|c|sql)/i.test(String(directRes.cleanAnswer || ''));
     const nodeTitle = rawPrompt.replace(/[\r\n#>*`\[\]]+/g, ' ').trim().slice(0, 22);
     if (nodeTitle && hasStudySignal && !isCasualDirect) {
      const newNid = `nd_${Date.now().toString(36)}`;
      const lastCore = [...prevNodes].reverse().find((n) => n.stage !== 'session_branch');
      const nextNodes = [
       ...prevNodes,
       {
        id: newNid,
        title: nodeTitle,
        summary: String(directRes.cleanAnswer || '').replace(/[\r\n#>*`]+/g, ' ').trim().slice(0, 88),
        stage: prevNodes.length === 0 ? 'core' : 'derive',
        message_id: aiMsgId,
        x: 44,
        y: 28 + prevNodes.length * 138,
       },
      ];
      const nextEdges = lastCore
       ? [...prevEdges, { id: `ed_${lastCore.id}_${newNid}`, from: lastCore.id, to: newNid, label: '递进推导', active: true }]
       : prevEdges;
      st.logicChain = {
       ...(st.logicChain || {}),
       topic: curSess?.title || nodeTitle,
       nodes: nextNodes,
       edges: nextEdges,
       active_lineage_ids: nextNodes.map((n) => n.id),
      };
     }
     st._cachedHistChars = undefined;
     this._saveLocalSessionState(sid);
     turnSucceeded = !streamHadCancelOrErr;
    } else {
     try {
      await api.streamSSE(endpoint, payload, trackedHandleSseEvent, ctrl.signal);
      turnSucceeded = !streamHadCancelOrErr;
     } catch (sseDropErr) {
      const recovered = await resumeBackendRunIfDetached(sseDropErr);
      if (recovered) {
       turnSucceeded = !streamHadCancelOrErr;
      } else {
       throw sseDropErr;
      }
     }
    }
   } catch (err) {
    if (err.name !== 'AbortError') {
     // 若手机端在调用电脑代调模型时遇局域网波动中断，且手机本机已配可用直连模型，自动无感切回手机直连模型完成本轮回答
     const fallbackDirect = !usedDirectEngine && (isNativeMobileShell() || (window.innerWidth || 1280) <= 860) ? getActiveDirectModel() : null;
     if (fallbackDirect && (fallbackDirect.has_key || fallbackDirect.isOnDevice)) {
      try {
       usedDirectEngine = true;
       toast(`电脑连接不稳定，已自动切回手机直连模型（${fallbackDirect.name || fallbackDirect.model}）`, '◎', 3200);
       const uIdx = st.messages.findIndex((m) => m.id === 'temp-u');
       const uMsgId = `local-u-${Date.now()}`;
       if (uIdx >= 0) st.messages[uIdx] = { ...st.messages[uIdx], id: uMsgId, created: new Date().toISOString() };
       const effortId = getRememberedModelEffort(fallbackDirect, curSess?.settings || {});
       const fallbackSess = curSess ? { ...curSess, summary: this._stripPlanSummaryMarker(curSess.summary || '') } : curSess;
       const directRes = await streamDirectChatTurn({
        session: fallbackSess,
        historyMessages: st.messages.slice(0, -1),
        userContent: payload.content || '',
        images: payload.images || [],
        attachments: payload.attachments || [],
        skills: st.pinnedSkills || [],
        quickToggles: payload.quick_toggles || null,
        modelEntry: fallbackDirect,
        tutorName: this.app?.tutorName || 'AI 导师',
        effort: effortId,
        logicChain: st.logicChain,
        signal: ctrl.signal,
        onEvent: handleSseEvent,
       });
       st.messages.push({
        id: `local-a-${Date.now()}`,
        role: 'assistant',
        content: directRes.assistantContent,
        created: new Date().toISOString(),
        meta: { sources: directRes.sources, usage: directRes.usage, thinking: directRes.thinking || '' },
       });
       st._cachedHistChars = undefined;
       this._saveLocalSessionState(sid);
       turnSucceeded = !streamHadCancelOrErr;
       return;
      } catch (fbErr) {
       err = fbErr;
      }
     }
     if (!usedDirectEngine && (err.isOffline || isNativeMobileShell() || String(sid).startsWith('local-'))) {
      st.messages.push({
       id: `local-ai-${Date.now()}`,
       role: 'assistant',
       content: isNativeMobileShell() || (window.innerWidth || 1280) <= 860
        ? '手机上还没配直连模型，也没连上电脑。\n\n选下面任意一种就能马上开始聊：\n\n1. 去 设置 → 手机模型设置，填个千问、百炼、DeepSeek、硅基流动、智谱、Kimi、OpenAI、Claude 或 Gemini 密钥，或者连手机本机离线小模型，不用开电脑也能随时问。\n2. 想同步电脑上的笔记库，或者借电脑编译跑多语言代码，让手机和电脑连同一个 Wi-Fi，去 设置 → 连接电脑与同步 搜一下电脑就行。'
        : '当前还没在这台电脑上配好可用大模型，或本机后台暂未响应。\n\n你可以这样马上开始聊：\n\n1. 打开左侧 设置 → 模型服务，填入 DeepSeek、硅基流动、通义千问、智谱、Kimi、OpenAI、Claude、Gemini 的 API 密钥，或连上这台电脑本地运行的本地模型服务（如 Ollama / LM Studio / llama.cpp / vLLM 等）。\n2. 如果本机后台刚启动，稍等几秒刷新页面就能恢复完整知识库检索和本地代码编译。',
       meta: { offline_guide: true },
      });
      st._cachedHistChars = undefined;
      this._saveLocalSessionState(sid);
     }
     const errMsg = String(err?.message || '请求异常');
     const isQuotaCatch = Boolean(
      String(err?.errorCode || '').toLowerCase().includes('quota') ||
       /额度|配额|quota|rate.?limit|余额不足|达到上限/i.test(errMsg)
     );
     if (isQuotaCatch) {
      rollbackUncommittedQuotaTurn(errMsg);
     }
     toast(errMsg, '△', 3800);
    }
   } finally {
    document.removeEventListener('visibilitychange', onStreamVisibilityResume);
    this._activeBgStreams = Math.max(0, (this._activeBgStreams || 1) - 1);
    if (this._activeBgStreams === 0) {
     setNativeBackgroundWork(false);
    }
    if (flushTimer) {
     clearTimeout(flushTimer);
     flushTimer = 0;
    }
    const streamTraceEl = document.querySelector(`#stream-row-${slotIdx} details.think-trace-box`);
    const keepLastTraceOpen = Boolean(streamTraceEl?.open && streamTraceEl?.dataset?.userToggled === '1');
    const prevInspOpen = this.inspectorOpen;
    const prevInspTab = this.inspectorTab;
    const prevInspDeskCol = this.inspectorDesktopCollapsed;
    st.streaming = null;
    if (!usedDirectEngine && !String(sid).startsWith('local-') && !isMobileUnconfigured()) {
     await this.ensureLoaded(sid, { force: true }).catch(() => {});
     await this.refreshSessions().catch(() => {});
    } else {
     this._saveLocalSessionState(sid);
    }
    // 单轮后端动态挂载的一次性技能（不在用户手动固定 pinnedSkills 中）回复完成后自动撤下，防止跨轮粘在底栏
    if (Array.isArray(st.autoAttachedSkills) && st.autoAttachedSkills.length) {
     const pinnedNow = new Set(st.pinnedSkills || []);
     const autoSet = new Set(st.autoAttachedSkills);
     st.activeSkills = (st.activeSkills || []).filter((x) => {
      const xid = typeof x === 'string' ? x : (x?.id || x?.name || '');
      return xid && (pinnedNow.has(xid) || !autoSet.has(xid));
     });
     st.autoAttachedSkills = [];
     this.syncSkillToolbarUI(sid, slotIdx);
    }
    this.maybeAutoTriggerCodePractice(sid);
    if (turnSucceeded) {
     this.maybeAutoOpenInspector(sid, { prevLastAiId, prevLogicNodeCount });
     playSoundCue('receive');
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'chat_turn', sessionId: sid } }));
     if (streamStagedDraft) {
      window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
     }
    }
    const layoutChanged =
     this.inspectorOpen !== prevInspOpen ||
     this.inspectorTab !== prevInspTab ||
     this.inspectorDesktopCollapsed !== prevInspDeskCol;
    const stillMountedHere =
     this.homeMode === 'chat' &&
     ((slotIdx === 0 && this.activeSid === sid) || (slotIdx === 1 && this.splitSid === sid)) &&
     Boolean(document.getElementById(`msgs-${slotIdx}`));
    if (stillMountedHere && !layoutChanged) {
     const restoreSendBtn = () => {
      const paneEl = document.getElementById(`msgs-${slotIdx}`)?.closest('.chat-pane');
      const stopBtn = paneEl?.querySelector('[data-stop-run]');
      if (!stopBtn) return;
      const nextSendBtn = document.createElement('button');
      nextSendBtn.type = 'button';
      nextSendBtn.className = 'btn primary composer-send-btn';
      nextSendBtn.dataset.sendBtn = String(sid);
      nextSendBtn.title = '发送 (Enter)';
      nextSendBtn.setAttribute('aria-label', '发送');
      nextSendBtn.innerHTML = ICONS.send;
      nextSendBtn.addEventListener('click', () => {
       const inp = document.getElementById(`input-${slotIdx}`);
       const txt = (inp?.value || '').trim();
       const hasUp = (this.slotState(sid).pendingUploads || []).length > 0;
       if (txt || hasUp) {
        this.resetComposerInput(sid, slotIdx);
        this.sendMessage(sid, txt);
       }
      });
      stopBtn.replaceWith(nextSendBtn);
     };
     try {
      // 流式结束后原地更新消息区与发送按钮，彻底避免整页 innerHTML 重绘导致的闪回顶部与打字断焦
      this.mountPaneMessages(sid, slotIdx, { keepLastTraceOpen });
     } catch (mountErr) {
      console.warn('[chat] mountPaneMessages error after stream:', mountErr);
     } finally {
      restoreSendBtn();
     }
     // 同步更新顶部逻辑链节点计数与右侧面板（不销毁聊天滚动容器）
     const focusedSidNow = this.focusedSessionId();
     const logicCntNow = (this.slotState(focusedSidNow)?.logicChain?.nodes || []).filter((n) => n.stage !== 'session_branch').length;
     const inspBtn = document.getElementById('btnToggleInsp');
     if (inspBtn) {
      inspBtn.innerHTML = `${ICONS.drawer}<span>逻辑链</span>${logicCntNow ? `<span class="mono">(${logicCntNow})</span>` : ''}`;
     }
     this.updateComposerContextRing(sid, slotIdx);
     if (this.inspectorOpen && focusedSidNow === sid) {
      this.refreshInspector();
     }
     this.renderSidebarSessions();
    } else {
     this.render();
    }
   }
 }

 maybeAutoOpenInspector(sid, { prevLastAiId = null, prevLogicNodeCount = 0 } = {}) {
  if (this.app?.interactionPrefs?.auto_open_inspector === false) return false;
  if (this._inspManualClosedSids?.has(sid)) return false;
  if (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860) {
   return false;
  }
  const st = this.slotState(sid);
  if (!st || !Array.isArray(st.messages) || !st.messages.length) return false;
  const lastAi = [...st.messages].reverse().find((m) => m.role === 'assistant' && String(m.content || '').trim());
  if (!lastAi) return false;
  if (prevLastAiId && lastAi.id && lastAi.id === prevLastAiId) return false;
  const sources = Array.isArray(lastAi.meta?.sources) ? lastAi.meta.sources : [];
  const logicNodes = (st.logicChain?.nodes || []).filter((n) => n && n.stage !== 'session_branch');
  const hasNewLogic = prevLastAiId ? logicNodes.length > prevLogicNodeCount : logicNodes.length > 0;
  const hasVisualBlock = /```(?:stepboard|whiteboard|mermaid|svg)/i.test(String(lastAi.content || ''));
  if (!sources.length && !hasNewLogic && !hasVisualBlock) return false;
  const wasOpenOnCode = this.inspectorOpen && this.inspectorTab === 'code';
  this.inspectorOpen = true;
  this.inspectorDesktopCollapsed = false;
  this.inspectorMobileCollapsed = false;
  this._inspUserExpanded = true;
  if (sources.length && !hasNewLogic && !hasVisualBlock) {
   this.inspectorTab = 'sources';
  } else if (!wasOpenOnCode) {
   this.inspectorTab = 'logic';
  }
  return true;
 }

 onInteractionPrefsChanged(next = {}) {
  if (next.slash_autocomplete === false) {
   this.root?.querySelectorAll('.slash-popup').forEach((el) => el.classList.add('hidden'));
  }
  if (typeof next.send_on_enter === 'boolean') {
   const isMobHint = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
   const enterHint = isMobHint
    ? next.send_on_enter
      ? '点软键盘发送键发出'
      : '软键盘回车换行，点发送按钮发出'
    : next.send_on_enter
      ? '按 Enter 发送，Shift+Enter 换行'
      : 'Enter 换行，Ctrl/Cmd+Enter 发送';
   this.root?.querySelectorAll('textarea[id^="input-"]').forEach((ta) => {
    ta.setAttribute('enterkeyhint', next.send_on_enter ? 'send' : 'enter');
   });
   this.root?.querySelectorAll('.composer-enter-hint').forEach((el) => {
    el.textContent = enterHint;
   });
  }
  if (next.auto_open_inspector === false && !this._inspUserManualOpen && this.inspectorOpen) {
   this.inspectorOpen = false;
   this.inspectorDesktopCollapsed = true;
   if (this.app?.currentView === 'chat') this.render();
  }
 }

 /* ==================== 统一代码练习器：一面一题翻页 + 题库共享 + 对话写码节点自动弹出 ==================== */
 bindWorkspaceEvents() {
  this.root.querySelector('#btnTopSyncConflicts')?.addEventListener('click', () => {
   this.app.switchView('studio', 'sync', null, { fast: true });
  });
  this.root.querySelector('#btnMobileSb')?.addEventListener('click', () => {
   document.getElementById('sidebar')?.classList.toggle('mobile-open');
  });
  this.root.querySelector('#btnChatExpandSb')?.addEventListener('click', () => {
   if (typeof this.app?._toggleSidebarCollapsed === 'function') {
    this.app._toggleSidebarCollapsed();
   } else {
    document.getElementById('shell')?.classList.toggle('collapsed');
   }
  });

  this.root.querySelector('#btnBackToDaily')?.addEventListener('click', (e) => {
   this.setHomeMode('daily', e, { refreshDaily: true });
  });

  this.root.querySelector('#inspBackdrop')?.addEventListener('click', () => {
   this.closeInspectorAnimated({ markManual: false });
  });

  this.root.querySelectorAll('[data-tab-sid]').forEach((tab) => {
   tab.onclick = async (e) => {
    const closeBtn = e.target.closest('[data-close-tab]');
    if (closeBtn) {
     e.stopPropagation();
     const cid = closeBtn.dataset.closeTab;
     this.openTabs = this.openTabs.filter((x) => x !== cid);
     if (this.splitSid === cid) this.splitSid = null;
     if (this.activeSid === cid) this.activeSid = this.openTabs[0] || this.sessions[0]?.id;
     await this.ensureLoaded(this.activeSid);
     this.render();
     return;
    }
    await this.selectSession(tab.dataset.tabSid);
   };
   tab.ondblclick = () => {
    const s = this.getSession(tab.dataset.tabSid);
    if (s) this.openRenameSessionModal(s);
   };
  });

  this.root.querySelector('#btnTabAdd')?.addEventListener('click', () => this.createNewSession('chat'));
  // 确保当前激活会话标签仅在横向标签条内部滚入可视区，绝不调用 scrollIntoView 引发外层舞台纵向偏移
  const tabsBar = this.root.querySelector('#chatTabsScroll');
  const activeTabEl = tabsBar?.querySelector('.sess-tab.active');
  if (tabsBar && activeTabEl) {
   requestAnimationFrame(() => {
    try {
     const left = activeTabEl.offsetLeft;
     const right = left + activeTabEl.offsetWidth;
     if (left < tabsBar.scrollLeft) tabsBar.scrollLeft = Math.max(0, left - 8);
     else if (right > tabsBar.scrollLeft + tabsBar.clientWidth) tabsBar.scrollLeft = right - tabsBar.clientWidth + 8;
    } catch {}
   });
  }
  this.root.querySelector('#btnTabOverflow')?.addEventListener('click', (ev) => {
   const opts = this.openTabs
    .map((tid) => {
     const s = this.getSession(tid);
     if (!s) return null;
     const m = MODE_MAP[s.mode] || MODE_MAP.chat;
     return {
      value: tid,
      icon: m.icon || ICONS.modeChat,
      label: s.title || '新对话',
      sub: m.label || '对话',
     };
    })
    .filter(Boolean);
   openPopover(
    ev.currentTarget,
    opts,
    this.focusedSessionId(),
    async (tid) => {
     await this.selectSession(tid);
    },
    { headerTitle: `已打开的会话 (${opts.length})`, width: 256 }
   );
  });

  this.root.querySelector('#btnTopNewSessFile')?.addEventListener('click', () => {
   const fSid = this.focusedSessionId();
   if (fSid) this.openCreateSessionFileModal(fSid);
  });
  this.root.querySelector('#chatMobTitle')?.addEventListener('click', () => {
   const cur = this.getSession(this.activeSid);
   if (cur) this.openRenameSessionModal(cur);
  });

  this.root.querySelector('#btnChatMobMore')?.addEventListener('click', (ev) => {
   const mobMoreBtn = ev.currentTarget;
   const fSid = this.focusedSessionId();
   openPopover(
    mobMoreBtn,
    [
     { value: 'logic', icon: ICONS.drawer, label: this.inspectorOpen && this.inspectorTab === 'logic' ? '收起逻辑链画布' : '查看逻辑链画布' },
     { value: 'summarize', icon: ICONS.archive, label: '整理并存成笔记' },
     { value: 'code', icon: ICONS.code, label: '代码练习板' },
     { value: 'kb', icon: ICONS.kb, label: '参考资料库' },
     { value: 'new_chat', icon: ICONS.plus, label: '新开一段对话' },
     { value: 'incognito', icon: ICONS.incognito, label: '临时无痕对话' },
     { value: 'daily', icon: ICONS.navHome, label: '回到今日学习总览' },
    ],
    '',
    async (val) => {
     if (val === 'logic') {
      const isClosing = Boolean(document.getElementById('chatInspector')?.classList.contains('is-closing'));
      const wasLogic = this.inspectorOpen && this.inspectorTab === 'logic' && !isClosing;
      if (wasLogic) {
       this.closeInspectorAnimated({ markManual: true });
      } else {
       this._inspAnimSeq = (this._inspAnimSeq || 0) + 1;
       try { this._inspCloseAnim?.cancel?.(); } catch {}
       this._inspCloseAnim = null;
       const wasOpen = this.inspectorOpen && !isClosing;
       this.inspectorMobileCollapsed = false;
       if (!Number.isFinite(this.inspectorMobileHeightVh) || this.inspectorMobileHeightVh < 44 || (this.inspectorMobileHeightVh > 66 && this.inspectorMobileHeightVh < 90)) {
        this.inspectorMobileHeightVh = 54;
       }
       this.inspectorTab = 'logic';
       this.inspectorOpen = true;
       if (!wasOpen) this._pendingInspectorEnterAnim = true;
       this.render();
      }
     } else if (val === 'summarize' && fSid) {
      this.openSummarizeChoicePopover(mobMoreBtn, fSid);
     } else if (val === 'code') {
      this.inspectorMobileCollapsed = false;
      this.openCodePracticeDeck();
     } else if (val === 'kb') {
      this.app?.switchView?.('studio', 'kb');
     } else if (val === 'new_chat') {
      await this.createNewSession('chat', '', '');
     } else if (val === 'incognito') {
      await this.createNewSession('chat', '', '', null, { incognito: true });
     } else if (val === 'daily') {
      await this.setHomeMode('daily', null, { refreshDaily: true });
     }
    },
    { width: 224, compact: true }
   );
  });

  this.root.querySelector('#btnChatTopMore')?.addEventListener('click', (ev) => {
   const fSid = this.focusedSessionId();
   const fSess = fSid ? this.getSession(fSid) : null;
   const fSt = fSid ? this.slotState(fSid) : null;
   const fileCnt = fSid ? this.getSessionFiles(fSid).length : 0;
   const cCnt = getPendingSyncConflicts().length;
   const items = [
    {
     value: 'new_file',
     icon: ICONS.filePlus,
     label: fileCnt ? `新建会话文件 (${fileCnt})` : '新建会话文件',
     sub: '在当前会话下新建附属文档并归档至左侧会话树',
    },
    {
     value: 'solver',
     icon: ICONS.branch,
     label: '开启解题分支',
     sub: '独立子会话完成复杂推导，不打乱主线',
    },
    {
     value: 'feynman_oral',
     icon: ICONS.oralRecall,
     label: '费曼口语复述体检',
     sub: '三栏检验已讲清、遗漏卡与引导追问',
    },
    {
     value: 'visuals_cfg',
     icon: ICONS.image,
     label: '图解与教学风格设置',
     sub: '统一配置图解丰富度、分步白板与事例实图',
    },
   ];
   if (cCnt > 0) {
    items.push({
     value: 'conflicts',
     icon: ICONS.alert,
     label: `待确认同步冲突 (${cCnt})`,
     sub: '前往多端同步中心逐项确认冲突副本',
    });
   }
   openPopover(
    ev.currentTarget,
    items,
    '',
    (val) => {
     if (val === 'new_file' && fSid) {
      this.openCreateSessionFileModal(fSid);
     } else if (val === 'solver' && fSid) {
      openModal({
       title: '开启独立解题分支',
       width: 520,
       bodyHTML: `<p class="tiny" style="margin:0 0 8px;line-height:1.6">${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '将在独立子会话中执行推导或验算，完成后把精炼结论带回当前对话，也可以随时点开查看完整草稿。' : '将在独立子会话中执行推导或验算，完成后把精炼结论带回当前对话，你也可以双栏点开查看完整草稿。'}</p>
        <textarea class="textarea" id="subTaskInput" rows="3" placeholder="输入需要单独推导或验算的题目…"></textarea>`,
       footHTML: `<button type="button" class="btn primary" id="runSubBtn">启动解题分支</button>`,
       onMount: (mRoot, close) => {
        mRoot.querySelector('#runSubBtn').onclick = async () => {
         const tVal = mRoot.querySelector('#subTaskInput').value.trim();
         close();
         if (tVal) {
          await this.sendMessage(fSid, `/tool delegate_subsession ${JSON.stringify({ role: 'solver', task: tVal })}`);
         }
        };
       },
      });
     } else if (val === 'feynman_oral') {
      const refTxt = (fSt?.messages || []).map((m) => m.content || '').join('\n').slice(-2600);
      openFeynmanOralRecallModal({ app: this.app, topic: fSess?.title || '当前对话主题', referenceText: refTxt });
     } else if (val === 'visuals_cfg') {
      if (typeof this.app?.openStudioOverlay === 'function' && (window.innerWidth || 1280) > 860) {
       this.app.openStudioOverlay('custom_visuals');
      } else {
       this.app.switchView('studio', 'custom_visuals');
      }
     } else if (val === 'conflicts') {
      this.app.switchView('studio', 'sync', null, { fast: true });
     }
    },
    { headerTitle: '会话工具', width: 280 }
   );
  });
  this.root.querySelectorAll('[data-open-sess-file]').forEach((btn) => {
   btn.addEventListener('click', () => {
    this.openSessionFileEditorModal(btn.dataset.sid, btn.dataset.openSessFile);
   });
  });
  this.root.querySelectorAll('[data-new-sess-file]').forEach((btn) => {
   btn.addEventListener('click', () => {
    this.openCreateSessionFileModal(btn.dataset.newSessFile);
   });
  });

  this.root.querySelector('#btnTopSummarize')?.addEventListener('click', (ev) => {
   const fSid = this.focusedSessionId();
   if (!fSid) return;
   this.openSummarizeChoicePopover(ev.currentTarget, fSid);
  });

  this.root.querySelector('#btnToggleSplit')?.addEventListener('click', async () => {
   if ((window.innerWidth || 1280) <= 860) {
    this.splitSid = null;
    return;
   }
   if (this.splitSid) {
    this.splitSid = null;
    this.focusedSlot = 0;
    this.render();
   } else {
    await this.openInSplit(this.activeSid);
   }
  });

  this.root.querySelector('#btnToggleCodeWs')?.addEventListener('click', () => {
   const curSid = this.focusedSessionId();
   if (!this._inspManualClosedSids) this._inspManualClosedSids = new Set();
   const isClosing = Boolean(document.getElementById('chatInspector')?.classList.contains('is-closing'));
   if (this.inspectorOpen && this.inspectorTab === 'code' && !isClosing) {
    this.closeInspectorAnimated({ markManual: true });
   } else {
    this._inspAnimSeq = (this._inspAnimSeq || 0) + 1;
    try { this._inspCloseAnim?.cancel?.(); } catch {}
    this._inspCloseAnim = null;
    this._inspUserManualOpen = true;
    this._codeWsManualClosed = false;
    if (curSid) this._inspManualClosedSids.delete(curSid);
    this.openCodePracticeDeck();
   }
  });

  this.root.querySelector('#btnToggleInsp')?.addEventListener('click', () => {
   const curSid = this.focusedSessionId();
   if (!this._inspManualClosedSids) this._inspManualClosedSids = new Set();
   const isClosing = Boolean(document.getElementById('chatInspector')?.classList.contains('is-closing'));
   if (this.inspectorOpen && this.inspectorTab === 'logic' && !this.inspectorDesktopCollapsed && !isClosing) {
    this.closeInspectorAnimated({ markManual: true });
    return;
   }
   this._inspAnimSeq = (this._inspAnimSeq || 0) + 1;
   try { this._inspCloseAnim?.cancel?.(); } catch {}
   this._inspCloseAnim = null;
   const wasOpen = this.inspectorOpen && !isClosing;
   this.inspectorOpen = true;
   this.inspectorDesktopCollapsed = false;
   this.inspectorMobileCollapsed = false;
   if (!Number.isFinite(this.inspectorMobileHeightVh) || this.inspectorMobileHeightVh < 44 || (this.inspectorMobileHeightVh > 66 && this.inspectorMobileHeightVh < 90)) {
    this.inspectorMobileHeightVh = 54;
   }
   this._inspUserExpanded = true;
   this._inspUserManualOpen = true;
   if (curSid) this._inspManualClosedSids.delete(curSid);
   this.inspectorTab = 'logic';
   if (!wasOpen) this._pendingInspectorEnterAnim = true;
   this.render();
  });

  this.bindInspectorEvents();

  // 单一事件委托响应 [data-open-sub]（流式输出动态刷 traceHost 与静态消息均零失效）
  const wsEl = this.root.querySelector('.chat-workspace');
  if (wsEl) {
   wsEl.addEventListener('click', (e) => {
    const subBtn = e.target instanceof Element ? e.target.closest('[data-open-sub]') : null;
    if (!subBtn) return;
    e.preventDefault();
    e.stopPropagation();
    const childId = subBtn.getAttribute('data-open-sub') || '';
    if (childId) this.openSubSessionInSplit(childId, e);
   });
  }

  // 实时同步底部悬浮输入舱高度到 --kw-composer-h，动态抬高消息区底部净空与 mask 渐隐边界（保留底部悬浮渐变透明美学）
  if (Array.isArray(this._composerResizeObservers)) {
   this._composerResizeObservers.forEach((ro) => {
    try { ro.disconnect(); } catch {}
   });
  }
  this._composerResizeObservers = [];

  // 每个会话面板独立绑定控件
  this.root.querySelectorAll('.chat-pane[data-pane-sid]').forEach((pane) => {
   const dockEl = pane.querySelector('.composer-dock');
   if (dockEl) {
    const syncDockHeight = () => {
     const h = Math.ceil(dockEl.offsetHeight || 0);
     if (h > 40) pane.style.setProperty('--kw-composer-h', `${h}px`);
    };
    syncDockHeight();
    if (typeof ResizeObserver !== 'undefined') {
     const ro = new ResizeObserver(syncDockHeight);
     ro.observe(dockEl);
     this._composerResizeObservers.push(ro);
    }
   }
   const sid = pane.dataset.paneSid;
   const slot = Number(pane.dataset.slot);
   const s = this.getSession(sid);
   if (!s) return;
   const st = this.slotState(sid);
   this._bindPlanStateBar(pane, sid);

   // 流式输出自由向上滚动检测：仅在确实滚离底部（>80px）时才浮现“回到最新生成”胶囊，避免贴底轻触误触发遮挡末行
   const scrollEl = pane.querySelector(`#scroll-${slot}`);
   const bottomPill = pane.querySelector(`#scrollBottomBtn-${slot}`);
   if (scrollEl) {
    const distFromBottom = () => Math.max(0, scrollEl.scrollHeight - scrollEl.scrollTop - scrollEl.clientHeight);
    scrollEl.addEventListener(
     'wheel',
     (e) => {
      if (e.deltaY < -2 && distFromBottom() > 80) {
       st.userScrolledUp = true;
       bottomPill?.classList.remove('hidden');
      }
     },
     { passive: true }
    );
    let touchLastY = null;
    scrollEl.addEventListener(
     'touchstart',
     (e) => {
      touchLastY = e.touches?.[0]?.clientY ?? null;
     },
     { passive: true }
    );
    scrollEl.addEventListener(
     'touchmove',
     (e) => {
      const cy = e.touches?.[0]?.clientY;
      if (touchLastY !== null && cy !== undefined && cy - touchLastY > 10 && distFromBottom() > 80) {
       st.userScrolledUp = true;
       bottomPill?.classList.remove('hidden');
      }
      if (cy !== undefined) touchLastY = cy;
     },
     { passive: true }
    );
    scrollEl.addEventListener(
     'scroll',
     () => {
      if (performance.now() < (st._progScrollUntil || 0)) return;
      const dist = distFromBottom();
      if (dist > 88) {
       st.userScrolledUp = true;
       bottomPill?.classList.remove('hidden');
      } else if (dist <= 56) {
       st.userScrolledUp = false;
       bottomPill?.classList.add('hidden');
      }
     },
     { passive: true }
    );
   }
   bottomPill?.addEventListener('click', () => {
    this.scrollToBottomIfPinned(scrollEl, st, slot, true);
   });

   pane.addEventListener('pointerdown', () => {
    if (this.focusedSlot !== slot) {
     this.focusedSlot = slot;
     this.root.querySelectorAll('.chat-pane').forEach((p, idx) => {
      p.classList.toggle('focused-pane', idx === slot);
      const badge = p.querySelector('header.chat-header > .chip');
      if (badge) badge.classList.toggle('accent', idx === slot);
     });
     this.refreshInspector();
    }
   });

   // 重命名标题
   pane.querySelector('[data-edit-title]')?.addEventListener('click', () => this.openRenameSessionModal(s));

   // 思考程度与上下文窗口双滑块胶囊点击
   pane.querySelector('[data-effort-pill]')?.addEventListener('click', (e) => {
    openReasoningAndContextPopover({ anchorBtn: e.currentTarget, chat: this, sid: s?.id || sid, slotIdx: slot });
   });

   // 输入框正上方胶囊下拉选择器（模型选择、学习模式、知识库）
   pane.querySelectorAll('[data-pop]').forEach((btn) => {
    btn.onclick = () => {
     const kind = btn.dataset.pop;
     if (kind === 'mode') {
      openPopover(
       btn,
       MATH_META.modes,
       s.mode,
       async (val) => {
        s.mode = val;
        this._persistOfflineSessionsCache();
        const curSid = s.id || sid;
        if (!String(curSid).startsWith('local-') && !isMobileUnconfigured()) {
         const u = await api.put(`/api/chat/sessions/${curSid}`, { mode: val }).catch(() => null);
         if (u) Object.assign(s, u);
        }
        this.render();
        this.renderSidebarSessions();
       },
       { preferTop: true, headerTitle: '选择学习与对话模式', width: 312 }
      );
     } else if (kind === 'model') {
      const { routedId, routedModel, explicitModel, allModels } = this.resolveSessionModel(s);
      const realModels = (allModels || this.meta.models).filter((m) => m.id !== 'mock' && m.enabled !== 0);
      const mockModel = (allModels || this.meta.models).find((m) => m.id === 'mock');

      const cleanLabel = (raw) =>
       String(raw || '')
        .replace(/\s*[\(（]\s*(?:Token\s*Plan|按量接口|均衡主力|主力模型|极速轻量|极速直出|深度思考|轻量极速|主力|极速|轻量)\s*[\)）]/gi, '')
        .trim();

      const preferDirect = isMobileUnconfigured() || isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
      const seenKeys = new Set();
      const seenNameModel = new Set();
      const rawCandidates = [];
      const orderedReal = [...realModels]
       .filter((m) => String(m.model || '').trim().toLowerCase() !== 'auto')
       .sort((a, b) => {
        if (a.id === explicitModel?.id) return -1;
        if (b.id === explicitModel?.id) return 1;
        // 手机端去重前必须让手机本机直连模型排在电脑同款模型前面，防止手机直连项被电脑同款模型吞掉
        if (preferDirect && Boolean(a.direct_local) !== Boolean(b.direct_local)) {
         return a.direct_local ? -1 : 1;
        }
        if (a.id === routedId) return -1;
        if (b.id === routedId) return 1;
        if (Boolean(a.direct_local) !== Boolean(b.direct_local)) {
         return a.direct_local ? (preferDirect ? -1 : 1) : (preferDirect ? 1 : -1);
        }
        return 0;
       });
      for (const m of orderedReal) {
       const normUrl = (m.base_url || '').replace(/\/+$/, '').replace(/\/v1beta\/openai$/i, '/v1beta').toLowerCase();
       const protoNorm = (m.provider || 'openai').toLowerCase() === 'gemini' ? 'openai' : (m.provider || 'openai').toLowerCase();
       const modelNorm = (m.model || '').trim().toLowerCase();
       const crossScopeSig = `${protoNorm}|${normUrl}|${modelNorm}`;
       const lbl = cleanLabel(m.name || m.model);
       const nameAndModelKey = `${lbl.toLowerCase()}|${modelNorm}`;
       if ((seenKeys.has(crossScopeSig) || seenNameModel.has(nameAndModelKey)) && m.id !== explicitModel?.id) continue;
       seenKeys.add(crossScopeSig);
       seenNameModel.add(nameAndModelKey);
       rawCandidates.push({ ...m, _baseLbl: lbl || m.model });
      }
      const labelCounts = new Map();
      for (const m of rawCandidates) {
       const k = String(m._baseLbl || '').toLowerCase();
       labelCounts.set(k, (labelCounts.get(k) || 0) + 1);
      }
      const cleanModels = rawCandidates.map((m) => {
       const k = String(m._baseLbl || '').toLowerCase();
       const dupTitle = (labelCounts.get(k) || 0) > 1 && m.model && !k.includes(String(m.model).toLowerCase());
       return { ...m, _cleanName: dupTitle ? `${m._baseLbl} · ${m.model}` : m._baseLbl };
      });

      const routedCleanName = cleanLabel(routedModel?.name || routedModel?.model || '默认模型');
      const opts = [
       {
        value: '__auto__',
        icon: ICONS.modelAuto,
        label: '跟随默认模型',
        badge: '推荐',
        sub: `当前默认：${routedCleanName}`,
       },
       ...cleanModels.map((m) => {
        const isMobUi = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
        const badge = m.direct_local
         ? m.isOnDevice
           ? isMobUi
             ? '手机端侧离线'
             : '本机离线'
           : isMobUi
             ? m.id === routedId ? '手机直连 · 默认' : '手机直连'
             : m.id === routedId ? '本机直连 · 默认' : '本机直连'
         : isMobUi
           ? m.id === routedId ? '电脑兜底 · 默认' : '电脑代调'
           : m.id === routedId
             ? '默认'
             : '';
        const ctxK = formatCtxShort(m.context_window || 64000);
        const routeHint = isMobUi ? (m.direct_local ? ' · 手机直接请求低延迟' : ' · 手机未配，经已连电脑调用') : '';
        return {
         value: m.id,
         icon: ICONS.model,
         label: m._cleanName,
         badge,
         sub: `${m.model} · ${ctxK}${routeHint}`,
        };
       }),
      ];
      if (mockModel) {
       opts.push({
        value: 'mock',
        icon: ICONS.modelLocal,
        label: mockModel.name || '离线演示模型',
        sub: '无网络演示与教学组件预览',
       });
      }

      const curVal = explicitModel ? explicitModel.id : '__auto__';
      const applySessionModelChoice = async (val, displayLabel = '') => {
       // 严格仅修改当前会话 s.model_id，绝不写回全局默认；新会话继续使用全局默认
       const nextModelId = val === '__auto__' ? '' : val;
       let nextTargetModel =
        (nextModelId ? (allModels || this.meta.models).find((x) => x.id === nextModelId) : routedModel) || routedModel;
       if (!nextTargetModel && nextModelId.startsWith('prov:')) {
        const [pid, mid] = nextModelId.slice(5).split('::');
        nextTargetModel = buildAdhocSessionModel(pid, mid) || routedModel;
       }
       const rememberedEffort = getRememberedModelEffort(nextTargetModel, {});
       const nextCtxWin = getRememberedModelContextWindow(nextTargetModel, {});
       const mergedSettings = {
        ...(s.settings || {}),
        reasoning_effort: rememberedEffort,
        context_window: nextCtxWin,
        context_budget: Math.round(nextCtxWin * 0.65),
       };
       s.model_id = nextModelId || null;
       s.settings = mergedSettings;
       if (st.contextUsage) st.contextUsage.window_limit = nextCtxWin;
       if (s.meta?.context_usage) s.meta.context_usage.window_limit = nextCtxWin;
       this._persistOfflineSessionsCache();
       const liveSid = s?.id || sid;
       if (!String(liveSid).startsWith('local-') && !isMobileUnconfigured() && !nextTargetModel?.direct_local) {
        const u = await api.put(`/api/chat/sessions/${liveSid}`, { model_id: nextModelId, settings: mergedSettings }).catch(() => null);
        if (u) Object.assign(s, u);
       }
       const isMobPick = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
       toast(
        val === '__auto__'
         ? isMobPick
           ? `这轮对话已改回手机默认模型：${routedModel.name}`
           : `当前会话已恢复跟随全局默认：${routedModel.name}`
         : isMobPick
           ? `这轮对话已换成 ${displayLabel || nextTargetModel?.name || val}（不改默认模型）`
           : `当前会话已切换模型：${displayLabel || nextTargetModel?.name || val}（不影响全局默认）`,
        '✓'
       );
       this.render();
      };

      const isNarrow = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
      const configuredProvs = listDirectProviders().filter((p) => p.has_key);

      if (isNarrow || configuredProvs.length > 0) {
       // 窄屏采用不遮挡全屏的底部 Bottom Sheet；桌面端简洁弹窗，同时支持目录外模型 ID 本会话直发
       document.getElementById('kwChatModelSheetOv')?.remove();
       const ov = document.createElement('div');
       ov.id = 'kwChatModelSheetOv';
       ov.className = 'kw-model-picker-overlay';
       ov.innerHTML = `
        <div class="kw-model-picker-sheet kw-chat-model-sheet" role="dialog" aria-modal="true" aria-label="${isNarrow ? '换个模型接着聊' : '切换当前会话模型'}">
         <div class="kw-mp-head">
          <div>
           <b style="font-size:15px">${isNarrow ? '换个模型接着聊' : '切换当前会话模型'}</b>
           <div class="tiny" style="margin-top:2px">${isNarrow ? '只改当前这轮对话，不会改动你设的手机默认模型。' : '仅对当前对话生效，不改变全局默认模型。'}</div>
          </div>
          <button type="button" class="icon-btn" id="btnCmsClose" aria-label="关闭">×</button>
         </div>
         <div class="kw-mp-list" style="max-height:46dvh">
          ${opts
           .map(
            (o) => `<button type="button" class="kw-cms-item ${o.value === curVal ? 'is-on' : ''}" data-cms-val="${esc(o.value)}" data-cms-lbl="${esc(o.label)}">
             <span class="kw-cms-ico">${o.icon || ''}</span>
             <span class="kw-cms-main">
              <b>${esc(o.label)}</b>
              <span class="tiny">${esc(o.sub || '')}</span>
             </span>
             ${o.badge ? `<span class="chip">${esc(o.badge)}</span>` : ''}
             ${o.value === curVal ? `<span class="p-active-dot" aria-hidden="true"></span>` : ''}
            </button>`
           )
           .join('')}
         </div>
         ${
          configuredProvs.length
           ? `<div class="kw-cms-adhoc">
               <div class="tiny" style="margin-bottom:5px">${isNarrow ? '或者临时填个模型 ID 只在这轮对话用：' : '或输入目录外模型 ID 仅用于当前会话：'}</div>
               <div style="display:flex;gap:6px;flex-wrap:wrap">
                <select class="input" id="cmsAdhocProv" style="flex:0 1 130px;height:32px;font-size:12px">
                 ${configuredProvs.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('')}
                </select>
                <input class="input mono" id="cmsAdhocMid" placeholder="输入模型 ID…" style="flex:1 1 120px;height:32px;font-size:12px">
                <button type="button" class="btn sm primary" id="btnCmsAdhocUse">${isNarrow ? '换这个' : '使用'}</button>
               </div>
              </div>`
           : ''
         }
         <div class="kw-mp-foot">
          <button type="button" class="btn sm ghost" id="btnCmsGoModels">${isNarrow ? '+ 去配手机模型 / 拉取新模型' : '+ 配置提供商 / 获取可用模型'}</button>
          <button type="button" class="btn sm" id="btnCmsCancel">关闭</button>
         </div>
        </div>
       `;
       document.body.appendChild(ov);
       enhanceSelects(ov);
       const closeSheet = () => {
        if (ov.classList.contains('is-closing')) return;
        if (isReducedMotion()) {
         ov.remove();
         return;
        }
        ov.classList.add('is-closing');
        setTimeout(() => ov.remove(), scaledMs(200));
       };
       ov.addEventListener('click', (ev) => { if (ev.target === ov) closeSheet(); });
       ov.querySelector('#btnCmsClose').onclick = closeSheet;
       ov.querySelector('#btnCmsCancel').onclick = closeSheet;
       ov.querySelector('#btnCmsGoModels').onclick = () => {
        closeSheet();
        this.app.switchView('studio', 'models');
       };
       ov.querySelectorAll('[data-cms-val]').forEach((itemBtn) => {
        itemBtn.onclick = async () => {
         closeSheet();
         await applySessionModelChoice(itemBtn.dataset.cmsVal, itemBtn.dataset.cmsLbl);
        };
       });
       ov.querySelector('#btnCmsAdhocUse')?.addEventListener('click', async () => {
        const pid = ov.querySelector('#cmsAdhocProv')?.value || '';
        const mid = (ov.querySelector('#cmsAdhocMid')?.value || '').trim();
        if (!pid || !mid) {
         toast('请输入要直发的模型 ID', '△');
         return;
        }
        closeSheet();
        await applySessionModelChoice(`prov:${pid}::${mid}`, mid);
       });
       return;
      }

      openPopover(
       btn,
       opts,
       curVal,
       async (val, chosenOpt) => {
        await applySessionModelChoice(val, chosenOpt?.label || val);
       },
       {
        preferTop: true,
        headerTitle: '选择当前对话模型（仅本会话生效）',
        width: 318,
        footerAction: {
         label: '+ 配置提供商与获取可用模型',
         icon: ICONS.tune,
         onClick: () => this.app.switchView('studio', 'models'),
        },
       }
      );
     } else if (kind === 'kb') {
      this.openKbMountPopover(btn, s?.id || sid, slot);
     }
    };
   });

   pane.querySelector('[data-open-tune]')?.addEventListener('click', () => this.openTeachingTuneModal(s?.id || sid));
   pane.querySelector('[data-switch-split-pane]')?.addEventListener('click', (e) => {
    const targetSlot = Number(e.currentTarget.dataset.switchSplitPane || 0);
    const liveSid = s?.id || sid;
    const items = (this.sessions || []).map((sess) => ({
     value: sess.id,
     label: sess.title || '新对话',
     sub: MODE_MAP[sess.mode]?.label || '自由问答',
    }));
    items.push({
     value: '__new_split__',
     label: '+ 新建独立对照会话',
     sub: '开一路空白新对话放在此栏',
    });
    openPopover(
     e.currentTarget,
     items,
     liveSid,
     async (pickedVal) => {
      if (pickedVal === '__new_split__') {
       await this.createNewSession('chat', '', '并排对照会话', null, { targetSlot });
       return;
      }
      await this.selectSession(pickedVal, null, { targetSlot });
     },
     { headerTitle: '选择此栏要并排对照的会话', width: 268 }
    );
   });
   pane.querySelector('[data-fork-here]')?.addEventListener('click', (ev) => this.forkSession(s?.id || sid, null, ev.currentTarget));
   pane.querySelector('[data-clarify-gen]')?.addEventListener('click', () => this.openSummaryModal(s?.id || sid));
   pane.querySelector('[data-return-prereq-main]')?.addEventListener('click', async (ev) => {
    const retSid = ev.currentTarget.dataset.returnPrereqMain;
    const missingName = String(s?.meta?.prereq_missing || '').trim();
    const retSess = retSid ? this.getSession(retSid) : null;
    if (retSid && retSess) {
     if (missingName) {
      const prevDone = Array.isArray(retSess.meta?.completed_prereqs) ? retSess.meta.completed_prereqs : [];
      const hasAlready = prevDone.some((x) => String(x || '').trim().toLowerCase() === missingName.toLowerCase());
      if (!hasAlready) {
       const nextMeta = { ...(retSess.meta || {}), completed_prereqs: [...prevDone, missingName] };
       retSess.meta = nextMeta;
       if (!String(retSid).startsWith('local-') && !isMobileUnconfigured()) {
        await api.put(`/api/chat/sessions/${encodeURIComponent(retSid)}`, { meta: nextMeta }).catch(() => {});
       } else {
        this._persistOfflineSessionsCache();
       }
      }
     }
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'prereq_done' } }));
     await this.selectSession(retSid);
     toast('前置巩固完成，已回到主线继续学习', '✓');
    } else {
     toast('原主线会话已不在列表中', '△');
    }
   });
   pane.querySelector('[data-exit-incognito]')?.addEventListener('click', async (ev) => {
    const targetSid = s?.id || ev.currentTarget.dataset.exitIncognito || sid;
    const curSt = this.cache.get(targetSid);
    if (curSt?.streaming?.ctrl) {
     try {
      curSt.streaming.ctrl.abort();
     } catch {}
    }
    await this.deleteSession(targetSid, { toastText: '已清空并退出临时无痕对话' });
   });
   pane.querySelector('[data-end-summarize]')?.addEventListener('click', (ev) => {
    this.openSummarizeChoicePopover(ev.currentTarget, s?.id || sid);
   });

   // 快捷提示与解题分支委派
   pane.querySelectorAll('[data-quick]').forEach((b) => {
    b.onclick = () => this.sendMessage(s?.id || sid, b.dataset.quick);
   });
   pane.querySelectorAll('[data-subagent]').forEach((b) => {
    b.onclick = () => {
     const role = b.dataset.subagent;
     openModal({
      title: `开启独立解题分支`,
      width: 520,
      bodyHTML: `<p class="tiny" style="margin:0 0 8px;line-height:1.6">${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '将在独立子会话中执行推导或验算，完成后把精炼结论带回当前对话，也可以随时点开查看完整草稿。' : '将在独立子会话中执行推导或验算，完成后把精炼结论带回当前对话，你也可以双栏点开查看完整草稿。'}</p>
       <textarea class="textarea" id="subTaskInput" rows="3" placeholder="输入需要单独推导或验算的题目，例如：求定积分 integrate(sin(3*x)*cos(5*x), (x, -pi, pi)) 并说明对称性"></textarea>`,
      footHTML: `<button type="button" class="btn primary" id="runSubBtn">启动解题分支</button>`,
      onMount: (mRoot, close) => {
       mRoot.querySelector('#runSubBtn').onclick = async () => {
        const t = mRoot.querySelector('#subTaskInput').value.trim();
        close();
        if (t) {
         await this.sendMessage(s?.id || sid, `/tool delegate_subsession ${JSON.stringify({ role, task: t })}`);
        }
       };
      },
     });
    };
   });

      // 输入框、拍照/文件上传、粘贴图片、拖拽上传、斜杠命令菜单、发送与停止
   const input = pane.querySelector(`#input-${slot}`);
   const slashEl = pane.querySelector(`#slash-${slot}`);
   const cbox = pane.querySelector(`#cbox-${slot}`);
   const photoInp = pane.querySelector(`#photo-inp-${slot}`);
   const galleryInp = pane.querySelector(`#gallery-inp-${slot}`);
   const fileInp = pane.querySelector(`#file-inp-${slot}`);
   this.renderPendingUploads(sid, slot);

   pane.querySelector(`[data-pick-photo="${slot}"]`)?.addEventListener('click', () => photoInp?.click());
   pane.querySelector(`[data-composer-voice="${slot}"]`)?.addEventListener('click', (ev) => {
    try {
     Promise.resolve(
      toggleLiveVoiceDictation({
       buttonEl: ev.currentTarget,
       targetInputEl: input,
       hotwords: [s?.title || '', this.app?.userMajor || ''].filter(Boolean).join(' '),
      })
     ).catch((err) => {
      if (/not-allowed|permission|denied/i.test(String(err?.message || err || ''))) {
       toast('请先在浏览器/系统里开启麦克风权限', '△', 3600);
      }
     });
    } catch (err) {
     if (/not-allowed|permission|denied/i.test(String(err?.message || err || ''))) {
      toast('请先在浏览器/系统里开启麦克风权限', '△', 3600);
     }
    }
   });
   pane.querySelectorAll('[data-dismiss-skill]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
     e.stopPropagation();
     const curSid = s?.id || sid;
     const curSt = this.slotState(curSid);
     const rmId = btn.dataset.dismissSkill;
     curSt.pinnedSkills = (curSt.pinnedSkills || []).filter((x) => x !== rmId);
     curSt.activeSkills = (curSt.activeSkills || []).filter((x) => (x?.id || x?.name) !== rmId);
     this.syncSkillToolbarUI(curSid, slot);
    });
   });

   // 显眼一键「分步白板」技能开关（始终读取最新 s.id，避免新会话 local->UUID 同步后丢状态）
   pane.querySelectorAll(`[data-toggle-skill][data-skill-slot="${slot}"]`).forEach((btn) => {
    btn.addEventListener('click', (e) => {
     e.stopPropagation();
     const skId = btn.dataset.toggleSkill;
     if (!skId) return;
     const curSid = s?.id || sid;
     const curSt = this.slotState(curSid);
     const cur = new Set(curSt.pinnedSkills || []);
     let turnedOn = false;
     if (cur.has(skId)) {
      cur.delete(skId);
      curSt.activeSkills = (curSt.activeSkills || []).filter((x) => (x?.id || x?.name) !== skId);
     } else {
      cur.add(skId);
      turnedOn = true;
     }
     curSt.pinnedSkills = Array.from(cur);
     this.syncSkillToolbarUI(curSid, slot);
     if (skId === 'visual') {
      toast(turnedOn ? '已开启“分步白板”：本轮将边讲边画互动图解' : '已关闭“分步白板”', turnedOn ? '✓' : '◎', 2200);
     }
    });
   });

   // 快捷学习开关：「引导学」与「配事例图」（通过 quick_toggles 透传给后端）
   pane.querySelectorAll(`[data-toggle-quick][data-quick-slot="${slot}"]`).forEach((btn) => {
    btn.addEventListener('click', (e) => {
     e.stopPropagation();
     const key = btn.dataset.toggleQuick;
     if (!key) return;
     const curSid = s?.id || sid;
     const curSt = this.slotState(curSid);
     if (!curSt.quickToggles) curSt.quickToggles = { guided_learning: false, visual_examples: false };
     const nextVal = !curSt.quickToggles[key];
     curSt.quickToggles[key] = nextVal;
     this.syncSkillToolbarUI(curSid, slot);
     if (key === 'guided_learning') {
      toast(nextVal ? '已开启“引导学”：本轮将一步步启发提问' : '已关闭“引导学”', nextVal ? '✓' : '◎', 2200);
     } else if (key === 'visual_examples') {
      toast(nextVal ? '已开启“配事例图”：适合配图时将展示权威实图卡' : '已关闭“配事例图”', nextVal ? '✓' : '◎', 2200);
     }
    });
   });

   // 显眼「技能」一键速选浮窗（排除已在外部常驻的「分步白板」，避免重复且计数严格一致）
   const openSkillsPicker = (anchor) => {
    const curSid = s?.id || sid;
    const curSt = this.slotState(curSid);
    const skList = this.getAvailableSkills().filter((sk) => sk.id !== 'visual');
    const skOpts = skList.map((sk) => {
     const rawDesc = String(sk.description || '').replace(/\s+/g, ' ').trim();
     return {
      value: sk.id,
      icon: this.skillIconFor(sk.id),
      label: String(sk.name || sk.id).replace(/^[∮⇄✦◈◎○□△\s]+/, ''),
      badge: this._isCustomSkill(sk) ? '自建' : '',
      sub: rawDesc.length > 68 ? `${rawDesc.slice(0, 67)}…` : rawDesc,
     };
    });
    skOpts.emptyText = '暂无更多技能，点击下方新建自定义技能';
    const curOthers = (curSt.pinnedSkills || []).filter((x) => x !== 'visual');
    openPopover(
     anchor,
     skOpts,
     curOthers,
     (vals) => {
      const liveSid = s?.id || sid;
      const liveSt = this.slotState(liveSid);
      const keepVisual = (liveSt.pinnedSkills || []).includes('visual');
      const nextOthers = (Array.isArray(vals) ? vals : []).filter((x) => x !== 'visual');
      liveSt.pinnedSkills = keepVisual ? ['visual', ...nextOthers] : nextOthers;
      liveSt.activeSkills = (liveSt.activeSkills || []).filter((x) => liveSt.pinnedSkills.includes(x?.id));
      this.syncSkillToolbarUI(liveSid, slot);
     },
     {
      multi: true,
      preferTop: true,
      headerTitle: '更多专项技能（可多选，关闭时零额外开销）',
      width: 320,
      maxHeight: 520,
      footerAction: {
       label: '+ 管理与自定义技能',
       icon: ICONS.tune,
       onClick: () => this.app.switchView('studio', 'skills'),
      },
     }
    );
   };
   pane.querySelectorAll(`[data-open-skills-pick="${slot}"]`).forEach((btn) => {
    btn.addEventListener('click', (ev) => openSkillsPicker(ev.currentTarget));
   });

   const openModePicker = (anchor) => {
    openPopover(
     anchor,
     MATH_META.modes.map((m) => ({ value: m.value, icon: m.icon, label: m.label, sub: m.sub })),
     s.mode || 'chat',
     async (nextMode) => {
      s.mode = nextMode;
      const curSid = s.id || sid;
      s.settings = {
       ...(s.settings || {}),
       project_mode: nextMode === 'project',
       ...(nextMode !== 'project' ? { project_approval_tier: 'ask' } : {}),
      };
      this.slotState(curSid).projectStatus = null;
      if (!String(curSid).startsWith('local-') && !isMobileUnconfigured()) {
       const u = await api.put(`/api/chat/sessions/${curSid}`, { mode: nextMode }).catch(() => null);
       if (u) Object.assign(s, u);
      }
      toast(`已切换模式：${(MODE_MAP[nextMode] || MODE_MAP.chat).label}`, '✓');
      this.render();
     },
     { preferTop: true, headerTitle: '选择学习与对话模式', width: 290 }
    );
   };

   const openKbPicker = (anchor) => {
    this.openKbMountPopover(anchor, s?.id || sid, slot);
   };

   const openProjectModal = async (targetSess = null) => {
    const sessObj = targetSess || this.getSession(s?.id || sid) || s;
    if (!sessObj) return;
    if (sessObj._syncPromise) {
     await sessObj._syncPromise.catch(() => {});
    }
    const curSid = sessObj.id;
    openProjectWorkspaceModal({
     sessionId: curSid,
     sessionTitle: sessObj.title || (getUiLang() === 'en' ? 'Project Mode Chat' : '工程项目对话'),
     onChanged: (nextStatus) => {
      const targetSt = this.slotState(curSid);
      targetSt.projectStatus = nextStatus || { session_id: curSid, project_mode: true, bound: false, project: null, approval_tier: 'ask' };
      const liveS = this.getSession(curSid);
      if (liveS) {
       liveS.settings = {
        ...(liveS.settings || {}),
        project_mode: Boolean(targetSt.projectStatus.project_mode),
        project_approval_tier: targetSt.projectStatus.approval_tier || 'ask',
        project_workspace: targetSt.projectStatus.bound ? targetSt.projectStatus.project : undefined,
        project_root: targetSt.projectStatus.bound ? targetSt.projectStatus.project?.root_path : undefined,
       };
      }
      this.render();
     },
     onInsertReference: (relPath, inlineSnippet = '') => {
      const inp = this.root.querySelector(`#input-${slot}`) || this.root.querySelector('#input-0');
      if (!inp) return;
      const prefix = inp.value.trim() ? `${inp.value.trim()}\n` : '';
      inp.value = `${prefix}请查看项目文件 \`${relPath}\`${inlineSnippet}，`;
      inp.dispatchEvent(new Event('input'));
      inp.focus();
     },
     onSendPrompt: (promptTxt) => {
      if (!promptTxt) return;
      this.sendMessage(curSid, promptTxt);
     },
    });
   };

   pane.querySelectorAll(`[data-open-mode-pick="${slot}"]`).forEach((btn) => {
    btn.addEventListener('click', (ev) => openModePicker(ev.currentTarget));
   });
   pane.querySelectorAll(`[data-open-kb-pick="${slot}"]`).forEach((btn) => {
    btn.addEventListener('click', (ev) => openKbPicker(ev.currentTarget));
   });
   pane.querySelectorAll(`[data-open-project-ws="${slot}"]`).forEach((btn) => {
    btn.addEventListener('click', () => openProjectModal());
   });
   pane.querySelectorAll('[data-reset-proj-tier]').forEach((btn) => {
    btn.addEventListener('click', async () => {
     const tSid = btn.dataset.resetProjTier;
     if (!tSid) return;
     try {
      const nextSt = await api.put('/api/harness/project', { session_id: tSid, approval_tier: 'ask' });
      const liveS = this.getSession(tSid);
      if (liveS) liveS.settings = { ...(liveS.settings || {}), project_approval_tier: 'ask' };
      this.slotState(tSid).projectStatus = nextSt;
      toast('已恢复本会话为每次红绿差异确认', '✓', 2200);
      this.render();
     } catch (e) {
      toast(e?.message || '切换审批档位失败', '✕');
     }
    });
   });
   this._bindComposerToolbarScroll(pane, slot);

   // 输入区左下角「+」统一菜单：仅收纳当前输入与本轮辅助（附件/资料库/引导学/技能/模式；零重复顶栏 ⋯ 与侧栏「方式」）
   pane.querySelectorAll(`[data-composer-plus="${slot}"]`).forEach((plusBtn) => {
    plusBtn.addEventListener('click', (ev) => {
     const anchor = ev.currentTarget;
     const curSid = s?.id || sid;
     const curSt = this.slotState(curSid);
     const curModeObj = MODE_MAP[s.mode] || MODE_MAP.chat;
     const kbCnt = (s.kb_ids || []).length;
     const pinnedCnt = (curSt.pinnedSkills || []).filter((x) => x !== 'visual').length;
     const guidedOn = Boolean(curSt.quickToggles?.guided_learning);
     const { activeModel } = this.resolveSessionModel(s);
     const isProjSess = this.isProjectModeSession(s);
     const sessProj = isProjSess ? this.getSessionProjectStatus(curSid) : null;
     const outerModelBtn = pane.querySelector('[data-pop="model"]');
     const outerModelHidden = !outerModelBtn || !outerModelBtn.offsetParent || (window.innerWidth || 1280) <= 860;
     const isMobPlus = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
     const plusItems = [
      ...(isMobPlus
       ? [
          { value: 'photo', icon: ICONS.camera, label: '拍照识图', sub: '直接打开相机拍题与公式解析' },
          { value: 'gallery', icon: ICONS.image, label: '从相册选图片', sub: '选择手机相册中的题目或笔记照片' },
         ]
       : [{ value: 'photo', icon: ICONS.camera, label: '拍照或上传图片', sub: '拍题识图与公式解析' }]),
      { value: 'file', icon: ICONS.attachment, label: '上传文档 / 代码文件', sub: 'Markdown、PDF、Word 或源码' },
      { value: 'kb', icon: ICONS.kb, label: kbCnt ? `参考资料库（已挂 ${kbCnt}）` : '挂载参考资料库', sub: '选择教材、讲义或个人资料库' },
      { value: 'guided', icon: ICONS.modeTutor, label: guidedOn ? '关闭本轮引导学' : '开启本轮引导学', sub: '苏格拉底式分步提问，先带你思考再给结论' },
      { value: 'skills', icon: ICONS.skill, label: pinnedCnt ? `专项教学技能（已选 ${pinnedCnt}）` : '选择专项教学技能', sub: '按需挂载代码、数学或自定义技能' },
      { value: 'mode', icon: curModeObj.icon || ICONS.modeChat, label: `对话模式（${curModeObj.label}）`, sub: '自由问答、分步辅导、费曼自测、刷题与伴读' },
     ];
     if (outerModelHidden) {
      plusItems.splice(3, 0, {
       value: 'model',
       icon: ICONS.model,
       label: `切换模型（${activeModel.name}）`,
       sub: '为当前对话指定模型或跟随路由',
      });
     }
     if (isProjSess) {
      plusItems.push({
       value: 'project',
       icon: ICONS.folder,
       label: '管理本会话项目目录',
       sub: sessProj?.bound
        ? `已绑定：${sessProj.project?.name || '本地目录'}（${getTeachModeLabel(sessProj.project?.teach_mode)}）`
        : '为当前工程项目模式对话选择本地目录',
      });
     }
     openPopover(
      anchor,
      plusItems,
      null,
      async (act) => {
       if (act === 'mode') {
        openModePicker(anchor);
       } else if (act === 'kb') {
        openKbPicker(anchor);
       } else if (act === 'model') {
        if (outerModelBtn && outerModelBtn.offsetParent) {
         outerModelBtn.click();
        } else {
         this._openModelPopFromAnchor?.(anchor, s, sid) || outerModelBtn?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        }
       } else if (act === 'skills') {
        openSkillsPicker(anchor);
       } else if (act === 'guided') {
        if (!curSt.quickToggles) curSt.quickToggles = { guided_learning: false, visual_examples: false };
        curSt.quickToggles.guided_learning = !curSt.quickToggles.guided_learning;
        toast(curSt.quickToggles.guided_learning ? '已开启本轮“引导学”' : '已关闭“引导学”', curSt.quickToggles.guided_learning ? '✓' : '◎', 1800);
        this.render();
       } else if (act === 'photo') {
        photoInp?.click();
       } else if (act === 'gallery') {
        galleryInp?.click();
       } else if (act === 'file') {
        fileInp?.click();
       } else if (act === 'project') {
        openProjectModal();
       }
      },
      { preferTop: true, headerTitle: '添加内容与本轮选项', width: 292, maxHeight: 520, compact: true }
     );
    });
   });
   pane.querySelectorAll('[data-dismiss-quick]').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
     ev.stopPropagation();
     const key = btn.dataset.dismissQuick;
     const curSt = this.slotState(s?.id || sid);
     if (curSt.quickToggles && key) {
      curSt.quickToggles[key] = false;
      this.render();
     }
    });
   });
   // 移动端软键盘避让：监听 visualViewport 高度收缩与输入框获焦，自动挂 .is-kb-open 收起辅助横条
   if (input && !this._kbViewportBound) {
    this._kbViewportBound = true;
    const syncKbState = () => {
     const chatView = document.getElementById('view-chat');
     if (!chatView) return;
     const isNarrow = (window.innerWidth || 1280) <= 860;
     if (!isNarrow) {
      chatView.classList.remove('is-kb-open');
      return;
     }
     const fullH = window.innerHeight || document.documentElement?.clientHeight || 844;
     const vvH = window.visualViewport?.height || fullH;
     const kbOpenedByShrink = fullH - vvH > 110;
     chatView.classList.toggle('is-kb-open', kbOpenedByShrink);
    };
    window.visualViewport?.addEventListener?.('resize', syncKbState, { passive: true });
    document.addEventListener('focusin', syncKbState, { passive: true });
    document.addEventListener('focusout', () => setTimeout(syncKbState, 80), { passive: true });
   }

   // 轻提示「用了你的学习背景」+「草稿箱索引」+「前置巩固建议卡」点击事件委托
   pane.addEventListener('click', async (ev) => {
    if (ev.target.closest('[data-open-bg-mem]')) {
     this.app.switchView('studio', 'memlab');
     return;
    }
    const prereqStart = ev.target.closest('[data-start-prereq-sess]');
    if (prereqStart) {
     await this.startPrereqBoostSession({
      missing: prereqStart.dataset.prereqMissing || '前置基础',
      currentTopic: prereqStart.dataset.prereqTopic || s?.title || '',
      reason: prereqStart.dataset.prereqReason || '',
      prompt: prereqStart.dataset.prereqPrompt || '',
      returnSid: s?.id || sid,
     });
     return;
    }
    const prereqDismiss = ev.target.closest('[data-dismiss-prereq]');
    if (prereqDismiss) {
     const card = prereqDismiss.closest('.kw-prereq-card');
     if (card) {
      card.innerHTML = `<div class="tiny" style="padding:2px 0">已暂缓开启前置新会话，继续围绕当前话题探讨。</div>`;
     }
     return;
    }
    if (ev.target.closest('[data-goto-drafts-box]')) {
     await this.app.switchView('learn', { tab: 'drafts' });
     return;
    }
    const revertBtn = ev.target.closest('[data-revert-run]');
    if (revertBtn) {
     const rId = revertBtn.dataset.revertRun;
     if (!rId) return;
     revertBtn.disabled = true;
     try {
      const res = await api.post(`/api/chat/runs/${rId}/revert`, {});
      const revMsg = (res?.notice_code || res?.error_code) ? formatApiError(res, getUiLang()) : res?.message;
      if (res?.ok) {
       const stR = this.slotState(s?.id || sid);
       if (stR.runCheckpoints?.[rId]) {
        stR.runCheckpoints[rId] = stR.runCheckpoints[rId].map((x) => ({ ...x, reverted: true }));
       }
       toast(revMsg || '已撤回本轮修改', '✓', 2600);
       this.render();
      } else {
       toast(revMsg || '无可撤回项', '◎', 2400);
      }
     } catch (e) {
      toast(`撤回失败：${e?.message || '请稍后重试'}`, '✕', 2800);
     } finally {
      revertBtn.disabled = false;
     }
     return;
    }
    const refBtn = ev.target.closest('[data-open-draft-ref]');
    if (refBtn) {
     const did = refBtn.dataset.openDraftRef;
     const dStatus = refBtn.dataset.draftStatus || 'pending';
     const nPath = refBtn.dataset.notePath || '';
     const dSid = refBtn.dataset.draftSid || s?.id || sid;
     if (dStatus === 'accepted' && nPath) {
      await this.app.openNoteByPath(nPath);
      return;
     }
     try {
      const d = await api.get(`/api/chat/drafts/${did}`);
      if ((d?.status === 'accepted' || d?.status === 'committed') && d?.payload?.result?.note) {
       this._patchDraftRefChipDOM(did, 'accepted', d.payload.result.note, d.payload?.title || '');
       await this.app.openNoteByPath(d.payload.result.note);
       return;
      }
      if (d) this.showDraftReviewModal(d, d.session_id || dSid);
     } catch {
      await this.app.switchView('learn', { tab: 'drafts' });
     }
    }
   });
   const triggerVoice = (btnEl) => {
    try {
     Promise.resolve(
      toggleLiveVoiceDictation({
       buttonEl: btnEl,
       targetInputEl: input,
       hotwords: [s?.title || '', this.app?.userMajor || ''].filter(Boolean).join(' '),
      })
     ).catch((err) => {
      const msg = String(err?.message || err || '');
      if (/not-allowed|permission|denied/i.test(msg)) {
       toast('请先在浏览器/系统里开启麦克风权限', '△', 3600);
      }
     });
    } catch (err) {
     if (/not-allowed|permission|denied/i.test(String(err?.message || err || ''))) {
      toast('请先在浏览器/系统里开启麦克风权限', '△', 3600);
     }
    }
   };
   pane.querySelector(`[data-voice-inp="${slot}"]`)?.addEventListener('click', (ev) => triggerVoice(ev.currentTarget));
   pane.querySelector('[data-open-feynman-oral]')?.addEventListener('click', () => {
    const refTxt = (st.messages || []).map((m) => m.content || '').join('\n').slice(-2600);
    openFeynmanOralRecallModal({
     app: this.app,
     topic: s?.title || '当前主题',
     referenceText: refTxt,
    });
   });
   pane.querySelector(`[data-pick-file="${slot}"]`)?.addEventListener('click', () => fileInp?.click());
   photoInp?.addEventListener('change', () => {
    const liveSid = s?.id || sid;
    if (photoInp.files?.length) this.uploadFilesForSlot(liveSid, slot, photoInp.files);
    photoInp.value = '';
   });
   galleryInp?.addEventListener('change', () => {
    const liveSid = s?.id || sid;
    if (galleryInp.files?.length) this.uploadFilesForSlot(liveSid, slot, galleryInp.files);
    galleryInp.value = '';
   });
   fileInp?.addEventListener('change', () => {
    const liveSid = s?.id || sid;
    if (fileInp.files?.length) this.uploadFilesForSlot(liveSid, slot, fileInp.files);
    fileInp.value = '';
   });
   input?.addEventListener('paste', (e) => {
    const liveSid = s?.id || sid;
    const items = Array.from(e.clipboardData?.items || []);
    const imgFiles = items
     .filter((it) => it.kind === 'file' && it.type.startsWith('image/'))
     .map((it) => it.getAsFile())
     .filter(Boolean);
    if (imgFiles.length) {
     e.preventDefault();
     this.uploadFilesForSlot(liveSid, slot, imgFiles);
    }
   });
   if (cbox) {
    cbox.addEventListener('dragover', (e) => {
     e.preventDefault();
     cbox.classList.add('drag-over');
    });
    cbox.addEventListener('dragleave', () => cbox.classList.remove('drag-over'));
    cbox.addEventListener('drop', (e) => {
     e.preventDefault();
     cbox.classList.remove('drag-over');
     const liveSid = s?.id || sid;
     if (e.dataTransfer?.files?.length) {
      this.uploadFilesForSlot(liveSid, slot, e.dataTransfer.files);
     }
    });
   }
   pane.querySelector('[data-ctx-ring]')?.addEventListener('click', (e) => {
    e.stopPropagation();
    this.openContextUsagePopover(e.currentTarget, s?.id || sid, slot);
   });
   this.logicDagPlugin.bindComposerBannerEvents(pane, s?.id || sid);

   // 提前声明 IME 合成状态：非空合成期（及结束后 80ms 内）严禁回缩，避免拼音上屏抖动；清空态始终立即归位单行
   let imeComposing = false;
   let imeEndedAt = 0;
   const getComposerBounds = () => this._getComposerBounds();
   const syncStreamActionBtn = () => {
    const stopBtn = pane.querySelector('[data-stop-run]');
    if (!stopBtn) return;
    const hasSteerText = Boolean((input?.value || '').trim());
    const wantSteer = hasSteerText;
    if (stopBtn.dataset.steerMode === (wantSteer ? '1' : '0')) return;
    stopBtn.dataset.steerMode = wantSteer ? '1' : '0';
    if (wantSteer) {
     stopBtn.classList.remove('danger', 'composer-stop-btn');
     stopBtn.classList.add('primary', 'composer-send-btn', 'is-steer-mode');
     stopBtn.title = '插话发送 (Enter)';
     stopBtn.setAttribute('aria-label', '插话发送');
     stopBtn.innerHTML = ICONS.send;
    } else {
     stopBtn.classList.remove('primary', 'composer-send-btn', 'is-steer-mode');
     stopBtn.classList.add('danger', 'composer-stop-btn');
     stopBtn.title = '停止生成';
     stopBtn.setAttribute('aria-label', '停止生成');
     stopBtn.textContent = '停止';
    }
   };

   const initBounds = getComposerBounds();
   let prevInputH = initBounds.minH;
   if (input) {
    if (input.value) {
     prevInputH = this._measureTextareaHeight(input, initBounds.minH, initBounds.maxH);
    }
    input.style.height = `${prevInputH}px`;
   }
   this.syncComposerLayout(slot, { allowShrink: true, forceReset: !(input && input.value) });
   syncStreamActionBtn();

   input?.addEventListener('compositionstart', () => {
    imeComposing = true;
   });
   input?.addEventListener('compositionend', () => {
    imeComposing = false;
    imeEndedAt = performance.now();
    if (!input.value) {
     const syncedH = this.syncComposerLayout(slot, { allowShrink: true, forceReset: true });
     if (typeof syncedH === 'number' && syncedH > 0) prevInputH = syncedH;
    }
   });
   input?.addEventListener('blur', () => {
    if (!input.value) {
     const syncedH = this.syncComposerLayout(slot, { allowShrink: true, forceReset: true });
     if (typeof syncedH === 'number' && syncedH > 0) prevInputH = syncedH;
    }
   });

   input?.addEventListener('input', () => {
    const liveSid = s?.id || sid;
    const val = input.value;
    this._setComposerDraft(liveSid, val);
    syncStreamActionBtn();
    const isEmpty = !val;
    const freezeShrink = !isEmpty && (imeComposing || performance.now() - imeEndedAt < 80);
    const syncedH = this.syncComposerLayout(slot, { allowShrink: !freezeShrink, prevH: isEmpty ? initBounds.minH : prevInputH, forceReset: isEmpty });
    if (typeof syncedH === 'number' && syncedH > 0) prevInputH = syncedH;
    this.updateComposerContextRing(liveSid, slot);
    this.scheduleDraftKbRecommend(liveSid, slot, val);
    const slashEnabled = this.app?.interactionPrefs?.slash_autocomplete !== false;
    if (slashEnabled && val.startsWith('/') && !val.includes(' ')) {
     const q = val.toLowerCase();
     const matched = this.meta.commands.filter((c) => (c.command || '').toLowerCase().startsWith(q));
     if (matched.length) {
      slashEl?.classList.remove('hidden');
      slashEl.innerHTML = matched
       .map(
        (c) => `<button type="button" class="pop-item" data-cmd="${esc(c.command)}">
        <span class="p-sym">${esc(c.symbol || '/')}</span>
        <span class="p-main"><div><b class="mono">${esc(c.command)}</b> ${c.plugin_name ? `<span class="chip">${esc(c.plugin_name)}</span>` : ''}</div><div class="p-sub">${esc((c.template || '').slice(0, 75))}</div></span>
       </button>`
       )
       .join('');
      slashEl.querySelectorAll('[data-cmd]').forEach((cb) => {
       cb.onclick = () => {
        input.value = `${cb.dataset.cmd} `;
        this._setComposerDraft(liveSid, input.value);
        slashEl?.classList.add('hidden');
        input.focus();
       };
      });
      return;
     }
    }
    slashEl?.classList.add('hidden');
   });

   const resetComposerAfterSend = (liveSid) => {
    const b = getComposerBounds();
    this.resetComposerInput(liveSid, slot);
    prevInputH = b.minH;
    syncStreamActionBtn();
   };

   input?.addEventListener('keydown', (e) => {
    if (e.isComposing || imeComposing || e.keyCode === 229 || performance.now() - imeEndedAt < 40) return; // 输入法选词中：回车只确认候选词，不发送
    if (e.key !== 'Enter') return;
    const sendOnEnter = this.app?.interactionPrefs?.send_on_enter !== false;
    const ctrlOrMeta = Boolean(e.ctrlKey || e.metaKey);
    const shouldSend = sendOnEnter ? !e.shiftKey : ctrlOrMeta;
    if (shouldSend) {
     e.preventDefault();
     const liveSid = s?.id || sid;
     const txt = input.value.trim();
     const hasUp = (this.slotState(liveSid).pendingUploads || []).length > 0;
     if (txt || hasUp) {
      resetComposerAfterSend(liveSid);
      this.sendMessage(liveSid, txt);
     }
    }
   });

   pane.querySelector('[data-send-btn]')?.addEventListener('click', () => {
    const liveSid = s?.id || sid;
    const txt = input.value.trim();
    const hasUp = (this.slotState(liveSid).pendingUploads || []).length > 0;
    if (txt || hasUp) {
     resetComposerAfterSend(liveSid);
     this.sendMessage(liveSid, txt);
    }
   });

   pane.querySelector('[data-stop-run]')?.addEventListener('click', async () => {
    const liveSid = s?.id || sid;
    const curSt = this.slotState(liveSid);
    const steerTxt = (input?.value || '').trim();
    if (steerTxt && curSt.streaming) {
     resetComposerAfterSend(liveSid);
     this.sendMessage(liveSid, steerTxt);
     return;
    }
    if (curSt.streaming?.runId) {
     await api.post(`/api/chat/runs/${curSt.streaming.runId}/cancel`, {});
    }
    curSt.streaming?.ctrl?.abort();
   });
  });
 }

 _getComposerBounds() {
  const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  return isMob ? { isMob: true, minH: 28, maxH: 180 } : { isMob: false, minH: 26, maxH: 160 };
 }

 resetComposerInput(sid, slotIdx) {
  const inp = document.getElementById(`input-${slotIdx}`);
  const b = this._getComposerBounds();
  if (inp) {
   inp.value = '';
   inp.style.height = `${b.minH}px`;
  }
  this._setComposerDraft(sid, '');
  const pane = inp?.closest('.chat-pane') || document.getElementById(`cbox-${slotIdx}`)?.closest('.chat-pane');
  pane?.querySelector(`#slash-${slotIdx}`)?.classList.add('hidden');
  this.clearDraftKbRecommend(slotIdx);
  this.syncComposerLayout(slotIdx, { allowShrink: true, forceReset: true });
 }

 _syncComposerDockHeightVar(cbox) {
  const dock = cbox?.closest('.composer-dock');
  const pane = cbox?.closest('.chat-pane');
  if (!dock || !pane) return;
  const apply = () => {
   const h = Math.ceil(dock.offsetHeight || 0);
   if (h > 40) pane.style.setProperty('--kw-composer-h', `${h}px`);
  };
  apply();
  requestAnimationFrame(apply);
 }

 _measureTextareaHeight(inp, minH = 26, maxH = 160) {
  if (!inp || typeof document === 'undefined') return minH;
  const val = inp.value || '';
  if (!val) return minH;
  let mirror = document.getElementById('kwComposerMeasureMirror');
  if (!mirror) {
   mirror = document.createElement('textarea');
   mirror.id = 'kwComposerMeasureMirror';
   mirror.setAttribute('aria-hidden', 'true');
   mirror.tabIndex = -1;
   mirror.style.cssText = 'position:fixed;top:-9999px;left:-9999px;visibility:hidden;pointer-events:none;z-index:-1;overflow:hidden;resize:none;height:0;min-height:0;max-height:none;';
   document.body.appendChild(mirror);
  }
  const cs = getComputedStyle(inp);
  const w = inp.getBoundingClientRect().width || parseFloat(cs.width) || 260;
  mirror.style.width = `${Math.max(60, Math.round(w))}px`;
  mirror.style.boxSizing = cs.boxSizing;
  mirror.style.fontFamily = cs.fontFamily;
  mirror.style.fontSize = cs.fontSize;
  mirror.style.fontWeight = cs.fontWeight;
  mirror.style.lineHeight = cs.lineHeight;
  mirror.style.letterSpacing = cs.letterSpacing;
  mirror.style.paddingTop = cs.paddingTop;
  mirror.style.paddingBottom = cs.paddingBottom;
  mirror.style.paddingLeft = cs.paddingLeft;
  mirror.style.paddingRight = cs.paddingRight;
  mirror.style.borderTopWidth = cs.borderTopWidth;
  mirror.style.borderBottomWidth = cs.borderBottomWidth;
  mirror.style.borderLeftWidth = cs.borderLeftWidth;
  mirror.style.borderRightWidth = cs.borderRightWidth;
  mirror.style.whiteSpace = 'pre-wrap';
  mirror.style.wordBreak = cs.wordBreak || 'break-word';
  mirror.style.overflowWrap = cs.overflowWrap || 'break-word';
  mirror.style.height = '0px';
  mirror.value = val;
  const rawH = Math.ceil(mirror.scrollHeight || minH);
  return Math.min(maxH, Math.max(minH, rawH));
 }

 syncComposerLayout(slotIdx, { allowShrink = true, prevH = null, forceReset = false } = {}) {
  const cbox = document.getElementById(`cbox-${slotIdx}`);
  const inp = document.getElementById(`input-${slotIdx}`);
  if (!cbox || !inp) return null;
  const { isMob, minH, maxH } = this._getComposerBounds();
  const att = document.getElementById(`att-strip-${slotIdx}`);
  const qt = document.getElementById(`quote-strip-${slotIdx}`);
  const hasExtras = Boolean((att && att.childElementCount > 0) || (qt && !qt.classList.contains('hidden')));
  const val = inp.value || '';
  const curH = Number.isFinite(prevH) ? prevH : (parseFloat(inp.style.height) || minH);

  if (isMob) {
   // 手机端永久满宽两层结构，绝不切换宽度，从数学上杜绝 120px↔350px 往复震荡
   cbox.classList.remove('is-multiline');
   if (forceReset || !val) {
    inp.style.height = `${minH}px`;
    this._syncComposerDockHeightVar(cbox);
    return minH;
   }
   const measured = this._measureTextareaHeight(inp, minH, maxH);
   let nextH = measured;
   if (!allowShrink) {
    nextH = Math.max(curH, measured);
   } else if (measured < curH && curH - measured < 4) {
    nextH = curH;
   }
   inp.style.height = `${nextH}px`;
   this._syncComposerDockHeightVar(cbox);
   return nextH;
  }

  // 桌面端：单向锁存多行态（One-Way Latched Multiline）——进入多行后在非空编辑期间永不退回窄胶囊，仅清空或发送后平稳复位
  const alreadyMulti = cbox.classList.contains('is-multiline');
  const measuredBefore = val ? this._measureTextareaHeight(inp, minH, maxH) : minH;
  let multi;
  if (forceReset || (!val && !hasExtras)) {
   multi = false;
  } else if (alreadyMulti) {
   multi = true;
  } else {
   multi = hasExtras || val.includes('\n') || measuredBefore > 36;
  }
  cbox.classList.toggle('is-multiline', multi);

  if (forceReset || !val) {
   inp.style.height = `${minH}px`;
   this._syncComposerDockHeightVar(cbox);
   return minH;
  }
  // 若刚刚切换进入多行态（宽度变宽），在宽度更新后的新宽度下用离屏镜像精准测量，绝不把真 textarea 压回 26px
  const measured = multi !== alreadyMulti ? this._measureTextareaHeight(inp, minH, maxH) : measuredBefore;
  let nextH = measured;
  if (multi !== alreadyMulti) {
   nextH = Math.max(minH, measured);
  } else if (!allowShrink) {
   nextH = Math.max(curH, measured);
  } else if (measured < curH && curH - measured < 4) {
   nextH = curH;
  }
  inp.style.height = `${nextH}px`;
  this._syncComposerDockHeightVar(cbox);
  return nextH;
 }

}

attachChatInspectorPanel(ChatController.prototype);
attachChatSummaryKbPanel(ChatController.prototype);
