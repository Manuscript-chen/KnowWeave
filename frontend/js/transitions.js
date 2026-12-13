/* 知络 KnowWeave · 几何化圆 · 圆反演扩散与弹性伸缩转场引擎
 * 动画三拍节奏（与深浅色主题圆反演同源，纯 GPU 60fps 合成）：
 * 1) 图形化圆：点击起点处的细线几何花瓣轮廓快速收拢化为纯净正圆；
 * 2) 向外扩展：以该正圆为圆心，像深/浅色切换一样向外圆形扩散揭示新界面，细线圆环同步向外舒展；
 * 3) 伸缩回落：新界面揭示到位时做轻盈的微幅弹性回缩定格，起点回声圆环同步向内收敛归位。
 */

const N_PTS = 72;
const EASE_OUT = 'cubic-bezier(0.22, 1, 0.36, 1)';
const EASE_SPRING = 'cubic-bezier(0.16, 1, 0.3, 1)';

function buildPolarPath(radiusFn, scale = 24) {
 let d = '';
 for (let i = 0; i < N_PTS; i++) {
  const theta = -Math.PI / 2 + (i / N_PTS) * Math.PI * 2;
  const r = radiusFn(theta) * scale;
  const x = (Math.cos(theta) * r).toFixed(2);
  const y = (Math.sin(theta) * r).toFixed(2);
  d += i === 0 ? `M${x},${y}` : `L${x},${y}`;
 }
 return d + 'Z';
}

const SHAPE_ROSETTE_D = buildPolarPath((t) => 1 + 0.24 * Math.cos(6 * t) + 0.08 * Math.cos(12 * t), 24);
const SHAPE_CIRCLE_D = buildPolarPath(() => 1, 18);

export function prefersReducedMotion() {
 const m = Number(document.documentElement.dataset.motion ?? 2);
 if (m === 0) return true;
 return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
}

export function getOriginFromEvent(evOrEl) {
 const vw = window.innerWidth || 390;
 const vh = window.innerHeight || 844;
 if (!evOrEl) return { x: vw / 2, y: vh / 2 };
 if (typeof evOrEl.clientX === 'number' && (evOrEl.clientX !== 0 || evOrEl.clientY !== 0)) {
  return { x: evOrEl.clientX, y: evOrEl.clientY };
 }
 const el = evOrEl.currentTarget || evOrEl.target || (evOrEl.getBoundingClientRect ? evOrEl : null);
 if (el && el.getBoundingClientRect) {
  const r = el.getBoundingClientRect();
  if (r.width || r.height) {
   return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }
 }
 return { x: vw / 2, y: vh / 2 };
}

let portalEl = null;
let activeToken = 0;
let activeVT = null;
let cleanupTimer = 0;

function ensureCirclePortal() {
 if (portalEl && portalEl.isConnected) return portalEl;
 document.getElementById('kwMorphPortal')?.remove();
 portalEl = document.createElement('div');
 portalEl.id = 'kwMorphPortal';
 portalEl.className = 'kw-morph-portal hidden';
 portalEl.setAttribute('aria-hidden', 'true');
 portalEl.innerHTML = `
  <div class="kw-circle-anchor" id="kwCircleAnchor">
   <svg class="kw-circle-morph-svg" viewBox="-60 -60 120 120">
    <path class="kw-morph-to-circle" d="${SHAPE_ROSETTE_D}" fill="none" stroke-width="1.35"/>
    <circle class="kw-morph-target-circle" cx="0" cy="0" r="18" fill="none" stroke-width="1.35"/>
   </svg>
   <div class="kw-wave-ring" id="kwWaveRing"></div>
   <div class="kw-rebound-ring" id="kwReboundRing"></div>
  </div>
 `;
 document.body.appendChild(portalEl);
 return portalEl;
}

export async function runMorphTransition({
 originX,
 originY,
 outgoingEl = null,
 incomingEl = null,
 useViewTransition = true,
 onCommit,
}) {
 const token = ++activeToken;
 clearTimeout(cleanupTimer);
 if (activeVT) {
  try { activeVT.skipTransition(); } catch {}
  activeVT = null;
 }
 const root = document.documentElement;
 root.classList.remove('view-switching');

 const vw = window.innerWidth || 390;
 const vh = window.innerHeight || 844;
 const ox = Number.isFinite(originX) ? originX : vw / 2;
 const oy = Number.isFinite(originY) ? originY : vh / 2;

 if (prefersReducedMotion()) {
  await onCommit?.();
  if (incomingEl) {
   incomingEl.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 140, easing: 'ease-out' });
  }
  return;
 }

 const motion = Number(root.dataset.motion ?? 2);
 const morphToCircleMs = motion === 1 ? 70 : 95;
 const expandMs = motion === 1 ? 300 : 410;
 const reboundMs = motion === 1 ? 220 : 300;
 const maxR = Math.hypot(Math.max(ox, vw - ox), Math.max(oy, vh - oy)) + 24;

 const portal = ensureCirclePortal();
 const anchor = portal.querySelector('#kwCircleAnchor');
 const morphSvg = portal.querySelector('.kw-circle-morph-svg');
 const petalPath = portal.querySelector('.kw-morph-to-circle');
 const pureCircle = portal.querySelector('.kw-morph-target-circle');
 const waveRing = portal.querySelector('#kwWaveRing');
 const reboundRing = portal.querySelector('#kwReboundRing');

 anchor.style.left = `${Math.round(ox)}px`;
 anchor.style.top = `${Math.round(oy)}px`;
 portal.classList.remove('hidden');

 // 第 1 拍：几何图形收拢化为正圆（图形 → 圆）
 petalPath.setAttribute('d', SHAPE_ROSETTE_D);
 waveRing.style.opacity = '0';
 reboundRing.style.opacity = '0';
 morphSvg.style.opacity = '1';

 const morphAnim = morphSvg.animate(
  [
   { transform: 'scale(1.18) rotate(-22deg)', opacity: 0.85 },
   { transform: 'scale(0.86) rotate(0deg)', opacity: 1 },
  ],
  { duration: morphToCircleMs, easing: EASE_OUT, fill: 'forwards' }
 );
 petalPath.animate([{ opacity: 0.95 }, { opacity: 0 }], {
  duration: morphToCircleMs,
  easing: 'ease-out',
  fill: 'forwards',
 });
 pureCircle.animate(
  [
   { opacity: 0.15, transform: 'scale(1.22)' },
   { opacity: 1, transform: 'scale(1)' },
  ],
  { duration: morphToCircleMs, easing: EASE_OUT, fill: 'forwards' }
 );

 await new Promise((r) => setTimeout(r, morphToCircleMs));
 if (token !== activeToken) return;
 try { morphAnim.cancel(); } catch {}
 morphSvg.style.opacity = '0';

 // 播放第 3 拍弹性回缩定格（向外扩展到位后再柔和伸缩回来）
 const runElasticRebound = () => {
  if (token !== activeToken) return;
  if (incomingEl) {
   incomingEl.animate(
    [
     { transform: 'scale(1.022)' },
     { transform: 'scale(0.995)', offset: 0.62 },
     { transform: 'scale(1)' },
    ],
    { duration: reboundMs, easing: EASE_SPRING, fill: 'none' }
   );
  }
  reboundRing.animate(
   [
    { transform: 'translate(-50%, -50%) scale(2.35)', opacity: 0.58 },
    { transform: 'translate(-50%, -50%) scale(0.76)', opacity: 0.42, offset: 0.68 },
    { transform: 'translate(-50%, -50%) scale(0.98)', opacity: 0 },
   ],
   { duration: reboundMs + 40, easing: EASE_SPRING, fill: 'forwards' }
  );
 };

 // 细线正圆波前同步向外扩展
 const targetWaveScale = Math.max(2, maxR / 18);
 waveRing.animate(
  [
   { transform: 'translate(-50%, -50%) scale(1)', opacity: 0.92 },
   { transform: `translate(-50%, -50%) scale(${(targetWaveScale * 0.68).toFixed(2)})`, opacity: 0.45, offset: 0.55 },
   { transform: `translate(-50%, -50%) scale(${targetWaveScale.toFixed(2)})`, opacity: 0 },
  ],
  { duration: expandMs, easing: EASE_OUT, fill: 'forwards' }
 );

 const finishCleanup = () => {
  if (token !== activeToken) return;
  root.classList.remove('view-switching');
  portal.classList.add('hidden');
 };
 cleanupTimer = window.setTimeout(finishCleanup, expandMs + reboundMs + 140);

 // 第 2 拍：仅在显式启用时使用 ViewTransition，避免切页时旧视图快照残影重叠
 if (useViewTransition && document.startViewTransition) {
  try {
   root.style.setProperty('--vt-x', `${Math.round(ox)}px`);
   root.style.setProperty('--vt-y', `${Math.round(oy)}px`);
   root.style.setProperty('--vt-r', `${Math.ceil(maxR)}px`);
   root.style.setProperty('--vt-dur', `${expandMs}ms`);
   root.classList.add('view-switching');

   const vt = document.startViewTransition(() => {
    onCommit?.();
   });
   activeVT = vt;
   vt.ready
    ?.then(() => {
     setTimeout(runElasticRebound, Math.round(expandMs * 0.54));
    })
    .catch(() => {});
   await vt.finished.catch(() => {});
   if (activeVT === vt) activeVT = null;
   setTimeout(finishCleanup, Math.round(reboundMs * 0.55));
   return;
  } catch {
   root.classList.remove('view-switching');
  }
 }

 // 无 View Transitions API 时的同款圆形扩散 + 弹性伸缩兜底
 await onCommit?.();
 if (incomingEl) {
  await incomingEl
   .animate(
    [
     { clipPath: `circle(18px at ${Math.round(ox)}px ${Math.round(oy)}px)`, transform: 'scale(1.02)' },
     { clipPath: `circle(${Math.ceil(maxR)}px at ${Math.round(ox)}px ${Math.round(oy)}px)`, transform: 'scale(0.996)', offset: 0.78 },
     { clipPath: `circle(${Math.ceil(maxR)}px at ${Math.round(ox)}px ${Math.round(oy)}px)`, transform: 'scale(1)' },
    ],
    { duration: expandMs + 80, easing: EASE_OUT, fill: 'none' }
   )
   .finished.catch(() => {});
 }
 finishCleanup();
}
