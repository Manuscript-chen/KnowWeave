/* 纤细线稿多层旋轮线形变引擎 (Fine-Line Guilloché Morphing Engine)
 *
 * 视觉与动画设计：
 * - 多层繁复精细的纯线稿旋轮线（参考 23:7 / 19:6 / 25:8 / 17:5 / 21:8 密织花瓣几何）
 * - 零黑底填充、零粗黑描边：超细 0.7px–0.85px 线条，轻盈通透。
 * - 多动画平滑转化：静息时每隔数秒自动向下一个几何形态平滑扭转形变；
 *  展开圆形选择器、收起或切换页面时同样平滑形变过渡。
 */

export const GUIDE_STYLES = [
 {
  id: 'circle',
  label: '细线圆',
  sub: '默认纯细线同心圆环，轻盈克制，展开为同心圆形功能环',
  svg: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.35"><circle cx="10" cy="10" r="7.4"/><circle cx="10" cy="10" r="4.1" stroke-opacity="0.5"/><circle cx="10" cy="10" r="1.15" fill="currentColor" stroke="none"/></svg>`,
 },
 {
  id: 'compass',
  label: '星盘罗盘',
  sub: '四向菱形指针与方位框，干练清晰',
  svg: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><polygon points="10,2.4 12.6,10 10,17.6 7.4,10" fill="currentColor" fill-opacity="0.16"/><path d="M2.6 10h3M14.4 10h3"/><circle cx="10" cy="10" r="1.4" fill="currentColor" stroke="none"/></svg>`,
 },
 {
  id: 'prism',
  label: '晶格棱镜',
  sub: '六边形建筑线稿与锐利内三角',
  svg: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linejoin="round"><polygon points="10,2.5 16.5,6.2 16.5,13.8 10,17.5 3.5,13.8 3.5,6.2"/><polygon points="10,6.1 13.7,12.5 6.3,12.5" fill="currentColor" fill-opacity="0.14"/></svg>`,
 },
 {
  id: 'orbit',
  label: '双轨星环',
  sub: '倾斜行星轨道与卫星光点',
  svg: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.4"><ellipse cx="10" cy="10" rx="8" ry="3.2" transform="rotate(-28 10 10)"/><circle cx="10" cy="10" r="2.7" fill="currentColor" fill-opacity="0.18"/><circle cx="16.2" cy="6.8" r="1.4" fill="currentColor" stroke="none"/></svg>`,
 },
 {
  id: 'spiro',
  label: '密织旋轮',
  sub: '四叶编织几何结自动形变',
  svg: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.35"><path d="M10 3.2c2.4 0 3.4 2.2 0 6.8 3.4 4.6 2.4 6.8 0 6.8s-3.4-2.2 0-6.8c-3.4-4.6-2.4-6.8 0-6.8Z"/><path d="M3.2 10c0-2.4 2.2-3.4 6.8 0 4.6-3.4 6.8-2.4 6.8 0s-2.2 3.4-6.8 0c-4.6 3.4-6.8 2.4-6.8 0Z" stroke-opacity="0.72"/></svg>`,
 },
 {
  id: 'minimal',
  label: '极简流体',
  sub: '轻盈双波浪流体曲线，视觉最克制',
  svg: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"><path d="M3 8.2c2.2-2.8 4.8-2.8 7 0s4.8 2.8 7 0"/><path d="M3 13c2.2-2.8 4.8-2.8 7 0s4.8 2.8 7 0" stroke-opacity="0.58"/></svg>`,
 },
];

export const SPIRO_PRESETS = [
 { id: 'rosette_23_7', name: '廿三重密织莲', mode: 'hypo', R: 23, r: 7, d: 3.1, innerR: 19, innerr: 6, innerD: 2.2 },
 { id: 'crown_25_8', name: '廿五曜星环', mode: 'hypo', R: 25, r: 8, d: 3.5, innerR: 17, innerr: 5, innerD: 2.1 },
 { id: 'lattice_19_6', name: '十九叶网纹', mode: 'hypo', R: 19, r: 6, d: 2.6, innerR: 13, innerr: 4, innerD: 1.75 },
 { id: 'mandala_21_8', name: '廿一重蔓藤', mode: 'hypo', R: 21, r: 8, d: 3.3, innerR: 15, innerr: 4, innerD: 1.85 },
 { id: 'star_17_5', name: '十七旋星芒', mode: 'hypo', R: 17, r: 5, d: 2.35, innerR: 23, innerr: 7, innerD: 2.4 },
];

export const SPIRO_PALETTES = [
 { id: 'ink', name: '纤细线稿', primary: '#231D17', secondary: '#5F5447', accent: '#9A521E', rgb: [35, 29, 23] },
];

export function gcd(a, b) {
 let x = Math.max(1, Math.round(Math.abs(Number(a) || 1)));
 let y = Math.max(1, Math.round(Math.abs(Number(b) || 1)));
 while (y !== 0) {
  const t = x % y;
  x = y;
  y = t;
 }
 return x;
}

export function easeOutExpo(t) {
 const u = Math.max(0, Math.min(1, t));
 return u === 1 ? 1 : 1 - Math.pow(2, -10 * u);
}

export function easeInOutQuart(t) {
 const u = Math.max(0, Math.min(1, t));
 return u < 0.5 ? 8 * u * u * u * u : 1 - Math.pow(-2 * u + 2, 4) / 2;
}

export function easeOutQuint(t) {
 const u = Math.max(0, Math.min(1, t));
 return 1 - Math.pow(1 - u, 5);
}

function easeInOutSine(t) {
 const u = Math.max(0, Math.min(1, t));
 return -(Math.cos(Math.PI * u) - 1) / 2;
}

function shortestAngleDiff(a, b) {
 let diff = ((a - b + Math.PI) % (Math.PI * 2)) - Math.PI;
 if (diff < -Math.PI) diff += Math.PI * 2;
 return diff;
}

function evalHypoPoint(R, r, d, radiusScale, uNorm, rot) {
 const g = gcd(R, r);
 const turns = Math.min(14, Math.max(1, r / g));
 const t = uNorm * Math.PI * 2 * turns;
 const baseCore = Math.max(1, R - r);
 const k = baseCore / r;
 const norm = baseCore + d;
 const A = radiusScale * (baseCore / norm);
 const B = radiusScale * (d / norm);
 const theta = t + rot;
 return [
  A * Math.cos(theta) + B * Math.cos(k * t - rot),
  A * Math.sin(theta) - B * Math.sin(k * t - rot),
 ];
}

export class SpiroOrganismEngine {
 constructor(canvas, options = {}) {
  this.canvas = canvas;
  this.ctx = canvas.getContext('2d');
  this.embedded = Boolean(options.embedded);
  this.localized = Boolean(options.localized);

  this.onStateChange = options.onStateChange || null;
  this.onHoverChange = options.onHoverChange || null;
  this.onSweepStart = options.onSweepStart || null;
  this.onSweepComplete = options.onSweepComplete || null;
  this.onConvergeComplete = options.onConvergeComplete || null;

  this.params = {
   size: 72,
   speed: 8,
   strokeWidth: 0.72,
   visualStyle: 'circle', // circle | compass | prism | orbit | spiro | minimal
   ...(options.initialParams || {}),
  };

  this.formIdx = 0;
  this.nextFormIdx = 1;
  this.formBlend = 0; // 0 -> 1 平滑变形进度
  this.isAutoMorphing = false;
  this.morphStart = performance.now();
  this.lastAutoCycle = performance.now();

  this.center = { x: 200, y: 200 };
  this.targetCenter = { x: 200, y: 200 };
  this.nodes = [];

  // 状态机：idle | unfolding | expanded | collapsing | morphing_switch
  this.state = 'idle';
  this.stateStart = performance.now();
  this.stateDuration = 0;

  this.rotRad = 0;
  this.breathPhase = 0;
  this.spinMult = 1;

  this.pointerLocal = { x: 9999, y: 9999, inside: false };
  this.hoveredIdx = -1;
  this._pendingNode = null;

  this._raf = 0;
  this._lastNow = performance.now();
 }

 setCenter(x, y, immediate = false) {
  this.targetCenter.x = x;
  this.targetCenter.y = y;
  if (immediate) {
   this.center.x = x;
   this.center.y = y;
  }
 }

 setNodes(nodes = []) {
  this.nodes = nodes.map((n) => ({
   id: n.id,
   label: n.label || '',
   sublabel: n.sublabel || '',
  }));
 }

 updateParams(patch = {}) {
  Object.assign(this.params, patch);
 }

 getOrbitRadius() {
  if (this.embedded) {
   const minDim = Math.min(this.canvas.clientWidth || 292, this.canvas.clientHeight || 260);
   return Math.max(54, Math.min(72, Math.round(minDim * 0.255)));
  }
  const vw = window.innerWidth || 1280;
  const vh = window.visualViewport?.height || window.innerHeight || 780;
  if (vw <= 860) {
   if (vh < 460) return Math.max(58, Math.min(74, Math.round((vh - 110) * 0.34)));
   if (vw <= 420) return 84;
   if (vw <= 520) return 88;
   return 92;
  }
  return 110;
 }

 _setState(next, durationMs = 0) {
  this.state = next;
  this.stateStart = performance.now();
  this.stateDuration = durationMs;
  this.onStateChange?.(next);
  this.wake?.();
 }

 // 关闭档 / 系统「减少动态效果」：画布状态立即到位，不播展开 / 收拢过程
 _isReducedMotion() {
  const ds = document.documentElement.dataset;
  return (
   ds.safeMode === '1' ||
   ds.uiMotion === '0' ||
   ds.animExpressive === '0' ||
   Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
  );
 }

 // 手机功能球：展开时只画一条细线轨道，不叠加涟漪环和加速旋转，把焦点留给按钮弹出
 _isCalmDial() {
  if (!this.localized) return false;
  if (this._isReducedMotion()) return true;
  const motion = Number(document.documentElement.dataset.motion ?? 2);
  return (window.innerWidth || 1280) <= 860 || motion === 1;
 }

 triggerMorphToNext(now = performance.now()) {
  if (this.isAutoMorphing) return;
  this.nextFormIdx = (this.formIdx + 1) % SPIRO_PRESETS.length;
  this.isAutoMorphing = true;
  this.morphStart = now;
  this.formBlend = 0;
 }

 triggerPrimaryInteract() {
  if (this.state === 'idle' || this.state === 'morphing_switch' || this.state === 'folding') {
   this.hoveredIdx = -1;
   this._setState('unfolding', this._isReducedMotion() ? 0 : 300);
  } else if (this.state === 'expanded' || this.state === 'unfolding') {
   this.collapseToIdle();
  }
 }

 collapseToIdle() {
  if (this.state === 'expanded' || this.state === 'unfolding') {
   this.hoveredIdx = -1;
   this.triggerMorphToNext();
   this._setState('collapsing', this._isReducedMotion() ? 120 : 200);
  }
 }

 selectNode(idx) {
  if (idx < 0 || idx >= this.nodes.length) return;
  if (this.state !== 'expanded' && this.state !== 'unfolding') return;
  const node = this.nodes[idx];
  this._pendingNode = node;
  this.hoveredIdx = -1;
  this.triggerMorphToNext();
  this.onSweepStart?.(node, this.getOrbitRadius(), this.getOrbitRadius(), false);
  this._setState('morphing_switch', this._isReducedMotion() ? 0 : 480);
 }

 pulsePageMorph() {
  if (this.state === 'idle') {
   this._pendingNode = null;
   this.triggerMorphToNext();
   this._setState('morphing_switch', 480);
  }
 }

 _getChoiceAngle(k, kCount) {
  return -Math.PI / 2 + (k / Math.max(1, kCount)) * Math.PI * 2;
 }

 updatePointer(lx, ly, inside = true) {
  this.pointerLocal = { x: lx, y: ly, inside };
  if (this.state !== 'expanded') {
   if (this.hoveredIdx !== -1) {
    this.hoveredIdx = -1;
    this.onHoverChange?.(-1);
   }
   return -1;
  }

  const ringR = this.getOrbitRadius();
  const kCount = this.nodes.length;
  let hit = -1;
  let best = 38;

  for (let k = 0; k < kCount; k++) {
   const ang = this._getChoiceAngle(k, kCount);
   const nx = Math.cos(ang) * ringR;
   const ny = Math.sin(ang) * ringR;
   const dist = Math.hypot(lx - nx, ly - ny);
   if (dist < best) {
    best = dist;
    hit = k;
   }
  }

  if (hit !== this.hoveredIdx) {
   this.hoveredIdx = hit;
   this.onHoverChange?.(hit);
  }
  return hit;
 }

 hitTestClick(lx, ly) {
  const dist = Math.hypot(lx, ly);
  if (this.state === 'idle') {
   return dist <= this.params.size * 0.62 + 10 ? { type: 'core' } : null;
  }
  if (this.state === 'expanded') {
   const idx = this.updatePointer(lx, ly, true);
   if (idx >= 0) return { type: 'node', index: idx, node: this.nodes[idx] };
   if (dist <= 30) return { type: 'core' };
   return { type: 'outside' };
  }
  return null;
 }

 _isHostHidden() {
  if (!this.canvas?.isConnected || document.hidden) return true;
  if (this.embedded) {
   const hostLayer = this.canvas.closest('.home-layer');
   const hostView = this.canvas.closest('.view');
   if ((hostLayer && !hostLayer.classList.contains('active')) || (hostView && !hostView.classList.contains('active'))) {
    return true;
   }
  } else {
   const floatRoot = this.canvas.closest('.spiro-float-root');
   if (floatRoot && floatRoot.classList.contains('is-hidden')) {
    return true;
   }
  }
  return false;
 }

 wake() {
  if (!this._tickFn || this._raf || this._isHostHidden()) return;
  this._lastNow = performance.now();
  this._raf = requestAnimationFrame(this._tickFn);
 }

 start() {
  cancelAnimationFrame(this._raf);
  this._raf = 0;
  this._lastNow = performance.now();
  this._lastPaintNow = 0;
  this._colorCacheAt = 0;
  this._cachedColors = null;
  this._cachedW = 0;
  this._cachedH = 0;
  this._dirtyBox = null;
  if (!this._resizeBound) {
   this._resizeBound = () => {
    this._cachedW = 0;
    this._cachedH = 0;
    this.wake();
   };
   window.addEventListener('resize', this._resizeBound, { passive: true });
  }
  if (!this._visBound) {
   this._visBound = () => this.wake();
   document.addEventListener('visibilitychange', this._visBound);
  }
  if (!this._hostMo && typeof MutationObserver === 'function') {
   this._hostMo = new MutationObserver(() => this.wake());
   const floatRoot = this.canvas.closest('.spiro-float-root');
   const hostLayer = this.canvas.closest('.home-layer');
   const hostView = this.canvas.closest('.view');
   if (floatRoot) this._hostMo.observe(floatRoot, { attributes: true, attributeFilter: ['class'] });
   if (hostLayer) this._hostMo.observe(hostLayer, { attributes: true, attributeFilter: ['class'] });
   if (hostView) this._hostMo.observe(hostView, { attributes: true, attributeFilter: ['class'] });
   this._hostMo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ui-motion', 'data-safe-mode'] });
  }
  const tick = (now) => {
   this._raf = 0;
   if (!this.canvas.isConnected) {
    this.stop();
    return;
   }
   if (this._isHostHidden()) {
    return;
   }

   const isMob = (window.innerWidth || 1280) <= 860;
   const reduced = this._isReducedMotion();
   const isSteadyIdle =
    this.state === 'idle' &&
    !this.isAutoMorphing &&
    !this.pointerLocal.inside &&
    (this.localized || Math.hypot(this.targetCenter.x - this.center.x, this.targetCenter.y - this.center.y) < 0.5);
   const minIdleGap = isMob ? 54 : 36;
   if (!reduced && isSteadyIdle && now - this._lastPaintNow < minIdleGap) {
    this._raf = requestAnimationFrame(tick);
    return;
   }
   this._lastPaintNow = now;
   const dt = Math.min(0.06, Math.max(0.001, (now - this._lastNow) / 1000));
   this._lastNow = now;
   this._step(now, dt);
   this._render(now);
   // 减少动态效果且处于平稳静息态时绘完单帧即休眠，彻底零后台空转
   if (reduced && isSteadyIdle) {
    return;
   }
   this._raf = requestAnimationFrame(tick);
  };
  this._tickFn = tick;
  this.wake();
 }

 stop() {
  cancelAnimationFrame(this._raf);
  this._raf = 0;
  this._tickFn = null;
  if (this._resizeBound) {
   window.removeEventListener('resize', this._resizeBound);
   this._resizeBound = null;
  }
  if (this._visBound) {
   document.removeEventListener('visibilitychange', this._visBound);
   this._visBound = null;
  }
  if (this._hostMo) {
   this._hostMo.disconnect();
   this._hostMo = null;
  }
 }

 _step(now, dt) {
  const reduced = this._isReducedMotion();
  const baseRad = ((Number(this.params.speed) || 8) * Math.PI) / 180;
  const elapsed = now - this.stateStart;
  const p = this.stateDuration > 0 ? Math.min(1, elapsed / this.stateDuration) : 1;

  const lerp = reduced ? 1 : Math.min(1, dt * 13);
  this.center.x += (this.targetCenter.x - this.center.x) * lerp;
  this.center.y += (this.targetCenter.y - this.center.y) * lerp;

  // 静息态自动周期形变（约每 7.5 秒平滑变换一种密织几何形态）
  if (!reduced && this.state === 'idle') {
   if (!this.isAutoMorphing && now - this.lastAutoCycle > 7200) {
    this.triggerMorphToNext(now);
   }
  }
  if (this.isAutoMorphing) {
   const mp = Math.min(1, (now - this.morphStart) / 2200);
   this.formBlend = easeInOutSine(mp);
   if (mp >= 1) {
    this.formIdx = this.nextFormIdx;
    this.formBlend = 0;
    this.isAutoMorphing = false;
    this.lastAutoCycle = now;
   }
  }

  if (this.state === 'unfolding') {
   this.spinMult = this._isCalmDial() ? 1 : 1 + Math.sin(p * Math.PI) * 3.0;
   if (p >= 1) {
    this.spinMult = 0.35;
    this._setState('expanded', 0);
   }
  } else if (this.state === 'expanded') {
   this.spinMult += (0.28 - this.spinMult) * Math.min(1, dt * 6);
  } else if (this.state === 'collapsing') {
   this.spinMult = this._isCalmDial() ? 1 : 1 + Math.sin(p * Math.PI) * 2.5;
   if (p >= 1) {
    this.spinMult = 1;
    this._setState('idle', 0);
   }
  } else if (this.state === 'morphing_switch') {
   this.spinMult = 3.2 - 2.0 * easeOutQuint(p);
   if (p >= 1) {
    this.spinMult = 1;
    const picked = this._pendingNode;
    this._pendingNode = null;
    this._setState('idle', 0);
    this.onSweepComplete?.(picked, false);
    this.onConvergeComplete?.(picked);
   }
  } else {
   const near =
    this.pointerLocal.inside &&
    Math.hypot(this.pointerLocal.x, this.pointerLocal.y) < this.params.size * 0.72;
   const target = near ? 1.65 : 1.0;
   this.spinMult += (target - this.spinMult) * Math.min(1, dt * 5);
  }

  if (!reduced) {
   this.rotRad = (this.rotRad + baseRad * this.spinMult * dt) % (Math.PI * 2);
   this.breathPhase += dt * 1.25;
  }
 }

 _themeStrokeColors(now = 0) {
  const root = document.documentElement;
  const themeKey = `${root.dataset.theme || ''}|${root.dataset.palette || ''}|${root.style.getPropertyValue('--accent') || ''}`;
  if (this._cachedColors && this._cachedThemeKey === themeKey && now - (this._colorCacheAt || 0) < 1500) {
   return this._cachedColors;
  }
  const isDark = root.dataset.theme === 'dark';
  const cs = getComputedStyle(root);
  const accent = cs.getPropertyValue('--accent').trim() || '#9A521E';
  const ink = cs.getPropertyValue('--ink').trim() || (isDark ? '#ECEFF6' : '#151519');
  const bgElev = cs.getPropertyValue('--bg-elev').trim() || (isDark ? '#191D27' : '#FFFFFF');
  this._cachedThemeKey = themeKey;
  this._colorCacheAt = now;
  this._cachedColors = !isDark
   ? {
     outer: 'rgba(18, 20, 26, 0.78)',
     inner: 'rgba(18, 20, 26, 0.44)',
     guide: 'rgba(18, 20, 26, 0.22)',
     accent,
     ink,
     bgElev,
    }
   : {
     outer: 'rgba(244, 246, 255, 0.80)',
     inner: 'rgba(220, 226, 248, 0.46)',
     guide: 'rgba(220, 226, 248, 0.22)',
     accent,
     ink,
     bgElev,
    };
  return this._cachedColors;
 }

 _render(now) {
  const cv = this.canvas;
  const ctx = this.ctx;
  if (!this._cachedW || !this._cachedH) {
   this._cachedW = cv.clientWidth || window.innerWidth || 360;
   this._cachedH = cv.clientHeight || window.innerHeight || 360;
  }
  const w = this._cachedW;
  const h = this._cachedH;
  if (this.embedded || this.localized) {
   this.center.x = w * 0.5;
   this.center.y = h * 0.5;
   this.targetCenter.x = w * 0.5;
   this.targetCenter.y = h * 0.5;
  }
  const isMob = (window.innerWidth || 1280) <= 860;
  const dpr = Math.min(window.devicePixelRatio || 1, isMob ? 1.4 : 1.65);
  const targetPw = Math.round(w * dpr);
  const targetPh = Math.round(h * dpr);
  let fullCleared = false;
  if (cv.width !== targetPw || cv.height !== targetPh) {
   cv.width = targetPw;
   cv.height = targetPh;
   fullCleared = true;
  }

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (!fullCleared) {
   if (this._dirtyBox) {
    const b = this._dirtyBox;
    ctx.clearRect(b.x, b.y, b.w, b.h);
   } else {
    ctx.clearRect(0, 0, w, h);
   }
  }

  const colors = this._themeStrokeColors(now);
  const baseR = this.params.size * 0.5;
  const ringR = this.getOrbitRadius();
  const clearPad = Math.max(baseR + 36, ringR + 82);
  this._dirtyBox = {
   x: Math.max(0, Math.floor(this.center.x - clearPad)),
   y: Math.max(0, Math.floor(this.center.y - clearPad)),
   w: Math.ceil(clearPad * 2),
   h: Math.ceil(clearPad * 2),
  };
  const lw = Number(this.params.strokeWidth) || 0.72;

  ctx.save();
  ctx.translate(this.center.x, this.center.y);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  const elapsed = now - this.stateStart;
  const rawP = this.stateDuration > 0 ? Math.min(1, elapsed / this.stateDuration) : 1;

  let unfoldU = 0;
  let targetCircleR = ringR;

  if (this.state === 'idle') {
   unfoldU = 0;
  } else if (this.state === 'unfolding') {
   unfoldU = easeOutExpo(rawP);
  } else if (this.state === 'expanded') {
   unfoldU = 1;
  } else if (this.state === 'collapsing') {
   unfoldU = 1 - easeInOutQuart(rawP);
  } else if (this.state === 'morphing_switch') {
   unfoldU = Math.sin(rawP * Math.PI) * 0.62;
   targetCircleR = baseR * (1.15 + 0.65 * Math.sin(rawP * Math.PI));
  }

  const formA = SPIRO_PRESETS[this.formIdx] || SPIRO_PRESETS[0];
  const formB = SPIRO_PRESETS[this.nextFormIdx] || SPIRO_PRESETS[0];
  const blend = this.isAutoMorphing ? this.formBlend : 0;
  const breathMod = 1 + 0.025 * Math.sin(this.breathPhase);

  const vStyle = this.params.visualStyle || 'circle';
  if (vStyle === 'circle' || (vStyle !== 'spiro' && unfoldU < 0.85)) {
   this._drawAlternativeCoreStyle(ctx, vStyle, baseR * breathMod, targetCircleR, unfoldU, this.rotRad, colors, lw);
  } else {
   // 1) 外层密织旋轮花盘（多圈交织、细线轻盈通透）
   this._strokeMorphedRosette(
    ctx,
    formA,
    formB,
    blend,
    false,
    baseR * breathMod,
    targetCircleR,
    unfoldU,
    this.rotRad,
    colors.outer,
    lw,
    unfoldU > 0.45 && this.state === 'expanded' && this.hoveredIdx >= 0
     ? this._getChoiceAngle(this.hoveredIdx, this.nodes.length)
     : null
   );

   // 2) 内层逆向交织细丝花蕊
   this._strokeMorphedRosette(
    ctx,
    formA,
    formB,
    blend,
    true,
    baseR * 0.58 * breathMod,
    Math.max(18, targetCircleR - 14),
    unfoldU,
    -this.rotRad * 0.72,
    colors.inner,
    lw * 0.85,
    null
   );
  }

  // 3) 展开圆形菜单或切换页面时的极细同心谐波外环（呼应多层扭索几何动画）
  if (unfoldU > 0.12 && (this.state === 'unfolding' || this.state === 'expanded' || this.state === 'collapsing' || this.state === 'morphing_switch')) {
   ctx.save();
   ctx.strokeStyle = colors.guide;
   ctx.globalAlpha = 0.52 * unfoldU;
   ctx.lineWidth = 0.68;
   ctx.setLineDash([2, 5]);
   ctx.beginPath();
   ctx.arc(0, 0, ringR + 12, 0, Math.PI * 2);
   ctx.stroke();
   ctx.setLineDash([]);
   if (rawP < 0.92 && !this._isCalmDial() && !this._isReducedMotion() && (this.state === 'unfolding' || this.state === 'morphing_switch')) {
    ctx.globalAlpha = (1 - rawP) * 0.42;
    ctx.strokeStyle = colors.accent;
    ctx.lineWidth = 0.75;
    ctx.beginPath();
    ctx.arc(0, 0, ringR * (0.45 + rawP * 0.95), 0, Math.PI * 2);
    ctx.stroke();
   }
   ctx.restore();
  }

  // 4) 中心极小留白圆孔（参考图中心干净留白孔；展开态内部显示细线关闭叉）
  ctx.save();
  ctx.strokeStyle = colors.outer;
  ctx.lineWidth = 0.85;
  ctx.globalAlpha = 0.72;
  ctx.beginPath();
  ctx.arc(0, 0, unfoldU > 0.5 ? 11 : 2.6, 0, Math.PI * 2);
  ctx.stroke();
  if (unfoldU > 0.5) {
   ctx.beginPath();
   ctx.moveTo(-3.4, -3.4);
   ctx.lineTo(3.4, 3.4);
   ctx.moveTo(3.4, -3.4);
   ctx.lineTo(-3.4, 3.4);
   ctx.stroke();
  }
  ctx.restore();

  if (this.embedded && unfoldU > 0.45 && (this.state === 'unfolding' || this.state === 'expanded' || this.state === 'collapsing')) {
   this._drawEmbeddedChoices(ctx, ringR, Math.min(1, (unfoldU - 0.45) / 0.45), colors);
  }

  ctx.restore();
 }

 _drawAlternativeCoreStyle(ctx, style, r, targetCircleR, unfoldU, rot, colors, lw) {
  const rad = r * (1 - unfoldU) + targetCircleR * unfoldU;
  ctx.save();
  if (style === 'circle') {
   // 默认细线圆：纯细线同心双环 + 极轻盈缓慢流转的主题弧，展开时平滑扩为同心功能轨道环
   const outerR = unfoldU > 0.05 ? rad : rad * 0.92;
   ctx.strokeStyle = colors.outer;
   ctx.lineWidth = lw * (unfoldU > 0.4 ? 1.05 : 1.25);
   ctx.globalAlpha = unfoldU > 0.4 ? 0.56 : 0.84;
   ctx.beginPath();
   ctx.arc(0, 0, outerR, 0, Math.PI * 2);
   ctx.stroke();

   ctx.strokeStyle = colors.inner;
   ctx.lineWidth = lw * 0.9;
   ctx.globalAlpha = unfoldU > 0.4 ? 0.28 : 0.44;
   ctx.beginPath();
   ctx.arc(0, 0, outerR * (unfoldU > 0.4 ? 0.64 : 0.56), 0, Math.PI * 2);
   ctx.stroke();

   ctx.strokeStyle = colors.accent;
   ctx.lineWidth = lw * 1.45;
   ctx.globalAlpha = unfoldU > 0.4 ? 0.62 : 0.72;
   ctx.beginPath();
   ctx.arc(0, 0, outerR, rot * 0.5, rot * 0.5 + Math.PI * 0.42);
   ctx.stroke();
  } else if (style === 'compass') {
   ctx.strokeStyle = colors.outer;
   ctx.lineWidth = lw * 1.1;
   ctx.globalAlpha = 0.86;
   ctx.beginPath();
   ctx.arc(0, 0, rad * 0.92, 0, Math.PI * 2);
   ctx.stroke();
   ctx.setLineDash([2, 3.5]);
   ctx.strokeStyle = colors.inner;
   ctx.beginPath();
   ctx.arc(0, 0, rad * 0.64, 0, Math.PI * 2);
   ctx.stroke();
   ctx.setLineDash([]);
   for (let i = 0; i < 8; i++) {
    const a = rot * 0.5 + (i * Math.PI) / 4;
    const inner = i % 2 === 0 ? rad * 0.24 : rad * 0.52;
    const outer = i % 2 === 0 ? rad * 0.96 : rad * 0.78;
    ctx.beginPath();
    ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
    ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
    ctx.strokeStyle = i % 2 === 0 ? colors.accent : colors.outer;
    ctx.stroke();
   }
  } else if (style === 'prism') {
   const drawPoly = (sides, pr, aOff, col, alpha) => {
    ctx.beginPath();
    for (let i = 0; i <= sides; i++) {
     const a = aOff + (i / sides) * Math.PI * 2;
     const px = Math.cos(a) * pr;
     const py = Math.sin(a) * pr;
     if (i === 0) ctx.moveTo(px, py);
     else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = col;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = lw * 1.15;
    ctx.stroke();
   };
   drawPoly(6, rad * 0.92, rot * 0.45, colors.outer, 0.85);
   drawPoly(6, rad * 0.68, -rot * 0.6 + Math.PI / 6, colors.accent, 0.75);
   drawPoly(3, rad * 0.46, rot * 0.8, colors.inner, 0.65);
  } else if (style === 'orbit') {
   // orbit: 交错倾角双椭圆星轨与运行卫星点
   ctx.lineWidth = lw * 1.15;
   const drawOrbit = (tilt, col, alpha, satAngle) => {
    ctx.save();
    ctx.rotate(tilt);
    ctx.strokeStyle = col;
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.ellipse(0, 0, rad * 0.94, rad * 0.42, 0, 0, Math.PI * 2);
    ctx.stroke();
    const sx = Math.cos(satAngle) * rad * 0.94;
    const sy = Math.sin(satAngle) * rad * 0.42;
    ctx.beginPath();
    ctx.arc(sx, sy, 2.2, 0, Math.PI * 2);
    ctx.fillStyle = col;
    ctx.fill();
    ctx.restore();
   };
   drawOrbit(-0.58 + rot * 0.12, colors.outer, 0.85, rot * 1.45);
   drawOrbit(0.58 - rot * 0.1, colors.accent, 0.78, -rot * 1.85 + Math.PI);
   ctx.strokeStyle = colors.inner;
   ctx.globalAlpha = 0.4;
   ctx.lineWidth = lw * 0.9;
   ctx.beginPath();
   ctx.arc(0, 0, rad * 0.28, 0, Math.PI * 2);
   ctx.stroke();
  } else {
   // minimal: 极简流体双轨微光环
   ctx.strokeStyle = colors.outer;
   ctx.lineWidth = lw * 1.35;
   ctx.globalAlpha = 0.82;
   ctx.beginPath();
   ctx.arc(0, 0, rad * 0.84, rot, rot + Math.PI * 1.55);
   ctx.stroke();
   ctx.strokeStyle = colors.accent;
   ctx.beginPath();
   ctx.arc(0, 0, rad * 0.56, -rot * 1.2, -rot * 1.2 + Math.PI * 1.35);
   ctx.stroke();
  }
  ctx.restore();
 }

 _strokeMorphedRosette(ctx, fA, fB, blend, isInner, radiusScale, circleR, unfoldU, rot, strokeStyle, lineWidth, rippleAng) {
  const Ra = isInner ? fA.innerR : fA.R;
  const ra = isInner ? fA.innerr : fA.r;
  const da = isInner ? fA.innerD : fA.d;
  const Rb = isInner ? fB.innerR : fB.R;
  const rb = isInner ? fB.innerr : fB.r;
  const db = isInner ? fB.innerD : fB.d;

  const isMob = (window.innerWidth || 1280) <= 860;
  const samples = unfoldU > 0.96 ? 140 : isMob ? 340 : 780;
  const uCircleScale = Math.pow(Math.max(0, 1 - unfoldU), 1.35);

  ctx.save();
  ctx.strokeStyle = strokeStyle;
  ctx.lineWidth = lineWidth;
  ctx.globalAlpha = unfoldU > 0.72 ? 1 - (unfoldU - 0.72) * 1.15 : 1;

  ctx.beginPath();
  for (let i = 0; i <= samples; i++) {
   const u = i / samples;
   let [px, py] = evalHypoPoint(Ra, ra, da, radiusScale, u, rot);
   if (blend > 0.001) {
    const [bx, by] = evalHypoPoint(Rb, rb, db, radiusScale, u, rot + blend * 0.45);
    px = px * (1 - blend) + bx * blend;
    py = py * (1 - blend) + by * blend;
   }

   if (unfoldU > 0.001) {
    const ang = u * Math.PI * 2 + rot;
    let rr = circleR;
    if (rippleAng !== null) {
     const diff = shortestAngleDiff(ang, rippleAng);
     rr += 5 * Math.exp(-(diff * diff) / 0.09) * unfoldU;
    }
    const cx = rr * Math.cos(ang);
    const cy = rr * Math.sin(ang);
    px = px * uCircleScale + cx * unfoldU;
    py = py * uCircleScale + cy * unfoldU;
   }

   if (i === 0) ctx.moveTo(px, py);
   else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.stroke();
  ctx.restore();
 }

 _drawEmbeddedChoices(ctx, ringR, alpha, colors) {
  const kCount = this.nodes.length;
  if (!kCount) return;
  const ink = colors.ink || '#151519';
  const bg = colors.bgElev || '#FFFFFF';
  const halfW = (this._cachedW || this.canvas.clientWidth || 292) * 0.5;
  const halfH = (this._cachedH || this.canvas.clientHeight || 260) * 0.5;

  for (let k = 0; k < kCount; k++) {
   const nd = this.nodes[k];
   const ang = this._getChoiceAngle(k, kCount);
   const isHover = this.state === 'expanded' && this.hoveredIdx === k;
   const cosA = Math.cos(ang);
   const sinA = Math.sin(ang);
   const px = cosA * ringR;
   const py = sinA * ringR;

   ctx.save();
   ctx.globalAlpha = alpha;
   ctx.beginPath();
   ctx.arc(px, py, isHover ? 4.2 : 2.8, 0, Math.PI * 2);
   ctx.fillStyle = bg;
   ctx.fill();
   ctx.lineWidth = isHover ? 1.4 : 0.9;
   ctx.strokeStyle = isHover ? colors.accent : colors.outer;
   ctx.stroke();

   ctx.font = `${isHover ? '600 12px' : '500 11.5px'} Inter, "PingFang SC", sans-serif`;
   const textW = ctx.measureText(nd.label).width;
   const align = Math.abs(cosA) < 0.28 ? 'center' : cosA > 0 ? 'left' : 'right';
   ctx.textAlign = align;
   ctx.textBaseline = 'middle';

   let lx = cosA * (ringR + 13);
   let ly = sinA * (ringR + 15);
   // 严格边界夹紧保护，彻底杜绝任何方向文字在画布边缘被裁切
   const safePadX = 6;
   const safePadY = 12;
   if (align === 'left' && lx + textW > halfW - safePadX) {
    lx = halfW - safePadX - textW;
   } else if (align === 'right' && lx - textW < -halfW + safePadX) {
    lx = -halfW + safePadX + textW;
   } else if (align === 'center') {
    lx = Math.max(-halfW + safePadX + textW / 2, Math.min(halfW - safePadX - textW / 2, lx));
   }
   ly = Math.max(-halfH + safePadY, Math.min(halfH - safePadY, ly));

   ctx.lineWidth = 3.2;
   ctx.strokeStyle = bg;
   ctx.strokeText(nd.label, lx, ly);
   ctx.fillStyle = isHover ? colors.accent : ink;
   ctx.fillText(nd.label, lx, ly);
   ctx.restore();
  }
 }
}
