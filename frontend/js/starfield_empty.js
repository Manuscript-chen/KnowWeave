/* 空状态与欢迎页稀疏星点底纹（纯墨/纸单色微点 + 桌面每 6-10 秒偶尔一道细流星）
 * - 仅用于空状态 / 欢迎页，不铺在有正文阅读的页面上
 * - 桌面端（标准流动/跟随鼠标档）有克制微闪与单色流星；手机端静止且点数减半
 * - 尊重系统 prefers-reduced-motion 与关闭档（data-motion="0"），标签页不可见自动暂停
 */

function parseInkRgb() {
 const raw = (getComputedStyle(document.documentElement).getPropertyValue('--ink') || '#16161a').trim();
 if (/^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(raw)) {
  const h = raw.slice(1);
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h;
  return [parseInt(full.slice(0, 2), 16), parseInt(full.slice(2, 4), 16), parseInt(full.slice(4, 6), 16)];
 }
 const m = raw.match(/rgba?\((\d+)[,\s]+(\d+)[,\s]+(\d+)/i);
 if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
 return document.documentElement.dataset.theme === 'dark' ? [232, 236, 246] : [22, 22, 26];
}

export function mountEmptyStarfield(hostEl) {
 if (!hostEl || hostEl.querySelector('.kw-empty-stars')) return null;
 hostEl.classList.add('kw-has-empty-stars');

 const canvas = document.createElement('canvas');
 canvas.className = 'kw-empty-stars';
 canvas.setAttribute('aria-hidden', 'true');
 hostEl.insertBefore(canvas, hostEl.firstChild);

 const ctx = canvas.getContext('2d');
 if (!ctx) return null;

 const isMob = (window.innerWidth || 1280) <= 860;
 const count = isMob ? 14 : 28;

 // 确定性分布（均匀柔和，避免扎堆）
 let seed = 1337;
 const rand = () => {
  seed = (seed * 16807) % 2147483647;
  return (seed - 1) / 2147483646;
 };
 const stars = Array.from({ length: count }, () => ({
  x: 0.04 + rand() * 0.92,
  y: 0.06 + rand() * 0.88,
  r: 0.85 + rand() * 0.65,
  phase: rand() * Math.PI * 2,
  speed: 0.45 + rand() * 0.55,
  baseAlpha: 0.09 + rand() * 0.11,
 }));

 let streak = null;
 let nextStreakAt = performance.now() + 6200 + rand() * 3400;
 let raf = 0;
 let w = 1;
 let h = 1;
 let dpr = 1;

 const resize = () => {
  const rect = hostEl.getBoundingClientRect();
  w = Math.max(120, Math.round(rect.width || hostEl.clientWidth || 320));
  h = Math.max(120, Math.round(rect.height || hostEl.clientHeight || 220));
  dpr = Math.min(window.devicePixelRatio || 1, isMob ? 1.5 : 2);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
 };

 const canAnimate = () => {
  if (isMob) return false;
  if (document.hidden) return false;
  const ds = document.documentElement.dataset;
  if (ds.safeMode === '1' || ds.uiMotion === '0') return false;
  const bgMotion = Number(ds.bgMotion ?? ds.motion ?? 2);
  if (bgMotion <= 1) return false; // 关闭与轻柔档静止
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) return false;
  return true;
 };

 const draw = (now, staticFrame = false) => {
  const [r, g, b] = parseInkRgb();
  ctx.clearRect(0, 0, w, h);
  const t = staticFrame ? 0 : now * 0.001;

  for (const s of stars) {
   const pulse = staticFrame ? 1 : 0.72 + 0.28 * Math.sin(t * s.speed + s.phase);
   const alpha = Math.min(0.22, s.baseAlpha * pulse);
   ctx.fillStyle = `rgba(${r},${g},${b},${alpha.toFixed(3)})`;
   ctx.beginPath();
   ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
   ctx.fill();
  }

  // 桌面端每 6-10 秒偶尔一道极细单色流星（无紫青色拖尾）
  if (!staticFrame) {
   if (!streak && now >= nextStreakAt) {
    streak = {
     startX: (0.18 + Math.random() * 0.64) * w,
     startY: (0.06 + Math.random() * 0.34) * h,
     dx: (Math.random() > 0.5 ? 1 : -1) * (76 + Math.random() * 44),
     dy: 28 + Math.random() * 24,
     t0: now,
     dur: 760,
    };
   }
   if (streak) {
    const p = (now - streak.t0) / streak.dur;
    if (p >= 1) {
     streak = null;
     nextStreakAt = now + 6200 + Math.random() * 3800;
    } else {
     const env = Math.sin(p * Math.PI);
     const headX = streak.startX + streak.dx * p;
     const headY = streak.startY + streak.dy * p;
     const tailP = Math.max(0, p - 0.32);
     const tailX = streak.startX + streak.dx * tailP;
     const tailY = streak.startY + streak.dy * tailP;
     const grad = ctx.createLinearGradient(tailX, tailY, headX, headY);
     grad.addColorStop(0, `rgba(${r},${g},${b},0)`);
     grad.addColorStop(1, `rgba(${r},${g},${b},${(0.22 * env).toFixed(3)})`);
     ctx.strokeStyle = grad;
     ctx.lineWidth = 0.9;
     ctx.lineCap = 'round';
     ctx.beginPath();
     ctx.moveTo(tailX, tailY);
     ctx.lineTo(headX, headY);
     ctx.stroke();
    }
   }
  }
 };

 const stop = () => {
  if (raf) cancelAnimationFrame(raf);
  raf = 0;
 };

 const sync = () => {
  stop();
  if (!canvas.isConnected) return;
  resize();
  if (!canAnimate()) {
   draw(performance.now(), true);
   return;
  }
  let last = 0;
  const tick = (now) => {
   if (!canvas.isConnected || !canAnimate()) {
    stop();
    if (canvas.isConnected) draw(now, true);
    return;
   }
   if (now - last >= 33) {
    last = now;
    draw(now, false);
   }
   raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);
 };

 const onVis = () => sync();
 const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => sync()) : null;
 ro?.observe(hostEl);
 document.addEventListener('visibilitychange', onVis);
 const mo = new MutationObserver(() => sync());
 mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-motion', 'data-bg-motion', 'data-ui-motion', 'data-skin'] });

 sync();
 return () => {
  stop();
  ro?.disconnect();
  mo.disconnect();
  document.removeEventListener('visibilitychange', onVis);
  canvas.remove();
 };
}
