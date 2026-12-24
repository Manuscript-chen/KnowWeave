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
   <div class="kw-wave-ring" id="kwWaveRing"></div>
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

function _pickSafeSlideTarget(viewEl) {
 if (!viewEl || viewEl.id === 'view-graph') return null;
 const contentBody = viewEl.querySelector(
  ':scope > .scroll-page, :scope > .home-morph-host, :scope > .vault-layout, :scope > .studio-layout'
 );
 const child = contentBody || viewEl.firstElementChild;
 if (!(child instanceof HTMLElement) || child.classList.contains('kw-mob-topbar')) return null;
 try {
  const cs = getComputedStyle(child);
  if (cs.position === 'fixed' || cs.display === 'none') return null;
 } catch {}
 return child;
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
  return;
 }

 const motion = getMotionTier();
 const expandMs = scaledMs(motion === 1 ? 155 : 185);
 const maxR = Math.hypot(Math.max(ox, vw - ox), Math.max(oy, vh - oy)) + 28;

 const portal = ensureCirclePortal();
 const anchor = portal.querySelector('#kwCircleAnchor');
 const waveRing = portal.querySelector('#kwWaveRing');

 if (anchor) {
  anchor.style.left = `${Math.round(ox)}px`;
  anchor.style.top = `${Math.round(oy)}px`;
 }
 if (waveRing) waveRing.style.opacity = '0';
 portal.classList.remove('hidden');

 const finishCleanup = () => {
  if (token !== activeToken) return;
  clearTimeout(cleanupTimer);
  cleanupTimer = 0;
  root.classList.remove('view-switching');
  portal.classList.add('hidden');
  clearMorphClasses();
 };
 cleanupTimer = window.setTimeout(finishCleanup, expandMs + 120);

 // 同一帧内同步提交并启动纯 GPU 透明度揭示（外层 .view 不挂 transform，彻底杜绝一帧闪现与 position:fixed 子元素跳位）
 await onCommit?.();
 if (token !== activeToken) return;

 if (waveRing && motion >= 2) {
  const targetWaveScale = Math.min(18, Math.max(3.2, maxR / 80));
  trackAnim(
   waveRing.animate(
    [
     { transform: 'translate(-50%, -50%) scale(0.75)', opacity: 0.46 },
     { transform: `translate(-50%, -50%) scale(${targetWaveScale.toFixed(2)})`, opacity: 0 },
    ],
    { duration: Math.round(expandMs * 1.12), easing: EASE_OUT, fill: 'none' }
   )
  );
 }

 if (incomingEl) {
  activeIncomingEl = incomingEl;
  const enterAnim = trackAnim(
   incomingEl.animate(
    [{ opacity: 0.01 }, { opacity: 1 }],
    { duration: expandMs, easing: EASE_OUT, fill: 'none' }
   )
  );
  const slideChild = _pickSafeSlideTarget(incomingEl);
  if (slideChild && typeof slideChild.animate === 'function') {
   trackAnim(
    slideChild.animate(
     [
      { transform: 'translate3d(0, 6px, 0)' },
      { transform: 'translate3d(0, 0, 0)' },
     ],
     { duration: expandMs, easing: EASE_OUT, fill: 'none' }
    )
   );
  }
  await enterAnim.finished.catch(() => {});
  if (token !== activeToken) return;
 }
 finishCleanup();
}
