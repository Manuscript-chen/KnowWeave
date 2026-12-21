/* 知络 KnowWeave · 评测结果描边圆环 (result_ring.js)
 * - 运行中按进度 i/N 描绘主色弧（不旋转转圈）
 * - 结果到达时平滑变色（绿 --ok / 红 --err）+ 10% 底填充 + lineDashOffset 一笔描出 ✓ 或两笔描出 ✗
 * - 虚线空白段采用 2*L + DASH_HIDE_PAD，彻底杜绝 round 线帽在起点露出像素圆点
 */
import { isReducedMotion } from './motion.js?v=84';

const DASH_HIDE_PAD = 4;

/**
 * 渲染 30px 线性评测结果圆环 SVG。
 * @param {{ state?: 'idle'|'running'|'ok'|'bad'|'ce'|'blocked', progress?: number, size?: number, animate?: boolean, label?: string }} opts
 */
export function renderResultRingHTML({
  state = 'idle',
  progress = 0,
  size = 30,
  animate = true,
  label = '',
} = {}) {
  const s = Math.max(20, Math.round(Number(size) || 30));
  const stroke = 2;
  const r = 12.2;
  const circ = Number((2 * Math.PI * r).toFixed(2));
  const circGap = Number((2 * circ + DASH_HIDE_PAD).toFixed(2));
  const clampedProg = Math.max(0, Math.min(1, Number(progress) || 0));
  const reduced = isReducedMotion() || !animate;

  const isResult = state === 'ok' || state === 'bad' || state === 'ce' || state === 'blocked';
  const arcOffset =
    state === 'running'
      ? clampedProg <= 0
        ? Number((circ * 0.72).toFixed(2))
        : Number((circ * (1 - clampedProg)).toFixed(2))
      : isResult
        ? 0
        : Number((circ + DASH_HIDE_PAD).toFixed(2));

  const checkLen = 17.2;
  const crossLen = 12.8;
  let markSvg = '';
  if (state === 'ok') {
    markSvg = `<path class="kw-rr-mark kw-rr-check" d="M9.6 15.6 L13.4 19.4 L20.8 11.4" stroke-dasharray="${checkLen} ${checkLen * 2 + DASH_HIDE_PAD}" stroke-dashoffset="0" />`;
  } else if (state === 'bad') {
    markSvg = `
      <line class="kw-rr-mark kw-rr-x1" x1="10.8" y1="10.8" x2="19.2" y2="19.2" stroke-dasharray="${crossLen} ${crossLen * 2 + DASH_HIDE_PAD}" stroke-dashoffset="0" />
      <line class="kw-rr-mark kw-rr-x2" x1="19.2" y1="10.8" x2="10.8" y2="19.2" stroke-dasharray="${crossLen} ${crossLen * 2 + DASH_HIDE_PAD}" stroke-dashoffset="0" />
    `;
  } else if (state === 'ce') {
    markSvg = `<path class="kw-rr-mark kw-rr-ce" d="M11.8 11.8 L8.8 15 L11.8 18.2 M18.2 11.8 L21.2 15 L18.2 18.2 M16.2 10.8 L13.8 19.2" />`;
  } else if (state === 'blocked') {
    markSvg = `<line class="kw-rr-mark kw-rr-ce" x1="15" y1="10.4" x2="15" y2="16.2" /><circle class="kw-rr-dot" cx="15" cy="19.4" r="1.15" />`;
  }

  const cls = `kw-result-ring is-${state}${reduced ? ' is-static' : ' is-animated'}`;
  return `<span class="${cls}" style="width:${s}px;height:${s}px" role="img" aria-label="${label || state}">
    <svg viewBox="0 0 30 30" width="${s}" height="${s}" fill="none" aria-hidden="true">
      <circle class="kw-rr-track" cx="15" cy="15" r="${r}" stroke-width="${stroke}" />
      ${isResult ? `<circle class="kw-rr-fill" cx="15" cy="15" r="${r}" />` : ''}
      ${
        state === 'running' || isResult
          ? `<circle class="kw-rr-arc" cx="15" cy="15" r="${r}" stroke-width="${stroke}" stroke-linecap="round" transform="rotate(-90 15 15)" stroke-dasharray="${circ} ${circGap}" stroke-dashoffset="${arcOffset}" />`
          : ''
      }
      ${markSvg}
    </svg>
  </span>`;
}
