/* 工坊子模块：模型服务与按任务路由面板（第三方供应商 / 自定义接口 / 移动端直连 / 模型发现 / 路由分工） */
import { api, isMobileUnconfigured, isLoopbackUrl } from './api.js?v=84';
import { formatApiError, getUiLang } from './i18n.js?v=84';
import { esc, toast, openModal, openPopover, enhanceSelects, pushOverlayLayer, composeControllerMethods, animatePanelToggle } from './ui.js?v=84';
import { isReducedMotion, scaledMs } from './motion.js?v=84';
import { DIRECT_PROVIDER_PRESETS, findDirectProviderPreset, listDirectModels, listDirectProviders, getDirectProvider, saveDirectProvider, deleteDirectProvider, makeProviderModelEntryId, inferModelContextWindow, fetchProviderAvailableModels, getActiveDirectModel, setActiveDirectModelId, testDirectModelConnection } from './mobile_direct_llm.js?v=84';
import { syncGlobalDemoModeIndicator } from './onboarding_goals.js?v=84';

class _StudioModelsPanel {
 /* ==================== 11. 模型接入与按任务路由 ==================== */
 async renderModels(box) {
  const isMobView = this._isMobileTarget();
  const [data, prefsData, budgetResp] = await Promise.all([
   api.get('/api/system/models').catch(() => ({
    models: [{ id: 'mock', name: '离线内置占位模型', provider: 'mock', model: 'mock', context_window: 32000 }],
    routes: {},
    tasks: {},
    demo_mode: true,
   })),
   isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/system/preferences').catch(() => null),
   isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/system/budget').catch(() => null),
  ]);
  syncGlobalDemoModeIndicator(this.app, data);
  const budgetCfg = budgetResp?.config || {
   subscription_daily_call_limit: 0,
   subscription_daily_token_limit: 0,
   payg_daily_usd_limit: 0,
   aux_daily_call_limit: 0,
   aux_use_paid_model: true,
   price_table: {},
   rollover_hour: 0,
  };
  const budgetSt = budgetResp?.status || {
   logical_date: new Date().toISOString().slice(0, 10),
   rollover_hour: budgetCfg.rollover_hour ?? 0,
   subscription: { show_usd: false, calls: 0, call_limit: 0, call_ratio: 0, tokens: 0, token_limit: 0, token_ratio: 0, exceeded: false, reason: '' },
   payg: {
    show_usd: true,
    calls: 0,
    tokens: 0,
    cost: 0,
    usd_limit: 0,
    usd_ratio: 0,
    exceeded: false,
    breakdown: {
     chat: { calls: 0, tokens: 0, cost: 0 },
     summarize: { calls: 0, tokens: 0, cost: 0 },
     memory: { calls: 0, tokens: 0, cost: 0 },
     embed: { calls: 0, tokens: 0, cost: 0 },
     rerank: { calls: 0, tokens: 0, cost: 0 },
     other: { calls: 0, tokens: 0, cost: 0 },
    },
   },
  };
  const defaultPriceTable = budgetResp?.default_price_table || {};
  const privPrefs = prefsData?.privacy || {};
  let allowLanServices = Boolean(privPrefs.allow_lan_services);
  let allowLanOllama = Boolean(allowLanServices || privPrefs.allow_lan_ollama);
  const airgappedOffline = Boolean(privPrefs.airgapped_offline ?? privPrefs.local_only);
  const cleanName = (raw) =>
   String(raw || '')
    .replace(/\s*[\(（]\s*(?:Token\s*Plan|按量接口|均衡主力|主力模型|极速轻量|极速直出|深度思考|轻量极速|主力|极速|轻量)\s*[\)）]/gi, '')
    .trim();

  const models = (data.models || [])
   .filter((m) => m.id === 'mock' || String(m.model || '').trim().toLowerCase() !== 'auto')
   .map((m) => ({ ...m, name: cleanName(m.name) || m.model || '自定义模型' }));
  const routes = data.routes || {};
  const tasks = data.tasks || {};
  const routedSet = new Set(Object.values(routes));
  const rawKeyStorage = data.key_storage || models.find((m) => m.key_storage)?.key_storage || '';
  const keyStorageMeta =
   rawKeyStorage === 'keyring'
    ? { label: '密钥存储：系统钥匙串', cls: 'ok', desc: 'API 密钥由操作系统凭据管理器加密托管，绝不明文落盘' }
    : rawKeyStorage === 'dpapi'
    ? { label: '密钥存储：Windows DPAPI 硬件加密', cls: 'ok', desc: 'API 密钥经 Windows DPAPI 加密保存，零明文 secrets.json' }
    : rawKeyStorage === 'ephemeral'
    ? { label: '密钥存储：隔离临时内存', cls: 'warn', desc: '受限或测试模式下仅留存当前进程内存，不写入磁盘或系统凭据库' }
    : { label: isMobView ? '密钥存储：设备本地加密' : '密钥存储：安全托管', cls: 'ok', desc: 'API 密钥仅保存于本机受保护凭据区' };

  // 检测是否存在相同 (provider + base_url + model) 的重复注册项
  const seenSig = new Map();
  const dupIds = [];
  for (const m of models) {
   if (m.id === 'mock') continue;
   const sig = `${(m.provider || 'openai').toLowerCase()}|${(m.base_url || '').replace(/\/+$/, '').toLowerCase()}|${(m.model || '').toLowerCase()}`;
   if (seenSig.has(sig) && !routedSet.has(m.id)) {
    dupIds.push(m.id);
   } else {
    seenSig.set(sig, m.id);
   }
  }

  const hostTag = (u, provider) => {
   if (provider === 'mock' || !u) return '内置占位';
   if (u.includes('qianwenaiapi.com') || u.includes('dashscope')) return '通义千问';
   if (u.includes('deepseek')) return 'DeepSeek';
   if (u.includes('siliconflow')) return '硅基流动';
   if (u.includes('bigmodel')) return '智谱 GLM';
   if (u.includes('moonshot')) return '月之暗面';
   if (u.includes('openai.com')) return 'OpenAI';
   if (u.includes('anthropic')) return 'Claude';
   if (u.includes('googleapis')) return 'Gemini';
   if (isLoopbackUrl(u)) return '本机端侧';
   try {
    const h = new URL(u).hostname;
    if (/^(?:192\.168\.|10\.|172\.(?:1[6-9]|2\d|3[01])\.)/.test(h)) return this._isMobileTarget() ? '已配对电脑' : '局域网模型服务';
    return h;
   } catch {
    return '自定义网关';
   }
  };

  const directModels = listDirectModels();
  const directProviders = listDirectProviders();
  const activeDirect = getActiveDirectModel();
  const customProviders = directProviders.filter((p) => p.isCustom);

  const llmTab = this._llmProviderTab || 'third_party'; // 'third_party' | 'custom'
  const selectedPresetId =
   this._llmSelectedPresetId ||
   (activeDirect && !getDirectProvider(activeDirect.providerId)?.isCustom ? activeDirect.providerId : '') ||
   directProviders.find((p) => !p.isCustom)?.id ||
   'bailian_payg';
  const curPreset = findDirectProviderPreset(selectedPresetId) || DIRECT_PROVIDER_PRESETS[0];
  const savedThirdParty = getDirectProvider(curPreset.id);
  const isLocalThird = Boolean(curPreset.isOnDevice || curPreset.id === 'ondevice_gguf');

  const selectedCustomId = this._llmSelectedCustomId ?? customProviders[0]?.id ?? '__new__';
  const savedCustom = selectedCustomId !== '__new__' ? getDirectProvider(selectedCustomId) : null;

  const domesticPresets = DIRECT_PROVIDER_PRESETS.filter((p) => p.region === 'domestic');
  const globalPresets = DIRECT_PROVIDER_PRESETS.filter((p) => p.region === 'global');
  const localPresets = DIRECT_PROVIDER_PRESETS.filter((p) => p.region === 'local');
  const renderPresetOpts = (arr) =>
   arr
    .map((pr) => {
     const sv = getDirectProvider(pr.id);
     const mark = sv?.has_key ? ` · 已配置(${sv.models?.length || 0})` : '';
     return `<option value="${esc(pr.id)}" ${pr.id === curPreset.id ? 'selected' : ''}>${esc(pr.label)}${esc(mark)}</option>`;
    })
    .join('');

  const safeHttpUrl = (u) => (/^https?:\/\//i.test(String(u || '').trim()) ? String(u).trim() : '');

  const renderCatalogSection = (provObj, isCustomMode) => {
   const catModels = Array.isArray(provObj?.models) ? provObj.models : [];
   const activeId = activeDirect?.id || '';
   const provId = provObj?.id || (isCustomMode ? '' : curPreset.id);
   return `
    <div class="kw-llm-catalog-sec">
     <div class="row-between" style="gap:8px;align-items:center;margin-bottom:8px">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
       <span style="font-size:13.5px;font-weight:600;color:var(--ink)">可用模型</span>
       ${catModels.length ? `<span class="chip">${catModels.length} 个</span>` : ''}
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
       <button type="button" class="btn sm ghost" id="btnManualAddCatalogModel">+ 手动添加</button>
       <button type="button" class="btn sm" id="btnFetchAvailModels">拉取模型列表</button>
      </div>
     </div>

     ${
      catModels.length
       ? `<div class="kw-llm-catalog-list">
          ${catModels
           .map((m) => {
            const fullId = provId ? makeProviderModelEntryId(provId, m.id) : '';
            const isDef = Boolean(fullId && fullId === activeId);
            const ctxK = Math.round((Number(m.contextWindow) || 128000) / 1000);
            return `<div class="kw-llm-cat-row ${isDef ? 'is-default' : ''}">
             <div style="min-width:0;flex:1">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0">
               <code class="mono kw-break-anywhere" style="font-size:12.5px;font-weight:600">${esc(m.id)}</code>
               ${isDef ? `<span class="chip accent">${isMobView ? '手机默认' : '默认'}</span>` : ''}
              </div>
              <div class="tiny" style="margin-top:2px">上下文 ${ctxK}K</div>
             </div>
             <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center">
              ${!isDef ? `<button type="button" class="btn sm ghost" data-cat-default="${esc(m.id)}" title="设为新对话默认模型">设为默认</button>` : ''}
              <button type="button" class="btn sm ghost" data-cat-ctx="${esc(m.id)}" data-cat-ctx-val="${Number(m.contextWindow || 128000)}" title="调整该模型上下文上限">${ctxK}K</button>
              <button type="button" class="btn sm ghost" data-cat-test="${esc(m.id)}">测速</button>
              <button type="button" class="icon-btn sm danger" data-cat-rm="${esc(m.id)}" title="从列表移除">×</button>
             </div>
            </div>`;
           })
           .join('')}
         </div>`
       : `<div class="kw-llm-catalog-empty">填好密钥后点“拉取模型列表”，或点“+ 手动添加”输入模型 ID。</div>`
     }

     <div id="manualAddInlineBox" class="card" style="display:none;margin-top:8px;padding:10px;background:var(--bg-subtle);border-color:var(--accent)">
      <div class="tiny" style="margin-bottom:5px;font-weight:600">输入模型 ID</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
       <input class="input mono" id="manualCatMid" style="flex:1 1 160px;min-width:0" placeholder="如 gpt-4o / qwen-plus / deepseek-chat">
       <input class="input mono" type="number" id="manualCatCtx" value="128000" step="1000" min="4096" style="width:96px" title="上下文上限 Tokens">
       <button type="button" class="btn sm primary" id="btnConfirmManualCat">加入</button>
       <button type="button" class="btn sm ghost" id="btnCancelManualCat">取消</button>
      </div>
     </div>
     <div style="display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap;margin-top:12px">
      <button type="button" class="btn sm" id="btnTestCurrentProvider">${isMobView ? '测试连通' : '测试连接'}</button>
      <button type="button" class="btn sm primary" id="btnSaveProviderConfig">${isMobView ? '保存配置' : isCustomMode ? '保存接口' : '保存配置'}</button>
     </div>
     <div id="dmLiveTestOut" class="tiny" style="display:none;margin-top:8px;padding:8px 10px;border-radius:9px;background:var(--bg-subtle)"></div>
    </div>
   `;
  };

  const configuredProviders = listDirectProviders().filter((pr) => pr.has_key || (pr.models || []).length > 0 || pr.isCustom);

  // 按「供应商 + API 地址」把服务端模型分组，便于区分第三方供应商 / 自定义 API 并支持整组统一修改与统一删除
  const maskPrivateUrl = (u) => {
   const s = String(u || '').trim();
   if (!s) return '';
   if (s.startsWith('__ondevice_port__:')) return `本机端口 ${s.split(':')[1] || ''}`;
   return s.replace(/\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b/g, '局域网主机');
  };
  const normBaseUrl = (u) => String(u || '').trim().replace(/\/+$/, '').toLowerCase();
  const findPresetByBaseUrl = (u) => {
   const nu = normBaseUrl(u);
   if (!nu) return null;
   const exact = DIRECT_PROVIDER_PRESETS.find((pr) => normBaseUrl(pr.baseUrl) === nu);
   if (exact) return exact;
   try {
    const host = new URL(u).hostname.toLowerCase();
    return DIRECT_PROVIDER_PRESETS.find((pr) => {
     try {
      return pr.baseUrl && new URL(pr.baseUrl).hostname.toLowerCase() === host;
     } catch {
      return false;
     }
    }) || null;
   } catch {
    return null;
   }
  };
  const KNOWN_TP_HOST_RE = /qianwenaiapi\.com|dashscope\.aliyuncs\.com|deepseek\.com|siliconflow|bigmodel\.cn|moonshot\.cn|openai\.com|anthropic\.com|googleapis\.com|openrouter\.ai|volces\.com|minimaxi\.com|stepfun\.com|hunyuan\.cloud\.tencent\.com|groq\.com|together\.xyz|fireworks\.ai|mistral\.ai|x\.ai|azure\.com/i;

  const mockModel = models.find((m) => m.id === 'mock') || null;
  const serverGroupMap = new Map();
  for (const m of models) {
   if (m.id === 'mock') continue;
   const prov = String(m.provider || 'openai').trim().toLowerCase();
   const bNorm = normBaseUrl(m.base_url);
   const gKey = `${prov}|${bNorm || 'default'}`;
   if (!serverGroupMap.has(gKey)) {
    const presetHit = findPresetByBaseUrl(m.base_url);
    const explicitKind = m.extra?.source_kind;
    const isLocalHost = isLoopbackUrl(m.base_url || '');
    const sourceKind =
     explicitKind === 'custom' || explicitKind === 'third_party'
      ? explicitKind
      : presetHit || isLocalHost || KNOWN_TP_HOST_RE.test(m.base_url || '')
      ? 'third_party'
      : 'custom';
    const label =
     String(m.extra?.provider_label || '').trim() ||
     presetHit?.label ||
     hostTag(m.base_url, m.provider);
    serverGroupMap.set(gKey, {
     key: gKey,
     label,
     sourceKind, // 'third_party' | 'custom'
     provider: prov,
     baseUrl: String(m.base_url || '').trim(),
     displayUrl: maskPrivateUrl(m.base_url) || '默认接口地址',
     presetId: m.extra?.provider_id || presetHit?.id || '',
     models: [],
    });
   }
   serverGroupMap.get(gKey).models.push(m);
  }
  const allServerGroups = Array.from(serverGroupMap.values()).sort((a, b) => {
   const aDef = a.models.some((x) => x.id === routes.chat) ? 1 : 0;
   const bDef = b.models.some((x) => x.id === routes.chat) ? 1 : 0;
   if (aDef !== bDef) return bDef - aDef;
   if (a.sourceKind !== b.sourceKind) return a.sourceKind === 'third_party' ? -1 : 1;
   return b.models.length - a.models.length;
  });
  const serverGroupFilter = this._serverModelFilter || 'all'; // 'all' | 'third_party' | 'custom'
  const filteredServerGroups =
   serverGroupFilter === 'all'
    ? allServerGroups
    : allServerGroups.filter((g) => g.sourceKind === serverGroupFilter);
  const tpGroupCount = allServerGroups.filter((g) => g.sourceKind === 'third_party').length;
  const customGroupCount = allServerGroups.filter((g) => g.sourceKind === 'custom').length;
  if (this._serverModelsOpen === undefined) {
   this._serverModelsOpen = !isMobView;
  }

  const usableActiveDirect = activeDirect && (activeDirect.has_key || activeDirect.isOnDevice) ? activeDirect : null;
  const pcRoutedModel = !isMobileUnconfigured()
   ? models.find((x) => x.id === routes.chat && x.id !== 'mock') || null
   : null;
  const effectiveDefaultInfo = isMobView
   ? usableActiveDirect
     ? {
        label: `手机直连默认：${usableActiveDirect.model}`,
        cls: 'ok',
        sub: !isMobileUnconfigured()
         ? '手机已配模型优先走本机直连（零电脑中转延迟）；未配的模型可随时切换或由已连电脑兜底代调。'
         : '当前对话直接由手机端请求模型接口，低延迟响应。',
       }
     : pcRoutedModel
     ? {
        label: `电脑兜底默认：${pcRoutedModel.name}`,
        cls: 'accent',
        sub: '手机暂未配置本机直连密钥，当前自动通过已连电脑代调；在上方配置手机模型后将自动优先走手机直连。',
       }
     : {
        label: '尚未配置可用模型',
        cls: 'warn',
        sub: '',
       }
   : pcRoutedModel
   ? { label: `默认：${pcRoutedModel.name}`, cls: 'ok', sub: '' }
   : usableActiveDirect
   ? { label: `默认：${usableActiveDirect.model}`, cls: 'ok', sub: '' }
   : null;

  const isDemoModeModels = Boolean(data.demo_mode && !usableActiveDirect);
  const invalidKeyModels = models.filter((m) => m.id !== 'mock' && m.health?.auth_invalid);
  const realNonMockModels = models.filter((m) => m.id !== 'mock');
  const subSt = budgetSt.subscription || {};
  const paygSt = budgetSt.payg || {};
  const paygBk = paygSt.breakdown || {};
  const subCallPct = subSt.call_limit > 0 ? Math.min(100, Math.round((subSt.call_ratio || 0) * 100)) : 0;
  const subTokPct = subSt.token_limit > 0 ? Math.min(100, Math.round((subSt.token_ratio || 0) * 100)) : 0;
  const paygUsdPct = paygSt.usd_limit > 0 ? Math.min(100, Math.round((paygSt.usd_ratio || 0) * 100)) : 0;

  // 构建可编辑参考价目表行（合并已配置按量模型 + 用户已编辑条目 + 常用默认规则）
  const priceRowsMap = new Map();
  const addPriceRow = (key, entry, isConfigured = false) => {
   const k = String(key || '').trim();
   if (!k || priceRowsMap.has(k.toLowerCase())) return;
   priceRowsMap.set(k.toLowerCase(), {
    key: k,
    label: entry?.label || k,
    price_in: Number(entry?.price_in ?? 0),
    price_out: Number(entry?.price_out ?? 0),
    price_embed: entry?.price_embed ?? null,
    price_rerank: entry?.price_rerank ?? null,
    isConfigured,
   });
  };
  for (const [k, v] of Object.entries(budgetCfg.price_table || {})) {
   addPriceRow(k, v, true);
  }
  for (const m of realNonMockModels) {
   if (m.billing_track !== 'payg') continue;
   const mk = String(m.model || '').trim();
   if (!mk) continue;
   const defMatch = defaultPriceTable[mk.toLowerCase()] || Object.entries(defaultPriceTable).find(([dk]) => mk.toLowerCase().includes(dk))?.[1];
   addPriceRow(mk, {
    label: m.name || mk,
    price_in: Number(m.price_in || defMatch?.price_in || 0),
    price_out: Number(m.price_out || defMatch?.price_out || 0),
    price_embed: defMatch?.price_embed ?? null,
    price_rerank: defMatch?.price_rerank ?? null,
   }, true);
  }
  for (const defKey of ['deepseek-chat', 'qwen-plus', 'gpt-4o', 'bge-m3', 'bge-reranker']) {
   if (defaultPriceTable[defKey]) addPriceRow(defKey, defaultPriceTable[defKey], false);
  }
  const savedPriceKeys = new Set(Object.keys(budgetCfg.price_table || {}).map((k) => String(k).toLowerCase()));
  const editablePriceRows = Array.from(priceRowsMap.values());

  const billingBadgeHTML = (m) => {
   const bm = m.billing_mode || (m.is_local ? 'local' : 'payg');
   if (bm === 'subscription') return '<span class="chip accent">包月配额轨</span>';
   if (bm === 'free') return '<span class="chip">免费配额轨</span>';
   if (bm === 'local') return '<span class="chip">本地推理（需显式路由）</span>';
   return '<span class="chip">按量参考轨</span>';
  };
  const healthBadgeHTML = (m) => {
   const h = m.health;
   if (!h || !h.status) return '';
   if (h.auth_invalid) {
    const codeTxt = h.http_status ? `HTTP ${h.http_status}` : '未填密钥';
    return `<span class="chip" data-health-badge="auth_invalid" style="border-color:var(--err);color:var(--err);background:color-mix(in srgb, var(--err) 12%, transparent)">△ ${esc(codeTxt)} 密钥失效</span>`;
   }
   if (h.ok === true) {
    return `<span class="chip ok" data-health-badge="healthy">正常${h.latency_ms != null ? ` · ${h.latency_ms}ms` : ''}</span>`;
   }
   if (h.status === 'blocked_airgapped') {
    return `<span class="chip warn" data-health-badge="blocked_airgapped">纯断网已拦截</span>`;
   }
   return `<span class="chip warn" data-health-badge="${esc(h.status)}">△ 异常${h.http_status ? ` ${h.http_status}` : ''}</span>`;
  };

  box.innerHTML = `
   <div class="row-between" style="margin-bottom:10px;flex-wrap:wrap;gap:8px;min-width:0;align-items:center">
    <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;min-width:0;max-width:100%">
     <b style="font-size:var(--fs-ui);font-weight:600">${isMobView ? '手机模型设置' : '模型服务'}</b>
     ${
      effectiveDefaultInfo && !(isMobView && (isDemoModeModels || (!usableActiveDirect && !pcRoutedModel)))
       ? `<span class="chip ${effectiveDefaultInfo.cls} kw-def-model-chip" style="max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(effectiveDefaultInfo.label)}">${esc(effectiveDefaultInfo.label)}</span>`
       : !isMobView && !effectiveDefaultInfo
       ? `<span class="chip warn" id="kwModelsDemoChip">◇ 离线演示模式</span>`
       : ''
     }
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
     ${!isMobileUnconfigured() ? `<button type="button" class="btn sm" id="btnHealthCheckAllModels" title="并发检测全部云端账号连通性与密钥状态">一键检测连通</button>` : ''}
     <button type="button" class="btn sm" id="btnOpenCustomApiModal">自定义接口${customProviders.length ? ` (${customProviders.length})` : ''}</button>
     <button type="button" class="btn sm ${isDemoModeModels && !isMobView ? '' : 'primary'}" id="btnOpenThirdPartyModal">+ 接入平台</button>
    </div>
   </div>

   ${
    isDemoModeModels && !isMobView
     ? `<div class="card" id="kwModelsDemoBanner" style="margin-bottom:10px;padding:10px 13px;border-color:color-mix(in srgb, var(--warn) 42%, var(--line));background:color-mix(in srgb, var(--warn) 6%, var(--bg-elev));display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
         <div style="min-width:0;flex:1 1 240px">
          <div style="font-size:var(--fs-sm);font-weight:600;color:var(--ink)">当前为离线演示模式</div>
          <div class="tiny" style="margin-top:2px">填入任意云端模型密钥或包月套餐，即可开启真实对话与智能整理。</div>
         </div>
         <button type="button" class="btn sm primary" id="btnDemoBannerConnect">+ 立即接入</button>
        </div>`
     : ''
   }

   ${
    !isMobileUnconfigured()
     ? `<div id="kwHealthCheckSummary" class="card" style="margin-bottom:12px;padding:11px 14px;display:${invalidKeyModels.length || this._lastHealthSummary ? 'grid' : 'none'};gap:8px;border-color:${invalidKeyModels.length ? 'var(--err)' : 'var(--line)'}">
         ${
          this._lastHealthSummary
           ? `<div class="row-between" style="flex-wrap:wrap;gap:6px">
               <b style="font-size:13px">一键验活结果：已查 ${this._lastHealthSummary.checked} 个云端账号 · 正常 ${this._lastHealthSummary.healthy_count} 个${
                this._lastHealthSummary.invalid_key_count
                 ? ` · <span style="color:var(--err)">失效密钥 (401/403) ${this._lastHealthSummary.invalid_key_count} 个</span>`
                 : ''
               }${this._lastHealthSummary.skipped_local_count ? ` · 本地锁跳过 ${this._lastHealthSummary.skipped_local_count} 个` : ''}</b>
              </div>`
           : invalidKeyModels.length
             ? `<div style="font-size:13px;font-weight:600;color:var(--err)">△ 检测到 ${invalidKeyModels.length} 个云端模型密钥失效（401 / 403），请及时更换密钥</div>`
             : ''
         }
         ${
          invalidKeyModels.length
           ? `<div style="display:grid;gap:6px">
               ${invalidKeyModels
                .map(
                 (im) => `<div data-invalid-key-row="${esc(im.id)}" style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;padding:7px 10px;border-radius:9px;background:color-mix(in srgb, var(--err) 9%, var(--bg-subtle));border:1px solid color-mix(in srgb, var(--err) 45%, transparent)">
                   <div style="min-width:0;flex:1">
                    <span class="chip" style="border-color:var(--err);color:var(--err);margin-right:6px">${esc(im.health?.http_status ? `HTTP ${im.health.http_status}` : '未填密钥')}</span>
                    <b style="font-size:12.5px">${esc(im.name)}</b>
                    <span class="tiny" style="margin-left:6px;color:var(--err)">${esc((im.health?.error_code ? formatApiError(im.health, getUiLang()) : '') || im.health?.error || '密钥无效或权限不足')}</span>
                   </div>
                   <button type="button" class="btn sm" data-fix-invalid-m="${esc(im.id)}">更换密钥</button>
                  </div>`
                )
                .join('')}
              </div>`
           : ''
         }
        </div>`
     : ''
   }

   ${
    isMobView && effectiveDefaultInfo?.sub && !(isMobileUnconfigured() && !configuredProviders.length)
     ? `<div class="card" style="margin-bottom:12px;padding:10px 12px;background:var(--bg-subtle);font-size:12.5px;line-height:1.55;color:var(--ink-2)">
        ${esc(effectiveDefaultInfo.sub)}
       </div>`
     : ''
   }

   ${
    !isMobileUnconfigured()
     ? `<div class="card" id="kwModelPrivacyCard" style="margin-bottom:12px;padding:11px 14px;display:grid;gap:8px">
         <div class="row-between" style="gap:8px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
           <span class="chip ${keyStorageMeta.cls}" id="kwKeyStorageBadge" title="${esc(keyStorageMeta.desc)}">${esc(keyStorageMeta.label)}</span>
           ${airgappedOffline ? `<span class="chip warn" id="kwAirgappedModelBadge">纯断网保护中 · 云端模型已拦截</span>` : ''}
          </div>
          <span class="tiny" style="color:var(--ink-3)">密钥仅保存在本机，绝不随同步上传</span>
         </div>
         <div class="row-between" style="gap:10px;padding-top:8px;border-top:1px solid var(--line)">
          <div style="min-width:0;flex:1">
           <div style="font-size:13px;font-weight:600;color:var(--ink)">允许连接本机或局域网本地模型</div>
           <div class="tiny" style="margin-top:2px">兼容 Ollama / LM Studio 等本地服务；后台任务默认不唤醒本地模型。</div>
          </div>
          <label class="switch" title="允许本机与局域网模型服务访问">
           <input type="checkbox" id="chkAllowLanOllama" ${allowLanOllama ? 'checked' : ''}>
           <span class="track"></span>
          </label>
         </div>
        </div>

        <div class="card" id="kwDualTrackBudgetCard" style="margin-bottom:12px;padding:13px 15px;display:grid;gap:12px">
         <div class="row-between" style="flex-wrap:wrap;gap:8px">
          <div>
           <b style="font-size:14px">每日配额与预算上限</b>
           <div class="tiny" style="margin-top:2px">今日 <b class="mono">${esc(budgetSt.logical_date || '')}</b> · 每日 <b class="mono">${String(Number(budgetSt.rollover_hour ?? 0)).padStart(2, '0')}:00</b> 自动清零</div>
          </div>
          <span class="chip ok" id="kwBgLocalLockChip">后台不唤醒本地模型</span>
         </div>

         <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(250px, 1fr));gap:12px">
          <div id="kwBudgetTrackSub" style="padding:11px 12px;border-radius:11px;background:var(--bg-subtle);border:1px solid ${subSt.exceeded ? 'var(--err)' : 'var(--line)'};display:grid;gap:8px">
           <div class="row-between" style="gap:6px;flex-wrap:wrap">
            <b style="font-size:13px">套餐与免费额度</b>
            <span class="chip ${subSt.exceeded ? 'warn' : 'ok'}" id="kwSubBudgetBadge">${subSt.exceeded ? '已达上限' : '配额正常'}</span>
           </div>
           <div class="tiny">按调用次数与字数统计包月套餐或免费模型额度。</div>
           <div>
            <div class="row-between tiny">
             <span>今日调用</span>
             <span class="mono"><b>${Number(subSt.calls || 0)}</b>${subSt.call_limit > 0 ? ` / ${subSt.call_limit} 次 (${subCallPct}%)` : ' 次 · 不限'}</span>
            </div>
            <div style="height:6px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:4px">
             <div style="height:100%;width:${subCallPct}%;background:${subSt.calls_exceeded ? 'var(--err)' : 'var(--accent)'};transition:width .25s ease"></div>
            </div>
           </div>
           <div>
            <div class="row-between tiny">
             <span>今日 Token</span>
             <span class="mono"><b>${Number(subSt.tokens || 0).toLocaleString()}</b>${subSt.token_limit > 0 ? ` / ${Number(subSt.token_limit).toLocaleString()} (${subTokPct}%)` : ' · 不限'}</span>
            </div>
            <div style="height:6px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:4px">
             <div style="height:100%;width:${subTokPct}%;background:${subSt.tokens_exceeded ? 'var(--err)' : 'var(--ok)'};transition:width .25s ease"></div>
            </div>
           </div>
           <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:2px;align-items:end">
            <label class="tiny" style="display:grid;gap:3px">
             <span>每日次数上限 (0 不限)</span>
             <input class="input mono" type="number" min="0" step="1" id="budSubCallLimit" value="${Number(budgetCfg.subscription_daily_call_limit || 0)}">
            </label>
            <label class="tiny" style="display:grid;gap:3px">
             <span>每日 Token 上限 (0 不限)</span>
             <input class="input mono" type="number" min="0" step="1000" id="budSubTokenLimit" value="${Number(budgetCfg.subscription_daily_token_limit || 0)}">
            </label>
           </div>
          </div>

          <div id="kwBudgetTrackPayg" style="padding:11px 12px;border-radius:11px;background:var(--bg-subtle);border:1px solid ${paygSt.exceeded ? 'var(--err)' : 'var(--line)'};display:grid;gap:8px">
           <div class="row-between" style="gap:6px;flex-wrap:wrap">
            <b style="font-size:13px">按量费用参考 (USD)</b>
            <span class="chip ${paygSt.exceeded ? 'warn' : 'ok'}" id="kwPaygBudgetBadge">${paygSt.exceeded ? '已达上限' : '预算正常'}</span>
           </div>
           <div class="tiny">按单价估算当日主对话与后台辅助开销，超额自动提醒。</div>
           <div>
            <div class="row-between tiny">
             <span>今日估算</span>
             <span class="mono"><b>$${Number(paygSt.cost || 0).toFixed(4)}</b>${paygSt.usd_limit > 0 ? ` / $${Number(paygSt.usd_limit).toFixed(2)} (${paygUsdPct}%)` : ' · 不限'}</span>
            </div>
            <div style="height:6px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:4px">
             <div style="height:100%;width:${paygUsdPct}%;background:${paygSt.exceeded ? 'var(--err)' : 'var(--accent)'};transition:width .25s ease"></div>
            </div>
           </div>
           <div class="tiny mono" style="line-height:1.5;color:var(--ink-3)">
            对话 $${Number(paygBk.chat?.cost || 0).toFixed(4)} · 摘要 $${Number(paygBk.summarize?.cost || 0).toFixed(4)} · 记忆 $${Number(paygBk.memory?.cost || 0).toFixed(4)}
           </div>
           <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:2px;align-items:end">
            <label class="tiny" style="display:grid;gap:3px">
             <span>每日金额上限 USD</span>
             <input class="input mono" type="number" min="0" step="0.05" id="budPaygUsdLimit" value="${Number(budgetCfg.payg_daily_usd_limit || 0)}">
            </label>
            <label class="tiny" style="display:grid;gap:3px">
             <span>后台次数上限 (0 不限)</span>
             <input class="input mono" type="number" min="0" step="1" id="budAuxCallLimit" value="${Number(budgetCfg.aux_daily_call_limit || 0)}">
            </label>
           </div>
          </div>
         </div>

         <details class="kw-set-fold" id="kwRefPriceDetails">
          <summary style="padding:8px 2px">
           <span style="color:var(--ink-2);font-weight:500">自定义按量参考单价表</span>
           <span class="tiny" style="margin-left:auto">USD / 百万 Token</span>
          </summary>
          <div class="kw-set-fold-body" id="kwRefPriceTableWrap" data-edge-fade="x" style="padding:8px 0 4px;background:transparent;display:grid;gap:6px;overflow-x:auto">
           <table class="kw-table" style="font-size:12px">
            <thead>
             <tr>
              <th>模型标识</th>
              <th align="right">输入 $/1M</th>
              <th align="right">输出 $/1M</th>
              <th align="right">辅助 $/1M</th>
             </tr>
            </thead>
            <tbody>
             ${editablePriceRows
              .map(
               (pr) => `<tr data-pt-row="${esc(pr.key)}" data-pt-label="${esc(pr.label || pr.key)}" data-pt-saved="${savedPriceKeys.has(String(pr.key).toLowerCase()) ? '1' : '0'}">
                 <td><code class="mono">${esc(pr.key)}</code>${pr.label && pr.label !== pr.key ? `<span class="tiny" style="margin-left:5px">${esc(pr.label)}</span>` : ''}</td>
                 <td align="right"><input class="input mono" type="number" min="0" step="0.01" data-pt-in="${esc(pr.key)}" value="${Number(pr.price_in || 0)}" style="width:76px;height:28px;text-align:right"></td>
                 <td align="right"><input class="input mono" type="number" min="0" step="0.01" data-pt-out="${esc(pr.key)}" value="${Number(pr.price_out || 0)}" style="width:76px;height:28px;text-align:right"></td>
                 <td align="right"><input class="input mono" type="number" min="0" step="0.01" data-pt-aux="${esc(pr.key)}" value="${Number(pr.price_embed ?? pr.price_rerank ?? pr.price_in ?? 0)}" style="width:76px;height:28px;text-align:right"></td>
                </tr>`
              )
              .join('')}
            </tbody>
           </table>
           <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
            <input class="input mono" id="ptNewKey" placeholder="新增模型 ID（如 my-model）" style="flex:1 1 160px;height:30px">
            <input class="input mono" id="ptNewIn" type="number" min="0" step="0.01" placeholder="输入 $/1M" style="width:94px;height:30px">
            <input class="input mono" id="ptNewOut" type="number" min="0" step="0.01" placeholder="输出 $/1M" style="width:94px;height:30px">
           </div>
          </div>
         </details>

         <div class="row-between" style="flex-wrap:wrap;gap:8px">
          <label class="switch" style="font-size:12.5px">
           <input type="checkbox" id="budAuxPaid" ${budgetCfg.aux_use_paid_model !== false ? 'checked' : ''}>
           <span class="track"></span>
           <span>允许摘要与记忆提炼沿用当前付费模型</span>
          </label>
          <button type="button" class="btn sm" id="btnSaveDualBudget">保存预算设置</button>
         </div>
        </div>`
     : ''
   }

   ${
    configuredProviders.length
     ? `<div class="card" style="margin-bottom:14px;padding:12px 14px;min-width:0;overflow:hidden">
         <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
          <b>${isMobView ? `手机本机直连供应商 (${configuredProviders.length})` : `已配置直连供应商 (${configuredProviders.length})`}</b>
          ${usableActiveDirect ? `<span class="tiny">点下方模型标签可一键切换默认</span>` : ''}
         </div>
         <div style="display:grid;gap:9px;min-width:0">
          ${configuredProviders
           .map((pr) => {
            const pModels = Array.isArray(pr.models) ? pr.models.filter((m) => m && m.id && m.enabled !== false) : [];
            const prUsable = Boolean(pr.has_key || pr.isOnDevice);
            return `<div class="kw-direct-prov-card">
             <div class="kw-direct-prov-top">
              <div style="min-width:0;flex:1 1 180px">
               <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0">
                <b class="kw-break-anywhere" style="font-size:13.5px">${esc(pr.name || pr.id)}</b>
                <span class="chip ${pr.isCustom ? '' : 'accent'}">${pr.isCustom ? '自定义接口' : '主流平台'}</span>
                ${pr.has_key ? '<span class="chip ok">已配密钥</span>' : pr.isOnDevice ? '<span class="chip ok">本机免密</span>' : '<span class="chip warn">待填密钥</span>'}
                <span class="chip">${pModels.length} 个模型</span>
               </div>
               ${pr.baseUrl ? `<div class="tiny mono kw-url-ellipsis" style="margin-top:4px" title="${esc(maskPrivateUrl(pr.baseUrl))}">${esc(maskPrivateUrl(pr.baseUrl))}</div>` : ''}
              </div>
              <div class="kw-direct-prov-acts">
               <button type="button" class="btn sm ghost" data-discover-direct-prov="${esc(pr.id)}" title="从该接口实时查找并勾选模型">查找模型</button>
               <button type="button" class="btn sm" data-edit-direct-prov="${esc(pr.id)}" data-edit-direct-custom="${pr.isCustom ? '1' : '0'}">+ 新增 / 配置</button>
               <button type="button" class="btn sm ghost danger" data-del-direct-prov="${esc(pr.id)}" data-del-direct-name="${esc(pr.name || pr.id)}">删除</button>
              </div>
             </div>
             ${
              pModels.length
               ? `<div class="kw-direct-model-pills">
                  ${pModels
                   .map((pm) => {
                    const entryId = makeProviderModelEntryId(pr.id, pm.id);
                    const isDef = Boolean(usableActiveDirect && usableActiveDirect.id === entryId);
                    return `<button type="button" class="kw-direct-mpill ${isDef ? 'is-active' : ''}" ${
                     prUsable ? `data-set-direct-default="${esc(entryId)}" data-direct-model-label="${esc(pm.id)}"` : `data-edit-direct-prov="${esc(pr.id)}" data-edit-direct-custom="${pr.isCustom ? '1' : '0'}"`
                    } title="${prUsable ? (isDef ? '当前手机直连默认模型' : '点击设为手机直连默认模型') : '请先点配置填入 API 密钥'}">
                     <span class="mono kw-break-anywhere">${esc(pm.id)}</span>
                     <span class="kw-mpill-tag">${isDef ? '当前默认' : prUsable ? '设为默认' : '需填密钥'}</span>
                    </button>`;
                   })
                   .join('')}
                 </div>`
               : `<div class="tiny" style="color:var(--ink-3)">尚未勾选具体模型，点“查找模型”或“+ 新增与配置”即可添加。</div>`
             }
            </div>`;
           })
           .join('')}
         </div>
        </div>`
     : isMobileUnconfigured()
       ? `<div class="card" style="padding:16px 18px;margin-bottom:14px;display:grid;gap:6px">
           <div style="font-size:13.5px;font-weight:600;color:var(--ink)">尚未接入直连模型</div>
           <div class="tiny" style="line-height:1.6;color:var(--ink-2)">点上方「+ 接入平台」填入 API 密钥即可在手机独立对话；也可连接同一 Wi-Fi 的电脑同步模型与笔记。</div>
           <div style="display:flex;gap:10px;align-items:center;margin-top:2px">
            <button type="button" class="kw-slim-link" id="btnModelsEmptyGoSync" style="padding-left:0">连接电脑同步 →</button>
           </div>
          </div>`
       : ''
   }

   ${
    !isMobileUnconfigured()
     ? `<details class="card kw-set-fold" id="serverModelsDetails" style="padding:0;min-width:0;overflow:hidden" ${this._serverModelsOpen ? 'open' : ''}>
         <summary style="padding:12px 14px;cursor:pointer;font-weight:600;font-size:13.5px;color:var(--ink)">${
          isMobView
           ? `已连电脑端模型（${allServerGroups.length} 组 · ${models.length} 个）`
           : `服务端模型与路由（${allServerGroups.length} 组 · ${models.length} 个）`
         }</summary>
         <div class="kw-set-fold-body" style="padding:12px 14px 14px;border-top:1px solid var(--line);display:grid;gap:12px;min-width:0;background:transparent">
          <div class="row-between" style="flex-wrap:wrap;gap:8px;min-width:0">
           <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;max-width:100%">
            <span class="tiny kw-break-anywhere">${isMobView ? '电脑端默认模型' : '默认主力'}：<b>${esc(models.find((x) => x.id === routes.chat)?.name || routes.chat || '未设置')}</b></span>
            <div class="seg" id="serverModelFilterSeg" style="max-width:100%;overflow-x:auto">
             <button type="button" data-smf="all" class="${serverGroupFilter === 'all' ? 'on' : ''}">全部 ${allServerGroups.length}</button>
             <button type="button" data-smf="third_party" class="${serverGroupFilter === 'third_party' ? 'on' : ''}">主流平台 ${tpGroupCount}</button>
             <button type="button" data-smf="custom" class="${serverGroupFilter === 'custom' ? 'on' : ''}">自定义 ${customGroupCount}</button>
            </div>
           </div>
           <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${dupIds.length ? `<button type="button" class="btn sm" id="btnDedupeModels">清理 ${dupIds.length} 个重复项</button>` : ''}
            <button type="button" class="btn sm" id="btnAddModel">+ 添加服务端模型</button>
           </div>
          </div>

          <div class="model-list-stack">
           ${
            filteredServerGroups.length
             ? filteredServerGroups
               .map((grp) => {
                const keyCnt = grp.models.filter((x) => x.has_key).length;
                const allHaveKey = keyCnt === grp.models.length;
                const hasDefault = grp.models.some((x) => routes.chat === x.id);
                return `<div class="kw-mgroup-card ${hasDefault ? 'is-routed' : ''}" data-mgroup-key="${esc(grp.key)}">
                 <div class="kw-mgroup-head">
                  <div class="kw-mgroup-meta">
                   <div class="kw-mgroup-title-row">
                    <span class="kw-mgroup-dot ${allHaveKey ? 'is-ok' : 'is-warn'}"></span>
                    <b class="kw-mgroup-name">${esc(grp.label)}</b>
                    <span class="chip ${grp.sourceKind === 'third_party' ? 'accent' : ''}">${grp.sourceKind === 'third_party' ? '第三方供应商' : '自定义 API'}</span>
                    <span class="chip">${esc(grp.provider.toUpperCase())} · ${grp.models.length} 个模型</span>
                    <span class="chip ${allHaveKey ? 'ok' : 'warn'}">${allHaveKey ? '密钥已存' : keyCnt > 0 ? `缺 ${grp.models.length - keyCnt} 个密钥` : '待填密钥'}</span>
                   </div>
                   <div class="kw-mgroup-url mono tiny" title="${esc(grp.displayUrl)}">API：${esc(grp.displayUrl)}</div>
                  </div>
                  <div class="kw-mgroup-acts">
                   <button type="button" class="btn sm primary" data-grp-quick-toggle="${esc(grp.key)}" title="直接在此 API 下输入新增一个模型（自动复用当前地址与密钥）">+ 新增模型</button>
                   <button type="button" class="btn sm" data-grp-discover="${esc(grp.key)}" title="直接通过当前 API 与已存密钥拉取可用模型列表并勾选添加">查找模型</button>
                   <button type="button" class="btn sm ghost" data-grp-add="${esc(grp.key)}" title="打开该供应商完整配置面板">管理目录</button>
                   <button type="button" class="btn sm ghost" data-grp-edit="${esc(grp.key)}" title="统一修改该分组下全部模型的 API 地址、协议或密钥">统一修改</button>
                   <button type="button" class="btn sm ghost danger" data-grp-del="${esc(grp.key)}" title="一键删除该供应商/API 下的全部模型">统一删除</button>
                  </div>
                 </div>

                 <div class="kw-mgroup-quick-add" data-grp-quick-box="${esc(grp.key)}" style="display:none">
                  <div class="kw-mgroup-quick-row">
                   <input class="input mono" data-grp-q-mid placeholder="输入新模型 ID（如 deepseek-reasoner / qwen-max / gpt-4.1）" style="flex:1 1 210px;height:34px">
                   <input class="input" data-grp-q-name placeholder="显示名称（选填，默认同模型 ID）" style="flex:0 1 175px;height:34px">
                   <input class="input mono" type="number" data-grp-q-ctx value="128000" min="4096" step="1000" style="width:94px;height:34px" title="最大上下文长度 Tokens">
                   <button type="button" class="btn sm primary" data-grp-q-submit="${esc(grp.key)}">添加</button>
                   <button type="button" class="btn sm" data-grp-discover="${esc(grp.key)}">从接口查找…</button>
                   <button type="button" class="btn sm ghost" data-grp-q-cancel="${esc(grp.key)}">收起</button>
                  </div>
                  <div class="tiny" style="margin-top:5px">自动复用当前 API 地址（<code class="mono">${esc(grp.displayUrl)}</code>）${keyCnt > 0 ? '与已加密保存的密钥，无需重复填写' : ''}；按 Enter 即可直接添加。</div>
                 </div>

                 <div class="kw-mgroup-list">
                  ${grp.models
                   .map((m) => {
                    const isDefault = routes.chat === m.id;
                    const ctxK = m.context_window ? `${Math.round(m.context_window / 1000)}K` : '32K';
                    const isAuthBad = Boolean(m.health?.auth_invalid);
                    return `<div class="kw-mgroup-item ${isDefault ? 'is-routed' : ''}" data-model-id="${esc(m.id)}" data-health-status="${esc(m.health?.status || '')}" style="${isAuthBad ? 'border-color:var(--err);background:color-mix(in srgb, var(--err) 6%, transparent)' : ''}">
                     <div class="kw-mgroup-item-info">
                      <div class="kw-mgroup-item-top">
                       <span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${isAuthBad ? 'var(--err)' : m.has_key ? 'var(--ok)' : 'var(--warn)'};flex:none"></span>
                       <b class="kw-break-anywhere" style="font-size:13px">${esc(m.name)}</b>
                       ${isDefault ? `<span class="chip ${isMobView && usableActiveDirect ? '' : 'accent'}">${isMobView ? (usableActiveDirect ? '电脑备用默认' : '电脑兜底默认') : '默认'}</span>` : ''}
                       ${billingBadgeHTML(m)}
                       ${healthBadgeHTML(m)}
                       <code class="mono tiny kw-break-anywhere">${esc(m.model)}</code>
                       <span class="tiny mono">· ${ctxK}</span>
                      </div>
                      ${isAuthBad && (m.health?.error_code || m.health?.error) ? `<div class="tiny" style="margin-top:4px;color:var(--err)">${esc((m.health?.error_code ? formatApiError(m.health, getUiLang()) : '') || m.health?.error || '')}</div>` : ''}
                      <div class="tiny" id="mtest-res-${esc(m.id)}" style="margin-top:5px;display:none;padding:5px 9px;border-radius:8px;background:var(--bg-subtle)"></div>
                     </div>
                     <div class="model-row-acts">
                      ${!isDefault ? `<button type="button" class="btn sm primary" data-set-main-m="${esc(m.id)}">${isMobView ? '设为电脑默认' : '设为默认'}</button>` : ''}
                      <button type="button" class="btn sm" data-test-m="${esc(m.id)}">测速</button>
                      <button type="button" class="btn sm" data-edit-m="${esc(m.id)}">编辑</button>
                      <button type="button" class="btn sm ghost danger" data-del-m="${esc(m.id)}">删除</button>
                     </div>
                    </div>`;
                   })
                   .join('')}
                 </div>
                </div>`;
               })
               .join('')
             : `<div class="tiny" style="padding:14px;text-align:center;border:1px dashed var(--line);border-radius:12px">
                ${allServerGroups.length ? '当前分类下还没有模型分组，切回全部或点 + 添加服务端模型。' : '还没添加服务端模型，点右上角 + 添加服务端模型 就能选主流平台或自定义接口。'}
               </div>`
           }

           ${
            mockModel
             ? `<div class="model-row-card ${routes.chat === 'mock' ? 'is-routed' : ''}" style="padding:10px 13px">
                <div class="model-row-info">
                 <div class="model-row-title">
                  <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--ok)"></span>
                  <b style="font-size:13px">${esc(mockModel.name)}</b>
                  <span class="chip">内置占位</span>
                  ${routes.chat === 'mock' ? `<span class="chip accent">默认</span>` : ''}
                  <span class="tiny mono">mock-1 · 32K</span>
                 </div>
                 <div class="tiny" id="mtest-res-mock" style="margin-top:5px;display:none;padding:5px 9px;border-radius:8px;background:var(--bg-subtle)"></div>
                </div>
                <div class="model-row-acts">
                 <button type="button" class="btn sm" data-test-m="mock">测速</button>
                </div>
               </div>`
             : ''
           }
          </div>
          ${
           Object.keys(tasks).length
            ? `<details class="kw-set-fold" id="kwTaskRoutesDetails" style="margin-top:4px">
                <summary style="padding:10px 2px;font-size:13px;font-weight:600;color:var(--ink)">按任务模型路由分工</summary>
                <div class="kw-set-fold-body" style="padding:8px 0 4px;background:transparent">
                <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(230px, 1fr));gap:8px">
                 ${Object.entries(tasks)
                  .map(([tk, desc]) => {
                   const curMid = routes[tk] || 'mock';
                   return `<label style="display:grid;gap:4px">
                    <span class="tiny"><b>${esc(tk)}</b> · ${esc(desc)}</span>
                    <select class="input" data-route-task="${esc(tk)}">
                     ${models.map((m) => `<option value="${esc(m.id)}" ${m.id === curMid ? 'selected' : ''}>${esc(m.name)}${m.is_local ? ' (本地)' : ''}</option>`).join('')}
                    </select>
                   </label>`;
                  })
                  .join('')}
                </div>
                <div style="margin-top:10px;display:flex;justify-content:flex-end">
                 <button type="button" class="btn sm primary" id="btnSaveRoutes">保存任务路由分工</button>
                </div>
                </div>
               </details>`
            : ''
          }
         </div>
        </details>`
     : ''
   }
  `;

  box.querySelector('#btnDemoBannerConnect')?.addEventListener('click', () => {
   box.querySelector('#btnOpenThirdPartyModal')?.click();
  });
  box.querySelector('#btnModelsEmptyGoSync')?.addEventListener('click', () => {
   this.show?.('sync');
  });

  box.querySelector('#btnHealthCheckAllModels')?.addEventListener('click', async (e) => {
   const btn = e.currentTarget;
   const origTxt = btn.textContent;
   btn.disabled = true;
   btn.textContent = '正在验活全部账号…';
   try {
    const res = await api.post('/api/system/models/health-check', { include_local: false });
    this._lastHealthSummary = res;
    if (res.invalid_key_count > 0) {
     toast(`验活完成：发现 ${res.invalid_key_count} 个 401/403 失效云端密钥，已高亮标出`, '△', 4600);
    } else if (res.checked === 0) {
     toast('当前尚未配置云端模型账号（离线演示模式）', '◇', 3200);
    } else {
     toast(`验活完成：${res.healthy_count}/${res.checked} 个云端账号连接正常`, '✓', 3400);
    }
    this._serverModelsOpen = true;
    await this.renderModels(box);
   } catch (err) {
    toast(err?.message || '一键验活失败', '✕');
    btn.disabled = false;
    btn.textContent = origTxt;
   }
  });

  box.querySelectorAll('[data-fix-invalid-m]').forEach((btn) => {
   btn.onclick = () => {
    const target = models.find((m) => m.id === btn.dataset.fixInvalidM);
    if (target) openModelEditor(target);
   };
  });

  box.querySelector('#kwRefPriceTableWrap')?.addEventListener('input', (e) => {
   const tr = e.target?.closest?.('[data-pt-row]');
   if (tr) tr.dataset.ptDirty = '1';
  });

  box.querySelector('#btnSaveDualBudget')?.addEventListener('click', async (e) => {
   const btn = e.currentTarget;
   btn.disabled = true;
   try {
    const priceTablePatch = {};
    box.querySelectorAll('[data-pt-row]').forEach((tr) => {
     if (tr.dataset.ptDirty !== '1' && tr.dataset.ptSaved !== '1') return;
     const k = tr.dataset.ptRow;
     const lbl = tr.dataset.ptLabel || k;
     const pin = Number(tr.querySelector('[data-pt-in]')?.value || 0);
     const pout = Number(tr.querySelector('[data-pt-out]')?.value || 0);
     const paux = Number(tr.querySelector('[data-pt-aux]')?.value || 0);
     if (k) {
      priceTablePatch[k] = {
       label: lbl,
       price_in: Math.max(0, pin),
       price_out: Math.max(0, pout),
       price_embed: Math.max(0, paux),
       price_rerank: Math.max(0, paux),
      };
     }
    });
    const newK = (box.querySelector('#ptNewKey')?.value || '').trim();
    if (newK) {
     const newIn = Math.max(0, Number(box.querySelector('#ptNewIn')?.value || 0));
     const newOut = Math.max(0, Number(box.querySelector('#ptNewOut')?.value || 0));
     priceTablePatch[newK] = { label: newK, price_in: newIn, price_out: newOut, price_embed: newIn, price_rerank: newIn };
    }
    await api.put('/api/system/budget', {
     subscription_daily_call_limit: Math.max(0, Math.round(Number(box.querySelector('#budSubCallLimit')?.value || 0))),
     subscription_daily_token_limit: Math.max(0, Math.round(Number(box.querySelector('#budSubTokenLimit')?.value || 0))),
     payg_daily_usd_limit: Math.max(0, Number(box.querySelector('#budPaygUsdLimit')?.value || 0)),
     aux_daily_call_limit: Math.max(0, Math.round(Number(box.querySelector('#budAuxCallLimit')?.value || 0))),
     aux_use_paid_model: Boolean(box.querySelector('#budAuxPaid')?.checked),
     price_table: priceTablePatch,
    });
    toast('已保存预算双轨上限与可编辑参考单价', '✓');
    await this.renderModels(box);
   } catch (err) {
    toast(err?.message || '保存双轨预算失败', '✕');
    btn.disabled = false;
   }
  });

  box.querySelector('#chkAllowLanOllama')?.addEventListener('change', async (e) => {
   const chk = e.currentTarget;
   const nextVal = Boolean(chk.checked);
   chk.disabled = true;
   try {
    const patch = { allow_lan_ollama: nextVal };
    if (!nextVal && allowLanServices) patch.allow_lan_services = false;
    await api.put('/api/system/preferences', { privacy: patch });
    allowLanOllama = nextVal;
    if (!nextVal) allowLanServices = false;
    toast(nextVal ? '已开启本机与局域网模型服务放行' : '已关闭局域网模型服务放行（恢复默认拦截）', '✓');
   } catch (err) {
    chk.checked = !nextVal;
    toast(err?.message || '更新局域网模型服务开关失败', '✕');
   } finally {
    chk.disabled = false;
   }
  });

  box.querySelector('#serverModelsDetails')?.addEventListener('toggle', (e) => {
   this._serverModelsOpen = Boolean(e.currentTarget.open);
  });
  box.querySelector('#serverModelFilterSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-smf]');
   if (!b) return;
   this._serverModelFilter = b.dataset.smf;
   this._serverModelsOpen = true;
   this.renderModels(box);
  });

  const isNotFoundRouteErr = (err) => {
   if (!err) return false;
   if (err.status === 404) return true;
   return /\b404\b|not found/i.test(String(err.message || ''));
  };

  // 整组统一修改（一次性修改该供应商 / API 下所有模型的名称、分类、协议、API 地址与密钥）
  const openBatchGroupEditor = (grp) => {
   if (!grp) return;
   openModal({
    title: `统一修改供应商 / API · ${esc(grp.label)}（共 ${grp.models.length} 个模型）`,
    width: 560,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div class="tiny" style="padding:8px 10px;border-radius:10px;background:var(--bg-subtle);line-height:1.55">
       以下修改将一次性同步生效于该分组下的全部 <b>${grp.models.length}</b> 个模型：${grp.models.map((x) => `<code class="mono">${esc(x.model)}</code>`).join('、')}
      </div>
      <div class="grid-2" style="gap:10px">
       <div class="m-field">
        <label>供应商 / 分组名称</label>
        <input class="input" id="bgLabel" value="${esc(grp.label)}" placeholder="例如：通义千问 / 我的中转站">
       </div>
       <div class="m-field">
        <label>来源分类</label>
        <select class="input" id="bgSourceKind">
         <option value="third_party" ${grp.sourceKind === 'third_party' ? 'selected' : ''}>第三方供应商</option>
         <option value="custom" ${grp.sourceKind === 'custom' ? 'selected' : ''}>自定义 API</option>
        </select>
       </div>
      </div>
      <div class="m-field">
       <label>接口协议格式</label>
       <select class="input" id="bgProvider">
        <option value="openai" ${grp.provider !== 'anthropic' ? 'selected' : ''}>OpenAI 通用兼容格式</option>
        <option value="anthropic" ${grp.provider === 'anthropic' ? 'selected' : ''}>Anthropic Claude 原生格式</option>
       </select>
      </div>
      <div class="m-field">
       <label>统一 API 地址（Base URL）</label>
       <input class="input mono" id="bgBaseUrl" value="${esc(grp.baseUrl)}" placeholder="https://api.example.com/v1">
      </div>
      <div class="m-field">
       <label>统一更换 API 密钥（留空则保留各模型当前密钥，不回显旧密钥）</label>
       <div style="display:flex;gap:6px">
        <input class="input mono" type="password" id="bgApiKey" style="flex:1" autocomplete="off" placeholder="粘贴新 API Key 可一次更新整组密钥">
        <button type="button" class="btn ghost" id="btnBgToggleKey" style="padding:0 10px">显/隐</button>
       </div>
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnBgCancel">取消</button>
     <button type="button" class="btn primary" id="btnBgSave">应用到全部 ${grp.models.length} 个模型</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnBgCancel').onclick = close;
     mRoot.querySelector('#btnBgToggleKey')?.addEventListener('click', () => {
      const ki = mRoot.querySelector('#bgApiKey');
      if (ki) ki.type = ki.type === 'password' ? 'text' : 'password';
     });
     mRoot.querySelector('#btnBgSave').onclick = async () => {
      const payload = {
       model_ids: grp.models.map((x) => x.id),
       group_label: (mRoot.querySelector('#bgLabel')?.value || '').trim() || grp.label,
       source_kind: mRoot.querySelector('#bgSourceKind')?.value || grp.sourceKind,
       provider: mRoot.querySelector('#bgProvider')?.value || grp.provider,
       base_url: (mRoot.querySelector('#bgBaseUrl')?.value || '').trim(),
       api_key: (mRoot.querySelector('#bgApiKey')?.value || '').trim() || undefined,
      };
      try {
       let updatedCount = grp.models.length;
       try {
        const res = await api.put('/api/system/models-batch/group', payload);
        updatedCount = res?.updated ?? grp.models.length;
       } catch (batchErr) {
        if (!isNotFoundRouteErr(batchErr)) throw batchErr;
        // 兼容未重启的旧后端进程：自动逐条回退调用已有 PUT /api/system/models/{id}
        let okCnt = 0;
        for (const m of grp.models) {
         if (!m?.id || m.id === 'mock') continue;
         const nextExtra = {
          ...(m.extra && typeof m.extra === 'object' ? m.extra : {}),
          provider_label: payload.group_label,
          source_kind: payload.source_kind,
         };
         const singleBody = {
          provider: payload.provider,
          base_url: payload.base_url,
          extra: nextExtra,
          ...(payload.api_key ? { api_key: payload.api_key } : {}),
         };
         await api.put(`/api/system/models/${encodeURIComponent(m.id)}`, singleBody);
         okCnt += 1;
        }
        updatedCount = okCnt;
       }
       this._lastHealthSummary = null;
       this._serverModelsOpen = true;
       await this.app.chat.refreshMeta();
       close();
       toast(`已统一更新 ${payload.group_label} 下的 ${updatedCount} 个模型`, '✓');
       await this.renderModels(box);
      } catch (err) {
       toast(err.message || '统一修改失败', '✕');
      }
     };
    },
   });
  };

  // 整组统一删除确认弹窗
  const openBatchGroupDeleteConfirm = (grp) => {
   if (!grp) return;
   openModal({
    title: `统一删除 ${esc(grp.label)} 的全部模型`,
    width: 480,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <div style="font-size:13.5px;line-height:1.6">
       确认一次性删除 <b>${esc(grp.label)}</b>（<code class="mono tiny">${esc(grp.displayUrl)}</code>）下的全部 <b>${grp.models.length}</b> 个服务端模型及其本地密钥吗？
      </div>
      <div class="card" style="padding:9px 11px;background:var(--bg-subtle);display:flex;flex-wrap:wrap;gap:6px">
       ${grp.models.map((x) => `<span class="chip">${esc(x.name)} · <code class="mono">${esc(x.model)}</code></span>`).join('')}
      </div>
      <div class="tiny" style="color:var(--warn)">若其中包含默认模型，路由会自动回退至离线占位模型，不影响你的笔记与聊天记录。</div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnBgDelCancel">取消</button>
     <button type="button" class="btn danger" id="btnBgDelConfirm">确认统一删除 (${grp.models.length})</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnBgDelCancel').onclick = close;
     mRoot.querySelector('#btnBgDelConfirm').onclick = async () => {
      try {
       let deletedCount = grp.models.length;
       try {
        const res = await api.post('/api/system/models-batch/delete', { model_ids: grp.models.map((x) => x.id) });
        deletedCount = res?.deleted ?? grp.models.length;
       } catch (batchErr) {
        if (!isNotFoundRouteErr(batchErr)) throw batchErr;
        // 兼容未重启的旧后端进程：自动逐条回退调用已有 DELETE /api/system/models/{id}
        let okCnt = 0;
        for (const m of grp.models) {
         if (!m?.id || m.id === 'mock') continue;
         await api.del(`/api/system/models/${encodeURIComponent(m.id)}`);
         okCnt += 1;
        }
        deletedCount = okCnt;
       }
       this._lastHealthSummary = null;
       this._serverModelsOpen = true;
       await this.app.chat.refreshMeta();
       close();
       toast(`已统一删除 ${grp.label} 下的 ${deletedCount} 个模型`, '✓');
       await this.renderModels(box);
      } catch (err) {
       toast(err.message || '统一删除失败', '✕');
      }
     };
    },
   });
  };

  box.querySelectorAll('[data-grp-edit]').forEach((btn) => {
   btn.onclick = () => {
    const grp = allServerGroups.find((g) => g.key === btn.dataset.grpEdit);
    if (grp) openBatchGroupEditor(grp);
   };
  });
  box.querySelectorAll('[data-grp-del]').forEach((btn) => {
   btn.onclick = () => {
    const grp = allServerGroups.find((g) => g.key === btn.dataset.grpDel);
    if (grp) openBatchGroupDeleteConfirm(grp);
   };
  });
  box.querySelectorAll('[data-del-direct-prov]').forEach((btn) => {
   btn.onclick = async () => {
    const pid = btn.dataset.delDirectProv;
    const pname = btn.dataset.delDirectName || pid;
    openModal({
     title: `删除已配置供应商 · ${esc(pname)}`,
     width: 440,
     bodyHTML: `<div style="font-size:13.5px;line-height:1.6">确认一次性删除本机直连供应商 <b>${esc(pname)}</b> 及其下全部已选模型和本地加密密钥吗？</div>`,
     footHTML: `
      <button type="button" class="btn" id="btnDelDpCancel">取消</button>
      <button type="button" class="btn danger" id="btnDelDpOk">确认删除</button>
     `,
     onMount: (mRoot, close) => {
      mRoot.querySelector('#btnDelDpCancel').onclick = close;
      mRoot.querySelector('#btnDelDpOk').onclick = async () => {
       deleteDirectProvider(pid);
       await this.app.chat.refreshMeta();
       close();
       toast(`已删除供应商 ${pname}`, '✓');
       await this.renderModels(box);
      };
     },
    });
   };
  });

  box.querySelector('#btnDedupeModels')?.addEventListener('click', async () => {
   for (const id of dupIds) {
    await api.del(`/api/system/models/${id}`);
   }
   this._lastHealthSummary = null;
   await this.app.chat.refreshMeta();
   toast(`已清理 ${dupIds.length} 个重复模型项`, '✓');
   await this.renderModels(box);
  });

  box.querySelectorAll('[data-set-direct-default]').forEach((btn) => {
   btn.onclick = async () => {
    const entryId = btn.dataset.setDirectDefault;
    const label = btn.dataset.directModelLabel || entryId;
    if (!entryId) return;
    setActiveDirectModelId(entryId);
    await this.app.chat.refreshMeta();
    toast(isMobView ? `已将 ${label} 设为手机直连默认模型（零中转低延迟）` : `已将 ${label} 设为默认直连模型`, '✓');
    await this.renderModels(box);
   };
  });

  box.querySelectorAll('[data-set-main-m]').forEach((btn) => {
   btn.onclick = async () => {
    const mid = btn.dataset.setMainM;
    await api.put('/api/system/routes', {
     routes: { ...routes, chat: mid, tutor: mid, quiz: mid, summarize: mid, extract: mid, title: mid, verify: mid },
    });
    await this.app.chat.refreshMeta();
    toast('已设为对话、导师、刷题与深度笔记默认主力模型', '✓');
    await this.renderModels(box);
   };
  });

  box.querySelectorAll('[data-test-m]').forEach((btn) => {
   btn.onclick = async () => {
    const mid = btn.dataset.testM;
    const resEl = box.querySelector(`#mtest-res-${CSS.escape(mid)}`);
    const origTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = '测试中…';
    if (resEl) {
     resEl.style.display = 'block';
     resEl.style.color = 'var(--ink-2)';
     resEl.textContent = '正在发起连通性探测…';
    }
    try {
     const r = await api.post(`/api/system/models/${mid}/test`, {});
     const lang = getUiLang();
     const isEn = lang === 'en';
     const errTxt = (r?.error_code ? formatApiError(r, lang) : '') || r?.error || (isEn ? 'Check Base URL, model ID, or API key' : '请检查 Base URL、模型标识或 API Key');
     if (resEl) {
      resEl.style.color = r.ok ? 'var(--ok)' : 'var(--err)';
      resEl.textContent = r.ok
       ? isEn
         ? `Connected · ${r.latency_ms} ms${r.sample ? ` · Reply: ${String(r.sample).slice(0, 24)}` : ''}`
         : `连接正常 · 延迟 ${r.latency_ms} ms${r.sample ? ` · 响应: ${String(r.sample).slice(0, 24)}` : ''}`
       : isEn
         ? `Connection failed: ${errTxt}`
         : `连接失败：${errTxt}`;
     }
     toast(
      r.ok ? (isEn ? `Connected (${r.latency_ms} ms)` : `连接正常 (${r.latency_ms} ms)`) : isEn ? `Connection failed: ${errTxt}` : `连接失败: ${errTxt}`,
      r.ok ? '✓' : '✕'
     );
    } catch (err) {
     if (resEl) {
      resEl.style.color = 'var(--err)';
      resEl.textContent = `请求异常：${err.message}`;
     }
    } finally {
     btn.disabled = false;
     btn.textContent = origTxt;
    }
   };
  });

  box.querySelectorAll('[data-del-m]').forEach((btn) => {
   btn.onclick = async () => {
    await api.del(`/api/system/models/${btn.dataset.delM}`);
    this._lastHealthSummary = null;
    await this.app.chat.refreshMeta();
    await this.renderModels(box);
   };
  });

  const openModelEditor = (existing = null, prefillGrp = null) => {
   const presets = data.presets || [];
   const curThink = existing?.extra?.body?.enable_thinking;
   let inheritedKeyDonorId = existing?.id || prefillGrp?.models?.find((x) => x.has_key)?.id || '';
   openModal({
    title: existing ? `编辑模型配置 · ${esc(existing.name)}` : '添加新的 AI 模型接口',
    width: 620,
    bodyHTML: `
     <div style="display:grid;gap:14px">
      ${
       !existing && allServerGroups.length
        ? `<div>
          <div class="tiny" style="margin-bottom:6px">复用已有 API 接口（点击自动填入地址与协议，并自动继承已保存密钥）：</div>
          <div class="m-preset-grid" id="mExistingGroupGrid">
           ${allServerGroups
            .map((g) => `<button type="button" class="m-preset-pill ${prefillGrp?.key === g.key ? 'active' : ''}" data-gkey="${esc(g.key)}">${esc(g.label)} · ${g.models.length}模</button>`)
            .join('')}
          </div>
         </div>`
        : ''
      }
      ${
       !existing
        ? `<div>
          <div class="tiny" style="margin-bottom:7px">或点击常见服务商快速填入默认地址：</div>
          <div class="m-preset-grid" id="mPresetGrid">
           ${presets
            .slice(0, 14)
            .map((p, idx) => `<button type="button" class="m-preset-pill" data-pidx="${idx}">${esc(p.name)}</button>`)
            .join('')}
          </div>
         </div>`
        : ''
      }

      <div class="m-form-section">
       <div class="grid-2" style="gap:12px">
        <div class="m-field">
         <label>自定义显示名称（留空则默认使用模型标识）</label>
         <input class="input" id="mName" value="${esc(existing?.name || '')}" placeholder="例如：DeepSeek R1 / Qwen-Max">
        </div>
        <div class="m-field">
         <label>接口协议格式</label>
         <select class="input" id="mProvider">
          <option value="openai" ${(existing?.provider || prefillGrp?.provider) !== 'anthropic' ? 'selected' : ''}>OpenAI 通用兼容格式（主流云端与本地均适用）</option>
          <option value="anthropic" ${(existing?.provider || prefillGrp?.provider) === 'anthropic' ? 'selected' : ''}>Anthropic Claude 原生格式</option>
         </select>
        </div>
       </div>

       <div class="m-field">
        <label>API 地址（接口地址，勿当网页打开）</label>
        <input class="input mono" id="mBase" value="${esc(existing?.base_url || prefillGrp?.baseUrl || '')}" placeholder="填入提供商 OpenAI/Anthropic 兼容接口 Base URL">
       </div>

       <div class="grid-2" style="gap:12px">
        <div class="m-field">
         <label>调用的模型标识（可手动填写或点击右侧查找）</label>
         <div style="display:flex;gap:6px">
          <input class="input mono" id="mModel" style="flex:1;min-width:0" value="${esc(existing?.model || '')}" placeholder="输入模型 ID 或点右侧查找">
          <button type="button" class="btn sm primary" id="btnEditorDiscoverModel" style="height:38px;padding:0 11px;flex:none">查找模型</button>
         </div>
        </div>
        <div class="m-field">
         <label>思考过程开关</label>
         <select class="input" id="mThinking">
          <option value="default" ${curThink === undefined ? 'selected' : ''}>按模型默认设置</option>
          <option value="off" ${curThink === false ? 'selected' : ''}>关闭思考过程（更快直接回答）</option>
          <option value="on" ${curThink === true ? 'selected' : ''}>开启思考推导（展示灰色思考折叠框）</option>
         </select>
        </div>
       </div>
      </div>

      <div class="m-form-section">
       <div class="grid-2" style="gap:12px">
        <div class="m-field">
         <label id="mKeyLabel">接口密钥 API Key（安全加密存储，${existing?.has_key || prefillGrp?.models?.some((x) => x.has_key) ? '留空自动复用已保存密钥' : '本机或免鉴权本地模型服务可留空'}）</label>
         <div style="display:flex;gap:6px">
          <input class="input mono" type="password" id="mKey" style="flex:1" placeholder="${existing?.has_key || prefillGrp?.models?.some((x) => x.has_key) ? '已保存同 API 密钥（留空自动复用，输入可覆盖）' : '粘贴你的 API Key'}">
          <button type="button" class="btn ghost" id="btnToggleKeyVis" style="height:38px;padding:0 10px" title="显示或隐藏输入的密钥">显/隐</button>
         </div>
        </div>
        <div class="m-field">
         <label>最大上下文长度（Tokens）</label>
         <input class="input mono" type="number" id="mCtx" value="${Number(existing?.context_window || 128000)}" step="1000">
        </div>
       </div>
       <div class="grid-2" style="gap:12px;margin-top:10px">
        <div class="m-field">
         <label>计费轨道（预算双轨闸门）</label>
         <select class="input" id="mBillingMode">
          <option value="auto" ${!existing?.extra?.billing_mode ? 'selected' : ''}>自动识别（Token Plan / Coding Plan 走包月轨）</option>
          <option value="subscription" ${existing?.extra?.billing_mode === 'subscription' ? 'selected' : ''}>包月 / 套餐配额轨（仅看次数与 Token，不计美元）</option>
          <option value="payg" ${existing?.extra?.billing_mode === 'payg' ? 'selected' : ''}>按量计费参考轨（按参考单价卡金额红线）</option>
          <option value="free" ${existing?.extra?.billing_mode === 'free' ? 'selected' : ''}>免费配额轨（不计美元）</option>
          <option value="local" ${existing?.extra?.billing_mode === 'local' ? 'selected' : ''}>本机本地模型（需显式路由才会唤醒）</option>
         </select>
        </div>
        <div class="m-field">
         <label>参考单价 USD / 1M Tokens（按量轨生效：输入 / 输出）</label>
         <div style="display:flex;gap:6px">
          <input class="input mono" type="number" min="0" step="0.01" id="mPriceIn" value="${Number(existing?.price_in || 0)}" placeholder="输入 $/1M" style="flex:1">
          <input class="input mono" type="number" min="0" step="0.01" id="mPriceOut" value="${Number(existing?.price_out || 0)}" placeholder="输出 $/1M" style="flex:1">
         </div>
        </div>
       </div>
      </div>
     </div>
    `,
    footHTML: `
     <span class="tiny">同 API 下新增模型免重复填密钥，保存后即可在对话中随时切换</span>
     <div style="display:flex;gap:8px">
      <button type="button" class="btn" id="cancelModelBtn">取消</button>
      <button type="button" class="btn primary" id="saveModelBtn">${existing ? '保存模型修改' : '保存并启用模型'}</button>
     </div>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#cancelModelBtn').onclick = close;
     const keyInp = mRoot.querySelector('#mKey');
     let selectedGroupMeta = prefillGrp
      ? { provider_id: prefillGrp.presetId || undefined, provider_label: prefillGrp.label, source_kind: prefillGrp.sourceKind }
      : null;
     mRoot.querySelector('#btnToggleKeyVis')?.addEventListener('click', () => {
      if (keyInp) keyInp.type = keyInp.type === 'password' ? 'text' : 'password';
     });
     const ctxInp = mRoot.querySelector('#mCtx');
     let ctxManuallyEdited = false;
     ctxInp?.addEventListener('input', () => {
      ctxManuallyEdited = true;
     });
     mRoot.querySelector('#mModel')?.addEventListener('input', (ev) => {
      if (ctxInp && !existing && !ctxManuallyEdited) {
       ctxInp.value = String(inferModelContextWindow(ev.target.value, 128000));
      }
     });
     mRoot.querySelectorAll('#mExistingGroupGrid [data-gkey]').forEach((pill) => {
      pill.onclick = () => {
       const g = allServerGroups.find((x) => x.key === pill.dataset.gkey);
       if (!g) return;
       mRoot.querySelectorAll('#mExistingGroupGrid .m-preset-pill, #mPresetGrid .m-preset-pill').forEach((x) => x.classList.toggle('active', x === pill));
       const provSel = mRoot.querySelector('#mProvider');
       if (provSel) {
        provSel.value = g.provider === 'anthropic' ? 'anthropic' : 'openai';
        provSel._kwSync?.();
       }
       mRoot.querySelector('#mBase').value = g.baseUrl || '';
       inheritedKeyDonorId = g.models.find((x) => x.has_key)?.id || '';
       selectedGroupMeta = { provider_id: g.presetId || undefined, provider_label: g.label, source_kind: g.sourceKind };
       if (keyInp) {
        keyInp.placeholder = inheritedKeyDonorId ? `已复用 ${g.label} 的密钥（留空即可）` : '粘贴你的 API Key';
       }
       mRoot.querySelector('#mModel')?.focus();
      };
     });
     mRoot.querySelectorAll('#mPresetGrid [data-pidx]').forEach((pill) => {
      pill.onclick = () => {
       const pr = presets[Number(pill.dataset.pidx)];
       if (!pr) return;
       mRoot.querySelectorAll('#mExistingGroupGrid .m-preset-pill, #mPresetGrid .m-preset-pill').forEach((x) => x.classList.toggle('active', x === pill));
       const provSel = mRoot.querySelector('#mProvider');
       if (provSel) {
        provSel.value = pr.provider;
        provSel._kwSync?.();
       }
       mRoot.querySelector('#mBase').value = pr.base_url || '';
       if (pr.model) mRoot.querySelector('#mModel').value = pr.model;
       if (pr.context_window) mRoot.querySelector('#mCtx').value = pr.context_window;
       const matchedGrp = allServerGroups.find((g) => normBaseUrl(g.baseUrl) === normBaseUrl(pr.base_url));
       inheritedKeyDonorId = matchedGrp?.models?.find((x) => x.has_key)?.id || '';
       selectedGroupMeta = { provider_label: pr.name, source_kind: 'third_party' };
       if (keyInp) {
        keyInp.placeholder = inheritedKeyDonorId ? `已检测到同 API 密钥（留空自动复用）` : '粘贴你的 API Key';
       }
      };
     });
     mRoot.querySelector('#btnEditorDiscoverModel')?.addEventListener('click', async (ev) => {
      const baseVal = mRoot.querySelector('#mBase')?.value?.trim() || '';
      const provVal = mRoot.querySelector('#mProvider')?.value || 'openai';
      const keyVal = keyInp?.value?.trim() || '';
      if (!baseVal) {
       toast('请先填写或点选上方的 API 地址', '△');
       mRoot.querySelector('#mBase')?.focus();
       return;
      }
      const matchedGrp = allServerGroups.find((g) => normBaseUrl(g.baseUrl) === normBaseUrl(baseVal));
      const donorId = inheritedKeyDonorId || matchedGrp?.models?.find((x) => x.has_key)?.id || '';
      const discBtn = ev.currentTarget;
      const origTxt = discBtn.textContent;
      discBtn.disabled = true;
      discBtn.textContent = '查找中…';
      try {
       const res = await fetchProviderAvailableModels({
        providerId: matchedGrp?.presetId || '',
        protocol: provVal,
        baseUrl: baseVal,
        apiKey: keyVal,
        inheritFromModelId: donorId,
        hasServerSavedKey: Boolean(donorId),
       });
       openSelectModelsDialog({
        draft: { existing: { models: [] } },
        fetchedList: res.models || [],
        warning: (res?.error_code ? formatApiError(res, getUiLang()) : '') || res.warning || '',
        singlePick: true,
        onSinglePick: (picked) => {
         const mInp = mRoot.querySelector('#mModel');
         const nInp = mRoot.querySelector('#mName');
         const cInp = mRoot.querySelector('#mCtx');
         if (mInp) mInp.value = picked.id;
         if (cInp) cInp.value = String(picked.contextWindow || inferModelContextWindow(picked.id, 128000));
         if (nInp && (!nInp.value.trim() || presets.some((p) => p.name === nInp.value.trim()))) {
          nInp.value = picked.id;
         }
         toast(`已填入模型 ${picked.id}`, '✓');
        },
        onJumpManual: () => mRoot.querySelector('#mModel')?.focus(),
       });
      } finally {
       discBtn.disabled = false;
       discBtn.textContent = origTxt;
      }
     });
     mRoot.querySelector('#saveModelBtn').onclick = async () => {
      const modelIdVal = mRoot.querySelector('#mModel').value.trim();
      const baseVal = mRoot.querySelector('#mBase').value.trim();
      if (!baseVal) {
       toast('请填写 API 接口地址', '△');
       mRoot.querySelector('#mBase')?.focus();
       return;
      }
      if (!modelIdVal) {
       toast('请填写或点 查找模型 选一个要用的模型', '△');
       mRoot.querySelector('#mModel')?.focus();
       return;
      }
      const thinkChoice = mRoot.querySelector('#mThinking').value;
      const billingChoice = mRoot.querySelector('#mBillingMode')?.value || 'auto';
      const prevExtra = existing?.extra ? JSON.parse(JSON.stringify(existing.extra)) : { ...(selectedGroupMeta || {}) };
      if (billingChoice && billingChoice !== 'auto') {
       prevExtra.billing_mode = billingChoice;
      } else {
       delete prevExtra.billing_mode;
      }
      if (thinkChoice === 'on' || thinkChoice === 'off') {
       prevExtra.body = { ...(prevExtra.body || {}), enable_thinking: thinkChoice === 'on' };
      } else if (prevExtra.body) {
       delete prevExtra.body.enable_thinking;
      }
      const matchedGrp = allServerGroups.find((g) => normBaseUrl(g.baseUrl) === normBaseUrl(baseVal));
      const donorId = inheritedKeyDonorId || matchedGrp?.models?.find((x) => x.has_key)?.id || '';
      const rawNameVal = mRoot.querySelector('#mName').value.trim();
      const payload = {
       name: rawNameVal || modelIdVal,
       provider: mRoot.querySelector('#mProvider').value,
       base_url: baseVal,
       model: modelIdVal,
       context_window: Number(mRoot.querySelector('#mCtx').value || 128000),
       price_in: Math.max(0, Number(mRoot.querySelector('#mPriceIn')?.value || 0)),
       price_out: Math.max(0, Number(mRoot.querySelector('#mPriceOut')?.value || 0)),
       extra: prevExtra,
       api_key: mRoot.querySelector('#mKey').value.trim() || undefined,
       inherit_key_from: donorId || undefined,
      };
      if (existing) {
       await api.put(`/api/system/models/${existing.id}`, payload);
      } else {
       await api.post('/api/system/models', payload);
      }
      this._lastHealthSummary = null;
      this._serverModelsOpen = true;
      await this.app.chat.refreshMeta();
      close();
      toast(existing ? '模型配置已更新' : `已在该 API 下添加模型 ${modelIdVal}`, '✓');
      await this.renderModels(box);
     };
    },
   });
  };

  box.querySelectorAll('[data-edit-m]').forEach((btn) => {
   btn.onclick = () => {
    const target = models.find((m) => m.id === btn.dataset.editM);
    if (target) openModelEditor(target);
   };
  });

  box.querySelector('#btnSaveRoutes')?.addEventListener('click', async () => {
   const nextRoutes = {};
   box.querySelectorAll('[data-route-task]').forEach((sel) => {
    nextRoutes[sel.dataset.routeTask] = sel.value;
   });
   await api.put('/api/system/routes', { routes: nextRoutes });
   await this.app.chat.refreshMeta();
   toast('模型分工已更新', '✓');
   await this.renderModels(box);
  });

  // ==================== 模型接入两个入口：小窗 / 模态弹出（不整页接管） ====================

  const persistProviderWithModels = async (draft, nextModels, defaultMid = '', { syncServer = false } = {}) => {
   const saved = saveDirectProvider({
    id: draft.id,
    isCustom: draft.isCustom,
    name: draft.name,
    protocol: draft.protocol,
    baseUrl: draft.baseUrl,
    consoleUrl: draft.consoleUrl,
    docsUrl: draft.docsUrl,
    apiKey: draft.apiKey,
    isOnDevice: draft.isOnDevice,
    onDevicePort: draft.onDevicePort,
    retryPolicy: draft.retryPolicy,
    planNote: draft.planNote,
    models: nextModels,
    setDefaultModelId: defaultMid,
   });
   if (draft.isCustom) this._llmSelectedCustomId = saved.id;
   // 桌面端 / 显式添加服务端模型时，同步登记进后端服务端模型并按供应商 / API 分组归档
   if ((syncServer || !isMobView) && !isMobileUnconfigured()) {
    const resolvedBase = draft.isOnDevice
     ? `http://127.0.0.1:${Number(draft.onDevicePort || 8080)}/v1`
     : String(draft.baseUrl || '').trim();
    try {
     await api.post('/api/system/models-batch/sync-provider', {
      provider_id: saved.id || draft.id || '',
      provider_label: draft.name || saved.name || '',
      source_kind: draft.isCustom ? 'custom' : 'third_party',
      protocol: draft.protocol || 'openai',
      base_url: resolvedBase,
      api_key: draft.apiKey || undefined,
      models: (nextModels || []).map((m) => ({
       id: m.id,
       name: m.name || m.id,
       context_window: Number(m.contextWindow || 128000),
      })),
     });
     if (syncServer) this._serverModelsOpen = true;
     this._lastHealthSummary = null;
    } catch (syncErr) {
     if (isNotFoundRouteErr(syncErr)) {
      // 兼容未重启的旧后端进程：自动逐条回退调用已有 POST /api/system/models
      const mappedProv = String(draft.protocol || '').toLowerCase() === 'anthropic' ? 'anthropic' : 'openai';
      for (const m of nextModels || []) {
       const mid = String(m?.id || '').trim();
       if (!mid) continue;
       try {
        await api.post('/api/system/models', {
         name: String(m?.name || mid).trim() || mid,
         provider: mappedProv,
         base_url: resolvedBase,
         model: mid,
         context_window: Number(m?.contextWindow || 128000),
         extra: {
          provider_id: saved.id || draft.id || '',
          provider_label: draft.name || saved.name || '',
          source_kind: draft.isCustom ? 'custom' : 'third_party',
         },
         ...(draft.apiKey ? { api_key: draft.apiKey } : {}),
        });
       } catch {}
      }
      if (syncServer) this._serverModelsOpen = true;
     }
    }
   }
   await this.app.chat.refreshMeta();
   return saved;
  };

  const autoCustomProviderId = (rawId, displayName, baseUrl) => {
   const cleanRaw = String(rawId || '').trim().toLowerCase().replace(/[^a-z0-9._-]/g, '-').replace(/^-+|-+$/g, '');
   if (cleanRaw && /^[a-z]/.test(cleanRaw)) return cleanRaw;
   const nb = normBaseUrl(baseUrl);
   if (nb) {
    const matched = listDirectProviders().find((x) => x.isCustom && normBaseUrl(x.baseUrl) === nb);
    if (matched?.id) return matched.id;
   }
   let hostSlug = '';
   try {
    if (baseUrl) {
     hostSlug = new URL(baseUrl).hostname
      .toLowerCase()
      .replace(/^www\./, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 22);
    }
   } catch {}
   const nameSlug = String(displayName || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 18);
   const seed = nb || String(displayName || 'gateway');
   let h = 2166136261;
   for (let i = 0; i < seed.length; i++) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
   }
   const shortHash = (h >>> 0).toString(36).slice(0, 4);
   const base = hostSlug || nameSlug || 'gateway';
   return /^[a-z]/.test(base) ? `${base}-${shortHash}` : `api-${base}-${shortHash}`;
  };

  // 模型列表勾选弹层（z-index 270 叠在配置小窗之上，支持多选更新或单选填入 + 直接手填新增）
  const openSelectModelsDialog = ({
   draft,
   fetchedList,
   warning = '',
   onUpdated = null,
   onJumpManual = null,
   singlePick = false,
   onSinglePick = null,
  }) => {
   const curModels = Array.isArray(draft.existing?.models) ? draft.existing.models : [];
   const checkedSet = new Set(curModels.map((m) => m.id));
   const ctxMap = new Map(curModels.map((m) => [m.id, m.contextWindow]));
   const nameMap = new Map(curModels.map((m) => [m.id, m.name || m.id]));
   const mergedCandidates = [];
   const seen = new Set();
   for (const item of [...curModels, ...fetchedList]) {
    const id = typeof item === 'string' ? item : item?.id;
    if (!id || seen.has(id)) continue;
    seen.add(id);
    mergedCandidates.push({
     id,
     name: nameMap.get(id) || id,
     contextWindow: ctxMap.get(id) || item.contextWindow || inferModelContextWindow(id, 128000),
    });
   }

   document.getElementById('kwModelPickerOverlay')?.remove();
   const ov = document.createElement('div');
   ov.id = 'kwModelPickerOverlay';
   ov.className = 'kw-model-picker-overlay';
   ov.innerHTML = `
    <div class="kw-model-picker-sheet" role="dialog" aria-modal="true" aria-label="查找与选择模型">
     <div class="kw-mp-head">
      <div>
       <b style="font-size:15.5px">${singlePick ? '查找并点选模型' : '查找与选择可用模型'}</b>
       <div class="tiny" style="margin-top:3px">${
        singlePick
         ? '点击下方任一模型即可自动填入表单；也可在搜索框输入筛选。'
         : `实时检测到 ${fetchedList.length} 个接口模型，勾选即可全部归入当前 API 下共用密钥。`
       }</div>
      </div>
      <button type="button" class="icon-btn" id="btnMpClose" aria-label="关闭">×</button>
     </div>
     ${warning ? `<div class="kw-mp-warn tiny">${esc(warning)}</div>` : ''}
     <div class="kw-mp-search-row">
      <input type="search" class="input" id="mpSearchInp" placeholder="搜索过滤模型 ID（或输入目录外新模型 ID 直接加入）" style="flex:1;height:36px">
      ${!singlePick ? `<button type="button" class="btn sm ghost" id="btnMpSelectAll">全选</button>` : ''}
     </div>
     <div class="kw-mp-list" id="mpCheckList"></div>
     <div class="kw-mp-foot">
      <span class="tiny" id="mpSelectedCount">${singlePick ? `共 ${mergedCandidates.length} 个候选` : `已选 ${checkedSet.size} 个`}</span>
      <div style="display:flex;gap:8px">
       <button type="button" class="btn" id="btnMpCancel">取消</button>
       ${!singlePick ? `<button type="button" class="btn primary" id="btnMpUpdate">应用所选模型</button>` : ''}
      </div>
     </div>
    </div>
   `;
   document.body.appendChild(ov);

   let popPickerLayer = null;
   let pickerClosing = false;
   const closePicker = () => {
    if (pickerClosing) return;
    pickerClosing = true;
    popPickerLayer?.();
    popPickerLayer = null;
    if (isReducedMotion()) {
     ov.remove();
     return;
    }
    ov.classList.add('is-closing');
    const isMobPicker = (window.innerWidth || 1280) <= 860;
    window.setTimeout(() => ov.remove(), scaledMs(isMobPicker ? 250 : 175));
   };
   const sheetEl = ov.querySelector('.kw-model-picker-sheet');
   if (sheetEl) sheetEl.setAttribute('tabindex', '-1');
   popPickerLayer = pushOverlayLayer({
    id: 'model-picker-overlay',
    element: sheetEl || ov,
    onClose: closePicker,
    trapFocus: true,
    restoreFocus: true,
   });
   ov.addEventListener('click', (ev) => {
    if (ev.target === ov) closePicker();
   });
   ov.querySelector('#btnMpClose').onclick = closePicker;
   ov.querySelector('#btnMpCancel').onclick = closePicker;

   const listHost = ov.querySelector('#mpCheckList');
   const searchInp = ov.querySelector('#mpSearchInp');
   const cntEl = ov.querySelector('#mpSelectedCount');
   const selAllBtn = ov.querySelector('#btnMpSelectAll');

   const getFiltered = () => {
    const q = (searchInp?.value || '').trim().toLowerCase();
    return q ? mergedCandidates.filter((m) => m.id.toLowerCase().includes(q)) : mergedCandidates;
   };

   const addManualTypedId = (rawMid) => {
    const cleanMid = String(rawMid || '').trim();
    if (!cleanMid) return;
    if (singlePick) {
     closePicker();
     onSinglePick?.({ id: cleanMid, contextWindow: inferModelContextWindow(cleanMid, 128000) });
     return;
    }
    if (!seen.has(cleanMid)) {
     seen.add(cleanMid);
     mergedCandidates.unshift({
      id: cleanMid,
      name: cleanMid,
      contextWindow: inferModelContextWindow(cleanMid, 128000),
     });
    }
    checkedSet.add(cleanMid);
    if (searchInp) searchInp.value = '';
    paintList();
   };

   const paintList = () => {
    const rawQuery = (searchInp?.value || '').trim();
    const visible = getFiltered();
    if (cntEl) cntEl.textContent = singlePick ? `显示 ${visible.length} / ${mergedCandidates.length} 个` : `已选 ${checkedSet.size} 个`;
    const allVisChecked = visible.length > 0 && visible.every((m) => checkedSet.has(m.id));
    if (selAllBtn) selAllBtn.textContent = allVisChecked ? '取消全选' : '全选';
    const exactMatchExists = rawQuery && mergedCandidates.some((m) => m.id.toLowerCase() === rawQuery.toLowerCase());
    const quickAddCustomBanner =
     rawQuery && !exactMatchExists
      ? `<div style="padding:7px 10px;border-radius:10px;background:var(--bg-subtle);display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px">
         <span class="tiny">未在列表中？可直接添加 <code class="mono">${esc(rawQuery)}</code></span>
         <button type="button" class="btn sm primary" id="btnMpAddTyped">+ 直接${singlePick ? '填入' : '加入勾选'}</button>
        </div>`
      : '';

    if (!visible.length) {
     listHost.innerHTML =
      quickAddCustomBanner +
      `<div class="tiny" style="padding:18px 14px;text-align:center;line-height:1.65">
       <div>${mergedCandidates.length ? '未匹配到该关键词的模型，可点上方直接加入该模型 ID。' : '当前未能从接口拉取到公开模型列表，可在上方搜索框直接输入模型 ID 加入，或切换手动添加。'}</div>
       ${onJumpManual ? `<button type="button" class="btn sm" id="btnMpJumpManual" style="margin-top:10px">返回手动填写</button>` : ''}
      </div>`;
     listHost.querySelector('#btnMpAddTyped')?.addEventListener('click', () => addManualTypedId(rawQuery));
     listHost.querySelector('#btnMpJumpManual')?.addEventListener('click', () => {
      closePicker();
      onJumpManual?.();
     });
     return;
    }
    listHost.innerHTML =
     quickAddCustomBanner +
     visible
      .map((m) =>
       singlePick
        ? `<button type="button" class="kw-mp-row" data-mp-pick="${esc(m.id)}" style="width:100%;border:0;background:transparent;text-align:left">
           <span class="mono kw-mp-mid">${esc(m.id)}</span>
           <span class="tiny mono" style="margin-left:auto">${Math.round((m.contextWindow || 128000) / 1000)}K · 点选</span>
          </button>`
        : `<label class="kw-mp-row">
           <input type="checkbox" data-mp-mid="${esc(m.id)}" ${checkedSet.has(m.id) ? 'checked' : ''}>
           <span class="mono kw-mp-mid">${esc(m.id)}</span>
           <span class="tiny mono" style="margin-left:auto">${Math.round((m.contextWindow || 128000) / 1000)}K</span>
          </label>`
      )
      .join('');
    listHost.querySelector('#btnMpAddTyped')?.addEventListener('click', () => addManualTypedId(rawQuery));
    if (singlePick) {
     listHost.querySelectorAll('[data-mp-pick]').forEach((rowBtn) => {
      rowBtn.onclick = () => {
       const picked = mergedCandidates.find((x) => x.id === rowBtn.dataset.mpPick);
       closePicker();
       if (picked) onSinglePick?.(picked);
      };
     });
    } else {
     listHost.querySelectorAll('[data-mp-mid]').forEach((cb) => {
      cb.onchange = () => {
       if (cb.checked) checkedSet.add(cb.dataset.mpMid);
       else checkedSet.delete(cb.dataset.mpMid);
       if (cntEl) cntEl.textContent = `已选 ${checkedSet.size} 个`;
      };
     });
    }
   };

   paintList();
   searchInp?.focus();
   searchInp?.addEventListener('input', paintList);
   searchInp?.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') {
     const q = (searchInp.value || '').trim();
     const vis = getFiltered();
     if (vis.length === 1) {
      ev.preventDefault();
      if (singlePick) {
       closePicker();
       onSinglePick?.(vis[0]);
      } else {
       checkedSet.add(vis[0].id);
       paintList();
      }
     } else if (q && !vis.length) {
      ev.preventDefault();
      addManualTypedId(q);
     }
    }
   });
   selAllBtn?.addEventListener('click', () => {
    const visible = getFiltered();
    const allVisChecked = visible.length > 0 && visible.every((m) => checkedSet.has(m.id));
    visible.forEach((m) => {
     if (allVisChecked) checkedSet.delete(m.id);
     else checkedSet.add(m.id);
    });
    paintList();
   });

   const updBtn = ov.querySelector('#btnMpUpdate');
   if (updBtn) {
    updBtn.onclick = async () => {
     const chosen = mergedCandidates
      .filter((m) => checkedSet.has(m.id))
      .map((m) => ({ id: m.id, name: m.name || m.id, contextWindow: m.contextWindow, enabled: true }));
     try {
      const saved = await persistProviderWithModels(draft, chosen, !getActiveDirectModel() && chosen[0] ? chosen[0].id : '', {
       syncServer: Boolean(draft._syncServer),
      });
      if (draft._syncServer && Array.isArray(draft._existingServerModels) && draft._existingServerModels.length && !isMobileUnconfigured()) {
       const chosenLower = new Set(chosen.map((c) => String(c.id).toLowerCase()));
       const removedSrvIds = draft._existingServerModels
        .filter((sm) => sm.id && sm.id !== 'mock' && !chosenLower.has(String(sm.model || '').toLowerCase()))
        .map((sm) => sm.id);
       if (removedSrvIds.length) {
        await api.post('/api/system/models-batch/delete', { model_ids: removedSrvIds }).catch(async () => {
         for (const rid of removedSrvIds) await api.del(`/api/system/models/${encodeURIComponent(rid)}`).catch(() => {});
        });
        const rmSet = new Set(removedSrvIds);
        allServerGroups.forEach((g) => {
         g.models = (g.models || []).filter((gm) => !rmSet.has(gm.id));
        });
        await this.app.chat.refreshMeta();
       }
      }
      closePicker();
      toast(`已更新该 API 下的模型列表（共 ${chosen.length} 个模型）`, '✓');
      await onUpdated?.(saved);
      await this.renderModels(box);
     } catch (err) {
      toast(err.message || '保存模型列表失败', '✕');
     }
    };
   }
  };

  const openProviderSetupModal = (mode = 'third_party', initialId = null, opts = {}) => {
   let curMode = mode === 'custom' ? 'custom' : 'third_party';
   const targetScope = opts?.targetScope || 'default'; // 'default' | 'server'
   let activePrefillGroup = opts?.prefillGroup || null;
   let selPresetId =
    curMode === 'third_party' && initialId && findDirectProviderPreset(initialId)
     ? initialId
     : this._llmSelectedPresetId || DIRECT_PROVIDER_PRESETS[0].id;
   let selCustomId =
    curMode === 'custom' && initialId
     ? initialId
     : this._llmSelectedCustomId || '__new__';

   const resolveModalTitle = () =>
    targetScope === 'server'
     ? curMode === 'custom'
       ? '服务端模型 · 自定义模型 API'
       : '服务端模型 · 第三方模型提供商'
     : isMobView
     ? curMode === 'custom'
       ? '配自定义模型接口'
       : '配手机直连模型'
     : curMode === 'custom'
     ? '自定义模型 API 配置'
     : '第三方模型提供商配置';

   openModal({
    title: resolveModalTitle(),
    width: 600,
    bodyHTML: `<div id="kwProvModalHost"></div>`,
    footHTML: `<button type="button" class="btn ghost" id="btnCloseProvModal">关闭</button>`,
    onMount: (mRoot, closeModal) => {
     const host = mRoot.querySelector('#kwProvModalHost');
     const titleEl = mRoot.querySelector('.modal-head > :first-child');
     mRoot.querySelector('#btnCloseProvModal').onclick = closeModal;

     const mergeLocalAndServerExisting = (localProv, srvGrp, fallbackId = '') => {
      const mergedModels = [];
      const seenMid = new Set();
      for (const lm of localProv?.models || []) {
       const mid = String(lm?.id || '').trim();
       if (!mid || seenMid.has(mid.toLowerCase())) continue;
       seenMid.add(mid.toLowerCase());
       mergedModels.push({
        id: mid,
        name: lm.name || mid,
        contextWindow: Number(lm.contextWindow || 128000),
        enabled: lm.enabled !== false,
       });
      }
      for (const sm of srvGrp?.models || []) {
       const mid = String(sm?.model || '').trim();
       if (!mid || seenMid.has(mid.toLowerCase())) continue;
       seenMid.add(mid.toLowerCase());
       mergedModels.push({
        id: mid,
        name: sm.name || mid,
        contextWindow: Number(sm.context_window || 128000),
        enabled: true,
       });
      }
      const srvDonor = srvGrp?.models?.find((m) => m.has_key)?.id || '';
      const hasAnyKey = Boolean(localProv?.has_key || srvDonor);
      if (!localProv && !srvGrp) return null;
      return {
       ...(localProv || {}),
       id: localProv?.id || fallbackId,
       name: localProv?.name || srvGrp?.label || fallbackId,
       protocol: localProv?.protocol || srvGrp?.provider || 'openai',
       baseUrl: localProv?.baseUrl || srvGrp?.baseUrl || '',
       models: mergedModels,
       has_key: hasAnyKey,
       _srvDonorModelId: srvDonor,
       _srvModels: srvGrp?.models || [],
      };
     };

     const paintModal = () => {
      if (titleEl) titleEl.textContent = resolveModalTitle();
      const mActiveDirect = getActiveDirectModel();
      const mCustomProvs = listDirectProviders().filter((x) => x.isCustom);
      const mPreset = findDirectProviderPreset(selPresetId) || DIRECT_PROVIDER_PRESETS[0];
      const rawSavedThird = getDirectProvider(mPreset.id);
      const mIsLocal = Boolean(mPreset.isOnDevice || mPreset.id === 'ondevice_gguf');
      const allowMergeSrv = !isMobView || targetScope === 'server';
      const matchedSrvThird = !allowMergeSrv
       ? null
       : (activePrefillGroup?.sourceKind === 'third_party' &&
          (!activePrefillGroup.presetId || activePrefillGroup.presetId === mPreset.id)
          ? activePrefillGroup
          : null) ||
         allServerGroups.find(
          (g) => g.presetId === mPreset.id || (!mIsLocal && mPreset.baseUrl && normBaseUrl(g.baseUrl) === normBaseUrl(mPreset.baseUrl))
         ) ||
         null;
      const mSavedThird = mergeLocalAndServerExisting(rawSavedThird, matchedSrvThird, mPreset.id);

      const rawSavedCustom = selCustomId !== '__new__' ? getDirectProvider(selCustomId) : null;
      const matchedSrvCustom = !allowMergeSrv
       ? null
       : (rawSavedCustom?.baseUrl
          ? allServerGroups.find((g) => normBaseUrl(g.baseUrl) === normBaseUrl(rawSavedCustom.baseUrl))
          : activePrefillGroup?.sourceKind === 'custom'
            ? activePrefillGroup
            : null) || null;
      const mSavedCustom =
       selCustomId !== '__new__'
        ? mergeLocalAndServerExisting(rawSavedCustom, matchedSrvCustom, selCustomId)
        : allowMergeSrv && activePrefillGroup?.sourceKind === 'custom'
          ? mergeLocalAndServerExisting(
             null,
             activePrefillGroup,
             autoCustomProviderId('', activePrefillGroup.label, activePrefillGroup.baseUrl)
            )
          : null;

      const paintPresetOpts = (arr) =>
       arr
        .map((pr) => {
         const sv = getDirectProvider(pr.id);
         const sg = allowMergeSrv
          ? allServerGroups.find((g) => g.presetId === pr.id || (pr.baseUrl && normBaseUrl(g.baseUrl) === normBaseUrl(pr.baseUrl)))
          : null;
         const cnt = Math.max(sv?.models?.length || 0, sg?.models?.length || 0);
         const hasK = Boolean(sv?.has_key || sg?.models?.some((x) => x.has_key));
         const mark = hasK || cnt ? ` · 已配(${cnt})` : '';
         return `<option value="${esc(pr.id)}" ${pr.id === mPreset.id ? 'selected' : ''}>${esc(pr.label)}${esc(mark)}</option>`;
        })
        .join('');

      const topSwitcherHTML = `
       <div class="seg kw-prov-mode-seg" id="kwProvModeSwitcher" role="tablist" aria-label="选择供应商或自定义接口" style="width:100%;margin-bottom:14px">
        <button type="button" role="tab" aria-selected="${curMode === 'third_party'}" class="${curMode === 'third_party' ? 'on' : ''}" data-switch-prov-mode="third_party" style="flex:1">
         <span>${isMobView ? '主流平台' : '主流模型平台'}</span>
        </button>
        <button type="button" role="tab" aria-selected="${curMode === 'custom'}" class="${curMode === 'custom' ? 'on' : ''}" data-switch-prov-mode="custom" style="flex:1">
         <span>自定义接口${mCustomProvs.length ? ` (${mCustomProvs.length})` : ''}</span>
        </button>
       </div>
      `;

      const tpCustomBaseOverride =
       rawSavedThird?.baseUrl && normBaseUrl(rawSavedThird.baseUrl) !== normBaseUrl(mPreset.baseUrl)
        ? rawSavedThird.baseUrl
        : matchedSrvThird?.baseUrl && normBaseUrl(matchedSrvThird.baseUrl) !== normBaseUrl(mPreset.baseUrl)
          ? matchedSrvThird.baseUrl
          : '';

      const preCustomId = mSavedCustom?.id || '';
      const preCustomName = mSavedCustom?.name || (activePrefillGroup?.sourceKind === 'custom' ? activePrefillGroup.label || '' : '');
      const preCustomBase = mSavedCustom?.baseUrl || (activePrefillGroup?.sourceKind === 'custom' ? activePrefillGroup.baseUrl || '' : '');
      const preCustomProto = mSavedCustom?.protocol || (activePrefillGroup?.sourceKind === 'custom' ? activePrefillGroup.provider || 'openai' : 'openai');

      host.innerHTML =
       topSwitcherHTML +
       (curMode === 'third_party'
        ? `<div class="kw-llm-panel">
            <div class="kw-llm-field">
             <label class="kw-llm-lbl" for="tpProviderSel">${isMobView ? '选个模型平台' : '提供商'}</label>
             <select class="input" id="tpProviderSel">
              <optgroup label="国内主流模型服务">${paintPresetOpts(domesticPresets)}</optgroup>
              <optgroup label="国外主流模型服务">${paintPresetOpts(globalPresets)}</optgroup>
              <optgroup label="本机 / 端侧离线">${paintPresetOpts(localPresets)}</optgroup>
             </select>
             <div class="kw-llm-links-bar" id="tpOfficialLinks">
              ${safeHttpUrl(mPreset.consoleUrl) ? `<a class="btn sm ghost kw-ext-link" href="${esc(mPreset.consoleUrl)}" target="_blank" rel="noopener noreferrer" data-console-link>访问官网（获取 Key）↗</a>` : ''}
              ${safeHttpUrl(mPreset.docsUrl) ? `<a class="btn sm ghost kw-ext-link" href="${esc(mPreset.docsUrl)}" target="_blank" rel="noopener noreferrer" data-docs-link>接入教程 ↗</a>` : ''}
              <span class="chip">${esc(mPreset.probeDesc || 'GET /models')}</span>
             </div>
             ${mPreset.planHint ? `<div class="tiny kw-llm-plan-hint">${esc(mPreset.planHint)}</div>` : ''}
             ${
              !mIsLocal
               ? `<div class="kw-llm-endpoint-box">
                   <span class="tiny">API 地址：</span>
                   <code class="mono">${esc(tpCustomBaseOverride || mPreset.baseUrl)}</code>
                  </div>`
               : ''
             }
            </div>
            ${
             mIsLocal
              ? `<div class="kw-llm-field" style="padding:10px 12px;border-radius:12px;background:var(--bg-subtle)">
                  <label class="kw-llm-lbl" for="tpLocalPort">${isMobView ? '本机端侧模型服务端口（兼容 llama.cpp / SmolChat / Ollama，免 API 密钥）' : '本机本地模型服务端口（兼容 Ollama / LM Studio / llama.cpp / vLLM / SGLang，免 API 密钥）'}</label>
                  <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
                   <input class="input mono" type="number" id="tpLocalPort" min="1024" max="65535" value="${Number(rawSavedThird?.onDevicePort || mPreset.defaultPort || 8080)}" style="width:120px">
                   <button type="button" class="chip" data-tp-port="11434" style="cursor:pointer">Ollama 11434</button>
                   <button type="button" class="chip" data-tp-port="1234" style="cursor:pointer">LM Studio 1234</button>
                   <button type="button" class="chip" data-tp-port="8080" style="cursor:pointer">${isMobView ? 'llama.cpp / SmolChat 8080' : 'llama.cpp 8080'}</button>
                   <button type="button" class="chip" data-tp-port="8000" style="cursor:pointer">vLLM 8000</button>
                   <button type="button" class="chip" data-tp-port="30000" style="cursor:pointer">SGLang 30000</button>
                  </div>
                 </div>`
              : `<div class="kw-llm-field">
                  <div class="row-between" style="margin-bottom:4px">
                   <label class="kw-llm-lbl" for="tpApiKey" style="margin:0">API 密钥</label>
                   ${mSavedThird?.has_key ? `<span class="chip ok">密钥已保存（新增模型自动复用）</span>` : `<span class="tiny" style="color:var(--warn)">首次接入请粘贴 API 密钥</span>`}
                  </div>
                  <div style="display:flex;gap:6px">
                   <input class="input mono" type="password" id="tpApiKey" style="flex:1" autocomplete="off" placeholder="${mSavedThird?.has_key ? '已加密保存（留空自动复用原密钥，输入新值可覆盖）' : `粘贴 ${esc(mPreset.label)} 的 API 密钥`}">
                   <button type="button" class="btn ghost" id="btnTpToggleKey" style="padding:0 10px">显/隐</button>
                  </div>
                 </div>`
            }
            <details class="kw-llm-adv-details" ${tpCustomBaseOverride || mPreset.id === 'azure_openai' ? 'open' : ''}>
             <summary>自定义设置（API 地址覆盖、重试策略、套餐备注）</summary>
             <div class="kw-llm-adv-body">
              ${
               !mIsLocal
                ? `<div class="kw-llm-field">
                    <label class="kw-llm-lbl" for="tpBaseUrl">API 地址（接口地址，勿当网页打开）</label>
                    <input class="input mono" id="tpBaseUrl" value="${esc(tpCustomBaseOverride)}" placeholder="留空默认使用：${esc(mPreset.baseUrl)}">
                   </div>`
                : ''
              }
              <div class="grid-2" style="gap:10px">
               <div class="kw-llm-field">
                <label class="kw-llm-lbl" for="tpRetrySel">重试策略</label>
                <select class="input" id="tpRetrySel">
                 <option value="transient" ${(rawSavedThird?.retryPolicy || 'transient') === 'transient' ? 'selected' : ''}>默认（仅临时错误自动重试）</option>
                 <option value="none" ${rawSavedThird?.retryPolicy === 'none' ? 'selected' : ''}>不自动重试</option>
                 <option value="aggressive" ${rawSavedThird?.retryPolicy === 'aggressive' ? 'selected' : ''}>弱网多次重试</option>
                </select>
               </div>
               <div class="kw-llm-field">
                <label class="kw-llm-lbl" for="tpPlanNote">套餐 / Plan 备注（可选）</label>
                <input class="input" id="tpPlanNote" value="${esc(rawSavedThird?.planNote || '')}" placeholder="例如：按量 / Token Plan">
               </div>
              </div>
             </div>
            </details>
            <div class="divider"></div>
            ${renderCatalogSection(mSavedThird || { id: mPreset.id, models: [] }, false)}
           </div>`
        : `<div class="kw-llm-panel studio-tab-stage">
            ${
             mCustomProvs.length
              ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                  ${mCustomProvs.map((cp) => `<button type="button" class="btn sm ${cp.id === selCustomId ? 'primary' : 'ghost'}" data-pick-custom="${esc(cp.id)}">${esc(cp.name)} (${(cp.models || []).length})</button>`).join('')}
                  <button type="button" class="btn sm ${selCustomId === '__new__' ? 'primary' : ''}" data-pick-custom="__new__">+ 新建</button>
                  ${rawSavedCustom ? `<button type="button" class="btn sm ghost danger" id="btnDelCustomProv" style="margin-left:auto">删除</button>` : ''}
                 </div>`
              : ''
            }
            <div class="grid-2" style="gap:10px">
             <div class="kw-llm-field">
              <label class="kw-llm-lbl" for="cpDisplayName">接口名称</label>
              <input class="input" id="cpDisplayName" value="${esc(preCustomName)}" placeholder="如：自建网关 / 中转站">
             </div>
             <div class="kw-llm-field">
              <label class="kw-llm-lbl" for="cpProtocol">接口协议</label>
              <select class="input" id="cpProtocol">
               <option value="openai" ${preCustomProto === 'openai' ? 'selected' : ''}>OpenAI 兼容</option>
               <option value="anthropic" ${preCustomProto === 'anthropic' ? 'selected' : ''}>Anthropic Claude</option>
               <option value="gemini" ${preCustomProto === 'gemini' ? 'selected' : ''}>Google Gemini</option>
              </select>
             </div>
            </div>
            <div class="kw-llm-field">
             <label class="kw-llm-lbl" for="cpBaseUrl">API 地址</label>
             <input class="input mono" id="cpBaseUrl" value="${esc(preCustomBase)}" placeholder="https://gateway.example.com/v1">
            </div>
            <div class="kw-llm-field">
             <div class="row-between" style="margin-bottom:4px">
              <label class="kw-llm-lbl" for="cpApiKey" style="margin:0">API 密钥</label>
              ${mSavedCustom?.has_key ? `<span class="chip ok">已保存</span>` : ''}
             </div>
             <div style="display:flex;gap:6px">
              <input class="input mono" type="password" id="cpApiKey" style="flex:1" autocomplete="off" placeholder="${mSavedCustom?.has_key ? '留空自动复用已存密钥' : '粘贴 API 密钥'}">
              <button type="button" class="btn ghost" id="btnCpToggleKey" style="padding:0 10px">显/隐</button>
             </div>
            </div>
            <details class="kw-set-fold" style="border:1px solid var(--line);border-radius:10px;overflow:hidden">
             <summary style="padding:9px 12px;font-size:12.5px">高级选项（选填）</summary>
             <div class="kw-set-fold-body" style="padding:10px 12px;display:grid;gap:10px">
              <div class="kw-llm-field">
               <label class="kw-llm-lbl" for="cpProvId">接口标识 ID（留空自动生成）</label>
               <input class="input mono" id="cpProvId" value="${esc(preCustomId)}" ${rawSavedCustom ? 'readonly' : ''} placeholder="自动生成">
              </div>
              <div class="kw-llm-field">
               <div class="row-between" style="margin-bottom:4px">
                <label class="kw-llm-lbl" for="cpConsoleUrl" style="margin:0">控制台链接</label>
                ${safeHttpUrl(rawSavedCustom?.consoleUrl) ? `<a class="btn sm ghost kw-ext-link" href="${esc(rawSavedCustom.consoleUrl)}" target="_blank" rel="noopener noreferrer">访问 ↗</a>` : ''}
               </div>
               <input class="input mono" id="cpConsoleUrl" value="${esc(rawSavedCustom?.consoleUrl || '')}" placeholder="https://console.example.com">
              </div>
             </div>
            </details>
            <div class="divider"></div>
            ${renderCatalogSection(mSavedCustom || { id: '', models: [] }, true)}
           </div>`);

      enhanceSelects(host);

      host.querySelectorAll('[data-switch-prov-mode]').forEach((swBtn) => {
       swBtn.onclick = () => {
        const nextM = swBtn.dataset.switchProvMode === 'custom' ? 'custom' : 'third_party';
        if (nextM === curMode) return;
        curMode = nextM;
        this._llmProviderTab = curMode;
        paintModal();
       };
      });

      const collectDraft = () => {
       if (curMode === 'custom') {
        const rawBase = (host.querySelector('#cpBaseUrl')?.value || '').trim();
        const rawName = (host.querySelector('#cpDisplayName')?.value || '').trim();
        const rawId = (host.querySelector('#cpProvId')?.value || '').trim().toLowerCase();
        const autoId = autoCustomProviderId(rawId, rawName, rawBase);
        // 若用户填入的自定义 API 地址与已有自定义供应商或服务端分组一致，自动合并继承其已有模型与密钥
        const sameUrlLocal = rawBase ? mCustomProvs.find((cp) => normBaseUrl(cp.baseUrl) === normBaseUrl(rawBase)) : null;
        const sameUrlSrv = allowMergeSrv && rawBase ? allServerGroups.find((g) => normBaseUrl(g.baseUrl) === normBaseUrl(rawBase)) : null;
        const effectiveExisting =
         mSavedCustom || mergeLocalAndServerExisting(sameUrlLocal || getDirectProvider(autoId), sameUrlSrv, autoId);
        let fallbackName = rawName;
        if (!fallbackName && rawBase) {
         try {
          fallbackName = new URL(rawBase).hostname.replace(/^www\./, '');
         } catch {}
        }
        return {
         id: effectiveExisting?.id || autoId,
         isCustom: true,
         name: fallbackName || effectiveExisting?.name || autoId,
         protocol: host.querySelector('#cpProtocol')?.value || 'openai',
         baseUrl: rawBase,
         consoleUrl: (host.querySelector('#cpConsoleUrl')?.value || '').trim(),
         docsUrl: '',
         apiKey: (host.querySelector('#cpApiKey')?.value || '').trim() || undefined,
         isOnDevice: false,
         onDevicePort: 8080,
         retryPolicy: 'transient',
         planNote: '',
         existing: effectiveExisting,
         _inheritModelId: effectiveExisting?._srvDonorModelId || '',
         _existingServerModels: effectiveExisting?._srvModels || [],
         _syncServer: targetScope === 'server' || !isMobView,
        };
       }
       const baseOverride = (host.querySelector('#tpBaseUrl')?.value || '').trim();
       const portVal = Number(host.querySelector('#tpLocalPort')?.value || mPreset.defaultPort || 8080);
       return {
        id: mPreset.id,
        isCustom: false,
        name: mPreset.label,
        protocol: mPreset.protocol || 'openai',
        baseUrl: mIsLocal ? `__ondevice_port__:${portVal}` : baseOverride || mPreset.baseUrl,
        consoleUrl: mPreset.consoleUrl || '',
        docsUrl: mPreset.docsUrl || '',
        apiKey: (host.querySelector('#tpApiKey')?.value || '').trim() || undefined,
        isOnDevice: mIsLocal,
        onDevicePort: portVal,
        retryPolicy: host.querySelector('#tpRetrySel')?.value || 'transient',
        planNote: (host.querySelector('#tpPlanNote')?.value || '').trim(),
        existing: mSavedThird,
        _inheritModelId: mSavedThird?._srvDonorModelId || '',
        _existingServerModels: mSavedThird?._srvModels || [],
        _syncServer: targetScope === 'server' || !isMobView,
       };
      };

      host.querySelector('#tpProviderSel')?.addEventListener('change', (e) => {
       selPresetId = e.target.value;
       this._llmSelectedPresetId = selPresetId;
       activePrefillGroup = null;
       paintModal();
      });
      host.querySelectorAll('[data-pick-custom]').forEach((b) => {
       b.onclick = () => {
        selCustomId = b.dataset.pickCustom;
        this._llmSelectedCustomId = selCustomId;
        activePrefillGroup = null;
        paintModal();
       };
      });
      host.querySelector('#btnDelCustomProv')?.addEventListener('click', async () => {
       if (!rawSavedCustom) return;
       deleteDirectProvider(rawSavedCustom.id);
       selCustomId = '__new__';
       this._llmSelectedCustomId = '__new__';
       activePrefillGroup = null;
       await this.app.chat.refreshMeta();
       toast(isMobView ? `已删掉自定义接口 ${rawSavedCustom.name}` : `已删掉自定义提供商 ${rawSavedCustom.name}`, '✓');
       paintModal();
       await this.renderModels(box);
      });
      host.querySelector('#btnTpToggleKey')?.addEventListener('click', () => {
       const ki = host.querySelector('#tpApiKey');
       if (ki) ki.type = ki.type === 'password' ? 'text' : 'password';
      });
      host.querySelector('#btnCpToggleKey')?.addEventListener('click', () => {
       const ki = host.querySelector('#cpApiKey');
       if (ki) ki.type = ki.type === 'password' ? 'text' : 'password';
      });
      host.querySelectorAll('[data-tp-port]').forEach((b) => {
       b.onclick = () => {
        const inp = host.querySelector('#tpLocalPort');
        if (inp) inp.value = b.dataset.tpPort;
       };
      });

      const showManualInline = () => {
       const mBox = host.querySelector('#manualAddInlineBox');
       if (mBox) {
        animatePanelToggle(mBox, true);
        host.querySelector('#manualCatMid')?.focus();
       }
      };
      host.querySelector('#btnManualAddCatalogModel')?.addEventListener('click', showManualInline);
      host.querySelector('#btnCancelManualCat')?.addEventListener('click', () => {
       const mBox = host.querySelector('#manualAddInlineBox');
       if (mBox) animatePanelToggle(mBox, false);
      });
      host.querySelector('#manualCatMid')?.addEventListener('input', (e) => {
       const ctxInp = host.querySelector('#manualCatCtx');
       if (ctxInp) ctxInp.value = String(inferModelContextWindow(e.target.value, 128000));
      });
      const submitManualCatalogModel = async () => {
       const draft = collectDraft();
       const mid = (host.querySelector('#manualCatMid')?.value || '').trim();
       if (!mid) {
        toast('请输入要添加的模型 ID', '△');
        host.querySelector('#manualCatMid')?.focus();
        return;
       }
       if (draft.isCustom && !draft.baseUrl) {
        toast('请先填写自定义 API 地址', '△');
        host.querySelector('#cpBaseUrl')?.focus();
        return;
       }
       const ctx = Math.max(4096, Number(host.querySelector('#manualCatCtx')?.value || 128000));
       const prevModels = Array.isArray(draft.existing?.models) ? [...draft.existing.models] : [];
       const nextModels = [
        ...prevModels.filter((x) => String(x.id).toLowerCase() !== mid.toLowerCase()),
        { id: mid, name: mid, contextWindow: ctx, enabled: true },
       ];
       try {
        const saved = await persistProviderWithModels(draft, nextModels, !mActiveDirect ? mid : '', {
         syncServer: Boolean(draft._syncServer),
        });
        if (draft.isCustom && saved?.id) {
         selCustomId = saved.id;
         this._llmSelectedCustomId = saved.id;
        }
        toast(`已在该 API 下添加模型 ${mid}`, '✓');
        await this.renderModels(box);
        paintModal();
       } catch (err) {
        toast(err.message || '添加失败', '✕');
       }
      };
      host.querySelector('#btnConfirmManualCat')?.addEventListener('click', submitManualCatalogModel);
      host.querySelector('#manualCatMid')?.addEventListener('keydown', (ev) => {
       if (ev.key === 'Enter') {
        ev.preventDefault();
        submitManualCatalogModel();
       }
      });

      host.querySelector('#btnFetchAvailModels')?.addEventListener('click', async (ev) => {
       const draft = collectDraft();
       if (draft.isCustom && !draft.baseUrl) {
        toast('请先填写自定义 API 地址后再查找可用模型', '△');
        host.querySelector('#cpBaseUrl')?.focus();
        return;
       }
       const btn = ev.currentTarget;
       const orig = btn.textContent;
       btn.disabled = true;
       btn.textContent = '查找中…';
       try {
        const res = await fetchProviderAvailableModels({
         providerId: draft.id,
         protocol: draft.protocol,
         baseUrl: draft.baseUrl,
         apiKey: draft.apiKey || '',
         isOnDevice: draft.isOnDevice,
         onDevicePort: draft.onDevicePort,
         inheritFromModelId: draft._inheritModelId || '',
         hasServerSavedKey: Boolean(draft.existing?.has_key),
        });
        openSelectModelsDialog({
         draft,
         fetchedList: res.models || [],
         warning: (res?.error_code ? formatApiError(res, getUiLang()) : '') || res.warning || '',
         onUpdated: (saved) => {
          if (draft.isCustom && saved?.id) {
           selCustomId = saved.id;
           this._llmSelectedCustomId = saved.id;
          }
          paintModal();
         },
         onJumpManual: showManualInline,
        });
       } finally {
        btn.disabled = false;
        btn.textContent = orig;
       }
      });

      const runLiveProbe = async (targetModelId) => {
       const draft = collectDraft();
       const outEl = host.querySelector('#dmLiveTestOut');
       const probeMid = targetModelId || draft.existing?.models?.[0]?.id || '';
       if (!probeMid) {
        if (outEl) {
         outEl.style.display = 'block';
         outEl.style.color = 'var(--ink-2)';
         outEl.textContent = '正在通过 /models 实时探测密钥与接口连通性…';
        }
        const fetchRes = await fetchProviderAvailableModels({
         providerId: draft.id,
         protocol: draft.protocol,
         baseUrl: draft.baseUrl,
         apiKey: draft.apiKey || '',
         isOnDevice: draft.isOnDevice,
         onDevicePort: draft.onDevicePort,
         inheritFromModelId: draft._inheritModelId || '',
         hasServerSavedKey: Boolean(draft.existing?.has_key),
        });
        if (outEl) {
         outEl.style.color = fetchRes.ok ? 'var(--ok)' : 'var(--err)';
         const lang = getUiLang();
         const isEn = lang === 'en';
         const wTxt = (fetchRes?.error_code ? formatApiError(fetchRes, lang) : '') || fetchRes.warning || (isEn ? 'Could not discover models — check API key or endpoint' : '未能探测到可用模型，请核对密钥或接口地址');
         outEl.textContent = fetchRes.ok
          ? isEn
            ? `Connected — discovered ${fetchRes.models.length} model(s)`
            : `密钥与接口连通正常，实时查找到 ${fetchRes.models.length} 个可用模型`
          : wTxt;
        }
        return;
       }
       if (outEl) {
        outEl.style.display = 'block';
        outEl.style.color = 'var(--ink-2)';
        outEl.textContent = `正在测试 ${probeMid}…`;
       }
       const matchedSrvModel = (draft._existingServerModels || []).find(
        (sm) => String(sm.model || '').toLowerCase() === String(probeMid).toLowerCase()
       );
       if (!draft.apiKey && matchedSrvModel?.id && !isMobileUnconfigured()) {
        try {
         const sr = await api.post(`/api/system/models/${encodeURIComponent(matchedSrvModel.id)}/test`, {});
         if (outEl) {
          outEl.style.color = sr.ok ? 'var(--ok)' : 'var(--err)';
          const lang = getUiLang();
          const isEn = lang === 'en';
          const srErr = (sr?.error_code ? formatApiError(sr, lang) : '') || sr.error || (isEn ? 'Check key, URL, or model ID' : '请检查密钥、地址或模型 ID');
          outEl.textContent = sr.ok
           ? isEn
             ? `${probeMid} connected · ${sr.latency_ms} ms`
             : `${probeMid} 连通正常 · 延迟 ${sr.latency_ms} ms`
           : isEn
             ? `Probe failed: ${srErr}`
             : `连接未通过：${srErr}`;
         }
         return;
        } catch {}
       }
       const res = await testDirectModelConnection(
        {
         id: makeProviderModelEntryId(draft.id || 'probe', probeMid),
         providerId: draft.id,
         model: probeMid,
         protocol: draft.protocol,
         provider: draft.protocol,
         base_url: draft.baseUrl,
         baseUrl: draft.baseUrl,
         isOnDevice: draft.isOnDevice,
         onDevicePort: draft.onDevicePort,
        },
        draft.apiKey
       );
       if (outEl) {
        outEl.style.color = res.ok ? 'var(--ok)' : 'var(--err)';
        outEl.textContent = res.ok
         ? `${probeMid} 直连正常 · 首包延迟 ${res.latency_ms} ms`
         : `连接未通过：${res.error || '请检查密钥、地址或模型 ID'}`;
       }
      };

      host.querySelector('#btnTestCurrentProvider')?.addEventListener('click', () => runLiveProbe(''));
      host.querySelector('#btnSaveProviderConfig')?.addEventListener('click', async () => {
       const draft = collectDraft();
       if (draft.isCustom && !draft.baseUrl) {
        toast('请填写自定义 API 地址', '△');
        host.querySelector('#cpBaseUrl')?.focus();
        return;
       }
       if (!draft.isOnDevice && !draft.apiKey && !draft.existing?.has_key) {
        toast(isMobView ? '先贴一下 API 密钥吧（只加密存在你手机里）' : '请先粘贴 API 密钥（仅加密保存在本机）', '△');
        return;
       }
       const curModels = Array.isArray(draft.existing?.models) ? draft.existing.models : [];
       try {
        const saved = await persistProviderWithModels(draft, curModels, '', { syncServer: Boolean(draft._syncServer) });
        if (draft.isCustom && saved?.id) {
         selCustomId = saved.id;
         this._llmSelectedCustomId = saved.id;
        }
        toast(isMobView ? `已存好 ${draft.name} 的设置` : `已保存 ${draft.name} 的配置`, '✓');
        await this.renderModels(box);
        paintModal();
       } catch (err) {
        toast(err.message || '保存失败', '✕');
       }
      });

      host.querySelectorAll('[data-cat-ctx]').forEach((b) => {
       b.onclick = () => {
        const mid = b.dataset.catCtx;
        const curVal = Number(b.dataset.catCtxVal || 128000);
        const ctxChoices = [32000, 64000, 128000, 200000, 1000000].map((v) => ({
         value: String(v),
         label: v >= 1000000 ? `${v / 1000000}M Tokens` : `${Math.round(v / 1000)}K Tokens`,
        }));
        openPopover(
         b,
         ctxChoices,
         String(curVal),
         async (pickedStr) => {
          const nextCtx = Number(pickedStr) || 128000;
          const draft = collectDraft();
          const nextModels = (draft.existing?.models || []).map((x) =>
           x.id === mid ? { ...x, contextWindow: nextCtx } : x
          );
          const saved = await persistProviderWithModels(draft, nextModels, '', { syncServer: Boolean(draft._syncServer) });
          if (draft.isCustom && saved?.id) selCustomId = saved.id;
          await this.renderModels(box);
          paintModal();
         },
         { headerTitle: `${mid} 上下文窗口`, width: 190 }
        );
       };
      });

      host.querySelectorAll('[data-cat-default]').forEach((b) => {
       b.onclick = async () => {
        const draft = collectDraft();
        setActiveDirectModelId(makeProviderModelEntryId(draft.id, b.dataset.catDefault));
        const matchedSrv = allowMergeSrv
         ? (draft._existingServerModels || []).find(
            (sm) => String(sm.model || '').toLowerCase() === String(b.dataset.catDefault || '').toLowerCase()
           )
         : null;
        if (matchedSrv?.id && !isMobileUnconfigured()) {
         await api
          .put('/api/system/routes', {
           routes: {
            ...routes,
            chat: matchedSrv.id,
            tutor: matchedSrv.id,
            quiz: matchedSrv.id,
            summarize: matchedSrv.id,
            extract: matchedSrv.id,
            title: matchedSrv.id,
            verify: matchedSrv.id,
           },
          })
          .catch(() => {});
        }
        await this.app.chat.refreshMeta();
        toast(isMobView && targetScope !== 'server' ? `已将 ${b.dataset.catDefault} 设为手机直连默认模型` : `已将 ${b.dataset.catDefault} 设为新会话全局默认模型`, '✓');
        await this.renderModels(box);
        paintModal();
       };
      });
      host.querySelectorAll('[data-cat-test]').forEach((b) => {
       b.onclick = () => runLiveProbe(b.dataset.catTest);
      });
      host.querySelectorAll('[data-cat-rm]').forEach((b) => {
       b.onclick = async () => {
        const mid = b.dataset.catRm;
        const draft = collectDraft();
        const nextModels = (draft.existing?.models || []).filter((x) => x.id !== mid);
        const matchedSrv = allowMergeSrv
         ? (draft._existingServerModels || []).find(
            (sm) => String(sm.model || '').toLowerCase() === String(mid || '').toLowerCase()
           )
         : null;
        if (matchedSrv?.id && matchedSrv.id !== 'mock' && !isMobileUnconfigured()) {
         await api.del(`/api/system/models/${encodeURIComponent(matchedSrv.id)}`).catch(() => {});
         allServerGroups.forEach((g) => {
          g.models = (g.models || []).filter((gm) => gm.id !== matchedSrv.id);
         });
         if (activePrefillGroup?.models) {
          activePrefillGroup.models = activePrefillGroup.models.filter((gm) => gm.id !== matchedSrv.id);
         }
        }
        const saved = await persistProviderWithModels(draft, nextModels, '', { syncServer: false });
        if (draft.isCustom && saved?.id) selCustomId = saved.id;
        toast(`已从列表移除 ${mid}`, '×');
        await this.renderModels(box);
        paintModal();
       };
      });
     };

     paintModal();
    },
   });
  };

  // ==================== 同 API 卡片内直接新增模型 & 一键查找模型 ====================
  const syncAddedModelToLocalDirectProvider = (grp, mid, dispName, ctx) => {
   const directMatch =
    (grp.presetId ? getDirectProvider(grp.presetId) : null) ||
    listDirectProviders().find((p) => p.baseUrl && normBaseUrl(p.baseUrl) === normBaseUrl(grp.baseUrl));
   if (!directMatch) return;
   const prevList = Array.isArray(directMatch.models) ? [...directMatch.models] : [];
   if (prevList.some((x) => String(x.id).toLowerCase() === mid.toLowerCase())) return;
   saveDirectProvider({
    ...directMatch,
    models: [...prevList, { id: mid, name: dispName || mid, contextWindow: ctx, enabled: true }],
   });
  };

  box.querySelectorAll('[data-grp-quick-toggle]').forEach((btn) => {
   btn.onclick = () => {
    const gKey = btn.dataset.grpQuickToggle;
    const qBox = Array.from(box.querySelectorAll('[data-grp-quick-box]')).find((el) => el.dataset.grpQuickBox === gKey);
    if (!qBox) return;
    const willOpen = qBox.classList.contains('hidden') || getComputedStyle(qBox).display === 'none';
    animatePanelToggle(qBox, willOpen);
    if (willOpen) qBox.querySelector('[data-grp-q-mid]')?.focus();
   };
  });

  box.querySelectorAll('[data-grp-q-cancel]').forEach((btn) => {
   btn.onclick = () => {
    const gKey = btn.dataset.grpQCancel;
    const qBox = Array.from(box.querySelectorAll('[data-grp-quick-box]')).find((el) => el.dataset.grpQuickBox === gKey);
    if (qBox) animatePanelToggle(qBox, false);
   };
  });

  box.querySelectorAll('[data-grp-quick-box]').forEach((qBox) => {
   const midInp = qBox.querySelector('[data-grp-q-mid]');
   const nameInp = qBox.querySelector('[data-grp-q-name]');
   const ctxInp = qBox.querySelector('[data-grp-q-ctx]');
   const subBtn = qBox.querySelector('[data-grp-q-submit]');
   midInp?.addEventListener('input', () => {
    if (ctxInp) ctxInp.value = String(inferModelContextWindow(midInp.value, 128000));
   });
   const doQuickSubmit = async () => {
    const gKey = qBox.dataset.grpQuickBox;
    const grp = allServerGroups.find((g) => g.key === gKey);
    if (!grp) return;
    const mid = (midInp?.value || '').trim();
    if (!mid) {
     toast('请输入要在此 API 下新增的模型 ID', '△');
     midInp?.focus();
     return;
    }
    const dispName = (nameInp?.value || '').trim() || mid;
    const ctx = Math.max(4096, Number(ctxInp?.value || inferModelContextWindow(mid, 128000)));
    const existedSame = grp.models.find((m) => String(m.model || '').toLowerCase() === mid.toLowerCase());
    const keyDonor = grp.models.find((m) => m.has_key);
    if (subBtn) subBtn.disabled = true;
    try {
     await api.post('/api/system/models', {
      name: dispName,
      provider: grp.provider === 'anthropic' ? 'anthropic' : 'openai',
      base_url: grp.baseUrl,
      model: mid,
      context_window: ctx,
      inherit_key_from: keyDonor?.id || undefined,
      extra: {
       ...(grp.presetId ? { provider_id: grp.presetId } : {}),
       provider_label: grp.label,
       source_kind: grp.sourceKind,
      },
     });
     syncAddedModelToLocalDirectProvider(grp, mid, dispName, ctx);
     this._serverModelsOpen = true;
     await this.app.chat.refreshMeta();
     toast(existedSame ? `已更新 ${grp.label} 下的模型 ${mid}` : `已在 ${grp.label} 下新增模型 ${mid}`, '✓');
     await this.renderModels(box);
    } catch (err) {
     toast(err.message || '新增模型失败', '✕');
     if (subBtn) subBtn.disabled = false;
    }
   };
   if (subBtn) subBtn.onclick = doQuickSubmit;
   [midInp, nameInp, ctxInp].forEach((inp) => {
    inp?.addEventListener('keydown', (ev) => {
     if (ev.key === 'Enter') {
      ev.preventDefault();
      doQuickSubmit();
     }
    });
   });
  });

  box.querySelectorAll('[data-grp-discover]').forEach((btn) => {
   btn.onclick = async () => {
    const grp = allServerGroups.find((g) => g.key === btn.dataset.grpDiscover);
    if (!grp) return;
    const keyDonor = grp.models.find((m) => m.has_key);
    const matchedDirect =
     (grp.presetId ? getDirectProvider(grp.presetId) : null) ||
     listDirectProviders().find((p) => p.baseUrl && normBaseUrl(p.baseUrl) === normBaseUrl(grp.baseUrl));
    const draftId =
     matchedDirect?.id ||
     (grp.sourceKind === 'third_party' && grp.presetId
      ? grp.presetId
      : autoCustomProviderId('', grp.label, grp.baseUrl));
    const draft = {
     id: draftId,
     isCustom: grp.sourceKind === 'custom' && !findDirectProviderPreset(draftId),
     name: grp.label,
     protocol: grp.provider || 'openai',
     baseUrl: grp.baseUrl,
     consoleUrl: matchedDirect?.consoleUrl || '',
     docsUrl: matchedDirect?.docsUrl || '',
     apiKey: undefined,
     isOnDevice: isLoopbackUrl(grp.baseUrl),
     onDevicePort: Number((grp.baseUrl.match(/:(\d{2,5})(?:\/|$)/) || [])[1] || 11434),
     retryPolicy: matchedDirect?.retryPolicy || 'transient',
     planNote: matchedDirect?.planNote || '',
     existing: {
      id: draftId,
      has_key: Boolean(keyDonor || matchedDirect?.has_key),
      models: grp.models.map((m) => ({
       id: m.model,
       name: m.name || m.model,
       contextWindow: Number(m.context_window || 128000),
       enabled: true,
      })),
     },
     _inheritModelId: keyDonor?.id || '',
     _existingServerModels: grp.models,
     _syncServer: true,
    };
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = '查找中…';
    try {
     const res = await fetchProviderAvailableModels({
      providerId: draft.id,
      protocol: draft.protocol,
      baseUrl: draft.baseUrl,
      apiKey: '',
      isOnDevice: draft.isOnDevice,
      onDevicePort: draft.onDevicePort,
      inheritFromModelId: keyDonor?.id || '',
      hasServerSavedKey: Boolean(keyDonor),
     });
     openSelectModelsDialog({
      draft,
      fetchedList: res.models || [],
      warning: res.warning || '',
      onJumpManual: () => {
       const qBox = Array.from(box.querySelectorAll('[data-grp-quick-box]')).find((el) => el.dataset.grpQuickBox === grp.key);
       if (qBox) {
        animatePanelToggle(qBox, true);
        qBox.querySelector('[data-grp-q-mid]')?.focus();
       }
      },
     });
    } finally {
     btn.disabled = false;
     btn.textContent = orig;
    }
   };
  });

  box.querySelectorAll('[data-discover-direct-prov]').forEach((btn) => {
   btn.onclick = async () => {
    const pid = btn.dataset.discoverDirectProv;
    const prov = getDirectProvider(pid);
    if (!prov) return;
    const matchedSrv = !isMobView
     ? allServerGroups.find(
        (g) => g.presetId === prov.id || (prov.baseUrl && normBaseUrl(g.baseUrl) === normBaseUrl(prov.baseUrl))
       )
     : null;
    const keyDonor = matchedSrv?.models?.find((m) => m.has_key);
    const mergedModels = [...(prov.models || [])];
    for (const sm of matchedSrv?.models || []) {
     if (sm.model && !mergedModels.some((x) => String(x.id).toLowerCase() === String(sm.model).toLowerCase())) {
      mergedModels.push({ id: sm.model, name: sm.name || sm.model, contextWindow: Number(sm.context_window || 128000), enabled: true });
     }
    }
    const draft = {
     id: prov.id,
     isCustom: Boolean(prov.isCustom),
     name: prov.name || prov.id,
     protocol: prov.protocol || 'openai',
     baseUrl: prov.baseUrl || '',
     consoleUrl: prov.consoleUrl || '',
     docsUrl: prov.docsUrl || '',
     apiKey: undefined,
     isOnDevice: Boolean(prov.isOnDevice),
     onDevicePort: Number(prov.onDevicePort || 8080),
     retryPolicy: prov.retryPolicy || 'transient',
     planNote: prov.planNote || '',
     existing: { ...prov, models: mergedModels, has_key: Boolean(prov.has_key || keyDonor) },
     _inheritModelId: keyDonor?.id || '',
     _existingServerModels: matchedSrv?.models || [],
     _syncServer: !isMobView,
    };
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = '查找中…';
    try {
     const res = await fetchProviderAvailableModels({
      providerId: prov.id,
      protocol: prov.protocol,
      baseUrl: prov.baseUrl,
      apiKey: '',
      isOnDevice: prov.isOnDevice,
      onDevicePort: prov.onDevicePort,
      inheritFromModelId: keyDonor?.id || '',
      hasServerSavedKey: Boolean(keyDonor),
     });
     openSelectModelsDialog({
      draft,
      fetchedList: res.models || [],
      warning: res.warning || '',
      onJumpManual: () => openProviderSetupModal(prov.isCustom ? 'custom' : 'third_party', prov.id),
     });
    } finally {
     btn.disabled = false;
     btn.textContent = orig;
    }
   };
  });

  box.querySelector('#btnOpenThirdPartyModal')?.addEventListener('click', () => openProviderSetupModal('third_party'));
  box.querySelector('#btnOpenCustomApiModal')?.addEventListener('click', () => openProviderSetupModal('custom', '__new__'));
  box.querySelectorAll('[data-edit-direct-prov]').forEach((b) => {
   b.onclick = () => {
    const isC = b.dataset.editDirectCustom === '1';
    openProviderSetupModal(isC ? 'custom' : 'third_party', b.dataset.editDirectProv);
   };
  });
  box.querySelectorAll('[data-grp-add]').forEach((b) => {
   b.onclick = () => {
    const grp = allServerGroups.find((g) => g.key === b.dataset.grpAdd);
    if (!grp) return;
    if (grp.sourceKind === 'third_party' && grp.presetId) {
     openProviderSetupModal('third_party', grp.presetId, { targetScope: 'server', prefillGroup: grp });
    } else {
     const matchedCustom = customProviders.find((cp) => normBaseUrl(cp.baseUrl) === normBaseUrl(grp.baseUrl));
     openProviderSetupModal('custom', matchedCustom?.id || '__new__', { targetScope: 'server', prefillGroup: grp });
    }
   };
  });

  // 「+ 添加服务端模型」直接弹出顶部带「第三方模型提供商 / 自定义模型 API」双切换的统一配置窗
  box.querySelector('#btnAddModel')?.addEventListener('click', () => openProviderSetupModal('third_party', null, { targetScope: 'server' }));
  enhanceSelects(box);
 }

}

export function attachStudioModelsPanel(proto) {
 composeControllerMethods(proto, _StudioModelsPanel, 'StudioModelsPanel');
}
