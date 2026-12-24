/* 知络 KnowWeave · 主界面每日推荐形态渲染器
  - 集成动态旋转五瓣花交互导航 (mountPetalWheel)：花瓣旋转，点击任意花瓣绽放变形切入对应模块
  - 完整支持零用户信息的纯净空状态与一键制定/AI拆解学习目标
  - 数据全部复用 /api/learn/* 与 /api/graph/*，并支持离线缓存兜底
*/
import { api, cacheGet, cacheSet, getApiBase, isDesktopConnected, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang, t, translateUiString } from './i18n.js?v=84';
import { hasConfiguredDirectModel } from './mobile_direct_llm.js?v=84';
import {
 autoDiscoverAndSyncLan,
 getPendingSyncConflicts,
 getSyncedBundle,
 recordLocalCardReviewForSync,
 recordLocalPlanCompletionForSync,
} from './sync_manager.js?v=84';
import { esc, toast, openModal, openPopover, enhanceSelects, openServerConfigModal, stripThinkingText, renderStatusMark } from './ui.js?v=84';
import { renderMarkdown, renderInlineMath, truncateMathSafe } from './markdown.js?v=84';
import { getOriginFromEvent } from './transitions.js?v=84';
import { openGoalPlannerModal, openOnboardingModal, syncGlobalDemoModeIndicator } from './onboarding_goals.js?v=84';
import { ICONS } from './icons.js?v=84';
import { buildUnifiedTodayRecs, saveTodayClaim, recordConceptBehaviorEvent, cleanSubjectLabel, cleanReasonText } from './today_rec_store.js?v=84';
import { mountEmptyStarfield } from './starfield_empty.js?v=84';
import {
 HOME_LAYOUT_MODULES,
 HOME_LAYOUT_PRESETS,
 HOME_LAYOUT_SIZE_MAP,
 cloneDefaultHomeLayout,
 getHomeLayoutFlatBounds,
 getHomeLayoutPreset,
 moveHomeLayoutItemFlat,
 reorderHomeLayoutItem,
 setHomeLayoutSize,
 splitHomeLayout,
 toggleHomeLayoutItem,
} from './home_layout.js?v=84';
import {
  BLOCK_SYM,
  BLOCK_COLOR,
  cleanBracketNoise,
  cleanPackBoilerplate,
  distillConceptShort,
  inferTrueDiscipline,
  areSameTopicOrDiscipline,
  extractDomainFromName,
  formatCleanInsight,
  svgNameLines,
  svgNameTspans,
  renderPathMedallionSVG,
  statusShapeSVG,
  statusColor,
  daysUntil,
  sanitizeRecommendationReason,
} from './daily_home_helpers.js?v=84';

export class DailyHomeController {
 constructor(chatCtrl) {
  this.chat = chatCtrl;
  this.app = chatCtrl.app;
  this.data = null;
  this.cardIdx = 0;
  this.offline = false;
  this.loading = false;
  this._calMonthOffset = 0;
  this._calSelectedDate = null;
  this._calDayCache = {};
  this._calMonthCache = {};
  this._planDrawerOpen = false;
  this._dirty = false;
  this._insightIdx = 0;
  this._expandFullPath = false;
  this._liveRefreshTimer = 0;
  this._lastLiveUpdateSource = '';
  this._lastLiveUpdateAt = 0;
  this._editLayoutMode = false;
  this._draggingBentoId = '';
  this._foldedCards = new Set();
  this._expandedPlanIdx = null;
  if (typeof window !== 'undefined' && !window.__kwDailyDirtyBound) {
   window.__kwDailyDirtyBound = true;
   const markDirtyAndMaybeRefresh = (source = '') => {
    this._dirty = true;
    this._calDayCache = {};
    this._calMonthCache = {};
    if (source) {
     this._lastLiveUpdateSource = source;
     this._lastLiveUpdateAt = Date.now();
    }
    const isDailyVisible =
     this.app?.currentView === 'chat' &&
     this.chat?.homeMode === 'daily';
    const dailyEl = document.getElementById('homeDailyLayer');
    if (isDailyVisible && dailyEl?.isConnected) {
     clearTimeout(this._liveRefreshTimer);
     this._liveRefreshTimer = setTimeout(async () => {
      this._dirty = false;
      await this.load(true).catch(() => {});
      const liveEl = document.getElementById('homeDailyLayer');
      if (this.app?.currentView === 'chat' && this.chat?.homeMode === 'daily' && liveEl?.isConnected) {
       this.renderInto(liveEl);
      }
     }, 400);
    }
   };
   window.addEventListener('kw:daily-dirty', () => markDirtyAndMaybeRefresh('dirty'));
   window.addEventListener('kw:learning-updated', (ev) => markDirtyAndMaybeRefresh(ev?.detail?.source || 'activity'));
   window.addEventListener('kw:home-layout-changed', () => {
    const dailyEl = document.getElementById('homeDailyLayer');
    if (this.data && dailyEl?.isConnected) {
     this.renderInto(dailyEl);
    }
   });
   window.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape' || !this._editLayoutMode) return;
    const modalRoot = document.getElementById('modalRoot');
    if (modalRoot && !modalRoot.classList.contains('hidden')) return;
    const isDailyVisible = this.app?.currentView === 'chat' && this.chat?.homeMode === 'daily';
    if (!isDailyVisible) return;
    ev.preventDefault();
    this.setEditLayoutMode(false);
   });
  }
 }

 setEditLayoutMode(on, container = document.getElementById('homeDailyLayer')) {
  this._editLayoutMode = Boolean(on);
  this._draggingBentoId = '';
  if (this.data && container?.isConnected) {
   this.renderInto(container);
  }
 }

 _monthStrForOffset(offset = 0, now = this._logicalTodayDate || new Date()) {
  const base = now instanceof Date && !Number.isNaN(now.getTime()) ? now : new Date();
  const d = new Date(base.getFullYear(), base.getMonth() + Number(offset || 0), 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
 }

 async load(force = false) {
  if (this.loading && !force) return;
  const mySeq = (this._loadSeq = (this._loadSeq || 0) + 1);
  this.loading = true;
  try {
   const curMonth = this._monthStrForOffset(this._calMonthOffset || 0);
   const results = await Promise.allSettled([
    api.get('/api/learn/plan'),
    api.get('/api/learn/cards/due?limit=20'),
    api.get('/api/learn/wrong'),
    api.get('/api/learn/recommendations'),
    api.get('/api/learn/goals'),
    api.get('/api/learn/report'),
    api.get('/api/graph/insights?limit=16'),
    api.get('/api/graph/concepts'),
    api.get('/api/learn/today-queue?limit=32'),
    api.get('/api/learn/adaptive-home'),
    api.get('/api/learn/prereq-diagnostics'),
    api.get('/api/learn/cross-insights?limit=6'),
    api.get('/api/learn/extensions?limit=6'),
    api.get(`/api/learn/calendar?month=${encodeURIComponent(curMonth)}`),
    api.get('/api/learn/learning-paths?limit=16'),
   ]);

   if (mySeq !== this._loadSeq) return;
   const allFailed = results.every((r) => r.status === 'rejected');
   if (allFailed) {
    this.offline = true;
    const cached = cacheGet('daily_bundle');
    if (cached) {
     this.data = cached;
     return;
    }
   } else {
    this.offline = false;
   }

   const val = (i, fallback) => (results[i].status === 'fulfilled' ? results[i].value : fallback);
   const plan = val(0, { total_minutes: 0, blocks: [], progress: { done: 0, total: 0, ratio: 0 } });
   const cards = val(1, []);
   const wrong = val(2, []);
   const recs = val(3, []);
   const goals = val(4, []);
   const report = val(5, {
    minutes: 0,
    attempts: 0,
    correct: 0,
    accuracy: null,
    reviews: 0,
    wrong: { active: 0, graduated: 0 },
    daily: [],
    suggestions: [],
   });
   const insights = val(6, []);
   const concepts = val(7, []);
   let todayQueue = val(8, null);
   const adaptive = val(9, null);
   const prereqDiag = val(10, null);
   const crossInsights = val(11, null);
   const extensions = val(12, []);
   let calMonth = val(13, null);
   const learningPathsRaw = val(14, null);
   // 严格以服务端逻辑今日日期为准更新 _logicalTodayDate，防止浏览器墙钟跨月导致月历拉错月份
   const logicalIsoRaw = String(plan?.logical_today || plan?.date || todayQueue?.effective_today || report?.until || '').trim();
   const logicalIsoMatch = logicalIsoRaw.match(/^(\d{4})-(\d{2})-(\d{2})/);
   if (logicalIsoMatch) {
    this._logicalTodayDate = new Date(
     Number(logicalIsoMatch[1]),
     Number(logicalIsoMatch[2]) - 1,
     Number(logicalIsoMatch[3])
    );
   }
   const expectedMonth = this._monthStrForOffset(this._calMonthOffset || 0);
   if (!this.offline && expectedMonth && calMonth?.month !== expectedMonth) {
    try {
     const freshCal = await api.get(`/api/learn/calendar?month=${encodeURIComponent(expectedMonth)}`);
     if (freshCal?.month) calMonth = freshCal;
    } catch {}
   }
   if (calMonth?.month) {
    this._calMonthCache[calMonth.month] = calMonth;
   }
   if (!todayQueue) {
    todayQueue = await this._buildOfflineTodayQueue({ cards, wrong, concepts });
   }

   let learningPaths = learningPathsRaw && typeof learningPathsRaw === 'object'
    ? {
       tracks: Array.isArray(learningPathsRaw.tracks) ? learningPathsRaw.tracks : [],
       total_tracks: Number(learningPathsRaw.total_tracks || 0),
       recent_sessions: Array.isArray(learningPathsRaw.recent_sessions) ? learningPathsRaw.recent_sessions : [],
       active_id: learningPathsRaw.active_id || '',
       active_path: learningPathsRaw.active_path || null,
      }
    : { tracks: [], total_tracks: 0, recent_sessions: [], active_id: '', active_path: null };

   // 若用户刚手动切换过某条在学路径且该节点仍在候选中，则保留选中并拉取其最新路径（保留同主题合并分支）
   const selectedTrack = this._selectedPathId
    ? learningPaths.tracks.find((tr) => tr.id === this._selectedPathId)
    : null;
   if (
    selectedTrack &&
    this._selectedPathId !== learningPaths.active_id &&
    !this.offline
   ) {
    try {
     const incIds = Array.isArray(selectedTrack.merged_ids) ? selectedTrack.merged_ids.filter(Boolean) : [];
     const customDetail = incIds.length
      ? await api.get(`/api/learn/learning-paths/${encodeURIComponent(this._selectedPathId)}?include=${encodeURIComponent(incIds.join(','))}`)
      : await api.get(`/api/learn/learning-paths/${encodeURIComponent(this._selectedPathId)}`);
     if (customDetail) {
      learningPaths.active_id = this._selectedPathId;
      learningPaths.active_path = customDetail;
     }
    } catch {}
   } else if (learningPaths.active_id) {
    this._selectedPathId = learningPaths.active_id;
   }

   let pathConcepts = Array.isArray(learningPaths.active_path?.nodes) ? learningPaths.active_path.nodes : [];
   const activeGoals = (goals || []).filter((g) => g.active);
   const heroTarget = this._pickHeroConcept(plan, concepts, activeGoals.length ? activeGoals : goals);
   const pathTargetId = learningPaths.active_id || prereqDiag?.anchor?.id || heroTarget?.id;
   if (!pathConcepts.length && pathTargetId && !this.offline) {
    try {
     const pRes = await api.get(`/api/graph/path?target=${encodeURIComponent(pathTargetId)}`);
     pathConcepts = (pRes.concepts || []).filter(Boolean);
    } catch {}
   }

   if (mySeq !== this._loadSeq) return;
   this.data = {
    plan,
    cards,
    wrong,
    recs,
    goals,
    report,
    insights,
    concepts,
    pathConcepts,
    learningPaths,
    todayQueue,
    adaptive,
    prereqDiag: learningPaths.active_path?.diagnostics || prereqDiag,
    crossInsights,
    extensions,
    calMonth,
   };
   this._dirty = false;
   if (!this.offline) {
    cacheSet('daily_bundle', this.data);
   }
   if (this.cardIdx >= cards.length) this.cardIdx = 0;
  } finally {
   if (mySeq === this._loadSeq) {
    this.loading = false;
   }
  }
 }

 async _buildOfflineTodayQueue({ cards = [], wrong = [], concepts = [] }) {
  const bundle = await getSyncedBundle().catch(() => null);
  const localNotes = (bundle?.notes || []).filter((n) => !n.is_memory);
  let cfg = { exam_date: '', daily_minutes: 60, buffer_days: 3, rollover_hour: 0 };
  try {
   const raw = localStorage.getItem('kw_sprint_cfg_v1');
   if (raw) cfg = { ...cfg, ...JSON.parse(raw) };
  } catch {}
  const items = [];
  (cards || []).slice(0, 10).forEach((c) => {
   items.push({ id: `card:${c.id}`, kind: 'card', ref_id: c.id, title: truncateMathSafe(c.front || '复习卡', 56), subtitle: '到期闪卡复习', card: c });
  });
  (wrong || []).slice(0, 8).forEach((w) => {
   items.push({ id: `wrong:${w.question_id}`, kind: 'wrong', ref_id: w.question_id, title: truncateMathSafe(w.question?.stem || w.stem || '错题', 56), subtitle: '错题待重做', wrong: w });
  });
  (concepts || []).filter((c) => Number(c.mastery || 0) < 0.72).slice(0, 8).forEach((c) => {
   items.push({ id: `node:${c.id}`, kind: 'node', ref_id: c.id, title: c.name, subtitle: `掌握度 ${Math.round((c.mastery || 0) * 100)}%`, mastery: Math.round((c.mastery || 0) * 100), concept: c });
  });
  localNotes.slice(0, 6).forEach((n) => {
   items.push({ id: `note:${n.path}`, kind: 'note', ref_id: n.path, title: n.title || n.path, subtitle: '离线同步笔记待回顾' });
  });
  return {
   effective_today: new Date().toISOString().slice(0, 10),
   sprint_config: cfg,
   days_to_exam: null,
   in_pre_exam_buffer: false,
   counts: {
    cards: items.filter((x) => x.kind === 'card').length,
    wrong: items.filter((x) => x.kind === 'wrong').length,
    nodes: items.filter((x) => x.kind === 'node').length,
    notes: items.filter((x) => x.kind === 'note').length,
    total: items.length,
   },
   items,
  };
 }

 _pickHeroConcept(plan, concepts, goals) {
  const realConcepts = (concepts || []).filter((c) => c && c.kind !== 'idea');
  const findReal = (idOrName) => {
   const raw = String(idOrName || '').trim();
   if (!raw) return null;
   const low = raw.toLowerCase();
   return realConcepts.find((c) => String(c.id || '') === raw || String(c.name || '').trim().toLowerCase() === low) || null;
  };
  const newBlock =
   (plan?.blocks || []).find((b) => b.kind === 'new' && !b.done) ||
   (plan?.blocks || []).find((b) => b.kind === 'new');

  // 1) 若今日主线已实时切换到当前实质学习主题，优先返回该主题（即便概念尚未入图也绝不回退到旧预设专业）
  const ml = plan?.mainline || null;
  if (ml?.topic && ml.source === 'activity' && !plan?.pinned) {
   const mlHit = findReal(ml.concept_id) || findReal(ml.topic);
   if (mlHit) return mlHit;
   return {
    id: ml.concept_id || '',
    name: ml.topic,
    subject: ml.subject || newBlock?.subject || '',
    summary: ml.summary || newBlock?.detail || '已随当前学习主题实时切换今日主线',
    mastery: Number(newBlock?.mastery || 0),
    status: 'learning',
    _fromMainline: true,
   };
  }
  if (newBlock) {
   const refHit = findReal(newBlock.concept_id || newBlock.refs?.[0]) || findReal(newBlock.concept_name);
   if (refHit) return refHit;
   const cleanName = String(newBlock.concept_name || newBlock.title || '')
    .replace(/^(?:学习新概念|前置补漏)[：:\s]*/, '')
    .trim();
   if (cleanName) {
    return {
     id: newBlock.concept_id || '',
     name: cleanName,
     subject: newBlock.subject || '',
     summary: newBlock.detail || '',
     mastery: Number(newBlock.mastery || 0),
     status: newBlock.concept_status || 'learning',
    };
   }
  }
  const learning = realConcepts.filter((c) => c.status === 'learning');
  if (learning.length) return learning[0];
  const primaryGoal = goals?.length
   ? (goals.find((g) => g.is_primary || g.pinned || g.starred) || goals[0])
   : null;
  const goalConceptName = primaryGoal?.concepts?.[0];
  if (goalConceptName) {
   const hit = findReal(goalConceptName);
   if (hit) return hit;
  }
  return realConcepts[0] || null;
 }

 renderInto(container) {
  if (!container) return;
  this._stopAstroRaf?.();
  this._stopAstroRaf = null;
  this._stopInsightRaf?.();
  this._stopInsightRaf = null;
  const d = this.data || {
   plan: { total_minutes: 0, blocks: [], progress: { done: 0, total: 0, ratio: 0 } },
   cards: [],
   wrong: [],
   recs: [],
   goals: [],
   report: {
    minutes: 0,
    attempts: 0,
    correct: 0,
    accuracy: null,
    reviews: 0,
    wrong: { active: 0, graduated: 0 },
    daily: [],
    suggestions: [],
   },
   insights: [],
   concepts: [],
   pathConcepts: [],
  };
  const {
   plan,
   cards,
   wrong,
   recs,
   goals,
   report,
   insights,
   concepts,
   pathConcepts,
   adaptive: rawAdaptive,
   prereqDiag = null,
   crossInsights = null,
   extensions = [],
   calMonth = null,
  } = d;
  const adaptive = rawAdaptive || {
   stage_key: 'neutral',
   has_identity: false,
   stage_label: '纯净中立模式',
   headline: t('home.empty_title'),
   tagline: t('home.empty_sub'),
   recommended_block_minutes: 25,
   tone_badge: '节奏中 · 直接讲授 · 文字为主',
   active_strategy: { id: 'example_analogy', name: '例子先行+类比', label: '' },
   adapt_state: { pace: 'normal', label: '保持当前节奏' },
   prefs_summary: { rules_count: 0, rules_preview: [] },
   starter_prompts: [],
   calibration_chips: [
    { id: 'slower', label: '放慢·多举生活例子', desc: '降低单步难度，多举生活类比', active: false },
    { id: 'faster', label: '加快·加深原理推导', desc: '减少铺垫，直接推导与反例', active: false },
    { id: 'more_visual', label: '多配图解·直觉优先', desc: '关键步骤配图解流程图', active: false },
    { id: 'more_code', label: '多看代码与完整例题', desc: '代码与完整例题拆解', active: false },
    { id: 'more_socratic', label: '先提问引导我思考', desc: '苏格拉底追问启发自推', active: false },
   ],
  };

  const lang = getUiLang();
  const tx = (zh, en, ja) => (lang === 'en' ? en : lang === 'ja' ? ja : zh);
  const hostNow = new Date();
  const localIsoFallback = `${hostNow.getFullYear()}-${String(hostNow.getMonth() + 1).padStart(2, '0')}-${String(hostNow.getDate()).padStart(2, '0')}`;
  const todayIsoKey = plan.logical_today || plan.date || d.todayQueue?.effective_today || report?.until || localIsoFallback;
  const isoDateMatch = String(todayIsoKey || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  const logicalDate = isoDateMatch
   ? new Date(Number(isoDateMatch[1]), Number(isoDateMatch[2]) - 1, Number(isoDateMatch[3]))
   : hostNow;
  this._logicalTodayDate = logicalDate;
  const wk = '日一二三四五六'[logicalDate.getDay()];
  const dateHeaderLine =
   lang === 'en'
    ? new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', weekday: 'short' }).format(logicalDate)
    : lang === 'ja'
    ? `${logicalDate.getMonth() + 1}月${logicalDate.getDate()}日（${wk}）`
    : `${logicalDate.getMonth() + 1} 月 ${logicalDate.getDate()} 日 · 周${wk}`;
  const logicalHrMatch = String(plan.logical_now_iso || '').match(/T(\d{2}):/);
  const hr = logicalHrMatch
   ? Number(logicalHrMatch[1])
   : plan.logical_now_iso && !Number.isNaN(new Date(plan.logical_now_iso).getTime())
   ? new Date(plan.logical_now_iso).getHours()
   : hostNow.getHours();
  const greetWord =
   hr < 6
    ? tx('夜深了', 'Good late evening', '遅くまでお疲れさまです')
    : hr < 12
    ? tx('早上好', 'Good morning', 'おはようございます')
    : hr < 18
    ? tx('下午好', 'Good afternoon', 'こんにちは')
    : tx('晚上好', 'Good evening', 'こんばんは');
  const rawName =
   String(this.app?.userDisplayName || '').trim() ||
   document.getElementById('userDisplayName')?.textContent?.trim() ||
   '';
  const defaultLearnerNames = new Set(['学习者', 'Learner', '学習者']);
  const greetTitle =
   rawName && !defaultLearnerNames.has(rawName)
    ? lang === 'en'
      ? `${greetWord}, ${rawName}`
      : lang === 'ja'
      ? `${greetWord}、${rawName}さん`
      : `${greetWord}，${rawName}`
    : greetWord;

  const activeGoals = (goals || []).filter((g) => g.active);
  const goalPool = activeGoals.length ? activeGoals : (goals || []);
  const goal =
   goalPool.find((g) => g.is_primary || g.pinned || g.starred) ||
   goalPool[0] ||
   null;
  const remDays =
   goal && goal.days_remaining !== undefined && goal.days_remaining !== null
    ? Number(goal.days_remaining)
    : goal
    ? daysUntil(goal.target_date, this._logicalTodayDate)
    : null;
  const progRatio = Number(plan.progress?.ratio || 0);
  const progPct = Math.round(progRatio * 100);
  const planInProg = Number(plan.progress?.in_progress || 0);
  const planDone = Number(plan.progress?.done || 0);
  const reportTodayRow = (report?.daily || []).find((r) => r?.date === todayIsoKey) || null;
  const todayReviewsCnt = Number(plan.today_reviews ?? plan.progress?.today_reviews ?? reportTodayRow?.reviews ?? 0);
  const distinctCardsCount = new Set((cards || []).slice(this.cardIdx).map((c) => c?.id).filter(Boolean)).size;
  const planPinned = Boolean(plan.pinned);
  const mainlineInfo = plan.mainline || null;
  const goalProg = goal?.goal_progress && typeof goal.goal_progress === 'object' ? goal.goal_progress : null;
  const hasGoalProg = Boolean(goal && goalProg && Number(goalProg.total || 0) > 0);
  const activeConceptPool = (concepts || []).filter(
   (c) => Number(c?.mastery || 0) > 0 || c?.status === 'learning' || c?.status === 'review' || c?.status === 'mastered'
  );
  const avgActiveConceptRatio = activeConceptPool.length
   ? activeConceptPool.reduce((acc, c) => acc + Math.max(0, Math.min(1, Number(c?.mastery || 0))), 0) / activeConceptPool.length
   : 0;
  const ringRatio = hasGoalProg
   ? Math.max(0, Math.min(1, Number(goalProg.ratio ?? goalProg.avg_mastery ?? 0)))
   : goal && avgActiveConceptRatio > 0
   ? avgActiveConceptRatio
   : progRatio;
  const ringPct =
   hasGoalProg && goalProg.pct !== undefined && goalProg.pct !== null
    ? Math.max(0, Math.min(100, Math.round(Number(goalProg.pct))))
    : Math.round(ringRatio * 100);
  const ringAriaLabel = goal ? tx('目标累计进度', 'Goal Progress', '目標の累計進捗') : tx('今日完成度', 'Today progress', '本日の進捗');
  try {
   // 手机功能球外圈细环显示今日计划进度
   window.__kwPlanProgress = plan.progress || null;
   window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail: plan.progress || null }));
  } catch {}
  const ringLen = 175.9;
  const ringOffset = (ringLen * (1 - Math.min(1, Math.max(0, ringRatio)))).toFixed(1);
  const paceLabel = !goal && !(plan.blocks || []).length
   ? { text: tx('点击制定首个目标 →', 'Set your first goal →', '最初の目標を設定 →'), color: 'var(--accent)' }
   : progRatio >= 0.7 || (plan.blocks?.length && planDone >= plan.blocks.length)
   ? { text: tx('今日进度领先', 'Ahead of pace', '順調に進行中'), color: 'var(--ok)' }
   : planDone > 0 || planInProg > 0 || progRatio > 0 || plan.progress?.status === 'in_progress'
   ? { text: planInProg > 0 && !planDone ? tx(`进行中 · ${planInProg} 项`, `In progress · ${planInProg}`, `進行中 · ${planInProg} 件`) : tx('进行中', 'In progress', '進行中'), color: 'var(--ok)' }
   : { text: tx('今日待启动', 'Ready to start', '開始待ち'), color: 'var(--ink-3)' };

  const hero = this._pickHeroConcept(plan, concepts, activeGoals.length ? activeGoals : goals);
  const heroTitlePrelim = hero?.name || '';
  const activeSessionsList = (this.chat.sessions || [])
   .filter((s) => !s.archived)
   .slice()
   .sort((a, b) => String(b.updated || b.created || '').localeCompare(String(a.updated || a.created || '')));
  const genericSessReEarly = /^(?:新对话|学习会话|导师会话|费曼会话|出题会话|精读会话|对照推演会话|AI\s*对话|对话)$/i;
  const meaningfulSessions = activeSessionsList.filter(
   (s) => Number(s.message_count || 0) > 0 || (s.title && !genericSessReEarly.test(String(s.title).trim()))
  );
  const sameTopicSess = heroTitlePrelim
   ? meaningfulSessions.find((s) => {
      const st = String(s.topic || s.title || '').toLowerCase();
      return st.includes(heroTitlePrelim.toLowerCase());
     })
   : null;
  const otherTopicSess = meaningfulSessions.find((s) => !sameTopicSess || s.id !== sameTopicSess.id) || null;
  const hasMeaningfulSess = Boolean(otherTopicSess);
  const lastSess = otherTopicSess || null;

  const heroWrongCount = hero
   ? wrong.filter((w) => {
     const q = w.question || w;
     const stem = q.stem || '';
     const qConcepts = q.concepts || [];
     return stem.includes(hero.name) || qConcepts.includes(hero.name);
    }).length
   : 0;

  const curCard = cards[this.cardIdx] || null;
  const gaps = (recs || []).filter((r) => r.kind === 'gap');
  const insightRecs = (recs || []).filter((r) => r.kind === 'insight');
  const parkingRecs = (recs || []).filter((r) => r.kind === 'parking');
  const topInsight = insights?.[0] || null;
  const tutorTitle = translateUiString(this.app.tutorName || 'AI 导师');
  const trackCnt = (this.app.userTracks || []).length;
  const tracksExtra = trackCnt ? tx(` · ${trackCnt} 专题`, ` · ${trackCnt} tracks`, ` · ${trackCnt} テーマ`) : '';
  const showServerBtn = this.offline || isNativeMobileShell() || Boolean(localStorage.getItem('kw_api_base'));
  const hasDirectLlm = hasConfiguredDirectModel();
  /* 状态文案如实反映模型配置：未配置真实模型（路由到内置 mock）时不再写「已就绪」 */
  const chatMetaForStatus = this.app?.chat?.meta || {};
  const routedTutorId = chatMetaForStatus.routes?.tutor || chatMetaForStatus.routes?.chat || '';
  const tutorIsDemo = !hasDirectLlm && (this.offline || (chatMetaForStatus.demo_mode === true) || (Array.isArray(chatMetaForStatus.models) && chatMetaForStatus.models.length > 0 && (!routedTutorId || routedTutorId === 'mock')));
  const tutorStatusShort = tutorIsDemo ? tx('离线演示模式', 'Offline Demo Mode', 'オフラインデモ') : tx(`${esc(tutorTitle)} 已就绪`, `${esc(tutorTitle)} Ready`, `${esc(tutorTitle)} 準備完了`);
  const tutorStatusLong = tutorIsDemo ? tx('◇ 离线演示模式 · 随时可配模型', '◇ Offline Demo Mode · Connect model anytime', '◇ オフラインデモ · いつでもモデル設定可') : tx(`${esc(tutorTitle)} 已就绪`, `${esc(tutorTitle)} Ready`, `${esc(tutorTitle)} 準備完了`);
  const hideOfflineBanner = sessionStorage.getItem('kw_hide_daily_offline') === '1';
  const conflictCnt = getPendingSyncConflicts().length;
  const tq = d.todayQueue || { items: [], counts: { cards: 0, wrong: 0, nodes: 0, notes: 0, total: 0 }, sprint_config: { rollover_hour: 0, buffer_days: 3, daily_minutes: 60 } };
  const tqFilter = this._tqFilter || 'all';
  const tqFiltered = tqFilter === 'all' ? (tq.items || []) : (tq.items || []).filter((it) => it.kind === tqFilter);
  const TQ_KIND_LBL = { card: '闪卡', wrong: '错题', node: '薄弱节点', note: '笔记' };
  const TQ_KIND_CLS = { card: 'accent', wrong: 'err', node: 'warn', note: 'ok' };
  const tqExpanded = Boolean(this._tqExpanded);
  const genericSessRe = /^(?:新对话|学习会话|对照推演会话|AI\s*对话|对话)$/i;
  const hasHistory = (this.chat?.sessions || []).some(
   (s) => Number(s.message_count || 0) > 0 || (s.title && !genericSessRe.test(String(s.title).trim()))
  );
  const recBundle = buildUnifiedTodayRecs({
   dailyData: d,
   kbs: this.chat?.meta?.kbs || [],
   userTracks: this.app?.userTracks || [],
   offset: this.chat?.starterOffset || 0,
   preferBeyondPlan: true,
   hasHistory,
  });
  const isLocalPreviewHost = typeof location !== 'undefined' && (location.hostname === '127.0.0.1' || location.hostname === 'localhost');
  const forcePreviewEmpty = isLocalPreviewHost && new URLSearchParams(location.search || '').get('kw_preview_empty') === '1';
  const forcePreviewBanner = isLocalPreviewHost && new URLSearchParams(location.search || '').get('kw_preview_banner') === '1';
  const isBrandNewEmpty = Boolean(
   forcePreviewEmpty ||
   (recBundle.isEmptyUser &&
    !goal &&
    !(plan.blocks || []).length &&
    !cards.length &&
    !wrong.length &&
    !concepts.length &&
    !(tq.items || []).length)
  );
  const priNew = recBundle.primaryNew;
  const priRev = recBundle.primaryReview;
  const heroTitle = hero?.name || priNew?.title || '开启今日学习主线';
  const heroSubjClean = cleanSubjectLabel(hero?.subject || priNew?.subject || '');
  const heroDesc = cleanReasonText(
   hero?.summary ||
   priNew?.reason ||
   '从已掌握的前置概念出发，结合个人记忆与图解循序展开。'
  );
  const realConcepts = (concepts || []).filter((c) => c.kind !== 'idea');
  const mSum = plan.mastery_summary || {};
  const masteredConceptCnt = mSum.mastered ?? realConcepts.filter((c) => c.status === 'mastered').length;
  const learningConceptCnt = mSum.learning ?? realConcepts.filter((c) => c.status === 'learning').length;
  const totalConceptCnt = mSum.total ?? realConcepts.length;
  const masteredPct = totalConceptCnt ? Math.round((masteredConceptCnt / totalConceptCnt) * 100) : 0;
  const avgMasteryPct = Math.round(
   Number(
    mSum.avg_mastery !== undefined
     ? mSum.avg_mastery
     : totalConceptCnt
     ? realConcepts.reduce((acc, c) => acc + Number(c.mastery || 0), 0) / totalConceptCnt
     : 0
   ) * 100
  );
  const normReportDaily = this._normalizeReportDaily(report);
  const displayReportMinutes = (() => {
   const sumDaily = normReportDaily.reduce((acc, r) => acc + Number(r.minutes || 0), 0);
   if (sumDaily > 0) return sumDaily;
   const m = Number(report.minutes || 0);
   if (m > 0) return m;
   const att = Number(report.attempts || 0);
   const rev = Number(report.reviews || 0);
   return att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
  })();
  const planHeaderMinutes = (plan.blocks || []).length
   ? Number(plan.progress?.minutes_total || plan.total_minutes || 0)
   : Number(plan.total_minutes || 0);
  const todayCardsCnt = Number(tq.counts?.cards ?? 0);
  const todayWrongCnt = Number(tq.counts?.wrong ?? 0);
  const todayNotesCnt = Number(tq.counts?.notes ?? 0);
  const todayPlanPendingCnt = (plan.blocks || []).filter((b) => !b.done).length;
  const todayPlanFocusCnt = Number(tq.counts?.plan_focus ?? todayPlanPendingCnt);
  const todayActionTotal =
   tq.counts?.today_total !== undefined && tq.counts?.today_total !== null
    ? Number(tq.counts.today_total)
    : todayCardsCnt + todayWrongCnt + todayNotesCnt + todayPlanFocusCnt;
  const backlogNodesCnt = Number(tq.counts?.backlog_nodes ?? tq.counts?.nodes ?? 0);
  const todayActionPreview = [
   ...(tq.items || []).filter((it) => it.kind !== 'node'),
   ...(tq.items || []).filter((it) => it.kind === 'node'),
  ].slice(0, 3);

  const isMob = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
  const prevScrollTop = container.querySelector('.scroll-page')?.scrollTop || 0;
  container.innerHTML = `
   <div class="daily-topbar">
    <button type="button" class="icon-btn mobile-bar kw-mob-menu-btn kw-mob-circle-btn" id="btnDailyMobileSb" data-open-mob-nav="1" title="打开导航菜单" aria-label="打开导航菜单">
     ${ICONS.menu}
    </button>
    <button type="button" class="icon-btn kw-expand-sb-btn hide-on-mobile" id="btnDailyExpandSb" title="展开对话侧栏 (Ctrl+B)" aria-label="展开对话侧栏">
     ${ICONS.sidebarToggle}
    </button>
    <div class="daily-crumb">
     <span class="daily-sun-ico hide-on-mobile">
      <svg viewBox="0 0 18 18" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round"><circle cx="9" cy="9" r="3.2"/><path d="M9 1.8v2.1M9 14.1v2.1M1.8 9h2.1M14.1 9h2.1M3.9 3.9l1.5 1.5M12.6 12.6l1.5 1.5M14.1 3.9l-1.5 1.5M5.4 12.6l-1.5 1.5"/></svg>
     </span>
     <span>今日</span>
    </div>
    <div style="flex:1" class="hide-on-mobile"></div>
    <button type="button" class="btn sm kw-conflict-badge" data-global-conflict-badge="1" id="btnDailyConflicts" style="${conflictCnt ? '' : 'display:none'}" title="有待确认的同步冲突">${ICONS.alert}<span>${conflictCnt} 组冲突</span></button>
    <div class="hidden" aria-hidden="true">
     ${showServerBtn ? `<button type="button" id="btnServerCfg" tabindex="-1"></button>` : ''}
     <button type="button" id="btnTopEduIdentity" tabindex="-1">${esc(this.app.userEduLabel || '设置学习背景')}${esc(tracksExtra)}</button>
     <button type="button" id="btnSprintCfg" tabindex="-1">切日 ${String(Number(tq.sprint_config?.rollover_hour ?? 0)).padStart(2, '0')}:00</button>
    </div>
    <button type="button" class="btn sm ghost hide-on-mobile" id="btnTopGoalPlanner" title="制定学习目标或管理手头任务">
     <span>${activeGoals.length ? `${esc(t('home.goals'))} (${activeGoals.length})` : esc(t('home.set_goal'))}</span>
    </button>
    <button type="button" class="btn sm hide-on-mobile" id="btnSwitchToChat" title="切到 AI 对话界面">
     <span>${esc(t('home.enter_chat'))}</span>
    </button>
    <button type="button" class="icon-btn kw-mob-circle-btn" id="btnDailyTopMore" title="更多今日选项" aria-label="更多今日选项">
     ${ICONS.more}
    </button>
   </div>

   <div class="scroll-page daily-scroll" data-edge-fade="y">
    <div class="page-wrap daily-wrap">
     ${
      isBrandNewEmpty
       ? `<header class="daily-head">
          <div class="daily-head-main">
           <div class="tiny mono daily-date-line">${esc(dateHeaderLine)}</div>
           <h1 class="daily-greet-title">${esc(greetTitle)}</h1>
          </div>
          <div class="daily-head-right">
           <div class="daily-goal-box" id="dailyGoalRingBtn" role="button" tabindex="0" title="${esc(tx('点这里设置学习目标、学段与每日时长', 'Set study goals, stage & daily pace', '目標・学段・学習時間を設定'))}" style="cursor:pointer">
            <svg class="daily-goal-ring-svg" viewBox="0 0 80 80" width="70" height="70" aria-label="${esc(tx('制定目标与计划', 'Set Goal & Plan', '目標と計画'))}">
             <circle cx="40" cy="40" r="34" fill="none" stroke="var(--line)" stroke-width="1"/>
             <circle cx="40" cy="40" r="28" fill="none" stroke="var(--line)" stroke-width="2"/>
             <circle id="dailyGoalRingArc" cx="40" cy="40" r="28" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round"
              stroke-dasharray="${ringLen}" stroke-dashoffset="${ringLen}" data-target-offset="${ringLen}" transform="rotate(-90 40 40)"/>
             <text id="dailyGoalRingPct" x="40" y="46" text-anchor="middle" font-size="18" font-weight="600" fill="var(--ink)" class="mono kw-num">0%</text>
            </svg>
            <div class="daily-goal-meta">
             <div class="tiny daily-goal-sub">${esc(adaptive.has_identity ? (this.app.userEduLabel || adaptive.stage_label || tx('尚未设定目标', 'No goal set', '目標未設定')) : tx('目标与学段', 'Goal & Stage', '目標と学段'))}</div>
             <div class="daily-goal-main">${tx('+ 制定计划', '+ Set Plan', '+ 計画を設定')}</div>
             <div class="tiny daily-goal-pace" id="dailyGoalPace"><span style="color:var(--accent)">${esc(tx(`每日 ${this.app.userDailyMinutes || 60} 分钟 →`, `${this.app.userDailyMinutes || 60} min/day →`, `1日${this.app.userDailyMinutes || 60}分 →`))}</span></div>
            </div>
           </div>
          </div>
         </header>
         <article class="card daily-empty-welcome" data-stage-key="${esc(adaptive.stage_key || 'neutral')}">
          <div class="daily-empty-badge">
           <span>${tutorStatusLong}</span>
           <span class="tiny" style="opacity:.75">· ${esc(adaptive.tone_badge || '')}</span>
          </div>
          <h2 class="daily-empty-title">${esc(adaptive.headline || t('home.empty_title'))}</h2>
          <p class="muted daily-empty-sub">${esc(adaptive.tagline || t('home.empty_sub'))}</p>
          <div class="daily-quick-ask" style="margin:4px 0 6px">
           <input class="input" id="dailyQuickInput" placeholder="${esc(tx(`直接问 ${tutorTitle} 任何问题…`, `Ask ${tutorTitle} anything…`, `${tutorTitle}に何でも質問…`))}" enterkeyhint="send" autocomplete="off">
           <button type="button" class="btn sm primary" id="btnDailyQuickSend">${esc(t('home.ask_now'))}</button>
          </div>
          <div class="daily-empty-actions">
           ${tutorIsDemo ? `<button type="button" class="btn sm" id="btnEmptySetupCloudModel">${esc(tx('接入云端 / 套餐模型 →', 'Connect Cloud / Plan Model →', 'クラウド・月額モデルを設定 →'))}</button>` : ''}
           <button type="button" class="btn sm" id="btnEmptyGoChat">${esc(t('home.enter_chat'))}</button>
           <button type="button" class="btn sm" id="btnEmptyGoStore">${esc(t('home.open_store'))}</button>
          </div>
          <div class="tiny" id="dailyEmptyHonestHint" style="margin-top:8px;color:var(--ink-3);line-height:1.55">
           ${esc(tx('开始首次对话、笔记或刷题，或点右上角进度环定个目标，今日主线与遗忘曲线将自动生成。', 'Start a chat, note, or quiz—or tap the top-right ring to set a goal—to generate your daily plan.', '最初の会話・ノート・演習、または右上のリングから目標を設定すると今日の計画が自動生成されます。'))}
          </div>
         </article>`
       : `
     <header class="daily-head">
      <div class="daily-head-main">
       <div class="tiny mono daily-date-line">${esc(dateHeaderLine)}</div>
       <h1 class="daily-greet-title">${esc(greetTitle)}</h1>
      </div>
      <div class="daily-head-right">
       <button type="button" class="btn sm ${this._editLayoutMode ? 'primary is-editing' : 'ghost'} daily-layout-btn hide-on-mobile" id="btnToggleDailyEditLayout" title="${this._editLayoutMode ? '完成今日首页布局编辑 (Esc)' : '在今日首页原地拖拽拼接模块与切换规格尺寸'}" aria-label="${this._editLayoutMode ? '完成编辑' : '编辑布局'}" aria-pressed="${this._editLayoutMode ? 'true' : 'false'}">
        ${this._editLayoutMode ? ICONS.check : ICONS.pluginVault}<span>${this._editLayoutMode ? '完成编辑' : '编辑布局'}</span>
       </button>
       <div class="daily-goal-box" id="dailyGoalRingBtn" role="button" tabindex="0" title="点这里制定或修改学习目标" style="cursor:pointer">
       <svg class="daily-goal-ring-svg" viewBox="0 0 80 80" width="70" height="70" aria-label="${esc(ringAriaLabel)}">
        <circle cx="40" cy="40" r="34" fill="none" stroke="var(--line)" stroke-width="1"/>
        <circle cx="40" cy="40" r="28" fill="none" stroke="var(--line)" stroke-width="2"/>
        <circle id="dailyGoalRingArc" cx="40" cy="40" r="28" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round"
         stroke-dasharray="${ringLen}" stroke-dashoffset="${this._ringAnimated ? ringOffset : ringLen}" data-target-offset="${ringOffset}" transform="rotate(-90 40 40)"
         style="transition:stroke-dashoffset 600ms var(--ease-out)"/>
        <text id="dailyGoalRingPct" x="40" y="46" text-anchor="middle" font-size="18" font-weight="600" fill="var(--ink)" class="mono kw-num">${ringPct}%</text>
       </svg>
       <div class="daily-goal-meta">
        <div class="tiny daily-goal-sub" title="${esc(activeGoals.length > 1 ? activeGoals.map((g) => g.title).join(' / ') : goal?.title || '')}">${goal ? esc(goal.title) : tx('尚未设定目标', 'No goal set', '目標未設定')}</div>
        <div class="daily-goal-main">
         ${
          goal
           ? remDays !== null
            ? remDays === 0
             ? tx('目标日就在今天', 'Target date is today', '目標日は今日です')
             : remDays < 0
             ? `<span style="color:var(--warn)">${tx(`已过目标日 <span class="mono">${Math.abs(remDays)}</span> 天 · 点此延期`, `Overdue by <span class="mono">${Math.abs(remDays)}</span>d · Reschedule`, `目標日を <span class="mono">${Math.abs(remDays)}</span> 日超過 · 延期`)}</span>`
             : tx(`距目标 <span class="mono">${remDays}</span> 天`, `<span class="mono">${remDays}</span>d to target`, `目標まで <span class="mono">${remDays}</span> 日`)
            : tx(`每日 <span class="mono">${goal.daily_minutes || 60}</span> 分钟`, `<span class="mono">${goal.daily_minutes || 60}</span> min / day`, `1日 <span class="mono">${goal.daily_minutes || 60}</span> 分`)
           : tx('+ 制定目标', '+ Set Goal', '+ 目標を設定')
         }
        </div>
        <div class="tiny daily-goal-pace" id="dailyGoalPace">${
         (plan.blocks || []).length
          ? `${tx('今日', 'Today', '本日')} ${plan.progress?.done || 0}/${plan.progress?.total || 0} · `
          : ''
        }<span style="color:${paceLabel.color}">${paceLabel.text}</span></div>
       </div>
      </div>
      </div>
     </header>

     ${(() => {
      const foldToggleHTML = (key) => {
       const isFolded = this._foldedCards?.has(key);
       return `<button type="button" class="btn sm ghost kw-fold-toggle ${isFolded ? 'is-collapsed' : ''}" data-card-fold="${esc(key)}" aria-expanded="${isFolded ? 'false' : 'true'}" title="${isFolded ? '展开板块' : '折叠板块'}">
        <span>${isFolded ? '展开' : '折叠'}</span>
        <svg class="kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
       </button>`;
      };
      const isPathFolded = this._foldedCards?.has('learning_path');
      const isPlanFolded = this._foldedCards?.has('plan');
      const isRecFolded = this._foldedCards?.has('flashcards');
      const moduleHtmlMap = {
       calibration: this._renderAdaptiveCalibrationStrip(adaptive),
       review_guard: this._renderReviewGuardSection(plan, cards, wrong, prereqDiag),
       hero: `<article class="card corner daily-hero" id="dailyHero">
       <div class="daily-hero-inner">
        <div class="daily-hero-content" style="min-width:0">
         ${
          hero || priNew
           ? `
            <div class="daily-hero-eyebrow-row">
             <span class="daily-hero-kicker kw-num">
              <span>${esc(heroSubjClean || tx('今日主线', "Today's Focus", '今日のメイン'))}</span>
              ${hero ? `<span class="daily-hero-sep">·</span><span>${esc(tx(`掌握度 ${Math.round(Number(hero.mastery || 0) * 100)}%`, `Mastery ${Math.round(Number(hero.mastery || 0) * 100)}%`, `習得度 ${Math.round(Number(hero.mastery || 0) * 100)}%`))}</span>` : ''}
              ${planPinned ? `<span class="daily-hero-sep">·</span><span>${esc(tx('已锁定', 'Pinned', '固定中'))}</span>` : ''}
             </span>
            </div>
            <h2 class="daily-hero-title">${renderInlineMath(heroTitle)}</h2>
            <div class="daily-hero-actions">
             ${
              recBundle.hasReviewBeforeNew && priRev
               ? `<button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroReviewFirst" data-rec-id="${esc(priRev.id)}" data-rec-title="${esc(priRev.title)}" data-rec-mode="${esc(priRev.mode)}" data-rec-prompt="${esc(priRev.prompt)}">
                   <span>${esc(tx('先复习再学新 →', 'Review First →', '復習してから学ぶ →'))}</span>
                  </button>
                  <button type="button" class="btn sm daily-hero-cta-sub" id="btnHeroStartTutor" data-concept="${esc(heroTitle)}" data-concept-id="${esc(hero?.id || priNew?.conceptId || '')}" data-rec-id="${esc(priNew?.id || '')}">
                   <span>${esc(tx('直接新学', 'Learn New', '新しく学ぶ'))}</span>
                  </button>`
               : sameTopicSess
               ? `<button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroContinueTopic" data-sid="${esc(sameTopicSess.id)}">
                   <span>${esc(tx('继续学习 →', 'Continue →', '学習を続ける →'))}</span>
                  </button>
                  <button type="button" class="btn sm daily-hero-cta-sub" id="btnHeroStartTutor" data-concept="${esc(heroTitle)}" data-concept-id="${esc(hero?.id || priNew?.conceptId || '')}" data-rec-id="${esc(priNew?.id || '')}">
                   <span>${esc(tx('新开对话', 'New Chat', '新しい会話'))}</span>
                  </button>`
               : `<button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroStartTutor" data-concept="${esc(heroTitle)}" data-concept-id="${esc(hero?.id || priNew?.conceptId || '')}" data-rec-id="${esc(priNew?.id || '')}">
                   <span>${esc(tx('开始学习 →', 'Start Learning →', '学習を始める →'))}</span>
                  </button>
                  <button type="button" class="btn sm daily-hero-cta-sub" id="btnHeroSetGoal">
                   <span>${esc(tx('制定目标', 'Set Goal', '目標設定'))}</span>
                  </button>`
             }
            </div>
           `
           : `
            <div class="daily-hero-eyebrow-row">
             <span class="daily-hero-kicker"><span>${esc(tx(`全新知识空间 · ${tutorTitle}`, `Fresh Workspace · ${tutorTitle}`, `新しい学習空間 · ${tutorTitle}`))}</span></span>
            </div>
            <h2 class="daily-hero-title">${esc(tx('开启你的第一个学习主题', 'Start your first topic', '最初の学習テーマを始める'))}</h2>
            <div class="daily-hero-actions">
             <button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroSetGoal">
              <span>${esc(tx('制定目标与计划 →', 'Set Goal & Plan →', '目標と計画を設定 →'))}</span>
             </button>
            </div>
           `
         }
        </div>
        <div class="daily-hero-figure">
         ${this._renderTodayAstrolabeSVG({ heroTitle, hero, plan, gaps })}
        </div>
       </div>

       <div class="daily-hero-bottom">
        <div class="daily-quick-ask">
         <input class="input" id="dailyQuickInput" placeholder="${esc(tx(`直接问 ${tutorTitle} 任何问题…`, `Ask ${tutorTitle} anything…`, `${tutorTitle}に何でも質問…`))}" enterkeyhint="send" autocomplete="off">
         <button type="button" class="btn sm" id="btnDailyQuickSend">提问 →</button>
        </div>
       </div>
      </article>`,
       learning_path: `<article class="card daily-expandable" id="dailyLearningPathCard">
        <div class="row-between" style="margin-bottom:${isPathFolded ? '0' : '8px'};flex-wrap:wrap;gap:6px">
         <div style="cursor:pointer;display:flex;align-items:baseline;gap:7px;min-width:0;flex-wrap:wrap" data-expand-card="path" title="点击查看完整学习路径与掌握度调节">
          <b>${esc(t('home.learning_path'))}</b>
          <span class="tiny" id="dailyPathAnchorLbl">${(() => {
           const lp = d.learningPaths || {};
           const ap = lp.active_path;
           const activeTr = (lp.tracks || []).find((tr) => tr.id === lp.active_id);
           const dispName = activeTr?.label || ap?.anchor?.name || prereqDiag?.anchor?.name || '';
           const len = ap?.length || pathConcepts.length || 0;
           if (!dispName) return '按对话与在学自动更新';
           return `${esc(dispName)}${len > 1 ? ` · ${len} 步` : ''}`;
          })()}</span>
          ${
           this._lastLiveUpdateSource === 'chat_turn' && Date.now() - (this._lastLiveUpdateAt || 0) < 15000
            ? `<span class="chip ok" id="dailyPathLiveBadge">已随对话更新</span>`
            : ''
          }
         </div>
         <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap">
          <button type="button" class="btn sm ghost" data-expand-card="path" title="查看完整学习路径与掌握度调节">详情 ↗</button>
          ${foldToggleHTML('learning_path')}
         </div>
        </div>
        <div class="kw-fold-grid ${isPathFolded ? 'is-collapsed' : ''}" data-card-fold-body="learning_path"><div class="kw-fold-inner">
        ${(() => {
         const tracks = d.learningPaths?.tracks || [];
         const activeId = d.learningPaths?.active_id || '';
         if (tracks.length <= 1) return '';
         const maxDefault = 5;
         let visibleTracks = tracks;
         let hiddenCount = 0;
         if (!this._showAllPathTracks && tracks.length > maxDefault) {
          visibleTracks = tracks.slice(0, maxDefault);
          if (activeId && !visibleTracks.some((tr) => tr.id === activeId)) {
           const activeObj = tracks.find((tr) => tr.id === activeId);
           if (activeObj) visibleTracks = [...visibleTracks.slice(0, maxDefault - 1), activeObj];
          }
          hiddenCount = Math.max(0, tracks.length - visibleTracks.length);
         }
         const srcLabel = (tr) => {
          if (tr.source_tag === 'chat') return tr.session_title ? `来自对话《${tr.session_title}》` : '来自近期对话';
          if (tr.source_tag === 'note' && tr.note_count) return `关联 ${tr.note_count} 篇笔记`;
          if (tr.source_tag === 'goal') return '当前目标起点';
          return '近期在学';
         };
         return `<div class="kw-path-track-bar" id="dailyPathTrackBar" data-edge-fade="x" role="tablist" aria-label="切换在学知识点路径">
           ${visibleTracks
            .map((tr) => {
             const isOn = tr.id === activeId;
             const pct = Math.round(Number(tr.mastery || 0) * 100);
             const tabTitle = tr.label || tr.name;
             const metaBadge = tr.merged_count > 1 || tr.path_length > 1 ? `${tr.path_length}步` : `${pct}%`;
             const tip = `${tr.full_name || tr.name} · ${srcLabel(tr)} · 掌握 ${pct}%${
              tr.merged_count > 1 ? ` · 已合并 ${tr.merged_count} 条同主题分支` : ''
             }`;
             return `<button type="button" role="tab" aria-selected="${isOn ? 'true' : 'false'}" class="kw-path-track-btn ${isOn ? 'is-active' : ''}" data-select-path="${esc(tr.id)}" title="${esc(tip)}">
               <span class="kw-pt-name">${esc(tabTitle)}</span>
               <span class="mono tiny kw-num">${esc(metaBadge)}</span>
              </button>`;
            })
            .join('')}
           ${
            tracks.length > maxDefault
             ? `<button type="button" class="kw-path-track-btn" id="btnToggleAllPathTracks" title="${
                this._showAllPathTracks ? '收起其余在学路径' : `展开其余 ${hiddenCount} 条在学路径`
               }">${this._showAllPathTracks ? '收起' : `+${hiddenCount} 更多`}</button>`
             : ''
           }
          </div>`;
        })()}
        <div id="dailyPathStageBody" class="kw-daily-path-stage-cap">
         ${this._renderPathSVG(pathConcepts, gaps, concepts, plan, prereqDiag, d.learningPaths?.active_path || null, d.learningPaths?.recent_sessions || [])}
        </div>
        ${(() => {
         const ap = d.learningPaths?.active_path || null;
         const curDiag = ap?.diagnostics || prereqDiag;
         const coarseNodes = (ap?.nodes || []).filter((n) => n.is_coarse);
         const coarseTarget = ap?.anchor?.is_coarse ? ap.anchor : coarseNodes[0] || null;
         const topRed = (curDiag?.red_nodes || [])[0] || null;
         const topLesson = (ap?.related_lessons || [])[0] || null;
         const bits = [];
         if (coarseTarget) {
          bits.push(`<span class="tiny">“${esc(coarseTarget.name)}”偏宽泛</span>
           <button type="button" class="btn sm" data-decompose-anchor="${esc(coarseTarget.id)}" data-decompose-topic="${esc(coarseTarget.full_name || coarseTarget.name)}">拆细为小知识点 →</button>`);
         } else if (topRed) {
          bits.push(`<span class="tiny">建议先补：</span>
           <span class="kw-prereq-chip is-zone-red">
            <button type="button" class="kw-prereq-chip-main" data-gap-tutor="${esc(topRed.full_name || topRed.name)}" title="${esc(`${topRed.full_name || topRed.name}（${topRed.reason}）点击立即补齐`)}">
             <span>${esc(topRed.name)}</span>
             <span class="mono tiny">${Math.round(Number(topRed.mastery || 0) * 100)}%</span>
            </button>
            <button type="button" class="kw-prereq-chip-add" data-insert-prereq="${esc(topRed.id || topRed.name)}" data-insert-anchor="${esc(curDiag?.anchor?.name || '')}" title="一键加入今日队列">+ 加入今日队列</button>
           </span>`);
         } else if (ap && ap.length <= 1 && ap.anchor?.name) {
          bits.push(`<span class="tiny">暂未连前置</span>
           <button type="button" class="btn sm ghost" data-customize-anchor="${esc(ap.anchor.id)}" data-customize-topic="${esc(ap.anchor.full_name || ap.anchor.name)}">按聊天或主题补充前置 →</button>`);
         }
         if (topLesson) {
          bits.push(`<button type="button" class="kw-gap-pill" data-open-media-lesson="${esc(topLesson.id)}" title="${esc(topLesson.title)}">
            <span class="kw-gap-pill-txt">网课 · ${esc(topLesson.title)}${topLesson.progress_pct ? ` ${topLesson.progress_pct}%` : ''} →</span>
           </button>`);
         }
         return bits.length ? `<div class="kw-gap-pill-row">${bits.join('')}</div>` : '';
        })()}
        </div></div>
       </article>`,
       extensions: `<article class="card" id="dailyUnifiedRecsCard" style="padding:11px 13px">
        <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
         <div style="min-width:0;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap">
          <b style="font-size:13.5px">${esc(t('home.ext_topics'))}</b>
          <span class="tiny">${extensions.length ? (extensions.some((x) => x.anchor_engaged) ? '基于已学知识向外延伸 1 步' : '沿知识图谱前置关系向外延伸 1 步') : '图谱未掌握节点与多元方向'}</span>
         </div>
         <button type="button" class="btn sm ghost" id="btnHomeRotateRecs">${ICONS.refresh}<span>${esc(t('home.rotate'))}</span></button>
        </div>
        <div class="daily-rec-grid is-2x2">
         ${(() => {
          const extMapped = (extensions || []).slice(0, 4).map((ex) => ({
           id: ex.id,
           title: ex.target_concept,
           subject: ex.subject || ex.relation_label || '延伸专题',
           anchor: ex.anchor_concept || '',
           anchorEngaged: Boolean(ex.anchor_engaged),
           reason: sanitizeRecommendationReason(ex.cut_in_reason || '', ex.target_concept, ex.anchor_concept || ''),
           mode: 'tutor',
           conceptId: ex.target_id || '',
           prompt: ex.entry_prompt || (ex.anchor_engaged ? `从已学的${ex.anchor_concept}切入讲讲${ex.target_concept}` : `先简短铺垫${ex.anchor_concept}，再带我切入${ex.target_concept}`),
           conceptStatus: ex.status || 'new',
           conceptMastery: Number(ex.mastery || 0),
           relationLabel: ex.relation_label || '延伸',
          }));
          const seenT = new Set(extMapped.map((x) => String(x.title || '').trim().toLowerCase()));
          const backfill = (recBundle.top4 || [])
           .filter((x) => !seenT.has(String(x.title || '').trim().toLowerCase()))
           .map((x) => ({
            ...x,
            reason: sanitizeRecommendationReason(x.reason || '', x.title, x.anchor || ''),
           }));
          const cardsToShow = [...extMapped, ...backfill].slice(0, 4);
          if (!cardsToShow.length) {
           return `<div class="tiny" style="grid-column:1/-1;padding:12px 2px;color:var(--ink-3);line-height:1.55">当前尚未形成可延伸的知识图谱邻域；继续学习新概念或建立关联笔记后，将自动呈现 1 跳延伸专题。</div>`;
          }
          return cardsToShow
           .map(
            (rc) => `<button type="button" class="daily-rec-card ${rc.claimed ? 'is-claimed' : ''}" data-claim-rec-id="${esc(rc.id)}" data-claim-rec-title="${esc(rc.title)}" data-claim-rec-mode="${esc(rc.mode)}" data-claim-rec-concept="${esc(rc.conceptId || '')}" data-claim-rec-prompt="${esc(rc.prompt)}">
             <div class="row-between" style="gap:6px;margin-bottom:3px;width:100%">
              <span class="kw-meta-tag ${rc.kind === 'wrong' ? 'is-err' : rc.kind === 'review' ? 'is-warn' : ''}">${esc(rc.subject || '延伸专题')}</span>
              ${
               rc.relationLabel
                ? `<span class="tiny" style="color:var(--ink-3)">${esc(rc.relationLabel)} →</span>`
                : rc.conceptStatus === 'mastered' || Number(rc.conceptMastery || 0) >= 0.8
                ? `<span class="kw-meta-tag is-ok">已掌握</span>`
                : rc.conceptStatus === 'review'
                ? `<span class="kw-meta-tag is-warn">待复习</span>`
                : rc.conceptStatus === 'learning' && Number(rc.conceptMastery || 0) >= 0.25
                ? `<span class="kw-meta-tag">在学 ${Math.round(Number(rc.conceptMastery || 0) * 100)}%</span>`
                : `<span class="tiny" style="color:var(--ink-3);display:inline-flex;align-items:center;gap:2px">切入 <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 2.5L8 6l-3.5 3.5"/></svg></span>`
              }
             </div>
             <div class="daily-rec-title" style="display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;white-space:normal">${renderInlineMath(rc.title)}</div>
             ${rc.anchor ? `<div class="tiny kw-ext-anchor">${rc.anchorEngaged ? '关联已学' : '关联前置'}：${esc(rc.anchor)}</div>` : ''}
             <div class="tiny daily-rec-reason">${renderInlineMath(rc.reason || '')}</div>
            </button>`
           )
           .join('');
         })()}
        </div>
       </article>`,
       plan: `<article class="card daily-expandable" id="dailyPlanCard">
        <div class="row-between" style="margin-bottom:${isPlanFolded ? '0' : '8px'};flex-wrap:wrap;gap:6px">
         <div style="cursor:pointer;display:flex;align-items:baseline;gap:7px" data-expand-card="plan" title="点击打开今日队列管理">
          <b>今日队列</b>
          <span class="mono tiny kw-num">${planDone}/${(plan.blocks || []).length}${planHeaderMinutes ? ` · ${planHeaderMinutes}′` : ''}</span>
         </div>
         <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap">
          <button type="button" class="btn sm ghost" data-expand-card="plan">管理 ↗</button>
          ${foldToggleHTML('plan')}
         </div>
        </div>
        <div class="kw-fold-grid ${isPlanFolded ? 'is-collapsed' : ''}" data-card-fold-body="plan"><div class="kw-fold-inner">
        <div class="daily-plan-list kw-queue-clean-list">
         ${
          (plan.blocks || []).length
           ? (plan.blocks || [])
             .slice(0, 4)
             .map((b, idx) => {
              const isRowOpen = this._expandedPlanIdx === idx;
              const cleanTitle = b.kind === 'prereq'
               ? String(b.title || '').replace(/^(?:前置补漏[：:\s]*)+/, '').trim() || b.title
               : String(b.title || '').replace(/^(?:前置补漏[：:\s]*){2,}/, '前置补漏：');
              const cleanDetail = cleanReasonText(b.detail || '');
              return `<div class="daily-plan-row kw-queue-row ${b.done ? 'done' : ''} ${b.kind === 'prereq' ? 'is-prereq-block' : ''} ${isRowOpen ? 'is-expanded' : ''}" data-plan-row-idx="${idx}">
               <div class="kw-queue-row-head">
                <label class="daily-plan-check-only" title="勾选完成">
                 <span class="kw-spring-check">
                  <input type="checkbox" data-daily-plan-idx="${idx}" ${b.done ? 'checked' : ''}>
                  <span class="kw-spring-box" aria-hidden="true">
                   <span class="kw-spring-fill"></span>
                   <svg class="kw-spring-tick" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2.8 7.4l2.8 2.8 5.6-6"/></svg>
                  </span>
                 </span>
                </label>
                <button type="button" class="kw-queue-row-trigger" data-plan-toggle-row="${idx}" aria-expanded="${isRowOpen ? 'true' : 'false'}">
                 <span class="daily-plan-title">
                  ${b.kind === 'prereq' ? '<span class="kw-meta-tag is-err" style="margin-right:4px">前置</span>' : ''}
                  ${renderInlineMath(cleanTitle)}
                 </span>
                 <span class="tiny kw-queue-row-meta mono kw-num">${b.minutes} 分钟</span>
                </button>
                <button type="button" class="icon-btn kw-queue-chev-btn" data-plan-toggle-row="${idx}" aria-label="展开或收起任务详情">
                 <svg class="kw-fold-chev" viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
                </button>
               </div>
               <div class="kw-fold-grid ${isRowOpen ? '' : 'is-collapsed'}">
                <div class="kw-fold-inner">
                 <div class="kw-queue-row-body">
                  ${cleanDetail ? `<div class="tiny daily-plan-detail">${renderInlineMath(cleanDetail)}</div>` : ''}
                  <div class="kw-queue-row-acts">
                   <button type="button" class="btn sm" data-plan-go="${idx}" data-kind="${esc(b.kind)}" data-title="${esc(b.title)}" data-ref="${esc(b.refs?.[0] || '')}">开始学习 →</button>
                   ${!b.done ? `<button type="button" class="btn sm ghost" data-plan-defer="${idx}" title="顺延到稍后再学">顺延</button>` : ''}
                  </div>
                 </div>
                </div>
               </div>
              </div>`;
             })
             .join('')
           : `<div style="padding:18px 8px;text-align:center">
              <div class="muted" style="font-size:13px;margin-bottom:8px">今天还没有排具体任务</div>
              <button type="button" class="btn sm" id="btnEmptyPlanGoal">+ 制定目标生成队列</button>
             </div>`
         }
        </div>
        ${
         (plan.blocks || []).length > 4
          ? `<button type="button" class="kw-queue-overflow-btn" data-expand-card="plan">
              <span>+ 其余 ${(plan.blocks || []).length - 4} 项任务</span>
              <span>查看完整队列 ↗</span>
             </button>`
          : ''
        }
        ${
         Array.isArray(plan.actual_explore) && plan.actual_explore.length
          ? `<div class="kw-plan-explore-strip">
              <span class="tiny" style="flex:none;color:var(--ink-2)">今日实学：</span>
              <div class="kw-plan-explore-items">
               ${plan.actual_explore
                .slice(0, 3)
                .map(
                 (ex) => `<button type="button" class="kw-plan-explore-chip" data-explore-sid="${esc(ex.session_id || '')}" data-explore-topic="${esc(ex.topic || '')}" title="点击回到该对话继续学习">
                  <span>${esc(ex.topic || '自由学习')}</span>
                  <span class="mono tiny">${Number(ex.minutes || 1)}′</span>
                 </button>`
                )
                .join('')}
              </div>
             </div>`
          : ''
        }
        ${(() => {
         const drw = plan.drawer || { rollover: [], parking: [], total: 0 };
         const roll = Array.isArray(drw.rollover) ? drw.rollover : [];
         const park = Array.isArray(drw.parking) ? drw.parking : [];
         const drwTotal = roll.length + park.length;
         const open = Boolean(this._planDrawerOpen);
         return `<div class="kw-plan-drawer ${open ? 'is-open' : ''}">
           <button type="button" class="kw-plan-drawer-toggle" id="btnTogglePlanDrawer" aria-expanded="${open}">
            <span>${drwTotal ? `顺延与稍后查 (${drwTotal})` : '随手记 · 稍后查'}</span>
            <span class="tiny">${roll.length ? `顺延 ${roll.length}` : ''}${roll.length && park.length ? ' · ' : ''}${park.length ? `稍后查 ${park.length}` : (!drwTotal ? '+ 记一条' : '')}</span>
            <svg class="kw-fold-chev ${open ? 'is-open' : ''}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
           </button>
           ${
            open
             ? `<div class="kw-plan-drawer-list">
                 <div style="display:flex;gap:6px;margin-bottom:6px">
                  <input class="input" id="dailyQuickParkInp" placeholder="记一个以后想查的概念或疑问…" style="flex:1;height:30px;font-size:12.5px">
                  <button type="button" class="btn sm" id="btnDailyQuickParkAdd">暂存</button>
                 </div>
                 ${roll
                  .map(
                   (r) => `<div class="kw-plan-drawer-row">
                    <span class="kw-meta-tag is-warn">顺延</span>
                    <span class="kw-plan-drawer-title">${renderInlineMath(r.title || '')}</span>
                    <button type="button" class="btn sm ghost" data-drawer-promote="${esc(r.id || r.title)}">提上今日</button>
                    <button type="button" class="btn sm ghost" data-drawer-dismiss="${esc(r.title || '')}" title="清除此顺延项">×</button>
                   </div>`
                  )
                  .join('')}
                 ${park
                  .map(
                   (p) => `<div class="kw-plan-drawer-row">
                    <span class="kw-meta-tag">稍后查</span>
                    <span class="kw-plan-drawer-title">${renderInlineMath(p.name || '')}</span>
                    <button type="button" class="btn sm ghost" data-drawer-promote="${esc(p.id || p.name)}">提上今日</button>
                    <button type="button" class="btn sm ghost" data-drawer-park-done="${esc(p.id)}" title="标记已完成">完成</button>
                   </div>`
                  )
                  .join('')}
                </div>`
             : ''
           }
          </div>`;
        })()}
        </div></div>
       </article>`,
       cross_insight: `<article class="card daily-expandable" id="dailyInsightCard">
        ${this._renderInsightCardInnerHTML(insights, insightRecs, [], concepts, crossInsights)}
       </article>`,
       flashcards: `<article class="card daily-expandable" id="dailyFlashCard">
        <div class="row-between" style="margin-bottom:${isRecFolded ? '0' : '8px'};flex-wrap:wrap;gap:6px">
         <div style="cursor:pointer;display:flex;align-items:baseline;gap:7px;min-width:0" data-expand-card="report" title="查看本周学习档案与详细周报">
          <b style="white-space:nowrap">学习记录与月历</b>
          <span class="mono tiny kw-num" style="white-space:nowrap">${esc(tx(`本周 ${displayReportMinutes} 分钟`, `${displayReportMinutes}m/wk`, `今週 ${displayReportMinutes} 分`))}</span>
         </div>
         <div style="display:flex;gap:4px;align-items:center;flex-wrap:nowrap;flex-shrink:0">
          <button type="button" class="btn sm ghost" data-expand-card="report">档案 ↗</button>
          ${foldToggleHTML('flashcards')}
         </div>
        </div>
        <div class="kw-fold-grid ${isRecFolded ? 'is-collapsed' : ''}" data-card-fold-body="flashcards"><div class="kw-fold-inner">
        <div class="kw-daily-bars-strip" id="dailyWeeklyReportCard" style="cursor:pointer" title="点击查看完整学习档案">
         ${this._renderWeeklyBars(normReportDaily)}
        </div>
        <div class="kw-weekly-sub-block">
         <div data-mcal-mount="inline">
          ${this._renderMonthCalendar(this._calMonthOffset || 0, this._logicalTodayDate || new Date(), calMonth, this._calSelectedDate)}
         </div>
         <div id="dailyCalLedgerMount" class="kw-cal-ledger-host">
          ${this._calSelectedDate && this._calDayCache[this._calSelectedDate] ? this._renderDayLedgerHTML(this._calDayCache[this._calSelectedDate]) : ''}
         </div>
        </div>
        ${
         distinctCardsCount > 0 || wrong.length > 0
          ? `<div class="kw-daily-practice-link-row">
              <span class="tiny">${esc(
               tx(
                `${distinctCardsCount > 0 ? `待刷闪卡 ${distinctCardsCount} 张` : ''}${distinctCardsCount > 0 && wrong.length > 0 ? ' · ' : ''}${wrong.length > 0 ? `错题 ${wrong.length} 道` : ''}`,
                `${distinctCardsCount > 0 ? `${distinctCardsCount} flashcards due` : ''}${distinctCardsCount > 0 && wrong.length > 0 ? ' · ' : ''}${wrong.length > 0 ? `${wrong.length} mistakes` : ''}`,
                `${distinctCardsCount > 0 ? `復習カード ${distinctCardsCount} 枚` : ''}${distinctCardsCount > 0 && wrong.length > 0 ? ' · ' : ''}${wrong.length > 0 ? `誤答 ${wrong.length} 問` : ''}`
               )
              )}</span>
              <button type="button" class="kw-text-link tiny" id="btnDailyGoLearnFlash">去练习处理 →</button>
             </div>`
          : ''
        }
        </div></div>
       </article>`,
      };
      const { layout: curLayout, visible, hidden, visibleCount } = splitHomeLayout(this.app?.homeLayout);
      const isEditing = Boolean(this._editLayoutMode);
      const moduleMetaById = new Map(HOME_LAYOUT_MODULES.map((m) => [m.id, m]));
      const gripSvg =
       '<svg viewBox="0 0 12 16" width="11" height="14" fill="currentColor" aria-hidden="true"><circle cx="3.5" cy="3.5" r="1.2"/><circle cx="8.5" cy="3.5" r="1.2"/><circle cx="3.5" cy="8" r="1.2"/><circle cx="8.5" cy="8" r="1.2"/><circle cx="3.5" cy="12.5" r="1.2"/><circle cx="8.5" cy="12.5" r="1.2"/></svg>';

      const editBarHtml = isEditing
       ? `<div class="daily-bento-editbar" id="dailyBentoEditBar" role="toolbar" aria-label="今日首页布局编辑栏">
           <div class="daily-bento-editbar-left">
            <span class="daily-bento-editbar-tag">${ICONS.pluginVault}<span>积木布局编辑</span></span>
            <div class="seg daily-bento-preset-seg" role="group" aria-label="首页布局预设">
             ${HOME_LAYOUT_PRESETS.map((prItem) => {
              const on = curLayout.preset === prItem.id;
              return `<button type="button" data-bento-preset="${esc(prItem.id)}" class="${on ? 'on' : ''}" title="${esc(prItem.desc)}">${esc(prItem.label)}</button>`;
             }).join('')}
            </div>
            <span class="tiny daily-bento-editbar-hint">拖拽卡片换位 · 点击规格即时磁吸拼合</span>
           </div>
           <div class="daily-bento-editbar-right">
            <button type="button" class="btn sm ghost" id="btnDailyBentoReset">恢复默认</button>
            <button type="button" class="btn sm ghost" data-open-home-layout="1" title="在设置中管理首页布局">设置</button>
            <button type="button" class="btn sm primary" id="btnDailyBentoDone">${ICONS.check}<span>完成</span></button>
           </div>
          </div>`
       : '';

      const renderBentoTile = (it, idx) => {
       const bodyHtml = moduleHtmlMap[it.id] || '';
       if (!bodyHtml) return '';
       const meta = moduleMetaById.get(it.id) || { shortLabel: it.id, label: it.id, allowedSizes: [it.size] };
       const bounds = isEditing ? getHomeLayoutFlatBounds(curLayout, it.id, { visibleOnly: true }) : null;
       const sizeCtrlHtml = isEditing
        ? meta.allowedSizes.length > 1
          ? `<div class="seg daily-bento-size-seg" role="group" aria-label="切换卡片规格">
              ${meta.allowedSizes
               .map((szId) => {
                const szMeta = HOME_LAYOUT_SIZE_MAP[szId] || { label: szId, hint: '' };
                return `<button type="button" data-bento-size-id="${esc(it.id)}" data-bento-size="${esc(szId)}" class="${it.size === szId ? 'on' : ''}" title="${esc(szMeta.hint)}">${esc(szMeta.label)}</button>`;
               })
               .join('')}
             </div>`
          : `<span class="tiny daily-bento-size-fixed">${esc(HOME_LAYOUT_SIZE_MAP[it.size]?.label || it.size)}</span>`
        : '';
       const ctrlBarHtml = isEditing
        ? `<div class="daily-bento-ctrl">
            <div class="daily-bento-ctrl-id" title="按住拖拽调整拼图顺序">
             <span class="daily-bento-grip">${gripSvg}</span>
             <span class="daily-bento-ctrl-name">${esc(meta.shortLabel)}</span>
            </div>
            <div class="daily-bento-ctrl-acts">
             <div class="daily-bento-step-btns">
              <button type="button" class="btn sm ghost" data-bento-move="${esc(it.id)}" data-bento-dir="-1" ${bounds?.canMovePrev ? '' : 'disabled'} title="向前移一位" aria-label="向前移一位">←</button>
              <button type="button" class="btn sm ghost" data-bento-move="${esc(it.id)}" data-bento-dir="1" ${bounds?.canMoveNext ? '' : 'disabled'} title="向后移一位" aria-label="向后移一位">→</button>
             </div>
             ${sizeCtrlHtml}
             <button type="button" class="btn sm ghost daily-bento-hide-btn" data-bento-hide="${esc(it.id)}" title="隐藏此模块" aria-label="隐藏此模块">${ICONS.close}</button>
            </div>
           </div>`
        : '';
       return `<div class="daily-bento-tile is-size-${esc(it.size)}" data-bento-id="${esc(it.id)}" data-bento-size="${esc(it.size)}" style="order:${idx}"${isEditing ? ' draggable="true"' : ''}>
         ${ctrlBarHtml}
         <div class="daily-bento-body">${bodyHtml}</div>
        </div>`;
      };

      const renderSegmentedBands = () => {
       const bands = [];
       let curColBand = null;
       const flushColBand = () => {
        if (!curColBand) return;
        const mainHtml = curColBand.main.join('');
        const sideHtml = curColBand.side.join('');
        if (mainHtml || sideHtml) {
         const isSingle = !(mainHtml && sideHtml);
         bands.push(
          `<div class="daily-bento-band-cols${isSingle ? ' is-single-col' : ''}">
            ${mainHtml ? `<div class="daily-bento-col-main">${mainHtml}</div>` : ''}
            ${sideHtml ? `<div class="daily-bento-col-side">${sideHtml}</div>` : ''}
           </div>`
         );
        }
        curColBand = null;
       };

       visible.forEach((it, idx) => {
        const tileHtml = renderBentoTile(it, idx);
        if (!tileHtml) return;
        if (it.size === 'wide') {
         flushColBand();
         bands.push(`<div class="daily-bento-band-wide">${tileHtml}</div>`);
        } else {
         if (!curColBand) curColBand = { main: [], side: [] };
         if (it.size === 'standard') curColBand.main.push(tileHtml);
         else curColBand.side.push(tileHtml);
        }
       });
       flushColBand();
       return bands.join('');
      };

      const boardInnerHtml =
       visibleCount === 0
        ? `<div class="card daily-layout-empty" id="dailyLayoutEmptyCard">
            <b>当前已隐藏所有首页模块</b>
            <div class="tiny" style="color:var(--ink-2)">你可以一键恢复默认均衡拼图，或从下方小组件库点选添加需要的首页模块。</div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:4px">
             <button type="button" class="btn sm primary" id="btnDailyRestoreLayout">恢复默认布局</button>
             ${isEditing ? '' : '<button type="button" class="btn sm" id="btnDailyEmptyStartEdit">打开小组件库</button>'}
             <button type="button" class="btn sm ghost" data-open-home-layout="1">去设置调整 →</button>
            </div>
           </div>`
        : `<div class="daily-bento-board${isEditing ? ' is-bento-editing' : ''}" id="dailyBentoBoard">
            ${renderSegmentedBands()}
           </div>`;

      const trayHtml = isEditing
       ? `<div class="daily-bento-tray" id="dailyBentoTray">
           <div class="daily-bento-tray-hd">
            <b>可添加的小组件库</b>
            <span class="tiny">${
             hidden.length
              ? `点击即可拼回画布（已隐藏 ${hidden.length} 个）`
              : '全部 8 个首页模块均已在画布中展示，可点击卡片右上角 × 暂时收起'
            }</span>
           </div>
           ${
            hidden.length
             ? `<div class="daily-bento-tray-list">
                 ${hidden
                  .map((it) => {
                   const meta = moduleMetaById.get(it.id) || { label: it.id, desc: '' };
                   const szMeta = HOME_LAYOUT_SIZE_MAP[it.size] || { label: it.size };
                   return `<button type="button" class="daily-bento-tray-pill" data-bento-show="${esc(it.id)}" title="${esc(meta.desc)}">
                     <span class="daily-bento-tray-plus">${ICONS.plus}</span>
                     <span>${esc(meta.label)}</span>
                     <span class="tiny daily-bento-tray-sz">${esc(szMeta.label)}</span>
                    </button>`;
                  })
                  .join('')}
                </div>`
             : ''
           }
          </div>`
       : '';

      return `${editBarHtml}${boardInnerHtml}${trayHtml}`;
     })()}`
     }
    </div>
   </div>
   ${
    ((this.offline && !hasDirectLlm) || forcePreviewBanner) && !hideOfflineBanner
     ? `<div class="kw-banner-float ${this._bannerShownOnce ? 'is-open' : ''}" id="dailyBannerWrap" role="status" aria-live="polite">
        <div class="kw-slim-banner info" id="dailyOfflineBanner">
         <span class="kw-slim-ico" aria-hidden="true">${ICONS.link || ICONS.info}</span>
         <span class="kw-slim-txt" id="dailyOfflineStatusTxt">${
          isMob
           ? esc(tx('未连电脑 · 可配直连模型', 'Offline · Direct model ready', 'PC未接続・モデル設定可'))
           : esc(tx('本机服务未响应，可配直连模型或检查连接', 'Local server offline — connect direct model or check link', 'ローカル未接続・直結モデル設定可'))
         }</span>
         <div class="kw-slim-acts">
          <button type="button" class="kw-slim-link" id="btnOfflineDirectModel">${esc(tx('配模型', 'Models', 'モデル'))}</button>
          ${isMob ? `<button type="button" class="kw-slim-link is-muted" id="btnOfflineQuickDiscover">${esc(tx('连电脑', 'Pair PC', 'PC連携'))}</button>` : `<button type="button" class="kw-slim-link is-muted" id="btnOfflineCfg">${esc(tx('连手机', 'Sync', '同期'))}</button>`}
          <button type="button" class="kw-slim-close" id="btnDismissOfflineBanner" title="${esc(tx('收起提示', 'Dismiss', '閉じる'))}" aria-label="${esc(tx('关闭提示', 'Dismiss notice', '閉じる'))}">×</button>
         </div>
        </div>
       </div>`
     : ''
   }
  `;

  this.bindEvents(container);
  if (prevScrollTop > 0) {
   const nextScroller = container.querySelector('.scroll-page');
   if (nextScroller) nextScroller.scrollTop = prevScrollTop;
  }
 }

 _renderAdaptiveCalibrationStrip(adaptive) {
  const stratName = adaptive?.active_strategy?.name || '例子先行+类比';
  const stageLbl = adaptive?.stage_label || '纯净中立模式';
  const rulesCnt = Number(adaptive?.prefs_summary?.rules_count || 0);
  return `
   <section class="kw-adapt-link-bar" id="dailyAdaptiveBar" data-stage-key="${esc(adaptive?.stage_key || 'neutral')}">
    <button type="button" class="kw-adapt-link-main" id="btnAdaptOpenCustomize" title="前往“自定义知络”调整讲解风格与节奏">
     <span class="kw-meta-tag">${esc(stageLbl)}</span>
     <span class="kw-adapt-link-txt">当前节奏：${esc(stratName)}${rulesCnt ? ` · ${rulesCnt} 条习惯` : ''}</span>
     <span class="kw-adapt-link-go">调整学习偏好 ›</span>
    </button>
   </section>
  `;
 }

 _openAiCalibrationModal(adaptive, refreshAll) {
  const curRules = adaptive?.prefs_summary?.rules_preview || [];
  openModal({
   title: 'AI 学习习惯自适应校准',
   width: 490,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny" style="line-height:1.55">
      当前模式：<b>${esc(adaptive?.stage_label || '纯净中立模式')}</b> · 策略：<b>${esc(adaptive?.active_strategy?.name || '例子先行+类比')}</b>（${esc(adaptive?.tone_badge || '')}）
     </div>
     ${
      curRules.length
       ? `<div class="kw-cal-cur-rules">
           <div class="tiny" style="margin-bottom:4px">当前生效的个性化规则：</div>
           ${curRules.map((r) => `<div class="tiny" style="color:var(--ink-2)">· ${esc(r)}</div>`).join('')}
          </div>`
       : ''
     }
     <div>
      <div class="tiny" style="margin-bottom:5px">告诉 AI 你最近的学习感受或习惯要求（可选，留空则由 AI 按学段与近期记录自动诊断）：</div>
      <textarea class="input" id="calNoteInput" rows="3" placeholder="例如：公式推导总是跳太快，希望先画受力图/状态图再给符号；每讲完一个概念就出一道易错辨析题"></textarea>
     </div>
     <div class="tiny" style="color:var(--ink-3)">校准前会自动存一份备份，随时能在 设置 → 讲解习惯 里恢复。</div>
    </div>`,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCalCancel">取消</button>
    <button type="button" class="btn primary" id="btnCalRunAi">立即由 AI 分析并校准</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCalCancel').onclick = close;
    mRoot.querySelector('#btnCalRunAi').onclick = async () => {
     const btn = mRoot.querySelector('#btnCalRunAi');
     const note = (mRoot.querySelector('#calNoteInput')?.value || '').trim();
     btn.disabled = true;
     btn.textContent = 'AI 正在分析并校准…';
     try {
      const res = await api.post('/api/learn/adapt/calibrate', {
       feedback_kind: 'auto_ai',
       note,
       use_ai: true,
      });
      close();
      toast(res.summary || 'AI 已更新你的学习习惯与教学策略', '✓');
      await refreshAll();
     } catch (err) {
      btn.disabled = false;
      btn.textContent = '立即由 AI 分析并校准';
      toast(err.message || '校准失败', '△');
     }
    };
   },
  });
 }

  /**
   * 可点击时光日历（支持原地展开当日学习账单，以及周报弹窗复用）
   */
 _renderMonthCalendar(monthOffset = 0, now = new Date(), calMonth = null, selectedDate = null) {
  const lang = getUiLang();
  const WEEKDAYS = lang === 'en' ? ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'] : lang === 'ja' ? ['月', '火', '水', '木', '金', '土', '日'] : ['一', '二', '三', '四', '五', '六', '日'];
  const realY = now.getFullYear();
  const realM = now.getMonth();
  const realD = now.getDate();

  const viewFirst = new Date(realY, realM + Number(monthOffset || 0), 1);
  const vy = viewFirst.getFullYear();
  const vm = viewFirst.getMonth();
  const monthKey = `${vy}-${String(vm + 1).padStart(2, '0')}`;
  const mData = (calMonth && calMonth.month === monthKey ? calMonth : this._calMonthCache?.[monthKey]) || null;
  const dayMap = new Map();
  const dayRows = Array.isArray(mData?.days)
   ? mData.days
   : mData?.days && typeof mData.days === 'object'
    ? Object.values(mData.days)
    : [];
  for (const row of dayRows) {
   if (row?.date) dayMap.set(row.date, row);
  }
  const leadCount = (viewFirst.getDay() + 6) % 7; // 周一为首列 (0..6)
  const daysInMonth = new Date(vy, vm + 1, 0).getDate();
  const totalCells = Math.ceil((leadCount + daysInMonth) / 7) * 7;

  const cellsHTML = [];
  for (let idx = 0; idx < totalCells; idx++) {
   const dayOffset = idx - leadCount + 1;
   const cellDate = new Date(vy, vm, dayOffset);
   const cy = cellDate.getFullYear();
   const cm = cellDate.getMonth();
   const cd = cellDate.getDate();
   const iso = `${cy}-${String(cm + 1).padStart(2, '0')}-${String(cd).padStart(2, '0')}`;
   const isOutside = cm !== vm || cy !== vy;
   const isToday = cy === realY && cm === realM && cd === realD;
   const isSel = selectedDate === iso;
   const info = !isOutside ? dayMap.get(iso) : null;
   const lv = Number(info?.level || 0);
   const mins = Number(info?.minutes || 0);
   const cls = ['kw-mcal-cell'];
   if (isOutside) cls.push('is-outside');
   if (isToday) cls.push('is-today');
   if (isSel) cls.push('is-selected');
   if (lv > 0) cls.push(`is-lv-${Math.min(4, lv)}`);
   const tip = isOutside ? '' : mins > 0 ? `${iso} · 学习 ${mins} 分钟（点击查看当日详情）` : `${iso} · 点击查看当日记录`;
   if (isOutside) {
    cellsHTML.push(`<span class="${cls.join(' ')}"><span class="kw-mcal-num">${cd}</span></span>`);
   } else {
    cellsHTML.push(`<button type="button" class="${cls.join(' ')}" data-cal-day="${iso}" title="${esc(tip)}"${isToday ? ' aria-current="date"' : ''} aria-pressed="${isSel}"><span class="kw-mcal-num">${cd}</span>${lv > 0 ? '<span class="kw-mcal-dot" aria-hidden="true"></span>' : ''}</button>`);
   }
  }

  return `
   <div class="kw-mcal" role="group" aria-label="${vy}年${vm + 1}月日历">
    <div class="kw-mcal-hd">
     <button type="button" class="kw-mcal-title" data-mcal-reset="1" title="${monthOffset ? '点击回到本月' : `${vy}年${vm + 1}月`}">${vy}年${vm + 1}月${mData?.active_days ? ` · 活跃 ${mData.active_days} 天` : ''}</button>
     <div class="kw-mcal-nav">
      <button type="button" class="kw-mcal-arrow" data-mcal-step="-1" title="上个月" aria-label="上个月">
       <svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.8 3.2L5 7l3.8 3.8"/></svg>
      </button>
      <button type="button" class="kw-mcal-arrow" data-mcal-step="1" title="下个月" aria-label="下个月">
       <svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5.2 3.2L9 7l-3.8 3.8"/></svg>
      </button>
     </div>
    </div>
    <div class="kw-mcal-weekdays" aria-hidden="true">
     ${WEEKDAYS.map((w) => `<span>${w}</span>`).join('')}
    </div>
    <div class="kw-mcal-grid">
     ${cellsHTML.join('')}
    </div>
   </div>
  `;
 }

 _renderDayLedgerHTML(ledger) {
  if (!ledger) return '';
  const d = esc(ledger.date || '');
  const mins = Number(ledger.minutes || 0);
  const rev = ledger.reviews || { total: 0, good: 0, again: 0 };
  const att = ledger.attempts || { total: 0, correct: 0, wrong: 0, items: [] };
  const sess = Array.isArray(ledger.sessions) ? ledger.sessions : [];
  const concepts = Array.isArray(ledger.concepts) ? ledger.concepts : [];
  const notes = Array.isArray(ledger.notes) ? ledger.notes : [];

  if (ledger.is_empty) {
   return `<div class="kw-cal-ledger">
    <div class="row-between" style="margin-bottom:4px">
     <b class="tiny" style="color:var(--ink)">${d} · 当日学习账单</b>
     <button type="button" class="kw-text-link tiny" data-cal-close="1">收起</button>
    </div>
    <div class="tiny">这一天没有学习、复习或笔记记录。</div>
   </div>`;
  }

  return `<div class="kw-cal-ledger">
   <div class="row-between" style="margin-bottom:6px;gap:6px">
    <b class="tiny" style="color:var(--ink)">${d} · 学习 ${mins} 分钟</b>
    <button type="button" class="kw-text-link tiny" data-cal-close="1">收起</button>
   </div>
   <div class="kw-cal-ledger-stats tiny mono">
    <span>对话 ${sess.length} 场${ledger.chat_minutes ? ` (${ledger.chat_minutes}′)` : ''}</span>
    <span>复习 ${rev.total} 次${rev.total ? ` (记住 ${rev.good})` : ''}</span>
    <span>做题 ${att.total} 道${att.total ? ` (对 ${att.correct})` : ''}</span>
    ${notes.length ? `<span>笔记 ${notes.length} 篇</span>` : ''}
   </div>
   ${
    concepts.length
     ? `<div class="kw-cal-ledger-sec">
         <span class="tiny">推进知识点：</span>
         ${concepts
          .slice(0, 5)
          .map((c) => `<span class="kw-meta-tag">${esc(c.name)} ${Math.round(Number(c.mastery || 0) * 100)}%</span>`)
          .join('')}
        </div>`
     : ''
   }
   ${
    sess.length
     ? `<div class="kw-cal-ledger-sec">
         ${sess
          .slice(0, 4)
          .map(
           (s) => `<button type="button" class="kw-cal-ledger-link" data-ledger-sid="${esc(s.id)}">
            <span>对话 · ${esc(s.title)}</span>
            <span class="mono tiny">${Number(s.minutes || 1)}′ →</span>
           </button>`
          )
          .join('')}
        </div>`
     : ''
   }
   ${
    notes.length
     ? `<div class="kw-cal-ledger-sec">
         ${notes
          .slice(0, 3)
          .map(
           (n) => `<button type="button" class="kw-cal-ledger-link" data-ledger-note="${esc(n.path)}">
            <span>笔记 · ${esc(n.title)}</span>
            <span class="tiny">打开 →</span>
           </button>`
          )
          .join('')}
        </div>`
     : ''
   }
   ${
    att.wrong > 0
     ? `<div class="kw-cal-ledger-sec">
         <button type="button" class="kw-cal-ledger-link" data-ledger-wrong="1">
          <span>当日错题 ${att.wrong} 道（点去错题本复盘）</span>
          <span class="tiny">去复盘 →</span>
         </button>
        </div>`
     : ''
   }
  </div>`;
 }

 _bindDayLedgerActions(ledgerHost) {
  if (!ledgerHost) return;
  ledgerHost.querySelector('[data-cal-close]')?.addEventListener('click', () => {
   this._calSelectedDate = null;
   ledgerHost.innerHTML = '';
   const hostCard = ledgerHost.closest('.kw-weekly-sub-block, .is-modal-cal') || document;
   hostCard.querySelectorAll('.kw-mcal-cell.is-selected').forEach((el) => {
    el.classList.remove('is-selected');
    el.setAttribute('aria-pressed', 'false');
   });
  });
  ledgerHost.querySelectorAll('[data-ledger-sid]').forEach((b) => {
   b.onclick = async (e) => {
    const sid = b.dataset.ledgerSid;
    if (sid) await this.chat.selectSession(sid, getOriginFromEvent(e));
   };
  });
  ledgerHost.querySelectorAll('[data-ledger-note]').forEach((b) => {
   b.onclick = () => {
    const p = b.dataset.ledgerNote;
    if (p) this.app.openNoteByPath(p);
   };
  });
  ledgerHost.querySelectorAll('[data-ledger-wrong]').forEach((b) => {
   b.onclick = (e) => {
    this.app.learn.tab = 'wrong';
    this.app.switchView('learn', null, getOriginFromEvent(e));
   };
  });
 }

 _bindMonthCalendarMount(mountEl, getOffset, setOffset, ledgerHost = null) {
  if (!mountEl) return;
  if (ledgerHost) this._bindDayLedgerActions(ledgerHost);
  mountEl.onclick = async (e) => {
   const stepBtn = e.target.closest('[data-mcal-step]');
   const resetBtn = e.target.closest('[data-mcal-reset]');
   const dayBtn = e.target.closest('[data-cal-day]');
   if (!stepBtn && !resetBtn && !dayBtn) return;
   e.stopPropagation();

   if (dayBtn) {
    const iso = dayBtn.dataset.calDay;
    if (!iso) return;
    if (this._calSelectedDate === iso) {
     this._calSelectedDate = null;
     mountEl.innerHTML = this._renderMonthCalendar(getOffset(), this._logicalTodayDate || new Date(), null, null);
     if (ledgerHost) ledgerHost.innerHTML = '';
     return;
    }
    this._calSelectedDate = iso;
    mountEl.innerHTML = this._renderMonthCalendar(getOffset(), this._logicalTodayDate || new Date(), null, iso);
    if (ledgerHost) {
     if (this._calDayCache[iso]) {
      ledgerHost.innerHTML = this._renderDayLedgerHTML(this._calDayCache[iso]);
      this._bindDayLedgerActions(ledgerHost);
     } else {
      ledgerHost.innerHTML = `<div class="kw-cal-ledger"><span class="tiny">正在读取 ${esc(iso)} 的学习记录…</span></div>`;
      try {
       const ledger = await api.get(`/api/learn/day/${encodeURIComponent(iso)}`);
       this._calDayCache[iso] = ledger;
       if (this._calSelectedDate === iso) {
        ledgerHost.innerHTML = this._renderDayLedgerHTML(ledger);
        this._bindDayLedgerActions(ledgerHost);
       }
      } catch (err) {
       ledgerHost.innerHTML = `<div class="kw-cal-ledger"><span class="tiny">读取 ${esc(iso)} 失败：${esc(err?.message || '请稍后重试')}</span></div>`;
      }
     }
    }
    return;
   }

   const next = stepBtn ? getOffset() + Number(stepBtn.dataset.mcalStep || 0) : 0;
   setOffset(next);
   const mKey = this._monthStrForOffset(next);
   if (!this._calMonthCache[mKey] && !this.offline) {
    try {
     const fetched = await api.get(`/api/learn/calendar?month=${encodeURIComponent(mKey)}`);
     if (fetched?.month) this._calMonthCache[fetched.month] = fetched;
    } catch {}
   }
   mountEl.innerHTML = this._renderMonthCalendar(next, this._logicalTodayDate || new Date(), this._calMonthCache[mKey] || null, this._calSelectedDate);
  };
 }

 _buildInsightPairs(insights = [], insightRecs = [], concepts = []) {
  const validConcepts = (concepts || []).filter((c) => c?.name && !/知识库$/.test(c.name) && c.kind !== 'idea');
  const resolveNode = (ref, fallbackSub = '') => {
   if (ref && typeof ref === 'object') {
    const nm = ref.name || ref.id || '核心概念';
    return { full: nm, short: distillConceptShort(nm, 10), domain: inferTrueDiscipline(nm, ref.subject || fallbackSub) };
   }
   const hit = (concepts || []).find((c) => c.id === ref || c.name === ref);
   if (hit) {
    return { full: hit.name, short: distillConceptShort(hit.name, 10), domain: inferTrueDiscipline(hit.name, hit.subject || fallbackSub) };
   }
   const nm = String(ref || '核心概念');
   return { full: nm, short: distillConceptShort(nm, 10), domain: inferTrueDiscipline(nm, fallbackSub) };
  };

  const pairs = [];
  const seenKeys = new Set();
  const pushUniquePair = (nodeA, nodeB, scorePct, bridgeTag, customSummary = '') => {
   if (!nodeA?.full || !nodeB?.full) return false;
   if (areSameTopicOrDiscipline(nodeA.full, nodeB.full, nodeA.domain, nodeB.domain)) return false;
   const key = [nodeA.short, nodeB.short].sort().join('||');
   if (seenKeys.has(key)) return false;
   seenKeys.add(key);
   const summary =
    customSummary ||
    `${nodeA.domain} × ${nodeB.domain} · 底层状态演化与求解结构可跨学科相互迁移印证`;
   pairs.push({
    nodeA,
    nodeB,
    scorePct,
    bridgeTag,
    title: `${nodeA.short} ↔ ${nodeB.short}`,
    summary,
    askPrompt: `请从底层数学与结构同构的角度，为我深度串讲 ${nodeA.domain} 的 ${nodeA.full} 与 ${nodeB.domain} 的 ${nodeB.full} 的内在共性、形式化映射以及解题或工程方法如何相互迁移。`,
   });
   return true;
  };

  // 1. 先吸纳后端图谱洞察中真正跨学科且非同义镜像的关联对
  const maxLen = Math.max(insights?.length || 0, insightRecs?.length || 0);
  for (let i = 0; i < maxLen; i++) {
   const gIns = insights?.[i] || null;
   const rIns = insightRecs?.[i] || null;
   const fmt = rIns ? formatCleanInsight(rIns) : null;
   let nodeA = null;
   let nodeB = null;
   if (gIns && (gIns.a || gIns.b || gIns.a_name || gIns.b_name)) {
    nodeA = resolveNode(gIns.a || gIns.a_name, gIns.a_subject || '');
    nodeB = resolveNode(gIns.b || gIns.b_name, gIns.b_subject || '');
   } else if (fmt?.fullA && fmt?.fullB) {
    const domParts = (fmt.detail || '').split(/[×·]/).map((x) => x.trim()).filter(Boolean);
    nodeA = resolveNode(fmt.fullA, domParts[0] || '');
    nodeB = resolveNode(fmt.fullB, domParts[1] || '');
   }
   if (!nodeA || !nodeB) continue;
   const rawScore = gIns?.score ?? gIns?.similarity ?? null;
   const scorePct =
    rawScore !== null && rawScore !== undefined && Number(rawScore) > 0
     ? Math.max(50, Math.min(99, Math.round(Number(rawScore) > 1 ? Number(rawScore) : Number(rawScore) * 100)))
     : null;
   const cleanReason = `${nodeA.domain} × ${nodeB.domain} · 底层模型与推导结构可跨领域相互迁移印证`;
   pushUniquePair(nodeA, nodeB, scorePct, '跨科关联', cleanReason);
  }
  return pairs.slice(0, 6);
 }

 _mapCrossInsights(crossInsights) {
  return (Array.isArray(crossInsights) ? crossInsights : []).map((ci) => ({
   title: ci.title || `${ci.anchor_known} ↔ ${ci.target_concept}`,
   nodeA: { full: ci.anchor_known, short: distillConceptShort(ci.anchor_known, 10), domain: ci.domain_a || '学科 A' },
   nodeB: { full: ci.target_concept, short: distillConceptShort(ci.target_concept, 10), domain: ci.domain_b || '学科 B' },
   bridgeTag: ci.bridge_tag || '跨学科同构',
   anchorEngaged: Boolean(ci.anchor_engaged),
   stepKnown: ci.step_known || '',
   summary: ci.bridge_insight || '',
   askPrompt: ci.entry_prompt || (ci.anchor_engaged ? `从已学的${ci.anchor_known}切入串讲${ci.target_concept}` : `把${ci.anchor_known}和${ci.target_concept}放在一起对比串讲`),
  }));
 }

 _renderInsightCardInnerHTML(insights = [], insightRecs = [], parkingRecs = [], concepts = [], crossInsights = null) {
  const pairs = Array.isArray(crossInsights)
   ? this._mapCrossInsights(crossInsights)
   : this._buildInsightPairs(insights, insightRecs, concepts);
  const total = pairs.length;
  const idx = total ? ((this._insightIdx % total) + total) % total : 0;
  const cur = pairs[idx] || null;

  const isInsFolded = this._foldedCards?.has('cross_insight');
  return `
   <div class="row-between" style="margin-bottom:${isInsFolded ? '0' : '6px'};flex-wrap:wrap;gap:6px">
    <div style="display:flex;align-items:center;gap:7px;min-width:0">
     <b style="cursor:pointer" data-expand-card="insight" title="点击查看全部跨学科关联发现">${esc(t('home.cross_obs'))}</b>
     <span class="kw-meta-tag is-idea">${cur ? esc(cur.bridgeTag) : '等待跨科交集'}</span>
    </div>
    <div style="display:flex;align-items:center;gap:4px;flex:none">
     ${
      total > 1
       ? `<div class="kw-ins-pager" role="group" aria-label="切换跨学科观察组">
           <button type="button" class="kw-mcal-arrow" data-ins-step="-1" title="上一组关联" aria-label="上一组关联">
            <svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="M8.8 3.2L5 7l3.8 3.8"/></svg>
           </button>
           <span class="mono tiny kw-ins-pager-num">${idx + 1}/${total}</span>
           <button type="button" class="kw-mcal-arrow" data-ins-step="1" title="下一组关联" aria-label="下一组关联">
            <svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="M5.2 3.2L9 7l-3.8 3.8"/></svg>
           </button>
          </div>`
       : ''
     }
     <button type="button" class="btn sm ghost" data-expand-card="insight">全部 ↗</button>
     <button type="button" class="btn sm ghost kw-fold-toggle ${isInsFolded ? 'is-collapsed' : ''}" data-card-fold="cross_insight" aria-expanded="${isInsFolded ? 'false' : 'true'}" title="${isInsFolded ? '展开板块' : '折叠板块'}">
      <span>${isInsFolded ? '展开' : '折叠'}</span>
      <svg class="kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
     </button>
    </div>
   </div>

   <div class="kw-fold-grid ${isInsFolded ? 'is-collapsed' : ''}" data-card-fold-body="cross_insight"><div class="kw-fold-inner">
   <div class="kw-ins-prism-cap">
    ${cur ? this._renderInsightResonanceSVG(cur) : ''}
   </div>

   <div style="margin-top:6px;display:grid;gap:5px">
    ${
     cur
      ? `<div class="kw-insight-caption kw-ins-single-bar" data-ins-ask="${esc(cur.askPrompt)}" data-ins-title="${esc(cur.title)}" style="cursor:pointer">
          <div class="kw-ins-single-txt">
           <div class="kw-insight-cap-title">${renderInlineMath(cur.title)}</div>
           ${cur.summary ? `<div class="tiny kw-insight-cap-sub">${renderInlineMath(cur.summary)}</div>` : ''}
          </div>
          <span class="btn sm kw-ins-cta-btn">对比串讲 →</span>
         </div>`
      : `<div class="tiny" style="line-height:1.55;padding:10px 2px">当前尚未检测到跨两个不同学科的底层同构关联；随着多学科笔记与对话积累，此处会自动亮起（绝不硬凑伪关联）。</div>`
    }
   </div>
   </div></div>
  `;
 }

 /**
  * 跨学科观察 · 双域交汇谐振仪（Coupled Dual-Domain Harmonic Bridge，原版动态实现）
  * - 左右双学科场环反向微旋，中间双共轭驻波弦随相位实时呼吸起伏
  * - 两枚双向流光粒子沿上下谐振弦往返穿梭，交汇于中央同构菱晶核并激起柔波脉冲
  * - 已移除写死的假百分比（91%），尊重系统「减少动态效果」
  */
 _renderInsightResonanceSVG(pair) {
  if (!pair) {
   return `
    <div class="kw-ins-stage">
     <svg viewBox="0 0 340 94" class="daily-insight-svg" aria-label="等待发现跨学科关联">
      <circle cx="116" cy="42" r="24" fill="none" stroke="var(--line-2)" stroke-dasharray="3 3.5"/>
      <circle cx="224" cy="42" r="24" fill="none" stroke="var(--line-2)" stroke-dasharray="3 3.5"/>
      <line x1="140" y1="42" x2="200" y2="42" stroke="var(--line-2)" stroke-dasharray="2.5 3"/>
      <polygon points="170,36 176,42 170,48 164,42" fill="var(--bg-elev)" stroke="var(--idea)" stroke-width="1.2"/>
      <text x="170" y="82" text-anchor="middle" fill="var(--ink-3)" font-size="11.2">添加目标或笔记后自动织出跨学科同构谐振</text>
     </svg>
    </div>
   `;
  }

  const { nodeA, nodeB, bridgeTag, askPrompt, title } = pair;
  return `
   <div class="kw-ins-stage" data-ins-stage="1">
    <svg viewBox="0 0 340 108" class="daily-insight-svg kw-ins-resonance-svg" aria-label="跨学科双域谐振图：${esc(title)}">
     <!-- 尺规基准轴与刻度线 -->
     <g stroke="var(--line)" stroke-width="0.85" stroke-dasharray="2 2.8">
      <line x1="14" y1="52" x2="38" y2="52"/>
      <line x1="98" y1="52" x2="148" y2="52"/>
      <line x1="192" y1="52" x2="242" y2="52"/>
      <line x1="302" y1="52" x2="326" y2="52"/>
     </g>
     <g stroke="var(--line-2)" stroke-width="0.8" opacity="0.55">
      <line x1="170" y1="22" x2="170" y2="26"/>
      <line x1="170" y1="78" x2="170" y2="82"/>
     </g>

     <!-- 中央双域交汇透镜弧（Vesica Piscis Lens） -->
     <g fill="none" stroke="var(--idea)" stroke-width="0.9" opacity="0.28">
      <path d="M 170 29 A 28 28 0 0 1 170 75"/>
      <path d="M 170 29 A 28 28 0 0 0 170 75"/>
     </g>
     <circle class="kw-ins-pulse-ring" cx="170" cy="52" r="12" fill="none" stroke="var(--kw-ins-copper)" stroke-width="1.05" opacity="0.3"/>

     <!-- 双共轭呼吸谐振波弦（JS 实时驱动相位：左紫域 ↔ 右赤铜域） -->
     <path class="kw-ins-wave-a" d="M 80 52 C 112 30, 140 30, 170 52 C 200 74, 228 74, 260 52" fill="none" stroke="var(--idea)" stroke-width="1.3" opacity="0.78"/>
     <path class="kw-ins-wave-b" d="M 80 52 C 112 74, 140 74, 170 52 C 200 30, 228 30, 260 52" fill="none" stroke="var(--kw-ins-copper)" stroke-width="1.25" stroke-dasharray="3.4 2.8" opacity="0.8"/>

     <!-- 双向穿梭流光粒子与柔晕（A->B 紫光 与 B->A 赤铜光） -->
     <circle class="kw-ins-photon-ab-halo" cx="125" cy="36" r="5.6" fill="var(--idea)" opacity="0.18"/>
     <circle class="kw-ins-photon-ab" cx="125" cy="36" r="2.7" fill="var(--idea)"/>
     <circle class="kw-ins-photon-ba-halo" cx="215" cy="36" r="5.6" fill="var(--kw-ins-copper)" opacity="0.2"/>
     <circle class="kw-ins-photon-ba" cx="215" cy="36" r="2.6" fill="var(--kw-ins-copper)"/>

     <!-- 左学科场环 A (cx=68, cy=52 · 紫域) -->
     <g class="kw-ins-field-a">
      <circle cx="68" cy="52" r="27" fill="none" stroke="var(--idea)" stroke-width="0.95" stroke-dasharray="3.6 3.2" opacity="0.44"/>
      <circle cx="95" cy="52" r="2" fill="var(--idea)" opacity="0.85"/>
      <circle cx="41" cy="52" r="1.4" fill="var(--idea)" opacity="0.48"/>
     </g>
     <g class="kw-ins-hub" data-path-concept="${esc(nodeA.full)}" style="cursor:pointer">
      <title>${esc(nodeA.domain)} · ${esc(nodeA.full)}（点击围绕此概念学习）</title>
      <text x="68" y="14" text-anchor="middle" font-size="10.2" font-weight="500" fill="var(--idea)" opacity="0.9">${esc(nodeA.domain)}</text>
      <circle cx="68" cy="52" r="12" fill="var(--bg-elev)" stroke="var(--idea)" stroke-width="1.4"/>
      <circle cx="68" cy="52" r="3.3" fill="var(--idea)"/>
      <text x="68" y="98" text-anchor="middle" font-size="11.3" font-weight="600" fill="var(--ink)">${esc(nodeA.short)}</text>
     </g>

     <!-- 右学科场环 B (cx=272, cy=52 · 暖赤铜) -->
     <g class="kw-ins-field-b">
      <circle cx="272" cy="52" r="27" fill="none" stroke="var(--kw-ins-copper)" stroke-width="0.95" stroke-dasharray="3.6 3.2" opacity="0.45"/>
      <circle cx="245" cy="52" r="2" fill="var(--kw-ins-copper)" opacity="0.85"/>
      <circle cx="299" cy="52" r="1.4" fill="var(--kw-ins-copper)" opacity="0.48"/>
     </g>
     <g class="kw-ins-hub" data-path-concept="${esc(nodeB.full)}" style="cursor:pointer">
      <title>${esc(nodeB.domain)} · ${esc(nodeB.full)}（点击围绕此概念学习）</title>
      <text x="272" y="14" text-anchor="middle" font-size="10.2" font-weight="500" fill="var(--kw-ins-copper)" opacity="0.92">${esc(nodeB.domain)}</text>
      <circle cx="272" cy="52" r="12" fill="var(--bg-elev)" stroke="var(--kw-ins-copper)" stroke-width="1.4"/>
      <circle cx="272" cy="52" r="3.3" fill="var(--kw-ins-copper)"/>
      <text x="272" y="98" text-anchor="middle" font-size="11.3" font-weight="600" fill="var(--ink)">${esc(nodeB.short)}</text>
     </g>

     <!-- 中央同构菱晶交汇核 (cx=170, cy=52；不展示写死假分数) -->
     <g class="kw-ins-core" data-ins-ask="${esc(askPrompt)}" data-ins-title="${esc(title)}" style="cursor:pointer">
      <title>点击请 AI 深度串讲 ${esc(title)} 的底层同构机理</title>
      <circle cx="170" cy="52" r="12.2" fill="var(--bg-elev)" stroke="var(--line-2)" stroke-width="0.95"/>
      <g class="kw-ins-prism">
       <polygon points="170,43.8 178.2,52 170,60.2 161.8,52" fill="var(--bg-elev)" stroke="var(--idea)" stroke-width="1.4" stroke-linejoin="round"/>
       <circle cx="170" cy="52" r="2.2" fill="var(--kw-ins-copper)"/>
      </g>
      <text x="170" y="92" text-anchor="middle" font-size="9.8" fill="var(--idea)" font-weight="550">${esc(bridgeTag || '跨科关联')}</text>
     </g>
    </svg>
   </div>
  `;
 }

 /**
  * 今日推荐主卡右侧 · 可动尺规浑天星盘（Interactive Animated Astrolabe，原版动态实现）
  * - 无外框直接浮于纸面，杜绝图内杂乱截断文字
  * - 72 刻度外环 + 偏心黄道环 + 双倾角浑天椭圆轨 + 窥衡指针 + 任务行星珠 + 中心八芒主星
  * - 持续静谧旋转，支持鼠标悬停视差牵引与点按拨动旋转（尊重系统「减少动态效果」）
  */
 _renderTodayAstrolabeSVG({ heroTitle = '', hero = null, plan = {}, gaps = [] } = {}) {
  const masteryRatio = Math.max(0.08, Math.min(1, Number(hero?.mastery ?? 0.12)));
  const rCore = 19;
  const circ = (2 * Math.PI * rCore).toFixed(2);
  const dashOff = (2 * Math.PI * rCore * (1 - masteryRatio)).toFixed(2);

  const blocks = Array.isArray(plan?.blocks) ? plan.blocks : [];
  const orbitTasks = (blocks.length ? blocks : [{ title: heroTitle || '今日主线', done: false }, ...(gaps || []).slice(0, 2)])
   .slice(0, 3);

  // 72 枚精密角度刻度（每 5° 一刻，每 30° 主刻度加长）
  const degreeTicks = Array.from({ length: 72 }, (_, i) => {
   const deg = i * 5;
   const rad = ((deg - 90) * Math.PI) / 180;
   const isMajor = i % 6 === 0;
   const isMid = !isMajor && i % 3 === 0;
   const rOuter = 82;
   const rInner = isMajor ? 75.2 : isMid ? 77.6 : 79.4;
   const x1 = (100 + Math.cos(rad) * rInner).toFixed(2);
   const y1 = (96 + Math.sin(rad) * rInner).toFixed(2);
   const x2 = (100 + Math.cos(rad) * rOuter).toFixed(2);
   const y2 = (96 + Math.sin(rad) * rOuter).toFixed(2);
   return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${isMajor ? 'var(--ink-2)' : 'var(--line-2)'}" stroke-width="${isMajor ? '1.15' : '0.75'}" opacity="${isMajor ? '0.72' : '0.62'}"/>`;
  }).join('');

  // 轨道上的 3 枚行星珠（对应今日计划/前置节点，悬停可看标题，点击直达）
  const planetConfigs = [
   { cx: 158, cy: 65, r: 4.2, ring: 7.2, tone: 'var(--accent)' },
   { cx: 47, cy: 71, r: 3.6, ring: 6.2, tone: 'var(--kw-cal-today, #A45023)' },
   { cx: 136, cy: 146, r: 3.4, ring: 5.8, tone: 'var(--ok)' },
  ];
  const planetsHTML = planetConfigs
   .map((cfg, idx) => {
    const task = orbitTasks[idx];
    const title = String(task?.title || heroTitle || '学习节点').replace(/^(?:学习新概念|补短板)[：:\s]*/, '');
    const done = Boolean(task?.done);
    return `
     <g class="kw-astro-planet" data-path-concept="${esc(title)}" style="cursor:pointer">
      <title>${esc(title)}${done ? '（已完成）' : '（点击切入学习）'}</title>
      <circle cx="${cfg.cx}" cy="${cfg.cy}" r="${cfg.ring}" fill="none" stroke="${cfg.tone}" stroke-width="0.85" opacity="0.38"/>
      <circle cx="${cfg.cx}" cy="${cfg.cy}" r="${cfg.r}" fill="${done ? cfg.tone : 'var(--bg-elev)'}" stroke="${cfg.tone}" stroke-width="1.35"/>
      ${done ? '' : `<circle cx="${cfg.cx}" cy="${cfg.cy}" r="1.45" fill="${cfg.tone}"/>`}
     </g>`;
   })
   .join('');

  return `
   <div class="kw-astrolabe-stage" id="dailyAstrolabeStage" data-no-tip="1">
    <svg viewBox="0 0 200 192" class="kw-today-astrolabe" aria-label="今日学习星盘">
     <!-- 顶耳悬环（古典星盘冠环 Trone & Ring） -->
     <circle cx="100" cy="7.5" r="4.2" fill="none" stroke="var(--line-2)" stroke-width="1.1"/>
     <path d="M 95.5 13.5 Q 100 10.5 104.5 13.5" fill="none" stroke="var(--line-2)" stroke-width="1.1" stroke-linecap="round"/>

     <!-- 静息子午十字准线（留出中心呼吸区，不横穿主星） -->
     <g stroke="var(--line)" stroke-width="0.85">
      <line x1="12" y1="96" x2="72" y2="96"/>
      <line x1="128" y1="96" x2="188" y2="96"/>
      <line x1="100" y1="14" x2="100" y2="68"/>
      <line x1="100" y1="124" x2="100" y2="180"/>
     </g>

     <!-- 第 1 层：慢速顺时针旋转的外层分度盘 (84s/圈) -->
     <g class="kw-astro-layer-dial">
      <circle cx="100" cy="96" r="82.5" fill="none" stroke="var(--line-2)" stroke-width="1.05"/>
      <circle cx="100" cy="96" r="74.5" fill="none" stroke="var(--line)" stroke-width="0.8"/>
      ${degreeTicks}
     </g>

     <!-- 第 2 层：视差响应的双倾角浑天椭圆轨 -->
     <g class="kw-astro-layer-orbits">
      <ellipse cx="100" cy="96" rx="71" ry="27" transform="rotate(-26 100 96)" fill="none" stroke="var(--accent)" stroke-width="1.05" opacity="0.34"/>
      <ellipse cx="100" cy="96" rx="64" ry="22" transform="rotate(32 100 96)" fill="none" stroke="var(--line-2)" stroke-width="0.95" stroke-dasharray="2.8 3.4"/>
     </g>

     <!-- 第 3 层：反向旋转的古典偏心黄道环 (Ecliptic Circle, 52s/圈) -->
     <g class="kw-astro-layer-ecliptic">
      <circle cx="107" cy="90" r="53.5" fill="none" stroke="var(--ink-2)" stroke-width="0.95" opacity="0.28"/>
      <circle cx="107" cy="90" r="39.5" fill="none" stroke="var(--line-2)" stroke-width="0.85" stroke-dasharray="2 3.2"/>
      <circle cx="160.5" cy="90" r="2.7" fill="var(--bg-elev)" stroke="var(--ink-2)" stroke-width="1.15" opacity="0.7"/>
     </g>

     <!-- 第 4 层：窥衡指针 (Alidade) 与轨道行星珠 (34s/圈) -->
     <g class="kw-astro-layer-alidade">
      <line x1="36" y1="126" x2="164" y2="66" stroke="var(--accent)" stroke-width="0.9" opacity="0.38"/>
      <circle cx="36" cy="126" r="2" fill="var(--accent)" opacity="0.45"/>
      <circle cx="164" cy="66" r="2" fill="var(--accent)" opacity="0.45"/>
      ${planetsHTML}
     </g>

     <!-- 第 5 层：中心主星、掌握度进度弧与八芒罗盘星 -->
     <g class="kw-astro-core" data-path-concept="${esc(heroTitle || '今日主线')}" style="cursor:pointer">
      <title>今日主线：${esc(heroTitle || '核心概念')}（掌握度 ${Math.round(masteryRatio * 100)}%）</title>
      <circle cx="100" cy="96" r="${rCore}" fill="var(--bg-elev)" stroke="var(--line-2)" stroke-width="1.05"/>
      <circle cx="100" cy="96" r="${rCore}" fill="none" stroke="var(--accent)" stroke-width="1.85" stroke-linecap="round"
       stroke-dasharray="${circ}" stroke-dashoffset="${dashOff}" transform="rotate(-90 100 96)"/>
      <g class="kw-astro-star" stroke="var(--accent)" stroke-width="1.15" stroke-linecap="round">
       <path d="M 100 87.5 L 100 104.5 M 91.5 96 L 108.5 96"/>
       <path d="M 94.8 90.8 L 105.2 101.2 M 105.2 90.8 L 94.8 101.2" opacity="0.52"/>
      </g>
      <circle cx="100" cy="96" r="2.5" fill="var(--accent)"/>
     </g>
    </svg>
   </div>
  `;
 }

 _renderReviewGuardSection(plan = {}, cards = [], wrong = [], prereqDiag = null) {
  let rg = plan?.review_guard && typeof plan.review_guard === 'object' ? plan.review_guard : null;
  if (!rg) {
   const dueCards = Array.isArray(cards) ? cards : [];
   const activeWrong = Array.isArray(wrong) ? wrong : [];
   const weakPrereqs = [
    ...(Array.isArray(prereqDiag?.red_nodes) ? prereqDiag.red_nodes : []),
    ...(Array.isArray(prereqDiag?.yellow_nodes) ? prereqDiag.yellow_nodes : []),
   ];
   const items = [];
   if (dueCards.length) {
    const firstFront = String(dueCards[0]?.front || '到期记忆卡').replace(/[#*_`>\[\]]+/g, '').trim().slice(0, 34);
    items.push({
     kind: 'card',
     id: String(dueCards[0]?.id || ''),
     title: firstFront || '到期记忆卡复习',
     subject: String(dueCards[0]?.subject || ''),
     reason: `共 ${dueCards.length} 张记忆卡到期，先刷稳防遗忘`,
     action_label: '立即刷卡 →',
     ref: 'overview',
    });
   }
   if (activeWrong.length) {
    const firstStem = String(activeWrong[0]?.question?.stem || activeWrong[0]?.stem || '待销账错题').replace(/[#*_`>\[\]]+/g, '').trim().slice(0, 34);
    items.push({
     kind: 'wrong',
     id: String(activeWrong[0]?.question_id || ''),
     title: firstStem || '未过关错题重做',
     subject: String(activeWrong[0]?.question?.concept || ''),
     reason: `${activeWrong[0]?.cause || '待巩固错题'} · 共 ${activeWrong.length} 道待销账`,
     action_label: '去重做 →',
     ref: String(activeWrong[0]?.question_id || ''),
    });
   }
   if (weakPrereqs.length) {
    const wp = weakPrereqs[0];
    items.push({
     kind: 'prereq',
     id: String(wp.id || wp.name || ''),
     title: String(wp.full_name || wp.name || '薄弱前置'),
     subject: String(wp.subject || ''),
     reason: wp.reason || `掌握度 ${Math.round(Number(wp.mastery || 0) * 100)}%，补稳再推主线更顺`,
     action_label: '补稳前置 →',
     ref: String(wp.full_name || wp.name || ''),
    });
   }
   const total = dueCards.length + activeWrong.length + weakPrereqs.length;
   const estMin = Math.min(35, Math.max(5, Math.round(dueCards.length * 1.5 + activeWrong.length * 3 + weakPrereqs.length * 5)));
   rg = {
    pace_status: total > 0 ? 'need_review' : 'clear',
    summary: total > 0 ? `先花约 ${estMin} 分钟把这 ${Math.min(items.length, 4)} 项复习稳住，再学今日新内容节奏更顺` : '',
    estimated_minutes: estMin,
    counts: {
     due_cards: dueCards.length,
     active_wrong: activeWrong.length,
     weak_prereqs: weakPrereqs.length,
     due_notes: 0,
     total,
    },
    priority_items: items,
   };
  }
  const counts = rg.counts || {};
  const totalCnt = Number(counts.total ?? (Number(counts.due_cards || 0) + Number(counts.active_wrong || 0) + Number(counts.weak_prereqs || 0) + Number(counts.due_notes || 0)));
  const items = Array.isArray(rg.priority_items) ? rg.priority_items.slice(0, 4) : [];

  if (totalCnt <= 0 || rg.pace_status === 'clear') {
   return `<section class="card daily-review-guard is-clear" id="dailyReviewGuardCard" aria-label="今日必复习">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
     <span class="chip ok">今日复习已清零</span>
     <span class="tiny" style="color:var(--ink-2)">当前学习节奏稳健，可以专心推进今日新内容</span>
    </div>
   </section>`;
  }

  const kindMeta = {
   card: { label: '到期记忆卡', cls: 'warn', defaultAct: '立即刷卡 →' },
   wrong: { label: '待销错题', cls: 'err', defaultAct: '去重做 →' },
   prereq: { label: '薄弱前置', cls: 'warn', defaultAct: '补稳前置 →' },
   note: { label: '到期复盘笔记', cls: 'accent', defaultAct: '打开复盘 →' },
  };
  const countPills = [];
  if (Number(counts.due_cards || 0) > 0) countPills.push(`<span class="chip warn kw-num">记忆卡 ${counts.due_cards}</span>`);
  if (Number(counts.active_wrong || 0) > 0) countPills.push(`<span class="chip err kw-num">错题 ${counts.active_wrong}</span>`);
  if (Number(counts.weak_prereqs || 0) > 0) countPills.push(`<span class="chip kw-num">弱前置 ${counts.weak_prereqs}</span>`);
  if (Number(counts.due_notes || 0) > 0) countPills.push(`<span class="chip accent kw-num">复盘笔记 ${counts.due_notes}</span>`);
  const estMin = Math.max(3, Number(rg.estimated_minutes || 10));

  return `<section class="card daily-review-guard" id="dailyReviewGuardCard" aria-label="当前必复习与复习节奏">
   <div class="daily-rg-head">
    <div class="daily-rg-title-wrap">
     <div class="daily-rg-title-line">
      <b style="font-size:14.5px">当前必复习 · 稳节奏</b>
      <span class="chip accent mono kw-num">约 ${estMin} 分钟</span>
     </div>
     <div class="tiny" style="color:var(--ink-2)">${esc(rg.summary || `先花约 ${estMin} 分钟稳住待复习项，再推进今日新内容更顺畅`)}</div>
    </div>
    <div class="daily-rg-counts">${countPills.join('')}</div>
   </div>
   ${
    items.length
     ? `<div class="daily-rg-grid">
         ${items
          .map((it) => {
           const km = kindMeta[it.kind] || { label: '待复习', cls: '', defaultAct: '前往 →' };
           const cleanTitle = String(it.title || km.label).trim();
           const cleanReason = cleanReasonText(it.reason || '');
           return `<div class="daily-rg-item">
             <div class="daily-rg-item-main">
              <div class="daily-rg-item-top">
               <span class="chip ${km.cls}">${esc(km.label)}</span>
               ${it.subject ? `<span class="tiny" style="color:var(--ink-3)">${esc(cleanSubjectLabel(it.subject))}</span>` : ''}
              </div>
              <div class="daily-rg-item-title" title="${esc(cleanTitle)}">${renderInlineMath(cleanTitle)}</div>
              ${cleanReason ? `<div class="daily-rg-item-reason" title="${esc(cleanReason)}">${renderInlineMath(cleanReason)}</div>` : ''}
             </div>
             <button type="button" class="btn sm" data-rg-kind="${esc(it.kind || '')}" data-rg-ref="${esc(it.ref || '')}" data-rg-id="${esc(it.id || '')}" data-rg-title="${esc(cleanTitle)}" style="flex:none;white-space:nowrap">${esc(it.action_label || km.defaultAct)}</button>
            </div>`;
          })
          .join('')}
        </div>`
     : ''
   }
  </section>`;
 }

 _renderPathSVG(pathConcepts, gaps, allConcepts, plan = {}, prereqDiag = null, activePathDetail = null, recentSessions = []) {
  const realMap = new Map();
  for (const c of allConcepts || []) {
   if (!c || c.kind === 'idea') continue;
   const nm = String(c.name || '').trim();
   if (nm) realMap.set(nm.toLowerCase(), c);
   if (c.id) realMap.set(String(c.id), c);
  }
  const resolveReal = (nameOrId) => {
   const key = String(nameOrId || '').trim();
   return realMap.get(key) || realMap.get(key.toLowerCase()) || null;
  };

  // 不截断长度、绝不拿无关节点硬凑 4 个假前置！严格按真实拓扑路径渲染
  let items = [];
  let hasRealEdges = false;
  if (activePathDetail && Array.isArray(activePathDetail.nodes) && activePathDetail.nodes.length) {
   items = activePathDetail.nodes.map((n) => ({
    id: n.id,
    name: n.name || n.full_name || '',
    fullName: n.full_name || n.name || '',
    status: n.status || 'new',
    mastery: Number(n.mastery || 0),
    zone: n.zone || '',
    reason: n.reason || '',
   }));
   hasRealEdges = Array.isArray(activePathDetail.edges) && activePathDetail.edges.length > 0;
  } else if (prereqDiag?.anchor && Array.isArray(prereqDiag.nodes) && prereqDiag.nodes.length) {
   const byHopDesc = [...prereqDiag.nodes].sort((a, b) => Number(b.hop || 1) - Number(a.hop || 1));
   items = [
    ...byHopDesc.map((n) => ({
     id: n.id,
     name: n.name,
     fullName: n.full_name || n.name,
     status: n.status || 'review',
     mastery: Number(n.mastery || 0),
     zone: n.zone,
     reason: n.reason,
    })),
    {
     id: prereqDiag.anchor.id,
     name: prereqDiag.anchor.name,
     fullName: prereqDiag.anchor.full_name || prereqDiag.anchor.name,
     status: prereqDiag.anchor.status || 'learning',
     mastery: Number(prereqDiag.anchor.mastery || 0),
     zone: 'anchor',
     reason: '今日当前学习锚点',
    },
   ];
   hasRealEdges = items.length >= 2;
  } else if (Array.isArray(pathConcepts) && pathConcepts.length) {
   items = pathConcepts
    .filter((c) => c && c.kind !== 'idea')
    .map((c, idx, arr) => {
     const hit = resolveReal(c.id || c.name) || c;
     return {
      id: hit.id || c.id || '',
      name: String(hit.name || '').trim(),
      fullName: String(hit.name || '').trim(),
      status: hit.status || 'new',
      mastery: Number(hit.mastery || 0),
      zone: idx === arr.length - 1 ? 'anchor' : '',
     };
    });
   hasRealEdges = items.length >= 2;
  }

  if (!items.length) {
   const latestSess = Array.isArray(recentSessions) && recentSessions.length ? recentSessions[0] : null;
   if (latestSess) {
    return `<div style="padding:18px 0;display:flex;flex-direction:column;align-items:flex-start;gap:8px">
     <div class="tiny">暂未绑定固定路线，可直接按你最近的聊天内容提炼 3–5 步原子知识点路径（不铺满整本教材）。</div>
     <button type="button" class="btn sm" data-customize-session="${esc(latestSess.id)}">从对话《${esc(latestSess.title)}》提炼原子路径 →</button>
    </div>`;
   }
   return `<div class="tiny" style="padding:22px 0">开始具体提问、或为笔记添加 #Tag 后，这里会按你的实际聊天与在学进度展示精简的原子知识点路径。</div>`;
  }

  // 若存在真实下游「后续解锁」且未在当前节点列表内，直接并入路径末尾作为虚线预览节点（不再单开一行重复显示）
  const nextStepCand = Array.isArray(activePathDetail?.next_steps) ? activePathDetail.next_steps[0] : null;
  const existingIds = new Set(items.map((it) => String(it.id || '')));
  let appendedNextEdge = null;
  if (nextStepCand && nextStepCand.id && !existingIds.has(String(nextStepCand.id))) {
   const anchorIdx = items.findIndex((it) => it.zone === 'anchor');
   const fromIdx = anchorIdx >= 0 ? anchorIdx : items.length - 1;
   items = [
    ...items,
    {
     id: String(nextStepCand.id),
     name: nextStepCand.name || nextStepCand.full_name || '',
     fullName: nextStepCand.full_name || nextStepCand.name || '',
     status: nextStepCand.status || 'new',
     mastery: Number(nextStepCand.mastery || 0),
     zone: 'next',
     reason: nextStepCand.reason || '完成当前节点后可自然解锁',
     isNextPreview: true,
    },
   ];
   appendedNextEdge = { iu: fromIdx, iv: items.length - 1, reason: nextStepCand.reason || '后续解锁', dashed: true };
  }

  // 聚焦 5～7 步核心窗口：优先采用后端 focus_window，未提供时本地截取围绕当前焦点的 6 步核心节点
  const totalNodeCount = items.length;
  let collapsedMastered = 0;
  let isWindowed = false;
  if (!this._expandFullPath && totalNodeCount > 7) {
   const fw = activePathDetail?.focus_window;
   let visibleSet = null;
   if (fw && Array.isArray(fw.visible_ids) && fw.visible_ids.length) {
    visibleSet = new Set(fw.visible_ids.map((x) => String(x)));
    const nextPrev = items.find((it) => it.isNextPreview);
    if (nextPrev && visibleSet.size < 7) visibleSet.add(String(nextPrev.id));
    collapsedMastered = Number(fw.collapsed_mastered || 0);
   } else {
    const anchorIdx = items.findIndex((it) => it.zone === 'anchor');
    const center = anchorIdx >= 0 ? anchorIdx : Math.max(0, items.length - 2);
    const chosen = new Set([String(items[center].id)]);
    const urgentBefore = items
     .slice(0, center)
     .filter((it) => it.zone === 'red' || it.zone === 'yellow' || it.status === 'review')
     .slice(-2);
    urgentBefore.forEach((it) => chosen.add(String(it.id)));
    for (let i = center - 1; i >= 0 && chosen.size < 4; i--) chosen.add(String(items[i].id));
    for (let i = center + 1; i < items.length && chosen.size < 6; i++) chosen.add(String(items[i].id));
    for (let i = center - 1; i >= 0 && chosen.size < 6; i--) chosen.add(String(items[i].id));
    visibleSet = chosen;
    collapsedMastered = items.filter((it) => !visibleSet.has(String(it.id)) && (it.status === 'mastered' || it.zone === 'green')).length;
   }
   const nextItems = items.filter((it) => visibleSet.has(String(it.id)));
   if (nextItems.length >= 2 && nextItems.length < totalNodeCount) {
    items = nextItems;
    isWindowed = true;
    // 重新校正 appendedNextEdge 下标
    if (appendedNextEdge) {
     const nextPrevIdx = items.findIndex((it) => it.isNextPreview);
     const anchIdxNow = items.findIndex((it) => it.zone === 'anchor');
     if (nextPrevIdx > 0) {
      appendedNextEdge = {
       ...appendedNextEdge,
       iu: anchIdxNow >= 0 && anchIdxNow < nextPrevIdx ? anchIdxNow : nextPrevIdx - 1,
       iv: nextPrevIdx,
      };
     } else {
      appendedNextEdge = null;
     }
    }
   }
  }

  // 动态宽度：节点多时不压扁截断，自动平滑横向滚动；边严格按真实 DAG 连边绘制（绝不画假相邻箭头）
  const step = items.length === 1 ? 260 : 136;
  const w = Math.max(items.length === 1 ? 280 : 520, items.length * step);
  const idxById = new Map(items.map((it, idx) => [String(it.id || ''), idx]));
  const rawEdges = Array.isArray(activePathDetail?.edges) ? activePathDetail.edges : null;
  const realEdgePairs = [];
  if (rawEdges) {
   const seenEdge = new Set();
   for (const e of rawEdges) {
    const iu = idxById.get(String(e.src || ''));
    const iv = idxById.get(String(e.dst || ''));
    if (iu === undefined || iv === undefined || iu >= iv) continue;
    const ek = `${iu}->${iv}`;
    if (seenEdge.has(ek)) continue;
    seenEdge.add(ek);
    realEdgePairs.push({ iu, iv, reason: e.reason || '', dashed: false });
   }
  } else if (hasRealEdges) {
   for (let i = 1; i < items.length; i++) realEdgePairs.push({ iu: i - 1, iv: i, reason: '', dashed: false });
  }
  if (appendedNextEdge) realEdgePairs.push(appendedNextEdge);

  const hasSkipArcs = realEdgePairs.some((p) => p.iv > p.iu + 1);
  const cy = hasSkipArcs ? 38 : 27;
  const svgH = hasSkipArcs ? 118 : 106;
  const edgeSVG = realEdgePairs
   .map(({ iu, iv, reason, dashed }) => {
    const x1 = step * (iu + 0.5) + 21;
    const x2 = step * (iv + 0.5) - 21;
    if (x2 <= x1 + 6) return '';
    const prevDone = items[iu]?.zone === 'green' || items[iu]?.status === 'mastered';
    const edgeCol = dashed ? 'var(--line-2)' : prevDone ? 'var(--ok)' : 'var(--line-2)';
    const titleTag = reason ? `<title>${esc(reason)}</title>` : '';
    if (iv === iu + 1) {
     const mx = ((x1 + x2) / 2).toFixed(1);
     return `
      <g>${titleTag}
       <line x1="${x1}" y1="${cy}" x2="${x2}" y2="${cy}" stroke="${edgeCol}" stroke-width="1" ${dashed ? 'stroke-dasharray="3 3" opacity="0.65"' : 'opacity="0.55"'}/>
       ${dashed ? '' : `<line x1="${x1}" y1="${cy}" x2="${x2}" y2="${cy}" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="3 6" opacity="0.52" class="daily-flow-line"/>`}
       <polygon points="${Number(mx) - 2.4},${cy - 2.4} ${Number(mx) + 2.4},${cy} ${Number(mx) - 2.4},${cy + 2.4}" fill="var(--bg-elev)" stroke="var(--ink-3)" stroke-width="1.15" stroke-linejoin="round"/>
      </g>`;
    }
    const sx = step * (iu + 0.5);
    const tx = step * (iv + 0.5);
    const midX = ((sx + tx) / 2).toFixed(1);
    const span = iv - iu;
    const arcY = Math.max(5, cy - 22 - Math.min(14, (span - 2) * 5));
    const yStart = cy - 16;
    return `
     <g>${titleTag}
      <path d="M ${sx} ${yStart} Q ${midX} ${arcY} ${tx} ${yStart}" fill="none" stroke="${edgeCol}" stroke-width="1.1" stroke-dasharray="3 3" opacity="0.68"/>
      <polygon points="${tx - 3},${yStart - 4} ${tx + 2.6},${yStart - 1} ${tx - 3},${yStart + 2}" fill="var(--bg-elev)" stroke="var(--ink-3)" stroke-width="1.05" stroke-linejoin="round"/>
     </g>`;
   })
   .join('');

  // 合并展示同主题未连边分支时，在无边跨越的边界处画一条极轻的虚线分隔，明确表达“同主题并列、非假前置”
  const dividerSVG = items.length > 1
   ? items
      .slice(1)
      .map((_, k) => {
       const splitIdx = k + 1;
       const crossed = realEdgePairs.some((p) => p.iu < splitIdx && p.iv >= splitIdx);
       if (crossed) return '';
       const dx = (step * splitIdx).toFixed(1);
       return `<line x1="${dx}" y1="${cy - 14}" x2="${dx}" y2="${cy + 14}" stroke="var(--line)" stroke-width="1" stroke-dasharray="2 3" opacity="0.7"/>`;
      })
      .join('')
   : '';

  const windowBarHTML =
   totalNodeCount > 7
    ? `<div class="kw-path-window-bar">
        <div class="kw-path-window-left">
         ${isWindowed && collapsedMastered > 0 ? `<span class="chip ok kw-num">✓ 已稳 ${collapsedMastered} 步</span>` : ''}
         <span class="tiny kw-num">${isWindowed ? `聚焦核心 ${items.length} / 共 ${totalNodeCount} 步` : `已展开全部 ${totalNodeCount} 步`}</span>
        </div>
        <button type="button" class="kw-text-link tiny" id="btnToggleFullPath">${this._expandFullPath ? '收起为聚焦窗口' : `展开全部 ${totalNodeCount} 步`}</button>
       </div>`
    : '';

  return `
   ${windowBarHTML}
   <div class="kw-path-scroll-wrap" data-edge-fade="x">
    <svg viewBox="0 0 ${w} ${svgH}" class="daily-path-svg" style="width:${items.length > 4 ? `${w}px` : '100%'};min-width:${items.length > 4 ? `${w}px` : '0'};max-width:${items.length > 4 ? 'none' : '100%'};height:${svgH}px;display:block">
     ${edgeSVG}
     ${dividerSVG}
     ${items
      .map((c, i) => {
       const cx = items.length === 1 ? w * 0.5 : step * (i + 0.5);
       const mPct = Math.round(Number(c.mastery || 0) * 100);
       const rawN = String(c.name || '');
       const perLine = items.length > 3 ? 8 : 10;
       const linesCount = svgNameLines(rawN, perLine).length;
       const zoneLbl = c.isNextPreview ? '下一步' : c.zone === 'red' ? '前置红区' : c.zone === 'yellow' ? '前置待稳' : c.zone === 'anchor' ? '当前学习' : c.status === 'mastered' ? '已稳' : '掌握';
       const pctCol = c.isNextPreview ? 'var(--ink-3)' : c.zone === 'red' ? 'var(--err)' : c.zone === 'yellow' ? 'var(--warn)' : c.zone === 'anchor' ? 'var(--accent)' : c.status === 'mastered' ? 'var(--ok)' : 'var(--ink-3)';
       const nameY = cy + 34;
       const pctY = linesCount > 1 ? cy + 70 : cy + 53;
       const nodeAttr = c.isNextPreview
        ? `data-select-path="${esc(c.id)}" opacity="0.82"`
        : `data-path-concept="${esc(c.fullName || c.name)}"`;
       return `
        <g class="daily-path-node" ${nodeAttr} style="cursor:pointer">
         <title>${esc(c.fullName || c.name)} · 掌握度 ${mPct}%${c.reason ? `（${c.reason}）` : ''}${c.isNextPreview ? '（点击切换至该后续路径）' : '（点击开始学习）'}</title>
         ${renderPathMedallionSVG(cx, cy, c)}
         <text y="${nameY}" text-anchor="middle" font-size="12" font-weight="${c.zone === 'anchor' ? '600' : '500'}" fill="var(--ink)">${svgNameTspans(rawN, cx, perLine)}</text>
         <text x="${cx}" y="${pctY}" text-anchor="middle" font-size="11" fill="${pctCol}" class="kw-num">${c.isNextPreview ? '下一步 →' : `${zoneLbl} ${mPct}%`}</text>
        </g>
       `;
      })
      .join('')}
    </svg>
   </div>
  `;
 }

 _normalizeReportDaily(report) {
  const rows = Array.isArray(report?.daily) ? report.daily : [];
  return rows.map((row) => {
   const rawM = Number(row?.minutes || 0);
   const att = Number(row?.attempts || 0);
   const rev = Number(row?.reviews || 0);
   const mins = rawM > 0 ? rawM : att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
   return { ...row, minutes: mins, attempts: att, reviews: rev };
  });
 }

 _renderWeeklyBars(daily) {
  if (!daily.length) return '';
  const norm = daily.map((d) => {
   const rawM = Number(d?.minutes || 0);
   const att = Number(d?.attempts || 0);
   const rev = Number(d?.reviews || 0);
   const mins = rawM > 0 ? rawM : att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
   return { ...d, minutes: mins, attempts: att, reviews: rev };
  });
  const maxMin = Math.max(15, ...norm.map((d) => Number(d.minutes || 0)));
  return `
   <div class="daily-week-bars" aria-label="近7天每日学习分钟">
    ${norm
     .map((d) => {
      const mins = Math.max(0, Number(d.minutes || 0));
      const pct = mins > 0 ? Math.max(14, Math.round((mins / maxMin) * 100)) : 0;
      const rawDate = String(d.date || '');
      const mdMatch = rawDate.match(/(\d{2})-(\d{2})$/);
      const shortLbl = mdMatch ? `${Number(mdMatch[1])}/${Number(mdMatch[2])}` : rawDate.slice(5);
      const revCnt = Number(d.reviews || 0);
      const barTip = getUiLang() === 'en'
       ? `${rawDate}: ${mins} min · ${d.attempts || 0} Qs · ${revCnt} reviews`
       : `${rawDate}: ${mins} 分钟 · ${d.attempts || 0} 题 · ${revCnt} 次复习`;
      return `<div class="daily-bar-col" title="${esc(barTip)}">
       <span class="mono tiny daily-bar-val">${mins > 0 ? `${mins}′` : ''}</span>
       <div class="daily-bar-track">${mins > 0 ? `<div class="daily-bar-fill" style="height:${pct}%"></div>` : '<div class="daily-bar-empty"></div>'}</div>
       <span class="mono tiny daily-bar-lbl">${esc(shortLbl)}</span>
      </div>`;
     })
     .join('')}
   </div>
  `;
 }

 bindEvents(container) {
  const refreshAll = async () => {
   await this.load(true);
   this.renderInto(container);
  };

  const openGoals = () => openGoalPlannerModal(this.app, refreshAll);

  container.querySelector('#btnTopGoalPlanner')?.addEventListener('click', openGoals);
  const goalRingBtn = container.querySelector('#dailyGoalRingBtn');
  goalRingBtn?.addEventListener('click', openGoals);
  goalRingBtn?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault();
    openGoals();
   }
  });
  container.querySelector('#btnHeroSetGoal')?.addEventListener('click', openGoals);
  container.querySelector('#btnEmptyPlanGoal')?.addEventListener('click', openGoals);
  container.querySelector('#btnEmptySetupCloudModel')?.addEventListener('click', () => {
   this.app.switchView('studio', 'models');
  });
  container.querySelector('#btnEmptyGoChat')?.addEventListener('click', (e) => {
   this.chat.setHomeMode('chat', getOriginFromEvent(e));
  });
  syncGlobalDemoModeIndicator(this.app, this.app?.chat?.meta || null);
  container.querySelector('#btnEmptyGoStore')?.addEventListener('click', (e) => {
   this.app.switchView('store', { fullView: true, tab: 'all', returnView: 'daily' }, e);
  });
  container.querySelector('#btnHeroInitGuide')?.addEventListener('click', () => {
   openOnboardingModal(this.app, refreshAll);
  });
  container.querySelector('#btnTopEduIdentity')?.addEventListener('click', () => {
   openOnboardingModal(this.app, refreshAll);
  });

  container.querySelector('#btnDailyTopMore')?.addEventListener('click', (ev) => {
   const rh = String(Number(this.data?.todayQueue?.sprint_config?.rollover_hour ?? 0)).padStart(2, '0');
   const cCnt = getPendingSyncConflicts().length;
   const trackCnt = (this.app.userTracks || []).length;
   const lang = getUiLang();
   const tracksExtra = trackCnt
    ? lang === 'en'
      ? ` · ${trackCnt} tracks`
      : lang === 'ja'
        ? ` · ${trackCnt} テーマ`
        : ` · ${trackCnt} 专题`
    : '';
   const hasDirectLlm = hasConfiguredDirectModel();
   const items = [
    {
     value: 'chat',
     icon: ICONS.modeChat,
     label: '进入 AI 对话',
     sub: '直接开始新对话或继续最近讨论',
    },
    {
     value: 'goals',
     icon: ICONS.modeTutor,
     label: '制定或管理学习目标',
     sub: '调整主攻方向、考试倒计时与每日时长',
    },
    {
     value: 'home_layout',
     icon: ICONS.pluginVault,
     label: '自定义首页模块',
     sub: '调整卡片显隐、顺序与布局预设',
    },
    {
     value: 'calibrate',
     icon: ICONS.sparkles,
     label: 'AI 自适应校准习惯',
     sub: '按近期表现与错题自动调整讲解节奏',
    },
    {
     value: 'edu',
     icon: ICONS.persona,
     label: '学习背景与主攻方向',
     sub: `${translateUiString(this.app.userEduLabel || '设置学习背景')}${tracksExtra}`,
    },
    {
     value: 'rollover',
     icon: ICONS.memory,
     label: `每日切日时间 · 切日 ${rh}:00`,
     sub: '设置每日换日时刻（0–12 点）与考前冲刺缓冲',
    },
   ];
   if (container.querySelector('#btnServerCfg')) {
    items.push({
     value: 'server',
     icon: ICONS.modelLocal,
     label: !this.offline ? '本机服务与多端连接' : hasDirectLlm ? '手机直连已就绪' : '配置模型或连接电脑',
     sub: '查看连接状态、切换后端地址或局域网同步',
    });
   }
   if (cCnt > 0) {
    items.push({
     value: 'conflicts',
     icon: ICONS.alert,
     label: `待确认同步冲突 (${cCnt})`,
     sub: '逐项确认跨设备冲突副本',
    });
   }
   openPopover(
    ev.currentTarget,
    items,
    '',
    (val) => {
     if (val === 'chat') container.querySelector('#btnSwitchToChat')?.click();
     else if (val === 'goals') container.querySelector('#btnTopGoalPlanner')?.click();
     else if (val === 'home_layout') {
      if (typeof this.app?.openStudioOverlay === 'function') this.app.openStudioOverlay('set_home');
      else this.app?.switchView?.('studio', 'set_home');
     } else if (val === 'calibrate') this._openAiCalibrationModal(this.data?.adaptive || {}, refreshAll);
     else if (val === 'edu') container.querySelector('#btnTopEduIdentity')?.click();
     else if (val === 'rollover') container.querySelector('#btnSprintCfg')?.click();
     else if (val === 'server') container.querySelector('#btnServerCfg')?.click();
     else if (val === 'conflicts') container.querySelector('#btnDailyConflicts')?.click();
    },
    { headerTitle: '今日偏好与快捷操作', width: 288 }
   );
  });

  // 自适应起步卡片：点击直接按该学段推荐的切入模式开课
  container.querySelectorAll('[data-adaptive-starter]').forEach((btn) => {
   btn.onclick = async (e) => {
    const mode = btn.dataset.spMode || 'tutor';
    const title = btn.dataset.spTitle || '起步学习';
    const prompt = btn.dataset.spPrompt || `请带我学习${title}`;
    await this.chat.createNewSession(mode, prompt, title, getOriginFromEvent(e));
   };
  });

  // 一行轻巧入口直达「自定义知络 · 个性与讲解风格」
  container.querySelector('#btnAdaptOpenCustomize')?.addEventListener('click', () => {
   if (this.app.openStudioOverlay) this.app.openStudioOverlay('custom_style');
   else this.app.switchView('studio', 'custom_style');
  });

  container.querySelector('#btnDailyExpandSb')?.addEventListener('click', () => {
   document.getElementById('shell')?.classList.toggle('collapsed');
  });

  container.querySelector('#btnDailyConflicts')?.addEventListener('click', () => {
   this.app.switchView('studio', 'sync', null, { fast: true });
  });

  container.querySelector('#btnHomeRotateRecs')?.addEventListener('click', () => {
   const prevOff = this.chat.starterOffset || 0;
   const recsCnt = (this.data?.concepts || []).filter((c) => c.kind !== 'idea' && c.status !== 'mastered').length + (this.data?.recs || []).length;
   if (recsCnt <= 4) {
    toast('当前候选专题均已展示，添加更多目标或题库后可切换更多方向', '◎');
    return;
   }
   this.chat.starterOffset = prevOff + 4;
   this.renderInto(container);
  });

  container.querySelectorAll('[data-claim-rec-id]').forEach((btn) => {
   btn.onclick = async (e) => {
    const recId = btn.dataset.claimRecId;
    const title = btn.dataset.claimRecTitle || '今日推荐';
    const mode = btn.dataset.claimRecMode || 'tutor';
    const conceptId = btn.dataset.claimRecConcept || '';
    const prompt = btn.dataset.claimRecPrompt || `请带我系统学习一下${title}`;
    saveTodayClaim(recId, { status: 'opened', title });
    await this.chat.createNewSession(mode, prompt, title, getOriginFromEvent(e), { topic: title });
   };
  });

  container.querySelector('#btnHeroReviewFirst')?.addEventListener('click', async (e) => {
   const btn = e.currentTarget;
   const recId = btn.dataset.recId;
   const title = btn.dataset.recTitle || '今日复习';
   const mode = btn.dataset.recMode || 'tutor';
   const prompt = btn.dataset.recPrompt || `先帮我复习巩固一下${title}`;
   saveTodayClaim(recId, { status: 'opened', title });
   await this.chat.createNewSession(mode, prompt, `复习 · ${title}`, getOriginFromEvent(e), { topic: title });
  });

  container.querySelectorAll('[data-tq-note-rev]').forEach((b) => {
   b.onclick = async (e) => {
    e.stopPropagation();
    const path = b.dataset.tqNoteRev;
    const isMastered = b.dataset.mastered === '1';
    const days = b.dataset.days ? Number(b.dataset.days) : null;
    try {
     await api.post('/api/notes/review', isMastered ? { path, mastery_state: 'mastered' } : { path, days });
     toast(isMastered ? '笔记已标记为已掌握' : `已安排 ${days} 天后再次复习该笔记`, '✓');
     await refreshAll();
    } catch (err) {
     toast(err.message || '离线模式暂存失败', '△');
    }
   };
  });

  container.querySelectorAll('.tq-row[data-tq-open], .tq-preview-chip[data-tq-open]').forEach((row) => {
   row.onclick = async () => {
    const kind = row.dataset.tqKind;
    const ref = row.dataset.tqRef;
    const title = row.dataset.tqTitle;
    saveTodayClaim(row.dataset.tqOpen, { status: 'opened', title });
    if (kind === 'note' && ref) {
     this.app.openNoteByPath(ref);
    } else if (kind === 'node') {
     this.chat.createNewSession('tutor', `帮我巩固薄弱知识点：${title}，从前置基础切入，再出一道小题考考我。`, `巩固 · ${title}`, null, { topic: title });
    } else if (kind === 'wrong') {
     this.app.learn.tab = 'wrong';
     await this.app.switchView('learn');
    } else if (kind === 'card') {
     this.app.learn.tab = 'overview';
     await this.app.switchView('learn');
    }
   };
  });

  container.querySelector('#btnSprintCfg')?.addEventListener('click', () => {
   const cfg = this.data?.todayQueue?.sprint_config || { exam_date: '', daily_minutes: 60, buffer_days: 3, rollover_hour: 0 };
   openModal({
    title: '考前冲刺与每日换日设置',
    width: 460,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div>
       <div class="tiny" style="margin-bottom:4px">目标考试 / 验收日期（选填）</div>
       <input class="input" type="date" id="spExamDate" value="${esc(cfg.exam_date || '')}">
      </div>
      <div class="grid-2" style="gap:10px">
       <div>
        <div class="tiny" style="margin-bottom:4px">每日学习分钟数（1–720）</div>
        <input class="input" type="number" id="spDailyMin" min="1" max="720" step="1" value="${Number(cfg.daily_minutes || 60)}">
       </div>
       <div>
        <div class="tiny" style="margin-bottom:4px">考前缓冲期天数（自动暂停新卡）</div>
        <input class="input" type="number" id="spBufferDays" min="0" max="14" step="1" value="${Number(cfg.buffer_days ?? 3)}">
       </div>
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">每日切日时间（默认 00:00，支持 0–12 点按作息自定义）</div>
       <select class="input" id="spRolloverHr">
        ${Array.from({ length: 13 }, (_, h) => `<option value="${h}" ${Number(cfg.rollover_hour ?? 0) === h ? 'selected' : ''}>${h === 0 ? '00:00（午夜零点）' : `凌晨 ${String(h).padStart(2, '0')}:00 换日`}</option>`).join('')}
       </select>
      </div>
     </div>`,
    footHTML: `<button type="button" class="btn primary" id="btnSaveSprintCfg">保存并刷新队列</button>`,
    onMount: (mRoot, close) => {
     enhanceSelects(mRoot);
     mRoot.querySelector('#btnSaveSprintCfg').onclick = async () => {
      const dm = Number(mRoot.querySelector('#spDailyMin')?.value);
      const bd = Number(mRoot.querySelector('#spBufferDays')?.value);
      const rh = Number(mRoot.querySelector('#spRolloverHr')?.value ?? 0);
      if (!Number.isInteger(dm) || dm < 1 || dm > 720) {
       toast('每日学习时长需为 1–720 之间的整数分钟', '△');
       return;
      }
      if (!Number.isInteger(bd) || bd < 0 || bd > 14) {
       toast('考前缓冲期天数需在 0–14 之间', '△');
       return;
      }
      if (!Number.isInteger(rh) || rh < 0 || rh > 12) {
       toast('切日时间需在 0–12 点之间', '△');
       return;
      }
      const nextCfg = {
       exam_date: mRoot.querySelector('#spExamDate')?.value || '',
       daily_minutes: dm,
       buffer_days: bd,
       rollover_hour: rh,
      };
      try {
       await api.put('/api/learn/sprint-config', nextCfg);
       try {
        localStorage.setItem('kw_sprint_cfg_v1', JSON.stringify(nextCfg));
       } catch {}
       close();
       toast('冲刺与换日参数已保存', '✓');
       await refreshAll();
      } catch (err) {
       toast(err?.message || '保存失败，请检查参数范围', '△');
      }
     };
    },
   });
  });

  container.querySelector('#btnServerCfg')?.addEventListener('click', () => {
   openServerConfigModal(async () => {
    await this.chat.refreshMeta().catch(() => {});
    await this.chat.refreshSessions().catch(() => {});
    await refreshAll();
   });
  });

  const emptyWel = container.querySelector('.daily-empty-welcome');
  if (emptyWel) mountEmptyStarfield(emptyWel);

  // 顶部提示条平滑高度长出（240ms --ease-out，下方卡片位移跟随不跳）
  const bannerWrap = container.querySelector('#dailyBannerWrap');
  if (bannerWrap && !bannerWrap.classList.contains('is-open')) {
   this._bannerShownOnce = true;
   requestAnimationFrame(() => bannerWrap.classList.add('is-open'));
  }

  // 首页目标进度细环：首次加载时顺时针填满一次（600ms），减少动态效果下直接落位
  const ringArc = container.querySelector('#dailyGoalRingArc');
  if (ringArc && !this._ringAnimated) {
   this._ringAnimated = true;
   const targetOffset = ringArc.dataset.targetOffset;
   const reduced = this._isReducedMotionPreferred();
   if (reduced) {
    ringArc.style.transition = 'none';
    ringArc.setAttribute('stroke-dashoffset', targetOffset);
   } else {
    requestAnimationFrame(() => {
     requestAnimationFrame(() => ringArc.setAttribute('stroke-dashoffset', targetOffset));
    });
   }
  }

  container.querySelector('#btnDismissOfflineBanner')?.addEventListener('click', () => {
   sessionStorage.setItem('kw_hide_daily_offline', '1');
   const wrap = container.querySelector('#dailyBannerWrap');
   if (wrap) {
    wrap.classList.remove('is-open');
    setTimeout(() => wrap.remove(), 250);
   } else {
    container.querySelector('#dailyOfflineBanner')?.remove();
   }
  });

  container.querySelector('#btnOfflineDirectModel')?.addEventListener('click', () => {
   this.app.switchView('studio', 'models');
  });

  container.querySelector('#btnOfflineQuickDiscover')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   const statusEl = container.querySelector('#dailyOfflineStatusTxt');
   btn.disabled = true;
   btn.textContent = '正在找…';
   try {
    const res = await autoDiscoverAndSyncLan({
     onProgress: (txt) => {
      if (statusEl) statusEl.textContent = txt;
     },
    });
    toast(`连上电脑 ${res.serverName || '知络电脑'} 了，学习资料已同步到手机`, '✓', 3500);
    await refreshAll();
   } catch (e) {
    toast(e.message || '没找到同一 Wi-Fi 下的电脑', '△', 4200);
    if (statusEl) statusEl.textContent = '没找到同一 Wi-Fi 下的电脑，可以直接点去配模型在手机上聊';
    btn.disabled = false;
    btn.textContent = '连电脑';
   }
  });

  container.querySelector('#btnOfflineCfg')?.addEventListener('click', () => {
   this.app.switchView('studio', 'sync');
  });

  container.querySelector('#btnSwitchToChat')?.addEventListener('click', (e) => {
   this.chat.setHomeMode('chat', e);
  });

  container.querySelector('#btnHeroModelHint')?.addEventListener('click', () => {
   this.app.switchView('studio', 'models');
  });

  container.querySelector('#btnHeroContinueTopic')?.addEventListener('click', async (e) => {
   const sid = e.currentTarget.dataset.sid;
   if (sid) await this.chat.selectSession(sid, getOriginFromEvent(e));
  });

  container.querySelector('#btnHeroStartTutor')?.addEventListener('click', (e) => {
   const btn = e.currentTarget;
   const cname = btn.dataset.concept || '当前主题';
   const cid = btn.dataset.conceptId || '';
   const recId = btn.dataset.recId || '';
   if (recId) saveTodayClaim(recId, { status: 'opened', title: cname });
   document.getElementById('sidebar')?.classList.remove('mobile-open');
   this.chat.createNewSession(
    'tutor',
    `讲讲${cname}，从我已经掌握的前置概念出发，带我循序渐进理解。`,
    `学习 · ${cname}`,
    getOriginFromEvent(e),
    { topic: cname }
   );
  });

  container.querySelector('#btnHeroResumeSess')?.addEventListener('click', async (e) => {
   const sid = e.currentTarget.dataset.sid;
   const origin = getOriginFromEvent(e);
   await this.chat.selectSession(sid, origin);
  });

  const quickInp = container.querySelector('#dailyQuickInput');
  const sendQuick = (ev) => {
   const q = (quickInp?.value || '').trim();
   if (!q) {
    this.chat.setHomeMode('chat', ev);
    return;
   }
   quickInp.value = '';
   this.chat.createNewSession('chat', q, '', getOriginFromEvent(ev));
  };
  container.querySelector('#btnDailyQuickSend')?.addEventListener('click', sendQuick);
  quickInp?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter') {
    e.preventDefault();
    sendQuick(e);
   }
  });

  container.querySelector('#btnDailyPinMainline')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   const nextPin = !Boolean(this.data?.plan?.pinned);
   btn.disabled = true;
   try {
    const res = await api.post('/api/learn/plan/pin', { pinned: nextPin });
    if (res?.plan) this.data.plan = res.plan;
    else if (this.data?.plan) this.data.plan.pinned = nextPin;
    this.renderInto(container);
    toast(
     nextPin
      ? '已锁定今日主线：跨科探索仅记录学习时长与概念事件，不再改写剩余计划块'
      : '已解除主线锁定：后续跨科新主题将实时切换今日主线',
     '✓',
     3600
    );
   } catch (e) {
    btn.disabled = false;
    toast(e.message || '切换主线锁定失败', '✕');
   }
  });

  container.querySelector('#btnDailyAiPlan')?.addEventListener('click', async () => {
   toast('AI 正在结合你的多任务目标与题库重新编排今日计划…', '✓');
   try {
    const res = await api.post('/api/learn/ai-arrange', { kind: 'plan' });
    this.data.plan = res.plan;
    this.renderInto(container);
    toast('今日计划已由 AI 重新编排完成', '✓');
   } catch (e) {
    toast(e.message || '编排失败', '✕');
   }
  });

  // 今日首页原地 Bento 积木网格编辑 / 设置直达 / 恢复默认布局
  container.querySelector('#btnToggleDailyEditLayout')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   this.setEditLayoutMode(!this._editLayoutMode, container);
  });
  container.querySelector('#btnDailyBentoDone')?.addEventListener('click', () => {
   this.setEditLayoutMode(false, container);
  });
  container.querySelector('#btnDailyEmptyStartEdit')?.addEventListener('click', () => {
   this.setEditLayoutMode(true, container);
  });
  const resetBentoLayout = (ev) => {
   ev?.stopPropagation?.();
   this.app?.applyHomeLayout?.(cloneDefaultHomeLayout(), { persist: true });
   toast('已恢复默认均衡拼图布局', '✓');
  };
  container.querySelector('#btnDailyBentoReset')?.addEventListener('click', resetBentoLayout);
  container.querySelector('#btnDailyRestoreLayout')?.addEventListener('click', resetBentoLayout);
  container.querySelectorAll('[data-open-home-layout]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    this._editLayoutMode = false;
    this.app?.switchView?.('studio', { tab: 'prefs', focusSection: 'home-layout' }, ev);
   });
  });

  if (this._editLayoutMode) {
   container.querySelectorAll('[data-bento-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
     const pid = btn.dataset.bentoPreset || 'balanced';
     const found = HOME_LAYOUT_PRESETS.find((x) => x.id === pid);
     this.app?.applyHomeLayout?.(getHomeLayoutPreset(pid), { persist: true });
     toast(`已切换为“${found?.label || pid}”布局`, '✓', 1600);
    });
   });
   container.querySelectorAll('[data-bento-size-id]').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
     ev.stopPropagation();
     const id = btn.dataset.bentoSizeId;
     const sz = btn.dataset.bentoSize;
     if (!id || !sz) return;
     this.app?.applyHomeLayout?.(setHomeLayoutSize(this.app.homeLayout, id, sz), { persist: true });
    });
   });
   container.querySelectorAll('[data-bento-move]').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
     ev.stopPropagation();
     const id = btn.dataset.bentoMove;
     const dir = Number(btn.dataset.bentoDir || -1);
     if (!id) return;
     this.app?.applyHomeLayout?.(
      moveHomeLayoutItemFlat(this.app.homeLayout, id, dir, { visibleOnly: true }),
      { persist: true }
     );
    });
   });
   container.querySelectorAll('[data-bento-hide]').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
     ev.stopPropagation();
     const id = btn.dataset.bentoHide;
     if (!id) return;
     this.app?.applyHomeLayout?.(toggleHomeLayoutItem(this.app.homeLayout, id, false), { persist: true });
    });
   });
   container.querySelectorAll('[data-bento-show]').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
     ev.stopPropagation();
     const id = btn.dataset.bentoShow;
     if (!id) return;
     this.app?.applyHomeLayout?.(
      toggleHomeLayoutItem(this.app.homeLayout, id, true, { moveToEnd: true }),
      { persist: true }
     );
    });
   });

   const tiles = container.querySelectorAll('.daily-bento-tile[draggable="true"]');
   tiles.forEach((tile) => {
    const tileId = tile.dataset.bentoId || '';
    tile.addEventListener('dragstart', (ev) => {
     if (ev.target && ev.target.closest?.('button')) {
      ev.preventDefault();
      return;
     }
     this._draggingBentoId = tileId;
     if (ev.dataTransfer) {
      ev.dataTransfer.effectAllowed = 'move';
      ev.dataTransfer.setData('text/plain', tileId);
     }
     requestAnimationFrame(() => tile.classList.add('is-dragging'));
    });
    tile.addEventListener('dragover', (ev) => {
     if (!this._draggingBentoId || this._draggingBentoId === tileId) return;
     ev.preventDefault();
     if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move';
     tile.classList.add('is-drop-target');
    });
    tile.addEventListener('dragleave', (ev) => {
     if (ev.relatedTarget && tile.contains(ev.relatedTarget)) return;
     tile.classList.remove('is-drop-target');
    });
    tile.addEventListener('drop', (ev) => {
     ev.preventDefault();
     tile.classList.remove('is-drop-target');
     const srcId = this._draggingBentoId || ev.dataTransfer?.getData('text/plain') || '';
     this._draggingBentoId = '';
     if (!srcId || srcId === tileId) return;
     this.app?.applyHomeLayout?.(reorderHomeLayoutItem(this.app.homeLayout, srcId, tileId), { persist: true });
    });
    tile.addEventListener('dragend', () => {
     this._draggingBentoId = '';
     container.querySelectorAll('.daily-bento-tile.is-dragging, .daily-bento-tile.is-drop-target').forEach((el) => {
      el.classList.remove('is-dragging', 'is-drop-target');
     });
    });
   });
  }

  // 今日复习护航卡一键直达动作（记忆卡 / 错题本 / 薄弱前置巩固 / 到期复盘笔记）
  container.querySelectorAll('[data-rg-kind]').forEach((btn) => {
   btn.addEventListener('click', async (ev) => {
    ev.stopPropagation();
    const kind = btn.dataset.rgKind || '';
    const ref = btn.dataset.rgRef || '';
    const title = btn.dataset.rgTitle || '';
    if (kind === 'card') {
     if (this.app?.learn) this.app.learn.tab = 'overview';
     await this.app?.switchView?.('learn', null, ev);
    } else if (kind === 'wrong') {
     if (this.app?.learn) this.app.learn.tab = 'wrong';
     await this.app?.switchView?.('learn', null, ev);
    } else if (kind === 'note') {
     if (ref) await this.app?.openNoteByPath?.(ref);
     else await this.app?.switchView?.('notes', null, ev);
    } else if (kind === 'prereq') {
     const targetName = ref || title || '前置概念';
     await this.chat?.startPrereqBoostSession?.({
      missing: targetName,
      currentTopic: this.data?.learningPaths?.active_path?.anchor?.name || '',
      reason: '首页复习列表建议优先补稳这个前置知识点',
      returnSid: this.chat?.activeSid || '',
     });
    }
   });
  });

  // 聚焦窗口 ↔ 展开全部路径切换
  container.querySelector('#btnToggleFullPath')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   this._expandFullPath = !this._expandFullPath;
   this.renderInto(container);
  });

  // 切换不同在学知识点的合并学习路径（带单调 _pathSwitchSeq 防并发乱序）
  container.querySelectorAll('[data-select-path]').forEach((btn) => {
   btn.addEventListener('click', async (ev) => {
    ev.stopPropagation();
    const cid = btn.dataset.selectPath;
    if (!cid || this.offline) return;
    const seq = (this._pathSwitchSeq = (this._pathSwitchSeq || 0) + 1);
    this._selectedPathId = cid;
    this._expandFullPath = false;
    try {
     const tr = (this.data?.learningPaths?.tracks || []).find((x) => x.id === cid);
     const incIds = Array.isArray(tr?.merged_ids) ? tr.merged_ids.filter(Boolean) : [];
     const detail = incIds.length
      ? await api.get(`/api/learn/learning-paths/${encodeURIComponent(cid)}?include=${encodeURIComponent(incIds.join(','))}`)
      : await api.get(`/api/learn/learning-paths/${encodeURIComponent(cid)}`);
     if (seq !== this._pathSwitchSeq || !container.isConnected) return;
     if (this.data) {
      this.data.learningPaths = {
       ...(this.data.learningPaths || { tracks: [] }),
       active_id: cid,
       active_path: detail,
      };
      this.data.pathConcepts = detail?.nodes || [];
      if (detail?.diagnostics) this.data.prereqDiag = detail.diagnostics;
     }
     this.renderInto(container);
    } catch (e) {
     toast(e?.message || '切换学习路径失败', '✕');
    }
   });
  });

  // 展开/收起更多在学路径标签
  container.querySelector('#btnToggleAllPathTracks')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   this._showAllPathTracks = !this._showAllPathTracks;
   this.renderInto(container);
  });

  // 移除当前选中的学习路径（持久化隐藏，不删除笔记与知识图谱）
  container.querySelector('#btnDismissCurPath')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   const lp = this.data?.learningPaths || {};
   const cid = lp.active_id || lp.active_path?.anchor?.id || '';
   if (!cid || this.offline) return;
   const activeTr = (lp.tracks || []).find((tr) => tr.id === cid);
   const label = activeTr?.label || lp.active_path?.anchor?.name || '此学习路径';
   const incIds = Array.isArray(activeTr?.merged_ids) ? activeTr.merged_ids.filter(Boolean) : [];
   this._confirmDismissLearningPath({ cid, label, incIds, container });
  });

  // 统一入口：结合当前在学与具体聊天内容定制、拆细或 AI 自动更新路径
  const openCustomize = (conceptId, topicName, mode = 'auto', sessionId = '') => {
   this._openCustomizePathModal({ conceptId, topicName, mode, sessionId, onSaved: refreshAll });
  };
  container.querySelector('#btnCustomizeCurPath')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   const lp = this.data?.learningPaths || {};
   const ap = lp.active_path;
   const activeTr = (lp.tracks || []).find((tr) => tr.id === lp.active_id);
   const mode = ap?.anchor?.is_coarse ? 'decompose' : 'auto';
   const sid = activeTr?.session_id || (!ap?.anchor?.id ? lp.recent_sessions?.[0]?.id || '' : '');
   openCustomize(ap?.anchor?.id || '', ap?.anchor?.full_name || ap?.anchor?.name || '', mode, sid);
  });
  container.querySelectorAll('[data-customize-session]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    openCustomize('', '', 'auto', btn.dataset.customizeSession || '');
   });
  });
  container.querySelectorAll('[data-decompose-anchor]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    openCustomize(btn.dataset.decomposeAnchor || '', btn.dataset.decomposeTopic || '', 'decompose');
   });
  });
  container.querySelectorAll('[data-open-media-lesson]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    const lid = btn.dataset.openMediaLesson;
    if (lid) this.app?.switchView?.('media', lid);
   });
  });
  container.querySelectorAll('[data-customize-anchor]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    openCustomize(btn.dataset.customizeAnchor || '', btn.dataset.customizeTopic || '');
   });
  });

  // 原版星盘交互与轨道微动引擎：SVG 原生坐标中心 rotate(deg 100 96) + 视差牵引 + 阻尼惯性拨动，尊重「减少动态效果」
  this._stopAstroRaf?.();
  this._stopAstroRaf = null;
  if (this._astroRaf) {
   cancelAnimationFrame(this._astroRaf);
   this._astroRaf = 0;
  }
  const heroCard = container.querySelector('.daily-hero');
  const astroStage = container.querySelector('#dailyAstrolabeStage');
  if (heroCard && astroStage) {
   const dialG = astroStage.querySelector('.kw-astro-layer-dial');
   const eclipG = astroStage.querySelector('.kw-astro-layer-ecliptic');
   const alidG = astroStage.querySelector('.kw-astro-layer-alidade');
   const orbG = astroStage.querySelector('.kw-astro-layer-orbits');
   const starG = astroStage.querySelector('.kw-astro-star');

   let aDial = 0;
   let aEclip = 0;
   let aAlid = 0;
   let boostVel = 0; // deg/s 拨动角速度惯性
   let targetPx = 0;
   let targetPy = 0;
   let curPx = 0;
   let curPy = 0;
   let lastTs = performance.now();

   const reduced = this._isReducedMotionPreferred();
   astroStage.dataset.astroAnimated = reduced ? '0' : '1';

   const onHeroMove = (e) => {
    const r = astroStage.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const nx = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / 140));
    const ny = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / 120));
    targetPx = nx * 4.8;
    targetPy = ny * 4.8;
   };
   const onHeroLeave = () => {
    targetPx = 0;
    targetPy = 0;
   };
   const onAstroClick = (e) => {
    if (e.target.closest('[data-path-concept]')) return;
    boostVel = Math.min(260, boostVel + 125);
   };
   heroCard.addEventListener('pointermove', onHeroMove, { passive: true });
   heroCard.addEventListener('pointerleave', onHeroLeave);
   astroStage.addEventListener('click', onAstroClick);

   let astroMo = null;
   const isAstroVisible = () => {
    if (!astroStage.isConnected || document.hidden || this._isReducedMotionPreferred()) return false;
    const chatViewActive = Boolean(document.getElementById('view-chat')?.classList.contains('active'));
    return chatViewActive && this.chat?.homeMode === 'daily';
   };
   const tickAstro = (now) => {
    this._astroRaf = 0;
    if (!astroStage.isConnected) return;
    if (!isAstroVisible()) return;
    const dt = Math.min(0.08, Math.max(0.001, (now - lastTs) * 0.001));
    lastTs = now;

    boostVel *= Math.pow(0.22, dt); // 平滑阻尼衰减
    if (Math.abs(boostVel) < 0.15) boostVel = 0;

    aDial = (aDial + (4.2 + boostVel * 0.35) * dt) % 360;
    aEclip = (aEclip - (6.8 + boostVel * 0.6) * dt) % 360;
    aAlid = (aAlid + (11.2 + boostVel) * dt) % 360;

    curPx += (targetPx - curPx) * Math.min(1, dt * 9);
    curPy += (targetPy - curPy) * Math.min(1, dt * 9);
    const starScale = 1 + 0.07 * Math.sin(now * 0.0016);

    dialG?.setAttribute('transform', `rotate(${aDial.toFixed(2)} 100 96)`);
    eclipG?.setAttribute('transform', `rotate(${aEclip.toFixed(2)} 100 96)`);
    alidG?.setAttribute('transform', `rotate(${aAlid.toFixed(2)} 100 96)`);
    orbG?.setAttribute('transform', `translate(${curPx.toFixed(2)} ${curPy.toFixed(2)})`);
    starG?.setAttribute('transform', `translate(100 96) scale(${starScale.toFixed(3)}) translate(-100 -96)`);
    astroStage.dataset.astroDeg = aDial.toFixed(2);
    this._astroRaf = requestAnimationFrame(tickAstro);
   };
   const wakeAstro = () => {
    if (!astroStage.isConnected) return;
    if (!this._astroRaf && isAstroVisible()) {
     lastTs = performance.now();
     this._astroRaf = requestAnimationFrame(tickAstro);
    }
   };
   if (!reduced) {
    document.addEventListener('visibilitychange', wakeAstro);
    if (typeof MutationObserver === 'function') {
     astroMo = new MutationObserver(wakeAstro);
     const chatView = document.getElementById('view-chat');
     const dailyLayer = document.getElementById('homeDailyLayer');
     if (chatView) astroMo.observe(chatView, { attributes: true, attributeFilter: ['class'] });
     if (dailyLayer) astroMo.observe(dailyLayer, { attributes: true, attributeFilter: ['class'] });
     astroMo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ui-motion', 'data-safe-mode'] });
    }
    wakeAstro();
   }

   this._stopAstroRaf = () => {
    if (this._astroRaf) {
     cancelAnimationFrame(this._astroRaf);
     this._astroRaf = 0;
    }
    astroMo?.disconnect?.();
    document.removeEventListener('visibilitychange', wakeAstro);
    heroCard.removeEventListener('pointermove', onHeroMove);
    heroCard.removeEventListener('pointerleave', onHeroLeave);
    astroStage.removeEventListener('click', onAstroClick);
   };
  }

  // 跨学科观察 · 原版双域谐振波与流光粒子动画 + 多组原地翻页
  this._mountInsightResonanceCard(container, refreshAll);

  const inlineLedgerHost = container.querySelector('#dailyCalLedgerMount');
  container.querySelectorAll('[data-mcal-mount="inline"]').forEach((mountEl) => {
   this._bindMonthCalendarMount(
    mountEl,
    () => this._calMonthOffset || 0,
    (v) => {
     this._calMonthOffset = v;
    },
    inlineLedgerHost
   );
  });

  // 今日计划底部「顺延与稍后查」抽屉 + 今日实学回跳 + 前置体检一键插队
  container.querySelector('#btnTogglePlanDrawer')?.addEventListener('click', () => {
   this._planDrawerOpen = !this._planDrawerOpen;
   this.renderInto(container);
  });
  container.querySelectorAll('[data-explore-sid]').forEach((btn) => {
   btn.onclick = async (e) => {
    const sid = btn.dataset.exploreSid;
    const topic = btn.dataset.exploreTopic || '';
    if (sid) await this.chat.selectSession(sid, getOriginFromEvent(e));
    else if (topic) this.chat.createNewSession('tutor', `继续学习：${topic}`, `学习 · ${topic}`, getOriginFromEvent(e), { topic });
   };
  });
  container.querySelectorAll('[data-plan-defer]').forEach((btn) => {
   btn.onclick = async (e) => {
    e.stopPropagation();
    const idx = Number(btn.dataset.planDefer);
    const blk = this.data?.plan?.blocks?.[idx];
    if (!blk) return;
    try {
     const res = await api.post('/api/learn/plan/adjust', { action: 'defer_block', index: idx, target: blk.title || '' });
     if (res?.plan) this.data.plan = res.plan;
     toast('已顺延到稍后学习抽屉', '✓');
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'daily_defer' } }));
     await refreshAll();
    } catch (err) {
     toast(err?.message || '顺延任务失败', '△');
    }
   };
  });
  const submitQuickParking = async () => {
   const inp = container.querySelector('#dailyQuickParkInp');
   const val = String(inp?.value || '').trim();
   if (!val) return;
   try {
    await api.post('/api/learn/parking', { name: val, note: '' });
    if (inp) inp.value = '';
    this._planDrawerOpen = true;
    toast(`已暂存“${val}”到稍后查`, '✓');
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'daily_parking' } }));
    await refreshAll();
   } catch (err) {
    toast(err?.message || '暂存失败', '△');
   }
  };
  container.querySelector('#btnDailyQuickParkAdd')?.addEventListener('click', submitQuickParking);
  container.querySelector('#dailyQuickParkInp')?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter' && !e.isComposing) {
    e.preventDefault();
    submitQuickParking();
   }
  });
  container.querySelectorAll('[data-drawer-promote]').forEach((btn) => {
   btn.onclick = async () => {
    const target = btn.dataset.drawerPromote;
    if (!target) return;
    try {
     const res = await api.post('/api/learn/plan/adjust', { action: 'promote_drawer', target });
     if (res?.plan) this.data.plan = res.plan;
     toast(res?.summary || '已提上今日计划首位', '✓');
     await refreshAll();
    } catch (err) {
     toast(err.message || '提上今日计划失败', '△');
    }
   };
  });
  container.querySelectorAll('[data-drawer-dismiss]').forEach((btn) => {
   btn.onclick = async () => {
    const target = btn.dataset.drawerDismiss;
    if (!target) return;
    try {
     await api.post('/api/learn/plan/adjust', { action: 'dismiss_rollover', target });
     await refreshAll();
    } catch (err) {
     toast(err.message || '清除失败', '△');
    }
   };
  });
  container.querySelectorAll('[data-drawer-park-done]').forEach((btn) => {
   btn.onclick = async () => {
    const pid = btn.dataset.drawerParkDone;
    if (!pid) return;
    try {
     await api.put(`/api/learn/parking/${encodeURIComponent(pid)}/done`, {});
     await refreshAll();
    } catch (err) {
     toast(err.message || '操作失败', '△');
    }
   };
  });
  container.querySelectorAll('[data-insert-prereq]').forEach((btn) => {
   btn.onclick = async (e) => {
    e.stopPropagation();
    const concept = btn.dataset.insertPrereq;
    const anchorName = btn.dataset.insertAnchor || '';
    if (!concept) return;
    try {
     const res = await api.post('/api/learn/plan/insert-prereq', { concept, anchor_name: anchorName });
     if (res?.plan) this.data.plan = res.plan;
     toast('已将该前置概念插入今日计划首位', '✓');
     this.renderInto(container);
    } catch (err) {
     toast(err.message || '插入今日计划失败', '△');
    }
   };
  });
  container.querySelector('#dailyWeeklyReportCard')?.addEventListener('click', (e) => {
   if (e.target.closest('button')) return;
   this.openCardDetailModal('report', container, refreshAll, e.currentTarget);
  });
  container.querySelectorAll('[data-card-fold]').forEach((btn) => {
   btn.onclick = (e) => {
    e.stopPropagation();
    const key = btn.dataset.cardFold;
    if (!key) return;
    if (!this._foldedCards) this._foldedCards = new Set();
    const collapsed = !this._foldedCards.has(key);
    if (collapsed) this._foldedCards.add(key);
    else this._foldedCards.delete(key);
    btn.classList.toggle('is-collapsed', collapsed);
    btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
    const lbl = btn.querySelector('span');
    if (lbl) lbl.textContent = collapsed ? '展开' : '折叠';
    const body = container.querySelector(`[data-card-fold-body="${key}"]`);
    body?.classList.toggle('is-collapsed', collapsed);
   };
  });
  container.querySelectorAll('[data-plan-toggle-row]').forEach((btn) => {
   btn.onclick = (e) => {
    e.stopPropagation();
    const idx = Number(btn.dataset.planToggleRow);
    const next = this._expandedPlanIdx === idx ? null : idx;
    this._expandedPlanIdx = next;
    container.querySelectorAll('.kw-queue-row').forEach((row) => {
     const rIdx = Number(row.dataset.planRowIdx);
     const open = rIdx === next;
     row.classList.toggle('is-expanded', open);
     const grid = row.querySelector('.kw-fold-grid');
     grid?.classList.toggle('is-collapsed', !open);
     row.querySelector('.kw-queue-row-trigger')?.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
   };
  });
  container.querySelector('#btnDailyGoLearnFlash')?.addEventListener('click', (e) => {
   this.app.learn.tab = 'overview';
   this.app.switchView('learn', null, getOriginFromEvent(e));
  });
  container.querySelectorAll('[data-expand-card]').forEach((el) => {
   el.addEventListener('click', (e) => {
    e.stopPropagation();
    this.openCardDetailModal(el.dataset.expandCard, container, refreshAll, el.closest('.card'));
   });
  });

  container.querySelectorAll('[data-daily-plan-idx]').forEach((cb) => {
   cb.onchange = async () => {
    const idx = Number(cb.dataset.dailyPlanIdx);
    const checked = cb.checked;
    const blocks = this.data?.plan?.blocks || [];
    if (blocks[idx]) blocks[idx].done = checked;
    const doneCnt = blocks.filter((b) => b.done).length;
    const totalCnt = blocks.length;
    const ratio = totalCnt ? doneCnt / totalCnt : 0;
    if (this.data?.plan) {
     this.data.plan.progress = { done: doneCnt, total: totalCnt, ratio };
    }
    // 原地更新行状态、Status Mark、首页进度细环与手机功能球进度环，让 Spring Check 200ms 动画完整播完
    const row = cb.closest('.daily-plan-row');
    row?.classList.toggle('done', checked);
    const smHost = row?.querySelector('[data-plan-sm]');
    if (smHost) smHost.innerHTML = renderStatusMark(checked ? 'done' : 'pending', checked ? '已完成' : '待开始');
    const arc = container.querySelector('#dailyGoalRingArc');
    const pctEl = container.querySelector('#dailyGoalRingPct');
    const paceEl = container.querySelector('#dailyGoalPace');
    const ringLen = 175.9;
    if (arc) arc.setAttribute('stroke-dashoffset', (ringLen * (1 - Math.min(1, Math.max(0, ratio)))).toFixed(1));
    if (pctEl) pctEl.textContent = `${Math.round(ratio * 100)}%`;
    if (paceEl && totalCnt) {
     const pLbl = ratio >= 0.7 ? { text: '今日进度领先', color: 'var(--ok)' } : ratio > 0 ? { text: '进行中', color: 'var(--ok)' } : { text: '今日待启动', color: 'var(--ink-3)' };
     paceEl.innerHTML = `${doneCnt}/${totalCnt} · <span style="color:${pLbl.color}">${pLbl.text}</span>`;
    }
    try {
     window.__kwPlanProgress = this.data?.plan?.progress || null;
     window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail: this.data?.plan?.progress || null }));
    } catch {}
    try {
     const updated = await api.post('/api/learn/plan/complete', { index: idx, done: checked });
     if (updated && Array.isArray(updated.blocks)) this.data.plan = updated;
     if (!isDesktopConnected()) {
      await recordLocalPlanCompletionForSync(idx, checked).catch(() => {});
     }
    } catch {
     const localPlan = await recordLocalPlanCompletionForSync(idx, checked).catch(() => null);
     if (localPlan && Array.isArray(localPlan.blocks)) this.data.plan = localPlan;
    }
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'daily_plan' } }));
   };
  });

  container.querySelectorAll('[data-plan-go]').forEach((btn) => {
   btn.onclick = async (e) => {
    const kind = btn.dataset.kind;
    const title = btn.dataset.title || '';
    const origin = getOriginFromEvent(e);
    if (kind === 'prereq') {
     const concept = title.replace(/^前置补漏[：:\s]*/, '').trim() || '前置概念';
     this.chat.createNewSession('tutor', `帮我用 5–10 分钟快速补齐前置基础“${concept}”，讲清核心定义和最易错条件，再出一道小题确认我过关。`, `补短板 · ${concept}`, origin, { topic: concept, reuseExisting: true });
    } else if (kind === 'new') {
     const isCons = /^复述与巩固[：:\s]/.test(title);
     const concept = title.replace(/^(?:学习新概念：|复述与巩固：|起步导学：)/, '').trim() || '当前概念';
     if (isCons) {
      this.chat.createNewSession('feynman', `我想用费曼复述巩固“${concept}”，先由我用自己的话讲一遍，你再帮我找漏洞并出 1–2 道自测小题。`, `巩固 · ${concept}`, origin, { topic: concept, reuseExisting: true });
     } else {
      this.chat.createNewSession('tutor', `讲讲${concept}，从我已经掌握的前置概念出发。`, `学习 · ${concept}`, origin, { topic: concept, reuseExisting: true });
     }
    } else if (kind === 'review') {
     if (this.data?.cards?.length && !this._insightsOpen) {
      this._insightsOpen = true;
      this.renderInto(container);
     }
     const flashEl = container.querySelector('#dailyFlashCard');
     if (this.data?.cards?.length && flashEl) {
      flashEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      flashEl.animate([{ borderColor: 'var(--accent)' }, { borderColor: 'var(--line)' }], { duration: 900 });
     } else {
      this.app.learn.tab = 'overview';
      this.app.switchView('learn', null, origin);
     }
    } else if (kind === 'wrong') {
     this.app.learn.tab = 'wrong';
     this.app.switchView('learn', null, origin);
    } else {
     this.app.learn.tab = 'practice';
     await this.app.switchView('learn', null, origin);
     if (this.app.learn.data?.sets?.[0]) {
      this.app.learn.loadSetQuestions(this.app.learn.data.sets[0].id);
     }
    }
   };
  });

  const flashInner = container.querySelector('#dailyFlashInner');
  container.querySelector('#dailyFlashStage')?.addEventListener('click', () => {
   flashInner?.classList.toggle('flipped');
   flashInner?.classList.remove('flipping');
   void flashInner?.offsetWidth;
   flashInner?.classList.add('flipping');
  });

  const rateBtns = Array.from(container.querySelectorAll('[data-daily-rate]'));
  rateBtns.forEach((btn) => {
   btn.onclick = async () => {
    const card = this.data?.cards?.[this.cardIdx];
    if (!card) return;
    const rating = Number(btn.dataset.dailyRate);
    rateBtns.forEach((b) => { b.disabled = true; });
    try {
     let r;
     try {
      r = await api.post(`/api/learn/cards/${encodeURIComponent(card.id)}/review`, { rating });
      if (!isDesktopConnected()) {
       recordLocalCardReviewForSync(card.id, rating).catch(() => {});
      }
     } catch (revErr) {
      if (!isDesktopConnected() || revErr?.isOffline) r = await recordLocalCardReviewForSync(card.id, rating);
      else throw revErr;
     }
     if (rating === 1 && Array.isArray(this.data?.cards)) {
      // 选「没想起来 (1)」时把该卡排回本轮队尾稍后重现，强化短期巩固
      this.data.cards.push({ ...card, _requeued: true });
      toast('已排入本轮尾部稍后重现这张卡片', '↻');
     } else {
      const dueStr = String(r?.due || '').slice(0, 10);
      toast(
       dueStr
        ? `复习进度已更新 · 下次复习 ${dueStr}`
        : '复习进度已暂存本机，下次同步自动更新到电脑',
       '✓'
      );
     }
     if (r?.plan && Array.isArray(r.plan.blocks)) {
      this.data.plan = r.plan;
     } else if (this.data?.plan) {
      const nextRev = Number(r?.today_reviews ?? (Number(this.data.plan.today_reviews || 0) + 1));
      this.data.plan.today_reviews = nextRev;
      if (this.data.plan.progress) {
       this.data.plan.progress.today_reviews = nextRev;
       if (this.data.plan.progress.status === 'pending') this.data.plan.progress.status = 'in_progress';
      }
     }
     if (this.data?.report) {
      this.data.report.reviews = Number(this.data.report.reviews || 0) + 1;
      const nowD = new Date();
      const localFallback = `${nowD.getFullYear()}-${String(nowD.getMonth() + 1).padStart(2, '0')}-${String(nowD.getDate()).padStart(2, '0')}`;
      const todayKey = this.data?.plan?.date || this.data?.report?.until || localFallback;
      const rowToday = (this.data.report.daily || []).find((row) => row?.date === todayKey);
      if (rowToday) rowToday.reviews = Number(rowToday.reviews || 0) + 1;
     }
     try {
      window.__kwPlanProgress = this.data?.plan?.progress || null;
      window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail: this.data?.plan?.progress || null }));
      window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'daily_card' } }));
     } catch {}
     this.cardIdx++;
     this.renderInto(container);
    } catch (e) {
     rateBtns.forEach((b) => { b.disabled = false; });
     toast(e.message || '提交评分失败', '✕');
    }
   };
  });

  container.querySelector('#btnDailyToWrong')?.addEventListener('click', (e) => {
   this.app.learn.tab = 'wrong';
   this.app.switchView('learn', null, getOriginFromEvent(e));
  });
  container.querySelectorAll('[data-wrong-tutor]').forEach((btn) => {
   btn.onclick = async (e) => {
    const stem = btn.dataset.stem || '这道错题';
    this.chat.createNewSession('tutor', `请带我一步步分析并攻克这道错题：${stem}`, '错题带练', getOriginFromEvent(e));
   };
  });
  container.querySelectorAll('[data-card-tutor]').forEach((btn) => {
   btn.onclick = (e) => {
    const front = (btn.dataset.cardFront || '').trim();
    const back = (btn.dataset.cardBack || '').trim();
    const brief = front.replace(/\s+/g, ' ').slice(0, 18) || '到期记忆卡';
    const prompt = `这张记忆卡我还没完全吃透，请用追问和直观反例带我理顺：\n- 问题：${front}\n${back ? `- 参考要点：${back.slice(0, 260)}` : ''}`;
    this.chat.createNewSession('tutor', prompt, `闪卡带练 · ${brief}`, getOriginFromEvent(e));
   };
  });

  container.querySelector('#btnDailyToGraph')?.addEventListener('click', (e) => {
   this.app.switchView('graph', null, getOriginFromEvent(e));
  });
  container.querySelectorAll('[data-path-concept], [data-gap-tutor]').forEach((el) => {
   const trigger = (e) => {
    const isGap = Boolean(el.dataset.gapTutor);
    const cname = el.dataset.pathConcept || el.dataset.gapTutor;
    if (!cname) return;
    const prefix = isGap ? '补短板' : '学习';
    const prompt = isGap ? `讲讲${cname}，帮我补齐前置短板。` : `讲讲${cname}，从我已经掌握的前置概念出发，带我循序渐进理解。`;
    this.chat.createNewSession('tutor', prompt, `${prefix} · ${cname}`, getOriginFromEvent(e), { topic: cname, reuseExisting: true });
   };
   el.onclick = trigger;
   el.onkeydown = (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
     e.preventDefault();
     trigger(e);
    }
   };
  });
 }

 async _triggerAiGenFlashCards(refreshAll, { onBeforeClose = null } = {}) {
  const res = await api.post('/api/learn/ai-arrange', { kind: 'review' });
  onBeforeClose?.();
  await refreshAll();
  const stagedCnt = Number(res?.drafts_created ?? 0);
  if (res?.staged || stagedCnt > 0) {
   toast(`已生成 ${stagedCnt} 张复习卡草稿，已暂存至草稿箱待审阅`, '✓', 4200);
  } else {
   toast(`AI 已为你生成 ${Number(res?.created_cards || 0)} 张复习记忆卡`, '✓');
  }
  return res;
 }

 openCardDetailModal(kind, container, refreshAll, originEl = null) {
  const d = this.data || {};
  const { plan = {}, cards = [], wrong = [], recs = [], goals = [], report = {}, concepts = [], pathConcepts = [] } = d;
  const tutorTitle = this.app.tutorName || 'AI 导师';
  const openModalFlip = (opts) => openModal({ ...opts, originEl });

  if (kind === 'report') {
   const modalDaily = this._normalizeReportDaily(report);
   const modalReportMinutes = (() => {
    const sumDaily = modalDaily.reduce((acc, r) => acc + Number(r.minutes || 0), 0);
    if (sumDaily > 0) return sumDaily;
    const m = Number(report.minutes || 0);
    if (m > 0) return m;
    const att = Number(report.attempts || 0);
    const rev = Number(report.reviews || 0);
    return att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
   })();
   const dailyRows = modalDaily
    .map(
     (row) => `<div class="report-day-tr">
      <span class="mono">${esc((row.date || '').slice(5) || row.date || '')}</span>
      <span><b>${row.minutes}</b> 分钟</span>
      <span><b>${row.attempts}</b> 题</span>
      <span><b>${row.reviews}</b> 次复习</span>
     </div>`
    )
    .join('');

   const renderReportAiItems = (items, fallbackText = '') => {
    if (Array.isArray(items) && items.length) {
     return `<div class="report-step-list">
      ${items
       .map(
        (it, idx) => `<div class="report-step-card">
         <span class="report-step-num">0${idx + 1}</span>
         <div style="min-width:0">
          <b>${esc(stripThinkingText(it.title || `建议 ${idx + 1}`))}</b>
          <div class="muted" style="font-size:13px;margin-top:2px;line-height:1.65">${esc(stripThinkingText(it.content || ''))}</div>
         </div>
        </div>`
       )
       .join('')}
     </div>`;
    }
    const cleaned = stripThinkingText(fallbackText);
    if (!cleaned) {
     return `<div class="tiny" style="line-height:1.7">点击右上角 生成有序点评 ，系统将结合你的做题准确率、错题与多任务目标生成分步下周建议。</div>`;
    }
    const lines = cleaned.split(/\n+/).map((x) => x.trim()).filter(Boolean);
    return `<div class="report-step-list">
     ${lines
      .map(
       (ln, idx) => `<div class="report-step-card">
        <span class="report-step-num">0${idx + 1}</span>
        <div style="min-width:0;font-size:13px;line-height:1.65">${esc(ln.replace(/^\d+[\.、．]\s*/, ''))}</div>
       </div>`
      )
      .join('')}
    </div>`;
   };

   const focusConcepts = (concepts || [])
    .filter((c) => c && c.kind !== 'idea' && c.status !== 'mastered' && c.name)
    .slice(0, 2)
    .map((c) => c.name);
   const focusSuffix = focusConcepts.length ? `（优先巩固：${focusConcepts.join('、')}）` : '';
   const activeDaysCnt = modalDaily.filter((r) => r.minutes > 0).length;
   const sanitizedSuggestions = (report.suggestions || [])
    .map((s) => stripThinkingText(s))
    .filter(Boolean)
    .map((s) => {
     if (/正确率很高.*适当提高题目难度/.test(s)) {
      const att = Number(report.attempts || 0);
      const rev = Number(report.reviews || 0);
      const accTxt = report.accuracy !== null && report.accuracy !== undefined ? `${Math.round(report.accuracy * 100)}%` : '—';
      return att < 5
       ? `近 7 天完成 ${att} 道练习（正确率 ${accTxt}、活跃 ${activeDaysCnt} 天），样本偏少，建议围绕同一知识点再做 3~5 道变式题验证掌握程度${focusSuffix}。`
       : `近 7 天完成 ${att} 道练习（正确率 ${accTxt}）、复习 ${rev} 次（累计 ${modalReportMinutes} 分钟，活跃 ${activeDaysCnt} 天），当前题型稳健；建议做综合应用题或费曼复述检验${focusSuffix}。`;
     }
     return s;
    });
   const defaultItems = sanitizedSuggestions.length
    ? sanitizedSuggestions.slice(0, 3).map((s, idx) => ({
      title: idx === 0 ? '本周学情观察' : idx === 1 ? '下周节奏建议' : '重点巩固动作',
      content: s,
     }))
    : [];

   openModalFlip({
    title: `学习档案与周报（${report.since || '近 7 天'} ~ ${report.until || '今日'}）`,
    width: 780,
    bodyHTML: `
     <div class="kw-archive-modal-body" data-arch-tab="stats">
      <div class="seg kw-archive-mob-tabs" role="tablist" aria-label="切换学习档案页签">
       <button type="button" class="on" data-arch-switch="stats">本周统计</button>
       <button type="button" data-arch-switch="calendar">月历打卡</button>
      </div>

      <div class="kw-editorial-metrics">
       <div class="kw-ed-metric">
        <div class="tiny kw-ed-metric-lbl">累计学习时长</div>
        <div class="kw-ed-metric-val"><span class="kw-num">${modalReportMinutes}</span><span class="kw-ed-unit">分钟</span></div>
       </div>
       <div class="kw-ed-metric">
        <div class="tiny kw-ed-metric-lbl">练习与正确率</div>
        <div class="kw-ed-metric-val"><span class="kw-num">${report.attempts || 0}</span><span class="kw-ed-unit">题</span>${report.accuracy !== null && report.accuracy !== undefined ? `<span class="kw-ed-acc kw-num">${Math.round(report.accuracy * 100)}%</span>` : ''}</div>
       </div>
       <div class="kw-ed-metric">
        <div class="tiny kw-ed-metric-lbl">记忆卡复习</div>
        <div class="kw-ed-metric-val"><span class="kw-num">${report.reviews || 0}</span><span class="kw-ed-unit">次</span></div>
       </div>
       <div class="kw-ed-metric">
        <div class="tiny kw-ed-metric-lbl">错题攻克</div>
        <div class="kw-ed-metric-val"><span class="kw-num">${report.wrong?.active || 0}</span><span class="kw-ed-unit">待清</span><span class="kw-ed-sep">/</span><span class="kw-num">${report.wrong?.graduated || 0}</span><span class="kw-ed-unit">已掌</span></div>
       </div>
      </div>

      <div class="card kw-archive-cal-card" style="padding:14px 16px">
       <b style="display:block;margin-bottom:10px;font-size:13.5px">学习月历与近 7 天投入分布</b>
       <div class="report-cal-trend-grid">
        <div class="kw-archive-pane-cal">
         <div class="kw-mcal-mount is-modal-cal" data-mcal-mount="modal">
          ${this._renderMonthCalendar(this._calMonthOffset || 0, this._logicalTodayDate || new Date(), d.calMonth || null, this._calSelectedDate)}
         </div>
         <div id="modalCalLedgerMount" class="kw-cal-ledger-host">
          ${this._calSelectedDate && this._calDayCache[this._calSelectedDate] ? this._renderDayLedgerHTML(this._calDayCache[this._calSelectedDate]) : ''}
         </div>
        </div>
        <div class="report-bars-and-rows kw-archive-pane-stats">
         <div class="tiny" style="margin-bottom:4px;font-weight:500;color:var(--ink-2)">近 7 天每日学习量（分钟）</div>
         <div class="report-bars-wrap">${this._renderWeeklyBars(modalDaily) || '<div class="tiny">暂无每日记录</div>'}</div>
         <div class="report-day-table" style="margin-top:8px">${dailyRows || '<div class="tiny" style="padding:8px 10px">暂无每日记录</div>'}</div>
        </div>
       </div>
      </div>

      <div class="card kw-archive-pane-stats" style="padding:14px 16px">
       <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:8px">
        <b>${esc(tutorTitle)} · 本周学习点评与下周建议</b>
        <button type="button" class="btn sm" id="btnModalAiReport">生成有序点评</button>
       </div>
       <div id="modalAiReportBox">
        ${renderReportAiItems(defaultItems)}
       </div>
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn primary" id="btnReportAskTutor">带着周报找 ${esc(tutorTitle)} 规划下周 →</button>
     <button type="button" class="btn ghost" id="btnCloseReportModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     const archBody = mRoot.querySelector('.kw-archive-modal-body');
     mRoot.querySelectorAll('[data-arch-switch]').forEach((tb) => {
      tb.onclick = () => {
       const mode = tb.dataset.archSwitch || 'stats';
       if (archBody) archBody.dataset.archTab = mode;
       mRoot.querySelectorAll('[data-arch-switch]').forEach((b) => b.classList.toggle('on', b === tb));
      };
     });
      let modalCalOff = this._calMonthOffset || 0;
      this._bindMonthCalendarMount(
       mRoot.querySelector('[data-mcal-mount="modal"]'),
       () => modalCalOff,
       (v) => {
        modalCalOff = v;
        this._calMonthOffset = v;
        container?.querySelectorAll('[data-mcal-mount="inline"]').forEach((el) => {
         el.innerHTML = this._renderMonthCalendar(v, this._logicalTodayDate || new Date(), null, this._calSelectedDate);
        });
       },
       mRoot.querySelector('#modalCalLedgerMount')
      );
     mRoot.querySelector('#btnCloseReportModal').onclick = close;
     mRoot.querySelector('#btnModalAiReport').onclick = async (ev) => {
      const b = ev.currentTarget;
      const box = mRoot.querySelector('#modalAiReportBox');
      b.disabled = true;
      b.textContent = '生成中…';
      try {
       const res = await api.post('/api/learn/ai-arrange', { kind: 'report' });
       if (box) {
        box.innerHTML = renderReportAiItems(res.ai_items, res.ai_summary || '');
       }
      } catch (err) {
       toast(err.message || '生成失败', '✕');
      } finally {
       b.disabled = false;
       b.textContent = '重新生成点评';
      }
     };
     mRoot.querySelector('#btnReportAskTutor').onclick = () => {
      close();
      this.chat.createNewSession(
       'chat',
       `我本周累计学习了 ${report.minutes || 0} 分钟、做题 ${report.attempts || 0} 道、复习记忆卡 ${report.reviews || 0} 次，目前有 ${report.wrong?.active || 0} 道待清错题。请帮我制定一份轻松可执行的下周多任务学习安排。`,
       '下周学习规划'
      );
     };
    },
   });
   return;
  }

  if (kind === 'plan') {
   const activeModalGoals = (goals || []).filter((g) => g && g.active !== false);
   const modalPlanMins = (plan.blocks || []).length
    ? Number(plan.progress?.minutes_total || plan.total_minutes || 0)
    : Number(plan.total_minutes || 0);
   openModalFlip({
    title: `今日完整任务计划（共 ${modalPlanMins} 分钟）`,
    width: 700,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <div class="tiny">当前活跃任务目标：${activeModalGoals.length ? activeModalGoals.map((g) => esc(g.title)).join('、') : '自由学习模式'}</div>
       <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button type="button" class="btn sm ${plan.pinned ? 'on' : ''}" id="btnModalPinMainline">${plan.pinned ? ICONS.pinFilled : ICONS.pin}<span>${plan.pinned ? '已锁主线' : '锁主线'}</span></button>
        <button type="button" class="btn sm" id="btnModalManageGoals">管理多任务目标</button>
        <button type="button" class="btn sm primary" id="btnModalAiPlan">AI 重新智能编排</button>
       </div>
      </div>
      <div style="display:grid;gap:8px" id="modalPlanBlocks">
       ${
        (plan.blocks || []).length
         ? (plan.blocks || [])
           .map(
            (b, idx) => `<div class="card" style="padding:12px 14px;display:flex;justify-content:space-between;align-items:center;gap:12px">
             <div>
              <div style="font-weight:600;font-size:14.5px;${b.done ? 'text-decoration:line-through;color:var(--ink-3)' : ''}">${b.kind === 'prereq' ? '<span class="kw-meta-tag is-err" style="margin-right:5px">前置补漏</span>' : ''}${renderInlineMath(
               b.kind === 'prereq'
                ? String(b.title || '').replace(/^(?:前置补漏[：:\s]*)+/, '').trim() || b.title
                : String(b.title || '').replace(/^(?:前置补漏[：:\s]*){2,}/, '前置补漏：')
              )}</div>
              <div class="tiny" style="margin-top:4px;line-height:1.55">${renderInlineMath(b.detail || '')}</div>
             </div>
             <div style="display:flex;align-items:center;gap:8px;flex:none">
              <span class="chip">${b.minutes} 分钟</span>
              <button type="button" class="btn sm" data-modal-plan-start="${idx}">立即开始 →</button>
             </div>
            </div>`
           )
           .join('')
         : `<div class="card" style="padding:24px;text-align:center">暂无任务块，点击右上角 AI 重新智能编排 即可生成。</div>`
       }
      </div>
     </div>
    `,
    footHTML: `<button type="button" class="btn ghost" id="btnClosePlanModal">关闭</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnClosePlanModal').onclick = close;
     mRoot.querySelector('#btnModalPinMainline')?.addEventListener('click', async () => {
      try {
       const nextPin = !plan.pinned;
       const res = await api.post('/api/learn/plan/pin', { pinned: nextPin });
       if (res && this.data?.plan) this.data.plan.pinned = Boolean(res.pinned ?? nextPin);
       close();
       await refreshAll();
       toast(nextPin ? '已锁定今日主线' : '已解锁今日主线', '✓');
      } catch (err) {
       toast(err?.message || '切换锁定失败', '△');
      }
     });
     mRoot.querySelector('#btnModalManageGoals').onclick = () => {
      close();
      openGoalPlannerModal(this.app, refreshAll);
     };
     mRoot.querySelector('#btnModalAiPlan').onclick = async () => {
      await api.post('/api/learn/ai-arrange', { kind: 'plan' });
      close();
      await refreshAll();
      toast('AI 已重新编排今日任务', '✓');
     };
     mRoot.querySelectorAll('[data-modal-plan-start]').forEach((b) => {
      b.onclick = () => {
       const idx = Number(b.dataset.modalPlanStart);
       close();
       container.querySelector(`[data-plan-go="${idx}"]`)?.click();
      };
     });
    },
   });
   return;
  }

  if (kind === 'flash') {
   const uniqueCards = [];
   const seenCardIds = new Set();
   for (const c of cards || []) {
    if (!c) continue;
    const cid = c.id || '';
    if (cid && seenCardIds.has(cid)) continue;
    if (cid) seenCardIds.add(cid);
    uniqueCards.push(c);
   }
   openModalFlip({
    title: `到期复习记忆卡详情（共 ${uniqueCards.length} 张）`,
    width: 720,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <span class="tiny">点击任意卡片即可查看背面完整解答，也可让 AI 自动补充新记忆卡或直接抽背</span>
       <div style="display:flex;gap:6px">
        <button type="button" class="btn sm" id="btnModalAiQuiz">让 ${esc(tutorTitle)} 对话抽背</button>
        <button type="button" class="btn sm primary" id="btnModalGenCards">AI 生成新记忆卡</button>
       </div>
      </div>
      <div style="display:grid;gap:10px;max-height:58vh;overflow-y:auto">
       ${
        uniqueCards.length
         ? uniqueCards
           .map(
            (c, i) => `<details class="card" style="padding:12px 14px" ${i === 0 ? 'open' : ''}>
             <summary style="cursor:pointer;font-weight:600;font-size:14px">${i + 1}. ${renderInlineMath(truncateMathSafe(c.front || '', 84))}</summary>
             <div class="prose" style="margin-top:10px;padding-top:10px;border-top:1px solid var(--line);font-size:13.5px">${renderMarkdown(c.back || '')}</div>
            </details>`
           )
           .join('')
         : `<div class="card" style="padding:28px;text-align:center">当前暂无到期卡片，点击右上角 AI 生成新记忆卡 即可围绕当前所学快速制卡。</div>`
       }
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnModalOpenDrafts">去草稿箱审阅 →</button>
     <button type="button" class="btn primary" id="btnCloseFlashModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnCloseFlashModal').onclick = close;
     mRoot.querySelector('#btnModalOpenDrafts').onclick = () => {
      close();
      this.app.learn.tab = 'drafts';
      this.app.switchView('learn', 'drafts');
     };
     mRoot.querySelector('#btnModalGenCards').onclick = async (ev) => {
      const btn = ev.currentTarget;
      btn.disabled = true;
      btn.textContent = '正在生成草稿…';
      try {
       await this._triggerAiGenFlashCards(refreshAll, { onBeforeClose: close });
      } catch (e) {
       btn.disabled = false;
       btn.textContent = 'AI 生成新记忆卡';
       toast(e.message || '生成记忆卡失败', '✕');
      }
     };
     mRoot.querySelector('#btnModalAiQuiz').onclick = () => {
      close();
      this.chat.createNewSession('quiz', '请结合我最近学的知识点，逐题抽背考考我。', 'AI 记忆抽背');
     };
    },
   });
   return;
  }

  if (kind === 'wrong') {
   openModal({
    title: `错题巩固清单（共 ${wrong.length} 道待攻克）`,
    width: 740,
    bodyHTML: `
     <div style="display:grid;gap:10px;max-height:62vh;overflow-y:auto">
      ${
       wrong.length
        ? wrong
          .map(
           (w) => `<div class="card" style="padding:14px">
            <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
             <div>
              <span class="chip err">${esc(w.cause || '待归因')}</span>
              <span class="tiny mono" style="margin-left:6px">错 ${w.count || 1} 次 · 连对 ${w.streak || 0}/3 毕业</span>
             </div>
             <button type="button" class="btn sm primary" data-modal-wtutor="${esc(w.question?.stem || w.stem || '')}">让 ${esc(tutorTitle)} 分步带练 →</button>
            </div>
            <div class="prose" style="font-size:14px">${renderMarkdown(w.question?.stem || w.stem || '')}</div>
           </div>`
          )
          .join('')
        : `<div class="card" style="padding:28px;text-align:center">太棒了，当前没有待攻克的错题。可前往 题库与练习 挑战多学科精选题目。</div>`
      }
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnModalGoLearnWrong">前往题库错题集页面 →</button>
     <button type="button" class="btn primary" id="btnCloseWrongModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnCloseWrongModal').onclick = close;
     mRoot.querySelector('#btnModalGoLearnWrong').onclick = () => {
      close();
      this.app.learn.tab = 'wrong';
      this.app.switchView('learn');
     };
     mRoot.querySelectorAll('[data-modal-wtutor]').forEach((b) => {
      b.onclick = () => {
       close();
       this.chat.createNewSession('tutor', `请带我一步步拆解并彻底弄懂这道错题：${b.dataset.modalWtutor}`, '错题分步带练');
      };
     });
    },
   });
   return;
  }

  if (kind === 'path') {
   const gaps = (recs || []).filter((r) => r.kind === 'gap');
   const activePathDetail = d.learningPaths?.active_path || null;
   const nodes = activePathDetail?.nodes?.length ? activePathDetail.nodes : pathConcepts?.length ? pathConcepts : [];
   openModalFlip({
    title: '学习路径详情与掌握度调节',
    width: 820,
    bodyHTML: `
     <div style="display:grid;gap:14px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <span class="tiny">共 ${nodes.length} 步 · 拖动滑块可直接校准掌握度</span>
       <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button type="button" class="btn sm" id="btnModalCustomizePath">定制路径</button>
        ${
         activePathDetail?.anchor?.id
          ? `<button type="button" class="btn sm ghost" id="btnModalDismissPath">移除路径</button>`
          : ''
        }
        <button type="button" class="btn sm primary" id="btnModalAiPath">AI 诊断补齐前置</button>
       </div>
      </div>
      <div class="card" style="padding:16px">${this._renderPathSVG(pathConcepts, gaps, concepts, plan, d.prereqDiag, activePathDetail)}</div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(230px, 1fr));gap:10px;max-height:42vh;overflow-y:auto">
       ${
        nodes.length
         ? nodes
           .map((c, idx) => {
            const pct = Math.max(0, Math.min(100, Math.round(Number(c.mastery || 0) * 100)));
            const cid = c.id || '';
            return `<div class="card kw-path-node-card" style="padding:12px 14px;display:flex;flex-direction:column;justify-content:space-between;gap:10px">
             <div>
              <div class="row-between" style="gap:8px">
               <b style="font-size:13.5px"><span class="mono tiny kw-num" style="margin-right:5px;color:var(--ink-3)">${String(idx + 1).padStart(2, '0')}</span>${renderInlineMath(c.full_name || c.name)}</b>
               <span class="mono tiny kw-num kw-node-pct-lbl" data-node-pct-for="${esc(cid || idx)}">${pct}%</span>
              </div>
              <div class="kw-node-slider-row">
               <input type="range" class="kw-node-mastery-slider" min="0" max="100" step="1" value="${pct}" data-node-mastery-cid="${esc(cid)}" data-node-mastery-key="${esc(cid || idx)}" aria-label="${esc(c.full_name || c.name)} 掌握度">
              </div>
             </div>
             <div style="display:flex;justify-content:flex-end">
              <button type="button" class="btn sm ghost" data-modal-node-tutor="${esc(c.full_name || c.name)}">请 ${esc(tutorTitle)} 讲解 →</button>
             </div>
            </div>`;
           })
           .join('')
         : `<div class="tiny">暂无路径节点，点击上方“定制路径”即可自由生成专属路径。</div>`
       }
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnModalOpenFullGraph">打开知识网 →</button>
     <button type="button" class="btn ghost" id="btnClosePathModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     const saveTimers = new Map();
     mRoot.querySelectorAll('[data-node-mastery-key]').forEach((inp) => {
      const key = inp.dataset.nodeMasteryKey;
      const cid = inp.dataset.nodeMasteryCid;
      const lbl = mRoot.querySelector(`[data-node-pct-for="${CSS.escape(key)}"]`);
      inp.addEventListener('input', () => {
       const pct = Math.max(0, Math.min(100, Math.round(Number(inp.value) || 0)));
       if (lbl) lbl.textContent = `${pct}%`;
       const hit = nodes.find((n) => String(n.id || '') === cid);
       if (hit) hit.mastery = pct / 100;
      });
      inp.addEventListener('change', () => {
       if (!cid) return;
       const pct = Math.max(0, Math.min(100, Math.round(Number(inp.value) || 0)));
       clearTimeout(saveTimers.get(cid));
       saveTimers.set(
        cid,
        setTimeout(async () => {
         try {
          await api.put(`/api/graph/concepts/${encodeURIComponent(cid)}/mastery`, {
           mastery: pct / 100,
           source: 'ui_manual',
          });
          toast(`已更新掌握度至 ${pct}%`, '✓', 1800);
          window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
         } catch (err) {
          toast(err?.message || '更新掌握度失败', '△');
         }
        }, 160)
       );
      });
     });
     mRoot.querySelector('#btnClosePathModal').onclick = close;
     mRoot.querySelector('#btnModalDismissPath')?.addEventListener('click', () => {
      const lp = this.data?.learningPaths || {};
      const cid = lp.active_id || activePathDetail?.anchor?.id || '';
      if (!cid) return;
      const activeTr = (lp.tracks || []).find((tr) => tr.id === cid);
      const label = activeTr?.label || activePathDetail?.anchor?.name || '此学习路径';
      const incIds = Array.isArray(activeTr?.merged_ids) ? activeTr.merged_ids.filter(Boolean) : [];
      close();
      this._confirmDismissLearningPath({ cid, label, incIds, container });
     });
     mRoot.querySelector('#btnModalCustomizePath')?.addEventListener('click', () => {
      close();
      this._openCustomizePathModal({
       conceptId: activePathDetail?.anchor?.id || '',
       topicName: activePathDetail?.anchor?.full_name || activePathDetail?.anchor?.name || '',
       onSaved: async () => {
        await this.load(true);
        this.renderInto(container);
       },
      });
     });
     mRoot.querySelector('#btnModalOpenFullGraph').onclick = () => {
      close();
      this.app.switchView('graph');
     };
     mRoot.querySelector('#btnModalAiPath').onclick = async () => {
      close();
      toast('AI 正在结合近期聊天与薄弱点自动更新原子路径…', '✓');
      try {
       const res = await api.post('/api/learn/ai-arrange', { kind: 'gaps' });
       await this.load(true);
       this.renderInto(container);
       toast(res.advice || '已结合近期聊天更新原子路径', '✓', 4200);
      } catch (e) {
       toast(e?.message || 'AI 更新路径失败', '✕');
      }
     };
     mRoot.querySelectorAll('[data-modal-node-tutor]').forEach((b) => {
      b.onclick = () => {
       close();
       this.chat.createNewSession('tutor', `讲讲${b.dataset.modalNodeTutor}，帮我把前置基础和核心原理串起来。`, `学习 · ${b.dataset.modalNodeTutor}`);
      };
     });
    },
   });
   return;
  }

  // insight: 跨学科关联与稍后待学清单详情
  this._openInsightDetailModal(d, openModalFlip);
 }

 _confirmDismissLearningPath({ cid, label, incIds = [], container }) {
  openModal({
   title: '移除学习路径',
   width: 440,
   bodyHTML: `<div style="display:grid;gap:8px;line-height:1.6">
    <div>确定要从今日学习路径中移除“<b>${esc(label)}</b>”吗？</div>
    <div class="tiny">移除后该路径将不再反复出现在今日总览中；你已保存的笔记与知识图谱节点不会被删除，之后随时可以通过“定制或按聊更新”重新加入。</div>
   </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnCancelDismissPath">取消</button>
    <button type="button" class="btn primary" id="btnConfirmDismissPath">确认移除</button>
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCancelDismissPath').onclick = close;
    mRoot.querySelector('#btnConfirmDismissPath').onclick = async () => {
     const btn = mRoot.querySelector('#btnConfirmDismissPath');
     if (btn) btn.disabled = true;
     try {
      const qs = incIds.length ? `?include=${encodeURIComponent(incIds.join(','))}` : '';
      const res = await api.del(`/api/learn/learning-paths/${encodeURIComponent(cid)}${qs}`);
      if (this.data && res && Array.isArray(res.tracks)) {
       this.data.learningPaths = {
        tracks: res.tracks,
        total_tracks: res.total_tracks ?? res.tracks.length,
        recent_sessions: res.recent_sessions || this.data.learningPaths?.recent_sessions || [],
        active_id: res.active_id || '',
        active_path: res.active_path || null,
       };
       this._selectedPathId = res.active_id || '';
       this.data.pathConcepts = res.active_path?.nodes || [];
       if (res.active_path?.diagnostics) this.data.prereqDiag = res.active_path.diagnostics;
      }
      close();
      this.renderInto(container);
      toast(`已移除学习路径“${label}”`, '✓');
     } catch (e) {
      if (btn) btn.disabled = false;
      toast(e?.message || '移除学习路径失败', '✕');
     }
    };
   },
  });
 }

 _openCustomizePathModal({ conceptId = '', topicName = '', mode = 'auto', sessionId = '', onSaved = null } = {}) {
  const recentSessions = Array.isArray(this.data?.learningPaths?.recent_sessions)
   ? this.data.learningPaths.recent_sessions
   : [];
  let draftSteps = [];
  let resolvedSubject = '';
  let activeMode = mode === 'decompose' ? 'decompose' : mode === 'prereq' ? 'prereq' : 'auto';
  let activeSessionId = String(sessionId || '');
  const initialTopicNorm = String(topicName || '').trim().toLowerCase();
  let boundConceptId = String(conceptId || '').trim();
  let topicAutoFilled = !initialTopicNorm;
  let canReplaceCoarse = false;
  let replaceCoarse = true;
  openModal({
   title:
    activeMode === 'decompose'
     ? '拆细为具体原子知识点路径'
     : activeSessionId && !topicName
     ? '按具体聊天内容提炼原子路径'
     : '按在学与聊天内容定制原子路径',
   width: 640,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     ${
      recentSessions.length
       ? `<div style="display:grid;gap:6px">
         <label class="tiny" for="kwCustPathSession">结合具体聊天内容（按你聊到的困惑提炼 3–5 步原子路径，不硬铺整本教材）</label>
         <select class="input" id="kwCustPathSession">
          <option value="">自动关联与主题相关的最近对话与在学笔记</option>
          ${recentSessions
           .map((s) => {
            const qBrief = s.last_question && s.last_question !== s.title ? ` — ${String(s.last_question).slice(0, 26)}` : '';
            return `<option value="${esc(s.id)}" ${s.id === activeSessionId ? 'selected' : ''}>${esc(`${s.title}${qBrief}`)}</option>`;
           })
           .join('')}
         </select>
        </div>`
       : ''
     }
     <div style="display:grid;gap:6px">
      <label class="tiny" for="kwCustPathTopic">聚焦知识点（选定对话时可留空，自动按聊天内容提取）</label>
      <input class="input" id="kwCustPathTopic" value="${esc(topicName)}" placeholder="如：卡诺图画圈化简、建立时间与保持时间、傅里叶级数…">
     </div>
     <div class="row-between" style="flex-wrap:wrap;gap:8px">
      <div class="seg" id="kwCustModeSeg" role="tablist" aria-label="路径生成方式">
       <button type="button" data-cust-mode="prereq" class="${activeMode === 'prereq' ? 'on' : ''}">补前置路径</button>
       <button type="button" data-cust-mode="decompose" class="${activeMode === 'decompose' ? 'on' : ''}">拆细为小知识点</button>
      </div>
      <label class="tiny hidden" id="kwCustReplaceWrap" style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">
       <input type="checkbox" id="kwCustReplaceCoarseChk" checked>
       <span>保存时替换原宽泛章节占位</span>
      </label>
     </div>
     <div style="display:grid;gap:6px">
      <label class="tiny" for="kwCustPathNote">定制偏好（可选，如侧重底层推导、跳过某前置或聚焦某段对话问题）</label>
      <input class="input" id="kwCustPathNote" placeholder="可留空，每个节点保持 15–25 分钟可讲透、可做题检验的具体小知识点粒度">
     </div>
     <div class="row-between">
      <span class="tiny" id="kwCustPathHint">只提炼与当前聊天和在学内容紧耦合的小知识点，可自由改名、排序与增删。</span>
      <button type="button" class="btn sm" id="btnCustPathPreview">生成原子路径预览</button>
     </div>
     <div id="kwCustPathStepsBox" style="display:grid;gap:6px;max-height:36vh;overflow-y:auto"></div>
     <div style="display:flex;gap:6px">
      <input class="input" id="kwCustNewStepInp" placeholder="+ 手动追加一个具体原子知识点名称（如：德摩根定律）" style="flex:1">
      <button type="button" class="btn sm" id="btnCustAddStep">加入步骤</button>
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCustAiGapSync" style="margin-right:auto" title="直接让 AI 结合最近聊天内容与错题自动补齐/更新原子路径">AI 按近期对话自动更新</button>
    <button type="button" class="btn" id="btnCustPathCancel">取消</button>
    <button type="button" class="btn primary" id="btnCustPathSave">确认保存路径</button>
   `,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    const sessionSel = mRoot.querySelector('#kwCustPathSession');
    const topicInp = mRoot.querySelector('#kwCustPathTopic');
    const noteInp = mRoot.querySelector('#kwCustPathNote');
    const stepsBox = mRoot.querySelector('#kwCustPathStepsBox');
    const newStepInp = mRoot.querySelector('#kwCustNewStepInp');
    const modeSeg = mRoot.querySelector('#kwCustModeSeg');
    const replaceWrap = mRoot.querySelector('#kwCustReplaceWrap');
    const replaceChk = mRoot.querySelector('#kwCustReplaceCoarseChk');
    const hintEl = mRoot.querySelector('#kwCustPathHint');

    const unbindOldFocusConcept = () => {
     if (!boundConceptId) return;
     boundConceptId = '';
     canReplaceCoarse = false;
     replaceCoarse = false;
     resolvedSubject = '';
     syncModeUi();
    };
    const resolveEffectiveConceptId = (curTopic) => {
     if (!boundConceptId) return '';
     const normCur = String(curTopic || '').trim().toLowerCase();
     if (normCur && normCur !== initialTopicNorm) return '';
     return boundConceptId;
    };

    topicInp?.addEventListener('input', () => {
     const curVal = String(topicInp.value || '').trim();
     topicAutoFilled = !curVal;
     if (boundConceptId && curVal.toLowerCase() !== initialTopicNorm) {
      unbindOldFocusConcept();
     }
    });

    const syncModeUi = () => {
     modeSeg?.querySelectorAll('[data-cust-mode]').forEach((b) => {
      b.classList.toggle('on', b.dataset.custMode === (activeMode === 'auto' ? 'prereq' : activeMode));
     });
     if (replaceWrap) replaceWrap.classList.toggle('hidden', !(activeMode === 'decompose' && canReplaceCoarse));
    };

    const renderSteps = () => {
     syncModeUi();
     if (!draftSteps.length) {
      stepsBox.innerHTML = `<div class="tiny" style="padding:10px;border:1px dashed var(--line);border-radius:var(--radius-sm)">点击“生成原子路径预览”或手动追加具体小知识点。</div>`;
      return;
     }
     stepsBox.innerHTML = draftSteps
      .map(
       (s, i) => `<div class="card" style="padding:8px 10px;display:flex;align-items:center;gap:8px">
        <span class="mono tiny kw-num">${String(i + 1).padStart(2, '0')}</span>
        <div style="flex:1;min-width:0">
         <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <input class="input" data-cust-name="${i}" value="${esc(s.name)}" style="height:26px;font-size:12.5px;font-weight:500;padding:2px 7px;flex:1 1 160px;min-width:120px">
          <span class="chip ${s.is_new_tag ? 'accent' : ''}">${s.is_new_tag ? '新造 #Tag' : '复用 #Tag'}</span>
          ${s.is_coarse ? `<span class="chip" title="该节点偏宽泛，建议改成更具体的原子知识点">偏泛</span>` : ''}
         </div>
         ${s.summary ? `<div class="tiny" style="margin-top:3px">${esc(s.summary)}</div>` : ''}
        </div>
        <div style="display:inline-flex;gap:2px;flex:none">
         <button type="button" class="btn sm ghost" data-cust-up="${i}" ${i === 0 ? 'disabled' : ''} title="上移">↑</button>
         <button type="button" class="btn sm ghost" data-cust-dn="${i}" ${i === draftSteps.length - 1 ? 'disabled' : ''} title="下移">↓</button>
         <button type="button" class="btn sm ghost" data-cust-rm="${i}" title="移除该步骤">×</button>
        </div>
       </div>`
      )
      .join('');
     stepsBox.querySelectorAll('[data-cust-name]').forEach((inp) => {
      inp.oninput = () => {
       const idx = Number(inp.dataset.custName);
       if (draftSteps[idx]) draftSteps[idx].name = String(inp.value || '').trim().replace(/^#+/, '');
      };
     });
     stepsBox.querySelectorAll('[data-cust-up]').forEach((b) => {
      b.onclick = () => {
       const idx = Number(b.dataset.custUp);
       if (idx > 0) {
        [draftSteps[idx - 1], draftSteps[idx]] = [draftSteps[idx], draftSteps[idx - 1]];
        renderSteps();
       }
      };
     });
     stepsBox.querySelectorAll('[data-cust-dn]').forEach((b) => {
      b.onclick = () => {
       const idx = Number(b.dataset.custDn);
       if (idx < draftSteps.length - 1) {
        [draftSteps[idx], draftSteps[idx + 1]] = [draftSteps[idx + 1], draftSteps[idx]];
        renderSteps();
       }
      };
     });
     stepsBox.querySelectorAll('[data-cust-rm]').forEach((b) => {
      b.onclick = () => {
       draftSteps.splice(Number(b.dataset.custRm), 1);
       renderSteps();
      };
     });
    };

    const runPreview = async () => {
     const tVal = String(topicInp.value || '').trim();
     if (!tVal && !activeSessionId) {
      toast('请先填写目标知识点，或选择一段最近对话', '!');
      return;
     }
     stepsBox.innerHTML = `<div class="tiny" style="padding:10px">正在结合具体聊天记录、在学笔记与已有原子 #Tag 提炼路径…</div>`;
     try {
      const effectiveConceptId = resolveEffectiveConceptId(tVal);
      const res = await api.post('/api/learn/learning-paths/customize', {
       concept_id: effectiveConceptId || undefined,
       session_id: activeSessionId || undefined,
       topic: tVal,
       goal_note: String(noteInp.value || '').trim(),
       mode: activeMode,
       preview_only: true,
      });
      resolvedSubject = res.subject || '';
      if (!tVal && res.topic) {
       topicInp.value = res.topic;
       topicAutoFilled = true;
      }
      if (res.mode === 'decompose' || res.mode === 'prereq') activeMode = res.mode;
      canReplaceCoarse = Boolean(res.can_replace_coarse);
      draftSteps = Array.isArray(res.steps) ? res.steps : [];
      if (hintEl) {
       const grounded = Array.isArray(res.grounded_sessions) ? res.grounded_sessions : [];
       const gLabel = grounded.length ? `已结合对话${grounded.map((s) => `《${s.title}》`).join('、')}` : '';
       if (gLabel) {
        hintEl.textContent = `${gLabel}提炼 ${draftSteps.length} 步原子路径（可改名、排序或增删）。`;
       } else {
        hintEl.textContent =
         res.mode === 'decompose'
          ? `已将宽泛主题聚焦拆细为 ${draftSteps.length} 个原子知识点（可自由改名、排序或增删）。`
          : res.fallback_used
          ? '当前为离线精简草案，可直接编辑为具体小知识点，或连接云端模型获得更精准拆解。'
          : `已生成 ${draftSteps.length} 步原子前置路径（可自由改名、排序与增删）。`;
       }
      }
      renderSteps();
     } catch (e) {
      stepsBox.innerHTML = `<div class="tiny" style="color:var(--err)">${esc(e?.message || '生成预览失败')}</div>`;
     }
    };

    sessionSel?.addEventListener('change', () => {
     activeSessionId = String(sessionSel.value || '');
     if (activeSessionId) {
      unbindOldFocusConcept();
      if (topicAutoFilled) topicInp.value = '';
     }
     if (activeSessionId || String(topicInp.value || '').trim()) runPreview();
    });
    modeSeg?.querySelectorAll('[data-cust-mode]').forEach((b) => {
     b.onclick = () => {
      activeMode = b.dataset.custMode || 'prereq';
      syncModeUi();
      if (String(topicInp.value || '').trim() || activeSessionId) runPreview();
     };
    });
    replaceChk?.addEventListener('change', () => {
     replaceCoarse = Boolean(replaceChk.checked);
    });

    renderSteps();
    if (topicName || activeSessionId) runPreview();

    mRoot.querySelector('#btnCustPathPreview').onclick = runPreview;
    mRoot.querySelector('#btnCustAddStep').onclick = () => {
     const nm = String(newStepInp.value || '').trim().replace(/^#+/, '');
     if (!nm) return;
     const insertIdx = activeMode === 'decompose' ? draftSteps.length : Math.max(0, draftSteps.length - 1);
     draftSteps.splice(insertIdx, 0, { name: nm, summary: '', subject: resolvedSubject, is_new_tag: true, is_coarse: false });
     newStepInp.value = '';
     renderSteps();
    };
    mRoot.querySelector('#btnCustAiGapSync')?.addEventListener('click', async (ev) => {
     const b = ev.currentTarget;
     b.disabled = true;
     b.textContent = 'AI 更新中…';
     try {
      const focusTopic = String(topicInp.value || '').trim();
      const res = await api.post('/api/learn/ai-arrange', { kind: 'gaps', focus: focusTopic });
      close();
      toast(res.advice || '已结合近期聊天内容自动更新路径', '✓', 4200);
      if (onSaved) await onSaved();
     } catch (e) {
      b.disabled = false;
      b.textContent = 'AI 按近期对话自动更新';
      toast(e?.message || 'AI 更新失败', '✕');
     }
    });
    mRoot.querySelector('#btnCustPathCancel').onclick = close;
    mRoot.querySelector('#btnCustPathSave').onclick = async () => {
     const cleanSteps = draftSteps.filter((s) => String(s?.name || '').trim());
     const tVal = String(topicInp.value || '').trim() || String(cleanSteps[cleanSteps.length - 1]?.name || '').trim();
     if (!tVal && !activeSessionId) {
      toast('请先填写目标知识点或选择对话', '!');
      return;
     }
     try {
      const effectiveConceptId = resolveEffectiveConceptId(tVal);
      const res = await api.post('/api/learn/learning-paths/customize', {
       concept_id: effectiveConceptId || undefined,
       session_id: activeSessionId || undefined,
       topic: tVal,
       goal_note: String(noteInp.value || '').trim(),
       mode: activeMode,
       replace_coarse: Boolean(effectiveConceptId && replaceCoarse),
       preview_only: false,
       approved_steps: cleanSteps.length ? cleanSteps : undefined,
      });
      if (res?.anchor_id) this._selectedPathId = res.anchor_id;
      close();
      const savedTopic = res?.topic || tVal;
      const savedCount =
       res?.saved_steps_count ??
       res?.steps_saved ??
       (Array.isArray(res?.path) && res.path.length ? res.path.length : cleanSteps.length);
      const detailParts = [];
      if (Number(res?.created_count || 0) > 0) detailParts.push(`新增 ${Number(res.created_count)}`);
      if (Number(res?.reused_count || 0) > 0) detailParts.push(`复用 ${Number(res.reused_count)}`);
      const detailSuffix = detailParts.length ? ` · ${detailParts.join('、')}` : '';
      toast(
       res?.replaced_coarse_id
        ? `已将“${savedTopic}”拆细为 ${savedCount} 个原子知识点并替换旧占位${detailSuffix}`
        : `已保存“${savedTopic}”原子学习路径（${savedCount} 步${detailSuffix}）`,
       '✓'
      );
      if (onSaved) await onSaved();
     } catch (e) {
      toast(e?.message || '保存定制路径失败', '✕');
     }
    };
   },
  });
 }

 _isReducedMotionPreferred() {
  const ds = document.documentElement?.dataset;
  if (ds?.safeMode === '1' || ds?.uiMotion === '0' || ds?.animExpressive === '0') return true;
  return Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
 }

 _startInsightResonanceLoop(stageEl, isActiveFn = () => true) {
  const svg = stageEl?.querySelector('.kw-ins-resonance-svg');
  if (!svg) return () => {};
  const fieldA = svg.querySelector('.kw-ins-field-a');
  const fieldB = svg.querySelector('.kw-ins-field-b');
  const waveA = svg.querySelector('.kw-ins-wave-a');
  const waveB = svg.querySelector('.kw-ins-wave-b');
  const photonAB = svg.querySelector('.kw-ins-photon-ab');
  const photonABHalo = svg.querySelector('.kw-ins-photon-ab-halo');
  const photonBA = svg.querySelector('.kw-ins-photon-ba');
  const photonBAHalo = svg.querySelector('.kw-ins-photon-ba-halo');
  const prism = svg.querySelector('.kw-ins-prism');
  const pulseRing = svg.querySelector('.kw-ins-pulse-ring');

  if (this._isReducedMotionPreferred()) {
   stageEl.dataset.insAnimated = '0';
   return () => {};
  }
  stageEl.dataset.insAnimated = '1';

  let hovered = false;
  let boost = 0;
  const onEnter = () => { hovered = true; };
  const onLeave = () => { hovered = false; };
  stageEl.addEventListener('pointerenter', onEnter, { passive: true });
  stageEl.addEventListener('pointerleave', onLeave, { passive: true });

  const x0 = 80;
  const x1 = 260;
  const span = x1 - x0;
  const cy = 52;
  const samples = 28;
  let phase = 0;
  let travel = 0;
  let rot = 0;
  let last = performance.now();
  let rafId = 0;

  const evalWaveY = (u, ph, sign, amp) => {
   const envelope = Math.sin(Math.PI * u);
   const standing = Math.sin(2 * Math.PI * u) * Math.cos(ph) + 0.34 * Math.sin(Math.PI * u) * Math.sin(ph * 0.7);
   return cy + sign * amp * envelope * standing;
  };

  const buildPath = (ph, sign, amp) => {
   let d = `M ${x0} ${cy}`;
   for (let i = 1; i <= samples; i++) {
    const u = i / samples;
    const x = x0 + span * u;
    const y = evalWaveY(u, ph, sign, amp);
    d += ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
   }
   return d;
  };

  const shouldRun = () => svg.isConnected && !document.hidden && isActiveFn() && !this._isReducedMotionPreferred();
  const tick = (now) => {
   rafId = 0;
   if (!svg.isConnected) return;
   if (!shouldRun()) return;
   const dt = Math.min(0.08, Math.max(0.001, (now - last) * 0.001));
   last = now;

   const targetBoost = hovered ? 1 : 0;
   boost += (targetBoost - boost) * Math.min(1, dt * 6);
   const speedMul = 1 + boost * 0.65;

   phase += dt * 2.15 * speedMul;
   travel = (travel + dt * 0.34 * speedMul) % 1;
   rot = (rot + dt * 16 * speedMul) % 360;

   const amp = 19.5 + boost * 4.5;
   waveA?.setAttribute('d', buildPath(phase, 1, amp));
   waveB?.setAttribute('d', buildPath(phase + 0.55, -1, amp * 0.94));

   fieldA?.setAttribute('transform', `rotate(${rot.toFixed(2)} 68 52)`);
   fieldB?.setAttribute('transform', `rotate(${(-rot * 0.88).toFixed(2)} 272 52)`);

   const uAB = travel;
   const xAB = (x0 + span * uAB).toFixed(1);
   const yAB = evalWaveY(uAB, phase, 1, amp).toFixed(1);
   photonAB?.setAttribute('cx', xAB);
   photonAB?.setAttribute('cy', yAB);
   photonABHalo?.setAttribute('cx', xAB);
   photonABHalo?.setAttribute('cy', yAB);

   const uBA = 1 - travel;
   const xBA = (x0 + span * uBA).toFixed(1);
   const yBA = evalWaveY(uBA, phase + 0.55, -1, amp * 0.94).toFixed(1);
   photonBA?.setAttribute('cx', xBA);
   photonBA?.setAttribute('cy', yBA);
   photonBAHalo?.setAttribute('cx', xBA);
   photonBAHalo?.setAttribute('cy', yBA);

   const meetDist = Math.abs(travel - 0.5);
   const pulse = Math.max(0, 1 - meetDist * 4.2);
   const prismRot = Math.sin(phase * 0.5) * (8 + boost * 6);
   const prismScale = 1 + pulse * 0.15;
   prism?.setAttribute('transform', `translate(170 52) rotate(${prismRot.toFixed(1)}) scale(${prismScale.toFixed(3)}) translate(-170 -52)`);
   if (pulseRing) {
    const rRing = 12.2 + (1 - meetDist * 2) * 9.5;
    pulseRing.setAttribute('r', Math.max(12, Math.min(22, rRing)).toFixed(1));
    pulseRing.setAttribute('opacity', (0.14 + pulse * 0.38).toFixed(2));
   }
   stageEl.dataset.insPhase = phase.toFixed(3);
   rafId = requestAnimationFrame(tick);
  };
  const wake = () => {
   if (!svg.isConnected) return;
   if (!rafId && shouldRun()) {
    last = performance.now();
    rafId = requestAnimationFrame(tick);
   }
  };
  document.addEventListener('visibilitychange', wake);
  let insMo = null;
  if (typeof MutationObserver === 'function') {
   insMo = new MutationObserver(wake);
   const chatView = document.getElementById('view-chat');
   const dailyLayer = document.getElementById('homeDailyLayer');
   if (chatView) insMo.observe(chatView, { attributes: true, attributeFilter: ['class'] });
   if (dailyLayer) insMo.observe(dailyLayer, { attributes: true, attributeFilter: ['class'] });
   insMo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ui-motion', 'data-safe-mode'] });
  }
  wake();
  return () => {
   if (rafId) cancelAnimationFrame(rafId);
   rafId = 0;
   insMo?.disconnect?.();
   document.removeEventListener('visibilitychange', wake);
   stageEl.removeEventListener('pointerenter', onEnter);
   stageEl.removeEventListener('pointerleave', onLeave);
  };
 }

 _mountInsightResonanceCard(container, refreshAll) {
  const card = container.querySelector('#dailyInsightCard');
  if (!card) return;
  this._stopInsightRaf?.();

  const wireCardHandlers = () => {
   this._stopInsightRaf?.();
   const stage = card.querySelector('[data-ins-stage]');
   if (stage) {
    this._stopInsightRaf = this._startInsightResonanceLoop(
     stage,
     () => Boolean(document.getElementById('view-chat')?.classList.contains('active')) && this.chat?.homeMode === 'daily',
    );
   }
   card.querySelectorAll('[data-expand-card="insight"]').forEach((el) => {
    el.onclick = (e) => {
     e.stopPropagation();
     this.openCardDetailModal('insight', container, refreshAll, card);
    };
   });
   card.querySelectorAll('[data-ins-step]').forEach((btn) => {
    btn.onclick = (e) => {
     e.stopPropagation();
     const d = this.data || {};
     const insRecs = (d.recs || []).filter((r) => r.kind === 'insight');
     const parkRecs = (d.recs || []).filter((r) => r.kind === 'parking');
     this._insightIdx = (this._insightIdx || 0) + Number(btn.dataset.insStep || 0);
     card.innerHTML = this._renderInsightCardInnerHTML(d.insights || [], insRecs, parkRecs, d.concepts || [], d.crossInsights ?? null);
     wireCardHandlers();
    };
   });
   card.querySelectorAll('[data-ins-ask]').forEach((el) => {
    el.onclick = (e) => {
     e.stopPropagation();
     const prompt = el.dataset.insAsk;
     const title = el.dataset.insTitle || '跨学科同构串讲';
     if (!prompt) return;
     this.chat.createNewSession('tutor', prompt, `跨科 · ${title}`, getOriginFromEvent(e));
    };
   });
   card.querySelectorAll('[data-path-concept]').forEach((el) => {
    el.onclick = (e) => {
     e.stopPropagation();
     const cname = el.dataset.pathConcept;
     if (!cname) return;
     this.chat.createNewSession('tutor', `讲讲${cname}的核心原理，并点出它与其他学科概念的共通结构。`, `学习 · ${cname}`, getOriginFromEvent(e));
    };
   });
  };
  wireCardHandlers();
 }

 _openInsightDetailModal(d, openModalFlip) {
  const { recs = [], insights = [], concepts = [], crossInsights = null } = d;
  const insightRecs = (recs || []).filter((r) => r.kind === 'insight');
  const parkingRecs = (recs || []).filter((r) => r.kind === 'parking');
  const pairs = Array.isArray(crossInsights)
   ? this._mapCrossInsights(crossInsights)
   : this._buildInsightPairs(insights, insightRecs, concepts);
  const activePair = pairs.length ? pairs[((this._insightIdx % pairs.length) + pairs.length) % pairs.length] : null;
  let stopModalRaf = null;

  openModalFlip({
   title: '跨学科同构观察与稍后待学清单',
   width: 640,
   bodyHTML: `
    <div style="display:grid;gap:14px">
     ${
      activePair
       ? `<div class="card" style="padding:14px 16px;background:var(--bg-subtle)">
           <div style="max-width:410px;margin:0 auto">
            ${this._renderInsightResonanceSVG(activePair)}
           </div>
          </div>`
       : ''
     }
     <div class="card" style="padding:14px 16px">
      <div class="row-between" style="margin-bottom:8px">
       <b style="font-size:13.8px">已发现的跨学科同构连接</b>
       <span class="tiny mono">${pairs.length} 组</span>
      </div>
      ${
       pairs.length
        ? pairs
          .map(
           (p) => `<div class="row-between kw-ins-modal-row">
            <div style="min-width:0;flex:1">
             <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span style="font-size:13.8px;font-weight:600;color:var(--ink)">${renderInlineMath(p.title)}</span>
              <span class="kw-meta-tag is-idea">${esc(p.bridgeTag)}</span>
             </div>
             <div class="tiny" style="margin-top:4px;line-height:1.52;color:var(--ink-2)">${renderInlineMath(p.summary)}</div>
            </div>
            <button type="button" class="btn sm primary" data-modal-ins-prompt="${esc(p.askPrompt)}" data-modal-ins-title="${esc(p.title)}">对比串讲 →</button>
           </div>`
          )
          .join('')
        : `<div class="tiny">随着你在不同学科做笔记和对话，这里会自动展示跨领域的知识共性与类比连接。</div>`
      }
     </div>
     <div class="card" style="padding:14px 16px">
      <div class="row-between" style="margin-bottom:8px">
       <b style="font-size:13.8px">稍后待学清单</b>
       <span class="tiny mono">${parkingRecs.length} 项</span>
      </div>
      ${
       parkingRecs.length
        ? parkingRecs
          .map((p) => {
           const cleanName = cleanBracketNoise(p.title).replace(/^停车场[：:]/, '');
           return `<div class="row-between kw-ins-modal-row">
            <div style="min-width:0">
             <div style="font-size:13.5px;font-weight:600">${esc(cleanName)}</div>
             <div class="tiny" style="margin-top:2px;color:var(--ink-2)">${esc(cleanPackBoilerplate(cleanBracketNoise(p.detail || '')))}</div>
            </div>
            <button type="button" class="btn sm" data-modal-ins-prompt="${esc(`请结合我学过的内容，为我循序渐进讲解：${cleanName}`)}" data-modal-ins-title="${esc(cleanName)}">现在开始学 →</button>
           </div>`;
          })
          .join('')
        : `<div class="tiny">对话中暂缓展开的进阶支线概念会安静暂存于此。</div>`
      }
     </div>
    </div>
   `,
   footHTML: `<button type="button" class="btn ghost" id="btnCloseInsModal">关闭</button>`,
   onMount: (mRoot, close) => {
    const mStage = mRoot.querySelector('[data-ins-stage]');
    if (mStage) stopModalRaf = this._startInsightResonanceLoop(mStage);
    const cleanClose = () => {
     stopModalRaf?.();
     close();
    };
    mRoot.querySelector('#btnCloseInsModal').onclick = cleanClose;
    mRoot.querySelectorAll('[data-modal-ins-prompt]').forEach((b) => {
     b.onclick = () => {
      cleanClose();
      this.chat.createNewSession('tutor', b.dataset.modalInsPrompt, `跨科 · ${b.dataset.modalInsTitle || '拓展'}`);
     };
    });
   },
  });
 }
}
