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
import { esc, toast, openPopover, animatePanelToggle } from './ui.js?v=84';
import { isReducedMotion, scaledMs } from './motion.js?v=84';
import { ICONS } from './icons.js?v=84';
import { renderResultRingHTML } from './result_ring.js?v=84';
import { hasPairedRemoteTerminal, runRemoteSandboxedCodeCheck } from './sync_manager.js?v=84';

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

export function isLightweightBrowserJs(srcCode = '') {
  const code = String(srcCode || '');
  if (!code.trim()) return true;
  if (/\b(?:require\s*\(|process\.|module\.exports|__dirname|__filename)\b/.test(code)) return false;
  if (/\bfrom\s+['"](?:node:)?(?:fs|path|os|child_process|http|https|net|crypto|stream|url)['"]/.test(code)) return false;
  return true;
}

/**
 * 隔离沙箱 iframe Worker 轻量 JS 运行器：
 * - 严格使用 sandbox="allow-scripts"（不透明独立源，无父窗口 DOM / localStorage / Cookie / 凭据访问权限）；
 * - 在沙箱 iframe 内进一步派生 Blob Web Worker 执行用户代码（防死循环卡死主线程 / WebView，超时立刻 terminate + 销毁 iframe）；
 * - 叠加严格 CSP（default-src 'none'; worker-src blob:; connect-src 'none'），杜绝沙箱脚本发起任何外联请求；
 * - 仅通过带随机 runId 校验的 postMessage 双向通信，严禁任何同源动态函数求值。
 */
export function runSandboxedJsInIframe(srcCode, rawStdin = '', { timeoutMs = 3000 } = {}) {
  const t0 = performance.now();
  const code = String(srcCode ?? '');
  const stdinStr = String(rawStdin ?? '');
  if (typeof document === 'undefined' || typeof window === 'undefined') {
    return Promise.resolve({
      ok: false,
      stage: 'run',
      language: 'javascript',
      runtime_version: '浏览器隔离沙箱 (sandbox iframe Worker)',
      sandbox_isolated: true,
      stdout: '',
      stderr: '当前环境不支持浏览器隔离沙箱 iframe Worker。',
      duration_ms: 0,
    });
  }

  const runId = `kw_sb_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
  const effectiveTimeout = Math.max(500, Number(timeoutMs) || 3000);

  return new Promise((resolve) => {
    const iframe = document.createElement('iframe');
    iframe.setAttribute('sandbox', 'allow-scripts');
    iframe.setAttribute('data-kw-code-sandbox', '1');
    iframe.setAttribute('aria-hidden', 'true');
    iframe.setAttribute('tabindex', '-1');
    iframe.style.cssText = 'position:fixed;left:-9999px;top:-9999px;width:0;height:0;border:0;visibility:hidden;pointer-events:none;';

    let settled = false;
    let timerId = 0;

    const cleanup = () => {
      if (timerId) {
        clearTimeout(timerId);
        timerId = 0;
      }
      window.removeEventListener('message', onMessage);
      try {
        iframe.remove();
      } catch {}
    };

    const done = (payload) => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve({
        ok: Boolean(payload?.ok),
        stage: 'run',
        language: 'javascript',
        runtime_version: payload?.workerUsed
          ? '浏览器隔离沙箱 (sandbox iframe Worker)'
          : '浏览器隔离沙箱 (sandbox iframe)',
        sandbox_isolated: true,
        stdout: String(payload?.stdout || ''),
        stderr: String(payload?.stderr || ''),
        duration_ms: Math.max(1, Math.round(Number(payload?.duration_ms || performance.now() - t0))),
      });
    };

    const onMessage = (ev) => {
      if (ev.source !== iframe.contentWindow) return;
      const d = ev.data;
      if (!d || typeof d !== 'object' || d.runId !== runId) return;
      if (d.type === 'kw_sandbox_ready') {
        try {
          iframe.contentWindow?.postMessage(
            { type: 'kw_sandbox_exec', runId, code, stdin: stdinStr, timeoutMs: effectiveTimeout },
            '*'
          );
        } catch (err) {
          done({ ok: false, stdout: '', stderr: String(err?.message || err) });
        }
      } else if (d.type === 'kw_sandbox_result') {
        done(d);
      }
    };

    window.addEventListener('message', onMessage);
    timerId = setTimeout(() => {
      done({
        ok: false,
        stdout: '',
        stderr: `沙箱执行超时（超过 ${effectiveTimeout} ms），已强制终止（请检查是否存在死循环）。`,
        duration_ms: effectiveTimeout,
      });
    }, effectiveTimeout + 120);

    const safeRunIdJson = JSON.stringify(runId);
    iframe.srcdoc = `<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' blob:; worker-src blob:; connect-src 'none'; img-src 'none'; style-src 'none'; form-action 'none';">
</head>
<body>
<script>
(function() {
  var EXPECTED_ID = ${safeRunIdJson};
  var finished = false;
  var activeWorker = null;
  var activeBlobUrl = '';
  var innerTimer = 0;

  function teardownWorker() {
    if (innerTimer) { clearTimeout(innerTimer); innerTimer = 0; }
    if (activeWorker) {
      try { activeWorker.terminate(); } catch (e) {}
      activeWorker = null;
    }
    if (activeBlobUrl) {
      try { URL.revokeObjectURL(activeBlobUrl); } catch (e) {}
      activeBlobUrl = '';
    }
  }

  function sendResult(okFlag, stdoutStr, stderrStr, startTs, workerUsed) {
    if (finished) return;
    finished = true;
    teardownWorker();
    try {
      window.parent.postMessage({
        type: 'kw_sandbox_result',
        runId: EXPECTED_ID,
        ok: Boolean(okFlag),
        workerUsed: Boolean(workerUsed),
        stdout: String(stdoutStr || ''),
        stderr: String(stderrStr || ''),
        duration_ms: Math.max(1, Math.round(performance.now() - startTs))
      }, '*');
    } catch (e) {}
  }

  function runFallbackInIframe(codeStr, stdinVal, startTs) {
    var logs = [];
    var errs = [];
    var fmtArg = function(v) {
      if (typeof v === 'string') return v;
      if (v === null || v === undefined || typeof v === 'number' || typeof v === 'boolean') return String(v);
      try { return JSON.stringify(v); } catch (e) { try { return String(v); } catch (e2) { return '[Unserializable]'; } }
    };
    var lines = String(stdinVal || '').replace(/\\r\\n/g, '\\n').split('\\n');
    var cursor = 0;
    var readlineFn = function() { return cursor < lines.length ? lines[cursor++] : ''; };
    var sbConsole = {
      log: function() { logs.push(Array.prototype.slice.call(arguments).map(fmtArg).join(' ')); },
      info: function() { logs.push(Array.prototype.slice.call(arguments).map(fmtArg).join(' ')); },
      warn: function() { logs.push(Array.prototype.slice.call(arguments).map(fmtArg).join(' ')); },
      error: function() { errs.push(Array.prototype.slice.call(arguments).map(fmtArg).join(' ')); }
    };
    var finishFallback = function(okFlag, errText) {
      if (errText) errs.push(String(errText));
      sendResult(Boolean(okFlag) && errs.length === 0, logs.join('\\n'), errs.join('\\n'), startTs, false);
    };
    window.onerror = function(msg, src, line, col, err) {
      finishFallback(false, (err && (err.stack || err.message)) || String(msg || 'Sandbox script error'));
      return true;
    };
    window.addEventListener('error', function(ev) {
      ev.preventDefault();
      var m = (ev && ev.error && (ev.error.stack || ev.error.message)) || (ev && ev.message) || 'Sandbox script error';
      finishFallback(false, m);
    });
    window.__kwBoot = { console: sbConsole, readline: readlineFn, stdin: String(stdinVal || ''), done: finishFallback };
    var sc = document.createElement('script');
    sc.textContent =
      '(function(){\\n' +
      '  "use strict";\\n' +
      '  var __b = window.__kwBoot; delete window.__kwBoot;\\n' +
      '  var __err = "";\\n' +
      '  try {\\n' +
      '    (function(console, readline, input, stdin){\\n' +
      String(codeStr || '') + '\\n' +
      '    })(__b.console, __b.readline, __b.readline, __b.stdin);\\n' +
      '  } catch (err) {\\n' +
      '    __err = String((err && (err.stack || err.message)) || err);\\n' +
      '  } finally {\\n' +
      '    Promise.resolve().then(function(){ setTimeout(function(){ __b.done(__err === "", __err); }, 0); });\\n' +
      '  }\\n' +
      '})();';
    document.body.appendChild(sc);
  }

  var started = false;
  window.addEventListener('message', function(ev) {
    if (ev.source !== window.parent) return;
    var d = ev && ev.data;
    if (!d || d.type !== 'kw_sandbox_exec' || d.runId !== EXPECTED_ID) return;
    if (started) return;
    started = true;
    var startTs = performance.now();
    var codeStr = String(d.code || '');
    var stdinVal = String(d.stdin || '');
    var tLimit = Math.max(500, Number(d.timeoutMs) || 3000);

    if (typeof Worker !== 'function' || typeof Blob !== 'function' || typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') {
      runFallbackInIframe(codeStr, stdinVal, startTs);
      return;
    }

    var workerScript =
      '(function(){\\n' +
      '  "use strict";\\n' +
      '  var logs = [], errs = [], settled = false;\\n' +
      '  function fmt(v){\\n' +
      '    if (typeof v === "string") return v;\\n' +
      '    if (v === null || v === undefined || typeof v === "number" || typeof v === "boolean") return String(v);\\n' +
      '    try { return JSON.stringify(v); } catch (e) { try { return String(v); } catch (e2) { return "[Unserializable]"; } }\\n' +
      '  }\\n' +
      '  function emit(okFlag, errText){\\n' +
      '    if (settled) return; settled = true;\\n' +
      '    if (errText) errs.push(String(errText));\\n' +
      '    self.postMessage({ ok: Boolean(okFlag) && errs.length === 0, stdout: logs.join("\\\\n"), stderr: errs.join("\\\\n") });\\n' +
      '  }\\n' +
      '  self.addEventListener("error", function(ev){\\n' +
      '    ev.preventDefault();\\n' +
      '    emit(false, (ev && ev.error && (ev.error.stack || ev.error.message)) || (ev && ev.message) || "Worker error");\\n' +
      '  });\\n' +
      '  self.addEventListener("unhandledrejection", function(ev){\\n' +
      '    ev.preventDefault();\\n' +
      '    var r = ev && ev.reason;\\n' +
      '    emit(false, (r && (r.stack || r.message)) || String(r || "Unhandled promise rejection"));\\n' +
      '  });\\n' +
      '  var __rawStdin = ' + JSON.stringify(stdinVal) + ';\\n' +
      '  var __lines = __rawStdin.replace(/\\\\r\\\\n/g, "\\\\n").split("\\\\n");\\n' +
      '  var __cursor = 0;\\n' +
      '  var __readline = function(){ return __cursor < __lines.length ? __lines[__cursor++] : ""; };\\n' +
      '  var __console = {\\n' +
      '    log: function(){ logs.push(Array.prototype.slice.call(arguments).map(fmt).join(" ")); },\\n' +
      '    info: function(){ logs.push(Array.prototype.slice.call(arguments).map(fmt).join(" ")); },\\n' +
      '    warn: function(){ logs.push(Array.prototype.slice.call(arguments).map(fmt).join(" ")); },\\n' +
      '    error: function(){ errs.push(Array.prototype.slice.call(arguments).map(fmt).join(" ")); }\\n' +
      '  };\\n' +
      '  var __err = "";\\n' +
      '  try {\\n' +
      '    (function(console, readline, input, stdin){\\n' +
      codeStr + '\\n' +
      '    })(__console, __readline, __readline, __rawStdin);\\n' +
      '  } catch (err) {\\n' +
      '    __err = String((err && (err.stack || err.message)) || err);\\n' +
      '  } finally {\\n' +
      '    Promise.resolve().then(function(){ setTimeout(function(){ emit(__err === "", __err); }, 0); });\\n' +
      '  }\\n' +
      '})();';

    try {
      var blob = new Blob([workerScript], { type: 'application/javascript' });
      activeBlobUrl = URL.createObjectURL(blob);
      activeWorker = new Worker(activeBlobUrl);
      activeWorker.onmessage = function(wev) {
        var wd = wev && wev.data;
        if (!wd) return;
        sendResult(wd.ok, wd.stdout, wd.stderr, startTs, true);
      };
      activeWorker.onerror = function(wev) {
        if (wev && typeof wev.preventDefault === 'function') wev.preventDefault();
        var msg = (wev && wev.message) || 'Sandbox Worker syntax/runtime error';
        sendResult(false, '', msg, startTs, true);
      };
      innerTimer = setTimeout(function() {
        sendResult(false, '', '沙箱 Worker 执行超时（超过 ' + tLimit + ' ms），已强制终止（请检查是否存在死循环）。', startTs, true);
      }, tLimit);
    } catch (spawnErr) {
      teardownWorker();
      runFallbackInIframe(codeStr, stdinVal, startTs);
    }
  });

  try {
    window.parent.postMessage({ type: 'kw_sandbox_ready', runId: EXPECTED_ID }, '*');
  } catch (e) {}
})();
</script>
</body>
</html>`;

    document.body.appendChild(iframe);
  });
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

  const REMOTE_AEAD_SANDBOX_LANGS = new Set(['python', 'javascript', 'typescript', 'sql']);
  const isRemoteSandboxReadyFor = (langId) =>
    Boolean(isRemoteBackend && hasPairedRemoteTerminal() && REMOTE_AEAD_SANDBOX_LANGS.has(String(langId || '').toLowerCase()));

  const formatEnvStatusText = (m) => {
    if (curLang === 'javascript' && isLightweightBrowserJs(curCode) && (!backendConnected || !m.available || isRemoteBackend)) {
      return '浏览器隔离沙箱已就绪 (sandbox iframe)';
    }
    if (isRemoteSandboxReadyFor(curLang)) {
      return '配对远程代码运行环境已就绪 (AES-256-GCM)';
    }
    if (curLang === 'javascript' && (!backendConnected || !m.available || isRemoteBackend)) {
      return '浏览器隔离沙箱已就绪 (sandbox iframe)';
    }
    if (!backendConnected) {
      return isRemoteBackend ? '手机离线可高亮写代码 · 扫码配对后可由电脑代跑 Python、JS、TS 与 SQL' : '本机后台未响应 · 暂仅代码高亮';
    }
    if (isRemoteBackend) {
      return m.available ? `已连电脑 (${m.version || m.label})` : '电脑上还没装这个编译器';
    }
    return m.available ? (m.version || `本机已就绪 ${availableCount} 种语言`) : '本机未检测到此编译器';
  };

  const buildOutputInnerHTML = (res) => {
    if (!res) {
      if (isRemoteSandboxReadyFor(curLang) && !(curLang === 'javascript' && isLightweightBrowserJs(curCode))) {
        return `<div class="vsc-term-empty">已连接电脑隔离代码运行环境（AES-256-GCM），点上方 ▷ 运行代码 即可由已配对电脑安全代跑。</div>`;
      }
      if (curLang === 'javascript' && (!backendConnected || isRemoteBackend)) {
        return `<div class="vsc-term-empty">轻量 JS 隔离沙箱（sandbox iframe）已就绪，点上方 ▷ 运行代码 即可在无宿主凭据权限的独立沙箱内安全试跑。</div>`;
      }
      if (!backendConnected && isRemoteBackend) {
        return `<div class="vsc-term-empty">手机离线也能高亮写代码并请 AI 逐行批改；切成 JavaScript 可在隔离沙箱内直接跑，扫码配对电脑后可远程代跑 Python、JS、TS 与 SQL。</div>`;
      }
      return `<div class="vsc-term-empty">写好代码后点上方 ▷ 运行代码，就能在这里看到安全沙箱运行输出</div>`;
    }
    if (res._running) {
      const targetEnv = isRemoteBackend ? '电脑上的' : '本机';
      const prog = Number.isFinite(Number(res._progress)) ? Number(res._progress) : 0.35;
      return `<div class="vsc-term-status-row">
        ${renderResultRingHTML({ state: 'running', progress: prog, size: 28, label: '运行中' })}
        <span class="vsc-term-empty is-running" style="padding:0">正在调用${targetEnv} ${esc(getLangMeta(curLang).label)} 编译并执行…</span>
      </div>`;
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
    const ringState = ok
      ? 'ok'
      : res.stage === 'compile' || res.stage === 'syntax'
        ? 'ce'
        : res.stage === 'runtime_missing'
          ? 'blocked'
          : 'bad';

    return `
      <div class="vsc-term-status-row">
        ${renderResultRingHTML({ state: ringState, progress: 1, size: 28, label: title })}
        <span class="vsc-status-pill ${ok ? 'is-ok' : 'is-err'}">${esc(title)}</span>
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

  const initIoMode = (window.innerWidth || 1280) <= 860 ? 'stdout' : 'split';
  const initIoIdx = initIoMode === 'stdout' ? 2 : 0;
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
          <div class="kw-glide-seg" data-vsc-io-seg style="--glide-count:3;--glide-idx:${initIoIdx}">
            <span class="kw-glide-pill" aria-hidden="true"></span>
            <button type="button" class="${initIoMode === 'split' ? 'is-on' : ''}" data-io-mode-btn="split" data-gidx="0">上下分块</button>
            <button type="button" class="${initIoMode === 'stdin' ? 'is-on' : ''}" data-io-mode-btn="stdin" data-gidx="1">标准输入</button>
            <button type="button" class="${initIoMode === 'stdout' ? 'is-on' : ''}" data-io-mode-btn="stdout" data-gidx="2">运行输出</button>
          </div>
        </div>

        <div class="vsc-io-viewport" data-vsc-io-vp data-io-mode="${initIoMode}" style="--vsc-col-ratio:0.45">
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
    const localJsReady = curLang === 'javascript';
    const remoteReady = isRemoteSandboxReadyFor(curLang);
    langLbl.textContent = m.label;
    langBtn.classList.toggle('is-ready', Boolean((backendConnected && m.available) || localJsReady || remoteReady));
    langBtn.classList.toggle('is-missing', !((backendConnected && m.available) || localJsReady || remoteReady));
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
      const cardRect = hostEl.querySelector('.vsc-ide-card')?.getBoundingClientRect();
      const dynMaxH = cardRect && cardRect.height > 220 ? Math.min(520, Math.max(140, Math.round(cardRect.height - 136))) : 420;
      try { splitBar.setPointerCapture?.(e.pointerId); } catch {}
      const onMove = (ev) => {
        const nextH = Math.max(92, Math.min(dynMaxH, Math.round(startH + (ev.clientY - startY))));
        editorSurface.style.height = `${nextH}px`;
        editorSurface.style.minHeight = `${nextH}px`;
        editorSurface.style.flex = '0 0 auto';
        syncScroll();
      };
      const onUp = (ev) => {
        try { if (ev?.pointerId != null) splitBar.releasePointerCapture?.(ev.pointerId); } catch {}
        splitBar.removeEventListener('pointermove', onMove);
        splitBar.removeEventListener('pointerup', onUp);
        splitBar.removeEventListener('pointercancel', onUp);
        splitBar.removeEventListener('lostpointercapture', onUp);
      };
      splitBar.addEventListener('pointermove', onMove);
      splitBar.addEventListener('pointerup', onUp);
      splitBar.addEventListener('pointercancel', onUp);
      splitBar.addEventListener('lostpointercapture', onUp);
    });
  }

  // 多宫格滑轨切换（双栏对照 / 标准输入 / 运行输出）+ 双栏横向比例拖拽 + 单栏手势左右滑动切换
  const ioSeg = hostEl.querySelector('[data-vsc-io-seg]');
  const ioVp = hostEl.querySelector('[data-vsc-io-vp]');
  const colSplit = hostEl.querySelector('[data-vsc-col-split]');
  let curIoMode = initIoMode;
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
      if (!isReducedMotion() && typeof ideCard.animate === 'function') {
        ideCard.animate(
          [
            { opacity: 0.45, transform: 'scale(0.96) translate3d(0, 10px, 0)' },
            { opacity: 1, transform: 'scale(1) translate3d(0, 0, 0)' },
          ],
          { duration: scaledMs(220), easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
      }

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
      if (!backendConnected) {
        if (isRemoteSandboxReadyFor(r.id)) return '沙箱可代跑';
        return isRemoteBackend ? (r.id === 'javascript' ? '手机可跑' : '仅桌面端') : '服务未连';
      }
      if (isRemoteBackend) return isRemoteSandboxReadyFor(r.id) ? '沙箱可代跑' : r.available ? '电脑能跑' : '电脑未装';
      return r.available ? '本机已就绪' : '未安装';
    };
    const subFor = (r) => {
      if (isMob) return '';
      if (!backendConnected) {
        if (isRemoteSandboxReadyFor(r.id)) return '已通过 AES-256-GCM 配对，可由电脑隔离环境代跑';
        return isRemoteBackend ? '手机离线可高亮写代码；远程代跑仅开放 Python、JS、TS 与 SQL' : '本机后台服务启动后即可直接编译运行';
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
    const isCurrentlyHidden = newDrawer.style.display === 'none' || getComputedStyle(newDrawer).display === 'none';
    const show = forceOpen !== undefined ? forceOpen : isCurrentlyHidden;
    animatePanelToggle(newDrawer, show);
    if (show) requestAnimationFrame(() => newInp?.focus());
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

  const runCode = async () => {
    const code = (ta.value || '').trim();
    if (!code) {
      toast('请先在编辑器中输入代码', '△');
      return;
    }
    if (curIoMode === 'stdin' || ((window.innerWidth || 1280) <= 860 && !isFloating && (ideCard?.getBoundingClientRect().height || 600) < 520)) {
      setIoMode('stdout');
    }
    const stdinVal = stdinBox?.value || '';
    const canUseRemoteAeadSandbox = isRemoteSandboxReadyFor(curLang);
    const preferRemoteNodeJs = curLang === 'javascript' && canUseRemoteAeadSandbox && !isLightweightBrowserJs(code);
    const canUseIsolatedJs =
      curLang === 'javascript' &&
      !preferRemoteNodeJs &&
      (isMobileUnconfigured() || !backendConnected || !getLangMeta('javascript').available || isLightweightBrowserJs(code));

    if (canUseIsolatedJs) {
      if (runBtn) {
        runBtn.disabled = true;
        runBtn.textContent = '沙箱运行中…';
      }
      outBox.innerHTML = buildOutputInnerHTML({ _running: true });
      try {
        lastResult = await runSandboxedJsInIframe(code, stdinVal);
        outBox.innerHTML = buildOutputInnerHTML(lastResult);
        requestAnimationFrame(() => outBox?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }));
        onRunComplete?.(lastResult);
      } finally {
        if (runBtn) {
          runBtn.disabled = false;
          runBtn.textContent = '▷ 运行代码';
        }
      }
      return;
    }

    if (canUseRemoteAeadSandbox) {
      if (runBtn) {
        runBtn.disabled = true;
        runBtn.textContent = '远程隔离环境运行中…';
      }
      outBox.innerHTML = buildOutputInnerHTML({ _running: true });
      try {
        const res = await runRemoteSandboxedCodeCheck({
          language: curLang,
          code,
          stdin: stdinVal,
        });
        lastResult = res;
        outBox.innerHTML = buildOutputInnerHTML(res);
        requestAnimationFrame(() => outBox?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }));
        onRunComplete?.(res);
      } catch (e) {
        lastResult = {
          ok: false,
          stage: 'error',
          language: curLang,
          stdout: '',
          stderr: e?.message || '配对远程代码运行请求被拒绝或未连通',
          duration_ms: 0,
        };
        outBox.innerHTML = buildOutputInnerHTML(lastResult);
      } finally {
        if (runBtn) {
          runBtn.disabled = false;
          runBtn.textContent = '▷ 运行代码';
        }
      }
      return;
    }

    if (!backendConnected && isRemoteBackend && !isMobileUnconfigured()) {
      const freshReport = await fetchDetectedRuntimes(true).catch(() => null);
      if (freshReport && freshReport.connected) {
        backendConnected = true;
        runtimes = freshReport.runtimes || runtimes;
        availableCount = freshReport.available_count ?? availableCount;
      }
    }

    if (isMobileUnconfigured() || (!backendConnected && isRemoteBackend)) {
      lastResult = {
        ok: false,
        stage: 'runtime_missing',
        language: curLang,
        stdout: '',
        stderr:
          '当前未连接电脑端编译环境：复杂语言请先在“设置 → 连接电脑与同步”配对连回电脑安全代跑，或点击上方“请 AI 逐行批改”“请 AI 审阅辅导”由助手逐行分析纠错；切换为 JavaScript 可直接在隔离沙箱内实跑。',
        duration_ms: 0,
      };
      outBox.innerHTML = buildOutputInnerHTML(lastResult);
      toast('复杂语言请回连电脑代跑或点 AI 批改；轻量 JS 可直接隔离沙箱运行', '△');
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
        stdin: stdinVal,
      });
      lastResult = res;
      outBox.innerHTML = buildOutputInnerHTML(res);
      requestAnimationFrame(() => outBox?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }));
      onRunComplete?.(res);
    } catch (e) {
      if (curLang === 'javascript') {
        lastResult = await runSandboxedJsInIframe(code, stdinVal);
        outBox.innerHTML = buildOutputInnerHTML(lastResult);
        onRunComplete?.(lastResult);
      } else {
        lastResult = { ok: false, stage: 'error', language: curLang, stdout: '', stderr: e?.message || '沙箱请求失败', duration_ms: 0 };
        outBox.innerHTML = buildOutputInnerHTML(lastResult);
      }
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
