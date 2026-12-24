/* 上下文用量与思考程度一体化浮窗（结合参考图分段比例设计 + HanaAyane/dsh-reasoning-effort 思考程度滑块）
 * 功能特性：
 * 1. 真实窗口占比分段进度条（系统提示词 / 工具及子智能体 / 对话消息 / 知识库与记忆 / 技能与逻辑链）+ 前缀缓存命中统计；
 * 2. 底部翡翠绿圆角胶囊滑块：磁吸丝滑拖拽或点击刻度调节当前会话上下文窗口长度；
 * 3. DSH 风格模型家族自适应思考程度滑块：零跳变跟手抓取、磁吸档位阻尼、流光尾焰、按模型自动记忆档位，以及像素对齐的 7 大模型家族 16 帧双向奔跑角色 / 纯白圆点一键切换。
 */
import { api, isMobileUnconfigured } from './api.js?v=84';
import { getUiLang, t } from './i18n.js?v=84';
import { esc, toast } from './ui.js?v=84';

const EFFORT_MEM_PREFIX = 'kw_effort_mem_v1:';
const CTX_MEM_PREFIX = 'kw_ctx_mem_v1:';
const RUNNER_MODE_KEY = 'kw_dsh_runner_mode_v1'; // 'auto' | 'plain'

export function detectModelFamily(modelObj = {}) {
  const probe = `${modelObj.model || ''} ${modelObj.name || ''} ${modelObj.base_url || ''} ${modelObj.provider || ''}`.toLowerCase();
  if (/qwen|qwq|通义|千问|dashscope|qianwen/.test(probe)) return 'qwen';
  if (/deepseek|深度求索/.test(probe)) return 'deepseek';
  if (/glm|chatglm|智谱|bigmodel/.test(probe)) return 'glm';
  if (/claude|anthropic/.test(probe)) return 'claude';
  if (/gemini|gemma|google/.test(probe)) return 'gemini';
  if (/kimi|moonshot/.test(probe)) return 'kimi';
  if (/gpt|openai|o1|o3|o4/.test(probe)) return 'openai';
  return 'deepseek';
}

export function getSupportedEffortLevels(modelObj = {}) {
  const fam = detectModelFamily(modelObj);
  const mId = String(modelObj.model || '').toLowerCase();
  if (fam === 'glm' && /glm-5/.test(mId)) {
    return [
      { id: 'minimal', label: '极简思考', desc: '最快响应，仅保留极简思维链' },
      { id: 'low', label: '轻量思考', desc: '适合基础概念梳理与快速问答' },
      { id: 'medium', label: '均衡推演', desc: '兼顾响应速度与多步推导严密性' },
      { id: 'high', label: '深度思考', desc: '充分展开定理证明、复杂算法与边界排查' },
    ];
  }
  if (fam === 'openai' && /\b(?:o1|o3|o4|gpt-5)/.test(mId)) {
    return [
      { id: 'low', label: '轻量思考', desc: '快速推理与代码补全' },
      { id: 'medium', label: '均衡推演', desc: '标准思考程度' },
      { id: 'high', label: '深度思考', desc: '复杂数学证明与算法规划' },
    ];
  }
  const uiLang = getUiLang();
  const isEn = uiLang === 'en';
  const isJa = uiLang === 'ja';
  return [
    {
      id: 'off',
      label: '关闭直出',
      desc: isEn
        ? 'Direct answer without a thinking chain'
        : isJa
        ? '思考チェーンなしで即座に回答'
        : '不生成思考链，秒级直出回答',
    },
    {
      id: 'low',
      label: '轻量思考',
      desc: isEn
        ? 'Fast, focused reasoning (recommended default · ~1K budget)'
        : isJa
        ? '要点に絞った高速思考（標準推奨・約 1K 予算）'
        : '快节奏直击重点（默认推荐 · 约 1K 思考预算）',
    },
    {
      id: 'medium',
      label: '均衡推演',
      desc: isEn
        ? 'Balanced speed and step-by-step rigor (~2.5K budget)'
        : isJa
        ? '速度と厳密な推論のバランス（約 2.5K 予算）'
        : '兼顾速度与严密推导（约 2.5K 思考预算）',
    },
    {
      id: 'high',
      label: '深度思考',
      desc: isEn
        ? 'Deep multi-step derivation and edge-case checks (~6K budget)'
        : isJa
        ? '深い多段推論と反例チェック（約 6K 予算）'
        : '深入多步推导与反例核查（约 6K 思考预算）',
    },
    {
      id: 'max',
      label: '极限推演',
      desc: isEn
        ? 'Extended long-chain proof and hard-problem reasoning (~16K budget)'
        : isJa
        ? '長鎖証明と難問攻略向けの最大推論（約 16K 予算）'
        : '长链条数学证明与难题攻坚（约 16K 预算）',
    },
  ];
}

export function rememberModelEffort(modelId, effortId) {
  if (!modelId || !effortId) return;
  try {
    localStorage.setItem(EFFORT_MEM_PREFIX + modelId, effortId);
  } catch {}
}

export function getRememberedModelEffort(modelObj = {}, sessionSettings = {}) {
  const levels = getSupportedEffortLevels(modelObj);
  const explicit = sessionSettings?.reasoning_effort;
  if (explicit && levels.some((l) => l.id === explicit)) return explicit;
  try {
    const mem = modelObj?.id ? localStorage.getItem(EFFORT_MEM_PREFIX + modelObj.id) : null;
    if (mem && levels.some((l) => l.id === mem)) return mem;
  } catch {}
  // 默认档位：若模型旧配置中 enable_thinking 为 false 则显示 off，否则默认轻量思考（low）保障快节奏响应
  const extraBody = modelObj?.extra?.body || {};
  if (extraBody.enable_thinking === false && levels.some((l) => l.id === 'off')) return 'off';
  return levels.find((l) => l.id === 'low')?.id || levels[1]?.id || levels[0].id;
}

export function getEffortShortLabel(modelObj = {}, sessionSettings = {}) {
  const levels = getSupportedEffortLevels(modelObj);
  const cur = getRememberedModelEffort(modelObj, sessionSettings);
  return levels.find((l) => l.id === cur)?.label || '均衡推演';
}

export function formatCtxShort(tokens) {
  const v = Math.max(1024, Math.round(Number(tokens || 128000)));
  // 常见 2 的幂窗口显示为行业惯用整数刻度（如 131072 -> 128K，1048576 -> 1M）
  const pow2Map = [
    [4096, '4K'],
    [8192, '8K'],
    [16384, '16K'],
    [32768, '32K'],
    [65536, '64K'],
    [131072, '128K'],
    [262144, '256K'],
    [524288, '512K'],
    [1048576, '1M'],
    [2097152, '2M'],
  ];
  for (const [exact, lbl] of pow2Map) {
    if (Math.abs(v - exact) <= exact * 0.025) return lbl;
  }
  if (v >= 1000000) {
    const m = v / 1000000;
    return Number.isInteger(m) ? `${m}M` : `${Number(m.toFixed(1))}M`;
  }
  return `${Math.max(1, Math.round(v / 1000))}K`;
}

export function rememberModelContextWindow(modelId, tokens) {
  if (!modelId || !Number.isFinite(Number(tokens))) return;
  try {
    localStorage.setItem(CTX_MEM_PREFIX + modelId, String(Math.max(4096, Math.round(Number(tokens)))));
  } catch {}
}

export function getRememberedModelContextWindow(modelObj = {}, sessionSettings = {}) {
  const nativeMax = Math.max(4096, Math.round(Number(modelObj?.context_window || 128000)));
  const explicit = Number(sessionSettings?.context_window || 0);
  if (explicit > 0) {
    return Math.max(4096, Math.min(explicit, nativeMax));
  }
  try {
    const mem = modelObj?.id ? Number(localStorage.getItem(CTX_MEM_PREFIX + modelObj.id) || 0) : 0;
    if (mem > 0) {
      return Math.max(4096, Math.min(mem, nativeMax));
    }
  } catch {}
  return nativeMax;
}

function _ctxStopTag(tokens, isTop) {
  if (isTop) return '模型上限';
  if (tokens <= 8192) return '极速精简';
  if (tokens <= 16384) return '轻量极速';
  if (tokens <= 32768) return '标准对话';
  if (tokens <= 65536) return '扩展长文';
  if (tokens <= 131072) return '超长脉络';
  if (tokens <= 262144) return '超长整书';
  return '百万全量';
}

export function getContextStops(nativeModelWindow = 128000) {
  const maxWin = Math.max(4096, Math.round(Number(nativeModelWindow || 128000)));
  let ladder;
  if (maxWin <= 6000) {
    ladder = [];
  } else if (maxWin <= 12000) {
    ladder = [4096];
  } else if (maxWin <= 24000) {
    ladder = [4096, 8000];
  } else if (maxWin <= 40000) {
    ladder = [8000, 16000];
  } else if (maxWin <= 80000) {
    ladder = [8000, 16000, 32000];
  } else if (maxWin <= 150000) {
    ladder = [16000, 32000, 64000];
  } else if (maxWin <= 220000) {
    ladder = [16000, 32000, 64000, 128000];
  } else if (maxWin <= 320000) {
    ladder = [32000, 64000, 128000];
  } else if (maxWin <= 600000) {
    ladder = [32000, 64000, 128000, 256000];
  } else if (maxWin <= 1200000) {
    ladder = [32000, 64000, 128000, 256000, 512000];
  } else {
    ladder = [32000, 128000, 256000, 512000, 1000000];
  }
  const filtered = ladder.filter((tok) => tok < maxWin * 0.85);
  const rawStops = [...filtered, maxWin];
  return rawStops.map((tokens, idx) => {
    const isTop = idx === rawStops.length - 1;
    return {
      tokens,
      short: formatCtxShort(tokens),
      tag: _ctxStopTag(tokens, isTop),
    };
  });
}

function fmtTokensK(n) {
  const v = Math.max(0, Number(n || 0));
  if (v >= 1000000) return `${(v / 1000000).toFixed(1)}M`;
  if (v >= 1000) return `${(v / 1000).toFixed(1)}K`;
  return `${v}`;
}

function fmtPct(tokens, windowLimit) {
  if (!windowLimit || tokens <= 0) return '0.0%';
  const p = (tokens / windowLimit) * 100;
  if (p < 0.05) return '<0.1%';
  return `${p.toFixed(1)}%`;
}

/**
 * 挂载零跳变抓取 + 磁吸阻尼手感 + 角色双向转向变速 + 刻度点按圆角胶囊滑块
 */
function bindPillDiscreteSlider(sliderEl, ticksEl, count, initialIdx, { onPreview, onCommit, cadenceForIdx = null }) {
  if (!sliderEl || count <= 0) return;
  if (count === 1) {
    sliderEl.style.setProperty('--pill-pct', '91.50%');
    sliderEl.classList.add('is-top');
    sliderEl.setAttribute('aria-disabled', 'true');
    return;
  }
  let curIdx = Math.max(0, Math.min(count - 1, initialIdx));
  let previewIdx = curIdx;
  let curPct = 50;

  const idxToPct = (idx) => {
    if (count <= 1) return 50;
    return 8.5 + (idx / (count - 1)) * 83;
  };

  const syncCadence = (activeIdx, dragging = false) => {
    if (!cadenceForIdx) return;
    const ms = dragging ? 340 : cadenceForIdx(activeIdx);
    sliderEl.style.setProperty('--runner-dur', `${ms}ms`);
    sliderEl.classList.toggle('is-idle-off', !dragging && ms >= 1050);
  };

  const applyVisual = (pct, activeIdx, { dragging = false, gliding = false } = {}) => {
    curPct = pct;
    sliderEl.style.setProperty('--pill-pct', `${pct.toFixed(2)}%`);
    sliderEl.classList.toggle('is-dragging', dragging);
    sliderEl.classList.toggle('is-gliding', gliding);
    sliderEl.classList.toggle('is-top', activeIdx === count - 1);
    syncCadence(activeIdx, dragging);
    sliderEl.querySelectorAll('[data-stop-dot]').forEach((dot, i) => {
      dot.classList.toggle('is-passed', i <= activeIdx);
      dot.classList.toggle('is-cur', i === activeIdx);
    });
    ticksEl?.querySelectorAll('[data-tick-idx]').forEach((tk, i) => {
      tk.classList.toggle('is-cur', i === activeIdx);
    });
  };

  applyVisual(idxToPct(curIdx), curIdx, { dragging: false, gliding: false });

  const clientXToMagnetic = (clientX, grabOffset = 0) => {
    const rect = sliderEl.getBoundingClientRect();
    const padPx = Math.max(12, rect.width * 0.085);
    const usableW = Math.max(28, rect.width - padPx * 2);
    const adjX = clientX - grabOffset;
    const rawRatio = Math.max(0, Math.min(1, (adjX - rect.left - padPx) / usableW));
    // 正弦微磁吸阻尼：经过档位中心附近时产生细腻的吸附落点感，同时保持全程连续无断层跟手
    const segs = count - 1;
    const magRatio = Math.max(
      0,
      Math.min(1, rawRatio - (0.14 / (2 * Math.PI * segs)) * Math.sin(2 * Math.PI * segs * rawRatio))
    );
    const pct = 8.5 + magRatio * 83;
    const nearest = Math.max(0, Math.min(count - 1, Math.round(rawRatio * segs)));
    return { pct, nearest, rawRatio };
  };

  const stepToIndex = (nextIdx) => {
    const clamped = Math.max(0, Math.min(count - 1, nextIdx));
    if (clamped < curIdx) {
      sliderEl.classList.add('is-facing-left');
      clearTimeout(sliderEl._faceTimer);
      sliderEl._faceTimer = setTimeout(() => sliderEl.classList.remove('is-facing-left'), 340);
    } else {
      sliderEl.classList.remove('is-facing-left');
    }
    curIdx = clamped;
    previewIdx = clamped;
    applyVisual(idxToPct(curIdx), curIdx, { dragging: false, gliding: true });
    onPreview?.(curIdx);
    onCommit?.(curIdx);
  };

  ticksEl?.querySelectorAll('[data-tick-idx]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      stepToIndex(Number(btn.dataset.tickIdx));
    });
  });

  sliderEl.setAttribute('tabindex', '0');
  sliderEl.setAttribute('role', 'slider');
  sliderEl.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
      e.preventDefault();
      stepToIndex(curIdx - 1);
    } else if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
      e.preventDefault();
      stepToIndex(curIdx + 1);
    }
  });

  sliderEl.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    e.stopPropagation();
    sliderEl.focus({ preventScroll: true });
    sliderEl.setPointerCapture?.(e.pointerId);

    const rect = sliderEl.getBoundingClientRect();
    const thumbCenterX = rect.left + (curPct / 100) * rect.width;
    const grabOffset = Math.abs(e.clientX - thumbCenterX) <= 24 ? e.clientX - thumbCenterX : 0;
    const clickedNearThumb = grabOffset !== 0 || Math.abs(e.clientX - thumbCenterX) <= 24;

    let lastX = e.clientX;
    let moved = false;
    const first = clientXToMagnetic(e.clientX, grabOffset);
    if (!clickedNearThumb) {
      sliderEl.classList.toggle('is-facing-left', e.clientX < thumbCenterX - 4);
    }
    applyVisual(first.pct, first.nearest, { dragging: clickedNearThumb, gliding: !clickedNearThumb });
    if (first.nearest !== previewIdx) {
      previewIdx = first.nearest;
      onPreview?.(previewIdx);
    }

    const onMove = (me) => {
      const dx = me.clientX - lastX;
      if (Math.abs(me.clientX - e.clientX) > 3) moved = true;
      if (dx < -1.1) sliderEl.classList.add('is-facing-left');
      else if (dx > 1.1) sliderEl.classList.remove('is-facing-left');
      lastX = me.clientX;

      const st = clientXToMagnetic(me.clientX, grabOffset);
      applyVisual(st.pct, st.nearest, { dragging: true, gliding: false });
      if (st.nearest !== previewIdx) {
        previewIdx = st.nearest;
        onPreview?.(previewIdx);
      }
    };

    const onUp = (ue) => {
      sliderEl.releasePointerCapture?.(ue.pointerId);
      sliderEl.removeEventListener('pointermove', onMove);
      sliderEl.removeEventListener('pointerup', onUp);
      sliderEl.removeEventListener('pointercancel', onUp);
      const fin = clientXToMagnetic(ue.clientX, moved ? grabOffset : 0);
      const prevCommitted = curIdx;
      curIdx = fin.nearest;
      previewIdx = curIdx;
      clearTimeout(sliderEl._faceTimer);
      sliderEl._faceTimer = setTimeout(() => sliderEl.classList.remove('is-facing-left'), 260);
      applyVisual(idxToPct(curIdx), curIdx, { dragging: false, gliding: true });
      if (curIdx !== prevCommitted || !moved) {
        onPreview?.(curIdx);
        onCommit?.(curIdx);
      }
    };

    sliderEl.addEventListener('pointermove', onMove);
    sliderEl.addEventListener('pointerup', onUp);
    sliderEl.addEventListener('pointercancel', onUp);
  });
}

export function openReasoningAndContextPopover({
  anchorBtn,
  chat,
  sid,
  slotIdx,
}) {
  const existing = document.querySelector('.kw-ctx-effort-pop:not(.is-closing)');
  if (existing) {
    const sameAnchor = existing._anchor === anchorBtn;
    if (typeof existing._kwClose === 'function') existing._kwClose();
    else existing.remove();
    if (sameAnchor) return;
  }

  const s = chat.getSession(sid);
  if (!s) return;
  const st = chat.slotState(sid);
  const { activeModel } = chat.resolveSessionModel(s);
  const family = detectModelFamily(activeModel);
  const effortLevels = getSupportedEffortLevels(activeModel);
  const sessSettings = { ...(s.settings || {}) };

  let curEffortId = getRememberedModelEffort(activeModel, sessSettings);
  let curEffortIdx = Math.max(0, effortLevels.findIndex((l) => l.id === curEffortId));

  const nativeModelWin = Math.max(4096, Math.round(Number(activeModel?.context_window || 128000)));
  const ctxStops = getContextStops(nativeModelWin);
  const curWinSetting = getRememberedModelContextWindow(activeModel, sessSettings);
  let curCtxIdx = 0;
  let bestDiff = Infinity;
  ctxStops.forEach((stItem, idx) => {
    const d = Math.abs(stItem.tokens - curWinSetting);
    if (d < bestDiff) {
      bestDiff = d;
      curCtxIdx = idx;
    }
  });

  let runnerMode = 'auto';
  try {
    runnerMode = localStorage.getItem(RUNNER_MODE_KEY) === 'plain' ? 'plain' : 'auto';
  } catch {}

  const isMob = (window.innerWidth || 1280) <= 860;
  let usageExpanded = !isMob;

  const inp = document.getElementById(`input-${slotIdx}`);
  const computeLiveBreakdown = (winOverride) => {
    const m = chat.computeContextMetrics(sid, inp?.value || '', winOverride);
    const u = st.contextUsage || s?.meta?.context_usage || {};
    const bdRaw = u.breakdown || {};
    const sysPrompt = Number(bdRaw.system_prompt || Math.round(m.breakdown.staticPrefix * 0.42));
    const toolsSub = Number(bdRaw.tools_and_subagents || Math.round(m.breakdown.staticPrefix * 0.58));
    const dialogHist = Number(m.breakdown.historyTokens + m.breakdown.outputTokens);
    const memRag = Number(m.breakdown.memAndRag);
    const hasDagOrSkills =
      Number(bdRaw.skills_and_dag || 0) > 0 ||
      (st.logicChain?.nodes || []).some((n) => n.stage !== 'session_branch') ||
      (st.pinnedSkills || []).length > 0;
    const skillsDag = hasDagOrSkills ? Math.max(0, Number(bdRaw.skills_and_dag ?? 48)) : 0;
    const usedTotal = Math.max(m.usedTokens, sysPrompt + toolsSub + dialogHist + memRag + skillsDag);
    const win = winOverride || m.windowLimit;
    const totalPctNum = Math.min(100, (usedTotal / win) * 100);
    return {
      ...m,
      windowLimit: win,
      usedTokens: usedTotal,
      totalPctText: `${totalPctNum.toFixed(1)}%`,
      rows: [
        { key: 'sys', label: '系统提示词', color: '#5B68F6', tokens: sysPrompt, pct: fmtPct(sysPrompt, win), barW: Math.min(100, (sysPrompt / win) * 100) },
        { key: 'tools', label: '可用工具', color: '#10B981', tokens: toolsSub, pct: fmtPct(toolsSub, win), barW: Math.min(100, (toolsSub / win) * 100) },
        { key: 'msg', label: '对话消息', color: '#F59E0B', tokens: dialogHist, pct: fmtPct(dialogHist, win), barW: Math.min(100, (dialogHist / win) * 100) },
        { key: 'rag', label: '知识库与记忆', color: '#8B5CF6', tokens: memRag, pct: fmtPct(memRag, win), barW: Math.min(100, (memRag / win) * 100) },
        { key: 'skill', label: '技能与逻辑链', color: '#EC4899', tokens: skillsDag, pct: fmtPct(skillsDag, win), barW: Math.min(100, (skillsDag / win) * 100) },
      ],
    };
  };

  const pop = document.createElement('div');
  pop.className = 'popover kw-ctx-effort-pop';
  pop._anchor = anchorBtn;

  const renderCard = () => {
    const curStop = ctxStops[curCtxIdx];
    const bd = computeLiveBreakdown(curStop.tokens);
    const curEff = effortLevels[curEffortIdx] || effortLevels[0];

    const mkStopDots = (n, activeIdx) =>
      Array.from({ length: n })
        .map((_, i) => {
          const leftPct = n <= 1 ? 50 : 8.5 + (i / (n - 1)) * 83;
          return `<i class="kw-pill-stop ${i <= activeIdx ? 'is-passed' : ''} ${i === activeIdx ? 'is-cur' : ''}" data-stop-dot="${i}" style="left:${leftPct.toFixed(
            2
          )}%"></i>`;
        })
        .join('');

    const shortEffTick = (lv) =>
      ({ off: '关闭', minimal: '极简', low: '轻量', medium: '均衡', high: '深度', max: '极限' }[lv.id] || lv.label.slice(0, 2));

    const runnerSpriteUrl = new URL(`../vendor/runners/${encodeURIComponent(family)}.png`, import.meta.url).href;
    const buildSegsHTML = (rows) =>
      rows
        .map(
          (r) =>
            `<span class="kwce-seg" style="width:${Math.max(r.tokens > 0 ? 0.9 : 0, r.barW).toFixed(2)}%;background:${r.color}" title="${esc(
              r.label
            )}: ${r.tokens.toLocaleString()} Tokens (${r.pct})"></span>`
        )
        .join('');

    const cacheTopLabel = bd.hasProviderHit
      ? t('chat.cache_hit')
      : bd.ragCached
      ? t('chat.cache_local')
      : t('chat.cache_miss');

    pop.innerHTML = `
      <div class="kwce-head">
        <div style="display:flex;align-items:center;gap:6px;min-width:0;flex:1;flex-wrap:wrap">
          <span class="kwce-title">${esc(t('chat.ctx_title'))}</span>
          <span class="kwce-cache-tag ${bd.hasCacheHit ? 'is-hit' : 'is-ready'}">${esc(cacheTopLabel)}</span>
        </div>
        <div style="display:flex;align-items:center;gap:4px;flex:none">
          <button type="button" class="kwce-runner-toggle ${runnerMode === 'auto' ? 'on' : ''}" id="btnToggleRunnerSprite" title="切换模型角色伴跑动画 / 极简纯白滑块">
            <span>${runnerMode === 'auto' ? '● 角色伴跑' : '○ 角色伴跑'}</span>
          </button>
          <button type="button" class="kwce-close" id="btnCloseKwce" aria-label="关闭">×</button>
        </div>
      </div>

      <!-- 上半部分：可上下收起的上下文用量抽屉（手机端默认收起，不遮挡对话） -->
      <button type="button" class="kwce-drawer-bar ${usageExpanded ? 'is-open' : ''}" id="btnToggleUsageDrawer" aria-expanded="${usageExpanded}">
        <span class="kwce-mini-pct mono" id="kwceMiniPct">${esc(bd.totalPctText)}</span>
        <span class="kwce-mini-sub mono" id="kwceMiniSub">${fmtTokensK(bd.usedTokens)}/${fmtTokensK(bd.windowLimit)}</span>
        <span class="kwce-track-bar is-mini" id="kwceMiniUsageBar" aria-hidden="true">${buildSegsHTML(bd.rows)}</span>
        <span class="kwce-drawer-chev" id="kwceDrawerChev" style="display:inline-flex;align-items:center;gap:3px"><span>${usageExpanded ? '收起' : '明细'}</span><svg class="kw-fold-chev ${usageExpanded ? 'is-open' : ''}" viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></span>
      </button>

      <div class="kwce-drawer-wrap ${usageExpanded ? 'is-open' : ''}" id="kwceDrawerWrap">
        <div class="kwce-drawer-inner">
          <div class="kwce-hero-row" id="kwceHeroRow">
            <span class="kwce-big-pct">${esc(bd.totalPctText)}</span>
            <span class="kwce-used-sub">已使用 ${fmtTokensK(bd.usedTokens)} / ${fmtTokensK(bd.windowLimit)}</span>
          </div>

          <div class="kwce-track-bar" id="kwceUsageBar" title="各部分占当前上下文总窗口的真实比例">
            ${buildSegsHTML(bd.rows)}
          </div>

          <div class="kwce-breakdown-list" id="kwceBreakdownList">
            ${bd.rows
              .map(
                (r) => `
                <div class="kwce-bd-row">
                  <span class="kwce-bd-left"><i class="kwce-dot" style="background:${r.color}"></i><span>${esc(r.label)}</span></span>
                  <span class="kwce-bd-pct mono">${esc(r.pct)}</span>
                </div>`
              )
              .join('')}
            <div class="kwce-bd-row is-cache-row">
              <span class="kwce-bd-left"><i class="kwce-dot" style="background:#14B8A6"></i><span>${esc(t('chat.provider_cache'))}</span></span>
              <span class="kwce-bd-pct mono" style="color:${bd.hasProviderHit ? 'var(--ok)' : 'var(--ink-3)'}">${
                bd.hasProviderHit ? `${esc(t('chat.hit'))} · ${fmtTokensK(bd.providerCached)}` : esc(t('chat.miss'))
              }</span>
            </div>
            <div class="kwce-bd-row">
              <span class="kwce-bd-left"><i class="kwce-dot" style="background:#0EA5E9"></i><span>${esc(t('chat.local_cache'))}</span></span>
              <span class="kwce-bd-pct mono" style="color:${bd.ragCached ? 'var(--ok)' : 'var(--ink-3)'}">${
                bd.ragCached ? esc(t('chat.hit')) : esc(t('chat.miss'))
              }</span>
            </div>
            <div class="kwce-bd-row">
              <span class="kwce-bd-left"><i class="kwce-dot" style="background:#6366F1"></i><span>${esc(t('chat.prefix_reuse'))}</span></span>
              <span class="kwce-bd-pct mono" style="color:${bd.prefixReused ? 'var(--ink-2)' : 'var(--ink-3)'}">${
                bd.prefixReused ? `${esc(t('chat.reused'))} · ${fmtTokensK(bd.prefixTokens)}` : esc(t('chat.first_turn'))
              }</span>
            </div>
          </div>

          <div class="kwce-cache-foot">
            <span class="tiny">${
              bd.hasProviderHit
                ? `服务商提示缓存已命中 ${fmtTokensK(bd.providerCached)} Tokens`
                : bd.ragCached
                ? '本轮命中本地上下文缓存，未触发服务商提示缓存'
                : '静态系统前缀与动态记忆已分离，接入支持缓存的在线模型后可命中'
            }</span>
            <button type="button" class="kwce-compact-link" id="btnKwceCompact" ${st.messages.length < 4 ? 'disabled' : ''}>${esc(t('chat.compact'))}</button>
          </div>
        </div>
      </div>

      <div class="kwce-divider"></div>

      <!-- 滑块 1：翡翠绿圆角胶囊上下文长度调节（范围严格随当前模型上下文上限自适应） -->
      <div class="kwce-slider-sec">
        <div class="kwce-slider-head">
          <span class="kwce-slider-lbl" title="${esc(`${activeModel?.name || activeModel?.model || '当前模型'} 原生最大上下文 ${nativeModelWin.toLocaleString()} Tokens`)}">上下文窗口 <span class="tiny" style="font-weight:400;opacity:.76">· 上限 ${esc(formatCtxShort(nativeModelWin))}</span></span>
          <span class="kwce-slider-val is-emerald" id="kwceCtxCaption">${esc(curStop.short)} · ${esc(curStop.tag)}</span>
        </div>
        <div class="kw-pill-slider is-ctx-emerald" id="kwceCtxSlider">
          <div class="kw-pill-track">
            <div class="kw-pill-fill"></div>
            ${mkStopDots(ctxStops.length, curCtxIdx)}
          </div>
          <div class="kw-pill-thumb"></div>
        </div>
        <div class="kw-pill-ticks" id="kwceCtxTicks">
          ${ctxStops
            .map(
              (cs, i) =>
                `<button type="button" class="kw-tick-btn ${i === curCtxIdx ? 'is-cur' : ''}" data-tick-idx="${i}">${esc(cs.short)}</button>`
            )
            .join('')}
        </div>
      </div>

      <!-- 滑块 2：模型家族思考程度滑块 + 16帧双向角色伴跑（始终可见） -->
      <div class="kwce-slider-sec ${runnerMode === 'auto' ? 'with-runner-room' : ''}" style="margin-top:12px">
        <div class="kwce-slider-head">
          <span class="kwce-slider-lbl">思考程度</span>
          <span class="kwce-slider-val" id="kwceEffortCaption">${esc(curEff.label)}</span>
        </div>
        <div class="kw-pill-slider is-dsh-effort fam-${esc(family)} ${runnerMode === 'auto' ? 'has-runner' : ''}" id="kwceEffortSlider" data-family="${esc(
      family
    )}">
          <div class="kw-pill-track">
            <div class="kw-pill-fill"></div>
            <div class="kw-dsh-flare"></div>
            ${mkStopDots(effortLevels.length, curEffortIdx)}
          </div>
          <div class="kw-pill-thumb">
            ${
              runnerMode === 'auto'
                ? `<span class="kw-runner-aura" aria-hidden="true"></span><span class="kw-dsh-runner" style="background-image:url('${esc(
                    runnerSpriteUrl
                  )}')"></span>`
                : ''
            }
          </div>
        </div>
        <div class="kw-pill-ticks" id="kwceEffortTicks">
          ${effortLevels
            .map(
              (lv, i) =>
                `<button type="button" class="kw-tick-btn ${i === curEffortIdx ? 'is-cur' : ''}" data-tick-idx="${i}">${esc(
                  shortEffTick(lv)
                )}</button>`
            )
            .join('')}
        </div>
        <div class="kwce-effort-sub" id="kwceEffortDesc">${esc(curEff.desc)}</div>
      </div>
    `;

    pop.querySelector('#btnCloseKwce')?.addEventListener('click', cleanupAndClose);

    const setDrawerExpanded = (nextState) => {
      usageExpanded = Boolean(nextState);
      const bar = pop.querySelector('#btnToggleUsageDrawer');
      const wrap = pop.querySelector('#kwceDrawerWrap');
      const chev = pop.querySelector('#kwceDrawerChev');
      bar?.classList.toggle('is-open', usageExpanded);
      bar?.setAttribute('aria-expanded', String(usageExpanded));
      wrap?.classList.toggle('is-open', usageExpanded);
      if (chev) {
        chev.innerHTML = `<span>${usageExpanded ? '收起' : '明细'}</span><svg class="kw-fold-chev ${usageExpanded ? 'is-open' : ''}" viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>`;
      }
    };

    const drawerBtn = pop.querySelector('#btnToggleUsageDrawer');
    if (drawerBtn) {
      let dragStartY = 0;
      let gestureHandled = false;
      drawerBtn.addEventListener('pointerdown', (pe) => {
        dragStartY = pe.clientY;
        gestureHandled = false;
      });
      drawerBtn.addEventListener('pointermove', (pe) => {
        if (!dragStartY || gestureHandled) return;
        const dy = pe.clientY - dragStartY;
        if (dy < -16 && !usageExpanded) {
          gestureHandled = true;
          setDrawerExpanded(true);
        } else if (dy > 16 && usageExpanded) {
          gestureHandled = true;
          setDrawerExpanded(false);
        }
      });
      drawerBtn.addEventListener('pointerup', () => {
        dragStartY = 0;
      });
      drawerBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (gestureHandled) {
          gestureHandled = false;
          return;
        }
        setDrawerExpanded(!usageExpanded);
      });
    }

    pop.querySelector('#btnToggleRunnerSprite')?.addEventListener('click', (e) => {
      e.stopPropagation();
      runnerMode = runnerMode === 'auto' ? 'plain' : 'auto';
      try {
        localStorage.setItem(RUNNER_MODE_KEY, runnerMode);
      } catch {}
      renderCard();
      repositionPopover();
    });

    pop.querySelector('#btnKwceCompact')?.addEventListener('click', async () => {
      const btn = pop.querySelector('#btnKwceCompact');
      btn.disabled = true;
      btn.textContent = '压缩中…';
      try {
        if (String(sid).startsWith('local-') || isMobileUnconfigured()) {
          const msgs = st.messages || [];
          if (msgs.length >= 4) {
            const head = msgs.slice(0, -2);
            const tail = msgs.slice(-2);
            const summaryText = head
              .map((m) => `${m.role === 'user' ? '提问' : '要点'}：${String(m.content || '').replace(/\s+/g, ' ').slice(0, 80)}`)
              .join('；');
            st.messages = [
              { id: `msg_sum_${Date.now()}`, role: 'assistant', content: `早期对话摘要：${summaryText}` },
              ...tail,
            ];
            st._cachedHistChars = st.messages.reduce((acc, m) => acc + String(m.content || '').length, 0);
            chat._saveLocalSessionState?.(sid);
            cleanupAndClose();
            chat.render();
            toast(`已压缩整理 ${head.length} 条早期消息`, '✓');
            return;
          }
        }
        const res = await api.post(`/api/chat/sessions/${sid}/compact`, {});
        cleanupAndClose();
        st._loaded = false;
        await chat.ensureLoaded(sid, { force: true });
        chat.render();
        toast(res?.compacted ? `已压缩整理 ${res.compacted} 条早期消息` : '当前上下文已足够精简', '✓');
      } catch (err) {
        btn.disabled = false;
        btn.textContent = '压缩早期对话';
        toast(err?.message || '压缩失败', '✕');
      }
    });

    // 绑定上下文窗口滑块
    const ctxCaption = pop.querySelector('#kwceCtxCaption');
    const heroRow = pop.querySelector('#kwceHeroRow');
    const usageBar = pop.querySelector('#kwceUsageBar');
    const miniPct = pop.querySelector('#kwceMiniPct');
    const miniSub = pop.querySelector('#kwceMiniSub');
    const miniUsageBar = pop.querySelector('#kwceMiniUsageBar');
    const bdList = pop.querySelector('#kwceBreakdownList');

    const applyLiveMetricsToDom = (windowTok) => {
      const live = computeLiveBreakdown(windowTok);
      if (miniPct && miniPct.textContent !== live.totalPctText) miniPct.textContent = live.totalPctText;
      const nextSub = `${fmtTokensK(live.usedTokens)}/${fmtTokensK(live.windowLimit)}`;
      if (miniSub && miniSub.textContent !== nextSub) miniSub.textContent = nextSub;
      if (heroRow) {
        const bigEl = heroRow.querySelector('.kwce-big-pct');
        const subEl = heroRow.querySelector('.kwce-used-sub');
        const nextUsedSub = `已使用 ${fmtTokensK(live.usedTokens)} / ${fmtTokensK(live.windowLimit)}`;
        if (bigEl && subEl) {
          if (bigEl.textContent !== live.totalPctText) bigEl.textContent = live.totalPctText;
          if (subEl.textContent !== nextUsedSub) subEl.textContent = nextUsedSub;
        } else {
          heroRow.innerHTML = `<span class="kwce-big-pct">${esc(live.totalPctText)}</span><span class="kwce-used-sub">${esc(nextUsedSub)}</span>`;
        }
      }
      const patchBar = (barEl) => {
        if (!barEl) return;
        const segs = barEl.querySelectorAll('.kwce-seg');
        if (segs.length === live.rows.length) {
          live.rows.forEach((r, idx) => {
            const nextW = `${Math.max(r.tokens > 0 ? 0.9 : 0, r.barW).toFixed(2)}%`;
            if (segs[idx].style.width !== nextW) segs[idx].style.width = nextW;
          });
        } else {
          barEl.innerHTML = live.rows
            .map((r) => `<span class="kwce-seg" style="width:${Math.max(r.tokens > 0 ? 0.9 : 0, r.barW).toFixed(2)}%;background:${r.color}"></span>`)
            .join('');
        }
      };
      patchBar(usageBar);
      patchBar(miniUsageBar);
      if (bdList) {
        bdList.querySelectorAll('.kwce-bd-pct').forEach((el, rIdx) => {
          if (live.rows[rIdx] && el.textContent !== live.rows[rIdx].pct) el.textContent = live.rows[rIdx].pct;
        });
      }
    };
    // 暴露零闪烁就地更新钩子：打字或流式思考时仅原地微调百分比与柱宽，绝不销毁弹窗 DOM
    pop._updateLiveMetrics = () => {
      if (!pop.isConnected) return;
      const stopItem = ctxStops[curCtxIdx] || ctxStops[0];
      applyLiveMetricsToDom(stopItem.tokens);
    };

    bindPillDiscreteSlider(pop.querySelector('#kwceCtxSlider'), pop.querySelector('#kwceCtxTicks'), ctxStops.length, curCtxIdx, {
      onPreview: (idx) => {
        const stopItem = ctxStops[idx];
        if (ctxCaption) ctxCaption.textContent = `${stopItem.short} · ${stopItem.tag}`;
        applyLiveMetricsToDom(stopItem.tokens);
      },
      onCommit: async (idx) => {
        curCtxIdx = idx;
        const picked = ctxStops[idx];
        rememberModelContextWindow(activeModel?.id, picked.tokens);
        const nextSettings = {
          ...(s.settings || {}),
          context_window: picked.tokens,
          context_budget: Math.round(picked.tokens * 0.65),
        };
        s.settings = nextSettings;
        if (st.contextUsage) st.contextUsage.window_limit = picked.tokens;
        if (s.meta?.context_usage) s.meta.context_usage.window_limit = picked.tokens;
        chat.updateComposerContextRing(sid, slotIdx);
        chat._persistOfflineSessionsCache?.();
        if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
          await api.put(`/api/chat/sessions/${sid}`, { settings: nextSettings }).catch(() => {});
        }
        toast(`已切换为 ${picked.short} 上下文窗口`, '✓');
      },
    });

    // 绑定 DSH 思考程度滑块（根据档位自动调节角色伴跑步频）
    const effCaption = pop.querySelector('#kwceEffortCaption');
    const effDesc = pop.querySelector('#kwceEffortDesc');
    const cadenceMap = { off: 1120, minimal: 920, low: 820, medium: 680, high: 530, max: 420 };
    bindPillDiscreteSlider(pop.querySelector('#kwceEffortSlider'), pop.querySelector('#kwceEffortTicks'), effortLevels.length, curEffortIdx, {
      cadenceForIdx: (idx) => cadenceMap[effortLevels[idx]?.id] || 680,
      onPreview: (idx) => {
        const lv = effortLevels[idx];
        if (effCaption) effCaption.textContent = lv.label;
        if (effDesc) effDesc.textContent = lv.desc;
      },
      onCommit: async (idx) => {
        curEffortIdx = idx;
        const lv = effortLevels[idx];
        curEffortId = lv.id;
        rememberModelEffort(activeModel?.id, lv.id);
        const nextSettings = {
          ...(s.settings || {}),
          reasoning_effort: lv.id,
        };
        s.settings = nextSettings;
        // 同步更新输入框上方思考程度胶囊文字
        document.querySelectorAll(`[data-effort-pill="${sid}"] .effort-pill-lbl`).forEach((el) => {
          el.textContent = lv.label;
        });
        chat._persistOfflineSessionsCache?.();
        if (!String(sid).startsWith('local-') && !isMobileUnconfigured()) {
          await api.put(`/api/chat/sessions/${sid}`, { settings: nextSettings }).catch(() => {});
        }
        toast(`思考程度已设为：${lv.label}`, '◎');
      },
    });
  };

  let closed = false;
  const cleanupAndClose = () => {
    if (closed) return;
    closed = true;
    document.removeEventListener('pointerdown', onOutsideDown, true);
    document.removeEventListener('keydown', onEscKey, true);
    if (!pop.isConnected) return;
    pop.classList.add('is-closing');
    window.setTimeout(() => pop.remove(), 175);
  };
  pop._kwClose = cleanupAndClose;
  const onOutsideDown = (ev) => {
    if (!pop.contains(ev.target) && ev.target !== anchorBtn && !anchorBtn.contains(ev.target)) {
      cleanupAndClose();
    }
  };
  const onEscKey = (ev) => {
    if (ev.key === 'Escape') cleanupAndClose();
  };

  const repositionPopover = () => {
    const rect = anchorBtn.getBoundingClientRect();
    const vw = window.innerWidth || 390;
    const vh = window.innerHeight || 844;
    const popW = Math.min(vw <= 860 ? 324 : 338, vw - 16);
    pop.style.width = `${popW}px`;
    const left = Math.max(8, Math.min(vw - popW - 8, rect.right - popW < 8 ? rect.left : rect.right - popW));
    pop.style.left = `${Math.round(left)}px`;
    const openUp = rect.top > 240;
    pop.classList.toggle('is-open-up', openUp);
    pop.classList.toggle('is-open-down', !openUp);
    if (openUp) {
      // 底部锚定：抽屉展开或收起时仅向上平滑伸缩，彻底消除 offsetHeight 重算导致的上下跳变卡顿
      const bottomPx = Math.max(8, Math.round(vh - rect.top + 8));
      pop.style.top = 'auto';
      pop.style.bottom = `${bottomPx}px`;
      pop.style.maxHeight = `${Math.max(220, Math.round(rect.top - 16))}px`;
      pop.style.transformOrigin = 'bottom right';
    } else {
      const topPx = Math.max(8, Math.round(rect.bottom + 8));
      pop.style.bottom = 'auto';
      pop.style.top = `${topPx}px`;
      pop.style.maxHeight = `${Math.max(220, Math.round(vh - topPx - 12))}px`;
      pop.style.transformOrigin = 'top right';
    }
    pop.style.overflowY = 'auto';
  };

  document.body.appendChild(pop);
  renderCard();
  repositionPopover();

  setTimeout(() => {
    document.addEventListener('pointerdown', onOutsideDown, true);
    document.addEventListener('keydown', onEscKey, true);
  }, 10);
}
