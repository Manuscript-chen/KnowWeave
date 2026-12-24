/* 学习与题库中心：每日规划 / FSRS 3D 镜像翻转卡片 / 习题集导入+AI出题+经典题检索+SymPy判分 / 错题本 / 停车场 */
import { api, isDesktopConnected, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getSyncedBundle, recordLocalCardReviewForSync, recordLocalPlanCompletionForSync } from './sync_manager.js?v=84';
import {
 hasDirectModels,
 completeDirectJsonTurn,
 loadLocalQuestionSets,
 upsertLocalQuestionSet,
 loadLocalWrongBook,
 saveLocalWrongBook,
 recordLocalGradeOutcome,
 loadLocalFlashcards,
 addLocalFlashcards,
 upsertLocalNote,
 parseLocalMarkdownQuestions,
 gradeLocalRuleQuestion,
} from './mobile_direct_llm.js?v=84';
import { getUiLang, t } from './i18n.js?v=84';
import { ICONS } from './icons.js?v=84';
import { esc, toast, openModal, openPopover, enhanceSelects, animateTabStageSwap, CHEV_SVG, renderMobTopbarHTML } from './ui.js?v=84';
import {
 renderMarkdown,
 renderInlineMath,
 renderStemWithInlineBlanks,
 buildSolutionBreakdownHTML,
 hydrateInteractiveBlocks,
 detectQuestionCodeContext,
 buildCodePrecheckHTML,
 bindCodePrecheckEvents,
} from './markdown.js?v=84';
import { openGoalPlannerModal } from './onboarding_goals.js?v=84';

const NOTE_DRAFT_STYLES = [
 { id: 'deep_logic', label: '深度逻辑推导', sub: '因果推演、算例与易混对比' },
 { id: 'outline', label: '简明大纲', sub: '层级要点清单，快速复盘' },
 { id: 'onepage', label: '一页纸速记', sub: '考前 30 秒高密度精华速查' },
 { id: 'cornell', label: '康奈尔笔记', sub: '线索提问 × 推演笔记双栏表' },
 { id: 'atomic', label: '原子卡片', sub: '多张独立可复用概念知识卡' },
 { id: 'qa', label: '问答式', sub: '由浅入深的连续追问推演链' },
 { id: 'textbook', label: '教科书式', sub: '严格定义、定理推导与例题' },
 { id: 'vocab', label: '语言学习', sub: '双语语境例句与近义辨析表' },
];

 export class LearnController {
 constructor(app) {
  this.app = app;
  this.root = document.getElementById('view-learn');
  this.tab = 'practice'; // practice | overview | wrong | drafts
  this.activeSetId = '';
  this._questionRenderLimit = 25;
  this._qTranslations = new Map();
  this._qShowTranslated = new Set();
  this._translatingQids = new Set();
  this._draftKindFilter = 'all'; // all | note | card | question
  this._selectedDraftIds = new Set();
  this._boundExternalRefresh = () => this._handleExternalDraftOrLearningEvent();
  if (typeof window !== 'undefined') {
   window.addEventListener('kw:drafts-changed', this._boundExternalRefresh);
   window.addEventListener('kw:draft-status-changed', this._boundExternalRefresh);
   window.addEventListener('kw:learning-updated', this._boundExternalRefresh);
  }
 }

 _handleExternalDraftOrLearningEvent() {
  if (this._suppressExternalRefresh) return;
  if (this._extRefreshTimer) clearTimeout(this._extRefreshTimer);
  this._extRefreshTimer = setTimeout(async () => {
   this._extRefreshTimer = 0;
   await this._syncLearnNavBadge();
   if (this.app?.currentView === 'learn' && this.root?.classList.contains('active')) {
    // 仅在不在打字编辑草稿时刷新列表，避免打断输入
    const active = document.activeElement;
    const isEditingDraft = Boolean(
     active &&
      this.root.contains(active) &&
      active.matches('textarea, input[type="text"], input:not([type])')
    );
    if (!isEditingDraft) {
     await this.show();
    }
   }
  }, 180);
 }

 async _syncLearnNavBadge() {
  try {
   const badge = document.getElementById('navLearnDueBadge');
   let dueCount = 0;
   let draftCount = 0;
   const localDrafts = this._loadLocalDrafts();
   if (isDesktopConnected()) {
    const [cardsRes, draftsRes] = await Promise.all([
     api.get('/api/learn/cards/due?limit=50').catch(() => []),
     api.get('/api/learn/drafts?status=pending').catch(() => []),
    ]);
    dueCount = Array.isArray(cardsRes) ? cardsRes.length : 0;
    const sIds = new Set((Array.isArray(draftsRes) ? draftsRes : []).map((d) => String(d?.id || '')));
    draftCount = sIds.size + localDrafts.filter((d) => !sIds.has(String(d?.id || ''))).length;
   } else {
    const [cardsRes, draftsRes] = await Promise.all([
     api.get('/api/learn/cards/due?limit=50').catch(() => []),
     api.get('/api/learn/drafts?status=pending').catch(() => []),
    ]);
    dueCount = Array.isArray(cardsRes) ? cardsRes.length : 0;
    const sIds = new Set((Array.isArray(draftsRes) ? draftsRes : []).map((d) => String(d?.id || '')));
    draftCount = sIds.size + localDrafts.filter((d) => !sIds.has(String(d?.id || ''))).length;
   }
   const totalBadge = dueCount + draftCount;
   if (badge) {
    if (totalBadge > 0) {
     badge.textContent = totalBadge > 99 ? '99+' : String(totalBadge);
     badge.classList.remove('hidden');
    } else {
     badge.textContent = '';
     badge.classList.add('hidden');
    }
   }
   const draftsTab = this.root?.querySelector('#learnTabSeg [data-t="drafts"]');
   if (draftsTab) {
    let cntEl = draftsTab.querySelector('.kw-utab-cnt');
    if (draftCount > 0) {
     if (!cntEl) {
      cntEl = document.createElement('span');
      cntEl.className = 'kw-utab-cnt is-accent';
      draftsTab.appendChild(document.createTextNode(' '));
      draftsTab.appendChild(cntEl);
     }
     cntEl.textContent = String(draftCount);
    } else if (cntEl) {
     cntEl.remove();
    }
   }
  } catch {}
 }

 _renderConceptUpdatesHTML(updates = []) {
  const list = Array.isArray(updates) ? updates.filter((u) => u && (u.event_type === 'wrong_debt' || u.event_type === 'debt_cleared')) : [];
  if (!list.length) return '';
  return list
   .map((u) => {
    const pct = Math.round(Number(u.mastery || 0) * 100);
    const isDebt = u.event_type === 'wrong_debt';
    const stLbl = { new: '未开始', learning: '学习中', review: '待巩固', mastered: '已掌握' }[u.status] || u.status || '';
    const title = isDebt
     ? `概念“${u.concept_name || ''}”掌握度已温和回调至 ${pct}%（${stLbl}）`
     : `概念“${u.concept_name || ''}”错题债务已解除，恢复至 ${pct}%（${stLbl}）`;
    return `<div class="kw-grade-mastery-note ${isDebt ? 'is-debt' : 'is-cleared'}">
     <div><b>${esc(title)}</b></div>
     ${u.reason ? `<div class="tiny" style="margin-top:3px;line-height:1.5">${esc(u.reason)}</div>` : ''}
    </div>`;
   })
   .join('');
 }

 _detectStemLang(text) {
  const s = String(text || '');
  if (!s) return 'zh-CN';
  if (/[\u3040-\u30ff]/.test(s)) return 'ja';
  const cleaned = s.replace(/```[\s\S]*?```|~~~[\s\S]*?~~~|!\[[^\]]*\]\([^)]+\)|\$[^$]+\$/g, ' ');
  const latin = (cleaned.match(/[A-Za-z]/g) || []).length;
  const cjk = (cleaned.match(/[\u4e00-\u9fff]/g) || []).length;
  if (latin >= 28 && latin > cjk * 1.5) return 'en';
  if (cjk >= 4) return 'zh-CN';
  return latin >= 12 ? 'en' : 'zh-CN';
 }

 _needsTranslation(text, targetLang) {
  return this._detectStemLang(text) !== targetLang;
 }

 _isForeignStem(text) {
  return this._detectStemLang(text) !== 'zh-CN';
 }

 _loadLocalDrafts() {
  try {
   const arr = JSON.parse(localStorage.getItem('kw_study_drafts_v1') || '[]');
   return Array.isArray(arr) ? arr.filter((x) => x && x.status === 'pending') : [];
  } catch {
   return [];
  }
 }

 _saveLocalDrafts(arr) {
  try {
   localStorage.setItem('kw_study_drafts_v1', JSON.stringify(arr || []));
  } catch {}
 }

 async show(param = null) {
  const mySeq = (this._showSeq = (this._showSeq || 0) + 1);
  if (param && typeof param === 'object') {
   if (param.tab) this.tab = param.tab;
   if (param.setId) {
    this.tab = 'practice';
    this.activeSetId = String(param.setId);
   }
  } else if (typeof param === 'string' && ['practice', 'overview', 'wrong', 'drafts'].includes(param)) {
   this.tab = param;
  }
  const hasWarmState = Boolean(this._hasHydratedLearn && this.data && Array.isArray(this.data.sets));
  if (hasWarmState && this.root?.isConnected) {
   this.render();
  }
  try {
   const [plan, cards, wrong, sets, parking, goals, recs, banksRes, draftsRes] = await Promise.all([
    api.get('/api/learn/plan'),
    api.get('/api/learn/cards/due?limit=20'),
    api.get('/api/learn/wrong'),
    api.get('/api/learn/sets'),
    api.get('/api/learn/parking'),
    api.get('/api/learn/goals'),
    api.get('/api/learn/recommendations'),
    api.get('/api/learn/question-banks').catch(() => ({ banks: [] })),
    api.get('/api/learn/drafts?status=pending').catch(() => []),
   ]);
   this.offline = false;
   if (mySeq !== this._showSeq) return;
   const localDrafts = this._loadLocalDrafts();
   const serverDraftIds = new Set((draftsRes || []).map((d) => String(d?.id || '')));
   const uniqueLocalDrafts = localDrafts.filter((d) => !serverDraftIds.has(String(d?.id || '')));
   this.data = {
    plan,
    cards,
    wrong,
    sets,
    parking,
    goals,
    recs,
    banks: banksRes?.banks || [],
    drafts: [...(draftsRes || []), ...uniqueLocalDrafts],
    cardIdx: 0,
   };
  } catch {
   const bundle = await getSyncedBundle();
   if (mySeq !== this._showSeq) return;
   const lrn = bundle?.learn || {};
   this.offline = true;
   const localSets = loadLocalQuestionSets();
   const localWrong = loadLocalWrongBook();
   const localCards = loadLocalFlashcards();
   const mergedSetsMap = new Map();
   for (const s of lrn.question_sets || []) if (s?.id) mergedSetsMap.set(String(s.id), s);
   for (const s of localSets) if (s?.id) mergedSetsMap.set(String(s.id), s);
   const mergedWrongMap = new Map();
   for (const w of lrn.wrong_book || []) if (w?.question_id) mergedWrongMap.set(String(w.question_id), w);
   for (const w of localWrong) if (w?.question_id) mergedWrongMap.set(String(w.question_id), w);
   const mergedCardsMap = new Map();
   for (const c of lrn.cards || []) if (c?.id) mergedCardsMap.set(String(c.id), c);
   for (const c of localCards) if (c?.id) mergedCardsMap.set(String(c.id), c);
   this._offlineQuestions = [
    ...localSets.flatMap((s) => (Array.isArray(s.questions) ? s.questions : [])),
    ...(lrn.questions || []),
   ];
   this.data = {
    plan: lrn.plan && Array.isArray(lrn.plan.blocks)
     ? lrn.plan
     : { total_minutes: lrn.profile?.daily_minutes || 60, blocks: [], progress: { done: 0, total: 0, ratio: 0 } },
    cards: [...mergedCardsMap.values()],
    wrong: [...mergedWrongMap.values()],
    sets: [...mergedSetsMap.values()],
    parking: lrn.parking || [],
    goals: lrn.goals || [],
    recs: lrn.recommendations || [],
    banks: [],
    drafts: this._loadLocalDrafts(),
    cardIdx: 0,
   };
  }
  if (mySeq !== this._showSeq || !this.root?.isConnected) return;
  this._hasHydratedLearn = true;
  const activeFocusedInp = document.activeElement?.id === 'practiceTopicInp';
  if (!activeFocusedInp) {
   this.render();
  }
  this._syncLearnNavBadge();
  if (this.tab === 'practice') {
   const sets = this.data?.sets || [];
   const validCur = sets.find((s) => String(s.id) === String(this.activeSetId));
   const nonEmpty = sets.find((s) => Number(s.question_count ?? s.count ?? 0) > 0);
   const pick = validCur || nonEmpty || sets[0];
   if (pick?.id) {
    await this.loadSetQuestions(pick.id);
   }
  }
 }

 render({ tabDir = 0 } = {}) {
  const prevScrollTop = this._lastRenderedLearnTab === this.tab ? this.root.querySelector('.scroll-page')?.scrollTop || 0 : 0;
  this._lastRenderedLearnTab = this.tab;
  const effectiveDir = tabDir || this._pendingTabDir || 0;
  this._pendingTabDir = 0;
  const { plan, cards, wrong, sets, parking, goals, recs, drafts = [], cardIdx } = this.data;
  const activeGoals = (goals || []).filter((g) => g && g.active !== false);
  const curCard = cards[cardIdx];
  const dueCardsRemain = Math.max(0, (cards || []).length - (cardIdx || 0));

  this.root.innerHTML = `
   ${renderMobTopbarHTML({
    title: '练习与复习',
    rightHTML: `<button type="button" class="icon-btn kw-mob-circle-btn" id="btnMobLearnMore" title="更多练习工具" aria-label="更多练习工具">${ICONS.more}</button>`,
    extraClass: 'kw-learn-mob-topbar',
   })}
   <div class="kw-page-topbar">
    <div class="kw-page-topbar-left" data-edge-fade="x">
     <span class="kw-page-title hide-on-mobile">${esc(t('learn.title'))}</span>
     <div class="kw-underline-tabs" id="learnTabSeg" data-fluid-key="kw_learn_store_tabs" role="tablist">
      <button type="button" class="kw-utab ${this.tab === 'practice' ? 'on' : ''}" data-t="practice">${esc(t('learn.tab_sets'))} <span class="kw-utab-cnt">${sets.length}</span></button>
      <button type="button" class="kw-utab ${this.tab === 'overview' ? 'on' : ''}" data-t="overview">${esc(t('learn.tab_plan'))} ${dueCardsRemain ? `<span class="kw-utab-cnt">${dueCardsRemain}</span>` : ''}</button>
      <button type="button" class="kw-utab ${this.tab === 'wrong' ? 'on' : ''}" data-t="wrong">${esc(t('learn.tab_wrong'))} ${wrong.length ? `<span class="kw-utab-cnt">${wrong.length}</span>` : ''}</button>
      <button type="button" class="kw-utab ${this.tab === 'drafts' ? 'on' : ''}" data-t="drafts">${esc(t('learn.tab_drafts'))} ${drafts.length ? `<span class="kw-utab-cnt is-accent">${drafts.length}</span>` : ''}</button>
      <button type="button" class="kw-utab" id="btnLearnOpenStore" data-t="store" title="打开资料商城浏览与一键下载开放题库、竞赛题和课程讲义">${esc(t('learn.tab_store'))}</button>
     </div>
    </div>
    <div class="kw-page-topbar-right hide-on-mobile">
     <button type="button" class="btn sm ghost" id="btnOpenUnifiedCodeDeck" aria-label="${esc(t('learn.code_deck'))}" title="${esc(t('learn.code_deck'))}">${ICONS.code}<span>${esc(t('learn.code_deck'))}</span></button>
     <button type="button" class="btn sm ghost" id="btnImportMdQ">${esc(t('learn.import_q'))}</button>
     <button type="button" class="btn sm ghost" id="btnLearnGoals">${esc(t('learn.goals'))}${activeGoals.length ? ` (${activeGoals.length})` : ''}</button>
    </div>
   </div>

   <div class="scroll-page kw-learn-page" data-edge-fade="y">
    <div class="page-wrap kw-learn-wrap">
     ${(() => {
      if (!drafts.length || this.tab === 'drafts') return '';
      const nNote = drafts.filter((x) => x.kind === 'note').length;
      const nCard = drafts.filter((x) => x.kind === 'card').length;
      const nQ = drafts.filter((x) => x.kind === 'question').length;
      const nPatch = drafts.filter((x) => x.kind === 'graph_patch').length;
      const parts = [
       nNote ? `笔记 ${nNote}` : '',
       nCard ? `闪卡 ${nCard}` : '',
       nQ ? `题目 ${nQ}` : '',
       nPatch ? `图谱提案 ${nPatch}` : '',
      ].filter(Boolean);
      return `<div class="kw-draft-strip">
       <span>有 <b>${drafts.length}</b> 条 AI 生成草稿待审阅入库${parts.length ? `（${parts.join(' · ')}）` : ''}</span>
       <div class="kw-draft-strip-acts">
        <button type="button" class="btn sm ghost" id="btnOpenDraftInboxBanner">逐条审阅</button>
        <button type="button" class="btn sm" id="btnCommitAllDraftsBanner">全部批准入库</button>
       </div>
      </div>`;
     })()}

     ${this.tab === 'overview' ? this.renderOverviewHTML(plan, curCard, cards.length, cardIdx, parking, activeGoals, recs) : ''}
     ${this.tab === 'drafts' ? this.renderDraftsHTML(drafts) : ''}
     ${this.tab === 'practice' ? this.renderPracticeHTML(sets) : ''}
     ${this.tab === 'wrong' ? this.renderWrongHTML(wrong) : ''}
    </div>
   </div>
  `;
  enhanceSelects(this.root);
  this.bindEvents();
  if (effectiveDir) {
   const wrapEl = this.root.querySelector('.kw-learn-wrap');
   if (wrapEl) animateTabStageSwap(wrapEl, effectiveDir);
  }
  if (prevScrollTop > 0) {
   const nextScroller = this.root.querySelector('.scroll-page');
   if (nextScroller) nextScroller.scrollTop = prevScrollTop;
  }
 }

 renderDraftsHTML(drafts = []) {
  const validIds = new Set(drafts.map((d) => String(d.id)));
  for (const sid of Array.from(this._selectedDraftIds || [])) {
   if (!validIds.has(sid)) this._selectedDraftIds.delete(sid);
  }
  const nNote = drafts.filter((d) => d.kind === 'note').length;
  const nCard = drafts.filter((d) => d.kind === 'card').length;
  const nQ = drafts.filter((d) => d.kind === 'question').length;
  const nPatch = drafts.filter((d) => d.kind === 'graph_patch').length;
  const filter = this._draftKindFilter || 'all';
  const visible = filter === 'all' ? drafts : drafts.filter((d) => d.kind === filter);
  const selectedInVisible = visible.filter((d) => this._selectedDraftIds.has(String(d.id)));
  const allVisChecked = visible.length > 0 && selectedInVisible.length === visible.length;
  const QTYPE_LBL = { choice: '单选', multi: '多选', judge: '判断', blank: '填空', numeric: '数值', short: '简答', proof: '证明', programming: '编程' };
  const SRC_LBL = { chat_summary: '对话总结', chat_message: '单条回答', ai_review: 'AI 闪卡', ai_generate: 'AI 自动出题', classic_web: '经典题抽取', classic_recall: '经典题回忆', goal: '目标拆解', note: '笔记提取', graph: '知识网', graph_curator: 'AI 图谱整理', media: '网课伴学', media_note: '网课笔记', media_quiz: '网课随堂题', pack: '学习包', tool_outline: '提纲工具' };

  return `
   <div class="card" style="padding:16px">
    <div class="row-between" style="margin-bottom:12px;flex-wrap:wrap;gap:10px">
     <div>
      <b style="font-size:15.5px">待审草稿箱 (${drafts.length})</b>
      <div class="tiny" style="margin-top:3px">AI 生成内容先暂存于此，确认后入库。</div>
     </div>
     ${
      drafts.length
       ? `<div class="kw-draft-batch-acts">
           <label class="tiny" style="display:inline-flex;align-items:center;gap:5px;cursor:pointer">
            <input type="checkbox" id="chkDraftSelectAll" ${allVisChecked ? 'checked' : ''}>
            <span>全选 (${selectedInVisible.length}/${visible.length})</span>
           </label>
           ${
            selectedInVisible.length
             ? `<button type="button" class="btn sm primary" id="btnDraftCommitSelected">批量批准 (${selectedInVisible.length})</button>
                <button type="button" class="btn sm ghost danger" id="btnDraftDiscardSelected">批量丢弃 (${selectedInVisible.length})</button>`
             : ''
           }
           <button type="button" class="btn sm primary" id="btnDraftCommitAll">全部批准入库 (${drafts.length})</button>
          </div>`
       : ''
     }
    </div>
    <div class="kw-draft-filter-bar" id="draftKindFilterBar">
     <button type="button" class="btn sm ${filter === 'all' ? 'on' : 'ghost'}" data-draft-filter="all">全部 (${drafts.length})</button>
     <button type="button" class="btn sm ${filter === 'note' ? 'on' : 'ghost'}" data-draft-filter="note">笔记 (${nNote})</button>
     <button type="button" class="btn sm ${filter === 'card' ? 'on' : 'ghost'}" data-draft-filter="card">闪卡 (${nCard})</button>
     <button type="button" class="btn sm ${filter === 'question' ? 'on' : 'ghost'}" data-draft-filter="question">题目 (${nQ})</button>
     ${nPatch > 0 || filter === 'graph_patch' ? `<button type="button" class="btn sm ${filter === 'graph_patch' ? 'on' : 'ghost'}" data-draft-filter="graph_patch">图谱提案 (${nPatch})</button>` : ''}
    </div>
    ${
     visible.length
      ? `<div style="display:grid;gap:12px">
         ${visible
          .map((d) => {
           const pl = d.payload || {};
           const idStr = String(d.id);
           const checked = this._selectedDraftIds.has(idStr);
           const srcTag = SRC_LBL[d.source_type] || d.source_type || '';
           const cleanSrcRef = String(d.source_label || '').trim() || (/^media:ml_/i.test(String(d.source_ref || '')) ? '' : String(d.source_ref || '').slice(0, 22));
           const srcDisplay = d.source_label
            ? String(d.source_label)
            : srcTag
            ? `${srcTag}${cleanSrcRef ? ` · ${cleanSrcRef}` : ''}`
            : cleanSrcRef;
           const srcBtn =
            d.source_ref || srcTag || d.source_label
             ? `<button type="button" class="chip" style="cursor:pointer" data-draft-src-type="${esc(d.source_type || '')}" data-draft-src-ref="${esc(d.source_ref || '')}">来源：${esc(srcDisplay)} →</button>`
             : '';

           if (d.kind === 'graph_patch') {
            const ops = Array.isArray(pl.ops) ? pl.ops : [];
            const OP_LBL = {
             merge_concept: '合并重复标签',
             add_edge: '建立逻辑连边',
             delete_edge: '移除冗余连边',
             rename_concept: '规范概念命名',
             update_summary: '补全概念摘要',
            };
            const opsHtml = ops.length
             ? ops
                .map((op) => {
                 const lbl = OP_LBL[op.op] || op.op || '变更';
                 const detail =
                  op.op === 'merge_concept'
                   ? `${op.source_name || op.source_id || ''} → ${op.target_name || op.target_id || ''}`
                   : op.op === 'add_edge' || op.op === 'delete_edge'
                    ? `${op.from_name || op.from_id || ''} → ${op.to_name || op.to_id || ''}${op.relation ? ` (${op.relation})` : ''}`
                    : op.op === 'rename_concept'
                     ? `${op.old_name || op.concept_id || ''} → ${op.new_name || ''}`
                     : `${op.name || op.concept_id || ''}`;
                 const reason = op.reason ? ` · ${op.reason}` : '';
                 return `<div class="tiny" style="padding:5px 8px;border:1px solid var(--border);border-radius:var(--radius-sm);background:var(--bg-soft)"><b>${esc(lbl)}</b>：${esc(detail)}${esc(reason)}</div>`;
                })
                .join('')
             : '<div class="tiny">此提案无可执行变更。</div>';
            return `<div class="card kw-draft-card is-graph-patch" data-draft-card="${esc(idStr)}" data-draft-kind="graph_patch">
             <div class="row-between" style="flex-wrap:wrap;gap:8px">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
               <input type="checkbox" data-draft-sel="${esc(idStr)}" ${checked ? 'checked' : ''} aria-label="选择此草稿">
               <span class="chip accent">图谱整理提案</span>
               <span class="chip">${ops.length} 项变更</span>
               ${srcBtn}
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
               <button type="button" class="btn sm" data-draft-commit="${esc(idStr)}">批准并应用到图谱</button>
               <button type="button" class="btn sm ghost danger" data-draft-del="${esc(idStr)}">丢弃</button>
              </div>
             </div>
             <div style="font-weight:600;margin-top:6px">${esc(d.title || pl.summary || '知识网局域整理提案')}</div>
             <div style="display:grid;gap:6px;margin-top:6px">${opsHtml}</div>
            </div>`;
           }

           if (d.kind === 'note') {
            const rawStyle = String(pl.style_id || pl.style || 'deep_logic').replace(/^style:/, '');
            const curStyleMeta = NOTE_DRAFT_STYLES.find((s) => s.id === rawStyle) || {
             id: rawStyle,
             label: pl.style_name || rawStyle,
            };
            const isDeep = rawStyle === 'deep_logic';
            const isOutline = rawStyle === 'outline';
            const isOnepage = rawStyle === 'onepage';
            const isOtherStyle = !isDeep && !isOutline && !isOnepage;
            const bodyTxt = String(pl.body || '');
            const titleTxt = String(pl.title || d.title || '学习笔记');
            const folderTxt = String(pl.folder || pl.subject || '学习笔记');
            return `<div class="card kw-draft-card is-note" data-draft-card="${esc(idStr)}" data-draft-kind="note">
             <div class="row-between" style="flex-wrap:wrap;gap:8px">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
               <input type="checkbox" data-draft-sel="${esc(idStr)}" ${checked ? 'checked' : ''} aria-label="选择此草稿">
               <span class="chip accent">笔记草稿</span>
               <span class="chip ${isDeep ? 'ok' : ''}" data-draft-style-chip="${esc(idStr)}">${esc(curStyleMeta.label)}</span>
               ${Array.isArray(pl.cards) && pl.cards.length ? `<span class="chip">附带 ${pl.cards.length} 张随文闪卡</span>` : ''}
               ${srcBtn}
              </div>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
               <div class="seg kw-draft-style-seg" role="group" aria-label="切换笔记体裁">
                <button type="button" class="${isDeep ? 'on' : ''}" data-draft-restyle="${esc(idStr)}" data-style="deep_logic">深度逻辑推导</button>
                <button type="button" class="${isOutline ? 'on' : ''}" data-draft-restyle="${esc(idStr)}" data-style="outline">简明大纲</button>
                <button type="button" class="${isOnepage ? 'on' : ''}" data-draft-restyle="${esc(idStr)}" data-style="onepage">一页纸速记</button>
               </div>
               <button type="button" class="btn sm ghost ${isOtherStyle ? 'on' : ''}" data-draft-style-more="${esc(idStr)}" data-cur-style="${esc(rawStyle)}" title="选择康奈尔笔记、原子卡片、问答式等完整体裁"><span>${esc(isOtherStyle ? curStyleMeta.label : '更多体裁')}</span>${CHEV_SVG}</button>
               <button type="button" class="btn sm ghost" data-draft-save="${esc(idStr)}">保存修改</button>
               <button type="button" class="btn sm ghost" data-draft-modal="${esc(idStr)}">知识网关联</button>
               <button type="button" class="btn sm" data-draft-commit="${esc(idStr)}">批准入库</button>
               <button type="button" class="btn sm ghost danger" data-draft-del="${esc(idStr)}">丢弃</button>
              </div>
             </div>
             <div class="kw-draft-note-meta">
              <input class="input" data-draft-edit-title="${esc(idStr)}" value="${esc(titleTxt)}" placeholder="笔记标题" style="flex:1;min-width:160px">
              <input class="input" data-draft-edit-folder="${esc(idStr)}" value="${esc(folderTxt)}" placeholder="目标文件夹" style="width:150px">
             </div>
             <div class="kw-draft-note-grid">
              <div style="min-width:0">
               <div class="tiny" style="margin-bottom:4px">Markdown 正文（可直接编辑，支持 LaTeX 与 [[双链]]）</div>
               <textarea class="textarea mono" rows="8" data-draft-edit-body="${esc(idStr)}">${esc(bodyTxt)}</textarea>
              </div>
              <div style="min-width:0">
               <div class="tiny" style="margin-bottom:4px">实时渲染预览</div>
               <div class="card prose kw-draft-preview-pane" data-draft-preview="${esc(idStr)}">${renderMarkdown(bodyTxt)}</div>
              </div>
             </div>
            </div>`;
           }

           const isCard = d.kind === 'card';
           const qTxt = isCard ? pl.front || d.title : pl.stem || d.title;
           const aTxt = String(isCard ? pl.back || '' : pl.answer || '').trim();
           const expTxt = String(pl.explanation || '').trim();
           const optsArr = Array.isArray(pl.options) ? pl.options : [];
           const qtypeChip = !isCard && pl.qtype ? `<span class="chip">${esc(QTYPE_LBL[pl.qtype] || pl.qtype)}</span>` : '';
           return `<div class="card kw-draft-card ${isCard ? 'is-card' : 'is-question'}" data-draft-card="${esc(idStr)}" data-draft-kind="${esc(d.kind)}">
            <div class="row-between" style="flex-wrap:wrap;gap:6px">
             <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <input type="checkbox" data-draft-sel="${esc(idStr)}" ${checked ? 'checked' : ''} aria-label="选择此草稿">
              <span class="chip ${isCard ? 'accent' : 'ok'}">${isCard ? '复习闪卡草稿' : '练习题草稿'}</span>
              ${qtypeChip}
              ${!aTxt ? `<span class="chip warn">答案待补充（未编造）</span>` : ''}
              ${srcBtn}
             </div>
             <div style="display:flex;gap:6px;flex-wrap:wrap">
              <button type="button" class="btn sm ghost" data-draft-save="${esc(idStr)}">保存修改</button>
              <button type="button" class="btn sm" data-draft-commit="${esc(idStr)}">批准入库</button>
              <button type="button" class="btn sm ghost danger" data-draft-del="${esc(idStr)}">丢弃</button>
             </div>
            </div>
            <div>
             <div class="tiny" style="margin-bottom:3px">${isCard ? '卡片正面提问（可编辑）' : '题目题干（可编辑）'}</div>
             <textarea class="textarea" rows="2" data-draft-edit-q="${esc(idStr)}">${esc(qTxt || '')}</textarea>
            </div>
            ${
             !isCard && (optsArr.length || pl.qtype === 'choice' || pl.qtype === 'multi')
              ? `<div>
                  <div class="tiny" style="margin-bottom:3px">选项（每行一个，可编辑）</div>
                  <textarea class="textarea" rows="3" data-draft-edit-opts="${esc(idStr)}">${esc(optsArr.join('\n'))}</textarea>
                 </div>`
              : ''
            }
            <div>
             <div class="tiny" style="margin-bottom:3px">${isCard ? '卡片背面解答（可补充或修改）' : '参考答案（留空则保持待补充）'}</div>
             <textarea class="textarea" rows="2" data-draft-edit-a="${esc(idStr)}" placeholder="暂无标准答案，可在此手动补充…">${esc(aTxt)}</textarea>
            </div>
            ${
             !isCard
              ? `<div>
                  <div class="tiny" style="margin-bottom:3px">核对解析（可编辑）</div>
                  <textarea class="textarea" rows="2" data-draft-edit-exp="${esc(idStr)}" placeholder="补充解析思路或易错边界…">${esc(expTxt)}</textarea>
                 </div>`
              : ''
            }
           </div>`;
          })
          .join('')}
        </div>`
      : `<div class="empty-state" style="padding:36px 16px">${
         drafts.length
          ? '当前分类下暂无待审草稿，切换上方分类可查看其他待审内容。'
          : '草稿箱已经清空。你在对话总结、单条回答转存、AI 闪卡提炼或 AI 出题中生成的内容，都会先暂存在这里等你审阅确认。'
        }</div>`
    }
   </div>
  `;
 }

 renderOverviewHTML(plan, curCard, totalCards, cardIdx, parking, goals, recs) {
  const setsCnt = (this.data?.sets || []).length;
  const wrongCnt = (this.data?.wrong || []).length;
  const draftsCnt = (this.data?.drafts || []).length;
  const doneCnt = Number(plan.progress?.done || 0);
  const totBlocks = Number(plan.progress?.total || (plan.blocks || []).length || 0);
  const scheduledMins =
   Number(plan.progress?.minutes_total ?? 0) ||
   (plan.blocks || []).reduce((acc, b) => acc + Number(b?.minutes || 0), 0);
  const budgetMins = Number(plan.total_minutes || 0);
  const displayPlanMins = scheduledMins > 0 ? scheduledMins : budgetMins;

  return `
   <div class="kw-overview-cols">
    <div class="kw-overview-col">
     <div class="card">
      <div class="row-between" style="margin-bottom:10px;gap:8px;flex-wrap:wrap">
       <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <b>今日编排计划 (${displayPlanMins} 分钟)</b>
        ${budgetMins > 0 && scheduledMins > 0 && budgetMins !== scheduledMins ? `<span class="tiny">日预算 ${budgetMins} 分钟</span>` : ''}
        ${totBlocks ? `<span class="chip">${doneCnt}/${totBlocks} 已完成</span>` : ''}
       </div>
       <button type="button" class="btn sm ghost" id="btnRegenPlan">重新编排</button>
      </div>
      ${
       (plan.blocks || []).length
        ? (plan.blocks || [])
           .map(
            (b, idx) => `<div class="row-between" style="padding:10px 0;border-bottom:1px solid var(--line);gap:8px;align-items:flex-start">
             <label style="display:flex;align-items:flex-start;gap:10px;cursor:pointer;min-width:0;flex:1">
              <input type="checkbox" data-plan-idx="${idx}" ${b.done ? 'checked' : ''} style="margin-top:4px;flex:none">
              <div style="min-width:0;flex:1">
               <div style="font-weight:500;overflow-wrap:anywhere;word-break:break-word;${b.done ? 'text-decoration:line-through;color:var(--ink-3)' : ''}">${renderInlineMath(b.title)}</div>
               <div class="tiny" style="overflow-wrap:anywhere;word-break:break-word;line-height:1.45">${renderInlineMath(String(b.detail || '').replace(/FSRS\s*到期/gi, '到点该复习了').replace(/[【】「」『』〔〕]/g, '').replace(/[:：]{2,}/g, '：'))}</div>
              </div>
             </label>
             <span class="mono tiny" style="flex:none">${b.minutes}′</span>
            </div>`
           )
           .join('')
        : `<div class="empty-state" style="padding:20px 10px">尚未生成今日任务块，制定学习目标后将自动按每日时长编排。</div>`
      }
      ${
       goals.length
        ? `<div class="row-between tiny" style="margin-top:12px;flex-wrap:wrap;gap:6px">
           <span style="min-width:0;flex:1 1 180px;overflow-wrap:anywhere;word-break:break-word">当前目标：<b>${esc(goals[0].title)}</b> · 截止 ${esc(goals[0].target_date || '长期')}</span>
           <button type="button" class="btn sm ghost" id="btnCardEditGoal" style="flex:none">修改目标 →</button>
          </div>`
        : `<div class="row-between tiny" style="margin-top:12px">
           <span>尚未设定学习目标</span>
           <button type="button" class="btn sm primary" id="btnCardEditGoal">+ 制定学习目标</button>
          </div>`
      }
     </div>

     <div class="card">
      <div class="row-between" style="margin-bottom:8px">
       <b>稍后待学清单 (${parking.length})</b>
       <span class="tiny">暂存支线进阶概念</span>
      </div>
      ${
       parking.length
        ? parking
          .map(
           (pk) => `<div class="row-between" style="padding:7px 0;border-bottom:1px dashed var(--line)">
           <div><b>${renderInlineMath(pk.name)}</b> <span class="tiny">${renderInlineMath(pk.reason || '')}</span></div>
           <div style="display:flex;gap:6px">
            <button type="button" class="btn sm ghost" data-learn-pk="${esc(pk.name)}">现在学</button>
            <button type="button" class="btn sm ghost" data-done-pk="${pk.id}">完成</button>
           </div>
          </div>`
          )
          .join('')
        : `<div class="tiny" style="line-height:1.5">暂存支线概念，稍后专注攻克。</div>`
      }
     </div>
    </div>

    <div class="kw-overview-col kw-overview-col-flash">
     <div class="card">
      <div class="row-between" style="margin-bottom:12px;gap:8px;flex-wrap:wrap">
       <b>间隔复习记忆卡</b>
       <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
        <button type="button" class="btn sm ghost" id="btnOverviewAiFlash">AI 提炼新闪卡</button>
        <span class="chip ${curCard ? 'warn' : 'ok'}">${curCard ? `待复习 ${Math.min(cardIdx + 1, totalCards)} / ${totalCards}${curCard._requeued ? ' · 重练' : ''}` : '今日已清零'}</span>
       </div>
      </div>
      ${
       curCard
        ? `
       <div class="flash-stage" id="flashStage">
        <div class="flash-inner" id="flashInner">
         <div class="flash-face front">
          <div class="tiny mono" style="margin-bottom:8px">正面 · 点击翻面看答案</div>
          <div class="prose">${renderMarkdown(curCard.front || '')}</div>
         </div>
         <div class="flash-face back">
          <div class="tiny mono" style="margin-bottom:8px">背面 · 答案</div>
          <div class="prose">${renderMarkdown(curCard.back || '')}</div>
         </div>
        </div>
       </div>
       <div style="display:flex;justify-content:center;gap:8px;margin-top:12px;flex-wrap:wrap;align-items:center">
        <button type="button" class="btn sm" data-rate="1">没想起来</button>
        <button type="button" class="btn sm" data-rate="2">有点吃力</button>
        <button type="button" class="btn sm primary" data-rate="3">记住了</button>
        <button type="button" class="btn sm" data-rate="4">很熟练</button>
        <button type="button" class="btn sm ghost" data-card-tutor="1" data-card-front="${esc(curCard.front || '')}" data-card-back="${esc(curCard.back || '')}" title="结合这张记忆卡让 AI 用追问与反例带你彻底吃透">AI 带练 →</button>
       </div>
      `
        : `
       <div class="kw-flash-zero-box">
        <div class="kw-flash-zero-stats">
         <div><span class="tiny">我的题集</span><b>${setsCnt} 套</b></div>
         <div><span class="tiny">待克错题</span><b>${wrongCnt} 道</b></div>
         <div><span class="tiny">待审草稿</span><b>${draftsCnt} 条</b></div>
        </div>
        <div class="row-between" style="gap:8px;flex-wrap:wrap;padding-top:10px;border-top:1px solid var(--line)">
         <span class="tiny">到期记忆卡已全部完成复习</span>
         <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="btn sm" id="btnOverviewGoPractice">去题库练习 →</button>
         </div>
        </div>
       </div>
      `
      }
     </div>

     <div class="card">
      <div class="row-between" style="margin-bottom:10px">
       <b>学习建议</b>
      </div>
      ${
       (recs || []).length
        ? recs
          .slice(0, 6)
          .map((r) => {
           const rawTxt = String(r.title || r.reason || JSON.stringify(r)).replace(/[【】「」『』〔〕]/g, '').replace(/^新关联[：:]\s*/, '').trim();
           const badgeLbl = r.kind_label || { gap: '补基础', insight: '串联启发', review: '温故复习', wrong: '错题巩固', parking: '暂存待学', next: '下一步' }[r.kind] || '建议';
           return `<button type="button" class="kw-overview-rec-row" data-learn-rec="${esc(rawTxt)}">
            <span class="chip ${r.kind === 'insight' ? 'idea' : r.kind === 'gap' ? 'warn' : ''}">${esc(badgeLbl)}</span>
            <span class="kw-overview-rec-txt">${renderInlineMath(rawTxt)}</span>
            <span class="tiny" style="color:var(--ink-3);flex:none">→</span>
           </button>`;
          })
          .join('')
        : `<div class="tiny">${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '当前前置基础稳固，可继续按上方今日计划推进主线概念。' : '当前前置基础稳固，可继续按左侧今日计划推进主线概念。'}</div>`
      }
     </div>
    </div>
   </div>
  `;
 }

 _collectSuggestedTopics() {
  const out = [];
  const push = (t) => {
   let clean = String(t || '').trim();
   clean = clean.replace(/^(?:学习新概念|温故复习|复习|补短板|专攻|精学|今日主线|重做|复盘|攻克|巩固|学习|串联|请用分步带学梳理|我正在学习)[：:\s·-]+/u, '').trim();
   if (!clean || clean.length < 2 || clean.length > 20) return;
   if (/^(?:新对话|练习|刷题|完成|到期|复习卡|重做|复盘|待复习|前置|\d+\s*[道张题项个])/.test(clean)) return;
   if (/(?:学习计划|到期卡|道错题|张闪卡|\d+\s*道题)/.test(clean)) return;
   if (!out.includes(clean)) out.push(clean);
  };
  (this.data?.plan?.blocks || []).forEach((b) => push(b.concept || b.title));
  (this.data?.goals || [])
   .filter((g) => g.status !== 'paused')
   .forEach((g) => {
    push(g.subject);
    (g.concepts || []).slice(0, 4).forEach((c) => push(typeof c === 'string' ? c : c?.title || c?.name));
   });
  (this.app?.chat?.sessions || []).slice(0, 8).forEach((s) => {
   push(s?.topic);
   push(s?.title);
  });
  (this.app?.userTracks || []).forEach((t) => push(t));
  if (!out.length) {
   const uiLang = getUiLang();
   const starters = uiLang === 'en'
    ? ['Ideal Gas Law', 'Calculus & Series', 'Data Structures', 'Circuit Analysis']
    : uiLang === 'ja'
    ? ['理想気体の状態方程式', '微積分と級数', 'データ構造とアルゴリズム', '電気回路の基礎']
    : ['数据结构基础', '二叉树与图遍历', 'STM32 中断与外设', 'SQL 联合查询'];
   starters.forEach(push);
  }
  return out.slice(0, 5);
 }

 _commitLocalDraftItem(d, edits = null) {
  if (!d) return;
  const pl = { ...(d.payload || {}), ...(edits?.payload || {}) };
  if (d.kind === 'question') {
   const setName = String(pl.set_name || d.source_label || '手机 AI 练习题集').trim();
   upsertLocalQuestionSet({
    name: setName,
    source: d.source_type || 'ai_direct',
    questions: [
     {
      stem: pl.stem || d.title || '',
      qtype: pl.qtype || (Array.isArray(pl.options) && pl.options.length ? 'choice' : 'short'),
      options: Array.isArray(pl.options) ? pl.options : [],
      answer: pl.answer ?? '',
      explanation: pl.explanation || '',
      concepts: Array.isArray(pl.concepts) ? pl.concepts : (pl.concept ? [pl.concept] : []),
      difficulty: pl.difficulty ?? 0.5,
      source: pl.origin || d.source_type || 'ai_direct',
     },
    ],
   });
  } else if (d.kind === 'card') {
   addLocalFlashcards([
    {
     kind: 'concept',
     ref_id: d.source_ref || 'draft',
     front: pl.front || d.title || '复习卡',
     back: pl.back || '（待补充）',
    },
   ]);
  } else if (d.kind === 'note') {
   upsertLocalNote({
    title: edits?.title || pl.title || d.title || '学习笔记',
    folder: pl.folder || pl.subject || '',
    content: pl.body || pl.content || '',
   });
   window.dispatchEvent(new CustomEvent('kw:notes-changed'));
  } else if (d.kind === 'graph_patch' && Array.isArray(pl.ops) && pl.ops.length) {
   api.post('/api/graph/patches/apply', { ops: pl.ops }).catch(() => {});
  }
 }

 async _gradeQuestionLocallyOrAi(q, ans, reasoning = '') {
  const ruleRes = gradeLocalRuleQuestion(q, ans);
  let correct = ruleRes.correct;
  let score = ruleRes.score;
  let feedback = ruleRes.feedback;
  let cause = ruleRes.cause;
  let causeReason = '';
  const expected = ruleRes.expected || String(q?.answer || '');
  if (!ruleRes.decided) {
   if (hasDirectModels()) {
    try {
     const { json } = await completeDirectJsonTurn({
      systemPrompt: '你是耐心严谨的阅卷老师，只输出合法 JSON。',
      userPrompt: `请根据参考答案评判学生作答，只输出 JSON：{"score":0到1小数,"correct":true或false,"feedback":"1-2句直白反馈","cause":"概念不清|方法不会|计算失误|审题错误|粗心"}\n\n题型：${q?.qtype || 'short'}\n题目：${q?.stem || ''}\n参考答案：${expected}\n学生答案：${ans}${reasoning ? `\n学生思路：${reasoning}` : ''}`,
      maxTokens: 600,
     });
     if (json && typeof json === 'object') {
      correct = Boolean(json.correct ?? Number(json.score || 0) >= 0.6);
      score = Number(json.score ?? (correct ? 1 : 0));
      feedback = String(json.feedback || (correct ? '思路与核心要点正确' : '答案尚有偏差，请对照解析复核'));
      cause = correct ? '' : String(json.cause || '概念不清');
      causeReason = correct ? '' : feedback;
     }
    } catch {}
   }
   if (!feedback) {
    feedback = expected ? `已记录作答，请对照标准答案（${expected}）与下方解析自检。` : '已记录作答，请对照下方解析自检。';
   }
  }
  recordLocalGradeOutcome({
   question: q,
   answer: ans,
   reasoning,
   correct,
   cause,
   reason: causeReason || feedback,
   expected,
  });
  return {
   correct,
   score,
   expected,
   feedback,
   explanation: q?.explanation || '',
   cause: correct ? '' : cause || '概念不清',
   cause_reason: causeReason,
   concept_updates: [],
  };
 }

 _askAiAboutPracticeCode({ language, code, lastResult, questionContext }) {
  const outSummary = lastResult
   ? `\n\n沙箱运行结果（${lastResult.ok ? '通过' : '未通过'} · ${lastResult.stage || ''}）：\n${
     lastResult.stderr ? `报错信息：\n\`\`\`\n${lastResult.stderr}\n\`\`\`` : `标准输出：\n\`\`\`\n${lastResult.stdout || '(无输出)'}\n\`\`\``
    }`
   : '';
  const msg = `我正在练习下面这道代码相关题目，请帮我检查我的 ${language.toUpperCase()} 试运行代码（指出关键问题或边界漏洞，引导我修改，先不要直接剧透整道题的最终答案）：\n\n题目内容：\n${String(
   questionContext || ''
  ).slice(0, 600)}\n\n我当前写的代码：\n\`\`\`${language}\n${code}\n\`\`\`${outSummary}`;
  this.app.switchView?.('chat');
  this.app.chat?.createNewSession('tutor', msg, `代码练习诊断 · ${language.toUpperCase()}`);
 }

 renderPracticeHTML(sets) {
  const banks = this.data?.banks || [];
  const notInstalledCount = banks.filter((b) => !b.installed).length;
  const topics = this._collectSuggestedTopics();
  const cleanLast = String(this._lastPracticeTopic || '').replace(/^(?:学习新概念|温故复习|复习|重做|复盘)[：:\s·-]+/u, '').trim();
  const validLast = cleanLast && !/^(?:\d+\s*[道张题]|道错题|重做)/.test(cleanLast) && !/(?:道错题|张闪卡|到期卡)/.test(cleanLast) ? cleanLast : '';
  const defaultTopic = validLast;

  const isMobLearn = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
  const completelyEmptySidebar = !sets.length && !banks.length;

  return `
   <div class="kw-learn-workbench">
    <aside class="kw-learn-sidebar ${completelyEmptySidebar ? 'hide-on-mobile' : ''}" data-edge-fade="y">
     <div class="kw-lside-section ${!sets.length ? 'hide-on-mobile' : ''}">
      <div class="kw-lside-hd">
       <span>${esc(t('learn.my_sets'))}</span>
       <span class="kw-lside-cnt">${sets.length}</span>
      </div>
      ${
       sets.length
        ? `<div class="kw-lside-list" data-edge-fade="y">
            ${sets
             .map((s) => {
              const cnt = Number(s.question_count ?? s.count ?? 0);
              const isAct = String(this.activeSetId) === String(s.id);
              const num = String(sets.indexOf(s) + 1).padStart(2, '0');
              return `<button type="button" class="kw-lside-item kw-num-row ${isAct ? 'active' : ''}" data-open-set="${esc(s.id)}" title="${esc(s.name)}">
               <span class="kw-num-dash" aria-hidden="true"></span>
               <span class="kw-num-idx kw-num">${num}</span>
               <span class="kw-lside-name">${esc(s.name)}</span>
               <span class="kw-lside-badge kw-num ${cnt === 0 ? 'is-zero' : ''}">${cnt}</span>
              </button>`;
             })
             .join('')}
           </div>`
        : `<div class="kw-lside-empty">
            <span>${esc(t('learn.empty_sets'))}</span>
            ${notInstalledCount ? `<button type="button" class="btn sm" id="btnEmptyStarterPack">导入官方基础题库</button>` : ''}
            ${!banks.length ? `<button type="button" class="btn sm ghost" id="btnSidebarGoStore" style="width:100%;justify-content:center">${ICONS.archive}<span>资料商城 →</span></button>` : ''}
           </div>`
      }
     </div>

     ${
      banks.length
       ? `<details class="kw-lside-section kw-lside-banks-fold" ${!isMobLearn ? 'open' : ''}>
           <summary class="kw-lside-hd">
            <span>${esc(t('learn.official_banks'))}</span>
            ${notInstalledCount ? `<button type="button" class="kw-lside-link" id="btnInstallAllBanks">${esc(t('learn.install_all'))}</button>` : `<span class="kw-lside-cnt">${esc(t('learn.ready'))}</span>`}
           </summary>
           <div class="kw-lside-list" data-edge-fade="y">
            ${banks
             .map(
              (b) => `<div class="kw-lside-bank" title="${esc(b.description || b.title)}">
               <div class="kw-lside-bank-info">
                <span class="kw-lside-name">${esc(String(b.title || '').replace(/基础题库|核心题库|题库$/g, '').trim() || b.title)}</span>
                <span class="tiny mono">${b.question_count} 题</span>
               </div>
               ${
                b.installed && b.set_id
                 ? `<button type="button" class="kw-lside-act" data-open-set="${esc(b.set_id)}">练习</button>`
                 : `<button type="button" class="kw-lside-act is-add" data-install-bank="${esc(b.id)}">导入</button>`
               }
              </div>`
             )
             .join('')}
           </div>
           <button type="button" class="btn sm ghost" id="btnSidebarGoStore" style="width:100%;margin-top:8px;justify-content:center">${ICONS.archive}<span>资料商城 →</span></button>
          </details>`
       : sets.length
         ? `<div class="kw-lside-section">
             <button type="button" class="btn sm ghost" id="btnSidebarGoStore" style="width:100%;justify-content:center">${ICONS.archive}<span>资料商城 →</span></button>
            </div>`
         : ''
     }
    </aside>

    <section class="kw-learn-main">
     <div class="kw-cmd-gen-bar">
      <div class="kw-cmd-gen-row">
       <input class="input kw-cmd-gen-inp" id="practiceTopicInp" value="${esc(defaultTopic)}" placeholder="${esc(t('learn.topic_ph'))}">
       <select class="select" id="practiceTopicCount" style="width:80px" aria-label="生成题量">
        <option value="3">3 题</option>
        <option value="4" selected>4 题</option>
        <option value="6">6 题</option>
       </select>
       <button type="button" class="btn sm" id="btnClassicQ">${esc(t('learn.search_classic'))}</button>
       <button type="button" class="btn sm primary" id="btnAiGenQ">${esc(t('learn.ai_gen'))}</button>
      </div>
      ${
       topics.length
        ? `<div class="kw-cmd-topics">
            <span class="tiny">推荐主题</span>
            ${topics
             .map((t) => `<button type="button" class="kw-topic-pill" data-fill-practice-topic="${esc(t)}">${esc(t)}</button>`)
             .join('')}
           </div>`
        : ''
      }
     </div>

     <div class="kw-question-arena" id="questionArena">
      <div class="kw-arena-empty">
       <div class="muted">${sets.length ? (isMobLearn ? '点选下方题集，或在上方输入主题出题' : '选择左侧题集，或在上方输入主题出题') : '输入任意主题出题，或从资料商城导入开放题库'}</div>
       ${
        !sets.length
         ? `<div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:4px">
             ${notInstalledCount ? `<button type="button" class="btn sm" id="btnArenaStarterPack">导入官方基础题库</button>` : ''}
             <button type="button" class="btn sm ghost" id="btnArenaGoStore">${ICONS.archive}<span>浏览资料商城 →</span></button>
            </div>`
         : ''
       }
      </div>
     </div>
    </section>
   </div>
  `;
 }

 renderWrongHTML(wrong) {
  return `
   <div class="card">
    <div class="row-between" style="margin-bottom:12px">
     <b>${esc(t('learn.wrong_title'))}</b>
    </div>
    ${
     wrong.length
      ? wrong
        .map((w) => {
         let anaObj = {};
         if (w.analysis && typeof w.analysis === 'object') {
          anaObj = w.analysis;
         } else if (typeof w.analysis === 'string' && w.analysis.trim().startsWith('{')) {
          try {
           anaObj = JSON.parse(w.analysis);
          } catch {}
         }
         const diagReason = String(w.reason || anaObj.reason || anaObj.analysis || '').trim();
         const lastGiven = String(w.last_given_text || w.last_given || anaObj.last_given_text || anaObj.last_given || '').trim();
         const expText = String(w.expected_text || anaObj.expected_text || '').trim();
         const stuReasoning = String(w.student_reasoning || anaObj.student_reasoning || '').trim();
         const hasSavedDiag = Boolean(diagReason || lastGiven || stuReasoning);
         return `<div class="kw-wrong-card-item">
          <div class="row-between" style="gap:6px;flex-wrap:wrap">
           <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
            <span class="chip err">${esc(w.cause || '还没标错因')}</span>
            <span class="tiny mono">累计错 ${w.count || 1} 次 · 连对 ${w.streak || 0}/3</span>
           </div>
          </div>
          <div class="prose" style="margin-top:8px">${renderMarkdown(w.question?.stem || w.stem || '')}</div>
          ${
           hasSavedDiag
            ? `<div class="kw-wrong-diag-box">
                ${
                 lastGiven || expText || stuReasoning
                  ? `<div class="kw-wrong-diag-meta">
                      ${lastGiven ? `<span><b>上次作答：</b>${renderInlineMath(lastGiven)}</span>` : ''}
                      ${expText ? `<span><b>标准答案：</b>${renderInlineMath(expText)}</span>` : ''}
                      ${stuReasoning ? `<span><b>当时思路：</b>${esc(stuReasoning)}</span>` : ''}
                     </div>`
                  : ''
                }
                ${diagReason ? `<div><b>错因诊断：</b>${renderInlineMath(diagReason)}</div>` : ''}
               </div>`
            : ''
          }
          <div class="kw-wrong-card-acts">
           <button type="button" class="btn sm ghost" data-analyze-w="${w.question_id}">错因诊断</button>
           <button type="button" class="btn sm" data-redo-w="${w.question_id}">再做一遍</button>
          </div>
          <div id="wana-${w.question_id}"></div>
         </div>`;
        })
        .join('')
      : `<div class="muted" style="padding:30px;text-align:center">${esc(t('learn.empty_wrong'))}</div>`
    }
   </div>
  `;
 }

 bindEvents() {
  const openGoals = () =>
   openGoalPlannerModal(this.app, async () => {
    await this.show();
    await this.app.refreshDaily?.(true);
   });
  this.root.querySelector('#btnLearnGoals')?.addEventListener('click', openGoals);
  this.root.querySelector('#btnMobLearnMore')?.addEventListener('click', (e) => {
   openPopover(
    e.currentTarget,
    [
     { value: 'store', icon: ICONS.archive, label: '浏览资料商城', sub: '下载开放题库、讲义与练习册' },
     { value: 'import', icon: ICONS.plus, label: t('learn.import_q'), sub: '从 Markdown 或粘贴题目导入题库' },
     { value: 'code', icon: ICONS.code, label: t('learn.code_deck'), sub: '打开代码练习运行与 AI 诊断面板' },
     { value: 'goals', icon: ICONS.target, label: t('learn.goals'), sub: '制定或修改多任务学习目标' },
    ],
    null,
    (act) => {
     if (act === 'store') goFullStore(e);
     else if (act === 'import') this.root.querySelector('#btnImportMdQ')?.click();
     else if (act === 'code') this.root.querySelector('#btnOpenUnifiedCodeDeck')?.click();
     else if (act === 'goals') openGoals();
    },
    { headerTitle: '练习工具', width: 256 }
   );
  });
  const goFullStore = (e, { fromSiblingTab = false } = {}) => {
   if (fromSiblingTab && this.app.store) {
    this.app.store._pendingTabDir = 1;
   }
   this.app.switchView?.('store', { fullView: true, tab: 'all', returnView: 'learn' }, e, fromSiblingTab ? { fast: true } : {});
  };
  this.root.querySelector('#btnSidebarGoStore')?.addEventListener('click', (e) => goFullStore(e));
  this.root.querySelector('#btnArenaGoStore')?.addEventListener('click', (e) => goFullStore(e));
  this.root.querySelector('#btnCardEditGoal')?.addEventListener('click', openGoals);

  const LEARN_TAB_ORDER = ['practice', 'overview', 'wrong', 'drafts', 'store'];
  this.root.querySelector('#learnTabSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-t]');
   if (!b) return;
   const nextTab = b.dataset.t;
   if (nextTab === 'store') {
    goFullStore(e, { fromSiblingTab: true });
    return;
   }
   if (nextTab === this.tab) return;
   const prevIdx = LEARN_TAB_ORDER.indexOf(this.tab);
   const nextIdx = LEARN_TAB_ORDER.indexOf(nextTab);
   const dir = prevIdx >= 0 && nextIdx >= 0 ? (nextIdx > prevIdx ? 1 : -1) : 1;
   this.tab = nextTab;
   this.render({ tabDir: dir });
   if (this.tab === 'practice') {
    const sets = this.data?.sets || [];
    const pick = sets.find((s) => String(s.id) === String(this.activeSetId)) || sets.find((s) => Number(s.question_count ?? s.count ?? 0) > 0) || sets[0];
    if (pick?.id) this.loadSetQuestions(pick.id);
   } else if (this.tab === 'wrong' && !this.offline) {
    api.get('/api/learn/wrong')
     .then((latestWrong) => {
      if (!Array.isArray(latestWrong) || !this.data) return;
      const prevSig = JSON.stringify((this.data.wrong || []).map((x) => [x.question_id, x.count, x.streak, x.cause, x.analysis]));
      const nextSig = JSON.stringify(latestWrong.map((x) => [x.question_id, x.count, x.streak, x.cause, x.analysis]));
      this.data.wrong = latestWrong;
      const cntEl = this.root?.querySelector('#learnTabSeg [data-t="wrong"] .kw-utab-cnt');
      if (cntEl) cntEl.textContent = String(latestWrong.length);
      if (this.tab === 'wrong' && prevSig !== nextSig) this.render();
     })
     .catch(() => {});
   }
  });

  this.root.querySelector('#btnOpenDraftInboxBanner')?.addEventListener('click', () => {
   this.tab = 'drafts';
   this.render();
  });

  this.root.querySelector('#draftKindFilterBar')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-draft-filter]');
   if (!b) return;
   syncVisibleEditsIntoState();
   this._draftKindFilter = b.dataset.draftFilter || 'all';
   this.render();
  });

  const collectDraftEdits = (id, target) => {
   const selId = CSS.escape(String(id));
   if (!this.root.querySelector(`[data-draft-card="${selId}"]`)) return null;
   if (target.kind === 'graph_patch') return null;
   if (target.kind === 'note') {
    const titleEl = this.root.querySelector(`[data-draft-edit-title="${selId}"]`);
    const folderEl = this.root.querySelector(`[data-draft-edit-folder="${selId}"]`);
    const bodyEl = this.root.querySelector(`[data-draft-edit-body="${selId}"]`);
    const titleVal = (titleEl ? titleEl.value : String(target.payload?.title || target.title || '')).trim();
    const folderVal = (folderEl ? folderEl.value : String(target.payload?.folder || '')).trim();
    const bodyVal = bodyEl ? bodyEl.value : String(target.payload?.body || '');
    const origFolder = String(target.payload?.folder || '').trim();
    const nextPayload = {
     ...(target.payload || {}),
     title: titleVal || target.title || '学习笔记',
     folder: folderVal,
     body: bodyVal,
    };
    if (folderVal && folderVal !== origFolder) {
     nextPayload.subject = folderVal;
    }
    return {
     title: titleVal || target.title || '学习笔记',
     payload: nextPayload,
    };
   }
   const qEl = this.root.querySelector(`[data-draft-edit-q="${selId}"]`);
   const aEl = this.root.querySelector(`[data-draft-edit-a="${selId}"]`);
   const qVal = (qEl ? qEl.value : String(target.kind === 'card' ? target.payload?.front || target.title || '' : target.payload?.stem || target.title || '')).trim();
   const aVal = (aEl ? aEl.value : String(target.kind === 'card' ? target.payload?.back || '' : target.payload?.answer || '')).trim();
   if (target.kind === 'card') {
    return {
     title: (qVal || target.title || '复习闪卡').slice(0, 60),
     payload: { ...(target.payload || {}), front: qVal || target.payload?.front || target.title, back: aVal },
    };
   }
   const expEl = this.root.querySelector(`[data-draft-edit-exp="${selId}"]`);
   const optsEl = this.root.querySelector(`[data-draft-edit-opts="${selId}"]`);
   const nextPl = {
    ...(target.payload || {}),
    stem: qVal || target.payload?.stem || target.title,
    answer: aVal,
    explanation: expEl ? expEl.value.trim() : String(target.payload?.explanation || ''),
   };
   if (optsEl) {
    nextPl.options = optsEl.value
     .split('\n')
     .map((x) => x.trim())
     .filter(Boolean);
   }
   return { title: (nextPl.stem || target.title || '练习题').slice(0, 80), payload: nextPl };
  };

  const syncVisibleEditsIntoState = () => {
   const renderedCards = Array.from(this.root.querySelectorAll('[data-draft-card]'));
   for (const cardEl of renderedCards) {
    const id = String(cardEl.dataset.draftCard || '');
    const target = (this.data?.drafts || []).find((x) => String(x.id) === id);
    if (!target) continue;
    const edits = collectDraftEdits(id, target);
    if (!edits) continue;
    target.title = edits.title;
    target.payload = edits.payload;
   }
  };

  const getVisibleSelectedIds = () => {
   const filter = this._draftKindFilter || 'all';
   const visibleIds = new Set(
    (this.data?.drafts || [])
     .filter((d) => filter === 'all' || d.kind === filter)
     .map((d) => String(d.id))
   );
   return Array.from(this._selectedDraftIds || []).filter((id) => visibleIds.has(id));
  };

  this.root.querySelectorAll('[data-draft-preview]').forEach((prevEl) => {
   hydrateInteractiveBlocks(prevEl, {
    onOpenNote: (title, anchor) => this.app?.openNoteByTitle?.(title, anchor),
   });
  });

  this.root.querySelectorAll('[data-draft-edit-body]').forEach((ta) => {
   let hydTimer = 0;
   ta.oninput = () => {
    const id = ta.dataset.draftEditBody;
    const prev = this.root.querySelector(`[data-draft-preview="${CSS.escape(id)}"]`);
    if (prev) {
     prev.innerHTML = renderMarkdown(ta.value);
     if (hydTimer) clearTimeout(hydTimer);
     hydTimer = setTimeout(() => {
      if (prev.isConnected) {
       hydrateInteractiveBlocks(prev, {
        onOpenNote: (title, anchor) => this.app?.openNoteByTitle?.(title, anchor),
       });
      }
     }, 220);
    }
   };
  });

  this.root.querySelectorAll('[data-draft-sel]').forEach((cb) => {
   cb.onchange = () => {
    syncVisibleEditsIntoState();
    const id = String(cb.dataset.draftSel || '');
    if (cb.checked) this._selectedDraftIds.add(id);
    else this._selectedDraftIds.delete(id);
    this.render();
   };
  });

  this.root.querySelector('#chkDraftSelectAll')?.addEventListener('change', (e) => {
   syncVisibleEditsIntoState();
   const checked = Boolean(e.currentTarget.checked);
   const filter = this._draftKindFilter || 'all';
   const vis = (this.data?.drafts || []).filter((d) => filter === 'all' || d.kind === filter);
   for (const d of vis) {
    if (checked) this._selectedDraftIds.add(String(d.id));
    else this._selectedDraftIds.delete(String(d.id));
   }
   this.render();
  });

  const commitAllDrafts = async (ev) => {
   const triggerBtn = ev?.currentTarget || null;
   const prevLabel = triggerBtn ? triggerBtn.textContent : '';
   if (triggerBtn) {
    triggerBtn.disabled = true;
    triggerBtn.textContent = '入库中…';
   }
   try {
    let lastNoteDraft = null;
    const renderedCards = Array.from(this.root.querySelectorAll('[data-draft-card]'));
    for (const cardEl of renderedCards) {
     const id = String(cardEl.dataset.draftCard || '');
     if (!id || id.startsWith('ldr_')) continue;
     const target = (this.data.drafts || []).find((x) => String(x.id) === id);
     if (!target) continue;
     const edits = collectDraftEdits(id, target);
     if (target.kind === 'note') lastNoteDraft = { name: edits?.title || target.payload?.title || target.title };
     if (edits) await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, edits).catch(() => {});
    }
    if (!lastNoteDraft) {
     const anyNote = (this.data.drafts || []).find((x) => x.kind === 'note');
     if (anyNote) lastNoteDraft = { name: anyNote.payload?.title || anyNote.title };
    }
    if (isDesktopConnected()) {
     await api.post('/api/learn/drafts/commit-all', {}).catch(() => {});
    } else {
     await api.post('/api/learn/drafts/commit-all', {}).catch(() => {});
    }
    if (lastNoteDraft?.name) {
     this.app?.graph?.queuePendingAchievement?.({ name: lastNoteDraft.name, kind: 'note' });
    }
    const local = this._loadLocalDrafts();
    for (const d of local) {
     const edits = collectDraftEdits(d.id, d);
     if (!isDesktopConnected() || this.offline) {
      this._commitLocalDraftItem(d, edits);
     } else if (d.kind === 'card') {
      await api.post('/api/learn/cards', {
       kind: 'concept',
       ref_id: d.source_ref || 'draft',
       front: edits?.payload?.front || d.payload?.front || d.title,
       back: edits?.payload?.back || d.payload?.back || '（待补充）',
      }).catch(() => {});
     } else {
      this._commitLocalDraftItem(d, edits);
     }
    }
    this._saveLocalDrafts([]);
    this._selectedDraftIds.clear();
    this._suppressExternalRefresh = true;
    window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
    window.dispatchEvent(new CustomEvent('kw:draft-status-changed', { detail: { status: 'accepted' } }));
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'learn_draft_commit_all' } }));
    this._suppressExternalRefresh = false;
    toast('已将全部待审草稿批准写入对应正式库', '✓');
    await this.show();
   } finally {
    if (triggerBtn && triggerBtn.isConnected) {
     triggerBtn.disabled = false;
     triggerBtn.textContent = prevLabel;
    }
   }
  };
  this.root.querySelector('#btnCommitAllDraftsBanner')?.addEventListener('click', commitAllDrafts);
  this.root.querySelector('#btnDraftCommitAll')?.addEventListener('click', commitAllDrafts);

  this.root.querySelector('#btnDraftCommitSelected')?.addEventListener('click', async (ev) => {
   const ids = getVisibleSelectedIds();
   if (!ids.length) return;
   const triggerBtn = ev.currentTarget;
   const prevLabel = triggerBtn.textContent;
   triggerBtn.disabled = true;
   triggerBtn.textContent = '入库中…';
   try {
    const serverIds = ids.filter((id) => !id.startsWith('ldr_'));
    const localIds = new Set(ids.filter((id) => id.startsWith('ldr_')));
    let lastNoteDraft = null;
    for (const id of serverIds) {
     const target = (this.data.drafts || []).find((x) => String(x.id) === id);
     if (target) {
      const edits = collectDraftEdits(id, target);
      if (target.kind === 'note') lastNoteDraft = { name: edits?.title || target.payload?.title || target.title };
      if (edits) await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, edits).catch(() => {});
     }
    }
    if (serverIds.length) {
     await api.post('/api/learn/drafts/commit-all', { ids: serverIds });
     if (lastNoteDraft?.name) {
      this.app?.graph?.queuePendingAchievement?.({ name: lastNoteDraft.name, kind: 'note' });
     }
    }
    if (localIds.size) {
     const curLocal = this._loadLocalDrafts();
     for (const d of curLocal) {
      if (!localIds.has(d.id)) continue;
      const edits = collectDraftEdits(d.id, d);
      if (!isDesktopConnected() || this.offline || d.kind !== 'card') {
       this._commitLocalDraftItem(d, edits);
      } else {
       await api.post('/api/learn/cards', {
        kind: 'concept',
        ref_id: d.source_ref || 'draft',
        front: edits?.payload?.front || d.payload?.front || d.title,
        back: edits?.payload?.back || d.payload?.back || '（待补充）',
       }).catch(() => {});
      }
     }
     this._saveLocalDrafts(curLocal.filter((d) => !localIds.has(d.id)));
    }
    ids.forEach((id) => this._selectedDraftIds.delete(id));
    window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
    toast(`已批量批准 ${ids.length} 条草稿入库`, '✓');
    await this.show();
   } finally {
    if (triggerBtn.isConnected) {
     triggerBtn.disabled = false;
     triggerBtn.textContent = prevLabel;
    }
   }
  });

  this.root.querySelector('#btnDraftDiscardSelected')?.addEventListener('click', async () => {
   const ids = getVisibleSelectedIds();
   if (!ids.length) return;
   const serverIds = ids.filter((id) => !id.startsWith('ldr_'));
   const localIds = new Set(ids.filter((id) => id.startsWith('ldr_')));
   if (serverIds.length) {
    await api.post('/api/learn/drafts/discard-batch', { ids: serverIds });
   }
   if (localIds.size) {
    this._saveLocalDrafts(this._loadLocalDrafts().filter((d) => !localIds.has(d.id)));
   }
   ids.forEach((id) => this._selectedDraftIds.delete(id));
   window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
   toast(`已批量丢弃 ${ids.length} 条草稿`, '×');
   await this.show();
  });

  const applyDraftRestyle = async (id, style, triggerBtn = null) => {
   const cleanStyle = String(style || 'deep_logic').replace(/^style:/, '');
   const styleMeta = NOTE_DRAFT_STYLES.find((s) => s.id === cleanStyle);
   const styleLbl = styleMeta?.label || cleanStyle;
   if (triggerBtn) triggerBtn.disabled = true;
   try {
    const target = (this.data.drafts || []).find((x) => String(x.id) === String(id));
    const edits = target ? collectDraftEdits(id, target) : null;
    if (target && edits && !String(id).startsWith('ldr_')) {
     await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, edits).catch(() => {});
    }
    let updated = null;
    const tryDirectRestyle = async () => {
     if (!hasDirectModels()) {
      throw new Error('请先在设置中配置一个手机直连模型以切换笔记体裁');
     }
     const curBody = String(edits?.payload?.body ?? target?.payload?.body ?? target?.payload?.content ?? '').trim();
     const curTitle = String(edits?.title ?? target?.payload?.title ?? target?.title ?? '学习笔记').trim();
     const { json, text } = await completeDirectJsonTurn({
      systemPrompt: `你是知络 Markdown 笔记排版导师。请将用户提供的学习笔记改写为“${styleLbl}”（${styleMeta?.sub || ''}）体裁，保留全部核心概念、公式与 [[双链]]，结构清晰易读。严格返回 JSON：{"title":"笔记标题","body":"改写后的完整 Markdown 正文"}。`,
      userPrompt: `原笔记标题：${curTitle}\n\n原笔记正文：\n${curBody.slice(0, 5000)}\n\n请按“${styleLbl}”重新组织并返回严格 JSON。`,
      maxTokens: 3200,
     });
     const nextBody = String(json?.body || text || curBody).trim();
     const nextTitle = String(json?.title || curTitle).trim() || curTitle;
     const nextPayload = { ...(target?.payload || {}), ...(edits?.payload || {}), title: nextTitle, body: nextBody, style: cleanStyle };
     const nextDraft = { ...(target || { id }), title: nextTitle, payload: nextPayload };
     if (String(id).startsWith('ldr_')) {
      const nextLocal = this._loadLocalDrafts().map((x) => (String(x.id) === String(id) ? nextDraft : x));
      this._saveLocalDrafts(nextLocal);
     } else {
      await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, { title: nextTitle, payload: nextPayload }).catch(() => {});
     }
     return nextDraft;
    };

    if (!isDesktopConnected() || String(id).startsWith('ldr_')) {
     updated = await tryDirectRestyle();
    } else {
     try {
      updated = await api.post(`/api/learn/drafts/${encodeURIComponent(id)}/restyle`, { style: cleanStyle });
     } catch (e) {
      if (hasDirectModels()) updated = await tryDirectRestyle();
      else throw e;
     }
    }
    const idx = (this.data.drafts || []).findIndex((x) => String(x.id) === String(id));
    if (idx >= 0 && updated) this.data.drafts[idx] = updated;
    toast(`已切换为 ${styleLbl} 体裁`, '✓');
    this.render();
    requestAnimationFrame(() => {
     this.root.querySelector(`[data-draft-card="${CSS.escape(String(id))}"]`)?.scrollIntoView({ behavior: 'auto', block: 'nearest' });
    });
   } catch (err) {
    toast(err?.message || '切换体裁失败', '✕');
    if (triggerBtn) triggerBtn.disabled = false;
   }
  };

  this.root.querySelectorAll('[data-draft-restyle]').forEach((btn) => {
   btn.onclick = () => applyDraftRestyle(btn.dataset.draftRestyle, btn.dataset.style || 'deep_logic', btn);
  });

  this.root.querySelectorAll('[data-draft-style-more]').forEach((btn) => {
   btn.onclick = () => {
    const id = btn.dataset.draftStyleMore;
    const curStyle = btn.dataset.curStyle || 'deep_logic';
    openPopover(
     btn,
     NOTE_DRAFT_STYLES.map((s) => ({ value: s.id, label: s.label, sub: s.sub })),
     curStyle,
     (picked) => applyDraftRestyle(id, picked, btn),
     { headerTitle: '选择笔记体裁', width: 256, compact: true }
    );
   };
  });

  this.root.querySelectorAll('[data-draft-save]').forEach((btn) => {
   btn.onclick = async () => {
    const id = btn.dataset.draftSave;
    const target = (this.data.drafts || []).find((x) => String(x.id) === String(id));
    if (!target) return;
    const edits = collectDraftEdits(id, target);
    if (!edits) return;
    if (String(id).startsWith('ldr_')) {
     const nextLocal = this._loadLocalDrafts().map((x) => (x.id === id ? { ...x, ...edits, payload: { ...(x.payload || {}), ...(edits.payload || {}) } } : x));
     this._saveLocalDrafts(nextLocal);
     const idx = (this.data.drafts || []).findIndex((x) => String(x.id) === String(id));
     if (idx >= 0) this.data.drafts[idx] = { ...target, ...edits, payload: { ...(target.payload || {}), ...(edits.payload || {}) } };
    } else {
     const res = await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, edits);
     const idx = (this.data.drafts || []).findIndex((x) => String(x.id) === String(id));
     if (idx >= 0 && res) this.data.drafts[idx] = { ...target, title: res.title ?? edits.title, payload: res.payload ?? edits.payload };
    }
    toast('草稿修改已保存', '✓');
   };
  });

  this.root.querySelectorAll('[data-draft-modal]').forEach((btn) => {
   btn.onclick = async () => {
    const id = btn.dataset.draftModal;
    const target = (this.data.drafts || []).find((x) => String(x.id) === String(id));
    if (target) {
     const edits = collectDraftEdits(id, target);
     if (edits) await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, edits).catch(() => {});
    }
    const fresh = await api.get(`/api/learn/drafts/${encodeURIComponent(id)}`).catch(() => target);
    if (fresh && this.app.chat?.showDraftReviewModal) {
     this.app.chat.showDraftReviewModal(fresh, fresh.session_id || null);
    }
   };
  });

  this.root.querySelectorAll('[data-draft-commit]').forEach((btn) => {
   btn.onclick = async () => {
    if (btn.disabled) return;
    const id = btn.dataset.draftCommit;
    const target = (this.data.drafts || []).find((x) => String(x.id) === String(id));
    if (!target) return;
    const prevLabel = btn.textContent;
    btn.disabled = true;
    btn.textContent = '入库中…';
    try {
     const edits = collectDraftEdits(id, target);
     if (String(id).startsWith('ldr_')) {
      const rest = this._loadLocalDrafts().filter((x) => x.id !== id);
      this._saveLocalDrafts(rest);
      if (!isDesktopConnected() || this.offline || target.kind !== 'card') {
       this._commitLocalDraftItem(target, edits);
      } else {
       await api.post('/api/learn/cards', {
        kind: 'concept',
        ref_id: target.source_ref || 'draft',
        front: edits?.payload?.front || target.payload?.front || target.title,
        back: edits?.payload?.back || target.payload?.back || '（待补充）',
       }).catch(() => {});
      }
     } else {
      if (edits) await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, edits).catch(() => {});
      const commitBody = {};
      if (target.kind === 'note') {
       const finalFolder = String(edits?.payload?.folder ?? target.payload?.folder ?? '').trim();
       const finalSubject = String(edits?.payload?.subject ?? target.payload?.subject ?? '').trim();
       if (finalFolder) commitBody.folder = finalFolder;
       if (finalSubject) commitBody.subject = finalSubject;
      }
      const committed = await api.post(`/api/learn/drafts/${encodeURIComponent(id)}/commit`, commitBody);
      const notePath = committed?.result?.path || committed?.result?.note || committed?.path || committed?.note || '';
      window.dispatchEvent(new CustomEvent('kw:draft-status-changed', {
       detail: { id, status: 'accepted', notePath, title: edits?.title || target.payload?.title || target.title || '' },
      }));
      if (target.kind === 'note') {
       const noteName = edits?.title || target.payload?.title || target.title || '';
       if (noteName || notePath) {
        this.app?.graph?.queuePendingAchievement?.({ name: noteName, note_path: notePath, kind: 'note' });
       }
      }
     }
     this._selectedDraftIds.delete(String(id));
     window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
     toast(
      target.kind === 'note'
       ? '笔记草稿已批准写入正式笔记库'
       : target.kind === 'card'
        ? '复习闪卡已批准入库'
        : target.kind === 'graph_patch'
         ? '图谱整理提案已批准并应用到知识网'
         : '练习题已批准入正式题库',
      '✓'
     );
     await this.show();
    } catch (e) {
     toast(e?.message || '草稿入库失败', '✕');
     if (btn.isConnected) {
      btn.disabled = false;
      btn.textContent = prevLabel;
     }
    }
   };
  });

  this.root.querySelectorAll('[data-draft-del]').forEach((btn) => {
   btn.onclick = async () => {
    const id = btn.dataset.draftDel;
    if (String(id).startsWith('ldr_')) {
     this._saveLocalDrafts(this._loadLocalDrafts().filter((x) => x.id !== id));
    } else {
     await api.del(`/api/learn/drafts/${encodeURIComponent(id)}`).catch(() => {});
    }
    this._selectedDraftIds.delete(String(id));
    window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
    toast('已丢弃该条草稿', '×');
    await this.show();
   };
  });

  this.root.querySelectorAll('[data-draft-src-ref]').forEach((btn) => {
   btn.onclick = async () => {
    const tp = btn.dataset.draftSrcType || '';
    const ref = btn.dataset.draftSrcRef || '';
    if (tp === 'note' && ref) {
     if (ref.endsWith('.md')) this.app.openNoteByPath(ref);
     else this.app.openNoteByTitle(ref);
    } else if (tp === 'graph') {
     this.app.switchView('graph', ref);
    } else if (tp === 'media') {
     this.app.switchView('media', ref);
    } else if (['chat', 'session', 'chat_summary', 'chat_message', 'tool_outline'].includes(tp)) {
     await this.app.switchView('chat');
     const sidMatch = String(ref).match(/^session:([^#]+)/);
     if (sidMatch && this.app.chat?.selectSession) {
      await this.app.chat.selectSession(sidMatch[1]).catch(() => {});
     }
    } else if (['quiz', 'ai_generate', 'classic_web', 'classic_recall'].includes(tp)) {
     this.tab = 'practice';
     this.render();
    } else if (['ai_review', 'goal'].includes(tp)) {
     this.tab = 'overview';
     this.render();
    } else if (ref) {
     toast(`来源：${ref}`, '◎');
    }
   };
  });

  this.root.querySelector('#btnRegenPlan')?.addEventListener('click', async () => {
   this.data.plan = await api.get('/api/learn/plan?regenerate=true');
   this.render();
   toast('已重新编排今日计划', '✓');
  });

  this.root.querySelectorAll('[data-plan-idx]').forEach((cb) => {
   cb.onchange = async () => {
    const idx = Number(cb.dataset.planIdx);
    const done = Boolean(cb.checked);
    const planDate = this.data?.plan?.date || undefined;
    cb.disabled = true;
    try {
     if (isMobileUnconfigured()) {
      const lp = await recordLocalPlanCompletionForSync(idx, done, planDate || '').catch(() => null);
      if (lp) this.data.plan = lp;
     } else {
      try {
       this.data.plan = await api.post('/api/learn/plan/complete', {
        ...(planDate ? { date: planDate } : {}),
        index: idx,
        done,
       });
      } catch (err) {
       if (err?.isOffline) {
        const lp = await recordLocalPlanCompletionForSync(idx, done, planDate || '').catch(() => null);
        if (lp) this.data.plan = lp;
       } else {
        cb.checked = !done;
        toast(err?.message || '更新学习任务状态失败', '✕');
        return;
       }
      }
     }
     window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
     this.render();
    } finally {
     cb.disabled = false;
    }
   };
  });

  this.root.querySelector('#flashStage')?.addEventListener('click', () => {
   this.root.querySelector('#flashInner')?.classList.toggle('flipped');
  });

  this.root.querySelectorAll('[data-rate]').forEach((btn) => {
   btn.onclick = async () => {
    const card = this.data.cards[this.data.cardIdx];
    if (!card) return;
    const rating = Number(btn.dataset.rate);
    let r;
    try {
     r = await api.post(`/api/learn/cards/${encodeURIComponent(card.id)}/review`, { rating });
     if (!isDesktopConnected()) {
      recordLocalCardReviewForSync(card.id, rating).catch(() => {});
     }
    } catch (revErr) {
     if (!isDesktopConnected() || revErr?.isOffline) {
      r = await recordLocalCardReviewForSync(card.id, rating);
     } else {
      throw revErr;
     }
    }
    if (rating === 1) {
     this.data.cards.push({ ...card, _requeued: true });
     toast('没想起来没关系，已排到本轮末尾再考一次', '↻', 2400);
    } else {
     const dueStr = String(r?.due || '').slice(0, 10);
     toast(
      dueStr
       ? `复习进度已更新 · 下次复习 ${dueStr}`
       : '复习进度已暂存本机，下次同步自动更新到电脑',
      '✓'
     );
    }
    this.data.cardIdx++;
    window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'learn_card' } }));
    this.render();
   };
  });

  this.root.querySelectorAll('[data-card-tutor]').forEach((btn) => {
   btn.onclick = (e) => {
    const front = (btn.dataset.cardFront || '').trim();
    const back = (btn.dataset.cardBack || '').trim();
    const brief = front.replace(/\s+/g, ' ').slice(0, 20) || '到期记忆卡';
    const prompt = `这张记忆卡我还没完全吃透，请用追问和直观反例带我理顺：\n- 问题：${front}\n${back ? `- 参考要点：${back.slice(0, 260)}` : ''}`;
    this.app.switchView?.('chat', { homeMode: 'chat' }, e);
    this.app.chat.createNewSession('tutor', prompt, `闪卡带练 · ${brief}`);
   };
  });

  this.root.querySelectorAll('[data-learn-pk]').forEach((btn) => {
   btn.onclick = () => {
    this.app.switchView?.('chat');
    this.app.chat.createNewSession('tutor', `讲讲${btn.dataset.learnPk}`, `学习 · ${btn.dataset.learnPk}`);
   };
  });
  this.root.querySelectorAll('[data-learn-rec]').forEach((btn) => {
   btn.onclick = () => {
    const topic = btn.dataset.learnRec || '知识串联';
    this.app.switchView?.('chat');
    this.app.chat.createNewSession('tutor', `请帮我深入串联剖析：${topic}`, `串联 · ${topic.slice(0, 18)}`);
   };
  });
  this.root.querySelector('#btnOverviewGoPractice')?.addEventListener('click', () => {
   this.tab = 'practice';
   this.render();
   const sets = this.data?.sets || [];
   const pick = sets.find((s) => Number(s.question_count ?? s.count ?? 0) > 0) || sets[0];
   if (pick?.id) this.loadSetQuestions(pick.id);
  });
  this.root.querySelector('#btnOverviewAiFlash')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   toast('正在根据在学主题提炼复习闪卡草稿…', '◎');
   try {
    if (isMobileUnconfigured()) {
     if (!hasDirectModels()) {
      toast('请先去设置配置一个手机直连模型，即可直接生成复习闪卡', '△', 2600);
      return;
     }
     const topics = this._collectSuggestedTopics().slice(0, 4).join('、') || '核心基础概念';
     const { json } = await completeDirectJsonTurn({
      systemPrompt: '你是擅长主动回忆记忆卡设计的导师，只输出严格 JSON。',
      userPrompt: `请围绕当前在学主题（${topics}）提炼 4 张高价值复习闪卡（正反面清晰，公式用 LaTeX $...$），只输出 JSON：{"cards":[{"front":"具体提问或概念辨析","back":"简明核心答案与边界要点"}]}`,
      maxTokens: 1600,
     });
     const cards = Array.isArray(json?.cards) ? json.cards : [];
     if (!cards.length) throw new Error('模型未返回有效闪卡 JSON，请重试');
     const existing = this._loadLocalDrafts();
     const nowIso = new Date().toISOString();
     for (let i = 0; i < cards.length; i++) {
      const c = cards[i];
      if (!c?.front) continue;
      existing.unshift({
       id: `ldr_card_${Date.now().toString(36)}_${i}`,
       kind: 'card',
       status: 'pending',
       title: String(c.front).slice(0, 60),
       source_type: 'ai_review',
       source_label: '手机直连 AI 闪卡',
       created: nowIso,
       payload: { front: String(c.front).trim(), back: String(c.back || '').trim() },
      });
     }
     this._saveLocalDrafts(existing);
     window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
     await this.show();
     toast(`已将 ${cards.length} 张 AI 复习闪卡暂存至草稿箱，审阅确认后入库`, '□', 3600);
     return;
    }
    const res = await api.post('/api/learn/ai-arrange', { kind: 'review' });
    await this.show();
    const cnt = res?.drafts_created ?? res?.drafts?.length ?? 0;
    toast(`已将 ${cnt} 张 AI 复习闪卡暂存至草稿箱，审阅确认后正式入库`, '□', 3800);
   } catch (err) {
    toast(err?.message || '生成失败', '✕');
   } finally {
    if (btn.isConnected) btn.disabled = false;
   }
  });
  this.root.querySelectorAll('[data-done-pk]').forEach((btn) => {
   btn.onclick = async () => {
    await api.put(`/api/learn/parking/${btn.dataset.donePk}/done`, {});
    await this.show();
   };
  });

  // 题集加载与多学科基础题库导入
  const installBanks = async (bankId = 'all') => {
   const res = await api.post('/api/learn/question-banks/install', { bank_id: bankId });
   const firstSet = res.sets?.[0];
   toast(`已导入 ${res.sets?.length || 1} 套精选基础题库`, '✓');
   await this.show();
   if (firstSet?.id) await this.loadSetQuestions(firstSet.id);
  };
  this.root.querySelector('#btnInstallAllBanks')?.addEventListener('click', () => installBanks('all'));
  this.root.querySelector('#btnEmptyStarterPack')?.addEventListener('click', () => installBanks('all'));
  this.root.querySelector('#btnArenaStarterPack')?.addEventListener('click', () => installBanks('all'));
  this.root.querySelectorAll('[data-install-bank]').forEach((btn) => {
   btn.onclick = () => installBanks(btn.dataset.installBank);
  });

  this.root.querySelectorAll('[data-open-set]').forEach((row) => {
   row.onclick = () => this.loadSetQuestions(row.dataset.openSet);
  });

  this.root.querySelectorAll('[data-fill-practice-topic]').forEach((chipBtn) => {
   chipBtn.onclick = () => {
    const inp = this.root.querySelector('#practiceTopicInp');
    if (inp) {
     inp.value = chipBtn.dataset.fillPracticeTopic || '';
     this._lastPracticeTopic = inp.value;
     inp.focus();
    }
   };
  });

  this.root.querySelector('#btnOpenUnifiedCodeDeck')?.addEventListener('click', () => {
   this.app.openUnifiedCodePractice?.();
  });

  this.root.querySelector('#btnAiGenQ')?.addEventListener('click', async (e) => {
   const inp = this.root.querySelector('#practiceTopicInp');
   const concept = (inp?.value || '').trim();
   if (!concept) {
    toast(isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '先在上面填一下想练的主题或知识点吧' : '请先在左侧输入框填写要出题的主题或知识点', '△');
    inp?.focus();
    return;
   }
   this._lastPracticeTopic = concept;
   const n = Number(this.root.querySelector('#practiceTopicCount')?.value || 4);
   const btn = e.currentTarget;
   btn.disabled = true;
   toast(`正在围绕 ${concept} 生成 ${n} 道练习题…`, '◎');
   try {
    if (isMobileUnconfigured()) {
     if (!hasDirectModels()) {
      toast('请先去设置配好一个手机直连模型，即可直接在手机上 AI 出题', '△', 2800);
      return;
     }
     const { json } = await completeDirectJsonTurn({
      systemPrompt: '你是严谨的学科命题老师，只输出合法 JSON，不带多余说明文字。',
      userPrompt: `请围绕概念“${concept}”出 ${n} 道高质量练习题，题干与解析像老师课堂口述一样清晰自然，公式用 LaTeX $...$，选择题干扰项对应真实易混误区。只输出 JSON：{"questions":[{"stem":"题干","qtype":"choice|judge|blank|numeric|short","options":["A. 选项1","B. 选项2","C. 选项3","D. 选项4"],"answer":"选择题用单个大写字母如 A；判断题用 正确 或 错误；其余填准确标准答案","explanation":"清晰解析","difficulty":0.5,"concept":"${concept}"}]}`,
      maxTokens: 2800,
     });
     const qs = Array.isArray(json?.questions) ? json.questions.filter((x) => x && (x.stem || x.question)) : [];
     if (!qs.length) throw new Error('模型未返回有效题目 JSON，请重试');
     const createdSet = upsertLocalQuestionSet({
      name: `${concept} · AI 练习`,
      source: 'ai_generate',
      questions: qs,
     });
     this.activeSetId = createdSet.id;
     await this.show({ tab: 'practice', setId: createdSet.id });
     toast(`已生成 ${qs.length} 道练习题，直接开始作答吧`, '✓', 3000);
     return;
    }
    const res = await api.post('/api/learn/generate', { concept, n });
    const stagedCnt = res?.drafts_created ?? res?.drafts?.length ?? 0;
    await this.show();
    toast(`已将 ${stagedCnt || n} 道 AI 练习题暂存至草稿箱，请先审阅确认入库`, '□', 4000);
   } catch (err) {
    toast(err?.message || 'AI 出题失败，请检查模型配置后重试', '✕', 3200);
   } finally {
    btn.disabled = false;
   }
  });

  this.root.querySelector('#btnClassicQ')?.addEventListener('click', async (e) => {
   const inp = this.root.querySelector('#practiceTopicInp');
   const concept = (inp?.value || '').trim();
   if (!concept) {
    toast(isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '先在上面填一下想找的主题或知识点吧' : '请先在左侧输入框填写要检索的主题或知识点', '△');
    inp?.focus();
    return;
   }
   this._lastPracticeTopic = concept;
   const n = Number(this.root.querySelector('#practiceTopicCount')?.value || 4);
   const btn = e.currentTarget;
   btn.disabled = true;
   toast(`正在整理 ${concept} 经典考题…`, '◎');
   try {
    if (isMobileUnconfigured()) {
     if (!hasDirectModels()) {
      toast('请先去设置配好一个手机直连模型，即可在手机上整理经典考题', '△', 2800);
      return;
     }
     const { json } = await completeDirectJsonTurn({
      systemPrompt: '你是熟悉经典教材与考试真题的导师，只输出合法 JSON，不确定出处写“经典教材/真题改编”绝不编造年份。',
      userPrompt: `请整理 ${n} 道与“${concept}”高度相关的经典考题或教材例题（公式用 LaTeX $...$），只输出 JSON：{"questions":[{"stem":"题干","qtype":"choice|judge|blank|numeric|short|proof","options":["A. ...","B. ...","C. ...","D. ..."],"answer":"答案","explanation":"解析","origin":"出处说明","difficulty":0.6,"concept":"${concept}"}]}`,
      maxTokens: 2800,
     });
     const qs = Array.isArray(json?.questions) ? json.questions.filter((x) => x && (x.stem || x.question)) : [];
     if (!qs.length) throw new Error('模型未返回有效经典题 JSON，请重试');
     const createdSet = upsertLocalQuestionSet({
      name: `${concept} · 经典考题`,
      source: 'classic_recall',
      questions: qs,
     });
     this.activeSetId = createdSet.id;
     await this.show({ tab: 'practice', setId: createdSet.id });
     toast(`已整理 ${qs.length} 道经典考题，可直接作答`, '✓', 3000);
     return;
    }
    const res = await api.post('/api/learn/search-classic', { concept, n });
    const stagedCnt = res?.drafts_created ?? res?.drafts?.length ?? 0;
    await this.show();
    toast(`已将 ${stagedCnt} 道经典考题暂存至草稿箱，请先审阅确认入库`, '□', 4000);
   } catch (err) {
    toast(err?.message || '检索经典题失败，请重试', '✕', 3200);
   } finally {
    btn.disabled = false;
   }
  });

  this.root.querySelector('#btnImportMdQ')?.addEventListener('click', () => {
   openModal({
    title: '批量导入 Markdown 习题',
    width: 600,
    bodyHTML: `
     <input class="input" id="impSetName" value="自定义导入题集" style="margin-bottom:10px">
     <textarea class="textarea mono" id="impMdText" rows="8">## 1. 求导数 (x^3)'\n答案: 3*x^2\n解析: 幂函数求导法则\n\n## 2. 定积分 ∫_0^π sin(x) dx\n答案: 2\n解析: -cos(π) - (-cos(0)) = 2</textarea>
    `,
    footHTML: `<button type="button" class="btn primary" id="confirmImpQ">导入题库 →</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#confirmImpQ').onclick = async () => {
      const setName = mRoot.querySelector('#impSetName').value.trim() || '自定义导入题集';
      const rawText = mRoot.querySelector('#impMdText').value;
      if (isMobileUnconfigured()) {
       const parsed = parseLocalMarkdownQuestions(rawText);
       if (!parsed.length) {
        toast('未识别到有效题目，请按 ## 1. 题干 / 答案: / 解析: 格式粘贴', '△', 2600);
        return;
       }
       const createdSet = upsertLocalQuestionSet({ name: setName, source: 'markdown_import', questions: parsed });
       this.activeSetId = createdSet.id;
       close();
       toast(`已在本机导入 ${parsed.length} 道题`, '✓');
       await this.show({ tab: 'practice', setId: createdSet.id });
       return;
      }
      const set = await api.post('/api/learn/sets', { name: setName });
      const r = await api.post('/api/learn/questions/import', {
       set_id: set.id,
       text: rawText,
       fmt: 'markdown',
      });
      close();
      toast(`成功导入 ${r.imported} 道题`, '✓');
      await this.show();
     };
    },
   });
  });

  // 错题重做与分析
  this.root.querySelectorAll('[data-analyze-w]').forEach((btn) => {
   btn.onclick = async () => {
    const qid = btn.dataset.analyzeW;
    const box = this.root.querySelector(`#wana-${qid}`);
    box.innerHTML = `<div class="tiny" style="margin-top:8px">正在分析错因并生成同考点变式题…</div>`;
    let ana;
    const runDirectWrongAnalyze = async () => {
     if (!hasDirectModels()) {
      box.innerHTML = `<div class="tiny" style="margin-top:8px;color:var(--warn)">请先配置手机直连模型后再进行 AI 错因诊断。</div>`;
      return null;
     }
     const wItem = (this.data.wrong || []).find((x) => String(x.question_id) === String(qid));
     const qObj = wItem?.question || {};
     const { json } = await completeDirectJsonTurn({
      systemPrompt: '你是面对面讲错题的老师，只输出严格 JSON。',
      userPrompt: `请剖析下面这道错题并出 1 道同考点变式题，只输出 JSON：{"cause":"概念不清|方法不会|计算失误|审题错误|粗心","analysis":"直说错在哪一步及迷思原因","approach":"下次如何一步步下手","variant":{"stem":"同考点变式题","answer":"答案","explanation":"解析"}}\n\n题目：${qObj.stem || wItem?.stem || ''}\n${(qObj.options || []).length ? `选项：${qObj.options.join(' | ')}\n` : ''}参考答案：${qObj.answer || wItem?.expected_text || ''}\n学生上次作答：${wItem?.last_given_text || ''}`,
      maxTokens: 1400,
     });
     const out = json || { cause: wItem?.cause || '概念不清', analysis: '请对照标准解析逐步核对。' };
     const wb = loadLocalWrongBook();
     const wi = wb.findIndex((x) => String(x.question_id) === String(qid));
     if (wi >= 0) {
      wb[wi] = { ...wb[wi], cause: out.cause || wb[wi].cause, reason: out.analysis || wb[wi].reason, analysis: out };
      saveLocalWrongBook(wb);
     }
     return out;
    };
    if (!isDesktopConnected()) {
     ana = await runDirectWrongAnalyze();
     if (!ana) return;
    } else {
     try {
      ana = await api.post(`/api/learn/wrong/${qid}/analyze`, {});
     } catch (e) {
      if (hasDirectModels()) {
       ana = await runDirectWrongAnalyze();
       if (!ana) return;
      } else {
       throw e;
      }
     }
    }
    const variantStr = ana.variant
     ? typeof ana.variant === 'string'
      ? ana.variant
      : ana.variant.stem || JSON.stringify(ana.variant)
     : '';
    box.innerHTML = `<div class="qa-answer-box" style="margin-top:10px">
     <div class="qa-answer-head"><span class="chip accent">错因与正解剖析</span></div>
     <div class="qa-exp-body">
      <div><b>错因剖析：</b>${renderMarkdown(String(ana.analysis || ana.cause || '')).replace(/^<p>|<\/p>\s*$/g, '')}</div>
      ${ana.approach ? `<div style="margin-top:8px"><b>正确解题路径：</b>${renderMarkdown(String(ana.approach)).replace(/^<p>|<\/p>\s*$/g, '')}</div>` : ''}
      ${variantStr ? `<div style="margin-top:10px;padding-top:8px;border-top:1px dashed var(--line-2)"><b>同考点巩固变式题：</b>${renderMarkdown(variantStr)}</div>` : ''}
     </div>
    </div>`;
   };
  });

  this.root.querySelectorAll('[data-redo-w]').forEach((btn) => {
   btn.onclick = () => {
    const qid = btn.dataset.redoW;
    const wItem = (this.data.wrong || []).find((x) => x.question_id === qid);
    const q = wItem?.question || {};
    const isChoice = Boolean(q.options?.length);
    const isJudge = String(q.qtype || '').toLowerCase() === 'judge' && !isChoice;
    const rawRedoStem = q.stem || wItem?.stem || '';
    const stemRes = isChoice || isJudge
     ? { html: renderMarkdown(rawRedoStem), blankCount: 0 }
     : renderStemWithInlineBlanks(rawRedoStem, { qid: `redo-${qid}`, placeholder: '填空重做' });
    const redoCodeCtx = detectQuestionCodeContext({
     stem: rawRedoStem,
     options: q.options || [],
     concept: q.concept || '',
    });
    let picked = '';
    openModal({
     title: '错题重做校验',
     width: 640,
     bodyHTML: `
      <div style="display:grid;gap:12px">
       <div class="qa-stem">${stemRes.html}</div>
       ${
        isChoice
         ? `<div class="quiz-opts">${q.options
           .map((o, i) => {
            const letter = String.fromCharCode(65 + i);
            const clean = String(o).replace(/^[A-Da-d][.、)\s]+/, '');
            return `<button type="button" class="quiz-opt" data-redo-opt="${letter}">
             <span class="opt-key">${letter}</span>
             <span style="flex:1">${renderMarkdown(clean).replace(/^<p>|<\/p>\s*$/g, '')}</span>
            </button>`;
           })
           .join('')}</div>
           <textarea class="textarea qa-thought-inp" rows="2" id="redoThoughtInp" placeholder="写下你的解题思路或补充说明（选填）…"></textarea>`
         : isJudge
         ? `<div class="quiz-opts">
             <button type="button" class="quiz-opt" data-redo-opt="正确"><span class="opt-key">✓</span><span style="flex:1">正确</span></button>
             <button type="button" class="quiz-opt" data-redo-opt="错误"><span class="opt-key">×</span><span style="flex:1">错误</span></button>
            </div>
            <textarea class="textarea qa-thought-inp" rows="2" id="redoThoughtInp" placeholder="写下你的判断依据或反例（选填）…"></textarea>`
         : stemRes.blankCount === 0
         ? `<input class="input" id="redoAnsInp" placeholder="输入你的重做答案（支持数值或代数表达式如 1/3、2*x）">`
         : ''
       }
       ${
        redoCodeCtx.isCodeQuestion
         ? buildCodePrecheckHTML({
           uid: `redo-pre-${qid}`,
           lang: redoCodeCtx.lang,
           starterCode: redoCodeCtx.starterCode,
           autoOpen: false,
           showAskAi: true,
          })
         : ''
       }
       <div class="qa-answer-box hidden" id="redoFbBox"></div>
      </div>
     `,
     footHTML: `<button type="button" class="btn primary" id="btnSubmitRedo">提交校验并查看解析</button>`,
     onMount: (mRoot, close) => {
      if (redoCodeCtx.isCodeQuestion) {
       bindCodePrecheckEvents(mRoot, {
        apiPost: (p, b) => api.post(p, b),
        getQuestionContext: () => rawRedoStem,
        onAskAi: (payload) => {
         close();
         this._askAiAboutPracticeCode(payload);
        },
       });
      }
      mRoot.querySelectorAll('[data-redo-opt]').forEach((b) => {
       b.onclick = () => {
        picked = b.dataset.redoOpt;
        mRoot.querySelectorAll('[data-redo-opt]').forEach((x) => x.classList.toggle('selected', x === b));
       };
      });
      mRoot.querySelector('#btnSubmitRedo').onclick = async () => {
       const thought = (mRoot.querySelector('#redoThoughtInp')?.value || '').trim();
       let ans = '';
       if (isChoice || isJudge) ans = picked || thought;
       else {
        const inps = Array.from(mRoot.querySelectorAll(`.inline-blank-inp[data-blank-for="redo-${qid}"]`));
        ans = inps.length
         ? inps.map((x) => x.value.trim()).join(' ; ')
         : (mRoot.querySelector('#redoAnsInp')?.value || '').trim();
       }
       if (!ans.replace(/[;\s]/g, '')) {
        toast('请先填写答案或选择选项', '△');
        return;
       }
       const submitBtn = mRoot.querySelector('#btnSubmitRedo');
       const res = !isDesktopConnected()
        ? await this._gradeQuestionLocallyOrAi({ ...q, id: qid, stem: rawRedoStem }, ans, thought)
        : await api.post('/api/learn/grade', { question_id: qid, answer: ans, reasoning: thought });
       const fb = mRoot.querySelector('#redoFbBox');
       fb.className = `qa-answer-box ${res.correct ? 'is-ok' : 'is-warn'}`;
       fb.innerHTML =
        buildSolutionBreakdownHTML({
         statusKind: res.correct ? 'ok' : 'wrong',
         ansDisplay: res.expected ?? q.answer ?? '',
         reasonText: res.correct
          ? '回答正确！连对进度 +1。'
          : `${res.feedback || '答案有误'}（${res.cause || '再核对一下'}）`,
         userAnswer: ans,
         userReasoning: thought,
         explanation: res.explanation || q.explanation || '',
         wrongCause: res.correct ? '' : res.cause || '',
         wrongReason: res.correct ? '' : res.cause_reason || res.reason || '',
        }) + this._renderConceptUpdatesHTML(res.concept_updates);
       hydrateInteractiveBlocks(fb, {
        onOpenNote: (title, anchor) => this.app?.openNoteByTitle?.(title, anchor),
       });
       if (submitBtn) submitBtn.textContent = '已提交 · 再做一次';
       requestAnimationFrame(() => {
        fb.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
       });
       window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
       window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'learn_redo' } }));
       toast(res.correct ? '回答正确，连对进度 +1' : `仍需巩固（${res.cause || '再检查一下'}）`, res.correct ? '✓' : '△');
       await this.show();
      };
     },
    });
   };
  });
 }

 async loadSetQuestions(setId) {
  const seq = (this._loadSetSeq = (this._loadSetSeq || 0) + 1);
  this.activeSetId = String(setId || '');
  this.root.querySelectorAll('.kw-lside-item[data-open-set]').forEach((el) => {
   el.classList.toggle('active', String(el.dataset.openSet) === this.activeSetId);
  });
  const arena = this.root.querySelector('#questionArena');
  if (!arena) return;
  let data;
  try {
   data = await api.get(`/api/learn/sets/${setId}`);
  } catch {
   const s = (this.data?.sets || []).find((x) => x.id === setId) || { name: '已同步题集' };
   const qs = (this._offlineQuestions || []).filter((q) => q.set_id === setId);
   data = { ...s, questions: qs };
  }
  if (seq !== this._loadSetSeq) return;
  const allQs = data.questions || [];
  const limit = this._questionRenderLimit || 25;
  const qs = allQs.slice(0, limit);
  const cleanTopicFromSet = String(data.name || '').replace(/\s*[·•-]\s*AI\s*生成.*$/i, '').trim() || '当前主题';

  if (!allQs.length) {
   arena.innerHTML = `
    <div class="kw-arena-head">
     <b>${esc(data.name)}</b>
     <span class="chip">0 题</span>
    </div>
    <div class="kw-arena-empty">
     <div class="muted">该题集暂未收录有效题目（可能上次生成中断或尚未确认入库）</div>
     <button type="button" class="btn sm" id="btnGenForEmptySet">围绕“${esc(cleanTopicFromSet)}”重新生成 4 道题</button>
    </div>
   `;
   arena.querySelector('#btnGenForEmptySet')?.addEventListener('click', () => {
    const inp = this.root.querySelector('#practiceTopicInp');
    if (inp) inp.value = cleanTopicFromSet;
    this.root.querySelector('#btnAiGenQ')?.click();
   });
   return;
  }

  const trTarget = getUiLang();
  const trBtnLabel = trTarget === 'en' ? t('btn.translate_en') : trTarget === 'ja' ? t('btn.translate_ja') : t('btn.translate_zh');
  const setMeta = data.meta && typeof data.meta === 'object' ? data.meta : {};
  const setLic = setMeta.license || (allQs[0]?.source?.match(/CC BY[^）)]*|MIT/i)?.[0] || '');
  const INTERNAL_SRC_CODES = new Set(['ai_generate', 'ai_direct', 'classic_recall', 'markdown_import', 'custom']);
  const rawQSrc = String(allQs[0]?.source || '').trim();
  const setAttr = setMeta.attribution || (rawQSrc && !INTERNAL_SRC_CODES.has(rawQSrc) ? rawQSrc : '');
  const translatableQs = qs.filter((q) => this._needsTranslation(q.stem || '', trTarget));
  const hasTranslatableInSet = translatableQs.length > 0;
  const allVisibleTranslated =
   hasTranslatableInSet &&
   translatableQs.every((q) => this._qShowTranslated.has(String(q.id)) && this._qTranslations.has(`${q.id}:${trTarget}`));

  const prevArenaScroll = this._lastRenderedArenaSetId === String(setId) ? this.root.querySelector('.scroll-page')?.scrollTop || 0 : 0;
  this._lastRenderedArenaSetId = String(setId);
  arena.innerHTML = `
   <div class="kw-arena-head" style="flex-wrap:wrap;gap:8px">
    <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1">
     <b>${esc(data.name)}</b>
     <span class="chip">${allQs.length} 题${allQs.length > qs.length ? ` · 展示前 ${qs.length} 题` : ''}</span>
    </div>
    ${
     hasTranslatableInSet
      ? `<button type="button" class="btn sm" id="btnTranslatePack">${esc(allVisibleTranslated ? t('btn.show_pack_orig') : trBtnLabel)}</button>`
      : ''
    }
   </div>
   ${
    setLic || setAttr
     ? `<div class="tiny" style="padding:0 2px 10px;color:var(--ink-3)">${setAttr ? `署名：${esc(String(setAttr).slice(0, 80))}` : ''}${setLic && setAttr ? ' · ' : ''}${setLic ? `许可：${esc(setLic)}` : ''}</div>`
     : ''
   }
   <div class="kw-q-list">
   ${qs
    .map((q, idx) => {
     const qidStr = String(q.id);
     const trRec = this._qTranslations.get(`${qidStr}:${trTarget}`);
     const showTr = this._qShowTranslated.has(qidStr) && Boolean(trRec);
     const displayStem = showTr ? trRec.stem : q.stem || '';
     const displayOpts =
      showTr && Array.isArray(trRec.options) && trRec.options.length === (q.options || []).length
       ? trRec.options
       : q.options || [];
     const isChoice = Boolean(displayOpts?.length);
     const isJudge = String(q.qtype || '').toLowerCase() === 'judge' && !isChoice;
     const isProg = q.qtype === 'programming';
     const needsTrQ = this._needsTranslation(q.stem || '', trTarget);
     const isBusyTr = this._translatingQids.has(qidStr);
     const stemRes =
      isChoice || isJudge || isProg
       ? { html: renderMarkdown(displayStem).replace(/^<p>|<\/p>\s*$/g, ''), blankCount: 0 }
       : renderStemWithInlineBlanks(displayStem, { qid: q.id, placeholder: '填空作答' });
     const qCodeCtx = detectQuestionCodeContext({
      stem: q.stem || '',
      options: q.options || [],
      concept: q.concept || '',
      setName: data.name || '',
     });
     if (isProg && !qCodeCtx.isCodeQuestion) {
      qCodeCtx.isCodeQuestion = true;
      qCodeCtx.lang = qCodeCtx.lang || 'python';
     }
     const trLic = trRec?.license || setLic;
     const trAttr = trRec?.attribution || q.source || setAttr;
     return `<article class="kw-q-item" data-qbox="${q.id}">
      <div class="qa-stem"><span class="kw-q-num mono">${idx + 1}.</span>${isProg ? '<span class="chip ok" style="margin-right:6px;vertical-align:1px">编程题</span>' : ''}${showTr && !trRec?.untranslated ? '<span class="chip accent" style="margin-right:6px;vertical-align:1px">译文</span>' : ''}${stemRes.html}</div>
      ${
       showTr
        ? `<div class="tiny kw-q-tr-meta" style="margin:-2px 0 8px;color:var(--ink-3);line-height:1.5">${
           trRec?.notice ? `${esc(trRec.notice)} · ` : ''
          }${trAttr ? `署名：${esc(String(trAttr).slice(0, 72))}` : ''}${trLic ? ` · 许可：${esc(trLic)}` : ''}</div>`
        : ''
      }
      ${
       isChoice
        ? `<div class="quiz-opts" style="margin-bottom:8px">${displayOpts
          .map((o, oIdx) => {
           const letter = String.fromCharCode(65 + oIdx);
           const cleanOpt = String(o).replace(/^[A-Da-d][.、)\s]+/, '');
           return `<button type="button" class="quiz-opt" data-pick-q="${q.id}" data-pick-val="${letter}">
            <span class="opt-key">${letter}</span>
            <span style="flex:1">${renderMarkdown(cleanOpt).replace(/^<p>|<\/p>\s*$/g, '')}</span>
           </button>`;
          })
          .join('')}</div>
          <details class="kw-q-thought-fold">
           <summary>记录推演草稿（选填）</summary>
           <textarea class="textarea qa-thought-inp" rows="2" id="qnote-${q.id}" placeholder="记录排除过程或关键推理步骤…"></textarea>
          </details>`
        : isJudge
        ? `<div class="quiz-opts" style="margin-bottom:8px">
            <button type="button" class="quiz-opt" data-pick-q="${q.id}" data-pick-val="正确">
             <span class="opt-key">✓</span>
             <span style="flex:1">正确</span>
            </button>
            <button type="button" class="quiz-opt" data-pick-q="${q.id}" data-pick-val="错误">
             <span class="opt-key">×</span>
             <span style="flex:1">错误</span>
            </button>
           </div>
           <details class="kw-q-thought-fold">
            <summary>记录判断依据（选填）</summary>
            <textarea class="textarea qa-thought-inp" rows="2" id="qnote-${q.id}" placeholder="写下你的判断理由或反例…"></textarea>
           </details>`
        : stemRes.blankCount === 0
        ? `<div class="qa-inline-fallback">
           <input class="input" id="qans-${q.id}" placeholder="输入答案或代数表达式（如 1/3、2*x）">
          </div>`
        : ''
      }
      ${
       qCodeCtx.isCodeQuestion
        ? buildCodePrecheckHTML({
          uid: `set-pre-${q.id}`,
          lang: qCodeCtx.lang,
          starterCode: qCodeCtx.starterCode,
          autoOpen: false,
          showAskAi: true,
         })
        : ''
      }
      <div class="qa-actions-row">
       <button type="button" class="btn sm" data-submit-q="${q.id}">${esc(t('btn.submit_grade'))}</button>
       ${
        needsTrQ || showTr
         ? `<button type="button" class="btn sm ghost" data-translate-q="${q.id}" ${isBusyTr ? 'disabled' : ''}>${esc(
            isBusyTr ? t('btn.translating') : showTr ? t('btn.show_original') : trBtnLabel
           )}</button>`
         : ''
       }
       ${qCodeCtx.isCodeQuestion ? `<button type="button" class="btn sm ghost" data-open-unified-code-q="${q.id}">${esc(t('btn.open_code'))}</button>` : ''}
      </div>
      <div class="qa-answer-box hidden" id="qfb-${q.id}"></div>
     </article>`;
    })
    .join('')}
   </div>
   ${allQs.length > qs.length ? `<div style="text-align:center;margin-top:14px"><button type="button" class="btn sm" id="btnLoadMoreQs">加载更多（剩余 ${allQs.length - qs.length} 题）</button></div>` : ''}
  `;
  arena.querySelector('#btnLoadMoreQs')?.addEventListener('click', () => {
   this._questionRenderLimit = (this._questionRenderLimit || 25) + 25;
   this.loadSetQuestions(setId);
  });
  if (prevArenaScroll > 0) {
   const scroller = this.root.querySelector('.scroll-page');
   if (scroller) scroller.scrollTop = prevArenaScroll;
  }
  arena.querySelector('#btnTranslatePack')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   if (allVisibleTranslated) {
    qs.forEach((q) => this._qShowTranslated.delete(String(q.id)));
    this.loadSetQuestions(setId);
    return;
   }
   btn.disabled = true;
   btn.textContent = t('btn.translating');
   try {
    const res = await api.post(`/api/store/packs/${encodeURIComponent(setId)}/translate`, {
     target_lang: trTarget,
     question_ids: qs.map((q) => String(q.id)),
     limit: qs.length,
    });
    for (const it of res?.items || []) {
     this._qTranslations.set(`${it.question_id}:${trTarget}`, it);
     this._qShowTranslated.add(String(it.question_id));
    }
    const okCnt = (res?.items || []).filter((x) => !x.untranslated).length;
    toast(
     okCnt > 0
      ? `已翻译 ${okCnt} 道题${res?.cached_count ? `（命中缓存 ${res.cached_count} 题）` : ''}`
      : '当前为离线演示模式，仅部分样例题含内置译文；配置在线模型后可翻译整包',
     okCnt > 0 ? '✓' : '△',
     3200
    );
    this.loadSetQuestions(setId);
   } catch (err) {
    btn.disabled = false;
    btn.textContent = trBtnLabel;
    toast(err?.message || '翻译失败，请稍后重试', '✕');
   }
  });
  arena.querySelectorAll('[data-translate-q]').forEach((btn) => {
   btn.onclick = async () => {
    const qid = String(btn.dataset.translateQ || '');
    const cacheKey = `${qid}:${trTarget}`;
    if (this._qShowTranslated.has(qid)) {
     this._qShowTranslated.delete(qid);
     this.loadSetQuestions(setId);
     return;
    }
    if (this._qTranslations.has(cacheKey)) {
     this._qShowTranslated.add(qid);
     this.loadSetQuestions(setId);
     return;
    }
    this._translatingQids.add(qid);
    btn.disabled = true;
    btn.textContent = t('btn.translating');
    try {
     const res = await api.post(`/api/store/packs/${encodeURIComponent(setId)}/translate`, {
      target_lang: trTarget,
      question_ids: [qid],
      limit: 1,
     });
     const it = (res?.items || [])[0];
     if (it) {
      this._qTranslations.set(cacheKey, it);
      this._qShowTranslated.add(qid);
      if (it.untranslated && it.notice) toast(it.notice, '△', 3400);
      else toast(it.cached ? '已加载缓存译文' : '翻译完成（公式与配图已保留）', '✓', 1800);
     }
    } catch (err) {
     toast(err?.message || '翻译失败', '✕');
    } finally {
     this._translatingQids.delete(qid);
     this.loadSetQuestions(setId);
    }
   };
  });
  hydrateInteractiveBlocks(arena, {
   onOpenNote: (t) => this.app.openNoteByTitle(t),
   onAskCodeHelp: (payload) => this._askAiAboutPracticeCode(payload),
  });
  const qMap = Object.fromEntries(qs.map((q) => [String(q.id), q]));
  bindCodePrecheckEvents(arena, {
   apiPost: (p, b) => api.post(p, b),
   getQuestionContext: (box) => {
    const qbox = box.closest('[data-qbox]');
    const q = qMap[String(qbox?.dataset?.qbox || '')];
    return q?.stem || '';
   },
   onAskAi: (payload) => this._askAiAboutPracticeCode(payload),
  });
  const pickedChoice = {};

  arena.querySelectorAll('[data-open-unified-code-q]').forEach((btn) => {
   btn.onclick = () => {
    const q = qMap[String(btn.dataset.openUnifiedCodeQ || '')];
    if (!q) return;
    const ctx = detectQuestionCodeContext({
     stem: q.stem || '',
     options: q.options || [],
     concept: q.concept || '',
     setName: data.name || '',
    });
    const rawStem = String(q.stem || '').trim();
    const safeStem = (() => {
     if (rawStem.length <= 720) return rawStem;
     let cut = rawStem.slice(0, 720);
     if (((cut.match(/(?<!\\)\$/g) || []).length % 2) === 1) {
      const end$ = rawStem.indexOf('$', 720);
      if (end$ > 0 && end$ <= 780) cut = rawStem.slice(0, end$ + 1);
      else {
       const prev$ = cut.lastIndexOf('$');
       if (prev$ > 20) cut = cut.slice(0, prev$).trim();
      }
     }
     return cut + (cut.length < rawStem.length ? '…' : '');
    })();
    this.app.openUnifiedCodePractice?.({
     id: `bank:${q.id}`,
     title: (q.concept || data.name || '题库代码练习').slice(0, 28),
     subject: data.name || '题库习题',
     lang: ctx.lang || 'python',
     stem: safeStem,
     ioExample: q.answer ? `参考核对点：${String(q.answer).slice(0, 120)}` : '',
     hint: q.explanation ? String(q.explanation).slice(0, 180) : '',
     starterCode: ctx.starterCode || '# 在此编写本题解答代码\n',
     stdin: '',
    });
   };
  });

  arena.querySelectorAll('[data-pick-q]').forEach((optBtn) => {
   optBtn.onclick = () => {
    const qid = optBtn.dataset.pickQ;
    pickedChoice[qid] = optBtn.dataset.pickVal;
    arena.querySelectorAll(`[data-pick-q="${qid}"]`).forEach((x) => x.classList.toggle('selected', x === optBtn));
   };
  });

  const submitQuestion = async (qid) => {
   const q = qMap[String(qid)] || {};
   const box = arena.querySelector(`[data-qbox="${qid}"]`);
   const isChoice = Boolean(q.options?.length);
   const isJudge = String(q.qtype || '').toLowerCase() === 'judge' && !isChoice;
   let ans = '';
   let reasoning = '';
   if (isChoice || isJudge) {
    reasoning = (arena.querySelector(`#qnote-${qid}`)?.value || '').trim();
    ans = pickedChoice[qid] || reasoning;
   } else {
    const inlineInps = Array.from(box?.querySelectorAll(`.inline-blank-inp[data-blank-for="${qid}"]`) || []);
    ans = inlineInps.length
     ? inlineInps.map((x) => x.value.trim()).join(' ; ')
     : (arena.querySelector(`#qans-${qid}`)?.value || '').trim();
   }
   if (!ans.replace(/[;\s]/g, '')) {
    toast('请先填写答案或选择选项后再提交判分', '△');
    return;
   }
   const res = isMobileUnconfigured() || String(qid).startsWith('lq_')
    ? await this._gradeQuestionLocallyOrAi(q, ans, reasoning)
    : await api.post('/api/learn/grade', { question_id: qid, answer: ans, reasoning });
   if (isChoice) {
    const expLetter = String(res.expected || q.answer || '').trim().toUpperCase();
    arena.querySelectorAll(`[data-pick-q="${qid}"]`).forEach((b) => {
     const val = b.dataset.pickVal;
     b.classList.remove('selected', 'correct', 'wrong');
     if (expLetter.includes(val)) b.classList.add('correct');
     else if (val === pickedChoice[qid] && !res.correct) b.classList.add('wrong');
    });
   } else if (isJudge) {
    const expRaw = String(res.expected || q.answer || '').trim().toLowerCase();
    const expTrue = /^(?:正确|对|是|true|t|1|yes|✓|√)$/.test(expRaw);
    const expFalse = /^(?:错误|错|否|false|f|0|no|×|✗)$/.test(expRaw);
    const expVal = expTrue ? '正确' : expFalse ? '错误' : '';
    arena.querySelectorAll(`[data-pick-q="${qid}"]`).forEach((b) => {
     const val = b.dataset.pickVal;
     b.classList.remove('selected', 'correct', 'wrong');
     if (expVal && val === expVal) b.classList.add('correct');
     else if (val === pickedChoice[qid] && !res.correct) b.classList.add('wrong');
    });
   }
   const fb = arena.querySelector(`#qfb-${qid}`);
   fb.className = `qa-answer-box ${res.correct ? 'is-ok' : 'is-warn'}`;
   fb.innerHTML =
    buildSolutionBreakdownHTML({
     statusKind: res.correct ? 'ok' : 'wrong',
     ansDisplay: res.expected ?? res.standard_answer ?? q.answer ?? '',
     reasonText: res.correct
      ? res.feedback || '回答正确，思路与结果均符合要求。'
      : `${res.feedback || '结果与标准答案不一致'}${res.cause ? `（错因归类：${res.cause}，已收录错题本）` : ''}`,
     userAnswer: ans,
     userReasoning: reasoning,
     explanation: res.explanation || q.explanation || '',
     wrongCause: res.correct ? '' : res.cause || '',
     wrongReason: res.correct ? '' : res.cause_reason || res.reason || '',
    }) + this._renderConceptUpdatesHTML(res.concept_updates);
   window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
   window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'learn_practice' } }));
   if (!this.offline) {
    api.get('/api/learn/wrong')
     .then((latestWrong) => {
      if (!Array.isArray(latestWrong)) return;
      if (this.data) this.data.wrong = latestWrong;
      const cntEl = this.root?.querySelector('#learnTabSeg [data-t="wrong"] .kw-utab-cnt');
      if (cntEl) cntEl.textContent = String(latestWrong.length);
     })
     .catch(() => {});
   }
  };

  arena.querySelectorAll('[data-submit-q]').forEach((btn) => {
   btn.onclick = () => submitQuestion(btn.dataset.submitQ);
  });
  arena.querySelectorAll('.inline-blank-inp').forEach((inp) => {
   inp.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
     e.preventDefault();
     submitQuestion(inp.dataset.blankFor);
    }
   });
  });
 }
}
