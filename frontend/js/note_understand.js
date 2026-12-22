/* 知络 KnowWeave · 先问理解，再根据理解与修正生成梳理 互动弹窗工作流 (A4) */
import { api, isDesktopConnected } from './api.js?v=84';
import { esc, openModal, toast, stripThinkingText } from './ui.js?v=84';
import { renderMarkdown, renderInlineMath } from './markdown.js?v=84';
import { recordConceptBehaviorEvent } from './today_rec_store.js?v=84';
import { hasConfiguredDirectModel, completeDirectJsonTurn } from './mobile_direct_llm.js?v=84';

async function _generateDirectUnderstandQuestions(noteTitle, rawContent) {
 const cleanTitle = String(noteTitle || '本次学习内容').trim();
 const excerpt = String(rawContent || '').trim().slice(0, 4200);
 const { json } = await completeDirectJsonTurn({
  systemPrompt:
   '你是严谨但亲和的机制型学习导师。请围绕给定笔记/学习内容，设计 2 到 3 道检验真正理解与边界意识的思考题（禁止考死记硬背名词定义）。严格仅返回 JSON 对象：{"title":"简洁标题","questions":[{"id":"q1","question":"问题正文","focus":"核心考点短语"}]}。',
  userPrompt: `主题：${cleanTitle}\n\n原始内容：\n${excerpt || cleanTitle}\n\n请返回严格 JSON。`,
  maxTokens: 1200,
 });
 if (json && Array.isArray(json.questions) && json.questions.length) {
  return {
   title: String(json.title || cleanTitle).trim() || cleanTitle,
   questions: json.questions
    .filter((q) => q && String(q.question || '').trim())
    .slice(0, 3)
    .map((q, i) => ({
     id: String(q.id || `q${i + 1}`),
     question: String(q.question || '').trim(),
     focus: String(q.focus || '核心机制').trim(),
    })),
  };
 }
 return null;
}

async function _synthesizeDirectUnderstand(noteTitle, rawContent, qa) {
 const cleanTitle = String(noteTitle || '学习梳理').trim();
 const excerpt = String(rawContent || '').trim().slice(0, 4000);
 const qaText = (qa || [])
  .map((item, i) => `Q${i + 1}: ${item.question}\n学习者回答: ${item.user_answer || '（未作答）'}`)
  .join('\n\n');
 const { json, text } = await completeDirectJsonTurn({
  systemPrompt:
   '你是知络学习导师。请先逐题温和、精准地批改学习者的理解回答（指出准确之处、需要修正与补充的要点、为什么这样改），再融合原内容与学习者的理解产出结构清晰的 Markdown 梳理笔记（含核心机制、易错边界、我的理解与对答记录、待巩固要点）。严格仅返回 JSON 对象：{"title":"笔记标题","corrections":[{"question":"原题","user_answer":"学习者回答","what_was_right":"准确之处","need_correction":"需修正与补充","why_correct":"原因解释"}],"synthesis_markdown":"完整 Markdown 正文"}。',
  userPrompt: `主题：${cleanTitle}\n\n原笔记/学习内容：\n${excerpt}\n\n学习者逐题作答：\n${qaText}\n\n请返回严格 JSON。`,
  maxTokens: 3200,
 });
 if (json && (Array.isArray(json.corrections) || json.synthesis_markdown)) {
  const corrs = Array.isArray(json.corrections) && json.corrections.length
   ? json.corrections.map((c, idx) => ({
      question: String(c.question || qa[idx]?.question || ''),
      user_answer: String(c.user_answer ?? qa[idx]?.user_answer ?? ''),
      what_was_right: String(c.what_was_right || ''),
      need_correction: String(c.need_correction || ''),
      why_correct: String(c.why_correct || ''),
     }))
   : qa.map((x) => ({
      question: x.question,
      user_answer: x.user_answer,
      what_was_right: '已用自己的话清晰写出理解主干。',
      need_correction: '',
      why_correct: '',
     }));
  return {
   title: String(json.title || cleanTitle).trim() || cleanTitle,
   corrections: corrs,
   synthesis_markdown: String(json.synthesis_markdown || '').trim() || String(text || '').trim(),
  };
 }
 return null;
}

export async function openUnderstandSynthesisModal({
 path = null,
 title = '',
 content = '',
 defaultFolder = '学习梳理',
 modalLabel = '总结入库 · 对答梳理',
 sessionId = '',
 conceptId = '',
 finalizedChain = null,
 onSaved = null,
 onDirectArchive = null,
 onCarryToNewSession = null,
} = {}) {
 openModal({
  title: `◎ ${modalLabel} · ${title || path || '学习内容'}`,
  width: 820,
  bodyHTML: `<div id="undStageBox" class="und-stage-box">
   <div class="tiny" style="padding:18px;text-align:center">正在结合刚才的内容准备 2～3 道理解思考题（重在理清前因后果，不考死记硬背）…</div>
  </div>`,
  footHTML: `<div id="undFootBox" class="und-foot-box"></div>`,
  onMount: async (mRoot, close) => {
   const titleEl = mRoot.querySelector('.modal-head > div');
   if (titleEl) {
    titleEl.innerHTML = `◎ ${esc(modalLabel)} · ${renderInlineMath(title || path || '学习内容')}`;
   }
   const stageBox = mRoot.querySelector('#undStageBox');
   const footBox = mRoot.querySelector('#undFootBox');

   let qsRes = null;
   const cleanTitle = title || path || '本次学习内容';
   if (!isDesktopConnected() && hasConfiguredDirectModel()) {
    try {
     qsRes = await _generateDirectUnderstandQuestions(cleanTitle, content);
    } catch {}
   }
   if (!qsRes) {
    try {
     qsRes = await api.post('/api/notes/understand/questions', { path, title, content });
    } catch {
     if (hasConfiguredDirectModel()) {
      try {
       qsRes = await _generateDirectUnderstandQuestions(cleanTitle, content);
      } catch {}
     }
    }
   }
   if (!qsRes || !Array.isArray(qsRes.questions) || !qsRes.questions.length) {
    qsRes = {
     title: cleanTitle,
     questions: [
      { id: 'q1', question: `用你自己的话讲讲，${cleanTitle}的核心机制或关键步骤是怎么串起来的？`, focus: '核心机制' },
      { id: 'q2', question: `关于${cleanTitle}，你目前觉得哪一步最容易搞混，或者最需要注意边界条件？`, focus: '易错与边界' },
     ],
    };
   }

   const questions = qsRes.questions || [];
   const noteTitle = qsRes.title || title || '学习梳理';
   const renderFeedbackMd = (raw) => {
    const html = renderMarkdown(String(raw || '').trim());
    const mSingle = html.match(/^<p>([\s\S]*)<\/p>\s*$/);
    return mSingle && !mSingle[1].includes('<p>') ? mSingle[1] : html;
   };

   const renderQuestionsStep = () => {
    stageBox.innerHTML = `
     <div class="callout-box und-callout">
      <div class="callout-title"><span>第一步：先用自己的话说说你的理解</span></div>
      <div class="und-callout-desc">不用背标准定义，尽量按你平时自己顺口的表述回答；提交后导师会指出需要修正的地方并说明原因，再帮你生成专属梳理。</div>
     </div>
     ${questions
      .map(
       (q, idx) => `
      <div class="card und-q-card">
       <div class="und-q-meta">
        <span class="und-q-index mono">Q${idx + 1}</span>
        ${q.focus ? `<span class="chip und-q-chip">${renderFeedbackMd(q.focus)}</span>` : ''}
       </div>
       <div class="und-q-stem">${renderFeedbackMd(q.question)}</div>
       <textarea class="textarea und-q-input" rows="3" data-und-ans="${idx}" placeholder="写下你对这个机制或步骤的理解…"></textarea>
      </div>
     `
      )
      .join('')}
    `;
    footBox.innerHTML = `
     <div class="und-foot-secondary">
      <button type="button" class="btn ghost" id="btnUndCancel">取消</button>
      ${onDirectArchive ? `<button type="button" class="btn ghost" id="btnUndQuickArchive">跳过问答，直接生成笔记草稿</button>` : ''}
     </div>
     <button type="button" class="btn primary und-foot-primary" id="btnUndSubmitAns">提交我的理解，生成整理笔记 →</button>
    `;
    footBox.querySelector('#btnUndCancel').onclick = close;
    footBox.querySelector('#btnUndQuickArchive')?.addEventListener('click', () => {
     close();
     onDirectArchive?.();
    });
    footBox.querySelector('#btnUndSubmitAns').onclick = async () => {
     const qa = questions.map((q, idx) => ({
      question: q.question,
      user_answer: (stageBox.querySelector(`[data-und-ans="${idx}"]`)?.value || '').trim(),
     }));
     if (qa.every((x) => !x.user_answer)) {
      toast('请至少写出对其中一题的理解，再生成梳理', '△');
      return;
     }
     const btn = footBox.querySelector('#btnUndSubmitAns');
     btn.disabled = true;
     btn.textContent = '正在核对理解并生成梳理…';
     try {
      let synth = null;
      if (!isDesktopConnected() && hasConfiguredDirectModel()) {
       try {
        synth = await _synthesizeDirectUnderstand(noteTitle, content, qa);
       } catch {}
      }
      if (!synth) {
       try {
        synth = await api.post('/api/notes/understand/synthesize', {
         path,
         title: noteTitle,
         content,
         qa,
        });
       } catch {
        if (hasConfiguredDirectModel()) {
         try {
          synth = await _synthesizeDirectUnderstand(noteTitle, content, qa);
         } catch {}
        }
       }
      }
      if (!synth) {
       const qaBlocks = qa
        .map(
         (x, i) =>
          `### Q${i + 1}. ${x.question}\n> **我的回答**：${x.user_answer || '（未作答）'}\n- **理解状态**：已用个人表述完成一轮复述，待结合原讨论核对边界条件。\n`
        )
        .join('\n');
       synth = {
        title: noteTitle,
        corrections: qa.map((x) => ({
         question: x.question,
         user_answer: x.user_answer,
         what_was_right: '已用自己的话清晰写出理解主干。',
         need_correction: '可对照原对话补充前提条件与具体反例。',
         why_correct: '把条件与边界写明，后续复习与迁移做题更稳。',
        })),
        synthesis_markdown: `# ${noteTitle} · 理解梳理笔记\n\n## 核心概念与知识脉络\n\n${String(content || '')
         .slice(0, 320)
         .trim()}\n\n## 我的理解与对答记录\n\n${qaBlocks}\n## 掌握进展与待巩固点\n\n- 关联知识点：\`${noteTitle}\`\n- 行为核验：已完成对话理解自答，保存此 Markdown 笔记后同步记录关联笔记事件。\n`,
       };
      }
      renderSynthesisStep(synth, qa);
     } catch (e) {
      btn.disabled = false;
      btn.textContent = '提交回答并生成 Markdown 梳理 →';
      toast(e.message || '生成梳理失败', '✕');
     }
    };
   };

   const renderSynthesisStep = (synth, qaList = []) => {
    const corrections = (synth.corrections || []).map((c) => ({
     ...c,
     what_was_right: stripThinkingText(c.what_was_right || ''),
     need_correction: stripThinkingText(c.need_correction || ''),
     why_correct: stripThinkingText(c.why_correct || ''),
    }));
    let md = stripThinkingText(synth.synthesis_markdown || '');
    // 前端兜底：确保落库 Markdown 一定包含学习者自己的理解作答与阶段进度
    if (qaList.length && !/我的理解|对答记录|我的回答/.test(md)) {
     const qaMd = qaList
      .map((x, i) => `### Q${i + 1}. ${x.question}\n> **我的回答**：${x.user_answer || '（未作答）'}`)
      .join('\n\n');
     md = `${md}\n\n## 我的理解与对答记录\n\n${qaMd}\n\n## 掌握进展\n\n- 已完成对答理解梳理，并关联概念 \`${noteTitle}\`。`;
    }
    stageBox.innerHTML = `
     ${
      synth?.fallback_used
       ? `<div class="callout-box warning" style="margin-bottom:8px">
           <div class="callout-title"><span class="mono">△</span><span>本次梳理内容较长，已保留核心整理框架</span></div>
           <div class="callout-body tiny">可以直接修改下面的 Markdown 笔记，或者点底部“回去改改回答”重新生成逐题点评。</div>
          </div>`
       : ''
     }
     <div class="und-corr-list">
      <div class="tiny" style="font-weight:600;color:var(--ink)">第二步：理解核对与修正说明</div>
      ${corrections
       .map(
        (c, idx) => `
       <div class="card und-q-card">
        <div class="und-q-meta"><span class="und-q-index mono">Q${idx + 1}</span></div>
        <div class="und-q-stem">${renderFeedbackMd(c.question)}</div>
        <div class="tiny und-fb-row"><b>你的理解：</b>${renderFeedbackMd(c.user_answer || '（未填）')}</div>
        ${c.what_was_right ? `<div class="und-fb-row" style="font-size:13px;color:var(--ok)"><b>准确之处：</b>${renderFeedbackMd(c.what_was_right)}</div>` : ''}
        ${c.need_correction ? `<div class="und-fb-row" style="font-size:13px;color:var(--warn)"><b>需修正与补充：</b>${renderFeedbackMd(c.need_correction)}</div>` : ''}
        ${c.why_correct ? `<div class="tiny und-fb-row" style="color:var(--ink-2)"><b>为什么这样改：</b>${renderFeedbackMd(c.why_correct)}</div>` : ''}
       </div>
      `
       )
       .join('')}
     </div>
     <div class="divider" style="margin:4px 0"></div>
     <div class="grid-2 und-synth-grid" style="align-items:start">
      <div style="min-width:0">
       <div class="tiny" style="margin-bottom:6px">第三步：帮你整理好的 Markdown 笔记（已带上刚才的对答记录，微调后就能直接保存）</div>
       <textarea class="textarea mono und-q-input" id="undSynthEditor" rows="12" style="font-size:12.5px;line-height:1.65">${esc(md)}</textarea>
      </div>
      <div style="min-width:0">
       <div class="tiny" style="margin-bottom:6px">Markdown 笔记实时预览</div>
       <div class="card prose und-synth-preview" id="undSynthPreview">${renderMarkdown(md)}</div>
      </div>
     </div>
    `;

    const ed = stageBox.querySelector('#undSynthEditor');
    const pv = stageBox.querySelector('#undSynthPreview');
    ed.oninput = () => {
     pv.innerHTML = renderMarkdown(ed.value);
    };

    const withFinalizedChainBlock = (mdBody) => {
     const clean = String(mdBody || '').trim();
     if (!finalizedChain || !Array.isArray(finalizedChain.nodes) || !finalizedChain.nodes.length || /```logicdag/i.test(clean)) {
      return clean;
     }
     const compactDag = {
      topic: finalizedChain.topic || noteTitle,
      finalized: true,
      nodes: finalizedChain.nodes.slice(0, 12).map((n) => ({
       id: n.id,
       stage: n.stage || 'core',
       relation: n.relation || '定稿节点',
       title: n.title || '',
       summary: n.summary || '',
      })),
      edges: (finalizedChain.edges || []).filter((e) => e.active !== false).slice(0, 20).map((e) => ({
       from: e.from,
       to: e.to,
       label: e.label || '逻辑递进',
       wire_kind: e.wire_kind || 'main',
       active: true,
      })),
     };
     return `\`\`\`logicdag\n${JSON.stringify(compactDag)}\n\`\`\`\n\n${clean}`;
    };

    footBox.innerHTML = `
     <button type="button" class="btn ghost" id="btnUndBack">← 回去改改回答</button>
     <div style="margin-left:auto;display:flex;gap:8px;flex-wrap:wrap">
      ${onCarryToNewSession ? `<button type="button" class="btn primary" id="btnUndSaveAndCarry">存成笔记并开新对话接着聊 →</button>` : ''}
      <button type="button" class="btn ${onCarryToNewSession || path ? '' : 'primary'}" id="btnUndSaveNew">${path ? '另存为新笔记' : '存进笔记库'}</button>
      ${path ? `<button type="button" class="btn primary" id="btnUndAppend">追加到当前笔记 →</button>` : ''}
     </div>
    `;
    footBox.querySelector('#btnUndBack').onclick = renderQuestionsStep;
    footBox.querySelector('#btnUndSaveAndCarry')?.addEventListener('click', async () => {
     const text = ed.value.trim();
     if (!text) return;
     const btn = footBox.querySelector('#btnUndSaveAndCarry');
     if (btn) {
      btn.disabled = true;
      btn.textContent = '正在保存笔记与逻辑链并开启新会话…';
     }
     let savedPath = '';
     try {
      const fullMd = withFinalizedChainBlock(text);
      const created = await api.post('/api/notes/create', {
       title: `${noteTitle} · 梳理笔记`,
       body: fullMd,
       content: fullMd,
       folder: defaultFolder,
      });
      savedPath = created?.path || '';
     } catch {}
     await recordConceptBehaviorEvent({ conceptId, conceptName: noteTitle, eventType: 'dialogue_understood', payload: { session_id: sessionId } });
     await recordConceptBehaviorEvent({ conceptId, conceptName: noteTitle, eventType: 'note_written', payload: { note_path: savedPath || `${defaultFolder}/${noteTitle}.md`, session_id: sessionId } });
     window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_understand' } }));
     close();
     await onCarryToNewSession?.({ title: noteTitle, summaryMarkdown: text, notePath: savedPath, finalizedChain });
    });
    footBox.querySelector('#btnUndAppend')?.addEventListener('click', async () => {
     const text = ed.value.trim();
     if (!text) return;
     let saved;
     try {
      saved = await api.post('/api/notes/append', { path, text: `\n\n${text}` });
     } catch {
      const merged = `${String(content || '').trimEnd()}\n\n${text}`;
      saved = await api.put('/api/notes/write', { path, content: merged });
     }
     await recordConceptBehaviorEvent({ conceptId, conceptName: noteTitle, eventType: 'dialogue_understood', payload: { session_id: sessionId } });
     await recordConceptBehaviorEvent({ conceptId, conceptName: noteTitle, eventType: 'note_written', payload: { note_path: saved?.path || path, session_id: sessionId } });
     window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_understand' } }));
     close();
     toast(`已追加进 ${saved?.path || path}，本节掌握进度也同步记下了`, '✓');
     await onSaved?.(saved?.path || path);
    });
    footBox.querySelector('#btnUndSaveNew').onclick = async () => {
     const text = ed.value.trim();
     if (!text) return;
     const fullMd = withFinalizedChainBlock(text);
     const created = await api.post('/api/notes/create', {
      title: `${noteTitle} · 梳理笔记`,
      body: fullMd,
      content: fullMd,
      folder: defaultFolder,
     });
     await recordConceptBehaviorEvent({ conceptId, conceptName: noteTitle, eventType: 'dialogue_understood', payload: { session_id: sessionId } });
     await recordConceptBehaviorEvent({ conceptId, conceptName: noteTitle, eventType: 'note_written', payload: { note_path: created.path, session_id: sessionId } });
     window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_understand' } }));
     close();
     toast(`已存进笔记库：${created.path}，本节掌握进度已更新`, '✓');
     await onSaved?.(created.path);
    };
   };

   renderQuestionsStep();
  },
 });
}
