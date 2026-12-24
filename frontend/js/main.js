/* 知络 KnowWeave · 主入口控制器：视图路由（几何伸缩形变转场）、主题圆反演切换、全局命令面板与快捷键 */
import { api, apiUrl, cacheSet, getApiBase, isMobileUnconfigured, isNativeMobileShell, listTrustedLanPeers, mergeUserPreferencesLww } from './api.js?v=84';
import { applyStaticI18n, getUiLang, normalizeUiLang, setUiLang, t, translateUiString } from './i18n.js?v=84';
import { nativeStorageGet, nativeStorageSet, hasConfiguredDirectModel } from './mobile_direct_llm.js?v=84';
import { UI_SKINS, MATH_META, renderAvatarEmblemHTML, symToIconHTML, esc, toast, clearTransientToasts, flashButtonConfirm, initSmartTruncTooltips, initGlobalEdgeFades, initSmoothDetails, pickContrastInkForHex, openPopover, closePopover, openModal, openServerConfigModal, pushOverlayLayer, closeAllModals, closeTopOverlay, dismissBootVeil } from './ui.js?v=84';
import { initMotionSystem, isReducedMotion, overlayExitMs, scaledMs } from './motion.js?v=84';
import { readableAccentColor } from './oklch.js?v=84';
import { getRecentItems, matchCommandQuery, openShortcutsModal, pruneRecentNoteItems, recordRecentItem, renderKbdHTML } from './shortcuts.js?v=84';
import { scheduleStartupUpdateCheck } from './updater.js?v=84';
import { ICONS } from './icons.js?v=84';
import {
 connectAndSyncLan,
 getPendingSyncConflicts,
 hydrateSyncedBundleToMemory,
 saveLocalUserPreferencesForSync,
} from './sync_manager.js?v=84';
import {
 exitSafeMode,
 exportSanitizedCrashBundle,
 getBootGuardState,
 initBootGuard,
 isSafeModeActive,
 markBootReady,
 mountSafeModeBanner,
 oneClickSelfHeal,
 openRepairModeModal,
 recordBootFailure,
 requestPersistentStorageAndWarn,
 safeParseStoredJson,
 scheduleBootStabilityClear,
 setSafeMode,
 syncSafeModeToBackend,
} from './boot_guard.js?v=84';
import { MathematicalShaderCanvas } from './shader_bg.js?v=84';
import { ChatController } from './chat_view.js?v=84';
import { NotesController } from './notes_view.js?v=84';
import { GraphController } from './graph_view.js?v=84';
import { LearnController } from './learn_view.js?v=84';
import { StoreController } from './store_view.js?v=84';
import { MediaController } from './media_view.js?v=84';
import { StudioController } from './studio_view.js?v=84';
import { runMorphTransition, cancelMorphTransition, getOriginFromEvent } from './transitions.js?v=84';
import { FloatingSpiroWidget } from './spiro_floating.js?v=84';
import { openOnboardingModal, openGoalPlannerModal, syncGlobalDemoModeIndicator } from './onboarding_goals.js?v=84';
import { normalizeHomeLayout } from './home_layout.js?v=84';

const VALID_READING_FONTS = new Set(['sans', 'serif', 'fangsong', 'kaiti', 'rounded', 'mono', 'system']);

class KnowWeaveApp {
 constructor() {
  this.currentView = 'chat';
  this._viewLru = ['chat'];
  this.themePreference = 'light';
  this.homeLayout = normalizeHomeLayout(null);
  this.interactionPrefs = {
   send_on_enter: true,
   slash_autocomplete: true,
   auto_open_inspector: true,
   confirm_note_write: true,
   sound_cue: false,
   anim_view_morph: true,
   anim_sidebar_slide: true,
   anim_ui_expressive: true,
   floating_ball: false,
  };
  this.shader = new MathematicalShaderCanvas(document.getElementById('shaderBg'));
  this.chat = new ChatController(this);
  this.daily = this.chat.daily;
  this.notes = new NotesController(this);
  this.graph = new GraphController(this);
  this.learn = new LearnController(this);
  this.store = new StoreController(this);
  this.media = new MediaController(this);
  this.studio = new StudioController(this);
  this.bootGuard = {
   getState: getBootGuardState,
   isSafeMode: isSafeModeActive,
   markBootReady,
   setSafeMode,
   oneClickSelfHeal: () => oneClickSelfHeal(this),
   exitSafeMode: (opts) => exitSafeMode(opts),
   exportCrashBundle: () => exportSanitizedCrashBundle(this),
  };
 }

 async refreshDaily(force = true) {
  return this.daily?.load?.(force);
 }

 async boot() {
  initMotionSystem();
  initSmartTruncTooltips();
  initGlobalEdgeFades();
  initSmoothDetails();
  const bootState = initBootGuard();
  setUiLang(getUiLang());
  applyStaticI18n(document);
  if (window.innerWidth <= 860) {
   document.getElementById('shell')?.classList.remove('collapsed');
   document.documentElement.dataset.bgMotion = '0';
   document.documentElement.dataset.uiMotion = isSafeModeActive() ? '0' : '1';
   document.documentElement.dataset.motion = '0';
  }
  const safeSyncPromise = bootState.safeMode
   ? syncSafeModeToBackend(true, {
      consecutiveFailures: bootState.consecutiveFailures,
      reason: bootState.enteredReason || 'two_consecutive_unready_boots',
     }).catch(() => null)
   : Promise.resolve(null);
  this._bindSystemThemeListener();
  await hydrateSyncedBundleToMemory().catch(() => null);
  let prefs = null;
  let localAppearTs = 0;
  try {
   const parsedLocal = safeParseStoredJson('kw_local_prefs_v1', null);
   if (parsedLocal && typeof parsedLocal === 'object') {
    prefs = parsedLocal;
    localAppearTs = Number(prefs?.appearance_updated_at || 0);
    this.applyUserPreferences(prefs, { persist: false });
   }
  } catch {
   nativeStorageSet('kw_local_prefs_v1', '');
  }
  if (!isMobileUnconfigured()) {
   try {
    const srvPrefs = await api.get('/api/system/preferences');
    if (srvPrefs) {
     const srvResetEpoch = Number(srvPrefs?.reset_epoch || 0);
     const seenResetEpoch = Number(nativeStorageGet('kw_last_reset_epoch_v1') || 0);
     const didServerReset = srvResetEpoch > 0 && srvResetEpoch > seenResetEpoch;
     if (didServerReset) {
      this.clearClientUserStatePreserveApis(srvResetEpoch);
      prefs = null;
      localAppearTs = 0;
     }
     const srvTs = Number(srvPrefs?.appearance_updated_at || 0);
     // 保护手机端本地已修改的主题色与外观，本地更新不旧于服务端时优先保留并反向同步（服务端触发重置后强制采用服务端默认）
     const keepLocalAppear = Boolean(!didServerReset && prefs?.appearance && localAppearTs > 0 && localAppearTs >= srvTs);
     const mergedPrefs = mergeUserPreferencesLww(prefs, srvPrefs, { forceRemote: didServerReset });
     prefs = mergedPrefs;
     nativeStorageSet('kw_local_prefs_v1', JSON.stringify(mergedPrefs));
     cacheSet('/api/system/preferences', mergedPrefs);
     if (keepLocalAppear && localAppearTs > srvTs) {
      api.put('/api/system/preferences', {
       appearance: mergedPrefs.appearance,
       interaction: mergedPrefs.interaction,
       appearance_updated_at: localAppearTs,
      }).catch(() => {});
     }
     if (prefs?.profile?.onboarded === false) {
      cacheSet('daily_bundle', null);
     }
     this.applyUserPreferences(prefs, { persist: false });
    }
   } catch {}
  } else {
   try {
    const syncedPrefs = await api.get('/api/system/preferences');
    if (syncedPrefs && typeof syncedPrefs === 'object') {
     const mergedOffline = mergeUserPreferencesLww(prefs, syncedPrefs);
     prefs = mergedOffline;
     nativeStorageSet('kw_local_prefs_v1', JSON.stringify(mergedOffline));
     cacheSet('/api/system/preferences', mergedOffline);
     this.applyUserPreferences(mergedOffline, { persist: false });
    }
   } catch {}
  }

  this.bindGlobalShell();
  // 防御 Android WebView / 桌面浏览器在浮层入场位移动画或输入法收起期间把外层非滚动框拉出非零 scrollTop 导致整屏莫名上移
  const lockOuterFramesScrollZero = () => {
   if (window.scrollY || window.scrollX) window.scrollTo(0, 0);
   for (const el of [document.documentElement, document.body, document.getElementById('shell'), document.querySelector('.stage')]) {
    if (el && (el.scrollTop || el.scrollLeft)) {
     el.scrollTop = 0;
     el.scrollLeft = 0;
    }
   }
  };
  document.addEventListener('focusout', () => setTimeout(lockOuterFramesScrollZero, 60), { passive: true });
  window.visualViewport?.addEventListener?.('resize', lockOuterFramesScrollZero, { passive: true });
  window.visualViewport?.addEventListener?.('scroll', lockOuterFramesScrollZero, { passive: true });
  applyStaticI18n(document);
  this.bindAndroidBackHandler();
  // 安全模式下先完成后端第三方插件停用同步，再初始化 chat/命令与插件面板，避免竞态加载已停用插件
  await safeSyncPromise;
  await this.chat.init().catch((err) => {
   console.warn('chat.init fallback', err);
  });
  try {
   this.spiroWidget = new FloatingSpiroWidget({ app: this, showTogglePill: true });
   this.petalOrb = this.spiroWidget;
   const explicitGs = localStorage.getItem('kw_guide_style_explicit_v2');
   const initGs = explicitGs || 'circle';
   this.spiroWidget.setGuideStyle(initGs);
   this.spiroWidget.setFloatingBallPref(Boolean(this.interactionPrefs?.floating_ball));
  } catch (err) {
   console.warn('spiroWidget init skipped', err);
  }
  this.syncNavShape();
  this._refreshNavDueBadge?.();
  window.addEventListener('kw:learning-updated', () => this._refreshNavDueBadge?.());
  mountSafeModeBanner(this);
  requestPersistentStorageAndWarn(this).catch(() => {});

  // 安全修复模式下跳过 WebGL2 着色器以保证最低内存与零 GPU 闪崩风险
  if (!isSafeModeActive()) {
   this.shader
    .init()
    .then(() => {
     if (!this.shader._configured) {
      const apInit = prefs?.appearance || {};
      const motifInit = apInit.canvas_motif || 'inversion_grid';
      const isMobShader = (window.innerWidth || 1280) <= 860;
      const effMotionInit = this._resolveEffectiveMotion(apInit, isMobShader);
      this._applyMotionDatasets(motifInit, effMotionInit, isMobShader);
      this.shader.configure({
       motif: motifInit,
       motion: effMotionInit,
      });
     }
     this.shader.syncTheme();
    })
    .catch(() => {});
  } else {
   this._applyMotionDatasets('none', 0, (window.innerWidth || 1280) <= 860);
   this.shader.configure({ motif: 'none', motion: 0 });
  }

  window.addEventListener('kw:conflicts-changed', () => {
   this.chat?.syncConflictBadge?.();
   this._syncTopStatusIndicator?.();
  });
  window.addEventListener('kw:notes-changed', () => {
   this._cmdNotesCache = null;
   cacheSet('/api/notes', null);
   cacheSet('/api/graph', null);
  });
  if (getPendingSyncConflicts().length > 0) {
   this.chat?.syncConflictBadge?.();
  }
  this._syncTopStatusIndicator?.();

  // 监听局域网或账号/云端同步完成事件，实时刷新学段专业设置、对话列表与内容、学习计划与知识图谱
  window.addEventListener('kw:bundle-synced', async (ev) => {
   try {
    const incomingPrefs = ev?.detail?.user_preferences || (await api.get('/api/system/preferences').catch(() => null));
    if (incomingPrefs && typeof incomingPrefs === 'object') {
     let curLocal = {};
     try {
      const raw = nativeStorageGet('kw_local_prefs_v1');
      if (raw) curLocal = JSON.parse(raw) || {};
     } catch {}
     const mergedLive = mergeUserPreferencesLww(curLocal, incomingPrefs);
     nativeStorageSet('kw_local_prefs_v1', JSON.stringify(mergedLive));
     cacheSet('/api/system/preferences', mergedLive);
     this.applyUserPreferences(mergedLive, { persist: false });
    }
   } catch {}
   cacheSet('daily_bundle', null);
   try {
    if (this.chat?.cache instanceof Map) {
     for (const st of this.chat.cache.values()) {
      if (st) st._loaded = false;
     }
    }
   } catch {}
   await Promise.allSettled([
    this.chat.refreshMeta(),
    this.chat.refreshSessions(),
    this.refreshDaily(true),
   ]);
   if (this.chat?.activeSid) {
    await this.chat.ensureLoaded(this.chat.activeSid, { force: true }).catch(() => {});
   }
   if (this.currentView === 'chat') this.chat.render();
   else if (this.currentView === 'notes') this.notes.show();
   else if (this.currentView === 'learn') this.learn.show();
   else if (this.currentView === 'graph') this.graph.show?.();
   else if (this.currentView === 'media') this.media.show?.();
   else if (this.currentView === 'studio' && this.studio?.activeTab && this.studio.activeTab !== 'sync') {
    this.studio.show?.(this.studio.activeTab);
   }
  });

  // 支持扫码配对参数自动直连同步
  const qs = new URLSearchParams(window.location.search);
  const pairTarget = qs.get('pair');
  if (pairTarget) {
   connectAndSyncLan(pairTarget)
    .then((r) => {
     toast(`连上电脑 ${r.serverName || ''} 了，学习资料已同步到手机`, '✓', 3600);
    })
    .catch((err) => {
     toast(err?.message || '没连上电脑，稍后再试', '△', 4200);
    });
  } else if (isNativeMobileShell()) {
   // 仅在已有历史受信任电脑记录或已显式配置电脑地址时静默探活已知地址；
   // 纯新机独立启动绝不后台盲扫 1,540 个局域网 IP（全网段发现仅在用户主动点“查找同 Wi-Fi 电脑”时触发）。
   const knownTarget = getApiBase() || listTrustedLanPeers()[0]?.primaryUrl || '';
   if (knownTarget) {
    setTimeout(() => {
     connectAndSyncLan(knownTarget)
      .then((r) => {
       toast(`连上电脑 ${r.serverName || ''} 了，资料已同步到手机`, '✓', 3000);
      })
      .catch(() => {});
    }, 600);
   }
  }

  // 支持从跨应用悬浮窗 / 直达链接跳转目标模块 (?view=daily|graph|notes|learn|store|media|studio|chat&tab=...&prompt=...)
  const jumpView = qs.get('view');
  const jumpPrompt = qs.get('prompt');
  const jumpTab = qs.get('tab') || null;
  if (jumpView && ['daily', 'chat', 'notes', 'graph', 'learn', 'store', 'media', 'studio'].includes(jumpView)) {
   if (jumpView === 'daily') {
    await this.switchView('daily', null, null, { fast: true });
   } else if (jumpView === 'chat') {
    if (jumpPrompt) {
     await this.chat.createNewSession('chat', jumpPrompt);
    } else {
     await this.chat.setHomeMode('chat');
    }
   } else if (jumpView === 'studio') {
    await this.switchView('studio', jumpTab, null, { fast: true });
   } else {
    await this.switchView(jumpView, null, null, { fast: true });
   }
  }

  this.syncHostChrome();
  this._initDesktopTitleBar();
  dismissBootVeil();
  // 交互就绪握手完成：清除 bootPending（若处于安全模式则保留 safeMode 直到用户显式恢复）
  markBootReady();
  scheduleBootStabilityClear(4000);
  scheduleStartupUpdateCheck();

  if (prefs && prefs.profile && prefs.profile.onboarded === false) {
   openOnboardingModal(this, async () => {
    await this.chat.refreshMeta().catch(() => {});
    await this.chat.refreshSessions().catch(() => {});
    await this.refreshDaily(true);
    this.chat.render();
   });
  }
 }

 clearClientUserStatePreserveApis(resetEpoch = 0, extraKeys = []) {
  // 清空前端个人学习与登出态缓存，但严格白名单保护所有直连 Token Plan / 模型配置与 API 密钥
  const KEEP_EXACT = new Set([
   'kw_direct_providers_v2',
   'kw_direct_models_v1',
   'kw_direct_active_model_v1',
   'kw_api_base',
   'kw_last_reset_epoch_v1',
  ]);
  const shouldKeep = (k) => !k || KEEP_EXACT.has(k) || k.startsWith('kw_direct_key:');
  const explicitKeys = [
   'kw_local_prefs_v1',
   'kw_study_drafts_v1',
   'kw_local_learn_rules_v1',
   'kw_today_claims_v1',
   'kw_nl_tools_v1',
   'kw_offline_sessions_v1',
   'kw_sync_account_v1',
   'kw_sync_bundle_v1',
   'kw_synced_bundle_v1',
   'kw_sync_conflicts_v1',
   'kw_sync_mode_v1',
   'kw_pre_restore_snapshot_v1',
   'kw_ui_lang_v1',
   'kw_guide_style_explicit_v2',
   'kw_corner_dial_v9',
   'kw_sb_collapsed_v1',
   ...(Array.isArray(extraKeys) ? extraKeys : []),
  ];
  try {
   explicitKeys.forEach((k) => {
    if (!shouldKeep(k)) {
     nativeStorageSet(k, null);
    }
   });
   for (let i = localStorage.length - 1; i >= 0; i--) {
    const k = localStorage.key(i);
    if (k && k.startsWith('kw_') && !shouldKeep(k)) {
     localStorage.removeItem(k);
    }
   }
  } catch {}
  cacheSet('daily_bundle', null);
  cacheSet('/api/system/preferences', null);
  if (resetEpoch) {
   nativeStorageSet('kw_last_reset_epoch_v1', String(resetEpoch));
  }
 }

 _readLocalPrefsObject() {
  try {
   const raw = nativeStorageGet('kw_local_prefs_v1');
   if (raw) {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object') return parsed;
   }
  } catch {}
  return {};
 }

 _queuePreferencesSave(nextLocalPrefs, serverPatch = null, { delayMs = 240 } = {}) {
  nativeStorageSet('kw_local_prefs_v1', JSON.stringify(nextLocalPrefs));
  cacheSet('/api/system/preferences', nextLocalPrefs);
  this.userPrefs = nextLocalPrefs;
  const patchBody = serverPatch && typeof serverPatch === 'object' ? serverPatch : {};
  if (!isMobileUnconfigured()) {
   const prevPending = this._pendingAppearancePrefs && typeof this._pendingAppearancePrefs === 'object' ? this._pendingAppearancePrefs : {};
   const mergedPending = { ...prevPending, ...patchBody };
   // 增量补丁通道绝不向服务端回写 profile，彻底杜绝换皮肤/改交互覆盖个人档案
   delete mergedPending.profile;
   this._pendingAppearancePrefs = mergedPending;
   clearTimeout(this._saveApTimer);
   const dispatchPut = () => {
    const payload = this._pendingAppearancePrefs;
    if (!payload || !Object.keys(payload).length) return;
    api.put('/api/system/preferences', payload)
     .then(() => {
      if (this._pendingAppearancePrefs === payload) this._pendingAppearancePrefs = null;
     })
     .catch(() => {});
   };
   if (delayMs <= 0) {
    dispatchPut();
   } else {
    this._saveApTimer = setTimeout(dispatchPut, delayMs);
   }
  } else {
   saveLocalUserPreferencesForSync({
    ...(patchBody.appearance ? { appearance: patchBody.appearance } : {}),
    ...(patchBody.interaction ? { interaction: patchBody.interaction } : {}),
    ...(patchBody.teaching_style ? { teaching_style: patchBody.teaching_style } : {}),
   }).catch(() => {});
  }
  return nextLocalPrefs;
 }

 persistAppearancePatch(patch = {}, { delayMs = 240 } = {}) {
  const cur = this._readLocalPrefsObject();
  const root = document.documentElement;
  const nextAppearance = {
   theme: root.dataset.themePref || this.themePreference || root.dataset.theme || 'light',
   palette: root.dataset.palette || 'amber',
   ui_skin: root.dataset.skin || 'atelier',
   ...(cur.appearance || {}),
   ...patch,
  };
  const updatedAt = Date.now();
  const nextLocalPrefs = {
   ...cur,
   appearance: nextAppearance,
   appearance_updated_at: updatedAt,
  };
  const serverPatch = {
   appearance: nextAppearance,
   appearance_updated_at: updatedAt,
  };
  return this._queuePreferencesSave(nextLocalPrefs, serverPatch, { delayMs });
 }

 persistInteractionPatch(patch = {}, { delayMs = 150 } = {}) {
  const cur = this._readLocalPrefsObject();
  const nextInteraction = {
   ...this.interactionPrefs,
   ...(cur.interaction || {}),
   ...patch,
  };
  this.applyInteractionPreferences(nextInteraction);
  const nextLocalPrefs = {
   ...cur,
   interaction: nextInteraction,
  };
  const serverPatch = {
   interaction: nextInteraction,
  };
  return this._queuePreferencesSave(nextLocalPrefs, serverPatch, { delayMs });
 }

 normalizeTeachingStylePrefs(raw = {}) {
  const r = raw && typeof raw === 'object' ? raw : {};
  const validBase = ['guided', 'direct', 'rigorous', 'encouraging'];
  const validTier = ['less', 'default', 'more'];
  const validDensity = ['minimal', 'auto', 'rich'];
  const visTier = validTier.includes(r.visual_examples) ? r.visual_examples : 'default';
  const inferredDensity = visTier === 'less' ? 'minimal' : visTier === 'more' ? 'rich' : 'auto';
  return {
   base_style: validBase.includes(r.base_style) ? r.base_style : 'guided',
   warmth: validTier.includes(r.warmth) ? r.warmth : 'default',
   guidance: validTier.includes(r.guidance) ? r.guidance : 'default',
   structure: validTier.includes(r.structure) ? r.structure : 'default',
   visual_examples: visTier,
   visual_density: validDensity.includes(r.visual_density) ? r.visual_density : inferredDensity,
   stepboard_enabled: r.stepboard_enabled !== false,
   figure_cards_enabled: r.figure_cards_enabled !== false,
   custom_instructions: String(r.custom_instructions || '').trim().slice(0, 4000),
   reference_saved_memories: r.reference_saved_memories !== false,
   reference_chat_history: r.reference_chat_history !== false,
  };
 }

 persistTeachingStylePatch(patch = {}, { delayMs = 240 } = {}) {
  const cur = this._readLocalPrefsObject();
  const nextStyle = this.normalizeTeachingStylePrefs({
   ...(this.teachingStylePrefs || {}),
   ...(cur.teaching_style || {}),
   ...patch,
  });
  this.teachingStylePrefs = nextStyle;
  const nextLocalPrefs = {
   ...cur,
   teaching_style: nextStyle,
  };
  const serverPatch = {
   teaching_style: nextStyle,
  };
  return this._queuePreferencesSave(nextLocalPrefs, serverPatch, { delayMs });
 }

 applyInteractionPreferences(inter = {}) {
  const next = {
   send_on_enter: inter.send_on_enter !== false,
   slash_autocomplete: inter.slash_autocomplete !== false,
   auto_open_inspector: inter.auto_open_inspector !== false,
   confirm_note_write: inter.confirm_note_write !== false,
   sound_cue: Boolean(inter.sound_cue),
   anim_view_morph: inter.anim_view_morph !== false,
   anim_sidebar_slide: inter.anim_sidebar_slide !== false,
   anim_ui_expressive: inter.anim_ui_expressive !== false,
   boot_style: ['ring', 'breath', 'off'].includes(inter.boot_style) ? inter.boot_style : 'ring',
   floating_ball: Boolean(inter.floating_ball),
  };
  this.interactionPrefs = next;
  const root = document.documentElement;
  root.dataset.sendOnEnter = next.send_on_enter ? '1' : '0';
  root.dataset.slashAutocomplete = next.slash_autocomplete ? '1' : '0';
  root.dataset.autoOpenInspector = next.auto_open_inspector ? '1' : '0';
  root.dataset.soundCue = next.sound_cue ? '1' : '0';
  root.dataset.animViewMorph = next.anim_view_morph ? '1' : '0';
  root.dataset.animSidebar = next.anim_sidebar_slide ? '1' : '0';
  root.dataset.animExpressive = next.anim_ui_expressive ? '1' : '0';
  root.dataset.uiMotion = isSafeModeActive() || !next.anim_ui_expressive ? '0' : '1';
  root.dataset.bootStyle = next.boot_style;
  root.dataset.floatingBall = next.floating_ball ? '1' : '0';
  this.spiroWidget?.setFloatingBallPref?.(Boolean(next.floating_ball));
  this.chat?.onInteractionPrefsChanged?.(next);
  return next;
 }

 applyFontSize(size = 15, { persist = true } = {}) {
  const raw = Number(size);
  const n = Number.isFinite(raw) ? Math.max(12, Math.min(22, Math.round(raw))) : 15;
  const root = document.documentElement;
  root.style.setProperty('--font-size-body', `${n}px`);
  root.style.setProperty('--fs-base', `${n}px`);
  root.style.setProperty('--font-scale', (n / 15).toFixed(4));
  root.dataset.fontSize = String(n);
  if (persist) {
   this.persistAppearancePatch({ font_size: n });
  }
  return n;
 }

 applyMathScale(scale = 1.04, { persist = true } = {}) {
  const raw = Number(scale);
  const clamped = Number.isFinite(raw) ? Math.max(0.85, Math.min(1.4, Math.round(raw * 100) / 100)) : 1.04;
  const root = document.documentElement;
  root.style.setProperty('--math-scale', String(clamped));
  root.dataset.mathScale = String(clamped);
  if (persist) {
   this.persistAppearancePatch({ math_scale: clamped });
  }
  return clamped;
 }

 applyDensity(density = 'comfortable', { persist = true } = {}) {
  const valid = ['compact', 'comfortable', 'spacious'].includes(density) ? density : 'comfortable';
  document.documentElement.dataset.density = valid;
  if (document.body) document.body.dataset.density = valid;
  if (persist) {
   this.persistAppearancePatch({ density: valid });
  }
  return valid;
 }

 applyHomeLayout(nextLayout, { persist = true } = {}) {
  const normalized = normalizeHomeLayout(nextLayout);
  this.homeLayout = normalized;
  if (persist) {
   this.persistAppearancePatch({ home_layout: normalized }, { delayMs: 0 });
  }
  window.dispatchEvent(new CustomEvent('kw:home-layout-changed', { detail: normalized }));
  return normalized;
 }

 async openDailyLayoutEditor(originEvOrEl = null) {
  if (this.daily) this.daily._editLayoutMode = true;
  await this.switchView('chat', { homeMode: 'daily' }, originEvOrEl, { fast: true });
  const dailyEl = document.getElementById('homeDailyLayer');
  if (this.daily && dailyEl?.isConnected) {
   if (!this.daily.data) await this.daily.load(true).catch(() => {});
   this.daily.setEditLayoutMode?.(true, dailyEl);
  }
 }

 _applyMotionDatasets(motif, effBgMotion, isMob) {
  const root = document.documentElement;
  const safe = isSafeModeActive();
  const uiOff = safe || this.interactionPrefs?.anim_ui_expressive === false;
  const cleanMotif = motif || 'inversion_grid';
  const cleanBg = safe ? 0 : Math.max(0, Math.min(3, Number(effBgMotion) || 0));
  root.dataset.bgMotif = cleanMotif;
  root.dataset.bgMotion = String(cleanBg);
  root.dataset.uiMotion = uiOff ? '0' : '1';
  // 桌面端绝不让纯色背景或关闭背景纹理流动把界面动效 data-motion 归零；移动端保留首启零耗电契约，界面微交互由 data-ui-motion 独立驱动
  root.dataset.motion = safe ? '0' : (isMob ? String(cleanBg) : (uiOff ? '0' : '2'));
 }

 _resolveEffectiveMotion(ap = {}, isMob = false) {
  if (isSafeModeActive()) return 0;
  const curMotif = ap.canvas_motif || 'inversion_grid';
  if (curMotif === 'none') return 0;
  const motifMax = curMotif === 'polar' ? 2 : 3;
  if (isMob) {
   if (ap.mobile_motion === undefined || ap.mobile_motion === null) return 0;
   const m = Number(ap.mobile_motion);
   if (!Number.isFinite(m) || m <= 0) return 0;
   if (m >= 3 && curMotif === 'inversion_grid') return 3;
   return 1;
  }
  const raw = ap.motion !== undefined && ap.motion !== null ? Number(ap.motion) : 2;
  if (!Number.isFinite(raw)) return Math.min(2, motifMax);
  return Math.max(0, Math.min(motifMax, Math.round(raw)));
 }

 _resolveThemePreference(rawPref) {
  if (rawPref === 'auto' || rawPref === 'system') return 'system';
  return rawPref === 'dark' ? 'dark' : 'light';
 }

 _resolveEffectiveTheme(pref) {
  if (pref === 'system') {
   return window.matchMedia?.('(prefers-color-scheme: dark)')?.matches ? 'dark' : 'light';
  }
  return pref === 'dark' ? 'dark' : 'light';
 }

 _bindSystemThemeListener() {
  if (this._sysThemeBound || typeof window === 'undefined' || !window.matchMedia) return;
  this._sysThemeBound = true;
  this._sysThemeMq = window.matchMedia('(prefers-color-scheme: dark)');
  const onOsThemeChange = () => {
   if (this.themePreference === 'system') {
    const resolved = this._resolveEffectiveTheme('system');
    this._applyResolvedTheme(resolved, innerWidth / 2, innerHeight / 2, { interactive: false });
   }
  };
  this._sysThemeMq.addEventListener?.('change', onOsThemeChange);
 }

 flushPendingAppearancePatch() {
  if (!this._pendingAppearancePrefs || isMobileUnconfigured()) return;
  const payload = this._pendingAppearancePrefs;
  this._pendingAppearancePrefs = null;
  clearTimeout(this._saveApTimer);
  try {
   fetch(apiUrl('/api/system/preferences'), {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    keepalive: true,
   }).catch(() => {});
  } catch {}
 }

 applyUserPreferences(prefs, { persist = false } = {}) {
  if (!prefs) return;
  this.userPrefs = prefs;
  const p = prefs.profile || {};
  const ap = prefs.appearance || {};
  const symEl = document.getElementById('userAvatarSym');
  const nameEl = document.getElementById('userDisplayName');
  if (symEl) symEl.innerHTML = renderAvatarEmblemHTML(p.symbol || '◇', p.avatar_image || '');
  const eduTag = [p.grade, p.major].filter(Boolean).join(' · ');
  const customDisplayName = String(p.display_name || '').trim() || eduTag || '';
  this.userDisplayName = customDisplayName;
  if (nameEl) {
   if (customDisplayName) {
    nameEl.removeAttribute('data-i18n');
    nameEl.dataset.noI18n = '1';
    nameEl.textContent = customDisplayName;
   } else {
    nameEl.setAttribute('data-i18n', 'nav.learner');
    delete nameEl.dataset.noI18n;
    nameEl.textContent = t('nav.learner') || '学习者';
   }
  }
  this.tutorName = (p.tutor_name || '').trim() || 'AI 导师';
  this.userTracks = Array.isArray(p.learning_tracks) ? p.learning_tracks : [];
  this.userEduLabel = [p.stage, p.grade, p.major].filter(Boolean).join(' · ');
  this.userMajor = p.major || '';
  this.userStage = p.stage || '';
  this.userDailyMinutes = Number(p.daily_minutes) || 60;

  const themePref = this._resolveThemePreference(ap.theme || 'light');
  this.applyTheme(themePref, innerWidth / 2, innerHeight / 2, { persist: false, interactive: false });
  const rawSkin = ap.ui_skin || document.documentElement.dataset.skin || 'atelier';
  const validSkin = UI_SKINS.some((x) => x.id === rawSkin) ? rawSkin : 'atelier';
  const migratedSkin = Boolean(ap.ui_skin && ap.ui_skin !== validSkin);
  this.applySkin(validSkin, { persist: migratedSkin });
  this.applyPalette(ap.palette || 'amber', ap.custom_accent || '', { persist: false });
  const explicitGs = localStorage.getItem('kw_guide_style_explicit_v2');
  this.applyGuideStyle(explicitGs || ap.guide_style || 'circle', { persist: false });
  this.applyButtonStyle(ap.button_style || 'tactile', { persist: false });
  const rawFont = String(ap.font_body || 'sans');
  const effFont = VALID_READING_FONTS.has(rawFont) ? rawFont : 'sans';
  document.body.dataset.font = effFont;
  document.documentElement.dataset.font = effFont;
  this.applyFontSize(ap.font_size ?? 15, { persist: false });
  this.applyMathScale(ap.math_scale ?? 1.04, { persist: false });
  this.applyDensity(ap.density || 'comfortable', { persist: false });
  const prevLayoutSig = JSON.stringify(this.homeLayout || null);
  this.homeLayout = normalizeHomeLayout(ap.home_layout);
  if (JSON.stringify(this.homeLayout) !== prevLayoutSig) {
   window.dispatchEvent(new CustomEvent('kw:home-layout-changed', { detail: this.homeLayout }));
  }
  this.applyInteractionPreferences(prefs.interaction || {});
  this.teachingStylePrefs = this.normalizeTeachingStylePrefs(prefs.teaching_style || {});
  const urlLangOverride = (() => {
   try { return new URLSearchParams(window.location.search).get('lang') || ''; } catch { return ''; }
  })();
  if (!urlLangOverride && ap.language) {
   setUiLang(ap.language);
   applyStaticI18n(document);
  }
  const isMobInit = (window.innerWidth || 1280) <= 860;
  const curMotif = ap.canvas_motif || 'inversion_grid';
  const normMotion = this._resolveEffectiveMotion(ap, isMobInit);
  this._applyMotionDatasets(curMotif, normMotion, isMobInit);
  this.shader.configure({
   motif: curMotif,
   motion: normMotion,
  });
  if (persist) {
   nativeStorageSet('kw_local_prefs_v1', JSON.stringify({ ...prefs, appearance_updated_at: Date.now() }));
   cacheSet('/api/system/preferences', prefs);
  }
 }

 defaultNoteFolder() {
  const m = (this.userMajor || '').trim();
  if (!m) return '学习笔记';
  if (/电子|嵌入式|数字电路|通信|自动化|电气|单片机/.test(m)) return '电子与嵌入式';
  if (/计算机|软件|编程|人工智能|算法/.test(m)) return '计算机与软件';
  if (/物理|力学|电磁/.test(m)) return '物理';
  if (/数学|微积分|线代|统计/.test(m)) return '数学';
  return m.slice(0, 16);
 }

 applyLanguage(lang = 'zh-CN', { persist = true, rerender = true } = {}) {
  const code = setUiLang(lang);
  applyStaticI18n(document);
  this._syncMobileDrawerCopy?.();
  if (persist) {
   this.persistAppearancePatch({ language: code });
  }
  if (rerender) {
   try {
    this.spiroWidget?.refreshLanguage?.();
    this.chat?.renderSidebarSessions?.();
    syncGlobalDemoModeIndicator(this).catch?.(() => {});
    const isMobNow = (window.innerWidth || 1280) <= 860;
    const rerenderView = (v) => {
     if (v === 'studio') {
      if (isMobNow && this.studio?.mobileIndexOpen) {
       const sc = this.studio.root?.querySelector('.st-mob-index-scroll');
       const prevTop = sc ? sc.scrollTop : 0;
       this.studio.renderShell();
       const scAfter = this.studio.root?.querySelector('.st-mob-index-scroll');
       if (scAfter) scAfter.scrollTop = prevTop;
      } else {
       const sc = this.studio?.root?.querySelector('#studioMainScroll');
       const prevTop = sc ? sc.scrollTop : 0;
       this.studio?.show?.(this.studio.activeTab || 'prefs')?.then?.(() => {
        const scAfter = this.studio?.root?.querySelector('#studioMainScroll');
        if (scAfter) scAfter.scrollTop = prevTop;
       });
      }
     } else if (v === 'learn') this.learn?.render?.();
     else if (v === 'store') this.store?.render?.();
     else if (v === 'chat') {
      if (this.chat?.homeMode === 'daily') this.daily?.render?.();
      else this.chat?.render?.();
     } else if (v === 'notes') this.notes?.render?.();
     else if (v === 'media') this.media?.render?.();
     else if (v === 'graph') this.graph?.show?.();
    };
    rerenderView(this.currentView);
    const deskStudioOverlay = !isMobNow && document.getElementById('view-studio')?.classList.contains('is-modal-overlay');
    if (deskStudioOverlay && this.currentView === 'studio' && this._studioReturnView && this._studioReturnView !== 'studio') {
     rerenderView(this._studioReturnView);
    }
    requestAnimationFrame(() => {
     applyStaticI18n(document);
     this._syncMobileDrawerCopy?.();
    });
   } catch {}
  }
  return code;
 }

 applySkin(skinId = 'atelier', { persist = true, interactive = false, clientX = innerWidth / 2, clientY = innerHeight / 2 } = {}) {
  const root = document.documentElement;
  const valid = UI_SKINS.some((x) => x.id === skinId) ? skinId : 'atelier';
  const skinChanged = valid !== root.dataset.skin;
  const commit = () => {
   root.dataset.skin = valid;
   this.shader?.syncTheme?.();
   this.spiroWidget?.sync?.();
   this.syncHostChrome();
   document.querySelectorAll('#apSkinGrid .kw-skin-tile').forEach((el) => {
    el.classList.toggle('on', el.dataset.skin === valid);
   });
  };

  if (persist) {
   this.persistAppearancePatch({ ui_skin: valid }, { delayMs: 0 });
  }

  const reduced = isReducedMotion();
  if (interactive && skinChanged && document.startViewTransition && !reduced && !isNativeMobileShell()) {
   const vtToken = (this._themeVtSeq = (this._themeVtSeq || 0) + 1);
   if (this._activeThemeVt) {
    try { this._activeThemeVt.skipTransition?.(); } catch {}
    this._activeThemeVt = null;
   }
   root.style.setProperty('--vt-x', `${Math.round(clientX)}px`);
   root.style.setProperty('--vt-y', `${Math.round(clientY)}px`);
   root.style.setProperty(
    '--vt-r',
    `${Math.hypot(Math.max(clientX, innerWidth - clientX), Math.max(clientY, innerHeight - clientY))}px`
   );
   root.classList.add('theme-inverting');
   const vt = document.startViewTransition(commit);
   this._activeThemeVt = vt;
   vt.ready?.catch(() => {});
   vt.updateCallbackDone?.catch(() => {});
   vt.finished.catch(() => {}).finally(() => {
    if (vtToken === this._themeVtSeq) {
     this._activeThemeVt = null;
     root.classList.remove('theme-inverting');
    }
   });
  } else {
   commit();
  }
 }

 openSkinQuickMenu(anchorBtn) {
  if (!anchorBtn) return;
  const curSkin = document.documentElement.dataset.skin || 'atelier';
  openPopover(
   anchorBtn,
   UI_SKINS.map((sk) => ({
    value: sk.id,
    icon: sk.icon,
    label: sk.label,
    badge: sk.badge,
    sub: sk.sub,
   })),
   curSkin,
   (pickedId, opt) => {
    const r = anchorBtn.getBoundingClientRect();
    this.applySkin(pickedId, {
     persist: true,
     interactive: true,
     clientX: r.left + r.width / 2,
     clientY: r.top + r.height / 2,
    });
    toast(`已切换界面风格：${opt.label}（${opt.badge}）`, opt.icon || ICONS.sparkles, 2200);
   },
   {
    preferTop: true,
    width: 336,
    maxHeight: 430,
    headerTitle: '界面风格（3 套细线纸感即时切换）',
    footerAction: {
     icon: ICONS.studio,
     label: '打开外观与配色设置 →',
     onClick: () => this.switchView('studio', 'prefs'),
    },
   }
  );
 }

 applyButtonStyle(btnStyle = 'tactile', { persist = true } = {}) {
  const valid = ['tactile', 'crisp', 'soft'].includes(btnStyle) ? btnStyle : 'tactile';
  document.documentElement.dataset.btnStyle = valid;
  if (persist) {
   this.persistAppearancePatch({ button_style: valid });
  }
 }

 applyGuideStyle(styleId = 'circle', { persist = true } = {}) {
  const s = styleId || 'circle';
  document.documentElement.dataset.guideStyle = s;
  this.spiroWidget?.setGuideStyle?.(s);
  if (persist) {
   try {
    localStorage.setItem('kw_guide_style_explicit_v2', s);
   } catch {}
   this.persistAppearancePatch({ guide_style: s });
  }
 }

 applyPalette(palette = 'amber', customAccent = '', { persist = true } = {}) {
  const root = document.documentElement;
  const p = palette || 'amber';
  root.dataset.palette = p;
  if (p === 'custom' && customAccent && /^#[0-9a-fA-F]{3,8}$/.test(customAccent.trim())) {
   const hex = customAccent.trim();
   const surfaceHex = getComputedStyle(root).getPropertyValue('--bg-elev').trim() || (root.dataset.theme === 'dark' ? '#1E1C19' : '#FBF8F1');
   const safeAccentText = readableAccentColor(hex, surfaceHex, 4.55);
   root.style.setProperty('--accent', hex);
   root.style.setProperty('--accent-text', safeAccentText);
   root.style.setProperty('--accent-soft', `color-mix(in srgb, ${hex} 16%, transparent)`);
   root.style.setProperty('--accent-ink', pickContrastInkForHex(hex));
  } else {
   root.style.removeProperty('--accent');
   root.style.removeProperty('--accent-text');
   root.style.removeProperty('--accent-soft');
   root.style.removeProperty('--accent-ink');
  }
  this.shader?.syncTheme?.();
  this.spiroWidget?.sync?.();
  this.syncHostChrome();
  if (persist) {
   this.persistAppearancePatch({ palette: p, custom_accent: customAccent || '' }, { delayMs: 0 });
  }
 }

 applyTheme(theme, clientX = innerWidth / 2, clientY = innerHeight / 2, { persist = true, interactive = true } = {}) {
  const root = document.documentElement;
  // 兼容直接传入 PointerEvent / MouseEvent 作为第二参数
  if (clientX && typeof clientX === 'object') {
   const ev = clientX;
   clientX = Number.isFinite(ev.clientX) ? ev.clientX : innerWidth / 2;
   clientY = Number.isFinite(ev.clientY) ? ev.clientY : innerHeight / 2;
  }
  const pref = this._resolveThemePreference(theme);
  this.themePreference = pref;
  root.dataset.themePref = pref;
  if (persist) {
   this.persistAppearancePatch({ theme: pref }, { delayMs: 0 });
  }
  const resolved = this._resolveEffectiveTheme(pref);
  this._applyResolvedTheme(resolved, clientX, clientY, { interactive });
 }

 _applyResolvedTheme(theme, clientX = innerWidth / 2, clientY = innerHeight / 2, { interactive = true } = {}) {
  const root = document.documentElement;
  if (root.dataset.theme === theme) return;
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  const skinBgMap = {
   atelier: { light: '#ECE5D5', dark: '#100E0B' },
   classic: { light: '#ECECE5', dark: '#0D0F14' },
   pure: { light: '#EEF0F4', dark: '#08090C' },
  };
  const commit = () => {
   root.dataset.theme = theme;
   const sk = root.dataset.skin || 'atelier';
   if (metaTheme) metaTheme.content = (skinBgMap[sk] && skinBgMap[sk][theme]) || (theme === 'dark' ? '#100E0B' : '#ECE5D5');
   const l = document.getElementById('hljsLight');
   const d = document.getElementById('hljsDark');
   const isDark = theme === 'dark';
   if (l && d) {
    l.media = isDark ? 'not all' : 'all';
    d.media = isDark ? 'all' : 'not all';
    if (l.sheet) l.sheet.disabled = isDark;
    if (d.sheet) d.sheet.disabled = !isDark;
   }
   this.shader.syncTheme();
   this.syncHostChrome();
  };
  const reduced = isReducedMotion();
  // Android WebView 内禁用 ViewTransition 避免主题反演瞬闪，改用平滑 CSS 变量过渡；冷启非交互应用不触发 ViewTransition
  if (interactive && document.startViewTransition && !reduced && !isNativeMobileShell()) {
   const vtToken = (this._themeVtSeq = (this._themeVtSeq || 0) + 1);
   if (this._activeThemeVt) {
    try { this._activeThemeVt.skipTransition?.(); } catch {}
    this._activeThemeVt = null;
   }
   root.style.setProperty('--vt-x', `${Math.round(clientX)}px`);
   root.style.setProperty('--vt-y', `${Math.round(clientY)}px`);
   root.style.setProperty(
    '--vt-r',
    `${Math.hypot(Math.max(clientX, innerWidth - clientX), Math.max(clientY, innerHeight - clientY))}px`
   );
   root.classList.add('theme-inverting');
   const vt = document.startViewTransition(commit);
   this._activeThemeVt = vt;
   vt.ready?.catch(() => {});
   vt.updateCallbackDone?.catch(() => {});
   vt.finished.catch(() => {}).finally(() => {
    if (vtToken === this._themeVtSeq) {
     this._activeThemeVt = null;
     root.classList.remove('theme-inverting');
    }
   });
  } else {
   commit();
  }
 }

 _initDesktopTitleBar() {
  if (this._desktopTitleBarReady) return;
  this._desktopTitleBarReady = true;
  const isDeskShell = Boolean(window.__KW_DESKTOP_SHELL__ && window.chrome?.webview?.postMessage);
  if (!isDeskShell) return;
  document.documentElement.classList.add('is-desktop-shell');
  const sendWin = (action) => {
   try {
    window.chrome.webview.postMessage({ type: 'kw_window', action });
   } catch {}
  };
  sendWin('use_integrated_titlebar');
  const bar = document.getElementById('kwTitleBar');
  if (bar) {
   bar.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    if (e.target instanceof Element && e.target.closest('button, a, input, [role="button"]')) return;
    if (e.detail >= 2) {
     sendWin('maximize');
     return;
    }
    sendWin('drag');
   });
  }
  document.getElementById('btnWinMin')?.addEventListener('click', () => sendWin('minimize'));
  document.getElementById('btnWinMax')?.addEventListener('click', () => sendWin('maximize'));
  document.getElementById('btnWinClose')?.addEventListener('click', () => sendWin('close'));
 }

 syncHostChrome() {
  try {
   const root = document.documentElement;
   const theme = root.dataset.theme === 'light' ? 'light' : 'dark';
   const cs = getComputedStyle(root);
   const toHex = (val, fallback) => {
    const s = String(val || '').trim();
    if (/^#[0-9a-fA-F]{6}$/.test(s)) return s;
    if (/^#[0-9a-fA-F]{3}$/.test(s)) return `#${s[1]}${s[1]}${s[2]}${s[2]}${s[3]}${s[3]}`;
    const m = s.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
    if (m) {
     const hx = (n) => Math.max(0, Math.min(255, Number(n) || 0)).toString(16).padStart(2, '0');
     return `#${hx(m[1])}${hx(m[2])}${hx(m[3])}`;
    }
    return fallback;
   };
   const rawBg = toHex(cs.getPropertyValue('--shell-bg') || cs.getPropertyValue('--bg'), theme === 'dark' ? '#110F0C' : '#EFE9DC');
   const rawInk = toHex(cs.getPropertyValue('--ink-2') || cs.getPropertyValue('--ink'), theme === 'dark' ? '#C2B6A6' : '#5F5447');
   const rawLine = toHex(cs.getPropertyValue('--line'), theme === 'dark' ? '#2B251F' : '#E2DACB');
   const metaTheme = document.querySelector('meta[name="theme-color"]');
   if (metaTheme) {
    metaTheme.content = rawBg;
   }
   if (typeof window.KnowWeaveNative?.setSystemBars === 'function') {
    window.KnowWeaveNative.setSystemBars(rawBg, theme === 'dark');
   }
   const wv = window.chrome?.webview;
   if (wv && typeof wv.postMessage === 'function') {
    wv.postMessage({
     type: 'kw_theme',
     theme,
     skin: root.dataset.skin || 'atelier',
     bg: rawBg,
     ink: rawInk,
     line: rawLine,
     title: '知络 KnowWeave',
    });
   }
  } catch {}
 }

 syncNavShape(targetView = this.currentView, targetHomeMode = this.chat?.homeMode) {
  const isDaily = targetView === 'chat' && targetHomeMode === 'daily';
  document.querySelectorAll('#globalRail .nav-btn, #mainNav .nav-btn').forEach((b) => {
   const v = b.dataset.view;
   if (v === 'daily') {
    b.classList.toggle('active', isDaily);
   } else if (v === 'chat') {
    const hasSiblingDaily = Boolean(b.parentElement?.querySelector('[data-view="daily"]'));
    b.classList.toggle('active', hasSiblingDaily ? (targetView === 'chat' && !isDaily) : targetView === 'chat');
    b.dataset.homeMode = isDaily ? 'daily' : 'chat';
   } else {
    b.classList.toggle('active', v === targetView || (v === 'learn' && targetView === 'store'));
   }
  });
  this._syncSidebarNavIndicator();
  this.petalOrb?.sync?.();
 }

 _syncSidebarNavIndicator() {
  const nav = document.getElementById('mainNav');
  if (!nav) return;
  let ind = nav.querySelector('.kw-sb-nav-indicator');
  if (!ind) {
   ind = document.createElement('div');
   ind.className = 'kw-sb-nav-indicator';
   ind.setAttribute('aria-hidden', 'true');
   nav.prepend(ind);
   nav.classList.add('has-indicator');
  }
  const activeBtn = nav.querySelector('.nav-btn.active');
  const activeView = activeBtn?.dataset?.view || '';
  const isStudio = activeView === 'studio';
  const prevWasStudio = this._prevNavGroupStudio === true;
  this._prevNavGroupStudio = isStudio;

  if (!activeBtn || isStudio || (window.innerWidth || 1280) <= 860) {
   ind.classList.add('is-cross-group');
   ind.classList.remove('is-visible');
   return;
  }
  const top = activeBtn.offsetTop;
  const h = activeBtn.offsetHeight || 34;
  ind.classList.toggle('is-cross-group', prevWasStudio || isReducedMotion());
  ind.style.height = `${h}px`;
  ind.style.transform = `translateY(${top}px)`;
  ind.classList.add('is-visible');
 }

 _mountStudioOverlayLayer(studioEl, prevFocus = null) {
  if (!studioEl) return;
  studioEl.setAttribute('role', 'dialog');
  studioEl.setAttribute('aria-modal', 'true');
  studioEl.setAttribute('tabindex', '-1');
  this._studioOverlayPop?.({ restore: false });
  this._studioOverlayPop = pushOverlayLayer({
   id: 'studio-overlay',
   element: studioEl,
   onClose: () => this.closeStudioOverlay(),
   trapFocus: true,
   restoreFocus: true,
   prevFocus,
  });
 }

 _unmountStudioOverlayLayer({ restore = true } = {}) {
  const studioEl = document.getElementById('view-studio');
  if (studioEl) {
   studioEl.removeAttribute('role');
   studioEl.removeAttribute('aria-modal');
   studioEl.removeAttribute('tabindex');
  }
  const pop = this._studioOverlayPop;
  this._studioOverlayPop = null;
  pop?.({ restore });
 }

 closeStudioOverlay() {
  clearTimeout(this._studioCloseTimer);
  this._studioCloseTimer = 0;
  const studioEl = document.getElementById('view-studio');
  if (studioEl) {
   const finishHide = () => {
    this._studioCloseTimer = 0;
    if (this.currentView === 'studio' && !studioEl.classList.contains('is-closing')) return;
    studioEl.classList.remove('active', 'is-modal-overlay', 'is-closing');
   };
   if (!isReducedMotion() && studioEl.classList.contains('is-modal-overlay')) {
    studioEl.classList.add('is-closing');
    this._studioCloseTimer = window.setTimeout(finishHide, scaledMs(100));
   } else {
    finishHide();
   }
  }
  this._unmountStudioOverlayLayer({ restore: true });
  const back = this._studioReturnView && this._studioReturnView !== 'studio' ? this._studioReturnView : 'chat';
  if (back === 'chat' && (this._studioReturnHomeMode === 'daily' || this._studioReturnHomeMode === 'chat') && this.chat) {
   this.chat.homeMode = this._studioReturnHomeMode;
  }
  this.currentView = back;
  const shellEl = document.getElementById('shell');
  if (shellEl) shellEl.dataset.activeView = back;
  document.querySelectorAll('.stage > .view').forEach((sec) => {
   sec.classList.toggle('active', sec.id === `view-${back}`);
  });
  this.syncNavShape();
  this.shader?._syncLoop?.();
  try {
   const reloadAndRenderDaily = () => {
    if (!this.daily?.load) return;
    Promise.resolve(this.daily.load(true))
     .then(() => {
      const dailyEl = document.getElementById('homeDailyLayer');
      if (this.chat?.homeMode === 'daily' && dailyEl?.isConnected) {
       this.daily.renderInto(dailyEl);
      }
     })
     .catch(() => {});
   };
   if (back === 'daily') {
    reloadAndRenderDaily();
   } else if (back === 'chat') {
    if (this.chat?.homeMode === 'daily') {
     reloadAndRenderDaily();
    } else {
     if (this.daily?._dirty) reloadAndRenderDaily();
     this.chat?.render?.();
    }
   } else if (back === 'learn') {
    this.learn?.render?.();
   } else if (back === 'notes') {
    this.notes?.render?.();
   } else if (back === 'media') {
    this.media?.render?.();
   } else if (back === 'store') {
    this.store?.render?.();
   }
  } catch {}
 }

 _refreshNavDueBadge() {
  clearTimeout(this._navDueTimer);
  this._navDueTimer = setTimeout(async () => {
   const badge = document.getElementById('navLearnDueBadge');
   if (!badge || isMobileUnconfigured()) return;
   try {
    const due = await api.get('/api/learn/cards/due?limit=20');
    const n = Array.isArray(due) ? due.length : 0;
    if (n > 0) {
     badge.textContent = n > 99 ? '99+' : String(n);
     badge.classList.remove('hidden');
    } else {
     badge.textContent = '';
     badge.classList.add('hidden');
    }
   } catch {}
  }, 260);
 }

 openMobileNavDrawer() {
  const sb = document.getElementById('sidebar');
  const bd = document.getElementById('sbBackdrop');
  if (!sb) return;
  closePopover();
  clearTimeout(this._sbBdCloseTimer);
  bd?.classList.remove('is-closing');
  sb.classList.add('mobile-open', 'mob-open');
  bd?.classList.add('show');
 }

 closeAllMobileDrawers({ immediate = false } = {}) {
  const sb = document.getElementById('sidebar');
  const bd = document.getElementById('sbBackdrop');
  const wasOpen = Boolean(
   sb?.classList.contains('mobile-open') || sb?.classList.contains('mob-open') || bd?.classList.contains('show')
  );
  sb?.classList.remove('mobile-open', 'mob-open');
  clearTimeout(this._sbBdCloseTimer);
  if (bd) {
   bd.classList.remove('show', 'open');
   if (!immediate && wasOpen && (window.innerWidth || 1280) <= 860 && !isReducedMotion()) {
    bd.classList.add('is-closing');
    this._sbBdCloseTimer = setTimeout(() => {
     bd.classList.remove('is-closing');
    }, 250);
   } else {
    bd.classList.remove('is-closing');
   }
  }
  document.querySelectorAll('.vault-tree.mobile-open, .vault-backlinks.mobile-open').forEach((el) => {
   el.classList.remove('mobile-open');
  });
  document.querySelectorAll('.vault-drawer-backdrop.show, .vault-drawer-backdrop.is-closing').forEach((el) => {
   el.classList.remove('show', 'is-closing');
  });
 }

 async switchView(view, param = null, originEvOrEl = null, { fast = false } = {}) {
  const switchSeq = (this._switchSeq = (this._switchSeq || 0) + 1);
  this.closeAllMobileDrawers();
  this.chat?._snapshotLiveComposerDrafts?.();
  closePopover();
  clearTransientToasts();
  if (view !== 'learn') {
   this.store?.closeMiniWindow?.();
  }
  closeAllModals();
  document.querySelectorAll('.kw-ctx-effort-pop').forEach((el) => el.remove());

  let explicitHomeMode = null;
  if (view === 'daily') {
   explicitHomeMode = 'daily';
   view = 'chat';
  } else if (
   view === 'chat' &&
   originEvOrEl?.currentTarget?.dataset?.view === 'chat' &&
   originEvOrEl?.currentTarget?.parentElement?.querySelector?.('[data-view="daily"]')
  ) {
   explicitHomeMode = 'chat';
  }

  // 仅当显式传 { mini: true } 时以小窗打开；默认直接展开完整卡片式资料商城（#view-store）
  if (view === 'store' && param?.mini === true) {
   const initialTab = param?.tab || (param?.kind === 'notes' || param?.kind === 'worksheet' ? 'docs' : param?.kind) || 'all';
   if (this.currentView !== 'learn') {
    await this.switchView('learn', null, originEvOrEl, { fast });
   }
   this.store?.openMiniWindow?.({
    initialTab,
    anchorEl: document.getElementById('btnLearnOpenStore'),
    onInstalled: async () => {
     try {
      const sets = await api.get('/api/learn/sets');
      if (this.learn?.data) this.learn.data.sets = sets || [];
      this.learn?.render?.();
     } catch {}
    },
    onUseQuestionSet: async (setId) => {
     if (this.learn) {
      this.learn.tab = 'practice';
      await this.learn.show(setId ? { setId } : {});
     }
    },
   });
   return;
  }
  if (view === 'store') {
   const inferredReturn =
    param?.returnView ||
    (this.currentView === 'studio' ? 'studio_kb' : this.currentView === 'notes' ? 'notes' : 'learn');
   param = { ...(typeof param === 'object' && param ? param : {}), fullView: true, returnView: inferredReturn };
  }

  const isMob = (window.innerWidth || 1280) <= 860;

  // 桌面端「设置与工坊」作为独立居中悬浮大面板打开，保留底层工作区上下文零双侧栏挤压
  if (!isMob && view === 'studio') {
   cancelMorphTransition();
   clearTimeout(this._studioCloseTimer);
   this._studioCloseTimer = 0;
   if (this.currentView === 'studio') {
    if (param) await this.studio.show(param);
    else this.closeStudioOverlay();
    return;
   }
   const prevFocus =
    originEvOrEl?.currentTarget instanceof HTMLElement
     ? originEvOrEl.currentTarget
     : document.activeElement instanceof HTMLElement
       ? document.activeElement
       : null;
   this._studioReturnView = this.currentView || 'chat';
   this._studioReturnHomeMode = this.chat?.homeMode || 'daily';
   this.currentView = 'studio';
   const studioEl = document.getElementById('view-studio');
   studioEl?.classList.remove('is-closing');
   studioEl?.classList.add('active', 'is-modal-overlay');
   this._mountStudioOverlayLayer(studioEl, prevFocus);
   this.syncNavShape();
   await this.studio.show(param);
   requestAnimationFrame(() => {
    if (studioEl?.classList.contains('is-modal-overlay') && !studioEl.contains(document.activeElement)) {
     studioEl.focus({ preventScroll: true });
    }
   });
   return;
  }

  // 若从桌面端设置悬浮窗切往其它一级视图，先收起设置悬浮层；若目标正是底层已打开的同一视图则直接平稳回到该视图，不触发自转场
  const studioEl = document.getElementById('view-studio');
  const prevWasStudioOverlay = Boolean(!isMob && this.currentView === 'studio' && studioEl?.classList.contains('is-modal-overlay') && view !== 'studio');
  const studioUnderlyingView = prevWasStudioOverlay ? (this._studioReturnView || 'chat') : null;
  if (prevWasStudioOverlay) {
   clearTimeout(this._studioCloseTimer);
   this._studioCloseTimer = 0;
   studioEl.classList.remove('active', 'is-modal-overlay', 'is-closing');
   this._unmountStudioOverlayLayer({ restore: false });
  }

  if (prevWasStudioOverlay && view === studioUnderlyingView) {
   this.currentView = view;
   const shellEl = document.getElementById('shell');
   if (shellEl) shellEl.dataset.activeView = view;
   this.syncNavShape(view, view === 'chat' ? (explicitHomeMode || this.chat.homeMode) : this.chat?.homeMode);
   if (view === 'chat') {
    if (explicitHomeMode && explicitHomeMode !== this.chat.homeMode) {
     await this.chat.setHomeMode(explicitHomeMode, originEvOrEl, {
      skipAnim: Boolean(fast || isMob),
      refreshDaily: explicitHomeMode === 'daily',
     });
     this.syncNavShape();
     return;
    }
    if (this.chat.homeMode === 'daily' && this.daily?._dirty) {
     this.daily._dirty = false;
     Promise.resolve(this.daily.load(true))
      .then(() => {
       const dailyEl = document.getElementById('homeDailyLayer');
       if (this.currentView === 'chat' && this.chat.homeMode === 'daily' && dailyEl?.isConnected) {
        this.daily.renderInto(dailyEl);
       }
      })
      .catch(() => {});
    }
   } else if (view === 'notes' && param) {
    await this.notes.show(param);
   } else if (view === 'graph' && param) {
    await this.graph.show(param);
   } else if (view === 'media' && param) {
    await this.media.show(param);
   } else if (view === 'store' && param) {
    await this.store.show(param);
   }
   this.shader?._syncLoop?.();
   return;
  }

  if (this.currentView === view) {
   if (view === 'chat') {
    if (explicitHomeMode) {
     await this.chat.setHomeMode(explicitHomeMode, originEvOrEl, {
      skipAnim: Boolean(fast || isMob),
      refreshDaily: explicitHomeMode === 'daily',
     });
     this.syncNavShape();
     return;
    }
    if (originEvOrEl && !fast) {
     const nextMode = this.chat.homeMode === 'daily' ? 'chat' : 'daily';
     await this.chat.setHomeMode(nextMode, originEvOrEl, {
      skipAnim: Boolean(isMob),
      refreshDaily: nextMode === 'daily',
     });
     return;
    }
    if (fast) {
     this.chat.render();
     this.syncNavShape();
     return;
    }
   }
   if (view === 'notes' && param) await this.notes.show(param);
   else if (view === 'graph' && param) await this.graph.show(param);
   else if (view === 'media' && param) await this.media.show(param);
   else if (view === 'store' && param) await this.store.show(param);
   else if (view === 'studio' && param) await this.studio.show(param);
   return;
  }

  if (view === 'studio' && this.currentView !== 'studio') {
   this._studioReturnView = this.currentView || 'chat';
   this._studioReturnHomeMode = this.chat?.homeMode || 'daily';
  }
  if (view === 'chat' && explicitHomeMode) {
   this.chat.homeMode = explicitHomeMode;
  }

  const prevView = this.currentView === 'studio' ? (this._studioReturnView || 'chat') : this.currentView;
  const outgoingEl = document.getElementById(`view-${prevView}`);
  const incomingEl = document.getElementById(`view-${view}`);
  const leavingGraph = prevView === 'graph' && view !== 'graph';
  const deferGraphHide = Boolean(!fast && !isMob && leavingGraph);
  let afterSwapLoad = null;

  const commitView = () => {
   if (switchSeq !== this._switchSeq) return;
   if (leavingGraph && !deferGraphHide) {
    this.graph.hide();
   }
   if (prevView === 'media' && view !== 'media') {
    this.media.hide();
   }
   if (prevView === 'notes' && view !== 'notes') {
    this.notes?.hide?.();
   }
   this.currentView = view;
   const shellEl = document.getElementById('shell');
   if (shellEl && view !== 'studio') shellEl.dataset.activeView = view;
   this._touchViewLru(view);
   this.syncNavShape();
   document.querySelectorAll('.stage > .view').forEach((sec) => {
    const isActive = sec.id === `view-${view}`;
    sec.classList.toggle('active', isActive);
    if (!isActive) sec.style.removeProperty('clip-path');
   });
   if (leavingGraph) {
    this.shader?._syncLoop?.();
   }

   if (view === 'notes') afterSwapLoad = this.notes.show(param);
   else if (view === 'graph') afterSwapLoad = this.graph.show(param);
   else if (view === 'learn') afterSwapLoad = this.learn.show(param);
   else if (view === 'store') afterSwapLoad = this.store.show(param);
   else if (view === 'media') afterSwapLoad = this.media.show(param);
   else if (view === 'studio') afterSwapLoad = this.studio.show(param);
   else if (view === 'chat') {
    this.chat.render();
    if (this.chat.homeMode === 'daily' && (explicitHomeMode === 'daily' || !this.daily?.data || this.daily?._dirty)) {
     this.daily._dirty = false;
     this.refreshDaily(false)
      .then(() => {
       const dailyEl = document.getElementById('homeDailyLayer');
       if (this.currentView === 'chat' && this.chat.homeMode === 'daily' && dailyEl?.isConnected) {
        this.daily.renderInto(dailyEl);
       }
      })
      .catch(() => {});
    }
   }
  };

  // 立即更新导航激活态，防止快速连点切换时出现双高亮或过渡延迟错位
  this.syncNavShape(view, view === 'chat' ? (explicitHomeMode || this.chat.homeMode) : this.chat?.homeMode);

  if (fast || isMob) {
   cancelMorphTransition();
   commitView();
   if (
    isMob &&
    !fast &&
    incomingEl &&
    typeof incomingEl.animate === 'function' &&
    !isReducedMotion() &&
    document.documentElement.dataset.animViewMorph !== '0'
   ) {
    try { incomingEl._kwMobEnterAnim?.cancel?.(); } catch {}
    const mobAnim = incomingEl.animate(
     [{ opacity: 0.01 }, { opacity: 1 }],
     { duration: scaledMs(170), easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'none' }
    );
    incomingEl._kwMobEnterAnim = mobAnim;
    mobAnim.onfinish = () => { if (incomingEl._kwMobEnterAnim === mobAnim) incomingEl._kwMobEnterAnim = null; };
    mobAnim.oncancel = () => { if (incomingEl._kwMobEnterAnim === mobAnim) incomingEl._kwMobEnterAnim = null; };
    const mobBody =
     incomingEl.id !== 'view-graph'
      ? incomingEl.querySelector(':scope > .scroll-page, :scope > .home-morph-host, :scope > .vault-layout, :scope > .studio-layout')
      : null;
    if (mobBody instanceof HTMLElement && typeof mobBody.animate === 'function') {
     let isFixed = false;
     try { isFixed = getComputedStyle(mobBody).position === 'fixed'; } catch {}
     if (!isFixed) {
      mobBody.animate(
       [{ transform: 'translate3d(0, 6px, 0)' }, { transform: 'translate3d(0, 0, 0)' }],
       { duration: scaledMs(170), easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'none' }
      );
     }
    }
   }
   if (afterSwapLoad) await afterSwapLoad;
   return;
  }

  const fromShape = prevView === 'chat' ? this.chat.homeMode || 'daily' : prevView;
  const toShape = view === 'chat' ? this.chat.homeMode || 'daily' : view;
  const { x, y } = getOriginFromEvent(originEvOrEl);

  await runMorphTransition({
   fromShape,
   toShape,
   originX: x,
   originY: y,
   outgoingEl,
   incomingEl,
   useViewTransition: false,
   onCommit: commitView,
  });
  if (outgoingEl) outgoingEl.style.removeProperty('clip-path');
  if (incomingEl) incomingEl.style.removeProperty('clip-path');
  if (deferGraphHide && this.currentView !== 'graph') {
   this.graph.hide();
   this.shader?._syncLoop?.();
  }
  if (afterSwapLoad) await afterSwapLoad;
 }

 async openUnifiedCodePractice(exercise = null) {
  this.chat.homeMode = 'chat';
  if (this.currentView !== 'chat') {
   await this.switchView('chat', null, null, { fast: true });
  }
  this.chat.openCodePracticeDeck({ exercise });
 }

 async openNoteByPath(path) {
  if (typeof path === 'string' && path.trim()) {
   const stem = path.split('/').pop().replace(/\.md$/i, '');
   recordRecentItem({ kind: 'note', id: path, title: stem || path, sub: path, view: 'notes', param: path });
  }
  await this.switchView('notes', path);
 }

 async openNoteByTitle(title) {
  await this.notes.openByTitle(title);
 }

 _touchViewLru(view) {
  this._viewLru = [view, ...(this._viewLru || []).filter((v) => v !== view)];
  const maxAlive = (window.innerWidth || 1280) <= 860 ? 3 : 5;
  while (this._viewLru.length > maxAlive) {
   const evicted = this._viewLru.pop();
   if (!evicted || evicted === 'chat' || evicted === this.currentView) continue;
   if (evicted === 'graph') this.graph?.hide?.();
   else if (evicted === 'media') this.media?.hide?.();
   else if (evicted === 'notes') this.notes?.hide?.();
   const sec = document.getElementById(`view-${evicted}`);
   if (sec && !sec.classList.contains('active')) {
    sec.innerHTML = '';
   }
  }
 }

 bindGlobalShell() {
  const syncMobileDrawerCopy = () => {
   const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
   const sInpEl = document.getElementById('sessionSearch');
   if (sInpEl) {
    if (isMob) {
     sInpEl.setAttribute('data-i18n-placeholder', 'nav.search_mob_ph');
     sInpEl.placeholder = t('nav.search_mob_ph');
    } else {
     sInpEl.removeAttribute('data-i18n-placeholder');
     sInpEl.placeholder = translateUiString('筛选历史对话…');
    }
   }
   const topSearchPh = document.querySelector('#kwTopSearchTrigger .kw-tb-search-ph');
   if (topSearchPh) {
    topSearchPh.textContent = translateUiString('跳转、搜索或执行操作');
   }
   const setSmartTip = (el, tipTxt) => {
    if (!el) return;
    if (el.hasAttribute('data-tip') || el.hasAttribute('data-kw-tip')) {
     el.setAttribute('data-kw-tip', tipTxt);
     el.removeAttribute('title');
    } else {
     el.title = tipTxt;
    }
   };
   const colBtn = document.getElementById('btnCollapseSb');
   setSmartTip(colBtn, t('nav.collapse_tip'));
   const newChatBtn = document.getElementById('btnNewChat');
   if (newChatBtn) {
    setSmartTip(newChatBtn, t('nav.new_chat'));
    const sp = newChatBtn.querySelector('span');
    if (sp) sp.textContent = t('nav.new_chat');
   }
   const newModeBtn = document.getElementById('btnNewModeMenu');
   setSmartTip(newModeBtn, t('nav.mode_tip'));
   applyStaticI18n(document);
  };
  this._syncMobileDrawerCopy = syncMobileDrawerCopy;
  syncMobileDrawerCopy();

  // 恢复桌面侧栏收展状态（localStorage 持久化）
  try {
   if (window.innerWidth > 860 && localStorage.getItem('kw_sb_collapsed_v1') === '1') {
    document.getElementById('shell')?.classList.add('collapsed');
   }
  } catch {}

  this._toggleSidebarCollapsed = () => {
   if ((window.innerWidth || 1280) <= 860) {
    document.getElementById('sidebar')?.classList.remove('mobile-open');
    return;
   }
   const sh = document.getElementById('shell');
   if (!sh) return;
   clearTimeout(this._sbCollapseTimer);
   clearTimeout(this._sbSettleTimer);
   const willCollapse = !sh.classList.contains('collapsed');
   const animate = document.documentElement.dataset.animSidebar !== '0' && !isReducedMotion();
   const colBtn = document.getElementById('btnCollapseSb');
   sh.classList.remove('is-sb-collapsing', 'is-sb-expanding');
   if (!animate) {
    const collapsed = sh.classList.toggle('collapsed');
    colBtn?.setAttribute('aria-expanded', String(!collapsed));
    try { localStorage.setItem('kw_sb_collapsed_v1', collapsed ? '1' : '0'); } catch {}
    requestAnimationFrame(() => this._syncSidebarNavIndicator());
    return;
   }
   if (willCollapse) {
    // 保持文字在 300ms 列宽平滑收拢期间渐隐滑出，待收拢到位后再置 display:none，零瞬间消失感
    sh.classList.add('is-sb-collapsing', 'collapsed');
    colBtn?.setAttribute('aria-expanded', 'false');
    try { localStorage.setItem('kw_sb_collapsed_v1', '1'); } catch {}
    requestAnimationFrame(() => this._syncSidebarNavIndicator());
    this._sbCollapseTimer = setTimeout(() => {
     sh.classList.remove('is-sb-collapsing');
     this._syncSidebarNavIndicator();
    }, scaledMs(300));
   } else {
    // 展开列宽同时令文字保持隐藏 45ms，随后顺着展开轨丝滑滑入，连点随时平滑反向
    sh.classList.add('is-sb-expanding');
    sh.classList.remove('collapsed');
    colBtn?.setAttribute('aria-expanded', 'true');
    try { localStorage.setItem('kw_sb_collapsed_v1', '0'); } catch {}
    requestAnimationFrame(() => this._syncSidebarNavIndicator());
    this._sbCollapseTimer = setTimeout(() => {
     sh.classList.remove('is-sb-expanding');
    }, scaledMs(45));
    this._sbSettleTimer = setTimeout(() => {
     this._syncSidebarNavIndicator();
    }, scaledMs(315));
   }
  };

  this._syncTopStatusIndicator = () => {
   const dot = document.getElementById('kwTopStatusDot');
   if (!dot) return;
   const conflicts = getPendingSyncConflicts().length;
   const uncfg = isMobileUnconfigured();
   dot.classList.toggle('is-warn', conflicts > 0 || uncfg);
   dot.classList.remove('is-err');
   const btn = document.getElementById('btnTopStatusMenu');
   if (btn) {
    btn.title = conflicts > 0
     ? translateUiString(`待确认同步冲突 (${conflicts})`)
     : translateUiString('服务连接与同步状态');
   }
  };

  document.getElementById('btnCollapseSb')?.addEventListener('click', () => {
   this._toggleSidebarCollapsed();
  });

  document.getElementById('btnTopStatusMenu')?.addEventListener('click', (e) => {
   const conflicts = getPendingSyncConflicts().length;
   const items = [
    {
     value: 'server',
     icon: ICONS.modelLocal,
     label: '服务连接与局域网同步',
     sub: isMobileUnconfigured()
      ? '当前为本地离线模式，可连接电脑或自托管服务'
      : '查看本机后端地址或切换服务器',
    },
    {
     value: 'models',
     icon: ICONS.model,
     label: '模型与本地模型服务',
     sub: '管理云端 API 与本地 OpenAI 兼容模型',
    },
    {
     value: 'sync',
     icon: conflicts > 0 ? ICONS.alert : ICONS.branch,
     label: conflicts > 0 ? `待确认同步冲突 (${conflicts})` : '多端同步与备份',
     sub: conflicts > 0 ? '有需要手动确认的跨设备冲突条目' : '局域网同步、导入导出与数据快照',
    },
    {
     value: 'prefs',
     icon: ICONS.tune,
     label: '外观与偏好设置',
     sub: '皮肤、字体、界面动效与学习偏好',
    },
   ];
   openPopover(
    e.currentTarget,
    items,
    '',
    (val) => {
     if (val === 'server') {
      openServerConfigModal({ onSaved: () => location.reload() });
     } else if (val === 'models') {
      this.switchView('studio', 'models');
     } else if (val === 'sync') {
      this.switchView('studio', 'sync');
     } else if (val === 'prefs') {
      this.switchView('studio', 'prefs');
     }
    },
    { headerTitle: '服务连接与同步状态', width: 292 }
   );
  });

  let lastWasMob = (window.innerWidth || 1280) <= 860;
  let bpResizeTimer = 0;
  const handleViewportChange = () => {
   const sh = document.getElementById('shell');
   const nowMob = (window.innerWidth || 1280) <= 860;
   if (nowMob) {
    sh?.classList.remove('collapsed');
   } else {
    // 跨过 860px 回到桌面视口时立即清理全部移动抽屉与遮罩，防止 #sbBackdrop 残留阻断点击
    this.closeAllMobileDrawers({ immediate: true });
    try {
     sh?.classList.toggle('collapsed', localStorage.getItem('kw_sb_collapsed_v1') === '1');
    } catch {}
   }
   syncMobileDrawerCopy();
   requestAnimationFrame(() => this._syncSidebarNavIndicator());
   if (nowMob !== lastWasMob) {
    lastWasMob = nowMob;
    this.closeAllMobileDrawers();
    if (nowMob) {
     this.chat?.collapseInspectorForNarrowViewport?.();
    }
    const locAp = this._readLocalPrefsObject()?.appearance || {};
    const curMotif = locAp.canvas_motif || this.shader.motif || 'inversion_grid';
    const nextEffMo = this._resolveEffectiveMotion(locAp, nowMob);
    this._applyMotionDatasets(curMotif, nextEffMo, nowMob);
    this.shader?.configure?.({ motif: curMotif, motion: nextEffMo });
    clearTimeout(bpResizeTimer);
    bpResizeTimer = setTimeout(() => {
     const studioEl = document.getElementById('view-studio');
     if (this.currentView === 'studio' && studioEl) {
      if (nowMob) {
       this.closeAllMobileDrawers();
       document.getElementById('shell')?.classList.remove('collapsed');
       studioEl.classList.remove('is-modal-overlay');
       this._unmountStudioOverlayLayer({ restore: false });
       document.querySelectorAll('.stage > .view').forEach((sec) => {
        sec.classList.toggle('active', sec.id === 'view-studio');
       });
       this.studio?.show?.(null);
      } else {
       const ret = this._studioReturnView && this._studioReturnView !== 'studio' ? this._studioReturnView : 'chat';
       document.querySelectorAll('.stage > .view').forEach((sec) => {
        sec.classList.toggle('active', sec.id === 'view-studio' || sec.id === `view-${ret}`);
       });
       studioEl.classList.add('is-modal-overlay');
       this._mountStudioOverlayLayer(studioEl);
       this.studio?.show?.(this.studio.activeTab || 'prefs');
      }
     } else if (this.currentView === 'store') {
      this.store?.render?.();
     }
    }, 60);
   }
  };
  window.addEventListener('resize', handleViewportChange, { passive: true });
  window.matchMedia?.('(max-width: 860px)')?.addEventListener?.('change', handleViewportChange);
  window.addEventListener('pagehide', () => this.flushPendingAppearancePatch());
  document.addEventListener('visibilitychange', () => {
   if (document.visibilityState === 'hidden') this.flushPendingAppearancePatch();
  });

  document.getElementById('sbBackdrop')?.addEventListener('click', () => {
   this.closeAllMobileDrawers();
  });
  document.getElementById('btnCloseMobSidebar')?.addEventListener('click', () => {
   this.closeAllMobileDrawers();
  });
  document.getElementById('btnMobSidebarSearch')?.addEventListener('click', () => {
   this.closeAllMobileDrawers();
   this.openCommandPalette();
  });
  if (!this._mobNavDelegated) {
   this._mobNavDelegated = true;
   document.addEventListener('click', (e) => {
    const trigger = e.target?.closest?.('[data-open-mob-nav]');
    if (!trigger) return;
    e.preventDefault();
    e.stopPropagation();
    this.openMobileNavDrawer();
   });
  }

  document.getElementById('btnNewChat')?.addEventListener('click', (e) => {
   this.chat.createNewSession('chat', '', '', getOriginFromEvent(e));
  });
  document.getElementById('btnNewModeMenu')?.addEventListener('click', (e) => {
   const origin = getOriginFromEvent(e);
   const modeItems = [
    ...MATH_META.modes,
    {
     value: 'incognito',
     sym: '⊘',
     icon: ICONS.incognito,
     label: '临时无痕对话',
     sub: '不参考也不写入个人记忆、历史记录与知识网',
    },
   ];
   const splitGroup = e.currentTarget.closest('.new-chat-group');
   const groupW = splitGroup ? Math.round(splitGroup.getBoundingClientRect().width) : 268;
   openPopover(
    e.currentTarget,
    modeItems,
    'chat',
    (modeVal) => {
     if (modeVal === 'incognito') {
      this.chat.createNewSession('chat', '', '', origin, { incognito: true });
      return;
     }
     this.chat.createNewSession(modeVal, '', '', origin);
    },
    {
     alignTo: splitGroup || e.currentTarget,
     matchAnchorWidth: (window.innerWidth || 1280) <= 860,
     width: Math.max(256, groupW),
     maxHeight: 520,
    }
   );
  });

  const sInp = document.getElementById('sessionSearch');
  let timer = null;
  sInp?.addEventListener('input', () => {
   clearTimeout(timer);
   timer = setTimeout(() => this.chat.refreshSessions(sInp.value.trim()), 180);
  });

  // 主工作区导航（桌面主导航栏与手机圆盘功能球统一 7 项一级目的地）
  document.querySelectorAll('#globalRail .nav-btn, #mainNav .nav-btn').forEach((btn) => {
   btn.onclick = (e) => this.switchView(btn.dataset.view, null, e);
  });

  document.getElementById('btnRailBrand')?.addEventListener('click', (e) => {
   if (e.detail > 0) e.currentTarget?.blur?.();
   this.switchView('daily', null, e);
  });

  document.getElementById('btnUserPrefs')?.addEventListener('click', (e) => {
   this.switchView('studio', 'prefs', e);
  });

  document.getElementById('btnSkinQuick')?.addEventListener('click', (e) => {
   this.openSkinQuickMenu(e.currentTarget);
  });

  const handleThemeFlip = (e) => {
   const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
   this.applyTheme(next, e.clientX, e.clientY, { persist: true });
  };
  document.getElementById('btnThemeInvert')?.addEventListener('click', handleThemeFlip);
  document.getElementById('btnMobThemeInvert')?.addEventListener('click', handleThemeFlip);
  document.getElementById('kwTopSearchTrigger')?.addEventListener('click', () => {
   this.openCommandPalette();
  });

  // 点击桌面端设置居中大面板外部遮罩自动关闭
  document.getElementById('view-studio')?.addEventListener('pointerdown', (e) => {
   if (e.target === e.currentTarget && e.currentTarget.classList.contains('is-modal-overlay')) {
    this.closeStudioOverlay();
   }
  });

  // 全局快捷键：Ctrl+K 命令面板、Ctrl+/ 快捷键速查、Ctrl+1..7 直达 7 大一级导航、Ctrl+B 折叠侧栏、Ctrl+\ 双栏会话、Esc 关闭移动侧栏
  const NAV_DIGIT_MAP = {
   '1': 'daily',
   '2': 'chat',
   '3': 'notes',
   '4': 'graph',
   '5': 'learn',
   '6': 'media',
   '7': 'studio',
  };
  addEventListener('keydown', (e) => {
   if (e.key === 'Escape') {
    const sb = document.getElementById('sidebar');
    if (sb?.classList.contains('mobile-open') || sb?.classList.contains('mob-open')) {
     e.preventDefault();
     this.closeAllMobileDrawers();
     return;
    }
   }
   const mod = e.ctrlKey || e.metaKey;
   if (!mod) return;
   const keyLow = String(e.key || '').toLowerCase();
   if (keyLow === 'b' && !e.shiftKey && !e.altKey) {
    e.preventDefault();
    if ((window.innerWidth || 1280) <= 860) return;
    this._toggleSidebarCollapsed();
   } else if (e.key === '\\' && !e.altKey) {
    e.preventDefault();
    if ((window.innerWidth || 1280) <= 860) return;
    if (this.chat.splitSid) {
     this.chat.splitSid = null;
     this.chat.render();
    } else {
     this.chat.openInSplit(this.chat.activeSid);
    }
   } else if (keyLow === 'k' && !e.altKey) {
    e.preventDefault();
    this.openCommandPalette();
   } else if ((e.key === '/' || e.code === 'Slash') && !e.altKey) {
    e.preventDefault();
    openShortcutsModal();
   } else if (!e.shiftKey && !e.altKey && NAV_DIGIT_MAP[e.key]) {
    e.preventDefault();
    const dest = NAV_DIGIT_MAP[e.key];
    const navBtnEl = document.querySelector(`#mainNav .nav-btn[data-view="${dest}"]`);
    const fastOnly = document.documentElement.dataset.animViewMorph === '0';
    this.switchView(dest, null, navBtnEl, { fast: fastOnly });
   }
  });
 }

 bindAndroidBackHandler() {
  window.__kwHandleAndroidBack = () => {
   if (closeTopOverlay()) return true;
   const mpOv = document.querySelector('.kw-model-picker-overlay');
   if (mpOv) {
    mpOv.remove();
    return true;
   }
   const ctxPop = document.querySelector('.kw-ctx-effort-pop');
   if (ctxPop) {
    ctxPop.remove();
    return true;
   }
   const sb = document.getElementById('sidebar');
   if (sb?.classList.contains('mobile-open') || sb?.classList.contains('mob-open')) {
    this.closeAllMobileDrawers();
    return true;
   }
   if (this.spiroWidget && ['expanded', 'unfolding'].includes(this.spiroWidget.engine?.state)) {
    this.spiroWidget.engine.collapseToIdle();
    return true;
   }
   if (this.currentView === 'chat' && this.chat?.inspectorOpen && (window.innerWidth || 1280) <= 920) {
    if (typeof this.chat.closeInspectorAnimated === 'function') {
     this.chat.closeInspectorAnimated({ markManual: false });
    } else {
     this.chat.inspectorOpen = false;
     this.chat.render();
    }
    return true;
   }
   if (this.store?._miniHost?.classList.contains('is-open')) {
    this.store.closeMiniWindow();
    return true;
   }
   if (this.currentView === 'studio') {
    const isMob = (window.innerWidth || 1280) <= 860;
    if (isMob && !this.studio.mobileIndexOpen) {
     this.studio.mobileIndexOpen = true;
     this.studio.renderShell();
     return true;
    }
    this.studio.exitToChatWorkspace();
    return true;
   }
   if (this.currentView !== 'chat') {
    this.switchView('chat', null, null, { fast: true });
    return true;
   }
   return false;
  };
 }

 openCommandPalette() {
  if (typeof this._cmdPaletteClose === 'function') {
   const closeExisting = this._cmdPaletteClose;
   this._cmdPaletteClose = null;
   closeExisting({ reason: 'toggle' });
   return;
  }

  const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  const curView = this.currentView === 'chat' && this.chat?.homeMode === 'daily' ? 'daily' : this.currentView;
  const triggerEl = !isMob ? document.getElementById('kwTopSearchTrigger') : null;
  const studioOverlayOpen = Boolean(document.getElementById('view-studio')?.classList.contains('is-modal-overlay'));
  const rawRect = triggerEl && !studioOverlayOpen ? triggerEl.getBoundingClientRect() : null;
  const isAnchored = Boolean(rawRect && rawRect.width >= 80 && rawRect.height >= 20 && rawRect.bottom > 0);
  const pillW = isAnchored ? Math.round(rawRect.width) : 340;
  const pillH = isAnchored ? Math.round(rawRect.height) : 32;
  const anchorTop = isAnchored ? Math.max(4, Math.round(rawRect.top)) : 56;
  const targetW = Math.min(580, Math.max(pillW, Math.round((window.innerWidth || 1280) * 0.92)));
  const expressive = !isReducedMotion() && document.documentElement.dataset.animExpressive !== '0';

  // 1) 最近访问（动态构建，待 /api/notes/list 校验后自动清洗已删/移目录僵尸路径）
  const buildRecentActions = (liveNotePathSet = null) => {
   const out = [];
   const seenRecent = new Set();
   const rawRecents = liveNotePathSet ? pruneRecentNoteItems({ livePaths: liveNotePathSet }) : getRecentItems();
   for (const item of rawRecents.slice(0, 4)) {
    const k = `${item.kind}:${item.id}`;
    if (seenRecent.has(k)) continue;
    seenRecent.add(k);
    out.push({
     group: '最近访问',
     sym: item.kind === 'note' ? '□' : '◇',
     label: item.title,
     sub: item.sub || (item.kind === 'note' ? '最近笔记' : '最近对话'),
     keywords: ['recent', 'zuijin', 'zj', item.title, item.sub || ''],
     run: () => (item.kind === 'note' ? this.openNoteByPath(item.param || item.id) : this.switchView(item.view, item.param, null, { fast: true })),
    });
   }
   const chatSessions = Array.isArray(this.chat?.sessions) ? this.chat.sessions.slice(0, 3) : [];
   for (const s of chatSessions) {
    if (!s?.id || seenRecent.has(`chat:${s.id}`) || out.length >= 5) continue;
    seenRecent.add(`chat:${s.id}`);
    out.push({
     group: '最近访问',
     sym: '◇',
     label: s.title || '未命名对话',
     sub: '最近对话',
     keywords: ['chat', 'session', 'duihua', 'dh', s.title || ''],
     run: async () => {
      this.chat.homeMode = 'chat';
      if (this.currentView !== 'chat') await this.switchView('chat', null, null, { fast: true });
      await this.chat.selectSession?.(s.id);
     },
    });
   }
   return out;
  };
  let recentActions = buildRecentActions(null);

  // 全量会话搜索候选（输入关键词时检索全部对话，不再局限于最近 3 条）
  const allSessionActions = (Array.isArray(this.chat?.sessions) ? this.chat.sessions : [])
   .filter((s) => s?.id && !s.archived)
   .map((s) => ({
    group: '对话',
    sym: '◇',
    label: s.title || '未命名对话',
    sub: s.topic ? `对话 · ${s.topic}` : '对话会话',
    keywords: ['chat', 'session', 'duihua', 'dh', s.title || '', s.topic || '', s.meta?.subject || ''],
    run: async () => {
     this.chat.homeMode = 'chat';
     if (this.currentView !== 'chat') await this.switchView('chat', null, null, { fast: true });
     await this.chat.selectSession?.(s.id);
    },
   }));

  const mapNoteToAction = (n, groupName = '笔记') => {
   const p = String(n?.path || '').trim();
   const cleanTitle = String(n?.title || p.split('/').pop()?.replace(/\.md$/i, '') || '未命名笔记').trim();
   const tagsArr = Array.isArray(n?.tags) ? n.tags : [];
   const subj = String(n?.subject || '').trim();
   return {
    group: groupName,
    sym: '□',
    notePath: p,
    label: cleanTitle,
    sub: p || (subj ? `笔记 · ${subj}` : '笔记'),
    keywords: ['note', 'vault', 'biji', 'bj', cleanTitle, p, subj, ...tagsArr],
    run: () => this.openNoteByPath(p),
   };
  };
  let allNoteActions = Array.isArray(this._cmdNotesCache?.items)
   ? this._cmdNotesCache.items.map((n) => mapNoteToAction(n, '笔记'))
   : [];
  let ftsNoteActions = [];

  // 2) 当前页面上下文动作
  const contextActions = [];
  if (curView === 'chat' || curView === 'daily') {
   contextActions.push(
    {
     group: '当前页面',
     sym: '◈',
     label: this.chat.homeMode === 'daily' ? '切到对话' : '回到今日',
     keys: this.chat.homeMode === 'daily' ? 'Mod+2' : 'Mod+1',
     keywords: ['today', 'chat', 'jinri', 'jr', 'duihua', 'dh'],
     run: () => this.chat.setHomeMode(this.chat.homeMode === 'daily' ? 'chat' : 'daily'),
    },
    { group: '当前页面', sym: '◇', label: isMob ? '新开一轮随便聊' : '新开自由问答', keywords: ['new', 'chat', 'xinkai', 'xk', 'wenda'], run: () => this.chat.createNewSession('chat') },
    { group: '当前页面', sym: '△', label: isMob ? '让 AI 一步步带着学' : '新开一步步带学对话', keywords: ['tutor', 'daixue', 'dx'], run: () => this.chat.createNewSession('tutor') },
    { group: '当前页面', sym: '⇄', label: isMob ? '用费曼法考考自己' : '新开费曼复述自测', keywords: ['feynman', 'feiman', 'fm'], run: () => this.chat.createNewSession('feynman') },
    ...(!isMob ? [{ group: '当前页面', sym: '⫿', label: '左右双栏并排看对话', keys: 'Mod+\\', keywords: ['split', 'shuanglan', 'sl'], run: () => this.chat.openInSplit(this.chat.activeSid) }] : []),
    { group: '当前页面', sym: '⑂', label: isMob ? '顺着刚才换个思路聊' : '从当前对话分出一条新思路', keywords: ['fork', 'fenzhi', 'fz'], run: () => this.chat.forkSession(this.chat.activeSid) }
   );
  } else if (curView === 'notes') {
   contextActions.push(
    { group: '当前页面', sym: '↑', label: '导入本地笔记（Markdown / Word / PDF / Canvas / ZIP）', keywords: ['import', 'daoru', 'dr', 'md', 'obsidian', 'docx', 'pdf', 'zip', 'canvas', 'local'], run: () => this.notes.openImportNotesModal?.() },
    { group: '当前页面', sym: '✦', label: '笔记 AI 体检、自动链接与纠错整理', keywords: ['audit', 'autolink', 'organize', 'tijian', 'zhengli', 'lianjie', 'ai'], run: () => this.notes.openOrganizeModal?.(null, 'audit') },
    { group: '当前页面', sym: '□', label: '在知识网查看当前笔记关联', keys: 'Mod+4', keywords: ['graph', 'zhishiwang', 'zsw'], run: () => this.switchView('graph') },
    { group: '当前页面', sym: '↓', label: '打开资料商城（开放题库与讲义下载）', keywords: ['store', 'ziliao', 'zl', 'shangcheng'], run: () => this.switchView('store', { tab: 'docs' }) }
   );
  } else if (curView === 'learn' || curView === 'store') {
   contextActions.push(
    { group: '当前页面', sym: '↓', label: '打开资料商城（开放题库与讲义下载）', keywords: ['store', 'ziliao', 'zl', 'shangcheng'], run: () => this.switchView('store', { tab: 'all' }) }
   );
  }

  // 3) 全局跳转、设置与外观（移动端不展示电脑键盘快捷键角标）
  const globalActions = [
   { group: '跳转与常用', sym: '◈', label: '前往今日', keys: isMob ? '' : 'Mod+1', keywords: ['today', 'daily', 'jinri', 'jr'], run: () => this.switchView('daily') },
   { group: '跳转与常用', sym: '◇', label: '前往对话', keys: isMob ? '' : 'Mod+2', keywords: ['chat', 'duihua', 'dh'], run: () => this.switchView('chat') },
   { group: '跳转与常用', sym: '□', label: '打开笔记', keys: isMob ? '' : 'Mod+3', keywords: ['notes', 'vault', 'biji', 'bj'], run: () => this.switchView('notes') },
   { group: '跳转与常用', sym: '↑', label: '导入本地笔记（Markdown / Word / PDF / ZIP）', keywords: ['import', 'daoru', 'dr', 'note', 'biji', 'md', 'obsidian', 'docx', 'pdf', 'zip'], run: async () => { await this.switchView('notes', null, null, { fast: true }); this.notes.openImportNotesModal?.(); } },
   { group: '跳转与常用', sym: '○', label: '打开知识网', keys: isMob ? '' : 'Mod+4', keywords: ['graph', 'zhishiwang', 'zsw', 'tupu'], run: () => this.switchView('graph') },
   { group: '跳转与常用', sym: '△', label: '打开练习', keys: isMob ? '' : 'Mod+5', keywords: ['learn', 'practice', 'lianxi', 'lx', 'shuati'], run: () => this.switchView('learn') },
   { group: '跳转与常用', sym: '▶', label: '打开网课字幕与听记', keys: isMob ? '' : 'Mod+6', keywords: ['media', 'course', 'wangke', 'wk'], run: () => this.switchView('media') },
   { group: '跳转与常用', sym: '↓', label: '打开资料商城（开放题库与讲义下载）', keywords: ['store', 'pack', 'ziliao', 'zl', 'shangcheng'], run: () => this.switchView('store', { tab: 'all' }) },
   ...(!isMob ? [{ group: '跳转与常用', sym: '?', label: '查看全部快捷键速查表', keys: 'Mod+/', keywords: ['shortcut', 'help', 'kuaijiejian', 'kjj'], run: () => openShortcutsModal() }] : []),
   ...(this.spiroWidget
    ? [
       {
        group: '工作台与工具',
        sym: '○',
        label: isMob ? '展开或收起底部圆环导航' : '展开或收起右下角圆盘导航',
        keywords: ['spiro', 'ball', 'yuanpan', 'yp'],
        run: () => {
         if (!this.spiroWidget.visible) this.spiroWidget.setVisible(true);
         this.spiroWidget.engine.triggerPrimaryInteract();
        },
       },
       {
        group: '工作台与工具',
        sym: '◌',
        label: isMob ? '显示或收起底部圆环' : '显示或隐藏右下角圆盘',
        keys: isMob ? '' : 'Alt+S',
        keywords: ['spiro', 'hide', 'yuanpan', 'yp'],
        run: () => this.spiroWidget.toggleVisible(),
       },
      ]
    : []),
   { group: '工作台与工具', sym: '⇄', label: isMob ? '连接电脑同步资料' : '连接手机与双向同步', keywords: ['sync', 'mobile', 'tongbu', 'tb'], run: () => this.switchView('studio', 'sync') },
   { group: '工作台与工具', sym: '⊕', label: '设置 · 扩展能力', keywords: ['plugin', 'chajian', 'cj', 'kuozhan'], run: () => this.switchView('studio', 'plugins') },
   { group: '工作台与工具', sym: '∇', label: '设置 · 工具与代码环境', keywords: ['tools', 'gongju', 'gj'], run: () => this.switchView('studio', 'tools') },
   { group: '工作台与工具', sym: '∮', label: '设置 · 学习技能', keywords: ['skills', 'jineng', 'jn'], run: () => this.switchView('studio', 'skills') },
   { group: '工作台与工具', sym: '⧖', label: '设置 · 长期记忆（V6）', keywords: ['memory', 'jiyi', 'jy', 'v6'], run: () => this.switchView('studio', 'memlab') },
   { group: '工作台与工具', sym: '◎', label: '设置 · 运行状态、更新与诊断', keywords: ['about', 'update', 'diag', 'guanyu', 'gy', 'gengxin', 'gx', 'zhenduan'], run: () => this.switchView('studio', 'stack') },
   {
    group: '工作台与工具',
    sym: '◇',
    label: isMob ? '改学段、年级和专业' : '修改学段、年级与在学方向',
    keywords: ['profile', 'stage', 'xueduan', 'xd', 'zhuanye'],
    run: () =>
     openOnboardingModal(this, async () => {
      await this.refreshDaily(true);
      if (this.currentView === 'chat') this.chat.render();
     }),
   },
   {
    group: '工作台与工具',
    sym: '◎',
    label: isMob ? '定个学习目标，让 AI 帮你拆步骤' : '管理学习目标，让 AI 帮你拆解步骤',
    keywords: ['goal', 'plan', 'mubiao', 'mb', 'jihua'],
    run: () =>
     openGoalPlannerModal(this, async () => {
      await this.refreshDaily(true);
      if (this.currentView === 'chat') this.chat.render();
      else if (this.currentView === 'learn') await this.learn.show();
     }),
   },
   { group: '工作台与工具', sym: '◎', label: isMob ? '连接电脑或配手机模型' : '连接手机与本机服务', keywords: ['server', 'fuwu', 'fw'], run: () => openServerConfigModal(() => this.refreshDaily(true)) },
   { group: '工作台与工具', sym: '⊕', label: isMob ? '手机安全修复与诊断' : '界面异常修复与诊断', keywords: ['repair', 'safe', 'xiufu', 'xf', 'zhenduan'], run: () => openRepairModeModal(this) },
   { group: '工作台与工具', sym: '↺', label: '恢复默认状态（登出清空 · 保留 API 与 Token Plan）', keywords: ['reset', 'chongzhi', 'cz'], run: () => this.studio?.openResetToDefaultModal?.() },
   { group: '外观与主题', sym: '◐', label: isMob ? '换深色或浅色外观' : '切换浅色或深色界面', keywords: ['theme', 'dark', 'light', 'zhuti', 'zt', 'shense', 'qianse'], run: () => document.getElementById('btnThemeInvert')?.click() },
   ...UI_SKINS.map((sk) => ({
    group: '外观与主题',
    icon: sk.icon,
    label: `切换外观风格：${sk.label}（${sk.badge}）`,
    keywords: ['skin', 'pifu', 'pf', sk.id, sk.label],
    run: () => {
     this.applySkin(sk.id, { persist: true, interactive: true });
     toast(`已切换风格：${sk.label}`, sk.icon, 2000);
    },
   })),
  ];

  const staticActions = [...contextActions, ...globalActions];
  let renderedActions = [];
  const phText = translateUiString(isMob ? '搜你想去的地方…' : '搜索命令、笔记、对话或拼音首字母…');

  if (isAnchored && triggerEl) {
   triggerEl.classList.add('is-palette-open');
  }

  let paletteBoxEl = null;
  let paletteBodyEl = null;
  let openBoxAnim = null;
  let openBodyAnim = null;
  let closeBoxAnim = null;
  let closeBodyAnim = null;
  const cancelCmdAnims = () => {
   for (const anim of [openBoxAnim, openBodyAnim, closeBoxAnim, closeBodyAnim]) {
    try {
     anim?.cancel();
    } catch {}
   }
   openBoxAnim = null;
   openBodyAnim = null;
   closeBoxAnim = null;
   closeBodyAnim = null;
  };

  openModal({
   title: isMob ? '快捷入口' : '快捷命令',
   ariaLabel: isMob ? '快捷入口' : '快捷命令',
   hideHeader: true,
   width: targetW,
   backdropClass: `is-cmd-palette${isAnchored ? ' is-anchored' : ' is-fallback'}`,
   boxClass: `is-cmd-palette${isAnchored ? ' is-anchored' : ' is-fallback'}`,
   bodyHTML: `
    <div class="kw-cmd-search-bar${isAnchored ? ' is-anchored' : ''}" id="cmdPalSearchBar">
     <svg class="kw-cmd-search-ico" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="7" cy="7" r="4.8"/><path d="M10.8 10.8L14 14"/></svg>
     <input class="kw-cmd-input" id="cmdPalFilter" autocomplete="off" spellcheck="false" placeholder="${esc(phText)}">
     <button type="button" class="kw-cmd-clear-btn hidden" id="cmdPalClearBtn" title="${esc(translateUiString('清空搜索'))}" aria-label="${esc(translateUiString('清空搜索'))}">
      <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>
     </button>
     <button type="button" class="kw-cmd-esc-btn${isMob ? ' is-mob-cancel' : ''}" id="cmdPalEscBtn" title="${esc(translateUiString(isMob ? '取消' : '关闭 (Esc)'))}" aria-label="${esc(translateUiString(isMob ? '取消' : '关闭 (Esc)'))}">
      ${isMob ? `<span class="kw-cmd-cancel-txt">${esc(translateUiString('取消'))}</span>` : '<kbd class="kw-kbd kw-cmd-esc-kbd">Esc</kbd>'}
     </button>
    </div>
    <div class="kw-cmd-body" id="cmdPalBody">
     <div id="cmdPalList" class="kw-cmd-list" role="listbox"></div>
     <div class="kw-cmd-foot hide-on-mobile" aria-hidden="true">
      <div class="kw-cmd-foot-hints">
       <span class="kw-cmd-foot-hint"><kbd class="kw-kbd">↑</kbd><kbd class="kw-kbd">↓</kbd><span>${esc(translateUiString('切换项'))}</span></span>
       <span class="kw-cmd-foot-hint"><kbd class="kw-kbd">↵</kbd><span>${esc(translateUiString('执行'))}</span></span>
      </div>
      <span class="kw-cmd-foot-count kw-num" id="cmdPalCount"></span>
     </div>
    </div>
   `,
   onBeforeClose: ({ host, box, reason }) => {
    this._cmdPaletteClose = null;
    cancelCmdAnims();
    host?.classList.remove('is-cmd-open');
    triggerEl?.classList.remove('is-palette-open');
    if (!isAnchored) {
     return isReducedMotion() ? overlayExitMs() : scaledMs(155);
    }
    if (!expressive || !box) {
     return overlayExitMs();
    }
    host?.classList.add('is-fold-closing');
    if (reason === 'execute') {
     const execDur = scaledMs(110);
     closeBoxAnim = box.animate(
      [
       { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
       { opacity: 0, transform: 'translate3d(0, -3px, 0) scale(0.975)' },
      ],
      {
       duration: execDur,
       easing: 'cubic-bezier(0.32, 0.72, 0, 1)',
       fill: 'forwards',
      }
     );
     return execDur;
    }
    const curRect = box.getBoundingClientRect();
    const livePill = triggerEl ? triggerEl.getBoundingClientRect() : null;
    const toDx = livePill ? Math.round((livePill.left + livePill.width / 2) - (curRect.left + curRect.width / 2)) : 0;
    const toDy = livePill ? Math.round(livePill.top - curRect.top) : 0;
    const closeDur = scaledMs(165);
    closeBoxAnim = box.animate(
     [
      {
       opacity: 1,
       transform: 'translate3d(0, 0, 0) scale(1)',
      },
      {
       opacity: 0,
       transform: `translate3d(${toDx}px, ${toDy - 4}px, 0) scale(0.93)`,
      },
     ],
     {
      duration: closeDur,
      easing: 'cubic-bezier(0.32, 0.72, 0, 1)',
      fill: 'forwards',
     }
    );
    if (paletteBodyEl) {
     closeBodyAnim = paletteBodyEl.animate(
      [
       { opacity: 1, transform: 'translate3d(0, 0, 0)' },
       { opacity: 0, transform: 'translate3d(0, -5px, 0)' },
      ],
      {
       duration: scaledMs(95),
       easing: 'cubic-bezier(0.32, 0.72, 0, 1)',
       fill: 'forwards',
      }
     );
    }
    return closeDur;
   },
   onClose: () => {
    this._cmdPaletteClose = null;
    cancelCmdAnims();
    triggerEl?.classList.remove('is-palette-open');
   },
   onMount: (mRoot, close) => {
    this._cmdPaletteClose = close;
    mRoot.style.setProperty('--cp-anchor-top', `${anchorTop}px`);
    mRoot.style.setProperty('--cp-pill-w', `${pillW}px`);
    mRoot.style.setProperty('--cp-pill-h', `${pillH}px`);
    mRoot.style.setProperty('--cp-panel-w', `${targetW}px`);

    paletteBoxEl = mRoot.querySelector('.modal-box');
    paletteBodyEl = mRoot.querySelector('#cmdPalBody');
    const searchBar = mRoot.querySelector('#cmdPalSearchBar');
    const listEl = mRoot.querySelector('#cmdPalList');
    const inp = mRoot.querySelector('#cmdPalFilter');
    const clearBtn = mRoot.querySelector('#cmdPalClearBtn');
    const escBtn = mRoot.querySelector('#cmdPalEscBtn');
    const countEl = mRoot.querySelector('#cmdPalCount');
    let activeIdx = 0;
    let lastPtrX = -1;
    let lastPtrY = -1;

    const syncActive = (scroll = true) => {
     const items = Array.from(listEl.querySelectorAll('[data-cidx]'));
     if (!items.length) {
      activeIdx = -1;
      return items;
     }
     activeIdx = ((activeIdx % items.length) + items.length) % items.length;
     items.forEach((el, idx) => {
      const isAct = idx === activeIdx;
      el.classList.toggle('active', isAct);
      el.setAttribute('aria-selected', isAct ? 'true' : 'false');
      if (isAct && scroll && listEl) {
       const eTop = el.offsetTop;
       const eBot = eTop + el.offsetHeight;
       if (eTop < listEl.scrollTop) listEl.scrollTop = eTop;
       else if (eBot > listEl.scrollTop + listEl.clientHeight) listEl.scrollTop = eBot - listEl.clientHeight;
      }
     });
     return items;
    };

    let ftsTimer = 0;
    let ftsSeq = 0;
    let paletteAlive = true;

    const draw = (q = '') => {
     const trimmed = String(q || '').trim();
     searchBar?.classList.toggle('has-query', trimmed.length > 0);
     clearBtn?.classList.toggle('hidden', trimmed.length === 0);
     let filtered = [];
     if (!trimmed) {
      filtered = [...recentActions, ...staticActions];
     } else {
      const matchedNotes = allNoteActions.filter((a) => matchCommandQuery(a, q)).slice(0, 12);
      const seenNotePaths = new Set(matchedNotes.map((a) => a.notePath));
      const matchedFts = ftsNoteActions.filter((a) => a.notePath && !seenNotePaths.has(a.notePath)).slice(0, 8);
      const matchedSess = allSessionActions.filter((a) => matchCommandQuery(a, q)).slice(0, 8);
      const matchedStatic = staticActions.filter((a) => matchCommandQuery(a, q));
      filtered = [...matchedNotes, ...matchedFts, ...matchedSess, ...matchedStatic];
     }
     renderedActions = filtered;
     if (countEl) {
      countEl.textContent = getUiLang() === 'en' ? `${filtered.length} items` : `${filtered.length} 项`;
     }
     if (!filtered.length) {
      listEl.innerHTML = `<div class="tiny" style="padding:18px 8px;text-align:center">${esc(translateUiString('没有匹配的命令或记录'))}</div>`;
      activeIdx = -1;
      return;
     }
     let lastGrp = '';
     const htmlParts = [];
     for (let cidx = 0; cidx < filtered.length; cidx++) {
      const a = filtered[cidx];
      const grp = a.group || '';
      if (grp && grp !== lastGrp) {
       lastGrp = grp;
       htmlParts.push(`<div class="kw-cmd-group-hd">${esc(translateUiString(grp))}</div>`);
      }
      htmlParts.push(`<button type="button" class="pop-item kw-cmd-row" role="option" data-cidx="${cidx}">
       <span class="p-sym">${symToIconHTML(a.icon || a.sym)}</span>
       <span class="p-main">
        <div class="p-title-row"><span class="kw-trunc-auto">${esc(a.notePath || a.group === '对话' ? a.label : translateUiString(a.label))}</span></div>
        ${a.sub ? `<div class="p-sub">${esc(a.notePath ? a.sub : translateUiString(a.sub))}</div>` : ''}
       </span>
       ${a.keys ? `<span class="kw-cmd-kbd">${renderKbdHTML(a.keys)}</span>` : ''}
      </button>`);
     }
     listEl.innerHTML = htmlParts.join('');
     activeIdx = 0;
     syncActive(false);
    };

    // 打开面板即静默拉取最新实时笔记列表，自动清洗失效 LRU 僵尸路径，确保新建/移目录笔记秒级可搜
    if (!isMobileUnconfigured()) {
     const cacheFresh = this._cmdNotesCache && Date.now() - this._cmdNotesCache.ts < 12000;
     const applyNotesList = (notesList) => {
      if (!paletteAlive || !Array.isArray(notesList)) return;
      const activeNotes = notesList.filter((n) => n && n.path && !n.archived);
      const liveSet = new Set(activeNotes.map((n) => n.path));
      recentActions = buildRecentActions(liveSet);
      allNoteActions = activeNotes.map((n) => mapNoteToAction(n, '笔记'));
      draw(inp.value);
     };
     if (cacheFresh) {
      applyNotesList(this._cmdNotesCache.items);
     } else {
      api.get('/api/notes/list')
       .then((list) => {
        if (Array.isArray(list)) {
         this._cmdNotesCache = { ts: Date.now(), items: list };
         applyNotesList(list);
        }
       })
       .catch(() => {});
     }
    }

    // 键盘与指针零冲突：仅监听 mousemove 且坐标位移 >= 2px 时更新高亮，避免键盘滚动时静止光标反抢焦点
    listEl.addEventListener('mousemove', (ev) => {
     if (Math.hypot(ev.clientX - lastPtrX, ev.clientY - lastPtrY) < 2) return;
     lastPtrX = ev.clientX;
     lastPtrY = ev.clientY;
     const btn = ev.target instanceof Element ? ev.target.closest('[data-cidx]') : null;
     if (!btn) return;
     const items = Array.from(listEl.querySelectorAll('[data-cidx]'));
     const idx = items.indexOf(btn);
     if (idx >= 0 && idx !== activeIdx) {
      activeIdx = idx;
      syncActive(false);
     }
    });

    listEl.addEventListener('click', (ev) => {
     const btn = ev.target instanceof Element ? ev.target.closest('[data-cidx]') : null;
     if (!btn) return;
     const action = renderedActions[Number(btn.dataset.cidx)];
     paletteAlive = false;
     clearTimeout(ftsTimer);
     close({ reason: 'execute' });
     action?.run();
    });

    clearBtn?.addEventListener('click', () => {
     inp.value = '';
     ftsNoteActions = [];
     draw('');
     inp.focus({ preventScroll: true });
    });
    escBtn?.addEventListener('click', () => {
     paletteAlive = false;
     clearTimeout(ftsTimer);
     close({ reason: 'button' });
    });

    draw();

    // 触发纯 GPU 遮罩淡入（CSS transition 自动支持半途打断无缝回退）
    if (isReducedMotion()) {
     mRoot.classList.add('is-cmd-open');
    } else {
     requestAnimationFrame(() => {
      if (paletteAlive && !mRoot.classList.contains('is-closing')) {
       mRoot.classList.add('is-cmd-open');
      }
     });
    }

    // 桌面顶栏搜索舱原位纯 GPU 60fps 舒展展开（仅驱动 transform + opacity，零布局回流/阴影重绘/高度回弹）
    if (isAnchored && expressive && paletteBoxEl && rawRect) {
     const targetRect = paletteBoxEl.getBoundingClientRect();
     const dx = Math.round((rawRect.left + rawRect.width / 2) - (targetRect.left + targetRect.width / 2));
     const dy = Math.round(rawRect.top - targetRect.top);
     const openDur = scaledMs(220);
     openBoxAnim = paletteBoxEl.animate(
      [
       {
        opacity: 0,
        transform: `translate3d(${dx}px, ${dy - 4}px, 0) scale(0.93)`,
       },
       {
        opacity: 1,
        transform: 'translate3d(0, 0, 0) scale(1)',
       },
      ],
      {
       duration: openDur,
       easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
      }
     );
     if (paletteBodyEl) {
      openBodyAnim = paletteBodyEl.animate(
       [
        { opacity: 0, transform: 'translate3d(0, -8px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
       ],
       {
        duration: scaledMs(190),
        delay: scaledMs(24),
        easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
        fill: 'backwards',
       }
      );
     }
    }

    inp.focus({ preventScroll: true });
    inp.oninput = () => {
     const qNow = inp.value;
     ftsNoteActions = [];
     draw(qNow);
     clearTimeout(ftsTimer);
     const trimmed = String(qNow || '').trim();
     if (!trimmed || isMobileUnconfigured()) return;
     const mySeq = ++ftsSeq;
     ftsTimer = setTimeout(async () => {
      try {
       const res = await api.get(`/api/notes/search?q=${encodeURIComponent(trimmed)}&mode=fts&limit=8`);
       if (!paletteAlive || mySeq !== ftsSeq || String(inp.value || '').trim() !== trimmed) return;
       const hits = Array.isArray(res?.results) ? res.results : [];
       ftsNoteActions = hits
        .filter((r) => r?.path)
        .map((r) => mapNoteToAction(r, '笔记全文命中'));
       draw(inp.value);
      } catch {}
     }, 150);
    };
    inp.addEventListener('keydown', (e) => {
     const items = Array.from(listEl.querySelectorAll('[data-cidx]'));
     if (!items.length) return;
     if (e.key === 'ArrowDown') {
      e.preventDefault();
      activeIdx = activeIdx < 0 ? 0 : activeIdx + 1;
      syncActive(true);
     } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      activeIdx = activeIdx < 0 ? items.length - 1 : activeIdx - 1;
      syncActive(true);
     } else if (e.key === 'Enter') {
      e.preventDefault();
      const target = items[activeIdx >= 0 ? activeIdx : 0];
      target?.click();
     }
    });
   },
  });
 }
}

const app = new KnowWeaveApp();
window.KWApp = app;
window.addEventListener('unhandledrejection', (ev) => {
 console.warn('[KnowWeave] unhandledrejection:', ev?.reason?.message || ev?.reason);
});
app.boot().catch((err) => {
 console.error('[KnowWeave] boot recovered:', err);
 dismissBootVeil();
 recordBootFailure(err);
 try {
  app.bindGlobalShell();
  app.bindAndroidBackHandler();
  app.chat.render?.();
 } catch {}
});
