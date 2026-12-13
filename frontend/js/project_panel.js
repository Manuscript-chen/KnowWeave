/* 知络 KnowWeave · 单会话工程项目模式工作区面板（Per-Session Project Mode Workspace）
 * - 严格按 session_id 隔离绑定本地项目目录，绝不与其他普通学习会话共享；
 * - 写盘默认采用红绿差异审批，可选「本场免重复确认」（严格限定当前会话）并自动留存字节级一键撤回快照；
 * - 客户端与服务端双重硬屏蔽 .env / .env.* / secrets.json / 私钥证书 / .git/**。
 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang } from './i18n.js?v=84';
import { esc, openModal, toast } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';

const LOCAL_PROJ_PREFIX = 'kw_local_project_cache_v2:';

const TEACH_MODE_META = {
  co_build: {
    label: '边做边教',
    desc: 'AI 先读项目源码，分小步修改代码并讲解每处设计原理与验证方式（每次改文件先出红绿差异卡审批，写盘自动留字节级撤回快照）',
  },
  explain_only: {
    label: '只看只教',
    desc: 'AI 仅只读分析项目与引用行号，不直接修改本地文件，逐步引导你自己动手写代码',
  },
  direct: {
    label: '高效修改',
    desc: 'AI 定位后提出精准改动与理由，经你红绿差异审批后写盘并简明总结改动与知识点',
  },
};

const APPROVAL_TIER_META = {
  ask: {
    label: '每次差异确认',
    desc: '每次写盘前展示改前改后红绿差异预览卡与修改理由，未经批准硬盘零改动',
  },
  allow_session: {
    label: '本场免重复确认',
    desc: '仅对当前工程会话自动放行后续源码修改（不影响其他会话；.env / 私钥 / .git 硬规则仍 100% 拦截）',
  },
};

const TEXT_EXT_RE = /\.(py|c|cc|cpp|cxx|h|hpp|java|js|mjs|cjs|ts|tsx|jsx|go|rs|cs|sql|sh|ps1|bat|md|txt|json|yaml|yml|toml|ini|cfg|cmake|makefile|xml|html|htm|css|scss|vue|svelte|v|sv|vhd|ld|s|asm|gitignore|dockerfile|gradle|properties)$/i;

export function isSensitiveRelPath(relPath) {
  const s = String(relPath || '').trim().replace(/\\/g, '/');
  if (!s) return false;
  const segs = s.split('/').filter(Boolean);
  for (const rawSeg of segs) {
    const clean = rawSeg.trim().toLowerCase().replace(/[. ]+$/, '');
    if (!clean) continue;
    if (clean === '.git' || clean === '.ssh') return true;
    if (clean === '.env' || clean.startsWith('.env.')) return true;
    if (
      clean === 'secrets.json' ||
      clean === 'secrets.dpapi' ||
      clean === 'credentials.json' ||
      clean === '.netrc' ||
      clean === '.npmrc' ||
      clean === '.pypirc' ||
      clean === 'id_rsa' ||
      clean.startsWith('id_rsa.') ||
      clean === 'id_ed25519' ||
      clean.startsWith('id_ed25519.')
    ) {
      return true;
    }
    if (/\.(pem|key|p12|pfx|jks|keystore)$/i.test(clean)) return true;
  }
  return false;
}

export function getLocalCachedProject(sessionId) {
  if (!sessionId) return null;
  try {
    const raw = localStorage.getItem(`${LOCAL_PROJ_PREFIX}${sessionId}`);
    if (!raw) return null;
    const p = JSON.parse(raw);
    return p && Array.isArray(p.files) ? p : null;
  } catch {
    return null;
  }
}

function saveLocalCachedProject(sessionId, proj) {
  if (!sessionId) return;
  try {
    const key = `${LOCAL_PROJ_PREFIX}${sessionId}`;
    if (!proj) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(proj));
  } catch {}
}

export async function fetchActiveProjectStatus(sessionId) {
  if (!sessionId) {
    return { session_id: null, project_mode: false, bound: false, project: null, approval_tier: 'ask', recent: [] };
  }
  if (isMobileUnconfigured() || String(sessionId).startsWith('local-')) {
    const loc = getLocalCachedProject(sessionId);
    if (!loc) {
      return {
        session_id: sessionId,
        project_mode: true,
        bound: false,
        project: null,
        approval_tier: 'ask',
        recent: [],
        offline_local: true,
      };
    }
    return {
      session_id: sessionId,
      project_mode: true,
      bound: true,
      offline_local: true,
      approval_tier: loc.approval_tier || 'ask',
      project: {
        session_id: sessionId,
        name: loc.name,
        root_path: '本机暂存项目（仅本会话）',
        teach_mode: loc.teach_mode || 'co_build',
        source: 'local_cache',
        approval_tier: loc.approval_tier || 'ask',
      },
      file_count: loc.files.length,
      stack: [],
      top_files: loc.files.slice(0, 25).map((f) => f.path),
      recent: [],
    };
  }
  try {
    const st = await api.get(`/api/harness/project?session_id=${encodeURIComponent(sessionId)}`);
    if (st && typeof st === 'object') return st;
  } catch {}
  return { session_id: sessionId, project_mode: false, bound: false, project: null, approval_tier: 'ask', recent: [] };
}

export function getTeachModeLabel(mode) {
  return (TEACH_MODE_META[mode] || TEACH_MODE_META.co_build).label;
}

export function getApprovalTierLabel(tier) {
  return (APPROVAL_TIER_META[tier] || APPROVAL_TIER_META.ask).label;
}

async function readPickedFolderFiles(fileList) {
  const arr = Array.from(fileList || []);
  const out = [];
  let rootName = '';
  for (const f of arr) {
    const rel = String(f.webkitRelativePath || f.name || '').replace(/\\/g, '/');
    if (!rootName && rel.includes('/')) rootName = rel.split('/')[0];
    if (/(^|\/)(\.git|\.ssh|node_modules|__pycache__|\.venv|venv|dist|build|target|\.gradle)\//i.test(rel)) continue;
    if (isSensitiveRelPath(rel)) continue;
    if (f.size > 380 * 1024) continue;
    const base = rel.split('/').pop() || '';
    if (!TEXT_EXT_RE.test(base) && !/^(makefile|dockerfile|cmakelists\.txt|readme|license)$/i.test(base)) continue;
    try {
      const content = await f.text();
      if (content.includes('\u0000')) continue;
      out.push({ path: rel, content });
    } catch {}
    if (out.length >= 160) break;
  }
  return { projectName: rootName || '导入的项目', files: out };
}

export async function openProjectWorkspaceModal({
  sessionId,
  sessionTitle = '',
  onChanged,
  onInsertReference,
  onSendPrompt,
} = {}) {
  if (!sessionId) {
    toast('请先在工程项目模式会话中绑定本地目录', '△');
    return;
  }
  const isOfflineMob = isMobileUnconfigured() || String(sessionId).startsWith('local-');
  const isMobShell = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  let status = await fetchActiveProjectStatus(sessionId);
  let treeFiles = [];
  let previewFile = null;
  let searchQ = '';
  let filterTimer = null;
  let filterSeq = 0;
  let previewSeq = 0;

  const loadTree = async (expectedSeq = null) => {
    if (!status?.bound) {
      if (expectedSeq === null || expectedSeq === filterSeq) treeFiles = [];
      return;
    }
    if (status.offline_local) {
      const loc = getLocalCachedProject(sessionId);
      const q = searchQ.trim().toLowerCase();
      const next = (loc?.files || [])
        .filter((f) => !isSensitiveRelPath(f.path) && (!q || f.path.toLowerCase().includes(q)))
        .map((f) => ({ path: f.path, size: (f.content || '').length, language: '' }));
      if (expectedSeq === null || expectedSeq === filterSeq) treeFiles = next;
      return;
    }
    try {
      const res = await api.get(
        `/api/harness/project/tree?session_id=${encodeURIComponent(sessionId)}&max_files=240${searchQ.trim() ? `&q=${encodeURIComponent(searchQ.trim())}` : ''}`
      );
      if (expectedSeq === null || expectedSeq === filterSeq) {
        treeFiles = res?.files || [];
      }
    } catch {
      if (expectedSeq === null || expectedSeq === filterSeq) treeFiles = [];
    }
  };

  await loadTree();

  openModal({
    title: `工程项目工作区 · ${sessionTitle ? esc(sessionTitle) : '本会话隔离'}`,
    width: 760,
    bodyHTML: `<div id="kwProjectModalHost" data-project-modal-sid="${esc(sessionId)}" style="display:grid;gap:12px"></div>`,
    footHTML: `<button type="button" class="btn" id="btnCloseProjModal">完成</button>`,
    onClose: () => {
      if (filterTimer) {
        clearTimeout(filterTimer);
        filterTimer = null;
      }
      filterSeq += 1;
      previewSeq += 1;
    },
    onMount: (mRoot, close) => {
      const host = mRoot.querySelector('#kwProjectModalHost');
      mRoot.querySelector('#btnCloseProjModal').onclick = close;

      const buildFileListHTML = (curMountedSet) =>
        treeFiles.length
          ? treeFiles
              .slice(0, 150)
              .map(
                (f) => `<div class="kw-proj-file-row ${previewFile?.path === f.path ? 'is-on' : ''}" data-proj-open-file="${esc(f.path)}">
                  <input type="checkbox" data-proj-mount-file="${esc(f.path)}" ${curMountedSet.has(f.path) ? 'checked' : ''} title="勾选此文件作为本会话聚焦源码" style="flex:none;cursor:pointer;margin:0">
                  <span class="kw-proj-file-path mono" title="${esc(f.path)}">${esc(f.path)}</span>
                  <button type="button" class="btn sm ghost kw-proj-cite-btn" data-proj-cite="${esc(f.path)}" title="引用此文件到对话输入框">@引用</button>
                </div>`
              )
              .join('')
          : `<div class="tiny" style="padding:14px;text-align:center">未匹配到文件</div>`;

      const render = () => {
        if (filterTimer) {
          clearTimeout(filterTimer);
          filterTimer = null;
        }
        if (!host || !host.isConnected) return;
        const proj = status?.project || null;
        const tmode = proj?.teach_mode || 'co_build';
        const tier = status?.approval_tier || proj?.approval_tier || 'ask';
        const recent = status?.recent || [];
        const stack = status?.stack || [];
        const mountedSet = new Set(Array.isArray(status?.mounted_files) ? status.mounted_files : (proj?.mounted_files || []));

        host.innerHTML = `
          <div class="card" style="padding:12px 14px;display:grid;gap:10px;background:var(--bg-subtle)">
            <div class="row-between" style="gap:8px;flex-wrap:wrap">
              <div style="min-width:0;flex:1 1 220px">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                  <span style="color:var(--accent);display:inline-flex">${ICONS.folder}</span>
                  <b style="font-size:14.5px">${proj ? esc(proj.name) : '本工程会话尚未绑定项目目录'}</b>
                  <span class="chip">单会话物理隔离</span>
                  ${proj ? `<span class="chip accent">${esc(getTeachModeLabel(tmode))}</span>` : ''}
                  ${stack.map((s) => `<span class="chip">${esc(s)}</span>`).join('')}
                </div>
                <div class="tiny mono kw-break-anywhere" style="margin-top:4px">${
                  proj
                    ? `${esc(proj.root_path)} · ${status.file_count ?? treeFiles.length} 个源码文件`
                    : isOfflineMob
                    ? '离线模式可先导入源码文件到本会话；连接本机后端后可直接绑定电脑上的真实项目目录。'
                    : '此目录绑定仅对当前工程会话生效，绝不影响其他学习/刷题/精读会话。'
                }</div>
                <div class="tiny" style="margin-top:4px;color:var(--ink-3)">
                  安全硬墙：.env / .env.* / secrets.json / *.pem / *.key / .git/** 永久只拒不读不改，不受审批档位影响。
                </div>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                ${
                  !isOfflineMob && !isMobShell
                    ? `<button type="button" class="btn sm primary" id="btnProjPickNative">${ICONS.folder}<span>选择本地文件夹</span></button>`
                    : ''
                }
                <label class="btn sm ${isOfflineMob || isMobShell ? 'primary' : ''}" style="cursor:pointer">
                  <span>${isMobShell ? '导入源码文件' : '导入文件夹'}</span>
                  <input type="file" id="inpProjFolderUpload" ${isMobShell ? 'multiple' : 'webkitdirectory multiple'} style="display:none">
                </label>
                ${proj ? `<button type="button" class="btn sm ghost" id="btnProjRefreshTree" title="重新扫描项目目录">${ICONS.refresh}<span>刷新</span></button>` : ''}
                ${proj ? `<button type="button" class="btn sm ghost danger" id="btnProjUnbind">断开本项目</button>` : ''}
              </div>
            </div>

            ${
              !isOfflineMob
                ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                    <input class="input" id="inpProjManualPath" value="${esc(proj?.source === 'local' ? proj.root_path : '')}" placeholder="输入或粘贴本机项目绝对路径，如 D:\\Projects\\STM32_Car" style="flex:1 1 220px;min-width:0;height:34px;font-size:12.5px">
                    <button type="button" class="btn sm" id="btnProjBindPath">绑定到本会话</button>
                   </div>`
                : ''
            }

            ${
              proj
                ? `<div style="display:grid;gap:8px;padding-top:6px;border-top:1px dashed var(--line)">
                    <div class="row-between" style="gap:8px;flex-wrap:wrap">
                      <span class="tiny" style="font-weight:600;color:var(--ink-2)">AI 协作教学方式</span>
                      <div class="seg" id="projTeachModeSeg">
                        ${Object.entries(TEACH_MODE_META)
                          .map(([k, m]) => `<button type="button" data-ptm="${k}" class="${tmode === k ? 'on' : ''}">${esc(m.label)}</button>`)
                          .join('')}
                      </div>
                    </div>
                    <div class="tiny" style="line-height:1.5">${esc((TEACH_MODE_META[tmode] || TEACH_MODE_META.co_build).desc)}</div>

                    <div class="row-between" style="gap:8px;flex-wrap:wrap;padding-top:6px;border-top:1px dashed var(--line)">
                      <span class="tiny" style="font-weight:600;color:var(--ink-2)">本会话写盘审批档位</span>
                      <div class="seg" id="projApprovalTierSeg">
                        ${Object.entries(APPROVAL_TIER_META)
                          .map(([k, m]) => `<button type="button" data-proj-approval-tier="${k}" class="${tier === k ? 'on' : ''}">${esc(m.label)}</button>`)
                          .join('')}
                      </div>
                    </div>
                    <div class="tiny" style="line-height:1.5">${esc((APPROVAL_TIER_META[tier] || APPROVAL_TIER_META.ask).desc)}</div>
                   </div>`
                : ''
            }
          </div>

          ${
            !proj && recent.length && !isOfflineMob
              ? `<div style="display:grid;gap:6px">
                  <div class="tiny" style="font-weight:600;color:var(--ink-2)">最近用过的项目目录（点击挂载到本会话）</div>
                  <div style="display:grid;gap:6px">
                    ${recent
                      .map(
                        (r) => `<button type="button" class="card kw-proj-recent-row" data-bind-recent="${esc(r.root_path)}" style="padding:9px 12px;text-align:left;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:8px">
                          <div style="min-width:0">
                            <b style="font-size:13px">${esc(r.name)}</b>
                            <div class="tiny mono kw-break-anywhere">${esc(r.root_path)}</div>
                          </div>
                          <span class="tiny" style="flex:none;color:var(--accent)">挂载 →</span>
                        </button>`
                      )
                      .join('')}
                  </div>
                 </div>`
              : ''
          }

          ${
            proj
              ? (() => {
                  const isEn = getUiLang() === 'en';
                  const qpArch = isEn
                    ? 'Please explore the current project structure starting from the entry file, and walk me through the architecture and core data flow step by step.'
                    : '请先浏览当前项目结构并从入口文件开始，用清晰的步骤带我理解这个项目的整体架构与核心数据流。';
                  const qpCoBuild = isEn
                    ? 'Please use Co-Build & Teach mode: inspect the project for the highest-impact code improvement or risk, explain the root cause first, and then guide me through a diff-approved fix and verification.'
                    : '请采用边做边教模式：先检查当前项目里最值得改进的一处代码或隐患，讲清原理后再用红绿差异审批带我修改并验证。';
                  const qpReadOrder = isEn
                    ? 'Please list the core files of this project grouped by module and recommend the best source-reading order to ramp up quickly.'
                    : '请按模块列出当前项目的核心文件清单，告诉我应该按什么顺序阅读源码最容易上手。';
                  return `<div style="display:flex;gap:6px;flex-wrap:wrap">
                  <button type="button" class="btn sm ghost" data-proj-quick="${esc(qpArch)}">带我读懂项目架构</button>
                  <button type="button" class="btn sm ghost" data-proj-quick="${esc(qpCoBuild)}">边做边教排查改进</button>
                  <button type="button" class="btn sm ghost" data-proj-quick="${esc(qpReadOrder)}">制定源码阅读顺序</button>
                 </div>`;
                })() + `
                 <div class="kw-proj-browser">
                  <div class="kw-proj-tree-col">
                    <input class="input" id="inpProjFileFilter" value="${esc(searchQ)}" placeholder="筛选项目文件路径…" style="height:32px;font-size:12.5px;margin-bottom:6px">
                    <div class="kw-proj-file-list">
                      ${buildFileListHTML(mountedSet)}
                    </div>
                  </div>
                  <div class="kw-proj-preview-col">
                    ${
                      previewFile
                        ? `<div class="row-between" style="gap:6px;margin-bottom:6px;flex-wrap:wrap">
                            <b class="mono" style="font-size:12px">${esc(previewFile.path)}</b>
                            <div style="display:flex;gap:6px">
                              <button type="button" class="btn sm" id="btnProjAskThisFile">结合此文件边做边教 →</button>
                            </div>
                           </div>
                           <pre class="kw-proj-code-pre"><code>${esc(previewFile.numbered || previewFile.content || '')}</code></pre>`
                        : `<div class="tiny" style="padding:26px 12px;text-align:center;line-height:1.6">点击左侧任意源码文件即可预览带行号内容，或点击「@引用」将文件带入本会话输入框。</div>`
                    }
                  </div>
                 </div>`
              : ''
          }
        `;

        const bindLocalPath = async (targetPath) => {
          status = await api.put('/api/harness/project', {
            session_id: sessionId,
            root_path: targetPath,
            teach_mode: tmode,
            enable_project_mode: true,
          });
          previewFile = null;
          await loadTree();
          toast(`已挂载到本会话：${status.project?.name || targetPath}`, '✓');
          await onChanged?.(status);
          render();
        };

        host.querySelector('#btnProjPickNative')?.addEventListener('click', async (ev) => {
          const btn = ev.currentTarget;
          btn.disabled = true;
          try {
            const picked = await api.post('/api/harness/project/pick', {});
            if (!picked?.cancelled && picked?.path) {
              await bindLocalPath(picked.path);
              return;
            }
          } catch (e) {
            toast(e?.message || '打开文件夹选择器失败，可直接在下方粘贴路径绑定', '△', 4200);
          } finally {
            btn.disabled = false;
          }
        });

        host.querySelector('#btnProjBindPath')?.addEventListener('click', async () => {
          const pathVal = host.querySelector('#inpProjManualPath')?.value?.trim() || '';
          if (!pathVal) {
            toast('请先填写本机项目目录路径', '△');
            return;
          }
          try {
            await bindLocalPath(pathVal);
          } catch (e) {
            toast(e?.message || '绑定目录失败', '✕', 4200);
          }
        });

        host.querySelector('#inpProjFolderUpload')?.addEventListener('change', async (ev) => {
          const fl = ev.target.files;
          if (!fl || !fl.length) return;
          toast('正在读取项目源码文件（自动过滤敏感凭证与依赖目录）…', '◎');
          const { projectName, files } = await readPickedFolderFiles(fl);
          if (!files.length) {
            toast('未读取到可读的文本或源码文件', '△');
            return;
          }
          try {
            if (isOfflineMob) {
              saveLocalCachedProject(sessionId, { name: projectName, teach_mode: tmode, approval_tier: tier, files });
              status = await fetchActiveProjectStatus(sessionId);
            } else {
              status = await api.post('/api/harness/project/import', {
                session_id: sessionId,
                project_name: projectName,
                teach_mode: tmode,
                enable_project_mode: true,
                files,
              });
            }
            previewFile = null;
            await loadTree();
            toast(`已导入到本会话「${projectName}」（${files.length} 个源码文件）`, '✓', 3200);
            await onChanged?.(status);
            render();
          } catch (e) {
            toast(e?.message || '导入项目失败', '✕');
          }
        });

        host.querySelector('#btnProjRefreshTree')?.addEventListener('click', async () => {
          status = await fetchActiveProjectStatus(sessionId);
          await loadTree();
          toast('已重新扫描项目文件', '✓', 1800);
          await onChanged?.(status);
          render();
        });

        host.querySelector('#btnProjUnbind')?.addEventListener('click', async () => {
          if (status?.offline_local) {
            saveLocalCachedProject(sessionId, null);
            status = await fetchActiveProjectStatus(sessionId);
          } else {
            status = await api.del(`/api/harness/project?session_id=${encodeURIComponent(sessionId)}`);
          }
          previewFile = null;
          treeFiles = [];
          toast('已断开本会话的项目目录绑定', '◎', 2000);
          await onChanged?.(status);
          render();
        });

        host.querySelector('#projTeachModeSeg')?.addEventListener('click', async (ev) => {
          const b = ev.target.closest('[data-ptm]');
          if (!b) return;
          const nextMode = b.dataset.ptm;
          try {
            if (status?.offline_local) {
              const loc = getLocalCachedProject(sessionId);
              if (loc) {
                loc.teach_mode = nextMode;
                saveLocalCachedProject(sessionId, loc);
              }
              status = await fetchActiveProjectStatus(sessionId);
            } else {
              status = await api.put('/api/harness/project', { session_id: sessionId, teach_mode: nextMode });
            }
            toast(`已切换为「${getTeachModeLabel(nextMode)}」模式`, '✓', 2000);
            await onChanged?.(status);
            render();
          } catch (e) {
            toast(e?.message || '切换模式失败', '✕');
          }
        });

        host.querySelector('#projApprovalTierSeg')?.addEventListener('click', async (ev) => {
          const b = ev.target.closest('[data-proj-approval-tier]');
          if (!b) return;
          const nextTier = b.dataset.projApprovalTier;
          try {
            if (status?.offline_local) {
              const loc = getLocalCachedProject(sessionId);
              if (loc) {
                loc.approval_tier = nextTier;
                saveLocalCachedProject(sessionId, loc);
              }
              status = await fetchActiveProjectStatus(sessionId);
            } else {
              status = await api.put('/api/harness/project', { session_id: sessionId, approval_tier: nextTier });
            }
            toast(`已切换本会话审批档位：${getApprovalTierLabel(nextTier)}`, '✓', 2200);
            await onChanged?.(status);
            render();
          } catch (e) {
            toast(e?.message || '更新审批档位失败', '✕');
          }
        });

        host.querySelectorAll('[data-bind-recent]').forEach((btn) => {
          btn.onclick = async () => {
            try {
              await bindLocalPath(btn.dataset.bindRecent);
            } catch (e) {
              toast(e?.message || '挂载最近项目失败', '✕');
            }
          };
        });

        const bindFileListEvents = (listScope, curMountedSet) => {
          if (!listScope) return;
          listScope.querySelectorAll('[data-proj-mount-file]').forEach((cb) => {
            cb.addEventListener('click', (ev) => ev.stopPropagation());
            cb.addEventListener('change', async () => {
              const rel = cb.dataset.projMountFile;
              if (!rel) return;
              const nextSet = new Set(curMountedSet);
              if (cb.checked) nextSet.add(rel);
              else nextSet.delete(rel);
              const nextList = Array.from(nextSet);
              try {
                if (status?.offline_local) {
                  const loc = getLocalCachedProject(sessionId);
                  if (loc) {
                    loc.mounted_files = nextList;
                    saveLocalCachedProject(sessionId, loc);
                  }
                  status = { ...status, mounted_files: nextList, project: { ...(status.project || {}), mounted_files: nextList } };
                } else {
                  status = await api.put('/api/harness/project', { session_id: sessionId, mounted_files: nextList });
                }
                await onChanged?.(status);
                render();
              } catch (e) {
                toast(e?.message || '更新勾选文件失败', '✕');
              }
            });
          });

          listScope.querySelectorAll('[data-proj-cite]').forEach((btn) => {
            btn.onclick = (ev) => {
              ev.stopPropagation();
              const rel = btn.dataset.projCite;
              let inlineSnippet = '';
              if (status?.offline_local) {
                const loc = getLocalCachedProject(sessionId);
                const hit = (loc?.files || []).find((f) => f.path === rel);
                if (hit) inlineSnippet = `\n\n\`\`\`\n// ${hit.path}\n${String(hit.content || '').slice(0, 6000)}\n\`\`\`\n`;
              }
              close();
              onInsertReference?.(rel, inlineSnippet);
            };
          });

          listScope.querySelectorAll('[data-proj-open-file]').forEach((row) => {
            row.onclick = async () => {
              const rel = row.dataset.projOpenFile;
              if (!rel) return;
              const pSeq = ++previewSeq;
              if (status?.offline_local) {
                const loc = getLocalCachedProject(sessionId);
                const hit = (loc?.files || []).find((f) => f.path === rel);
                if (hit && pSeq === previewSeq) {
                  const lines = String(hit.content || '').split('\n');
                  previewFile = {
                    path: hit.path,
                    content: hit.content,
                    numbered: lines.slice(0, 300).map((l, i) => `${String(i + 1).padStart(4, ' ')} | ${l}`).join('\n'),
                  };
                  render();
                }
                return;
              }
              try {
                const loaded = await api.get(
                  `/api/harness/project/file?session_id=${encodeURIComponent(sessionId)}&path=${encodeURIComponent(rel)}&start_line=1&end_line=260`
                );
                if (pSeq !== previewSeq) return;
                previewFile = loaded;
                render();
              } catch (e) {
                if (pSeq === previewSeq) toast(e?.message || '读取文件失败', '✕');
              }
            };
          });
        };

        bindFileListEvents(host.querySelector('.kw-proj-file-list'), mountedSet);

        host.querySelectorAll('[data-proj-quick]').forEach((btn) => {
          btn.onclick = () => {
            const promptTxt = btn.dataset.projQuick || '';
            close();
            onSendPrompt?.(promptTxt);
          };
        });

        host.querySelector('#inpProjFileFilter')?.addEventListener('input', (ev) => {
          searchQ = ev.target.value || '';
          const seq = ++filterSeq;
          if (filterTimer) clearTimeout(filterTimer);
          filterTimer = setTimeout(async () => {
            filterTimer = null;
            if (!host || !host.isConnected) return;
            await loadTree(seq);
            if (seq !== filterSeq || !host.isConnected) return;
            const listEl = host.querySelector('.kw-proj-file-list');
            if (!listEl) return;
            const curMounted = new Set(status?.mounted_files || status?.project?.mounted_files || []);
            listEl.innerHTML = buildFileListHTML(curMounted);
            bindFileListEvents(listEl, curMounted);
          }, 180);
        });

        host.querySelector('#btnProjAskThisFile')?.addEventListener('click', () => {
          if (!previewFile?.path) return;
          const rel = previewFile.path;
          let extra = '';
          if (status?.offline_local && previewFile.content) {
            extra = `\n\n\`\`\`\n// ${rel}\n${String(previewFile.content).slice(0, 6000)}\n\`\`\``;
          }
          close();
          const askFilePrompt =
            getUiLang() === 'en'
              ? `Please read project file \`${rel}\` along with its upstream/downstream call sites, and walk me through its core logic in Co-Build & Teach mode while highlighting potential risks or improvements.${extra}`
              : `请先阅读项目文件 \`${rel}\`，结合它的上下游调用关系，用「边做边教」的方式带我梳理核心逻辑并指出可以优化或需要注意的地方。${extra}`;
          onSendPrompt?.(askFilePrompt);
        });
      };

      render();
    },
  });
}
