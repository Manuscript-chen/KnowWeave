/* 知络 KnowWeave · 零重排、带 50ms 速度续接的纯 GPU 拖拽排序引擎 (reorder.js)
 * - 4px 拖动阈值防误触；起拖时一次性缓存全部槽位几何；
 * - 拖动与兄弟行让位全程只动 GPU transform: translateY()，零逐帧布局重排；
 * - 松手瞬间反算被拖行相对新槽位的精确 deltaY（零 1px 跳动），续接松手前 50ms 指针速度平滑归位。
 */
import { isReducedMotion, scaledMs, EASE_SPRING } from './motion.js?v=84';

const DRAG_THRESHOLD_PX = 4;
const VELOCITY_WINDOW_MS = 50;
const MAX_RELEASE_VELOCITY = 2400;

export function computeDropDeltaY(slots, from, to, offset) {
  const fromSlot = slots[from];
  const toSlot = slots[to];
  if (!fromSlot || !toSlot || from === to) return offset;
  const visualTop = fromSlot.top + offset;
  const newSlotTop = to < from ? toSlot.top : toSlot.top + toSlot.height - fromSlot.height;
  return visualTop - newSlotTop;
}

export function computeReleaseVelocity(samples, now) {
  if (!samples || samples.length < 2) return 0;
  const cutoff = now - VELOCITY_WINDOW_MS;
  let first = samples[samples.length - 1];
  for (let i = samples.length - 2; i >= 0; i -= 1) {
    if (samples[i].t < cutoff) break;
    first = samples[i];
  }
  const last = samples[samples.length - 1];
  const dt = last.t - first.t;
  if (dt < 4) return 0;
  const raw = ((last.y - first.y) / dt) * 1000;
  return Math.max(-MAX_RELEASE_VELOCITY, Math.min(MAX_RELEASE_VELOCITY, raw));
}

function resolveDropIndex(slots, from, pointerY) {
  let target = from;
  for (let i = 0; i < slots.length; i += 1) {
    const mid = slots[i].top + slots[i].height / 2;
    if (i < from && pointerY < mid) {
      target = i;
      break;
    }
    if (i > from && pointerY > mid) {
      target = i;
    }
  }
  return target;
}

export function attachListReorder(container, { itemSelector = '[data-reorder-item]', handleSelector = '', onReorder } = {}) {
  if (!(container instanceof HTMLElement)) return () => {};
  let active = null;

  const onPointerDown = (ev) => {
    if (ev.button !== 0) return;
    const rawTarget = ev.target instanceof Element ? ev.target : null;
    if (!rawTarget) return;
    if (handleSelector && !rawTarget.closest(handleSelector)) return;
    if (!handleSelector && rawTarget.closest('button, input, a, select, textarea, label')) return;
    const item = rawTarget.closest(itemSelector);
    if (!item || !container.contains(item)) return;

    const items = Array.from(container.querySelectorAll(itemSelector)).filter((el) => el.parentElement === item.parentElement);
    const from = items.indexOf(item);
    if (from < 0 || items.length < 2) return;

    const slots = items.map((el) => {
      const r = el.getBoundingClientRect();
      return { top: r.top, height: r.height };
    });
    const step = from + 1 < slots.length ? slots[from + 1].top - slots[from].top : slots[from].height;

    active = {
      pointerId: ev.pointerId,
      items,
      item,
      from,
      to: from,
      slots,
      step,
      startY: ev.clientY,
      offset: 0,
      dragging: false,
      samples: [{ t: performance.now(), y: ev.clientY }],
    };

    window.addEventListener('pointermove', onPointerMove, { passive: true });
    window.addEventListener('pointerup', onPointerUp, { passive: true });
    window.addEventListener('pointercancel', onPointerUp, { passive: true });
  };

  const onPointerMove = (ev) => {
    if (!active || ev.pointerId !== active.pointerId) return;
    const dy = ev.clientY - active.startY;
    active.samples.push({ t: performance.now(), y: ev.clientY });
    if (active.samples.length > 14) active.samples = active.samples.slice(-10);

    if (!active.dragging) {
      if (Math.abs(dy) < DRAG_THRESHOLD_PX) return;
      active.dragging = true;
      active.item.classList.add('is-reordering');
      active.item.style.position = 'relative';
      active.item.style.zIndex = '5';
      const dur = isReducedMotion() ? 0 : scaledMs(220);
      for (let i = 0; i < active.items.length; i += 1) {
        if (i === active.from) continue;
        active.items[i].style.transition = dur ? `transform ${dur}ms ${EASE_SPRING}` : 'none';
      }
    }

    active.offset = dy;
    active.item.style.transform = `translate3d(0, ${dy.toFixed(1)}px, 0)`;

    const nextTo = resolveDropIndex(active.slots, active.from, ev.clientY);
    if (nextTo !== active.to) {
      active.to = nextTo;
      for (let i = 0; i < active.items.length; i += 1) {
        if (i === active.from) continue;
        const shift =
          active.from < nextTo && i > active.from && i <= nextTo
            ? -active.step
            : active.from > nextTo && i >= nextTo && i < active.from
              ? active.step
              : 0;
        active.items[i].style.transform = shift ? `translate3d(0, ${shift.toFixed(1)}px, 0)` : '';
      }
    }
  };

  const onPointerUp = (ev) => {
    if (!active || (ev && ev.pointerId !== active.pointerId)) return;
    const st = active;
    active = null;
    window.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('pointerup', onPointerUp);
    window.removeEventListener('pointercancel', onPointerUp);

    if (!st.dragging) return;
    const now = performance.now();
    if (ev) st.samples.push({ t: now, y: ev.clientY });
    const velocity = computeReleaseVelocity(st.samples, now);
    const deltaY = computeDropDeltaY(st.slots, st.from, st.to, st.offset);

    for (const el of st.items) {
      el.style.transition = '';
      el.style.transform = '';
    }
    st.item.classList.remove('is-reordering');
    st.item.style.position = '';
    st.item.style.zIndex = '';

    if (st.to !== st.from && typeof onReorder === 'function') {
      onReorder(st.from, st.to);
    }

    // 速度续接零跳动归位：把移动后的目标项从精确屏幕残留偏移平滑弹至 0
    if (!isReducedMotion() && Math.abs(deltaY) >= 0.5) {
      const updatedItems = Array.from(container.querySelectorAll(itemSelector));
      const landed = updatedItems[st.to] || st.item;
      if (landed && typeof landed.animate === 'function') {
        const extraKick = Math.max(-12, Math.min(12, velocity * 0.012));
        landed.animate(
          [
            { transform: `translate3d(0, ${deltaY.toFixed(1)}px, 0)` },
            ...(Math.abs(extraKick) >= 1.5
              ? [{ transform: `translate3d(0, ${(-extraKick * 0.14).toFixed(1)}px, 0)`, offset: 0.72 }]
              : []),
            { transform: 'translate3d(0, 0, 0)' },
          ],
          { duration: scaledMs(240), easing: EASE_SPRING }
        );
      }
    }
  };

  container.addEventListener('pointerdown', onPointerDown);
  return () => {
    container.removeEventListener('pointerdown', onPointerDown);
    window.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('pointerup', onPointerUp);
    window.removeEventListener('pointercancel', onPointerUp);
  };
}
