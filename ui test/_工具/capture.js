// 在真实运行的 KnowWeave 页面里执行：把指定板块的 HTML 和「真正作用到它身上的 CSS 规则」抠出来。
// 由 extract_ui.py 通过 Playwright page.evaluate 调用，参数是 [blocks]。
([blocks]) => {
  const SKIP_HREF = /\/vendor\/|tokens\.css/;
  const INHERITED = new Set(['color', 'font', 'font-synthesis', '-webkit-text-size-adjust', 'text-size-adjust',
    'container', 'container-type', 'container-name', 'font-family', 'font-size', 'font-weight', 'font-style', 'font-variant',
    'font-feature-settings', 'font-variation-settings', 'line-height', 'letter-spacing', 'word-spacing',
    'text-align', 'text-transform', 'text-indent', 'white-space', 'word-break', 'overflow-wrap', 'hyphens',
    'direction', 'visibility', 'cursor', 'color-scheme', 'accent-color', 'caret-color', '-webkit-font-smoothing',
    'text-rendering', 'font-kerning', 'tab-size', 'list-style', 'list-style-type', 'quotes']);
  const STATE_RE = /:(hover|active|focus-visible|focus-within|focus|visited|checked|disabled|enabled|indeterminate|placeholder-shown|target|invalid|valid|user-invalid)\b/;
  const STRIP_RE = /::?(before|after|placeholder|marker|selection|first-line|first-letter|backdrop|file-selector-button|-webkit-[\w-]+|-moz-[\w-]+)|:(hover|active|focus-visible|focus-within|focus|visited|checked|disabled|enabled|indeterminate|placeholder-shown|target|invalid|valid|user-invalid)\b/g;
  const INTERACTIVE = 'button, a[href], input, textarea, select, label, summary, [role=button], [role=tab], [role=switch], [role=checkbox], [contenteditable=true]';
  const MOTION_RE = /^(transition|animation|will-change)/;

  const stripSel = (s) => {
    STRIP_RE.lastIndex = 0;
    if (!/::?[a-z-]/i.test(s.replace(/:(not|is|where|has|nth-[\w-]+|first-child|last-child|only-child|first-of-type|last-of-type|only-of-type|root|empty|lang|dir)\b/g, ''))) return s;
    let t = s.replace(STRIP_RE, '').replace(/\s*([>+~])\s*/g, ' $1 ').trim();
    const toks = t.split(/\s+/).filter(Boolean);
    const out = [];
    const isComb = (x) => x === '>' || x === '+' || x === '~';
    for (const tok of toks) {
      if (isComb(tok) && (out.length === 0 || isComb(out[out.length - 1]))) out.push('*');
      out.push(tok);
    }
    if (out.length && isComb(out[out.length - 1])) out.push('*');
    return out.join(' ').replace(/\(\s*\)/g, '(*)') || '*';
  };
  const splitSel = (sel) => {
    const out = []; let depth = 0, cur = '', q = null;
    for (const ch of sel) {
      if (q) { cur += ch; if (ch === q) q = null; continue; }
      if (ch === '"' || ch === "'") { q = ch; cur += ch; continue; }
      if (ch === '(' || ch === '[') depth++;
      if (ch === ')' || ch === ']') depth--;
      if (ch === ',' && depth === 0) { out.push(cur.trim()); cur = ''; continue; }
      cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  };
  const splitDecls = (body) => {
    const out = []; let depth = 0, cur = '', q = null;
    for (const ch of body) {
      if (q) { cur += ch; if (ch === q) q = null; continue; }
      if (ch === '"' || ch === "'") { q = ch; cur += ch; continue; }
      if (ch === '(') depth++;
      if (ch === ')') depth--;
      if (ch === ';' && depth === 0) { if (cur.trim()) out.push(cur.trim()); cur = ''; continue; }
      cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  };
  const ruleBody = (rule) => {
    const t = rule.cssText; const i = t.indexOf('{');
    return t.slice(i + 1, t.lastIndexOf('}')).trim();
  };
  const isVisible = (el) => {
    const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.display !== 'none' && cs.visibility !== 'hidden';
  };
  const label = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') || el.getAttribute('placeholder') ||
    el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40);

  // ---------- 1. 找到板块 ----------
  const found = blocks.map((b) => {
    const el = document.querySelector(b.selector);
    return el && isVisible(el) ? el : null;
  });

  // ---------- 2. 给每个元素分类：按钮 / 图标 / 容器 / 文字 ----------
  const kindOf = (el, root) => {
    const inter = el.closest(INTERACTIVE);
    if (inter && root.contains(inter)) return 'button';
    if (el instanceof SVGElement || el.matches('img, canvas, picture, video, i, [class*="icon"], [class*="emblem"], [class*="glyph"], [class*="epicycle"], [class*="orbit"]')) return 'icon';
    const kids = [...el.children].filter((c) => { const d = getComputedStyle(c).display; return d !== 'inline' && d !== 'none'; });
    if (kids.length > 0) return 'container';
    return 'text';
  };
  const blockEls = found.map((root) => (root ? [root, ...root.querySelectorAll('*')] : []));
  const elIndex = found.map((root, bi) => new Map(blockEls[bi].map((e, i) => [e, i])));
  const elKind = blockEls.map((els, bi) => els.map((e) => kindOf(e, found[bi])));
  const elCats = blockEls.map((els) => els.map(() => new Set()));
  const ancestorSets = found.map((root) => {
    const a = []; let p = root ? root.parentElement : null;
    while (p) { a.push(p); p = p.parentElement; }
    return a;
  });

  // ---------- 3. 遍历全部样式表 ----------
  const rules = [], ancestorRules = [], keyframes = {}, notes = [];
  let order = 0;
  const walk = (list, wrappers, src) => {
    for (const rule of list) {
      if (rule instanceof CSSImportRule) {
        if (!rule.href || SKIP_HREF.test(rule.href) || !rule.styleSheet) continue;
        const w = rule.layerName != null ? [...wrappers, { type: 'layer', name: rule.layerName }] : wrappers;
        walk(rule.styleSheet.cssRules, w, rule.href.split('/').pop().split('?')[0]);
      } else if (typeof CSSLayerBlockRule !== 'undefined' && rule instanceof CSSLayerBlockRule) {
        walk(rule.cssRules, [...wrappers, { type: 'layer', name: rule.name }], src);
      } else if (rule instanceof CSSMediaRule) {
        const text = rule.conditionText || rule.media.mediaText;
        if (/prefers-/.test(text)) walk(rule.cssRules, [...wrappers, { type: 'media', text, keep: true }], src);
        else if (matchMedia(text).matches) walk(rule.cssRules, [...wrappers, { type: 'media', text, keep: false }], src);
      } else if (rule instanceof CSSSupportsRule) {
        if (CSS.supports(rule.conditionText)) walk(rule.cssRules, [...wrappers, { type: 'supports', text: rule.conditionText, keep: false }], src);
      } else if (typeof CSSContainerRule !== 'undefined' && rule instanceof CSSContainerRule) {
        walk(rule.cssRules, [...wrappers, { type: 'container', text: rule.conditionText, keep: true }], src);
      } else if (rule instanceof CSSKeyframesRule) {
        keyframes[rule.name] = { wrappers, src, cssText: rule.cssText };
      } else if (rule instanceof CSSStyleRule) {
        order++;
        if (rule.cssRules && rule.cssRules.length) notes.push('nested rule: ' + rule.selectorText);
        const parts = splitSel(rule.selectorText);
        const hitParts = [], hitBlocks = new Set(), kinds = {}, hits = [];
        let state = false;
        const ancParts = [];
        for (const part of parts) {
          const isState = STATE_RE.test(part);
          const test = stripSel(part);
          let partHit = false;
          found.forEach((root, bi) => {
            if (!root) return;
            let list;
            try { list = [...root.querySelectorAll(test)]; if (root.matches(test)) list.push(root); } catch (e) { return; }
            if (list.length) {
              partHit = true; hitBlocks.add(bi);
              for (const el of list) { const k = elKind[bi][elIndex[bi].get(el)]; kinds[k] = (kinds[k] || 0) + 1; hits.push([bi, elIndex[bi].get(el)]); }
            }
          });
          if (partHit) { hitParts.push(part); if (isState) state = true; continue; }
          if (/::?(before|after)|:(hover|active|focus)/.test(part)) continue;
          let ancHit = false;
          try { ancHit = ancestorSets.some((anc) => anc.some((a) => a.matches(part))); } catch (e) { ancHit = false; }
          if (ancHit) ancParts.push(part);
        }
        const body = ruleBody(rule);
        if (hitParts.length) {
          const decls = splitDecls(body);
          const motion = decls.filter((d) => MOTION_RE.test(d.split(':')[0].trim()));
          const other = decls.filter((d) => !MOTION_RE.test(d.split(':')[0].trim()));
          // 按命中元素的多数类型归类；纯标签 / 通配符选择器（* / button / svg）归入「基础重置」
          const PRI = ['button', 'icon', 'container', 'text'];
          const kind = PRI.slice().sort((a, b) => (kinds[b] || 0) - (kinds[a] || 0) || PRI.indexOf(a) - PRI.indexOf(b))[0];
          const isBase = hitParts.every((p) => !/[.#\[]/.test(p.replace(/:(not|is|where|has)\([^)]*\)/g, '')));
          const cat = isBase ? 'base' : state ? 'state' : kind;
          rules.push({ order, src, wrappers, selector: hitParts.join(',\n'), state, kind, cat,
            blocks: [...hitBlocks], other, motion });
          for (const [bi, ei] of hits) {
            if (isBase) continue;
            if (other.length) elCats[bi][ei].add(cat);
            if (motion.length) elCats[bi][ei].add('motion');
          }
        }
        if (ancParts.length) {
          const decls = splitDecls(body).filter((d) => {
            const n = d.split(':')[0].trim();
            return n.startsWith('--') || INHERITED.has(n);
          });
          if (decls.length) ancestorRules.push({ order, src, wrappers, selector: ancParts.join(',\n'), decls });
        }
      }
    }
  };
  for (const sheet of document.styleSheets) {
    let list; try { list = sheet.cssRules; } catch (e) { continue; }
    const src = sheet.href ? sheet.href.split('/').pop().split('?')[0] : 'inline-style';
    if (sheet.href && SKIP_HREF.test(sheet.href)) continue;
    walk(list, [], src);
  }

  // ---------- 4. 每个板块：尺寸、背景、元素清单、带注释的 HTML ----------
  const KIND_ZH = { button: '按钮', icon: '图标', container: '容器', text: '文字' };
  const METRIC = ['color', 'backgroundColor', 'fontSize', 'fontWeight', 'lineHeight', 'paddingTop', 'paddingRight',
    'paddingBottom', 'paddingLeft', 'borderTopLeftRadius', 'borderTopColor', 'borderTopWidth', 'boxShadow', 'display', 'opacity'];
  const metrics = (el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return [Math.round(r.width), Math.round(r.height), ...METRIC.map((k) => cs[k])]; };

  const out = found.map((root, bi) => {
    if (!root) return { found: false };
    const r = root.getBoundingClientRect();
    // 板块背后的底色
    let bg = 'transparent', p = root.parentElement;
    while (p) { const c = getComputedStyle(p).backgroundColor; if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') { bg = c; break; } p = p.parentElement; }
    // 祖先链（浅拷贝开标签）
    const chain = [...ancestorSets[bi]].reverse().filter((a) => a !== document.documentElement && a !== document.body).map((a) => {
      const c = a.cloneNode(false); c.removeAttribute('hidden');
      // 祖先的行内样式只保留 CSS 变量（--xxx），其余（定位、高度等）会干扰预览
      const vars = [...a.style].filter((n) => n.startsWith('--')).map((n) => `${n}: ${a.style.getPropertyValue(n).trim()}`);
      if (vars.length) c.setAttribute('style', vars.join('; ')); else c.removeAttribute('style');
      const html = c.outerHTML; const close = `</${a.tagName.toLowerCase()}>`;
      return { open: html.endsWith(close) ? html.slice(0, -close.length) : html, close };
    });
    // 元素清单
    const els = blockEls[bi];
    const inventory = [];
    els.forEach((el, i) => {
      if (!isVisible(el) || el.closest('.katex')) return;
      const kind = elKind[bi][i];
      const depth = (() => { let d = 0, q = el; while (q && q !== root) { d++; q = q.parentElement; } return d; })();
      const cls = (el.getAttribute('class') || '').trim();
      const inSvg = el instanceof SVGElement && el.ownerSVGElement;
      const parentInter = el.parentElement && el.parentElement.closest(INTERACTIVE) && root.contains(el.parentElement.closest(INTERACTIVE));
      let keep = false;
      if (kind === 'button' && !parentInter && el.matches(INTERACTIVE)) keep = true;
      else if (kind === 'icon' && !inSvg && !parentInter) keep = true;
      else if (kind === 'container' && cls && depth <= 4) keep = true;
      else if (kind === 'text' && cls && !parentInter && label(el)) keep = true;
      if (!keep) return;
      const bb = el.getBoundingClientRect();
      inventory.push({ i, kind, zh: KIND_ZH[kind], depth, tag: el.tagName.toLowerCase(), cls: cls.split(/\s+/).slice(0, 3).join(' '),
        label: kind === 'container' ? '' : label(el), w: Math.round(bb.width), h: Math.round(bb.height), cats: [...elCats[bi][i]] });
    });
    const live = els.map(metrics);
    // 在 HTML 里插入中文注释
    const marks = [];
    for (const it of inventory) {
      const el = els[it.i];
      const txt = `【${it.zh}】${it.label ? ' ' + it.label.replace(/--/g, '—') : ''} · ${it.w}×${it.h}${it.cls ? ' · .' + it.cls.split(' ')[0] : ''}`;
      const c = document.createComment(' ' + txt + ' ');
      if (el === root) continue;
      el.parentNode.insertBefore(c, el); marks.push(c);
    }
    // 轻度缩进：只在安全的位置（父级是 flex/grid，或子元素是块级）换行
    const esc = (s) => { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; };
    const BLOCKISH = /^(block|flex|grid|list-item|table|flow-root)$/;
    const ser = (node, ind) => {
      if (node.nodeType === 3) return esc(node.data);
      if (node.nodeType === 8) return `<!--${node.data}-->`;
      if (node.nodeType !== 1) return '';
      const el = node; const tag = el.tagName.toLowerCase();
      const shallow = el.cloneNode(false).outerHTML;
      const close = `</${tag}>`;
      const open = shallow.endsWith(close) ? shallow.slice(0, -close.length) : shallow;
      if (!shallow.endsWith(close)) return open; // void element
      if (el instanceof SVGElement || el.matches('pre, textarea, .katex, .katex-display, code') ) return el.outerHTML;
      const kids = [...el.childNodes];
      const hasText = kids.some((k) => k.nodeType === 3 && k.data.trim());
      const pd = getComputedStyle(el).display;
      const parentSafe = /flex|grid/.test(pd);
      const allSafe = !hasText && kids.filter((k) => k.nodeType === 1).every((k) => parentSafe || BLOCKISH.test(getComputedStyle(k).display));
      if (!allSafe || !kids.some((k) => k.nodeType === 1)) return open + kids.map((k) => ser(k, ind)).join('') + close;
      const pad = '  '.repeat(ind + 1);
      const inner = kids.filter((k) => !(k.nodeType === 3 && !k.data.trim())).map((k) => '\n' + pad + ser(k, ind + 1)).join('');
      return open + inner + '\n' + '  '.repeat(ind) + close;
    };
    const html = ser(root, 0);
    marks.forEach((c) => c.remove());
    return { found: true, w: Math.round(r.width), h: Math.round(r.height), bg, chain, inventory, live, html };
  });

  const attrs = (el) => [...el.attributes].map((a) => [a.name, a.value]);
  return { blocks: out, rules, ancestorRules, keyframes, notes,
    htmlAttrs: attrs(document.documentElement), bodyAttrs: attrs(document.body), metricKeys: ['w', 'h', ...METRIC] };
}
