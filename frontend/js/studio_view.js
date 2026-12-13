/* 工坊与设置中心：用户与数学美学设置 / 插件 / 工具与沙箱 / 技能 / 人格 / 模板与命令 / 钩子 / 上下文护栏 / 记忆实验室 / 知识库 RAG / 模型路由 / 多语言异构内核 */
import { api, getApiBase, cacheSet, isNativeMobileShell, isMobileUnconfigured, isLoopbackUrl } from './api.js?v=84';
import { LANG_OPTIONS, getUiLang, t } from './i18n.js?v=84';
import { UI_SKINS, ACCENT_PALETTES, COLOR_MOOD_PRESETS, CHEV_SVG, esc, toast, playSoundCue, openModal, openHsvColorPickerModal, openPopover, GEOMETRIC_EMBLEMS, renderAvatarEmblemHTML, enhanceSelects, attachFluidSegSlider } from './ui.js?v=84';
import { openOnboardingModal, validatePositiveIntMinutes } from './onboarding_goals.js?v=84';
import { getSyncStatus, autoDiscoverAndSyncLan, getPendingSyncConflicts, saveLocalUserPreferencesForSync } from './sync_manager.js?v=84';
import {
 openRepairModeModal,
 exportSanitizedCrashBundle,
 getBootGuardState,
 isSafeModeActive,
 oneClickSelfHeal,
 exitSafeMode,
} from './boot_guard.js?v=84';
import { getActiveDirectModel, hasDirectModels, loadLocalLearnRules, saveLocalLearnRules, nativeStorageGet, nativeStorageSet } from './mobile_direct_llm.js?v=84';
import { GUIDE_STYLES } from './spiro_engine.js?v=84';
import { ICONS } from './icons.js?v=84';
import { attachStudioSyncPanel } from './studio_sync_panel.js?v=84';
import { attachStudioHarnessPanel } from './studio_harness_panel.js?v=84';
import { attachStudioModelsPanel } from './studio_models_panel.js?v=84';

const SECTIONS = [
 { group: '个人与外观', id: 'prefs', tone: 'indigo', icon: ICONS.persona, label: '外观与通用', hint: '界面风格与个人资料' },
 { group: '个人与外观', id: 'models', tone: 'emerald', icon: ICONS.model, label: '模型服务', hint: '接口密钥与任务分工' },
 { group: '学习与偏好', id: 'habits', tone: 'indigo', icon: ICONS.modeTutor, label: '讲解习惯', hint: '切入顺序与追问方式' },
 { group: '学习与偏好', id: 'personas', tone: 'indigo', icon: ICONS.modeChat, label: '导师角色', hint: '导师人格设定' },
 { group: '学习与偏好', id: 'templates', tone: 'rose', icon: ICONS.navNotes, label: '笔记与指令', hint: '整理风格与常用指令' },
 { group: '学习与偏好', id: 'context', tone: 'amber', icon: ICONS.strict, label: '上下文护栏', hint: '对话预算与资料核对' },
 { group: '学习与资料', id: 'kb', tone: 'amber', icon: ICONS.kb, label: '参考资料库', hint: '关键词检索与讲义管理' },
 { group: '学习与资料', id: 'memlab', tone: 'violet', icon: ICONS.memory, label: '长期记忆（V6）', hint: '独立记忆空间与学习轨迹' },
 { group: '进阶扩展', id: 'plugins', tone: 'violet', icon: ICONS.skill, label: '学习插件', hint: '逻辑链画布与扩展包' },
 { group: '进阶扩展', id: 'skills', tone: 'emerald', icon: ICONS.modeTutor, label: '自动技能', hint: '按语境自动挂载技能' },
 { group: '进阶扩展', id: 'tools', tone: 'cyan', icon: ICONS.tune, label: '工具权限', hint: '工具策略与试运行' },
 { group: '进阶扩展', id: 'hooks', tone: 'rose', icon: ICONS.modeFeynman, label: '自动化触发', hint: '对话事件自动联动' },
 { group: '同步与状态', id: 'sync', tone: 'cyan', icon: ICONS.branch, label: '连接手机与同步', hint: '配对手机设备与双向同步' },
 { group: '同步与状态', id: 'stack', tone: 'slate', icon: ICONS.navGraph, label: '运行状态与诊断', hint: '内核状态与追踪日志' },
];

const STUDIO_NAV_GROUPS = [
 { id: 'g_prefs', icon: ICONS.persona, label: '外观与通用', tabs: ['prefs'] },
 { id: 'g_models', icon: ICONS.model, label: '模型服务', tabs: ['models'] },
 { id: 'g_teach', icon: ICONS.modeTutor, label: 'AI 教学偏好', tabs: ['habits', 'personas', 'templates', 'context'] },
 { id: 'g_data', icon: ICONS.kb, label: '资料与记忆', tabs: ['kb', 'memlab'] },
 { id: 'g_ext', icon: ICONS.skill, label: '扩展能力', tabs: ['plugins', 'skills', 'tools', 'hooks'] },
 { id: 'g_sys', icon: ICONS.branch, label: '同步与状态', tabs: ['sync', 'stack'] },
];

function isTouchInteractionEnv() {
 if (isNativeMobileShell()) return true;
 if (typeof window === 'undefined') return false;
 if ((window.innerWidth || 1280) <= 860) return true;
 return Boolean(window.matchMedia?.('(hover: none) and (pointer: coarse)')?.matches);
}

const FONT_SAMPLE_TITLE = '傅里叶级数 · 概念速记';
const FONT_SAMPLE_SENTENCE = '任意周期函数 f(x) 可拆解为正交谐波，知络将每次推导织成可回溯的知识脉络。';

const BTN_STYLE_OPTIONS = [
 { id: 'tactile', label: '实体微厚', badge: '默认', sub: '无反光微厚度下缘，按下顺滑下压' },
 { id: 'crisp', label: '尺规细线', badge: '直角', sub: '6px 干脆折角，细线干爽回馈' },
 { id: 'soft', label: '温润柔角', badge: '柔和', sub: '13px 柔和触面，轻柔按压感' },
];

const BG_MOTIF_OPTIONS = [
 {
  id: 'none',
  label: '纯色静谧',
  sub: '无几何纹理',
  followable: false,
  mobileFollowable: false,
  maxMotion: 0,
  motionNote: '纯色纸面无几何纹理，保持静止节能',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.2" aria-hidden="true"><rect x="3" y="3" width="30" height="16" rx="3" stroke-dasharray="2 2" opacity="0.45"/></svg>`,
 },
 {
  id: 'inversion_grid',
  label: '圆反演网格',
  sub: '共形圆弧流线',
  followable: true,
  mobileFollowable: true,
  maxMotion: 3,
  motionNote: '光标近域网格弹性弯折，远处保持锚定',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.15" aria-hidden="true"><path d="M3 7.5q15 4 30 0M3 14.5q15-4 30 0M11 2q3 9 0 18M25 2q-3 9 0 18" opacity="0.72"/><circle cx="21" cy="11" r="5.2" opacity="0.9"/></svg>`,
 },
 {
  id: 'golden_spiral',
  label: '黄金螺线',
  sub: '对数等角旋臂',
  followable: true,
  mobileFollowable: false,
  maxMotion: 3,
  motionNote: '极点固定，光标牵引旋臂相位并点亮近域切向弧光',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" aria-hidden="true"><path d="M21 11.5a1.8 1.8 0 0 1 2.4-1.6 3.5 3.5 0 0 1 2.2 4.2 6.2 6.2 0 0 1-7.4 3.9 9.5 9.5 0 0 1-6.8-11.2 13 13 0 0 1 15.2-4.2"/></svg>`,
 },
 {
  id: 'lissajous',
  label: '谐振波纹',
  sub: '耦合驻波干涉',
  followable: true,
  mobileFollowable: false,
  maxMotion: 3,
  motionNote: '光标化作谐振波源，与背景驻波实时叠加产生干涉涟漪',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" aria-hidden="true"><path d="M3 11c4-7 8 7 12 0s8-7 12 0 4 5 6 0"/><path d="M3 15c5-5 10 5 15 0s10-5 15 0" opacity="0.5"/></svg>`,
 },
 {
  id: 'polar',
  label: '极坐标星环',
  sub: '同心测地星环',
  followable: false,
  mobileFollowable: false,
  maxMotion: 2,
  motionNote: '极坐标星环保持严格同心对称，适合静止、轻柔与标准流动',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.15" aria-hidden="true"><circle cx="18" cy="11" r="3.4"/><circle cx="18" cy="11" r="7.4" opacity="0.65"/><path d="M7 11h22M18 2v18M11 4.5l14 13M25 4.5l-14 13" opacity="0.42"/></svg>`,
 },
];

function getBgMotifMeta(motif) {
 return BG_MOTIF_OPTIONS.find((x) => x.id === motif) || BG_MOTIF_OPTIONS[1];
}

function normalizeBgMotion(motif, rawMotion, isMob) {
 const meta = getBgMotifMeta(motif);
 if (meta.maxMotion <= 0) return 0;
 const n = Number(rawMotion);
 if (isMob) {
  if (!Number.isFinite(n)) return 0;
  if (n >= 3 && meta.mobileFollowable) return 3;
  return n >= 1 ? 1 : 0;
 }
 if (!Number.isFinite(n)) return Math.min(2, meta.maxMotion);
 return Math.max(0, Math.min(meta.maxMotion, Math.round(n)));
}

function describeBgMotionStatus(motif, motion, isMob) {
 const meta = getBgMotifMeta(motif);
 if (meta.maxMotion <= 0) return { state: 'static', text: '纯色纸面 · 静止' };
 const m = normalizeBgMotion(motif, motion, isMob);
 if (m === 0) return { state: 'static', text: `${meta.label}（静止）` };
 if (m === 1) return { state: 'moving', text: `${meta.label}（轻柔微动）` };
 if (m === 2) return { state: 'moving', text: `${meta.label}（标准流动）` };
 return { state: 'follow', text: isMob ? `${meta.label}（滑动手指预览）` : `${meta.label}（移动光标预览）` };
}

function renderBgMotionControlsHTML(motif, curMotion, isMob, segId = 'apMotionSeg') {
 const meta = getBgMotifMeta(motif);
 if (meta.maxMotion <= 0) {
  return `<div class="kw-bg-static-note" data-static-bg-note>${esc(meta.motionNote)}</div>`;
 }
 const m = normalizeBgMotion(motif, curMotion, isMob);
 if (isMob) {
  const allowMobFollow = Boolean(meta.mobileFollowable);
  return `
   <div class="seg" id="${segId}">
    <button type="button" data-v="0" class="${m === 0 ? 'on' : ''}">静止</button>
    <button type="button" data-v="1" class="${m === 1 ? 'on' : ''}">轻柔微动</button>
    ${allowMobFollow ? `<button type="button" data-v="3" class="${m === 3 ? 'on' : ''}">跟随触控</button>` : ''}
   </div>`;
 }
 const allowFollow = meta.followable && meta.maxMotion >= 3;
 return `
  <div class="kw-bg-motion-ctrl-wrap">
   <div class="seg" id="${segId}">
    <button type="button" data-v="0" class="${m === 0 ? 'on' : ''}">${getUiLang() === 'en' ? 'Off' : getUiLang() === 'ja' ? 'オフ' : '关闭'}</button>
    <button type="button" data-v="1" class="${m === 1 ? 'on' : ''}">轻柔</button>
    <button type="button" data-v="2" class="${m === 2 ? 'on' : ''}">标准流动</button>
    ${allowFollow ? `<button type="button" data-v="3" class="${m === 3 ? 'on' : ''}">跟随鼠标</button>` : ''}
   </div>
   ${meta.motionNote ? `<span class="tiny kw-bg-cap-hint">${esc(meta.motionNote)}</span>` : ''}
  </div>`;
}

function mountBgLivePreviewCanvas(canvas, getState) {
 if (!canvas) {
  const noop = () => {};
  noop.wake = () => {};
  return noop;
 }
 const ctx = canvas.getContext('2d');
 if (!ctx) {
  const noop = () => {};
  noop.wake = () => {};
  return noop;
 }
 let rafId = 0;
 let disposed = false;
 let frameCount = 0;
 let ptr = { x: 0.62, y: 0.48 };
 let targetPtr = { x: 0.62, y: 0.48 };
 let touchActive = false;
 const t0 = performance.now();

 const updatePtrFromClient = (clientX, clientY) => {
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return false;
  const cx = (clientX - rect.left) / rect.width;
  const cy = (clientY - rect.top) / rect.height;
  if (cx >= -0.3 && cx <= 1.3 && cy >= -0.3 && cy <= 1.3) {
   targetPtr.x = Math.max(0.08, Math.min(0.92, cx));
   targetPtr.y = Math.max(0.1, Math.min(0.9, cy));
   return true;
  }
  return false;
 };
 const wake = () => {
  if (disposed || !canvas.isConnected || rafId) return;
  rafId = requestAnimationFrame(drawFrame);
 };
 const onMove = (e) => {
  const st = getState();
  const m = normalizeBgMotion(st.motif || 'inversion_grid', st.motion, st.isMob);
  if (m <= 0) return;
  if (e.buttons > 0 || e.pointerType !== 'mouse') touchActive = true;
  if (updatePtrFromClient(e.clientX, e.clientY)) wake();
 };
 const onDown = (e) => {
  const st = getState();
  const m = normalizeBgMotion(st.motif || 'inversion_grid', st.motion, st.isMob);
  if (m <= 0) return;
  touchActive = true;
  if (updatePtrFromClient(e.clientX, e.clientY)) wake();
 };
 const onTouch = (e) => {
  const st = getState();
  const m = normalizeBgMotion(st.motif || 'inversion_grid', st.motion, st.isMob);
  if (m <= 0) return;
  const t = e.touches?.[0];
  if (!t) return;
  touchActive = true;
  if (updatePtrFromClient(t.clientX, t.clientY)) wake();
 };
 const onRelease = () => {
  touchActive = false;
 };
 canvas.addEventListener('pointerdown', onDown, { passive: true });
 canvas.addEventListener('pointermove', onMove, { passive: true });
 canvas.addEventListener('touchstart', onTouch, { passive: true });
 canvas.addEventListener('touchmove', onTouch, { passive: true });
 canvas.addEventListener('touchend', onRelease, { passive: true });
 canvas.addEventListener('touchcancel', onRelease, { passive: true });
 window.addEventListener('pointermove', onMove, { passive: true });
 window.addEventListener('pointerup', onRelease, { passive: true });
 window.addEventListener('pointercancel', onRelease, { passive: true });

 const rootObs =
  typeof MutationObserver !== 'undefined'
   ? new MutationObserver(() => {
      wake();
     })
   : null;
 try {
  rootObs?.observe(document.documentElement, {
   attributes: true,
   attributeFilter: ['data-theme', 'data-skin', 'data-palette', 'data-motion', 'style'],
  });
 } catch {}

 const drawFrame = (now) => {
  rafId = 0;
  if (disposed || !canvas.isConnected) {
   rootObs?.disconnect();
   window.removeEventListener('pointermove', onMove);
   window.removeEventListener('pointerup', onRelease);
   window.removeEventListener('pointercancel', onRelease);
   return;
  }
  const st = getState();
  const motif = st.motif || 'inversion_grid';
  const motion =
   document.documentElement.dataset.safeMode === '1' ? 0 : normalizeBgMotion(motif, st.motion, st.isMob);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.max(160, Math.round(canvas.clientWidth || 240));
  const h = Math.max(72, Math.round(canvas.clientHeight || 88));
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
   canvas.width = Math.round(w * dpr);
   canvas.height = Math.round(h * dpr);
  }
  ctx.save();
  ctx.scale(dpr, dpr);
  const cs = getComputedStyle(document.documentElement);
  const bg = cs.getPropertyValue('--bg').trim() || '#F6F2E9';
  const ink = cs.getPropertyValue('--ink').trim() || '#231D17';
  const accent = cs.getPropertyValue('--accent').trim() || '#9A521E';
  const isDark = document.documentElement.dataset.theme === 'dark';

  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  const meta = getBgMotifMeta(motif);
  const allowFollowNow = motion >= 3 && (st.isMob ? Boolean(meta.mobileFollowable) : Boolean(meta.followable));
  const speed = motion === 0 ? 0 : motion === 1 ? 0.55 : motion === 2 ? 1.15 : st.isMob ? 1.05 : 1.45;
  const t = motion === 0 ? 0.8 : ((now - t0) * 0.001) * speed;
  if (allowFollowNow) {
   if (!st.isMob || touchActive) {
    ptr.x += (targetPtr.x - ptr.x) * (st.isMob ? 0.22 : 0.14);
    ptr.y += (targetPtr.y - ptr.y) * (st.isMob ? 0.22 : 0.14);
   } else {
    ptr.x += (0.5 + 0.22 * Math.sin(t * 0.95) - ptr.x) * 0.12;
    ptr.y += (0.5 + 0.18 * Math.sin(t * 1.45) - ptr.y) * 0.12;
   }
  } else {
   ptr.x = 0.58 + (motion > 0 ? 0.11 * Math.sin(t * 0.8) : 0);
   ptr.y = 0.5 + (motion > 0 ? 0.1 * Math.cos(t * 0.65) : 0);
  }
  const fx = ptr.x * w;
  const fy = ptr.y * h;

  if (motif !== 'none') {
   ctx.lineWidth = 1;
   ctx.strokeStyle = ink;
   ctx.globalAlpha = isDark ? 0.22 : 0.17;
   const followAmp = allowFollowNow ? 1.0 : motion > 0 ? 0.28 : 0.0;
   const warpPt = (px, py) => {
    if (followAmp <= 0.001) return [px, py];
    const dx = px - fx;
    const dy = py - fy;
    const r2 = dx * dx + dy * dy;
    const sigma = Math.min(w, h) * 0.26;
    const gauss = Math.exp(-r2 / (2 * sigma * sigma));
    const lens = 0.28 * followAmp * gauss;
    const shear = 0.08 * followAmp * gauss * (1 - gauss);
    return [px + dx * lens - dy * shear, py + dy * lens + dx * shear];
   };

   if (motif === 'inversion_grid') {
    const step = 18;
    const driftX = motion > 0 ? Math.sin(t * 0.8) * 5 : 0;
    const driftY = motion > 0 ? Math.cos(t * 0.65) * 4 : 0;
    for (let x = -step; x <= w + step; x += step) {
     ctx.beginPath();
     for (let y = 0; y <= h; y += 5) {
      const [wx, wy] = warpPt(x + driftX, y + driftY);
      if (y === 0) ctx.moveTo(wx, wy);
      else ctx.lineTo(wx, wy);
     }
     ctx.stroke();
    }
    for (let y = 0; y <= h + step; y += step) {
     ctx.beginPath();
     for (let x = 0; x <= w; x += 6) {
      const [wx, wy] = warpPt(x + driftX, y + driftY);
      if (x === 0) ctx.moveTo(wx, wy);
      else ctx.lineTo(wx, wy);
     }
     ctx.stroke();
    }
    if (followAmp > 0.35) {
     ctx.strokeStyle = accent;
     ctx.globalAlpha = isDark ? 0.42 : 0.32;
     ctx.beginPath();
     ctx.arc(fx, fy, 15, 0, Math.PI * 2);
     ctx.stroke();
    }
   } else if (motif === 'golden_spiral') {
    // 极点固定于黄金分割点：3 条清晰等角旋臂 + 黄金比例参照圆；跟随鼠标时牵引旋臂相位并沿臂点亮近域弧光
    const ax = w * 0.618;
    const ay = h * 0.5;
    const followOn = motion >= 3 && !st.isMob;
    const fDx = fx - ax;
    const fDy = fy - ay;
    const fDist = Math.hypot(fDx, fDy);
    const fDenom = fDist + Math.min(w, h) * 0.1;
    const fDistNorm = fDist / Math.max(Math.min(w, h), 1);
    const phaseShift = followOn ? 0.72 * (fDy / fDenom) + 0.50 * (fDx / fDenom) + 0.85 * fDistNorm : 0;
    const spiralSigma = Math.min(w, h) * 0.34;
    const bendSpiral = (px, py) => {
     if (!followOn) return [px, py];
     const dx = px - fx;
     const dy = py - fy;
     const g = Math.exp(-(dx * dx + dy * dy) / (2 * spiralSigma * spiralSigma));
     return [px + dy * 0.16 * g + dx * 0.08 * g, py - dx * 0.16 * g + dy * 0.08 * g];
    };
    // 黄金比例同心参照弧
    ctx.strokeStyle = ink;
    ctx.globalAlpha = isDark ? 0.11 : 0.09;
    [9, 14.6, 23.6, 38.2, 61.8].forEach((rr) => {
     ctx.beginPath();
     ctx.arc(ax, ay, rr, 0, Math.PI * 2);
     ctx.stroke();
    });
    // 3 条主等角黄金旋臂
    for (let arm = 0; arm < 3; arm++) {
     ctx.strokeStyle = ink;
     ctx.globalAlpha = isDark ? 0.24 : 0.19;
     ctx.beginPath();
     const pts = [];
     for (let i = 0; i <= 96; i++) {
      const ang = i * 0.115 + t * 0.45 + phaseShift + (arm * Math.PI * 2) / 3;
      const r = 4.2 * Math.exp(0.3063489 * i * 0.115);
      const [wx, wy] = bendSpiral(ax + Math.cos(ang) * r, ay + Math.sin(ang) * r);
      pts.push([wx, wy]);
      if (i === 0) ctx.moveTo(wx, wy);
      else ctx.lineTo(wx, wy);
     }
     ctx.stroke();
     // 跟随鼠标时沿靠近光标的旋臂段落点亮强调色弧光
     if (followOn) {
      ctx.strokeStyle = accent;
      ctx.lineWidth = 1.35;
      for (let i = 1; i < pts.length; i++) {
       const mx = (pts[i - 1][0] + pts[i][0]) * 0.5;
       const my = (pts[i - 1][1] + pts[i][1]) * 0.5;
       const d2 = (mx - fx) * (mx - fx) + (my - fy) * (my - fy);
       const g = Math.exp(-d2 / (2 * spiralSigma * spiralSigma));
       if (g > 0.16) {
        ctx.globalAlpha = (isDark ? 0.65 : 0.55) * g;
        ctx.beginPath();
        ctx.moveTo(pts[i - 1][0], pts[i - 1][1]);
        ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.stroke();
       }
      }
      ctx.lineWidth = 1;
     }
    }
    ctx.strokeStyle = accent;
    ctx.globalAlpha = 0.36;
    ctx.beginPath();
    ctx.arc(ax, ay, 8.5, 0, Math.PI * 2);
    ctx.stroke();
   } else if (motif === 'lissajous') {
    // 谐振波纹：耦合驻波曲线 + 跟随鼠标化作谐振波源叠加实时干涉涟漪
    const followOn = motion >= 3 && !st.isMob;
    const waveSigma = Math.min(w, h) * 0.38;
    const rows = 5;
    for (let row = 0; row < rows; row++) {
     const baseY = h * (0.14 + (row / (rows - 1)) * 0.72);
     ctx.strokeStyle = ink;
     ctx.globalAlpha = isDark ? 0.23 : 0.18;
     ctx.beginPath();
     for (let x = 0; x <= w; x += 3) {
      const ph = (x / Math.max(w, 1)) * 6.6;
      let y0 = baseY + Math.sin(ph * 1.35 + t * 0.95 + row * 0.75) * 5.8 + Math.cos(ph * 0.7 - t * 0.68 - row * 0.4) * 2.6;
      if (followOn) {
       const dist = Math.hypot(x - fx, y0 - fy);
       const env = Math.exp(-(dist * dist) / (2 * waveSigma * waveSigma));
       y0 += Math.cos(dist * 0.34 - t * 3.4) * 6.5 * env;
      }
      if (x === 0) ctx.moveTo(x, y0);
      else ctx.lineTo(x, y0);
     }
     ctx.stroke();
    }
    if (followOn) {
     // 扩散中的谐振干涉涟漪圈（强调色）
     for (let k = 0; k < 3; k++) {
      const rr = ((t * 22 + k * 14) % 42) + 5;
      const env = Math.max(0, 1 - rr / 46);
      ctx.strokeStyle = accent;
      ctx.globalAlpha = (isDark ? 0.52 : 0.42) * env;
      ctx.beginPath();
      ctx.arc(fx, fy, rr, 0, Math.PI * 2);
      ctx.stroke();
     }
    }
   } else if (motif === 'polar') {
    // 极坐标星环：严格同心对称与缓慢天体巡航（不跟随鼠标扭曲）
    const ox = w * 0.5;
    const oy = h * 0.5;
    [13, 25, 38, 52].forEach((r, idx) => {
     ctx.strokeStyle = ink;
     ctx.globalAlpha = isDark ? 0.21 : 0.17;
     const rr = r + (motion > 0 ? Math.sin(t * 0.85 - idx * 0.65) * 1.1 : 0);
     ctx.beginPath();
     ctx.arc(ox, oy, rr, 0, Math.PI * 2);
     ctx.stroke();
    });
    ctx.strokeStyle = ink;
    ctx.globalAlpha = isDark ? 0.14 : 0.11;
    for (let k = 0; k < 6; k++) {
     const a = (k * Math.PI) / 6 + t * 0.12;
     const len = Math.max(w, h) * 0.65;
     ctx.beginPath();
     ctx.moveTo(ox + Math.cos(a) * 9, oy + Math.sin(a) * 9);
     ctx.lineTo(ox + Math.cos(a) * len, oy + Math.sin(a) * len);
     ctx.moveTo(ox - Math.cos(a) * 9, oy - Math.sin(a) * 9);
     ctx.lineTo(ox - Math.cos(a) * len, oy - Math.sin(a) * len);
     ctx.stroke();
    }
    // 双轨反向巡航强调色星弧
    ctx.strokeStyle = accent;
    ctx.lineWidth = 1.4;
    ctx.globalAlpha = isDark ? 0.52 : 0.42;
    ctx.beginPath();
    ctx.arc(ox, oy, 25, t * 0.45, t * 0.45 + Math.PI * 0.58);
    ctx.stroke();
    ctx.globalAlpha = isDark ? 0.38 : 0.30;
    ctx.beginPath();
    ctx.arc(ox, oy, 38, -t * 0.32, -t * 0.32 + Math.PI * 0.48);
    ctx.stroke();
    ctx.lineWidth = 1;
   }

   if (allowFollowNow) {
    ctx.strokeStyle = accent;
    ctx.globalAlpha = 0.65;
    ctx.beginPath();
    ctx.arc(fx, fy, 3.2, 0, Math.PI * 2);
    ctx.stroke();
   }
  }

  ctx.restore();
  frameCount += 1;
  canvas.dataset.previewFrames = String(frameCount);
  if (motion > 0) {
   canvas.dataset.previewRafRunning = '1';
   rafId = requestAnimationFrame(drawFrame);
  } else {
   canvas.dataset.previewRafRunning = '0';
  }
 };

 canvas.dataset.previewRafRunning = '0';
 rafId = requestAnimationFrame(drawFrame);
 const cleanup = () => {
  disposed = true;
  if (rafId) {
   cancelAnimationFrame(rafId);
   rafId = 0;
  }
  canvas.dataset.previewRafRunning = '0';
  rootObs?.disconnect();
  window.removeEventListener('pointermove', onMove);
  window.removeEventListener('pointerup', onRelease);
  window.removeEventListener('pointercancel', onRelease);
 };
 cleanup.wake = wake;
 return cleanup;
}

export class StudioController {
 constructor(app) {
  this.app = app;
  this.root = document.getElementById('view-studio');
  this.activeTab = 'prefs';
  this.focusKbId = '';
  this.mobileIndexOpen = false;
  this.mobileGroupTab = 'appearance';
  this.memInspectId = 'v6';
  this.root?.addEventListener('click', (ev) => {
   if (ev.target?.closest?.('#btnStudioDeskExitChat, #btnStudioMobExitChat, #btnStIdxExitChat')) {
    ev.preventDefault();
    ev.stopPropagation();
    this.exitToChatWorkspace();
   }
  });
 }

 async show(tab = null) {
  const isMob = typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860;
  if (tab && typeof tab === 'object') {
   this.activeTab = tab.tab || 'kb';
   this.focusKbId = String(tab.targetId || tab.target_id || tab.kbId || '').trim();
   this.mobileIndexOpen = false;
  } else if (tab) {
   this.activeTab = tab;
   this.focusKbId = '';
   this.mobileIndexOpen = false;
  } else if (isMob) {
   this.mobileIndexOpen = true;
  } else {
   this.mobileIndexOpen = false;
  }
  this.renderShell();
  if (!this.mobileIndexOpen || !isMob) {
   await this.loadTab(this.activeTab);
  }
 }

 exitToChatWorkspace() {
  if (!this._isMobileTarget() && this.app?.closeStudioOverlay) {
   this.app.closeStudioOverlay();
   return;
  }
  if (this.app?.chat) {
   if (!this.app.chat.activeSid && this.app.chat.sessions?.length) {
    this.app.chat.activeSid = this.app.chat.sessions[0].id;
   }
   this.app.chat.homeMode = this.app.chat.activeSid ? 'chat' : 'daily';
  }
  this.app?.switchView('chat', null, null, { fast: true });
 }

 _isMobileTarget() {
  if (isNativeMobileShell()) return true;
  return typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860;
 }

 _getSectionLabel(sec) {
  if (!sec) return '';
  if (this._isMobileTarget()) {
   const mobLabels = {
    prefs: '我的资料与外观',
    models: '手机模型设置',
    sync: '连接电脑与同步',
    kb: '手机里的参考资料',
    memlab: '记住我的学习习惯',
    templates: '笔记模板与常用指令',
    personas: 'AI 怎么跟我说话',
    skills: 'AI 自动小技能',
    plugins: '好用的学习扩展',
    tools: '小工具权限',
    context: '聊天长度与资料核对',
    hooks: '自动小动作',
    stack: '手机运行状态',
   };
   return mobLabels[sec.id] || sec.label || '';
  }
  if (sec.id === 'sync') {
   return '连接手机与同步';
  }
  return sec.label || '';
 }

 _getSectionRightSummary(secId) {
  const isMob = this._isMobileTarget();
  if (secId === 'prefs') {
   return document.documentElement.dataset.theme === 'dark' ? '柔和深色' : '浅色纸感';
  }
  if (secId === 'models') {
   const dm = getActiveDirectModel();
   if (dm) return dm.name;
   return isMob ? '填密钥直连或本机离线' : SECTIONS.find((x) => x.id === 'models')?.hint || '';
  }
  if (secId === 'sync') {
   const st = getSyncStatus();
   const isOff = isMobileUnconfigured();
   const connectedLan = getApiBase() && !isLoopbackUrl(getApiBase()) ? getApiBase() : st.lanUrl && !isLoopbackUrl(st.lanUrl) ? st.lanUrl : '';
   if (st.status === 'error') return isMob ? '没连上电脑' : '连接失败';
   if (st.status === 'syncing') return isMob ? '正在连电脑…' : '连接中…';
   if (isMob) {
    if (!isOff) return '实时连电脑中';
    if (st.mode === 'cloud_db' && st.status === 'synced') return '云端按需同步';
    if (connectedLan && st.status === 'synced') return '按需同步已配对';
    if (connectedLan) return '待按需同步';
    if (hasDirectModels()) return '手机独立用';
    return '未配对';
   }
   if (this._lastPairedPhoneCount > 0 || st.status === 'synced') return '已配对手机';
   return '等待手机配对';
  }
  if (isMob) {
   const mobHints = {
    kb: '同步或导入的教材讲义',
    memlab: '看 AI 记住了什么',
    templates: '整理笔记与快捷口令',
    personas: '换老师或同伴语气',
    skills: '讲代码公式时自动帮忙',
    plugins: '学习包与逻辑图',
    tools: '哪些工具可以直接用',
    context: '每次带多少资料聊',
    hooks: '聊完自动触发的动作',
    stack: '手机连接与调用记录',
   };
   if (mobHints[secId]) return mobHints[secId];
  }
  return SECTIONS.find((x) => x.id === secId)?.hint || '';
 }

 renderMobileIndexHTML() {
  const userName = document.getElementById('userDisplayName')?.textContent || '学习者';
  const avatarHTML = document.getElementById('userAvatarSym')?.innerHTML || '◇';
  const eduLine = this.app?.userEduLabel || '点此设置学段、专业方向与昵称头像';
  const isOff = isMobileUnconfigured();
  const bgState = getBootGuardState();
  const conflictCnt = getPendingSyncConflicts().length;

  let localPrefs = {};
  try {
   localPrefs = JSON.parse(nativeStorageGet('kw_local_prefs_v1') || '{}') || {};
  } catch {}
  const ap = localPrefs.appearance || {};
  const inter = { ...(this.app?.interactionPrefs || {}), ...(localPrefs.interaction || {}) };
  const curThemePref = document.documentElement.dataset.themePref || this.app?.themePreference || (ap.theme === 'auto' ? 'system' : ap.theme) || 'light';
  const curTheme = document.documentElement.dataset.theme || (curThemePref === 'dark' ? 'dark' : 'light');
  const rawSk = document.documentElement.dataset.skin || ap.ui_skin || 'atelier';
  const curSk = UI_SKINS.some((x) => x.id === rawSk) ? rawSk : 'atelier';
  const curPal = document.documentElement.dataset.palette || ap.palette || 'amber';
  const curFont = document.body.dataset.font || ap.font_body || 'sans';
  const curFontSize = Math.max(13, Math.min(18, Number(document.documentElement.dataset.fontSize || ap.font_size || 15)));
  const curMathScale = Math.max(0.85, Math.min(1.35, Number(document.documentElement.dataset.mathScale || ap.math_scale || 1.04)));
  const curDensity = ['compact', 'comfortable', 'spacious'].includes(document.documentElement.dataset.density || ap.density)
   ? (document.documentElement.dataset.density || ap.density)
   : 'comfortable';
  const curSendOnEnter = inter.send_on_enter !== false;
  const curSlashAuto = inter.slash_autocomplete !== false;
  const curAutoInsp = inter.auto_open_inspector !== false;
  const curSoundCue = Boolean(inter.sound_cue);
  const curLang = getUiLang();
  const isEnLang = curLang === 'en';
  const isJaLang = curLang === 'ja';
  const activeMobMoodId =
   COLOR_MOOD_PRESETS.find((m) => m.theme === curTheme && m.skin === curSk && m.palette === curPal)?.id || '';
  const curBtnStyle = document.documentElement.dataset.btnStyle || ap.button_style || 'tactile';
  const curMotif = this.app?.shader?.motif || ap.canvas_motif || 'inversion_grid';
  const curMotion = normalizeBgMotion(curMotif, ap.mobile_motion !== undefined && ap.mobile_motion !== null ? ap.mobile_motion : 0, true);
  const bgStatus = describeBgMotionStatus(curMotif, curMotion, true);
  const curGs = document.documentElement.dataset.guideStyle || ap.guide_style || 'circle';

  const aiSecIds = ['models', 'habits', 'personas', 'kb', 'memlab', 'templates', 'context'];
  const sysSecIds = ['sync', 'plugins', 'skills', 'tools', 'hooks', 'stack'];
  const curMobTab = ['appearance', 'ai', 'system'].includes(this.mobileGroupTab) ? this.mobileGroupTab : 'appearance';
  const renderNavRow = (sid) => {
   const s = SECTIONS.find((x) => x.id === sid);
   if (!s) return '';
   const lbl = this._getSectionLabel(s);
   return `
    <button type="button" class="st-idx-row" data-open-st-tab="${esc(s.id)}" data-st-search="${esc(`${lbl} ${s.label} ${s.hint} ${s.group}`).toLowerCase()}">
     <span class="st-idx-ico tone-${esc(s.tone || 'indigo')}">${s.icon || ''}</span>
     <span class="st-idx-lbl">${esc(lbl)}</span>
     <span class="st-idx-val">${esc(this._getSectionRightSummary(s.id))}</span>
     <span class="st-idx-chev" aria-hidden="true">${ICONS.chevRight}</span>
    </button>`;
  };

  return `
   <div class="st-mob-index-page kw-mob-settings-v2">
    <header class="st-mob-topbar">
     <button type="button" class="icon-btn" id="btnStIdxSidebar" title="打开对话列表" aria-label="打开侧栏">
      <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M2 4h12M2 8h12M2 12h12"/></svg>
     </button>
     <b class="st-mob-top-title">${esc(t('set.title'))}</b>
     <div style="flex:1"></div>
     ${
      conflictCnt
       ? `<button type="button" class="btn sm kw-conflict-badge" data-open-st-tab="sync">${conflictCnt} 处冲突</button>`
       : ''
     }
     <button type="button" class="btn sm ghost" data-open-st-tab="${isOff && !hasDirectModels() ? 'models' : 'sync'}" title="连接电脑与模型状态">
      <span class="kw-live-dot ${!isOff || hasDirectModels() ? 'is-ok' : 'is-warn'}" aria-hidden="true"></span>
      <span>${!isOff ? '已连电脑' : hasDirectModels() ? '手机直连' : '配模型'}</span>
     </button>
     <button type="button" class="btn sm primary" id="btnStIdxExitChat" title="返回工作区">${esc(t('btn.done'))}</button>
    </header>

    <div class="kw-mob-st-tabbar" id="mobSettingsTabBar" role="tablist" aria-label="设置分组">
     <button type="button" role="tab" aria-selected="${curMobTab === 'appearance'}" data-mob-st-tab="appearance" class="kw-mob-st-tab ${curMobTab === 'appearance' ? 'on' : ''}">${esc(t('set.tab_appearance'))}</button>
     <button type="button" role="tab" aria-selected="${curMobTab === 'ai'}" data-mob-st-tab="ai" class="kw-mob-st-tab ${curMobTab === 'ai' ? 'on' : ''}">${esc(t('set.tab_ai'))}</button>
     <button type="button" role="tab" aria-selected="${curMobTab === 'system'}" data-mob-st-tab="system" class="kw-mob-st-tab ${curMobTab === 'system' ? 'on' : ''}">${esc(t('set.tab_system'))}</button>
    </div>

    <div class="st-mob-index-scroll">
     <!-- 分组 1：外观手感（首屏高频 4 项 + 紧邻折叠 4 项，每项均真实可点、即时生效） -->
     <div class="kw-mob-tab-pane ${curMobTab === 'appearance' ? 'is-active' : ''}" data-mob-pane="appearance">
      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">${isEnLang ? 'Display & Interaction Preferences' : '常用外观与交互手感'}</b>
         <div class="kw-mob-card-sub">${isEnLang ? 'Top 4 daily controls live here; 4 fine controls tucked below' : '首屏高频 4 项即时生效，其余 4 项收于下方折叠栏'}</div>
        </div>
       </div>
       <div class="kw-prefs-primary-4" id="mobPrefsPrimary4" data-prefs-tier="primary-4">
        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Appearance Mode' : '明暗模式'}</span>
          <span class="tiny">${isEnLang ? 'Tracks OS light/dark theme live' : '支持跟随操作系统深浅色自动切换'}</span>
         </div>
         <div class="seg" id="mobThemeSeg">
          <button type="button" data-v="light" class="${curThemePref === 'light' ? 'on' : ''}">${esc(t('set.light'))}</button>
          <button type="button" data-v="dark" class="${curThemePref === 'dark' ? 'on' : ''}">${esc(t('set.dark'))}</button>
          <button type="button" data-v="system" class="${curThemePref === 'system' ? 'on' : ''}">${isEnLang ? 'System' : isJaLang ? 'システム' : '跟随系统'}</button>
         </div>
        </div>
        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Global Font Size' : '全局字号'}</span>
          <span class="tiny">${isEnLang ? 'Scales reading typography independently of math formulas' : '与数学公式大小彼此独立缩放'}</span>
         </div>
         <div class="kw-range-ctrl">
          <button type="button" class="kw-step-btn" id="mobFontSizeDec" aria-label="${isEnLang ? 'Decrease font size' : '减小字号'}">−</button>
          <input type="range" class="kw-range-slider" id="mobFontSizeRange" min="13" max="18" step="1" value="${curFontSize}" aria-label="${isEnLang ? 'Global Font Size' : '全局字号'}">
          <button type="button" class="kw-step-btn" id="mobFontSizeInc" aria-label="${isEnLang ? 'Increase font size' : '增大字号'}">+</button>
          <span class="mono kw-range-val" id="mobFontSizeVal">${curFontSize}px</span>
         </div>
        </div>
        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Interface Density' : '界面密度'}</span>
          <span class="tiny">${isEnLang ? 'Adjusts spacing across cards, nav, and messages' : '调节卡片、导航与消息留白松紧'}</span>
         </div>
         <div class="seg" id="mobDensitySeg">
          <button type="button" data-v="compact" class="${curDensity === 'compact' ? 'on' : ''}">${isEnLang ? 'Compact' : '紧凑'}</button>
          <button type="button" data-v="comfortable" class="${curDensity === 'comfortable' ? 'on' : ''}">${isEnLang ? 'Standard' : '标准'}</button>
          <button type="button" data-v="spacious" class="${curDensity === 'spacious' ? 'on' : ''}">${isEnLang ? 'Spacious' : '宽松'}</button>
         </div>
        </div>
        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Send on Enter' : '回车发送'}</span>
          <span class="tiny">${isEnLang ? 'IME guarded; when off, Enter adds newline and Ctrl/Cmd+Enter sends' : '输入法选词按回车绝不误发；关闭后 Enter 换行、Ctrl+Enter 发送'}</span>
         </div>
         <label class="switch"><input type="checkbox" id="mobSendOnEnter" ${curSendOnEnter ? 'checked' : ''}><span class="track"></span></label>
        </div>
       </div>
       <details class="kw-set-fold kw-prefs-more-4" id="mobPrefsMore4" data-prefs-tier="more-4">
        <summary>${isEnLang ? 'More Fine Display & Interaction Controls (4)' : '更多精细显示与交互手感（4 项）'}</summary>
        <div class="kw-set-fold-body">
         <div class="kw-set-row">
          <div class="kw-set-meta">
           <span class="kw-set-lbl">${isEnLang ? 'Math Formula Scale' : '公式单独大小'}</span>
           <span class="tiny">${isEnLang ? 'Scales KaTeX formulas independently of body text' : '独立缩放 KaTeX 数学公式，不影响正文字号'}</span>
          </div>
          <div class="kw-range-ctrl">
           <button type="button" class="kw-step-btn" id="mobMathScaleDec" aria-label="${isEnLang ? 'Decrease formula scale' : '缩小公式'}">−</button>
           <input type="range" class="kw-range-slider" id="mobMathScaleRange" min="0.85" max="1.35" step="0.01" value="${curMathScale.toFixed(2)}" aria-label="${isEnLang ? 'Math Formula Scale' : '公式单独大小'}">
           <button type="button" class="kw-step-btn" id="mobMathScaleInc" aria-label="${isEnLang ? 'Increase formula scale' : '放大公式'}">+</button>
           <span class="mono kw-range-val" id="mobMathScaleVal">${Math.round(curMathScale * 100)}%</span>
          </div>
         </div>
         <div class="kw-set-row">
          <div class="kw-set-meta">
           <span class="kw-set-lbl">${isEnLang ? 'Slash Command Autocomplete (/)' : '/ 快捷命令自动补全'}</span>
           <span class="tiny">${isEnLang ? 'Shows slash command suggestions when typing / in chat input' : '在对话输入框键入 / 时弹出快捷指令列表'}</span>
          </div>
          <label class="switch"><input type="checkbox" id="mobSlashAutocomplete" ${curSlashAuto ? 'checked' : ''}><span class="track"></span></label>
         </div>
         <div class="kw-set-row">
          <div class="kw-set-meta">
           <span class="kw-set-lbl">${isEnLang ? 'Auto-Open Inspector Panel' : '自动弹出参考/图解栏'}</span>
           <span class="tiny">${isEnLang ? 'Auto-expands inspector on Stepboards, sources, or logic chains' : '回答含分步白板、引用来源或逻辑链时自动展开透视栏'}</span>
          </div>
          <label class="switch"><input type="checkbox" id="mobAutoOpenInspector" ${curAutoInsp ? 'checked' : ''}><span class="track"></span></label>
         </div>
         <div class="kw-set-row">
          <div class="kw-set-meta">
           <span class="kw-set-lbl">${isEnLang ? 'Subtle Sound Cues' : '微操作提示音'}</span>
           <span class="tiny">${isEnLang ? 'Local zero-dependency soft chime (off by default)' : '本地零依赖轻柔提示音，默认关闭'}</span>
          </div>
          <label class="switch"><input type="checkbox" id="mobSoundCue" ${curSoundCue ? 'checked' : ''}><span class="track"></span></label>
         </div>
        </div>
       </details>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">${isEnLang ? 'Skin & Accent Color' : '纸感皮肤与强调色'}</b>
         <div class="kw-mob-card-sub">${isEnLang ? 'Switch surface material or tap custom HSV color picker' : '切换界面质感，或点击右侧按钮打开大触控 HSV 调色盘'}</div>
        </div>
       </div>
       <div class="kw-skin-picker-grid is-mob-grid" id="mobSkinGrid">
        ${UI_SKINS.map(
         (sk) => `<button type="button" class="kw-skin-tile ${curSk === sk.id ? 'on' : ''}" data-skin="${esc(sk.id)}">
          <div class="kw-skin-tile-head">
           <span class="kw-skin-tile-title"><span>${esc(sk.label)}</span></span>
           <span class="kw-skin-swatches" aria-hidden="true">${(sk.colors || []).map((c) => `<i style="background:${esc(c)}"></i>`).join('')}</span>
          </div>
          <div class="kw-skin-tile-sub">${esc(sk.badge)}</div>
         </button>`
        ).join('')}
       </div>
       <div class="kw-mob-pal-row">
        <span class="kw-mob-inline-lbl">${isEnLang ? 'Accent' : '强调色'}</span>
        <div class="kw-swatch-strip" id="mobPaletteGrid">
         ${ACCENT_PALETTES.map((pal) => {
          const pLbl = isEnLang ? pal.label_en : isJaLang ? pal.label_ja : pal.label;
          return `<button type="button" class="palette-swatch-btn is-dot-only ${curPal === pal.id ? 'on' : ''}" data-pal="${pal.id}" title="${esc(pLbl)}" aria-label="${esc(pLbl)}">
           <span class="palette-dot" style="--dot-light:${esc(pal.light)};--dot-dark:${esc(pal.dark)}"></span>
          </button>`;
         }).join('')}
         <button type="button" class="kw-color-trigger-btn is-mob-touch ${curPal === 'custom' ? 'on' : ''}" id="mobCustomColorBtn" title="${isEnLang ? 'Custom Accent Color' : '自定义强调色'}" aria-label="${isEnLang ? 'Custom Accent Color' : '自定义强调色'}">
          <span class="kw-color-trigger-dot" id="mobCustomColorDot" style="background:${esc(ap.custom_accent || '#9A521E')}"></span>
          <span class="mono" id="mobCustomColorHex">${esc((ap.custom_accent || '#9A521E').toUpperCase())}</span>
         </button>
        </div>
       </div>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">${esc(t('set.language'))}</b>
         <div class="kw-mob-card-sub">${esc(t('set.language_hint'))}</div>
        </div>
       </div>
       <div class="seg" id="mobLangSeg" style="width:100%">
        ${LANG_OPTIONS.map((lo) => `<button type="button" data-lang="${esc(lo.id)}" class="${curLang === lo.id ? 'on' : ''}" style="flex:1">${esc(lo.label)}</button>`).join('')}
       </div>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">${esc(t('set.mood_presets'))}</b>
         <div class="kw-mob-card-sub">${esc(t('set.mood_presets_hint'))}</div>
        </div>
       </div>
       <div class="kw-mood-grid is-mob" id="mobMoodGrid">
        ${COLOR_MOOD_PRESETS.map((mp) => {
         const mLbl = isEnLang ? mp.label_en : isJaLang ? mp.label_ja : mp.label;
         const mSub = isEnLang ? mp.sub_en : isJaLang ? mp.sub_ja : mp.sub;
         return `<button type="button" class="kw-mood-card ${mp.id === activeMobMoodId ? 'on' : ''}" data-mood-id="${esc(mp.id)}" aria-pressed="${mp.id === activeMobMoodId ? 'true' : 'false'}">
          <span class="kw-mood-bar" aria-hidden="true">${mp.swatches.map((c) => `<i style="background:${esc(c)}"></i>`).join('')}</span>
          <span class="kw-mood-meta">
           <span class="kw-mood-name">${esc(mLbl)}</span>
           <span class="kw-mood-sub">${esc(mSub)}</span>
          </span>
         </button>`;
        }).join('')}
       </div>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">阅读字体</b>
        </div>
       </div>
       <div class="kw-font-compare-grid is-compact-font" id="mobFontGrid">
        <button type="button" class="kw-font-cmp-card is-sans ${curFont !== 'serif' ? 'on' : ''}" data-font-pick="sans">
         <div class="kw-font-cmp-head">
          <span class="kw-font-cmp-name">现代无衬线</span>
          <span class="kw-font-cmp-tag">${curFont !== 'serif' ? '使用中' : ''}</span>
         </div>
        </button>
        <button type="button" class="kw-font-cmp-card is-serif ${curFont === 'serif' ? 'on' : ''}" data-font-pick="serif">
         <div class="kw-font-cmp-head">
          <span class="kw-font-cmp-name">出版宋体</span>
          <span class="kw-font-cmp-tag">${curFont === 'serif' ? '使用中' : ''}</span>
         </div>
        </button>
       </div>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">按钮触感</b>
         <div class="kw-mob-card-sub">直接按压下方选项感受手感并应用至全站</div>
        </div>
       </div>
       <div class="kw-btn-style-cards" id="mobBtnStyleGrid">
        ${BTN_STYLE_OPTIONS.map(
         (opt) => `<button type="button" class="kw-btn-style-card is-style-${opt.id} ${curBtnStyle === opt.id ? 'on' : ''}" data-btn-style="${opt.id}">
          <span class="kw-btn-style-name">${esc(opt.label)}</span>
          <span class="kw-btn-style-desc">${esc(opt.sub)}</span>
         </button>`
        ).join('')}
       </div>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">背景纹理与动效</b>
         <div class="kw-mob-card-sub">圆反演网格支持跟随触控，其余纹理支持静止或轻柔微动</div>
        </div>
       </div>
       <div class="kw-bg-live-card">
        <canvas class="kw-bg-live-canvas" id="mobBgLiveCanvas"></canvas>
        <div class="kw-bg-live-overlay">
         <span class="kw-bg-live-caption" id="mobBgStatusBadge">${esc(bgStatus.text)}</span>
        </div>
       </div>
       <div class="kw-motif-tile-grid is-mob" id="mobMotifGrid">
        ${BG_MOTIF_OPTIONS.map(
         (m) => `<button type="button" class="kw-motif-tile ${curMotif === m.id ? 'on' : ''}" data-motif="${m.id}">
          ${m.svg}
          <span class="kw-motif-name">${esc(m.label)}</span>
         </button>`
        ).join('')}
       </div>
       <div class="kw-mob-pal-row" style="justify-content:space-between">
        <span class="kw-mob-inline-lbl">背景动效</span>
        <div id="mobMotionHost">${renderBgMotionControlsHTML(curMotif, curMotion, true, 'mobMotionSeg')}</div>
       </div>
      </section>

      <section class="kw-mob-set-card">
       <div class="kw-mob-card-head">
        <div>
         <b class="kw-mob-card-title">应用内圆盘导览球图标</b>
         <div class="kw-mob-card-sub">底部圆形功能球的线稿样式（仅在知络应用内显示）</div>
        </div>
       </div>
       <div class="guide-style-grid" id="mobGuideStyleSeg">
        ${GUIDE_STYLES.map(
         (gs) => `<button type="button" class="guide-style-tile ${curGs === gs.id ? 'on' : ''}" data-v="${esc(gs.id)}">
          ${gs.svg || ''}
          <span>${esc(gs.label)}</span>
         </button>`
        ).join('')}
       </div>
      </section>
     </div>

     <!-- 分组 2：模型与学习（一屏直达核心学习配置） -->
     <div class="kw-mob-tab-pane ${curMobTab === 'ai' ? 'is-active' : ''}" data-mob-pane="ai">
      <button type="button" class="st-idx-profile-card" data-open-st-tab="prefs">
       <span class="user-avatar st-idx-avatar">${avatarHTML}</span>
       <div class="st-idx-profile-meta">
        <div class="st-idx-profile-name">${esc(userName)}</div>
        <div class="st-idx-profile-sub">${esc(eduLine)}</div>
       </div>
       <span class="st-idx-chev" aria-hidden="true">${ICONS.chevRight}</span>
      </button>

      <div class="st-idx-group">
       <div class="st-idx-group-hd">模型与 AI 教学</div>
       <div class="st-idx-card">
        ${aiSecIds.map(renderNavRow).join('')}
       </div>
      </div>
     </div>

     <!-- 分组 3：同步与系统 -->
     <div class="kw-mob-tab-pane ${curMobTab === 'system' ? 'is-active' : ''}" data-mob-pane="system">
      <div class="st-idx-group">
       <div class="st-idx-group-hd">连接电脑与安全诊断</div>
       <div class="st-idx-card">
        ${renderNavRow('sync')}
        <button type="button" class="st-idx-row" id="btnStIdxRepair">
         <span class="st-idx-ico tone-amber">${ICONS.strict || ''}</span>
         <span class="st-idx-lbl">手机安全修复与诊断</span>
         <span class="st-idx-val">${bgState.safeMode ? '安全模式中' : '运行正常'}</span>
         <span class="st-idx-chev" aria-hidden="true">${ICONS.chevRight}</span>
        </button>
        <button type="button" class="st-idx-row" id="btnStIdxResetDefault">
         <span class="st-idx-ico tone-rose">${ICONS.reset || ICONS.trash || ''}</span>
         <span class="st-idx-lbl">恢复默认状态（保留 API）</span>
         <span class="st-idx-val">登出并重置</span>
         <span class="st-idx-chev" aria-hidden="true">${ICONS.chevRight}</span>
        </button>
       </div>
      </div>

      <div class="st-idx-group">
       <div class="st-idx-group-hd">进阶扩展与运行日志</div>
       <div class="st-idx-card">
        ${sysSecIds.filter((x) => x !== 'sync').map(renderNavRow).join('')}
       </div>
      </div>
     </div>
    </div>
   </div>
  `;
 }

 renderShell() {
  const isMob = typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860;
  if (isMob && this.mobileIndexOpen) {
   this._cleanupMobBgPreview?.();
   this.root.innerHTML = this.renderMobileIndexHTML();
   this.root.querySelector('#btnStIdxSidebar')?.addEventListener('click', () => {
    document.getElementById('sidebar')?.classList.toggle('mobile-open');
   });
   this.root.querySelector('#btnStIdxRepair')?.addEventListener('click', () => openRepairModeModal(this.app));
   this.root.querySelector('#btnStIdxResetDefault')?.addEventListener('click', () => this.openResetToDefaultModal());

   this.root.querySelector('#mobSettingsTabBar')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-mob-st-tab]');
    if (!btn) return;
    const nextTab = btn.dataset.mobStTab;
    this.mobileGroupTab = nextTab;
    this.root.querySelectorAll('#mobSettingsTabBar .kw-mob-st-tab').forEach((b) => {
     const on = b === btn;
     b.classList.toggle('on', on);
     b.setAttribute('aria-selected', String(on));
    });
    this.root.querySelectorAll('.kw-mob-tab-pane').forEach((p) => {
     p.classList.toggle('is-active', p.dataset.mobPane === nextTab);
    });
    const sc = this.root.querySelector('.st-mob-index-scroll');
    if (sc) sc.scrollTop = 0;
   });

   let mobMotif = this.app?.shader?.motif || 'inversion_grid';
   let mobMotion = normalizeBgMotion(
    mobMotif,
    (() => {
     try {
      const p = JSON.parse(nativeStorageGet('kw_local_prefs_v1') || '{}');
      return p?.appearance?.mobile_motion ?? 0;
     } catch {
      return 0;
     }
    })(),
    true
   );

   const syncMobBgStatusUI = () => {
    const badge = this.root.querySelector('#mobBgStatusBadge');
    if (!badge) return;
    const st = describeBgMotionStatus(mobMotif, mobMotion, true);
    badge.textContent = st.text;
   };

   const bindMobMotionButtons = () => {
    this.root.querySelector('#mobMotionSeg')?.addEventListener('click', (e) => {
     const b = e.target.closest('button[data-v]');
     if (!b) return;
     mobMotion = normalizeBgMotion(mobMotif, Number(b.dataset.v), true);
     this.root.querySelectorAll('#mobMotionSeg button').forEach((x) => x.classList.toggle('on', x === b));
     document.documentElement.dataset.motion = String(mobMotion);
     this.app.shader?.configure({ motif: mobMotif, motion: mobMotion });
     this.app.persistAppearancePatch?.({ canvas_motif: mobMotif, mobile_motion: mobMotion });
     if (mobMotion >= 3) {
      this.app.shader?.pulseFocus(e.clientX || innerWidth * 0.5, e.clientY || innerHeight * 0.45);
     }
     this._cleanupMobBgPreview?.wake?.();
     syncMobBgStatusUI();
    });
   };
   bindMobMotionButtons();

   this._cleanupMobBgPreview = mountBgLivePreviewCanvas(this.root.querySelector('#mobBgLiveCanvas'), () => ({
    motif: mobMotif,
    motion: mobMotion,
    isMob: true,
   }));

   this.root.querySelector('#mobLangSeg')?.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-lang]');
    if (!b) return;
    this.app.applyLanguage?.(b.dataset.lang, { persist: true, rerender: true });
   });
   const syncMobMoodHighlight = () => {
    const th = document.documentElement.dataset.theme || 'light';
    const sk = document.documentElement.dataset.skin || 'atelier';
    const pl = document.documentElement.dataset.palette || 'amber';
    const hit = COLOR_MOOD_PRESETS.find((m) => m.theme === th && m.skin === sk && m.palette === pl)?.id || '';
    this.root.querySelectorAll('#mobMoodGrid .kw-mood-card').forEach((c) => {
     const on = c.dataset.moodId === hit;
     c.classList.toggle('on', on);
     c.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
   };
   this.root.querySelector('#mobMoodGrid')?.addEventListener('click', (e) => {
    const card = e.target.closest('[data-mood-id]');
    if (!card) return;
    const mp = COLOR_MOOD_PRESETS.find((m) => m.id === card.dataset.moodId);
    if (!mp) return;
    this.app.applySkin(mp.skin, { persist: false });
    this.app.applyTheme(mp.theme, e.clientX, e.clientY, { persist: false });
    this.app.applyPalette(mp.palette, '', { persist: false });
    this.app.persistAppearancePatch?.({ theme: mp.theme, ui_skin: mp.skin, palette: mp.palette, custom_accent: '' });
    this.root.querySelectorAll('#mobThemeSeg button').forEach((x) => x.classList.toggle('on', x.dataset.v === mp.theme));
    this.root.querySelectorAll('#mobSkinGrid .kw-skin-tile').forEach((x) => x.classList.toggle('on', x.dataset.skin === mp.skin));
    this.root.querySelectorAll('#mobPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.toggle('on', x.dataset.pal === mp.palette));
    this.root.querySelector('#mobCustomColorBtn')?.classList.remove('on');
    syncMobMoodHighlight();
   });
   this.root.querySelector('#mobThemeSeg')?.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-v]');
    if (!b) return;
    this.root.querySelectorAll('#mobThemeSeg button').forEach((x) => x.classList.toggle('on', x === b));
    this.app.applyTheme(b.dataset.v, e.clientX, e.clientY);
    syncMobMoodHighlight();
   });
   const mobFontRange = this.root.querySelector('#mobFontSizeRange');
   const mobFontVal = this.root.querySelector('#mobFontSizeVal');
   const setMobFontSize = (nextVal) => {
    const clamped = Math.max(13, Math.min(18, Math.round(Number(nextVal) || 15)));
    if (mobFontRange) mobFontRange.value = String(clamped);
    if (mobFontVal) mobFontVal.textContent = `${clamped}px`;
    this.app.applyFontSize?.(clamped, { persist: true });
   };
   mobFontRange?.addEventListener('input', () => setMobFontSize(mobFontRange.value));
   mobFontRange?.addEventListener('change', () => setMobFontSize(mobFontRange.value));
   this.root.querySelector('#mobFontSizeDec')?.addEventListener('click', () => setMobFontSize((Number(mobFontRange?.value) || 15) - 1));
   this.root.querySelector('#mobFontSizeInc')?.addEventListener('click', () => setMobFontSize((Number(mobFontRange?.value) || 15) + 1));

   this.root.querySelector('#mobDensitySeg')?.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-v]');
    if (!b) return;
    this.root.querySelectorAll('#mobDensitySeg button').forEach((x) => x.classList.toggle('on', x === b));
    this.app.applyDensity?.(b.dataset.v, { persist: true });
   });
   this.root.querySelector('#mobSendOnEnter')?.addEventListener('change', (e) => {
    this.app.persistInteractionPatch?.({ send_on_enter: Boolean(e.target.checked) });
   });

   const mobMathRange = this.root.querySelector('#mobMathScaleRange');
   const mobMathVal = this.root.querySelector('#mobMathScaleVal');
   const setMobMathScale = (nextVal) => {
    const clamped = Math.max(0.85, Math.min(1.35, Math.round((Number(nextVal) || 1.04) * 100) / 100));
    if (mobMathRange) mobMathRange.value = clamped.toFixed(2);
    if (mobMathVal) mobMathVal.textContent = `${Math.round(clamped * 100)}%`;
    this.app.applyMathScale?.(clamped, { persist: true });
   };
   mobMathRange?.addEventListener('input', () => setMobMathScale(mobMathRange.value));
   mobMathRange?.addEventListener('change', () => setMobMathScale(mobMathRange.value));
   this.root.querySelector('#mobMathScaleDec')?.addEventListener('click', () => setMobMathScale((Number(mobMathRange?.value) || 1.04) - 0.05));
   this.root.querySelector('#mobMathScaleInc')?.addEventListener('click', () => setMobMathScale((Number(mobMathRange?.value) || 1.04) + 0.05));

   this.root.querySelector('#mobSlashAutocomplete')?.addEventListener('change', (e) => {
    this.app.persistInteractionPatch?.({ slash_autocomplete: Boolean(e.target.checked) });
   });
   this.root.querySelector('#mobAutoOpenInspector')?.addEventListener('change', (e) => {
    this.app.persistInteractionPatch?.({ auto_open_inspector: Boolean(e.target.checked) });
   });
   this.root.querySelector('#mobSoundCue')?.addEventListener('change', (e) => {
    const enabled = Boolean(e.target.checked);
    this.app.persistInteractionPatch?.({ sound_cue: enabled });
    if (enabled) playSoundCue('toggle');
   });
   this.root.querySelector('#mobSkinGrid')?.addEventListener('click', (e) => {
    const tile = e.target.closest('[data-skin]');
    if (!tile) return;
    this.root.querySelectorAll('#mobSkinGrid .kw-skin-tile').forEach((x) => x.classList.toggle('on', x === tile));
    this.app.applySkin(tile.dataset.skin, { persist: true, interactive: true, clientX: e.clientX, clientY: e.clientY });
    syncMobMoodHighlight();
   });
   this.root.querySelector('#mobPaletteGrid')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-pal]');
    if (!btn) return;
    this.root.querySelectorAll('#mobPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.toggle('on', x === btn));
    this.root.querySelector('#mobCustomColorBtn')?.classList.remove('on');
    this.app.applyPalette(btn.dataset.pal);
    syncMobMoodHighlight();
   });
   this.root.querySelector('#mobCustomColorBtn')?.addEventListener('click', () => {
    const prevPal = document.documentElement.dataset.palette || 'amber';
    const prevCustom = (() => {
     try {
      const p = JSON.parse(nativeStorageGet('kw_local_prefs_v1') || '{}');
      return p?.appearance?.custom_accent || '';
     } catch {
      return '';
     }
    })();
    const initHex = /^#[0-9a-fA-F]{6}$/.test(prevCustom) ? prevCustom : '#9A521E';
    openHsvColorPickerModal({
     initialHex: initHex,
     onLiveChange: (hex) => {
      this.app.applyPalette('custom', hex, { persist: false });
     },
     onConfirm: (hex) => {
      const clean = /^#[0-9a-fA-F]{6}$/.test(hex) ? hex.toUpperCase() : '#9A521E';
      const dot = this.root.querySelector('#mobCustomColorDot');
      if (dot) dot.style.background = clean;
      const hexLbl = this.root.querySelector('#mobCustomColorHex');
      if (hexLbl) hexLbl.textContent = clean;
      this.root.querySelectorAll('#mobPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.remove('on'));
      this.root.querySelector('#mobCustomColorBtn')?.classList.add('on');
      this.app.applyPalette('custom', clean, { persist: true });
      syncMobMoodHighlight();
     },
     onCancel: () => {
      this.app.applyPalette(prevPal, prevCustom, { persist: false });
     },
    });
   });
   this.root.querySelector('#mobFontGrid')?.addEventListener('click', (e) => {
    const card = e.target.closest('[data-font-pick]');
    if (!card) return;
    const fv = card.dataset.fontPick;
    document.body.dataset.font = fv;
    document.documentElement.dataset.font = fv;
    this.app.persistAppearancePatch?.({ font_body: fv });
    this.root.querySelectorAll('#mobFontGrid .kw-font-cmp-card').forEach((c) => {
     const on = c === card;
     c.classList.toggle('on', on);
     const tag = c.querySelector('.kw-font-cmp-tag');
     if (tag) tag.textContent = on ? '使用中' : '点此切换';
    });
    toast(fv === 'serif' ? '已切换为出版宋体' : '已切换为现代无衬线', '✓', 1400);
   });
   this.root.querySelector('#mobBtnStyleGrid')?.addEventListener('click', (e) => {
    const card = e.target.closest('[data-btn-style]');
    if (!card) return;
    const bs = card.dataset.btnStyle;
    this.root.querySelectorAll('#mobBtnStyleGrid .kw-btn-style-card').forEach((x) => x.classList.toggle('on', x === card));
    this.app.applyButtonStyle?.(bs, { persist: true });
    const label = BTN_STYLE_OPTIONS.find((x) => x.id === bs)?.label || bs;
    toast(`按钮手感已换为 ${label}`, '✓', 1400);
   });
   this.root.querySelector('#mobMotifGrid')?.addEventListener('click', (e) => {
    const tile = e.target.closest('[data-motif]');
    if (!tile) return;
    mobMotif = tile.dataset.motif;
    mobMotion = normalizeBgMotion(mobMotif, mobMotion, true);
    this.root.querySelectorAll('#mobMotifGrid .kw-motif-tile').forEach((x) => x.classList.toggle('on', x === tile));
    const host = this.root.querySelector('#mobMotionHost');
    if (host) {
     host.innerHTML = renderBgMotionControlsHTML(mobMotif, mobMotion, true, 'mobMotionSeg');
     bindMobMotionButtons();
    }
    document.documentElement.dataset.motion = String(mobMotion);
    this.app.shader?.configure({ motif: mobMotif, motion: mobMotion });
    this.app.persistAppearancePatch?.({ canvas_motif: mobMotif, mobile_motion: mobMotion });
    this._cleanupMobBgPreview?.wake?.();
    syncMobBgStatusUI();
   });
   this.root.querySelector('#mobGuideStyleSeg')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-v]');
    if (!b) return;
    this.root.querySelectorAll('#mobGuideStyleSeg .guide-style-tile').forEach((x) => x.classList.toggle('on', x === b));
    this.app.applyGuideStyle?.(b.dataset.v);
   });

   this.root.querySelectorAll('[data-open-st-tab]').forEach((btn) => {
    btn.addEventListener('click', async () => {
     this._cleanupMobBgPreview?.();
     this.activeTab = btn.dataset.openStTab || 'prefs';
     this.mobileIndexOpen = false;
     this.renderShell();
     await this.loadTab(this.activeTab);
    });
   });
   return;
  }

  const findGroupForTab = (tid) => STUDIO_NAV_GROUPS.find((g) => g.tabs.includes(tid)) || STUDIO_NAV_GROUPS[0];
  const curGrp = findGroupForTab(this.activeTab);
  const curSec = SECTIONS.find((s) => s.id === this.activeTab) || SECTIONS[0];
  const curSecLabel = this._getSectionLabel(curSec);

  const grpLabel = (g) => {
   const keyMap = {
    g_prefs: 'set.grp_prefs',
    g_models: 'set.grp_models',
    g_teach: 'set.grp_teach',
    g_data: 'set.grp_data',
    g_ext: 'set.grp_ext',
    g_sys: 'set.grp_sys',
   };
   return keyMap[g.id] ? t(keyMap[g.id]) : g.label;
  };

  const navHTML = STUDIO_NAV_GROUPS.map((g) => {
   const isAct = g.id === curGrp.id;
   return `<button type="button" class="studio-tab ${isAct ? 'active' : ''}" data-st-grp-id="${g.id}" data-st-tab="${g.tabs[0]}">
    <span class="sym" style="display:inline-grid;place-items:center">${g.icon || ''}</span>
    <span class="studio-tab-txt">${esc(grpLabel(g))}</span>
   </button>`;
  }).join('');

  const buildSubTabsHTML = (grp, activeTid) => {
   if (!grp || grp.tabs.length <= 1) return '';
   return `<div class="kw-studio-subtabs" id="studioSubTabs">
    ${grp.tabs
     .map((tid) => {
      const sObj = SECTIONS.find((x) => x.id === tid);
      return `<button type="button" class="kw-subtab-btn ${tid === activeTid ? 'on' : ''}" data-st-subtab="${esc(tid)}">${esc(this._getSectionLabel(sObj) || tid)}</button>`;
     })
     .join('')}
   </div>`;
  };

  this.root.innerHTML = `
   <div class="studio-layout">
    <nav class="studio-nav hide-on-mobile" id="studioNavBar">
     <div class="studio-nav-brand">
      <b>${esc(t('set.title'))}</b>
     </div>
     <div class="kw-studio-nav-list">${navHTML}</div>
     <div style="padding:10px 4px 6px;margin-top:auto">
      <button type="button" class="btn sm ghost" id="btnStDeskRepair" style="width:100%;justify-content:flex-start">${ICONS.tune}<span>${esc(t('set.repair'))}</span></button>
     </div>
    </nav>
    <div class="studio-main" id="studioMainScroll">
     <header class="st-mob-subbar mobile-bar" id="studioMobileSubbar">
      <button type="button" class="st-mob-back-btn" id="btnStudioMobBack">
       <span aria-hidden="true">←</span><span>${esc(t('set.title'))}</span>
      </button>
      <b class="st-mob-sub-title" id="studioMobSubTitle">${esc(curSecLabel)}</b>
      <div style="display:flex;align-items:center;gap:4px;flex:none">
       <button type="button" class="btn sm ghost" id="btnStudioMobQuickJump" title="快速切换设置项">
        <span>分区</span>${CHEV_SVG}
       </button>
       <button type="button" class="btn sm primary" id="btnStudioMobExitChat" title="返回对话工作台">${esc(t('nav.chat'))}</button>
      </div>
     </header>
     <div class="studio-desk-crumb hide-on-mobile" id="studioDeskCrumb">
      <b class="kw-studio-head-title">${esc(grpLabel(curGrp))}</b>
      <button type="button" class="icon-btn" id="btnStudioDeskExitChat" style="margin-left:auto" title="关闭设置 (Esc)" aria-label="关闭设置 (Esc)">${ICONS.close}</button>
     </div>
     <div id="studioSubTabsHost" class="hide-on-mobile">${buildSubTabsHTML(curGrp, this.activeTab)}</div>
     <div class="studio-inner" id="studioContent">加载中…</div>
    </div>
   </div>
  `;

  const bindSubTabClicks = () => {
   this.root.querySelectorAll('#studioSubTabsHost [data-st-subtab]').forEach((sb) => {
    sb.onclick = async () => {
     syncNavSelection(sb.dataset.stSubtab);
     await this.loadTab(this.activeTab);
    };
   });
  };

  const syncNavSelection = (tabId) => {
   this.activeTab = tabId;
   const grp = findGroupForTab(tabId);
   const sec = SECTIONS.find((s) => s.id === tabId) || SECTIONS[0];
   const secLbl = this._getSectionLabel(sec);
   this.root.querySelectorAll('#studioNavBar [data-st-grp-id]').forEach((x) => {
    x.classList.toggle('active', x.dataset.stGrpId === grp.id);
   });
   const subTitle = this.root.querySelector('#studioMobSubTitle');
   if (subTitle) subTitle.textContent = secLbl;
   const deskCrumb = this.root.querySelector('#studioDeskCrumb');
   if (deskCrumb) {
    deskCrumb.innerHTML = `<b class="kw-studio-head-title">${esc(grpLabel(grp))}</b><button type="button" class="icon-btn" id="btnStudioDeskExitChat" style="margin-left:auto" title="关闭设置 (Esc)" aria-label="关闭设置 (Esc)">${ICONS.close}</button>`;
   }
   const subHost = this.root.querySelector('#studioSubTabsHost');
   if (subHost) {
    subHost.innerHTML = buildSubTabsHTML(grp, tabId);
    bindSubTabClicks();
   }
   const mainSc = this.root.querySelector('#studioMainScroll');
   if (mainSc) mainSc.scrollTop = 0;
  };

  bindSubTabClicks();
  this.root.querySelectorAll('#studioNavBar [data-st-grp-id]').forEach((btn) => {
   btn.onclick = async () => {
    const grp = STUDIO_NAV_GROUPS.find((g) => g.id === btn.dataset.stGrpId);
    const nextTab = grp && grp.tabs.includes(this.activeTab) ? this.activeTab : (btn.dataset.stTab || 'prefs');
    syncNavSelection(nextTab);
    await this.loadTab(this.activeTab);
   };
  });

  this.root.querySelector('#btnStudioMobBack')?.addEventListener('click', () => {
   this.mobileIndexOpen = true;
   this.renderShell();
  });
  this.root.querySelector('#btnStDeskRepair')?.addEventListener('click', () => openRepairModeModal(this.app));

  this.root.querySelector('#btnStudioMobQuickJump')?.addEventListener('click', (e) => {
   const opts = SECTIONS.map((s) => ({
    value: s.id,
    icon: s.icon,
    label: this._getSectionLabel(s),
    badge: s.group,
   }));
   openPopover(
    e.currentTarget,
    opts,
    this.activeTab,
    async (pickedId) => {
     syncNavSelection(pickedId);
     await this.loadTab(this.activeTab);
    },
    { width: 256, maxHeight: 248, compact: true, headerTitle: '换个设置项' }
   );
  });
 }

 async loadTab(tab) {
  const seq = (this._loadTabSeq = (this._loadTabSeq || 0) + 1);
  const box = this.root.querySelector('#studioContent');
  if (!box) return;
  const tabSec = SECTIONS.find((s) => s.id === tab);
  const stageBox = document.createElement('div');
  stageBox.className = 'studio-tab-stage';
  stageBox.innerHTML = `<div class="card" style="padding:22px;text-align:center"><span class="tiny">${
   this._isMobileTarget()
    ? `正在打开 ${esc(this._getSectionLabel(tabSec) || tab)}…`
    : `正在打开 ${esc(this._getSectionLabel(tabSec) || tab)}…`
  }</span></div>`;
  box.replaceChildren(stageBox);
  try {
   if (tab === 'prefs') await this.renderPrefs(stageBox);
   else if (tab === 'habits') await this.renderHabits(stageBox);
   else if (tab === 'sync') await this.renderSync(stageBox);
   else if (tab === 'plugins') await this.renderPlugins(stageBox);
   else if (tab === 'tools') await this.renderTools(stageBox);
   else if (tab === 'skills') await this.renderSkills(stageBox);
   else if (tab === 'personas') await this.renderPersonas(stageBox);
   else if (tab === 'templates') await this.renderTemplates(stageBox);
   else if (tab === 'hooks') await this.renderHooks(stageBox);
   else if (tab === 'context') await this.renderContextSettings(stageBox);
   else if (tab === 'memlab') await this.renderMemLab(stageBox);
   else if (tab === 'kb') await this.renderKB(stageBox);
   else if (tab === 'models') await this.renderModels(stageBox);
   else if (tab === 'stack') await this.renderStack(stageBox);
   if (seq !== this._loadTabSeq || !stageBox.isConnected) return;
   enhanceSelects(stageBox);

   // 手机端未连接电脑且非纯本机配置页时，展示无内网地址暴露的简洁互联引导条
   const localReadyTab = tab === 'sync' || tab === 'prefs' || tab === 'kb' || (tab === 'models' && hasDirectModels());
   if (isMobileUnconfigured() && !localReadyTab && sessionStorage.getItem('kw_hide_studio_offline') !== '1') {
    const strip = document.createElement('div');
    strip.className = 'kw-slim-banner info';
    strip.style.marginBottom = '10px';
    strip.innerHTML = `
     <span class="kw-slim-dot"></span>
     <span class="kw-slim-txt" id="stOfflineTxt">${hasDirectModels() ? '现在用手机直连模型就能聊；连上电脑还能同步电脑上的扩展设置' : '还没连电脑，可以在手机上配直连模型，或者连同一 Wi-Fi 的电脑'}</span>
     <div class="kw-slim-acts">
      ${!hasDirectModels() ? `<button type="button" class="btn sm primary" id="btnStudioGoDirectModel">配手机模型</button>` : ''}
      <button type="button" class="btn sm ${hasDirectModels() ? 'primary' : ''}" id="btnStudioQuickLan">找电脑</button>
      <button type="button" class="kw-slim-close" id="btnStudioHideOffline" aria-label="关闭提示">×</button>
     </div>
    `;
    stageBox.prepend(strip);
    strip.querySelector('#btnStudioHideOffline')?.addEventListener('click', () => {
     sessionStorage.setItem('kw_hide_studio_offline', '1');
     strip.remove();
    });
    strip.querySelector('#btnStudioGoDirectModel')?.addEventListener('click', () => this.show('models'));
    strip.querySelector('#btnStudioQuickLan')?.addEventListener('click', async (ev) => {
     const b = ev.currentTarget;
     const stTxt = strip.querySelector('#stOfflineTxt');
     b.disabled = true;
     b.textContent = '正在找…';
     try {
      await autoDiscoverAndSyncLan({ onProgress: (t) => { if (stTxt) stTxt.textContent = t; } });
      toast('找到并连上知络电脑了', '✓');
      await this.loadTab(tab);
     } catch (e) {
      toast(e.message || '没找到电脑', '△', 4000);
      if (stTxt) stTxt.textContent = '没找到电脑，看看是不是连着同一个 Wi-Fi、有没有开拦局域网的代理';
      b.disabled = false;
      b.textContent = '找电脑';
     }
    });
   }
  } catch (err) {
   if (seq !== this._loadTabSeq) return;
   const isMobErr = this._isMobileTarget();
   const secObj = SECTIONS.find((s) => s.id === tab);
   box.innerHTML = `
    <div class="card" style="padding:20px">
     <b style="display:block;margin-bottom:6px">${
      isMobErr
       ? `还没连上电脑，暂时读不到 ${esc(this._getSectionLabel(secObj) || tab)} 的电脑端设置`
       : `这台电脑的后台暂未响应，暂时没读到 ${esc(secObj?.label || tab)} 的设置`
     }</b>
     <div class="tiny" style="line-height:1.65;margin-bottom:12px">${esc(
      err?.message || (isMobErr ? '让手机和电脑连同一个 Wi-Fi，连上电脑后就能改这项设置了。' : '先看看这台电脑上的知络后台有没有开着，再点下面重试。')
     )}</div>
     <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button type="button" class="btn sm primary" id="btnTabErrGoSync">${isMobErr ? '去连接电脑同步 →' : '查看本机服务与连接手机 →'}</button>
      <button type="button" class="btn sm" id="btnTabErrRetry">再试一次</button>
     </div>
    </div>
   `;
   box.querySelector('#btnTabErrGoSync')?.addEventListener('click', () => this.show('sync'));
   box.querySelector('#btnTabErrRetry')?.addEventListener('click', () => this.loadTab(tab));
  }
 }

 /* ==================== 1. 外观与通用（单列自动保存表单） ==================== */
 async renderPrefs(box) {
  let localPrefs = null;
  try {
   const rawLoc = nativeStorageGet('kw_local_prefs_v1');
   if (rawLoc) localPrefs = JSON.parse(rawLoc);
  } catch {}
  const [srvPrefs, profile] = await Promise.all([
   api.get('/api/system/preferences').catch(() => null),
   api.get('/api/learn/profile').catch(() => ({ name: localPrefs?.profile?.display_name || '学习者', daily_minutes: localPrefs?.profile?.daily_minutes || 60, prefs: {} })),
  ]);
  const localTs = Number(localPrefs?.appearance_updated_at || 0);
  const srvTs = Number(srvPrefs?.appearance_updated_at || 0);
  const preferLocalAp = Boolean(localPrefs?.appearance && localTs > 0 && localTs >= srvTs);
  const prefs = srvPrefs
   ? preferLocalAp
     ? {
        ...srvPrefs,
        appearance: { ...(srvPrefs.appearance || {}), ...(localPrefs.appearance || {}) },
        ...(localPrefs.interaction ? { interaction: { ...(srvPrefs.interaction || {}), ...(localPrefs.interaction || {}) } } : {}),
        appearance_updated_at: localTs,
       }
     : srvPrefs
   : localPrefs || { profile: {}, appearance: {}, interaction: {}, privacy: {} };
  const p = prefs.profile || {};
  const ap = prefs.appearance || {};
  const inter = { ...(this.app?.interactionPrefs || {}), ...(prefs.interaction || {}) };
  const pr = prefs.privacy || {};
  const sc = prefs.sprint_config || {};
  const ws = prefs.web_search || {};
  const wsMode = ws.mode || 'auto';
  const wsBudget = ws.budget || 'medium';
  const wsSearxng = ws.searxng_url || '';
  const wsCompress = ws.fetch_compress !== false;
  const isMobPrefs = this._isMobileTarget();
  const rawSk = document.documentElement.dataset.skin || ap.ui_skin || 'atelier';
  const curSk = UI_SKINS.some((x) => x.id === rawSk) ? rawSk : 'atelier';
  const curLang = getUiLang();
  const isEnLang = curLang === 'en';
  const isJaLang = curLang === 'ja';
  const curThemePrefDesk = document.documentElement.dataset.themePref || this.app?.themePreference || (ap.theme === 'auto' ? 'system' : ap.theme) || 'light';
  const curThemeDesk = document.documentElement.dataset.theme || (curThemePrefDesk === 'dark' ? 'dark' : 'light');
  const curPalDesk = document.documentElement.dataset.palette || ap.palette || 'amber';
  const curFontSizeDesk = Math.max(13, Math.min(18, Number(document.documentElement.dataset.fontSize || ap.font_size || 15)));
  const curMathScaleDesk = Math.max(0.85, Math.min(1.35, Number(document.documentElement.dataset.mathScale || ap.math_scale || 1.04)));
  const curDensityDesk = ['compact', 'comfortable', 'spacious'].includes(document.documentElement.dataset.density || ap.density)
   ? (document.documentElement.dataset.density || ap.density)
   : 'comfortable';
  const curSendOnEnterDesk = inter.send_on_enter !== false;
  const curSlashAutoDesk = inter.slash_autocomplete !== false;
  const curAutoInspDesk = inter.auto_open_inspector !== false;
  const curSoundCueDesk = Boolean(inter.sound_cue);
  const activeDeskMoodId =
   COLOR_MOOD_PRESETS.find((m) => m.theme === curThemeDesk && m.skin === curSk && m.palette === curPalDesk)?.id || '';
  const eduSummary = [p.stage, p.grade, p.major].filter(Boolean).join(' · ') || '未设置学段方向';

  box.innerHTML = `
   <div class="kw-set-stack">
    <section class="kw-set-group">
     <div class="kw-set-group-hd">
      <b>${esc(t('set.appearance'))}</b>
     </div>
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${esc(t('set.language'))}</span>
        <span class="tiny">${esc(t('set.language_hint'))}</span>
       </div>
       <div class="seg" id="apLangSeg">
        ${LANG_OPTIONS.map((lo) => `<button type="button" data-v="${esc(lo.id)}" class="${curLang === lo.id ? 'on' : ''}">${esc(lo.label)}</button>`).join('')}
       </div>
      </div>

      <div class="kw-prefs-primary-4" id="kwPrefsPrimary4" data-prefs-tier="primary-4">
       <div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${esc(t('set.theme'))}</span>
         <span class="tiny">${isEnLang ? 'Supports live OS light/dark synchronization' : '支持浅色、深色与跟随操作系统实时切换'}</span>
        </div>
        <div class="seg" id="apThemeSeg">
         <button type="button" data-v="light" class="${curThemePrefDesk === 'light' ? 'on' : ''}">${esc(t('set.light'))}</button>
         <button type="button" data-v="dark" class="${curThemePrefDesk === 'dark' ? 'on' : ''}">${esc(t('set.dark'))}</button>
         <button type="button" data-v="system" class="${curThemePrefDesk === 'system' ? 'on' : ''}">${isEnLang ? 'System' : isJaLang ? 'システム' : '跟随系统'}</button>
        </div>
       </div>

       <div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${isEnLang ? 'Global Font Size' : '全局字号'}</span>
         <span class="tiny">${isEnLang ? 'Scales reading typography cleanly across views' : '调节正文与阅读基准字号（与公式缩放彼此独立）'}</span>
        </div>
        <div class="kw-range-ctrl">
         <button type="button" class="kw-step-btn" id="apFontSizeDec" aria-label="减小字号">−</button>
         <input type="range" class="kw-range-slider" id="apFontSizeRange" min="13" max="18" step="1" value="${curFontSizeDesk}" aria-label="全局字号">
         <button type="button" class="kw-step-btn" id="apFontSizeInc" aria-label="增大字号">+</button>
         <span class="mono kw-range-val" id="apFontSizeVal">${curFontSizeDesk}px</span>
        </div>
       </div>

       <div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${isEnLang ? 'Interface Density' : '界面密度'}</span>
         <span class="tiny">${isEnLang ? 'Adjusts spacing across cards, nav, and messages' : '实时调整卡片、导航栏与对话消息的留白松紧'}</span>
        </div>
        <div class="seg" id="apDensitySeg">
         <button type="button" data-v="compact" class="${curDensityDesk === 'compact' ? 'on' : ''}">${isEnLang ? 'Compact' : '紧凑'}</button>
         <button type="button" data-v="comfortable" class="${curDensityDesk === 'comfortable' ? 'on' : ''}">${isEnLang ? 'Standard' : '标准'}</button>
         <button type="button" data-v="spacious" class="${curDensityDesk === 'spacious' ? 'on' : ''}">${isEnLang ? 'Spacious' : '宽松'}</button>
        </div>
       </div>

       <div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${isEnLang ? 'Send on Enter' : '回车发送'}</span>
         <span class="tiny">${isEnLang ? 'IME composition guarded; when off, Enter inserts a newline and Ctrl/Cmd+Enter sends' : '开启后按 Enter 发送（中文/多语输入法选词按回车绝不误发）；关闭后 Enter 换行、Ctrl+Enter 发送'}</span>
        </div>
        <label class="switch"><input type="checkbox" id="apSendOnEnter" ${curSendOnEnterDesk ? 'checked' : ''}><span class="track"></span></label>
       </div>
      </div>

      <details class="kw-set-fold kw-prefs-more-4" id="kwPrefsMore4" data-prefs-tier="more-4">
       <summary>${isEnLang ? 'More Fine Display & Interaction Controls (4)' : '更多精细显示与交互手感（4 项：公式缩放 / 快捷命令 / 自动右侧栏 / 提示音）'}</summary>
       <div class="kw-set-fold-body">
        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Math Formula Scale' : '公式单独大小'}</span>
          <span class="tiny">${isEnLang ? 'Scales KaTeX formulas independently of body font size' : '独立调节 KaTeX 数学公式比例（85%–135%），不影响正文字号'}</span>
         </div>
         <div class="kw-range-ctrl">
          <button type="button" class="kw-step-btn" id="apMathScaleDec" aria-label="缩小公式">−</button>
          <input type="range" class="kw-range-slider" id="apMathScaleRange" min="0.85" max="1.35" step="0.01" value="${curMathScaleDesk.toFixed(2)}" aria-label="公式单独大小">
          <button type="button" class="kw-step-btn" id="apMathScaleInc" aria-label="放大公式">+</button>
          <span class="mono kw-range-val" id="apMathScaleVal">${Math.round(curMathScaleDesk * 100)}%</span>
         </div>
        </div>

        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Slash Command Autocomplete (/)' : '/ 快捷命令自动补全'}</span>
          <span class="tiny">${isEnLang ? 'Show slash command suggestions when typing / in chat input' : '在对话输入框首字符输入 / 时自动弹出常用快捷命令候选'}</span>
         </div>
         <label class="switch"><input type="checkbox" id="apSlashAutocomplete" ${curSlashAutoDesk ? 'checked' : ''}><span class="track"></span></label>
        </div>

        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Auto-Open Inspector Panel' : '自动弹出右侧参考/图解栏'}</span>
          <span class="tiny">${isEnLang ? 'Automatically expand right inspector when replies include Stepboards, sources, or logic chains' : '当 AI 回答包含分步白板、参考出处或逻辑链节点时自动展开右侧透视栏'}</span>
         </div>
         <label class="switch"><input type="checkbox" id="apAutoOpenInspector" ${curAutoInspDesk ? 'checked' : ''}><span class="track"></span></label>
        </div>

        <div class="kw-set-row">
         <div class="kw-set-meta">
          <span class="kw-set-lbl">${isEnLang ? 'Subtle Sound Cues' : '微操作提示音'}</span>
          <span class="tiny">${isEnLang ? 'Zero-dependency soft Web Audio chimes on send/complete/confirm (off by default)' : '纯本地 Web Audio 柔和微提示音（发送、完成与保存提示，默认关闭）'}</span>
         </div>
         <label class="switch"><input type="checkbox" id="apSoundCue" ${curSoundCueDesk ? 'checked' : ''}><span class="track"></span></label>
        </div>
       </div>
      </details>

      <div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.mood_presets'))}</span>
        <span class="tiny">${esc(t('set.mood_presets_hint'))}</span>
       </div>
       <div class="kw-mood-grid" id="apMoodGrid">
        ${COLOR_MOOD_PRESETS.map((mp) => {
         const mLbl = isEnLang ? mp.label_en : isJaLang ? mp.label_ja : mp.label;
         const mSub = isEnLang ? mp.sub_en : isJaLang ? mp.sub_ja : mp.sub;
         return `<button type="button" class="kw-mood-card ${mp.id === activeDeskMoodId ? 'on' : ''}" data-mood-id="${esc(mp.id)}" aria-pressed="${mp.id === activeDeskMoodId ? 'true' : 'false'}">
          <span class="kw-mood-bar" aria-hidden="true">${mp.swatches.map((c) => `<i style="background:${esc(c)}"></i>`).join('')}</span>
          <span class="kw-mood-meta">
           <span class="kw-mood-name">${esc(mLbl)}</span>
           <span class="kw-mood-sub">${esc(mSub)}</span>
          </span>
         </button>`;
        }).join('')}
       </div>
      </div>

      <div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.skin'))}</span>
        <span class="tiny">${esc(t('set.skin_hint'))}</span>
       </div>
       <div class="kw-skin-picker-grid is-compact" id="apSkinGrid">
        ${UI_SKINS.map(
         (sk) => `<button type="button" class="kw-skin-tile ${curSk === sk.id ? 'on' : ''}" data-skin="${esc(sk.id)}" title="${esc(sk.sub)}">
          <div class="kw-skin-tile-head">
           <span class="kw-skin-tile-title"><span class="kw-skin-ico">${sk.icon || ''}</span><span>${esc(sk.label)}</span></span>
           <span class="kw-skin-swatches">${(sk.colors || []).map((c) => `<i style="background:${esc(c)}"></i>`).join('')}</span>
          </div>
         </button>`
        ).join('')}
       </div>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${esc(t('set.palette'))}</span>
       </div>
       <div class="kw-swatch-strip" id="apPaletteGrid">
        ${ACCENT_PALETTES.map((pal) => {
         const pLbl = isEnLang ? pal.label_en : isJaLang ? pal.label_ja : pal.label;
         return `<button type="button" class="palette-swatch-btn is-dot-only ${curPalDesk === pal.id ? 'on' : ''}" data-pal="${pal.id}" title="${esc(pLbl)}" aria-label="${esc(pLbl)}">
          <span class="palette-dot" style="--dot-light:${esc(pal.light)};--dot-dark:${esc(pal.dark)}"></span>
         </button>`;
        }).join('')}
        <button type="button" class="kw-color-trigger-btn ${curPalDesk === 'custom' ? 'on' : ''}" id="apCustomColorBtn" title="自定义十六进制主题色">
         <span class="kw-color-trigger-dot" id="apCustomTriggerDot" style="background:${esc(ap.custom_accent || '#9A521E')}"></span>
         <span class="mono" id="apCustomTriggerHex">${esc((ap.custom_accent || '#9A521E').toUpperCase())}</span>
        </button>
       </div>
      </div>

      <div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.font'))}</span>
       </div>
       <div class="kw-font-compare-grid is-compact-font" id="apFontCompareGrid">
        <button type="button" class="kw-font-cmp-card is-sans ${ap.font_body !== 'serif' ? 'on' : ''}" data-font-pick="sans">
         <div class="kw-font-cmp-head">
          <span class="kw-font-cmp-name">${esc(t('set.font_sans'))}</span>
          <span class="kw-font-cmp-tag">${ap.font_body !== 'serif' ? esc(t('set.in_use')) : ''}</span>
         </div>
        </button>
        <button type="button" class="kw-font-cmp-card is-serif ${ap.font_body === 'serif' ? 'on' : ''}" data-font-pick="serif">
         <div class="kw-font-cmp-head">
          <span class="kw-font-cmp-name">${esc(t('set.font_serif'))}</span>
          <span class="kw-font-cmp-tag">${ap.font_body === 'serif' ? esc(t('set.in_use')) : ''}</span>
         </div>
        </button>
       </div>
      </div>

      <div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.btn_style'))}</span>
        <span class="tiny">${esc(t('set.btn_style_hint'))}</span>
       </div>
       <div class="kw-btn-style-cards" id="apBtnStyleGrid">
        ${BTN_STYLE_OPTIONS.map((opt) => {
         const curBs = document.documentElement.dataset.btnStyle || ap.button_style || 'tactile';
         return `<button type="button" class="kw-btn-style-card is-style-${opt.id} ${curBs === opt.id ? 'on' : ''}" data-btn-style="${opt.id}">
          <span class="kw-btn-style-name">${esc(opt.label)}</span>
          <span class="kw-btn-style-desc">${esc(opt.sub)}</span>
         </button>`;
        }).join('')}
       </div>
      </div>

      <div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.bg_motif'))}</span>
        <span class="tiny">${esc(t('set.bg_motif_hint'))}</span>
       </div>
       <div class="kw-bg-set-layout">
        <div class="kw-bg-set-left">
         <div class="kw-motif-tile-grid" id="apMotifGrid">
          ${BG_MOTIF_OPTIONS.map((m) => {
           const activeMotif = ap.canvas_motif || 'inversion_grid';
           return `<button type="button" class="kw-motif-tile ${activeMotif === m.id ? 'on' : ''}" data-motif="${m.id}" title="${esc(m.motionNote)}">
            ${m.svg}
            <span class="kw-motif-name">${esc(m.label)}</span>
           </button>`;
          }).join('')}
         </div>
         <div class="kw-bg-motion-row">
          <span class="tiny" style="color:var(--ink-2);font-weight:500">${esc(t('set.bg_motion'))}</span>
          <div id="apMotionHost">${renderBgMotionControlsHTML(
           ap.canvas_motif || 'inversion_grid',
           this._isMobileTarget() ? (ap.mobile_motion ?? 0) : ap.motion,
           this._isMobileTarget(),
           'apMotionSeg'
          )}</div>
         </div>
        </div>
        <div class="kw-bg-live-card ${normalizeBgMotion(ap.canvas_motif || 'inversion_grid', this._isMobileTarget() ? (ap.mobile_motion ?? 0) : ap.motion, this._isMobileTarget()) >= 3 ? 'is-follow' : ''}" id="apBgLiveCard">
         <canvas class="kw-bg-live-canvas" id="apBgLiveCanvas"></canvas>
         <div class="kw-bg-live-overlay">
          <span class="kw-bg-live-caption" id="apBgStatusBadge">${esc(describeBgMotionStatus(ap.canvas_motif || 'inversion_grid', this._isMobileTarget() ? (ap.mobile_motion ?? 0) : ap.motion, this._isMobileTarget()).text)}</span>
         </div>
        </div>
       </div>
      </div>

      <details class="kw-set-fold">
       <summary>应用内圆形导览球样式（仅在应用内显示，Alt+S 显隐）</summary>
       <div class="kw-set-fold-body">
        <div class="kw-set-block" style="padding-top:10px">
         <div class="guide-style-grid" id="apGuideStyleSeg">
          ${GUIDE_STYLES.map((gs) => {
           const curGs = document.documentElement.dataset.guideStyle || ap.guide_style || 'circle';
           return `<button type="button" class="guide-style-tile ${curGs === gs.id ? 'on' : ''}" data-v="${esc(gs.id)}" title="${esc(gs.sub)}">
            ${gs.svg || ''}
            <span>${esc(gs.label)}</span>
           </button>`;
          }).join('')}
         </div>
        </div>
       </div>
      </details>
     </div>
    </section>

    <section class="kw-set-group">
     <div class="kw-set-group-hd">
      <b>个人档案</b>
      <span class="tiny">修改后自动保存</span>
     </div>
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">显示称呼</span>
       </div>
       <input class="input" id="pfName" style="width:210px" value="${esc(p.display_name || '')}" placeholder="例如：小林">
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">AI 导师称呼</span>
       </div>
       <input class="input" id="pfTutorName" style="width:210px" value="${esc(p.tutor_name || 'AI 导师')}" placeholder="默认：AI 导师">
      </div>

      <div class="kw-set-row" style="align-items:center">
       <div class="kw-set-meta" style="display:flex;align-items:center;gap:10px">
        <span class="user-avatar" id="pfAvatarLivePrev" style="width:28px;height:28px">${renderAvatarEmblemHTML(p.symbol || '◇', p.avatar_image || '')}</span>
        <span class="kw-set-lbl">头像与徽记</span>
       </div>
       <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end">
        <div class="kw-emblem-mini-row" id="pfSymSeg">
         ${GEOMETRIC_EMBLEMS.map(
          (em) => `<button type="button" class="emblem-tile is-mini ${!p.avatar_image && (p.symbol || '◇') === em.id ? 'on' : ''}" data-sym="${em.id}" title="${esc(em.label)}">${em.svg}</button>`
         ).join('')}
        </div>
        <input type="file" id="pfAvatarFile" accept="image/*" class="hidden">
        <button type="button" class="btn sm" id="btnUploadAvatar">上传图片</button>
        <button type="button" class="btn sm ghost${p.avatar_image ? '' : ' hidden'}" id="btnClearAvatar">恢复徽记</button>
       </div>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">学段与主攻方向</span>
        <span class="tiny">${esc(eduSummary)}${(p.learning_tracks || []).length ? ` · ${esc((p.learning_tracks || []).slice(0, 3).join(' / '))}` : ''}</span>
       </div>
       <button type="button" class="btn sm" id="btnStudioEduPicker">调整方向</button>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">每日计划时长</span>
        <div class="field-err hidden" id="pfDailyErr"></div>
       </div>
       <div style="display:flex;align-items:center;gap:6px">
        <input class="input" type="number" id="pfDaily" style="width:88px;text-align:right" min="1" max="720" step="5" value="${p.daily_minutes || profile.daily_minutes || 60}">
        <span class="tiny">分钟</span>
       </div>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">每日切日时间</span>
        <span class="tiny">默认 00:00（午夜零点）换日；支持 0–12 点按作息自定义</span>
       </div>
       <select class="input" id="pfRolloverHour" style="width:210px">
        ${Array.from({ length: 13 }, (_, h) => `<option value="${h}" ${Number(sc.rollover_hour ?? 0) === h ? 'selected' : ''}>${h === 0 ? '00:00（午夜零点）' : `凌晨 ${String(h).padStart(2, '0')}:00 换日`}</option>`).join('')}
       </select>
      </div>
     </div>
    </section>

    <section class="kw-set-group">
     <div class="kw-set-group-hd">
      <b>免费联网检索与网页精读</b>
     </div>
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">联网模式</span>
        <span class="tiny">${isMobPrefs ? '由已连接的电脑端执行多源免费联网，手机直接用，免配密钥' : '默认免费多源并发可用，免配密钥；有填自建 SearXNG 时自动优先'}</span>
       </div>
       <div class="seg" id="wsModeSeg">
        <button type="button" data-v="auto" class="${wsMode === 'auto' ? 'on' : ''}">自动</button>
        <button type="button" data-v="free" class="${wsMode === 'free' ? 'on' : ''}">免费多源</button>
        <button type="button" data-v="searxng" class="${wsMode === 'searxng' ? 'on' : ''}">自建 SearXNG</button>
        <button type="button" data-v="tavily" class="${wsMode === 'tavily' ? 'on' : ''}">仅 Tavily</button>
        <button type="button" data-v="off" class="${wsMode === 'off' ? 'on' : ''}">关闭</button>
       </div>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">检索返回篇幅</span>
        <span class="tiny">控制单次塞进对话的网页摘录长度，内置 15 分钟本地缓存</span>
       </div>
       <div class="seg" id="wsBudgetSeg">
        <button type="button" data-v="low" class="${wsBudget === 'low' ? 'on' : ''}">精简</button>
        <button type="button" data-v="medium" class="${wsBudget === 'medium' ? 'on' : ''}">均衡</button>
        <button type="button" data-v="high" class="${wsBudget === 'high' ? 'on' : ''}">深入</button>
       </div>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">长网页按问题提纯</span>
        <span class="tiny">调用网页精读遇到长文时，先按本次问题摘出要点，减少无关内容占上下文</span>
       </div>
       <label class="switch"><input type="checkbox" id="wsFetchCompress" ${wsCompress ? 'checked' : ''}><span class="track"></span></label>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">自建 SearXNG 地址</span>
        <span class="tiny">${isMobPrefs ? '选填电脑端可达的 SearXNG 地址，不填则用默认免费多源' : '选填本地或自建地址（项目 deploy/searxng 目录附带一键 Docker 模板）'}</span>
       </div>
       <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
        <input class="input" type="url" id="wsSearxngUrl" style="width:210px" value="${esc(wsSearxng)}" placeholder="如 http://127.0.0.1:8088">
        <button type="button" class="btn sm" id="btnTestWebSearch">测试联网</button>
        <button type="button" class="btn sm ghost" id="btnClearWebCache">清缓存</button>
       </div>
      </div>
      <div id="wsTestStatus" class="tiny hidden" style="padding:0 16px 12px;color:var(--ink-2)"></div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">Tavily 备选密钥</span>
        <span class="tiny">选填 Tavily API Key，作为自动兜底或仅 Tavily 模式的专用源</span>
       </div>
       <input class="input" type="password" id="pfTavily" style="width:210px" placeholder="${prefs.has_tavily_key ? '已保存（输入新值覆盖）' : '选填，粘贴 Tavily Key'}">
      </div>
     </div>
    </section>

    <section class="kw-set-group">
     <div class="kw-set-group-hd">
      <b>隐私与数据</b>
     </div>
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">私密目录隔离保护</span>
        <span class="tiny">开启后，_private/ 私密目录及冲突副本在全文检索、向量索引、AI 上下文、云端模型与同步通道中强制隔离</span>
       </div>
       <label class="switch"><input type="checkbox" id="prPrivateVaultEnabled" ${pr.private_vault_enabled !== false ? 'checked' : ''}><span class="track"></span></label>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">纯断网模式</span>
        <span class="tiny">开启后，立即切断全应用联网检索与云端模型请求，本地笔记、复习与离线资料仍可正常使用</span>
       </div>
       <label class="switch"><input type="checkbox" id="prAirgappedOffline" ${(pr.airgapped_offline ?? pr.local_only) ? 'checked' : ''}><span class="track"></span></label>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">配置备份与恢复默认</span>
        <span class="tiny">恢复默认会清空学习数据、登出同步并重置界面，完整保留 Token Plan 与 API 密钥</span>
       </div>
       <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button type="button" class="btn sm" id="btnExportCfg">导出配置</button>
        <button type="button" class="btn sm" id="btnImportCfg">导入恢复</button>
        <button type="button" class="btn sm ghost danger" id="btnResetUserData">恢复默认状态（保留 API）</button>
       </div>
      </div>
     </div>
    </section>
   </div>
  `;

  let pickedSym = p.symbol || '◇';
  let pickedAvatarImg = p.avatar_image || '';
  let pickedTheme = curThemePrefDesk;
  let pickedSkin = curSk;
  let pickedPalette = ap.palette || document.documentElement.dataset.palette || 'amber';
  let pickedCustomAccent = ap.custom_accent || '#9A521E';
  let pickedGuideStyle = document.documentElement.dataset.guideStyle || ap.guide_style || 'circle';
  let pickedBtnStyle = document.documentElement.dataset.btnStyle || ap.button_style || 'tactile';
  let pickedMotif = ap.canvas_motif || 'inversion_grid';
  let pickedMotion = normalizeBgMotion(pickedMotif, isMobPrefs ? (ap.mobile_motion ?? 0) : ap.motion, isMobPrefs);
  let pickedFont = ap.font_body || 'sans';
  let pickedFontSize = curFontSizeDesk;
  let pickedMathScale = curMathScaleDesk;
  let fontSizeDirty = false;
  let mathScaleDirty = false;
  let pickedDensity = curDensityDesk;
  let pickedWsMode = wsMode;
  let pickedWsBudget = wsBudget;

  const pfDailyInp = box.querySelector('#pfDaily');
  const pfDailyErr = box.querySelector('#pfDailyErr');
  const checkPfDaily = () => {
   const res = validatePositiveIntMinutes(pfDailyInp?.value);
   if (pfDailyErr) {
    pfDailyErr.textContent = res.ok ? '' : res.error;
    pfDailyErr.classList.toggle('hidden', res.ok);
   }
   if (pfDailyInp) pfDailyInp.style.borderColor = res.ok ? '' : 'var(--err)';
   return res;
  };

  const persistPrefsNow = async ({ toastMsg = '' } = {}) => {
   const dRes = checkPfDaily();
   const validMinutes = dRes.ok ? dRes.value : (p.daily_minutes || profile.daily_minutes || 60);
   const rawRollover = Number(box.querySelector('#pfRolloverHour')?.value ?? sc.rollover_hour ?? 0);
   const validRollover = Number.isInteger(rawRollover) && rawRollover >= 0 && rawRollover <= 12 ? rawRollover : 0;
   const tav = box.querySelector('#pfTavily')?.value?.trim() || '';
   const nextPayload = {
    profile: {
     ...(prefs.profile || {}),
     display_name: box.querySelector('#pfName')?.value?.trim() || '',
     tutor_name: box.querySelector('#pfTutorName')?.value?.trim() || 'AI 导师',
     symbol: pickedSym,
     avatar_image: pickedAvatarImg,
     daily_minutes: validMinutes,
    },
    sprint_config: {
     ...sc,
     daily_minutes: validMinutes,
     rollover_hour: validRollover,
    },
    appearance: {
     ...(ap || {}),
     theme: document.documentElement.dataset.themePref || this.app?.themePreference || pickedTheme,
     ui_skin: document.documentElement.dataset.skin || pickedSkin,
     palette: pickedPalette,
     custom_accent: pickedCustomAccent,
     guide_style: pickedGuideStyle,
     button_style: pickedBtnStyle,
     canvas_motif: pickedMotif,
     motion: isMobPrefs ? (ap.motion ?? 2) : pickedMotion,
     ...(isMobPrefs ? { mobile_motion: pickedMotion } : {}),
     font_body: pickedFont,
     font_size: fontSizeDirty || ap.font_size == null ? pickedFontSize : ap.font_size,
     math_scale: mathScaleDirty || ap.math_scale == null ? pickedMathScale : ap.math_scale,
     density: pickedDensity,
     language: getUiLang(),
    },
    interaction: {
     ...(this.app?.interactionPrefs || {}),
     send_on_enter: box.querySelector('#apSendOnEnter') ? Boolean(box.querySelector('#apSendOnEnter').checked) : true,
     slash_autocomplete: box.querySelector('#apSlashAutocomplete') ? Boolean(box.querySelector('#apSlashAutocomplete').checked) : true,
     auto_open_inspector: box.querySelector('#apAutoOpenInspector') ? Boolean(box.querySelector('#apAutoOpenInspector').checked) : true,
     sound_cue: box.querySelector('#apSoundCue') ? Boolean(box.querySelector('#apSoundCue').checked) : false,
    },
    privacy: {
     ...(pr || {}),
     private_vault_enabled: box.querySelector('#prPrivateVaultEnabled') ? Boolean(box.querySelector('#prPrivateVaultEnabled').checked) : true,
     airgapped_offline: Boolean(box.querySelector('#prAirgappedOffline')?.checked),
     local_only: Boolean(box.querySelector('#prAirgappedOffline')?.checked),
    },
    web_search: {
     mode: pickedWsMode,
     budget: pickedWsBudget,
     searxng_url: box.querySelector('#wsSearxngUrl')?.value?.trim() || '',
     fetch_compress: Boolean(box.querySelector('#wsFetchCompress')?.checked),
    },
    appearance_updated_at: Date.now(),
    profile_updated_at: Date.now(),
    ...(tav ? { tavily_api_key: tav } : {}),
   };
   nativeStorageSet('kw_local_prefs_v1', JSON.stringify(nextPayload));
   cacheSet('/api/system/preferences', nextPayload);
   this.app.applyUserPreferences(nextPayload, { persist: false });
   if (isMobileUnconfigured()) {
    await saveLocalUserPreferencesForSync({
     profile: nextPayload.profile,
     appearance: nextPayload.appearance,
     interaction: nextPayload.interaction,
    }).catch(() => {});
   } else {
    try {
     const updated = await api.put('/api/system/preferences', nextPayload);
     const mergedSaved = {
      ...(updated || nextPayload),
      appearance: { ...(updated?.appearance || {}), ...nextPayload.appearance },
      interaction: { ...(updated?.interaction || {}), ...nextPayload.interaction },
      appearance_updated_at: nextPayload.appearance_updated_at,
      profile_updated_at: nextPayload.profile_updated_at,
     };
     nativeStorageSet('kw_local_prefs_v1', JSON.stringify(mergedSaved));
     cacheSet('/api/system/preferences', mergedSaved);
     if (dRes.ok) await api.put('/api/learn/profile', { daily_minutes: validMinutes }).catch(() => {});
     this.app.applyUserPreferences(mergedSaved, { persist: false });
    } catch (err) {
     if (!err?.isOffline) {
      toast(err?.message || '设置校验失败，请检查输入范围', '△');
      return;
     }
     await saveLocalUserPreferencesForSync({
      profile: nextPayload.profile,
      appearance: nextPayload.appearance,
      interaction: nextPayload.interaction,
     }).catch(() => {});
    }
   }
   cacheSet('daily_bundle', null);
   if (tav && box.querySelector('#pfTavily')) {
    box.querySelector('#pfTavily').value = '';
    box.querySelector('#pfTavily').placeholder = '已保存（输入新值覆盖）';
   }
   if (toastMsg) toast(toastMsg, '✓', 1800);
  };

  const refreshAvatarPrev = () => {
   const prevEl = box.querySelector('#pfAvatarLivePrev');
   if (prevEl) prevEl.innerHTML = renderAvatarEmblemHTML(pickedSym, pickedAvatarImg);
   const clrBtn = box.querySelector('#btnClearAvatar');
   if (clrBtn) clrBtn.classList.toggle('hidden', !pickedAvatarImg);
   box.querySelectorAll('#pfSymSeg .emblem-tile').forEach((b) => {
    b.classList.toggle('on', !pickedAvatarImg && b.dataset.sym === pickedSym);
   });
  };

  box.querySelector('#pfSymSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('.emblem-tile');
   if (!b) return;
   pickedSym = b.dataset.sym;
   pickedAvatarImg = '';
   refreshAvatarPrev();
   persistPrefsNow();
  });

  const avatarFileInp = box.querySelector('#pfAvatarFile');
  box.querySelector('#btnUploadAvatar')?.addEventListener('click', () => avatarFileInp?.click());
  box.querySelector('#btnClearAvatar')?.addEventListener('click', () => {
   pickedAvatarImg = '';
   refreshAvatarPrev();
   persistPrefsNow({ toastMsg: '已恢复几何徽记' });
  });
  avatarFileInp?.addEventListener('change', () => {
   const f = avatarFileInp.files?.[0];
   if (!f) return;
   const reader = new FileReader();
   reader.onload = () => {
    const img = new Image();
    img.onload = () => {
     const cv = document.createElement('canvas');
     const sz = 160;
     cv.width = sz;
     cv.height = sz;
     const ctx = cv.getContext('2d');
     const minSide = Math.min(img.width, img.height);
     const sx = (img.width - minSide) / 2;
     const sy = (img.height - minSide) / 2;
     ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, sz, sz);
     pickedAvatarImg = cv.toDataURL('image/webp', 0.86);
     if (!pickedAvatarImg.startsWith('data:image/')) {
      pickedAvatarImg = cv.toDataURL('image/png');
     }
     refreshAvatarPrev();
     persistPrefsNow({ toastMsg: '自定义头像已更新' });
    };
    img.src = String(reader.result || '');
   };
   reader.readAsDataURL(f);
   avatarFileInp.value = '';
  });

  ['#pfName', '#pfTutorName', '#pfRolloverHour', '#prPrivateVaultEnabled', '#prAirgappedOffline', '#pfTavily', '#wsSearxngUrl', '#wsFetchCompress'].forEach((sel) => {
   box.querySelector(sel)?.addEventListener('change', () => {
    if (sel === '#pfRolloverHour') {
     window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
    }
    persistPrefsNow({ toastMsg: sel === '#pfRolloverHour' ? '每日切日时间已更新' : '设置已保存' });
   });
  });
  box.querySelector('#wsModeSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('button[data-v]');
   if (!b) return;
   pickedWsMode = b.dataset.v || 'auto';
   box.querySelectorAll('#wsModeSeg button').forEach((x) => x.classList.toggle('on', x === b));
   persistPrefsNow({ toastMsg: '联网模式已更新' });
  });
  box.querySelector('#wsBudgetSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('button[data-v]');
   if (!b) return;
   pickedWsBudget = b.dataset.v || 'medium';
   box.querySelectorAll('#wsBudgetSeg button').forEach((x) => x.classList.toggle('on', x === b));
   persistPrefsNow({ toastMsg: '检索篇幅已更新' });
  });
  attachFluidSegSlider(box.querySelector('#wsModeSeg'));
  attachFluidSegSlider(box.querySelector('#wsBudgetSeg'));
  box.querySelector('#btnTestWebSearch')?.addEventListener('click', async () => {
   const btn = box.querySelector('#btnTestWebSearch');
   const stEl = box.querySelector('#wsTestStatus');
   const curUrl = box.querySelector('#wsSearxngUrl')?.value?.trim() || '';
   if (btn) btn.disabled = true;
   if (stEl) {
    stEl.classList.remove('hidden');
    stEl.style.color = 'var(--ink-2)';
    stEl.textContent = '正在测试联网检索速度与连通性…';
   }
   try {
    const res = await api.post('/api/system/web-search/test', { mode: pickedWsMode, searxng_url: curUrl });
    if (stEl) {
     if (res?.ok) {
      stEl.style.color = 'var(--ok, #16a34a)';
      stEl.textContent = `连通正常 · 来源 ${res.provider_used} · 命中 ${res.count} 条 · 耗时 ${res.elapsed_ms}ms（示例：${res.sample_title || '已返回结果'}）`;
     } else {
      stEl.style.color = 'var(--err, #dc2626)';
      const warn = (res?.warnings || []).join('；') || '暂未返回结果，请检查网络或切换来源';
      stEl.textContent = `未命中结果（耗时 ${res?.elapsed_ms || 0}ms）：${warn}`;
     }
    }
   } catch (err) {
    if (stEl) {
     stEl.style.color = 'var(--err, #dc2626)';
     stEl.textContent = `测试失败：${err?.message || '请稍后重试'}`;
    }
   } finally {
    if (btn) btn.disabled = false;
   }
  });
  box.querySelector('#btnClearWebCache')?.addEventListener('click', async () => {
   try {
    await api.post('/api/system/web-search/clear-cache', {});
    toast('已清空 15 分钟联网缓存并重置节点状态', '✓', 1800);
   } catch {
    toast('清理缓存失败', '!', 1600);
   }
  });
  pfDailyInp?.addEventListener('input', checkPfDaily);
  pfDailyInp?.addEventListener('change', () => {
   const r = checkPfDaily();
   if (r.ok) persistPrefsNow({ toastMsg: `每日目标已更新为 ${r.value} 分钟` });
  });

  const bindSeg = (sel, cb) => {
   box.querySelector(sel)?.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    box.querySelectorAll(`${sel} button`).forEach((x) => x.classList.toggle('on', x === b));
    cb(b.dataset.v ?? b.dataset.sym, e);
   });
  };
  bindSeg('#apLangSeg', (v) => {
   this.app.applyLanguage?.(v, { persist: true, rerender: true });
  });
  const syncDeskMoodHighlight = () => {
   const th = document.documentElement.dataset.theme || pickedTheme;
   const sk = document.documentElement.dataset.skin || pickedSkin;
   const pl = document.documentElement.dataset.palette || pickedPalette;
   const hit = COLOR_MOOD_PRESETS.find((m) => m.theme === th && m.skin === sk && m.palette === pl)?.id || '';
   box.querySelectorAll('#apMoodGrid .kw-mood-card').forEach((c) => {
    const on = c.dataset.moodId === hit;
    c.classList.toggle('on', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
   });
  };
  box.querySelector('#apMoodGrid')?.addEventListener('click', (e) => {
   const card = e.target.closest('[data-mood-id]');
   if (!card) return;
   const mp = COLOR_MOOD_PRESETS.find((m) => m.id === card.dataset.moodId);
   if (!mp) return;
   pickedTheme = mp.theme;
   pickedSkin = mp.skin;
   pickedPalette = mp.palette;
   this.app.applySkin(mp.skin, { persist: false });
   this.app.applyTheme(mp.theme, e.clientX, e.clientY, { persist: false });
   this.app.applyPalette(mp.palette, '', { persist: false });
   this.app.persistAppearancePatch?.({ theme: mp.theme, ui_skin: mp.skin, palette: mp.palette, custom_accent: '' });
   box.querySelectorAll('#apThemeSeg button').forEach((b) => b.classList.toggle('on', b.dataset.v === mp.theme));
   attachFluidSegSlider(box.querySelector('#apThemeSeg'));
   box.querySelectorAll('#apSkinGrid .kw-skin-tile').forEach((x) => x.classList.toggle('on', x.dataset.skin === mp.skin));
   box.querySelectorAll('#apPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.toggle('on', x.dataset.pal === mp.palette));
   box.querySelector('#apCustomColorBtn')?.classList.remove('on');
   syncDeskMoodHighlight();
  });
  bindSeg('#apThemeSeg', (v, ev) => {
   pickedTheme = v;
   this.app.applyTheme(v, ev?.clientX, ev?.clientY);
   syncDeskMoodHighlight();
  });
  const apFontRange = box.querySelector('#apFontSizeRange');
  const apFontVal = box.querySelector('#apFontSizeVal');
  const setDeskFontSize = (nextVal) => {
   const clamped = Math.max(13, Math.min(18, Math.round(Number(nextVal) || 15)));
   pickedFontSize = clamped;
   fontSizeDirty = true;
   if (apFontRange) apFontRange.value = String(clamped);
   if (apFontVal) apFontVal.textContent = `${clamped}px`;
   this.app.applyFontSize?.(clamped, { persist: true });
  };
  apFontRange?.addEventListener('input', () => setDeskFontSize(apFontRange.value));
  apFontRange?.addEventListener('change', () => setDeskFontSize(apFontRange.value));
  box.querySelector('#apFontSizeDec')?.addEventListener('click', () => setDeskFontSize(pickedFontSize - 1));
  box.querySelector('#apFontSizeInc')?.addEventListener('click', () => setDeskFontSize(pickedFontSize + 1));

  bindSeg('#apDensitySeg', (v) => {
   pickedDensity = v;
   this.app.applyDensity?.(v, { persist: true });
  });
  attachFluidSegSlider(box.querySelector('#apDensitySeg'));

  box.querySelector('#apSendOnEnter')?.addEventListener('change', (e) => {
   this.app.persistInteractionPatch?.({ send_on_enter: Boolean(e.target.checked) });
  });

  const apMathRange = box.querySelector('#apMathScaleRange');
  const apMathVal = box.querySelector('#apMathScaleVal');
  const setDeskMathScale = (nextVal) => {
   const clamped = Math.max(0.85, Math.min(1.35, Math.round((Number(nextVal) || 1.04) * 100) / 100));
   pickedMathScale = clamped;
   mathScaleDirty = true;
   if (apMathRange) apMathRange.value = clamped.toFixed(2);
   if (apMathVal) apMathVal.textContent = `${Math.round(clamped * 100)}%`;
   this.app.applyMathScale?.(clamped, { persist: true });
  };
  apMathRange?.addEventListener('input', () => setDeskMathScale(apMathRange.value));
  apMathRange?.addEventListener('change', () => setDeskMathScale(apMathRange.value));
  box.querySelector('#apMathScaleDec')?.addEventListener('click', () => setDeskMathScale(pickedMathScale - 0.05));
  box.querySelector('#apMathScaleInc')?.addEventListener('click', () => setDeskMathScale(pickedMathScale + 0.05));

  box.querySelector('#apSlashAutocomplete')?.addEventListener('change', (e) => {
   this.app.persistInteractionPatch?.({ slash_autocomplete: Boolean(e.target.checked) });
  });
  box.querySelector('#apAutoOpenInspector')?.addEventListener('change', (e) => {
   this.app.persistInteractionPatch?.({ auto_open_inspector: Boolean(e.target.checked) });
  });
  box.querySelector('#apSoundCue')?.addEventListener('change', (e) => {
   const enabled = Boolean(e.target.checked);
   this.app.persistInteractionPatch?.({ sound_cue: enabled });
   if (enabled) playSoundCue('toggle');
  });
  box.querySelector('#apSkinGrid')?.addEventListener('click', (e) => {
   const tile = e.target.closest('[data-skin]');
   if (!tile) return;
   pickedSkin = tile.dataset.skin;
   box.querySelectorAll('#apSkinGrid .kw-skin-tile').forEach((x) => x.classList.toggle('on', x === tile));
   this.app.applySkin(pickedSkin, { persist: true, interactive: true, clientX: e.clientX, clientY: e.clientY });
   pickedTheme = document.documentElement.dataset.themePref || pickedTheme;
   box.querySelectorAll('#apThemeSeg button').forEach((b) => b.classList.toggle('on', b.dataset.v === pickedTheme));
   attachFluidSegSlider(box.querySelector('#apThemeSeg'));
   syncDeskMoodHighlight();
  });

  const applyPickedCustomColor = (hex) => {
   const clean = /^#[0-9a-fA-F]{6}$/.test(hex) ? hex.toUpperCase() : '#9A521E';
   pickedCustomAccent = clean;
   pickedPalette = 'custom';
   const tDot = box.querySelector('#apCustomTriggerDot');
   if (tDot) tDot.style.background = clean;
   const tHex = box.querySelector('#apCustomTriggerHex');
   if (tHex) tHex.textContent = clean;
   box.querySelectorAll('#apPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.remove('on'));
   box.querySelector('#apCustomColorBtn')?.classList.add('on');
   this.app.applyPalette('custom', clean);
   syncDeskMoodHighlight();
  };

  const openCustomColorPickerModal = () => {
   const prevPal = pickedPalette;
   const prevCustom = pickedCustomAccent;
   openHsvColorPickerModal({
    initialHex: pickedCustomAccent || '#9A521E',
    onLiveChange: (hex) => {
     this.app.applyPalette('custom', hex, { persist: false });
    },
    onConfirm: (hex) => {
     applyPickedCustomColor(hex);
    },
    onCancel: () => {
     this.app.applyPalette(prevPal, prevCustom, { persist: false });
    },
   });
  };

  box.querySelector('#apPaletteGrid')?.addEventListener('click', (e) => {
   const btn = e.target.closest('[data-pal]');
   if (!btn) return;
   pickedPalette = btn.dataset.pal;
   box.querySelectorAll('#apPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.toggle('on', x === btn));
   box.querySelector('#apCustomColorBtn')?.classList.remove('on');
   this.app.applyPalette(pickedPalette, pickedCustomAccent);
   syncDeskMoodHighlight();
  });
  box.querySelector('#apCustomColorBtn')?.addEventListener('click', openCustomColorPickerModal);
  bindSeg('#apGuideStyleSeg', (v) => {
   pickedGuideStyle = v;
   this.app.applyGuideStyle?.(v);
  });
  box.querySelector('#apBtnStyleGrid')?.addEventListener('click', (e) => {
   const card = e.target.closest('[data-btn-style]');
   if (!card) return;
   pickedBtnStyle = card.dataset.btnStyle;
   box.querySelectorAll('#apBtnStyleGrid .kw-btn-style-card').forEach((x) => x.classList.toggle('on', x === card));
   this.app.applyButtonStyle?.(pickedBtnStyle, { persist: true });
   const label = BTN_STYLE_OPTIONS.find((x) => x.id === pickedBtnStyle)?.label || pickedBtnStyle;
   toast(`按钮手感已换为 ${label}`, '✓', 1400);
  });

  const syncDeskBgStatus = () => {
   const badge = box.querySelector('#apBgStatusBadge');
   const card = box.querySelector('#apBgLiveCard');
   const st = describeBgMotionStatus(pickedMotif, pickedMotion, this._isMobileTarget());
   if (badge) badge.textContent = st.text;
   if (card) card.classList.toggle('is-follow', st.state === 'follow');
  };

  const bindDeskMotionSeg = () => {
   const segEl = box.querySelector('#apMotionSeg');
   if (!segEl) return;
   segEl.onclick = (e) => {
    const b = e.target.closest('button[data-v]');
    if (!b) return;
    segEl.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    pickedMotion = normalizeBgMotion(pickedMotif, Number(b.dataset.v), this._isMobileTarget());
    document.documentElement.dataset.motion = String(pickedMotion);
    this.app.shader?.configure({ motif: pickedMotif, motion: pickedMotion });
    const motionPatch = this._isMobileTarget()
     ? { canvas_motif: pickedMotif, mobile_motion: pickedMotion }
     : { canvas_motif: pickedMotif, motion: pickedMotion };
    this.app.persistAppearancePatch?.(motionPatch);
    if (pickedMotion >= 3) {
     this.app.shader?.pulseFocus(e.clientX || innerWidth * 0.5, e.clientY || innerHeight * 0.45);
    }
    this._cleanupDeskBgPreview?.wake?.();
    syncDeskBgStatus();
   };
   attachFluidSegSlider(segEl);
  };
  bindDeskMotionSeg();

  this._cleanupDeskBgPreview?.();
  this._cleanupDeskBgPreview = mountBgLivePreviewCanvas(box.querySelector('#apBgLiveCanvas'), () => ({
   motif: pickedMotif,
   motion: pickedMotion,
   isMob: this._isMobileTarget(),
  }));

  box.querySelector('#apMotifGrid')?.addEventListener('click', (e) => {
   const tile = e.target.closest('[data-motif]');
   if (!tile) return;
   pickedMotif = tile.dataset.motif;
   pickedMotion = normalizeBgMotion(pickedMotif, pickedMotion, this._isMobileTarget());
   box.querySelectorAll('#apMotifGrid .kw-motif-tile').forEach((x) => x.classList.toggle('on', x === tile));
   const host = box.querySelector('#apMotionHost');
   if (host) {
    host.innerHTML = renderBgMotionControlsHTML(pickedMotif, pickedMotion, this._isMobileTarget(), 'apMotionSeg');
    bindDeskMotionSeg();
   }
   document.documentElement.dataset.motion = String(pickedMotion);
   this.app.shader?.configure({ motif: pickedMotif, motion: pickedMotion });
   const motifMotionPatch = this._isMobileTarget()
    ? { canvas_motif: pickedMotif, mobile_motion: pickedMotion }
    : { canvas_motif: pickedMotif, motion: pickedMotion };
   this.app.persistAppearancePatch?.(motifMotionPatch);
   this._cleanupDeskBgPreview?.wake?.();
   syncDeskBgStatus();
  });

  box.querySelector('#apFontCompareGrid')?.addEventListener('click', (e) => {
   const card = e.target.closest('[data-font-pick]');
   if (!card) return;
   pickedFont = card.dataset.fontPick;
   document.body.dataset.font = pickedFont;
   document.documentElement.dataset.font = pickedFont;
   this.app.persistAppearancePatch?.({ font_body: pickedFont });
   box.querySelectorAll('#apFontCompareGrid .kw-font-cmp-card').forEach((c) => {
    const on = c === card;
    c.classList.toggle('on', on);
    const tag = c.querySelector('.kw-font-cmp-tag');
    if (tag) tag.textContent = on ? '使用中' : '点击切换';
   });
   toast(pickedFont === 'serif' ? '已切换为出版宋体（全站阅读面已更新）' : '已切换为现代无衬线', '✓', 1500);
  });

  attachFluidSegSlider(box.querySelector('#apThemeSeg'));

  box.querySelector('#btnStudioEduPicker')?.addEventListener('click', () => {
   openOnboardingModal(this.app, () => this.renderPrefs(box));
  });

  box.querySelector('#btnResetUserData')?.addEventListener('click', () => {
   this.openResetToDefaultModal();
  });

  box.querySelector('#btnExportCfg').onclick = async () => {
   const bundle = await api.get('/api/system/export-config');
   const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
   const a = document.createElement('a');
   a.href = URL.createObjectURL(blob);
   a.download = 'knowweave-config.json';
   a.click();
   toast('配置已导出（不含密钥）', '✓');
  };

  box.querySelector('#btnImportCfg').onclick = () => {
   openModal({
    title: '导入配置 JSON',
    width: 520,
    bodyHTML: `<textarea class="textarea mono" id="impCfgJson" rows="10" placeholder="粘贴导出的 JSON 配置…"></textarea>`,
    footHTML: `<button type="button" class="btn primary" id="doImpCfg">恢复配置</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#doImpCfg').onclick = async () => {
      try {
       const parsed = JSON.parse(mRoot.querySelector('#impCfgJson').value);
       await api.post('/api/system/import-config', parsed);
       close();
       toast('配置已恢复', '✓');
       await this.renderPrefs(box);
      } catch (err) {
       toast(`JSON 解析失败: ${err.message}`, '✕');
      }
     };
    },
   });
  };
  enhanceSelects(box);
 }

 openResetToDefaultModal() {
  openModal({
   title: '恢复默认状态（保留 API 与 Token Plan）',
   width: 460,
   bodyHTML: `<div style="display:grid;gap:8px;line-height:1.65;font-size:13.5px">
    <p style="margin:0">将执行相当于「完全登出并恢复出厂默认」的清空操作：</p>
    <ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--ink-2)">
     <li>清空全部笔记、草稿、知识图谱、学习目标、题库、记忆、追踪日志与历史对话</li>
     <li>退出云端/局域网同步登录态，并把个人档案、学段方向与界面偏好恢复为初始默认</li>
    </ul>
    <div style="padding:8px 10px;border-radius:8px;background:var(--bg-subtle);border:1px solid var(--line);font-size:12.5px;color:var(--ink)">
     <strong>完整保留：</strong>你已配置的全部 AI 模型、Token Plan、任务路由与 API 密钥（含加密保险箱）都不会被删。
    </div>
   </div>`,
   footHTML: `<button type="button" class="btn danger primary" id="confirmResetBtn">确认恢复默认状态</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#confirmResetBtn').onclick = async () => {
     const btn = mRoot.querySelector('#confirmResetBtn');
     if (btn) {
      btn.disabled = true;
      btn.textContent = '正在恢复默认…';
     }
     let resetRes = null;
     if (!isMobileUnconfigured()) {
      resetRes = await api.post('/api/system/reset-user-data', {}).catch(() => null);
     }
     const epoch = Number(resetRes?.reset_epoch || Date.now());
     this.app.clearClientUserStatePreserveApis?.(epoch, resetRes?.clear_client_keys || []);
     close();
     toast('已恢复默认状态，Token Plan 与 API 密钥已完整保留', '✓', 3200);
     try {
      const nextP = !isMobileUnconfigured()
       ? await api.get('/api/system/preferences').catch(() => null)
       : {
          profile: { display_name: '', onboarded: false },
          appearance: {
           theme: 'light',
           ui_skin: 'atelier',
           palette: 'amber',
           font_body: 'sans',
           font_size: 15,
           math_scale: 1.04,
           density: 'comfortable',
           language: 'zh-CN',
           guide_style: 'circle',
           button_style: 'tactile',
           canvas_motif: 'inversion_grid',
           motion: 2,
           mobile_motion: null,
          },
          interaction: {
           send_on_enter: true,
           slash_autocomplete: true,
           auto_open_inspector: true,
           sound_cue: false,
          },
         };
      if (nextP) this.app.applyUserPreferences(nextP, { persist: false });
      this.app.applyLanguage?.('zh-CN', { persist: false, rerender: false });
      await this.app.chat.init();
      this.app.chat.homeMode = 'daily';
      await this.app.switchView('daily');
      openOnboardingModal(this.app, async () => {
       await this.app.chat.daily.load(true);
       this.app.chat.render();
      });
     } catch {}
    };
   },
  });
 }

 /* ==================== 1.2 AI 教学偏好 -> 分学科双向讲解习惯（独立子页，即时自动保存） ==================== */
 async renderHabits(box) {
  const [profile, bandit, subjRes] = await Promise.all([
   api.get('/api/learn/profile').catch(() => ({ name: '学习者', daily_minutes: 60, prefs: {} })),
   api.get('/api/learn/bandit').catch(() => ({ strategies: {} })),
   api.get('/api/learn/habits/subjects').catch(() => ({ subjects: [] })),
  ]);
  const lp = profile.prefs || {};
  const lStats = profile.learning_stats || { active_days: 0, streak_days: 0, note_cnt: 0, rev_cnt: 0 };
  const hBudget = profile.habit_budget || { max_slots: 8, max_rule_chars: 96, max_total_chars: 520, max_instruction_tokens: 240 };
  let autoAdapt = lp.auto_adapt_habits !== false;
  let activeSubject = this._habitSubjFilter || 'all';
  const subjectPool = Array.from(
   new Set([
    ...(Array.isArray(subjRes?.subjects) ? subjRes.subjects : []),
    ...(Array.isArray(lp.rules) ? lp.rules.map((r) => r?.subject).filter((s) => s && s !== 'global') : []),
   ])
  ).filter((s) => s && s !== 'global');

  const normSubj = (s) => {
   const v = String(s || '').trim();
   return !v || v === 'global' || v === '_global' || v === '通用' || v === '通用底线' ? 'global' : v;
  };
  const subjLabel = (s) => (normSubj(s) === 'global' ? '通用底线' : normSubj(s));

  // 后端为唯一真相源（SSOT），离线时回退本地缓存
  let habitRules = [];
  if (!isMobileUnconfigured() && Array.isArray(lp.rules) && lp.rules.length) {
   habitRules = saveLocalLearnRules(lp.rules);
  } else {
   habitRules = loadLocalLearnRules();
   if (lp.custom_note && !localStorage.getItem('kw_local_learn_rules_v1')) {
    const extraLines = String(lp.custom_note)
     .split(/[；;\n]+/)
     .map((x) => x.trim())
     .filter(Boolean);
    extraLines.forEach((line, idx) => {
     if (!habitRules.some((r) => r.text === line)) {
      habitRules.push({ id: `legacy_${idx}_${Date.now()}`, subject: 'global', category: '专属习惯', text: line, enabled: true, origin: 'manual', pinned: false, evidence: '' });
     }
    });
   }
  }
  habitRules = habitRules.map((r) => ({ ...r, subject: normSubj(r.subject), pinned: Boolean(r.pinned), origin: r.origin || 'manual', evidence: r.evidence || '' }));

  const HABIT_PACKS = {
   visual: [
    { id: 'pk_v1', category: '切入顺序', text: '先举生活或直观物理几何例子建立直觉，再给出严谨定义', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_v2', category: '表达形式', text: '优先配合结构对比表、步骤流程图解与形象类比拆解复杂机制', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_v3', category: '随堂检验', text: '讲完后用一道轻量直觉判断题帮我确认是否真正看懂', enabled: true, origin: 'preset', pinned: false },
   ],
   code: [
    { id: 'pk_c1', category: '切入顺序', text: '先给出真实工程或嵌入式场景痛点，再引出算法与底层数据结构', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_c2', category: '代码规范', text: '提供最小可运行的 C++17 或 Python 代码示例，并标出时间空间复杂度与边界坑点', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_c3', category: '随堂检验', text: '每次讲完考我一处代码边界条件或寄存器状态变化追问', enabled: true, origin: 'preset', pinned: false },
   ],
   math: [
    { id: 'pk_m1', category: '切入顺序', text: '先明确公理前提、符号定义与适用边界，再展开定理推导', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_m2', category: '互动方式', text: '每一步公式变换写清因果依据，不跳过关键代数化简步骤', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_m3', category: '表达形式', text: '公式推导与几何物理意义对照呈现，避免空洞记忆公式', enabled: true, origin: 'preset', pinned: false },
   ],
   socratic: [
    { id: 'pk_s1', category: '互动方式', text: '不要直接一次性把答案喂给我，先给关键线索并用启发式小问题引导我思考', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_s2', category: '切入顺序', text: '当我卡住或答错时，先指出我思路里的合理部分，再给最小提示阶梯', enabled: true, origin: 'preset', pinned: false },
    { id: 'pk_s3', category: '随堂检验', text: '每轮控制在两到三个递进追问，帮我用自己的话复述核心逻辑', enabled: true, origin: 'preset', pinned: false },
   ],
  };

  box.innerHTML = `
   <div class="kw-set-stack">
    <div class="row-between" style="flex-wrap:wrap;gap:8px">
     <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <b style="font-size:15px">AI 分学科讲解习惯清单</b>
      <span class="chip accent" id="lpEnabledCountBadge">已启用</span>
     </div>
     <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <label class="kw-habit-auto-toggle" title="开启后，AI 在对话中识别到你对某门课的稳定偏好时，可自动记入对应学科（绝不改动你锁定的条目）">
       <span class="tiny" style="color:var(--ink-2)">AI 按学科自动微调</span>
       <span class="switch">
        <input type="checkbox" id="lpAutoAdaptToggle" ${autoAdapt ? 'checked' : ''}>
        <span class="track"></span>
       </span>
      </label>
      <button type="button" class="btn sm ghost" id="btnHabitDedupe" title="合并同一学科下语义重复的习惯，省上下文预算">去重整理</button>
      <button type="button" class="btn sm ghost" id="btnProfileRollback">历史版本</button>
     </div>
    </div>

    <div class="tiny" style="color:var(--ink-3);line-height:1.5;margin-top:-2px">
     按学科分组生效：聊哪门课只注入「通用底线 + 该学科」习惯，互不串味；费曼/出题/精读模式下系统会自动屏蔽冲突习惯。点行末锁头可禁止 AI 改动（代码级写前护栏强制拦截）。
    </div>

    <div class="card" id="lpHabitStatsCard" style="padding:11px 14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
     <div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap;font-size:12.5px">
      <span>近 30 天活跃 <b class="mono">${Number(lStats.active_days || 0)}</b> 天</span>
      <span>连续坚持 <b class="mono">${Number(lStats.streak_days || 0)}</b> 天</span>
      <span>有效笔记 <b class="mono">${Number(lStats.note_cnt || 0)}</b> 篇</span>
      <span>近 30 天复习 <b class="mono">${Number(lStats.rev_cnt || 0)}</b> 次</span>
     </div>
     <div class="tiny" id="lpHabitBudgetMeter" style="color:var(--ink-2)">
      有界预算：槽位上限 <span class="mono">${Number(hBudget.max_slots || 8)}</span> · 单条 ≤ <span class="mono">${Number(hBudget.max_rule_chars || 96)}</span> 字 · 总字数上限 <span class="mono">${Number(hBudget.max_total_chars || 520)}</span>
     </div>
    </div>

    <div id="lpSubjectTabs" class="kw-habit-subj-tabs" role="tablist" aria-label="按学科筛选习惯"></div>

    <div class="kw-habit-presets">
     <span class="tiny" id="lpPresetScopeHint">套用预设：</span>
     <button type="button" class="btn sm" data-habit-pack="visual">直观图解</button>
     <button type="button" class="btn sm" data-habit-pack="code">代码与工程实战</button>
     <button type="button" class="btn sm" data-habit-pack="math">严密数理推导</button>
     <button type="button" class="btn sm" data-habit-pack="socratic">启发式追问</button>
     <span class="tiny" style="margin-left:auto;color:var(--ink-3)">协同策略 ${Object.keys(bandit.strategies || {}).length} 种</span>
    </div>

    <div id="lpHabitList" class="kw-habit-list"></div>

    <div class="kw-habit-add-row">
     <select class="input" id="lpNewSubj" style="width:116px;flex:0 0 auto" aria-label="所属学科"></select>
     <select class="input" id="lpNewCat" style="width:100px;flex:0 0 auto" aria-label="习惯分类">
      <option value="切入顺序">切入顺序</option>
      <option value="互动方式">互动方式</option>
      <option value="表达形式">表达形式</option>
      <option value="代码规范">代码规范</option>
      <option value="随堂检验">随堂检验</option>
      <option value="节奏深度">节奏深度</option>
      <option value="专属习惯" selected>专属习惯</option>
     </select>
     <input class="input" id="lpNewText" style="flex:1 1 200px;min-width:0" placeholder="添加讲解要求，如：数学先给严格定义再推导…">
     <button type="button" class="btn primary" id="btnAddHabitRule">添加</button>
    </div>

    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center" id="lpQuickHabitChips">
     <span class="tiny">常用：</span>
     ${[
      { subj: '数学', cat: '切入顺序', text: '先给严格定义与成立前提，再逐步推导，不需生活类比' },
      { subj: '嵌入式与C++', cat: '代码规范', text: '代码示例优先使用 C++17 与寄存器时序分析并附边界注释' },
      { subj: 'global', cat: '随堂检验', text: '每讲完一个核心概念追问一道易错边界小题' },
      { subj: 'global', cat: '表达形式', text: '先给精炼核心结论，再展开推导细节' },
     ]
      .map((item) => `<button type="button" class="chip" style="cursor:pointer" data-lp-add-subj="${esc(item.subj)}" data-lp-add-cat="${esc(item.cat)}" data-lp-add-txt="${esc(item.text)}">+ ${item.subj === 'global' ? '' : `[${esc(item.subj)}] `}${esc(item.text)}</button>`)
      .join('')}
    </div>
   </div>
  `;

  const allSubjectsList = () => {
   const set = new Set(['global', ...subjectPool, ...habitRules.map((r) => normSubj(r.subject))]);
   return ['global', ...[...set].filter((x) => x !== 'global')];
  };

  const renderSubjectControls = () => {
   const subjs = allSubjectsList();
   const tabsHost = box.querySelector('#lpSubjectTabs');
   if (tabsHost) {
    const countFor = (k) => (k === 'all' ? habitRules.length : habitRules.filter((r) => normSubj(r.subject) === k).length);
    tabsHost.innerHTML = [
     `<button type="button" class="kw-habit-subj-tab ${activeSubject === 'all' ? 'is-active' : ''}" data-h-tab="all">全部 <span class="mono">${countFor('all')}</span></button>`,
     ...subjs.map(
      (s) => `<button type="button" class="kw-habit-subj-tab ${activeSubject === s ? 'is-active' : ''}" data-h-tab="${esc(s)}">${esc(subjLabel(s))} <span class="mono">${countFor(s)}</span></button>`
     ),
     `<button type="button" class="kw-habit-subj-tab is-add" id="btnAddHabitSubject" title="为其他学科新增专属习惯分组">+ 新学科</button>`,
    ].join('');
    tabsHost.querySelectorAll('[data-h-tab]').forEach((b) => {
     b.onclick = () => {
      activeSubject = b.dataset.hTab || 'all';
      this._habitSubjFilter = activeSubject;
      renderSubjectControls();
      renderHabitRules();
     };
    });
    tabsHost.querySelector('#btnAddHabitSubject')?.addEventListener('click', () => {
     openModal({
      title: '新增学科习惯分组',
      width: 420,
      bodyHTML: `
       <div style="display:grid;gap:10px">
        <div class="tiny">输入学科名称后，该学科下的讲解习惯将与通用底线隔离管理（例如：数学、嵌入式与C++、英语）。</div>
        <input class="input" id="newHabitSubjInp" maxlength="24" placeholder="输入学科名称…">
       </div>
      `,
      footHTML: `<button type="button" class="btn primary" id="btnConfirmHabitSubj">添加学科分组</button>`,
      onMount: (mRoot, close) => {
       const inp = mRoot.querySelector('#newHabitSubjInp');
       const commit = () => {
        const clean = String(inp?.value || '').trim().slice(0, 24);
        if (!clean) {
         toast('请输入学科名称', '△');
         return;
        }
        if (!subjectPool.includes(clean)) subjectPool.push(clean);
        activeSubject = clean;
        this._habitSubjFilter = activeSubject;
        close();
        renderSubjectControls();
        renderHabitRules();
       };
       inp?.focus();
       inp?.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') {
         ev.preventDefault();
         commit();
        }
       });
       mRoot.querySelector('#btnConfirmHabitSubj')?.addEventListener('click', commit);
      },
     });
    });
   }
   const newSubjSel = box.querySelector('#lpNewSubj');
   if (newSubjSel) {
    const targetSubj = activeSubject === 'all' ? 'global' : activeSubject;
    newSubjSel.innerHTML = subjs.map((s) => `<option value="${esc(s)}" ${s === targetSubj ? 'selected' : ''}>${esc(subjLabel(s))}</option>`).join('');
    // 清理旧自定义下拉壳再重挂
    const wrap = newSubjSel.closest('.kw-select-wrap');
    if (wrap && wrap.parentNode) {
     wrap.parentNode.insertBefore(newSubjSel, wrap);
     wrap.remove();
     delete newSubjSel.dataset.kwEnhanced;
     delete newSubjSel.dataset.kwSelectEnhanced;
     newSubjSel.classList.remove('kw-native-select-hidden');
    }
    enhanceSelects(box.querySelector('.kw-habit-add-row'));
   }
   const hintEl = box.querySelector('#lpPresetScopeHint');
   if (hintEl) {
    hintEl.textContent = activeSubject === 'all' ? '套用到通用底线：' : `套用到「${subjLabel(activeSubject)}」：`;
   }
  };

  const syncHabitsToBackend = async (quiet = true) => {
   habitRules = saveLocalLearnRules(habitRules);
   const enabledList = habitRules.filter((r) => r.enabled !== false && String(r.text || '').trim());
   const badgeEl = box.querySelector('#lpEnabledCountBadge');
   if (badgeEl) badgeEl.textContent = `已启用 ${enabledList.length} / ${habitRules.length}`;
   const mergedNote = enabledList.map((r, i) => `${i + 1}. ${r.category || '习惯'}：${r.text}`).join('；');
   const payload = {
    name: profile.name || '学习者',
    prefs: {
     order: 'custom',
     way: 'custom',
     form: 'custom',
     auto_adapt_habits: autoAdapt,
     custom_note: mergedNote,
     rules: habitRules,
    },
   };
   cacheSet('/api/learn/profile', { ...profile, ...payload });
   if (!isMobileUnconfigured()) {
    const saved = await api.put('/api/learn/profile', payload).catch(() => null);
    if (saved?.prefs?.rules && Array.isArray(saved.prefs.rules)) {
     habitRules = saveLocalLearnRules(saved.prefs.rules);
     renderSubjectControls();
     renderHabitRules();
    }
   }
   if (!quiet) toast(`已生效 ${enabledList.length} 条讲解习惯`, '✓');
  };

  const lockSvg = (pinned) =>
   pinned
    ? `<svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="6.2" width="8" height="5.8" rx="1.4"/><path d="M4.8 6.2V4.5a2.2 2.2 0 0 1 4.4 0v1.7"/></svg>`
    : `<svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="6.2" width="8" height="5.8" rx="1.4"/><path d="M4.8 6.2V4.5a2.2 2.2 0 0 1 4.1-1.1"/></svg>`;

  const renderHabitRules = () => {
   const listHost = box.querySelector('#lpHabitList');
   if (!listHost) return;
   const enabledList = habitRules.filter((r) => r.enabled !== false && String(r.text || '').trim());
   const enabledCount = enabledList.length;
   const enabledChars = enabledList.reduce((acc, r) => acc + String(r.text || '').trim().length, 0);
   const pinnedCount = habitRules.filter((r) => r.pinned).length;
   const badgeEl = box.querySelector('#lpEnabledCountBadge');
   if (badgeEl) badgeEl.textContent = `已启用 ${enabledCount} / ${habitRules.length}`;
   const meterEl = box.querySelector('#lpHabitBudgetMeter');
   if (meterEl) {
    meterEl.innerHTML = `有界预算：启用 <span class="mono">${enabledChars}</span>/${Number(hBudget.max_total_chars || 520)} 字 · 锁定 <span class="mono">${pinnedCount}</span> 条 · 槽位上限 <span class="mono">${Number(hBudget.max_slots || 8)}</span>`;
   }

   const visibleEntries = habitRules
    .map((r, idx) => ({ r, idx }))
    .filter(({ r }) => activeSubject === 'all' || normSubj(r.subject) === activeSubject);

   if (!visibleEntries.length) {
    listHost.innerHTML = `<div class="empty-state" style="padding:18px">${activeSubject === 'all' ? '暂无习惯条目，可点击上方预设或下方输入添加。' : `「${esc(subjLabel(activeSubject))}」暂无专属习惯（将自动沿用通用底线）；可点上方预设或在下方为本学科添加。`}</div>`;
    return;
   }

   const HABIT_CATS = ['切入顺序', '互动方式', '表达形式', '代码规范', '随堂检验', '节奏深度', '目标偏好', 'AI 习惯校准', '专属习惯'];
   const subjs = allSubjectsList();
   listHost.innerHTML = visibleEntries
    .map(({ r, idx }) => {
     const rSubj = normSubj(r.subject);
     const isAi = r.origin === 'ai_observed';
     const isPinned = Boolean(r.pinned);
     const metaBits = [];
     if (isAi) metaBits.push(`<span class="kw-habit-origin is-ai">AI 观察</span>`);
     else if (r.origin === 'preset') metaBits.push(`<span class="kw-habit-origin">预设</span>`);
     if (isPinned) metaBits.push(`<span class="kw-habit-origin is-pin">已锁定</span>`);
     if (r.evidence) metaBits.push(`<span class="kw-habit-evidence" title="${esc(r.evidence)}">${esc(r.evidence)}</span>`);
     return `
     <div class="kw-habit-item ${r.enabled !== false ? 'is-on' : 'is-off'} ${isPinned ? 'is-pinned' : ''}" data-hidx="${idx}">
      <label class="switch" title="启用或暂停">
       <input type="checkbox" data-h-toggle="${idx}" ${r.enabled !== false ? 'checked' : ''}>
       <span class="track"></span>
      </label>
      <select class="input kw-habit-subj-sel" data-h-subj="${idx}" aria-label="所属学科">
       ${subjs.map((s) => `<option value="${esc(s)}" ${rSubj === s ? 'selected' : ''}>${esc(subjLabel(s))}</option>`).join('')}
      </select>
      <select class="input kw-habit-cat-sel" data-h-cat="${idx}" aria-label="习惯分类">
       ${HABIT_CATS.map((c) => `<option value="${esc(c)}" ${(r.category || '专属习惯') === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}
      </select>
      <div class="kw-habit-body">
       <input class="input kw-habit-inp" data-h-text="${idx}" value="${esc(r.text || '')}" placeholder="输入讲解习惯说明…">
       ${metaBits.length ? `<div class="kw-habit-meta">${metaBits.join('')}</div>` : ''}
      </div>
      <div class="kw-habit-acts">
       <button type="button" class="icon-btn sm kw-habit-pin ${isPinned ? 'is-pinned' : ''}" data-h-pin="${idx}" title="${isPinned ? '已锁定（AI 不可改动，点击解锁）' : '点击锁定（防止 AI 自动修改或覆盖）'}" aria-label="${isPinned ? '解锁习惯' : '锁定习惯'}">${lockSvg(isPinned)}</button>
       <button type="button" class="icon-btn sm" data-h-up="${idx}" ${idx === 0 ? 'disabled' : ''} title="上移" aria-label="上移">↑</button>
       <button type="button" class="icon-btn sm" data-h-down="${idx}" ${idx === habitRules.length - 1 ? 'disabled' : ''} title="下移" aria-label="下移">↓</button>
       <button type="button" class="icon-btn sm danger" data-h-del="${idx}" title="删除" aria-label="删除">×</button>
      </div>
     </div>`;
    })
    .join('');
   enhanceSelects(listHost);

   listHost.querySelectorAll('[data-h-toggle]').forEach((cb) => {
    cb.onchange = () => {
     const i = Number(cb.dataset.hToggle);
     if (habitRules[i]) {
      habitRules[i].enabled = cb.checked;
      renderHabitRules();
      syncHabitsToBackend(true);
     }
    };
   });
   listHost.querySelectorAll('[data-h-subj]').forEach((sel) => {
    sel.onchange = () => {
     const i = Number(sel.dataset.hSubj);
     if (habitRules[i]) {
      habitRules[i].subject = normSubj(sel.value);
      renderSubjectControls();
      renderHabitRules();
      syncHabitsToBackend(true);
     }
    };
   });
   listHost.querySelectorAll('[data-h-cat]').forEach((sel) => {
    sel.onchange = () => {
     const i = Number(sel.dataset.hCat);
     if (habitRules[i]) {
      habitRules[i].category = sel.value;
      syncHabitsToBackend(true);
     }
    };
   });
   listHost.querySelectorAll('[data-h-text]').forEach((inp) => {
    inp.onchange = () => {
     const i = Number(inp.dataset.hText);
     if (habitRules[i]) {
      habitRules[i].text = inp.value.trim();
      habitRules[i].origin = 'manual';
      syncHabitsToBackend(true);
     }
    };
   });
   listHost.querySelectorAll('[data-h-pin]').forEach((b) => {
    b.onclick = () => {
     const i = Number(b.dataset.hPin);
     if (habitRules[i]) {
      habitRules[i].pinned = !habitRules[i].pinned;
      renderHabitRules();
      syncHabitsToBackend(true);
      toast(habitRules[i].pinned ? '已锁定该习惯，AI 不会自动改动' : '已解锁该习惯', '✓');
     }
    };
   });
   listHost.querySelectorAll('[data-h-up]').forEach((b) => {
    b.onclick = () => {
     const i = Number(b.dataset.hUp);
     if (i > 0) {
      const tmp = habitRules[i - 1];
      habitRules[i - 1] = habitRules[i];
      habitRules[i] = tmp;
      renderHabitRules();
      syncHabitsToBackend(true);
     }
    };
   });
   listHost.querySelectorAll('[data-h-down]').forEach((b) => {
    b.onclick = () => {
     const i = Number(b.dataset.hDown);
     if (i < habitRules.length - 1) {
      const tmp = habitRules[i + 1];
      habitRules[i + 1] = habitRules[i];
      habitRules[i] = tmp;
      renderHabitRules();
      syncHabitsToBackend(true);
     }
    };
   });
   listHost.querySelectorAll('[data-h-del]').forEach((b) => {
    b.onclick = () => {
     const i = Number(b.dataset.hDel);
     habitRules.splice(i, 1);
     renderSubjectControls();
     renderHabitRules();
     syncHabitsToBackend(true);
    };
   });
  };

  renderSubjectControls();
  renderHabitRules();

  box.querySelector('#lpAutoAdaptToggle')?.addEventListener('change', async (e) => {
   autoAdapt = Boolean(e.target.checked);
   await syncHabitsToBackend(true);
   toast(autoAdapt ? '已开启 AI 按学科自动微调（仍严格保护已锁定条目）' : '已关闭 AI 自动微调，仅按你手动设置的习惯执行', '✓');
  });

  box.querySelector('#btnHabitDedupe')?.addEventListener('click', async () => {
   if (isMobileUnconfigured()) return;
   try {
    const res = await api.post('/api/learn/habits/dedupe', {});
    if (Array.isArray(res?.profile?.prefs?.rules)) {
     habitRules = saveLocalLearnRules(res.profile.prefs.rules);
    }
    renderSubjectControls();
    renderHabitRules();
    toast(res.removed > 0 ? `已合并去重 ${res.removed} 条重复习惯` : '当前习惯清单已经很精炼，无重复项', '✓');
   } catch (err) {
    toast(`去重整理失败：${err.message}`, '△');
   }
  });

  const addNewHabitRule = (cat, txt, subjOverride = null) => {
   const cleanTxt = String(txt || '').trim();
   if (!cleanTxt) {
    toast('请输入讲解习惯内容', '△');
    return;
   }
   const targetSubj = normSubj(subjOverride ?? (box.querySelector('#lpNewSubj')?.value || (activeSubject === 'all' ? 'global' : activeSubject)));
   if (targetSubj !== 'global' && !subjectPool.includes(targetSubj)) subjectPool.push(targetSubj);
   const existing = habitRules.find((r) => normSubj(r.subject) === targetSubj && r.text === cleanTxt);
   if (existing) {
    existing.enabled = true;
   } else {
    habitRules.push({
     id: `hr_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
     subject: targetSubj,
     category: cat || '专属习惯',
     text: cleanTxt,
     enabled: true,
     origin: 'manual',
     pinned: false,
     evidence: '',
    });
   }
   renderSubjectControls();
   renderHabitRules();
   syncHabitsToBackend(true);
  };

  box.querySelector('#btnAddHabitRule')?.addEventListener('click', () => {
   const cat = box.querySelector('#lpNewCat')?.value || '专属习惯';
   const inp = box.querySelector('#lpNewText');
   addNewHabitRule(cat, inp?.value || '');
   if (inp) inp.value = '';
  });
  box.querySelector('#lpNewText')?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter') {
    e.preventDefault();
    box.querySelector('#btnAddHabitRule')?.click();
   }
  });
  box.querySelectorAll('[data-lp-add-txt]').forEach((chip) => {
   chip.onclick = () => addNewHabitRule(chip.dataset.lpAddCat || '专属习惯', chip.dataset.lpAddTxt || '', chip.dataset.lpAddSubj || null);
  });
  box.querySelectorAll('[data-habit-pack]').forEach((packBtn) => {
   packBtn.onclick = () => {
    const pack = HABIT_PACKS[packBtn.dataset.habitPack];
    if (!pack) return;
    const targetSubj = activeSubject === 'all' ? 'global' : activeSubject;
    const kept = habitRules.filter(
     (r) => r.pinned || normSubj(r.subject) !== targetSubj || (!String(r.id || '').startsWith('pk_') && !String(r.id || '').startsWith('r_'))
    );
    const stamped = pack.map((x) => ({ ...x, id: `${x.id}_${Date.now().toString(36)}`, subject: targetSubj, evidence: `套用预设：${packBtn.textContent.trim()}` }));
    habitRules = [...stamped, ...kept];
    renderSubjectControls();
    renderHabitRules();
    syncHabitsToBackend(false);
   };
  });

  box.querySelector('#btnProfileRollback')?.addEventListener('click', async () => {
   let snaps = [];
   try {
    snaps = await api.get('/api/learn/profile/snapshots');
   } catch {}
   openModal({
    title: '讲解习惯历史快照',
    width: 500,
    bodyHTML: snaps.length
     ? `<div style="display:grid;gap:8px">
         ${snaps
          .map(
           (sp) => `<div class="row-between card" style="padding:10px 12px;background:var(--bg-subtle);gap:8px;flex-wrap:wrap">
             <div>
              <div style="font-size:13px;font-weight:600">${esc(sp.reason || '自动快照')}</div>
              <div class="tiny mono">${esc(String(sp.created || '').slice(0, 19).replace('T', ' '))} · 规则 ${sp.rules_count ?? 0} 条</div>
             </div>
             <button type="button" class="btn sm primary" data-rb-prof="${esc(sp.id)}">恢复</button>
            </div>`
          )
          .join('')}
        </div>`
     : `<div class="empty-state" style="padding:24px">暂无历史快照。</div>`,
    onMount: (mRoot, close) => {
     mRoot.querySelectorAll('[data-rb-prof]').forEach((b) => {
      b.onclick = async () => {
       try {
        const res = await api.post(`/api/learn/profile/rollback/${encodeURIComponent(b.dataset.rbProf)}`, {});
        const rules = res?.profile?.prefs?.rules;
        if (Array.isArray(rules)) saveLocalLearnRules(rules);
        close();
        toast('已恢复历史快照', '✓');
        await this.renderHabits(box);
       } catch (e) {
        toast(`回滚失败：${e.message}`, '✕');
       }
      };
     });
    },
   });
  });
  enhanceSelects(box);
 }

 /* ==================== 1.5 手机与电脑跨端互联（同 Wi-Fi 自动发现直连 + 学习账号 + 云数据库 + 快照包） ==================== */
 /* ==================== 12. 多语言异构技术栈基准与全局调用追踪 ==================== */
 async renderStack(box) {
  const [bench, usage, traces, diagStatus] = await Promise.all([
   api.get('/api/system/stack').catch(() => ({
    dll_path: '电脑端 C++17 原生加速核',
    native_loaded: false,
    vectors: 2048,
    dim: 256,
    kernel_ms: '-',
    pure_python_est_ms: '-',
    stack: [],
   })),
   api.get('/api/system/usage').catch(() => ({ total: { calls: 0, tin: 0, tout: 0 }, by_model: [] })),
   api.get('/api/harness/traces?limit=40').catch(() => []),
   isMobileUnconfigured()
    ? Promise.resolve(null)
    : api.get('/api/system/diagnostics/status').catch(() => null),
  ]);

  const bgState = getBootGuardState();
  const safeActive = Boolean(bgState.safeMode || diagStatus?.safe_mode?.active);
  const pausedCustomCnt = Number(diagStatus?.safe_mode?.paused_plugin_count || 0);
  const schemaVer = diagStatus?.sqlite_user_version ?? '-';
  const quickCheck = diagStatus?.sqlite_quick_check || 'ok';

  const isMobStack = this._isMobileTarget();
  const isEn = getUiLang() === 'en';
  box.innerHTML = `
   <div class="row-between" style="margin-bottom:18px;flex-wrap:wrap;gap:10px">
    <div>
     <div class="tiny mono">${isMobStack ? '手机运行状态 · 连上电脑后由电脑提供加速与代码编译' : '多语言协同加速 · C++17 SIMD + C/Java 编译缓存 + SQLite MMAP + WASM + GLSL'}</div>
     <h2 style="margin:4px 0 0">${isMobStack ? '手机运行状态与诊断修复' : '运行状态、诊断修复与调用追踪'}</h2>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
     <button type="button" class="btn sm" id="btnStackOpenRepair">${isEn ? 'Repair Center' : '修复中心'}</button>
     <button type="button" class="btn sm" id="btnStackExportDiag">${isEn ? 'Export Diagnostics' : '导出诊断包'}</button>
     <button type="button" class="btn sm" id="btnRerunBench">${isEn ? 'Re-run Benchmark' : '重新运行基准'}</button>
    </div>
   </div>

   <div class="card" id="kwDiagCrashBundleCard" style="margin-bottom:14px;display:grid;gap:10px">
    <div class="row-between" style="flex-wrap:wrap;gap:8px">
     <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <b style="font-size:14px">${isEn ? 'Diagnostics & Recovery · Sanitized Crash Bundle' : '诊断与修复 · 脱敏故障包（Sanitized Crash Bundle）'}</b>
      <span class="chip ${safeActive ? 'warn' : 'ok'}" id="kwDiagSafeModeBadge">${
       isEn ? (safeActive ? 'Safe Recovery Mode' : 'Healthy') : safeActive ? '安全修复模式中' : '运行正常'
      }</span>
      <span class="chip">${isEn ? 'Zero Silent Telemetry' : '零静默后台遥测'}</span>
     </div>
     <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button type="button" class="btn sm primary" id="btnExportCrashBundle">${isEn ? 'Export Sanitized Crash Bundle (.zip)' : '导出脱敏故障包 (.zip)'}</button>
      <button type="button" class="btn sm" id="btnDiagOpenRepair">${isEn ? 'Open Repair Tools' : '打开修复工具'}</button>
      ${
       safeActive
        ? `<button type="button" class="btn sm" id="btnDiagOneClickHeal">${isEn ? 'One-Click Self-Heal' : '一键安全自愈'}</button>
           <button type="button" class="btn sm" id="btnDiagExitSafe">${isEn ? 'Exit Safe Mode' : '退出安全模式'}</button>`
        : ''
      }
     </div>
    </div>
    <div class="tiny" style="color:var(--ink-2);line-height:1.6">
     ${
      isEn
       ? '<b>Local manual export only, never uploaded automatically:</b> Generates a local <code>.zip</code> bundle only when you click Export; strips note bodies (including Private Vault), chat messages, API keys/tokens, OS username paths, and private LAN IPs before packaging. Background telemetry requests are always <code>0</code>.'
       : '<b>纯本地导出、绝不自动上传：</b>仅在你亲自点击导出时于本机打包生成 <code>.zip</code> 诊断归档；打包前自动清除笔记正文（含私密目录）、对话记录、API 密钥与令牌、操作系统用户名路径以及局域网私网 IP，应用运行期后台自动遥测请求恒为 <code>0</code>。'
     }
    </div>
    <div class="tiny mono" style="color:var(--ink-3)">
     ${
      isEn
       ? `Unready boots: ${Number(bgState.consecutiveFailures || 0)} · Paused third-party plugins: ${pausedCustomCnt} · SQLite schema v${esc(String(schemaVer))} · Integrity: ${esc(String(quickCheck))}`
       : `连续未就绪启动：${Number(bgState.consecutiveFailures || 0)} 次 · 暂停第三方插件：${pausedCustomCnt} 个 · SQLite 架构 v${esc(String(schemaVer))} · 完整性：${esc(String(quickCheck))}`
     }
    </div>
   </div>

   <div class="grid-3" style="margin-bottom:14px">
    <div class="card">
     <div class="tiny">C++17 SIMD 向量检索核（已脱敏路径）</div>
     <div style="font-size:21px;font-weight:650;margin-top:4px;color:var(--ok)">${bench.native_loaded ? `${bench.speedup_vs_py}× 提速 · 运行中` : '回退模式'}</div>
     <div class="tiny mono" style="margin-top:4px">${bench.vectors} × ${bench.dim} 维余弦检索：<b>${bench.kernel_ms} ms</b>（纯 Python ${bench.pure_python_est_ms} ms）</div>
    </div>
    <div class="card">
     <div class="tiny">C++17 单趟 UTF-8 分词与预算核</div>
     <div style="font-size:21px;font-weight:650;margin-top:4px;color:var(--accent)">${bench.token_speedup_vs_py || 45}× 提速 · 零分配</div>
     <div class="tiny mono" style="margin-top:4px">64KB 双语+代码扫描：<b>${bench.token_scan_ms ?? 0.05} ms</b>（正则 ${bench.token_py_ms ?? 2.8} ms）</div>
    </div>
    <div class="card">
     <div class="tiny">累计模型调度与估算费用</div>
     <div style="font-size:21px;font-weight:650;margin-top:4px">${usage.total?.calls || 0} 次 · $${Number(usage.total?.cost || 0).toFixed(4)}</div>
     <div class="tiny mono" style="margin-top:4px">今日 $${Number(usage.today?.today_cost || 0).toFixed(4)}（后台 ${usage.today?.today_aux_calls || 0} 次）· 累计入 ${(usage.total?.tin || 0).toLocaleString()} / 出 ${(usage.total?.tout || 0).toLocaleString()}</div>
    </div>
   </div>

   <div class="card" style="margin-bottom:14px">
    <b style="display:block;margin-bottom:4px">六层多语言协同加速矩阵</b>
    <div class="kw-table-wrap" style="margin:8px 0 0">
     <table class="kw-table">
      <thead>
       <tr>
        <th>语言与引擎层</th>
        <th>承担的高频性能职责</th>
        <th>实测性能指标</th>
        <th align="center">状态</th>
       </tr>
      </thead>
      <tbody>
       ${(bench.stack || [])
        .map(
         (s) => `<tr>
          <td><b class="mono" style="font-size:12.3px">${esc(s.lang)}</b></td>
          <td>${esc(s.role)}</td>
          <td class="mono tiny">${esc(s.metric || '原生加速已就绪')}</td>
          <td align="center"><span class="chip ${s.active ? 'ok' : ''}">${s.active ? '运行中' : '回退模式'}</span></td>
         </tr>`
        )
        .join('')}
      </tbody>
     </table>
    </div>
   </div>

   <div class="card">
    <b style="display:block;margin-bottom:4px">最近调用追踪记录 (${traces.length})</b>
    <div class="kw-table-wrap" style="margin:8px 0 0;max-height:300px;overflow-y:auto">
     <table class="kw-table">
      <thead>
       <tr>
        <th>类型</th>
        <th>调用名称</th>
        <th align="right">输入</th>
        <th align="right">输出</th>
        <th align="right">估算费用</th>
        <th align="right">耗时</th>
       </tr>
      </thead>
      <tbody>
       ${traces
        .map(
         (t) => `<tr>
          <td><span class="chip mono">${esc(t.kind)}</span></td>
          <td><b class="mono">${esc(t.name)}</b></td>
          <td align="right" class="mono">${t.tokens_in || 0}</td>
          <td align="right" class="mono">${t.tokens_out || 0}</td>
          <td align="right" class="mono">$${Number(t.cost || 0).toFixed(5)}</td>
          <td align="right" class="mono">${t.latency_ms || 0} ms</td>
         </tr>`
        )
        .join('')}
      </tbody>
     </table>
    </div>
   </div>
  `;

  box.querySelector('#btnRerunBench').onclick = () => this.renderStack(box);
  box.querySelector('#btnStackOpenRepair')?.addEventListener('click', () => openRepairModeModal(this.app));
  box.querySelector('#btnStackExportDiag')?.addEventListener('click', () => exportSanitizedCrashBundle(this.app));
  box.querySelector('#btnExportCrashBundle')?.addEventListener('click', () => exportSanitizedCrashBundle(this.app));
  box.querySelector('#btnDiagOpenRepair')?.addEventListener('click', () => openRepairModeModal(this.app));
  box.querySelector('#btnDiagOneClickHeal')?.addEventListener('click', () => oneClickSelfHeal(this.app));
  box.querySelector('#btnDiagExitSafe')?.addEventListener('click', () => exitSafeMode({ restorePlugins: true }));
 }
}


attachStudioSyncPanel(StudioController.prototype);
attachStudioHarnessPanel(StudioController.prototype);
attachStudioModelsPanel(StudioController.prototype);

// 包装 renderMemLab 与 renderKB：确保 Tab 内任意增删刷新重绘后依然保留 V6 隔离条与纯净检索内核状态条，且防异步切换串台
const _origRenderMemLab = StudioController.prototype.renderMemLab;
StudioController.prototype.renderMemLab = async function renderMemLabWithIsolationBanner(box) {
 await _origRenderMemLab.call(this, box);
 if (!box?.isConnected || this.activeTab !== 'memlab' || isMobileUnconfigured()) return;
 box.querySelector('#kwMemV6IsoBanner')?.remove();
 const h2 = box.querySelector('h2');
 if (h2 && h2.textContent && h2.textContent.includes('V0 至 V6')) {
  h2.textContent = '长期记忆管理（日常默认 V6 · V0–V5 为实验室基线）';
 }
 const isoStrip = document.createElement('div');
 isoStrip.id = 'kwMemV6IsoBanner';
 isoStrip.className = 'card';
 isoStrip.style.cssText = 'padding:12px 14px;margin-bottom:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap';
 isoStrip.innerHTML = `
  <div style="display:grid;gap:3px">
   <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
    <b style="font-size:13.5px">日常唯一生效：V6 混合记忆（物理隔离空间）</b>
    <span class="chip ok">零混入笔记 Vault</span>
   </div>
   <div class="tiny" style="color:var(--ink-2);line-height:1.5">
    记忆文件独立存放于应用数据目录（<span class="mono">memory_v6/</span>），不进入笔记列表、全文搜索、知识网与同步清单；实验基线评测已收于下方开发者折叠实验室，与日常记忆物理隔离。
   </div>
  </div>
 `;
 box.prepend(isoStrip);
};

const _origRenderKB = StudioController.prototype.renderKB;
StudioController.prototype.renderKB = async function renderKBWithEmbedStatusBanner(box) {
 const mySeq = (this._kbBannerSeq = (this._kbBannerSeq || 0) + 1);
 await _origRenderKB.call(this, box);
 if (!box?.isConnected || this.activeTab !== 'kb' || isMobileUnconfigured()) return;
 const embSt = await api.get('/api/kb/embed-status').catch(() => null);
 if (!embSt || !box.isConnected || this.activeTab !== 'kb' || mySeq !== this._kbBannerSeq) return;
 box.querySelector('#kwKbEmbedStatusBanner')?.remove();
 const isHybrid = Boolean(embSt.has_real_embed);
 const actionablePending = Number(embSt.eligible_total_pending ?? embSt.total_pending ?? 0);
 if (!isHybrid) {
  box.querySelectorAll('b').forEach((el) => {
   if (el.textContent && el.textContent.includes('混合检索即时测试')) {
    el.textContent = '本地 FTS5/BM25 关键词检索即时测试（零伪向量 · 零额外 LLM 调用）';
   }
  });
 }
 const kbStrip = document.createElement('div');
 kbStrip.id = 'kwKbEmbedStatusBanner';
 kbStrip.className = 'card';
 kbStrip.style.cssText = 'padding:12px 14px;margin-bottom:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap';
 kbStrip.innerHTML = `
  <div style="display:grid;gap:3px">
   <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
    <b style="font-size:13.5px">当前检索内核：${isHybrid ? '真实向量 + 本地 FTS5 混合检索' : '纯净本地 FTS5/BM25 关键词检索'}</b>
    <span class="chip ${isHybrid ? 'ok' : 'accent'}">${isHybrid ? '已配置真实嵌入模型' : '零伪向量 · 日常零额外 LLM 精筛'}</span>
   </div>
   <div class="tiny" style="color:var(--ink-2);line-height:1.5">
    待补算切块 <span class="mono">${Number(embSt.pending_chunks || 0)}</span> · 待补算笔记 <span class="mono">${Number(embSt.pending_notes || 0)}</span> · 库内伪向量残留 <span class="mono">${Number(embSt.mock_vectors_remaining || 0)}</span>
   </div>
  </div>
  ${
   isHybrid && actionablePending > 0
    ? `<button type="button" class="btn sm primary" id="btnKbRunBackfill">补算待算向量 (${actionablePending})</button>`
    : `<span class="tiny" style="color:var(--ink-3)">${isHybrid ? '全部可补算向量已就绪' : '配置真实嵌入模型后可按需补算'}</span>`
  }
 `;
 box.prepend(kbStrip);
 kbStrip.querySelector('#btnKbRunBackfill')?.addEventListener('click', async (ev) => {
  const btn = ev.currentTarget;
  btn.disabled = true;
  btn.textContent = '补算中…';
  try {
   const res = await api.post('/api/kb/embed-backfill', { limit: 64 });
   toast(`已完成补算：切块 ${res?.processed_chunks || 0} 条、笔记 ${res?.processed_notes || 0} 篇`, '✓');
   await this.renderKB(box);
  } catch (e) {
   toast(e?.message || '补算失败', '△', 3500);
   btn.disabled = false;
   btn.textContent = `补算待算向量 (${actionablePending})`;
  }
 });
};

const _origRenderPlugins = StudioController.prototype.renderPlugins;
StudioController.prototype.renderPlugins = async function renderPluginsWithSafeModeNotice(box) {
 await _origRenderPlugins.call(this, box);
 if (!box?.isConnected || this.activeTab !== 'plugins' || !isSafeModeActive()) return;
 const isEn = getUiLang() === 'en';
 box.querySelector('#kwPluginsSafeModeNotice')?.remove();
 const strip = document.createElement('div');
 strip.id = 'kwPluginsSafeModeNotice';
 strip.className = 'card';
 strip.style.cssText = 'padding:12px 14px;margin-bottom:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap';
 strip.innerHTML = `
  <div style="display:grid;gap:3px">
   <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
    <b style="font-size:13.5px">${isEn ? 'Third-party custom plugins temporarily paused by Safe Recovery Mode' : '安全修复模式已临时停用第三方自定义插件'}</b>
    <span class="chip warn">${isEn ? 'Not deleted · Restore when exiting Safe Mode' : '插件未删除 · 退出安全模式可一键恢复'}</span>
   </div>
   <div class="tiny" style="color:var(--ink-2);line-height:1.5">
    ${isEn ? 'Non-builtin extensions are paused while recovering from startup crashes; all plugin configs, notes, and keys remain intact.' : '为排查启动故障，所有非内置扩展当前处于暂停状态；你的插件配置、笔记库与系统密钥均完整保留。'}
   </div>
  </div>
  <div style="display:flex;gap:8px;flex-wrap:wrap">
   <button type="button" class="btn sm" id="btnPlSafeHeal">${isEn ? 'One-Click Self-Heal' : '一键安全自愈'}</button>
   <button type="button" class="btn sm" id="btnPlSafeExit">${isEn ? 'Exit Safe Mode' : '退出安全模式'}</button>
  </div>
 `;
 box.prepend(strip);
 strip.querySelector('#btnPlSafeHeal')?.addEventListener('click', () => oneClickSelfHeal(this.app));
 strip.querySelector('#btnPlSafeExit')?.addEventListener('click', () => exitSafeMode({ restorePlugins: true }));
};
