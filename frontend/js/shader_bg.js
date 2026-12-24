/* WebGL2 GLSL 数学几何底纹渲染器（预乘 Alpha GPU 合成，稳态无抖动） */
const VERT = `#version 300 es
in vec2 a_pos;
void main() { gl_Position = vec4(a_pos, 0.0, 1.0); }`;

const MOTIF_MAP = { inversion_grid: 0, golden_spiral: 1, lissajous: 2, polar: 3, none: -1 };
const MOTIF_MAX_MOTION = { none: 0, inversion_grid: 3, golden_spiral: 3, lissajous: 3, polar: 2 };
const MOTIF_MOBILE_FOLLOW = { inversion_grid: true, golden_spiral: true, lissajous: true };

function hexRgb(hex) {
 const s = (hex || '#16161a').replace('#', '').trim();
 const n = parseInt(s.length === 3 ? s.split('').map(c => c + c).join('') : s, 16) || 0;
 return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
}

export class MathematicalShaderCanvas {
 constructor(canvas) {
  this.canvas = canvas;
  this.gl = null;
  this.prog = null;
  this.u = {};
  this.motif = 'inversion_grid';
  this.motion = typeof innerWidth !== 'undefined' && innerWidth <= 860 ? 0 : 2;
  this.dark = 0;
  this.ink = [0.14, 0.11, 0.09];
  this.accent = [0.60, 0.32, 0.12];
  this.viewW = typeof innerWidth !== 'undefined' ? innerWidth : 1280;
  this.viewH = typeof innerHeight !== 'undefined' ? innerHeight : 800;
  this.pointer = [this.viewW * 0.56, this.viewH * 0.48];
  this.targetPointer = [...this.pointer];
  this.followStrength = 0;
  this.pointerInside = false;
  this.pulse = 0;
  this.raf = 0;
  this.t0 = performance.now();
  this.contextLost = false;
  this._bound = false;
  this._configured = false;
 }

 async init() {
  if (!this.canvas || this._isSafeMode()) return false;
  // Android 原生 WebView 连续切后台/重进时 WebGL2 上下文最易触发渲染进程内存回收崩溃，
  // 统一采用低功耗参数并监听 webglcontextlost/restored 安全降级
  const gl = this.canvas.getContext('webgl2', {
   alpha: true,
   antialias: false,
   premultipliedAlpha: true,
   powerPreference: 'low-power',
   failIfMajorPerformanceCaveat: true,
  });
  if (!gl) return false;
  if (!this._bound) {
   this._bound = true;
   this.canvas.addEventListener('webglcontextlost', (e) => {
    e.preventDefault();
    this.contextLost = true;
    cancelAnimationFrame(this.raf);
    this.raf = 0;
   });
   this.canvas.addEventListener('webglcontextrestored', () => {
    this.contextLost = false;
    this.init().catch(() => {});
   });
   addEventListener('pagehide', () => {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
   });
  }
  let fragSrc;
  try {
   fragSrc = await fetch(new URL('../shaders/mathematical_field.frag?v=86', import.meta.url)).then(r => r.text());
  } catch {
   return false;
  }
  const vs = this._compile(gl, gl.VERTEX_SHADER, VERT);
  const fs = this._compile(gl, gl.FRAGMENT_SHADER, fragSrc);
  if (!vs || !fs) return false;
  const prog = gl.createProgram();
  gl.attachShader(prog, vs);
  gl.attachShader(prog, fs);
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
   console.error('[shader_bg] link failed:', gl.getProgramInfoLog(prog));
   return false;
  }

  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, 'a_pos');
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

  this.gl = gl;
  this.prog = prog;
  ['u_res', 'u_focus', 'u_time', 'u_motif', 'u_dark', 'u_ink', 'u_accent', 'u_follow', 'u_pulse'].forEach(k => {
   this.u[k] = gl.getUniformLocation(prog, k);
  });

  if (!this._eventsBound) {
   this._eventsBound = true;
   const scheduleResize = () => {
    clearTimeout(this._resizeDeferTimer);
    const sh = document.getElementById('shell');
    const isSbMoving = Boolean(sh && (sh.classList.contains('is-sb-collapsing') || sh.classList.contains('is-sb-expanding')));
    // 桌面侧栏伸缩期间严禁逐帧重建 WebGL 帧缓冲，待 320ms 动画落地后一次性重算尺寸，保证 60fps 丝滑无卡顿
    const delayMs = isSbMoving ? 320 : 90;
    this._resizeDeferTimer = setTimeout(() => {
     this._resizeDeferTimer = 0;
     this.resize();
    }, delayMs);
   };
   addEventListener('resize', scheduleResize);
   if (typeof ResizeObserver === 'function' && this.canvas?.parentElement) {
    this._ro = new ResizeObserver(scheduleResize);
    this._ro.observe(this.canvas.parentElement);
   }
   const trackPoint = (clientX, clientY, boost = 0) => {
    if (typeof clientX !== 'number' || typeof clientY !== 'number') return;
    if (innerWidth <= 860 && this._effectiveMotion() < 3) return;
    clearTimeout(this._mobPulseRelease);
    const rect = this._getBounds();
    const insideHost =
     clientX >= rect.left && clientX <= rect.right && clientY >= rect.top && clientY <= rect.bottom;
    if (!insideHost && boost <= 0) {
     this.pointerInside = false;
     return;
    }
    const nx = Math.max(0, Math.min(rect.width, clientX - rect.left));
    const ny = Math.max(0, Math.min(rect.height, rect.bottom - clientY));
    if (innerWidth <= 860 && boost >= 0.9 && this.followStrength < 0.08) {
     this.pointer[0] = nx;
     this.pointer[1] = ny;
    }
    const moveDist = Math.hypot(nx - this.targetPointer[0], ny - this.targetPointer[1]);
    this.targetPointer[0] = nx;
    this.targetPointer[1] = ny;
    this.pointerInside = true;
    this.pulse = Math.min(1, Math.max(this.pulse, boost) + Math.min(0.45, moveDist / 260));
    if (this._effectiveMotion() >= 3) {
     this._wakeFollowLoop();
    }
   };
   const onPointerTrack = (e) => {
    if (innerWidth <= 860 && e.pointerType === 'mouse' && !(e.buttons > 0) && e.type !== 'pointerdown') return;
    trackPoint(e.clientX, e.clientY, e.type === 'pointerdown' ? 1.0 : 0);
   };
   const releaseTouchFocus = () => {
    this.pointerInside = false;
   };
   addEventListener('pointerdown', (e) => {
    onPointerTrack(e);
   }, { passive: true });
   addEventListener('pointermove', onPointerTrack, { passive: true });
   addEventListener('pointerup', (e) => {
    if (innerWidth <= 860 || e.pointerType === 'touch') releaseTouchFocus();
   }, { passive: true });
   addEventListener('pointercancel', (e) => {
    if (innerWidth <= 860 || e.pointerType === 'touch') releaseTouchFocus();
   }, { passive: true });
   addEventListener('touchstart', (e) => {
    if (innerWidth > 860 || this._effectiveMotion() < 3) return;
    const t = e.touches?.[0];
    if (t) trackPoint(t.clientX, t.clientY, 1.0);
   }, { passive: true });
   addEventListener('touchmove', (e) => {
    if (innerWidth > 860 || this._effectiveMotion() < 3) return;
    const t = e.touches?.[0];
    if (t) trackPoint(t.clientX, t.clientY, 0);
   }, { passive: true });
   addEventListener('touchend', (e) => {
    if (!e.touches || e.touches.length === 0) releaseTouchFocus();
   }, { passive: true });
   addEventListener('touchcancel', releaseTouchFocus, { passive: true });
   document.addEventListener('pointerleave', () => {
    this.pointerInside = false;
   }, { passive: true });
   document.addEventListener('visibilitychange', () => this._syncLoop());
   this._rmMq = window.matchMedia?.('(prefers-reduced-motion: reduce)') || null;
   this._rmMq?.addEventListener?.('change', () => this._syncLoop());
   // 监听专注模式、安全修复模式、窗口失焦及知识网激活态，立即隐藏或休眠背景着色器避免双画布争抢 GPU
   this._focusMo = new MutationObserver(() => this._syncLoop());
   this._focusMo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-focus', 'data-safe-mode', 'data-bg-motion', 'class'] });
   if (document.body) {
    this._focusMo.observe(document.body, { attributes: true, attributeFilter: ['class', 'data-focus'] });
   }
   const graphEl = document.getElementById('view-graph');
   if (graphEl) {
    this._focusMo.observe(graphEl, { attributes: true, attributeFilter: ['class'] });
   }
  }
  this.resize();
  this.syncTheme();
  this._syncLoop();
  return true;
 }

 _compile(gl, type, src) {
  const sh = gl.createShader(type);
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
   console.error('[shader_bg] compile failed:', gl.getShaderInfoLog(sh));
   return null;
  }
  return sh;
 }

 _getBounds() {
  const host = this.canvas?.parentElement || this.canvas;
  if (host && typeof host.getBoundingClientRect === 'function') {
   const r = host.getBoundingClientRect();
   if (r.width > 1 && r.height > 1) {
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
   }
  }
  const w = Math.max(1, typeof innerWidth !== 'undefined' ? innerWidth : 1280);
  const h = Math.max(1, typeof innerHeight !== 'undefined' ? innerHeight : 800);
  return { left: 0, top: 0, right: w, bottom: h, width: w, height: h };
 }

 resize() {
  if (!this.gl) return;
  const rect = this._getBounds();
  const isMob = innerWidth <= 860;
  const cap = isMob ? 0.85 : 1.2;
  const dpr = Math.min(devicePixelRatio || 1, cap);
  const nextW = Math.max(1, Math.round(rect.width * dpr));
  const nextH = Math.max(1, Math.round(rect.height * dpr));
  this.viewW = rect.width;
  this.viewH = rect.height;
  this.dpr = dpr;
  if (this.canvas.width !== nextW || this.canvas.height !== nextH) {
   this.canvas.width = nextW;
   this.canvas.height = nextH;
  }
  this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
  if (this.motion < 3) {
   this.pointer = [rect.width * 0.56, rect.height * 0.48];
  }
  this.renderOnce();
 }

 syncTheme() {
  const cs = getComputedStyle(document.documentElement);
  this.dark = document.documentElement.dataset.theme === 'dark' ? 1 : 0;
  this.ink = hexRgb(cs.getPropertyValue('--ink'));
  this.accent = hexRgb(cs.getPropertyValue('--accent'));
  this.renderOnce();
 }

 configure({ motif, motion }) {
  this._configured = true;
  if (motif !== undefined) this.motif = motif;
  if (motion !== undefined) this.motion = Number(motion);
  this._syncLoop();
  this.renderOnce();
 }

 pulseFocus(clientX, clientY) {
  const rect = this._getBounds();
  const nx = Math.max(0, Math.min(rect.width, clientX - rect.left));
  const ny = Math.max(0, Math.min(rect.height, rect.bottom - clientY));
  this.targetPointer = [nx, ny];
  if (this._effectiveMotion() >= 3) {
   this.pointerInside = true;
   this.pulse = Math.max(this.pulse, 0.78);
   this._wakeFollowLoop();
   if (innerWidth <= 860) {
    clearTimeout(this._mobPulseRelease);
    this._mobPulseRelease = setTimeout(() => {
     this.pointerInside = false;
    }, 520);
   }
  }
 }

 _wakeFollowLoop() {
  this._followWakeUntil = performance.now() + 1800;
  if (!this.raf) {
   this._syncLoop();
  }
 }

 _isSafeMode() {
  return document.documentElement.dataset.safeMode === '1';
 }

 _isFocusMode() {
  return (
   document.documentElement.dataset.focus === '1' ||
   document.body?.classList?.contains('focus-mode') ||
   document.body?.dataset?.focus === '1'
  );
 }

 _effectiveMotion() {
  if (this._isSafeMode()) return 0;
  if (MOTIF_MAP[this.motif] === -1) return 0;
  if (this._rmMq?.matches || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) {
   return 0;
  }
  const motifCap = MOTIF_MAX_MOTION[this.motif] ?? 3;
  const raw = Math.max(0, Math.min(motifCap, Number(this.motion) || 0));
  if (innerWidth <= 860) {
   // 手机端：仅「圆反演网格」支持跟随触控 (3)，其余纹理保持静止 (0) / 轻柔 (1)
   if (raw >= 3 && MOTIF_MOBILE_FOLLOW[this.motif]) return 3;
   return raw >= 1 ? Math.min(1, motifCap) : 0;
  }
  return raw;
 }

 getDebugState() {
  const eff = this._effectiveMotion();
  return {
   motif: this.motif,
   configuredMotion: this.motion,
   effectiveMotion: eff,
   mobile: innerWidth <= 860,
   focusMode: this._isFocusMode(),
   safeMode: this._isSafeMode(),
   loopRunning: Boolean(this.raf),
   dark: this.dark,
  };
 }

 _syncLoop() {
  cancelAnimationFrame(this.raf);
  this.raf = 0;
  if (!this.gl || this.contextLost || document.hidden) return;
  const focus = this._isFocusMode();
  const safe = this._isSafeMode();
  if (this.canvas) this.canvas.style.opacity = focus || safe ? '0' : '';
  if (focus || safe || MOTIF_MAP[this.motif] === -1) {
   this.gl.clearColor(0, 0, 0, 0);
   this.gl.clear(this.gl.COLOR_BUFFER_BIT);
   return;
  }
  const isMob = innerWidth <= 860;
  const graphActive = document.getElementById('view-graph')?.classList.contains('active');
  const winInactive = !isMob && document.documentElement.classList.contains('is-window-inactive');
  if (graphActive) {
   return;
  }
  const effMotion = this._effectiveMotion();
  // 规则：
  // 0 关闭：画单帧静止（手机默认）；
  // 1 轻柔：慢速低功耗微动（桌面 45ms，手机 72ms）；
  // 2 标准流动：桌面正常流动 (1.05×)；
  // 3 跟随交互：桌面跟随鼠标；手机仅「圆反演网格」支持触控跟随（松手回弹后自动休眠省电）
  const shouldAnimate = effMotion > 0 && !winInactive;
  if (shouldAnimate) {
   const timeScale = isMob ? (effMotion >= 3 ? 0.65 : 0.38) : effMotion >= 3 ? 1.35 : effMotion === 2 ? 1.05 : 0.48;
   let lastDrawAt = 0;
   const tick = (now) => {
    const effNow = this._effectiveMotion();
    const graphNow = document.getElementById('view-graph')?.classList.contains('active');
    const inactiveNow = !isMob && document.documentElement.classList.contains('is-window-inactive');
    if (effNow <= 0 || document.hidden || this._isFocusMode() || graphNow || inactiveNow) {
     this.raf = 0;
     if (!graphNow) this.renderOnce();
     return;
    }
    const dist = Math.hypot(this.targetPointer[0] - this.pointer[0], this.targetPointer[1] - this.pointer[1]);
    const activeFollow = effNow >= 3 && (this.pointerInside || dist > 0.8 || this.followStrength > 0.015 || now < (this._followWakeUntil || 0));
    const minInterval = isMob ? (effNow >= 3 ? (activeFollow ? 28 : 72) : 72) : effNow >= 3 ? (activeFollow ? 22 : 40) : effNow === 1 ? 45 : 33;
    if (now - lastDrawAt >= minInterval) {
     lastDrawAt = now;
     if (effNow >= 3) {
      const lerp = isMob ? 0.22 : 0.15;
      this.pointer[0] += (this.targetPointer[0] - this.pointer[0]) * lerp;
      this.pointer[1] += (this.targetPointer[1] - this.pointer[1]) * lerp;
      const targetFollow = this.pointerInside ? 1.0 : 0.0;
      const ease = isMob ? (this.pointerInside ? 0.24 : 0.10) : 0.12;
      this.followStrength += (targetFollow - this.followStrength) * ease;
      this.pulse *= 0.90;
      if (isMob && !this.pointerInside && this.followStrength < 0.008 && this.pulse < 0.01 && now >= (this._followWakeUntil || 0)) {
       this.followStrength = 0;
       this.pulse = 0;
       this._draw((now - this.t0) * 0.001 * timeScale);
       this.raf = 0;
       return;
      }
     } else {
      const sec = (now - this.t0) * 0.001 * timeScale;
      const bw = this.viewW || this._getBounds().width;
      const bh = this.viewH || this._getBounds().height;
      this.pointer[0] = bw * (0.54 + 0.12 * Math.sin(sec * 0.42));
      this.pointer[1] = bh * (0.48 + 0.10 * Math.cos(sec * 0.34));
      this.followStrength += ((effNow > 0 ? 0.28 : 0.0) - this.followStrength) * 0.1;
      this.pulse *= 0.88;
     }
     this._draw((now - this.t0) * 0.001 * timeScale);
    }
    this.raf = requestAnimationFrame(tick);
   };
   this.raf = requestAnimationFrame(tick);
  } else {
   const bw = this.viewW || this._getBounds().width;
   const bh = this.viewH || this._getBounds().height;
   this.pointer = [bw * 0.56, bh * 0.48];
   this.renderOnce();
  }
 }

 renderOnce() {
  if (!this.gl || this.contextLost || this.gl.isContextLost?.()) return;
  try {
   if (this._isFocusMode() || MOTIF_MAP[this.motif] === -1) {
    this.gl.clearColor(0, 0, 0, 0);
    this.gl.clear(this.gl.COLOR_BUFFER_BIT);
    return;
   }
   const effMotion = this._effectiveMotion();
   const timeScale = effMotion >= 3 ? 1.35 : effMotion === 2 ? 1.05 : 0.48;
   this._draw(effMotion > 0 && innerWidth > 860 ? (performance.now() - this.t0) * 0.001 * timeScale : 0.0);
  } catch (err) {
   console.warn('[shader_bg] renderOnce fallback:', err?.message || err);
  }
 }

 _draw(sec) {
  const gl = this.gl;
  if (!gl || !this.prog || this.contextLost || gl.isContextLost?.()) return;
  const dpr = this.dpr || 1;
  const effMotion = this._effectiveMotion();
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT);
  gl.useProgram(this.prog);
  gl.uniform2f(this.u.u_res, this.canvas.width, this.canvas.height);
  gl.uniform2f(this.u.u_focus, this.pointer[0] * dpr, this.pointer[1] * dpr);
  gl.uniform1f(this.u.u_time, effMotion === 0 ? 0.0 : sec);
  gl.uniform1i(this.u.u_motif, MOTIF_MAP[this.motif] ?? 0);
  gl.uniform1i(this.u.u_dark, this.dark);
  gl.uniform3fv(this.u.u_ink, this.ink);
  gl.uniform3fv(this.u.u_accent, this.accent);
  const effFollow = effMotion === 0 ? 0.0 : effMotion >= 3 ? this.followStrength : 0.26;
  if (this.u.u_follow) gl.uniform1f(this.u.u_follow, effFollow);
  if (this.u.u_pulse) gl.uniform1f(this.u.u_pulse, this.pulse || 0.0);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
 }
}
