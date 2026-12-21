/* 知络 KnowWeave · 笔记编辑增强器 (notes_editor_tools.js)
 * 1) 划词气泡条（Selection Bubble Bar）：加粗、斜体、行内代码、一键转行内公式 ($...$)、链接、划词问 AI
 * 2) 行首 `/` 块级斜杠菜单（Slash Block Menu）：支持中英/拼音过滤与键盘上下选择
 * 3) 智能粘贴：清理纯文本不可见 BOM / 多余 \r；粘贴剪贴板图片自动上传保存至笔记库 _assets 并插入链接
 */
import { api, isMobileUnconfigured } from './api.js?v=84';
import { translateUiString } from './i18n.js?v=84';
import { overlayExitMs } from './motion.js?v=84';
import { esc, toast } from './ui.js?v=84';

const SLASH_ITEMS = Object.freeze([
  { id: 'h1', badge: 'H1', label: '一级标题', desc: '大节标题', keywords: ['h1', 'heading', 'biaoti', 'bt'], insert: '# ', cursorOffset: 2 },
  { id: 'h2', badge: 'H2', label: '二级标题', desc: '章节标题', keywords: ['h2', 'section', 'zhangjie', 'zj'], insert: '## ', cursorOffset: 3 },
  { id: 'h3', badge: 'H3', label: '三级标题', desc: '小节子标题', keywords: ['h3', 'sub', 'zibiaoti', 'zbt'], insert: '### ', cursorOffset: 4 },
  { id: 'ul', badge: '•', label: '无序列表', desc: '项目符号列表', keywords: ['ul', 'bullet', 'list', 'liebiao', 'lb'], insert: '- ', cursorOffset: 2 },
  { id: 'ol', badge: '1.', label: '有序列表', desc: '编号步骤列表', keywords: ['ol', 'ordered', 'youxu', 'yx'], insert: '1. ', cursorOffset: 3 },
  { id: 'task', badge: '☐', label: '任务清单', desc: '可勾选待办项', keywords: ['task', 'todo', 'checkbox', 'daiban', 'db'], insert: '- [ ] ', cursorOffset: 6 },
  { id: 'quote', badge: '❝', label: '引用块', desc: '摘录与要点提示', keywords: ['quote', 'blockquote', 'yinyong', 'yy'], insert: '> ', cursorOffset: 2 },
  { id: 'math', badge: '∑', label: '块级公式', desc: '居中 LaTeX 公式块', keywords: ['math', 'latex', 'katex', 'gongshi', 'gs'], insert: '$$\n\n$$\n', cursorOffset: 3 },
  { id: 'code', badge: '</>', label: '代码块', desc: '带语法高亮的代码段', keywords: ['code', 'fence', 'daima', 'dm'], insert: '```python\n\n```\n', cursorOffset: 10 },
  { id: 'table', badge: '⊞', label: 'Markdown 表格', desc: '2 列对比表', keywords: ['table', 'biaoge', 'bg'], insert: '| 项目 | 说明 |\n| :--- | :--- |\n|  |  |\n', cursorOffset: 35 },
  { id: 'dag', badge: '⟐', label: '知识逻辑链图谱', desc: '从当前笔记生成交互式 DAG', keywords: ['dag', 'logic', 'luoji', 'lj', 'tupu'], action: 'logic' },
]);

function replaceRange(textarea, start, end, text, selectStart = null, selectEnd = null) {
  const val = textarea.value;
  textarea.value = val.slice(0, start) + text + val.slice(end);
  const posA = selectStart === null ? start + text.length : selectStart;
  const posB = selectEnd === null ? posA : selectEnd;
  textarea.focus();
  textarea.setSelectionRange(posA, posB);
  textarea.dispatchEvent(new Event('input', { bubbles: true }));
}

function wrapSelection(textarea, prefix, suffix, placeholder = '') {
  const s = textarea.selectionStart ?? 0;
  const e = textarea.selectionEnd ?? s;
  const selected = textarea.value.slice(s, e) || placeholder;
  replaceRange(textarea, s, e, `${prefix}${selected}${suffix}`, s + prefix.length, s + prefix.length + selected.length);
}

function getCaretViewportRect(textarea, caretIndex) {
  const taRect = textarea.getBoundingClientRect();
  const cs = window.getComputedStyle(textarea);
  const mirror = document.createElement('div');
  mirror.style.position = 'fixed';
  mirror.style.visibility = 'hidden';
  mirror.style.pointerEvents = 'none';
  mirror.style.whiteSpace = 'pre-wrap';
  mirror.style.wordWrap = 'break-word';
  mirror.style.overflow = 'hidden';
  mirror.style.left = `${taRect.left}px`;
  mirror.style.top = `${taRect.top}px`;
  mirror.style.width = `${taRect.width}px`;
  for (const prop of ['fontFamily', 'fontSize', 'fontWeight', 'lineHeight', 'letterSpacing', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'borderTopWidth', 'borderLeftWidth', 'boxSizing', 'tabSize']) {
    mirror.style[prop] = cs[prop];
  }
  mirror.textContent = textarea.value.slice(0, caretIndex);
  const marker = document.createElement('span');
  marker.textContent = '\u200b';
  mirror.appendChild(marker);
  document.body.appendChild(mirror);
  const mRect = marker.getBoundingClientRect();
  mirror.remove();
  const lineH = parseFloat(cs.lineHeight) || 22;
  return {
    left: Math.max(taRect.left + 8, Math.min(taRect.right - 16, mRect.left - textarea.scrollLeft)),
    top: Math.max(taRect.top + 4, Math.min(taRect.bottom - lineH, mRect.top - textarea.scrollTop)),
    height: lineH,
  };
}

export function attachNoteEditorEnhancements(textarea, { app, onInsertLogicDag } = {}) {
  if (!(textarea instanceof HTMLTextAreaElement)) return () => {};
  if (textarea.dataset.kwEnhanced === '1') return () => {};
  textarea.dataset.kwEnhanced = '1';

  let bubbleEl = null;
  let slashEl = null;
  let slashState = null; // { slashIdx, items, activeIdx }

  const closeBubble = (immediate = false) => {
    if (!bubbleEl) return;
    const el = bubbleEl;
    bubbleEl = null;
    if (immediate) {
      el.remove();
    } else {
      el.classList.add('is-closing');
      window.setTimeout(() => el.remove(), Math.max(80, overlayExitMs() + 16));
    }
  };

  const closeSlash = (immediate = false) => {
    slashState = null;
    if (!slashEl) return;
    const el = slashEl;
    slashEl = null;
    if (immediate) {
      el.remove();
    } else {
      el.classList.add('is-closing');
      window.setTimeout(() => el.remove(), Math.max(80, overlayExitMs() + 16));
    }
  };

  const showBubbleForSelection = () => {
    if (slashState) return;
    const s = textarea.selectionStart ?? 0;
    const e = textarea.selectionEnd ?? 0;
    if (e - s < 1 || !textarea.value.slice(s, e).trim()) {
      closeBubble();
      return;
    }
    const caret = getCaretViewportRect(textarea, Math.round((s + e) / 2));
    if (!bubbleEl || !bubbleEl.isConnected) {
      bubbleEl = document.createElement('div');
      bubbleEl.className = 'kw-note-bubble';
      bubbleEl.setAttribute('role', 'toolbar');
      bubbleEl.setAttribute('aria-label', translateUiString('划词格式工具条'));
      bubbleEl.innerHTML = `
        <button type="button" class="kw-nb-btn" data-nb="bold" title="${esc(translateUiString('加粗'))}"><b>B</b></button>
        <button type="button" class="kw-nb-btn" data-nb="italic" title="${esc(translateUiString('斜体'))}"><i>I</i></button>
        <button type="button" class="kw-nb-btn mono" data-nb="code" title="${esc(translateUiString('行内代码'))}">&lt;/&gt;</button>
        <button type="button" class="kw-nb-btn" data-nb="math" title="${esc(translateUiString('一键转为行内公式'))}">$x$</button>
        <button type="button" class="kw-nb-btn" data-nb="link" title="${esc(translateUiString('插入链接'))}">${esc(translateUiString('链接'))}</button>
        <span class="kw-nb-sep" aria-hidden="true"></span>
        <button type="button" class="kw-nb-btn is-accent" data-nb="ask" title="${esc(translateUiString('带着选中内容问 AI'))}">${esc(translateUiString('问 AI'))}</button>
      `;
      bubbleEl.addEventListener('mousedown', (ev) => ev.preventDefault());
      bubbleEl.addEventListener('click', async (ev) => {
        const btn = ev.target instanceof Element ? ev.target.closest('[data-nb]') : null;
        if (!btn) return;
        const act = btn.dataset.nb;
        const selStart = textarea.selectionStart ?? 0;
        const selEnd = textarea.selectionEnd ?? selStart;
        const rawSel = textarea.value.slice(selStart, selEnd);
        if (!rawSel) return;
        closeBubble(true);
        if (act === 'bold') wrapSelection(textarea, '**', '**');
        else if (act === 'italic') wrapSelection(textarea, '*', '*');
        else if (act === 'code') wrapSelection(textarea, '`', '`');
        else if (act === 'math') {
          const inner = rawSel.trim().replace(/^\$+|\$+$/g, '').trim();
          replaceRange(textarea, selStart, selEnd, `$${inner}$`, selStart + 1, selStart + 1 + inner.length);
        } else if (act === 'link') {
          replaceRange(textarea, selStart, selEnd, `[${rawSel}](https://)`, selStart + rawSel.length + 3, selStart + rawSel.length + 11);
        } else if (act === 'ask' && app?.chat) {
          const snippet = rawSel.trim().slice(0, 600);
          await app.switchView('chat', null, null, { fast: true });
          await app.chat.createNewSession('tutor', `请帮我深入拆解我在笔记中选中的这段内容：\n\n> ${snippet.replace(/\n/g, '\n> ')}`);
        }
      });
      document.body.appendChild(bubbleEl);
    }
    const bw = bubbleEl.offsetWidth || 260;
    const bh = bubbleEl.offsetHeight || 34;
    const left = Math.max(8, Math.min(window.innerWidth - bw - 8, caret.left - bw / 2));
    const openBelow = caret.top - bh - 10 < 8;
    const top = openBelow ? Math.min(window.innerHeight - bh - 8, caret.top + caret.height + 6) : Math.max(8, caret.top - bh - 8);
    bubbleEl.style.left = `${Math.round(left)}px`;
    bubbleEl.style.top = `${Math.round(top)}px`;
    bubbleEl.style.transformOrigin = openBelow ? 'top center' : 'bottom center';
  };

  const applySlashItem = (item) => {
    if (!slashState || !item) return;
    const { slashIdx } = slashState;
    const caret = textarea.selectionStart ?? slashIdx + 1;
    closeSlash(true);
    if (item.action === 'logic') {
      replaceRange(textarea, slashIdx, caret, '');
      onInsertLogicDag?.();
      return;
    }
    const insertText = item.insert || '';
    const targetCursor = slashIdx + (item.cursorOffset ?? insertText.length);
    replaceRange(textarea, slashIdx, caret, insertText, targetCursor, targetCursor);
  };

  const renderSlashMenu = () => {
    if (!slashState) return;
    const { slashIdx, items, activeIdx } = slashState;
    if (!items.length) {
      closeSlash();
      return;
    }
    if (!slashEl || !slashEl.isConnected) {
      slashEl = document.createElement('div');
      slashEl.className = 'popover kw-slash-pop';
      slashEl.setAttribute('role', 'listbox');
      slashEl.addEventListener('mousedown', (ev) => ev.preventDefault());
      slashEl.addEventListener('click', (ev) => {
        const btn = ev.target instanceof Element ? ev.target.closest('[data-slash-idx]') : null;
        if (!btn || !slashState) return;
        const item = slashState.items[Number(btn.dataset.slashIdx)];
        applySlashItem(item);
      });
      document.body.appendChild(slashEl);
    }
    slashEl.innerHTML = `<div class="pop-head">${esc(translateUiString('插入块级元素'))}</div><div class="pop-list">${items
      .map(
        (it, idx) => `<button type="button" class="pop-item ${idx === activeIdx ? 'active' : ''}" data-slash-idx="${idx}" role="option" aria-selected="${idx === activeIdx ? 'true' : 'false'}">
          <span class="p-sym">${esc(it.badge)}</span>
          <span class="p-main">
            <div class="p-title-row"><span>${esc(translateUiString(it.label))}</span></div>
            <div class="p-sub">${esc(translateUiString(it.desc))}</div>
          </span>
        </button>`
      )
      .join('')}</div>`;

    const caretRect = getCaretViewportRect(textarea, slashIdx);
    const pw = slashEl.offsetWidth || 268;
    const ph = slashEl.offsetHeight || 240;
    const openUp = window.innerHeight - (caretRect.top + caretRect.height) < ph + 16 && caretRect.top > ph;
    const left = Math.max(8, Math.min(window.innerWidth - pw - 8, caretRect.left));
    const top = openUp ? Math.max(8, caretRect.top - ph - 6) : Math.min(window.innerHeight - ph - 8, caretRect.top + caretRect.height + 6);
    slashEl.style.left = `${Math.round(left)}px`;
    slashEl.style.top = `${Math.round(top)}px`;
    slashEl.style.transformOrigin = openUp ? 'bottom left' : 'top left';
    slashEl.querySelector('.pop-item.active')?.scrollIntoView?.({ block: 'nearest' });
  };

  const checkSlashTrigger = () => {
    const pos = textarea.selectionStart ?? 0;
    if (pos !== (textarea.selectionEnd ?? pos)) {
      closeSlash();
      return;
    }
    const lineStart = textarea.value.lastIndexOf('\n', pos - 1) + 1;
    const before = textarea.value.slice(lineStart, pos);
    const match = before.match(/^(\s*)\/([A-Za-z0-9\u4e00-\u9fa5_-]{0,16})$/);
    if (!match) {
      closeSlash();
      return;
    }
    closeBubble(true);
    const q = (match[2] || '').toLowerCase();
    const filtered = SLASH_ITEMS.filter((it) => {
      if (!q) return true;
      const hay = `${it.label} ${translateUiString(it.label)} ${it.desc} ${it.keywords.join(' ')}`.toLowerCase();
      return hay.includes(q);
    });
    if (!filtered.length) {
      closeSlash();
      return;
    }
    slashState = {
      slashIdx: lineStart + match[1].length,
      items: filtered,
      activeIdx: 0,
    };
    renderSlashMenu();
  };

  const onKeyDown = (ev) => {
    if (!slashState) return;
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      slashState.activeIdx = (slashState.activeIdx + 1) % slashState.items.length;
      renderSlashMenu();
    } else if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      slashState.activeIdx = (slashState.activeIdx - 1 + slashState.items.length) % slashState.items.length;
      renderSlashMenu();
    } else if (ev.key === 'Enter' || ev.key === 'Tab') {
      ev.preventDefault();
      applySlashItem(slashState.items[slashState.activeIdx]);
    } else if (ev.key === 'Escape') {
      ev.preventDefault();
      closeSlash();
    }
  };

  const onPaste = async (ev) => {
    const dt = ev.clipboardData;
    if (!dt) return;
    // 1) 剪贴板图片粘贴：自动上传至笔记库 _assets 并插入标准 Markdown 图片语法
    const imgItem = Array.from(dt.items || []).find((it) => it.kind === 'file' && /^image\/(png|jpeg|webp|gif)$/i.test(it.type));
    if (imgItem && !isMobileUnconfigured()) {
      const file = imgItem.getAsFile();
      if (file) {
        ev.preventDefault();
        try {
          const dataUrl = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ''));
            reader.onerror = () => reject(new Error('read_failed'));
            reader.readAsDataURL(file);
          });
          const res = await api.post('/api/notes/assets', {
            filename: file.name || `paste-${Date.now()}.png`,
            data_url: dataUrl,
          });
          if (res?.markdown) {
            const s = textarea.selectionStart ?? 0;
            const e = textarea.selectionEnd ?? s;
            replaceRange(textarea, s, e, res.markdown);
            toast('图片已保存到笔记附件库', '✓', 2000);
          }
        } catch {
          toast('图片粘贴保存失败，请确认本机服务已连接', '△');
        }
        return;
      }
    }
    // 2) 纯文本粘贴自动清理 UTF-8 BOM 与多余 \r
    const rawText = dt.getData('text/plain');
    if (rawText && (rawText.includes('\uFEFF') || rawText.includes('\r'))) {
      ev.preventDefault();
      const cleaned = rawText.replace(/\uFEFF/g, '').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
      const s = textarea.selectionStart ?? 0;
      const e = textarea.selectionEnd ?? s;
      replaceRange(textarea, s, e, cleaned);
    }
  };

  const onSelectionCheck = () => window.requestAnimationFrame(showBubbleForSelection);
  const onDocPointerDown = (ev) => {
    const t = ev.target;
    if (bubbleEl && !bubbleEl.contains(t) && t !== textarea) closeBubble();
    if (slashEl && !slashEl.contains(t) && t !== textarea) closeSlash();
  };

  textarea.addEventListener('mouseup', onSelectionCheck);
  textarea.addEventListener('keyup', (ev) => {
    if (ev.shiftKey || ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') onSelectionCheck();
  });
  textarea.addEventListener('input', checkSlashTrigger);
  textarea.addEventListener('keydown', onKeyDown);
  textarea.addEventListener('paste', onPaste);
  textarea.addEventListener('scroll', () => {
    if (bubbleEl) closeBubble(true);
    if (slashEl) closeSlash(true);
  });
  document.addEventListener('pointerdown', onDocPointerDown);

  return () => {
    closeBubble(true);
    closeSlash(true);
    document.removeEventListener('pointerdown', onDocPointerDown);
  };
}
