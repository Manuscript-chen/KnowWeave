/* WASM + Web Worker 知识网可视化：随相机同步的坐标空间 / 语义缩放学科大陆 / 掌握度光环 / 无黑边迷雾 / 最短学习路径 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { hydrateSyncedBundleToMemory } from './sync_manager.js?v=84';
import { translateUiString } from './i18n.js?v=84';
import { esc, toast, openModal, openPopover } from './ui.js?v=84';
import { openGoalPlannerModal } from './onboarding_goals.js?v=84';
import { renderMarkdown, renderInlineMath } from './markdown.js?v=84';
import { ICONS } from './icons.js?v=84';

const REL_LABEL = {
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

function formatAttributionLabel(src, hasDebt = false, status = '') {
 if (hasDebt || src === 'wrong_debt') return '错题回落待巩固';
 if (src === 'dual_evidence') return '双证据已掌握';
 if (src === 'graph_drawer_slider' || src === 'notes_slider') return '滑块手动标定';
 if (src === 'graph_drawer_button' || src === 'notes_manual' || src === 'ui_manual' || src === 'user_manual') {
  return status === 'mastered' ? '手动标为学会' : '手动标定';
 }
 if (src === 'auto_passive') return '自动评估（浏览封顶 72%）';
 return status === 'mastered' ? '已掌握' : '自动评估（浏览封顶 72%）';
}

function cleanGraphSubject(raw) {
 const s = String(raw || '通用')
  .replace(/本地内置讲义合集[：:]/g, '')
  .replace(/[（(]\s*\d+\s*[篇题节章个项]\s*[)）]/g, '')
  .replace(/[「」『』]/g, '')
  .replace(/\s{2,}/g, ' ')
  .trim();
 return translateUiString(s || '通用');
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
  this.layout = 'tree';
  this.showUnlearned = false;
  this.hiddenUnlearnedCount = 0;
  this._rawGraphData = { nodes: [], links: [], subjects: [] };
  this.showAI = true;
  this.scopeHops = 0; // 0: 全局 | 1: 局部 1 跳 | 2: 局部 2 跳
  this.colorMode = 'mastery'; // mastery | subject
  this.onlyIsolated = false;
  this.searchQuery = '';
  this._lastVisibleIds = null;
  this._lastCanvasW = 1024;
  this.selected = null;
  this.hover = null;
  this.pathIds = [];
  this.wasmActive = false;
  this.worker = null;
  this.raf = 0;
  this.noteOverlayOpen = false;
  this.displayPanelOpen = false;
  this.overlayEditing = false;
  this.overlayData = null;
  this._celebrations = [];
  this._knownNodeIds = null;
  this._pendingAchieve = null;
  this._achieveTimer = 0;
  this.viewMode = 'graph'; // graph | list
  this.gridMode = 'dots'; // dots | grid
  this.collapsedSubjects = false;
  this._userTouchedCollapse = false;
  this.expandedSubjects = new Set();
  this._pointerScreen = { x: -9999, y: -9999, inside: false };
  this._prevHudCounts = null;
  this._entranceStart = 0;
  this._morphStart = 0;
  this._morphReverse = false;
  this._branchAnim = null;
  this._edgeDrawAnims = [];
  this._drawerOrigin = null;
  this._escHandler = null;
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
 }

 async show(focusTarget = null) {
  this.hide();
  const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  this.root.innerHTML = `
   <div class="graph-stage">
    <canvas id="graphCanvas" style="touch-action:none"></canvas>
    <div class="graph-hud-top" id="graphHudTop">
     <div class="graph-hud-primary">
      <b class="graph-hud-title" style="display:inline-flex;align-items:center;gap:7px"><span style="color:var(--accent);display:inline-flex">${ICONS.navGraph}</span><span>知识网</span></b>
      <span class="tiny mono kw-num" id="graphNodeCountLbl"></span>
      <div class="seg" id="gLayoutSeg">
       <button type="button" data-l="tree" class="${this.viewMode === 'graph' && this.layout === 'tree' ? 'on' : ''}" title="按笔记双链索引顺序与前置关系展示脉络树">脉络树</button>
       <button type="button" data-l="force" class="${this.viewMode === 'graph' && this.layout === 'force' ? 'on' : ''}" title="按学科关联网络展示已学知识">关联图</button>
       <button type="button" data-l="list" class="${this.viewMode === 'list' ? 'on' : ''}" title="按分组折叠列表查看进度">列表</button>
      </div>
      <input class="input" id="gQuickSearchInp" value="${esc(this.searchQuery || '')}" placeholder="搜知识点或学科…" aria-label="搜知识点或学科" style="height:28px;font-size:12px;width:clamp(120px, 16vw, 200px);flex:0 1 180px" autocomplete="off">
      <div style="margin-left:auto;display:inline-flex;align-items:center;gap:6px">
       <div class="kw-graph-disp-anchor" style="position:relative">
        <button type="button" class="btn sm ${this.displayPanelOpen ? 'on' : ''}" id="btnGraphDisplayToggle" title="调整视野范围、节点配色与底纹">
         ${ICONS.tune}<span>显示</span>
        </button>
        <div class="kw-graph-disp-pop ${this.displayPanelOpen ? '' : 'hidden'}" id="graphDisplayPanel" style="max-height:62vh;overflow-y:auto">
         <div class="kw-gdp-row">
          <span class="tiny">视野邻域</span>
          <div class="seg" id="gScopeSeg">
           <button type="button" data-hops="0" class="${this.scopeHops === 0 ? 'on' : ''}">全局</button>
           <button type="button" data-hops="1" class="${this.scopeHops === 1 ? 'on' : ''}">1 跳</button>
           <button type="button" data-hops="2" class="${this.scopeHops === 2 ? 'on' : ''}">2 跳</button>
          </div>
         </div>
         <div class="kw-gdp-row">
          <span class="tiny">节点配色</span>
          <div class="seg" id="gColorSeg">
           <button type="button" data-cm="mastery" class="${this.colorMode === 'mastery' ? 'on' : ''}">掌握度</button>
           <button type="button" data-cm="subject" class="${this.colorMode === 'subject' ? 'on' : ''}">学科</button>
          </div>
         </div>
         <div class="kw-gdp-row">
          <span class="tiny">画布底纹</span>
          <div class="seg" id="gGridSeg">
           <button type="button" data-gm="dots" class="${this.gridMode === 'dots' ? 'on' : ''}">细点阵</button>
           <button type="button" data-gm="grid" class="${this.gridMode === 'grid' ? 'on' : ''}">细线格</button>
          </div>
         </div>
         <div class="kw-gdp-switches">
          <label class="switch"><input type="checkbox" id="gShowUnlearnedChk" ${this.showUnlearned ? 'checked' : ''}><span class="track"></span><span id="gShowUnlearnedLbl">显示未学规划节点</span></label>
          <label class="switch"><input type="checkbox" id="gCollapseSubjChk" ${this.collapsedSubjects ? 'checked' : ''}><span class="track"></span><span>关联图按学科折叠</span></label>
          <label class="switch"><input type="checkbox" id="gShowAiChk" ${this.showAI ? 'checked' : ''}><span class="track"></span><span>显示 AI 推测关联</span></label>
          <label class="switch"><input type="checkbox" id="gNoteOverlayChk" ${this.noteOverlayOpen ? 'checked' : ''}><span class="track"></span><span>点击叠览关联笔记</span></label>
          <label class="switch"><input type="checkbox" id="gIsolatedChk" ${this.onlyIsolated ? 'checked' : ''}><span class="track"></span><span id="gIsolatedLbl">仅看孤立节点</span></label>
         </div>
        </div>
       </div>
       <button type="button" class="btn sm primary" id="btnAddConcept" title="新建概念" aria-label="新建概念">${ICONS.plus}<span>概念</span></button>
       <button type="button" class="icon-btn" id="btnGraphMoreMenu" title="易混辨析、资料同步与摘要重建" aria-label="更多图谱操作">${ICONS.more}</button>
      </div>
      <div class="hidden" aria-hidden="true">
       <button type="button" id="btnFitGraph"></button>
       <button type="button" id="btnConfusablePairs"></button>
       <button type="button" id="btnSyncGraphSources"></button>
       <button type="button" id="btnBuildPyramid"></button>
      </div>
     </div>
     <div class="graph-mastery-strip hidden" id="graphMasteryStrip"></div>
    </div>

    <div class="graph-empty-card hidden" id="graphEmptyState">
     <div style="color:var(--accent);margin-bottom:8px;display:inline-flex">${ICONS.navGraph}</div>
     <b style="font-size:16px;display:block" id="graphEmptyTitle">当前还没有已学知识或笔记节点</b>
     <p class="muted" id="graphEmptyDesc" style="font-size:13px;margin:6px 0 14px;line-height:1.65">
      ${
       isMob
        ? '给笔记添加 #Tag 或开始学习知识点后，这里会自动长出属于你的知识关联与脉络树。'
        : '知识网以笔记 #Tag 与在学知识点为核心（未打 Tag 的测试/杂记不会污染图谱）；添加 #Tag 或开始学习后自动生长。'
      }
     </p>
     <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
      <button type="button" class="btn primary hidden" id="btnGraphShowPlannedEmpty">临时显示待学规划节点</button>
      <button type="button" class="btn primary" id="btnGraphAiGoal">${isMob ? '定个目标，自动搭起知识网' : '定个目标，自动搭起知识脉络'}</button>
      <button type="button" class="btn" id="btnGraphEmptyAdd">手动添加知识点</button>
     </div>
    </div>

    <div class="graph-zoom-ctrl${this.viewMode === 'list' ? ' hidden' : ''}">
     <button type="button" class="icon-btn" id="btnGraphZoomIn" title="放大" aria-label="放大">${ICONS.plus}</button>
     <button type="button" class="icon-btn" id="btnGraphZoomOut" title="缩小" aria-label="缩小"><svg class="kw-ico" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"><path d="M4.5 10h11"/></svg></button>
     <button type="button" class="icon-btn" id="btnGraphZoomFit" title="适应视图" aria-label="适应视图">${ICONS.expandWin}</button>
    </div>

    <div class="graph-legend-box${this.viewMode === 'list' ? ' hidden' : ''}" id="graphLegendBox">
     <button type="button" class="graph-legend-toggle" id="btnGraphLegendToggle" data-open-dir="up" aria-expanded="false" title="查看节点状态图例">
      <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><circle cx="10" cy="10" r="2.2" fill="currentColor" stroke="none"/></svg>
      <span>图例</span>
      <svg class="kw-fold-chev dir-up" viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
     </button>
     <div class="graph-legend-row" id="graphLegendRow">
      <span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="4" width="12" height="12" rx="3"/></svg>笔记</span>
      <span class="gl-item" style="color:var(--accent)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="2.3" fill="currentColor" stroke="none"/></svg>学习中</span>
      <span class="gl-item" style="color:var(--warn)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="3.2"/></svg>待巩固</span>
      <span class="gl-item" style="color:var(--ok)"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="10" cy="10" r="6" fill="currentColor" fill-opacity="0.24"/><path d="M7.3 10.2l1.8 1.8 3.6-3.7" stroke-linecap="round" stroke-linejoin="round"/></svg>已掌握</span>
      <span class="gl-item hidden" id="glPendingItem"><svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-dasharray="2.4 2.4"><circle cx="10" cy="10" r="6"/></svg>待学规划</span>
      <span class="tiny hide-on-mobile">拖拽平移 · 滚轮缩放 · 点击节点点亮进度</span>
      <span class="tiny mono hide-on-mobile" id="wasmBadge" style="opacity:0.65"></span>
     </div>
    </div>
    <div class="graph-list-layer ${this.viewMode === 'list' ? '' : 'hidden'}" id="graphListLayer"></div>
    <div class="graph-achieve-toast hidden" id="graphAchievementBadge" role="status" aria-live="polite"></div>
    <div class="graph-note-overlay hidden" id="graphNoteOverlay"></div>
    <div class="graph-drawer-backdrop hidden" id="graphDrawerBackdrop"></div>
    <div class="graph-drawer hidden" id="graphDrawer"></div>
   </div>
  `;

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

 hide() {
  if (this.raf) {
   cancelAnimationFrame(this.raf);
   this.raf = 0;
  }
  if (this._interactTimer) {
   clearTimeout(this._interactTimer);
   this._interactTimer = 0;
  }
  if (this._achieveTimer) {
   clearTimeout(this._achieveTimer);
   this._achieveTimer = 0;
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
 }

 _currentGraphSig() {
  return `${this.nodes.length}|${this.links.length}|${this.showUnlearned ? 1 : 0}|${this.nodes[0]?.id || ''}|${this.nodes[this.nodes.length - 1]?.id || ''}`;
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
   hudTop: hudH + 12,
   hudTopForce: hudH + 18,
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
  if (n.kind === 'note' || n.source_kind === 'note' || Boolean(n.note_path)) return true;
  if (n.status === 'mastered' || n.status === 'learning' || n.status === 'review') return true;
  if (Number(n.mastery || 0) > 0) return true;
  return false;
 }

 _isReducedMotion() {
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  return motion === 0 || Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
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
  if (isMobileUnconfigured()) {
   await hydrateSyncedBundleToMemory().catch(() => null);
  }
  const prevActiveIds = this._knownNodeIds ? new Set(this._knownNodeIds) : null;
  const data = await api.get('/api/graph?auto_sync=1').catch(() => ({ nodes: [], links: [], subjects: [] }));
  this._rawGraphData = data || { nodes: [], links: [], subjects: [] };
  await this._rebuildFromRaw({ animateEntrance: !celebrateTarget });

  const allRaw = this._rawGraphData.nodes || [];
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
    const newlyUnlocked = this.nodes.find((n) => this._isActiveKnowledgeNode(n) && !prevActiveIds.has(n.id));
    if (newlyUnlocked) {
     hitNode = newlyUnlocked;
     kind = newlyUnlocked.kind === 'note' || newlyUnlocked.source_kind === 'note' || newlyUnlocked.note_path ? 'note' : 'unlock';
    }
   }
  }
  this._knownNodeIds = new Set(allRaw.filter((n) => this._isActiveKnowledgeNode(n)).map((n) => n.id));
  if (hitNode) {
   this._triggerNodeAchievement(hitNode, kind);
  }
 }

 async _rebuildFromRaw({ animateEntrance = false } = {}) {
  const raw = this._rawGraphData || { nodes: [], links: [], subjects: [] };
  const rawNodes = raw.nodes || [];
  const rawLinks = raw.links || [];
  this.subjects = raw.subjects || [];

  const activeDirectIds = new Set(rawNodes.filter((n) => this._isActiveKnowledgeNode(n)).map((n) => n.id));
  const pendingRaw = rawNodes.filter((n) => n.kind !== 'idea' && !activeDirectIds.has(n.id));
  this.hiddenUnlearnedCount = pendingRaw.length;

  let filteredRawNodes;
  if (this.showUnlearned) {
   filteredRawNodes = rawNodes;
  } else {
   const connectedIdeaIds = new Set();
   for (const l of rawLinks) {
    if (activeDirectIds.has(l.src)) connectedIdeaIds.add(l.dst);
    if (activeDirectIds.has(l.dst)) connectedIdeaIds.add(l.src);
   }
   filteredRawNodes = rawNodes.filter((n) => activeDirectIds.has(n.id) || (n.kind === 'idea' && connectedIdeaIds.has(n.id)));
  }

  const keepIds = new Set(filteredRawNodes.map((n) => n.id));
  const filteredRawLinks = rawLinks.filter((l) => keepIds.has(l.src) && keepIds.has(l.dst));

  const subjNames = [...new Set(filteredRawNodes.filter((n) => n.kind !== 'idea').map((n) => n.subject || '通用'))];
  const subjCenters = {};
  subjNames.forEach((s, i) => {
   if (subjNames.length === 1) {
    subjCenters[s] = [0, 0];
   } else if (subjNames.length <= 10) {
    const a = (i / subjNames.length) * Math.PI * 2 - Math.PI / 2;
    subjCenters[s] = [Math.cos(a) * 380, Math.sin(a) * 290];
   } else {
    // 学科数较多时采用黄金角螺旋铺开，避免所有学科挤在同一细环上相互遮挡
    const a = i * 2.3999632;
    const rad = 185 * Math.sqrt(i + 0.75);
    subjCenters[s] = [Math.cos(a) * rad * 1.18, Math.sin(a) * rad * 0.92];
   }
  });

  this.byId.clear();
  this.nodes = filteredRawNodes.map((n, idx) => {
   const c = n.kind === 'idea' ? [0, 0] : subjCenters[n.subject || '通用'] || [0, 0];
   const angle = (idx * 2.39996) % (Math.PI * 2);
   const rad = 42 + (idx % 7) * 28;
   const obj = {
    ...n,
    idx,
    x: c[0] + Math.cos(angle) * rad,
    y: c[1] + Math.sin(angle) * rad,
    tx: c[0] + Math.cos(angle) * rad,
    ty: c[1] + Math.sin(angle) * rad,
    vx: 0,
    vy: 0,
    _visScale: 1,
    center: c,
    r: n.kind === 'idea' ? 12 : n.kind === 'note' || n.source_kind === 'note' ? 10 : 8 + Math.min(6, (n.importance || 0) * 9),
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

  const emptyEl = this.root.querySelector('#graphEmptyState');
  const showEmpty = this.nodes.length === 0;
  emptyEl?.classList.toggle('hidden', !showEmpty);
  if (showEmpty) {
   const btnPlanned = this.root.querySelector('#btnGraphShowPlannedEmpty');
   const descEl = this.root.querySelector('#graphEmptyDesc');
   if (this.hiddenUnlearnedCount > 0 && !this.showUnlearned) {
    if (btnPlanned) {
     btnPlanned.classList.remove('hidden');
     btnPlanned.textContent = `临时查看待学规划 (${this.hiddenUnlearnedCount})`;
    }
    if (descEl) {
     descEl.textContent = `知识网默认只显示已学、在学和笔记关联（已隐藏 ${this.hiddenUnlearnedCount} 个尚未开始的规划节点）。开始学习或写笔记后会自动出现，也可临时展开待学规划预览。`;
    }
   } else {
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
  const adjMap = new Map();
  for (const l of this.links) {
   degreeMap.set(l.src, (degreeMap.get(l.src) || 0) + 1);
   degreeMap.set(l.dst, (degreeMap.get(l.dst) || 0) + 1);
   if (!adjMap.has(l.src)) adjMap.set(l.src, new Set());
   if (!adjMap.has(l.dst)) adjMap.set(l.dst, new Set());
   adjMap.get(l.src).add(l.dst);
   adjMap.get(l.dst).add(l.src);
  }
  this.adjMap = adjMap;
  let isoCnt = 0;
  for (const n of this.nodes) {
   n._degree = degreeMap.get(n.id) || 0;
   n.r = n.kind === 'idea' ? 12.2 : 7.6 + Math.min(6.2, Math.sqrt(n._degree) * 1.55 + (n.importance || 0) * 3.5);
   if (n._degree === 0) isoCnt += 1;
  }
  const isoLbl = this.root.querySelector('#gIsolatedLbl');
  if (isoLbl) isoLbl.textContent = isoCnt ? `仅看孤立节点 (${isoCnt})` : '仅看孤立节点';
  const cntLbl = this.root.querySelector('#graphNodeCountLbl');
  if (cntLbl) {
   cntLbl.textContent = this.nodes.length
    ? `${this.nodes.length} 节点${!this.showUnlearned && this.hiddenUnlearnedCount ? ` · 已藏 ${this.hiddenUnlearnedCount} 未学` : ''}`
    : '';
  }
  // 关联图节点较多 (> 45) 时自动折叠到学科层，避免杂乱；脉络树永远展示真实层级不折叠成圆环
  if (!this._userTouchedCollapse) {
   this.collapsedSubjects = this.nodes.length > 45;
   const chk = this.root.querySelector('#gCollapseSubjChk');
   if (chk) chk.checked = this.collapsedSubjects;
  }
  this._subjectHubs = new Map();
  const bySubj = new Map();
  for (const n of this.nodes) {
   if (n.kind === 'idea') continue;
   const sb = n.subject || '通用';
   if (!bySubj.has(sb)) bySubj.set(sb, []);
   bySubj.get(sb).push(n);
  }
  bySubj.forEach((arr, sb) => {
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

  this._labelCache.clear();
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

  // 关键性能迭代：脉络树布局直接秒算 (<10ms)，绝不空跑 260 步力导向模拟；仅在力导向模式才按需调用 Worker 并缓存
  const sig = this._currentGraphSig();
  if (this.layout === 'force') {
   if (this._forceLayoutSig !== sig) {
    this.fitCamera({ immediate: true });
    await this.computeForceLayout();
    this._forceLayoutSig = sig;
   }
   this._syncRestLengths();
   this.fitCamera({ immediate: true });
  } else {
   this.applyLayout(this.layout, { immediate: true });
  }
  const isMob = (window.innerWidth || 1280) <= 860;
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  const reduced = this._isReducedMotion();
  if (animateEntrance && !isMob && !reduced && motion >= 2 && this.nodes.length <= 160) {
   const anchor = this.nodes.find((n) => n.source_kind === 'note' || n.status === 'learning') || this.nodes[0];
   const ax = anchor?.x || 0;
   const ay = anchor?.y || 0;
   const ordered = this.nodes
    .map((n) => ({ n, d: Math.hypot(n.x - ax, n.y - ay) }))
    .sort((a, b) => a.d - b.d);
   ordered.forEach(({ n }, rank) => {
    n._enterDelay = Math.min(280, rank * 20);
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
  const concepts = this.nodes.filter((n) => n.kind !== 'idea');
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
   !total
    ? '待建图'
    : pct >= 100
    ? '★ 全部点亮'
    : pct >= 60
    ? '✦ 融会贯通'
    : pct >= 25
    ? '◈ 稳步点亮'
    : mastered > 0 || active > 0
    ? '脉络生长中'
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

 updateMasteryHud() {
  const strip = this.root?.querySelector('#graphMasteryStrip');
  if (!strip) return;
  const st = this._computeMasteryStats();
  const noteCount = this.nodes.filter((n) => n.kind === 'note' || n.source_kind === 'note' || Boolean(n.note_path)).length;
  if (!st.total && !this.hiddenUnlearnedCount) {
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
  strip.classList.remove('hidden');
  strip.innerHTML = `
   <div class="gms-counts">
    <span class="gms-badge">${esc(this.showUnlearned ? st.badge : '聚焦已学与笔记')}</span>
    <span class="gms-stat is-ok"><i></i>已掌握 <b class="kw-num" id="gmsMasteredNum">${st.mastered}</b></span>
    <span class="gms-stat is-act"><i></i>在学 <b class="kw-num" id="gmsActiveNum">${st.active}</b></span>
    ${noteCount ? `<span class="gms-stat">笔记 <b class="kw-num">${noteCount}</b></span>` : ''}
    ${this.showUnlearned ? `<span class="gms-stat is-new"><i></i>待学 <b class="kw-num" id="gmsPendingNum">${st.pending}</b></span>` : ''}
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
  strip.querySelector('#btnGraphToggleUnlearned')?.addEventListener('click', async () => {
   this.showUnlearned = !this.showUnlearned;
   this.expandedSubjects.clear();
   this._userTouchedCollapse = false;
   await this._rebuildFromRaw({ animateEntrance: false });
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

 // 选中一个节点时，计算从主干到该节点的唯一细线路径（220ms 描出）
 _computeTrunkBranch(node) {
  if (!node) {
   this._branchAnim = null;
   this.requestRender();
   return;
  }
  const edgeIds = new Set();
  const nodeIds = new Set([node.id]);
  let cur = node.id;
  for (let hop = 0; hop < 6; hop++) {
   const parentLink = this.links.find((l) => l.dst === cur && ['prereq', 'extend', 'part'].includes(l.type) && !nodeIds.has(l.src));
   if (!parentLink) break;
   edgeIds.add(parentLink.id || `${parentLink.src}->${parentLink.dst}`);
   nodeIds.add(parentLink.src);
   cur = parentLink.src;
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
     this.worker = new Worker(new URL('./graph_worker.js?v=84', import.meta.url));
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
        nd._morphDelay = i < 12 ? i * 16 : 0;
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
    const timer = setTimeout(finish, 2600);
    this.worker.addEventListener('message', handler);
    this.worker.addEventListener('error', onErr);
    this.worker.postMessage({
     id: reqId,
     nodes: this.nodes.map((n, i) => {
      if (n.fx !== undefined && n.fy !== undefined) return { x: n.fx, y: n.fy };
      const c = n.center || [0, 0];
      const ang = i * 2.3999632;
      const rad = 24 + (i % 7) * 14;
      return { x: c[0] + Math.cos(ang) * rad, y: c[1] + Math.sin(ang) * rad };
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

 applyLayout(kind, { immediate = false } = {}) {
  this.layout = kind === 'force' ? 'force' : 'tree';
  this.draggingNode = null;
  this.simAlpha = 0;
  this._visDirty = true;
  if (this.layout === 'force') {
   const sig = this._currentGraphSig();
   if (this._forceLayoutSig !== sig && this.nodes.length > 0 && !this._forceLayoutPending) {
    this._forceLayoutPending = true;
    // 懒算力导向：后台 Worker 约 30–90ms 算完后平滑落位
    this.computeForceLayout({ morph: !immediate }).then(() => {
     this._forceLayoutPending = false;
     if (this._currentGraphSig() !== sig) return;
     this._forceLayoutSig = sig;
     if (this.layout === 'force') {
      this._syncRestLengths();
      this.updateMasteryHud();
      this.fitCamera({ immediate: false, useTargetCoords: true });
      this.requestRender();
     }
    });
   }
   this.nodes.forEach((n) => {
    if (n.fx !== undefined) {
     n.tx = n.fx;
     n.ty = n.fy;
    }
   });
  } else if (this.layout === 'tree') {
   // 脉络树布局：严格遵循笔记双链索引顺序 (note_link.order_idx) + 知识前置关系 (prereq/extend/part)，不覆盖成学科圆环
   const isNoteNode = (n) => Boolean(n && (n.kind === 'note' || n.source_kind === 'note' || n.note_path));
   const outEdges = new Map();
   const inCount = new Map();
   this.nodes.forEach((n) => {
    outEdges.set(n.id, []);
    inCount.set(n.id, 0);
   });
   const treeLinkPriority = (l) => (l.type === 'note_link' || l.has_note_link ? 0 : l.type === 'prereq' ? 1 : l.type === 'part' ? 2 : l.type === 'extend' ? 3 : 99);
   const dirLinks = this.links
    .filter((l) => treeLinkPriority(l) < 99 && l.src !== l.dst)
    .sort((a, b) => {
     const pa = treeLinkPriority(a);
     const pb = treeLinkPriority(b);
     if (pa !== pb) return pa - pb;
     return (a.order_idx ?? 9999) - (b.order_idx ?? 9999);
    });
   for (const l of dirLinks) {
    outEdges.get(l.src)?.push(l);
    inCount.set(l.dst, (inCount.get(l.dst) || 0) + 1);
   }

   // 构建无环有序森林：优先让含出链的笔记索引页作树根，其次是有前置延伸的已学/在学根节点
   const childrenMap = new Map();
   const visited = new Set();
   const roots = [];
   const nodeRank = (n) => {
    const outN = outEdges.get(n.id)?.length || 0;
    const inN = inCount.get(n.id) || 0;
    const noteBonus = isNoteNode(n) ? 1000 : 0;
    const rootBonus = inN === 0 && outN > 0 ? 500 : outN > 0 ? 200 : 0;
    const stBonus = n.status === 'mastered' ? 60 : n.status === 'learning' ? 45 : n.status === 'review' ? 30 : 0;
    return noteBonus + rootBonus + stBonus + outN * 14 - inN * 5;
   };
   const candidates = this.nodes.slice().sort((a, b) => {
    const diff = nodeRank(b) - nodeRank(a);
    if (diff !== 0) return diff;
    return (a.note_mtime || 0) - (b.note_mtime || 0) || String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN');
   });

   const buildSubtree = (rootId) => {
    visited.add(rootId);
    const queue = [rootId];
    while (queue.length) {
     const cur = queue.shift();
     const edges = outEdges.get(cur) || [];
     const kids = [];
     for (const e of edges) {
      if (!visited.has(e.dst)) {
       visited.add(e.dst);
       kids.push(e.dst);
       queue.push(e.dst);
      }
     }
     if (kids.length) childrenMap.set(cur, kids);
    }
   };

   const standalone = [];
   for (const n of candidates) {
    if (visited.has(n.id)) continue;
    const outN = outEdges.get(n.id)?.length || 0;
    if (outN > 0) {
     roots.push(n.id);
     buildSubtree(n.id);
    }
   }
   for (const n of candidates) {
    if (!visited.has(n.id)) {
     standalone.push(n);
    }
   }

   const cvEl = this.root.querySelector('#graphCanvas');
   const cvW = cvEl?.clientWidth || window.innerWidth || 960;
   const isNarrow = cvW <= 560;
   const nodeGapX = isNarrow ? 156 : 186;
   const levelGapY = isNarrow ? 114 : 124;
   const treeBlockGap = isNarrow ? 90 : 120;

   // 计算每棵子树所需叶宽，按索引顺序从左到右平稳排布（绝不重叠、保留笔记内引用先后）
   const spanCache = new Map();
   const calcSpan = (id) => {
    if (spanCache.has(id)) return spanCache.get(id);
    const kids = childrenMap.get(id) || [];
    if (!kids.length) {
     spanCache.set(id, 1);
     return 1;
    }
    let sum = 0;
    for (const k of kids) sum += calcSpan(k);
    spanCache.set(id, Math.max(1, sum));
    return spanCache.get(id);
   };
   const maxDepthOf = (id, d = 0) => {
    const kids = childrenMap.get(id) || [];
    if (!kids.length) return d;
    return Math.max(...kids.map((k) => maxDepthOf(k, d + 1)));
   };

   let cursorX = 0;
   let maxTreeY = 0;
   const placeTree = (id, leftX, depth) => {
    const span = calcSpan(id);
    const widthPx = span * nodeGapX;
    const nd = this.byId.get(id);
    if (nd) {
     nd.tx = leftX + widthPx / 2;
     nd.ty = depth * levelGapY;
     maxTreeY = Math.max(maxTreeY, nd.ty);
    }
    const kids = childrenMap.get(id) || [];
    let childLeft = leftX;
    for (const kid of kids) {
     const ks = calcSpan(kid);
     placeTree(kid, childLeft, depth + 1);
     childLeft += ks * nodeGapX;
    }
   };

   // 宽树与多棵独立树自动分排换行，避免一字长蛇导致缩得过小
   const maxRowWidth = isNarrow ? nodeGapX * 3.2 : Math.max(nodeGapX * 6, cvW * 1.45);
   let curRowY = 0;
   let curRowMaxDepth = 0;
   for (const rid of roots) {
    const wPx = calcSpan(rid) * nodeGapX;
    if (cursorX > 0 && cursorX + wPx > maxRowWidth) {
     curRowY += (curRowMaxDepth + 1.55) * levelGapY;
     cursorX = 0;
     curRowMaxDepth = 0;
    }
    const dMax = maxDepthOf(rid, 0);
    curRowMaxDepth = Math.max(curRowMaxDepth, dMax);
    const prevMaxY = maxTreeY;
    const baseRowY = curRowY;
    const placeShifted = (id, leftX, depth) => {
     const span = calcSpan(id);
     const widthPx = span * nodeGapX;
     const nd = this.byId.get(id);
     if (nd) {
      nd.tx = leftX + widthPx / 2;
      nd.ty = baseRowY + depth * levelGapY;
      maxTreeY = Math.max(maxTreeY, nd.ty);
     }
     const kids = childrenMap.get(id) || [];
     let childLeft = leftX;
     for (const kid of kids) {
      const ks = calcSpan(kid);
      placeShifted(kid, childLeft, depth + 1);
      childLeft += ks * nodeGapX;
     }
    };
    placeShifted(rid, cursorX, 0);
    maxTreeY = Math.max(prevMaxY, maxTreeY);
    cursorX += wPx + treeBlockGap;
   }

   // 独立未连边的已学节点/单篇笔记：按笔记优先 + 学科排序整齐排在树林下方，保持均衡宽高比
   if (standalone.length) {
    standalone.sort((a, b) => {
     const na = isNoteNode(a) ? 0 : 1;
     const nb = isNoteNode(b) ? 0 : 1;
     if (na !== nb) return na - nb;
     const sc = String(a.subject || '').localeCompare(String(b.subject || ''), 'zh-CN');
     if (sc !== 0) return sc;
     return (a.note_mtime || 0) - (b.note_mtime || 0);
    });
    const perRow = isNarrow ? 2 : Math.max(4, Math.min(7, Math.ceil(Math.sqrt(standalone.length * 1.45))));
    const baseY = roots.length ? maxTreeY + levelGapY * 1.45 : 0;
    const totalW = (Math.min(perRow, standalone.length) - 1) * nodeGapX;
    standalone.forEach((nd, i) => {
     const r = Math.floor(i / perRow);
     const c = i % perRow;
     const rowLen = Math.min(perRow, standalone.length - r * perRow);
     const rowOffset = ((Math.min(perRow, standalone.length) - rowLen) * nodeGapX) / 2;
     nd.tx = c * nodeGapX + rowOffset - totalW / 2;
     nd.ty = baseY + r * (levelGapY * 0.88);
    });
   }

   // 整体居中到原点，确保 fitCamera 居中对称
   if (this.nodes.length) {
    const xs = this.nodes.map((n) => n.tx ?? 0);
    const ys = this.nodes.map((n) => n.ty ?? 0);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    for (const n of this.nodes) {
     n.tx = (n.tx ?? 0) - cx;
     n.ty = (n.ty ?? 0) - cy;
    }
   }
  }
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  const reduced = motion === 0 || Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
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
  this.fitCamera({ immediate: immediate || reduced, useTargetCoords: true });
  this.requestRender();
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
       ? n._isSubjectHub || this.expandedSubjects.has(n.subject || '通用')
       : n._isSubjectHub || n.status === 'learning' || n.status === 'review' || this.expandedSubjects.has(n.subject || '通用')
     )
   : this.nodes;
  const fitList = targetNodes.length ? targetNodes : this.nodes;
  const xs = fitList.map((n) => (useTargetCoords ? (n.tx ?? n.x) : n.x));
  const ys = fitList.map((n) => (useTargetCoords ? (n.ty ?? n.y) : n.y));
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);

  // 严格避开顶部 HUD 浮栏、底部图例与手机底部圆形功能球，保证节点与文字绝不被压住
  const hudEl = this.root.querySelector('.graph-hud-top');
  const hudRect = hudEl?.getBoundingClientRect?.();
  const hudH = (hudEl ? Math.max(hudEl.offsetHeight, hudRect?.height || 0) : 52) + (w <= 860 ? 22 : 34);
  const botSafe = w <= 860 ? 72 : 92;
  const padX = w <= 560 ? 78 : 152;
  const availH = Math.max(150, h - hudH - botSafe);
  const spanX = Math.max(200, maxX - minX);
  const spanY = Math.max(180, maxY - minY);
  const fitX = (w - padX) / (spanX + 120);
  const fitY = availH / (spanY + 170);
  const kRaw = Math.min(fitX, fitY);
  const k = Math.max(0.20, Math.min(kRaw, 1.24));
  const tx = (minX + maxX) / 2;
  const targetCenterY = hudH + availH / 2;
  const ty = (minY + maxY) / 2 - (targetCenterY - h / 2) / k;
  this._glideCameraTo(tx, ty, k, { immediate });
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
  if (this._ro) this._ro.disconnect();
  if (typeof ResizeObserver !== 'undefined') {
   this._ro = new ResizeObserver(() => {
    this._measureLayoutBoxes();
    this.requestRender();
   });
   this._ro.observe(cv);
  }
  if (this._mo) this._mo.disconnect();
  this._mo = new MutationObserver(() => {
   cachedTheme = '';
   this._measureLayoutBoxes();
   this.requestRender();
  });
  this._mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'data-palette', 'data-motion', 'style'] });
  if (this.root) {
   this._mo.observe(this.root, { attributes: true, attributeFilter: ['class'] });
  }

  const SUBJECT_COLORS = ['#3D4AE0', '#0F9D6E', '#D9820B', '#7048E8', '#0EA5E9', '#E11D48', '#14B8A6'];
  const subjColorCache = new Map();
  const subjColor = (subj) => {
   const s = String(subj || '通用');
   let col = subjColorCache.get(s);
   if (col) return col;
   let hsh = 0;
   for (let i = 0; i < s.length; i++) hsh = (hsh * 31 + s.charCodeAt(i)) >>> 0;
   col = SUBJECT_COLORS[hsh % SUBJECT_COLORS.length];
   subjColorCache.set(s, col);
   return col;
  };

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
   const dpr = Math.min(devicePixelRatio || 1, 2);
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
     for (const id1 of h1) {
      const h2 = this.adjMap?.get(id1);
      if (!h2) continue;
      for (const id2 of h2) {
       if (id2 !== focusNode.id && !focus1Hop.has(id2)) focus2Hop.add(id2);
      }
     }
    }
   }

   this._lastCanvasW = w;
   const qLower = String(this.searchQuery || '').trim().toLowerCase();
   let visibleSet = null;
   if (qLower) {
    visibleSet = new Set();
    for (let i = 0; i < this.nodes.length; i++) {
     const n = this.nodes[i];
     if (String(n.name || '').toLowerCase().includes(qLower) || String(n.subject || '').toLowerCase().includes(qLower)) {
      visibleSet.add(n.id);
     }
    }
   } else if (this.onlyIsolated) {
    visibleSet = new Set();
    for (let i = 0; i < this.nodes.length; i++) {
     if ((this.nodes[i]._degree || 0) === 0) visibleSet.add(this.nodes[i].id);
    }
   } else if (this.scopeHops > 0) {
    const seed = this.selected || this.nodes[0];
    if (seed) {
     visibleSet = new Set([seed.id]);
     let frontier = new Set([seed.id]);
     for (let hop = 0; hop < this.scopeHops; hop++) {
      const nextF = new Set();
      for (let li = 0; li < this.links.length; li++) {
       const l = this.links[li];
       if (frontier.has(l.src) && !visibleSet.has(l.dst)) {
        visibleSet.add(l.dst);
        nextF.add(l.dst);
       } else if (frontier.has(l.dst) && !visibleSet.has(l.src)) {
        visibleSet.add(l.src);
        nextF.add(l.src);
       }
      }
      frontier = nextF;
     }
    }
   }

   const effectiveCollapsed = this.layout === 'force' && this.collapsedSubjects && !this.onlyIsolated && this.scopeHops === 0 && !qLower;
   const lastVis = new Set();
   for (let i = 0; i < this.nodes.length; i++) {
    const nd = this.nodes[i];
    if (visibleSet && !visibleSet.has(nd.id)) continue;
    if (effectiveCollapsed) {
     if (nd._isSubjectHub || this.selected?.id === nd.id || (pathSet && pathSet.has(nd.id)) || this.expandedSubjects.has(nd.subject || '通用')) {
      lastVis.add(nd.id);
     } else if (w > 560 && (nd.status === 'learning' || nd.status === 'review')) {
      lastVis.add(nd.id);
     }
    } else {
     lastVis.add(nd.id);
    }
   }
   this._lastVisibleIds = lastVis;

   const foldedHubScreenR = (total) =>
    w <= 560
     ? Math.max(10.5, Math.min(20.5, 7.6 + Math.sqrt(total || 1) * 1.4)) * Math.max(0.86, Math.min(1.12, k))
     : Math.max(12.5, Math.min(30, 8.6 + Math.sqrt(total || 1) * 3.1)) * Math.max(0.84, Math.min(1.18, k));

   const masteryColor = (n) => {
    if (n.kind === 'idea') return C.idea;
    const m = Number(n.mastery || 0);
    if (n.status === 'mastered' || m >= 0.8) return C.ok;
    if (n.status === 'review' || m >= 0.45) return C.warn;
    if (n.status === 'learning' || m > 0) return C.accent;
    return C.ink3;
   };

   const hudSafeTop = this._layoutMetrics.hudTop || 68;
   const hudSafeTopForce = this._layoutMetrics.hudTopForce || 76;
   const legendSafeBot = this._layoutMetrics.legendBot || 70;
   const legendSafeBotForce = this._layoutMetrics.legendBotForce || 72;

   // 1. 学科大陆边界与顶部角标（零 DOM 查询 + 学科标题防碰撞，避免大节点集下文字堆叠）
   const subjTitleRects = [];
   if (this.layout === 'force' && this.nodes.length > 0) {
    const groups = new Map();
    for (let i = 0; i < this.nodes.length; i++) {
     const n = this.nodes[i];
     if (n.kind === 'idea') continue;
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
     for (let i = 0; i < arr.length; i++) {
      sumX += arr[i].x;
      sumY += arr[i].y;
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
     ctx.globalAlpha = k < 0.65 ? (denseSubjects ? 0.055 : 0.085) : 0.05;
     ctx.fillStyle = grad;
     ctx.beginPath();
     ctx.arc(sx, sy, screenR, 0, Math.PI * 2);
     ctx.fill();

     ctx.setLineDash([4, 6]);
     ctx.strokeStyle = sCol;
     ctx.globalAlpha = k < 0.65 ? (denseSubjects ? 0.22 : 0.34) : 0.18;
     ctx.lineWidth = 1.1;
     ctx.beginPath();
     ctx.arc(sx, sy, screenR, 0, Math.PI * 2);
     ctx.stroke();
     ctx.setLineDash([]);

     if (!effectiveCollapsed) {
      const rawSubj = cleanGraphSubject(subj);
      const dispSubj = denseSubjects && rawSubj.length > 11 ? rawSubj.slice(0, 10) + '…' : rawSubj;
      const rawLabelY = k < 0.52 ? sy : sy - screenR - 8;
      const labelY = Math.max(hudSafeTopForce, Math.min(h - legendSafeBotForce, rawLabelY));
      const fSize = k < 0.52 ? (denseSubjects ? 12.5 : 14.5) : 12.5;
      const fStr = `600 ${fSize}px Inter, sans-serif`;
      const tw = getLabelLayout(dispSubj, false, true, fStr, fSize).maxLineW;
      const labelX = Math.max(tw / 2 + 12, Math.min(w - tw / 2 - 12, sx));
      const sRect = [labelX - tw / 2 - 8, labelY - fSize * 0.7 - 4, labelX + tw / 2 + 8, labelY + fSize * 0.7 + 4];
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
     ctx.restore();
    }
   }

   // 2. 关系边批量合批绘制（将 700+ 次独立 save/stroke/restore 压缩为 ~6 次批量绘制，提速 10×+）
   const denseGraph = this.links.length > 85;
   const bgNormal = [];
   const bgNote = [];
   const bgCross = [];
   const bgAi = [];
   const fgEdges = [];
   const arrowBuckets = { normal: [], focus: [] };
   const drawArrows = !denseGraph || k >= 0.52;

   for (let li = 0; li < this.links.length; li++) {
    const l = this.links[li];
    if (!l.confirmed && !this.showAI) continue;
    if (!lastVis.has(l.src) || !lastVis.has(l.dst)) continue;
    const x1 = (l.a.x - camX) * k + halfW;
    const y1 = (l.a.y - camY) * k + halfH;
    const x2 = (l.b.x - camX) * k + halfW;
    const y2 = (l.b.y - camY) * k + halfH;
    if ((x1 < -40 && x2 < -40) || (x1 > w + 40 && x2 > w + 40) || (y1 < -40 && y2 < -40) || (y1 > h + 40 && y2 > h + 40)) {
     continue;
    }
    const inPath = Boolean(pathSet && pathSet.has(l.src) && pathSet.has(l.dst));
    const isFocusedEdge = inPath || Boolean(focusNode && (l.src === focusNode.id || l.dst === focusNode.id));
    const isNoteEdge = l.type === 'note_link' || Boolean(l.has_note_link);
    const isTreeCurve = this.layout === 'tree' && (isNoteEdge || l.type === 'prereq' || l.type === 'extend' || l.type === 'part') && Math.abs(y2 - y1) > 12;
    const nearVertical = Math.abs(x2 - x1) < 14 && Math.abs(y2 - y1) > 22;
    const seg = { l, li, x1, y1, x2, y2, inPath, isFocusedEdge, isNoteEdge, isTreeCurve, nearVertical };

    if (isFocusedEdge) {
     fgEdges.push(seg);
    } else if (!l.confirmed) {
     bgAi.push(seg);
    } else if (isNoteEdge) {
     bgNote.push(seg);
    } else if (l.type === 'cross' || l.type === 'idea') {
     bgCross.push(seg);
    } else {
     bgNormal.push(seg);
    }
   }

   const traceBatch = (list, strokeStyle, lineWidth, alpha, dash, arrowTarget) => {
    if (!list.length) return;
    ctx.save();
    ctx.strokeStyle = strokeStyle;
    ctx.lineWidth = lineWidth;
    ctx.globalAlpha = alpha;
    if (dash) ctx.setLineDash(dash);
    ctx.beginPath();
    for (let i = 0; i < list.length; i++) {
     const s = list[i];
     if (s.isTreeCurve || s.nearVertical) {
      const midY = (s.y1 + s.y2) * 0.5;
      const bowX = s.nearVertical ? (s.li % 2 === 0 ? 1 : -1) * Math.min(34, 16 + (s.li % 3) * 8) : 0;
      ctx.moveTo(s.x1, s.y1);
      ctx.bezierCurveTo(s.x1 + bowX, midY, s.x2 + bowX, midY, s.x2, s.y2);
      if (drawArrows && (s.isNoteEdge || s.l.type === 'prereq' || s.l.type === 'extend')) {
       const ang = s.isTreeCurve && !s.nearVertical ? (s.y2 > s.y1 ? Math.PI * 0.5 : -Math.PI * 0.5) : Math.atan2(s.y2 - midY || s.y2 - s.y1, s.x2 - (s.x2 + bowX) || s.x2 - s.x1);
       arrowTarget.push([s.x2, s.y2, ang, Math.max(5, s.l.b.r * k) + 5]);
      }
     } else {
      ctx.moveTo(s.x1, s.y1);
      ctx.lineTo(s.x2, s.y2);
      if (drawArrows && (s.isNoteEdge || s.l.type === 'prereq' || s.l.type === 'extend')) {
       const ang = Math.atan2(s.y2 - s.y1, s.x2 - s.x1);
       arrowTarget.push([s.x2, s.y2, ang, Math.max(5, s.l.b.r * k) + 5]);
      }
     }
    }
    ctx.stroke();
    ctx.restore();
   };

   const baseBgAlpha = hasFocus ? 0.08 : denseGraph ? (w <= 560 ? 0.19 : 0.24) : 0.46;
   traceBatch(bgNormal, C.ink3, denseGraph ? 0.9 : 1.15, baseBgAlpha, null, arrowBuckets.normal);
   traceBatch(bgNote, C.accent, 1.25, hasFocus ? 0.18 : 0.72, null, arrowBuckets.normal);
   traceBatch(bgCross, C.idea, denseGraph ? 0.9 : 1.1, hasFocus ? 0.08 : denseGraph ? 0.22 : 0.38, [2.5, 4], arrowBuckets.normal);
   traceBatch(bgAi, C.ink3, denseGraph ? 0.85 : 1.05, hasFocus ? 0.06 : denseGraph ? 0.14 : 0.28, [4, 4], arrowBuckets.normal);
   traceBatch(fgEdges, C.accent, 2.1, 0.92, null, arrowBuckets.focus);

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
   const tiers = [[], [], [], []];
   for (let i = 0; i < this.nodes.length; i++) {
    const n = this.nodes[i];
    if (!lastVis.has(n.id)) continue;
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
      !this.expandedSubjects.has(n.subject || '通用') &&
      (n._subjectTotal || 0) > 1;
     const isExpandedHub =
      effectiveCollapsed &&
      n._isSubjectHub &&
      this.expandedSubjects.has(n.subject || '通用') &&
      (n._subjectTotal || 0) > 1;
     const isNoteNode = Boolean(n.kind === 'note' || n.source_kind === 'note' || n.note_path);
     const baseR = isFoldedHub
      ? foldedHubScreenR(n._subjectTotal)
      : Math.max(6.2, Math.min(14.5, (n.r * 0.76 + 1.4) * k));
     const r = baseR * n._visScale * enterScale;
     const col = this.colorMode === 'subject' ? (n.kind === 'idea' ? C.idea : subjColor(n.subject)) : masteryColor(n);
     const nodeAlpha = (isFocus || is1Hop ? 1.0 : hasFocus ? (is2Hop ? 0.56 : 0.24) : 1.0) * enterAlpha;

     ctx.globalAlpha = nodeAlpha;

     if (isFocus) {
      const [ar, ag, ab] = C.accentRgb;
      ctx.beginPath();
      ctx.arc(x, y, r + 5.5, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${ar}, ${ag}, ${ab}, 0.13)`;
      ctx.fill();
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

     if (n.kind !== 'idea' && (n.mastery || 0) > 0) {
      ctx.beginPath();
      ctx.arc(x, y, r + 3.1, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(1, n.mastery));
      ctx.strokeStyle = col;
      ctx.lineWidth = isFocus ? 2.0 : 1.65;
      ctx.stroke();
     }

     ctx.beginPath();
     if (isNoteNode) {
      const sq = r * 1.88;
      const radCorner = Math.max(3, r * 0.45);
      if (ctx.roundRect) ctx.roundRect(x - sq / 2, y - sq / 2, sq, sq, radCorner);
      else ctx.rect(x - sq / 2, y - sq / 2, sq, sq);
     } else {
      ctx.arc(x, y, r, 0, Math.PI * 2);
     }
     ctx.fillStyle = C.elev;
     ctx.fill();
     const useDash = n.status === 'new' && !isFocus && !isNoteNode && !this._isInteracting;
     if (useDash) ctx.setLineDash([2.5, 2.5]);
     ctx.lineWidth = isFocus ? 2.35 : is1Hop || isNoteNode ? 1.85 : 1.45;
     ctx.strokeStyle = isFocus ? C.accent : col;
     ctx.stroke();
     if (useDash) ctx.setLineDash([]);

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

   // 4. 智能分级文字标签层（仅对屏幕内可见节点排序 + 预缓存测宽 + 空间网格 O(1) 防碰撞 + 拖拽缩放 LOD）
   if (k >= 0.16 || effectiveCollapsed) {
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
      else if (effectiveCollapsed && n._isSubjectHub && !this.expandedSubjects.has(n.subject || '通用') && (n._subjectTotal || 0) > 1) {
       sc = 1100 + (n._subjectTotal || 1) * 14 + (n._subjectLearning || 0) * 30;
      } else if (tIdx === 2) {
       sc = 900 + (n._degree || 0) * 10;
      } else if (tIdx === 1) {
       sc = 260 + (n._degree || 0) * 8;
      } else {
       const noteBonus = n.kind === 'note' || n.source_kind === 'note' || n.note_path ? 160 : 0;
       const stBonus = n.kind === 'idea' ? 110 : n.status === 'learning' ? 120 : n.status === 'review' ? 85 : n.status === 'mastered' ? 75 : 0;
       sc = noteBonus + stBonus + (n._degree || 0) * 16 + (n.importance || 0) * 35;
      }
      scoredVis.push({ n, sc, tIdx });
     }
    }
    scoredVis.sort((a, b) => b.sc - a.sc);

    // 空间网格碰撞表（cell 96x40px，将 O(N^2) 降为 O(1)）
    const gridMap = new Map();
    const cellW = 96;
    const cellH = 40;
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

    const hubCircleRects = [];
    if (w <= 560 && effectiveCollapsed) {
     for (let i = 0; i < scoredVis.length; i++) {
      const hn = scoredVis[i].n;
      if (!hn._isSubjectHub) continue;
      const hr = foldedHubScreenR(hn._subjectTotal) + 2;
      hubCircleRects.push({ id: hn.id, rect: [hn._sxDraw - hr, hn._syDraw - hr, hn._sxDraw + hr, hn._syDraw + hr] });
     }
    }

    const seenLabels = new Set();
    const isNarrowCv = w <= 560;
    const denseFoldedHubs = effectiveCollapsed && scoredVis.length > 8;
    // 大图交互中（平移/缩放时）启用轻量 LOD：只画前 48 个核心标签保 60fps，松手 130ms 自动补全满清晰度
    const maxLabels = this._isInteracting && this.nodes.length > 140 ? 48 : 180;
    let drawnLabels = 0;

    for (let idxL = 0; idxL < scoredVis.length; idxL++) {
     if (drawnLabels >= maxLabels) break;
     const { n, sc: score, tIdx } = scoredVis[idxL];
     if (!hasFocus && !effectiveCollapsed && k < 0.56 && score < 38 && this.nodes.length > 18) continue;
     if (hasFocus && score < 240 && k < 0.72 && this.nodes.length > 16) continue;

     const x = n._sxDraw;
     const y = n._syDraw;
     const isFocus = tIdx === 3;
     const is1Hop = tIdx === 2;
     const is2Hop = tIdx === 1;
     const isSubjFoldedHub = effectiveCollapsed && n._isSubjectHub && !this.expandedSubjects.has(n.subject || '通用') && (n._subjectTotal || 0) > 1;
     const r = isSubjFoldedHub
      ? foldedHubScreenR(n._subjectTotal) * (n._visScale || 1)
      : Math.max(6.2, Math.min(14.5, (n.r * 0.76 + 1.4) * k)) * (n._visScale || 1);
     const rawName = isSubjFoldedHub ? cleanGraphSubject(n.subject || '通用') : String(n.name || '').trim();
     const dedupKey = rawName.toLowerCase();
     if (!isFocus && !isSubjFoldedHub && seenLabels.has(dedupKey)) continue;

     const isLargeHub = isSubjFoldedHub && (n._subjectTotal || 0) >= 18;
     const isHub = (n._degree || 0) >= 4 || n.kind === 'idea' || isSubjFoldedHub;
     const fontSize = isFocus
      ? isNarrowCv ? 11 : 13.5
      : isLargeHub
      ? isNarrowCv ? 10.2 : 13.5
      : is1Hop || isHub
      ? isNarrowCv ? 9.8 : 12.5
      : isNarrowCv ? 9.6 : 11.8;
     const fontStr = `${isFocus || is1Hop || isHub ? '600' : '500'} ${fontSize}px Inter, sans-serif`;

     const { lines, maxLineW } = getLabelLayout(rawName, isNarrowCv, isSubjFoldedHub, fontStr, fontSize);
     const maxBoxCap = isNarrowCv && isSubjFoldedHub ? Math.min(114, w / 3 - 8) : w - 20;
     const boxW = Math.min(maxBoxCap, maxLineW + (isNarrowCv ? 8 : 14));
     const lineH = isNarrowCv ? 12.2 : 16.5;
     const boxH = lines.length * lineH + (isNarrowCv ? 3 : 5);
     const bx = Math.max(8, Math.min(w - boxW - 8, x - boxW / 2));
     let by = y + r + (isNarrowCv ? 2.5 : 6);
     if (!isSubjFoldedHub && by + boxH > h - legendSafeBot) {
      by = y - r - boxH - 6;
     }
     by = Math.max(hudSafeTop + 2, Math.min(h - legendSafeBot - boxH - 2, by));
     let rect = [bx - 4, by - 2, bx + boxW + 4, by + boxH + 3];

     const hitsHubCircle = (rc) =>
      hubCircleRects.length > 0 &&
      hubCircleRects.some((hc) => hc.id !== n.id && !(rc[2] < hc.rect[0] || rc[0] > hc.rect[2] || rc[3] < hc.rect[1] || rc[1] > hc.rect[3]));

     if (isSubjFoldedHub && denseFoldedHubs && !isFocus) {
      if (hasCollision(rect) || hitsHubCircle(rect)) {
       // 折叠学科泡泡较多时尝试把文字改放到泡泡上方，仍重叠则让位给核心学科（悬停/放大可见）
       const altBy = Math.max(hudSafeTop + 2, y - r - boxH - (isNarrowCv ? 2.5 : 5));
       const altRect = [bx - 4, altBy - 2, bx + boxW + 4, altBy + boxH + 3];
       if (!hasCollision(altRect) && !hitsHubCircle(altRect)) {
        by = altBy;
        rect = altRect;
       } else {
        continue;
       }
      }
     } else {
      const collides = !isFocus && !isSubjFoldedHub && (hasCollision(rect) || hitsHubCircle(rect));
      if (collides) continue;
     }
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

     if ((k >= 1.25 || isFocus) && n.summary && isFocus) {
      const subTxt = n.summary.slice(0, 24) + (n.summary.length > 24 ? '…' : '');
      ctx.font = '11px Inter, sans-serif';
      ctx.fillStyle = C.ink2;
      const subY = Math.min(h - legendSafeBot - 4, by + boxH + 10);
      ctx.fillText(subTxt, bx + boxW / 2, subY, w - 20);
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

 // 列表 / 细线脉络树视图（1px 竖线主干、20px 缩进、选中时 220ms 仅描主干到当前项）
 renderListView() {
  const host = this.root?.querySelector('#graphListLayer');
  if (!host) return;
  const hud = this.root?.querySelector('.graph-hud-top');
  if (hud) {
   host.style.paddingTop = `${Math.max(100, Math.round(hud.getBoundingClientRect().height + 22))}px`;
  }
  const qLower = String(this.searchQuery || '').trim().toLowerCase();
  const listSource = qLower
   ? this.nodes.filter((n) => String(n.name || '').toLowerCase().includes(qLower) || String(n.subject || '').toLowerCase().includes(qLower))
   : this.nodes;
  const groups = new Map();
  for (const n of listSource) {
   const sb = n.kind === 'idea' ? '跨学科关联' : n.subject || '通用';
   if (!groups.has(sb)) groups.set(sb, []);
   groups.get(sb).push(n);
  }
  const entries = Array.from(groups.entries());
  const isMob = (window.innerWidth || 1280) <= 860;
  const maxStag = isMob ? 8 : 12;
  let globalIdx = 0;

  host.innerHTML = `
   <div class="kw-gtree-wrap">
    ${entries
     .map(([subj, arr]) => {
      const expanded = !this.collapsedSubjects || this.expandedSubjects.has(subj) || entries.length <= 3;
      const masteredCnt = arr.filter((x) => x.status === 'mastered' || (x.mastery || 0) >= 0.8).length;
      return `<section class="kw-gtree-group ${expanded ? 'is-open' : ''}" data-gt-subj="${esc(subj)}">
       <button type="button" class="kw-gtree-hd" data-gt-toggle="${esc(subj)}" aria-expanded="${expanded ? 'true' : 'false'}">
        <span class="kw-gtree-chev" aria-hidden="true">${ICONS.chevDown}</span>
        <span class="kw-gtree-subj">${esc(subj)}</span>
        <span class="kw-gtree-cnt kw-num">${masteredCnt}/${arr.length}</span>
       </button>
       <div class="kw-gtree-children">
        <div class="kw-gtree-branch-host">
         <svg class="kw-gtree-svg" aria-hidden="true"></svg>
         ${arr
          .map((n, localIdx) => {
           const rank = globalIdx++;
           const num = String(localIdx + 1).padStart(2, '0');
           const isSel = this.selected?.id === n.id;
           const shape = n.status === 'mastered' ? '○' : n.status === 'learning' || n.status === 'review' ? '□' : '△';
           const isNote = Boolean(n.kind === 'note' || n.source_kind === 'note' || n.note_path);
           const stagStyle = rank < maxStag ? `style="--gt-i:${rank}"` : '';
           return `<button type="button" class="kw-gtree-item ${isSel ? 'is-active' : ''} ${rank < maxStag ? 'is-stagger' : ''}" data-gt-node="${esc(n.id)}" ${stagStyle}>
            <span class="kw-gtree-num kw-num">${num}</span>
            <span class="kw-gtree-shape is-${esc(n.status || 'new')}" aria-hidden="true">${shape}</span>
            <span class="kw-gtree-name" data-no-i18n="1">${esc(n.name)}</span>
            ${isNote ? `<span class="chip accent" style="font-size:10px;padding:1px 5px">笔记</span>` : ''}
            <span class="kw-gtree-pct kw-num">${Math.round((n.mastery || 0) * 100)}%</span>
           </button>`;
          })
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
    if (willOpen) this.expandedSubjects.add(sb);
    else this.expandedSubjects.delete(sb);
    requestAnimationFrame(() => this._drawListBranchTrace(sec));
   };
  });

  host.querySelectorAll('[data-gt-node]').forEach((btn) => {
   btn.onclick = () => {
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

 _closeDrawer() {
  const drawer = this.root?.querySelector('#graphDrawer');
  const backdrop = this.root?.querySelector('#graphDrawerBackdrop');
  const overlay = this.root?.querySelector('#graphNoteOverlay');
  this.selected = null;
  this.pathIds = [];
  this._branchAnim = null;
  this.requestRender();
  if (overlay) overlay.classList.add('hidden');
  if (backdrop) {
   backdrop.style.setProperty('--overlay-alpha', '0');
   setTimeout(() => backdrop.classList.add('hidden'), 180);
  }
  if (!drawer || drawer.classList.contains('hidden')) return;
  drawer.classList.remove('is-open');
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  const reduced = motion === 0 || Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
  if (reduced) {
   drawer.classList.add('hidden');
   return;
  }
  const anim = drawer.animate(
   [{ opacity: 1, transform: 'scale(1)' }, { opacity: 0, transform: 'scale(0.92)' }],
   { duration: 200, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards' }
  );
  anim.onfinish = () => {
   drawer.classList.add('hidden');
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
  const wasHidden = drawer.classList.contains('hidden');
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
  if (!isMob) {
   const dw = Math.min(356, Math.max(290, Math.round(stageR.width * 0.32)));
   drawer.style.left = 'auto';
   drawer.style.right = '14px';
   drawer.style.top = '76px';
   drawer.style.width = `${dw}px`;
  } else {
   drawer.style.removeProperty('left');
   drawer.style.removeProperty('right');
   drawer.style.removeProperty('top');
   drawer.style.removeProperty('width');
  }
  const rels = this.links.filter((l) => l.src === node.id || l.dst === node.id);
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
   <div class="kw-gd-body">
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
       <button type="button" class="btn sm ${node.status === 'mastered' ? 'on' : 'primary'}" id="btnMarkConceptMastered" title="显式手标为已掌握（立即生效，后续错题仍温和回调提醒）">${node.status === 'mastered' ? '已标为学会 ✓' : '标为学会'}</button>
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
            ? `<button type="button" class="btn sm ghost" data-confirm-link="${l.id}" data-ok="1" title="确认 AI 关联">✓</button>
              <button type="button" class="btn sm ghost" data-confirm-link="${l.id}" data-ok="0" title="拒绝">✕</button>`
            : ''
          }
         </div>`;
        })
        .join('')
      : `<div class="tiny">暂无相连关系</div>`
    }
   </div>
  `;

  const reduced = this._isReducedMotion();
  if (wasHidden && !reduced) {
   const dr = drawer.getBoundingClientRect();
   const dx = isMob ? 0 : Math.max(-280, Math.min(280, originX - (dr.left - stageR.left + dr.width * 0.5)));
   const dy = isMob ? 24 : Math.max(-240, Math.min(240, originY - (dr.top - stageR.top + dr.height * 0.5)));
   drawer.animate(
    [
     { opacity: 0, transform: `translate(${dx}px, ${dy}px) scale(${isMob ? 0.96 : 0.24})` },
     { opacity: 1, transform: 'translate(0, 0) scale(1)' },
    ],
    { duration: 320, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
   );
   const bodyEl = drawer.querySelector('.kw-gd-body');
   bodyEl?.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, delay: 110, fill: 'backwards', easing: 'ease-out' });
  }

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
    labelText: `已手动标为学会：${node.name}`,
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
      const evLine = `自动双证据：理解/测验 ${req.active_verified ? '✓ 已通过' : '○ 待验证'} · 关联笔记 ${req.note_written ? '✓ 已沉淀' : '○ 待补充'}`;
      const srcLine = `归因来源：${attrLbl}${req.behavior_stage ? `（${req.behavior_stage}）` : ''}`;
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
  drawer.querySelector('#btnCollapseNodeSubject')?.addEventListener('click', () => {
   const sb = node.subject || '通用';
   this.expandedSubjects.delete(sb);
   this._closeDrawer();
   this.updateMasteryHud();
   this.fitCamera();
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
  overlay.classList.remove('hidden');
  overlay.innerHTML = `<div class="gno-head"><b>${esc(node.name)}</b><span class="tiny">正在载入关联笔记与资料…</span></div>`;
  let res;
  try {
   res = await api.get(`/api/graph/concepts/${encodeURIComponent(node.id)}/source`);
  } catch (e) {
   overlay.innerHTML = `<div class="gno-head"><b>${esc(node.name)}</b><button type="button" class="icon-btn" id="btnCloseGno" aria-label="关闭叠览窗">✕</button></div><div class="gno-body tiny">${esc(e.message || '读取失败')}</div>`;
   overlay.querySelector('#btnCloseGno')?.addEventListener('click', () => { overlay.classList.add('hidden'); });
   return;
  }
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
     <button type="button" class="icon-btn" id="btnCloseGno" title="关闭叠览窗" aria-label="关闭叠览窗" style="width:26px;height:26px">✕</button>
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

 openAddConceptModal() {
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
      <input class="input" id="gcSubj" value="核心主线" placeholder="例如：嵌入式 / 数学 / 计算机">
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
     const subject = mRoot.querySelector('#gcSubj').value.trim() || '通用';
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
  const toWorld = (sx, sy) => [
   (sx - cv.clientWidth / 2) / this.cam.k + this.cam.x,
   (sy - cv.clientHeight / 2) / this.cam.k + this.cam.y,
  ];
  const hitNode = (sx, sy, isTouch = false) => {
   const [wx, wy] = toWorld(sx, sy);
   const pad = (isTouch ? 20 : 11) / this.cam.k;
   const vis = this._lastVisibleIds;
   const w = this._lastCanvasW || cv.clientWidth || 1024;
   for (let i = this.nodes.length - 1; i >= 0; i--) {
    const n = this.nodes[i];
    if (vis && !vis.has(n.id)) continue;
    const isFoldedHub =
     this.layout === 'force' &&
     this.collapsedSubjects &&
     !this.onlyIsolated &&
     this.scopeHops === 0 &&
     !this.searchQuery &&
     n._isSubjectHub &&
     !this.expandedSubjects.has(n.subject || '通用') &&
     (n._subjectTotal || 0) > 1;
    const hitR = isFoldedHub
     ? (w <= 560
        ? Math.max(11, Math.min(22, 8 + Math.sqrt(n._subjectTotal || 1) * 1.4))
        : Math.max(13, Math.min(31, 9 + Math.sqrt(n._subjectTotal || 1) * 3.1))) / this.cam.k
     : n.r;
    if (Math.hypot(n.x - wx, n.y - wy) <= hitR + pad) return n;
   }
   return null;
  };

  const pointers = new Map();
  let pinchDist0 = 0;
  let pinchK0 = this.cam.k;
  let drag = null;

  cv.addEventListener('pointerdown', (e) => {
   e.preventDefault();
   try { cv.setPointerCapture?.(e.pointerId); } catch {}
   pointers.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
   if (pointers.size === 2) {
    const pts = Array.from(pointers.values());
    pinchDist0 = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
    pinchK0 = this.cam.k;
    drag = null;
    return;
   }
   const nd = hitNode(e.offsetX, e.offsetY, e.pointerType === 'touch');
   drag = { nd, sx: e.offsetX, sy: e.offsetY, cx: this.cam.x, cy: this.cam.y, lastWx: nd?.x || 0, lastWy: nd?.y || 0, moved: false };
   if (nd) {
    this.morphAlpha = 0;
    this.draggingNode = nd;
    this._coupledWeights = this._buildCouplingWeights(nd);
    this.simAlpha = 1.0;
   }
   cv.style.cursor = 'grabbing';
  });
  cv.addEventListener('pointermove', (e) => {
   if (pointers.has(e.pointerId)) {
    pointers.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
   }
   if (pointers.size === 2 && pinchDist0 > 0) {
    const pts = Array.from(pointers.values());
    const d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
    const nk = Math.max(0.28, Math.min(3.2, pinchK0 * (d / pinchDist0)));
    this._markInteracting();
    this._glideCameraTo(this.cam.x, this.cam.y, nk, { immediate: true });
    return;
   }
   if (drag) {
    const dx = e.offsetX - drag.sx;
    const dy = e.offsetY - drag.sy;
    if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
    this._markInteracting();
    if (drag.nd) {
     const [wx, wy] = toWorld(e.offsetX, e.offsetY);
     const ddx = wx - drag.nd.x;
     const ddy = wy - drag.nd.y;
     drag.nd.x = wx;
     drag.nd.y = wy;
     drag.nd.tx = wx;
     drag.nd.ty = wy;
     drag.nd.vx = 0;
     drag.nd.vy = 0;
     this.simAlpha = 1.0;
     // 同步柔顺牵移关联邻居的均衡锚点，使拉动子图呈现自然的弹性跟随并在松手后顺滑落位
     this._coupledWeights.forEach((w, id) => {
      if (id === drag.nd.id) return;
      const nb = this.byId.get(id);
      if (nb) {
       const follow = w > 0.8 ? 0.42 : 0.16;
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
    this._pointerScreen = { x: e.offsetX, y: e.offsetY, inside: true };
    const nextHover = hitNode(e.offsetX, e.offsetY);
    const hoverChanged = nextHover !== this.hover;
    this.hover = nextHover;
    cv.style.cursor = this.hover ? 'pointer' : 'grab';
    const motion = Number(document.documentElement.dataset.motion ?? 2);
    if (hoverChanged || (this.gridMode === 'dots' && motion >= 3)) {
     this.requestRender();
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
  const endPtr = (e) => {
   pointers.delete(e.pointerId);
   if (pointers.size < 2) pinchDist0 = 0;
   if (drag && !drag.moved && pointers.size === 0) {
    const nd = drag.nd;
    const subjKey = nd?.subject || '通用';
    const canToggleCluster =
     nd &&
     this.layout === 'force' &&
     this.collapsedSubjects &&
     !this.onlyIsolated &&
     this.scopeHops === 0 &&
     !this.searchQuery &&
     nd._isSubjectHub &&
     (nd._subjectTotal || 0) > 1;
    if (canToggleCluster && !this.expandedSubjects.has(subjKey)) {
     this.expandedSubjects.add(subjKey);
     this.updateMasteryHud();
     this._glideCameraTo(nd.x, nd.y, Math.max(this.cam.k, 0.85));
     toast(`已展开 ${cleanGraphSubject(subjKey)}（${nd._subjectTotal} 个节点，再点中心节点或上方按钮可收起）`, '○', 2400);
    } else if (canToggleCluster && this.expandedSubjects.has(subjKey)) {
     this.expandedSubjects.delete(subjKey);
     if (this.selected?.subject === nd.subject) this._closeDrawer();
     this.updateMasteryHud();
     this.fitCamera();
     toast(`已收起 ${cleanGraphSubject(subjKey)}`, '✓', 1800);
    } else {
     const r = cv.getBoundingClientRect();
     this._drawerOrigin = nd ? { x: r.left + e.offsetX, y: r.top + e.offsetY } : null;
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
    const [wxBefore, wyBefore] = toWorld(e.offsetX, e.offsetY);
    const factor = Math.exp(-e.deltaY * 0.0014);
    const nk = Math.max(0.28, Math.min(3.2, this.cam.k * factor));
    const nx = wxBefore - (e.offsetX - cv.clientWidth / 2) / nk;
    const ny = wyBefore - (e.offsetY - cv.clientHeight / 2) / nk;
    this._glideCameraTo(nx, ny, nk, { immediate: true });
   },
   { passive: false }
  );

  this.root.querySelector('#btnGraphZoomIn')?.addEventListener('click', () => {
   this._glideCameraTo(this.camTarget.x || this.cam.x, this.camTarget.y || this.cam.y, Math.min(3.2, this.cam.k * 1.28));
  });
  this.root.querySelector('#btnGraphZoomOut')?.addEventListener('click', () => {
   this._glideCameraTo(this.camTarget.x || this.cam.x, this.camTarget.y || this.cam.y, Math.max(0.28, this.cam.k / 1.28));
  });
  this.root.querySelector('#btnGraphZoomFit')?.addEventListener('click', () => this.fitCamera());
  const dispPanel = this.root.querySelector('#graphDisplayPanel');
  const dispBtn = this.root.querySelector('#btnGraphDisplayToggle');
  dispBtn?.addEventListener('click', (e) => {
   e.stopPropagation();
   this.displayPanelOpen = !this.displayPanelOpen;
   dispPanel?.classList.toggle('hidden', !this.displayPanelOpen);
   dispBtn.classList.toggle('on', this.displayPanelOpen);
  });
  const legendBox = this.root.querySelector('#graphLegendBox');
  const legendBtn = this.root.querySelector('#btnGraphLegendToggle');
  legendBtn?.addEventListener('click', (e) => {
   e.stopPropagation();
   const nextOpen = !legendBox?.classList.contains('is-open');
   legendBox?.classList.toggle('is-open', nextOpen);
   legendBtn.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
  });
  cv.addEventListener('pointerdown', () => {
   if (this.displayPanelOpen) {
    this.displayPanelOpen = false;
    dispPanel?.classList.add('hidden');
    dispBtn?.classList.remove('on');
   }
   if (legendBox?.classList.contains('is-open')) {
    legendBox.classList.remove('is-open');
    legendBtn?.setAttribute('aria-expanded', 'false');
   }
  });
  this.root.querySelector('#btnGraphMoreMenu')?.addEventListener('click', (e) => {
   openPopover(
    e.currentTarget,
    [
     { value: 'refresh', icon: ICONS.refresh, label: '刷新知识网视图', sub: '重新载入最新概念节点与布局' },
     { value: 'pairs', icon: ICONS.modeFeynman, label: '易混概念成对辨析', sub: '挑出相近易混淆的知识点两两对比边界' },
     { value: 'curate', icon: ICONS.sparkles, label: 'AI 整理知识网（提案入草稿箱）', sub: '按脏社区常量窗口查重合并、补连边并经 DAG 护栏检验' },
     { value: 'health', icon: ICONS.tune, label: '图谱健康体检', sub: '检查悬空笔记、孤立率、环路与近似重复 Tag' },
     { value: 'sync', icon: ICONS.refresh, label: '同步带 Tag 笔记并清幽灵', sub: '同步全部 #Tag 笔记并回收已删笔记残留节点' },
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
    { headerTitle: '知识脉络工具', width: 268 }
   );
  });

  this.root.querySelector('#graphDrawerBackdrop')?.addEventListener('click', () => this._closeDrawer());
  if (this._escHandler) window.removeEventListener('keydown', this._escHandler);
  this._escHandler = (e) => {
   if (e.key === 'Escape' && this.selected && this.root?.classList.contains('active')) {
    this._closeDrawer();
   }
  };
  window.addEventListener('keydown', this._escHandler);

  this.root.querySelector('#gLayoutSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-l]');
   if (!b) return;
   const target = b.dataset.l;
   this.root.querySelectorAll('#gLayoutSeg button').forEach((x) => x.classList.toggle('on', x === b));
   const listLayer = this.root.querySelector('#graphListLayer');
   const zoomEl = this.root.querySelector('.graph-zoom-ctrl');
   const legendEl = this.root.querySelector('.graph-legend-box');
   if (target === 'list') {
    this.viewMode = 'list';
    listLayer?.classList.remove('hidden');
    zoomEl?.classList.add('hidden');
    legendEl?.classList.add('hidden');
    this.renderListView();
   } else {
    this.viewMode = 'graph';
    listLayer?.classList.add('hidden');
    zoomEl?.classList.remove('hidden');
    legendEl?.classList.remove('hidden');
    this.applyLayout(target);
   }
  });
  this.root.querySelector('#gGridSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-gm]');
   if (!b) return;
   this.gridMode = b.dataset.gm || 'dots';
   this.root.querySelectorAll('#gGridSeg button').forEach((x) => x.classList.toggle('on', x === b));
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
  this.root.querySelector('#gScopeSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-hops]');
   if (!b) return;
   this.scopeHops = Number(b.dataset.hops || 0);
   this.root.querySelectorAll('#gScopeSeg button').forEach((x) => x.classList.toggle('on', x === b));
   if (this.scopeHops > 0 && !this.selected && this.nodes[0]) {
    this.selected = this.nodes[0];
    this.renderDrawer(this.selected);
   }
   this.requestRender();
   toast(this.scopeHops === 0 ? '已切换为全局知识脉络' : `已切换为局部 ${this.scopeHops} 跳邻域视图`, '○');
  });
  this.root.querySelector('#gColorSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-cm]');
   if (!b) return;
   this.colorMode = b.dataset.cm || 'mastery';
   this.root.querySelectorAll('#gColorSeg button').forEach((x) => x.classList.toggle('on', x === b));
   this.requestRender();
  });
  this.root.querySelector('#gIsolatedChk')?.addEventListener('change', (e) => {
   this.onlyIsolated = Boolean(e.target.checked);
   this.requestRender();
  });
  this.root.querySelector('#gShowAiChk')?.addEventListener('change', (e) => {
   this.showAI = Boolean(e.target.checked);
   this.requestRender();
  });
  this.root.querySelector('#gQuickSearchInp')?.addEventListener('input', (e) => {
   this.searchQuery = String(e.target.value || '');
   if (this.viewMode === 'list') this.renderListView();
   else this.requestRender();
  });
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
   if (isMobileUnconfigured()) {
    await this.reloadData();
    toast('已从手机同步缓存刷新知识网（如需重新从全库抽取概念，请在电脑同步）', '◎', 3200);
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
    await this.app.chat?.daily?.load(true);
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

 async openCurateGraphModal() {
  if (isMobileUnconfigured()) {
   toast('手机离线模式暂不支持服务端 AI 知识网整理，请连接电脑端使用', '!');
   return;
  }
  toast('AI 正在按脏社区常量窗口扫描知识网…', '✓');
  let res;
  try {
   res = await api.post('/api/graph/curate', { stage_to_drafts: true });
  } catch (e) {
   toast(e?.message || '整理知识网失败', '✕');
   return;
  }
  const ops = res?.ops || [];
  const draft = res?.draft || null;
  openModal({
   title: 'AI 知识网局域整理提案',
   width: 580,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny">已扫描 ${Number(res?.communities_scanned || 0)} 个活跃社区（常量窗口 + DAG 无环与度数硬护栏），产出 <b>${ops.length}</b> 项整理建议${draft ? '（已暂存草稿箱）' : ''}：</div>
     ${
      ops.length
       ? `<div style="display:grid;gap:8px;max-height:44vh;overflow-y:auto">
          ${ops
           .map(
            (op) => `<div class="card" style="padding:10px 12px">
             <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="chip accent">${esc(op.op === 'merge_tags' ? '合并同义 Tag' : op.op === 'add_link' ? '补充有向关系' : op.op === 'retype_link' ? '修正边类型' : '修剪旧边')}</span>
              <b style="font-size:13px">${esc(op.op === 'merge_tags' ? `${op.drop_name} → ${op.keep_name}` : op.op === 'add_link' ? `${op.src_name} → ${REL_LABEL[op.type] || op.type} → ${op.dst_name}` : op.link_id || '')}</b>
             </div>
             <div class="tiny" style="margin-top:4px">${esc(op.reason || '')}</div>
            </div>`
           )
           .join('')}
         </div>`
       : `<div class="tiny" style="padding:14px;border:1px dashed var(--line);border-radius:var(--radius-sm)">当前知识网结构干净，暂未发现需要合并的同义 Tag 或缺失关键边。</div>`
     }
    </div>
   `,
   footHTML: `
    <button type="button" class="btn" id="btnCloseCurateModal">稍后在草稿箱审阅</button>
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
      toast(`已应用 ${done?.committed?.applied_count ?? ops.length} 项知识网整理提案`, '✓');
     } catch (e) {
      toast(e?.message || '执行整理提案失败', '✕');
     }
    });
   },
  });
 }

 async openGraphHealthModal() {
  if (isMobileUnconfigured()) {
   toast('请连接电脑端查看图谱健康体检', '!');
   return;
  }
  let h;
  try {
   h = await api.get('/api/graph/health');
  } catch (e) {
   toast(e?.message || '获取图谱体检失败', '✕');
   return;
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
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">悬空笔记</div><b class="mono kw-num" style="font-size:20px">${Number(h?.dangling_count ?? 0)}</b></div>
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">先修环路</div><b class="mono kw-num" style="font-size:20px">${Number(h?.prereq_cycle_count ?? 0)}</b></div>
      <div class="card" style="padding:10px;text-align:center"><div class="tiny">宽泛章节</div><b class="mono kw-num" style="font-size:20px">${Number(h?.coarse_count ?? 0)}</b></div>
     </div>
     <div class="tiny">概念总数 ${Number(h?.total_concepts ?? 0)} · 连边 ${Number(h?.total_links ?? 0)} · 笔记-Tag 绑定 ${Number(h?.total_note_bindings ?? 0)} · 孤立节点 ${Number(h?.isolated_count ?? 0)}（${Math.round(Number(h?.isolated_ratio ?? 0) * 100)}%）</div>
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
       b.textContent = '已拆细 ✓';
       await this.reloadData();
       toast(`已将「${c.name}」拆细为 ${res?.path?.length || 0} 个原子知识点`, '✓');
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
       b.textContent = '已合并 ✓';
       await this.reloadData();
       toast(`已合并「${d.drop_name}」至「${d.keep_name}」并同步笔记标签`, '✓');
      } catch (e) {
       toast(e?.message || '合并失败', '✕');
      }
     };
    });
   },
  });
 }
}
