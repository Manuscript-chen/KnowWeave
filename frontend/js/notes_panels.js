/* 笔记库子模块：局部知识网叠览画布 / 批量目录整理弹窗 / 置顶归档移动重命名删除菜单 / [[双链]] 与 #标签 自动补全 */
import { api, isMobileUnconfigured } from './api.js?v=84';
import { getUiLang } from './i18n.js?v=84';
import { esc, toast, openModal, openPopover, composeControllerMethods } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';
import { pruneRecentNoteItems } from './shortcuts.js?v=84';
import { recordLocalDeletedNoteForSync } from './sync_manager.js?v=84';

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


 async openOrganizeModal(preselectPath = null) {
  let plan = { items: [], folders: this.folders || [] };
  try {
   plan = await api.post('/api/notes/organize-plan', { only_root: false });
  } catch {}
  const items = plan.items || [];
  const folderSuggestions = Array.from(
   new Set([
    ...(plan.folders || []),
    '数字电路与嵌入式',
    '数据结构与算法',
    '编程与数据库',
    '高等与工程数学',
    '学习梳理与复盘',
   ])
  );

  openModal({
   title: `笔记整理与目录收纳（共 ${items.length} 篇）`,
   width: 780,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="card" style="padding:12px 14px;background:var(--bg-subtle)">
      <div class="tiny" style="margin-bottom:6px">快捷操作：新建或输入目标文件夹，将下方已勾选的笔记统一移入（双链 <code class="mono">[[...]]</code> 与知识脉络会自动同步更新）</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
       <input class="input" id="orgBulkFolderInp" style="flex:1;min-width:180px" placeholder="输入文件夹名称，如：数字电路与嵌入式 或 课程/实验笔记">
       <button type="button" class="btn sm" id="btnOrgApplyBulkToChecked">统一填入已勾选行</button>
       <button type="button" class="btn sm ghost" id="btnOrgSelectRoot">仅勾选根目录散乱笔记</button>
       <button type="button" class="btn sm ghost" id="btnOrgSelectChanged">勾选需调整项</button>
      </div>
      <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:8px">
       ${folderSuggestions.map((f) => `<button type="button" class="chip" style="cursor:pointer" data-org-quick-f="${esc(f)}">${esc(f)}</button>`).join('')}
      </div>
     </div>

     <div style="max-height:50vh;overflow-y:auto;display:grid;gap:8px" id="orgRowsList">
      ${
       items.length
        ? items
          .map((it, idx) => {
           const checked = preselectPath ? it.path === preselectPath : it.changed;
           return `<div class="card" style="padding:10px 12px;display:grid;grid-template-columns:24px minmax(0,1.2fr) minmax(150px,1fr);gap:10px;align-items:center">
            <input type="checkbox" data-org-chk="${idx}" data-is-root="${it.current_folder === '根目录' ? '1' : '0'}" data-is-changed="${it.changed ? '1' : '0'}" ${checked ? 'checked' : ''}>
            <div style="min-width:0">
             <div style="font-weight:600;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(it.title)}</div>
             <div class="tiny">当前：<span class="mono">${esc(it.current_folder)}</span> · ${esc(it.reason || '')}</div>
            </div>
            <input class="input" data-org-target="${idx}" data-org-path="${esc(it.path)}" value="${esc(it.suggested_folder)}" placeholder="目标文件夹（留空为根目录）" style="height:31px;font-size:12.5px">
           </div>`;
          })
          .join('')
        : `<div class="tiny" style="padding:18px;text-align:center">当前笔记库暂无可收纳的笔记，可先新建文件夹或笔记。</div>`
      }
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCancelOrg">取消</button>
    <button type="button" class="btn primary" id="btnConfirmOrg">确认收纳已勾选笔记 →</button>
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCancelOrg').onclick = close;
    const bulkInp = mRoot.querySelector('#orgBulkFolderInp');
    mRoot.querySelectorAll('[data-org-quick-f]').forEach((ch) => {
     ch.onclick = () => {
      if (bulkInp) bulkInp.value = ch.dataset.orgQuickF;
     };
    });
    mRoot.querySelector('#btnOrgApplyBulkToChecked')?.addEventListener('click', () => {
     const val = bulkInp?.value?.trim() ?? '';
     if (!val) {
      toast('请先输入或点选上方文件夹名称', '△');
      return;
     }
     mRoot.querySelectorAll('[data-org-chk]').forEach((cb) => {
      if (cb.checked) {
       const idx = cb.dataset.orgChk;
       const inp = mRoot.querySelector(`[data-org-target="${idx}"]`);
       if (inp) inp.value = val;
      }
     });
     toast(`已将勾选笔记的目标目录设为 ${val} `, '✓');
    });
    mRoot.querySelector('#btnOrgSelectRoot')?.addEventListener('click', () => {
     mRoot.querySelectorAll('[data-org-chk]').forEach((cb) => {
      cb.checked = cb.dataset.isRoot === '1';
     });
    });
    mRoot.querySelector('#btnOrgSelectChanged')?.addEventListener('click', () => {
     mRoot.querySelectorAll('[data-org-chk]').forEach((cb) => {
      cb.checked = cb.dataset.isChanged === '1';
     });
    });
    mRoot.querySelector('#btnConfirmOrg').onclick = async () => {
     const moves = [];
     mRoot.querySelectorAll('[data-org-chk]').forEach((cb) => {
      if (!cb.checked) return;
      const idx = cb.dataset.orgChk;
      const inp = mRoot.querySelector(`[data-org-target="${idx}"]`);
      if (!inp) return;
      moves.push({
       path: inp.dataset.orgPath,
       target_folder: inp.value.trim(),
      });
     });
     if (!moves.length) {
      toast('请至少勾选一篇需要收纳的笔记', '△');
      return;
     }
     const res = await api.post('/api/notes/organize-apply', { moves });
     const nextPick =
      res.moved?.find((m) => m.old_path === this.currentPath)?.new_path ||
      res.moved?.[0]?.new_path ||
      this.currentPath;
     close();
     toast(`已整理收纳 ${res.count} 篇笔记，双链已自动同步`, '✓');
     await this.show(nextPick);
    };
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
}

export function attachNotesPanels(proto) {
 composeControllerMethods(proto, _NotesPanels, 'NotesPanels');
}
