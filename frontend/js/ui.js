/* 极简几何 UI 组件库：高清统一矢量图标字典、视口自适应浮动菜单 Popover、模态框、傅里叶加载器、服务端连接配置 */
import { getApiBase, setApiBase, testBackendHealth, isNativeMobileShell, discoverLanBackend } from './api.js?v=84';
import { getUiLang, translateUiString } from './i18n.js?v=84';
import { ICONS } from './icons.js?v=84';
import { computePopoverOrigin, isReducedMotion, overlayExitMs, scaledMs } from './motion.js?v=84';

export const UI_SKINS = [
 {
  id: 'atelier',
  icon: ICONS.skinAtelier,
  label: '书卷',
  badge: '默认 · 暖纸',
  short: '书卷',
  colors: ['#F5F0E6', '#E1D9C8', '#201B15'],
  sub: '暖棉纸底色、出版级双细线与温润阅读纸感',
 },
 {
  id: 'classic',
  icon: ICONS.skinClassic,
  label: '纸墨',
  badge: '浅纸细线',
  short: '纸墨',
  colors: ['#F6F6F1', '#E4E4DC', '#15161A'],
  sub: '浅纸深墨与 1px 尺规细线，明暗两档自然反演',
 },
 {
  id: 'pure',
  icon: ICONS.skinPure,
  label: '素白',
  badge: '中性冷白',
  short: '素白',
  colors: ['#F7F8FA', '#E2E8F0', '#0F172A'],
  sub: '中性冷白无染底色、无多余装饰、次级控件无框幽灵态',
 },
];

export const ACCENT_PALETTES = [
 { id: 'amber', label: '琥珀', label_en: 'Amber', label_ja: '琥珀', light: '#9A521E', dark: '#DFA05B' },
 { id: 'indigo', label: '黛青', label_en: 'Indigo', label_ja: '黛青', light: '#3B52A4', dark: '#8BA1F2' },
 { id: 'emerald', label: '松绿', label_en: 'Pine', label_ja: '松緑', light: '#1F6E54', dark: '#58BF97' },
 { id: 'cyan', label: '青瓷', label_en: 'Celadon', label_ja: '青磁', light: '#186980', dark: '#60B8CE' },
 { id: 'violet', label: '紫檀', label_en: 'Plum', label_ja: '紫檀', light: '#6B469B', dark: '#B79CE3' },
 { id: 'rose', label: '朱砂', label_en: 'Cinnabar', label_ja: '朱砂', light: '#A83E4B', dark: '#E48590' },
 { id: 'graphite', label: '徽墨', label_en: 'Graphite', label_ja: '徽墨', light: '#33302C', dark: '#D2CEC6' },
];

export const COLOR_MOOD_PRESETS = [
 {
  id: 'atelier_amber_light',
  theme: 'light',
  skin: 'atelier',
  palette: 'amber',
  label: '书卷暖棕',
  label_en: 'Warm Atelier',
  label_ja: '暖紙・琥珀',
  sub: '暖纸 · 默认',
  sub_en: 'Warm paper · Default',
  sub_ja: '暖紙・標準',
  swatches: ['#F5F0E6', '#ECE5D7', '#9A521E'],
 },
 {
  id: 'classic_indigo_light',
  theme: 'light',
  skin: 'classic',
  palette: 'indigo',
  label: '纸墨黛青',
  label_en: 'Archival Indigo',
  label_ja: '紙墨・黛青',
  sub: '浅纸 · 清朗',
  sub_en: 'Ivory · Crisp',
  sub_ja: '薄紙・清澄',
  swatches: ['#F6F6F1', '#EFEFE8', '#3B52A4'],
 },
 {
  id: 'pure_emerald_light',
  theme: 'light',
  skin: 'pure',
  palette: 'emerald',
  label: '素白松绿',
  label_en: 'Pure Pine',
  label_ja: '素白・松緑',
  sub: '冷白 · 宁静',
  sub_en: 'Clean · Calm',
  sub_ja: '素白・静謐',
  swatches: ['#F7F8FA', '#F0F2F6', '#1F6E54'],
 },
 {
  id: 'atelier_amber_dark',
  theme: 'dark',
  skin: 'atelier',
  palette: 'amber',
  label: '暖夜烛金',
  label_en: 'Warm Dusk',
  label_ja: '暖夜・燭金',
  sub: '暖夜 · 护眼',
  sub_en: 'Warm dark',
  sub_ja: '暖暗・快適',
  swatches: ['#15120F', '#29231D', '#DFA05B'],
 },
 {
  id: 'classic_indigo_dark',
  theme: 'dark',
  skin: 'classic',
  palette: 'indigo',
  label: '深墨雾蓝',
  label_en: 'Midnight Slate',
  label_ja: '深墨・霧藍',
  sub: '深墨 · 专注',
  sub_en: 'Cool dark',
  sub_ja: '深暗・集中',
  swatches: ['#12151C', '#232937', '#8BA1F2'],
 },
 {
  id: 'pure_emerald_dark',
  theme: 'dark',
  skin: 'pure',
  palette: 'emerald',
  label: '玄夜松烟',
  label_en: 'Obsidian Pine',
  label_ja: '玄夜・松緑',
  sub: '深黑 · 沉静',
  sub_en: 'Pure dark',
  sub_ja: '漆黒・静謐',
  swatches: ['#0B0C0F', '#1B1E26', '#58BF97'],
 },
];

export const GEOMETRIC_EMBLEMS = [
 {
  id: '◇',
  label: '星璇花轮',
  svg: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round"><g transform="translate(12 12)"><ellipse rx="8.6" ry="3.3"/><ellipse rx="8.6" ry="3.3" transform="rotate(60)"/><ellipse rx="8.6" ry="3.3" transform="rotate(120)"/><circle r="1.6" fill="currentColor" stroke="none"/></g></svg>`,
 },
 {
  id: '∮',
  label: '黄金螺线',
  svg: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M12 12c0-1.6 1.3-2.8 2.8-2.8 2.2 0 3.9 1.8 3.9 4 0 3.2-2.6 5.8-5.9 5.8-4.4 0-7.9-3.6-7.9-8 0-4.9 4-8.8 8.9-8.8"/></svg>`,
 },
 {
  id: '◎',
  label: '声波脉冲',
  svg: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="3,13 7,13 9.5,6.5 13.5,17.5 16.5,11 21,11"/></svg>`,
 },
 {
  id: '∇',
  label: '晶格棱镜',
  svg: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"><polygon points="12,3 21,12 12,21 3,12"/><polygon points="12,7 17,12 12,17 7,12" fill="currentColor" fill-opacity="0.16"/></svg>`,
 },
 {
  id: '∞',
  label: '谐振双环',
  svg: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round"><path d="M12 12c-2.1-2.7-4.1-4-5.9-4a3.9 3.9 0 1 0 0 7.8c1.8 0 3.8-1.3 5.9-3.8Zm0 0c2.1 2.5 4.1 3.8 5.9 3.8a3.9 3.9 0 1 0 0-7.8c-1.8 0-3.8 1.3-5.9 4Z"/></svg>`,
 },
 {
  id: '⊢',
  label: '坐标矩尺',
  svg: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19V5M5 19h14"/><path d="M9 15l4-5 3 3 4-6" stroke-opacity="0.82"/></svg>`,
 },
];

export function renderAvatarEmblemHTML(symbol = '◇', avatarImage = '') {
 const img = String(avatarImage || '').trim();
 if (img.startsWith('data:image/')) {
  return `<img src="${esc(img)}" alt="用户头像">`;
 }
 const hit = GEOMETRIC_EMBLEMS.find((e) => e.id === symbol) || GEOMETRIC_EMBLEMS[0];
 return hit.svg;
}

export const MATH_META = {
 modes: [
  { value: 'chat', sym: '○', icon: ICONS.modeChat, label: '自由问答', sub: '日常提问、解题或跨学科探讨，自动结合你的学习记录' },
  { value: 'tutor', sym: '◎', icon: ICONS.modeTutor, label: '分步辅导', sub: '从已懂的基础循序渐进讲清，配互动图解与小测' },
  { value: 'feynman', sym: '⇄', icon: ICONS.modeFeynman, label: '我讲你问（自测）', sub: '由你用自己的话讲一遍，AI 帮你找出遗漏和漏洞' },
  { value: 'quiz', sym: '◇', icon: ICONS.modeQuiz, label: '专项刷题', sub: '围绕目标知识点连续出题练习，答完立即看解析' },
  { value: 'reading', sym: '□', icon: ICONS.modeReading, label: '资料伴读', sub: '对照你上传的讲义或教材逐段拆解并标明出处' },
 ],
 strictness: [
  { value: 'strict', sym: '⊢', icon: ICONS.strict, label: '只看所选资料', sub: '仅依据已挂载的资料回答，资料没写的不自由发挥' },
  { value: 'balanced', sym: '≈', icon: ICONS.strict, label: '资料优先并适当补充', sub: '优先引用你的资料，补充通用背景知识时会注明' },
  { value: 'free', sym: '∞', icon: ICONS.model, label: '自由拓展讲解', sub: '结合通用知识与跨学科视角充分展开，命中资料时附出处' },
 ],
 visual: [
  { value: 0, sym: '—', icon: ICONS.navNotes, label: '纯文字说明', sub: '不自动插入函数图像或结构图' },
  { value: 1, sym: '○', icon: ICONS.visChart, label: '按需配图', sub: '遇到抽象概念时自动配可拖动的函数曲线或流程图' },
  { value: 2, sym: '◎', icon: ICONS.visChart, label: '重点必配图', sub: '每个核心概念都配上直观图形辅助理解' },
  { value: 3, sym: '◈', icon: ICONS.navGraph, label: '先看图再讲公式', sub: '先用图形建立直观印象，再一步步推导公式' },
 ],
};

export const esc = (s) =>
 String(s ?? '')
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  .replace(/'/g, '&#39;');

export function safeHttpUrl(raw) {
 const s = String(raw ?? '').trim();
 if (!s) return '';
 try {
  const u = new URL(s);
  if (u.protocol === 'http:' || u.protocol === 'https:') return u.href;
  return '';
 } catch {
  return '';
 }
}

export function qsAttr(root, attr, val) {
 if (!root || !attr) return [];
 const safeAttr = String(attr).replace(/[^A-Za-z0-9_-]/g, '');
 if (!safeAttr) return [];
 const strVal = String(val ?? '');
 const escaped =
  typeof CSS !== 'undefined' && typeof CSS.escape === 'function'
   ? CSS.escape(strVal)
   : strVal.replace(/["\\]/g, '\\$&');
 return Array.from(root.querySelectorAll(`[${safeAttr}="${escaped}"]`));
}

export function stripThinkingText(raw) {
 let s = String(raw ?? '');
 if (!s) return '';
 s = s.replace(/<think(?:ing)?>[\s\S]*?(?:<\/think(?:ing)?>|$)/gi, '');
 const closeIdx = s.toLowerCase().lastIndexOf('</think>');
 if (closeIdx >= 0) s = s.slice(closeIdx + 8);
 return s.trim();
}

export function renderMobTopbarHTML({
 title = '',
 subText = '',
 titleId = '',
 titleAttr = '',
 rightHTML = '',
 backAction = '',
 backAriaLabel = '返回',
 extraClass = '',
} = {}) {
 const leftBtn = backAction
  ? `<button type="button" class="icon-btn kw-mob-circle-btn kw-mob-back-btn" data-mob-back="${esc(backAction)}" aria-label="${esc(translateUiString(backAriaLabel))}" title="${esc(translateUiString(backAriaLabel))}">${ICONS.arrowLeft}</button>`
  : `<button type="button" class="icon-btn kw-mob-circle-btn kw-mob-menu-btn" data-open-mob-nav="1" aria-label="${esc(translateUiString('打开导航菜单'))}" title="${esc(translateUiString('打开导航菜单'))}">${ICONS.menu}</button>`;
 const safeTitle = esc(translateUiString(title));
 const safeSub = subText ? `<span class="kw-mob-topbar-sub">${esc(translateUiString(subText))}</span>` : '';
 return `<header class="kw-mob-topbar ${extraClass}">
  <div class="kw-mob-topbar-left">${leftBtn}</div>
  <div class="kw-mob-topbar-mid">
   <span class="kw-mob-topbar-title"${titleId ? ` id="${esc(titleId)}"` : ''}${titleAttr ? ` ${titleAttr}` : ''}>${safeTitle}</span>
   ${safeSub}
  </div>
  <div class="kw-mob-topbar-right">${rightHTML || '<span class="kw-mob-topbar-spacer" aria-hidden="true"></span>'}</div>
 </header>`;
}

export function symToIconHTML(sym) {
 const raw = String(sym ?? '').trim();
 if (!raw) return '';
 if (raw.startsWith('<svg')) return raw;
 const map = {
  '✓': '<span class="kw-inline-dot is-ok" aria-hidden="true"></span>',
  '✕': ICONS.close,
  '×': ICONS.close,
  '△': ICONS.navLearn,
  '!': ICONS.alert,
  '⚠': ICONS.alert,
  '⑂': ICONS.branch,
  '□': ICONS.navNotes,
  '○': ICONS.navGraph,
  '◌': ICONS.loading,
  '◎': ICONS.modeTutor,
  '◈': ICONS.navHome,
  '◇': ICONS.modeChat,
  '✦': ICONS.sparkles,
  '◐': ICONS.themeInvert,
  '☀': ICONS.sun,
  '☾': ICONS.moon,
  '⇄': ICONS.modeFeynman,
  '↻': ICONS.refresh,
  '∇': ICONS.tune,
  '⊕': ICONS.pluginVault,
  '∮': ICONS.skill,
  '⧖': ICONS.memory,
  '▶': ICONS.navMedia,
  '⫿': ICONS.split,
  '⊞': ICONS.pluginVault,
  '⊢': ICONS.strict,
  '+': ICONS.plus,
  '★': ICONS.pinFilled,
  '☆': ICONS.pin,
  '↑': ICONS.arrowUp,
  '↓': ICONS.down,
  '✎': ICONS.edit,
  '↳': ICONS.subSession,
  '↺': ICONS.refresh,
  '☰': ICONS.listTree,
  '≡': ICONS.listTree,
 };
 return map[raw] || ICONS.sparkles;
}

/* ==================== 轻量零依赖 Web Audio 微操作提示音（安全容错，默认关闭） ==================== */
let _soundCueCtx = null;
let _soundCueCount = 0;
let _soundCueLast = '';

export function isSoundCueEnabled() {
 if (typeof window !== 'undefined' && window.KWApp?.interactionPrefs) {
  return Boolean(window.KWApp.interactionPrefs.sound_cue);
 }
 if (typeof document !== 'undefined') {
  return document.documentElement.dataset.soundCue === '1';
 }
 return false;
}

export function getSoundCueStats() {
 return {
  enabled: isSoundCueEnabled(),
  count: _soundCueCount,
  lastKind: _soundCueLast,
  audioState: _soundCueCtx?.state || 'idle',
 };
}

export function playSoundCue(kind = 'tap') {
 if (!isSoundCueEnabled()) return false;
 const safeKind = String(kind || 'tap');
 try {
  const AudioCtor = typeof window !== 'undefined' && (window.AudioContext || window.webkitAudioContext);
  if (AudioCtor) {
   if (!_soundCueCtx || _soundCueCtx.state === 'closed') {
    _soundCueCtx = new AudioCtor();
   }
   if (_soundCueCtx.state === 'suspended' && typeof _soundCueCtx.resume === 'function') {
    _soundCueCtx.resume().catch(() => {});
   }
   const now = _soundCueCtx.currentTime || 0;
   const profiles = {
    tap: { f1: 660, f2: 780, dur: 0.055, gain: 0.032, type: 'sine' },
    toggle: { f1: 587.33, f2: 880, dur: 0.075, gain: 0.038, type: 'sine' },
    send: { f1: 523.25, f2: 659.25, dur: 0.07, gain: 0.036, type: 'sine' },
    receive: { f1: 440, f2: 659.25, dur: 0.095, gain: 0.036, type: 'triangle' },
    success: { f1: 587.33, f2: 880, dur: 0.1, gain: 0.038, type: 'sine' },
    warn: { f1: 329.63, f2: 261.63, dur: 0.09, gain: 0.032, type: 'triangle' },
   };
   const cfg = profiles[safeKind] || profiles.tap;
   const osc = _soundCueCtx.createOscillator();
   const g = _soundCueCtx.createGain();
   osc.type = cfg.type;
   osc.frequency.setValueAtTime(cfg.f1, now);
   osc.frequency.exponentialRampToValueAtTime(cfg.f2, now + cfg.dur);
   g.gain.setValueAtTime(0.0001, now);
   g.gain.linearRampToValueAtTime(cfg.gain, now + 0.012);
   g.gain.exponentialRampToValueAtTime(0.0001, now + cfg.dur);
   osc.connect(g);
   g.connect(_soundCueCtx.destination);
   osc.start(now);
   osc.stop(now + cfg.dur + 0.01);
  }
  _soundCueCount += 1;
  _soundCueLast = safeKind;
  if (typeof document !== 'undefined') {
   document.documentElement.dataset.soundCueCount = String(_soundCueCount);
   document.documentElement.dataset.soundCueLast = safeKind;
  }
  return true;
 } catch {
  return false;
 }
}

export function toast(msg, sym = 'check', durationMs = 2800, opts = {}) {
 const root = document.getElementById('toastRoot');
 if (!root) return;
 if (isSoundCueEnabled()) {
  const cueKind = sym === '✕' || sym === '!' || sym === '△' ? 'warn' : sym === 'check' || sym === '✓' ? 'success' : 'tap';
  playSoundCue(cueKind);
 }
 // 桌面端单槽克制 Toast：新通知平滑替换旧通知，避免堆叠遮挡工作区
 if ((window.innerWidth || 1280) > 860) {
  root.querySelectorAll('.toast-item:not(.is-leaving)').forEach((prev) => {
   prev.remove();
  });
 }
 const rawSym = String(sym ?? 'check').trim();
 const isErrToast = rawSym === '✕' || rawSym === '×' || rawSym === 'err';
 const isWarnToast = rawSym === '△' || rawSym === '!' || rawSym === '⚠' || rawSym === 'warn';
 const icoColor = isErrToast ? 'var(--err)' : isWarnToast ? 'var(--warn)' : 'var(--ok)';
 const icoHTML =
  rawSym === 'check' || rawSym === '✓' || rawSym === 'ok'
   ? '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4l3.1 3.1 6.5-6.8"/></svg>'
   : isErrToast
     ? '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M5.8 5.8l4.4 4.4M10.2 5.8l-4.4 4.4"/></svg>'
     : isWarnToast
       ? '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M8 5.2v3.4"/><circle cx="8" cy="11.1" r="0.6" fill="currentColor" stroke="none"/></svg>'
       : symToIconHTML(rawSym) || '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M8 7.2v3.6"/><circle cx="8" cy="4.9" r="0.6" fill="currentColor" stroke="none"/></svg>';
 const act = opts && opts.action && opts.action.label && typeof opts.action.onClick === 'function' ? opts.action : null;
 const el = document.createElement('div');
 el.className = 'toast-item';
 el.dataset.toastKind = isErrToast ? 'error' : 'info';
 el.setAttribute('role', 'status');
 el.innerHTML = `<span class="toast-ico" style="display:inline-grid;place-items:center;color:${icoColor};flex:none">${icoHTML}</span><span class="toast-msg">${esc(translateUiString(msg))}</span>${act ? `<button type="button" class="toast-action-btn">${esc(translateUiString(act.label))}</button>` : ''}`;
 root.appendChild(el);

 // 提示浮在内容上方，不挤开布局；悬停暂停倒计时但设最大寿命上限，防止永久挂死；横滑或上滑超过 40px 即关闭
 let remaining = Math.max(1500, durationMs);
 const maxLifetime = Math.max(remaining + 4000, 7000);
 let startedAt = performance.now();
 let timer = 0;
 let hardTimer = 0;
 let gone = false;
 const dismiss = (dx = 0, dy = 0) => {
  if (gone) return;
  gone = true;
  clearTimeout(timer);
  clearTimeout(hardTimer);
  el.classList.add('is-leaving');
  const reduceMo = isReducedMotion();
  if (!reduceMo || dx || dy) el.style.transform = dx || dy ? `translate(${dx}px, ${dy}px)` : 'translateY(-4px)';
  el.style.opacity = '0';
  setTimeout(() => el.remove(), Math.max(100, overlayExitMs() + 20));
 };
 hardTimer = setTimeout(() => dismiss(), maxLifetime);
 if (act) {
  el.querySelector('.toast-action-btn')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   dismiss();
   try { act.onClick(); } catch {}
  });
 }
 const arm = () => {
  clearTimeout(timer);
  startedAt = performance.now();
  timer = setTimeout(() => dismiss(), remaining);
 };
 const pause = () => {
  clearTimeout(timer);
  remaining = Math.max(600, remaining - (performance.now() - startedAt));
 };
 el.addEventListener('pointerenter', (e) => {
  if (e.pointerType === 'mouse') pause();
 });
 el.addEventListener('pointerleave', (e) => {
  if (e.pointerType === 'mouse' && !gone) arm();
 });
 el.addEventListener('pointerdown', (e) => {
  if (gone) return;
  const sx = e.clientX;
  const sy = e.clientY;
  let dx = 0;
  let dy = 0;
  pause();
  el.setPointerCapture?.(e.pointerId);
  el.classList.add('is-dragging');
  const onMove = (ev) => {
   dx = ev.clientX - sx;
   dy = Math.min(0, ev.clientY - sy);
   const vertical = Math.abs(dy) > Math.abs(dx);
   el.style.transform = vertical ? `translateY(${dy}px)` : `translateX(${dx}px)`;
   el.style.opacity = String(Math.max(0.2, 1 - Math.max(Math.abs(dx), Math.abs(dy)) / 160));
  };
  const onUp = () => {
   el.removeEventListener('pointermove', onMove);
   el.removeEventListener('pointerup', onUp);
   el.removeEventListener('pointercancel', onUp);
   el.classList.remove('is-dragging');
   const vertical = Math.abs(dy) > Math.abs(dx);
   if (vertical ? dy < -40 : Math.abs(dx) > 40) {
    dismiss(vertical ? 0 : Math.sign(dx) * 240, vertical ? -60 : 0);
   } else {
    el.style.transform = '';
    el.style.opacity = '';
    arm();
   }
  };
  el.addEventListener('pointermove', onMove);
  el.addEventListener('pointerup', onUp);
  el.addEventListener('pointercancel', onUp);
 });
 arm();
}

/** 切换主视图时清理普通提示 Toast，防止单页提示跨页跟随遮挡其他工作区；保留明确错误提示。 */
export function clearTransientToasts() {
 const root = document.getElementById('toastRoot');
 if (!root) return;
 root.querySelectorAll('.toast-item').forEach((el) => {
  if (el.dataset.toastKind === 'error') return;
  el.remove();
 });
}

/** 锁宽原位瞬态确认：复制/保存等短动作在触发按钮原位确认 1.5s，零 1px 宽度跳动、不打扰 Toast。 */
const _btnConfirmState = new WeakMap();
export function flashButtonConfirm(btn, label = '已复制', { durationMs = 1500, icon = ICONS.check } = {}) {
 if (!(btn instanceof HTMLElement)) return;
 const prev = _btnConfirmState.get(btn);
 if (prev) {
  clearTimeout(prev.timer);
 } else {
  const rect = btn.getBoundingClientRect();
  _btnConfirmState.set(btn, {
   html: btn.innerHTML,
   minWidth: btn.style.minWidth,
   widthPx: rect.width > 0 ? Math.ceil(rect.width) : 0,
   timer: 0,
  });
 }
 const st = _btnConfirmState.get(btn);
 if (st.widthPx > 0) btn.style.minWidth = `${st.widthPx}px`;
 btn.classList.add('kw-btn-confirmed');
 btn.innerHTML = `${icon || ''}<span>${esc(translateUiString(label))}</span>`;
 st.timer = window.setTimeout(() => {
  if (btn.isConnected) {
   btn.innerHTML = st.html;
   btn.style.minWidth = st.minWidth;
   btn.classList.remove('kw-btn-confirmed');
  }
  _btnConfirmState.delete(btn);
 }, Math.max(800, scaledMs(durationMs)));
}

/** 溢出感知 Tooltip：仅当单行省略文本真正被裁切时挂载 title，未截断文本保持零打扰。 */
let _smartTruncBound = false;
const _TRUNC_CANDIDATE_SELECTOR =
 '.sess-title, .vault-tree-label, .kw-ms-title, .kw-trunc-auto, .kw-sb-nav .nav-btn > span, .pop-item .p-title-row > span:first-child';
export function initSmartTruncTooltips() {
 if (_smartTruncBound || typeof document === 'undefined') return;
 _smartTruncBound = true;
 document.addEventListener(
  'pointerover',
  (ev) => {
   const el = ev.target instanceof Element ? ev.target.closest(_TRUNC_CANDIDATE_SELECTOR) : null;
   if (!(el instanceof HTMLElement)) return;
   if (el.hasAttribute('title') && el.dataset.kwAutoTitle !== '1') return;
   const text = (el.textContent || '').trim();
   if (!text) return;
   const isOverflow = el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 2;
   if (isOverflow) {
    el.setAttribute('data-kw-tip', text);
    el.dataset.kwAutoTitle = '1';
   } else if (el.dataset.kwAutoTitle === '1') {
    el.removeAttribute('data-kw-tip');
    delete el.dataset.kwAutoTitle;
   }
  },
  { passive: true }
 );

 // 全站键鼠焦点模态区分：点击或冷启动绝不让知络品牌图标等首个按钮挂上丑陋焦点框，仅键盘 Tab 导航时显露焦点环
 if (typeof window !== 'undefined' && !window.__kwFocusModalityBound) {
  window.__kwFocusModalityBound = true;
  document.addEventListener(
   'keydown',
   (ev) => {
    if (ev.key === 'Tab' || ev.key === 'ArrowUp' || ev.key === 'ArrowDown' || ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') {
     document.documentElement.classList.add('kw-kbd-nav');
    }
   },
   { capture: true, passive: true }
  );
  const clearKbdNav = () => {
   document.documentElement.classList.remove('kw-kbd-nav');
  };
  document.addEventListener('pointerdown', clearKbdNav, { capture: true, passive: true });
  document.addEventListener('mousedown', clearKbdNav, { capture: true, passive: true });
  window.addEventListener('blur', clearKbdNav, { passive: true });
 }

 // 全站暖纸轻气泡：彻底拦截丑陋的系统黑底 title 弹窗；带可见文字的按钮不重复弹废话，仅纯图标/截断项/柱状图显示精简轻气泡
 if (typeof window !== 'undefined' && !window.__kwWarmTipBound) {
  window.__kwWarmTipBound = true;
  // 启动即剥离同时挂载 data-tip 与原生 title 的冲突属性，杜绝首次悬停弹出双提示
  document.querySelectorAll('[data-tip][title]').forEach((el) => {
   const t = (el.getAttribute('title') || '').trim();
   if (t && !el.getAttribute('data-kw-tip')) el.setAttribute('data-kw-tip', t);
   el.removeAttribute('title');
  });
  let tipEl = null;
  let tipTimer = 0;
  let tipHost = null;
  const ensureTip = () => {
   if (tipEl && tipEl.isConnected) return tipEl;
   tipEl = document.createElement('div');
   tipEl.id = 'kwWarmTooltip';
   tipEl.className = 'kw-warm-tooltip';
   tipEl.setAttribute('role', 'tooltip');
   document.body.appendChild(tipEl);
   return tipEl;
  };
  const hideTip = () => {
   clearTimeout(tipTimer);
   tipTimer = 0;
   tipHost = null;
   if (tipEl) tipEl.classList.remove('is-show', 'is-right');
  };
  const shouldShowTip = (el, rawText) => {
   if (!rawText) return false;
   if (el.closest('.kw-today-astrolabe, .kw-astrolabe-stage, [data-no-tip="1"]')) return false;
   if (el.dataset.kwAutoTitle === '1') return true;
   if (el.classList.contains('daily-bar-col') || el.closest('.kw-mcal-cell')) return true;
   const isCollapsedRail = Boolean(document.getElementById('shell')?.classList.contains('collapsed') && el.closest('#sidebar'));
   if (isCollapsedRail) return true;
   const visText = (el.innerText || '').trim();
   // 已有明确可读文字的按钮/页签不再弹冗余悬停黑框
   if (visText && visText.length >= 2 && el.scrollWidth <= el.clientWidth + 2) return false;
   return true;
  };
  const compactTipText = (raw) => {
   const clean = String(raw || '').replace(/\s+/g, ' ').trim();
   if (clean.length <= 28) return clean;
   const cut = clean.split(/[（(：:·]/)[0].trim();
   return cut.length >= 2 && cut.length <= 28 ? cut : `${clean.slice(0, 26)}…`;
  };
  document.addEventListener('pointerover', (ev) => {
   if (ev.pointerType === 'touch') return;
   const target = ev.target instanceof Element ? ev.target.closest('[title], [data-kw-tip], [data-tip]') : null;
   if (!target) {
    hideTip();
    return;
   }
   const nativeTitle = target.getAttribute('title');
   if (nativeTitle !== null) {
    if (nativeTitle.trim()) target.setAttribute('data-kw-tip', nativeTitle.trim());
    target.removeAttribute('title');
   }
   const isCollapsedRail = Boolean(document.getElementById('shell')?.classList.contains('collapsed') && target.closest('#sidebar'));
   const rawTip = (
    (isCollapsedRail ? target.getAttribute('data-tip') : '') ||
    target.getAttribute('data-kw-tip') ||
    target.getAttribute('data-tip') ||
    ''
   ).trim();
   if (!shouldShowTip(target, rawTip)) {
    hideTip();
    return;
   }
   if (tipHost === target) return;
   hideTip();
   tipHost = target;
   const delayMs = isCollapsedRail ? 110 : 240;
   tipTimer = window.setTimeout(() => {
    if (!tipHost || !tipHost.isConnected) return;
    const el = ensureTip();
    el.textContent = compactTipText(rawTip);
    el.classList.toggle('is-right', isCollapsedRail);
    const r = tipHost.getBoundingClientRect();
    const tw = el.offsetWidth || 80;
    const th = el.offsetHeight || 26;
    let left;
    let top;
    if (isCollapsedRail) {
     left = Math.min(window.innerWidth - tw - 8, r.right + 10);
     top = Math.max(8, Math.min(window.innerHeight - th - 8, r.top + r.height / 2 - th / 2));
    } else {
     left = Math.max(8, Math.min(window.innerWidth - tw - 8, r.left + r.width / 2 - tw / 2));
     const preferBelow = r.top < th + 16;
     top = preferBelow ? Math.min(window.innerHeight - th - 8, r.bottom + 7) : Math.max(8, r.top - th - 7);
    }
    el.style.left = `${Math.round(left)}px`;
    el.style.top = `${Math.round(top)}px`;
    el.classList.add('is-show');
   }, delayMs);
  }, { passive: true });
  document.addEventListener('pointerdown', hideTip, { passive: true });
  document.addEventListener('scroll', hideTip, { passive: true, capture: true });
  window.addEventListener('blur', hideTip, { passive: true });
 }
}

/** 统一滚动边缘动态渐隐观察器（覆盖全站 [data-edge-fade="x|y"] 与 .messages-scroll 顶边渐隐） */
let _edgeFadeInitialized = false;
export function initGlobalEdgeFades() {
 if (_edgeFadeInitialized || typeof document === 'undefined') return;
 _edgeFadeInitialized = true;

 const boundFade = new WeakSet();
 const boundMsg = new WeakSet();
 const liveFade = new Set();
 const liveMsg = new Set();

 const updateFadeEl = (el) => {
  if (!el || !el.isConnected) return;
  const dir = el.dataset.edgeFade;
  let start = false;
  let end = false;
  if (dir === 'x') {
   const max = el.scrollWidth - el.clientWidth;
   start = max > 3 && el.scrollLeft > 2;
   end = max > 3 && el.scrollLeft < max - 2;
  } else if (dir === 'y') {
   const max = el.scrollHeight - el.clientHeight;
   start = max > 4 && el.scrollTop > 2;
   end = max > 4 && el.scrollTop < max - 2;
  } else {
   return;
  }
  const curStart = el.dataset.fadeStart === '1';
  const curEnd = el.dataset.fadeEnd === '1';
  if (start !== curStart) {
   if (start) el.dataset.fadeStart = '1';
   else delete el.dataset.fadeStart;
  }
  if (end !== curEnd) {
   if (end) el.dataset.fadeEnd = '1';
   else delete el.dataset.fadeEnd;
  }
 };

 const updateMsgEl = (el) => {
  if (!el || !el.isConnected) return;
  const hasTop = el.scrollHeight - el.clientHeight > 4 && el.scrollTop > 2;
  el.classList.toggle('has-scroll-top', hasTop);
 };

 const ro =
  typeof ResizeObserver === 'function'
   ? new ResizeObserver((entries) => {
      for (const entry of entries) {
       const t = entry.target;
       if (t instanceof HTMLElement) {
        if (t.dataset.edgeFade) updateFadeEl(t);
        if (t.classList.contains('messages-scroll')) updateMsgEl(t);
       }
      }
     })
   : null;

 const attachFadeEl = (el) => {
  if (!(el instanceof HTMLElement) || !el.dataset.edgeFade) return;
  if (!boundFade.has(el)) {
   boundFade.add(el);
   liveFade.add(el);
   el.addEventListener('scroll', () => updateFadeEl(el), { passive: true });
   if (el.dataset.edgeFade === 'x') {
    el.addEventListener(
     'wheel',
     (ev) => {
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
      const max = el.scrollWidth - el.clientWidth;
      if (max <= 3) return;
      if (Math.abs(ev.deltaY) <= Math.abs(ev.deltaX)) return;
      const before = el.scrollLeft;
      const next = Math.max(0, Math.min(max, before + ev.deltaY));
      if (Math.abs(next - before) > 0.5) {
       ev.preventDefault();
       el.scrollLeft = next;
       updateFadeEl(el);
      }
     },
     { passive: false }
    );
   }
   ro?.observe(el);
  }
  updateFadeEl(el);
 };

 const attachMsgEl = (el) => {
  if (!(el instanceof HTMLElement)) return;
  if (!boundMsg.has(el)) {
   boundMsg.add(el);
   liveMsg.add(el);
   el.addEventListener('scroll', () => updateMsgEl(el), { passive: true });
   ro?.observe(el);
  }
  updateMsgEl(el);
 };

 let scanRaf = 0;
 let fullFadeScan = true;
 const pendingFadeRoots = new Set();
 const attachSubtree = (root) => {
  if (!(root instanceof Element) || !root.isConnected) return;
  if (root.matches('[data-edge-fade]')) attachFadeEl(root);
  if (root.matches('.messages-scroll')) attachMsgEl(root);
  root.querySelectorAll('[data-edge-fade]').forEach(attachFadeEl);
  root.querySelectorAll('.messages-scroll').forEach(attachMsgEl);
 };
 const runScan = () => {
  scanRaf = 0;
  const doFull = fullFadeScan;
  fullFadeScan = false;
  if (doFull) {
   pendingFadeRoots.clear();
   for (const el of liveFade) {
    if (!el.isConnected) {
     ro?.unobserve(el);
     liveFade.delete(el);
    } else {
     updateFadeEl(el);
    }
   }
   for (const el of liveMsg) {
    if (!el.isConnected) {
     ro?.unobserve(el);
     liveMsg.delete(el);
    } else {
     updateMsgEl(el);
    }
   }
   document.querySelectorAll('[data-edge-fade]').forEach(attachFadeEl);
   document.querySelectorAll('.messages-scroll').forEach(attachMsgEl);
   return;
  }
  const roots = Array.from(pendingFadeRoots);
  pendingFadeRoots.clear();
  for (const r of roots) attachSubtree(r);
 };

 const scheduleScan = (full = false) => {
  if (full) fullFadeScan = true;
  if (scanRaf) return;
  scanRaf = requestAnimationFrame(runScan);
 };

 if (typeof MutationObserver === 'function' && document.body) {
  const mo = new MutationObserver((records) => {
   let added = false;
   for (const rec of records) {
    if (!rec.addedNodes || !rec.addedNodes.length) continue;
    for (const n of rec.addedNodes) {
     if (n.nodeType === 1) {
      pendingFadeRoots.add(n);
      added = true;
     }
    }
   }
   if (added) scheduleScan(false);
  });
  mo.observe(document.body, { childList: true, subtree: true });
 }
 window.addEventListener('resize', () => scheduleScan(true), { passive: true });
 scheduleScan(true);
}

/* ==================== 自定义浮动选择菜单（零原生 OS 下拉框） ==================== */
let activePop = null;

function _readSafeAreaPx() {
 try {
  const cs = getComputedStyle(document.documentElement);
  const top = Math.max(0, parseInt(cs.getPropertyValue('--kw-safe-top'), 10) || 0);
  const bottom = Math.max(0, parseInt(cs.getPropertyValue('--kw-safe-bottom'), 10) || 0);
  return { top, bottom };
 } catch {
  return { top: 0, bottom: 0 };
 }
}

export function closePopover({ restoreFocus = false, immediate = false } = {}) {
 if (activePop) {
  const { el, btn, backdrop } = activePop;
  activePop = null;
  btn?.classList.remove('open', 'is-pop-open', 'pop-open-up', 'pop-open-down');
  if (immediate || !el?.isConnected) {
   el?.remove?.();
   backdrop?.remove?.();
  } else {
   el.classList.add('is-closing');
   backdrop?.classList.add('is-closing');
   const dur = isReducedMotion() ? overlayExitMs() : Math.max(165, scaledMs(165));
   window.setTimeout(() => {
    el.remove();
    backdrop?.remove?.();
   }, dur + 16);
  }
  if (restoreFocus && btn && btn.isConnected) {
   try { btn.focus({ preventScroll: true }); } catch {}
  }
 }
}

addEventListener('pointerdown', (e) => {
 if (activePop && !activePop.el.contains(e.target) && !activePop.btn?.contains(e.target)) {
  closePopover();
 }
});

export function openPopover(
 anchorBtn,
 options,
 currentValue,
 onSelect,
 { multi = false, preferTop = false, headerTitle = '', footerAction = null, width = 0, maxHeight = 0, compact = false, selectMenu = false, alignTo = null, matchAnchorWidth = false } = {}
) {
 if (!anchorBtn || !anchorBtn.isConnected) return;
 _ensureOverlayKeyListener();
 if (activePop && activePop.btn === anchorBtn) {
  closePopover();
  return;
 }
 closePopover({ immediate: true });
 document.querySelectorAll('.popover.is-closing, .kw-pop-backdrop.is-closing').forEach((n) => n.remove());
 anchorBtn.classList.add('open', 'is-pop-open');

 const isMob = (window.innerWidth || 1280) <= 860;
 let backdrop = null;
 if (isMob) {
  backdrop = document.createElement('div');
  backdrop.className = 'kw-pop-backdrop';
  backdrop.setAttribute('aria-hidden', 'true');
  backdrop.addEventListener('click', (ev) => {
   ev.preventDefault();
   ev.stopPropagation();
   closePopover();
  });
  document.body.appendChild(backdrop);
 }
 const pop = document.createElement('div');
 pop.className = `popover${compact || isMob ? ' is-compact-pop' : ''}${selectMenu ? ' is-select-menu' : ''}`;
 if (width > 0) {
  const cappedW = Math.min(width, innerWidth - 16);
  pop.style.width = `${cappedW}px`;
  if (selectMenu) pop.style.minWidth = `${cappedW}px`;
 }
 const selectedSet = new Set(Array.isArray(currentValue) ? currentValue : [currentValue]);
 const rawEmptyText = options?.emptyText || '暂无可选项';
 const normOptions = (Array.isArray(options) ? options : [])
  .filter((opt) => opt && typeof opt === 'object')
  .map((opt) => ({
   ...opt,
   value: opt.value ?? opt.v,
   label: opt.label ?? opt.l ?? '',
   sub: opt.sub ?? opt.d ?? '',
  }));

 const renderItems = () => {
  const headHTML = headerTitle ? `<div class="pop-head">${esc(translateUiString(headerTitle))}</div>` : '';
  let lastGroup = '';
  const listHTML = normOptions.length
   ? normOptions
     .map((opt) => {
      const grpHdr =
       opt.group && opt.group !== lastGroup
        ? `<div class="pop-group-hd">${esc(translateUiString(opt.group))}</div>`
        : '';
      if (opt.group) lastGroup = opt.group;
      const isAct = selectedSet.has(opt.value);
      const hasIco = Boolean(opt.icon || opt.sym);
      const iconSlot = hasIco ? `<span class="p-sym">${symToIconHTML(opt.icon || opt.sym)}</span>` : '';
      return `${grpHdr}<button type="button" class="pop-item ${isAct ? 'active' : ''}" data-val="${esc(opt.value)}">
       ${iconSlot}
       <span class="p-main">
        <div class="p-title-row"><span>${esc(translateUiString(opt.label))}</span>${opt.badge ? `<span class="pop-badge">${esc(translateUiString(opt.badge))}</span>` : ''}</div>
        ${opt.sub ? `<div class="p-sub">${esc(translateUiString(opt.sub))}</div>` : ''}
       </span>
       <span class="p-check">${isAct ? ICONS.check : ''}</span>
      </button>`;
     })
     .join('')
   : `<div class="tiny" style="padding:12px 14px">${esc(translateUiString(rawEmptyText))}</div>`;
  const footHTML = footerAction
   ? `<div class="pop-foot"><button type="button" class="pop-foot-btn" id="popFootAct">${footerAction.icon || ''}<span>${esc(translateUiString(footerAction.label))}</span></button></div>`
   : '';
  pop.innerHTML = `${headHTML}<div class="pop-list">${listHTML}</div>${footHTML}`;
 };
 renderItems();

 pop.addEventListener('click', (e) => {
  const footBtn = e.target.closest('#popFootAct');
  if (footBtn && footerAction?.onClick) {
   closePopover();
   footerAction.onClick();
   return;
  }
  const item = e.target.closest('.pop-item');
  if (!item) return;
  const rawVal = item.dataset.val;
  const matched = normOptions.find((o) => String(o.value ?? '') === rawVal);
  if (!matched) return;
  if (multi) {
   if (selectedSet.has(matched.value)) selectedSet.delete(matched.value);
   else selectedSet.add(matched.value);
   renderItems();
   onSelect(Array.from(selectedSet));
  } else {
   closePopover();
   onSelect(matched.value, matched);
  }
 });

 document.body.appendChild(pop);
 const r = anchorBtn.getBoundingClientRect();
 const alignRect = alignTo && typeof alignTo.getBoundingClientRect === 'function' ? alignTo.getBoundingClientRect() : r;
 const sa = _readSafeAreaPx();
 if (matchAnchorWidth && alignRect.width > 0) {
  const targetW = Math.min(innerWidth - 16, Math.round(alignRect.width));
  pop.style.width = `${targetW}px`;
  pop.style.minWidth = `${Math.min(targetW, 240)}px`;
 } else if (selectMenu) {
  const trigW = Math.round(alignRect.width);
  if (trigW > 0) {
   const targetW = Math.min(innerWidth - 16, Math.max(trigW, Math.min(200, innerWidth - 16)));
   pop.style.width = `${targetW}px`;
   pop.style.minWidth = `${targetW}px`;
   pop.style.maxWidth = `${Math.min(innerWidth - 16, Math.max(targetW, 380))}px`;
  }
 }
 const minTop = sa.top + 8;
 const maxBottom = innerHeight - sa.bottom - 10;
 const spaceBelow = Math.max(0, maxBottom - alignRect.bottom - 6);
 const spaceAbove = Math.max(0, alignRect.top - minTop - 6);
 const inLowerHalf = alignRect.top > innerHeight * 0.56;
 const capH = maxHeight > 0 ? maxHeight : isMob ? 320 : 520;
 const estNeedH = Math.min(capH, pop.scrollHeight || 220);
 const openUp = selectMenu
  ? preferTop
    ? spaceAbove >= Math.min(estNeedH, spaceBelow)
    : spaceBelow < Math.min(estNeedH, 210) && spaceAbove > spaceBelow
  : (preferTop || inLowerHalf)
    ? spaceAbove >= Math.min(180, spaceBelow)
    : spaceBelow < 180 && spaceAbove > spaceBelow;
 anchorBtn.classList.toggle('pop-open-up', openUp);
 anchorBtn.classList.toggle('pop-open-down', !openUp);
 pop.classList.toggle('is-open-up', openUp);
 pop.classList.toggle('is-open-down', !openUp);
 const availH = Math.max(136, Math.min(capH, openUp ? spaceAbove : spaceBelow));
 const listEl = pop.querySelector('.pop-list');
 if (listEl) {
  const chromeH = (headerTitle ? 30 : 0) + (footerAction ? 38 : 0) + 10;
  listEl.style.maxHeight = `${Math.max(100, availH - chromeH)}px`;
 }
 pop.style.maxHeight = `${Math.round(availH)}px`;

 const pw = pop.offsetWidth || 240;
 const ph = pop.offsetHeight || 170;
 let left = Math.max(8, Math.min(alignRect.left, innerWidth - pw - 8));
 let top = openUp
  ? Math.max(minTop, alignRect.top - ph - 5)
  : Math.min(Math.max(minTop, maxBottom - ph), alignRect.bottom + 5);
 pop.style.left = `${Math.round(left)}px`;
 pop.style.top = `${Math.round(top)}px`;
 pop.style.transformOrigin = selectMenu
  ? (openUp ? 'bottom center' : 'top center')
  : computePopoverOrigin(r, left, top, pw, ph, openUp);

 const actEl = pop.querySelector('.pop-item.active');
 if (actEl && listEl) {
  const eTop = actEl.offsetTop;
  const eBot = eTop + actEl.offsetHeight;
  if (eTop < listEl.scrollTop) listEl.scrollTop = eTop;
  else if (eBot > listEl.scrollTop + listEl.clientHeight) listEl.scrollTop = eBot - listEl.clientHeight;
 }

 activePop = { el: pop, btn: anchorBtn, backdrop };
}

export function openCustomPopover(
 anchorBtn,
 setupFn,
 { preferTop = false, width = 360, maxHeight = 460, className = '' } = {}
) {
 if (!anchorBtn || !anchorBtn.isConnected) return null;
 _ensureOverlayKeyListener();
 if (activePop && activePop.btn === anchorBtn) {
  closePopover();
  return null;
 }
 closePopover({ immediate: true });
 document.querySelectorAll('.popover.is-closing, .kw-pop-backdrop.is-closing').forEach((n) => n.remove());
 anchorBtn.classList.add('open', 'is-pop-open');

 const isMob = (window.innerWidth || 1280) <= 860;
 let backdrop = null;
 if (isMob) {
  backdrop = document.createElement('div');
  backdrop.className = 'kw-pop-backdrop';
  backdrop.setAttribute('aria-hidden', 'true');
  backdrop.addEventListener('click', (ev) => {
   ev.preventDefault();
   ev.stopPropagation();
   closePopover();
  });
  document.body.appendChild(backdrop);
 }
 const pop = document.createElement('div');
 pop.className = `popover${isMob ? ' is-compact-pop' : ''}${className ? ` ${className}` : ''}`;
 if (width > 0) pop.style.width = `${Math.min(width, innerWidth - 16)}px`;

 document.body.appendChild(pop);

 const reposition = () => {
  if (!pop.isConnected) return;
  const r = anchorBtn.getBoundingClientRect();
  const sa = _readSafeAreaPx();
  const minTop = sa.top + 8;
  const maxBottom = innerHeight - sa.bottom - 10;
  const spaceBelow = Math.max(0, maxBottom - r.bottom - 6);
  const spaceAbove = Math.max(0, r.top - minTop - 6);
  const inLowerHalf = r.top > innerHeight * 0.54;
  const capH = maxHeight > 0 ? maxHeight : isMob ? 340 : 450;
  const openUp = preferTop || inLowerHalf
   ? spaceAbove >= Math.min(220, spaceBelow)
   : spaceBelow < 220 && spaceAbove > spaceBelow;
  anchorBtn.classList.toggle('pop-open-up', openUp);
  anchorBtn.classList.toggle('pop-open-down', !openUp);
  pop.classList.toggle('is-open-up', openUp);
  pop.classList.toggle('is-open-down', !openUp);
  const availH = Math.max(180, Math.min(capH, openUp ? spaceAbove : spaceBelow));
  pop.style.maxHeight = `${Math.round(availH)}px`;
  const pw = pop.offsetWidth || Math.min(width || 340, innerWidth - 16);
  const ph = Math.min(pop.offsetHeight || availH, availH);
  const left = Math.max(8, Math.min(r.left, innerWidth - pw - 8));
  const top = openUp
   ? Math.max(minTop, r.top - ph - 6)
   : Math.min(Math.max(minTop, maxBottom - ph), r.bottom + 6);
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.round(top)}px`;
  pop.style.transformOrigin = computePopoverOrigin(r, left, top, pw, ph, openUp);
 };

 activePop = { el: pop, btn: anchorBtn, backdrop };
 setupFn(pop, { close: closePopover, reposition });
 reposition();
 return { el: pop, close: closePopover, reposition };
}

export const CHEV_SVG = `<svg class="chev kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>`;

export function pillHTML({ id = '', sym = '·', icon = '', label = '', title = '' }) {
 return `<button type="button" class="pill-select" ${id ? `id="${id}"` : ''} title="${esc(title)}">
  <span class="sym">${icon || esc(sym)}</span>
  <span>${esc(label)}</span>
  ${CHEV_SVG}
 </button>`;
}

/* ==================== 全局原生 <select> 美化替换器（彻底消除系统黑框下拉） ==================== */
const _nativeSelectValueDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');

export function enhanceSelects(root = document) {
 if (!root || !root.querySelectorAll) return;
 root.querySelectorAll('select').forEach((sel) => {
  if (sel.multiple || Number(sel.size) > 1) return;
  if (sel.dataset.kwEnhanced === '1') {
   sel._kwSync?.();
   return;
  }
  sel.dataset.kwEnhanced = '1';

  const wrap = document.createElement('div');
  wrap.className = 'kw-select-wrap';
  if (sel.style.width) wrap.style.width = sel.style.width;
  if (sel.style.minWidth) wrap.style.minWidth = sel.style.minWidth;
  if (sel.style.maxWidth) wrap.style.maxWidth = sel.style.maxWidth;
  if (sel.style.flex) wrap.style.flex = sel.style.flex;

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'kw-select-btn';
  btn.innerHTML = `<span class="kw-sel-lbl"></span>${CHEV_SVG}`;

  sel.parentNode?.insertBefore(wrap, sel);
  sel.classList.add('kw-native-hidden');
  wrap.appendChild(sel);
  wrap.appendChild(btn);

  const parseOptText = (txt) => {
   const raw = String(txt || '').trim();
   const dashIdx = raw.indexOf(' — ');
   if (dashIdx > 0) {
    return { label: raw.slice(0, dashIdx).trim(), sub: raw.slice(dashIdx + 3).trim() };
   }
   return { label: raw, sub: '' };
  };

  const syncLabel = () => {
   const opt = sel.selectedOptions?.[0] || sel.options?.[0];
   const lblEl = btn.querySelector('.kw-sel-lbl');
   if (!lblEl) return;
   const nextTxt = !opt
    ? '请选择'
    : (() => {
      const { label, sub } = parseOptText(opt.textContent);
      return sub ? `${label} · ${sub}` : label;
     })();
   if (lblEl.textContent !== nextTxt) {
    lblEl.textContent = nextTxt;
   }
   const dis = Boolean(sel.disabled);
   if (btn.disabled !== dis) btn.disabled = dis;
  };

  sel._kwSync = syncLabel;
  if (_nativeSelectValueDesc) {
   try {
    Object.defineProperty(sel, 'value', {
     configurable: true,
     get() {
      return _nativeSelectValueDesc.get.call(this);
     },
     set(v) {
      _nativeSelectValueDesc.set.call(this, v);
      syncLabel();
     },
    });
   } catch {}
  }

  sel.addEventListener('change', syncLabel);
  syncLabel();

  btn.addEventListener('click', () => {
   if (sel.disabled) return;
   const opts = Array.from(sel.options).map((o) => {
    const { label, sub } = parseOptText(o.textContent);
    const parentGrp = o.parentElement?.tagName === 'OPTGROUP' ? o.parentElement.label : '';
    return {
     value: o.value,
     label,
     sub,
     group: parentGrp,
    };
   });
   const bw = Math.round(btn.getBoundingClientRect().width);
   openPopover(
    btn,
    opts,
    sel.value,
    (val) => {
     sel.value = val;
     syncLabel();
     sel.dispatchEvent(new Event('change', { bubbles: true }));
    },
    { width: bw, selectMenu: true }
   );
  });
 });
 // 统一为所有分段胶囊 (.seg) 与下划线页签栏 (.kw-underline-tabs / .kw-studio-subtabs) 自动挂载丝滑滑动游标
 root.querySelectorAll('.seg:not([data-no-fluid])').forEach((segEl) => {
  attachFluidSegSlider(segEl);
 });
 root.querySelectorAll('.kw-underline-tabs:not([data-no-fluid]), .kw-studio-subtabs:not([data-no-fluid])').forEach((bar) => {
  const isSub = bar.classList.contains('kw-studio-subtabs');
  attachFluidUnderlineTabs(bar, {
   itemSelector: 'button',
   activeClass: isSub ? 'active' : 'on',
   memoryKey: bar.dataset.fluidKey || bar.id || '',
  });
 });
}

/* ==================== 全站 <details> 与内联折叠抽屉平滑开合动效引擎 ==================== */
export function animatePanelToggle(el, willOpen) {
 if (!el) return;
 const liveH = el.classList.contains('hidden') ? 0 : Math.max(0, Math.round(el.getBoundingClientRect().height));
 if (el._kwPanelAnim) {
  try { el._kwPanelAnim.cancel(); } catch {}
  el._kwPanelAnim = null;
 }
 if (isReducedMotion() || typeof el.animate !== 'function') {
  el.style.removeProperty('display');
  el.classList.toggle('hidden', !willOpen);
  el.style.height = '';
  el.style.opacity = '';
  el.style.overflow = '';
  return;
 }
 if (willOpen) {
  el.style.removeProperty('display');
  el.classList.remove('hidden');
  el.style.overflow = 'hidden';
  el.style.height = '';
  const targetH = Math.max(1, Math.round(el.scrollHeight));
  const startH = Math.min(liveH, targetH);
  const startOpacity = targetH > 0 ? Math.min(1, Math.max(0, startH / targetH)) : 0;
  const anim = el.animate(
   [
    { height: `${startH}px`, opacity: startOpacity, transform: startH > 2 ? 'scaleY(0.98) translateY(-2px)' : 'scaleY(0.92) translateY(-4px)', transformOrigin: 'top center' },
    { height: `${targetH}px`, opacity: 1, transform: 'scaleY(1) translateY(0)', transformOrigin: 'top center' },
   ],
   { duration: scaledMs(240), easing: 'cubic-bezier(0.22, 1.04, 0.36, 1)' }
  );
  el._kwPanelAnim = anim;
  const cleanupOpen = () => {
   if (el._kwPanelAnim !== anim) return;
   el._kwPanelAnim = null;
   el.style.overflow = '';
   el.style.height = '';
  };
  anim.onfinish = cleanupOpen;
  anim.oncancel = cleanupOpen;
 } else {
  const startH = liveH > 0 ? liveH : Math.round(el.getBoundingClientRect().height);
  if (startH <= 1) {
   el.style.removeProperty('display');
   el.classList.add('hidden');
   el.style.overflow = '';
   el.style.height = '';
   return;
  }
  el.style.overflow = 'hidden';
  const anim = el.animate(
   [
    { height: `${startH}px`, opacity: 1, transform: 'scaleY(1) translateY(0)', transformOrigin: 'top center' },
    { height: '0px', opacity: 0, transform: 'scaleY(0.92) translateY(-4px)', transformOrigin: 'top center' },
   ],
   { duration: scaledMs(195), easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
  );
  el._kwPanelAnim = anim;
  anim.onfinish = () => {
   if (el._kwPanelAnim !== anim) return;
   el._kwPanelAnim = null;
   el.style.removeProperty('display');
   el.classList.add('hidden');
   el.style.overflow = '';
   el.style.height = '';
  };
  anim.oncancel = () => {
   if (el._kwPanelAnim !== anim) return;
   el._kwPanelAnim = null;
   el.style.overflow = '';
   el.style.height = '';
  };
 }
}

export function initSmoothDetails() {
 if (typeof document === 'undefined' || window.__kwSmoothDetailsBound) return;
 window.__kwSmoothDetailsBound = true;
 const resetDetailsFold = (details) => {
  const prevFold = details._kwFoldAnim;
  details._kwFoldAnim = null;
  if (prevFold) {
   try { prevFold.cancel(); } catch {}
  }
  if (Array.isArray(details._kwContentAnims)) {
   for (const ca of details._kwContentAnims) {
    try { ca.cancel(); } catch {}
   }
   details._kwContentAnims = [];
  }
  details.style.overflow = '';
  details.style.height = '';
  details.classList.remove('is-anim-closing', 'is-anim-opening');
 };
 document.addEventListener(
  'toggle',
  (ev) => {
   const d = ev.target;
   if (d instanceof HTMLDetailsElement && d.open && !d.classList.contains('is-anim-opening')) {
    if (d._kwFoldAnim || (Array.isArray(d._kwContentAnims) && d._kwContentAnims.length)) {
     resetDetailsFold(d);
    }
   }
  },
  true
 );
 document.addEventListener('click', (ev) => {
  const sum = ev.target instanceof Element ? ev.target.closest('details > summary') : null;
  if (!sum) return;
  if (ev.target instanceof Element && ev.target.closest('button, a, input, select, label')) return;
  const details = sum.parentElement;
  if (!(details instanceof HTMLDetailsElement)) return;
  if (details.dataset.noSmoothDetails === '1' || isReducedMotion() || typeof details.animate !== 'function') return;

  ev.preventDefault();
  const liveH = Math.max(24, Math.round(details.getBoundingClientRect().height || details.offsetHeight || 24));
  const wasClosing = details.classList.contains('is-anim-closing');
  resetDetailsFold(details);

  const cs = getComputedStyle(details);
  const borderY = (parseFloat(cs.borderTopWidth) || 0) + (parseFloat(cs.borderBottomWidth) || 0);
  const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
  const contentEls = Array.from(details.children).filter((ch) => ch !== sum);
  const willOpen = !details.open || wasClosing;

  if (willOpen) {
   details.classList.add('is-anim-opening');
   details.style.overflow = 'hidden';
   details.open = true;
   const endH = Math.max(liveH, Math.round(details.offsetHeight));
   const startH = Math.min(liveH, endH);
   const anim = details.animate(
    [{ height: `${startH}px` }, { height: `${endH}px` }],
    { duration: scaledMs(200), easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
   );
   details._kwFoldAnim = anim;
   details._kwContentAnims = contentEls
    .filter((el) => typeof el.animate === 'function')
    .map((el) =>
     el.animate(
      [
       { opacity: 0, transform: 'scaleY(0.96) translateY(-4px)', transformOrigin: 'top center' },
       { opacity: 1, transform: 'scaleY(1) translateY(0)', transformOrigin: 'top center' },
      ],
      { duration: scaledMs(185), easing: 'cubic-bezier(0.22, 1.04, 0.36, 1)' }
     )
    );
   const finishOpen = () => {
    if (details._kwFoldAnim !== anim) return;
    details._kwFoldAnim = null;
    details._kwContentAnims = [];
    details.style.overflow = '';
    details.style.height = '';
    details.classList.remove('is-anim-opening');
   };
   anim.onfinish = finishOpen;
   anim.oncancel = finishOpen;
  } else {
   const startH = liveH;
   const endH = Math.max(24, Math.round(sum.offsetHeight + borderY + padY));
   details.classList.add('is-anim-closing');
   details.style.overflow = 'hidden';
   details._kwContentAnims = contentEls
    .filter((el) => typeof el.animate === 'function')
    .map((el) =>
     el.animate(
      [
       { opacity: 1, transform: 'translateY(0)' },
       { opacity: 0, transform: 'translateY(-3px)' },
      ],
      { duration: scaledMs(155), easing: 'ease-out' }
     )
    );
   const anim = details.animate(
    [{ height: `${startH}px` }, { height: `${endH}px` }],
    { duration: scaledMs(170), easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
   );
   details._kwFoldAnim = anim;
   const finishClose = (commitClose) => {
    if (details._kwFoldAnim !== anim) return;
    details._kwFoldAnim = null;
    if (commitClose) details.open = false;
    details.style.overflow = '';
    details.style.height = '';
    details.classList.remove('is-anim-closing');
    if (Array.isArray(details._kwContentAnims)) {
     for (const ca of details._kwContentAnims) {
      try { ca.cancel(); } catch {}
     }
     details._kwContentAnims = [];
    }
   };
   anim.onfinish = () => finishClose(true);
   anim.oncancel = () => finishClose(false);
  }
 });
}

/* ==================== 通用线性状态小圆圈 (Status Mark) 与载入/下载/更新组件 ==================== */
export function renderStatusMark(state = 'pending', label = '') {
 if (state === 'running') {
  return `<span class="kw-sm is-running" title="${esc(label || '进行中')}" aria-label="${esc(label || '进行中')}"><svg class="kw-sm-svg" viewBox="0 0 18 18" fill="none" stroke="currentColor" aria-hidden="true"><circle class="kw-sm-track" cx="9" cy="9" r="6.75" stroke-width="1.35"></circle><circle class="kw-sm-arc" cx="9" cy="9" r="6.75" stroke-width="1.4" stroke-linecap="round" pathLength="100"></circle></svg></span>`;
 }
 if (state === 'done') {
  return `<span class="kw-sm is-done" title="${esc(label || '已完成')}" aria-label="${esc(label || '已完成')}"><svg viewBox="0 0 18 18" fill="none" stroke="currentColor" aria-hidden="true"><circle class="kw-sm-ring" cx="9" cy="9" r="6.75" stroke-width="1.35"></circle><circle class="kw-sm-core" cx="9" cy="9" r="3" fill="currentColor"></circle></svg></span>`;
 }
 return `<span class="kw-sm is-pending" title="${esc(label || '待开始')}" aria-label="${esc(label || '待开始')}"><svg viewBox="0 0 18 18" fill="none" stroke="currentColor" aria-hidden="true"><circle class="kw-sm-dash" cx="9" cy="9" r="6.75" stroke-width="1.3" stroke-dasharray="2.4 2.4"></circle></svg></span>`;
}

export function renderSpinnerHTML(size = 'md', label = '') {
 const szCls = size === 'sm' ? ' is-sm' : size === 'lg' ? ' is-lg' : '';
 return `<span class="kw-spinner${szCls}" role="status" aria-label="${esc(label || '载入中')}"><svg class="kw-spinner-svg" viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle class="kw-spinner-track" cx="10" cy="10" r="7.5" stroke-width="1.75"></circle><circle class="kw-spinner-arc" cx="10" cy="10" r="7.5" stroke-width="1.85" stroke-linecap="round" pathLength="100"></circle></svg></span>`;
}

export function renderLoadingInlineHTML(text = '正在载入…') {
 return `<span class="kw-loading-inline kw-delayed-loading">${renderSpinnerHTML('sm', text)}<span>${esc(text)}</span></span>`;
}

export function renderLoadingCardHTML({ title = '正在载入…', detail = '', showRail = true, showSkeleton = false } = {}) {
 const skel = showSkeleton
  ? `<div class="kw-skeleton-grid kw-delayed-loading" aria-hidden="true">${Array.from({ length: 3 })
     .map(
      () => `<div class="kw-skeleton-card"><div class="kw-skel-line is-short"></div><div class="kw-skel-line is-title"></div><div class="kw-skel-line"></div></div>`
     )
     .join('')}</div>`
  : '';
 return `<div class="kw-loading-card kw-delayed-loading" role="status" aria-live="polite">
  ${renderSpinnerHTML('lg', title)}
  <div class="kw-loading-title">${esc(title)}</div>
  ${detail ? `<div class="kw-loading-sub">${esc(detail)}</div>` : ''}
  ${showRail ? `<div class="kw-loading-rail"><div class="kw-progress-track is-sm is-indeterminate"><div class="kw-progress-fill"></div></div></div>` : ''}
 </div>${skel}`;
}

export function renderTransferBarHTML({ label = '正在下载…', detail = '', pct = null, tone = 'accent' } = {}) {
 const hasPct = pct !== null && pct !== undefined && Number.isFinite(Number(pct));
 const clamped = hasPct ? Math.max(0, Math.min(100, Math.round(Number(pct)))) : 0;
 const toneCls = tone === 'ok' ? ' is-ok' : tone === 'warn' ? ' is-warn' : '';
 return `<div class="kw-transfer-bar" role="status" aria-live="polite">
  <div class="kw-transfer-head">
   <span class="kw-transfer-head-left">${renderSpinnerHTML('sm', label)}<span>${esc(label)}</span></span>
   ${hasPct ? `<span class="kw-transfer-pct">${clamped}%</span>` : detail ? `<span class="tiny">${esc(detail)}</span>` : ''}
  </div>
  <div class="kw-progress-track is-sm ${hasPct ? '' : 'is-indeterminate'}"><div class="kw-progress-fill${toneCls}"${hasPct ? ` style="width:${clamped}%"` : ''}></div></div>
 </div>`;
}

export function dismissBootVeil() {
 if (typeof document === 'undefined') return;
 const veil = document.getElementById('kwBootVeil');
 const clearInitialBrandFocus = () => {
  try {
   const ae = document.activeElement;
   if (ae && (ae.id === 'btnRailBrand' || ae.classList?.contains('kw-sb-brand-btn')) && !document.documentElement.classList.contains('kw-kbd-nav')) {
    ae.blur();
   }
  } catch {}
 };
 if (!veil || veil.dataset.dismissed === '1') {
  clearInitialBrandFocus();
  return;
 }
 veil.dataset.dismissed = '1';
 const isAutomated = Boolean(typeof navigator !== 'undefined' && navigator.webdriver);
 const bootStyle = document.documentElement?.dataset?.bootStyle || 'ring';
 if (bootStyle === 'off' || isReducedMotion() || isAutomated || veil.dataset.skipBoot === '1') {
  veil.classList.add('is-done', 'hidden');
  clearInitialBrandFocus();
  return;
 }
 // 保留约 780ms 完整展示知络 5 层轨道与中心核心开屏动效（可随时点按跳过，绝不拖慢自动化测试）
 const startTs = Number(window.__kwBootStartTs || 0);
 const nowTs = typeof performance !== 'undefined' && performance.now ? performance.now() : Date.now();
 const elapsed = startTs > 0 ? Math.max(0, nowTs - startTs) : 800;
 const minShowMs = scaledMs(780);
 const waitMs = Math.max(0, Math.min(780, Math.round(minShowMs - elapsed)));
 const doExit = () => {
  veil.classList.add('is-done');
  clearInitialBrandFocus();
  setTimeout(() => {
   veil.classList.add('hidden');
   clearInitialBrandFocus();
  }, scaledMs(280));
 };
 if (waitMs > 24) {
  setTimeout(doExit, waitMs);
 } else {
  doExit();
 }
}

let _bootReplayHoldTimer = 0;
let _bootReplayHideTimer = 0;
let _bootReplayKeyHandler = null;
let _bootReplayPtrHandler = null;

export function replayBootVeil(styleOverride = null, { holdMs = 980 } = {}) {
 if (typeof document === 'undefined') return;
 const veil = document.getElementById('kwBootVeil');
 if (!veil) return;
 clearTimeout(_bootReplayHoldTimer);
 clearTimeout(_bootReplayHideTimer);
 if (_bootReplayKeyHandler) {
  window.removeEventListener('keydown', _bootReplayKeyHandler, true);
  _bootReplayKeyHandler = null;
 }
 if (_bootReplayPtrHandler) {
  veil.removeEventListener('pointerdown', _bootReplayPtrHandler);
  _bootReplayPtrHandler = null;
 }

 const isEn = (document.documentElement?.lang || '').toLowerCase().startsWith('en');
 const tEl = document.getElementById('kwBootTitle');
 const sEl = document.getElementById('kwBootSub');
 if (tEl) tEl.textContent = isEn ? 'KnowWeave' : '知络 KnowWeave';
 if (sEl) sEl.textContent = isEn ? 'Loading workspace…' : '正在载入工作台…';

 const rawStyle = styleOverride || document.documentElement?.dataset?.bootStyle || 'ring';
 const effStyle = rawStyle === 'breath' ? 'breath' : 'ring';
 veil.dataset.previewBoot = effStyle;
 veil.classList.remove('hidden', 'is-done');
 veil.classList.add('is-replaying');

 const emblem = veil.querySelector('.kw-brand-emblem');
 if (emblem) {
  emblem.classList.remove('is-playing');
  void emblem.offsetWidth;
  emblem.classList.add('is-playing');
 }

 const finishReplay = () => {
  clearTimeout(_bootReplayHoldTimer);
  clearTimeout(_bootReplayHideTimer);
  if (_bootReplayKeyHandler) {
   window.removeEventListener('keydown', _bootReplayKeyHandler, true);
   _bootReplayKeyHandler = null;
  }
  if (_bootReplayPtrHandler) {
   veil.removeEventListener('pointerdown', _bootReplayPtrHandler);
   _bootReplayPtrHandler = null;
  }
  veil.classList.add('is-done');
  _bootReplayHideTimer = window.setTimeout(() => {
   veil.classList.add('hidden');
   veil.classList.remove('is-replaying');
   delete veil.dataset.previewBoot;
  }, scaledMs(260));
 };

 _bootReplayPtrHandler = () => finishReplay();
 _bootReplayKeyHandler = (ev) => {
  if (ev.key === 'Escape') {
   ev.preventDefault();
   ev.stopPropagation();
   ev.stopImmediatePropagation();
   finishReplay();
  }
 };
 veil.addEventListener('pointerdown', _bootReplayPtrHandler, { once: true, passive: true });
 window.addEventListener('keydown', _bootReplayKeyHandler, true);
 _bootReplayHoldTimer = window.setTimeout(finishReplay, Math.max(320, scaledMs(holdMs)));
}

/* ==================== 统一浮层/模态栈（Focus Trap、LIFO Esc 逐层关闭、焦点归还与卡片 FLIP 过渡） ==================== */
const _overlayStack = [];
const _modalInstances = [];
let _modalSeq = 0;
let _rootFinishTimer = 0;
let _overlayKeyBound = false;

const _FOCUSABLE_SELECTOR =
 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

function _getVisibleFocusables(container) {
 if (!container) return [];
 return Array.from(container.querySelectorAll(_FOCUSABLE_SELECTOR)).filter(
  (el) =>
   (el.offsetParent !== null || el.getClientRects().length > 0) &&
   !el.closest('.hidden, [hidden], [aria-hidden="true"]')
 );
}

function _pruneStaleOverlays() {
 for (let i = _overlayStack.length - 1; i >= 0; i--) {
  const entry = _overlayStack[i];
  if (entry.removed || !entry.element || !entry.element.isConnected || entry.element.classList.contains('hidden')) {
   entry.removed = true;
   _overlayStack.splice(i, 1);
  }
 }
}

function _onUnifiedOverlayKeyDown(e) {
 if (e.key === 'Escape') {
  if (activePop) {
   e.preventDefault();
   e.stopImmediatePropagation();
   closePopover({ restoreFocus: true });
   return;
  }
  if (document.querySelector('.kw-ctx-effort-pop')) {
   return;
  }
  _pruneStaleOverlays();
  if (_overlayStack.length > 0) {
   const top = _overlayStack[_overlayStack.length - 1];
   e.preventDefault();
   e.stopImmediatePropagation();
   try {
    top.onClose?.();
   } catch {}
   return;
  }
  return;
 }
 if (e.key === 'Tab') {
  _pruneStaleOverlays();
  for (let i = _overlayStack.length - 1; i >= 0; i--) {
   const entry = _overlayStack[i];
   if (!entry.trapFocus || !entry.element || !entry.element.isConnected || entry.element.classList.contains('hidden')) {
    continue;
   }
   const focusables = _getVisibleFocusables(entry.element);
   if (!focusables.length) {
    e.preventDefault();
    entry.element.focus?.({ preventScroll: true });
    return;
   }
   const first = focusables[0];
   const last = focusables[focusables.length - 1];
   const active = document.activeElement;
   if (e.shiftKey) {
    if (active === first || active === entry.element || !entry.element.contains(active)) {
     e.preventDefault();
     last.focus({ preventScroll: true });
    }
   } else if (active === last || !entry.element.contains(active)) {
    e.preventDefault();
    first.focus({ preventScroll: true });
   }
   return;
  }
 }
}

function _ensureOverlayKeyListener() {
 if (_overlayKeyBound || typeof document === 'undefined') return;
 _overlayKeyBound = true;
 document.addEventListener('keydown', _onUnifiedOverlayKeyDown, true);
 if (typeof window !== 'undefined') {
  window.addEventListener('kw:mobile-back', (ev) => {
   if (activePop) {
    ev.preventDefault?.();
    closePopover({ restoreFocus: false });
   }
  });
  window.addEventListener('popstate', () => {
   if (activePop) {
    closePopover({ restoreFocus: false });
   }
  });
 }
}

export function pushOverlayLayer({
 id = '',
 element = null,
 onClose = null,
 trapFocus = true,
 restoreFocus = true,
 prevFocus = null,
 isModal = false,
} = {}) {
 _ensureOverlayKeyListener();
 if (id) {
  for (let i = _overlayStack.length - 1; i >= 0; i--) {
   if (_overlayStack[i].id === id) _overlayStack.splice(i, 1);
  }
 }
 const capturedPrev =
  prevFocus instanceof HTMLElement
   ? prevFocus
   : document.activeElement instanceof HTMLElement
     ? document.activeElement
     : null;
 const entry = {
  id: id || `ov_${++_modalSeq}`,
  element,
  onClose,
  trapFocus: Boolean(trapFocus),
  restoreFocus: Boolean(restoreFocus),
  prevFocus: capturedPrev,
  isModal: Boolean(isModal),
  removed: false,
 };
 _overlayStack.push(entry);
 return ({ restore = entry.restoreFocus } = {}) => {
  if (entry.removed) return;
  entry.removed = true;
  const idx = _overlayStack.indexOf(entry);
  if (idx >= 0) _overlayStack.splice(idx, 1);
  if (restore && entry.prevFocus && entry.prevFocus.isConnected) {
   try {
    entry.prevFocus.focus({ preventScroll: true });
   } catch {}
  }
 };
}

export function closeTopOverlay() {
 if (activePop) {
  closePopover({ restoreFocus: true });
  return true;
 }
 _pruneStaleOverlays();
 if (_overlayStack.length > 0) {
  const top = _overlayStack[_overlayStack.length - 1];
  try {
   top.onClose?.();
  } catch {}
  return true;
 }
 return false;
}

export function closeAllModals() {
 while (_modalInstances.length > 0) {
  const inst = _modalInstances[_modalInstances.length - 1];
  try {
   inst.close({ restoreFocus: false, skipAnim: true });
  } catch {
   _modalInstances.pop();
  }
 }
 const root = document.getElementById('modalRoot');
 if (root && !root.classList.contains('hidden')) {
  root.className = 'modal-backdrop hidden';
  root.style.cssText = '';
  root.innerHTML = '';
 }
}

export function dismissFloatingPopovers() {
 try {
  closePopover({ restoreFocus: false });
 } catch {}
 if (typeof document === 'undefined') return;
 document.querySelectorAll('.kw-sel-bar, .ldag-sel-floating, .ctx-usage-popover').forEach((el) => el.remove());
 document.querySelectorAll('.kw-note-ac-menu').forEach((el) => el.classList.add('hidden'));
}

export function openModal({
 title,
 bodyHTML,
 footHTML = '',
 width = 920,
 onMount,
 onClose = null,
 onBeforeClose = null,
 originEl = null,
 backdropClass = '',
 boxClass = '',
 hideHeader = false,
 ariaLabel = '',
 closeDurationMs = null,
}) {
 dismissFloatingPopovers();
 _ensureOverlayKeyListener();
 const seq = ++_modalSeq;
 const baseRoot = document.getElementById('modalRoot');
 const useBaseRoot = Boolean(baseRoot && !_modalInstances.some((inst) => inst.isBaseRoot));
 const extraBackdropClasses = String(backdropClass || '').split(/\s+/).filter(Boolean);
 const extraBoxClasses = String(boxClass || '').split(/\s+/).filter(Boolean);
 let host;
 if (useBaseRoot) {
  clearTimeout(_rootFinishTimer);
  _rootFinishTimer = 0;
  host = baseRoot;
  host.className = 'modal-backdrop';
  host.style.cssText = '';
  if (extraBackdropClasses.length) host.classList.add(...extraBackdropClasses);
 } else {
  host = document.createElement('div');
  host.className = `modal-backdrop kw-modal-stack-layer${extraBackdropClasses.length ? ` ${extraBackdropClasses.join(' ')}` : ''}`;
  const depth = _modalInstances.length;
  host.dataset.modalDepth = String(depth);
  const rootCs = getComputedStyle(document.documentElement);
  const zModal = parseInt(rootCs.getPropertyValue('--z-modal'), 10) || 220;
  const zPopover = parseInt(rootCs.getPropertyValue('--z-popover'), 10) || 280;
  host.style.zIndex = String(Math.min(zPopover - 6, zModal + depth * 2));
  (baseRoot?.parentNode || document.body).appendChild(host);
 }
 host.dataset.modalSeq = String(seq);

 const prevFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
 const fromRect = originEl && typeof originEl.getBoundingClientRect === 'function' ? originEl.getBoundingClientRect() : null;
 const reduced = isReducedMotion();
 const safeTitle = String(translateUiString(title) ?? '')
  .replace(/&(?!amp;|lt;|gt;|quot;|#39;)/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;');
 const safeAriaLabel = esc(translateUiString(ariaLabel || title || '对话框'));
 const titleId = useBaseRoot ? 'modalTitleText' : `modalTitleText_${seq}`;
 const closeBtnId = useBaseRoot ? 'modalCloseBtn' : `modalCloseBtn_${seq}`;
 const isMob = (window.innerWidth || 1280) <= 860;
 const boxCls = `modal-box${extraBoxClasses.length ? ` ${extraBoxClasses.join(' ')}` : ''}`;
 const ariaAttr = hideHeader ? `aria-label="${safeAriaLabel}"` : `aria-labelledby="${titleId}"`;
 host.innerHTML = `<div class="${boxCls}" role="dialog" aria-modal="true" ${ariaAttr} tabindex="-1" style="--kw-modal-w:${width}px">
  <div class="kw-mob-sheet-grab" aria-hidden="true"><span></span></div>
  ${
   hideHeader
    ? ''
    : `<div class="modal-head">
   <div id="${titleId}" style="font-weight:600;font-size:15.5px">${safeTitle}</div>
   <button type="button" class="icon-btn modal-close-btn" id="${closeBtnId}" title="${esc(translateUiString('关闭 (Esc)'))}" aria-label="${esc(translateUiString('关闭 (Esc)'))}">
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/></svg>
   </button>
  </div>`
  }
  <div class="modal-body">${bodyHTML}</div>
  ${footHTML ? `<div class="modal-foot">${footHTML}</div>` : ''}
 </div>`;
 const box = host.querySelector('.modal-box');
 if (!isMob && box && fromRect && fromRect.width > 20 && fromRect.height > 20) {
  if (reduced) {
   box.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 120, easing: 'ease-out' });
  } else {
   const toRect = box.getBoundingClientRect();
   const dx = fromRect.left + fromRect.width / 2 - (toRect.left + toRect.width / 2);
   const dy = fromRect.top + fromRect.height / 2 - (toRect.top + toRect.height / 2);
   const sx = Math.max(0.45, Math.min(1.05, fromRect.width / Math.max(1, toRect.width)));
   const sy = Math.max(0.45, Math.min(1.05, fromRect.height / Math.max(1, toRect.height)));
   box.animate(
    [
     { transform: `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`, opacity: 0.72 },
     { transform: 'translate(0, 0) scale(1, 1)', opacity: 1 },
    ],
    { duration: 320, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
   );
  }
 }

 let closing = false;
 let popLayer = null;
 const instance = { seq, isBaseRoot: useBaseRoot, host, close: null };
 const close = ({ restoreFocus = true, skipAnim = false, reason = 'dismiss' } = {}) => {
  if (closing) return;
  closing = true;
  const idx = _modalInstances.indexOf(instance);
  if (idx >= 0) _modalInstances.splice(idx, 1);
  // Pop immediately from LIFO stack so Escape/Tab never target a closing modal; defer focus restore until DOM settles
  const popNow = popLayer;
  popLayer = null;
  popNow?.({ restore: false });
  closePopover();
  const restoreIfNoNewerModal = () => {
   if (!restoreFocus || !prevFocus || !prevFocus.isConnected) return;
   // Do not steal focus if a newer modal opened while FLIP close animation was running
   const newerOpened = _modalInstances.some((inst) => inst.seq > seq);
   if (newerOpened) return;
   try {
    prevFocus.focus({ preventScroll: true });
   } catch {}
  };
  let finished = false;
  let closeTimer = 0;
  const finish = () => {
   if (finished) return;
   finished = true;
   clearTimeout(closeTimer);
   if (useBaseRoot && _rootFinishTimer === closeTimer) _rootFinishTimer = 0;
   try {
    onClose?.({ reason });
   } catch {}
   if (useBaseRoot) {
    if (host.dataset.modalSeq === String(seq)) {
     host.className = 'modal-backdrop hidden';
     host.style.cssText = '';
     host.innerHTML = '';
    }
   } else {
    host.remove();
   }
   restoreIfNoNewerModal();
  };
  if (skipAnim) {
   finish();
  } else {
   let customDur = null;
   try {
    customDur = onBeforeClose?.({ host, box, reason }) ?? null;
   } catch {}
   // 浮层关闭默认走 100ms 干脆纯淡出，允许组件提供自定义收起时长（如搜索舱原位收起）
   host.classList.add('is-closing');
   const isMobClose = !isReducedMotion() && (window.innerWidth || 1280) <= 860;
   const defaultExit = isMobClose
    ? scaledMs(box?.classList.contains('is-mob-dialog') ? 170 : 245)
    : overlayExitMs();
   const hasCustomDur = customDur !== null && customDur !== undefined && Number.isFinite(Number(customDur));
   const hasCloseDur = closeDurationMs !== null && closeDurationMs !== undefined && Number.isFinite(Number(closeDurationMs));
   const resolvedDur = hasCustomDur
    ? Number(customDur)
    : hasCloseDur
      ? Number(closeDurationMs)
      : defaultExit;
   closeTimer = setTimeout(finish, Math.max(80, resolvedDur + 16));
   if (useBaseRoot) _rootFinishTimer = closeTimer;
  }
 };
 instance.close = close;
 _modalInstances.push(instance);
 popLayer = pushOverlayLayer({
  id: `modal_${seq}`,
  element: box || host,
  onClose: () => close({ reason: 'escape' }),
  trapFocus: true,
  restoreFocus: true,
  prevFocus,
  isModal: true,
 });

 const closeBtnEl = host.querySelector('.modal-close-btn');
 if (closeBtnEl) closeBtnEl.onclick = () => close({ reason: 'button' });
 host.onclick = (e) => {
  if (e.target === host) close({ reason: 'backdrop' });
 };
 enhanceSelects(host);
 onMount?.(host, (opts) => close(opts || {}));
 enhanceSelects(host);
 requestAnimationFrame(() => {
  if (!closing && box && box.isConnected && !box.contains(document.activeElement)) {
   box.focus({ preventScroll: true });
  }
 });
 return () => close();
}

/* ==================== 小型傅里叶本轮思考动画 ==================== */
export function mountEpicycleSpinner(canvas) {
 if (!canvas) return;
 const dpr = Math.min(devicePixelRatio || 1, 2);
 canvas.width = 32 * dpr;
 canvas.height = 32 * dpr;
 canvas.style.width = '32px';
 canvas.style.height = '32px';
 const ctx = canvas.getContext('2d');
 ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
 const trail = [];
 const terms = [[7.5, 1], [3.6, -3], [1.8, 5]];

 let rafId = 0;
 let colorAt = 0;
 let ink = '#888';
 let acc = '#9A521E';
 const refreshColors = (now) => {
  if (now - colorAt < 600) return;
  colorAt = now;
  const cs = getComputedStyle(document.documentElement);
  ink = cs.getPropertyValue('--ink-3').trim() || '#888';
  acc = cs.getPropertyValue('--accent').trim() || '#9A521E';
 };
 const cleanup = () => {
  if (rafId) cancelAnimationFrame(rafId);
  rafId = 0;
  io?.disconnect?.();
  document.removeEventListener('visibilitychange', wake);
 };
 const step = (now) => {
  rafId = 0;
  if (!canvas.isConnected) {
   cleanup();
   return;
  }
  if (document.hidden || canvas.offsetParent === null) return;
  refreshColors(now || performance.now());
  const reduced = isReducedMotion();
  ctx.clearRect(0, 0, 32, 32);
  if (reduced) {
   ctx.beginPath();
   ctx.arc(16, 16, 9, 0, Math.PI * 2);
   ctx.strokeStyle = ink;
   ctx.globalAlpha = 0.28;
   ctx.lineWidth = 1.3;
   ctx.stroke();
   ctx.beginPath();
   ctx.arc(16, 16, 9, -Math.PI / 2, Math.PI * 0.45);
   ctx.strokeStyle = acc;
   ctx.globalAlpha = 0.95;
   ctx.lineWidth = 1.7;
   ctx.lineCap = 'round';
   ctx.stroke();
   ctx.globalAlpha = 1;
   return;
  }
  const t = now * 0.0038;
  let x = 16, y = 16;
  for (const [r, f] of terms) {
   ctx.beginPath();
   ctx.arc(x, y, r, 0, Math.PI * 2);
   ctx.strokeStyle = ink;
   ctx.globalAlpha = 0.25;
   ctx.lineWidth = 0.85;
   ctx.stroke();
   x += r * Math.cos(f * t);
   y += r * Math.sin(f * t);
  }
  ctx.globalAlpha = 1;
  trail.unshift([x, y]);
  if (trail.length > 30) trail.pop();
  for (let i = 1; i < trail.length; i++) {
   ctx.beginPath();
   ctx.moveTo(trail[i - 1][0], trail[i - 1][1]);
   ctx.lineTo(trail[i][0], trail[i][1]);
   ctx.strokeStyle = acc;
   ctx.globalAlpha = 1 - i / trail.length;
   ctx.lineWidth = 1.3;
   ctx.stroke();
  }
  ctx.globalAlpha = 1;
  rafId = requestAnimationFrame(step);
 };
 const wake = () => {
  if (!canvas.isConnected) {
   cleanup();
   return;
  }
  if (!rafId && !document.hidden) rafId = requestAnimationFrame(step);
 };
 const io = typeof IntersectionObserver === 'function' ? new IntersectionObserver((entries) => {
  if (entries.some((e) => e.isIntersecting)) wake();
 }) : null;
 io?.observe(canvas);
 document.addEventListener('visibilitychange', wake);
 wake();
}

/* ==================== 首页主视觉：五重对称傅里叶本轮 ==================== */
export function mountHeroEpicycle(canvas) {
 if (!canvas) return;
 const dpr = Math.min(devicePixelRatio || 1, 2);
 const w = 180;
 const h = 160;
 canvas.width = w * dpr;
 canvas.height = h * dpr;
 canvas.style.width = `${w}px`;
 canvas.style.height = `${h}px`;
 const ctx = canvas.getContext('2d');
 ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

 const terms = [[44, 1], [19, -4], [8, 6], [3.5, -9]];
 const cx = w / 2;
 const cy = h / 2;
 const P = (t) => {
  let x = 0;
  let y = 0;
  for (const [r, f] of terms) {
   x += r * Math.cos(f * t);
   y += r * Math.sin(f * t);
  }
  return [x * 0.78, y * 0.78];
 };
 const full = [];
 for (let i = 0; i <= 420; i++) full.push(P((i / 420) * Math.PI * 2));
 const t0 = performance.now();
 let rafId = 0;
 let colorAt = 0;
 let ink = '#151519';
 let acc = '#9A521E';
 const refreshColors = (now) => {
  if (now - colorAt < 600) return;
  colorAt = now;
  const cs = getComputedStyle(document.documentElement);
  ink = cs.getPropertyValue('--ink').trim() || '#151519';
  acc = cs.getPropertyValue('--accent').trim() || '#9A521E';
 };
 const cleanup = () => {
  if (rafId) cancelAnimationFrame(rafId);
  rafId = 0;
  io?.disconnect?.();
  document.removeEventListener('visibilitychange', wake);
 };

 const drawFrame = (now) => {
  rafId = 0;
  if (!canvas.isConnected) {
   cleanup();
   return;
  }
  const reduced = isReducedMotion();
  if (document.hidden || canvas.offsetParent === null) return;

  refreshColors(now || performance.now());
  ctx.clearRect(0, 0, w, h);

  const T = reduced ? 0.8 : ((now - t0) * 0.00042) % (Math.PI * 2);

  ctx.beginPath();
  full.forEach(([x, y], i) => (i ? ctx.lineTo(cx + x, cy + y) : ctx.moveTo(cx + x, cy + y)));
  ctx.strokeStyle = ink;
  ctx.globalAlpha = 0.1;
  ctx.lineWidth = 1;
  ctx.stroke();

  const segs = 90;
  for (let i = 0; i < segs; i++) {
   const a = T - (i / segs) * Math.PI * 1.15;
   const b = T - ((i + 1) / segs) * Math.PI * 1.15;
   const [x1, y1] = P(a);
   const [x2, y2] = P(b);
   ctx.beginPath();
   ctx.moveTo(cx + x1, cy + y1);
   ctx.lineTo(cx + x2, cy + y2);
   ctx.strokeStyle = acc;
   ctx.globalAlpha = (1 - i / segs) * 0.92;
   ctx.lineWidth = 1.6;
   ctx.stroke();
  }

  let x = 0;
  let y = 0;
  for (const [r, f] of terms) {
   const rr = r * 0.78;
   ctx.beginPath();
   ctx.arc(cx + x, cy + y, rr, 0, Math.PI * 2);
   ctx.strokeStyle = ink;
   ctx.globalAlpha = 0.18;
   ctx.lineWidth = 0.9;
   ctx.stroke();
   const nx = x + rr * Math.cos(f * T);
   const ny = y + rr * Math.sin(f * T);
   ctx.beginPath();
   ctx.moveTo(cx + x, cy + y);
   ctx.lineTo(cx + nx, cy + ny);
   ctx.globalAlpha = 0.55;
   ctx.stroke();
   x = nx;
   y = ny;
  }

  ctx.globalAlpha = 1;
  ctx.beginPath();
  ctx.arc(cx + x, cy + y, 3, 0, Math.PI * 2);
  ctx.fillStyle = acc;
  ctx.fill();

  if (!reduced) rafId = requestAnimationFrame(drawFrame);
 };
 const wake = () => {
  if (!canvas.isConnected) {
   cleanup();
   return;
  }
  if (!rafId && !document.hidden) rafId = requestAnimationFrame(drawFrame);
 };
 const io = typeof IntersectionObserver === 'function' ? new IntersectionObserver((entries) => {
  if (entries.some((e) => e.isIntersecting)) wake();
 }) : null;
 io?.observe(canvas);
 document.addEventListener('visibilitychange', wake);
 wake();
}

/* ==================== 手机端 / 设备互联配置弹窗（零 IP 明文回显，保护本地网络隐私） ==================== */
export function openServerConfigModal(onConnected) {
 const hasBound = Boolean(getApiBase());
 const isMob = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
 openModal({
  title: isMob ? '设备连接与直连模型' : '连接手机与本机服务',
  width: 440,
  backdropClass: 'is-mob-dialog-backdrop',
  boxClass: 'is-mob-dialog',
  bodyHTML: `
   <div style="display:grid;gap:11px">
    <div class="tiny" style="line-height:1.6;color:var(--ink-2)">
     ${
      isMob
       ? '手机配好模型即可独立对话；同一 Wi-Fi 下可配对电脑双向同步笔记与题库。'
       : '电脑自带本地笔记库与代码环境；点击「去配对手机设备」即可生成二维码双向同步。'
     }
    </div>
    <div style="display:grid;gap:7px">
     ${
      isMob
       ? `<button type="button" class="btn primary" id="btnScanQrSrvModal" style="width:100%;justify-content:center">扫电脑二维码配对</button>`
       : ''
     }
     <div style="display:grid;grid-template-columns:1fr 1fr;gap:7px">
      <button type="button" class="btn ${isMob ? '' : 'primary'}" id="btnAutoDiscoverSrv" style="width:100%;justify-content:center">${isMob ? '同一 Wi-Fi 找电脑' : '检测局域网通道'}</button>
      <button type="button" class="btn" id="btnGotoMobileModels" style="width:100%;justify-content:center">${isMob ? '配手机直连模型' : '配置模型密钥'}</button>
     </div>
    </div>
    <div>
     <div class="tiny" style="margin-bottom:4px;color:var(--ink-3)">${isMob ? '手动粘贴配对码（选填）' : '自定义远程服务地址（留空使用本机）'}</div>
     <input class="input mono" id="srvBaseInp" value="" placeholder="${
      isMob
       ? hasBound
         ? '已连电脑，粘贴新配对码可切换设备'
         : '粘贴电脑上的 KWPAIR 配对码'
       : hasBound
         ? '清空保存即可恢复本机默认服务'
         : '默认直连本机后台，无需填写'
     }">
    </div>
    ${
     hasBound
      ? `<div><button type="button" class="btn sm ghost danger" id="btnUnbindLanSrv">${isMob ? '断开电脑，仅用手机独立模式' : '清除自定义地址，恢复本机默认'}</button></div>`
      : ''
    }
    <div style="padding:8px 10px;border-radius:9px;background:var(--bg-subtle);border:1px solid var(--line)" id="srvHealthBox">
     <span class="tiny">${
      isMob
       ? hasBound
         ? '当前状态：已连接电脑'
         : '当前状态：手机独立模式'
       : hasBound
         ? '当前状态：使用自定义服务地址'
         : '当前状态：本机服务运行中'
     }</span>
    </div>
   </div>
  `,
  footHTML: `
   <button type="button" class="btn ghost" id="btnOpenSyncTab">${isMob ? '同步面板' : '去配对手机设备'}</button>
   <div style="display:inline-flex;gap:6px;margin-left:auto">
    <button type="button" class="btn" id="btnTestSrv">${isMob ? '测试连接' : '检测服务'}</button>
    <button type="button" class="btn primary" id="btnSaveSrv">${isMob ? '保存' : '保存设置'}</button>
   </div>
  `,
  onMount: (mRoot, close) => {
   const inp = mRoot.querySelector('#srvBaseInp');
   const box = mRoot.querySelector('#srvHealthBox');
   mRoot.querySelector('#btnScanQrSrvModal')?.addEventListener('click', async () => {
    try {
     const { openQrScannerModal } = await import('./qr_scanner.js?v=84');
     close();
     openQrScannerModal({
      onScanned: async (code) => {
       try {
        const { connectAndSyncLan } = await import('./sync_manager.js?v=84');
        toast('已识别配对二维码，正在连接电脑…', '◎');
        const res = await connectAndSyncLan(code);
        const c = res?.counts || {};
        toast(`扫码连上电脑了！同步 ${c.notes ?? 0} 篇笔记 · ${c.kb_docs ?? 0} 份资料`, '✓', 3800);
        onConnected?.();
       } catch (err) {
        toast(err?.message || '扫码没连上，看看手机和电脑是不是连着同一个 Wi-Fi 再试', '✕', 4500);
       }
      },
      onFallbackManual: () => openServerConfigModal(onConnected),
     });
    } catch {
     toast('无法打开扫码器', '✕');
    }
   });
   mRoot.querySelector('#btnOpenSyncTab')?.addEventListener('click', () => {
    close();
    window.KWApp?.switchView('studio', 'sync');
   });
   mRoot.querySelector('#btnGotoMobileModels')?.addEventListener('click', () => {
    close();
    window.KWApp?.switchView('studio', 'models');
   });
   mRoot.querySelector('#btnUnbindLanSrv')?.addEventListener('click', () => {
    setApiBase('');
    toast(isMob ? '已断开电脑，切回手机独立使用' : '已恢复使用这台电脑的默认本地服务', '✓');
    close();
    onConnected?.();
   });
   mRoot.querySelector('#btnAutoDiscoverSrv')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    if (isNativeMobileShell()) {
     try {
      const { autoDiscoverAndSyncLan } = await import('./sync_manager.js?v=84');
      const res = await autoDiscoverAndSyncLan({
       onProgress: (msg) => {
        box.innerHTML = `<span class="tiny">${esc(msg)}</span>`;
       },
      });
      setApiBase('');
      box.innerHTML = `<span style="color:var(--ok)">已连上电脑 ${esc(res?.serverName || '知络电脑')} 并完成同步</span>`;
      toast(`连上电脑 ${res?.serverName || ''} 了`, '✓');
      close();
      onConnected?.();
     } catch (err) {
      box.innerHTML = `<span style="color:var(--err)">${esc(err?.message || '没找到电脑。看看手机和电脑是不是连着同一个 Wi-Fi，或者先在手机上直连大模型。')}</span>`;
     } finally {
      btn.disabled = false;
     }
     return;
    }
    const hit = await discoverLanBackend({
     onProgress: (msg) => {
      box.innerHTML = `<span class="tiny">${esc(msg)}</span>`;
     },
    });
    btn.disabled = false;
    if (hit && hit.ok) {
     setApiBase(hit.url);
     box.innerHTML = `<span style="color:var(--ok)">${isMob ? `已连上电脑 ${esc(hit.serverName || '知络电脑')}` : `本机局域网配对通道正常（${esc(hit.serverName || '知络电脑端')}）`} · 延迟 ${hit.latencyMs} ms</span>`;
     toast(isMob ? `连上电脑 ${hit.serverName || ''} 了` : `本机无线配对通道就绪 ${hit.serverName || ''}`, '✓');
     close();
     onConnected?.();
    } else {
     box.innerHTML = `<span style="color:var(--err)">${
      isMob
       ? '没找到电脑。看看手机和电脑是不是连着同一个 Wi-Fi、有没有开拦局域网的代理，或者先在手机上直连大模型。'
       : '暂时没检测到局域网配对通道，看看本机后台有没有运行、防火墙有没有拦住局域网访问。'
     }</span>`;
    }
   });
   const resolveInputTarget = () => {
    const raw = (inp.value || '').trim();
    if (!raw) return getApiBase();
    if (/^KWPAIR-/i.test(raw)) {
     try {
      let b64 = raw.slice(7).replace(/-/g, '+').replace(/_/g, '/');
      while (b64.length % 4) b64 += '=';
      const decoded = JSON.parse(decodeURIComponent(escape(atob(b64))));
      if (decoded?.u) return decoded.u;
     } catch {}
    }
    return raw;
   };
   const runTest = async () => {
    const target = resolveInputTarget();
    box.innerHTML = `<span class="tiny">${isMob ? '正在看能不能连上电脑…' : '正在检测本机后台服务状态…'}</span>`;
    const res = await testBackendHealth(target);
    if (res.ok) {
     box.innerHTML = `<span style="color:var(--ok)">${isMob ? '已连接电脑' : '本机后台服务运行正常'} · v${esc(res.version)} · 延迟 ${res.latencyMs} ms</span>`;
    } else {
     box.innerHTML = `<span style="color:var(--err)">${isMob ? '暂未连上电脑' : '本机服务暂未响应'}：${esc(res.error || (isMob ? '电脑没响应' : '服务不可达'))}</span>`;
    }
    return { res, target };
   };
   mRoot.querySelector('#btnTestSrv').onclick = runTest;
   mRoot.querySelector('#btnSaveSrv').onclick = async () => {
    const rawCode = (inp.value || '').trim();
    if (isNativeMobileShell() && /^KWPAIR-/i.test(rawCode)) {
     try {
      const { connectAndSyncLan } = await import('./sync_manager.js?v=84');
      box.innerHTML = `<span class="tiny">正在通过配对码连接电脑并同步…</span>`;
      const res = await connectAndSyncLan(rawCode);
      setApiBase('');
      const c = res?.counts || {};
      toast(`已连好电脑！同步 ${c.notes ?? 0} 篇笔记 · ${c.kb_docs ?? 0} 份资料`, '✓', 3600);
      close();
      onConnected?.();
     } catch (e) {
      box.innerHTML = `<span style="color:var(--err)">${esc(e?.message || '配对连接失败')}</span>`;
     }
     return;
    }
    const target = resolveInputTarget();
    if (isNativeMobileShell() && target) {
     const { res } = await runTest();
     if (!res.ok) return;
     setApiBase('');
     toast('电脑局域网通道可达；请用上方扫码或配对码完成受信任同步', '✓', 3600);
     close();
     onConnected?.();
     return;
    }
    try {
     setApiBase(target);
    } catch (e) {
     box.innerHTML = `<span style="color:var(--err)">${esc(e.message)}</span>`;
     return;
    }
    const { res } = await runTest();
    if (res.ok || !target) {
     toast(
      isMob
       ? target
         ? '已连好这台电脑'
         : '已切回手机独立使用'
       : target
         ? '已保存自定义服务地址'
         : '已恢复本机默认服务',
      '✓'
     );
     close();
     onConnected?.();
    }
   };
  },
 });
}

/* ==================== 触控友好自定义 HSV 调色盘弹窗（双端共用，彻底替代原生取色器） ==================== */
function _hexToHsv(raw) {
 const h6 = String(raw || '#9A521E').replace(/^#/, '');
 const full = h6.length === 3 ? h6.split('').map((c) => c + c).join('') : h6.padEnd(6, '0').slice(0, 6);
 const r = (parseInt(full.slice(0, 2), 16) || 0) / 255;
 const g = (parseInt(full.slice(2, 4), 16) || 0) / 255;
 const b = (parseInt(full.slice(4, 6), 16) || 0) / 255;
 const max = Math.max(r, g, b);
 const min = Math.min(r, g, b);
 const d = max - min;
 let h = 0;
 if (d !== 0) {
  if (max === r) h = ((g - b) / d + (g < b ? 6 : 0)) * 60;
  else if (max === g) h = ((b - r) / d + 2) * 60;
  else h = ((r - g) / d + 4) * 60;
 }
 const s = max === 0 ? 0 : (d / max) * 100;
 const v = max * 100;
 return { h, s, v };
}

function _hsvToHex(h, s, v) {
 const H = ((Number(h) % 360) + 360) % 360;
 const S = Math.max(0, Math.min(100, Number(s))) / 100;
 const V = Math.max(0, Math.min(100, Number(v))) / 100;
 const c = V * S;
 const x = c * (1 - Math.abs(((H / 60) % 2) - 1));
 const m = V - c;
 let r = 0, g = 0, b = 0;
 if (H < 60) [r, g, b] = [c, x, 0];
 else if (H < 120) [r, g, b] = [x, c, 0];
 else if (H < 180) [r, g, b] = [0, c, x];
 else if (H < 240) [r, g, b] = [0, x, c];
 else if (H < 300) [r, g, b] = [x, 0, c];
 else [r, g, b] = [c, 0, x];
 const to2 = (n) => Math.max(0, Math.min(255, Math.round((n + m) * 255))).toString(16).padStart(2, '0').toUpperCase();
 return `#${to2(r)}${to2(g)}${to2(b)}`;
}

export function pickContrastInkForHex(rawHex) {
 const h = String(rawHex || '').replace('#', '').trim();
 const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h.padEnd(6, '0').slice(0, 6);
 const r = parseInt(full.slice(0, 2), 16) || 0;
 const g = parseInt(full.slice(2, 4), 16) || 0;
 const b = parseInt(full.slice(4, 6), 16) || 0;
 const lin = (c) => {
  const s = c / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
 };
 const lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
 return lum > 0.179 ? '#0B0E17' : '#FFFFFF';
}

export function openHsvColorPickerModal({
 initialHex = '#9A521E',
 onLiveChange = null,
 onConfirm = null,
 onCancel = null,
} = {}) {
 const isEn = getUiLang() === 'en';
 const quickColors = ['#9A521E', '#B86A28', '#3B52A4', '#186980', '#1F6E54', '#4F7742', '#6B469B', '#A83E4B', '#8C4A3B', '#33302C'];
 const normInitHex = /^#[0-9a-fA-F]{6}$/.test(String(initialHex || '').trim())
  ? String(initialHex).trim().toUpperCase()
  : '#9A521E';
 let hsv = _hexToHsv(normInitHex);
 let curHex = normInitHex;
 let committed = false;

 openModal({
  title: isEn ? 'Custom Accent Color (HSV Palette)' : '自定义强调色（HSV 调色盘）',
  width: 420,
  onClose: () => {
   if (!committed) onCancel?.();
  },
  bodyHTML: `
   <div class="kw-cp-wrap" id="kwColorPickerWrap" data-hsv-picker="1">
    <div class="kw-cp-preview-card">
     <div class="kw-cp-swatch-box" id="kwCpSwatch" style="background:${curHex}"></div>
     <div class="kw-cp-preview-meta">
      <div class="kw-cp-preview-label">${isEn ? 'Live Preview' : '当前实时预览'} <span class="mono" id="kwCpSvCoords">S ${Math.round(hsv.s)}% · V ${Math.round(hsv.v)}%</span></div>
      <div class="kw-cp-hex-row">
       <input class="input mono kw-cp-hex-inp" id="kwCpHexInp" value="${curHex}" maxlength="7" spellcheck="false" aria-label="${isEn ? 'Hex color value' : '十六进制色值'}">
       <span class="kw-cp-sample-pill" id="kwCpSamplePill" style="background:${curHex};color:${pickContrastInkForHex(curHex)}">${isEn ? 'Accent Sample' : '主色示例'}</span>
      </div>
     </div>
    </div>

    <div class="kw-cp-sv-pad" id="kwCpSvPad" role="slider" tabindex="0" aria-label="${isEn ? 'Saturation and Value 2D palette' : '饱和度与明度二维色盘'}" aria-valuetext="S ${Math.round(hsv.s)}% · V ${Math.round(hsv.v)}%">
     <span class="kw-cp-sv-thumb" id="kwCpSvThumb" aria-hidden="true"></span>
    </div>

    <div class="kw-cp-sliders">
     <label class="kw-cp-slider-row">
      <div class="kw-cp-slider-head"><span>${isEn ? 'Hue' : '色相 (Hue)'}</span><span class="mono" id="kwCpHueVal">${Math.round(hsv.h)}°</span></div>
      <input type="range" class="kw-cp-range kw-cp-range-hue" id="kwCpHue" min="0" max="360" value="${Math.round(hsv.h)}" aria-label="${isEn ? 'Hue slider' : '色相滑条'}">
     </label>
    </div>

    <div>
     <div class="tiny" style="margin-bottom:6px">${isEn ? 'Mineral-Ink Presets' : '矿物墨色快捷预设'}</div>
     <div class="kw-cp-quick-grid" id="kwCpQuickGrid">
      ${quickColors
       .map(
        (c) => `<button type="button" class="kw-cp-quick-dot ${c === curHex ? 'on' : ''}" data-cp-hex="${c}" style="background:${c}" aria-label="${isEn ? `Select color ${c}` : `选择颜色 ${c}`}"></button>`
       )
       .join('')}
     </div>
    </div>
   </div>
  `,
  footHTML: `
   <button type="button" class="btn ghost kw-cp-action-btn" id="kwCpCancelBtn">${isEn ? 'Cancel' : '取消'}</button>
   <button type="button" class="btn primary kw-cp-action-btn" id="kwCpConfirmBtn">${isEn ? 'Apply' : '应用'}</button>
  `,
  onMount: (mRoot, close) => {
   const sw = mRoot.querySelector('#kwCpSwatch');
   const pill = mRoot.querySelector('#kwCpSamplePill');
   const hexInp = mRoot.querySelector('#kwCpHexInp');
   const svPad = mRoot.querySelector('#kwCpSvPad');
   const svThumb = mRoot.querySelector('#kwCpSvThumb');
   const svCoords = mRoot.querySelector('#kwCpSvCoords');
   const hueEl = mRoot.querySelector('#kwCpHue');
   const hueVal = mRoot.querySelector('#kwCpHueVal');

   const syncUI = ({ fromHex = false, notifyLive = false, exactHex = null } = {}) => {
    curHex = exactHex && /^#[0-9A-Fa-f]{6}$/.test(exactHex) ? exactHex.toUpperCase() : _hsvToHex(hsv.h, hsv.s, hsv.v);
    const dispH = Math.round(hsv.h);
    const dispS = Math.round(hsv.s);
    const dispV = Math.round(hsv.v);
    sw.style.background = curHex;
    pill.style.background = curHex;
    pill.style.color = pickContrastInkForHex(curHex);
    if (!fromHex) hexInp.value = curHex;
    hueEl.value = String(dispH);
    hueVal.textContent = `${dispH}°`;
    if (svCoords) svCoords.textContent = `S ${dispS}% · V ${dispV}%`;
    if (svPad) {
     svPad.style.setProperty('--kw-cp-hue', String(hsv.h));
     svPad.setAttribute('aria-valuetext', `饱和度 ${dispS}%，明度 ${dispV}%`);
    }
    if (svThumb) {
     svThumb.style.left = `${hsv.s}%`;
     svThumb.style.top = `${100 - hsv.v}%`;
     svThumb.style.background = curHex;
    }
    mRoot.style.setProperty('--kw-cp-cur', curHex);
    mRoot.querySelectorAll('.kw-cp-quick-dot').forEach((d) => d.classList.toggle('on', d.dataset.cpHex === curHex));
    if (notifyLive) onLiveChange?.(curHex);
   };

   const updateSvFromClient = (clientX, clientY) => {
    const r = svPad.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const nx = Math.max(0, Math.min(1, (clientX - r.left) / r.width));
    const ny = Math.max(0, Math.min(1, (clientY - r.top) / r.height));
    hsv.s = Math.round(nx * 100);
    hsv.v = Math.round((1 - ny) * 100);
    syncUI({ notifyLive: true });
   };

   let draggingSv = false;
   svPad?.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    draggingSv = true;
    svPad.setPointerCapture?.(e.pointerId);
    updateSvFromClient(e.clientX, e.clientY);
   });
   svPad?.addEventListener('pointermove', (e) => {
    if (!draggingSv) return;
    updateSvFromClient(e.clientX, e.clientY);
   });
   const endSvDrag = (e) => {
    if (!draggingSv) return;
    draggingSv = false;
    try { svPad?.releasePointerCapture?.(e.pointerId); } catch {}
   };
   svPad?.addEventListener('pointerup', endSvDrag);
   svPad?.addEventListener('pointercancel', endSvDrag);
   svPad?.addEventListener('keydown', (e) => {
    const step = e.shiftKey ? 10 : 3;
    if (e.key === 'ArrowRight') hsv.s = Math.min(100, hsv.s + step);
    else if (e.key === 'ArrowLeft') hsv.s = Math.max(0, hsv.s - step);
    else if (e.key === 'ArrowUp') hsv.v = Math.min(100, hsv.v + step);
    else if (e.key === 'ArrowDown') hsv.v = Math.max(0, hsv.v - step);
    else return;
    e.preventDefault();
    syncUI({ notifyLive: true });
   });

   hueEl.addEventListener('input', () => {
    hsv.h = Number(hueEl.value);
    syncUI({ notifyLive: true });
   });
   hexInp.addEventListener('input', () => {
    const v = hexInp.value.trim().toUpperCase();
    if (/^#[0-9A-F]{6}$/.test(v)) {
     hsv = _hexToHsv(v);
     syncUI({ fromHex: true, notifyLive: true, exactHex: v });
    }
   });
   mRoot.querySelector('#kwCpQuickGrid')?.addEventListener('click', (ev) => {
    const dot = ev.target.closest('[data-cp-hex]');
    if (!dot) return;
    const exact = String(dot.dataset.cpHex || '').trim().toUpperCase();
    hsv = _hexToHsv(exact);
    syncUI({ notifyLive: true, exactHex: exact });
   });
   mRoot.querySelector('#kwCpCancelBtn')?.addEventListener('click', close);
   mRoot.querySelector('#kwCpConfirmBtn')?.addEventListener('click', () => {
    committed = true;
    onConfirm?.(curHex);
    close();
   });
   syncUI({ notifyLive: false, exactHex: normInitHex });
  },
 });
}

/* ==================== 流动滑块分段器与下划线页签游标（跨重绘连续追踪上一次坐标） ==================== */
const _SEG_PREV_RECTS = new Map();
const _UTAB_PREV_RECTS = new Map();

export function animateTabStageSwap(stageEl, dir = 0) {
 if (!stageEl || isReducedMotion() || typeof stageEl.animate !== 'function') return;
 const dx = dir === 0 ? 0 : Math.sign(dir) * 16;
 const dy = dir === 0 ? 6 : 0;
 try { stageEl._kwTabSwapAnim?.cancel?.(); } catch {}
 const anim = stageEl.animate(
  [
   { opacity: 0, transform: `translate3d(${dx}px, ${dy}px, 0)` },
   { opacity: 1, transform: 'translate3d(0, 0, 0)' },
  ],
  { duration: scaledMs(200), easing: 'cubic-bezier(0.16, 1, 0.3, 1)' }
 );
 stageEl._kwTabSwapAnim = anim;
 anim.onfinish = () => {
  if (stageEl._kwTabSwapAnim === anim) stageEl._kwTabSwapAnim = null;
 };
}

export function attachFluidUnderlineTabs(tabBarEl, { itemSelector = 'button', activeClass = 'on', memoryKey = '' } = {}) {
 if (!tabBarEl) return;
 const key = memoryKey || tabBarEl.dataset.fluidKey || tabBarEl.id || '';
 if (tabBarEl.dataset.kwFluidUtab === '1') {
  tabBarEl._kwSyncUtab?.(true);
  return;
 }
 tabBarEl.dataset.kwFluidUtab = '1';
 tabBarEl.classList.add('has-fluid-underline');
 const bar = document.createElement('span');
 bar.className = 'kw-utab-glide';
 bar.setAttribute('aria-hidden', 'true');
 tabBarEl.appendChild(bar);

 let hydrated = false;
 let lastBarW = 0;
 let wasHidden = true;

 const readActiveRect = () => {
  const barW = tabBarEl.offsetWidth || 0;
  if (!barW) return null;
  const active = tabBarEl.querySelector(`${itemSelector}.${activeClass}`) || tabBarEl.querySelector(itemSelector);
  if (!active || !active.offsetWidth) return null;
  return { left: active.offsetLeft, width: active.offsetWidth, barW };
 };

 const applyRect = (r, animate = true) => {
  if (!r) {
   bar.style.opacity = '0';
   wasHidden = true;
   return;
  }
  const shouldAnimate = animate && !wasHidden && !isReducedMotion();
  wasHidden = false;
  if (!shouldAnimate) {
   bar.style.transition = 'none';
   bar.style.opacity = '1';
   bar.style.width = `${r.width}px`;
   bar.style.transform = `translate3d(${r.left}px, 0, 0)`;
   void bar.offsetWidth;
   bar.style.transition = '';
   return;
  }
  bar.style.transition = '';
  bar.style.opacity = '1';
  bar.style.width = `${r.width}px`;
  bar.style.transform = `translate3d(${r.left}px, 0, 0)`;
 };

 const sync = (animate = true) => {
  const cur = readActiveRect();
  if (!cur) {
   bar.style.opacity = '0';
   wasHidden = true;
   return;
  }
  applyRect(cur, animate);
  if (key) _UTAB_PREV_RECTS.set(key, cur);
 };

 tabBarEl._kwSyncUtab = sync;
 requestAnimationFrame(() => {
  if (!tabBarEl.isConnected) return;
  const cur = readActiveRect();
  lastBarW = tabBarEl.offsetWidth || 0;
  if (!cur) {
   hydrated = true;
   return;
  }
  const prev = key ? _UTAB_PREV_RECTS.get(key) : null;
  const sameWidth = Boolean(prev && prev.barW && Math.abs(prev.barW - cur.barW) <= 2);
  if (prev && sameWidth && !isReducedMotion() && (Math.abs(prev.left - cur.left) > 1 || Math.abs(prev.width - cur.width) > 1)) {
   applyRect(prev, false);
   requestAnimationFrame(() => {
    hydrated = true;
    if (!tabBarEl.isConnected) return;
    const latest = readActiveRect() || cur;
    applyRect(latest, true);
    if (key) _UTAB_PREV_RECTS.set(key, latest);
   });
  } else {
   applyRect(cur, false);
   if (key) _UTAB_PREV_RECTS.set(key, cur);
   hydrated = true;
  }
 });
 tabBarEl.addEventListener('click', () => requestAnimationFrame(() => sync(true)));
 if (typeof ResizeObserver !== 'undefined') {
  tabBarEl._kwUtabRo?.disconnect?.();
  const ro = new ResizeObserver(() => {
   if (!tabBarEl.isConnected) {
    ro.disconnect();
    if (tabBarEl._kwUtabRo === ro) tabBarEl._kwUtabRo = null;
    return;
   }
   if (!hydrated) return;
   const nextW = tabBarEl.offsetWidth || 0;
   if (Math.abs(nextW - lastBarW) < 1) return;
   lastBarW = nextW;
   sync(false);
  });
  tabBarEl._kwUtabRo = ro;
  ro.observe(tabBarEl);
 }
}

export function attachFluidSegSlider(segEl, { itemSelector = 'button', activeClass = 'on' } = {}) {
 const key = segEl?.dataset?.fluidKey || segEl?.id || '';
 if (!segEl || segEl.dataset.kwFluidSeg === '1') {
  segEl?._kwSyncGlide?.(true);
  return;
 }
 segEl.dataset.kwFluidSeg = '1';
 segEl.classList.add('has-fluid-glide');
 const glide = document.createElement('span');
 glide.className = 'kw-seg-glide';
 glide.setAttribute('aria-hidden', 'true');
 segEl.prepend(glide);

 let hydrated = false;
 let lastSegW = 0;
 let wasHidden = true;

 const readActiveRect = () => {
  const segW = segEl.offsetWidth || 0;
  if (!segW) return null;
  const active = segEl.querySelector(`${itemSelector}.${activeClass}`) || segEl.querySelector(itemSelector);
  if (!active || !active.offsetWidth) return null;
  return { left: active.offsetLeft, top: active.offsetTop, width: active.offsetWidth, height: active.offsetHeight, segW };
 };

 const applyRect = (r, animate = true) => {
  if (!r) {
   glide.style.opacity = '0';
   wasHidden = true;
   return;
  }
  const shouldAnimate = animate && !wasHidden && !isReducedMotion();
  wasHidden = false;
  if (!shouldAnimate) {
   glide.style.transition = 'none';
   glide.style.opacity = '1';
   glide.style.width = `${r.width}px`;
   glide.style.height = `${r.height}px`;
   glide.style.transform = `translate3d(${r.left}px, ${r.top}px, 0)`;
   void glide.offsetWidth;
   glide.style.transition = '';
   return;
  }
  glide.style.transition = '';
  glide.style.opacity = '1';
  glide.style.width = `${r.width}px`;
  glide.style.height = `${r.height}px`;
  glide.style.transform = `translate3d(${r.left}px, ${r.top}px, 0)`;
 };

 const sync = (animate = true) => {
  const cur = readActiveRect();
  if (!cur) {
   glide.style.opacity = '0';
   wasHidden = true;
   return;
  }
  applyRect(cur, animate);
  if (key) _SEG_PREV_RECTS.set(key, cur);
 };
 segEl._kwSyncGlide = sync;
 requestAnimationFrame(() => {
  if (!segEl.isConnected) return;
  const cur = readActiveRect();
  lastSegW = segEl.offsetWidth || 0;
  if (!cur) {
   hydrated = true;
   return;
  }
  const prev = key ? _SEG_PREV_RECTS.get(key) : null;
  const sameWidth = Boolean(prev && prev.segW && Math.abs(prev.segW - cur.segW) <= 2);
  if (prev && sameWidth && !isReducedMotion() && (Math.abs(prev.left - cur.left) > 1 || Math.abs(prev.width - cur.width) > 1)) {
   applyRect(prev, false);
   requestAnimationFrame(() => {
    hydrated = true;
    if (!segEl.isConnected) return;
    const latest = readActiveRect() || cur;
    applyRect(latest, true);
    if (key) _SEG_PREV_RECTS.set(key, latest);
   });
  } else {
   applyRect(cur, false);
   if (key) _SEG_PREV_RECTS.set(key, cur);
   hydrated = true;
  }
 });
 segEl.addEventListener('click', () => requestAnimationFrame(() => sync(true)));
 if (typeof MutationObserver !== 'undefined') {
  segEl._kwSegMo?.disconnect?.();
  const cmo = new MutationObserver(() => {
   if (!segEl.isConnected) {
    cmo.disconnect();
    if (segEl._kwSegMo === cmo) segEl._kwSegMo = null;
    return;
   }
   requestAnimationFrame(() => sync(true));
  });
  segEl._kwSegMo = cmo;
  cmo.observe(segEl, { attributes: true, attributeFilter: ['class'], subtree: true });
 }
 if (typeof ResizeObserver !== 'undefined') {
  segEl._kwSegRo?.disconnect?.();
  const ro = new ResizeObserver(() => {
   if (!segEl.isConnected) {
    ro.disconnect();
    if (segEl._kwSegRo === ro) segEl._kwSegRo = null;
    return;
   }
   if (!hydrated) return;
   const nextW = segEl.offsetWidth || 0;
   if (Math.abs(nextW - lastSegW) < 1) return;
   lastSegW = nextW;
   sync(false);
  });
  segEl._kwSegRo = ro;
  ro.observe(segEl);
 }
}

export function syncAllFluidSegs(root = document) {
 if (!root || typeof root.querySelectorAll !== 'function') return;
 root.querySelectorAll('.seg:not([data-kw-fluid-seg="1"]):not(.kw-no-glide)').forEach((el) => {
  if (el.querySelectorAll(':scope > button').length >= 2) {
   attachFluidSegSlider(el);
  }
 });
 root.querySelectorAll('.kw-tri-seg:not([data-kw-fluid-seg="1"]):not(.kw-no-glide)').forEach((el) => {
  if (el.querySelectorAll(':scope > button.kw-tri-stop').length >= 2) {
   attachFluidSegSlider(el, { itemSelector: 'button.kw-tri-stop', activeClass: 'on' });
  }
 });
}

/* ==================== 统一范围滑块进度轨道同步 (--range-pct) ==================== */
export function syncRangeTrack(el) {
 if (!el || el.tagName !== 'INPUT' || el.type !== 'range' || el.classList.contains('kw-cp-range')) return;
 const min = Number(el.min === '' ? 0 : el.min);
 const max = Number(el.max === '' ? 100 : el.max);
 const val = Number(el.value);
 const span = max - min;
 const pct = span > 0 && Number.isFinite(val) ? Math.max(0, Math.min(100, ((val - min) / span) * 100)) : 0;
 el.style.setProperty('--range-pct', `${pct.toFixed(2)}%`);
}

export function syncAllRangeTracks(root = document) {
 if (!root || typeof root.querySelectorAll !== 'function') return;
 root.querySelectorAll('input[type="range"]:not(.kw-cp-range)').forEach((el) => syncRangeTrack(el));
}

/* ==================== 全局轻量按压涟漪定位 & 滑块轨道自动同步 ==================== */
if (typeof document !== 'undefined') {
 document.addEventListener(
  'pointerdown',
  (e) => {
   const target = e.target?.closest?.(
    '.starter-card, .st-idx-row, .st-idx-profile-card, .model-row-card, .plugin-card, .quiz-opt, .btn, .pill-select, .daily-expandable, .palette-swatch-btn, .emblem-tile, .sess-item, .nav-btn, .vsc-io-flow-btn, .direct-preset-pill, .guide-style-tile'
   );
   if (!target) return;
   const r = target.getBoundingClientRect();
   if (r.width > 0 && r.height > 0) {
    target.style.setProperty('--tap-x', `${Math.round(e.clientX - r.left)}px`);
    target.style.setProperty('--tap-y', `${Math.round(e.clientY - r.top)}px`);
   }
  },
  { passive: true }
 );

 const _onRangeEvent = (e) => {
  const t = e.target;
  if (t && t.tagName === 'INPUT' && t.type === 'range') syncRangeTrack(t);
 };
 document.addEventListener('input', _onRangeEvent, true);
 document.addEventListener('change', _onRangeEvent, true);

 let _rangeSyncRaf = 0;
 const _pendingSyncRoots = new Set();
 const _syncSubtree = (root) => {
  if (!(root instanceof Element) || !root.isConnected) return;
  if (root.tagName === 'INPUT' && root.type === 'range') syncRangeTrack(root);
  if (root.matches('.seg:not([data-kw-fluid-seg="1"]):not(.kw-no-glide)') && root.querySelectorAll(':scope > button').length >= 2) {
   attachFluidSegSlider(root);
  }
  if (root.matches('.kw-tri-seg:not([data-kw-fluid-seg="1"]):not(.kw-no-glide)') && root.querySelectorAll(':scope > button.kw-tri-stop').length >= 2) {
   attachFluidSegSlider(root, { itemSelector: 'button.kw-tri-stop', activeClass: 'on' });
  }
  syncAllRangeTracks(root);
  syncAllFluidSegs(root);
 };
 const _scheduleRangeSync = () => {
  if (_rangeSyncRaf) return;
  _rangeSyncRaf = requestAnimationFrame(() => {
   _rangeSyncRaf = 0;
   const roots = Array.from(_pendingSyncRoots);
   _pendingSyncRoots.clear();
   for (const r of roots) _syncSubtree(r);
  });
 };
 if (typeof MutationObserver !== 'undefined') {
  const _startObs = () => {
   if (!document.body) return;
   syncAllRangeTracks(document);
   syncAllFluidSegs(document);
   const mo = new MutationObserver((records) => {
    let added = false;
    for (const rec of records) {
     if (!rec.addedNodes || !rec.addedNodes.length) continue;
     for (const n of rec.addedNodes) {
      if (n.nodeType === 1) {
       _pendingSyncRoots.add(n);
       added = true;
      }
     }
    }
    if (added) _scheduleRangeSync();
   });
   mo.observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === 'loading') {
   document.addEventListener('DOMContentLoaded', _startObs, { once: true });
  } else {
   _startObs();
  }
 }
}

/**
 * 显式受检的控制器面板方法组合器：替代裸原型循环，自动记录已挂载面板并拦截方法名碰撞。
 */
export function composeControllerMethods(targetProto, PanelClass, panelName = '') {
 const srcProto = PanelClass?.prototype;
 if (!targetProto || !srcProto) return;
 if (!Object.prototype.hasOwnProperty.call(targetProto, '__composedPanels')) {
  Object.defineProperty(targetProto, '__composedPanels', {
   value: [],
   enumerable: false,
   configurable: false,
   writable: false,
  });
 }
 const tag = panelName || PanelClass.name || 'Panel';
 const attached = [];
 for (const key of Object.getOwnPropertyNames(srcProto)) {
  if (key === 'constructor') continue;
  if (Object.prototype.hasOwnProperty.call(targetProto, key)) {
   throw new Error(`[composeControllerMethods] Method collision on "${key}" while attaching ${tag}`);
  }
  const desc = Object.getOwnPropertyDescriptor(srcProto, key);
  if (desc) Object.defineProperty(targetProto, key, desc);
  attached.push(key);
 }
 targetProto.__composedPanels.push({ name: tag, methods: attached });
}
