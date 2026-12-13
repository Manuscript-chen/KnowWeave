/* 知络 KnowWeave · 项目工作区与「边做边教」协同面板
 * - 桌面端：调用原生文件夹选择框或粘贴路径绑定真实本地项目目录，AI 可直接检索/阅读/精准修改（带一键撤回）并运行测试验证，同时逐行讲解设计原理。
 * - 手机/网页离线端：支持选择本地源码文件或文件夹暂存，并在提问时一键带入代码上下文。
 */
import { api, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { esc, openModal, toast } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';

const LOCAL_PROJ_KEY = 'kw_local_project_cache_v1';

const TEACH_MODE_META = {
  co_build: {
    label: '边做边教',
    desc: 'AI 先读项目源码，分小步修改代码并讲解每处设计原理与验证方式（每次改文件自动留撤销快照）',
  },
  explain_only: {
    label: '只看只教',
    desc: 'AI 仅只读分析项目与引用行号，不直接修改本地文件，逐步引导你自己动手写代码',
  },
  direct: {
    label: '高效修改',
    desc: 'AI 直接定位、精准修改并验证，完成后简明总结改动文件与核心知识点',
  },
};

const TEXT_EXT_RE = /\.(py|c|cc|cpp|cxx|h|hpp|java|js|mjs|cjs|ts|tsx|jsx|go|rs|cs|sql|sh|ps1|bat|md|txt|json|yaml|yml|toml|ini|cfg|cmake|makefile|xml|html|htm|css|scss|vue|svelte|v|sv|vhd|ld|s|asm|env|gitignore|dockerfile|gradle|properties)$/i;

export function getLocalCachedProject() {
  try {
    const raw = localStorage.getItem(LOCAL_PROJ_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    return p && Array.isArray(p.files) ? p : null;
  } catch {
    return null;
  }
}

function saveLocalCachedProject(proj) {
  try {
    if (!proj) localStorage.removeItem(LOCAL_PROJ_KEY);
    else localStorage.setItem(LOCAL_PROJ_KEY, JSON.stringify(proj));
  } catch {}
}

export async function fetchActiveProjectStatus() {
  if (isMobileUnconfigured()) {
    const loc = getLocalCachedProject();
    if (!loc) return { bound: false, project: null, recent: [], offline_local: true };
    return {
      bound: true,
      offline_local: true,
      project: { name: loc.name, root_path: '手机本地暂存项目', teach_mode: loc.teach_mode || 'co_build', source: 'local_cache' },
      file_count: loc.files.length,
      stack: [],
      top_files: loc.files.slice(0, 25).map((f) => f.path),
      recent: [],
    };
  }
  try {
    const st = await api.get('/api/harness/project');
    if (st && typeof st === 'object') return st;
  } catch {}
  return { bound: false, project: null, recent: [] };
}

export function getTeachModeLabel(mode) {
  return (TEACH_MODE_META[mode] || TEACH_MODE_META.co_build).label;
}

async function readPickedFolderFiles(fileList) {
  const arr = Array.from(fileList || []);
  const out = [];
  let rootName = '';
  for (const f of arr) {
    const rel = String(f.webkitRelativePath || f.name || '').replace(/\\/g, '/');
    if (!rootName && rel.includes('/')) rootName = rel.split('/')[0];
    if (/(^|\/)(\.git|node_modules|__pycache__|\.venv|venv|dist|build|target|\.gradle)\//i.test(rel)) continue;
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
  onChanged,
  onInsertReference,
  onSendPrompt,
} = {}) {
  const isOfflineMob = isMobileUnconfigured();
  const isMobShell = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
  let status = await fetchActiveProjectStatus();
  let treeFiles = [];
  let previewFile = null;
  let searchQ = '';

  const loadTree = async () => {
    if (!status?.bound) {
      treeFiles = [];
      return;
    }
    if (status.offline_local) {
      const loc = getLocalCachedProject();
      const q = searchQ.trim().toLowerCase();
      treeFiles = (loc?.files || [])
        .filter((f) => !q || f.path.toLowerCase().includes(q))
        .map((f) => ({ path: f.path, size: (f.content || '').length, language: '' }));
      return;
    }
    try {
      const res = await api.get(`/api/harness/project/tree?max_files=240${searchQ.trim() ? `&q=${encodeURIComponent(searchQ.trim())}` : ''}`);
      treeFiles = res?.files || [];
    } catch {
      treeFiles = [];
    }
  };

  await loadTree();

  openModal({
    title: '项目工作区 · 边做边教',
    width: 760,
    bodyHTML: `<div id="kwProjectModalHost" style="display:grid;gap:12px"></div>`,
    footHTML: `<button type="button" class="btn primary" id="btnCloseProjModal">完成</button>`,
    onMount: (mRoot, close) => {
      const host = mRoot.querySelector('#kwProjectModalHost');
      mRoot.querySelector('#btnCloseProjModal').onclick = close;

      const render = () => {
        const proj = status?.project || null;
        const tmode = proj?.teach_mode || 'co_build';
        const recent = status?.recent || [];
        const stack = status?.stack || [];

        host.innerHTML = `
          <div class="card" style="padding:12px 14px;display:grid;gap:10px;background:var(--bg-subtle)">
            <div class="row-between" style="gap:8px;flex-wrap:wrap">
              <div style="min-width:0;flex:1 1 220px">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                  <span style="color:var(--accent);display:inline-flex">${ICONS.folder}</span>
                  <b style="font-size:14.5px">${proj ? esc(proj.name) : '尚未关联项目文件夹'}</b>
                  ${proj ? `<span class="chip accent">${esc(getTeachModeLabel(tmode))}</span>` : ''}
                  ${stack.map((s) => `<span class="chip">${esc(s)}</span>`).join('')}
                </div>
                <div class="tiny mono kw-break-anywhere" style="margin-top:4px">${
                  proj
                    ? `${esc(proj.root_path)} · ${status.file_count ?? treeFiles.length} 个源码文件`
                    : isOfflineMob
                    ? '离线模式可先导入源码文件到本机；连上电脑后可直接绑定并边改边教电脑上的真实项目。'
                    : '关联本地项目文件夹后，AI 可像专业编程助手一样直接检索源码、精准修改（自动留撤销快照）并运行测试，同时逐行带你学会原理。'
                }</div>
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
                ${proj ? `<button type="button" class="btn sm ghost danger" id="btnProjUnbind">断开项目</button>` : ''}
              </div>
            </div>

            ${
              !isOfflineMob
                ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                    <input class="input" id="inpProjManualPath" value="${esc(proj?.source === 'local' ? proj.root_path : '')}" placeholder="也可直接粘贴本机项目绝对路径，如 D:\\Projects\\STM32_Car" style="flex:1 1 220px;min-width:0;height:34px;font-size:12.5px">
                    <button type="button" class="btn sm" id="btnProjBindPath">绑定此目录</button>
                   </div>`
                : ''
            }

            ${
              proj
                ? `<div style="display:grid;gap:6px;padding-top:6px;border-top:1px dashed var(--line)">
                    <div class="row-between" style="gap:8px;flex-wrap:wrap">
                      <span class="tiny" style="font-weight:600;color:var(--ink-2)">AI 协作教学方式</span>
                      <div class="seg" id="projTeachModeSeg">
                        ${Object.entries(TEACH_MODE_META)
                          .map(([k, m]) => `<button type="button" data-ptm="${k}" class="${tmode === k ? 'on' : ''}">${esc(m.label)}</button>`)
                          .join('')}
                      </div>
                    </div>
                    <div class="tiny" style="line-height:1.5">${esc((TEACH_MODE_META[tmode] || TEACH_MODE_META.co_build).desc)}</div>
                   </div>`
                : ''
            }
          </div>

          ${
            !proj && recent.length
              ? `<div style="display:grid;gap:6px">
                  <div class="tiny" style="font-weight:600;color:var(--ink-2)">最近关联的项目</div>
                  <div style="display:grid;gap:6px">
                    ${recent
                      .map(
                        (r) => `<button type="button" class="card kw-proj-recent-row" data-bind-recent="${esc(r.root_path)}" style="padding:9px 12px;text-align:left;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:8px">
                          <div style="min-width:0">
                            <b style="font-size:13px">${esc(r.name)}</b>
                            <div class="tiny mono kw-break-anywhere">${esc(r.root_path)}</div>
                          </div>
                          <span class="tiny" style="flex:none;color:var(--accent)">打开 →</span>
                        </button>`
                      )
                      .join('')}
                  </div>
                 </div>`
              : ''
          }

          ${
            proj
              ? `<div style="display:flex;gap:6px;flex-wrap:wrap">
                  <button type="button" class="btn sm ghost" data-proj-quick="请先浏览当前项目结构并从入口文件开始，用清晰的步骤带我理解这个项目的整体架构与核心数据流。">带我读懂项目架构</button>
                  <button type="button" class="btn sm ghost" data-proj-quick="请采用边做边教模式：先检查当前项目里最值得改进的一处代码或隐患，讲清原理后再一步步带我修改并验证。">边做边教排查改进</button>
                  <button type="button" class="btn sm ghost" data-proj-quick="请按模块列出当前项目的核心文件清单，告诉我应该按什么顺序阅读源码最容易上手。">制定源码阅读顺序</button>
                 </div>
                 <div class="kw-proj-browser">
                  <div class="kw-proj-tree-col">
                    <input class="input" id="inpProjFileFilter" value="${esc(searchQ)}" placeholder="筛选项目文件路径…" style="height:32px;font-size:12.5px;margin-bottom:6px">
                    <div class="kw-proj-file-list">
                      ${
                        treeFiles.length
                          ? treeFiles
                              .slice(0, 150)
                              .map(
                                (f) => `<div class="kw-proj-file-row ${previewFile?.path === f.path ? 'is-on' : ''}" data-proj-open-file="${esc(f.path)}">
                                  <span class="kw-proj-file-path mono" title="${esc(f.path)}">${esc(f.path)}</span>
                                  <button type="button" class="btn sm ghost kw-proj-cite-btn" data-proj-cite="${esc(f.path)}" title="引用此文件到对话输入框">@引用</button>
                                </div>`
                              )
                              .join('')
                          : `<div class="tiny" style="padding:14px;text-align:center">未匹配到文件</div>`
                      }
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
                        : `<div class="tiny" style="padding:26px 12px;text-align:center;line-height:1.6">点击左侧任意源码文件即可预览带行号内容，或点击「@引用」将文件带入对话框让 AI 针对性讲解与协同修改。</div>`
                    }
                  </div>
                 </div>`
              : ''
          }
        `;

        host.querySelector('#btnProjPickNative')?.addEventListener('click', async (ev) => {
          const btn = ev.currentTarget;
          btn.disabled = true;
          try {
            const picked = await api.post('/api/harness/project/pick', {});
            if (!picked?.cancelled && picked?.path) {
              status = await api.put('/api/harness/project', { root_path: picked.path, teach_mode: tmode });
              previewFile = null;
              await loadTree();
              toast(`已关联项目：${status.project?.name || picked.path}`, '✓');
              await onChanged?.(status);
              render();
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
            status = await api.put('/api/harness/project', { root_path: pathVal, teach_mode: tmode });
            previewFile = null;
            await loadTree();
            toast(`已关联项目：${status.project?.name || pathVal}`, '✓');
            await onChanged?.(status);
            render();
          } catch (e) {
            toast(e?.message || '绑定目录失败', '✕', 4200);
          }
        });

        host.querySelector('#inpProjFolderUpload')?.addEventListener('change', async (ev) => {
          const fl = ev.target.files;
          if (!fl || !fl.length) return;
          toast('正在读取项目源码文件…', '◎');
          const { projectName, files } = await readPickedFolderFiles(fl);
          if (!files.length) {
            toast('未读取到可读的文本或源码文件', '△');
            return;
          }
          try {
            if (isOfflineMob) {
              saveLocalCachedProject({ name: projectName, teach_mode: tmode, files });
              status = await fetchActiveProjectStatus();
            } else {
              status = await api.post('/api/harness/project/import', {
                project_name: projectName,
                teach_mode: tmode,
                files,
              });
            }
            previewFile = null;
            await loadTree();
            toast(`已导入项目「${projectName}」（${files.length} 个源码文件）`, '✓', 3200);
            await onChanged?.(status);
            render();
          } catch (e) {
            toast(e?.message || '导入项目失败', '✕');
          }
        });

        host.querySelector('#btnProjRefreshTree')?.addEventListener('click', async () => {
          status = await fetchActiveProjectStatus();
          await loadTree();
          toast('已重新扫描项目文件', '✓', 1800);
          await onChanged?.(status);
          render();
        });

        host.querySelector('#btnProjUnbind')?.addEventListener('click', async () => {
          if (status?.offline_local) {
            saveLocalCachedProject(null);
            status = await fetchActiveProjectStatus();
          } else {
            status = await api.del('/api/harness/project');
          }
          previewFile = null;
          treeFiles = [];
          toast('已断开项目工作区关联', '◎', 2000);
          await onChanged?.(status);
          render();
        });

        host.querySelector('#projTeachModeSeg')?.addEventListener('click', async (ev) => {
          const b = ev.target.closest('[data-ptm]');
          if (!b) return;
          const nextMode = b.dataset.ptm;
          try {
            if (status?.offline_local) {
              const loc = getLocalCachedProject();
              if (loc) {
                loc.teach_mode = nextMode;
                saveLocalCachedProject(loc);
              }
              status = await fetchActiveProjectStatus();
            } else {
              status = await api.put('/api/harness/project', { teach_mode: nextMode });
            }
            toast(`已切换为「${getTeachModeLabel(nextMode)}」模式`, '✓', 2000);
            await onChanged?.(status);
            render();
          } catch (e) {
            toast(e?.message || '切换模式失败', '✕');
          }
        });

        host.querySelectorAll('[data-bind-recent]').forEach((btn) => {
          btn.onclick = async () => {
            try {
              status = await api.put('/api/harness/project', { root_path: btn.dataset.bindRecent, teach_mode: tmode });
              previewFile = null;
              await loadTree();
              toast(`已切换项目：${status.project?.name}`, '✓');
              await onChanged?.(status);
              render();
            } catch (e) {
              toast(e?.message || '打开最近项目失败', '✕');
            }
          };
        });

        host.querySelectorAll('[data-proj-quick]').forEach((btn) => {
          btn.onclick = () => {
            const promptTxt = btn.dataset.projQuick || '';
            close();
            onSendPrompt?.(promptTxt);
          };
        });

        host.querySelector('#inpProjFileFilter')?.addEventListener('input', async (ev) => {
          searchQ = ev.target.value || '';
          await loadTree();
          render();
          const inp = host.querySelector('#inpProjFileFilter');
          if (inp) {
            inp.focus();
            inp.setSelectionRange(searchQ.length, searchQ.length);
          }
        });

        host.querySelectorAll('[data-proj-cite]').forEach((btn) => {
          btn.onclick = (ev) => {
            ev.stopPropagation();
            const rel = btn.dataset.projCite;
            let inlineSnippet = '';
            if (status?.offline_local) {
              const loc = getLocalCachedProject();
              const hit = (loc?.files || []).find((f) => f.path === rel);
              if (hit) inlineSnippet = `\n\n\`\`\`\n// ${hit.path}\n${String(hit.content || '').slice(0, 6000)}\n\`\`\`\n`;
            }
            close();
            onInsertReference?.(rel, inlineSnippet);
          };
        });

        host.querySelectorAll('[data-proj-open-file]').forEach((row) => {
          row.onclick = async () => {
            const rel = row.dataset.projOpenFile;
            if (!rel) return;
            if (status?.offline_local) {
              const loc = getLocalCachedProject();
              const hit = (loc?.files || []).find((f) => f.path === rel);
              if (hit) {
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
              previewFile = await api.get(`/api/harness/project/file?path=${encodeURIComponent(rel)}&start_line=1&end_line=260`);
              render();
            } catch (e) {
              toast(e?.message || '读取文件失败', '✕');
            }
          };
        });

        host.querySelector('#btnProjAskThisFile')?.addEventListener('click', () => {
          if (!previewFile?.path) return;
          const rel = previewFile.path;
          let extra = '';
          if (status?.offline_local && previewFile.content) {
            extra = `\n\n\`\`\`\n// ${rel}\n${String(previewFile.content).slice(0, 6000)}\n\`\`\``;
          }
          close();
          onSendPrompt?.(`请先阅读项目文件 \`${rel}\`，结合它的上下游调用关系，用「边做边教」的方式带我梳理核心逻辑并指出可以优化或需要注意的地方。${extra}`);
        });
      };

      render();
    },
  });
}
