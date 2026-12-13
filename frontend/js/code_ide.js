/* VS Code 风格圆角多语言分层高亮代码编辑器 + 本机编译器自动检测 + 独立输入区 (STDIN) / 输出区 (OUTPUT) */
import hljs from '../vendor/hljs/core.js';
import python from '../vendor/hljs/languages/python.js';
import cpp from '../vendor/hljs/languages/cpp.js';
import cLang from '../vendor/hljs/languages/c.js';
import java from '../vendor/hljs/languages/java.js';
import javascript from '../vendor/hljs/languages/javascript.js';
import typescript from '../vendor/hljs/languages/typescript.js';
import sql from '../vendor/hljs/languages/sql.js';
import bash from '../vendor/hljs/languages/bash.js';
import go from '../vendor/hljs/languages/go.js';
import rust from '../vendor/hljs/languages/rust.js';
import jsonLang from '../vendor/hljs/languages/json.js';
import xml from '../vendor/hljs/languages/xml.js';
import css from '../vendor/hljs/languages/css.js';
import plaintext from '../vendor/hljs/languages/plaintext.js';
import { api, isNativeMobileShell, isMobileUnconfigured } from './api.js?v=84';
import { esc, toast, openPopover } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';

const HLJS_LANGS = [
  ['python', python],
  ['cpp', cpp],
  ['c', cLang],
  ['java', java],
  ['csharp', java],
  ['javascript', javascript],
  ['typescript', typescript],
  ['sql', sql],
  ['bash', bash],
  ['powershell', bash],
  ['batch', bash],
  ['go', go],
  ['rust', rust],
  ['lua', javascript],
  ['php', javascript],
  ['ruby', python],
  ['json', jsonLang],
  ['xml', xml],
  ['css', css],
  ['plaintext', plaintext],
];

let _hljsReady = false;
function ensureIdeHljs() {
  if (_hljsReady) return;
  _hljsReady = true;
  for (const [name, def] of HLJS_LANGS) {
    if (!hljs.getLanguage(name)) {
      hljs.registerLanguage(name, def);
    }
  }
}

const FALLBACK_RUNTIMES = [
  { id: 'python', label: 'Python 3', short: 'PY', ext: '.py', hljs: 'python', available: true, version: 'Python 3', starter_code: 'print("Hello KnowWeave")\n' },
  { id: 'cpp', label: 'C++ 17', short: 'C++', ext: '.cpp', hljs: 'cpp', available: true, version: 'g++ (C++17)', starter_code: '#include <iostream>\nusing namespace std;\nint main() {\n    cout << "Hello C++" << endl;\n    return 0;\n}\n' },
  { id: 'c', label: 'C 11', short: 'C', ext: '.c', hljs: 'c', available: true, version: 'gcc (C11)', starter_code: '#include <stdio.h>\nint main(void) {\n    printf("Hello C\\n");\n    return 0;\n}\n' },
  { id: 'java', label: 'Java', short: 'JAVA', ext: '.java', hljs: 'java', available: true, version: 'JDK', starter_code: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello Java");\n    }\n}\n' },
  { id: 'javascript', label: 'JavaScript (Node.js)', short: 'JS', ext: '.js', hljs: 'javascript', available: true, version: 'Node.js', starter_code: 'console.log("Hello Node.js");\n' },
  { id: 'typescript', label: 'TypeScript', short: 'TS', ext: '.ts', hljs: 'typescript', available: true, version: 'TypeScript', starter_code: 'const msg: string = "Hello TS";\nconsole.log(msg);\n' },
  { id: 'csharp', label: 'C# (.NET)', short: 'C#', ext: '.cs', hljs: 'csharp', available: true, version: '.NET C#', starter_code: 'using System;\nclass Program { static void Main() { Console.WriteLine("Hello C#"); } }\n' },
  { id: 'sql', label: 'SQL (SQLite3)', short: 'SQL', ext: '.sql', hljs: 'sql', available: true, version: 'SQLite3', starter_code: 'SELECT * FROM students LIMIT 5;\n' },
];

const OFFLINE_RUNTIMES = FALLBACK_RUNTIMES.map((r) => ({
  ...r,
  available: false,
  version: '',
}));

let _runtimePromise = null;
let _cachedReport = null;
let _persistedFloatRect = null; // 切换工作区文件时平滑保持独立放大窗口位置与尺寸

export async function fetchDetectedRuntimes(forceRefresh = false) {
  if (isMobileUnconfigured()) {
    const offlineRep = {
      connected: false,
      remote_host: true,
      available_count: 0,
      total_count: OFFLINE_RUNTIMES.length,
      runtimes: OFFLINE_RUNTIMES,
    };
    _cachedReport = offlineRep;
    return offlineRep;
  }
  if (_cachedReport && _cachedReport.connected && !forceRefresh) return _cachedReport;
  if (_runtimePromise && !forceRefresh) return _runtimePromise;
  _runtimePromise = api
    .get(`/api/harness/code/runtimes${forceRefresh ? '?refresh=true' : ''}`)
    .then((rep) => {
      if (rep && Array.isArray(rep.runtimes) && rep.runtimes.length) {
        const out = {
          ...rep,
          connected: true,
          remote_host: isNativeMobileShell(),
        };
        _cachedReport = out;
        return out;
      }
      const fallbackOff = {
        connected: false,
        remote_host: isNativeMobileShell(),
        available_count: 0,
        total_count: OFFLINE_RUNTIMES.length,
        runtimes: OFFLINE_RUNTIMES,
      };
      _cachedReport = fallbackOff;
      return fallbackOff;
    })
    .catch(() => {
      const fallbackOff = {
        connected: false,
        remote_host: isNativeMobileShell(),
        available_count: 0,
        total_count: OFFLINE_RUNTIMES.length,
        runtimes: OFFLINE_RUNTIMES,
      };
      _cachedReport = fallbackOff;
      return fallbackOff;
    })
    .finally(() => {
      _runtimePromise = null;
    });
  return _runtimePromise;
}

export function highlightCodeHTML(code, langId = 'python') {
  ensureIdeHljs();
  const src = String(code ?? '');
  if (!src) return '';
  const grammar = hljs.getLanguage(langId) ? langId : 'python';
  try {
    return hljs.highlight(src, { language: grammar, ignoreIllegals: true }).value;
  } catch {
    return esc(src);
  }
}

export function guessLangFromPath(filePath = '') {
  const ext = (String(filePath).toLowerCase().match(/\.[a-z0-9]+$/) || [''])[0];
  const map = {
    '.py': 'python',
    '.cpp': 'cpp',
    '.cc': 'cpp',
    '.cxx': 'cpp',
    '.hpp': 'cpp',
    '.c': 'c',
    '.h': 'c',
    '.java': 'java',
    '.js': 'javascript',
    '.mjs': 'javascript',
    '.ts': 'typescript',
    '.cs': 'csharp',
    '.sql': 'sql',
    '.rs': 'rust',
    '.go': 'go',
    '.sh': 'bash',
    '.ps1': 'powershell',
    '.bat': 'batch',
    '.cmd': 'batch',
    '.lua': 'lua',
    '.php': 'php',
    '.rb': 'ruby',
  };
  return map[ext] || 'python';
}

/**
 * 挂载圆角 VS Code 风格代码编辑器与独立 STDIN / OUTPUT 终端面板
 */
export function mountVSCodeIDE(
  hostEl,
  {
    compact = false,
    files = null, // [{ path, label, source, language }] 传入则显示顶部圆角文件切换栏与 + 新建
    activePath = '',
    initialLanguage = 'python',
    initialCode = '',
    initialStdin = '',
    initialResult = null,
    showSave = false,
    showAskAi = true,
    askAiLabel = '请 AI 审阅辅导',
    onSelectFile = null,
    onCreateFile = null,
    onCodeChange = null,
    onLanguageChange = null,
    onSave = null,
    onRunComplete = null,
    onAskAi = null,
    apiPost = null,
  } = {}
) {
  if (!hostEl) return null;
  ensureIdeHljs();

  let curLang = initialLanguage || (activePath ? guessLangFromPath(activePath) : 'python');
  let curCode = String(initialCode ?? '');
  let curStdin = String(initialStdin ?? '');
  let lastResult = initialResult || null;
  let userEdited = false;
  const initOff = isMobileUnconfigured();
  let backendConnected = initOff ? false : Boolean(_cachedReport?.connected);
  let isRemoteBackend = isNativeMobileShell();
  let runtimes = initOff ? OFFLINE_RUNTIMES : _cachedReport?.runtimes || OFFLINE_RUNTIMES;
  let availableCount = initOff ? 0 : _cachedReport?.available_count ?? runtimes.filter((r) => r.available).length;

  const getLangMeta = (id) =>
    runtimes.find((r) => r.id === id) ||
    OFFLINE_RUNTIMES.find((r) => r.id === id) || {
      id,
      label: String(id || 'python').toUpperCase(),
      short: String(id || 'PY').slice(0, 3).toUpperCase(),
      ext: '.txt',
      available: false,
      version: '',
    };

  const formatEnvStatusText = (m) => {
    if (!backendConnected) {
      return isRemoteBackend ? '手机离线可高亮写代码 · 连上电脑就能运行' : '本机后台未响应 · 暂仅代码高亮';
    }
    if (isRemoteBackend) {
      return m.available ? `已连电脑 (${m.version || m.label})` : '电脑上还没装这个编译器';
    }
    return m.available ? (m.version || `本机已就绪 ${availableCount} 种语言`) : '本机未检测到此编译器';
  };

  const buildOutputInnerHTML = (res) => {
    if (!res) {
      if (!backendConnected && isRemoteBackend) {
        if (curLang === 'javascript') {
          return `<div class="vsc-term-empty">手机自带 JS 引擎准备好了，点上面 ▷ 运行代码 就能直接在手机上跑。</div>`;
        }
        return `<div class="vsc-term-empty">手机离线也能高亮写代码、请 AI 帮你看；切成 JavaScript 能在手机上直接跑，连上电脑就能跑全部编译语言。</div>`;
      }
      return `<div class="vsc-term-empty">写好代码后点上方 ▷ 运行代码，就能在这里看到本机运行输出</div>`;
    }
    if (res._running) {
      const targetEnv = isRemoteBackend ? '电脑上的' : '本机';
      return `<div class="vsc-term-empty is-running">正在调用${targetEnv} ${esc(getLangMeta(curLang).label)} 编译并执行…</div>`;
    }
    const ok = Boolean(res.ok);
    const stageLabelMap = {
      syntax: '语法诊断未通过',
      compile: '编译未通过',
      runtime_missing: '未检测到编译器',
      sql_error: 'SQL 执行错误',
      test: ok ? '测试用例全部通过' : '部分用例未通过',
      run: ok ? '编译与运行通过' : '运行异常退出',
    };
    const title = stageLabelMap[res.stage] || (ok ? '运行通过' : '未通过');
    const verTxt = res.runtime_version ? ` · ${res.runtime_version}` : '';
    const stdout = String(res.stdout || '').trim();
    const stderr = String(res.stderr || '').trim();

    return `
      <div class="vsc-term-status-row">
        <span class="vsc-status-pill ${ok ? 'is-ok' : 'is-err'}">${ok ? '✓' : '✕'} ${esc(title)}</span>
        <span class="vsc-term-meta mono">${esc((res.language || curLang).toUpperCase())}${esc(verTxt)} · ${Number(res.duration_ms || 0)} ms</span>
      </div>
      ${
        stdout
          ? `<pre class="vsc-term-pre mono">${esc(stdout)}</pre>`
          : ok && !stderr
          ? `<div class="vsc-term-empty" style="padding:6px 0">程序正常退出 (Exit Code 0)，无标准输出内容。</div>`
          : ''
      }
      ${stderr ? `<pre class="vsc-term-pre is-err mono">${esc(stderr)}</pre>` : ''}
    `;
  };

  const curMeta = getLangMeta(curLang);
  const hasFileStrip = Array.isArray(files);
  const curFileObj = hasFileStrip
    ? files.find((f) => f.path === activePath) || { path: activePath || 'practice/main.py', label: activePath || 'practice/main.py' }
    : null;

  hostEl.innerHTML = `
    <div class="vsc-ide-card vsc-shell ${compact ? 'is-compact' : ''}" data-vsc-card>
      <div class="vsc-titlebar" data-vsc-drag-bar>
        ${
          hasFileStrip
            ? `<button type="button" class="vsc-pill-btn vsc-file-btn" data-vsc-file-btn title="${esc(curFileObj.label || curFileObj.path)}（点击切换工作区代码文件）">
                 <span class="vsc-file-ico">${ICONS.file}</span>
                 <span class="vsc-file-name mono">${esc(curFileObj.label || curFileObj.path)}</span>
                 <span class="vsc-chev">${ICONS.chevDown}</span>
               </button>
               <button type="button" class="vsc-pill-btn vsc-newfile-btn" data-vsc-toggle-new title="在练习工作区新建代码文件">+ 新建</button>`
            : `<span class="vsc-window-caption mono">代码练习</span>`
        }
        <button type="button" class="vsc-pill-btn vsc-lang-btn ${curMeta.available ? 'is-ready' : 'is-missing'}" data-vsc-lang-btn title="自动检测本机已安装编译器，点击切换语言">
          <span data-vsc-lang-label>${esc(curMeta.label)}</span>
          <span class="vsc-chev">${ICONS.chevDown}</span>
        </button>
        ${
          !compact
            ? `<button type="button" class="vsc-pill-btn vsc-float-btn" data-vsc-float-toggle title="切换独立浮动大窗（支持按住标题栏自由上下左右移动）">
                 <span class="vsc-float-ico">${ICONS.expandWin}</span>
               </button>`
            : ''
        }
      </div>

      ${
        hasFileStrip
          ? `<div class="vsc-newfile-drawer" data-vsc-new-drawer style="display:none">
               <input class="input mono vsc-newfile-inp" data-vsc-new-inp placeholder="输入文件路径，如 algorithms/dijkstra.cpp 或 Main.java">
               <button type="button" class="btn sm primary" data-vsc-create-confirm>创建</button>
               <button type="button" class="btn sm ghost" data-vsc-create-cancel>取消</button>
             </div>`
          : ''
      }

      <div class="vsc-editor-surface" data-vsc-surface>
        <div class="vsc-gutter mono" aria-hidden="true"><div class="vsc-gutter-track" data-vsc-gutter><span>1</span></div></div>
        <div class="vsc-code-stage">
          <pre class="vsc-hl-layer mono" data-vsc-hl aria-hidden="true"><code class="hljs"></code></pre>
          <textarea class="vsc-input-layer mono" data-vsc-textarea wrap="soft" spellcheck="false" autocomplete="off" autocapitalize="off" placeholder="在此编写代码（支持自动换行与 Tab 缩进）…"></textarea>
        </div>
      </div>
      <div class="vsc-height-splitter" data-vsc-split-bar title="上下拖动可调整代码编辑区高度"><i></i></div>

      <div class="vsc-action-strip">
        <div class="vsc-action-left">
          <button type="button" class="btn sm primary vsc-run-btn" data-vsc-run>▷ 运行代码</button>
          ${showSave ? `<button type="button" class="btn sm vsc-act-btn" data-vsc-save>保存</button>` : ''}
          ${showAskAi ? `<button type="button" class="btn sm vsc-act-btn vsc-ask-btn" data-vsc-ask>${esc(askAiLabel)}</button>` : ''}
        </div>
        <div class="vsc-cursor-meta mono" data-vsc-status>
          Ln 1, Col 1 · ${esc(formatEnvStatusText(curMeta))}
        </div>
      </div>

      <div class="vsc-io-shell" data-vsc-io-shell>
        <div class="vsc-io-modebar">
          <span class="vsc-io-bar-lbl">输入与终端视图</span>
          <div class="kw-glide-seg" data-vsc-io-seg style="--glide-count:3;--glide-idx:0">
            <span class="kw-glide-pill" aria-hidden="true"></span>
            <button type="button" class="is-on" data-io-mode-btn="split" data-gidx="0">上下分块</button>
            <button type="button" data-io-mode-btn="stdin" data-gidx="1">标准输入</button>
            <button type="button" data-io-mode-btn="stdout" data-gidx="2">运行输出</button>
          </div>
        </div>

        <div class="vsc-io-viewport" data-vsc-io-vp data-io-mode="split" style="--vsc-col-ratio:0.45">
          <div class="vsc-io-track" data-vsc-io-track>
            <div class="vsc-io-pane vsc-stdin-pane">
              <div class="vsc-io-head">
                <span class="vsc-io-title">标准输入 STDIN</span>
                <button type="button" class="vsc-mini-act" data-vsc-clear-in title="清空标准输入">清空</button>
              </div>
              <textarea class="vsc-stdin-box mono" data-vsc-stdin rows="${compact ? 2 : 3}" spellcheck="false" placeholder="输入测试数据（对应 cin / input() / readline，无输入可留空）…">${esc(
                curStdin
              )}</textarea>
            </div>

            <div class="vsc-col-splitter" data-vsc-col-split title="左右拖动调整输入区与输出区宽度比例"><i class="vsc-col-grip"></i></div>

            <div class="vsc-io-pane vsc-stdout-pane">
              <div class="vsc-io-head">
                <span class="vsc-io-title">运行输出 OUTPUT</span>
                <div style="display:flex;gap:4px">
                  <button type="button" class="vsc-mini-act" data-vsc-copy-out title="复制运行输出">复制</button>
                  <button type="button" class="vsc-mini-act" data-vsc-clear-out title="清空终端输出">清空</button>
                </div>
              </div>
              <div class="vsc-term-body" data-vsc-out>${buildOutputInnerHTML(lastResult)}</div>
            </div>
          </div>
        </div>
      </div>
      ${!compact ? `<div class="vsc-resize-grip" data-vsc-resize title="按住拖拽自由缩放窗口大小"><i></i></div>` : ''}
    </div>
  `;

  const ta = hostEl.querySelector('[data-vsc-textarea]');
  const hlPre = hostEl.querySelector('[data-vsc-hl]');
  const hlCode = hlPre.querySelector('code');
  const gutter = hostEl.querySelector('[data-vsc-gutter]');
  const statusEl = hostEl.querySelector('[data-vsc-status]');
  const langBtn = hostEl.querySelector('[data-vsc-lang-btn]');
  const langLbl = hostEl.querySelector('[data-vsc-lang-label]');
  const stdinBox = hostEl.querySelector('[data-vsc-stdin]');
  const outBox = hostEl.querySelector('[data-vsc-out]');
  const runBtn = hostEl.querySelector('[data-vsc-run]');

  ta.value = curCode;
  const isNarrowWrap = () => (window.innerWidth || 1280) <= 860;
  let wrapMeasureEl = null;
  const ensureWrapMeasurer = () => {
    if (wrapMeasureEl) return wrapMeasureEl;
    const m = document.createElement('div');
    m.className = 'vsc-wrap-measurer mono';
    m.setAttribute('aria-hidden', 'true');
    m.style.cssText =
      'position:fixed;left:-99999px;top:0;visibility:hidden;pointer-events:none;white-space:pre-wrap;overflow-wrap:break-word;word-break:break-word;box-sizing:border-box;border:0;margin:0;padding:0;tab-size:4;';
    document.body.appendChild(m);
    wrapMeasureEl = m;
    return m;
  };

  const syncHighlightAndGutter = () => {
    const val = ta.value;
    curCode = val;
    const softWrap = isNarrowWrap();
    ta.setAttribute('wrap', softWrap ? 'soft' : 'off');
    const lines = val.split('\n');
    const lineCount = Math.max(1, lines.length);
    // 计算光标所在行与列
    const pos = ta.selectionStart || 0;
    const before = val.slice(0, pos).split('\n');
    const curLn = before.length;
    const curCol = (before[before.length - 1] || '').length + 1;

    let lineHeights = null;
    if (softWrap && ta.clientWidth > 40) {
      const cs = getComputedStyle(ta);
      const padL = parseFloat(cs.paddingLeft) || 10;
      const padR = parseFloat(cs.paddingRight) || 10;
      const contentW = Math.max(40, ta.clientWidth - padL - padR);
      const m = ensureWrapMeasurer();
      m.style.width = `${contentW}px`;
      m.style.font = cs.font;
      m.style.letterSpacing = cs.letterSpacing;
      m.style.lineHeight = cs.lineHeight;
      lineHeights = lines.map((ln) => {
        m.textContent = ln.length ? ln : ' ';
        return Math.max(18, Math.round(m.getBoundingClientRect().height * 10) / 10);
      });
    }

    let gHtml = '';
    for (let i = 1; i <= lineCount; i++) {
      const hStyle = lineHeights ? ` style="height:${lineHeights[i - 1]}px"` : '';
      gHtml += `<span class="${i === curLn ? 'is-cur' : ''}"${hStyle}>${i}</span>`;
    }
    gutter.innerHTML = gHtml;

    // 末尾若以换行符结尾，补一个零宽空格保证 pre 与 textarea 行高完全一致
    const rendered = highlightCodeHTML(val, getLangMeta(curLang).hljs || curLang);
    hlCode.innerHTML = val.endsWith('\n') ? rendered + '\u200b' : rendered || ' ';

    const m = getLangMeta(curLang);
    statusEl.textContent = `Ln ${curLn}, Col ${curCol} · ${formatEnvStatusText(m)}`;
  };

  const syncScroll = () => {
    const sx = isNarrowWrap() ? 0 : ta.scrollLeft;
    const sy = ta.scrollTop;
    hlPre.style.transform = `translate3d(${-sx}px, ${-sy}px, 0)`;
    gutter.style.transform = `translate3d(0, ${-sy}px, 0)`;
  };
  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(() => {
      if (!hostEl.isConnected) {
        ro.disconnect();
        wrapMeasureEl?.remove();
        wrapMeasureEl = null;
        return;
      }
      syncHighlightAndGutter();
    });
    ro.observe(ta);
  }

  const refreshLangButtonUI = () => {
    const m = getLangMeta(curLang);
    const localJsReady = !backendConnected && isRemoteBackend && curLang === 'javascript';
    langLbl.textContent = m.label;
    langBtn.classList.toggle('is-ready', Boolean((backendConnected && m.available) || localJsReady));
    langBtn.classList.toggle('is-missing', !((backendConnected && m.available) || localJsReady));
    if (!backendConnected && !lastResult) {
      outBox.innerHTML = buildOutputInnerHTML(null);
    }
    syncHighlightAndGutter();
  };

  // 异步拉取后端真实探测到的编译器列表（手机未连电脑时绝不伪造本机已安装）
  fetchDetectedRuntimes(false).then((rep) => {
    backendConnected = Boolean(rep.connected);
    isRemoteBackend = Boolean(rep.remote_host);
    runtimes = rep.runtimes || OFFLINE_RUNTIMES;
    availableCount = rep.available_count ?? runtimes.filter((r) => r.available).length;
    if (hostEl.isConnected) refreshLangButtonUI();
  });

  // 支持按住编辑区底部细分隔条自由拉伸代码区高度（方便边看题边写代码并露出下方运行/输入输出区）
  const editorSurface = hostEl.querySelector('[data-vsc-surface]');
  const splitBar = hostEl.querySelector('[data-vsc-split-bar]');
  if (splitBar && editorSurface) {
    splitBar.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      const startY = e.clientY;
      const startH = editorSurface.getBoundingClientRect().height;
      splitBar.setPointerCapture?.(e.pointerId);
      const onMove = (ev) => {
        const nextH = Math.max(92, Math.min(520, Math.round(startH + (ev.clientY - startY))));
        editorSurface.style.height = `${nextH}px`;
        editorSurface.style.minHeight = `${nextH}px`;
        editorSurface.style.flex = '0 0 auto';
        syncScroll();
      };
      const onUp = (ev) => {
        splitBar.releasePointerCapture?.(ev.pointerId);
        splitBar.removeEventListener('pointermove', onMove);
        splitBar.removeEventListener('pointerup', onUp);
        splitBar.removeEventListener('pointercancel', onUp);
      };
      splitBar.addEventListener('pointermove', onMove);
      splitBar.addEventListener('pointerup', onUp);
      splitBar.addEventListener('pointercancel', onUp);
    });
  }

  // 多宫格滑轨切换（双栏对照 / 标准输入 / 运行输出）+ 双栏横向比例拖拽 + 单栏手势左右滑动切换
  const ioSeg = hostEl.querySelector('[data-vsc-io-seg]');
  const ioVp = hostEl.querySelector('[data-vsc-io-vp]');
  const colSplit = hostEl.querySelector('[data-vsc-col-split]');
  let curIoMode = 'split';
  const setIoMode = (mode) => {
    curIoMode = mode;
    const idxMap = { split: 0, stdin: 1, stdout: 2 };
    const gIdx = idxMap[mode] ?? 0;
    if (ioSeg) {
      ioSeg.style.setProperty('--glide-idx', String(gIdx));
      ioSeg.querySelectorAll('[data-io-mode-btn]').forEach((b) => {
        b.classList.toggle('is-on', b.dataset.ioModeBtn === mode);
      });
    }
    if (ioVp) {
      ioVp.dataset.ioMode = mode;
    }
  };
  if ((window.innerWidth || 1280) <= 860) {
    setIoMode('stdout');
  }
  ioSeg?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-io-mode-btn]');
    if (!btn) return;
    setIoMode(btn.dataset.ioModeBtn);
  });
  if (colSplit && ioVp) {
    colSplit.addEventListener('pointerdown', (e) => {
      if (curIoMode !== 'split') return;
      e.preventDefault();
      e.stopPropagation();
      const vpRect = ioVp.getBoundingClientRect();
      colSplit.classList.add('is-dragging');
      colSplit.setPointerCapture?.(e.pointerId);
      const onMove = (me) => {
        const w = Math.max(180, vpRect.width);
        const ratio = Math.max(0.26, Math.min(0.74, (me.clientX - vpRect.left) / w));
        ioVp.style.setProperty('--vsc-col-ratio', ratio.toFixed(3));
      };
      const onUp = (ue) => {
        colSplit.classList.remove('is-dragging');
        colSplit.releasePointerCapture?.(ue.pointerId);
        colSplit.removeEventListener('pointermove', onMove);
        colSplit.removeEventListener('pointerup', onUp);
        colSplit.removeEventListener('pointercancel', onUp);
      };
      colSplit.addEventListener('pointermove', onMove);
      colSplit.addEventListener('pointerup', onUp);
      colSplit.addEventListener('pointercancel', onUp);
    });
  }
  if (ioVp) {
    let swipeStartX = 0;
    let swipeStartY = 0;
    ioVp.addEventListener('pointerdown', (pe) => {
      if (curIoMode === 'split' || pe.target.closest('[data-vsc-col-split]')) return;
      swipeStartX = pe.clientX;
      swipeStartY = pe.clientY;
    });
    ioVp.addEventListener('pointerup', (pe) => {
      if (curIoMode === 'split' || !swipeStartX) return;
      const dx = pe.clientX - swipeStartX;
      const dy = pe.clientY - swipeStartY;
      swipeStartX = 0;
      if (Math.abs(dx) > 46 && Math.abs(dx) > Math.abs(dy) * 1.45) {
        if (dx < 0 && curIoMode === 'stdin') setIoMode('stdout');
        else if (dx > 0 && curIoMode === 'stdout') setIoMode('stdin');
      }
    });
  }

  syncHighlightAndGutter();

  ta.addEventListener('input', () => {
    userEdited = true;
    syncHighlightAndGutter();
    syncScroll();
    onCodeChange?.(ta.value);
  });
  ta.addEventListener('scroll', syncScroll, { passive: true });
  ta.addEventListener(
    'wheel',
    (e) => {
      if (e.shiftKey && !e.deltaX && e.deltaY) {
        e.preventDefault();
        ta.scrollLeft += e.deltaY;
        syncScroll();
      }
    },
    { passive: false }
  );

  // 支持一键放大为脱离侧栏裁切层 (document.body Portal) 的独立悬浮宽屏窗口，支持标题栏自由拖动、右下角缩放与双击全屏还原
  const ideCard = hostEl.querySelector('[data-vsc-card]');
  const floatBtn = ideCard?.querySelector('[data-vsc-float-toggle]');
  const dragBar = ideCard?.querySelector('[data-vsc-drag-bar]');
  const resizeGrip = ideCard?.querySelector('[data-vsc-resize]');
  const hostKey = hostEl.id || 'vsc-host';

  // 若上一次因切换代码文件触发重绘前处于独立放大态，先清理旧脱离节点并无缝承接放大状态
  let resumeFloatGeom = null;
  document.querySelectorAll(`.vsc-ide-card.is-floating[data-vsc-owner="${hostKey}"]`).forEach((oldEl) => {
    if (_persistedFloatRect) resumeFloatGeom = { ..._persistedFloatRect };
    oldEl.remove();
  });
  if (ideCard) ideCard.dataset.vscOwner = hostKey;

  let isFloating = false;
  let isMaximized = false;
  let floatRect = resumeFloatGeom || null;
  let preMaxRect = null;
  let placeholderEl = null;
  let hostWatchTimer = null;

  const clampFloatRect = (r) => {
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const w = Math.max(420, Math.min(vw - 20, Math.round(r.w)));
    const h = Math.max(360, Math.min(vh - 20, Math.round(r.h)));
    const left = Math.max(10, Math.min(vw - w - 10, Math.round(r.left)));
    const top = Math.max(10, Math.min(vh - 56, Math.round(r.top)));
    return { left, top, w, h };
  };

  const applyFloatRectDOM = (r) => {
    if (!ideCard || !isFloating) return;
    const c = clampFloatRect(r);
    floatRect = c;
    _persistedFloatRect = { ...c };
    ideCard.style.left = `${c.left}px`;
    ideCard.style.top = `${c.top}px`;
    ideCard.style.width = `${c.w}px`;
    ideCard.style.height = `${c.h}px`;
  };

  const stopHostWatch = () => {
    if (hostWatchTimer) {
      clearInterval(hostWatchTimer);
      hostWatchTimer = null;
    }
  };

  const setFloatingMode = (nextFloat, initialGeom = null) => {
    if (!ideCard || !floatBtn) return;
    isFloating = Boolean(nextFloat);
    const icoSpan = floatBtn.querySelector('.vsc-float-ico');
    if (icoSpan) icoSpan.innerHTML = isFloating ? ICONS.collapseWin : ICONS.expandWin;
    floatBtn.title = isFloating
      ? '嵌回右侧工作栏（也可按 Esc 键）'
      : '放大为独立宽屏窗口（可按住标题栏自由拖动、右下角缩放）';
    floatBtn.classList.toggle('is-active', isFloating);

    if (isFloating) {
      if (!placeholderEl) {
        placeholderEl = document.createElement('div');
        placeholderEl.className = 'vsc-dock-placeholder';
        placeholderEl.innerHTML = `
          <div class="vsc-dock-ph-icon">${ICONS.file}</div>
          <div class="vsc-dock-ph-title">代码编辑器已放大为独立悬浮窗口</div>
          <div class="vsc-dock-ph-sub">可按住窗口顶部自由拖动位置，或拖拽窗口右下角调节尺寸</div>
          <button type="button" class="btn sm primary" data-vsc-dock-back>嵌回右侧工作栏</button>
        `;
        placeholderEl.querySelector('[data-vsc-dock-back]')?.addEventListener('click', () => setFloatingMode(false));
      }
      if (ideCard.parentNode === hostEl) {
        hostEl.replaceChild(placeholderEl, ideCard);
      }
      document.body.appendChild(ideCard);
      ideCard.classList.add('is-floating');

      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 800;
      const defW = Math.min(880, vw - 48);
      const defH = Math.min(640, vh - 68);
      const targetRect = initialGeom ||
        floatRect || {
          w: defW,
          h: defH,
          left: Math.round((vw - defW) * 0.5),
          top: Math.max(24, Math.round((vh - defH) * 0.46)),
        };
      applyFloatRectDOM(targetRect);

      stopHostWatch();
      hostWatchTimer = setInterval(() => {
        // 若用户切换到其他主模块或关闭了侧栏导致宿主销毁，自动回收悬浮窗避免残留
        if (!placeholderEl?.isConnected) {
          stopHostWatch();
          _persistedFloatRect = null;
          ideCard.remove();
        }
      }, 450);
    } else {
      stopHostWatch();
      isMaximized = false;
      _persistedFloatRect = null;
      ideCard.classList.remove('is-floating');
      ideCard.style.left = '';
      ideCard.style.top = '';
      ideCard.style.width = '';
      ideCard.style.height = '';
      if (placeholderEl?.parentNode) {
        placeholderEl.parentNode.replaceChild(ideCard, placeholderEl);
      } else if (hostEl.isConnected && ideCard.parentNode !== hostEl) {
        hostEl.innerHTML = '';
        hostEl.appendChild(ideCard);
      }
    }
    requestAnimationFrame(() => {
      syncScroll();
      ta.focus({ preventScroll: true });
    });
  };

  floatBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    setFloatingMode(!isFloating);
  });

  if (dragBar && ideCard && !compact) {
    dragBar.addEventListener('dblclick', (e) => {
      if (!isFloating || e.target.closest('button, input, select')) return;
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 800;
      if (!isMaximized) {
        preMaxRect = floatRect ? { ...floatRect } : null;
        isMaximized = true;
        applyFloatRectDOM({ left: 18, top: 18, w: vw - 36, h: vh - 36 });
      } else {
        isMaximized = false;
        if (preMaxRect) applyFloatRectDOM(preMaxRect);
      }
      requestAnimationFrame(syncScroll);
    });

    dragBar.addEventListener('pointerdown', (e) => {
      if (!isFloating || e.target.closest('button, input, select')) return;
      e.preventDefault();
      isMaximized = false;
      const base = floatRect || {
        left: ideCard.offsetLeft,
        top: ideCard.offsetTop,
        w: ideCard.offsetWidth,
        h: ideCard.offsetHeight,
      };
      const startX = e.clientX;
      const startY = e.clientY;
      ideCard.classList.add('is-moving');
      dragBar.setPointerCapture?.(e.pointerId);
      const onMove = (ev) => {
        applyFloatRectDOM({
          ...base,
          left: base.left + (ev.clientX - startX),
          top: base.top + (ev.clientY - startY),
        });
      };
      const onUp = (ev) => {
        ideCard.classList.remove('is-moving');
        dragBar.releasePointerCapture?.(ev.pointerId);
        dragBar.removeEventListener('pointermove', onMove);
        dragBar.removeEventListener('pointerup', onUp);
        dragBar.removeEventListener('pointercancel', onUp);
      };
      dragBar.addEventListener('pointermove', onMove);
      dragBar.addEventListener('pointerup', onUp);
      dragBar.addEventListener('pointercancel', onUp);
    });
  }

  if (resizeGrip && ideCard && !compact) {
    resizeGrip.addEventListener('pointerdown', (e) => {
      if (!isFloating) return;
      e.preventDefault();
      e.stopPropagation();
      isMaximized = false;
      const base = floatRect || {
        left: ideCard.offsetLeft,
        top: ideCard.offsetTop,
        w: ideCard.offsetWidth,
        h: ideCard.offsetHeight,
      };
      const startX = e.clientX;
      const startY = e.clientY;
      ideCard.classList.add('is-moving');
      resizeGrip.setPointerCapture?.(e.pointerId);
      const onMove = (ev) => {
        applyFloatRectDOM({
          ...base,
          w: base.w + (ev.clientX - startX),
          h: base.h + (ev.clientY - startY),
        });
        syncScroll();
      };
      const onUp = (ev) => {
        ideCard.classList.remove('is-moving');
        resizeGrip.releasePointerCapture?.(ev.pointerId);
        resizeGrip.removeEventListener('pointermove', onMove);
        resizeGrip.removeEventListener('pointerup', onUp);
        resizeGrip.removeEventListener('pointercancel', onUp);
      };
      resizeGrip.addEventListener('pointermove', onMove);
      resizeGrip.addEventListener('pointerup', onUp);
      resizeGrip.addEventListener('pointercancel', onUp);
    });
  }

  ideCard?.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && isFloating && document.activeElement !== newInp) {
      e.stopPropagation();
      setFloatingMode(false);
    }
  });

  if (resumeFloatGeom && !compact) {
    setFloatingMode(true, resumeFloatGeom);
  }
  ta.addEventListener('click', syncHighlightAndGutter);
  ta.addEventListener('keyup', (e) => {
    if (e.key.startsWith('Arrow') || e.key === 'Home' || e.key === 'End') {
      syncHighlightAndGutter();
    }
  });

  ta.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      runCode();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S') && showSave) {
      e.preventDefault();
      onSave?.({ path: activePath, language: curLang, code: ta.value });
      return;
    }
    if (e.key === 'Tab') {
      e.preventDefault();
      const s = ta.selectionStart;
      const end = ta.selectionEnd;
      ta.value = ta.value.slice(0, s) + '    ' + ta.value.slice(end);
      ta.selectionStart = ta.selectionEnd = s + 4;
      userEdited = true;
      syncHighlightAndGutter();
      onCodeChange?.(ta.value);
      return;
    }
    if (e.key === 'Enter') {
      const s = ta.selectionStart;
      const end = ta.selectionEnd;
      const before = ta.value.slice(0, s);
      const curLine = before.split('\n').pop() || '';
      const indentMatch = curLine.match(/^[ \t]*/);
      const baseIndent = indentMatch ? indentMatch[0] : '';
      const extra = /[:{]\s*$/.test(curLine.trim()) ? '    ' : '';
      if (baseIndent || extra) {
        e.preventDefault();
        const ins = '\n' + baseIndent + extra;
        ta.value = ta.value.slice(0, s) + ins + ta.value.slice(end);
        ta.selectionStart = ta.selectionEnd = s + ins.length;
        userEdited = true;
        syncHighlightAndGutter();
        syncScroll();
        onCodeChange?.(ta.value);
      }
    }
  });

  stdinBox?.addEventListener('input', () => {
    curStdin = stdinBox.value;
  });

  hostEl.querySelector('[data-vsc-clear-in]')?.addEventListener('click', () => {
    if (stdinBox) {
      stdinBox.value = '';
      curStdin = '';
      stdinBox.focus();
    }
  });

  hostEl.querySelector('[data-vsc-clear-out]')?.addEventListener('click', () => {
    lastResult = null;
    outBox.innerHTML = buildOutputInnerHTML(null);
  });

  hostEl.querySelector('[data-vsc-copy-out]')?.addEventListener('click', () => {
    const raw = [lastResult?.stdout, lastResult?.stderr].filter(Boolean).join('\n').trim();
    if (!raw) {
      toast('当前输出区暂无内容可复制', '△');
      return;
    }
    navigator.clipboard?.writeText(raw);
    toast('运行输出已复制到剪贴板', '✓');
  });

  // 语言选择轻量浮动菜单（紧凑不遮挡编辑器与运行区；如实区分本机 / 电脑后端 / 需连电脑）
  const openLangPicker = () => {
    const isMob = (window.innerWidth || 1280) <= 860;
    const badgeFor = (r) => {
      if (!backendConnected) return isRemoteBackend ? (r.id === 'javascript' ? '手机可跑' : '连电脑跑') : '服务未连';
      if (isRemoteBackend) return r.available ? '电脑能跑' : '电脑未装';
      return r.available ? '本机已就绪' : '未安装';
    };
    const subFor = (r) => {
      if (isMob) return '';
      if (!backendConnected) {
        return isRemoteBackend ? '手机离线可高亮写代码，连同一 Wi-Fi 电脑就能编译运行' : '本机后台服务启动后即可直接编译运行';
      }
      if (isRemoteBackend) {
        return r.available ? `已连电脑：${r.version || '可用'}` : '所连电脑还没装这个编译器';
      }
      return r.available ? r.version || '已检测到这台电脑的运行环境' : '这台电脑上还没检测到该语言编译器';
    };
    const opts = runtimes.map((r) => ({
      value: r.id,
      sym: r.short || r.id.slice(0, 3).toUpperCase(),
      label: r.label,
      badge: badgeFor(r),
      sub: subFor(r),
    }));
    const headerTitle = !backendConnected
      ? isRemoteBackend
        ? '换种语言（JS 手机直跑，其他连电脑跑）'
        : '切换语言（本机后台未连接）'
      : isRemoteBackend
      ? `已连电脑环境（可用 ${availableCount}/${runtimes.length}）`
      : `本机编译环境（已就绪 ${availableCount}/${runtimes.length}）`;

    openPopover(
      langBtn,
      opts,
      curLang,
      (pickedId) => {
        curLang = pickedId;
        const nextMeta = getLangMeta(pickedId);
        if (!userEdited && !hasFileStrip && nextMeta.starter_code) {
          ta.value = nextMeta.starter_code;
          curCode = ta.value;
        }
        refreshLangButtonUI();
        onLanguageChange?.(pickedId, nextMeta);
      },
      {
        headerTitle,
        width: isMob ? 232 : 290,
        maxHeight: isMob ? 210 : 320,
        compact: true,
        footerAction: {
          label: isRemoteBackend ? '↻ 重新看看电脑上的运行环境' : '↻ 重新扫描这台电脑的编译器',
          onClick: async () => {
            const rep = await fetchDetectedRuntimes(true);
            backendConnected = Boolean(rep.connected);
            isRemoteBackend = Boolean(rep.remote_host);
            runtimes = rep.runtimes || OFFLINE_RUNTIMES;
            availableCount = rep.available_count ?? runtimes.filter((r) => r.available).length;
            refreshLangButtonUI();
            if (!backendConnected && isRemoteBackend) {
              toast('现在还没连上电脑，去手机设置里的 连接电脑与同步 连上同一 Wi-Fi 电脑就能跑了', '△');
            } else {
              toast(`扫描完成：${isRemoteBackend ? '所连电脑' : '这台电脑'}已有 ${availableCount} 种语言环境就绪`, '✓');
            }
          },
        },
      }
    );
  };
  langBtn?.addEventListener('click', openLangPicker);

  // 文件切换圆角浮动菜单 + 内联新建抽屉
  const fileBtn = hostEl.querySelector('[data-vsc-file-btn]');
  const newDrawer = hostEl.querySelector('[data-vsc-new-drawer]');
  const newInp = hostEl.querySelector('[data-vsc-new-inp]');
  const toggleNewDrawer = (forceOpen) => {
    if (!newDrawer) return;
    const show = forceOpen !== undefined ? forceOpen : newDrawer.style.display === 'none';
    newDrawer.style.display = show ? 'flex' : 'none';
    if (show) newInp?.focus();
  };

  hostEl.querySelector('[data-vsc-toggle-new]')?.addEventListener('click', () => toggleNewDrawer());
  hostEl.querySelector('[data-vsc-create-cancel]')?.addEventListener('click', () => toggleNewDrawer(false));
  const submitCreateFile = () => {
    const p = (newInp?.value || '').trim();
    if (!p) {
      toast('请输入文件路径，如 algorithms/topo_sort.py', '△');
      return;
    }
    const guessed = guessLangFromPath(p);
    const tpl = getLangMeta(guessed).starter_code || '';
    onCreateFile?.(p, guessed, tpl);
  };
  hostEl.querySelector('[data-vsc-create-confirm]')?.addEventListener('click', submitCreateFile);
  newInp?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      submitCreateFile();
    } else if (e.key === 'Escape') {
      toggleNewDrawer(false);
    }
  });

  if (fileBtn && hasFileStrip) {
    fileBtn.addEventListener('click', () => {
      const fOpts = (files || []).map((f) => {
        const lMeta = getLangMeta(f.language || guessLangFromPath(f.path));
        return {
          value: f.path,
          sym: lMeta.short || 'CODE',
          label: f.path,
          badge: f.source === 'attachment' ? '会话上传' : lMeta.label,
          sub: f.source === 'attachment' ? '来自当前对话上传的代码附件' : '练习工作区文件（AI 可协同读写）',
        };
      });
      openPopover(fileBtn, fOpts, activePath, (pickedPath) => onSelectFile?.(pickedPath), {
        headerTitle: '选择工作区代码文件或上传附件',
        width: 310,
        footerAction: {
          label: '+ 在工作区新建代码文件',
          onClick: () => toggleNewDrawer(true),
        },
      });
    });
  }

  const runLocalJsOffline = (srcCode, rawStdin) => {
    const t0 = performance.now();
    const logs = [];
    const errs = [];
    const lines = String(rawStdin || '').replace(/\r\n/g, '\n').split('\n');
    let lineCursor = 0;
    const fmtArg = (v) => {
      if (typeof v === 'string') return v;
      try {
        return JSON.stringify(v);
      } catch {
        return String(v);
      }
    };
    const mockConsole = {
      log: (...args) => logs.push(args.map(fmtArg).join(' ')),
      info: (...args) => logs.push(args.map(fmtArg).join(' ')),
      warn: (...args) => logs.push(args.map(fmtArg).join(' ')),
      error: (...args) => errs.push(args.map(fmtArg).join(' ')),
    };
    const readline = () => (lineCursor < lines.length ? lines[lineCursor++] : '');
    try {
      const fn = new Function('console', 'readline', 'input', 'stdin', `"use strict";\n${srcCode}`);
      fn(mockConsole, readline, readline, String(rawStdin || ''));
      return {
        ok: errs.length === 0,
        stage: 'run',
        language: 'javascript',
        runtime_version: '本机内置 JS 引擎',
        stdout: logs.join('\n'),
        stderr: errs.join('\n'),
        duration_ms: Math.max(1, Math.round(performance.now() - t0)),
      };
    } catch (err) {
      return {
        ok: false,
        stage: 'run',
        language: 'javascript',
        runtime_version: '本机内置 JS 引擎',
        stdout: logs.join('\n'),
        stderr: String(err?.stack || err?.message || err),
        duration_ms: Math.max(1, Math.round(performance.now() - t0)),
      };
    }
  };

  const runCode = async () => {
    const code = (ta.value || '').trim();
    if (!code) {
      toast('请先在编辑器中输入代码', '△');
      return;
    }
    if (curIoMode === 'stdin' || ((window.innerWidth || 1280) <= 860 && !isFloating && (ideCard?.getBoundingClientRect().height || 600) < 520)) {
      setIoMode('stdout');
    }
    if (isMobileUnconfigured()) {
      if (curLang === 'javascript') {
        lastResult = runLocalJsOffline(code, stdinBox?.value || '');
        outBox.innerHTML = buildOutputInnerHTML(lastResult);
        onRunComplete?.(lastResult);
        return;
      }
      lastResult = {
        ok: false,
        stage: 'runtime_missing',
        language: curLang,
        stdout: '',
        stderr: '这种语言需要编译器才能跑：可以点上面的 请 AI 审阅辅导，让手机直连模型帮你逐行推演运行结果；也可以去手机设置里的 连接电脑与同步 连上电脑运行（切成 JavaScript 可以直接在手机上离线跑）。',
        duration_ms: 0,
      };
      outBox.innerHTML = buildOutputInnerHTML(lastResult);
      toast('JavaScript 可以直接在手机上跑；其他语言连上电脑就能跑，或者点请 AI 审阅', '△');
      return;
    }
    if (runBtn) {
      runBtn.disabled = true;
      runBtn.textContent = '运行中…';
    }
    outBox.innerHTML = buildOutputInnerHTML({ _running: true });
    try {
      const postFn = apiPost || ((url, body) => api.post(url, body));
      const res = await postFn('/api/harness/code/check', {
        language: curLang,
        code,
        stdin: stdinBox?.value || '',
      });
      lastResult = res;
      outBox.innerHTML = buildOutputInnerHTML(res);
      requestAnimationFrame(() => outBox?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }));
      onRunComplete?.(res);
    } catch (e) {
      lastResult = { ok: false, stage: 'error', language: curLang, stdout: '', stderr: e?.message || '沙箱请求失败', duration_ms: 0 };
      outBox.innerHTML = buildOutputInnerHTML(lastResult);
    } finally {
      if (runBtn) {
        runBtn.disabled = false;
        runBtn.textContent = '▷ 运行代码';
      }
    }
  };

  runBtn?.addEventListener('click', runCode);
  hostEl.querySelector('[data-vsc-save]')?.addEventListener('click', () => {
    onSave?.({ path: activePath, language: curLang, code: ta.value });
  });
  hostEl.querySelector('[data-vsc-ask]')?.addEventListener('click', () => {
    onAskAi?.({
      path: activePath,
      language: curLang,
      code: ta.value,
      stdin: stdinBox?.value || '',
      lastResult,
    });
  });

  return {
    getCode: () => ta.value,
    getLanguage: () => curLang,
    getLastResult: () => lastResult,
    run: runCode,
  };
}
