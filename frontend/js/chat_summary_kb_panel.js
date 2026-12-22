/* 对话工作台子模块：会话重命名 / 知识总结与草稿复审弹窗 / 参考知识库挂载浮窗与智能推荐 */
import { api, isDesktopConnected, isMobileUnconfigured } from './api.js?v=84';
import { t } from './i18n.js?v=84';
import { esc, toast, openCustomPopover, openModal, enhanceSelects, composeControllerMethods, renderLoadingInlineHTML } from './ui.js?v=84';
import { renderMarkdown, hydrateInteractiveBlocks } from './markdown.js?v=84';
import { ICONS } from './icons.js?v=84';
import { completeDirectJsonTurn, getActiveDirectModel, hasConfiguredDirectModel } from './mobile_direct_llm.js?v=84';

class _ChatSummaryKbPanel {
 openRenameSessionModal(s) {
  openModal({
   title: '重命名会话',
   width: 440,
   bodyHTML: `<input class="input" id="renameSessInput" value="${esc(s.title || '')}">`,
   footHTML: `<button type="button" class="btn primary" id="saveSessTitle">保存</button>`,
   onMount: (mRoot, close) => {
    const inp = mRoot.querySelector('#renameSessInput');
    inp.focus();
    inp.select();
    mRoot.querySelector('#saveSessTitle').onclick = async () => {
     const v = inp.value.trim();
     if (v) {
      const updated = await api.put(`/api/chat/sessions/${s.id}`, { title: v });
      Object.assign(s, updated);
      this.render();
      this.renderSidebarSessions();
     }
     close();
    };
   },
  });
 }

 /* ==================== 总结确认并连入笔记库与知识树 ==================== */
 _syncLocalDraftRef(sid, draft, { status = null, notePath = '', messageId = '' } = {}) {
  if (!sid || !draft?.id) return;
  const s = this.getSession(sid);
  if (!s) return;
  const pl = draft.payload || {};
  const meta = { ...(s.meta || {}) };
  const prev = Array.isArray(meta.draft_refs) ? meta.draft_refs : [];
  const nextStatus = status || draft.status || 'pending';
  const entry = {
   id: draft.id,
   title: String(pl.title || '笔记草稿').slice(0, 80),
   style_name: String(pl.style_name || ''),
   status: nextStatus,
   note_path: notePath || pl?.result?.note || '',
   source: String(pl.source || 'summary'),
   message_id: messageId || String(pl.source_message_id || ''),
   updated: new Date().toISOString(),
  };
  meta.draft_refs = [entry, ...prev.filter((r) => r?.id !== draft.id)].slice(0, 16);
  s.meta = meta;
  this._patchDraftRefChipDOM?.(draft.id, nextStatus, entry.note_path, entry.title);
  try {
   window.dispatchEvent(new CustomEvent('kw:draft-status-changed', {
    detail: { id: draft.id, sid, status: nextStatus, notePath: entry.note_path, title: entry.title },
   }));
  } catch {}
 }

 async _generateDirectSummaryDraft(sid, styleId = 'deep_logic', sourceBodyOverride = '') {
  const st = this.slotState(sid);
  const s = this.getSession(sid);
  const cleanShort = String(styleId || 'deep_logic').replace(/^style:/, '');
  const styleDescMap = {
   deep_logic: '深度逻辑推导（核心直觉、前提条件、完整因果推导、例题与易错边界）',
   outline: '简明大纲（层次清晰的提纲要点，便于快速回看）',
   onepage: '一页纸速记（高密度速查表：定义、公式/对比表、3条避坑口诀）',
   cornell: '康奈尔笔记（核心问题线索、详细笔记区、底部一句话总结）',
   atomic: '原子卡片（单一核心概念拆解 + 最小例证 + [[双链]] 关联）',
   qa: '问答式（按核心疑问与清晰解答逐条整理）',
   textbook: '教科书式（规范定义、定理/机理、例题解析与习题思考）',
   vocab: '语言学习（核心词汇/表达、例句、近义辨析与常见误区）',
  };
  const styleLabelMap = {
   deep_logic: '深度逻辑推导',
   outline: '简明大纲',
   onepage: '一页纸速记',
   cornell: '康奈尔笔记',
   atomic: '原子卡片',
   qa: '问答式',
   textbook: '教科书式',
   vocab: '语言学习（词汇-例句-辨析）',
  };
  const modelEntry = getActiveDirectModel();
  if (!modelEntry) {
   throw new Error('请先在设置中配置一个手机直连模型，再使用整理存笔记功能');
  }
  const transcript = sourceBodyOverride
   ? sourceBodyOverride.slice(0, 12000)
   : (st.messages || [])
     .filter((m) => m && (m.role === 'user' || m.role === 'assistant') && String(m.content || '').trim())
     .slice(-18)
     .map((m) => `${m.role === 'user' ? '学习者' : '导师'}：${String(m.content || '').replace(/<think>[\s\S]*?<\/think>/gi, '').trim()}`)
     .join('\n\n')
     .slice(0, 12000);
  const folderFallback = this._inferSessionSubjectFolder?.(s) || this.app.defaultNoteFolder?.() || '学习笔记';
  const sysPrompt =
   '你是知络学习笔记整理助手。请根据对话内容按指定体裁提炼结构化 Markdown 笔记，严格只输出单个合法 JSON 对象（不要加额外说明），字段格式如下：\n' +
   '{"title":"简洁标题","folder":"学科文件夹名","body":"完整Markdown正文（支持LaTeX与[[双链]]）","concepts":[{"name":"核心概念","summary":"一句说明"}],"links":[{"from":"概念A","to":"概念B","type":"prereq","reason":"关联原因"}],"cards":[{"front":"记忆卡正面问题","back":"背面精简答案"}]}';
  const userPrompt = `目标笔记风格：${styleDescMap[cleanShort] || styleDescMap.deep_logic}\n建议文件夹：${folderFallback}\n对话标题：${s?.title || '学习对话'}\n\n待整理内容：\n${transcript}`;
  const res = await completeDirectJsonTurn({ systemPrompt: sysPrompt, userPrompt, modelEntry, maxTokens: 4096 });
  const parsed = res?.json && typeof res.json === 'object' ? res.json : {};
  const title = String(parsed.title || s?.title || '学习笔记').trim().slice(0, 80) || '学习笔记';
  const folder = String(parsed.folder || folderFallback).trim().replace(/^\/+|\/+$/g, '') || folderFallback;
  const body = String(parsed.body || res?.text || transcript).trim();
  const links = Array.isArray(parsed.links) ? parsed.links : [];
  const concepts = Array.isArray(parsed.concepts) ? parsed.concepts : [];
  const cards = Array.isArray(parsed.cards) ? parsed.cards : [];
  const payload = {
   title,
   folder,
   subject: folder,
   body,
   content: body,
   style: `style:${cleanShort}`,
   style_id: cleanShort,
   style_name: styleLabelMap[cleanShort] || cleanShort,
   concepts,
   links,
   cards,
   model_used: modelEntry.name || modelEntry.model || '直连模型',
   source: 'summary',
  };
  const savedRes = await api.post('/api/learn/drafts', {
   items: [{ kind: 'note', title, source_type: 'chat_summary', source_ref: sid, source_label: '手机直连整理', payload }],
  }).catch(() => null);
  const created = savedRes?.items?.[0];
  return {
   id: created?.id || `ldraft_${Date.now().toString(36)}`,
   status: 'pending',
   session_id: sid,
   local_direct: true,
   payload,
  };
 }

 async openSummaryModal(sid, styleId = null) {
  const st = this.slotState(sid);
  if (!st.messages.length) {
   toast('当前会话尚无对话内容可总结', '△');
   return;
  }
  toast('正在按笔记风格提炼结构化笔记与知识关联…', '◎');
  let draft;
  try {
   if ((!isDesktopConnected() || String(sid).startsWith('local-')) && hasConfiguredDirectModel()) {
    draft = await this._generateDirectSummaryDraft(sid, styleId || 'deep_logic');
   } else {
    draft = await api.post(`/api/chat/sessions/${sid}/end`, styleId ? { style: styleId } : {});
   }
  } catch (e) {
   toast(e?.message || '整理笔记失败', '✕');
   return;
  }
  this._syncLocalDraftRef(sid, draft);
  window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
  this.render();
  await this.refreshMeta();
  this.showDraftReviewModal(draft, sid);
 }

 showDraftReviewModal(draft, sid = null) {
  let activeDraft = draft;
  let p = draft.payload || {};
  const LINK_TYPES = [
   { value: 'prereq', label: '前置' },
   { value: 'extend', label: '延伸' },
   { value: 'part', label: '组成' },
   { value: 'contrast', label: '对比' },
   { value: 'similar', label: '相似' },
   { value: 'apply', label: '应用' },
   { value: 'cross', label: '跨科' },
  ];
  let linkItems = (p.links || []).map((l) => ({
   from: String(l.from || ''),
   to: String(l.to || ''),
   type: String(l.type || 'similar'),
   reason: String(l.reason || ''),
   confidence: Number(l.confidence || 0.7),
   origin: String(l.origin || 'ai'),
   checked: true,
  }));
  const buildConceptSuggestions = (pl) => {
   const set = new Set();
   if (pl.title) set.add(String(pl.title).trim());
   for (const c of pl.concepts || []) if (c?.name) set.add(String(c.name).trim());
   for (const c of pl.candidates || []) if (c?.name) set.add(String(c.name).trim());
   for (const l of linkItems) {
    if (l.from) set.add(l.from.trim());
    if (l.to) set.add(l.to.trim());
   }
   return Array.from(set).filter(Boolean).slice(0, 32);
  };
  const FALLBACK_STYLES = [
   { id: 'style:deep_logic', name: '深度逻辑推导' },
   { id: 'style:outline', name: '简明大纲' },
   { id: 'style:onepage', name: '一页纸速记' },
   { id: 'style:cornell', name: '康奈尔笔记' },
   { id: 'style:atomic', name: '原子卡片' },
   { id: 'style:qa', name: '问答式' },
   { id: 'style:textbook', name: '教科书式' },
   { id: 'style:vocab', name: '语言学习（词汇-例句-辨析）' },
  ];
  const allStyles = (this.meta?.styles || []).length ? this.meta.styles : FALLBACK_STYLES;
  const styleLabelMap = {};
  for (const st of [...FALLBACK_STYLES, ...allStyles]) {
   const shortKey = String(st.id || '').replace(/^style:/, '');
   if (shortKey) styleLabelMap[shortKey] = st.name || shortKey;
  }
  const rawStyleShort = String(p.style_id || p.style || 'deep_logic').replace(/^style:/, '');
  const styleOptions = allStyles
   .map((t) => `<option value="${esc(t.id)}" ${t.id === p.style || t.id === `style:${rawStyleShort}` ? 'selected' : ''}>${esc(t.name)}</option>`)
   .join('');

  const renderLinksHTML = () => {
   if (!linkItems.length) {
    return `<div class="tiny" style="padding:8px 2px">还没有关联连线，可以点右上角 + 添加关联 手动连一下，或者直接保存笔记。</div>`;
   }
   return linkItems
    .map(
     (l, idx) => `<div class="kw-draft-link-row ${l.checked ? '' : 'is-unchecked'}" data-link-row="${idx}">
      <div class="kw-draft-link-top">
       <input type="checkbox" data-link-chk="${idx}" ${l.checked ? 'checked' : ''} title="勾选则保存入知识网">
       <input class="input" data-link-field="from" data-link-i="${idx}" list="draftConceptDatalist" value="${esc(l.from)}" placeholder="起点概念">
       <select class="kw-link-type-sel" style="width:78px;flex:none" data-link-field="type" data-link-i="${idx}" title="关系类型">
        ${LINK_TYPES.map((lt) => `<option value="${lt.value}" ${lt.value === l.type ? 'selected' : ''}>${lt.label}</option>`).join('')}
       </select>
       <span class="tiny" style="flex:none">→</span>
       <input class="input" data-link-field="to" data-link-i="${idx}" list="draftConceptDatalist" value="${esc(l.to)}" placeholder="终点概念">
       <button type="button" class="icon-btn xs" data-link-del="${idx}" title="删除此关联" aria-label="删除关联">×</button>
      </div>
      <input class="input kw-draft-link-reason" data-link-field="reason" data-link-i="${idx}" value="${esc(l.reason)}" placeholder="说明为什么这两个概念相关（选填）">
     </div>`
    )
    .join('');
  };

  const renderModelBadge = (pl) => {
   const mName = pl.model_used || '当前模型';
   const sName = pl.style_name || '';
   if (pl.is_mock) {
    return `<span class="chip warn">离线模拟预览 · 请在设置中配置真实模型以生成深度推演笔记</span>`;
   }
   if (pl.source === 'chat_message') {
    return `<span class="chip">来自对话摘录 · 可修改内容与知识脉络或按风格重排后入库</span>`;
   }
   return `<span class="chip ok">由 ${esc(mName)} 深度生成${sName ? ` · ${esc(sName)}` : ''}</span>`;
  };

  openModal({
   title: `总结确认 · ${esc(p.title || '学习笔记')}`,
   width: 1080,
   bodyHTML: `
    <div style="display:flex;gap:10px;align-items:center;margin-bottom:10px;flex-wrap:wrap">
     <div style="flex:1;min-width:180px"><input class="input" id="draftTitle" value="${esc(p.title || '')}" placeholder="笔记标题"></div>
     <div style="width:140px"><input class="input" id="draftFolder" value="${esc(p.folder || p.subject || this.app.defaultNoteFolder?.() || '学习笔记')}" placeholder="文件夹"></div>
     <div class="seg kw-draft-style-seg" id="modalQuickStyleSeg" role="group" aria-label="快捷切换笔记体裁">
      <button type="button" data-quick-style="deep_logic" class="${rawStyleShort === 'deep_logic' ? 'on' : ''}">深度逻辑推导</button>
      <button type="button" data-quick-style="outline" class="${rawStyleShort === 'outline' ? 'on' : ''}">简明大纲</button>
      <button type="button" data-quick-style="onepage" class="${rawStyleShort === 'onepage' ? 'on' : ''}">一页纸速记</button>
     </div>
     ${
      styleOptions
       ? `<select class="input" id="draftStyleSel" style="width:170px">${styleOptions}</select>
         <button type="button" class="btn" id="btnRegenDraft">按此风格重排</button>`
       : ''
     }
    </div>
    <div id="draftMetaBadge" style="display:flex;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap">${renderModelBadge(p)}</div>
    <datalist id="draftConceptDatalist">${buildConceptSuggestions(p).map((c) => `<option value="${esc(c)}">`).join('')}</datalist>
    <div class="kw-draft-review-grid">
     <div class="kw-draft-col-src">
      <div class="tiny" style="margin-bottom:6px">Markdown 源码（可直接修改，支持 LaTeX 与 [[双链]]）</div>
      <textarea class="textarea mono" id="draftBody" rows="20">${esc(p.body || '')}</textarea>
     </div>
     <div class="kw-draft-col-prev">
      <div>
       <div class="tiny" style="margin-bottom:6px">实时排版预览（KaTeX）</div>
       <div class="card prose" id="draftLivePrev" style="max-height:320px;overflow-y:auto">${renderMarkdown(p.body || '')}</div>
      </div>
      <div>
       <div class="kw-draft-links-hd">
        <span class="tiny">知识脉络关联（可直接修改起点、关系、终点与理由，或手动新增）</span>
        <button type="button" class="btn sm ghost" id="btnAddDraftLink">+ 添加关联</button>
       </div>
       <div class="kw-draft-links-list" id="draftLinksBox" style="margin-top:6px">${renderLinksHTML()}</div>
      </div>
     </div>
    </div>
   `,
   footHTML: `
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
     <span class="tiny">确认后存成标准 Markdown 笔记并同步知识网与复习卡</span>
     <button type="button" class="btn sm ghost" id="btnModalGotoDrafts">打开草稿箱 →</button>
    </div>
    <div style="display:flex;gap:8px">
     <button type="button" class="btn" id="btnKeepDraft">先放草稿箱</button>
     <button type="button" class="btn primary" id="btnAcceptDraft">存入笔记并更新知识网 →</button>
    </div>
   `,
   onMount: (mRoot, close) => {
    const titleInp = mRoot.querySelector('#draftTitle');
    const folderInp = mRoot.querySelector('#draftFolder');
    const bodyInp = mRoot.querySelector('#draftBody');
    const prevBox = mRoot.querySelector('#draftLivePrev');
    const linksBox = mRoot.querySelector('#draftLinksBox');
    const badgeBox = mRoot.querySelector('#draftMetaBadge');
    const datalistEl = mRoot.querySelector('#draftConceptDatalist');

    const collectLinksPayload = (onlyChecked = true) =>
     linkItems
      .filter((x) => (!onlyChecked || x.checked) && x.from.trim() && x.to.trim() && x.from.trim() !== x.to.trim())
      .map((x) => ({
       from: x.from.trim(),
       to: x.to.trim(),
       type: x.type || 'similar',
       reason: (x.reason || '').trim(),
       confidence: Number(x.confidence || 0.8),
       origin: x.origin || 'user',
      }));

    const refreshLinksUI = () => {
     linksBox.innerHTML = renderLinksHTML();
     enhanceSelects(linksBox);
     linksBox.querySelectorAll('[data-link-chk]').forEach((cb) => {
      cb.onchange = () => {
       const idx = Number(cb.dataset.linkChk);
       if (linkItems[idx]) {
        linkItems[idx].checked = cb.checked;
        cb.closest('[data-link-row]')?.classList.toggle('is-unchecked', !cb.checked);
       }
      };
     });
     linksBox.querySelectorAll('[data-link-field]').forEach((inp) => {
      const syncField = () => {
       const idx = Number(inp.dataset.linkI);
       const f = inp.dataset.linkField;
       if (linkItems[idx]) {
        linkItems[idx][f] = inp.value;
        linkItems[idx].origin = 'user';
       }
      };
      inp.oninput = syncField;
      inp.onchange = syncField;
     });
     linksBox.querySelectorAll('[data-link-del]').forEach((btn) => {
      btn.onclick = () => {
       const idx = Number(btn.dataset.linkDel);
       linkItems.splice(idx, 1);
       refreshLinksUI();
      };
     });
    };

    const renderAndHydratePreview = (mdText) => {
     prevBox.innerHTML = renderMarkdown(mdText || '');
     hydrateInteractiveBlocks(prevBox, {
      onOpenNote: (target) => this.app.openNoteByTitle?.(target),
     });
    };
    renderAndHydratePreview(p.body || '');

    let prevHydrateTimer = 0;
    bodyInp.oninput = () => {
     clearTimeout(prevHydrateTimer);
     prevBox.innerHTML = renderMarkdown(bodyInp.value);
     prevHydrateTimer = setTimeout(() => {
      if (prevBox.isConnected) {
       hydrateInteractiveBlocks(prevBox, {
        onOpenNote: (target) => this.app.openNoteByTitle?.(target),
       });
      }
     }, 240);
    };
    mRoot.querySelector('#btnAddDraftLink')?.addEventListener('click', () => {
     const defaultTo = (p.concepts?.[0]?.name || titleInp.value || '').trim();
     linkItems.push({ from: '', to: defaultTo, type: 'prereq', reason: '', confidence: 0.9, origin: 'user', checked: true });
     refreshLinksUI();
     const inputs = linksBox.querySelectorAll('[data-link-field="from"]');
     inputs[inputs.length - 1]?.focus();
    });
    refreshLinksUI();

    const regenBtn = mRoot.querySelector('#btnRegenDraft');
    const selEl = mRoot.querySelector('#draftStyleSel');
    const quickSeg = mRoot.querySelector('#modalQuickStyleSeg');

    const applyRestyleInPlace = async (stId, stLabel = '') => {
     const cleanShort = String(stId || 'deep_logic').replace(/^style:/, '');
     const lbl = stLabel || styleLabelMap[cleanShort] || cleanShort;
     if (regenBtn) regenBtn.disabled = true;
     quickSeg?.querySelectorAll('button').forEach((b) => { b.disabled = true; });
     badgeBox.innerHTML = `<span class="chip accent">正在原地按 ${esc(lbl)} 切换体裁…</span>`;
     try {
      await persistDraftEdits();
      let nextDraft;
      if ((activeDraft.local_direct || !isDesktopConnected()) && hasConfiguredDirectModel()) {
       nextDraft = await this._generateDirectSummaryDraft(sid || activeDraft.session_id || this.activeSid, cleanShort, bodyInp.value);
       nextDraft.id = activeDraft.id;
      } else {
       nextDraft = await api.post(`/api/chat/drafts/${activeDraft.id}/restyle`, { style: cleanShort });
      }
      activeDraft = nextDraft;
      p = nextDraft.payload || {};
      linkItems = (p.links || []).map((l) => ({
       from: String(l.from || ''),
       to: String(l.to || ''),
       type: String(l.type || 'similar'),
       reason: String(l.reason || ''),
       confidence: Number(l.confidence || 0.7),
       origin: String(l.origin || 'ai'),
       checked: true,
      }));
      titleInp.value = p.title || titleInp.value;
      if (p.folder || p.subject) folderInp.value = p.folder || p.subject;
      bodyInp.value = p.body || '';
      renderAndHydratePreview(p.body || '');
      if (datalistEl) datalistEl.innerHTML = buildConceptSuggestions(p).map((c) => `<option value="${esc(c)}">`).join('');
      refreshLinksUI();
      badgeBox.innerHTML = renderModelBadge(p);
      const curShort = String(p.style_id || p.style || cleanShort).replace(/^style:/, '');
      quickSeg?.querySelectorAll('[data-quick-style]').forEach((b) => {
       b.classList.toggle('on', b.dataset.quickStyle === curShort);
      });
      if (selEl) {
       const matchOpt = Array.from(selEl.options).find((o) => o.value === p.style || o.value === `style:${curShort}`);
       if (matchOpt) selEl.value = matchOpt.value;
      }
      this._syncLocalDraftRef(sid || activeDraft.session_id, nextDraft);
      this.render();
      const headTitle = mRoot.closest('.modal-card')?.querySelector('.modal-head h3');
      if (headTitle && p.title) headTitle.textContent = `总结确认 · ${p.title}`;
      toast(`已原地切换为 ${lbl} 体裁`, '✓');
     } catch (e) {
      badgeBox.innerHTML = renderModelBadge(p);
      toast(e.message || '风格重排失败', '✕');
     } finally {
      if (regenBtn) regenBtn.disabled = false;
      quickSeg?.querySelectorAll('button').forEach((b) => { b.disabled = false; });
     }
    };

    regenBtn?.addEventListener('click', () => {
     const stId = selEl?.value || 'style:deep_logic';
     const stLabel = selEl?.options[selEl.selectedIndex]?.text || '所选风格';
     applyRestyleInPlace(stId, stLabel);
    });
    quickSeg?.addEventListener('click', (e) => {
     const b = e.target.closest('[data-quick-style]');
     if (!b) return;
     applyRestyleInPlace(b.dataset.quickStyle, b.textContent.trim());
    });

    const persistDraftEdits = async () => {
     const editPayload = {
      title: titleInp.value.trim(),
      folder: folderInp.value.trim(),
      body: bodyInp.value,
      content: bodyInp.value,
      links: collectLinksPayload(false),
     };
     if (activeDraft.local_direct || !isDesktopConnected()) {
      const updated = await api.put(`/api/learn/drafts/${encodeURIComponent(activeDraft.id)}`, { title: editPayload.title, payload: { ...p, ...editPayload } }).catch(() => null);
      if (updated) {
       activeDraft = { ...activeDraft, ...updated, payload: { ...p, ...editPayload } };
       this._syncLocalDraftRef(sid || activeDraft.session_id, activeDraft);
       this.render();
      }
      return;
     }
     const updated = await api
      .put(`/api/chat/drafts/${activeDraft.id}`, editPayload)
      .catch(() => null);
     if (updated) {
      activeDraft = updated;
      this._syncLocalDraftRef(sid || activeDraft.session_id, updated);
      this.render();
     }
    };

    mRoot.querySelector('#btnModalGotoDrafts')?.addEventListener('click', async () => {
     await persistDraftEdits();
     close();
     await this.app.switchView('learn', { tab: 'drafts' });
    });

    mRoot.querySelector('#btnKeepDraft').onclick = async () => {
     await persistDraftEdits();
     close();
     toast('修改已存进草稿箱，点 草稿箱索引 随时可以继续改', '□');
    };

    mRoot.querySelector('#btnAcceptDraft').onclick = async (ev) => {
     const btn = ev.currentTarget;
     if (btn.disabled) return;
     const prevTxt = btn.textContent;
     btn.disabled = true;
     btn.textContent = '入库中…';
     try {
      let res;
      const checkedLinks = collectLinksPayload(true);
      if (activeDraft.local_direct || !isDesktopConnected()) {
       const noteTitle = titleInp.value.trim() || '学习笔记';
       const noteFolder = folderInp.value.trim();
       const noteRec = await api.post('/api/notes/create', {
        title: noteTitle,
        folder: noteFolder,
        subject: noteFolder,
        content: bodyInp.value,
       });
       for (const lk of checkedLinks) {
        await api.post('/api/graph/concepts', { name: lk.from, subject: noteFolder || '综合学习' }).catch(() => {});
        await api.post('/api/graph/concepts', { name: lk.to, subject: noteFolder || '综合学习' }).catch(() => {});
        await api.post('/api/graph/links', { source: lk.from, target: lk.to, relation: lk.type || 'related' }).catch(() => {});
       }
       let cardCnt = 0;
       for (const c of Array.isArray(p.cards) ? p.cards : []) {
        if (c?.front) {
         await api.post('/api/learn/cards', { front: c.front, back: c.back || '', ref_id: noteTitle }).catch(() => {});
         cardCnt += 1;
        }
       }
       await api.del(`/api/learn/drafts/${encodeURIComponent(activeDraft.id)}`).catch(() => {});
       res = { note: noteRec?.path || `${noteFolder ? `${noteFolder}/` : ''}${noteTitle}.md`, links: checkedLinks, cards: cardCnt };
      } else {
       res = await api.post(`/api/chat/drafts/${activeDraft.id}/accept`, {
        title: titleInp.value.trim(),
        folder: folderInp.value.trim(),
        body: bodyInp.value,
        links: checkedLinks,
       });
      }
      this._syncLocalDraftRef(sid || activeDraft.session_id, activeDraft, { status: 'accepted', notePath: res.note || '' });
      window.dispatchEvent(new CustomEvent('kw:drafts-changed'));
      window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'chat_summary_accept' } }));
      close();
      await this.refreshMeta();
      this.refreshSessions().catch(() => {});
      this.render();
      toast(`已写入 ${res.note} · 连入 ${res.links?.length || 0} 条关系 · 新增 ${res.cards || 0} 张复习卡`, '✓');
      this.app.openNoteByPath(res.note);
     } catch (e) {
      toast(e?.message || '批准入库失败', '✕');
      if (btn.isConnected) {
       btn.disabled = false;
       btn.textContent = prevTxt;
      }
     }
    };
   },
  });
 }

 /* ==================== 对话模式：参考知识库搜索与自动推荐 ==================== */
 syncKbToolbarUI(sid, slot = 0) {
  const s = this.getSession(sid);
  const count = (s?.kb_ids || []).length;
  const pane = this.root?.querySelector(`.chat-pane[data-slot="${slot}"]`) || this.root;
  const btn = pane?.querySelector(`#btnKbPick-${slot}`) || pane?.querySelector(`[data-open-kb-pick="${slot}"]`);
  if (btn) {
   btn.classList.toggle('is-skill-on', count > 0);
   const lbl = btn.querySelector('.pill-lbl') || btn.querySelector('span:last-of-type');
   if (lbl) lbl.textContent = count ? `参考库 (${count})` : '参考库';
  }
  const legacyBtn = pane?.querySelector('[data-pop="kb"]');
  if (legacyBtn) {
   legacyBtn.classList.toggle('model-pill', count > 0);
   const l2 = legacyBtn.querySelector('span:nth-child(2)');
   if (l2) {
    l2.textContent = count
     ? `知识库 · 已挂载 ${count} 个`
     : (this.meta?.kbs || []).length
     ? '知识库 · 未挂载'
     : '知识库 · 未建库';
   }
  }
 }

 async saveSessionKbIds(sid, slot, nextIds) {
  const s = this.getSession(sid);
  if (!s) return [];
  const dedup = Array.from(new Set((Array.isArray(nextIds) ? nextIds : []).filter(Boolean)));
  const curSid = s.id || sid;
  s.kb_ids = dedup;
  if (!String(curSid).startsWith('local-') && !isMobileUnconfigured()) {
   const u = await api.put(`/api/chat/sessions/${curSid}`, { kb_ids: dedup }).catch(() => null);
   if (u && Array.isArray(u.kb_ids)) Object.assign(s, u);
  }
  this._persistOfflineSessionsCache?.();
  this.syncKbToolbarUI(curSid, slot);
  this.updateComposerContextRing(curSid, slot);
  return s.kb_ids || dedup;
 }

 _localFallbackRecommendKbs(query = '', limit = 4) {
  const kbs = this.meta?.kbs || [];
  const q = String(query || '').trim().toLowerCase();
  if (!q) {
   return {
    source: 'popular',
    recommendations: [...kbs]
     .sort((a, b) => Number(b.chunk_count || 0) - Number(a.chunk_count || 0))
     .slice(0, limit)
     .map((k) => ({ ...k, score: 1, reason: `收录 ${k.doc_count ?? 0} 篇资料` })),
   };
  }
  const toks = q.split(/\s+/).filter(Boolean);
  const scored = kbs
   .map((k) => {
    const hay = `${k.name || ''} ${k.description || ''}`.toLowerCase();
    let sc = 0;
    if (hay.includes(q)) sc += 10;
    for (const tk of toks) if (hay.includes(tk)) sc += 4;
    return { ...k, score: sc, reason: sc > 0 ? `匹配“${query.trim().slice(0, 14)}”` : '' };
   })
   .filter((x) => x.score > 0)
   .sort((a, b) => b.score - a.score)
   .slice(0, limit);
  return { source: 'query', recommendations: scored };
 }

 async fetchKbRecommendations(query, sid, limit = 4, mode = 'recommend') {
  const q = String(query || '').trim().slice(0, 320);
  if (isMobileUnconfigured()) return this._localFallbackRecommendKbs(q, limit);
  const sessId = mode === 'search' ? null : (sid && !String(sid).startsWith('local-') ? sid : null);
  try {
   const res = await api.post('/api/kb/recommend', { query: q, session_id: sessId, limit, mode });
   if (res && Array.isArray(res.recommendations)) return res;
  } catch {
   // ignore and fall back locally
  }
  return this._localFallbackRecommendKbs(q, limit);
 }

 openKbMountPopover(anchor, sid, slot = 0) {
  const s = this.getSession(sid);
  if (!s) return;
  const curSid = s.id || sid;
  const pane = this.root?.querySelector(`.chat-pane[data-slot="${slot}"]`) || this.root;
  const inputEl = pane?.querySelector(`#input-${slot}`);
  const initialDraft = String(inputEl?.value || '').trim();

  openCustomPopover(
   anchor,
   (pop, { close, reposition }) => {
    const selectedSet = new Set(s.kb_ids || []);
    let deepReading = Boolean(s.settings?.deep_reading);
    let searchQ = '';
    let onlyMounted = false;
    let autoRecs = [];
    let autoSource = '';
    let autoCtxLabel = '';
    let autoLoading = true;
    let searchRecs = [];
    let searchTimer = 0;
    let searchSeq = 0;

    const searchIconSvg = `<svg viewBox="0 0 18 18" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="8" cy="8" r="5.2"/><path d="M12 12l3.5 3.5"/></svg>`;

    pop.innerHTML = `
     <div class="kb-pop-head">
      <div class="kb-pop-head-title">
       <span>挂载参考知识库</span>
       <span class="kb-pop-count" id="kbPopCount"></span>
      </div>
      <div class="kb-pop-head-acts" id="kbPopActs"></div>
     </div>
     <div class="kb-pop-search-wrap">
      <span class="kb-pop-search-ico" aria-hidden="true">${searchIconSvg}</span>
      <input type="text" class="kb-pop-search-inp" id="kbPopSearch" placeholder="搜索库名、学科或定理（如：数据库、实变、Sylow…）" autocomplete="off" spellcheck="false">
      <button type="button" class="kb-pop-search-clear hidden" id="kbPopSearchClear" title="清空搜索" aria-label="清空搜索">×</button>
     </div>
     <div class="kb-pop-scroll" id="kbPopScroll"></div>
     <div style="padding:8px 12px;border-top:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;gap:8px">
      <div style="display:grid;gap:2px">
       <span style="font-size:12.5px;font-weight:500">显式深度精读模式</span>
       <span class="tiny" id="kbDeepReadHint" style="color:var(--ink-3)">${deepReading ? '已开启 AI 精筛与定向压缩' : '默认本地极速关键词检索（零额外模型调用）'}</span>
      </div>
      <label class="switch" title="开启后本会话检索将启用 AI 精筛与定向压缩">
       <input type="checkbox" id="kbDeepReadingToggle" ${deepReading ? 'checked' : ''}>
       <span class="track"></span>
      </label>
     </div>
     <div class="pop-foot">
      <button type="button" class="pop-foot-btn" id="kbPopManageBtn">${ICONS.plus}<span>管理与上传知识库</span></button>
     </div>
    `;

    const countEl = pop.querySelector('#kbPopCount');
    const actsEl = pop.querySelector('#kbPopActs');
    const searchInp = pop.querySelector('#kbPopSearch');
    const clearSearchBtn = pop.querySelector('#kbPopSearchClear');
    const scrollEl = pop.querySelector('#kbPopScroll');
    const deepReadInp = pop.querySelector('#kbDeepReadingToggle');
    const deepReadHint = pop.querySelector('#kbDeepReadHint');

    deepReadInp?.addEventListener('change', async () => {
     deepReading = Boolean(deepReadInp.checked);
     if (deepReadHint) {
      deepReadHint.textContent = deepReading ? '已开启 AI 精筛与定向压缩' : '默认本地极速关键词检索（零额外模型调用）';
     }
     const nextSettings = { ...(s.settings || {}), deep_reading: deepReading };
     s.settings = nextSettings;
     try {
      if (!isMobileUnconfigured() && curSid && !String(curSid).startsWith('local-')) {
       await api.put(`/api/chat/sessions/${encodeURIComponent(curSid)}`, { settings: nextSettings });
      }
      toast(deepReading ? '已开启本会话深度精读（AI 精筛压缩）' : '已切回极速关键词检索（零额外 LLM 调用）', '✓', 2400);
     } catch (err) {
      toast(err?.message || '保存深度精读开关失败', '△', 3000);
     }
    });

    const sourceLabel = (src, ctxLbl = '') => {
     const clip = ctxLbl ? `“${ctxLbl.slice(0, 14)}${ctxLbl.length > 14 ? '…' : ''}”` : '';
     if (src === 'query') return `自动推荐 · 基于输入${clip}`;
     if (src === 'session') return `自动推荐 · 基于${clip || '当前对话'}`;
     if (src === 'profile') return '自动推荐 · 贴合你的专业';
     return '自动推荐';
    };

    const renderRow = (k, reasonText = '') => {
     const active = selectedSet.has(k.id);
     const metaStr = `${k.doc_count ?? 0} 篇 · ${k.chunk_count ?? 0} 切块`;
     const subDesc = !reasonText && k.description ? ` · ${k.description}` : '';
     return `<button type="button" class="pop-item ${active ? 'active' : ''}" data-kb-id="${esc(k.id)}">
      <span class="p-sym">${ICONS.kb}</span>
      <span class="p-main">
       <div class="p-title-row"><span>${esc(k.name)}</span></div>
       ${reasonText ? `<div class="kb-pop-reason">${esc(reasonText)}</div>` : ''}
       <div class="kb-pop-meta">${esc(metaStr + subDesc)}</div>
      </span>
      <span class="p-check">${active ? '<span class="p-active-dot" aria-hidden="true"></span>' : ''}</span>
     </button>`;
    };

    const renderHeadAndList = () => {
     const allKbs = this.meta?.kbs || [];
     const selCnt = selectedSet.size;
     if (countEl) countEl.textContent = selCnt ? `已挂 ${selCnt}` : `共 ${allKbs.length} 库`;
     if (actsEl) {
      actsEl.innerHTML = `<button type="button" class="kb-pop-mini-btn is-icon" data-kb-act="refresh" title="刷新参考知识库列表" aria-label="刷新参考知识库列表">${ICONS.refresh}</button>${
       selCnt
        ? `<button type="button" class="kb-pop-mini-btn ${onlyMounted ? 'active' : ''}" data-kb-act="only">${onlyMounted ? '看全部' : '仅看已挂'}</button>
           <button type="button" class="kb-pop-mini-btn" data-kb-act="clear">清空</button>`
        : ''
      }`;
     }
     clearSearchBtn?.classList.toggle('hidden', !searchQ);

     if (!allKbs.length) {
      scrollEl.innerHTML = `<div class="kb-pop-empty">尚未创建知识库，点击下方即可上传教材或讲义</div>`;
      reposition();
      return;
     }

     const q = searchQ.trim();
     const ql = q.toLowerCase();
     const tokens = ql.split(/\s+/).filter(Boolean);

     if (q) {
      const reasonById = new Map();
      const scoreById = new Map();
      for (const r of searchRecs) {
       reasonById.set(r.id, r.reason || '');
       scoreById.set(r.id, Number(r.score || 0));
      }
      const matched = allKbs
       .filter((k) => {
        if (onlyMounted && !selectedSet.has(k.id)) return false;
        if (scoreById.has(k.id)) return true;
        const hay = `${k.name || ''} ${k.description || ''}`.toLowerCase();
        return tokens.every((tk) => hay.includes(tk));
       })
       .sort((a, b) => {
        const aNameHit = (a.name || '').toLowerCase().includes(ql) ? 1 : 0;
        const bNameHit = (b.name || '').toLowerCase().includes(ql) ? 1 : 0;
        if (aNameHit !== bNameHit) return bNameHit - aNameHit;
        const scDiff = (scoreById.get(b.id) || 0) - (scoreById.get(a.id) || 0);
        if (Math.abs(scDiff) > 0.1) return scDiff;
        return Number(b.chunk_count || 0) - Number(a.chunk_count || 0);
       });

      if (!matched.length) {
       scrollEl.innerHTML = `<div class="kb-pop-empty">未找到与“${esc(q)}”匹配的参考库<br>可尝试换个学科名或核心定理关键词</div>`;
      } else {
       scrollEl.innerHTML = `
        <div class="kb-pop-sec-hd"><span>匹配结果 (${matched.length})</span></div>
        ${matched.map((k) => renderRow(k, reasonById.get(k.id) || '')).join('')}
       `;
      }
      reposition();
      return;
     }

     if (onlyMounted) {
      const mountedList = allKbs.filter((k) => selectedSet.has(k.id));
      scrollEl.innerHTML = mountedList.length
       ? `<div class="kb-pop-sec-hd"><span>当前已挂载 (${mountedList.length})</span></div>${mountedList.map((k) => renderRow(k)).join('')}`
       : `<div class="kb-pop-empty">当前会话未挂载任何参考库</div>`;
      reposition();
      return;
     }

     let recHTML = '';
     if (autoLoading) {
      recHTML = `<div class="kb-pop-rec"><div class="kb-pop-sec-hd">${renderLoadingInlineHTML('自动推荐加载中…')}</div></div>`;
     } else if (autoRecs.length) {
      const unmountedRecs = autoRecs.filter((r) => !selectedSet.has(r.id));
      recHTML = `<div class="kb-pop-rec">
       <div class="kb-pop-sec-hd">
        <span>${esc(sourceLabel(autoSource, autoCtxLabel))}</span>
        ${unmountedRecs.length ? `<button type="button" class="kb-rec-all-btn" data-kb-act="mount-rec">一键挂载推荐</button>` : ''}
       </div>
       ${autoRecs.slice(0, 3).map((r) => renderRow(r, r.reason || '')).join('')}
      </div>`;
     } else if (autoSource === 'none') {
      recHTML = `<div class="kb-pop-rec"><div class="kb-pop-sec-hd"><span>当前对话暂无明确学科指向，可在上方输入关键词搜索</span></div></div>`;
     }

     const sortedAll = [...allKbs].sort((a, b) => {
      const aSel = selectedSet.has(a.id) ? 1 : 0;
      const bSel = selectedSet.has(b.id) ? 1 : 0;
      if (aSel !== bSel) return bSel - aSel;
      return 0;
     });

     scrollEl.innerHTML = `
      ${recHTML}
      <div class="kb-pop-sec-hd"><span>全部参考库 (${sortedAll.length})</span></div>
      ${sortedAll.map((k) => renderRow(k)).join('')}
     `;
     reposition();
    };

    const commitSelection = async () => {
     await this.saveSessionKbIds(curSid, slot, Array.from(selectedSet));
     renderHeadAndList();
    };

    pop.addEventListener('click', async (ev) => {
     const manageBtn = ev.target.closest('#kbPopManageBtn');
     if (manageBtn) {
      close();
      this.app.switchView('studio', 'kb');
      return;
     }
     const actBtn = ev.target.closest('[data-kb-act]');
     if (actBtn) {
      const act = actBtn.dataset.kbAct;
      if (act === 'refresh') {
       actBtn.disabled = true;
       try {
        if (!isMobileUnconfigured()) {
         await api.post('/api/kb/refresh', {}).catch(() => null);
        }
        const fresh = await api.get('/api/kb').catch(() => null);
        if (Array.isArray(fresh)) this.meta.kbs = fresh;
        const res = await this.fetchKbRecommendations(searchQ.trim() || initialDraft, curSid, 4, searchQ.trim() ? 'search' : 'recommend');
        if (!pop.isConnected) return;
        if (searchQ.trim()) searchRecs = res.recommendations || [];
        else {
         autoSource = res.source || '';
         autoCtxLabel = res.context_label || '';
         autoRecs = res.recommendations || [];
        }
        renderHeadAndList();
        toast(`已刷新参考库（共 ${(this.meta?.kbs || []).length} 个）`, '✓', 1800);
       } finally {
        actBtn.disabled = false;
       }
      } else if (act === 'only') {
       onlyMounted = !onlyMounted;
       renderHeadAndList();
      } else if (act === 'clear') {
       selectedSet.clear();
       onlyMounted = false;
       await commitSelection();
       toast('已清空本会话挂载的参考库', '◎', 1800);
      } else if (act === 'mount-rec') {
       const toAdd = autoRecs.filter((r) => !selectedSet.has(r.id)).slice(0, 2);
       for (const r of toAdd) selectedSet.add(r.id);
       await commitSelection();
       if (toAdd.length) {
        toast(`已一键挂载：${toAdd.map((r) => r.name).join('、')}`, '✓', 2400);
       }
      }
      return;
     }
     const row = ev.target.closest('[data-kb-id]');
     if (row) {
      const kid = row.dataset.kbId;
      if (!kid) return;
      if (selectedSet.has(kid)) selectedSet.delete(kid);
      else selectedSet.add(kid);
      await commitSelection();
     }
    });

    clearSearchBtn?.addEventListener('click', () => {
     searchQ = '';
     searchRecs = [];
     if (searchInp) {
      searchInp.value = '';
      searchInp.focus();
     }
     renderHeadAndList();
    });

    searchInp?.addEventListener('input', () => {
     searchQ = searchInp.value || '';
     renderHeadAndList();
     clearTimeout(searchTimer);
     const qTrim = searchQ.trim();
     if (qTrim.length < 2) {
      searchRecs = [];
      return;
     }
     const mySeq = ++searchSeq;
     searchTimer = setTimeout(async () => {
      const res = await this.fetchKbRecommendations(qTrim, null, 8, 'search');
      if (mySeq !== searchSeq || !pop.isConnected) return;
      searchRecs = res.recommendations || [];
      renderHeadAndList();
     }, 180);
    });

    renderHeadAndList();
    if ((window.innerWidth || 1280) > 860) {
     setTimeout(() => searchInp?.focus(), 30);
    }

    (async () => {
     const fresh = await api.get('/api/kb').catch(() => null);
     if (Array.isArray(fresh)) this.meta.kbs = fresh;
     const res = await this.fetchKbRecommendations(initialDraft, curSid, 4, 'recommend');
     if (!pop.isConnected) return;
     autoLoading = false;
     autoSource = res.source || '';
     autoCtxLabel = res.context_label || '';
     autoRecs = res.recommendations || [];
     renderHeadAndList();
    })();
   },
   { preferTop: true, width: 384, maxHeight: 468, className: 'kb-mount-pop' }
  );
 }

 clearDraftKbRecommend(slot = 0) {
  this._kbRecTimers = this._kbRecTimers || {};
  this._kbRecDismissed = this._kbRecDismissed || {};
  clearTimeout(this._kbRecTimers[slot]);
  this._kbRecDismissed[slot] = false;
  const strip = this.root?.querySelector(`#kb-rec-strip-${slot}`);
  if (strip) {
   strip.classList.add('hidden');
   strip.innerHTML = '';
  }
 }

 scheduleDraftKbRecommend(sid, slot, draftText) {
  this._kbRecTimers = this._kbRecTimers || {};
  this._kbRecSeq = this._kbRecSeq || {};
  this._kbRecDismissed = this._kbRecDismissed || {};
  clearTimeout(this._kbRecTimers[slot]);

  const strip = this.root?.querySelector(`#kb-rec-strip-${slot}`);
  if (!strip) return;
  const txt = String(draftText || '').trim();
  if (!txt) {
   this._kbRecDismissed[slot] = false;
   strip.classList.add('hidden');
   strip.innerHTML = '';
   return;
  }
  if (this._kbRecDismissed[slot] || txt.length < 4 || txt.startsWith('/') || !(this.meta?.kbs || []).length) {
   if (txt.length < 4 || txt.startsWith('/')) {
    strip.classList.add('hidden');
    strip.innerHTML = '';
   }
   return;
  }

  const mySeq = (this._kbRecSeq[slot] = (this._kbRecSeq[slot] || 0) + 1);
  this._kbRecTimers[slot] = setTimeout(async () => {
   const s = this.getSession(sid);
   if (!s) return;
   const curSid = s.id || sid;
   const res = await this.fetchKbRecommendations(txt, curSid, 3, 'recommend');
   const liveSlotSid = slot === 1 ? this.splitSid : this.activeSid;
   if (liveSlotSid !== curSid || mySeq !== this._kbRecSeq[slot] || this._kbRecDismissed[slot]) return;
   const pane = this.root?.querySelector(`.chat-pane[data-slot="${slot}"]`) || this.root;
   const liveInput = pane?.querySelector(`#input-${slot}`);
   if (!liveInput || String(liveInput.value || '').trim().length < 4) return;

   const mounted = new Set(s.kb_ids || []);
   const picks = (res.recommendations || [])
    .filter((r) => res.source === 'query' && Number(r.score || 0) >= 6.5 && !mounted.has(r.id))
    .slice(0, 2);

   if (!picks.length) {
    strip.classList.add('hidden');
    strip.innerHTML = '';
    return;
   }

   strip.innerHTML = `
    <span class="kb-rec-strip-lbl">${ICONS.kb}<span>自动推荐参考库：</span></span>
    ${picks
     .map(
      (r) =>
       `<button type="button" class="kb-rec-add-btn" data-rec-mount-kb="${esc(r.id)}" title="${esc(r.reason || r.name)}"><span>+ ${esc(r.name)}</span></button>`
     )
     .join('')}
    <button type="button" class="kb-rec-more-btn" data-rec-open-all="1">搜索全部</button>
    <button type="button" class="kb-rec-dismiss" data-rec-dismiss="1" title="暂不推荐" aria-label="关闭推荐">×</button>
   `;
   strip.classList.remove('hidden');

   strip.onclick = async (ev) => {
    const dis = ev.target.closest('[data-rec-dismiss]');
    if (dis) {
     this._kbRecDismissed[slot] = true;
     strip.classList.add('hidden');
     strip.innerHTML = '';
     return;
    }
    const more = ev.target.closest('[data-rec-open-all]');
    if (more) {
     const anchor = pane?.querySelector(`#btnKbPick-${slot}`) || more;
     this.openKbMountPopover(anchor, curSid, slot);
     return;
    }
    const addBtn = ev.target.closest('[data-rec-mount-kb]');
    if (addBtn) {
     const kid = addBtn.dataset.recMountKb;
     const target = picks.find((x) => x.id === kid);
     const nextIds = Array.from(new Set([...(s.kb_ids || []), kid]));
     await this.saveSessionKbIds(curSid, slot, nextIds);
     toast(`已挂载“${target?.name || '参考库'}”`, '✓', 2200);
     addBtn.remove();
     if (!strip.querySelector('[data-rec-mount-kb]')) {
      strip.classList.add('hidden');
      strip.innerHTML = '';
     }
    }
   };
  }, 460);
 }
}

export function attachChatSummaryKbPanel(proto) {
 composeControllerMethods(proto, _ChatSummaryKbPanel, 'ChatSummaryKbPanel');
}
