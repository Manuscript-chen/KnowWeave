/* 笔记库子模块：局部知识网叠览画布 / 批量目录整理弹窗 / 置顶归档移动重命名删除菜单 / [[双链]] 与 #标签 自动补全 */
import { api, isDesktopConnected, isMobileUnconfigured } from './api.js?v=84';
import { getUiLang } from './i18n.js?v=84';
import { esc, toast, openModal, openPopover, composeControllerMethods } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';
import { pruneRecentNoteItems } from './shortcuts.js?v=84';
import { recordLocalDeletedNoteForSync, saveLocalDraftNoteForSync } from './sync_manager.js?v=84';

const _NOTE_IMPORT_EXT_RE = /\.(?:md|markdown|txt|docx|pdf|html|htm|csv|json|canvas|zip)$/i;
const _NOTE_IMPORT_IMG_RE = /\.(?:png|jpg|jpeg|webp|gif)$/i;
const _NOTE_IMPORT_TEXT_EXT_RE = /\.(?:md|markdown|txt)$/i;
const _NOTE_IMPORT_IGNORE_SEG_RE = /(?:^|\/)(?:\.[^/]+|__MACOSX|node_modules)(?:\/|$)/i;
const _NOTE_IMPORT_IGNORE_NAME_RE = /^(?:\.ds_store|thumbs\.db|desktop\.ini)$/i;
const _NOTE_IMPORT_WRAPPER_RE = /^(?:知识库|笔记库|资料库|我的知识库|本地知识库|导入笔记|学习笔记|vault|obsidian|notes|knowledge|kb)$/i;

function _formatImportBytes(n) {
 const v = Number(n) || 0;
 if (v < 1024) return `${v} B`;
 if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`;
 return `${(v / (1024 * 1024)).toFixed(2)} MB`;
}

async function _collectDroppedEntries(dataTransfer) {
 const out = [];
 const dtItems = Array.from(dataTransfer?.items || []);
 const walkEntry = async (entry, prefix = '') => {
  if (!entry) return;
  if (entry.isFile) {
   await new Promise((resolve) => {
    entry.file(
     (file) => {
      if (file) {
       const rel = prefix ? `${prefix}/${file.name}` : file.name;
       out.push({ file, relPath: rel });
      }
      resolve();
     },
     () => resolve()
    );
   });
   return;
  }
  if (entry.isDirectory) {
   const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
   const reader = entry.createReader();
   const readBatch = () =>
    new Promise((resolve) => {
     reader.readEntries(
      (entries) => resolve(entries || []),
      () => resolve([])
     );
    });
   let batch = await readBatch();
   while (batch.length) {
    for (const child of batch) {
     await walkEntry(child, nextPrefix);
    }
    batch = await readBatch();
   }
  }
 };

 const hasEntries = dtItems.some((it) => typeof it.webkitGetAsEntry === 'function');
 if (hasEntries) {
  for (const it of dtItems) {
   if (it.kind !== 'file') continue;
   const entry = it.webkitGetAsEntry?.();
   if (entry) {
    await walkEntry(entry, '');
   } else {
    const f = it.getAsFile?.();
    if (f) out.push({ file: f, relPath: f.webkitRelativePath || f.name });
   }
  }
  return out;
 }
 for (const f of Array.from(dataTransfer?.files || [])) {
  if (f) out.push({ file: f, relPath: f.webkitRelativePath || f.name });
 }
 return out;
}

export function buildLineDiffComparison(draftText, diskText) {
 const aLines = String(draftText ?? '').replace(/\r\n/g, '\n').split('\n');
 const bLines = String(diskText ?? '').replace(/\r\n/g, '\n').split('\n');
 const maxLen = Math.max(aLines.length, bLines.length);
 const draftRows = [];
 const diskRows = [];
 let changedCount = 0;

 for (let i = 0; i < maxLen; i++) {
  const hasA = i < aLines.length;
  const hasB = i < bLines.length;
  const a = hasA ? aLines[i] : '';
  const b = hasB ? bLines[i] : '';
  const same = hasA && hasB && a === b;
  if (!same) changedCount++;
  draftRows.push({
   line: hasA ? i + 1 : '',
   text: a,
   state: !hasA ? 'empty' : same ? 'equal' : hasB ? 'changed' : 'added',
  });
  diskRows.push({
   line: hasB ? i + 1 : '',
   text: b,
   state: !hasB ? 'empty' : same ? 'equal' : hasA ? 'changed' : 'added',
  });
 }
 return { draftRows, diskRows, changedCount, draftLineCount: aLines.length, diskLineCount: bLines.length };
}

class _NotesPanels {
 mountMiniGraphOverlay() {
  const cv = this.root.querySelector('#vaultMiniGraphCanvas');
  if (!cv) return;
  const dpr = Math.min(devicePixelRatio || 1, 2);
  const rect = cv.getBoundingClientRect();
  const w = Math.max(240, rect.width || 310);
  const h = Math.max(150, rect.height || 180);
  cv.width = Math.round(w * dpr);
  cv.height = Math.round(h * dpr);
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const rawNodes = (this.noteSubgraph?.nodes || []).slice(0, 14);
  const rawLinks = this.noteSubgraph?.links || [];
  const cx = w / 2;
  const cy = h / 2;

  const centers = rawNodes.filter((n) => n.is_current_note);
  const others = rawNodes.filter((n) => !n.is_current_note);
  const positioned = [];
  const byId = new Map();

  centers.forEach((n, idx) => {
   const ang = (idx / Math.max(1, centers.length)) * Math.PI * 2 - Math.PI / 2;
   const rr = centers.length === 1 ? 0 : Math.min(w, h) * 0.16;
   const item = { ...n, x: cx + Math.cos(ang) * rr, y: cy + Math.sin(ang) * rr, r: idx === 0 ? 10 : 7.5 };
   positioned.push(item);
   byId.set(n.id, item);
  });
  others.forEach((n, idx) => {
   const ang = (idx / Math.max(1, others.length)) * Math.PI * 2 - Math.PI / 3;
   const rx = w * 0.36;
   const ry = h * 0.35;
   const item = { ...n, x: cx + Math.cos(ang) * rx, y: cy + Math.sin(ang) * ry, r: 6.8 };
   positioned.push(item);
   byId.set(n.id, item);
  });

  let hoverId = null;
  const draw = () => {
   const cs = getComputedStyle(document.documentElement);
   const ink = cs.getPropertyValue('--ink').trim() || '#1a1d24';
   const ink3 = cs.getPropertyValue('--ink-3').trim() || '#868d9b';
   const accent = cs.getPropertyValue('--accent').trim() || '#4f46e5';
   const lineCol = cs.getPropertyValue('--line-2').trim() || 'rgba(130,138,155,0.32)';

   ctx.clearRect(0, 0, w, h);
   if (!positioned.length) {
    ctx.fillStyle = ink3;
    ctx.font = '12px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('保存笔记后将自动在此长出知识脉络节点', cx, cy);
    return;
   }

   // 连边
   for (const l of rawLinks) {
    const a = byId.get(l.src);
    const b = byId.get(l.dst);
    if (!a || !b) continue;
    const hi = hoverId && (a.id === hoverId || b.id === hoverId);
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.strokeStyle = hi ? accent : lineCol;
    ctx.lineWidth = hi ? 1.5 : 1.05;
    ctx.stroke();
   }

   // 节点
   for (const nd of positioned) {
    const isHi = nd.id === hoverId;
    const isMain = nd.is_current_note;
    if (isMain || isHi) {
     ctx.beginPath();
     ctx.arc(nd.x, nd.y, nd.r + 4, 0, Math.PI * 2);
     ctx.strokeStyle = accent;
     ctx.globalAlpha = isHi ? 0.55 : 0.28;
     ctx.lineWidth = 1.3;
     ctx.stroke();
     ctx.globalAlpha = 1;
    }
    ctx.beginPath();
    ctx.arc(nd.x, nd.y, nd.r, 0, Math.PI * 2);
    ctx.fillStyle = isMain ? accent : cs.getPropertyValue('--bg-elev').trim() || '#ffffff';
    ctx.fill();
    ctx.strokeStyle = isMain || isHi ? accent : ink3;
    ctx.lineWidth = 1.4;
    ctx.stroke();

    const label = String(nd.name || '').slice(0, 11);
    ctx.font = `${isMain ? '600 ' : ''}11.5px system-ui, sans-serif`;
    ctx.textAlign = 'center';
    ctx.fillStyle = isMain || isHi ? ink : ink3;
    ctx.fillText(label, nd.x, nd.y + nd.r + 13);
   }
  };
  draw();

  const hitAt = (ox, oy) =>
   positioned.find((nd) => Math.hypot(nd.x - ox, nd.y - oy) <= nd.r + 8) || null;

  cv.onpointermove = (e) => {
   const hit = hitAt(e.offsetX, e.offsetY);
   const nextId = hit ? hit.id : null;
   cv.style.cursor = hit ? 'pointer' : 'default';
   if (nextId !== hoverId) {
    hoverId = nextId;
    draw();
   }
  };
  cv.onclick = async (e) => {
   const hit = hitAt(e.offsetX, e.offsetY);
   if (!hit) return;
   if (hit.note_path && hit.note_path !== this.currentPath) {
    await this.loadNote(hit.note_path);
   } else {
    await this.app.switchView('graph', hit.id);
   }
  };
 }


 async openOrganizeModal(preselectPath = null, initialTab = 'audit') {
  let activeTab = initialTab === 'organize' || initialTab === 'autolink' ? initialTab : 'audit';
  let auditData = null;
  let useAiRunning = false;
  let showAllOrgRows = Boolean(preselectPath);
  let lastResultMsg = '';

  const fetchAudit = async (useAi = false) => {
   try {
    return await api.post('/api/notes/ai-audit', { use_ai: Boolean(useAi), scope_folder: '', limit: 120 });
   } catch {
    let plan = { items: [], folders: this.folders || [] };
    try {
     plan = await api.post('/api/notes/organize-plan', { only_root: false });
    } catch {}
    return {
     ok: true,
     ai_used: false,
     summary: {
      total_notes: (plan.items || []).length,
      resolved_links: 0,
      broken_links: 0,
      fixable_broken_count: 0,
      missing_targets_count: 0,
      unlinked_mentions_count: 0,
      hub_tag_count: 0,
      noise_tags_count: 0,
      missing_subject_count: 0,
      missing_subject_by_subj: {},
      stub_notes_count: 0,
      organize_changed_count: (plan.items || []).filter((x) => x.changed).length,
      graph_health_score: 0,
      isolated_concepts_count: 0,
     },
     broken_links: { fixable: [], missing_targets: [] },
     corrections: { noise_tags: [], missing_subjects: [], stub_notes: [] },
     auto_links: { unlinked_mentions: [], hub_tag_candidates: [], graph_ops: [] },
     organize: { items: plan.items || [], changed_count: 0, folder_ops: [], folders: plan.folders || this.folders || [] },
    };
   }
  };

  auditData = await fetchAudit(false);

  openModal({
   title: '笔记体检与整理',
   width: 740,
   bodyHTML: `<div id="kwVaultWorkbenchRoot" class="kw-vault-wb-wrap"></div>`,
   footHTML: `
    <button type="button" class="btn sm ghost" id="btnWbRunAi" title="调用已配置模型分析语义断链、跨篇关联与归类" style="margin-right:auto">${ICONS.sparkles}<span>AI 深度分析</span></button>
    <button type="button" class="btn ghost" id="btnCancelOrg">关闭</button>
    <button type="button" class="btn primary" id="btnConfirmOrg">执行已勾选项</button>
   `,
   onMount: (mRoot, close) => {
    const wbRoot = mRoot.querySelector('#kwVaultWorkbenchRoot');
    const confirmBtn = mRoot.querySelector('#btnConfirmOrg');
    const aiBtn = mRoot.querySelector('#btnWbRunAi');
    mRoot.querySelector('#btnCancelOrg').onclick = close;

    const buildAuditOps = () => {
     const s = auditData?.summary || {};
     const fixable = auditData?.broken_links?.fixable || [];
     const noise = auditData?.corrections?.noise_tags || [];
     const subjs = auditData?.corrections?.missing_subjects || [];
     const noiseTotal = Number(s.noise_tags_count || noise.length);
     const subjTotal = Number(s.missing_subject_count || subjs.length);
     const subjDist = s.missing_subject_by_subj || {};
     const ops = [
      ...fixable.map((it) => ({
       ...it,
       _cat: '断链纠偏',
       _title: `${it.src_title}：[[${it.old_target}]] → [[${it.suggested_target}]]`,
       _sub: it.src,
       _defaultChecked: true,
      })),
     ];
     if (noiseTotal > 6) {
      ops.push({
       op: 'batch_clean_noise_tags',
       scope_folder: '',
       _cat: '批量清噪',
       _title: `一键清理全库 ${noiseTotal} 篇笔记中的噪点标签`,
       _sub: `示例：${noise.slice(0, 3).map((x) => `${x.title}(${(x.bad_tags || []).slice(0, 2).map((t) => '#' + t).join(' ')})`).join('、')}`,
       _defaultChecked: true,
      });
     } else {
      ops.push(
       ...noise.map((it) => ({
        ...it,
        _cat: '清理噪点',
        _title: `${it.title}（移除 ${(it.bad_tags || []).map((t) => '#' + t).join(' ')}）`,
        _sub: it.path,
        _defaultChecked: true,
       }))
      );
     }
     if (subjTotal > 6) {
      const distStr = Object.entries(subjDist)
       .slice(0, 4)
       .map(([k, v]) => `${k} ${v} 篇`)
       .join(' · ');
      ops.push({
       op: 'batch_set_subject',
       scope_folder: '',
       _cat: '批量补学科',
       _title: `一键为全库 ${subjTotal} 篇未设学科笔记补齐学科归属`,
       _sub: distStr || '按目录层级与内容自动归类，消除知识网未分类节点',
       _defaultChecked: true,
      });
     } else {
      ops.push(
       ...subjs.map((it) => ({
        ...it,
        _cat: '补齐学科',
        _title: `${it.title} → ${it.suggested_subject}`,
        _sub: it.path,
        _defaultChecked: true,
       }))
      );
     }
     return ops;
    };

    const buildLinkOps = () => {
     const mentions = auditData?.auto_links?.unlinked_mentions || [];
     const hubs = auditData?.auto_links?.hub_tag_candidates || [];
     const gOps = auditData?.auto_links?.graph_ops || [];
     return [
      ...mentions.map((it) => ({
       ...it,
       _cat: '自动双链',
       _title: `${it.src_title} → [[${it.target_title}]]`,
       _sub: `L${it.line || 1} · ${it.context || ''}`,
       _defaultChecked: true,
      })),
      ...hubs.map((it) => ({
       ...it,
       _cat: '枢纽入图',
       _title: `${it.title}  #${it.suggested_tag}`,
       _sub: `被 ${it.refs || 2} 篇笔记引用 · ${it.path}`,
       _defaultChecked: true,
      })),
      ...gOps.map((it) => ({
       ...it,
       _cat: 'AI 关联',
       _title: it.op === 'merge_tags' ? `合并标签：${it.drop_name} → ${it.keep_name}` : `${it.src_name || it.src_id || ''} → ${it.dst_name || it.dst_id || ''}`,
       _sub: it.reason || '',
       _defaultChecked: true,
      })),
     ];
    };

    const renderWorkbench = () => {
     const s = auditData?.summary || {};
     const auditOps = buildAuditOps();
     const linkOps = buildLinkOps();
     const missingTargets = auditData?.broken_links?.missing_targets || [];
     const stubs = auditData?.corrections?.stub_notes || [];
     const orgItems = auditData?.organize?.items || [];
     const looseItems = orgItems.filter((it) => Boolean(it.changed));
     const folderOps = auditData?.organize?.folder_ops || [];
     const visibleOrgItems = showAllOrgRows ? orgItems.slice(0, 100) : looseItems.slice(0, 80);
     const topFolders = Array.from(
      new Set(
       (auditData?.organize?.folders || [])
        .map((f) => String(f || '').split('/')[0])
        .filter(Boolean)
      )
     ).slice(0, 6);

     wbRoot.innerHTML = `
      <div class="kw-vault-kpi-strip">
       <span><b class="mono">${s.total_notes || 0}</b> 篇笔记</span>
       <span class="kw-kpi-dot">·</span>
       <span><b class="mono">${s.resolved_links || 0}</b> 条双链</span>
       <span class="kw-kpi-dot">·</span>
       <span class="${(s.broken_links || 0) > 0 ? 'is-warn' : ''}"><b class="mono">${s.broken_links || 0}</b> 处断链</span>
       <span class="kw-kpi-dot">·</span>
       <span><b class="mono">${(s.unlinked_mentions_count || 0) + (s.hub_tag_count || 0)}</b> 项可补链</span>
       <span class="kw-kpi-dot">·</span>
       <span>健康度 <b class="mono">${s.graph_health_score || 0}</b></span>
      </div>

      ${
       lastResultMsg
        ? `<div class="kw-vault-done-banner"><span>✓</span><span>${esc(lastResultMsg)}</span></div>`
        : ''
      }

      <div class="row-between" style="gap:8px;flex-wrap:wrap">
       <div class="seg" id="kwWbTabSeg">
        <button type="button" data-wbtab="audit" class="${activeTab === 'audit' ? 'on' : ''}">体检与纠错${auditOps.length ? ` (${auditOps.length})` : ''}</button>
        <button type="button" data-wbtab="autolink" class="${activeTab === 'autolink' ? 'on' : ''}">自动链接${linkOps.length ? ` (${linkOps.length})` : ''}</button>
        <button type="button" data-wbtab="organize" class="${activeTab === 'organize' ? 'on' : ''}">目录收纳${(folderOps.length + looseItems.length) ? ` (${folderOps.length + looseItems.length})` : ''}</button>
       </div>
       <button type="button" class="btn sm ghost" id="btnWbRescanSync" title="重新解析全库双链并同步知识网">${ICONS.refresh}<span>重扫同步</span></button>
      </div>

      ${
       activeTab === 'audit'
        ? `
         ${
          auditOps.length
           ? `<div class="row-between" style="gap:8px">
               <span class="tiny" style="color:var(--ink-3)">已发现 ${auditOps.length} 项可直接修复项（执行后自动重算全库双链）</span>
               <div style="display:flex;gap:8px">
                <button type="button" class="kw-text-link tiny" id="btnWbCheckAll">全选</button>
                <button type="button" class="kw-text-link tiny" id="btnWbCheckNone">清空</button>
               </div>
              </div>
              <div class="kw-vault-audit-list" id="kwWbAuditList">
               ${auditOps
                .map(
                 (it, idx) => `<label class="kw-vault-audit-row">
                  <input type="checkbox" data-wb-op="${idx}" ${it._defaultChecked ? 'checked' : ''}>
                  <span class="chip" style="flex:none">${esc(it._cat)}</span>
                  <div style="min-width:0;flex:1">
                   <div class="kw-vault-audit-title">${esc(it._title)}</div>
                   <div class="tiny kw-vault-audit-sub">${esc(it._sub)}</div>
                  </div>
                 </label>`
                )
                .join('')}
              </div>`
           : `<div class="kw-vault-clean-box">
               <div style="font-weight:600;font-size:13.5px">当前无可自动修复的断链、噪点标签或缺失学科</div>
               <div class="tiny" style="color:var(--ink-3);margin-top:3px">可切到「自动链接」发现正文未建双链，或点左下角「AI 深度分析」。</div>
              </div>`
         }
         ${
          missingTargets.length
           ? `<details class="kw-vault-fold-note">
               <summary class="tiny">另有 ${missingTargets.length} 类目标文件尚未导入（共 ${s.broken_links || 0} 处断链，点此查看）</summary>
               <div class="tiny" style="margin-top:6px;line-height:1.6;color:var(--ink-2)">
                高频缺失目标：${missingTargets.slice(0, 8).map((m) => `<code class="mono">[[${esc(m.target)}]]</code>(${m.ref_count})`).join('、')}。补齐原文件夹导入后将自动接通。
               </div>
              </details>`
           : ''
         }
         ${
          stubs.length
           ? `<div class="tiny" style="color:var(--ink-3)">另有 ${stubs.length} 篇极短笔记（≤40 字节）：${stubs.slice(0, 4).map((x) => `<code class="mono">${esc(x.path)}</code>`).join('、')}</div>`
           : ''
         }
        `
        : activeTab === 'autolink'
        ? `
         ${
          linkOps.length
           ? `<div class="row-between" style="gap:8px">
               <span class="tiny" style="color:var(--ink-3)">高置信度补双链与高被引枢纽入图提案（自动跳过代码块与已有链接）</span>
               <div style="display:flex;gap:8px">
                <button type="button" class="kw-text-link tiny" id="btnWbCheckAll">全选</button>
                <button type="button" class="kw-text-link tiny" id="btnWbCheckNone">清空</button>
               </div>
              </div>
              <div class="kw-vault-audit-list" id="kwWbLinkList">
               ${linkOps
                .map(
                 (it, idx) => `<label class="kw-vault-audit-row">
                  <input type="checkbox" data-wb-op="${idx}" ${it._defaultChecked ? 'checked' : ''}>
                  <span class="chip" style="flex:none">${esc(it._cat)}</span>
                  <div style="min-width:0;flex:1">
                   <div class="kw-vault-audit-title">${esc(it._title)}</div>
                   <div class="tiny kw-vault-audit-sub">${esc(it._sub)}</div>
                  </div>
                 </label>`
                )
                .join('')}
              </div>`
           : `<div class="kw-vault-clean-box">
               <div style="font-weight:600;font-size:13.5px">当前正文双链已较完整</div>
               <div class="tiny" style="color:var(--ink-3);margin-top:3px">可点击左下角「AI 深度分析」发掘更多跨学科关联。</div>
              </div>`
         }
        `
        : `
         ${
          folderOps.length
           ? `<div class="kw-vault-sec-block">
               <div class="row-between" style="gap:8px;margin-bottom:6px">
                <span style="font-weight:600;font-size:12.5px">目录清理与去重（${folderOps.length} 项）</span>
                <div style="display:flex;gap:8px">
                 <button type="button" class="kw-text-link tiny" id="btnOrgFopAll">全选</button>
                 <button type="button" class="kw-text-link tiny" id="btnOrgFopNone">清空</button>
                </div>
               </div>
               <div class="kw-vault-audit-list" style="max-height:190px">
                ${folderOps
                 .map((fop, fi) => {
                  const cat = fop.op === 'delete_empty_folder' ? '清理空目录' : fop.op === 'unwrap_folder' ? '去外层嵌套' : '回收重复副本';
                  const title =
                   fop.op === 'delete_empty_folder'
                    ? `删除空目录：${fop.folder}`
                    : fop.op === 'unwrap_folder'
                    ? `${fop.src_folder} → ${fop.target_folder}`
                    : `回收重复副本：${fop.drop_path}`;
                  return `<label class="kw-vault-audit-row">
                    <input type="checkbox" data-org-fop="${fi}" checked>
                    <span class="chip" style="flex:none">${esc(cat)}</span>
                    <div style="min-width:0;flex:1">
                     <div class="kw-vault-audit-title">${esc(title)}</div>
                     <div class="tiny kw-vault-audit-sub">${esc(fop.reason || '')}</div>
                    </div>
                   </label>`;
                 })
                 .join('')}
               </div>
              </div>`
           : ''
         }
         ${
          visibleOrgItems.length
           ? `<div class="kw-vault-sec-block">
               <div class="row-between" style="gap:8px;margin-bottom:6px;flex-wrap:wrap">
                <span style="font-weight:600;font-size:12.5px">${showAllOrgRows ? `手动调整目录（显示前 ${visibleOrgItems.length} / ${orgItems.length} 篇）` : `散乱待归位笔记（${looseItems.length} 篇）`}</span>
                <div style="display:flex;gap:8px;align-items:center">
                 ${orgItems.length > looseItems.length ? `<button type="button" class="kw-text-link tiny" id="btnOrgToggleAllRows">${showAllOrgRows ? '仅看需调整项' : `查看全部 (${orgItems.length})`}</button>` : ''}
                 <button type="button" class="kw-text-link tiny" id="btnOrgSelectRoot">勾选根目录</button>
                </div>
               </div>
               <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px">
                <input class="input" id="orgBulkFolderInp" style="flex:1;min-width:170px;height:30px;font-size:12.5px" placeholder="批量指定目标目录（如 数学建模）">
                <button type="button" class="btn sm" id="btnOrgApplyBulkToChecked">填入已勾选</button>
                ${topFolders.map((f) => `<button type="button" class="chip" style="cursor:pointer" data-org-quick-f="${esc(f)}">${esc(f)}</button>`).join('')}
               </div>
               <div class="kw-vault-audit-list" id="orgRowsList" style="max-height:240px">
                ${visibleOrgItems
                 .map((it, idx) => {
                  const checked = preselectPath ? it.path === preselectPath : it.changed;
                  return `<div class="kw-vault-org-row">
                   <input type="checkbox" data-org-chk="${idx}" data-is-root="${it.current_folder === '根目录' ? '1' : '0'}" data-is-changed="${it.changed ? '1' : '0'}" ${checked ? 'checked' : ''}>
                   <div style="min-width:0">
                    <div class="kw-vault-audit-title" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(it.title)}</div>
                    <div class="tiny kw-vault-audit-sub">当前：${esc(it.current_folder)}</div>
                   </div>
                   <input class="input" data-org-target="${idx}" data-org-path="${esc(it.path)}" value="${esc(it.suggested_folder)}" placeholder="目标文件夹" style="height:28px;font-size:12px">
                  </div>`;
                 })
                 .join('')}
               </div>
              </div>`
           : `<div class="kw-vault-clean-box">
               <div style="font-weight:600;font-size:13px">${folderOps.length ? '其余笔记均已在结构化目录中，勾选上方清理项即可完成整理' : '所有笔记均已整齐收纳在多级目录中'}</div>
               ${orgItems.length ? `<button type="button" class="kw-text-link tiny" id="btnOrgToggleAllRows" style="margin-top:4px">手动调整已有目录中的笔记 (${orgItems.length})</button>` : ''}
              </div>`
         }
        `
      }
     `;

     if (confirmBtn) {
      const canAct =
       activeTab === 'audit'
        ? auditOps.length > 0
        : activeTab === 'autolink'
        ? linkOps.length > 0
        : folderOps.length > 0 || visibleOrgItems.length > 0;
      confirmBtn.disabled = !canAct;
      confirmBtn.textContent =
       activeTab === 'audit'
        ? `执行已勾选项${auditOps.length ? ` (${auditOps.length})` : ''}`
        : activeTab === 'autolink'
        ? `写入双链与入图${linkOps.length ? ` (${linkOps.length})` : ''}`
        : folderOps.length > 0 && !visibleOrgItems.length
        ? `执行目录清理 (${folderOps.length})`
        : '执行已勾选收纳 →';
     }

     wbRoot.querySelectorAll('#kwWbTabSeg [data-wbtab]').forEach((b) => {
      b.onclick = () => {
       activeTab = b.dataset.wbtab;
       renderWorkbench();
      };
     });

     wbRoot.querySelector('#btnOrgToggleAllRows')?.addEventListener('click', () => {
      showAllOrgRows = !showAllOrgRows;
      renderWorkbench();
     });

     wbRoot.querySelector('#btnWbCheckAll')?.addEventListener('click', () => {
      wbRoot.querySelectorAll('[data-wb-op]').forEach((cb) => { cb.checked = true; });
     });
     wbRoot.querySelector('#btnWbCheckNone')?.addEventListener('click', () => {
      wbRoot.querySelectorAll('[data-wb-op]').forEach((cb) => { cb.checked = false; });
     });

     wbRoot.querySelector('#btnWbRescanSync')?.addEventListener('click', async (ev) => {
      const btn = ev.currentTarget;
      btn.disabled = true;
      try {
       await api.post('/api/notes/ai-apply', { ops: [{ op: 'rescan_and_sync' }], sync_graph: true });
       lastResultMsg = '已完成全库重扫、双链重算与知识网同步';
       auditData = await fetchAudit(false);
       renderWorkbench();
       await this.show(this.currentPath);
      } catch (err) {
       toast(err?.message || '全库重扫失败', '✕');
      } finally {
       btn.disabled = false;
      }
     });

     const bulkInp = wbRoot.querySelector('#orgBulkFolderInp');
     wbRoot.querySelectorAll('[data-org-quick-f]').forEach((ch) => {
      ch.onclick = () => { if (bulkInp) bulkInp.value = ch.dataset.orgQuickF; };
     });
     wbRoot.querySelector('#btnOrgApplyBulkToChecked')?.addEventListener('click', () => {
      const val = bulkInp?.value?.trim() ?? '';
      if (!val) {
       toast('请先输入或点选文件夹名称', '△');
       return;
      }
      wbRoot.querySelectorAll('[data-org-chk]').forEach((cb) => {
       if (cb.checked) {
        const inp = wbRoot.querySelector(`[data-org-target="${cb.dataset.orgChk}"]`);
        if (inp) inp.value = val;
       }
      });
      toast(`已将勾选笔记的目标目录设为 ${val}`, '✓');
     });
     wbRoot.querySelector('#btnOrgSelectRoot')?.addEventListener('click', () => {
      wbRoot.querySelectorAll('[data-org-chk]').forEach((cb) => { cb.checked = cb.dataset.isRoot === '1'; });
     });
     wbRoot.querySelector('#btnOrgFopAll')?.addEventListener('click', () => {
      wbRoot.querySelectorAll('[data-org-fop]').forEach((cb) => { cb.checked = true; });
     });
     wbRoot.querySelector('#btnOrgFopNone')?.addEventListener('click', () => {
      wbRoot.querySelectorAll('[data-org-fop]').forEach((cb) => { cb.checked = false; });
     });
    };

    if (aiBtn) {
     aiBtn.onclick = async () => {
      if (useAiRunning) return;
      useAiRunning = true;
      aiBtn.disabled = true;
      const origHtml = aiBtn.innerHTML;
      aiBtn.textContent = 'AI 分析中…';
      try {
       auditData = await fetchAudit(true);
       const modelLbl = auditData?.ai_model ? `（${auditData.ai_model}）` : '';
       lastResultMsg = auditData?.ai_used
        ? `已由内置 AI${modelLbl}补充语义断链与图谱建议`
        : auditData?.ai_error
          ? `内置 AI${modelLbl}调用未成功，已保留规则体检结果`
          : `规则体检已覆盖当前主要问题${modelLbl}`;
       renderWorkbench();
      } catch (err) {
       toast(err?.message || 'AI 深度分析失败', '✕');
      } finally {
       useAiRunning = false;
       aiBtn.disabled = false;
       aiBtn.innerHTML = origHtml;
      }
     };
    }

    confirmBtn.onclick = async () => {
     if (confirmBtn.disabled) return;
     if (activeTab === 'organize') {
      const folderOpsAll = auditData?.organize?.folder_ops || [];
      const selectedFolderOps = [];
      wbRoot.querySelectorAll('[data-org-fop]').forEach((cb) => {
       if (!cb.checked) return;
       const idx = Number(cb.dataset.orgFop);
       if (Number.isInteger(idx) && folderOpsAll[idx]) {
        selectedFolderOps.push(folderOpsAll[idx]);
       }
      });
      const moves = [];
      wbRoot.querySelectorAll('[data-org-chk]').forEach((cb) => {
       if (!cb.checked) return;
       const inp = wbRoot.querySelector(`[data-org-target="${cb.dataset.orgChk}"]`);
       if (inp) moves.push({ path: inp.dataset.orgPath, target_folder: inp.value.trim() });
      });
      if (!moves.length && !selectedFolderOps.length) {
       toast('请至少勾选一项目录清理或需要收纳的笔记', '△');
       return;
      }
      confirmBtn.disabled = true;
      confirmBtn.textContent = '正在整理…';
      try {
       let cleanedCnt = 0;
       if (selectedFolderOps.length) {
        const fRes = await api.post('/api/notes/ai-apply', { ops: selectedFolderOps, sync_graph: !moves.length });
        cleanedCnt = Number(fRes?.applied_count || 0);
       }
       let movedCnt = 0;
       let nextPick = this.currentPath;
       if (moves.length) {
        const res = await api.post('/api/notes/organize-apply', { moves });
        movedCnt = Number(res?.count || 0);
        nextPick =
         res.moved?.find((m) => m.old_path === this.currentPath)?.new_path ||
         res.moved?.[0]?.new_path ||
         this.currentPath;
       }
       const parts = [];
       if (cleanedCnt > 0) parts.push(`目录清理与去重 ${cleanedCnt} 项`);
       if (movedCnt > 0) parts.push(`收纳笔记 ${movedCnt} 篇`);
       lastResultMsg = parts.length ? `已完成：${parts.join(' · ')}，双链已同步` : '已检查完成，无需移动';
       auditData = await fetchAudit(false);
       renderWorkbench();
       await this.show(nextPick);
      } catch (err) {
       confirmBtn.disabled = false;
       confirmBtn.textContent = '执行已勾选收纳 →';
       toast(err?.message || '目录整理失败', '✕');
      }
      return;
     }

     const pool = activeTab === 'audit' ? buildAuditOps() : buildLinkOps();
     const selectedOps = [];
     wbRoot.querySelectorAll('[data-wb-op]').forEach((cb) => {
      if (!cb.checked) return;
      const idx = Number(cb.dataset.wbOp);
      if (Number.isInteger(idx) && pool[idx]) {
       const clean = { ...pool[idx] };
       delete clean._cat;
       delete clean._title;
       delete clean._sub;
       delete clean._defaultChecked;
       selectedOps.push(clean);
      }
     });
     if (!selectedOps.length) {
      toast('请至少勾选一项需要执行的操作', '△');
      return;
     }
     confirmBtn.disabled = true;
     confirmBtn.textContent = '正在执行并同步…';
     try {
      const res = await api.post('/api/notes/ai-apply', { ops: selectedOps, sync_graph: true });
      const totalChanged = (res.applied || []).reduce((acc, item) => acc + Number(item?.count || 1), 0);
      lastResultMsg = `已处理 ${totalChanged} 项修正/链接，并重新校对全库双链与知识网`;
      auditData = await fetchAudit(false);
      renderWorkbench();
      await this.show(this.currentPath);
     } catch (err) {
      confirmBtn.disabled = false;
      confirmBtn.textContent = '执行已勾选项';
      toast(err?.message || '执行修正失败', '✕');
     }
    };

    renderWorkbench();
   },
  });
 }

 async togglePinNote(path, pinned = true) {
  if (!path) return;
  try {
   await api.post('/api/notes/pin', { path, pinned });
   toast(pinned ? '已置顶到目录顶部' : '已取消置顶', '✓', 1800);
   await this.show(this.currentPath || path);
  } catch (err) {
   toast(err.message || '置顶操作失败', '✕');
  }
 }

 async toggleArchiveNote(path, archived = true) {
  if (!path) return;
  try {
   await api.post('/api/notes/archive', { path, archived });
   if (archived) {
    this.archivedCollapsed = false;
    toast('已放进左侧 已归档 区，随时能恢复', '✓');
    if (this.currentPath === path) {
     const nextActive = this.notes.find((n) => !n.archived && n.path !== path);
     this.currentPath = nextActive?.path || '';
    }
   } else {
    toast('已从归档恢复到原目录', '✓');
   }
   await this.show(archived ? (this.currentPath || null) : path);
  } catch (err) {
   toast(err.message || (archived ? '归档笔记失败' : '恢复归档失败'), '✕');
  }
 }

 openMoveNotePopover(anchorEl, notePath) {
  if (!notePath || !anchorEl) return;
  const curParts = String(notePath).split('/');
  const curFolder = curParts.length > 1 ? curParts.slice(0, -1).join('/') : '根目录';
  const allFolders = Array.from(new Set(['根目录', ...(this.folders || [])]));
  const items = allFolders.map((f) => ({
   value: f,
   label: f,
   sub: f === curFolder ? '当前所在文件夹' : `移入 ${f}`,
  }));
  openPopover(
   anchorEl,
   items,
   curFolder,
   async (picked) => {
    if (picked === curFolder) return;
    try {
     const res = await api.post('/api/notes/move', {
      paths: [notePath],
      target_folder: picked === '根目录' ? '' : picked,
     });
     const movedPath = res.moved?.[0]?.path || notePath;
     toast(`已将笔记移至 ${picked}`, '✓');
     await this.show(this.currentPath === notePath ? movedPath : this.currentPath || movedPath);
    } catch (err) {
     toast(err.message || '移动笔记失败', '✕');
    }
   },
   {
    headerTitle: '移动笔记至文件夹',
    footerAction: {
     label: '+ 新建文件夹并移入…',
     onClick: () => this.openOrganizeModal(notePath),
    },
   }
  );
 }

 openNoteContextMenu(anchor, noteItem) {
  if (!noteItem?.path || !anchor) return;
  const isArchived = Boolean(noteItem.archived);
  const isPinned = Boolean(noteItem.pinned);
  const items = [
   ...(noteItem.path !== this.currentPath ? [{ value: 'open', icon: ICONS.file, label: '打开阅读', sub: '在右侧编辑器打开本篇笔记' }] : []),
   ...(!isArchived ? [{ value: 'pin', icon: isPinned ? ICONS.pinFilled : ICONS.pin, label: isPinned ? '取消置顶' : '置顶笔记', sub: '固定在目录最上方' }] : []),
   { value: 'rename', icon: ICONS.file, label: '重命名…', sub: '修改文件名并自动更新双链' },
   { value: 'move', icon: ICONS.folder, label: '移动到文件夹…', sub: '归类到其他目录' },
   { value: 'archive', icon: isArchived ? (ICONS.unarchive || ICONS.archive) : ICONS.archive, label: isArchived ? '恢复到原目录' : '归档保留', sub: isArchived ? '从已归档区放回原文件夹' : '收进底部 已归档 区，双链都会保留' },
   { value: 'copy', icon: ICONS.copy, label: '复制正文', sub: '复制去除元数据的纯正文' },
   { value: 'delete', icon: ICONS.trash, label: '永久删除', sub: '彻底删除且无法恢复' },
  ];
  openPopover(
   anchor,
   items,
   null,
   async (act) => {
    if (act === 'open') {
     this.mobileTreeOpen = false;
     await this.loadNote(noteItem.path);
    } else if (act === 'pin') {
     await this.togglePinNote(noteItem.path, !isPinned);
    } else if (act === 'rename') {
     this.openRenameNoteModal(noteItem.path);
    } else if (act === 'move') {
     setTimeout(() => this.openMoveNotePopover(anchor, noteItem.path), 24);
    } else if (act === 'archive') {
     await this.toggleArchiveNote(noteItem.path, !isArchived);
    } else if (act === 'copy') {
     try {
      const full = noteItem.path === this.currentPath && this.currentNote ? this.currentNote : await api.get(`/api/notes/read?path=${encodeURIComponent(noteItem.path)}`);
      const bodyOnly = String(full?.body || full?.content || '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
      await navigator.clipboard?.writeText(bodyOnly);
      toast('已复制笔记正文', '✓');
     } catch {
      toast('复制失败', '✕');
     }
    } else if (act === 'delete') {
     this.confirmDeleteNoteByPath(noteItem.path, noteItem.title || noteItem.path);
    }
   },
   { headerTitle: noteItem.title || noteItem.path, width: 252, maxHeight: 460, compact: true }
  );
 }

 confirmDeleteNoteByPath(targetPath, targetTitle = '') {
  if (!targetPath) return;
  const label = targetTitle || targetPath;
  const item = this.notes.find((n) => n.path === targetPath);
  const isArch = Boolean(item?.archived || (this.currentPath === targetPath && this.currentNote?.frontmatter?.archived));
  openModal({
   title: '确认永久删除此笔记？',
   width: 440,
   bodyHTML: `
    <div style="display:grid;gap:10px;line-height:1.6">
     <div style="font-size:13.5px;color:var(--ink)">
      将永久删除笔记 <strong>${esc(label)}</strong> 和对应的本地文件，删掉后无法恢复。
     </div>
     ${
      !isArch
       ? `<div class="tiny" style="padding:8px 10px;border:1px solid var(--line-2);border-radius:8px;background:var(--bg-subtle);color:var(--ink-2)">
           如果只是暂时不看，可以先选 <strong>归档保留</strong>——从目录收起并保留所有双链，随时能在侧栏底部的 已归档 里一键找回。
          </div>`
       : ''
     }
    </div>
   `,
   footHTML: `
    <button type="button" class="btn" id="btnCancelDelNote">取消</button>
    ${!isArch ? `<button type="button" class="btn accent" id="btnArchiveNoteInstead">${ICONS.archive}<span>改为归档保留</span></button>` : ''}
    <button type="button" class="btn danger" id="btnConfirmDelNote">确认永久删除</button>
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCancelDelNote').onclick = close;
    const archBtn = mRoot.querySelector('#btnArchiveNoteInstead');
    if (archBtn) {
     archBtn.onclick = async () => {
      close();
      await this.toggleArchiveNote(targetPath, true);
     };
    }
    mRoot.querySelector('#btnConfirmDelNote').onclick = async () => {
     try {
      if (isMobileUnconfigured()) {
       await recordLocalDeletedNoteForSync(targetPath);
       close();
       toast('已在本机删除笔记，下次点击同步会自动同步到电脑/云端', '✓', 2600);
      } else {
       try {
        await api.del(`/api/notes?path=${encodeURIComponent(targetPath)}`);
        close();
        toast('已永久删除笔记', '✓', 2000);
       } catch (delErr) {
        if (delErr?.isOffline) {
         await recordLocalDeletedNoteForSync(targetPath);
         close();
         toast('已在本机离线删除，下次同步时将同步删除记录', '✓', 2600);
        } else {
         throw delErr;
        }
       }
      }
      if (this.currentPath === targetPath) {
       this.currentPath = '';
       this.currentNote = null;
      }
      pruneRecentNoteItems({ removedPaths: [targetPath] });
      window.dispatchEvent(new CustomEvent('kw:notes-changed'));
      await this.show(this.currentPath || null);
     } catch (err) {
      toast(err.message || '删除笔记失败', '✕');
     }
    };
   },
  });
 }

 openRenameNoteModal(pathOverride = null) {
  const oldPath = pathOverride || this.currentNote?.path;
  if (!oldPath) return;
  const baseName = oldPath.split('/').pop().replace(/\.md$/i, '');
  const folder = oldPath.includes('/') ? oldPath.slice(0, oldPath.lastIndexOf('/')) : '';
  openModal({
   title: '重命名笔记',
   width: 440,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div class="tiny">原路径：<span class="mono">${esc(oldPath)}</span></div>
     <input class="input" id="renameNoteInp" value="${esc(baseName)}" placeholder="输入新笔记名称…">
    </div>`,
   footHTML: `<button type="button" class="btn ghost" id="btnCancelRenameNote">取消</button><button type="button" class="btn primary" id="btnConfirmRenameNote">确认重命名</button>`,
   onMount: (mRoot, close) => {
    const inp = mRoot.querySelector('#renameNoteInp');
    inp?.focus();
    inp?.select();
    mRoot.querySelector('#btnCancelRenameNote').onclick = close;
    mRoot.querySelector('#btnConfirmRenameNote').onclick = async () => {
     const nextName = (inp?.value || '').trim().replace(/[\\/:*?"<>|]/g, '_');
     if (!nextName || nextName === baseName) {
      close();
      return;
     }
     const nextPath = folder ? `${folder}/${nextName}.md` : `${nextName}.md`;
     try {
      const res = await api.post('/api/notes/rename', { old: oldPath, new: nextPath });
      close();
      const targetAfter = res?.path || nextPath;
      pruneRecentNoteItems({ pathMap: { [oldPath]: targetAfter } });
      window.dispatchEvent(new CustomEvent('kw:notes-changed'));
      toast(`已重命名为 ${targetAfter}`, '✓');
      await this.show(this.currentPath === oldPath ? targetAfter : this.currentPath || targetAfter);
     } catch (err) {
      toast(err.message || '重命名失败', '✕');
     }
    };
   },
  });
 }

 _attachEditorAutocomplete(srcArea) {
  let menuEl = document.getElementById('kwNoteAcMenu');
  if (menuEl) menuEl.remove();
  menuEl = document.createElement('div');
  menuEl.id = 'kwNoteAcMenu';
  menuEl.className = 'kw-note-ac-menu hidden';
  document.body.appendChild(menuEl);

  let items = [];
  let activeIdx = 0;
  let replaceRange = null;

  const hideMenu = () => {
   items = [];
   replaceRange = null;
   menuEl.classList.add('hidden');
   menuEl.innerHTML = '';
  };

  const applyItem = (it) => {
   if (!it || !replaceRange) return;
   const val = srcArea.value;
   const before = val.slice(0, replaceRange.start);
   const after = val.slice(replaceRange.end);
   const insert = it.insertText;
   srcArea.value = before + insert + after;
   const pos = before.length + insert.length;
   srcArea.setSelectionRange(pos, pos);
   srcArea.dispatchEvent(new Event('input', { bubbles: true }));
   hideMenu();
  };

  const renderMenu = () => {
   if (!items.length) {
    hideMenu();
    return;
   }
   const rect = srcArea.getBoundingClientRect();
   menuEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 300, rect.left + 16))}px`;
   menuEl.style.top = `${Math.max(56, Math.min(window.innerHeight - 240, rect.top + 36))}px`;
   menuEl.innerHTML = items
    .map(
     (it, idx) => `<button type="button" class="kw-note-ac-item ${idx === activeIdx ? 'is-active' : ''}" data-ac-idx="${idx}">
       <span class="kw-note-ac-lbl">${esc(it.label)}</span>
       <span class="tiny muted">${esc(it.sub || '')}</span>
      </button>`
    )
    .join('');
   menuEl.classList.remove('hidden');
   menuEl.querySelectorAll('[data-ac-idx]').forEach((btn) => {
    btn.onmousedown = (ev) => {
     ev.preventDefault();
     applyItem(items[Number(btn.dataset.acIdx)]);
    };
   });
  };

  const updateSuggestions = () => {
   const pos = srcArea.selectionStart || 0;
   const before = srcArea.value.slice(0, pos);

   // 1) [[笔记#小标题]] 或 [[#本篇小标题]] 补全
   const mLinkHash = before.match(/\[\[([^\]|#\n]*)#([^\]|\n]*)$/);
   if (mLinkHash) {
    const noteKey = mLinkHash[1].trim();
    const hQuery = mLinkHash[2].trim().toLowerCase();
    let headings = [];
    if (!noteKey) {
     headings = this._extractHeadingsFromText(srcArea.value);
    } else {
     const hitNote = (this.notes || []).find(
      (n) =>
       !n.archived &&
       ((n.title || '').toLowerCase() === noteKey.toLowerCase() ||
        n.path.toLowerCase() === noteKey.toLowerCase() ||
        n.path.toLowerCase() === `${noteKey.toLowerCase()}.md`)
     );
     if (hitNote) headings = this.vaultIndex?.headings?.[hitNote.path] || [];
    }
    const filtered = headings.filter((h) => !hQuery || (h.text || '').toLowerCase().includes(hQuery)).slice(0, 10);
    items = filtered.map((h) => ({
     label: `${'#'.repeat(Math.min(3, h.level || 1))} ${h.text}`,
     sub: noteKey ? `${noteKey} · L${h.line || 1}` : `本篇 · L${h.line || 1}`,
     insertText: `[[${noteKey}#${h.text}]]`,
    }));
    replaceRange = { start: pos - mLinkHash[0].length, end: pos };
    activeIdx = 0;
    renderMenu();
    return;
   }

   // 2) [[笔记名]] 补全
   const mLink = before.match(/\[\[([^\]|#\n]*)$/);
   if (mLink) {
    const q = mLink[1].trim().toLowerCase();
    const pool = (this.notes || []).filter((n) => !n.archived);
    const filtered = pool
     .filter((n) => !q || (n.title || '').toLowerCase().includes(q) || n.path.toLowerCase().includes(q))
     .slice(0, 10);
    items = filtered.map((n) => ({
     label: n.title || n.path.replace(/\.md$/i, ''),
     sub: `${n.path}${(this.vaultIndex?.headings?.[n.path] || []).length ? ' · 输入 # 选小标题' : ''}`,
     insertText: `[[${n.title || n.path.replace(/\.md$/i, '')}]]`,
    }));
    replaceRange = { start: pos - mLink[0].length, end: pos };
    activeIdx = 0;
    renderMenu();
    return;
   }

   // 3) 内联 #标签 补全（排除行首 Markdown 标题 # ）
   const mTag = before.match(/(?:^|[\s(（,，:：])#([\u4e00-\u9fffA-Za-z0-9_\-\/]{0,28})$/);
   const lineStart = before.lastIndexOf('\n') + 1;
   const atLineStart = before.slice(lineStart).trimStart().startsWith('#') && !before.slice(lineStart).includes(' ');
   if (mTag && !atLineStart) {
    const q = mTag[1].toLowerCase();
    const allTags = this.vaultIndex?.tags || [];
    const filtered = allTags.filter((t) => !q || t.tag.toLowerCase().includes(q)).slice(0, 10);
    if (filtered.length) {
     items = filtered.map((t) => ({
      label: `#${t.tag}`,
      sub: `${t.count} 篇笔记`,
      insertText: `#${t.tag} `,
     }));
     replaceRange = { start: pos - mTag[1].length - 1, end: pos };
     activeIdx = 0;
     renderMenu();
     return;
    }
   }

   hideMenu();
  };

  srcArea.addEventListener('input', updateSuggestions);
  srcArea.addEventListener('blur', () => setTimeout(hideMenu, 140));
  srcArea.addEventListener('keydown', (e) => {
   if (menuEl.classList.contains('hidden') || !items.length) return;
   if (e.key === 'ArrowDown') {
    e.preventDefault();
    activeIdx = (activeIdx + 1) % items.length;
    renderMenu();
   } else if (e.key === 'ArrowUp') {
    e.preventDefault();
    activeIdx = (activeIdx - 1 + items.length) % items.length;
    renderMenu();
   } else if (e.key === 'Enter' || e.key === 'Tab') {
    e.preventDefault();
    applyItem(items[activeIdx]);
   } else if (e.key === 'Escape') {
    e.preventDefault();
    hideMenu();
   }
  });
 }

 openExternalConflictModal(ev, draftContent) {
  const path = String(ev?.path || this.currentPath || '');
  const sha256 = String(ev?.sha256 || '');
  const diskContent = String(ev?.content ?? '');
  const conflictKey = `${path}::${sha256}`;
  if (this._activeExternalConflictKey === conflictKey) return;
  this._activeExternalConflictKey = conflictKey;
  this._extConflictCount = (this._extConflictCount || 0) + 1;

  const lang = (getUiLang?.() || 'zh-CN').toLowerCase();
  const isEn = lang.startsWith('en');
  const isJa = lang.startsWith('ja');
  const L = isEn
   ? {
      title: 'External Disk Change Detected — Draft Protected',
      desc: 'An external editor modified this file on disk while you have unsaved edits in the window. Your in-window draft is safely preserved. Choose how to proceed:',
      draftTitle: 'My Window Draft (Unsaved)',
      diskTitle: 'External Disk Revision',
      linesUnit: 'lines',
      charsUnit: 'chars',
      diffBadge: (n) => `${n} line(s) differ`,
      keepBtn: 'Keep My Draft',
      useDiskBtn: 'Use Disk Version',
      copyBtn: 'Save Disk Version as Copy',
      keptToast: 'Window draft preserved. Click Save whenever you are ready to write to disk.',
      usedToast: 'Switched to the latest external disk version.',
      copyToast: (p) => `Saved external version as ${p} (window draft preserved).`,
      copySuffix: ' (External Copy)',
      copyFail: 'Failed to save external copy',
     }
   : isJa
   ? {
      title: '外部エディタの変更を検出（未保存の下書きを保護中）',
      desc: '未保存の編集内容がある状態で、外部エディタがディスク上のファイルを更新しました。現在の下書きは安全に保護されています。対応方法を選んでください：',
      draftTitle: 'ウィンドウ内の下書き（未保存）',
      diskTitle: 'ディスク上の外部新版',
      linesUnit: '行',
      charsUnit: '文字',
      diffBadge: (n) => `${n} 行に差分`,
      keepBtn: 'ウィンドウ下書きを保持',
      useDiskBtn: 'ディスク新版を採用',
      copyBtn: 'ディスク版を別コピー保存',
      keptToast: 'ウィンドウの下書きを保持しました。準備ができたら保存を押してください。',
      usedToast: 'ディスク上の最新版に切り替えました。',
      copyToast: (p) => `外部新版を ${p} に保存しました（現在の下書きは保持）。`,
      copySuffix: '（外部コピー）',
      copyFail: '外部コピーの保存に失敗しました',
     }
   : {
      title: '检测到外部编辑器修改了硬盘文件（已优先保护窗口草稿）',
      desc: '当前笔记窗口存在未保存的修改，同时硬盘上的同名文件被外部软件改写。系统已无条件保住你写到一半的窗口草稿，请对比并选择处理方式：',
      draftTitle: '我的窗口草稿（未保存）',
      diskTitle: '硬盘外部新版',
      linesUnit: '行',
      charsUnit: '字',
      diffBadge: (n) => `共 ${n} 行存在差异`,
      keepBtn: '保留我的窗口草稿',
      useDiskBtn: '改用磁盘新版',
      copyBtn: '把磁盘版另存为副本对比',
      keptToast: '已保留你的窗口草稿，可继续编辑并随时点击“保存”写回硬盘',
      usedToast: '已改用硬盘上的外部最新版本',
      copyToast: (p) => `已将硬盘新版另存为副本：${p}（窗口草稿已完整保留）`,
      copySuffix: '（外部副本）',
      copyFail: '另存外部副本失败',
     };

  const diff = buildLineDiffComparison(draftContent, diskContent);
  const renderDiffPane = (rows, side) => {
   const bgChanged = side === 'draft' ? 'var(--warn-soft, rgba(196, 132, 34, 0.14))' : 'var(--accent-soft, rgba(56, 132, 196, 0.14))';
   const bgAdded = side === 'draft' ? 'var(--warn-soft, rgba(196, 132, 34, 0.22))' : 'var(--ok-soft, rgba(46, 148, 98, 0.18))';
   return rows
    .map((r) => {
     const bg = r.state === 'changed' ? bgChanged : r.state === 'added' ? bgAdded : 'transparent';
     const marker = r.state === 'changed' ? '~' : r.state === 'added' ? '+' : r.state === 'empty' ? '·' : ' ';
     return `<div style="display:grid;grid-template-columns:32px 14px minmax(0,1fr);gap:4px;padding:1px 6px;background:${bg};font-family:var(--font-mono);font-size:13px;line-height:1.55;white-space:pre-wrap;word-break:break-word">
       <span style="color:var(--ink-3);font-variant-numeric:tabular-nums;text-align:right;user-select:none">${r.line}</span>
       <span style="color:var(--ink-2);user-select:none">${marker}</span>
       <span>${esc(r.text || ' ')}</span>
      </div>`;
    })
    .join('');
  };

  let resolved = false;
  const saveLabel = isEn ? 'Save' : '保存';
  const preserveDraftBaseline = () => {
   if (!this.currentNote || this.currentNote.path !== path) return;
   this.currentNote._savedContent = diskContent;
   if (sha256) this.currentNote.sha256 = sha256;
   this.currentNote._hasUnsavedDraft = this.currentNote.content !== diskContent;
   if (this.currentNote._hasUnsavedDraft) {
    this._setUnsavedDraft(path, this.currentNote.content);
   }
   const saveBtn = this.root?.querySelector('#btnSaveNote');
   if (saveBtn) saveBtn.textContent = this.currentNote._hasUnsavedDraft ? `${saveLabel} •` : saveLabel;
  };

  openModal({
   title: L.title,
   width: 860,
   bodyHTML: `
    <div id="externalConflictModal" data-external-conflict-modal="1" data-external-conflict-path="${esc(path)}" data-external-conflict-sha="${esc(sha256)}" style="display:grid;gap:12px">
     <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 12px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--line-2)">
      <span class="mono tiny" style="font-weight:600;color:var(--ink)">${esc(path)}</span>
      <span class="chip" style="margin-left:auto">${esc(L.diffBadge(diff.changedCount))}</span>
     </div>
     <div class="tiny" style="line-height:1.6;color:var(--ink-2)">${esc(L.desc)}</div>
     <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:10px;align-items:start">
      <div class="card" data-ext-diff="draft" style="padding:0;overflow:hidden;border-color:var(--accent)">
       <div style="padding:8px 10px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;background:var(--bg-subtle)">
        <strong style="font-size:12.5px;color:var(--ink)">${esc(L.draftTitle)}</strong>
        <span class="tiny mono">${diff.draftLineCount} ${esc(L.linesUnit)} · ${draftContent.length} ${esc(L.charsUnit)}</span>
       </div>
       <div style="max-height:38vh;overflow:auto;padding:6px 0">${renderDiffPane(diff.draftRows, 'draft')}</div>
      </div>
      <div class="card" data-ext-diff="disk" style="padding:0;overflow:hidden">
       <div style="padding:8px 10px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;background:var(--bg-subtle)">
        <strong style="font-size:12.5px;color:var(--ink)">${esc(L.diskTitle)}</strong>
        <span class="tiny mono">${diff.diskLineCount} ${esc(L.linesUnit)} · ${diskContent.length} ${esc(L.charsUnit)}</span>
       </div>
       <div style="max-height:38vh;overflow:auto;padding:6px 0">${renderDiffPane(diff.diskRows, 'disk')}</div>
      </div>
     </div>
    </div>
   `,
   footHTML: `
    <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end;width:100%">
     <button type="button" class="btn ghost" id="btnExtUseDisk">${esc(L.useDiskBtn)}</button>
     <button type="button" class="btn" id="btnExtSaveDiskCopy">${esc(L.copyBtn)}</button>
     <button type="button" class="btn primary" id="btnExtKeepDraft">${esc(L.keepBtn)}</button>
    </div>
   `,
   onClose: () => {
    if (this._activeExternalConflictKey === conflictKey) {
     this._activeExternalConflictKey = null;
    }
    if (!resolved) {
     preserveDraftBaseline();
    }
   },
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnExtKeepDraft')?.addEventListener('click', () => {
     resolved = true;
     preserveDraftBaseline();
     close();
     toast(L.keptToast, '✓', 2800);
    });
    mRoot.querySelector('#btnExtUseDisk')?.addEventListener('click', () => {
     resolved = true;
     this._clearUnsavedDraft(path);
     if (this.currentNote && this.currentNote.path === path) {
      this.currentNote = {
       ...this.currentNote,
       content: diskContent,
       body: this._stripFrontmatter(diskContent),
       _savedContent: diskContent,
       _hasUnsavedDraft: false,
       sha256: sha256 || this.currentNote.sha256 || '',
       mtime: ev?.mtime ?? this.currentNote.mtime,
      };
     }
     close();
     this.render();
     toast(L.usedToast, '✓', 2400);
    });
    const btnCopy = mRoot.querySelector('#btnExtSaveDiskCopy');
    btnCopy?.addEventListener('click', async () => {
     if (btnCopy.disabled) return;
     btnCopy.disabled = true;
     const parts = path.split('/');
     const curFolder = parts.length > 1 ? parts.slice(0, -1).join('/') : '';
     const stem = (parts[parts.length - 1] || 'note').replace(/\.md$/i, '');
     const copyTitle = `${stem}${L.copySuffix}`;
     try {
      const created = await api.post('/api/notes/create', {
       title: copyTitle,
       folder: curFolder,
       body: '',
      });
      await api.put('/api/notes/write', { path: created.path, content: diskContent });
      resolved = true;
      preserveDraftBaseline();
      close();
      toast(L.copyToast(created.path), '✓', 3400);
      this._refreshSidebarOnly?.().catch(() => {});
     } catch (err) {
      btnCopy.disabled = false;
      toast(err?.message || L.copyFail, '✕');
     }
    });
   },
  });
 }

 bindVaultDropImport() {
  const layout = this.root?.querySelector?.('.vault-layout');
  if (!layout || layout.dataset.kwDropBound === '1') return;
  layout.dataset.kwDropBound = '1';
  let dragDepth = 0;

  const hasFilePayload = (ev) => {
   const types = Array.from(ev.dataTransfer?.types || []);
   return types.includes('Files');
  };
  const isPureEditorImageDrag = (ev) => {
   if (!ev.target?.closest?.('#noteSourceArea')) return false;
   const items = Array.from(ev.dataTransfer?.items || []);
   return items.length > 0 && items.every((it) => it.kind === 'file' && /^image\//i.test(it.type || ''));
  };
  const setVeil = (on) => {
   let veil = layout.querySelector('#kwVaultDropVeil');
   if (on) {
    if (!veil) {
     veil = document.createElement('div');
     veil.id = 'kwVaultDropVeil';
     veil.className = 'kw-vault-drop-veil';
     veil.innerHTML = `<div class="kw-vault-drop-card">${ICONS.upload}<div style="font-weight:600;font-size:14px">松开即可导入本地笔记</div><div class="tiny">支持 .md · .txt · .docx · .pdf · .html · .zip 与本地文件夹</div></div>`;
     layout.appendChild(veil);
    }
    veil.classList.add('is-active');
   } else if (veil) {
    veil.classList.remove('is-active');
   }
  };

  layout.addEventListener('dragenter', (ev) => {
   if (!hasFilePayload(ev) || isPureEditorImageDrag(ev)) return;
   ev.preventDefault();
   dragDepth += 1;
   setVeil(true);
  });
  layout.addEventListener('dragover', (ev) => {
   if (!hasFilePayload(ev) || isPureEditorImageDrag(ev)) return;
   ev.preventDefault();
   if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'copy';
  });
  layout.addEventListener('dragleave', (ev) => {
   if (dragDepth <= 0) return;
   dragDepth = Math.max(0, dragDepth - 1);
   if (dragDepth === 0) setVeil(false);
  });
  layout.addEventListener('drop', async (ev) => {
   dragDepth = 0;
   setVeil(false);
   if (!hasFilePayload(ev) || isPureEditorImageDrag(ev)) return;
   ev.preventDefault();
   const collected = await _collectDroppedEntries(ev.dataTransfer);
   if (!collected.length) return;
   this.openImportNotesModal(collected);
  });
 }

 openImportNotesModal(initialEntries = null) {
  const isMob = this._isMobileNotesViewport?.() || (window.innerWidth || 1280) <= 860;
  const folderChips = Array.from(
   new Set([...(this.folders || []), this.app?.defaultNoteFolder?.() || '学习笔记'])
  ).slice(0, 8);
  const defaultFolder = this.currentPath && this.currentPath.includes('/')
   ? this.currentPath.split('/').slice(0, -1).join('/')
   : this.app?.defaultNoteFolder?.() || '学习笔记';

  const queue = [];
  const seenKeys = new Set();
  let ignoredCount = 0;
  let unsupportedCount = 0;
  let conflictPolicy = 'rename';
  let folderManuallyEdited = false;
  let conflictManuallyChosen = false;
  let stripWrapperManuallyToggled = false;
  let detectedWrapperRoot = '';
  let stripWrapperChecked = false;

  const detectCommonWrapperRoot = () => {
   const docItems = queue.filter((it) => !_NOTE_IMPORT_IMG_RE.test(it.file.name));
   if (docItems.length < 2) return '';
   const tops = new Set();
   const secondLevel = new Set();
   let hasDirectFileUnderTop = false;
   for (const it of docItems) {
    const segs = it.relPath.split('/').filter(Boolean);
    if (segs.length < 2) return '';
    tops.add(segs[0]);
    if (tops.size > 1) return '';
    if (segs.length === 2) {
     hasDirectFileUnderTop = true;
    } else {
     secondLevel.add(segs[1]);
    }
   }
   const onlyTop = Array.from(tops)[0] || '';
   if (!onlyTop) return '';
   // 若最外层文件夹不含散落直属文件且包裹多个子目录（如 知识库/{建模知识库,可视化知识库}），或名字本身是通用“知识库/vault”包装名，则推荐剥离
   if ((!hasDirectFileUnderTop && secondLevel.size >= 2) || (_NOTE_IMPORT_WRAPPER_RE.test(onlyTop) && secondLevel.size >= 1)) {
    return onlyTop;
   }
   return '';
  };

  const addEntries = (entries) => {
   for (const raw of entries || []) {
    const file = raw instanceof File ? raw : raw?.file;
    if (!(file instanceof File)) continue;
    const relPath = String(raw?.relPath || file.webkitRelativePath || file.name || '')
     .replace(/\\/g, '/')
     .replace(/^\/+/, '');
    const baseName = relPath.split('/').pop() || file.name || '';
    if (!baseName || _NOTE_IMPORT_IGNORE_NAME_RE.test(baseName) || _NOTE_IMPORT_IGNORE_SEG_RE.test(relPath)) {
     ignoredCount += 1;
     continue;
    }
    const isFolderImg = relPath.includes('/') && _NOTE_IMPORT_IMG_RE.test(baseName);
    if (!_NOTE_IMPORT_EXT_RE.test(baseName) && !isFolderImg) {
     unsupportedCount += 1;
     continue;
    }
    const key = `${relPath}::${file.size}::${file.lastModified}`;
    if (seenKeys.has(key)) continue;
    seenKeys.add(key);
    queue.push({ file, relPath: relPath || file.name });
   }
  };
  if (Array.isArray(initialEntries) && initialEntries.length) {
   addEntries(initialEntries);
  }

  openModal({
   title: '导入本地笔记',
   width: 560,
   bodyHTML: `
    <div class="kw-note-import-wrap">
     <div class="kw-note-import-drop" id="kwNoteImportDrop" tabindex="0" role="button" aria-label="选择或拖入本地笔记文件">
      <div class="kw-note-import-drop-ico">${ICONS.upload}</div>
      <div class="kw-note-import-drop-title">${isMob ? '点击选择手机里的本地笔记或文档' : '拖入本地笔记/文件夹到此处，或点击选择'}</div>
      <div class="tiny" style="color:var(--ink-3)">支持 .md · .markdown · .txt · .docx · .pdf · .html · .canvas · .zip（千篇大库自动分批导入）</div>
      <div class="kw-note-import-pick-row">
       <button type="button" class="btn sm primary" id="btnPickImportFiles">${ICONS.filePlus}<span>选择文件</span></button>
       ${!isMob ? `<button type="button" class="btn sm" id="btnPickImportFolder">${ICONS.folder}<span>选择文件夹</span></button>` : ''}
      </div>
      <input type="file" id="kwNoteImportFileInp" class="hidden" multiple accept=".md,.markdown,.txt,.docx,.pdf,.html,.htm,.csv,.json,.canvas,.zip">
      <input type="file" id="kwNoteImportFolderInp" class="hidden" webkitdirectory directory multiple>
     </div>

     <div id="kwNoteImportQueueBox" class="hidden">
      <div class="row-between" style="margin-bottom:6px;gap:8px">
       <span class="tiny" id="kwNoteImportSummary" style="font-weight:600;color:var(--ink)"></span>
       <button type="button" class="kw-text-link tiny" id="btnClearImportQueue">清空列表</button>
      </div>
      <div class="kw-note-import-list" id="kwNoteImportList"></div>
      <div class="tiny hidden" id="kwNoteImportFilterHint" style="margin-top:5px;color:var(--ink-3)"></div>
     </div>

     <div id="kwNoteImportProgBox" class="kw-note-import-prog hidden">
      <div class="row-between" style="gap:8px">
       <span class="tiny" id="kwNoteImportProgText" style="font-weight:600;color:var(--ink)">准备导入…</span>
       <span class="tiny mono" id="kwNoteImportProgPct">0%</span>
      </div>
      <div class="kw-note-import-prog-track"><div class="kw-note-import-prog-fill" id="kwNoteImportProgFill" style="width:0%"></div></div>
     </div>
     <div id="kwNoteImportErrBox" class="kw-vault-audit-banner hidden"></div>

     <div>
      <div class="tiny" style="margin-bottom:4px">导入到文件夹（选择整套知识库文件夹时自动切至根目录防多层套娃）</div>
      <input class="input" id="kwNoteImportFolder" value="${esc(defaultFolder)}" placeholder="留空存入笔记库根目录，或输入目标文件夹路径">
      <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:6px" id="kwNoteImportFolderChips">
       <button type="button" class="chip" style="cursor:pointer" data-pick-if="">根目录</button>
       ${folderChips.map((f) => `<button type="button" class="chip" style="cursor:pointer" data-pick-if="${esc(f)}">${esc(f)}</button>`).join('')}
      </div>
     </div>

     <div class="kw-note-import-opts">
      <div class="row-between" style="gap:10px;flex-wrap:wrap">
       <span class="tiny" style="color:var(--ink-2)">遇到同名笔记</span>
       <div class="seg" id="kwNoteImportConflictSeg">
        <button type="button" data-cp="rename" class="on">自动编号</button>
        <button type="button" data-cp="skip">跳过</button>
        <button type="button" data-cp="overwrite">覆盖</button>
       </div>
      </div>
      <label class="kw-note-import-check" id="kwNoteImportKeepStructRow">
       <input type="checkbox" id="kwNoteImportKeepStruct" checked>
       <span class="tiny">保留文件夹或 ZIP 内的子目录层级（如 <code class="mono">高数/泰勒公式.md</code>）</span>
      </label>
      <label class="kw-note-import-check hidden" id="kwNoteImportStripRootRow">
       <input type="checkbox" id="kwNoteImportStripRoot" checked>
       <span class="tiny" id="kwNoteImportStripRootLbl">自动剥离最外层包装目录（避免重复嵌套）</span>
      </label>
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCancelNoteImport">取消</button>
    <button type="button" class="btn primary" id="btnConfirmNoteImport" disabled>开始导入</button>
   `,
   onMount: (mRoot, close) => {
    const dropEl = mRoot.querySelector('#kwNoteImportDrop');
    const fileInp = mRoot.querySelector('#kwNoteImportFileInp');
    const folderInp = mRoot.querySelector('#kwNoteImportFolderInp');
    const queueBox = mRoot.querySelector('#kwNoteImportQueueBox');
    const listEl = mRoot.querySelector('#kwNoteImportList');
    const sumEl = mRoot.querySelector('#kwNoteImportSummary');
    const hintEl = mRoot.querySelector('#kwNoteImportFilterHint');
    const progBox = mRoot.querySelector('#kwNoteImportProgBox');
    const progText = mRoot.querySelector('#kwNoteImportProgText');
    const progPct = mRoot.querySelector('#kwNoteImportProgPct');
    const progFill = mRoot.querySelector('#kwNoteImportProgFill');
    const errBox = mRoot.querySelector('#kwNoteImportErrBox');
    const folderEl = mRoot.querySelector('#kwNoteImportFolder');
    const keepStructEl = mRoot.querySelector('#kwNoteImportKeepStruct');
    const keepStructRow = mRoot.querySelector('#kwNoteImportKeepStructRow');
    const stripRootRow = mRoot.querySelector('#kwNoteImportStripRootRow');
    const stripRootEl = mRoot.querySelector('#kwNoteImportStripRoot');
    const stripRootLbl = mRoot.querySelector('#kwNoteImportStripRootLbl');
    const confirmBtn = mRoot.querySelector('#btnConfirmNoteImport');
    const cancelBtn = mRoot.querySelector('#btnCancelNoteImport');

    const syncConflictSegUi = () => {
     mRoot.querySelectorAll('#kwNoteImportConflictSeg [data-cp]').forEach((b) =>
      b.classList.toggle('on', b.dataset.cp === conflictPolicy)
     );
    };

    const effectiveRelPath = (relPath) => {
     if (stripRootEl?.checked && detectedWrapperRoot && relPath.startsWith(`${detectedWrapperRoot}/`)) {
      return relPath.slice(detectedWrapperRoot.length + 1);
     }
     return relPath;
    };

    const renderQueue = () => {
     const hasFiles = queue.length > 0;
     queueBox?.classList.toggle('hidden', !hasFiles);
     if (confirmBtn) {
      confirmBtn.disabled = !hasFiles;
      confirmBtn.textContent = hasFiles ? `开始导入 (${queue.length})` : '开始导入';
     }
     if (!hasFiles) {
      if (listEl) listEl.innerHTML = '';
      if (hintEl) hintEl.classList.add('hidden');
      stripRootRow?.classList.add('hidden');
      detectedWrapperRoot = '';
      return;
     }
     const totalSize = queue.reduce((acc, it) => acc + (it.file.size || 0), 0);
     const hasNested = queue.some((it) => it.relPath.includes('/'));
     const hasNestedOrZip = hasNested || queue.some((it) => /\.zip$/i.test(it.file.name));
     keepStructRow?.classList.toggle('is-muted', !hasNestedOrZip);

     // 智能防套娃：选入整套带子目录的文件夹时，自动置空默认目标文件夹到根目录，并识别最外层包装目录（如 知识库/）
     if (hasNested && !folderManuallyEdited && folderEl) {
      folderEl.value = '';
     }
     if (hasNested && queue.length >= 10 && !conflictManuallyChosen) {
      conflictPolicy = 'skip';
      syncConflictSegUi();
     }
     detectedWrapperRoot = hasNested ? detectCommonWrapperRoot() : '';
     if (detectedWrapperRoot && stripRootRow && stripRootEl && stripRootLbl) {
      stripRootRow.classList.remove('hidden');
      if (!stripWrapperManuallyToggled) {
       stripWrapperChecked = true;
       stripRootEl.checked = true;
      }
      stripRootLbl.textContent = `自动剥离最外层包装目录“${detectedWrapperRoot}/”（直接导入内部子文件夹，避免多余目录层级）`;
     } else {
      stripRootRow?.classList.add('hidden');
     }

     if (sumEl) sumEl.textContent = `已选 ${queue.length} 个文件 · 共 ${_formatImportBytes(totalSize)}`;

     const shown = queue.slice(0, 60);
     if (listEl) {
      listEl.innerHTML =
       shown
        .map(
         (it, idx) => {
          const dispPath = effectiveRelPath(it.relPath);
          return `<div class="kw-note-import-row">
           <span class="kw-note-import-name" title="${esc(dispPath)}">${esc(dispPath)}</span>
           <span class="tiny mono" style="color:var(--ink-3);flex:none">${_formatImportBytes(it.file.size)}</span>
           <button type="button" class="icon-btn xs" data-rm-imp="${idx}" title="移除" aria-label="移除 ${esc(dispPath)}">×</button>
          </div>`;
         }
        )
        .join('') +
       (queue.length > shown.length
        ? `<div class="tiny" style="padding:5px 8px;color:var(--ink-3)">另有 ${queue.length - shown.length} 个文件将一并导入…</div>`
        : '');
      listEl.querySelectorAll('[data-rm-imp]').forEach((btn) => {
       btn.onclick = () => {
        const idx = Number(btn.dataset.rmImp);
        if (Number.isInteger(idx) && idx >= 0 && idx < queue.length) {
         const removed = queue.splice(idx, 1)[0];
         if (removed) seenKeys.delete(`${removed.relPath}::${removed.file.size}::${removed.file.lastModified}`);
         renderQueue();
        }
       };
      });
     }
     if (hintEl) {
      const notes = [];
      if (hasNested && queue.length >= 10 && conflictPolicy === 'skip') notes.push('整库导入默认跳过已有同名笔记，防产生重复副本');
      if (unsupportedCount > 0) notes.push(`已跳过 ${unsupportedCount} 个不支持格式的文件`);
      if (ignoredCount > 0) notes.push(`已自动过滤 ${ignoredCount} 个系统隐藏文件`);
      hintEl.textContent = notes.join('；');
      hintEl.classList.toggle('hidden', !notes.length);
     }
    };

    folderEl?.addEventListener('input', () => {
     folderManuallyEdited = true;
    });
    stripRootEl?.addEventListener('change', () => {
     stripWrapperManuallyToggled = true;
     stripWrapperChecked = Boolean(stripRootEl.checked);
     renderQueue();
    });

    mRoot.querySelector('#btnPickImportFiles')?.addEventListener('click', (ev) => {
     ev.stopPropagation();
     fileInp?.click();
    });
    mRoot.querySelector('#btnPickImportFolder')?.addEventListener('click', (ev) => {
     ev.stopPropagation();
     folderInp?.click();
    });
    dropEl?.addEventListener('click', (ev) => {
     if (ev.target?.closest?.('button, input')) return;
     fileInp?.click();
    });
    dropEl?.addEventListener('keydown', (ev) => {
     if (ev.key === 'Enter' || ev.key === ' ') {
      ev.preventDefault();
      fileInp?.click();
     }
    });
    fileInp?.addEventListener('change', () => {
     addEntries(Array.from(fileInp.files || []));
     fileInp.value = '';
     renderQueue();
    });
    folderInp?.addEventListener('change', () => {
     addEntries(Array.from(folderInp.files || []));
     folderInp.value = '';
     renderQueue();
    });

    dropEl?.addEventListener('dragover', (ev) => {
     ev.preventDefault();
     dropEl.classList.add('is-over');
    });
    dropEl?.addEventListener('dragleave', () => {
     dropEl.classList.remove('is-over');
    });
    dropEl?.addEventListener('drop', async (ev) => {
     ev.preventDefault();
     ev.stopPropagation();
     dropEl.classList.remove('is-over');
     const dropped = await _collectDroppedEntries(ev.dataTransfer);
     addEntries(dropped);
     renderQueue();
    });

    mRoot.querySelector('#btnClearImportQueue')?.addEventListener('click', () => {
     queue.length = 0;
     seenKeys.clear();
     ignoredCount = 0;
     unsupportedCount = 0;
     errBox?.classList.add('hidden');
     progBox?.classList.add('hidden');
     renderQueue();
    });

    mRoot.querySelectorAll('[data-pick-if]').forEach((ch) => {
     ch.onclick = () => {
      folderManuallyEdited = true;
      if (folderEl) folderEl.value = ch.dataset.pickIf || '';
     };
    });

    mRoot.querySelectorAll('#kwNoteImportConflictSeg [data-cp]').forEach((btn) => {
     btn.onclick = () => {
      conflictManuallyChosen = true;
      conflictPolicy = btn.dataset.cp || 'rename';
      syncConflictSegUi();
     };
    });

    cancelBtn?.addEventListener('click', () => close());

    const runOfflineMobileImport = async (targetFolder, keepStruct) => {
     const importedPaths = [];
     let skippedRich = 0;
     for (const item of queue) {
      if (!_NOTE_IMPORT_TEXT_EXT_RE.test(item.file.name)) {
       skippedRich += 1;
       continue;
      }
      const rawText = await item.file.text();
      const relClean = effectiveRelPath(item.relPath).replace(/\\/g, '/').replace(/^\/+/, '');
      const parts = relClean.split('/').filter(Boolean);
      const baseName = (parts.pop() || item.file.name).replace(/\.(?:md|markdown|txt)$/i, '') || '未命名';
      const subDir = keepStruct && parts.length ? parts.join('/') : '';
      const dirClean = [targetFolder, subDir].filter(Boolean).join('/').replace(/\/+/g, '/').replace(/^\/|\/$/g, '');
      const localPath = dirClean ? `${dirClean}/${baseName}.md` : `${baseName}.md`;
      const finalBody = /\.txt$/i.test(item.file.name) && !/^(?:---\r?\n|#\s)/.test(rawText.trim())
       ? `# ${baseName}\n\n${rawText}`
       : rawText;
      await saveLocalDraftNoteForSync(localPath, finalBody);
      this._enqueueLocalOp?.({ op: 'upsert', path: localPath, content: finalBody });
      importedPaths.push(localPath);
     }
     if (!importedPaths.length) {
      toast('离线模式下仅支持直接导入 .md / .txt；PDF、Word 与 ZIP 请先连接电脑服务', '△', 4000);
      return false;
     }
     close();
     this.mobileTreeOpen = false;
     toast(
      skippedRich > 0
       ? `已在本机导入 ${importedPaths.length} 篇笔记（${skippedRich} 个富文档需连电脑后解析）`
       : `已在本机导入 ${importedPaths.length} 篇笔记，连上电脑后会自动同步`,
      '✓',
      3400
     );
     await this.show(importedPaths[0]);
     return true;
    };

    confirmBtn?.addEventListener('click', async () => {
     if (!queue.length || confirmBtn.disabled) return;
     const targetFolder = String(folderEl?.value || '').trim();
     const keepStruct = Boolean(keepStructEl?.checked);
     confirmBtn.disabled = true;
     confirmBtn.textContent = '正在导入…';
     errBox?.classList.add('hidden');

     if (isMobileUnconfigured() || !isDesktopConnected()) {
      try {
       const ok = await runOfflineMobileImport(targetFolder, keepStruct);
       if (!ok) {
        confirmBtn.disabled = false;
        confirmBtn.textContent = `开始导入 (${queue.length})`;
       }
      } catch (err) {
       confirmBtn.disabled = false;
       confirmBtn.textContent = `开始导入 (${queue.length})`;
       toast(err?.message || '本地导入失败', '✕');
      }
      return;
     }

     try {
      // 自动分批上传（每批最多 50 个文件或 12 MB），带实时进度条、单批自动重试与容错收尾
      const CHUNK_MAX_FILES = 50;
      const CHUNK_MAX_BYTES = 12 * 1024 * 1024;
      const chunks = [];
      let curChunk = [];
      let curBytes = 0;
      for (const item of queue) {
       const sz = item.file.size || 0;
       if (curChunk.length && (curChunk.length >= CHUNK_MAX_FILES || curBytes + sz > CHUNK_MAX_BYTES)) {
        chunks.push(curChunk);
        curChunk = [];
        curBytes = 0;
       }
       curChunk.push(item);
       curBytes += sz;
      }
      if (curChunk.length) chunks.push(curChunk);

      if (progBox) progBox.classList.remove('hidden');
      const setProg = (done, total, label) => {
       const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
       if (progText) progText.textContent = label;
       if (progPct) progPct.textContent = `${pct}%`;
       if (progFill) progFill.style.width = `${pct}%`;
      };

      const allImported = [];
      const allSkipped = [];
      const allErrs = [];
      let doneCount = 0;
      let lastChunkFinalized = false;

      for (let ci = 0; ci < chunks.length; ci++) {
       const chunk = chunks[ci];
       const isLast = ci === chunks.length - 1;
       const stepLbl = chunks.length > 1
        ? isLast
          ? `最后一批写入并重算双链 (${doneCount}/${queue.length})…`
          : `正在导入第 ${ci + 1}/${chunks.length} 批 (${doneCount}/${queue.length} · 已入库 ${allImported.length} · 跳过 ${allSkipped.length})…`
        : `正在导入 ${queue.length} 个文件…`;
       setProg(doneCount, queue.length, stepLbl);
       confirmBtn.textContent = chunks.length > 1 ? `导入中 (${doneCount}/${queue.length})…` : '正在导入…';

       const buildChunkFd = () => {
        const fd = new FormData();
        const rels = [];
        for (const item of chunk) {
         fd.append('files', item.file, item.file.name);
         rels.push(effectiveRelPath(item.relPath));
        }
        fd.append('rel_paths', JSON.stringify(rels));
        fd.append('folder', targetFolder);
        fd.append('preserve_structure', keepStruct ? '1' : '0');
        fd.append('conflict', conflictPolicy);
        fd.append('defer_finalize', isLast ? '0' : '1');
        if (isLast && chunks.length > 1) {
         fd.append('finalize_all', '1');
        }
        return fd;
       };

       let chunkRes = null;
       let chunkErr = null;
       for (let attempt = 0; attempt < 2; attempt++) {
        try {
         chunkRes = await api.upload('/api/notes/import', buildChunkFd());
         chunkErr = null;
         break;
        } catch (err) {
         chunkErr = err;
         if (err?.status && err.status >= 400 && err.status < 500) break;
        }
       }

       if (chunkRes) {
        if (Array.isArray(chunkRes.imported)) allImported.push(...chunkRes.imported);
        if (Array.isArray(chunkRes.skipped)) allSkipped.push(...chunkRes.skipped);
        if (Array.isArray(chunkRes.errors)) allErrs.push(...chunkRes.errors);
        if (isLast) lastChunkFinalized = true;
       } else if (chunkErr) {
        if (chunks.length === 1) throw chunkErr;
        allErrs.push({
         source: `第 ${ci + 1} 批 (${chunk.length} 个文件)`,
         reason: chunkErr?.message || '批次上传失败',
        });
       }
       doneCount += chunk.length;
       setProg(doneCount, queue.length, `已完成 ${doneCount}/${queue.length}（新导入 ${allImported.length} · 跳过 ${allSkipped.length} · 失败 ${allErrs.length}）`);
      }

      if (allImported.length > 0 && !lastChunkFinalized) {
       setProg(queue.length, queue.length, '正在收尾重建全库双链与知识网…');
       await api.post('/api/notes/ai-apply', { ops: [{ op: 'rescan_and_sync' }], sync_graph: true }).catch(() => {});
      }

      this._folderAutoInitDone = false;
      this.mobileTreeOpen = false;
      this.mobileLinksOpen = false;

      if (allErrs.length > 0 && errBox) {
       errBox.innerHTML = `<div style="font-weight:600;font-size:12.5px;margin-bottom:4px">导入完成，但有 ${allErrs.length} 项未成功（已成功 ${allImported.length} 篇，跳过 ${allSkipped.length} 篇）</div><div class="tiny" style="line-height:1.55">${allErrs
        .slice(0, 6)
        .map((e) => `· <code class="mono">${esc(e.source || '')}</code> ${esc(e.reason || e.error_code || '')}`)
        .join('<br>')}</div>`;
       errBox.classList.remove('hidden');
       confirmBtn.disabled = false;
       confirmBtn.textContent = '关闭并刷新笔记';
       confirmBtn.onclick = async () => {
        close();
        const firstNote = allImported.find((x) => x.kind !== 'canvas') || allImported[0];
        await this.show(firstNote?.path || this.currentPath);
       };
       return;
      }

      close();
      const firstNote = allImported.find((x) => x.kind !== 'canvas') || allImported[0];
      if (allImported.length) {
       const msgParts = [`已导入 ${allImported.length} 篇`];
       if (allSkipped.length) msgParts.push(`跳过 ${allSkipped.length} 篇已有/同内容`);
       toast(msgParts.join(' · '), '✓', 3800);
       await this.show(firstNote?.path || this.currentPath);
      } else if (allSkipped.length) {
       toast(`所选 ${allSkipped.length} 篇笔记均已存在且无需重复创建，已跳过`, 'ℹ', 3000);
      } else {
       toast('未导入任何笔记，请检查文件格式', '△', 3200);
      }
     } catch (err) {
      if (!err?.status && queue.some((it) => _NOTE_IMPORT_TEXT_EXT_RE.test(it.file.name))) {
       const ok = await runOfflineMobileImport(targetFolder, keepStruct);
       if (ok) return;
      }
      confirmBtn.disabled = false;
      confirmBtn.textContent = `开始导入 (${queue.length})`;
      toast(err?.message || '导入笔记失败，请检查文件格式或体积限制', '✕', 3800);
     }
    });

    renderQueue();
   },
  });
 }
}

export function attachNotesPanels(proto) {
 composeControllerMethods(proto, _NotesPanels, 'NotesPanels');
}
