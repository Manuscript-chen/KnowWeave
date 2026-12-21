/* 知络 KnowWeave · 资料广场（开放题库与学习资料下载中心）
 * - 浏览与多维筛选：学段 / 学科 / 难度 / 题型（含经典、竞赛）/ 语言 / 来源性质 / 许可证 / 关键词搜索
 * - 详情预览：完整许可证徽标、署名、原文链接、许可证全文查看与样例题/讲义预览（支持 KaTeX）
 * - 一键下载导入：题包直入学习页题库（去重），讲义/PDF直入工坊知识库（去重），支持纯净移除
 * - 跨包按需挑题（select）与用户自有题库/资料导入，并预留远程目录索引地址扩展
 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { t, translateUiString } from './i18n.js?v=84';
import { esc, safeHttpUrl, toast, flashButtonConfirm, openModal, enhanceSelects, renderLoadingCardHTML, renderLoadingInlineHTML, renderTransferBarHTML, renderSpinnerHTML, renderMobTopbarHTML } from './ui.js?v=84';
import { isReducedMotion } from './motion.js?v=84';
import { ICONS } from './icons.js?v=84';
import { renderMarkdown, renderInlineMath } from './markdown.js?v=84';

const KIND_LABELS = {
 quiz: '开放题库',
 'code-practice': '编程练习',
 notes: '开放讲义',
 worksheet: 'PDF 练习册',
 reference: '文献参考箱',
 'link-only': '外部站点',
};

const KIND_TONES = {
 quiz: 'accent',
 'code-practice': 'ok',
 notes: '',
 worksheet: 'warn',
 reference: 'accent',
 'link-only': '',
};

const LANG_LABELS = { zh: '中文', en: '英文', ja: '日文', bilingual: '双语' };
const ORIGIN_LABELS = { imported: '开源导入', authored: '知络原创', 'link-only': '仅外链' };
const QTYPE_LABELS = {
 choice: '选择',
 multi: '多选',
 judge: '判断',
 blank: '填空',
 numeric: '计算',
 short: '简答',
 proof: '证明',
 programming: '编程题',
};

function fmtSize(bytes) {
 const n = Number(bytes || 0);
 if (!n) return '';
 if (n < 1024) return `${n} B`;
 if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
 return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export class StoreController {
 constructor(app) {
  this.app = app;
  this.root = document.getElementById('view-store');
  this.tab = 'all'; // all | quiz | code-practice | docs | link-only | installed
  this.returnView = 'learn'; // learn | notes | studio_kb | daily
  this.filters = {
   q: '',
   stage: '',
   subject: '',
   difficulty: '',
   qtype: '',
   language: '',
   origin: '',
   license: '',
   sort: 'recommended',
  };
  this.data = null;
  this.loading = false;
  this.busyPackIds = new Set();
  this._mobFilterOpen = false;
  this._searchTimer = null;
  this._isComposing = false;
  this._reqSeq = 0;
  this._miniHost = null;
  this._miniCallbacks = null;
  this._miniFull = false;
  this._miniAnchorEl = null;
  this._miniExpandedId = null;
  this._miniSelectedIdx = -1;
  this._miniHasEntered = false;
  this._miniCloseTimer = 0;
  this._miniKeyHandler = null;
  this._miniResizeHandler = null;
  this._upgradeStatus = null;
 }

 _ensureScopedStyles() {
  if (typeof document === 'undefined' || document.getElementById('kw-store-t12-styles')) return;
  const st = document.createElement('style');
  st.id = 'kw-store-t12-styles';
  st.textContent = `
   @layer views {
   .kw-mini-store-host .kw-mini-store-panel {
     width: 440px;
     max-width: calc(100vw - 24px);
   }
   .kw-mini-store-panel .kw-mini-store-head {
     flex-wrap: nowrap;
     align-items: center;
     justify-content: space-between;
     gap: 8px;
     padding: 10px 12px 8px;
   }
   .kw-mini-store-head-left {
     min-width: 0;
     flex: 1 1 auto;
     display: flex;
     align-items: baseline;
     gap: 8px;
     overflow: hidden;
     white-space: nowrap;
   }
   .kw-mini-store-head-right {
     flex: 0 0 auto;
     display: inline-flex;
     align-items: center;
     gap: 6px;
     flex-wrap: nowrap;
     position: relative;
     z-index: 3;
   }
   .kw-mini-store-quickbar {
     display: flex;
     align-items: center;
     gap: 5px;
     padding: 6px 12px;
     border-bottom: 1px solid var(--line);
     background: var(--bg-subtle);
     overflow-x: auto;
     scrollbar-width: none;
     flex: none;
     white-space: nowrap;
   }
   .kw-mini-store-quickbar::-webkit-scrollbar {
     display: none;
   }
   .kw-mini-store-quickbar .btn {
     flex: 0 0 auto;
     white-space: nowrap;
     height: 28px;
     padding: 0 8px;
     font-size: 12.5px;
   }
   .kw-mini-store-panel .kw-mini-store-toolbar .kw-store-tabs {
     width: 100%;
     display: grid;
     grid-template-columns: repeat(6, minmax(0, 1fr));
     gap: 2px;
     padding: 3px;
     overflow: hidden;
     box-sizing: border-box;
   }
   .kw-mini-store-panel .kw-mini-store-toolbar .kw-store-tabs > button {
     min-width: 0;
     padding: 5px 2px;
     font-size: 12.5px;
     line-height: 1.25;
     white-space: nowrap;
     overflow: hidden;
     text-overflow: ellipsis;
     text-align: center;
     justify-content: center;
   }
   .kw-mini-stage-chips {
     display: flex;
     flex-wrap: nowrap;
     overflow-x: auto;
     gap: 5px;
     scrollbar-width: none;
   }
   .kw-mini-stage-chips::-webkit-scrollbar {
     display: none;
   }
   .kw-store-card a.btn {
     max-width: 100%;
     white-space: nowrap;
   }
   @media (max-width: 860px) {
     .kw-mini-store-host .kw-mini-store-panel {
       width: 100%;
       max-width: 100%;
       left: 0;
       right: 0;
       bottom: 0;
       top: auto;
       max-height: 82dvh;
       border-radius: var(--sheet-radius) var(--sheet-radius) 0 0;
     }
     .kw-mini-store-panel .kw-mini-store-head {
       padding: 4px 10px 7px;
     }
     .kw-mini-store-panel .kw-mini-store-head .icon-btn {
       width: 34px;
       height: 34px;
       flex: 0 0 34px;
     }
     .kw-mini-store-panel .kw-mini-store-toolbar {
       padding: 7px 10px;
       gap: 6px;
     }
     .kw-mini-store-panel .kw-mini-store-toolbar .kw-store-tabs {
       display: grid;
       grid-template-columns: repeat(6, minmax(0, 1fr));
       flex-wrap: nowrap;
       height: auto;
       padding: 3px;
       gap: 2px;
     }
     .kw-mini-store-panel .kw-mini-store-toolbar .kw-store-tabs > button {
       flex: none;
       padding: 5px 1px;
       font-size: 13px;
       white-space: nowrap;
     }
   }
   }
  `;
  document.head.appendChild(st);
 }

 _evaluateImportResult(res, { unit = '道题', dest = '练习题库', targetName = '' } = {}) {
  const imported = Math.max(0, Number(res?.imported ?? res?.added ?? 0));
  const skipped = Math.max(0, Number(res?.skipped ?? 0));
  const failed = Math.max(0, Number(res?.failed ?? 0));
  const warnParts = [];
  if (res?.warning) warnParts.push(String(res.warning).trim());
  if (Array.isArray(res?.warnings)) warnParts.push(...res.warnings.map((w) => String(w || '').trim()).filter(Boolean));
  if (res?.error) warnParts.push(String(res.error).trim());
  if (Array.isArray(res?.errors) && res.errors.length) {
   warnParts.push(...res.errors.slice(0, 3).map((e) => String(e || '').trim()).filter(Boolean));
  }
  const warnText = Array.from(new Set(warnParts.filter(Boolean))).join('；');
  const nameLabel = targetName ? ` ${targetName} ` : '';
  const itemNoun = unit.includes('题') ? '题目' : '资料';

  if (res?.ok === false || (imported === 0 && skipped === 0)) {
   return {
    tone: failed > 0 || res?.ok === false ? 'err' : 'warn',
    sym: '!',
    hasImported: false,
    imported,
    skipped,
    failed,
    warnText,
    message: warnText
     ? `未能导入有效${itemNoun}${failed ? `（失败 ${failed} ${unit}）` : ''}：${warnText}`
     : failed > 0
     ? `导入未成功：新增 0 ${unit}，失败 ${failed} ${unit}，请检查文件格式或源数据`
     : `未解析到可导入的${itemNoun}（新增 0 ${unit}），请检查内容是否为空或格式是否匹配`,
   };
  }

  if (imported === 0 && skipped > 0) {
   return {
    tone: 'warn',
    sym: '!',
    hasImported: false,
    imported,
    skipped,
    failed,
    warnText,
    message: `未新增${itemNoun}：${skipped} ${unit}已存在于${dest}${nameLabel}中${failed ? `，另有 ${failed} ${unit}解析失败` : ''}${warnText ? `（${warnText}）` : ''}`,
   };
  }

  if (failed > 0 || warnText) {
   return {
    tone: 'warn',
    sym: '!',
    hasImported: true,
    imported,
    skipped,
    failed,
    warnText,
    message: `部分导入${nameLabel}：新增 ${imported} ${unit}${skipped ? `，跳过重复 ${skipped} ${unit}` : ''}${failed ? `，失败 ${failed} ${unit}` : ''}${warnText ? `（${warnText}）` : ''}`,
   };
  }

  return {
   tone: 'ok',
   sym: '✓',
   hasImported: true,
   imported,
   skipped,
   failed,
   warnText: '',
   message: `已导入 ${imported} ${unit}到${dest}${nameLabel}${skipped ? `，跳过重复 ${skipped} ${unit}` : ''}`,
  };
 }

 _isMob() {
  return isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
 }

 _activeFilterCount() {
  const f = this.filters;
  return ['stage', 'subject', 'difficulty', 'qtype', 'language', 'origin', 'license'].filter((k) => Boolean(f[k])).length;
 }

 async show(opts = {}) {
  if (opts?.returnView) this.returnView = opts.returnView;
  else if (!this.returnView) this.returnView = 'learn';
  if (opts?.tab) this.tab = opts.tab;
  if (opts?.subject !== undefined) this.filters.subject = opts.subject;
  if (opts?.kind) this.tab = opts.kind === 'notes' || opts.kind === 'worksheet' ? 'docs' : opts.kind;
  await this.loadCatalog();
 }

 _buildUnifiedTopbarHTML() {
  const lrnData = this.app?.learn?.data || {};
  const setsCnt = Array.isArray(lrnData.sets) ? lrnData.sets.length : 0;
  const cardsCnt = Array.isArray(lrnData.cards) ? lrnData.cards.length : 0;
  const wrongCnt = Array.isArray(lrnData.wrong) ? lrnData.wrong.length : 0;
  const draftsCnt = Array.isArray(lrnData.drafts) ? lrnData.drafts.length : 0;
  const backLabel =
   this.returnView === 'notes'
    ? '← 返回笔记'
    : this.returnView === 'studio_kb'
    ? '← 返回参考资料库'
    : this.returnView === 'daily'
    ? '← 返回首页'
    : '← 返回题库练习';
  const activeCnt = this._activeFilterCount();
  return `
   ${renderMobTopbarHTML({
    title: '资料商城',
    rightHTML: `<button type="button" class="icon-btn kw-mob-circle-btn ${activeCnt || this._mobFilterOpen ? 'on' : ''}" id="btnStoreMobTopFilter" title="筛选资料" aria-label="筛选资料">${ICONS.filter}</button>`,
    extraClass: 'kw-store-mob-topbar',
   })}
   <div class="kw-page-topbar">
    <div class="kw-page-topbar-left" data-edge-fade="x">
     <span class="kw-page-title hide-on-mobile">${esc(t('learn.title'))}</span>
     <div class="kw-underline-tabs" id="storeLearnTabSeg" role="tablist">
      <button type="button" class="kw-utab" data-lt="practice">${esc(t('learn.tab_sets'))}${setsCnt ? ` <span class="kw-utab-cnt">${setsCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab" data-lt="overview">${esc(t('learn.tab_plan'))}${cardsCnt ? ` <span class="kw-utab-cnt">${cardsCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab" data-lt="wrong">${esc(t('learn.tab_wrong'))}${wrongCnt ? ` <span class="kw-utab-cnt">${wrongCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab" data-lt="drafts">${esc(t('learn.tab_drafts'))}${draftsCnt ? ` <span class="kw-utab-cnt is-accent">${draftsCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab on" data-lt="store">${esc(t('learn.tab_store'))}</button>
     </div>
    </div>
    <div class="kw-page-topbar-right hide-on-mobile">
     <button type="button" class="btn sm ghost" id="btnStoreBackOrigin">${esc(backLabel)}</button>
    </div>
   </div>
  `;
 }

 _bindTopbarNavEvents() {
  this.root.querySelector('#storeLearnTabSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-lt]');
   if (!b || b.dataset.lt === 'store') return;
   const targetTab = b.dataset.lt;
   if (this.app.learn) this.app.learn.tab = targetTab;
   this.app.switchView('learn', targetTab, e);
  });
  this.root.querySelector('#btnStoreMobTopFilter')?.addEventListener('click', () => {
   this._mobFilterOpen = !this._mobFilterOpen;
   this.render();
  });
  this.root.querySelector('#btnStoreBackOrigin')?.addEventListener('click', (e) => {
   if (this.returnView === 'notes') {
    this.app.switchView('notes', null, e);
   } else if (this.returnView === 'studio_kb') {
    this.app.switchView('studio', 'kb', e);
   } else if (this.returnView === 'daily') {
    this.app.switchView('daily', null, e);
   } else {
    this.app.switchView('learn', null, e);
   }
  });
 }

 async loadCatalog({ preserveShell = false } = {}) {
  if (isMobileUnconfigured()) {
   this.data = { offlineMobile: true, items: [], facets: {}, stats: {} };
   this.render();
   return;
  }
  const seq = ++this._reqSeq;
  this.loading = true;
  if (!this.data) {
   this.render();
  } else if (preserveShell && this.root?.querySelector('#storeResultsHost')) {
   const statCntEl = this.root.querySelector('#storeResultStatTxt');
   if (statCntEl) statCntEl.innerHTML = `当前显示 <b>${(this.data.items || []).length}</b> 项 · 刷新中…`;
  }
  try {
   const qs = new URLSearchParams();
   if (this.filters.q.trim()) qs.set('q', this.filters.q.trim());
   if (this.tab === 'quiz') qs.set('kind', 'quiz');
   else if (this.tab === 'code-practice') qs.set('kind', 'code-practice');
   else if (this.tab === 'link-only') qs.set('kind', 'link-only');
   else if (this.tab === 'installed') qs.set('installed_only', 'true');
   if (this.filters.stage) qs.set('stage', this.filters.stage);
   if (this.filters.subject) qs.set('subject', this.filters.subject);
   if (this.filters.difficulty) qs.set('difficulty', this.filters.difficulty);
   if (this.filters.qtype) qs.set('qtype', this.filters.qtype);
   if (this.filters.language) qs.set('language', this.filters.language);
   if (this.filters.origin) qs.set('origin', this.filters.origin);
   if (this.filters.license) qs.set('license', this.filters.license);
   if (this.filters.sort) qs.set('sort', this.filters.sort);

   const res = await api.get(`/api/store/catalog?${qs.toString()}`);
   if (seq !== this._reqSeq) return;
   if (this.tab === 'docs' && Array.isArray(res?.items)) {
    res.items = res.items.filter((x) => x.kind === 'notes' || x.kind === 'worksheet' || x.kind === 'reference');
    res.filtered_count = res.items.length;
   }
   this.data = res;
   if (!preserveShell) {
    api.get('/api/store/packs/upgrade-status').then((upSt) => {
     this._upgradeStatus = upSt || null;
     const bh = this.root?.querySelector('#storeBannersHost');
     if (bh && this.data && (upSt?.pending_upgrades || []).length) {
      bh.innerHTML = this._buildBannersHTML(this.data);
      this._bindUpgradeBannerEvents();
     }
    }).catch(() => {});
   }
  } catch (err) {
   if (seq !== this._reqSeq) return;
   this.data = {
    error: err?.message || '暂时打不开资料商城目录，看看本地后台有没有运行，或刷新再试',
    items: [],
    facets: {},
    stats: {},
   };
  } finally {
   if (seq === this._reqSeq) {
    this.loading = false;
    if (preserveShell && this.root?.querySelector('#storeSearchInp') && this.root?.querySelector('#storeResultsHost') && !this.data?.offlineMobile) {
     this._patchResultsInPlace();
    } else if (this.root?.closest('.view.active')) {
     this.render();
    }
    if (this._miniHost?.classList.contains('is-open')) {
     this._patchMiniWindowInPlace();
    }
   }
  }
 }

 _buildHeadBadgesHTML(d, items, stats) {
  return `
   <span class="chip accent">${d.total_catalog || items.length} 项开放资源</span>
   ${stats.seed_questions ? `<span class="chip ok">内置 ${stats.seed_questions} 道离线题</span>` : ''}
   ${d.installed_count ? `<span class="chip">已下载 ${d.installed_count} 项</span>` : ''}
  `;
 }

 _buildBannersHTML(d) {
  const pendingUp = Array.isArray(this._upgradeStatus?.pending_upgrades) ? this._upgradeStatus.pending_upgrades : [];
  return `
   ${
    d.error
     ? `<div class="card" style="padding:14px 16px;border-color:var(--warn);margin-bottom:12px">
         <div style="font-size:13px;color:var(--warn)">${esc(d.error)}</div>
         <div class="tiny" style="margin-top:4px">如果后台刚启动或还没连上，稍等一下刷新就能看到完整资料商城。</div>
        </div>`
     : ''
   }
   ${
    pendingUp.length
     ? `<div class="kw-upgrade-banner" id="storeUpgradeBanner">
         <div class="kw-upgrade-banner-row">
          <div class="kw-upgrade-banner-copy">
           <span class="kw-upgrade-banner-icon" aria-hidden="true">${ICONS.refresh || ICONS.navLearn || ''}</span>
           <div>
            <div>检测到 <b>${pendingUp.length}</b> 个旧版长篇合集资料包待按小节安全拆卡</div>
            <div class="tiny" style="margin-top:2px">自动保留代码围栏、SPDX 署名及已有概念与复习关联。</div>
           </div>
          </div>
          <button type="button" class="btn sm primary" id="btnUpgradeLegacySplit">安全拆卡升级</button>
         </div>
         <div class="hidden" id="storeUpgradeProgHost"></div>
        </div>`
     : ''
   }
   ${
    (d.remote_warnings || []).length
     ? `<div class="card" style="padding:9px 12px;margin-bottom:10px;border-color:var(--warn);font-size:12.5px">
         ${d.remote_warnings.map((w) => `<div>⚠ ${esc(w.error)}（${esc(w.url)}）</div>`).join('')}
        </div>`
     : ''
   }
  `;
 }

 _bindUpgradeBannerEvents() {
  const btn = this.root?.querySelector('#btnUpgradeLegacySplit');
  if (!btn) return;
  btn.onclick = async () => {
   btn.disabled = true;
   btn.innerHTML = `${renderSpinnerHTML('sm', '正在安全拆卡')}<span>正在安全拆卡…</span>`;
   const progHost = this.root?.querySelector('#storeUpgradeProgHost');
   if (progHost) {
    progHost.classList.remove('hidden');
    progHost.innerHTML = renderTransferBarHTML({ label: '正在安全拆卡并迁移学习记录…', detail: '保留原有进度与双链' });
   }
   try {
    const res = await api.post('/api/store/packs/upgrade-split', {});
    this._upgradeStatus = { pending_upgrades: [], upgraded_packs: res?.upgraded_packs || [] };
    toast(`已完成旧包版本化拆卡（新增 ${res?.cards_created || 0} 张小节卡，原有学习关联完整保留）`, '✓', 4200);
    await this.loadCatalog();
   } catch (err) {
    btn.disabled = false;
    btn.textContent = '安全拆卡升级';
    if (progHost) {
     progHost.classList.add('hidden');
     progHost.innerHTML = '';
    }
    toast(err?.message || '拆卡升级失败', '✕');
   }
  };
 }

 _buildResultsAreaHTML(d) {
  const items = d.items || [];
  const activeCnt = this._activeFilterCount();
  const hasAnyFilter = activeCnt > 0 || Boolean(this.filters.q.trim());
  return `
   ${
    d.profile_hint && this.filters.sort === 'recommended' && !hasAnyFilter && this.tab === 'all'
     ? `<div class="kw-store-rec-note">
         <span class="chip accent">为你推荐优先</span>
         <span class="tiny">已结合你的背景（${esc(d.profile_hint)}）将相关学科排在前面；其余所有学段与学科均开放可见、可搜可下。</span>
        </div>`
     : ''
   }

   <div class="kw-store-result-bar">
    <span class="tiny" id="storeResultStatTxt">当前显示 <b>${items.length}</b> 项${this.loading ? ' · 刷新中…' : ''}</span>
    ${
     hasAnyFilter
      ? `<span class="tiny">筛选已开启${this.filters.q.trim() ? ` · 关键词:${esc(this.filters.q.trim())}` : ''}${this.filters.stage ? ` · 学段:${esc(this.filters.stage)}` : ''}${this.filters.subject ? ` · 学科:${esc(this.filters.subject)}` : ''}${this.filters.qtype ? ` · 题型:${esc(this.filters.qtype)}` : ''}</span>`
      : ''
    }
   </div>

   ${
    items.length
     ? `<div class="kw-store-grid">
         ${items.map((it) => this._renderCardHTML(it)).join('')}
        </div>`
     : `<div class="card" style="padding:36px 20px;text-align:center;display:grid;gap:10px">
         <div style="font-size:14.5px;font-weight:600">当前筛选条件下没有匹配的资源包</div>
         <div class="tiny">可以重置筛选看看更多学科，或者点上方 + 导入我的题库或资料 直接导入本地文件。</div>
         ${hasAnyFilter ? `<div><button type="button" class="btn sm primary" id="btnEmptyResetStore">查看全部开放资源</button></div>` : ''}
        </div>`
   }
  `;
 }

 _patchResultsInPlace() {
  if (!this.root || !this.data) return;
  const d = this.data;
  const items = d.items || [];
  const stats = d.stats || {};
  const badgesHost = this.root.querySelector('#storeHeadBadges');
  if (badgesHost) badgesHost.innerHTML = this._buildHeadBadgesHTML(d, items, stats);
  const bannersHost = this.root.querySelector('#storeBannersHost');
  if (bannersHost) bannersHost.innerHTML = this._buildBannersHTML(d);
  const instTabBtn = this.root.querySelector('#storeTabSeg [data-st="installed"]');
  if (instTabBtn) instTabBtn.textContent = `${t('store.tab_installed')} (${d.installed_count || 0})`;
  this.root.querySelectorAll('#storeTabSeg [data-st]').forEach((b) => {
   b.classList.toggle('on', b.dataset.st === this.tab);
  });
  const resultsHost = this.root.querySelector('#storeResultsHost');
  if (resultsHost) {
   resultsHost.innerHTML = this._buildResultsAreaHTML(d);
   this._bindResultCardEvents(resultsHost);
  }
 }

 render() {
  if (!this.root) return;
  this._ensureScopedStyles();
  const prevScrollTop = this._lastRenderedStoreTab === this.tab ? this.root.querySelector('.scroll-page')?.scrollTop || 0 : 0;
  this._lastRenderedStoreTab = this.tab;
  const d = this.data;
  const isMob = this._isMob();

  if (!d) {
   this.root.innerHTML = `${this._buildUnifiedTopbarHTML()}<div class="scroll-page kw-learn-page" data-edge-fade="y"><div class="page-wrap">${renderLoadingCardHTML({
    title: '正在加载资料商城目录…',
    detail: '正在读取本地离线题包与开放目录索引',
    showRail: true,
    showSkeleton: true,
   })}</div></div>`;
   this._bindTopbarNavEvents();
   return;
  }

  if (d.offlineMobile) {
   this.root.innerHTML = `
    ${this._buildUnifiedTopbarHTML()}
    <div class="scroll-page kw-learn-page" data-edge-fade="y">
     <div class="page-wrap">
      <div class="card" style="padding:28px 20px;text-align:center;display:grid;gap:12px">
       <h2 style="margin:0">${esc(t('store.title'))}</h2>
       <div class="muted" style="font-size:13.5px;line-height:1.65">当前手机处于独立离线模式。连上电脑端知络后，即可一键下载全部开放题库、竞赛题与开放讲义，并同步到手机随身刷题。</div>
       <div style="display:flex;justify-content:center;gap:8px;flex-wrap:wrap">
        <button type="button" class="btn primary" id="btnStoreGoSync">去连接电脑 →</button>
        <button type="button" class="btn" id="btnStoreGoLearn">返回练习页</button>
       </div>
      </div>
     </div>
    </div>`;
   this._bindTopbarNavEvents();
   this.root.querySelector('#btnStoreGoSync')?.addEventListener('click', () => this.app.switchView('studio', 'sync'));
   this.root.querySelector('#btnStoreGoLearn')?.addEventListener('click', () => this.app.switchView('learn'));
   return;
  }

  const facets = d.facets || {};
  const stats = d.stats || {};
  const items = d.items || [];
  const activeCnt = this._activeFilterCount();
  const hasAnyFilter = activeCnt > 0 || Boolean(this.filters.q.trim());

  const prevInp = this.root.querySelector('#storeSearchInp');
  const focusSnap =
   prevInp && document.activeElement === prevInp
    ? {
       val: prevInp.value,
       selStart: prevInp.selectionStart,
       selEnd: prevInp.selectionEnd,
      }
    : null;

  const renderFilterControls = () => `
   <div class="kw-store-filters ${this._mobFilterOpen ? 'is-open is-mob-open' : ''}" id="storeFiltersPanel">
    <div class="kw-store-filters-hd">
     <b>高级筛选</b>
     <div style="display:flex;gap:6px;align-items:center">
      ${activeCnt ? `<button type="button" class="btn sm ghost" id="btnStoreClearFilters">清空筛选</button>` : ''}
      <button type="button" class="icon-btn kw-mob-circle-btn" id="btnCloseStoreFilter" aria-label="关闭筛选">${ICONS.close}</button>
     </div>
    </div>
    <div class="kw-store-filter-row">
     <span class="kw-sf-lbl">学段</span>
     <div class="kw-sf-chips" data-sf-group="stage">
      <button type="button" class="kw-sf-chip ${!this.filters.stage ? 'on' : ''}" data-sf-k="stage" data-sf-v="">全部学段</button>
      ${(facets.stages || [])
       .map((st) => `<button type="button" class="kw-sf-chip ${this.filters.stage === st ? 'on' : ''}" data-sf-k="stage" data-sf-v="${esc(st)}">${esc(st)}</button>`)
       .join('')}
     </div>
    </div>
    <div class="kw-store-filter-row">
     <span class="kw-sf-lbl">学科</span>
     <div class="kw-sf-chips" data-sf-group="subject">
      <button type="button" class="kw-sf-chip ${!this.filters.subject ? 'on' : ''}" data-sf-k="subject" data-sf-v="">全部学科</button>
      ${(facets.subjects || [])
       .map((sb) => `<button type="button" class="kw-sf-chip ${this.filters.subject === sb ? 'on' : ''}" data-sf-k="subject" data-sf-v="${esc(sb)}">${esc(sb)}</button>`)
       .join('')}
     </div>
    </div>
    <div class="kw-store-filter-selects">
     <label class="kw-sf-sel-box">
      <span class="tiny">题型 / 标签</span>
      <select class="input" id="sfQtype">
       <option value="">全部题型</option>
       ${(facets.question_types || [])
        .map((x) => `<option value="${esc(x.id)}" ${this.filters.qtype === x.id ? 'selected' : ''}>${esc(x.label)}</option>`)
        .join('')}
      </select>
     </label>
     <label class="kw-sf-sel-box">
      <span class="tiny">难度</span>
      <select class="input" id="sfDiff">
       <option value="">全部难度</option>
       ${(facets.difficulties || [])
        .map((x) => `<option value="${esc(x.id)}" ${this.filters.difficulty === x.id ? 'selected' : ''}>${esc(x.label)}</option>`)
        .join('')}
      </select>
     </label>
     <label class="kw-sf-sel-box">
      <span class="tiny">语言</span>
      <select class="input" id="sfLang">
       <option value="">全部语言</option>
       ${(facets.languages || [])
        .map((x) => `<option value="${esc(x.id)}" ${this.filters.language === x.id ? 'selected' : ''}>${esc(x.label)}</option>`)
        .join('')}
      </select>
     </label>
     <label class="kw-sf-sel-box">
      <span class="tiny">来源性质</span>
      <select class="input" id="sfOrigin">
       <option value="">全部来源</option>
       ${(facets.origins || [])
        .map((x) => `<option value="${esc(x.id)}" ${this.filters.origin === x.id ? 'selected' : ''}>${esc(x.label)}</option>`)
        .join('')}
      </select>
     </label>
     <label class="kw-sf-sel-box">
      <span class="tiny">许可证</span>
      <select class="input" id="sfLicense">
       <option value="">全部许可</option>
       ${(facets.licenses || [])
        .map((lic) => `<option value="${esc(lic)}" ${this.filters.license === lic ? 'selected' : ''}>${esc(lic)}</option>`)
        .join('')}
      </select>
     </label>
     <label class="kw-sf-sel-box mobile-only-grid">
      <span class="tiny">排序方式</span>
      <select class="input" id="sfSortMob">
       <option value="recommended" ${this.filters.sort === 'recommended' ? 'selected' : ''}>${esc(t('store.sort_rec'))}</option>
       <option value="questions" ${this.filters.sort === 'questions' ? 'selected' : ''}>${esc(t('store.sort_cnt'))}</option>
       <option value="installed" ${this.filters.sort === 'installed' ? 'selected' : ''}>${esc(t('store.sort_inst'))}</option>
      </select>
     </label>
     ${hasAnyFilter ? `<button type="button" class="btn sm ghost" id="btnResetStoreFilters" style="align-self:flex-end">重置筛选</button>` : ''}
    </div>
   </div>`;

  this.root.innerHTML = `
   ${this._buildUnifiedTopbarHTML()}
   <div class="scroll-page kw-learn-page" data-edge-fade="y">
    <div class="page-wrap kw-store-wrap">
     <div class="kw-store-head">
      <div style="min-width:0;flex:1 1 280px">
       <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <h1 style="margin:0;font-size:${isMob ? '20px' : '23px'};line-height:1.25">${esc(t('store.title'))}</h1>
        <span id="storeHeadBadges" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap">${this._buildHeadBadgesHTML(d, items, stats)}</span>
       </div>
       <div class="tiny" style="margin-top:5px;line-height:1.55">
        ${esc(t('store.subtitle').includes('覆盖高中、大学') ? '收录幼儿园至考研竞赛全学段离线种子、开源题库讲义与基础文献参考箱，一键下载导入并完整保留许可证与署名。' : t('store.subtitle'))}
       </div>
      </div>
      <div class="kw-store-head-acts">
       ${
        (d.items || []).some((p) => !p.installed && p.kind !== 'link-only' && p.delivery !== 'link-only' && (p.recommended || p.offline_ready))
         ? `<button type="button" class="btn sm" id="btnInstallRecommendedPack" title="一键安装推荐离线种子包（最多 3 个）">推荐包一键装配</button>`
         : ''
       }
       <button type="button" class="btn sm ghost" id="btnOpenMiniStore" title="打开紧凑悬浮小窗快速浏览与下载">紧凑小窗</button>
       <button type="button" class="btn sm" id="btnOpenPublicExtract" title="从免登录公开教育网页或公开 PDF 合法抽题送入草稿箱">公开网页/PDF 抽题</button>
       <button type="button" class="btn sm" id="btnOpenSelectPicker" title="跨包按学科、难度、题型挑题合成一份题库">${esc(t('store.pick_questions'))}</button>
       <button type="button" class="btn sm primary" id="btnOpenUserImport">${esc(t('store.import_mine'))}</button>
       <button type="button" class="btn sm ghost" id="btnOpenRemoteCfg" title="配置远程目录索引 JSON 地址以扩展商城">${esc(t('store.remote_cfg'))}${(d.remote_indexes || []).length ? ` (${d.remote_indexes.length})` : ''}</button>
      </div>
     </div>

     <div id="storeBannersHost">${this._buildBannersHTML(d)}</div>

     <div class="kw-store-toolbar">
      <div class="seg kw-store-tabs" id="storeTabSeg" data-edge-fade="x">
       <button type="button" data-st="all" class="${this.tab === 'all' ? 'on' : ''}">${esc(t('store.tab_all'))}</button>
       <button type="button" data-st="quiz" class="${this.tab === 'quiz' ? 'on' : ''}">${esc(t('store.tab_quiz'))}</button>
       <button type="button" data-st="code-practice" class="${this.tab === 'code-practice' ? 'on' : ''}">${esc(t('store.tab_code'))}</button>
       <button type="button" data-st="docs" class="${this.tab === 'docs' ? 'on' : ''}">${esc(t('store.tab_docs'))}</button>
       <button type="button" data-st="link-only" class="${this.tab === 'link-only' ? 'on' : ''}">${esc(t('store.tab_links'))}</button>
       <button type="button" data-st="installed" class="${this.tab === 'installed' ? 'on' : ''}">${esc(t('store.tab_installed'))} (${d.installed_count || 0})</button>
      </div>

      <div class="kw-store-search-bar">
       <input class="input" id="storeSearchInp" value="${esc(this.filters.q)}" placeholder="${esc(t('store.search_ph'))}" autocomplete="off">
       <button type="button" class="btn sm kw-store-filter-toggle-btn ${activeCnt || this._mobFilterOpen ? 'on' : ''}" id="btnToggleMobFilter">${ICONS.filter}<span>筛选${activeCnt ? ` (${activeCnt})` : ''}</span></button>
       <div class="kw-store-sort-desktop hide-on-mobile">
        <select class="input" id="sfSort">
         <option value="recommended" ${this.filters.sort === 'recommended' ? 'selected' : ''}>${esc(t('store.sort_rec'))}</option>
         <option value="questions" ${this.filters.sort === 'questions' ? 'selected' : ''}>${esc(t('store.sort_cnt'))}</option>
         <option value="installed" ${this.filters.sort === 'installed' ? 'selected' : ''}>${esc(t('store.sort_inst'))}</option>
        </select>
       </div>
      </div>
     </div>

     ${renderFilterControls()}

     <div id="storeResultsHost" style="display:grid;grid-template-columns:minmax(0,1fr);gap:12px;min-width:0">
      ${this._buildResultsAreaHTML(d)}
     </div>
    </div>
   </div>
  `;

  enhanceSelects(this.root);
  this.bindEvents();
  if (prevScrollTop > 0) {
   const nextScroller = this.root.querySelector('.scroll-page');
   if (nextScroller) nextScroller.scrollTop = prevScrollTop;
  }
  if (focusSnap) {
   const nextInp = this.root.querySelector('#storeSearchInp');
   if (nextInp) {
    if (nextInp.value !== focusSnap.val) nextInp.value = focusSnap.val;
    nextInp.focus({ preventScroll: true });
    try {
     if (typeof focusSnap.selStart === 'number' && typeof focusSnap.selEnd === 'number') {
      nextInp.setSelectionRange(focusSnap.selStart, focusSnap.selEnd);
     }
    } catch {}
   }
  }
 }

 _renderCardHTML(it) {
  const isLink = it.kind === 'link-only' || it.delivery === 'link-only';
  const isQuiz = it.kind === 'quiz' || it.kind === 'code-practice';
  const canTranslate = !isLink && (it.delivery === 'builtin-seed' || it.delivery === 'builtin-app' || it.installed);
  const busy = this.busyPackIds.has(it.id);
  const countTxt = isQuiz
   ? it.question_count
     ? `${it.question_count} 题`
     : '远程题库'
   : it.kind === 'notes' || it.kind === 'worksheet' || it.kind === 'reference'
   ? it.doc_count
     ? `${it.doc_count} 篇`
     : isLink
     ? '文献直达'
     : '开放资料'
   : '外部站点';
  const sizeTxt = fmtSize(it.size_bytes);
  const licShort = String(it.license || '').split('（')[0].trim();
  const instCount = it.installed_info?.current_count ?? it.installed_info?.imported_count ?? it.installed_info?.item_count ?? it.installed_info?.imported;
  const isEmptyInstall = Boolean(it.installed && instCount !== undefined && Number(instCount) <= 0);
  const hasValidInstall = Boolean(it.installed && !isEmptyInstall);

  return `<article class="card kw-store-card ${hasValidInstall ? 'is-installed' : ''} ${isLink ? 'is-link-only' : ''}" data-pack-card="${esc(it.id)}">
   <div class="kw-sc-top">
    <div class="kw-sc-badges">
     <span class="chip ${KIND_TONES[it.kind] || ''}">${esc(KIND_LABELS[it.kind] || it.kind)}</span>
     ${it.recommended ? `<span class="chip accent">推荐</span>` : ''}
     ${hasValidInstall ? `<span class="chip ok">已下载</span>` : isEmptyInstall ? `<span class="chip warn">空记录待重导</span>` : ''}
     <span class="chip">${esc(ORIGIN_LABELS[it.origin] || it.origin)}</span>
     ${it.offline_ready ? `<span class="chip" title="随软件预置在本地，断网也可立即导入">离线可用</span>` : !isLink ? `<span class="chip" title="点击后从开放源站实时拉取">联网拉取</span>` : ''}
     ${it.sha256 ? `<span class="chip mono" title="已启用 SHA-256 完整性校验">SHA-256</span>` : ''}
    </div>
   </div>

   <h3 class="kw-sc-title" data-open-detail="${esc(it.id)}" title="点击查看详情、许可证与样例预览">${esc(it.title)}</h3>
   <p class="muted kw-sc-desc">${esc(it.description || '')}</p>

   <div class="kw-sc-tags">
    ${(it.stages || []).slice(0, 3).map((s) => `<span class="kw-sc-tag is-stage">${esc(s)}</span>`).join('')}
    ${(it.subjects || []).slice(0, 3).map((s) => `<span class="kw-sc-tag is-subj">${esc(s)}</span>`).join('')}
    ${(it.tags || []).slice(0, 2).map((t) => `<span class="kw-sc-tag">${esc(t)}</span>`).join('')}
   </div>

   <div class="kw-sc-meta">
    <span class="mono">${esc(countTxt)}${sizeTxt ? ` · ${esc(sizeTxt)}` : ''} · ${esc(LANG_LABELS[it.language] || it.language || '中文')}</span>
    <span class="kw-sc-lic" title="${esc(`${translateUiString(it.license || '')}${it.attribution ? ` · ${translateUiString(it.attribution)}` : ''}`)}">${esc(translateUiString(licShort))}${it.attribution ? ` · ${esc(translateUiString(String(it.attribution)).slice(0, 32))}` : ''}</span>
   </div>
   ${
    busy
     ? renderTransferBarHTML({
        label: hasValidInstall ? '正在同步更新资源包…' : '正在下载并写入本地库…',
        detail: sizeTxt || countTxt,
       })
     : ''
   }

   <div class="kw-sc-acts">
    <button type="button" class="btn sm ghost" data-open-detail="${esc(it.id)}">${esc(t('btn.details'))}</button>
    ${canTranslate ? `<button type="button" class="btn sm ghost" data-translate-pack="${esc(it.id)}" title="支持跟随偏好语言或任意自定义目标语言翻译">多语翻译</button>` : ''}
    <div style="display:flex;gap:6px;align-items:center;margin-left:auto;flex-wrap:wrap">
     ${
      isLink
       ? (() => {
          const safeUrl = safeHttpUrl(it.source_url);
          return safeUrl
           ? `<a class="btn sm primary" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">${esc(t('btn.visit_site'))}</a>`
           : `<button type="button" class="btn sm ghost" disabled>${esc(t('btn.visit_site'))}</button>`;
         })()
       : hasValidInstall
       ? `<button type="button" class="btn sm kw-store-act-slot" data-jump-target="${esc(it.id)}" data-target-type="${esc(it.installed_info?.target_type || (isQuiz ? 'question_set' : 'kb'))}" data-target-id="${esc(it.installed_info?.target_id || '')}">${esc(t('btn.use_now'))}</button>
          <button type="button" class="btn sm ghost kw-store-act-slot" data-install-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${busy ? `${renderSpinnerHTML('sm', '同步中')}<span>同步中…</span>` : esc(t('btn.sync_pack'))}</button>
          <button type="button" class="btn sm ghost danger" data-remove-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${esc(t('btn.remove'))}</button>`
       : `<button type="button" class="btn sm primary kw-store-act-slot" data-install-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${busy ? `${renderSpinnerHTML('sm', '下载导入中')}<span>下载导入中…</span>` : isEmptyInstall ? '重新下载导入' : isQuiz ? esc(t('btn.download_quiz')) : esc(t('btn.download_kb'))}</button>
          ${isEmptyInstall ? `<button type="button" class="btn sm ghost danger" data-remove-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>清理</button>` : ''}`
     }
    </div>
   </div>
  </article>`;
 }

 _resetStoreFilters() {
  this.filters = { q: '', stage: '', subject: '', difficulty: '', qtype: '', language: '', origin: '', license: '', sort: 'recommended' };
  this.tab = 'all';
  const inp = this.root?.querySelector('#storeSearchInp');
  if (inp) inp.value = '';
  this.loadCatalog();
 }

 _bindResultCardEvents(scope) {
  if (!scope) return;
  scope.querySelector('#btnEmptyResetStore')?.addEventListener('click', () => this._resetStoreFilters());

  scope.querySelectorAll('[data-open-detail]').forEach((el) => {
   el.onclick = () => this.openPackDetailModal(el.dataset.openDetail);
  });

  scope.querySelectorAll('[data-translate-pack]').forEach((el) => {
   el.onclick = () => this.openTranslatePackModal(el.dataset.translatePack);
  });

  scope.querySelectorAll('[data-install-pack]').forEach((btn) => {
   btn.onclick = () => this.handleInstallPack(btn.dataset.installPack, this._miniCallbacks?.onInstalled || null);
  });

  scope.querySelectorAll('[data-remove-pack]').forEach((btn) => {
   btn.onclick = () => this.openRemoveConfirmModal(btn.dataset.removePack);
  });

  scope.querySelectorAll('[data-jump-target]').forEach((btn) => {
   btn.onclick = async () => {
    const ttype = btn.dataset.targetType;
    const tid = btn.dataset.targetId || '';
    const inMini = Boolean(this._miniHost?.classList.contains('is-open') && this._miniHost.contains(btn));
    if (inMini) {
     const cbSet = this._miniCallbacks?.onUseQuestionSet;
     this.closeMiniWindow();
     if (ttype === 'kb') {
      this.app.switchView('studio', tid ? { tab: 'kb', targetId: tid } : 'kb');
     } else if (cbSet) {
      await cbSet(tid);
     } else {
      this.app.learn.tab = 'practice';
      this.app.switchView('learn', tid ? { setId: tid } : null);
     }
     return;
    }
    if (ttype === 'kb') {
     this.app.switchView('studio', tid ? { tab: 'kb', targetId: tid } : 'kb');
    } else {
     this.app.learn.tab = 'practice';
     this.app.switchView('learn', tid ? { setId: tid } : null);
    }
   };
  });
 }

 async openMiniWindow({ initialTab = 'quiz', anchorEl = null, onUseQuestionSet = null, onInstalled = null } = {}) {
  clearTimeout(this._miniCloseTimer);
  this._miniCallbacks = { onUseQuestionSet, onInstalled };
  this._miniAnchorEl = anchorEl || document.getElementById('btnLearnOpenStore') || null;
  this._miniExpandedId = null;
  this._miniSelectedIdx = -1;
  this._miniHasEntered = false;
  if (initialTab) this.tab = initialTab;
  this._ensureMiniHost();
  this._miniHost.classList.remove('is-closing', 'is-fullscreen');
  this._miniFull = false;
  this._miniHost.classList.add('is-open');
  this._renderMiniShell();
  this._positionMiniPanel();
  this._bindMiniGlobalListeners();
  await this.loadCatalog({ preserveShell: true });
  this._patchMiniWindowInPlace();
 }

 closeMiniWindow() {
  const host = this._miniHost;
  if (!host || !host.classList.contains('is-open')) return;
  this._unbindMiniGlobalListeners();
  const reduced = isReducedMotion();
  host.classList.add('is-closing');
  clearTimeout(this._miniCloseTimer);
  this._miniCloseTimer = setTimeout(() => {
   host.classList.remove('is-open', 'is-closing', 'is-fullscreen');
   const panel = host.querySelector('#miniStorePanel');
   if (panel) {
    panel.style.removeProperty('transform');
    panel.style.removeProperty('--mini-store-h');
   }
  }, reduced ? 120 : 180);
 }

 _bindMiniGlobalListeners() {
  this._unbindMiniGlobalListeners();
  this._miniResizeHandler = () => this._positionMiniPanel();
  window.addEventListener('resize', this._miniResizeHandler, { passive: true });
  this._miniKeyHandler = (e) => {
   if (!this._miniHost?.classList.contains('is-open')) return;
   if (e.key === 'Escape') {
    e.preventDefault();
    this.closeMiniWindow();
    return;
   }
   if ((window.innerWidth || 1280) <= 860) return;
   const rows = Array.from(this._miniHost.querySelectorAll('.kw-ms-row'));
   if (!rows.length) return;
   if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const step = e.key === 'ArrowDown' ? 1 : -1;
    const next = this._miniSelectedIdx < 0 ? (step > 0 ? 0 : rows.length - 1) : (this._miniSelectedIdx + step + rows.length) % rows.length;
    this._selectMiniRowIndex(next);
   } else if (e.key === 'Enter' && !e.isComposing && this._miniSelectedIdx >= 0 && document.activeElement?.id !== 'miniStoreSearchInp') {
    const row = rows[this._miniSelectedIdx];
    if (row) {
     e.preventDefault();
     this._toggleMiniRowExpand(row.dataset.packId);
    }
   }
  };
  window.addEventListener('keydown', this._miniKeyHandler);
 }

 _unbindMiniGlobalListeners() {
  if (this._miniResizeHandler) {
   window.removeEventListener('resize', this._miniResizeHandler);
   this._miniResizeHandler = null;
  }
  if (this._miniKeyHandler) {
   window.removeEventListener('keydown', this._miniKeyHandler);
   this._miniKeyHandler = null;
  }
 }

 _positionMiniPanel() {
  const host = this._miniHost;
  const panel = host?.querySelector('#miniStorePanel');
  if (!panel) return;
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  if (vw <= 860) {
   panel.style.removeProperty('top');
   panel.style.removeProperty('left');
   panel.style.removeProperty('right');
   panel.style.removeProperty('width');
   panel.style.removeProperty('max-height');
   return;
  }
  const w = Math.min(440, Math.max(320, vw - 24));
  const anchor = this._miniAnchorEl && document.body.contains(this._miniAnchorEl) ? this._miniAnchorEl : document.getElementById('btnLearnOpenStore');
  let top = 58;
  let left = vw - w - 16;
  if (anchor) {
   const r = anchor.getBoundingClientRect();
   if (r.width > 0 && r.height > 0) {
    top = Math.round(r.bottom + 8);
    left = Math.round(r.right - w);
   }
  }
  left = Math.max(12, Math.min(vw - w - 12, left));
  top = Math.max(12, Math.min(vh - 280, top));
  const maxH = Math.min(488, Math.max(260, vh - top - 16));
  panel.style.top = `${top}px`;
  panel.style.left = `${left}px`;
  panel.style.right = 'auto';
  panel.style.width = `${w}px`;
  panel.style.maxHeight = `${maxH}px`;
 }

 _selectMiniRowIndex(idx) {
  const host = this._miniHost;
  if (!host) return;
  const rows = Array.from(host.querySelectorAll('.kw-ms-row'));
  this._miniSelectedIdx = idx;
  rows.forEach((r, i) => r.classList.toggle('is-selected', i === idx));
  rows[idx]?.scrollIntoView({ block: 'nearest' });
 }

 _toggleMiniRowExpand(packId) {
  const host = this._miniHost;
  if (!host || !packId) return;
  const nextId = this._miniExpandedId === packId ? null : packId;
  this._miniExpandedId = nextId;
  host.querySelectorAll('.kw-ms-row').forEach((row) => {
   const isExp = row.dataset.packId === nextId;
   row.classList.toggle('is-expanded', isExp);
   const btn = row.querySelector('.kw-ms-row-btn');
   if (btn) btn.setAttribute('aria-expanded', isExp ? 'true' : 'false');
  });
 }

 _statusMarkHTML(state = 'pending', label = '') {
  if (state === 'running') {
   return `<span class="kw-sm is-running" title="${esc(label || '下载导入中')}" aria-label="${esc(label || '下载导入中')}">
    <svg class="kw-sm-svg" viewBox="0 0 18 18" fill="none" aria-hidden="true">
     <circle class="kw-sm-track" cx="9" cy="9" r="6.75" stroke-width="1.35"></circle>
     <circle class="kw-sm-arc" cx="9" cy="9" r="6.75" stroke-width="1.4" stroke-linecap="round" pathLength="100"></circle>
    </svg>
   </span>`;
  }
  if (state === 'done') {
   return `<span class="kw-sm is-done" title="${esc(label || '已下载')}" aria-label="${esc(label || '已下载')}">
    <svg viewBox="0 0 18 18" fill="none" aria-hidden="true">
     <circle class="kw-sm-ring" cx="9" cy="9" r="6.75" stroke-width="1.35"></circle>
     <path class="kw-sm-check" d="M5.7 9.2l2.2 2.2 4.4-4.6" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" pathLength="100"></path>
    </svg>
   </span>`;
  }
  return `<span class="kw-sm is-pending" title="${esc(label || '未下载')}" aria-label="${esc(label || '未下载')}">
   <svg viewBox="0 0 18 18" fill="none" aria-hidden="true">
    <circle class="kw-sm-dash" cx="9" cy="9" r="6.75" stroke-width="1.3" stroke-dasharray="2.4 2.4"></circle>
   </svg>
  </span>`;
 }

 _miniKindIconHTML(kind, isLink = false) {
  if (kind === 'code-practice') return ICONS.code || '';
  if (kind === 'notes' || kind === 'worksheet') return ICONS.navNotes || '';
  if (kind === 'reference') return isLink ? (ICONS.link || '') : (ICONS.navNotes || '');
  if (kind === 'link-only') return ICONS.link || '';
  return ICONS.modeQuiz || ICONS.navLearn || '';
 }

 _renderMiniRowHTML(it, idx, animateEnter) {
  const isLink = it.kind === 'link-only' || it.delivery === 'link-only';
  const isQuiz = it.kind === 'quiz' || it.kind === 'code-practice';
  const busy = this.busyPackIds.has(it.id);
  const instCount = it.installed_info?.current_count ?? it.installed_info?.imported_count ?? it.installed_info?.item_count ?? it.installed_info?.imported;
  const isEmptyInstall = Boolean(it.installed && instCount !== undefined && Number(instCount) <= 0);
  const hasValidInstall = Boolean(it.installed && !isEmptyInstall);
  const statusState = busy ? 'running' : hasValidInstall ? 'done' : 'pending';
  const countTxt = isQuiz
   ? it.question_count
     ? `${it.question_count} 题`
     : '远程题库'
   : it.kind === 'notes' || it.kind === 'worksheet' || it.kind === 'reference'
   ? it.doc_count
     ? `${it.doc_count} 篇`
     : isLink
     ? '文献直达'
     : '开放资料'
   : '外链';
  const sizeTxt = fmtSize(it.size_bytes);
  const licShort = String(it.license || '').split('（')[0].trim();
  const originTxt = ORIGIN_LABELS[it.origin] || it.origin || '';
  const allTags = [...(it.stages || []), ...(it.subjects || []), ...(it.tags || [])].filter(Boolean);
  const uniqTags = Array.from(new Set(allTags));
  const shownTags = uniqTags.slice(0, 3);
  const extraTags = Math.max(0, uniqTags.length - 3);
  const isExp = this._miniExpandedId === it.id;
  const enterAttr = animateEnter && idx < 6 ? `data-ms-enter="1" style="--row-i:${idx}"` : '';

  return `<div class="kw-ms-row ${isExp ? 'is-expanded' : ''} ${hasValidInstall ? 'is-installed' : ''}" data-pack-id="${esc(it.id)}" data-row-idx="${idx}" ${enterAttr}>
   <button type="button" class="kw-ms-row-btn" aria-expanded="${isExp ? 'true' : 'false'}" data-ms-toggle="${esc(it.id)}">
    <span class="kw-ms-ico" aria-hidden="true">${this._miniKindIconHTML(it.kind, isLink)}</span>
    <span class="kw-ms-main">
     <span class="kw-ms-title">${esc(it.title)}</span>
     <span class="kw-ms-meta">${esc(KIND_LABELS[it.kind] || it.kind)} · <span class="kw-num">${esc(countTxt)}</span>${originTxt ? ` · ${esc(originTxt)}` : ''}</span>
    </span>
    <span class="kw-ms-right">
     ${this._statusMarkHTML(statusState, busy ? '下载导入中' : hasValidInstall ? '已下载' : isLink ? '外部站点' : '未下载')}
     <span class="kw-ms-chev" aria-hidden="true">${ICONS.chevDown || ''}</span>
    </span>
   </button>
   <div class="kw-ms-detail">
    <div class="kw-ms-detail-inner">
     ${it.description ? `<p class="kw-ms-desc">${esc(it.description)}</p>` : ''}
     ${
      shownTags.length
       ? `<div class="kw-ms-tags">
          ${shownTags.map((t) => `<span class="kw-ms-tag">${esc(t)}</span>`).join('')}
          ${extraTags ? `<span class="kw-ms-tag is-more">+${extraTags}</span>` : ''}
         </div>`
       : ''
     }
     <div class="kw-ms-submeta">
      ${sizeTxt ? `<span class="kw-num">${esc(sizeTxt)}</span> · ` : ''}${esc(LANG_LABELS[it.language] || it.language || '中文')}${licShort ? ` · 许可 ${esc(translateUiString(licShort))}` : ''}
     </div>
     <div class="kw-ms-acts">
      ${
       isLink
        ? (() => {
           const safeUrl = safeHttpUrl(it.source_url);
           return safeUrl
            ? `<a class="btn sm primary" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">前往原站 ↗</a>`
            : `<button type="button" class="btn sm ghost" disabled>前往原站 ↗</button>`;
          })()
        : hasValidInstall
        ? `<button type="button" class="btn sm primary" data-jump-target="${esc(it.id)}" data-target-type="${esc(it.installed_info?.target_type || (isQuiz ? 'question_set' : 'kb'))}" data-target-id="${esc(it.installed_info?.target_id || '')}">去练习 →</button>
           <button type="button" class="btn sm ghost" data-install-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${busy ? '同步中…' : '同步'}</button>
           <button type="button" class="btn sm ghost danger" data-remove-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>移除</button>`
        : `<button type="button" class="btn sm primary" data-install-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${busy ? '下载中…' : isQuiz ? '加入练习' : '加入知识库'}</button>`
      }
      <button type="button" class="btn sm ghost" data-open-detail="${esc(it.id)}" style="margin-left:auto">详情</button>
     </div>
    </div>
   </div>
  </div>`;
 }

 _buildMiniListHTML(d) {
  const items = d.items || [];
  if (d.error) {
   return `<div class="kw-ms-empty">
    <div>${esc(d.error)}</div>
    <div class="tiny" style="margin-top:4px">启动本地后端服务后可浏览并导入开放题库与讲义。</div>
   </div>`;
  }
  if (!items.length) {
   const hasFilter = Boolean(this.filters.q.trim() || this.filters.subject || this.tab !== 'all');
   return `<div class="kw-ms-empty">
    <div>没有找到匹配的资料</div>
    ${hasFilter ? `<button type="button" class="btn sm" id="btnEmptyResetStore" style="margin-top:8px">重置筛选</button>` : ''}
   </div>`;
  }
  const animateEnter = !this._miniHasEntered;
  return `<div class="kw-ms-list" role="list">
   ${items.map((it, idx) => this._renderMiniRowHTML(it, idx, animateEnter)).join('')}
  </div>`;
 }

 _ensureMiniHost() {
  if (this._miniHost && document.body.contains(this._miniHost)) return this._miniHost;
  const host = document.createElement('div');
  host.id = 'kwMiniStoreHost';
  host.className = 'kw-mini-store-host';
  document.body.appendChild(host);
  this._miniHost = host;
  return host;
 }

 _miniTabLabels(installedCount = 0) {
  const isZh = t('store.tab_all') === '全部';
  if (isZh) {
   return {
    all: '全部',
    quiz: '题库',
    'code-practice': '编程',
    docs: '讲义',
    'link-only': '外链',
    installed: `已下(${installedCount})`,
   };
  }
  return {
   all: t('store.tab_all'),
   quiz: t('store.tab_quiz'),
   'code-practice': t('store.tab_code'),
   docs: t('store.tab_docs'),
   'link-only': t('store.tab_links'),
   installed: `${t('store.tab_installed')}(${installedCount})`,
  };
 }

 _renderMiniStageChips(stageHost, stages) {
  if (!stageHost) return;
  if (!stages.length) {
   stageHost.classList.add('hidden');
   return;
  }
  stageHost.classList.remove('hidden');
  stageHost.innerHTML = `
   <button type="button" class="kw-sf-chip ${!this.filters.stage ? 'on' : ''}" data-ms-stage="">全学段</button>
   ${stages.map((st) => `<button type="button" class="kw-sf-chip ${this.filters.stage === st ? 'on' : ''}" data-ms-stage="${esc(st)}">${esc(st)}</button>`).join('')}
  `;
  stageHost.querySelectorAll('[data-ms-stage]').forEach((btn) => {
   btn.onclick = () => {
    const v = btn.dataset.msStage || '';
    this.filters.stage = this.filters.stage === v ? '' : v;
    this.loadCatalog({ preserveShell: true });
   };
  });
 }

 _renderMiniShell() {
  this._ensureScopedStyles();
  const host = this._ensureMiniHost();
  const d = this.data || { items: [], facets: {}, stats: {} };
  const stages = d.facets?.stages || [];
  const subjects = d.facets?.subjects || [];
  const tabLbls = this._miniTabLabels(d.installed_count || 0);
  host.innerHTML = `
   <div class="kw-mini-store-backdrop" id="miniStoreBackdrop"></div>
   <aside class="kw-mini-store-panel" id="miniStorePanel" role="dialog" aria-label="${esc(t('store.title'))}">
    <div class="kw-mini-store-handle" id="miniStoreHandle"><span class="handle-bar"></span></div>
    <div class="kw-mini-store-head">
     <div class="kw-mini-store-head-left">
      <b style="font-size:14px">${esc(t('store.title'))}</b>
      <span class="tiny kw-num" id="miniStoreCountTxt">${(d.items || []).length ? `${(d.items || []).length} 项` : ''}</span>
     </div>
     <div class="kw-mini-store-head-right">
      <button type="button" class="btn sm ghost" id="btnMiniStoreFull" title="展开完整资料商城（支持全学段与多维筛选）">完整 ↗</button>
      <button type="button" class="icon-btn" id="btnMiniStoreClose" aria-label="关闭资料小窗" title="关闭 (Esc)">${ICONS.close || '✕'}</button>
     </div>
    </div>

    <div class="kw-mini-store-quickbar">
     <button type="button" class="btn sm ghost" id="btnMiniStoreExtract" title="免登录公开网页或公开 PDF 抽题入草稿箱">网页/PDF抽题</button>
     <button type="button" class="btn sm ghost" id="btnMiniStoreSelect" title="跨包按学科/题型/难度挑题">${esc(t('store.pick_questions'))}</button>
     <button type="button" class="btn sm ghost" id="btnMiniStoreUserImp" title="导入本地题库或讲义">${esc(t('learn.import_q'))}</button>
     <button type="button" class="btn sm ghost" id="btnMiniStoreRemote" title="配置远程目录地址">${esc(t('store.remote_cfg'))}</button>
    </div>

    <div class="kw-mini-store-toolbar">
     <div class="seg kw-store-tabs" id="miniStoreTabSeg" role="tablist" data-edge-fade="x">
      <button type="button" data-mst="all" class="${this.tab === 'all' ? 'on' : ''}">${esc(tabLbls.all)}</button>
      <button type="button" data-mst="quiz" class="${this.tab === 'quiz' ? 'on' : ''}">${esc(tabLbls.quiz)}</button>
      <button type="button" data-mst="code-practice" class="${this.tab === 'code-practice' ? 'on' : ''}">${esc(tabLbls['code-practice'])}</button>
      <button type="button" data-mst="docs" class="${this.tab === 'docs' ? 'on' : ''}">${esc(tabLbls.docs)}</button>
      <button type="button" data-mst="link-only" class="${this.tab === 'link-only' ? 'on' : ''}">${esc(tabLbls['link-only'])}</button>
      <button type="button" data-mst="installed" class="${this.tab === 'installed' ? 'on' : ''}">${esc(tabLbls.installed)}</button>
     </div>
     <div class="kw-mini-store-search">
      <input class="input" id="miniStoreSearchInp" value="${esc(this.filters.q)}" placeholder="搜全学段题库、文献参考箱或讲义…" autocomplete="off">
      ${this.filters.q || this.filters.subject || this.filters.stage ? `<button type="button" class="btn sm ghost" id="btnMiniStoreReset">重置</button>` : ''}
     </div>
     <div class="kw-sf-chips kw-mini-stage-chips hidden" id="miniStoreStageChips" data-edge-fade="x"></div>
     ${
      subjects.length
       ? `<div class="kw-sf-chips kw-mini-subj-chips" id="miniStoreSubjChips" data-edge-fade="x">
          <button type="button" class="kw-sf-chip ${!this.filters.subject ? 'on' : ''}" data-ms-subj="">全部学科</button>
          ${subjects.map((sb) => `<button type="button" class="kw-sf-chip ${this.filters.subject === sb ? 'on' : ''}" data-ms-subj="${esc(sb)}">${esc(sb)}</button>`).join('')}
         </div>`
       : `<div class="kw-sf-chips kw-mini-subj-chips hidden" id="miniStoreSubjChips" data-edge-fade="x"></div>`
     }
    </div>

    <div class="kw-ms-scroll-wrap">
     <div class="kw-mini-store-body" id="miniStoreResultsHost" data-edge-fade="y">
      ${this.data ? this._buildMiniListHTML(d) : `<div class="kw-ms-empty">${renderLoadingInlineHTML('正在加载资料目录…')}</div>`}
     </div>
    </div>
   </aside>
  `;
  this._renderMiniStageChips(host.querySelector('#miniStoreStageChips'), stages);
  if (this.data?.items?.length) this._miniHasEntered = true;
  this._bindMiniShellEvents();
 }

 _patchMiniWindowInPlace() {
  const host = this._miniHost;
  if (!host || !host.classList.contains('is-open')) return;
  if (!host.querySelector('#miniStorePanel')) {
   this._renderMiniShell();
   return;
  }
  const d = this.data || { items: [], facets: {}, stats: {} };
  if (d.offlineMobile) {
   const resBox = host.querySelector('#miniStoreResultsHost');
   if (resBox) {
    resBox.innerHTML = `<div class="kw-ms-empty">
     <b>当前手机处于离线模式</b>
     <div class="tiny" style="margin-top:4px">连上电脑端知络后，可一键导入开放题库。</div>
     <button type="button" class="btn sm primary" id="btnMiniGoSync" style="margin-top:10px">去连接电脑 →</button>
    </div>`;
    resBox.querySelector('#btnMiniGoSync')?.addEventListener('click', () => {
     this.closeMiniWindow();
     this.app.switchView('studio', 'sync');
    });
   }
   return;
  }
  const cntTxt = host.querySelector('#miniStoreCountTxt');
  if (cntTxt) cntTxt.textContent = (d.items || []).length ? `${(d.items || []).length} 项` : '';
  const instBtn = host.querySelector('#miniStoreTabSeg [data-mst="installed"]');
  const tabLbls = this._miniTabLabels(d.installed_count || 0);
  if (instBtn) instBtn.textContent = tabLbls.installed;
  host.querySelectorAll('#miniStoreTabSeg [data-mst]').forEach((b) => {
   b.classList.toggle('on', b.dataset.mst === this.tab);
  });
  this._renderMiniStageChips(host.querySelector('#miniStoreStageChips'), d.facets?.stages || []);
  const subjHost = host.querySelector('#miniStoreSubjChips');
  const subjects = d.facets?.subjects || [];
  if (subjHost) {
   if (subjects.length) {
    subjHost.classList.remove('hidden');
    subjHost.innerHTML = `
     <button type="button" class="kw-sf-chip ${!this.filters.subject ? 'on' : ''}" data-ms-subj="">全部学科</button>
     ${subjects.map((sb) => `<button type="button" class="kw-sf-chip ${this.filters.subject === sb ? 'on' : ''}" data-ms-subj="${esc(sb)}">${esc(sb)}</button>`).join('')}
    `;
    subjHost.querySelectorAll('[data-ms-subj]').forEach((btn) => {
     btn.onclick = () => {
      const v = btn.dataset.msSubj || '';
      this.filters.subject = this.filters.subject === v ? '' : v;
      this.loadCatalog({ preserveShell: true });
     };
    });
   } else {
    subjHost.classList.add('hidden');
   }
  }
  const resultsHost = host.querySelector('#miniStoreResultsHost');
  if (resultsHost) {
   // FLIP：记录已有行位置，更新后为保留行平滑让位、为新增行做轻柔进入
   const prevTops = new Map();
   if (this._miniHasEntered) {
    resultsHost.querySelectorAll('.kw-ms-row[data-pack-id]').forEach((r) => {
     prevTops.set(r.dataset.packId, r.getBoundingClientRect().top);
    });
   }
   const wasFirst = !this._miniHasEntered;
   resultsHost.innerHTML = this._buildMiniListHTML(d);
   if ((d.items || []).length) this._miniHasEntered = true;
   this._bindMiniRowEvents(resultsHost);

   const reduced = isReducedMotion();
   if (!wasFirst && !reduced && prevTops.size > 0) {
    const rows = resultsHost.querySelectorAll('.kw-ms-row[data-pack-id]');
    let newCount = 0;
    rows.forEach((row) => {
     const id = row.dataset.packId;
     if (prevTops.has(id)) {
      const dy = prevTops.get(id) - row.getBoundingClientRect().top;
      if (Math.abs(dy) > 1 && Math.abs(dy) < 420) {
       row.animate(
        [{ transform: `translateY(${dy}px)` }, { transform: 'translateY(0)' }],
        { duration: 240, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
       );
      }
     } else if (newCount < 8) {
      newCount++;
      row.animate(
       [
        { opacity: 0, transform: 'translateY(8px) scale(0.96)' },
        { opacity: 1, transform: 'translateY(0) scale(1)' },
       ],
       { duration: 320, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
      );
     }
    });
   }
  }
 }

 _bindMiniRowEvents(scope) {
  if (!scope) return;
  this._bindResultCardEvents(scope);
  scope.querySelectorAll('[data-ms-toggle]').forEach((btn) => {
   btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const id = btn.dataset.msToggle;
    const row = btn.closest('.kw-ms-row');
    if (row) this._miniSelectedIdx = Number(row.dataset.rowIdx ?? -1);
    this._toggleMiniRowExpand(id);
   });
  });
 }

 _bindMiniShellEvents() {
  const host = this._miniHost;
  if (!host) return;
  host.querySelector('#miniStoreBackdrop')?.addEventListener('click', () => this.closeMiniWindow());
  host.querySelector('#btnMiniStoreClose')?.addEventListener('click', () => this.closeMiniWindow());
  host.querySelector('#btnMiniStoreExtract')?.addEventListener('click', () => {
   this.openPublicExtractModal();
  });
  host.querySelector('#btnMiniStoreSelect')?.addEventListener('click', () => {
   this.openSelectModal();
  });
  host.querySelector('#btnMiniStoreRemote')?.addEventListener('click', () => {
   this.openRemoteConfigModal();
  });
  host.querySelector('#btnMiniStoreUserImp')?.addEventListener('click', () => {
   this.openUserImportModal();
  });
  host.querySelector('#btnMiniStoreFull')?.addEventListener('click', () => {
   this.closeMiniWindow();
   this.app.switchView('store', { fullView: true, tab: this.tab });
  });
  host.querySelector('#btnMiniStoreReset')?.addEventListener('click', () => {
   this._resetStoreFilters();
   const inp = host.querySelector('#miniStoreSearchInp');
   if (inp) inp.value = '';
  });
  host.querySelector('#miniStoreTabSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-mst]');
   if (!b) return;
   this.tab = b.dataset.mst;
   this.loadCatalog({ preserveShell: true });
  });
  host.querySelectorAll('[data-ms-subj]').forEach((btn) => {
   btn.onclick = () => {
    const v = btn.dataset.msSubj || '';
    this.filters.subject = this.filters.subject === v ? '' : v;
    this.loadCatalog({ preserveShell: true });
   };
  });

  const inp = host.querySelector('#miniStoreSearchInp');
  if (inp) {
   let composing = false;
   inp.addEventListener('compositionstart', () => {
    composing = true;
    clearTimeout(this._searchTimer);
   });
   inp.addEventListener('compositionend', () => {
    composing = false;
    this.filters.q = inp.value;
    clearTimeout(this._searchTimer);
    this._searchTimer = setTimeout(() => this.loadCatalog({ preserveShell: true }), 180);
   });
   inp.addEventListener('input', (e) => {
    this.filters.q = inp.value;
    if (composing || e.isComposing) return;
    clearTimeout(this._searchTimer);
    this._searchTimer = setTimeout(() => this.loadCatalog({ preserveShell: true }), 220);
   });
   inp.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !composing && !e.isComposing) {
     clearTimeout(this._searchTimer);
     this.filters.q = inp.value;
     this.loadCatalog({ preserveShell: true });
    } else if (e.key === 'Escape') {
     this.closeMiniWindow();
    }
   });
  }

  // 手机端底部面板下拉关闭：两档吸附（展开 62dvh / 收起），松手缓动 --ease-out 无回弹
  const handle = host.querySelector('#miniStoreHandle');
  const panel = host.querySelector('#miniStorePanel');
  if (handle && panel) {
   handle.addEventListener('pointerdown', (e) => {
    if ((window.innerWidth || 1280) > 860) return;
    const startY = e.clientY;
    const startT = performance.now();
    let dy = 0;
    let dragged = false;
    panel.style.transition = 'none';
    handle.setPointerCapture?.(e.pointerId);
    const onMove = (ev) => {
     dy = Math.max(0, ev.clientY - startY);
     if (!dragged && dy > 4) dragged = true;
     if (!dragged) return;
     panel.style.transform = `translateY(${dy}px)`;
    };
    const onUp = (ev) => {
     handle.releasePointerCapture?.(ev.pointerId);
     handle.removeEventListener('pointermove', onMove);
     handle.removeEventListener('pointerup', onUp);
     handle.removeEventListener('pointercancel', onUp);
     const dt = Math.max(16, performance.now() - startT);
     const velocity = dy / dt;
     panel.style.transition = '';
     if (dragged && (dy > 80 || velocity > 0.38)) {
      this.closeMiniWindow();
     } else {
      panel.style.transform = '';
     }
    };
    handle.addEventListener('pointermove', onMove);
    handle.addEventListener('pointerup', onUp);
    handle.addEventListener('pointercancel', onUp);
   });
  }

  this._bindMiniRowEvents(host.querySelector('#miniStoreResultsHost') || host);
 }

 bindEvents() {
  this._bindTopbarNavEvents();
  this.root.querySelector('#storeTabSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-st]');
   if (!b) return;
   this.tab = b.dataset.st;
   this.loadCatalog({ preserveShell: true });
  });

  const searchInp = this.root.querySelector('#storeSearchInp');
  if (searchInp) {
   searchInp.addEventListener('compositionstart', () => {
    this._isComposing = true;
    clearTimeout(this._searchTimer);
   });
   searchInp.addEventListener('compositionend', () => {
    this._isComposing = false;
    this.filters.q = searchInp.value;
    clearTimeout(this._searchTimer);
    this._searchTimer = setTimeout(() => this.loadCatalog({ preserveShell: true }), 180);
   });
   searchInp.addEventListener('input', (e) => {
    this.filters.q = searchInp.value;
    if (this._isComposing || e.isComposing) return;
    clearTimeout(this._searchTimer);
    this._searchTimer = setTimeout(() => this.loadCatalog({ preserveShell: true }), 220);
   });
   searchInp.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !this._isComposing && !e.isComposing) {
     clearTimeout(this._searchTimer);
     this.filters.q = searchInp.value;
     this.loadCatalog({ preserveShell: true });
    }
   });
  }

  this.root.querySelector('#btnToggleMobFilter')?.addEventListener('click', () => {
   this._mobFilterOpen = !this._mobFilterOpen;
   this.render();
  });
  this.root.querySelector('#btnCloseStoreFilter')?.addEventListener('click', () => {
   this._mobFilterOpen = false;
   this.render();
  });
  this.root.querySelector('#btnStoreClearFilters')?.addEventListener('click', () => {
   this.filters = { ...this.filters, stage: '', subject: '', difficulty: '', qtype: '', language: '', origin: '', license: '' };
   this._mobFilterOpen = false;
   this.loadCatalog();
  });

  this.root.querySelectorAll('[data-sf-k]').forEach((btn) => {
   btn.onclick = () => {
    const k = btn.dataset.sfK;
    const v = btn.dataset.sfV || '';
    this.filters[k] = this.filters[k] === v ? '' : v;
    this.loadCatalog();
   };
  });

  const bindSel = (id, key) => {
   const el = this.root.querySelector(id);
   if (el) {
    el.onchange = () => {
     this.filters[key] = el.value;
     this.loadCatalog({ preserveShell: key === 'sort' });
    };
   }
  };
  bindSel('#sfQtype', 'qtype');
  bindSel('#sfDiff', 'difficulty');
  bindSel('#sfLang', 'language');
  bindSel('#sfOrigin', 'origin');
  bindSel('#sfLicense', 'license');
  bindSel('#sfSort', 'sort');
  bindSel('#sfSortMob', 'sort');

  this.root.querySelector('#btnResetStoreFilters')?.addEventListener('click', () => this._resetStoreFilters());

  this.root.querySelector('#btnInstallRecommendedPack')?.addEventListener('click', (e) => {
   this.handleInstallRecommendedPacks(e.currentTarget);
  });
  this.root.querySelector('#btnOpenMiniStore')?.addEventListener('click', (e) => {
   this.openMiniWindow({ initialTab: this.tab || 'all', anchorEl: e.currentTarget });
  });
  this.root.querySelector('#btnOpenPublicExtract')?.addEventListener('click', () => this.openPublicExtractModal());
  this.root.querySelector('#btnOpenSelectPicker')?.addEventListener('click', () => this.openSelectModal());
  this.root.querySelector('#btnOpenUserImport')?.addEventListener('click', () => this.openUserImportModal());
  this.root.querySelector('#btnOpenRemoteCfg')?.addEventListener('click', () => this.openRemoteConfigModal());
  this._bindUpgradeBannerEvents();

  this._bindResultCardEvents(this.root.querySelector('#storeResultsHost') || this.root);
 }

 async handleInstallRecommendedPacks(btn) {
  const candidates = (this.data?.items || [])
   .filter((p) => !p.installed && p.kind !== 'link-only' && p.delivery !== 'link-only' && (p.recommended || p.offline_ready))
   .sort((a, b) => Number(Boolean(b.recommended)) - Number(Boolean(a.recommended)) || Number(Boolean(b.offline_ready)) - Number(Boolean(a.offline_ready)))
   .slice(0, 3);
  if (!candidates.length) {
   toast('推荐资源包均已装配完成', '✓', 2600);
   return;
  }
  if (btn) {
   const w = btn.getBoundingClientRect().width;
   if (w > 0) btn.style.minWidth = `${Math.ceil(w)}px`;
   btn.disabled = true;
  }
  let okCount = 0;
  try {
   for (let i = 0; i < candidates.length; i += 1) {
    const pack = candidates[i];
    if (btn) btn.textContent = `装配中 ${i + 1}/${candidates.length}…`;
    if (this.busyPackIds.has(pack.id)) continue;
    this.busyPackIds.add(pack.id);
    try {
     await api.post(`/api/store/packs/${encodeURIComponent(pack.id)}/install`, {});
     okCount += 1;
    } catch {
     // Continue remaining packs even if one fails.
    } finally {
     this.busyPackIds.delete(pack.id);
    }
   }
   if (okCount > 0) {
    if (btn) flashButtonConfirm(btn, `已装配 ${okCount} 个`, { durationMs: 1800 });
    toast(`已一键装配 ${okCount} 个推荐资源包，前往刷题或资料库即可使用`, '✓', 4000);
    await this.app.chat?.refreshMeta?.().catch(() => {});
   } else {
    toast('推荐包装配未成功，请稍后单独重试', '△', 3600);
   }
  } finally {
   await this.loadCatalog({ preserveShell: false });
  }
 }

 async handleInstallPack(packId, onDone = null) {
  if (!packId || this.busyPackIds.has(packId)) return;
  this.busyPackIds.add(packId);
  if (this.root?.querySelector('#storeResultsHost')) this._patchResultsInPlace();
  else this.render();
  try {
   const res = await api.post(`/api/store/packs/${encodeURIComponent(packId)}/install`, {});
   const unit = res.target_type === 'kb' ? '篇资料' : '道题';
   const dest = res.target_type === 'kb' ? '参考资料库' : '练习题库';
   const outcome = this._evaluateImportResult(res, {
    unit,
    dest,
    targetName: res.target_name || '',
   });
   toast(outcome.message, outcome.sym, 4400);
   await this.app.chat?.refreshMeta?.().catch(() => {});
   if (onDone && (outcome.hasImported || outcome.skipped > 0)) onDone(res);
  } catch (err) {
   toast(err?.message || '下载导入失败，请稍后重试', '✕', 4600);
  } finally {
   this.busyPackIds.delete(packId);
   await this.loadCatalog({ preserveShell: true });
  }
 }

 openRemoveConfirmModal(packId) {
  const item = (this.data?.items || []).find((x) => x.id === packId);
  const title = item?.title || packId;
  const isKb = item?.installed_info?.target_type === 'kb' || item?.kind === 'notes' || item?.kind === 'worksheet' || item?.kind === 'reference';
  openModal({
   title: `移除已下载内容 · ${esc(title.slice(0, 26))}`,
   width: 460,
   bodyHTML: `
    <div style="display:grid;gap:10px;font-size:13.5px;line-height:1.65">
     <div>要移除 <b>${esc(title)}</b> 已导入的${isKb ? '知识库文档' : '题目'}吗？</div>
     <div class="tiny" style="padding:9px 11px;border-radius:10px;background:var(--bg-subtle)">
      只删除这个资源包导入的条目，不会影响你手动新建或导入的其他题库、笔记和聊天记录；之后随时可以在资料广场重新下载。
     </div>
    </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnRmCancel">取消</button>
    <button type="button" class="btn danger" id="btnRmOk">确认移除</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnRmCancel').onclick = close;
    mRoot.querySelector('#btnRmOk').onclick = async () => {
     try {
      const res = await api.del(`/api/store/packs/${encodeURIComponent(packId)}/install`);
      close();
      toast(`已移除 ${title.slice(0, 22)}（清理 ${res.removed_items || 0} 条）`, '✓');
      await this.app.chat?.refreshMeta?.().catch(() => {});
      await this.loadCatalog({ preserveShell: true });
      await this._miniCallbacks?.onInstalled?.(res);
     } catch (err) {
      toast(err?.message || '移除失败', '✕');
     }
    };
   },
  });
 }

 async openPackDetailModal(packId) {
  let detail;
  try {
   detail = await api.get(`/api/store/packs/${encodeURIComponent(packId)}`);
  } catch (err) {
   toast(err?.message || '加载详情失败', '✕');
   return;
  }
  const isLink = detail.kind === 'link-only' || detail.delivery === 'link-only';
  const isQuiz = detail.kind === 'quiz' || detail.kind === 'code-practice';
  const samples = detail.sample_questions || [];
  const sampleDocs = detail.sample_docs || [];

  openModal({
   title: esc(detail.title),
   width: 680,
   bodyHTML: `
    <div style="display:grid;gap:13px">
     <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
      <span class="chip ${KIND_TONES[detail.kind] || ''}">${esc(KIND_LABELS[detail.kind] || detail.kind)}</span>
      <span class="chip">${esc(ORIGIN_LABELS[detail.origin] || detail.origin)}</span>
      <span class="chip">${esc(LANG_LABELS[detail.language] || detail.language || '中文')}</span>
      ${detail.question_count ? `<span class="chip accent">${detail.question_count} 题</span>` : ''}
      ${detail.doc_count ? `<span class="chip accent">${detail.doc_count} 篇资料</span>` : ''}
      ${detail.size_bytes ? `<span class="chip mono">${esc(fmtSize(detail.size_bytes))}</span>` : ''}
      ${detail.installed ? `<span class="chip ok">已导入本地</span>` : ''}
     </div>

     <div style="font-size:13.5px;line-height:1.65">${esc(detail.description || '')}</div>

     <div class="card" style="padding:11px 13px;background:var(--bg-subtle);display:grid;gap:6px;font-size:12.5px">
      <div><b>学段：</b>${esc((detail.stages || []).join('、') || '通用')} &nbsp;|&nbsp; <b>学科：</b>${esc((detail.subjects || []).join('、') || '通用')}</div>
      <div><b>开源许可：</b><span class="chip ok" style="font-size:12px">${esc(detail.license || '')}</span>${safeHttpUrl(detail.license_url) ? ` <a href="${esc(safeHttpUrl(detail.license_url))}" target="_blank" rel="noopener noreferrer" style="margin-left:6px">查看许可说明 ↗</a>` : ''}</div>
      ${detail.attribution ? `<div><b>署名出处：</b>${esc(detail.attribution)}</div>` : ''}
      ${detail.license_note ? `<div class="tiny">${esc(detail.license_note)}</div>` : ''}
      ${detail.source_url ? `<div><b>原始来源：</b>${safeHttpUrl(detail.source_url) ? `<a href="${esc(safeHttpUrl(detail.source_url))}" target="_blank" rel="noopener noreferrer">${esc(detail.source_url)} ↗</a>` : esc(detail.source_url)}</div>` : ''}
      ${
       detail.license_text
        ? `<details style="margin-top:4px"><summary class="tiny" style="cursor:pointer;color:var(--accent)">展开查看随包许可证原文</summary><pre class="mono tiny" style="white-space:pre-wrap;max-height:180px;overflow:auto;margin-top:6px;padding:8px;border-radius:8px;background:var(--bg-elev)">${esc(detail.license_text)}</pre></details>`
        : ''
      }
     </div>

     ${
      samples.length
       ? `<div style="display:grid;gap:8px">
           <b style="font-size:13.5px">样例题预览（节选 ${samples.length} 道）</b>
           ${samples
            .map(
             (sq, i) => `<div class="card" style="padding:10px 12px;display:grid;gap:6px">
              <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
               <span class="chip">样例 ${i + 1}</span>
               <span class="chip accent">${esc(QTYPE_LABELS[sq.qtype] || sq.qtype || '简答')}</span>
               ${sq.difficulty !== undefined ? `<span class="tiny mono">难度 ${Number(sq.difficulty).toFixed(2)}</span>` : ''}
              </div>
              <div class="prose" style="font-size:13px">${renderMarkdown(String(sq.stem || '').slice(0, 380))}</div>
              ${
               (sq.options || []).length
                ? `<div class="tiny" style="display:grid;gap:3px;padding-left:6px">${sq.options.slice(0, 4).map((o, oi) => `<div>${'ABCDEFGH'[oi]}. ${renderInlineMath(o)}</div>`).join('')}</div>`
                : ''
              }
              ${sq.answer ? `<div class="tiny" style="color:var(--ok)">参考答案：${renderInlineMath(String(sq.answer).slice(0, 140))}</div>` : ''}
             </div>`
            )
            .join('')}
          </div>`
       : ''
     }

     ${
      sampleDocs.length
       ? `<div style="display:grid;gap:8px">
           <b style="font-size:13.5px">收录文档预览（节选 ${sampleDocs.length} 篇）</b>
           ${sampleDocs
            .map(
             (sd) => `<div class="card" style="padding:9px 12px">
              <b style="font-size:13px">${esc(sd.title || sd.filename || '文档')}</b>
              ${sd.excerpt ? `<div class="tiny" style="margin-top:4px;line-height:1.5">${esc(sd.excerpt)}</div>` : ''}
             </div>`
            )
            .join('')}
          </div>`
       : ''
     }
    </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnDetClose">关闭</button>
    ${!isLink && (detail.delivery === 'builtin-seed' || detail.delivery === 'builtin-app' || detail.installed) ? `<button type="button" class="btn" id="btnDetTranslate">多语翻译预览</button>` : ''}
    ${
     isLink
      ? safeHttpUrl(detail.source_url)
        ? `<a class="btn primary" href="${esc(safeHttpUrl(detail.source_url))}" target="_blank" rel="noopener noreferrer">前往原站浏览 ↗</a>`
        : `<button type="button" class="btn ghost" disabled>前往原站浏览 ↗</button>`
      : detail.installed
      ? `<button type="button" class="btn danger ghost" id="btnDetRemove">移除已导入内容</button>
         <button type="button" class="btn primary" id="btnDetJump">${isQuiz ? '前往练习题库 →' : '前往参考资料库 →'}</button>`
      : `<button type="button" class="btn primary" id="btnDetInstall">${isQuiz ? '一键下载导入题库' : '一键下载导入参考资料库'}</button>`
    }`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnDetClose').onclick = close;
    mRoot.querySelector('#btnDetTranslate')?.addEventListener('click', () => {
     close();
     this.openTranslatePackModal(packId, detail.title);
    });
    mRoot.querySelector('#btnDetInstall')?.addEventListener('click', async () => {
     const btn = mRoot.querySelector('#btnDetInstall');
     if (btn) {
      btn.disabled = true;
      btn.innerHTML = `${renderSpinnerHTML('sm', '下载导入中')}<span>下载导入中…</span>`;
     }
     const bodyWrap = mRoot.querySelector('.modal-body');
     let progEl = null;
     if (bodyWrap) {
      progEl = document.createElement('div');
      progEl.style.marginTop = '10px';
      progEl.innerHTML = renderTransferBarHTML({ label: '正在下载并写入本地库…', detail: fmtSize(detail.size_bytes) || '' });
      bodyWrap.appendChild(progEl);
     }
     await this.handleInstallPack(packId, () => close());
     if (progEl?.isConnected) progEl.remove();
    });
    mRoot.querySelector('#btnDetRemove')?.addEventListener('click', () => {
     close();
     this.openRemoveConfirmModal(packId);
    });
    mRoot.querySelector('#btnDetJump')?.addEventListener('click', () => {
     close();
     this.closeMiniWindow();
     const tid = detail.installed_info?.target_id || '';
     if (isQuiz) {
      this.app.learn.tab = 'practice';
      this.app.switchView('learn', tid ? { setId: tid } : null);
      setTimeout(() => document.getElementById('questionArena')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 180);
     } else {
      this.app.switchView('studio', tid ? { tab: 'kb', targetId: tid } : 'kb');
     }
    });
   },
  });
 }

 openSelectModal() {
  const facets = this.data?.facets || {};
  openModal({
   title: '跨包按需挑题（合成专属练习题库）',
   width: 600,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny" style="padding:8px 10px;border-radius:10px;background:var(--bg-subtle);line-height:1.55">
      从本地开放题包里按学科、难度和题型（支持筛选经典题型、竞赛题、编程题）随机抽题，合成一份专属题库导进练习页，来源署名和配图都会保留。
     </div>
     <div class="grid-2" style="gap:10px">
      <div class="m-field">
       <label>学科</label>
       <select class="input" id="selSubj">
        <option value="">不限学科</option>
        ${(facets.subjects || []).map((s) => `<option value="${esc(s)}" ${this.filters.subject === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}
       </select>
      </div>
      <div class="m-field">
       <label>题型 / 风格</label>
       <select class="input" id="selQtype">
        <option value="">全部题型</option>
        <option value="classic">经典题型（Kuphaldt / Exercism / 数电）</option>
        <option value="competition">竞赛题（JOI 信息学奥赛）</option>
        <option value="choice">选择题</option>
        <option value="short">简答 / 问答题</option>
        <option value="programming">编程题</option>
        <option value="numeric">数值计算</option>
        <option value="blank">填空题</option>
       </select>
      </div>
      <div class="m-field">
       <label>难度档位</label>
       <select class="input" id="selDiff">
        <option value="">全部难度</option>
        <option value="easy">基础入门 (≤ 0.35)</option>
        <option value="medium">进阶提升 (0.35 ~ 0.65)</option>
        <option value="hard">挑战 / 竞赛 (> 0.65)</option>
       </select>
      </div>
      <div class="m-field">
       <label>语言与来源</label>
       <div style="display:flex;gap:6px">
        <select class="input" id="selLang" style="flex:1">
         <option value="">不限语言</option>
         <option value="zh">中文</option>
         <option value="en">英文</option>
         <option value="ja">日文</option>
        </select>
        <select class="input" id="selOrigin" style="flex:1">
         <option value="">不限来源</option>
         <option value="imported">开源导入</option>
         <option value="authored">知络原创</option>
        </select>
       </div>
      </div>
     </div>
     <div class="grid-2" style="gap:10px">
      <div class="m-field">
       <label>抽取题数（1–100）</label>
       <input class="input mono" type="number" id="selLimit" value="20" min="1" max="100">
      </div>
      <div class="m-field">
       <label>新题库名称（留空自动命名）</label>
       <input class="input" id="selSetName" placeholder="例如：数电经典 20 题冲刺">
      </div>
     </div>
     <div id="selPreviewBox" class="card" style="padding:10px 12px;background:var(--bg-subtle);font-size:12.5px">
      点 先看匹配数 可以先看看能挑出多少道题和样例。
     </div>
    </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnSelCancel">取消</button>
    <button type="button" class="btn" id="btnSelPreview">先看匹配数</button>
    <button type="button" class="btn primary" id="btnSelImport">合成并导入题库 →</button>`,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    const readArgs = (preview) => ({
     subject: mRoot.querySelector('#selSubj').value,
     qtype: mRoot.querySelector('#selQtype').value,
     difficulty: mRoot.querySelector('#selDiff').value,
     language: mRoot.querySelector('#selLang').value,
     origin: mRoot.querySelector('#selOrigin').value,
     limit: Math.max(1, Math.min(100, Number(mRoot.querySelector('#selLimit').value || 20))),
     set_name: mRoot.querySelector('#selSetName').value.trim(),
     preview,
    });
    const runPreview = async () => {
     const box = mRoot.querySelector('#selPreviewBox');
     box.textContent = '正在跨包检索匹配题目…';
     try {
      const res = await api.post('/api/store/select', readArgs(true));
      box.innerHTML = res.matched_total
       ? `<div>共匹配 <b>${res.matched_total}</b> 道题，本次将抽取 <b>${res.selected_count}</b> 道（来自 ${(res.source_packs || []).length} 个开放包）。</div>
          <div style="margin-top:6px;display:grid;gap:4px">
           ${(res.samples || []).slice(0, 3).map((s, i) => `<div class="tiny">${i + 1}. [${esc(QTYPE_LABELS[s.qtype] || s.qtype)}] ${esc(String(s.stem || '').replace(/\s+/g, ' ').slice(0, 72))}…</div>`).join('')}
          </div>`
       : `<span style="color:var(--warn)">当前条件未命中题目，请放宽学科、难度或题型后再试。</span>`;
     } catch (err) {
      box.textContent = err?.message || '预览失败';
     }
    };
    mRoot.querySelector('#btnSelCancel').onclick = close;
    mRoot.querySelector('#btnSelPreview').onclick = runPreview;
    mRoot.querySelector('#btnSelImport').onclick = async () => {
     const btn = mRoot.querySelector('#btnSelImport');
     btn.disabled = true;
     try {
      const res = await api.post('/api/store/select', readArgs(false));
      const outcome = this._evaluateImportResult(res, {
       unit: '道题',
       dest: '学习页题库',
       targetName: res.set_name || '',
      });
      toast(outcome.message, outcome.sym, 4400);
      if (!outcome.hasImported && outcome.skipped === 0) {
       btn.disabled = false;
       const box = mRoot.querySelector('#selPreviewBox');
       if (box) box.innerHTML = `<span style="color:var(--warn)">${esc(outcome.message)}</span>`;
       return;
      }
      close();
      this.app.learn.tab = 'practice';
      this.app.switchView('learn', res.set_id ? { setId: res.set_id } : null);
     } catch (err) {
      btn.disabled = false;
      toast(err?.message || '导入失败', '✕');
     }
    };
    runPreview();
   },
  });
 }

 openUserImportModal() {
  let mode = 'quiz';
  openModal({
   title: '导入我的题库或学习资料',
   width: 600,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="seg" id="uiModeSeg">
      <button type="button" data-uim="quiz" class="on">导入题目（JSON / Markdown / CSV）</button>
      <button type="button" data-uim="docs">导入资料进知识库（MD / PDF / DOCX / TXT）</button>
     </div>

     <div id="uiQuizPane" class="kw-u-grid" style="gap:10px">
      <div class="grid-2" style="gap:10px">
       <div class="m-field">
        <label>目标题库名称</label>
        <input class="input" id="uiSetName" value="我的自定义题库" placeholder="新建或追加到同名题库">
       </div>
       <div class="m-field">
        <label>格式</label>
        <select class="input" id="uiFmt">
         <option value="json">JSON（题目数组或 {"questions":[...]}）</option>
         <option value="markdown">Markdown（## 分题，A. 选项，答案:/解析:）</option>
         <option value="csv">CSV（表头含 stem / options / answer）</option>
        </select>
       </div>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
       <input type="file" id="uiQuizFile" accept=".json,.md,.markdown,.csv,.txt" class="hidden">
       <button type="button" class="btn sm" id="btnPickQuizFile">从本地选择文件…</button>
       <span class="tiny" id="uiQuizFileHint">也可以直接把题目文本粘贴到下方文本框</span>
      </div>
      <textarea class="textarea mono" id="uiQuizText" rows="7" placeholder='[{"stem":"二进制 1010 转为十进制是？","qtype":"numeric","answer":"10","explanation":"8+2=10"}]'></textarea>
     </div>

     <div id="uiDocsPane" class="kw-u-grid hidden" style="gap:10px">
      <div class="m-field">
       <label>目标知识库名称</label>
       <input class="input" id="uiKbName" value="我的本地学习资料" placeholder="新建或追加到同名知识库">
      </div>
      <div class="card" style="padding:14px;background:var(--bg-subtle);display:grid;gap:8px">
       <input type="file" id="uiDocsFiles" multiple accept=".md,.markdown,.txt,.html,.htm,.pdf,.docx,.csv,.json,.wiki">
       <div class="tiny">支持多选导入：.md .markdown .txt .html .htm .pdf .docx .csv .json；同名文档自动跳过不重复。</div>
      </div>
     </div>

     <div id="uiImportResult" class="tiny"></div>
    </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnUiCancel">关闭</button>
    <button type="button" class="btn primary" id="btnUiConfirm">开始导入 →</button>`,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    const quizPane = mRoot.querySelector('#uiQuizPane');
    const docsPane = mRoot.querySelector('#uiDocsPane');
    const resBox = mRoot.querySelector('#uiImportResult');

    mRoot.querySelector('#uiModeSeg').onclick = (e) => {
     const b = e.target.closest('[data-uim]');
     if (!b) return;
     mode = b.dataset.uim;
     mRoot.querySelectorAll('#uiModeSeg button').forEach((x) => x.classList.toggle('on', x === b));
     quizPane?.classList.toggle('hidden', mode !== 'quiz');
     docsPane?.classList.toggle('hidden', mode !== 'docs');
     resBox.textContent = '';
    };

    const qFile = mRoot.querySelector('#uiQuizFile');
    mRoot.querySelector('#btnPickQuizFile').onclick = () => qFile.click();
    qFile.onchange = async () => {
     const f = qFile.files?.[0];
     if (!f) return;
     const txt = await f.text();
     mRoot.querySelector('#uiQuizText').value = txt;
     const ext = f.name.split('.').pop()?.toLowerCase();
     const fmtEl = mRoot.querySelector('#uiFmt');
     if (ext === 'csv') fmtEl.value = 'csv';
     else if (ext === 'md' || ext === 'markdown') fmtEl.value = 'markdown';
     else fmtEl.value = 'json';
     mRoot.querySelector('#uiQuizFileHint').textContent = `已载入：${f.name}（${fmtSize(f.size)}）`;
    };

    mRoot.querySelector('#btnUiCancel').onclick = close;
    mRoot.querySelector('#btnUiConfirm').onclick = async () => {
     const btn = mRoot.querySelector('#btnUiConfirm');
     btn.disabled = true;
     resBox.textContent = '正在解析并去重入库…';
     try {
      if (mode === 'quiz') {
       const text = mRoot.querySelector('#uiQuizText').value.trim();
       if (!text) throw new Error('请先选择文件或粘贴题目内容');
       const res = await api.post('/api/store/import/questions', {
        set_name: mRoot.querySelector('#uiSetName').value.trim() || '我的自定义题库',
        fmt: mRoot.querySelector('#uiFmt').value,
        text,
       });
       const outcome = this._evaluateImportResult(res, {
        unit: '道题',
        dest: '练习题库',
        targetName: res.set_name || '',
       });
       const colorVar = outcome.tone === 'ok' ? 'var(--ok)' : outcome.tone === 'err' ? 'var(--err)' : 'var(--warn)';
       const errLine = outcome.warnText ? `<div style="color:var(--warn);margin-top:4px">详情：${esc(outcome.warnText)}</div>` : '';
       const jumpBtn =
        outcome.hasImported || outcome.skipped > 0
         ? `<div style="margin-top:6px"><button type="button" class="btn sm" id="btnUiGoImportedSet">前往该题库查看 →</button></div>`
         : '';
       resBox.innerHTML = `<div style="padding:8px 10px;border-radius:9px;background:var(--bg-subtle);border:1px solid ${colorVar};color:${colorVar}">${esc(outcome.message)}（新增 <b>${outcome.imported}</b> · 跳过重复 <b>${outcome.skipped}</b> · 失败 <b>${outcome.failed}</b>）${errLine}${jumpBtn}</div>`;
       resBox.querySelector('#btnUiGoImportedSet')?.addEventListener('click', () => {
        close();
        this.app.learn.tab = 'practice';
        this.app.switchView('learn', res.set_id ? { setId: res.set_id } : null);
       });
       toast(outcome.message, outcome.sym, 4200);
      } else {
       const files = Array.from(mRoot.querySelector('#uiDocsFiles').files || []);
       if (!files.length) throw new Error('请先选择至少一个资料文件');
       const fd = new FormData();
       fd.append('kb_name', mRoot.querySelector('#uiKbName').value.trim() || '我的本地学习资料');
       files.forEach((f) => fd.append('files', f));
       const res = await api.upload('/api/store/import/documents', fd);
       const outcome = this._evaluateImportResult(res, {
        unit: '篇资料',
        dest: '参考资料库',
        targetName: res.kb_name || '',
       });
       const colorVar = outcome.tone === 'ok' ? 'var(--ok)' : outcome.tone === 'err' ? 'var(--err)' : 'var(--warn)';
       const errLine = outcome.warnText ? `<div style="color:var(--warn);margin-top:4px">详情：${esc(outcome.warnText)}</div>` : '';
       const kbTargetId = res.kb_id || res.target_id || '';
       const jumpBtn =
        outcome.hasImported || outcome.skipped > 0
         ? `<div style="margin-top:6px"><button type="button" class="btn sm" id="btnUiGoImportedKb">前往该知识库查看 →</button></div>`
         : '';
       resBox.innerHTML = `<div style="padding:8px 10px;border-radius:9px;background:var(--bg-subtle);border:1px solid ${colorVar};color:${colorVar}">${esc(outcome.message)}（新增 <b>${outcome.imported}</b> · 跳过重复 <b>${outcome.skipped}</b> · 失败 <b>${outcome.failed}</b>）${errLine}${jumpBtn}</div>`;
       resBox.querySelector('#btnUiGoImportedKb')?.addEventListener('click', () => {
        close();
        this.app.switchView('studio', kbTargetId ? { tab: 'kb', targetId: kbTargetId } : 'kb');
       });
       toast(outcome.message, outcome.sym, 4200);
      }
      await this.app.chat?.refreshMeta?.().catch(() => {});
     } catch (err) {
      resBox.innerHTML = `<span style="color:var(--err)">${esc(err?.message || '导入失败')}</span>`;
     } finally {
      btn.disabled = false;
     }
    };
   },
  });
 }

 openRemoteConfigModal() {
  const cur = Array.isArray(this.data?.remote_indexes) ? this.data.remote_indexes : [];
  const initText = cur.map((x) => x.url).join('\n');
  openModal({
   title: '配置远程目录索引地址',
   width: 540,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div class="tiny" style="line-height:1.6">
      以后想给资料广场接入更多学校的开放题包或开源课程目录，只需每行粘贴一个兼容知络目录格式（JSON，含 <code>packs</code> 数组与 <code>license</code> 字段）的 HTTPS 地址即可，无需改动代码。
     </div>
     <textarea class="textarea mono" id="remIdxUrls" rows="5" placeholder="https://example.org/knowweave-catalog/MANIFEST.json">${esc(initText)}</textarea>
     <div class="tiny">联网拉取远程目录失败时会自动跳过并提示，不影响离线内置包使用。</div>
    </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnRemCancel">取消</button>
    <button type="button" class="btn primary" id="btnRemSave">保存并刷新目录</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnRemCancel').onclick = close;
    mRoot.querySelector('#btnRemSave').onclick = async () => {
     const lines = (mRoot.querySelector('#remIdxUrls').value || '')
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
     try {
      await api.put('/api/store/remote-indexes', { indexes: lines.map((url) => ({ url, enabled: true })) });
      close();
      toast('远程目录索引已更新', '✓');
      await this.loadCatalog();
     } catch (err) {
      toast(err?.message || '保存失败', '✕');
     }
    };
   },
  });
 }

 openPublicExtractModal() {
  const facets = this.data?.facets || {};
  const stages = facets.stages?.length ? facets.stages : ['幼儿园', '小学', '初中', '高中', '大学', '考研', '竞赛'];
  const subjects = facets.subjects?.length ? facets.subjects : ['数学', '物理', '数据结构与算法', '数字电路', '英语与外语'];
  let mode = 'web';
  openModal({
   title: '免登录公开网页 / 公开 PDF 抽题（先入草稿箱）',
   width: 620,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny" style="padding:9px 11px;border-radius:10px;background:var(--bg-subtle);line-height:1.6">
      仅支持免登录公开教育网页与公开许可试卷、练习册 PDF，严禁绕过登录、验证码或付费墙；所有抽取题目都会先暂存至“练习 → 草稿箱”，经你核对确认后再进入正式题库。
     </div>
     <div class="seg" id="extModeSeg">
      <button type="button" data-extm="web" class="on">免登录公开网页</button>
      <button type="button" data-extm="pdf">公开试卷 / 练习册 PDF</button>
     </div>

     <div id="extWebPane" class="kw-u-grid" style="gap:9px">
      <div class="m-field">
       <label>公开教育网页链接（HTTPS）</label>
       <input class="input" id="extWebUrl" placeholder="https://example.org/open-physics-quiz.html" autocomplete="off">
      </div>
     </div>

     <div id="extPdfPane" class="kw-u-grid hidden" style="gap:9px">
      <div class="m-field">
       <label>选择公开许可 PDF 试卷或练习册（上限 32MB）</label>
       <input type="file" id="extPdfFile" accept=".pdf,application/pdf">
      </div>
     </div>

     <div class="grid-2" style="gap:10px">
      <div class="m-field">
       <label>来源标题（选填）</label>
       <input class="input" id="extTitle" placeholder="留空则自动识别网页标题或文件名">
      </div>
      <div class="m-field">
       <label>最大抽取题数（1–30）</label>
       <input class="input mono" type="number" id="extMaxItems" value="8" min="1" max="30">
      </div>
      <div class="m-field">
       <label>归属学段</label>
       <select class="input" id="extStage">
        <option value="">不限学段</option>
        ${stages.map((st) => `<option value="${esc(st)}">${esc(st)}</option>`).join('')}
       </select>
      </div>
      <div class="m-field">
       <label>归属学科</label>
       <select class="input" id="extSubject">
        <option value="">不限学科</option>
        ${subjects.map((sb) => `<option value="${esc(sb)}">${esc(sb)}</option>`).join('')}
       </select>
      </div>
     </div>

     <label style="display:inline-flex;align-items:center;gap:7px;font-size:12.5px;cursor:pointer">
      <input type="checkbox" id="extCardsChk">
      <span>同时生成待确认复习闪卡草稿</span>
     </label>

     <div id="extResultBox" class="tiny"></div>
    </div>`,
   footHTML: `
    <button type="button" class="btn" id="btnExtCancel">关闭</button>
    <button type="button" class="btn primary" id="btnExtRun">抽取并送入草稿箱 →</button>`,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    const webPane = mRoot.querySelector('#extWebPane');
    const pdfPane = mRoot.querySelector('#extPdfPane');
    const resBox = mRoot.querySelector('#extResultBox');
    mRoot.querySelector('#extModeSeg').onclick = (e) => {
     const b = e.target.closest('[data-extm]');
     if (!b) return;
     mode = b.dataset.extm;
     mRoot.querySelectorAll('#extModeSeg button').forEach((x) => x.classList.toggle('on', x === b));
     webPane?.classList.toggle('hidden', mode !== 'web');
     pdfPane?.classList.toggle('hidden', mode !== 'pdf');
     resBox.innerHTML = '';
    };
    mRoot.querySelector('#btnExtCancel').onclick = close;
    mRoot.querySelector('#btnExtRun').onclick = async () => {
     const btn = mRoot.querySelector('#btnExtRun');
     btn.disabled = true;
     resBox.textContent = '正在合规抽取并暂存至草稿箱…';
     try {
      const title = mRoot.querySelector('#extTitle').value.trim();
      const stage = mRoot.querySelector('#extStage').value;
      const subject = mRoot.querySelector('#extSubject').value;
      const maxItems = Math.max(1, Math.min(30, Number(mRoot.querySelector('#extMaxItems').value || 8)));
      const extractCards = Boolean(mRoot.querySelector('#extCardsChk').checked);
      let res;
      if (mode === 'web') {
       const url = mRoot.querySelector('#extWebUrl').value.trim();
       if (!url) throw new Error('请输入公开教育网页链接');
       res = await api.post('/api/store/extract/public-web', {
        url,
        title,
        stage,
        subject,
        max_items: maxItems,
        extract_cards: extractCards,
       });
      } else {
       const f = mRoot.querySelector('#extPdfFile').files?.[0];
       if (!f) throw new Error('请先选择一个公开 PDF 文件');
       const fd = new FormData();
       fd.append('file', f);
       fd.append('title', title);
       fd.append('stage', stage);
       fd.append('subject', subject);
       fd.append('max_items', String(maxItems));
       fd.append('extract_cards', extractCards ? 'true' : 'false');
       res = await api.upload('/api/store/extract/public-pdf', fd);
      }
      const n = Number(res?.drafts_created || 0);
      resBox.innerHTML = `
       <div style="padding:10px 12px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--ok);display:grid;gap:7px">
        <div style="color:var(--ok);font-weight:600">已暂存 ${n} 条待审核草稿（正式题库写入 0 条）</div>
        <div class="tiny">来源：${esc(res?.title || res?.source_ref || '')} · 请前往“练习 → 草稿箱”核对题干与答案后确认入库。</div>
        <div><button type="button" class="btn sm primary" id="btnExtGoDrafts">前往草稿箱核对确认 →</button></div>
       </div>`;
      resBox.querySelector('#btnExtGoDrafts')?.addEventListener('click', () => {
       close();
       this.closeMiniWindow();
       if (this.app.learn) this.app.learn.tab = 'drafts';
       this.app.switchView('learn', 'drafts');
      });
      toast(`已抽取 ${n} 条暂存草稿，请前往草稿箱核对`, '✓', 4000);
     } catch (err) {
      resBox.innerHTML = `<div style="padding:8px 10px;border-radius:9px;border:1px solid var(--err);color:var(--err)">${esc(err?.message || '抽取失败')}</div>`;
     } finally {
      btn.disabled = false;
     }
    };
   },
  });
 }

 openTranslatePackModal(packId, packTitle = '') {
  const item = (this.data?.items || []).find((x) => x.id === packId);
  const title = packTitle || item?.title || packId;
  const cleanTitle = String(title).length > 30 ? `${String(title).slice(0, 30).replace(/[（([\s:：-]+$/, '')}…` : String(title);
  openModal({
   title: `多语翻译 · ${esc(cleanTitle)}`,
   width: 680,
   bodyHTML: `
    <div style="display:grid;gap:12px" id="kwPackTranslateModalBody">
     <div class="tiny" style="padding:8px 10px;border-radius:10px;background:var(--bg-subtle);line-height:1.55">
      支持默认跟随界面偏好语言，或任意自定义目标语言（如法语、德语、西班牙语、pt-BR、Esperanto 等）。仅缓存真实在线模型译文，绝不缓存离线或异常回退；单次未缓存超过 5 项时将先弹出预估额度确认并受每日预算上限保护。
     </div>
     <div class="grid-2" style="gap:10px">
      <div class="m-field">
       <label>预设目标语言</label>
       <select class="input" id="trLangPreset">
        <option value="">跟随当前界面偏好语言</option>
        <option value="zh-CN">简体中文 (zh-CN)</option>
        <option value="en">English (en)</option>
        <option value="ja">日本語 (ja)</option>
        <option value="fr">Français 法语 (fr)</option>
        <option value="de">Deutsch 德语 (de)</option>
        <option value="es">Español 西班牙语 (es)</option>
        <option value="ko">한국어 韩语 (ko)</option>
       </select>
      </div>
      <div class="m-field">
       <label>自定义任意目标语言（优先采用）</label>
       <input class="input" id="trCustomLangInp" placeholder="如：fr、法语、pt-BR、Esperanto、古汉语" autocomplete="off">
      </div>
     </div>
     <div style="display:flex;align-items:flex-end;gap:10px;flex-wrap:wrap">
      <div class="m-field" style="width:140px">
       <label>翻译数量（1–60）</label>
       <input class="input mono" type="number" id="trLimitInp" value="3" min="1" max="60">
      </div>
      <button type="button" class="btn sm" id="btnTrEstimate">预估额度</button>
      <button type="button" class="btn sm primary" id="btnTrRun">开始翻译</button>
     </div>
     <div id="trEstimateBox" class="tiny"></div>
     <div id="trConfirmHost"></div>
     <div id="trResultsHost" style="display:grid;gap:10px;max-height:360px;overflow:auto"></div>
    </div>`,
   footHTML: `<button type="button" class="btn" id="btnTrClose">关闭</button>`,
   onMount: (mRoot, close) => {
    enhanceSelects(mRoot);
    const estBox = mRoot.querySelector('#trEstimateBox');
    const confirmHost = mRoot.querySelector('#trConfirmHost');
    const resultsHost = mRoot.querySelector('#trResultsHost');
    mRoot.querySelector('#btnTrClose').onclick = close;

    const readArgs = () => {
     const customLang = mRoot.querySelector('#trCustomLangInp').value.trim();
     const presetLang = mRoot.querySelector('#trLangPreset').value;
     const limit = Math.max(1, Math.min(60, Number(mRoot.querySelector('#trLimitInp').value || 3)));
     return { target_lang: customLang || presetLang, limit };
    };

    const renderEstimateSummary = (est) => {
     const trackTxt = est.show_usd
      ? `按量计费轨 · 预估参考费用 ~$${Number(est.estimated_cost_usd || 0).toFixed(4)} USD`
      : `配额/免费/演示轨（${esc(est.billing_mode || 'quota')}，无虚拟美元账单）`;
     const blockHtml = est.budget_blocked
      ? `<div style="color:var(--err);margin-top:4px;font-weight:600">已达每日预算上限（已暂停）：${esc(est.budget_reason || '已触达今日配额上限')}</div>`
      : '';
     estBox.innerHTML = `
      <div class="card" style="padding:9px 11px;background:var(--bg-subtle);line-height:1.55">
       <div>目标语言：<b>${esc(est.target_lang_name || est.target_lang)}</b>（<code>${esc(est.target_lang)}</code>） · 共 <b>${est.total}</b> 项（命中缓存 <b>${est.cached_count}</b> · 待新译 <b>${est.uncached_count}</b>）</div>
       <div>模型：${esc(est.model_name || est.model_id)} · ${trackTxt} · 预估调用 <b>${est.estimated_calls}</b> 次 · 约 <b>${est.estimated_tokens_total}</b> Tokens</div>
       ${blockHtml}
      </div>`;
    };

    const renderTranslationResults = (res) => {
     const items = res?.items || [];
     if (!items.length) {
      resultsHost.innerHTML = `<div class="tiny">暂无可展示的译文条目。</div>`;
      return;
     }
     resultsHost.innerHTML = items
      .map(
       (it, i) => `
       <div class="card" style="padding:10px 12px;display:grid;gap:6px">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
         <span class="chip">#${i + 1}</span>
         <span class="chip accent">${esc(it.target_lang || res.target_lang)}</span>
         ${it.cached ? `<span class="chip ok">缓存命中</span>` : it.untranslated ? `<span class="chip warn">未译回退（不入缓存）</span>` : it.mock_fallback ? `<span class="chip">离线示例（不入缓存）</span>` : `<span class="chip ok">实时新译</span>`}
        </div>
        <div class="prose" style="font-size:13px">${renderMarkdown(String(it.stem || '').slice(0, 900))}</div>
        ${
         (it.options || []).length
          ? `<div class="tiny" style="display:grid;gap:3px;padding-left:6px">${it.options.slice(0, 6).map((o, oi) => `<div>${'ABCDEFGH'[oi]}. ${renderInlineMath(o)}</div>`).join('')}</div>`
          : ''
        }
        ${it.notice ? `<div class="tiny" style="color:var(--warn)">${esc(it.notice)}</div>` : ''}
        <div class="tiny" style="color:var(--ink-3)">${it.attribution ? `署名：${esc(String(it.attribution).slice(0, 72))}` : ''}${it.license ? ` · 许可：${esc(it.license)}` : ''}</div>
       </div>`
      )
      .join('');
    };

    const executeTranslate = async (confirmBatch) => {
     const args = readArgs();
     const runBtn = mRoot.querySelector('#btnTrRun');
     runBtn.disabled = true;
     confirmHost.innerHTML = '';
     resultsHost.innerHTML = `<div class="tiny">正在翻译（保留公式、代码块与配图）…</div>`;
     try {
      const res = await api.post(`/api/store/packs/${encodeURIComponent(packId)}/translate`, {
       target_lang: args.target_lang,
       limit: args.limit,
       confirm_batch: Boolean(confirmBatch),
      });
      if (res?.estimate) renderEstimateSummary(res.estimate);
      if (res?.needs_confirmation) {
       showBatchConfirmBox(res.estimate);
       resultsHost.innerHTML = '';
       return;
      }
      renderTranslationResults(res);
      const okCnt = (res?.items || []).filter((x) => !x.untranslated).length;
      if (okCnt > 0) {
       toast(
        `翻译完成：共 ${res?.total || 0} 项（命中缓存 ${res?.cached_count || 0} · 新译 ${res?.translated_count || 0}）`,
        '✓',
        3200
       );
      } else {
       toast(
        `当前离线演示模式未译 ${res?.untranslated_count || res?.total || 0} 项（不写入缓存），配置在线模型后可实时翻译`,
        '△',
        3600
       );
      }
     } catch (err) {
      resultsHost.innerHTML = `<div style="padding:8px 10px;border-radius:9px;border:1px solid var(--err);color:var(--err)">${esc(err?.message || '翻译失败')}</div>`;
      toast(err?.message || '翻译失败', '✕', 3600);
     } finally {
      runBtn.disabled = false;
     }
    };

    const showBatchConfirmBox = (est) => {
     const costLine = est.show_usd
      ? `按量轨预估参考费用：<b>$${Number(est.estimated_cost_usd || 0).toFixed(4)} USD</b>`
      : `计费轨道：<b>${esc(est.billing_track === 'payg' ? '按量轨' : '包月/配额轨')}</b>（不产生虚拟美元账单）`;
     confirmHost.innerHTML = `
      <div class="card" id="kwBatchTranslateConfirmBox" role="alertdialog" aria-label="批量翻译预估额度确认" style="padding:12px 14px;border-color:var(--warn);background:color-mix(in srgb, var(--warn) 8%, var(--bg-elev));display:grid;gap:8px">
       <div style="font-size:13.5px;font-weight:600;color:var(--warn)">批量翻译预估额度确认（待新译 ${est.uncached_count} 项 > ${est.threshold || 5} 题阈值）</div>
       <div class="tiny" style="line-height:1.6">
        本次目标语言为 <b>${esc(est.target_lang_name || est.target_lang)}</b>，共 ${est.total} 项，其中 <b>${est.cached_count}</b> 项已命中缓存（0 额外消耗），<b>${est.uncached_count}</b> 项需要发起模型调用（预估 <b>${est.estimated_calls}</b> 次调用，约 <b>${est.estimated_tokens_in}</b> 输入 / <b>${est.estimated_tokens_out}</b> 输出 Tokens）。<br>
        ${costLine}
       </div>
       <div style="display:flex;gap:8px;justify-content:flex-end">
        <button type="button" class="btn sm" id="btnTrConfirmCancel">取消</button>
        <button type="button" class="btn sm primary" id="btnTrConfirmProceed" ${est.budget_blocked ? 'disabled' : ''}>确认额度并开始翻译</button>
       </div>
      </div>`;
     confirmHost.querySelector('#btnTrConfirmCancel').onclick = () => {
      confirmHost.innerHTML = '';
     };
     confirmHost.querySelector('#btnTrConfirmProceed').onclick = () => {
      executeTranslate(true);
     };
    };

    mRoot.querySelector('#btnTrEstimate').onclick = async () => {
     const args = readArgs();
     estBox.textContent = '正在统计缓存命中与预估额度…';
     try {
      const est = await api.post(`/api/store/packs/${encodeURIComponent(packId)}/translate/estimate`, args);
      renderEstimateSummary(est);
     } catch (err) {
      estBox.innerHTML = `<span style="color:var(--err)">${esc(err?.message || '预估失败')}</span>`;
     }
    };

    mRoot.querySelector('#btnTrRun').onclick = async () => {
     const args = readArgs();
     confirmHost.innerHTML = '';
     estBox.textContent = '正在核对缓存命中与双轨额度…';
     try {
      const est = await api.post(`/api/store/packs/${encodeURIComponent(packId)}/translate/estimate`, args);
      renderEstimateSummary(est);
      if (est.budget_blocked && est.uncached_count > 0) {
       toast(est.budget_reason || '已达每日预算上限，本次翻译已暂停', '✕', 3800);
       return;
      }
      if (est.needs_confirmation) {
       showBatchConfirmBox(est);
       return;
      }
      await executeTranslate(false);
     } catch (err) {
      estBox.innerHTML = `<span style="color:var(--err)">${esc(err?.message || '翻译预检失败')}</span>`;
     }
    };
   },
  });
 }
}
