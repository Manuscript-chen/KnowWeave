/* 知络 KnowWeave · 纤细线稿圆形功能选择器 (Movable Fine-Line Morphing Dial)
 *
 * 桌面与移动端双态自适应布局：
 * - 手机端 (<= 860px)：默认水平居中置于屏幕中下方（统一呈现七项一级目的地），尺寸更轻巧，输入框聚焦时自动半透明避让软键盘；关闭后在中下方保留极小居中重开胶囊。
 * - 桌面端 (> 860px)：默认静息位置位于右下角内侧，支持按住自由拖动到任意位置并记忆。
 * - 性能优化：采用 320×320 局部跟随画布替代 100vw×100vh 全屏画布，彻底消除手机 WebView 全屏纹理重传卡顿。
 */
import { SpiroOrganismEngine, GUIDE_STYLES } from './spiro_engine.js?v=84';
import { createDefaultSpiroRegistry } from './spiro_actions.js?v=84';
import { closePopover, esc } from './ui.js?v=84';
import { t, translateUiString } from './i18n.js?v=84';
import { ICONS } from './icons.js?v=84';

const STORAGE_KEY = 'kw_corner_dial_v9';

// 功能球中心显示「当前所在页」的线性符号（资料广场归入练习，用练习的符号）
const VIEW_ICON = {
  chat_daily: 'navHome',
  chat_chat: 'modeChat',
  notes: 'navNotes',
  graph: 'navGraph',
  learn: 'navLearn',
  store: 'navLearn',
  media: 'navMedia',
  studio: 'navStudio',
};
const VIEW_NAME = {
  chat_daily: '今日',
  chat_chat: '对话',
  notes: '笔记',
  graph: '知识网',
  learn: '练习',
  store: '练习',
  media: '网课',
  studio: '设置',
};
const BALL_CLOSE_SVG =
  '<svg class="kw-ico" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" aria-hidden="true"><path d="M5.6 5.6l8.8 8.8M14.4 5.6l-8.8 8.8"/></svg>';

function getViewportSize() {
  const vw = document.documentElement?.clientWidth || window.innerWidth || 360;
  const vh = window.visualViewport?.height || window.innerHeight || document.documentElement?.clientHeight || 780;
  return { vw: Math.max(240, vw), vh: Math.max(360, vh) };
}

function isMobileViewport() {
  return getViewportSize().vw <= 860;
}

function isNativeDesktopApp() {
  return Boolean(typeof window !== 'undefined' && window.chrome && window.chrome.webview);
}

function getSafeAreaBottomPx() {
  const probe = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--kw-safe-bottom')) || 0;
  return Math.max(0, Math.min(48, probe));
}

function loadDialState() {
  // 方案 2：手机端默认彻底关闭悬浮球（由左上角 ≡ 统一主导航抽屉承担导航，仅在设置开启 floating_ball 时启用）
  // 电脑桌面壳保持默认可见；普通桌面浏览器默认收起为极小唤出点（Alt+S 随时唤出）
  const mob = isMobileViewport();
  const defaultVisible = mob ? false : isNativeDesktopApp();
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { visible: defaultVisible, desktopPos: null, mobilePos: null, hasExplicitVisible: false };
    const parsed = JSON.parse(raw);
    const hasExplicitVisible = parsed.visible !== undefined;
    const visible = mob ? false : (hasExplicitVisible ? Boolean(parsed.visible) : defaultVisible);
    const clampPos = (p) =>
      p && typeof p.rx === 'number' && typeof p.ry === 'number'
        ? { rx: Math.max(0.04, Math.min(0.96, p.rx)), ry: Math.max(0.05, Math.min(0.96, p.ry)) }
        : null;
    return {
      visible,
      hasExplicitVisible,
      desktopPos: clampPos(parsed.desktopPos),
      mobilePos: clampPos(parsed.mobilePos),
    };
  } catch {
    return { visible: defaultVisible, desktopPos: null, mobilePos: null, hasExplicitVisible: false };
  }
}

function saveDialState(visible, desktopPos, mobilePos) {
  try {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        visible: Boolean(visible),
        desktopPos: desktopPos || null,
        mobilePos: mobilePos || null,
      })
    );
  } catch {}
}

export class FloatingSpiroWidget {
  constructor({ app = null, registry = null } = {}) {
    this.app = app;
    this.registry = registry || createDefaultSpiroRegistry();
    const saved = loadDialState();
    this._mobileFloatingBallEnabled = Boolean(app?.interactionPrefs?.floating_ball);
    this.visible = isMobileViewport() ? this._mobileFloatingBallEnabled : saved.visible;
    this._hasExplicitVisible = Boolean(saved.hasExplicitVisible);
    this._wasMobileVp = isMobileViewport();
    this.desktopPos = saved.desktopPos;
    this.mobilePos = saved.mobilePos;
    this._dialButtons = [];

    this._mountDOM();
    this._initEngine();
    this._bindEvents();
    this._syncResponsiveParams();
    this._updatePositions(true);
    this._applyVisibilityDOM(false);
    // 防止 WebView 首帧视口尚未稳定时取到旧宽度，二次对齐一次
    requestAnimationFrame(() => this._updatePositions(true));
    setTimeout(() => this._updatePositions(true), 160);
  }

  get customPos() {
    return isMobileViewport() ? this.mobilePos : this.desktopPos;
  }

  set customPos(val) {
    if (isMobileViewport()) this.mobilePos = val;
    else this.desktopPos = val;
  }

  _mountDOM() {
    document.getElementById('kwSpiroFloatingRoot')?.remove();
    document.getElementById('kwSpiroSwitchDock')?.remove();

    const mob = isMobileViewport();
    const root = document.createElement('div');
    root.id = 'kwSpiroFloatingRoot';
    root.className = 'spiro-float-root';
    root.innerHTML = `
      <div class="spiro-dismiss-layer hidden" id="spiroDismissLayer"></div>
      <canvas class="spiro-local-canvas" id="spiroMainCanvas"></canvas>
      <div class="spiro-corner-trigger" id="spiroCornerTrigger">
        <button type="button" class="spiro-core-hit" id="spiroCoreHit" aria-expanded="false"
            aria-label="${mob ? '展开导航' : '展开右下角圆盘导航'}" title="${mob ? '点一下展开导航，按住可挪位置' : '点一下展开圆盘导航，按住能拖到顺手的位置'}">
          <svg class="kw-ball-ring" viewBox="0 0 52 52" aria-hidden="true">
            <circle class="kw-ball-track" cx="26" cy="26" r="24.75" pathLength="100"></circle>
            <circle class="kw-ball-arc" id="spiroBallArc" cx="26" cy="26" r="24.75" pathLength="100"></circle>
          </svg>
          <span class="kw-ball-ico" id="spiroBallIco">${ICONS.navHome || ''}</span>
          <span class="kw-ball-x">${BALL_CLOSE_SVG}</span>
        </button>
        <button type="button" class="spiro-corner-reset hidden" id="spiroCornerReset"
            aria-label="回到默认位置" title="回到默认位置">↺</button>
        <button type="button" class="spiro-corner-close" id="spiroCornerClose"
            aria-label="${esc(t('spiro.close'))}" title="${esc(t('spiro.close'))}"><span class="spiro-close-sym">×</span><span class="spiro-close-lbl">${esc(t('spiro.close'))}</span></button>
      </div>
      <div class="spiro-dial-ring hidden" id="spiroDialRing" aria-label="${mob ? '底部圆环导航' : '右下角圆盘导航'}"></div>
    `;
    document.body.appendChild(root);

    const sw = document.createElement('div');
    sw.id = 'kwSpiroSwitchDock';
    sw.className = 'spiro-switch-dock';
    const initStyleId = document.documentElement.dataset.guideStyle || 'circle';
    const initStyleObj = GUIDE_STYLES.find((g) => g.id === initStyleId) || GUIDE_STYLES[0];
    sw.innerHTML = `
      <button type="button" class="spiro-reopen-dot" id="spiroVisSwitchBtn" aria-label="${mob ? '唤出底部圆环导航' : '唤出右下角圆盘导航'}" title="${mob ? '点一下唤出圆环导航' : '唤出圆盘导航 (Alt+S)'}">
        <span class="spiro-reopen-ico" id="spiroReopenIco">${initStyleObj.svg}</span>
      </button>
    `;
    document.body.appendChild(sw);

    this.root = root;
    this.dismissLayer = root.querySelector('#spiroDismissLayer');
    this.canvas = root.querySelector('#spiroMainCanvas');
    this.cornerTrigger = root.querySelector('#spiroCornerTrigger');
    this.coreHit = root.querySelector('#spiroCoreHit');
    this.resetBtn = root.querySelector('#spiroCornerReset');
    this.closeBtn = root.querySelector('#spiroCornerClose');
    this.dialRing = root.querySelector('#spiroDialRing');
    this.ballIco = root.querySelector('#spiroBallIco');
    this.ballArc = root.querySelector('#spiroBallArc');
    this._ballIconKey = 'navHome';
    this.switchDock = sw;
    this.switchBtn = sw.querySelector('#spiroVisSwitchBtn');
  }

  _initEngine() {
    const mob = isMobileViewport();
    const initGuideStyle = document.documentElement.dataset.guideStyle || 'circle';
    this.engine = new SpiroOrganismEngine(this.canvas, {
      localized: true,
      initialParams: {
        size: mob ? 38 : 62,
        speed: 8,
        strokeWidth: mob ? 1.05 : 0.72,
        visualStyle: initGuideStyle,
      },
      onStateChange: (st) => this._handleStateChange(st),
      onSweepStart: (node) => {
        if (node) this._executeAction(node);
      },
    });
    this.refreshRegistryNodes();
    this.engine.start();
  }

  setGuideStyle(styleId = 'circle') {
    const cleanId = styleId || 'circle';
    if (this.engine) {
      this.engine.updateParams({ visualStyle: cleanId });
    }
    const icoEl = this.switchDock?.querySelector('#spiroReopenIco');
    const styleObj = GUIDE_STYLES.find((g) => g.id === cleanId) || GUIDE_STYLES[0];
    if (icoEl && styleObj) icoEl.innerHTML = styleObj.svg;
  }

  _syncResponsiveParams() {
    if (!this.engine) return;
    const mob = isMobileViewport();
    this.engine.updateParams({
      size: mob ? 33 : 62,
      strokeWidth: mob ? 1.05 : 0.72,
    });
  }

  refreshRegistryNodes() {
    const actions = this.registry.list();
    this.engine.setNodes(actions);
    this._renderDialButtons(actions);
  }

  _renderDialButtons(actions) {
    const n = actions.length;
    this.dialRing.innerHTML = actions
      .map(
        (a, idx) => `
      <button type="button" class="spiro-dial-item" data-dial-idx="${idx}" data-dial-id="${esc(a.id)}" title="${esc(a.label)}" aria-label="${esc(a.label)}" style="--i:${idx};--n:${n}">
        ${a.icon && ICONS[a.icon] ? `<span class="dial-ico" aria-hidden="true">${ICONS[a.icon]}</span>` : ''}
        <span class="dial-lbl dial-lbl-full">${esc(a.label)}</span>
        <span class="dial-lbl dial-lbl-short">${esc(a.shortLabel || a.label)}</span>
        ${a.sublabel ? `<span class="dial-sub">${esc(a.sublabel)}</span>` : ''}
      </button>
    `
      )
      .join('');
    this._dialButtons = Array.from(this.dialRing.querySelectorAll('.spiro-dial-item'));
    this._dialButtons.forEach((btn) => {
      const idx = Number(btn.dataset.dialIdx);
      btn.addEventListener('pointerenter', () => {
        this.engine.hoveredIdx = idx;
      });
      btn.addEventListener('pointerleave', () => {
        if (this.engine.hoveredIdx === idx) this.engine.hoveredIdx = -1;
      });
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.engine.selectNode(idx);
      });
    });
  }

  _isOnMobileChatComposer() {
    const chatView = document.getElementById('view-chat');
    const chatLayer = document.getElementById('homeChatLayer');
    if (!chatView?.classList.contains('active') || !chatLayer?.classList.contains('active')) return false;
    const sheet = chatLayer.querySelector('.inspector.open.is-mobile-sheet:not(.is-collapsed-bar)');
    if (sheet) return false;
    return true;
  }

  _getDefaultCornerCenter() {
    const { vw, vh } = getViewportSize();
    const safeBot = getSafeAreaBottomPx();
    if (vw <= 860) {
      // 手机端静息态：停靠右下低干扰避让区，避开底部居中提示条与对话输入舱工具栏；展开时平滑向内上浮留出 360° 轮盘空间
      const restXRight = Math.min(vw - 28, Math.max(vw - 36, Math.round(vw * 0.89)));
      const restYPage = Math.max(120, vh - 32 - safeBot);
      if (this._isOnMobileChatComposer()) {
        const compEl = document.querySelector('#homeChatLayer .composer-dock') || document.querySelector('#homeChatLayer .composer-box');
        const rect = compEl ? compEl.getBoundingClientRect() : null;
        const dockTop = rect && rect.height > 20 && rect.top > 180 ? rect.top : vh - 124 - safeBot;
        const chatY = Math.max(120, Math.min(restYPage, dockTop - 36));
        return {
          x: restXRight,
          y: Math.round(chatY),
        };
      }
      return {
        x: restXRight,
        y: Math.round(restYPage),
      };
    }
    return {
      x: vw - 44,
      y: vh - 44,
    };
  }

  _getCornerRestCenter() {
    const { vw, vh } = getViewportSize();
    const pos = this.customPos;
    if (!pos) {
      return this._getDefaultCornerCenter();
    }
    const margin = 32;
    const safeBot = getSafeAreaBottomPx();
    const minBottom = vw <= 860 ? 40 + safeBot : 36;
    return {
      x: Math.max(margin, Math.min(vw - margin, Math.round(pos.rx * vw))),
      y: Math.max(margin + 20, Math.min(vh - minBottom, Math.round(pos.ry * vh))),
    };
  }

  _getExpandedDialCenter() {
    const { vw, vh } = getViewportSize();
    const isMob = vw <= 860;
    const ringR = this.engine.getOrbitRadius();
    const safeBot = getSafeAreaBottomPx();
    const rest = this._getCornerRestCenter();
    if (isMob) {
      const itemR = 26;
      const outerR = ringR + itemR + 10;
      const minX = outerR;
      const maxX = vw - outerR;
      const minY = outerR + 48;
      let maxY = Math.max(minY, vh - outerR - safeBot);
      if (!this.customPos && this._isOnMobileChatComposer()) {
        const compEl = document.querySelector('#homeChatLayer .composer-dock') || document.querySelector('#homeChatLayer .composer-box');
        const rect = compEl ? compEl.getBoundingClientRect() : null;
        const dockTop = rect && rect.height > 20 && rect.top > 180 ? rect.top : vh - 118 - safeBot;
        maxY = Math.max(minY, Math.min(maxY, dockTop - outerR + 2));
      }
      return {
        x: Math.round(!this.customPos ? vw * 0.5 : (minX <= maxX ? Math.max(minX, Math.min(maxX, rest.x)) : vw * 0.5)),
        y: Math.round(!this.customPos ? maxY : Math.max(minY, Math.min(maxY, rest.y))),
      };
    }
    const padX = ringR + 112;
    const padYTop = ringR + 74;
    const padYBot = ringR + 86;
    return {
      x: Math.max(padX, Math.min(vw - padX, rest.x)),
      y: Math.max(padYTop, Math.min(vh - padYBot, rest.y)),
    };
  }

  _updatePositions(immediate = false) {
    const st = this.engine?.state;
    const isOpen = ['unfolding', 'expanded'].includes(st);
    // 收起过程中球与轨道先停在展开位置，让按钮收向球心；约 60% 时整体开始回落（按钮是轨道的子元素，会跟着球一起走）
    const holdExpanded = isOpen || (st === 'collapsing' && !this._returning);
    const rest = this._getCornerRestCenter();
    const center = holdExpanded ? this._getExpandedDialCenter() : rest;
    const xPx = Math.round(center.x);
    const yPx = Math.round(center.y);

    if (immediate) {
      this.root.classList.add('is-instant');
    }
    // 统一使用 GPU transform translate3d 定位，彻底消除手机拖拽时的 left/top 布局重排卡顿
    this.canvas.style.transform = `translate3d(${xPx}px, ${yPx}px, 0) translate(-50%, -50%)`;
    this.cornerTrigger.style.transform = `translate3d(${xPx}px, ${yPx}px, 0)`;
    this.dialRing.style.transform = `translate3d(${xPx}px, ${yPx}px, 0)`;

    if (immediate) {
      requestAnimationFrame(() => this.root?.classList.remove('is-instant'));
    }

    const curDock = isMobileViewport() && this._isOnMobileChatComposer() ? document.querySelector('#homeChatLayer .composer-dock') : null;
    if (this._dockRo && curDock !== this._observedDock) {
      if (this._observedDock) try { this._dockRo.unobserve(this._observedDock); } catch {}
      this._observedDock = curDock;
      if (curDock) try { this._dockRo.observe(curDock); } catch {}
    }
    this.resetBtn?.classList.toggle('hidden', isOpen || !this.customPos);
    this.switchDock?.classList.toggle('is-on-chat', isMobileViewport() && this._isOnMobileChatComposer());
    this._syncCloseBtnVisibility(isOpen);

    const ringR = this.engine ? this.engine.getOrbitRadius() : 104;
    const n = this._dialButtons.length || 1;
    this._dialButtons.forEach((btn, idx) => {
      const ang = -Math.PI / 2 + (idx / n) * Math.PI * 2;
      const dx = Math.cos(ang) * ringR;
      const dy = Math.sin(ang) * ringR;
      btn.style.setProperty('--dx', `${dx.toFixed(1)}px`);
      btn.style.setProperty('--dy', `${dy.toFixed(1)}px`);
    });
  }

  _syncCloseBtnVisibility(isOpen) {
    if (!this.closeBtn) return;
    if (isMobileViewport()) {
      // 手机端收起态隐藏突出的 ×（不遮页面文字）；展开态在内环下方展示轻量「隐藏」按钮
      this.closeBtn.classList.toggle('hidden', !isOpen);
    } else {
      this.closeBtn.classList.toggle('hidden', isOpen);
    }
  }

  _currentPageKey() {
    const app = this.app;
    if (!app) return 'chat_daily';
    const v = app.currentView === 'studio' && !isMobileViewport() ? app._studioReturnView || 'chat' : app.currentView;
    if (!v || v === 'chat') return (app.chat?.homeMode || 'daily') === 'chat' ? 'chat_chat' : 'chat_daily';
    return v;
  }

  _syncBallIcon() {
    const key = this._currentPageKey();
    const icoKey = VIEW_ICON[key] || 'navHome';
    if (this.ballIco && icoKey !== this._ballIconKey && ICONS[icoKey]) {
      this.ballIco.innerHTML = ICONS[icoKey];
      this._ballIconKey = icoKey;
    }
    this._ballPageName = VIEW_NAME[key] || '';
    this._syncBallLabel();
  }

  _syncBallLabel() {
    if (!this.coreHit) return;
    const open = ['unfolding', 'expanded'].includes(this.engine?.state);
    if (open) {
      this.coreHit.setAttribute('aria-label', translateUiString('收起导航'));
      this.coreHit.setAttribute('aria-expanded', 'true');
      return;
    }
    const p = this._planProgress;
    const pageLbl = translateUiString(this._ballPageName || '今日');
    const navLbl = t('spiro.open_nav', '导航');
    const prog = p && p.total > 0 ? ` (${p.done}/${p.total})` : '';
    this.coreHit.setAttribute('aria-label', `${navLbl} (${pageLbl}${prog})`);
    this.coreHit.setAttribute('aria-expanded', 'false');
  }

  setPlanProgress(progress) {
    const total = Math.max(0, Number(progress?.total) || 0);
    const done = Math.max(0, Math.min(total, Number(progress?.done) || 0));
    this._planProgress = { done, total };
    const ratio = total > 0 ? done / total : 0;
    if (this.ballArc) {
      this.ballArc.style.strokeDashoffset = String(Math.round((1 - ratio) * 1000) / 10);
    }
    this.root?.classList.toggle('has-progress', total > 0 && done > 0);
    this._syncBallLabel();
  }

  _syncActiveItemHighlight() {
    this._syncBallIcon();
    if (!this.app) return;
    const curView = this.app.currentView;
    const homeMode = this.app.chat?.homeMode || 'daily';
    this._dialButtons.forEach((btn) => {
      const id = btn.dataset.dialId;
      const active =
        (id === 'nav_daily' && curView === 'chat' && homeMode === 'daily') ||
        (id === 'nav_dialogue' && curView === 'chat' && homeMode === 'chat') ||
        (id === 'nav_notes' && curView === 'notes') ||
        (id === 'nav_graph' && curView === 'graph') ||
        (id === 'nav_learn' && (curView === 'learn' || curView === 'store')) ||
        (id === 'nav_media' && curView === 'media') ||
        (id === 'nav_studio' && curView === 'studio');
      btn.classList.toggle('active', active);
    });
  }

  _handleStateChange(state) {
    const isOpen = state === 'unfolding' || state === 'expanded';
    const isClosing = state === 'collapsing';
    if (isOpen) closePopover();
    this.root.dataset.spiroState = state;
    // 遮罩与按钮环在收起过程中保留，让按钮按相反顺序收回球心，再整体隐藏
    this.dismissLayer.classList.toggle('hidden', !(isOpen || isClosing));
    this.dismissLayer.classList.toggle('is-leaving', isClosing);
    const ringVisible = isOpen || isClosing;
    if (ringVisible && this.dialRing.classList.contains('hidden')) {
      this.dialRing.classList.remove('hidden');
      void this.dialRing.offsetWidth; // 先提交收拢态，再触发从球心弹出的过渡
    }
    if (!ringVisible) this.dialRing.classList.add('hidden');
    this.dialRing.classList.toggle('is-open', isOpen);
    clearTimeout(this._returnTimer);
    this._returning = false;
    if (isClosing) {
      this._returnTimer = setTimeout(() => {
        if (this.engine?.state !== 'collapsing') return;
        this._returning = true;
        this._updatePositions(false);
      }, 110);
    }
    this._syncCloseBtnVisibility(isOpen);
    this.resetBtn?.classList.toggle('hidden', isOpen || !this.customPos);
    this._syncActiveItemHighlight();
    this._updatePositions(false);
  }

  async _executeAction(node) {
    const action = this.registry.get(node.id);
    if (!action || !this.app) return;
    const center = this._getExpandedDialCenter();
    const origin = { clientX: center.x, clientY: center.y };

    if (action.targetAppView === 'chat_daily') {
      await this.app.switchView('daily', null, origin);
    } else if (action.targetAppView === 'chat_workspace') {
      if (this.app.currentView !== 'chat') {
        this.app.chat.homeMode = 'chat';
        await this.app.switchView('chat', null, origin);
      } else {
        await this.app.chat.setHomeMode('chat', origin);
      }
      this.app.syncNavShape?.();
    } else if (action.targetAppView) {
      await this.app.switchView(action.targetAppView, null, origin);
    }
  }

  setVisible(flag) {
    this.visible = Boolean(flag);
    this._hasExplicitVisible = true;
    if (!this.visible) {
      this.engine.collapseToIdle();
    }
    this._applyVisibilityDOM(true);
    saveDialState(this.visible, this.desktopPos, this.mobilePos);
  }

  resetToDefaultCorner() {
    this.customPos = null;
    saveDialState(this.visible, this.desktopPos, this.mobilePos);
    this._updatePositions(false);
  }

  toggleVisible() {
    this.setVisible(!this.visible);
  }

  setFloatingBallPref(enabled) {
    this._mobileFloatingBallEnabled = Boolean(enabled);
    if (isMobileViewport()) {
      this.visible = this._mobileFloatingBallEnabled;
      if (!this.visible && ['expanded', 'unfolding'].includes(this.engine?.state)) {
        this.engine.collapseToIdle();
      }
      this._applyVisibilityDOM(false);
      if (this.visible) {
        this._syncResponsiveParams();
        this._updatePositions(true);
      }
    }
  }

  _applyVisibilityDOM(animate = true) {
    const mob = isMobileViewport();
    const disabledOnMob = mob && !this._mobileFloatingBallEnabled && !this.visible;
    this.root.classList.toggle('is-hidden', !this.visible);
    if (this.cornerTrigger) this.cornerTrigger.classList.toggle('is-hidden', !this.visible);
    if (this.coreHit) {
      this.coreHit.tabIndex = this.visible ? 0 : -1;
      if (this.visible) this.coreHit.removeAttribute('aria-hidden');
      else this.coreHit.setAttribute('aria-hidden', 'true');
    }
    this.switchDock.classList.toggle('is-hidden', disabledOnMob);
    this.switchDock.classList.toggle('is-minimized', !this.visible && !disabledOnMob);
    if (this.visible) {
      this.engine?.wake?.();
    }
    if (!animate) {
      this.root.style.transition = 'none';
      requestAnimationFrame(() => {
        this.root.style.transition = '';
      });
    }
  }

  getCenterClientPoint() {
    const c = this._getCornerRestCenter();
    return { clientX: c.x, clientY: c.y };
  }

  _bindEvents() {
    let suppressNextClick = false;

    this.coreHit.addEventListener('pointerdown', (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      const startClientX = e.clientX;
      const startClientY = e.clientY;
      const startCenter = this._getCornerRestCenter();
      let dragging = false;
      let dragRaf = 0;
      let pendingPos = null;
      this.coreHit.setPointerCapture?.(e.pointerId);

      const onMove = (ev) => {
        const dx = ev.clientX - startClientX;
        const dy = ev.clientY - startClientY;
        if (!dragging && Math.hypot(dx, dy) > 7) {
          dragging = true;
          suppressNextClick = true;
          this.root.classList.add('is-dragging');
          if (['expanded', 'unfolding'].includes(this.engine?.state)) {
            this.engine.collapseToIdle();
          }
        }
        if (!dragging) return;
        const vw = window.innerWidth || 1280;
        const vh = window.innerHeight || 800;
        const margin = 32;
        const safeBot = getSafeAreaBottomPx();
        const minBottom = vw <= 860 ? 40 + safeBot : 36;
        const nx = Math.max(margin, Math.min(vw - margin, startCenter.x + dx));
        const ny = Math.max(margin + 20, Math.min(vh - minBottom, startCenter.y + dy));
        pendingPos = { rx: nx / vw, ry: ny / vh };
        if (!dragRaf) {
          dragRaf = requestAnimationFrame(() => {
            dragRaf = 0;
            if (!pendingPos) return;
            this.customPos = pendingPos;
            this._updatePositions(true);
          });
        }
      };

      const onUp = (ev) => {
        if (dragRaf) {
          cancelAnimationFrame(dragRaf);
          dragRaf = 0;
        }
        if (pendingPos) {
          this.customPos = pendingPos;
          this._updatePositions(true);
        }
        this.coreHit.releasePointerCapture?.(ev.pointerId);
        this.coreHit.removeEventListener('pointermove', onMove);
        this.coreHit.removeEventListener('pointerup', onUp);
        this.coreHit.removeEventListener('pointercancel', onUp);
        if (dragging) {
          this.root.classList.remove('is-dragging');
          const def = this._getDefaultCornerCenter();
          const cur = this._getCornerRestCenter();
          if (Math.hypot(cur.x - def.x, cur.y - def.y) <= 28) {
            this.customPos = null;
            this._updatePositions(false);
          }
          saveDialState(this.visible, this.desktopPos, this.mobilePos);
          setTimeout(() => {
            suppressNextClick = false;
          }, 60);
        }
      };

      this.coreHit.addEventListener('pointermove', onMove);
      this.coreHit.addEventListener('pointerup', onUp);
      this.coreHit.addEventListener('pointercancel', onUp);
    });

    this.coreHit.addEventListener('click', (e) => {
      e.stopPropagation();
      if (suppressNextClick) {
        suppressNextClick = false;
        return;
      }
      this.engine.triggerPrimaryInteract();
    });

    this.resetBtn?.addEventListener('click', (e) => {
      e.stopPropagation();
      this.resetToDefaultCorner();
    });

    this.closeBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      this.setVisible(false);
    });

    this.dismissLayer.addEventListener('click', () => {
      this.engine.collapseToIdle();
    });

    this.switchBtn?.addEventListener('click', () => {
      this.setVisible(true);
    });

    this._abortCtl?.abort();
    this._abortCtl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const sig = this._abortCtl?.signal;
    const opt = sig ? { signal: sig } : undefined;
    const passiveOpt = sig ? { passive: true, signal: sig } : { passive: true };

    // 今日计划进度由首页渲染时广播，功能球外圈细环顺时针填充
    window.addEventListener('kw:plan-progress', (e) => this.setPlanProgress(e.detail), opt);
    if (window.__kwPlanProgress) this.setPlanProgress(window.__kwPlanProgress);
    else this.setPlanProgress(null);

    // 手机端软键盘弹出或聚焦任意输入控件（含 API 密钥框）时自动隐身让位，避免挡住输入与粘贴
    document.addEventListener(
      'focusin',
      (e) => {
        if (!isMobileViewport()) return;
        const tag = e.target?.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) {
          this.root?.classList.add('is-typing-tuck');
        }
      },
      opt
    );
    document.addEventListener(
      'focusout',
      () => {
        if (this._focusOutTimer) clearTimeout(this._focusOutTimer);
        this._focusOutTimer = setTimeout(() => {
          this._focusOutTimer = 0;
          const ae = document.activeElement;
          const tag = ae?.tagName;
          if (!ae || (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT' && !ae.isContentEditable)) {
            this.root?.classList.remove('is-typing-tuck');
            this._updatePositions(false);
          }
        }, 60);
      },
      opt
    );

    const onViewportChange = () => {
      const nowMob = isMobileViewport();
      if (nowMob !== this._wasMobileVp) {
        this._wasMobileVp = nowMob;
        if (nowMob) {
          this.visible = Boolean(this._mobileFloatingBallEnabled);
          this._applyVisibilityDOM(false);
        } else if (!this._hasExplicitVisible) {
          this.visible = isNativeDesktopApp();
          this._applyVisibilityDOM(false);
        }
      }
      this._syncResponsiveParams();
      this._updatePositions(true);
    };
    window.addEventListener('resize', onViewportChange, passiveOpt);
    window.visualViewport?.addEventListener?.('resize', onViewportChange, passiveOpt);
    try {
      this._mql = window.matchMedia('(max-width: 860px)');
      this._onViewportChange = onViewportChange;
      this._mql.addEventListener?.('change', onViewportChange, opt);
    } catch {}
    if (typeof ResizeObserver !== 'undefined') {
      this._vpRo = new ResizeObserver(onViewportChange);
      this._vpRo.observe(document.documentElement);
      this._dockRo = new ResizeObserver(() => {
        if (isMobileViewport() && !['unfolding', 'expanded'].includes(this.engine?.state)) {
          this._updatePositions(false);
        }
      });
    }

    window.addEventListener(
      'keydown',
      (e) => {
        if (e.altKey && e.key.toLowerCase() === 's') {
          e.preventDefault();
          this.toggleVisible();
        } else if (e.key === 'Escape' && ['expanded', 'unfolding'].includes(this.engine.state)) {
          this.engine.collapseToIdle();
        }
      },
      opt
    );
  }

  refreshLanguage() {
    this.registry = createDefaultSpiroRegistry();
    this.refreshRegistryNodes();
    const closeLbl = this.closeBtn?.querySelector('.spiro-close-lbl');
    if (closeLbl) closeLbl.textContent = t('spiro.close');
    if (this.coreHit) this.coreHit.setAttribute('aria-label', t('spiro.open_nav'));
    this._syncActiveItemHighlight();
  }

  sync() {
    this._syncActiveItemHighlight();
    requestAnimationFrame(() => this._updatePositions(false));
    setTimeout(() => this._updatePositions(false), 120);
    if (this.visible && this.engine.state === 'idle') {
      this.engine.pulsePageMorph();
    }
  }

  destroy() {
    this._abortCtl?.abort();
    this._abortCtl = null;
    if (this._focusOutTimer) {
      clearTimeout(this._focusOutTimer);
      this._focusOutTimer = 0;
    }
    if (this._mql && this._onViewportChange) {
      try {
        this._mql.removeEventListener?.('change', this._onViewportChange);
      } catch {}
      this._mql = null;
      this._onViewportChange = null;
    }
    this._vpRo?.disconnect();
    this._vpRo = null;
    this._dockRo?.disconnect();
    this._dockRo = null;
    this.engine.stop();
    this.root?.remove();
    this.switchDock?.remove();
  }
}

export function mountEmbeddedSpiroHero(mountEl, app, { size = 238 } = {}) {
  if (!mountEl) return null;
  mountEl.innerHTML = '';
  // 手机端已有中下方居中动画功能选择器，不再在首屏卡片重复运行第二个旋轮画布，节省 GPU 并避免窄屏撑宽
  if (isMobileViewport()) {
    mountEl.classList.add('hidden');
    return { sync() {}, destroy() {} };
  }
  mountEl.classList.remove('hidden');
  const box = document.createElement('div');
  box.className = 'spiro-embed-box';
  const w = Math.round(size * 1.18);
  const h = Math.round(size);
  box.style.width = `${w}px`;
  box.style.maxWidth = '100%';
  box.style.height = `${h}px`;
  box.style.margin = '0 auto';

  const cv = document.createElement('canvas');
  cv.style.width = '100%';
  cv.style.height = '100%';
  cv.classList.add('kw-u-block');
  cv.style.cursor = 'pointer';
  box.appendChild(cv);
  mountEl.appendChild(box);

  const registry = createDefaultSpiroRegistry();
  const engine = new SpiroOrganismEngine(cv, {
    embedded: true,
    initialParams: {
      size: Math.round(size * 0.62),
      speed: 8,
      strokeWidth: 0.85,
    },
    onSweepStart: async (node) => {
      if (!node || !app) return;
      const action = registry.get(node.id);
      if (!action) return;
      const rect = cv.getBoundingClientRect();
      const origin = { clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2 };
      if (action.targetAppView === 'chat_daily') {
        await app.chat.setHomeMode('daily', origin, { refreshDaily: true });
      } else if (action.targetAppView === 'chat_workspace') {
        await app.chat.setHomeMode('chat', origin);
      } else if (action.targetAppView) {
        await app.switchView(action.targetAppView, null, origin);
      }
    },
  });
  engine.setNodes(registry.list());
  engine.start();

  cv.addEventListener('pointermove', (e) => {
    const r = cv.getBoundingClientRect();
    engine.updatePointer(e.clientX - (r.left + r.width / 2), e.clientY - (r.top + r.height / 2), true);
  });
  cv.addEventListener('pointerleave', () => {
    engine.updatePointer(9999, 9999, false);
  });
  cv.addEventListener('click', (e) => {
    const r = cv.getBoundingClientRect();
    const lx = e.clientX - (r.left + r.width / 2);
    const ly = e.clientY - (r.top + r.height / 2);
    const hit = engine.hitTestClick(lx, ly);
    if (!hit) return;
    if (hit.type === 'core') engine.triggerPrimaryInteract();
    else if (hit.type === 'node') engine.selectNode(hit.index);
    else if (hit.type === 'outside') engine.collapseToIdle();
  });

  return {
    sync() {
      if (engine.state === 'idle') engine.pulsePageMorph();
    },
    destroy() {
      engine.stop();
      box.remove();
    },
  };
}

