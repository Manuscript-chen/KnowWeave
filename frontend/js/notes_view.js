/* Obsidian 兼容笔记库工作台：文件树 / 全文+语义+混合搜索 / 分栏实时 KaTeX 编辑器 / 反链与未链接提及 / AI 草稿箱 */
import { api, apiUrl, isDesktopConnected, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang } from './i18n.js?v=84';
import { esc, toast, flashButtonConfirm, openModal, openPopover, renderMobTopbarHTML } from './ui.js?v=84';
import { renderMarkdown, renderInlineMath, hydrateInteractiveBlocks } from './markdown.js?v=84';
import { openUnderstandSynthesisModal } from './note_understand.js?v=84';
import { getLocalSyncedNotes, saveLocalDraftNoteForSync, enqueueLocalNoteOpForSync } from './sync_manager.js?v=84';
import { ICONS } from './icons.js?v=84';
import { pruneRecentNoteItems } from './shortcuts.js?v=84';
import { attachNotesPanels } from './notes_panels.js?v=84';
import { attachNoteEditorEnhancements } from './notes_editor_tools.js?v=84';

export function resolveWikilinkCreationTarget(rawTarget, currentPath = '', defaultFolder = '') {
 const cleanedRaw = String(rawTarget || '')
  .trim()
  .replace(/\\/g, '/')
  .replace(/\.md$/i, '')
  .trim();
 const curNorm = String(currentPath || '').trim().replace(/\\/g, '/').replace(/^\/+/, '');
 const curParts = curNorm ? curNorm.split('/').filter(Boolean) : [];
 const hasCurrentNote = curParts.length > 0;
 const curFolder = curParts.length > 1 ? curParts.slice(0, -1).join('/') : '';

 if (!cleanedRaw) {
  return { title: '', folder: hasCurrentNote ? curFolder : String(defaultFolder || '').trim() };
 }

 // 相对路径 ./ 或 ../ 解析（限制在笔记库根目录内）
 if (cleanedRaw.startsWith('./') || cleanedRaw.startsWith('../')) {
  const baseSegs = curFolder ? curFolder.split('/').filter(Boolean) : [];
  const relSegs = cleanedRaw.split('/').filter(Boolean);
  const stack = [...baseSegs];
  for (const seg of relSegs) {
   if (seg === '.') continue;
   if (seg === '..') {
    if (stack.length) stack.pop();
   } else {
    stack.push(seg);
   }
  }
  const title = stack.pop() || cleanedRaw.replace(/^\.+[\/]*/, '');
  return { title: title.trim(), folder: stack.join('/') };
 }

 // 显式目录路径（如 物理/电磁学）
 const trimmedPath = cleanedRaw.replace(/^\/+/, '');
 if (trimmedPath.includes('/')) {
  const segs = trimmedPath.split('/').filter((s) => s && s !== '.' && s !== '..');
  const title = segs.pop() || trimmedPath;
  return { title: title.trim(), folder: segs.join('/') };
 }

 // 普通 [[未创建笔记]]：默认落在当前打开笔记所在目录（根目录笔记落根目录；未打开笔记时退回默认目录）
 return {
  title: trimmedPath,
  folder: hasCurrentNote ? curFolder : String(defaultFolder || '').trim(),
 };
}

export function sortNotesEntriesByLang(items, getLabel = (x) => String(x || ''), lang = '') {
 const uiLang = String(lang || getUiLang?.() || 'zh-CN').trim() || 'zh-CN';
 return [...(items || [])].sort((a, b) =>
  String(getLabel(a) || '').localeCompare(String(getLabel(b) || ''), uiLang, {
   numeric: true,
   sensitivity: 'base',
  })
 );
}

export class NotesController {
 constructor(app) {
  this.app = app;
  this.root = document.getElementById('view-notes');
  this.notes = [];
  this.folders = [];
  this.drafts = [];
  this.archivedCollapsed = true;
  this.collapsedFolders = new Set();
  this._folderAutoInitDone = false;
  this._expandedLargeFolders = new Set();
  this._justOpenedFolder = null;
  this.inlineNewFolderOpen = false;
  this.inlineNoteTargetFolder = null;
  this.currentPath = '';
  this.currentNote = null;
  this.backlinks = { backlinks: [], unlinked: [], outlinks: [], headings: [], tags: [], same_tag_notes: [] };
  this.vaultIndex = { tags: [], headings: {}, all_headings: [], heading_links: [] };
  this.activeTagFilter = '';
  this.tagQueryResult = null;
  this.rightTab = 'outline'; // outline | links | tags
  this.headingFilter = '';
  this._pendingAnchor = '';
  this.mode = (typeof window !== 'undefined' ? window.innerWidth : 1280) <= 860 ? 'preview' : 'split'; // split | preview | source
  this._desktopPreferredMode = this.mode === 'split' ? 'split' : null;
  if (typeof window !== 'undefined') {
   if (window.matchMedia) {
    this._mobMediaQuery = window.matchMedia('(max-width: 860px)');
    const onMobChange = (ev) => {
     if (ev.matches) {
      if (this.mode === 'split') {
       this._desktopPreferredMode = 'split';
       this.mode = 'preview';
       if (this.app?.currentView === 'notes') this.render();
      }
     } else if (this.mode === 'preview' && this._desktopPreferredMode === 'split') {
      this.mode = 'split';
      if (this.app?.currentView === 'notes') this.render();
     }
    };
    this._mobMediaQuery.addEventListener?.('change', onMobChange);
   }
   window.addEventListener('kw:drafts-changed', () => {
    this._refreshDraftsSilently();
   });
  }
  this.mobileTreeOpen = false;
  this.mobileLinksOpen = false;
  this.backlinksOpen = false;
  this.reviewStripOpen = false;
  this.propsExpanded = false;
  this.noteMetaOpen = false;
  this._committingTags = false;
  this._vaultSearchAbort = null;
  this._vaultSearchSeq = 0;
  this.searchMode = 'hybrid';
  this.graphOverlayOpen = false;
  this.graphOverlayExpanded = false;
  this.noteSubgraph = { nodes: [], links: [] };
  this._watchEs = null;
  this._lastExternalShaByPath = new Map();
  this._activeExternalConflictKey = null;
  this._pendingExternalConflict = null;
  this._recentSelfSave = null;
  this._extConflictCount = 0;
  this._unsavedDrafts = (() => {
   const m = new Map();
   try {
    const raw = JSON.parse(sessionStorage.getItem('kw_note_unsaved_v1') || '{}');
    if (raw && typeof raw === 'object') {
     Object.entries(raw).forEach(([k, v]) => {
      if (typeof v === 'string') m.set(k, v);
     });
    }
   } catch {}
   return m;
  })();
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
   window.addEventListener('beforeunload', () => this._snapshotCurrentDraft());
  }
 }

 _expandAncestorsOfPath(relPath) {
  const clean = String(relPath || '').replace(/\\/g, '/').replace(/^\/+/, '');
  const parts = clean.split('/').filter(Boolean);
  if (parts.length <= 1) return;
  let cur = '';
  for (let i = 0; i < parts.length - 1; i++) {
   cur = cur ? `${cur}/${parts[i]}` : parts[i];
   this.collapsedFolders.delete(cur);
  }
 }

 _buildNestedFolderTree(foldersList, activeNotes, uiLang = 'zh-CN') {
  const root = { name: '', fullPath: '', children: new Map(), files: [], totalCount: 0 };
  const ensureFolder = (folderPath) => {
   const segs = String(folderPath || '')
    .replace(/\\/g, '/')
    .split('/')
    .map((s) => s.trim())
    .filter((s) => s && s !== '根目录');
   let cur = root;
   let acc = '';
   for (const seg of segs) {
    acc = acc ? `${acc}/${seg}` : seg;
    if (!cur.children.has(seg)) {
     cur.children.set(seg, { name: seg, fullPath: acc, children: new Map(), files: [], totalCount: 0 });
    }
    cur = cur.children.get(seg);
   }
   return cur;
  };
  for (const f of foldersList || []) {
   if (f && f !== '根目录') ensureFolder(f);
  }
  const rootFiles = [];
  for (const n of activeNotes || []) {
   const parts = String(n.path || '').split('/').filter(Boolean);
   if (parts.length <= 1) {
    rootFiles.push(n);
   } else {
    const parentNode = ensureFolder(parts.slice(0, -1).join('/'));
    parentNode.files.push(n);
   }
  }
  const allFolderPaths = [];
  const allFolderMeta = [];
  const finalize = (node, depth) => {
   node.sortedFiles = sortNotesEntriesByLang(node.files, (x) => x.title || x.path, uiLang);
   const kids = Array.from(node.children.values()).sort((a, b) =>
    a.name.localeCompare(b.name, uiLang, { numeric: true, sensitivity: 'base' })
   );
   node.sortedChildren = kids;
   let sum = node.sortedFiles.length;
   for (const ch of kids) {
    sum += finalize(ch, depth + 1);
   }
   node.totalCount = sum;
   if (node.fullPath) {
    allFolderPaths.push(node.fullPath);
    allFolderMeta.push({
     fullPath: node.fullPath,
     depth,
     directFiles: node.sortedFiles.length,
     childCount: kids.length,
     totalCount: sum,
    });
   }
   return sum;
  };
  const topFolders = Array.from(root.children.values()).sort((a, b) =>
   a.name.localeCompare(b.name, uiLang, { numeric: true, sensitivity: 'base' })
  );
  for (const tf of topFolders) finalize(tf, 0);
  this._lastTreeFolderPaths = allFolderPaths;
  return {
   topFolders,
   rootFiles: sortNotesEntriesByLang(rootFiles, (x) => x.title || x.path, uiLang),
   allFolderPaths,
   allFolderMeta,
  };
 }

 _stripFrontmatter(raw) {
  return String(raw ?? '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
 }

 _snapshotCurrentDraft() {
  if (!this.currentNote || !this.currentNote.path) return;
  const srcArea = this.root?.querySelector?.('#noteSourceArea');
  if (!srcArea) return;
  const val = String(srcArea.value ?? '');
  this.currentNote.content = val;
  this.currentNote.body = this._stripFrontmatter(val);
  const isDirty = val !== (this.currentNote._savedContent ?? '');
  this.currentNote._hasUnsavedDraft = isDirty;
  if (isDirty) this._setUnsavedDraft(this.currentNote.path, val);
  else this._clearUnsavedDraft(this.currentNote.path);
 }

 ensureWatchStream() {
  if (this._watchEs || this.offline || !isDesktopConnected()) return;
  if (typeof EventSource === 'undefined') return;
  try {
   const es = new EventSource(apiUrl('/api/notes/events'));
   this._watchEs = es;
   es.addEventListener('external_note_changed', (ev) => {
    try {
     const data = JSON.parse(ev.data || '{}');
     this._handleExternalNoteChanged(data);
    } catch {}
   });
   es.addEventListener('external_note_deleted', (ev) => {
    try {
     const data = JSON.parse(ev.data || '{}');
     this._handleExternalNoteDeleted(data);
    } catch {}
   });
   es.onerror = () => {
    if (es.readyState === EventSource.CLOSED && this._watchEs === es) {
     this._watchEs = null;
    }
   };
   if (!this._watchPagehideBound && typeof window !== 'undefined') {
    this._watchPagehideBound = () => this.closeWatchStream();
    window.addEventListener('pagehide', this._watchPagehideBound);
   }
  } catch {}
 }

 closeWatchStream() {
  if (this._watchEs) {
   try {
    this._watchEs.close();
   } catch {}
   this._watchEs = null;
  }
 }

 hide() {
  this._snapshotCurrentDraft();
  if (this.offline || !isDesktopConnected()) {
   this.closeWatchStream();
  }
 }

 _isMobileNotesViewport() {
  return isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
 }

 _enqueueLocalOp(opPayload) {
  if (isDesktopConnected() || !opPayload) return;
  try {
   const kind = String(opPayload.type || opPayload.op || 'write').toLowerCase();
   if ((kind === 'folder_rename' || kind === 'folder_delete') && opPayload.pathMap && typeof opPayload.pathMap === 'object') {
    for (const [oldP, newP] of Object.entries(opPayload.pathMap)) {
     if (oldP && newP && oldP !== newP) {
      enqueueLocalNoteOpForSync?.({ type: 'rename', old_path: oldP, path: newP });
     }
    }
    return;
   }
   const mappedType = kind === 'upsert' ? 'write' : kind;
   const targetPath = String(opPayload.path || opPayload.newPath || '').trim();
   const prevPath = String(opPayload.old_path || opPayload.oldPath || '').trim();
   if (!targetPath && !prevPath) return;
   Promise.resolve(
    enqueueLocalNoteOpForSync?.({
     type: mappedType,
     path: targetPath,
     old_path: prevPath,
     ...(opPayload.content !== undefined ? { content: opPayload.content } : {}),
    })
   ).catch(() => {});
  } catch {}
 }

 _focusSourceEditorEnd() {
  requestAnimationFrame(() => {
   const ta = this.root?.querySelector?.('#noteSourceArea');
   if (!ta) return;
   try {
    ta.focus();
    const len = ta.value.length;
    ta.setSelectionRange(len, len);
   } catch {}
  });
 }

 _extractInlineTagsFromMarkdown(md) {
  const tags = new Set();
  const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
  let inFence = false;
  let inFm = lines[0]?.trim() === '---';
  const C_PREPROC = new Set(['define', 'include', 'ifdef', 'ifndef', 'endif', 'pragma', 'undef', 'else', 'elif', 'error', 'line']);
  for (let i = 0; i < lines.length; i++) {
   const ln = lines[i];
   if (inFm) {
    if (i > 0 && ln.trim() === '---') inFm = false;
    continue;
   }
   if (/^\s*```/.test(ln)) {
    inFence = !inFence;
    continue;
   }
   if (inFence || /^\s{4,}/.test(ln)) continue;
   const stripped = ln.replace(/`[^`]*`/g, ' ');
   const re = /(?:^|[\s(（,，:：])#([\u4e00-\u9fffA-Za-z0-9_\-/]{1,32})/g;
   let m;
   while ((m = re.exec(stripped))) {
    const t = String(m[1] || '').trim();
    if (!t || /^\d+$/.test(t) || C_PREPROC.has(t.toLowerCase())) continue;
    tags.add(t);
   }
  }
  return Array.from(tags);
 }

 _buildLocalVaultIndex(notes) {
  const tagCounts = new Map();
  const headings = {};
  const allHeadings = [];
  for (const n of notes || []) {
   if (!n || !n.path || n.archived) continue;
   const text = String(n.content || n.body || '');
   const fmTags = this._parseTagsList(n.frontmatter?.tags ?? n.tags ?? []);
   const inlineTags = this._extractInlineTagsFromMarkdown(text);
   for (const t of new Set([...fmTags, ...inlineTags])) {
    tagCounts.set(t, (tagCounts.get(t) || 0) + 1);
   }
   const hs = this._extractHeadingsFromText(text);
   headings[n.path] = hs;
   for (const h of hs) {
    allHeadings.push({ ...h, path: n.path, title: n.title || n.path.split('/').pop().replace(/\.md$/i, '') });
   }
  }
  const tags = Array.from(tagCounts.entries())
   .map(([tag, count]) => ({ tag, count }))
   .sort((a, b) => b.count - a.count || a.tag.localeCompare(b.tag));
  return { tags, headings, all_headings: allHeadings, heading_links: [] };
 }

 async _refreshGraphTags() {
  try {
   const res = await api.get('/api/graph/tags');
   this.graphTagRegistry = Array.isArray(res?.tags) ? res.tags : [];
  } catch {}
 }

 async _refreshSidebarOnly() {
  try {
   const [list, foldersRes, idxRes, tagRegRes] = await Promise.all([
    api.get('/api/notes/list'),
    api.get('/api/notes/folders').catch(() => ({ folders: [] })),
    api.get('/api/notes/index').catch(() => ({ tags: [], headings: {}, all_headings: [], heading_links: [] })),
    api.get('/api/graph/tags').catch(() => ({ tags: [] })),
   ]);
   this.notes = list || [];
   this.folders = foldersRes?.folders || [];
   this.vaultIndex = idxRes || { tags: [], headings: {}, all_headings: [], heading_links: [] };
   this.graphTagRegistry = Array.isArray(tagRegRes?.tags) ? tagRegRes.tags : [];
   // 仅在当前编辑器无焦点输入时安全重绘侧栏，避免打断正在输入的中文拼音/光标
   const activeEl = typeof document !== 'undefined' ? document.activeElement : null;
   const editingNow = Boolean(activeEl && activeEl.id === 'noteSourceArea');
   if (!editingNow && this.app?.currentView === 'notes') {
    this._snapshotCurrentDraft();
    this.render();
   }
  } catch {}
 }

 _saveButtonLabel(isDirty) {
  const lang = (getUiLang?.() || 'zh-CN').toLowerCase();
  const base = lang.startsWith('en') ? 'Save' : '保存';
  return isDirty ? `${base} •` : base;
 }

 _applyReviewNoteUpdate(resNote, fallbackMutator = null) {
  if (!this.currentNote) return;
  const keepDirty = Boolean(this.currentNote._hasUnsavedDraft);
  const draftContent = this.currentNote.content;
  const draftBody = this.currentNote.body;
  if (resNote) {
   this.currentNote = keepDirty
    ? { ...resNote, content: draftContent, body: draftBody, _savedContent: resNote.content || '', _hasUnsavedDraft: true }
    : { ...resNote, _savedContent: resNote.content || '', _hasUnsavedDraft: false };
  } else if (typeof fallbackMutator === 'function') {
   fallbackMutator(this.currentNote);
  }
 }

 async _handleExternalNoteChanged(ev) {
  const path = String(ev?.path || '').trim();
  if (!path) return;
  const sha256 = String(ev?.sha256 || '').trim();
  if (sha256 && this._lastExternalShaByPath.get(path) === sha256) return;

  // 应用自身刚保存完的回声兜底屏蔽
  if (
   this._recentSelfSave &&
   this._recentSelfSave.path === path &&
   Date.now() <= this._recentSelfSave.until &&
   (!this._recentSelfSave.sha256 || !sha256 || this._recentSelfSave.sha256 === sha256)
  ) {
   return;
  }
  if (sha256) {
   this._lastExternalShaByPath.set(path, sha256);
  }

  // 非当前打开的笔记：后台静默刷新目录树与索引，绝不打扰当前窗口
  if (path !== this.currentPath || !this.currentNote) {
   await this._refreshSidebarOnly();
   return;
  }

  // 获取磁盘最新正文（若事件过大未内联则补拉 /api/notes/read）
  let diskContent = typeof ev?.content === 'string' ? ev.content : null;
  if (diskContent === null) {
   try {
    const fresh = await api.get(`/api/notes/read?path=${encodeURIComponent(path)}`);
    diskContent = String(fresh?.content ?? '');
   } catch {
    return;
   }
   // 异步等待期间若用户已切换到另一篇笔记，中止对新窗口的写回
   if (path !== this.currentPath || !this.currentNote) {
    await this._refreshSidebarOnly();
    return;
   }
  }

  const srcArea = this.root?.querySelector?.('#noteSourceArea');
  const liveContent = srcArea ? String(srcArea.value ?? '') : String(this.currentNote.content ?? '');
  const savedBaseline = String(this.currentNote._savedContent ?? '');
  const isDirty = Boolean(this.currentNote._hasUnsavedDraft) || liveContent !== savedBaseline || this._unsavedDrafts.has(path);

  if (diskContent === liveContent) {
   this._clearUnsavedDraft(path);
   this.currentNote._savedContent = diskContent;
   this.currentNote._hasUnsavedDraft = false;
   if (sha256) this.currentNote.sha256 = sha256;
   return;
  }

  if (!isDirty) {
   // 窗口干净无未保存修改：平滑同步磁盘新版，0 冲突弹窗
   this.currentNote = {
    ...this.currentNote,
    content: diskContent,
    body: this._stripFrontmatter(diskContent),
    _savedContent: diskContent,
    _hasUnsavedDraft: false,
    sha256: sha256 || this.currentNote.sha256 || '',
    mtime: ev?.mtime ?? this.currentNote.mtime,
   };
   if (this.app?.currentView === 'notes') {
    this.render();
    const lang = (getUiLang?.() || 'zh-CN').toLowerCase();
    const syncMsg = lang.startsWith('en')
     ? `External edit synced for ${path}`
     : lang.startsWith('ja')
     ? `外部変更を同期しました：${path}`
     : `外部编辑器已更新 ${path}，已自动同步`;
    toast(syncMsg, '◎', 2400);
   }
   return;
  }

  // 窗口存在未保存脏草稿：绝对优先保住窗口草稿，弹出改前改后对比选择弹窗（绝不静默覆盖）
  this.currentNote.content = liveContent;
  this.currentNote.body = this._stripFrontmatter(liveContent);
  this.currentNote._hasUnsavedDraft = true;
  this._setUnsavedDraft(path, liveContent);

  const normalizedEv = { ...ev, path, sha256, content: diskContent };
  if (this.app && this.app.currentView && this.app.currentView !== 'notes') {
   this._pendingExternalConflict = { path, event: normalizedEv };
   return;
  }
  this.openExternalConflictModal(normalizedEv, liveContent);
 }

 async _handleExternalNoteDeleted(ev) {
  const path = String(ev?.path || '').trim();
  if (!path) return;
  this._lastExternalShaByPath.set(path, '__DELETED__');
  if (path !== this.currentPath) {
   await this._refreshSidebarOnly();
   return;
  }
  // 当前打开的笔记若被外部删除，保住窗口内容并提示用户可点击保存重新落盘
  this._snapshotCurrentDraft();
  if (this.currentNote && this.currentNote.path === path) {
   this.currentNote._hasUnsavedDraft = true;
   this._setUnsavedDraft(path, this.currentNote.content || '');
   const saveBtn = this.root?.querySelector?.('#btnSaveNote');
   if (saveBtn) saveBtn.textContent = this._saveButtonLabel(true);
   const lang = (getUiLang?.() || 'zh-CN').toLowerCase();
   const delMsg = lang.startsWith('en')
    ? `${path} was removed on disk; window draft is preserved — click Save to restore it.`
    : lang.startsWith('ja')
    ? `ディスク上の ${path} が削除されましたが、下書きは保持されています。保存で復元できます。`
    : `检测到硬盘上的 ${path} 已被外部移除，窗口内容已保留，点击“保存”可重新写盘`;
   toast(delMsg, '△', 4200);
  }
 }

 _setUnsavedDraft(path, content) {
  if (!path) return;
  this._unsavedDrafts.set(path, String(content ?? ''));
  try {
   const entries = Array.from(this._unsavedDrafts.entries()).slice(-12);
   sessionStorage.setItem('kw_note_unsaved_v1', JSON.stringify(Object.fromEntries(entries)));
  } catch {}
 }

 _clearUnsavedDraft(path) {
  if (!path) return;
  this._unsavedDrafts.delete(path);
  try {
   const entries = Array.from(this._unsavedDrafts.entries()).slice(-12);
   sessionStorage.setItem('kw_note_unsaved_v1', JSON.stringify(Object.fromEntries(entries)));
  } catch {}
 }

 _effectiveMode() {
  const isMob = (typeof window !== 'undefined' ? window.innerWidth : 1280) <= 860;
  if (isMob && this.mode === 'split') {
   if (!this._desktopPreferredMode) this._desktopPreferredMode = 'split';
   this.mode = 'preview';
   return 'preview';
  }
  return this.mode || (isMob ? 'preview' : 'split');
 }

 async _refreshDraftsSilently() {
  if (this.offline) return;
  try {
   const [drafts, list] = await Promise.all([
    api.get('/api/chat/drafts?status=pending').catch(() => null),
    api.get('/api/notes/list').catch(() => null),
   ]);
   let changed = false;
   if (Array.isArray(drafts)) {
    this.drafts = drafts;
    changed = true;
   }
   if (Array.isArray(list)) {
    this.notes = list;
    changed = true;
   }
   if (changed && this.app?.currentView === 'notes') {
    this.render();
   }
  } catch {}
 }

 _parseTagsList(rawFmTags) {
  const PLACEHOLDERS = new Set(['标签', 'tag', 'tags', '知识点', '关键词', '示例', '待补充', '分类']);
  const cleanOne = (raw) => {
   let s = String(raw || '').trim().replace(/^#+/, '').trim();
   // 清理未闭合括号残片（如 #脏位(Dirty Bit ）
   const openPar = (s.match(/[(（]/g) || []).length;
   const closePar = (s.match(/[)）]/g) || []).length;
   if (openPar > closePar) {
    s = s.replace(/[(（][^()（）]*$/, '').trim();
   }
   if (!s || PLACEHOLDERS.has(s.toLowerCase())) return '';
   return s;
  };
  let parts = [];
  if (Array.isArray(rawFmTags)) {
   parts = rawFmTags;
  } else {
   const str = String(rawFmTags || '').trim();
   if (str) {
    // 括号深度感知切分：仅在括号外部按逗号/顿号拆分，严禁把 #脏位(Dirty Bit) 按括号内空格劈碎
    let depth = 0;
    let cur = '';
    for (let i = 0; i < str.length; i++) {
     const ch = str[i];
     if (ch === '(' || ch === '（') depth++;
     else if ((ch === ')' || ch === '）') && depth > 0) depth--;
     if (depth === 0 && (ch === ',' || ch === '，' || ch === '、')) {
      if (cur.trim()) parts.push(cur.trim());
      cur = '';
     } else {
      cur += ch;
     }
    }
    if (cur.trim()) parts.push(cur.trim());
   }
  }
  const out = [];
  const seen = new Set();
  for (const p of parts) {
   const c = cleanOne(p);
   if (c && !seen.has(c.toLowerCase())) {
    seen.add(c.toLowerCase());
    out.push(c);
   }
  }
  return out;
 }

 _renderNotePropertiesHTML(note) {
  const fm = note?.frontmatter && typeof note.frontmatter === 'object' ? note.frontmatter : {};
  const subj = String(fm.subject || note?.subject || '').trim();
  const curSt = String(fm.status || note?.status || 'new').trim();
  const stLabels = { new: '未开始', learning: '学习中', review: '待巩固', mastered: '已学会' };
  const stLbl = stLabels[curSt] || '未开始';
  const rawM = fm.mastery ?? note?.mastery;
  const fallbackM = { new: 0, learning: 0.35, review: 0.65, mastered: 0.95 }[curSt] ?? 0;
  const mPct = Math.max(0, Math.min(100, Math.round(Number(rawM !== undefined && rawM !== null && rawM !== '' ? rawM : fallbackM) * 100)));
  const nextReview = String(fm.next_review || '').trim();
  const todayIso = (() => {
   const d = new Date();
   return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  })();
  const isReviewDue = Boolean(nextReview && /^\d{4}-\d{2}-\d{2}/.test(nextReview) && nextReview.slice(0, 10) <= todayIso);
  const styleMap = {
   deep_logic: '深度逻辑推导',
   one_page: '一页纸速记',
   onepage: '一页纸速记',
   outline: '核心大纲',
   cornell: '康奈尔笔记',
   feynman: '费曼讲解',
   cards: '速记卡片',
   exam: '考点复盘',
  };
  const originMap = {
   ai: 'AI 整理',
   ai_summary: 'AI 整理',
   summary: 'AI 整理',
   user: '个人手写',
   manual: '个人手写',
   import: '导入资料',
   idea: '随手想法',
  };
  const styleKey = String(fm.note_style || fm.style || '').trim().toLowerCase();
  const styleLbl = styleMap[styleKey] || String(fm.note_style || '').trim();
  const originKey = String(fm.origin || '').trim().toLowerCase();
  const originLbl = originMap[originKey] || String(fm.origin || '').trim();
  const sourceRaw = String(fm.source || '').trim();
  const sessMatch = sourceRaw.match(/^session-([a-zA-Z0-9_-]+)$/);
  const sourceSid = sessMatch ? sessMatch[1] : '';

  const skipKeys = new Set([
   'tags', 'title', 'subject', 'status', 'mastery', 'next_review',
   'note_style', 'style', 'origin', 'source', 'archived', 'pinned',
  ]);
  const extraEntries = Object.entries(fm)
   .filter(([k, v]) => !skipKeys.has(String(k)) && v !== null && v !== undefined && String(v).trim() !== '' && !(Array.isArray(v) && !v.length))
   .map(([k, v]) => [k, Array.isArray(v) ? v.join(' · ') : typeof v === 'object' ? JSON.stringify(v) : String(v)]);

  const extraKeyMap = {
   aliases: '别名',
   last_reviewed: '上次复盘',
   source_type: '来源类型',
   draft_id: '草稿编号',
   created: '创建时间',
   updated: '更新时间',
   confidence: '置信度',
   review_count: '复习次数',
  };

  return `<section class="kw-note-props" id="notePropertiesBar" aria-label="笔记属性">
   <div class="kw-note-props-row">
    <button type="button" class="kw-prop-pill is-interactive" data-prop-edit-subject="1" title="点击修改本篇笔记归属学科">
     <span class="kw-prop-k">学科</span>
     <span class="kw-prop-v" data-no-i18n="1">${esc(subj || '未设学科')}</span>
    </button>
    <button type="button" class="kw-prop-pill is-interactive ${this.reviewStripOpen ? 'is-active' : ''}" data-prop-open-review="1" title="点击展开掌握度与复习排期调节条">
     <span class="kw-note-dot is-${esc(curSt)}"></span>
     <span class="kw-prop-v">${esc(stLbl)}</span>
     <span class="kw-prop-meter" aria-hidden="true"><span style="width:${mPct}%"></span></span>
     <span class="mono tiny kw-num">${mPct}%</span>
    </button>
    ${
     nextReview
      ? `<span class="kw-prop-pill ${isReviewDue ? 'is-due' : ''}" title="${isReviewDue ? '已到计划复盘日，建议今天回顾' : '计划下次复习日期'}">
          <span class="kw-prop-k">${isReviewDue ? '待复盘' : '下次复习'}</span>
          <span class="mono kw-prop-v">${esc(nextReview.slice(5, 10) || nextReview)}</span>
         </span>`
      : ''
    }
    ${
     styleLbl
      ? `<span class="kw-prop-pill"><span class="kw-prop-k">体裁</span><span class="kw-prop-v">${esc(styleLbl)}</span></span>`
      : ''
    }
    ${
     originLbl
      ? `<span class="kw-prop-pill"><span class="kw-prop-k">来源</span><span class="kw-prop-v">${esc(originLbl)}</span></span>`
      : ''
    }
    ${
     sourceSid
      ? `<button type="button" class="kw-prop-pill is-link" data-jump-source-sess="${esc(sourceSid)}" title="一键回到生成本篇笔记的原对话">
          <span>回到原对话 →</span>
         </button>`
      : ''
    }
    ${
     extraEntries.length
      ? `<button type="button" class="kw-prop-pill is-subtle" data-toggle-props-detail="1" aria-expanded="${this.propsExpanded ? 'true' : 'false'}" style="margin-left:auto">
          <span>${this.propsExpanded ? '收起属性' : `属性 (${extraEntries.length})`}</span>
         </button>`
      : ''
    }
   </div>
   ${
    extraEntries.length && this.propsExpanded
     ? `<dl class="kw-note-props-table">
         ${extraEntries
          .map(
           ([k, v]) => `<div class="kw-note-prop-kv">
             <dt>${esc(extraKeyMap[k] || k)}</dt>
             <dd data-no-i18n="1">${esc(v)}</dd>
            </div>`
          )
          .join('')}
        </dl>`
     : ''
   }
  </section>`;
 }

 async show(target = null) {
  this._snapshotCurrentDraft();
  const openDrafts = Boolean(target && typeof target === 'object' && target.openDrafts);
  const openDraftId = target && typeof target === 'object' ? String(target.draftId || '') : '';
  const targetPath = typeof target === 'string' ? target : (target && typeof target === 'object' ? target.path || null : null);
  try {
   const [list, drafts, foldersRes, idxRes, tagRegRes] = await Promise.all([
    api.get('/api/notes/list'),
    api.get('/api/chat/drafts?status=pending').catch(() => []),
    api.get('/api/notes/folders').catch(() => ({ folders: [] })),
    api.get('/api/notes/index').catch(() => ({ tags: [], headings: {}, all_headings: [], heading_links: [] })),
    api.get('/api/graph/tags').catch(() => ({ tags: [] })),
   ]);
   this.offline = false;
   this.notes = list || [];
   this.drafts = drafts || [];
   this.folders = foldersRes?.folders || [];
   this.vaultIndex = idxRes || { tags: [], headings: {}, all_headings: [], heading_links: [] };
   this.graphTagRegistry = Array.isArray(tagRegRes?.tags) ? tagRegRes.tags : [];
   this.ensureWatchStream();
  } catch {
   this.offline = true;
   this.notes = await getLocalSyncedNotes();
   this.drafts = [];
   const derivedFolders = new Set();
   for (const n of this.notes || []) {
    const parts = String(n?.path || '').split('/').filter(Boolean);
    if (parts.length > 1) derivedFolders.add(parts.slice(0, -1).join('/'));
   }
   this.folders = Array.from(derivedFolders).sort();
   this.vaultIndex = this._buildLocalVaultIndex(this.notes);
  }
  const firstActive = this.notes.find((n) => !n.archived && n.pinned) || this.notes.find((n) => !n.archived);
  const pick = targetPath || this.currentPath || firstActive?.path || this.notes[0]?.path || '';
  if (openDrafts) {
   this._highlightDraftsOnce = true;
   this.mobileTreeOpen = true;
  }
  if (pick) await this.loadNote(pick);
  else this.render();
  if (openDrafts) {
   requestAnimationFrame(() => {
    const sec = this.root.querySelector('#notesDraftsSection');
    if (sec) {
     sec.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
     sec.classList.add('is-flash');
     setTimeout(() => sec.classList.remove('is-flash'), 1600);
    }
   });
  }
  if (openDraftId) {
   try {
    const d = await api.get(`/api/chat/drafts/${openDraftId}`);
    if (d) this.app.chat.showDraftReviewModal(d, d.session_id || null);
   } catch {}
  }
 }

 async openByTitle(titleOrTarget, anchor = '') {
  this._snapshotCurrentDraft();
  let rawTarget = String(titleOrTarget || '').trim();
  let rawAnchor = String(anchor || '').trim();
  if (!rawAnchor && rawTarget.includes('#')) {
   const idx = rawTarget.indexOf('#');
   rawAnchor = rawTarget.slice(idx + 1).trim();
   rawTarget = rawTarget.slice(0, idx).trim();
  }
  if (!rawTarget && rawAnchor) {
   this.scrollToHeading(rawAnchor);
   return;
  }
  const sourcePath = this.currentPath || '';
  const sourceParts = sourcePath.split('/').filter(Boolean);
  const sourceFolder = sourceParts.length > 1 ? sourceParts.slice(0, -1).join('/') : '';
  const resolvedTarget = resolveWikilinkCreationTarget(
   rawTarget,
   sourcePath,
   this.app?.defaultNoteFolder?.() || ''
  );
  const normalizedTargetRel = resolvedTarget.title
   ? (resolvedTarget.folder ? `${resolvedTarget.folder}/${resolvedTarget.title}` : resolvedTarget.title).toLowerCase()
   : '';
  const list = await api.get('/api/notes/list');
  this.notes = list || [];
  const clean = rawTarget.replace(/\\/g, '/').replace(/\.md$/i, '').trim().toLowerCase();
  const sameFolderCand = sourceFolder && !clean.includes('/') ? `${sourceFolder.toLowerCase()}/${clean}.md` : '';
  const stemOf = (p) => String(p || '').split('/').pop().replace(/\.md$/i, '').toLowerCase();
  const hit =
   (normalizedTargetRel
    ? this.notes.find(
       (n) => n.path.toLowerCase() === normalizedTargetRel || n.path.toLowerCase() === `${normalizedTargetRel}.md`
      )
    : null) ||
   this.notes.find((n) => n.path.toLowerCase() === clean || n.path.toLowerCase() === `${clean}.md`) ||
   (sameFolderCand ? this.notes.find((n) => n.path.toLowerCase() === sameFolderCand) : null) ||
   this.notes.find((n) => stemOf(n.path) === clean) ||
   this.notes.find((n) => (n.title || '').toLowerCase() === clean);
  this._pendingAnchor = rawAnchor;
  if (this.app?.currentView !== 'notes') {
   await this.app.switchView('notes');
  }
  if (hit) {
   await this.show(hit.path);
  } else if (rawTarget) {
   const { title: newTitle, folder: targetFolder } = resolvedTarget;
   const initBody = `# ${newTitle || rawTarget}\n\n${rawAnchor ? `## ${rawAnchor}\n\n` : ''}`;
   const created = await api.post('/api/notes/create', {
    title: newTitle || rawTarget,
    body: initBody,
    content: initBody,
    folder: targetFolder,
   });
   this._enqueueLocalOp({ op: 'upsert', path: created.path, content: created.content || initBody });
   const lang = (getUiLang?.() || 'zh-CN').toLowerCase();
   const createdMsg = lang.startsWith('en')
    ? `Created linked note: ${created.path}`
    : lang.startsWith('ja')
    ? `リンク先ノートを作成しました：${created.path}`
    : `已自动新建双链笔记：${created.path}`;
   toast(createdMsg, '□');
   this.app?.graph?.queuePendingAchievement?.({ name: newTitle || rawTarget, note_path: created.path, kind: 'note' });
   if (this._isMobileNotesViewport()) {
    this.mode = 'source';
    this.mobileTreeOpen = false;
    this.mobileLinksOpen = false;
   }
   await this.show(created.path);
   if (this._isMobileNotesViewport()) this._focusSourceEditorEnd();
  }
 }

 _extractHeadingsFromText(rawText) {
  const lines = String(rawText || '').replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let inFence = false;
  let inFm = lines[0]?.trim() === '---';
  for (let i = 0; i < lines.length; i++) {
   const ln = lines[i];
   if (inFm) {
    if (i > 0 && ln.trim() === '---') inFm = false;
    continue;
   }
   if (/^\s*```/.test(ln)) {
    inFence = !inFence;
    continue;
   }
   if (inFence) continue;
   const m = ln.match(/^(#{1,6})\s+(.+?)\s*#*$/);
   if (m) {
    out.push({ level: m[1].length, text: m[2].trim(), line: i + 1 });
   }
  }
  return out;
 }

 scrollToHeading(anchorText) {
  const target = String(anchorText || '').replace(/^#+/, '').trim();
  if (!target) return;
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const wanted = norm(target);
  const preview = this.root.querySelector('#noteLivePreview');
  if (preview) {
   const hs = Array.from(preview.querySelectorAll('h1, h2, h3, h4, h5, h6'));
   const hit =
    hs.find((el) => norm(el.dataset.headingText || el.textContent) === wanted) ||
    hs.find((el) => norm(el.dataset.headingText || el.textContent).includes(wanted));
   if (hit) {
    hit.scrollIntoView({ behavior: 'smooth', block: 'center' });
    hit.classList.remove('kw-heading-flash');
    void hit.offsetWidth;
    hit.classList.add('kw-heading-flash');
   }
  }
  const srcArea = this.root.querySelector('#noteSourceArea');
  if (srcArea) {
   const lines = srcArea.value.split('\n');
   let charPos = 0;
   for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(/^#{1,6}\s+(.+?)\s*#*$/);
    if (m && (norm(m[1]) === wanted || norm(m[1]).includes(wanted))) {
     srcArea.focus();
     srcArea.setSelectionRange(charPos, charPos + lines[i].length);
     const ratio = i / Math.max(1, lines.length);
     srcArea.scrollTop = Math.max(0, srcArea.scrollHeight * ratio - srcArea.clientHeight * 0.35);
     break;
    }
    charPos += lines[i].length + 1;
   }
  }
 }

 async filterByTag(tag) {
  const clean = String(tag || '').replace(/^#+/, '').trim();
  if (!clean || clean.toLowerCase() === this.activeTagFilter.toLowerCase()) {
   this.activeTagFilter = '';
   this.tagQueryResult = null;
   this.render();
   return;
  }
  this.activeTagFilter = clean;
  try {
   this.tagQueryResult = await api.get(`/api/notes/by-tag?tag=${encodeURIComponent(clean)}`);
  } catch {
   const low = clean.toLowerCase();
   const matched = (this.notes || []).filter((n) => {
    if (!n || n.archived) return false;
    const fmTags = this._parseTagsList(n.frontmatter?.tags ?? n.tags ?? []);
    const inlineTags = this._extractInlineTagsFromMarkdown(n.content || n.body || '');
    return [...fmTags, ...inlineTags].some((t) => {
     const tl = t.toLowerCase();
     return tl === low || tl.startsWith(`${low}/`);
    });
   });
   this.tagQueryResult = { tag: clean, count: matched.length, notes: matched, subtags: [] };
  }
  this.render();
 }

 async loadNote(path) {
  const seq = (this._loadNoteSeq = (this._loadNoteSeq || 0) + 1);
  this._snapshotCurrentDraft();
  try {
   const [note, bl, subg] = await Promise.all([
    api.get(`/api/notes/read?path=${encodeURIComponent(path)}`),
    api.get(`/api/notes/backlinks?path=${encodeURIComponent(path)}`).catch(() => ({ backlinks: [], unlinked: [], outlinks: [] })),
    api.get(`/api/graph/for-note?path=${encodeURIComponent(path)}`).catch(() => ({ nodes: [], links: [] })),
   ]);
   if (seq !== this._loadNoteSeq) return;
   this.offline = false;
   this.currentPath = note.path;
   this._expandAncestorsOfPath(note.path);
   const unsaved = this._unsavedDrafts.get(note.path);
   if (typeof unsaved === 'string' && unsaved !== (note.content || '')) {
    this.currentNote = {
     ...note,
     content: unsaved,
     body: this._stripFrontmatter(unsaved),
     _savedContent: note.content || '',
     _hasUnsavedDraft: true,
    };
   } else {
    this._clearUnsavedDraft(note.path);
    this.currentNote = { ...note, _savedContent: note.content || '', _hasUnsavedDraft: false };
   }
   this.backlinks = bl;
   this.noteSubgraph = subg || { nodes: [], links: [] };
  } catch (e) {
   const localList = await getLocalSyncedNotes();
   if (seq !== this._loadNoteSeq) return;
   const hit = localList.find((n) => n.path === path);
   if (hit) {
    this.offline = true;
    this.currentPath = hit.path;
    this.currentNote = hit;
    this.backlinks = { backlinks: [], unlinked: [], outlinks: [] };
    this.noteSubgraph = { nodes: [], links: [] };
   } else {
    toast(e.message || '读取笔记失败', '✕');
   }
  }
  if (seq !== this._loadNoteSeq) return;
  this.render();
  if (this._pendingAnchor) {
   const anc = this._pendingAnchor;
   this._pendingAnchor = '';
   requestAnimationFrame(() => this.scrollToHeading(anc));
  }
 }

 render() {
  const prevTreeScroll = this.root.querySelector('.vault-tree')?.scrollTop || 0;
  const prevSamePath = this._lastRenderedNotePath === this.currentPath;
  const prevPreviewScroll = prevSamePath ? this.root.querySelector('.vault-preview')?.scrollTop || 0 : 0;
  const prevLinksScroll = prevSamePath ? this.root.querySelector('.vault-backlinks')?.scrollTop || 0 : 0;
  const prevEditor = prevSamePath ? this.root.querySelector('#noteSourceArea') : null;
  const prevEditorSnap = prevEditor
   ? {
      scrollTop: prevEditor.scrollTop,
      wasFocused: document.activeElement === prevEditor,
      selStart: typeof prevEditor.selectionStart === 'number' ? prevEditor.selectionStart : null,
      selEnd: typeof prevEditor.selectionEnd === 'number' ? prevEditor.selectionEnd : null,
     }
   : null;
  this._lastRenderedNotePath = this.currentPath;
  const activeNotesAll = (this.notes || []).filter((n) => !n.archived);
  const tagMatchedSet = this.activeTagFilter
   ? new Set((this.tagQueryResult?.notes || []).map((n) => n.path))
   : null;
  const activeNotes = tagMatchedSet ? activeNotesAll.filter((n) => tagMatchedSet.has(n.path)) : activeNotesAll;
  const uiLang = getUiLang?.() || 'zh-CN';
  const pinnedNotes = sortNotesEntriesByLang(
   activeNotes.filter((n) => Boolean(n.pinned)),
   (n) => n.title || n.path,
   uiLang
  );
  const archivedNotes = sortNotesEntriesByLang(
   (this.notes || []).filter((n) => Boolean(n.archived)),
   (n) => n.title || n.path,
   uiLang
  );
  const vaultTags = (this.vaultIndex?.tags || []).slice(0, 18);
  const curHeadings = this.currentNote
   ? (this.backlinks?.headings?.length ? this.backlinks.headings : this._extractHeadingsFromText(this.currentNote.content || this.currentNote.body || ''))
   : [];
  const curTags = this.backlinks?.tags || this.currentNote?.tags || [];
  const sameTagNotes = this.backlinks?.same_tag_notes || [];

  // 构建真实多级嵌套文件夹树（彻底替代扁平 "A/B/C/D" 列表，消除父目录误报 (0) 空文件夹与千行 DOM 卡顿）
  const folderTree = this._buildNestedFolderTree(this.folders || [], activeNotes, uiLang);
  if (!this._folderAutoInitDone && activeNotes.length > 40 && folderTree.allFolderPaths.length > 1) {
   this._folderAutoInitDone = true;
   for (const info of folderTree.allFolderMeta) {
    if (info.depth >= 1 || (info.depth === 0 && info.directFiles > 30 && info.childCount === 0)) {
     this.collapsedFolders.add(info.fullPath);
    }
   }
   if (this.currentPath) {
    this._expandAncestorsOfPath(this.currentPath);
   }
  }
  const hasCollapsibleFolders = folderTree.allFolderPaths.length >= 2;
  const allFoldersCollapsed =
   hasCollapsibleFolders && folderTree.allFolderPaths.every((fp) => this.collapsedFolders.has(fp));

  const isMobNotes = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  const folderIco = ICONS.folder;
  const renderNoteRow = (it, idx, isArchived = false) => `
   <div class="tree-file kw-num-row ${it.path === this.currentPath ? 'active' : ''}${isArchived ? ' is-archived-note' : ''}${it.pinned && !isArchived ? ' is-pinned-note' : ''}" data-path="${esc(it.path)}" title="${esc(it.path)}${isMobNotes ? '' : ' · 右键或点右侧图标可置顶、归档、重命名、永久删除'}">
    <span class="kw-num-dash" aria-hidden="true"></span>
    <span class="kw-num-idx kw-num">${String(idx + 1).padStart(2, '0')}</span>
    ${it.status && it.status !== 'new' ? `<span class="kw-note-dot is-${esc(it.status)}" title="${esc({ learning: '学习中', review: '待巩固', mastered: '已掌握' }[it.status] || '')}"></span>` : ''}
    <span class="tree-file-name" data-no-i18n="1">${esc(it.title || it.path)}</span>
    <span class="tree-file-acts ${isArchived ? 'is-arch-acts' : ''}">
     ${
      isArchived
       ? `<button type="button" class="note-restore-btn" data-note-act="unarchive" data-note-path="${esc(it.path)}" title="恢复此笔记到原文件夹">${ICONS.unarchive || ''}<span>恢复</span></button>
          <button type="button" class="kw-note-row-more" data-note-act="more" data-note-path="${esc(it.path)}" title="更多操作" aria-label="更多操作">${ICONS.more}</button>`
       : `<button type="button" class="kw-note-row-more" data-note-act="more" data-note-path="${esc(it.path)}" title="置顶、重命名、移动、归档或删除" aria-label="更多笔记操作">${ICONS.more}</button>`
     }
    </span>
   </div>`;

  const pinnedSectionHTML = pinnedNotes.length
   ? `<div class="tree-pinned-section">
     <div class="tiny" style="padding:2px 6px 4px;display:flex;align-items:center;gap:5px;opacity:0.8">
      <span style="display:inline-flex;color:var(--accent)">${ICONS.pinFilled}</span>
      <span>置顶</span>
      <span class="mono" style="margin-left:auto">${pinnedNotes.length}</span>
     </div>
     <div class="tree-folder-items">${pinnedNotes.map((it, idx) => renderNoteRow(it, idx, false)).join('')}</div>
    </div>`
   : '';

  const justOpenedFolder = this._justOpenedFolder;
  this._justOpenedFolder = null;
  const FOLDER_FILE_PAGE = 60;
  const renderFolderGroup = (node, depth = 0) => {
   const folder = node.fullPath;
   const isRootFolder = Boolean(node.isRootGroup);
   const collapsed = this.collapsedFolders.has(folder);
   const isAddingHere = this.inlineNoteTargetFolder === folder;
   const subNodes = node.sortedChildren || [];
   const files = node.sortedFiles || [];
   const hasChildrenOrFiles = subNodes.length > 0 || files.length > 0;
   const showAllFiles = this._expandedLargeFolders.has(folder) || files.length <= FOLDER_FILE_PAGE;
   let visibleFiles = showAllFiles ? files : files.slice(0, FOLDER_FILE_PAGE);
   if (!showAllFiles && this.currentPath) {
    const curHit = files.find((it) => it.path === this.currentPath);
    if (curHit && !visibleFiles.includes(curHit)) {
     visibleFiles = [...visibleFiles, curHit];
    }
   }
   const hiddenFilesCount = Math.max(0, files.length - visibleFiles.length);
   const itemsAnimCls = justOpenedFolder && justOpenedFolder === folder ? ' is-just-opened' : '';
   return `
    <div class="tree-folder-group${depth > 0 ? ' is-nested' : ''}" data-folder-depth="${depth}">
     <div class="tree-folder" ${isRootFolder ? '' : `data-folder-row="${esc(folder)}"`} title="${esc(folder)} (${node.totalCount} 篇)">
      <button type="button" data-toggle-folder="${esc(folder)}" style="display:inline-flex;align-items:center;gap:5px;min-width:0;flex:1;height:100%;text-align:left;color:var(--ink-2);font-weight:${depth === 0 ? 600 : 500}">
       <span style="width:12px;flex:none;display:inline-grid;place-items:center;opacity:0.7;transform:rotate(${collapsed ? '-90deg' : '0deg'});transition:transform .16s">${ICONS.chevDown}</span>
       <span style="color:var(--accent);flex:none;display:inline-flex">${folderIco}</span>
       <span class="tree-folder-lbl" data-no-i18n="1">${esc(node.name)}</span>
       <span class="tiny mono" style="margin-left:2px;opacity:0.72;flex:none">(${node.totalCount})</span>
      </button>
      <span class="tree-folder-actions">
       <button type="button" class="icon-btn" data-add-in-folder="${esc(folder)}" title="在 ${esc(folder)} 内新建笔记" aria-label="在 ${esc(folder)} 内新建笔记">${ICONS.plus}</button>
       ${isRootFolder ? '' : `<button type="button" class="icon-btn tree-folder-more" data-folder-more="${esc(folder)}" title="重命名或删除文件夹 ${esc(folder)}" aria-label="更多文件夹操作：${esc(folder)}">${ICONS.more}</button>`}
      </span>
     </div>
     ${
      isAddingHere
       ? `<div style="padding:4px 6px 6px 18px;display:flex;gap:4px">
         <input class="input" id="inlineNoteTitleInp" style="height:28px;font-size:12px;padding:0 8px" placeholder="输入笔记名回车创建…">
         <button type="button" class="btn sm primary" id="btnConfirmInlineNote" style="height:28px;padding:0 8px">创建</button>
        </div>`
       : ''
     }
     ${
      collapsed
       ? ''
       : hasChildrenOrFiles
       ? `<div class="tree-folder-items${itemsAnimCls}">${subNodes.map((child) => renderFolderGroup(child, depth + 1)).join('')}${visibleFiles.map((it, idx) => renderNoteRow(it, idx, false)).join('')}${
          hiddenFilesCount > 0
           ? `<button type="button" class="tree-more-files-btn tiny" data-expand-folder-files="${esc(folder)}">展开其余 ${hiddenFilesCount} 篇（共 ${files.length} 篇）…</button>`
           : ''
         }</div>`
       : `<div class="tiny" style="padding:3px 8px 6px 26px;opacity:0.65">空文件夹 · 点击右侧新建笔记</div>`
     }
    </div>
   `;
  };

  const treeTopNodes = [...folderTree.topFolders];
  if (folderTree.rootFiles.length) {
   treeTopNodes.push({
    name: '根目录',
    fullPath: '根目录',
    isRootGroup: true,
    sortedChildren: [],
    sortedFiles: folderTree.rootFiles,
    totalCount: folderTree.rootFiles.length,
   });
  }
  const treeControlBarHTML = hasCollapsibleFolders
   ? `<div class="tree-ctrl-bar">
       <span class="tiny" style="color:var(--ink-3)">${activeNotes.length} 篇 · ${folderTree.allFolderPaths.length} 个目录</span>
       <button type="button" class="kw-text-link tiny" id="btnToggleAllFolders" title="${allFoldersCollapsed ? '展开全部子目录' : '收起全部子目录'}">${allFoldersCollapsed ? '全部展开' : '全部折叠'}</button>
      </div>`
   : '';
  const treeHTML = treeControlBarHTML + treeTopNodes.map((nd) => renderFolderGroup(nd, 0)).join('');

  const archivedSectionHTML = archivedNotes.length
   ? `<div class="tree-archived-section">
     <button type="button" class="tree-archived-hd" id="btnToggleArchivedNotes">
      <span style="width:12px;display:inline-grid;place-items:center;opacity:0.7;transform:rotate(${this.archivedCollapsed ? '-90deg' : '0deg'});transition:transform .16s">${ICONS.chevDown}</span>
      <span style="display:inline-flex;opacity:0.75">${ICONS.archive}</span>
      <span>已归档</span>
      <span class="tiny mono" style="margin-left:auto;opacity:0.75">${archivedNotes.length}</span>
     </button>
     ${
      this.archivedCollapsed
       ? ''
       : `<div class="tree-folder-items" style="margin-top:2px">${archivedNotes.map((it, idx) => renderNoteRow(it, idx, true)).join('')}</div>`
     }
    </div>`
   : '';

  const note = this.currentNote;
  const fmEntries = Object.entries(note?.frontmatter || {});
  const curSt = String(note?.frontmatter?.status || note?.status || 'new');
  const ST_LABELS = { new: '未开始', learning: '学习中', review: '待巩固', mastered: '已掌握' };
  const curStLabel = ST_LABELS[curSt] || '未开始';
  const blTotal = (this.backlinks?.backlinks?.length || 0) + (this.backlinks?.unlinked?.length || 0);

  this.root.innerHTML = `
   <div class="vault-layout ${this.backlinksOpen ? 'with-backlinks' : ''}">
    <div class="vault-drawer-backdrop ${(this.mobileTreeOpen || this.mobileLinksOpen) ? 'show' : ''}" id="vaultBackdrop"></div>
    <aside class="vault-tree ${this.mobileTreeOpen ? 'mobile-open' : ''}">
     <div class="row-between" style="padding:2px 4px 8px;gap:6px;flex-wrap:nowrap">
      <b style="font-size:13.5px;white-space:nowrap;flex:none">笔记</b>
      <div style="display:flex;gap:4px;align-items:center">
       <button type="button" class="icon-btn" id="btnToggleNewFolder" style="width:28px;height:28px" data-tip="新建文件夹" aria-label="新建文件夹">${ICONS.folder}</button>
       <button type="button" class="btn sm ghost" id="btnImportNotes" title="导入本地笔记（.md / .txt / .docx / .pdf / .html / .zip 或文件夹）">${ICONS.upload}<span>导入</span></button>
       <button type="button" class="btn sm primary" id="btnNewNote" title="新建笔记">${ICONS.plus}<span>笔记</span></button>
       <button type="button" class="icon-btn mobile-bar" id="btnCloseVaultTree" title="关闭" aria-label="关闭目录">${ICONS.close}</button>
      </div>
     </div>
     <div class="search-box" style="margin-bottom:8px">
      <span style="display:inline-flex;opacity:0.65">${ICONS.search}</span>
      <input id="vaultSearchInp" placeholder="搜索笔记（回车混合检索）">
      <button type="button" class="icon-btn" id="btnOrganizeNotes" style="width:24px;height:24px;margin-right:-6px" title="笔记 AI 体检、自动链接、纠错与目录整理 (${activeNotes.length})" aria-label="笔记体检与整理">${ICONS.sparkles}</button>
     </div>
     ${
      this.inlineNewFolderOpen
       ? `<div class="card" style="padding:8px;margin-bottom:8px;background:var(--bg-subtle);border-color:var(--accent)">
         <div class="tiny" style="margin-bottom:4px">新建文件夹（支持多级如 <code class="mono">嵌入式/外设</code>）</div>
         <div style="display:flex;gap:5px">
          <input class="input" id="inlineFolderNameInp" style="height:29px;font-size:12.5px" placeholder="文件夹名称…">
          <button type="button" class="btn sm primary" id="btnConfirmInlineFolder">新建</button>
         </div>
        </div>`
       : ''
     }
     <div id="vaultSearchResults"></div>
     ${
      vaultTags.length
       ? `<details class="kw-vault-tags-fold" id="vaultTagsBar" ${this.activeTagFilter ? 'open' : ''}>
          <summary class="kw-vault-tags-sum">
           <span class="tiny" style="letter-spacing:.04em"># 标签索引 (${this.vaultIndex?.tags?.length || vaultTags.length})</span>
           ${this.activeTagFilter ? `<button type="button" class="kw-text-link tiny" id="btnClearTagFilter">清除 #${esc(this.activeTagFilter)} ×</button>` : ''}
          </summary>
          <div class="kw-vault-tags-box">
           <div class="kw-vault-tag-chips">
            ${vaultTags
             .map(
              (tg) => `<button type="button" class="kw-vault-tag-chip ${this.activeTagFilter.toLowerCase() === tg.tag.toLowerCase() ? 'is-active' : ''}" data-filter-tag="${esc(tg.tag)}" title="点击按 #${esc(tg.tag)} 互查关联笔记">#${esc(tg.tag)} <span class="mono">${tg.count}</span></button>`
             )
             .join('')}
           </div>
           ${
            this.activeTagFilter && this.tagQueryResult
             ? `<div class="kw-tag-filter-summary tiny">
                 <span>命中 <b>${this.tagQueryResult.count || 0}</b> 篇含 <code class="mono">#${esc(this.activeTagFilter)}</code> 笔记</span>
                 ${(this.tagQueryResult.subtags || []).length ? `<div style="margin-top:3px">子标签：${this.tagQueryResult.subtags.slice(0, 5).map((st) => `<button type="button" class="kw-text-link tiny" data-filter-tag="${esc(st)}">#${esc(st)}</button>`).join(' ')}</div>` : ''}
                </div>`
             : ''
           }
          </div>
         </details>`
       : ''
     }
     ${
      this.drafts.length || this._highlightDraftsOnce
       ? `<div class="card kw-notes-drafts-box" id="notesDraftsSection" style="padding:8px 10px;margin-bottom:8px">
         <div class="row-between" style="margin-bottom:5px;gap:6px">
          <div class="tiny" style="font-weight:600;color:var(--ink)">AI 待确认草稿箱 (${this.drafts.length})</div>
          <button type="button" class="kw-text-link tiny" id="btnNotesGotoUnifiedDrafts">统一草稿箱 →</button>
         </div>
         ${
          this.drafts.length
           ? this.drafts
             .map(
              (d) => `<div class="tree-file kw-draft-tree-item" data-draft-id="${d.id}" style="padding-left:6px">
                ${ICONS.file}
                <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(d.payload?.title || '总结草稿')}">${esc(d.payload?.title || '总结草稿')}</span>
                <button type="button" class="icon-btn xs" data-reject-draft="${d.id}" title="移除此草稿" aria-label="移除草稿">×</button>
               </div>`
             )
             .join('')
           : `<div class="tiny" style="padding:4px 2px">草稿箱还是空的，在对话里点 存草稿箱 或 存成笔记 就会出现在这里。</div>`
         }
        </div>`
       : ''
     }
     ${pinnedSectionHTML}
     <div>${treeHTML || `<div class="tiny" style="padding:8px">暂无笔记</div>`}</div>
     ${archivedSectionHTML}
     <div class="vault-tree-foot">
      <button type="button" class="btn sm" id="btnNotesOpenKb" title="打开参考资料库（导入教材/PDF 讲义、管理笔记参考库）">${ICONS.kb}<span>参考资料库</span></button>
      <button type="button" class="btn sm ghost" id="btnNotesOpenStore" title="打开资料商城下载开放讲义与 PDF 练习册">${ICONS.archive}<span>资料商城</span></button>
     </div>
    </aside>

    <div class="vault-main">
     ${renderMobTopbarHTML({
      title: note?.title || (note?.path ? note.path.split('/').pop().replace(/\.md$/i, '') : '') || '笔记',
      titleAttr: note ? 'data-no-i18n="1"' : '',
      rightHTML: `<button type="button" class="icon-btn kw-mob-circle-btn" id="btnMobNotesDir" title="笔记目录" aria-label="笔记目录">${ICONS.listTree}</button>${
       note
        ? `<button type="button" class="icon-btn kw-mob-circle-btn" id="btnMobNotesMore" title="笔记更多操作" aria-label="笔记更多操作">${ICONS.more}</button>`
        : `<button type="button" class="icon-btn kw-mob-circle-btn" id="btnMobNotesNew" title="新建笔记" aria-label="新建笔记">${ICONS.plus}</button>`
      }`,
      extraClass: 'kw-notes-mob-topbar',
     })}
     <div class="vault-bar ${note && this._effectiveMode() === 'source' ? 'is-mob-source' : 'hide-on-mobile'}">
      <button type="button" class="btn sm ghost mobile-bar" id="btnMobileVaultTree" title="笔记目录">目录</button>
      ${note?.local_only ? `<span class="chip" style="flex:none">本机</span>` : this.offline || note?.offline_synced ? `<span class="chip" style="flex:none">已同步</span>` : ''}
      <span class="mono tiny vault-path-lbl" style="margin-right:auto" title="${esc(note?.path || '')}">
       <span class="hide-on-mobile">${esc(note?.path || (this.notes.length ? `共 ${this.notes.length} 篇笔记` : '暂无笔记'))}</span>
       <span class="mobile-only-inline" style="font-family:var(--font-sans);font-size:13px;font-weight:600;color:var(--ink)">${esc(
        note?.title ||
         (note?.path ? note.path.split('/').pop().replace(/\.md$/i, '') : '') ||
         (this.notes.length ? `共 ${this.notes.length} 篇笔记` : '暂无笔记')
       )}</span>
      </span>
      ${
       note
        ? `
       ${(() => {
        const effMode = this._effectiveMode();
        return `
       <div class="seg" id="vaultModeSeg">
        <button type="button" data-m="split" class="hide-on-mobile ${effMode === 'split' ? 'on' : ''}">分栏</button>
        <button type="button" data-m="preview" class="${effMode === 'preview' ? 'on' : ''}">阅读</button>
        <button type="button" data-m="source" class="${effMode === 'source' ? 'on' : ''}">源码</button>
       </div>`;
       })()}
       <button type="button" class="btn sm ghost ${this.reviewStripOpen ? 'on' : ''}" id="btnNoteReviewToggle" title="掌握状态：${esc(curStLabel)} · 点击设置复习排期" aria-label="掌握状态：${esc(curStLabel)}">
        ${curSt !== 'new' ? `<span class="kw-note-dot is-${esc(curSt)}"></span>` : ''}<span>${esc(curStLabel)}</span>
       </button>
       <button type="button" class="btn sm ghost hide-on-mobile ${this.backlinksOpen ? 'on' : ''}" id="btnToggleObsidianPanel" title="打开 Obsidian 风格 #小标题大纲、反向链接与 #标签互查面板">
        <span class="mono" style="font-weight:700">#</span><span>大纲 · 索引</span>${curHeadings.length || blTotal || sameTagNotes.length ? `<span class="tiny mono" style="opacity:.75">${curHeadings.length}/${blTotal + sameTagNotes.length}</span>` : ''}
       </button>
       <button type="button" class="btn sm hide-on-mobile" id="btnVaultAiMenu" title="AI 深讲、理解自测与逻辑链提炼">
        ${ICONS.sparkles}<span>AI 助学</span>
       </button>
       <button type="button" class="btn sm ${note._hasUnsavedDraft ? 'primary' : ''}" id="btnSaveNote" title="${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '保存修改' : '保存修改 (Ctrl+S)'}">${note._hasUnsavedDraft ? '保存 •' : '保存'}</button>
       <button type="button" class="icon-btn" id="btnMobileVaultMore" title="更多笔记操作（脉络叠览、反向链接、移动、复制、删除）" aria-label="更多笔记操作">${ICONS.more}</button>
       <div class="hidden" aria-hidden="true">
        <button type="button" id="btnToggleVaultGraph"></button>
        <button type="button" id="btnInsertNoteLogicDag"></button>
        <button type="button" id="btnMoveCurNote"></button>
        <button type="button" id="btnUnderstandNote"></button>
        <button type="button" id="btnTutorFromNote"></button>
        <button type="button" id="btnCopyNoteText"></button>
        <button type="button" id="btnCopyRawLatex"></button>
        <button type="button" id="btnMobileVaultLinks"></button>
        <button type="button" id="btnDelNote"></button>
       </div>
      `
        : ''
      }
     </div>

     ${(() => {
      if (!note) return '';
      const rawFmTags = note?.frontmatter?.tags ?? note?.tags ?? [];
      const tagsArr = this._parseTagsList(rawFmTags);
      const effMode = this._effectiveMode();
      const subjLabel = String(note?.frontmatter?.subject || note?.subject || '').trim() || '未设学科';
      const rawM = note?.frontmatter?.mastery ?? note?.mastery;
      const fallbackM = { new: 0, learning: 0.35, review: 0.65, mastered: 0.95 }[curSt] ?? 0;
      const mPct = Math.round(Number(rawM !== undefined && rawM !== null && rawM !== '' ? rawM : fallbackM) * 100);
      const metaFoldHTML = `<details class="kw-note-meta-fold" id="noteMetaFold" ${this.noteMetaOpen ? 'open' : ''}>
        <summary class="kw-note-meta-sum">
         <span class="kw-note-meta-sum-txt">
          <span class="kw-note-dot is-${esc(curSt)}"></span>
          <span data-no-i18n="1">${esc(subjLabel)}</span>
          <span class="kw-meta-sep">·</span>
          <span>${esc(curStLabel)} ${mPct}%</span>
          <span class="kw-meta-sep">·</span>
          <span>${tagsArr.length ? `${tagsArr.length} 个标签` : '添加 #Tag'}</span>
         </span>
         <span class="kw-note-meta-chev">${ICONS.chevDown}</span>
        </summary>
        <div class="kw-note-meta-panel">
         ${this._renderNotePropertiesHTML(note)}
         <div class="kw-note-tagbar" id="noteTagBar">
          <span class="tiny" style="flex:none">知识 #Tag：</span>
          <div class="kw-note-tag-list">
           ${
            !tagsArr.length
             ? `<span class="tiny" style="color:var(--ink-3)">未打标签（添加或造新 #Tag 自动织入知识网）</span>`
             : tagsArr
                .map(
                 (tg) => `<span class="kw-note-tag-chip" data-no-i18n="1">
                   <span>#${esc(tg)}</span>
                   <button type="button" class="kw-note-tag-rm" data-remove-note-tag="${esc(tg)}" title="移除标签 #${esc(tg)}" aria-label="移除标签 #${esc(tg)}">×</button>
                  </span>`
                )
                .join('')
           }
          </div>
          <div class="kw-note-tag-add-wrap">
           <input type="text" class="input kw-note-tag-input" id="noteTagInput" list="kwNoteTagDatalist" placeholder="+ 添加或造新 #Tag（回车）" autocomplete="off" aria-label="添加或新建知识点 Tag">
           <datalist id="kwNoteTagDatalist">
            ${(this.graphTagRegistry || []).slice(0, 60).map((t) => `<option value="${esc(t.subject ? `${t.subject}/${t.name}` : t.name)}"></option>`).join('')}
           </datalist>
           <button type="button" class="btn sm ghost" id="btnNoteSuggestTags" title="由 AI 在常量窗口内对比已有词表推荐复用或新造 Tag">AI 推荐 Tag</button>
          </div>
         </div>
        </div>
       </details>`;
      return `${effMode === 'source' ? metaFoldHTML : ''}
         <div class="vault-editor-split mode-${effMode}">
         ${
          effMode !== 'preview'
           ? `<textarea class="vault-source" id="noteSourceArea" data-edge-fade="y" spellcheck="false">${esc(note.content || '')}</textarea>`
           : ''
         }
         ${
          effMode !== 'source'
           ? `<div class="vault-preview" data-edge-fade="y">
             <div class="note-review-strip ${this.reviewStripOpen ? '' : 'is-collapsed'}" id="noteReviewStrip">
              <div class="nrs-group">
               <span class="tiny">掌握度</span>
               ${[
                ['new', '未开始'],
                ['learning', '学习中'],
                ['review', '待巩固'],
                ['mastered', curSt === 'mastered' ? '已标为学会' : '标为学会'],
               ]
                .map(([stVal, stLbl]) => {
                 return `<button type="button" class="btn sm ${curSt === stVal ? 'primary' : 'ghost'}" data-note-state="${stVal}">${stLbl}</button>`;
                })
                .join('')}
               <label style="display:inline-flex;align-items:center;gap:6px;margin-left:4px" title="手动调节本篇关联概念的掌握度">
                <input type="range" id="noteMasterySlider" min="0" max="100" step="1" value="${mPct}" aria-label="手动调节笔记掌握度滑块" style="width:86px">
                <span class="mono tiny kw-num" id="noteMasterySliderVal">${mPct}%</span>
               </label>
              </div>
              <div class="nrs-group">
               <span class="tiny">下次复习${note?.frontmatter?.next_review ? `（${esc(String(note.frontmatter.next_review))}）` : ''}</span>
               <button type="button" class="btn sm ghost" data-note-days="1">+1天</button>
               <button type="button" class="btn sm ghost" data-note-days="3">+3天</button>
               <button type="button" class="btn sm ghost" data-note-days="7">+7天</button>
               <button type="button" class="btn sm ghost" data-note-days="30">+30天</button>
               <button type="button" class="btn sm" id="btnNoteForgotCard" title="将本篇笔记要点加入待确认复习卡草稿箱">生成复习卡</button>
              </div>
             </div>
             ${metaFoldHTML}
             <div class="prose" id="noteLivePreview" data-no-i18n="1">${renderMarkdown(note.body || note.content || '')}</div>
            </div>`
           : ''
         }
        </div>`;
     })()}
     ${
      note
       ? ''
       : `<div style="padding:28px 18px 88px;max-width:560px;margin:0 auto">
           <div class="card" style="padding:20px;text-align:center">
            <div style="font-weight:600;font-size:15px;margin-bottom:6px">${
             isNativeMobileShell() || (window.innerWidth || 1280) <= 860
              ? this.notes.length
                ? `手机里已有 ${this.notes.length} 篇笔记`
                : '手机里还没有笔记'
              : this.notes.length
                ? `本机已有 ${this.notes.length} 篇笔记`
                : '还没有笔记'
            }</div>
            <div class="tiny" style="line-height:1.65;margin-bottom:14px">${
             isNativeMobileShell() || (window.innerWidth || 1280) <= 860
              ? this.notes.length
                ? '点下面任意一篇就能打开看或改，点左上角目录可以按文件夹翻找。'
                : '可以直接在手机上新写一篇笔记，也可以连同一 Wi-Fi 下的电脑把电脑笔记同步到手机里。'
              : this.notes.length
                ? '从左侧目录或下方列表点一篇笔记就能直接阅读和双栏编辑；想在手机上随时看，也可以连手机双向同步。'
                : '你可以在这台电脑上直接新建 Markdown 笔记（支持公式与双链），或者连上同一无线网络下的手机双向同步笔记。'
            }</div>
            <div style="display:flex;justify-content:center;gap:8px;flex-wrap:wrap">
             <button type="button" class="btn sm primary" id="btnEmptyNewNote">+ 新建笔记</button>
             <button type="button" class="btn sm" id="btnEmptyImportNote">${ICONS.upload}<span>导入本地笔记</span></button>
             <button type="button" class="btn sm" id="btnEmptySyncPc">${isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '⇄ 连接电脑同步笔记' : '⇄ 连接手机同步笔记'}</button>
            </div>
           </div>
           ${
            this.notes.length
             ? `<div style="display:grid;gap:8px;margin-top:12px">
                ${sortNotesEntriesByLang(this.notes, (n) => n.title || n.path, uiLang)
                 .slice(0, 24)
                 .map(
                  (n) => `<div class="card tree-file" data-path="${esc(n.path)}" style="padding:10px 14px;cursor:pointer;justify-content:space-between">
                   <span style="font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(n.title || n.path)}</span>
                   <span class="tiny mono" style="flex:none">${esc(n.path.includes('/') ? n.path.split('/')[0] : '笔记')} →</span>
                  </div>`
                 )
                 .join('')}
               </div>`
             : ''
           }
          </div>`
     }
     ${
      note && this.graphOverlayOpen
       ? `<div class="vault-graph-overlay ${this.graphOverlayExpanded ? 'expanded' : ''}" id="vaultGraphOverlay">
         <div class="vgo-head">
          <span class="vgo-title">知识网叠览 · ${this.noteSubgraph.nodes?.length || 0} 节点</span>
          <div style="display:flex;gap:4px;align-items:center">
           <button type="button" class="btn sm ghost" id="btnVgoExpand" style="height:24px;padding:0 7px;font-size:12px">${this.graphOverlayExpanded ? '收窄' : '放大'}</button>
           <button type="button" class="btn sm ghost" id="btnVgoJumpFull" style="height:24px;padding:0 7px;font-size:12px">全屏脉络 →</button>
           <button type="button" class="icon-btn" id="btnVgoClose" style="width:22px;height:22px" title="收起叠览" aria-label="收起叠览">${ICONS.close}</button>
          </div>
         </div>
         <canvas id="vaultMiniGraphCanvas"></canvas>
         <div class="vgo-foot tiny">点击关联节点可跳转对应笔记或切入知识脉络</div>
        </div>`
       : ''
     }
    </div>

    <aside class="vault-backlinks ${this.mobileLinksOpen ? 'mobile-open' : ''}">
     <div class="row-between" style="margin-bottom:8px;gap:6px">
      <div class="seg kw-ob-tabs" id="vaultRightTabSeg">
       <button type="button" data-rtab="outline" class="${this.rightTab === 'outline' ? 'on' : ''}">大纲 (${curHeadings.length})</button>
       <button type="button" data-rtab="links" class="${this.rightTab === 'links' ? 'on' : ''}">双链 (${blTotal})</button>
       <button type="button" data-rtab="tags" class="${this.rightTab === 'tags' ? 'on' : ''}">同标签 (${sameTagNotes.length})</button>
      </div>
      <button type="button" class="icon-btn" id="btnCloseVaultLinks" title="收起右侧索引栏" aria-label="收起右侧索引栏">${ICONS.close}</button>
     </div>

     ${
      this.rightTab === 'outline'
       ? `
        <div class="tiny" style="letter-spacing:.06em;margin-bottom:6px">本篇 # 小标题大纲</div>
        ${
         curHeadings.length
          ? `<div class="kw-outline-list" id="noteOutlineList">
              ${curHeadings
               .map(
                (h) => `<div class="kw-outline-row lvl-${Math.min(4, Math.max(1, h.level || 1))}">
                 <button type="button" class="kw-outline-jump" data-jump-heading="${esc(h.text)}" title="跳到第 ${h.line || 1} 行：${esc(h.text)}">
                  <span class="mono kw-outline-hash">${'#'.repeat(Math.min(3, Math.max(1, h.level || 1)))}</span>
                  <span class="kw-outline-txt">${esc(h.text)}</span>
                 </button>
                 <button type="button" class="kw-outline-copy" data-copy-hlink="${esc(h.text)}" title="复制 [[${esc(note?.title || '')}#${esc(h.text)}]]">[[#]]</button>
                </div>`
               )
               .join('')}
             </div>`
          : `<div class="tiny" style="margin-bottom:10px;opacity:.75">在正文用 <code class="mono"># 标题</code> 或 <code class="mono">## 小节</code> 建立层级索引；输入 <code class="mono">[[笔记#</code> 可快速引用任意小节。</div>`
        }
        <div class="divider"></div>
        <div class="tiny" style="letter-spacing:.06em;margin-bottom:6px">全库 # 小标题互查</div>
        <input class="input" id="vaultHeadingQueryInp" value="${esc(this.headingFilter)}" placeholder="按关键词检索全库 # 小标题…" style="height:28px;font-size:12px;margin-bottom:6px">
        <div id="vaultHeadingQueryList" class="kw-hquery-list">
         ${(() => {
          const q = (this.headingFilter || '').trim().toLowerCase();
          const pool = this.vaultIndex?.all_headings || [];
          const hits = (q ? pool.filter((x) => (x.text || '').toLowerCase().includes(q) || (x.title || '').toLowerCase().includes(q)) : pool).slice(0, 18);
          if (!hits.length) return `<div class="tiny" style="opacity:.7">未匹配到相关小标题</div>`;
          return hits
           .map(
            (h) => `<button type="button" class="kw-hquery-item" data-jump-note="${esc(h.path)}" data-jump-anchor="${esc(h.text)}" title="打开《${esc(h.title)}》并定位到 #${esc(h.text)}">
              <div class="kw-hquery-h"><span class="mono" style="color:var(--accent)">#</span> ${esc(h.text)}</div>
              <div class="tiny" style="opacity:.75">${esc(h.title)} · L${h.line || 1}</div>
             </button>`
           )
           .join('');
         })()}
        </div>
       `
       : this.rightTab === 'tags'
       ? `
        <div class="tiny" style="letter-spacing:.06em;margin-bottom:6px">本篇 # 标签 (${curTags.length})</div>
        ${
         curTags.length
          ? `<div class="kw-vault-tag-chips" style="margin-bottom:10px">
              ${curTags.map((tg) => `<button type="button" class="kw-vault-tag-chip ${this.activeTagFilter.toLowerCase() === String(tg).toLowerCase() ? 'is-active' : ''}" data-filter-tag="${esc(tg)}">#${esc(tg)}</button>`).join('')}
             </div>`
          : `<div class="tiny" style="margin-bottom:10px;opacity:.75">在正文任意处写 <code class="mono">#标签</code>（支持 <code class="mono">#算法/图论</code> 层级）即可自动归档关联。</div>`
        }
        <div class="divider"></div>
        <div class="tiny" style="letter-spacing:.06em;margin-bottom:6px">共享标签的关联笔记 (${sameTagNotes.length})</div>
        ${
         sameTagNotes.length
          ? sameTagNotes
             .map(
              (sn) => `<div class="card kw-rel-tag-card" style="padding:8px 10px;margin-bottom:6px;cursor:pointer" data-path="${esc(sn.path)}">
               <div style="font-weight:500;font-size:12.5px">${esc(sn.title || sn.path)}</div>
               <div class="kw-vault-tag-chips" style="margin-top:4px">
                ${(sn.shared_tags || []).map((t) => `<span class="kw-mini-tag">#${esc(t)}</span>`).join('')}
               </div>
               ${(sn.headings || []).length ? `<div class="tiny" style="margin-top:4px;opacity:.75">${sn.headings.slice(0, 3).map((h) => `# ${esc(h)}`).join(' · ')}</div>` : ''}
              </div>`
             )
             .join('')
          : `<div class="tiny" style="opacity:.75">暂无共享同标签的其他笔记</div>`
        }
       `
       : `
        <div class="tiny" style="letter-spacing:.08em;margin-bottom:6px">反向链接 (${this.backlinks.backlinks?.length || 0})</div>
        ${
         (this.backlinks.backlinks || []).length
          ? this.backlinks.backlinks
             .map(
              (b) => `<div class="card" style="padding:8px 10px;margin-bottom:6px;cursor:pointer" data-path="${esc(b.src)}">
               <div style="font-weight:500;font-size:12.5px">${esc(b.title || b.src)}${b.anchor ? ` <span class="kw-mini-tag">#${esc(b.anchor)}</span>` : ''}</div>
               <div class="tiny" style="margin-top:2px">${renderInlineMath(b.context || '')}</div>
              </div>`
             )
             .join('')
          : `<div class="tiny" style="margin-bottom:10px">暂无反向链接</div>`
        }
        ${
         (this.backlinks.outlinks || []).length
          ? `<div class="divider"></div>
             <div class="tiny" style="letter-spacing:.08em;margin-bottom:6px">本篇出链 (${this.backlinks.outlinks.length})</div>
             ${this.backlinks.outlinks
              .slice(0, 14)
              .map(
               (o) => `<button type="button" class="kw-hquery-item" data-jump-note="${esc(o.dst_path || '')}" data-jump-target="${esc(o.target || '')}" data-jump-anchor="${esc(o.anchor || '')}">
                 <div class="kw-hquery-h">[[${esc(o.target || '')}${o.anchor ? `#${esc(o.anchor)}` : ''}]]</div>
                 <div class="tiny" style="opacity:.7">${o.dst_path ? esc(o.dst_path) : '未创建（点击新建）'}</div>
                </button>`
              )
              .join('')}`
          : ''
        }
        <div class="divider"></div>
        <div class="tiny" style="letter-spacing:.08em;margin-bottom:6px">未链接提及 (${this.backlinks.unlinked?.length || 0})</div>
        ${
         (this.backlinks.unlinked || []).length
          ? this.backlinks.unlinked
             .map(
              (u) => `<div class="card" style="padding:8px 10px;margin-bottom:6px;border-style:dashed;cursor:pointer" data-path="${esc(u.src)}">
               <div style="font-weight:500;font-size:12.5px">${renderInlineMath(u.title || u.src)}</div>
               <div class="tiny" style="margin-top:2px">${renderInlineMath(u.context || '')}</div>
              </div>`
             )
             .join('')
          : `<div class="tiny">暂无未链接提及</div>`
        }
       `
     }
    </aside>
   </div>
  `;

  this.bindEvents();
  // 切换不同篇笔记时仅对正文编辑/阅读区做轻淡入（零位移、绝不晃动顶栏 .vault-bar 与左侧目录树）
  if (!prevSamePath && note && document.documentElement.dataset.uiMotion !== '0') {
   const docStage = this.root.querySelector('.vault-editor-split');
   if (docStage && typeof docStage.animate === 'function') {
    docStage.animate(
     [
      { opacity: 0.78 },
      { opacity: 1 },
     ],
     { duration: 130, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
    );
   }
  }
  if (prevTreeScroll > 0) {
   const nextTree = this.root.querySelector('.vault-tree');
   if (nextTree) nextTree.scrollTop = prevTreeScroll;
  }
  if (prevPreviewScroll > 0) {
   const nextPrev = this.root.querySelector('.vault-preview');
   if (nextPrev) nextPrev.scrollTop = prevPreviewScroll;
  }
  if (prevLinksScroll > 0) {
   const nextLinks = this.root.querySelector('.vault-backlinks');
   if (nextLinks) nextLinks.scrollTop = prevLinksScroll;
  }
  if (prevEditorSnap) {
   const nextEd = this.root.querySelector('#noteSourceArea');
   if (nextEd) {
    nextEd.scrollTop = prevEditorSnap.scrollTop;
    if (prevEditorSnap.wasFocused) {
     try {
      nextEd.focus({ preventScroll: true });
      if (prevEditorSnap.selStart !== null && prevEditorSnap.selEnd !== null) {
       nextEd.setSelectionRange(prevEditorSnap.selStart, prevEditorSnap.selEnd);
      }
     } catch {}
    }
   }
  }
  if (note && this.graphOverlayOpen) {
   this.mountMiniGraphOverlay();
  }
  if (
   this._pendingExternalConflict &&
   this._pendingExternalConflict.path === this.currentPath &&
   this.currentNote?._hasUnsavedDraft &&
   (!this.app?.currentView || this.app.currentView === 'notes')
  ) {
   const pending = this._pendingExternalConflict;
   this._pendingExternalConflict = null;
   requestAnimationFrame(() => this.openExternalConflictModal(pending.event, this.currentNote?.content || ''));
  }
 }

 bindEvents() {
  const hydrateNoteOpts = {
   onOpenNote: (target, anchor = '') => this.openByTitle(target, anchor),
   onTagClick: (tag) => this.filterByTag(tag),
   onJumpSession: async (sid) => {
    await this.app.switchView('chat');
    await this.app.chat.selectSession(sid);
   },
   onAskLogicNode: (nd, topic) => {
    this.app.chat.createNewSession(
     'tutor',
     `请围绕我在笔记《${topic}》逻辑链中的关键节点“${nd.title}”（${nd.summary || ''}）展开深入讲解，并附一道检验题。`,
     `深讲 · ${nd.title}`
    );
   },
  };
  const previewEl = this.root.querySelector('#noteLivePreview');
  if (previewEl) {
   hydrateInteractiveBlocks(previewEl, hydrateNoteOpts);
  }

  const openNotesKb = (e) => {
   this.mobileTreeOpen = false;
   if (typeof this.app.openStudioOverlay === 'function') {
    this.app.openStudioOverlay('kb');
   } else {
    this.app.switchView('studio', 'kb', e);
   }
  };
  this.root.querySelector('#btnNotesOpenKb')?.addEventListener('click', openNotesKb);
  this.root.querySelector('#btnNotesTreeOpenKb')?.addEventListener('click', openNotesKb);
  const openNotesStore = (e) => {
   this.mobileTreeOpen = false;
   this.app.switchView('store', { fullView: true, tab: 'docs', returnView: 'notes' }, e);
  };
  this.root.querySelector('#btnNotesOpenStore')?.addEventListener('click', openNotesStore);
  this.root.querySelector('#btnNotesTreeOpenStore')?.addEventListener('click', openNotesStore);
  let vaultBdTimer = 0;
  const syncMobileDrawers = () => {
   const anyOpen = Boolean(this.mobileTreeOpen || this.mobileLinksOpen);
   this.root.querySelector('.vault-tree')?.classList.toggle('mobile-open', Boolean(this.mobileTreeOpen));
   this.root.querySelector('.vault-backlinks')?.classList.toggle('mobile-open', Boolean(this.mobileLinksOpen));
   const bd = this.root.querySelector('#vaultBackdrop');
   if (!bd) return;
   clearTimeout(vaultBdTimer);
   if (anyOpen) {
    bd.classList.remove('is-closing');
    bd.classList.add('show');
   } else if (bd.classList.contains('show')) {
    bd.classList.remove('show');
    if (document.documentElement.dataset.uiMotion !== '0') {
     bd.classList.add('is-closing');
     vaultBdTimer = setTimeout(() => bd.classList.remove('is-closing'), 250);
    }
   }
  };
  this.root.querySelector('#btnMobileVaultTree')?.addEventListener('click', () => {
   this.mobileTreeOpen = true;
   this.mobileLinksOpen = false;
   syncMobileDrawers();
  });
  this.root.querySelector('#btnMobNotesDir')?.addEventListener('click', () => {
   this.mobileTreeOpen = true;
   this.mobileLinksOpen = false;
   syncMobileDrawers();
  });
  this.root.querySelector('#btnMobNotesNew')?.addEventListener('click', () => {
   this.root.querySelector('#btnNewNote')?.click();
  });
  this.root.querySelector('#noteMetaFold')?.addEventListener('toggle', (e) => {
   this.noteMetaOpen = Boolean(e.currentTarget?.open);
  });
  this.root.querySelector('#btnMobNotesMore')?.addEventListener('click', (e) => {
   const anchor = e.currentTarget;
   const effMode = this._effectiveMode();
   const blCount = (this.backlinks?.backlinks?.length || 0) + (this.backlinks?.unlinked?.length || 0);
   const curIsArchived = Boolean(this.currentNote?.frontmatter?.archived || this.notes.find((n) => n.path === this.currentPath)?.archived);
   const curIsPinned = Boolean(this.currentNote?.frontmatter?.pinned || this.notes.find((n) => n.path === this.currentPath)?.pinned);
   const items = [
    { value: 'toggle_mode', icon: ICONS.file, label: effMode === 'source' ? '切换到阅读视图' : '编辑源码 (Markdown)', sub: effMode === 'source' ? '返回渲染阅读排版' : '编辑原文与公式' },
    { value: 'save', icon: ICONS.check, label: '保存笔记', sub: '保存当前修改到笔记库' },
    { value: 'new_note', icon: ICONS.plus, label: '新建笔记', sub: '创建一篇新的 Markdown 笔记' },
    { value: 'import_notes', icon: ICONS.upload, label: '导入本地笔记…', sub: '支持 .md / .txt / .docx / .pdf / .canvas / .zip' },
    { value: 'ai_audit', icon: ICONS.sparkles, label: 'AI 体检与自动链接…', sub: '断链纠偏、未链接补链、噪点清理与整理' },
    { value: 'review', icon: ICONS.sparkles, label: this.reviewStripOpen ? '收起掌握度与复习条' : '掌握度与复习排期', sub: '调整掌握进度与下次复习安排' },
    { value: 'tutor', icon: ICONS.modeTutor, label: 'AI 分步深讲', sub: '围绕本篇笔记开启导师带学' },
    { value: 'understand', icon: ICONS.think, label: '理解自测与梳理', sub: '先答理解题再生成梳理笔记' },
    { value: 'links', icon: ICONS.link, label: this.mobileLinksOpen ? '收起大纲与反链' : `大纲与反向链接 (${blCount})`, sub: '查看小标题目录与关联引用' },
    { value: 'kb', icon: ICONS.kb, label: '参考资料库', sub: '搜索、导入或挂载教材与讲义' },
    ...(!curIsArchived ? [{ value: 'pin', icon: curIsPinned ? ICONS.pinFilled : ICONS.pin, label: curIsPinned ? '取消置顶' : '置顶笔记', sub: '固定在目录顶部' }] : []),
    { value: 'rename', icon: ICONS.file, label: '重命名笔记…', sub: '修改文件名并保留双链' },
    { value: 'archive', icon: ICONS.archive, label: curIsArchived ? '取消归档' : '归档保留', sub: '收纳或恢复笔记' },
    { value: 'copy', icon: ICONS.copy, label: '复制纯正文', sub: '复制去除元数据的正文' },
    { value: 'delete', icon: ICONS.trash, label: '永久删除', sub: '彻底删除本篇笔记' },
   ];
   openPopover(
    anchor,
    items,
    null,
    (act) => {
     if (act === 'toggle_mode') {
      this._snapshotCurrentDraft();
      this.mode = effMode === 'source' ? 'preview' : 'source';
      this.render();
     } else if (act === 'save') this.root.querySelector('#btnSaveNote')?.click();
     else if (act === 'new_note') this.root.querySelector('#btnNewNote')?.click();
     else if (act === 'import_notes') this.openImportNotesModal?.();
     else if (act === 'ai_audit') this.openOrganizeModal?.(null, 'audit');
     else if (act === 'review') {
      this.reviewStripOpen = !this.reviewStripOpen;
      if (this.reviewStripOpen && this.mode === 'source') this.mode = 'preview';
      this.render();
     } else if (act === 'tutor') this.root.querySelector('#btnTutorFromNote')?.click();
     else if (act === 'understand') this.root.querySelector('#btnUnderstandNote')?.click();
     else if (act === 'links') {
      this.mobileLinksOpen = !this.mobileLinksOpen;
      this.mobileTreeOpen = false;
      syncMobileDrawers();
     } else if (act === 'kb') this.root.querySelector('#btnNotesOpenKb')?.click();
     else if (act === 'pin') this.togglePinNote(this.currentPath, !curIsPinned);
     else if (act === 'rename') this.openRenameNoteModal();
     else if (act === 'archive') this.toggleArchiveNote(this.currentPath, !curIsArchived);
     else if (act === 'copy') this.root.querySelector('#btnCopyNoteText')?.click();
     else if (act === 'delete') this.root.querySelector('#btnDelNote')?.click();
    },
    { headerTitle: '笔记操作', width: 268, maxHeight: 440 }
   );
  });
  this.root.querySelector('#btnMobileVaultLinks')?.addEventListener('click', () => {
   this.mobileLinksOpen = true;
   this.mobileTreeOpen = false;
   syncMobileDrawers();
  });
  this.root.querySelector('#btnCloseVaultTree')?.addEventListener('click', () => {
   this.mobileTreeOpen = false;
   syncMobileDrawers();
  });
  this.root.querySelector('#btnCloseVaultLinks')?.addEventListener('click', () => {
   const isMob = (window.innerWidth || 1280) <= 860;
   this.mobileLinksOpen = false;
   if (isMob) {
    syncMobileDrawers();
    return;
   }
   this.backlinksOpen = false;
   this.render();
  });
  this.root.querySelector('#btnToggleObsidianPanel')?.addEventListener('click', () => {
   this.backlinksOpen = !this.backlinksOpen;
   this.render();
  });
  this.root.querySelector('#vaultRightTabSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-rtab]');
   if (!b) return;
   this.rightTab = b.dataset.rtab;
   this.render();
  });
  this.root.querySelector('#btnClearTagFilter')?.addEventListener('click', () => {
   this.filterByTag('');
  });
  this.root.querySelectorAll('[data-filter-tag]').forEach((b) => {
   b.onclick = (e) => {
    e.stopPropagation();
    this.filterByTag(b.dataset.filterTag);
   };
  });
  this.root.querySelectorAll('[data-jump-heading]').forEach((b) => {
   b.onclick = () => this.scrollToHeading(b.dataset.jumpHeading);
  });
  this.root.querySelectorAll('[data-copy-hlink]').forEach((b) => {
   b.onclick = (e) => {
    e.stopPropagation();
    const h = b.dataset.copyHlink || '';
    const title = this.currentNote?.title || (this.currentPath || '').split('/').pop().replace(/\.md$/i, '');
    const syntax = `[[${title}#${h}]]`;
    navigator.clipboard?.writeText(syntax);
    toast(`已复制小节双链：${syntax}`, '✓');
   };
  });
  this.root.querySelectorAll('[data-jump-note], [data-jump-target]').forEach((b) => {
   b.onclick = async () => {
    const p = b.dataset.jumpNote || '';
    const tgt = b.dataset.jumpTarget || '';
    const anc = b.dataset.jumpAnchor || '';
    if (p) {
     if (p === this.currentPath) {
      if (anc) this.scrollToHeading(anc);
     } else {
      this._pendingAnchor = anc;
      await this.loadNote(p);
     }
    } else if (tgt || anc) {
     await this.openByTitle(tgt, anc);
    }
   };
  });
  this.root.querySelector('#vaultHeadingQueryInp')?.addEventListener('input', (e) => {
   this.headingFilter = e.target.value || '';
   const listBox = this.root.querySelector('#vaultHeadingQueryList');
   if (!listBox) return;
   const q = this.headingFilter.trim().toLowerCase();
   const pool = this.vaultIndex?.all_headings || [];
   const hits = (q ? pool.filter((x) => (x.text || '').toLowerCase().includes(q) || (x.title || '').toLowerCase().includes(q)) : pool).slice(0, 18);
   listBox.innerHTML = hits.length
    ? hits
       .map(
        (h) => `<button type="button" class="kw-hquery-item" data-jump-note="${esc(h.path)}" data-jump-anchor="${esc(h.text)}">
          <div class="kw-hquery-h"><span class="mono" style="color:var(--accent)">#</span> ${esc(h.text)}</div>
          <div class="tiny" style="opacity:.75">${esc(h.title)} · L${h.line || 1}</div>
         </button>`
       )
       .join('')
    : `<div class="tiny" style="opacity:.7">未匹配到相关小标题</div>`;
   listBox.querySelectorAll('[data-jump-note]').forEach((btn) => {
    btn.onclick = async () => {
     const p = btn.dataset.jumpNote;
     const anc = btn.dataset.jumpAnchor || '';
     if (p === this.currentPath) this.scrollToHeading(anc);
     else {
      this._pendingAnchor = anc;
      await this.loadNote(p);
     }
    };
   });
  });
  this.root.querySelector('#btnNoteReviewToggle')?.addEventListener('click', () => {
   this.reviewStripOpen = !this.reviewStripOpen;
   if (this.reviewStripOpen && this.mode === 'source') {
    this.mode = (window.innerWidth || 1280) <= 860 ? 'preview' : 'split';
   }
   this.render();
  });
  this.root.querySelector('#btnVaultAiMenu')?.addEventListener('click', (e) => {
   openPopover(
    e.currentTarget,
    [
     { value: 'tutor', icon: ICONS.modeTutor, label: 'AI 分步深讲', sub: '围绕本篇笔记开启导师分步带学与随堂检测' },
     { value: 'understand', icon: ICONS.think, label: '理解自测与梳理', sub: '先作答理解题，再结合你的回答生成梳理笔记' },
     { value: 'logic', icon: ICONS.pluginLogicDag, label: '嵌入交互逻辑链', sub: '自动提炼章节结构并生成可视化逻辑链图谱' },
     { value: 'flash', icon: ICONS.pluginFlash, label: '提取为复习卡草稿', sub: '将本篇核心结论送入待确认闪卡草稿箱' },
    ],
    null,
    (act) => {
     if (act === 'tutor') this.root.querySelector('#btnTutorFromNote')?.click();
     else if (act === 'understand') this.root.querySelector('#btnUnderstandNote')?.click();
     else if (act === 'logic') this.root.querySelector('#btnInsertNoteLogicDag')?.click();
     else if (act === 'flash') this.root.querySelector('#btnNoteForgotCard')?.click();
    },
    { headerTitle: 'AI 笔记助学工具', width: 288 }
   );
  });
  this.root.querySelector('#vaultBackdrop')?.addEventListener('click', () => {
   this.mobileTreeOpen = false;
   this.mobileLinksOpen = false;
   syncMobileDrawers();
  });

  this.root.querySelectorAll('[data-path]').forEach((el) => {
   el.onclick = (e) => {
    if (e.target.closest('[data-note-act]')) return;
    this.mobileTreeOpen = false;
    this.mobileLinksOpen = false;
    const nextPath = el.dataset.path;
    if (nextPath && nextPath !== this.currentPath && el.classList.contains('tree-file')) {
     this.root.querySelectorAll('.vault-tree .tree-file.active').forEach((n) => n.classList.remove('active'));
     el.classList.add('active');
    }
    this.loadNote(nextPath);
   };
   el.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const p = el.dataset.path;
    const item = this.notes.find((n) => n.path === p) || { path: p, title: p.split('/').pop().replace(/\.md$/i, ''), archived: false };
    const pointAnchor = {
     classList: { add() {}, remove() {} },
     contains: () => false,
     getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY, width: 0, height: 0 }),
    };
    this.openNoteContextMenu(pointAnchor, item);
   });
  });

  this.root.querySelectorAll('[data-note-act]').forEach((btn) => {
   btn.onclick = async (e) => {
    e.stopPropagation();
    const act = btn.dataset.noteAct;
    const p = btn.dataset.notePath;
    if (!p) return;
    const item = this.notes.find((n) => n.path === p) || { path: p, title: p.split('/').pop().replace(/\.md$/i, ''), archived: false };
    if (act === 'pin') await this.togglePinNote(p, !item.pinned);
    else if (act === 'archive') await this.toggleArchiveNote(p, true);
    else if (act === 'unarchive') await this.toggleArchiveNote(p, false);
    else if (act === 'delete') this.confirmDeleteNoteByPath(p, item.title || p);
    else if (act === 'more') this.openNoteContextMenu(btn, item);
   };
  });

  this.root.querySelector('#btnToggleArchivedNotes')?.addEventListener('click', () => {
   this.archivedCollapsed = !this.archivedCollapsed;
   this.render();
  });

  this.root.querySelector('#btnNotesGotoUnifiedDrafts')?.addEventListener('click', () => {
   this.app.switchView('learn', { tab: 'drafts' });
  });

  this.root.querySelectorAll('[data-reject-draft]').forEach((btn) => {
   btn.onclick = async (e) => {
    e.stopPropagation();
    const did = btn.dataset.rejectDraft;
    await api.post(`/api/chat/drafts/${did}/reject`, {}).catch(() => {});
    this.drafts = (this.drafts || []).filter((x) => x.id !== did);
    this.app.chat?.refreshSessions?.().catch(() => {});
    toast('已从草稿箱移除', '✓');
    this.render();
   };
  });

  this.root.querySelectorAll('[data-draft-id]').forEach((el) => {
   el.onclick = async (e) => {
    if (e.target.closest('[data-reject-draft]')) return;
    const d = await api.get(`/api/chat/drafts/${el.dataset.draftId}`);
    this.app.chat.showDraftReviewModal(d, d.session_id || null);
   };
  });

  this.root.querySelector('#btnToggleVaultGraph')?.addEventListener('click', () => {
   this.graphOverlayOpen = !this.graphOverlayOpen;
   this.render();
  });
  this.root.querySelector('#btnVgoExpand')?.addEventListener('click', () => {
   this.graphOverlayExpanded = !this.graphOverlayExpanded;
   this.render();
  });
  this.root.querySelector('#btnVgoClose')?.addEventListener('click', () => {
   this.graphOverlayOpen = false;
   this.render();
  });
  this.root.querySelector('#btnVgoJumpFull')?.addEventListener('click', () => {
   const focusTarget = this.noteSubgraph?.direct_ids?.[0] || this.currentNote?.title || null;
   this.app.switchView('graph', focusTarget);
  });

  this.root.querySelector('#vaultModeSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-m]');
   if (!b) return;
   this._snapshotCurrentDraft();
   const nextMode = b.dataset.m;
   const isMob = (window.innerWidth || 1280) <= 860;
   this.mode = isMob && nextMode === 'split' ? 'preview' : nextMode;
   if (!isMob) this._desktopPreferredMode = this.mode === 'split' ? 'split' : null;
   this.render();
  });

  const srcArea = this.root.querySelector('#noteSourceArea');
  if (srcArea) {
   this._attachEditorAutocomplete(srcArea);
   this._cleanupNoteTools?.();
   this._cleanupNoteTools = attachNoteEditorEnhancements(srcArea, {
    app: this.app,
    onInsertLogicDag: () => this.root.querySelector('#btnInsertNoteLogicDag')?.click(),
   });
   srcArea.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
     e.preventDefault();
     this.root.querySelector('#btnSaveNote')?.click();
    }
   });
   const syncDraftFromSource = () => {
    this.currentNote.content = srcArea.value;
    this.currentNote.body = this._stripFrontmatter(srcArea.value);
    const isDirty = srcArea.value !== (this.currentNote._savedContent ?? '');
    this.currentNote._hasUnsavedDraft = isDirty;
    if (isDirty) this._setUnsavedDraft(this.currentNote.path, srcArea.value);
    else this._clearUnsavedDraft(this.currentNote.path);
    const saveBtn = this.root.querySelector('#btnSaveNote');
    if (saveBtn) saveBtn.textContent = this._saveButtonLabel(isDirty);
    if (previewEl) {
     previewEl.innerHTML = renderMarkdown(this.currentNote.body);
     hydrateInteractiveBlocks(previewEl, hydrateNoteOpts);
    }
   };
   srcArea.addEventListener('input', syncDraftFromSource);
   srcArea.addEventListener('change', syncDraftFromSource);
   srcArea.addEventListener('blur', () => this._snapshotCurrentDraft());
  }

  this.root.querySelector('#btnSaveNote')?.addEventListener('click', async () => {
   if (!this.currentNote) return;
   const content = srcArea ? srcArea.value : this.currentNote.content;
   const targetPath = this.currentNote.path;
   this._recentSelfSave = { path: targetPath, sha256: '', until: Date.now() + 2500 };
   try {
    const saved = await api.put('/api/notes/write', { path: targetPath, content });
    this._enqueueLocalOp({ op: 'upsert', path: saved.path || targetPath, content });
    this._recentSelfSave = { path: saved.path, sha256: saved.sha256 || '', until: Date.now() + 2500 };
    if (saved.sha256) this._lastExternalShaByPath.set(saved.path, saved.sha256);
    this._pendingExternalConflict = null;
    this._clearUnsavedDraft(saved.path);
    this.currentNote = { ...saved, _savedContent: saved.content || '', _hasUnsavedDraft: false };
    this.app?.graph?.queuePendingAchievement?.({ name: saved.title || this.currentNote.title || '', note_path: saved.path, kind: 'note' });
    const saveBtnEl = this.root.querySelector('#btnSaveNote');
    if (saveBtnEl) flashButtonConfirm(saveBtnEl, '已保存', { durationMs: 1500 });
    window.dispatchEvent(new CustomEvent('kw:notes-changed'));
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_save' } }));
    await this.show(saved.path);
   } catch {
    const localSaved = await saveLocalDraftNoteForSync(this.currentNote.path, content);
    this.currentNote = localSaved;
    toast(
     isNativeMobileShell() || (window.innerWidth || 1280) <= 860
      ? '手机现在没连电脑，已先存进手机里，下次连电脑会自动同步过去'
      : '本机后台暂未响应，修改已先保存在本地缓存，服务恢复后会自动写入',
     '◎'
    );
   }
  });

  // 笔记 4 态显式手标掌握度 + 滑块手动调节 + 快捷复习排期 + 想不起出一张草稿卡
  this.root.querySelectorAll('[data-note-state]').forEach((btn) => {
   btn.onclick = async () => {
    if (!this.currentNote) return;
    this._snapshotCurrentDraft();
    const stVal = btn.dataset.noteState;
    try {
     const res = await api.post('/api/notes/review', { path: this.currentNote.path, mastery_state: stVal, source: 'notes_manual' });
     this._applyReviewNoteUpdate(res?.note, (cur) => {
      cur.frontmatter = { ...(cur.frontmatter || {}), status: stVal };
     });
     window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
     window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_state' } }));
     toast(`已手动标定：${btn.textContent.trim()}`, '✓');
     this.render();
    } catch {
     this.currentNote.frontmatter = { ...(this.currentNote.frontmatter || {}), status: stVal };
     toast(
      isNativeMobileShell() || (window.innerWidth || 1280) <= 860
       ? '手机离线已先记下状态，下次和电脑同步时一起更新'
       : '离线状态下已临时标记，同步后生效',
      '◎'
     );
     this.render();
    }
   };
  });

  const noteSlider = this.root.querySelector('#noteMasterySlider');
  const noteSliderVal = this.root.querySelector('#noteMasterySliderVal');
  noteSlider?.addEventListener('input', () => {
   if (noteSliderVal) noteSliderVal.textContent = `${noteSlider.value}%`;
  });
  noteSlider?.addEventListener('change', async () => {
   if (!this.currentNote) return;
   this._snapshotCurrentDraft();
   const pct = Math.max(0, Math.min(100, Number(noteSlider.value || 0)));
   try {
    const res = await api.post('/api/notes/review', {
     path: this.currentNote.path,
     mastery: Number((pct / 100).toFixed(2)),
     source: 'notes_slider',
    });
    this._applyReviewNoteUpdate(res?.note);
    window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_mastery' } }));
    toast(`已手动调节本篇掌握度为 ${pct}%`, '✓');
    this.render();
   } catch (e) {
    toast(e?.message || '保存掌握度失败', '✕');
   }
  });

  // 笔记属性条交互：展开/收起自定义 YAML、点掌握度展开调节条、修改学科、一键回到原对话
  this.root.querySelector('[data-toggle-props-detail]')?.addEventListener('click', () => {
   this.propsExpanded = !this.propsExpanded;
   this.render();
  });
  this.root.querySelector('[data-prop-open-review]')?.addEventListener('click', () => {
   this.reviewStripOpen = !this.reviewStripOpen;
   this.render();
  });
  this.root.querySelector('[data-jump-source-sess]')?.addEventListener('click', async (ev) => {
   const targetSid = String(ev.currentTarget.dataset.jumpSourceSess || '').trim();
   if (!targetSid) return;
   const chat = this.app?.chat;
   if (!chat) return;
   let sess = chat.getSession?.(targetSid);
   if (!sess && !isMobileUnconfigured()) {
    const detail = await api.get(`/api/chat/sessions/${encodeURIComponent(targetSid)}`).catch(() => null);
    const sObj = detail?.session || (detail && detail.id ? detail : null);
    if (sObj?.id) {
     if (!chat.sessions.some((x) => x.id === sObj.id)) chat.sessions.unshift(sObj);
     sess = sObj;
    }
   }
   if (!sess) {
    toast('原对话已不在会话列表中（可能已被删除）', '△');
    return;
   }
   chat.homeMode = 'chat';
   if (this.app.currentView !== 'chat') {
    await this.app.switchView('chat', null, ev);
   }
   await chat.selectSession(targetSid);
  });
  this.root.querySelector('[data-prop-edit-subject]')?.addEventListener('click', () => {
   if (!this.currentNote) return;
   const curSubj = String(this.currentNote?.frontmatter?.subject || this.currentNote?.subject || '').trim();
   const knownSubjects = Array.from(
    new Set([
     ...(this.notes || []).map((n) => String(n?.subject || '').trim()).filter(Boolean),
     '高等数学', '线性代数', '概率统计', '操作系统', '计算机组成原理', '数据结构与算法', '计算机网络', '英语', '政治', '嵌入式系统',
    ])
   ).slice(0, 12);
   openModal({
    title: '修改笔记归属学科',
    width: 420,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <input class="input" id="kwNoteSubjInp" value="${esc(curSubj)}" placeholder="输入学科名，如 操作系统、高等数学、英语…">
      <div style="display:flex;gap:6px;flex-wrap:wrap">
       ${knownSubjects.map((s) => `<button type="button" class="chip" style="cursor:pointer" data-pick-note-subj="${esc(s)}">${esc(s)}</button>`).join('')}
      </div>
     </div>
    `,
    footHTML: `<button type="button" class="btn ghost" id="btnCancelNoteSubj">取消</button><button type="button" class="btn primary" id="btnSaveNoteSubj">保存学科</button>`,
    onMount: (mRoot, close) => {
     const inp = mRoot.querySelector('#kwNoteSubjInp');
     const saveBtn = mRoot.querySelector('#btnSaveNoteSubj');
     setTimeout(() => { inp?.focus(); inp?.select(); }, 30);
     mRoot.querySelectorAll('[data-pick-note-subj]').forEach((b) => {
      b.onclick = () => { if (inp) inp.value = b.dataset.pickNoteSubj || ''; };
     });
     mRoot.querySelector('#btnCancelNoteSubj').onclick = close;
     const doSave = async () => {
      const nextSubj = String(inp?.value || '').trim();
      if (saveBtn) saveBtn.disabled = true;
      try {
       const updated = await api.patch('/api/notes/frontmatter', {
        path: this.currentNote.path,
        changes: { subject: nextSubj },
       });
       this.currentNote = {
        ...this.currentNote,
        ...updated,
        subject: nextSubj,
        frontmatter: { ...(this.currentNote.frontmatter || {}), ...(updated?.frontmatter || {}), subject: nextSubj },
       };
       close();
       window.dispatchEvent(new CustomEvent('kw:notes-changed'));
       window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_subject' } }));
       this.render();
       toast(nextSubj ? `已更新归属学科为“${nextSubj}”` : '已清空归属学科', '✓');
      } catch (e) {
       toast(e?.message || '更新学科失败', '✕');
       if (saveBtn) saveBtn.disabled = false;
      }
     };
     saveBtn.onclick = doSave;
     inp?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); doSave(); }
     });
    },
   });
  });

  // 笔记多对多 #Tag 实时增删与 AI 推荐（带并发锁与加载状态反馈，防重复回车阻塞）
  const commitNoteTags = async (nextTags) => {
   if (!this.currentNote || this._committingTags) return;
   const clean = this._parseTagsList(nextTags);
   this._committingTags = true;
   const liveTagInp = this.root.querySelector('#noteTagInput');
   const sugBtn = this.root.querySelector('#btnNoteSuggestTags');
   const prevPh = liveTagInp?.placeholder || '';
   if (liveTagInp) {
    liveTagInp.disabled = true;
    liveTagInp.placeholder = '同步标签中…';
   }
   if (sugBtn) sugBtn.disabled = true;
   try {
    const updated = await api.patch('/api/notes/frontmatter', {
     path: this.currentNote.path,
     changes: { tags: clean },
    });
    this.currentNote = {
     ...this.currentNote,
     ...updated,
     tags: updated?.tags || clean,
     frontmatter: { ...(this.currentNote.frontmatter || {}), ...(updated?.frontmatter || {}), tags: clean },
    };
    this._refreshGraphTags?.();
    window.dispatchEvent(new CustomEvent('kw:daily-dirty'));
    window.dispatchEvent(new CustomEvent('kw:notes-changed'));
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'note_tags' } }));
    this.render();
    toast(clean.length ? `已同步 ${clean.length} 个知识 #Tag 至知识网` : '已清空标签，该笔记不再挂载于知识网', '✓');
   } catch (e) {
    toast(e?.message || '更新标签失败', '✕');
   } finally {
    this._committingTags = false;
    const restoredInp = this.root.querySelector('#noteTagInput');
    const restoredSug = this.root.querySelector('#btnNoteSuggestTags');
    if (restoredInp) {
     restoredInp.disabled = false;
     if (prevPh) restoredInp.placeholder = prevPh;
    }
    if (restoredSug) restoredSug.disabled = false;
   }
  };
  const currentNoteTagsList = () => {
   const rawFm = this.currentNote?.frontmatter?.tags ?? this.currentNote?.tags ?? [];
   return this._parseTagsList(rawFm);
  };
  this.root.querySelectorAll('[data-remove-note-tag]').forEach((btn) => {
   btn.onclick = () => {
    const rmKey = String(btn.dataset.removeNoteTag || '').toLowerCase();
    commitNoteTags(currentNoteTagsList().filter((tg) => tg.toLowerCase() !== rmKey));
   };
  });
  const tagInp = this.root.querySelector('#noteTagInput');
  tagInp?.addEventListener('keydown', (e) => {
   if (e.key !== 'Enter' || e.isComposing) return;
   e.preventDefault();
   const raw = String(tagInp.value || '').trim().replace(/^#+/, '');
   if (!raw) return;
   tagInp.value = '';
   commitNoteTags([...currentNoteTagsList(), raw]);
  });
  this.root.querySelector('#btnNoteSuggestTags')?.addEventListener('click', async () => {
   if (!this.currentNote) return;
   toast('正在比对已有 Tag 词表生成推荐…', '✓');
   try {
    const res = await api.post('/api/graph/suggest-tags', { path: this.currentNote.path });
    const matched = res?.matched_tags || [];
    const created = res?.new_tags || [];
    const sugLinks = res?.suggested_links || [];
    openModal({
     title: 'AI 知识 #Tag 与关联推荐',
     width: 520,
     bodyHTML: `
      <div style="display:grid;gap:12px">
       <div class="tiny">基于 O(1) 局部词表召回（${Number(res?.window_size || 0)} 个近邻标签），优先复用已有 Tag 避免同义分裂：</div>
       <div>
        <div class="tiny" style="margin-bottom:6px">建议复用的已有 #Tag</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
         ${matched.length ? matched.map((tg) => `<label class="chip" style="cursor:pointer;display:inline-flex;align-items:center;gap:4px"><input type="checkbox" data-sug-tag="${esc(tg)}" checked><span>#${esc(tg)}</span></label>`).join('') : '<span class="tiny">暂无直接命中的已有标签</span>'}
        </div>
       </div>
       <div>
        <div class="tiny" style="margin-bottom:6px">建议新造的知识点 #Tag</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
         ${created.length ? created.map((tg) => `<label class="chip accent" style="cursor:pointer;display:inline-flex;align-items:center;gap:4px"><input type="checkbox" data-sug-tag="${esc(tg)}" checked><span>+${esc(tg)}</span></label>`).join('') : '<span class="tiny">无需新造标签</span>'}
        </div>
       </div>
       ${sugLinks.length ? `<div><div class="tiny" style="margin-bottom:4px">建议补充的有向关联（仅作参考）</div>${sugLinks.map((l) => `<div class="tiny">· ${esc(l.from)} → ${esc(l.type)} → ${esc(l.to)}${l.reason ? `（${esc(l.reason)}）` : ''}</div>`).join('')}</div>` : ''}
      </div>
     `,
     footHTML: `<button type="button" class="btn" id="btnCancelSugTags">取消</button><button type="button" class="btn primary" id="btnApplySugTags">写入选中 #Tag</button>`,
     onMount: (mRoot, close) => {
      mRoot.querySelector('#btnCancelSugTags').onclick = close;
      mRoot.querySelector('#btnApplySugTags').onclick = async () => {
       const picked = Array.from(mRoot.querySelectorAll('[data-sug-tag]:checked')).map((el) => el.dataset.sugTag);
       close();
       if (picked.length) await commitNoteTags([...currentNoteTagsList(), ...picked]);
      };
     },
    });
   } catch (e) {
    toast(e?.message || '获取 Tag 推荐失败', '✕');
   }
  });

  this.root.querySelectorAll('[data-note-days]').forEach((btn) => {
   btn.onclick = async () => {
    if (!this.currentNote) return;
    this._snapshotCurrentDraft();
    const days = Number(btn.dataset.noteDays || 1);
    try {
     const res = await api.post('/api/notes/review', { path: this.currentNote.path, days });
     this._applyReviewNoteUpdate(res?.note);
     toast(`已排期 ${days} 天后复习本篇笔记`, '✓');
     this.render();
    } catch (e) {
     toast(
      e.message ||
       (isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '手机没连电脑时暂时改不了复习排期' : '离线状态暂无法写入排期'),
      '△'
     );
    }
   };
  });

  this.root.querySelector('#btnNoteForgotCard')?.addEventListener('click', async () => {
   if (!this.currentNote) return;
   const title = this.currentNote.title || this.currentNote.path;
   const plain = String(this.currentNote.body || this.currentNote.content || '')
    .replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '')
    .replace(/```[\s\S]*?```/g, '')
    .replace(/[#>*`]/g, '')
    .trim()
    .slice(0, 220);
   const draftItem = {
    kind: 'card',
    title: `回顾笔记：${title}`,
    payload: { front: `请用自己的话复述笔记《${title}》的核心结论与关键推导`, back: plain },
    source_type: 'note',
    source_ref: this.currentNote.path,
   };
   try {
    await api.post('/api/learn/drafts', { items: [draftItem] });
    toast('已放进待确认复习卡草稿箱（附带来源笔记回链）', '✓');
   } catch {
    try {
     const prev = JSON.parse(localStorage.getItem('kw_study_drafts_v1') || '[]');
     prev.unshift({ id: `ldr_${Date.now().toString(36)}`, status: 'pending', created: new Date().toISOString(), ...draftItem });
     localStorage.setItem('kw_study_drafts_v1', JSON.stringify(prev));
    } catch {}
    toast(
     isNativeMobileShell() || (window.innerWidth || 1280) <= 860 ? '已先存进手机的待确认草稿箱' : '离线状态已暂存至本机待确认草稿箱',
     '✓'
    );
   }
  });

  this.root.querySelector('#btnCopyNoteText')?.addEventListener('click', () => {
   if (!this.currentNote) return;
   const bodyOnly = (srcArea ? srcArea.value : (this.currentNote.body || this.currentNote.content || '')).replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
   navigator.clipboard?.writeText(bodyOnly);
   toast('已复制笔记正文内容', '✓');
  });

  this.root.querySelector('#btnCopyRawLatex')?.addEventListener('click', () => {
   if (!this.currentNote) return;
   const raw = srcArea ? srcArea.value : (this.currentNote.body || this.currentNote.content || '');
   navigator.clipboard?.writeText(raw);
   toast('已复制带公式的 Markdown 源码', '⊞');
  });

  this.root.querySelector('#btnUnderstandNote')?.addEventListener('click', () => {
   if (!this.currentNote) return;
   const rawBody = srcArea ? srcArea.value.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '') : (this.currentNote.body || this.currentNote.content || '');
   const parts = (this.currentNote.path || '').split('/');
   const curFolder = parts.length > 1 ? parts.slice(0, -1).join('/') : (this.app.defaultNoteFolder?.() || '学习梳理');
   openUnderstandSynthesisModal({
    path: this.currentNote.path,
    title: this.currentNote.title || this.currentNote.path,
    content: rawBody,
    defaultFolder: curFolder,
    onSaved: (p) => this.show(p),
   });
  });

  this.root.querySelector('#btnDelNote')?.addEventListener('click', () => {
   if (!this.currentNote) return;
   this.confirmDeleteNoteByPath(this.currentNote.path, this.currentNote.title || this.currentNote.path);
  });

  const safeMathSlice = (raw, maxLen = 82) => {
   const s = String(raw || '').trim();
   if (s.length <= maxLen) return s;
   let cut = s.slice(0, maxLen);
   // 避免在行内公式 $...$ 中间截断产生孤立 $
   const dollars = (cut.match(/(?<!\\)\$/g) || []).length;
   if (dollars % 2 === 1) {
    const closeIdx = s.indexOf('$', maxLen);
    if (closeIdx > 0 && closeIdx <= maxLen + 26) {
     cut = s.slice(0, closeIdx + 1);
    } else {
     const lastOpen = cut.lastIndexOf('$');
     if (lastOpen > 8) cut = cut.slice(0, lastOpen).trim();
    }
   }
   return cut.replace(/[，、,;；:\s]+$/, '') + (cut.length < s.length ? '…' : '');
  };

  this.root.querySelector('#btnInsertNoteLogicDag')?.addEventListener('click', async () => {
   if (!this.currentNote) return;
   const fullRaw = srcArea ? srcArea.value : (this.currentNote.content || '');
   if (/```logicdag\b/i.test(fullRaw)) {
    toast('当前笔记已包含交互式知识逻辑链图谱', '◎');
    if (this.mode === 'source') {
     this.mode = 'preview';
     this.render();
    }
    return;
   }
   const fmMatch = fullRaw.match(/^(---\r?\n[\s\S]*?\r?\n---\r?\n?)/);
   const fmPart = fmMatch ? fmMatch[1] : '';
   const bodyPart = fmMatch ? fullRaw.slice(fmPart.length) : fullRaw;
   const stripped = bodyPart.replace(/```[\s\S]*?```/g, '');
   const lines = stripped.split(/\r?\n/);

   const nodes = [];
   let curNode = null;
   for (const rawLn of lines) {
    const ln = rawLn.trim();
    const h2 = ln.match(/^##\s+(.+)/);
    const h3 = ln.match(/^###\s+(.+)/);
    const bullet = ln.match(/^[-*]\s+(.+)/);
    if (h2) {
     curNode = {
      id: `n_${nodes.length + 1}`,
      stage: nodes.length === 0 ? 'core' : 'derive',
      relation: nodes.length === 0 ? '核心起点' : `关键逻辑 ${nodes.length + 1}`,
      title: safeMathSlice(h2[1].replace(/\*\*/g, '').trim(), 34),
      summary: '',
      detail_steps: [],
     };
     nodes.push(curNode);
    } else if (h3 && curNode) {
     curNode.detail_steps.push({
      badge: `子步 ${curNode.detail_steps.length + 1}`,
      title: safeMathSlice(h3[1].replace(/\*\*/g, '').trim(), 36),
      summary: '',
     });
    } else if (bullet && curNode) {
     const cleanB = bullet[1].replace(/\*\*([^*]+)\*\*/g, '$1').trim();
     if (!curNode.summary) curNode.summary = safeMathSlice(cleanB, 82);
     if (curNode.detail_steps.length < 6) {
      curNode.detail_steps.push({
       badge: `要点 ${curNode.detail_steps.length + 1}`,
       title: safeMathSlice(cleanB.split(/[：:。]/)[0], 28),
       summary: safeMathSlice(cleanB, 96),
      });
     }
    } else if (ln.length >= 8 && !ln.startsWith('#') && !ln.startsWith('>') && curNode) {
     const cleanP = ln.replace(/\*\*([^*]+)\*\*/g, '$1').trim();
     if (!curNode.summary) {
      curNode.summary = safeMathSlice(cleanP, 82);
     } else if (curNode.detail_steps.length < 4) {
      curNode.detail_steps.push({
       badge: `细讲 ${curNode.detail_steps.length + 1}`,
       title: safeMathSlice(cleanP.split(/[：:。]/)[0], 28),
       summary: safeMathSlice(cleanP, 96),
      });
     }
    }
   }

   if (!nodes.length) {
    const paragraphs = bodyPart
     .split(/\n{2,}/)
     .map((p) => p.replace(/^#+\s*/, '').trim())
     .filter((p) => p.length >= 6)
     .slice(0, 4);
    paragraphs.forEach((p, idx) => {
     nodes.push({
      id: `n_${idx + 1}`,
      stage: idx === 0 ? 'core' : 'derive',
      relation: idx === 0 ? '核心命题' : `逻辑推进 ${idx + 1}`,
      title: safeMathSlice(p.split(/[，,。：:\n]/)[0], 28) || `要点 ${idx + 1}`,
      summary: safeMathSlice(p, 84),
      detail_steps: [{ badge: '要点 1', title: `细节拆解`, summary: safeMathSlice(p, 110) }],
     });
    });
   }

   if (!nodes.length) {
    toast('请先在笔记中写下几个章节或段落后再提取逻辑链', '△');
    return;
   }

   const edges = nodes.slice(1).map((nd, idx) => ({
    from: nodes[idx].id,
    to: nd.id,
    label: '逻辑递进',
    wire_kind: 'main',
    active: true,
   }));
   const dagBlock =
    '```logicdag\n' +
    JSON.stringify({
     topic: this.currentNote.title || this.currentNote.path,
     nodes,
     edges,
    }) +
    '\n```\n\n';

   const nextContent = `${fmPart}${dagBlock}${bodyPart.trimStart()}`;
   const saved = await api.put('/api/notes/write', { path: this.currentNote.path, content: nextContent });
   this._enqueueLocalOp({ op: 'upsert', path: saved.path || this.currentNote.path, content: nextContent });
   this.currentNote = saved;
   if (this.mode === 'source') this.mode = (window.innerWidth || 1280) <= 860 ? 'preview' : 'split';
   toast('已为当前笔记生成并嵌入交互式知识逻辑链', '⑂');
   this.render();
  });

  this.root.querySelector('#btnTutorFromNote')?.addEventListener('click', () => {
   if (!this.currentNote) return;
   this.app.chat.createNewSession(
    'tutor',
    `请结合我的笔记《${this.currentNote.title}》带我深入梳理核心推导，并出一道检测题。`,
    `深讲 · ${this.currentNote.title}`
   );
  });

  this.root.querySelector('#btnToggleNewFolder')?.addEventListener('click', () => {
   this.inlineNewFolderOpen = !this.inlineNewFolderOpen;
   this.render();
   if (this.inlineNewFolderOpen) this.root.querySelector('#inlineFolderNameInp')?.focus();
  });

  const createInlineFolder = async () => {
   const name = this.root.querySelector('#inlineFolderNameInp')?.value?.trim();
   if (!name) return;
   try {
    const res = await api.post('/api/notes/folders', { folder: name });
    this._enqueueLocalOp({ op: 'folder_create', folder: res.folder || name });
    this.folders = res.folders || [];
    this.inlineNewFolderOpen = false;
    this.collapsedFolders.delete(res.folder);
    this.inlineNoteTargetFolder = res.folder;
    toast(`已创建文件夹 ${res.folder} ，可直接新建笔记`, '✓');
    this.render();
    this.root.querySelector('#inlineNoteTitleInp')?.focus();
   } catch (e) {
    toast(e.message || '创建文件夹失败', '✕');
   }
  };
  this.root.querySelector('#btnConfirmInlineFolder')?.addEventListener('click', createInlineFolder);
  this.root.querySelector('#inlineFolderNameInp')?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter') createInlineFolder();
   else if (e.key === 'Escape') {
    this.inlineNewFolderOpen = false;
    this.render();
   }
  });

  this.root.querySelectorAll('[data-toggle-folder]').forEach((btn) => {
   btn.onclick = () => {
    const f = btn.dataset.toggleFolder;
    this._folderAutoInitDone = true;
    if (this.collapsedFolders.has(f)) {
     this.collapsedFolders.delete(f);
     this._justOpenedFolder = f;
    } else {
     this.collapsedFolders.add(f);
     this._justOpenedFolder = null;
    }
    this.render();
   };
  });

  this.root.querySelector('#btnToggleAllFolders')?.addEventListener('click', () => {
   this._folderAutoInitDone = true;
   const allPaths = Array.from(this.root.querySelectorAll('[data-toggle-folder]'))
    .map((el) => el.dataset.toggleFolder)
    .filter(Boolean);
   const nestedPaths = this._lastTreeFolderPaths || allPaths;
   const allClosed = nestedPaths.length > 0 && nestedPaths.every((fp) => this.collapsedFolders.has(fp));
   if (allClosed) {
    this.collapsedFolders.clear();
   } else {
    for (const fp of nestedPaths) this.collapsedFolders.add(fp);
   }
   this.render();
  });

  this.root.querySelectorAll('[data-expand-folder-files]').forEach((btn) => {
   btn.onclick = (e) => {
    e.stopPropagation();
    const f = btn.dataset.expandFolderFiles;
    if (f) {
     this._expandedLargeFolders.add(f);
     this.render();
    }
   };
  });

  this.root.querySelectorAll('[data-add-in-folder]').forEach((btn) => {
   btn.onclick = (e) => {
    e.stopPropagation();
    const f = btn.dataset.addInFolder;
    this.collapsedFolders.delete(f);
    this.inlineNoteTargetFolder = this.inlineNoteTargetFolder === f ? null : f;
    this.render();
    this.root.querySelector('#inlineNoteTitleInp')?.focus();
   };
  });

  this.root.querySelectorAll('[data-folder-more]').forEach((btn) => {
   btn.onclick = (e) => {
    e.stopPropagation();
    const f = btn.dataset.folderMore;
    if (f && f !== '根目录') this.openFolderContextMenu(btn, f);
   };
  });

  this.root.querySelectorAll('[data-folder-row]').forEach((row) => {
   row.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const f = row.dataset.folderRow;
    if (!f || f === '根目录') return;
    const pointAnchor = {
     classList: { add() {}, remove() {} },
     contains: () => false,
     getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY, width: 0, height: 0 }),
    };
    this.openFolderContextMenu(pointAnchor, f);
   });
  });

  const createNoteInTargetFolder = async () => {
   const title = this.root.querySelector('#inlineNoteTitleInp')?.value?.trim();
   if (!title) return;
   const folder = this.inlineNoteTargetFolder === '根目录' ? '' : (this.inlineNoteTargetFolder || '');
   const initBody = `# ${title}\n\n`;
   const created = await api.post('/api/notes/create', {
    title,
    folder,
    body: initBody,
    content: initBody,
   });
   this._enqueueLocalOp({ op: 'upsert', path: created.path, content: created.content || initBody });
   this.inlineNoteTargetFolder = null;
   this.app?.graph?.queuePendingAchievement?.({ name: title, note_path: created.path, kind: 'note' });
   if (this._isMobileNotesViewport()) {
    this.mode = 'source';
    this.mobileTreeOpen = false;
    this.mobileLinksOpen = false;
   }
   toast(`已在 ${folder || '根目录'} 新建笔记`, '✓');
   await this.show(created.path);
   if (this._isMobileNotesViewport()) this._focusSourceEditorEnd();
  };
  this.root.querySelector('#btnConfirmInlineNote')?.addEventListener('click', createNoteInTargetFolder);
  this.root.querySelector('#inlineNoteTitleInp')?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter') createNoteInTargetFolder();
   else if (e.key === 'Escape') {
    this.inlineNoteTargetFolder = null;
    this.render();
   }
  });

  const openMoveNoteMenu = (anchorEl) => {
   if (!this.currentNote || !anchorEl) return;
   const curParts = (this.currentNote.path || '').split('/');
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
     const res = await api.post('/api/notes/move', {
      paths: [this.currentNote.path],
      target_folder: picked === '根目录' ? '' : picked,
     });
     const movedPath = res.moved?.[0]?.path || this.currentNote.path;
     if (movedPath && movedPath !== this.currentNote.path) {
      this._enqueueLocalOp({ op: 'rename', oldPath: this.currentNote.path, newPath: movedPath });
      pruneRecentNoteItems({ pathMap: { [this.currentNote.path]: movedPath } });
     }
     window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     toast(`已将笔记收纳至 ${picked} `, '✓');
     await this.show(movedPath);
    },
    {
     headerTitle: '将当前笔记移动至文件夹',
     footerAction: {
      label: '+ 新建文件夹并移入…',
      onClick: () => this.openOrganizeModal(this.currentNote.path),
     },
    }
   );
  };

  this.root.querySelector('#btnMoveCurNote')?.addEventListener('click', (e) => {
   openMoveNoteMenu(e.currentTarget);
  });

  this.root.querySelector('#btnMobileVaultMore')?.addEventListener('click', (e) => {
   const anchor = e.currentTarget;
   const isMob = (window.innerWidth || 1280) <= 860;
   const blCount = (this.backlinks?.backlinks?.length || 0) + (this.backlinks?.unlinked?.length || 0);
   const curIsArchived = Boolean(this.currentNote?.frontmatter?.archived || this.notes.find((n) => n.path === this.currentPath)?.archived);
   const curIsPinned = Boolean(this.currentNote?.frontmatter?.pinned || this.notes.find((n) => n.path === this.currentPath)?.pinned);
   const menuItems = [
    ...(isMob
     ? [
        { value: 'review', icon: ICONS.check || ICONS.sparkles, label: this.reviewStripOpen ? '收起掌握度与复习条' : '掌握度与复习排期', sub: '手动调整本篇笔记的掌握进度与复习安排' },
        { value: 'tutor', icon: ICONS.modeTutor, label: 'AI 分步深讲', sub: '围绕本篇笔记开启导师分步带学' },
        { value: 'understand', icon: ICONS.think, label: '理解自测与梳理', sub: '先答理解题再按你的理解生成梳理' },
        { value: 'logic', icon: ICONS.pluginLogicDag, label: '嵌入交互逻辑链', sub: '自动提炼标题层级并插入交互逻辑链' },
       ]
     : []),
    { value: 'import_notes', icon: ICONS.upload, label: '导入本地笔记…', sub: '从本机导入 .md / .txt / .docx / .pdf / .canvas / .zip 或文件夹' },
    { value: 'ai_audit', icon: ICONS.sparkles, label: 'AI 体检 · 自动链接与纠错整理…', sub: '诊断断链、自动补双链、清理噪点标签与结构保护整理' },
    { value: 'kb', icon: ICONS.kb, label: '参考资料库（教材 / PDF）', sub: '搜索、导入或挂载参考资料库（教材、讲义、笔记库）' },
    { value: 'store', icon: ICONS.archive, label: '资料商城（下载开放讲义）', sub: '浏览并一键导入开源讲义与 PDF 练习册' },
    { value: 'graph', icon: ICONS.navGraph, label: this.graphOverlayOpen ? '收起脉络叠览窗' : '知识脉络叠览窗', sub: '在笔记右下角叠览关联概念节点' },
    { value: 'links', icon: ICONS.link, label: (isMob ? this.mobileLinksOpen : this.backlinksOpen) ? '收起反向链接栏' : `反向链接与提及 (${blCount})`, sub: '查看引用本篇笔记的关联笔记' },
    ...(!curIsArchived ? [{ value: 'pin', icon: curIsPinned ? ICONS.pinFilled : ICONS.pin, label: curIsPinned ? '取消置顶' : '置顶本篇笔记', sub: '固定在左侧目录顶部，方便随时查阅' }] : []),
    { value: 'move', icon: ICONS.folder, label: '移至其他文件夹…', sub: '收纳或移动到指定目录' },
    { value: 'rename', icon: ICONS.file, label: '重命名本篇笔记…', sub: '修改文件名并保留历史双链' },
    { value: 'archive', icon: curIsArchived ? (ICONS.unarchive || ICONS.archive) : ICONS.archive, label: curIsArchived ? '取消归档（恢复到目录）' : '归档保留', sub: curIsArchived ? '从已归档区恢复到原文件夹' : '收进左侧 已归档 折叠区，双链都会保留' },
    { value: 'copy', icon: ICONS.copy, label: '复制纯正文', sub: '复制去除头部元数据的正文内容' },
    { value: 'copyRaw', icon: ICONS.file, label: '复制 Markdown 源码', sub: '复制含完整 LaTeX 公式与元数据的原文' },
    { value: 'delete', icon: ICONS.trash, label: '永久删除', sub: '彻底删除文件且无法恢复（若需保留请点归档）' },
   ];
   openPopover(
    anchor,
    menuItems,
    null,
    (act) => {
     if (act === 'import_notes') this.openImportNotesModal?.();
     else if (act === 'ai_audit') this.openOrganizeModal?.(null, 'audit');
     else if (act === 'kb') openNotesKb();
     else if (act === 'store') openNotesStore();
     else if (act === 'review') {
      this.reviewStripOpen = !this.reviewStripOpen;
      if (this.reviewStripOpen && this.mode === 'source') this.mode = 'preview';
      this.render();
     }
     else if (act === 'graph') this.root.querySelector('#btnToggleVaultGraph')?.click();
     else if (act === 'logic') this.root.querySelector('#btnInsertNoteLogicDag')?.click();
     else if (act === 'understand') this.root.querySelector('#btnUnderstandNote')?.click();
     else if (act === 'tutor') this.root.querySelector('#btnTutorFromNote')?.click();
     else if (act === 'pin') this.togglePinNote(this.currentPath, !curIsPinned);
     else if (act === 'move') setTimeout(() => openMoveNoteMenu(anchor), 30);
     else if (act === 'rename') this.openRenameNoteModal();
     else if (act === 'archive') this.toggleArchiveNote(this.currentPath, !curIsArchived);
     else if (act === 'copy') this.root.querySelector('#btnCopyNoteText')?.click();
     else if (act === 'copyRaw') this.root.querySelector('#btnCopyRawLatex')?.click();
     else if (act === 'links') {
      if (isMob) {
       this.mobileLinksOpen = !this.mobileLinksOpen;
       this.mobileTreeOpen = false;
      } else {
       this.backlinksOpen = !this.backlinksOpen;
      }
      this.render();
     } else if (act === 'delete') this.root.querySelector('#btnDelNote')?.click();
    },
    { headerTitle: '笔记视图与更多操作', width: 276, maxHeight: 460 }
   );
  });

  this.root.querySelector('#btnOrganizeNotes')?.addEventListener('click', () => {
   this.openOrganizeModal();
  });

  const openNewNoteDialog = () => {
   const folderChips = Array.from(new Set([...(this.folders || []), this.app.defaultNoteFolder?.() || '学习笔记', '数字电路与嵌入式', '数据结构与算法'])).slice(0, 8);
   openModal({
    title: '新建文件夹与 Markdown 笔记',
    width: 500,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div>
       <div class="tiny" style="margin-bottom:4px">笔记标题</div>
       <input class="input" id="newNoteTitle" placeholder="例如：SR锁存器与时序逻辑 / 二叉树非递归遍历">
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">所属文件夹（可直接输入新文件夹路径自动创建，留空存根目录）</div>
       <input class="input" id="newNoteFolder" value="${esc(this.app.defaultNoteFolder?.() || '学习笔记')}" placeholder="例如：数字电路与嵌入式 或 嵌入式/STM32">
       <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:6px" id="newNoteFolderChips">
        <button type="button" class="chip" style="cursor:pointer" data-pick-nf="">根目录</button>
        ${folderChips.map((f) => `<button type="button" class="chip" style="cursor:pointer" data-pick-nf="${esc(f)}">${esc(f)}</button>`).join('')}
       </div>
      </div>
     </div>
    `,
    footHTML: `<button type="button" class="btn primary" id="confirmCreateNote">创建笔记 →</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#newNoteTitle')?.focus();
     mRoot.querySelectorAll('[data-pick-nf]').forEach((ch) => {
      ch.onclick = () => {
       mRoot.querySelector('#newNoteFolder').value = ch.dataset.pickNf;
      };
     });
     mRoot.querySelector('#confirmCreateNote').onclick = async () => {
      const title = mRoot.querySelector('#newNoteTitle').value.trim();
      const folder = mRoot.querySelector('#newNoteFolder').value.trim();
      if (!title) {
       toast('请输入笔记标题', '△');
       return;
      }
      try {
       const initBody = `# ${title}\n\n`;
       const created = await api.post('/api/notes/create', {
        title,
        folder,
        body: initBody,
        content: initBody,
       });
       this._enqueueLocalOp({ op: 'upsert', path: created.path, content: created.content || initBody });
       const isMobNew = this._isMobileNotesViewport();
       if (isMobNew) {
        this.mode = 'source';
        this.mobileTreeOpen = false;
        this.mobileLinksOpen = false;
       }
       close();
       this.app?.graph?.queuePendingAchievement?.({ name: title, note_path: created.path, kind: 'note' });
       await this.show(created.path);
       if (isMobNew) this._focusSourceEditorEnd();
      } catch {
       const cleanName = title.endsWith('.md') ? title : `${title}.md`;
       const localPath = folder ? `${folder.replace(/\/+$/, '')}/${cleanName}` : cleanName;
       const initBody = `# ${title}\n\n`;
       await saveLocalDraftNoteForSync(localPath, initBody);
       this._enqueueLocalOp({ op: 'upsert', path: localPath, content: initBody });
       this.mode = 'source';
       this.mobileTreeOpen = false;
       this.mobileLinksOpen = false;
       close();
       toast(
        this._isMobileNotesViewport()
         ? '已在手机里建好这篇笔记，下次连上电脑会自动同步过去'
         : '已先在本机缓存创建草稿笔记，后台服务恢复后会自动同步保存',
        '✓'
       );
       await this.show(localPath);
       if (this._isMobileNotesViewport()) this._focusSourceEditorEnd();
      }
     };
    },
   });
  };
  this.root.querySelector('#btnNewNote')?.addEventListener('click', openNewNoteDialog);
  this.root.querySelector('#btnEmptyNewNote')?.addEventListener('click', openNewNoteDialog);
  this.root.querySelector('#btnImportNotes')?.addEventListener('click', () => {
   this.openImportNotesModal?.();
  });
  this.root.querySelector('#btnEmptyImportNote')?.addEventListener('click', () => {
   this.openImportNotesModal?.();
  });
  this.bindVaultDropImport?.();
  this.root.querySelector('#btnEmptySyncPc')?.addEventListener('click', () => {
   this.app.switchView('studio', 'sync');
  });

  const searchInp = this.root.querySelector('#vaultSearchInp');
  const resBox = this.root.querySelector('#vaultSearchResults');
  searchInp?.addEventListener('keydown', async (e) => {
   if (e.key !== 'Enter' || e.isComposing) return;
   e.preventDefault();
   const q = searchInp.value.trim();
   if (!q) {
    this._vaultSearchAbort?.abort();
    if (resBox) resBox.innerHTML = '';
    return;
   }
   this._vaultSearchAbort?.abort();
   const ctrl = new AbortController();
   this._vaultSearchAbort = ctrl;
   const mySeq = ++this._vaultSearchSeq;
   if (resBox) {
    resBox.innerHTML = `<div class="card" style="padding:8px;margin-bottom:8px"><div class="tiny">检索中…</div></div>`;
   }
   let data = null;
   let usedFallback = false;
   try {
    data = await api.get(`/api/notes/search?q=${encodeURIComponent(q)}&mode=hybrid`, { signal: ctrl.signal });
   } catch (err) {
    if (ctrl.signal.aborted || err?.name === 'AbortError') return;
    try {
     usedFallback = true;
     data = await api.get(`/api/notes/search?q=${encodeURIComponent(q)}&mode=fts`, { signal: ctrl.signal });
    } catch (err2) {
     if (ctrl.signal.aborted || err2?.name === 'AbortError') return;
     const qLow = q.toLowerCase();
     const localHits = (this.notes || []).filter((n) => {
      if (!n || n.archived) return false;
      const hay = `${n.title || ''} ${n.path || ''} ${n.content || n.body || ''} ${(n.tags || []).join(' ')}`.toLowerCase();
      return hay.includes(qLow);
     });
     data = { results: localHits.slice(0, 30) };
    }
   }
   if (mySeq !== this._vaultSearchSeq || !resBox?.isConnected) return;
   const hits = Array.isArray(data?.results) ? data.results : [];
   resBox.innerHTML = `<div class="card" style="padding:8px;margin-bottom:8px">
    <div class="tiny" style="margin-bottom:4px">${usedFallback ? '关键词检索结果' : '混合检索结果'} (${hits.length})</div>
    ${
     hits.length
      ? hits.map((r) => `<div class="tree-file" data-res-path="${esc(r.path)}" style="padding-left:6px"><span class="mono">∇</span><span>${esc(r.title)}</span></div>`).join('')
      : `<div class="tiny" style="padding:4px 2px;color:var(--ink-3)">未找到包含该关键词的笔记</div>`
    }
   </div>`;
   resBox.querySelectorAll('[data-res-path]').forEach((el) => {
    el.onclick = () => this.loadNote(el.dataset.resPath);
   });
  });
 }

 _countFolderNotes(folder) {
  const clean = String(folder || '').replace(/^\/+|\/+$/g, '');
  if (!clean) return 0;
  const prefixLow = `${clean.toLowerCase()}/`;
  return (this.notes || []).filter((n) => String(n?.path || '').toLowerCase().startsWith(prefixLow)).length;
 }

 openFolderContextMenu(anchorEl, folder) {
  if (!folder || folder === '根目录') return;
  const count = this._countFolderNotes(folder);
  openPopover(
   anchorEl,
   [
    {
     value: 'new_note',
     icon: ICONS.plus,
     label: '在此新建笔记',
     sub: `在“${folder}”内创建新 Markdown 笔记`,
    },
    {
     value: 'rename',
     icon: ICONS.folder,
     label: '重命名文件夹…',
     sub: '修改文件夹名或路径，内部笔记双链自动同步保留',
    },
    {
     value: 'delete',
     icon: ICONS.trash,
     label: '删除文件夹…',
     sub: count > 0 ? `内含 ${count} 篇笔记，可安全移回根目录或移入回收站` : '移除该空文件夹',
    },
   ],
   null,
   (act) => {
    if (act === 'new_note') {
     this.collapsedFolders.delete(folder);
     this.inlineNoteTargetFolder = folder;
     this.render();
     this.root.querySelector('#inlineNoteTitleInp')?.focus();
    } else if (act === 'rename') {
     this.openRenameFolderModal(folder);
    } else if (act === 'delete') {
     this.openDeleteFolderModal(folder);
    }
   },
   { headerTitle: `文件夹：${folder}`, width: 272 }
  );
 }

 _validateFolderRename(oldFolder, rawInput) {
  const next = String(rawInput || '').trim().replace(/\\/g, '/').replace(/^\/+|\/+$/g, '');
  if (!next) return { ok: false, error: '请输入新的文件夹名称' };
  if (next === oldFolder) return { ok: false, error: '新名称与原名称相同' };
  const segs = next.split('/');
  if (segs.some((s) => !s || s === '.' || s === '..' || s.startsWith('.') || /[<>:"|?*]/.test(s))) {
   return { ok: false, error: '文件夹名不能包含 ..、前导点或 <>:"|?* 等非法字符' };
  }
  const firstLow = segs[0].toLowerCase();
  if (firstLow === '_trash' || firstLow === '_private') {
   return { ok: false, error: '不能使用系统保留目录名（_trash / _private）' };
  }
  if (next.toLowerCase().startsWith(`${oldFolder.toLowerCase()}/`)) {
   return { ok: false, error: '不能将文件夹移动到自身子目录内' };
  }
  return { ok: true, value: next };
 }

 openRenameFolderModal(folder) {
  if (!folder || folder === '根目录') return;
  const noteCount = this._countFolderNotes(folder);
  openModal({
   title: '重命名文件夹',
   width: 450,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div class="tiny">原路径：<code class="mono">${esc(folder)}</code>${noteCount > 0 ? `（含 ${noteCount} 篇笔记，双链与索引将同步更新）` : ''}</div>
     <div>
      <div class="tiny" style="margin-bottom:4px">新文件夹名称（支持多级路径如 <code class="mono">嵌入式/STM32</code>）</div>
      <input class="input" id="renameFolderInp" value="${esc(folder)}" placeholder="输入新文件夹名称…">
      <div class="field-err hidden" id="renameFolderErr" style="margin-top:4px"></div>
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCancelRenameFolder">取消</button>
    <button type="button" class="btn primary" id="btnConfirmRenameFolder">确认重命名</button>
   `,
   onMount: (mRoot, close) => {
    const inp = mRoot.querySelector('#renameFolderInp');
    const errEl = mRoot.querySelector('#renameFolderErr');
    const submitBtn = mRoot.querySelector('#btnConfirmRenameFolder');
    mRoot.querySelector('#btnCancelRenameFolder').onclick = close;
    if (inp) {
     inp.focus();
     const slashIdx = folder.lastIndexOf('/');
     try { inp.setSelectionRange(slashIdx >= 0 ? slashIdx + 1 : 0, folder.length); } catch {}
    }
    const doSubmit = async () => {
     const v = this._validateFolderRename(folder, inp?.value || '');
     if (!v.ok) {
      if (errEl) {
       errEl.textContent = v.error;
       errEl.classList.remove('hidden');
      }
      return;
     }
     if (errEl) errEl.classList.add('hidden');
     if (submitBtn) submitBtn.disabled = true;
     try {
      this._snapshotCurrentDraft();
      const res = await api.post('/api/notes/folders/rename', { old: folder, new: v.value });
      const pathMap = res?.path_map && typeof res.path_map === 'object' ? res.path_map : {};
      this._enqueueLocalOp({ op: 'folder_rename', oldFolder: folder, newFolder: v.value, pathMap });
      const remapPath = (rawPath) => {
       const p = String(rawPath || '');
       if (!p) return p;
       if (pathMap[p]) return pathMap[p];
       if (p.toLowerCase().startsWith(`${folder.toLowerCase()}/`)) {
        return `${v.value}${p.slice(folder.length)}`;
       }
       return p;
      };
      if (this.currentPath) {
       this.currentPath = remapPath(this.currentPath);
      }
      if (this.activeTagFilter && Array.isArray(this.tagQueryResult?.notes)) {
       this.tagQueryResult = {
        ...this.tagQueryResult,
        notes: this.tagQueryResult.notes.map((item) => (item?.path ? { ...item, path: remapPath(item.path) } : item)),
       };
      }
      const nextCollapsed = new Set();
      for (const cf of this.collapsedFolders) {
       if (cf === folder) nextCollapsed.add(v.value);
       else if (cf.startsWith(`${folder}/`)) nextCollapsed.add(`${v.value}${cf.slice(folder.length)}`);
       else nextCollapsed.add(cf);
      }
      this.collapsedFolders = nextCollapsed;
      pruneRecentNoteItems({ pathMap });
      window.dispatchEvent(new CustomEvent('kw:notes-changed'));
      close();
      toast(`已将文件夹重命名为“${v.value}”`, '✓');
      const refreshTagP = this.activeTagFilter
       ? api
          .get(`/api/notes/by-tag?tag=${encodeURIComponent(this.activeTagFilter)}`)
          .then((fresh) => {
           if (fresh && this.activeTagFilter) this.tagQueryResult = fresh;
          })
          .catch(() => {})
       : Promise.resolve();
      await Promise.all([this.show(this.currentPath || null), refreshTagP]);
      if (this.activeTagFilter) this.render();
      this.app?.graph?.invalidate?.();
     } catch (err) {
      if (errEl) {
       errEl.textContent = err?.message || '重命名文件夹失败';
       errEl.classList.remove('hidden');
      } else {
       toast(err?.message || '重命名文件夹失败', '△');
      }
     } finally {
      if (submitBtn) submitBtn.disabled = false;
     }
    };
    submitBtn.onclick = doSubmit;
    inp?.addEventListener('keydown', (e) => {
     if (e.key === 'Enter') {
      e.preventDefault();
      doSubmit();
     }
    });
   },
  });
 }

 openDeleteFolderModal(folder, { forceNonEmpty = false, serverCount = null } = {}) {
  if (!folder || folder === '根目录') return;
  const noteCount = serverCount !== null ? Number(serverCount) : this._countFolderNotes(folder);
  const hasSubfolders = (this.folders || []).some((f) => f.toLowerCase().startsWith(`${folder.toLowerCase()}/`));
  const isNonEmpty = forceNonEmpty || noteCount > 0 || hasSubfolders;

  const pruneCollapsedAfterDelete = () => {
   const nextCollapsed = new Set();
   for (const cf of this.collapsedFolders) {
    if (cf === folder || cf.startsWith(`${folder}/`)) continue;
    nextCollapsed.add(cf);
   }
   this.collapsedFolders = nextCollapsed;
  };

  if (!isNonEmpty) {
   openModal({
    title: '删除空文件夹',
    width: 420,
    bodyHTML: `<div style="line-height:1.65;font-size:13.5px">确认删除空文件夹 <code class="mono">${esc(folder)}</code> 吗？此操作不会影响任何笔记。</div>`,
    footHTML: `
     <button type="button" class="btn ghost" id="btnCancelDelEmptyFolder">取消</button>
     <button type="button" class="btn danger primary" id="btnConfirmDelEmptyFolder">确认删除</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnCancelDelEmptyFolder').onclick = close;
     const btn = mRoot.querySelector('#btnConfirmDelEmptyFolder');
     btn.onclick = async () => {
      btn.disabled = true;
      try {
       await api.del(`/api/notes/folders?folder=${encodeURIComponent(folder)}&mode=empty_only`);
       this._enqueueLocalOp({ op: 'folder_delete', folder, mode: 'empty_only' });
       pruneCollapsedAfterDelete();
       close();
       toast(`已删除空文件夹“${folder}”`, '✓');
       await this.show(this.currentPath || null);
      } catch (err) {
       const notEmptyErr =
        err?.errorCode === 'ERR_VAULT_FOLDER_NOT_EMPTY' ||
        err?.detail?.error_code === 'ERR_VAULT_FOLDER_NOT_EMPTY' ||
        err?.status === 409;
       if (notEmptyErr) {
        close();
        const cnt = Number(err?.params?.note_count ?? err?.params?.count ?? err?.detail?.note_count ?? 1) || 1;
        this.openDeleteFolderModal(folder, { forceNonEmpty: true, serverCount: cnt });
        return;
       }
       toast(err?.message || '删除文件夹失败', '△');
      } finally {
       btn.disabled = false;
      }
     };
    },
   });
   return;
  }

  openModal({
   title: '删除非空文件夹',
   width: 480,
   bodyHTML: `
    <div style="display:grid;gap:10px">
     <div style="font-size:13.5px;line-height:1.6">
      文件夹 <code class="mono">${esc(folder)}</code> 内包含 <b>${noteCount > 0 ? `${noteCount} 篇笔记` : '子目录或文件'}</b>，请选择删除后的处理方式：
     </div>
     <label class="kw-folder-del-choice">
      <input type="radio" name="kwDelFolderMode" value="move_to_root" checked>
      <span class="kw-folder-del-choice-meta">
       <b>仅删除文件夹，将内部笔记移回根目录（推荐）</b>
       <span>完整保留所有笔记正文、双链与知识网，仅移除该文件夹外壳。</span>
      </span>
     </label>
     <label class="kw-folder-del-choice is-danger">
      <input type="radio" name="kwDelFolderMode" value="trash">
      <span class="kw-folder-del-choice-meta">
       <b>将文件夹及内部笔记一并移入回收站</b>
       <span>移入本地回收站（_trash/），支持随时还原，并从当前目录树和搜索中移除。</span>
      </span>
     </label>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCancelDelFolder">取消</button>
    <button type="button" class="btn danger primary" id="btnConfirmDelFolder">确认执行</button>
   `,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCancelDelFolder').onclick = close;
    const btn = mRoot.querySelector('#btnConfirmDelFolder');
    btn.onclick = async () => {
     const mode = mRoot.querySelector('input[name="kwDelFolderMode"]:checked')?.value || 'move_to_root';
     btn.disabled = true;
     try {
      this._snapshotCurrentDraft();
      const res = await api.del(`/api/notes/folders?folder=${encodeURIComponent(folder)}&mode=${encodeURIComponent(mode)}`);
      const pathMap = res?.path_map && typeof res.path_map === 'object' ? res.path_map : {};
      this._enqueueLocalOp({ op: 'folder_delete', folder, mode, pathMap });
      if (mode === 'move_to_root') {
       if (this.currentPath && pathMap[this.currentPath]) {
        this.currentPath = pathMap[this.currentPath];
       }
      } else if (this.currentPath && this.currentPath.toLowerCase().startsWith(`${folder.toLowerCase()}/`)) {
       this.currentPath = '';
       this.currentNote = null;
      }
      pruneCollapsedAfterDelete();
      pruneRecentNoteItems(mode === 'move_to_root' ? { pathMap } : { removedPrefix: folder });
      window.dispatchEvent(new CustomEvent('kw:notes-changed'));
      close();
      toast(
       mode === 'trash'
        ? `已将文件夹“${folder}”及内部笔记移入回收站`
        : `已删除文件夹“${folder}”，内部笔记已安全移回根目录`,
       '✓'
      );
      await this.show(this.currentPath || null);
      this.app?.graph?.invalidate?.();
     } catch (err) {
      toast(err?.message || '删除文件夹失败', '△');
     } finally {
      btn.disabled = false;
     }
    };
   },
  });
 }

}

attachNotesPanels(NotesController.prototype);

// 手机独立模式：放开笔记永久删除与重命名直走 api.* 本地写处理器 + enqueueLocalNoteOpForSync
const _baseConfirmDeleteNoteByPath = NotesController.prototype.confirmDeleteNoteByPath;
NotesController.prototype.confirmDeleteNoteByPath = function (targetPath, targetTitle = '') {
 if (isDesktopConnected()) {
  return _baseConfirmDeleteNoteByPath.call(this, targetPath, targetTitle);
 }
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
     await api.del(`/api/notes?path=${encodeURIComponent(targetPath)}`);
     this._enqueueLocalOp({ op: 'delete', path: targetPath });
     close();
     toast('已在本机删除笔记，下次同步会自动同步到电脑/云端', '✓', 2400);
     if (this.currentPath === targetPath) {
      this.currentPath = '';
      this.currentNote = null;
     }
     pruneRecentNoteItems({ removedPaths: [targetPath] });
     window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     await this.show(this.currentPath || null);
    } catch (err) {
     toast(err?.message || '删除笔记失败', '✕');
    }
   };
  },
 });
};

const _baseOpenRenameNoteModal = NotesController.prototype.openRenameNoteModal;
NotesController.prototype.openRenameNoteModal = function (pathOverride = null) {
 if (isDesktopConnected()) {
  return _baseOpenRenameNoteModal.call(this, pathOverride);
 }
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
     const targetAfter = res?.path || nextPath;
     this._enqueueLocalOp({ op: 'rename', oldPath, newPath: targetAfter });
     close();
     pruneRecentNoteItems({ pathMap: { [oldPath]: targetAfter } });
     window.dispatchEvent(new CustomEvent('kw:notes-changed'));
     toast(`已重命名为 ${targetAfter}`, '✓');
     await this.show(this.currentPath === oldPath ? targetAfter : this.currentPath || targetAfter);
    } catch (err) {
     toast(err?.message || '重命名失败', '✕');
    }
   };
  },
 });
};
