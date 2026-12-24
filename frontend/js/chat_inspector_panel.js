/* 对话工作台子模块：右侧透视栏 / 逻辑链图谱 / 代码练习台 IDE / 教学参数调校弹窗 */
import { api } from './api.js?v=84';
import { getPendingSyncConflicts } from './sync_manager.js?v=84';
import { MATH_META, esc, toast, openModal, enhanceSelects, animatePanelToggle, composeControllerMethods } from './ui.js?v=84';
import { isReducedMotion, scaledMs } from './motion.js?v=84';
import { ICONS } from './icons.js?v=84';
import { renderMarkdown, renderInlineMath } from './markdown.js?v=84';
import { mountVSCodeIDE, guessLangFromPath } from './code_ide.js?v=84';
import { DEFAULT_CODE_EXERCISES, loadQuestionBankCodeExercises, detectCodePracticeNeed } from './code_practice_deck.js?v=84';

export const MEM_PLAIN_LABELS = {
 v0: '只记本轮（无跨会话记忆）',
 v1: '自动记事实（类似 ChatGPT 记忆）',
 v2: '可编辑记忆本（Markdown 记忆文件）',
 v3: '分层长期记忆（核心档+归档检索）',
 v4: '时序状态追踪（旧难点自动标过期）',
 v5: '卡片盒关联记忆（概念卡片网络）',
 v6: '混合记忆（画像+图谱+错题，推荐）',
};

const MODE_MAP = {
 ...Object.fromEntries(MATH_META.modes.map((m) => [m.value, m])),
 project: { value: 'project', label: '工程项目模式' },
};
const STRICT_MAP = Object.fromEntries(MATH_META.strictness.map((s) => [s.value, s]));
const VIS_MAP = Object.fromEntries(MATH_META.visual.map((v) => [v.value, v]));

class _ChatInspectorPanel {
 async ensureBankCodeExercisesMerged() {
  if (this._codeDeckBankLoaded) return;
  this._codeDeckBankLoaded = true;
  const bankItems = await loadQuestionBankCodeExercises();
  if (!bankItems.length) return;
  const existingIds = new Set(this.codeDeck.map((x) => x.id));
  const fresh = bankItems.filter((x) => !existingIds.has(x.id));
  if (fresh.length) {
   this.codeDeck.push(...fresh);
   if (this.inspectorOpen && this.inspectorTab === 'code') {
    this.refreshInspector();
   }
  }
 }

 getActiveCodeExercise() {
  if (!this.codeDeck.length) {
   this.codeDeck = DEFAULT_CODE_EXERCISES.map((x) => ({ ...x }));
  }
  const idx = Math.max(0, Math.min(this.codeDeck.length - 1, Number(this.codeDeckIdx) || 0));
  this.codeDeckIdx = idx;
  return this.codeDeck[idx];
 }

 _syncActiveCodeFileFromDeck(sid) {
  if (!sid) return;
  const st = this.slotState(sid);
  const ex = this.getActiveCodeExercise();
  if (!st || !ex) return;
  const savedDraft = this._codeDrafts.get(ex.id);
  st.activeCodeFile = {
   path: ex.path || 'practice/exercise.py',
   source: 'deck',
   exerciseId: ex.id,
   language: ex.lang || 'python',
   content: savedDraft !== undefined ? savedDraft : ex.starterCode || '',
   stdin: ex.stdin || '',
   lastResult: null,
  };
 }

 openCodePracticeDeck({ exercise = null, index = null, autoTriggered = false, triggerMsgId = '' } = {}) {
  const sid = this.focusedSessionId() || this.activeSid;
  if (exercise && typeof exercise === 'object') {
   const existIdx = this.codeDeck.findIndex(
    (x) => (exercise.id && x.id === exercise.id) || (exercise.title && x.title === exercise.title)
   );
   if (existIdx >= 0) {
    this.codeDeck[existIdx] = { ...this.codeDeck[existIdx], ...exercise, autoTriggered: Boolean(autoTriggered) };
    this.codeDeckIdx = existIdx;
   } else {
    this.codeDeck.unshift({ ...exercise, autoTriggered: Boolean(autoTriggered) });
    this.codeDeckIdx = 0;
   }
  } else if (typeof index === 'number' && Number.isFinite(index)) {
   this.codeDeckIdx = Math.max(0, Math.min(this.codeDeck.length - 1, index));
  }
  if (autoTriggered && triggerMsgId) {
   this._autoCodeTriggeredBy = triggerMsgId;
  }
  this._hasPendingAutoCode = false;
  this._syncActiveCodeFileFromDeck(sid);
  const isClosing = Boolean(document.getElementById('chatInspector')?.classList.contains('is-closing'));
  this._inspAnimSeq = (this._inspAnimSeq || 0) + 1;
  try { this._inspCloseAnim?.cancel?.(); } catch {}
  this._inspCloseAnim = null;
  const wasOpen = this.inspectorOpen && !isClosing;
  this.inspectorOpen = true;
  this.inspectorTab = 'code';
  this.inspectorDesktopCollapsed = false;
  this.inspectorMobileCollapsed = false;
  if (!Number.isFinite(this.inspectorMobileHeightVh) || this.inspectorMobileHeightVh < 44 || (this.inspectorMobileHeightVh > 66 && this.inspectorMobileHeightVh < 90)) {
   this.inspectorMobileHeightVh = 54;
  }
  if (!wasOpen) this._pendingInspectorEnterAnim = true;
  this.ensureBankCodeExercisesMerged();
  this.render();
 }

 stepCodeDeck(delta) {
  const n = this.codeDeck.length;
  if (!n || this._steppingCodeDeck) return;
  const oldBody = document.querySelector('#vscProblemRefCard .vsc-problem-body');
  const shouldAnim = !isReducedMotion() && oldBody && getComputedStyle(oldBody).display !== 'none' && typeof oldBody.animate === 'function';
  const commitStep = (animateIn = false) => {
   this.codeDeckIdx = (this.codeDeckIdx + delta + n) % n;
   this._syncActiveCodeFileFromDeck(this.focusedSessionId() || this.activeSid);
   this.refreshInspector();
   if (animateIn) {
    requestAnimationFrame(() => {
     const nextBody = document.querySelector('#vscProblemRefCard .vsc-problem-body');
     if (nextBody && getComputedStyle(nextBody).display !== 'none' && typeof nextBody.animate === 'function') {
      nextBody.animate(
       [
        { opacity: 0, transform: 'translate3d(0, 18px, 0) scale(0.985)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
       ],
       { duration: scaledMs(230), easing: 'cubic-bezier(0.22, 1.08, 0.36, 1)' }
      );
     }
    });
   }
  };
  if (!shouldAnim) {
   commitStep(false);
   return;
  }
  this._steppingCodeDeck = true;
  const anim = oldBody.animate(
   [
    { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
    { opacity: 0, transform: 'translate3d(0, 16px, 0) scale(0.985)' },
   ],
   { duration: scaledMs(140), easing: 'cubic-bezier(0.4, 0, 1, 1)', fill: 'forwards' }
  );
  anim.finished.catch(() => {}).finally(() => {
   this._steppingCodeDeck = false;
   commitStep(true);
  });
 }

 maybeAutoTriggerCodePractice(sid) {
  const st = this.slotState(sid);
  if (!st || !Array.isArray(st.messages) || !st.messages.length) return false;
  const lastAi = [...st.messages].reverse().find((m) => m.role === 'assistant' && String(m.content || '').trim());
  if (!lastAi) return false;
  const triggerKey = String(lastAi.id || `${sid}:${st.messages.length}`);
  if (this._autoCodeDismissedIds.has(triggerKey) || this._autoCodeTriggeredBy === triggerKey) return false;
  const lastUser = [...st.messages].reverse().find((m) => m.role === 'user');
  const curSess = this.getSession(sid);
  const detected = detectCodePracticeNeed(lastAi.content, lastUser?.content || '', curSess?.title || '');
  if (!detected) return false;
  this._autoCodeTriggeredBy = triggerKey;
  const existIdx = this.codeDeck.findIndex(
   (x) => (detected.id && x.id === detected.id) || (detected.title && x.title === detected.title)
  );
  if (existIdx >= 0) {
   this.codeDeck[existIdx] = { ...this.codeDeck[existIdx], ...detected, autoTriggered: true };
   this.codeDeckIdx = existIdx;
  } else {
   this.codeDeck.unshift({ ...detected, autoTriggered: true });
   this.codeDeckIdx = 0;
  }
  this._syncActiveCodeFileFromDeck(sid);
  // 若用户已主动打开代码练习面板则原地刷新题目；未打开时不强行弹面板挤占对话屏，仅亮起顶栏按钮与轻提示
  if (this.inspectorOpen && this.inspectorTab === 'code') {
   this.refreshInspector();
  } else {
   this._hasPendingAutoCode = true;
   document.getElementById('btnToggleCodeWs')?.classList.add('accent');
   toast('配套代码练习题已备好，点上方 </> 代码练习 就能试跑', '◈', 3200);
  }
  return true;
 }

 /* ==================== 右侧知识逻辑链、代码练习、学习大纲与参考侧栏 ==================== */
 async ensureCodeWorkspaceLoaded(sid, force = false) {
  if (!sid) return;
  const st = this.slotState(sid);
  if (!st.workspaceFiles || force) {
   try {
    st.workspaceFiles = await api.get(`/api/harness/workspace/files?session_id=${encodeURIComponent(sid)}`);
   } catch {
    st.workspaceFiles = { workspace_files: [], session_attachments: [], recent_notes: [] };
   }
  }
  const wsList = st.workspaceFiles?.workspace_files || [];
  const attList = (st.workspaceFiles?.session_attachments || []).filter((a) => a.filename);
  if (!st.activeCodeFile && (wsList.length || attList.length)) {
   const firstPath = attList[0]?.filename || wsList[0]?.path;
   if (firstPath) {
    try {
     const f = await api.get(
      `/api/harness/workspace/file?path=${encodeURIComponent(firstPath)}&session_id=${encodeURIComponent(sid)}`
     );
     st.activeCodeFile = {
      path: f.path,
      source: f.source,
      language: f.language || 'python',
      content: f.content || '',
      lastResult: null,
     };
    } catch {}
   }
  }
 }

 _extractCodeProblemStem(sid) {
  const st = this.slotState(sid);
  const msgs = Array.isArray(st?.messages) ? st.messages : [];
  for (let i = msgs.length - 1; i >= 0; i--) {
   const raw = String(msgs[i]?.content || '');
   if (!raw) continue;
   const quizMatch = raw.match(/```quiz\s*([\s\S]*?)```/i);
   if (quizMatch) {
    try {
     const qObj = JSON.parse(quizMatch[1].trim());
     if (qObj?.stem) {
      const opts = Array.isArray(qObj.options) && qObj.options.length ? `\n${qObj.options.join('  |  ')}` : '';
      return { title: qObj.concept ? `当前题目 · ${qObj.concept}` : '当前互动题面', text: String(qObj.stem).trim() + opts };
     }
    } catch {}
   }
  }
  for (let i = msgs.length - 1; i >= 0; i--) {
   const m = msgs[i];
   if (m?.role === 'user' && String(m.content || '').trim()) {
    return { title: '当前提问 / 题目要求', text: String(m.content).trim().slice(0, 420) };
   }
  }
  const s = this.getSession(sid);
  if (s?.topic || (s?.title && s.title !== '新对话')) {
   return { title: '当前学习主题', text: `${s.topic || s.title}（在上方对话发题或出题后，可在此上下对照边看题边写代码）` };
  }
  return null;
 }

 renderInspectorHTML(sid) {
  const s = this.getSession(sid);
  const st = this.slotState(sid);
  const ctx = st.context;
  const allSrc = [];
  const citeMid = this._highlightCiteMid;
  const citeMsg = citeMid ? st.messages.find((m) => m.id === citeMid && Array.isArray(m.meta?.sources) && m.meta.sources.length) : null;
  if (citeMsg) {
   citeMsg.meta.sources.forEach((src, idx) => {
    allSrc.push({ ...src, n: Number(src.n || idx + 1) });
   });
  } else {
   for (const m of st.messages) {
    (m.meta?.sources || []).forEach((src, idx) => {
     const normN = Number(src.n || idx + 1);
     if (!allSrc.some((x) => Number(x.n) === normN && x.ref === src.ref && x.title === src.title)) {
      allSrc.push({ ...src, n: normN });
     }
    });
   }
  }
  // 仅保留当前活动面板：知识逻辑链 / 代码练习 / 参考来源（点击回答中的 [1] 引文角标时切换）
  if (this.inspectorTab !== 'logic' && this.inspectorTab !== 'code' && this.inspectorTab !== 'sources') {
   this.inspectorTab = 'logic';
  }
  const panelLabel =
   this.inspectorTab === 'code' ? '代码练习' : this.inspectorTab === 'sources' ? '参考来源' : '知识逻辑链';
  let body = '';

  if (this.inspectorTab === 'logic') {
   body = this.logicDagPlugin.renderCanvasHTML(sid);
  } else if (this.inspectorTab === 'code') {
   this.ensureBankCodeExercisesMerged();
   if (!st.workspaceFiles && !st._loadingWs) {
    st._loadingWs = true;
    this.ensureCodeWorkspaceLoaded(sid).finally(() => {
     st._loadingWs = false;
     if (this.inspectorOpen && this.inspectorTab === 'code') this.refreshInspector();
    });
   }
   const curEx = this.getActiveCodeExercise();
   if (!st.activeCodeFile && curEx) {
    this._syncActiveCodeFileFromDeck(sid);
   }
   const totalDeck = this.codeDeck.length || 1;
   const deckPos = (this.codeDeckIdx || 0) + 1;
   // 窄屏默认折叠题面以保证代码编辑器首屏直接可见，点「展开题面 ▾」随时看题；桌面端保持展开
   if (st._codeProbCollapsed === undefined) {
    st._codeProbCollapsed = (window.innerWidth || 1280) <= 860;
   }
   const refOpen = st._codeProbCollapsed !== true;
   const probRefHTML = curEx
    ? `<div class="vsc-problem-ref vsc-deck-card ${refOpen ? 'is-open' : ''}" id="vscProblemRefCard">
        <div class="vsc-deck-nav">
         <div style="display:flex;align-items:center;gap:5px;min-width:0;flex:1;flex-wrap:wrap">
          <button type="button" class="btn sm ghost" id="btnDeckPrev" title="上一道代码练习">← 上一题</button>
          <span class="vsc-deck-counter mono">第 ${deckPos} / ${totalDeck} 题</span>
          <button type="button" class="btn sm ghost" id="btnDeckNext" title="翻到下一道代码练习">下一题 →</button>
          ${curEx.subject ? `<span class="chip">${esc(curEx.subject)}</span>` : ''}
          ${curEx.autoTriggered ? `<span class="chip accent vsc-deck-auto-badge">✦ 对话节点自动弹出</span>` : ''}
         </div>
         <button type="button" class="btn sm ghost" id="btnToggleVscProb" aria-expanded="${refOpen}"><span>${refOpen ? '收起题面' : '展开题面'}</span><svg class="kw-fold-chev ${refOpen ? 'is-open' : ''}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></button>
        </div>
        <div class="vsc-problem-body" ${refOpen ? '' : 'style="display:none"'}>
         <div class="vsc-deck-title">${esc(curEx.title)}</div>
         <div class="vsc-deck-stem prose">${renderMarkdown(curEx.stem || '')}</div>
         ${curEx.ioExample ? `<pre class="vsc-deck-io mono">${esc(curEx.ioExample)}</pre>` : ''}
         ${
          curEx.hint
           ? `<details class="vsc-deck-hint"><summary>思路提示</summary><div class="tiny" style="margin-top:4px;line-height:1.5">${esc(curEx.hint)}</div></details>`
           : ''
         }
        </div>
       </div>`
    : `<div class="vsc-problem-empty tiny">提示：题面与编辑器上下同屏显示，可拖动调高。</div>`;
   body = `
    <div class="vsc-inspector-wrap">
     ${probRefHTML}
     <div id="inspVSCodeHost"></div>
    </div>
   `;
  } else if (this.inspectorTab === 'lesson') {
   const ls = st.lesson;
   body = ls
    ? `<div style="font-weight:600;font-size:14px;margin-bottom:10px">${esc(ls.title || '本节学习大纲')}</div>
      <div class="tiny" style="margin-bottom:8px">点击任意步骤可让导师针对该步展开细讲：</div>
      <div style="display:grid;gap:6px">
       ${(ls.main || [])
        .map(
         (m, i) => `<button type="button" class="card" data-ask-step="${esc(m)}" style="text-align:left;padding:9px 11px;display:flex;gap:8px;align-items:flex-start">
          <span class="mono tiny" style="color:var(--accent);margin-top:2px">0${i + 1}</span>
          <span style="font-size:13px;line-height:1.5">${esc(m)}</span>
         </button>`
        )
        .join('')}
      </div>
      ${
       ls.branches?.length
        ? `<div class="tiny" style="margin:14px 0 6px">可拓展支线（点击追问）</div>
         <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${ls.branches.map((b) => `<button type="button" class="btn sm" data-ask-step="${esc(b)}">${esc(b)}</button>`).join('')}
         </div>`
        : ''
      }
      ${
       ls.parking?.length
        ? `<div class="tiny" style="margin:14px 0 6px">暂存进阶概念（学完主线再看）</div>
         <div style="display:flex;gap:6px;flex-wrap:wrap">${ls.parking.map((p) => `<span class="chip idea">${esc(p)}</span>`).join('')}</div>`
        : ''
      }`
    : `<div class="card" style="padding:16px">
       <div style="font-weight:600;margin-bottom:6px">还没有生成本节学习大纲</div>
       <div class="tiny" style="line-height:1.7;margin-bottom:12px">
        开启<b>导师带学</b>模式提问后，AI 会先为你规划清晰的知识主线、选学支线与超纲暂存项，点击任意步骤就能逐层深挖。
       </div>
       <button type="button" class="btn sm primary" id="btnInspStartTutor">切换为导师带学模式</button>
      </div>`;
  } else if (this.inspectorTab === 'sources') {
   const hiNum = this._highlightCiteNum;
   body = `
    <div data-insp-sources-panel="1">
     <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px">
      <span class="tiny">点击引用来源可查看摘录${hiNum ? ` · 已定位到 [${hiNum}]` : ''}</span>
      <button type="button" class="btn sm ghost" data-insp-tab="logic">返回逻辑链</button>
     </div>
     ${
      allSrc.length
       ? allSrc
         .map((src, idx) => {
          const srcNum = Number(src.n || idx + 1);
          const isHi = Boolean(hiNum && srcNum === Number(hiNum));
          return `<div class="card ${isHi ? 'is-cite-highlighted' : ''}" data-source-num="${srcNum}" ${isHi ? 'aria-current="true"' : ''} style="padding:10px 12px;margin-bottom:8px;${isHi ? 'border-color:var(--accent);background:var(--accent-soft)' : ''}">
           <div style="font-weight:500"><span class="mono" style="color:var(--accent)">[${srcNum}]</span> ${esc(src.title || '参考来源')}</div>
           <div class="tiny" style="margin-top:4px;line-height:1.6">${esc(src.text || '')}</div>
          </div>`;
         })
         .join('')
       : `<div class="card" style="padding:16px">
          <div style="font-weight:600;margin-bottom:6px">当前对话未引用外部资料</div>
          <div class="tiny" style="line-height:1.7;margin-bottom:12px">
           你可以把课程讲义、教材章节或个人笔记加入知识库，然后在输入框上方点击<b>知识库</b>绑定到当前会话，回答就会附带可溯源的出处编号。
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
           <button type="button" class="btn sm primary" id="btnInspGoKB">上传教材或讲义</button>
           <button type="button" class="btn sm" id="btnInspGoNotes">打开笔记</button>
          </div>
         </div>`
     }
    </div>`;
  } else if (this.inspectorTab === 'pack' || this.inspectorTab === 'subs') {
   const subsBlock = st.subsessions.length
    ? `<div style="margin-bottom:12px">
       <div class="tiny" style="margin-bottom:6px;font-weight:600">独立解题与探讨分支 (${st.subsessions.length})</div>
       ${st.subsessions
        .map(
         (sub) => `<div class="card" style="padding:9px 11px;margin-bottom:6px;cursor:pointer" data-insp-sub="${esc(sub.id)}">
         <div class="row-between"><b style="font-size:12.5px">${esc(sub.title)}</b><span class="chip accent">双栏打开</span></div>
         <div class="tiny" style="margin-top:3px">模式：${esc(MODE_MAP[sub.mode]?.label || sub.mode)}</div>
        </div>`
        )
        .join('')}
      </div>`
    : '';
   if (!ctx || !ctx.stages) {
    body = `
     ${subsBlock}
     <div class="card" style="padding:16px">
      <div style="font-weight:600;margin-bottom:6px">自动关联你的学习记忆</div>
      <div class="tiny" style="line-height:1.7;margin-bottom:12px">
       你发送问题后，知络会自动检索你学过的概念、近期错题与学段专业画像，让讲解贴合你的知识背景。
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
       <button type="button" class="btn sm" id="btnInspEditProfile">修改个人与讲解偏好</button>
       <button type="button" class="btn sm ghost" id="btnInspForkNow">从当前进度分叉</button>
      </div>
     </div>`;
   } else {
    const keptList = (ctx.kept || []).filter((k) => k.title && k.title !== 'learner_profile');
    const protList = (ctx.protected || []).filter((p) => p.title && p.title !== 'learner_profile');
    body = `
     ${subsBlock}
     <div class="card" style="padding:12px 14px;margin-bottom:10px">
      <div class="row-between" style="margin-bottom:6px">
       <b style="font-size:13px">本轮已关联的学习背景</b>
       <span class="chip ${ctx.cached ? 'ok' : 'accent'}">${ctx.cached ? '缓存命中' : `${ctx.ms || 0} ms`}</span>
      </div>
      ${
       protList.length || keptList.length
        ? `<div style="display:grid;gap:5px;margin-top:8px">
           ${protList.map((p) => `<div class="tiny" style="color:var(--ink)">· 核心背景：${renderInlineMath(p.title)}</div>`).join('')}
           ${keptList.map((k) => `<div class="row-between tiny" style="color:var(--ink)"><span>· ${esc(k.title)}</span><span class="chip">相关度 ${k.score || 1}/3</span></div>`).join('')}
          </div>`
        : `<div class="tiny">本轮为通用推演，未命中特定历史错题或旧笔记。随着学习积累，系统会自动串联相关概念。</div>`
      }
     </div>
     <details class="tool-card">
      <summary><span>查看底层检索筛选明细</span><span class="tiny" style="margin-left:auto">展开</span></summary>
      <div style="padding:10px">
       ${(ctx.stages || [])
        .map(
         (stg) => `<div class="funnel-stage">
         <div>
          <div style="font-weight:500">${esc(stg.name)}</div>
          <div class="tiny">${esc(stg.detail || '')}</div>
         </div>
         <div class="f-num">${esc(stg.count)}${stg.unit ? ` <span class="tiny">${esc(stg.unit)}</span>` : ''}</div>
        </div>`
        )
        .join('')}
      </div>
     </details>
    `;
   }
  }

  const isFullMob = !this.inspectorMobileCollapsed && this.inspectorMobileHeightVh >= 90;
  return `
   <div class="insp-resize-bar hide-on-mobile" id="inspResizeBar" title="左右拖动调宽，松手吸附收起 / 标准 / 半屏（双击恢复标准宽度）"><i></i></div>
   <button type="button" class="insp-collapsed-strip hide-on-mobile" id="btnExpandInspStrip" title="展开${esc(panelLabel)}">
    <span class="insp-strip-chev">‹</span>
    <span class="insp-strip-lbl">${esc(panelLabel)}</span>
   </button>
   <div class="insp-sheet-handle" id="inspHandle" title="按住上下拖动，松手吸附标题条 / 半屏 / 全屏">
    <span class="handle-bar"></span>
    <span class="tiny" id="inspHandleHintTxt" style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${
     this.inspectorMobileCollapsed
      ? this.inspectorTab === 'code'
        ? '代码练习已收起'
        : this.inspectorTab === 'sources'
        ? '参考来源已收起'
        : '逻辑链已收起'
      : this.inspectorTab === 'code'
      ? '上下拖动吸附 · 代码练习'
      : this.inspectorTab === 'sources'
      ? '上下拖动吸附 · 参考来源'
      : '上下拖动吸附 · 逻辑链'
    }</span>
    <div style="margin-left:auto;display:flex;align-items:center;gap:4px;flex:none">
     <button type="button" class="btn sm ghost" id="btnCollapseMobSheet" data-open-dir="up" aria-expanded="${!this.inspectorMobileCollapsed}" style="height:24px;min-height:24px;padding:0 8px;font-size:12px"><span>${
      this.inspectorMobileCollapsed ? '展开' : '收起'
     }</span><svg class="kw-fold-chev dir-up ${this.inspectorMobileCollapsed ? '' : 'is-open'}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></button>
     <button type="button" class="btn sm ghost" id="btnFullMobSheet" style="height:24px;min-height:24px;padding:0 8px;font-size:12px;${
      this.inspectorMobileCollapsed ? 'display:none' : ''
     }">${isFullMob ? '还原' : '全屏'}</button>
     <button type="button" class="icon-btn" id="btnCloseInsp" title="关闭面板" aria-label="关闭面板" style="width:28px;height:28px">${ICONS.close}</button>
    </div>
   </div>
   <div class="insp-tabs insp-clean-bar" data-edge-fade="x">
    <span class="insp-clean-title">${esc(panelLabel)}</span>
    <span class="tiny hide-on-mobile" style="margin-left:6px">${this.inspectorTab === 'code' ? '边看题边写代码，直接用本机环境试跑' : '点卡片看推导细节、查资料，或顺着节点开新分支'}</span>
    <button type="button" class="icon-btn hide-on-mobile" id="btnToggleWideInsp" title="${
     this.inspectorWide ? '收窄侧栏' : '展宽侧栏'
    }" aria-label="${this.inspectorWide ? '收窄侧栏' : '展宽侧栏'}" style="margin-left:auto;width:26px;height:26px;font-size:12px">${this.inspectorWide ? '⇥' : '⇤'}</button>
    <button type="button" class="icon-btn hide-on-mobile" id="btnCloseInspDesktop" title="收起侧栏" aria-label="收起侧栏" style="width:26px;height:26px">${ICONS.close}</button>
   </div>
   <div class="insp-body ${this.inspectorTab === 'logic' ? 'is-canvas-mode' : ''} ${this.inspectorTab === 'code' ? 'is-code-mode' : ''}" ${this.inspectorTab === 'logic' || this.inspectorTab === 'code' ? '' : 'data-edge-fade="y"'}>${body}</div>
  `;
 }

 async jumpToLogicNodeDialogue(sid, node) {
  if (!node) return;
  if (!node.message_id && node.starter_prompt) {
   await this.sendMessage(sid, node.starter_prompt);
   return;
  }
  let targetSid = node.target_session_id || sid;
  if (targetSid !== sid && targetSid !== this.splitSid) {
   await this.selectSession(targetSid);
  }
  const slotIdx = targetSid === this.splitSid ? 1 : 0;
  const scrollBox = document.getElementById(`scroll-${slotIdx}`);
  const msgsBox = document.getElementById(`msgs-${slotIdx}`);
  if (!scrollBox || !msgsBox) return;

  const targetMid = String(node.message_id || '');
  let msgRow = targetMid ? msgsBox.querySelector(`.msg-row[data-mid="${CSS.escape(targetMid)}"]`) : null;
  if (!msgRow && targetMid) {
   msgRow = Array.from(msgsBox.querySelectorAll('.msg-row[data-turn-mids]')).find((row) =>
    (row.dataset.turnMids || '').split(',').includes(targetMid)
   );
  }
  if (!msgRow) {
   toast('已定位到当前会话上下文', '◎');
   return;
  }

  let focusEl = msgRow;
  if (node.anchor_kind === 'quiz') {
   focusEl = msgRow.querySelector('.qa-card') || msgRow;
  } else if (node.anchor_kind === 'code') {
   focusEl = msgRow.querySelector('.code-wrap, .code-precheck-details') || msgRow;
  } else if (node.anchor_text) {
      const probe = String(node.anchor_text).replace(/[「」『』#*`]/g, '').trim().slice(0, 14).toLowerCase();
   if (probe.length >= 2) {
    const subHit = Array.from(msgRow.querySelectorAll('h1, h2, h3, h4, li, strong, p')).find((el) =>
     (el.textContent || '').toLowerCase().includes(probe)
    );
    if (subHit) focusEl = subHit;
   }
  }

  if (window.innerWidth <= 920 && this.inspectorOpen) {
   this.inspectorOpen = false;
   this.render();
   setTimeout(() => this.jumpToLogicNodeDialogue(targetSid, node), 60);
   return;
  }

  const targetSt = this.slotState(targetSid);
  targetSt.userScrolledUp = true;
  targetSt._progScrollUntil = performance.now() + 500;

  const scRect = scrollBox.getBoundingClientRect();
  const elRect = focusEl.getBoundingClientRect();
  const nextTop = scrollBox.scrollTop + (elRect.top - scRect.top) - Math.max(56, scRect.height * 0.22);
  scrollBox.scrollTo({ top: Math.max(0, nextTop), behavior: 'smooth' });

  msgsBox.querySelectorAll('.logic-jump-highlight').forEach((el) => el.classList.remove('logic-jump-highlight'));
  focusEl.classList.add('logic-jump-highlight');
  setTimeout(() => focusEl.classList.remove('logic-jump-highlight'), 2200);
 }

 refreshInspector() {
  const el = document.getElementById('chatInspector');
  if (!el) return;
  const prevScroll = el.querySelector('.insp-body')?.scrollTop || 0;
  el.innerHTML = this.renderInspectorHTML(this.focusedSessionId());
  if (prevScroll > 0) {
   const nextBody = el.querySelector('.insp-body');
   if (nextBody) nextBody.scrollTop = prevScroll;
  }
  this.bindInspectorEvents();
 }

 closeInspectorAnimated({ markManual = true } = {}) {
  const seq = (this._inspAnimSeq = (this._inspAnimSeq || 0) + 1);
  const el = document.getElementById('chatInspector');
  const bd = document.getElementById('inspBackdrop');
  const commitClose = () => {
   if (seq !== this._inspAnimSeq) return;
   this._inspCloseAnim = null;
   const curSid = this.focusedSessionId();
   if (markManual) {
    if (!this._inspManualClosedSids) this._inspManualClosedSids = new Set();
    if (curSid) this._inspManualClosedSids.add(curSid);
    if (this.inspectorTab === 'code') {
     if (this._autoCodeTriggeredBy) {
      this._autoCodeDismissedIds.add(this._autoCodeTriggeredBy);
     }
     this.inspectorTab = 'logic';
     this._codeWsManualClosed = true;
    }
   }
   this.inspectorOpen = false;
   this.inspectorMobileCollapsed = false;
   this._inspUserManualOpen = false;
   this.render();
  };
  if (!el || isReducedMotion() || typeof el.animate !== 'function' || el.classList.contains('is-closing')) {
   commitClose();
   return;
  }
  const isDesk = (window.innerWidth || 1280) > 860;
  el.classList.add('is-closing');
  if (bd && !bd.classList.contains('is-split-pass') && typeof bd.animate === 'function') {
   bd.animate([{ opacity: 1 }, { opacity: 0 }], {
    duration: scaledMs(isDesk ? 185 : 235),
    easing: 'cubic-bezier(0.32, 0.72, 0, 1)',
    fill: 'forwards',
   });
  }
  const keyframes = isDesk
   ? [
      { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
      { opacity: 0, transform: 'translate3d(34px, 0, 0) scale(0.99)' },
     ]
   : [
      { transform: 'translate3d(0, 0, 0)' },
      { transform: 'translate3d(0, 100%, 0)' },
     ];
  const anim = el.animate(keyframes, {
   duration: scaledMs(isDesk ? 195 : 250),
   easing: 'cubic-bezier(0.32, 0.72, 0, 1)',
   fill: 'forwards',
  });
  this._inspCloseAnim = anim;
  anim.finished.catch(() => {}).finally(commitClose);
 }

 bindInspectorEvents() {
  const el = document.getElementById('chatInspector');
  if (!el) return;
  const closeInsp = () => this.closeInspectorAnimated({ markManual: true });
  const syncMobHandleUI = () => {
   const isFull = !this.inspectorMobileCollapsed && this.inspectorMobileHeightVh >= 90;
   el.classList.toggle('is-fullscreen-sheet', isFull);
   const colBtn = el.querySelector('#btnCollapseMobSheet');
   if (colBtn) {
    colBtn.setAttribute('data-open-dir', 'up');
    colBtn.setAttribute('aria-expanded', String(!this.inspectorMobileCollapsed));
    colBtn.innerHTML = `<span>${this.inspectorMobileCollapsed ? '展开' : '收起'}</span><svg class="kw-fold-chev dir-up ${this.inspectorMobileCollapsed ? '' : 'is-open'}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>`;
   }
   const fullBtn = el.querySelector('#btnFullMobSheet');
   if (fullBtn) {
    fullBtn.style.display = this.inspectorMobileCollapsed ? 'none' : '';
    fullBtn.textContent = isFull ? '还原' : '全屏';
   }
   const hintEl = el.querySelector('#inspHandleHintTxt');
   if (hintEl) {
    hintEl.textContent = this.inspectorMobileCollapsed
     ? this.inspectorTab === 'code'
       ? '代码练习已收起'
       : '逻辑链已收起'
     : this.inspectorTab === 'code'
     ? '上下拖动吸附 · 代码练习'
     : '上下拖动吸附 · 逻辑链';
   }
  };

  const applyMobSheetHeight = (vh, collapsed = false) => {
   const clamped = Math.max(28, Math.min(100, Math.round(vh)));
   const isFull = !collapsed && clamped >= 88;
   if (!collapsed && !isFull) {
    this._prevSheetVh = clamped;
   }
   this.inspectorMobileHeightVh = isFull ? 100 : clamped;
   this.inspectorMobileCollapsed = Boolean(collapsed);
   this.inspectorMobileSplit = !collapsed && !isFull;
   try {
    localStorage.setItem('kw_code_sheet_h_v1', String(this.inspectorMobileHeightVh));
   } catch {}
   el.style.removeProperty('transform');
   el.style.removeProperty('padding-top');
   el.style.removeProperty('border-top-left-radius');
   el.style.removeProperty('border-top-right-radius');
   el.classList.toggle('is-collapsed-bar', this.inspectorMobileCollapsed);
   el.classList.toggle('is-fullscreen-sheet', isFull);
   el.classList.toggle('is-mobile-split', !this.inspectorMobileCollapsed && !isFull);
   el.style.setProperty('--kw-sheet-h', this.inspectorMobileCollapsed ? 'calc(48px + var(--kw-safe-bottom))' : isFull ? '100dvh' : `${this.inspectorMobileHeightVh}dvh`);
   const ws = this.root.querySelector('.chat-workspace');
   if (ws) {
    const nextActiveH = this.inspectorMobileCollapsed ? 'calc(48px + var(--kw-safe-bottom))' : isFull ? '100dvh' : `${this.inspectorMobileHeightVh}dvh`;
    ws.style.setProperty('--kw-active-sheet-h', nextActiveH);
   }
   const bd = document.getElementById('inspBackdrop');
   bd?.classList.toggle('is-split-pass', this.inspectorMobileCollapsed || !isFull);
   syncMobHandleUI();
   requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
  };

  el.querySelector('#btnExpandInspStrip')?.addEventListener('click', () => {
   this.inspectorDesktopCollapsed = false;
   this._inspUserExpanded = true;
   this.inspectorCustomWidth = 360;
   const ws = this.root.querySelector('.chat-workspace');
   if (ws) {
    ws.classList.remove('is-insp-collapsed');
    ws.style.setProperty('--insp-custom-w', '360px');
   }
   try { localStorage.setItem('kw_insp_custom_w_v1', '360'); } catch {}
   requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
  });

  el.querySelector('#btnCloseInsp')?.addEventListener('click', (e) => {
   e.stopPropagation();
   closeInsp();
  });
  el.querySelector('#btnCloseInspDesktop')?.addEventListener('click', closeInsp);
  el.querySelector('#btnCollapseMobSheet')?.addEventListener('click', (e) => {
   e.stopPropagation();
   applyMobSheetHeight(this._prevSheetVh || 54, !this.inspectorMobileCollapsed);
  });
  el.querySelector('#btnFullMobSheet')?.addEventListener('click', (e) => {
   e.stopPropagation();
   const isFull = !this.inspectorMobileCollapsed && this.inspectorMobileHeightVh >= 90;
   const targetVh = isFull ? (this._prevSheetVh && this._prevSheetVh < 85 ? this._prevSheetVh : 54) : 100;
   applyMobSheetHeight(targetVh, false);
  });
  el.querySelector('#btnDeckPrev')?.addEventListener('click', (e) => {
   e.stopPropagation();
   this.stepCodeDeck(-1);
  });
  el.querySelector('#btnDeckNext')?.addEventListener('click', (e) => {
   e.stopPropagation();
   this.stepCodeDeck(1);
  });
  el.querySelector('#btnToggleVscProb')?.addEventListener('click', () => {
   const curSid = this.focusedSessionId();
   const curSt = curSid ? this.slotState(curSid) : null;
   if (!curSt) return;
   curSt._codeProbCollapsed = !curSt._codeProbCollapsed;
   const card = el.querySelector('#vscProblemRefCard');
   const bodyEl = card?.querySelector('.vsc-problem-body');
   const toggleBtn = el.querySelector('#btnToggleVscProb');
   const openNow = !curSt._codeProbCollapsed;
   card?.classList.toggle('is-open', openNow);
   if (bodyEl) animatePanelToggle(bodyEl, openNow);
   if (toggleBtn) {
    toggleBtn.setAttribute('aria-expanded', String(openNow));
    toggleBtn.innerHTML = `<span>${openNow ? '收起题面' : '展开题面'}</span><svg class="kw-fold-chev ${openNow ? 'is-open' : ''}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>`;
   }
  });
  const handle = el.querySelector('#inspHandle');
  if (handle) {
   handle.addEventListener('pointerdown', (e) => {
    if (e.target.closest('button')) return;
    if ((window.innerWidth || 1280) > 860) return;
    e.preventDefault();
    const ws = this.root.querySelector('.chat-workspace');
    const vhTotal = Math.max(360, window.visualViewport?.height || window.innerHeight || 800);
    const safeTopPx = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--kw-safe-top')) || 0;
    const safeBotPx = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--kw-safe-bottom')) || 0;
    const minPx = Math.round(48 + safeBotPx);
    const maxPx = Math.round(vhTotal);
    const startY = e.clientY;
    const curRectH = el.getBoundingClientRect().height;
    const wasCollapsed = this.inspectorMobileCollapsed;
    const wasFull = !wasCollapsed && this.inspectorMobileHeightVh >= 88;
    const startH = wasCollapsed ? minPx : (curRectH > minPx ? curRectH : (Math.min(100, this.inspectorMobileHeightVh || 54) / 100) * vhTotal);
    const startVh = (startH / vhTotal) * 100;
    let curPx = startH;
    let curVh = startVh;
    let lastY = startY;
    let lastT = performance.now();
    let vy = 0; // 正值=向上拉，负值=向下收
    let dragged = false;
    let pendingPx = startH;
    let rafId = 0;
    let ended = false;

    // 拖动全程使用单一连续像素高度通道（同时实时同步上方 .chat-panes 的 --kw-active-sheet-h），
    // 彻底消除全屏态锁死、transform↔height 切换跳闪与松手回弹错位。
    el.classList.add('is-dragging-sheet');
    el.classList.remove('is-fullscreen-sheet', 'is-collapsed-bar');
    el.classList.add('is-mobile-split');
    el.style.removeProperty('transform');
    el.style.setProperty('--kw-sheet-h', `${Math.round(startH)}px`);
    if (ws) ws.style.setProperty('--kw-active-sheet-h', `${Math.round(startH)}px`);
    try { handle.setPointerCapture?.(e.pointerId); } catch {}

    const flushDragFrame = () => {
     rafId = 0;
     const nextPx = Math.max(minPx, Math.min(maxPx, Math.round(pendingPx)));
     curPx = nextPx;
     el.style.setProperty('--kw-sheet-h', `${nextPx}px`);
     if (ws) ws.style.setProperty('--kw-active-sheet-h', `${nextPx}px`);
     // 逼近顶部最后 48px 平滑过渡顶栏安全区内边距与圆角，进入全屏零跳变
     const nearFull = Math.max(0, Math.min(1, (nextPx - (maxPx - 48)) / 48));
     el.style.paddingTop = nearFull > 0 ? `${Math.round(safeTopPx * nearFull)}px` : '0px';
     const rad = Math.round(18 * (1 - nearFull));
     el.style.borderTopLeftRadius = `${rad}px`;
     el.style.borderTopRightRadius = `${rad}px`;
    };

    const onMove = (ev) => {
     const dy = startY - ev.clientY;
     const now = performance.now();
     const dt = Math.max(8, now - lastT);
     const instantVy = (lastY - ev.clientY) / dt;
     vy = vy * 0.45 + instantVy * 0.55;
     lastY = ev.clientY;
     lastT = now;
     if (Math.abs(dy) > 3) dragged = true;
     if (!dragged) return;
     pendingPx = Math.max(minPx, Math.min(maxPx, startH + dy));
     curVh = (pendingPx / vhTotal) * 100;
     if (!rafId) rafId = requestAnimationFrame(flushDragFrame);
    };

    const finishDrag = (ev) => {
     if (ended) return;
     ended = true;
     if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
     }
     el.classList.remove('is-dragging-sheet');
     el.style.removeProperty('transform');
     el.style.removeProperty('padding-top');
     el.style.removeProperty('border-top-left-radius');
     el.style.removeProperty('border-top-right-radius');
     try { if (ev?.pointerId != null) handle.releasePointerCapture?.(ev.pointerId); } catch {}
     handle.removeEventListener('pointermove', onMove);
     handle.removeEventListener('pointerup', finishDrag);
     handle.removeEventListener('pointercancel', finishDrag);
     handle.removeEventListener('lostpointercapture', finishDrag);

     if (!dragged) {
      if (wasCollapsed) {
       applyMobSheetHeight(this._prevSheetVh || 54, false);
      } else {
       applyMobSheetHeight(wasFull ? 100 : (this.inspectorMobileHeightVh || 54), false);
      }
      return;
     }

     // 按手势意图平滑落位：
     // 1) 快速上滑：逐级升档（收起 → 半屏 → 全屏）；
     // 2) 快速下滑：逐级降档（全屏 → 半屏，半屏 → 收起，绝不越过半屏误关）；
     // 3) 慢速精准拉伸：拉过 86% 吸顶全屏，低于 22% 收起，中间 28%–84% 精准停在用户停手的位置。
     if (vy > 0.65) {
      applyMobSheetHeight(wasCollapsed && curVh < 68 ? (this._prevSheetVh || 54) : 100, false);
     } else if (vy < -0.58) {
      if (wasFull && curVh > 34) {
       // 从全屏下滑只向下落位（绝不反向弹回比松手位置更高的高度）
       const prevHalf = this._prevSheetVh && this._prevSheetVh < 64 ? this._prevSheetVh : 54;
       applyMobSheetHeight(Math.min(prevHalf, Math.max(36, Math.round(curVh))), false);
      } else {
       applyMobSheetHeight(this._prevSheetVh || 54, true);
      }
     } else if (curVh < 22) {
      applyMobSheetHeight(this._prevSheetVh || 54, true);
     } else if (curVh >= 86) {
      applyMobSheetHeight(100, false);
     } else {
      applyMobSheetHeight(Math.max(28, Math.min(84, curVh)), false);
     }
    };

    handle.addEventListener('pointermove', onMove);
    handle.addEventListener('pointerup', finishDrag);
    handle.addEventListener('pointercancel', finishDrag);
    handle.addEventListener('lostpointercapture', finishDrag);
   });
  }
  el.querySelectorAll('[data-insp-tab]').forEach((b) => {
   b.onclick = () => {
    this.inspectorTab = b.dataset.inspTab;
    const ws = this.root.querySelector('.chat-workspace');
    ws?.classList.toggle('wide-inspector', Boolean(this.inspectorWide || this.inspectorTab === 'code' || this.inspectorTab === 'logic'));
    el.classList.toggle('is-mobile-split', (this.inspectorTab === 'code' || this.inspectorTab === 'logic') && this.inspectorMobileSplit);
    document.getElementById('inspBackdrop')?.classList.toggle('is-split-pass', (this.inspectorTab === 'code' || this.inspectorTab === 'logic') && this.inspectorMobileSplit);
    this.refreshInspector();
   };
  });

  el.querySelector('#btnToggleWideInsp')?.addEventListener('click', () => {
   this.inspectorWide = !this.inspectorWide;
   const ws = this.root.querySelector('.chat-workspace');
   if (this.inspectorWide) {
    this.inspectorCustomWidth = Math.min(window.innerWidth * 0.56, 680);
   } else {
    this.inspectorCustomWidth = null;
   }
   if (ws) {
    ws.classList.toggle('wide-inspector', this.inspectorWide);
    if (this.inspectorCustomWidth) ws.style.setProperty('--insp-custom-w', `${Math.round(this.inspectorCustomWidth)}px`);
    else ws.style.removeProperty('--insp-custom-w');
   }
   this.refreshInspector();
  });

  // 桌面侧栏左边缘横向拖动，松手按速度与位置吸附三档：36px 竖条 / 360px / 50% 对半
  const resizeBar = el.querySelector('#inspResizeBar');
  if (resizeBar) {
   resizeBar.addEventListener('dblclick', () => {
    this.inspectorDesktopCollapsed = false;
    this._inspUserExpanded = true;
    this.inspectorCustomWidth = 360;
    try { localStorage.setItem('kw_insp_custom_w_v1', '360'); } catch {}
    const ws = this.root.querySelector('.chat-workspace');
    if (ws) {
     ws.classList.remove('is-insp-collapsed');
     ws.style.setProperty('--insp-custom-w', '360px');
    }
    requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
   });
   resizeBar.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const ws = this.root.querySelector('.chat-workspace');
    if (!ws) return;
    ws.classList.add('is-resizing-insp');
    ws.classList.remove('is-insp-collapsed');
    resizeBar.setPointerCapture?.(e.pointerId);
    let lastX = e.clientX;
    let lastT = performance.now();
    let vx = 0; // 正值=向左拉宽，负值=向右收窄
    let curW = this.inspectorDesktopCollapsed ? 36 : (this.inspectorCustomWidth || 360);
    const onMove = (ev) => {
     const wsRect = ws.getBoundingClientRect();
     const now = performance.now();
     const dt = Math.max(8, now - lastT);
     vx = (lastX - ev.clientX) / dt;
     lastX = ev.clientX;
     lastT = now;
     const desired = wsRect.right - ev.clientX;
     const maxW = Math.max(440, Math.floor(wsRect.width * 0.65));
     curW = Math.max(36, Math.min(maxW, desired));
     ws.style.setProperty('--insp-custom-w', `${Math.round(curW)}px`);
    };
    const onUp = (ev) => {
     ws.classList.remove('is-resizing-insp');
     resizeBar.releasePointerCapture?.(ev.pointerId);
     resizeBar.removeEventListener('pointermove', onMove);
     resizeBar.removeEventListener('pointerup', onUp);
     resizeBar.removeEventListener('pointercancel', onUp);
     const wsWidth = Math.max(600, ws.getBoundingClientRect().width);
     const halfW = Math.max(420, Math.round(wsWidth * 0.5));
     const projected = curW + vx * 140;
     if (projected < 190 || (vx < -0.55 && curW < 340)) {
      this.inspectorDesktopCollapsed = true;
      this._inspUserExpanded = false;
      ws.classList.add('is-insp-collapsed');
      ws.style.removeProperty('--insp-custom-w');
     } else if (projected >= (360 + halfW) / 2 || (vx > 0.55 && curW > 320)) {
      this.inspectorDesktopCollapsed = false;
      this._inspUserExpanded = true;
      this.inspectorWide = true;
      this.inspectorCustomWidth = halfW;
      ws.classList.remove('is-insp-collapsed');
      ws.style.setProperty('--insp-custom-w', `${halfW}px`);
      try { localStorage.setItem('kw_insp_custom_w_v1', String(halfW)); } catch {}
     } else {
      this.inspectorDesktopCollapsed = false;
      this._inspUserExpanded = true;
      this.inspectorWide = false;
      this.inspectorCustomWidth = 360;
      ws.classList.remove('is-insp-collapsed');
      ws.style.setProperty('--insp-custom-w', '360px');
      try { localStorage.setItem('kw_insp_custom_w_v1', '360'); } catch {}
     }
     requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    };
    resizeBar.addEventListener('pointermove', onMove);
    resizeBar.addEventListener('pointerup', onUp);
    resizeBar.addEventListener('pointercancel', onUp);
   });
  }

  if (this.inspectorTab === 'logic') {
   this.logicDagPlugin.bindCanvasEvents(el, this.focusedSessionId());
  } else if (this.inspectorTab === 'sources' && this._highlightCiteNum) {
   requestAnimationFrame(() => {
    el.querySelector('.is-cite-highlighted')?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
   });
  }

  // 代码练习工作区交互（VS Code 分层高亮编辑器 + 本机编译器自动检测 + 独立输入/输出终端）
  const ideHost = el.querySelector('#inspVSCodeHost');
  if (ideHost && this.inspectorTab === 'code') {
   const sid = this.focusedSessionId();
   const st = sid ? this.slotState(sid) : null;
   const wsFiles = st?.workspaceFiles?.workspace_files || [];
   const attFiles = st?.workspaceFiles?.session_attachments || [];
   const curFile = st?.activeCodeFile || {
    path: 'practice/scratch.py',
    language: 'python',
    content: '# 在这里自由编写练习代码，完成后点“请 AI 审阅辅导”即可发送源码和运行结果\n\ndef main():\n    print("ready")\n\nif __name__ == "__main__":\n    main()\n',
    stdin: '',
    lastResult: null,
   };
   const allFiles = [
    ...attFiles.map((a) => ({
     path: a.filename,
     label: `对话附件 · ${a.filename}`,
     source: 'attachment',
     language: guessLangFromPath(a.filename),
    })),
    ...wsFiles.map((f) => ({
     path: f.path,
     label: f.path,
     source: 'workspace',
     language: f.language || guessLangFromPath(f.path),
    })),
   ];
   if (curFile.path && !allFiles.some((o) => o.path === curFile.path)) {
    allFiles.unshift({
     path: curFile.path,
     label: curFile.path,
     source: 'workspace',
     language: curFile.language || guessLangFromPath(curFile.path),
    });
   }

   mountVSCodeIDE(ideHost, {
    compact: false,
    files: allFiles,
    activePath: curFile.path,
    initialLanguage: curFile.language || guessLangFromPath(curFile.path),
    initialCode: curFile.content || '',
    initialStdin: curFile.stdin || '',
    initialResult: curFile.lastResult || null,
    showSave: true,
    showAskAi: true,
    askAiLabel: '请 AI 审阅辅导',
    onCodeChange: (val) => {
     if (st) {
      if (!st.activeCodeFile) st.activeCodeFile = { ...curFile };
      st.activeCodeFile.content = val;
      if (st.activeCodeFile.exerciseId) {
       this._codeDrafts.set(st.activeCodeFile.exerciseId, val);
      }
     }
    },
    onLanguageChange: (langId) => {
     if (st?.activeCodeFile) {
      st.activeCodeFile.language = langId;
      if (/^practice\/scratch\.[a-z0-9]+$/i.test(String(st.activeCodeFile.path || ''))) {
       const extMap = { python: 'py', cpp: 'cpp', c: 'c', javascript: 'js', typescript: 'ts', java: 'java', sql: 'sql', go: 'go', rust: 'rs' };
       st.activeCodeFile.path = `practice/scratch.${extMap[langId] || 'txt'}`;
      }
     }
    },
    onRunComplete: (res) => {
     if (st) {
      if (!st.activeCodeFile) st.activeCodeFile = { ...curFile };
      st.activeCodeFile.lastResult = res;
     }
    },
    onSelectFile: async (targetPath) => {
     if (!sid || !st) return;
     try {
      const f = await api.get(
       `/api/harness/workspace/file?path=${encodeURIComponent(targetPath)}&session_id=${encodeURIComponent(sid)}`
      );
      st.activeCodeFile = {
       path: f.path,
       source: f.source,
       language: f.language || guessLangFromPath(f.path),
       content: f.content || '',
       stdin: '',
       lastResult: null,
      };
      this.refreshInspector();
     } catch (e) {
      toast(e?.message || '读取文件失败', '✕');
     }
    },
    onCreateFile: async (rawPath, guessedLang, starterTpl) => {
     if (!sid || !st) return;
     try {
      const saved = await api.put('/api/harness/workspace/file', { path: rawPath, content: starterTpl });
      await this.ensureCodeWorkspaceLoaded(sid, true);
      st.activeCodeFile = {
       path: saved.path,
       source: 'workspace',
       language: saved.language || guessedLang || 'python',
       content: starterTpl,
       stdin: '',
       lastResult: null,
      };
      toast(`已创建练习文件 ${saved.path}`, '✓');
      this.refreshInspector();
     } catch (e) {
      toast(e?.message || '创建文件失败', '✕');
     }
    },
    onSave: async ({ path, language, code }) => {
     if (!sid || !st) return;
     const savePath = path || st.activeCodeFile?.path || 'practice/main.py';
     try {
      const saved = await api.put('/api/harness/workspace/file', { path: savePath, content: code });
      await this.ensureCodeWorkspaceLoaded(sid, true);
      st.activeCodeFile = {
       ...(st.activeCodeFile || {}),
       path: saved.path,
       language: saved.language || language || 'python',
       content: code,
      };
      toast(`已保存至练习工作区：${saved.path}`, '✓');
     } catch (e) {
      toast(e?.message || '保存失败', '✕');
     }
    },
    onAskAi: async ({ path, language, code, stdin = '', lastResult }) => {
     if (!sid) return;
     const langKey = String(language || 'python').trim().toLowerCase() || 'python';
     const extMap = { python: 'py', cpp: 'cpp', c: 'c', javascript: 'js', typescript: 'ts', java: 'java', sql: 'sql', go: 'go', rust: 'rs' };
     const defaultPath = `practice/scratch.${extMap[langKey] || 'py'}`;
     const targetPath = path || curFile.path || defaultPath;
     const rawCode = String(code || '');
     await api.put('/api/harness/workspace/file', { path: targetPath, content: rawCode }).catch(() => {});
     const trimmedCode =
      rawCode.length > 4000
       ? `${rawCode.slice(0, 4000)}\n// …（代码较长，已截断前 4000 字符）`
       : rawCode;
     const parts = [
      `以下是我在代码练习器中刚编写并运行的代码与运行结果（语言：${langKey.toUpperCase()}，文件标识：\`${targetPath}\`），请直接审阅代码逻辑、复杂度与边界条件并指导改进，无需再调用项目读文件工具：`,
      `\`\`\`${langKey}\n${trimmedCode}\n\`\`\``,
     ];
     const stdinStr = String(stdin || '').trim();
     if (stdinStr) {
      parts.push(`标准输入（stdin）：\n\`\`\`\n${stdinStr.slice(0, 400)}\n\`\`\``);
     }
     if (lastResult) {
      const statusTxt = lastResult.ok ? '运行通过' : '运行未通过';
      const outLines = [];
      if (lastResult.stdout) outLines.push(`标准输出：\n\`\`\`\n${String(lastResult.stdout).slice(0, 600)}\n\`\`\``);
      if (lastResult.stderr) outLines.push(`报错信息：\n\`\`\`\n${String(lastResult.stderr).slice(0, 400)}\n\`\`\``);
      parts.push(
       `沙箱运行结果（${statusTxt}${lastResult.stage ? ` · ${lastResult.stage}` : ''}）：${
        outLines.length ? `\n${outLines.join('\n')}` : '（无输出）'
       }`
      );
     }
     await this.sendMessage(sid, parts.join('\n\n'));
    },
   });
  }
  el.querySelectorAll('[data-insp-sub]').forEach((card) => {
   card.onclick = () => this.openInSplit(card.dataset.inspSub);
  });
  el.querySelectorAll('[data-ask-step]').forEach((btn) => {
   btn.onclick = () => {
    const sid = this.focusedSessionId();
    if (sid) this.sendMessage(sid, `请围绕本节大纲详细讲讲：${btn.dataset.askStep}`);
   };
  });
  el.querySelector('#btnInspStartTutor')?.addEventListener('click', async () => {
   const sid = this.focusedSessionId();
   const s = this.getSession(sid);
   if (s) {
    const u = await api.put(`/api/chat/sessions/${sid}`, { mode: 'tutor' });
    Object.assign(s, u);
    toast('已切换为导师带学模式，输入想学的主题即可生成学习大纲', '✓');
    this.render();
   }
  });
  el.querySelector('#btnInspGoKB')?.addEventListener('click', () => this.app.switchView('studio', 'kb'));
  el.querySelector('#btnInspGoNotes')?.addEventListener('click', () => this.app.switchView('notes'));
  el.querySelector('#btnInspForkNow')?.addEventListener('click', () => {
   const sid = this.focusedSessionId();
   if (sid) this.forkSession(sid);
  });
  el.querySelector('#btnInspEditProfile')?.addEventListener('click', () => this.app.switchView('studio', 'prefs'));
 }

 openTeachingTuneModal(sid) {
  const s = this.getSession(sid);
  if (!s) return;
  const st = this.slotState(sid);
  let pickedPersona = s.persona_id || 'assistant';
  let pickedStrict = s.settings?.strictness || 'balanced';
  let pickedVis = Number(s.settings?.visual_level ?? 1);
  const curMem = s.memory_strategy || 'v6';

  openModal({
   title: '教学风格与推理附加设置',
   width: 610,
   bodyHTML: `
    <div style="display:grid;gap:16px">
     <div>
      <div style="font-weight:600;font-size:13px;margin-bottom:8px">1. 导师讲解角色</div>
      <div class="tune-persona-grid" id="tunePersonaGrid">
       ${this.meta.personas
        .map(
         (p) => `<button type="button" class="tune-persona-card ${p.id === pickedPersona ? 'on' : ''}" data-persona-id="${esc(p.id)}">
          <b>${esc(p.name)}</b>
          <span>${esc((p.description || '').slice(0, 38))}</span>
         </button>`
        )
        .join('')}
      </div>
     </div>

     <div class="grid-2" style="gap:12px">
      <div>
       <div style="font-weight:600;font-size:13px;margin-bottom:6px">2. 图解与函数图像配比</div>
       <select class="input" id="tuneVisSel">
        ${MATH_META.visual.map((v) => `<option value="${v.value}" ${Number(v.value) === pickedVis ? 'selected' : ''}>${esc(v.label)} — ${esc(v.sub)}</option>`).join('')}
       </select>
      </div>
      <div>
       <div style="font-weight:600;font-size:13px;margin-bottom:6px">3. 资料引用严格度</div>
       <select class="input" id="tuneStrictSel">
        ${MATH_META.strictness.map((x) => `<option value="${esc(x.value)}" ${x.value === pickedStrict ? 'selected' : ''}>${esc(x.label)} — ${esc(x.sub)}</option>`).join('')}
       </select>
      </div>
     </div>

     <div>
      <div style="font-weight:600;font-size:13px;margin-bottom:6px">4. 长期学习记忆策略（日常默认 V6 独立存储空间）</div>
      ${(() => {
       const dailyStrats = (this.meta.strategies || []).filter((m) => m.id === 'v6' || m.role === 'plugin' || m.builtin === false);
       const list = dailyStrats.length ? dailyStrats : [{ id: 'v6', name: 'V6 · 混合式', description: '日常默认生效的 V6 混合记忆（独立存储空间）' }];
       const effMem = list.some((m) => m.id === curMem) ? curMem : 'v6';
       return `<select class="input" id="tuneMemSel">
        ${list
         .map((m) => {
          const sub = MEM_PLAIN_LABELS[m.id] || (m.description || '').slice(0, 30);
          return `<option value="${esc(m.id)}" ${m.id === effMem ? 'selected' : ''}>${esc(m.id.toUpperCase())} — ${esc(sub)}</option>`;
         })
         .join('')}
       </select>
       <div class="tiny" style="margin-top:5px;color:var(--ink-3)">日常对话默认使用独立存储的 V6 混合记忆，不会混入个人笔记库。</div>`;
      })()}
      ${
       st.messages.length
        ? `<label class="switch" style="margin-top:8px;font-size:12px">
           <input type="checkbox" id="tuneMemNewSess" checked>
           <span class="track"></span>
           <span>切换记忆策略时自动分叉新子会话（推荐，避免同会话混策略）</span>
          </label>`
        : ''
      }
     </div>

     <div>
      <div style="font-weight:600;font-size:13px;margin-bottom:6px">5. 自定义 AI 讲解习惯补充（选填，全局同步）</div>
      <input class="input" id="tuneCustomNoteInp" maxlength="400" value="${esc(
       this.learnerProfile?.prefs?.custom_note || ''
      )}" placeholder="例如：讲嵌入式中先列出寄存器位宽，每讲完一个概念先出一道代码小测…">
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost sm" id="btnTuneMoreStudio">前往工坊高级配置</button>
    <button type="button" class="btn primary" id="btnSaveTune">应用到当前会话</button>
   `,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    mRoot.querySelectorAll('[data-persona-id]').forEach((card) => {
     card.onclick = () => {
      pickedPersona = card.dataset.personaId;
      mRoot.querySelectorAll('[data-persona-id]').forEach((c) => c.classList.toggle('on', c === card));
     };
    });
    mRoot.querySelector('#btnTuneMoreStudio').onclick = () => {
     close();
     this.app.switchView('studio', 'personas');
    };
    mRoot.querySelector('#btnSaveTune').onclick = async () => {
     const nextMem = mRoot.querySelector('#tuneMemSel').value;
     const memChanged = nextMem !== curMem;
     const spawnSub = Boolean(memChanged && st.messages.length && mRoot.querySelector('#tuneMemNewSess')?.checked);
     const customNoteEl = mRoot.querySelector('#tuneCustomNoteInp');
     if (customNoteEl) {
      const nextNote = customNoteEl.value.trim();
      const prevNote = this.learnerProfile?.prefs?.custom_note || '';
      if (nextNote !== prevNote) {
       const nextPrefs = { ...(this.learnerProfile?.prefs || {}), custom_note: nextNote };
       this.learnerProfile = await api.put('/api/learn/profile', { prefs: nextPrefs }).catch(() => this.learnerProfile);
      }
     }
     const nextSettings = {
      ...(s.settings || {}),
      visual_level: Number(mRoot.querySelector('#tuneVisSel').value),
      strictness: mRoot.querySelector('#tuneStrictSel').value,
     };

     if (spawnSub) {
      const forked = await api.post(`/api/chat/sessions/${sid}/fork`, {
       title: `${s.title || '新对话'} · ${nextMem.toUpperCase()}`,
       persona_id: pickedPersona,
       memory_strategy: nextMem,
      });
      await api.put(`/api/chat/sessions/${forked.id}`, { settings: nextSettings }).catch(() => {});
      await this.refreshSessions();
      if (!this.openTabs.includes(forked.id)) this.openTabs.push(forked.id);
      this.activeSid = forked.id;
      await this.ensureLoaded(forked.id);
      this.slotState(forked.id).memoryNotice = {
       kind: 'info',
       text: `已切换至新子会话并启用记忆策略 ${MEM_PLAIN_LABELS[nextMem] || nextMem.toUpperCase()} 。`,
       retryable: false,
      };
      close();
      toast(`已开启新子会话使用 ${nextMem.toUpperCase()} 策略`, '✓', 3600);
      this.render();
      this.renderSidebarSessions();
      return;
     }

     if (String(sid || '').startsWith('local-')) {
      s.persona_id = pickedPersona;
      s.memory_strategy = nextMem;
      s.settings = nextSettings;
      if (this._draftSession && this._draftSession.id === sid) {
       Object.assign(this._draftSession, {
        persona_id: pickedPersona,
        memory_strategy: nextMem,
        settings: nextSettings,
       });
      }
      close();
      toast('已应用到当前待发送会话（发出第一句时自动生效）', '✓', 3200);
      this.render();
      return;
     }

     const u = await api.put(`/api/chat/sessions/${sid}`, {
      persona_id: pickedPersona,
      memory_strategy: nextMem,
      settings: nextSettings,
     });
     Object.assign(s, u);
     if (memChanged) {
      st.memoryNotice = {
       kind: 'info',
       text: `记忆策略已切换为 ${MEM_PLAIN_LABELS[nextMem] || nextMem.toUpperCase()} ，将从下一句开始使用新策略。`,
       retryable: false,
      };
     }
     close();
     toast(
      memChanged ? `已切换为 ${nextMem.toUpperCase()}（从下一句开始生效）` : '会话教学设置已更新',
      '✓',
      3600
     );
     this.render();
    };
   },
  });
 }

 syncConflictBadge() {
  const cnt = getPendingSyncConflicts().length;
  document.querySelectorAll('#btnTopSyncConflicts, [data-global-conflict-badge]').forEach((btn) => {
   if (cnt > 0) {
    btn.style.display = '';
    btn.textContent = `⚠ ${cnt} 组冲突`;
   } else {
    btn.style.display = 'none';
   }
  });
 }

 /* ==================== 事件绑定与自定义浮动选择器 ==================== */
}

export function attachChatInspectorPanel(proto) {
 composeControllerMethods(proto, _ChatInspectorPanel, 'ChatInspectorPanel');
}
