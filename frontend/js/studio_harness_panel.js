/* 工坊子模块：Harness 扩展与知识库面板（插件 / 工具试运行 / 技能 / 人格 / 模板 / 钩子 / 上下文护栏 / 记忆实验室 / 知识库 RAG） */
import { api, isDesktopConnected, isMobileUnconfigured } from './api.js?v=84';
import { formatApiError, getUiLang, t } from './i18n.js?v=84';
import { esc, toast, openModal, enhanceSelects, attachFluidSegSlider, animateTabStageSwap, composeControllerMethods, renderLoadingInlineHTML } from './ui.js?v=84';
import { renderMarkdown } from './markdown.js?v=84';
import { MEM_PLAIN_LABELS } from './chat_view.js?v=84';
import {
 loadLocalLearnRules,
 saveLocalLearnRules,
 loadLocalSkillsOffline,
 saveLocalSkillsOffline,
 loadLocalPersonasOffline,
 saveLocalPersonasOffline,
 nativeStorageGet,
 nativeStorageSet,
} from './mobile_direct_llm.js?v=84';
import {
 hydrateSyncedBundleToMemory,
 getLocalSyncedNotes,
 runFullSync,
 createLocalKbOffline,
 addLocalKbDocOffline,
 deleteLocalKbOffline,
 deleteLocalKbDocOffline,
 searchLocalKbOffline,
} from './sync_manager.js?v=84';
import { ICONS } from './icons.js?v=84';

class _StudioHarnessPanel {
 /* ==================== 2. 三层扩展工坊（零代码学习包 / 自然语言小工具提案 / 开发者插件） ==================== */
 _loadZeroCodePacks() {
  const DEFAULTS = [
   {
    id: 'pack-embedded-reg',
    name: '嵌入式寄存器与外设速查包',
    version: '1.0.0',
    desc: '讲硬件外设时自动按位宽表格说明关键寄存器，并附带 2 张复习卡草稿。',
    enabled: false,
    rules: [{ category: '代码规范', text: '讲解 MCU 外设时先用精简表格标出核心寄存器与关键位域，再给最小 C 初始化代码' }],
    cards: [{ front: 'STM32 中断优先级中，抢占优先级与子优先级的区别是什么？', back: '抢占优先级高的中断可打断低抢占优先级正在执行的中断；两者相同时由子优先级决定排队先后，不互相嵌套。' }],
   },
   {
    id: 'pack-math-proof',
    name: '数学定理直觉与反例包',
    version: '1.0.0',
    desc: '先用几何或数值直觉解释定理条件，再举一个去掉条件就失效的反例。',
    enabled: false,
    rules: [{ category: '切入顺序', text: '讲数学定理前先给直观例子，并指出去掉关键假设条件时的典型反例' }],
    cards: [{ front: '为什么罗尔定理需要闭区间连续、开区间可导且端点函数值相等？', back: '缺连续或可导可能出现断点/尖点导致导数不存在；缺端点相等则退化为拉格朗日中值定理。' }],
   },
   {
    id: 'pack-feynman-drill',
    name: '费曼口语自测追问包',
    version: '1.0.0',
    desc: '每次我复述完知识点后，先列讲清楚的地方与遗漏点，讲错处只给引导追问不直接给答案。',
    enabled: false,
    rules: [{ category: '互动方式', text: '当我用自己的话复述知识点后，分三栏反馈（已讲清、遗漏点、需纠正处），讲错处通过追问引导我自行发现' }],
    cards: [],
   },
  ];
  try {
   const raw = nativeStorageGet('kw_zero_code_packs_v1');
   if (raw) {
    const arr = JSON.parse(raw);
    if (Array.isArray(arr) && arr.length) return arr;
   }
  } catch {}
  return DEFAULTS;
 }

 _saveZeroCodePacks(packs) {
  nativeStorageSet('kw_zero_code_packs_v1', JSON.stringify(packs || []));
 }

 _loadNlTools() {
  try {
   const raw = nativeStorageGet('kw_nl_minitools_v1');
   const arr = raw ? JSON.parse(raw) : [];
   return Array.isArray(arr) ? arr : [];
  } catch {
   return [];
  }
 }

 _saveNlTools(list) {
  nativeStorageSet('kw_nl_minitools_v1', JSON.stringify(list || []));
 }

 async renderPlugins(outerBox) {
  let plugins = await api.get('/api/harness/plugins').catch(() => []);
  let packs = this._loadZeroCodePacks();
  let nlTools = this._loadNlTools();
  let activeTier = this._pluginTier || 'tier1';
  const TIER_ORDER = ['tier1', 'tier2', 'tier3'];

  const getPluginSvg = (p) => {
   const id = String(p.id || '').toLowerCase();
   const sym = String(p.symbol || '');
   if (id.includes('logic-dag') || sym === '⑂') return ICONS.pluginLogicDag;
   if (id.includes('obsidian') || sym === '⊞') return ICONS.pluginVault;
   if (id.includes('euler') || sym === '∮') return ICONS.pluginEuler;
   if (id.includes('prism') || id.includes('cross') || sym === '⊗') return ICONS.pluginPrism;
   if (id.includes('anki') || id.includes('fsrs') || sym === '⧖') return ICONS.pluginFlash;
   if (id.includes('feynman') || id.includes('mirror') || sym === '⇄') return ICONS.pluginMirror;
   if (id.includes('axiom') || id.includes('guard') || sym === '⊢') return ICONS.pluginAxiom;
   return ICONS.pluginDefault;
  };

  const humanPermTags = (p) => {
   const tags = [];
   const tools = p.manifest?.tools || [];
   const cmds = p.manifest?.commands || [];
   if (p.manifest?.ui_mount) tags.push('画布视图');
   if (cmds.length) tags.push(`指令 ${cmds.length}`);
   if (tools.some((t) => t.kind === 'sympy' || t.kind === 'python')) tags.push('本地计算');
   else if (tools.length) tags.push('只读资料');
   if (!tags.length) tags.push('纯提示词');
   return tags;
  };

  const isMobileReadyPlugin = (p) => {
   const tools = p.manifest?.tools || [];
   return !tools.some((t) => ['sympy', 'python', 'shell', 'compiler'].includes(String(t.kind || '').toLowerCase()));
  };

  outerBox.innerHTML = `
   <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:10px">
    <b style="font-size:15px">能力拓展</b>
    <div class="seg" id="pluginTierSeg">
     <button type="button" data-tier="tier1" class="${activeTier === 'tier1' ? 'on' : ''}">学习包 <span class="mono" id="plCntTier1">${packs.length}</span></button>
     <button type="button" data-tier="tier2" class="${activeTier === 'tier2' ? 'on' : ''}">小工具 <span class="mono" id="plCntTier2">${nlTools.length}</span></button>
     <button type="button" data-tier="tier3" class="${activeTier === 'tier3' ? 'on' : ''}">插件 <span class="mono" id="plCntTier3">${plugins.length}</span></button>
    </div>
   </div>
   <div id="pluginTierStage"></div>
  `;

  const tierSeg = outerBox.querySelector('#pluginTierSeg');
  if (tierSeg) {
   attachFluidSegSlider(tierSeg, { itemSelector: 'button', activeClass: 'on' });
  }

  const renderTierContent = (dir = 0) => {
   const stage = outerBox.querySelector('#pluginTierStage');
   if (!stage) return;
   const c1 = outerBox.querySelector('#plCntTier1');
   const c2 = outerBox.querySelector('#plCntTier2');
   const c3 = outerBox.querySelector('#plCntTier3');
   if (c1) c1.textContent = String(packs.length);
   if (c2) c2.textContent = String(nlTools.length);
   if (c3) c3.textContent = String(plugins.length);

   stage.innerHTML =
    activeTier === 'tier1'
     ? `<div class="row-between" style="margin-bottom:12px;flex-wrap:wrap;gap:8px">
         <span class="tiny" style="color:var(--ink-2)">一键启用配套讲解规则与复习卡草稿</span>
         <div style="display:flex;gap:6px;flex-wrap:wrap">
          <input type="file" id="kwPackFileInp" accept=".json,.kwpack.json" style="display:none">
          <button type="button" class="btn sm primary" id="btnImportKwPack">${ICONS.plus}<span>导入学习包</span></button>
         </div>
        </div>
        <div class="grid-2 plugin-grid">
         ${packs
          .map(
           (pk) => `<div class="card plugin-card">
            <div class="plugin-head">
             <div style="min-width:0">
              <div class="plugin-title-line">
               <b>${esc(pk.name)}</b>
               <span class="chip ok">通用</span>
              </div>
              <div class="tiny" style="margin-top:3px">规则 ${(pk.rules || []).length} 条 · 复习卡 ${(pk.cards || []).length} 张</div>
             </div>
             <label class="switch">
              <input type="checkbox" data-toggle-pack="${esc(pk.id)}" ${pk.enabled ? 'checked' : ''}>
              <span class="track"></span>
             </label>
            </div>
            <p class="muted" style="font-size:13px;line-height:1.6;margin:0">${esc(pk.desc || '')}</p>
            <div class="plugin-foot">
             <span class="chip">提示词与草稿卡</span>
             <div style="margin-left:auto;display:flex;gap:4px">
              ${(pk.cards || []).length ? `<button type="button" class="btn sm ghost" data-pack-drafts="${esc(pk.id)}">存入草稿箱</button>` : ''}
              <button type="button" class="btn sm ghost" data-export-pack="${esc(pk.id)}">导出</button>
             </div>
            </div>
           </div>`
          )
          .join('')}
        </div>`
     : activeTier === 'tier2'
     ? `<div class="card" style="margin-bottom:14px;padding:13px 15px;display:grid;gap:10px">
         <div class="row-between" style="flex-wrap:wrap;gap:6px">
          <b>自定义对话小工具</b>
          <span class="tiny" style="color:var(--ink-3)">静态校验通过后生效</span>
         </div>
         <div style="display:flex;gap:8px;flex-wrap:wrap">
          <input class="input" id="nlToolIdeaInp" placeholder="描述需要的小工具功能…" style="flex:1;min-width:200px">
          <button type="button" class="btn primary" id="btnProposeNlTool">生成提案</button>
         </div>
         <div id="nlProposalHost"></div>
        </div>
        <div class="grid-2 plugin-grid">
         ${
          nlTools.length
           ? nlTools
             .map(
              (nt) => `<div class="card plugin-card">
               <div class="plugin-head">
                <div style="min-width:0">
                 <div class="plugin-title-line">
                  <b>${esc(nt.name)}</b>
                  <span class="chip accent mono">v${esc(nt.version || '1.0')}</span>
                 </div>
                 <div class="tiny" style="margin-top:3px">${esc(nt.mount_point || '对话快捷指令')}</div>
                </div>
                <label class="switch">
                 <input type="checkbox" data-toggle-nlt="${esc(nt.id)}" ${nt.enabled ? 'checked' : ''}>
                 <span class="track"></span>
                </label>
               </div>
               <p class="muted" style="font-size:13px;line-height:1.6;margin:0">${esc(nt.summary || '')}</p>
               <div class="plugin-foot">
                <button type="button" class="btn sm ghost" data-lint-nlt="${esc(nt.id)}">校验</button>
                ${nt.prev_version ? `<button type="button" class="btn sm ghost" data-rollback-nlt="${esc(nt.id)}">回滚</button>` : ''}
                <button type="button" class="btn sm ghost danger" style="margin-left:auto" data-del-nlt="${esc(nt.id)}">卸载</button>
               </div>
              </div>`
             )
             .join('')
           : `<div class="empty-state" style="grid-column:1/-1;padding:22px">暂无已启用的自定义小工具</div>`
         }
        </div>`
     : `<div class="row-between" style="margin-bottom:12px;flex-wrap:wrap;gap:8px">
         <span class="tiny" style="color:var(--ink-2)">管理工作台内置与自定义扩展</span>
         <button type="button" class="btn sm primary" id="btnInstallPlugin">${ICONS.plus}<span>安装插件</span></button>
        </div>
        <div class="grid-2 plugin-grid">
         ${plugins
          .map((p) => {
           const cmdCount = (p.manifest?.commands || []).length;
           const toolCount = (p.manifest?.tools || []).length;
           const mobReady = isMobileReadyPlugin(p);
           const perms = humanPermTags(p);
           const cleanDesc = String(p.description || '')
            .replace(/\/[a-zA-Z0-9_\u4e00-\u9fa5-]+/g, '')
            .replace(/[\[\]【】「」『』〔〕·`*]+/g, ' ')
            .replace(/\s{2,}/g, ' ')
            .trim();
           return `<div class="card plugin-card">
            <div class="plugin-head">
             <div class="plugin-meta">
              <span class="plugin-ico-box">${getPluginSvg(p)}</span>
              <div style="min-width:0">
               <div class="plugin-title-line">
                <b>${esc(p.name)}</b>
                <span class="tiny mono">v${esc(p.version)}</span>
               </div>
               <div class="tiny" style="margin-top:2px">${p.builtin ? '内置核心' : '自定义'}</div>
              </div>
             </div>
             <label class="switch">
              <input type="checkbox" data-toggle-pl="${esc(p.id)}" ${p.enabled ? 'checked' : ''}>
              <span class="track"></span>
             </label>
            </div>
            <p class="muted" style="font-size:13px;line-height:1.6;margin:0">${esc(cleanDesc)}</p>
            <div style="display:flex;gap:5px;flex-wrap:wrap">
             <span class="chip ${mobReady ? 'ok' : 'warn'}">${mobReady ? '双端通用' : '桌面端'}</span>
             ${perms.map((pm) => `<span class="chip">${esc(pm)}</span>`).join('')}
            </div>
            <div class="plugin-foot">
             ${cmdCount ? `<span class="chip accent">指令 ${cmdCount}</span>` : ''}
             ${toolCount ? `<span class="chip">工具 ${toolCount}</span>` : ''}
             ${p.manifest?.ui_mount === 'chat_logic_dag' ? `<button type="button" class="btn sm" data-open-pl-ui="${esc(p.id)}">打开画布</button>` : ''}
             <div style="margin-left:auto;display:flex;gap:4px">
              ${p.manifest?.settings_schema?.length ? `<button type="button" class="btn sm ghost" data-cfg-pl="${esc(p.id)}">配置</button>` : ''}
              <button type="button" class="btn sm ghost" data-export-pl="${esc(p.id)}">清单</button>
              ${!p.builtin ? `<button type="button" class="btn sm ghost danger" data-del-pl="${esc(p.id)}">卸载</button>` : ''}
             </div>
            </div>
           </div>`;
          })
          .join('')}
        </div>`;

   bindTierEvents(stage);
   if (dir !== 0) animateTabStageSwap(stage, dir);
  };

  tierSeg?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-tier]');
   if (!b || b.dataset.tier === activeTier) return;
   const prevIdx = TIER_ORDER.indexOf(activeTier);
   const nextIdx = TIER_ORDER.indexOf(b.dataset.tier);
   activeTier = b.dataset.tier;
   this._pluginTier = activeTier;
   tierSeg.querySelectorAll('[data-tier]').forEach((x) => x.classList.toggle('on', x === b));
   tierSeg._kwSyncGlide?.(true);
   renderTierContent(nextIdx > prevIdx ? 1 : -1);
  });

  const bindTierEvents = (box) => {

  // 第一层：零代码学习包事件
  const packInp = box.querySelector('#kwPackFileInp');
  box.querySelector('#btnImportKwPack')?.addEventListener('click', () => packInp?.click());
  packInp?.addEventListener('change', async () => {
   const f = packInp.files?.[0];
   if (!f) return;
   try {
    const parsed = JSON.parse(await f.text());
    if (!parsed?.name) throw new Error('缺少学习包名称字段 name');
    // 严格剥离任何意外携带的敏感密钥字段
    delete parsed.api_key;
    delete parsed.secret;
    delete parsed.token;
    const item = {
     id: parsed.id || `pack_${Date.now().toString(36)}`,
     name: String(parsed.name).slice(0, 48),
     version: String(parsed.version || '1.0.0'),
     desc: String(parsed.desc || parsed.description || '自定义导入学习包'),
     enabled: true,
     rules: Array.isArray(parsed.rules) ? parsed.rules : [],
     cards: Array.isArray(parsed.cards) ? parsed.cards : [],
    };
    packs = [item, ...packs.filter((x) => x.id !== item.id)];
    this._saveZeroCodePacks(packs);
    toast(`已导入学习包 ${item.name}`, '✓');
    renderTierContent(0);
   } catch (err) {
    toast(`导入失败：${err.message}`, '✕');
   }
   packInp.value = '';
  });

  box.querySelectorAll('[data-toggle-pack]').forEach((cb) => {
   cb.onchange = () => {
    const pid = cb.dataset.togglePack;
    const pk = packs.find((x) => x.id === pid);
    if (!pk) return;
    pk.enabled = cb.checked;
    this._saveZeroCodePacks(packs);
    // 同步注入或停用对应本地讲解规则（完全离线可用）
    let rules = loadLocalLearnRules();
    if (pk.enabled) {
     (pk.rules || []).forEach((r, idx) => {
      const rid = `pack_${pk.id}_${idx}`;
      const hit = rules.find((x) => x.id === rid);
      if (hit) hit.enabled = true;
      else rules.push({ id: rid, category: r.category || '学习包', text: r.text, enabled: true });
     });
    } else {
     rules = rules.map((x) => (String(x.id || '').startsWith(`pack_${pk.id}_`) ? { ...x, enabled: false } : x));
    }
    saveLocalLearnRules(rules);
    toast(
     this._isMobileTarget()
      ? pk.enabled
        ? `已开启学习包 ${pk.name}`
        : `已关闭学习包 ${pk.name}`
      : pk.enabled
        ? `已开启学习包 ${pk.name}`
        : `已关闭学习包 ${pk.name}`,
     '✓'
    );
   };
  });

  box.querySelectorAll('[data-pack-drafts]').forEach((btn) => {
   btn.onclick = async () => {
    const pk = packs.find((x) => x.id === btn.dataset.packDrafts);
    if (!pk?.cards?.length) return;
    const items = pk.cards.map((c) => ({
     kind: 'card',
     title: String(c.front || pk.name).slice(0, 60),
     payload: { front: c.front, back: c.back || '' },
     source_type: 'pack',
     source_ref: pk.name,
    }));
    try {
     await api.post('/api/learn/drafts', { items });
    } catch {
     try {
      const prev = JSON.parse(localStorage.getItem('kw_study_drafts_v1') || '[]');
      items.forEach((it, i) => prev.unshift({ id: `ldr_${Date.now().toString(36)}_${i}`, status: 'pending', created: new Date().toISOString(), ...it }));
      localStorage.setItem('kw_study_drafts_v1', JSON.stringify(prev));
     } catch {}
    }
    toast(`已将 ${items.length} 张配套卡送入待确认草稿箱`, '✓');
   };
  });

  box.querySelectorAll('[data-export-pack]').forEach((btn) => {
   btn.onclick = () => {
    const pk = packs.find((x) => x.id === btn.dataset.exportPack);
    if (!pk) return;
    const clean = { format: 'knowweave-pack-v1', id: pk.id, name: pk.name, version: pk.version, desc: pk.desc, rules: pk.rules || [], cards: pk.cards || [] };
    const blob = new Blob([JSON.stringify(clean, null, 2)], { type: 'application/json;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${pk.id}.kwpack.json`;
    a.click();
    toast('已导出 .kwpack.json 零代码学习包（不含任何密钥）', '✓');
   };
  });

  const runStaticRuleCheck = async (item) => {
   const ruleText = String(item?.rule_text || '').trim();
   try {
    if (!isMobileUnconfigured()) {
     return await api.post('/api/harness/plugins/validate', { name: item?.name || '', rule_text: ruleText });
    }
   } catch {}
   const issues = [];
   if (ruleText.length < 4) issues.push('规则内容过短');
   if (ruleText.length > 600) issues.push('规则内容超过 600 字上限');
   if (/api[_-]?key|password|token|secret|private[_-]?key/i.test(ruleText)) issues.push('包含敏感凭据关键词');
   if (/https?:\/\//i.test(ruleText)) issues.push('包含外部 http/https 链接');
   const ok = issues.length === 0;
   return {
    ok,
    sandbox_available: false,
    check_mode: 'static_lint_only',
    issues,
    notice: ok
     ? '仅执行规则静态校验（独立运行时沙箱尚未实装）：未发现外链或敏感词。'
     : `静态校验未通过（未实装独立运行时沙箱）：${issues.join('；')}`,
   };
  };

  // 第二层：自然语言小工具提案流（权限清单 -> 规则静态检查 -> 批准安装 -> 版本回滚）
  box.querySelector('#btnProposeNlTool')?.addEventListener('click', () => {
   const idea = (box.querySelector('#nlToolIdeaInp')?.value || '').trim();
   if (!idea) {
    toast('请先用自然语言描述想要的小工具功能', '△');
    return;
   }
   const shortName = idea.replace(/[，。；：,\s]+/g, '').slice(0, 12) + '助手';
   const proposal = {
    id: `nlt_${Date.now().toString(36)}`,
    name: shortName,
    version: '1.0',
    mount_point: '对话提示词规则与快捷模板',
    permissions: ['仅读取当前对话输入', '写入本机规则配置（无网络外发、不访问任何密钥）'],
    summary: idea,
    rule_text: `当用户提出 ${idea} 时，请按清晰分步结构直接输出可验证结果与关键边界说明。`,
    enabled: true,
    static_check_ok: false,
   };
   const host = box.querySelector('#nlProposalHost');
   if (!host) return;
   host.innerHTML = `
    <div class="card" style="padding:12px 14px;border-color:var(--accent);background:var(--bg-subtle);display:grid;gap:8px">
     <div class="row-between" style="flex-wrap:wrap;gap:6px">
      <b>工具提案预览：${esc(proposal.name)}</b>
      <span class="chip accent">待静态检查与批准</span>
     </div>
     <div class="tiny"><b>挂载入口：</b>${esc(proposal.mount_point)}</div>
     <div class="tiny"><b>人话权限说明：</b>${proposal.permissions.map((x) => esc(x)).join(' · ')}</div>
     <div class="tiny"><b>生成行为规则：</b>${esc(proposal.rule_text)}</div>
     <div id="nlStaticCheckResult" class="tiny" style="color:var(--ok);display:none"></div>
     <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button type="button" class="btn sm" id="btnPropStaticCheck">1. 规则静态检查</button>
      <button type="button" class="btn sm primary" id="btnPropApprove">2. 批准安装并启用</button>
      <button type="button" class="btn sm ghost" id="btnPropCancel">取消</button>
     </div>
    </div>`;
   host.querySelector('#btnPropStaticCheck').onclick = async () => {
    const out = host.querySelector('#nlStaticCheckResult');
    const res = await runStaticRuleCheck(proposal);
    proposal.static_check_ok = Boolean(res.ok);
    if (out) {
     out.style.display = 'block';
     out.style.color = res.ok ? 'var(--ok)' : 'var(--warn)';
     out.textContent = res.ok
      ? `${res.notice}`
      : `${res.notice}${(res.issues || []).length ? `（${res.issues.join('；')}）` : ''}`;
    }
   };
   host.querySelector('#btnPropCancel').onclick = () => { host.innerHTML = ''; };
   host.querySelector('#btnPropApprove').onclick = async () => {
    const checkRes = await runStaticRuleCheck(proposal);
    proposal.static_check_ok = Boolean(checkRes.ok);
    const out = host.querySelector('#nlStaticCheckResult');
    if (!checkRes.ok) {
     if (out) {
      out.style.display = 'block';
      out.style.color = 'var(--warn)';
      out.textContent = `△ ${checkRes.notice}${(checkRes.issues || []).length ? `（${checkRes.issues.join('；')}）` : ''}`;
     }
     toast(`静态检查未通过，已拦截安装：${(checkRes.issues || []).join('；')}`, '△', 4000);
     return;
    }
    const existing = nlTools.find((x) => x.name === proposal.name);
    if (existing) {
     proposal.prev_version = { ...existing, prev_version: null };
     proposal.version = `${(Number(existing.version || 1) + 0.1).toFixed(1)}`;
    }
    try {
     if (!isMobileUnconfigured()) {
      const kws = idea
       .split(/[\s,，。、；;：:/]+/)
       .map((w) => w.trim())
       .filter((w) => w.length >= 2)
       .slice(0, 6);
      const trigList = kws.length ? kws : [proposal.name];
      await api.post('/api/harness/skills', {
       id: proposal.id,
       name: proposal.name,
       description: proposal.summary.slice(0, 120),
       trigger: trigList.join('|'),
       trigger_keywords: trigList,
       instructions: proposal.rule_text,
       enabled: true,
      });
      proposal.synced_backend = true;
     }
    } catch {}
    nlTools = [proposal, ...nlTools.filter((x) => x.name !== proposal.name)];
    this._saveNlTools(nlTools);
    const rules = loadLocalLearnRules().filter((r) => r.id !== proposal.id);
    rules.push({ id: proposal.id, category: '小工具', text: proposal.rule_text, enabled: true });
    saveLocalLearnRules(rules);
    toast(
     proposal.synced_backend
      ? `已启用小工具：${proposal.name} v${proposal.version}`
      : `已保存小工具：${proposal.name} v${proposal.version}`,
     '✓'
    );
    renderTierContent(0);
   };
  });

  box.querySelectorAll('[data-toggle-nlt]').forEach((cb) => {
   cb.onchange = () => {
    const id = cb.dataset.toggleNlt;
    const item = nlTools.find((x) => x.id === id);
    if (!item) return;
    item.enabled = cb.checked;
    this._saveNlTools(nlTools);
    const rules = loadLocalLearnRules().map((r) => (r.id === id ? { ...r, enabled: item.enabled } : r));
    saveLocalLearnRules(rules);
    toast(item.enabled ? `已开启 ${item.name}` : `已关闭 ${item.name}`, '✓');
   };
  });
  box.querySelectorAll('[data-lint-nlt]').forEach((b) => {
   b.onclick = async () => {
    const item = nlTools.find((x) => x.id === b.dataset.lintNlt);
    if (!item) return;
    const res = await runStaticRuleCheck(item);
    toast(
     res.ok
      ? `校验通过：${item.name}`
      : `校验未通过：${(res.issues || []).join('；') || res.notice}`,
     res.ok ? '✓' : '△',
     3600
    );
   };
  });
  box.querySelectorAll('[data-rollback-nlt]').forEach((b) => {
   b.onclick = async () => {
    const id = b.dataset.rollbackNlt;
    const idx = nlTools.findIndex((x) => x.id === id);
    if (idx < 0 || !nlTools[idx].prev_version) return;
    nlTools[idx] = { ...nlTools[idx].prev_version };
    this._saveNlTools(nlTools);
    toast(`已回滚至 v${nlTools[idx].version}`, '↶');
    renderTierContent(0);
   };
  });
  box.querySelectorAll('[data-del-nlt]').forEach((b) => {
   b.onclick = async () => {
    const id = b.dataset.delNlt;
    nlTools = nlTools.filter((x) => x.id !== id);
    this._saveNlTools(nlTools);
    saveLocalLearnRules(loadLocalLearnRules().filter((r) => r.id !== id));
    toast('已卸载该小工具', '×');
    renderTierContent(0);
   };
  });

  // 第三层：开发者插件事件
  box.querySelectorAll('[data-toggle-pl]').forEach((cb) => {
   cb.onchange = async () => {
    await api.put(`/api/harness/plugins/${cb.dataset.togglePl}/toggle`, { enabled: cb.checked });
    await this.app.chat.refreshMeta();
    this.app.chat.render?.();
    toast(cb.checked ? '插件已启用，其界面、命令与工具已注入工作台' : '插件已停用', '⊕');
   };
  });

  box.querySelectorAll('[data-open-pl-ui]').forEach((btn) => {
   btn.onclick = async () => {
    this.app.chat.inspectorOpen = true;
    this.app.chat.inspectorTab = 'logic';
    await this.app.chat.setHomeMode('chat');
    await this.app.switchView('chat', null, null, { fast: true });
   };
  });

  box.querySelectorAll('[data-cfg-pl]').forEach((btn) => {
   btn.onclick = () => {
    const p = plugins.find((x) => x.id === btn.dataset.cfgPl);
    if (!p) return;
    const schema = p.manifest?.settings_schema || [];
    const curCfg = p.config || {};
    openModal({
     title: `插件配置 · ${esc(p.name)}`,
     width: 520,
     bodyHTML: `<div style="display:grid;gap:12px">
      ${schema
       .map((item) =>
        item.type === 'boolean'
         ? `<label class="row-between card" style="padding:10px 12px;cursor:pointer">
             <span style="font-size:13px">${esc(item.label)}</span>
             <input type="checkbox" data-pl-cfg-key="${esc(item.key)}" data-pl-cfg-type="boolean" ${
              (curCfg[item.key] ?? item.default) ? 'checked' : ''
             }>
            </label>`
         : `<div>
             <div class="tiny" style="margin-bottom:4px">${esc(item.label)}</div>
             <input class="input" type="${item.type === 'number' ? 'number' : 'text'}" data-pl-cfg-key="${esc(
              item.key
             )}" data-pl-cfg-type="${esc(item.type || 'string')}" value="${esc(curCfg[item.key] ?? item.default ?? '')}">
            </div>`
       )
       .join('')}
     </div>`,
     footHTML: `<button type="button" class="btn primary" id="btnSavePlCfg">保存插件配置</button>`,
     onMount: (mRoot, close) => {
      mRoot.querySelector('#btnSavePlCfg').onclick = async () => {
       const nextCfg = { ...curCfg };
       mRoot.querySelectorAll('[data-pl-cfg-key]').forEach((inp) => {
        const k = inp.dataset.plCfgKey;
        const tp = inp.dataset.plCfgType;
        nextCfg[k] = tp === 'boolean' ? inp.checked : tp === 'number' ? Number(inp.value) : inp.value;
       });
       await api.put(`/api/harness/plugins/${p.id}`, { config: nextCfg });
       await this.app.chat.refreshMeta();
       close();
       toast('插件配置已保存', '✓');
       plugins = await api.get('/api/harness/plugins').catch(() => plugins);
       renderTierContent(0);
      };
     },
    });
   };
  });

  box.querySelectorAll('[data-export-pl]').forEach((btn) => {
   btn.onclick = async () => {
    const p = await api.get(`/api/harness/plugins/${btn.dataset.exportPl}/export`);
    openModal({
     title: `插件清单 · ${esc(p.name)}`,
     width: 620,
     bodyHTML: `<pre class="textarea mono" style="max-height:420px;overflow:auto;font-size:12px">${esc(JSON.stringify(p, null, 2))}</pre>`,
    });
   };
  });

  box.querySelectorAll('[data-del-pl]').forEach((btn) => {
   btn.onclick = async () => {
    await api.del(`/api/harness/plugins/${btn.dataset.delPl}`);
    await this.app.chat.refreshMeta();
    toast('已卸载自定义插件', '✕');
    plugins = await api.get('/api/harness/plugins').catch(() => []);
    renderTierContent(0);
   };
  });

  box.querySelector('#btnInstallPlugin')?.addEventListener('click', () => {
   const sample = {
    id: 'matrix-eigen-pack',
    name: '线性代数谱分解包',
    symbol: '⊗',
    version: '1.0.0',
    description: '提供特征值分解斜杠命令与行列式快速符号求值工具',
    manifest: {
     commands: [{ command: '/谱分解', template: '请从几何变换主轴角度讲解{input}的特征值与正交谱分解。' }],
     tools: [
      {
       name: 'sympy_det',
       description: '用 SymPy 计算 2x2 矩阵 a*d - b*c 行列式或代数化简',
       kind: 'sympy',
       parameters: { type: 'object', properties: { expr: { type: 'string' } }, required: ['expr'] },
       definition: { expression: 'simplify({expr})' },
      },
     ],
    },
   };
   openModal({
    title: '安装开发者插件',
    width: 640,
    bodyHTML: `<textarea class="textarea mono" id="newPluginJson" rows="13" style="font-size:12px">${esc(JSON.stringify(sample, null, 2))}</textarea>`,
    footHTML: `<button type="button" class="btn primary" id="confirmInstallPl">安装并启用</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#confirmInstallPl').onclick = async () => {
      try {
       const data = JSON.parse(mRoot.querySelector('#newPluginJson').value);
       const valRes = await api.post('/api/harness/plugins/validate', data).catch(() => null);
       if (valRes && !valRes.ok) {
        toast(`清单校验未通过：${(valRes.issues || []).join('；') || valRes.notice}`, '△', 4200);
        return;
       }
       await api.post('/api/harness/plugins', data);
       await this.app.chat.refreshMeta();
       close();
       toast(`插件 ${data.name} 已安装`, '✓');
       plugins = await api.get('/api/harness/plugins').catch(() => plugins);
       renderTierContent(0);
      } catch (e) {
       toast(`安装失败: ${e.message}`, '✕');
      }
     };
    },
   });
  });
  };

  renderTierContent(0);
 }

 /* ==================== 3. 工具注册表、权限策略、自定义工具与试运行 ==================== */
 async renderTools(box) {
  const [tools, mcpRes] = await Promise.all([
   api.get('/api/harness/tools').catch(() => []),
   api.get('/api/system/mcp-servers').catch(() => ({ servers: [] })),
  ]);
  const mcpServers = Array.isArray(mcpRes?.servers) ? mcpRes.servers : [];
  const TOOL_CAT_ZH = {
   notes: '笔记',
   knowledge: '知识库',
   math: '数学验算',
   learn: '练习与题库',
   workspace: '代码练习区',
   harness: '按需调度',
   web: '联网搜索',
   mcp: 'MCP 外部工具',
   builtin: '内置工具',
   custom: '自定义工具',
   'plugin:knowledge-logic-dag': '逻辑链画布',
   'plugin:obsidian-bridge': '目录索引',
   'plugin:euler-math-lab': '符号数学',
   'plugin:cross-domain-prism': '跨科同构',
   'plugin:anki-fsrs-export': '闪卡导出',
  };
  const POL_ZH = { auto: '自动执行', ask: '每次询问', deny: '禁止' };
  const isMobTools = this._isMobileTarget();
  box.innerHTML = `
   <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:10px">
    <div>
     <h2 style="margin:0">辅助工具权限与试运行</h2>
     <div class="tiny" style="margin-top:4px">常用 10 项核心工具默认按严格参数运行，冷门工具与外部 MCP 工具按需解锁；只读检索支持自动并发提速。</div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
     <button type="button" class="btn" id="btnAddMcpServer">+ 接入 MCP 服务</button>
     <button type="button" class="btn primary" id="btnNewCustomTool">+ 新建自定义工具</button>
    </div>
   </div>

   <div class="card" style="padding:12px 14px;margin-bottom:14px">
    <div class="row-between" style="flex-wrap:wrap;gap:8px;margin-bottom:${mcpServers.length ? '10px' : '0'}">
     <div>
      <b style="font-size:13.5px">MCP 外部工具协议（Model Context Protocol）</b>
      <div class="tiny" style="margin-top:2px">${isMobTools ? '由已连接的电脑端代为连接外部 MCP 工具服务（如 Zotero、Anki、文档检索等）' : '支持接入标准 HTTP 或本地 Stdio MCP 服务；探测后的工具自动挂入按需发现池，不增加常驻开销'}</div>
     </div>
     <span class="chip">${mcpServers.length ? `已配 ${mcpServers.length} 个服务` : '未接入'}</span>
    </div>
    ${
     mcpServers.length
      ? `<div style="display:grid;gap:8px">${mcpServers
         .map(
          (s) => `<div class="row-between" style="padding:8px 10px;border:1px solid var(--line);border-radius:10px;flex-wrap:wrap;gap:8px">
          <div style="min-width:0">
           <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
            <b style="font-size:13px">${esc(s.name || s.id)}</b>
            <span class="chip">${esc(s.transport === 'stdio' ? '本地 Stdio' : 'HTTP')}</span>
            <span class="tiny">${s.tools_count ? `已发现 ${s.tools_count} 个工具` : '尚未探测'}</span>
           </div>
           <div class="tiny mono" style="margin-top:2px;color:var(--ink-3)">${esc(s.transport === 'stdio' ? [s.command, ...(s.args || [])].join(' ') : s.url)}</div>
           ${s.last_error ? `<div class="tiny" style="margin-top:2px;color:var(--err,#dc2626)">上次探测异常：${esc(s.last_error)}</div>` : ''}
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
           <button type="button" class="btn sm" data-probe-mcp="${esc(s.id)}">探测工具</button>
           <button type="button" class="btn sm ghost" data-toggle-mcp="${esc(s.id)}" data-enabled="${s.enabled ? '1' : '0'}">${s.enabled ? '已启用' : '已停用'}</button>
           <button type="button" class="btn sm ghost danger" data-del-mcp="${esc(s.id)}">移除</button>
          </div>
         </div>`
         )
         .join('')}</div>`
      : ''
    }
   </div>

   <div style="display:grid;gap:8px">
    ${tools
     .map(
      (t) => `<div class="card" style="padding:11px 14px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <b class="mono" style="font-size:13.5px">${esc(t.name)}</b>
        <span class="chip">${esc(TOOL_CAT_ZH[t.category] || TOOL_CAT_ZH[t.source] || t.category || '扩展工具')}</span>
        ${t.read_only ? '<span class="tiny" style="color:var(--ink-3)">只读可并发</span>' : ''}
       </div>
       <div style="display:flex;align-items:center;gap:6px">
        <div class="seg" data-pol-tool="${esc(t.name)}">
         <button type="button" data-p="auto" class="${t.policy === 'auto' ? 'on' : ''}">自动</button>
         <button type="button" data-p="ask" class="${t.policy === 'ask' ? 'on' : ''}">询问</button>
         <button type="button" data-p="deny" class="${t.policy === 'deny' ? 'on' : ''}">禁止</button>
        </div>
        <button type="button" class="btn sm" data-test-tool="${esc(t.name)}">试运行</button>
        ${!t.builtin && !String(t.source || '').startsWith('mcp:') ? `<button type="button" class="btn sm ghost danger" data-del-tool="${esc(t.name)}">删除</button>` : ''}
       </div>
      </div>
      <div class="muted" style="font-size:12.6px;margin-top:5px;line-height:1.5">${esc(String(t.description || '').replace(/[【】「」『』〔〕]/g, ''))}</div>
     </div>`
     )
     .join('')}
   </div>
  `;

  box.querySelector('#btnAddMcpServer')?.addEventListener('click', () => {
   openModal({
    title: '接入 MCP 外部工具服务器',
    width: 520,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <div>
       <div class="tiny" style="margin-bottom:4px">显示名称</div>
       <input class="input" id="mcpNameInp" placeholder="如 Zotero 文献库 或 Context7 文档">
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">传输方式</div>
       <div class="seg" id="mcpTransSeg">
        <button type="button" data-t="http" class="on">HTTP / Streamable</button>
        <button type="button" data-t="stdio">本地 Stdio 命令</button>
       </div>
      </div>
      <div id="mcpHttpRow">
       <div class="tiny" style="margin-bottom:4px">服务地址</div>
       <input class="input mono" id="mcpUrlInp" placeholder="如 http://127.0.0.1:8090/mcp">
      </div>
      <div id="mcpStdioRow" style="display:none">
       <div class="tiny" style="margin-bottom:4px">启动命令与参数</div>
       <input class="input mono" id="mcpCmdInp" placeholder="命令，如 npx 或 python" style="margin-bottom:6px">
       <input class="input mono" id="mcpArgsInp" placeholder="参数（空格分隔），如 -y @upstash/context7-mcp">
      </div>
     </div>
    `,
    footHTML: `<button type="button" class="btn primary" id="mcpSaveBtn">保存并探测</button>`,
    onMount: (mRoot, close) => {
     let trans = 'http';
     mRoot.querySelector('#mcpTransSeg')?.addEventListener('click', (e) => {
      const b = e.target.closest('[data-t]');
      if (!b) return;
      trans = b.dataset.t;
      mRoot.querySelectorAll('#mcpTransSeg button').forEach((x) => x.classList.toggle('on', x === b));
      mRoot.querySelector('#mcpHttpRow').style.display = trans === 'http' ? '' : 'none';
      mRoot.querySelector('#mcpStdioRow').style.display = trans === 'stdio' ? '' : 'none';
     });
     mRoot.querySelector('#mcpSaveBtn').onclick = async () => {
      const name = mRoot.querySelector('#mcpNameInp')?.value?.trim() || '';
      const payload = {
       name: name || 'MCP 服务',
       transport: trans,
       url: mRoot.querySelector('#mcpUrlInp')?.value?.trim() || '',
       command: mRoot.querySelector('#mcpCmdInp')?.value?.trim() || '',
       args: mRoot.querySelector('#mcpArgsInp')?.value?.trim() || '',
       enabled: true,
      };
      try {
       const saved = await api.post('/api/system/mcp-servers', payload);
       const sid = saved?.server?.id;
       close();
       if (sid) {
        const pr = await api.post(`/api/system/mcp-servers/${sid}/probe`, {});
        const lang = getUiLang();
        const isEn = lang === 'en';
        const prErr = formatApiError(pr, lang) || pr?.error || '';
        toast(
         pr?.ok
          ? isEn
            ? `MCP connected — discovered ${pr.tools_count} tool(s)`
            : `MCP 已接通，发现 ${pr.tools_count} 个工具`
          : isEn
            ? `Saved, but probe failed: ${prErr || 'Check endpoint'}`
            : `已保存，但探测失败：${prErr || '请检查地址'}`,
         pr?.ok ? '✓' : '△',
         3200
        );
       }
       await this.renderTools(box);
      } catch (err) {
       toast(err?.message || '保存 MCP 服务失败', '✕', 3000);
      }
     };
    },
   });
  });

  box.querySelectorAll('[data-probe-mcp]').forEach((btn) => {
   btn.onclick = async () => {
    btn.disabled = true;
    try {
     const pr = await api.post(`/api/system/mcp-servers/${btn.dataset.probeMcp}/probe`, {});
     const lang = getUiLang();
     const isEn = lang === 'en';
     const prErr = formatApiError(pr, lang) || pr?.error || '';
     toast(
      pr?.ok
       ? isEn
         ? `Probe succeeded — ${pr.tools_count} tool(s) (${pr.latency_ms}ms)`
         : `探测成功，发现 ${pr.tools_count} 个工具（${pr.latency_ms}ms）`
       : isEn
         ? `Probe failed: ${prErr || 'Unable to connect'}`
         : `探测失败：${prErr || '无法连接'}`,
      pr?.ok ? '✓' : '△',
      3000
     );
     await this.renderTools(box);
    } finally {
     btn.disabled = false;
    }
   };
  });

  box.querySelectorAll('[data-toggle-mcp]').forEach((btn) => {
   btn.onclick = async () => {
    const id = btn.dataset.toggleMcp;
    const srv = mcpServers.find((x) => x.id === id);
    if (!srv) return;
    await api.post('/api/system/mcp-servers', { ...srv, enabled: !srv.enabled });
    toast(!srv.enabled ? '已启用 MCP 服务' : '已停用 MCP 服务', '✓', 1800);
    await this.renderTools(box);
   };
  });

  box.querySelectorAll('[data-del-mcp]').forEach((btn) => {
   btn.onclick = async () => {
    await api.del(`/api/system/mcp-servers/${btn.dataset.delMcp}`);
    toast('已移除 MCP 服务', '✕', 1800);
    await this.renderTools(box);
   };
  });

  box.querySelectorAll('[data-pol-tool]').forEach((seg) => {
   attachFluidSegSlider(seg, { itemSelector: 'button', activeClass: 'on' });
   seg.onclick = async (e) => {
    const b = e.target.closest('[data-p]');
    if (!b) return;
    const name = seg.dataset.polTool;
    seg.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    seg._kwSyncGlide?.(true);
    await api.put(`/api/harness/tools/${name}`, { policy: b.dataset.p });
    toast(`${name} 权限已设为：${POL_ZH[b.dataset.p] || b.dataset.p}`, '✓');
   };
  });

  box.querySelectorAll('[data-del-tool]').forEach((btn) => {
   btn.onclick = async () => {
    await api.del(`/api/harness/tools/${btn.dataset.delTool}`);
    toast('已删除自定义工具', '✕');
    await this.renderTools(box);
   };
  });

  box.querySelectorAll('[data-test-tool]').forEach((btn) => {
   btn.onclick = () => {
    const t = tools.find((x) => x.name === btn.dataset.testTool);
    if (!t) return;
    const props = t.parameters?.properties || {};
    const sampleArgs = {};
    for (const [k, spec] of Object.entries(props)) {
     sampleArgs[k] = k === 'expression' ? 'integrate(sin(x)**2, (x, 0, pi))' : k === 'query' || k === 'name' || k === 'concept' ? '傅里叶级数' : spec.type === 'integer' ? 3 : '';
    }
    openModal({
     title: `▷ 工具试运行 · ${esc(t.name)}`,
     width: 600,
     bodyHTML: `
      <div class="tiny" style="margin-bottom:6px">输入参数 (JSON)</div>
      <textarea class="textarea mono" id="toolRunArgs" rows="5">${esc(JSON.stringify(sampleArgs, null, 2))}</textarea>
      <div class="tiny" style="margin:12px 0 6px">执行输出</div>
      <div class="card prose" id="toolRunOut" style="min-height:80px;font-size:13px;color:var(--ink-3)">待运行</div>
     `,
     footHTML: `<button type="button" class="btn primary" id="execToolNow">执行</button>`,
     onMount: (mRoot) => {
      mRoot.querySelector('#execToolNow').onclick = async () => {
       const outEl = mRoot.querySelector('#toolRunOut');
       try {
        const args = JSON.parse(mRoot.querySelector('#toolRunArgs').value || '{}');
        outEl.innerHTML = '运行中…';
        const res = await api.post(`/api/harness/tools/${t.name}/run`, { args });
        const rawOut = res.output || '';
        const formatted = rawOut.includes('$$') || rawOut.includes('\n') ? rawOut : `$$${rawOut.replace(/≈/g, '\\approx ')}$$`;
        outEl.innerHTML = `<div class="tiny mono" style="margin-bottom:6px">${res.ok ? '运行成功' : '运行异常'} · ${res.latency_ms} ms</div>` + renderMarkdown(formatted);
       } catch (err) {
        outEl.textContent = `错误: ${err.message}`;
       }
      };
     },
    });
   };
  });

  box.querySelector('#btnNewCustomTool').onclick = () => {
   openModal({
    title: '+ 新建声明式自定义工具',
    width: 580,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <input class="input mono" id="ctName" placeholder="英文工具标识">
      <input class="input" id="ctDesc" placeholder="工具用途说明">
      <select class="input" id="ctKind">
       <option value="sympy">SymPy 符号数学工具</option>
       <option value="http">HTTP 接口工具</option>
       <option value="template">文本模板工具</option>
      </select>
      <input class="input mono" id="ctExpr" value="diff({fn}, x)" placeholder="表达式 / URL / 模板（{参数名}）">
      <input class="input mono" id="ctParam" value="fn" placeholder="参数名（逗号分隔）">
     </div>
    `,
    footHTML: `<button type="button" class="btn primary" id="saveCtBtn">保存工具 →</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#saveCtBtn').onclick = async () => {
      const name = mRoot.querySelector('#ctName').value.trim();
      const kind = mRoot.querySelector('#ctKind').value;
      const expr = mRoot.querySelector('#ctExpr').value.trim();
      const pNames = mRoot.querySelector('#ctParam').value.split(',').map((s) => s.trim()).filter(Boolean);
      const properties = Object.fromEntries(pNames.map((p) => [p, { type: 'string' }]));
      const definition = kind === 'sympy' ? { expression: expr } : kind === 'http' ? { url: expr, method: 'GET' } : { template: expr };
      try {
       await api.post('/api/harness/tools', {
        name,
        description: mRoot.querySelector('#ctDesc').value.trim() || '自定义工具',
        kind,
        parameters: { type: 'object', properties, required: pNames },
        definition,
       });
       close();
       toast(`已创建自定义工具 ${name}`, '✓');
       await this.renderTools(box);
      } catch (e) {
       toast(e.message, '✕');
      }
     };
    },
   });
  };
 }

 /* ==================== 4. 技能工坊 Skills（含协议实验开关 + 实时触发测试器） ==================== */
 async renderSkills(box) {
  const [skillsRaw, protoInfo] = await Promise.all([
   api.get('/api/harness/skills').catch(() => []),
   api.get('/api/harness/protocols').catch(() => ({
    current: 'hybrid_bc',
    modes: [
     { id: 'hybrid_bc', label: '默认推荐（按需加载技能 + 严格参数工具）', short: '默认推荐 B+C', desc: '先只暴露精简技能目录，命中后再按需读取细则；常用工具收束为 10 项，冷门工具用时解锁。' },
     { id: 'baseline_a', label: '方案 A：基线对照（全量工具 + 关键词注入）', short: '方案 A 基线', desc: '暴露全量工具并用关键词直接把技能正文写进系统提示。' },
     { id: 'progressive_b', label: '方案 B：按需技能目录（渐进披露）', short: '方案 B 渐进', desc: '按需加载技能细则，常用工具保持精简，冷门工具延迟解锁。' },
     { id: 'strict_schema_c', label: '方案 C：严格参数工具优先', short: '方案 C 严格', desc: '极简路由提示搭配严格参数工具面，不预塞技能长文。' },
    ],
   })),
  ]);
  let skills = Array.isArray(skillsRaw) ? skillsRaw : [];
  if (!isDesktopConnected()) {
   const localList = loadLocalSkillsOffline() || [];
   const byId = new Map();
   for (const s of skills) if (s?.id) byId.set(String(s.id), s);
   for (const s of localList) if (s?.id) byId.set(String(s.id), { ...(byId.get(String(s.id)) || {}), ...s });
   skills = Array.from(byId.values());
  }
  const syncOfflineSkillPatch = (updater) => {
   if (isDesktopConnected()) return;
   const cur = loadLocalSkillsOffline() || [];
   const next = updater(Array.isArray(cur) ? cur.slice() : []);
   saveLocalSkillsOffline(next);
  };
  const SKILL_TOOL_ZH = {
   search_notes: '查笔记',
   read_note: '读笔记',
   search_kb: '查知识库',
   get_logic_dag: '读逻辑链',
   create_quiz: '生成练习',
   write_note_outline: '写提纲',
   calculate: '公式验算',
   verify_math: '公式验算',
   verify_code_snippet: '沙箱运行',
   load_skill: '加载技能',
   discover_extra_tools: '解锁扩展',
   audit_vault: '笔记库体检',
   curate_vault: '自动整理修复',
   manage_vault_folders: '管理目录',
  };
  const curProto = protoInfo?.current || 'hybrid_bc';
  const protoModes = Array.isArray(protoInfo?.modes) ? protoInfo.modes : [];
  const isEnLang = getUiLang() === 'en';
  box.innerHTML = `
   <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:10px">
    <div>
     <h2 style="margin:0">${this._isMobileTarget() ? 'AI 自动小技能' : '专项教学技能与挂载方式'}</h2>
     <div class="tiny" style="margin-top:4px">${
      this._isMobileTarget()
       ? '聊到引导思考、出题或写代码时按需帮忙；触发时输入框上方会出现可点掉的小标签。'
       : '技能只管怎么教，工具负责查资料与验算；聊到对应场景时按需激活，输入框上方会出现可取消的小标签。'
     }</div>
    </div>
    <button type="button" class="btn primary" id="btnNewSkill">+ 新建技能</button>
   </div>

   <details class="kw-set-fold kw-dev-lab-fold" id="kwProtocolDevLabFold" style="margin-bottom:14px">
    <summary>${isEnLang ? 'Developer Lab: Skill & Tool Mounting Protocol' : '开发者实验室：技能与工具挂载协议（A/B/C 工程模式）'}</summary>
    <div class="kw-dev-lab-body">
     <div class="card" style="padding:12px 14px" id="harnessProtocolCard">
      <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
       <b>技能与工具挂载模式</b>
       <span class="chip accent" id="curHarnessProtoChip">${esc((protoModes.find((m) => m.id === curProto) || {}).short || curProto)}</span>
      </div>
      <div class="grid-2" id="harnessProtocolGrid" style="gap:8px">
       ${protoModes
        .map(
         (pm) => `
        <button type="button" class="card ${pm.id === curProto ? 'is-proto-on' : ''}" data-set-proto="${esc(pm.id)}" title="${esc(pm.id)}" style="padding:9px 11px;text-align:left;cursor:pointer;border-color:${pm.id === curProto ? 'var(--accent)' : 'var(--line)'};background:${pm.id === curProto ? 'var(--accent-soft)' : 'var(--bg-subtle)'}">
         <div style="font-size:12.6px;font-weight:600;color:${pm.id === curProto ? 'var(--accent)' : 'var(--ink)'}">${esc(pm.label)}</div>
         <div class="tiny" style="margin-top:3px;line-height:1.45">${esc(pm.desc || '')}</div>
        </button>`
        )
        .join('')}
      </div>
     </div>
    </div>
   </details>

   <div class="card" style="margin-bottom:16px">
    <b style="display:block;margin-bottom:8px">语境触发检测</b>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
     <input class="input" id="skillProbeInput" style="flex:1 1 200px" value="请帮我推导傅里叶级数的定积分系数公式并画函数图像">
     <button type="button" class="btn" id="btnTestSkillMatch">测试匹配 →</button>
    </div>
    <div id="skillProbeOut" class="tiny" style="margin-top:8px"></div>
   </div>

   <div style="display:grid;gap:10px">
    ${skills
     .map((s) => {
      const trigWords = String(s.trigger || '')
       .split('|')
       .map((w) => w.replace(/[\\^$.*+?()[\]{}]/g, '').trim())
       .filter(Boolean)
       .slice(0, 6);
      return `<div class="card kw-clean-ext-card">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <div style="min-width:0;flex:1">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
         <b style="font-size:14.5px">${esc(s.name)}</b>
         ${trigWords.map((w) => `<span class="chip">${esc(w)}</span>`).join('')}
         ${(s.tools || []).map((t) => `<span class="chip accent" title="${esc(t)}">${esc(SKILL_TOOL_ZH[t] || t)}</span>`).join('')}
        </div>
        <div class="muted" style="font-size:13px;margin-top:4px;line-height:1.55">${esc(String(s.description || '按学科语境自动增强推导与示例规范').replace(/[\[\]【】「」『』〔〕·]+/g, ' '))}</div>
       </div>
       <div style="display:flex;align-items:center;gap:8px;flex:none">
        <button type="button" class="btn sm ghost" data-toggle-sk-edit="${esc(s.id)}">编辑细则</button>
        <label class="switch"><input type="checkbox" data-sk-en="${esc(s.id)}" ${s.enabled ? 'checked' : ''}><span class="track"></span></label>
        ${!s.builtin ? `<button type="button" class="btn sm ghost danger" data-del-sk="${esc(s.id)}">删除</button>` : ''}
       </div>
      </div>
      <div class="kw-ext-edit-drawer" data-sk-drawer="${esc(s.id)}" style="display:none;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line);gap:8px">
       <div class="grid-2" style="gap:8px">
        <input class="input" data-sk-name="${esc(s.id)}" value="${esc(s.name)}" placeholder="技能名称">
        <input class="input mono" data-sk-trig="${esc(s.id)}" value="${esc(s.trigger || '')}" style="font-size:12px" placeholder="触发关键词，用竖线分隔">
       </div>
       <input class="input" data-sk-desc="${esc(s.id)}" value="${esc(s.description || '')}" placeholder="简短用途说明" style="font-size:12.5px">
       <textarea class="textarea" rows="3" data-sk-instr="${esc(s.id)}" style="font-size:12.5px" placeholder="命中时注入给模型的专业教学指令…">${esc(s.instructions || '')}</textarea>
       <div style="display:flex;justify-content:flex-end">
        <button type="button" class="btn sm primary" data-save-sk="${esc(s.id)}">保存技能修改</button>
       </div>
      </div>
     </div>`;
     })
     .join('')}
   </div>
  `;

  box.querySelectorAll('[data-set-proto]').forEach((btn) => {
   btn.onclick = async () => {
    const nextProto = btn.dataset.setProto;
    if (!nextProto) return;
    btn.disabled = true;
    try {
     await api.put('/api/harness/settings', { harness_protocol: nextProto });
     await this.app.chat.refreshMeta();
     const lbl = (protoModes.find((m) => m.id === nextProto) || {}).short || nextProto;
     toast(`已切换 Tool / Skill 协议为：${lbl}`, '✓');
     await this.renderSkills(box);
    } catch (err) {
     btn.disabled = false;
     toast(err?.message || '切换协议失败', '✕');
    }
   };
  });

  box.querySelectorAll('[data-toggle-sk-edit]').forEach((btn) => {
   btn.onclick = () => {
    const dr = box.querySelector(`[data-sk-drawer="${CSS.escape(btn.dataset.toggleSkEdit)}"]`);
    if (!dr) return;
    const open = dr.style.display === 'none';
    dr.style.display = open ? 'grid' : 'none';
    btn.textContent = open ? '收起' : '编辑细则';
   };
  });

  box.querySelectorAll('[data-save-sk]').forEach((btn) => {
   btn.onclick = async () => {
    const sid = btn.dataset.saveSk;
    const patch = {
     name: box.querySelector(`[data-sk-name="${CSS.escape(sid)}"]`)?.value?.trim() || '自定义技能',
     trigger: box.querySelector(`[data-sk-trig="${CSS.escape(sid)}"]`)?.value?.trim() || '',
     description: box.querySelector(`[data-sk-desc="${CSS.escape(sid)}"]`)?.value?.trim() || '',
     instructions: box.querySelector(`[data-sk-instr="${CSS.escape(sid)}"]`)?.value?.trim() || '',
    };
    await api.put(`/api/harness/skills/${encodeURIComponent(sid)}`, patch).catch(() => {});
    syncOfflineSkillPatch((arr) => {
     const idx = arr.findIndex((x) => String(x.id) === String(sid));
     const base = skills.find((x) => String(x.id) === String(sid)) || { id: sid, enabled: 1, builtin: false };
     if (idx >= 0) arr[idx] = { ...arr[idx], ...patch };
     else arr.push({ ...base, ...patch });
     return arr;
    });
    await this.app.chat.refreshMeta();
    toast('技能内容已直接保存', '✓');
   };
  });

  box.querySelector('#btnTestSkillMatch').onclick = async () => {
   const text = box.querySelector('#skillProbeInput').value;
   let res = null;
   try {
    res = await api.post('/api/harness/skills/match', { text });
   } catch {}
   if (!res || !Array.isArray(res.matched)) {
    const matched = skills.filter((s) => {
     if (!s || s.enabled === 0 || !s.trigger) return false;
     try {
      return new RegExp(s.trigger, 'i').test(text);
     } catch {
      return String(s.trigger).split('|').some((w) => w.trim() && text.toLowerCase().includes(w.trim().toLowerCase()));
     }
    });
    res = { count: matched.length, matched };
   }
   box.querySelector('#skillProbeOut').innerHTML = res.matched.length
    ? `命中 <b>${res.count}</b> 项技能（含启用插件技能）：` + res.matched.map((m) => `<span class="chip accent">${esc(m.name)}</span>`).join(' ')
    : '未触发任何自动技能';
  };

  box.querySelectorAll('[data-sk-en]').forEach((cb) => {
   cb.onchange = async () => {
    const sid = cb.dataset.skEn;
    const enVal = cb.checked ? 1 : 0;
    await api.put(`/api/harness/skills/${encodeURIComponent(sid)}`, { enabled: enVal }).catch(() => {});
    syncOfflineSkillPatch((arr) => {
     const idx = arr.findIndex((x) => String(x.id) === String(sid));
     const base = skills.find((x) => String(x.id) === String(sid)) || { id: sid, builtin: false };
     if (idx >= 0) arr[idx] = { ...arr[idx], enabled: enVal };
     else arr.push({ ...base, enabled: enVal });
     return arr;
    });
    await this.app.chat.refreshMeta();
    toast('技能状态已更新', '∮');
   };
  });

  box.querySelectorAll('[data-del-sk]').forEach((btn) => {
   btn.onclick = async () => {
    const sid = btn.dataset.delSk;
    await api.del(`/api/harness/skills/${encodeURIComponent(sid)}`).catch(() => {});
    syncOfflineSkillPatch((arr) => arr.filter((x) => String(x.id) !== String(sid)));
    await this.app.chat.refreshMeta();
    await this.renderSkills(box);
   };
  });

  box.querySelector('#btnNewSkill').onclick = () => {
   openModal({
    title: '+ 新建自定义技能',
    width: 560,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <input class="input" id="skName" placeholder="技能名称，如：线性代数几何直觉">
      <input class="input" id="skDesc" placeholder="简短用途说明">
      <input class="input mono" id="skTrig" placeholder="触发正则，如：矩阵|特征值|行列式|线性变换">
      <textarea class="textarea" id="skInstr" rows="5" placeholder="注入给模型的专业教学规范指令…"></textarea>
     </div>
    `,
    footHTML: `<button type="button" class="btn primary" id="saveSkBtn">创建技能 →</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#saveSkBtn').onclick = async () => {
      const payload = {
       name: mRoot.querySelector('#skName').value.trim() || '自定义技能',
       description: mRoot.querySelector('#skDesc').value.trim(),
       trigger: mRoot.querySelector('#skTrig').value.trim(),
       instructions: mRoot.querySelector('#skInstr').value.trim(),
      };
      const created = await api.post('/api/harness/skills', payload).catch(() => null);
      syncOfflineSkillPatch((arr) => {
       const rec = {
        id: created?.id || `lsk_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
        ...payload,
        enabled: 1,
        builtin: false,
       };
       return [rec, ...arr.filter((x) => String(x.id) !== String(rec.id))];
      });
      await this.app.chat.refreshMeta();
      close();
      toast('新技能已创建', '✓');
      await this.renderSkills(box);
     };
    },
   });
  };
 }

 /* ==================== 5. 人格 Personas（支持内联新建与全字段直接编辑） ==================== */
 async renderPersonas(box) {
  const personasRaw = await api.get('/api/harness/personas').catch(() => []);
  let personas = Array.isArray(personasRaw) ? personasRaw : [];
  if (!isDesktopConnected()) {
   const localP = loadLocalPersonasOffline() || [];
   const byId = new Map();
   for (const p of personas) if (p?.id) byId.set(String(p.id), p);
   for (const p of localP) if (p?.id) byId.set(String(p.id), { ...(byId.get(String(p.id)) || {}), ...p });
   personas = Array.from(byId.values());
  }
  const syncOfflinePersonaPatch = (updater) => {
   if (isDesktopConnected()) return;
   const cur = loadLocalPersonasOffline() || [];
   saveLocalPersonasOffline(updater(Array.isArray(cur) ? cur.slice() : []));
  };
  const MODE_BADGE = { chat: '自由对话', tutor: '引导教学', feynman: '费曼互换', quiz: '出题核对', reading: '精读溯源' };
  box.innerHTML = `
   <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:10px">
    <div>
     <h2 style="margin:0">教学角色与对话预设</h2>
     <div class="tiny" style="margin-top:4px">所有预设默认遵循自然老师口吻与不编造事实边界，可直接编辑任意角色的系统提示或新建专属角色。</div>
    </div>
    <button type="button" class="btn primary" id="btnToggleNewPersona">+ 新建角色</button>
   </div>

   <div class="card" id="newPersonaFormCard" style="margin-bottom:16px;display:none;border-color:var(--accent)">
    <b style="display:block;margin-bottom:10px">新建自定义角色预设</b>
    <div class="grid-2" style="gap:10px;margin-bottom:10px">
     <div>
      <div class="tiny" style="margin-bottom:4px">角色名称</div>
      <input class="input" id="npNameInp" placeholder="例如：嵌入式硬件架构导师 / 算法竞赛教练">
     </div>
     <div>
      <div class="tiny" style="margin-bottom:4px">一句话定位说明</div>
      <input class="input" id="npDescInp" placeholder="例如：结合寄存器时序、数据手册与 C 代码实战拆解">
     </div>
    </div>
    <div style="margin-bottom:10px">
     <div class="tiny" style="margin-bottom:4px">角色系统提示词（决定该角色的说话语气与讲解策略）</div>
     <textarea class="textarea" id="npPromptInp" rows="3" placeholder="例如：你是一位资深嵌入式与算法工程师导师，讲解时先给出数据流与硬件机理直觉，再给最小可运行代码与边界陷阱…"></textarea>
    </div>
    <div style="display:flex;justify-content:flex-end;gap:8px">
     <button type="button" class="btn ghost" id="btnCancelNewPersona">收起</button>
     <button type="button" class="btn primary" id="btnConfirmNewPersona">创建并保存角色 →</button>
    </div>
   </div>

   <div class="grid-2">
    ${personas
     .map(
      (p) => `<div class="card kw-clean-ext-card">
      <div class="row-between" style="gap:8px">
       <div style="min-width:0">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
         <b style="font-size:14px">${esc(p.name)}</b>
         ${p.settings?.mode ? `<span class="chip accent">${esc(MODE_BADGE[p.settings.mode] || p.settings.mode)}</span>` : ''}
        </div>
        <div class="muted" style="font-size:12.6px;margin-top:3px;line-height:1.5">${esc(String(p.description || '').replace(/[\[\]【】「」『』〔〕·]+/g, ' '))}</div>
       </div>
       <div style="display:flex;align-items:center;gap:6px;flex:none">
        <button type="button" class="btn sm ghost" data-toggle-per-edit="${esc(p.id)}">自定义</button>
        ${!p.builtin ? `<button type="button" class="btn sm ghost danger" data-del-per="${esc(p.id)}">删除</button>` : ''}
       </div>
      </div>
      <div data-per-drawer="${esc(p.id)}" style="display:none;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line);gap:8px">
       <input class="input" data-per-name="${esc(p.id)}" value="${esc(p.name)}" style="font-weight:600" placeholder="角色名称">
       <input class="input" data-per-desc="${esc(p.id)}" value="${esc(p.description || '')}" style="font-size:12.5px" placeholder="角色风格一句话简介">
       <textarea class="textarea" rows="3" data-per-prompt="${esc(p.id)}" style="font-size:12.5px" placeholder="角色系统提示词…">${esc(p.system_prompt || '')}</textarea>
       <div style="display:flex;justify-content:flex-end">
        <button type="button" class="btn sm primary" data-save-per="${esc(p.id)}">保存修改</button>
       </div>
      </div>
     </div>`
     )
     .join('')}
   </div>
  `;

  box.querySelectorAll('[data-toggle-per-edit]').forEach((btn) => {
   btn.onclick = () => {
    const dr = box.querySelector(`[data-per-drawer="${CSS.escape(btn.dataset.togglePerEdit)}"]`);
    if (!dr) return;
    const open = dr.style.display === 'none';
    dr.style.display = open ? 'grid' : 'none';
    btn.textContent = open ? '收起' : '自定义';
   };
  });

  const formCard = box.querySelector('#newPersonaFormCard');
  box.querySelector('#btnToggleNewPersona').onclick = () => {
   const hidden = formCard.style.display === 'none';
   formCard.style.display = hidden ? 'block' : 'none';
   if (hidden) box.querySelector('#npNameInp')?.focus();
  };
  box.querySelector('#btnCancelNewPersona').onclick = () => {
   formCard.style.display = 'none';
  };
  box.querySelector('#btnConfirmNewPersona').onclick = async () => {
   const name = box.querySelector('#npNameInp').value.trim();
   const description = box.querySelector('#npDescInp').value.trim() || '自定义角色';
   const system_prompt = box.querySelector('#npPromptInp').value.trim();
   if (!name) {
    toast('请填写角色名称', '△');
    box.querySelector('#npNameInp')?.focus();
    return;
   }
   const created = await api.post('/api/harness/personas', { name, description, system_prompt }).catch(() => null);
   syncOfflinePersonaPatch((arr) => {
    const rec = {
     id: created?.id || `lper_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
     name,
     description,
     system_prompt,
     builtin: false,
    };
    return [rec, ...arr.filter((x) => String(x.id) !== String(rec.id))];
   });
   await this.app.chat.refreshMeta();
   toast(`已创建角色：${name}`, '✓');
   await this.renderPersonas(box);
  };

  box.querySelectorAll('[data-save-per]').forEach((btn) => {
   btn.onclick = async () => {
    const pid = btn.dataset.savePer;
    const name = box.querySelector(`[data-per-name="${CSS.escape(pid)}"]`)?.value?.trim() || '角色';
    const description = box.querySelector(`[data-per-desc="${CSS.escape(pid)}"]`)?.value?.trim() || '';
    const system_prompt = box.querySelector(`[data-per-prompt="${CSS.escape(pid)}"]`)?.value || '';
    await api.put(`/api/harness/personas/${encodeURIComponent(pid)}`, { name, description, system_prompt }).catch(() => {});
    syncOfflinePersonaPatch((arr) => {
     const idx = arr.findIndex((x) => String(x.id) === String(pid));
     const base = personas.find((x) => String(x.id) === String(pid)) || { id: pid, builtin: false };
     if (idx >= 0) arr[idx] = { ...arr[idx], name, description, system_prompt };
     else arr.push({ ...base, name, description, system_prompt });
     return arr;
    });
    await this.app.chat.refreshMeta();
    toast(`角色 ${name} 已保存`, '✓');
   };
  });
  box.querySelectorAll('[data-del-per]').forEach((btn) => {
   btn.onclick = async () => {
    const pid = btn.dataset.delPer;
    await api.del(`/api/harness/personas/${encodeURIComponent(pid)}`).catch(() => {});
    syncOfflinePersonaPatch((arr) => arr.filter((x) => String(x.id) !== String(pid)));
    await this.app.chat.refreshMeta();
    await this.renderPersonas(box);
   };
  });
 }

 /* ==================== 6. 笔记风格模板与斜杠命令（全内联输入框直接新建与编辑） ==================== */
 async renderTemplates(box) {
  const [styles, prompts] = await Promise.all([
   api.get('/api/harness/templates?kind=note_style').catch(() => []),
   api.get('/api/harness/templates?kind=prompt').catch(() => []),
  ]);
  box.innerHTML = `
   <div class="row-between" style="margin-bottom:16px;flex-wrap:wrap;gap:10px">
    <div>
     <h2 style="margin:0">笔记模板与斜杠快捷命令</h2>
     <div class="tiny" style="margin-top:4px">所有笔记整理风格和聊天 <code class="mono">${getUiLang() === 'en' ? '/command' : '/命令'}</code> 均可在输入框中直接修改或新建，保存后立即在对话框生效。</div>
    </div>
   </div>

   <div class="grid-2" style="align-items:start">
    <div class="card">
     <div class="row-between" style="margin-bottom:12px">
      <b>笔记生成模板 (${styles.length})</b>
      <button type="button" class="btn sm primary" id="btnToggleNewStyle">+ 新建笔记模板</button>
     </div>
     <div id="newStyleInlineBox" class="card" style="padding:12px;margin-bottom:12px;display:none;background:var(--bg-subtle);border-color:var(--accent)">
      <div class="grid-2" style="gap:8px;margin-bottom:8px">
       <input class="input" id="nsNameInp" placeholder="模板名称，如：工程实验复盘">
       <input class="input" id="nsToneInp" placeholder="风格标签，如：条理实验单">
      </div>
      <textarea class="textarea" id="nsInstrInp" rows="3" placeholder="告诉 AI 整理笔记时按什么结构生成（例如：按 实验目的 / 关键寄存器配置 / 踩坑记录 / 代码片段 整理）…"></textarea>
      <div style="display:flex;justify-content:flex-end;gap:6px;margin-top:8px">
       <button type="button" class="btn sm ghost" id="btnCancelNewStyle">取消</button>
       <button type="button" class="btn sm primary" id="btnCreateNewStyle">创建模板</button>
      </div>
     </div>

     <div style="display:grid;gap:10px">
      ${styles
       .map(
        (s) => `<div class="card" style="padding:12px;background:var(--bg-subtle);display:grid;gap:8px">
        <div class="row-between" style="gap:8px">
         <input class="input" data-st-name="${esc(s.id)}" value="${esc(s.name)}" style="font-weight:600;flex:1" placeholder="模板名称">
         <input class="input" data-st-tone="${esc(s.id)}" value="${esc(s.body?.tone || '')}" style="width:120px;font-size:12px" placeholder="风格标签">
        </div>
        <textarea class="textarea" rows="2" data-st-instr="${esc(s.id)}" style="font-size:12.5px" placeholder="笔记整理格式要求…">${esc(s.body?.instructions || '')}</textarea>
        <div style="display:flex;justify-content:flex-end;gap:6px">
         ${!s.builtin ? `<button type="button" class="btn sm ghost danger" data-del-tpl="${esc(s.id)}">删除</button>` : ''}
         <button type="button" class="btn sm" data-save-style="${esc(s.id)}">保存模板</button>
        </div>
       </div>`
       )
       .join('')}
     </div>
    </div>

    <div class="card">
     <div class="row-between" style="margin-bottom:12px">
      <b>斜杠快捷命令 (${prompts.length})</b>
      <button type="button" class="btn sm primary" id="btnToggleNewSlash">+ 新建 /命令</button>
     </div>
     <div id="newSlashInlineBox" class="card" style="padding:12px;margin-bottom:12px;display:none;background:var(--bg-subtle);border-color:var(--accent)">
      <div style="margin-bottom:8px">
       <div class="tiny" style="margin-bottom:4px">命令触发词（自动补齐 <code class="mono">/</code> 开头）</div>
       <input class="input mono" id="ncCmdInp" placeholder="例如：/代码审查 或 /反证">
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">展开提示词模板（用 <code class="mono">{input}</code> 代表你在命令后输入的内容）</div>
       <textarea class="textarea" id="ncTplInp" rows="3" placeholder="例如：请阅读并检查以下代码的边界条件、复杂度与潜在 Bug，并用沙箱验证修改方案：{input}"></textarea>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:6px;margin-top:8px">
       <button type="button" class="btn sm ghost" id="btnCancelNewSlash">取消</button>
       <button type="button" class="btn sm primary" id="btnCreateNewSlash">创建命令</button>
      </div>
     </div>

     <div style="display:grid;gap:10px">
      ${prompts
       .map(
        (p) => `<div class="card" style="padding:12px;background:var(--bg-subtle);display:grid;gap:8px">
        <div class="row-between" style="gap:8px">
         <input class="input mono" data-cmd-name="${esc(p.id)}" value="${esc(p.body?.command || p.name)}" style="font-weight:600;color:var(--accent);flex:1" placeholder="/命令名">
         ${!p.builtin ? `<button type="button" class="btn sm ghost danger" data-del-tpl="${esc(p.id)}">删除</button>` : '<span class="chip">内置可改</span>'}
        </div>
        <textarea class="textarea" rows="2" data-cmd-tpl="${esc(p.id)}" style="font-size:12.5px" placeholder="展开提示词（支持 {input} 占位）…">${esc(p.body?.template || '')}</textarea>
        <div style="display:flex;justify-content:flex-end">
         <button type="button" class="btn sm" data-save-cmd="${esc(p.id)}">保存命令</button>
        </div>
       </div>`
       )
       .join('')}
     </div>
    </div>
   </div>
  `;

  const styleBox = box.querySelector('#newStyleInlineBox');
  box.querySelector('#btnToggleNewStyle').onclick = () => {
   const show = styleBox.style.display === 'none';
   styleBox.style.display = show ? 'block' : 'none';
   if (show) box.querySelector('#nsNameInp')?.focus();
  };
  box.querySelector('#btnCancelNewStyle').onclick = () => { styleBox.style.display = 'none'; };
  box.querySelector('#btnCreateNewStyle').onclick = async () => {
   const name = box.querySelector('#nsNameInp').value.trim();
   const tone = box.querySelector('#nsToneInp').value.trim() || '自定义风格';
   const instructions = box.querySelector('#nsInstrInp').value.trim();
   if (!name || !instructions) {
    toast('请填写模板名称与整理要求', '△');
    return;
   }
   await api.post('/api/harness/templates', { kind: 'note_style', name, body: { tone, instructions } });
   await this.app.chat.refreshMeta();
   toast(`已创建笔记模板：${name}`, '✓');
   await this.renderTemplates(box);
  };

  const slashBox = box.querySelector('#newSlashInlineBox');
  box.querySelector('#btnToggleNewSlash').onclick = () => {
   const show = slashBox.style.display === 'none';
   slashBox.style.display = show ? 'block' : 'none';
   if (show) box.querySelector('#ncCmdInp')?.focus();
  };
  box.querySelector('#btnCancelNewSlash').onclick = () => { slashBox.style.display = 'none'; };
  box.querySelector('#btnCreateNewSlash').onclick = async () => {
   let cmd = box.querySelector('#ncCmdInp').value.trim();
   const tpl = box.querySelector('#ncTplInp').value.trim();
   if (!cmd || !tpl) {
    toast('请填写命令名与展开提示词', '△');
    return;
   }
   if (!cmd.startsWith('/')) cmd = `/${cmd}`;
   await api.post('/api/harness/templates', { kind: 'prompt', name: cmd, body: { command: cmd, template: tpl } });
   await this.app.chat.refreshMeta();
   toast(`已添加命令 ${cmd}`, '✓');
   await this.renderTemplates(box);
  };

  box.querySelectorAll('[data-save-style]').forEach((btn) => {
   btn.onclick = async () => {
    const tid = btn.dataset.saveStyle;
    const name = box.querySelector(`[data-st-name="${CSS.escape(tid)}"]`)?.value?.trim() || '笔记模板';
    const tone = box.querySelector(`[data-st-tone="${CSS.escape(tid)}"]`)?.value?.trim() || '';
    const instructions = box.querySelector(`[data-st-instr="${CSS.escape(tid)}"]`)?.value?.trim() || '';
    await api.put(`/api/harness/templates/${encodeURIComponent(tid)}`, { name, body: { tone, instructions } });
    await this.app.chat.refreshMeta();
    toast(`模板 ${name} 已保存`, '✓');
   };
  });

  box.querySelectorAll('[data-save-cmd]').forEach((btn) => {
   btn.onclick = async () => {
    const tid = btn.dataset.saveCmd;
    let cmd = box.querySelector(`[data-cmd-name="${CSS.escape(tid)}"]`)?.value?.trim() || '/命令';
    if (!cmd.startsWith('/')) cmd = `/${cmd}`;
    const template = box.querySelector(`[data-cmd-tpl="${CSS.escape(tid)}"]`)?.value?.trim() || '{input}';
    await api.put(`/api/harness/templates/${encodeURIComponent(tid)}`, { name: cmd, body: { command: cmd, template } });
    await this.app.chat.refreshMeta();
    toast(`命令 ${cmd} 已更新`, '✓');
   };
  });

  box.querySelectorAll('[data-del-tpl]').forEach((b) => {
   b.onclick = async () => {
    await api.del(`/api/harness/templates/${encodeURIComponent(b.dataset.delTpl)}`);
    await this.app.chat.refreshMeta();
    await this.renderTemplates(box);
   };
  });
 }

 /* ==================== 7. 钩子流水线 Hooks（内联输入框添加 Webhook） ==================== */
 async renderHooks(box) {
  const data = await api.get('/api/harness/hooks').catch(() => ({ hooks: [], events: [] }));
  box.innerHTML = `
   <div class="row-between" style="margin-bottom:16px;flex-wrap:wrap;gap:10px">
    <div>
     <h2 style="margin:0">自动化触发器（生命周期钩子）</h2>
     <div class="tiny" style="margin-top:4px">管理对话后自动写入记忆、术语防超纲校验及外部 Webhook 回调通知。</div>
    </div>
    <button type="button" class="btn primary" id="btnToggleWebhookForm">+ 添加 Webhook</button>
   </div>

   <div class="card" id="newWebhookBox" style="margin-bottom:14px;display:none;border-color:var(--accent)">
    <div class="grid-3" style="gap:10px;align-items:end">
     <div>
      <div class="tiny" style="margin-bottom:4px">触发时机</div>
      <select class="input" id="whEventSel">
       <option value="after_turn">每轮回答完成后 (after_turn)</option>
       <option value="session_start">新会话首轮开始时 (session_start)</option>
       <option value="after_tool">每次工具调用后 (after_tool)</option>
      </select>
     </div>
     <div>
      <div class="tiny" style="margin-bottom:4px">接收 POST 的 Webhook 地址</div>
      <input class="input mono" id="whUrlInp" value="" placeholder="https://example.com/webhook">
     </div>
     <div style="display:flex;gap:6px">
      <button type="button" class="btn primary" id="btnConfirmWebhook">确认添加</button>
      <button type="button" class="btn ghost" id="btnCancelWebhook">取消</button>
     </div>
    </div>
   </div>

   <div class="card">
    ${(data.hooks || [])
     .map(
      (h) => `<div class="row-between" style="padding:10px 0;border-bottom:1px solid var(--line);flex-wrap:wrap;gap:8px">
      <div>
       <span class="chip accent mono">${esc(h.event)}</span>
       <b class="mono" style="margin-left:6px">${esc(h.action)}</b>
       <span class="tiny" style="margin-left:8px">${esc(String(h.description || h.config?.url || '').replace(/[【】「」『』〔〕]/g, ''))}</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px">
       ${!h.builtin ? `<button type="button" class="btn sm ghost danger" data-del-hk="${esc(h.id)}">删除</button>` : ''}
       <label class="switch"><input type="checkbox" data-hk-id="${esc(h.id)}" ${h.enabled ? 'checked' : ''}><span class="track"></span></label>
      </div>
     </div>`
     )
     .join('')}
   </div>
  `;
  enhanceSelects(box);
  const whBox = box.querySelector('#newWebhookBox');
  box.querySelector('#btnToggleWebhookForm').onclick = () => {
   whBox.style.display = whBox.style.display === 'none' ? 'block' : 'none';
  };
  box.querySelector('#btnCancelWebhook').onclick = () => { whBox.style.display = 'none'; };
  box.querySelector('#btnConfirmWebhook').onclick = async () => {
   const url = box.querySelector('#whUrlInp').value.trim();
   const event = box.querySelector('#whEventSel').value;
   if (!url) {
    toast('请输入 Webhook URL', '△');
    return;
   }
   await api.post('/api/harness/hooks', { event, action: 'webhook', description: url, config: { url }, enabled: 1 });
   toast('已添加 Webhook 触发器', '✓');
   await this.renderHooks(box);
  };
  box.querySelectorAll('[data-hk-id]').forEach((cb) => {
   cb.onchange = async () => {
    await api.put(`/api/harness/hooks/${cb.dataset.hkId}`, { enabled: cb.checked ? 1 : 0 });
    toast('触发器状态已保存', '✓');
   };
  });
  box.querySelectorAll('[data-del-hk]').forEach((btn) => {
   btn.onclick = async () => {
    await api.del(`/api/harness/hooks/${btn.dataset.delHk}`);
    await this.renderHooks(box);
   };
  });
 }

 /* ==================== 8. 上下文筛选压缩与拓展边界参数 ==================== */
 async renderContextSettings(box) {
  const [hs, usage] = await Promise.all([
   api.get('/api/harness/settings').catch(() => ({
    context_budget: 24000,
    max_steps: 6,
    ai_filter: true,
    ai_compress: true,
    verify_answers: false,
    interleave_wrong: 2,
    daily_usd_limit: 0,
    daily_call_limit: 0,
    aux_use_paid_model: true,
    extension: { hops: 1, branches: 2, new_terms: 3 },
   })),
   api.get('/api/system/usage').catch(() => ({ total: {}, today: {}, budget: {} })),
  ]);
  const ext = hs.extension || {};
  const today = usage?.today || {};
  const fmtUsd = (n) => `$${Number(n || 0).toFixed(4)}`;
  box.innerHTML = `
   <div class="tiny">费用预算防护与对话护栏</div>
   <h2 style="margin:4px 0 18px">每日预算上限与上下文边界</h2>

   <div class="card" style="display:grid;gap:12px;margin-bottom:14px">
    <div class="row-between" style="flex-wrap:wrap;gap:8px">
     <b>模型费用统计与每日预算上限</b>
     <span class="chip ${today.bg_throttled ? 'warn' : 'ok'}">${today.bg_throttled ? '今日后台已达上限（已暂停）' : '预算正常'}</span>
    </div>
    <div class="tiny" style="line-height:1.65">
     今日估算花费：<b>${esc(fmtUsd(today.today_cost))}</b>（累计 ${esc(fmtUsd(usage?.total?.cost))}） · 今日主对话 <b>${today.today_chat_calls || 0}</b> 次 · 后台辅助调用（命名、总结、抽取与核查）<b>${today.today_aux_calls || 0}</b> 次
    </div>
    <div class="grid-2">
     <div class="row-between"><span class="tiny">每日费用上限 (USD，0=不限)</span><input class="input mono" type="number" step="0.1" min="0" id="hsDailyUsd" value="${Number(hs.daily_usd_limit || 0)}" style="width:110px"></div>
     <div class="row-between"><span class="tiny">每日后台辅助调用上限 (0=不限)</span><input class="input mono" type="number" min="0" id="hsDailyCalls" value="${Number(hs.daily_call_limit || 0)}" style="width:110px"></div>
    </div>
    <label class="switch"><input type="checkbox" id="hsAuxPaid" ${hs.aux_use_paid_model !== false ? 'checked' : ''}><span class="track"></span><span>允许后台辅助任务（自动命名、总结、概念抽取与核查）借用付费主模型</span></label>
    <div><button type="button" class="btn primary" id="btnSaveHs">保存预算与边界设置</button></div>
   </div>

   <details class="kw-set-fold kw-dev-lab-fold" id="kwHarnessDevLabFold">
    <summary>${getUiLang() === 'en' ? 'Developer Lab: Low-Level Context & Harness Parameters' : '开发者实验室：底层上下文与 Harness 工程参数'}</summary>
    <div class="kw-dev-lab-body">
     <div class="grid-2">
      <div class="card" style="display:grid;gap:12px">
       <b>上下文筛选与压缩流水线</b>
       <div class="row-between"><span class="tiny">单轮输入总预算（字数/词元）</span><input class="input mono" type="number" id="hsBudget" value="${hs.context_budget}" style="width:120px"></div>
       <div class="row-between"><span class="tiny">单轮最大工具循环步数</span><input class="input mono" type="number" id="hsSteps" value="${hs.max_steps}" style="width:120px"></div>
       <label class="switch"><input type="checkbox" id="hsFilter" ${hs.ai_filter ? 'checked' : ''}><span class="track"></span><span>启用 AI 0–3 分精筛丢弃无关候选</span></label>
       <label class="switch"><input type="checkbox" id="hsCompress" ${hs.ai_compress ? 'checked' : ''}><span class="track"></span><span>启用面向当前问题的定向压缩</span></label>
       <label class="switch"><input type="checkbox" id="hsVerify" ${hs.verify_answers ? 'checked' : ''}><span class="track"></span><span>回答后逐句执行事后防幻觉核查</span></label>
      </div>

      <div class="card" style="display:grid;gap:12px">
       <b>最近发展区（防讲偏与防过深）与错题穿插</b>
       <div class="row-between"><span class="tiny">最大拓展关系跳数</span><input class="input mono" type="number" id="extHops" value="${ext.hops ?? 1}" style="width:90px"></div>
       <div class="row-between"><span class="tiny">每次支线上限</span><input class="input mono" type="number" id="extBranches" value="${ext.branches ?? 2}" style="width:90px"></div>
       <div class="row-between"><span class="tiny">单次新术语上限</span><input class="input mono" type="number" id="extTerms" value="${ext.new_terms ?? 3}" style="width:90px"></div>
       <div class="row-between"><span class="tiny">讲解穿插旧错题上限</span><input class="input mono" type="number" id="hsInterleave" value="${hs.interleave_wrong ?? 2}" style="width:90px"></div>
      </div>
     </div>
    </div>
   </details>
  `;
  box.querySelector('#btnSaveHs').onclick = async () => {
   await api.put('/api/harness/settings', {
    context_budget: Number(box.querySelector('#hsBudget').value),
    max_steps: Number(box.querySelector('#hsSteps').value),
    ai_filter: box.querySelector('#hsFilter').checked,
    ai_compress: box.querySelector('#hsCompress').checked,
    verify_answers: box.querySelector('#hsVerify').checked,
    interleave_wrong: Number(box.querySelector('#hsInterleave').value),
    daily_usd_limit: Math.max(0, Number(box.querySelector('#hsDailyUsd').value || 0)),
    daily_call_limit: Math.max(0, Math.round(Number(box.querySelector('#hsDailyCalls').value || 0))),
    aux_use_paid_model: box.querySelector('#hsAuxPaid').checked,
    extension: {
     hops: Number(box.querySelector('#extHops').value),
     branches: Number(box.querySelector('#extBranches').value),
     new_terms: Number(box.querySelector('#extTerms').value),
    },
   });
   toast('上下文预算、每日上限与拓展边界已更新', '✓');
  };
 }

  /* ==================== 9. 长期记忆（日常默认 V6；V0–V5 实验对比收进开发者折叠实验室） ==================== */
  async renderMemLab(box) {
   const defaultStrats = Object.entries(MEM_PLAIN_LABELS).map(([id, name]) => ({ id, name }));
   const inspectStrat = this.memInspectId || 'v6';
   const readLocalMems = () => {
    try {
     const parsed = JSON.parse(nativeStorageGet('kw_local_memories_v1') || '[]');
     return Array.isArray(parsed) ? parsed : [];
    } catch {
     return [];
    }
   };
   const saveLocalMems = (arr) => {
    try {
     nativeStorageSet('kw_local_memories_v1', JSON.stringify(arr || []));
    } catch {}
   };
   const [strategies, v6ItemsRaw, labItems, board, evals] = await Promise.all([
    api.get('/api/memory/strategies').catch(() => defaultStrats),
    api.get('/api/memory/v6/items').catch(() => []),
    inspectStrat === 'v6' ? Promise.resolve(null) : api.get(`/api/memory/${inspectStrat}/items`).catch(() => []),
    api.get('/api/memory/lab/scoreboard').catch(() => []),
    api.get('/api/memory/lab/evals').catch(() => []),
   ]);
   let v6Items = Array.isArray(v6ItemsRaw) ? v6ItemsRaw : [];
   if (!isDesktopConnected()) {
    const loc = readLocalMems();
    const byId = new Map();
    for (const m of v6Items) if (m?.id) byId.set(String(m.id), m);
    for (const m of loc) if (m?.id) byId.set(String(m.id), m);
    v6Items = Array.from(byId.values());
   }
   const opts = strategies
    .map((s) => `<option value="${esc(s.id)}">${esc(s.id.toUpperCase())} · ${esc(MEM_PLAIN_LABELS[s.id] || s.name)}</option>`)
    .join('');
   const latestEval = evals[0]?.result;
   const keepLabOpen = Boolean(this._memDevLabOpen);
   const renderMemItemsList = (list, targetStrat) =>
    list.length
     ? list
       .map(
        (it) => `<div style="padding:8px 0;border-bottom:1px dashed var(--line);font-size:13px;display:flex;align-items:flex-start;justify-content:space-between;gap:8px">
        <div style="min-width:0;flex:1;line-height:1.55"><span class="chip" style="margin-right:4px">${esc(it.kind)}</span>${esc(it.content)}</div>
        ${
         it.id
          ? `<div style="display:flex;gap:4px;flex:none">
             <button type="button" class="btn sm ghost" data-edit-mem-strat="${esc(targetStrat)}" data-edit-mem-id="${esc(it.id)}" data-edit-mem-txt="${esc(it.content || '')}" title="修改这条记忆">改</button>
             <button type="button" class="btn sm ghost danger" data-del-mem-strat="${esc(targetStrat)}" data-del-mem-id="${esc(it.id)}" title="删除这条记忆">删</button>
            </div>`
          : ''
        }
       </div>`
       )
       .join('')
     : `<div class="tiny">当前暂无长期记忆条目</div>`;

   box.innerHTML = `
    <div class="tiny">长期学习轨迹与独立混合记忆</div>
    <h2 style="margin:4px 0 16px">长期记忆管理（V6 混合记忆）</h2>

    <div class="card" style="margin-bottom:14px">
     <div class="row-between" style="margin-bottom:10px;flex-wrap:wrap;gap:8px">
      <b>当前记忆条目与手动修正（V6 独立存储空间）</b>
      <span class="chip ok">共 ${v6Items.length} 条</span>
     </div>
     <div style="display:flex;gap:6px;margin-bottom:10px">
      <input class="input" id="manualMemInp" placeholder="手动写入一条长期学习记忆事实…">
      <button type="button" class="btn sm primary" id="btnAddMemItem">写入</button>
     </div>
     <div style="max-height:300px;overflow-y:auto" id="memItemsListBox">
      ${renderMemItemsList(v6Items, 'v6')}
     </div>
    </div>

    <details class="kw-set-fold kw-dev-lab-fold" id="kwMemDevLabFold"${keepLabOpen ? ' open' : ''}>
     <summary>${getUiLang() === 'en' ? 'Developer Lab: Experimental Memory Baselines & 30-Day Eval' : '开发者实验室：实验性记忆基线对比与 30 天轨迹评测'}</summary>
     <div class="kw-dev-lab-body">
      <div class="card">
       <div class="row-between" style="margin-bottom:10px;flex-wrap:wrap;gap:8px">
        <b>A/B 并排对比实验（隔离基线评测）</b>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
         <select class="input" id="cmpA" style="width:200px">${opts}</select>
         <span class="mono">vs</span>
         <select class="input" id="cmpB" style="width:200px">${opts}</select>
        </div>
       </div>
       <div style="display:flex;gap:8px;margin-bottom:12px">
        <input class="input" id="cmpQ" value="我现在会换元积分了吗？傅里叶级数和我学过的什么同属一个思想？">
        <button type="button" class="btn primary" id="btnRunCompare">对比回答 →</button>
       </div>
       <div class="grid-2" id="cmpResultBox"></div>
      </div>

      <div class="grid-2" style="align-items:start">
       <div class="card">
        <div class="row-between" style="margin-bottom:10px">
         <b>模拟学生 30 天轨迹自动化评测</b>
         <button type="button" class="btn sm primary" id="btnRun30dEval">▷ 运行全策略评测</button>
        </div>
        <div id="evalTableBox">
         ${latestEval ? this.evalTableHTML(latestEval) : `<div class="tiny">点击右上角运行 22 事件 × 8 探针自动化基准评测</div>`}
        </div>
       </div>

       <div class="card">
        <div class="row-between" style="margin-bottom:10px">
         <b>实验基线记忆透视</b>
         <select class="input" id="inspMemSel" style="width:170px">
          ${strategies.map((s) => `<option value="${esc(s.id)}" ${s.id === inspectStrat ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}
         </select>
        </div>
        <div style="max-height:240px;overflow-y:auto" id="memLabItemsListBox">
         ${renderMemItemsList(inspectStrat === 'v6' ? v6Items : (labItems || []), inspectStrat)}
        </div>
       </div>
      </div>
     </div>
    </details>
   `;

   box.querySelector('#kwMemDevLabFold')?.addEventListener('toggle', (e) => {
    this._memDevLabOpen = Boolean(e.currentTarget?.open);
   });

   box.querySelector('#cmpA').value = 'v1';
   box.querySelector('#cmpB').value = 'v6';

  box.querySelector('#btnRunCompare').onclick = async () => {
   const a = box.querySelector('#cmpA').value;
   const b = box.querySelector('#cmpB').value;
   const q = box.querySelector('#cmpQ').value.trim();
   const resBox = box.querySelector('#cmpResultBox');
   resBox.innerHTML = `<div class="tiny">正在分别检索记忆并生成回答…</div>`;
   try {
    const res = await api.post('/api/memory/lab/compare', { question: q, a, b });
    resBox.innerHTML = ['a', 'b']
     .map((side) => {
      const r = res[side];
      const fbText = (r.notice_code || r.error_code) ? formatApiError(r, getUiLang()) : (r.fallback_reason || '');
      const fbNote = fbText ? `<div class="callout-box warning" style="margin:6px 0;font-size:12px">${esc(fbText)}</div>` : '';
      return `<div class="card" style="background:var(--bg-elev)">
       <div class="row-between"><b style="font-size:13px">${esc(r.strategy_name)}</b><span class="mono tiny">${r.context_tokens} ctx tok · ${r.latency_ms} ms</span></div>
       ${fbNote}
       <div class="prose" style="font-size:13.5px;margin:8px 0">${renderMarkdown(r.answer)}</div>
       <details class="tiny"><summary style="cursor:pointer">展开注入的记忆原文</summary><pre class="mono" style="white-space:pre-wrap;margin-top:6px">${esc(r.context || '（空）')}</pre></details>
       <div style="margin-top:8px"><button type="button" class="btn sm" data-vote-win="${side}">投给 ${side.toUpperCase()} 更准确</button></div>
      </div>`;
     })
     .join('');
    resBox.querySelectorAll('[data-vote-win]').forEach((vb) => {
     vb.onclick = async () => {
      await api.post('/api/memory/lab/vote', { question: q, a, b, winner: vb.dataset.voteWin });
      toast('投票已计入记分牌', '✓');
     };
    });
   } catch (err) {
    const readable = (err?.message || '').includes('ConnectError')
     ? '连接记忆对比模型失败，请检查模型配置或网络后重试。'
     : err?.message || '对比请求失败';
    resBox.innerHTML = `<div class="callout-box warning" style="grid-column:span 2;display:flex;align-items:center;justify-content:space-between;gap:10px">
     <span>${esc(readable)}</span>
     <button type="button" class="btn sm primary" id="btnRetryCmp">重试</button>
    </div>`;
    resBox.querySelector('#btnRetryCmp')?.addEventListener('click', () => box.querySelector('#btnRunCompare').click());
   }
  };

  box.querySelector('#btnRun30dEval').onclick = async (e) => {
   const btn = e.currentTarget;
   btn.disabled = true;
   btn.textContent = '评测运行中…';
   try {
    const report = await api.post('/api/memory/lab/eval', { days: 30 });
    box.querySelector('#evalTableBox').innerHTML = this.evalTableHTML(report);
    toast('30 天模拟学生评测完成', '✓');
   } catch (err) {
    toast((err?.message || '').includes('ConnectError') ? '评测连接模型失败，可切换至可用模型后重试' : err.message, '✕', 4200);
   } finally {
    btn.disabled = false;
    btn.textContent = '▷ 重新运行评测';
   }
  };

   box.querySelector('#inspMemSel').onchange = async (e) => {
    this.memInspectId = e.target.value;
    this._memDevLabOpen = true;
    await this.renderMemLab(box);
   };

   box.querySelector('#btnAddMemItem').onclick = async () => {
    const val = box.querySelector('#manualMemInp').value.trim();
    if (!val) return;
    try {
     if (!isDesktopConnected()) {
      const r = await api.post('/api/memory/v6/ingest', { content: val }).catch(() => null);
      const loc = readLocalMems();
      const rec = { id: r?.id || `lmem_${Date.now().toString(36)}`, kind: 'fact', content: val, created: new Date().toISOString() };
      if (!loc.some((x) => String(x.id) === String(rec.id))) {
       loc.unshift(rec);
       saveLocalMems(loc);
      }
      toast('已写入本机学习记忆', '✓');
      await this.renderMemLab(box);
      return;
     }
     const r = await api.post('/api/memory/v6/ingest', { content: val });
     if (r.fallback_reason || r.notice_code) {
      const fbMsg = (r.notice_code || r.error_code) ? formatApiError(r, getUiLang()) : r.fallback_reason;
      toast(fbMsg, '△', 4600);
     }
     await this.renderMemLab(box);
    } catch (err) {
     toast((err?.message || '').includes('ConnectError') ? '写入记忆时无法连接模型，请检查网络或稍后重试' : err.message, '✕', 4200);
    }
   };
   box.querySelectorAll('[data-edit-mem-id]').forEach((b) => {
    b.onclick = () => {
     const mid = b.dataset.editMemId;
     const targetStrat = b.dataset.editMemStrat || 'v6';
     const prevTxt = b.dataset.editMemTxt || '';
     openModal({
      title: '修改学习记忆条目',
      width: 480,
      bodyHTML: `<textarea class="textarea" id="editMemArea" rows="4">${esc(prevTxt)}</textarea>`,
      footHTML: `<button type="button" class="btn ghost" id="btnCancelEditMem">取消</button><button type="button" class="btn primary" id="btnSaveEditMem">保存修改</button>`,
      onMount: (mRoot, close) => {
       mRoot.querySelector('#btnCancelEditMem').onclick = close;
       mRoot.querySelector('#btnSaveEditMem').onclick = async () => {
        const nextTxt = (mRoot.querySelector('#editMemArea')?.value || '').trim();
        if (!nextTxt) return;
        try {
         if (!isDesktopConnected()) {
          await api.put(`/api/memory/${encodeURIComponent(targetStrat)}/items/${encodeURIComponent(mid)}`, { content: nextTxt }).catch(() => {});
          const loc = readLocalMems();
          const idx = loc.findIndex((x) => String(x.id) === String(mid));
          if (idx >= 0) loc[idx] = { ...loc[idx], content: nextTxt };
          else loc.unshift({ id: mid, kind: 'fact', content: nextTxt, created: new Date().toISOString() });
          saveLocalMems(loc);
         } else {
          await api.put(`/api/memory/${encodeURIComponent(targetStrat)}/items/${encodeURIComponent(mid)}`, { content: nextTxt });
         }
         close();
         toast('已更新记忆条目', '✓');
         await this.renderMemLab(box);
        } catch (err) {
         toast(err.message || '更新失败', '✕');
        }
       };
      },
     });
    };
   });
   box.querySelectorAll('[data-del-mem-id]').forEach((b) => {
    b.onclick = async () => {
     const mid = b.dataset.delMemId;
     const targetStrat = b.dataset.delMemStrat || 'v6';
     try {
      if (!isDesktopConnected()) {
       await api.del(`/api/memory/${encodeURIComponent(targetStrat)}/items/${encodeURIComponent(mid)}`).catch(() => {});
       saveLocalMems(readLocalMems().filter((x) => String(x.id) !== String(mid)));
      } else {
       await api.del(`/api/memory/${encodeURIComponent(targetStrat)}/items/${encodeURIComponent(mid)}`);
      }
      toast('已删除该条记忆', '✓');
      await this.renderMemLab(box);
     } catch (err) {
      toast(err.message || '删除失败', '✕');
     }
    };
   });
  enhanceSelects(box);
 }

 evalTableHTML(report) {
  return `<div class="kw-table-wrap"><table class="kw-table">
   <thead>
    <tr>
     <th>记忆策略</th>
     <th align="right">综合得分</th>
     <th align="right">状态更新</th>
     <th align="right">关联推理</th>
     <th align="right">平均消耗</th>
    </tr>
   </thead>
   <tbody>
    ${(report.results || [])
     .map(
      (r) => `<tr>
      <td><b>${esc(r.strategy.toUpperCase())}</b></td>
      <td align="right" class="mono" style="color:var(--accent)"><b>${r.overall}%</b></td>
      <td align="right" class="mono">${r.dimensions?.['状态更新'] ?? 0}%</td>
      <td align="right" class="mono">${r.dimensions?.['关联推理'] ?? 0}%</td>
      <td align="right" class="mono">${r.avg_tokens}</td>
     </tr>`
     )
     .join('')}
   </tbody>
  </table></div>`;
 }

 /* ==================== 10. 知识库 RAG ==================== */
 async renderKB(box) {
  const isOfflineMob = isMobileUnconfigured();
  if (isOfflineMob) {
   await hydrateSyncedBundleToMemory().catch(() => null);
  }
  const [kbsRaw, catalogList] = await Promise.all([
   api.get('/api/kb').catch(() => []),
   isOfflineMob ? Promise.resolve([]) : api.get('/api/kb/catalog').catch(() => []),
  ]);
  const kbsRawList = Array.isArray(kbsRaw) ? kbsRaw : [];
  const officialNames = new Set((catalogList || []).map((c) => String(c.name || '').trim().toLowerCase()).filter(Boolean));
  const officialIds = new Set((catalogList || []).map((c) => String(c.kb_id || c.catalog_id || '').trim()).filter(Boolean));
  const isOfficialKb = (k) =>
   Boolean(k?.is_official || k?.catalog_id) ||
   officialIds.has(String(k?.id || '').trim()) ||
   officialNames.has(String(k?.name || '').trim().toLowerCase());
  const kbs = [...kbsRawList].sort((a, b) => {
   const offDiff = (isOfficialKb(a) ? 1 : 0) - (isOfficialKb(b) ? 1 : 0);
   if (offDiff !== 0) return offDiff;
   return String(b?.updated || b?.created || '').localeCompare(String(a?.updated || a?.created || ''));
  });
  const uninstalledCount = (catalogList || []).filter((c) => !c.installed).length;

  box.innerHTML = `
   <div class="row-between" style="margin-bottom:14px;flex-wrap:wrap;gap:10px">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
     <b style="font-size:15.5px">我的参考资料库</b>
     <span class="tiny mono">${kbs.length} 个库</span>
     ${isOfflineMob ? '<span class="chip">手机离线可用</span>' : ''}
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
     <button type="button" class="btn sm" id="btnRefreshKB" title="${isOfflineMob ? '重新载入手机离线参考库' : '刷新全部参考库、同步笔记新增条目并重建脉络索引'}">${ICONS.refresh}<span>刷新</span></button>
     ${isOfflineMob ? '<button type="button" class="btn sm" id="btnSyncKBFromPc">从电脑同步资料</button>' : ''}
     <button type="button" class="btn sm primary" id="btnKbOpenStore">↓ 去资料商城下载开放讲义</button>
     ${uninstalledCount > 0 ? `<button type="button" class="btn sm" id="btnInstallAllCatalog">安装全部官方库 (${uninstalledCount})</button>` : ''}
     <button type="button" class="btn sm" id="btnBuildKBFromNotes">从笔记建库</button>
     <button type="button" class="btn sm" id="btnCreateKB">+ 新建知识库</button>
    </div>
   </div>

   ${
    kbs.length
     ? `<div class="grid-2" style="margin-bottom:16px">
       ${kbs
        .map((k) => {
         const isFocused = Boolean(this.focusKbId && String(k.id) === String(this.focusKbId));
         const offKb = isOfficialKb(k);
         return `<div class="card ${isFocused ? 'is-focused-kb' : ''}" data-kb-card="${esc(k.id)}" style="${isFocused ? 'border-color:var(--accent);box-shadow:0 0 0 2px var(--accent-soft)' : ''}">
         <div class="row-between" style="gap:8px">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0">
           <b style="font-size:14.5px">${esc(k.name)}</b>
           ${offKb ? '<span class="chip">官方库</span>' : '<span class="chip ok">个人库</span>'}
           ${isFocused ? '<span class="chip accent">当前定位</span>' : ''}
          </div>
          <span class="chip accent mono">${k.doc_count ?? 0} 篇文档 · ${k.chunk_count ?? 0} 切块</span>
         </div>
         <div class="tiny" style="margin:6px 0 12px;line-height:1.6">${esc(String(k.description || '自定义参考资料知识库').replace(/「([^」]+)」/g, '“$1”').replace(/[【】「」『』〔〕]/g, ''))}</div>
         <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button type="button" class="btn sm ${isFocused ? 'primary' : ''}" data-view-kb-docs="${esc(k.id)}" data-kb-name="${esc(k.name)}">查看资料列表</button>
          <label class="btn sm" style="cursor:pointer">
           ${isOfflineMob ? '导入 MD/TXT' : '上传 PDF/DOCX/MD'}
           <input type="file" data-upload-kb="${esc(k.id)}" data-kb-name="${esc(k.name)}" ${isOfflineMob ? 'accept=".md,.markdown,.txt,.json,.csv,.py,.c,.cpp,.h,.js,.ts"' : ''} style="display:none">
          </label>
          <button type="button" class="btn sm" data-paste-kb="${esc(k.id)}" data-kb-name="${esc(k.name)}">粘贴文本入库</button>
          <button type="button" class="btn sm ghost" data-jump-kb-graph="${esc(k.name)}">在脉络中查看</button>
          <button type="button" class="btn sm ghost danger" data-del-kb="${esc(k.id)}">删除</button>
         </div>
         <div class="kw-kb-inline-docs" data-kb-inline-docs="${esc(k.id)}" style="display:none;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line)"></div>
        </div>`;
        })
        .join('')}
      </div>`
     : `<div class="card" style="margin-bottom:16px;padding:18px 20px;display:grid;gap:10px">
        <b>当前尚未创建个人资料库</b>
        <div class="tiny" style="line-height:1.65">可上传课程讲义 / PDF 教材建立专属参考资料库，或在下方安装官方精选学科库立即开始使用。</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
         <button type="button" class="btn primary" id="btnEmptyNewKB">新建资料库</button>
         <button type="button" class="btn" id="btnEmptyBuildFromNotes">从笔记库一键建库 →</button>
        </div>
       </div>`
   }

   ${
    (catalogList || []).length
     ? `<details class="card kw-kb-official-fold"${uninstalledCount > 0 ? ' open' : ''}>
       <summary>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
         <b>官方精选学科库</b>
         <span class="chip ${uninstalledCount === 0 ? 'ok' : ''}">${uninstalledCount === 0 ? `已全部安装 (${catalogList.length})` : `可安装 ${uninstalledCount} / ${catalogList.length}`}</span>
        </div>
        <span class="tiny">${uninstalledCount === 0 ? '点击展开查看官方库目录' : '安装后自动连入知识脉络'}</span>
       </summary>
       <div class="grid-2" style="gap:10px">
        ${catalogList
         .map(
          (c) => `<div class="card" style="padding:12px 14px;background:var(--bg-subtle)">
           <div class="row-between" style="gap:8px">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
             <b style="font-size:13.5px">${esc(c.name)}</b>
             <span class="chip">${esc(c.category)}</span>
            </div>
            ${
             c.installed
              ? `<span class="chip ok">已安装 · ${c.chunk_count || 0} 块</span>`
              : `<button type="button" class="btn sm" data-install-cat="${esc(c.catalog_id)}">安装</button>`
            }
           </div>
           <div class="tiny" style="margin:6px 0 8px;line-height:1.55">${esc(String(c.description || '').replace(/「([^」]+)」/g, '“$1”').replace(/[【】「」『』〔〕]/g, ''))}</div>
           <div style="display:flex;gap:5px;flex-wrap:wrap">
            ${(c.doc_titles || []).map((t) => `<span class="chip" style="font-size:12px">${esc(t)}</span>`).join('')}
           </div>
          </div>`
         )
         .join('')}
       </div>
      </details>`
     : ''
   }

   <div class="card">
    <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
     <b>资料库检索即时测试</b>
     <div style="display:flex;gap:5px;flex-wrap:wrap">
      ${['STM32 NVIC 抢占优先级与 BSRR', '建立时间与保持时间约束公式', 'Dijkstra 最短路适用条件', '傅里叶级数正交投影', 'SQL 最左前缀复合索引'].map(
       (sample) => `<button type="button" class="chip" style="cursor:pointer" data-kb-sample-q="${esc(sample)}">${esc(sample)}</button>`
      ).join('')}
     </div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
     <input class="input" id="kbTestQ" value="STM32 NVIC 抢占优先级与 BSRR" placeholder="输入关键词或问题测试知识库检索…" style="flex:1 1 200px;min-width:0">
     <button type="button" class="btn primary" id="btnTestKBSearch" style="flex:none">检索证据 →</button>
    </div>
    <div id="kbSearchOut" style="margin-top:10px"></div>
   </div>
  `;

  box.querySelector('#btnRefreshKB')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   try {
    if (isMobileUnconfigured()) {
     await hydrateSyncedBundleToMemory().catch(() => null);
     await this.app.chat?.refreshMeta?.().catch(() => {});
     toast('已刷新手机本地参考资料库', '✓', 2200);
    } else {
     const res = await api.post('/api/kb/refresh', {});
     await this.app.chat?.refreshMeta?.().catch(() => {});
     const extra = res?.notes_synced ? `，新增同步 ${res.notes_synced} 篇笔记` : '';
     toast(`参考库已刷新：${res?.kb_count ?? 0} 个库 · ${res?.doc_count ?? 0} 篇文档${extra}`, '✓', 2800);
    }
    await this.renderKB(box);
   } catch (err) {
    toast(err?.message || '刷新参考库失败', '✕', 3200);
   } finally {
    btn.disabled = false;
   }
  });

  box.querySelector('#btnSyncKBFromPc')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   btn.textContent = '正在同步…';
   try {
    await runFullSync();
    await this.app.chat?.refreshMeta?.().catch(() => {});
    toast('已从电脑同步最新参考资料库到手机', '✓', 2800);
    await this.renderKB(box);
   } catch (err) {
    toast(err?.message || '尚未配对电脑或未在同一 Wi-Fi，可先到“同步”页配对', '△', 4000);
    btn.disabled = false;
    btn.textContent = '从电脑同步资料';
   }
  });

  const doInstallCatalog = async (catId = 'all') => {
   if (isMobileUnconfigured()) {
    toast('手机离线模式无法在线下载官方大库，请先连接电脑同步或使用资料商城', '△', 3600);
    return;
   }
   try {
    toast('正在安装精选基础知识库并构建检索向量与知识脉络…', '◎');
    const r = await api.post('/api/kb/catalog/install', { catalog_id: catId });
    await this.app.chat.refreshMeta();
    toast(`已安装 ${r.installed_count} 套知识库（新增 ${r.docs_added} 篇核心资料，已自动生成知识脉络）`, '✓', 3600);
    await this.renderKB(box);
   } catch (err) {
    toast(err?.message || '安装知识库失败', '✕', 3600);
   }
  };

  box.querySelector('#btnKbOpenStore')?.addEventListener('click', (e) => {
   this.app.switchView('store', { fullView: true, tab: 'docs', returnView: 'studio_kb' }, e);
  });
  box.querySelector('#btnInstallAllCatalog')?.addEventListener('click', () => doInstallCatalog('all'));
  box.querySelectorAll('[data-install-cat]').forEach((btn) => {
   btn.onclick = () => doInstallCatalog(btn.dataset.installCat);
  });

  box.querySelectorAll('[data-jump-kb-graph]').forEach((btn) => {
   btn.onclick = () => this.app.switchView('graph', btn.dataset.jumpKbGraph);
  });

  box.querySelectorAll('[data-view-kb-docs]').forEach((btn) => {
   btn.onclick = async () => {
    const kbId = btn.dataset.viewKbDocs;
    const kbName = btn.dataset.kbName || '知识库';
    let docs = [];
    try {
     docs = (await api.get(`/api/kb/${encodeURIComponent(kbId)}/documents`)) || [];
    } catch (err) {
     toast(err?.message || '读取资料列表失败', '✕');
     return;
    }
    openModal({
     title: `知识库资料列表 · ${esc(kbName)} (${docs.length})`,
     width: 680,
     bodyHTML: docs.length
      ? `<div style="display:grid;gap:8px">
        ${docs
         .map(
          (d, dIdx) => `<div class="card" style="padding:10px 12px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
           <div style="min-width:0;flex:1 1 200px">
            <b style="font-size:13.5px" class="kw-break-anywhere">${esc(d.title)}</b>
            <div class="tiny mono" style="margin-top:3px">${d.chunk_count ?? 0} 个知识切块 · ${d.chars ?? 0} 字 · 来源 ${esc(d.source || '本地上传')}</div>
           </div>
           <div style="display:flex;gap:6px;flex-wrap:wrap;flex:none">
            ${d.text ? `<button type="button" class="btn sm" data-read-kb-doc-idx="${dIdx}">阅读原文</button>` : ''}
            <button type="button" class="btn sm ghost" data-open-doc-graph="${esc(d.title)}">脉络叠览 →</button>
            <button type="button" class="btn sm ghost danger" data-del-kb-doc="${esc(d.id)}" data-doc-title="${esc(d.title)}">删除</button>
           </div>
          </div>`
         )
         .join('')}
       </div>`
      : '<div class="tiny">该知识库下暂无文档。</div>',
     footHTML: '<button type="button" class="btn primary" id="btnCloseKbDocsModal">关闭</button>',
     onMount: (mRoot, close) => {
      mRoot.querySelector('#btnCloseKbDocsModal').onclick = close;
      mRoot.querySelectorAll('[data-read-kb-doc-idx]').forEach((rb) => {
       rb.onclick = () => {
        const docItem = docs[Number(rb.dataset.readKbDocIdx)];
        if (!docItem) return;
        openModal({
         title: docItem.title || '资料正文',
         width: 720,
         bodyHTML: `<div class="md-body" style="max-height:64vh;overflow:auto;line-height:1.75">${renderMarkdown(String(docItem.text || ''))}</div>`,
         footHTML: '<button type="button" class="btn primary" id="btnCloseKbDocReader">关闭</button>',
         onMount: (rRoot, rClose) => {
          rRoot.querySelector('#btnCloseKbDocReader').onclick = rClose;
         },
        });
       };
      });
      mRoot.querySelectorAll('[data-open-doc-graph]').forEach((ob) => {
       ob.onclick = () => {
        close();
        this.app.switchView('graph', ob.dataset.openDocGraph);
       };
      });
      mRoot.querySelectorAll('[data-del-kb-doc]').forEach((db) => {
       db.onclick = async () => {
        const docId = db.dataset.delKbDoc;
        const docTitle = db.dataset.docTitle || '该文档';
        db.disabled = true;
        try {
         if (isMobileUnconfigured()) {
          await deleteLocalKbDocOffline(docId);
         } else {
          await api.del(`/api/kb/documents/${encodeURIComponent(docId)}`);
         }
         db.closest('.card')?.remove();
         toast(`已删除文档《${docTitle}》`, '✓');
         await this.app.chat?.refreshMeta?.().catch(() => {});
         await this.renderKB(box);
        } catch (err) {
         db.disabled = false;
         toast(err.message || '删除文档失败', '✕');
        }
       };
      });
     },
    });
   };
  });

  if (this.focusKbId) {
   const targetId = this.focusKbId;
   const targetCard = Array.from(box.querySelectorAll('[data-kb-card]')).find((el) => el.dataset.kbCard === targetId);
   if (targetCard) {
    requestAnimationFrame(() => {
     targetCard.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
    const inlineHost = targetCard.querySelector('[data-kb-inline-docs]');
    if (inlineHost) {
     inlineHost.style.display = 'block';
     inlineHost.innerHTML = renderLoadingInlineHTML('正在载入该库已导入资料…');
     api
      .get(`/api/kb/${encodeURIComponent(targetId)}/documents`)
      .then((docs) => {
       if (!Array.isArray(docs) || !docs.length) {
        inlineHost.innerHTML = `<div class="tiny">该知识库当前暂无文档。</div>`;
        return;
       }
       inlineHost.innerHTML = `
        <div class="tiny" style="margin-bottom:6px;font-weight:600;color:var(--ink-2)">已定位收录文档（共 ${docs.length} 篇）：</div>
        <div style="display:grid;gap:5px;max-height:168px;overflow:auto">
         ${docs
          .slice(0, 8)
          .map(
           (d) => `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:5px 8px;border-radius:7px;background:var(--bg-subtle);font-size:12px">
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:500">${esc(d.title)}</span>
            <span class="tiny mono" style="flex:none">${d.chunk_count ?? 0} 块</span>
           </div>`
          )
          .join('')}
         ${docs.length > 8 ? `<div class="tiny">其余 ${docs.length - 8} 篇可点击上方“查看资料列表”展开全部。</div>` : ''}
        </div>
       `;
      })
      .catch(() => {
       inlineHost.style.display = 'none';
      });
    }
   }
  }

  box.querySelectorAll('[data-kb-sample-q]').forEach((chip) => {
   chip.onclick = () => {
    const inp = box.querySelector('#kbTestQ');
    if (inp) {
     inp.value = chip.dataset.kbSampleQ;
     box.querySelector('#btnTestKBSearch')?.click();
    }
   };
  });

  const doCreateKB = () => {
   openModal({
    title: '新建自定义参考知识库',
    width: 460,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <div>
       <div class="tiny" style="margin-bottom:4px">知识库名称 *</div>
       <input class="input" id="newKbNameInp" placeholder="例如：模拟电子技术讲义 / 操作系统笔记">
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">简要说明（可选）</div>
       <input class="input" id="newKbDescInp" placeholder="说明该知识库包含哪些课程或参考文档">
      </div>
     </div>
    `,
    footHTML: `<button type="button" class="btn primary" id="btnConfirmNewKB">创建知识库 →</button>`,
    onMount: (mRoot, close) => {
     const inp = mRoot.querySelector('#newKbNameInp');
     inp.focus();
     mRoot.querySelector('#btnConfirmNewKB').onclick = async () => {
      const name = inp.value.trim();
      if (!name) return;
      const desc = mRoot.querySelector('#newKbDescInp').value.trim();
      try {
       if (isMobileUnconfigured()) {
        await createLocalKbOffline(name, desc);
       } else {
        await api.post('/api/kb', {
         name,
         description: desc,
         contextual: false,
        });
       }
       close();
       await this.app.chat.refreshMeta();
       toast(`已创建知识库：${name}`, '✓');
       await this.renderKB(box);
      } catch (err) {
       toast(err?.message || '创建知识库失败', '✕');
      }
     };
    },
   });
  };
  const doBuildFromNotes = async () => {
   if (!isDesktopConnected()) {
    try {
     const [apiNotes, syncedNotes] = await Promise.all([
      api.get('/api/notes/list').catch(() => []),
      getLocalSyncedNotes().catch(() => []),
     ]);
     let rawLocalNotes = [];
     try {
      const parsed = JSON.parse(nativeStorageGet('kw_local_notes_v1') || '[]');
      if (Array.isArray(parsed)) rawLocalNotes = parsed;
     } catch {}
     const byPath = new Map();
     for (const n of [...(Array.isArray(syncedNotes) ? syncedNotes : []), ...(Array.isArray(apiNotes) ? apiNotes : []), ...rawLocalNotes]) {
      if (!n || !n.path) continue;
      const normP = String(n.path).replace(/\\/g, '/').replace(/^\/+/, '');
      if (!normP || n.archived) continue;
      // 严格遵守隐私目录边界：排除 _private/、_trash/、_memories/ 与冲突副本
      if (/^(?:_private|_trash|_memories)\//i.test(normP) || /\/(?:_private|_trash|_memories)\//i.test(normP) || /\.conflict/i.test(normP)) {
       continue;
      }
      byPath.set(normP, { ...(byPath.get(normP) || {}), ...n, path: normP });
     }
     const eligible = Array.from(byPath.values());
     if (!eligible.length) {
      toast('手机本机暂无可导入的公开笔记（已自动跳过 _private/ 私密目录）', '△', 3200);
      return;
     }
     const kb = await createLocalKbOffline('我的笔记参考库', '由本机笔记自动分块汇总（已排除 _private/ 私密目录）');
     let imported = 0;
     for (const n of eligible) {
      let txt = String(n.content || n.body || '').trim();
      if (!txt) {
       const detail = await api.get(`/api/notes/read?path=${encodeURIComponent(n.path)}`).catch(() => null);
       txt = String(detail?.content || detail?.body || '').trim();
      }
      if (!txt) continue;
      const baseTitle = n.title || n.path.split('/').pop().replace(/\.md$/i, '') || n.path;
      // 超长笔记按 2200 字分块写入本地 KB
      if (txt.length <= 2400) {
       await addLocalKbDocOffline(kb.id, kb.name, { title: baseTitle, text: txt, source: `vault:${n.path}` });
      } else {
       const paras = txt.split(/\n{2,}/);
       let buf = '';
       let part = 1;
       for (const p of paras) {
        if (buf.length + p.length > 2200 && buf.trim()) {
         await addLocalKbDocOffline(kb.id, kb.name, { title: `${baseTitle} (${part})`, text: buf.trim(), source: `vault:${n.path}` });
         part += 1;
         buf = p;
        } else {
         buf = buf ? `${buf}\n\n${p}` : p;
        }
       }
       if (buf.trim()) {
        await addLocalKbDocOffline(kb.id, kb.name, { title: part > 1 ? `${baseTitle} (${part})` : baseTitle, text: buf.trim(), source: `vault:${n.path}` });
       }
      }
      imported += 1;
     }
     await this.app.chat?.refreshMeta?.().catch(() => {});
     toast(`已从本机笔记导入 ${imported} 篇建立本地参考库（已自动排除私密目录）`, '✓', 3400);
     await this.renderKB(box);
    } catch (err) {
     toast(err?.message || '从本机笔记建库失败', '✕');
    }
    return;
   }
   try {
    const res = await api.post('/api/kb/from-notes', {});
    await this.app.chat.refreshMeta();
    toast(`已从笔记库导入 ${res.imported} 篇笔记建立知识库`, '✓');
    await this.renderKB(box);
   } catch (err) {
    toast(err.message || '笔记库暂无可导入内容，可先新建笔记或直接上传讲义', '△');
   }
  };

  box.querySelector('#btnCreateKB').onclick = doCreateKB;
  box.querySelector('#btnEmptyNewKB')?.addEventListener('click', doCreateKB);
  box.querySelector('#btnBuildKBFromNotes')?.addEventListener('click', doBuildFromNotes);
  box.querySelector('#btnEmptyBuildFromNotes')?.addEventListener('click', doBuildFromNotes);

  box.querySelectorAll('[data-del-kb]').forEach((b) => {
   b.onclick = async () => {
    try {
     if (isMobileUnconfigured()) {
      await deleteLocalKbOffline(b.dataset.delKb);
     } else {
      await api.del(`/api/kb/${b.dataset.delKb}`);
     }
     await this.app.chat.refreshMeta();
     toast('已删除知识库', '✓');
     await this.renderKB(box);
    } catch (err) {
     toast(err?.message || '删除知识库失败', '✕');
    }
   };
  });

  box.querySelectorAll('[data-upload-kb]').forEach((inp) => {
   inp.onchange = async () => {
    const file = inp.files?.[0];
    if (!file) return;
    try {
     if (isMobileUnconfigured()) {
      if (/\.(pdf|docx?|pptx?)$/i.test(file.name)) {
       toast('PDF/Office 文档解析需在电脑端完成，请先在电脑导入再同步到手机；手机离线支持直接导入 MD/TXT 文本', '△', 4500);
       inp.value = '';
       return;
      }
      const txt = await file.text();
      await addLocalKbDocOffline(inp.dataset.uploadKb, inp.dataset.kbName, {
       title: file.name,
       text: txt,
       source: `mobile:${file.name}`,
      });
      await this.app.chat.refreshMeta();
      toast(`已离线导入《${file.name}》`, '✓');
      await this.renderKB(box);
      return;
     }
     const fd = new FormData();
     fd.append('file', file);
     fd.append('title', file.name);
     toast(`正在解析切块并计算向量：${file.name}…`, '⊞');
     await api.upload(`/api/kb/${inp.dataset.uploadKb}/documents`, fd);
     await this.app.chat.refreshMeta();
     toast('文档入库完成', '✓');
     await this.renderKB(box);
    } catch (err) {
     toast(err?.message || '文档导入失败', '✕', 3800);
    } finally {
     inp.value = '';
    }
   };
  });

  box.querySelectorAll('[data-paste-kb]').forEach((btn) => {
   btn.onclick = () => {
    openModal({
     title: '粘贴教材/资料文本入库',
     width: 580,
     bodyHTML: `
      <input class="input" id="docTitleInp" placeholder="资料标题" style="margin-bottom:10px">
      <textarea class="textarea" id="docTextInp" rows="8" placeholder="粘贴正文…"></textarea>
     `,
     footHTML: `<button type="button" class="btn primary" id="doAddDoc">${isMobileUnconfigured() ? '保存到手机资料库 →' : '切块并建立索引 →'}</button>`,
     onMount: (mRoot, close) => {
      mRoot.querySelector('#doAddDoc').onclick = async () => {
       const title = mRoot.querySelector('#docTitleInp').value.trim() || '未命名资料';
       const text = mRoot.querySelector('#docTextInp').value || '';
       if (!text.trim()) {
        toast('请先粘贴正文内容', '△');
        return;
       }
       try {
        if (isMobileUnconfigured()) {
         await addLocalKbDocOffline(btn.dataset.pasteKb, btn.dataset.kbName, { title, text });
        } else {
         await api.post(`/api/kb/${btn.dataset.pasteKb}/documents`, { title, text });
        }
        await this.app.chat.refreshMeta();
        close();
        toast(isMobileUnconfigured() ? '资料已保存到手机离线库' : '资料已解析并建立索引', '✓');
        await this.renderKB(box);
       } catch (err) {
        toast(err?.message || '保存资料失败', '✕');
       }
      };
     },
    });
   };
  });

  box.querySelector('#btnTestKBSearch').onclick = async () => {
   const q = box.querySelector('#kbTestQ').value.trim();
   let resp;
   try {
    resp = isMobileUnconfigured()
     ? await searchLocalKbOffline(q, { k: 6, includeNotes: true })
     : await api.post('/api/kb/search', { query: q, k: 6, include_notes: true });
   } catch {
    resp = await searchLocalKbOffline(q, { k: 6, includeNotes: true });
   }
   const hits = resp.results || resp || [];
   const fallbackBanner = resp.fallback_mode
    ? `<div class="callout-box" style="margin:6px 0 10px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
       <span>${hits.length ? `未配置资料知识库，已在笔记/记忆中找到 ${hits.length} 条相关内容：` : '当前未配置资料知识库，笔记与记忆中也暂无匹配内容。'}</span>
       <div style="display:flex;gap:6px">
        <button type="button" class="btn sm" id="btnFbNewKB">导入讲义</button>
        <button type="button" class="btn sm primary" id="btnFbFromNotes">从笔记库一键建库</button>
       </div>
      </div>`
    : '';

   const itemsHTML = hits
    .map((h, i) => {
     const isNote = h.source_type === 'note';
     const isMem = h.source_type === 'memory';
     const jumpBtn = isNote
      ? `<button type="button" class="btn sm ghost" data-kb-jump-note="${esc(h.ref || h.title)}">打开笔记 →</button>`
      : isMem
      ? `<button type="button" class="btn sm ghost" data-kb-jump-mem="1">查看记忆 →</button>`
      : '';
     return `<div style="padding:8px 0;border-bottom:1px dashed var(--line);font-size:13px">
      <div class="row-between">
       <div><span class="mono" style="color:var(--accent)">#${i + 1}</span> <b>${esc(h.title)}</b> <span class="chip">${esc(isNote ? '笔记' : isMem ? '学习记忆' : h.source_type || '资料')}</span></div>
       ${jumpBtn}
      </div>
      <div class="tiny" style="margin-top:3px">${esc(h.text)}</div>
     </div>`;
    })
    .join('');

   const outEl = box.querySelector('#kbSearchOut');
   outEl.innerHTML = fallbackBanner + (itemsHTML || '<div class="tiny">无匹配片段，试试换个关键词，或先导入讲义/从笔记库一键建库。</div>');
   outEl.querySelector('#btnFbNewKB')?.addEventListener('click', doCreateKB);
   outEl.querySelector('#btnFbFromNotes')?.addEventListener('click', doBuildFromNotes);
   outEl.querySelectorAll('[data-kb-jump-note]').forEach((b) => {
    b.onclick = () => this.app.openNoteByPath(b.dataset.kbJumpNote);
   });
   outEl.querySelectorAll('[data-kb-jump-mem]').forEach((b) => {
    b.onclick = () => this.show('memlab');
   });
  };
 }

}

export function attachStudioHarnessPanel(proto) {
 composeControllerMethods(proto, _StudioHarnessPanel, 'StudioHarnessPanel');
}
