/* WASM + Web Worker 知识网可视化：三级真实拓扑（学科 → 分支 Tag → 具体笔记）/ Obsidian 专业图谱工作台 / 掌握度光环 / 最短学习路径 */
import { api, isDesktopConnected, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { hasConfiguredDirectModel, completeDirectJsonTurn } from './mobile_direct_llm.js?v=84';
import { hydrateSyncedBundleToMemory } from './sync_manager.js?v=84';
import { translateUiString } from './i18n.js?v=84';
import { esc, toast, openModal, openPopover, syncRangeTrack, renderLoadingInlineHTML, attachFluidSegSlider, CHEV_SVG } from './ui.js?v=84';
import { isReducedMotion, scaledMs } from './motion.js?v=84';
import { openGoalPlannerModal } from './onboarding_goals.js?v=84';
import { renderMarkdown, renderInlineMath } from './markdown.js?v=84';
import { ICONS } from './icons.js?v=84';
import {
 MINERAL_GROUP_PALETTE,
 AUTO_FULL_NOTE_LIMIT,
 subjectHubId,
 normalizeSubjectLabel,
 isActiveConceptNode,
 parseGraphQuery,
 matchesGraphQuery,
 resolveMineralColor,
 evaluateGroupColor,
 computeLocalNeighborhood,
 buildGraphProjection,
} from './graph_topology.js?v=84';

const REL_LABEL = {
 subj_contains: '学科归属',
 tag_note: '标签笔记',
 note_wikilink: '笔记双链',
 unresolved_link: '待创建双链',
 note_link: '笔记索引',
 relates: '同标签',
 prereq: '前置',
 extend: '延伸',
 similar: '相似',
 contrast: '对比',
 apply: '应用',
 cross: '跨学科',
 idea: '思想归属',
 part: '组成',
};

const GRAPH_PENDING_ACHIEVE_KEY = 'kw_graph_pending_achieve_v1';
const GRAPH_PREFS_KEY = 'kw_graph_prefs_v2';
const DEFAULT_FORCES = { center: 1.0, repel: 1.0, link: 1.0, distance: 1.0 };

function loadGraphPrefs() {
 try {
  const raw = localStorage.getItem(GRAPH_PREFS_KEY);
  if (!raw) return {};
  const parsed = JSON.parse(raw);
  return parsed && typeof parsed === 'object' ? parsed : {};
 } catch {
  return {};
 }
}

function saveGraphPrefs(prefs) {
 try {
  localStorage.setItem(GRAPH_PREFS_KEY, JSON.stringify(prefs));
 } catch {}
}

function formatAttributionLabel(src, hasDebt = false, status = '') {
 if (hasDebt || src === 'wrong_debt') return '错题回落待巩固';
 if (src === 'dual_evidence') return '双证据已掌握';
 if (src === 'graph_drawer_slider' || src === 'notes_slider') return '滑块手动标定';
 if (src === 'graph_drawer_button' || src === 'notes_manual' || src === 'ui_manual' || src === 'user_manual') {
  return status === 'mastered' ? '你已手动标为掌握' : '手动标定';
 }
 if (src === 'auto_passive') return '自动评估（浏览封顶 72%）';
 return status === 'mastered' ? '已掌握' : '自动评估（浏览封顶 72%）';
}

function cleanGraphSubject(raw) {
 const s = String(raw || '通用')
  .replace(/本地内置讲义合集[：:]/g, '')
  .replace(/[（(]\s*\d+\s*[篇题节章个项]\s*[)）]/g, '')
  .replace(/[「」『』]/g, '')
  .replace(/^#+/, '')
  .replace(/\s*[,，、]+\s*/g, ' · ')
  .replace(/\/{2,}/g, '/')
  .replace(/\s{2,}/g, ' ')
  .trim();
 return translateUiString(s || '通用');
}

function subjectDedupKey(raw) {
 const cleaned = String(raw || '通用')
  .replace(/本地内置讲义合集[：:]/g, '')
  .replace(/[（(]\s*\d+\s*[篇题节章个项]\s*[)）]/g, '')
  .replace(/[「」『』]/g, '')
  .replace(/^#+/, '')
  .trim()
  .toLowerCase();
 const norm = cleaned
  .replace(/数学一/g, '数一')
  .replace(/数学二/g, '数二')
  .replace(/数学三/g, '数三')
  .replace(/(?:冲刺|备考|复习|专项|专题|课程|讲义|笔记|合集)+$/g, '')
  .replace(/[\s\-_/|,，、·：:()（）]+/g, '')
  .trim();
 return norm || cleaned || '通用';
}

function hexToRgbTuple(colorStr, fallback = [140, 140, 150]) {
 const s = (colorStr || '').trim();
 if (s.startsWith('#')) {
  const hex = s.slice(1);
  const full = hex.length === 3 ? hex.split('').map((c) => c + c).join('') : hex;
  const n = parseInt(full, 16);
  if (!Number.isNaN(n)) return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
 }
 const m = s.match(/rgba?\((\d+)[,\s]+(\d+)[,\s]+(\d+)/i);
 if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
 return fallback;
}

export class GraphController {
 constructor(app) {
  const prefs = loadGraphPrefs();
  this.app = app;
  this.root = document.getElementById('view-graph');
  this.nodes = [];
  this.links = [];
  this.subjects = [];
  this.byId = new Map();
  this.cam = { x: 0, y: 0, k: 1.0 };
  this.camTarget = { x: 0, y: 0, k: 1.0 };
  this.camAnim = false;
  this.morphAlpha = 0;
  this.simAlpha = 0;
  this.draggingNode = null;
  this._coupledWeights = new Map();
  this.layout = prefs.layout ? (prefs.layout === 'tree' ? 'tree' : 'force') : 'force';
  this.tierMode = ['auto', 'full', 'branch', 'notes'].includes(prefs.tierMode) ? prefs.tierMode : 'auto';
  this._lastNonNotesTier = ['auto', 'full', 'branch'].includes(prefs.lastNonNotesTier)
   ? prefs.lastNonNotesTier
   : this.tierMode === 'notes'
   ? 'auto'
   : this.tierMode;
  this.effectiveTier = 'full';
  this.showSubjectHubs = prefs.showSubjectHubs !== false;
  this.showNoteNodes = prefs.showNoteNodes !== false;
  this.graphPerspective = ['concepts', 'notes', 'fused'].includes(prefs.graphPerspective)
   ? prefs.graphPerspective
   : this.tierMode === 'notes'
   ? 'notes'
   : !this.showNoteNodes
   ? 'concepts'
   : 'fused';
  this.showUntaggedNotes = prefs.showUntaggedNotes !== false;
  this.showUnresolved = prefs.showUnresolved !== false;
  this.showTagsInNotesMode = prefs.showTagsInNotesMode === true;
  this._subjectGroups = [];
  this.showUnlearned = false;
  this.hiddenUnlearnedCount = 0;
  this._projectionMeta = { totalNoteCount: 0, keptNoteCount: 0, unresolvedCount: 0, subjectNames: [] };
  this._rawGraphData = { nodes: [], links: [], subjects: [], note_nodes: [], note_links: [], unresolved_links: [] };
  this.showAI = prefs.showAI !== false;
  this.scopeHops = [0, 1, 2, 3].includes(Number(prefs.scopeHops)) ? Number(prefs.scopeHops) : 0; // 0: 全局 | 1..3 跳
  this.scopeDir = ['both', 'in', 'out'].includes(prefs.scopeDir) ? prefs.scopeDir : 'both';
  this.colorMode = ['mastery', 'subject', 'groups'].includes(prefs.colorMode) ? prefs.colorMode : 'mastery';
  this.colorGroups = Array.isArray(prefs.colorGroups)
   ? prefs.colorGroups.filter((g) => g && typeof g === 'object').slice(0, 12)
   : [];
  this.onlyIsolated = false;
  this.hideIsolated = Boolean(prefs.hideIsolated);
  this.subjectFilter = '';
  this.searchQuery = '';
  this._parsedQuery = { terms: [], raw: '' };
  this.showArrows = prefs.showArrows !== false;
  this.textFade = Number.isFinite(Number(prefs.textFade)) ? Number(prefs.textFade) : 0.55;
  this.nodeScale = Number.isFinite(Number(prefs.nodeScale)) ? Number(prefs.nodeScale) : 1.0;
  this.linkWidthScale = Number.isFinite(Number(prefs.linkWidthScale)) ? Number(prefs.linkWidthScale) : 1.0;
  this.forces = {
   center: Number.isFinite(Number(prefs.forces?.center)) ? Number(prefs.forces.center) : DEFAULT_FORCES.center,
   repel: Number.isFinite(Number(prefs.forces?.repel)) ? Number(prefs.forces.repel) : DEFAULT_FORCES.repel,
   link: Number.isFinite(Number(prefs.forces?.link)) ? Number(prefs.forces.link) : DEFAULT_FORCES.link,
   distance: Number.isFinite(Number(prefs.forces?.distance)) ? Number(prefs.forces.distance) : DEFAULT_FORCES.distance,
  };
  this._lastVisibleIds = null;
  this._lastCanvasW = 1024;
  this.selected = null;
  this.hover = null;
  this.pathIds = [];
  this.wasmActive = false;
  this.worker = null;
  this.raf = 0;
  this.noteOverlayOpen = Boolean(prefs.noteOverlayOpen);
  this.displayPanelOpen = false;
  this.overlayEditing = false;
  this.overlayData = null;
  this._celebrations = [];
  this._knownNodeIds = null;
  this._pendingAchieve = null;
  this._achieveTimer = 0;
  this.viewMode = 'graph'; // graph | list
  this.gridMode = prefs.gridMode === 'grid' ? 'grid' : 'dots'; // dots | grid
  this.collapsedSubjects = false;
  this._userTouchedCollapse = false;
  this.expandedSubjects = new Set();
  this.collapsedHubSubjects = new Set();
  this.expandedTagIds = new Set();
  this._pointerScreen = { x: -9999, y: -9999, inside: false };
  this._prevHudCounts = null;
  this._entranceStart = 0;
  this._morphStart = 0;
  this._morphReverse = false;
  this._branchAnim = null;
  this._edgeDrawAnims = [];
  this._drawerOrigin = null;
  this._escHandler = null;
  this._docClickHandler = null;
  this._forceDebounceTimer = 0;
  this._longPressTimer = 0;
  this._lastTapInfo = { id: '', ts: 0 };
  this._timelapse = { active: false, playing: false, cursor: 0, speed: 1, sortedIds: [], timer: 0 };
  this._dirty = true;
  this._drawFn = null;
  this._ro = null;
  this._mo = null;
  this._forceLayoutSig = '';
  this._forceLayoutPending = false;
  this._labelCache = new Map();
  this._dotPatternCache = { key: '', pattern: null };
  this._layoutMetrics = { w: 1024, h: 640, hudTop: 68, legendBot: 70 };
  this._isInteracting = false;
  this._interactTimer = 0;
  this._visDirty = true;
  this._visCacheSig = '';
  this._cachedLastVis = null;
  this._subjectColorCache = { sig: '', map: new Map() };
  this._hoverRaf = 0;
  this._pendingHoverPos = null;
 }

 _persistPrefs() {
  saveGraphPrefs({
   layout: this.layout,
   tierMode: this.tierMode,
   lastNonNotesTier: this._lastNonNotesTier,
   graphPerspective: this.graphPerspective,
   showSubjectHubs: this.showSubjectHubs,
   showNoteNodes: this.showNoteNodes,
   showUntaggedNotes: this.showUntaggedNotes,
   showUnresolved: this.showUnresolved,
   showTagsInNotesMode: this.showTagsInNotesMode,
   showAI: this.showAI,
   scopeHops: this.scopeHops,
   scopeDir: this.scopeDir,
   colorMode: this.colorMode,
   colorGroups: this.colorGroups.map(({ id, query, colorKey }) => ({ id, query, colorKey })),
   hideIsolated: this.hideIsolated,
   showArrows: this.showArrows,
   textFade: this.textFade,
   nodeScale: this.nodeScale,
   linkWidthScale: this.linkWidthScale,
   forces: this.forces,
   noteOverlayOpen: this.noteOverlayOpen,
   gridMode: this.gridMode,
  });
 }

 async show(focusTarget = null) {
  this.hide();
  const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  this.root.innerHTML = `
   <div class="graph-stage">
    <canvas id="graphCanvas" style="touch-action:none"></canvas>
    <div class="graph-hud-top" id="graphHudTop">
     <div class="kw-graph-mob-bar">
      <button type="button" class="icon-btn kw-mob-menu-btn kw-mob-circle-btn" id="btnGraphMobNav" data-open-mob-nav="1" title="打开导航菜单" aria-label="打开导航菜单">${ICONS.menu}</button>
      <div class="kw-graph-mob-search">
       <span class="kw-graph-mob-search-ico">${ICONS.search}</span>
       <input class="input" id="gQuickSearchInpMob" value="${esc(this.searchQuery || '')}" placeholder="搜知识点、#标签…" aria-label="搜索知识网" autocomplete="off">
      </div>
      <button type="button" class="icon-btn kw-mob-circle-btn" id="btnGraphMobTimelapse" title="知识生长回放" aria-label="知识生长回放"><svg class="kw-ico" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round"><polygon points="6.5,4.8 15.8,10 6.5,15.2"/></svg></button>
      <button type="button" class="icon-btn kw-mob-circle-btn ${this.displayPanelOpen ? 'on' : ''}" id="btnGraphMobFilter" title="筛选与视图设置" aria-label="筛选与视图设置">${ICONS.filter}</button>
      <button type="button" class="icon-btn kw-mob-circle-btn ${this.viewMode === 'list' ? 'on' : ''}" id="btnGraphMobListToggle" title="${this.viewMode === 'list' ? '切回图谱画布' : '切换为三级列表'}" aria-label="切换画布与列表">${this.viewMode === 'list' ? ICONS.navGraph : ICONS.listTree}</button>
     </div>
     <div class="graph-hud-primary hide-on-mobile">
      <b class="graph-hud-title" style="display:inline-flex;align-items:center;gap:7px"><span style="color:var(--accent);display:inline-flex">${ICONS.navGraph}</span><span>知识网</span></b>
      <span class="hidden" id="graphNodeCountLbl" aria-hidden="true"></span>
      <div class="seg kw-graph-persp-seg" id="gPerspectiveSeg" role="tablist" aria-label="知识网视角切换">
       <button type="button" role="tab" aria-selected="${this.graphPerspective === 'concepts' ? 'true' : 'false'}" data-persp="concepts" class="${this.graphPerspective === 'concepts' ? 'on' : ''}" title="仅展示学习概念与前置/关联边，不含孤立笔记叶节点">学习概念网</button>
       <button type="button" role="tab" aria-selected="${this.graphPerspective === 'notes' ? 'true' : 'false'}" data-persp="notes" class="${this.graphPerspective === 'notes' ? 'on' : ''}" title="仅看自己写的笔记、[[双链]] 与同 #Tag 关联">笔记双链网</button>
       <button type="button" role="tab" aria-selected="${this.graphPerspective === 'fused' ? 'true' : 'false'}" data-persp="fused" class="${this.graphPerspective === 'fused' ? 'on' : ''}" title="同时展示学习概念与笔记，通过 #Tag 桥接边耦合连网">概念×笔记融合</button>
      </div>
      <div class="seg" id="gLayoutSeg">
       <button type="button" data-l="force" class="${this.viewMode === 'graph' && this.layout === 'force' ? 'on' : ''}" title="按力导向星图展示学科、分支与笔记双链网络"><span class="kw-gseg-ico" aria-hidden="true">${ICONS.forceLayout}</span><span>关联图</span></button>
       <button type="button" data-l="tree" class="${this.viewMode === 'graph' && this.layout === 'tree' ? 'on' : ''}" title="按学科 → 分支 Tag → 笔记与前置关系展示脉络树"><span class="kw-gseg-ico" aria-hidden="true">${ICONS.treeLayout}</span><span>脉络树</span></button>
       <button type="button" data-l="list" class="${this.viewMode === 'list' ? 'on' : ''}" title="按学科 → 分支 → 笔记三级列表查看"><span class="kw-gseg-ico" aria-hidden="true">${ICONS.listTree}</span><span>列表</span></button>
      </div>
      <button type="button" class="pill-select kw-graph-subj-btn ${this.subjectFilter ? 'is-active' : ''}" id="btnGraphSubjectFilter" aria-haspopup="listbox" aria-label="按学科筛选" title="按学科筛选画布与列表">
       <span class="pill-lbl" id="btnGraphSubjectFilterLbl">${esc(this.subjectFilter ? cleanGraphSubject(this.subjectFilter) : '全部学科')}</span>${CHEV_SVG}
      </button>
      <div class="kw-graph-search-wrap">
       <input class="input" id="gQuickSearchInp" value="${esc(this.searchQuery || '')}" placeholder="搜索概念或 #标签…" aria-label="搜知识点或标签" autocomplete="off">
       <button type="button" class="kw-graph-search-clr ${this.searchQuery ? '' : 'hidden'}" id="btnGraphClearSearch" aria-label="清空搜索" title="清空筛选">${ICONS.close}</button>
      </div>
      <div style="margin-left:auto;display:inline-flex;align-items:center;gap:6px">
       <button type="button" class="btn sm ghost" id="btnGraphHudTimelapse" title="按时间顺序播放知识网生长回放">
        <svg class="kw-ico" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" style="width:13px;height:13px"><polygon points="6.5,4.8 15.8,10 6.5,15.2"/></svg><span>生长回放</span>
       </button>
       <button type="button" class="btn sm ${this.displayPanelOpen ? 'on' : ''}" id="btnGraphDisplayToggle" title="筛选层级、分组着色、显示与物理引擎微调">
        ${ICONS.tune}<span>显示</span>
       </button>
       <button type="button" class="btn sm primary" id="btnAddConcept" title="新建概念" aria-label="新建概念">${ICONS.plus}<span>概念</span></button>
       <button type="button" class="icon-btn" id="btnGraphMoreMenu" title="易混辨析、资料同步与摘要重建" aria-label="更多图谱操作">${ICONS.more}</button>
      </div>
      <div class="hidden" aria-hidden="true">
       <select id="gSubjectFilterSelect" tabindex="-1"><option value="">全部学科</option></select>
       <button type="button" id="btnFitGraph"></button>
       <button type="button" id="btnConfusablePairs"></button>
       <button type="button" id="btnSyncGraphSources"></button>
       <button type="button" id="btnBuildPyramid"></button>
      </div>
     </div>
     <div class="graph-mastery-strip hidden" id="graphMasteryStrip" data-edge-fade="x"></div>
    </div>

    <div class="graph-empty-card hidden" id="graphEmptyState">
     <div style="color:var(--accent);margin-bottom:8px;display:inline-flex">${ICONS.navGraph}</div>
     <b style="font-size:16px;display:block" id="graphEmptyTitle">当前还没有已学知识或笔记节点</b>
     <p class="muted" id="graphEmptyDesc" style="font-size:13px;margin:6px 0 14px;line-height:1.65">
      ${
       isMob
        ? '新建任意笔记、添加 #学科/分支/概念 标签或开始学习后，这里会自动长出三级知识网。'
        : '知识网自动以“学科 → 分支 Tag → 笔记”三级呈现（任意笔记均可直接上画布，加 #学科/分支/概念 标签可自动归类建链）。'
      }
     </p>
     <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
      <button type="button" class="btn primary" id="btnGraphAiGoal">${isMob ? '定个目标，自动搭起知识网' : '定个目标，自动搭起知识脉络'}</button>
      <button type="button" class="btn sm hidden" id="btnGraphShowPlannedEmpty">临时显示待学规划节点</button>
      <button type="button" class="btn sm" id="btnGraphEmptyAdd">手动添加知识点</button>
     </div>
    </div>

    <div class="graph-zoom-ctrl${this.viewMode === 'list' ? ' hidden' : ''}">
     <button type="button" class="icon-btn" id="btnGraphZoomIn" title="放大" aria-label="放大">${ICONS.plus}</button>
     <button type="button" class="icon-btn" id="btnGraphZoomOut" title="缩小" aria-label="缩小"><svg class="kw-ico" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"><path d="M4.5 10h11"/></svg></button>
     <button type="button" class="icon-btn" id="btnGraphZoomFit" title="适应视图" aria-label="适应视图">${ICONS.expandWin}</button>
    </div>

    <div class="graph-timelapse-bar hidden" id="graphTimelapseBar" role="region" aria-label="知识生长回放">
     <button type="button" class="btn sm primary" id="btnTlPlayPause">暂停</button>
     <input type="range" id="gTlScrubber" min="1" max="1" value="1" aria-label="回放时间进度">
     <span class="tiny mono kw-num" id="gTlCounter">0/0</span>
     <button type="button" class="btn sm ghost" id="btnTlSpeed">1×</button>
     <button type="button" class="icon-btn" id="btnTlClose" title="退出回放" aria-label="退出回放">${ICONS.close}</button>
    </div>

    <div class="graph-legend-box${this.viewMode === 'list' ? ' hidden' : ''}" id="graphLegendBox">
     <div class="seg kw-graph-mob-persp" id="gPerspectiveDockMob" role="tablist" aria-label="知识网视角切换">
      <button type="button" data-persp="concepts" class="${this.graphPerspective === 'concepts' ? 'on' : ''}">概念网</button>
      <button type="button" data-persp="notes" class="${this.graphPerspective === 'notes' ? 'on' : ''}">笔记网</button>
      <button type="button" data-persp="fused" class="${this.graphPerspective === 'fused' ? 'on' : ''}">融合</button>
     </div>
     <button type="button" class="graph-legend-toggle" id="btnGraphLegendToggle" data-open-dir="up" aria-expanded="false" title="查看节点状态图例">
      <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><circle cx="10" cy="10" r="2.2" fill="currentColor" stroke="none"/></svg>
      <span>图例</span>
      <svg class="kw-fold-chev dir-up" viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
     </button>
     <div class="graph-legend-row" id="graphLegendRow">
      <span class="gl-item" style="color:var(--ink)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="7"/><circle cx="10" cy="10" r="4.2"/></svg>学科</span>
      <span class="gl-item" style="color:var(--idea)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M10 3.2L16.8 10L10 16.8L3.2 10Z"/></svg>分支</span>
      <span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="4" width="12" height="12" rx="3"/></svg>笔记</span>
      <span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="2.3" fill="currentColor" stroke="none"/></svg>学习中</span>
      <span class="gl-item" style="color:var(--err)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10" cy="10" r="6" fill="currentColor" fill-opacity="0.2"/><path d="M10 6.8v3.6M10 13.1h.01" stroke-linecap="round"/></svg>红区警示</span>
      <span class="gl-item" style="color:var(--warn)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="3.2"/></svg>待巩固</span>
      <span class="gl-item" style="color:var(--ok)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="10" cy="10" r="6" fill="currentColor" fill-opacity="0.24"/><path d="M7.3 10.2l1.8 1.8 3.6-3.7" stroke-linecap="round" stroke-linejoin="round"/></svg>已掌握</span>
      <span class="gl-item" style="color:var(--ink-3)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="2.4 2.4"><circle cx="10" cy="10" r="5.5"/></svg>待创建</span>
      <span class="gl-item hidden" id="glPendingItem"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-dasharray="2.4 2.4"><circle cx="10" cy="10" r="6"/></svg>待学规划</span>
      <span class="tiny hide-on-mobile">双击直达 · 右键菜单 · 滚轮缩放</span>
      <span class="tiny mono hide-on-mobile" id="wasmBadge" style="opacity:0.65"></span>
     </div>
    </div>
    <div class="graph-list-layer ${this.viewMode === 'list' ? '' : 'hidden'}" id="graphListLayer"></div>
    <div class="graph-ctx-menu hidden" id="graphContextMenu" role="menu"></div>
    <div class="graph-achieve-toast hidden" id="graphAchievementBadge" role="status" aria-live="polite"></div>
    <div class="graph-note-overlay hidden" id="graphNoteOverlay"></div>
    <div class="graph-drawer-backdrop hidden" id="graphDrawerBackdrop"></div>
    <div class="graph-drawer hidden" id="graphDrawer"></div>
    <div class="graph-disp-backdrop hidden" id="graphDisplayBackdrop"></div>
    <div class="kw-graph-disp-pop ${this.displayPanelOpen ? '' : 'hidden'}" id="graphDisplayPanel">
     <div class="kw-gdp-mob-head">
      <b>视图与筛选</b>
      <button type="button" class="icon-btn kw-mob-circle-btn" id="btnGraphDispCloseMob" aria-label="关闭筛选">${ICONS.close}</button>
     </div>
     <div class="kw-gdp-mob-quick">
      <div class="kw-gdp-row">
       <span class="tiny">视角</span>
       <div class="seg" id="gPerspectiveSegMob">
        <button type="button" data-persp="concepts" class="${this.graphPerspective === 'concepts' ? 'on' : ''}">概念网</button>
        <button type="button" data-persp="notes" class="${this.graphPerspective === 'notes' ? 'on' : ''}">笔记网</button>
        <button type="button" data-persp="fused" class="${this.graphPerspective === 'fused' ? 'on' : ''}">融合</button>
       </div>
      </div>
      <div class="kw-gdp-row">
       <span class="tiny">排布</span>
       <div class="seg" id="gLayoutSegMob">
        <button type="button" data-l="force" class="${this.viewMode === 'graph' && this.layout === 'force' ? 'on' : ''}">关联图</button>
        <button type="button" data-l="tree" class="${this.viewMode === 'graph' && this.layout === 'tree' ? 'on' : ''}">脉络树</button>
        <button type="button" data-l="list" class="${this.viewMode === 'list' ? 'on' : ''}">列表</button>
       </div>
      </div>
      <div class="kw-gdp-row">
       <span class="tiny">学科</span>
       <button type="button" class="btn sm" id="btnGraphMobSubjPick">${esc(this.subjectFilter ? cleanGraphSubject(this.subjectFilter) : '全部学科')}</button>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
       <button type="button" class="btn sm primary" id="btnGraphMobAddConcept">${ICONS.plus}<span>新建概念</span></button>
       <button type="button" class="btn sm" id="btnGraphMobFit">适应全屏</button>
       <button type="button" class="btn sm ghost" id="btnGraphMobRefresh">刷新图谱</button>
      </div>
     </div>
     <details class="kw-gdp-sec" open>
      <summary class="kw-gdp-sum">层级与筛选</summary>
      <div class="kw-gdp-body">
       <div class="kw-gdp-row">
        <span class="tiny">拓扑层级</span>
        <div class="seg" id="gTierSeg">
         <button type="button" data-tier="auto" class="${this.tierMode === 'auto' ? 'on' : ''}" title="笔记 ≤ ${AUTO_FULL_NOTE_LIMIT} 篇展开三级，大库自动收拢到分支">智能</button>
         <button type="button" data-tier="branch" class="${this.tierMode === 'branch' ? 'on' : ''}" title="学科 → 分支 Tag（点击分支懒展开下属笔记）">到分支</button>
         <button type="button" data-tier="full" class="${this.tierMode === 'full' ? 'on' : ''}" title="始终展开学科 → 分支 Tag → 全部笔记">全三级</button>
         <button type="button" data-tier="notes" class="${this.tierMode === 'notes' ? 'on' : ''}" title="Obsidian 纯笔记双链视图">纯笔记</button>
        </div>
       </div>
       <div class="kw-gdp-row">
        <span class="tiny">局部视野</span>
        <div class="seg" id="gScopeSeg">
         <button type="button" data-hops="0" class="${this.scopeHops === 0 ? 'on' : ''}">全局</button>
         <button type="button" data-hops="1" class="${this.scopeHops === 1 ? 'on' : ''}">1 跳</button>
         <button type="button" data-hops="2" class="${this.scopeHops === 2 ? 'on' : ''}">2 跳</button>
         <button type="button" data-hops="3" class="${this.scopeHops === 3 ? 'on' : ''}">3 跳</button>
        </div>
       </div>
       <div class="kw-gdp-row ${this.scopeHops > 0 ? '' : 'hidden'}" id="gScopeDirRow">
        <span class="tiny">连线方向</span>
        <div class="seg" id="gScopeDirSeg">
         <button type="button" data-dir="both" class="${this.scopeDir === 'both' ? 'on' : ''}">全部</button>
         <button type="button" data-dir="in" class="${this.scopeDir === 'in' ? 'on' : ''}">仅入链</button>
         <button type="button" data-dir="out" class="${this.scopeDir === 'out' ? 'on' : ''}">仅出链</button>
        </div>
       </div>
       <div class="kw-gdp-switches">
        <label class="switch"><input type="checkbox" id="gShowSubjHubsChk" ${this.showSubjectHubs ? 'checked' : ''}><span class="track"></span><span>显示学科总节点</span></label>
        <label class="switch"><input type="checkbox" id="gShowNoteNodesChk" ${this.showNoteNodes ? 'checked' : ''}><span class="track"></span><span>显示笔记叶节点</span></label>
        <label class="switch"><input type="checkbox" id="gShowUntaggedChk" ${this.showUntaggedNotes ? 'checked' : ''}><span class="track"></span><span>包含无 Tag 笔记</span></label>
        <label class="switch"><input type="checkbox" id="gShowUnresolvedChk" ${this.showUnresolved ? 'checked' : ''}><span class="track"></span><span id="gShowUnresolvedLbl">显示未创建双链</span></label>
        <label class="switch"><input type="checkbox" id="gHideIsolatedChk" ${this.hideIsolated ? 'checked' : ''}><span class="track"></span><span>隐藏孤立节点</span></label>
        <label class="switch"><input type="checkbox" id="gIsolatedChk" ${this.onlyIsolated ? 'checked' : ''}><span class="track"></span><span id="gIsolatedLbl">仅看孤立节点</span></label>
        <label class="switch"><input type="checkbox" id="gShowUnlearnedChk" ${this.showUnlearned ? 'checked' : ''}><span class="track"></span><span id="gShowUnlearnedLbl">显示未学规划节点</span></label>
        <label class="switch"><input type="checkbox" id="gShowAiChk" ${this.showAI ? 'checked' : ''}><span class="track"></span><span>显示 AI 推测关联</span></label>
        <label class="switch"><input type="checkbox" id="gCollapseSubjChk" ${this.collapsedSubjects ? 'checked' : ''}><span class="track"></span><span>关联图按学科折叠</span></label>
        <label class="switch"><input type="checkbox" id="gNoteOverlayChk" ${this.noteOverlayOpen ? 'checked' : ''}><span class="track"></span><span>点击叠览关联笔记</span></label>
       </div>
       <div class="tiny kw-gdp-hint">查询语法：<span class="kw-gdp-syntax">#标签</span> · <span class="kw-gdp-syntax">path:目录</span> · <span class="kw-gdp-syntax">subject:学科</span> · <span class="kw-gdp-syntax">is:note</span> · <span class="kw-gdp-syntax">-排除</span></div>
      </div>
     </details>

     <details class="kw-gdp-sec">
      <summary class="kw-gdp-sum">分组着色</summary>
      <div class="kw-gdp-body">
       <div class="kw-gdp-row">
        <span class="tiny">节点配色</span>
        <div class="seg" id="gColorSeg">
         <button type="button" data-cm="mastery" class="${this.colorMode === 'mastery' ? 'on' : ''}">掌握度</button>
         <button type="button" data-cm="subject" class="${this.colorMode === 'subject' ? 'on' : ''}">学科</button>
         <button type="button" data-cm="groups" class="${this.colorMode === 'groups' ? 'on' : ''}">分组</button>
        </div>
       </div>
       <div id="gColorGroupsHost" class="kw-gdp-groups"></div>
       <button type="button" class="btn sm ghost" id="btnAddColorGroup" style="width:100%">+ 添加自定义色组</button>
      </div>
     </details>

     <details class="kw-gdp-sec">
      <summary class="kw-gdp-sum">显示与回放</summary>
      <div class="kw-gdp-body">
       <div class="kw-gdp-row">
        <span class="tiny">画布底纹</span>
        <div class="seg" id="gGridSeg">
         <button type="button" data-gm="dots" class="${this.gridMode === 'dots' ? 'on' : ''}">细点阵</button>
         <button type="button" data-gm="grid" class="${this.gridMode === 'grid' ? 'on' : ''}">细线格</button>
        </div>
       </div>
       <label class="switch"><input type="checkbox" id="gShowArrowsChk" ${this.showArrows ? 'checked' : ''}><span class="track"></span><span>显示方向箭头</span></label>
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">文字淡出阈值</span><span class="tiny mono kw-num" id="gTextFadeVal">${this.textFade.toFixed(2)}</span></div>
        <input type="range" id="gTextFadeSlider" min="0.15" max="1.35" step="0.05" value="${this.textFade}" aria-label="文字淡出阈值">
       </div>
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">节点尺寸</span><span class="tiny mono kw-num" id="gNodeScaleVal">${Math.round(this.nodeScale * 100)}%</span></div>
        <input type="range" id="gNodeScaleSlider" min="0.65" max="1.6" step="0.05" value="${this.nodeScale}" aria-label="节点尺寸">
       </div>
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">连线粗细</span><span class="tiny mono kw-num" id="gLinkWidthVal">${Math.round(this.linkWidthScale * 100)}%</span></div>
        <input type="range" id="gLinkWidthSlider" min="0.5" max="2.2" step="0.1" value="${this.linkWidthScale}" aria-label="连线粗细">
       </div>
       <button type="button" class="btn sm" id="btnGraphTimelapse" style="width:100%">▶ 播放知识生长回放</button>
      </div>
     </details>

     <details class="kw-gdp-sec">
      <summary class="kw-gdp-sum">物理引擎（关联图）</summary>
      <div class="kw-gdp-body">
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">中心引力</span><span class="tiny mono kw-num" id="gForceCenterVal">${this.forces.center.toFixed(2)}</span></div>
        <input type="range" id="gForceCenter" min="0.2" max="2.5" step="0.1" value="${this.forces.center}" aria-label="中心引力">
       </div>
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">节点排斥力</span><span class="tiny mono kw-num" id="gForceRepelVal">${this.forces.repel.toFixed(2)}</span></div>
        <input type="range" id="gForceRepel" min="0.3" max="2.5" step="0.1" value="${this.forces.repel}" aria-label="节点排斥力">
       </div>
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">连线弹力</span><span class="tiny mono kw-num" id="gForceLinkVal">${this.forces.link.toFixed(2)}</span></div>
        <input type="range" id="gForceLink" min="0.2" max="2.5" step="0.1" value="${this.forces.link}" aria-label="连线弹力">
       </div>
       <div class="kw-gdp-slider">
        <div class="row-between"><span class="tiny">连线距离</span><span class="tiny mono kw-num" id="gForceDistVal">${this.forces.distance.toFixed(2)}</span></div>
        <input type="range" id="gForceDist" min="0.5" max="2.0" step="0.05" value="${this.forces.distance}" aria-label="连线距离">
       </div>
       <button type="button" class="btn sm ghost" id="btnResetForces" style="width:100%">恢复默认物理参数</button>
      </div>
     </details>
    </div>
   </div>
  `;

  this._renderColorGroupsEditor();
  this._syncGraphLegend();
  this._syncGraphHudOffset();
  if (typeof ResizeObserver === 'function') {
   const hudEl = this.root.querySelector('#graphHudTop');
   if (hudEl) {
    this._hudRo?.disconnect();
    this._hudRo = new ResizeObserver(() => this._syncGraphHudOffset());
    this._hudRo.observe(hudEl);
   }
  }
  this.bindEvents();
  this.startRenderLoop();
  await this.reloadData();
  if (focusTarget) {
   const hit =
    this.byId.get(focusTarget) ||
    this.nodes.find((n) => String(n.name || '').toLowerCase() === String(focusTarget).toLowerCase());
   if (hit) {
    this.selected = hit;
    this._glideCameraTo(hit.x, hit.y, Math.max(this.cam.k, 0.95));
    this.renderDrawer(hit);
   }
  }
 }

 _syncGraphHudOffset() {
  const stage = this.root?.querySelector('.graph-stage');
  const hud = this.root?.querySelector('#graphHudTop');
  if (!stage || !hud) return;
  const stageR = stage.getBoundingClientRect();
  const hudR = hud.getBoundingClientRect();
  if (hudR.height > 0) {
   const bottomPx = Math.max(60, Math.round(hudR.bottom - stageR.top + 10));
   stage.style.setProperty('--graph-hud-bottom', `${bottomPx}px`);
  }
 }

 hide() {
  this.displayPanelOpen = false;
  clearTimeout(this._drawerBackdropTimer);
  try { this._drawerAnim?.cancel?.(); } catch {}
  this._drawerAnim = null;
  if (this._hudRo) {
   this._hudRo.disconnect();
   this._hudRo = null;
  }
  this._reloadSeq = (this._reloadSeq || 0) + 1;
  this._overlaySeq = (this._overlaySeq || 0) + 1;
  this._stopTimelapse(false);
  this._closeContextMenu();
  if (this.raf) {
   cancelAnimationFrame(this.raf);
   this.raf = 0;
  }
  if (this._hoverRaf) {
   cancelAnimationFrame(this._hoverRaf);
   this._hoverRaf = 0;
  }
  this._pendingHoverPos = null;
  if (this._interactTimer) {
   clearTimeout(this._interactTimer);
   this._interactTimer = 0;
  }
  if (this._achieveTimer) {
   clearTimeout(this._achieveTimer);
   this._achieveTimer = 0;
  }
  if (this._forceDebounceTimer) {
   clearTimeout(this._forceDebounceTimer);
   this._forceDebounceTimer = 0;
  }
  if (this._longPressTimer) {
   clearTimeout(this._longPressTimer);
   this._longPressTimer = 0;
  }
  if (this._ro) {
   this._ro.disconnect();
   this._ro = null;
  }
  if (this._mo) {
   this._mo.disconnect();
   this._mo = null;
  }
  if (this._escHandler) {
   window.removeEventListener('keydown', this._escHandler);
   this._escHandler = null;
  }
  if (this._docClickHandler) {
   document.removeEventListener('pointerdown', this._docClickHandler);
   this._docClickHandler = null;
  }
 }

 _currentGraphSig() {
  const f = this.forces || DEFAULT_FORCES;
  return `${this.nodes.length}|${this.links.length}|${this.showUnlearned ? 1 : 0}|${this.graphPerspective}|${this.effectiveTier}|${this.showSubjectHubs ? 1 : 0}|${this.showNoteNodes ? 1 : 0}|${this.showUntaggedNotes ? 1 : 0}|${this.showUnresolved ? 1 : 0}|${f.center.toFixed(2)},${f.repel.toFixed(2)},${f.link.toFixed(2)},${f.distance.toFixed(2)}|${this.nodes[0]?.id || ''}|${this.nodes[this.nodes.length - 1]?.id || ''}`;
 }

 _syncPerspectiveUi() {
  this.root?.querySelectorAll('#gPerspectiveSeg button[data-persp], #gPerspectiveSegMob button[data-persp], #gPerspectiveDockMob button[data-persp]').forEach((b) => {
   const on = b.dataset.persp === this.graphPerspective;
   b.classList.toggle('on', on);
   b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  this.root?.querySelectorAll('#gTierSeg button[data-tier]').forEach((b) => {
   b.classList.toggle('on', b.dataset.tier === this.tierMode);
  });
  this.root?.querySelectorAll('#gPerspectiveSeg, #gPerspectiveSegMob, #gPerspectiveDockMob, #gTierSeg').forEach((seg) => {
   seg._kwSyncGlide?.(true);
  });
  const noteChk = this.root?.querySelector('#gShowNoteNodesChk');
  if (noteChk) noteChk.checked = this.graphPerspective !== 'concepts' && this.showNoteNodes;
 }

 _buildCleanedSubjectGroups(nodes, rawNames = []) {
  const grouped = new Map();
  const registerRaw = (rawSubj, countDelta = 0) => {
   const norm = normalizeSubjectLabel(rawSubj);
   const key = subjectDedupKey(norm);
   if (!grouped.has(key)) {
    grouped.set(key, { key, rawSet: new Set(), count: 0 });
   }
   const entry = grouped.get(key);
   entry.rawSet.add(norm);
   entry.count += countDelta;
  };
  for (const s of rawNames || []) registerRaw(s, 0);
  for (const n of nodes || []) {
   if (n.kind === 'idea' || n.kind === 'subject_hub') continue;
   registerRaw(n.subject, 1);
  }
  const pickLabel = (rawSet) => {
   const list = [...rawSet];
   list.sort((a, b) => {
    const ca = cleanGraphSubject(a);
    const cb = cleanGraphSubject(b);
    const penA = (/[\/,，、]/.test(a) ? 2 : 0) + (/(?:冲刺|备考|合集)$/.test(a) ? 1 : 0);
    const penB = (/[\/,，、]/.test(b) ? 2 : 0) + (/(?:冲刺|备考|合集)$/.test(b) ? 1 : 0);
    if (penA !== penB) return penA - penB;
    return ca.length - cb.length || ca.localeCompare(cb, 'zh-CN');
   });
   const canonicalRaw = list[0] || '未分类';
   return { value: canonicalRaw, displayName: cleanGraphSubject(canonicalRaw) };
  };
  const out = [];
  for (const entry of grouped.values()) {
   const { value, displayName } = pickLabel(entry.rawSet);
   out.push({
    key: entry.key,
    value,
    displayName,
    rawSet: entry.rawSet,
    count: entry.count,
   });
  }
  out.sort((a, b) => b.count - a.count || a.displayName.localeCompare(b.displayName, 'zh-CN'));
  return out;
 }

 _matchesSubjectFilter(subjRaw) {
  if (!this.subjectFilter) return true;
  const norm = normalizeSubjectLabel(subjRaw);
  if (norm === this.subjectFilter) return true;
  const grp = (this._subjectGroups || []).find(
   (g) => g.value === this.subjectFilter || g.rawSet.has(this.subjectFilter)
  );
  if (grp && grp.rawSet.has(norm)) return true;
  return subjectDedupKey(norm) === subjectDedupKey(this.subjectFilter);
 }

 _syncSubjectFilterUi() {
  const groups = this._subjectGroups || [];
  if (this.subjectFilter) {
   const hit = groups.find((g) => g.value === this.subjectFilter || g.rawSet.has(this.subjectFilter));
   if (!hit) {
    this.subjectFilter = '';
   } else {
    this.subjectFilter = hit.value;
   }
  }
  const btn = this.root?.querySelector('#btnGraphSubjectFilter');
  const lbl = this.root?.querySelector('#btnGraphSubjectFilterLbl');
  const activeGrp = this.subjectFilter ? groups.find((g) => g.value === this.subjectFilter) : null;
  if (btn) {
   btn.classList.toggle('is-active', Boolean(activeGrp));
   btn.title = activeGrp
    ? `当前筛选学科：${activeGrp.displayName}（点击切换或清除）`
    : `按学科筛选画布与列表（共 ${groups.length} 个学科）`;
  }
  if (lbl) {
   lbl.textContent = activeGrp
    ? activeGrp.displayName
    : groups.length > 0
    ? `全部学科 (${groups.length})`
    : '全部学科';
  }
  const mobSubjBtn = this.root?.querySelector('#btnGraphMobSubjPick');
  if (mobSubjBtn) {
   mobSubjBtn.textContent = activeGrp
    ? activeGrp.displayName
    : groups.length > 0
    ? `全部学科 (${groups.length})`
    : '全部学科';
   mobSubjBtn.classList.toggle('on', Boolean(activeGrp));
  }
  const subjSel = this.root?.querySelector('#gSubjectFilterSelect');
  if (subjSel) {
   subjSel.innerHTML = `<option value="">全部学科 (${groups.length})</option>${groups
    .map((g) => `<option value="${esc(g.value)}" ${this.subjectFilter === g.value ? 'selected' : ''}>${esc(g.displayName)}</option>`)
    .join('')}`;
  }
 }

 _setSubjectFilter(nextVal = '') {
  const cleanVal = String(nextVal || '').trim();
  if (cleanVal) {
   const hit = (this._subjectGroups || []).find((g) => g.value === cleanVal || g.rawSet.has(cleanVal));
   this.subjectFilter = hit ? hit.value : cleanVal;
  } else {
   this.subjectFilter = '';
  }
  this._visDirty = true;
  this._syncSubjectFilterUi();
  this.updateMasteryHud();
  this._syncGraphLegend();
  if (this.viewMode === 'list') {
   this.renderListView();
  } else {
   this.requestRender();
   if (this.subjectFilter) {
    const matched = this.nodes.filter((n) => this._matchesSubjectFilter(n.subject));
    if (matched.length) {
     let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
     for (const n of matched) {
      if (n.x < minX) minX = n.x;
      if (n.x > maxX) maxX = n.x;
      if (n.y < minY) minY = n.y;
      if (n.y > maxY) maxY = n.y;
     }
     const cx = (minX + maxX) * 0.5;
     const cy = (minY + maxY) * 0.5;
     const spanX = Math.max(240, maxX - minX + 180);
     const spanY = Math.max(200, maxY - minY + 180);
     const m = this._layoutMetrics || { w: 1024, h: 640 };
     const nextK = Math.max(this._minZoom(), Math.min(1.45, Math.min((m.w - 80) / spanX, (m.h - 160) / spanY)));
     this._glideCameraTo(cx, cy, nextK);
    }
   } else {
    this.fitCamera();
   }
  }
 }

 _measureLayoutBoxes() {
  const cv = this.root?.querySelector('#graphCanvas');
  if (!cv) return;
  const w = cv.clientWidth || this._layoutMetrics.w || 800;
  const h = cv.clientHeight || this._layoutMetrics.h || 600;
  const hudH = this.root.querySelector('.graph-hud-top')?.offsetHeight || 56;
  const legH = this.root.querySelector('.graph-legend-box')?.offsetHeight || 36;
  this._layoutMetrics = {
   w,
   h,
   hudTop: hudH + 16,
   hudTopForce: hudH + 34,
   legendBot: w <= 860 ? 64 : legH + 28,
   legendBotForce: w <= 860 ? 74 : legH + 30,
  };
  this._lastCanvasW = w;
  const listHost = this.root?.querySelector('#graphListLayer');
  if (listHost && hudH > 0) {
   listHost.style.paddingTop = `${Math.max(92, Math.round(hudH + 16))}px`;
  }
 }

 requestRender() {
  this._dirty = true;
  if (this.raf || !this._drawFn) return;
  if (document.hidden || !this.root?.classList.contains('active') || this.viewMode !== 'graph') return;
  this.raf = requestAnimationFrame(this._drawFn);
 }

 _markInteracting() {
  this._isInteracting = true;
  if (this._interactTimer) clearTimeout(this._interactTimer);
  this._interactTimer = setTimeout(() => {
   this._isInteracting = false;
   this._interactTimer = 0;
   this.requestRender();
  }, 130);
 }

 _isActiveKnowledgeNode(n) {
  if (!n) return false;
  if (n.kind === 'subject_hub' || n.kind === 'note_leaf' || n.kind === 'unresolved') return true;
  return isActiveConceptNode(n);
 }

 _isReducedMotion() {
  const ds = document.documentElement.dataset;
  return (
   ds.safeMode === '1' ||
   ds.uiMotion === '0' ||
   ds.animExpressive === '0' ||
   Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
  );
 }

 queuePendingAchievement(info) {
  if (!info) return;
  const payload = {
   id: String(info.id || ''),
   name: String(info.name || ''),
   note_path: String(info.note_path || ''),
   kind: String(info.kind || 'unlock'),
   ts: Date.now(),
  };
  this._pendingAchieve = payload;
  try {
   sessionStorage.setItem(GRAPH_PENDING_ACHIEVE_KEY, JSON.stringify(payload));
  } catch {}
 }

 _consumePendingAchievement() {
  let pending = this._pendingAchieve;
  this._pendingAchieve = null;
  if (!pending) {
   try {
    const raw = sessionStorage.getItem(GRAPH_PENDING_ACHIEVE_KEY);
    if (raw) pending = JSON.parse(raw);
   } catch {}
  }
  try {
   sessionStorage.removeItem(GRAPH_PENDING_ACHIEVE_KEY);
  } catch {}
  if (!pending || (pending.ts && Date.now() - Number(pending.ts) > 120000)) return null;
  return pending;
 }

 _findNodeByRef(ref) {
  if (!ref) return null;
  return (
   (ref.id && this.byId.get(ref.id)) ||
   (ref.note_path && this.nodes.find((n) => n.note_path === ref.note_path)) ||
   (ref.name && this.nodes.find((n) => String(n.name || '').toLowerCase() === String(ref.name).toLowerCase())) ||
   null
  );
 }

 _syncRawNodeMastery(node) {
  const rawMatch = (this._rawGraphData?.nodes || []).find((x) => x.id === node?.id);
  if (!rawMatch || !node) return;
  rawMatch.status = node.status;
  rawMatch.mastery = node.mastery;
  rawMatch.has_debt = node.has_debt;
  rawMatch.decay_reason = node.decay_reason;
  rawMatch.manual_override_active = node.manual_override_active;
  rawMatch.attribution_source = node.attribution_source;
 }

 async reloadData({ celebrateTarget = null, celebrateKind = 'unlock' } = {}) {
  const mySeq = (this._reloadSeq = (this._reloadSeq || 0) + 1);
  if (isMobileUnconfigured()) {
   await hydrateSyncedBundleToMemory().catch(() => null);
   if (mySeq !== this._reloadSeq || !this.root?.isConnected) return;
  }
  const prevActiveIds = this._knownNodeIds ? new Set(this._knownNodeIds) : null;
  const data = await api.get('/api/graph?auto_sync=1').catch(() => ({ nodes: [], links: [], subjects: [] }));
  if (mySeq !== this._reloadSeq || !this.root?.isConnected) return;
  this._rawGraphData = data || { nodes: [], links: [], subjects: [] };
  await this._rebuildFromRaw({ animateEntrance: !celebrateTarget });
  if (mySeq !== this._reloadSeq || !this.root?.isConnected) return;

  const allRaw = this._rawGraphData.nodes || [];
  const allRawNotes = this._rawGraphData.note_nodes || [];
  let hitNode = null;
  let kind = celebrateKind;
  if (celebrateTarget) {
   hitNode = this._findNodeByRef(celebrateTarget);
  } else {
   const pending = this._consumePendingAchievement();
   if (pending) {
    kind = pending.kind || 'note';
    hitNode = this._findNodeByRef(pending);
   } else if (prevActiveIds && prevActiveIds.size > 0) {
    const newlyUnlocked = this.nodes.find(
     (n) => n.kind !== 'subject_hub' && n.kind !== 'unresolved' && this._isActiveKnowledgeNode(n) && !prevActiveIds.has(n.id)
    );
    if (newlyUnlocked) {
     hitNode = newlyUnlocked;
     kind = newlyUnlocked.kind === 'note_leaf' || newlyUnlocked.kind === 'note' || newlyUnlocked.source_kind === 'note' || newlyUnlocked.note_path ? 'note' : 'unlock';
    }
   }
  }
  this._knownNodeIds = new Set([
   ...allRaw.filter((n) => isActiveConceptNode(n)).map((n) => n.id),
   ...allRawNotes.map((nt) => nt.id),
  ]);
  if (hitNode) {
   this._triggerNodeAchievement(hitNode, kind);
  }
 }

 async _rebuildFromRaw({ animateEntrance = false, anchorNodeId = null, preserveCamera = false } = {}) {
  const raw = this._rawGraphData || { nodes: [], links: [], subjects: [], note_nodes: [], note_links: [], unresolved_links: [] };
  this.subjects = raw.subjects || [];
  const prevCam = { x: Number(this.cam?.x || 0), y: Number(this.cam?.y || 0), k: Math.max(0.1, Number(this.cam?.k || 1)) };
  const prevAnchorNode = anchorNodeId ? this.byId.get(anchorNodeId) : null;
  const anchorScreenOffset =
   prevAnchorNode && Number.isFinite(prevAnchorNode.x) && Number.isFinite(prevAnchorNode.y)
    ? {
       dx: (prevAnchorNode.x - prevCam.x) * prevCam.k,
       dy: (prevAnchorNode.y - prevCam.y) * prevCam.k,
       wx: prevAnchorNode.x,
       wy: prevAnchorNode.y,
      }
    : null;

  const proj = buildGraphProjection(raw, {
   perspective: this.graphPerspective,
   tierMode:
    this.graphPerspective === 'notes'
     ? 'notes'
     : this.graphPerspective === 'fused' && this.tierMode === 'auto'
     ? 'full'
     : this.tierMode,
   showUnlearned: this.showUnlearned,
   showAI: this.showAI,
   showSubjectHubs: this.showSubjectHubs,
   showNoteNodes: this.graphPerspective === 'concepts' ? false : this.showNoteNodes,
   showUntaggedNotes: this.showUntaggedNotes,
   showUnresolved: this.showUnresolved,
   showTagsInNotesMode: this.showTagsInNotesMode,
   collapsedHubSubjects: this.collapsedHubSubjects,
   expandedTagIds: this.expandedTagIds,
  });

  this.effectiveTier = proj.effectiveTier;
  this.hiddenUnlearnedCount = proj.hiddenUnlearnedCount;
  this._projectionMeta = {
   totalNoteCount: proj.totalNoteCount,
   keptNoteCount: proj.keptNoteCount,
   unresolvedCount: proj.unresolvedCount,
   subjectNames: proj.subjectNames || [],
  };

  // 动态清洗去重并同步顶部自定义学科筛选按钮 + 隐藏兼容 select
  this._subjectGroups = this._buildCleanedSubjectGroups(proj.nodes || [], proj.subjectNames || []);
  this._syncSubjectFilterUi();
  this._syncPerspectiveUi();
  const unresLbl = this.root?.querySelector('#gShowUnresolvedLbl');
  if (unresLbl) {
   unresLbl.textContent = proj.unresolvedCount ? `显示未创建双链 (${proj.unresolvedCount})` : '显示未创建双链';
  }

  const filteredRawNodes = proj.nodes || [];
  const filteredRawLinks = proj.links || [];

  const subjCounts = new Map();
  for (const n of filteredRawNodes) {
   if (n.kind === 'idea') continue;
   const sk = normalizeSubjectLabel(n.subject);
   subjCounts.set(sk, (subjCounts.get(sk) || 0) + 1);
  }
  const subjNames = [...subjCounts.keys()].sort((a, b) => (subjCounts.get(b) || 0) - (subjCounts.get(a) || 0));
  const subjIndexMap = new Map(subjNames.map((s, idx) => [s, idx]));
  const totalSubjNodes = Math.max(1, filteredRawNodes.length);
  const subjCenters = {};
  if (subjNames.length === 1) {
   subjCenters[subjNames[0]] = [0, 0];
  } else if (subjNames.length <= 12) {
   // 按学科体量 √N 自适应分配星系轨道弧度，并随总节点规模动态外扩星系半径，杜绝数百节点挤在 410×310 内撞团
   const weights = subjNames.map((s) => Math.sqrt(subjCounts.get(s) || 1) + 2.2);
   const totalW = weights.reduce((acc, v) => acc + v, 0) || 1;
   const baseOrbit = Math.max(390, 210 + Math.sqrt(totalSubjNodes) * 44);
   let accAngle = -Math.PI / 2;
   subjNames.forEach((s, i) => {
    const span = (weights[i] / totalW) * Math.PI * 2;
    const midA = accAngle + span * 0.5;
    accAngle += span;
    const ringJitter = subjNames.length >= 7 ? (i % 2 === 0 ? 1.06 : 0.92) : 1.0;
    subjCenters[s] = [Math.cos(midA) * baseOrbit * 1.18 * ringJitter, Math.sin(midA) * baseOrbit * 0.84 * ringJitter];
   });
  } else {
   const stepRad = Math.max(210, 115 + Math.sqrt(totalSubjNodes) * 20);
   subjNames.forEach((s, i) => {
    const a = i * 2.3999632;
    const rad = stepRad * Math.sqrt(i + 0.85);
    subjCenters[s] = [Math.cos(a) * rad * 1.18, Math.sin(a) * rad * 0.9];
   });
  }

  const prevCoords = new Map();
  for (const old of this.nodes || []) {
   if (Number.isFinite(old.x) && Number.isFinite(old.y)) {
    prevCoords.set(old.id, [old.x, old.y]);
   }
  }

  const subjLocalIdx = new Map();
  this.byId.clear();
  this.nodes = filteredRawNodes.map((n, idx) => {
   const subjKey = normalizeSubjectLabel(n.subject);
   const c = n.kind === 'idea' ? [0, 0] : subjCenters[subjKey] || [0, 0];
   const prev = prevCoords.get(n.id);
   const li = subjLocalIdx.get(subjKey) || 0;
   subjLocalIdx.set(subjKey, li + 1);
   const angle = (li * 2.3999632) % (Math.PI * 2);
   // 黄金角费马螺旋均匀摊开同学科节点
   const spreadScale = Math.max(28, Math.min(52, 34 + Math.sqrt(subjCounts.get(subjKey) || 1) * 0.55));
   const tierRad =
    n.kind === 'subject_hub'
     ? 0
     : n.tier === 2
     ? 52 + Math.sqrt(li + 1) * 30
     : 68 + Math.sqrt(li + 1) * spreadScale;
   const initX = prev
    ? prev[0]
    : anchorScreenOffset
    ? anchorScreenOffset.wx + Math.cos(angle) * 14
    : c[0] + Math.cos(angle) * tierRad;
   const initY = prev
    ? prev[1]
    : anchorScreenOffset
    ? anchorScreenOffset.wy + Math.sin(angle) * 14
    : c[1] + Math.sin(angle) * tierRad;
   const obj = {
    ...n,
    subject: subjKey,
    _subjIdx: n.kind === 'idea' ? -1 : (subjIndexMap.get(subjKey) ?? -1),
    idx,
    x: initX,
    y: initY,
    tx: initX,
    ty: initY,
    vx: 0,
    vy: 0,
    _visScale: 1,
    center: c,
    r:
     n.kind === 'subject_hub'
      ? 16
      : n.kind === 'idea'
      ? 12
      : n.nodeRole === 'branch'
      ? 11
      : n.kind === 'note_leaf'
      ? 7.8
      : n.kind === 'unresolved'
      ? 6.8
      : 8.5 + Math.min(5.5, (n.importance || 0) * 8),
   };
   this.byId.set(n.id, obj);
   return obj;
  });

  this.links = filteredRawLinks
   .map((l) => ({
    ...l,
    a: this.byId.get(l.src),
    b: this.byId.get(l.dst),
   }))
   .filter((l) => l.a && l.b);

  // 若先前选中节点仍在视图内，同步更新引用
  if (this.selected) {
   this.selected = this.byId.get(this.selected.id) || null;
  }

  const emptyEl = this.root.querySelector('#graphEmptyState');
  const showEmpty = this.nodes.length === 0;
  emptyEl?.classList.toggle('hidden', !showEmpty);
  if (showEmpty) {
   const btnPlanned = this.root.querySelector('#btnGraphShowPlannedEmpty');
   const titleEl = this.root.querySelector('#graphEmptyTitle');
   const descEl = this.root.querySelector('#graphEmptyDesc');
   if (this.graphPerspective === 'notes') {
    btnPlanned?.classList.add('hidden');
    if (titleEl) titleEl.textContent = '当前还没有写下的笔记节点';
    if (descEl) {
     descEl.textContent = '笔记双链网只显示你自己写的笔记，以及 [[双链]] 和同 #Tag 关联。写下第一篇笔记后这里就会显示内容，也可以切回“学习概念网”或“概念×笔记融合”查看整体关系。';
    }
   } else if (this.hiddenUnlearnedCount > 0 && !this.showUnlearned) {
    if (titleEl) titleEl.textContent = '当前还没有已学知识或笔记节点';
    if (btnPlanned) {
     btnPlanned.classList.remove('hidden');
     btnPlanned.textContent = `临时查看待学规划 (${this.hiddenUnlearnedCount})`;
    }
    if (descEl) {
     descEl.textContent = `知识网默认只显示已学、在学和笔记关联（已隐藏 ${this.hiddenUnlearnedCount} 个尚未开始的规划节点）。开始学习或写笔记后会自动出现，也可临时展开待学规划预览。`;
    }
   } else {
    if (titleEl) titleEl.textContent = '当前还没有已学知识或笔记节点';
    btnPlanned?.classList.add('hidden');
   }
  }

  const unlearnedLbl = this.root.querySelector('#gShowUnlearnedLbl');
  if (unlearnedLbl) {
   unlearnedLbl.textContent = this.hiddenUnlearnedCount ? `显示未学规划节点 (+${this.hiddenUnlearnedCount})` : '显示未学规划节点';
  }
  const unlearnedChk = this.root.querySelector('#gShowUnlearnedChk');
  if (unlearnedChk) unlearnedChk.checked = this.showUnlearned;
  this.root.querySelector('#glPendingItem')?.classList.toggle('hidden', !this.showUnlearned);

  const degreeMap = new Map();
  const inNoteDegMap = new Map();
  const adjMap = new Map();
  for (const l of this.links) {
   degreeMap.set(l.src, (degreeMap.get(l.src) || 0) + 1);
   degreeMap.set(l.dst, (degreeMap.get(l.dst) || 0) + 1);
   if (l.type === 'note_wikilink' || l.type === 'note_link' || l.has_note_link) {
    inNoteDegMap.set(l.dst, (inNoteDegMap.get(l.dst) || 0) + 1);
   }
   if (!adjMap.has(l.src)) adjMap.set(l.src, new Set());
   if (!adjMap.has(l.dst)) adjMap.set(l.dst, new Set());
   adjMap.get(l.src).add(l.dst);
   adjMap.get(l.dst).add(l.src);
  }
  this.adjMap = adjMap;
  let isoCnt = 0;
  const isPureNotesMode = this.graphPerspective === 'notes' || this.effectiveTier === 'notes';
  for (const n of this.nodes) {
   n._degree = degreeMap.get(n.id) || 0;
   n._inNoteDeg = inNoteDegMap.get(n.id) || 0;
   if (n.kind === 'subject_hub') {
    n.r = 14.5 + Math.min(8.5, Math.sqrt(Math.max(1, n._subjectTotal || n._degree || 1)) * 2.1);
   } else if (n.kind === 'idea') {
    n.r = 12.0;
   } else if (n.nodeRole === 'branch') {
    n.r = 9.4 + Math.min(4.6, Math.sqrt(n._degree) * 1.3);
   } else if (n.kind === 'note_leaf') {
    n.r = isPureNotesMode
     ? 8.4 + Math.min(7.8, Math.sqrt(n._inNoteDeg * 2.2 + n._degree * 0.72) * 1.68)
     : 7.6 + Math.min(3.8, Math.sqrt(n._degree) * 1.05);
   } else if (n.kind === 'unresolved') {
    n.r = 6.2 + Math.min(2.6, Math.sqrt(n.ref_count || 1) * 0.8);
   } else {
    n.r = 7.8 + Math.min(5.6, Math.sqrt(n._degree) * 1.45 + (n.importance || 0) * 3.2);
   }
   if (n._degree === 0) isoCnt += 1;
  }
  const isoLbl = this.root.querySelector('#gIsolatedLbl');
  if (isoLbl) isoLbl.textContent = isoCnt ? `仅看孤立节点 (${isoCnt})` : '仅看孤立节点';
  const cntLbl = this.root.querySelector('#graphNodeCountLbl');
  if (cntLbl) {
   cntLbl.textContent = '';
  }
  if (!this._userTouchedCollapse) {
   const isMobVp = (window.innerWidth || 1280) <= 860;
   this.collapsedSubjects =
    !isPureNotesMode && ((isMobVp && this.nodes.length >= 40) || (!this.showSubjectHubs && this.nodes.length > 55));
   const chk = this.root.querySelector('#gCollapseSubjChk');
   if (chk) chk.checked = this.collapsedSubjects;
  }
  this._syncGraphLegend();
  this._subjectHubs = new Map();
  const bySubj = new Map();
  for (const n of this.nodes) {
   if (n.kind === 'idea') continue;
   const sb = n.subject || '未分类';
   if (!bySubj.has(sb)) bySubj.set(sb, []);
   bySubj.get(sb).push(n);
  }
  bySubj.forEach((arr, sb) => {
   const explicitHub = arr.find((x) => x.kind === 'subject_hub');
   if (explicitHub) {
    const members = arr.filter((x) => x !== explicitHub);
    explicitHub._isSubjectHub = true;
    explicitHub._subjectTotal = Math.max(1, members.length);
    explicitHub._subjectMastered = members.filter((x) => x.status === 'mastered').length;
    explicitHub._subjectLearning = members.filter((x) => x.status === 'learning' || x.status === 'review').length;
    explicitHub._subjectAvgMastery = members.reduce((acc, x) => acc + Number(x.mastery || 0), 0) / Math.max(1, members.length);
    this._subjectHubs.set(sb, explicitHub);
    return;
   }
   arr.sort((a, b) => (b._degree || 0) - (a._degree || 0) || (b.mastery || 0) - (a.mastery || 0));
   if (arr[0]) {
    arr[0]._isSubjectHub = true;
    arr[0]._subjectTotal = arr.length;
    arr[0]._subjectMastered = arr.filter((x) => x.status === 'mastered').length;
    arr[0]._subjectLearning = arr.filter((x) => x.status === 'learning' || x.status === 'review').length;
    arr[0]._subjectAvgMastery = arr.reduce((acc, x) => acc + Number(x.mastery || 0), 0) / Math.max(1, arr.length);
    this._subjectHubs.set(sb, arr[0]);
   }
  });
  this.updateMasteryHud();
  this._syncGraphLegend();

  this._labelCache.clear();
  this._subjectColorCache = { sig: '', map: new Map() };
  this._visCacheSig = '';
  this._cachedLastVis = null;
  this._visDirty = true;
  this._measureLayoutBoxes();

  if (!this.nodes.length) {
   this.cam = { x: 0, y: 0, k: 1 };
   this.camTarget = { x: 0, y: 0, k: 1 };
   this._forceLayoutSig = '';
   if (this.viewMode === 'list') this.renderListView();
   this.requestRender();
   return;
  }

  const sig = this._currentGraphSig();
  const lockAnchorToScreen = (nextAnchor, useTarget = false) => {
   if (!nextAnchor || !anchorScreenOffset) return;
   const ax = useTarget ? (nextAnchor.tx ?? nextAnchor.x) : nextAnchor.x;
   const ay = useTarget ? (nextAnchor.ty ?? nextAnchor.y) : nextAnchor.y;
   const nextCamX = ax - anchorScreenOffset.dx / prevCam.k;
   const nextCamY = ay - anchorScreenOffset.dy / prevCam.k;
   this.cam = { x: nextCamX, y: nextCamY, k: prevCam.k };
   this.camTarget = { x: nextCamX, y: nextCamY, k: prevCam.k };
  };
  if (this.layout === 'force') {
   if (this._forceLayoutSig !== sig) {
    if (!anchorScreenOffset && !preserveCamera) this.fitCamera({ immediate: true });
    await this.computeForceLayout();
    this._forceLayoutSig = sig;
   }
   this._syncRestLengths();
   const nextAnchor = anchorNodeId ? this.byId.get(anchorNodeId) : null;
   if (nextAnchor && anchorScreenOffset) {
    // 保持被点击节点停留在原屏幕坐标，仅让新展开的子节点围绕它自然散开
    const reducedM = this._isReducedMotion();
    if (!reducedM) {
     this._morphStart = performance.now();
     this.nodes.forEach((n) => {
      n.tx = n.x;
      n.ty = n.y;
      if (!prevCoords.has(n.id)) {
       n._sx = nextAnchor.x;
       n._sy = nextAnchor.y;
       n.x = nextAnchor.x;
       n.y = nextAnchor.y;
       n._morphDelay = 0;
      } else {
       n._sx = n.x;
       n._sy = n.y;
       n._morphDelay = 0;
      }
     });
     this.morphAlpha = 1.0;
    }
    lockAnchorToScreen(nextAnchor, true);
   } else if (preserveCamera) {
    this.cam = { ...prevCam };
    this.camTarget = { ...prevCam };
   } else {
    this.fitCamera({ immediate: true });
   }
  } else {
   this.applyLayout(this.layout, { immediate: !anchorScreenOffset, preserveCamera: Boolean(anchorScreenOffset || preserveCamera) });
   const nextAnchor = anchorNodeId ? this.byId.get(anchorNodeId) : null;
   if (nextAnchor && anchorScreenOffset) {
    const ax = nextAnchor.tx ?? nextAnchor.x;
    const ay = nextAnchor.ty ?? nextAnchor.y;
    nextAnchor.x = ax;
    nextAnchor.y = ay;
    nextAnchor._sx = ax;
    nextAnchor._sy = ay;
    this.nodes.forEach((n) => {
     if (!prevCoords.has(n.id)) {
      n._sx = ax;
      n._sy = ay;
      n.x = ax;
      n.y = ay;
      n._morphDelay = 0;
     }
    });
    lockAnchorToScreen(nextAnchor, true);
   } else if (preserveCamera) {
    this.cam = { ...prevCam };
    this.camTarget = { ...prevCam };
   }
  }
  const isMob = (window.innerWidth || 1280) <= 860;
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  const reduced = this._isReducedMotion();
  if (animateEntrance && !isMob && !reduced && motion >= 2 && this.nodes.length <= 180) {
   const anchor = this.nodes.find((n) => n.kind === 'subject_hub' || n.source_kind === 'note' || n.status === 'learning') || this.nodes[0];
   const ax = anchor?.x || 0;
   const ay = anchor?.y || 0;
   const ordered = this.nodes
    .map((n) => ({ n, d: Math.hypot(n.x - ax, n.y - ay) }))
    .sort((a, b) => a.d - b.d);
   ordered.forEach(({ n }, rank) => {
    n._enterDelay = Math.min(280, rank * 18);
   });
   this._entranceStart = performance.now();
  } else {
   this._entranceStart = 0;
  }
  if (this.viewMode === 'list') {
   this.renderListView();
  }
  this.requestRender();
 }

 _computeMasteryStats() {
  const concepts = this.nodes.filter((n) => n.kind !== 'idea' && n.kind !== 'subject_hub' && n.kind !== 'note_leaf' && n.kind !== 'unresolved' && !n.is_tag_branch);
  const total = concepts.length;
  let mastered = 0;
  let active = 0;
  let pending = 0;
  for (const n of concepts) {
   const m = Number(n.mastery || 0);
   if (n.status === 'mastered' || m >= 0.8) mastered++;
   else if (n.status === 'learning' || n.status === 'review' || m > 0) active++;
   else pending++;
  }
  const rawPct = total ? (mastered / total) * 100 : 0;
  const pct = Math.round(rawPct);
  const pctText = mastered > 0 && rawPct < 1 ? `${rawPct.toFixed(1)}%` : `${pct}%`;
  const barOkPct = mastered > 0 ? Math.max(2.2, rawPct) : 0;
  const activePct = total ? Math.round((active / total) * 100) : 0;
  const badge =
   this.graphPerspective === 'notes'
    ? '笔记双链网'
    : this.graphPerspective === 'concepts'
    ? '学习概念网'
    : this.effectiveTier === 'branch'
    ? '学科 → 分支总览'
    : !total
    ? '概念 × 笔记融合'
    : pct >= 100
    ? '★ 全部点亮'
    : pct >= 60
    ? '✦ 融会贯通'
    : pct >= 25
    ? '◈ 稳步点亮'
    : mastered > 0 || active > 0
    ? '概念×笔记融合生长中'
    : '◎ 待点亮首颗节点';
  return { total, mastered, active, pending, pct, pctText, barOkPct, activePct, badge };
 }

 _animateCountUp(el, fromVal, toVal, suffix = '') {
  if (!el) return;
  if (this._isReducedMotion() || fromVal === toVal) {
   el.textContent = `${toVal}${suffix}`;
   return;
  }
  const start = performance.now();
  const dur = 600;
  const step = (now) => {
   const p = Math.min(1, (now - start) / dur);
   const ease = 1 - Math.pow(1 - p, 3);
   const cur = Math.round(fromVal + (toVal - fromVal) * ease);
   el.textContent = `${cur}${suffix}`;
   if (p < 1 && el.isConnected) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
 }

 _subjectColorFor(subj, isDark = document.documentElement.dataset.theme === 'dark') {
  const PAL_LIGHT = ['#3B52A4', '#1F6E54', '#C97506', '#6E42A8', '#186980', '#B83B33', '#0D8A7B', '#B5477A', '#5E7A1F', '#4A607A'];
  const PAL_DARK = ['#8BA1F2', '#52D1A0', '#F2B254', '#BA96F5', '#58C8F2', '#F07D78', '#4FD6C6', '#F088B8', '#A5CC58', '#9CB4CF'];
  const pal = isDark ? PAL_DARK : PAL_LIGHT;
  const s = String(subj || '通用');
  const pool = this.nodes?.length ? this.nodes : (this.rawData?.nodes || []);
  const sig = `${isDark ? 1 : 0}|${pool.length}|${this._forceLayoutSig || ''}`;
  if (this._subjectColorCache?.sig !== sig) {
   const uniq = Array.from(
    new Set(
     pool
      .filter((n) => n && n.kind !== 'unresolved' && n.kind !== 'idea')
      .map((n) => String(n.subject || '通用'))
    )
   ).sort((a, b) => a.localeCompare(b, 'zh-CN'));
   const map = new Map();
   for (let i = 0; i < uniq.length; i++) {
    const key = uniq[i];
    if (i < pal.length) {
     map.set(key, pal[i]);
    } else {
     let hsh = 0;
     for (let j = 0; j < key.length; j++) hsh = (hsh * 31 + key.charCodeAt(j)) >>> 0;
     map.set(key, pal[hsh % pal.length]);
    }
   }
   this._subjectColorCache = { sig, map };
  }
  const hit = this._subjectColorCache.map.get(s);
  if (hit) return hit;
  let hsh = 0;
  for (let i = 0; i < s.length; i++) hsh = (hsh * 31 + s.charCodeAt(i)) >>> 0;
  return pal[hsh % pal.length];
 }

 _syncGraphLegend() {
  const row = this.root?.querySelector('#graphLegendRow');
  if (!row) return;
  const prevWasm = row.querySelector('#wasmBadge')?.textContent || '';
  const isDark = document.documentElement.dataset.theme === 'dark';
  const hintTail = `<span class="tiny hide-on-mobile">${esc(translateUiString('双击直达 · 右键菜单 · 滚轮缩放'))}</span><span class="tiny mono hide-on-mobile" id="wasmBadge" style="opacity:0.65">${esc(prevWasm)}</span>`;

  if (this.colorMode === 'subject' || (this.graphPerspective === 'notes' && this.colorMode !== 'groups')) {
   row.dataset.legendMode = 'subject';
   const pool = this.nodes?.length ? this.nodes : (this.rawData?.nodes || []);
   const counts = new Map();
   for (const n of pool) {
    if (!n || n.kind === 'unresolved' || n.kind === 'idea') continue;
    const rawKey = String(n.subject || '通用');
    counts.set(rawKey, (counts.get(rawKey) || 0) + 1);
   }
   const sorted = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
   const top = sorted.slice(0, this.graphPerspective === 'notes' ? 8 : 10);
   const hasMore = sorted.length > top.length;
   const itemsHTML = top
    .map(([rawSubj]) => {
     const col = this._subjectColorFor(rawSubj, isDark);
     const lbl = cleanGraphSubject(rawSubj) || rawSubj;
     return `<span class="gl-item gl-subj-item"><span class="gl-swatch" style="background:${col}"></span><span>${esc(translateUiString(lbl))}</span></span>`;
    })
    .join('');
   const moreHTML = hasMore
    ? `<span class="gl-item gl-subj-item" style="color:var(--ink-3)"><span class="gl-swatch" style="background:var(--ink-3)"></span><span>${esc(translateUiString('其他'))}</span></span>`
    : '';
   const notesRoleTail =
    this.graphPerspective === 'notes'
     ? `<span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="3.5" width="12" height="13" rx="2.6"/><path d="M7 8.5h6M7 12h4" stroke-linecap="round"/></svg>${esc(translateUiString('笔记'))}</span><span class="gl-item" style="color:var(--ink-3)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="2.4 2.4"><circle cx="10" cy="10" r="5.5"/></svg>${esc(translateUiString('待创建'))}</span>`
     : '';
   row.innerHTML = `${itemsHTML || `<span class="gl-item" style="color:var(--ink-3)">${esc(translateUiString('暂无学科'))}</span>`}${moreHTML}${notesRoleTail}${hintTail}`;
   return;
  }

  row.dataset.legendMode = this.colorMode || 'mastery';
  row.innerHTML = `
   <span class="gl-item" style="color:var(--ink)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="7"/><circle cx="10" cy="10" r="4.2"/></svg>${esc(translateUiString('学科'))}</span>
   <span class="gl-item" style="color:var(--idea)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M10 3.2L16.8 10L10 16.8L3.2 10Z"/></svg>${esc(translateUiString('分支'))}</span>
   <span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="4" width="12" height="12" rx="3"/></svg>${esc(translateUiString('笔记'))}</span>
   <span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="2.3" fill="currentColor" stroke="none"/></svg>${esc(translateUiString('学习中'))}</span>
   <span class="gl-item" style="color:var(--err)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10" cy="10" r="6" fill="currentColor" fill-opacity="0.2"/><path d="M10 6.8v3.6M10 13.1h.01" stroke-linecap="round"/></svg>${esc(translateUiString('红区警示'))}</span>
   <span class="gl-item" style="color:var(--warn)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="3.2"/></svg>${esc(translateUiString('待巩固'))}</span>
   <span class="gl-item" style="color:var(--ok)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="10" cy="10" r="6" fill="currentColor" fill-opacity="0.24"/><path d="M7.3 10.2l1.8 1.8 3.6-3.7" stroke-linecap="round" stroke-linejoin="round"/></svg>${esc(translateUiString('已掌握'))}</span>
   <span class="gl-item" style="color:var(--ink-3)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="2.4 2.4"><circle cx="10" cy="10" r="5.5"/></svg>${esc(translateUiString('待创建'))}</span>
   <span class="gl-item${this.showUnlearned ? '' : ' hidden'}" id="glPendingItem"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-dasharray="2.4 2.4"><circle cx="10" cy="10" r="6"/></svg>${esc(translateUiString('待学规划'))}</span>
   ${hintTail}
  `;
 }

 updateMasteryHud() {
  const strip = this.root?.querySelector('#graphMasteryStrip');
  if (!strip) return;
  const st = this._computeMasteryStats();
  const subjectCount = this.nodes.filter((n) => n.kind === 'subject_hub').length;
  const noteCount = this._projectionMeta?.keptNoteCount || this.nodes.filter((n) => n.kind === 'note_leaf' || n.source_kind === 'note').length;
  if (!st.total && !noteCount && !this.hiddenUnlearnedCount) {
   strip.classList.add('hidden');
   strip.innerHTML = '';
   return;
  }
  const prev = this._prevHudCounts;
  this._prevHudCounts = { mastered: st.mastered, active: st.active, pending: st.pending, pct: st.pct };
  const inForceMode = this.viewMode === 'graph' && this.layout === 'force';
  const showCollapseExpandedBtn = inForceMode && this.collapsedSubjects && this.expandedSubjects.size > 0;
  const showExpandAllBtn = inForceMode && this.collapsedSubjects;
  const showFoldAllBtn = inForceMode && !this.collapsedSubjects && this.nodes.length > 16;
  const hasCollapsedHubs = this.collapsedHubSubjects.size > 0;
  strip.classList.remove('hidden');
  strip.innerHTML = `
   <div class="gms-counts">
    <span class="gms-badge">${esc(this.showUnlearned ? st.badge : st.badge)}</span>
    ${subjectCount ? `<span class="gms-stat">学科 <b class="kw-num">${subjectCount}</b></span>` : ''}
    <span class="gms-stat is-ok"><i></i>已掌握 <b class="kw-num" id="gmsMasteredNum">${st.mastered}</b></span>
    <span class="gms-stat is-act"><i></i>在学 <b class="kw-num" id="gmsActiveNum">${st.active}</b></span>
    ${noteCount ? `<span class="gms-stat">笔记 <b class="kw-num">${noteCount}</b></span>` : ''}
    ${this.showUnlearned ? `<span class="gms-stat is-new"><i></i>待学 <b class="kw-num" id="gmsPendingNum">${st.pending}</b></span>` : ''}
    ${
     this.subjectFilter
      ? `<button type="button" class="btn sm on" id="btnGraphClearSubjFilter" style="height:22px;padding:0 7px;font-size:11.5px;display:inline-flex;align-items:center;gap:4px" title="点击退出单学科聚焦"><span>学科：${esc(cleanGraphSubject(this.subjectFilter))}</span>${ICONS.close}</button>`
      : ''
    }
    ${
     hasCollapsedHubs
      ? `<button type="button" class="btn sm ghost" id="btnGraphExpandAllHubs" style="height:22px;padding:0 7px;font-size:11.5px">展开已折学科 (${this.collapsedHubSubjects.size})</button>`
      : ''
    }
    ${
     this.hiddenUnlearnedCount > 0
      ? `<button type="button" class="btn sm ${this.showUnlearned ? 'on' : 'ghost'}" id="btnGraphToggleUnlearned" style="height:22px;padding:0 7px;font-size:11.5px" title="${this.showUnlearned ? '隐藏未学的规划占位节点，只聚焦已学与笔记' : '展开尚未学习的规划节点'}">${this.showUnlearned ? '隐藏未学规划' : `未学规划 +${this.hiddenUnlearnedCount}`}</button>`
      : ''
    }
    ${
     showCollapseExpandedBtn
      ? `<button type="button" class="btn sm on" id="btnGraphCollapseExpanded" style="height:22px;padding:0 7px;font-size:11.5px">收起已展开 (${this.expandedSubjects.size})</button>`
      : ''
    }
    ${showExpandAllBtn ? `<button type="button" class="btn sm ghost" id="btnGraphToggleAllSubj" style="height:22px;padding:0 7px;font-size:11.5px">展开全部</button>` : ''}
    ${showFoldAllBtn ? `<button type="button" class="btn sm ghost" id="btnGraphFoldAllSubj" style="height:22px;padding:0 7px;font-size:11.5px">按学科折叠</button>` : ''}
   </div>
   ${
    st.total
     ? `<div class="gms-bar-wrap" title="已掌握 ${st.mastered}/${st.total} (${st.pctText}) · 学习/巩固中 ${st.active}">
      <div class="gms-bar-track">
       <span class="gms-bar-ok" style="width:${st.barOkPct.toFixed(1)}%"></span>
       <span class="gms-bar-act" style="width:${Math.min(100 - st.barOkPct, Math.max(st.active > 0 ? 2 : 0, st.activePct)).toFixed(1)}%"></span>
      </div>
      <span class="gms-pct mono kw-num" id="gmsPctNum">${st.pctText}</span>
     </div>`
     : ''
   }
  `;
  strip.querySelector('#btnGraphClearSubjFilter')?.addEventListener('click', () => {
   this._setSubjectFilter('');
  });
  strip.querySelector('#btnGraphExpandAllHubs')?.addEventListener('click', async () => {
   this.collapsedHubSubjects.clear();
   await this._rebuildFromRaw({ animateEntrance: false, preserveCamera: true });
  });
  strip.querySelector('#btnGraphToggleUnlearned')?.addEventListener('click', async () => {
   this.showUnlearned = !this.showUnlearned;
   this.expandedSubjects.clear();
   this._userTouchedCollapse = false;
   await this._rebuildFromRaw({ animateEntrance: false, preserveCamera: true });
  });
  strip.querySelector('#btnGraphCollapseExpanded')?.addEventListener('click', () => {
   this.expandedSubjects.clear();
   this.updateMasteryHud();
   this.fitCamera();
   toast('已收起所有展开的学科簇', '✓', 1800);
  });
  strip.querySelector('#btnGraphToggleAllSubj')?.addEventListener('click', () => {
   this._userTouchedCollapse = true;
   this.collapsedSubjects = false;
   this.expandedSubjects.clear();
   const chk = this.root?.querySelector('#gCollapseSubjChk');
   if (chk) chk.checked = false;
   this.updateMasteryHud();
   this.fitCamera();
  });
  strip.querySelector('#btnGraphFoldAllSubj')?.addEventListener('click', () => {
   this._userTouchedCollapse = true;
   this.collapsedSubjects = true;
   this.expandedSubjects.clear();
   const chk = this.root?.querySelector('#gCollapseSubjChk');
   if (chk) chk.checked = true;
   this.updateMasteryHud();
   this.fitCamera();
  });
  if (prev) {
   if (prev.mastered !== st.mastered) this._animateCountUp(strip.querySelector('#gmsMasteredNum'), prev.mastered, st.mastered);
   if (prev.active !== st.active) this._animateCountUp(strip.querySelector('#gmsActiveNum'), prev.active, st.active);
   if (prev.pending !== st.pending && strip.querySelector('#gmsPendingNum')) this._animateCountUp(strip.querySelector('#gmsPendingNum'), prev.pending, st.pending);
   if (prev.pct !== st.pct) this._animateCountUp(strip.querySelector('#gmsPctNum'), prev.pct, st.pct, '%');
  }
 }

 _triggerNodeAchievement(node, kind = 'unlock') {
  if (!node) return;
  const reduced = this._isReducedMotion();
  const badgeEl = this.root?.querySelector('#graphAchievementBadge');
  if (badgeEl) {
   const label =
    kind === 'mastered'
     ? `★ 已掌握：${node.name}`
     : kind === 'note'
     ? `✦ 新笔记入网：${node.name}`
     : `✦ 解锁新概念：${node.name}`;
   badgeEl.textContent = label;
   badgeEl.dataset.achievementKind = kind;
   badgeEl.dataset.nodeId = String(node.id || '');
   badgeEl.dataset.reducedMotion = reduced ? '1' : '0';
   badgeEl.classList.remove('hidden', 'is-mastered', 'is-unlock', 'is-reduced', 'is-show');
   badgeEl.classList.add(kind === 'mastered' ? 'is-mastered' : 'is-unlock');
   if (reduced) badgeEl.classList.add('is-reduced');
   void badgeEl.offsetWidth;
   badgeEl.classList.add('is-show');
   if (this._achieveTimer) clearTimeout(this._achieveTimer);
   this._achieveTimer = setTimeout(() => {
    badgeEl.classList.remove('is-show');
    badgeEl.classList.add('hidden');
    this._achieveTimer = 0;
   }, 2800);
  }
  if (reduced) return;
  const now = performance.now();
  const isMob = (window.innerWidth || 1280) <= 860;
  const colorKind = kind === 'mastered' ? 'ok' : 'accent';
  const directLinks = this.links.filter((l) => l.src === node.id || l.dst === node.id).slice(0, isMob ? 6 : 12);
  directLinks.forEach((l, idx) => {
   this._edgeDrawAnims.push({
    link: l,
    fromNodeId: node.id,
    startMs: now + idx * 55,
    durationMs: 480,
    colorKind,
   });
  });
  this._celebrations.push({
   node,
   startMs: now,
   durationMs: 900,
   colorKind,
  });
  node._visScale = 1.24;
  if (this.viewMode === 'graph' && Number.isFinite(node.x) && Number.isFinite(node.y)) {
   this._glideCameraTo(node.x, node.y, Math.max(this.cam.k, 0.88));
  }
  this.requestRender();
 }

 _triggerMasteryCelebration(node) {
  this._triggerNodeAchievement(node, 'mastered');
 }

 // 选中一个节点时，计算从 L1 学科总节点/主干到该节点的唯一细线路径（220ms 描出）
 _computeTrunkBranch(node) {
  if (!node) {
   this._branchAnim = null;
   this.requestRender();
   return;
  }
  const edgeIds = new Set();
  const nodeIds = new Set([node.id]);
  let cur = node.id;
  for (let hop = 0; hop < 8; hop++) {
   // part 边为 child -> parent（向上追踪找 src === cur），其余层级边为 parent -> child（向上追踪找 dst === cur）
   const parentLink =
    this.links.find((l) => l.type === 'part' && l.src === cur && !nodeIds.has(l.dst)) ||
    this.links.find((l) => l.dst === cur && ['tag_note', 'subj_contains', 'prereq', 'extend', 'note_wikilink'].includes(l.type) && !nodeIds.has(l.src));
   if (!parentLink) break;
   const nextParent = parentLink.type === 'part' ? parentLink.dst : parentLink.src;
   edgeIds.add(parentLink.id || `${parentLink.src}->${parentLink.dst}`);
   nodeIds.add(nextParent);
   cur = nextParent;
  }
  this._branchAnim = {
   nodeId: node.id,
   edgeIds,
   nodeIds,
   startMs: performance.now(),
   durationMs: 220,
  };
  this.requestRender();
 }

  computeForceLayout({ morph = false } = {}) {
   const startSig = this._currentGraphSig();
   return new Promise((resolve) => {
    if (!this.worker) {
     this.worker = new Worker(new URL('./graph_worker.js?v=106', import.meta.url));
    }
    const reqId = Date.now() + Math.random();
    let settled = false;
    const finish = () => {
     if (settled) return;
     settled = true;
     clearTimeout(timer);
     this.worker?.removeEventListener('message', handler);
     this.worker?.removeEventListener('error', onErr);
     resolve();
    };
    const handler = (ev) => {
     if (ev.data.id !== reqId) return;
     if (this._currentGraphSig() !== startSig) {
      finish();
      return;
     }
     this.wasmActive = Boolean(ev.data.wasm);
     const badge = this.root.querySelector('#wasmBadge');
     if (badge) badge.textContent = this.wasmActive ? '高速布局' : '平滑布局';
     const positions = ev.data.positions || [];
     if (morph) {
      const reduced = this._isReducedMotion();
      positions.forEach(([x, y], i) => {
       const nd = this.nodes[i];
       if (!nd) return;
       nd.fx = x;
       nd.fy = y;
       nd.tx = x;
       nd.ty = y;
       if (reduced) {
        nd.x = x;
        nd.y = y;
       } else {
        nd._sx = nd.x;
        nd._sy = nd.y;
        nd._morphDelay = Math.min(i, 8) * 14;
       }
      });
      if (!reduced) {
       this.morphAlpha = 1;
       this._morphStart = performance.now();
      }
     } else {
      positions.forEach(([x, y], i) => {
       if (this.nodes[i]) {
        this.nodes[i].x = x;
        this.nodes[i].y = y;
        this.nodes[i].tx = x;
        this.nodes[i].ty = y;
        this.nodes[i].fx = x;
        this.nodes[i].fy = y;
       }
      });
     }
     finish();
    };
    const onErr = () => finish();
    const timer = setTimeout(finish, 4500);
    this.worker.addEventListener('message', handler);
    this.worker.addEventListener('error', onErr);
    this.worker.postMessage({
     id: reqId,
     forces: this.forces || DEFAULT_FORCES,
     nodes: this.nodes.map((n, i) => {
      const pureNotes = this.graphPerspective === 'notes' || this.effectiveTier === 'notes';
      const anchorWeight =
       n.kind === 'subject_hub'
        ? 2.15
        : n.nodeRole === 'branch'
        ? 1.25
        : n.kind === 'note_leaf'
        ? pureNotes
          ? 1.18
          : 0.82
        : n.kind === 'unresolved'
        ? 0.55
        : 1.0;
      const roleMass =
       n.kind === 'subject_hub'
        ? 2.55
        : n.nodeRole === 'branch'
        ? 1.48
        : n.kind === 'note_leaf'
        ? pureNotes
          ? 1.05 + Math.min(1.45, Math.sqrt((n._inNoteDeg || 0) * 1.8) * 0.42)
          : 0.78
        : n.kind === 'unresolved'
        ? 0.44
        : 1.0;
      const mass = Math.min(3.8, roleMass * (1 + Math.sqrt(n._degree || 0) * 0.22));
      const subjIdx = Number.isInteger(n._subjIdx) ? n._subjIdx : -1;
      if (n.fx !== undefined && n.fy !== undefined) return { x: n.fx, y: n.fy, anchorWeight, mass, subjIdx };
      if (Number.isFinite(n.x) && Number.isFinite(n.y)) return { x: n.x, y: n.y, anchorWeight, mass, subjIdx };
      const c = n.center || [0, 0];
      const ang = i * 2.3999632;
      const rad = n.kind === 'subject_hub' ? 0 : 48 + Math.sqrt(i + 1) * 32;
      return { x: c[0] + Math.cos(ang) * rad, y: c[1] + Math.sin(ang) * rad, anchorWeight, mass, subjIdx };
     }),
     edges: this.links.map((l) => ({ si: l.a.idx, ti: l.b.idx, type: l.type })),
     centers: this.nodes.map((n) => n.center),
    });
   });
  }

 _syncRestLengths() {
  for (const l of this.links) {
   const ax = l.a.tx ?? l.a.x;
   const ay = l.a.ty ?? l.a.y;
   const bx = l.b.tx ?? l.b.x;
   const by = l.b.ty ?? l.b.y;
   const d = Math.hypot(bx - ax, by - ay) || 120;
   l._restLen = Math.max(68, Math.min(240, d));
  }
 }

 _glideCameraTo(tx, ty, tk = this.cam.k, { immediate = false } = {}) {
  this.camTarget = { x: tx, y: ty, k: tk };
  if (immediate) {
   this.cam.x = tx;
   this.cam.y = ty;
   this.cam.k = tk;
   this.camAnim = false;
  } else {
   this.camAnim = true;
  }
  this.requestRender();
 }

 _buildCouplingWeights(seedNode) {
  const weights = new Map();
  if (!seedNode) return weights;
  weights.set(seedNode.id, 1.0);
  const hop1 = this.adjMap?.get(seedNode.id) || new Set();
  for (const id1 of hop1) {
   weights.set(id1, 0.92);
  }
  for (const id1 of hop1) {
   const hop2 = this.adjMap?.get(id1) || new Set();
   for (const id2 of hop2) {
    if (!weights.has(id2)) weights.set(id2, 0.44);
   }
  }
  return weights;
 }

 _stepLivePhysics() {
  // 1. 相机平滑滑翔
  if (this.camAnim) {
   const dx = this.camTarget.x - this.cam.x;
   const dy = this.camTarget.y - this.cam.y;
   const dk = this.camTarget.k - this.cam.k;
   this.cam.x += dx * 0.18;
   this.cam.y += dy * 0.18;
   this.cam.k += dk * 0.18;
   if (Math.abs(dx) < 0.08 && Math.abs(dy) < 0.08 && Math.abs(dk) < 0.0006) {
    this.cam.x = this.camTarget.x;
    this.cam.y = this.camTarget.y;
    this.cam.k = this.camTarget.k;
    this.camAnim = false;
   }
  }

  // 2. 切换树状/力导向/辐射时的错峰形变过渡（前 12/8 项 24ms 错峰，交替方向，320ms outExpo）
  if (this.morphAlpha > 0.004 && !this.draggingNode) {
   const now = performance.now();
   const elapsed = now - (this._morphStart || now);
   const dur = 320;
   let allDone = true;
   for (const n of this.nodes) {
    const delay = n._morphDelay || 0;
    const raw = (elapsed - delay) / dur;
    if (raw <= 0) {
     allDone = false;
     continue;
    }
    if (raw >= 1) {
     n.x = n.tx ?? n.x;
     n.y = n.ty ?? n.y;
    } else {
     allDone = false;
     const e = 1 - Math.pow(2, -10 * raw);
     n.x = (n._sx ?? n.x) + ((n.tx ?? n.x) - (n._sx ?? n.x)) * e;
     n.y = (n._sy ?? n.y) + ((n.ty ?? n.y) - (n._sy ?? n.y)) * e;
    }
    n.vx = 0;
    n.vy = 0;
   }
   if (allDone) {
    this.morphAlpha = 0;
   }
  }

  // 3. 拖拽节点时的真实胡克弹簧邻域牵连物理 + 松手阻尼回弹安定
  if (this.draggingNode || this.simAlpha > 0.006) {
   const alpha = this.draggingNode ? 1.0 : this.simAlpha;
   const wMap = this._coupledWeights;

   // 连接边弹性牵引（胡克定律：被拉动的节点会自然牵引 1~2 跳关联邻居跟随摆动）
   for (let i = 0; i < this.links.length; i++) {
    const l = this.links[i];
    const wa = wMap.get(l.src) || 0;
    const wb = wMap.get(l.dst) || 0;
    if (wa === 0 && wb === 0) continue;
    const a = l.a;
    const b = l.b;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.hypot(dx, dy) || 1;
    const rest = l._restLen || 124;
    const stiff = (l.type === 'idea' || l.type === 'cross' ? 0.055 : 0.095) * alpha;
    const force = ((dist - rest) * stiff) / dist;
    const fx = dx * force;
    const fy = dy * force;
    if (a !== this.draggingNode && wa > 0) {
     a.vx += fx * wa;
     a.vy += fy * wa;
    }
    if (b !== this.draggingNode && wb > 0) {
     b.vx -= fx * wb;
     b.vy -= fy * wb;
    }
   }

   // 局部节点防重叠软斥力（避免牵引过来的邻居挤成一团）
   const activeNodes = [];
   for (const n of this.nodes) {
    if (wMap.has(n.id)) activeNodes.push(n);
   }
   for (let i = 0; i < activeNodes.length; i++) {
    const a = activeNodes[i];
    for (let j = i + 1; j < activeNodes.length; j++) {
     const b = activeNodes[j];
     const dx = a.x - b.x;
     const dy = a.y - b.y;
     const d2 = dx * dx + dy * dy;
     const minD = 68;
     if (d2 > 0.1 && d2 < minD * minD) {
      const d = Math.sqrt(d2);
      const push = ((minD - d) / d) * 0.12 * alpha;
      const px = dx * push;
      const py = dy * push;
      if (a !== this.draggingNode) {
       a.vx += px;
       a.vy += py;
      }
      if (b !== this.draggingNode) {
       b.vx -= px;
       b.vy -= py;
      }
     }
    }
   }

   // 柔和锚点回稳与阻尼积分
   for (const n of activeNodes) {
    if (n === this.draggingNode) continue;
    const tether = 0.018 * alpha;
    n.vx = (n.vx + ((n.tx ?? n.x) - n.x) * tether) * 0.76;
    n.vy = (n.vy + ((n.ty ?? n.y) - n.y) * tether) * 0.76;
    const spd = Math.hypot(n.vx, n.vy);
    if (spd > 22) {
     n.vx = (n.vx / spd) * 22;
     n.vy = (n.vy / spd) * 22;
    }
    n.x += n.vx;
    n.y += n.vy;
   }

   if (!this.draggingNode) {
    this.simAlpha *= 0.93;
    if (this.simAlpha <= 0.006) {
     this.simAlpha = 0;
     for (const n of activeNodes) {
      n.tx = n.x;
      n.ty = n.y;
      n.vx = 0;
      n.vy = 0;
     }
    }
   }
  }
 }

 applyLayout(kind, { immediate = false, preserveCamera = false } = {}) {
  this.layout = kind === 'force' ? 'force' : 'tree';
  this.draggingNode = null;
  this.simAlpha = 0;
  this._visDirty = true;
  if (this.layout === 'force') {
   const sig = this._currentGraphSig();
   if (this._forceLayoutSig !== sig && this.nodes.length > 0 && !this._forceLayoutPending) {
    this._forceLayoutPending = true;
    // 懒算力导向：后台 Worker 约 30–90ms 算完后一次性平滑落位，避免旧坐标+新坐标二次跳动
    this.computeForceLayout({ morph: !immediate }).then(() => {
     this._forceLayoutPending = false;
     if (this._currentGraphSig() !== sig) return;
     this._forceLayoutSig = sig;
     if (this.layout === 'force') {
      this._syncRestLengths();
      this.updateMasteryHud();
      if (!preserveCamera) {
       this.fitCamera({ immediate: immediate || this._isReducedMotion(), useTargetCoords: true });
      }
      this.requestRender();
     }
    });
    return;
   }
   this.nodes.forEach((n) => {
    if (n.fx !== undefined) {
     n.tx = n.fx;
     n.ty = n.fy;
    }
   });
  } else if (this.layout === 'tree') {
   // 三级真实脉络树布局：L1 学科总节点 → L2 分支 Tag（part 反向按父→子展开）→ L2 原子概念 → L3 具体笔记叶节点 / 待创建双链
   const isNoteNode = (n) => Boolean(n && (n.kind === 'note_leaf' || n.kind === 'note' || n.source_kind === 'note'));
   const outEdges = new Map();
   const inCount = new Map();
   this.nodes.forEach((n) => {
    outEdges.set(n.id, []);
    inCount.set(n.id, 0);
   });
   const isPureNotesTree = this.effectiveTier === 'notes' || this.graphPerspective === 'notes';
   this.nodes.forEach((n) => {
    n._isNotesFolderRoot = false;
   });
   const treeLinkPriority = (l) => {
    if (l.type === 'subj_contains') return 0;
    if (l.type === 'part') return 1;
    if (l.type === 'tag_note') return 2;
    if (isPureNotesTree && (l.type === 'note_wikilink' || l.type === 'note_link' || l.has_note_link)) {
     // 纯笔记脉络树主干仅沿同学科/同目录双链展开，杜绝单条跨学科 [[引用]] 把八门学科串成杂乱长链
     if (l.a && l.b && l.a.subject !== l.b.subject) return 99;
     return 2;
    }
    if (isPureNotesTree && l.type === 'relates') {
     if (l.a && l.b && l.a.subject !== l.b.subject) return 99;
     return 3;
    }
    if (l.type === 'unresolved_link') return 4;
    return 99;
   };
   const directedEdges = [];
   for (const l of this.links) {
    const p = treeLinkPriority(l);
    if (p >= 99 || l.src === l.dst) continue;
    // 关键修正：part 在后端为 child --part--> parent，构树时按 parent -> child 自上而下展开
    const effSrc = l.type === 'part' ? l.dst : l.src;
    const effDst = l.type === 'part' ? l.src : l.dst;
    directedEdges.push({ src: effSrc, dst: effDst, prio: p, order_idx: l.order_idx ?? 9999 });
    // 纯笔记模式下允许无向回溯（被高频引用的核心笔记作为父锚点辐射引用它的子笔记）
    if (isPureNotesTree && p <= 3) {
     directedEdges.push({ src: effDst, dst: effSrc, prio: p + 0.4, order_idx: l.order_idx ?? 9999 });
    }
   }
   directedEdges.sort((a, b) => a.prio - b.prio || a.order_idx - b.order_idx);
   for (const e of directedEdges) {
    outEdges.get(e.src)?.push(e);
    inCount.set(e.dst, (inCount.get(e.dst) || 0) + 1);
   }

   // 构建无环有序森林：优先让 L1 学科总节点（或纯笔记模式下各学科/目录的核心高被引锚点笔记）作第 0 层树根
   const childrenMap = new Map();
   const depthMap = new Map();
   const visited = new Set();
   const roots = [];
   const nodeRank = (n) => {
    const outN = outEdges.get(n.id)?.length || 0;
    const inN = inCount.get(n.id) || 0;
    const hubBonus = n.kind === 'subject_hub' ? 4000 : 0;
    const branchBonus = n.nodeRole === 'branch' ? 1400 : 0;
    const citeBonus = isPureNotesTree ? (n._inNoteDeg || 0) * 85 + (n._degree || 0) * 22 : 0;
    const noteBonus = isNoteNode(n) ? (isPureNotesTree ? 950 : 120) : 420;
    const rootBonus = !isPureNotesTree && inN === 0 && outN > 0 ? 600 : outN > 0 ? 220 : 0;
    const stBonus = n.status === 'mastered' ? 60 : n.status === 'learning' ? 45 : n.status === 'review' ? 30 : 0;
    return hubBonus + branchBonus + citeBonus + noteBonus + rootBonus + stBonus + outN * 14 - (isPureNotesTree ? 0 : inN * 8);
   };
   const candidates = this.nodes.slice().sort((a, b) => {
    const diff = nodeRank(b) - nodeRank(a);
    if (diff !== 0) return diff;
    return (a.note_mtime || 0) - (b.note_mtime || 0) || String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN');
   });

   const maxTreeDepth = isPureNotesTree ? 3 : this.nodes.length > 64 ? 4 : 8;
   const treeEdgeKeys = new Set();
   const virtualStems = [];
   const buildSubtree = (rootId) => {
    visited.add(rootId);
    depthMap.set(rootId, 0);
    const queue = [[rootId, 0]];
    while (queue.length) {
     const [cur, depth] = queue.shift();
     if (depth >= maxTreeDepth) continue;
     const edges = outEdges.get(cur) || [];
     const kids = [];
     for (const e of edges) {
      if (!visited.has(e.dst)) {
       visited.add(e.dst);
       depthMap.set(e.dst, depth + 1);
       kids.push(e.dst);
       treeEdgeKeys.add(`${cur}->${e.dst}`);
       treeEdgeKeys.add(`${e.dst}->${cur}`);
       queue.push([e.dst, depth + 1]);
      }
     }
     if (kids.length) childrenMap.set(cur, kids);
    }
   };

   if (isPureNotesTree) {
    // 纯笔记脉络树：每个学科/目录选举 1 枚核心锚点笔记作为该目录主干根，使多目录笔记网像知识星盘一样分区井然有序
    const seenSubjRoots = new Set();
    for (const n of candidates) {
     if (n.kind === 'unresolved' || visited.has(n.id)) continue;
     const sk = n.subject || '未分类';
     if (!seenSubjRoots.has(sk)) {
      seenSubjRoots.add(sk);
      n._isNotesFolderRoot = true;
      roots.push(n.id);
      buildSubtree(n.id);
     }
    }
   } else {
    for (const n of candidates) {
     if (visited.has(n.id)) continue;
     const outN = outEdges.get(n.id)?.length || 0;
     if (n.kind === 'subject_hub' || outN > 0) {
      roots.push(n.id);
      buildSubtree(n.id);
     }
    }
   }

   // 第二遍语义收拢：将仅通过灵感跨桥 (cross/idea)、前置延伸 (prereq/extend/relates) 或双链相连的散落节点就近挂载到树内语义邻点，彻底消除外太空孤立游离点
   for (let pass = 0; pass < 2; pass++) {
    let attachedAny = false;
    for (const n of candidates) {
     if (visited.has(n.id)) continue;
     let bestParent = null;
     let bestScore = -1e9;
     for (const l of this.links) {
      if (!l.confirmed && !this.showAI) continue;
      const otherId = l.src === n.id ? l.dst : l.dst === n.id ? l.src : null;
      if (!otherId || !visited.has(otherId)) continue;
      const pDepth = depthMap.get(otherId) ?? 99;
      if (pDepth >= maxTreeDepth) continue;
      const pNode = this.byId.get(otherId);
      if (!pNode || pNode.kind === 'unresolved') continue;
      if (isPureNotesTree && n.kind !== 'unresolved' && pNode.subject && n.subject && pNode.subject !== n.subject) continue;
      const roleScore =
       pNode.nodeRole === 'branch' ? 40 : pNode.kind === 'subject_hub' ? 28 : pNode.kind === 'note_leaf' ? 8 : 24;
      const subjBonus = pNode.subject && pNode.subject === n.subject ? 18 : 0;
      const sc = roleScore + subjBonus - pDepth * 6;
      if (sc > bestScore) {
       bestScore = sc;
       bestParent = otherId;
      }
     }
     if (bestParent) {
      visited.add(n.id);
      depthMap.set(n.id, (depthMap.get(bestParent) ?? 1) + 1);
      const arr = childrenMap.get(bestParent) || [];
      arr.push(n.id);
      childrenMap.set(bestParent, arr);
      treeEdgeKeys.add(`${bestParent}->${n.id}`);
      treeEdgeKeys.add(`${n.id}->${bestParent}`);
      attachedAny = true;
     }
    }
    if (!attachedAny) break;
   }

   // 第三遍学科归巢：真正零连边的独立节点若有对应学科枢纽，收归该学科扇区并补绘轻虚线细枝
   const rootBySubject = new Map();
   for (const rid of roots) {
    const rn = this.byId.get(rid);
    if (rn?.subject && !rootBySubject.has(rn.subject)) rootBySubject.set(rn.subject, rid);
   }
   const standalone = [];
   for (const n of candidates) {
    if (visited.has(n.id)) continue;
    const matchHub = n.subject ? rootBySubject.get(n.subject) : null;
    if (matchHub && (depthMap.get(matchHub) ?? 0) < maxTreeDepth) {
     visited.add(n.id);
     depthMap.set(n.id, 1);
     const arr = childrenMap.get(matchHub) || [];
     arr.push(n.id);
     childrenMap.set(matchHub, arr);
     virtualStems.push([matchHub, n.id]);
    } else {
     standalone.push(n);
    }
   }
   this._treeEdgeKeys = treeEdgeKeys;
   this._treeVirtualStems = virtualStems;

   const cvEl = this.root.querySelector('#graphCanvas');
   const cvW = cvEl?.clientWidth || window.innerWidth || 960;
   const isNarrow = cvW <= 560;

   // 中大规模图谱（> 64 节点，或纯笔记多学科星盘 > 18 节点）采用「宽屏叶脉星盘脉络树」（Elliptical d3.linkRadial Botanical Tree）
   if (this.nodes.length > 64 || (isPureNotesTree && roots.length >= 2 && this.nodes.length > 18)) {
    this._isRadialTree = true;
    const ELLIPSE_X = isNarrow ? 0.96 : 1.32;
    const ELLIPSE_Y = isNarrow ? 1.22 : 0.92;
    this._radialEllipse = [ELLIPSE_X, ELLIPSE_Y];
    const weightCache = new Map();
    const calcWeight = (id) => {
     if (weightCache.has(id)) return weightCache.get(id);
     const nd = this.byId.get(id);
     const selfW =
      nd?.kind === 'unresolved'
       ? 0.08
       : nd?.kind === 'note_leaf'
       ? isPureNotesTree
         ? 1.0
         : 0.48
       : 1.0;
     const kids = childrenMap.get(id) || [];
     if (!kids.length) {
      weightCache.set(id, selfW);
      return selfW;
     }
     let sum = 0;
     for (const k of kids) sum += calcWeight(k);
     const w = Math.max(selfW, Math.pow(sum, 0.88));
     weightCache.set(id, w);
     return w;
    };

    // 将微型单节点学科穿插到大体量学科之间，彻底避免多个小型学科挤在同一象限扎堆重叠
    let orderedRoots = roots.slice();
    if (orderedRoots.length >= 5) {
     const sortedByW = orderedRoots.slice().sort((a, b) => calcWeight(b) - calcWeight(a));
     const big = [];
     const small = [];
     sortedByW.forEach((rid) => {
      if (calcWeight(rid) >= 2.2) big.push(rid);
      else small.push(rid);
     });
     if (big.length && small.length) {
      const mixed = [];
      const ratio = Math.max(1, Math.floor(big.length / small.length));
      let bi = 0;
      let si = 0;
      while (bi < big.length || si < small.length) {
       for (let step = 0; step < ratio && bi < big.length; step++) mixed.push(big[bi++]);
       if (si < small.length) mixed.push(small[si++]);
      }
      orderedRoots = mixed;
     }
    }
    this._radialRootIds = orderedRoots;

    let maxRadialR = 260;
    const placeSectorSubtree = (id, depth, a0, a1, ringR) => {
     const nd = this.byId.get(id);
     const midA = (a0 + a1) * 0.5;
     if (nd) {
      nd.tx = ringR === 0 ? 0 : Math.cos(midA) * ringR * ELLIPSE_X;
      nd.ty = ringR === 0 ? 0 : Math.sin(midA) * ringR * ELLIPSE_Y;
      nd._radialAngle = midA;
      nd._radialR = ringR;
      if (nd.kind !== 'unresolved' && ringR > maxRadialR) maxRadialR = ringR;
     }
     const kids = childrenMap.get(id) || [];
     if (!kids.length) return;

     const sectorSpan = Math.max(0.035, a1 - a0);
     const pad = Math.min(sectorSpan * 0.065, 0.038);
     const innerA0 = a0 + pad;
     const innerA1 = a1 - pad;
     const usableSpan = Math.max(0.02, innerA1 - innerA0);
     const childStep =
      depth === 0
       ? (isNarrow ? 156 : 188) + Math.min(isNarrow ? 46 : 62, Math.sqrt(kids.length) * (isNarrow ? 9.5 : 12))
       : depth === 1
       ? (isNarrow ? 148 : 176) + Math.min(isNarrow ? 44 : 58, Math.sqrt(kids.length) * (isNarrow ? 9 : 11))
       : isNarrow
       ? 72
       : 86;
     const nextBaseR = ringR + childStep;
     const isCanopyLeaf = (kidId) => {
      const kn = this.byId.get(kidId);
      if (!kn || kn.kind === 'unresolved') return false;
      if (kn.kind === 'note_leaf' && !isPureNotesTree) return false;
      const sk = childrenMap.get(kidId) || [];
      return sk.every((sid) => {
       const sn = this.byId.get(sid);
       return sn?.kind === 'unresolved' || (!isPureNotesTree && sn?.kind === 'note_leaf');
      });
     };
     const hasDeepBranchSibling = kids.some((kidId) => {
      const sk = childrenMap.get(kidId) || [];
      return sk.some((sid) => {
       const sn = this.byId.get(sid);
       return sn && sn.kind !== 'unresolved' && (isPureNotesTree || sn.kind !== 'note_leaf');
      });
     });
     // 若同一父节点下既有带子树的分支菱形又有直挂概念叶节点，为直挂概念保留充足最小扇角并将其穿插舒展至中远冠层，彻底消除内圈概念扎堆成团
     let orderedKids = kids;
     if (hasDeepBranchSibling && kids.length >= 4) {
      const deepKids = kids.filter((k) => !isCanopyLeaf(k));
      const leafKids = kids.filter((k) => isCanopyLeaf(k));
      if (deepKids.length >= 2 && leafKids.length >= 2) {
       const blended = [];
       const perSlot = Math.ceil(leafKids.length / (deepKids.length + 1));
       let li = 0;
       for (let di = 0; di < deepKids.length; di++) {
        for (let s = 0; s < perSlot && li < leafKids.length; s++) blended.push(leafKids[li++]);
        blended.push(deepKids[di]);
       }
       while (li < leafKids.length) blended.push(leafKids[li++]);
       orderedKids = blended;
      }
     }
     const canopyLeafCount = orderedKids.filter((k) => isCanopyLeaf(k)).length;
     const kidWeights = orderedKids.map((k) => {
      const baseW = calcWeight(k);
      if (hasDeepBranchSibling && isCanopyLeaf(k)) return Math.max(1.55, baseW);
      return Math.max(0.22, baseW);
     });
     const kidTotalW = kidWeights.reduce((acc, v) => acc + v, 0) || 1;
     let curA = innerA0;
     let canopyLeafIdx = 0;
     orderedKids.forEach((kid, idx) => {
      const kSpan = (kidWeights[idx] / kidTotalW) * usableSpan;
      const kNode = this.byId.get(kid);
      let plumeOffset = 0;
      if (kNode?.kind === 'unresolved') {
       plumeOffset = (idx % 2) * 24 - 14;
      } else if (kNode?.kind === 'note_leaf' && !isPureNotesTree) {
       // 「概念×笔记融合」中，具体笔记方卡舒展绽放在父级概念节点外缘冠层，一目了然看见概念↔笔记双向挂接
       plumeOffset = 14 + (idx % 3) * 26;
      } else if (isCanopyLeaf(kid)) {
       const lIdx = canopyLeafIdx++;
       const normT = canopyLeafCount > 1 ? (lIdx / (canopyLeafCount - 1)) * 2 - 1 : 0;
       const archCrown = canopyLeafCount >= 3 ? (1 - normT * normT) * 72 : 0;
       const tierWave = canopyLeafCount >= 3 ? (lIdx % 3) * 48 : (lIdx % 2) * 32;
       const mixedLift = depth === 0 && hasDeepBranchSibling ? 96 : 0;
       plumeOffset = mixedLift + archCrown + tierWave;
      }
      placeSectorSubtree(kid, depth + 1, curA, curA + kSpan, nextBaseR + plumeOffset);
      curA += kSpan;
     });
    };

    if (orderedRoots.length === 1) {
     placeSectorSubtree(orderedRoots[0], 0, -Math.PI, Math.PI, 0);
    } else if (orderedRoots.length > 1) {
     const rawWeights = orderedRoots.map((rid) => Math.max(1.15, Math.pow(calcWeight(rid), 0.76)));
     const rawTotal = rawWeights.reduce((acc, v) => acc + v, 0) || 1;
     const gapPerRoot = Math.min(0.058, (Math.PI * 0.26) / Math.max(2, orderedRoots.length));
     const availCircle = Math.PI * 2 - gapPerRoot * orderedRoots.length;
     // 保证任意小型学科也拥有至少 ~13° 扇面角间距，并为内环预留从容呼吸半径以容纳全部 12 枚学科名牌
     const minRootSpan = Math.min(0.23, availCircle / (orderedRoots.length * 1.58));
     const prelimSpans = rawWeights.map((w) => Math.max(minRootSpan, (w / rawTotal) * availCircle));
     const prelimSum = prelimSpans.reduce((acc, v) => acc + v, 0) || 1;
     const finalSpans = prelimSpans.map((sp) => (sp / prelimSum) * availCircle);
     const innerRingR = Math.max(245, 162 + orderedRoots.length * 15);
     let curA = -Math.PI / 2;
     orderedRoots.forEach((rid, idx) => {
      const span = finalSpans[idx];
      const isTinyRoot = calcWeight(rid) < 1.6;
      const hubR = isTinyRoot ? innerRingR + 40 : innerRingR;
      placeSectorSubtree(rid, 0, curA, curA + span, hubR);
      curA += span + gapPerRoot;
     });
    }

    if (standalone.length) {
     standalone.sort((a, b) => String(a.subject || '').localeCompare(String(b.subject || ''), 'zh-CN'));
     const innerSparkR = orderedRoots.length ? Math.max(160, (162 + orderedRoots.length * 15) * 0.62) : 170;
     standalone.forEach((nd, i) => {
      const ang = (i / Math.max(1, standalone.length)) * Math.PI * 2 - Math.PI / 4;
      const rr = innerSparkR + (i % 2) * 32;
      nd.tx = Math.cos(ang) * rr * ELLIPSE_X;
      nd.ty = Math.sin(ang) * rr * ELLIPSE_Y;
     });
    }
   } else {
    this._isRadialTree = false;
    this._radialRootIds = [];
    const nodeGapX = isNarrow ? 176 : 198;
    const levelGapY = isNarrow ? 116 : 128;
    const treeBlockGap = isNarrow ? 124 : 146;
    const wideFanLimit = isNarrow ? 5 : 7;
    const spanCache = new Map();
    const calcSpan = (id) => {
     if (spanCache.has(id)) return spanCache.get(id);
     const kids = childrenMap.get(id) || [];
     if (!kids.length) {
      spanCache.set(id, 1);
      return 1;
     }
     if (kids.length > wideFanLimit) {
      let maxRowSpan = 1;
      for (let i = 0; i < kids.length; i += wideFanLimit) {
       let rowSum = 0;
       for (let j = i; j < Math.min(kids.length, i + wideFanLimit); j++) rowSum += calcSpan(kids[j]);
       if (rowSum > maxRowSpan) maxRowSpan = rowSum;
      }
      spanCache.set(id, Math.max(1, maxRowSpan));
      return spanCache.get(id);
     }
     let sum = 0;
     for (const k of kids) sum += calcSpan(k);
     spanCache.set(id, Math.max(1, sum));
     return spanCache.get(id);
    };

    let cursorX = 0;
    let maxTreeY = 0;
    const maxRowWidth = isNarrow ? nodeGapX * 4.2 : Math.max(nodeGapX * 7, cvW * 1.45);
    let curRowY = 0;
    let curRowBottomY = 0;
    for (const rid of roots) {
     const wPx = calcSpan(rid) * nodeGapX;
     if (cursorX > 0 && cursorX + wPx > maxRowWidth) {
      curRowY = curRowBottomY + levelGapY * 1.35;
      cursorX = 0;
      curRowBottomY = curRowY;
     }
     const placeShifted = (id, leftX, baseY) => {
      const span = calcSpan(id);
      const widthPx = span * nodeGapX;
      const nd = this.byId.get(id);
      if (nd) {
       nd.tx = leftX + widthPx / 2;
       nd.ty = baseY;
       maxTreeY = Math.max(maxTreeY, nd.ty);
      }
      const kids = childrenMap.get(id) || [];
      if (!kids.length) return baseY;
      let deepestY = baseY;
      let rowY = baseY + levelGapY;
      for (let i = 0; i < kids.length; i += wideFanLimit) {
       const rowKids = kids.slice(i, i + wideFanLimit);
       const rowSpan = rowKids.reduce((acc, k) => acc + calcSpan(k), 0);
       const rowW = rowSpan * nodeGapX;
       let curX = leftX + Math.max(0, (widthPx - rowW) / 2);
       let rowMaxY = rowY;
       const midIdx = (rowKids.length - 1) * 0.5;
       rowKids.forEach((kid, kIdx) => {
        const ks = calcSpan(kid);
        const archBowY = rowKids.length >= 4 ? Math.abs(kIdx - midIdx) * 9 : 0;
        const kidBottom = placeShifted(kid, curX, rowY + archBowY);
        if (kidBottom > rowMaxY) rowMaxY = kidBottom;
        curX += ks * nodeGapX;
       });
       deepestY = Math.max(deepestY, rowMaxY);
       rowY = rowMaxY + levelGapY * 0.86;
      }
      return deepestY;
     };
     const rootBottom = placeShifted(rid, cursorX, curRowY);
     curRowBottomY = Math.max(curRowBottomY, rootBottom);
     maxTreeY = Math.max(maxTreeY, rootBottom);
     cursorX += wPx + treeBlockGap;
    }

    if (standalone.length) {
     const perRow = isNarrow ? Math.min(4, standalone.length) : Math.min(8, standalone.length);
     const baseY = roots.length ? maxTreeY + levelGapY * 1.35 : 0;
     const totalW = (perRow - 1) * nodeGapX;
     standalone.forEach((nd, i) => {
      const r = Math.floor(i / perRow);
      const c = i % perRow;
      const rowLen = Math.min(perRow, standalone.length - r * perRow);
      const rowOffset = ((perRow - rowLen) * nodeGapX) / 2;
      nd.tx = c * nodeGapX + rowOffset - totalW / 2;
      nd.ty = baseY + r * (levelGapY * 0.88) + Math.abs(c - (rowLen - 1) * 0.5) * 6;
     });
    }
   }

   // 整体居中到原点，并精确记录星盘中心偏移以保证 d3.linkRadial 极坐标曲率严丝合缝
   if (this.nodes.length) {
    const coreNodes =
     this._isRadialTree && this.nodes.length > 100
      ? this.nodes.filter((n) => n.kind !== 'unresolved')
      : this.nodes;
    const refNodes = coreNodes.length ? coreNodes : this.nodes;
    const xs = refNodes.map((n) => n.tx ?? 0);
    const ys = refNodes.map((n) => n.ty ?? 0);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    for (const n of this.nodes) {
     n.tx = (n.tx ?? 0) - cx;
     n.ty = (n.ty ?? 0) - cy;
    }
    this._radialOrigin = [-cx, -cy];
   }
  }
  const rawMotion = Number(document.documentElement.dataset.motion ?? 2);
  const reduced = this._isReducedMotion();
  const motion = reduced ? 0 : (rawMotion > 0 ? rawMotion : 2);
  if (immediate || reduced || motion <= 1) {
   this.nodes.forEach((n) => {
    n.x = n.tx ?? n.x;
    n.y = n.ty ?? n.y;
   });
   this.morphAlpha = 0;
  } else {
   const isMob = (window.innerWidth || 1280) <= 860;
   const maxStaggered = isMob ? 8 : 12;
   this._morphReverse = !this._morphReverse;
   this._morphStart = performance.now();
   const total = this.nodes.length;
   this.nodes.forEach((n, idx) => {
    n._sx = n.x;
    n._sy = n.y;
    const rank = this._morphReverse ? total - 1 - idx : idx;
    n._morphDelay = rank < maxStaggered ? rank * 24 : maxStaggered * 24;
   });
   this.morphAlpha = 1.0;
  }
  this._syncRestLengths();
  this.updateMasteryHud();
  this._measureLayoutBoxes();
  if (!preserveCamera) {
   this.fitCamera({ immediate: immediate || reduced, useTargetCoords: true });
  }
  this.requestRender();
 }

 _minZoom() {
  const n = this.nodes?.length || 0;
  if (n > 450) return 0.05;
  if (n > 150) return 0.08;
  return 0.16;
 }

 fitCamera({ immediate = false, useTargetCoords = false } = {}) {
  const cv = this.root.querySelector('#graphCanvas');
  if (!cv || !this.nodes.length) return;
  const w = cv.clientWidth || 900;
  const h = cv.clientHeight || 640;
  const useFolded = this.layout === 'force' && this.collapsedSubjects;
  const targetNodes = useFolded
   ? this.nodes.filter((n) =>
      w <= 560
       ? n.kind === 'subject_hub' || n._isSubjectHub || this.expandedSubjects.has(n.subject || '通用')
       : n.kind === 'subject_hub' || n._isSubjectHub || n.status === 'learning' || n.status === 'review' || this.expandedSubjects.has(n.subject || '通用')
     )
   : this.layout === 'tree' && this._isRadialTree && this.nodes.length > 110
   ? this.nodes.filter((n) => n.kind !== 'unresolved')
   : this.nodes;
  const fitList = targetNodes.length ? targetNodes : this.nodes;
  const xs = fitList.map((n) => (useTargetCoords ? (n.tx ?? n.x) : n.x));
  const ys = fitList.map((n) => (useTargetCoords ? (n.ty ?? n.y) : n.y));
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);

  // 严格避开顶部 HUD 浮栏、底部图例与安全边距，保证百篇乃至千篇大图都能完整收入视野不裁边
  const hudEl = this.root.querySelector('.graph-hud-top');
  const hudRect = hudEl?.getBoundingClientRect?.();
  const rawHudH = hudEl ? Math.max(hudEl.offsetHeight, hudRect?.height || 0) : 52;
  const hudH = Math.min(rawHudH, w <= 860 ? 96 : 148) + (w <= 860 ? 18 : 26);
  const botSafe = w <= 860 ? 86 : 84;
  const padX = w <= 860 ? 52 : 96;
  const availH = Math.max(180, h - hudH - botSafe);
  const availW = Math.max(160, w - padX * (w <= 860 ? 1.4 : 1));
  const spanX = Math.max(200, maxX - minX);
  const spanY = Math.max(180, maxY - minY);
  const fitX = availW / (spanX + (w <= 860 ? 120 : 140));
  const fitY = availH / (spanY + 140);
  const kRaw = Math.min(fitX, fitY);
  const kMin = this._minZoom();
  const k = Math.max(kMin, Math.min(kRaw, 1.24));
  const tx = (minX + maxX) / 2;
  const targetCenterY = hudH + availH / 2;
  const ty = (minY + maxY) / 2 - (targetCenterY - h / 2) / k;
  this._glideCameraTo(tx, ty, k, { immediate });
 }

 _syncLayoutSegUi() {
  const activeKey = this.viewMode === 'list' ? 'list' : (this.layout || 'tree');
  this.root?.querySelectorAll('#gLayoutSeg [data-l]').forEach((x) => x.classList.toggle('on', x.dataset.l === activeKey));
  this.root?.querySelectorAll('#gLayoutSegMob [data-l]').forEach((x) => x.classList.toggle('on', x.dataset.l === activeKey));
  const mobListBtn = this.root?.querySelector('#btnGraphMobListToggle');
  if (mobListBtn) {
   mobListBtn.classList.toggle('on', this.viewMode === 'list');
   mobListBtn.title = this.viewMode === 'list' ? '切回图谱画布' : '切换为三级列表';
   mobListBtn.innerHTML = this.viewMode === 'list' ? ICONS.navGraph : ICONS.listTree;
  }
 }

 _drawSyncedGrid(ctx, w, h, C) {
  const isMob = w <= 860;
  const isDark = document.documentElement.dataset.theme === 'dark';
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  const [ir, ig, ib] = C.inkRgb || (isDark ? [236, 239, 246] : [21, 21, 25]);

  if (this.gridMode === 'dots') {
   // 离屏 CanvasPattern 瓦片贴图替代每帧 2,600+ 次独立 ctx.arc()，耗时从 ~12ms 降至 <0.1ms
   const gap = isMob ? 32 : 22;
   const ox = (((-this.cam.x * this.cam.k + w * 0.5) % gap) + gap) % gap;
   const oy = (((-this.cam.y * this.cam.k + h * 0.5) % gap) + gap) % gap;
   const baseAlpha = isDark ? 0.1 : 0.075;
   const patKey = `${gap}|${ir},${ig},${ib}|${baseAlpha}`;
   let pat = this._dotPatternCache.key === patKey ? this._dotPatternCache.pattern : null;
   if (!pat) {
    const tile = document.createElement('canvas');
    tile.width = gap;
    tile.height = gap;
    const tctx = tile.getContext('2d');
    if (tctx) {
     tctx.fillStyle = `rgba(${ir}, ${ig}, ${ib}, ${baseAlpha})`;
     tctx.beginPath();
     tctx.arc(gap * 0.5, gap * 0.5, 0.85, 0, Math.PI * 2);
     tctx.fill();
     pat = ctx.createPattern(tile, 'repeat');
     this._dotPatternCache = { key: patKey, pattern: pat };
    }
   }
   ctx.save();
   if (pat) {
    ctx.translate(ox - gap * 0.5, oy - gap * 0.5);
    ctx.fillStyle = pat;
    ctx.fillRect(-gap, -gap, w + gap * 2, h + gap * 2);
   }
   ctx.restore();

   // 边缘轻柔径向渐隐（同背景色零透明度过渡，彻底杜绝黑边暗角迷雾）
   ctx.save();
   const [br, bg, bb] = C.bgRgb || (isDark ? [18, 19, 23] : [249, 249, 246]);
   const vig = ctx.createRadialGradient(w * 0.5, h * 0.5, Math.min(w, h) * 0.24, w * 0.5, h * 0.5, Math.hypot(w, h) * 0.56);
   vig.addColorStop(0, `rgba(${br}, ${bg}, ${bb}, 0)`);
   vig.addColorStop(1, `rgba(${br}, ${bg}, ${bb}, 1)`);
   ctx.globalAlpha = 0.72;
   ctx.fillStyle = vig;
   ctx.fillRect(0, 0, w, h);

   // 跟随鼠标档仅局部重绘光标 120px 半径内的约 30 个近域点
   const followPtr = !isMob && motion >= 3 && this._pointerScreen?.inside;
   if (followPtr) {
    const px = this._pointerScreen.x;
    const py = this._pointerScreen.y;
    const xStart = ox + Math.max(0, Math.floor((px - 120 - ox) / gap)) * gap;
    const yStart = oy + Math.max(0, Math.floor((py - 120 - oy) / gap)) * gap;
    const xEnd = Math.min(w, px + 120);
    const yEnd = Math.min(h, py + 120);
    ctx.fillStyle = `rgba(${ir}, ${ig}, ${ib}, ${Math.max(0.05, 0.145 - baseAlpha).toFixed(3)})`;
    ctx.globalAlpha = 1;
    ctx.beginPath();
    for (let y = yStart; y <= yEnd; y += gap) {
     for (let x = xStart; x <= xEnd; x += gap) {
      const dx = x - px;
      const dy = y - py;
      if (dx * dx + dy * dy < 14400) {
       ctx.moveTo(x + 0.9, y);
       ctx.arc(x, y, 0.9, 0, Math.PI * 2);
      }
     }
    }
    ctx.fill();
   }
   ctx.restore();
   return;
  }

  // 细线坐标纸（Aceternity 风格：1px 极淡方格 + 四周径向渐隐）
  const stepPx = isMob ? 36 : this.cam.k < 0.6 ? 40 : 24;
  const ox = (((-this.cam.x * this.cam.k + w * 0.5) % stepPx) + stepPx) % stepPx;
  const oy = (((-this.cam.y * this.cam.k + h * 0.5) % stepPx) + stepPx) % stepPx;
  ctx.save();
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 1;
  ctx.globalAlpha = isDark ? 0.52 : 0.62;
  ctx.beginPath();
  for (let x = ox; x <= w; x += stepPx) {
   const sx = Math.round(x) + 0.5;
   ctx.moveTo(sx, 0);
   ctx.lineTo(sx, h);
  }
  for (let y = oy; y <= h; y += stepPx) {
   const sy = Math.round(y) + 0.5;
   ctx.moveTo(0, sy);
   ctx.lineTo(w, sy);
  }
  ctx.stroke();
  // 边缘同底色径向渐隐（零黑边迷雾）
  const [br, bg, bb] = C.bgRgb || (isDark ? [18, 19, 23] : [249, 249, 246]);
  const vig = ctx.createRadialGradient(w * 0.5, h * 0.5, Math.min(w, h) * 0.28, w * 0.5, h * 0.5, Math.hypot(w, h) * 0.54);
  vig.addColorStop(0, `rgba(${br}, ${bg}, ${bb}, 0)`);
  vig.addColorStop(1, `rgba(${br}, ${bg}, ${bb}, 1)`);
  ctx.globalAlpha = 0.82;
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, w, h);
  ctx.restore();
 }

 startRenderLoop() {
  cancelAnimationFrame(this.raf);
  this.raf = 0;
  const cv = this.root.querySelector('#graphCanvas');
  if (!cv) return;

  let cachedTheme = '';
  let C = null;
  const ctx = cv.getContext('2d');
  if (!ctx) return;

  // 缓存画布与 HUD 尺寸（仅在 ResizeObserver / HUD 更新时测量，帧循环内 0 次 DOM 同步回流）
  this._measureLayoutBoxes();
  this._lastIsMobBp = (window.innerWidth || 1280) <= 860;
  if (this._ro) this._ro.disconnect();
  if (typeof ResizeObserver !== 'undefined') {
   this._ro = new ResizeObserver(() => {
    this._measureLayoutBoxes();
    const nowMob = (window.innerWidth || 1280) <= 860;
    if (nowMob !== this._lastIsMobBp) {
     this._lastIsMobBp = nowMob;
     this._syncLayoutSegUi();
     this._syncPerspectiveUi();
     this._labelCache.clear();
     if (this.viewMode === 'graph' && this.nodes.length) {
      this.fitCamera({ immediate: true });
     }
    }
    this.requestRender();
   });
   this._ro.observe(cv);
  }
  if (this._mo) this._mo.disconnect();
  this._mo = new MutationObserver(() => {
   cachedTheme = '';
   this._measureLayoutBoxes();
   this._syncGraphLegend();
   this.requestRender();
  });
  this._mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'data-palette', 'data-motion', 'style'] });
  if (this.root) {
   this._mo.observe(this.root, { attributes: true, attributeFilter: ['class'] });
  }

  const subjColor = (subj) => this._subjectColorFor(subj, document.documentElement.dataset.theme === 'dark');

  // 预计算并缓存标签折行与 measureText 宽度（消除每帧 ~500 次 DirectWrite 文本排版开销）
  const getLabelLayout = (rawName, isNarrowCv, isSubjFoldedHub, fontStr, fontSize) => {
   const key = `${rawName}|${isNarrowCv ? 1 : 0}|${isSubjFoldedHub ? 1 : 0}|${fontSize}`;
   let entry = this._labelCache.get(key);
   if (entry) return entry;
   const dispName =
    isNarrowCv && isSubjFoldedHub && rawName.length > 9
     ? (() => {
        const segs = rawName.split(/[、，,]/).map((s) => s.trim()).filter(Boolean);
        if (segs.length >= 2 && segs[0].length <= 6 && segs[0].length + segs[1].length <= 10) {
         return `${segs[0]}·${segs[1]}`;
        }
        if (segs[0] && segs[0].length >= 2 && segs[0].length <= 10) return segs[0];
        const byAnd = rawName.split(/[与及]/).map((s) => s.trim()).filter(Boolean);
        if (byAnd[0] && byAnd[0].length >= 2 && byAnd[0].length <= 10) return byAnd[0];
        return rawName.slice(0, 10);
       })()
     : rawName;
   const maxPerLine = isNarrowCv ? 7 : isSubjFoldedHub ? 15 : 12;
   let lines = [dispName];
   if (dispName.length > maxPerLine) {
    const mid = Math.ceil(dispName.length / 2);
    let splitIdx = Math.min(maxPerLine, mid);
    outer: for (let d = 0; d <= 5; d++) {
     for (const p of [mid - d, mid + d]) {
      if (p > 2 && p < dispName.length - 1 && /[、，,·\s/与及]/.test(dispName[p])) {
       splitIdx = p + 1;
       break outer;
      }
     }
    }
    const l1 = dispName.slice(0, splitIdx).replace(/[·、，,]$/, '').trim();
    const rest = dispName.slice(splitIdx).replace(/^[·、，,]/, '').trim();
    const l2 = !isSubjFoldedHub && rest.length > maxPerLine + 2 ? rest.slice(0, maxPerLine + 1) + '…' : rest;
    lines = [l1, l2].filter(Boolean);
   }
   ctx.font = fontStr;
   let maxLineW = 0;
   for (let i = 0; i < lines.length; i++) {
    const lw = ctx.measureText(lines[i]).width;
    if (lw > maxLineW) maxLineW = lw;
   }
   entry = { lines, maxLineW };
   if (this._labelCache.size > 2400) this._labelCache.clear();
   this._labelCache.set(key, entry);
   return entry;
  };

  const draw = () => {
   this.raf = 0;
   if (!cv.isConnected || document.hidden || !this.root?.classList.contains('active') || this.viewMode !== 'graph') {
    return;
   }
   this._dirty = false;

   const w = this._layoutMetrics.w || cv.clientWidth || 800;
   const h = this._layoutMetrics.h || cv.clientHeight || 600;
   const isHeavyGraph = this.nodes.length > 260 || this.links.length > 1000;
   const rawDpr = Math.min(Math.max(window.devicePixelRatio || 1, 1), isHeavyGraph ? 2.0 : 2.5);
   const dpr = isHeavyGraph && this._isInteracting ? Math.min(rawDpr, 1.45) : rawDpr;
   const targetW = Math.round(w * dpr);
   const targetH = Math.round(h * dpr);
   if (cv.width !== targetW || cv.height !== targetH) {
    cv.width = targetW;
    cv.height = targetH;
   }
   ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

   const docRoot = document.documentElement;
   const curThemeSig = `${docRoot.dataset.skin || ''}|${docRoot.dataset.theme || ''}|${docRoot.dataset.palette || ''}|${docRoot.style.getPropertyValue('--accent')}`;
   if (!C || cachedTheme !== curThemeSig) {
    cachedTheme = curThemeSig;
    const cs = getComputedStyle(docRoot);
    C = {
     ink: cs.getPropertyValue('--ink').trim() || '#151519',
     ink2: cs.getPropertyValue('--ink-2').trim() || '#5C5C66',
     ink3: cs.getPropertyValue('--ink-3').trim() || '#94949E',
     line: cs.getPropertyValue('--line').trim() || '#E5E5DF',
     bg: cs.getPropertyValue('--bg').trim() || '#F9F9F6',
     elev: cs.getPropertyValue('--bg-elev').trim() || '#FFFFFF',
     accent: cs.getPropertyValue('--accent').trim() || '#9A521E',
     ok: cs.getPropertyValue('--ok').trim() || '#1B7F5E',
     warn: cs.getPropertyValue('--warn').trim() || '#AE6818',
     danger: cs.getPropertyValue('--err').trim() || cs.getPropertyValue('--danger').trim() || '#C43E32',
     idea: cs.getPropertyValue('--idea').trim() || '#6746C8',
    };
    C.inkRgb = hexToRgbTuple(C.ink);
    C.ink3Rgb = hexToRgbTuple(C.ink3);
    C.accentRgb = hexToRgbTuple(C.accent);
    C.bgRgb = hexToRgbTuple(C.bg);
   }

   this._stepLivePhysics();

   // 使用实底背景 + 随相机同步平移缩放的离屏瓦片点阵/坐标网格
   ctx.fillStyle = C.bg;
   ctx.fillRect(0, 0, w, h);
   this._drawSyncedGrid(ctx, w, h, C);

   const k = this.cam.k;
   const halfW = w * 0.5;
   const halfH = h * 0.5;
   const camX = this.cam.x;
   const camY = this.cam.y;

   const focusNode = this.draggingNode || this.hover || this.selected;
   const hasFocus = Boolean(focusNode || this.pathIds.length);
   const pathSet = this.pathIds.length ? new Set(this.pathIds) : null;
   const focus1Hop = new Set();
   const focus2Hop = new Set();
   if (focusNode) {
    const h1 = this.adjMap?.get(focusNode.id);
    if (h1) {
     for (const id1 of h1) focus1Hop.add(id1);
     // 超大枢纽（>36 条直连边，如千篇库总索引）只高亮精确 1 跳，避免悬停每帧展开上万次 2 跳卡顿
     if (h1.size <= 36) {
      for (const id1 of h1) {
       const h2 = this.adjMap?.get(id1);
       if (!h2 || h2.size > 48) continue;
       for (const id2 of h2) {
        if (id2 !== focusNode.id && !focus1Hop.has(id2)) focus2Hop.add(id2);
       }
      }
     }
    }
   }

   this._lastCanvasW = w;
   const isDarkTheme = docRoot.dataset.theme === 'dark';
   const qStr = String(this.searchQuery || '').trim();
   if (this._parsedQuery.raw !== qStr) {
    this._parsedQuery = parseGraphQuery(qStr);
   }
   const hasQuery = this._parsedQuery.terms.length > 0;
   const isPureNotesDraw = this.graphPerspective === 'notes' || this.effectiveTier === 'notes';
   const effectiveCollapsed =
    this.layout === 'force' &&
    !isPureNotesDraw &&
    this.collapsedSubjects &&
    !this.onlyIsolated &&
    this.scopeHops === 0 &&
    !hasQuery &&
    !this.subjectFilter;
   const visSig = `${this.nodes.length}|${this.links.length}|${this.subjectFilter}|${qStr}|${this.onlyIsolated ? 1 : 0}|${this.hideIsolated ? 1 : 0}|${this.scopeHops}|${this.scopeDir}|${this.selected?.id || ''}|${this.pathIds.length}|${effectiveCollapsed ? 1 : 0}|${this.expandedSubjects.size}|${w > 560 ? 1 : 0}|${this._timelapse?.active ? Math.floor(this._timelapse.cursor) : -1}`;
   let lastVis = this._cachedLastVis;
   if (this._visDirty || !lastVis || this._visCacheSig !== visSig) {
    this._visDirty = false;
    this._visCacheSig = visSig;
    let visibleSet = null;
    const intersectVis = (candSet) => {
     if (!visibleSet) {
      visibleSet = candSet;
     } else {
      for (const id of Array.from(visibleSet)) {
       if (!candSet.has(id)) visibleSet.delete(id);
      }
     }
    };

    if (this.subjectFilter) {
     const sfSet = new Set();
     for (let i = 0; i < this.nodes.length; i++) {
      const n = this.nodes[i];
      if (this._matchesSubjectFilter(n.subject)) sfSet.add(n.id);
     }
     intersectVis(sfSet);
    }
    if (hasQuery) {
     const qSet = new Set();
     for (let i = 0; i < this.nodes.length; i++) {
      const n = this.nodes[i];
      if (matchesGraphQuery(n, this._parsedQuery)) qSet.add(n.id);
     }
     intersectVis(qSet);
    }
    if (this.onlyIsolated) {
     const isoSet = new Set();
     for (let i = 0; i < this.nodes.length; i++) {
      if ((this.nodes[i]._degree || 0) === 0) isoSet.add(this.nodes[i].id);
     }
     intersectVis(isoSet);
    } else if (this.hideIsolated) {
     const connSet = new Set();
     for (let i = 0; i < this.nodes.length; i++) {
      if ((this.nodes[i]._degree || 0) > 0 || this.nodes[i].kind === 'subject_hub') connSet.add(this.nodes[i].id);
     }
     intersectVis(connSet);
    }
    if (this.scopeHops > 0) {
     const seed = this.selected || this.nodes[0];
     if (seed) {
      const hopSet = computeLocalNeighborhood(seed.id, this.links, this.scopeHops, this.scopeDir || 'both');
      intersectVis(hopSet);
     }
    }
    if (this._timelapse?.active && this._timelapse.sortedIds.length) {
     const tlCount = Math.max(1, Math.min(this._timelapse.sortedIds.length, Math.floor(this._timelapse.cursor)));
     const tlSet = new Set(this._timelapse.sortedIds.slice(0, tlCount));
     intersectVis(tlSet);
    }

    lastVis = new Set();
    for (let i = 0; i < this.nodes.length; i++) {
     const nd = this.nodes[i];
     if (visibleSet && !visibleSet.has(nd.id)) continue;
     if (effectiveCollapsed) {
      if (nd.kind === 'subject_hub' || nd._isSubjectHub || this.selected?.id === nd.id || (pathSet && pathSet.has(nd.id)) || this.expandedSubjects.has(nd.subject || '未分类')) {
       lastVis.add(nd.id);
      } else if (w > 560 && (nd.status === 'learning' || nd.status === 'review')) {
       lastVis.add(nd.id);
      }
     } else {
      lastVis.add(nd.id);
     }
    }
    this._cachedLastVis = lastVis;
   }
   this._lastVisibleIds = lastVis;

   const foldedHubScreenR = (total) =>
    w <= 560
     ? Math.max(10.5, Math.min(20.5, 7.6 + Math.sqrt(total || 1) * 1.4)) * Math.max(0.86, Math.min(1.12, k))
     : Math.max(12.5, Math.min(30, 8.6 + Math.sqrt(total || 1) * 3.1)) * Math.max(0.84, Math.min(1.18, k));

   const masteryColor = (n) => {
    if (n.kind === 'unresolved') return C.ink3;
    if (n.kind === 'subject_hub') return subjColor(n.subject);
    if (n.kind === 'idea' || n.nodeRole === 'branch') return C.idea;
    const m = Number(n.mastery || 0);
    const hasDebt = Boolean(n.has_debt || n.attribution_source === 'wrong_debt' || n.zone === 'danger');
    if (hasDebt || (n.status === 'review' && m < 0.45)) return C.danger;
    if (n.status === 'mastered' || m >= 0.8) return C.ok;
    if (n.status === 'review' || m >= 0.45) return C.warn;
    if (n.status === 'learning' || m > 0) return C.accent;
    return C.ink3;
   };
   const resolveNodeColor = (n) => {
    if (this.colorMode === 'groups') {
     const gCol = evaluateGroupColor(n, this.colorGroups, isDarkTheme);
     if (gCol) return gCol;
    }
    if (this.colorMode === 'subject' || (isPureNotesDraw && n.kind !== 'unresolved')) {
     if (n.kind === 'unresolved') return C.ink3;
     return n.kind === 'idea' ? C.idea : subjColor(n.subject);
    }
    if (n.kind === 'note_leaf' && this.graphPerspective === 'fused') {
     const m = Number(n.mastery || 0);
     if (n.status === 'mastered' || m >= 0.8) return C.ok;
     if (n.status === 'review' && m < 0.45) return C.danger;
     return C.accent;
    }
    return masteryColor(n);
   };

   const hudSafeTop = this._layoutMetrics.hudTop || 68;
   const hudSafeTopForce = this._layoutMetrics.hudTopForce || 76;
   const legendSafeBot = this._layoutMetrics.legendBot || 70;
   const legendSafeBotForce = this._layoutMetrics.legendBotForce || 72;

   // 1. 学科大陆边界与顶部角标（纯笔记模式延迟至节点层之上冠顶避让绘制，彻底杜绝笔记方卡遮挡目录名牌）
   const subjTitleRects = [];
   const deferredPureNoteBanners = [];
   if (this.layout === 'force' && this.nodes.length > 0) {
    const groups = new Map();
    for (let i = 0; i < this.nodes.length; i++) {
     const n = this.nodes[i];
     if (n.kind === 'idea' || n.kind === 'unresolved') continue;
     const s = n.subject || '通用';
     let arr = groups.get(s);
     if (!arr) {
      arr = [];
      groups.set(s, arr);
     }
     arr.push(n);
    }
    const orderedGroups = [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
    const denseSubjects = orderedGroups.length > 10;
    for (let gi = 0; gi < orderedGroups.length; gi++) {
     const [subj, arr] = orderedGroups[gi];
     let sumX = 0;
     let sumY = 0;
     let minSy = Infinity;
     let maxSy = -Infinity;
     let minSx = Infinity;
     let maxSx = -Infinity;
     for (let i = 0; i < arr.length; i++) {
      sumX += arr[i].x;
      sumY += arr[i].y;
      const nsx = (arr[i].x - camX) * k + halfW;
      const nsy = (arr[i].y - camY) * k + halfH;
      if (nsy < minSy) minSy = nsy;
      if (nsy > maxSy) maxSy = nsy;
      if (nsx < minSx) minSx = nsx;
      if (nsx > maxSx) maxSx = nsx;
     }
     const cx = sumX / arr.length;
     const cy = sumY / arr.length;
     let maxDist = 0;
     for (let i = 0; i < arr.length; i++) {
      const d = Math.hypot(arr[i].x - cx, arr[i].y - cy);
      if (d > maxDist) maxDist = d;
     }
     const worldR = Math.max(75, maxDist + 56);
     const screenR = worldR * k;
     const sx = (cx - camX) * k + halfW;
     const sy = (cy - camY) * k + halfH;
     if (sx + screenR < -30 || sx - screenR > w + 30 || sy + screenR < -30 || sy - screenR > h + 30) continue;
     const sCol = subjColor(subj);

     ctx.save();
     const [sr, sg, sb] = hexToRgbTuple(sCol);
     const grad = ctx.createRadialGradient(sx, sy, screenR * 0.08, sx, sy, screenR);
     grad.addColorStop(0, `rgba(${sr}, ${sg}, ${sb}, 1)`);
     grad.addColorStop(1, `rgba(${sr}, ${sg}, ${sb}, 0)`);
     ctx.globalAlpha = k < 0.65 ? (isPureNotesDraw ? 0.078 : denseSubjects ? 0.055 : 0.085) : 0.05;
     ctx.fillStyle = grad;
     ctx.beginPath();
     ctx.arc(sx, sy, screenR, 0, Math.PI * 2);
     ctx.fill();

     if (!(this.nodes.length > 110 && orderedGroups.length >= 4)) {
      ctx.setLineDash([4, 6]);
      ctx.strokeStyle = sCol;
      ctx.globalAlpha = k < 0.65 ? (denseSubjects ? 0.18 : 0.28) : 0.15;
      ctx.lineWidth = 1.05;
      ctx.beginPath();
      ctx.arc(sx, sy, screenR, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
     }

     if (!effectiveCollapsed && !(this.showSubjectHubs && !isPureNotesDraw)) {
      if (isPureNotesDraw) {
       deferredPureNoteBanners.push({
        subj,
        count: arr.length,
        sCol,
        sx,
        sy,
        minSx,
        maxSx,
        minSy,
        maxSy,
        denseSubjects,
       });
      } else {
       const rawSubj = cleanGraphSubject(subj);
       const dispSubj = denseSubjects && rawSubj.length > 11 ? rawSubj.slice(0, 10) + '…' : rawSubj;
       const rawLabelY = k < 0.52 ? sy : sy - screenR - 8;
       const labelY = Math.max(hudSafeTopForce, Math.min(h - legendSafeBotForce, rawLabelY));
       const fSize = k < 0.52 ? (denseSubjects ? 12 : 13.5) : 12.5;
       const fStr = `600 ${fSize}px Inter, sans-serif`;
       const tw = getLabelLayout(dispSubj, false, true, fStr, fSize).maxLineW;
       const labelX = Math.max(tw / 2 + 12, Math.min(w - tw / 2 - 12, sx));
       const sRect = [labelX - tw / 2 - 10, labelY - fSize * 0.72 - 5, labelX + tw / 2 + 10, labelY + fSize * 0.72 + 5];
       const hitSubj = subjTitleRects.some(
        (p) => !(sRect[2] < p[0] || sRect[0] > p[2] || sRect[3] < p[1] || sRect[1] > p[3]),
       );
       if (!hitSubj) {
        subjTitleRects.push(sRect);
        ctx.font = fStr;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.lineWidth = 4;
        ctx.strokeStyle = C.bg;
        ctx.globalAlpha = denseSubjects ? 0.88 : 0.96;
        ctx.strokeText(dispSubj, labelX, labelY);
        ctx.fillStyle = C.ink;
        ctx.fillText(dispSubj, labelX, labelY);
       }
      }
     }
     ctx.restore();
    }
   }

   // 2. 关系边零对象分配批量合批绘制 + 超大规模图谱 LOD（2 万+双链保持 60fps 零 GC 抖动）
   const totalNodes = this.nodes.length;
   const totalLinks = this.links.length;
   const denseGraph = totalLinks > 85 || totalNodes > 90;
   const ultraDenseGraph = totalLinks > 700 || totalNodes > 260;
   const totalUnres = Number(this._projectionMeta?.unresolvedCount || 0);
   const hasActiveQuery = Boolean(this._parsedQuery?.terms?.length || String(this.searchQuery || '').trim());
   // 大规模图谱宏观鸟瞰时渐隐单次引用的悬空断链噪点（放大或搜索/悬停邻居时平滑完整显露），绝不隐藏任何真实笔记叶节点！
   const ghostHideCutoff = isPureNotesDraw ? 0.54 : 0.46;
   const hideLowRefGhostsAtMacro =
    ((totalNodes > 130 && totalUnres > 28) || (isPureNotesDraw && totalUnres > 14)) &&
    !hasActiveQuery &&
    !this.onlyIsolated &&
    k < ghostHideCutoff;
   const ghostMacroAlpha = hideLowRefGhostsAtMacro ? Math.max(0, Math.min(1, (k - (ghostHideCutoff - 0.16)) / 0.16)) : 1;
   const isRadialTree = this.layout === 'tree' && Boolean(this._isRadialTree);
   const hideTreeMacroTwigs =
    isRadialTree && totalNodes > 110 && !hasActiveQuery && !this.onlyIsolated && k < 0.46;
   const treeTwigAlpha = hideTreeMacroTwigs ? Math.max(0, Math.min(1, (k - 0.34) / 0.12)) : 1;
   const isHiddenLowRefGhost = (nd) => {
    if (!nd || nd.id === focusNode?.id || focus1Hop.has(nd.id)) return false;
    if (nd.kind !== 'unresolved') return false;
    if (hideTreeMacroTwigs && treeTwigAlpha <= 0.02 && (nd.ref_count || 1) <= 1) {
     return true;
    }
    return (
     hideLowRefGhostsAtMacro &&
     ghostMacroAlpha <= 0.02 &&
     (nd.ref_count || 1) <= 1 &&
     (nd._degree || 0) <= 1
    );
   };

   const lwScale = Math.max(0.5, Math.min(2.2, Number(this.linkWidthScale || 1.0)));
   const nScale = Math.max(0.65, Math.min(1.6, Number(this.nodeScale || 1.0)));
   const bgNormal = [];
   const bgHierarchy = [];
   const bgTagBridge = [];
   const bgNote = [];
   const bgCross = [];
   const bgAi = [];
   const fgEdges = [];
   const arrowBuckets = { normal: [], focus: [] };
   const drawBgArrows =
    Boolean(this.showArrows) &&
    this.layout !== 'tree' &&
    (!denseGraph || (!ultraDenseGraph && k >= 0.58) || (ultraDenseGraph && !this._isInteracting && k >= 1.15));
   const drawFgArrows = Boolean(this.showArrows);
   const bgEdgeBudget = this._isInteracting && ultraDenseGraph ? 1400 : ultraDenseGraph && k < 0.65 ? 3200 : 12000;
   const bgStride = totalLinks > bgEdgeBudget ? Math.max(1, Math.ceil(totalLinks / bgEdgeBudget)) : 1;
   const useCurvesBg = this.layout === 'tree' && !this._isInteracting;
   const [radOx, radOy] = this._radialOrigin || [0, 0];
   const [ellX, ellY] = this._radialEllipse || [1.32, 0.92];
   const originSx = (radOx - camX) * k + halfW;
   const originSy = (radOy - camY) * k + halfH;

   // 星盘脉络树核心源点与主干弧（让多学科不再悬浮在空洞圆环外，而是从中心知络星核有机生长而出）
   if (isRadialTree && Array.isArray(this._radialRootIds) && this._radialRootIds.length > 1) {
    ctx.save();
    const coreR = Math.max(6, Math.min(15, 34 * k));
    ctx.strokeStyle = C.accent;
    ctx.globalAlpha = hasFocus ? 0.14 : 0.34;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.arc(originSx, originSy, coreR, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = C.accent;
    ctx.globalAlpha = hasFocus ? 0.22 : 0.55;
    ctx.beginPath();
    ctx.arc(originSx, originSy, Math.max(2.4, coreR * 0.34), 0, Math.PI * 2);
    ctx.fill();

    for (let ri = 0; ri < this._radialRootIds.length; ri++) {
     const rNode = this.byId.get(this._radialRootIds[ri]);
     if (!rNode || !lastVis.has(rNode.id)) continue;
     const rx = (rNode.x - camX) * k + halfW;
     const ry = (rNode.y - camY) * k + halfH;
     const dx = rx - originSx;
     const dy = ry - originSy;
     const dist = Math.hypot(dx, dy) || 1;
     if (dist <= coreR + 6) continue;
     const sx0 = originSx + (dx / dist) * coreR;
     const sy0 = originSy + (dy / dist) * coreR;
     const perpX = -dy * 0.12;
     const perpY = dx * 0.12;
     ctx.strokeStyle = subjColor(rNode.subject);
     ctx.lineWidth = 1.25 * lwScale;
     ctx.globalAlpha = hasFocus ? 0.08 : 0.26;
     ctx.beginPath();
     ctx.moveTo(sx0, sy0);
     ctx.quadraticCurveTo((sx0 + rx) * 0.5 + perpX, (sy0 + ry) * 0.5 + perpY, rx, ry);
     ctx.stroke();
    }
    if (Array.isArray(this._treeVirtualStems) && this._treeVirtualStems.length) {
     ctx.setLineDash([3, 3.5]);
     ctx.lineWidth = 0.95 * lwScale;
     ctx.globalAlpha = hasFocus ? 0.07 : 0.22;
     for (let vi = 0; vi < this._treeVirtualStems.length; vi++) {
      const [pId, cId] = this._treeVirtualStems[vi];
      const pN = this.byId.get(pId);
      const cN = this.byId.get(cId);
      if (!pN || !cN || !lastVis.has(pId) || !lastVis.has(cId)) continue;
      if (isHiddenLowRefGhost(cN)) continue;
      const x1 = (pN.x - camX) * k + halfW;
      const y1 = (pN.y - camY) * k + halfH;
      const x2 = (cN.x - camX) * k + halfW;
      const y2 = (cN.y - camY) * k + halfH;
      ctx.strokeStyle = subjColor(pN.subject);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
     }
     ctx.setLineDash([]);
    }
    ctx.restore();
   }

   for (let li = 0; li < totalLinks; li++) {
    const l = this.links[li];
    if (!l.confirmed && !this.showAI) continue;
    if (!lastVis.has(l.src) || !lastVis.has(l.dst)) continue;
    if (isHiddenLowRefGhost(l.a) || isHiddenLowRefGhost(l.b)) continue;
    const inPath = Boolean(pathSet && pathSet.has(l.src) && pathSet.has(l.dst));
    const isFocusedEdge = inPath || Boolean(focusNode && (l.src === focusNode.id || l.dst === focusNode.id));
    // 脉络树静息态仅绘制主干树枝，彻底消灭跨分支长斜线扫帚毛球；悬停/选中任意节点时高亮显露其全部跨分支关联
    if (this.layout === 'tree' && !isFocusedEdge && this._treeEdgeKeys?.size) {
     const isTreeSpine = this._treeEdgeKeys.has(`${l.src}->${l.dst}`);
     if (!isTreeSpine && totalNodes > 44) continue;
    }
    if (!isFocusedEdge && bgStride > 1 && li % bgStride !== 0 && l.type !== 'subj_contains' && l.type !== 'part') {
     continue;
    }
    const fromN = l.type === 'part' ? l.b : l.a;
    const toN = l.type === 'part' ? l.a : l.b;
    const x1 = (fromN.x - camX) * k + halfW;
    const y1 = (fromN.y - camY) * k + halfH;
    const x2 = (toN.x - camX) * k + halfW;
    const y2 = (toN.y - camY) * k + halfH;
    if ((x1 < -40 && x2 < -40) || (x1 > w + 40 && x2 > w + 40) || (y1 < -40 && y2 < -40) || (y1 > h + 40 && y2 > h + 40)) {
     continue;
    }

    if (isFocusedEdge) {
     fgEdges.push(li);
    } else if (!l.confirmed || l.type === 'unresolved_link') {
     bgAi.push(li);
    } else if (l.type === 'tag_note') {
     bgTagBridge.push(li);
    } else if (l.type === 'note_wikilink' || l.type === 'note_link' || Boolean(l.has_note_link)) {
     bgNote.push(li);
    } else if (l.type === 'subj_contains' || l.type === 'part') {
     bgHierarchy.push(li);
    } else if (l.type === 'cross' || l.type === 'idea') {
     bgCross.push(li);
    } else {
     bgNormal.push(li);
    }
   }

   const traceBatch = (idxList, strokeStyle, lineWidth, alpha, dash, arrowTarget, isFocusBatch) => {
    if (!idxList.length || alpha <= 0.008) return;
    const allowArrows = isFocusBatch ? drawFgArrows : drawBgArrows;
    const allowCurves = isFocusBatch ? this.layout === 'tree' : useCurvesBg;
    ctx.save();
    ctx.strokeStyle = strokeStyle;
    ctx.lineWidth = lineWidth * lwScale;
    ctx.globalAlpha = alpha;
    if (dash) ctx.setLineDash(dash);
    ctx.beginPath();
    for (let i = 0; i < idxList.length; i++) {
     const li = idxList[i];
     const l = this.links[li];
     const fromN = l.type === 'part' ? l.b : l.a;
     const toN = l.type === 'part' ? l.a : l.b;
     const x1 = (fromN.x - camX) * k + halfW;
     const y1 = (fromN.y - camY) * k + halfH;
     const x2 = (toN.x - camX) * k + halfW;
     const y2 = (toN.y - camY) * k + halfH;
     const isNoteEdge = l.type === 'note_wikilink' || l.type === 'note_link' || Boolean(l.has_note_link);
     const wantArrow = allowArrows && (isNoteEdge || l.type === 'prereq' || l.type === 'extend' || l.type === 'unresolved_link');
     if (allowCurves && isRadialTree) {
      // 标准 d3.linkRadial 极坐标三次贝塞尔树枝：沿父节点径向舒展而出、沿圆弧平滑转向、再沿子节点径向垂直汇入，彻底告别僵硬直线辐条
      const dx1 = (x1 - originSx) / ellX;
      const dy1 = (y1 - originSy) / ellY;
      const dx2 = (x2 - originSx) / ellX;
      const dy2 = (y2 - originSy) / ellY;
      const r1 = Math.hypot(dx1, dy1);
      const r2 = Math.hypot(dx2, dy2);
      if (r1 > 4 && r2 > 4) {
       const rm = r1 + (r2 - r1) * 0.50;
       const c1x = originSx + (dx1 / r1) * rm * ellX;
       const c1y = originSy + (dy1 / r1) * rm * ellY;
       const c2x = originSx + (dx2 / r2) * rm * ellX;
       const c2y = originSy + (dy2 / r2) * rm * ellY;
       ctx.moveTo(x1, y1);
       ctx.bezierCurveTo(c1x, c1y, c2x, c2y, x2, y2);
       if (wantArrow) {
        const targetR = Math.max(5, toN.r * nScale * k) + 5;
        const ang = Math.atan2(y2 - c2y || y2 - y1, x2 - c2x || x2 - x1);
        arrowTarget.push([x2, y2, ang, targetR]);
       }
      } else {
       ctx.moveTo(x1, y1);
       ctx.lineTo(x2, y2);
      }
     } else if (allowCurves && Math.abs(y2 - y1) > 12) {
      const nearVertical = Math.abs(x2 - x1) < 14 && Math.abs(y2 - y1) > 22;
      const midY = (y1 + y2) * 0.5;
      const bowX = nearVertical ? (li % 2 === 0 ? 1 : -1) * Math.min(34, 16 + (li % 3) * 8) : 0;
      ctx.moveTo(x1, y1);
      ctx.bezierCurveTo(x1 + bowX, midY, x2 + bowX, midY, x2, y2);
      if (wantArrow) {
       const targetR = Math.max(5, toN.r * nScale * k) + 5;
       const ang = !nearVertical ? (y2 > y1 ? Math.PI * 0.5 : -Math.PI * 0.5) : Math.atan2(y2 - midY || y2 - y1, x2 - (x2 + bowX) || x2 - x1);
       arrowTarget.push([x2, y2, ang, targetR]);
      }
     } else if (isPureNotesDraw && this.layout === 'force' && !this._isInteracting) {
      // 纯笔记双链星图采用轻柔微弧曲线，让跨目录与双向 [[引用]] 流向清晰分缕、告别生硬直线乱网
      const dx = x2 - x1;
      const dy = y2 - y1;
      const cxm = (x1 + x2) * 0.5 - dy * 0.11;
      const cym = (y1 + y2) * 0.5 + dx * 0.11;
      ctx.moveTo(x1, y1);
      ctx.quadraticCurveTo(cxm, cym, x2, y2);
      if (wantArrow) {
       const targetR = Math.max(5, toN.r * nScale * k) + 5;
       const ang = Math.atan2(y2 - cym || dy, x2 - cxm || dx);
       arrowTarget.push([x2, y2, ang, targetR]);
      }
     } else {
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      if (wantArrow) {
       const targetR = Math.max(5, toN.r * nScale * k) + 5;
       const ang = Math.atan2(y2 - y1, x2 - x1);
       arrowTarget.push([x2, y2, ang, targetR]);
      }
     }
    }
    ctx.stroke();
    ctx.restore();
   };

   // 语义缩放边透明度（大图宏观鸟瞰时压低非骨架连线噪度，主干清晰、远景轻透）
   const macroEdgeFade = totalNodes > 150 ? Math.max(0.32, Math.min(1.0, (k - 0.08) / 0.38)) : 1.0;
   const spineFade = Math.max(0.68, macroEdgeFade);
   const baseBgAlpha = (hasFocus ? 0.06 : ultraDenseGraph ? 0.13 : denseGraph ? (w <= 560 ? 0.17 : 0.21) : 0.44) * macroEdgeFade;
   if (isRadialTree && (bgHierarchy.length || (isPureNotesDraw && (bgNote.length || bgNormal.length)))) {
    // 脉络树按学科矿物色分批渲染主干与支脉，一眼辨识每门学科/笔记目录的有机分枝领地
    const subjBuckets = new Map();
    const radialLists = isPureNotesDraw ? [...bgHierarchy, ...bgNote, ...bgNormal] : bgHierarchy;
    for (let i = 0; i < radialLists.length; i++) {
     const li = radialLists[i];
     const l = this.links[li];
     const fromN = l.type === 'part' ? l.b : l.a;
     const sCol = subjColor(fromN?.subject || l.a?.subject || '通用');
     const isPrimaryBough = fromN?.kind === 'subject_hub' || Boolean(fromN?._isNotesFolderRoot);
     const bKey = `${sCol}|${isPrimaryBough ? '1' : '0'}`;
     if (!subjBuckets.has(bKey)) subjBuckets.set(bKey, { col: sCol, primary: isPrimaryBough, list: [] });
     subjBuckets.get(bKey).list.push(li);
    }
    subjBuckets.forEach(({ col, primary, list }) => {
     traceBatch(
      list,
      col,
      primary ? 1.45 : 1.05,
      hasFocus ? 0.09 : primary ? 0.46 : 0.31,
      null,
      arrowBuckets.normal,
      false
     );
    });
   } else {
    traceBatch(bgHierarchy, C.ink3, denseGraph ? 0.9 : 1.1, (hasFocus ? 0.08 : denseGraph ? 0.25 : 0.42) * spineFade, null, arrowBuckets.normal, false);
   }
   // 「概念×笔记融合」中清晰描出概念 ↔ 笔记双向挂接桥接边
   traceBatch(
    bgTagBridge,
    C.accent,
    denseGraph ? 0.98 : 1.2,
    hasFocus ? 0.09 : (denseGraph ? 0.34 : 0.58) * Math.max(0.68, macroEdgeFade),
    denseGraph ? [3.5, 2.5] : [4, 3],
    arrowBuckets.normal,
    false
   );
   if (!(isRadialTree && isPureNotesDraw)) {
    const splitNoteEdges = (list) => {
     const intra = [];
     const cross = [];
     for (let i = 0; i < list.length; i++) {
      const li = list[i];
      const l = this.links[li];
      if (l.a?.subject && l.b?.subject && l.a.subject === l.b.subject) intra.push(li);
      else cross.push(li);
     }
     return [intra, cross];
    };
    if (isPureNotesDraw && bgNote.length) {
     const [intraNote, crossNote] = splitNoteEdges(bgNote);
     const bySubjIntra = new Map();
     for (let i = 0; i < intraNote.length; i++) {
      const li = intraNote[i];
      const sc = subjColor(this.links[li].a?.subject || '通用');
      if (!bySubjIntra.has(sc)) bySubjIntra.set(sc, []);
      bySubjIntra.get(sc).push(li);
     }
     bySubjIntra.forEach((list, sc) => {
      traceBatch(list, sc, 1.12, hasFocus ? 0.08 : 0.36, null, arrowBuckets.normal, false);
     });
     // 跨目录远距引用在宏观静息态压低为极轻柔丝线（0.055），悬停任一笔记时高亮绽放，彻底根除跨中心蜘蛛网
     traceBatch(crossNote, C.ink3, 0.82, hasFocus ? 0.04 : totalNodes > 80 ? 0.055 : 0.14, null, arrowBuckets.normal, false);
     traceBatch(bgNormal, C.ink3, 0.88, hasFocus ? 0.06 : 0.20, null, arrowBuckets.normal, false);
    } else {
     traceBatch(bgNormal, C.ink3, denseGraph ? 0.85 : 1.1, baseBgAlpha, null, arrowBuckets.normal, false);
     if (bgNote.length && totalNodes > 80) {
      const [intraNote, crossNote] = splitNoteEdges(bgNote);
      traceBatch(intraNote, C.accent, 0.92, (hasFocus ? 0.09 : 0.28) * macroEdgeFade, null, arrowBuckets.normal, false);
      traceBatch(crossNote, C.ink3, 0.78, hasFocus ? 0.04 : 0.045, null, arrowBuckets.normal, false);
     } else {
      traceBatch(bgNote, C.accent, denseGraph ? 0.88 : 1.2, (hasFocus ? 0.09 : ultraDenseGraph ? 0.20 : denseGraph ? 0.28 : 0.62) * macroEdgeFade, null, arrowBuckets.normal, false);
     }
    }
   }
   traceBatch(bgCross, C.idea, isRadialTree ? 1.05 : denseGraph ? 0.82 : 1.05, isRadialTree ? (hasFocus ? 0.09 : 0.34) : (hasFocus ? 0.06 : denseGraph ? 0.14 : 0.36) * macroEdgeFade, isRadialTree ? [3, 3] : denseGraph ? null : [2.5, 4], arrowBuckets.normal, false);
   traceBatch(bgAi, C.ink3, denseGraph ? 0.78 : 0.98, (hasFocus ? 0.05 : denseGraph ? 0.12 : 0.30) * macroEdgeFade * Math.max(0.35, ghostMacroAlpha), denseGraph ? null : [3.5, 3.5], arrowBuckets.normal, false);
   traceBatch(fgEdges, C.accent, 2.0, 0.92, null, arrowBuckets.focus, true);

   const drawArrowBatch = (arr, color, alpha, lw) => {
    if (!arr.length) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = lw;
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    for (let i = 0; i < arr.length; i++) {
     const [x2, y2, ang, rr] = arr[i];
     const ax = x2 - Math.cos(ang) * rr;
     const ay = y2 - Math.sin(ang) * rr;
     ctx.moveTo(ax - Math.cos(ang - 0.45) * 5.5, ay - Math.sin(ang - 0.45) * 5.5);
     ctx.lineTo(ax, ay);
     ctx.lineTo(ax - Math.cos(ang + 0.45) * 5.5, ay - Math.sin(ang + 0.45) * 5.5);
    }
    ctx.stroke();
    ctx.restore();
   };
   drawArrowBatch(arrowBuckets.normal, C.ink3, hasFocus ? 0.1 : denseGraph ? 0.24 : 0.48, 1.0);
   drawArrowBatch(arrowBuckets.focus, C.accent, 0.92, 1.7);

   // 3. 四级优先级知识节点渲染（视口裁剪 + 分桶免全量 sort + 减少状态切换）
   const nowPerf = performance.now();
   let entranceActive = false;
   let scaleSettling = false;
   for (let i = 0; i < this.nodes.length; i++) {
    this.nodes[i]._labelHitRect = null;
   }
   const tiers = [[], [], [], []];
   for (let i = 0; i < this.nodes.length; i++) {
    const n = this.nodes[i];
    if (!lastVis.has(n.id)) continue;
    if (isHiddenLowRefGhost(n)) continue;
    const x = (n.x - camX) * k + halfW;
    const y = (n.y - camY) * k + halfH;
    if (x < -42 || x > w + 42 || y < -42 || y > h + 42) continue;
    n._sxDraw = x;
    n._syDraw = y;
    const tier = focusNode?.id === n.id ? 3 : focus1Hop.has(n.id) || (pathSet && pathSet.has(n.id)) ? 2 : focus2Hop.has(n.id) ? 1 : 0;
    tiers[tier].push(n);
   }

   for (let tIdx = 0; tIdx < 4; tIdx++) {
    const list = tiers[tIdx];
    for (let i = 0; i < list.length; i++) {
     const n = list[i];
     const x = n._sxDraw;
     const y = n._syDraw;
     const isFocus = tIdx === 3;
     const is1Hop = tIdx === 2;
     const is2Hop = tIdx === 1;
     const targetScale = isFocus ? 1.18 : is1Hop ? 1.06 : 1.0;
     const prevScale = n._visScale || 1;
     const nextScale = prevScale + (targetScale - prevScale) * 0.22;
     if (Math.abs(targetScale - nextScale) > 0.004) {
      n._visScale = nextScale;
      scaleSettling = true;
     } else {
      n._visScale = targetScale;
     }

     let enterAlpha = 1;
     let enterScale = 1;
     if (this._entranceStart) {
      const el = nowPerf - this._entranceStart - (n._enterDelay || 0);
      if (el < 0) {
       enterAlpha = 0;
       enterScale = 0.9;
       entranceActive = true;
      } else if (el < 260) {
       const ep = 1 - Math.pow(1 - el / 260, 3);
       enterAlpha = ep;
       enterScale = 0.9 + 0.1 * ep;
       entranceActive = true;
      }
     }
     if (enterAlpha <= 0.01) continue;

     const isFoldedHub =
      effectiveCollapsed &&
      n._isSubjectHub &&
      !this.expandedSubjects.has(n.subject || '未分类') &&
      (n._subjectTotal || 0) > 1;
     const isExpandedHub =
      effectiveCollapsed &&
      n._isSubjectHub &&
      this.expandedSubjects.has(n.subject || '未分类') &&
      (n._subjectTotal || 0) > 1;
     const isExplicitSubjHub = n.kind === 'subject_hub';
     const isBranchNode = n.nodeRole === 'branch';
     const isUnresolvedNode = n.kind === 'unresolved';
     const isNoteLeaf = n.kind === 'note_leaf';
     const isNoteNode = isNoteLeaf || Boolean(n.kind === 'note');
     const baseR = isFoldedHub
      ? foldedHubScreenR(n._subjectTotal) * nScale
      : isExplicitSubjHub
      ? Math.max(12.5, Math.min(26, (n.r * 0.88 + 2.4) * k)) * nScale
      : isNoteLeaf
      ? Math.max(
         isPureNotesDraw ? (k < 0.26 ? 4.4 : 5.6) : k < 0.22 ? 3.8 : k < 0.36 ? 4.5 : 5.4,
         Math.min(isPureNotesDraw ? 14.2 : 11.5, (n.r * (isPureNotesDraw ? 0.78 : 0.74) + 1.2) * k)
        ) * nScale
      : isUnresolvedNode
      ? Math.max(k < 0.22 ? 2.1 : k < 0.35 ? 3.2 : 4.6, Math.min(9.8, (n.r * 0.68 + 0.8) * k)) * nScale
      : Math.max(k < 0.22 ? 3.4 : k < 0.35 ? 4.8 : 6.2, Math.min(15.0, (n.r * 0.76 + 1.4) * k)) * nScale;
     const r = baseR * n._visScale * enterScale;
     const col = resolveNodeColor(n);
     const lowRefFade =
      hideTreeMacroTwigs && !isFocus && !is1Hop && isUnresolvedNode && (n.ref_count || 1) <= 1
       ? treeTwigAlpha
       : hideLowRefGhostsAtMacro && isUnresolvedNode && (n.ref_count || 1) <= 1 && (n._degree || 0) <= 1 && !isFocus && !is1Hop
       ? ghostMacroAlpha
       : 1;
     const nodeAlpha =
      (isFocus || is1Hop ? 1.0 : hasFocus ? (is2Hop ? 0.56 : 0.22) : isUnresolvedNode ? 0.72 : 1.0) * enterAlpha * lowRefFade;
     if (nodeAlpha <= 0.015) continue;

     ctx.globalAlpha = nodeAlpha;

     if (isFocus) {
      const [ar, ag, ab] = C.accentRgb;
      ctx.beginPath();
      ctx.arc(x, y, r + 5.5, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${ar}, ${ag}, ${ab}, 0.13)`;
      ctx.fill();
     }

     // 宏观星图几何形状保真 LOD（r < 5.6px 且非枢纽/非聚焦时）：概念为星点、分支为菱形、笔记始终保持圆角文稿方卡（绝不退化为圆点！）
     if (!isExplicitSubjHub && !isFoldedHub && !isExpandedHub && !isFocus && !is1Hop && r < 5.6 && totalNodes > 75 && !n._isNotesFolderRoot) {
      if (isNoteNode) {
       const wCard = Math.max(6.6, r * 1.74);
       const hCard = Math.max(7.4, r * 1.96);
       const radC = Math.max(1.8, wCard * 0.26);
       ctx.beginPath();
       if (ctx.roundRect) ctx.roundRect(x - wCard / 2, y - hCard / 2, wCard, hCard, radC);
       else ctx.rect(x - wCard / 2, y - hCard / 2, wCard, hCard);
       ctx.fillStyle = C.elev;
       ctx.globalAlpha = nodeAlpha * 0.96;
       ctx.fill();
       ctx.lineWidth = 1.45;
       ctx.strokeStyle = col;
       ctx.stroke();
       ctx.strokeStyle = col;
       ctx.globalAlpha = nodeAlpha * 0.65;
       ctx.lineWidth = 0.95;
       ctx.beginPath();
       ctx.moveTo(x - wCard * 0.26, y - hCard * 0.12);
       ctx.lineTo(x + wCard * 0.26, y - hCard * 0.12);
       ctx.moveTo(x - wCard * 0.26, y + hCard * 0.16);
       ctx.lineTo(x + wCard * 0.14, y + hCard * 0.16);
       ctx.stroke();
       continue;
      }
      if (n.status === 'mastered') {
       ctx.globalAlpha = nodeAlpha * 0.16;
       ctx.beginPath();
       ctx.arc(x, y, r * 1.65, 0, Math.PI * 2);
       ctx.fillStyle = col;
       ctx.fill();
      }
      ctx.beginPath();
      if (isBranchNode) {
       const d = r * 1.22;
       ctx.moveTo(x, y - d);
       ctx.lineTo(x + d, y);
       ctx.lineTo(x, y + d);
       ctx.lineTo(x - d, y);
       ctx.closePath();
      } else {
       ctx.arc(x, y, Math.max(1.9, r * (isUnresolvedNode ? 0.76 : 0.88)), 0, Math.PI * 2);
      }
      ctx.fillStyle = isUnresolvedNode || n.status === 'new' ? C.ink3 : col;
      ctx.globalAlpha =
       nodeAlpha * (isUnresolvedNode ? 0.36 : n.status === 'new' ? 0.44 : 0.88);
      ctx.fill();
      continue;
     }

     // L1 显式学科总节点（双环大圆 + 学科整体掌握度弧 + 分支/笔记计数 + 折叠虚线提示）
     if (isExplicitSubjHub) {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = C.elev;
      ctx.fill();
      ctx.lineWidth = isFocus ? 2.4 : 1.85;
      ctx.strokeStyle = isFocus ? C.accent : col;
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(x, y, Math.max(3, r - 3.6), 0, Math.PI * 2);
      ctx.lineWidth = 1.0;
      ctx.globalAlpha = nodeAlpha * 0.36;
      ctx.strokeStyle = isFocus ? C.accent : col;
      ctx.stroke();
      ctx.globalAlpha = nodeAlpha;

      const progFrac = Math.min(1, Number(n.mastery || 0));
      if (progFrac > 0.01) {
       ctx.beginPath();
       ctx.arc(x, y, r + 3.4, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * progFrac);
       ctx.strokeStyle = (n._subjectMastered || 0) > 0 && progFrac >= 0.8 ? C.ok : col;
       ctx.lineWidth = 2.2;
       ctx.stroke();
      }
      if (n._isCollapsedHub) {
       ctx.setLineDash([3, 3]);
       ctx.beginPath();
       ctx.arc(x, y, r + 6.4, 0, Math.PI * 2);
       ctx.strokeStyle = C.accent;
       ctx.lineWidth = 1.3;
       ctx.stroke();
       ctx.setLineDash([]);
      }
      const badgeNum = n._isCollapsedHub ? `+${n._subjectTotal || n._subjectNoteCount || 0}` : String(n._subjectNoteCount || n._subjectTotal || 0);
      ctx.fillStyle = C.ink;
      ctx.font = `600 ${r >= 17 ? 11.5 : 10}px JetBrains Mono, Inter, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(badgeNum, x, y + 0.5);
      continue;
     }

     if (isFoldedHub) {
      const sCol = subjColor(n.subject);
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = C.elev;
      ctx.fill();
      ctx.lineWidth = isFocus ? 2.4 : 1.75;
      ctx.strokeStyle = isFocus ? C.accent : sCol;
      ctx.stroke();

      const progFrac = Math.min(1, ((n._subjectMastered || 0) + (n._subjectLearning || 0) * 0.45) / Math.max(1, n._subjectTotal || 1));
      if (progFrac > 0.01) {
       ctx.beginPath();
       ctx.arc(x, y, r + 3.2, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * progFrac);
       ctx.strokeStyle = (n._subjectMastered || 0) > 0 ? C.ok : C.accent;
       ctx.lineWidth = 2.1;
       ctx.stroke();
      }

      ctx.fillStyle = C.ink;
      ctx.font = `600 ${r >= 17 ? 12.5 : 11}px JetBrains Mono, Inter, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(n._subjectTotal || 0), x, y + 0.5);
      continue;
     }

     if (isExpandedHub) {
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = C.accent;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.arc(x, y, r + 5.2, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
     }

     // L2 中间分支 Tag 节点（精致几何菱形 + 轻 # 符号）
     if (isBranchNode) {
      const d = r * 1.18;
      ctx.beginPath();
      ctx.moveTo(x, y - d);
      ctx.lineTo(x + d, y);
      ctx.lineTo(x, y + d);
      ctx.lineTo(x - d, y);
      ctx.closePath();
      ctx.fillStyle = C.elev;
      ctx.fill();
      ctx.lineWidth = isFocus ? 2.2 : 1.65;
      ctx.strokeStyle = isFocus ? C.accent : col;
      ctx.stroke();
      if (r >= 6.5) {
       ctx.fillStyle = isFocus ? C.accent : col;
       ctx.font = `600 ${Math.max(8.5, Math.min(11, r * 0.92))}px JetBrains Mono, Inter, sans-serif`;
       ctx.textAlign = 'center';
       ctx.textBaseline = 'middle';
       ctx.fillText('#', x, y + 0.5);
      }
      continue;
     }

     // L3 未创建双链虚线占位节点（虚线小圆 + 悬停/选中显示 + 号）
     if (isUnresolvedNode) {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = C.bg;
      ctx.fill();
      ctx.setLineDash([2.5, 2.5]);
      ctx.lineWidth = isFocus ? 2.0 : 1.35;
      ctx.strokeStyle = isFocus ? C.accent : C.ink3;
      ctx.stroke();
      ctx.setLineDash([]);
      if (r >= 5.5) {
       ctx.strokeStyle = isFocus ? C.accent : C.ink3;
       ctx.lineWidth = 1.2;
       const pl = Math.max(2.2, r * 0.38);
       ctx.beginPath();
       ctx.moveTo(x - pl, y);
       ctx.lineTo(x + pl, y);
       ctx.moveTo(x, y - pl);
       ctx.lineTo(x, y + pl);
       ctx.stroke();
      }
      continue;
     }

     if (n.kind !== 'idea' && !isNoteLeaf && (n.mastery || 0) > 0) {
      ctx.beginPath();
      ctx.arc(x, y, r + 3.1, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(1, n.mastery));
      ctx.strokeStyle = col;
      ctx.lineWidth = isFocus ? 2.0 : 1.65;
      ctx.stroke();
     }

     ctx.beginPath();
     if (isNoteNode) {
      const folderBoost = n._isNotesFolderRoot && isRadialTree ? 1.24 : 1.0;
      const wCard = Math.max(8.2, r * 1.76 * folderBoost);
      const hCard = Math.max(9.2, r * 1.98 * folderBoost);
      const radCorner = Math.max(2.6, wCard * 0.24);
      if (ctx.roundRect) ctx.roundRect(x - wCard / 2, y - hCard / 2, wCard, hCard, radCorner);
      else ctx.rect(x - wCard / 2, y - hCard / 2, wCard, hCard);
     } else {
      ctx.arc(x, y, r, 0, Math.PI * 2);
     }
     ctx.fillStyle = C.elev;
     ctx.fill();
     const useDash = n.status === 'new' && !isFocus && !isNoteNode && !this._isInteracting;
     if (useDash) ctx.setLineDash([2.5, 2.5]);
     ctx.lineWidth = isFocus ? 2.35 : n._isNotesFolderRoot && isRadialTree ? 2.05 : is1Hop || isNoteNode ? 1.75 : 1.45;
     ctx.strokeStyle = isFocus ? C.accent : col;
     ctx.stroke();
     if (useDash) ctx.setLineDash([]);

     // L3 笔记文稿卡片：顶部学科色眉条 + 两条精致横线（高被引核心笔记加绘掌握小圆点），与圆型学习概念一眼区分
     if (isNoteLeaf) {
      const folderBoost = n._isNotesFolderRoot && isRadialTree ? 1.24 : 1.0;
      const wCard = Math.max(8.2, r * 1.76 * folderBoost);
      const hCard = Math.max(9.2, r * 1.98 * folderBoost);
      const barCol = subjColor(n.subject);
      ctx.fillStyle = isFocus ? C.accent : barCol;
      ctx.globalAlpha = nodeAlpha * 0.30;
      ctx.fillRect(x - wCard * 0.34, y - hCard * 0.34, wCard * 0.68, Math.max(1.7, hCard * 0.14));
      ctx.strokeStyle = isFocus ? C.accent : col;
      ctx.globalAlpha = nodeAlpha * 0.68;
      ctx.lineWidth = 1.12;
      ctx.beginPath();
      ctx.moveTo(x - wCard * 0.30, y + hCard * 0.02);
      ctx.lineTo(x + wCard * 0.30, y + hCard * 0.02);
      ctx.moveTo(x - wCard * 0.30, y + hCard * 0.24);
      ctx.lineTo(x + wCard * 0.14, y + hCard * 0.24);
      ctx.stroke();
      if (isPureNotesDraw && (n.status === 'mastered' || Number(n.mastery || 0) >= 0.8)) {
       ctx.globalAlpha = nodeAlpha;
       ctx.fillStyle = C.ok;
       ctx.beginPath();
       ctx.arc(x + wCard * 0.42, y - hCard * 0.42, Math.max(2.1, r * 0.26), 0, Math.PI * 2);
       ctx.fill();
      }
      ctx.globalAlpha = nodeAlpha;
      continue;
     }

     if (n.kind === 'idea' || n.status === 'learning') {
      ctx.globalAlpha = nodeAlpha * 0.24;
      ctx.beginPath();
      ctx.arc(x, y, r + 2.8, 0, Math.PI * 2);
      ctx.strokeStyle = isFocus ? C.accent : col;
      ctx.lineWidth = 1.1;
      ctx.stroke();
      ctx.globalAlpha = nodeAlpha;
      ctx.beginPath();
      ctx.arc(x, y, r * 0.42, 0, Math.PI * 2);
      ctx.fillStyle = isFocus ? C.accent : col;
      ctx.fill();
     } else if (n.status === 'review') {
      ctx.beginPath();
      ctx.arc(x, y, r * 0.56, 0, Math.PI * 2);
      ctx.lineWidth = 1.25;
      ctx.strokeStyle = col;
      ctx.stroke();
     } else if (n.status === 'mastered') {
      ctx.globalAlpha = nodeAlpha * 0.16;
      ctx.beginPath();
      ctx.arc(x, y, r + 4.8, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();
      ctx.globalAlpha = nodeAlpha * 0.28;
      ctx.beginPath();
      ctx.arc(x, y, r * 0.72, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();
      ctx.globalAlpha = nodeAlpha;
      if (r >= 6.6) {
       ctx.strokeStyle = col;
       ctx.lineWidth = Math.max(1.35, r * 0.17);
       ctx.lineCap = 'round';
       ctx.lineJoin = 'round';
       ctx.beginPath();
       ctx.moveTo(x - r * 0.32, y + r * 0.02);
       ctx.lineTo(x - r * 0.06, y + r * 0.28);
       ctx.lineTo(x + r * 0.36, y - r * 0.22);
       ctx.stroke();
      }
     }
    }
   }
   ctx.globalAlpha = 1;
   if (!entranceActive) this._entranceStart = 0;

   // 3.5 动效层（掌握连线描边、选中主干高亮、达成轻环）
   if (this._edgeDrawAnims.length) {
    this._edgeDrawAnims = this._edgeDrawAnims.filter((a) => nowPerf < a.startMs + a.durationMs + 260);
    for (const a of this._edgeDrawAnims) {
     if (nowPerf < a.startMs) continue;
     const l = a.link;
     if (!l || !lastVis.has(l.src) || !lastVis.has(l.dst)) continue;
     const raw = Math.min(1, (nowPerf - a.startMs) / a.durationMs);
     const p = raw < 0.5 ? 2 * raw * raw : 1 - Math.pow(-2 * raw + 2, 2) / 2;
     const fromA = l.src === a.fromNodeId;
     const sx = ((fromA ? l.a.x : l.b.x) - camX) * k + halfW;
     const sy = ((fromA ? l.a.y : l.b.y) - camY) * k + halfH;
     const ex = ((fromA ? l.b.x : l.a.x) - camX) * k + halfW;
     const ey = ((fromA ? l.b.y : l.a.y) - camY) * k + halfH;
     const fadeOut = nowPerf > a.startMs + a.durationMs ? Math.max(0, 1 - (nowPerf - a.startMs - a.durationMs) / 260) : 1;
     ctx.save();
     ctx.strokeStyle = a.colorKind === 'accent' ? C.accent : C.ok;
     ctx.lineWidth = 2.0;
     ctx.globalAlpha = 0.9 * fadeOut;
     ctx.beginPath();
     ctx.moveTo(sx, sy);
     ctx.lineTo(sx + (ex - sx) * p, sy + (ey - sy) * p);
     ctx.stroke();
     ctx.restore();
    }
   }

   let branchAnimActive = false;
   if (this._branchAnim && this.selected && this._branchAnim.nodeId === this.selected.id && this._branchAnim.edgeIds.size) {
    const bp = Math.min(1, (nowPerf - this._branchAnim.startMs) / this._branchAnim.durationMs);
    if (bp < 1) branchAnimActive = true;
    const ease = 1 - Math.pow(1 - bp, 3);
    ctx.save();
    ctx.strokeStyle = C.accent;
    ctx.lineWidth = 2.1;
    ctx.globalAlpha = 0.94;
    ctx.beginPath();
    for (let li = 0; li < this.links.length; li++) {
     const l = this.links[li];
     const ek = l.id || `${l.src}->${l.dst}`;
     if (!this._branchAnim.edgeIds.has(ek) || !lastVis.has(l.src) || !lastVis.has(l.dst)) continue;
     const x1 = (l.a.x - camX) * k + halfW;
     const y1 = (l.a.y - camY) * k + halfH;
     const x2 = (l.b.x - camX) * k + halfW;
     const y2 = (l.b.y - camY) * k + halfH;
     ctx.moveTo(x1, y1);
     ctx.lineTo(x1 + (x2 - x1) * ease, y1 + (y2 - y1) * ease);
    }
    ctx.stroke();
    ctx.restore();
   }

   if (this._celebrations.length) {
    this._celebrations = this._celebrations.filter((cb) => nowPerf - cb.startMs < cb.durationMs);
    for (const cb of this._celebrations) {
     if (!cb.node || !lastVis.has(cb.node.id)) continue;
     const p = Math.max(0, Math.min(1, (nowPerf - cb.startMs) / cb.durationMs));
     const easeOut = 1 - Math.pow(1 - p, 2.4);
     const cx = (cb.node.x - camX) * k + halfW;
     const cy = (cb.node.y - camY) * k + halfH;
     const baseR = Math.max(7, Math.min(14, (cb.node.r * 0.72 + 1.2) * k));
     const ringCol = cb.colorKind === 'accent' ? C.accent : C.ok;
     ctx.save();
     ctx.strokeStyle = ringCol;
     ctx.globalAlpha = (1 - p) * 0.82;
     ctx.lineWidth = 1.9;
     ctx.beginPath();
     ctx.arc(cx, cy, baseR + easeOut * 22, 0, Math.PI * 2);
     ctx.stroke();
     if (p < 0.78) {
      const p2 = p / 0.78;
      ctx.globalAlpha = (1 - p2) * 0.48;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(cx, cy, baseR + 4 + (1 - Math.pow(1 - p2, 2)) * 12, 0, Math.PI * 2);
      ctx.stroke();
     }
     ctx.restore();
    }
   }

   // 4. 全缩放层级语义地标文字图集（消除 k<0.16 全盲黑洞：宏观始终标注学科与核心分支地标，随放大渐进揭示概念与笔记）
   {
    const scoredVis = [];
    for (let tIdx = 3; tIdx >= 0; tIdx--) {
     const list = tiers[tIdx];
     for (let i = 0; i < list.length; i++) {
      const n = list[i];
      const x = n._sxDraw;
      const y = n._syDraw;
      if (x < -12 || x > w + 12 || y < hudSafeTop - 10 || y > h - legendSafeBot + 14) continue;
      let sc;
      if (tIdx === 3) sc = 2000;
      else if (n.kind === 'subject_hub' || (isRadialTree && isPureNotesDraw && n._isNotesFolderRoot)) {
       sc = 1450 + (n._subjectTotal || n._degree || 1) * 12;
      } else if (effectiveCollapsed && n._isSubjectHub && !this.expandedSubjects.has(n.subject || '未分类') && (n._subjectTotal || 0) > 1) {
       sc = 1100 + (n._subjectTotal || 1) * 14 + (n._subjectLearning || 0) * 30;
      } else if (tIdx === 2) {
       sc = 900 + (n._degree || 0) * 10;
      } else if (n.nodeRole === 'branch') {
       sc = 560 + (n._degree || 0) * 14;
      } else if (tIdx === 1) {
       sc = 260 + (n._degree || 0) * 8;
      } else {
       const noteBonus = n.kind === 'note_leaf'
        ? isPureNotesDraw
          ? 165 + (n._inNoteDeg || 0) * 36
          : 128 + (n._inNoteDeg || 0) * 18
        : n.source_kind === 'note' || n.note_path
        ? 160
        : 0;
       const stBonus = n.kind === 'unresolved' ? 40 : n.kind === 'idea' ? 110 : n.status === 'learning' ? 120 : n.status === 'review' ? 85 : n.status === 'mastered' ? 75 : 0;
       sc = noteBonus + stBonus + (n._degree || 0) * 16 + (n.importance || 0) * 35;
      }
      scoredVis.push({ n, sc, tIdx });
     }
    }
    scoredVis.sort((a, b) => b.sc - a.sc);

    // 空间网格碰撞表（宏观视距适当放宽地标避让间距，保证星图清爽易读）
    const gridMap = new Map();
    const cellW = k < 0.25 && totalNodes > 100 ? 112 : 96;
    const cellH = k < 0.25 && totalNodes > 100 ? 44 : 40;
    const hasCollision = (rect) => {
     const x0 = Math.floor(rect[0] / cellW);
     const x1 = Math.floor(rect[2] / cellW);
     const y0 = Math.floor(rect[1] / cellH);
     const y1 = Math.floor(rect[3] / cellH);
     for (let gx = x0; gx <= x1; gx++) {
      for (let gy = y0; gy <= y1; gy++) {
       const arr = gridMap.get(gx * 10007 + gy);
       if (!arr) continue;
       for (let i = 0; i < arr.length; i++) {
        const p = arr[i];
        if (!(rect[2] < p[0] || rect[0] > p[2] || rect[3] < p[1] || rect[1] > p[3])) return true;
       }
      }
     }
     return false;
    };
    const insertRect = (rect) => {
     const x0 = Math.floor(rect[0] / cellW);
     const x1 = Math.floor(rect[2] / cellW);
     const y0 = Math.floor(rect[1] / cellH);
     const y1 = Math.floor(rect[3] / cellH);
     for (let gx = x0; gx <= x1; gx++) {
      for (let gy = y0; gy <= y1; gy++) {
       const key = gx * 10007 + gy;
       let arr = gridMap.get(key);
       if (!arr) {
        arr = [];
        gridMap.set(key, arr);
       }
       arr.push(rect);
      }
     }
    };

    for (let i = 0; i < subjTitleRects.length; i++) {
     insertRect(subjTitleRects[i]);
    }

    const circleGrid = new Map();
    const insertCircleItem = (item) => {
     const rc = item.rect;
     const x0 = Math.floor(rc[0] / cellW);
     const x1 = Math.floor(rc[2] / cellW);
     const y0 = Math.floor(rc[1] / cellH);
     const y1 = Math.floor(rc[3] / cellH);
     for (let gx = x0; gx <= x1; gx++) {
      for (let gy = y0; gy <= y1; gy++) {
       const key = gx * 10007 + gy;
       let arr = circleGrid.get(key);
       if (!arr) {
        arr = [];
        circleGrid.set(key, arr);
       }
       arr.push(item);
      }
     }
    };
    for (let i = 0; i < scoredVis.length; i++) {
     const hn = scoredVis[i].n;
     const isMainHub = hn.kind === 'subject_hub' || hn._isSubjectHub;
     const isBranch = hn.nodeRole === 'branch';
     let hr = 0;
     if (hn.kind === 'subject_hub') {
      hr = Math.max(12.5, Math.min(26, (hn.r * 0.88 + 2.4) * k)) * nScale * (hn._visScale || 1) + 3;
     } else if (isMainHub && effectiveCollapsed) {
      hr = foldedHubScreenR(hn._subjectTotal) * nScale * (hn._visScale || 1) + 3;
     } else if (isBranch) {
      hr = Math.max(k < 0.28 ? 4.5 : 8, Math.min(16, (hn.r * 0.8 + 1.8) * k)) * nScale * (hn._visScale || 1) + 2;
     } else {
      hr = Math.max(k < 0.28 ? 3.0 : 5.5, Math.min(12, (hn.r * 0.72 + 1.2) * k)) * nScale * (hn._visScale || 1) + 1.5;
     }
     insertCircleItem({
      id: hn.id,
      isMajor: isMainHub,
      rect: [hn._sxDraw - hr, hn._syDraw - hr, hn._sxDraw + hr, hn._syDraw + hr],
     });
    }

    const seenLabels = new Set();
    const isNarrowCv = w <= 560;
    // 纯笔记关联图：在全部笔记方卡上方外冠缘避让绘制各学科/目录胶囊名牌，100% 杜绝方卡压字与移动端重叠
    if (deferredPureNoteBanners.length) {
     const hitsAnyNoteCard = (rc) => {
      const x0 = Math.floor(rc[0] / cellW);
      const x1 = Math.floor(rc[2] / cellW);
      const y0 = Math.floor(rc[1] / cellH);
      const y1 = Math.floor(rc[3] / cellH);
      for (let gx = x0; gx <= x1; gx++) {
       for (let gy = y0; gy <= y1; gy++) {
        const arr = circleGrid.get(gx * 10007 + gy);
        if (!arr) continue;
        for (let ci = 0; ci < arr.length; ci++) {
         const hc = arr[ci];
         if (!(rc[2] < hc.rect[0] || rc[0] > hc.rect[2] || rc[3] < hc.rect[1] || rc[1] > hc.rect[3])) return true;
        }
       }
      }
      return false;
     };
     for (let bi = 0; bi < deferredPureNoteBanners.length; bi++) {
      const b = deferredPureNoteBanners[bi];
      const rawSubj = cleanGraphSubject(b.subj);
      const shortSubj =
       isNarrowCv && rawSubj.length > 7
        ? rawSubj.slice(0, 6) + '…'
        : b.denseSubjects && rawSubj.length > 10
        ? rawSubj.slice(0, 9) + '…'
        : rawSubj;
      const dispSubj = `${shortSubj} · ${b.count}`;
      const fSize = isNarrowCv ? 10.4 : b.denseSubjects ? 11.8 : 12.6;
      const fStr = `600 ${fSize}px Inter, sans-serif`;
      ctx.font = fStr;
      const tw = Math.ceil(ctx.measureText(dispSubj).width);
      const dotReserve = isNarrowCv ? 11 : 13;
      const pillW = tw + dotReserve + (isNarrowCv ? 12 : 16);
      const pillH = fSize + (isNarrowCv ? 7 : 9);
      const makeBannerCand = (cx, cy) => {
       const bx = Math.max(8, Math.min(w - pillW - 8, cx - pillW * 0.5));
       const by = Math.max(hudSafeTop + 2, Math.min(h - legendSafeBot - pillH - 2, cy - pillH * 0.5));
       return { bx, by, rect: [bx - 4, by - 3, bx + pillW + 4, by + pillH + 3] };
      };
      const preferBottom = b.sy > h * 0.54;
      const outerSideX = b.sx >= halfW ? b.maxSx + pillW * 0.5 + 10 : b.minSx - pillW * 0.5 - 10;
      const innerSideX = b.sx >= halfW ? b.minSx - pillW * 0.5 - 10 : b.maxSx + pillW * 0.5 + 10;
      const bannerCands = preferBottom
       ? [
          makeBannerCand(b.sx, b.maxSy + pillH * 0.5 + 11),
          makeBannerCand(outerSideX, b.maxSy - 6),
          makeBannerCand(b.sx, b.minSy - pillH * 0.5 - 11),
          makeBannerCand(outerSideX, b.sy),
          makeBannerCand(innerSideX, b.sy),
         ]
       : [
          makeBannerCand(b.sx, b.minSy - pillH * 0.5 - 11),
          makeBannerCand(outerSideX, b.minSy + 10),
          makeBannerCand(innerSideX, b.minSy + 10),
          makeBannerCand(outerSideX, b.sy),
          makeBannerCand(b.sx, b.maxSy + pillH * 0.5 + 11),
         ];
      let picked = null;
      for (const c of bannerCands) {
       if (!hasCollision(c.rect) && !hitsAnyNoteCard(c.rect)) {
        picked = c;
        break;
       }
      }
      if (!picked) {
       for (const c of bannerCands) {
        if (!hasCollision(c.rect)) {
         picked = c;
         break;
        }
       }
      }
      if (!picked) continue;
      insertRect(picked.rect);
      ctx.save();
      ctx.fillStyle = C.elev;
      ctx.globalAlpha = 0.95;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(picked.bx, picked.by, pillW, pillH, 999);
      else ctx.rect(picked.bx, picked.by, pillW, pillH);
      ctx.fill();
      ctx.strokeStyle = b.sCol;
      ctx.globalAlpha = 0.65;
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.globalAlpha = 1;
      const dotR = isNarrowCv ? 2.3 : 2.7;
      const dotCx = picked.bx + (isNarrowCv ? 8 : 9.5);
      ctx.fillStyle = b.sCol;
      ctx.beginPath();
      ctx.arc(dotCx, picked.by + pillH * 0.5, dotR, 0, Math.PI * 2);
      ctx.fill();
      ctx.font = fStr;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = C.ink;
      ctx.fillText(dispSubj, dotCx + dotR + (isNarrowCv ? 4.5 : 5.5), picked.by + pillH * 0.5 + 0.5);
      ctx.restore();
     }
    }
    const drawerOpen = Boolean(this.selected && this.root?.querySelector('#graphDrawer')?.classList.contains('is-open'));
    // 三层高度地标预算：宏观鸟瞰精选 26~44 枚地标杜绝文字糊墙，中景与近景渐进扩容至 180 枚
    const altitudeCap =
     totalNodes > 120
      ? isRadialTree
        ? k < 0.22
          ? (isNarrowCv ? 20 : 44)
          : k < 0.40
          ? (isNarrowCv ? 28 : 64)
          : 180
        : k < 0.16
        ? (isNarrowCv ? 16 : 26)
        : k < 0.28
        ? (isNarrowCv ? 22 : 42)
        : k < 0.46
        ? (isNarrowCv ? 34 : 74)
        : 180
      : 180;
    const maxLabels = this._isInteracting && totalNodes > 140 ? Math.min(42, altitudeCap) : altitudeCap;
    let drawnLabels = 0;

    const isSmallGraph = totalNodes <= 14;
    const fadeCutoff = Math.max(0.15, Number(this.textFade || 0.55));
    const minScoreAtZoom =
     totalNodes <= 60
      ? (k < fadeCutoff * 0.85 ? 160 : 0)
      : isRadialTree
      ? (k < 0.20 ? 340 : k < 0.38 ? 175 : 0)
      : k < 0.18
      ? 520
      : k < 0.30
      ? 310
      : k < 0.46
      ? 185
      : k < fadeCutoff * 0.9
      ? 145
      : 0;
    for (let idxL = 0; idxL < scoredVis.length; idxL++) {
     if (drawnLabels >= maxLabels) break;
     const { n, sc: score, tIdx } = scoredVis[idxL];
     const isLandmarkHub = isSmallGraph || tIdx >= 2 || n.kind === 'subject_hub';
     if (!isLandmarkHub && !effectiveCollapsed && score < minScoreAtZoom) continue;
     if (!isLandmarkHub && hasFocus && score < 240 && k < Math.max(0.65, fadeCutoff) && totalNodes > 16) continue;

     const x = n._sxDraw;
     const y = n._syDraw;
     const isFocus = tIdx === 3;
     const is1Hop = tIdx === 2;
     const is2Hop = tIdx === 1;
     const isNotesFolderRoot = Boolean(isRadialTree && isPureNotesDraw && n._isNotesFolderRoot);
     const isSubjFoldedHub =
      n.kind === 'subject_hub' ||
      isNotesFolderRoot ||
      (effectiveCollapsed && n._isSubjectHub && !this.expandedSubjects.has(n.subject || '未分类') && (n._subjectTotal || 0) > 1);
     const r =
      n.kind === 'subject_hub'
       ? Math.max(12.5, Math.min(26, (n.r * 0.88 + 2.4) * k)) * nScale * (n._visScale || 1)
       : isNotesFolderRoot
       ? Math.max(7.2, Math.min(15.5, (n.r * 0.88 + 1.8) * k)) * nScale * (n._visScale || 1)
       : isSubjFoldedHub
       ? foldedHubScreenR(n._subjectTotal) * nScale * (n._visScale || 1)
       : Math.max(5.5, Math.min(14.5, (n.r * 0.76 + 1.4) * k)) * nScale * (n._visScale || 1);
     const rawName = isNotesFolderRoot
      ? isFocus
        ? String(n.name || '').trim()
        : cleanGraphSubject(n.subject || '未分类')
      : isSubjFoldedHub
      ? cleanGraphSubject(n.subject || '未分类')
      : String(n.name || '').trim();
     const dedupKey = `${n.kind || ''}:${rawName.toLowerCase()}`;
     if (!isFocus && !isSubjFoldedHub && seenLabels.has(dedupKey)) continue;

     const isLargeHub = isSubjFoldedHub && (n._subjectTotal || 0) >= 18;
     const isHub = (n._degree || 0) >= 4 || n.kind === 'idea' || isSubjFoldedHub;
     const dprFontBoost = isNarrowCv ? (dpr >= 2 ? 1.06 : 1.02) : 1;
     const baseFontSize = isFocus
      ? isNarrowCv ? 11.4 : 13.5
      : isLargeHub
      ? isNarrowCv ? 10.6 : 13.5
      : is1Hop || isHub
      ? isNarrowCv ? 10.2 : 12.5
      : isNarrowCv ? 9.8 : 11.8;
     const fontSize = Math.round(baseFontSize * dprFontBoost * 10) / 10;
     const fontStr = `${isFocus || is1Hop || isHub ? '600' : '500'} ${fontSize}px Inter, sans-serif`;

     const { lines, maxLineW } = getLabelLayout(rawName, isNarrowCv, isSubjFoldedHub, fontStr, fontSize);
     const maxBoxCap = isNarrowCv && isSubjFoldedHub ? Math.min(114, w / 3 - 8) : w - 20;
     const boxW = Math.min(maxBoxCap, maxLineW + (isNarrowCv ? 8 : 14));
     const lineH = isNarrowCv ? 12.2 : 16.5;
     const boxH = lines.length * lineH + (isNarrowCv ? 3 : 5);
     const padY = isNarrowCv ? 3 : 6;
     const padX = isNarrowCv ? 5 : 8;
     const clampBox = (cx, cy) => {
      const rx = Math.max(8, Math.min(w - boxW - 8, cx));
      const ry = Math.max(hudSafeTop + 2, Math.min(h - legendSafeBot - boxH - 2, cy));
      return { bx: rx, by: ry, rect: [rx - 4, ry - 2, rx + boxW + 4, ry + boxH + 3] };
     };

     const hitsHubCircle = (rc, majorOnly = false) => {
      if (!circleGrid.size) return false;
      const x0 = Math.floor(rc[0] / cellW);
      const x1 = Math.floor(rc[2] / cellW);
      const y0 = Math.floor(rc[1] / cellH);
      const y1 = Math.floor(rc[3] / cellH);
      for (let gx = x0; gx <= x1; gx++) {
       for (let gy = y0; gy <= y1; gy++) {
        const arr = circleGrid.get(gx * 10007 + gy);
        if (!arr) continue;
        for (let ci = 0; ci < arr.length; ci++) {
         const hc = arr[ci];
         if (
          hc.id !== n.id &&
          (!majorOnly || hc.isMajor) &&
          !(rc[2] < hc.rect[0] || rc[0] > hc.rect[2] || rc[3] < hc.rect[1] || rc[1] > hc.rect[3])
         ) {
          return true;
         }
        }
       }
      }
      return false;
     };

     // 智能方位摆位：星盘脉络树中，学科枢纽顺着自身所属扇区径向外领口排布（内环中心星核留白通透、每枚名牌紧贴自身圆环绝不串位），外围叶脉顺着径向外侧扇出
     const posBelow = clampBox(x - boxW / 2, y + r + padY);
     const posAbove = clampBox(x - boxW / 2, y - r - boxH - padY);
     const posRight = clampBox(x + r + padX, y - boxH / 2);
     const posLeft = clampBox(x - r - boxW - padX, y - boxH / 2);
     let candidates;
     if (isRadialTree && isSubjFoldedHub) {
      const rdx = x - originSx;
      const rdy = y - originSy;
      const rLen = Math.hypot(rdx, rdy) || 1;
      const ux = rdx / rLen;
      const uy = rdy / rLen;
      const tx = -uy;
      const ty = ux;
      const anchorAt = (dirX, dirY, extraDist = 0) => {
       const nLen = Math.hypot(dirX, dirY) || 1;
       const nx = dirX / nLen;
       const ny = dirY / nLen;
       const radReach = r + (isNarrowCv ? 4 : 6) + extraDist + Math.abs(nx) * (boxW * 0.5) + Math.abs(ny) * (boxH * 0.5);
       return clampBox(x + nx * radReach - boxW * 0.5, y + ny * radReach - boxH * 0.5);
      };
      candidates = [
       anchorAt(ux, uy, 1),
       anchorAt(ux + tx * 0.52, uy + ty * 0.52, 2),
       anchorAt(ux - tx * 0.52, uy - ty * 0.52, 2),
       anchorAt(tx, ty, 2),
       anchorAt(-tx, -ty, 2),
       anchorAt(ux, uy, boxH + 6),
      ];
      if (!isNarrowCv && rLen > 88) {
       candidates.push(anchorAt(-ux, -uy, 2));
      }
     } else if (isRadialTree && !isSubjFoldedHub) {
      const rdx = x - originSx;
      const rdy = y - originSy;
      if (Math.abs(rdx) >= Math.abs(rdy) * 0.72) {
       candidates = rdx >= 0 ? [posRight, posBelow, posAbove, posLeft] : [posLeft, posBelow, posAbove, posRight];
      } else {
       candidates = rdy >= 0 ? [posBelow, posRight, posLeft, posAbove] : [posAbove, posRight, posLeft, posBelow];
      }
     } else {
      candidates = [posBelow, posAbove, posRight, posLeft];
      if (isSubjFoldedHub || isSmallGraph) {
       candidates.push(
        clampBox(x - boxW / 2, y + r + padY + boxH + 4),
        clampBox(x - boxW / 2, y - r - boxH * 2 - padY - 4)
       );
      }
     }

     let chosen = null;
     for (const cand of candidates) {
      if (!hasCollision(cand.rect) && !hitsHubCircle(cand.rect, false)) {
       chosen = cand;
       break;
      }
     }
     if (!chosen && (isFocus || isSubjFoldedHub || isSmallGraph)) {
      for (const cand of candidates) {
       if (!hasCollision(cand.rect) && !hitsHubCircle(cand.rect, true)) {
        chosen = cand;
        break;
       }
      }
     }
     if (!chosen && (isFocus || isSmallGraph)) {
      chosen = candidates.find((c) => !hitsHubCircle(c.rect, true)) || candidates[0];
     }
     if (!chosen) continue;

     const { bx, by, rect } = chosen;
     n._labelHitRect = [bx - 4, by - 4, bx + boxW + 4, by + boxH + 4];
     insertRect(rect);
     seenLabels.add(dedupKey);
     drawnLabels++;

     const lblAlpha = isFocus || is1Hop || isSubjFoldedHub ? 1.0 : hasFocus ? (is2Hop ? 0.56 : 0.24) : 0.96;
     ctx.fillStyle = isFocus || isSubjFoldedHub ? C.elev : C.bg;
     ctx.globalAlpha = lblAlpha * (isFocus || isSubjFoldedHub ? 0.96 : 0.92);
     ctx.beginPath();
     if (ctx.roundRect) ctx.roundRect(bx, by, boxW, boxH, 6);
     else ctx.rect(bx, by, boxW, boxH);
     ctx.fill();
     if (isFocus || is1Hop || isSubjFoldedHub) {
      ctx.strokeStyle = isFocus ? C.accent : C.line;
      ctx.lineWidth = isFocus ? 1.25 : 1;
      ctx.stroke();
     }

     ctx.font = fontStr;
     ctx.globalAlpha = lblAlpha;
     ctx.textAlign = 'center';
     ctx.textBaseline = 'middle';
     ctx.fillStyle = isFocus || is1Hop || isSubjFoldedHub || n.status !== 'new' ? C.ink : C.ink2;
     for (let liIdx = 0; liIdx < lines.length; liIdx++) {
      ctx.fillText(lines[liIdx], bx + boxW / 2, by + 2.5 + lineH * (liIdx + 0.5), boxW - 6);
     }

     // 仅在纯悬停且右侧详情抽屉未打开时绘制画布副标题，且加底板并注册避让矩形防叠字
     if (isFocus && n.summary && !drawerOpen) {
      const subTxt = n.summary.slice(0, 24) + (n.summary.length > 24 ? '…' : '');
      ctx.font = '11px Inter, sans-serif';
      const subW = Math.min(w - 24, Math.ceil(ctx.measureText(subTxt).width) + 14);
      const subH = 18;
      const subX = Math.max(8, Math.min(w - subW - 8, bx + boxW / 2 - subW / 2));
      const subCands = [by + boxH + 4, by - subH - 4];
      for (const subTop of subCands) {
       if (subTop < hudSafeTop + 2 || subTop + subH > h - legendSafeBot - 2) continue;
       const subRect = [subX - 2, subTop - 1, subX + subW + 2, subTop + subH + 1];
       if (!hasCollision(subRect)) {
        insertRect(subRect);
        ctx.fillStyle = C.elev;
        ctx.globalAlpha = 0.94;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(subX, subTop, subW, subH, 5);
        else ctx.rect(subX, subTop, subW, subH);
        ctx.fill();
        ctx.strokeStyle = C.line;
        ctx.lineWidth = 0.9;
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.fillStyle = C.ink2;
        ctx.fillText(subTxt, subX + subW / 2, subTop + subH / 2, subW - 10);
        break;
       }
      }
     }
    }
    ctx.globalAlpha = 1;
   }

   // 按需渲染：仅当存在未结算动画、物理模拟或新脏标记时才预约下一帧；静止即自动休眠（0% CPU）
   const needsNext =
    this._dirty ||
    this.camAnim ||
    this.morphAlpha > 0.004 ||
    Boolean(this.draggingNode) ||
    this.simAlpha > 0.006 ||
    scaleSettling ||
    entranceActive ||
    branchAnimActive ||
    this._edgeDrawAnims.length > 0 ||
    this._celebrations.length > 0;
   if (needsNext) {
    this.raf = requestAnimationFrame(draw);
   }
  };

  this._drawFn = draw;
  this.requestRender();
 }

 // 三级列表 / 细线脉络树视图（L1 学科 → L2 分支 Tag / 概念 → L3 具体笔记与待创建双链）
 renderListView() {
  const host = this.root?.querySelector('#graphListLayer');
  if (!host) return;
  const hud = this.root?.querySelector('.graph-hud-top');
  if (hud) {
   host.style.paddingTop = `${Math.max(100, Math.round(hud.getBoundingClientRect().height + 22))}px`;
  }
  const qStr = String(this.searchQuery || '').trim();
  const parsedQ = parseGraphQuery(qStr);
  const hasQ = parsedQ.terms.length > 0;
  const listSource = this.nodes.filter((n) => {
   if (this.subjectFilter && !this._matchesSubjectFilter(n.subject)) return false;
   if (this.onlyIsolated && (n._degree || 0) > 0) return false;
   if (this.hideIsolated && (n._degree || 0) === 0 && n.kind !== 'subject_hub') return false;
   if (hasQ && !matchesGraphQuery(n, parsedQ)) return false;
   return true;
  });

  // 按学科分桶：L2 概念/分支 + 下挂 L3 笔记 + 无 Tag 笔记 + 待创建双链
  const groups = new Map();
  const ensureG = (sb) => {
   if (!groups.has(sb)) groups.set(sb, { concepts: [], notesByConcept: new Map(), looseNotes: [], unresolved: [] });
   return groups.get(sb);
  };
  const conceptSet = new Set();
  for (const n of listSource) {
   if (n.kind === 'subject_hub') {
    ensureG(normalizeSubjectLabel(n.subject));
    continue;
   }
   const sb = n.kind === 'idea' ? '跨学科关联' : normalizeSubjectLabel(n.subject);
   const bucket = ensureG(sb);
   if (n.kind === 'note_leaf') continue;
   if (n.kind === 'unresolved') {
    bucket.unresolved.push(n);
    continue;
   }
   bucket.concepts.push(n);
   conceptSet.add(n.id);
  }
  for (const n of listSource) {
   if (n.kind !== 'note_leaf') continue;
   const sb = normalizeSubjectLabel(n.subject);
   const bucket = ensureG(sb);
   const parents = (n.concept_ids || []).filter((cid) => conceptSet.has(cid));
   if (parents.length) {
    for (const cid of parents) {
     if (!bucket.notesByConcept.has(cid)) bucket.notesByConcept.set(cid, []);
     bucket.notesByConcept.get(cid).push(n);
    }
   } else {
    bucket.looseNotes.push(n);
   }
  }

  const entries = Array.from(groups.entries()).filter(
   ([, b]) => b.concepts.length || b.looseNotes.length || b.unresolved.length
  );
  const isMob = (window.innerWidth || 1280) <= 860;
  const maxStag = isMob ? 8 : 12;
  let globalIdx = 0;

  if (!entries.length) {
   host.innerHTML = `<div class="kw-gtree-wrap"><div class="empty-state" style="padding:28px 16px">当前筛选条件下暂无匹配节点，可清空搜索词或切换层级。</div></div>`;
   return;
  }

  host.innerHTML = `
   <div class="kw-gtree-wrap">
    ${entries
     .map(([subj, bucket]) => {
      const expanded = !this.collapsedHubSubjects.has(subj) && (!this.collapsedSubjects || this.expandedSubjects.has(subj) || entries.length <= 4);
      const realConcepts = bucket.concepts.filter((x) => !x.is_tag_branch);
      const masteredCnt = realConcepts.filter((x) => x.status === 'mastered' || (x.mastery || 0) >= 0.8).length;
      const totalNotesInBucket = new Set([
       ...bucket.looseNotes.map((x) => x.id),
       ...Array.from(bucket.notesByConcept.values()).flat().map((x) => x.id),
      ]).size;
      const orderedConcepts = bucket.concepts.slice().sort((a, b) => Number(Boolean(b.is_tag_branch)) - Number(Boolean(a.is_tag_branch)) || String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN'));
      return `<section class="kw-gtree-group ${expanded ? 'is-open' : ''}" data-gt-subj="${esc(subj)}">
       <button type="button" class="kw-gtree-hd" data-gt-toggle="${esc(subj)}" aria-expanded="${expanded ? 'true' : 'false'}">
        <span class="kw-gtree-chev" aria-hidden="true">${ICONS.chevDown}</span>
        <span class="kw-gtree-subj">${esc(cleanGraphSubject(subj))}</span>
        <span class="kw-gtree-cnt kw-num">${realConcepts.length ? `${masteredCnt}/${realConcepts.length} 概念` : ''}${realConcepts.length && totalNotesInBucket ? ' · ' : ''}${totalNotesInBucket ? `${totalNotesInBucket} 笔记` : ''}</span>
       </button>
       <div class="kw-gtree-children">
        <div class="kw-gtree-branch-host">
         <svg class="kw-gtree-svg" aria-hidden="true"></svg>
         ${orderedConcepts
          .map((n, localIdx) => {
           const rank = globalIdx++;
           const num = String(localIdx + 1).padStart(2, '0');
           const isSel = this.selected?.id === n.id;
           const mVal = Number(n.mastery || 0);
           const isDangerNode = Boolean(n.has_debt || n.attribution_source === 'wrong_debt' || n.zone === 'danger' || (n.status === 'review' && mVal < 0.45));
           const shapeCls = isDangerNode ? 'danger' : (n.status || 'new');
           const shape = n.is_tag_branch
            ? ICONS.shapeReview
            : n.status === 'mastered'
            ? ICONS.shapeMastered
            : n.status === 'learning' || n.status === 'review'
            ? ICONS.shapeLearning
            : ICONS.shapeNew;
           const leafStemSvg = `<svg viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" aria-hidden="true"><path d="M4 2.2v6.2a2 2 0 0 0 2 2h4.6"/></svg>`;
           const stagStyle = rank < maxStag ? `style="--gt-i:${rank}"` : '';
           const childNotes = bucket.notesByConcept.get(n.id) || [];
           return `<div class="kw-gtree-item ${isSel ? 'is-active' : ''}" role="button" tabindex="0" data-gt-node="${esc(n.id)}">
            <span class="kw-gtree-num kw-num">${num}</span>
            <span class="kw-gtree-shape is-${esc(shapeCls)}" aria-hidden="true">${shape}</span>
            <span class="kw-gtree-name" data-no-i18n="1">${esc(n.name)}</span>
            ${isDangerNode && !n.is_tag_branch ? `<span class="chip err" style="font-size:10px;padding:1px 5px">红区</span>` : ''}
            ${n.is_tag_branch ? `<span class="chip idea" style="font-size:10px;padding:1px 5px">分支</span>` : ''}
            ${childNotes.length ? `<span class="chip" style="font-size:10px;padding:1px 5px">${childNotes.length} 篇</span>` : ''}
            ${!n.is_tag_branch ? `<span class="kw-gtree-pct kw-num">${Math.round(mVal * 100)}%</span>` : ''}
            <button type="button" class="kw-gtree-more" data-gt-more="${esc(n.id)}" title="节点操作菜单" aria-label="节点操作菜单">${ICONS.more}</button>
           </div>${childNotes
            .map(
             (nt) => `<div class="kw-gtree-item kw-gtree-leaf ${this.selected?.id === nt.id ? 'is-active' : ''}" role="button" tabindex="0" data-gt-node="${esc(nt.id)}" data-gt-open-note="${esc(nt.note_path || '')}">
              <span class="kw-gtree-leaf-mark" aria-hidden="true">${leafStemSvg}</span>
              <span class="kw-gtree-shape is-learning" aria-hidden="true">${ICONS.navNotes}</span>
              <span class="kw-gtree-name" data-no-i18n="1">${esc(nt.name)}</span>
              <span class="chip accent" style="font-size:10px;padding:1px 5px">笔记</span>
              <button type="button" class="kw-gtree-more" data-gt-more="${esc(nt.id)}" title="节点操作菜单" aria-label="节点操作菜单">${ICONS.more}</button>
             </div>`
            )
            .join('')}`;
          })
          .join('')}
         ${bucket.looseNotes
          .map(
           (nt) => `<div class="kw-gtree-item ${this.selected?.id === nt.id ? 'is-active' : ''}" role="button" tabindex="0" data-gt-node="${esc(nt.id)}" data-gt-open-note="${esc(nt.note_path || '')}">
            <span class="kw-gtree-num kw-num">·</span>
            <span class="kw-gtree-shape is-learning" aria-hidden="true">${ICONS.navNotes}</span>
            <span class="kw-gtree-name" data-no-i18n="1">${esc(nt.name)}</span>
            <span class="chip" style="font-size:10px;padding:1px 5px">笔记</span>
            <button type="button" class="kw-gtree-more" data-gt-more="${esc(nt.id)}" title="节点操作菜单" aria-label="节点操作菜单">${ICONS.more}</button>
           </div>`
          )
          .join('')}
         ${bucket.unresolved
          .map(
           (u) => `<div class="kw-gtree-item kw-gtree-ghost ${this.selected?.id === u.id ? 'is-active' : ''}" role="button" tabindex="0" data-gt-node="${esc(u.id)}">
            <span class="kw-gtree-num kw-num">+</span>
            <span class="kw-gtree-shape" aria-hidden="true">${ICONS.shapeMastered}</span>
            <span class="kw-gtree-name" data-no-i18n="1">${esc(u.name)}</span>
            <span class="chip" style="font-size:10px;padding:1px 5px">待创建</span>
            <button type="button" class="kw-gtree-more" data-gt-more="${esc(u.id)}" title="节点操作菜单" aria-label="节点操作菜单">${ICONS.more}</button>
           </div>`
          )
          .join('')}
        </div>
       </div>
      </section>`;
     })
     .join('')}
   </div>
  `;

  host.querySelectorAll('[data-gt-toggle]').forEach((btn) => {
   btn.onclick = () => {
    const sb = btn.dataset.gtToggle;
    const sec = btn.closest('.kw-gtree-group');
    const willOpen = !sec.classList.contains('is-open');
    sec.classList.toggle('is-open', willOpen);
    btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
    if (willOpen) {
     this.expandedSubjects.add(sb);
     this.collapsedHubSubjects.delete(sb);
    } else {
     this.expandedSubjects.delete(sb);
    }
    requestAnimationFrame(() => this._drawListBranchTrace(sec));
   };
  });

  host.querySelectorAll('[data-gt-node]').forEach((btn) => {
   const activateNode = () => {
    const nd = this.byId.get(btn.dataset.gtNode);
    if (!nd) return;
    const rect = btn.getBoundingClientRect();
    this._drawerOrigin = { x: rect.left + rect.width * 0.5, y: rect.top + rect.height * 0.5 };
    this.selected = nd;
    this._computeTrunkBranch(nd);
    host.querySelectorAll('.kw-gtree-item').forEach((x) => x.classList.toggle('is-active', x === btn));
    host.querySelectorAll('.kw-gtree-group').forEach((g) => this._drawListBranchTrace(g));
    this.renderDrawer(nd);
   };
   btn.onclick = (e) => {
    if (e.target.closest?.('[data-gt-more]')) return;
    activateNode();
   };
   btn.onkeydown = (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
     if (e.target.closest?.('[data-gt-more]')) return;
     e.preventDefault();
     activateNode();
    }
   };
   btn.ondblclick = () => {
    const noteP = btn.dataset.gtOpenNote;
    if (noteP) this.app.openNoteByPath(noteP);
   };
   btn.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const nd = this.byId.get(btn.dataset.gtNode);
    if (nd) this._openNodeContextMenu(nd, e.clientX, e.clientY);
   });
  });

  host.querySelectorAll('[data-gt-more]').forEach((mBtn) => {
   mBtn.onclick = (e) => {
    e.stopPropagation();
    const nd = this.byId.get(mBtn.dataset.gtMore);
    if (!nd) return;
    const r = mBtn.getBoundingClientRect();
    this._openNodeContextMenu(nd, r.right, r.bottom + 4);
   };
  });

  requestAnimationFrame(() => {
   host.querySelectorAll('.kw-gtree-group.is-open').forEach((g) => this._drawListBranchTrace(g));
  });
 }

 _drawListBranchTrace(groupEl) {
  if (!groupEl) return;
  const host = groupEl.querySelector('.kw-gtree-branch-host');
  const svg = groupEl.querySelector('.kw-gtree-svg');
  if (!host || !svg) return;
  const items = Array.from(host.querySelectorAll('.kw-gtree-item'));
  if (!items.length) {
   svg.innerHTML = '';
   return;
  }
  const hRect = host.getBoundingClientRect();
  const h = Math.max(1, Math.round(hRect.height));
  svg.setAttribute('viewBox', `0 0 24 ${h}`);
  svg.style.height = `${h}px`;
  const trunkX = 8;
  const radius = 6;
  let basePaths = '';
  let activePath = '';
  const lastRect = items[items.length - 1].getBoundingClientRect();
  const lastY = Math.round(lastRect.top - hRect.top + lastRect.height * 0.5);
  basePaths += `<path d="M ${trunkX} 0 V ${Math.max(0, lastY - radius)}" class="kw-gt-base"/>`;
  items.forEach((it) => {
   const r = it.getBoundingClientRect();
   const cy = Math.round(r.top - hRect.top + r.height * 0.5);
   const d = `M ${trunkX} ${Math.max(0, cy - radius)} Q ${trunkX} ${cy} ${trunkX + radius} ${cy} H 22`;
   basePaths += `<path d="${d}" class="kw-gt-base"/>`;
   if (it.classList.contains('is-active')) {
    activePath = `<path d="M ${trunkX} 0 V ${Math.max(0, cy - radius)} Q ${trunkX} ${cy} ${trunkX + radius} ${cy} H 22" class="kw-gt-active" pathLength="100"/>`;
   }
  });
  svg.innerHTML = basePaths + activePath;
 }

 _animateDrawerOpen(drawer, wasHidden, isMob) {
  if (!drawer || !wasHidden || this._isReducedMotion()) return;
  try { this._drawerAnim?.cancel?.(); } catch {}
  const anim = drawer.animate(
   isMob
    ? [{ transform: 'translate3d(0, 100%, 0)' }, { transform: 'translate3d(0, 0, 0)' }]
    : [{ opacity: 0, transform: 'translate3d(14px, 0, 0)' }, { opacity: 1, transform: 'translate3d(0, 0, 0)' }],
   {
    duration: scaledMs(isMob ? 310 : 220),
    easing: isMob ? 'cubic-bezier(0.32, 0.72, 0, 1)' : 'cubic-bezier(0.16, 1, 0.3, 1)',
   }
  );
  this._drawerAnim = anim;
  anim.onfinish = () => {
   if (this._drawerAnim === anim) this._drawerAnim = null;
  };
 }

 _closeDrawer() {
  const drawer = this.root?.querySelector('#graphDrawer');
  const backdrop = this.root?.querySelector('#graphDrawerBackdrop');
  const overlay = this.root?.querySelector('#graphNoteOverlay');
  this.selected = null;
  this.pathIds = [];
  this._branchAnim = null;
  this.requestRender();
  if (overlay) overlay.classList.add('hidden');
  clearTimeout(this._drawerBackdropTimer);
  if (backdrop) {
   backdrop.style.setProperty('--overlay-alpha', '0');
   this._drawerBackdropTimer = setTimeout(() => {
    if (!this.selected) backdrop.classList.add('hidden');
   }, scaledMs(220));
  }
  if (!drawer || drawer.classList.contains('hidden')) return;
  drawer.classList.remove('is-open');
  try { this._drawerAnim?.cancel?.(); } catch {}
  this._drawerAnim = null;
  const reduced = isReducedMotion();
  if (reduced) {
   drawer.classList.add('hidden');
   return;
  }
  const isMob = (window.innerWidth || 1280) <= 860;
  const anim = drawer.animate(
   isMob
    ? [{ transform: 'translate3d(0, 0, 0)' }, { transform: 'translate3d(0, 100%, 0)' }]
    : [{ opacity: 1, transform: 'translate3d(0, 0, 0)' }, { opacity: 0, transform: 'translate3d(12px, 0, 0)' }],
   {
    duration: scaledMs(isMob ? 245 : 170),
    easing: isMob ? 'cubic-bezier(0.32, 0.72, 0, 1)' : 'cubic-bezier(0.4, 0, 0.2, 1)',
    fill: 'forwards',
   }
  );
  this._drawerAnim = anim;
  anim.onfinish = () => {
   if (this._drawerAnim === anim) this._drawerAnim = null;
   if (!this.selected) {
    drawer.classList.add('hidden');
   }
   anim.cancel();
  };
 }

 renderDrawer(node) {
  const drawer = this.root.querySelector('#graphDrawer');
  const backdrop = this.root.querySelector('#graphDrawerBackdrop');
  const overlay = this.root.querySelector('#graphNoteOverlay');
  if (!drawer) return;
  if (!node) {
   this._closeDrawer();
   return;
  }
  const isMob = (window.innerWidth || 1280) <= 860;
  const wasHidden = drawer.classList.contains('hidden') || !drawer.classList.contains('is-open');
  if (wasHidden) this._drawerOpenedAt = performance.now();
  clearTimeout(this._drawerBackdropTimer);
  try { this._drawerAnim?.cancel?.(); } catch {}
  this._drawerAnim = null;
  drawer.classList.remove('hidden');
  drawer.classList.add('is-open');
  if (backdrop) {
   if (isMob) {
    backdrop.classList.remove('hidden');
    requestAnimationFrame(() => backdrop.style.setProperty('--overlay-alpha', '0.18'));
   } else {
    // 桌面端详情停靠在右侧边缘，不遮罩锁死画布，便于边看详情边切换其他节点
    backdrop.classList.add('hidden');
   }
  }
  if (this.noteOverlayOpen) {
   this.openNoteOverlay(node);
  } else if (overlay) {
   overlay.classList.add('hidden');
  }
  const stage = this.root.querySelector('.graph-stage');
  const stageR = stage?.getBoundingClientRect() || { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };
  let originX = stageR.width * 0.5;
  let originY = stageR.height * 0.5;
  if (this._drawerOrigin) {
   originX = this._drawerOrigin.x - stageR.left;
   originY = this._drawerOrigin.y - stageR.top;
  } else if (this.viewMode === 'graph') {
   originX = (node.x - this.cam.x) * this.cam.k + stageR.width * 0.5;
   originY = (node.y - this.cam.y) * this.cam.k + stageR.height * 0.5;
  }
  this._syncGraphHudOffset();
  if (!isMob) {
   const dw = Math.min(356, Math.max(290, Math.round(stageR.width * 0.32)));
   drawer.style.left = 'auto';
   drawer.style.right = '14px';
   drawer.style.removeProperty('top');
   drawer.style.width = `${dw}px`;
  } else {
   drawer.style.removeProperty('left');
   drawer.style.removeProperty('right');
   drawer.style.removeProperty('top');
   drawer.style.removeProperty('width');
  }
  const rels = this.links.filter((l) => l.src === node.id || l.dst === node.id);

  // ==================== 专项抽屉 1：L1 学科总节点 ====================
  if (node.kind === 'subject_hub') {
   const subjKey = normalizeSubjectLabel(node.subject);
   const isCollapsed = this.collapsedHubSubjects.has(subjKey);
   const subjConcepts = (this._rawGraphData?.nodes || []).filter(
    (c) => c.kind !== 'idea' && normalizeSubjectLabel(c.subject) === subjKey && (this.showUnlearned || isActiveConceptNode(c))
   );
   const subjNotes = (this._rawGraphData?.note_nodes || []).filter((nt) => normalizeSubjectLabel(nt.subject) === subjKey);
   const mPct = Math.round(Number(node.mastery || 0) * 100);
   drawer.innerHTML = `
    <div class="row-between kw-gd-head">
     <b style="font-size:15.5px">${esc(cleanGraphSubject(subjKey))}</b>
     <button type="button" class="icon-btn" id="closeGraphDrawer" aria-label="关闭详情">${ICONS.close || '✕'}</button>
    </div>
    <div class="kw-gd-body" data-edge-fade="y">
     <div style="display:flex;gap:6px;margin:8px 0;flex-wrap:wrap">
      <span class="chip accent">L1 学科总节点</span>
      <span class="chip kw-num">${subjConcepts.length} 个分支/概念</span>
      <span class="chip kw-num">${subjNotes.length} 篇笔记</span>
      <span class="chip ok kw-num">平均掌握 ${mPct}%</span>
     </div>
     <div style="display:flex;gap:6px;flex-wrap:wrap;margin:10px 0 12px">
      <button type="button" class="btn sm primary" id="btnSubjToggleCollapse">${isCollapsed ? '展开该学科分支' : '折叠该学科分支'}</button>
      <button type="button" class="btn sm" id="btnSubjFocusOnly">${this.subjectFilter === subjKey ? '退出单学科聚焦' : '仅聚焦此学科'}</button>
      <button type="button" class="btn sm" id="btnSubjAddConcept">+ 新建概念</button>
      <button type="button" class="btn sm ghost" id="btnSubjAddNote">+ 新建笔记</button>
     </div>
     <div class="divider"></div>
     <div class="tiny" style="margin-bottom:6px">下属分支与概念 (${subjConcepts.length})</div>
     <div class="kw-drawer-note-list">
      ${
       subjConcepts.length
        ? subjConcepts
           .slice(0, 24)
           .map(
            (c) => `<button type="button" class="kw-drawer-note-row" data-jump-node="${esc(c.id)}">
              <span class="kw-dn-title">${c.is_tag_branch ? '# ' : ''}${esc(c.name)}</span>
              <span class="tiny mono kw-num">${c.is_tag_branch ? '分支' : `${Math.round(Number(c.mastery || 0) * 100)}%`}</span>
             </button>`
           )
           .join('')
        : `<div class="tiny">暂无概念分支，可新建概念或为笔记添加 #${esc(subjKey)}/知识点 标签。</div>`
      }
     </div>
     <div class="divider"></div>
     <div class="tiny" style="margin-bottom:6px">学科笔记 (${subjNotes.length})</div>
     <div class="kw-drawer-note-list">
      ${
       subjNotes.length
        ? subjNotes
           .slice(0, 24)
           .map(
            (nt) => `<button type="button" class="kw-drawer-note-row" data-open-linked-note="${esc(nt.path)}" title="${esc(nt.path)}">
              <span class="kw-dn-title">${esc(nt.title)}</span>
              <span class="tiny mono">打开 →</span>
             </button>`
           )
           .join('')
        : `<div class="tiny">暂无挂载笔记。</div>`
      }
     </div>
    </div>
   `;
   drawer.querySelector('#closeGraphDrawer').onclick = () => this._closeDrawer();
   drawer.querySelector('#btnSubjToggleCollapse')?.addEventListener('click', async () => {
    if (this.collapsedHubSubjects.has(subjKey)) this.collapsedHubSubjects.delete(subjKey);
    else this.collapsedHubSubjects.add(subjKey);
    await this._rebuildFromRaw({ animateEntrance: false, anchorNodeId: node.id });
    const nextHub = this.byId.get(node.id);
    if (nextHub) {
     this.selected = nextHub;
     this.renderDrawer(nextHub);
    }
   });
   drawer.querySelector('#btnSubjFocusOnly')?.addEventListener('click', () => {
    this._setSubjectFilter(this._matchesSubjectFilter(subjKey) && this.subjectFilter ? '' : subjKey);
    this.renderDrawer(node);
   });
   drawer.querySelector('#btnSubjAddConcept')?.addEventListener('click', () => this.openAddConceptModal(subjKey));
   drawer.querySelector('#btnSubjAddNote')?.addEventListener('click', async () => {
    try {
     const created = await api.post('/api/notes/create', {
      title: `${subjKey} 笔记`,
      folder: subjKey !== '未分类' ? subjKey : '',
      body: `# ${subjKey} 笔记\n\n`,
      frontmatter: { subject: subjKey !== '未分类' ? subjKey : '' },
     });
     toast(`已在“${subjKey}”创建笔记`, '✓');
     await this.reloadData();
     if (created?.path) this.app.openNoteByPath(created.path);
    } catch (e) {
     toast(e?.message || '新建笔记失败', '✕');
    }
   });
   drawer.querySelectorAll('[data-jump-node]').forEach((el) => {
    el.onclick = () => {
     const target = this.byId.get(el.dataset.jumpNode);
     if (target) {
      this.selected = target;
      this._glideCameraTo(target.x, target.y, Math.max(this.cam.k, 0.95));
      this.renderDrawer(target);
     }
    };
   });
   drawer.querySelectorAll('[data-open-linked-note]').forEach((btn) => {
    btn.addEventListener('click', () => {
     const p = btn.dataset.openLinkedNote;
     if (p) this.app.openNoteByPath(p);
    });
   });
   this._animateDrawerOpen(drawer, wasHidden, isMob);
   return;
  }

  // ==================== 专项抽屉 2：L3 待创建双链虚线节点 ====================
  if (node.kind === 'unresolved') {
   const refNotes = (node.referenced_by || []).map((rid) => this.byId.get(rid)).filter(Boolean);
   drawer.innerHTML = `
    <div class="row-between kw-gd-head">
     <b style="font-size:15.5px">${esc(node.name)}</b>
     <button type="button" class="icon-btn" id="closeGraphDrawer" aria-label="关闭详情">${ICONS.close || '✕'}</button>
    </div>
    <div class="kw-gd-body" data-edge-fade="y">
     <div style="display:flex;gap:6px;margin:8px 0;flex-wrap:wrap">
      <span class="chip">待创建双链</span>
      <span class="chip accent">${esc(cleanGraphSubject(node.subject || '未分类'))}</span>
      <span class="chip kw-num">被引用 ${Number(node.ref_count || refNotes.length || 1)} 次</span>
     </div>
     <p class="muted" style="font-size:13px;margin:6px 0 12px;line-height:1.65">笔记中已写入 <code>[[${esc(node.target || node.name)}]]</code>，但硬盘上尚未创建对应 Markdown 文件。点击下方按钮即可一键生成并自动连通双链。</p>
     <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">
      <button type="button" class="btn sm primary" id="btnCreateUnresolvedNote">+ 一键创建该笔记</button>
      <button type="button" class="btn sm" id="btnSetLocalSeedUnres">设为局部中心</button>
     </div>
     <div class="divider"></div>
     <div class="tiny" style="margin-bottom:6px">引用来源笔记 (${refNotes.length})</div>
     <div class="kw-drawer-note-list">
      ${
       refNotes.length
        ? refNotes
           .map(
            (rn) => `<button type="button" class="kw-drawer-note-row" data-open-linked-note="${esc(rn.note_path || '')}">
              <span class="kw-dn-title">${esc(rn.name)}</span>
              <span class="tiny mono">打开 →</span>
             </button>`
           )
           .join('')
        : `<div class="tiny">暂无可见引用来源。</div>`
      }
     </div>
    </div>
   `;
   drawer.querySelector('#closeGraphDrawer').onclick = () => this._closeDrawer();
   drawer.querySelector('#btnCreateUnresolvedNote')?.addEventListener('click', () => this._createNoteFromUnresolved(node));
   drawer.querySelector('#btnSetLocalSeedUnres')?.addEventListener('click', () => this._focusLocalScope(node, 1, 'both'));
   drawer.querySelectorAll('[data-open-linked-note]').forEach((btn) => {
    btn.addEventListener('click', () => {
     const p = btn.dataset.openLinkedNote;
     if (p) this.app.openNoteByPath(p);
    });
   });
   this._animateDrawerOpen(drawer, wasHidden, isMob);
   return;
  }

  // ==================== 专项抽屉 3：L3 具体笔记叶节点 ====================
  if (node.kind === 'note_leaf') {
   const mPct = Math.round(Number(node.mastery || 0) * 100);
   const parentConcepts = (node.concept_ids || []).map((cid) => this.byId.get(cid)).filter(Boolean);
   const inLinks = rels.filter((l) => l.dst === node.id && (l.type === 'note_wikilink' || l.type === 'note_link'));
   const outLinks = rels.filter((l) => l.src === node.id && (l.type === 'note_wikilink' || l.type === 'note_link' || l.type === 'unresolved_link'));
   drawer.innerHTML = `
    <div class="row-between kw-gd-head">
     <b style="font-size:15.5px">${esc(node.name)}</b>
     <button type="button" class="icon-btn" id="closeGraphDrawer" aria-label="关闭详情">${ICONS.close || '✕'}</button>
    </div>
    <div class="kw-gd-body" data-edge-fade="y">
     <div style="display:flex;gap:6px;margin:8px 0;flex-wrap:wrap">
      <span class="chip accent">L3 笔记节点</span>
      <span class="chip">${esc(cleanGraphSubject(node.subject || '未分类'))}</span>
      <span class="chip kw-num">${esc({ new: '未开始', learning: '学习中', review: '待巩固', mastered: '已掌握' }[node.status] || node.status)} · ${mPct}%</span>
      ${!node.has_knowledge_tags ? '<span class="chip">无知识 Tag</span>' : ''}
     </div>
     <div class="tiny mono" style="margin-bottom:10px;color:var(--ink-2);word-break:break-all">${esc(node.note_path || '')}</div>
     ${
      Array.isArray(node.tags) && node.tags.length
       ? `<div style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:10px">${node.tags.map((tg) => `<button type="button" class="chip" data-filter-tag="${esc(tg)}" title="按此标签筛选知识网">#${esc(tg)}</button>`).join('')}</div>`
       : ''
     }
     <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">
      <button type="button" class="btn sm primary" id="btnLeafOpenFull">全屏打开笔记</button>
      <button type="button" class="btn sm" id="btnLeafOverlay">浮窗叠览</button>
      <button type="button" class="btn sm" id="btnLeafLocalCenter">设为局部中心</button>
      <button type="button" class="btn sm ghost" id="btnLeafStartTutor">围绕笔记提问</button>
     </div>
     <div class="divider"></div>
     <div class="tiny" style="margin-bottom:6px">所属分支与概念 (${parentConcepts.length})</div>
     <div class="kw-drawer-note-list">
      ${
       parentConcepts.length
        ? parentConcepts
           .map(
            (c) => `<button type="button" class="kw-drawer-note-row" data-jump-node="${esc(c.id)}">
              <span class="kw-dn-title"># ${esc(c.name)}</span>
              <span class="tiny mono kw-num">${Math.round(Number(c.mastery || 0) * 100)}%</span>
             </button>`
           )
           .join('')
        : `<div class="tiny" style="margin-bottom:6px">该笔记尚未绑定知识 Tag，目前按目录归属于“${esc(cleanGraphSubject(node.subject || '未分类'))}”。</div>`
      }
     </div>
     <div class="divider"></div>
     <div class="tiny" style="margin-bottom:6px">入链笔记 (${inLinks.length}) · 出链双链 (${outLinks.length})</div>
     ${
      inLinks.length || outLinks.length
       ? [
          ...inLinks.map((l) => ({ dir: '←', other: l.a, type: l.type })),
          ...outLinks.map((l) => ({ dir: '→', other: l.b, type: l.type })),
         ]
          .filter((x) => x.other)
          .map(
           (x) => `<div style="display:flex;align-items:center;gap:6px;padding:4px 0;font-size:12.5px">
             <span class="chip">${esc(REL_LABEL[x.type] || x.type)}</span>
             <span class="mono tiny">${x.dir}</span>
             <span style="flex:1;cursor:pointer" data-jump-node="${esc(x.other.id)}"><b>${esc(x.other.name || '')}</b></span>
            </div>`
          )
          .join('')
       : `<div class="tiny">暂无其他笔记双链，在正文输入 <code>[[笔记名]]</code> 即可自动连线。</div>`
     }
    </div>
   `;
   drawer.querySelector('#closeGraphDrawer').onclick = () => this._closeDrawer();
   drawer.querySelector('#btnLeafOpenFull')?.addEventListener('click', () => {
    if (node.note_path) this.app.openNoteByPath(node.note_path);
   });
   drawer.querySelector('#btnLeafOverlay')?.addEventListener('click', () => {
    this.noteOverlayOpen = true;
    const chk = this.root.querySelector('#gNoteOverlayChk');
    if (chk) chk.checked = true;
    this.openNoteOverlay(node);
   });
   drawer.querySelector('#btnLeafLocalCenter')?.addEventListener('click', () => this._focusLocalScope(node, Math.max(1, this.scopeHops || 1), 'both'));
   drawer.querySelector('#btnLeafStartTutor')?.addEventListener('click', () => {
    this.app.switchView?.('chat');
    this.app.chat.createNewSession('tutor', `结合我的笔记《${node.name}》，帮我梳理核心逻辑并出一道检验题。`, `研读 · ${node.name}`);
   });
   drawer.querySelectorAll('[data-filter-tag]').forEach((b) => {
    b.onclick = () => {
     const tg = b.dataset.filterTag || '';
     this._applyQuickSearch(`tag:#${tg}`);
    };
   });
   drawer.querySelectorAll('[data-jump-node]').forEach((el) => {
    el.onclick = () => {
     const target = this.byId.get(el.dataset.jumpNode);
     if (target) {
      this.selected = target;
      this._glideCameraTo(target.x, target.y, Math.max(this.cam.k, 0.95));
      this.renderDrawer(target);
     }
    };
   });
   this._animateDrawerOpen(drawer, wasHidden, isMob);
   return;
  }

  const matchedSessions = (this.app.chat?.sessions || []).filter((s) => {
   const hay = `${s.title || ''} ${s.topic || ''}`.toLowerCase();
   const needle = String(node.name || '').trim().toLowerCase();
   return needle.length >= 2 && hay.includes(needle);
  });

  const mPct = Math.round(Number(node.mastery || 0) * 100);
  const initAttrLbl = formatAttributionLabel(node.attribution_source, Boolean(node.has_debt), node.status);
  const attrChipCls = node.has_debt ? 'warn' : node.status === 'mastered' ? 'ok' : node.manual_override_active ? 'accent' : '';

  drawer.innerHTML = `
   <div class="row-between kw-gd-head">
    <b style="font-size:15.5px">${renderInlineMath(node.name || '')}</b>
    <button type="button" class="icon-btn" id="closeGraphDrawer" aria-label="关闭详情">${ICONS.close || '✕'}</button>
   </div>
   <div class="kw-gd-body" data-edge-fade="y">
    <div style="display:flex;gap:6px;margin:8px 0;flex-wrap:wrap">
     <span class="chip accent">${esc(node.subject || '通用')}</span>
     <span class="chip kw-num" id="graphDrawerStatusChip">${esc({ new: '未开始', learning: '学习中', review: '待巩固', mastered: '已掌握' }[node.status] || node.status)} · ${mPct}%</span>
     <span class="chip ${attrChipCls}" id="graphDrawerAttrBadge">${esc(initAttrLbl)}</span>
     ${node._degree === 0 ? '<span class="chip warn">孤立节点</span>' : ''}
     ${node.note_path ? `<button type="button" class="chip ok" id="btnDrawerSourceNote" style="cursor:pointer" title="跳回来源笔记">来源：${esc(node.note_path.split('/').pop())} →</button>` : node.source_kind === 'kb' ? '<span class="chip idea">已关联知识库</span>' : ''}
    </div>
    <div class="kw-mastery-slider-box">
     <div class="row-between" style="gap:6px;margin-bottom:6px">
      <span class="tiny">手动调节掌握度</span>
      <div style="display:flex;align-items:center;gap:6px">
       <b class="mono kw-num" id="graphMasterySliderVal" style="font-size:12.5px">${mPct}%</b>
       <button type="button" class="btn sm ${node.status === 'mastered' ? 'on' : ''}" id="btnMarkConceptMastered" title="显式手标为已掌握（立即生效，后续错题仍温和回调提醒）">${node.status === 'mastered' ? '已标为学会' : '标为学会'}</button>
      </div>
     </div>
     <input type="range" id="graphMasterySlider" min="0" max="100" step="1" value="${mPct}" aria-label="手动调节掌握度滑块" style="width:100%">
     <div style="display:flex;gap:4px;flex-wrap:wrap;margin-top:8px">
      ${[
       ['new', '未开始', 0.0],
       ['learning', '学习中', 0.35],
       ['review', '待巩固', 0.65],
       ['mastered', '已掌握', 0.95],
      ]
       .map(([st, lbl, val]) => `<button type="button" class="btn sm ${node.status === st ? 'on' : 'ghost'}" data-set-node-st="${st}" data-set-node-m="${val}">${lbl}</button>`)
       .join('')}
     </div>
    </div>
    <div id="graphMasteryAttribution" class="kw-mastery-attr-box">
     ${
      node.has_debt && node.decay_reason
       ? `<div class="kw-mastery-debt-box"><b>错题回落提醒：</b>${esc(node.decay_reason)}</div>`
       : `<div class="tiny" style="color:var(--ink-2)">双轨归因：${esc(initAttrLbl)}</div>`
     }
    </div>
    <p class="muted" style="font-size:13px;margin:6px 0 12px">${renderInlineMath(String(node.summary || '暂无概念摘要').replace(/<\/?[a-z][^>]*>/gi, ''))}</p>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">
     <button type="button" class="btn sm primary" id="btnStartTutorConcept">开启导师讲解</button>
     ${matchedSessions.length ? `<button type="button" class="btn sm" id="btnJumpConceptSession" data-jump-sid="${esc(matchedSessions[0].id)}" title="跳回该知识点出现的历史对话位置">定位对话出处 ↵</button>` : ''}
     <button type="button" class="btn sm" id="btnNodeForgotCard" title="将该概念送入待确认复习卡草稿箱">加入闪卡草稿</button>
     <button type="button" class="btn sm" id="btnOverlayConceptNote">叠览笔记</button>
     <button type="button" class="btn sm" id="btnOpenConceptNote">全屏笔记</button>
     <button type="button" class="btn sm ghost" id="btnShowPathTo">学习路径</button>
     <button type="button" class="btn sm ghost" id="btnConceptLocalScope">局部 1 跳</button>
     ${
      this.effectiveTier === 'branch' && (node.note_count || 0) > 0
       ? `<button type="button" class="btn sm" id="btnToggleBranchNotes">${this.expandedTagIds.has(node.id) ? '收起下属笔记' : `展开下属笔记 (${node.note_count})`}</button>`
       : ''
     }
     ${
      this.layout === 'force' && this.collapsedSubjects && this.expandedSubjects.has(node.subject || '通用')
       ? `<button type="button" class="btn sm" id="btnCollapseNodeSubject">收起 ${esc(cleanGraphSubject(node.subject || '通用'))} 学科簇</button>`
       : ''
     }
    </div>
    <div class="divider"></div>
    <div class="row-between" style="margin-bottom:6px">
     <span class="tiny">挂载笔记 (${Array.isArray(node.linked_notes) ? node.linked_notes.length : node.note_path ? 1 : 0})</span>
     <button type="button" class="btn sm ghost" id="btnNewTaggedNote" title="新建一篇自动附带此知识 #Tag 的笔记">+ 新建此 Tag 笔记</button>
    </div>
    <div class="kw-drawer-note-list">
     ${(() => {
      const list = Array.isArray(node.linked_notes) && node.linked_notes.length
       ? node.linked_notes
       : node.note_path
       ? [{ path: node.note_path, title: node.note_path.split('/').pop().replace(/\.md$/i, '') }]
       : [];
      if (!list.length) return `<div class="tiny" style="margin-bottom:8px">尚未挂载笔记；在任意笔记顶部添加 #${esc(node.name)} 即可关联多篇笔记。</div>`;
      return list
       .map(
        (ln) => `<button type="button" class="kw-drawer-note-row" data-open-linked-note="${esc(ln.path)}" title="${esc(ln.path)}">
          <span class="kw-dn-title">${esc(ln.title || ln.path)}</span>
          <span class="tiny mono">打开 →</span>
         </button>`
       )
       .join('');
     })()}
    </div>
    ${(() => {
     const mls = Array.isArray(node.linked_lessons) ? node.linked_lessons : [];
     if (!mls.length) return '';
     return `<div class="divider"></div>
      <div class="row-between" style="margin-bottom:6px">
       <span class="tiny">关联网课 (${mls.length})</span>
      </div>
      <div class="kw-drawer-note-list">
       ${mls
        .map(
         (ml) => `<button type="button" class="kw-drawer-note-row" data-open-linked-lesson="${esc(ml.id)}" title="${esc(ml.title)}">
           <span class="kw-dn-title">${esc(ml.title)}${ml.progress_pct ? ` · ${ml.progress_pct}%` : ''}</span>
           <span class="tiny">听课 →</span>
          </button>`
        )
        .join('')}
      </div>`;
    })()}
    <div class="divider"></div>
    <div class="tiny" style="margin-bottom:6px">关联脉络 (${rels.length})</div>
    ${
     rels.length
      ? rels
        .map((l) => {
         const other = l.src === node.id ? l.b : l.a;
         const dir = l.src === node.id ? '→' : '←';
         return `<div style="display:flex;align-items:center;gap:6px;padding:4px 0;font-size:12.5px">
          <span class="chip">${esc(REL_LABEL[l.type] || l.type)}</span>
          <span class="mono tiny">${dir}</span>
          <span style="flex:1;cursor:pointer" data-jump-node="${other.id}"><b>${renderInlineMath(other.name || '')}</b></span>
          ${
           !l.confirmed
            ? `<button type="button" class="btn sm ghost" data-confirm-link="${l.id}" data-ok="1" title="确认 AI 关联">确认</button>
              <button type="button" class="btn sm ghost" data-confirm-link="${l.id}" data-ok="0" title="忽略">忽略</button>`
            : ''
          }
         </div>`;
        })
        .join('')
      : `<div class="tiny">暂无相连关系</div>`
    }
   </div>
  `;

  this._animateDrawerOpen(drawer, wasHidden, isMob);

  drawer.querySelector('#closeGraphDrawer').onclick = () => this._closeDrawer();
  drawer.querySelector('#btnStartTutorConcept').onclick = () => {
   this.app.switchView?.('chat');
   this.app.chat.createNewSession('tutor', `讲讲${node.name}，从我已经掌握的前置概念出发。`, `学习 · ${node.name}`);
  };
  drawer.querySelector('#btnJumpConceptSession')?.addEventListener('click', async (e) => {
   const sid = e.currentTarget.dataset.jumpSid;
   if (!sid) return;
   await this.app.switchView('chat');
   await this.app.chat.selectSession(sid);
   this.app.chat.jumpToLogicNodeDialogue?.(sid, { title: node.name, anchor_text: node.name });
  });
  drawer.querySelector('#btnOverlayConceptNote')?.addEventListener('click', () => {
   this.noteOverlayOpen = true;
   const chk = this.root.querySelector('#gNoteOverlayChk');
   if (chk) chk.checked = true;
   this.openNoteOverlay(node);
  });
  drawer.querySelector('#btnOpenConceptNote').onclick = () => {
   if (node.note_path) this.app.openNoteByPath(node.note_path);
   else this.app.openNoteByTitle(node.name);
  };
  drawer.querySelector('#btnDrawerSourceNote')?.addEventListener('click', () => {
   if (node.note_path) this.app.openNoteByPath(node.note_path);
  });
  drawer.querySelectorAll('[data-open-linked-note]').forEach((btn) => {
   btn.addEventListener('click', () => {
    const p = btn.dataset.openLinkedNote;
    if (p) this.app.openNoteByPath(p);
   });
  });
  drawer.querySelectorAll('[data-open-linked-lesson]').forEach((btn) => {
   btn.addEventListener('click', () => {
    const lid = btn.dataset.openLinkedLesson;
    if (lid) this.app?.switchView?.('media', lid);
   });
  });
  drawer.querySelector('#btnNewTaggedNote')?.addEventListener('click', async () => {
   const tagVal = node.subject && node.subject !== '通用' ? `${node.subject}/${node.name}` : node.name;
   try {
    const created = await api.post('/api/notes/create', {
     title: `${node.name} 笔记`,
     folder: node.subject && node.subject !== '通用' ? node.subject : '',
     body: `# ${node.name}\n\n`,
     frontmatter: { tags: [tagVal], subject: node.subject || '' },
    });
    toast(`已创建带 #${tagVal} 标签的笔记`, '✓');
    await this.reloadData();
    if (created?.path) this.app.openNoteByPath(created.path);
   } catch (e) {
    toast(e?.message || '新建标签笔记失败', '✕');
   }
  });
  const applyManualOverride = async ({ mastery, status = null, source = 'graph_drawer_button', reason = '', labelText = '' }) => {
   const prevSt = node.status;
   let res;
   try {
    res = await api.put(`/api/graph/concepts/${encodeURIComponent(node.id)}/mastery`, {
     mastery,
     ...(status ? { status } : {}),
     source,
     reason,
    });
   } catch (err) {
    toast(err.message || '保存掌握度失败，请检查网络连接', '✕');
    return;
   }
   const req = res?.mastery_requirements || {};
   node.status = res?.status || status || (mastery >= 0.8 ? 'mastered' : mastery > 0 ? 'learning' : 'new');
   node.mastery = res?.mastery !== undefined ? Number(res.mastery) : mastery;
   node.has_debt = Boolean(req.has_debt);
   node.decay_reason = String(req.decay_reason || '');
   node.manual_override_active = req.manual_override_active !== undefined ? Boolean(req.manual_override_active) : true;
   node.attribution_source = String(req.attribution_source || res?.attribution_source || source);
   this._syncRawNodeMastery(node);
   this.updateMasteryHud();
   if (this.viewMode === 'list') this.renderListView();
   this.requestRender();
   window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
   if (node.status === 'mastered' && prevSt !== 'mastered') {
    this._triggerNodeAchievement(node, 'mastered');
   } else {
    toast(labelText || `已手动调整 ${node.name} 掌握度为 ${Math.round(node.mastery * 100)}%`, '✓');
   }
   this.renderDrawer(node);
  };

  drawer.querySelector('#btnMarkConceptMastered')?.addEventListener('click', () => {
   applyManualOverride({
    mastery: 0.95,
    status: 'mastered',
    source: 'graph_drawer_button',
    reason: '用户点击标为学会',
    labelText: `你已手动标为掌握：${node.name}`,
   });
  });

  const sliderEl = drawer.querySelector('#graphMasterySlider');
  const sliderValEl = drawer.querySelector('#graphMasterySliderVal');
  sliderEl?.addEventListener('input', () => {
   if (sliderValEl) sliderValEl.textContent = `${sliderEl.value}%`;
  });
  sliderEl?.addEventListener('change', () => {
   const pctVal = Math.max(0, Math.min(100, Number(sliderEl.value || 0)));
   applyManualOverride({
    mastery: Number((pctVal / 100).toFixed(2)),
    status: null,
    source: 'graph_drawer_slider',
    reason: `用户通过滑块调整掌握度至 ${pctVal}%`,
    labelText: `已手动调节 ${node.name} 掌握度至 ${pctVal}%`,
   });
  });

  drawer.querySelectorAll('[data-set-node-st]').forEach((b) => {
   b.onclick = () => {
    const st = b.dataset.setNodeSt;
    const m = Number(b.dataset.setNodeM || 0);
    applyManualOverride({
     mastery: m,
     status: st,
     source: 'graph_drawer_button',
     reason: `用户手动设为${b.textContent.trim()}`,
     labelText: `已把 ${node.name} 标为：${b.textContent.trim()}`,
    });
   };
  });

  // 异步拉取双轨行为事件与错题回落归因（仅真实概念节点）
  if (!String(node.id || '').startsWith('note_')) {
   const targetId = node.id;
   api
    .get(`/api/graph/concepts/${encodeURIComponent(targetId)}/events`)
    .then((evData) => {
     if (this.selected?.id !== targetId) return;
     const req = evData?.mastery_requirements;
     if (!req) return;
     node.has_debt = Boolean(req.has_debt);
     node.decay_reason = String(req.decay_reason || '');
     node.manual_override_active = Boolean(req.manual_override_active);
     node.attribution_source = String(req.attribution_source || '');
     this._syncRawNodeMastery(node);
     const attrLbl = formatAttributionLabel(req.attribution_source, Boolean(req.has_debt), node.status);
     const badge = drawer.querySelector('#graphDrawerAttrBadge');
     if (badge) {
      badge.textContent = attrLbl;
      badge.className = `chip ${req.has_debt ? 'warn' : node.status === 'mastered' ? 'ok' : req.manual_override_active ? 'accent' : ''}`;
     }
     const box = drawer.querySelector('#graphMasteryAttribution');
     if (box) {
      const debtHTML = req.has_debt && req.decay_reason
       ? `<div class="kw-mastery-debt-box"><b>错题回落原因：</b>${esc(req.decay_reason)}</div>`
       : '';
      const evLine = `自动双证据：理解与测验 ${req.active_verified ? '已通过' : '待验证'} · 关联笔记 ${req.note_written ? '已沉淀' : '待补充'}`;
      const rawStage = String(req.behavior_stage || '').trim();
      const cleanStage = rawStage.replace(/[（(][^）)]*[）)]/g, '').trim();
      const stageRedundant =
       !cleanStage ||
       attrLbl.includes(cleanStage) ||
       (req.manual_override_active && node.status === 'mastered');
      const srcLine = `归因来源：${attrLbl}${stageRedundant ? '' : ` · ${cleanStage}`}`;
      box.innerHTML = `${debtHTML}<div class="tiny" style="color:var(--ink-2);line-height:1.55">${esc(srcLine)}<br>${esc(evLine)}</div>`;
     }
    })
    .catch(() => {});
  }
  drawer.querySelector('#btnNodeForgotCard')?.addEventListener('click', async () => {
   const draftItem = {
    kind: 'card',
    title: `复习概念：${node.name}`,
    payload: {
     front: `请用自己的话讲讲 ${node.name} 的核心定义、前置依赖与典型应用场景`,
     back: String(node.summary || '').trim(),
     ref_id: node.id,
     concept: node.name,
     source_note: node.note_path || '',
    },
    source_type: node.note_path ? 'note' : 'graph',
    source_ref: node.note_path || node.name,
   };
   try {
    await api.post('/api/learn/drafts', { items: [draftItem] });
    toast(`已为 ${node.name} 生成复习卡草稿，去练习的草稿箱确认即可入库`, '✓');
   } catch {
    try {
     const prev = JSON.parse(localStorage.getItem('kw_study_drafts_v1') || '[]');
     prev.unshift({ id: `ldr_${Date.now().toString(36)}`, status: 'pending', created: new Date().toISOString(), ...draftItem });
     localStorage.setItem('kw_study_drafts_v1', JSON.stringify(prev));
    } catch {}
    toast('已暂存至本机待确认复习卡草稿箱', '✓');
   }
  });
  drawer.querySelector('#btnShowPathTo').onclick = async () => {
   const res = await api.get(`/api/graph/path?target=${encodeURIComponent(node.id)}`);
   this.pathIds = (res.path || []).map((x) => x.id || x);
   this.requestRender();
   const names = this.pathIds.map((id) => this.byId.get(id)?.name || id);
   toast(`学习路径：${names.join(' → ')}`, '△');
  };
  drawer.querySelector('#btnConceptLocalScope')?.addEventListener('click', () => {
   this._focusLocalScope(node, Math.max(1, this.scopeHops || 1), 'both');
  });
  drawer.querySelector('#btnToggleBranchNotes')?.addEventListener('click', async () => {
   if (this.expandedTagIds.has(node.id)) this.expandedTagIds.delete(node.id);
   else this.expandedTagIds.add(node.id);
   await this._rebuildFromRaw({ animateEntrance: false, anchorNodeId: node.id });
   const refreshed = this.byId.get(node.id);
   if (refreshed) {
    this.selected = refreshed;
    this.renderDrawer(refreshed);
   }
  });
  drawer.querySelector('#btnCollapseNodeSubject')?.addEventListener('click', () => {
   const sb = node.subject || '通用';
   this.expandedSubjects.delete(sb);
   this._closeDrawer();
   this.updateMasteryHud();
   this.requestRender();
   toast(`已收起 ${cleanGraphSubject(sb)}`, '✓', 1800);
  });
  drawer.querySelectorAll('[data-jump-node]').forEach((el) => {
   el.onclick = () => {
    const target = this.byId.get(el.dataset.jumpNode);
    if (target) {
     this.selected = target;
     this._glideCameraTo(target.x, target.y, this.cam.k);
     this.renderDrawer(target);
    }
   };
  });
  drawer.querySelectorAll('[data-confirm-link]').forEach((btn) => {
   btn.onclick = async () => {
    const ok = btn.dataset.ok === '1';
    await api.put(`/api/graph/links/${btn.dataset.confirmLink}/confirm`, { ok });
    toast(ok ? '已确认知识关联' : '已移除候选关联', ok ? '✓' : '✕');
    await this.reloadData();
    this.selected = this.byId.get(node.id) || null;
    this.renderDrawer(this.selected);
   };
  });
 }

 async openNoteOverlay(node) {
  const overlay = this.root.querySelector('#graphNoteOverlay');
  if (!overlay || !node) return;
  const mySeq = (this._overlaySeq = (this._overlaySeq || 0) + 1);
  overlay.classList.remove('hidden');
  overlay.innerHTML = `<div class="gno-head"><b>${esc(node.name)}</b>${renderLoadingInlineHTML('正在载入关联笔记与资料…')}</div>`;
  let res;
  try {
   res = await api.get(`/api/graph/concepts/${encodeURIComponent(node.id)}/source`);
  } catch (e) {
   if (mySeq !== this._overlaySeq || !overlay.isConnected) return;
   overlay.innerHTML = `<div class="gno-head"><b>${esc(node.name)}</b><button type="button" class="icon-btn" id="btnCloseGno" aria-label="关闭叠览窗">${ICONS.close}</button></div><div class="gno-body tiny">${esc(e.message || '读取失败')}</div>`;
   overlay.querySelector('#btnCloseGno')?.addEventListener('click', () => { overlay.classList.add('hidden'); });
   return;
  }
  if (mySeq !== this._overlaySeq || !overlay.isConnected) return;
  this.overlayData = res.source || { kind: 'empty', title: node.name };
  this.overlayEditing = false;
  this.paintNoteOverlay(node);
 }

 paintNoteOverlay(node) {
  const overlay = this.root.querySelector('#graphNoteOverlay');
  if (!overlay || !this.overlayData) return;
  const src = this.overlayData;
  const kindBadge =
   src.kind === 'note'
    ? `<span class="chip ok">笔记库 · ${esc(src.path)}</span>`
    : src.kind === 'kb'
    ? `<span class="chip idea">知识库 · ${esc(src.kb_name || '参考资料')}</span>`
    : `<span class="chip">待撰写笔记</span>`;

  let bodyHTML = '';
  if (this.overlayEditing) {
   const initText =
    src.kind === 'note'
     ? src.content || src.body || ''
     : `# ${node.name}\n\n${node.summary ? `> ${node.summary}\n\n` : ''}## 核心要点\n\n`;
   bodyHTML = `
    <textarea class="textarea mono" id="gnoEditArea" rows="12" style="flex:1;min-height:220px;font-size:12.5px;line-height:1.65">${esc(initText)}</textarea>
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:10px">
     <button type="button" class="btn sm" id="btnGnoCancelEdit">取消</button>
     <button type="button" class="btn sm primary" id="btnGnoSaveNote">保存并更新脉络</button>
    </div>
   `;
  } else if (src.kind === 'note') {
   bodyHTML = `<div class="prose" style="font-size:13.5px">${renderMarkdown(src.body || src.content || '')}</div>`;
  } else if (src.kind === 'kb') {
   bodyHTML = `<div class="prose" style="font-size:13.5px">${renderMarkdown(src.body || '')}</div>`;
  } else {
   bodyHTML = `
    <div class="muted" style="font-size:13px;line-height:1.7">
     ${esc(src.summary || '该知识脉络节点尚未绑定个人 Markdown 笔记。你可以直接在此叠览层撰写，保存后会自动同步双向链接与章节子节点。')}
    </div>
    <div style="margin-top:12px">
     <button type="button" class="btn sm primary" id="btnGnoStartWrite">+ 在叠览层直接撰写笔记</button>
    </div>
   `;
  }

  overlay.innerHTML = `
   <div class="gno-head">
    <div style="min-width:0">
     <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
      <b style="font-size:14.5px">${esc(src.title || node.name)}</b>
      ${kindBadge}
     </div>
    </div>
    <div style="display:flex;gap:4px;align-items:center;flex:none">
     ${
      !this.overlayEditing && src.kind === 'note'
       ? `<button type="button" class="btn sm ghost" id="btnGnoEdit">编辑</button>
         <button type="button" class="btn sm ghost" id="btnGnoOpenFull">笔记 →</button>`
       : !this.overlayEditing && src.kind === 'kb'
       ? `<button type="button" class="btn sm ghost" id="btnGnoSaveKbToNote">转存为笔记</button>`
       : ''
     }
     <button type="button" class="icon-btn" id="btnCloseGno" title="关闭叠览窗" aria-label="关闭叠览窗" style="width:26px;height:26px">${ICONS.close}</button>
    </div>
   </div>
   <div class="gno-body">${bodyHTML}</div>
  `;

  overlay.querySelector('#btnCloseGno')?.addEventListener('click', () => {
   overlay.classList.add('hidden');
  });
  overlay.querySelector('#btnGnoEdit')?.addEventListener('click', () => {
   this.overlayEditing = true;
   this.paintNoteOverlay(node);
  });
  overlay.querySelector('#btnGnoStartWrite')?.addEventListener('click', () => {
   this.overlayEditing = true;
   this.paintNoteOverlay(node);
  });
  overlay.querySelector('#btnGnoCancelEdit')?.addEventListener('click', () => {
   this.overlayEditing = false;
   this.paintNoteOverlay(node);
  });
  overlay.querySelector('#btnGnoOpenFull')?.addEventListener('click', () => {
   if (src.path) this.app.openNoteByPath(src.path);
  });
  overlay.querySelector('#btnGnoSaveKbToNote')?.addEventListener('click', async () => {
   const folder = node.subject || this.app.defaultNoteFolder?.() || '知识库摘录';
   const created = await api.post('/api/notes/create', {
    title: node.name,
    folder,
    body: `# ${node.name}\n\n> 摘自参考知识库《${src.kb_name || ''}》\n\n${src.body || ''}`,
   });
   await api.put(`/api/graph/concepts/${encodeURIComponent(node.id)}`, { note_path: created.path }).catch(() => {});
   toast(`已转存为个人笔记：${created.path}`, '✓');
   await this.reloadData({ celebrateTarget: { id: node.id, name: node.name, note_path: created.path }, celebrateKind: 'note' });
   const updatedNode = this.byId.get(node.id) || node;
   await this.openNoteOverlay(updatedNode);
  });
  overlay.querySelector('#btnGnoSaveNote')?.addEventListener('click', async () => {
   const txt = overlay.querySelector('#gnoEditArea')?.value || '';
   let savedPath = src.path || '';
   if (src.kind === 'note' && src.path) {
    await api.put('/api/notes/write', { path: src.path, content: txt });
    toast(`已保存笔记并同步更新知识脉络`, '✓');
   } else {
    const folder = node.subject || this.app.defaultNoteFolder?.() || '学习笔记';
    const created = await api.post('/api/notes/create', {
     title: node.name,
     folder,
     body: txt,
    });
    savedPath = created.path || '';
    await api.put(`/api/graph/concepts/${encodeURIComponent(node.id)}`, { note_path: created.path }).catch(() => {});
    toast(`已新建节点笔记并连入知识脉络：${created.path}`, '✓');
   }
   await this.reloadData({ celebrateTarget: { id: node.id, name: node.name, note_path: savedPath }, celebrateKind: 'note' });
   const updatedNode = this.byId.get(node.id) || node;
   this.selected = updatedNode;
   await this.openNoteOverlay(updatedNode);
  });
 }

 _applyQuickSearch(q) {
  this.searchQuery = String(q || '');
  const inp = this.root?.querySelector('#gQuickSearchInp');
  if (inp) inp.value = this.searchQuery;
  this.root?.querySelector('#btnGraphClearSearch')?.classList.toggle('hidden', !this.searchQuery.trim());
  if (this.viewMode === 'list') this.renderListView();
  else this.requestRender();
 }

 _focusLocalScope(node, hops = 1, dir = 'both') {
  if (!node) return;
  this.selected = node;
  this.scopeHops = hops;
  this.scopeDir = dir;
  this.root?.querySelectorAll('#gScopeSeg button').forEach((x) => x.classList.toggle('on', Number(x.dataset.hops) === hops));
  this.root?.querySelectorAll('#gScopeDirSeg button').forEach((x) => x.classList.toggle('on', x.dataset.dir === dir));
  this.root?.querySelector('#gScopeDirRow')?.classList.toggle('hidden', hops === 0);
  this._persistPrefs();
  this._glideCameraTo(node.x, node.y, Math.max(this.cam.k, 0.9));
  this.requestRender();
  const dirTxt = dir === 'in' ? '仅入链' : dir === 'out' ? '仅出链' : '双向';
  toast(hops === 0 ? '已恢复全局视野' : `局部 ${hops} 跳 · ${dirTxt}（中心：${node.name}）`, '○');
 }

 async _createNoteFromUnresolved(node) {
  if (!node) return;
  const folder = node.folder_hint || (node.subject && node.subject !== '未分类' ? node.subject : '');
  try {
   const created = await api.post('/api/notes/create', {
    title: node.name,
    folder,
    body: `# ${node.name}\n\n`,
    frontmatter: folder ? { subject: folder.split('/')[0] } : {},
   });
   toast(`已创建笔记《${node.name}》并自动连通双链`, '✓');
   await this.reloadData({ celebrateTarget: { name: node.name, note_path: created?.path || '' }, celebrateKind: 'note' });
   if (created?.path) this.app.openNoteByPath(created.path);
  } catch (e) {
   toast(e?.message || '创建笔记失败', '✕');
  }
 }

 async _handleNodeDoubleActivate(nd) {
  if (!nd) return;
  if (nd.kind === 'note_leaf' && nd.note_path) {
   if (this.noteOverlayOpen) this.openNoteOverlay(nd);
   else this.app.openNoteByPath(nd.note_path);
   return;
  }
  if (nd.kind === 'unresolved') {
   await this._createNoteFromUnresolved(nd);
   return;
  }
  if (nd.kind === 'subject_hub') {
   const subjKey = normalizeSubjectLabel(nd.subject);
   if (this.collapsedHubSubjects.has(subjKey)) this.collapsedHubSubjects.delete(subjKey);
   else this.collapsedHubSubjects.add(subjKey);
   await this._rebuildFromRaw({ animateEntrance: false, anchorNodeId: nd.id });
   return;
  }
  if (this.effectiveTier === 'branch' && (nd.note_count || 0) > 0) {
   if (this.expandedTagIds.has(nd.id)) this.expandedTagIds.delete(nd.id);
   else this.expandedTagIds.add(nd.id);
   await this._rebuildFromRaw({ animateEntrance: false, anchorNodeId: nd.id });
   return;
  }
  if (nd.note_path) {
   this.app.openNoteByPath(nd.note_path);
  }
 }

 _closeContextMenu() {
  const menu = this.root?.querySelector('#graphContextMenu');
  if (menu) {
   menu.classList.add('hidden');
   menu.innerHTML = '';
  }
 }

 _openNodeContextMenu(nd, clientX, clientY) {
  const menu = this.root?.querySelector('#graphContextMenu');
  const stage = this.root?.querySelector('.graph-stage');
  if (!menu || !stage || !nd) return;
  const stR = stage.getBoundingClientRect();
  const items = [];
  if (nd.kind === 'subject_hub') {
   const subjKey = normalizeSubjectLabel(nd.subject);
   const isCol = this.collapsedHubSubjects.has(subjKey);
   items.push({ id: 'toggle_hub', label: isCol ? '展开该学科分支' : '折叠该学科分支' });
   items.push({ id: 'focus_subj', label: this.subjectFilter === subjKey ? '退出单学科聚焦' : '仅聚焦此学科' });
   items.push({ id: 'add_concept', label: '+ 在此学科新建概念' });
   items.push({ id: 'add_subj_note', label: '+ 在此学科新建笔记' });
  } else if (nd.kind === 'note_leaf') {
   items.push({ id: 'open_note', label: '全屏打开笔记' });
   items.push({ id: 'overlay_note', label: '浮窗叠览笔记' });
   items.push({ id: 'local_1', label: '设为局部中心 (1 跳)' });
   items.push({ id: 'local_in', label: '仅看入链来源' });
   items.push({ id: 'local_out', label: '仅看出链去向' });
  } else if (nd.kind === 'unresolved') {
   items.push({ id: 'create_ghost', label: '+ 一键创建该笔记' });
   items.push({ id: 'local_1', label: '查看引用来源 (1 跳)' });
  } else {
   if (this.effectiveTier === 'branch' && (nd.note_count || 0) > 0) {
    items.push({ id: 'toggle_branch_notes', label: this.expandedTagIds.has(nd.id) ? '收起下属笔记' : `展开下属笔记 (${nd.note_count})` });
   }
   items.push({ id: 'start_tutor', label: '开启 AI 导师讲解' });
   if (nd.note_path) items.push({ id: 'open_note', label: '查看关联笔记' });
   items.push({ id: 'open_drawer', label: '调整掌握度与详情' });
   items.push({ id: 'local_1', label: '设为局部中心 (1 跳)' });
   items.push({ id: 'local_in', label: '仅看前置与入链' });
   items.push({ id: 'local_out', label: '仅看延伸与出链' });
   items.push({ id: 'new_tag_note', label: '+ 新建此 Tag 笔记' });
   if (!nd.is_tag_branch && nd.id) {
    items.push({ id: 'delete_concept', label: '删除此概念' });
   }
  }
  if (this.scopeHops > 0) {
   items.push({ id: 'reset_global', label: '恢复全局视野' });
  }

  menu.innerHTML = `
   <div class="gctx-hd">${esc(nd.name || '')}</div>
   ${items.map((it) => `<button type="button" class="gctx-item" role="menuitem" data-gctx="${esc(it.id)}">${esc(it.label)}</button>`).join('')}
  `;
  menu.classList.remove('hidden');
  const mw = Math.min(220, menu.offsetWidth || 196);
  const mh = menu.offsetHeight || items.length * 34 + 34;
  const relX = Math.max(8, Math.min(stR.width - mw - 8, clientX - stR.left));
  const relY = Math.max(8, Math.min(stR.height - mh - 12, clientY - stR.top));
  menu.style.left = `${Math.round(relX)}px`;
  menu.style.top = `${Math.round(relY)}px`;

  menu.querySelectorAll('[data-gctx]').forEach((btn) => {
   btn.onclick = async () => {
    const act = btn.dataset.gctx;
    this._closeContextMenu();
    if (act === 'toggle_hub') {
     await this._handleNodeDoubleActivate(nd);
    } else if (act === 'focus_subj') {
     const subjKey = normalizeSubjectLabel(nd.subject);
     this._setSubjectFilter(this._matchesSubjectFilter(subjKey) && this.subjectFilter ? '' : subjKey);
    } else if (act === 'add_concept') {
     this.openAddConceptModal(normalizeSubjectLabel(nd.subject));
    } else if (act === 'add_subj_note') {
     const subjKey = normalizeSubjectLabel(nd.subject);
     try {
      const created = await api.post('/api/notes/create', {
       title: `${subjKey} 笔记`,
       folder: subjKey !== '未分类' ? subjKey : '',
       body: `# ${subjKey} 笔记\n\n`,
       frontmatter: { subject: subjKey !== '未分类' ? subjKey : '' },
      });
      await this.reloadData();
      if (created?.path) this.app.openNoteByPath(created.path);
     } catch (e) {
      toast(e?.message || '新建笔记失败', '✕');
     }
    } else if (act === 'open_note') {
     if (nd.note_path) this.app.openNoteByPath(nd.note_path);
    } else if (act === 'overlay_note') {
     this.noteOverlayOpen = true;
     this.openNoteOverlay(nd);
    } else if (act === 'create_ghost') {
     await this._createNoteFromUnresolved(nd);
    } else if (act === 'toggle_branch_notes') {
     await this._handleNodeDoubleActivate(nd);
    } else if (act === 'local_1') {
     this._focusLocalScope(nd, 1, 'both');
    } else if (act === 'local_in') {
     this._focusLocalScope(nd, Math.max(1, this.scopeHops || 1), 'in');
    } else if (act === 'local_out') {
     this._focusLocalScope(nd, Math.max(1, this.scopeHops || 1), 'out');
    } else if (act === 'reset_global') {
     this._focusLocalScope(nd, 0, 'both');
    } else if (act === 'new_tag_note') {
     const tagVal = nd.subject && nd.subject !== '未分类' ? `${nd.subject}/${nd.name}` : nd.name;
     try {
      const created = await api.post('/api/notes/create', {
       title: `${nd.name} 笔记`,
       folder: nd.subject && nd.subject !== '未分类' ? nd.subject : '',
       body: `# ${nd.name}\n\n`,
       frontmatter: { tags: [tagVal], subject: nd.subject || '' },
      });
      await this.reloadData();
      if (created?.path) this.app.openNoteByPath(created.path);
     } catch (e) {
      toast(e?.message || '新建标签笔记失败', '✕');
     }
    } else if (act === 'open_drawer') {
     this.selected = nd;
     this._computeTrunkBranch(nd);
     this.renderDrawer(nd);
    } else if (act === 'delete_concept') {
     openModal({
      title: '确认删除知识概念？',
      width: 400,
      bodyHTML: `<div class="tiny" style="line-height:1.65">将从知识网移除概念 <b>${esc(nd.name || '')}</b> 及其连边（不会删除已保存的笔记文件）。</div>`,
      footHTML: `<button type="button" class="btn ghost" id="btnCancelDelC">取消</button><button type="button" class="btn danger" id="btnConfirmDelC">确认删除</button>`,
      onMount: (mRoot, close) => {
       mRoot.querySelector('#btnCancelDelC').onclick = close;
       mRoot.querySelector('#btnConfirmDelC').onclick = async () => {
        try {
         await api.del(`/api/graph/concepts/${encodeURIComponent(nd.id)}`);
         close();
         if (this.selected?.id === nd.id) {
          this.selected = null;
          this.closeDrawer?.();
         }
         toast(`已删除概念“${nd.name || ''}”`, '✓');
         await this.reloadData();
        } catch (err) {
         toast(err?.message || '删除失败', '✕');
        }
       };
      },
     });
    } else if (act === 'start_tutor') {
     this.app.switchView?.('chat');
     this.app.chat.createNewSession('tutor', `讲讲${nd.name}，从我已经掌握的前置概念出发。`, `学习 · ${nd.name}`);
    }
   };
  });
 }

 _renderColorGroupsEditor() {
  const host = this.root?.querySelector('#gColorGroupsHost');
  if (!host) return;
  const isDark = document.documentElement.dataset.theme === 'dark';
  if (!this.colorGroups.length) {
   host.innerHTML = `<div class="tiny" style="color:var(--ink-3)">暂无规则；添加如 <code>tag:#微积分</code> 或 <code>path:数学/</code> 自动分组着色。</div>`;
   return;
  }
  host.innerHTML = this.colorGroups
   .map(
    (g, idx) => `<div class="kw-gdp-grp-row" data-grp-idx="${idx}">
     <input class="input kw-gdp-grp-inp" value="${esc(g.query || '')}" placeholder="如 tag:#微积分 / path:数学/" aria-label="色组查询规则">
     <div class="kw-gdp-swatches" role="radiogroup" aria-label="选择矿物墨色">
      ${MINERAL_GROUP_PALETTE.map(
       (p) => `<button type="button" class="kw-gdp-swatch ${g.colorKey === p.key ? 'on' : ''}" data-grp-col="${esc(p.key)}" title="${esc(p.label)}" aria-label="${esc(p.label)}"></button>`
      ).join('')}
     </div>
     <button type="button" class="icon-btn kw-gdp-grp-del" title="删除色组" aria-label="删除色组">${ICONS.close}</button>
    </div>`
   )
   .join('');

  host.querySelectorAll('.kw-gdp-grp-row').forEach((row) => {
   const idx = Number(row.dataset.grpIdx);
   const grp = this.colorGroups[idx];
   if (!grp) return;
   row.querySelector('.kw-gdp-grp-inp')?.addEventListener('input', (e) => {
    grp.query = String(e.target.value || '');
    delete grp._parsed;
    if (this.colorMode !== 'groups') {
     this.colorMode = 'groups';
     this.root?.querySelectorAll('#gColorSeg button').forEach((x) => x.classList.toggle('on', x.dataset.cm === 'groups'));
     this._syncGraphLegend();
    }
    this._persistPrefs();
    this.requestRender();
   });
   row.querySelectorAll('[data-grp-col]').forEach((sw) => {
    sw.onclick = () => {
     grp.colorKey = sw.dataset.grpCol || 'amber';
     if (this.colorMode !== 'groups') {
      this.colorMode = 'groups';
      this.root?.querySelectorAll('#gColorSeg button').forEach((x) => x.classList.toggle('on', x.dataset.cm === 'groups'));
      this._syncGraphLegend();
     }
     this._persistPrefs();
     this._renderColorGroupsEditor();
     this.requestRender();
    };
   });
   row.querySelector('.kw-gdp-grp-del')?.addEventListener('click', () => {
    this.colorGroups.splice(idx, 1);
    this._persistPrefs();
    this._renderColorGroupsEditor();
    this.requestRender();
   });
  });
 }

 _scheduleForceRecompute() {
  this._persistPrefs();
  if (this._forceDebounceTimer) clearTimeout(this._forceDebounceTimer);
  this._forceDebounceTimer = setTimeout(async () => {
   this._forceDebounceTimer = 0;
   if (this.viewMode !== 'graph') return;
   if (this.layout !== 'force') {
    this.layout = 'force';
    this._syncLayoutSegUi();
   }
   this._forceLayoutSig = '';
   await this.computeForceLayout({ morph: true });
   this._forceLayoutSig = this._currentGraphSig();
   this._syncRestLengths();
   this.requestRender();
  }, 150);
 }

 _formatTimelapseCounter() {
  const items = this._timelapse?.sortedItems || [];
  const total = items.length || (this._timelapse?.sortedIds?.length || 0);
  if (!total) return '0/0';
  const cur = Math.max(1, Math.min(total, Number(this._timelapse?.cursor || 1)));
  const item = items[cur - 1] || null;
  let dateStr = '';
  if (item?.created) {
   const m = String(item.created).match(/\d{4}-(\d{2}-\d{2})/);
   if (m) dateStr = m[1];
  }
  if (!dateStr && item?.ts && Number(item.ts) > 1000000000) {
   const dObj = new Date(Number(item.ts) > 1e12 ? Number(item.ts) : Number(item.ts) * 1000);
   if (!Number.isNaN(dObj.getTime())) {
    dateStr = `${String(dObj.getMonth() + 1).padStart(2, '0')}-${String(dObj.getDate()).padStart(2, '0')}`;
   }
  }
  return dateStr ? `${dateStr} · ${cur}/${total}` : `${cur}/${total}`;
 }

 _startTimelapse() {
  if (!this.nodes.length) {
   toast('当前画布暂无节点可回放', '!');
   return;
  }
  this._stopTimelapse(false);
  // 知识生长回放默认隐藏尚未创建的空虚占位节点，只回放真实学习概念与笔记节点
  const realNodes = this.nodes.filter((n) => n && n.kind !== 'unresolved' && n.nodeRole !== 'unresolved');
  const pool = realNodes.length ? realNodes : this.nodes;
  const orderedNodes = pool
   .slice()
   .sort((a, b) => (a.ts || 0) - (b.ts || 0) || (a.tier || 2) - (b.tier || 2) || String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN'));
  const ordered = orderedNodes.map((n) => n.id);
  const orderedItems = orderedNodes.map((n) => ({
   id: n.id,
   created: n.created || n.updated || '',
   ts: n.ts || 0,
   name: n.name || '',
  }));
  const reduced = this._isReducedMotion();
  this._timelapse = {
   active: true,
   playing: !reduced,
   cursor: reduced ? ordered.length : 1,
   speed: 1,
   sortedIds: ordered,
   sortedItems: orderedItems,
   timer: 0,
  };
  this.root?.querySelector('#btnGraphHudTimelapse')?.classList.add('on');
  this.root?.querySelector('#btnGraphMobTimelapse')?.classList.add('on');
  const bar = this.root?.querySelector('#graphTimelapseBar');
  const scrub = this.root?.querySelector('#gTlScrubber');
  const cnt = this.root?.querySelector('#gTlCounter');
  const btnPP = this.root?.querySelector('#btnTlPlayPause');
  const btnSpd = this.root?.querySelector('#btnTlSpeed');
  if (bar) {
   bar.classList.remove('hidden');
   bar.classList.remove('kw-tab-enter');
   void bar.offsetWidth;
   bar.classList.add('kw-tab-enter');
  }
  if (scrub) {
   scrub.min = '1';
   scrub.max = String(ordered.length);
   scrub.value = String(this._timelapse.cursor);
   syncRangeTrack(scrub);
  }
  if (cnt) cnt.textContent = this._formatTimelapseCounter();
  if (btnPP) btnPP.textContent = this._timelapse.playing ? '暂停' : '继续';
  if (btnSpd) btnSpd.textContent = '1×';
  if (this.displayPanelOpen) {
   if (typeof this._setDispOpen === 'function') {
    this._setDispOpen(false);
   } else {
    this.displayPanelOpen = false;
    this.root?.querySelector('#graphDisplayPanel')?.classList.add('hidden');
    this.root?.querySelector('#graphDisplayBackdrop')?.classList.add('hidden');
    this.root?.querySelector('#btnGraphDisplayToggle')?.classList.remove('on');
    this.root?.querySelector('#btnGraphMobFilter')?.classList.remove('on');
   }
  }
  if (this._timelapse.playing) {
   this._runTimelapseTick();
  }
  this.requestRender();
 }

 _runTimelapseTick() {
  if (this._timelapse.timer) clearInterval(this._timelapse.timer);
  const stepMs = Math.max(90, Math.round(320 / (this._timelapse.speed || 1)));
  this._timelapse.timer = setInterval(() => {
   if (!this._timelapse.active || !this._timelapse.playing) {
    clearInterval(this._timelapse.timer);
    this._timelapse.timer = 0;
    return;
   }
   const total = this._timelapse.sortedIds.length;
   if (this._timelapse.cursor >= total) {
    this._timelapse.playing = false;
    clearInterval(this._timelapse.timer);
    this._timelapse.timer = 0;
    const btnPP = this.root?.querySelector('#btnTlPlayPause');
    if (btnPP) btnPP.textContent = '重播';
    return;
   }
   this._timelapse.cursor += 1;
   const scrub = this.root?.querySelector('#gTlScrubber');
   const cnt = this.root?.querySelector('#gTlCounter');
   if (scrub) {
    scrub.value = String(this._timelapse.cursor);
    syncRangeTrack(scrub);
   }
   if (cnt) cnt.textContent = this._formatTimelapseCounter();
   this.requestRender();
  }, stepMs);
 }

 _stopTimelapse(rerender = true) {
  if (this._timelapse?.timer) {
   clearInterval(this._timelapse.timer);
   this._timelapse.timer = 0;
  }
  this._timelapse = { active: false, playing: false, cursor: 0, speed: 1, sortedIds: [], sortedItems: [], timer: 0 };
  this.root?.querySelector('#graphTimelapseBar')?.classList.add('hidden');
  this.root?.querySelector('#btnGraphHudTimelapse')?.classList.remove('on');
  this.root?.querySelector('#btnGraphMobTimelapse')?.classList.remove('on');
  if (rerender) this.requestRender();
 }

 openAddConceptModal(defaultSubject = '核心主线') {
  openModal({
   title: '+ 新建知识概念节点',
   width: 440,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div>
      <div class="tiny" style="margin-bottom:4px">概念名称 *</div>
      <input class="input" id="gcName" placeholder="例如：中断向量表 / 傅里叶变换">
     </div>
     <div>
      <div class="tiny" style="margin-bottom:4px">所属学科 / 领域</div>
      <input class="input" id="gcSubj" value="${esc(defaultSubject || '核心主线')}" placeholder="例如：嵌入式 / 数学 / 计算机">
     </div>
     <div>
      <div class="tiny" style="margin-bottom:4px">一句话核心直觉（可选）</div>
      <input class="input" id="gcSum" placeholder="简述该概念解决什么问题">
     </div>
    </div>
   `,
   footHTML: `<button type="button" class="btn primary" id="btnConfirmAddConcept">创建节点 →</button>`,
   onMount: (mRoot, close) => {
    const inp = mRoot.querySelector('#gcName');
    inp.focus();
    mRoot.querySelector('#btnConfirmAddConcept').onclick = async () => {
     const name = inp.value.trim();
     if (!name) return;
     const subject = mRoot.querySelector('#gcSubj').value.trim() || '未分类';
     const summary = mRoot.querySelector('#gcSum').value.trim();
     const created = await api.post('/api/graph/concepts', { name, subject, summary, status: 'learning' });
     close();
     await this.reloadData({ celebrateTarget: { id: created?.id, name }, celebrateKind: 'unlock' });
     window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
    };
   },
  });
 }

 bindEvents() {
  const cv = this.root.querySelector('#graphCanvas');
  const getCanvasPos = (e) => {
   const r = cv.getBoundingClientRect();
   return [e.clientX - r.left, e.clientY - r.top];
  };
  const toWorld = (sx, sy) => [
   (sx - cv.clientWidth / 2) / this.cam.k + this.cam.x,
   (sy - cv.clientHeight / 2) / this.cam.k + this.cam.y,
  ];
  const hitNode = (sx, sy, isTouch = false) => {
   const [wx, wy] = toWorld(sx, sy);
   const pad = (isTouch ? 22 : 11) / this.cam.k;
   const vis = this._lastVisibleIds;
   const w = this._lastCanvasW || cv.clientWidth || 1024;
   let bestCircle = null;
   let bestDist = Infinity;
   let labelHit = null;
   for (let i = this.nodes.length - 1; i >= 0; i--) {
    const n = this.nodes[i];
    if (vis && !vis.has(n.id)) continue;
    const nScale = Math.max(0.65, Math.min(1.6, Number(this.nodeScale || 1.0)));
    const isFoldedHub =
     this.layout === 'force' &&
     this.collapsedSubjects &&
     !this.onlyIsolated &&
     this.scopeHops === 0 &&
     !this.searchQuery &&
     (n.kind === 'subject_hub' || n._isSubjectHub) &&
     !this.expandedSubjects.has(n.subject || '未分类') &&
     (n._subjectTotal || 0) > 1;
    const hitR = isFoldedHub
     ? ((w <= 560
        ? Math.max(11, Math.min(22, 8 + Math.sqrt(n._subjectTotal || 1) * 1.4))
        : Math.max(13, Math.min(31, 9 + Math.sqrt(n._subjectTotal || 1) * 3.1))) * nScale) / this.cam.k
     : n.kind === 'subject_hub'
     ? (Math.max(12.5, Math.min(26, (n.r * 0.88 + 2.4) * this.cam.k)) * nScale) / this.cam.k
     : n.r * nScale;
    const dist = Math.hypot(n.x - wx, n.y - wy);
    if (dist <= hitR + pad && dist < bestDist) {
     bestDist = dist;
     bestCircle = n;
    }
    if (!labelHit && Array.isArray(n._labelHitRect)) {
     const [lx0, ly0, lx1, ly1] = n._labelHitRect;
     if (sx >= lx0 && sx <= lx1 && sy >= ly0 && sy <= ly1) {
      labelHit = n;
     }
    }
   }
   return bestCircle || labelHit;
  };

  const pointers = new Map();
  let pinchDist0 = 0;
  let pinchK0 = this.cam.k;
  let drag = null;

  cv.addEventListener('pointerdown', (e) => {
   if (e.button === 2) return;
   e.preventDefault();
   this._closeContextMenu();
   // 主触点重新按下时清理任何历史残留指针，彻底杜绝丢包后永久锁死在双指模式
   if (e.isPrimary && pointers.size > 0) {
    pointers.clear();
    pinchDist0 = 0;
   }
   const [sx, sy] = getCanvasPos(e);
   try { cv.setPointerCapture?.(e.pointerId); } catch {}
   pointers.set(e.pointerId, { x: sx, y: sy });
   if (pointers.size === 2) {
    if (this._longPressTimer) { clearTimeout(this._longPressTimer); this._longPressTimer = 0; }
    const pts = Array.from(pointers.values());
    pinchDist0 = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
    pinchK0 = this.cam.k;
    drag = null;
    return;
   }
   const nd = hitNode(sx, sy, e.pointerType === 'touch');
   const [wx0, wy0] = toWorld(sx, sy);
   // 轻点/轻触绝不提前唤醒物理引擎或把节点瞬间拉到指尖，仅在位移超过拖拽阈值后才激活平滑牵引
   drag = {
    nd,
    sx,
    sy,
    cx: this.cam.x,
    cy: this.cam.y,
    grabOffX: nd ? nd.x - wx0 : 0,
    grabOffY: nd ? nd.y - wy0 : 0,
    dragThresh: e.pointerType === 'touch' ? 13 : 5,
    moved: false,
    dragActive: false,
    longPressed: false,
   };
   if (nd && e.pointerType === 'touch') {
    const cx0 = e.clientX;
    const cy0 = e.clientY;
    if (this._longPressTimer) clearTimeout(this._longPressTimer);
    this._longPressTimer = setTimeout(() => {
     this._longPressTimer = 0;
     if (drag && !drag.moved && drag.nd === nd) {
      drag.longPressed = true;
      this.draggingNode = null;
      this._openNodeContextMenu(nd, cx0, cy0);
     }
    }, 520);
   }
   cv.style.cursor = nd ? 'pointer' : 'grabbing';
  });
  cv.addEventListener('contextmenu', (e) => {
   e.preventDefault();
   const [sx, sy] = getCanvasPos(e);
   const nd = hitNode(sx, sy, false);
   if (nd) {
    this.selected = nd;
    this._openNodeContextMenu(nd, e.clientX, e.clientY);
    this.requestRender();
   } else {
    this._closeContextMenu();
   }
  });
  cv.addEventListener('dblclick', (e) => {
   const [sx, sy] = getCanvasPos(e);
   const nd = hitNode(sx, sy, false);
   if (nd) {
    e.preventDefault();
    this._handleNodeDoubleActivate(nd);
   }
  });
  cv.addEventListener('pointermove', (e) => {
   const [sx, sy] = getCanvasPos(e);
   if (pointers.has(e.pointerId)) {
    pointers.set(e.pointerId, { x: sx, y: sy });
   }
   if (pointers.size === 2 && pinchDist0 > 0) {
    const pts = Array.from(pointers.values());
    const d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
    const nk = Math.max(this._minZoom(), Math.min(3.2, pinchK0 * (d / pinchDist0)));
    this._markInteracting();
    this._glideCameraTo(this.cam.x, this.cam.y, nk, { immediate: true });
    return;
   }
   if (drag) {
    const dx = sx - drag.sx;
    const dy = sy - drag.sy;
    const moveDist = Math.hypot(dx, dy);
    if (!drag.moved) {
     if (moveDist <= (drag.dragThresh || 5)) return;
     drag.moved = true;
     if (this._longPressTimer) { clearTimeout(this._longPressTimer); this._longPressTimer = 0; }
    }
    this._markInteracting();
    if (drag.nd) {
     if (!drag.dragActive) {
      drag.dragActive = true;
      this.morphAlpha = 0;
      this.draggingNode = drag.nd;
      this._coupledWeights = this._buildCouplingWeights(drag.nd);
      this._syncRestLengths();
      this.simAlpha = 0.45;
      cv.style.cursor = 'grabbing';
     }
     const [wx, wy] = toWorld(sx, sy);
     const nx = wx + drag.grabOffX;
     const ny = wy + drag.grabOffY;
     const ddx = nx - drag.nd.x;
     const ddy = ny - drag.nd.y;
     drag.nd.x = nx;
     drag.nd.y = ny;
     drag.nd.tx = nx;
     drag.nd.ty = ny;
     drag.nd.vx = 0;
     drag.nd.vy = 0;
     this.simAlpha = Math.max(this.simAlpha, 0.42);
     // 同步柔顺牵移关联邻居的均衡锚点，使拉动子图呈现自然的弹性跟随并在松手后顺滑落位
     this._coupledWeights.forEach((w, id) => {
      if (id === drag.nd.id) return;
      const nb = this.byId.get(id);
      if (nb) {
       const follow = w > 0.8 ? 0.36 : 0.14;
       nb.tx = (nb.tx ?? nb.x) + ddx * follow;
       nb.ty = (nb.ty ?? nb.y) + ddy * follow;
      }
     });
     this.requestRender();
    } else {
     const nx = drag.cx - dx / this.cam.k;
     const ny = drag.cy - dy / this.cam.k;
     this._glideCameraTo(nx, ny, this.cam.k, { immediate: true });
    }
   } else if (e.pointerType !== 'touch') {
    this._pointerScreen = { x: sx, y: sy, inside: true };
    this._pendingHoverPos = [sx, sy];
    if (!this._hoverRaf) {
     this._hoverRaf = requestAnimationFrame(() => {
      this._hoverRaf = 0;
      const pos = this._pendingHoverPos;
      if (!pos || !cv.isConnected) return;
      const nextHover = hitNode(pos[0], pos[1]);
      const hoverChanged = nextHover !== this.hover;
      this.hover = nextHover;
      cv.style.cursor = this.hover ? 'pointer' : 'grab';
      const motion = Number(document.documentElement.dataset.motion ?? 2);
      if (hoverChanged || (this.gridMode === 'dots' && motion >= 3 && this.nodes.length <= 260)) {
       this.requestRender();
      }
     });
    }
   }
  });
  cv.addEventListener('pointerleave', () => {
   this._pointerScreen.inside = false;
   if (this.hover) {
    this.hover = null;
    this.requestRender();
   }
  });
  cv.addEventListener('lostpointercapture', (e) => {
   pointers.delete(e.pointerId);
   if (pointers.size < 2) pinchDist0 = 0;
  });
  const endPtr = (e) => {
   if (this._longPressTimer) { clearTimeout(this._longPressTimer); this._longPressTimer = 0; }
   const isCancel = e.type === 'pointercancel';
   pointers.delete(e.pointerId);
   if (pointers.size < 2) pinchDist0 = 0;
   if (!isCancel && drag && !drag.moved && !drag.longPressed && pointers.size === 0) {
    const nd = drag.nd;
    if (nd && e.pointerType === 'touch') {
     const nowT = Date.now();
     if (this._lastTapInfo.id === nd.id && nowT - this._lastTapInfo.ts < 340) {
      this._lastTapInfo = { id: '', ts: 0 };
      this.draggingNode = null;
      drag = null;
      this._handleNodeDoubleActivate(nd);
      return;
     }
     this._lastTapInfo = { id: nd.id, ts: nowT };
    }
    const subjKey = nd?.subject || '未分类';
    const canToggleCluster =
     nd &&
     this.layout === 'force' &&
     this.collapsedSubjects &&
     !this.onlyIsolated &&
     this.scopeHops === 0 &&
     !this.searchQuery &&
     (nd.kind === 'subject_hub' || nd._isSubjectHub) &&
     (nd._subjectTotal || 0) > 1;
    if (canToggleCluster && !this.expandedSubjects.has(subjKey)) {
     this.expandedSubjects.add(subjKey);
     this.updateMasteryHud();
     this.requestRender();
     toast(`已展开 ${cleanGraphSubject(subjKey)}（${nd._subjectTotal} 个节点，再点中心节点或上方按钮可收起）`, '○', 2400);
    } else if (canToggleCluster && this.expandedSubjects.has(subjKey)) {
     this.expandedSubjects.delete(subjKey);
     if (this.selected?.subject === nd.subject) this._closeDrawer();
     this.updateMasteryHud();
     this.requestRender();
     toast(`已收起 ${cleanGraphSubject(subjKey)}`, '✓', 1800);
    } else {
     const [sxUp, syUp] = getCanvasPos(e);
     const r = cv.getBoundingClientRect();
     this._drawerOrigin = nd ? { x: r.left + sxUp, y: r.top + syUp } : null;
     this.selected = nd;
     this.pathIds = [];
     this._computeTrunkBranch(nd);
     this.renderDrawer(this.selected);
     this.requestRender();
    }
   }
   if (pointers.size === 0) {
    this.draggingNode = null;
    drag = null;
    cv.style.cursor = this.hover ? 'pointer' : 'grab';
    this.requestRender();
   }
  };
  cv.addEventListener('pointerup', endPtr);
  cv.addEventListener('pointercancel', endPtr);
  cv.addEventListener(
   'wheel',
   (e) => {
    e.preventDefault();
    this._markInteracting();
    const [sx, sy] = getCanvasPos(e);
    const [wxBefore, wyBefore] = toWorld(sx, sy);
    const factor = Math.exp(-e.deltaY * 0.0014);
    const nk = Math.max(this._minZoom(), Math.min(3.2, this.cam.k * factor));
    const nx = wxBefore - (sx - cv.clientWidth / 2) / nk;
    const ny = wyBefore - (sy - cv.clientHeight / 2) / nk;
    this._glideCameraTo(nx, ny, nk, { immediate: true });
   },
   { passive: false }
  );

  this.root.querySelector('#btnGraphZoomIn')?.addEventListener('click', () => {
   this._glideCameraTo(this.camTarget.x || this.cam.x, this.camTarget.y || this.cam.y, Math.min(3.2, this.cam.k * 1.28));
  });
  this.root.querySelector('#btnGraphZoomOut')?.addEventListener('click', () => {
   this._glideCameraTo(this.camTarget.x || this.cam.x, this.camTarget.y || this.cam.y, Math.max(this._minZoom(), this.cam.k / 1.28));
  });
  this.root.querySelector('#btnGraphZoomFit')?.addEventListener('click', () => this.fitCamera());
  const dispPanel = this.root.querySelector('#graphDisplayPanel');
  const dispBackdrop = this.root.querySelector('#graphDisplayBackdrop');
  const dispBtn = this.root.querySelector('#btnGraphDisplayToggle');
  const mobFilterBtn = this.root.querySelector('#btnGraphMobFilter');
  let dispCloseTimer = 0;
  const setDispOpen = (open) => {
   const nextOpen = Boolean(open);
   this.displayPanelOpen = nextOpen;
   dispBtn?.classList.toggle('on', nextOpen);
   mobFilterBtn?.classList.toggle('on', nextOpen);
   if (!dispPanel) return;
   clearTimeout(dispCloseTimer);
   const isMobDisp = (window.innerWidth || 1280) <= 860;
   if (nextOpen) {
    dispPanel.classList.remove('is-closing', 'hidden');
    if (dispBackdrop) {
     if (isMobDisp) {
      dispBackdrop.classList.remove('is-closing', 'hidden');
     } else {
      dispBackdrop.classList.add('hidden');
     }
    }
    if (!isMobDisp) {
     dispPanel.style.removeProperty('top');
     dispPanel.style.removeProperty('max-height');
    }
    requestAnimationFrame(() => {
     dispPanel.querySelectorAll('.seg').forEach((s) => s._kwSyncGlide?.(false));
    });
   } else if (!dispPanel.classList.contains('hidden')) {
    if (isReducedMotion()) {
     dispPanel.classList.remove('is-closing');
     dispPanel.classList.add('hidden');
     dispBackdrop?.classList.remove('is-closing');
     dispBackdrop?.classList.add('hidden');
    } else {
     dispPanel.classList.add('is-closing');
     if (dispBackdrop && !dispBackdrop.classList.contains('hidden')) {
      dispBackdrop.classList.add('is-closing');
     }
     dispCloseTimer = setTimeout(() => {
      if (!this.displayPanelOpen) {
       dispPanel.classList.remove('is-closing');
       dispPanel.classList.add('hidden');
       dispBackdrop?.classList.remove('is-closing');
       dispBackdrop?.classList.add('hidden');
      }
     }, scaledMs(isMobDisp ? 250 : 170));
    }
   }
  };
  this._setDispOpen = setDispOpen;
  let dispBdDown = false;
  dispBackdrop?.addEventListener('pointerdown', (e) => {
   if (e.target === dispBackdrop) dispBdDown = true;
  });
  dispBackdrop?.addEventListener('pointerup', (e) => {
   if (dispBdDown && e.target === dispBackdrop) {
    dispBdDown = false;
    setDispOpen(false);
   }
  });
  dispBackdrop?.addEventListener('pointercancel', () => { dispBdDown = false; });
  this.root.querySelectorAll('#gPerspectiveSeg, #gLayoutSeg, #gPerspectiveDockMob, #gPerspectiveSegMob, #gLayoutSegMob, #gTierSeg, #gScopeSeg, #gScopeDirSeg, #gColorSeg, #gGridSeg').forEach((seg) => {
   attachFluidSegSlider(seg);
  });
  dispBtn?.addEventListener('click', (e) => {
   e.stopPropagation();
   setDispOpen(!this.displayPanelOpen);
  });
  mobFilterBtn?.addEventListener('click', (e) => {
   e.stopPropagation();
   setDispOpen(!this.displayPanelOpen);
  });
  this.root.querySelector('#btnGraphDispCloseMob')?.addEventListener('click', () => setDispOpen(false));
  this.root.querySelector('#gQuickSearchInpMob')?.addEventListener('input', (e) => {
   const deskInp = this.root.querySelector('#gQuickSearchInp');
   if (deskInp) {
    deskInp.value = e.target.value;
    deskInp.dispatchEvent(new Event('input', { bubbles: true }));
   } else {
    this._applyQuickSearch(e.target.value);
   }
  });
  this.root.querySelector('#btnGraphMobListToggle')?.addEventListener('click', () => {
   const targetMode = this.viewMode === 'list' ? (this.layout || 'force') : 'list';
   this.root.querySelector(`#gLayoutSeg [data-l="${targetMode}"]`)?.click();
   const b = this.root.querySelector('#btnGraphMobListToggle');
   if (b) {
    b.classList.toggle('on', this.viewMode === 'list');
    b.innerHTML = this.viewMode === 'list' ? ICONS.navGraph : ICONS.listTree;
   }
  });
  this.root.querySelector('#gPerspectiveSegMob')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-persp]');
   if (!b) return;
   this.root.querySelector(`#gPerspectiveSeg [data-persp="${b.dataset.persp}"]`)?.click();
  });
  this.root.querySelector('#gPerspectiveDockMob')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-persp]');
   if (!b) return;
   this.root.querySelector(`#gPerspectiveSeg [data-persp="${b.dataset.persp}"]`)?.click();
  });
  this.root.querySelector('#gLayoutSegMob')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-l]');
   if (!b) return;
   this.root.querySelector(`#gLayoutSeg [data-l="${b.dataset.l}"]`)?.click();
   this.root.querySelectorAll('#gLayoutSegMob [data-l]').forEach((x) => x.classList.toggle('on', x === b));
   setDispOpen(false);
  });
  this.root.querySelector('#btnGraphMobSubjPick')?.addEventListener('click', (e) => {
   const btn = e.currentTarget;
   const groups = this._subjectGroups || [];
   const totalNodes = groups.reduce((acc, g) => acc + (g.count || 0), 0);
   const opts = [
    { value: '', label: '全部学科', badge: String(totalNodes || this.nodes.length) },
    ...groups.map((g) => ({
     value: g.value,
     label: g.displayName,
     badge: String(g.count),
    })),
   ];
   openPopover(
    btn,
    opts,
    this.subjectFilter || '',
    (val) => {
     this._setSubjectFilter(val);
     setDispOpen(false);
    },
    { headerTitle: '按学科筛选', width: 256, compact: true }
   );
  });
  this.root.querySelector('#btnGraphMobAddConcept')?.addEventListener('click', () => {
   setDispOpen(false);
   this.root.querySelector('#btnAddConcept')?.click();
  });
  this.root.querySelector('#btnGraphMobFit')?.addEventListener('click', () => {
   setDispOpen(false);
   this.fitCamera();
  });
  this.root.querySelector('#btnGraphMobRefresh')?.addEventListener('click', async () => {
   setDispOpen(false);
   await this.reloadData();
   this.fitCamera();
   toast(`已刷新知识网（${this.nodes.length} 个节点）`, '✓', 1800);
  });
  const legendBox = this.root.querySelector('#graphLegendBox');
  const legendBtn = this.root.querySelector('#btnGraphLegendToggle');
  const legendChev = legendBtn?.querySelector('.kw-fold-chev');
  let legendCloseTimer = 0;
  const setLegendOpen = (nextOpen) => {
   if (!legendBox) return;
   clearTimeout(legendCloseTimer);
   legendBtn?.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
   legendChev?.classList.toggle('is-open', nextOpen);
   if (nextOpen) {
    legendBox.classList.remove('is-closing');
    legendBox.classList.add('is-open');
   } else if (legendBox.classList.contains('is-open')) {
    if (isReducedMotion()) {
     legendBox.classList.remove('is-open', 'is-closing');
    } else {
     legendBox.classList.add('is-closing');
     legendCloseTimer = setTimeout(() => {
      legendBox.classList.remove('is-open', 'is-closing');
     }, scaledMs(170));
    }
   }
  };
  legendBtn?.addEventListener('click', (e) => {
   e.stopPropagation();
   const curOpen = legendBox?.classList.contains('is-open') && !legendBox?.classList.contains('is-closing');
   setLegendOpen(!curOpen);
  });
  cv.addEventListener('pointerdown', () => {
   if (this.displayPanelOpen) {
    setDispOpen(false);
   }
   if (legendBox?.classList.contains('is-open')) {
    setLegendOpen(false);
   }
  });
  this.root.querySelector('#btnGraphMoreMenu')?.addEventListener('click', (e) => {
   openPopover(
    e.currentTarget,
    [
     { value: 'refresh', icon: ICONS.refresh, label: '刷新知识网视图', sub: '重新载入最新概念节点与布局' },
     { value: 'pairs', icon: ICONS.modeFeynman, label: '易混概念成对辨析', sub: '挑出相近易混淆的知识点两两对比边界' },
     { value: 'curate', icon: ICONS.sparkles, label: 'AI 整理知识网（提案入草稿箱）', sub: '自动查重合并标签、补充遗漏关联并校验无循环依赖' },
     { value: 'health', icon: ICONS.tune, label: '图谱健康体检', sub: '检查未创建双链、孤立节点、前置环路与近似重复标签' },
     { value: 'sync', icon: ICONS.refresh, label: '同步带标签笔记并清理失效项', sub: '同步全部 #标签 笔记并回收已删笔记残留节点' },
     { value: 'pyramid', icon: ICONS.navLearn, label: '更新分层摘要', sub: '重新计算学科聚类与主题概括' },
     { value: 'fit', icon: ICONS.expandWin, label: '适应画布视野', sub: '缩放并居中显示当前全部节点' },
    ],
    null,
    async (act) => {
     if (act === 'refresh') {
      await this.reloadData();
      this.fitCamera();
      toast(`已刷新知识网（${this.nodes.length} 个节点）`, '✓', 1800);
     } else if (act === 'pairs') this.openConfusablePairsModal();
     else if (act === 'curate') await this.openCurateGraphModal();
     else if (act === 'health') await this.openGraphHealthModal();
     else if (act === 'sync') this.root.querySelector('#btnSyncGraphSources')?.click();
     else if (act === 'pyramid') this.root.querySelector('#btnBuildPyramid')?.click();
     else if (act === 'fit') this.fitCamera();
    },
    { headerTitle: '知识脉络工具', width: 280, maxHeight: 460 }
   );
  });

  const drawerBackdrop = this.root.querySelector('#graphDrawerBackdrop');
  let drawerBdDown = false;
  drawerBackdrop?.addEventListener('pointerdown', (e) => {
   if (e.target === drawerBackdrop) drawerBdDown = true;
  });
  drawerBackdrop?.addEventListener('pointerup', (e) => {
   if (drawerBdDown && e.target === drawerBackdrop && performance.now() - (this._drawerOpenedAt || 0) > 120) {
    drawerBdDown = false;
    this._closeDrawer();
   } else {
    drawerBdDown = false;
   }
  });
  drawerBackdrop?.addEventListener('pointercancel', () => { drawerBdDown = false; });
  if (this._escHandler) window.removeEventListener('keydown', this._escHandler);
  this._escHandler = (e) => {
   if (e.key !== 'Escape' || !this.root?.classList.contains('active')) return;
   const ctxM = this.root.querySelector('#graphContextMenu');
   if (ctxM && !ctxM.classList.contains('hidden')) {
    this._closeContextMenu();
    return;
   }
   if (this._timelapse?.active) {
    this._stopTimelapse(true);
    return;
   }
   if (this.displayPanelOpen) {
    setDispOpen(false);
    return;
   }
   if (this.selected) {
    this._closeDrawer();
   }
  };
  window.addEventListener('keydown', this._escHandler);

  this.root.querySelector('#gLayoutSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-l]');
   if (!b) return;
   const target = b.dataset.l;
   const listLayer = this.root.querySelector('#graphListLayer');
   const zoomEl = this.root.querySelector('.graph-zoom-ctrl');
   const legendEl = this.root.querySelector('.graph-legend-box');
   if (target === 'list') {
    this.viewMode = 'list';
    listLayer?.classList.remove('hidden');
    zoomEl?.classList.add('hidden');
    legendEl?.classList.add('hidden');
    this._syncLayoutSegUi();
    this.renderListView();
   } else {
    this.viewMode = 'graph';
    listLayer?.classList.add('hidden');
    zoomEl?.classList.remove('hidden');
    legendEl?.classList.remove('hidden');
    this.applyLayout(target);
    this._syncLayoutSegUi();
    this._persistPrefs();
   }
  });
  this.root.querySelector('#gGridSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-gm]');
   if (!b) return;
   this.gridMode = b.dataset.gm || 'dots';
   this.root.querySelectorAll('#gGridSeg button').forEach((x) => x.classList.toggle('on', x === b));
   this._persistPrefs();
   this.requestRender();
  });
  this.root.querySelector('#gCollapseSubjChk')?.addEventListener('change', (e) => {
   this._userTouchedCollapse = true;
   this.collapsedSubjects = Boolean(e.target.checked);
   if (!this.collapsedSubjects) this.expandedSubjects.clear();
   this.updateMasteryHud();
   if (this.viewMode === 'list') this.renderListView();
   else this.fitCamera();
   this.requestRender();
  });
  if (this._docClickHandler) document.removeEventListener('pointerdown', this._docClickHandler);
  this._docClickHandler = (ev) => {
   const ctxM = this.root?.querySelector('#graphContextMenu');
   if (ctxM && !ctxM.classList.contains('hidden') && !ctxM.contains(ev.target)) {
    this._closeContextMenu();
   }
  };
  document.addEventListener('pointerdown', this._docClickHandler);

  this.root.querySelector('#gPerspectiveSeg')?.addEventListener('click', async (e) => {
   const b = e.target.closest('[data-persp]');
   if (!b) return;
   const nextPersp = b.dataset.persp || 'fused';
   if (nextPersp === this.graphPerspective) return;
   if (this.graphPerspective !== 'notes' && this.tierMode !== 'notes') {
    this._lastNonNotesTier = this.tierMode;
   }
   this.graphPerspective = nextPersp;
   if (nextPersp === 'notes') {
    this.tierMode = 'notes';
   } else {
    if (this.tierMode === 'notes') this.tierMode = this._lastNonNotesTier || 'auto';
    if (nextPersp === 'fused') this.showNoteNodes = true;
   }
   this._syncPerspectiveUi();
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#btnGraphSubjectFilter')?.addEventListener('click', (e) => {
   const btn = e.currentTarget;
   const groups = this._subjectGroups || [];
   const totalNodes = groups.reduce((acc, g) => acc + (g.count || 0), 0);
   const opts = [
    { value: '', label: '全部学科', badge: String(totalNodes || this.nodes.length) },
    ...groups.map((g) => ({
     value: g.value,
     label: g.displayName,
     badge: String(g.count),
     sub: g.rawSet.size > 1 ? `已自动合并 ${g.rawSet.size} 个相近学科名` : '',
    })),
   ];
   openPopover(
    btn,
    opts,
    this.subjectFilter || '',
    (val) => {
     this._setSubjectFilter(val);
    },
    { headerTitle: '按学科筛选', width: 256, compact: true }
   );
  });
  this.root.querySelector('#gTierSeg')?.addEventListener('click', async (e) => {
   const b = e.target.closest('[data-tier]');
   if (!b) return;
   this.tierMode = b.dataset.tier || 'auto';
   if (this.tierMode === 'notes') {
    this.graphPerspective = 'notes';
   } else {
    this._lastNonNotesTier = this.tierMode;
    if (this.graphPerspective === 'notes') {
     this.graphPerspective = this.showNoteNodes ? 'fused' : 'concepts';
    }
   }
   this._syncPerspectiveUi();
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gSubjectFilterSelect')?.addEventListener('change', (e) => {
   this._setSubjectFilter(String(e.target.value || ''));
  });
  this.root.querySelector('#gShowSubjHubsChk')?.addEventListener('change', async (e) => {
   this.showSubjectHubs = Boolean(e.target.checked);
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gShowNoteNodesChk')?.addEventListener('change', async (e) => {
   this.showNoteNodes = Boolean(e.target.checked);
   if (this.graphPerspective !== 'notes') {
    this.graphPerspective = this.showNoteNodes ? 'fused' : 'concepts';
   }
   this._syncPerspectiveUi();
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gShowUntaggedChk')?.addEventListener('change', async (e) => {
   this.showUntaggedNotes = Boolean(e.target.checked);
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gShowUnresolvedChk')?.addEventListener('change', async (e) => {
   this.showUnresolved = Boolean(e.target.checked);
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gHideIsolatedChk')?.addEventListener('change', (e) => {
   this.hideIsolated = Boolean(e.target.checked);
   if (this.hideIsolated && this.onlyIsolated) {
    this.onlyIsolated = false;
    const isoChk = this.root.querySelector('#gIsolatedChk');
    if (isoChk) isoChk.checked = false;
   }
   this._persistPrefs();
   if (this.viewMode === 'list') this.renderListView();
   else this.requestRender();
  });
  this.root.querySelector('#gScopeSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-hops]');
   if (!b) return;
   this.scopeHops = Number(b.dataset.hops || 0);
   this.root.querySelectorAll('#gScopeSeg button').forEach((x) => x.classList.toggle('on', x === b));
   this.root.querySelector('#gScopeDirRow')?.classList.toggle('hidden', this.scopeHops === 0);
   if (this.scopeHops > 0 && !this.selected && this.nodes[0]) {
    this.selected = this.nodes[0];
    this.renderDrawer(this.selected);
   }
   this._persistPrefs();
   this.requestRender();
   toast(this.scopeHops === 0 ? '已切换为全局知识脉络' : `已切换为局部 ${this.scopeHops} 跳邻域视图`, '○');
  });
  this.root.querySelector('#gScopeDirSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-dir]');
   if (!b) return;
   this.scopeDir = b.dataset.dir || 'both';
   this.root.querySelectorAll('#gScopeDirSeg button').forEach((x) => x.classList.toggle('on', x === b));
   this._persistPrefs();
   this.requestRender();
  });
  this.root.querySelector('#gColorSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-cm]');
   if (!b) return;
   this.colorMode = b.dataset.cm || 'mastery';
   this.root.querySelectorAll('#gColorSeg button').forEach((x) => x.classList.toggle('on', x === b));
   this._persistPrefs();
   this._syncGraphLegend();
   this.requestRender();
  });
  this.root.querySelector('#btnAddColorGroup')?.addEventListener('click', () => {
   const nextPal = MINERAL_GROUP_PALETTE[this.colorGroups.length % MINERAL_GROUP_PALETTE.length];
   this.colorGroups.push({ id: `grp_${Date.now().toString(36)}`, query: '', colorKey: nextPal.key });
   this.colorMode = 'groups';
   this.root.querySelectorAll('#gColorSeg button').forEach((x) => x.classList.toggle('on', x.dataset.cm === 'groups'));
   this._persistPrefs();
   this._syncGraphLegend();
   this._renderColorGroupsEditor();
   const inputs = this.root.querySelectorAll('.kw-gdp-grp-inp');
   inputs[inputs.length - 1]?.focus();
  });
  this.root.querySelector('#gShowArrowsChk')?.addEventListener('change', (e) => {
   this.showArrows = Boolean(e.target.checked);
   this._persistPrefs();
   this.requestRender();
  });
  this.root.querySelector('#gTextFadeSlider')?.addEventListener('input', (e) => {
   this.textFade = Number(e.target.value || 0.55);
   const vEl = this.root.querySelector('#gTextFadeVal');
   if (vEl) vEl.textContent = this.textFade.toFixed(2);
   this._persistPrefs();
   this.requestRender();
  });
  this.root.querySelector('#gNodeScaleSlider')?.addEventListener('input', (e) => {
   this.nodeScale = Number(e.target.value || 1.0);
   const vEl = this.root.querySelector('#gNodeScaleVal');
   if (vEl) vEl.textContent = `${Math.round(this.nodeScale * 100)}%`;
   this._persistPrefs();
   this.requestRender();
  });
  this.root.querySelector('#gLinkWidthSlider')?.addEventListener('input', (e) => {
   this.linkWidthScale = Number(e.target.value || 1.0);
   const vEl = this.root.querySelector('#gLinkWidthVal');
   if (vEl) vEl.textContent = `${Math.round(this.linkWidthScale * 100)}%`;
   this._persistPrefs();
   this.requestRender();
  });
  const bindForceSlider = (id, valId, key) => {
   this.root.querySelector(id)?.addEventListener('input', (e) => {
    const val = Number(e.target.value || DEFAULT_FORCES[key]);
    this.forces[key] = val;
    const vEl = this.root.querySelector(valId);
    if (vEl) vEl.textContent = val.toFixed(2);
    this._scheduleForceRecompute();
   });
  };
  bindForceSlider('#gForceCenter', '#gForceCenterVal', 'center');
  bindForceSlider('#gForceRepel', '#gForceRepelVal', 'repel');
  bindForceSlider('#gForceLink', '#gForceLinkVal', 'link');
  bindForceSlider('#gForceDist', '#gForceDistVal', 'distance');
  this.root.querySelector('#btnResetForces')?.addEventListener('click', () => {
   this.forces = { ...DEFAULT_FORCES };
   const pairs = [
    ['#gForceCenter', '#gForceCenterVal', 'center'],
    ['#gForceRepel', '#gForceRepelVal', 'repel'],
    ['#gForceLink', '#gForceLinkVal', 'link'],
    ['#gForceDist', '#gForceDistVal', 'distance'],
   ];
   for (const [sid, vid, k] of pairs) {
    const sEl = this.root.querySelector(sid);
    const vEl = this.root.querySelector(vid);
    if (sEl) {
     sEl.value = String(DEFAULT_FORCES[k]);
     syncRangeTrack(sEl);
    }
    if (vEl) vEl.textContent = DEFAULT_FORCES[k].toFixed(2);
   }
   this._scheduleForceRecompute();
  });
  this.root.querySelector('#btnGraphTimelapse')?.addEventListener('click', () => this._startTimelapse());
  const toggleTimelapse = () => {
   if (this._timelapse?.active) this._stopTimelapse(true);
   else this._startTimelapse();
  };
  this.root.querySelector('#btnGraphHudTimelapse')?.addEventListener('click', toggleTimelapse);
  this.root.querySelector('#btnGraphMobTimelapse')?.addEventListener('click', toggleTimelapse);
  this.root.querySelector('#btnTlPlayPause')?.addEventListener('click', () => {
   if (!this._timelapse.active) return;
   const total = this._timelapse.sortedIds.length;
   if (this._timelapse.cursor >= total) this._timelapse.cursor = 1;
   this._timelapse.playing = !this._timelapse.playing;
   const btnPP = this.root?.querySelector('#btnTlPlayPause');
   if (btnPP) btnPP.textContent = this._timelapse.playing ? '暂停' : '继续';
   if (this._timelapse.playing) this._runTimelapseTick();
   else if (this._timelapse.timer) { clearInterval(this._timelapse.timer); this._timelapse.timer = 0; }
   this.requestRender();
  });
  this.root.querySelector('#gTlScrubber')?.addEventListener('input', (e) => {
   if (!this._timelapse.active) return;
   this._timelapse.cursor = Number(e.target.value || 1);
   const cnt = this.root?.querySelector('#gTlCounter');
   if (cnt) cnt.textContent = this._formatTimelapseCounter();
   this.requestRender();
  });
  this.root.querySelector('#btnTlSpeed')?.addEventListener('click', (e) => {
   if (!this._timelapse.active) return;
   const speeds = [1, 2, 4];
   const nextIdx = (speeds.indexOf(this._timelapse.speed) + 1) % speeds.length;
   this._timelapse.speed = speeds[nextIdx];
   e.currentTarget.textContent = `${this._timelapse.speed}×`;
   if (this._timelapse.playing) this._runTimelapseTick();
  });
  this.root.querySelector('#btnTlClose')?.addEventListener('click', () => this._stopTimelapse(true));
  this.root.querySelector('#gIsolatedChk')?.addEventListener('change', (e) => {
   this.onlyIsolated = Boolean(e.target.checked);
   if (this.onlyIsolated && this.hideIsolated) {
    this.hideIsolated = false;
    const hChk = this.root.querySelector('#gHideIsolatedChk');
    if (hChk) hChk.checked = false;
   }
   if (this.viewMode === 'list') this.renderListView();
   else this.requestRender();
  });
  this.root.querySelector('#gShowAiChk')?.addEventListener('change', async (e) => {
   this.showAI = Boolean(e.target.checked);
   this._persistPrefs();
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gQuickSearchInp')?.addEventListener('input', (e) => {
   this.searchQuery = String(e.target.value || '');
   this.root.querySelector('#btnGraphClearSearch')?.classList.toggle('hidden', !this.searchQuery.trim());
   if (this.viewMode === 'list') this.renderListView();
   else this.requestRender();
  });
  this.root.querySelector('#btnGraphClearSearch')?.addEventListener('click', () => this._applyQuickSearch(''));
  this.root.querySelector('#btnConfusablePairs')?.addEventListener('click', () => this.openConfusablePairsModal());
  this.root.querySelector('#gShowUnlearnedChk')?.addEventListener('change', async (e) => {
   this.showUnlearned = Boolean(e.target.checked);
   this.expandedSubjects.clear();
   this._userTouchedCollapse = false;
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#btnGraphShowPlannedEmpty')?.addEventListener('click', async () => {
   this.showUnlearned = true;
   this.expandedSubjects.clear();
   this._userTouchedCollapse = false;
   await this._rebuildFromRaw({ animateEntrance: false });
  });
  this.root.querySelector('#gNoteOverlayChk')?.addEventListener('change', (e) => {
   this.noteOverlayOpen = e.target.checked;
   const overlay = this.root.querySelector('#graphNoteOverlay');
   if (!this.noteOverlayOpen && overlay) overlay.classList.add('hidden');
   else if (this.noteOverlayOpen && this.selected) this.openNoteOverlay(this.selected);
  });
  this.root.querySelector('#btnSyncGraphSources')?.addEventListener('click', async () => {
   if (!isDesktopConnected()) {
    await this.reloadData();
    toast('已从本机笔记与知识图谱缓存刷新脉络', '✓', 2600);
    return;
   }
   toast('正在从笔记库与知识库提取概念并构建脉络…', '◎');
   try {
    const r = await api.post('/api/graph/sync-sources', {});
    await this.reloadData();
    toast(`同步完成：共 ${r.total_concepts} 个概念节点 · ${r.total_links} 条关联`, '✓');
   } catch (err) {
    toast(err?.message || '同步脉络失败', '✕');
   }
  });
  this.root.querySelector('#btnFitGraph').onclick = () => this.fitCamera();
  this.root.querySelector('#btnBuildPyramid')?.addEventListener('click', async () => {
   toast('正在更新知识点分层摘要…', '◎');
   try {
    await api.post('/api/graph/pyramid/build', {});
    const pyRes = await api.get('/api/graph/summaries').catch(() => []);
    const list = Array.isArray(pyRes) ? pyRes : pyRes?.summaries || pyRes?.items || [];
    toast('知识点分层摘要已更新', '✓');
    openModal({
     title: '知识网分层摘要 (L1 / L2 / L3)',
     width: 620,
     bodyHTML: list.length
      ? `<div style="display:grid;gap:10px;max-height:62vh;overflow:auto">
         ${list
          .map(
           (item) => `<div class="card" style="padding:11px 13px;background:var(--bg-subtle)">
            <div class="row-between" style="margin-bottom:4px">
             <b>${esc(item.title || item.subject || item.key || item.name || '主题聚类')}</b>
             <span class="chip mono">L${esc(item.level ?? 1)}</span>
            </div>
            <div class="tiny" style="line-height:1.65;color:var(--ink-2)">${esc(item.text || item.summary || item.content || '')}</div>
           </div>`
          )
          .join('')}
        </div>`
      : `<div class="empty-state" style="padding:20px">分层摘要已重建，当前图谱暂无足够多学科聚类可展示。</div>`,
    });
   } catch (err) {
    toast(err.message || '分层摘要更新失败', '✕');
   }
  });
  this.root.querySelector('#btnAddConcept').onclick = () => this.openAddConceptModal();
  this.root.querySelector('#btnGraphEmptyAdd')?.addEventListener('click', () => this.openAddConceptModal());
  this.root.querySelector('#btnGraphAiGoal')?.addEventListener('click', () => {
   openGoalPlannerModal(this.app, async () => {
    await this.reloadData();
    await this.app.refreshDaily?.(true);
   });
  });
 }

 async openConfusablePairsModal() {
  let pairs = [];
  try {
   const res = await api.get('/api/graph/confusable-pairs?limit=6');
   pairs = res?.pairs || [];
  } catch {
   // 离线降级：在当前已加载节点中寻找同学科成对节点
   for (let i = 0; i < this.nodes.length - 1 && pairs.length < 4; i += 2) {
    pairs.push({ id: `loc_${i}`, a: this.nodes[i], b: this.nodes[i + 1], reason: '成对对比定义与边界条件', experimental: true });
   }
  }
  openModal({
   title: '易混概念成对辨析（尝鲜）',
   width: 600,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div class="tiny">挑出知识脉络里容易搞混或还没掌握牢的相邻概念，两两放在一起对比辨析，帮你分清适用边界。</div>
     ${
      pairs.length
       ? pairs
         .map(
          (p, i) => `<div class="card" style="padding:11px 13px;display:grid;gap:8px;background:var(--bg-subtle)">
           <div class="row-between" style="flex-wrap:wrap;gap:6px">
            <div style="font-weight:600;font-size:13.5px">${esc(p.a?.name || '')} <span style="color:var(--accent)">⇄</span> ${esc(p.b?.name || '')}</div>
            <span class="chip">${esc(p.a?.subject || '综合')}</span>
           </div>
           <div class="tiny">${esc(p.reason || '')}</div>
           <div style="display:flex;gap:6px;flex-wrap:wrap">
            <button type="button" class="btn sm primary" data-cp-tutor="${i}">开启成对辨析讲解</button>
            <button type="button" class="btn sm" data-cp-card="${i}">加入对比卡草稿</button>
           </div>
          </div>`
         )
         .join('')
       : `<div class="empty-state" style="padding:20px">当前图谱概念较少，请先添加或同步至少 2 个概念节点后再试。</div>`
     }
    </div>`,
   onMount: (mRoot, close) => {
    mRoot.querySelectorAll('[data-cp-tutor]').forEach((b) => {
     b.onclick = () => {
      const p = pairs[Number(b.dataset.cpTutor)];
      if (!p) return;
      close();
      this.app.chat.createNewSession(
       'tutor',
       `请帮我做一次成对概念辨析：对比 ${p.a.name} 与 ${p.b.name} 的核心差异、各自适用条件以及最容易混淆的地方，最后出一道辨析小题检验我。`,
       `易混辨析 · ${p.a.name} vs ${p.b.name}`
      );
     };
    });
    mRoot.querySelectorAll('[data-cp-card]').forEach((b) => {
     b.onclick = async () => {
      const p = pairs[Number(b.dataset.cpCard)];
      if (!p) return;
      await api
       .post('/api/learn/drafts', {
        items: [
         {
          kind: 'card',
          title: `辨析：${p.a.name} vs ${p.b.name}`,
          payload: {
           front: `${p.a.name} 与 ${p.b.name} 的核心区别和容易搞混的边界是什么？`,
           back: `${p.a.name}：${p.a.summary || '（待补充）'}\n${p.b.name}：${p.b.summary || '（待补充）'}`,
          },
          source_type: 'graph',
          source_ref: p.a.note_path || p.a.name,
         },
        ],
       })
       .catch(() => {});
      toast('已加入待确认对比复习卡草稿箱', '✓');
     };
    });
   },
  });
 }

 _computeLocalGraphHealth() {
  const raw = this._rawGraphData || {};
  const concepts = (Array.isArray(raw.nodes) ? raw.nodes : this.nodes || []).filter(
   (n) => n && n.id && n.kind !== 'subject_hub' && n.kind !== 'unresolved' && n.kind !== 'note_leaf' && String(n.name || '').trim()
  );
  const links = Array.isArray(raw.links) ? raw.links : this.links || [];
  const unresolved = Array.isArray(raw.unresolved_links) ? raw.unresolved_links : (this.nodes || []).filter((n) => n?.kind === 'unresolved');
  const notes = Array.isArray(raw.note_nodes) ? raw.note_nodes : [];

  const deg = new Map();
  concepts.forEach((c) => deg.set(c.id, 0));
  for (const l of links) {
   if (deg.has(l.src)) deg.set(l.src, (deg.get(l.src) || 0) + 1);
   if (deg.has(l.dst)) deg.set(l.dst, (deg.get(l.dst) || 0) + 1);
  }
  let isolatedCount = 0;
  for (const v of deg.values()) {
   if (v === 0) isolatedCount += 1;
  }
  const totalConcepts = concepts.length;
  const isolatedRatio = totalConcepts ? isolatedCount / totalConcepts : 0;

  // 前置环路检测（DFS 三色法）
  const prereqAdj = new Map();
  for (const l of links) {
   if (l.type === 'prereq' || l.type === 'prerequisite') {
    if (!prereqAdj.has(l.src)) prereqAdj.set(l.src, []);
    prereqAdj.get(l.src).push(l.dst);
   }
  }
  const color = new Map();
  let cycleCount = 0;
  const dfsCycle = (u) => {
   color.set(u, 1);
   for (const v of prereqAdj.get(u) || []) {
    const st = color.get(v) || 0;
    if (st === 1) cycleCount += 1;
    else if (st === 0) dfsCycle(v);
   }
   color.set(u, 2);
  };
  for (const u of prereqAdj.keys()) {
   if (!color.get(u)) dfsCycle(u);
  }

  // 近似重复概念/标签检测（归一化同形与包含关系）
  const normKey = (s) => String(s || '').toLowerCase().replace(/[\s_\-·/()（）【】[\]]+/g, '');
  const dups = [];
  const seenPair = new Set();
  for (let i = 0; i < concepts.length; i++) {
   const a = concepts[i];
   const ka = normKey(a.name);
   if (ka.length < 2) continue;
   for (let j = i + 1; j < concepts.length; j++) {
    const b = concepts[j];
    const kb = normKey(b.name);
    if (kb.length < 2) continue;
    const isExactNorm = ka === kb;
    const isNearContain = !isExactNorm && Math.min(ka.length, kb.length) >= 3 && Math.abs(ka.length - kb.length) <= 2 && (ka.includes(kb) || kb.includes(ka));
    if (!isExactNorm && !isNearContain) continue;
    const pKey = a.id < b.id ? `${a.id}|${b.id}` : `${b.id}|${a.id}`;
    if (seenPair.has(pKey)) continue;
    seenPair.add(pKey);
    const keepA = (deg.get(a.id) || 0) >= (deg.get(b.id) || 0);
    const keep = keepA ? a : b;
    const drop = keepA ? b : a;
    dups.push({
     keep_id: keep.id,
     keep_name: keep.name,
     drop_id: drop.id,
     drop_name: drop.name,
     reason: isExactNorm ? '名称仅空格或符号不同，建议合并为同一标签' : '名称高度相近，疑似同义重复标签',
    });
    if (dups.length >= 12) break;
   }
   if (dups.length >= 12) break;
  }

  // 宽泛章节级概念检测
  const coarse = concepts
   .filter((c) => /(?:第[一二三四五六七八九十\d]+[章讲节]|总复习|概论|综合专题|全套)/.test(String(c.name || '')))
   .slice(0, 8)
   .map((c) => ({ id: c.id, name: c.name, reason: '章节级宽泛主题，建议拆细为可检验的小知识点' }));

  const danglingCount = unresolved.length;
  const totalBindings = notes.reduce((acc, nt) => acc + (Array.isArray(nt?.concept_ids) ? nt.concept_ids.length : 0), 0);
  const penalty = Math.min(60, danglingCount * 3 + cycleCount * 10 + dups.length * 4 + Math.round(isolatedRatio * 20));
  return {
   score: Math.max(40, 100 - penalty),
   total_concepts: totalConcepts,
   total_links: links.length,
   total_note_bindings: totalBindings,
   isolated_count: isolatedCount,
   isolated_ratio: isolatedRatio,
   dangling_count: danglingCount,
   prereq_cycle_count: cycleCount,
   coarse_count: coarse.length,
   coarse_concepts: coarse,
   duplicate_candidates: dups,
   local_computed: true,
  };
 }

 async openCurateGraphModal() {
  let res = null;
  if (isDesktopConnected()) {
   toast('AI 正在扫描知识网，排查重复标签与遗漏关联…', '◎');
   try {
    res = await api.post('/api/graph/curate', { stage_to_drafts: true });
   } catch (e) {
    toast(e?.message || '整理知识网失败', '✕');
    return;
   }
  } else {
   const health = this._computeLocalGraphHealth();
   const conceptList = (this._rawGraphData?.nodes || this.nodes || [])
    .filter((n) => n && n.id && n.kind !== 'subject_hub' && n.kind !== 'unresolved' && n.kind !== 'note_leaf')
    .slice(0, 45);
   const subjSet = new Set(conceptList.map((c) => c.subject || '通用'));
   let ops = [];
   if (hasConfiguredDirectModel() && conceptList.length >= 2) {
    toast('AI 正在分析本机知识网，生成合并与补链建议…', '◎');
    try {
     const briefNodes = conceptList.map((c) => ({ id: c.id, name: c.name, subject: c.subject || '通用' }));
     const briefLinks = (this._rawGraphData?.links || this.links || []).slice(0, 60).map((l) => ({ src: l.src, dst: l.dst, type: l.type }));
     const { json } = await completeDirectJsonTurn({
      systemPrompt:
       '你是知识图谱整理助手。请根据给定的概念节点与连边，提出最多 6 条高价值整理操作（合并同义重复标签 merge_tags，或补充明确的前置/关联边 add_link，绝不制造前置环路）。严格返回 JSON：{"ops":[{"op":"merge_tags","keep_id":"...","keep_name":"...","drop_id":"...","drop_name":"...","reason":"..."},{"op":"add_link","src_id":"...","src_name":"...","dst_id":"...","dst_name":"...","type":"prereq|relates","reason":"..."}]}。',
      userPrompt: `概念列表：\n${JSON.stringify(briefNodes)}\n\n现有连边：\n${JSON.stringify(briefLinks)}\n\n请返回严格 JSON。`,
      maxTokens: 1400,
     });
     if (json && Array.isArray(json.ops)) {
      ops = json.ops.filter((op) => op && (op.op === 'merge_tags' || op.op === 'add_link')).slice(0, 8);
     }
    } catch {}
   }
   if (!ops.length && health.duplicate_candidates.length) {
    ops = health.duplicate_candidates.slice(0, 6).map((d) => ({
     op: 'merge_tags',
     keep_id: d.keep_id,
     keep_name: d.keep_name,
     drop_id: d.drop_id,
     drop_name: d.drop_name,
     reason: d.reason,
    }));
   }
   let draft = null;
   if (ops.length) {
    try {
     const staged = await api.post('/api/learn/drafts', {
      items: [
       {
        kind: 'graph_patch',
        title: `知识网整理提案（${ops.length} 项）`,
        source_type: 'graph_curate',
        source_label: '知识网 AI 整理',
        payload: { ops },
       },
      ],
     });
     draft = staged?.items?.[0] || null;
     window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
    } catch {}
   }
   res = { communities_scanned: Math.max(1, subjSet.size), ops, draft };
  }
  const ops = res?.ops || [];
  const draft = res?.draft || null;
  openModal({
   title: 'AI 知识网整理提案',
   width: 580,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny">已扫描 ${Number(res?.communities_scanned || 0)} 个知识主题分区（自动校验无循环依赖），产出 <b>${ops.length}</b> 项整理建议${draft ? '（已暂存草稿箱）' : ''}：</div>
     ${
      ops.length
       ? `<div style="display:grid;gap:8px;max-height:44vh;overflow-y:auto">
          ${ops
           .map(
            (op) => `<div class="card" style="padding:10px 12px">
             <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="chip accent">${esc(op.op === 'merge_tags' ? '合并同义标签' : op.op === 'add_link' ? '补充知识关联' : op.op === 'retype_link' ? '修正关系类型' : '清理冗余连边')}</span>
              <b style="font-size:13px">${esc(op.op === 'merge_tags' ? `${op.drop_name} → ${op.keep_name}` : op.op === 'add_link' ? `${op.src_name} → ${REL_LABEL[op.type] || op.type} → ${op.dst_name}` : op.link_id || '')}</b>
             </div>
             <div class="tiny" style="margin-top:4px">${esc(op.reason || '')}</div>
            </div>`
           )
           .join('')}
         </div>`
       : `<div class="tiny" style="padding:14px;border:1px dashed var(--line);border-radius:var(--radius-sm)">当前知识网结构干净，暂未发现需要合并的重复标签或缺失的关键关联。${!isDesktopConnected() && !hasConfiguredDirectModel() ? '（在设置中配置手机直连模型后，可开启更深入的 AI 关联发现）' : ''}</div>`
     }
    </div>
   `,
   footHTML: `
    <button type="button" class="btn" id="btnCloseCurateModal">${draft ? '稍后在草稿箱审阅' : '关闭'}</button>
    ${draft ? `<button type="button" class="btn primary" id="btnApplyCurateNow">立即批准并执行全部 (${ops.length})</button>` : ''}
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCloseCurateModal').onclick = close;
    mRoot.querySelector('#btnApplyCurateNow')?.addEventListener('click', async () => {
     try {
      const done = await api.post(`/api/learn/drafts/${encodeURIComponent(draft.id)}/commit`, {});
      close();
      await this.reloadData();
      window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
      window.dispatchEvent(new CustomEvent('kw:draft-status-changed'));
      toast(`已应用 ${done?.committed?.applied_count ?? ops.length} 项知识网整理提案`, '✓');
     } catch (e) {
      toast(e?.message || '执行整理提案失败', '✕');
     }
    });
   },
  });
 }

 async openGraphHealthModal() {
  let h = null;
  if (isDesktopConnected()) {
   try {
    h = await api.get('/api/graph/health');
   } catch {
    h = this._computeLocalGraphHealth();
   }
  } else {
   h = this._computeLocalGraphHealth();
  }
  const dups = h?.duplicate_candidates || [];
  const coarseList = h?.coarse_concepts || [];
  openModal({
   title: '知识网健康度体检',
   width: 580,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div style="display:grid;grid-template-columns:repeat(4, 1fr);gap:8px">
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">健康评分</div><b class="mono kw-num" style="font-size:20px">${Number(h?.score ?? 100)}</b></div>
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">未创建双链</div><b class="mono kw-num" style="font-size:20px">${Number(h?.dangling_count ?? 0)}</b></div>
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">前置环路</div><b class="mono kw-num" style="font-size:20px">${Number(h?.prereq_cycle_count ?? 0)}</b></div>
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">宽泛章节</div><b class="mono kw-num" style="font-size:20px">${Number(h?.coarse_count ?? 0)}</b></div>
     </div>
     <div class="tiny">概念总数 ${Number(h?.total_concepts ?? 0)} · 连边 ${Number(h?.total_links ?? 0)} · 笔记关联 ${Number(h?.total_note_bindings ?? 0)} · 孤立节点 ${Number(h?.isolated_count ?? 0)}（${Math.round(Number(h?.isolated_ratio ?? 0) * 100)}%）${h?.local_computed ? ' · 本地实时体检' : ''}</div>
     ${
      coarseList.length
       ? `<div>
          <div class="tiny" style="margin-bottom:6px">偏宽泛章节/课程级节点（${coarseList.length} 个 · 建议拆细为原子知识点链）</div>
          <div style="display:grid;gap:6px;max-height:22vh;overflow-y:auto">
           ${coarseList
            .map(
             (c, idx) => `<div class="card" style="padding:8px 10px;display:flex;align-items:center;justify-content:space-between;gap:8px">
              <div style="min-width:0">
               <b style="font-size:12.5px">${esc(c.name)}</b>
               <div class="tiny">${esc(c.reason || '')}</div>
              </div>
              <button type="button" class="btn sm" data-health-decompose="${idx}">拆细为小知识点</button>
             </div>`
            )
            .join('')}
          </div>
         </div>`
       : ''
     }
     ${
      dups.length
       ? `<div>
          <div class="tiny" style="margin-bottom:6px">疑似同义分裂 Tag（${dups.length} 组）</div>
          <div style="display:grid;gap:6px;max-height:24vh;overflow-y:auto">
           ${dups
            .map(
             (d, idx) => `<div class="card" style="padding:8px 10px;display:flex;align-items:center;justify-content:space-between;gap:8px">
              <div style="min-width:0">
               <b style="font-size:12.5px">${esc(d.drop_name)} → ${esc(d.keep_name)}</b>
               <div class="tiny">${esc(d.reason || '')}</div>
              </div>
              <button type="button" class="btn sm" data-health-merge="${idx}">合并</button>
             </div>`
            )
            .join('')}
          </div>
         </div>`
       : `<div class="tiny">未检测到同义分裂 Tag，整体结构健康。</div>`
     }
    </div>
   `,
   footHTML: `
    ${h?.dangling_count ? `<button type="button" class="btn" id="btnHealthCleanDangling">一键清理悬空路径</button>` : ''}
    <button type="button" class="btn primary" id="btnCloseHealthModal">关闭</button>
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCloseHealthModal').onclick = close;
    mRoot.querySelector('#btnHealthCleanDangling')?.addEventListener('click', async () => {
     await api.post('/api/graph/sync-sources', {});
     close();
     await this.reloadData();
     toast('已清理悬空笔记并刷新知识网', '✓');
    });
    mRoot.querySelectorAll('[data-health-decompose]').forEach((b) => {
     b.onclick = async () => {
      const c = coarseList[Number(b.dataset.healthDecompose)];
      if (!c) return;
      b.disabled = true;
      b.textContent = '拆细中…';
      try {
       const res = await api.post('/api/learn/learning-paths/customize', {
        concept_id: c.id,
        topic: c.name,
        mode: 'decompose',
        replace_coarse: true,
        preview_only: false,
       });
       b.textContent = '已拆细';
       await this.reloadData();
       toast(`已将“${c.name}”拆细为 ${res?.path?.length || 0} 个原子知识点`, '✓');
      } catch (e) {
       b.disabled = false;
       b.textContent = '拆细为小知识点';
       toast(e?.message || '拆细失败', '✕');
      }
     };
    });
    mRoot.querySelectorAll('[data-health-merge]').forEach((b) => {
     b.onclick = async () => {
      const d = dups[Number(b.dataset.healthMerge)];
      if (!d) return;
      try {
       await api.post('/api/graph/patches/apply', {
        ops: [{ op: 'merge_tags', keep_id: d.keep_id, drop_id: d.drop_id, reason: d.reason }],
       });
       b.disabled = true;
       b.textContent = '已合并';
       await this.reloadData();
       toast(`已合并“${d.drop_name}”至“${d.keep_name}”并同步笔记标签`, '✓');
      } catch (e) {
       toast(e?.message || '合并失败', '✕');
      }
     };
    });
   },
  });
 }
}
