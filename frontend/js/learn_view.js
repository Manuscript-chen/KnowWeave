/* 学习与题库中心：每日规划 / FSRS 3D 镜像翻转卡片 / 习题集导入+AI出题+经典题检索+SymPy判分 / 错题本 / 停车场 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { recordLocalCardReviewForSync, recordLocalPlanCompletionForSync } from './sync_manager.js?v=84';
import { getUiLang, t } from './i18n.js?v=84';
import { ICONS } from './icons.js?v=84';
import { esc, toast, openModal, enhanceSelects } from './ui.js?v=84';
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
import { getSyncedBundle } from './sync_manager.js?v=84';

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
  if (param && typeof param === 'object') {
   if (param.tab) this.tab = param.tab;
   if (param.setId) {
    this.tab = 'practice';
    this.activeSetId = String(param.setId);
   }
  } else if (typeof param === 'string' && ['practice', 'overview', 'wrong', 'drafts'].includes(param)) {
   this.tab = param;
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
   const localDrafts = this._loadLocalDrafts();
   this.data = {
    plan,
    cards,
    wrong,
    sets,
    parking,
    goals,
    recs,
    banks: banksRes?.banks || [],
    drafts: [...(draftsRes || []), ...localDrafts],
    cardIdx: 0,
   };
  } catch {
   const bundle = await getSyncedBundle();
   const lrn = bundle?.learn || {};
   this.offline = true;
   this._offlineQuestions = lrn.questions || [];
   this.data = {
    plan: lrn.plan && Array.isArray(lrn.plan.blocks)
     ? lrn.plan
     : { total_minutes: lrn.profile?.daily_minutes || 60, blocks: [], progress: { done: 0, total: 0, ratio: 0 } },
    cards: lrn.cards || [],
    wrong: lrn.wrong_book || [],
    sets: lrn.question_sets || [],
    parking: lrn.parking || [],
    goals: lrn.goals || [],
    recs: lrn.recommendations || [],
    drafts: this._loadLocalDrafts(),
    cardIdx: 0,
   };
  }
  this.render();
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

 render() {
  const { plan, cards, wrong, sets, parking, goals, recs, drafts = [], cardIdx } = this.data;
  const activeGoals = (goals || []).filter((g) => g && g.active !== false);
  const curCard = cards[cardIdx];

  this.root.innerHTML = `
   <div class="scroll-page kw-learn-page">
    <div class="kw-page-topbar">
     <div class="kw-page-topbar-left">
      <span class="kw-page-title">${esc(t('learn.title'))}</span>
      <div class="kw-underline-tabs" id="learnTabSeg" role="tablist">
       <button type="button" class="kw-utab ${this.tab === 'practice' ? 'on' : ''}" data-t="practice">${esc(t('learn.tab_sets'))} <span class="kw-utab-cnt">${sets.length}</span></button>
       <button type="button" class="kw-utab ${this.tab === 'overview' ? 'on' : ''}" data-t="overview">${esc(t('learn.tab_plan'))} ${cards.length ? `<span class="kw-utab-cnt">${cards.length}</span>` : ''}</button>
       <button type="button" class="kw-utab ${this.tab === 'wrong' ? 'on' : ''}" data-t="wrong">${esc(t('learn.tab_wrong'))} ${wrong.length ? `<span class="kw-utab-cnt">${wrong.length}</span>` : ''}</button>
       <button type="button" class="kw-utab ${this.tab === 'drafts' ? 'on' : ''}" data-t="drafts">${esc(t('learn.tab_drafts'))} ${drafts.length ? `<span class="kw-utab-cnt is-accent">${drafts.length}</span>` : ''}</button>
       <button type="button" class="kw-utab" id="btnLearnOpenStore" data-t="store" title="打开资料商城浏览与一键下载开放题库、竞赛题和课程讲义">${esc(t('learn.tab_store'))}</button>
      </div>
     </div>
     <div class="kw-page-topbar-right">
      <button type="button" class="btn sm ghost" id="btnOpenUnifiedCodeDeck" aria-label="${esc(t('learn.code_deck'))}" title="${esc(t('learn.code_deck'))}">${ICONS.code}<span>${esc(t('learn.code_deck'))}</span></button>
      <button type="button" class="btn sm ghost" id="btnImportMdQ">${esc(t('learn.import_q'))}</button>
      <button type="button" class="btn sm ghost" id="btnLearnGoals">${esc(t('learn.goals'))}${activeGoals.length ? ` (${activeGoals.length})` : ''}</button>
     </div>
    </div>

    <div class="page-wrap kw-learn-wrap">
     ${
      drafts.length && this.tab !== 'drafts'
       ? `<div class="kw-draft-strip">
           <span>有 <b>${drafts.length}</b> 条 AI 生成草稿待确认入库</span>
           <div class="kw-draft-strip-acts">
            <button type="button" class="btn sm ghost" id="btnOpenDraftInboxBanner">逐条审阅</button>
            <button type="button" class="btn sm" id="btnCommitAllDraftsBanner">全部入库</button>
           </div>
          </div>`
       : ''
     }

     ${this.tab === 'overview' ? this.renderOverviewHTML(plan, curCard, cards.length, cardIdx, parking, activeGoals, recs) : ''}
     ${this.tab === 'drafts' ? this.renderDraftsHTML(drafts) : ''}
     ${this.tab === 'practice' ? this.renderPracticeHTML(sets) : ''}
     ${this.tab === 'wrong' ? this.renderWrongHTML(wrong) : ''}
    </div>
   </div>
  `;
  enhanceSelects(this.root);
  this.bindEvents();
 }

 renderDraftsHTML(drafts = []) {
  return `
   <div class="card" style="padding:16px">
    <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:8px">
     <div>
      <b style="font-size:15px">待确认草稿箱 (${drafts.length})</b>
      <div class="tiny" style="margin-top:3px">检查没问题后点确认入库就能正式收进题库或复习卡；原题没给答案的会如实标出待补充，不会擅自编造。</div>
     </div>
     ${drafts.length ? `<button type="button" class="btn sm primary" id="btnDraftCommitAll">✓ 全部确认入库 (${drafts.length})</button>` : ''}
    </div>
    ${
     drafts.length
      ? `<div style="display:grid;gap:10px">
         ${drafts
          .map((d) => {
           const pl = d.payload || {};
           const isCard = d.kind === 'card';
           const qTxt = isCard ? pl.front || d.title : pl.stem || d.title;
           const aTxt = String(isCard ? pl.back || '' : pl.answer || '').trim();
           return `<div class="card" style="padding:12px 14px;background:var(--bg-subtle);display:grid;gap:8px" data-draft-card="${esc(d.id)}">
            <div class="row-between" style="flex-wrap:wrap;gap:6px">
             <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="chip ${isCard ? 'accent' : 'ok'}">${isCard ? '复习卡草稿' : '练习题草稿'}</span>
              ${!aTxt ? `<span class="chip warn">答案待补充（未编造）</span>` : ''}
              ${
               d.source_ref
                ? `<button type="button" class="chip" style="cursor:pointer" data-draft-src-type="${esc(d.source_type || '')}" data-draft-src-ref="${esc(d.source_ref)}">来源：${esc(String(d.source_ref).slice(0, 28))} →</button>`
                : ''
              }
             </div>
             <div style="display:flex;gap:6px">
              <button type="button" class="btn sm primary" data-draft-commit="${esc(d.id)}">✓ 确认入库</button>
              <button type="button" class="btn sm ghost danger" data-draft-del="${esc(d.id)}">丢弃</button>
             </div>
            </div>
            <div>
             <div class="tiny" style="margin-bottom:3px">${isCard ? '卡片正面（可编辑）' : '题目题干（可编辑）'}</div>
             <textarea class="textarea" rows="2" data-draft-edit-q="${esc(d.id)}">${esc(qTxt || '')}</textarea>
            </div>
            <div>
             <div class="tiny" style="margin-bottom:3px">${isCard ? '卡片背面解答（可补充或修改）' : '参考答案（留空则保持待补充）'}</div>
             <textarea class="textarea" rows="2" data-draft-edit-a="${esc(d.id)}" placeholder="暂无标准答案，可在此手动补充…">${esc(aTxt)}</textarea>
            </div>
           </div>`;
          })
          .join('')}
        </div>`
      : `<div class="empty-state" style="padding:36px 16px">草稿箱已经清空啦 ✓ 你在笔记、知识脉络、AI 出题或网课里生成的复习卡和题目，都会先放在这里等你过目确认。</div>`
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

  return `
   <div class="kw-overview-cols">
    <div class="kw-overview-col">
     <div class="card">
      <div class="row-between" style="margin-bottom:10px;gap:8px;flex-wrap:wrap">
       <div style="display:flex;align-items:center;gap:8px">
        <b>今日编排计划 (${plan.total_minutes || 0} 分钟)</b>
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
        : `<div class="tiny" style="line-height:1.55">对话中遇到超纲或暂缓展开的支线概念时，可一键加入此处，避免打断当前主线推导。</div>`
      }
     </div>
    </div>

    <div class="kw-overview-col">
     <div class="card">
      <div class="row-between" style="margin-bottom:12px">
       <b>间隔复习记忆卡</b>
       <span class="chip ${totalCards ? 'warn' : 'ok'}">${totalCards ? `待复习 ${cardIdx + 1} / ${totalCards}` : '今日已清零'}</span>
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
       <div style="display:flex;justify-content:center;gap:8px;margin-top:12px;flex-wrap:wrap">
        <button type="button" class="btn sm" data-rate="1">没想起来</button>
        <button type="button" class="btn sm" data-rate="2">有点吃力</button>
        <button type="button" class="btn sm primary" data-rate="3">记住了</button>
        <button type="button" class="btn sm" data-rate="4">很熟练</button>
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
          <button type="button" class="btn sm" id="btnOverviewAiFlash">AI 提炼新闪卡</button>
          <button type="button" class="btn sm" id="btnOverviewGoPractice">去题库练习 →</button>
         </div>
        </div>
       </div>
      `
      }
     </div>

     <div class="card">
      <div class="row-between" style="margin-bottom:10px">
       <b>结构化学习建议</b>
       <span class="tiny">点击条目直接切入对话</span>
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
        : `<div class="tiny">当前前置基础稳固，可继续按左侧今日计划推进主线概念。</div>`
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
   clean = clean.replace(/^(?:学习新概念|温故复习|复习|补短板|专攻|精学|今日主线)[：:\s·-]+/u, '').trim();
   if (!clean || clean.length < 2 || clean.length > 18) return;
   if (/^(?:练习|刷题|完成|到期|复习卡|\d+\s*道题)/.test(clean)) return;
   if (/(?:学习计划|到期卡|\d+\s*道题)/.test(clean)) return;
   if (!out.includes(clean)) out.push(clean);
  };
  (this.data?.plan?.blocks || []).forEach((b) => push(b.concept || b.title));
  (this.data?.goals || [])
   .filter((g) => g.status !== 'paused')
   .forEach((g) => {
    push(g.subject);
    (g.concepts || []).slice(0, 4).forEach((c) => push(typeof c === 'string' ? c : c?.title || c?.name));
   });
  (this.app?.userTracks || []).forEach((t) => push(t));
  ['数据结构基础', '二叉树与图遍历', 'STM32 中断与外设', 'SQL 联合查询'].forEach(push);
  return out.slice(0, 5);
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
  const cleanLast = String(this._lastPracticeTopic || '').replace(/^(?:学习新概念|温故复习|复习)[：:\s·-]+/u, '').trim();
  const defaultTopic = cleanLast || topics[0] || '二叉树与图遍历';

  return `
   <div class="kw-learn-workbench">
    <aside class="kw-learn-sidebar">
     <div class="kw-lside-section">
      <div class="kw-lside-hd">
       <span>${esc(t('learn.my_sets'))}</span>
       <span class="kw-lside-cnt">${sets.length}</span>
      </div>
      ${
       sets.length
        ? `<div class="kw-lside-list">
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
           </div>`
      }
     </div>

     ${
      banks.length
       ? `<div class="kw-lside-section">
           <div class="kw-lside-hd">
            <span>${esc(t('learn.official_banks'))}</span>
            ${notInstalledCount ? `<button type="button" class="kw-lside-link" id="btnInstallAllBanks">${esc(t('learn.install_all'))}</button>` : `<span class="kw-lside-cnt">${esc(t('learn.ready'))}</span>`}
           </div>
           <div class="kw-lside-list">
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
           <button type="button" class="btn sm ghost" id="btnSidebarGoStore" style="width:100%;margin-top:8px;justify-content:center">${ICONS.archive}<span>浏览资料商城（35+ 套题库与讲义）→</span></button>
          </div>`
       : `<div class="kw-lside-section">
           <button type="button" class="btn sm ghost" id="btnSidebarGoStore" style="width:100%;justify-content:center">${ICONS.archive}<span>浏览资料商城（35+ 套题库与讲义）→</span></button>
          </div>`
     }
    </aside>

    <section class="kw-learn-main">
     <div class="kw-cmd-gen-bar">
      <div class="kw-cmd-gen-row">
       <input class="input kw-cmd-gen-inp" id="practiceTopicInp" value="${esc(defaultTopic)}" placeholder="${esc(t('learn.topic_ph'))}">
       <select class="select" id="practiceTopicCount" style="width:82px" aria-label="生成题量">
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
       <div class="muted">${sets.length ? '从左侧选择题集，或在上方输入主题由 AI 即时出题' : '点击左侧导入官方题库，或在上方输入主题直接开始练习'}</div>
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
     <span class="tiny">${esc(t('learn.wrong_hint'))}</span>
    </div>
    ${
     wrong.length
      ? wrong
        .map(
         (w) => `<div style="padding:14px 0;border-bottom:1px solid var(--line)">
         <div class="row-between">
          <div style="display:flex;gap:6px;align-items:center">
           <span class="chip err">${esc(w.cause || '还没标错因')}</span>
           <span class="tiny mono">累计错 ${w.count || 1} 次 · 连对 ${w.streak || 0}/3</span>
          </div>
          <div style="display:flex;gap:6px">
           <button type="button" class="btn sm" data-analyze-w="${w.question_id}">看看错在哪 + 练一题</button>
           <button type="button" class="btn sm primary" data-redo-w="${w.question_id}">再做一遍</button>
          </div>
         </div>
         <div class="prose" style="margin-top:8px">${renderMarkdown(w.question?.stem || w.stem || '')}</div>
         <div id="wana-${w.question_id}"></div>
        </div>`
        )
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
    await this.app.chat?.daily?.load(true);
   });
  this.root.querySelector('#btnLearnGoals')?.addEventListener('click', openGoals);
  const goFullStore = (e) => {
   this.app.switchView?.('store', { fullView: true, tab: 'all', returnView: 'learn' }, e);
  };
  this.root.querySelector('#btnSidebarGoStore')?.addEventListener('click', goFullStore);
  this.root.querySelector('#btnCardEditGoal')?.addEventListener('click', openGoals);

  this.root.querySelector('#learnTabSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-t]');
   if (!b) return;
   if (b.dataset.t === 'store') {
    goFullStore(e);
    return;
   }
   this.tab = b.dataset.t;
   this.render();
   if (this.tab === 'practice') {
    const sets = this.data?.sets || [];
    const pick = sets.find((s) => String(s.id) === String(this.activeSetId)) || sets.find((s) => Number(s.question_count ?? s.count ?? 0) > 0) || sets[0];
    if (pick?.id) this.loadSetQuestions(pick.id);
   }
  });

  this.root.querySelector('#btnOpenDraftInboxBanner')?.addEventListener('click', () => {
   this.tab = 'drafts';
   this.render();
  });

  const commitAllDrafts = async () => {
   await api.post('/api/learn/drafts/commit-all', {}).catch(() => {});
   const local = this._loadLocalDrafts();
   for (const d of local) {
    if (d.kind === 'card') {
     await api.post('/api/learn/cards', { kind: 'concept', ref_id: d.source_ref || 'draft', front: d.payload?.front || d.title, back: d.payload?.back || '（待补充）' }).catch(() => {});
    }
   }
   this._saveLocalDrafts([]);
   toast('已将全部草稿确认入库', '✓');
   await this.show();
  };
  this.root.querySelector('#btnCommitAllDraftsBanner')?.addEventListener('click', commitAllDrafts);
  this.root.querySelector('#btnDraftCommitAll')?.addEventListener('click', commitAllDrafts);

  this.root.querySelectorAll('[data-draft-commit]').forEach((btn) => {
   btn.onclick = async () => {
    const id = btn.dataset.draftCommit;
    const qVal = this.root.querySelector(`[data-draft-edit-q="${CSS.escape(id)}"]`)?.value?.trim() || '';
    const aVal = this.root.querySelector(`[data-draft-edit-a="${CSS.escape(id)}"]`)?.value?.trim() || '';
    const target = (this.data.drafts || []).find((x) => x.id === id);
    if (!target) return;
    if (String(id).startsWith('ldr_')) {
     const rest = this._loadLocalDrafts().filter((x) => x.id !== id);
     this._saveLocalDrafts(rest);
     if (!this.offline && target.kind === 'card') {
      await api.post('/api/learn/cards', { kind: 'concept', ref_id: target.source_ref || 'draft', front: qVal || target.title, back: aVal || '（待补充）' }).catch(() => {});
     }
    } else {
     const nextPl = target.kind === 'card' ? { ...target.payload, front: qVal, back: aVal } : { ...target.payload, stem: qVal, answer: aVal };
     await api.put(`/api/learn/drafts/${encodeURIComponent(id)}`, { payload: nextPl }).catch(() => {});
     await api.post(`/api/learn/drafts/${encodeURIComponent(id)}/commit`, {});
    }
    toast('已确认入库 ✓', '✓');
    await this.show();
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
    toast('已丢弃该条草稿', '×');
    await this.show();
   };
  });

  this.root.querySelectorAll('[data-draft-src-ref]').forEach((btn) => {
   btn.onclick = () => {
    const tp = btn.dataset.draftSrcType;
    const ref = btn.dataset.draftSrcRef;
    if (tp === 'note' && ref) {
     if (ref.endsWith('.md')) this.app.openNoteByPath(ref);
     else this.app.openNoteByTitle(ref);
    } else if (tp === 'graph') {
     this.app.switchView('graph', ref);
    } else if (tp === 'media') {
     this.app.switchView('media', ref);
    } else if (tp === 'chat' || tp === 'session') {
     this.app.switchView('chat');
    } else if (tp === 'quiz') {
     this.tab = 'practice';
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
    if (isMobileUnconfigured()) {
     const lp = await recordLocalPlanCompletionForSync(idx, done).catch(() => null);
     if (lp) this.data.plan = lp;
    } else {
     try {
      this.data.plan = await api.post('/api/learn/plan/complete', {
       index: idx,
       done,
      });
     } catch {
      const lp = await recordLocalPlanCompletionForSync(idx, done).catch(() => null);
      if (lp) this.data.plan = lp;
     }
    }
    this.render();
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
    if (isMobileUnconfigured()) {
     r = await recordLocalCardReviewForSync(card.id, rating);
    } else {
     try {
      r = await api.post(`/api/learn/cards/${card.id}/review`, { rating });
     } catch (revErr) {
      if (revErr?.isOffline) r = await recordLocalCardReviewForSync(card.id, rating);
      else throw revErr;
     }
    }
    if (rating === 1) {
     this.data.cards.push({ ...card, _requeued: true });
     toast('没想起来没关系，已排到本轮末尾再考一次', '↻', 2400);
    } else {
     toast(r?.offline_queued ? '复习进度已暂存本机，下次同步自动更新到电脑' : `复习进度已更新 · 下次复习 ${(r?.due || '').slice(0, 10)}`, '✓');
    }
    this.data.cardIdx++;
    this.render();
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
   toast('正在根据在学主题提炼复习记忆卡…', '✓');
   try {
    const res = await api.post('/api/learn/ai-arrange', { kind: 'review' });
    await this.show();
    toast(`已生成 ${res.created_cards || 3} 张复习记忆卡`, '✓');
   } catch (err) {
    toast(err?.message || '生成失败', '✕');
    btn.disabled = false;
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
   const n = Number(this.root.querySelector('#practiceTopicCount')?.value || 3);
   const btn = e.currentTarget;
   btn.disabled = true;
   toast(`正在围绕 ${concept} 生成 ${n} 道练习题…`, '✓');
   try {
    const res = await api.post('/api/learn/generate', { concept, n });
    const genQs = res?.questions || [];
    if (genQs.length) {
     await api
      .post('/api/learn/drafts', {
       items: genQs.slice(0, 6).map((q) => ({
        kind: 'card',
        title: String(q.stem || concept).slice(0, 56),
        payload: { front: q.stem || '', back: q.answer || '', concept },
        source_type: 'quiz',
        source_ref: concept,
       })),
      })
      .catch(() => {});
    }
    await this.show();
    if (res?.set?.id) await this.loadSetQuestions(res.set.id);
    toast(`已生成 ${genQs.length || n} 道题，并同步生成对应复习卡草稿待确认`, '✓');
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
   toast(`正在检索整理 ${concept} 经典考题…`, '✓');
   try {
    const res = await api.post('/api/learn/search-classic', { concept, n });
    await this.show();
    if (res?.set?.id) await this.loadSetQuestions(res.set.id);
    toast(`已入库题集：${res.set?.name || concept}`, '✓');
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
      const set = await api.post('/api/learn/sets', { name: mRoot.querySelector('#impSetName').value.trim() });
      const r = await api.post('/api/learn/questions/import', {
       set_id: set.id,
       text: mRoot.querySelector('#impMdText').value,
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
    const ana = await api.post(`/api/learn/wrong/${qid}/analyze`, {});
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
    const rawRedoStem = q.stem || wItem?.stem || '';
    const stemRes = isChoice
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
       <div class="qa-answer-box" id="redoFbBox" style="display:none"></div>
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
       if (isChoice) ans = picked || thought;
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
       const res = await api.post('/api/learn/grade', { question_id: qid, answer: ans });
       const fb = mRoot.querySelector('#redoFbBox');
       fb.style.display = 'block';
       fb.className = `qa-answer-box ${res.correct ? 'is-ok' : 'is-warn'}`;
       fb.innerHTML = buildSolutionBreakdownHTML({
        statusKind: res.correct ? 'ok' : 'wrong',
        ansDisplay: res.expected ?? q.answer ?? '',
        reasonText: res.correct
         ? '回答正确！连对进度 +1。'
         : `${res.feedback || '答案有误'}（${res.cause || '再核对一下'}）`,
        userAnswer: ans,
        userReasoning: thought,
        explanation: res.explanation || q.explanation || '',
       });
       toast(res.correct ? '✓ 回答正确！连对进度 +1' : `✕ 仍需巩固（${res.cause || '再检查一下'}）`, res.correct ? '✓' : '△');
       await this.show();
      };
     },
    });
   };
  });
 }

 async loadSetQuestions(setId) {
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
  const setAttr = setMeta.attribution || allQs[0]?.source || '';
  const translatableQs = qs.filter((q) => this._needsTranslation(q.stem || '', trTarget));
  const hasTranslatableInSet = translatableQs.length > 0;
  const allVisibleTranslated =
   hasTranslatableInSet &&
   translatableQs.every((q) => this._qShowTranslated.has(String(q.id)) && this._qTranslations.has(`${q.id}:${trTarget}`));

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
     const isProg = q.qtype === 'programming';
     const needsTrQ = this._needsTranslation(q.stem || '', trTarget);
     const isBusyTr = this._translatingQids.has(qidStr);
     const stemRes =
      isChoice || isProg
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
      <div class="qa-answer-box" id="qfb-${q.id}" style="display:none"></div>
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
   let ans = '';
   let reasoning = '';
   if (isChoice) {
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
   const res = await api.post('/api/learn/grade', { question_id: qid, answer: ans });
   if (isChoice) {
    const expLetter = String(res.expected || q.answer || '').trim().toUpperCase();
    arena.querySelectorAll(`[data-pick-q="${qid}"]`).forEach((b) => {
     const val = b.dataset.pickVal;
     b.classList.remove('selected', 'correct', 'wrong');
     if (expLetter.includes(val)) b.classList.add('correct');
     else if (val === pickedChoice[qid] && !res.correct) b.classList.add('wrong');
    });
   }
   const fb = arena.querySelector(`#qfb-${qid}`);
   fb.style.display = 'block';
   fb.className = `qa-answer-box ${res.correct ? 'is-ok' : 'is-warn'}`;
   fb.innerHTML = buildSolutionBreakdownHTML({
    statusKind: res.correct ? 'ok' : 'wrong',
    ansDisplay: res.expected ?? res.standard_answer ?? q.answer ?? '',
    reasonText: res.correct
     ? res.feedback || '回答正确，思路与结果均符合要求。'
     : `${res.feedback || '结果与标准答案不一致'}${res.cause ? `（错因归类：${res.cause}，已收录错题本）` : ''}`,
    userAnswer: ans,
    userReasoning: reasoning,
    explanation: res.explanation || q.explanation || '',
   });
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
