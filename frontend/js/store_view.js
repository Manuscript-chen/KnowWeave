/* 知络 KnowWeave · 资料广场（开放题库与学习资料下载中心）
 * - 浏览与多维筛选：学段 / 学科 / 难度 / 题型（含经典、竞赛）/ 语言 / 来源性质 / 许可证 / 关键词搜索
 * - 详情预览：完整许可证徽标、署名、原文链接、许可证全文查看与样例题/讲义预览（支持 KaTeX）
 * - 一键下载导入：题包直入学习页题库（去重），讲义/PDF直入工坊知识库（去重），支持纯净移除
 * - 跨包按需挑题（select）与用户自有题库/资料导入，并预留远程目录索引地址扩展
 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { t } from './i18n.js?v=84';
import { esc, toast, openModal, enhanceSelects } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';
import { renderMarkdown, renderInlineMath } from './markdown.js?v=84';

const KIND_LABELS = {
 quiz: '开放题库',
 'code-practice': '编程练习',
 notes: '开放讲义',
 worksheet: 'PDF 练习册',
 'link-only': '外部站点',
};

const KIND_TONES = {
 quiz: 'accent',
 'code-practice': 'ok',
 notes: '',
 worksheet: 'warn',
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
 }

 _evaluateImportResult(res, { unit = '道题', dest = '学习页题库', targetName = '' } = {}) {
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
  return `
   <div class="kw-page-topbar">
    <div class="kw-page-topbar-left">
     <span class="kw-page-title">${esc(t('learn.title'))}</span>
     <div class="kw-underline-tabs" id="storeLearnTabSeg" role="tablist">
      <button type="button" class="kw-utab" data-lt="practice">${esc(t('learn.tab_sets'))}${setsCnt ? ` <span class="kw-utab-cnt">${setsCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab" data-lt="overview">${esc(t('learn.tab_plan'))}${cardsCnt ? ` <span class="kw-utab-cnt">${cardsCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab" data-lt="wrong">${esc(t('learn.tab_wrong'))}${wrongCnt ? ` <span class="kw-utab-cnt">${wrongCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab" data-lt="drafts">${esc(t('learn.tab_drafts'))}${draftsCnt ? ` <span class="kw-utab-cnt is-accent">${draftsCnt}</span>` : ''}</button>
      <button type="button" class="kw-utab on" data-lt="store">${esc(t('learn.tab_store'))}</button>
     </div>
    </div>
    <div class="kw-page-topbar-right">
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
    res.items = res.items.filter((x) => x.kind === 'notes' || x.kind === 'worksheet');
    res.filtered_count = res.items.length;
   }
   this.data = res;
  } catch (err) {
   if (seq !== this._reqSeq) return;
   this.data = {
    error: err?.message || '暂时打不开资料广场目录，看看本地后台有没有运行，或刷新再试',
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
  return `
   ${
    d.error
     ? `<div class="card" style="padding:14px 16px;border-color:var(--warn);margin-bottom:12px">
         <div style="font-size:13px;color:var(--warn)">${esc(d.error)}</div>
         <div class="tiny" style="margin-top:4px">如果后台刚启动或还没连上，稍等一下刷新就能看到完整资料广场。</div>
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
         <div class="tiny">可以重置筛选看看更多学科，或者点上方 + 导入我的题库/资料 直接导入本地文件。</div>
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
  if (instTabBtn) instTabBtn.textContent = `已下载 (${d.installed_count || 0})`;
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
  const d = this.data;
  const isMob = this._isMob();

  if (!d) {
   this.root.innerHTML = `<div class="scroll-page kw-learn-page">${this._buildUnifiedTopbarHTML()}<div class="page-wrap"><div class="card" style="padding:36px;text-align:center">正在加载资料商城目录…</div></div></div>`;
   this._bindTopbarNavEvents();
   return;
  }

  if (d.offlineMobile) {
   this.root.innerHTML = `
    <div class="scroll-page kw-learn-page">
     ${this._buildUnifiedTopbarHTML()}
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
   <div class="kw-store-filters ${this._mobFilterOpen ? 'is-mob-open' : ''}" id="storeFiltersPanel">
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
   <div class="scroll-page kw-learn-page">
    ${this._buildUnifiedTopbarHTML()}
    <div class="page-wrap kw-store-wrap">
     <div class="kw-store-head">
      <div style="min-width:0;flex:1 1 280px">
       <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <h1 style="margin:0;font-size:${isMob ? '20px' : '23px'};line-height:1.25">${esc(t('store.title'))}</h1>
        <span id="storeHeadBadges" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap">${this._buildHeadBadgesHTML(d, items, stats)}</span>
       </div>
       <div class="tiny" style="margin-top:5px;line-height:1.55">
        ${esc(t('store.subtitle'))}
       </div>
      </div>
      <div class="kw-store-head-acts">
       <button type="button" class="btn sm" id="btnOpenSelectPicker" title="跨包按学科、难度、题型挑题合成一份题库">${esc(t('store.pick_questions'))}</button>
       <button type="button" class="btn sm primary" id="btnOpenUserImport">${esc(t('store.import_mine'))}</button>
       <button type="button" class="btn sm ghost" id="btnOpenRemoteCfg" title="配置远程目录索引 JSON 地址以扩展商城">${esc(t('store.remote_cfg'))}${(d.remote_indexes || []).length ? ` (${d.remote_indexes.length})` : ''}</button>
      </div>
     </div>

     <div id="storeBannersHost">${this._buildBannersHTML(d)}</div>

     <div class="kw-store-toolbar">
      <div class="seg kw-store-tabs" id="storeTabSeg">
       <button type="button" data-st="all" class="${this.tab === 'all' ? 'on' : ''}">${esc(t('store.tab_all'))}</button>
       <button type="button" data-st="quiz" class="${this.tab === 'quiz' ? 'on' : ''}">${esc(t('store.tab_quiz'))}</button>
       <button type="button" data-st="code-practice" class="${this.tab === 'code-practice' ? 'on' : ''}">${esc(t('store.tab_code'))}</button>
       <button type="button" data-st="docs" class="${this.tab === 'docs' ? 'on' : ''}">${esc(t('store.tab_docs'))}</button>
       <button type="button" data-st="link-only" class="${this.tab === 'link-only' ? 'on' : ''}">${esc(t('store.tab_links'))}</button>
       <button type="button" data-st="installed" class="${this.tab === 'installed' ? 'on' : ''}">${esc(t('store.tab_installed'))} (${d.installed_count || 0})</button>
      </div>

      <div class="kw-store-search-bar">
       <input class="input" id="storeSearchInp" value="${esc(this.filters.q)}" placeholder="${esc(t('store.search_ph'))}" autocomplete="off">
       <button type="button" class="btn sm kw-store-mob-filter-btn ${activeCnt || this._mobFilterOpen ? 'primary' : ''}" id="btnToggleMobFilter">筛选${activeCnt ? ` (${activeCnt})` : ''}</button>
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
  const busy = this.busyPackIds.has(it.id);
  const countTxt = isQuiz
   ? it.question_count
     ? `${it.question_count} 题`
     : '远程题库'
   : it.kind === 'notes' || it.kind === 'worksheet'
   ? it.doc_count
     ? `${it.doc_count} 篇`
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
     ${hasValidInstall ? `<span class="chip ok">已下载 ✓</span>` : isEmptyInstall ? `<span class="chip warn">空记录待重导</span>` : ''}
     <span class="chip">${esc(ORIGIN_LABELS[it.origin] || it.origin)}</span>
     ${it.offline_ready ? `<span class="chip" title="随软件预置在本地，断网也可立即导入">离线可用</span>` : !isLink ? `<span class="chip" title="点击后从开放源站实时拉取">联网拉取</span>` : ''}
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
    <span class="kw-sc-lic" title="${esc(`${it.license || ''}${it.attribution ? ` · ${it.attribution}` : ''}`)}">${esc(licShort)}${it.attribution ? ` · ${esc(String(it.attribution).slice(0, 26))}` : ''}</span>
   </div>

   <div class="kw-sc-acts">
    <button type="button" class="btn sm ghost" data-open-detail="${esc(it.id)}">${esc(t('btn.details'))}</button>
    <div style="display:flex;gap:6px;align-items:center;margin-left:auto">
     ${
      isLink
       ? `<a class="btn sm primary" href="${esc(it.source_url || '#')}" target="_blank" rel="noopener noreferrer">${esc(t('btn.visit_site'))}</a>`
       : hasValidInstall
       ? `<button type="button" class="btn sm" data-jump-target="${esc(it.id)}" data-target-type="${esc(it.installed_info?.target_type || (isQuiz ? 'question_set' : 'kb'))}" data-target-id="${esc(it.installed_info?.target_id || '')}">${esc(t('btn.use_now'))}</button>
          <button type="button" class="btn sm ghost" data-install-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${busy ? '同步中…' : esc(t('btn.sync_pack'))}</button>
          <button type="button" class="btn sm ghost danger" data-remove-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${esc(t('btn.remove'))}</button>`
       : `<button type="button" class="btn sm primary" data-install-pack="${esc(it.id)}" ${busy ? 'disabled' : ''}>${busy ? '下载导入中…' : isEmptyInstall ? '重新下载导入' : isQuiz ? esc(t('btn.download_quiz')) : esc(t('btn.download_kb'))}</button>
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
  const reduced =
   document.documentElement.dataset.motion === '0' ||
   Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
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
  const w = 368;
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
    <svg viewBox="0 0 18 18" fill="none" aria-hidden="true">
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

 _miniKindIconHTML(kind) {
  if (kind === 'code-practice') return ICONS.code || '';
  if (kind === 'notes' || kind === 'worksheet') return ICONS.navNotes || '';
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
   : it.kind === 'notes' || it.kind === 'worksheet'
   ? it.doc_count
     ? `${it.doc_count} 篇`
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
    <span class="kw-ms-ico" aria-hidden="true">${this._miniKindIconHTML(it.kind)}</span>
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
      ${sizeTxt ? `<span class="kw-num">${esc(sizeTxt)}</span> · ` : ''}${esc(LANG_LABELS[it.language] || it.language || '中文')}${licShort ? ` · 许可 ${esc(licShort)}` : ''}
     </div>
     <div class="kw-ms-acts">
      ${
       isLink
        ? `<a class="btn sm primary" href="${esc(it.source_url || '#')}" target="_blank" rel="noopener noreferrer">前往原站 ↗</a>`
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

 _renderMiniShell() {
  const host = this._ensureMiniHost();
  const d = this.data || { items: [], facets: {}, stats: {} };
  const subjects = d.facets?.subjects || [];
  host.innerHTML = `
   <div class="kw-mini-store-backdrop" id="miniStoreBackdrop"></div>
   <aside class="kw-mini-store-panel" id="miniStorePanel" role="dialog" aria-label="资料小窗">
    <div class="kw-mini-store-handle" id="miniStoreHandle"><span class="handle-bar"></span></div>
    <div class="kw-mini-store-head">
     <div style="min-width:0;flex:1;display:flex;align-items:baseline;gap:8px">
      <b style="font-size:14px">资料</b>
      <span class="tiny kw-num" id="miniStoreCountTxt">${(d.items || []).length ? `${(d.items || []).length} 项` : ''}</span>
     </div>
     <div style="display:flex;align-items:center;gap:4px;flex:none;flex-wrap:wrap">
      <button type="button" class="btn sm ghost" id="btnMiniStoreSelect" title="跨包按学科/题型/难度挑题">${esc(t('store.pick_questions'))}</button>
      <button type="button" class="btn sm ghost" id="btnMiniStoreRemote" title="配置远程题库目录地址">${esc(t('store.remote_cfg'))}</button>
      <button type="button" class="btn sm ghost" id="btnMiniStoreUserImp" title="导入本地题库或讲义">${esc(t('learn.import_q'))}</button>
      <button type="button" class="btn sm ghost" id="btnMiniStoreFull" title="展开完整资料广场（支持多维筛选）">完整 ↗</button>
      <button type="button" class="icon-btn" id="btnMiniStoreClose" aria-label="关闭资料小窗" title="关闭 (Esc)">${ICONS.close || '✕'}</button>
     </div>
    </div>

    <div class="kw-mini-store-toolbar">
     <div class="seg kw-store-tabs" id="miniStoreTabSeg">
      <button type="button" data-mst="all" class="${this.tab === 'all' ? 'on' : ''}">${esc(t('store.tab_all'))}</button>
      <button type="button" data-mst="quiz" class="${this.tab === 'quiz' ? 'on' : ''}">${esc(t('store.tab_quiz'))}</button>
      <button type="button" data-mst="code-practice" class="${this.tab === 'code-practice' ? 'on' : ''}">${esc(t('store.tab_code'))}</button>
      <button type="button" data-mst="docs" class="${this.tab === 'docs' ? 'on' : ''}">${esc(t('store.tab_docs'))}</button>
      <button type="button" data-mst="link-only" class="${this.tab === 'link-only' ? 'on' : ''}">${esc(t('store.tab_links'))}</button>
      <button type="button" data-mst="installed" class="${this.tab === 'installed' ? 'on' : ''}">${esc(t('store.tab_installed'))} (${d.installed_count || 0})</button>
     </div>
     <div class="kw-mini-store-search">
      <input class="input" id="miniStoreSearchInp" value="${esc(this.filters.q)}" placeholder="搜题库、学科或讲义…" autocomplete="off">
      ${this.filters.q || this.filters.subject ? `<button type="button" class="btn sm ghost" id="btnMiniStoreReset">重置</button>` : ''}
     </div>
     ${
      subjects.length
       ? `<div class="kw-sf-chips kw-mini-subj-chips" id="miniStoreSubjChips">
          <button type="button" class="kw-sf-chip ${!this.filters.subject ? 'on' : ''}" data-ms-subj="">全部</button>
          ${subjects.map((sb) => `<button type="button" class="kw-sf-chip ${this.filters.subject === sb ? 'on' : ''}" data-ms-subj="${esc(sb)}">${esc(sb)}</button>`).join('')}
         </div>`
       : `<div class="kw-sf-chips kw-mini-subj-chips" id="miniStoreSubjChips" style="display:none"></div>`
     }
    </div>

    <div class="kw-ms-scroll-wrap">
     <div class="kw-mini-store-body" id="miniStoreResultsHost">
      ${this.data ? this._buildMiniListHTML(d) : `<div class="kw-ms-empty">正在加载资料目录…</div>`}
     </div>
    </div>
   </aside>
  `;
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
  if (instBtn) instBtn.textContent = `已下 (${d.installed_count || 0})`;
  host.querySelectorAll('#miniStoreTabSeg [data-mst]').forEach((b) => {
   b.classList.toggle('on', b.dataset.mst === this.tab);
  });
  const subjHost = host.querySelector('#miniStoreSubjChips');
  const subjects = d.facets?.subjects || [];
  if (subjHost) {
   if (subjects.length) {
    subjHost.style.display = '';
    subjHost.innerHTML = `
     <button type="button" class="kw-sf-chip ${!this.filters.subject ? 'on' : ''}" data-ms-subj="">全部</button>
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
    subjHost.style.display = 'none';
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

   const motion = Number(document.documentElement.dataset.motion ?? 2);
   const reduced = motion === 0 || Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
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

  this.root.querySelector('#btnOpenSelectPicker')?.addEventListener('click', () => this.openSelectModal());
  this.root.querySelector('#btnOpenUserImport')?.addEventListener('click', () => this.openUserImportModal());
  this.root.querySelector('#btnOpenRemoteCfg')?.addEventListener('click', () => this.openRemoteConfigModal());

  this._bindResultCardEvents(this.root.querySelector('#storeResultsHost') || this.root);
 }

 async handleInstallPack(packId, onDone = null) {
  if (!packId || this.busyPackIds.has(packId)) return;
  this.busyPackIds.add(packId);
  if (this.root?.querySelector('#storeResultsHost')) this._patchResultsInPlace();
  else this.render();
  try {
   const res = await api.post(`/api/store/packs/${encodeURIComponent(packId)}/install`, {});
   const unit = res.target_type === 'kb' ? '篇资料' : '道题';
   const dest = res.target_type === 'kb' ? '工坊知识库' : '学习页题库';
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
  const isKb = item?.installed_info?.target_type === 'kb' || item?.kind === 'notes' || item?.kind === 'worksheet';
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
      <div><b>开源许可：</b><span class="chip ok" style="font-size:12px">${esc(detail.license || '')}</span>${detail.license_url ? ` <a href="${esc(detail.license_url)}" target="_blank" rel="noopener noreferrer" style="margin-left:6px">查看许可说明 ↗</a>` : ''}</div>
      ${detail.attribution ? `<div><b>署名出处：</b>${esc(detail.attribution)}</div>` : ''}
      ${detail.license_note ? `<div class="tiny">${esc(detail.license_note)}</div>` : ''}
      ${detail.source_url ? `<div><b>原始来源：</b><a href="${esc(detail.source_url)}" target="_blank" rel="noopener noreferrer">${esc(detail.source_url)} ↗</a></div>` : ''}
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
    ${
     isLink
      ? `<a class="btn primary" href="${esc(detail.source_url || '#')}" target="_blank" rel="noopener noreferrer">前往原站浏览 ↗</a>`
      : detail.installed
      ? `<button type="button" class="btn danger ghost" id="btnDetRemove">移除已导入内容</button>
         <button type="button" class="btn primary" id="btnDetJump">${isQuiz ? '前往学习页刷题 →' : '前往工坊知识库 →'}</button>`
      : `<button type="button" class="btn primary" id="btnDetInstall">${isQuiz ? '一键下载导入题库' : '一键下载导入知识库'}</button>`
    }`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnDetClose').onclick = close;
    mRoot.querySelector('#btnDetInstall')?.addEventListener('click', async () => {
     const btn = mRoot.querySelector('#btnDetInstall');
     if (btn) {
      btn.disabled = true;
      btn.textContent = '下载导入中…';
     }
     await this.handleInstallPack(packId, () => close());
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

     <div id="uiQuizPane" style="display:grid;gap:10px">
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
       <input type="file" id="uiQuizFile" accept=".json,.md,.markdown,.csv,.txt" style="display:none">
       <button type="button" class="btn sm" id="btnPickQuizFile">从本地选择文件…</button>
       <span class="tiny" id="uiQuizFileHint">也可以直接把题目文本粘贴到下方文本框</span>
      </div>
      <textarea class="textarea mono" id="uiQuizText" rows="7" placeholder='[{"stem":"二进制 1010 转为十进制是？","qtype":"numeric","answer":"10","explanation":"8+2=10"}]'></textarea>
     </div>

     <div id="uiDocsPane" style="display:none;gap:10px">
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
     quizPane.style.display = mode === 'quiz' ? 'grid' : 'none';
     docsPane.style.display = mode === 'docs' ? 'grid' : 'none';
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
        dest: '学习页题库',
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
        dest: '工坊知识库',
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
}
