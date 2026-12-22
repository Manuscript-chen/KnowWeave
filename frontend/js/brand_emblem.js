/* 知络 KnowWeave · 分层 SVG「线与反演」品牌开场动效与关于页彩蛋 (brand_emblem.js)
 * - 5 层独立矢量图层（底板 + 3 条 60° 几何轨道 + 核心交点），终帧像素级等同静态 Logo；
 * - 仅用于首次引导或「关于」页点击重播，绝不拖慢日常冷启动；
 * - 任意点击/按键/滚轮立即快进终态，减少动态效果下直接展示终态。
 */
import { isReducedMotion, scaledMs } from './motion.js?v=84';

export function renderLayeredBrandSVG({ size = 64, animated = false, interactive = false, title = '知络 KnowWeave' } = {}) {
  const s = Math.max(24, Math.round(Number(size) || 64));
  const cls = `kw-brand-emblem${animated && !isReducedMotion() ? ' is-playing' : ''}${interactive ? ' is-interactive' : ''}`;
  return `<div class="${cls}" style="width:${s}px;height:${s}px" ${interactive ? `role="button" tabindex="0" title="${title}"` : 'aria-hidden="true"'}>
    <svg viewBox="0 0 64 64" width="${s}" height="${s}" fill="none">
      <rect class="kw-be-plate" x="3.5" y="3.5" width="57" height="57" rx="16" fill="#121626" stroke="#2D3552" stroke-width="2.4" />
      <g transform="translate(32 32)" stroke="#F4F6FB" stroke-linecap="round" stroke-linejoin="round">
        <ellipse class="kw-be-orbit kw-be-orbit-1" cx="0" cy="0" rx="19.2" ry="8.4" stroke-width="3.6" pathLength="100" />
        <ellipse class="kw-be-orbit kw-be-orbit-2" cx="0" cy="0" rx="19.2" ry="8.4" transform="rotate(60)" stroke-width="3.6" stroke-opacity="0.92" pathLength="100" />
        <ellipse class="kw-be-orbit kw-be-orbit-3" cx="0" cy="0" rx="19.2" ry="8.4" transform="rotate(120)" stroke-width="3.6" stroke-opacity="0.92" pathLength="100" />
      </g>
      <circle class="kw-be-core" cx="32" cy="32" r="5.8" fill="#5B6CF2" stroke="none" />
      <circle class="kw-be-core-inner" cx="32" cy="32" r="2.8" fill="#F8FAFF" stroke="none" />
    </svg>
  </div>`;
}

/**
 * 挂载品牌动效控制器：支持快进、任意交互跳过与点击彩蛋重播。
 */
export function mountBrandIntro(hostEl, { autoPlay = true, replayOnClick = true, fastForwardScope = null } = {}) {
  if (!(hostEl instanceof HTMLElement)) return { play() {}, snapToFinal() {}, destroy() {} };
  const el = hostEl.classList.contains('kw-brand-emblem') ? hostEl : hostEl.querySelector('.kw-brand-emblem');
  if (!el) return { play() {}, snapToFinal() {}, destroy() {} };

  let playing = false;
  let endTimer = 0;

  const snapToFinal = () => {
    clearTimeout(endTimer);
    playing = false;
    el.classList.remove('is-playing');
  };

  const play = () => {
    clearTimeout(endTimer);
    if (isReducedMotion()) {
      snapToFinal();
      return;
    }
    el.classList.remove('is-playing');
    // 强制重排以重新触发 CSS 分层关键帧
    void el.offsetWidth;
    playing = true;
    el.classList.add('is-playing');
    endTimer = window.setTimeout(() => {
      playing = false;
    }, scaledMs(1350));
  };

  const onFastForward = (ev) => {
    if (!playing) return;
    if (ev.target && el.contains(ev.target)) return;
    snapToFinal();
  };

  const onReplay = () => {
    if (!replayOnClick) return;
    play();
  };
  const onKeyReplay = (ev) => {
    if (!replayOnClick) return;
    if (ev.key === 'Enter' || ev.key === ' ') {
      ev.preventDefault();
      play();
    }
  };

  if (replayOnClick) {
    el.addEventListener('click', onReplay);
    el.addEventListener('keydown', onKeyReplay);
  }
  const scopeEl = fastForwardScope || null;
  if (scopeEl) {
    scopeEl.addEventListener('pointerdown', onFastForward, { passive: true });
    scopeEl.addEventListener('keydown', onFastForward, { passive: true });
    scopeEl.addEventListener('wheel', onFastForward, { passive: true });
  }

  if (autoPlay && !isReducedMotion()) {
    play();
  }

  return {
    play,
    snapToFinal,
    destroy() {
      clearTimeout(endTimer);
      if (replayOnClick) {
        el.removeEventListener('click', onReplay);
        el.removeEventListener('keydown', onKeyReplay);
      }
      if (scopeEl) {
        scopeEl.removeEventListener('pointerdown', onFastForward);
        scopeEl.removeEventListener('keydown', onFastForward);
        scopeEl.removeEventListener('wheel', onFastForward);
      }
    },
  };
}
