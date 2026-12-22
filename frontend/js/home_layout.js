/* 知络 KnowWeave · 今日首页 12 列 Bento 积木网格布局引擎（零 DOM 依赖，可独立测试） */

export const HOME_LAYOUT_SIZES = Object.freeze([
  { id: 'compact', label: '小块', cols: 5, rows: 1, hint: '5 列 · 窄栏' },
  { id: 'standard', label: '标准', cols: 7, rows: 1, hint: '7 列 · 宽栏' },
  { id: 'tall', label: '竖长', cols: 5, rows: 2, hint: '5 列 · 跨 2 行' },
  { id: 'wide', label: '通栏', cols: 12, rows: 1, hint: '12 列 · 全宽' },
]);

export const HOME_LAYOUT_SIZE_MAP = Object.freeze(
  Object.fromEntries(HOME_LAYOUT_SIZES.map((s) => [s.id, s]))
);

export const HOME_LAYOUT_MODULES = Object.freeze([
  {
    id: 'calibration',
    label: '讲解策略校准条',
    shortLabel: '策略校准',
    desc: '按需微调 AI 讲解节奏与互动偏好',
    allowedSizes: Object.freeze(['wide']),
    defaultSize: 'wide',
  },
  {
    id: 'hero',
    label: '今日主线与快捷提问',
    shortLabel: '今日主线',
    desc: '当前核心学习焦点与快捷向 AI 提问',
    allowedSizes: Object.freeze(['standard', 'wide']),
    defaultSize: 'standard',
  },
  {
    id: 'plan',
    label: '今日计划与顺延抽屉',
    shortLabel: '今日计划',
    desc: '按每日预算编排的任务清单与顺延 / 稍后查',
    allowedSizes: Object.freeze(['tall', 'compact', 'standard']),
    defaultSize: 'tall',
  },
  {
    id: 'review_guard',
    label: '当前必复习 · 稳节奏',
    shortLabel: '当前必复习',
    desc: '把到期闪卡、错题、薄弱前置和到期复盘笔记收在一起',
    allowedSizes: Object.freeze(['standard', 'compact', 'wide']),
    defaultSize: 'standard',
  },
  {
    id: 'learning_path',
    label: '聚焦学习路径',
    shortLabel: '学习路径',
    desc: '按学科聚焦展示当前核心 5～7 步推进窗口',
    allowedSizes: Object.freeze(['standard', 'wide']),
    defaultSize: 'standard',
  },
  {
    id: 'cross_insight',
    label: '跨学科观察',
    shortLabel: '跨科观察',
    desc: '找出不同学科之间相通的规律和思路',
    allowedSizes: Object.freeze(['standard', 'compact']),
    defaultSize: 'standard',
  },
  {
    id: 'extensions',
    label: '延伸切入专题',
    shortLabel: '延伸专题',
    desc: '从你已经学过的内容往外延伸一步，推荐新专题',
    allowedSizes: Object.freeze(['standard', 'compact', 'wide']),
    defaultSize: 'standard',
  },
  {
    id: 'flashcards',
    label: '学习记录与月历',
    shortLabel: '学习与月历',
    desc: '近 7 天学习柱状图、每日打卡月历与学习档案（独立闪卡已迁至练习）',
    allowedSizes: Object.freeze(['compact', 'tall', 'standard']),
    defaultSize: 'compact',
  },
]);

const MODULE_BY_ID = new Map(HOME_LAYOUT_MODULES.map((m) => [m.id, m]));

export const HOME_LAYOUT_PRESETS = Object.freeze([
  {
    id: 'balanced',
    label: '黄金双栏',
    badge: '默认推荐',
    desc: '左栏 61.8% 放今日主线、聚焦学习路径与跨学科观察，右栏 38.2% 放今日队列与学习记录月历',
    items: Object.freeze([
      { id: 'hero', size: 'standard', visible: true },
      { id: 'plan', size: 'tall', visible: true },
      { id: 'learning_path', size: 'standard', visible: true },
      { id: 'cross_insight', size: 'standard', visible: true },
      { id: 'flashcards', size: 'compact', visible: true },
      { id: 'calibration', size: 'wide', visible: false },
      { id: 'review_guard', size: 'standard', visible: false },
      { id: 'extensions', size: 'standard', visible: false },
    ]),
  },
  {
    id: 'review_first',
    label: '复习优先',
    badge: '防遗忘',
    desc: '先看当前必复习和今日计划，复习完再推进新内容',
    items: Object.freeze([
      { id: 'calibration', size: 'wide', visible: true },
      { id: 'review_guard', size: 'standard', visible: true },
      { id: 'plan', size: 'tall', visible: true },
      { id: 'hero', size: 'standard', visible: true },
      { id: 'flashcards', size: 'compact', visible: true },
      { id: 'learning_path', size: 'standard', visible: true },
      { id: 'cross_insight', size: 'compact', visible: true },
      { id: 'extensions', size: 'standard', visible: true },
    ]),
  },
  {
    id: 'focus_minimal',
    label: '极简专注',
    badge: '零干扰',
    desc: '只保留今日主线、当前必复习和今日计划，其他模块先收起来',
    items: Object.freeze([
      { id: 'hero', size: 'standard', visible: true },
      { id: 'plan', size: 'tall', visible: true },
      { id: 'review_guard', size: 'standard', visible: true },
      { id: 'calibration', size: 'wide', visible: false },
      { id: 'learning_path', size: 'standard', visible: false },
      { id: 'cross_insight', size: 'compact', visible: false },
      { id: 'extensions', size: 'standard', visible: false },
      { id: 'flashcards', size: 'compact', visible: false },
    ]),
  },
]);

function _clampSizeForModule(meta, rawSize, legacyZone = '') {
  const s = String(rawSize || '').trim();
  if (s && meta.allowedSizes.includes(s)) return s;
  if (legacyZone === 'top' && meta.allowedSizes.includes('wide')) return 'wide';
  if (legacyZone === 'right' && meta.allowedSizes.includes('compact')) return 'compact';
  return meta.defaultSize;
}

function _layoutSignature(items) {
  const vis = [];
  const hid = [];
  for (const it of items || []) {
    if (!it || !it.id) continue;
    const tok = `${it.id}:${it.size || ''}`;
    if (it.visible !== false) vis.push(tok);
    else hid.push(it.id);
  }
  hid.sort();
  return `V[${vis.join(',')}]|H[${hid.join(',')}]`;
}

export function detectHomeLayoutPreset(input) {
  const items = Array.isArray(input) ? input : (input && Array.isArray(input.items) ? input.items : []);
  const sig = _layoutSignature(items);
  for (const preset of HOME_LAYOUT_PRESETS) {
    if (_layoutSignature(preset.items) === sig) return preset.id;
  }
  return 'custom';
}

export function getHomeLayoutPreset(presetId = 'balanced') {
  const key = presetId === 'minimal' ? 'focus_minimal' : String(presetId || 'balanced');
  const found = HOME_LAYOUT_PRESETS.find((p) => p.id === key) || HOME_LAYOUT_PRESETS[0];
  return {
    version: 2,
    preset: found.id,
    items: found.items.map((it) => ({ id: it.id, size: it.size, visible: Boolean(it.visible) })),
  };
}

export function cloneDefaultHomeLayout() {
  return getHomeLayoutPreset('balanced');
}

export function normalizeHomeLayout(raw) {
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.items)) {
    return cloneDefaultHomeLayout();
  }
  const hasExplicitSizes = raw.items.some((entry) => entry && typeof entry === 'object' && typeof entry.size === 'string' && entry.size.trim());
  // 无缝迁移旧版 v1 预设到新版 12 列黄金 Bento 预设，避免遗留旧双栏顺序产生空洞
  if (!hasExplicitSizes && Number(raw.version || 1) < 2) {
    const legacyPreset = String(raw.preset || '').trim();
    if (legacyPreset === 'balanced' || legacyPreset === 'review_first' || legacyPreset === 'focus_minimal' || legacyPreset === 'minimal') {
      return getHomeLayoutPreset(legacyPreset);
    }
  }
  const seen = new Set();
  const normalized = [];
  for (const entry of raw.items) {
    if (!entry || typeof entry !== 'object') continue;
    const id = String(entry.id || '').trim();
    const meta = MODULE_BY_ID.get(id);
    if (!meta || seen.has(id)) continue;
    seen.add(id);
    const size = _clampSizeForModule(meta, entry.size, String(entry.zone || '').trim());
    const visible = entry.visible !== false;
    normalized.push({ id, size, visible });
  }
  // 补齐未来新增或缺失的内置模块，保持向后兼容
  for (const meta of HOME_LAYOUT_MODULES) {
    if (seen.has(meta.id)) continue;
    normalized.push({ id: meta.id, size: meta.defaultSize, visible: true });
  }
  return {
    version: 2,
    preset: detectHomeLayoutPreset(normalized),
    items: normalized,
  };
}

export function splitHomeLayout(rawLayout) {
  const layout = normalizeHomeLayout(rawLayout);
  const visible = [];
  const hidden = [];
  for (const item of layout.items) {
    if (item.visible) visible.push(item);
    else hidden.push(item);
  }
  return {
    layout,
    visible,
    hidden,
    visibleCount: visible.length,
  };
}

export function toggleHomeLayoutItem(rawLayout, id, visible, { moveToEnd = false } = {}) {
  const layout = normalizeHomeLayout(rawLayout);
  const items = layout.items.map((it) => ({ ...it }));
  const idx = items.findIndex((it) => it.id === id);
  if (idx < 0) return layout;
  const nextVisible = visible === undefined ? !items[idx].visible : Boolean(visible);
  items[idx].visible = nextVisible;
  if (nextVisible && moveToEnd) {
    const [picked] = items.splice(idx, 1);
    let lastVis = -1;
    for (let i = 0; i < items.length; i++) {
      if (items[i].visible) lastVis = i;
    }
    items.splice(lastVis + 1, 0, picked);
  }
  return {
    version: 2,
    preset: detectHomeLayoutPreset(items),
    items,
  };
}

export function setHomeLayoutSize(rawLayout, id, nextSize) {
  const meta = MODULE_BY_ID.get(id);
  if (!meta || !meta.allowedSizes.includes(nextSize)) return normalizeHomeLayout(rawLayout);
  const layout = normalizeHomeLayout(rawLayout);
  const items = layout.items.map((it) => (it.id === id ? { ...it, size: nextSize } : { ...it }));
  return {
    version: 2,
    preset: detectHomeLayoutPreset(items),
    items,
  };
}

export function reorderHomeLayoutItem(rawLayout, sourceId, targetId) {
  const layout = normalizeHomeLayout(rawLayout);
  if (!sourceId || !targetId || sourceId === targetId) return layout;
  const items = layout.items.map((it) => ({ ...it }));
  const srcIdx = items.findIndex((it) => it.id === sourceId);
  const dstIdx = items.findIndex((it) => it.id === targetId);
  if (srcIdx < 0 || dstIdx < 0 || srcIdx === dstIdx) return layout;
  const [moved] = items.splice(srcIdx, 1);
  items.splice(dstIdx, 0, moved);
  return {
    version: 2,
    preset: detectHomeLayoutPreset(items),
    items,
  };
}

export function moveHomeLayoutItemFlat(rawLayout, id, delta = -1, { visibleOnly = false } = {}) {
  const layout = normalizeHomeLayout(rawLayout);
  const items = layout.items.map((it) => ({ ...it }));
  const curIdx = items.findIndex((it) => it.id === id);
  if (curIdx < 0) return layout;
  const step = delta < 0 ? -1 : 1;
  if (!visibleOnly) {
    const targetIdx = curIdx + step;
    if (targetIdx < 0 || targetIdx >= items.length) return layout;
    const tmp = items[curIdx];
    items[curIdx] = items[targetIdx];
    items[targetIdx] = tmp;
  } else {
    const visIndices = [];
    for (let i = 0; i < items.length; i++) {
      if (items[i].visible) visIndices.push(i);
    }
    const pos = visIndices.indexOf(curIdx);
    const nextPos = pos + step;
    if (pos < 0 || nextPos < 0 || nextPos >= visIndices.length) return layout;
    const swapIdx = visIndices[nextPos];
    const tmp = items[curIdx];
    items[curIdx] = items[swapIdx];
    items[swapIdx] = tmp;
  }
  return {
    version: 2,
    preset: detectHomeLayoutPreset(items),
    items,
  };
}

export function getHomeLayoutFlatBounds(rawLayout, id, { visibleOnly = false } = {}) {
  const layout = normalizeHomeLayout(rawLayout);
  const list = visibleOnly ? layout.items.filter((it) => it.visible) : layout.items;
  const idx = list.findIndex((it) => it.id === id);
  return {
    index: idx,
    count: list.length,
    canMovePrev: idx > 0,
    canMoveNext: idx >= 0 && idx < list.length - 1,
  };
}
