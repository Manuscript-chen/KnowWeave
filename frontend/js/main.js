/* 知络 KnowWeave · 主入口控制器：视图路由（几何伸缩形变转场）、主题圆反演切换、全局命令面板与快捷键 */
import { api, apiUrl, cacheSet, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { applyStaticI18n, getUiLang, normalizeUiLang, setUiLang, t, translateUiString } from './i18n.js?v=84';
import { nativeStorageGet, nativeStorageSet, hasConfiguredDirectModel } from './mobile_direct_llm.js?v=84';
import { UI_SKINS, MATH_META, renderAvatarEmblemHTML, symToIconHTML, esc, toast, pickContrastInkForHex, openPopover, closePopover, openModal, openServerConfigModal, pushOverlayLayer, closeAllModals, closeTopOverlay } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';
import {
 autoDiscoverAndSyncLan,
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
import { runMorphTransition, getOriginFromEvent } from './transitions.js?v=84';
import { FloatingSpiroWidget } from './spiro_floating.js?v=84';
import { openOnboardingModal, openGoalPlannerModal, syncGlobalDemoModeIndicator } from './onboarding_goals.js?v=84';

class KnowWeaveApp {
 constructor() {
  this.currentView = 'chat';
  this._viewLru = ['chat'];
  this.themePreference = 'light';
  this.interactionPrefs = {
   send_on_enter: true,
   slash_autocomplete: true,
   auto_open_inspector: true,
   confirm_note_write: true,
   sound_cue: false,
  };
  this.shader = new MathematicalShaderCanvas(document.getElementById('shaderBg'));
  this.chat = new ChatController(this);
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

 async boot() {
  const bootState = initBootGuard();
  setUiLang(getUiLang());
  applyStaticI18n(document);
  if (window.innerWidth <= 860) {
   document.getElementById('shell')?.classList.remove('collapsed');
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
     const mergedPrefs = keepLocalAppear
      ? {
         ...srvPrefs,
         appearance: { ...(srvPrefs.appearance || {}), ...(prefs.appearance || {}) },
         interaction: { ...(srvPrefs.interaction || {}), ...(prefs.interaction || {}) },
         appearance_updated_at: localAppearTs,
        }
      : {
         ...srvPrefs,
         appearance_updated_at: srvTs || localAppearTs || Date.now(),
        };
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
     const locProfTs = Number(prefs?.profile_updated_at || 0);
     const synProfTs = Number(syncedPrefs?.profile_updated_at || 0);
     const locHasIdentity = Boolean(prefs?.profile?.major || prefs?.profile?.stage || prefs?.profile?.display_name);
     const synHasIdentity = Boolean(syncedPrefs?.profile?.major || syncedPrefs?.profile?.stage || syncedPrefs?.profile?.display_name);
     const synApTs = Number(syncedPrefs?.appearance_updated_at || 0);
     if (!prefs || (!locHasIdentity && synHasIdentity) || synProfTs > locProfTs || synApTs > localAppearTs) {
      const mergedOffline = {
       ...(prefs || {}),
       ...syncedPrefs,
       profile:
        locHasIdentity && locProfTs > synProfTs
         ? { ...(syncedPrefs.profile || {}), ...(prefs?.profile || {}) }
         : { ...(prefs?.profile || {}), ...(syncedPrefs.profile || {}) },
       appearance:
        localAppearTs > synApTs && prefs?.appearance
         ? { ...(syncedPrefs.appearance || {}), ...(prefs.appearance || {}) }
         : { ...(prefs?.appearance || {}), ...(syncedPrefs.appearance || {}) },
       interaction:
        localAppearTs > synApTs && prefs?.interaction
         ? { ...(syncedPrefs.interaction || {}), ...(prefs.interaction || {}) }
         : { ...(prefs?.interaction || {}), ...(syncedPrefs.interaction || {}) },
       profile_updated_at: Math.max(locProfTs, synProfTs) || Date.now(),
       appearance_updated_at: Math.max(localAppearTs, synApTs) || Date.now(),
      };
      prefs = mergedOffline;
      nativeStorageSet('kw_local_prefs_v1', JSON.stringify(mergedOffline));
      cacheSet('/api/system/preferences', mergedOffline);
      this.applyUserPreferences(mergedOffline, { persist: false });
     }
    }
   } catch {}
  }

  this.bindGlobalShell();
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
  } catch (err) {
   console.warn('spiroWidget init skipped', err);
  }
  this.syncNavShape();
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
      const effMotionInit = this._resolveEffectiveMotion(apInit, (window.innerWidth || 1280) <= 860);
      document.documentElement.dataset.motion = String(effMotionInit);
      this.shader.configure({
       motif: motifInit,
       motion: effMotionInit,
      });
     }
     this.shader.syncTheme();
    })
    .catch(() => {});
  } else {
   document.documentElement.dataset.motion = '0';
   this.shader.configure({ motif: 'none', motion: 0 });
  }

  window.addEventListener('kw:conflicts-changed', () => {
   this.chat?.syncConflictBadge?.();
  });
  if (getPendingSyncConflicts().length > 0) {
   this.chat?.syncConflictBadge?.();
  }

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
     const mergedLive = {
      ...curLocal,
      ...incomingPrefs,
      profile: { ...(curLocal.profile || {}), ...(incomingPrefs.profile || {}) },
      appearance: { ...(curLocal.appearance || {}), ...(incomingPrefs.appearance || {}) },
      interaction: { ...(curLocal.interaction || {}), ...(incomingPrefs.interaction || {}) },
     };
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
    this.chat.daily.load(true),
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
  } else if (isNativeMobileShell() && isMobileUnconfigured() && !hasConfiguredDirectModel()) {
   // 仅在既未配置手机直连模型也未配对电脑时，后台轻量探测是否有同网络已开启同步的电脑
   setTimeout(() => {
    autoDiscoverAndSyncLan()
     .then((r) => {
      toast(`找到并连上电脑 ${r.serverName || ''}，资料已同步到手机`, '✓', 3200);
     })
     .catch(() => {});
   }, 600);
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
  // 交互就绪握手完成：清除 bootPending（若处于安全模式则保留 safeMode 直到用户显式恢复）
  markBootReady();
  scheduleBootStabilityClear(4000);

  if (prefs && prefs.profile && prefs.profile.onboarded === false) {
   openOnboardingModal(this, async () => {
    await this.chat.refreshMeta().catch(() => {});
    await this.chat.refreshSessions().catch(() => {});
    await this.chat.daily.load(true);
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

 _queuePreferencesSave(nextPrefs, { delayMs = 240 } = {}) {
  nativeStorageSet('kw_local_prefs_v1', JSON.stringify(nextPrefs));
  cacheSet('/api/system/preferences', nextPrefs);
  if (!isMobileUnconfigured()) {
   this._pendingAppearancePrefs = nextPrefs;
   clearTimeout(this._saveApTimer);
   this._saveApTimer = setTimeout(() => {
    const payload = this._pendingAppearancePrefs;
    this._pendingAppearancePrefs = null;
    if (payload) {
     api.put('/api/system/preferences', payload).catch(() => {});
    }
   }, delayMs);
  } else {
   saveLocalUserPreferencesForSync({
    appearance: nextPrefs.appearance,
    interaction: nextPrefs.interaction,
   }).catch(() => {});
  }
  return nextPrefs;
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
  const nextPrefs = {
   ...cur,
   appearance: nextAppearance,
   interaction: { ...this.interactionPrefs, ...(cur.interaction || {}) },
   appearance_updated_at: Date.now(),
  };
  return this._queuePreferencesSave(nextPrefs, { delayMs });
 }

 persistInteractionPatch(patch = {}, { delayMs = 150 } = {}) {
  const cur = this._readLocalPrefsObject();
  const nextInteraction = {
   ...this.interactionPrefs,
   ...(cur.interaction || {}),
   ...patch,
  };
  this.applyInteractionPreferences(nextInteraction);
  const nextPrefs = {
   ...cur,
   appearance: { ...(cur.appearance || {}) },
   interaction: nextInteraction,
   appearance_updated_at: Date.now(),
  };
  return this._queuePreferencesSave(nextPrefs, { delayMs });
 }

 applyInteractionPreferences(inter = {}) {
  const next = {
   send_on_enter: inter.send_on_enter !== false,
   slash_autocomplete: inter.slash_autocomplete !== false,
   auto_open_inspector: inter.auto_open_inspector !== false,
   confirm_note_write: inter.confirm_note_write !== false,
   sound_cue: Boolean(inter.sound_cue),
  };
  this.interactionPrefs = next;
  const root = document.documentElement;
  root.dataset.sendOnEnter = next.send_on_enter ? '1' : '0';
  root.dataset.slashAutocomplete = next.slash_autocomplete ? '1' : '0';
  root.dataset.autoOpenInspector = next.auto_open_inspector ? '1' : '0';
  root.dataset.soundCue = next.sound_cue ? '1' : '0';
  this.chat?.onInteractionPrefsChanged?.(next);
  return next;
 }

 applyFontSize(size = 15, { persist = true } = {}) {
  const raw = Number(size);
  const n = Number.isFinite(raw) ? Math.max(12, Math.min(22, Math.round(raw))) : 15;
  const root = document.documentElement;
  root.style.setProperty('--font-size-body', `${n}px`);
  root.style.setProperty('--fs-base', `${n}px`);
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
  const p = prefs.profile || {};
  const ap = prefs.appearance || {};
  const symEl = document.getElementById('userAvatarSym');
  const nameEl = document.getElementById('userDisplayName');
  if (symEl) symEl.innerHTML = renderAvatarEmblemHTML(p.symbol || '◇', p.avatar_image || '');
  const eduTag = [p.grade, p.major].filter(Boolean).join(' · ');
  if (nameEl) nameEl.textContent = p.display_name || eduTag || '学习者';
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
  const effFont = ap.font_body || 'sans';
  document.body.dataset.font = effFont;
  document.documentElement.dataset.font = effFont;
  this.applyFontSize(ap.font_size ?? 15, { persist: false });
  this.applyMathScale(ap.math_scale ?? 1.04, { persist: false });
  this.applyDensity(ap.density || 'comfortable', { persist: false });
  this.applyInteractionPreferences(prefs.interaction || {});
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
  document.documentElement.dataset.motion = String(normMotion);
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
      if (this.chat?.homeMode === 'daily') this.chat?.daily?.render?.();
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
   this.persistAppearancePatch({ ui_skin: valid });
  }

  const motion = Number(root.dataset.motion ?? 2);
  const reduced = motion === 0 || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  if (interactive && skinChanged && document.startViewTransition && !reduced && !isNativeMobileShell()) {
   root.style.setProperty('--vt-x', `${Math.round(clientX)}px`);
   root.style.setProperty('--vt-y', `${Math.round(clientY)}px`);
   root.style.setProperty(
    '--vt-r',
    `${Math.hypot(Math.max(clientX, innerWidth - clientX), Math.max(clientY, innerHeight - clientY))}px`
   );
   root.classList.add('theme-inverting');
   const vt = document.startViewTransition(commit);
   vt.ready?.catch(() => {});
   vt.updateCallbackDone?.catch(() => {});
   vt.finished.catch(() => {}).finally(() => root.classList.remove('theme-inverting'));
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
   root.style.setProperty('--accent', hex);
   root.style.setProperty('--accent-soft', `color-mix(in srgb, ${hex} 16%, transparent)`);
   root.style.setProperty('--accent-ink', pickContrastInkForHex(hex));
  } else {
   root.style.removeProperty('--accent');
   root.style.removeProperty('--accent-soft');
   root.style.removeProperty('--accent-ink');
  }
  this.shader?.syncTheme?.();
  this.spiroWidget?.sync?.();
  this.syncHostChrome();
  if (persist) {
   this.persistAppearancePatch({ palette: p, custom_accent: customAccent || '' });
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
   this.persistAppearancePatch({ theme: pref });
  }
  const resolved = this._resolveEffectiveTheme(pref);
  this._applyResolvedTheme(resolved, clientX, clientY, { interactive });
 }

 _applyResolvedTheme(theme, clientX = innerWidth / 2, clientY = innerHeight / 2, { interactive = true } = {}) {
  const root = document.documentElement;
  if (root.dataset.theme === theme) return;
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  const skinBgMap = {
   atelier: { light: '#F6F2E9', dark: '#15120F' },
   classic: { light: '#F9F9F6', dark: '#12141B' },
   pure: { light: '#FAFAFA', dark: '#0B0C0F' },
  };
  const commit = () => {
   root.dataset.theme = theme;
   const sk = root.dataset.skin || 'atelier';
   if (metaTheme) metaTheme.content = (skinBgMap[sk] && skinBgMap[sk][theme]) || (theme === 'dark' ? '#15120F' : '#F6F2E9');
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
  const motion = Number(root.dataset.motion ?? 2);
  const reduced = motion === 0 || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  // Android WebView 内禁用 ViewTransition 避免主题反演瞬闪，改用平滑 CSS 变量过渡；冷启非交互应用不触发 ViewTransition
  if (interactive && document.startViewTransition && !reduced && !isNativeMobileShell()) {
   root.style.setProperty('--vt-x', `${Math.round(clientX)}px`);
   root.style.setProperty('--vt-y', `${Math.round(clientY)}px`);
   root.style.setProperty(
    '--vt-r',
    `${Math.hypot(Math.max(clientX, innerWidth - clientX), Math.max(clientY, innerHeight - clientY))}px`
   );
   root.classList.add('theme-inverting');
   const vt = document.startViewTransition(commit);
   vt.ready?.catch(() => {});
   vt.updateCallbackDone?.catch(() => {});
   vt.finished.catch(() => {}).finally(() => root.classList.remove('theme-inverting'));
  } else {
   commit();
  }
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
   const rawBg = toHex(cs.getPropertyValue('--bg'), theme === 'dark' ? '#15120F' : '#F6F2E9');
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
  this.petalOrb?.sync?.();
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
  const studioEl = document.getElementById('view-studio');
  studioEl?.classList.remove('active', 'is-modal-overlay');
  this._unmountStudioOverlayLayer({ restore: true });
  const back = this._studioReturnView && this._studioReturnView !== 'studio' ? this._studioReturnView : 'chat';
  this.currentView = back;
  const shellEl = document.getElementById('shell');
  if (shellEl) shellEl.dataset.activeView = back;
  document.querySelectorAll('.stage > .view').forEach((sec) => {
   sec.classList.toggle('active', sec.id === `view-${back}`);
  });
  this.syncNavShape();
  try {
   if (back === 'chat') this.chat?.render?.();
   else if (back === 'learn') this.learn?.render?.();
   else if (back === 'notes') this.notes?.render?.();
   else if (back === 'media') this.media?.render?.();
   else if (back === 'store') this.store?.render?.();
  } catch {}
 }

 closeAllMobileDrawers() {
  document.getElementById('sidebar')?.classList.remove('mobile-open');
  document.getElementById('sbBackdrop')?.classList.remove('show');
  document.querySelectorAll('.vault-tree.mobile-open, .vault-backlinks.mobile-open').forEach((el) => {
   el.classList.remove('mobile-open');
  });
  document.querySelectorAll('.vault-drawer-backdrop.show').forEach((el) => {
   el.classList.remove('show');
  });
 }

 async switchView(view, param = null, originEvOrEl = null, { fast = false } = {}) {
  const switchSeq = (this._switchSeq = (this._switchSeq || 0) + 1);
  this.chat?._snapshotLiveComposerDrafts?.();
  closePopover();
  if (view !== 'learn') {
   this.store?.closeMiniWindow?.();
  }
  this.closeAllMobileDrawers();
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
   this.currentView = 'studio';
   const studioEl = document.getElementById('view-studio');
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

  // 若从桌面端设置悬浮窗切往其它一级视图，先收起设置悬浮层
  const studioEl = document.getElementById('view-studio');
  if (!isMob && studioEl?.classList.contains('is-modal-overlay') && view !== 'studio') {
   studioEl.classList.remove('active', 'is-modal-overlay');
   this._unmountStudioOverlayLayer({ restore: false });
  }

  if (this.currentView === view) {
   if (view === 'chat') {
    if (explicitHomeMode) {
     await this.chat.setHomeMode(explicitHomeMode, originEvOrEl, {
      skipAnim: Boolean(fast),
      refreshDaily: explicitHomeMode === 'daily',
     });
     this.syncNavShape();
     return;
    }
    if (originEvOrEl && !fast) {
     const nextMode = this.chat.homeMode === 'daily' ? 'chat' : 'daily';
     await this.chat.setHomeMode(nextMode, originEvOrEl, { refreshDaily: nextMode === 'daily' });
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

  if (view === 'chat' && explicitHomeMode) {
   this.chat.homeMode = explicitHomeMode;
  }

  const prevView = this.currentView === 'studio' ? (this._studioReturnView || 'chat') : this.currentView;
  const outgoingEl = document.getElementById(`view-${prevView}`);
  const incomingEl = document.getElementById(`view-${view}`);
  let afterSwapLoad = null;

  const commitView = () => {
   if (switchSeq !== this._switchSeq) return;
   if (prevView === 'graph' && view !== 'graph') {
    this.graph.hide();
   }
   if (prevView === 'media' && view !== 'media') {
    this.media.hide();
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

   if (view === 'notes') afterSwapLoad = this.notes.show(param);
   else if (view === 'graph') afterSwapLoad = this.graph.show(param);
   else if (view === 'learn') afterSwapLoad = this.learn.show(param);
   else if (view === 'store') afterSwapLoad = this.store.show(param);
   else if (view === 'media') afterSwapLoad = this.media.show(param);
   else if (view === 'studio') afterSwapLoad = this.studio.show(param);
   else if (view === 'chat') {
    if (this.chat.homeMode === 'daily' && (explicitHomeMode === 'daily' || !this.chat.daily.data)) {
     afterSwapLoad = this.chat.daily.load().then(() => this.chat.render());
    } else {
     this.chat.render();
    }
   }
  };

  // 立即更新导航激活态，防止快速连点切换时出现双高亮或过渡延迟错位
  this.syncNavShape(view, view === 'chat' ? (explicitHomeMode || this.chat.homeMode) : this.chat?.homeMode);

  if (fast || isMob) {
   commitView();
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
    const phKey = isMob ? 'nav.search_mob_ph' : 'nav.search_ph';
    sInpEl.setAttribute('data-i18n-placeholder', phKey);
    sInpEl.placeholder = t(phKey);
   }
   const colBtn = document.getElementById('btnCollapseSb');
   if (colBtn) colBtn.title = t('nav.collapse_tip');
   const newChatBtn = document.getElementById('btnNewChat');
   if (newChatBtn) {
    newChatBtn.title = t('nav.new_chat');
    const sp = newChatBtn.querySelector('span');
    if (sp) sp.textContent = t('nav.new_chat');
   }
   const newModeBtn = document.getElementById('btnNewModeMenu');
   if (newModeBtn) newModeBtn.title = t('nav.mode_tip');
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

  document.getElementById('btnCollapseSb')?.addEventListener('click', () => {
   if (window.innerWidth <= 860) {
    document.getElementById('sidebar')?.classList.remove('mobile-open');
    return;
   }
   const sh = document.getElementById('shell');
   if (!sh) return;
   const collapsed = sh.classList.toggle('collapsed');
   try { localStorage.setItem('kw_sb_collapsed_v1', collapsed ? '1' : '0'); } catch {}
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
    this.closeAllMobileDrawers();
    try {
     sh?.classList.toggle('collapsed', localStorage.getItem('kw_sb_collapsed_v1') === '1');
    } catch {}
   }
   syncMobileDrawerCopy();
   if (nowMob !== lastWasMob) {
    lastWasMob = nowMob;
    this.closeAllMobileDrawers();
    const locAp = this._readLocalPrefsObject()?.appearance || {};
    const nextEffMo = this._resolveEffectiveMotion(locAp, nowMob);
    document.documentElement.dataset.motion = String(nextEffMo);
    this.shader?.configure?.({ motif: locAp.canvas_motif || this.shader.motif || 'inversion_grid', motion: nextEffMo });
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

  document.getElementById('sbBackdrop')?.addEventListener('click', () => {
   this.closeAllMobileDrawers();
  });

  document.getElementById('btnNewChat')?.addEventListener('click', (e) => {
   this.chat.createNewSession('chat', '', '', getOriginFromEvent(e));
  });
  document.getElementById('btnNewModeMenu')?.addEventListener('click', (e) => {
   const origin = getOriginFromEvent(e);
   openPopover(e.currentTarget, MATH_META.modes, 'chat', (modeVal) => {
    this.chat.createNewSession(modeVal, '', '', origin);
   });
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

  // 点击桌面端设置居中大面板外部遮罩自动关闭
  document.getElementById('view-studio')?.addEventListener('pointerdown', (e) => {
   if (e.target === e.currentTarget && e.currentTarget.classList.contains('is-modal-overlay')) {
    this.closeStudioOverlay();
   }
  });

  // 全局快捷键：Ctrl+K 命令面板、Ctrl+B 折叠侧栏、Ctrl+\ 双栏会话、Esc 关闭移动侧栏（弹窗与设置层由 ui.js 统一 LIFO 栈处理）
  addEventListener('keydown', (e) => {
   if (e.key === 'Escape') {
    const sb = document.getElementById('sidebar');
    if (sb?.classList.contains('mobile-open')) {
     e.preventDefault();
     this.closeAllMobileDrawers();
     return;
    }
   }
   if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
    e.preventDefault();
    if ((window.innerWidth || 1280) <= 860) return;
    const sh = document.getElementById('shell');
    if (sh) {
     const collapsed = sh.classList.toggle('collapsed');
     try { localStorage.setItem('kw_sb_collapsed_v1', collapsed ? '1' : '0'); } catch {}
    }
   } else if ((e.ctrlKey || e.metaKey) && e.key === '\\') {
    e.preventDefault();
    if ((window.innerWidth || 1280) <= 860) return;
    if (this.chat.splitSid) {
     this.chat.splitSid = null;
     this.chat.render();
    } else {
     this.chat.openInSplit(this.chat.activeSid);
    }
   } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    this.openCommandPalette();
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
   if (sb?.classList.contains('mobile-open')) {
    sb.classList.remove('mobile-open');
    return true;
   }
   if (this.spiroWidget && ['expanded', 'unfolding'].includes(this.spiroWidget.engine?.state)) {
    this.spiroWidget.engine.collapseToIdle();
    return true;
   }
   if (this.currentView === 'chat' && this.chat?.inspectorOpen && (window.innerWidth || 1280) <= 920) {
    this.chat.inspectorOpen = false;
    this.chat.render();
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
  const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  const actions = [
   ...(this.spiroWidget
    ? [
       {
        sym: '○',
        label: isMob ? '展开或收起底部圆环导航' : '展开或收起右下角圆盘导航',
        run: () => {
         if (!this.spiroWidget.visible) this.spiroWidget.setVisible(true);
         this.spiroWidget.engine.triggerPrimaryInteract();
        },
       },
       {
        sym: '◌',
        label: isMob ? '显示或收起底部圆环' : '显示或隐藏右下角圆盘 (Alt+S)',
        run: () => this.spiroWidget.toggleVisible(),
       },
      ]
    : []),
   {
    sym: '⊕',
    label: isMob ? '手机安全修复与诊断' : '界面异常修复与诊断',
    run: () => openRepairModeModal(this),
   },
   {
    sym: '↺',
    label: '恢复默认状态（登出清空 · 保留 API 与 Token Plan）',
    run: () => this.studio?.openResetToDefaultModal?.(),
   },
   {
    sym: '⇄',
    label: isMob ? '连接电脑同步资料' : '连接手机与双向同步',
    run: () => this.switchView('studio', 'sync'),
   },
   {
    sym: '◇',
    label: isMob ? '改学段、年级和专业' : '修改学段、年级与在学方向',
    run: () =>
     openOnboardingModal(this, async () => {
      await this.chat.daily.load(true);
      if (this.currentView === 'chat') this.chat.render();
     }),
   },
   {
    sym: '◎',
    label: isMob ? '定个学习目标，让 AI 帮你拆步骤' : '管理学习目标，让 AI 帮你拆解步骤',
    run: () =>
     openGoalPlannerModal(this, async () => {
      await this.chat.daily.load(true);
      if (this.currentView === 'chat') this.chat.render();
      else if (this.currentView === 'learn') await this.learn.show();
     }),
   },
   {
    sym: '◈',
    label: this.chat.homeMode === 'daily' ? '切到对话' : '回到今日',
    run: () => this.chat.setHomeMode(this.chat.homeMode === 'daily' ? 'chat' : 'daily'),
   },
   { sym: '◇', label: isMob ? '新开一轮随便聊' : '新开自由问答', run: () => this.chat.createNewSession('chat') },
   { sym: '△', label: isMob ? '让 AI 一步步带着学' : '新开一步步带学对话', run: () => this.chat.createNewSession('tutor') },
   { sym: '⇄', label: isMob ? '用费曼法考考自己' : '新开费曼复述自测', run: () => this.chat.createNewSession('feynman') },
   ...(!isMob ? [{ sym: '⫿', label: '左右双栏并排看对话 (Ctrl+\\)', run: () => this.chat.openInSplit(this.chat.activeSid) }] : []),
   { sym: '⑂', label: isMob ? '顺着刚才换个思路聊' : '从当前对话分出一条新思路', run: () => this.chat.forkSession(this.chat.activeSid) },
   { sym: '□', label: '打开笔记', run: () => this.switchView('notes') },
   { sym: '○', label: '打开知识网', run: () => this.switchView('graph') },
   { sym: '△', label: '打开练习', run: () => this.switchView('learn') },
   { sym: '↓', label: '打开资料商城（开放题库与讲义下载）', run: () => this.switchView('store', { tab: 'all' }) },
   { sym: '▶', label: '打开网课字幕与听记', run: () => this.switchView('media') },
   { sym: '⊕', label: '设置 · 扩展能力', run: () => this.switchView('studio', 'plugins') },
   { sym: '∇', label: '设置 · 工具与代码环境', run: () => this.switchView('studio', 'tools') },
   { sym: '∮', label: '设置 · 学习技能', run: () => this.switchView('studio', 'skills') },
   { sym: '⧖', label: '设置 · 长期记忆（V6）', run: () => this.switchView('studio', 'memlab') },
   { sym: '◎', label: isMob ? '连接电脑或配手机模型' : '连接手机与本机服务', run: () => openServerConfigModal(() => this.chat.daily.load(true)) },
   { sym: '◐', label: isMob ? '换深色或浅色外观' : '切换浅色或深色界面', run: () => document.getElementById('btnThemeInvert')?.click() },
   ...UI_SKINS.map((sk) => ({
    icon: sk.icon,
    label: `切换外观风格：${sk.label}（${sk.badge}）`,
    run: () => {
     this.applySkin(sk.id, { persist: true, interactive: true });
     toast(`已切换风格：${sk.label}`, sk.icon, 2000);
    },
   })),
  ];
  openModal({
   title: isMob ? '快捷入口' : '快捷操作 (Ctrl+K)',
   width: 520,
   bodyHTML: `
    <input class="input" id="cmdPalFilter" placeholder="${isMob ? '搜你想去的地方…' : '搜你想做的操作，回车立即执行…'}" style="margin-bottom:10px">
    <div id="cmdPalList" style="display:grid;gap:4px"></div>
   `,
   onMount: (mRoot, close) => {
    const listEl = mRoot.querySelector('#cmdPalList');
    const inp = mRoot.querySelector('#cmdPalFilter');
    let activeIdx = 0;
    const syncActive = () => {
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
      if (isAct) el.scrollIntoView?.({ block: 'nearest' });
     });
     return items;
    };
    const draw = (q = '') => {
     const qLow = q.trim().toLowerCase();
     const filtered = actions.filter((a) => {
      if (!qLow) return true;
      const tr = translateUiString(a.label);
      return a.label.toLowerCase().includes(qLow) || tr.toLowerCase().includes(qLow);
     });
     listEl.innerHTML = filtered
      .map(
       (a) => `<button type="button" class="pop-item" role="option" data-cidx="${actions.indexOf(a)}">
       <span class="p-sym">${symToIconHTML(a.icon || a.sym)}</span><span class="p-main">${esc(translateUiString(a.label))}</span>
      </button>`
      )
      .join('');
     activeIdx = filtered.length ? 0 : -1;
     const items = syncActive();
     items.forEach((b, idx) => {
      b.onmouseenter = () => {
       activeIdx = idx;
       syncActive();
      };
      b.onclick = () => {
       close();
       actions[Number(b.dataset.cidx)]?.run();
      };
     });
    };
    draw();
    inp.focus();
    inp.oninput = () => draw(inp.value);
    inp.addEventListener('keydown', (e) => {
     const items = Array.from(listEl.querySelectorAll('[data-cidx]'));
     if (!items.length) return;
     if (e.key === 'ArrowDown') {
      e.preventDefault();
      activeIdx = activeIdx < 0 ? 0 : activeIdx + 1;
      syncActive();
     } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      activeIdx = activeIdx < 0 ? items.length - 1 : activeIdx - 1;
      syncActive();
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
 recordBootFailure(err);
 try {
  app.bindGlobalShell();
  app.bindAndroidBackHandler();
  app.chat.render?.();
 } catch {}
});
