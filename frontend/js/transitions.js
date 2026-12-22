/* 知络 KnowWeave · 几何化圆 · 圆反演扩散与弹性伸缩转场引擎
 * 动画三拍节奏（与深浅色主题圆反演同源，纯 GPU 60fps 合成）：
 * 1) 图形化圆：点击起点处的细线几何花瓣轮廓快速收拢化为纯净正圆；
 * 2) 向外扩展：以该正圆为圆心，像深/浅色切换一样向外圆形扩散揭示新界面，细线圆环同步向外舒展；
 * 3) 伸缩回落：新界面揭示到位时做轻盈的微幅弹性回缩定格，起点回声圆环同步向内收敛归位。
 */

import { isReducedMotion, getMotionTier, scaledMs } from './motion.js?v=84';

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
 return isReducedMotion();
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
let reboundTimer = 0;
let activeOutgoingEl = null;
let activeIncomingEl = null;
let activeAnims = [];

function trackAnim(anim) {
 if (anim) activeAnims.push(anim);
 return anim;
}

function clearMorphOverlayOnly() {
 if (activeOutgoingEl) {
  activeOutgoingEl.classList.remove('is-morph-outgoing');
  activeOutgoingEl.style.clipPath = '';
  activeOutgoingEl.style.transform = '';
  activeOutgoingEl.style.opacity = '';
  activeOutgoingEl = null;
 }
 if (activeIncomingEl) {
  activeIncomingEl.classList.remove('is-morph-incoming');
  activeIncomingEl.style.clipPath = '';
  activeIncomingEl.style.transform = '';
  activeIncomingEl.style.opacity = '';
  activeIncomingEl = null;
 }
}

function clearMorphClasses() {
 clearTimeout(reboundTimer);
 reboundTimer = 0;
 for (const a of activeAnims) {
  try { a.cancel(); } catch {}
 }
 activeAnims = [];
 clearMorphOverlayOnly();
}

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

export function cancelMorphTransition() {
 activeToken += 1;
 clearTimeout(cleanupTimer);
 cleanupTimer = 0;
 clearMorphClasses();
 if (portalEl) portalEl.classList.add('hidden');
 if (activeVT) {
  try { activeVT.skipTransition(); } catch {}
  activeVT = null;
 }
 if (typeof document !== 'undefined') {
  document.documentElement?.classList.remove('view-switching');
 }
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
 cleanupTimer = 0;
 clearMorphClasses();
 if (portalEl) portalEl.classList.add('hidden');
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

 // 同元素自转场直接平稳 commit，禁止双层叠加导致重影或闪烁
 if (outgoingEl && incomingEl && outgoingEl === incomingEl) {
  await onCommit?.();
  return;
 }

 if (prefersReducedMotion() || root.dataset.animViewMorph === '0') {
  await onCommit?.();
  if (incomingEl && token === activeToken) {
   trackAnim(
    incomingEl.animate([{ opacity: 0.55 }, { opacity: 1 }], {
     duration: scaledMs(110),
     easing: 'ease-out',
     fill: 'none',
    })
   );
  }
  return;
 }

 const motion = getMotionTier();
 const morphToCircleMs = scaledMs(motion === 1 ? 48 : 62);
 const expandMs = scaledMs(motion === 1 ? 230 : 295);
 const reboundMs = scaledMs(motion === 1 ? 160 : 210);
 const maxR = Math.hypot(Math.max(ox, vw - ox), Math.max(oy, vh - oy)) + 28;

 const portal = ensureCirclePortal();
 const anchor = portal.querySelector('#kwCircleAnchor');
 const morphSvg = portal.querySelector('.kw-circle-morph-svg');
 const petalPath = portal.querySelector('.kw-morph-to-circle');
 const pureCircle = portal.querySelector('.kw-morph-target-circle');
 const waveRing = portal.querySelector('#kwWaveRing');
 const reboundRing = portal.querySelector('#kwReboundRing');

 if (anchor) {
  anchor.style.left = `${Math.round(ox)}px`;
  anchor.style.top = `${Math.round(oy)}px`;
 }
 portal.classList.remove('hidden');

 // 第 1 拍：点击处几何星纹收拢为正圆（图形 → 圆）
 if (petalPath) petalPath.setAttribute('d', SHAPE_ROSETTE_D);
 if (waveRing) waveRing.style.opacity = '0';
 if (reboundRing) reboundRing.style.opacity = '0';
 if (morphSvg) morphSvg.style.opacity = '1';

 const morphAnim = morphSvg
  ? trackAnim(
     morphSvg.animate(
      [
       { transform: 'scale(1.18) rotate(-22deg)', opacity: 0.85 },
       { transform: 'scale(0.86) rotate(0deg)', opacity: 1 },
      ],
      { duration: morphToCircleMs, easing: EASE_OUT, fill: 'none' }
     )
    )
  : null;
 if (petalPath) {
  trackAnim(
   petalPath.animate([{ opacity: 0.95 }, { opacity: 0 }], {
    duration: morphToCircleMs,
    easing: 'ease-out',
    fill: 'none',
   })
  );
 }
 if (pureCircle) {
  trackAnim(
   pureCircle.animate(
    [
     { opacity: 0.15, transform: 'scale(1.22)' },
     { opacity: 1, transform: 'scale(1)' },
    ],
    { duration: morphToCircleMs, easing: EASE_OUT, fill: 'none' }
   )
  );
 }

 await new Promise((r) => setTimeout(r, morphToCircleMs));
 if (token !== activeToken) return;
 try { morphAnim?.cancel(); } catch {}
 if (morphSvg) morphSvg.style.opacity = '0';

 const triggerReboundRing = () => {
  if (token !== activeToken || !reboundRing) return;
  trackAnim(
   reboundRing.animate(
    [
     { transform: 'translate(-50%, -50%) scale(2.15)', opacity: 0.46 },
     { transform: 'translate(-50%, -50%) scale(0.82)', opacity: 0.30, offset: 0.68 },
     { transform: 'translate(-50%, -50%) scale(0.98)', opacity: 0 },
    ],
    { duration: reboundMs, easing: EASE_SPRING, fill: 'none' }
   )
  );
 };

 const runElasticRebound = () => {
  if (token !== activeToken) return;
  if (incomingEl) {
   trackAnim(
    incomingEl.animate(
     [
      { transform: 'scale(1.018)' },
      { transform: 'scale(0.996)', offset: 0.62 },
      { transform: 'scale(1)' },
     ],
     { duration: reboundMs, easing: EASE_SPRING, fill: 'none' }
    )
   );
  }
  triggerReboundRing();
 };

 const targetWaveScale = Math.max(2.2, maxR / 18);
 if (waveRing) {
  trackAnim(
   waveRing.animate(
    [
     { transform: 'translate(-50%, -50%) scale(1)', opacity: 0.9 },
     { transform: `translate(-50%, -50%) scale(${(targetWaveScale * 0.66).toFixed(2)})`, opacity: 0.42, offset: 0.54 },
     { transform: `translate(-50%, -50%) scale(${targetWaveScale.toFixed(2)})`, opacity: 0 },
    ],
    { duration: expandMs, easing: EASE_OUT, fill: 'none' }
   )
  );
 }

 const finishCleanup = () => {
  if (token !== activeToken) return;
  clearTimeout(cleanupTimer);
  cleanupTimer = 0;
  root.classList.remove('view-switching');
  portal.classList.add('hidden');
  clearMorphClasses();
 };
 cleanupTimer = window.setTimeout(finishCleanup, expandMs + reboundMs + 160);

 // 第 2 拍：径向正圆揭示 + 弹性微放缩（实底隔离旧页，零透底重影；全视口自然舒展）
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
     reboundTimer = window.setTimeout(runElasticRebound, Math.round(expandMs * 0.54));
    })
    .catch(() => {});
   await vt.finished.catch(() => {});
   if (activeVT === vt) activeVT = null;
   if (token === activeToken) {
    cleanupTimer = window.setTimeout(finishCleanup, Math.round(reboundMs * 0.55));
   }
   return;
  } catch {
   root.classList.remove('view-switching');
  }
 }

 if (outgoingEl && outgoingEl !== incomingEl) {
  outgoingEl.classList.add('is-morph-outgoing');
  activeOutgoingEl = outgoingEl;
 }
 await onCommit?.();
 if (token !== activeToken) return;

 if (incomingEl) {
  incomingEl.classList.add('is-morph-incoming');
  activeIncomingEl = incomingEl;
  const parentEl = incomingEl.offsetParent || incomingEl;
  const parentRect = parentEl.getBoundingClientRect();
  const localX = Math.max(-24, Math.min(parentRect.width + 24, ox - parentRect.left));
  const localY = Math.max(-24, Math.min(parentRect.height + 24, oy - parentRect.top));
  const localMaxR =
   Math.hypot(Math.max(localX, parentRect.width - localX), Math.max(localY, parentRect.height - localY)) + 28;

  reboundTimer = window.setTimeout(triggerReboundRing, Math.round(expandMs * 0.64));

  const expandAnim = trackAnim(
   incomingEl.animate(
    [
     {
      clipPath: `circle(18px at ${Math.round(localX)}px ${Math.round(localY)}px)`,
      opacity: 0.94,
      transform: 'scale(0.986)',
     },
     {
      clipPath: `circle(${Math.ceil(localMaxR)}px at ${Math.round(localX)}px ${Math.round(localY)}px)`,
      opacity: 1,
      transform: 'scale(1.004)',
      offset: 0.82,
     },
     {
      clipPath: `circle(${Math.ceil(localMaxR)}px at ${Math.round(localX)}px ${Math.round(localY)}px)`,
      opacity: 1,
      transform: 'scale(1)',
     },
    ],
    { duration: expandMs, easing: EASE_OUT, fill: 'none' }
   )
  );
  await expandAnim.finished.catch(() => {});
  if (token !== activeToken) return;

  clearMorphOverlayOnly();
  const tailMs = Math.min(110, Math.round(reboundMs * 0.48));
  await new Promise((r) => setTimeout(r, tailMs));
  if (token !== activeToken) return;
 }
 finishCleanup();
}
