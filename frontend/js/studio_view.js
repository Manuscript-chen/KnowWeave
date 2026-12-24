/* 工坊与设置中心：用户与数学美学设置 / 插件 / 工具与沙箱 / 技能 / 人格 / 模板与命令 / 钩子 / 上下文护栏 / 记忆实验室 / 知识库 RAG / 模型路由 / 多语言异构内核 */
import { api, getApiBase, cacheSet, isDesktopConnected, isNativeMobileShell, isMobileUnconfigured, isLoopbackUrl, mergeUserPreferencesLww } from './api.js?v=84';
import { LANG_OPTIONS, formatApiError, getUiLang, t } from './i18n.js?v=84';
import { UI_SKINS, ACCENT_PALETTES, COLOR_MOOD_PRESETS, CHEV_SVG, esc, safeHttpUrl, toast, flashButtonConfirm, playSoundCue, openModal, openHsvColorPickerModal, openPopover, pushOverlayLayer, GEOMETRIC_EMBLEMS, renderAvatarEmblemHTML, renderMobTopbarHTML, enhanceSelects, attachFluidSegSlider, attachFluidUnderlineTabs, animateTabStageSwap, syncRangeTrack, renderLoadingCardHTML, replayBootVeil } from './ui.js?v=84';
import { isReducedMotion, isSystemReducedMotion } from './motion.js?v=84';
import { mountBrandIntro, renderLayeredBrandSVG } from './brand_emblem.js?v=84';
import { openShortcutsModal, renderShortcutsListHTML } from './shortcuts.js?v=84';
import {
 buildDiagnosticSummaryText,
 cancelAndroidApkUpdate,
 cancelDesktopUpdateStage,
 checkForUpdates,
 fetchAboutInfo,
 formatRuntimeModeBadge,
 getActiveUpdateChannel,
 getActiveUpdateStageJob,
 getActiveUpdateStageMeta,
 getCachedUpdateInfo,
 getCurrentAppVersion,
 installStagedAndroidApk,
 isNativeAndroidApkUpdaterAvailable,
 openAndroidInstallSettings,
 pollDesktopUpdateStage,
 readUpdaterPrefs,
 renderChangelogNotesHTML,
 resolveSafeReleaseHref,
 setPreviewUpdateChannel,
 stageDesktopUpdate,
 startAndroidApkUpdate,
 startDesktopUpdateStage,
 subscribeUpdateStageJob,
} from './updater.js?v=84';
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
import { getActiveDirectModel, hasDirectModels, loadLocalLearnRules, saveLocalLearnRules, loadLocalSkillsOffline, saveLocalSkillsOffline, nativeStorageGet, nativeStorageSet, completeDirectJsonTurn, loadLocalMemoryArchive, saveLocalMemoryArchive } from './mobile_direct_llm.js?v=84';
import { GUIDE_STYLES } from './spiro_engine.js?v=84';
import {
 HOME_LAYOUT_MODULES,
 HOME_LAYOUT_PRESETS,
 HOME_LAYOUT_SIZE_MAP,
 cloneDefaultHomeLayout,
 getHomeLayoutFlatBounds,
 getHomeLayoutPreset,
 moveHomeLayoutItemFlat,
 normalizeHomeLayout,
 setHomeLayoutSize,
 splitHomeLayout,
 toggleHomeLayoutItem,
} from './home_layout.js?v=84';
import { ICONS } from './icons.js?v=84';
import { renderMarkdown } from './markdown.js?v=84';
import { attachStudioSyncPanel } from './studio_sync_panel.js?v=84';
import { attachStudioHarnessPanel } from './studio_harness_panel.js?v=84';
import { attachStudioModelsPanel } from './studio_models_panel.js?v=84';

const READING_FONT_PRESETS = [
 { id: 'sans', label: '现代黑体', label_en: 'Modern Sans', label_ja: 'モダンゴシック', tag: '默认 · 清爽通用', tag_en: 'Default · Crisp', sample: '知络微积 · Aa 123', sample_en: 'KnowWeave · Aa 123', cssVar: 'var(--font-sans)' },
 { id: 'serif', label: '出版宋体', label_en: 'Editorial Serif', label_ja: '明朝体', tag: '长文深度阅读', tag_en: 'Deep Reading', sample: '知络微积 · Aa 123', sample_en: 'Editorial · Aa 123', cssVar: 'var(--font-serif)' },
 { id: 'fangsong', label: '书卷仿宋', label_en: 'Book FangSong', label_ja: '仿宋風', tag: '温润考据笔记', tag_en: 'Scholarly Notes', sample: '知络微积 · Aa 123', sample_en: 'Scholarly · Aa 123', cssVar: 'var(--font-fangsong)' },
 { id: 'kaiti', label: '手写楷体', label_en: 'Calligraphic Kai', label_ja: '楷書体', tag: '文科诗意批注', tag_en: 'Poetic Margin', sample: '知络微积 · Aa 123', sample_en: 'Calligraphy · Aa 123', cssVar: 'var(--font-kaiti)' },
 { id: 'rounded', label: '圆润柔和', label_en: 'Soft Rounded', label_ja: '丸ゴシック', tag: '轻快护眼笔记', tag_en: 'Gentle & Soft', sample: '知络微积 · Aa 123', sample_en: 'Soft Notes · Aa 123', cssVar: 'var(--font-rounded)' },
 { id: 'mono', label: '等宽极客', label_en: 'Monospace', label_ja: '等幅フォント', tag: '代码与数学推导', tag_en: 'Code & Proofs', sample: 'f(x)=x² · 0123', sample_en: 'f(x)=x² · 0123', cssVar: 'var(--font-mono-reading)' },
 { id: 'system', label: '系统原生', label_en: 'System Native', label_ja: 'システム標準', tag: '贴合系统观感', tag_en: 'Native OS Feel', sample: '知络微积 · Aa 123', sample_en: 'Native UI · Aa 123', cssVar: 'var(--font-system)' },
];

function renderReadingFontPickerHTML(curFont, gridId, { isEnLang = false, isJaLang = false } = {}) {
 const activeId = READING_FONT_PRESETS.some((f) => f.id === curFont) ? curFont : 'sans';
 const previewTitle = isEnLang
  ? 'KnowWeave Reading Preview · Ch. 3 State Space & Transforms'
  : '知络阅读排版预览 · 第 3 章 状态空间与变换';
 const previewBody = isEnLang
  ? 'With distinct eigenvalues, a linear operator diagonalizes cleanly — weaving intuition and rigor into lasting understanding.'
  : '当特征值互异时，线性算子可在特征基下对角化；结合直觉与严谨推导，把零散知识织成脉络。';
 const cards = READING_FONT_PRESETS.map((fp) => {
  const on = fp.id === activeId;
  const lbl = isEnLang ? fp.label_en : isJaLang ? fp.label_ja : fp.label;
  const sub = isEnLang ? fp.tag_en : fp.tag;
  const smp = isEnLang ? fp.sample_en : fp.sample;
  return `<button type="button" class="kw-font-cmp-card ${on ? 'on' : ''}" data-font-pick="${esc(fp.id)}" aria-pressed="${on ? 'true' : 'false'}">
   <div class="kw-font-preset-meta">
    <span class="kw-font-cmp-name">${esc(lbl)}</span>
    <span class="kw-font-cmp-tag">${on ? esc(t('set.in_use')) : ''}</span>
   </div>
   <div class="kw-font-preset-sample" style="font-family:${fp.cssVar}">${esc(smp)}</div>
   <div class="kw-font-preset-style-lbl">${esc(sub)}</div>
  </button>`;
 }).join('');
 return `
  <div class="kw-font-live-preview" aria-live="polite">
   <div class="kw-font-live-preview-title">${esc(previewTitle)}</div>
   <div class="kw-font-live-preview-body">${esc(previewBody)}</div>
  </div>
  <div class="kw-font-preset-grid" id="${esc(gridId)}">${cards}</div>
 `;
}

function resolveAccentPreviewHex(palId, customHex = '', themeHint = '') {
 const cleanCustom = /^#[0-9a-fA-F]{6}$/.test(String(customHex || '').trim())
  ? String(customHex).trim().toUpperCase()
  : '';
 if (palId === 'custom' && cleanCustom) return cleanCustom;
 const pal = ACCENT_PALETTES.find((p) => p.id === palId) || ACCENT_PALETTES[0];
 const effTheme =
  themeHint === 'dark' || themeHint === 'light'
   ? themeHint
   : typeof document !== 'undefined' && document.documentElement?.dataset?.theme === 'dark'
   ? 'dark'
   : 'light';
 return String((effTheme === 'dark' ? pal?.dark : pal?.light) || cleanCustom || '#9A521E').toUpperCase();
}

const SECTIONS = [
 { group: '自定义知络', id: 'custom_style', tone: 'indigo', icon: ICONS.sparkles, label: '个性与讲解风格', hint: '风格语气、4 维特征、自定义指令与学科习惯' },
 { group: '自定义知络', id: 'custom_profile', tone: 'violet', icon: ICONS.memory, label: '我的记忆档案', hint: '可阅读与直接编辑的 MEMORY.md 学习记忆档案' },
 { group: '自定义知络', id: 'custom_visuals', tone: 'emerald', icon: ICONS.image, label: '图解与事例配图', hint: '图解丰富度、分步白板与真实事例图卡' },
 { group: '自定义知络', id: 'custom_skills', tone: 'cyan', icon: ICONS.skill, label: '技能与扩展', hint: '已启用教学技能与学习扩展包' },
 { group: '外观与布局', id: 'prefs', tone: 'indigo', icon: ICONS.persona, label: '外观与通用', hint: '明暗主题、字号密度与常用交互' },
 { group: '外观与布局', id: 'set_theme', tone: 'indigo', icon: ICONS.themeInvert, label: '皮肤与主题', hint: '纸墨、素白、书卷，以及深浅色和强调色' },
 { group: '外观与布局', id: 'set_font', tone: 'slate', icon: ICONS.navNotes, label: '阅读字体与字号', hint: '7 套离线字体预设与字号公式比例' },
 { group: '外观与布局', id: 'set_bg', tone: 'cyan', icon: ICONS.skinClassic, label: '背景纹理与动效', hint: '几何底纹与页面微交互动效' },
 { group: '外观与布局', id: 'set_feel', tone: 'emerald', icon: ICONS.tune, label: '按钮手感与界面密度', hint: '按键触感、留白密度与悬浮快捷球' },
 { group: '外观与布局', id: 'set_home', tone: 'amber', icon: ICONS.navHome, label: '今日首页模块', hint: '12 列拼图预设与模块显隐顺序' },
 { group: '外观与布局', id: 'set_lang', tone: 'indigo', icon: ICONS.persona, label: '界面语言与个人资料', hint: '界面语言、昵称头像与每日学习目标' },
 { group: '模型与资料', id: 'models', tone: 'emerald', icon: ICONS.model, label: '模型服务', hint: '接口密钥与任务分工' },
 { group: '学习与偏好', id: 'habits', tone: 'indigo', icon: ICONS.modeTutor, label: '讲解习惯', hint: '分学科切入顺序与追问方式' },
 { group: '学习与偏好', id: 'personas', tone: 'indigo', icon: ICONS.modeChat, label: '导师角色', hint: '导师人格设定' },
 { group: '学习与偏好', id: 'templates', tone: 'rose', icon: ICONS.navNotes, label: '笔记与指令', hint: '整理风格与常用指令' },
 { group: '学习与资料', id: 'kb', tone: 'amber', icon: ICONS.kb, label: '参考资料库', hint: '关键词检索与讲义管理' },
 { group: '学习与资料', id: 'memlab', tone: 'violet', icon: ICONS.memory, label: '原始记忆管理', hint: '查看与管理长期记忆条目' },
 { group: '数据与连接', id: 'set_privacy', tone: 'amber', icon: ICONS.strict, label: '隐私与离线模式', hint: '私密隔离、纯断网与联网检索源' },
 { group: '进阶扩展', id: 'plugins', tone: 'violet', icon: ICONS.skill, label: '学习插件', hint: '逻辑链画布与扩展包' },
 { group: '进阶扩展', id: 'skills', tone: 'emerald', icon: ICONS.modeTutor, label: '自动技能', hint: '按语境自动挂载技能' },
 { group: '进阶扩展', id: 'tools', tone: 'cyan', icon: ICONS.tune, label: '工具权限', hint: '工具策略与试运行' },
 { group: '进阶扩展', id: 'hooks', tone: 'rose', icon: ICONS.modeFeynman, label: '自动化触发', hint: '对话事件自动联动' },
 { group: '同步与状态', id: 'sync', tone: 'cyan', icon: ICONS.branch, label: '连接手机与同步', hint: '配对手机设备与双向同步' },
 { group: '同步与状态', id: 'stack', tone: 'slate', icon: ICONS.navGraph, label: '运行状态与诊断', hint: '内核状态与追踪日志' },
 { group: '系统与关于', id: 'shortcuts', tone: 'slate', icon: ICONS.keyboard, label: '快捷键', hint: '全局导航与编辑器快捷键' },
 { group: '系统与关于', id: 'about', tone: 'indigo', icon: ICONS.info, label: '关于知络', hint: '版本、更新检查与开源许可' },
];

const STUDIO_NAV_GROUPS = [
 { id: 'g_customize', icon: ICONS.sparkles, label: '自定义知络', tabs: ['custom_style', 'custom_profile', 'custom_visuals', 'custom_skills'], hero: true },
 { id: 'g_prefs', icon: ICONS.persona, label: '外观与通用', tabs: ['prefs', 'set_theme', 'set_font', 'set_bg', 'set_feel', 'set_home', 'set_lang'] },
 { id: 'g_models', icon: ICONS.model, label: '模型服务', tabs: ['models'] },
 { id: 'g_data', icon: ICONS.kb, label: '资料与原始记忆', tabs: ['kb', 'memlab'] },
 { id: 'g_sys', icon: ICONS.branch, label: '同步与诊断', tabs: ['sync', 'stack'] },
 { id: 'g_privacy', icon: ICONS.strict, label: '隐私与联网', tabs: ['set_privacy'] },
 { id: 'g_teach', icon: ICONS.modeTutor, label: '模板与分科习惯', tabs: ['habits', 'personas', 'templates'], separated: true },
 { id: 'g_ext', icon: ICONS.skill, label: '插件与协议', tabs: ['plugins', 'skills', 'tools', 'hooks'] },
 { id: 'g_shortcuts', icon: ICONS.keyboard, label: '快捷键', tabs: ['shortcuts'], separated: true },
 { id: 'g_about', icon: ICONS.info, label: '关于', tabs: ['about'] },
];

const CUSTOMIZE_TABS = [
 { id: 'custom_style', label: '个性风格' },
 { id: 'custom_profile', label: '记忆档案' },
 { id: 'custom_visuals', label: '图解配图' },
 { id: 'custom_skills', label: '技能扩展' },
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
  label: '星芒点阵',
  sub: '游标点阵聚光',
  followable: true,
  mobileFollowable: false,
  maxMotion: 3,
  motionNote: '精密微点矩阵配 4×4 游标十字准星，极光相位波舒缓呼吸，光标近域触发磁力聚光与微幅排斥',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" aria-hidden="true"><path d="M7.5 6h3M9 4.5v3M25.5 16h3M27 14.5v3"/><circle cx="15" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="21" cy="6" r="1.4" fill="currentColor" stroke="none"/><circle cx="27" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="9" cy="11" r="1" fill="currentColor" stroke="none"/><circle cx="15" cy="11" r="1.5" fill="currentColor" stroke="none"/><circle cx="21" cy="11" r="1.9" fill="currentColor" stroke="none"/><circle cx="27" cy="11" r="1.3" fill="currentColor" stroke="none"/><circle cx="9" cy="16" r="1" fill="currentColor" stroke="none"/><circle cx="15" cy="16" r="1.1" fill="currentColor" stroke="none"/><circle cx="21" cy="16" r="1.4" fill="currentColor" stroke="none"/></svg>`,
 },
 {
  id: 'lissajous',
  label: '等距晶格',
  sub: '测地晶脉流光',
  followable: true,
  mobileFollowable: false,
  maxMotion: 3,
  motionNote: '60° 正三角测地线织络笔直稳定，微光脉冲沿三轴晶脉滑行，光标悬停点亮局部六角晶胞',
  svg: `<svg viewBox="0 0 36 22" fill="none" stroke="currentColor" stroke-width="1.05" stroke-linecap="round" aria-hidden="true"><path d="M3 5.5h30M3 11h30M3 16.5h30" opacity="0.52"/><path d="M7 2l10.4 18M16.5 2l10.4 18M29 2L18.6 20M19.5 2L9.1 20" opacity="0.68"/><circle cx="18" cy="11" r="1.5" fill="currentColor" stroke="none"/></svg>`,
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
  const bg = cs.getPropertyValue('--stage-bg').trim() || cs.getPropertyValue('--bg').trim() || '#F6F2E9';
  const ink = cs.getPropertyValue('--ink').trim() || '#231D17';
  const accent = cs.getPropertyValue('--accent').trim() || '#9A521E';
  const isDark = document.documentElement.dataset.theme === 'dark';
  const baseLineAlpha = isDark ? 0.11 : 0.088;
  const baseSubAlpha = isDark ? 0.075 : 0.058;
  const baseAccAlpha = isDark ? 0.22 : 0.18;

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
   const minSide = Math.max(80, Math.min(w, h));
   ctx.lineWidth = 1;
   ctx.strokeStyle = ink;
   ctx.globalAlpha = baseLineAlpha;
   const followAmp = allowFollowNow ? 1.0 : motion > 0 ? 0.26 : 0.0;
   const warpPt = (px, py) => {
    if (followAmp <= 0.001) return [px, py];
    const dx = px - fx;
    const dy = py - fy;
    const r2 = dx * dx + dy * dy;
    const sigma = minSide * 0.28;
    const gauss = Math.exp(-r2 / (2 * sigma * sigma));
    const lens = 0.28 * followAmp * gauss;
    const shear = 0.08 * followAmp * gauss * (1 - gauss);
    return [px + dx * lens - dy * shear, py + dy * lens + dx * shear];
   };

   if (motif === 'inversion_grid') {
    const step = Math.max(24, Math.round(minSide * 0.24));
    const driftX = motion > 0 ? Math.sin(t * 0.68) * 5 : 0;
    const driftY = motion > 0 ? Math.cos(t * 0.56) * 4 : 0;
    for (let x = -step; x <= w + step; x += step) {
     ctx.beginPath();
     for (let y = 0; y <= h; y += 5) {
      const [wx, wy] = warpPt(x + driftX, y + driftY);
      if (y === 0) ctx.moveTo(wx, wy);
      else ctx.lineTo(wx, wy);
     }
     ctx.stroke();
    }
    for (let y = -step; y <= h + step; y += step) {
     ctx.beginPath();
     for (let x = 0; x <= w; x += 6) {
      const [wx, wy] = warpPt(x + driftX, y + driftY);
      if (x === 0) ctx.moveTo(wx, wy);
      else ctx.lineTo(wx, wy);
     }
     ctx.stroke();
    }
    const sigmaNode = minSide * 0.34;
    for (let x = 0; x <= w + step; x += step) {
     for (let y = 0; y <= h + step; y += step) {
      const [wx, wy] = warpPt(x + driftX, y + driftY);
      const d2 = (wx - fx) * (wx - fx) + (wy - fy) * (wy - fy);
      const g = Math.exp(-d2 / (2 * sigmaNode * sigmaNode));
      const pulse = 0.58 + 0.42 * Math.sin(t * 1.4 + x * 0.05 + y * 0.07);
      ctx.fillStyle = g > 0.25 && followAmp > 0.2 ? accent : ink;
      ctx.globalAlpha = g > 0.25 && followAmp > 0.2 ? baseAccAlpha * 1.35 * g : baseLineAlpha * 0.85 * pulse;
      ctx.beginPath();
      ctx.arc(wx, wy, g > 0.25 && followAmp > 0.2 ? 1.6 : 1.05, 0, Math.PI * 2);
      ctx.fill();
     }
    }
    if (followAmp > 0.25) {
     ctx.strokeStyle = accent;
     ctx.globalAlpha = baseAccAlpha * 0.95;
     ctx.beginPath();
     ctx.arc(fx, fy, minSide * 0.16, 0, Math.PI * 2);
     ctx.stroke();
    }
   } else if (motif === 'golden_spiral') {
    // 星芒点阵（1:1 对齐增强版 WebGL 着色器：微点矩阵 + 4×4 游标微十字 + 高辨识极光呼吸波 + 漫游/光标聚光位移）
    const pitch = Math.max(15, Math.round(minSide * 0.165));
    const followWeight = motion >= 3 ? 1.0 : motion > 0 ? 0.44 : 0.0;
    const spotSigma = minSide * 0.36;
    const cx = w * 0.5;
    const cy = h * 0.5;
    const maxI = Math.ceil(w / (2 * pitch)) + 1;
    const maxJ = Math.ceil(h / (2 * pitch)) + 1;
    ctx.lineWidth = 1.15;
    for (let i = -maxI; i <= maxI; i++) {
     for (let j = -maxJ; j <= maxJ; j++) {
      let px = cx + i * pitch;
      let py = cy + j * pitch;
      const dx = px - fx;
      const dy = py - fy;
      const dist = Math.hypot(dx, dy);
      const g = followWeight > 0 ? Math.exp(-(dist * dist) / (2 * spotSigma * spotSigma)) * followWeight : 0;
      if (g > 0.01) {
       const push = 4.8 * g * (1 - 0.38 * g);
       px += (dx / (dist + 1)) * push;
       py += (dy / (dist + 1)) * push;
      }
      if (px < -4 || px > w + 4 || py < -4 || py > h + 4) continue;
      const phaseWave =
       motion > 0
        ? 0.5 + 0.5 * Math.sin(i * 0.32 + j * 0.25 - t * 0.78) * Math.cos(i * 0.16 - j * 0.20 + t * 0.48)
        : 0.52;
      const gleam = phaseWave > 0.36 ? Math.min(1, (phaseWave - 0.36) / 0.56) : 0;
      const isCross = Math.abs(i) % 4 === 0 && Math.abs(j) % 4 === 0;
      const useAcc = g > 0.18 || gleam > 0.32;
      const alpha = useAcc
       ? Math.min(0.48, baseAccAlpha * (0.82 + 1.15 * Math.max(g, gleam * 0.72)))
       : Math.min(0.32, baseLineAlpha * (1.28 + 0.45 * gleam));
      if (isCross) {
       const arm = 3.2 + 0.48 * gleam + 0.95 * g;
       ctx.strokeStyle = useAcc ? accent : ink;
       ctx.globalAlpha = Math.min(0.54, alpha * 1.12);
       ctx.beginPath();
       ctx.moveTo(px - arm, py);
       ctx.lineTo(px + arm, py);
       ctx.moveTo(px, py - arm);
       ctx.lineTo(px, py + arm);
       ctx.stroke();
      } else {
       const rad = 1.18 + 0.50 * gleam + 0.78 * g;
       ctx.fillStyle = useAcc ? accent : ink;
       ctx.globalAlpha = alpha;
       ctx.beginPath();
       ctx.arc(px, py, rad, 0, Math.PI * 2);
       ctx.fill();
      }
     }
    }
   } else if (motif === 'lissajous') {
    // 等距晶格（1:1 对齐温润版 WebGL 着色器：0°/+60°/-60° 正三角测地织络 + 舒缓彗星光脉冲 + 漫游/光标六角晶胞微辉）
    const triH = Math.max(22, Math.round(minSide * 0.225));
    const triSide = (2 * triH) / Math.sqrt(3);
    const followWeight = motion >= 3 ? 1.0 : motion > 0 ? 0.42 : 0.0;
    const hexSigma = minSide * 0.35;
    const cx = w * 0.5;
    const cy = h * 0.5;

    const dirs = [
     { nx: 0, ny: 1, tx: 1, ty: 0, speed: 0.68, ph: 1.7, rem: 0 },
     { nx: 0.8660254, ny: 0.5, tx: -0.5, ty: 0.8660254, speed: -0.58, ph: 2.1, rem: 1 },
     { nx: -0.8660254, ny: 0.5, tx: -0.5, ty: -0.8660254, speed: 0.50, ph: 1.4, rem: 2 },
    ];
    const maxK = Math.ceil(Math.hypot(w, h) / triH) + 1;
    const diag = Math.hypot(w, h);
    for (const d of dirs) {
     for (let k = -maxK; k <= maxK; k++) {
      const ox = cx + d.nx * (k * triH);
      const oy = cy + d.ny * (k * triH);
      ctx.strokeStyle = ink;
      ctx.lineWidth = 1;
      ctx.globalAlpha = Math.min(0.28, baseLineAlpha * 0.94);
      ctx.beginPath();
      ctx.moveTo(ox - d.tx * diag, oy - d.ty * diag);
      ctx.lineTo(ox + d.tx * diag, oy + d.ty * diag);
      ctx.stroke();

      const activePulseTrack = motion > 0 && Math.abs(k + d.rem) % 3 === 0;
      if (activePulseTrack || followWeight > 0) {
       ctx.strokeStyle = accent;
       ctx.lineWidth = 1.25;
       const stepS = 9;
       for (let s = -diag * 0.65; s < diag * 0.65; s += stepS) {
        const x0 = ox + d.tx * s;
        const y0 = oy + d.ty * s;
        if (x0 < -14 || x0 > w + 14 || y0 < -14 || y0 > h + 14) continue;
        const x1 = ox + d.tx * (s + stepS);
        const y1 = oy + d.ty * (s + stepS);
        const pulseCos = activePulseTrack ? Math.cos((s / triH) * 0.76 - t * d.speed + k * d.ph) : -1;
        const pulseVal = pulseCos > 0.60 ? (pulseCos - 0.60) / 0.40 : 0;
        const g = followWeight > 0 ? Math.exp(-((x0 - fx) ** 2 + (y0 - fy) ** 2) / (2 * hexSigma * hexSigma)) * followWeight : 0;
        const aSeg = Math.min(0.50, Math.max(pulseVal * baseAccAlpha * 1.18, g * baseAccAlpha * 1.25));
        if (aSeg > 0.025) {
         ctx.globalAlpha = aSeg;
         ctx.beginPath();
         ctx.moveTo(x0, y0);
         ctx.lineTo(x1, y1);
         ctx.stroke();
        }
       }
      }
     }
    }

    const maxRow = Math.ceil(h / (2 * triH)) + 1;
    const maxCol = Math.ceil(w / (2 * triSide)) + 2;
    for (let r = -maxRow; r <= maxRow; r++) {
     const vy = cy + r * triH;
     if (vy < -3 || vy > h + 3) continue;
     const rowShift = (Math.abs(r) % 2) * (triSide * 0.5);
     for (let c = -maxCol; c <= maxCol; c++) {
      const vx = cx + c * triSide + rowShift;
      if (vx < -3 || vx > w + 3) continue;
      const g = followWeight > 0 ? Math.exp(-((vx - fx) ** 2 + (vy - fy) ** 2) / (2 * hexSigma * hexSigma)) * followWeight : 0;
      const vBreath = motion > 0 ? 0.68 + 0.32 * Math.sin(t * 0.95 + r * 0.9 + c * 1.1) : 0.88;
      ctx.fillStyle = g > 0.18 ? accent : ink;
      ctx.globalAlpha = g > 0.18 ? Math.min(0.52, baseAccAlpha * 1.32 * g) : Math.min(0.34, baseLineAlpha * 1.12 * vBreath);
      ctx.beginPath();
      ctx.arc(vx, vy, g > 0.18 ? 1.55 : 1.15, 0, Math.PI * 2);
      ctx.fill();
     }
    }
    ctx.lineWidth = 1;
   } else if (motif === 'polar') {
    const ox = w * 0.5;
    const oy = h * 0.5;
    const rUnit = minSide * 0.46;
    [0.24, 0.46, 0.70, 0.96].forEach((ratio, idx) => {
     const r = rUnit * ratio;
     ctx.strokeStyle = ink;
     ctx.lineWidth = 1;
     ctx.globalAlpha = baseLineAlpha;
     const rr = r + (motion > 0 ? Math.sin(t * 0.8 - idx * 0.65) * 1.2 : 0);
     ctx.beginPath();
     ctx.arc(ox, oy, rr, 0, Math.PI * 2);
     ctx.stroke();
    });
    ctx.strokeStyle = ink;
    ctx.globalAlpha = baseSubAlpha;
    for (let k = 0; k < 6; k++) {
     const a = (k * Math.PI) / 6 + t * 0.11;
     const len = Math.max(w, h) * 0.65;
     const inner = rUnit * 0.18;
     ctx.beginPath();
     ctx.moveTo(ox + Math.cos(a) * inner, oy + Math.sin(a) * inner);
     ctx.lineTo(ox + Math.cos(a) * len, oy + Math.sin(a) * len);
     ctx.moveTo(ox - Math.cos(a) * inner, oy - Math.sin(a) * inner);
     ctx.lineTo(ox - Math.cos(a) * len, oy - Math.sin(a) * len);
     ctx.stroke();
    }
    ctx.globalAlpha = baseLineAlpha * 0.85;
    for (let k = 0; k < 36; k++) {
     const a = (k * Math.PI * 2) / 36 - t * 0.06;
     const rIn = rUnit * 0.64;
     const rOut = rUnit * (k % 3 === 0 ? 0.75 : 0.71);
     ctx.beginPath();
     ctx.moveTo(ox + Math.cos(a) * rIn, oy + Math.sin(a) * rIn);
     ctx.lineTo(ox + Math.cos(a) * rOut, oy + Math.sin(a) * rOut);
     ctx.stroke();
    }
    const r1 = rUnit * 0.46;
    const r2 = rUnit * 0.70;
    const a1 = t * 0.52;
    const a2 = -t * 0.36;
    ctx.strokeStyle = accent;
    ctx.lineWidth = 1.4;
    ctx.globalAlpha = baseAccAlpha * 1.15;
    ctx.beginPath();
    ctx.arc(ox, oy, r1, a1, a1 + Math.PI * 0.62);
    ctx.stroke();
    ctx.fillStyle = accent;
    ctx.beginPath();
    ctx.arc(ox + Math.cos(a1 + Math.PI * 0.62) * r1, oy + Math.sin(a1 + Math.PI * 0.62) * r1, 2.0, 0, Math.PI * 2);
    ctx.fill();

    ctx.globalAlpha = baseAccAlpha * 0.85;
    ctx.beginPath();
    ctx.arc(ox, oy, r2, a2, a2 + Math.PI * 0.50);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(ox + Math.cos(a2 + Math.PI * 0.50) * r2, oy + Math.sin(a2 + Math.PI * 0.50) * r2, 1.8, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = 1;
   }

   if (allowFollowNow) {
    ctx.strokeStyle = accent;
    ctx.globalAlpha = baseAccAlpha * 1.3;
    ctx.beginPath();
    ctx.arc(fx, fy, 2.8, 0, Math.PI * 2);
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
   this._pendingFocusSection = String(tab.focusSection || '').trim();
   this.activeTab = this._pendingFocusSection === 'home-layout' ? 'set_home' : (tab.tab || 'kb');
   this.focusKbId = String(tab.targetId || tab.target_id || tab.kbId || '').trim();
   this.mobileIndexOpen = false;
  } else if (tab) {
   this.activeTab = tab;
   this.focusKbId = '';
   this._pendingFocusSection = '';
   this.mobileIndexOpen = false;
  } else if (isMob) {
   this._pendingFocusSection = '';
   this.mobileIndexOpen = true;
  } else {
   this._pendingFocusSection = '';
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
  const retView = this.app?._studioReturnView;
  const retHomeMode = this.app?._studioReturnHomeMode;
  const validViews = new Set(['daily', 'chat', 'notes', 'graph', 'learn', 'media', 'store']);
  const targetView = retView && validViews.has(retView) ? retView : 'daily';
  if (targetView === 'chat' && this.app?.chat) {
   this.app.chat.homeMode = retHomeMode || (this.app.chat.activeSid ? 'chat' : 'daily');
   if (this._isMobileTarget()) {
    this.app.chat.inspectorOpen = false;
    this.app.chat.inspectorMobileCollapsed = true;
   }
  }
  this.app?.switchView(targetView, null, null, { fast: true });
 }

 _isMobileTarget() {
  if (isNativeMobileShell()) return true;
  return typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860;
 }

 _getSectionLabel(sec) {
  if (!sec) return '';
  if (this._isMobileTarget()) {
   const mobLabels = {
    custom_style: '个性与讲解风格',
    custom_profile: '我的记忆档案',
    custom_visuals: '图解与事例配图',
    custom_skills: '技能与扩展',
    prefs: '外观与通用',
    set_theme: '皮肤与主题',
    set_font: '阅读字体与字号',
    set_bg: '背景纹理与动效',
    set_feel: '按钮手感与界面密度',
    set_home: '今日首页模块',
    set_lang: '界面语言与个人资料',
    set_privacy: '隐私与离线模式',
    models: '模型服务与路由',
    sync: '连接电脑与同步',
    kb: '参考资料库',
    memlab: '原始记忆条目管理',
    templates: '笔记体裁与常用指令',
    personas: '导师角色',
    skills: '自动技能',
    plugins: '学习扩展包',
    tools: '工具权限',
    context: '上下文护栏',
    hooks: '自动化触发',
    stack: '运行状态与诊断',
    shortcuts: '快捷键速查',
    about: '关于知络',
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
  let localPrefs = {};
  try {
   localPrefs = JSON.parse(nativeStorageGet('kw_local_prefs_v1') || '{}') || {};
  } catch {}
  const ap = localPrefs.appearance || {};
  const pr = localPrefs.privacy || {};
  if (secId === 'set_theme' || secId === 'prefs') {
   const sk = UI_SKINS.find((x) => x.id === (document.documentElement.dataset.skin || ap.ui_skin || 'atelier'));
   const thLbl = document.documentElement.dataset.theme === 'dark' ? '深色' : '浅色';
   return `${sk?.label || '书卷'} · ${thLbl}`;
  }
  if (secId === 'set_font') {
   const fId = document.body.dataset.font || ap.font_body || 'sans';
   const fp = READING_FONT_PRESETS.find((x) => x.id === fId) || READING_FONT_PRESETS[0];
   const fs = Number(document.documentElement.dataset.fontSize || ap.font_size || 15);
   return `${fp.label} · ${fs}px`;
  }
  if (secId === 'set_bg') {
   const motif = this.app?.shader?.motif || ap.canvas_motif || 'inversion_grid';
   const mObj = BG_MOTIF_OPTIONS.find((x) => x.id === motif) || BG_MOTIF_OPTIONS[1];
   return mObj.label;
  }
  if (secId === 'set_feel') {
   const bs = BTN_STYLE_OPTIONS.find((x) => x.id === (document.documentElement.dataset.btnStyle || ap.button_style || 'tactile'));
   const denMap = { compact: '紧凑', comfortable: '舒适', spacious: '宽松' };
   const den = denMap[document.documentElement.dataset.density || ap.density || 'comfortable'] || '舒适';
   return `${bs?.label || '实体微厚'} · ${den}`;
  }
  if (secId === 'set_home') {
   const hl = normalizeHomeLayout(this.app?.homeLayout || ap.home_layout);
   const { visibleCount } = splitHomeLayout(hl);
   return `已开 ${visibleCount}/${HOME_LAYOUT_MODULES.length}`;
  }
  if (secId === 'set_lang') {
   const lo = LANG_OPTIONS.find((x) => x.id === getUiLang());
   return lo?.label || '简体中文';
  }
  if (secId === 'set_privacy') {
   return (pr.airgapped_offline ?? pr.local_only) ? '纯断网' : '正常联网';
  }
  if (secId === 'models') {
   const dm = getActiveDirectModel();
   if (dm) return dm.name;
   return isMob ? '密钥与任务路由' : SECTIONS.find((x) => x.id === 'models')?.hint || '';
  }
  if (secId === 'sync') {
   const st = getSyncStatus();
   const isOff = isMobileUnconfigured();
   const connectedLan = getApiBase() && !isLoopbackUrl(getApiBase()) ? getApiBase() : st.lanUrl && !isLoopbackUrl(st.lanUrl) ? st.lanUrl : '';
   if (st.status === 'error') return isMob ? '未连通' : '连接失败';
   if (st.status === 'syncing') return '同步中…';
   if (isMob) {
    if (!isOff) return '已连电脑';
    if (st.mode === 'cloud_db' && st.status === 'synced') return '云端同步';
    if (connectedLan && st.status === 'synced') return '已配对';
    if (connectedLan) return '待同步';
    if (hasDirectModels()) return '独立使用';
    return '未配对';
   }
   if (this._lastPairedPhoneCount > 0 || st.status === 'synced') return '已配对手机';
   return '等待手机配对';
  }
  if (secId === 'about') return 'v0.4.1';
  return '';
 }

 renderMobileIndexHTML() {
  const isEnLang = getUiLang() === 'en';
  const conflictCnt = getPendingSyncConflicts().length;
  const groups = [
   {
    title: '外观与布局',
    rows: [
     { id: 'set_theme', kw: '皮肤 主题 浅色 深色 跟随系统 强调色 颜色 纸墨 素白 书卷 theme skin dark light color palette' },
     { id: 'set_font', kw: '阅读 字体 字号 公式 缩放 宋体 仿宋 楷体 黑体 font size math scale typography' },
     { id: 'set_bg', kw: '背景 纹理 动效 动画 圆反演 螺线 纯色 background motif motion animation' },
     { id: 'set_feel', kw: '按钮 手感 密度 悬浮球 快捷球 圆盘 回车 发送 提示音 button density floating ball spiro enter sound' },
     { id: 'set_home', kw: '今日 首页 模块 布局 拼图 拖拽 bento home layout' },
     { id: 'set_lang', kw: '语言 中文 英文 个人资料 昵称 头像 每日 目标 切日 language profile nickname avatar daily rollover' },
    ],
   },
   {
    title: '模型与资料',
    rows: [
     { id: 'models', kw: '模型 密钥 api key ollama lm studio 路由 本地 local model provider' },
     { id: 'kb', kw: '参考资料库 教材 pdf 讲义 向量 知识库 library rag kb' },
     { id: 'templates', kw: '笔记 体裁 模板 常用指令 快捷命令 note template slash command' },
     { id: 'personas', kw: '导师 角色 人格 语气 persona tutor' },
    ],
   },
   {
    title: '数据与连接',
    rows: [
     { id: 'sync', kw: '连接 电脑 手机 同步 扫码 局域网 云端 冲突 sync lan pair cloud' },
     { id: 'set_privacy', kw: '隐私 离线 断网 私密目录 联网 搜索 searxng tavily privacy offline airgapped web search' },
     { id: 'memlab', kw: '原始 记忆 长期记忆 管理 条目 memory raw entries' },
    ],
   },
   {
    title: '系统与高级',
    rows: [
     { id: 'tools', kw: '高级 工具 权限 沙箱 tools sandbox permission' },
     { id: 'hooks', kw: '高级 自动化 触发 钩子 hooks automation' },
     { id: 'stack', kw: '高级 运行 状态 诊断 日志 崩溃 导出 diagnostics logs status' },
     { id: 'about', kw: '关于 版本 更新 开源 许可 about version update license' },
    ],
   },
  ];

  const renderRow = (item) => {
   const s = SECTIONS.find((x) => x.id === item.id);
   if (!s) return '';
   const lbl = this._getSectionLabel(s);
   const val = this._getSectionRightSummary(s.id);
   const searchBag = `${lbl} ${s.label || ''} ${s.hint || ''} ${item.kw || ''}`.toLowerCase();
   return `<button type="button" class="kw-cg-row" data-open-st-tab="${esc(s.id)}" data-st-search="${esc(searchBag)}">
     <span class="kw-cg-row-ico" aria-hidden="true">${s.icon || ''}</span>
     <span class="kw-cg-row-lbl">${esc(lbl)}</span>
     ${val ? `<span class="kw-cg-row-val">${esc(val)}</span>` : ''}
     <span class="kw-cg-row-chev" aria-hidden="true">${ICONS.chevRight}</span>
    </button>`;
  };

  const rightHTML = `${
   conflictCnt
    ? `<button type="button" class="btn sm kw-conflict-badge" data-open-st-tab="sync">${conflictCnt}</button>`
    : ''
  }<button type="button" class="icon-btn kw-mob-circle-btn" id="btnStIdxExitChat" title="${esc(t('btn.done'))}" aria-label="${esc(t('btn.done'))}">${ICONS.check}</button>`;

  return `
   <div class="st-mob-index-page kw-cg-settings-home">
    ${renderMobTopbarHTML({ title: t('set.title'), rightHTML })}
    <div class="st-mob-index-scroll kw-cg-settings-scroll" id="mobSettingsScroll">
     <button type="button" class="kw-cg-hero-card" id="btnMobCustomizeHero" data-open-st-tab="custom_style" data-st-search="自定义知络 个性 讲解风格 语气 温度 引导 标题 列表 自定义指令 学习画像 记忆摘要 询问 更新 图解 事例配图 白板 技能 扩展 customize personality profile memory visuals skills">
      <span class="kw-cg-hero-ico" aria-hidden="true">${ICONS.sparkles}</span>
      <span class="kw-cg-hero-body">
       <b class="kw-cg-hero-title">自定义知络</b>
       <span class="kw-cg-hero-sub">个性风格、记忆档案、图解与技能</span>
      </span>
      <span class="kw-cg-row-chev" aria-hidden="true">${ICONS.chevRight}</span>
     </button>

     ${groups
      .map(
       (grp) => `<section class="kw-cg-list-group" data-st-group>
         <div class="kw-cg-list-card">
          ${grp.rows.map(renderRow).join('')}
         </div>
        </section>`
      )
      .join('')}

     <div class="kw-cg-empty-search hidden" id="mobSettingsSearchEmpty">没有找到匹配的设置项</div>

     <div class="kw-cg-home-foot">
      <button type="button" class="btn sm ghost" id="btnStIdxRepair">${ICONS.tune}<span>${esc(t('set.repair'))}</span></button>
      <button type="button" class="btn sm ghost danger" id="btnStIdxResetDefault">恢复默认状态</button>
     </div>
    </div>

    <div class="kw-cg-search-dock">
     <div class="kw-cg-search-pill">
      <span class="kw-cg-search-ico" aria-hidden="true">${ICONS.search}</span>
      <input type="search" id="mobSettingsSearch" class="kw-cg-search-input" autocomplete="off" placeholder="${isEnLang ? 'Search settings…' : '搜索设置'}" aria-label="${isEnLang ? 'Search settings' : '搜索设置'}">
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
   this.root.querySelector('#btnStIdxRepair')?.addEventListener('click', () => openRepairModeModal(this.app));
   this.root.querySelector('#btnStIdxResetDefault')?.addEventListener('click', () => this.openResetToDefaultModal());

   const searchInp = this.root.querySelector('#mobSettingsSearch');
   const emptyEl = this.root.querySelector('#mobSettingsSearchEmpty');
   const heroCard = this.root.querySelector('#btnMobCustomizeHero');
   searchInp?.addEventListener('input', () => {
    const q = String(searchInp.value || '').trim().toLowerCase();
    let visibleCnt = 0;
    if (heroCard) {
     const heroHit = !q || (heroCard.dataset.stSearch || '').includes(q);
     heroCard.classList.toggle('hidden', !heroHit);
     if (heroHit) visibleCnt += 1;
    }
    this.root.querySelectorAll('[data-st-group]').forEach((grp) => {
     let grpVis = 0;
     grp.querySelectorAll('[data-open-st-tab]').forEach((row) => {
      const hit = !q || (row.dataset.stSearch || '').includes(q);
      row.classList.toggle('hidden', !hit);
      if (hit) {
       grpVis += 1;
       visibleCnt += 1;
      }
     });
     grp.classList.toggle('hidden', grpVis === 0);
    });
    emptyEl?.classList.toggle('hidden', visibleCnt > 0);
   });

   this.root.querySelectorAll('[data-open-st-tab]').forEach((btn) => {
    btn.addEventListener('click', async () => {
     this._cleanupMobBgPreview?.();
     this.activeTab = btn.dataset.openStTab || 'custom_style';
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
   const isEn = getUiLang() === 'en';
   const keyMap = {
    g_prefs: 'set.grp_prefs',
    g_models: 'set.grp_models',
   };
   if (g.id === 'g_customize') return isEn ? 'Customize KnowWeave' : '自定义知络';
   if (g.id === 'g_data') return isEn ? 'Libraries & Raw Memory' : '资料与原始记忆';
   if (g.id === 'g_sys') return isEn ? 'Sync & Diagnostics' : '同步与诊断';
   if (g.id === 'g_privacy') return isEn ? 'Privacy & Network' : '隐私与联网';
   if (g.id === 'g_teach') return isEn ? 'Templates & Habits' : '模板与分科习惯';
   if (g.id === 'g_ext') return isEn ? 'Plugins & Protocol' : '插件与协议';
   if (g.id === 'g_shortcuts') return isEn ? 'Shortcuts' : '快捷键';
   if (g.id === 'g_about') return isEn ? 'About' : '关于';
   return keyMap[g.id] ? t(keyMap[g.id]) : g.label;
  };

  const navHTML = STUDIO_NAV_GROUPS.map((g) => {
   const isAct = g.id === curGrp.id;
   return `${g.separated ? '<div class="kw-studio-nav-sep" aria-hidden="true"></div>' : ''}<button type="button" class="studio-tab ${g.hero ? 'is-hero-nav' : ''} ${isAct ? 'active' : ''}" data-st-grp-id="${g.id}" data-st-tab="${g.tabs[0]}">
    <span class="sym" style="display:inline-grid;place-items:center">${g.icon || ''}</span>
    <span class="studio-tab-txt">${esc(grpLabel(g))}</span>
   </button>`;
  }).join('');

  const SUBTAB_SHORT_ZH = {
   prefs: '总览',
   set_theme: '皮肤主题',
   set_font: '字体字号',
   set_bg: '背景动效',
   set_feel: '手感密度',
   set_home: '今日布局',
   set_lang: '语言资料',
   set_privacy: '隐私联网',
  };
  const SUBTAB_SHORT_EN = {
   prefs: 'Overview',
   set_theme: 'Theme',
   set_font: 'Fonts',
   set_bg: 'Background',
   set_feel: 'Feel',
   set_home: 'Home',
   set_lang: 'Language',
   set_privacy: 'Privacy',
  };
  const buildSubTabsHTML = (grp, activeTid) => {
   if (!grp || grp.tabs.length <= 1) return '';
   const isEnSub = getUiLang() === 'en';
   return `<div class="kw-studio-subtabs" id="studioSubTabs" data-fluid-key="kw_studio_sub_${esc(grp.id)}" data-edge-fade="x">
    ${grp.tabs
     .map((tid) => {
      const sObj = SECTIONS.find((x) => x.id === tid);
      const shortLbl = (isEnSub ? SUBTAB_SHORT_EN[tid] : SUBTAB_SHORT_ZH[tid]) || this._getSectionLabel(sObj) || tid;
      return `<button type="button" class="kw-subtab-btn ${tid === activeTid ? 'on active' : ''}" data-st-subtab="${esc(tid)}">${esc(shortLbl)}</button>`;
     })
     .join('')}
   </div>`;
  };

  const isCustomizeTab = CUSTOMIZE_TABS.some((c) => c.id === this.activeTab);
  const buildMobCustomSwitcher = (activeTid) => {
   if (!CUSTOMIZE_TABS.some((c) => c.id === activeTid)) return '';
   return `<div class="kw-mob-custom-tabs mobile-bar" id="mobCustomizeSubBar" role="tablist" aria-label="自定义知络分区" data-edge-fade="x">
    ${CUSTOMIZE_TABS.map(
     (ct) => `<button type="button" role="tab" aria-selected="${ct.id === activeTid}" class="kw-mob-custom-pill ${ct.id === activeTid ? 'on' : ''}" data-mob-custom-tab="${esc(ct.id)}">${esc(ct.label)}</button>`
    ).join('')}
   </div>`;
  };

  this.root.innerHTML = `
   <div class="studio-layout ${isMob ? 'kw-st-slide-in' : ''}">
    <nav class="studio-nav hide-on-mobile" id="studioNavBar" aria-label="${esc(t('set.title'))}">
     <div class="kw-studio-nav-list" id="studioNavList">
      <div class="kw-st-nav-indicator" id="studioNavIndicator" aria-hidden="true"></div>
      ${navHTML}
     </div>
     <div class="kw-studio-nav-foot">
      <button type="button" class="btn sm ghost" id="btnStDeskRepair" style="width:100%;justify-content:flex-start">${ICONS.tune}<span>${esc(t('set.repair'))}</span></button>
     </div>
    </nav>
    <div class="studio-main" id="studioMainScroll">
     <header class="st-mob-subbar kw-cg-subbar mobile-bar" id="studioMobileSubbar">
      <button type="button" class="icon-btn kw-mob-circle-btn" id="btnStudioMobBack" title="${esc(t('set.title'))}" aria-label="返回设置">
       ${ICONS.arrowLeft}
      </button>
      <div class="kw-cg-subbar-mid">
       <b class="st-mob-sub-title" id="studioMobSubTitle">${esc(curSecLabel)}</b>
       <span class="kw-cg-subbar-status hidden" id="studioMobSubStatus"></span>
      </div>
      <div class="kw-cg-subbar-right" id="studioMobSubRight">
       <button type="button" class="icon-btn kw-mob-circle-btn" id="btnStudioMobExitChat" title="${esc(t('btn.done'))}" aria-label="${esc(t('btn.done'))}">${ICONS.check}</button>
      </div>
     </header>
     <div id="mobCustomizeSubHost">${isCustomizeTab ? buildMobCustomSwitcher(this.activeTab) : ''}</div>
     <div class="studio-desk-crumb hide-on-mobile ${curGrp.tabs.length <= 1 ? 'is-minimal' : ''}" id="studioDeskCrumb" data-cur-grp-id="${esc(curGrp.id)}">
      ${curGrp.tabs.length > 1 ? `<div id="studioSubTabsHost" class="kw-studio-subtabs-inline">${buildSubTabsHTML(curGrp, this.activeTab)}</div>` : `<span class="kw-studio-head-title is-quiet">${curGrp.id === 'g_about' ? '' : esc(grpLabel(curGrp))}</span><div id="studioSubTabsHost" class="hidden"></div>`}
      <button type="button" class="icon-btn" id="btnStudioDeskExitChat" style="margin-left:auto" title="关闭设置 (Esc)" aria-label="关闭设置 (Esc)">${ICONS.close}</button>
     </div>
     <div class="studio-inner" id="studioContent">${renderLoadingCardHTML({ title: '正在载入设置中心…', detail: '正在读取本地偏好与服务状态', showRail: true })}</div>
    </div>
   </div>
  `;

  const syncStudioIndicator = (animate = true) => {
   const ind = this.root.querySelector('#studioNavIndicator');
   const actBtn = this.root.querySelector('#studioNavBar .studio-tab.active');
   if (!ind || !actBtn) return;
   if (!animate || isReducedMotion()) ind.classList.add('is-instant');
   else ind.classList.remove('is-instant');
   ind.style.height = `${actBtn.offsetHeight || 36}px`;
   ind.style.transform = `translateY(${actBtn.offsetTop || 0}px)`;
   ind.classList.add('is-visible');
   if (!animate) {
    requestAnimationFrame(() => ind.classList.remove('is-instant'));
   }
  };
  requestAnimationFrame(() => syncStudioIndicator(false));

  const bindSubTabClicks = () => {
   const subBar = this.root.querySelector('#studioSubTabs');
   if (subBar) {
    attachFluidUnderlineTabs(subBar, {
     itemSelector: 'button',
     activeClass: 'active',
     memoryKey: subBar.dataset.fluidKey || 'studioSubTabs',
    });
   }
   this.root.querySelectorAll('#studioSubTabsHost [data-st-subtab]').forEach((sb) => {
    sb.onclick = async () => {
     const nextId = sb.dataset.stSubtab;
     if (!nextId || nextId === this.activeTab) return;
     const grp = findGroupForTab(this.activeTab);
     const prevIdx = grp ? grp.tabs.indexOf(this.activeTab) : -1;
     const nextIdx = grp ? grp.tabs.indexOf(nextId) : -1;
     const dir = prevIdx >= 0 && nextIdx >= 0 && prevIdx !== nextIdx ? (nextIdx > prevIdx ? 1 : -1) : 0;
     syncNavSelection(nextId);
     await this.loadTab(this.activeTab, { dir });
    };
   });
   this.root.querySelectorAll('#mobCustomizeSubHost [data-mob-custom-tab]').forEach((mb) => {
    mb.onclick = async () => {
     const nextId = mb.dataset.mobCustomTab;
     if (!nextId || nextId === this.activeTab) return;
     const prevIdx = CUSTOMIZE_TABS.findIndex((c) => c.id === this.activeTab);
     const nextIdx = CUSTOMIZE_TABS.findIndex((c) => c.id === nextId);
     const dir = prevIdx >= 0 && nextIdx >= 0 && prevIdx !== nextIdx ? (nextIdx > prevIdx ? 1 : -1) : 0;
     syncNavSelection(nextId);
     await this.loadTab(this.activeTab, { dir });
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
   syncStudioIndicator(true);
   const subTitle = this.root.querySelector('#studioMobSubTitle');
   if (subTitle) subTitle.textContent = secLbl;
   const subSt = this.root.querySelector('#studioMobSubStatus');
   if (subSt) {
    subSt.textContent = '';
    subSt.classList.add('hidden');
   }
   const mobCustHost = this.root.querySelector('#mobCustomizeSubHost');
   if (mobCustHost) {
    const scrollHorizIntoBar = (barEl, itemEl) => {
     if (!barEl || !itemEl) return;
     const left = itemEl.offsetLeft;
     const right = left + itemEl.offsetWidth;
     if (left < barEl.scrollLeft) {
      barEl.scrollTo?.({ left: Math.max(0, left - 12), behavior: isReducedMotion() ? 'auto' : 'smooth' });
     } else if (right > barEl.scrollLeft + barEl.clientWidth) {
      barEl.scrollTo?.({ left: right - barEl.clientWidth + 12, behavior: isReducedMotion() ? 'auto' : 'smooth' });
     }
    };
    const nextIsCust = CUSTOMIZE_TABS.some((c) => c.id === tabId);
    const curBar = mobCustHost.querySelector('#mobCustomizeSubBar');
    if (nextIsCust && curBar) {
     curBar.querySelectorAll('[data-mob-custom-tab]').forEach((btn) => {
      const on = btn.dataset.mobCustomTab === tabId;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-selected', String(on));
      if (on) scrollHorizIntoBar(curBar, btn);
     });
    } else {
     mobCustHost.innerHTML = buildMobCustomSwitcher(tabId);
    }
   }
   const deskCrumb = this.root.querySelector('#studioDeskCrumb');
   if (deskCrumb) {
    const existingSubBar = deskCrumb.querySelector('#studioSubTabs');
    const sameMultiGrp = deskCrumb.dataset.curGrpId === grp.id && grp.tabs.length > 1 && Boolean(existingSubBar);
    if (sameMultiGrp) {
     // 同分组切换子页签：原地切换激活态并仅在条内横向滚动，严禁调用 scrollIntoView 连带拉动外层面板纵向偏移
     existingSubBar.querySelectorAll('[data-st-subtab]').forEach((btn) => {
      const isAct = btn.dataset.stSubtab === tabId;
      btn.classList.toggle('active', isAct);
      btn.classList.toggle('on', isAct);
      if (isAct) {
       const left = btn.offsetLeft;
       const right = left + btn.offsetWidth;
       if (left < existingSubBar.scrollLeft) {
        existingSubBar.scrollTo?.({ left: Math.max(0, left - 12), behavior: isReducedMotion() ? 'auto' : 'smooth' });
       } else if (right > existingSubBar.scrollLeft + existingSubBar.clientWidth) {
        existingSubBar.scrollTo?.({ left: right - existingSubBar.clientWidth + 12, behavior: isReducedMotion() ? 'auto' : 'smooth' });
       }
      }
     });
     existingSubBar._kwSyncUtab?.(true);
    } else {
     deskCrumb.dataset.curGrpId = grp.id;
     deskCrumb.classList.toggle('is-minimal', grp.tabs.length <= 1);
     deskCrumb.innerHTML = `${
      grp.tabs.length > 1
       ? `<div id="studioSubTabsHost" class="kw-studio-subtabs-inline">${buildSubTabsHTML(grp, tabId)}</div>`
       : `<span class="kw-studio-head-title is-quiet">${grp.id === 'g_about' ? '' : esc(grpLabel(grp))}</span><div id="studioSubTabsHost" class="hidden"></div>`
     }<button type="button" class="icon-btn" id="btnStudioDeskExitChat" style="margin-left:auto" title="关闭设置 (Esc)" aria-label="关闭设置 (Esc)">${ICONS.close}</button>`;
     bindSubTabClicks();
    }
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

 async loadTab(tab, { dir = null } = {}) {
  const seq = (this._loadTabSeq = (this._loadTabSeq || 0) + 1);
  this.activeTab = tab;
  const resolvedDir = dir !== null && dir !== undefined ? dir : (this._pendingSubDir || 0);
  this._pendingSubDir = 0;
  const box = this.root.querySelector('#studioContent');
  if (!box) return;
  if (tab !== 'prefs' && tab !== 'set_bg') {
   this._cleanupBgPreview?.();
   this._cleanupMobBgPreview?.();
  }
  // 清理所有未结算或离屏缓冲层，仅允许在已稳定落地的旧页签之上做无闪白双缓冲，彻底消除异步加载中途连点切页的串台与半透明残影
  box.querySelectorAll('.studio-tab-stage.is-staging, .studio-tab-stage:not([data-settled="1"])').forEach((el) => {
   try { el._kwTabSwapAnim?.cancel?.(); } catch {}
   el.remove();
  });
  const existingStage = box.querySelector('.studio-tab-stage[data-settled="1"]');
  if (existingStage) existingStage.style.opacity = '';
  const isSameTab = this._lastLoadedTab === tab && Boolean(existingStage);
  const scrollerEl = this.root.querySelector('#studioMainScroll') || this.root.querySelector('.studio-scroll') || box;
  const prevScrollTop = isSameTab ? scrollerEl.scrollTop || 0 : 0;
  const tabSec = SECTIONS.find((s) => s.id === tab);
  let stageBox;
  let slowLoadTimer = 0;
  const useDoubleBuffer = !isSameTab && Boolean(existingStage);
  if (isSameTab && existingStage) {
   stageBox = existingStage;
  } else {
   stageBox = document.createElement('div');
   stageBox.dataset.loadSeq = String(seq);
   stageBox.className = useDoubleBuffer ? 'studio-tab-stage is-staging' : 'studio-tab-stage';
   if (useDoubleBuffer) {
    box.appendChild(stageBox);
    slowLoadTimer = window.setTimeout(() => {
     if (seq === this._loadTabSeq && stageBox.isConnected && stageBox.classList.contains('is-staging') && existingStage?.isConnected) {
      existingStage.style.opacity = '0.58';
     }
    }, 180);
   } else {
    stageBox.innerHTML = renderLoadingCardHTML({
     title: `正在打开 ${this._getSectionLabel(tabSec) || tab}…`,
     detail: '读取本地设置…',
     showRail: true,
    });
    box.replaceChildren(stageBox);
   }
  }
  try {
   if (tab === 'custom_style') await this.renderCustomStyle(stageBox);
   else if (tab === 'custom_profile') await this.renderCustomProfile(stageBox);
   else if (tab === 'custom_visuals') await this.renderCustomVisuals(stageBox);
   else if (tab === 'custom_skills') await this.renderCustomSkills(stageBox);
   else if (tab === 'prefs') await this.renderPrefs(stageBox, 'all');
   else if (['set_theme', 'set_font', 'set_bg', 'set_feel', 'set_home', 'set_lang', 'set_privacy'].includes(tab)) {
    await this.renderPrefs(stageBox, tab);
   }
   else if (tab === 'habits') await this.renderHabits(stageBox);
   else if (tab === 'sync') await this.renderSync(stageBox);
   else if (tab === 'plugins') await this.renderPlugins(stageBox);
   else if (tab === 'tools') await this.renderTools(stageBox);
   else if (tab === 'skills') await this.renderSkills(stageBox);
   else if (tab === 'personas') await this.renderPersonas(stageBox);
   else if (tab === 'templates') await this.renderTemplates(stageBox);
   else if (tab === 'hooks') await this.renderHooks(stageBox);
   else if (tab === 'context') await this.renderModels(stageBox);
   else if (tab === 'memlab') await this.renderMemLab(stageBox);
   else if (tab === 'kb') await this.renderKB(stageBox);
   else if (tab === 'models') await this.renderModels(stageBox);
   else if (tab === 'stack') await this.renderStack(stageBox);
   else if (tab === 'shortcuts') {
    if (this._isMobileTarget()) await this.renderPrefs(stageBox, 'set_feel');
    else await this.renderShortcuts(stageBox);
   }
   else if (tab === 'about') await this.renderAbout(stageBox);
   clearTimeout(slowLoadTimer);
   if (existingStage) existingStage.style.opacity = '';
   if (seq !== this._loadTabSeq || this.activeTab !== tab || !stageBox.isConnected) {
    if (stageBox !== existingStage) stageBox.remove();
    return;
   }
   // 手机端未连接电脑且非纯本机配置页时，在进入切换动画前插入无红点、轻量细线的互联引导条（纯本机外观/语言/隐私/关于页不弹）
   const localReadyTab =
    tab === 'sync' ||
    tab === 'prefs' ||
    tab === 'set_theme' ||
    tab === 'set_font' ||
    tab === 'set_bg' ||
    tab === 'set_feel' ||
    tab === 'set_home' ||
    tab === 'set_lang' ||
    tab === 'set_privacy' ||
    tab === 'about' ||
    tab === 'stack' ||
    tab === 'kb' ||
    tab === 'models' ||
    tab === 'custom_style' ||
    tab === 'custom_visuals' ||
    tab === 'custom_profile' ||
    tab === 'custom_skills' ||
    tab === 'habits' ||
    tab === 'skills' ||
    tab === 'personas' ||
    tab === 'memlab';
   if (isMobileUnconfigured() && !localReadyTab && sessionStorage.getItem('kw_hide_studio_offline') !== '1') {
    const strip = document.createElement('div');
    strip.className = 'kw-slim-banner info';
    strip.style.marginBottom = '10px';
    strip.innerHTML = `
     <span class="kw-slim-ico" aria-hidden="true">${ICONS.link || ICONS.info}</span>
     <span class="kw-slim-txt" id="stOfflineTxt">${hasDirectModels() ? '当前为手机独立模式，连电脑可同步扩展项' : '尚未连接电脑，可配直连模型或连同一 Wi-Fi'}</span>
     <div class="kw-slim-acts">
      ${!hasDirectModels() ? `<button type="button" class="kw-slim-link" id="btnStudioGoDirectModel">配模型</button>` : ''}
      <button type="button" class="kw-slim-link ${hasDirectModels() ? '' : 'is-muted'}" id="btnStudioQuickLan">找电脑</button>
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
     b.textContent = '查找中…';
     try {
      await autoDiscoverAndSyncLan({ onProgress: (t) => { if (stTxt) stTxt.textContent = t; } });
      toast('找到并连上知络电脑了', '✓');
      await this.loadTab(tab);
     } catch (e) {
      toast(e.message || '没找到电脑', '△', 4000);
      if (stTxt) stTxt.textContent = '未发现同一 Wi-Fi 下的电脑服务';
      b.disabled = false;
      b.textContent = '找电脑';
     }
    });
   }

   stageBox.dataset.settled = '1';
   if (useDoubleBuffer) {
    try { existingStage?._kwTabSwapAnim?.cancel?.(); } catch {}
    existingStage.remove();
    stageBox.classList.remove('is-staging');
   }
   // 为设置中心内所有分段器统一挂载丝滑底块滑轨，确保全分区按钮与切换动画一致
   stageBox.querySelectorAll('.seg:not([data-no-fluid])').forEach((s) => {
    attachFluidSegSlider(s, { itemSelector: 'button', activeClass: 'on' });
    s._kwSyncGlide?.(false);
   });
   stageBox.querySelectorAll('.kw-tri-seg').forEach((s) => s._kwSyncGlide?.(false));
   this._lastLoadedTab = tab;
   const nextScroller = this.root.querySelector('#studioMainScroll') || this.root.querySelector('.studio-scroll') || box;
   if (!isSameTab) {
    if (nextScroller) nextScroller.scrollTop = 0;
    animateTabStageSwap(stageBox, resolvedDir);
   }
   enhanceSelects(stageBox);
   if (tab === 'prefs' && this._pendingFocusSection === 'home-layout') {
    this._pendingFocusSection = '';
    requestAnimationFrame(() => {
     const targetEl = stageBox.querySelector('#kwHomeLayoutSettings');
     targetEl?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    });
   } else if (prevScrollTop > 0 && nextScroller) {
    nextScroller.scrollTop = prevScrollTop;
   }
  } catch (err) {
   clearTimeout(slowLoadTimer);
   if (existingStage) existingStage.style.opacity = '';
   if (seq !== this._loadTabSeq) {
    if (stageBox?.classList?.contains('is-staging')) stageBox.remove();
    return;
   }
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

 /* ==================== 0. 自定义知络 4 大分区（个性风格 / 学习画像 / 图解配图 / 技能扩展） ==================== */
 _readNormalizedTeachingStyle(prefsObj = null) {
  let localPrefs = {};
  try {
   localPrefs = JSON.parse(nativeStorageGet('kw_local_prefs_v1') || '{}') || {};
  } catch {}
  const src = {
   ...(this.app?.teachingStylePrefs || {}),
   ...(localPrefs.teaching_style || {}),
   ...(prefsObj?.teaching_style || {}),
  };
  return this.app?.normalizeTeachingStylePrefs ? this.app.normalizeTeachingStylePrefs(src) : src;
 }

 async renderCustomStyle(box) {
  const [srvPrefs, profile, subjRes] = await Promise.all([
   api.get('/api/system/preferences').catch(() => null),
   api.get('/api/learn/profile').catch(() => ({ name: '学习者', prefs: {} })),
   api.get('/api/learn/habits/subjects').catch(() => ({ subjects: [] })),
  ]);
  const ts = this._readNormalizedTeachingStyle(srvPrefs);
  const baseOptions = [
   { id: 'guided', label: '温和引导' },
   { id: 'direct', label: '直奔重点' },
   { id: 'rigorous', label: '严谨学术' },
   { id: 'encouraging', label: '耐心鼓励' },
  ];
  const triRows = [
   { id: 'warmth', label: '语气温度' },
   { id: 'guidance', label: '引导深度' },
   { id: 'structure', label: '标题和列表' },
   { id: 'visual_examples', label: '事例图与类比' },
  ];
  const quickExamples = [
   { label: '推导不跳步', text: '公式推导和逻辑证明请写出每一步依据，不要跳过中间代数变形。' },
   { label: '先举生活例子', text: '讲新概念前先用具体直观的生活或工程例子建立直觉，再引出正式定义。' },
   { label: '讲完出 1 道辨析题', text: '每讲完一个核心考点后，出一道针对高频混淆点的辨析小题，等我作答后再揭晓解析。' },
  ];
  const lp = profile?.prefs || {};
  const normSubj = (s) => {
   const v = String(s || '').trim();
   return !v || v === 'global' || v === '_global' || v === '通用' || v === '通用底线' ? 'global' : v;
  };
  const subjLabel = (s) => (normSubj(s) === 'global' ? '通用底线' : normSubj(s));
  let habitRules = isDesktopConnected() && Array.isArray(lp.rules) && lp.rules.length
   ? saveLocalLearnRules(lp.rules)
   : loadLocalLearnRules();
  habitRules = habitRules.map((r) => ({ ...r, subject: normSubj(r.subject), pinned: Boolean(r.pinned), origin: r.origin || 'manual' }));
  const enabledHabitsCnt = habitRules.filter((r) => r.enabled !== false && String(r.text || '').trim()).length;

  const renderTriTrack = (dimId, curVal) => {
   const idx = curVal === 'less' ? 0 : curVal === 'more' ? 2 : 1;
   return `<div class="kw-tri-seg" data-ts-tri="${esc(dimId)}" data-val="${esc(curVal)}" data-idx="${idx}" role="radiogroup" aria-label="${esc(triRows.find((r) => r.id === dimId)?.label || dimId)}">
    <button type="button" class="kw-tri-stop ${idx === 0 ? 'on' : ''}" data-v="less" role="radio" aria-checked="${idx === 0}">更少</button>
    <button type="button" class="kw-tri-stop ${idx === 1 ? 'on' : ''}" data-v="default" role="radio" aria-checked="${idx === 1}">默认</button>
    <button type="button" class="kw-tri-stop ${idx === 2 ? 'on' : ''}" data-v="more" role="radio" aria-checked="${idx === 2}">更多</button>
   </div>`;
  };

  box.innerHTML = `
   <div class="kw-cg-stack">
    <div class="kw-cg-card">
     <div class="kw-cg-ctrl-row is-select-row">
      <label class="kw-cg-ctrl-lbl" for="tsBaseStyleSelect">风格和语气</label>
      <div class="kw-cg-ctrl-right">
       <select class="input kw-cg-inline-select" id="tsBaseStyleSelect" aria-label="风格和语气">
        ${baseOptions.map((o) => `<option value="${esc(o.id)}" ${ts.base_style === o.id ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}
       </select>
      </div>
     </div>
     ${triRows
      .map(
       (row) => `<div class="kw-cg-ctrl-row is-tri-row">
         <span class="kw-cg-ctrl-lbl">${esc(row.label)}</span>
         <div class="kw-cg-ctrl-right">
          ${renderTriTrack(row.id, ts[row.id] || 'default')}
         </div>
        </div>`
      )
      .join('')}
    </div>

    <section class="kw-cg-section">
     <div class="kw-cg-sec-hd">
      <label class="kw-cg-sec-lbl" for="tsCustomInstructions">自定义指令</label>
      <span class="tiny mono kw-num" id="tsCustomCharCount">${ts.custom_instructions.length} / 4000</span>
     </div>
     <textarea class="textarea kw-cg-custom-ta" id="tsCustomInstructions" rows="4" maxlength="4000" placeholder="补充长期讲解要求…">${esc(ts.custom_instructions)}</textarea>
     <div class="kw-ts-examples">
      ${quickExamples.map((ex, i) => `<button type="button" class="btn sm ghost kw-ts-ex-pill" data-ts-ex="${i}">+ ${esc(ex.label)}</button>`).join('')}
     </div>
    </section>

    <div class="kw-cg-list-card">
     <button type="button" class="kw-cg-row" id="btnCustomJumpHabits">
      <span class="kw-cg-row-lbl">分学科讲解习惯</span>
      <span class="kw-cg-row-val" id="csHabitSummaryMeta">${enabledHabitsCnt} 条</span>
      <span class="kw-cg-row-chev" aria-hidden="true">${ICONS.chevRight}</span>
     </button>
    </div>
   </div>
  `;

  const saveStyle = (patch, { delayMs = 120, toastMsg = '' } = {}) => {
   this.app?.persistTeachingStylePatch?.(patch, { delayMs });
   if (toastMsg) toast(toastMsg, '✓', 1500);
  };

  box.querySelector('#tsBaseStyleSelect')?.addEventListener('change', (e) => {
   saveStyle({ base_style: e.target.value || 'guided' }, { delayMs: 80 });
  });

  box.querySelectorAll('.kw-tri-seg[data-ts-tri]').forEach((seg) => {
   attachFluidSegSlider(seg, { itemSelector: 'button.kw-tri-stop', activeClass: 'on' });
   const dim = seg.dataset.tsTri;
   seg.querySelectorAll('.kw-tri-stop').forEach((btn, idx) => {
    btn.addEventListener('click', () => {
     const val = btn.dataset.v || 'default';
     seg.dataset.val = val;
     seg.dataset.idx = String(idx);
     seg.querySelectorAll('.kw-tri-stop').forEach((x, xi) => {
      x.classList.toggle('on', xi === idx);
      x.setAttribute('aria-checked', String(xi === idx));
     });
     seg._kwSyncGlide?.(true);
     const patch = { [dim]: val };
     if (dim === 'visual_examples') {
      patch.visual_density = val === 'less' ? 'minimal' : val === 'more' ? 'rich' : 'auto';
     }
     saveStyle(patch, { delayMs: 100 });
    });
   });
  });

  const taEl = box.querySelector('#tsCustomInstructions');
  const cntEl = box.querySelector('#tsCustomCharCount');
  let customTimer = 0;
  const syncCnt = () => {
   const txt = String(taEl?.value || '').slice(0, 4000);
   if (cntEl) cntEl.textContent = `${txt.length} / 4000`;
   return txt;
  };
  taEl?.addEventListener('input', () => {
   const txt = syncCnt();
   clearTimeout(customTimer);
   customTimer = setTimeout(() => saveStyle({ custom_instructions: txt.trim() }, { delayMs: 0 }), 480);
  });
  taEl?.addEventListener('blur', () => {
   clearTimeout(customTimer);
   saveStyle({ custom_instructions: syncCnt().trim() }, { delayMs: 0 });
  });
  box.querySelectorAll('[data-ts-ex]').forEach((btn) => {
   btn.addEventListener('click', () => {
    const ex = quickExamples[Number(btn.dataset.tsEx)];
    if (!ex || !taEl) return;
    const cur = taEl.value.trim();
    const next = cur && !cur.includes(ex.text) ? `${cur}\n${ex.text}`.slice(0, 4000) : ex.text;
    taEl.value = next;
    syncCnt();
    saveStyle({ custom_instructions: next.trim() }, { delayMs: 0, toastMsg: '已填入示例教学指令' });
   });
  });

  box.querySelector('#btnCustomJumpHabits')?.addEventListener('click', () => {
   this.show('habits');
  });
 }

 async renderCustomProfile(box) {
  const curLang = getUiLang();
  const ts = this._readNormalizedTeachingStyle();
  const fmtUpdated = (iso) => {
   if (!iso) return '刚刚更新';
   const diffMs = Date.now() - Date.parse(iso);
   if (!Number.isFinite(diffMs) || diffMs < 90000) return '刚刚更新';
   const mins = Math.round(diffMs / 60000);
   if (mins < 60) return `${mins} 分钟前更新`;
   const hrs = Math.round(mins / 60);
   if (hrs < 24) return `${hrs} 小时前更新`;
   return `${Math.round(hrs / 24)} 天前更新`;
  };

  let summaryData = null;
  let memViewMode = 'read'; // read | edit
  const fetchSummary = async (refresh = false) => {
   if (!isDesktopConnected()) {
    const locMem = loadLocalMemoryArchive();
    const mdText = String(locMem.markdown || '').trim();
    return {
     ok: true,
     mode: hasDirectModels() ? 'mobile_direct' : 'offline',
     file_name: 'MEMORY.md',
     is_user_edited: Boolean(locMem.is_user_edited),
     markdown: mdText,
     updated_at: locMem.updated_at || new Date().toISOString(),
     memory_enabled: ts.reference_saved_memories !== false,
     chat_history_enabled: ts.reference_chat_history !== false,
     is_empty: !mdText,
     sections: {},
     weak_concepts: [],
    };
   }
   return api
    .get(`/api/learn/profile-summary?refresh=${refresh ? 'true' : 'false'}&lang=${encodeURIComponent(curLang)}`)
    .catch(() => null);
  };
  summaryData = await fetchSummary(false);

  const SECTION_DEFS = [
   { key: 'overview', title: '总览' },
   { key: 'study_style', title: '学习方式与节奏' },
   { key: 'current_focus', title: '当前科目与目标' },
   { key: 'explanation_prefs', title: '讲解与写作偏好' },
   { key: 'weak_spots', title: '最近薄弱与关注点' },
  ];

  const resolveMarkdownText = (data) => {
   const directMd = String(data?.markdown || '').trim();
   if (directMd) return directMd;
   const secs = data?.sections || {};
   const blocks = [];
   for (const def of SECTION_DEFS) {
    const body = String(secs[def.key] || '').trim();
    if (!body) continue;
    const lines = body
     .split(/[。\n]+/)
     .map((s) => s.trim())
     .filter(Boolean);
    if (lines.length > 1) {
     blocks.push(`## ${def.title}\n\n${lines.map((l) => `- ${l}`).join('\n')}`);
    } else {
     blocks.push(`## ${def.title}\n\n${body}`);
    }
   }
   if (blocks.length) return blocks.join('\n\n');
   return [
    '## 当前科目与目标',
    '- 记录主攻科目、目标节点与每日学习时长。',
    '',
    '## 讲解与写作偏好',
    '- 记录偏好的切入顺序与推导详略程度。',
    '',
    '## 最近薄弱与关注点',
    '- 记录易混知识点，辅导时自动优先兼顾。',
   ].join('\n');
  };

  const formatStatusLine = (data) => {
   const fname = String(data?.file_name || 'MEMORY.md');
   if (data?.is_user_edited) return `${fname} · 已由你亲自编辑`;
   return `${fname} · ${fmtUpdated(data?.updated_at)}`;
  };

  const renderReadHTML = (data) => {
   if (!data) {
    return `<div class="kw-profile-empty">暂未读取到记忆档案</div>`;
   }
   const weakList = Array.isArray(data.weak_concepts) ? data.weak_concepts : [];
   const memBanner =
    data.memory_enabled === false
     ? `<div class="kw-profile-mem-note">已暂停参考长期记忆，可在右上角更多菜单中随时重新开启。</div>`
     : '';
   const mdText = String(data.markdown || '').trim();
   if (data.is_empty && !mdText && !data.is_user_edited) {
    return `${memBanner}<div class="kw-profile-empty">
     <b>随着你的对话和练习，这里会自动沉淀成一份懂你的记忆档案</b>
     <p>你也可以点右上角“编辑 .md”亲手写下学习目标与习惯，或在下方直接一句话让 AI 帮你更新。</p>
    </div>`;
   }
   const rawMdForRead = resolveMarkdownText(data).replace(/^\s*#\s+(?:我的学习记忆档案|我的记忆档案|My Study Memory Archive|My Memory Archive)\s*\n+/i, '');
   const renderedMd = renderMarkdown(rawMdForRead);
   const weakInlineHTML = weakList.length
    ? `<div class="kw-memory-weak-bar">
        <span class="kw-memory-weak-lbl">近期关注：</span>
        <div class="kw-memory-weak-links">
         ${weakList
          .slice(0, 5)
          .map(
           (wc) => `<button type="button" class="kw-memory-weak-link" data-profile-weak="${esc(wc.name || '')}" title="围绕该知识点开始针对性巩固">${esc(wc.name || '')} →</button>`
          )
          .join('')}
        </div>
       </div>`
    : '';
   return `${memBanner}<div class="prose kw-memory-md-prose">${renderedMd}</div>${weakInlineHTML}`;
  };

  const renderEditHTML = (data) => {
   const mdVal = resolveMarkdownText(data);
   return `<div class="kw-memory-editor-wrap">
    <textarea class="textarea kw-memory-md-editor" id="kwMemoryMdEditor" spellcheck="false" aria-label="编辑 MEMORY.md 源码">${esc(mdVal)}</textarea>
    <div class="kw-memory-editor-foot">
     <div class="kw-memory-editor-foot-left">
      <button type="button" class="btn sm ghost" id="btnResetMemoryMd">重置为自动汇总</button>
     </div>
     <div class="kw-memory-editor-foot-right">
      <button type="button" class="btn sm" id="btnCancelMemoryMd">取消</button>
      <button type="button" class="btn sm primary" id="btnSaveMemoryMd">保存 MEMORY.md</button>
     </div>
    </div>
   </div>`;
  };

  const syncHeaderStatus = (data) => {
   const statusTxt = formatStatusLine(data);
   const localSt = box.querySelector('#kwProfileStatusTxt');
   if (localSt) localSt.textContent = statusTxt;
   const mobSt = this.root.querySelector('#studioMobSubStatus');
   if (mobSt && this.activeTab === 'custom_profile') {
    mobSt.textContent = statusTxt;
    mobSt.classList.remove('hidden');
   }
  };

  box.innerHTML = `
   <div class="kw-profile-page">
    <div class="kw-profile-head">
     <div class="kw-profile-head-meta">
      <h2 class="kw-profile-title">我的记忆档案</h2>
      <span class="tiny mono kw-profile-status" id="kwProfileStatusTxt">${esc(formatStatusLine(summaryData))}</span>
      <p class="kw-profile-hint">聊天中自动记住的碎片和你的目标习惯会汇总在这里；你亲手改过的内容优先级最高，AI 不会覆盖。</p>
     </div>
     <div class="kw-profile-head-acts">
      <div class="seg kw-memory-mode-seg" id="kwMemoryModeSeg" role="tablist" aria-label="记忆档案视图切换">
       <button type="button" role="tab" aria-selected="true" class="on" data-mem-mode="read">阅读</button>
       <button type="button" role="tab" aria-selected="false" data-mem-mode="edit">编辑 .md</button>
      </div>
      <button type="button" class="icon-btn kw-mob-circle-btn" id="btnProfileRefresh" title="重新汇总记忆档案" aria-label="重新汇总记忆档案">${ICONS.refresh}</button>
      <button type="button" class="icon-btn kw-mob-circle-btn" id="btnProfileMore" title="记忆开关与原始记忆管理" aria-label="记忆开关与原始记忆管理">${ICONS.moreVert}</button>
     </div>
    </div>

    <div class="kw-profile-prose" id="kwProfileProseHost">${renderReadHTML(summaryData)}</div>

    <div class="kw-cg-card kw-profile-memlab-bridge">
     <button type="button" class="kw-cg-row" id="btnProfileOpenMemLab">
      <span class="kw-cg-row-ico" aria-hidden="true">${ICONS.memory}</span>
      <span class="kw-cg-ctrl-meta">
       <span class="kw-cg-ctrl-lbl">原始记忆条目与策略实验室</span>
       <span class="kw-cg-ctrl-sub">查看底层长期记忆条目、检索权重与记忆策略对照</span>
      </span>
      <span class="kw-cg-row-chev" aria-hidden="true">${ICONS.chevRight}</span>
     </button>
    </div>

    <div class="kw-profile-ask-dock" id="kwProfileAskDock">
     <div class="kw-profile-reply hidden" id="kwProfileReplyBox" aria-live="polite"></div>
     <form class="kw-profile-ask-pill" id="kwProfileAskForm">
      <input type="text" class="kw-profile-ask-input" id="kwProfileAskInp" maxlength="1000" autocomplete="off" placeholder="询问或更新，如：下周改考数二…">
      <button type="submit" class="icon-btn kw-profile-ask-send" id="btnProfileAskSend" title="发送询问或更新" aria-label="发送询问或更新">${ICONS.arrowUp}</button>
     </form>
    </div>
   </div>
  `;
  syncHeaderStatus(summaryData);
  box.querySelector('#btnProfileOpenMemLab')?.addEventListener('click', () => {
   this.show('memlab');
  });

  const bindWeakChips = () => {
   box.querySelectorAll('[data-profile-weak]').forEach((btn) => {
    btn.onclick = async () => {
     const name = btn.dataset.profileWeak;
     if (!name) return;
     if (!this._isMobileTarget()) this.app?.closeStudioOverlay?.();
     await this.app.chat?.createNewSession('tutor', `帮我针对性巩固薄弱知识点“${name}”，先诊断我最容易混淆的地方并出 1 道辨析小题。`, `巩固 · ${name}`);
    };
   });
  };

  const renderBodyByMode = (dir = 0) => {
   const host = box.querySelector('#kwProfileProseHost');
   const dock = box.querySelector('#kwProfileAskDock');
   const segEl = box.querySelector('#kwMemoryModeSeg');
   if (!host) return;
   box.querySelectorAll('#kwMemoryModeSeg [data-mem-mode]').forEach((b) => {
    const on = b.dataset.memMode === memViewMode;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', String(on));
   });
   segEl?._kwSyncGlide?.(true);
   if (memViewMode === 'edit') {
    host.innerHTML = renderEditHTML(summaryData);
    dock?.classList.add('hidden');
    bindEditorEvents();
   } else {
    host.innerHTML = renderReadHTML(summaryData);
    dock?.classList.remove('hidden');
    bindWeakChips();
   }
   if (dir) {
    animateTabStageSwap(host, dir);
   }
  };

  const resetToAutoSummary = async () => {
   if (isMobileUnconfigured()) {
    if (!hasDirectModels()) {
     saveLocalMemoryArchive({ markdown: '', is_user_edited: false });
     summaryData = await fetchSummary(true);
     memViewMode = 'read';
     renderBodyByMode();
     syncHeaderStatus(summaryData);
     toast('已清空本机手改记忆档案（配置直连模型后可自动汇总）', '✓', 2200);
     return;
    }
    try {
     const recentTitles = (this.app?.chat?.sessions || []).slice(0, 10).map((s) => s.title || s.topic).filter(Boolean);
     const rules = loadLocalLearnRules().filter((r) => r.enabled !== false && r.text).map((r) => `[${r.subject || 'global'}] ${r.text}`);
     const { text } = await completeDirectJsonTurn({
      systemPrompt: '你是学习记忆整理助手，直接输出简洁清晰的中文 Markdown 记忆档案（含 ## 当前科目与目标、## 讲解与写作偏好、## 最近关注点 三个小节），不要输出代码块围栏。',
      userPrompt: `请根据以下手机本地学习记录整理 MEMORY.md：\n最近对话主题：${recentTitles.join('、') || '暂无'}\n分学科讲解习惯：${rules.join('；') || '暂无'}`,
      maxTokens: 1200,
     });
     saveLocalMemoryArchive({ markdown: text || '', is_user_edited: false });
     summaryData = await fetchSummary(true);
     memViewMode = 'read';
     renderBodyByMode();
     syncHeaderStatus(summaryData);
     toast('已使用手机直连模型重新汇总记忆档案', '✓', 2000);
    } catch (err) {
     toast(err?.message || '自动汇总记忆档案失败', '△', 2400);
    }
    return;
   }
   try {
    const res = await api.put('/api/learn/profile-summary/markdown', { markdown: '', reset_to_auto: true, lang: curLang });
    const nextData = res?.summary || (res?.markdown !== undefined ? res : null) || (await fetchSummary(true));
    if (nextData) {
     summaryData = nextData;
     memViewMode = 'read';
     renderBodyByMode();
     syncHeaderStatus(summaryData);
     toast('已恢复为自动汇总的记忆档案', '✓', 1800);
    }
   } catch (err) {
    toast(err?.message || '恢复自动汇总失败', '△', 2400);
   }
  };

  const bindEditorEvents = () => {
   const ed = box.querySelector('#kwMemoryMdEditor');
   const saveBtn = box.querySelector('#btnSaveMemoryMd');
   const cancelBtn = box.querySelector('#btnCancelMemoryMd');
   const resetBtn = box.querySelector('#btnResetMemoryMd');
   cancelBtn?.addEventListener('click', () => {
    memViewMode = 'read';
    renderBodyByMode();
   });
   resetBtn?.addEventListener('click', () => {
    openModal({
     title: '恢复为自动汇总？',
     width: 420,
     bodyHTML: `<p style="margin:0;line-height:1.65;color:var(--ink-2)">将清除当前手改版本，重新根据你的对话、目标、错题与讲解习惯自动汇总生成新的 MEMORY.md。</p>`,
     footHTML: `<button type="button" class="btn ghost" id="btnCancelResetMem">取消</button><button type="button" class="btn primary" id="btnConfirmResetMem">恢复自动汇总</button>`,
     onMount: (mRoot, close) => {
      mRoot.querySelector('#btnCancelResetMem').onclick = close;
      mRoot.querySelector('#btnConfirmResetMem').onclick = async () => {
       close();
       await resetToAutoSummary();
      };
     },
    });
   });
   saveBtn?.addEventListener('click', async () => {
    const content = String(ed?.value || '').trim();
    if (!content) {
     toast('档案内容不能为空，如需清空请点击“重置为自动汇总”', '△', 2200);
     return;
    }
    if (isMobileUnconfigured()) {
     const saved = saveLocalMemoryArchive({ markdown: content, is_user_edited: true });
     summaryData = { ...(summaryData || {}), markdown: saved.markdown, is_user_edited: true, is_empty: false, updated_at: saved.updated_at };
     memViewMode = 'read';
     renderBodyByMode();
     syncHeaderStatus(summaryData);
     toast('已保存本机 MEMORY.md（后续手机直连对话立即生效）', '✓', 2200);
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'profile_summary' } }));
     return;
    }
    saveBtn.disabled = true;
    try {
     const res = await api.put('/api/learn/profile-summary/markdown', { markdown: content, lang: curLang });
     const nextData = res?.summary || (res?.markdown !== undefined ? res : null);
     if (nextData) {
      summaryData = { ...summaryData, ...nextData, is_user_edited: nextData.is_user_edited !== false };
     } else {
      summaryData = { ...(summaryData || {}), markdown: content, is_user_edited: true, updated_at: new Date().toISOString() };
     }
     memViewMode = 'read';
     renderBodyByMode();
     syncHeaderStatus(summaryData);
     toast('已保存 MEMORY.md（你的手改优先级最高，AI 不会覆盖）', '✓', 2200);
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'profile_summary' } }));
    } catch (err) {
     toast(err?.message || '保存记忆档案失败', '△', 2600);
    } finally {
     saveBtn.disabled = false;
    }
   });
  };

  bindWeakChips();
  attachFluidSegSlider(box.querySelector('#kwMemoryModeSeg'));

  box.querySelector('#kwMemoryModeSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-mem-mode]');
   if (!b) return;
   const nextMode = b.dataset.memMode === 'edit' ? 'edit' : 'read';
   if (nextMode === memViewMode) return;
   const dir = nextMode === 'edit' ? 1 : -1;
   memViewMode = nextMode;
   renderBodyByMode(dir);
  });

  box.querySelector('#btnProfileRefresh')?.addEventListener('click', async (ev) => {
   const b = ev.currentTarget;
   const doRefresh = async () => {
    b.disabled = true;
    const stEl = box.querySelector('#kwProfileStatusTxt');
    if (stEl) stEl.textContent = '正在更新…';
    try {
     const fresh = await fetchSummary(true);
     if (fresh) {
      summaryData = fresh;
      renderBodyByMode();
      syncHeaderStatus(fresh);
      toast('已刷新记忆档案', '✓', 1600);
     }
    } finally {
     b.disabled = false;
    }
   };
   if (summaryData?.is_user_edited) {
    openModal({
     title: '你已亲自编辑过 MEMORY.md',
     width: 440,
     bodyHTML: `<p style="margin:0;line-height:1.65;color:var(--ink-2)">为保护你的手改内容，普通刷新不会覆盖正文。你可以仅刷新状态，或选择恢复为系统自动汇总。</p>`,
     footHTML: `<button type="button" class="btn" id="btnKeepEditedRefresh">保留手改并刷新</button><button type="button" class="btn primary" id="btnRestoreAutoRefresh">恢复自动汇总</button>`,
     onMount: (mRoot, close) => {
      mRoot.querySelector('#btnKeepEditedRefresh').onclick = async () => {
       close();
       await doRefresh();
      };
      mRoot.querySelector('#btnRestoreAutoRefresh').onclick = async () => {
       close();
       await resetToAutoSummary();
      };
     },
    });
    return;
   }
   await doRefresh();
  });

  box.querySelector('#btnProfileMore')?.addEventListener('click', (ev) => {
   const curTs = this._readNormalizedTeachingStyle();
   const memOn = curTs.reference_saved_memories !== false;
   const histOn = curTs.reference_chat_history !== false;
   openPopover(
    ev.currentTarget,
    [
     {
      value: 'toggle_mem',
      icon: ICONS.memory,
      label: memOn ? '参考已保存记忆：已开启' : '参考已保存记忆：已关闭',
      sub: '点击切换是否允许结合长期记忆档案',
     },
     {
      value: 'toggle_hist',
      icon: ICONS.modeChat,
      label: histOn ? '参考历史对话记录：已开启' : '参考历史对话记录：已关闭',
      sub: '点击切换是否回查过往普通会话上下文',
     },
     {
      value: 'open_memlab',
      icon: ICONS.navNotes,
      label: '查看和管理全部原始记忆条目 ›',
      sub: '逐条查看、修改或删除自动捕获的碎片记忆',
     },
    ],
    '',
    async (picked) => {
     if (picked === 'toggle_mem') {
      const nextVal = !memOn;
      this.app?.persistTeachingStylePatch?.({ reference_saved_memories: nextVal }, { delayMs: 0 });
      toast(nextVal ? '已开启参考已保存记忆' : '已暂停参考已保存记忆', '✓', 1800);
      const fresh = await fetchSummary(true);
      if (fresh) {
       summaryData = fresh;
       renderBodyByMode();
       syncHeaderStatus(fresh);
      }
     } else if (picked === 'toggle_hist') {
      const nextVal = !histOn;
      this.app?.persistTeachingStylePatch?.({ reference_chat_history: nextVal }, { delayMs: 0 });
      toast(nextVal ? '已开启参考历史对话记录' : '已关闭参考历史对话记录', '✓', 1800);
     } else if (picked === 'open_memlab') {
      this.show('memlab');
     }
    },
    { width: 292, headerTitle: '记忆档案与控制' }
   );
  });

  const askForm = box.querySelector('#kwProfileAskForm');
  const askInp = box.querySelector('#kwProfileAskInp');
  const askBtn = box.querySelector('#btnProfileAskSend');
  const replyBox = box.querySelector('#kwProfileReplyBox');
  askForm?.addEventListener('submit', async (ev) => {
   ev.preventDefault();
   const txt = String(askInp?.value || '').trim();
   if (!txt) {
    toast('请输入想询问或更新的内容', '△', 1800);
    return;
   }
   if (isMobileUnconfigured()) {
    if (!hasDirectModels()) {
     toast('请先去设置配好一个手机直连模型，即可直接对话更新记忆档案', '△', 2400);
     return;
    }
    if (askBtn) askBtn.disabled = true;
    if (askInp) askInp.disabled = true;
    try {
     const curMd = String(summaryData?.markdown || loadLocalMemoryArchive().markdown || '').trim();
     const { json } = await completeDirectJsonTurn({
      systemPrompt: '你是学习记忆档案管家。根据用户的询问或更新指令，更新 Markdown 记忆档案并给出简短答复。只输出严格 JSON：{"reply":"1-2句自然答复","updated_markdown":"完整更新后的 Markdown 记忆档案（如仅询问无需修改则原样返回）","changes":["变更简述1"]}',
      userPrompt: `当前 MEMORY.md：\n${curMd || '（当前为空）'}\n\n用户指令：${txt}`,
      maxTokens: 1800,
     });
     if (askInp) askInp.value = '';
     const nextMd = String(json?.updated_markdown ?? curMd).trim();
     const saved = saveLocalMemoryArchive({ markdown: nextMd, is_user_edited: true });
     summaryData = { ...(summaryData || {}), markdown: saved.markdown, is_user_edited: true, is_empty: !saved.markdown, updated_at: saved.updated_at };
     renderBodyByMode();
     syncHeaderStatus(summaryData);
     const changes = Array.isArray(json?.changes) ? json.changes.filter(Boolean) : [];
     if (replyBox) {
      replyBox.classList.remove('hidden');
      replyBox.innerHTML = `
       <div class="kw-profile-reply-head">
        <span>${changes.length ? `已同步更新 ${changes.length} 项` : '记忆档案答复'}</span>
        <button type="button" class="icon-btn sm" id="btnCloseProfileReply" aria-label="收起提示">${ICONS.close}</button>
       </div>
       <div class="kw-profile-reply-body">${esc(json?.reply || '已按你的要求更新本机记忆档案。')}</div>
       ${changes.length ? `<div class="kw-profile-change-chips">${changes.map((c) => `<span class="chip ok">${esc(String(c))}</span>`).join('')}</div>` : ''}
      `;
      replyBox.querySelector('#btnCloseProfileReply')?.addEventListener('click', () => replyBox.classList.add('hidden'));
     }
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'profile_summary' } }));
    } catch (err) {
     toast(err?.message || '更新本机记忆档案失败', '△', 2600);
    } finally {
     if (askBtn) askBtn.disabled = false;
     if (askInp) askInp.disabled = false;
    }
    return;
   }
   if (askBtn) askBtn.disabled = true;
   if (askInp) askInp.disabled = true;
   try {
    const res = await api.post('/api/learn/profile-summary/update', { instruction: txt, lang: curLang });
    if (askInp) askInp.value = '';
    if (res?.summary) {
     summaryData = res.summary;
     renderBodyByMode();
     syncHeaderStatus(res.summary);
    }
    const changes = Array.isArray(res?.applied_changes) ? res.applied_changes : [];
    if (replyBox) {
     replyBox.classList.remove('hidden');
     replyBox.innerHTML = `
      <div class="kw-profile-reply-head">
       <span>${changes.length ? `已同步更新 ${changes.length} 项` : '记忆档案答复'}</span>
       <button type="button" class="icon-btn sm" id="btnCloseProfileReply" aria-label="收起提示">${ICONS.close}</button>
      </div>
      <div class="kw-profile-reply-body">${esc(res?.reply || '已处理你的请求并更新记忆档案。')}</div>
      ${changes.length ? `<div class="kw-profile-change-chips">${changes.map((c) => `<span class="chip ok">${esc(c.summary || c.kind || '')}</span>`).join('')}</div>` : ''}
     `;
     replyBox.querySelector('#btnCloseProfileReply')?.addEventListener('click', () => replyBox.classList.add('hidden'));
     requestAnimationFrame(() => {
      try {
       replyBox.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      } catch {}
     });
    }
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'profile_summary' } }));
   } catch (err) {
    toast(err?.message || '更新记忆档案失败，请稍后重试', '△', 2800);
   } finally {
    if (askBtn) askBtn.disabled = false;
    if (askInp) askInp.disabled = false;
   }
  });
 }

 async renderCustomVisuals(box) {
  const srvPrefs = await api.get('/api/system/preferences').catch(() => null);
  const ts = this._readNormalizedTeachingStyle(srvPrefs);
  const densityOpts = [
   { id: 'minimal', label: '精简文字', desc: '仅保留必要公式与简短结构，减少配图打断' },
   { id: 'auto', label: '按需配图', badge: '推荐', desc: '遇到几何、电路、流程或空间机理时自动配图' },
   { id: 'rich', label: '每讲必配', desc: '积极使用分步白板、可调函数滑块与权威实图卡' },
  ];

  box.innerHTML = `
   <div class="kw-cg-stack">
    <section class="kw-cg-section">
     <div class="kw-cg-sec-hd">
      <span class="kw-cg-sec-lbl">图解丰富度</span>
      <span class="tiny">一处设定，全局对话统一生效</span>
     </div>
     <div class="kw-cg-radio-stack" id="cvDensityGroup" role="radiogroup" aria-label="图解丰富度">
      ${densityOpts
       .map(
        (opt) => `<button type="button" class="kw-cg-radio-row ${ts.visual_density === opt.id ? 'on' : ''}" data-cv-density="${esc(opt.id)}" role="radio" aria-checked="${ts.visual_density === opt.id}">
          <span class="kw-cg-radio-body">
           <span class="kw-cg-radio-title"><b>${esc(opt.label)}</b>${opt.badge ? `<span class="chip accent">${esc(opt.badge)}</span>` : ''}</span>
           <span class="tiny">${esc(opt.desc)}</span>
          </span>
          <span class="kw-cg-radio-mark" aria-hidden="true">${ts.visual_density === opt.id ? ICONS.check : ''}</span>
         </button>`
       )
       .join('')}
     </div>
    </section>

    <div class="kw-cg-card">
     <div class="kw-cg-ctrl-row">
      <div class="kw-cg-ctrl-meta">
       <span class="kw-cg-ctrl-lbl">分步白板演示</span>
       <span class="tiny">复杂推导与拓扑关系使用可逐步播放的分步白板图解</span>
      </div>
      <label class="switch"><input type="checkbox" id="cvStepboardToggle" ${ts.stepboard_enabled !== false ? 'checked' : ''} aria-label="分步白板演示"><span class="track"></span></label>
     </div>
     <div class="kw-cg-ctrl-row">
      <div class="kw-cg-ctrl-meta">
       <span class="kw-cg-ctrl-lbl">真实事例图片卡</span>
       <span class="tiny">讲解电路硬件、生物解剖、地理地貌或物理装置时检索权威实图（纯断网自动回退为函数图/白板）</span>
      </div>
      <label class="switch"><input type="checkbox" id="cvFigureCardsToggle" ${ts.figure_cards_enabled !== false ? 'checked' : ''} aria-label="真实事例图片卡"><span class="track"></span></label>
     </div>
    </div>
   </div>
  `;

  box.querySelectorAll('[data-cv-density]').forEach((btn) => {
   btn.addEventListener('click', () => {
    const val = btn.dataset.cvDensity || 'auto';
    const visTier = val === 'minimal' ? 'less' : val === 'rich' ? 'more' : 'default';
    box.querySelectorAll('[data-cv-density]').forEach((x) => {
     const on = x === btn;
     x.classList.toggle('on', on);
     x.setAttribute('aria-checked', String(on));
     const mk = x.querySelector('.kw-cg-radio-mark');
     if (mk) mk.innerHTML = on ? ICONS.check : '';
    });
    this.app?.persistTeachingStylePatch?.({ visual_density: val, visual_examples: visTier }, { delayMs: 80 });
    toast('已更新图解丰富度', '✓', 1400);
   });
  });
  box.querySelector('#cvStepboardToggle')?.addEventListener('change', (e) => {
   const on = Boolean(e.target.checked);
   this.app?.persistTeachingStylePatch?.({ stepboard_enabled: on }, { delayMs: 60 });
   toast(on ? '已开启分步白板演示' : '已关闭分步白板演示', '✓', 1400);
  });
  box.querySelector('#cvFigureCardsToggle')?.addEventListener('change', (e) => {
   const on = Boolean(e.target.checked);
   this.app?.persistTeachingStylePatch?.({ figure_cards_enabled: on }, { delayMs: 60 });
   toast(on ? '已开启真实事例图片卡' : '已关闭真实事例图片卡', '✓', 1400);
  });
 }

 async renderCustomSkills(box) {
  const [skillsRes, pluginsRes] = await Promise.all([
   api.get('/api/harness/skills').catch(() => []),
   api.get('/api/harness/plugins').catch(() => []),
  ]);
  const rawSkills = Array.isArray(skillsRes) ? skillsRes.filter((s) => s && s.status !== 'archived') : [];
  let skills = rawSkills;
  if (!isDesktopConnected()) {
   const localSkills = loadLocalSkillsOffline() || [];
   const byId = new Map();
   for (const s of rawSkills) if (s?.id) byId.set(String(s.id), s);
   for (const s of localSkills) if (s?.id) byId.set(String(s.id), { ...(byId.get(String(s.id)) || {}), ...s });
   skills = Array.from(byId.values()).filter((s) => s && s.status !== 'archived');
  }
  const plugins = Array.isArray(pluginsRes) ? pluginsRes : [];
  const cleanName = (s) => String(s || '').replace(/^[∮⇄✦◈◎○□△\s]+/, '').trim();
  const pickSkillIcon = (id = '', name = '', kind = 'skill') => {
   const k = `${id} ${name}`.toLowerCase();
   if (k.includes('visual') || k.includes('白板') || k.includes('图解') || k.includes('stepboard')) return ICONS.stepboard;
   if (k.includes('socratic') || k.includes('苏格拉底') || k.includes('引导') || k.includes('tutor')) return ICONS.modeTutor;
   if (k.includes('math') || k.includes('公式') || k.includes('数学') || k.includes('euler') || k.includes('推导')) return ICONS.pluginEuler;
   if (k.includes('code') || k.includes('编程') || k.includes('代码') || k.includes('debug')) return ICONS.code;
   if (k.includes('quiz') || k.includes('exam') || k.includes('出题') || k.includes('刷题') || k.includes('测验')) return ICONS.modeQuiz;
   if (k.includes('read') || k.includes('research') || k.includes('伴读') || k.includes('文献') || k.includes('检索')) return ICONS.modeReading;
   if (k.includes('logic') || k.includes('outline') || k.includes('summary') || k.includes('大纲') || k.includes('逻辑')) return ICONS.pluginLogicDag;
   if (k.includes('note') || k.includes('vault') || k.includes('笔记')) return ICONS.navNotes;
   if (k.includes('graph') || k.includes('图谱') || k.includes('知识网')) return ICONS.navGraph;
   if (k.includes('media') || k.includes('网课') || k.includes('视频')) return ICONS.navMedia;
   if (k.includes('flash') || k.includes('闪卡') || k.includes('复习')) return ICONS.navLearn;
   return kind === 'plugin' ? ICONS.pluginDefault : ICONS.skill;
  };

  const syncEnabledSummary = () => {
   const enabledItems = [
    ...skills.filter((s) => s.enabled !== 0).map((s) => ({ kind: 'skill', id: s.id, name: cleanName(s.name || s.id), icon: pickSkillIcon(s.id, s.name, 'skill') })),
    ...plugins.filter((p) => p.enabled !== false && p.enabled !== 0).map((p) => ({ kind: 'plugin', id: p.id, name: cleanName(p.name || p.id), icon: pickSkillIcon(p.id, p.name, 'plugin') })),
   ];
   const cntEl = box.querySelector('#kwExtEnabledCnt');
   if (cntEl) cntEl.textContent = String(enabledItems.length);
   const pillsEl = box.querySelector('#kwExtEnabledPillsHost');
   if (pillsEl) {
    pillsEl.innerHTML = enabledItems.length
     ? enabledItems
        .map(
         (it) => `<span class="kw-ext-flat-pill">
           <span class="kw-ext-flat-ico" aria-hidden="true">${it.icon}</span>
           <span>${esc(it.name)}</span>
          </span>`
        )
        .join('')
     : `<span class="tiny" style="color:var(--ink-3)">暂无已启用项</span>`;
   }
  };

  const renderAll = (q = '') => {
   const needle = String(q || '').trim().toLowerCase();
   const matchIt = (name, desc) => !needle || `${name} ${desc}`.toLowerCase().includes(needle);
   const isBuiltinSkill = (s) => Boolean(s.builtin || s.is_builtin || s.origin === 'builtin');
   const personalSkills = skills.filter((s) => !isBuiltinSkill(s)).filter((s) => matchIt(s.name, s.description));
   const builtinSkills = skills.filter((s) => isBuiltinSkill(s)).filter((s) => matchIt(s.name, s.description));
   const visPlugins = plugins.filter((p) => matchIt(p.name, p.description));

   const renderSkillRow = (sk) => {
    const on = sk.enabled !== 0;
    return `<div class="kw-ext-row">
     <span class="kw-ext-row-ico">${pickSkillIcon(sk.id, sk.name, 'skill')}</span>
     <div class="kw-ext-row-body">
      <div class="kw-ext-row-name">${esc(cleanName(sk.name || sk.id))}</div>
      <div class="kw-ext-row-desc">${esc(sk.description || '按需协助拆解与辅导')}</div>
     </div>
     <label class="switch"><input type="checkbox" data-csk-toggle="${esc(sk.id)}" ${on ? 'checked' : ''} aria-label="${esc(cleanName(sk.name || sk.id))}"><span class="track"></span></label>
    </div>`;
   };
   const renderPluginRow = (pl) => {
    const on = pl.enabled !== false && pl.enabled !== 0;
    return `<div class="kw-ext-row">
     <span class="kw-ext-row-ico">${pickSkillIcon(pl.id, pl.name, 'plugin')}</span>
     <div class="kw-ext-row-body">
      <div class="kw-ext-row-name">${esc(cleanName(pl.name || pl.id))}</div>
      <div class="kw-ext-row-desc">${esc(pl.description || '工作台增强扩展')}</div>
     </div>
     <label class="switch"><input type="checkbox" data-cpl-toggle="${esc(pl.id)}" ${on ? 'checked' : ''} aria-label="${esc(cleanName(pl.name || pl.id))}"><span class="track"></span></label>
    </div>`;
   };

   const listHost = box.querySelector('#kwCustomSkillsHost');
   if (!listHost) return;
   listHost.innerHTML = `
    <section class="kw-cg-section">
     <div class="kw-cg-sec-hd">
      <span class="kw-cg-sec-lbl">已启用</span>
      <span class="tiny mono" id="kwExtEnabledCnt">0</span>
     </div>
     <div class="kw-ext-enabled-pills" id="kwExtEnabledPillsHost"></div>
    </section>

    ${
     personalSkills.length
      ? `<section class="kw-cg-section">
          <div class="kw-cg-sec-hd"><span class="kw-cg-sec-lbl">自建技能</span></div>
          <div class="kw-ext-list">${personalSkills.map(renderSkillRow).join('')}</div>
         </section>`
      : ''
    }

    ${
     builtinSkills.length
      ? `<section class="kw-cg-section">
          <div class="kw-cg-sec-hd"><span class="kw-cg-sec-lbl">内置技能</span></div>
          <div class="kw-ext-list">${builtinSkills.map(renderSkillRow).join('')}</div>
         </section>`
      : ''
    }

    ${
     visPlugins.length
      ? `<section class="kw-cg-section">
          <div class="kw-cg-sec-hd"><span class="kw-cg-sec-lbl">扩展包</span></div>
          <div class="kw-ext-list">${visPlugins.map(renderPluginRow).join('')}</div>
         </section>`
      : ''
    }

    ${!personalSkills.length && !builtinSkills.length && !visPlugins.length ? `<div class="kw-cg-empty-search">没有匹配的技能或扩展</div>` : ''}

    <div class="kw-ext-manage-foot">
     <button type="button" class="btn sm ghost" id="btnCsOpenFullSkills">${ICONS.plus}<span>管理自定义技能</span></button>
    </div>
   `;
   syncEnabledSummary();

   // 局部更新顶部已启用胶囊，绝不销毁 .switch 节点，保证开关滑块过渡动画与全局 100% 一致丝滑
   listHost.querySelectorAll('[data-csk-toggle]').forEach((cb) => {
    cb.onchange = async () => {
     const id = cb.dataset.cskToggle;
     const target = skills.find((x) => x.id === id);
     if (target) target.enabled = cb.checked ? 1 : 0;
     syncEnabledSummary();
     await api.put(`/api/harness/skills/${encodeURIComponent(id)}`, { enabled: cb.checked ? 1 : 0 }).catch(() => {});
     if (!isDesktopConnected()) {
      const localList = loadLocalSkillsOffline() || [];
      const idx = localList.findIndex((x) => String(x.id) === String(id));
      if (idx >= 0) {
       localList[idx] = { ...localList[idx], enabled: cb.checked ? 1 : 0 };
      } else if (target) {
       localList.push({ ...target, enabled: cb.checked ? 1 : 0 });
      }
      saveLocalSkillsOffline(localList);
     }
     this.app.chat?.refreshMeta?.();
    };
   });
   listHost.querySelectorAll('[data-cpl-toggle]').forEach((cb) => {
    cb.onchange = async () => {
     const id = cb.dataset.cplToggle;
     const target = plugins.find((x) => x.id === id);
     if (target) target.enabled = cb.checked;
     syncEnabledSummary();
     await api.put(`/api/harness/plugins/${encodeURIComponent(id)}/toggle`, { enabled: cb.checked }).catch(() => {});
     this.app.chat?.refreshMeta?.();
    };
   });
   listHost.querySelector('#btnCsOpenFullSkills')?.addEventListener('click', () => this.show('skills'));
  };

  box.innerHTML = `
   <div class="kw-ext-page">
    <div id="kwCustomSkillsHost"></div>
    <div class="kw-cg-search-dock">
     <div class="kw-cg-search-pill">
      <span class="kw-cg-search-ico" aria-hidden="true">${ICONS.search}</span>
      <input type="search" id="kwCustomSkillsSearch" class="kw-cg-search-input" autocomplete="off" placeholder="搜索技能或扩展" aria-label="搜索技能或扩展">
     </div>
    </div>
   </div>
  `;
  renderAll('');
  box.querySelector('#kwCustomSkillsSearch')?.addEventListener('input', (e) => renderAll(e.target.value));
 }

 /* ==================== 1. 外观与通用（单列自动保存表单 + 专属聚焦子页） ==================== */
 async renderPrefs(box, scope = 'all') {
  let localPrefs = null;
  try {
   const rawLoc = nativeStorageGet('kw_local_prefs_v1');
   if (rawLoc) localPrefs = JSON.parse(rawLoc);
  } catch {}
  const [srvPrefs, profile] = await Promise.all([
   api.get('/api/system/preferences').catch(() => null),
   api.get('/api/learn/profile').catch(() => ({ name: localPrefs?.profile?.display_name || '学习者', daily_minutes: localPrefs?.profile?.daily_minutes || 60, prefs: {} })),
  ]);
  const prefs = srvPrefs
   ? mergeUserPreferencesLww(localPrefs, srvPrefs)
   : localPrefs || { profile: {}, appearance: {}, interaction: {}, privacy: {} };
  const p = prefs.profile || {};
  const ap = prefs.appearance || {};
  const inter = { ...(this.app?.interactionPrefs || {}), ...(prefs.interaction || {}) };
  const tsRaw = { ...(this.app?.teachingStylePrefs || {}), ...(prefs.teaching_style || {}) };
  const ts = this.app?.normalizeTeachingStylePrefs
   ? this.app.normalizeTeachingStylePrefs(tsRaw)
   : {
      base_style: ['guided', 'direct', 'rigorous', 'encouraging'].includes(tsRaw.base_style) ? tsRaw.base_style : 'guided',
      warmth: ['less', 'default', 'more'].includes(tsRaw.warmth) ? tsRaw.warmth : 'default',
      guidance: ['less', 'default', 'more'].includes(tsRaw.guidance) ? tsRaw.guidance : 'default',
      structure: ['less', 'default', 'more'].includes(tsRaw.structure) ? tsRaw.structure : 'default',
      visual_examples: ['less', 'default', 'more'].includes(tsRaw.visual_examples) ? tsRaw.visual_examples : 'default',
      custom_instructions: String(tsRaw.custom_instructions || '').trim().slice(0, 4000),
      reference_saved_memories: tsRaw.reference_saved_memories !== false,
      reference_chat_history: tsRaw.reference_chat_history !== false,
     };
  const TS_BASE_CARDS = [
   { id: 'guided', label: '温和引导', badge: '默认', desc: '先摸清你的背景与卡点，由浅入深循序启发思考' },
   { id: 'direct', label: '直奔重点高效', badge: '高效率', desc: '减少铺垫寒暄，直接给出核心结论、步骤与要点' },
   { id: 'rigorous', label: '严谨学术', badge: '重推导', desc: '强调严格定义、适用边界、推导依据与反例检验' },
   { id: 'encouraging', label: '耐心鼓励', badge: '稳信心', desc: '更柔和细致地拆碎难点，帮你稳步建立理解信心' },
  ];
  const TS_DIM_ROWS = [
   { id: 'warmth', label: '情绪温度', hint: '调节回应的亲和度与鼓励措辞' },
   { id: 'guidance', label: '启发引导度', hint: '控制先用问题启发思考，还是更直接给出解答' },
   { id: 'structure', label: '排版结构化', hint: '控制要点列表、对比表格与结论小节的密度' },
   { id: 'visual_examples', label: '事例配图与类比密度', hint: '控制生动事例、科普实图与可调参数函数图的出现频率' },
  ];
  const TS_QUICK_EXAMPLES = [
   { label: '先直观例子再推导', text: '讲解新概念前先给一个具体直观的例子或类比，再引出严格定义与公式推导，每步代数变形不要跳过。' },
   { label: '每节附 1 道易错辨析', text: '每讲完一个核心考点后，顺手给出一道针对高频混淆点的辨析小题，等我作答后再揭晓解析。' },
   { label: '多用对比表与图解', text: '遇到多个相近概念或协议机制时，优先用简洁对比表和示意图讲清差异，最后用三行总结核心考点。' },
  ];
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

  const isAllScope = scope === 'all';
  const showLang = isAllScope || scope === 'set_lang';
  const showPrimary4 = isAllScope;
  const showTheme = isAllScope || scope === 'set_theme';
  const showFont = scope === 'set_font';
  const showFeel = scope === 'set_feel';
  const showBg = isAllScope || scope === 'set_bg';
  const showHome = scope === 'set_home';
  const showProfile = scope === 'set_lang';
  const showPrivacy = scope === 'set_privacy';
  const curFloatingBall = Boolean(inter.floating_ball);

  box.innerHTML = `
   <div class="kw-set-stack">
    ${
     isAllScope
      ? `<button type="button" class="kw-cg-hero-card" data-jump-st-tab="custom_style">
          <span class="kw-cg-hero-ico" aria-hidden="true">${ICONS.sparkles}</span>
          <span class="kw-cg-hero-body">
           <b class="kw-cg-hero-title">自定义知络</b>
           <span class="kw-cg-hero-sub">个性风格、记忆档案、图解与技能</span>
          </span>
          <span class="kw-cg-row-chev" aria-hidden="true">${ICONS.chevRight}</span>
         </button>`
      : ''
    }
    ${
     showLang || showPrimary4 || showTheme || showFont || showFeel || showBg
      ? `<section class="kw-set-group">
     <div class="kw-set-card">
      ${
       showLang
        ? `<div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${esc(t('set.language'))}</span>
        <span class="tiny">${esc(t('set.language_hint'))}</span>
       </div>
       <div class="seg" id="apLangSeg">
        ${LANG_OPTIONS.map((lo) => `<button type="button" data-v="${esc(lo.id)}" class="${curLang === lo.id ? 'on' : ''}">${esc(lo.label)}</button>`).join('')}
       </div>
      </div>`
        : ''
      }

      ${
       showPrimary4
        ? `<div class="kw-prefs-primary-4" id="kwPrefsPrimary4" data-prefs-tier="primary-4">`
        : ''
      }
       ${
        showPrimary4 || showTheme
         ? `<div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${esc(t('set.theme'))}</span>
         <span class="tiny">${isEnLang ? 'Supports live OS light/dark synchronization' : '支持浅色、深色与跟随操作系统实时切换'}</span>
        </div>
        <div class="seg" id="apThemeSeg">
         <button type="button" data-v="light" class="${curThemePrefDesk === 'light' ? 'on' : ''}">${esc(t('set.light'))}</button>
         <button type="button" data-v="dark" class="${curThemePrefDesk === 'dark' ? 'on' : ''}">${esc(t('set.dark'))}</button>
         <button type="button" data-v="system" class="${curThemePrefDesk === 'system' ? 'on' : ''}">${isEnLang ? 'System' : isJaLang ? 'システム' : '跟随系统'}</button>
        </div>
       </div>`
         : ''
       }

       ${
        showPrimary4 || showFont
         ? `<div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${isEnLang ? 'Global Font Size' : '全局字号'}</span>
         <span class="tiny">${isEnLang ? 'Scales reading and interface typography cleanly across views' : '同步调节正文、笔记与界面基准字号（与公式缩放彼此独立）'}</span>
         <span class="kw-font-preview-line" id="apFontSizePreview">${isEnLang ? 'Aa · Live reading & UI scale preview' : 'Aa · 正文、笔记与界面排版字号实时预览'}</span>
        </div>
        <div class="kw-range-ctrl">
         <button type="button" class="kw-step-btn" id="apFontSizeDec" aria-label="减小字号">−</button>
         <input type="range" class="kw-range-slider" id="apFontSizeRange" min="13" max="18" step="1" value="${curFontSizeDesk}" aria-label="全局字号">
         <button type="button" class="kw-step-btn" id="apFontSizeInc" aria-label="增大字号">+</button>
         <span class="mono kw-range-val" id="apFontSizeVal">${curFontSizeDesk}px</span>
        </div>
       </div>`
         : ''
       }

       ${
        showPrimary4 || showFeel
         ? `<div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${isEnLang ? 'Interface Density' : '界面密度'}</span>
         <span class="tiny">${isEnLang ? 'Adjusts spacing across cards, nav, and messages' : '实时调整卡片、导航栏与对话消息的留白松紧'}</span>
        </div>
        <div class="seg" id="apDensitySeg">
         <button type="button" data-v="compact" class="${curDensityDesk === 'compact' ? 'on' : ''}">${isEnLang ? 'Compact' : '紧凑'}</button>
         <button type="button" data-v="comfortable" class="${curDensityDesk === 'comfortable' ? 'on' : ''}">${isEnLang ? 'Standard' : '标准'}</button>
         <button type="button" data-v="spacious" class="${curDensityDesk === 'spacious' ? 'on' : ''}">${isEnLang ? 'Spacious' : '宽松'}</button>
        </div>
       </div>`
         : ''
       }

       ${
        showPrimary4 || showFeel
         ? `<div class="kw-set-row">
        <div class="kw-set-meta">
         <span class="kw-set-lbl">${isEnLang ? 'Send on Enter' : '回车发送'}</span>
         <span class="tiny">${
          isMobPrefs
           ? isEnLang
             ? 'Tap keyboard Send key to send; turn off to insert newlines'
             : '点软键盘发送键直接发出；关闭后改为换行'
           : isEnLang
             ? 'Guarded during IME input; turn off to insert newlines instead'
             : '中文选词期间自动防误发；关闭后改为换行'
         }</span>
        </div>
        <label class="switch"><input type="checkbox" id="apSendOnEnter" ${curSendOnEnterDesk ? 'checked' : ''}><span class="track"></span></label>
       </div>`
         : ''
       }
      ${showPrimary4 ? `</div>` : ''}

      ${
       showPrimary4
        ? `<details class="kw-set-fold kw-prefs-more-4" id="kwPrefsMore4" data-prefs-tier="more-4">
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
      </details>`
        : ''
      }

      ${
       showFont
        ? `<div class="kw-set-row">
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
       </div>`
        : ''
      }

      ${
       showTheme
        ? `<div class="kw-set-block">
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
         <span class="kw-color-trigger-dot" id="apCustomTriggerDot" style="background:${esc(resolveAccentPreviewHex(curPalDesk, ap.custom_accent))}"></span>
         <span class="mono" id="apCustomTriggerHex">${esc(resolveAccentPreviewHex(curPalDesk, ap.custom_accent))}</span>
        </button>
       </div>
      </div>`
        : ''
      }

      ${
       showFont
        ? `<div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.font'))}</span>
        <span class="tiny">${isEnLang ? '7 offline reading presets · updates live across chat, notes & cards' : '7 套离线阅读预设 · 即时同步对话、笔记与学习卡片'}</span>
       </div>
       ${renderReadingFontPickerHTML(ap.font_body || 'sans', 'apFontCompareGrid', { isEnLang, isJaLang })}
      </div>`
        : ''
      }

      ${
       showFeel
        ? `<div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.btn_style'))}</span>
        <span class="tiny">${esc(t('set.btn_style_hint'))}</span>
       </div>
       <div class="kw-btn-style-cards" id="apBtnStyleGrid">
        ${BTN_STYLE_OPTIONS.map((opt) => {
         const curBs = document.documentElement.dataset.btnStyle || ap.button_style || 'tactile';
         return `<button type="button" class="kw-btn-style-card is-style-${opt.id} ${curBs === opt.id ? 'on' : ''}" data-btn-style="${opt.id}">
          <span class="kw-bsc-demo" aria-hidden="true">
           <span class="kw-bsc-sample">${isEnLang ? 'Button' : '次按钮'}</span>
           <span class="kw-bsc-sample is-pri">${isEnLang ? 'Action' : '主按钮'}</span>
          </span>
          <span class="kw-btn-style-name">${esc(opt.label)}</span>
          <span class="kw-btn-style-desc">${esc(opt.sub)}</span>
         </button>`;
        }).join('')}
       </div>
      </div>

      ${
       isMobPrefs
        ? `<div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Floating Quick Ball' : '悬浮快捷球'}</span>
        <span class="tiny">${isEnLang ? 'Drawer menu is used by default; turn on to add a bottom-right quick orb' : '默认使用左上角菜单抽屉，开启后额外启用右下角圆盘快捷球'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apFloatingBall" ${curFloatingBall ? 'checked' : ''} aria-label="${isEnLang ? 'Floating Quick Ball' : '悬浮快捷球'}"><span class="track"></span></label>
      </div>`
        : ''
      }

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Slash Command Autocomplete (/)' : '/ 快捷命令自动补全'}</span>
        <span class="tiny">${isEnLang ? 'Show slash command suggestions when typing / in chat input' : '在对话输入框首字符输入 / 时自动弹出常用快捷命令候选'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apSlashAutocomplete" ${curSlashAutoDesk ? 'checked' : ''}><span class="track"></span></label>
      </div>

      ${
       !isMobPrefs
        ? `<div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Auto-Open Inspector Panel' : '自动弹出右侧参考/图解栏'}</span>
        <span class="tiny">${isEnLang ? 'Automatically expand right inspector when replies include Stepboards, sources, or logic chains' : '当 AI 回答包含分步白板、参考出处或逻辑链节点时自动展开右侧透视栏'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apAutoOpenInspector" ${curAutoInspDesk ? 'checked' : ''}><span class="track"></span></label>
      </div>`
        : ''
      }

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Subtle Sound Cues' : '微操作提示音'}</span>
        <span class="tiny">${isEnLang ? 'Zero-dependency soft Web Audio chimes on send/complete/confirm (off by default)' : '纯本地 Web Audio 柔和微提示音（发送、完成与保存提示，默认关闭）'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apSoundCue" ${curSoundCueDesk ? 'checked' : ''}><span class="track"></span></label>
      </div>

      <details class="kw-set-fold${isMobPrefs && !curFloatingBall ? ' hidden' : ''}" id="apGuideStyleFold">
       <summary>${
        isMobPrefs
         ? isEnLang
           ? 'Floating Quick Ball Style'
           : '悬浮快捷球外观样式'
         : isEnLang
           ? 'Floating Ball Visual Style (Alt+S to toggle)'
           : '圆盘导览球外观样式（Alt+S 显隐）'
       }</summary>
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
      </details>`
        : ''
      }

      ${
       showBg
        ? `<div class="kw-set-block">
       <div class="kw-set-label-row">
        <span class="kw-set-lbl">${esc(t('set.bg_motif'))}</span>
        <span class="tiny">${
         isMobPrefs
          ? isEnLang
            ? 'Swipe over the canvas below to preview motion'
            : '滑动下方画布可实时预览动效'
          : isEnLang
            ? 'Move cursor over the canvas to preview motion'
            : '移入下方画布可实时预览动效'
        }</span>
       </div>
       <div class="kw-bg-set-clean">
        <div class="kw-motif-tile-grid" id="apMotifGrid">
         ${BG_MOTIF_OPTIONS.map((m) => {
          const activeMotif = ap.canvas_motif || 'inversion_grid';
          return `<button type="button" class="kw-motif-tile ${activeMotif === m.id ? 'on' : ''}" data-motif="${m.id}" title="${esc(m.motionNote)}">
           ${m.svg}
           <span class="kw-motif-name">${esc(m.label)}</span>
          </button>`;
         }).join('')}
        </div>
        <div class="kw-bg-live-stage" id="apBgLiveCard" aria-label="${isEnLang ? 'Live background motif preview' : '背景纹理与动效实时预览'}">
         <canvas class="kw-bg-live-canvas" id="apBgLiveCanvas"></canvas>
         <span class="kw-bg-live-badge" id="apBgStatusBadge">${esc(describeBgMotionStatus(ap.canvas_motif || 'inversion_grid', this._isMobileTarget() ? (ap.mobile_motion ?? 0) : ap.motion, this._isMobileTarget()).text)}</span>
         <span class="kw-bg-live-hint" id="apBgHintBadge">${
          isMobPrefs
           ? isEnLang
             ? 'Touch & breathing live preview'
             : '支持触控跟随与呼吸动态预览'
           : isEnLang
             ? 'Interactive live preview'
             : '支持指针跟随与呼吸动态预览'
         }</span>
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
      </div>

      ${
       isSystemReducedMotion()
        ? `<div class="kw-reduced-motion-banner" id="apReducedMotionBanner" role="status">
           ${ICONS.warn || ''}
           <span>${
            isEnLang
             ? 'Your OS currently has "Reduce Motion / Animation Effects" enabled. KnowWeave follows this accessibility preference and softens transitions. Re-enable OS animations to preview full transitions.'
             : '系统已开启“减少动态效果”，应用会自动减弱界面动画。如果想看完整转场效果，可以在系统设置里重新打开“动画效果”。'
           }</span>
          </div>`
        : ''
      }
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Circular View Switch Transition' : '页面切换圆反演转场'}</span>
        <span class="tiny">${isEnLang ? 'Play the signature circular reveal & elastic settle when switching pages' : '切换一级页面时，播放知络的圆形展开转场动画'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apAnimViewMorph" ${this.app?.interactionPrefs?.anim_view_morph !== false ? 'checked' : ''}><span class="track"></span></label>
      </div>
      ${
       !isMobPrefs
        ? `<div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Smooth Sidebar Collapse' : '侧栏展开与折叠动画'}</span>
        <span class="tiny">${isEnLang ? 'Animate sidebar width smoothly on Ctrl+B (off = instant zero-reflow snap)' : '开启后侧栏折叠平滑过渡；关闭后即时切换、零逐帧重排'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apAnimSidebarSlide" ${this.app?.interactionPrefs?.anim_sidebar_slide !== false ? 'checked' : ''}><span class="track"></span></label>
      </div>`
        : ''
      }
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Expressive Micro-Animations' : '界面微交互动效'}</span>
        <span class="tiny">${isEnLang ? 'Subtle button feedback and dialog transitions' : '控件按压回弹与浮层舒展过渡'}</span>
       </div>
       <label class="switch"><input type="checkbox" id="apAnimUiExpressive" ${this.app?.interactionPrefs?.anim_ui_expressive !== false ? 'checked' : ''}><span class="track"></span></label>
      </div>
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">${isEnLang ? 'Launch Screen' : '启动载入幕'}</span>
        <span class="tiny">${isEnLang ? 'Choose cold-start emblem ring, minimal breath, or skip straight into workspace' : '选择冷启动时的星环载入、极简呼吸或直接跳过进入工作台'}</span>
       </div>
       <div class="kw-boot-ctrl-wrap">
        <div class="seg" id="apBootStyleSeg">
         ${(() => {
          const curBoot = ['ring', 'breath', 'off'].includes(this.app?.interactionPrefs?.boot_style)
           ? this.app.interactionPrefs.boot_style
           : (document.documentElement.dataset.bootStyle || 'ring');
          const opts = isEnLang
           ? [
              { id: 'ring', lbl: 'Star Ring' },
              { id: 'breath', lbl: 'Breath' },
              { id: 'off', lbl: 'Skip' },
             ]
           : [
              { id: 'ring', lbl: '星环' },
              { id: 'breath', lbl: '呼吸' },
              { id: 'off', lbl: '直接进入' },
             ];
          return opts.map((o) => `<button type="button" data-v="${o.id}" class="${curBoot === o.id ? 'on' : ''}">${o.lbl}</button>`).join('');
         })()}
        </div>
        <button type="button" class="btn sm ghost" id="btnPreviewBootVeil">${isEnLang ? 'Preview' : '试播'}</button>
       </div>
      </div>`
        : ''
      }
     </div>
    </section>`
      : ''
    }

    ${
     isAllScope
      ? `<section class="kw-set-group">
          <div class="kw-set-group-hd"><b>更多外观与常规选项</b></div>
          <div class="kw-cg-list-card">
           ${['set_theme', 'set_font', 'set_feel', 'set_home', 'set_lang']
            .map((sid) => {
             const s = SECTIONS.find((x) => x.id === sid);
             if (!s) return '';
             const val = this._getSectionRightSummary(sid);
             return `<button type="button" class="kw-cg-row" data-jump-st-tab="${esc(sid)}">
               <span class="kw-cg-row-ico" aria-hidden="true">${s.icon || ''}</span>
               <span class="kw-cg-row-lbl">${esc(this._getSectionLabel(s))}</span>
               ${val ? `<span class="kw-cg-row-val">${esc(val)}</span>` : ''}
               <span class="kw-cg-row-chev" aria-hidden="true">${ICONS.chevRight}</span>
              </button>`;
            })
            .join('')}
          </div>
         </section>`
      : ''
    }

    ${
     showHome
      ? `<section class="kw-set-group" id="kwHomeLayoutSettings">
     <div class="kw-set-group-hd kw-hl-group-hd">
      <div class="kw-hl-group-title">
       <b>${isEnLang ? 'Today Home Modules' : '今日首页模块与布局'}</b>
       <span class="tiny">${
        isMobPrefs
         ? isEnLang
           ? 'Choose which modules appear on Today and reorder them'
           : '自由控制今日首页展示哪些模块与上下排列顺序'
         : isEnLang
           ? '12-column magnetic bento grid · toggle visibility, sizes, and order'
           : '12 列磁吸拼图网格 · 自由控制模块显隐、固定规格尺寸与顺序'
       }</span>
      </div>
      ${!isMobPrefs ? `<button type="button" class="btn sm primary" id="btnGoDailyBentoEdit">${isEnLang ? 'Drag & Arrange on Today →' : '去今日页拖拽拼接 →'}</button>` : ''}
     </div>
     <div class="kw-set-card">
      <div class="kw-set-block" id="kwHomeLayoutEditorHost"></div>
     </div>
    </section>`
      : ''
    }

    ${
     showProfile
      ? `<section class="kw-set-group">
     <div class="kw-set-group-hd">
      <b>个人档案</b>
      <span class="tiny">修改后自动保存</span>
     </div>
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">显示称呼</span>
       </div>
       <input class="input" id="pfName" style="width:210px" value="${esc(p.display_name || '')}" placeholder="输入称呼">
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
    </section>`
      : ''
    }

    ${
     showPrivacy
      ? `${(pr.airgapped_offline ?? pr.local_only) ? `<div class="card" style="padding:10px 14px;border-color:var(--warn);background:var(--warn-soft);color:var(--warn);font-size:12.5px;font-weight:600">当前处于纯离线断网保护状态：全部云端模型与外网检索均已拦截</div>` : ''}
    <section class="kw-set-group">
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">一键纯断网保护</span>
        <span class="tiny">拦截全部外网请求，仅使用本地笔记、复习与离线资料</span>
       </div>
       <label class="switch"><input type="checkbox" id="prAirgappedOffline" ${(pr.airgapped_offline ?? pr.local_only) ? 'checked' : ''}><span class="track"></span></label>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">私密目录隔离保护</span>
        <span class="tiny">_private/ 目录永不进入检索索引、云端模型与跨端同步</span>
       </div>
       <label class="switch"><input type="checkbox" id="prPrivateVaultEnabled" ${pr.private_vault_enabled !== false ? 'checked' : ''}><span class="track"></span></label>
      </div>
     </div>
    </section>

    <section class="kw-set-group">
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">联网搜索引擎</span>
        <span class="tiny">${isMobPrefs ? '由已连接电脑免费执行，免配密钥' : '默认免费多源可用；填自建地址后自动优先'}</span>
       </div>
       <div class="seg" id="wsModeSeg">
        <button type="button" data-v="auto" class="${wsMode === 'auto' ? 'on' : ''}">自动</button>
        <button type="button" data-v="free" class="${wsMode === 'free' ? 'on' : ''}">免费多源</button>
        <button type="button" data-v="searxng" class="${wsMode === 'searxng' ? 'on' : ''}">SearXNG</button>
        <button type="button" data-v="tavily" class="${wsMode === 'tavily' ? 'on' : ''}">Tavily</button>
        <button type="button" data-v="off" class="${wsMode === 'off' ? 'on' : ''}">关闭</button>
       </div>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">网页摘录篇幅</span>
        <span class="tiny">控制单次注入对话的网页摘要长度</span>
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
        <span class="tiny">优先摘出与当前问题相关的段落，节省上下文</span>
       </div>
       <label class="switch"><input type="checkbox" id="wsFetchCompress" ${wsCompress ? 'checked' : ''}><span class="track"></span></label>
      </div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">自建 SearXNG 地址</span>
        <span class="tiny">选填，留空则走默认免费多源</span>
       </div>
       <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
        <input class="input" type="url" id="wsSearxngUrl" style="width:200px" value="${esc(wsSearxng)}" placeholder="http://127.0.0.1:8088">
        <button type="button" class="btn sm" id="btnTestWebSearch">测试连通</button>
        <button type="button" class="btn sm ghost" id="btnClearWebCache">清缓存</button>
       </div>
      </div>
      <div id="wsTestStatus" class="tiny hidden" style="padding:0 16px 12px;color:var(--ink-2)"></div>

      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">Tavily 备选密钥</span>
        <span class="tiny">选填，作为兜底或专用检索源</span>
       </div>
       <input class="input" type="password" id="pfTavily" style="width:200px" placeholder="${prefs.has_tavily_key ? '已保存（输入覆盖）' : '选填 Tavily Key'}">
      </div>
     </div>
    </section>

    <section class="kw-set-group">
     <div class="kw-set-card">
      <div class="kw-set-row">
       <div class="kw-set-meta">
        <span class="kw-set-lbl">配置备份与安全重置</span>
        <span class="tiny">备份外观与偏好（自动剔除密钥）；重置保留 API 密钥</span>
       </div>
       <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button type="button" class="btn sm" id="btnExportCfg">导出配置</button>
        <button type="button" class="btn sm" id="btnImportCfg">导入配置</button>
        <button type="button" class="btn sm ghost danger" id="btnResetUserData">重置数据…</button>
       </div>
      </div>
     </div>
    </section>`
      : ''
    }
   </div>
  `;

  box.querySelectorAll('[data-jump-st-tab]').forEach((btn) => {
   btn.addEventListener('click', () => {
    const targetTab = btn.dataset.jumpStTab;
    if (targetTab) this.show(targetTab);
   });
  });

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
  let pickedHomeLayout = normalizeHomeLayout(this.app?.homeLayout || ap.home_layout);
  let pickedTeachingStyle = { ...ts };
  let pickedWsMode = wsMode;
  let pickedWsBudget = wsBudget;

  // 绑定「个性化与教学风格」卡片区增量保存（严格仅传 teaching_style 分块，绝不碰 profile）
  const commitTeachingStylePatch = (patch, { delayMs = 240, toastMsg = '' } = {}) => {
   pickedTeachingStyle = { ...pickedTeachingStyle, ...patch };
   this.app?.persistTeachingStylePatch?.(patch, { delayMs });
   if (toastMsg) toast(toastMsg, '✓', 1600);
  };
  box.querySelectorAll('#tsBaseStyleGrid [data-ts-base]').forEach((btn) => {
   btn.onclick = () => {
    const val = btn.dataset.tsBase || 'guided';
    box.querySelectorAll('#tsBaseStyleGrid [data-ts-base]').forEach((x) => {
     const on = x === btn;
     x.classList.toggle('on', on);
     x.setAttribute('aria-checked', on ? 'true' : 'false');
     const chip = x.querySelector('.chip');
     if (chip) chip.classList.toggle('accent', on);
    });
    commitTeachingStylePatch({ base_style: val }, { delayMs: 120 });
   };
  });
  box.querySelectorAll('[data-ts-dim]').forEach((seg) => {
   const dimKey = seg.dataset.tsDim;
   seg.querySelectorAll('button[data-v]').forEach((btn) => {
    btn.onclick = () => {
     seg.querySelectorAll('button[data-v]').forEach((x) => x.classList.toggle('on', x === btn));
     commitTeachingStylePatch({ [dimKey]: btn.dataset.v || 'default' }, { delayMs: 120 });
    };
   });
  });
  const tsCustomEl = box.querySelector('#tsCustomInstructions');
  const tsCountEl = box.querySelector('#tsCustomCharCount');
  let tsCustomTimer = 0;
  const syncCustomCharCount = () => {
   const txt = String(tsCustomEl?.value || '').slice(0, 4000);
   if (tsCountEl) tsCountEl.textContent = `${txt.length} / 4000`;
   return txt;
  };
  tsCustomEl?.addEventListener('input', () => {
   const txt = syncCustomCharCount();
   pickedTeachingStyle = { ...pickedTeachingStyle, custom_instructions: txt.trim() };
   clearTimeout(tsCustomTimer);
   tsCustomTimer = setTimeout(() => {
    commitTeachingStylePatch({ custom_instructions: txt.trim() }, { delayMs: 0 });
   }, 500);
  });
  tsCustomEl?.addEventListener('blur', () => {
   clearTimeout(tsCustomTimer);
   const txt = syncCustomCharCount().trim();
   commitTeachingStylePatch({ custom_instructions: txt }, { delayMs: 0 });
  });
  box.querySelectorAll('[data-ts-example]').forEach((btn) => {
   btn.onclick = () => {
    const ex = TS_QUICK_EXAMPLES[Number(btn.dataset.tsExample)];
    if (!ex || !tsCustomEl) return;
    const curTxt = tsCustomEl.value.trim();
    const nextTxt = curTxt && !curTxt.includes(ex.text) ? `${curTxt}\n${ex.text}`.slice(0, 4000) : ex.text;
    tsCustomEl.value = nextTxt;
    syncCustomCharCount();
    commitTeachingStylePatch({ custom_instructions: nextTxt.trim() }, { delayMs: 0, toastMsg: '已填入示例教学指令' });
   };
  });
  box.querySelector('#tsRefSavedMemories')?.addEventListener('change', (ev) => {
   commitTeachingStylePatch({ reference_saved_memories: Boolean(ev.target.checked) }, { delayMs: 0 });
  });
  box.querySelector('#tsRefChatHistory')?.addEventListener('change', (ev) => {
   commitTeachingStylePatch({ reference_chat_history: Boolean(ev.target.checked) }, { delayMs: 0 });
  });
  box.querySelector('#btnTsManageMemories')?.addEventListener('click', () => {
   this.show('memlab');
  });

  const moduleMetaById = new Map(HOME_LAYOUT_MODULES.map((m) => [m.id, m]));
  const hlHost = box.querySelector('#kwHomeLayoutEditorHost');

  box.querySelector('#btnGoDailyBentoEdit')?.addEventListener('click', (ev) => {
   this.app?.openDailyLayoutEditor?.(ev);
  });

  const updateHomeLayoutPreviewInPlace = () => {
   if (!hlHost) return;
   const { visible, visibleCount } = splitHomeLayout(pickedHomeLayout);
   const countSpan = hlHost.querySelector('#kwHlPreviewCount');
   if (countSpan) {
    countSpan.textContent = `实时拼图预览（已开启 ${visibleCount} / ${HOME_LAYOUT_MODULES.length} 个模块${pickedHomeLayout.preset === 'custom' ? ' · 自定义方案' : ''}）`;
   }
   hlHost.querySelectorAll('[data-hl-preset]').forEach((card) => {
    const on = pickedHomeLayout.preset === card.dataset.hlPreset;
    card.classList.toggle('on', on);
    card.setAttribute('aria-pressed', on ? 'true' : 'false');
    card.querySelector('.chip')?.classList.toggle('accent', on);
   });
   const bentoHost = hlHost.querySelector('.kw-hl-mini-bento');
   if (bentoHost) {
    bentoHost.innerHTML = visible.length
     ? visible
        .map((it) => {
         const meta = moduleMetaById.get(it.id) || { shortLabel: it.id };
         const szMeta = HOME_LAYOUT_SIZE_MAP[it.size] || { label: it.size };
         return `<div class="kw-hl-mini-brick is-size-${esc(it.size)}">
           <span class="kw-hl-mini-brick-name">${esc(meta.shortLabel)}</span>
           <span class="kw-hl-mini-brick-sz">${esc(szMeta.label)}</span>
          </div>`;
        })
        .join('')
     : `<div class="tiny kw-hl-mini-empty">当前已隐藏所有首页模块</div>`;
   }
  };

  const applyAndSaveHomeLayout = (nextLayout, toastMsg = '', { rebuild = true } = {}) => {
   pickedHomeLayout = normalizeHomeLayout(nextLayout);
   this.app?.applyHomeLayout?.(pickedHomeLayout, { persist: true });
   if (rebuild) {
    renderHomeLayoutEditor();
   } else {
    updateHomeLayoutPreviewInPlace();
   }
   if (toastMsg) toast(toastMsg, '✓', 1800);
  };

  const renderHomeLayoutEditor = () => {
   if (!hlHost) return;
   const { visible, visibleCount } = splitHomeLayout(pickedHomeLayout);

   const rowsHTML = pickedHomeLayout.items
    .map((it) => {
     const meta = moduleMetaById.get(it.id) || { label: it.id, desc: '', allowedSizes: [it.size] };
     const bounds = getHomeLayoutFlatBounds(pickedHomeLayout, it.id, { visibleOnly: false });
     const sizeCtrlHTML = isMobPrefs
      ? ''
      : meta.allowedSizes.length > 1
       ? `<div class="seg kw-hl-size-seg" data-fluid-key="hl-size-${esc(it.id)}" role="group" aria-label="模块规格">
           ${meta.allowedSizes
            .map((szId) => {
             const szMeta = HOME_LAYOUT_SIZE_MAP[szId] || { label: szId, hint: '' };
             return `<button type="button" data-hl-size-id="${esc(it.id)}" data-hl-size="${esc(szId)}" class="${it.size === szId ? 'on' : ''}" title="${esc(szMeta.hint)}">${esc(szMeta.label)}</button>`;
            })
            .join('')}
          </div>`
       : `<span class="tiny kw-hl-size-fixed">${esc(HOME_LAYOUT_SIZE_MAP[it.size]?.label || it.size)}</span>`;
     return `<div class="kw-hl-row ${it.visible ? '' : 'is-hidden-mod'}" data-hl-row="${esc(it.id)}">
       <label class="switch" title="${it.visible ? '点击隐藏该模块' : '点击显示该模块'}">
        <input type="checkbox" data-hl-toggle="${esc(it.id)}" ${it.visible ? 'checked' : ''} aria-label="${esc(meta.label)}">
        <span class="track"></span>
       </label>
       <div class="kw-hl-meta">
        <span class="kw-hl-name">${esc(meta.label)}</span>
        <span class="tiny kw-hl-desc">${esc(meta.desc)}</span>
       </div>
       <div class="kw-hl-controls">
        ${sizeCtrlHTML}
        <div class="kw-hl-move-btns">
         <button type="button" class="btn sm ghost" data-hl-move="${esc(it.id)}" data-hl-dir="-1" ${bounds.canMovePrev ? '' : 'disabled'} title="上移" aria-label="上移">↑</button>
         <button type="button" class="btn sm ghost" data-hl-move="${esc(it.id)}" data-hl-dir="1" ${bounds.canMoveNext ? '' : 'disabled'} title="下移" aria-label="下移">↓</button>
        </div>
       </div>
      </div>`;
    })
    .join('');

   hlHost.innerHTML = `
    <div class="kw-hl-top-bar">
     <div class="kw-hl-presets" role="group" aria-label="首页布局预设">
      ${HOME_LAYOUT_PRESETS.map((prItem) => {
       const on = pickedHomeLayout.preset === prItem.id;
       const prLabel =
        isMobPrefs && prItem.id === 'balanced'
         ? isEnLang
           ? 'Balanced Feed'
           : '均衡推荐'
         : prItem.label;
       const prDesc =
        isMobPrefs && prItem.id === 'balanced'
         ? isEnLang
           ? 'Shows Today Focus, Learning Path, Queue, and Study Calendar in order'
           : '依次展示今日主线、聚焦学习路径、跨学科观察、今日队列与学习记录月历'
         : prItem.desc;
       return `<button type="button" class="kw-hl-preset-card ${on ? 'on' : ''}" data-hl-preset="${esc(prItem.id)}" aria-pressed="${on ? 'true' : 'false'}">
         <div class="kw-hl-preset-hd">
          <b>${esc(prLabel)}</b>
          <span class="chip ${on ? 'accent' : ''}">${esc(prItem.badge)}</span>
         </div>
         <div class="tiny">${esc(prDesc)}</div>
        </button>`;
      }).join('')}
     </div>
     <div class="row-between" style="gap:8px;flex-wrap:wrap">
      <span class="tiny" id="kwHlPreviewCount">${
       isMobPrefs
        ? isEnLang
          ? `Visible modules: ${visibleCount} / ${HOME_LAYOUT_MODULES.length}`
          : `已开启 ${visibleCount} / ${HOME_LAYOUT_MODULES.length} 个首页模块`
        : `实时拼图预览（已开启 ${visibleCount} / ${HOME_LAYOUT_MODULES.length} 个模块${pickedHomeLayout.preset === 'custom' ? ' · 自定义方案' : ''}）`
      }</span>
      <button type="button" class="btn sm ghost" id="btnHomeLayoutReset">恢复默认</button>
     </div>
    </div>

    ${
     !isMobPrefs
      ? `<div class="kw-hl-mini-bento" aria-hidden="true">
     ${
      visible.length
       ? visible
          .map((it) => {
           const meta = moduleMetaById.get(it.id) || { shortLabel: it.id };
           const szMeta = HOME_LAYOUT_SIZE_MAP[it.size] || { label: it.size };
           return `<div class="kw-hl-mini-brick is-size-${esc(it.size)}">
             <span class="kw-hl-mini-brick-name">${esc(meta.shortLabel)}</span>
             <span class="kw-hl-mini-brick-sz">${esc(szMeta.label)}</span>
            </div>`;
          })
          .join('')
       : `<div class="tiny kw-hl-mini-empty">当前已隐藏所有首页模块</div>`
     }
    </div>`
      : ''
    }

    <div class="kw-hl-list">${rowsHTML}</div>
   `;

   hlHost.querySelectorAll('.kw-hl-size-seg').forEach((segEl) => attachFluidSegSlider(segEl));

   hlHost.querySelectorAll('[data-hl-preset]').forEach((btn) => {
    btn.onclick = () => {
     const pid = btn.dataset.hlPreset || 'balanced';
     const found = HOME_LAYOUT_PRESETS.find((x) => x.id === pid);
     applyAndSaveHomeLayout(getHomeLayoutPreset(pid), `已切换为“${found?.label || pid}”首页布局`, { rebuild: true });
    };
   });
   hlHost.querySelector('#btnHomeLayoutReset')?.addEventListener('click', () => {
    applyAndSaveHomeLayout(cloneDefaultHomeLayout(), '已恢复默认均衡拼图布局', { rebuild: true });
   });
   hlHost.querySelectorAll('[data-hl-toggle]').forEach((cb) => {
    cb.onchange = () => {
     const modId = cb.dataset.hlToggle;
     const row = cb.closest('.kw-hl-row');
     row?.classList.toggle('is-hidden-mod', !cb.checked);
     const lbl = cb.closest('label.switch');
     if (lbl) lbl.title = cb.checked ? '点击隐藏该模块' : '点击显示该模块';
     applyAndSaveHomeLayout(toggleHomeLayoutItem(pickedHomeLayout, modId, cb.checked), '', { rebuild: false });
    };
   });
   hlHost.querySelectorAll('[data-hl-size-id]').forEach((btn) => {
    btn.onclick = () => {
     const modId = btn.dataset.hlSizeId;
     const nextSz = btn.dataset.hlSize;
     const seg = btn.closest('.kw-hl-size-seg');
     seg?.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b === btn));
     seg?._kwSyncGlide?.(true);
     applyAndSaveHomeLayout(setHomeLayoutSize(pickedHomeLayout, modId, nextSz), '', { rebuild: false });
    };
   });
   hlHost.querySelectorAll('[data-hl-move]').forEach((btn) => {
    btn.onclick = () => {
     applyAndSaveHomeLayout(moveHomeLayoutItemFlat(pickedHomeLayout, btn.dataset.hlMove, Number(btn.dataset.hlDir || -1), { visibleOnly: false }), '', { rebuild: true });
    };
   });
  };
  renderHomeLayoutEditor();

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
     display_name: box.querySelector('#pfName') ? box.querySelector('#pfName').value.trim() : (p.display_name || ''),
     tutor_name: box.querySelector('#pfTutorName') ? (box.querySelector('#pfTutorName').value.trim() || 'AI 导师') : (p.tutor_name || 'AI 导师'),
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
     font_size: fontSizeDirty
      ? pickedFontSize
      : Number(document.documentElement.dataset.fontSize) || ap.font_size || pickedFontSize,
     math_scale: mathScaleDirty
      ? pickedMathScale
      : Number(document.documentElement.dataset.mathScale) || ap.math_scale || pickedMathScale,
     density: document.documentElement.dataset.density || pickedDensity,
     home_layout: pickedHomeLayout,
     language: getUiLang(),
    },
    interaction: {
     ...(this.app?.interactionPrefs || {}),
     send_on_enter: box.querySelector('#apSendOnEnter') ? Boolean(box.querySelector('#apSendOnEnter').checked) : inter.send_on_enter !== false,
     slash_autocomplete: box.querySelector('#apSlashAutocomplete') ? Boolean(box.querySelector('#apSlashAutocomplete').checked) : inter.slash_autocomplete !== false,
     auto_open_inspector: box.querySelector('#apAutoOpenInspector') ? Boolean(box.querySelector('#apAutoOpenInspector').checked) : inter.auto_open_inspector !== false,
     sound_cue: box.querySelector('#apSoundCue') ? Boolean(box.querySelector('#apSoundCue').checked) : Boolean(inter.sound_cue),
     anim_view_morph: box.querySelector('#apAnimViewMorph') ? Boolean(box.querySelector('#apAnimViewMorph').checked) : inter.anim_view_morph !== false,
     anim_sidebar_slide: box.querySelector('#apAnimSidebarSlide') ? Boolean(box.querySelector('#apAnimSidebarSlide').checked) : inter.anim_sidebar_slide !== false,
     anim_ui_expressive: box.querySelector('#apAnimUiExpressive') ? Boolean(box.querySelector('#apAnimUiExpressive').checked) : inter.anim_ui_expressive !== false,
     boot_style: box.querySelector('#apBootStyleSeg .on')?.dataset?.v || this.app?.interactionPrefs?.boot_style || inter.boot_style || 'ring',
     floating_ball: box.querySelector('#apFloatingBall') ? Boolean(box.querySelector('#apFloatingBall').checked) : Boolean(inter.floating_ball),
    },
    teaching_style: {
     ...pickedTeachingStyle,
     custom_instructions: String(box.querySelector('#tsCustomInstructions')?.value ?? pickedTeachingStyle.custom_instructions ?? '').trim().slice(0, 4000),
     reference_saved_memories: box.querySelector('#tsRefSavedMemories') ? Boolean(box.querySelector('#tsRefSavedMemories').checked) : pickedTeachingStyle.reference_saved_memories !== false,
     reference_chat_history: box.querySelector('#tsRefChatHistory') ? Boolean(box.querySelector('#tsRefChatHistory').checked) : pickedTeachingStyle.reference_chat_history !== false,
    },
    privacy: {
     ...(pr || {}),
     private_vault_enabled: box.querySelector('#prPrivateVaultEnabled') ? Boolean(box.querySelector('#prPrivateVaultEnabled').checked) : pr.private_vault_enabled !== false,
     airgapped_offline: box.querySelector('#prAirgappedOffline') ? Boolean(box.querySelector('#prAirgappedOffline').checked) : Boolean(pr.airgapped_offline ?? pr.local_only),
     local_only: box.querySelector('#prAirgappedOffline') ? Boolean(box.querySelector('#prAirgappedOffline').checked) : Boolean(pr.airgapped_offline ?? pr.local_only),
    },
    web_search: {
     mode: pickedWsMode,
     budget: pickedWsBudget,
     searxng_url: box.querySelector('#wsSearxngUrl') ? box.querySelector('#wsSearxngUrl').value.trim() : wsSearxng,
     fetch_compress: box.querySelector('#wsFetchCompress') ? Boolean(box.querySelector('#wsFetchCompress').checked) : wsCompress,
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
      teaching_style: { ...(updated?.teaching_style || {}), ...nextPayload.teaching_style },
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
   box.querySelector(sel)?.addEventListener('change', async () => {
    await persistPrefsNow({ toastMsg: sel === '#pfRolloverHour' ? '每日切日时间已更新' : '设置已保存' });
    if (sel === '#pfRolloverHour') {
     const rhVal = Math.max(0, Math.min(12, Number(box.querySelector('#pfRolloverHour')?.value) || 0));
     try {
      const rawCfg = localStorage.getItem('kw_sprint_cfg_v1');
      const parsed = rawCfg ? JSON.parse(rawCfg) : {};
      parsed.rollover_hour = rhVal;
      localStorage.setItem('kw_sprint_cfg_v1', JSON.stringify(parsed));
     } catch {}
     window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
    }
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
  const syncDeskCustomPreview = (palId, customHex = '', themeHint = '') => {
   const hex = resolveAccentPreviewHex(palId, customHex, themeHint);
   const tDot = box.querySelector('#apCustomTriggerDot');
   if (tDot) tDot.style.background = hex;
   const tHex = box.querySelector('#apCustomTriggerHex');
   if (tHex) tHex.textContent = hex;
  };
  box.querySelector('#apMoodGrid')?.addEventListener('click', (e) => {
   const card = e.target.closest('[data-mood-id]');
   if (!card) return;
   const mp = COLOR_MOOD_PRESETS.find((m) => m.id === card.dataset.moodId);
   if (!mp) return;
   pickedTheme = mp.theme;
   pickedSkin = mp.skin;
   pickedPalette = mp.palette;
   pickedCustomAccent = '';
   this.app.applySkin(mp.skin, { persist: false });
   this.app.applyTheme(mp.theme, e.clientX, e.clientY, { persist: false });
   this.app.applyPalette(mp.palette, '', { persist: false });
   this.app.persistAppearancePatch?.({ theme: mp.theme, ui_skin: mp.skin, palette: mp.palette, custom_accent: '' });
   box.querySelectorAll('#apThemeSeg button').forEach((b) => b.classList.toggle('on', b.dataset.v === mp.theme));
   attachFluidSegSlider(box.querySelector('#apThemeSeg'));
   box.querySelectorAll('#apPaletteGrid .palette-swatch-btn').forEach((x) => x.classList.toggle('on', x.dataset.pal === mp.palette));
   box.querySelector('#apCustomColorBtn')?.classList.remove('on');
   syncDeskCustomPreview(mp.palette, '', mp.theme);
   syncDeskMoodHighlight();
  });
  bindSeg('#apThemeSeg', (v, ev) => {
   pickedTheme = v;
   this.app.applyTheme(v, ev?.clientX, ev?.clientY);
   if (pickedPalette !== 'custom') syncDeskCustomPreview(pickedPalette);
   syncDeskMoodHighlight();
  });
  const apFontRange = box.querySelector('#apFontSizeRange');
  const apFontVal = box.querySelector('#apFontSizeVal');
  if (apFontRange) syncRangeTrack(apFontRange);
  const setDeskFontSize = (nextVal) => {
   const clamped = Math.max(13, Math.min(18, Math.round(Number(nextVal) || 15)));
   pickedFontSize = clamped;
   fontSizeDirty = true;
   if (apFontRange) {
    apFontRange.value = String(clamped);
    syncRangeTrack(apFontRange);
   }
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
  if (apMathRange) syncRangeTrack(apMathRange);
  const setDeskMathScale = (nextVal) => {
   const clamped = Math.max(0.85, Math.min(1.35, Math.round((Number(nextVal) || 1.04) * 100) / 100));
   pickedMathScale = clamped;
   mathScaleDirty = true;
   if (apMathRange) {
    apMathRange.value = clamped.toFixed(2);
    syncRangeTrack(apMathRange);
   }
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
  box.querySelector('#apFloatingBall')?.addEventListener('change', (e) => {
   const on = Boolean(e.target.checked);
   this.app.persistInteractionPatch?.({ floating_ball: on });
   box.querySelector('#apGuideStyleFold')?.classList.toggle('hidden', !on);
   toast(isEnLang ? (on ? 'Floating quick ball enabled' : 'Floating quick ball disabled') : (on ? '已开启悬浮快捷球' : '已关闭悬浮快捷球'), '✓', 1500);
  });
  box.querySelector('#apAnimViewMorph')?.addEventListener('change', (e) => {
   const on = Boolean(e.target.checked);
   this.app.persistInteractionPatch?.({ anim_view_morph: on });
   toast(isEnLang ? (on ? 'Circular view transition enabled' : 'Switched to quick fade view transition') : (on ? '已开启页面切换圆反演转场' : '已切换为快速淡入切页'), '✓', 1400);
  });
  box.querySelector('#apAnimSidebarSlide')?.addEventListener('change', (e) => {
   const on = Boolean(e.target.checked);
   this.app.persistInteractionPatch?.({ anim_sidebar_slide: on });
   toast(isEnLang ? (on ? 'Smooth sidebar collapse enabled' : 'Instant sidebar snap enabled') : (on ? '已开启侧栏平滑展开折叠动画' : '已切换为侧栏即时收放'), '✓', 1400);
  });
  box.querySelector('#apAnimUiExpressive')?.addEventListener('change', (e) => {
   const on = Boolean(e.target.checked);
   this.app.persistInteractionPatch?.({ anim_ui_expressive: on });
   toast(isEnLang ? (on ? 'Expressive micro-animations enabled' : 'Minimalist micro-animations enabled') : (on ? '已开启界面弹性微交互动画' : '已切换为极简克制微交互'), '✓', 1400);
  });
  bindSeg('#apBootStyleSeg', (v) => {
   const nextStyle = ['ring', 'breath', 'off'].includes(v) ? v : 'ring';
   this.app.persistInteractionPatch?.({ boot_style: nextStyle });
   if (nextStyle !== 'off') replayBootVeil(nextStyle, { holdMs: 860 });
  });
  attachFluidSegSlider(box.querySelector('#apBootStyleSeg'));
  box.querySelector('#btnPreviewBootVeil')?.addEventListener('click', () => {
   const cur = box.querySelector('#apBootStyleSeg .on')?.dataset?.v || this.app?.interactionPrefs?.boot_style || 'ring';
   replayBootVeil(cur === 'off' ? 'ring' : cur, { holdMs: 960 });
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
   const startHex = resolveAccentPreviewHex(pickedPalette, pickedCustomAccent);
   openHsvColorPickerModal({
    initialHex: startHex,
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
   syncDeskCustomPreview(pickedPalette);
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
   const hint = box.querySelector('#apBgHintBadge');
   const card = box.querySelector('#apBgLiveCard');
   const st = describeBgMotionStatus(pickedMotif, pickedMotion, this._isMobileTarget());
   if (badge) badge.textContent = st.text;
   if (hint) {
    hint.textContent =
     pickedMotif === 'none'
      ? isEnLang ? 'Solid quiet paper' : '纯色静谧纸面'
      : pickedMotion >= 3
      ? isEnLang ? 'Move cursor to bend field' : '移入指针试玩实时跟随'
      : pickedMotion === 0
      ? isEnLang ? 'Static geometric lines' : '静止数学线稿'
      : isEnLang ? 'Live ambient motion' : '轻柔动态实时预览';
   }
   if (card) card.classList.toggle('is-follow', st.state === 'follow');
  };

  const mountBgLiveStage = () => {
   const cv = box.querySelector('#apBgLiveCanvas');
   if (!cv) return null;
   return mountBgLivePreviewCanvas(cv, () => ({
    motif: pickedMotif || 'inversion_grid',
    motion: pickedMotion,
    isMob: this._isMobileTarget(),
   }));
  };

  const bindDeskMotionSeg = () => {
   const segEl = box.querySelector('#apMotionSeg');
   if (!segEl) return;
   segEl.onclick = (e) => {
    const b = e.target.closest('button[data-v]');
    if (!b) return;
    segEl.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    pickedMotion = normalizeBgMotion(pickedMotif, Number(b.dataset.v), this._isMobileTarget());
    if (this.app?._applyMotionDatasets) {
     this.app._applyMotionDatasets(pickedMotif, pickedMotion, this._isMobileTarget());
    } else {
     document.documentElement.dataset.bgMotif = pickedMotif;
     document.documentElement.dataset.bgMotion = String(pickedMotion);
    }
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
  this._cleanupDeskBgPreview = mountBgLiveStage();
  syncDeskBgStatus();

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
   if (this.app?._applyMotionDatasets) {
    this.app._applyMotionDatasets(pickedMotif, pickedMotion, this._isMobileTarget());
   } else {
    document.documentElement.dataset.bgMotif = pickedMotif;
    document.documentElement.dataset.bgMotion = String(pickedMotion);
   }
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
   const nextFont = card.dataset.fontPick;
   if (!READING_FONT_PRESETS.some((f) => f.id === nextFont)) return;
   pickedFont = nextFont;
   document.body.dataset.font = pickedFont;
   document.documentElement.dataset.font = pickedFont;
   this.app.persistAppearancePatch?.({ font_body: pickedFont });
   box.querySelectorAll('#apFontCompareGrid .kw-font-cmp-card').forEach((c) => {
    const on = c === card;
    c.classList.toggle('on', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
    const tag = c.querySelector('.kw-font-cmp-tag');
    if (tag) tag.textContent = on ? t('set.in_use') : '';
   });
   const fp = READING_FONT_PRESETS.find((f) => f.id === pickedFont);
   const lbl = isEnLang ? (fp?.label_en || pickedFont) : (fp?.label || pickedFont);
   toast(isEnLang ? `Switched reading font to ${lbl}` : `已切换为${lbl}（全站阅读面已更新）`, '✓', 1500);
  });

  attachFluidSegSlider(box.querySelector('#apThemeSeg'));

  box.querySelector('#btnStudioEduPicker')?.addEventListener('click', () => {
   openOnboardingModal(this.app, () => this.renderPrefs(box, scope));
  });

  box.querySelector('#btnResetUserData')?.addEventListener('click', () => {
   this.openResetToDefaultModal();
  });

  box.querySelector('#btnExportCfg')?.addEventListener('click', async () => {
   const bundle = await api.get('/api/system/export-config');
   const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
   const a = document.createElement('a');
   a.href = URL.createObjectURL(blob);
   a.download = 'knowweave-config.json';
   a.click();
   toast('配置已导出（不含密钥）', '✓');
  });

  box.querySelector('#btnImportCfg')?.addEventListener('click', () => {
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
       await this.renderPrefs(box, scope);
      } catch (err) {
       toast(`JSON 解析失败: ${err.message}`, '✕');
      }
     };
    },
   });
  });
  enhanceSelects(box);
 }

 openResetToDefaultModal() {
  openModal({
   title: '恢复默认状态（保留 API 与 Token Plan）',
   width: 460,
   bodyHTML: `<div style="display:grid;gap:8px;line-height:1.65;font-size:13.5px">
    <p style="margin:0">将执行相当于“完全登出并恢复出厂默认”的清空操作：</p>
    <ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--ink-2)">
     <li>清空全部笔记、草稿、知识图谱、学习目标、题库、记忆、追踪日志与历史对话</li>
     <li>退出云端与局域网同步登录态，并把个人档案、学段方向与界面偏好恢复为初始默认</li>
    </ul>
    <div style="padding:8px 10px;border-radius:8px;background:var(--bg-subtle);border:1px solid var(--line);font-size:12.5px;color:var(--ink)">
     <strong>完整保留：</strong>你已配置的全部 AI 模型、Token Plan、任务路由与 API 密钥（含加密保险箱）都不会被删。
    </div>
   </div>`,
   footHTML: `<button type="button" class="btn ghost" id="cancelResetBtn">取消</button><button type="button" class="btn danger primary" id="confirmResetBtn">确认恢复默认状态</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#cancelResetBtn')?.addEventListener('click', () => close());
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
       await this.app.refreshDaily?.(true);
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
  if (isDesktopConnected() && Array.isArray(lp.rules) && lp.rules.length) {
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
      <b style="font-size:15px">分学科讲解习惯</b>
     </div>
     <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <label class="kw-habit-auto-toggle" title="对话中识别到某门课的稳定偏好时自动记入对应学科（不改动锁定项）">
       <span class="tiny" style="color:var(--ink-2)">自动微调</span>
       <span class="switch">
        <input type="checkbox" id="lpAutoAdaptToggle" ${autoAdapt ? 'checked' : ''}>
        <span class="track"></span>
       </span>
      </label>
      <button type="button" class="btn sm ghost" id="btnHabitDedupe" title="合并同一学科下语义重复的习惯">去重整理</button>
      <button type="button" class="btn sm ghost" id="btnProfileRollback">历史版本</button>
     </div>
    </div>

    <div id="lpSubjectTabs" class="kw-habit-subj-tabs" role="tablist" aria-label="按学科筛选习惯"></div>

    <div class="kw-habit-presets">
     <span class="tiny" id="lpPresetScopeHint">预设风格</span>
     <button type="button" class="btn sm" data-habit-pack="visual">直观图解</button>
     <button type="button" class="btn sm" data-habit-pack="code">工程代码</button>
     <button type="button" class="btn sm" data-habit-pack="math">数理推导</button>
     <button type="button" class="btn sm" data-habit-pack="socratic">启发追问</button>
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
     <input class="input" id="lpNewText" style="flex:1 1 200px;min-width:0" placeholder="添加讲解习惯…">
     <button type="button" class="btn primary" id="btnAddHabitRule">添加</button>
    </div>

    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center" id="lpQuickHabitChips">
     <span class="tiny" style="color:var(--ink-3)">快捷添加</span>
     ${[
      { label: '定义优先推导', subj: '数学', cat: '切入顺序', text: '先给严格定义与成立前提，再逐步推导，不需生活类比' },
      { label: '工程代码注释', subj: '嵌入式与C++', cat: '代码规范', text: '代码示例优先使用 C++17 与寄存器时序分析并附边界注释' },
      { label: '课后边界追问', subj: 'global', cat: '随堂检验', text: '每讲完一个核心概念追问一道易错边界小题' },
      { label: '先结论后细节', subj: 'global', cat: '表达形式', text: '先给精炼核心结论，再展开推导细节' },
     ]
      .map((item) => `<button type="button" class="btn sm ghost" data-lp-add-subj="${esc(item.subj)}" data-lp-add-cat="${esc(item.cat)}" data-lp-add-txt="${esc(item.text)}">+ ${esc(item.label)}</button>`)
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
     ...subjs
      .filter((s) => s === 'global' || countFor(s) > 0 || activeSubject === s)
      .map(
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
      title: '新增学科分组',
      width: 380,
      bodyHTML: `<input class="input" id="newHabitSubjInp" maxlength="24" placeholder="输入学科名称">`,
      footHTML: `<button type="button" class="btn primary" id="btnConfirmHabitSubj">添加</button>`,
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
    hintEl.textContent = activeSubject === 'all' ? '预设风格' : `${subjLabel(activeSubject)}预设`;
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
   const saved = await api.put('/api/learn/profile', payload).catch(() => null);
   if (isDesktopConnected() && saved?.prefs?.rules && Array.isArray(saved.prefs.rules)) {
    habitRules = saveLocalLearnRules(saved.prefs.rules);
    renderSubjectControls();
    renderHabitRules();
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
    meterEl.textContent = getUiLang() === 'en'
     ? `Enabled ${enabledCount} / ${habitRules.length} · Locked ${pinnedCount}`
     : `已启用 ${enabledCount} / ${habitRules.length} 条 · 已锁定 ${pinnedCount} 条`;
   }

   const visibleEntries = habitRules
    .map((r, idx) => ({ r, idx }))
    .filter(({ r }) => activeSubject === 'all' || normSubj(r.subject) === activeSubject);

   if (!visibleEntries.length) {
    listHost.innerHTML = `<div class="empty-state" style="padding:18px">${activeSubject === 'all' ? '暂无讲解习惯条目' : `“${esc(subjLabel(activeSubject))}”暂无专属习惯，默认沿用通用底线`}</div>`;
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
       <textarea class="textarea kw-habit-ta" rows="2" data-h-text="${idx}" placeholder="输入讲解习惯说明…">${esc(r.text || '')}</textarea>
       ${metaBits.length ? `<div class="kw-habit-meta">${metaBits.join('')}</div>` : ''}
      </div>
      <div class="kw-habit-acts">
       <button type="button" class="icon-btn sm kw-habit-pin ${isPinned ? 'is-pinned' : ''}" data-h-pin="${idx}" title="${isPinned ? '解锁习惯' : '锁定习惯'}" aria-label="${isPinned ? '解锁习惯' : '锁定习惯'}">${lockSvg(isPinned)}</button>
       <button type="button" class="icon-btn sm" data-h-up="${idx}" ${idx === 0 ? 'disabled' : ''} title="上移" aria-label="上移">${ICONS.arrowUp}</button>
       <button type="button" class="icon-btn sm" data-h-down="${idx}" ${idx === habitRules.length - 1 ? 'disabled' : ''} title="下移" aria-label="下移">${ICONS.down}</button>
       <button type="button" class="icon-btn sm danger" data-h-del="${idx}" title="删除" aria-label="删除">${ICONS.close}</button>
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
      const rowEl = cb.closest('.kw-habit-item');
      if (rowEl) {
       rowEl.classList.toggle('is-on', cb.checked);
       rowEl.classList.toggle('is-off', !cb.checked);
      }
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
   if (!isDesktopConnected()) {
    const seen = new Set();
    const deduped = [];
    let removed = 0;
    for (const r of habitRules) {
     const k = `${normSubj(r.subject)}::${String(r.text || '').trim().toLowerCase().replace(/[\s，。、；;！!？?]+/g, '')}`;
     if (seen.has(k) && !r.pinned) {
      removed += 1;
      continue;
     }
     seen.add(k);
     deduped.push(r);
    }
    habitRules = saveLocalLearnRules(deduped);
    await syncHabitsToBackend(true);
    renderSubjectControls();
    renderHabitRules();
    toast(removed > 0 ? `已合并去重 ${removed} 条重复习惯` : '当前习惯清单已经很精炼，无重复项', '✓');
    return;
   }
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
   <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:10px">
    <div>
     <h2 style="margin:0;font-size:17px">${isMobStack ? '运行状态与诊断' : '系统状态与诊断'}</h2>
     <div class="tiny" style="margin-top:2px;color:var(--ink-3)">${isMobStack ? '连上电脑后自动启用本机加速与代码编译' : '本地引擎状态、用量统计与脱敏故障诊断'}</div>
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap">
     <button type="button" class="btn sm ghost" id="btnStackOpenAbout">${isEn ? 'About & Updates →' : '关于与更新 →'}</button>
     <button type="button" class="btn sm" id="btnStackOpenRepair">${isEn ? 'Repair Center' : '修复中心'}</button>
     <button type="button" class="btn sm" id="btnStackExportDiag">${isEn ? 'Export Diagnostics' : '导出诊断'}</button>
     <button type="button" class="btn sm" id="btnRerunBench">${isEn ? 'Re-run Benchmark' : '重测基准'}</button>
    </div>
   </div>

   <div class="grid-3" style="margin-bottom:14px">
    <div class="card" style="padding:12px 14px">
     <div class="tiny">累计调用与估算</div>
     <div style="font-size:19px;font-weight:650;margin-top:4px" class="mono">${usage.total?.calls || 0} 次 · $${Number(usage.total?.cost || 0).toFixed(4)}</div>
     <div class="tiny mono" style="margin-top:4px;color:var(--ink-3)">今日 $${Number(usage.today?.today_cost || 0).toFixed(4)} · 入 ${(usage.total?.tin || 0).toLocaleString()} / 出 ${(usage.total?.tout || 0).toLocaleString()}</div>
    </div>
    <div class="card" style="padding:12px 14px">
     <div class="tiny">本地向量检索核</div>
     <div style="font-size:19px;font-weight:650;margin-top:4px;color:var(--ok)">${bench.native_loaded ? `${bench.speedup_vs_py}× 加速` : '兼容模式'}</div>
     <div class="tiny mono" style="margin-top:4px;color:var(--ink-3)">检索耗时 <b>${bench.kernel_ms} ms</b> · SQLite v${esc(String(schemaVer))}</div>
    </div>
    <div class="card" style="padding:12px 14px">
     <div class="tiny">分词与预算内核</div>
     <div style="font-size:19px;font-weight:650;margin-top:4px;color:var(--accent)">${bench.token_speedup_vs_py || 45}× 加速</div>
     <div class="tiny mono" style="margin-top:4px;color:var(--ink-3)">扫描 <b>${bench.token_scan_ms ?? 0.05} ms</b> · 完整性 ${esc(String(quickCheck))}</div>
    </div>
   </div>

   <div class="card" id="kwDiagCrashBundleCard" style="margin-bottom:14px;padding:13px 15px;display:grid;gap:10px">
    <div class="row-between" style="flex-wrap:wrap;gap:8px">
     <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <b style="font-size:14px">${isEn ? 'Diagnostics & Recovery' : '脱敏诊断包与自愈'}</b>
      <span class="chip ${safeActive ? 'warn' : 'ok'}" id="kwDiagSafeModeBadge">${
       isEn ? (safeActive ? 'Safe Recovery Mode' : 'Healthy') : safeActive ? '安全修复模式' : '运行正常'
      }</span>
      <span class="chip">${isEn ? 'Zero Telemetry' : '零后台遥测'}</span>
     </div>
     <div style="display:flex;gap:6px;flex-wrap:wrap">
      <button type="button" class="btn sm primary" id="btnExportCrashBundle">${isEn ? 'Export Crash Bundle (.zip)' : '导出脱敏故障包 (.zip)'}</button>
      <button type="button" class="btn sm" id="btnDiagOpenRepair">${isEn ? 'Repair Tools' : '修复工具'}</button>
      ${
       safeActive
        ? `<button type="button" class="btn sm" id="btnDiagOneClickHeal">${isEn ? 'One-Click Self-Heal' : '一键自愈'}</button>
           <button type="button" class="btn sm" id="btnDiagExitSafe">${isEn ? 'Exit Safe Mode' : '退出安全模式'}</button>`
        : ''
      }
     </div>
    </div>
    <div class="tiny" style="color:var(--ink-2);line-height:1.55">
     ${
      isEn
       ? 'Manual local export only: strips note contents, private vault, chat logs, API keys, and local paths before zipping.'
       : '仅手动点击时纯本地导出，自动剔除笔记、对话、API 密钥与本机路径，绝不自动上传。'
     }
    </div>
    <div class="tiny mono" style="color:var(--ink-3)">
     ${
      isEn
       ? `Unready boots: ${Number(bgState.consecutiveFailures || 0)} · Paused plugins: ${pausedCustomCnt} · SQLite v${esc(String(schemaVer))}`
       : `未就绪启动 ${Number(bgState.consecutiveFailures || 0)} 次 · 暂停插件 ${pausedCustomCnt} 个 · 轨迹 ${Array.isArray(traces) ? traces.length : 0} 条`
     }
    </div>
   </div>

   <details class="card kw-set-fold" style="margin-bottom:14px;padding:0;overflow:hidden">
    <summary>
     <b style="font-size:13.5px;color:var(--ink)">底层加速引擎明细</b>
     <span class="tiny" style="margin-left:auto">${(bench.stack || []).length} 层引擎</span>
    </summary>
    <div class="kw-set-fold-body" style="padding:4px 14px 12px">
     <div class="kw-table-wrap" style="margin:6px 0 0">
      <table class="kw-table">
       <thead>
        <tr>
         <th>语言与引擎层</th>
         <th>职责</th>
         <th>实测指标</th>
         <th align="center">状态</th>
        </tr>
       </thead>
       <tbody>
        ${(bench.stack || [])
         .map(
          (s) => `<tr>
           <td><b class="mono" style="font-size:12.3px">${esc(s.lang)}</b></td>
           <td>${esc(s.role)}</td>
           <td class="mono tiny">${esc(s.metric || '已就绪')}</td>
           <td align="center"><span class="chip ${s.active ? 'ok' : ''}">${s.active ? '运行中' : '兼容'}</span></td>
          </tr>`
         )
         .join('')}
       </tbody>
      </table>
     </div>
    </div>
   </details>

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
  box.querySelector('#btnStackOpenAbout')?.addEventListener('click', () => this.show('about'));
  box.querySelector('#btnStackOpenRepair')?.addEventListener('click', () => openRepairModeModal(this.app));
  box.querySelector('#btnStackExportDiag')?.addEventListener('click', () => exportSanitizedCrashBundle(this.app));
  box.querySelector('#btnExportCrashBundle')?.addEventListener('click', () => exportSanitizedCrashBundle(this.app));
  box.querySelector('#btnDiagOpenRepair')?.addEventListener('click', () => openRepairModeModal(this.app));
  box.querySelector('#btnDiagOneClickHeal')?.addEventListener('click', () => oneClickSelfHeal(this.app));
  box.querySelector('#btnDiagExitSafe')?.addEventListener('click', () => exitSafeMode({ restorePlugins: true }));
 }

 /* ==================== 13. 独立「快捷键」设置页（复用 shortcuts.js 单一真源） ==================== */
 async renderShortcuts(box) {
  const isEn = getUiLang() === 'en';
  box.innerHTML = `
   <div class="kw-about-page" id="kwShortcutsPage">
    <div class="kw-shortcuts-page-head">
     <input class="input" id="stShortcutsFilter" placeholder="${esc(isEn ? 'Search shortcuts or actions…' : '搜索快捷键或操作…')}" autocomplete="off">
    </div>
    <div id="stShortcutsBody">${renderShortcutsListHTML('')}</div>
   </div>
  `;
  const inp = box.querySelector('#stShortcutsFilter');
  const body = box.querySelector('#stShortcutsBody');
  inp?.addEventListener('input', () => {
   if (body) body.innerHTML = renderShortcutsListHTML(inp.value);
  });
 }

 /* ==================== 14. 独立「关于知络」设置页（居中徽标 + 克制 SectionRow 列表 + 开源许可） ==================== */
 _openBrandReplayOverlay(versionLabel) {
  const isEn = getUiLang() === 'en';
  const existing = document.getElementById('kwBrandReplayOverlay');
  existing?.remove();

  const overlay = document.createElement('div');
  overlay.id = 'kwBrandReplayOverlay';
  overlay.className = 'kw-brand-replay-overlay';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');
  overlay.setAttribute('aria-label', isEn ? 'KnowWeave Brand Showcase' : '知络品牌展示');
  overlay.innerHTML = `
   <div class="kw-brand-replay-top">
    <button type="button" class="btn sm ghost" id="btnBrandReplayClose">← ${esc(isEn ? 'Back' : '返回')}</button>
   </div>
   <div class="kw-brand-replay-center">
    <div id="kwBrandReplayStage">${renderLayeredBrandSVG({ size: 120, animated: true })}</div>
    <div class="kw-about-wordmark is-lg">
     <strong>${esc(isEn ? 'KnowWeave' : '知络')}</strong>
     <span>${esc(isEn ? 'Study Workbench' : 'KnowWeave')}</span>
    </div>
    <div class="kw-about-version mono">${esc(versionLabel)}</div>
   </div>
  `;
  document.body.appendChild(overlay);

  let popLayer = null;
  let brandCtrl = null;
  const closeOverlay = () => {
   brandCtrl?.destroy?.();
   const p = popLayer;
   popLayer = null;
   p?.({ restore: true });
   overlay.classList.add('is-closing');
   window.setTimeout(() => overlay.remove(), isReducedMotion() ? 40 : 120);
  };

  const stage = overlay.querySelector('#kwBrandReplayStage');
  brandCtrl = mountBrandIntro(stage, { autoPlay: true, replayOnClick: true });
  overlay.querySelector('#btnBrandReplayClose')?.addEventListener('click', closeOverlay);
  popLayer = pushOverlayLayer({
   id: 'kw-brand-replay',
   element: overlay,
   onClose: closeOverlay,
   trapFocus: true,
   restoreFocus: true,
   isModal: true,
  });
 }

 async renderAbout(box) {
  const [aboutInfo, diagStatus] = await Promise.all([
   fetchAboutInfo(),
   isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/system/diagnostics/status').catch(() => null),
  ]);

  const isEn = getUiLang() === 'en';
  const isMobileUpdateEnv = isNativeMobileShell() || isMobileUnconfigured();
  const updaterPrefs = readUpdaterPrefs();
  const cachedUpdate = getCachedUpdateInfo();
  const curVersion = getCurrentAppVersion(aboutInfo);
  const runtimeModeLabel =
   aboutInfo?.python_mode || aboutInfo?.is_dev
    ? formatRuntimeModeBadge(aboutInfo?.python_mode || 'dev')
    : isMobileUpdateEnv
    ? isEn
      ? 'Mobile Standalone'
      : '手机独立运行'
    : formatRuntimeModeBadge('');
  const releaseHref = resolveSafeReleaseHref(cachedUpdate, aboutInfo);
  const versionLine = `v${curVersion}${runtimeModeLabel ? ` · ${runtimeModeLabel}` : ''}`;
  const envSummary =
   aboutInfo
    ? `${aboutInfo.platform || (typeof navigator !== 'undefined' ? navigator.platform : 'Desktop')} · Python ${aboutInfo.python_version || '-'} · SQLite v${diagStatus?.sqlite_user_version ?? '-'}`
    : isMobileUpdateEnv
    ? `${isEn ? 'Android / Mobile Standalone' : '手机端独立运行'} · v${curVersion}`
    : `${typeof navigator !== 'undefined' ? navigator.platform : 'Desktop'} · v${curVersion}`;

  box.innerHTML = `
   <div class="kw-about-page" id="kwAboutUpdateCard">
    <div class="kw-about-hero">
     <button type="button" class="kw-about-hero-emblem" id="kwAboutBrandHost" title="${isEn ? 'Click to replay brand emblem' : '点击重播知络品牌动画'}" aria-label="${isEn ? 'KnowWeave brand emblem' : '知络品牌徽标'}">
      ${renderLayeredBrandSVG({ size: 84 })}
     </button>
     <div class="kw-about-wordmark">
      <strong>${isEn ? 'KnowWeave' : '知络'}</strong>
      <span>${isEn ? 'Study Workbench' : 'KnowWeave'}</span>
     </div>
     <div class="kw-about-version mono">${esc(versionLine)}</div>
    </div>

    <div class="kw-about-rows">
     <div class="kw-about-row is-first">
      <div class="kw-about-row-main">
       <div class="kw-about-row-title">${isEn ? 'Software Update' : '检查更新'}</div>
       <div class="kw-about-row-desc">${
        isMobileUpdateEnv
         ? isEn
           ? 'Checks official GitHub Releases directly; supports in-app Android APK install and stays silent in airgapped offline mode.'
           : '直接查询 GitHub 官方版本发布；支持应用内下载 Android 安装包，纯断网模式自动零外发。'
         : isEn
         ? 'Signed Ed25519 manifest check; respects airgapped offline mode.'
         : '支持 Ed25519 清单验签；纯断网模式下自动零外发。'
       }</div>
      </div>
      <div class="kw-about-row-act">
       <button type="button" class="btn sm primary" id="btnCheckUpdates">${isEn ? 'Check Now' : '检查更新'}</button>
      </div>
     </div>
     <div class="kw-update-result-box" id="kwUpdateResultBox"></div>

     <div class="kw-about-row">
      <div class="kw-about-row-main">
       <div class="kw-about-row-title">${isEn ? 'Preview Updates' : '接收预览版更新'}</div>
       <div class="kw-about-row-desc">${
        isEn
         ? 'Receive early pre-release builds from the preview update channel.'
         : '订阅预览通道，提前体验新功能与界面改进。'
       }</div>
      </div>
      <div class="kw-about-row-act">
       <label class="switch"><input type="checkbox" id="chkPreviewUpdates" ${updaterPrefs.previewChannel ? 'checked' : ''}><span class="track"></span></label>
      </div>
     </div>

     <div class="kw-about-row">
      <div class="kw-about-row-main">
       <div class="kw-about-row-title">${isEn ? 'Replay Brand Intro' : '重播品牌开场动画'}</div>
       <div class="kw-about-row-desc">${
        isEn
         ? 'Play the 5-layer KnowWeave vector orbital showcase without disturbing your workspace.'
         : '全屏重播一次知络开场动画，不会打断当前页面内容。'
       }</div>
      </div>
      <div class="kw-about-row-act">
       <button type="button" class="btn sm" id="btnAboutReplayBrand">${isEn ? 'Play' : '播放'}</button>
      </div>
     </div>

     <div class="kw-about-row">
      <div class="kw-about-row-main">
       <div class="kw-about-row-title">${isEn ? 'Diagnostics & Environment' : '环境与诊断信息'}</div>
       <div class="kw-about-row-desc mono">${esc(envSummary)}</div>
      </div>
      <div class="kw-about-row-act">
       <button type="button" class="btn sm" id="btnCopyDiagSummary" style="min-width:116px">${isEn ? 'Copy Diagnostics' : '复制诊断摘要'}</button>
       <button type="button" class="btn sm ghost" id="btnAboutExportCrash">${isEn ? 'Export (.zip)' : '导出故障包'}</button>
      </div>
     </div>
    </div>

    <div class="kw-about-section">
     <div class="kw-about-section-hd">${isEn ? 'Credits & Licenses' : '致谢与开源许可'}</div>
     <div class="kw-about-rows">
      <div class="kw-about-row is-first is-stack">
       <div class="kw-about-row-title">${isEn ? 'Open Source Ecosystem' : '核心开源生态'}</div>
       <div class="kw-about-row-desc">FastAPI, Uvicorn, SQLite FTS5, KaTeX, DOMPurify, Highlight.js, Capacitor, WebView2, Pyodide, Cryptography</div>
      </div>
      <div class="kw-about-row is-stack">
       <div class="kw-about-row-title">${isEn ? 'Typography & Font Licenses' : '排版与字体许可'}</div>
       <div class="kw-about-row-desc">Inter (SIL OFL) · JetBrains Mono (SIL OFL) · Source Han / HarmonyOS Sans CJK fallback stack</div>
      </div>
      <div class="kw-about-row">
       <div class="kw-about-row-main">
        <div class="kw-about-row-title">${isEn ? 'Releases & Changelog' : '发行说明与版本记录'}</div>
        <div class="kw-about-row-desc">${isEn ? 'Download Windows Setup, portable archive, or Android APK from GitHub Releases.' : '查看完整更新日志，或下载 Windows 安装包、绿色便携包与 Android APK。'}</div>
       </div>
       <div class="kw-about-row-act">
        <a class="btn sm ghost" href="${esc(releaseHref)}" target="_blank" rel="noopener noreferrer">${isEn ? 'GitHub Releases ↗' : '前往发布页 ↗'}</a>
       </div>
      </div>
     </div>
    </div>

    <div class="kw-about-dedication">
     ${isEn ? 'Built for deep understanding and lasting knowledge · Local-first, yours to keep.' : '为真正学懂和长期积累而做 · 本地优先，资料留在你自己的设备里。'}
    </div>
   </div>
  `;

  const brandHost = box.querySelector('#kwAboutBrandHost');
  if (brandHost) {
   const brandCtrl = mountBrandIntro(brandHost, { autoPlay: false, replayOnClick: false });
   brandHost.addEventListener('click', () => brandCtrl.play());
  }

  box.querySelector('#btnAboutReplayBrand')?.addEventListener('click', () => {
   this._openBrandReplayOverlay(versionLine);
  });

  box.querySelector('#btnAboutExportCrash')?.addEventListener('click', () => {
   exportSanitizedCrashBundle(this.app);
  });

  const updBox = box.querySelector('#kwUpdateResultBox');
  if (this._aboutUpdatePollTimer) {
   clearInterval(this._aboutUpdatePollTimer);
   this._aboutUpdatePollTimer = 0;
  }
  if (typeof this._aboutUpdateUnsub === 'function') {
   this._aboutUpdateUnsub();
   this._aboutUpdateUnsub = null;
  }
  const _fmtUpdSize = (bytes) => {
   const n = Number(bytes || 0);
   if (!n || n <= 0) return '';
   if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 102400 ? 1 : 0)} KB`;
   return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  };
  const _fmtUpdSpeed = (bps) => {
   const n = Number(bps || 0);
   if (!n || n <= 0) return '';
   if (n < 1024) return `${Math.round(n)} B/s`;
   if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 102400 ? 1 : 0)} KB/s`;
   return `${(n / (1024 * 1024)).toFixed(2)} MB/s`;
  };
  const _fmtUpdEta = (sec) => {
   if (sec === null || sec === undefined || !Number.isFinite(Number(sec)) || Number(sec) < 0) return '';
   const s = Math.max(1, Math.round(Number(sec)));
   if (s < 60) return isEn ? `~${s}s left` : `约 ${s} 秒`;
   const m = Math.floor(s / 60);
   const rem = s % 60;
   return isEn ? `~${m}m ${rem}s left` : `约 ${m} 分 ${rem} 秒`;
  };
  const _isUpdJobActive = (job) => Boolean(job && ['queued', 'downloading', 'verifying', 'preparing', 'installing'].includes(job.status));
  const _stopUpdPoll = () => {
   if (this._aboutUpdatePollTimer) {
    clearInterval(this._aboutUpdatePollTimer);
    this._aboutUpdatePollTimer = 0;
   }
  };
  let _activeInfoForPanel = null;

  const _syncStageBtnState = (job) => {
   const stageBtn = updBox?.querySelector('#btnStageDesktopUpdate');
   const apkBtn = updBox?.querySelector('#btnStageAndroidApk');
   const targetBtn = job?.is_apk ? apkBtn || stageBtn : stageBtn || apkBtn;
   if (!targetBtn) return;
   const isApkBtn = targetBtn.id === 'btnStageAndroidApk';
   if (!job) {
    targetBtn.disabled = false;
    targetBtn.textContent = isApkBtn ? (isEn ? 'Download & Install (.apk)' : '下载并安装新版 (.apk)') : isEn ? 'Download & Stage Update' : '下载并准备更新';
    return;
   }
   if (_isUpdJobActive(job)) {
    targetBtn.disabled = true;
    const pct = Math.max(0, Math.min(100, Math.round(Number(job.pct || 0))));
    targetBtn.textContent =
     job.phase === 'verifying'
      ? isEn ? 'Verifying…' : '正在校验…'
      : job.phase === 'installing'
      ? isEn ? 'Installing…' : '唤起安装…'
      : job.phase === 'preparing'
      ? isEn ? 'Preparing…' : '生成脚本…'
      : isEn ? `Downloading ${pct}%` : `下载中 ${pct}%`;
   } else if (job.status === 'done' || job.status === 'ready') {
    targetBtn.disabled = false;
    targetBtn.textContent = isApkBtn ? (isEn ? 'Install Now' : '立即安装') : isEn ? 'Update Staged' : '已准备就绪';
   } else if (job.status === 'permission_required') {
    targetBtn.disabled = false;
    targetBtn.textContent = isEn ? 'Install Now' : '立即安装';
   } else {
    targetBtn.disabled = false;
    targetBtn.textContent = isEn ? 'Retry Download' : '重试下载';
   }
  };

  const renderTransferCard = (job, info) => {
   const host = updBox?.querySelector('#kwUpdateTransferHost');
   if (!host) return;
   if (!job) {
    host.innerHTML = '';
    _syncStageBtnState(null);
    return;
   }
   const isApk = Boolean(job.is_apk);
   const active = _isUpdJobActive(job);
   const isPermReq = job.status === 'permission_required' || job.phase === 'permission_required';
   const isReady = job.status === 'ready' || job.phase === 'ready';
   const isDone = job.status === 'done' || isReady;
   const isErr = job.status === 'error';
   const isCancelled = job.status === 'cancelled';
   const pct = isDone || isPermReq ? 100 : Math.max(0, Math.min(100, Math.round(Number(job.pct || 0))));
   const phaseMap = {
    queued: isEn ? 'Queued for download' : '正在排队准备下载',
    downloading: isApk
     ? isEn ? 'Downloading Android package (.apk)' : '正在下载 Android 安装包 (.apk)'
     : isEn ? 'Downloading update package' : '正在下载更新包',
    verifying: isApk
     ? isEn ? 'Verifying APK integrity (SHA-256)' : '正在校验安装包完整性（SHA-256）'
     : isEn ? 'Verifying SHA-256 integrity' : '正在校验完整性（SHA-256）',
    preparing: isEn ? 'Generating safe apply script' : '正在生成安全更新脚本',
    installing: isEn ? 'Launching system installer' : '正在唤起系统安装器',
    permission_required: isEn ? 'Install permission required' : '需要开启“安装未知应用”权限',
    ready: isEn ? 'APK ready to install' : '安装包已准备就绪',
    done: isApk
     ? isEn ? 'APK ready to install' : '安装包已准备就绪'
     : isEn ? 'Update ready to apply' : '更新包已准备就绪',
    cancelled: isEn ? 'Download cancelled' : '下载已取消',
    error: isEn ? 'Update download failed' : '更新下载失败',
   };
   const stageTitle = phaseMap[job.phase || job.status] || phaseMap[job.status] || (isEn ? 'Processing update' : '正在处理更新');
   const doneTxt = _fmtUpdSize(job.bytes_done);
   const totalTxt = _fmtUpdSize(job.bytes_total);
   const sizePair = doneTxt && totalTxt ? `${doneTxt} / ${totalTxt}` : doneTxt || totalTxt || '';
   const speedTxt = active && job.phase === 'downloading' ? _fmtUpdSpeed(job.speed_bps) : '';
   const etaTxt = active && job.phase === 'downloading' ? _fmtUpdEta(job.eta_sec) : '';
   const mirrorTxt = String(job.mirror_label || '').trim();
   const shaFull = String(job.sha256 || job.result?.sha256 || info?.android_sha256 || info?.sha256 || '').trim();
   const shaShort = shaFull ? shaFull.slice(0, 12) : '';
   const metricsParts = [];
   if (sizePair) metricsParts.push(sizePair);
   if (speedTxt) metricsParts.push(speedTxt);
   if (etaTxt) metricsParts.push(etaTxt);
   if (job.phase === 'verifying') {
    metricsParts.push(isApk ? (isEn ? 'Checking APK SHA-256…' : '正在核验安装包 SHA-256…') : isEn ? 'Checking SHA-256 & archive safety…' : '正在核验 SHA-256 与压缩包安全路径…');
   }
   const cardTone = isDone ? 'is-done' : isErr ? 'is-err' : isCancelled ? 'is-cancelled' : '';
   const barTone = isDone ? 'is-done' : isErr ? 'is-err' : '';

   host.innerHTML = `
    <div class="kw-update-transfer-card ${cardTone}" id="kwUpdateTransferCard">
     <div class="kw-upd-tc-hd">
      <div class="kw-upd-tc-title-wrap">
       <b class="kw-upd-tc-title">${esc(stageTitle)}</b>
       ${mirrorTxt ? `<span class="kw-dl-mirror-pill">${esc(mirrorTxt)}</span>` : ''}
      </div>
      <span class="kw-upd-tc-pct kw-num">${pct}%</span>
     </div>
     <div class="kw-dl-rail" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100">
      <div class="kw-dl-bar ${barTone}" style="width:${pct}%"></div>
     </div>
     ${
      metricsParts.length
       ? `<div class="kw-dl-metrics kw-num">${metricsParts.map((p) => `<span>${esc(p)}</span>`).join('<span class="kw-dl-sep">·</span>')}</div>`
       : ''
     }
     ${
      isPermReq
       ? `<div class="tiny" style="color:var(--warn)">${
          isEn
           ? 'Allow KnowWeave to install unknown apps first, then return here and tap Install Now.'
           : '请先允许知络安装未知来源应用，授权后回来点“立即安装”。'
         }</div>`
       : ''
     }
     ${
      isDone
       ? `<div class="kw-upd-tc-done-note">
           ${shaShort ? `<span class="chip ok kw-upd-tc-sha">SHA-256 ${esc(shaShort)}…</span>` : ''}
           <span class="tiny">${
            isApk
             ? isEn
               ? 'APK downloaded and verified. Tap Install Now if the Android installer did not open automatically.'
               : '安装包已下载完成，若系统安装界面未自动弹出，点击下方“立即安装”即可升级。'
             : isEn
             ? 'Verified and staged safely. Close KnowWeave and run the staged apply script to finish upgrading.'
             : '已完成 SHA-256 校验并安全暂存；退出知络后运行暂存目录中的更新脚本即可完成升级。'
           }</span>
          </div>`
       : ''
     }
     ${
      isErr || isCancelled
       ? (() => {
          const rawMsg = String(job.error_message || '').trim();
          const rawCode = String(job.error_code || (/^err_[a-z0-9_]+$/i.test(rawMsg) ? rawMsg : '')).trim();
          const noteText = isCancelled
           ? isEn
             ? 'Download was cancelled and temporary files were removed.'
             : '已取消下载并清理临时文件。'
           : (rawCode || rawMsg
              ? formatApiError({ error_code: rawCode || undefined, detail: rawMsg })
              : '') || (isEn ? 'Failed to download update package.' : '下载更新包失败，请重试或前往发布页手动下载。');
          return `<div class="tiny" style="color:${isErr ? 'var(--err)' : 'var(--ink-2)'}">${esc(noteText)}</div>`;
         })()
       : ''
     }
     <div class="kw-upd-tc-acts">
      ${
       active && job.phase !== 'installing'
        ? `<button type="button" class="btn sm ghost" id="btnCancelDesktopUpdate">${isEn ? 'Cancel Download' : '取消下载'}</button>`
        : ''
      }
      ${
       isPermReq
        ? `<button type="button" class="btn sm primary" id="btnOpenAndroidInstallPerm">${isEn ? 'Open Permission Settings' : '去开启权限'}</button>
           <button type="button" class="btn sm" id="btnInstallStagedApk">${isEn ? 'Install Now' : '立即安装'}</button>`
        : ''
      }
      ${
       isApk && (isDone || job.phase === 'installing')
        ? `<button type="button" class="btn sm primary" id="btnInstallStagedApk">${isEn ? 'Install Now' : '立即安装'}</button>`
        : ''
      }
      ${
       isErr || isCancelled
        ? `<button type="button" class="btn sm primary" id="btnRetryDesktopUpdate">${isEn ? 'Retry Download' : '重试下载'}</button>`
        : ''
      }
     </div>
    </div>`;

   _syncStageBtnState(job);

   host.querySelector('#btnCancelDesktopUpdate')?.addEventListener('click', async (ev) => {
    const cbtn = ev.currentTarget;
    cbtn.disabled = true;
    try {
     const cancelled = isApk ? cancelAndroidApkUpdate(job.job_id) : await cancelDesktopUpdateStage(job.job_id);
     _stopUpdPoll();
     renderTransferCard(cancelled || { ...job, status: 'cancelled', phase: 'cancelled' }, info);
     toast(isEn ? 'Update download cancelled' : '已取消本次更新包下载', '·', 2800);
    } catch (err) {
     cbtn.disabled = false;
     toast(err?.message || (isEn ? 'Failed to cancel update download' : '取消下载失败'), '✕', 3200);
    }
   });
   host.querySelector('#btnOpenAndroidInstallPerm')?.addEventListener('click', () => {
    openAndroidInstallSettings();
   });
   host.querySelector('#btnInstallStagedApk')?.addEventListener('click', () => {
    const ok = installStagedAndroidApk(job.apk_file || info?.apk_name || '');
    if (!ok) {
     toast(isEn ? 'Please enable install permission first and try again' : '请先允许“安装未知应用”权限后再点安装', '△', 3400);
    }
   });
   host.querySelector('#btnRetryDesktopUpdate')?.addEventListener('click', () => {
    if (!info) return;
    if (isApk) startAndroidApkTransfer(info);
    else startUpdateTransfer(info);
   });
  };

  const startAndroidApkTransfer = (info) => {
   if (!info) return;
   try {
    const job = startAndroidApkUpdate(info);
    if (job) renderTransferCard(job, info);
   } catch (err) {
    toast(err?.message || (isEn ? 'Failed to start Android APK download' : '启动 Android 安装包下载失败，可点击前往发布页手动下载'), '✕', 4600);
   }
  };

  this._aboutUpdateUnsub = subscribeUpdateStageJob((job, meta) => {
   if (!updBox || !updBox.isConnected) {
    if (typeof this._aboutUpdateUnsub === 'function') {
     this._aboutUpdateUnsub();
     this._aboutUpdateUnsub = null;
    }
    return;
   }
   if (job?.is_apk) {
    renderTransferCard(job, _activeInfoForPanel || meta);
   }
  });

  const _startUpdPolling = (jobId, info) => {
   _stopUpdPoll();
   let inFlight = false;
   const tick = async () => {
    const host = updBox?.querySelector('#kwUpdateTransferHost');
    if (!host || !host.isConnected) {
     _stopUpdPoll();
     return;
    }
    if (inFlight) return;
    inFlight = true;
    try {
     const nextJob = await pollDesktopUpdateStage(jobId);
     if (!host.isConnected) {
      _stopUpdPoll();
      return;
     }
     if (nextJob) {
      renderTransferCard(nextJob, info);
      if (!_isUpdJobActive(nextJob)) {
       _stopUpdPoll();
       if (nextJob.status === 'done' && this._lastNotifiedUpdateJobId !== nextJob.job_id) {
        this._lastNotifiedUpdateJobId = nextJob.job_id;
        const stageBtn = updBox?.querySelector('#btnStageDesktopUpdate');
        if (stageBtn) flashButtonConfirm(stageBtn, isEn ? 'Staged' : '已准备就绪', { durationMs: 2600 });
        toast(
         isEn
          ? `Update v${nextJob.version || info?.latest_version || ''} verified (SHA-256) and staged. Run the apply script after closing KnowWeave.`
          : `新版本 v${nextJob.version || info?.latest_version || ''} 已完成 SHA-256 校验并暂存，退出软件后运行暂存目录中的更新脚本即可完成升级。`,
         '✓',
         5600
        );
       }
      }
     }
    } catch (err) {
     // 遇到 404 任务丢失等终态错误时停止轮询
     if (err?.status === 404) {
      _stopUpdPoll();
     }
    } finally {
     inFlight = false;
    }
   };
   this._aboutUpdatePollTimer = window.setInterval(tick, 400);
  };

  const startUpdateTransfer = async (info) => {
   if (!info) return;
   const stageBtn = updBox?.querySelector('#btnStageDesktopUpdate');
   if (stageBtn) {
    const prevW = stageBtn.getBoundingClientRect().width;
    if (prevW > 0) stageBtn.style.minWidth = `${Math.ceil(prevW)}px`;
    stageBtn.disabled = true;
    stageBtn.textContent = isEn ? 'Starting…' : '准备下载…';
   }
   try {
    const job = await startDesktopUpdateStage(info);
    if (job && job.job_id) {
     renderTransferCard(job, info);
     if (_isUpdJobActive(job)) {
      _startUpdPolling(job.job_id, info);
     } else if (job.status === 'done') {
      this._lastNotifiedUpdateJobId = job.job_id;
      if (stageBtn) flashButtonConfirm(stageBtn, isEn ? 'Staged' : '已准备就绪', { durationMs: 2600 });
      toast(
       isEn
        ? `Update v${job.version || info.latest_version} verified (SHA-256) and staged.`
        : `新版本 v${job.version || info.latest_version} 已完成 SHA-256 校验并暂存。`,
       '✓',
       5200
      );
     }
     return;
    }
    throw new Error('empty_update_job');
   } catch (err) {
    // 兼容旧版未重启后端（404/405 回退同步 stageDesktopUpdate）
    if (err?.status === 404 || err?.status === 405) {
     try {
      const res = await stageDesktopUpdate(info);
      renderTransferCard(
       {
        job_id: `legacy_${Date.now()}`,
        version: res.version || info.latest_version,
        status: 'done',
        phase: 'done',
        pct: 100,
        mirror_label: 'GitHub Releases',
        result: res,
       },
       info
      );
      if (stageBtn) flashButtonConfirm(stageBtn, isEn ? 'Staged' : '已准备就绪', { durationMs: 2600 });
      return;
     } catch (legacyErr) {
      err = legacyErr;
     }
    }
    _stopUpdPoll();
    if (stageBtn) {
     stageBtn.disabled = false;
     stageBtn.textContent = isEn ? 'Download & Stage Update' : '下载并准备更新';
    }
    toast(err?.message || (isEn ? 'Failed to download update package' : '下载更新包失败，请前往发布页手动更新'), '✕', 4600);
   }
  };

  const renderUpdatePanel = (info, errMsg = '') => {
   if (!updBox) return;
   _activeInfoForPanel = info || null;
   if (errMsg) {
    const href = resolveSafeReleaseHref(info, aboutInfo);
    updBox.innerHTML = `
     <div class="kw-update-status-row">
      <span class="chip warn">${isEn ? 'Check Failed' : '检查失败'}</span>
      <span class="tiny" style="color:var(--ink-2)">${esc(errMsg)}</span>
      <a class="btn sm ghost" style="margin-left:auto" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${isEn ? 'Open Releases ↗' : '前往发布页 ↗'}</a>
     </div>`;
    return;
   }
   if (!info) {
    updBox.innerHTML = '';
    return;
   }
   const href = resolveSafeReleaseHref(info, aboutInfo);
   if (info.status === 'skipped') {
    const reasonMap = {
     airgapped_offline: isEn ? 'Airgapped offline mode is enabled — automatic checks are skipped.' : '已开启纯断网离线模式，自动跳过联网检查。',
     dev_checkout: isEn ? 'Running from source checkout — use git pull or click Check Now to force a query.' : '当前是源码开发模式，启动时不会自动联网检查；点“检查更新”可以手动查一次。',
     dev_mode: isEn ? 'Running from source checkout — use git pull or click Check Now to force a query.' : '当前是源码开发模式，启动时不会自动联网检查；点“检查更新”可以手动查一次。',
     mobile_offline: isEn ? 'Connect to your desktop server or visit GitHub Releases to download updates.' : '移动端未连接电脑端服务，请前往 GitHub Releases 获取安装包。',
    };
    updBox.innerHTML = `
     <div class="kw-update-status-row">
      <span class="chip">${isEn ? 'Skipped' : '已跳过'}</span>
      <span class="tiny" style="color:var(--ink-2)">${esc(reasonMap[info.reason] || info.reason || '')}</span>
      <a class="btn sm ghost" style="margin-left:auto" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${isEn ? 'GitHub Releases ↗' : '前往发布页 ↗'}</a>
     </div>`;
    return;
   }
   if (!info.update_available) {
    updBox.innerHTML = `
     <div class="kw-update-status-row">
      <span class="chip ok">${isEn ? 'Up to Date' : '已是最新'}</span>
      <span class="tiny" style="color:var(--ink-2)">${
       isEn
        ? `KnowWeave v${esc(info.current_version || curVersion)} is the latest version on the ${esc(info.channel || 'stable')} channel.`
        : `当前 v${esc(info.current_version || curVersion)} 已是${info.channel === 'preview' ? '预览版' : '稳定版'}通道的最新版本。`
      }</span>
     </div>`;
    return;
   }
   const notesHTML = renderChangelogNotesHTML(info.notes);
   const isMobileTarget = isNativeMobileShell() || info.platform_key === 'android-apk' || Boolean(info.is_mobile_direct);
   const apkUrl = safeHttpUrl(info.android_download_url || (/\.apk$/i.test(String(info.download_url || '')) ? info.download_url : ''));
   const apkSizeTxt = _fmtUpdSize(info.android_size_bytes || (isMobileTarget ? info.size_bytes : 0));
   const canInstallApk = Boolean(apkUrl && (info.can_install_apk || isNativeAndroidApkUpdaterAvailable()));
   const actionButtonsHTML = isMobileTarget
    ? canInstallApk
      ? `<button type="button" class="btn sm primary" id="btnStageAndroidApk">${isEn ? 'Download & Install (.apk)' : '下载并安装新版 (.apk)'}</button>
         <a class="btn sm ghost" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${isEn ? 'Releases ↗' : '前往发布页 ↗'}</a>`
      : apkUrl
      ? `<a class="btn sm primary" href="${esc(apkUrl)}" target="_blank" rel="noopener noreferrer">${
          isEn
           ? `Download APK${apkSizeTxt ? ` (${apkSizeTxt})` : ''} ↗`
           : `直接下载 APK${apkSizeTxt ? ` (${apkSizeTxt})` : ''} ↗`
        }</a>
         <a class="btn sm ghost" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${isEn ? 'Releases ↗' : '前往发布页 ↗'}</a>`
      : `<a class="btn sm primary" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${isEn ? 'Open Release Page ↗' : '前往发布页下载 ↗'}</a>`
    : `${
        info.can_install
         ? `<button type="button" class="btn sm primary" id="btnStageDesktopUpdate">${isEn ? 'Download & Stage Update' : '下载并准备更新'}</button>`
         : ''
       }
       <a class="btn sm ${info.can_install ? 'ghost' : 'primary'}" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${isEn ? 'Open Release Page ↗' : '前往发布页下载 ↗'}</a>`;

   updBox.innerHTML = `
    <div class="kw-update-status-row">
     <span class="chip accent">${isEn ? `New v${esc(info.latest_version)}` : `发现新版本 v${esc(info.latest_version)}`}</span>
     ${info.verified || info.signed ? `<span class="chip ok">Ed25519</span>` : ''}
     ${info.channel === 'preview' ? `<span class="chip warn">${isEn ? 'Preview' : '预览版'}</span>` : ''}
     <div style="margin-left:auto;display:flex;gap:6px;flex-wrap:wrap">
      ${actionButtonsHTML}
     </div>
    </div>
    ${
     !isMobileTarget && !info.can_install && info.install_block_reason
      ? `<div class="tiny" style="color:var(--ink-3)">${
         isEn
          ? 'Automatic in-place staging is disabled for this install directory (read-only or dev); please download from the release page.'
          : '当前安装目录不支持直接覆盖更新（只读或开发模式），请点“前往发布页下载”获取最新安装包。'
        }</div>`
      : ''
    }
    <div id="kwUpdateTransferHost"></div>
    ${notesHTML ? `<div class="kw-changelog-box">${notesHTML}</div>` : ''}`;

   updBox.querySelector('#btnStageDesktopUpdate')?.addEventListener('click', () => {
    startUpdateTransfer(info);
   });
   updBox.querySelector('#btnStageAndroidApk')?.addEventListener('click', () => {
    const curJob = getActiveUpdateStageJob();
    if (curJob?.is_apk && (curJob.status === 'ready' || curJob.status === 'done' || curJob.status === 'permission_required')) {
     installStagedAndroidApk(curJob.apk_file || info.apk_name || '');
     return;
    }
    startAndroidApkTransfer(info);
   });

   const existingJob = getActiveUpdateStageJob();
   if (existingJob && (!existingJob.version || !info.latest_version || existingJob.version === info.latest_version)) {
    renderTransferCard(existingJob, info);
    if (!existingJob.is_apk && _isUpdJobActive(existingJob) && existingJob.job_id) {
     _startUpdPolling(existingJob.job_id, info);
    }
   }
  };

  const resumeInfo = cachedUpdate || getActiveUpdateStageMeta();
  if (resumeInfo) renderUpdatePanel(resumeInfo);

  box.querySelector('#chkPreviewUpdates')?.addEventListener('change', (ev) => {
   const enabled = Boolean(ev.currentTarget.checked);
   setPreviewUpdateChannel(enabled);
   toast(
    enabled
     ? isEn
       ? 'Switched to preview update channel'
       : '已切换至预览版更新通道'
     : isEn
       ? 'Switched to stable update channel'
       : '已切换回稳定版更新通道',
    '✓',
    2400
   );
  });

  box.querySelector('#btnCheckUpdates')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   const prevW = btn.getBoundingClientRect().width;
   if (prevW > 0) btn.style.minWidth = `${Math.ceil(prevW)}px`;
   btn.disabled = true;
   const origTxt = btn.textContent;
   btn.textContent = isEn ? 'Checking…' : '检查中…';
   try {
    const res = await checkForUpdates({ channel: getActiveUpdateChannel(), force: true });
    renderUpdatePanel(res);
    btn.textContent = origTxt;
    btn.disabled = false;
    if (res?.update_available) {
     toast(isEn ? `Update v${res.latest_version} available` : `发现新版本 v${res.latest_version}`, '✦', 3600);
    } else if (res?.status === 'up_to_date') {
     flashButtonConfirm(btn, isEn ? 'Up to Date' : '已是最新', { durationMs: 1800 });
    }
   } catch (err) {
    btn.textContent = origTxt;
    btn.disabled = false;
    renderUpdatePanel(null, err?.message || (isEn ? 'Unable to reach update channel' : '暂时无法连接更新通道'));
   }
  });

  box.querySelector('#btnCopyDiagSummary')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   const summary = buildDiagnosticSummaryText({ about: aboutInfo, diagStatus });
   try {
    await navigator.clipboard.writeText(summary);
    flashButtonConfirm(btn, isEn ? 'Copied' : '已复制', { durationMs: 1600 });
   } catch {
    try {
     const ta = document.createElement('textarea');
     ta.value = summary;
     ta.style.position = 'fixed';
     ta.style.opacity = '0';
     document.body.appendChild(ta);
     ta.select();
     document.execCommand('copy');
     ta.remove();
     flashButtonConfirm(btn, isEn ? 'Copied' : '已复制', { durationMs: 1600 });
    } catch {
     toast(isEn ? 'Clipboard unavailable' : '剪贴板暂不可用', '△', 2400);
    }
   }
  });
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
    <b style="font-size:13.5px">日常默认生效：V6 混合记忆（独立存储空间）</b>
    <span class="chip ok">不混入笔记库</span>
   </div>
   <div class="tiny" style="color:var(--ink-2);line-height:1.5">
    记忆文件独立存放于应用数据目录（<span class="mono">memory_v6/</span>），不进入笔记列表、全文搜索、知识网与同步清单；实验基线评测已收于下方开发者折叠实验室，与日常记忆相互独立。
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
 const legacyCleanupCnt = Number(embSt.mock_vectors_remaining || 0);
 const kbStrip = document.createElement('div');
 kbStrip.id = 'kwKbEmbedStatusBanner';
 kbStrip.className = 'card';
 kbStrip.style.cssText = 'padding:12px 14px;margin-bottom:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap';
 kbStrip.innerHTML = `
  <div style="display:grid;gap:3px">
   <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
    <b style="font-size:13.5px">${isHybrid ? '当前检索方式：语义向量 + 关键词混合检索' : '当前检索方式：本地关键词极速检索'}</b>
    <span class="chip ${isHybrid ? 'ok' : 'accent'}">${isHybrid ? '混合检索已就绪' : '离线直查 · 零额外模型开销'}</span>
   </div>
   <div class="tiny" style="color:var(--ink-2);line-height:1.5">
    ${
     isHybrid
      ? actionablePending > 0
        ? `待建立语义索引：资料切块 ${Number(embSt.pending_chunks || 0)} 条 · 笔记 ${Number(embSt.pending_notes || 0)} 篇${legacyCleanupCnt > 0 ? ` · 待清理旧索引 ${legacyCleanupCnt} 条` : ''}`
        : `全部资料与笔记均已建立语义索引${legacyCleanupCnt > 0 ? `（待清理旧索引 ${legacyCleanupCnt} 条）` : ''}`
      : '已建立全文索引，配置嵌入模型后可开启语义理解检索'
    }
   </div>
  </div>
  ${
   isHybrid && actionablePending > 0
    ? `<button type="button" class="btn sm primary" id="btnKbRunBackfill">补全语义索引 (${actionablePending})</button>`
    : `<span class="tiny" style="color:var(--ink-3)">${isHybrid ? '全部语义索引已就绪' : '可在“模型”页配置嵌入模型开启语义检索'}</span>`
  }
 `;
 box.prepend(kbStrip);
 kbStrip.querySelector('#btnKbRunBackfill')?.addEventListener('click', async (ev) => {
  const btn = ev.currentTarget;
  btn.disabled = true;
  btn.textContent = '索引中…';
  try {
   const res = await api.post('/api/kb/embed-backfill', { limit: 64 });
   toast(`已完成语义索引补全：资料切块 ${res?.processed_chunks || 0} 条、笔记 ${res?.processed_notes || 0} 篇`, '✓');
   await this.renderKB(box);
  } catch (e) {
   toast(e?.message || '补全索引失败', '△', 3500);
   btn.disabled = false;
   btn.textContent = `补全语义索引 (${actionablePending})`;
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
