/* 知络 KnowWeave · 统一动效中枢 (motion.js)
 * - 单一收口 4 档动效等级 (data-motion="0|1|2|3") 与系统 prefers-reduced-motion 三类降级
 *   1) 空间位移（浮层缩放、导航滑块、抽屉位移）→ 取消位移，改为 120ms 纯淡入淡出或直接就位
 *   2) 结构变化（折叠展开、列表行显隐）→ 瞬间完成
 *   3) 颜色反馈（悬停、按压底色、状态切换色）→ 保留 120ms 过渡
 * - 支持开发态慢放调试（仅 loopback 下 ?motion_slow=2..20，等比放大时长且保持阻尼比不变）
 * - 统一 4 角浮层 transform-origin 计算、桌面窗口前后台失焦态感知
 */

export const MOTION_DURATIONS = Object.freeze({
  exit: 100,
  micro: 120,
  fast: 120,
  comp: 240,
  layout: 320,
  story: 480,
});

export const EASE_MICRO = 'cubic-bezier(0.2, 0, 0, 1)';
export const EASE_OUT = 'cubic-bezier(0.22, 1, 0.36, 1)';
export const EASE_SPRING = 'cubic-bezier(0.2, 1.02, 0.34, 1)';

let _cachedSlowFactor = null;
let _motionInitialized = false;

function _isLoopbackEnv() {
  if (typeof window === 'undefined' || !window.location) return false;
  const h = String(window.location.hostname || '').toLowerCase();
  return h === '127.0.0.1' || h === 'localhost' || h === '::1' || h === '[::1]';
}

/** 读取开发态慢放倍率（仅 loopback 支持 ?motion_slow=2..20，生产环境恒为 1）。 */
export function getMotionSlowFactor() {
  if (_cachedSlowFactor !== null) return _cachedSlowFactor;
  let factor = 1;
  try {
    if (typeof window !== 'undefined' && _isLoopbackEnv()) {
      const forced = Number(window.__KW_DEV_MOTION_SLOW__ || 0);
      const qsVal = Number(new URLSearchParams(window.location.search).get('motion_slow') || 0);
      const raw = forced > 1 ? forced : qsVal;
      if (Number.isFinite(raw) && raw > 1) {
        factor = Math.min(20, Math.max(1, Number(raw.toFixed(2))));
      }
    }
  } catch {
    factor = 1;
  }
  _cachedSlowFactor = factor;
  return factor;
}

/** 查询操作系统级别的「减少动态效果」设置（供设置页提示与统一降级共用）。 */
export function isSystemReducedMotion() {
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    // kw-motion-center: centralized prefers-reduced-motion query
    return Boolean(window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }
  return false;
}

/** 集中查询界面交互动效的「减少动态效果」状态（仅受安全模式、界面动效总闸与系统设置控制，绝不受纯色背景/背景流动档位影响）。 */
export function isReducedMotion() {
  if (typeof document !== 'undefined') {
    const ds = document.documentElement?.dataset;
    if (ds?.safeMode === '1' || ds?.uiMotion === '0' || ds?.animExpressive === '0') return true;
  }
  return isSystemReducedMotion();
}

/** 返回当前背景纹理流动档位（0 关闭 / 1 轻柔 / 2 标准 / 3 跟随指针）。 */
export function getBgMotionTier() {
  if (isReducedMotion()) return 0;
  const ds = typeof document !== 'undefined' ? document.documentElement?.dataset : null;
  const raw = Number(ds?.bgMotion ?? ds?.motion ?? 2);
  if (!Number.isFinite(raw)) return 2;
  return Math.max(0, Math.min(3, Math.round(raw)));
}

/** 返回当前生效的界面交互动效档位（0 关闭 / 1 轻柔 / 2 标准 / 3 跟随指针）。 */
export function getMotionTier() {
  if (isReducedMotion()) return 0;
  const ds = typeof document !== 'undefined' ? document.documentElement?.dataset : null;
  const raw = Number(ds?.motion ?? 2);
  if (!Number.isFinite(raw) || raw <= 0) return 2;
  return Math.max(1, Math.min(3, Math.round(raw)));
}

/** 三类降级策略查询：空间位移、结构变化、颜色反馈。 */
export function spatialMotionEnabled() {
  return !isReducedMotion();
}

export function structuralMotionEnabled() {
  return !isReducedMotion();
}

export function scaledMs(msVal) {
  const n = Number(msVal) || 0;
  if (n <= 0) return 0;
  return Math.round(n * getMotionSlowFactor());
}

/** 浮层关闭纯淡出时长（正常 100ms，减动效 120ms）。 */
export function overlayExitMs() {
  return scaledMs(isReducedMotion() ? MOTION_DURATIONS.micro : MOTION_DURATIONS.exit);
}

/** 根据触发按钮与浮层定位计算最贴近触发器的 4 角 transform-origin。 */
export function computePopoverOrigin(anchorRect, popLeft, popTop, popW, popH, openUp = false) {
  const vertical = openUp ? 'bottom' : 'top';
  if (!anchorRect || !Number.isFinite(anchorRect.left)) return `${vertical} left`;
  const anchorMidX = anchorRect.left + (anchorRect.width || 0) / 2;
  const popMidX = popLeft + (popW || 0) / 2;
  const horizontal = anchorMidX > popMidX + 18 ? 'right' : 'left';
  return `${vertical} ${horizontal}`;
}

/** 初始化动效系统：应用开发态慢放 CSS 变量 + 桌面窗口前后台失焦感知。 */
export function initMotionSystem() {
  if (_motionInitialized || typeof document === 'undefined') return;
  _motionInitialized = true;

  const root = document.documentElement;
  const slow = getMotionSlowFactor();
  if (slow > 1) {
    root.style.setProperty('--motion-slow', String(slow));
    root.style.setProperty('--dur-exit', `${scaledMs(MOTION_DURATIONS.exit)}ms`);
    root.style.setProperty('--dur-micro', `${scaledMs(MOTION_DURATIONS.micro)}ms`);
    root.style.setProperty('--dur-fast', `${scaledMs(MOTION_DURATIONS.fast)}ms`);
    root.style.setProperty('--dur-comp', `${scaledMs(MOTION_DURATIONS.comp)}ms`);
    root.style.setProperty('--dur-layout', `${scaledMs(MOTION_DURATIONS.layout)}ms`);
    root.style.setProperty('--dur-story', `${scaledMs(MOTION_DURATIONS.story)}ms`);
    root.dataset.motionSlow = String(slow);
  }

  const syncWindowActive = (active) => {
    const isDesktop = (window.innerWidth || 1280) > 860;
    root.classList.toggle('is-window-inactive', Boolean(isDesktop && !active));
  };
  window.addEventListener('blur', () => syncWindowActive(false));
  window.addEventListener('focus', () => syncWindowActive(true));
  document.addEventListener('visibilitychange', () => {
    syncWindowActive(document.visibilityState !== 'hidden' && document.hasFocus());
  });
  window.addEventListener('resize', () => {
    if ((window.innerWidth || 1280) <= 860) {
      root.classList.remove('is-window-inactive');
    }
  });
}
