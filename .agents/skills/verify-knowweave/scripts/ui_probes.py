"""Perceptual UI/UX audit probes for KnowWeave human-simulating AI testers.

Encodes the 12 recurring visual, ergonomic, layout, motion, and text-hygiene defect
classes (`U1`-`U12`) into deterministic Playwright DOM/geometry/style/interaction probes.
Shared by `.agents/skills/verify-knowweave/scripts/kw_verify.py` (`drive` step
`ui_audit` and `ui-patrol` subcommand) and `scripts/preflight.py` (Layer 4).
"""
from __future__ import annotations

from typing import Any

# ==============================================================================
# Core static-state perceptual DOM/geometry/style probe (runs in browser page)
# ==============================================================================
_STATIC_UI_AUDIT_JS = r"""(opts) => {
  const view = String(opts.view || '');
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const isMob = vw <= 860;
  const enabled = new Set(Array.isArray(opts.checks) && opts.checks.length ? opts.checks : [
    'U1', 'U2', 'U3', 'U4', 'U5', 'U6', 'U7', 'U9', 'U10', 'U11', 'U12'
  ]);
  const findings = [];
  const add = (code, category, severity, selector, summary, evidence) => {
    findings.push({
      code,
      category,
      severity,
      view,
      viewport: `${vw}x${vh}`,
      selector,
      summary,
      evidence: evidence || {}
    });
  };

  const isVisible = (el) => {
    if (!el || !el.isConnected) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0.5 && r.height > 0.5;
  };

  const shortSel = (el) => {
    if (!el) return '';
    if (el.id) return '#' + el.id;
    const tag = el.tagName.toLowerCase();
    const cls = (typeof el.className === 'string' ? el.className : '')
      .trim().split(/\s+/).filter(Boolean).slice(0, 3).join('.');
    const txt = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 22);
    return `${tag}${cls ? '.' + cls : ''}${txt ? `("${txt}")` : ''}`;
  };

  const parseRGBA = (str) => {
    if (!str || str === 'transparent') return [0, 0, 0, 0];
    const m = str.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
    if (!m) return null;
    return [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), m[4] === undefined ? 1 : parseFloat(m[4])];
  };

  const blendRGBA = (fg, bg) => {
    const a = fg[3];
    return [
      fg[0] * a + bg[0] * (1 - a),
      fg[1] * a + bg[1] * (1 - a),
      fg[2] * a + bg[2] * (1 - a),
      1
    ];
  };

  const effectiveBg = (el) => {
    const chain = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const c = parseRGBA(getComputedStyle(cur).backgroundColor);
      if (c && c[3] > 0.01) chain.push(c);
      cur = cur.parentElement;
    }
    let out = [250, 249, 246, 1];
    const htmlBg = parseRGBA(getComputedStyle(document.documentElement).backgroundColor);
    if (htmlBg && htmlBg[3] > 0.5) out = [htmlBg[0], htmlBg[1], htmlBg[2], 1];
    for (let i = chain.length - 1; i >= 0; i--) {
      out = blendRGBA(chain[i], out);
    }
    return out;
  };

  const relLum = (rgb) => {
    const f = (v) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
  };

  const contrastRatio = (c1, c2) => {
    const l1 = relLum(c1);
    const l2 = relLum(c2);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };

  // Active root container to avoid auditing hidden inactive views
  const activeModal = document.querySelector('#modalRoot:not(.hidden)');
  const activeStudioOverlay = document.querySelector('#view-studio.active.is-modal-overlay');
  const activeView = activeStudioOverlay || document.querySelector('#mainStage .view.active') || document.body;
  const auditRoot = activeModal || activeView;

  // ------------------------------------------------------------------
  // U1: Overflow, Edge Clipping & Bad Badge Geometry
  // ------------------------------------------------------------------
  if (enabled.has('U1')) {
    const doc = document.documentElement;
    const overflowX = Math.max(0, doc.scrollWidth - doc.clientWidth, document.body.scrollWidth - doc.clientWidth);
    if (overflowX > 1) {
      add('U1_OVERFLOW_X', 'U1', 'error', 'documentElement',
        `页面存在 ${Math.round(overflowX)}px 水平溢出`,
        { overflowX: Math.round(overflowX), scrollWidth: doc.scrollWidth, clientWidth: doc.clientWidth });
    }

    // Desktop Settings subtabs must fit cleanly on 1 line with zero right-edge clipping/fading
    if (!isMob) {
      const subHost = document.getElementById('studioSubTabsHost');
      if (subHost && isVisible(subHost)) {
        const subBtns = Array.from(subHost.querySelectorAll('button')).filter(isVisible);
        const hostR = subHost.getBoundingClientRect();
        for (const b of subBtns) {
          const br = b.getBoundingClientRect();
          if (b.scrollWidth > b.clientWidth + 2 || br.right > hostR.right + 2) {
            add('U1_SUBTAB_CLIPPED', 'U1', 'error', shortSel(b),
              `设置二级页签「${(b.innerText || '').trim()}」被右侧裁切或文字溢出`,
              { btnRight: Math.round(br.right), hostRight: Math.round(hostR.right), scrollW: b.scrollWidth, clientW: b.clientWidth });
          }
        }
      }
    }

    // Counter badge clipped sharp rectangle check (e.g., Practice 草稿箱 4 regression)
    for (const cnt of Array.from(auditRoot.querySelectorAll('.kw-utab-cnt.is-accent')).filter(isVisible)) {
      const cs = getComputedStyle(cnt);
      const r = cnt.getBoundingClientRect();
      const bg = parseRGBA(cs.backgroundColor);
      const radius = parseFloat(cs.borderTopLeftRadius) || 0;
      const fs = parseFloat(cs.fontSize) || 12;
      if (bg && bg[3] > 0.05 && radius < 4) {
        add('U1_COUNTER_RECT_CLIP', 'U1', 'error', shortSel(cnt),
          `计数徽标「${(cnt.innerText || '').trim()}」渲染成了带尖角的实色方框`,
          { bg: cs.backgroundColor, borderRadius: cs.borderRadius, h: Math.round(r.height), fs });
      }
      if (cnt.scrollWidth > cnt.clientWidth + 2 || r.height < fs * 1.05) {
        add('U1_COUNTER_CLIPPED', 'U1', 'error', shortSel(cnt),
          `计数徽标「${(cnt.innerText || '').trim()}」内容被截断`,
          { scrollW: cnt.scrollWidth, clientW: cnt.clientWidth, h: Math.round(r.height) });
      }
    }

    // Oversized note tags
    for (const tag of Array.from(auditRoot.querySelectorAll('.kw-note-tag-chip')).filter(isVisible)) {
      const r = tag.getBoundingClientRect();
      if (r.height > 30) {
        add('U1_NOTE_TAG_OVERSIZED', 'U1', 'warn', shortSel(tag),
          `笔记标签高度过高（${Math.round(r.height)}px > 30px），显得空洞`,
          { height: Math.round(r.height), width: Math.round(r.width) });
      }
    }
  }

  // ------------------------------------------------------------------
  // U2: Tooltip Hygiene & Dual-Tooltip Conflict
  // ------------------------------------------------------------------
  if (enabled.has('U2')) {
    const dualNodes = Array.from(document.querySelectorAll('[data-tip][title]')).filter(isVisible);
    const dualHits = [];
    for (const el of dualNodes) {
      const dt = (el.getAttribute('data-tip') || '').trim();
      const tt = (el.getAttribute('title') || '').trim();
      if (dt && tt) dualHits.push(shortSel(el));
    }
    if (dualHits.length > 0) {
      add('U2_DUAL_TIP_ATTR', 'U2', 'error', dualHits[0],
        `发现 ${dualHits.length} 个可见控件同时带有 data-tip 与原生 title，悬停时会弹出双提示重叠`,
        { count: dualHits.length, samples: dualHits.slice(0, 6) });
    }

    // Hero astrolabe should not show an intrusive native title box
    for (const orb of Array.from(document.querySelectorAll('.dh-astrolabe, #dailyHeroAstrolabe, .daily-hero-orb, .hero-astrolabe')).filter(isVisible)) {
      const t = (orb.getAttribute('title') || '').trim();
      if (t) {
        add('U2_ASTROLABE_TITLE', 'U2', 'error', shortSel(orb),
          `今日星盘仍挂载了原生 title 悬停提示「${t}」`,
          { title: t });
      }
    }
  }

  // ------------------------------------------------------------------
  // U3: Unstyled Native <select> and <input type="color">
  // ------------------------------------------------------------------
  if (enabled.has('U3')) {
    for (const sel of Array.from(auditRoot.querySelectorAll('select')).filter(isVisible)) {
      const enhanced = sel.dataset.kwEnhanced === '1' || Boolean(sel.closest('.kw-select-wrap'));
      if (!enhanced) {
        add('U3_RAW_SELECT', 'U3', 'error', shortSel(sel),
          `发现未美化的浏览器原生 <select> 下拉框（缺少 enhanceSelects 包装）`,
          { id: sel.id || '', name: sel.name || '' });
      }
    }
    for (const cinp of Array.from(auditRoot.querySelectorAll('input[type="color"]')).filter(isVisible)) {
      add('U3_RAW_COLOR_INPUT', 'U3', 'error', shortSel(cinp),
        `发现原生 <input type="color"> 取色器（应统一使用自定义 HSV 取色器）`,
        { id: cinp.id || '' });
    }
  }

  // ------------------------------------------------------------------
  // U4: Icon-Text Overlap & Crowding on Chevrons / Fold Summaries
  // ------------------------------------------------------------------
  if (enabled.has('U4')) {
    const candidates = Array.from(auditRoot.querySelectorAll(
      '.kw-set-fold > summary, .composer-model-subtle, .kw-select-btn, [data-fold-card], .dh-fold-btn'
    )).filter(isVisible);
    for (const el of candidates) {
      const svgs = Array.from(el.querySelectorAll('svg')).filter(isVisible);
      if (!svgs.length) continue;
      // Gather direct text node bounding boxes
      const textRects = [];
      const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let n;
      while ((n = tw.nextNode())) {
        if (!(n.nodeValue || '').trim()) continue;
        if (n.parentElement && n.parentElement.closest('svg')) continue;
        const range = document.createRange();
        range.selectNodeContents(n);
        const rr = range.getBoundingClientRect();
        if (rr.width > 1 && rr.height > 1) textRects.push(rr);
      }
      for (const svg of svgs) {
        const sr = svg.getBoundingClientRect();
        for (const tr of textRects) {
          const ox = Math.min(sr.right, tr.right) - Math.max(sr.left, tr.left);
          const oy = Math.min(sr.bottom, tr.bottom) - Math.max(sr.top, tr.top);
          if (ox > 1.5 && oy > 2) {
            add('U4_ICON_TEXT_OVERLAP', 'U4', 'error', shortSel(el),
              `折叠/下拉控件的箭头图标与文字发生重叠遮挡`,
              { overlapX: Math.round(ox), overlapY: Math.round(oy) });
            break;
          }
          const sameRow = Math.abs((sr.top + sr.bottom) / 2 - (tr.top + tr.bottom) / 2) < Math.max(sr.height, tr.height);
          if (sameRow) {
            const gap = sr.left >= tr.right ? (sr.left - tr.right) : (tr.left - sr.right);
            if (gap >= 0 && gap < 2.5) {
              add('U4_ICON_TEXT_CROWDED', 'U4', 'warn', shortSel(el),
                `图标与文字间距过窄（${gap.toFixed(1)}px < 3px）`,
                { gap: Number(gap.toFixed(1)) });
              break;
            }
          }
        }
      }
    }
  }

  // ------------------------------------------------------------------
  // U5: Menu & Panel Duplication (static checks)
  // ------------------------------------------------------------------
  if (enabled.has('U5')) {
    // Desktop '+' popover must not duplicate '切换模型' when composer model button is already visible
    const pop = document.querySelector('.popover');
    const modelBtn = document.querySelector('.composer-model-subtle');
    if (!isMob && pop && isVisible(pop) && modelBtn && isVisible(modelBtn)) {
      const popText = pop.innerText || '';
      if (popText.includes('添加内容') && (popText.includes('切换模型') || popText.includes('Switch model'))) {
        add('U5_PLUS_MENU_DUP_MODEL', 'U5', 'error', '.popover',
          `电脑端输入框已有独立模型选择钮，+ 号菜单内不应重复出现「切换模型」`,
          {});
      }
    }

    // Custom Style page must not duplicate the full Habits subject editor inline
    const customPanel = document.querySelector('#view-studio.active [data-custom-style-root], #view-studio.active #btnCustomJumpHabits');
    if (customPanel && isVisible(customPanel)) {
      const dupEditor = document.querySelector('#view-studio.active #lpNewSubj');
      if (dupEditor && isVisible(dupEditor)) {
        add('U5_CUSTOM_DUP_HABITS', 'U5', 'error', '#lpNewSubj',
          `自定义知络页面内重复嵌入了完整「分学科讲解习惯」编辑器（应收敛为跳转入口）`,
          {});
      }
    }
  }

  // ------------------------------------------------------------------
  // U6: Stale Noise Text, Bare Context Ring, Practice Topic Leak & Text Walls
  // ------------------------------------------------------------------
  if (enabled.has('U6')) {
    const graphView = document.querySelector('#view-graph.active');
    if (graphView) {
      const cntLbl = document.getElementById('graphNodeCountLbl');
      const gTxt = (graphView.innerText || '');
      if (gTxt.includes('已藏') || (cntLbl && isVisible(cntLbl) && (cntLbl.innerText || '').trim().length > 0)) {
        add('U6_GRAPH_STALE_HIDDEN_TEXT', 'U6', 'error', '#graphNodeCountLbl',
          `知识网页面残留了已约定移除的「已藏 / 节点统计」杂字`,
          { cntText: cntLbl ? (cntLbl.innerText || '').trim() : '' });
      }
    }

    const chatLayer = document.querySelector('#view-chat.active #homeChatLayer.active');
    if (chatLayer) {
      const ring = document.getElementById('ctx-ring-0');
      if (ring && isVisible(ring)) {
        const rTxt = (ring.innerText || '').trim();
        const rRect = ring.getBoundingClientRect();
        const rCs = getComputedStyle(ring);
        if (rTxt.length > 0) {
          add('U6_CTX_RING_TEXT_CLUTTER', 'U6', 'error', '#ctx-ring-0',
            `上下文指示环残留了文字/百分比「${rTxt}」（应为极简裸圆环，点击再看详情）`,
            { text: rTxt, w: Math.round(rRect.width), h: Math.round(rRect.height) });
        }
        if (Math.abs(rRect.width - rRect.height) > 6 || parseFloat(rCs.borderTopWidth) > 0.5) {
          add('U6_CTX_RING_BOXED', 'U6', 'error', '#ctx-ring-0',
            `上下文指示环带有外框或非正圆比例（${Math.round(rRect.width)}x${Math.round(rRect.height)}）`,
            { w: Math.round(rRect.width), h: Math.round(rRect.height), border: rCs.borderTopWidth });
        }
      }
    }

    const learnView = document.querySelector('#view-learn.active');
    if (learnView) {
      const topicInp = document.getElementById('practiceTopicInp');
      if (topicInp && isVisible(topicInp)) {
        const val = (topicInp.value || '').trim();
        if (/^(重做|复习)\s*\d+\s*(道|张)/.test(val)) {
          add('U6_PRACTICE_TASK_LEAK', 'U6', 'error', '#practiceTopicInp',
            `练习主题输入框被误填入了日常任务短语「${val}」`,
            { value: val });
        }
      }
    }

    // Check unmapped ERR_* codes or mock_embed leakage in active chrome
    const chromeText = (auditRoot.innerText || '');
    const rawErr = chromeText.match(/\bERR_[A-Z0-9_]{3,}\b/);
    if (rawErr && !auditRoot.querySelector('pre, code')) {
      add('U6_RAW_ERR_CODE', 'U6', 'error', shortSel(auditRoot),
        `界面直接暴露了未翻译的内部错误码 ${rawErr[0]}`,
        { code: rawErr[0] });
    }
    if (document.querySelector('#view-studio.active') && chromeText.includes('mock_embed')) {
      add('U6_MOCK_EMBED_LEAK', 'U6', 'error', '#view-studio',
        `设置界面残留了内部代号 mock_embed`,
        {});
    }

    // Dense text-wall warning in Settings/Daily helper blocks
    if (document.querySelector('#view-studio.active, #homeDailyLayer.active')) {
      const helpers = Array.from(auditRoot.querySelectorAll('.kw-set-desc, .muted, .hint, .st-desc, .kw-card-sub')).filter(isVisible);
      let wallCount = 0;
      for (const h of helpers) {
        if (h.closest('pre, code, table, .prose')) continue;
        const txt = (h.innerText || '').trim().replace(/\s+/g, ' ');
        const r = h.getBoundingClientRect();
        if (txt.length > 95 && r.height > 66) {
          wallCount++;
          if (wallCount <= 3) {
            add('U6_TEXT_WALL', 'U6', 'warn', shortSel(h),
              `辅助说明段落过长（${txt.length} 字、高 ${Math.round(r.height)}px），易造成阅读压迫感`,
              { chars: txt.length, height: Math.round(r.height), sample: txt.slice(0, 48) });
          }
        }
      }
    }

    // Mobile settings index noisy group headings check
    const mobIdx = document.querySelector('#view-studio.active .st-mob-index-page');
    if (mobIdx && isVisible(mobIdx)) {
      const noisy = Array.from(mobIdx.querySelectorAll('.st-mob-group-hd, .kw-mob-group-title')).filter(isVisible);
      for (const hd of noisy) {
        if ((hd.innerText || '').trim()) {
          add('U6_MOB_SETTINGS_NOISY_GROUP_HD', 'U6', 'warn', shortSel(hd),
            `手机端设置首页出现多余分组小标题「${(hd.innerText || '').trim()}」`,
            { text: (hd.innerText || '').trim() });
        }
      }
    }
  }

  // ------------------------------------------------------------------
  // U7: Active backdrop-filter ban (static)
  // ------------------------------------------------------------------
  if (enabled.has('U7')) {
    const sampleEls = Array.from(auditRoot.querySelectorAll('div, section, header, aside, button, .popover')).slice(0, 220);
    for (const el of sampleEls) {
      if (!isVisible(el)) continue;
      const bf = getComputedStyle(el).backdropFilter || '';
      if (bf && bf !== 'none') {
        add('U7_BACKDROP_FILTER_ACTIVE', 'U7', 'error', shortSel(el),
          `检测到生效的 backdrop-filter (${bf})，易引发 WebView/移动端切页掉帧`,
          { backdropFilter: bf });
        break;
      }
    }
  }

  // ------------------------------------------------------------------
  // U9: Mobile Ergonomics (390x844 / 360x780)
  // ------------------------------------------------------------------
  if (enabled.has('U9') && isMob) {
    // 1. Mobile settings switch rows must keep toggle aligned inline on the right (not wrapped below text!)
    const setRows = Array.from(auditRoot.querySelectorAll('.kw-set-row')).filter(isVisible);
    for (const row of setRows) {
      const sw = row.querySelector('label.switch, .switch');
      if (!sw || !isVisible(sw)) continue;
      const rowR = row.getBoundingClientRect();
      const swR = sw.getBoundingClientRect();
      const titleEl = row.querySelector('.kw-set-title, .kw-set-copy, strong, span, div');
      const titleR = titleEl && titleEl !== sw && isVisible(titleEl) ? titleEl.getBoundingClientRect() : null;
      if (titleR && swR.top >= titleR.bottom - 2 && swR.left < rowR.left + rowR.width * 0.45) {
        add('U9_MOBILE_SWITCH_WRAP', 'U9', 'error', shortSel(row),
          `手机端设置项开关被长文案挤落到下一行左侧，应保持标题与开关左右横排对齐`,
          {
            rowLeft: Math.round(rowR.left), rowW: Math.round(rowR.width),
            titleBottom: Math.round(titleR.bottom),
            switchTop: Math.round(swR.top), switchLeft: Math.round(swR.left)
          });
      }
    }

    // 2. Mobile segmented bars must not wrap orphan pills onto a second row
    const segBars = Array.from(auditRoot.querySelectorAll('.seg, .kw-seg, #storeCatSeg, #syncModeSeg')).filter(isVisible);
    for (const bar of segBars) {
      const bcs = getComputedStyle(bar);
      if (bcs.display === 'grid' || bar.dataset.allowWrap === '1') continue;
      const btns = Array.from(bar.querySelectorAll(':scope > button')).filter(isVisible);
      if (btns.length < 3) continue;
      const tops = btns.map(b => Math.round(b.getBoundingClientRect().top));
      const spread = Math.max(...tops) - Math.min(...tops);
      if (spread > 14) {
        add('U9_MOBILE_SEG_WRAP', 'U9', 'error', shortSel(bar),
          `手机端分段切换条发生孤立折行（高度跨度 ${spread}px），应改为单行横向平滑滚动`,
          { buttonCount: btns.length, minTop: Math.min(...tops), maxTop: Math.max(...tops), labels: btns.map(b => (b.innerText || '').trim()) });
      }
    }

    // 3. Mobile Daily goal ring must be frameless
    const goalBox = document.querySelector('#homeDailyLayer.active .daily-goal-box');
    if (goalBox && isVisible(goalBox)) {
      const gcs = getComputedStyle(goalBox);
      const gbg = parseRGBA(gcs.backgroundColor);
      if (parseFloat(gcs.borderTopWidth) > 0.5 || (gbg && gbg[3] > 0.05)) {
        add('U9_MOBILE_GOAL_BOXED', 'U9', 'error', '.daily-goal-box',
          `手机端「距目标」区域仍带有外框或填充底色（应为无框清爽态）`,
          { border: gcs.borderTopWidth, bg: gcs.backgroundColor });
      }
    }

    // 4. Mobile primary topbar / composer touch targets >= 34px
    const touchBtns = Array.from(auditRoot.querySelectorAll('.kw-mob-menu-btn, .kw-mob-circle-btn, [data-send-btn], [data-composer-plus]')).filter(isVisible);
    for (const tb of touchBtns) {
      const r = tb.getBoundingClientRect();
      if (r.width < 34 || r.height < 34) {
        add('U9_MOBILE_TOUCH_SMALL', 'U9', 'warn', shortSel(tb),
          `手机端高频操作按钮触控热区偏小（${Math.round(r.width)}x${Math.round(r.height)}px < 36px）`,
          { w: Math.round(r.width), h: Math.round(r.height) });
      }
    }
  }

  // ------------------------------------------------------------------
  // U10: Collapsed Sidebar Symmetry (Desktop)
  // ------------------------------------------------------------------
  if (enabled.has('U10') && !isMob) {
    const sb = document.querySelector('#sidebar.collapsed');
    if (sb && isVisible(sb)) {
      const navBtns = Array.from(sb.querySelectorAll('#mainNav .nav-btn, #kwDemoModeSidebarBadge')).filter(isVisible);
      if (navBtns.length >= 2) {
        const rects = navBtns.map(b => ({ sel: shortSel(b), r: b.getBoundingClientRect() }));
        const widths = rects.map(x => x.r.width);
        const centers = rects.map(x => x.r.left + x.r.width / 2);
        const wSpread = Math.max(...widths) - Math.min(...widths);
        const cSpread = Math.max(...centers) - Math.min(...centers);
        if (wSpread > 6 || cSpread > 4) {
          add('U10_COLLAPSED_RAIL_ASYM', 'U10', 'error', '#sidebar.collapsed',
            `折叠侧栏图标尺寸或中轴不对称（宽差 ${wSpread.toFixed(1)}px，中轴偏 ${cSpread.toFixed(1)}px）`,
            { wSpread: Number(wSpread.toFixed(1)), cSpread: Number(cSpread.toFixed(1)) });
        }
      }
    }
  }

  // ------------------------------------------------------------------
  // U11: Live Preview Canvas & Visual Stage Health
  // ------------------------------------------------------------------
  if (enabled.has('U11')) {
    const bgStage = document.querySelector('#view-studio.active #apBgLiveCard, #view-studio.active #mobBgLiveCanvas');
    if (bgStage) {
      const r = bgStage.getBoundingClientRect();
      if (r.width < 120 || r.height < 60) {
        add('U11_BG_PREVIEW_EMPTY', 'U11', 'error', shortSel(bgStage),
          `背景动效实时预览画布尺寸异常（${Math.round(r.width)}x${Math.round(r.height)}px）`,
          { w: Math.round(r.width), h: Math.round(r.height) });
      }
    }
    const graphCanvas = document.querySelector('#view-graph.active #graphCanvas');
    if (graphCanvas && isVisible(graphCanvas)) {
      const r = graphCanvas.getBoundingClientRect();
      if (r.width < 200 || r.height < 180) {
        add('U11_GRAPH_CANVAS_TINY', 'U11', 'error', '#graphCanvas',
          `知识网画布尺寸异常（${Math.round(r.width)}x${Math.round(r.height)}px）`,
          { w: Math.round(r.width), h: Math.round(r.height) });
      }
    }
  }

  // ------------------------------------------------------------------
  // U12: Contrast Ratio & Tiny Control Text Sampling
  // ------------------------------------------------------------------
  if (enabled.has('U12')) {
    const textEls = Array.from(auditRoot.querySelectorAll(
      'h1, h2, h3, .studio-tab, .kw-subtab-btn, .kw-set-title, .nav-btn, .btn.primary, #learnTabSeg button'
    )).filter(isVisible).slice(0, 80);
    let lowContrastReported = 0;
    for (const el of textEls) {
      const txt = (el.innerText || '').trim();
      if (!txt) continue;
      const cs = getComputedStyle(el);
      if (parseFloat(cs.opacity) < 0.7 || el.disabled) continue;
      const fg = parseRGBA(cs.color);
      if (!fg || fg[3] < 0.5) continue;
      const bg = effectiveBg(el);
      const ratio = contrastRatio(fg, bg);
      const fs = parseFloat(cs.fontSize) || 14;
      const bold = parseInt(cs.fontWeight, 10) >= 600;
      const isLarge = fs >= 18 || (fs >= 14 && bold);
      const minErr = 2.8;
      const minWarn = isLarge ? 3.0 : 4.2;
      if (ratio < minErr) {
        lowContrastReported++;
        if (lowContrastReported <= 4) {
          add('U12_CONTRAST_UNREADABLE', 'U12', 'error', shortSel(el),
            `文字对比度严重不足（${ratio.toFixed(2)}:1 < ${minErr}:1），肉眼难以辨认`,
            { ratio: Number(ratio.toFixed(2)), color: cs.color, text: txt.slice(0, 24) });
        }
      } else if (ratio < minWarn && lowContrastReported < 3) {
        lowContrastReported++;
        add('U12_CONTRAST_LOW', 'U12', 'warn', shortSel(el),
          `文字对比度偏低（${ratio.toFixed(2)}:1 < ${minWarn}:1）`,
          { ratio: Number(ratio.toFixed(2)), color: cs.color, text: txt.slice(0, 24) });
      }
    }
  }

  const errorCount = findings.filter(f => f.severity === 'error').length;
  const warnCount = findings.filter(f => f.severity === 'warn').length;
  return {
    ok: errorCount === 0,
    view,
    viewport: `${vw}x${vh}`,
    error_count: errorCount,
    warn_count: warnCount,
    findings
  };
}"""


def run_ui_audit(
    page: Any,
    *,
    view: str = "",
    checks: list[str] | None = None,
) -> dict[str, Any]:
    """Run static-state perceptual UI audit (`U1`-`U12`) on the current page."""
    return page.evaluate(_STATIC_UI_AUDIT_JS, {"view": view, "checks": checks or []})


def probe_tab_click_stability(
    page: Any,
    bar_selector: str,
    *,
    view: str = "",
    max_shift_px: float = 1.5,
) -> list[dict[str, Any]]:
    """U7 interactive probe: click an inactive tab in a tab bar and fail if sibling tabs jump."""
    findings: list[dict[str, Any]] = []
    vw = page.viewport_size["width"] if page.viewport_size else 0
    vh = page.viewport_size["height"] if page.viewport_size else 0

    before = page.evaluate(
        """(sel) => {
          const bar = document.querySelector(sel);
          if (!bar) return null;
          const btns = Array.from(bar.querySelectorAll('button')).filter(b => {
            const r = b.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && getComputedStyle(b).display !== 'none';
          });
          if (btns.length < 2) return null;
          const inactiveIdx = btns.findIndex(b => !b.classList.contains('active') && !b.classList.contains('on'));
          if (inactiveIdx < 0) return null;
          return {
            inactiveIdx,
            rects: btns.map(b => {
              const r = b.getBoundingClientRect();
              return { label: (b.innerText || '').trim(), x: r.left, y: r.top, w: r.width, h: r.height };
            })
          };
        }""",
        bar_selector,
    )
    if not before:
        return findings

    idx = int(before["inactiveIdx"])
    btn = page.locator(f"{bar_selector} button").nth(idx)
    if not btn.is_visible():
        return findings
    btn.click()
    page.wait_for_timeout(240)

    after = page.evaluate(
        """(sel) => {
          const bar = document.querySelector(sel);
          if (!bar) return null;
          return Array.from(bar.querySelectorAll('button')).filter(b => {
            const r = b.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && getComputedStyle(b).display !== 'none';
          }).map(b => {
            const r = b.getBoundingClientRect();
            return { label: (b.innerText || '').trim(), x: r.left, y: r.top, w: r.width, h: r.height };
          });
        }""",
        bar_selector,
    )
    if not after or len(after) != len(before["rects"]):
        return findings

    max_dx = 0.0
    max_dy = 0.0
    worst = ""
    for b0, b1 in zip(before["rects"], after):
        dx = abs(b1["x"] - b0["x"])
        dy = abs(b1["y"] - b0["y"])
        if max(dx, dy) > max(max_dx, max_dy):
            max_dx = dx
            max_dy = dy
            worst = b0["label"]

    if max_dx > max_shift_px or max_dy > max_shift_px:
        findings.append(
            {
                "code": "U7_TAB_CLICK_JUMP",
                "category": "U7",
                "severity": "error",
                "view": view,
                "viewport": f"{vw}x{vh}",
                "selector": bar_selector,
                "summary": f"点击页签后同排按钮发生位移跳动（最大偏移 Δx={max_dx:.1f}px, Δy={max_dy:.1f}px，受影响项「{worst}」）",
                "evidence": {"max_dx": round(max_dx, 2), "max_dy": round(max_dy, 2), "tab": worst},
            }
        )
    return findings


def probe_multiline_composer(page: Any, *, view: str = "chat") -> list[dict[str, Any]]:
    """U8 interactive probe: type multi-line CJK text into #input-0 and verify zero phantom blank row."""
    findings: list[dict[str, Any]] = []
    inp = page.locator("#input-0")
    if not inp.count() or not inp.is_visible():
        return findings

    vw = page.viewport_size["width"] if page.viewport_size else 0
    vh = page.viewport_size["height"] if page.viewport_size else 0
    prev_val = inp.input_value()
    sample = "这是一段用于自动检验多行输入框在展开到全宽后是否会在底部残留多余空白行的标准测试文本"
    inp.fill(sample)
    inp.dispatch_event("input")
    page.wait_for_timeout(200)

    metrics = page.evaluate(
        """() => {
          const el = document.getElementById('input-0');
          if (!el) return null;
          const r = el.getBoundingClientRect();
          const cs = getComputedStyle(el);
          const lh = parseFloat(cs.lineHeight) || (parseFloat(cs.fontSize) * 1.45) || 22;
          const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
          return {
            height: r.height,
            scrollHeight: el.scrollHeight,
            lineHeight: lh,
            padY,
            multiline: Boolean(document.getElementById('cbox-0')?.classList.contains('is-multiline'))
          };
        }"""
    )
    # Restore clean state
    inp.fill(prev_val)
    inp.dispatch_event("input")
    page.wait_for_timeout(120)

    if metrics:
        excess = float(metrics["height"]) - float(metrics["scrollHeight"])
        if excess > 14.0:
            findings.append(
                {
                    "code": "U8_COMPOSER_BLANK_LINE",
                    "category": "U8",
                    "severity": "error",
                    "view": view,
                    "viewport": f"{vw}x{vh}",
                    "selector": "#input-0",
                    "summary": f"多行输入框展开后底部出现多余空白行（渲染高 {metrics['height']:.1f}px vs 内容高 {metrics['scrollHeight']}px）",
                    "evidence": metrics,
                }
            )
    return findings


def probe_collapsed_sidebar_tooltip(page: Any, *, view: str = "daily") -> list[dict[str, Any]]:
    """U2 + U10 interactive probe: collapse desktop rail, verify icon symmetry & single warm tooltip."""
    findings: list[dict[str, Any]] = []
    vw = page.viewport_size["width"] if page.viewport_size else 0
    vh = page.viewport_size["height"] if page.viewport_size else 0
    if vw <= 860:
        return findings

    btn_col = page.locator("#btnCollapseSb")
    if not btn_col.count() or not btn_col.is_visible():
        return findings

    already_collapsed = page.evaluate("() => Boolean(document.getElementById('sidebar')?.classList.contains('collapsed'))")
    if not already_collapsed:
        btn_col.click()
        page.wait_for_timeout(320)

    # Check symmetry while collapsed
    sym = run_ui_audit(page, view=f"{view}:collapsed", checks=["U10"])
    findings.extend(sym.get("findings", []))

    # Hover a collapsed nav item and verify single tooltip
    notes_btn = page.locator("#mainNav .nav-btn[data-view='notes']")
    if notes_btn.count() and notes_btn.is_visible():
        notes_btn.hover()
        page.wait_for_timeout(280)
        tip = page.evaluate(
            """() => {
              const btn = document.querySelector('#mainNav .nav-btn[data-view="notes"]');
              const warm = document.getElementById('kwWarmTooltip');
              const warmShow = Boolean(warm && warm.classList.contains('is-show'));
              const afterCs = btn ? getComputedStyle(btn, '::after') : null;
              const afterVisible = Boolean(
                afterCs && afterCs.display !== 'none' && afterCs.content && afterCs.content !== 'none' && afterCs.content !== '""'
              );
              const nativeTitle = btn ? (btn.getAttribute('title') || '').trim() : '';
              return { warmShow, afterVisible, nativeTitle };
            }"""
        )
        if tip["afterVisible"] and tip["warmShow"]:
            findings.append(
                {
                    "code": "U2_COLLAPSED_DUAL_TOOLTIP",
                    "category": "U2",
                    "severity": "error",
                    "view": f"{view}:collapsed",
                    "viewport": f"{vw}x{vh}",
                    "selector": "#sidebar.collapsed #mainNav .nav-btn",
                    "summary": "折叠侧栏悬停时同时显示 CSS ::after 与 #kwWarmTooltip 双层提示气泡",
                    "evidence": tip,
                }
            )
        if tip["nativeTitle"]:
            findings.append(
                {
                    "code": "U2_COLLAPSED_NATIVE_TITLE",
                    "category": "U2",
                    "severity": "error",
                    "view": f"{view}:collapsed",
                    "viewport": f"{vw}x{vh}",
                    "selector": "#sidebar.collapsed #mainNav .nav-btn",
                    "summary": f"折叠侧栏导航钮残留原生 title 属性「{tip['nativeTitle']}」，会导致浏览器原生黑框与自定义气泡重叠",
                    "evidence": tip,
                }
            )

    if not already_collapsed:
        btn_col.click()
        page.wait_for_timeout(260)
    return findings


def probe_chevron_flip(page: Any, trigger_selector: str, *, view: str = "") -> list[dict[str, Any]]:
    """U4 interactive probe: click a chevron trigger and verify its chevron actually rotates/flips."""
    findings: list[dict[str, Any]] = []
    vw = page.viewport_size["width"] if page.viewport_size else 0
    vh = page.viewport_size["height"] if page.viewport_size else 0

    trig = page.locator(trigger_selector).first
    if not trig.count() or not trig.is_visible():
        return findings

    def _read_chev() -> dict[str, Any] | None:
        return page.evaluate(
            """(sel) => {
              const t = document.querySelector(sel);
              if (!t) return null;
              const c = t.querySelector('.chev, svg');
              if (!c) return null;
              const path = c.querySelector('path');
              return {
                transform: getComputedStyle(c).transform,
                pathD: path ? path.getAttribute('d') : '',
                ariaExpanded: t.getAttribute('aria-expanded') || '',
                openAttr: t.parentElement?.tagName === 'DETAILS' ? String(t.parentElement.open) : ''
              };
            }""",
            trigger_selector,
        )

    before = _read_chev()
    if not before:
        return findings
    trig.click()
    page.wait_for_timeout(240)
    after = _read_chev()
    # Close back cleanly
    page.keyboard.press("Escape")
    page.wait_for_timeout(160)

    if after and before["transform"] == after["transform"] and before["pathD"] == after["pathD"]:
        findings.append(
            {
                "code": "U4_CHEVRON_STATIC",
                "category": "U4",
                "severity": "error",
                "view": view,
                "viewport": f"{vw}x{vh}",
                "selector": trigger_selector,
                "summary": f"点击展开「{trigger_selector}」后箭头图标未发生旋转或方向翻转",
                "evidence": {"before": before, "after": after},
            }
        )
    return findings
