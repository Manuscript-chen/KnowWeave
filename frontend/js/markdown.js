/* 公式保护级 Markdown + KaTeX + 代码高亮 + 安全数学函数绘图器 + 互动教学组件渲染引擎 */
import { marked } from '../vendor/marked.esm.js';
import DOMPurify from '../vendor/purify.es.mjs';
import hljs from '../vendor/hljs/core.js';
import python from '../vendor/hljs/languages/python.js';
import javascript from '../vendor/hljs/languages/javascript.js';
import typescript from '../vendor/hljs/languages/typescript.js';
import cpp from '../vendor/hljs/languages/cpp.js';
import cLang from '../vendor/hljs/languages/c.js';
import java from '../vendor/hljs/languages/java.js';
import go from '../vendor/hljs/languages/go.js';
import jsonLang from '../vendor/hljs/languages/json.js';
import bash from '../vendor/hljs/languages/bash.js';
import sql from '../vendor/hljs/languages/sql.js';
import rust from '../vendor/hljs/languages/rust.js';
import latex from '../vendor/hljs/languages/latex.js';
import { esc, toast, openModal, safeHttpUrl } from './ui.js?v=84';
import { apiUrl } from './api.js?v=84';
import { ICONS } from './icons.js?v=84';
import { mountVSCodeIDE } from './code_ide.js?v=84';

[
 ['python', python], ['py', python],
 ['javascript', javascript], ['js', javascript],
 ['typescript', typescript], ['ts', typescript],
 ['cpp', cpp], ['c++', cpp], ['c', cLang],
 ['java', java], ['cs', java], ['csharp', java],
 ['go', go], ['golang', go],
 ['json', jsonLang], ['bash', bash], ['sh', bash], ['powershell', bash], ['ps1', bash],
 ['sql', sql], ['rust', rust], ['tex', latex], ['latex', latex],
].forEach(([name, def]) => hljs.registerLanguage(name, def));

marked.setOptions({ gfm: true, breaks: true });
marked.use({
 tokenizer: {
  // 禁用 4 空格缩进自动变代码块，防止模型缩进普通正文或公式时被误渲染为横向超格 pre 代码框
  code() {
   return false;
  },
 },
});

function isAccidentalProseFence(lang, body) {
 const l = (lang || '').trim().toLowerCase();
 if (l === 'markdown' || l === 'md') return true;
 if (l !== '') return false;
 const t = String(body || '').trim();
 if (!t) return false;
 if (/@@KWSLOT(?:_[0-9a-z]+_)?\d+X?@@/i.test(t)) return true;
 const hasMdOrMath =
  /(?:^|\n)\s*#{1,6}\s+\S/.test(t) ||
  /\*\*[^*\n]{2,}\*\*/.test(t) ||
  /(?:^|\n)\s*\|.+\|.+\|/.test(t) ||
  /\$[^$\n]+\$/.test(t) ||
  /\\(?:text|frac|int|sum|sim|cdot|sqrt|alpha|beta|pi|theta|le|ge|neq|to|infty)\b/.test(t);
 const hasStrongCode =
  /(?:^|\n)\s*(?:#include\b|using\s+namespace\b|int\s+main\s*\(|def\s+\w+\s*\(|class\s+\w+[:\s{]|function\s+\w+\s*\(|const\s+\w+\s*=|let\s+\w+\s*=|SELECT\s+.+\s+FROM\b|CREATE\s+TABLE\b|INSERT\s+INTO\b)/i.test(
   t
  );
 if (hasMdOrMath && !hasStrongCode) return true;
 if (!hasStrongCode && /[，。；？！]/.test(t) && (/(?:^|\n)\s*[-*]\s+\S/.test(t) || /(?:^|\n)\s*\d+\.\s+\S/.test(t))) {
  return true;
 }
 return false;
}

/* ==================== 安全递归下降数学表达式求值器（无 eval，支持 sum(k,a,b,expr)） ==================== */
const FUNCS = {
 sin: Math.sin, cos: Math.cos, tan: Math.tan,
 asin: Math.asin, acos: Math.acos, atan: Math.atan,
 sinh: Math.sinh, cosh: Math.cosh, tanh: Math.tanh,
 exp: Math.exp, log: Math.log, ln: Math.log, log2: Math.log2, log10: Math.log10,
 sqrt: Math.sqrt, abs: Math.abs, floor: Math.floor, ceil: Math.ceil, round: Math.round, sign: Math.sign,
};

function tokenizeMath(src) {
 const rawTokens = [];
 let i = 0;
 while (i < src.length) {
  const ch = src[i];
  if (/\s/.test(ch)) { i++; continue; }
  if (/[0-9.]/.test(ch)) {
   let j = i;
   while (j < src.length && /[0-9.eE+-]/.test(src[j])) {
    if ((src[j] === '+' || src[j] === '-') && src[j - 1] !== 'e' && src[j - 1] !== 'E') break;
    j++;
   }
   const num = parseFloat(src.slice(i, j));
   if (Number.isNaN(num)) throw new SyntaxError(`无效数字: ${src.slice(i, j)}`);
   rawTokens.push({ t: 'num', v: num });
   i = j;
   continue;
  }
  if (/[a-zA-Z_]/.test(ch)) {
   let j = i;
   while (j < src.length && /[a-zA-Z0-9_]/.test(src[j])) j++;
   rawTokens.push({ t: 'id', v: src.slice(i, j) });
   i = j;
   continue;
  }
  if (src.slice(i, i + 2) === '**') { rawTokens.push({ t: 'op', v: '^' }); i += 2; continue; }
  if ('+-*/^(),'.includes(ch)) { rawTokens.push({ t: 'op', v: ch }); i++; continue; }
  throw new SyntaxError(`不支持的字符: ${ch}`);
 }
 // 插入隐式乘法（如 2x、3sin(x)、2(x+1)、(x+1)(x-1)、pi x）
 const tokens = [];
 for (let k = 0; k < rawTokens.length; k++) {
  const cur = rawTokens[k];
  const prev = tokens[tokens.length - 1];
  if (prev) {
   const prevIsVal = prev.t === 'num' || prev.v === ')' || (prev.t === 'id' && cur.v !== '(');
   const curStartsVal = cur.t === 'id' || cur.t === 'num' || cur.v === '(';
   if (prevIsVal && curStartsVal) {
    tokens.push({ t: 'op', v: '*' });
   }
  }
  tokens.push(cur);
 }
 return tokens;
}

export function compileMathExpr(exprStr, { strict = false } = {}) {
 let toks;
 try {
  toks = tokenizeMath(exprStr || '0');
 } catch (err) {
  if (strict) throw err;
  const fallback = () => NaN;
  fallback._error = err.message || '表达式语法错误';
  return fallback;
 }
 let pos = 0;
 const peek = () => toks[pos];
 const eat = (v) => {
  if (toks[pos] && (v === undefined || toks[pos].v === v)) return toks[pos++];
  return null;
 };

 function parseExpr() {
  let left = parseTerm();
  while (peek() && (peek().v === '+' || peek().v === '-')) {
   const op = eat().v;
   const right = parseTerm();
   const l = left, r = right;
   left = op === '+' ? (env) => l(env) + r(env) : (env) => l(env) - r(env);
  }
  return left;
 }
 function parseTerm() {
  let left = parsePow();
  while (peek() && (peek().v === '*' || peek().v === '/')) {
   const op = eat().v;
   const right = parsePow();
   const l = left, r = right;
   left = op === '*' ? (env) => l(env) * r(env) : (env) => l(env) / r(env);
  }
  return left;
 }
 function parsePow() {
  const base = parseUnary();
  if (peek() && peek().v === '^') {
   eat('^');
   const exp = parsePow();
   return (env) => Math.pow(base(env), exp(env));
  }
  return base;
 }
 function parseUnary() {
  if (eat('+')) return parseUnary();
  if (eat('-')) {
   const u = parseUnary();
   return (env) => -u(env);
  }
  return parseAtom();
 }
 function parseAtom() {
  const tk = peek();
  if (!tk) throw new SyntaxError('表达式不完整');
  if (tk.t === 'num') { eat(); return () => tk.v; }
  if (tk.v === '(') {
   eat('(');
   const inner = parseExpr();
   if (!eat(')')) throw new SyntaxError('缺少右括号 ")"');
   return inner;
  }
  if (tk.t === 'id') {
   eat();
   const name = tk.v;
   if (eat('(')) {
    if (name === 'sum') {
     const iterTok = eat();
     const iterVar = iterTok ? iterTok.v : 'k';
     eat(',');
     const aFn = parseExpr();
     eat(',');
     const bFn = parseExpr();
     eat(',');
     const bodyFn = parseExpr();
     if (!eat(')')) throw new SyntaxError('sum(...) 缺少右括号');
     return (env) => {
      const a = Math.round(aFn(env));
      const b = Math.min(a + 200, Math.round(bFn(env)));
      let acc = 0;
      const local = { ...env };
      for (let k = a; k <= b; k++) {
       local[iterVar] = k;
       acc += bodyFn(local);
      }
      return acc;
     };
    }
    const args = [];
    if (!peek() || peek().v !== ')') {
     args.push(parseExpr());
     while (eat(',')) args.push(parseExpr());
    }
    if (!eat(')')) throw new SyntaxError(`函数 ${name}(...) 缺少右括号`);
    if (name === 'pow' && args.length >= 2) return (env) => Math.pow(args[0](env), args[1](env));
    const fn = FUNCS[name.toLowerCase()];
    if (fn) return (env) => fn(args[0] ? args[0](env) : 0);
    throw new SyntaxError(`未知数学函数: ${name}`);
   }
   if (name === 'PI' || name === 'pi') return () => Math.PI;
   if (name === 'E' || name === 'e') return () => Math.E;
   return (env) => (env[name] !== undefined ? env[name] : 0);
  }
  throw new SyntaxError(`意外符号: ${tk.v}`);
 }

 try {
  const fn = parseExpr();
  if (pos < toks.length) {
   throw new SyntaxError(`多余符号: ${toks[pos].v}`);
  }
  return fn;
 } catch (err) {
  if (strict) throw err;
  const fallback = () => NaN;
  fallback._error = err?.message || '表达式语法错误';
  return fallback;
 }
}

/* ==================== 代码块语言习惯空行排版（保留原有空行，不破坏 LaTeX） ==================== */
export function formatCodeBlankLines(rawCode, lang = '') {
 const normalized = String(rawCode || '').replace(/\r\n/g, '\n').replace(/\n+$/, '');
 if (!normalized) return '';
 const lines = normalized.split('\n');
 const l = (lang || '').trim().toLowerCase();
 const isPy = l === 'py' || l === 'python';
 const isCpp = ['c', 'cpp', 'c++', 'cc', 'cxx', 'h', 'hpp'].includes(l);
 const isSql = l === 'sql';
 const isJs = ['js', 'javascript', 'ts', 'typescript', 'rust', 'rs'].includes(l);

 const out = [];
 const pushBlankIfNeeded = () => {
  if (out.length && out[out.length - 1].trim() !== '') {
   out.push('');
  }
 };

 let inHeaderBlock = false;
 for (let i = 0; i < lines.length; i++) {
  const line = lines[i];
  const trim = line.trim();
  const prev = out.length ? out[out.length - 1] : '';
  const prevTrim = prev.trim();

  if (trim === '') {
   // 保留用户或模型原有空行（不压掉）
   out.push('');
   inHeaderBlock = false;
   continue;
  }

  if (isPy) {
   const isImp = /^(?:import\s+|from\s+\S+\s+import\s+)/.test(trim);
   if (isImp) {
    inHeaderBlock = true;
   } else if (inHeaderBlock && !trim.startsWith('#')) {
    pushBlankIfNeeded();
    inHeaderBlock = false;
   }
   const isTopDef = /^(?:def|async\s+def|class)\s+/.test(line) || /^if\s+__name__\s*==/.test(line);
   const isMethodDef = /^[ \t]+(?:def|async\s+def)\s+/.test(line);
   const isTopDeco = /^@\w+/.test(line);
   if (isTopDef && prevTrim !== '' && !prevTrim.startsWith('@') && !prevTrim.startsWith('#')) {
    pushBlankIfNeeded();
   } else if (isTopDeco && prevTrim !== '' && !prevTrim.startsWith('@') && !prevTrim.startsWith('#')) {
    pushBlankIfNeeded();
   } else if (isMethodDef && prevTrim !== '' && !prevTrim.startsWith('@') && !prevTrim.startsWith('#') && !/^class\s+/.test(prevTrim)) {
    pushBlankIfNeeded();
   }
  } else if (isCpp) {
   const isPrep = /^#(?:include|define|pragma)\b/.test(trim) || /^using\s+namespace\b/.test(trim);
   if (isPrep) {
    inHeaderBlock = true;
   } else if (inHeaderBlock && !trim.startsWith('//') && !trim.startsWith('/*')) {
    pushBlankIfNeeded();
    inHeaderBlock = false;
   }
   if (
    prev === '}' &&
    !/^[}\])]/.test(trim) &&
    !/^(?:else|catch|while|#endif|#else|#elif)\b/.test(trim)
   ) {
    pushBlankIfNeeded();
   } else if (
    /^(?:template\s*<|class\s+\w|struct\s+\w|namespace\s+\w|(?:inline\s+|static\s+|virtual\s+|constexpr\s+|explicit\s+)?(?:void|int|char|bool|float|double|long|short|unsigned|signed|size_t|uint\d+_t|int\d+_t|auto|std::\S+)\s+[A-Za-z_]\w*\s*\()/.test(line) &&
    prevTrim !== '' &&
    !prevTrim.startsWith('//') &&
    !prevTrim.startsWith('/*') &&
    !prevTrim.startsWith('template') &&
    !prevTrim.endsWith('{') &&
    !prevTrim.endsWith(':')
   ) {
    pushBlankIfNeeded();
   }
  } else if (isSql) {
   if (prevTrim.endsWith(';') && !trim.startsWith('--')) {
    pushBlankIfNeeded();
   } else if (
    /^(?:SELECT|WITH|CREATE|INSERT|UPDATE|DELETE|ALTER|DROP)\b/i.test(trim) &&
    prevTrim !== '' &&
    !prevTrim.startsWith('--') &&
    !prevTrim.endsWith('(') &&
    !prevTrim.endsWith(',') &&
    !/^(?:AS|UNION|INTERSECT|EXCEPT)\b/i.test(prevTrim)
   ) {
    pushBlankIfNeeded();
   }
  } else if (isJs) {
   const isImp = /^(?:import\s+|use\s+)/.test(trim);
   if (isImp) {
    inHeaderBlock = true;
   } else if (inHeaderBlock && !trim.startsWith('//')) {
    pushBlankIfNeeded();
    inHeaderBlock = false;
   }
   if (prev === '}' && !/^(?:else|catch|finally|[}\])])/.test(trim)) {
    pushBlankIfNeeded();
   }
  }

  out.push(line);
 }
 return out.join('\n');
}

/* ==================== KaTeX 渲染与保护（含化学式 \ce{}、裸环境、残缺括号自愈 + 可读 Unicode 降级） ==================== */
function extractBalancedGroup(str, openIdx, openCh = '{', closeCh = '}') {
 if (!str || str[openIdx] !== openCh) return null;
 let depth = 0;
 for (let i = openIdx; i < str.length; i++) {
  const ch = str[i];
  if (ch === '\\') { i++; continue; }
  if (ch === openCh) depth++;
  else if (ch === closeCh) {
   depth--;
   if (depth === 0) {
    return { content: str.slice(openIdx + 1, i), endIdx: i };
   }
  }
 }
 return null;
}

function convertCeToTeX(ceExpr) {
 const src = String(ceExpr || '').trim();
 if (!src) return '';
 let out = '';
 let i = 0;
 let inFormula = false;

 const readBracketLabel = () => {
  if (src[i] !== '[') return null;
  const grp = extractBalancedGroup(src, i, '[', ']');
  if (!grp) return null;
  i = grp.endIdx + 1;
  const lbl = grp.content.trim();
  if (!lbl) return '';
  if (lbl.startsWith('\\') || /[=<>^_]/.test(lbl)) return lbl;
  return convertCeToTeX(lbl);
 };

 const emitArrow = (baseCmd, xCmd) => {
  const above = readBracketLabel();
  const below = above !== null ? readBracketLabel() : null;
  inFormula = false;
  if (above !== null) {
   const top = above || '';
   const bot = below || '';
   if (xCmd) {
    out += bot ? ` ${xCmd}[${bot}]{${top}} ` : ` ${xCmd}{${top}} `;
   } else if (bot) {
    out += ` \\overset{${top}}{\\underset{${bot}}{${baseCmd}}} `;
   } else {
    out += ` \\overset{${top}}{${baseCmd}} `;
   }
  } else {
   out += ` ${baseCmd} `;
  }
 };

 while (i < src.length) {
  const ch = src[i];
  if (/\s/.test(ch)) {
   while (i < src.length && /\s/.test(src[i])) i++;
   inFormula = false;
   if (out && !out.endsWith(' ')) out += ' ';
   continue;
  }

  // 1) 反应箭头：<=> / <-> / -> / <-
  if (src.startsWith('<=>', i)) {
   i += 3;
   emitArrow('\\rightleftharpoons', null);
   continue;
  }
  if (src.startsWith('<->', i)) {
   i += 3;
   emitArrow('\\leftrightarrow', '\\xleftrightarrow');
   continue;
  }
  if (src.startsWith('->', i)) {
   i += 2;
   emitArrow('\\rightarrow', '\\xrightarrow');
   continue;
  }
  if (src.startsWith('<-', i)) {
   i += 2;
   emitArrow('\\leftarrow', '\\xleftarrow');
   continue;
  }

  // 2) 沉淀 v 与气体 ^（独立标记）
  if ((ch === 'v' || ch === '^') && !inFormula) {
   const nextCh = src[i + 1] || '';
   const isStandalone = !nextCh || /[\s,;.)}\]]/.test(nextCh);
   if (isStandalone && out.trim()) {
    out += ch === 'v' ? '\\downarrow ' : '\\uparrow ';
    i++;
    continue;
   }
  }

  // 3) 水合结晶点 . 或 *
  if (ch === '.' || ch === '*') {
   out += '\\cdot ';
   inFormula = false;
   i++;
   continue;
  }

  // 4) 显式 TeX 命令（如 \Delta、\text{...}）
  if (ch === '\\') {
   let j = i + 1;
   while (j < src.length && /[A-Za-z]/.test(src[j])) j++;
   let cmd = src.slice(i, j);
   if (j === i + 1 && j < src.length) {
    cmd = src.slice(i, i + 2);
    j = i + 2;
   }
   i = j;
   if (src[i] === '{') {
    const grp = extractBalancedGroup(src, i, '{', '}');
    if (grp) {
     cmd += `{${grp.content}}`;
     i = grp.endIdx + 1;
    }
   }
   out += cmd;
   continue;
  }

  // 5) 显式上标 / 下标（如 Fe^{2+}、OH^-、^{14}_{6}C）
  if (ch === '^' || ch === '_') {
   i++;
   if (src[i] === '{') {
    const grp = extractBalancedGroup(src, i, '{', '}');
    if (grp) {
     out += `${ch}{${grp.content}}`;
     i = grp.endIdx + 1;
     continue;
    }
   }
   const m = src.slice(i).match(/^(?:\d*[+-]|[+-]|\d+|[A-Za-z])/);
   if (m) {
    out += `${ch}{${m[0]}}`;
    i += m[0].length;
    continue;
   }
   out += ch;
   continue;
  }

  // 6) 物态标注 (aq) / (g) / (s) / (l)
  const stateMatch = src.slice(i).match(/^\((aq|g|s|l)\)(?=$|[\s,;.)}\]+])/);
  if (stateMatch) {
   out += `\\,\\mathrm{(${stateMatch[1]})}`;
   inFormula = false;
   i += stateMatch[0].length;
   continue;
  }

  // 7) 反应加号 vs 尾随离子电荷（如 H+ / OH- / CH3COO-）
  if (ch === '+' || ch === '-') {
   const nextCh = src[i + 1] || '';
   if (inFormula && (!nextCh || /[\s,;.)}\]]/.test(nextCh))) {
    out += `^{${ch}}`;
    inFormula = false;
    i++;
    continue;
   }
   out += ` ${ch} `;
   inFormula = false;
   i++;
   continue;
  }

  // 8) 化学计量数（分子前数字或分数 1/2）vs 分子内下标数字
  if (/[0-9]/.test(ch)) {
   if (!inFormula) {
    const fracMatch = src.slice(i).match(/^(\d+)\/(\d+)/);
    if (fracMatch) {
     out += `\\frac{${fracMatch[1]}}{${fracMatch[2]}}`;
     i += fracMatch[0].length;
     if (i < src.length && /[A-Za-z(\[]/.test(src[i])) out += '\\,';
     continue;
    }
    let j = i;
    while (j < src.length && /[0-9]/.test(src[j])) j++;
    out += src.slice(i, j);
    i = j;
    if (i < src.length && /[A-Za-z(\[]/.test(src[i])) out += '\\,';
    continue;
   }
   let j = i;
   while (j < src.length && /[0-9]/.test(src[j])) j++;
   out += `_{${src.slice(i, j)}}`;
   i = j;
   continue;
  }

  // 9) 元素符号 / 字母
  if (/[A-Za-z]/.test(ch)) {
   let j = i;
   while (j < src.length && /[A-Za-z]/.test(src[j])) j++;
   out += `\\mathrm{${src.slice(i, j)}}`;
   inFormula = true;
   i = j;
   continue;
  }

  // 10) 括号与其它符号
  if (ch === '(' || ch === '[') {
   out += ch;
   inFormula = false;
   i++;
   continue;
  }
  if (ch === ')' || ch === ']') {
   out += ch;
   inFormula = true;
   i++;
   continue;
  }
  if (ch === '{') {
   const grp = extractBalancedGroup(src, i, '{', '}');
   if (grp) {
    out += `{${convertCeToTeX(grp.content)}}`;
    i = grp.endIdx + 1;
    continue;
   }
  }
  out += ch;
  i++;
 }
 return out.replace(/\s{2,}/g, ' ').trim();
}

function scanCeMacros(src, onMatch) {
 const text = String(src || '');
 if (!text.includes('\\ce{') && !text.includes('\\ce ')) return text;
 let out = '';
 let i = 0;
 while (i < text.length) {
  const idx = text.indexOf('\\ce', i);
  if (idx < 0) {
   out += text.slice(i);
   break;
  }
  const prevCh = idx > 0 ? text[idx - 1] : '';
  const afterCmd = text[idx + 3] || '';
  if (prevCh === '\\' || /[A-Za-z]/.test(afterCmd)) {
   out += text.slice(i, idx + 3);
   i = idx + 3;
   continue;
  }
  let braceIdx = idx + 3;
  while (braceIdx < text.length && text[braceIdx] === ' ') braceIdx++;
  if (text[braceIdx] === '{') {
   const grp = extractBalancedGroup(text, braceIdx, '{', '}');
   if (grp) {
    out += text.slice(i, idx) + onMatch(grp.content, text.slice(idx, grp.endIdx + 1));
    i = grp.endIdx + 1;
    continue;
   }
  }
  out += text.slice(i, idx + 3);
  i = idx + 3;
 }
 return out;
}

export function expandChemistryMacros(rawTex) {
 return scanCeMacros(rawTex, (content) => convertCeToTeX(content));
}

function replaceBareCeMacros(text, onCe) {
 return scanCeMacros(text, (_content, fullCe) => onCe(fullCe));
}

const _BARE_MATH_ENV_RE =
 /\\begin\{(aligned|align\*?|alignedat\*?|equation\*?|gather\*?|gathered|cases|dcases|rcases|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|matrix|array|CD)\}([\s\S]*?)\\end\{\1\}/g;

const _CURRENCY_START_RE = /^\d[\d,]*(?:\.\d+)?[kKmMbB]?(?=$|[\s,.;:!?，。；：！？、\-–—~到至/()（）\[\]'"”’+])/;
const _SHELL_VAR_AFTER_DOLLAR_RE = /^(?:\{[A-Za-z_][A-Za-z0-9_]*\}|[A-Z_][A-Z0-9_]{1,}(?![a-z]))/;
const _SHELL_VAR_PROSE_INNER_RE = /^[A-Z_][A-Z0-9_]{1,}[\s/:.,;!?，。；：！？、\u4e00-\u9fff()（）]/;
const _PROSE_WORD_RE = /\b(?:and|or|to|from|per|for|off|each|with|plus|minus|approx|between|then|when|where|in|on|at|is|are|was|were)\b/i;

function replaceInlineDollarMath(text, onMath) {
 if (!text || !text.includes('$')) return text;
 let out = '';
 let i = 0;
 const n = text.length;

 while (i < n) {
  const ch = text[i];
  if (ch === '\\' && text[i + 1] === '$') {
   out += '\\$';
   i += 2;
   continue;
  }
  if (ch !== '$') {
   out += ch;
   i++;
   continue;
  }
  // 跳过成对 $$（已由块级公式步骤处理）
  if (text[i + 1] === '$') {
   out += '$$';
   i += 2;
   continue;
  }
  // 跳过明确的花括号 Shell 变量 ${VAR}
  const braceShell = text.slice(i).match(/^\$\{[A-Za-z_][A-Za-z0-9_]*\}/);
  if (braceShell) {
   out += braceShell[0];
   i += braceShell[0].length;
   continue;
  }

  // 在同一行寻找最近的未转义单个闭合 $
  let closeIdx = -1;
  for (let j = i + 1; j < n; j++) {
   const cj = text[j];
   if (cj === '\n' || cj === '\r') break;
   if (cj === '\\' && j + 1 < n) { j++; continue; }
   if (cj === '$') {
    if (text[j + 1] === '$') break;
    closeIdx = j;
    break;
   }
  }

  if (closeIdx > i + 1) {
   const inner = text.slice(i + 1, closeIdx);
   const nextCh = text[closeIdx + 1] || '';
   const afterClose = text.slice(closeIdx + 1);
   const hasSlot = /@@KW(?:SLOT|IM)\d+X@@/.test(inner);
   const startsSpace = /^[ \t]/.test(inner);
   const endsSpace = /[ \t]$/.test(inner);
   // 屏蔽全大写下划线环境变量名（如 JAVA_HOME / ANDROID_HOME / API_KEY）中的下划线，避免误判为 TeX 下标；绝不误伤单字母物理/电路下标如 $V_A, V_B$、$R_1, C_2$
   const innerNoShellIdent = inner.replace(/\b[A-Z]{2,}[A-Z0-9]*(?:_[A-Z0-9]{2,})+\b/g, 'SHELLVAR');
   const hasStrongTeX = /\\[a-zA-Z]+|[_^][{0-9a-zA-Z]/.test(innerNoShellIdent);
   const hasMathOp = /[=<>+\-*/^_\\]/.test(innerNoShellIdent);
   const hasCJK = /[\u3400-\u9fff]/.test(inner);
   const startsCurrency = _CURRENCY_START_RE.test(inner.trimStart());
   const closeFollowedByDigit = /[0-9]/.test(nextCh);
   const closeFollowedByShellVar = _SHELL_VAR_AFTER_DOLLAR_RE.test(afterClose);

   let reject = false;
   if (hasSlot) reject = true;
   // 1) 闭合 $ 紧跟数字（如 $100-$200 / $5 and $10 / $100到$200）或紧跟 Shell 变量（如 $HOME:$PATH / $HOME 和 $PATH）
   if (!reject && (closeFollowedByDigit || closeFollowedByShellVar)) reject = true;
   // 2) 首尾含空白：仅当内部显式含 LaTeX 命令/上下标且不含中文自然语言与货币前缀时放行
   if (!reject && (startsSpace || endsSpace)) {
    if (!hasStrongTeX || hasCJK || startsCurrency) reject = true;
   }
   // 3) 货币金额开头且后续为自然语言/连接符/左括号而非数学式（如 "$100到"、"$5 and "、"$100-"、"200 ("）
   if (!reject && startsCurrency && !hasStrongTeX) {
    if (hasCJK || _PROSE_WORD_RE.test(inner) || /[-–—,+:;/(\[（]$/.test(inner.trim())) reject = true;
   }
   // 4) Shell 环境变量开头且后接路径或自然语言（如 "$HOME 目录下..."、"$JAVA_HOME then "、"$HOME/bin"）
   if (!reject && _SHELL_VAR_PROSE_INNER_RE.test(inner) && !hasStrongTeX && !/[=<>^_]/.test(innerNoShellIdent)) {
    reject = true;
   }
   // 5) 含中文却无任何 TeX/数学运算符号时，视为跨句误配对的普通文本
   if (!reject && hasCJK && !hasMathOp && !hasStrongTeX) {
    reject = true;
   }

   if (!reject) {
    out += onMath(inner);
    i = closeIdx + 1;
    continue;
   }
  }

  out += '$';
  i++;
 }
 return out;
}

function balanceTeXBraces(rawTex) {
 let s = expandChemistryMacros(String(rawTex || '').trim());
 if (!s) return '';
 // 去掉截断末尾孤立的反斜杠或悬挂的 _ / ^
 s = s.replace(/[\\_^]+\s*$/, '').trim();
 let open = 0;
 for (let i = 0; i < s.length; i++) {
  if (s[i] === '\\') { i++; continue; }
  if (s[i] === '{') open++;
  else if (s[i] === '}') open = Math.max(0, open - 1);
 }
 if (open > 0) s += '}'.repeat(Math.min(open, 8));
 return s;
}

function formatMathReadableFallback(rawTex) {
 let s = balanceTeXBraces(rawTex);
 const symMap = [
  [/\\int\b/g, '∫'], [/\\sum\b/g, '∑'], [/\\prod\b/g, '∏'], [/\\infty\b/g, '∞'],
  [/\\pi\b/g, 'π'], [/\\theta\b/g, 'θ'], [/\\alpha\b/g, 'α'], [/\\beta\b/g, 'β'],
  [/\\gamma\b/g, 'γ'], [/\\delta\b/g, 'δ'], [/\\lambda\b/g, 'λ'], [/\\omega\b/g, 'ω'],
  [/\\sigma\b/g, 'σ'], [/\\mu\b/g, 'μ'], [/\\phi\b/g, 'φ'], [/\\Delta\b/g, 'Δ'],
  [/\\le\b|\\leq\b/g, '≤'], [/\\ge\b|\\geq\b/g, '≥'], [/\\neq\b|\\ne\b/g, '≠'],
  [/\\approx\b/g, '≈'], [/\\pm\b/g, '±'], [/\\cdot\b/g, '·'], [/\\times\b/g, '×'],
  [/\\to\b|\\rightarrow\b/g, '→'], [/\\Rightarrow\b/g, '⇒'], [/\\in\b/g, '∈'],
  [/\\forall\b/g, '∀'], [/\\exists\b/g, '∃'], [/\\partial\b/g, '∂'],
  [/\\(?:sin|cos|tan|cot|sec|csc|ln|log|exp|lim|max|min)\b/g, (m) => m.slice(1)],
  [/\\[,;:! ]/g, ' '], [/\\quad\b|\\qquad\b/g, ' '],
 ];
 s = s.replace(/\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}/g, '($1)/($2)');
 s = s.replace(/\\sqrt\s*\{([^{}]+)\}/g, '√($1)');
 s = s.replace(/\\text\s*\{([^{}]+)\}/g, '$1');
 s = s.replace(/\\left|\\right/g, '');
 for (const [re, rep] of symMap) s = s.replace(re, rep);
 s = s.replace(/\{([^{}]+)\}/g, '$1').replace(/\\[a-zA-Z]+/g, '').replace(/\s+/g, ' ').trim();
 return s || String(rawTex || '').trim();
}

function renderTeX(tex, displayMode) {
 const cleaned = balanceTeXBraces(tex);
 if (!cleaned) return '';
 if (window.katex) {
  try {
   const rendered = window.katex.renderToString(cleaned, {
    displayMode,
    throwOnError: true,
    strict: false,
    trust: false,
    output: 'html',
   });
   return rendered;
  } catch {
   try {
    const loose = window.katex.renderToString(cleaned, {
     displayMode,
     throwOnError: false,
     strict: false,
     trust: false,
     output: 'html',
    });
    if (!loose.includes('katex-error')) return loose;
   } catch {}
  }
 }
 return `<span class="kw-math-fallback">${esc(formatMathReadableFallback(cleaned))}</span>`;
}

/**
 * 数学公式安全截断：把 $...$ / $$...$$ / \(...\) 视作不可拆分的整体，绝不在公式中间腰斩；
 * 按视觉宽度估算长度，确保标题里的定积分、欧拉公式等能完整交给 KaTeX 排版。
 */
export function truncateMathSafe(rawText, maxVisualChars = 48) {
 const str = String(rawText || '').replace(/\s+/g, ' ').trim();
 if (!str) return '';
 const mathRe = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\(.+?\\\)|(?<![\\$])\$(?!\s)[^$\n]+?(?<!\s)\$/g;
 let out = '';
 let vis = 0;
 let last = 0;
 let truncated = false;
 let m;
 while ((m = mathRe.exec(str)) !== null) {
  const plain = str.slice(last, m.index);
  if (plain) {
   const rem = maxVisualChars - vis;
   if (rem <= 0) { truncated = true; break; }
   if (plain.length > rem) {
    out += plain.slice(0, rem).trimEnd();
    vis = maxVisualChars;
    truncated = true;
    break;
   }
   out += plain;
   vis += plain.length;
  }
  const tok = m[0];
  const inner = tok.replace(/^\$\$?|^\\\(|^\\\[|\$\$?$|\\\)$|\\\]$/g, '');
  const estVis = Math.min(12, Math.max(2, Math.ceil(inner.replace(/\\[a-zA-Z]+/g, 'x').replace(/[{}^_\\,\s]/g, '').length * 0.9)));
  if (vis > 0 && vis + estVis > maxVisualChars + 6) {
   truncated = true;
   break;
  }
  out += tok;
  vis += estVis;
  last = m.index + tok.length;
 }
 if (!truncated && last < str.length) {
  const tail = str.slice(last);
  const rem = maxVisualChars - vis;
  if (tail.length > rem) {
   // 避免截到孤立未闭合的 $ 开头
   const cut = tail.slice(0, Math.max(0, rem));
   const strayDollar = cut.lastIndexOf('$');
   out += (strayDollar >= 0 ? cut.slice(0, strayDollar) : cut).trimEnd();
   truncated = true;
  } else {
   out += tail;
  }
 }
 return truncated ? `${out.trimEnd()}…` : out.trim();
}

/**
 * 提取文本中的所有深度思考块（<think>/<thinking>/<thought>/<reasoning>/<|thought|>、
 * 孤立闭合标签前缀 `...</think>`、`> **[深度思考]**`，以及极少数代理剥离标签后外泄的显式 CoT 前缀段），
 * 返回 { thoughts: Array<{ text: string, closed: boolean }>, cleanText: string }，
 * 供对话视图把单轮中所有思考与工具调用合并进同一个灰色可折叠收纳容器，绝不漏入正文输出框。
 */
const _COT_EXPLICIT_HEADER_RE = /^(?:Thinking Process|Thought Process|Chain of Thought|Internal Reasoning|Internal Monologue)\s*[:：][ \t]*\r?\n([\s\S]*)$/i;
const _COT_EN_USER_ANALYSIS_RE = /^(?:User(?:'s)?\s+(?:question|query|request|prompt|message)|The user(?:'s)?\s+(?:is asking|asks|wants|provided|sent))\s*[:：]?[\s\S]*$/i;
const _COT_EN_META_CUES_RE = /(?:What they(?:'re| are) asking|Their questions?\s*:|Let(?:'s| me)\s+(?:analyze|break down|check|structure|draft|formulate|answer)|I need to\s+(?:explain|answer|address|check)|Now\s+(?:let's\s+)?(?:write|draft|formulate)\s+(?:the\s+)?(?:response|reply|answer)|^\s*\d+\.\s+(?:Does it|What does|Is |Analyze |Understand ))/im;
const _COT_FINAL_SPLIT_RE = /\r?\n[ \t]*(?:(?:\*\*)?(?:Final Answer|Final Response|Response|正式回答|最终回答|回复如下|给学生的回复)(?:\*\*)?\s*[:：][ \t]*\r?\n?|---+[ \t]*\r?\n(?=[\u4e00-\u9fff]))/i;

export function extractThinkingSegments(rawText) {
 let text = String(rawText || '');
 if (!text) return { thoughts: [], cleanText: '' };
 const thoughts = [];

 // 1) 标准成对或流式未闭合思考标签（兼容 think / thinking / thought / reasoning / internal_thought / <|thought|>）
 text = text.replace(
  /<(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>([\s\S]*?)(?:<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>|$)/gi,
  (full, thinkBody) => {
   const hasClosed = /<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/i.test(full);
   const trimmed = String(thinkBody || '').trim();
   if (trimmed || !hasClosed) {
    thoughts.push({ text: trimmed, closed: hasClosed });
   }
   return '\n';
  }
 );

 // 2) 孤立闭合标签兜底（部分中转网关或跨工具步会丢失起始 <think>，只发出 `...思维链...</think>`）
 text = text.replace(/^([\s\S]*?)<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/i, (_full, orphanBody) => {
  const trimmed = String(orphanBody || '').trim();
  if (trimmed) {
   thoughts.push({ text: trimmed, closed: true });
  }
  return '\n';
 });
 // 清理正文里残留的孤立闭合标签
 text = text.replace(/<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/gi, '\n');

 // 3) Markdown 引用块形式的思考过程（> **[深度思考]**）
 text = text.replace(/(?:^|\n)>\s*(?:\*\*\[?深度思考\]?\*\*|\[深度思考\])[ \t]*\n((?:>.*(?:\n|$)|[ \t]*\n(?=>))*)/g, (_full, quotedLines) => {
  const cleaned = String(quotedLines || '').replace(/^>[ \t]?/gm, '').trim();
  if (cleaned) {
   thoughts.push({ text: cleaned, closed: true });
  }
  return '\n';
 });

 // 4) 剥离流式末尾尚未传完的半截起始标签（如 `<thi` / `<think`），避免输出框闪现残缺标签
 text = text.replace(/<(?:\/)?(?:t|th|thi|thin|think|thinki|thinkin|thinking|tho|thou|though|thought|r|re|rea|reas|reaso|reason|reasoni|reasonin|reasoning|\|t|\|th|\|tho|\|thou|\|though|\|thought)$/i, '');

 let clean = text.replace(/^\s*\n+/, '').trim();

 // 5) 无标签纯文本 CoT 外泄高精度收纳（仅命中明确 `Thinking Process:` 头，或第三人称英文剖析 `User's question: ... What they're asking...`）
 if (clean) {
  const hdrM = clean.match(_COT_EXPLICIT_HEADER_RE);
  if (hdrM) {
   const splitM = _COT_FINAL_SPLIT_RE.exec(hdrM[1]);
   if (splitM) {
    const thPart = hdrM[1].slice(0, splitM.index).trim();
    const ansPart = hdrM[1].slice(splitM.index + splitM[0].length).trim();
    if (thPart) thoughts.push({ text: thPart, closed: true });
    clean = ansPart;
   } else {
    thoughts.push({ text: clean, closed: false });
    clean = '';
   }
  } else if (_COT_EN_USER_ANALYSIS_RE.test(clean) && _COT_EN_META_CUES_RE.test(clean)) {
   const splitM = _COT_FINAL_SPLIT_RE.exec(clean);
   if (splitM) {
    const thPart = clean.slice(0, splitM.index).trim();
    const ansPart = clean.slice(splitM.index + splitM[0].length).trim();
    if (thPart) thoughts.push({ text: thPart, closed: true });
    clean = ansPart;
   } else {
    thoughts.push({ text: clean, closed: false });
    clean = '';
   }
  }
 }

 return {
  thoughts,
  cleanText: clean,
 };
}

function _makeSlotNonce() {
 try {
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
   const buf = new Uint8Array(8);
   crypto.getRandomValues(buf);
   return Array.from(buf, (b) => b.toString(16).padStart(2, '0')).join('');
  }
 } catch {}
 return Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
}

const _DOMPURIFY_OPTS = {
 ADD_ATTR: ['data-kind', 'data-payload', 'data-note-target', 'data-note-anchor', 'data-vault-tag', 'data-heading-text', 'data-cite', 'target', 'align'],
 FORBID_TAGS: ['textarea', 'style', 'title', 'xmp', 'iframe', 'noembed', 'noframes', 'noscript', 'plaintext'],
};
const _RAW_TEXT_REMOVE_SELECTOR = 'style, xmp, noscript, script, noembed, noframes, plaintext, iframe';
const _RCDATA_SKIP_SELECTOR = 'textarea, title, style, script, xmp, iframe, noembed, noframes, noscript, option, plaintext';
const _URL_ATTR_NAMES = new Set(['href', 'src', 'action', 'formaction', 'xlink:href', 'poster', 'cite']);
const _DISALLOWED_SCHEME_RE = /^(?:javascript|vbscript|data):/i;

function _expandSlotsInDomFragment(rootFrag, slots, slotRaw, nonce) {
 const escNonce = nonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
 const tokenRe = new RegExp(`@@KWSLOT_${escNonce}_(\\d+)@@`, 'g');
 const singleTokenRe = new RegExp(`^\\s*@@KWSLOT_${escNonce}_(\\d+)@@\\s*$`);

 for (let pass = 0; pass < 4; pass++) {
  // Defense-in-depth: remove any raw-text element before walking text nodes rather than restoring raw text into it
  rootFrag.querySelectorAll(_RAW_TEXT_REMOVE_SELECTOR).forEach((badEl) => badEl.remove());

  let replacedAny = false;
  const walker = document.createTreeWalker(rootFrag, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  let cur;
  while ((cur = walker.nextNode())) {
   if (cur.nodeValue && cur.nodeValue.includes(`@@KWSLOT_${nonce}_`)) {
    textNodes.push(cur);
   }
  }
  if (!textNodes.length) break;

  for (const tn of textNodes) {
   const val = tn.nodeValue || '';
   const parent = tn.parentNode;
   if (!parent) continue;

   // Never restore raw text into raw-text elements; remove the container completely
   const rawTextAncestor = tn.parentElement && tn.parentElement.closest(_RAW_TEXT_REMOVE_SELECTOR);
   if (rawTextAncestor) {
    rawTextAncestor.remove();
    continue;
   }

   // Never inject HTML elements inside RCDATA containers (prevents <textarea>/<title> mXSS on innerHTML serialization)
   if (tn.parentElement && tn.parentElement.closest(_RCDATA_SKIP_SELECTOR)) {
    tokenRe.lastIndex = 0;
    tn.nodeValue = val.replace(tokenRe, (_, idx) => slotRaw[Number(idx)] ?? '');
    continue;
   }

   // Unwrap <p> when it solely wraps a block-level slot (<div>, <details>, <figure>)
   const singleM = val.match(singleTokenRe);
   if (
    singleM &&
    parent.nodeType === 1 &&
    parent.tagName === 'P' &&
    parent.childNodes.length === 1 &&
    parent.parentNode
   ) {
    const slotHtml = slots[Number(singleM[1])] ?? '';
    if (/^\s*<(?:div|details|figure)\b/i.test(slotHtml)) {
     const slotTpl = document.createElement('template');
     slotTpl.innerHTML = slotHtml;
     parent.parentNode.replaceChild(slotTpl.content, parent);
     replacedAny = true;
     continue;
    }
   }

   tokenRe.lastIndex = 0;
   const frag = document.createDocumentFragment();
   let lastIdx = 0;
   let m;
   while ((m = tokenRe.exec(val)) !== null) {
    if (m.index > lastIdx) {
     frag.appendChild(document.createTextNode(val.slice(lastIdx, m.index)));
    }
    const slotHtml = slots[Number(m[1])] ?? '';
    const slotTpl = document.createElement('template');
    slotTpl.innerHTML = slotHtml;
    frag.appendChild(slotTpl.content);
    lastIdx = m.index + m[0].length;
    replacedAny = true;
   }
   if (lastIdx < val.length) {
    frag.appendChild(document.createTextNode(val.slice(lastIdx)));
   }
   parent.replaceChild(frag, tn);
  }
  if (!replacedAny) break;
 }
 rootFrag.querySelectorAll(_RAW_TEXT_REMOVE_SELECTOR).forEach((badEl) => badEl.remove());

 // Never expand HTML slots inside element attributes; restore inert plain text via DOM setAttribute
 // and strip URL-bearing attributes if restored value smuggles a disallowed scheme (javascript:/vbscript:/data:).
 const elWalker = document.createTreeWalker(rootFrag, NodeFilter.SHOW_ELEMENT);
 let el;
 while ((el = elWalker.nextNode())) {
  if (!el.attributes) continue;
  const attrs = Array.from(el.attributes);
  for (let i = 0; i < attrs.length; i++) {
   const attr = attrs[i];
   if (attr.value && attr.value.includes(`@@KWSLOT_${nonce}_`)) {
    tokenRe.lastIndex = 0;
    const restored = attr.value.replace(tokenRe, (_, idx) => slotRaw[Number(idx)] ?? '');
    const attrNameLower = attr.name.toLowerCase();
    if (_URL_ATTR_NAMES.has(attrNameLower)) {
     const compact = restored.replace(/[\u0000-\u0020]+/g, '');
     if (_DISALLOWED_SCHEME_RE.test(compact)) {
      el.removeAttribute(attr.name);
      continue;
     }
    }
    el.setAttribute(attr.name, restored);
   }
  }
 }
}

export function renderMarkdown(rawText, { sources = [], streaming = false, _insideThink = false } = {}) {
 if (!rawText) return '';
 const slotNonce = _makeSlotNonce();
 const slots = [];
 const slotRaw = [];
 const putSlot = (html, raw = '') => {
  const key = `@@KWSLOT_${slotNonce}_${slots.length}@@`;
  slots.push(html);
  slotRaw.push(raw);
  return key;
 };

 let text = String(rawText);

 // 0. 折叠深度思考过程（兼容 <think>/<thinking>/<thought>/<reasoning>、孤立闭合标签前缀与 > **[深度思考]** 多段引用块）
 if (!_insideThink) {
  text = text.replace(
   /<(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>([\s\S]*?)(?:<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>|$)/gi,
   (full, thinkBody, offset, whole) => {
    const hasClosed = /<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/i.test(full);
    const after = whole.slice(offset + full.length).trim();
    const autoOpen = streaming && (!hasClosed || !after);
    const innerHTML = renderMarkdown(thinkBody.trim(), { sources, _insideThink: true });
    return (
     putSlot(
      `<details class="think-card" ${autoOpen ? 'open' : ''}>
      <summary>${ICONS.think}<span>${autoOpen ? '思考推导中…' : '思考过程（点击展开）'}</span><svg class="think-chev kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></summary>
      <div class="think-body">${innerHTML || '<span class="tiny">思考中…</span>'}</div>
     </details>`
     ) + '\n\n'
    );
   }
  );
  text = text.replace(/^([\s\S]*?)<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/i, (_full, orphanBody) => {
   const innerHTML = renderMarkdown(String(orphanBody || '').trim(), { sources, _insideThink: true });
   if (!innerHTML) return '\n';
   return (
    putSlot(
     `<details class="think-card">
      <summary>${ICONS.think}<span>思考过程（点击展开）</span><svg class="think-chev kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></summary>
      <div class="think-body">${innerHTML}</div>
     </details>`
    ) + '\n\n'
   );
  });

  text = text.replace(/(?:^|\n)>\s*(?:\*\*\[?深度思考\]?\*\*|\[深度思考\])[ \t]*\n((?:>.*(?:\n|$)|[ \t]*\n(?=>))*)/g, (full, quotedLines, offset, whole) => {
   const cleaned = (quotedLines || '').replace(/^>[ \t]?/gm, '').trim();
   const after = whole.slice(offset + full.length).trim();
   const autoOpen = streaming && !after;
   const innerHTML = renderMarkdown(cleaned, { sources, _insideThink: true });
   return (
    '\n' +
    putSlot(
     `<details class="think-card" ${autoOpen ? 'open' : ''}>
      <summary>${ICONS.think}<span>${autoOpen ? '思考推导中…' : '思考过程（点击展开）'}</span><svg class="think-chev kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></summary>
      <div class="think-body">${innerHTML || '<span class="tiny">思考中…</span>'}</div>
     </details>`
    ) +
    '\n\n'
   );
  });
 }

 // 1a. 优先提取单行或同行头部的交互教学块（例如 ```lesson {"title":...}```），防止单行闭合 ``` 把后续正文错位配对进 code 框
 text = text.replace(/```(lesson|quiz|plot|figure|feynman|prereq|logicdag)[ \t]+(\{[\s\S]*?\})[ \t]*```/gi, (_, kindRaw, jsonBody) => {
  const kind = kindRaw.toLowerCase();
  return '\n' + putSlot(`<div class="kw-block" data-kind="${kind}" data-payload="${esc(jsonBody.trim())}"></div>`) + '\n';
 });

 // 1b. 提取标准多行交互教学块（内容不跨越下一个 ```）
 text = text.replace(/```(lesson|quiz|plot|figure|feynman|prereq|mermaid|logicdag|stepboard|whiteboard)[ \t]*\r?\n((?:(?!```)[\s\S])*?)```/gi, (_, kindRaw, body) => {
  const kind = kindRaw.toLowerCase();
  const trimmed = body.trim();
  if (kind === 'mermaid') {
   return '\n' + putSlot(`<div class="kw-block" data-kind="mermaid" data-payload="${esc(trimmed)}"><pre class="mono tiny">${esc(trimmed)}</pre></div>`) + '\n';
  }
  return '\n' + putSlot(`<div class="kw-block" data-kind="${kind}" data-payload="${esc(trimmed)}"></div>`) + '\n';
 });

 // 1c. 兼容未写闭合围栏的单行交互块或历史错位遗留的裸 quiz/lesson/plot/figure/feynman/prereq JSON 行
 text = text.replace(/(?:^|\n)[ \t]*```(lesson|quiz|plot|figure|feynman|prereq)[ \t]+(\{[^\n]+\})[ \t]*(?=\r?\n|$)/gi, (_, kindRaw, jsonBody) => {
  const kind = kindRaw.toLowerCase();
  return '\n' + putSlot(`<div class="kw-block" data-kind="${kind}" data-payload="${esc(jsonBody.trim())}"></div>`) + '\n';
 });
 text = text.replace(
  /(?:^|\n)[ \t]*(lesson|quiz|plot|figure|feynman|prereq)[ \t]*\r?\n[ \t]*(\{[^\n]*"(?:question|functions|main|right|missing|url)"[^\n]*\})[ \t]*(?=\r?\n|$)/gi,
  (_, kindRaw, jsonBody) => {
   const kind = kindRaw.toLowerCase();
   return '\n' + putSlot(`<div class="kw-block" data-kind="${kind}" data-payload="${esc(jsonBody.trim())}"></div>`) + '\n';
  }
 );

 // 1d. 仅匹配行首开启的真实围栏代码块；若模型误用 ``` 或 ```markdown 包裹了普通讲解正文/公式，自动拆封还原为正常 Markdown
 text = text.replace(/^[ \t]{0,3}```([a-zA-Z0-9_+#.-]*)[ \t]*\r?\n([\s\S]*?)^[ \t]{0,3}```[ \t]*$/gm, (_, langRaw, body) => {
  const lang = (langRaw || '').trim().toLowerCase();
  const trimmed = body.trim();
  if (['lesson', 'quiz', 'plot', 'figure', 'feynman', 'prereq', 'logicdag', 'stepboard', 'whiteboard'].includes(lang)) {
   return '\n' + putSlot(`<div class="kw-block" data-kind="${lang}" data-payload="${esc(trimmed)}"></div>`) + '\n';
  }
  if (lang === 'svg' && /<svg[\s>]/i.test(trimmed)) {
   return '\n' + putSlot(`<div class="kw-block" data-kind="stepboard" data-payload="${esc(trimmed)}"></div>`) + '\n';
  }
  if (lang === 'mermaid') {
   return '\n' + putSlot(`<div class="kw-block" data-kind="mermaid" data-payload="${esc(trimmed)}"><pre class="mono tiny">${esc(trimmed)}</pre></div>`) + '\n';
  }
  if (isAccidentalProseFence(lang, body)) {
   return `\n${body}\n`;
  }
  const formattedCode = formatCodeBlankLines(body, lang);
  let highlighted = esc(formattedCode);
  if (lang && hljs.getLanguage(lang)) {
   try { highlighted = hljs.highlight(formattedCode, { language: lang }).value; } catch {}
  }
  return putSlot(
   `<div class="code-wrap"><div class="code-head"><span>${esc(lang || 'code')}</span><button type="button" class="btn sm ghost copy-code-btn" title="复制这段代码">复制代码</button></div><pre><code class="hljs">${highlighted}</code></pre></div>`
  );
 });

 // 清理外层破损围栏残留的孤立 ``` 行；流式生成末尾尚未闭合的组件或真实代码块做平滑过渡显示
 if (streaming) {
  text = text.replace(/^[ \t]{0,3}```(stepboard|whiteboard)\b[\s\S]*$/im, () =>
   putSlot(`<div class="tiny muted kw-sb-streaming" style="padding:8px 0">正在绘制分步白板图解…</div>`)
  );
  text = text.replace(/^[ \t]{0,3}```figure\b[\s\S]*$/im, () =>
   putSlot(`<div class="tiny muted kw-figure-streaming" style="padding:8px 0">正在加载事例实图…</div>`)
  );
  text = text.replace(/^[ \t]{0,3}```(lesson|quiz|plot|feynman|prereq|mermaid)\b[\s\S]*$/im, () =>
   putSlot(`<div class="tiny muted" style="padding:8px 0">正在构建互动组件…</div>`)
  );
  text = text.replace(
   /^[ \t]{0,3}```(python|py|cpp|c\+\+|c|js|javascript|ts|typescript|sql|rust|bash|sh|java|go|json|html|css)[ \t]*\r?\n([\s\S]*)$/im,
   (_, langRaw, body) => {
    const lang = langRaw.trim().toLowerCase();
    return putSlot(
     `<div class="code-wrap"><div class="code-head"><span>${esc(lang)}</span></div><pre><code class="hljs">${esc(body)}</code></pre></div>`
    );
   }
  );
  } else {
   // 容错自愈：若模型因输出上限截断导致 ```stepboard 末尾未闭合，只要已有至少一张完整 </svg>，依然按白板组件渲染，绝不裸吐黑块 SVG！
   text = text.replace(/^[ \t]{0,3}```(stepboard|whiteboard)[ \t]*\r?\n([\s\S]+)$/im, (full, _k, body) => {
    if (/<\/svg>/i.test(body)) {
     return '\n' + putSlot(`<div class="kw-block" data-kind="stepboard" data-payload="${esc(body.trim())}"></div>`) + '\n';
    }
    return full;
   });
   // 容错自愈：若模型忘写 ```stepboard 围栏而直接在正文输出裸 <svg viewBox="...">...</svg>，自动收编为白板组件（安全清洗 + 完整配色 + 缩放）
   text = text.replace(/<svg\b[^>]*viewBox\s*=[^>]*>[\s\S]*?<\/svg>/gi, (rawSvg) => {
    return '\n' + putSlot(`<div class="kw-block" data-kind="stepboard" data-payload="${esc(rawSvg.trim())}"></div>`) + '\n';
   });
   text = text.replace(/^[ \t]*```[a-zA-Z0-9_+#.-]*[ \t]*$/gm, '');
  }

 // 1z. 规范化被反引号误包裹在 $ 内的公式（如 $`\text{LRU}`$ → $\text{LRU}$），彻底杜绝后续 @@KWSLOT@@ 误入 KaTeX
 text = text
  .replace(/\$\$`([^`\n]+)`\$\$/g, (_, tex) => `$$${tex}$$`)
  .replace(/(?<![\\$])\$`([^`\n]+)`\$(?!\$)/g, (_, tex) => `$${tex}$`);

 // 2. 保护行内代码 `...`
 text = text.replace(/`([^`\n]+)`/g, (full, c) => putSlot(`<code>${esc(c)}</code>`, full));

 // 2b. 清理残余调试命令标记、装饰符号噪声与漏网审计/工单/空话腔（不影响已保护的代码块与后续数学公式）
 const isAuditCourse = /审计学|审计课|注册会计师|CPA|财务审计|审计准则|内部审计/.test(text);
 const isSecCourse = /红队|渗透|网安|网络安全|CTF|攻防/.test(text) && /课程|作业|实验|题目|考点|原理解析/.test(text);
 const hasJapaneseKana = /[\u3040-\u30ff]/.test(text);
 text = text
  .replace(/^[ \t]*\/(?:mock|debug_mock|moc)\b[ \t]*/gim, '')
  .replace(/(?<!\w)\/(?:moc|debug_mock)\b/gi, '')
  .replace(/（模拟模型(?:回复)?）[ \t]*/g, '')
  .replace(/[［］]/g, '')
  .replace(/^[ \t]*\*{3,}[ \t]*$/gm, '')
  .replace(/\*{4,}/g, '')
  .replace(/(^|\n)([ \t]*(?:[-*+]|\d+\.)?[ \t]*)\*\*([^*\n]+)$/gm, '$1$2**$3**')
  .replace(/^(#{1,4}[ \t]+)\[([^\]\n]{2,28})\]([ \t]*)$/gm, '$1$2$3')
  .replace(/\.{4,}|…{2,}/g, '…')
  .replace(/·{2,}/g, '，')
  .replace(/(?:[ \t]*·[ \t]*){3,}/g, ' · ')
  .replace(/[➤►▸▶➜➔➡➢➣]+/g, '')
  .replace(/→{2,}|⇒{2,}/g, '→')
  .replace(/风险项\s*[Rr]\s*(\d+)\s*[/、,，]\s*[Rr]\s*(\d+)/g, '易错点 $1、$2')
  .replace(/风险项\s*[Rr]\s*(\d+)\s*[：:]?/g, '易错点 $1：')
  .replace(/闭环对齐|形成(?:学习|认知|成长|教学|知识|复习|解题)闭环|完成闭环|打通闭环/g, '首尾贯通')
  .replace(/(?<!控制)(?<!反馈)(?<!电路)(?<!信号)(?<!系统)(?:学习|认知|成长|教学|知识|复习|解题|核心|业务|管理)闭环(?:管理)?/g, '完整环节')
  .replace(/心智负担/g, '理解压力')
  .replace(/知识颗粒度/g, '细致程度')
  .replace(/(?:细化|提升|提高|优化|对齐)颗粒度/g, '讲得更细')
  .replace(/赋能/g, '帮助')
  .replace(/核心抓手|重要抓手|抓手/g, '切入点');
 if (!hasJapaneseKana) {
  text = text.replace(/【([^】\n]{1,24})】/g, '$1');
 }
 if (!isAuditCourse) {
  text = text
   .replace(/合规审计/g, '规范检查')
   .replace(/安全审计/g, '安全检查')
   .replace(/代码审计/g, '代码检查')
   .replace(/日志审计/g, '日志核对')
   .replace(/门禁驳回/g, '检查未通过')
   .replace(/(?<!会计师)(?<!财务)审计(?!学|课|师|准则|报告|程序)/g, '核查');
 }
 if (!isSecCourse) {
  text = text
   .replace(/红队演练|红队攻击|红队测试/g, '边界反例检验')
   .replace(/渗透测试/g, '边界检验');
 }

 // 3. 保护独立公式 $$...$$ 与 \[...\]（入口还原误含的 @@KWSLOT@@，防止 KaTeX 拆碎占位符）
 const restoreSlotsInTex = (tex) => {
  if (!tex || !tex.includes(`@@KWSLOT_${slotNonce}_`)) return tex;
  const escN = slotNonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return tex.replace(new RegExp(`@@KWSLOT_${escN}_(\\d+)@@`, 'g'), (_, idx) => {
   const orig = slotRaw[Number(idx)] ?? '';
   return orig.startsWith('`') && orig.endsWith('`') && orig.length >= 2 ? orig.slice(1, -1) : orig;
  });
 };
 text = text.replace(/\$\$([\s\S]+?)\$\$/g, (full, tex) =>
  putSlot(`<div class="math-display">${renderTeX(restoreSlotsInTex(tex), true)}</div>`, full)
 );
 text = text.replace(/\\\[([\s\S]+?)\\\]/g, (full, tex) =>
  putSlot(`<div class="math-display">${renderTeX(restoreSlotsInTex(tex), true)}</div>`, full)
 );

 // 4. 保护行内公式 $...$ 与 \(...\)（先于裸环境提取，防止 $A=\begin{pmatrix}...\end{pmatrix}$ 被提前切碎；并严格避开多货币与 Shell 变量）
 text = text.replace(/\\\((.+?)\\\)/g, (full, tex) => putSlot(renderTeX(restoreSlotsInTex(tex), false), full));
 text = replaceInlineDollarMath(text, (tex) => {
  const cleanTex = restoreSlotsInTex(tex);
  return putSlot(renderTeX(cleanTex, false), `$${cleanTex}$`);
 });
 // 4a. 保护裸 LaTeX 数学环境（如 \begin{aligned}...\end{aligned}）与裸 \ce{...}
 text = text.replace(_BARE_MATH_ENV_RE, (full) =>
  putSlot(`<div class="math-display">${renderTeX(full, true)}</div>`, full)
 );
 text = replaceBareCeMacros(text, (fullCe) => putSlot(renderTeX(fullCe, false), fullCe));
 // 4b. 兜底修复摘要截断导致的未闭合 TeX 公式（仅限末尾显式含 LaTeX 命令或上下标/括号结构且非全大写环境变量）
 text = text.replace(/(?<![\\$])\$(?!\s)(\\[a-zA-Z][a-zA-Z0-9_^{}\[\]\\]*|[a-zA-Z][a-zA-Z0-9_]*[\^_{\[][a-zA-Z0-9_^{}\[\]\\]*)(?=$|…)/g, (full, tex) => {
  if (/^[A-Z][A-Z0-9_]+$/.test(tex)) return full;
  return putSlot(renderTeX(tex, false), full);
 });

 // 5. 先处理 Obsidian 嵌入式图片 ![[file.png]]、双链 [[目标|别名]]、内联 #标签与引用标记 [n]，使 Callout 折叠框内部同样正确渲染双链与标签
 text = text.replace(/!\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]/g, (full, target, alias) => {
  const clean = target.trim();
  const isImg = /\.(?:png|jpe?g|gif|webp|svg|bmp)$/i.test(clean);
  if (isImg) {
   const label = (alias || clean.split('/').pop() || '附图').trim();
   return putSlot(
    `<figure class="kw-obsidian-embed"><img src="/api/vault/asset?path=${encodeURIComponent(clean)}" alt="${esc(label)}" loading="lazy" data-kw-vault-img="1"><figcaption style="display:none" class="tiny muted">附图：${esc(label)}</figcaption></figure>`,
    full
   );
  }
  return putSlot(`<span class="wikilink" data-note-target="${esc(clean)}">${esc((alias || clean).trim())}</span>`, full);
 });
 text = text.replace(/\[\[([^\]|#]*)(?:#([^\]|]+))?(?:\|([^\]]+))?\]\]/g, (full, target, anchor, alias) => {
  const t = (target || '').trim();
  const a = (anchor || '').trim();
  if (!t && !a) return full;
  const display = (alias || (t && a ? `${t} #${a}` : t || `#${a}`)).trim();
  return putSlot(
   `<span class="wikilink" data-note-target="${esc(t)}" data-note-anchor="${esc(a)}">${esc(display)}</span>`,
   full
  );
 });
 // 5b. Obsidian 内联 #标签（支持中文与 #父/子 层级标签，排除行首 Markdown 标题、颜色码、URL 锚点与占位废词 #标签）
 const _PLACEHOLDER_INLINE_TAGS = new Set(['标签', 'tag', 'tags', '知识点', '关键词', '示例', '待补充', '分类']);
 text = text.replace(
  /(^|[\s(（[【,，;；:：、])#([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9_\-\/]{0,36})(?=$|[\s)）\]】.,，。;；:：!?！？、])/gm,
  (full, pre, tag) => {
   if (/^(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(tag)) return full;
   if (_PLACEHOLDER_INLINE_TAGS.has(String(tag || '').trim().toLowerCase())) return full;
   return `${pre}${putSlot(`<button type="button" class="kw-inline-tag" data-vault-tag="${esc(tag)}" title="点击按 #${esc(tag)} 互查全库关联笔记">#${esc(tag)}</button>`, `#${tag}`)}`;
  }
 );
 text = text.replace(/\[(\d{1,2})\](?!\()/g, (m, num) => {
  const n = Number(num);
  const src = sources.find((s) => s.n === n);
  const tip = src ? `${src.title}: ${(src.text || '').slice(0, 80)}` : `来源 [${n}]`;
  return putSlot(`<span class="cite-ref" data-cite="${n}" title="${esc(tip)}">${n}</span>`, m);
 });

 // 6. Obsidian Callouts: > [!abstract] / > [!example] / > [!quote]- 等（支持折叠修饰符并强制 DOMPurify 防 XSS，内部保留双链/公式/标签 slot）
 text = text.replace(/^>\s*\[!(note|tip|important|warning|caution|abstract|summary|info|example|success|check|question|quote|danger|bug)\]([+-]?)\s*(.*)\n((?:>.*\n?)*)/gim, (_, kind, fold, title, rest) => {
  const inner = rest.replace(/^>\s?/gm, '');
  const k = kind.toLowerCase();
  const cls = /warning|caution|danger|bug/.test(k) ? 'warning' : /success|check|tip/.test(k) ? 'ok' : '';
  const sym = /warning|caution|danger|bug/.test(k) ? '△' : /success|check/.test(k) ? '●' : /example/.test(k) ? '◎' : /abstract|summary/.test(k) ? '◈' : '⊢';
  const safeBody = DOMPurify.sanitize(marked.parse(inner), _DOMPURIFY_OPTS);
  if (fold === '-' || fold === '+') {
   const openAttr = fold === '+' ? ' open' : '';
   return putSlot(
    `<details class="callout-box ${cls}"${openAttr}><summary class="callout-title"><span class="mono">${sym}</span><span>${esc(title || kind.toUpperCase())}</span></summary><div class="callout-body">${safeBody}</div></details>`
   );
  }
  return putSlot(
   `<div class="callout-box ${cls}"><div class="callout-title"><span class="mono">${sym}</span><span>${esc(title || kind.toUpperCase())}</span></div><div class="callout-body">${safeBody}</div></div>`
  );
 });

 // 6b. 突出高亮模型的最终答案/标准答案段落，使问题与解答一目了然
 if (!_insideThink) {
  text = text.replace(/^(?:\*\*(标准答案|参考答案|最终答案|答案结论)[：:]\*\*|\*\*(标准答案|参考答案|最终答案|答案结论)\*\*[：:])[ \t]*(.+)$/gm, (_, k1, k2, rest) => {
   const title = k1 || k2 || '标准答案';
   const safeRest = DOMPurify.sanitize(marked.parseInline(rest), _DOMPURIFY_OPTS);
   return putSlot(
    `<div class="qa-answer-box is-ok"><div class="qa-answer-head"><span class="chip ok">${esc(title)}</span></div><div class="qa-exp-body">${safeRest}</div></div>`
   );
  });
 }

 // 6c. 兼容 CommonMark 中文全角标点与引号紧邻 **加粗** 失配（如 **局部性原理（时间与空间）**是核心 / “**加粗**” / **“词”**，）
 const _CJK_EDGE_PUNCT_RE = /[（(\[《“‘「『【）)\]》”’」』】?!！？。，、：；%％"']/;
 text = text.replace(/\*\*([^\n*]+?)\*\*/g, (full, inner, offset, whole) => {
  if (!inner || /^\s|\s$/.test(inner)) return full;
  const prevCh = offset > 0 ? whole[offset - 1] : '';
  const nextCh = whole[offset + full.length] || '';
  const firstCh = inner[0];
  const lastCh = inner[inner.length - 1];
  const openPunctIssue = Boolean(prevCh && !/\s/.test(prevCh) && (_CJK_EDGE_PUNCT_RE.test(firstCh) || _CJK_EDGE_PUNCT_RE.test(prevCh)));
  const closePunctIssue = Boolean(nextCh && !/\s/.test(nextCh) && (_CJK_EDGE_PUNCT_RE.test(lastCh) || _CJK_EDGE_PUNCT_RE.test(nextCh)));
  if (!openPunctIssue && !closePunctIssue) return full;
  const safeInner = DOMPurify.sanitize(marked.parseInline(inner), _DOMPURIFY_OPTS);
  return putSlot(`<strong>${safeInner}</strong>`, full);
 });

 // 7. Markdown 解析 + DOMPurify 净化 + 仅在 DOM 文本节点内安全还原受保护片段 + 标题锚点 + 圆角滚动数据表包装
 let html = marked.parse(text);
 html = DOMPurify.sanitize(html, _DOMPURIFY_OPTS);
 if (typeof document !== 'undefined') {
  const tpl = document.createElement('template');
  tpl.innerHTML = html;
  _expandSlotsInDomFragment(tpl.content, slots, slotRaw, slotNonce);
  tpl.content.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach((h) => {
   const plain = (h.textContent || '').trim();
   h.setAttribute('data-heading-text', plain);
  });
  tpl.content.querySelectorAll('table').forEach((tbl) => {
   if (tbl.parentElement && tbl.parentElement.classList.contains('kw-table-wrap')) return;
   const wrap = document.createElement('div');
   wrap.className = 'kw-table-wrap';
   tbl.classList.add('kw-table');
   tbl.parentNode?.insertBefore(wrap, tbl);
   wrap.appendChild(tbl);
  });
  return tpl.innerHTML;
 }
 const escNonce = slotNonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
 const tokenRe = new RegExp(`@@KWSLOT_${escNonce}_(\\d+)@@`, 'g');
 html = html.replace(/<h([1-6])>([\s\S]*?)<\/h\1>/gi, (_, lvl, inner) => {
  const plain = inner.replace(/<[^>]+>/g, '').replace(tokenRe, '').trim();
  return `<h${lvl} data-heading-text="${esc(plain)}">${inner}</h${lvl}>`;
 });
 html = html.replace(/<table>([\s\S]*?)<\/table>/gi, '<div class="kw-table-wrap"><table class="kw-table">$1</table></div>');
 for (let pass = 0; pass < 4 && tokenRe.test(html); pass++) {
  tokenRe.lastIndex = 0;
  html = html.replace(tokenRe, (_, idx) => slots[Number(idx)] ?? '');
 }
 return html;
}

export function renderInlineMath(rawText) {
 if (!rawText) return '';
 const imNonce = _makeSlotNonce();
 const slots = [];
 const put = (h) => {
  const k = `@@KWIM_${imNonce}_${slots.length}@@`;
  slots.push(h);
  return k;
 };
 let t = String(rawText)
  .replace(/[［］]/g, '')
  .replace(/\$\$([\s\S]+?)\$\$/g, (_, tex) => put(renderTeX(tex, false)))
  .replace(/\\\[([\s\S]+?)\\\]/g, (_, tex) => put(renderTeX(tex, false)))
  .replace(/\\\((.+?)\\\)/g, (_, tex) => put(renderTeX(tex, false)));
 t = replaceInlineDollarMath(t, (tex) => put(renderTeX(tex, false)));
 t = t.replace(_BARE_MATH_ENV_RE, (full) => put(renderTeX(full, false)));
 t = replaceBareCeMacros(t, (fullCe) => put(renderTeX(fullCe, false)));
 t = t
  // 兜底修复历史缓存或外部截断造成的未闭合 TeX 公式（绝不误伤 $HOME / $JAVA_HOME / $100）
  .replace(/(?<![\\$])\$(?!\s)(\\[a-zA-Z][^$\n]{0,60}|[a-zA-Z][a-zA-Z0-9_]*[\^_{\[][^$\n]{0,60})(?=$|…)/g, (full, tex) => {
   if (/^[A-Z][A-Z0-9_]+$/.test(tex.trim())) return full;
   return put(renderTeX(tex, false));
  })
  .replace(/\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]/g, (_, target, alias) =>
   put(`<span class="wikilink">${esc((alias || target).trim())}</span>`)
  );
 t = t
  .replace(/^[ \t]*\/(?:moc|mock|debug_mock)\b[ \t]*/gim, '')
  .replace(/(?<!\w)\/(?:moc|debug_mock)\b/gi, '')
  .replace(/\*{3,}/g, '')
  .replace(/·{2,}/g, '，')
  .replace(/[➤►▸▶➜➔➡➢➣]+/g, '')
  .replace(/→{2,}|⇒{2,}/g, '→')
  .replace(/风险项\s*[Rr]\s*(\d+)\s*[/、,，]\s*[Rr]\s*(\d+)/g, '易错点 $1、$2')
  .replace(/风险项\s*[Rr]\s*(\d+)\s*[：:]?/g, '易错点 $1：')
  .replace(/闭环对齐|形成(?:学习|认知|成长|教学|知识|复习|解题)闭环|完成闭环|打通闭环/g, '首尾贯通')
  .replace(/心智负担/g, '理解压力')
  .replace(/知识颗粒度/g, '细致程度')
  .replace(/(?:细化|提升|提高|优化|对齐)颗粒度/g, '讲得更细')
  .replace(/赋能/g, '帮助')
  .replace(/核心抓手|重要抓手|抓手/g, '切入点');
 if (!/[\u3040-\u30ff]/.test(t)) {
  t = t.replace(/【([^】\n]{1,24})】/g, '$1');
 }
 if (!/审计学|审计课|注册会计师|CPA|财务审计|审计准则|内部审计/.test(t)) {
  t = t
   .replace(/合规审计/g, '规范检查')
   .replace(/安全审计/g, '安全检查')
   .replace(/代码审计/g, '代码检查')
   .replace(/日志审计/g, '日志核对')
   .replace(/门禁驳回/g, '检查未通过')
   .replace(/(?<!会计师)(?<!财务)审计(?!学|课|师|准则|报告|程序)/g, '核查');
 }
 t = esc(t);
 const imRe = new RegExp(`@@KWIM_${imNonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}_(\\d+)@@`, 'g');
 return t.replace(imRe, (_, idx) => slots[Number(idx)] ?? '');
}

/* ==================== 挂载交互式教学块（Plot / Quiz / Lesson / Feynman / Mermaid） ==================== */
let mermaidLoading = null;
let mermaidLastTheme = '';

function sanitizeMermaidSource(rawSrc) {
 let s = String(rawSrc || '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim();
 // 去除意外包裹的围栏
 s = s.replace(/^```mermaid\s*/i, '').replace(/```$/, '').trim();
 // 自动为包含括号/冒号/中文标点但未加引号的方括号节点文本补双引号，防止 Mermaid 语法报错退回源码
 s = s.replace(/([A-Za-z0-9_]+)\[([^\]"\n]*[()（）:：,，;；<>+][^\]"\n]*)\]/g, (_, id, lbl) => {
  const safeLbl = lbl.replace(/"/g, "'");
  return `${id}["${safeLbl}"]`;
 });
 // 自动为包含方括号/不等号/加号/括号但未加引号的边标签 -->|dist[u]+w < dist[v]| 补双引号
 s = s.replace(/(-->|-\.->|==>|---|-\.-)\|([^|"\n]*[\[\]<>+()（）:：][^|"\n]*)\|/g, (_, arrow, lbl) => {
  const safeLbl = lbl.replace(/"/g, "'").trim();
  return `${arrow}|"${safeLbl}"|`;
 });
 // 兼容全角箭头与多余 HTML br
 s = s.replace(/—+>/g, '-->').replace(/→/g, '-->');
 return s;
}

async function ensureMermaid() {
 const curTheme = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'neutral';
 const initWithTheme = (m) => {
  if (!m) return null;
  if (mermaidLastTheme !== curTheme) {
   mermaidLastTheme = curTheme;
   try {
    m.initialize({
     startOnLoad: false,
     theme: curTheme,
     securityLevel: 'strict',
     suppressErrorRendering: true,
     flowchart: { htmlLabels: true, useMaxWidth: true },
    });
   } catch {}
  }
  return m;
 };
 if (window.mermaid) return initWithTheme(window.mermaid);
 if (!mermaidLoading) {
  mermaidLoading = new Promise((resolve) => {
   const s = document.createElement('script');
   s.src = new URL('../vendor/mermaid.min.js', import.meta.url).href;
   s.onload = () => resolve(initWithTheme(window.mermaid));
   s.onerror = () => resolve(null);
   document.head.appendChild(s);
  });
 }
 return mermaidLoading.then((m) => initWithTheme(m));
}

// 自动识别题目/解析中未加 ``` 围栏的多行代码段（因 ```quiz 内部无法直接嵌套 ```），补上围栏以支持高亮与 复制代码 按钮
function autoFenceQuizCode(rawText) {
 const str = String(rawText || '');
 if (!str || /```/.test(str)) return str;
 const lines = str.replace(/\r\n/g, '\n').split('\n');
 const isCodeLine = (ln) => {
  const t = ln.trim();
  if (!t) return false;
  // 含明显中文叙述句号/问号且无代码特征符号的视为普通题干文字
  if (/[。？！]/.test(t) && !/[;{}()=<>]/.test(t)) return false;
  if (/^(?:#include|using\s+namespace|int\s+|void\s+|bool\s+|char\s+|float\s+|double\s+|auto\s+|const\s+|struct\s+|class\s+|template\s*<|vector\s*<|queue\s*<|stack\s*<|map\s*<|set\s*<|unordered_|std::|for\s*\(|while\s*\(|if\s*\(|else\b|switch\s*\(|return\b|def\s+\w+\s*\(|from\s+\S+\s+import\b|import\s+\w+|print\s*\(|SELECT\b|FROM\b|WHERE\b|GROUP\s+BY\b|ORDER\s+BY\b|INSERT\s+INTO\b|UPDATE\b|CREATE\s+TABLE\b)/i.test(t)) {
   return true;
  }
  if (/^[{}]+;?\s*$/.test(t)) return true;
  if (/^[\w.\->[\]()+\-*/%&|^!~:=,\s"'<>]+;\s*(?:\/\/.*)?$/.test(t) && /[=();]/.test(t)) return true;
  if (/^\s{2,}\S/.test(ln) && /[=():;{}[\]<>+\-]/.test(t) && !/^[A-D][.、．)]/.test(t)) return true;
  return false;
 };

 const detectLang = (blockLines) => {
  const joined = blockLines.join('\n');
  if (/\b(?:SELECT|FROM|WHERE|ORDER\s+BY|GROUP\s+BY|LIMIT)\b/i.test(joined)) return 'sql';
  if (/\b(?:def\s+\w+|from\s+\w+\s+import|elif\b|None\b|popleft)\b/.test(joined)) return 'python';
  if (/\b(?:vector<|queue<|#include|std::|cout|cin|nullptr|EXTI_|uint\d+_t)\b|;\s*$/m.test(joined)) return 'cpp';
  return 'code';
 };

 const out = [];
 let buf = [];
 const flushBuf = () => {
  if (!buf.length) return;
  const nonEmpty = buf.filter((x) => x.trim());
  if (nonEmpty.length >= 2) {
   const lang = detectLang(nonEmpty);
   out.push(`\`\`\`${lang}\n${buf.join('\n').trim()}\n\`\`\``);
  } else {
   out.push(...buf);
  }
  buf = [];
 };

 for (let i = 0; i < lines.length; i++) {
  const ln = lines[i];
  if (isCodeLine(ln)) {
   buf.push(ln);
  } else if (!ln.trim() && buf.length > 0 && i + 1 < lines.length && isCodeLine(lines[i + 1])) {
   buf.push(ln);
  } else {
   flushBuf();
   out.push(ln);
  }
 }
 flushBuf();
 return out.join('\n');
}

export function renderStemWithInlineBlanks(stem, { qid = 'q', placeholder = '填写答案' } = {}) {
 const raw = autoFenceQuizCode(String(stem || ''));
 const protectNonce = _makeSlotNonce();
 const blankNonce = _makeSlotNonce();
 const protectedSegs = [];
 const stash = (m) => {
  const k = `@@KWPROTECT_${protectNonce}_${protectedSegs.length}@@`;
  protectedSegs.push(m);
  return k;
 };
 let masked = raw
  .replace(/```[\s\S]*?```/g, stash)
  .replace(/~~~[\s\S]*?~~~/g, stash)
  .replace(/`[^`\n]+`/g, stash)
  .replace(/!\[[^\]]*\]\([^)\n]+\)/g, stash)
  .replace(/\[[^\]]*\]\([^)\n]+\)/g, stash)
  .replace(/\$\$[\s\S]+?\$\$/g, stash)
  .replace(/\\\[[\s\S]+?\\\]/g, stash)
  .replace(/\\\(.+?\\\)/g, stash)
  .replace(/(?<![\\$])\$(?!\s)([^$\n]+?)(?<!\s)\$/g, stash);

 const blankRaw = [];
 masked = masked.replace(/_{2,}|（\s*）|\(\s*\)|【\s*】|\[\s*\]/g, (matched) => {
  const idx = blankRaw.length;
  blankRaw.push(matched);
  return `@@KWBLANK_${blankNonce}_${idx}@@`;
 });
 const escProtectNonce = protectNonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
 const protectRe = new RegExp(`@@KWPROTECT_${escProtectNonce}_(\\d+)@@`, 'g');
 masked = masked.replace(protectRe, (_, idx) => protectedSegs[Number(idx)] ?? '');

 const sanitizedHtml = renderMarkdown(masked);
 const escBlankNonce = blankNonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
 const blankPrefix = `@@KWBLANK_${blankNonce}_`;
 const blankRe = new RegExp(`@@KWBLANK_${escBlankNonce}_(\\d+)@@`, 'g');

 if (typeof document !== 'undefined') {
  const tpl = document.createElement('template');
  tpl.innerHTML = sanitizedHtml;

  // Never expand blanks inside element attributes; restore inert original text via setAttribute
  const elWalker = document.createTreeWalker(tpl.content, NodeFilter.SHOW_ELEMENT);
  let el;
  while ((el = elWalker.nextNode())) {
   if (!el.attributes) continue;
   for (const attr of Array.from(el.attributes)) {
    if (attr.value && attr.value.includes(blankPrefix)) {
     blankRe.lastIndex = 0;
     el.setAttribute(attr.name, attr.value.replace(blankRe, (_, idx) => blankRaw[Number(idx)] ?? ''));
    }
   }
  }

  // Expand blank placeholders strictly in DOM Text nodes (skipping code/pre/script/style/textarea)
  const textWalker = document.createTreeWalker(tpl.content, NodeFilter.SHOW_TEXT);
  const targetNodes = [];
  let tn;
  while ((tn = textWalker.nextNode())) {
   if (tn.nodeValue && tn.nodeValue.includes(blankPrefix)) {
    targetNodes.push(tn);
   }
  }

  const createdInputs = [];
  for (const node of targetNodes) {
   const val = node.nodeValue || '';
   const parent = node.parentNode;
   if (!parent) continue;
   if (node.parentElement && node.parentElement.closest(`code, pre, ${_RCDATA_SKIP_SELECTOR}`)) {
    blankRe.lastIndex = 0;
    node.nodeValue = val.replace(blankRe, (_, idx) => blankRaw[Number(idx)] ?? '');
    continue;
   }
   blankRe.lastIndex = 0;
   const frag = document.createDocumentFragment();
   let lastIdx = 0;
   let m;
   while ((m = blankRe.exec(val)) !== null) {
    if (m.index > lastIdx) {
     frag.appendChild(document.createTextNode(val.slice(lastIdx, m.index)));
    }
    const inp = document.createElement('input');
    inp.type = 'text';
    inp.className = 'inline-blank-inp';
    inp.dataset.blankFor = String(qid);
    inp.dataset.blankIdx = String(createdInputs.length);
    inp.autocomplete = 'off';
    createdInputs.push(inp);
    frag.appendChild(inp);
    lastIdx = m.index + m[0].length;
   }
   if (lastIdx < val.length) {
    frag.appendChild(document.createTextNode(val.slice(lastIdx)));
   }
   parent.replaceChild(frag, node);
  }

  for (let i = 0; i < createdInputs.length; i++) {
   createdInputs[i].placeholder = createdInputs.length > 1 ? `第${i + 1}空` : String(placeholder);
  }
  return { html: tpl.innerHTML, blankCount: createdInputs.length };
 }

 // Non-DOM fallback: never expand inside HTML tags/attributes
 const parts = sanitizedHtml.split(/(<[^>]+>)/g);
 let totalTextBlanks = 0;
 for (const part of parts) {
  if (!part.startsWith('<') && part.includes(blankPrefix)) {
   blankRe.lastIndex = 0;
   while (blankRe.exec(part) !== null) totalTextBlanks++;
  }
 }
 let renderedCount = 0;
 const out = parts
  .map((part) => {
   if (!part.includes(blankPrefix)) return part;
   blankRe.lastIndex = 0;
   if (part.startsWith('<')) {
    return part.replace(blankRe, (_, idx) => esc(blankRaw[Number(idx)] ?? ''));
   }
   return part.replace(blankRe, () => {
    const curIdx = renderedCount++;
    return `<input type="text" class="inline-blank-inp" data-blank-for="${esc(qid)}" data-blank-idx="${curIdx}" placeholder="${totalTextBlanks > 1 ? `第${curIdx + 1}空` : esc(placeholder)}" autocomplete="off">`;
   });
  })
  .join('');
 return { html: out, blankCount: renderedCount };
}

export function buildSolutionBreakdownHTML({
 statusKind = 'reveal', // ok | wrong | reveal
 ansDisplay = '',
 reasonText = '',
 userAnswer = '',
 userReasoning = '',
 explanation = '',
 wrongCause = '',
 wrongReason = '',
 concept = '',
} = {}) {
 const badgeHTML =
  statusKind === 'ok'
   ? `<span class="chip ok">回答正确</span>`
   : statusKind === 'wrong'
   ? `<span class="chip warn">再核对一下</span>`
   : `<span class="chip accent">解答与解析</span>`;

 const expStr = String(explanation || '').trim();
 let mainIdea = expStr;
 let pitfall = '';
 const pitMatch = expStr.match(/(?:^|\n)\s*(?:\*\*)?(?:易错点|常见误区|注意|提醒)[：:](?:\*\*)?\s*([\s\S]+)$/i);
 if (pitMatch) {
  pitfall = pitMatch[1].trim();
  mainIdea = expStr.slice(0, pitMatch.index).trim();
 }
 mainIdea = mainIdea.replace(/^(?:\*\*)?(?:正确思路|解题思路|解析)[：:](?:\*\*)?\s*/i, '').trim();

 const wcTrim = String(wrongCause || '').trim();
 const wrTrim = String(wrongReason || '').trim();
 const wrongCauseHTML =
  wcTrim || wrTrim
   ? `<div class="qa-wrong-cause-card">
       <div class="qa-wrong-cause-head">
        <span class="chip warn">错因诊断${wcTrim ? ` · ${esc(wcTrim)}` : ''}</span>
       </div>
       ${wrTrim ? `<div class="qa-wrong-cause-body">${renderInlineMath(wrTrim)}</div>` : ''}
      </div>`
   : '';

 const conceptTrim = String(concept || '').trim();
 return `
  <div class="qa-answer-head">
   ${badgeHTML}
   <span>标准答案：${renderInlineMath(String(ansDisplay || '见下方解析'))}</span>
   ${conceptTrim ? `<span class="chip" data-quiz-concept-reveal>考点：${esc(conceptTrim)}</span>` : ''}
  </div>
  <div class="qa-wrong-cause-slot" data-wrong-cause-slot>${wrongCauseHTML}</div>
  ${reasonText ? `<div class="qa-sol-sec"><b>对错原因：</b>${renderInlineMath(reasonText)}</div>` : ''}
  ${userReasoning ? `<div class="qa-sol-sec tiny" style="margin-top:4px">你的思路记录：${esc(userReasoning)}</div>` : ''}
  ${userAnswer && statusKind === 'wrong' ? `<div class="qa-sol-sec tiny">你的作答：${esc(userAnswer)}</div>` : ''}
  ${
   mainIdea
    ? `<div class="qa-sol-sec" style="margin-top:6px"><b>正确思路：</b>${renderMarkdown(autoFenceQuizCode(mainIdea))}</div>`
    : ''
  }
  ${
   pitfall
    ? `<div class="qa-sol-sec" style="margin-top:6px"><b>易错点：</b>${renderMarkdown(autoFenceQuizCode(pitfall))}</div>`
    : ''
  }
 `;
}

export function autoWrapBareOptionLatex(raw) {
 const s = String(raw ?? '');
 if (!s || /\$|\\\(|\\\[|`/.test(s)) return s;
 const trimmed = s.trim();
 const latexCmdRe = /\\(?:log|ln|lg|frac|dfrac|sqrt|times|cdot|div|pm|le|leq|ge|geq|ne|neq|approx|equiv|to|rightarrow|leftarrow|Rightarrow|Theta|Omega|alpha|beta|gamma|delta|theta|lambda|mu|pi|sigma|omega|sum|prod|int|infty|text|mathrm|mathbf|mathbb|mathcal|left|right|overline|hat|bar|vec|bmod|pmod|cup|cap|subset|subseteq|in|notin|forall|exists|land|lor|neg)\b/;
 const mathExprRe = /(?:^|[\s(（,=<>])(?:[OΘΩ]\([^)\n]+\)|[A-Za-z0-9)\]]\^\{[^}\n]+\}|[A-Za-z0-9)\]]\^[A-Za-z0-9+-]+|[A-Za-z]_\{[^}\n]+\})/;
 if (!latexCmdRe.test(trimmed) && !mathExprRe.test(trimmed)) return s;
 if (/[\u4e00-\u9fff]/.test(s)) {
  return s.replace(
   /(?:[OΘΩ]\([^)\n]+?\)|\\[a-zA-Z]+(?:\{[^{}\n]*\})*(?:[\s^_+\-*/=<>()0-9A-Za-z\\{}]*[0-9A-Za-z)}])?|[A-Za-z0-9)\]]+(?:\^\{[^}\n]+\}|\^[A-Za-z0-9+-]+|_\{[^}\n]+\})+)/g,
   (seg) => {
    if (!latexCmdRe.test(seg) && !/[\^_]/.test(seg)) return seg;
    return `$${seg.trim()}$`;
   }
  );
 }
 return `$${trimmed}$`;
}

export function detectQuestionCodeContext({
 stem = '',
 options = [],
 concept = '',
 language = '',
 starterCode = '',
 setName = '',
} = {}) {
 const normLang = (raw) => {
  const l = String(raw || '').trim().toLowerCase();
  if (['py', 'python', 'python3'].includes(l)) return 'python';
  if (['cpp', 'c++', 'c++17', 'cc', 'cxx', 'g++'].includes(l)) return 'cpp';
  if (['c', 'c11', 'gcc'].includes(l)) return 'c';
  if (['sql', 'sqlite', 'sqlite3', 'mysql', 'postgresql'].includes(l)) return 'sql';
  if (['js', 'javascript', 'node', 'ts', 'typescript'].includes(l)) return 'javascript';
  return '';
 };

 let explicitLang = normLang(language);
 let fenceLang = '';
 let fenceBody = '';
 const fenceMatch = String(stem || '').match(/```([a-zA-Z0-9_+#.-]*)[ \t]*\r?\n([\s\S]*?)```/);
 if (fenceMatch) {
  fenceLang = normLang(fenceMatch[1]);
  const candidate = String(fenceMatch[2] || '').trim();
  if (fenceLang || /[;{}()=]|def\s+\w+|SELECT\s+|#include/.test(candidate)) {
   fenceBody = candidate;
  }
 }

 const combined = [stem, ...(Array.isArray(options) ? options : []), concept, setName].join('\n');
 const hasSqlQuery =
  /\bSELECT\s+(?:DISTINCT\s+)?(?:\*|[a-zA-Z_][\w.`"]*(?:\s*\([^)\n]*\))?(?:\s+AS\s+\w+)?(?:\s*,\s*[a-zA-Z_*][\w.`"()\s]*)*)\s+FROM\s+[a-zA-Z_][\w.`"]*/.test(
   combined
  ) ||
  /\bselect\s+(?:\*|[a-z_]\w*(?:\s*,\s*[a-z_]\w*)*)\s+from\s+[a-z_]\w*(?:\s+(?:where|join|inner\s+join|left\s+join|group\s+by|order\s+by|limit)\b|\s*;)/i.test(
   combined
  ) ||
  /\b(?:INSERT\s+INTO|UPDATE\s+[a-zA-Z_]\w*\s+SET|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|INNER\s+JOIN|LEFT\s+JOIN|RIGHT\s+JOIN|FULL\s+JOIN|GROUP\s+BY|ORDER\s+BY)\b/.test(
   combined
  );
 const hasOptions = Array.isArray(options) && options.length > 0;
 const hasRealCodeSyntax =
  /[;{}]|\bdef\s+\w+\s*\(|#include\s*[<"]|\b(?:malloc|free|sizeof|printf|scanf)\s*\(|\bconsole\.log\s*\(|\basync\s+function\b|\bstd::|\bvector<|\bint\s+main\s*\(/.test(
   combined
  ) || hasSqlQuery;
 const hasExplicitCodingTask =
  /(?:编写|写出|实现|补全).{0,10}(?:代码|程序|函数|算法|SQL|查询语句)|算法题|编程题|写代码|运行结果|输出结果(?:是|为)/.test(
   stem
  );
 const isNonCodingHumanitiesOrMath =
  !explicitLang &&
  !starterCode &&
  !fenceBody &&
  !hasRealCodeSyntax &&
  /(?:阅读理解|长难句|同义替换|完形填空|考研英语|英语[一二]|主谓宾|从句|翻译题|作文|马原|毛中特|史纲|思修|唯物|辩证|主要矛盾|剩余价值|二重积分|微积分|极坐标|积分次序|泰勒展开|中值定理|级数收敛|特征值|矩阵的秩|政治)/.test(
   combined
  );
 // 有选项的纯概念选择题在无显式语言/模板/代码围栏/真实可执行语句时，严禁因出现 MySQL/SQL/STM32/二叉树 等学科名词误挂代码试运行框
 const skipConceptualChoice = hasOptions && !explicitLang && !starterCode && !fenceBody && !hasRealCodeSyntax;
 let inferredLang = '';
 if (!isNonCodingHumanitiesOrMath && !skipConceptualChoice) {
  if (hasSqlQuery || (!hasOptions && hasExplicitCodingTask && /\b(?:SQL|SQLite3?|MySQL|PostgreSQL)\b/i.test(combined))) {
   inferredLang = 'sql';
  } else if (
   /#include\s*[<"]|\b(?:std::|vector<|unordered_map|uint32_t|uint8_t|int\s+main\s*\()/.test(combined) ||
   (!hasOptions && hasExplicitCodingTask && /\b(?:C\+\+|STM32|GPIO|UART|DMA)\b|环形缓冲|链表指针/i.test(combined))
  ) {
   inferredLang = 'cpp';
  } else if (/\b(?:malloc|free|sizeof|printf|scanf)\s*\(/.test(combined)) {
   inferredLang = 'c';
  } else if (
   /\b(?:console\.log\s*\(|new\s+Promise\s*\(|Promise\.(?:all|race|resolve|reject)|async\s+function)\b/.test(combined) ||
   (!hasOptions && hasExplicitCodingTask && /\b(?:JavaScript|Node\.js)\b/i.test(combined))
  ) {
   inferredLang = 'javascript';
  } else if (
   /\bdef\s+\w+\s*\(/.test(combined) ||
   (!hasOptions && hasExplicitCodingTask && /\b(?:Python|BFS|DFS|Dijkstra)\b|列表推导|生成器|装饰器|算法题|编程题|写代码/i.test(combined))
  ) {
   inferredLang = 'python';
  }
 }

 const finalLang = explicitLang || fenceLang || inferredLang || 'python';
 const isCodeQuestion = Boolean(explicitLang || starterCode || fenceBody || inferredLang);

 const defaultTemplates = {
  python: `# 在此编写或粘贴代码进行试运行检验\ndef solve():\n  data = [3, 1, 4, 1, 5]\n  return sorted(data)\n\nprint("检验输出:", solve())`,
  cpp: `#include <iostream>\n#include <vector>\n#include <cstdint>\nusing namespace std;\n\nint main() {\n  // 在此编写 C++17 试运行代码\n  vector<int> nums = {1, 2, 3, 4};\n  cout << "size = " << nums.size() << endl;\n  return 0;\n}`,
  c: `#include <stdio.h>\n#include <stdint.h>\n\nint main(void) {\n  // 在此编写 C11 试运行代码\n  uint32_t reg = (1u << 3);\n  printf("reg = 0x%X\\n", reg);\n  return 0;\n}`,
  sql: `-- 内置沙箱表：students(id,name,major,enroll_year), courses(id,title,credit), scores(student_id,course_id,score)\nSELECT s.name, s.major, ROUND(AVG(sc.score), 1) AS avg_score\nFROM students s\nJOIN scores sc ON s.id = sc.student_id\nGROUP BY s.id\nORDER BY avg_score DESC;`,
  javascript: `// 在此编写 JavaScript (Node) 试运行代码\nfunction solve(arr) {\n return arr.reduce((a, b) => a + b, 0);\n}\nconsole.log("检验输出:", solve([1, 2, 3, 4]));`,
 };

 let finalStarter = String(starterCode || '').trim();
 if (!finalStarter && fenceBody) {
  if (finalLang === 'cpp' && !/\bint\s+main\s*\(/.test(fenceBody)) {
   const hasTopDef = /^\s*(?:#include|struct\s+\w+|class\s+\w+|template\s*<|(?:int|void|bool|auto|uint\d+_t|size_t)\s+\w+\s*\()/m.test(fenceBody);
   finalStarter = hasTopDef
    ? `#include <iostream>\n#include <vector>\n#include <cstdint>\nusing namespace std;\n\n${fenceBody}\n\nint main() {\n  cout << "编译与试运行完成" << endl;\n  return 0;\n}`
    : `#include <iostream>\n#include <vector>\n#include <cstdint>\nusing namespace std;\n\nint main() {\n  ${fenceBody.split('\n').join('\n  ')}\n  return 0;\n}`;
  } else if (finalLang === 'c' && !/\bint\s+main\s*\(/.test(fenceBody)) {
   finalStarter = `#include <stdio.h>\n#include <stdint.h>\n\nint main(void) {\n  ${fenceBody.split('\n').join('\n  ')}\n  return 0;\n}`;
  } else {
   finalStarter = fenceBody;
  }
 }
 if (!finalStarter) {
  finalStarter = defaultTemplates[finalLang] || defaultTemplates.python;
 }

 return {
  isCodeQuestion,
  lang: finalLang,
  starterCode: finalStarter,
  defaultTemplates,
  hasExplicitStarter: Boolean(starterCode || fenceBody),
 };
}

export function buildCodePrecheckHTML({
 uid,
 lang = 'python',
 starterCode = '',
 autoOpen = false,
 showAskAi = true,
} = {}) {
 const safeId = esc(uid || 'pre-' + Math.random().toString(36).slice(2, 8));
 return `
  <details class="code-precheck-details" ${autoOpen ? 'open' : ''} data-precheck-box="${safeId}" data-init-lang="${esc(
  lang
 )}" data-show-ask="${showAskAi ? '1' : '0'}">
   <summary class="code-precheck-summary">
    <span class="code-precheck-title"><span class="mono">&lt;/&gt;</span> 边看题边写代码试运行</span>
    <span class="tiny" style="display:inline-flex;align-items:center;gap:4px">多语言高亮 · 提交前可运行检验 <svg class="kw-fold-chev" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></span>
   </summary>
   <template data-precheck-seed>${esc(String(starterCode || ''))}</template>
   <div class="code-precheck-body" data-precheck-ide-host></div>
  </details>
 `;
}

export function bindCodePrecheckEvents(rootEl, { apiPost, getQuestionContext, onAskAi } = {}) {
 if (!rootEl) return;

 rootEl.querySelectorAll('[data-precheck-box]').forEach((box) => {
  if (box.dataset.precheckBound) return;
  box.dataset.precheckBound = '1';

  const host = box.querySelector('[data-precheck-ide-host]');
  const seedEl = box.querySelector('[data-precheck-seed]');
  const initLang = box.dataset.initLang || 'python';
  const showAskAi = box.dataset.showAsk === '1' && Boolean(onAskAi);
  const starterCode = seedEl ? (seedEl.content ? seedEl.content.textContent : seedEl.textContent) : '';

  mountVSCodeIDE(host, {
   compact: true,
   files: null,
   initialLanguage: initLang,
   initialCode: starterCode,
   showSave: false,
   showAskAi,
   askAiLabel: '请 AI 帮我看代码',
   apiPost,
   onAskAi: ({ language, code, stdin, lastResult }) => {
    const qCtx = getQuestionContext?.(box) || '';
    onAskAi?.({
     language,
     code,
     stdin,
     lastResult,
     questionContext: qCtx,
    });
   },
  });
 });
}

export function hydrateInteractiveBlocks(
 container,
 { onQuizSignal, onSaveQuiz, onGradeQuiz, onLessonParsed, onOpenNote, onTagClick, onAskCodeHelp, onJumpSession, onAskLogicNode, onCollectModel, onInsertFigureToNote, completedPrereqs = [] } = {}
) {
 if (!container) return;

 // 委托捕获失效的笔记库内嵌图片错误（零内联 onerror）
 const handleBrokenVaultImg = (img) => {
  if (!img || img.tagName !== 'IMG' || !img.closest('.kw-obsidian-embed')) return;
  img.style.display = 'none';
  const cap = img.nextElementSibling;
  if (cap && cap.tagName === 'FIGCAPTION') cap.style.display = 'inline-block';
 };
 if (!container.dataset.kwVaultImgErrBound) {
  container.dataset.kwVaultImgErrBound = '1';
  container.addEventListener('error', (ev) => handleBrokenVaultImg(ev.target), true);
 }
 container.querySelectorAll('.kw-obsidian-embed img').forEach((img) => {
  if (img.complete && img.naturalWidth === 0) handleBrokenVaultImg(img);
 });

 // 双链点击（支持 [[笔记#小标题]] 与本篇 [[#小标题]]）
 container.querySelectorAll('.wikilink').forEach((wl) => {
  if (wl.dataset.bound) return;
  wl.dataset.bound = '1';
  wl.onclick = () => onOpenNote?.(wl.dataset.noteTarget || '', wl.dataset.noteAnchor || '');
 });

 // 内联 #标签 点击互查
 container.querySelectorAll('.kw-inline-tag').forEach((tg) => {
  if (tg.dataset.bound) return;
  tg.dataset.bound = '1';
  tg.onclick = (e) => {
   e.stopPropagation();
   onTagClick?.(tg.dataset.vaultTag || '');
  };
 });

 container.querySelectorAll('.kw-block').forEach((blk) => {
  if (blk.dataset.hydrated) return;
  blk.dataset.hydrated = '1';
  const kind = blk.dataset.kind;
  const raw = blk.dataset.payload || '';

  if (kind === 'stepboard' || kind === 'whiteboard') {
   try {
    mountStepboardWidget(blk, raw, { onCollectModel });
   } catch (err) {
    console.warn(`[kw-widget] failed to mount ${kind} block:`, err);
    blk.innerHTML = `<div class="widget-card"><div class="widget-head"><span class="mono">△ 交互卡片暂未渲染 (${esc(kind)})</span></div><div class="tiny" style="padding:8px 10px;color:var(--ink-2)">该交互块字段格式不完整，已自动降级以保障正文正常阅读。</div></div>`;
   }
   return;
  }

  if (kind === 'mermaid') {
   ensureMermaid().then(async (m) => {
    if (!m) return;
    const cleaned = sanitizeMermaidSource(raw);
    const renderOne = async (code) => {
     const id = 'mmd-' + Math.random().toString(36).slice(2, 9);
     const res = await m.render(id, code);
     return res?.svg || '';
    };
    try {
     let svg = '';
     try {
      svg = await renderOne(cleaned);
     } catch {
      // 二次宽松重试：仅清理节点标签内部可能导致冲突的 HTML 标签与尖括号，绝不破坏 --> / -.-> / ==> 等合法 Mermaid 箭头
      const loose = cleaned
       .replace(/<br\s*\/?>/gi, ' ')
       .replace(/<\/?[a-zA-Z][^>\n]*>/g, '')
       .replace(/"([^"\n]*)"/g, (_, inner) => `"${inner.replace(/[<>]/g, ' ')}"`);
      svg = await renderOne(loose);
     }
     if (svg) {
      const safeSvg = DOMPurify.sanitize(svg, {
       USE_PROFILES: { svg: true, svgFilters: true },
       ADD_TAGS: ['foreignObject'],
      });
      blk.innerHTML = `<div class="widget-card kw-mermaid-card"><div class="widget-head"><span class="mono">⊞ 结构图解</span><button type="button" class="btn sm ghost" data-mmd-toggle-src>源码</button></div><div class="kw-mermaid-svg" style="overflow-x:auto;text-align:center">${safeSvg}</div><pre class="mono tiny kw-mermaid-src hidden" style="margin-top:8px;white-space:pre-wrap">${esc(raw)}</pre></div>`;
      blk.querySelector('[data-mmd-toggle-src]')?.addEventListener('click', (e) => {
       const pre = blk.querySelector('.kw-mermaid-src');
       if (!pre) return;
       pre.classList.toggle('hidden');
       e.currentTarget.textContent = pre.classList.contains('hidden') ? '源码' : '隐藏源码';
      });
     }
    } catch {
     blk.innerHTML = `<div class="widget-card"><div class="widget-head"><span class="mono">⊞ 图表语法待修正</span></div><pre class="mono tiny" style="margin:0;white-space:pre-wrap">${esc(raw)}</pre></div>`;
    }
   });
   return;
  }

  let data = parseLenientBlockJson(raw);
  if ((!data || typeof data !== 'object') && kind === 'quiz') {
   data = extractFallbackQuizData(raw);
  }
  if (!data || typeof data !== 'object') {
   if (kind === 'quiz') {
    const cleanTxt = String(raw || '').replace(/^\s*```[a-z]*\s*|\s*```\s*$/gi, '').trim();
    if (cleanTxt) {
     blk.innerHTML = `<div class="widget-card qa-card is-fallback-quiz">
      <div class="widget-head">
       <span style="display:inline-flex;align-items:center;gap:6px;font-weight:600;color:var(--ink)">${ICONS.modeQuiz}<span>随堂题目检测</span></span>
       <span class="chip">题目格式略有异常，已按原题展示</span>
      </div>
      <div class="qa-stem">${renderMarkdown(cleanTxt)}</div>
     </div>`;
    }
   }
   return;
  }

  try {
  if (kind === 'lesson') {
   onLessonParsed?.(data);
   const toList = (v) => (Array.isArray(v) ? v : typeof v === 'string' && v.trim() ? [v.trim()] : []);
   const main = toList(data.main).map((s, i) => `<li style="margin:4px 0"><span class="mono tiny" style="color:var(--accent)">0${i + 1}.</span> ${renderInlineMath(s)}</li>`).join('');
   const branches = toList(data.branches).map((b) => `<span class="chip">${esc(b)}</span>`).join(' ');
   const parking = toList(data.parking).map((p) => `<span class="chip idea">${esc(p)}</span>`).join(' ');
   blk.innerHTML = `<div class="widget-card">
    <div class="widget-head"><span style="display:inline-flex;align-items:center;gap:6px;font-weight:600;color:var(--ink)">${ICONS.modeTutor}<span>本节学习大纲 · ${esc(data.title || '主线导引')}</span></span><span class="tiny">循序渐进</span></div>
    <ul style="margin:0;padding-left:18px;font-size:14px;line-height:1.7">${main}</ul>
    ${branches ? `<div style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><span class="tiny">拓展支线：</span>${branches}</div>` : ''}
    ${parking ? `<div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><span class="tiny">暂存进阶：</span>${parking}</div>` : ''}
   </div>`;
  } else if (kind === 'quiz') {
   const rawOpts = Array.isArray(data.options) ? data.options : [];
   const opts = rawOpts.map((o) => stripQuizOptionPrefix(o));
   const rawAnsIdx =
    typeof data.answer === 'number'
     ? data.answer
     : /^[A-Ha-h]$/.test(String(data.answer || '').trim())
     ? String(data.answer).trim().toUpperCase().charCodeAt(0) - 65
     : /^\d+$/.test(String(data.answer || '').trim())
     ? Number(String(data.answer).trim())
     : 0;
   const ansIdx = opts.length ? Math.max(0, Math.min(opts.length - 1, rawAnsIdx)) : 0;
   const ansLetter = opts.length ? String.fromCharCode(65 + ansIdx) : '';
   const ansDisplay = opts.length
    ? `${ansLetter}. ${String(opts[ansIdx] ?? '')}`
    : String(data.answer_text ?? data.answer ?? '见下方解析');

   const rawStem = autoFenceQuizCode(data.question || data.stem || '');
   // 生成稳定确定性哈希键，避免对话发送新消息重绘 DOM 时丢失已勾选选项、思路与解析展开态
   const msgHost = blk.closest('[data-mid]');
   const scopeMid = msgHost?.dataset?.mid || blk.closest('[data-pane-sid]')?.dataset?.paneSid || 'quiz';
   const hashSeed = `${scopeMid}|${rawStem}|${opts.join('||')}`;
   let hVal = 2166136261;
   for (let hi = 0; hi < hashSeed.length; hi++) {
    hVal ^= hashSeed.charCodeAt(hi);
    hVal = Math.imul(hVal, 16777619);
   }
   const quizKey = 'qst_' + (hVal >>> 0).toString(36);
   const qid = 'chatq-' + (hVal >>> 0).toString(36);

   if (!window.__kwQuizStates) {
    try {
     window.__kwQuizStates = JSON.parse(localStorage.getItem('kw_quiz_states_v1') || '{}') || {};
    } catch {
     window.__kwQuizStates = {};
    }
   }
   const readQuizState = () => window.__kwQuizStates[quizKey] || null;
   const writeQuizState = (patch) => {
    const prev = window.__kwQuizStates[quizKey] || {};
    window.__kwQuizStates[quizKey] = { ...prev, ...patch, ts: Date.now() };
    try {
     const keys = Object.keys(window.__kwQuizStates);
     if (keys.length > 420) {
      keys
       .sort((a, b) => (window.__kwQuizStates[a]?.ts || 0) - (window.__kwQuizStates[b]?.ts || 0))
       .slice(0, keys.length - 360)
       .forEach((k) => delete window.__kwQuizStates[k]);
     }
     localStorage.setItem('kw_quiz_states_v1', JSON.stringify(window.__kwQuizStates));
    } catch {}
   };

   const stemParsed = opts.length
    ? { html: renderMarkdown(rawStem), blankCount: 0 }
    : renderStemWithInlineBlanks(rawStem, { qid, placeholder: '填入答案' });
   const codeCtx = detectQuestionCodeContext({
    stem: rawStem,
    options: opts,
    concept: data.concept || '',
    language: data.language || data.lang || '',
    starterCode: data.starter_code || data.starterCode || '',
   });
   const codePrecheckHTML = codeCtx.isCodeQuestion
    ? buildCodePrecheckHTML({
      uid: qid,
      lang: codeCtx.lang,
      starterCode: codeCtx.starterCode,
      autoOpen: Boolean(data.starter_code || data.language),
      showAskAi: Boolean(onAskCodeHelp),
     })
    : '';

   blk.innerHTML = `<div class="widget-card qa-card" data-quiz-key="${esc(quizKey)}">
    <div class="widget-head">
     <span style="display:inline-flex;align-items:center;gap:6px;font-weight:600;color:var(--ink)">${ICONS.modeQuiz}<span>随堂题目检测</span></span>
     <span class="tiny">${opts.length ? '选择选项并写下思路后提交（未提交前不剧透）' : '在空位作答并提交查看解析'}</span>
    </div>
    <div class="qa-stem">${stemParsed.html}</div>
    ${
     opts.length
      ? `<div class="quiz-opts">${opts
        .map(
         (o, idx) => `<button type="button" class="quiz-opt" data-idx="${idx}">
         <span class="opt-key">${String.fromCharCode(65 + idx)}</span>
         <span style="flex:1;min-width:0">${renderMarkdown(autoWrapBareOptionLatex(String(o))).replace(/^<p>|<\/p>\s*$/g, '')}</span>
        </button>`
        )
        .join('')}</div>
        <div class="qa-thought-wrap">
         <textarea class="textarea qa-thought-inp" rows="2" data-choice-note placeholder="在此写下你的思路、排除原因或答案说明（也可以只点选上方选项）…"></textarea>
        </div>`
      : stemParsed.blankCount === 0
      ? `<div class="qa-inline-fallback">
         <textarea class="textarea qa-thought-inp" rows="2" data-short-ans placeholder="在此写出你的答案或推导思路，点击确认后核对解答与易错点…"></textarea>
        </div>`
      : ''
    }
    ${codePrecheckHTML}
    <div class="qa-actions-row">
     <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
      <button type="button" class="btn sm primary" data-submit-quiz>确认提交并查看解析</button>
      <div style="display:none;gap:6px" data-self-grade>
       <button type="button" class="btn sm" data-self-ok="1">我做对了</button>
       <button type="button" class="btn sm ghost" data-self-ok="0">记入薄弱点</button>
      </div>
     </div>
     <div style="display:none;gap:6px;flex-wrap:wrap" data-bank-actions>
      <button type="button" class="btn sm ghost" data-save-bank="0">+ 收入题库</button>
      <button type="button" class="btn sm ghost" data-save-bank="1">+ 记入错题本</button>
     </div>
    </div>
    <div class="qa-answer-box" style="display:none" data-sol-box></div>
   </div>`;

   let selectedIdx = -1;
   let lastCorrect = null;
   let lastUserAns = '';
   let gradeSeq = 0;
   let saveBankPromise = null;
   const solBox = blk.querySelector('[data-sol-box]');
   const submitBtn = blk.querySelector('[data-submit-quiz]');
   const selfGrade = blk.querySelector('[data-self-grade]');
   const bankActions = blk.querySelector('[data-bank-actions]');
   const thoughtInp = blk.querySelector('[data-choice-note]');
   const shortAreaEl = blk.querySelector('[data-short-ans]');
   const blankInpEls = Array.from(blk.querySelectorAll('.inline-blank-inp'));

   const getLocalOptionReason = (idx) => {
    if (idx < 0 || !opts.length) return '';
    const letter = String.fromCharCode(65 + idx);
    const mapObj = data.option_reasons || data.wrong_reasons || data.distractor_reasons || null;
    if (Array.isArray(mapObj) && mapObj[idx]) return String(mapObj[idx]).trim();
    if (mapObj && typeof mapObj === 'object') {
     const hit = mapObj[letter] ?? mapObj[letter.toLowerCase()] ?? mapObj[String(idx)];
     if (hit) return String(hit).trim();
    }
    return '';
   };

   const renderWrongCauseSlot = (cause, reason, { loading = false } = {}) => {
    const slotEl = solBox?.querySelector('[data-wrong-cause-slot]');
    if (!slotEl) return;
    if (loading) {
     slotEl.innerHTML = `<div class="qa-wrong-cause-card"><div class="tiny" style="color:var(--ink-2)">正在针对你的作答诊断错因…</div></div>`;
     return;
    }
    const cTrim = String(cause || '').trim();
    const rTrim = String(reason || '').trim();
    if (!cTrim && !rTrim) {
     slotEl.innerHTML = '';
     return;
    }
    slotEl.innerHTML = `<div class="qa-wrong-cause-card">
     <div class="qa-wrong-cause-head">
      <span class="chip warn">错因诊断${cTrim ? ` · ${esc(cTrim)}` : ''}</span>
     </div>
     ${rTrim ? `<div class="qa-wrong-cause-body">${renderInlineMath(rTrim)}</div>` : ''}
    </div>`;
   };

   const runWrongCauseDiagnosis = async ({ userAns, pickedText = '', localReason = '' }) => {
    const mySeq = ++gradeSeq;
    const fallbackReason = opts.length && selectedIdx >= 0
     ? `你选了 ${userAns}${pickedText ? `（${pickedText}）` : ''}，而正确答案是 ${ansLetter}${opts[ansIdx] ? `（${String(opts[ansIdx]).trim()}）` : ''}。${
        localReason || '所选项与题干限定条件或核心概念定义存在偏差，请重点核对下方正确思路与易错点。'
       }`
     : `你填的是“${userAns}”，参考答案是“${ansDisplay}”。可以对照下面的思路，一步步检查条件和推导。`;

    if (!onGradeQuiz && !data.question_id && !data.id) {
     renderWrongCauseSlot(localReason ? '易混选项' : '错因提示', fallbackReason);
     writeQuizState({ gradeCause: localReason ? '易混选项' : '错因提示', gradeReason: fallbackReason, gradedAns: userAns });
     return;
    }

    renderWrongCauseSlot('', '', { loading: true });
    let qId = String(data.question_id || data.id || readQuizState()?.questionId || '').trim();
    if (!qId) {
     qId = (await autoSaveToBank({ skipAttemptRecord: Boolean(onGradeQuiz) })) || '';
    }
    if (mySeq !== gradeSeq || !blk.isConnected) return;

    if (qId && onGradeQuiz) {
     try {
      const reasoningVal = String(thoughtInp?.value || '').trim();
      const gradeRes = await onGradeQuiz({
       question_id: qId,
       answer: userAns,
       reasoning: reasoningVal,
       options: opts,
      });
      if (mySeq !== gradeSeq || !blk.isConnected) return;
      const gCause = String(gradeRes?.cause || '').trim();
      const gReason = String(gradeRes?.cause_reason || gradeRes?.reason || gradeRes?.feedback || '').trim();
      const wrongBtn = blk.querySelector('[data-save-bank="1"]');
      if (wrongBtn && gradeRes?.correct === false) {
       wrongBtn.disabled = true;
       wrongBtn.textContent = '已记入错题本';
      }
      if (!opts.length && typeof gradeRes?.correct === 'boolean') {
       lastCorrect = gradeRes.correct;
       solBox.className = `qa-answer-box ${gradeRes.correct ? 'is-ok' : 'is-warn'}`;
       const headChip = solBox.querySelector('.qa-answer-head .chip');
       if (headChip) {
        headChip.className = `chip ${gradeRes.correct ? 'ok' : 'warn'}`;
        headChip.textContent = gradeRes.correct ? '✓ AI 判分正确' : '△ AI 判分有待完善';
       }
       onQuizSignal?.(gradeRes.correct ? 'quiz_correct' : 'quiz_wrong', data.concept);
      }
      if (gCause || gReason) {
       const finalReason = gReason || fallbackReason;
       writeQuizState({
        questionId: qId,
        gradeCause: gCause,
        gradeReason: finalReason,
        gradedAns: userAns,
        ...(gradeRes?.correct === false ? { savedWrong: true } : {}),
       });
       renderWrongCauseSlot(gCause, finalReason);
       return;
      }
     } catch {}
    }
    if (mySeq !== gradeSeq || !blk.isConnected) return;
    renderWrongCauseSlot(localReason ? '易混选项' : '错因提示', fallbackReason);
    writeQuizState({ gradeCause: localReason ? '易混选项' : '错因提示', gradeReason: fallbackReason, gradedAns: userAns });
   };

   blk.querySelectorAll('.quiz-opt').forEach((btn) => {
    btn.onclick = () => {
     selectedIdx = Number(btn.dataset.idx);
     blk.querySelectorAll('.quiz-opt').forEach((x) => {
      x.classList.toggle('selected', x === btn);
     });
     writeQuizState({ selectedIdx });
    };
   });

   thoughtInp?.addEventListener('input', () => writeQuizState({ choiceNote: thoughtInp.value }));
   shortAreaEl?.addEventListener('input', () => writeQuizState({ shortAns: shortAreaEl.value }));
   blankInpEls.forEach((inp) => {
    inp.addEventListener('input', () => {
     writeQuizState({ blanks: blankInpEls.map((x) => x.value) });
    });
   });

   const doSubmit = (silentRestore = false) => {
    const prevSavedSt = readQuizState();
    if (opts.length) {
     const noteVal = (thoughtInp?.value || '').trim();
     if (selectedIdx < 0) {
      const mLetter = noteVal.match(/^(?:选|答案[:：]?)?\s*([A-Da-d])(?:[\s,，.。:：)|\-]|$)/);
      if (mLetter) selectedIdx = mLetter[1].toUpperCase().charCodeAt(0) - 65;
     }
     if (selectedIdx < 0 && !noteVal) {
      if (!silentRestore) toast('请先点选一个选项，或在输入框写下你的思路后再提交', '△');
      return;
     }
     const ok = selectedIdx === ansIdx;
     lastCorrect = selectedIdx >= 0 ? ok : null;
     const pickedLetter = selectedIdx >= 0 ? String.fromCharCode(65 + selectedIdx) : '';
     const pickedOptText = selectedIdx >= 0 ? String(opts[selectedIdx] ?? '').trim() : '';
     const correctOptText = String(opts[ansIdx] ?? '').trim();
     const localOptReason = getLocalOptionReason(selectedIdx);
     lastUserAns = selectedIdx >= 0 ? pickedLetter : noteVal;
     blk.dataset.answered = '1';

     blk.querySelectorAll('.quiz-opt').forEach((b) => {
      const bIdx = Number(b.dataset.idx);
      b.classList.remove('selected', 'correct', 'wrong');
      if (bIdx === ansIdx) b.classList.add('correct');
      else if (bIdx === selectedIdx && !ok) b.classList.add('wrong');
     });

     const reasonText =
      selectedIdx >= 0
       ? ok
        ? `你选择了 ${pickedLetter}（${pickedOptText}），与正确结论一致。`
        : `你选择了 ${pickedLetter}（${pickedOptText}），但正确答案是 ${ansLetter}（${correctOptText}）。${localOptReason || '关键差异见错因诊断与下方正确思路。'}`
       : '已提交你的文字思路，请对照下方标准答案与正确思路核对。';

     const restoredWrong =
      silentRestore && !ok && prevSavedSt?.gradedAns === lastUserAns && (prevSavedSt.gradeCause || prevSavedSt.gradeReason);

     solBox.style.display = 'block';
     solBox.className = `qa-answer-box ${ok ? 'is-ok' : 'is-warn'}`;
     solBox.innerHTML = buildSolutionBreakdownHTML({
      statusKind: selectedIdx >= 0 ? (ok ? 'ok' : 'wrong') : 'reveal',
      ansDisplay,
      reasonText,
      userAnswer: selectedIdx >= 0 ? `${pickedLetter}. ${pickedOptText}` : lastUserAns,
      userReasoning: noteVal,
      explanation: data.explanation,
      wrongCause: restoredWrong ? prevSavedSt.gradeCause : '',
      wrongReason: restoredWrong ? prevSavedSt.gradeReason : '',
      concept: data.concept || '',
     });
     submitBtn.textContent = '重新核对';
     if (bankActions) bankActions.style.display = 'inline-flex';
     if (!silentRestore) {
      writeQuizState({ selectedIdx, choiceNote: noteVal, submitted: true });
      if (selectedIdx >= 0) {
       onQuizSignal?.(ok ? 'quiz_correct' : 'quiz_wrong', data.concept);
      }
      if (selectedIdx >= 0 && !ok) {
       runWrongCauseDiagnosis({ userAns: pickedLetter, pickedText: pickedOptText, localReason: localOptReason });
      } else {
       autoSaveToBank();
      }
     }
    } else {
     const userVal = blankInpEls.length
      ? blankInpEls.map((x) => x.value.trim()).join(' ; ')
      : (shortAreaEl?.value || '').trim();
     if (!userVal.replace(/[;\s]/g, '')) {
      if (!silentRestore) toast('请先在空缺处填入你的答案或思路后再提交', '△');
      return;
     }
     lastUserAns = userVal;
     const norm = (s) => String(s || '').replace(/\s+/g, '').toLowerCase();
     const expNorm = norm(ansDisplay);
     const gotNorm = norm(userVal);
     const autoOk = Boolean(expNorm && gotNorm && (expNorm === gotNorm || expNorm.split(/[|/;；]/).some((p) => p && p === gotNorm)));
     lastCorrect = autoOk;
     blk.dataset.answered = '1';
     const restoredWrong =
      silentRestore && !autoOk && prevSavedSt?.gradedAns === userVal && (prevSavedSt.gradeCause || prevSavedSt.gradeReason);
     solBox.style.display = 'block';
     solBox.className = `qa-answer-box ${autoOk ? 'is-ok' : 'is-warn'}`;
     solBox.innerHTML = buildSolutionBreakdownHTML({
      statusKind: autoOk ? 'ok' : 'reveal',
      ansDisplay,
      reasonText: autoOk
       ? '你的作答与参考答案一致。'
       : `你的作答为 ${userVal} ，请结合错因诊断与下方正确思路核对细节。`,
      userAnswer: userVal,
      explanation: data.explanation,
      wrongCause: restoredWrong ? prevSavedSt.gradeCause : '',
      wrongReason: restoredWrong ? prevSavedSt.gradeReason : '',
      concept: data.concept || '',
     });
     submitBtn.textContent = '已展开解析';
     if (selfGrade) selfGrade.style.display = 'inline-flex';
     if (bankActions) bankActions.style.display = 'inline-flex';
     if (!silentRestore) {
      writeQuizState({
       shortAns: shortAreaEl?.value || '',
       blanks: blankInpEls.map((x) => x.value),
       submitted: true,
      });
      if (!autoOk) {
       runWrongCauseDiagnosis({ userAns: userVal, pickedText: userVal });
      } else {
       autoSaveToBank();
      }
     }
    }
   };

   const autoSaveToBank = ({ skipAttemptRecord = false } = {}) => {
    const prevSt = readQuizState();
    const knownQid = String(data.question_id || data.id || prevSt?.questionId || '').trim();
    if (!onSaveQuiz) return Promise.resolve(knownQid);
    if (prevSt?.savedBank && knownQid) return Promise.resolve(knownQid);
    if (saveBankPromise) return saveBankPromise;
    const bankBtn = blk.querySelector('[data-save-bank="0"]');
    const delegateToGrade = Boolean(skipAttemptRecord || (onGradeQuiz && lastCorrect === false));
    saveBankPromise = Promise.resolve(
     onSaveQuiz({
      stem: rawStem,
      qtype: opts.length ? 'choice' : stemParsed.blankCount > 0 ? 'blank' : 'short',
      options: opts,
      answer: opts.length ? ansLetter : String(data.answer_text ?? data.answer ?? ''),
      explanation: String(data.explanation || ''),
      concept: String(data.concept || ''),
      user_answer: delegateToGrade ? '' : lastUserAns,
      correct: delegateToGrade ? null : lastCorrect,
      add_to_wrong: delegateToGrade ? false : lastCorrect === false,
      silent: true,
     })
    )
     .then((res) => {
      const qId = String(res?.question?.id || res?.id || knownQid || '').trim();
      writeQuizState({
       savedBank: true,
       ...(qId ? { questionId: qId } : {}),
       ...(!delegateToGrade && lastCorrect === false ? { savedWrong: true } : {}),
      });
      if (bankBtn) {
       bankBtn.disabled = true;
       bankBtn.textContent = '已自动收入题库';
      }
      return qId;
     })
     .catch(() => knownQid)
     .finally(() => {
      saveBankPromise = null;
     });
    return saveBankPromise;
   };

   submitBtn.onclick = () => doSubmit(false);
   blankInpEls.forEach((inp) => {
    inp.addEventListener('keydown', (e) => {
     if (e.key === 'Enter') {
      e.preventDefault();
      doSubmit(false);
     }
    });
   });

   blk.querySelectorAll('[data-self-ok]').forEach((b) => {
    b.onclick = async () => {
     const ok = b.dataset.selfOk === '1';
     lastCorrect = ok;
     writeQuizState({ selfGraded: ok ? '1' : '0' });
     onQuizSignal?.(ok ? 'quiz_correct' : 'quiz_wrong', data.concept);
     if (!ok && onSaveQuiz && !readQuizState()?.savedWrong) {
      selfGrade.innerHTML = '<span class="tiny">正在记入错题本…</span>';
      try {
       await onSaveQuiz({
        stem: rawStem,
        qtype: opts.length ? 'choice' : stemParsed.blankCount > 0 ? 'blank' : 'short',
        options: opts,
        answer: opts.length ? ansLetter : String(data.answer_text ?? data.answer ?? ''),
        explanation: String(data.explanation || ''),
        concept: String(data.concept || ''),
        user_answer: lastUserAns,
        correct: false,
        add_to_wrong: true,
       });
       writeQuizState({ savedWrong: true, savedBank: true });
       const wrongBtn = blk.querySelector('[data-save-bank="1"]');
       if (wrongBtn) {
        wrongBtn.disabled = true;
        wrongBtn.textContent = '已记入错题本';
       }
       selfGrade.innerHTML = '<span class="tiny">已记入错题本</span>';
      } catch {
       selfGrade.innerHTML = '<span class="tiny">已记为薄弱点</span>';
      }
     } else {
      selfGrade.innerHTML = `<span class="tiny">${ok ? '已记录掌握进度' : '已记入错题本'}</span>`;
     }
    };
   });

   if (codeCtx.isCodeQuestion) {
    bindCodePrecheckEvents(blk, {
     getQuestionContext: () => rawStem,
     onAskAi: (payload) => onAskCodeHelp?.(payload),
    });
   }

   blk.querySelectorAll('[data-save-bank]').forEach((b) => {
    b.onclick = async () => {
     const addToWrong = b.dataset.saveBank === '1';
     b.disabled = true;
     try {
      await onSaveQuiz?.({
       stem: rawStem,
       qtype: opts.length ? 'choice' : stemParsed.blankCount > 0 ? 'blank' : 'short',
       options: opts,
       answer: opts.length ? ansLetter : String(data.answer_text ?? data.answer ?? ''),
       explanation: String(data.explanation || ''),
       concept: String(data.concept || ''),
       user_answer: lastUserAns,
       correct: addToWrong ? false : lastCorrect,
       add_to_wrong: addToWrong,
      });
      b.textContent = addToWrong ? '已记入错题本' : '已收入题库';
      writeQuizState(addToWrong ? { savedWrong: true } : { savedBank: true });
     } catch (e) {
      b.disabled = false;
      toast(e?.message || '收录失败', '✕');
     }
    };
   });

   // 自动无感恢复已选选项、已填文字与已展开解析状态（即使后续连续对话重绘也绝不丢失）
   const savedQ = readQuizState();
   if (savedQ) {
    if (typeof savedQ.selectedIdx === 'number' && savedQ.selectedIdx >= 0) {
     selectedIdx = savedQ.selectedIdx;
     blk.querySelectorAll('.quiz-opt').forEach((x) => {
      x.classList.toggle('selected', Number(x.dataset.idx) === selectedIdx);
     });
    }
    if (thoughtInp && typeof savedQ.choiceNote === 'string') thoughtInp.value = savedQ.choiceNote;
    if (shortAreaEl && typeof savedQ.shortAns === 'string') shortAreaEl.value = savedQ.shortAns;
    if (Array.isArray(savedQ.blanks) && blankInpEls.length) {
     blankInpEls.forEach((inp, bi) => {
      if (typeof savedQ.blanks[bi] === 'string') inp.value = savedQ.blanks[bi];
     });
    }
    if (savedQ.submitted) {
     doSubmit(true);
    }
    if (savedQ.selfGraded && selfGrade) {
     const ok = savedQ.selfGraded === '1';
     lastCorrect = ok;
     selfGrade.style.display = 'inline-flex';
     selfGrade.innerHTML = `<span class="tiny">${ok ? '已记录掌握进度' : '已记为薄弱点'}</span>`;
    }
    if (savedQ.savedBank) {
     const sb0 = blk.querySelector('[data-save-bank="0"]');
     if (sb0) { sb0.disabled = true; sb0.textContent = '已收入题库'; }
    }
    if (savedQ.savedWrong) {
     const sb1 = blk.querySelector('[data-save-bank="1"]');
     if (sb1) { sb1.disabled = true; sb1.textContent = '已记入错题本'; }
    }
   }
  } else if (kind === 'plot') {
   mountPlotWidget(blk, data);
  } else if (kind === 'figure') {
   mountFigureWidget(blk, data, { onInsertFigureToNote });
  } else if (kind === 'feynman') {
   const toStrList = (v) => (Array.isArray(v) ? v : typeof v === 'string' && v.trim() ? [v.trim()] : []);
   const rightList = toStrList(data.right);
   const missingList = toStrList(data.missing ?? data.gaps);
   const wrongList = toStrList(data.wrong);
   const nextItems = Array.isArray(data.next) ? data.next.map((x) => String(x || '').trim()).filter(Boolean).join('；') : String(data.next || '').trim();
   const followupText = String(data.followup || nextItems || '').trim();
   blk.innerHTML = `<div class="widget-card">
    <div class="widget-head"><span class="mono">⇄ 费曼反演评估</span></div>
    <div class="grid-3" style="gap:10px;font-size:13px">
     <div><div class="chip ok" style="margin-bottom:6px">表述准确</div>${rightList.map((x) => `<div>· ${esc(x)}</div>`).join('')}</div>
     <div><div class="chip warn" style="margin-bottom:6px">关键遗漏</div>${missingList.map((x) => `<div>· ${esc(x)}</div>`).join('')}</div>
     <div><div class="chip err" style="margin-bottom:6px">概念偏差</div>${wrongList.map((x) => `<div>· ${esc(x)}</div>`).join('')}</div>
    </div>
    ${followupText ? `<div style="margin-top:10px;padding-top:8px;border-top:1px solid var(--line);font-size:13.5px"><b>追问：</b>${esc(followupText)}</div>` : ''}
   </div>`;
  } else if (kind === 'prereq') {
   const missing = String(data.missing || '核心前置基础').trim();
   const curTopic = String(data.current_topic || '').trim();
   const reason = String(data.reason || `先把 ${missing} 补牢，再继续当前主线会顺畅很多。`).trim();
   const estMin = Math.max(2, Math.min(30, Number(data.estimated_min || 5)));
   const promptTxt = String(
    data.prompt || `请先带我从零巩固前置概念 ${missing}，用具体小例子讲清核心规律并配 1 道小测，巩固完我再回到 ${curTopic || '主线'}。`
   ).trim();
   const normDoneSet = new Set(
    (Array.isArray(completedPrereqs) ? completedPrereqs : Array.from(completedPrereqs || []))
     .map((x) => String(x || '').trim().toLowerCase())
     .filter(Boolean)
   );
   const isDone = normDoneSet.has(missing.toLowerCase());
   blk.innerHTML = isDone
    ? `<div class="widget-card kw-prereq-card is-completed">
       <div class="widget-head">
        <span class="mono">✓ 前置知识巩固</span>
        <span class="chip ok">✓ 已巩固</span>
       </div>
       <div class="kw-prereq-body">
        <div class="kw-prereq-title">前置概念 <b>${esc(missing)}</b> 已完成巩固</div>
        <div class="kw-prereq-reason">已完成前置巩固，可继续顺畅推进当前主线。</div>
       </div>
       <div class="kw-prereq-acts">
        <button type="button" class="btn sm ghost" data-start-prereq-sess="1" data-prereq-missing="${esc(missing)}" data-prereq-topic="${esc(curTopic)}" data-prereq-reason="${esc(reason)}" data-prereq-prompt="${esc(promptTxt)}">再次巩固 ${esc(missing)} →</button>
       </div>
      </div>`
    : `<div class="widget-card kw-prereq-card">
       <div class="widget-head">
        <span class="mono">◎ 前置知识巩固建议</span>
        <span class="chip warn">约 ${estMin} 分钟</span>
       </div>
       <div class="kw-prereq-body">
        <div class="kw-prereq-title">发现前置概念 <b>${esc(missing)}</b> 还不够稳</div>
        <div class="kw-prereq-reason">${renderInlineMath(reason)}</div>
       </div>
       <div class="kw-prereq-acts">
        <button type="button" class="btn sm primary" data-start-prereq-sess="1" data-prereq-missing="${esc(missing)}" data-prereq-topic="${esc(curTopic)}" data-prereq-reason="${esc(reason)}" data-prereq-prompt="${esc(promptTxt)}">开新会话先巩固 ${esc(missing)} →</button>
        <button type="button" class="btn sm ghost" data-dismiss-prereq="1">暂不开新会话，继续当前聊</button>
       </div>
      </div>`;
  } else if (kind === 'logicdag') {
   mountNoteLogicDagWidget(blk, data, { onJumpSession, onAskLogicNode });
  }
  } catch (err) {
   console.warn(`[kw-widget] failed to mount ${kind} block:`, err);
   blk.innerHTML = `<div class="widget-card"><div class="widget-head"><span class="mono">△ 交互卡片暂未渲染 (${esc(kind)})</span></div><div class="tiny" style="padding:8px 10px;color:var(--ink-2)">该交互块字段格式不完整，已自动降级以保障正文正常阅读。</div></div>`;
  }
 });
}

/* ==================== 分步白板图解引擎（借鉴 vibe-learning，零 JSON 转义崩溃 + SVG 净化 + ID 隔离） ==================== */
let _sbUidCounter = 0;

function parseStepboardPayload(raw) {
 const src = String(raw || '').trim();
 if (!src) return null;
 if (src.startsWith('{')) {
  try {
   const j = JSON.parse(src);
   if (j && Array.isArray(j.steps) && j.steps.some((x) => typeof x?.svg === 'string' && /<svg[\s>]/i.test(x.svg))) {
    const frameSvgs = j.steps.map((x) => String(x?.svg || '').trim()).filter((s) => /<svg[\s>]/i.test(s));
    const stepList = j.steps.map((x, i) => String(x?.say || x?.md || x?.title || `第 ${i + 1} 步`)).slice(0, frameSvgs.length);
    return {
     title: String(j.title || '分步白板图解').trim(),
     alt: String(j.alt || '').trim(),
     steps: stepList,
     svg: frameSvgs[0] || '',
     frames: frameSvgs,
    };
   }
   if (j && typeof j.svg === 'string' && /<svg[\s>]/i.test(j.svg)) {
    const stepList = Array.isArray(j.steps)
     ? j.steps.map((x) => (typeof x === 'string' ? x : String(x?.say || x?.md || x?.title || ''))).filter(Boolean)
     : [];
    return {
     title: String(j.title || '分步白板图解').trim(),
     alt: String(j.alt || '').trim(),
     steps: stepList,
     svg: j.svg.trim(),
     frames: [],
    };
   }
  } catch {}
 }
 const allSvgs = src.match(/<svg[\s>][\s\S]*?<\/svg>/gi) || [];
 let svgStart = src.search(/<svg[\s>]/i);
 let header = '';
 let svg = '';
 let frames = [];
 if (allSvgs.length >= 2) {
  header = src.slice(0, svgStart);
  frames = allSvgs.map((s) => s.trim());
  svg = frames[0];
 } else if (svgStart >= 0) {
  header = src.slice(0, svgStart);
  const svgEnd = src.toLowerCase().lastIndexOf('</svg>');
  svg = svgEnd >= svgStart ? src.slice(svgStart, svgEnd + 6) : src.slice(svgStart) + '</svg>';
 } else {
  // 容错：部分轻量模型会省略外层 <svg> 标签，直接写 viewBox="..." + <circle>/<rect>/<g> 等内部元素
  const innerIdx = src.search(/<(?:defs|g|rect|circle|ellipse|path|line|polyline|polygon|text)\b/i);
  if (innerIdx < 0) return null;
  header = src.slice(0, innerIdx);
  const vbM = header.match(/viewBox\s*=\s*["']([^"']+)["']/i);
  const vb = vbM ? vbM[1].trim() : '0 0 650 400';
  svg = `<svg viewBox="${vb}">\n${src.slice(innerIdx).replace(/<\/svg>\s*$/i, '').trim()}\n</svg>`;
 }
 const tm = header.match(/(?:^|\n)\s*title\s*[:：]\s*([^\n]+)/i);
 const am = header.match(/(?:^|\n)\s*alt\s*[:：]\s*([^\n]+)/i);
 const sm = header.match(/(?:^|\n)\s*steps\s*[:：]\s*([^\n]+)/i);
 let steps = [];
 if (sm) {
  const sVal = sm[1].trim();
  if (/^\d+$/.test(sVal)) {
   const n = Math.min(12, Math.max(1, parseInt(sVal, 10)));
   steps = Array.from({ length: n }, (_, i) => `第 ${i + 1} 步`);
  } else {
   steps = sVal
    .split(/\s*\|\s*/)
    .map((s) => s.trim())
    .filter(Boolean);
  }
 }
 return {
  title: (tm ? tm[1].trim() : '分步白板图解').slice(0, 60),
  alt: (am ? am[1].trim() : '').slice(0, 180),
  steps,
  svg: svg.trim(),
  frames,
 };
}

function sanitizeStepboardSvg(svgRaw, uid) {
 const trimmed = String(svgRaw || '').trim();
 if (!trimmed || trimmed.length > 48000 || !/^<svg[\s>]/i.test(trimmed)) return '';
 const clean = DOMPurify.sanitize(trimmed, {
  USE_PROFILES: { svg: true, svgFilters: true },
  FORBID_TAGS: ['script', 'style', 'foreignObject', 'image', 'a', 'iframe', 'object', 'embed', 'animate', 'set'],
  FORBID_ATTR: ['onload', 'onerror', 'onclick', 'onmouseover', 'onfocus', 'onblur'],
  ADD_ATTR: [
   'data-step', 'data-say', 'viewBox', 'preserveAspectRatio', 'style',
   'marker-end', 'marker-start', 'marker-mid', 'refX', 'refY',
   'markerWidth', 'markerHeight', 'markerUnits', 'orient', 'stroke-dasharray', 'stroke-dashoffset',
   'stroke-linecap', 'stroke-linejoin', 'stroke-opacity', 'fill-opacity', 'fill-rule', 'clip-rule',
   'text-anchor', 'dominant-baseline', 'font-size', 'font-weight', 'font-style', 'font-family',
   'letter-spacing', 'opacity', 'rx', 'ry', 'dx', 'dy', 'transform',
  ],
 });
 if (!clean || !/<svg[\s>]/i.test(clean)) return '';
 const wrap = document.createElement('div');
 wrap.innerHTML = clean;
 const svgEl = wrap.querySelector('svg');
 if (!svgEl) return '';

 if (!svgEl.getAttribute('viewBox')) {
  const w = parseFloat(svgEl.getAttribute('width')) || 600;
  const h = parseFloat(svgEl.getAttribute('height')) || 340;
  svgEl.setAttribute('viewBox', `0 0 ${Math.max(240, Math.round(w))} ${Math.max(160, Math.round(h))}`);
 }
 svgEl.removeAttribute('width');
 svgEl.removeAttribute('height');
 svgEl.setAttribute('preserveAspectRatio', 'xMidYMid meet');

 // 收集并隔离所有内部 id（包含根 <svg> 与全部子节点，防止多张白板图互相串色或箭头消失）
 const allSvgEls = [svgEl, ...svgEl.querySelectorAll('*')];
 const idMap = new Map();
 allSvgEls.forEach((el) => {
  const oldId = el.getAttribute('id');
  if (!oldId) return;
  const nextId = `kwsb_${uid}_${oldId.replace(/[^a-zA-Z0-9_-]/g, '_')}`;
  idMap.set(oldId, nextId);
  el.setAttribute('id', nextId);
 });

 const _SAFE_LOCAL_SVG_URL_RE = /^url\(#kwsb_[A-Za-z0-9_-]+\)$/;

 const sanitizeSvgUrlValue = (val) => {
  const stripped = String(val || '').replace(/\/\*[\s\S]*?\*\//g, '');
  if (/\\|javascript\s*:|vbscript\s*:|expression\s*\(|(?:-webkit-)?image-set\s*\(/i.test(stripped)) return '';
  let unsafe = false;
  const rewritten = stripped.replace(/url\s*\(([^)]*)\)/gi, (_full, rawArg) => {
   const inner = String(rawArg || '').trim().replace(/^(['"])([\s\S]*)\1$/, '$2').trim();
   if (!inner.startsWith('#')) {
    unsafe = true;
    return '';
   }
   const refId = inner.slice(1);
   const mapped = idMap.get(refId);
   if (!mapped) {
    unsafe = true;
    return '';
   }
   const candidate = `url(#${mapped})`;
   if (!_SAFE_LOCAL_SVG_URL_RE.test(candidate)) {
    unsafe = true;
    return '';
   }
   return candidate;
  });
  if (unsafe) return '';
  const withoutSafeUrls = rewritten.replace(/url\(#kwsb_[A-Za-z0-9_-]+\)/g, '');
  if (/url\s*\(/i.test(withoutSafeUrls)) return '';
  return rewritten.trim();
 };

 const KNOWN_SVG_VARS = new Set([
  '--ink', '--ink-2', '--ink-3', '--bg', '--bg-elev', '--bg-subtle', '--line', '--line-2',
  '--sheet', '--paper', '--rule', '--code-bg', '--accent', '--accent-soft', '--accent-ink',
  '--marker', '--marker-ink', '--marker-soft', '--warn', '--ok', '--ok-soft',
  '--err', '--danger', '--danger-soft', '--r-causes', '--r-causes-soft',
  '--r-contrast', '--r-contrast-soft', '--r-contains', '--r-isa', '--r-needs',
  '--r-extends', '--r-example',
 ]);

 const normalizeSvgVars = (val, { isText = false, isStroke = false } = {}) =>
  String(val || '').replace(/var\(\s*(--[a-zA-Z0-9_-]+)\s*(?:,[^)]+)?\)/g, (full, vName) => {
   if (KNOWN_SVG_VARS.has(vName)) return full;
   const low = vName.toLowerCase();
   if (isText) {
    if (/err|red|danger|contrast/.test(low)) return 'var(--r-contrast)';
    if (/ok|green|good/.test(low)) return 'var(--ok)';
    if (/accent|blue|primary/.test(low)) return 'var(--accent)';
    if (/warn|orange|cause/.test(low)) return 'var(--r-causes)';
    return 'var(--ink)';
   }
   if (isStroke) {
    if (/err|red|danger|contrast/.test(low)) return 'var(--r-contrast)';
    if (/warn|yellow|mark|gold/.test(low)) return 'var(--marker)';
    if (/ok|green/.test(low)) return 'var(--ok)';
    if (/accent|blue|primary/.test(low)) return 'var(--accent)';
    return 'var(--rule)';
   }
   if (/err|red|danger|contrast/.test(low)) return 'var(--r-contrast-soft)';
   if (/warn|yellow|mark|gold|high/.test(low)) return 'var(--marker-soft)';
   if (/ok|green/.test(low)) return 'var(--ok-soft)';
   if (/cause|orange/.test(low)) return 'var(--r-causes-soft)';
   if (/accent|blue|primary/.test(low)) return 'var(--accent-soft)';
   return 'var(--paper)';
  });

 allSvgEls.forEach((el) => {
  const tag = (el.tagName || '').toLowerCase();
  const isTextEl = tag === 'text' || tag === 'tspan';
  for (const attr of Array.from(el.attributes)) {
   const n = attr.name.toLowerCase();
   const v = attr.value || '';
   if (n.startsWith('on')) {
    el.removeAttribute(attr.name);
    continue;
   }
   if (n === 'href' || n === 'xlink:href') {
    if (!v.startsWith('#')) {
     el.removeAttribute(attr.name);
    } else {
     const ref = v.slice(1);
     if (idMap.has(ref)) el.setAttribute(attr.name, `#${idMap.get(ref)}`);
     else el.removeAttribute(attr.name);
    }
    continue;
   }
   let curVal = v;
   if (/url\s*\(|(?:-webkit-)?image-set\s*\(/i.test(curVal) || /\\|\/\*|javascript\s*:|vbscript\s*:|expression\s*\(/i.test(curVal)) {
    const fixed = sanitizeSvgUrlValue(curVal);
    if (!fixed) {
     el.removeAttribute(attr.name);
     continue;
    }
    curVal = fixed;
    el.setAttribute(attr.name, curVal);
   }
   if ((n === 'fill' || n === 'stroke' || n === 'style') && curVal.includes('var(--')) {
    const fixedV = normalizeSvgVars(curVal, { isText: isTextEl, isStroke: n === 'stroke' });
    if (fixedV !== curVal) el.setAttribute(attr.name, fixedV);
   }
   if (isTextEl && n === 'fill' && /^(?:black|#000(?:000)?|rgb\(\s*0\s*,\s*0\s*,\s*0\s*\))$/i.test(curVal.trim())) {
    el.setAttribute('fill', 'var(--ink)');
   }
  }
  // 防黑块护栏：SVG 中 <path>/<polyline>/<circle>/<rect> 若只写了 stroke 而漏写 fill，浏览器默认会填纯黑 #000
  const hasFillAttr = el.hasAttribute('fill') || /\bfill\s*:/i.test(el.getAttribute('style') || '');
  const hasStrokeAttr = el.hasAttribute('stroke') || /\bstroke\s*:/i.test(el.getAttribute('style') || '');
  if (!hasFillAttr && hasStrokeAttr && ['path', 'polyline', 'line', 'circle', 'ellipse', 'rect', 'polygon'].includes(tag)) {
   el.setAttribute('fill', 'none');
  }
 });

 return svgEl.outerHTML;
}

function getSvgRootBox(el, svgEl) {
 try {
  if (!el || typeof el.getBBox !== 'function') return null;
  const b = el.getBBox();
  if (!b || !Number.isFinite(b.width) || (b.width === 0 && b.height === 0)) return null;
  const ctm = typeof el.getCTM === 'function' ? el.getCTM() : null;
  const rctm = typeof svgEl?.getCTM === 'function' ? svgEl.getCTM() : null;
  if (ctm && rctm) {
   const m = rctm.inverse().multiply(ctm);
   const pts = [
    [b.x, b.y],
    [b.x + b.width, b.y],
    [b.x, b.y + b.height],
    [b.x + b.width, b.y + b.height],
   ].map(([px, py]) => [m.a * px + m.c * py + m.e, m.b * px + m.d * py + m.f]);
   const xs = pts.map((p) => p[0]);
   const ys = pts.map((p) => p[1]);
   const minX = Math.min(...xs);
   const maxX = Math.max(...xs);
   const minY = Math.min(...ys);
   const maxY = Math.max(...ys);
   return { x: minX, y: minY, w: maxX - minX, h: maxY - minY, right: maxX, bottom: maxY };
  }
  return { x: b.x, y: b.y, w: b.width, h: b.height, right: b.x + b.width, bottom: b.y + b.height };
 } catch {
  return null;
 }
}

function nudgeSvgEl(el, dx, dy) {
 if (!el || (!dx && !dy)) return;
 const prev = (el.getAttribute('transform') || '').trim();
 const add = `translate(${Math.round(dx * 10) / 10} ${Math.round(dy * 10) / 10})`;
 el.setAttribute('transform', prev ? `${add} ${prev}` : add);
}

function getElementStepRange(el, svgEl) {
 let cur = el;
 let from = 1;
 let to = Infinity;
 let explicitEnd = false;
 while (cur && cur !== svgEl) {
  const ds = cur.getAttribute?.('data-step');
  if (ds) {
   const m = /^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$/.exec(ds);
   if (m) {
    from = Math.max(from, parseInt(m[1], 10));
    if (m[2] != null) {
     to = Math.min(to, parseInt(m[2], 10));
     explicitEnd = true;
    }
   }
  }
  const autoU = parseInt(cur.getAttribute?.('data-auto-until') || '', 10);
  if (Number.isFinite(autoU) && autoU > 0) {
   to = Math.min(to, autoU);
  }
  cur = cur.parentElement;
 }
 return { from, to, explicitEnd };
}

function rectIntersectArea(a, b, padX = 0, padY = 0) {
 const ox = Math.min(a.right + padX, b.right + padX) - Math.max(a.x - padX, b.x - padX);
 const oy = Math.min(a.bottom + padY, b.bottom + padY) - Math.max(a.y - padY, b.y - padY);
 return ox > 0 && oy > 0 ? { ox, oy, area: ox * oy } : null;
}

/**
 * 确定性 SVG 防文字堆叠与自动退场引擎（基于浏览器真实 getBBox）：
 * 1) 左画右讲隔离带守卫：左区图形/标签越界侵入右区 [data-say] 时，自动将右区整体右移留出 32px 隔离带；
 * 2) 右区 [data-say] 纵向自动顺排：绝不出现上下段落重叠；
 * 3) 跨步覆盖自动退场：若后一步新加文字或实心图形直接压在早先步骤的浮动标注上，自动给旧标注设置 data-auto-until，
 *    让旧标注在原图被新步骤改写时平滑退场，不再惨烈堆叠在一起；
 * 4) 同屏文字防碰撞松弛：同一时刻可见的两个浮动文字若仍重叠，迭代轻推错开（并保护框内文字不出框）；
 * 5) 浮动文字底色描边光晕 + getBBox 自动扩边 viewBox，杜绝线条穿字与边缘裁切。
 */
function resolveStepboardLayout(svgEl) {
 if (!svgEl || typeof svgEl.getBBox !== 'function') return;
 if (svgEl.dataset.kwLayoutSolved === '1') return;
 svgEl.dataset.kwLayoutSolved = '1';

 const hidden = Array.from(svgEl.querySelectorAll('.kw-sb-off'));
 hidden.forEach((el) => el.classList.remove('kw-sb-off'));

 try {
  const inDefs = (el) => Boolean(el.closest('defs, marker, clipPath, mask'));

  // 0) 误写单页区间（data-step="1-1"/"2-2"/"3-3"）自动修复为累积显示：
  // 若模型误把整步内容组（含文字或实心图形，非纯 fill="none" 聚光圈）都标成 N-N，
  // 且该组内的实体卡片/文字与后续步骤的实体卡片/文字在空间上互不重叠（排除跨步连线箭头撑大的外框），
  // 自动修复为累积常显 data-step="N"，防止翻到终页时前面步骤全部变空白！
  const getSolidContentBoxes = (rootEl) => {
   const out = [];
   const nodes = ['rect', 'circle', 'ellipse', 'polygon', 'text'].includes(rootEl.tagName.toLowerCase())
    ? [rootEl]
    : Array.from(rootEl.querySelectorAll('rect, circle, ellipse, polygon, text'));
   for (const nd of nodes) {
    if (inDefs(nd)) continue;
    const tg = nd.tagName.toLowerCase();
    if (tg !== 'text') {
     const fa = (nd.getAttribute('fill') || '').trim().toLowerCase();
     const sa = (nd.getAttribute('style') || '').toLowerCase();
     if (fa === 'none' || fa === 'transparent' || /\bfill\s*:\s*(?:none|transparent)\b/.test(sa)) continue;
    } else if (!String(nd.textContent || '').trim()) {
     continue;
    }
    const nb = getSvgRootBox(nd, svgEl);
    if (nb && nb.w > 2 && nb.h > 2) out.push(nb);
   }
   return out;
  };
  const rawStepEls = Array.from(svgEl.querySelectorAll('[data-step]')).filter((el) => !inDefs(el) && !el.closest('[data-say]'));
  const parsedStepMeta = rawStepEls
   .map((el) => {
    const m = /^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$/.exec(el.getAttribute('data-step') || '');
    if (!m) return null;
    const from = parseInt(m[1], 10);
    const to = m[2] != null ? parseInt(m[2], 10) : Infinity;
    const boxes = getSolidContentBoxes(el);
    return { el, from, to, boxes, hasContent: boxes.length > 0 };
   })
   .filter((x) => x && x.hasContent);

  const maxDetectedStep = parsedStepMeta.reduce((acc, x) => Math.max(acc, x.from, Number.isFinite(x.to) ? x.to : 0), 1);
  for (const item of parsedStepMeta) {
   if (item.from !== item.to || item.from >= maxDetectedStep) continue;
   const overlapsLater = parsedStepMeta.some((other) => {
    if (other === item || other.from <= item.from) return false;
    for (const b1 of item.boxes) {
     const a1 = Math.max(1, b1.w * b1.h);
     for (const b2 of other.boxes) {
      const hit = rectIntersectArea(b1, b2, 0, 0);
      if (!hit) continue;
      const a2 = Math.max(1, b2.w * b2.h);
      if (hit.area / Math.min(a1, a2) >= 0.30) return true;
     }
    }
    return false;
   });
   if (!overlapsLater) {
    if (item.from <= 1) {
     item.el.removeAttribute('data-step');
    } else {
     item.el.setAttribute('data-step', String(item.from));
    }
    item.to = Infinity;
   }
  }

  // 1) 右区 [data-say] 水平隔离带 + 纵向顺排
  const sayEls = Array.from(svgEl.querySelectorAll('[data-say]'))
   .filter((el) => !inDefs(el))
   .sort((a, b) => (parseInt(a.getAttribute('data-say') || '0', 10) || 0) - (parseInt(b.getAttribute('data-say') || '0', 10) || 0));

  if (sayEls.length) {
   const sayBoxes = sayEls.map((el) => ({ el, bb: getSvgRootBox(el, svgEl) })).filter((x) => x.bb);
   if (sayBoxes.length) {
    const sayMinX = Math.min(...sayBoxes.map((x) => x.bb.x));
    const nonSayEls = Array.from(svgEl.querySelectorAll('text, rect, circle, ellipse, path, polygon, polyline, line')).filter(
     (el) => !inDefs(el) && !el.closest('[data-say]')
    );
    let leftMaxX = -Infinity;
    let leftMinX = Infinity;
    for (const el of nonSayEls) {
     const bb = getSvgRootBox(el, svgEl);
     if (!bb || bb.w > 520) continue; // 跳过整张画布背景框
     if (bb.x < sayMinX + 40) {
      leftMaxX = Math.max(leftMaxX, bb.right);
      leftMinX = Math.min(leftMinX, bb.x);
     }
    }
    if (sayMinX >= 220 && leftMinX < sayMinX - 40 && leftMaxX > sayMinX - 28) {
     const shiftX = Math.min(260, Math.ceil(leftMaxX + 32 - sayMinX));
     if (shiftX > 0) {
      sayBoxes.forEach((x) => nudgeSvgEl(x.el, shiftX, 0));
     }
    }
    let prevBottom = -Infinity;
    for (const item of sayBoxes) {
     const bb = getSvgRootBox(item.el, svgEl);
     if (!bb) continue;
     if (bb.y < prevBottom + 14) {
      const dy = Math.ceil(prevBottom + 16 - bb.y);
      nudgeSvgEl(item.el, 0, dy);
      prevBottom = bb.bottom + dy;
     } else {
      prevBottom = bb.bottom;
     }
    }
   }
  }

  // 2) 收集非 [data-say] 的文字与实心图形（判断文字是在框内还是浮动标注）
  const filledShapes = Array.from(svgEl.querySelectorAll('rect, circle, ellipse, polygon'))
   .filter((el) => {
    if (inDefs(el) || el.closest('[data-say]')) return false;
    const fillAttr = (el.getAttribute('fill') || '').trim().toLowerCase();
    const styleAttr = (el.getAttribute('style') || '').toLowerCase();
    if (fillAttr === 'none' || fillAttr === 'transparent') return false;
    if (/\bfill\s*:\s*(?:none|transparent)\b/.test(styleAttr)) return false;
    const bb = getSvgRootBox(el, svgEl);
    if (!bb || bb.w < 16 || bb.h < 14 || (bb.w > 520 && bb.h > 260)) return false;
    return true;
   })
   .map((el) => ({ el, bb: getSvgRootBox(el, svgEl), range: getElementStepRange(el, svgEl) }))
   .filter((s) => s.bb);

  const textItems = Array.from(svgEl.querySelectorAll('text'))
   .filter((el) => !inDefs(el) && !el.closest('[data-say]') && String(el.textContent || '').trim())
   .map((el) => {
    const bb = getSvgRootBox(el, svgEl);
    const range = getElementStepRange(el, svgEl);
    let insideBox = null;
    if (bb) {
     const cx = bb.x + bb.w * 0.5;
     const cy = bb.y + bb.h * 0.5;
     for (const sh of filledShapes) {
      if (sh.range.from === range.from && cx >= sh.bb.x - 4 && cx <= sh.bb.right + 4 && cy >= sh.bb.y - 4 && cy <= sh.bb.bottom + 4) {
       insideBox = sh;
       break;
      }
     }
    }
    return { el, bb, range, insideBox, shiftedY: 0 };
   })
   .filter((t) => t.bb);

  // 3a) 分组级跨步覆盖自动退场（专治 AI 在同一画布反复堆叠整张大卡片却忘记写 data-step="k-k" 的痛点）：
  // 若后一步的 <g data-step="k">（含实心底板与文字）覆盖了早一步 <g data-step="j"> 面积 >= 48% 且文字区域重叠，
  // 自动将整组早先卡片标记 data-auto-until="k-1"，翻到后一步时旧整卡平滑退场，彻底杜绝前后多步文字糊成一团！
  const stepGroups = Array.from(svgEl.querySelectorAll('g[data-step]'))
   .filter((g) => !inDefs(g) && !g.closest('[data-say]'))
   .map((g) => {
    const range = getElementStepRange(g, svgEl);
    const bb = getSvgRootBox(g, svgEl);
    const hasText = g.querySelectorAll('text').length > 0;
    const filledPanelBoxes = [];
    Array.from(g.querySelectorAll('rect, polygon, ellipse, circle')).forEach((sh) => {
     const fa = (sh.getAttribute('fill') || '').trim().toLowerCase();
     const sa = (sh.getAttribute('style') || '').toLowerCase();
     const opAttr = parseFloat(sh.getAttribute('fill-opacity') || '');
     if (fa === 'none' || fa === 'transparent' || /\bfill\s*:\s*(?:none|transparent)\b/.test(sa)) return;
     if (Number.isFinite(opAttr) && opAttr < 0.25) return;
     const sb = getSvgRootBox(sh, svgEl);
     if (sb && sb.w >= 80 && sb.h >= 40) filledPanelBoxes.push(sb);
    });
    return { g, range, bb, hasText, hasFilledPanel: filledPanelBoxes.length > 0, filledPanelBoxes };
   })
   .filter((x) => x.bb && x.hasText);

  for (const oldG of stepGroups) {
   if (oldG.range.explicitEnd) continue;
   const areaOld = Math.max(1, oldG.bb.w * oldG.bb.h);
   let retireAt = Infinity;
   for (const newG of stepGroups) {
    if (newG === oldG || newG.range.from <= oldG.range.from) continue;
    // 仅当后一步自身拥有不透明实心底板且该底板真实覆盖早步时才触发退场；空心高亮框/虚线框/箭头绝不吞掉底层步骤
    if (!newG.hasFilledPanel) continue;
    if (oldG.g.contains(newG.g) || newG.g.contains(oldG.g)) continue;
    const realCovered = newG.filledPanelBoxes.some((pb) => {
     const hit = rectIntersectArea(oldG.bb, pb, 0, 0);
     if (!hit) return false;
     const panelArea = Math.max(1, pb.w * pb.h);
     return hit.area / Math.min(areaOld, panelArea) >= 0.48;
    });
    if (realCovered) {
     retireAt = Math.min(retireAt, newG.range.from - 1);
    }
   }
   if (Number.isFinite(retireAt) && retireAt >= oldG.range.from) {
    oldG.g.setAttribute('data-auto-until', String(retireAt));
    oldG.range.to = Math.min(oldG.range.to, retireAt);
   }
  }

  // 同步刷新各元素经过分组退场后的有效生命区间
  for (const t of textItems) t.range = getElementStepRange(t.el, svgEl);
  for (const sh of filledShapes) sh.range = getElementStepRange(sh.el, svgEl);

  // 3b) 跨步元素级覆盖自动退场：若后一步新元素/大卡片直接压在早先步骤的标注（含早步小卡片内文字）上，让旧元素平滑退场
  for (const oldT of textItems) {
   if (oldT.range.explicitEnd) continue;
   const areaOld = Math.max(1, oldT.bb.w * oldT.bb.h);
   let retireAt = oldT.range.to;
   for (const newT of textItems) {
    if (newT === oldT || newT.range.from <= oldT.range.from) continue;
    if (newT.range.from > retireAt) continue;
    const hit = rectIntersectArea(oldT.bb, newT.bb, 2, 1);
    if (!hit) continue;
    const areaNew = Math.max(1, newT.bb.w * newT.bb.h);
    if (hit.area / Math.min(areaOld, areaNew) >= 0.28) {
     retireAt = Math.min(retireAt, newT.range.from - 1);
    }
   }
   for (const sh of filledShapes) {
    if (sh.range.from <= oldT.range.from || sh.range.from > retireAt) continue;
    const hit = rectIntersectArea(oldT.bb, sh.bb, 1, 1);
    if (hit && hit.area / areaOld >= 0.30) {
     retireAt = Math.min(retireAt, sh.range.from - 1);
    }
   }
   if (Number.isFinite(retireAt) && retireAt >= oldT.range.from && retireAt < oldT.range.to) {
    oldT.el.setAttribute('data-auto-until', String(retireAt));
    oldT.range.to = retireAt;
    // 若该旧文字在早一步的小框内，且被后一步更大的卡片盖住，连同它的小框一起平滑退场，避免残留孤立空框
    if (oldT.insideBox && !oldT.insideBox.range.explicitEnd && oldT.insideBox.range.from === oldT.range.from) {
     const boxCovered = filledShapes.some(
      (sh) =>
       sh.range.from === retireAt + 1 &&
       sh.bb.w * sh.bb.h > oldT.insideBox.bb.w * oldT.insideBox.bb.h * 0.8 &&
       (rectIntersectArea(oldT.insideBox.bb, sh.bb)?.area || 0) / Math.max(1, oldT.insideBox.bb.w * oldT.insideBox.bb.h) >= 0.35
     );
     if (boxCovered) {
      oldT.insideBox.el.setAttribute('data-auto-until', String(retireAt));
      oldT.insideBox.range.to = Math.min(oldT.insideBox.range.to, retireAt);
     }
    }
   }
  }

  // 4) 同屏可见文字 2D 防碰撞松弛（最多 14 轮，保护框内文字不移出框）
  for (let pass = 0; pass < 14; pass++) {
   let movedAny = false;
   for (let i = 0; i < textItems.length; i++) {
    const a = textItems[i];
    for (let j = i + 1; j < textItems.length; j++) {
     const b = textItems[j];
     // 仅处理会在同一页同时出现的文字对
     if (Math.max(a.range.from, b.range.from) > Math.min(a.range.to, b.range.to)) continue;
     // 同一框内的多行文案轻度贴合属于正常行距，跳过微小 3px 贴边
     const sameContainer = a.insideBox && b.insideBox && a.insideBox === b.insideBox;
     const hit = rectIntersectArea(a.bb, b.bb, sameContainer ? 0 : 4, sameContainer ? -1 : 3);
     if (!hit) continue;
     if (sameContainer && hit.oy <= 4) continue;
     if (a.insideBox && b.insideBox) continue;

     const aAbove = a.bb.y + a.bb.h * 0.5 <= b.bb.y + b.bb.h * 0.5;
     const topItem = aAbove ? a : b;
     const botItem = aAbove ? b : a;
     const pushNeed = Math.ceil(hit.oy + 5);

     if (!topItem.insideBox && botItem.insideBox) {
      const dy = -Math.min(pushNeed, Math.max(0, 64 - Math.abs(topItem.shiftedY)));
      if (dy !== 0) {
       nudgeSvgEl(topItem.el, 0, dy);
       topItem.shiftedY += dy;
       topItem.bb = getSvgRootBox(topItem.el, svgEl) || topItem.bb;
       movedAny = true;
      }
     } else if (topItem.insideBox && !botItem.insideBox) {
      const dy = Math.min(pushNeed, Math.max(0, 64 - Math.abs(botItem.shiftedY)));
      if (dy !== 0) {
       nudgeSvgEl(botItem.el, 0, dy);
       botItem.shiftedY += dy;
       botItem.bb = getSvgRootBox(botItem.el, svgEl) || botItem.bb;
       movedAny = true;
      }
     } else {
      const upDy = -Math.min(Math.ceil(pushNeed * 0.45), Math.max(0, 64 - Math.abs(topItem.shiftedY)));
      const dnDy = Math.min(Math.ceil(pushNeed * 0.55), Math.max(0, 64 - Math.abs(botItem.shiftedY)));
      if (upDy !== 0) {
       nudgeSvgEl(topItem.el, 0, upDy);
       topItem.shiftedY += upDy;
       topItem.bb = getSvgRootBox(topItem.el, svgEl) || topItem.bb;
       movedAny = true;
      }
      if (dnDy !== 0) {
       nudgeSvgEl(botItem.el, 0, dnDy);
       botItem.shiftedY += dnDy;
       botItem.bb = getSvgRootBox(botItem.el, svgEl) || botItem.bb;
       movedAny = true;
      }
     }
    }
   }
   if (!movedAny) break;
  }

  // 4b) 轻量连线-浮动标注避让扫描：避免水平/斜向箭头直线横穿短文字中心
  const wireBoxes = Array.from(svgEl.querySelectorAll('line, polyline, path'))
   .filter((el) => {
    if (inDefs(el)) return false;
    const fillAttr = (el.getAttribute('fill') || '').trim().toLowerCase();
    const strokeAttr = (el.getAttribute('stroke') || '').trim().toLowerCase();
    if (strokeAttr === 'none') return false;
    if (fillAttr && fillAttr !== 'none' && fillAttr !== 'transparent') return false;
    return true;
   })
   .map((el) => ({ el, bb: getSvgRootBox(el, svgEl), range: getElementStepRange(el, svgEl) }))
   .filter((w) => w.bb && (w.bb.w >= 24 || w.bb.h >= 24) && Math.min(w.bb.w, w.bb.h) <= 18);

  if (wireBoxes.length) {
   for (const t of textItems) {
    if (t.insideBox || !t.bb || t.bb.w > 240 || t.bb.h > 34) continue;
    for (const w of wireBoxes) {
     if (Math.max(t.range.from, w.range.from) > Math.min(t.range.to, w.range.to)) continue;
     const hit = rectIntersectArea(t.bb, w.bb, 2, 1);
     if (!hit) continue;
     const isHorizWire = w.bb.w >= w.bb.h * 2.2;
     if (!isHorizWire) continue;
     const wireCy = w.bb.y + w.bb.h * 0.5;
     const textCy = t.bb.y + t.bb.h * 0.5;
     const preferUp = textCy <= wireCy;
     const tryDelta = preferUp ? -Math.ceil(t.bb.h * 0.65 + 4) : Math.ceil(t.bb.h * 0.65 + 4);
     if (Math.abs(t.shiftedY + tryDelta) > 56) continue;
     const candBox = { x: t.bb.x, y: t.bb.y + tryDelta, w: t.bb.w, h: t.bb.h };
     const collidesText = textItems.some(
      (other) =>
       other !== t &&
       Math.max(t.range.from, other.range.from) <= Math.min(t.range.to, other.range.to) &&
       rectIntersectArea(candBox, other.bb, 3, 2)
     );
     if (!collidesText) {
      nudgeSvgEl(t.el, 0, tryDelta);
      t.shiftedY += tryDelta;
      t.bb = getSvgRootBox(t.el, svgEl) || candBox;
      break;
     }
    }
   }
  }

  // 5) 给所有浮动标注加上纸面底色光晕（避免流线/箭头穿透文字笔画）
  for (const t of textItems) {
   if (!t.insideBox) t.el.classList.add('kw-sb-halo');
  }

  // 6) getBBox 自动扩展 viewBox 防止边缘裁切
  const vbRaw = (svgEl.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
  if (vbRaw.length === 4 && vbRaw.every((x) => Number.isFinite(x))) {
   const [vx, vy, vw, vh] = vbRaw;
   const bb = svgEl.getBBox();
   if (bb && Number.isFinite(bb.width) && bb.width > 0 && bb.height > 0) {
    const padX = 18;
    const padY = 16;
    const minX = Math.min(vx, Math.floor(bb.x - padX));
    const minY = Math.min(vy, Math.floor(bb.y - padY));
    const maxX = Math.max(vx + vw, Math.ceil(bb.x + bb.width + padX));
    const maxY = Math.max(vy + vh, Math.ceil(bb.y + bb.height + padY));
    const nw = Math.min(1200, Math.max(vw, maxX - minX));
    const nh = Math.min(1040, Math.max(vh, maxY - minY));
    if (minX !== vx || minY !== vy || nw > vw + 2 || nh > vh + 2) {
     svgEl.setAttribute('viewBox', `${minX} ${minY} ${nw} ${nh}`);
    }
   }
  }
 } catch {}

 hidden.forEach((el) => el.classList.add('kw-sb-off'));
}

function applyStepboardFrame(stageEl, stepIdx) {
 if (!stageEl) return;
 const cur = stepIdx + 1;
 const multiFrames = stageEl.querySelectorAll('.kw-sb-frame-slot');
 if (multiFrames.length >= 2) {
  multiFrames.forEach((slot, idx) => {
   slot.classList.toggle('kw-sb-frame-active', idx === stepIdx);
  });
  return;
 }
 stageEl.querySelectorAll('[data-step], [data-auto-until]').forEach((el) => {
  let off = false;
  const ds = el.getAttribute('data-step');
  if (ds) {
   const m = /^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$/.exec(ds);
   if (m) {
    const from = parseInt(m[1], 10);
    const to = m[2] != null ? parseInt(m[2], 10) : Infinity;
    if (cur < from || cur > to) off = true;
   }
  }
  const autoU = parseInt(el.getAttribute('data-auto-until') || '', 10);
  if (Number.isFinite(autoU) && autoU > 0 && cur > autoU) {
   off = true;
  }
  el.classList.toggle('kw-sb-off', off);
 });
 stageEl.querySelectorAll('[data-say]').forEach((el) => {
  const n = parseInt(el.getAttribute('data-say') || '', 10);
  if (!n) return;
  el.classList.toggle('kw-sb-off', cur < n);
  el.classList.toggle('kw-sb-said', cur > n);
 });
}

function mountStepboardWidget(blk, raw, { onCollectModel } = {}) {
 const spec = parseStepboardPayload(raw);
 if (!spec) {
  blk.innerHTML = `<div class="widget-card kw-stepboard-card"><div class="tiny muted">白板图解内容不完整，已自动忽略，正文讲解不受影响。</div></div>`;
  return;
 }
 const uid = ++_sbUidCounter;
 const isMultiFrame = Array.isArray(spec.frames) && spec.frames.length >= 2;
 let safeStageHTML = '';
 let hasInlineSay = false;
 let totalSteps = 1;

 if (isMultiFrame) {
  const safeFrames = spec.frames
   .map((fRaw, idx) => sanitizeStepboardSvg(fRaw, `${uid}_f${idx}`))
   .filter(Boolean);
  if (!safeFrames.length) {
   blk.innerHTML = `<div class="widget-card kw-stepboard-card"><div class="tiny muted">白板图解未通过安全校验，已自动跳过。</div></div>`;
   return;
  }
  totalSteps = Math.min(12, safeFrames.length);
  safeStageHTML = safeFrames
   .map((sHtml, idx) => `<div class="kw-sb-frame-slot ${idx === 0 ? 'kw-sb-frame-active' : ''}">${sHtml}</div>`)
   .join('');
 } else {
  const safeSvg = sanitizeStepboardSvg(spec.svg, uid);
  if (!safeSvg) {
   blk.innerHTML = `<div class="widget-card kw-stepboard-card"><div class="tiny muted">白板图解未通过安全校验，已自动跳过。</div></div>`;
   return;
  }
  const probe = document.createElement('div');
  probe.innerHTML = safeSvg;
  hasInlineSay = probe.querySelectorAll('[data-say]').length > 0;
  let maxStep = spec.steps.length;
  probe.querySelectorAll('[data-step]').forEach((el) => {
   const m = /^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$/.exec(el.getAttribute('data-step') || '');
   if (m) maxStep = Math.max(maxStep, parseInt(m[1], 10), m[2] ? parseInt(m[2], 10) : 0);
  });
  probe.querySelectorAll('[data-say]').forEach((el) => {
   const n = parseInt(el.getAttribute('data-say') || '', 10);
   if (n) maxStep = Math.max(maxStep, n);
  });
  totalSteps = Math.min(12, Math.max(1, maxStep));
  safeStageHTML = safeSvg;
 }
 const isStepped = totalSteps >= 2;
 let curIdx = 0;

 const renderPlayerInto = (hostEl, { inLightbox = false } = {}) => {
  const stepLabels = Array.from({ length: totalSteps }, (_, i) => spec.steps[i] || `第 ${i + 1} 步`);
  hostEl.innerHTML = `
   <div class="widget-card kw-stepboard-card ${inLightbox ? 'is-lightbox' : ''} ${hasInlineSay ? 'has-inline-say' : ''}" tabindex="0">
    <div class="widget-head kw-sb-head">
     <div style="display:flex;align-items:center;gap:8px;min-width:0">
      <b class="kw-sb-title">${esc(spec.title)}</b>
     </div>
     <div class="kw-sb-head-acts">
      ${isStepped && !isMultiFrame ? `<button type="button" class="btn sm ghost" data-sb-all="1" title="直接展开完整全图">看全图</button>` : ''}
      ${onCollectModel && !inLightbox ? `<button type="button" class="btn sm ghost" data-sb-collect="1" title="将这张白板模型存入笔记草稿箱，方便整理成思维模型库">收进草稿</button>` : ''}
      ${!inLightbox ? `<button type="button" class="btn sm ghost" data-sb-zoom="1" title="放大全屏查看">放大</button>` : ''}
     </div>
    </div>
    ${isStepped && !hasInlineSay ? `<div class="kw-sb-caption" data-sb-caption></div>` : ''}
    <div class="kw-sb-stage ${isStepped ? 'is-clickable' : ''}" data-sb-stage title="${isStepped ? '点击画面或按方向键翻页' : ''}">${safeStageHTML}</div>
    ${
     isStepped
      ? `<div class="kw-sb-controls">
          <button type="button" class="btn sm" data-sb-prev="1">← 上一步</button>
          <div class="kw-sb-dots" role="tablist" aria-label="步骤进度">
           ${stepLabels
            .map(
             (lbl, i) =>
              `<button type="button" class="kw-sb-dot" data-sb-goto="${i}" title="${esc(lbl)}" aria-label="${esc(lbl)}"></button>`
            )
            .join('')}
          </div>
          <button type="button" class="btn sm primary" data-sb-next="1">下一步 →</button>
         </div>`
      : ''
    }
   </div>
  `;

  const card = hostEl.querySelector('.kw-stepboard-card');
  const stage = hostEl.querySelector('[data-sb-stage]');
  const cap = hostEl.querySelector('[data-sb-caption]');
  const prevBtn = hostEl.querySelector('[data-sb-prev]');
  const nextBtn = hostEl.querySelector('[data-sb-next]');

  const ensureControlsVisible = (smooth = true, onlyNearBottom = false) => {
   const controls = hostEl.querySelector('.kw-sb-controls');
   const scrollBox = hostEl.closest('.messages-scroll');
   if (!controls || !scrollBox) return;
   if (onlyNearBottom) {
    const distToBottom = scrollBox.scrollHeight - scrollBox.scrollTop - scrollBox.clientHeight;
    if (distToBottom > 200) return;
   }
   const pane = scrollBox.closest('.chat-pane');
   const dock = pane?.querySelector('.composer-dock');
   const composerH = dock ? Math.ceil(dock.offsetHeight) : 188;
   const sbRect = scrollBox.getBoundingClientRect();
   const ctrlRect = controls.getBoundingClientRect();
   const cardRect = card ? card.getBoundingClientRect() : null;
   const safeBottom = sbRect.bottom - composerH - 16;
   if (ctrlRect.bottom > safeBottom && ctrlRect.top < sbRect.bottom + 140) {
    const rawDelta = ctrlRect.bottom - safeBottom;
    // 钳制向上滚动上限，确保白板卡片顶部与图面主体永远不被顶出聊天视口顶端
    const maxSafeDelta = cardRect ? Math.max(0, cardRect.top - sbRect.top - 12) : rawDelta;
    const safeDelta = Math.min(rawDelta, maxSafeDelta);
    if (safeDelta > 2) {
     scrollBox.scrollBy({ top: safeDelta, behavior: smooth ? 'smooth' : 'auto' });
    }
   }
  };

  const sync = (keepVisible = false) => {
   if (isStepped) {
    applyStepboardFrame(stage, curIdx);
    if (cap) cap.textContent = `步骤 ${curIdx + 1} / ${totalSteps}：${stepLabels[curIdx]}`;
    if (prevBtn) {
     prevBtn.disabled = curIdx <= 0;
     prevBtn.classList.toggle('is-invisible', curIdx <= 0);
    }
    if (nextBtn) {
     const atEnd = curIdx >= totalSteps - 1;
     nextBtn.classList.toggle('primary', !atEnd);
     nextBtn.textContent = atEnd ? '↺ 重看' : '下一步 →';
    }
    hostEl.querySelectorAll('[data-sb-goto]').forEach((b) => {
     const bi = Number(b.dataset.sbGoto);
     b.classList.toggle('is-active', bi === curIdx);
     b.classList.toggle('is-done', bi < curIdx);
    });
    if (keepVisible) {
     requestAnimationFrame(() => ensureControlsVisible(true, false));
    }
   }
  };

  // 先在完整可见 DOM 下运行确定性防重叠与自动退场求解，再应用当前步骤帧
  requestAnimationFrame(() => {
   const svgs = stage ? Array.from(stage.querySelectorAll('svg')) : [];
   svgs.forEach((svgEl) => {
    const slot = svgEl.closest('.kw-sb-frame-slot');
    const wasHiddenSlot = slot && !slot.classList.contains('kw-sb-frame-active');
    if (wasHiddenSlot) slot.classList.add('kw-sb-frame-measuring');
    resolveStepboardLayout(svgEl);
    if (wasHiddenSlot) slot.classList.remove('kw-sb-frame-measuring');
   });
   sync(false);
   ensureControlsVisible(false, true);
  });
  sync(false);

  prevBtn?.addEventListener('click', () => {
   if (curIdx > 0) { curIdx -= 1; sync(true); }
  });
  nextBtn?.addEventListener('click', () => {
   if (curIdx < totalSteps - 1) curIdx += 1;
   else curIdx = 0;
   sync(true);
  });
  stage?.addEventListener('click', () => {
   if (!isStepped) return;
   const selTxt = String(window.getSelection?.()?.toString() || '').trim();
   if (selTxt) return; // 用户在拖选文字标黄时不触发翻页
   if (curIdx < totalSteps - 1) {
    curIdx += 1;
    sync(true);
   }
  });
  card?.addEventListener('keydown', (e) => {
   if (!isStepped) return;
   if (e.key === 'ArrowRight' || e.key === ' ') {
    if (curIdx < totalSteps - 1) { e.preventDefault(); curIdx += 1; sync(true); }
   } else if (e.key === 'ArrowLeft') {
    if (curIdx > 0) { e.preventDefault(); curIdx -= 1; sync(true); }
   }
  });
  hostEl.querySelectorAll('[data-sb-goto]').forEach((b) => {
   b.addEventListener('click', () => {
    curIdx = Number(b.dataset.sbGoto) || 0;
    sync(true);
   });
  });
  hostEl.querySelector('[data-sb-all]')?.addEventListener('click', () => {
   curIdx = totalSteps - 1;
   sync(true);
  });
  hostEl.querySelector('[data-sb-collect]')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   try {
    await onCollectModel?.({
     title: spec.title || '白板思维模型',
     alt: spec.alt || '',
     raw: `\`\`\`stepboard\n${String(raw || '').trim()}\n\`\`\``,
    });
    btn.textContent = '已收进草稿';
   } catch {
    btn.disabled = false;
   }
  });
  hostEl.querySelector('[data-sb-zoom]')?.addEventListener('click', () => {
   openModal({
    title: spec.title || '分步白板图解',
    width: 860,
    bodyHTML: `<div id="kwSbLightboxHost"></div>`,
    onMount: (mRoot) => {
     const lbHost = mRoot.querySelector('#kwSbLightboxHost');
     if (lbHost) renderPlayerInto(lbHost, { inLightbox: true });
    },
   });
  });
 };

 renderPlayerInto(blk, { inLightbox: false });
}

function mountNoteLogicDagWidget(blk, spec, { onJumpSession, onAskLogicNode } = {}) {
 const nodes = Array.isArray(spec.nodes) ? spec.nodes : [];
 const edges = Array.isArray(spec.edges) ? spec.edges : [];
 const topic = String(spec.topic || '知识逻辑链').trim();
 const expandedSet = new Set();

 const edgeLabelTo = new Map();
 edges.forEach((ed) => {
  if (ed && ed.to) edgeLabelTo.set(ed.to, ed);
 });

 const renderDagCard = () => {
  const allExpandable = nodes.filter((n) => Array.isArray(n.detail_steps) && n.detail_steps.length > 0);
  const allOpen = allExpandable.length > 0 && allExpandable.every((n) => expandedSet.has(n.id));

  blk.innerHTML = `
   <div class="widget-card note-ldag-card">
    <div class="note-ldag-head">
     <div style="display:flex;align-items:center;gap:8px;min-width:0">
      <span class="note-ldag-ico">${ICONS.pluginLogicDag}</span>
      <div style="min-width:0">
       <div class="note-ldag-title">知识逻辑链 · ${esc(topic)}</div>
       <div class="tiny">${nodes.length} 个关键命题 · 点击卡片可展开内部详细推导链</div>
      </div>
     </div>
     <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
      ${
       allExpandable.length
        ? `<button type="button" class="btn sm ghost" data-nldag-toggle-all><span>${allOpen ? '全部收起' : '全部展开'}</span><svg class="kw-fold-chev ${allOpen ? 'is-open' : ''}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></button>`
        : ''
      }
      ${
       spec.session_id && onJumpSession
        ? `<button type="button" class="btn sm" data-nldag-open-sess="${esc(spec.session_id)}">↖ 打开源对话</button>`
        : ''
      }
     </div>
    </div>

    <div class="note-ldag-stage">
     ${nodes
      .map((nd, idx) => {
       const nid = nd.id || `n_${idx}`;
       const inEdge = edgeLabelTo.get(nid);
       const details = Array.isArray(nd.detail_steps) ? nd.detail_steps : [];
       const isExp = expandedSet.has(nid);
       const isPortal = nd.stage === 'session_branch' || nd.stage === 'session_origin';
       return `
        ${
         idx > 0
          ? `<div class="note-ldag-connector ${inEdge?.active === false ? 'is-cut' : ''}">
              <i class="note-ldag-wire"></i>
              ${inEdge?.label ? `<span class="note-ldag-wlbl">${esc(inEdge.label)}</span>` : ''}
              <span class="note-ldag-arrow"><svg viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></span>
             </div>`
          : ''
        }
        <div class="note-ldag-node ${isPortal ? 'is-portal' : ''} ${nd.in_context === false ? 'is-cut' : ''} ${
        isExp ? 'is-open' : ''
       }" data-nldag-card="${esc(nid)}">
         <div class="note-ldag-ntop">
          <span class="logic-cnode-badge">${esc(nd.relation || `命题 ${idx + 1}`)}</span>
          <span class="note-ldag-no mono">${String(idx + 1).padStart(2, '0')}</span>
          <b class="note-ldag-ntitle">${esc(nd.title || '')}</b>
          <div style="margin-left:auto;display:flex;gap:5px;align-items:center">
           ${
            details.length
             ? `<button type="button" class="logic-cnode-mini-btn is-detail ${isExp ? 'on' : ''}" data-nldag-exp="${esc(nid)}">
                 <span>${isExp ? '收起详情' : `详细逻辑 (${details.length})`}</span>
                 <svg class="kw-fold-chev ${isExp ? 'is-open' : ''}" viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
                </button>`
             : ''
           }
           ${
            onAskLogicNode
             ? `<button type="button" class="logic-cnode-mini-btn is-fork" data-nldag-ask="${idx}" title="在 AI 对话中围绕该节点继续追问">↗ 追问</button>`
             : ''
           }
          </div>
         </div>
         ${nd.summary ? `<div class="note-ldag-nsub">${renderInlineMath(nd.summary)}</div>` : ''}
         ${
          isExp && details.length
           ? `<div class="ldag-detail-chain" style="margin-top:9px">
               <div class="ldag-detail-list" style="max-height:none">
                ${details
                 .map(
                  (ds, dIdx) => `
                  <div class="ldag-detail-step" style="cursor:default">
                   <div class="ldag-dstep-rail">
                    <span class="ldag-dstep-dot"></span>
                    ${dIdx < details.length - 1 ? '<i class="ldag-dstep-line"></i>' : ''}
                   </div>
                   <div class="ldag-dstep-main">
                    <div class="ldag-dstep-top">
                     <span class="ldag-dstep-badge">${esc(ds.badge || `步骤 ${dIdx + 1}`)}</span>
                     <b class="ldag-dstep-title" style="white-space:normal">${esc(ds.title || '')}</b>
                    </div>
                    ${ds.summary ? `<div class="ldag-dstep-sum">${renderInlineMath(ds.summary)}</div>` : ''}
                   </div>
                  </div>`
                 )
                 .join('')}
               </div>
              </div>`
           : ''
         }
        </div>
       `;
      })
      .join('')}
    </div>
   </div>
  `;

  blk.querySelector('[data-nldag-toggle-all]')?.addEventListener('click', () => {
   if (allOpen) expandedSet.clear();
   else allExpandable.forEach((n) => expandedSet.add(n.id));
   renderDagCard();
  });

  blk.querySelector('[data-nldag-open-sess]')?.addEventListener('click', (e) => {
   onJumpSession?.(e.currentTarget.dataset.nldagOpenSess);
  });

  blk.querySelectorAll('[data-nldag-exp]').forEach((btn) => {
   btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const nid = btn.dataset.nldagExp;
    if (expandedSet.has(nid)) expandedSet.delete(nid);
    else expandedSet.add(nid);
    renderDagCard();
   });
  });

  blk.querySelectorAll('[data-nldag-card]').forEach((card) => {
   card.addEventListener('click', (e) => {
    if (e.target.closest('button')) return;
    const nid = card.dataset.nldagCard;
    const nd = nodes.find((x, i) => (x.id || `n_${i}`) === nid);
    if (!nd?.detail_steps?.length) return;
    if (expandedSet.has(nid)) expandedSet.delete(nid);
    else expandedSet.add(nid);
    renderDagCard();
   });
  });

  blk.querySelectorAll('[data-nldag-ask]').forEach((btn) => {
   btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const nd = nodes[Number(btn.dataset.nldagAsk || 0)];
    if (nd) onAskLogicNode?.(nd, topic);
   });
  });
 };

 renderDagCard();
}

function mountPlotWidget(blk, spec) {
 const safeNum = (v, fb) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : fb;
 };
 const normExpr = (raw) => {
  let s = String(raw || '').trim();
  if (!s) return '';
  // 去掉前缀 y = / f(x) = 等写法，兼容模型常见别名
  s = s.replace(/^[a-zA-Z]\s*\(\s*x\s*\)\s*=\s*/i, '').replace(/^y\s*=\s*/i, '');
  s = s.replace(/Math\./g, '').replace(/√\s*\(([^)]+)\)/g, 'sqrt($1)').replace(/√\s*([a-zA-Z0-9_.]+)/g, 'sqrt($1)');
  return s.trim();
 };
 const rawFuncs = (() => {
  for (const cand of [spec.functions, spec.curves, spec.series, spec.lines]) {
   if (Array.isArray(cand) && cand.length) return cand;
   if (typeof cand === 'string' && cand.trim()) return [cand.trim()];
   if (cand && typeof cand === 'object' && !Array.isArray(cand)) {
    if (cand.fn || cand.expr || cand.formula || cand.equation || cand.y) return [cand];
    const entries = Object.entries(cand)
     .filter(([, v]) => typeof v === 'string' || (v && typeof v === 'object'))
     .map(([k, v]) => (typeof v === 'string' ? { label: k, fn: v } : { label: v.label || k, ...v }));
    if (entries.length) return entries;
   }
  }
  if (typeof spec.fn === 'string' && spec.fn.trim()) return [{ label: spec.label || spec.fn, fn: spec.fn }];
  if (typeof spec.expr === 'string' && spec.expr.trim()) return [{ label: spec.label || spec.expr, fn: spec.expr }];
  return [];
 })();
 const rawX = spec.x || spec.x_range || spec.xRange || spec.domain || spec.xlim;
 const rawY = spec.y || spec.y_range || spec.yRange || spec.range || spec.ylim;
 const params = normalizePlotParams(spec.params);
 const presets = normalizePlotPresets(spec.presets);
 const plotErrors = [];
 const compiled = rawFuncs
  .map((f) => {
   const exprRaw = typeof f === 'string' ? f : (f.fn || f.expr || f.formula || f.equation || f.y || '');
   const expr = normExpr(exprRaw);
   if (!expr) return null;
   const fn = compileMathExpr(expr);
   if (fn._error) plotErrors.push(`${f.label || expr}: ${fn._error}`);
   return {
    label: (typeof f === 'object' && f.label) ? f.label : expr,
    color: (typeof f === 'object' && f.color) ? String(f.color) : '',
    domain: (typeof f === 'object' && Array.isArray(f.domain) && f.domain.length >= 2) ? f.domain : null,
    evalFn: fn,
   };
  })
  .filter(Boolean);

 const rawFill = spec.fill_between || spec.fillBetween || spec.region || spec.shaded || null;
 const fillCfg = (() => {
  if (!rawFill) return null;
  if (typeof rawFill === 'object') {
   const fLow = rawFill.lower || rawFill.y1 || rawFill.from || (compiled[0]?.evalFn ? null : '');
   const fHigh = rawFill.upper || rawFill.y2 || rawFill.to || '';
   const evalLow = typeof fLow === 'string' && normExpr(fLow) ? compileMathExpr(normExpr(fLow)) : (compiled[0]?.evalFn || null);
   const evalHigh = typeof fHigh === 'string' && normExpr(fHigh) ? compileMathExpr(normExpr(fHigh)) : (compiled[1]?.evalFn || null);
   const dom = rawFill.x || rawFill.x_range || rawFill.domain || null;
   if (evalLow && evalHigh) {
    return {
     evalLow,
     evalHigh,
     xmin: Array.isArray(dom) && dom.length >= 2 ? safeNum(dom[0], NaN) : NaN,
     xmax: Array.isArray(dom) && dom.length >= 2 ? safeNum(dom[1], NaN) : NaN,
    };
   }
  }
  return null;
 })();

 if (!compiled.length) {
  blk.innerHTML = `<div class="widget-card"><div class="widget-head"><span class="mono">∮ 交互函数图解 · ${renderInlineMath(String(spec.title || '函数图像'))}</span></div><div class="tiny" style="padding:10px 12px;color:var(--ink-2)">当前图解缺少可绘制的函数表达式（请确保提供 <code>functions[].fn</code>，例如 <code>x^2</code> 与 <code>sqrt(x)</code>）。</div></div>`;
  return;
 }

 const fmtPlotNum = (v) => {
  if (!Number.isFinite(v)) return '—';
  const a = Math.abs(v);
  if (a === 0) return '0';
  if (a >= 100) return v.toFixed(1);
  if (a >= 10) return v.toFixed(2);
  return Number(v.toFixed(3)).toString();
 };
 const buildParamSummary = () => params.map((p) => `${p.name}=${fmtPlotNum(p.cur)}`).join(' · ');

 const errBanner = plotErrors.length
  ? `<div class="tiny" style="padding:6px 10px;margin-bottom:8px;border-radius:6px;background:var(--err-soft);color:var(--err)">函数表达式解析提示：${esc(plotErrors.join('；'))}</div>`
  : '';
 blk.innerHTML = `<div class="widget-card kw-plot-card">
  <div class="widget-head">
   <span class="mono">∮ 交互函数图解 · ${renderInlineMath(String(spec.title || '函数图像'))}</span>
   <span class="tiny mono">${esc(compiled.map((f) => f.label).join(' , '))}</span>
  </div>
  ${errBanner}
  <div class="plot-canvas-wrap">
   <canvas class="plot-canvas"></canvas>
   <div class="plot-hover-readout mono tiny hidden" data-plot-readout aria-live="polite"></div>
  </div>
  ${spec.caption || spec.note ? `<div class="tiny" style="margin:6px 2px 4px;color:var(--ink-2);line-height:1.5">${renderInlineMath(String(spec.caption || spec.note))}</div>` : ''}
  ${
   params.length || presets.length
    ? `<div class="plot-meta-bar">
        ${
         presets.length
          ? `<div class="plot-presets" role="group" aria-label="参数对比预设">
              ${presets
               .map((pr, pi) => `<button type="button" class="btn sm ghost plot-preset-btn" data-plot-preset="${pi}">${esc(pr.label)}</button>`)
               .join('')}
             </div>`
          : `<span class="tiny mono plot-param-summary" data-plot-summary>${esc(buildParamSummary())}</span>`
        }
        ${
         params.length
          ? `<button type="button" class="btn sm ghost plot-reset-btn" data-plot-reset="1" title="将全部参数恢复为初始值">重置参数</button>`
          : ''
        }
       </div>`
    : ''
  }
  ${
   params.length && presets.length
    ? `<div class="tiny mono plot-param-summary" data-plot-summary style="margin-bottom:4px">${esc(buildParamSummary())}</div>`
    : ''
  }
  <div class="plot-controls">
   ${params
    .map(
     (p, i) => `<div class="plot-param">
     <span class="mono" title="${esc(p.label || p.name)}">${esc(p.name)} = <b class="pv">${esc(fmtPlotNum(p.cur))}</b>${p.unit ? ` ${esc(p.unit)}` : ''}</span>
     <input type="range" min="${esc(p.min)}" max="${esc(p.max)}" step="${esc(p.step)}" value="${esc(p.cur)}" data-pi="${i}">
     <span class="tiny mono">[${esc(p.min)}, ${esc(p.max)}]</span>
    </div>`
    )
    .join('')}
  </div>
 </div>`;
 const cv = blk.querySelector('canvas');
 const readoutEl = blk.querySelector('[data-plot-readout]');
 const summaryEl = blk.querySelector('[data-plot-summary]');
 let hoverX = null;

 const syncPresetActive = () => {
  blk.querySelectorAll('[data-plot-preset]').forEach((btn) => {
   const pr = presets[Number(btn.dataset.plotPreset)];
   if (!pr) return;
   const matched = Object.entries(pr.values || {}).every(([k, v]) => {
    const pObj = params.find((x) => x.name === k);
    return pObj ? Math.abs(pObj.cur - Number(v)) <= Math.max(1e-6, pObj.step * 0.25) : true;
   });
   btn.classList.toggle('is-active', matched);
  });
 };

 const getBounds = () => {
  let [xmin, xmax] = Array.isArray(rawX) && rawX.length >= 2 ? [safeNum(rawX[0], -Math.PI * 2), safeNum(rawX[1], Math.PI * 2)] : [-Math.PI * 2, Math.PI * 2];
  let [ymin, ymax] = Array.isArray(rawY) && rawY.length >= 2 ? [safeNum(rawY[0], -1.8), safeNum(rawY[1], 1.8)] : [-1.8, 1.8];
  if (xmin === xmax) { xmin -= 1; xmax += 1; }
  if (ymin === ymax) { ymin -= 1; ymax += 1; }
  if (xmin > xmax) [xmin, xmax] = [xmax, xmin];
  if (ymin > ymax) [ymin, ymax] = [ymax, ymin];
  return { xmin, xmax, ymin, ymax };
 };

 const draw = () => {
  const w = cv.clientWidth || 520;
  const h = 230;
  const dpr = Math.min(devicePixelRatio || 1, 2);
  cv.width = Math.round(w * dpr);
  cv.height = Math.round(h * dpr);
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const cs = getComputedStyle(document.documentElement);
  const lineCol = cs.getPropertyValue('--line-2').trim() || '#ccc';
  const ink3 = cs.getPropertyValue('--ink-3').trim() || '#888';
  const accentCol = cs.getPropertyValue('--accent').trim() || '#9A521E';
  const palette = [
   accentCol,
   cs.getPropertyValue('--ok').trim() || '#0F9D6E',
   cs.getPropertyValue('--warn').trim() || '#D9820B',
   cs.getPropertyValue('--idea').trim() || '#6E42A8',
  ];
  ctx.clearRect(0, 0, w, h);

  const { xmin, xmax, ymin, ymax } = getBounds();
  const sx = (x) => ((x - xmin) / (xmax - xmin)) * (w - 40) + 28;
  const sy = (y) => h - 22 - ((y - ymin) / (ymax - ymin)) * (h - 38);

  // 坐标轴
  ctx.strokeStyle = lineCol;
  ctx.lineWidth = 1;
  const y0 = Math.max(14, Math.min(h - 22, sy(0)));
  const x0 = Math.max(28, Math.min(w - 12, sx(0)));
  ctx.beginPath();
  ctx.moveTo(28, y0); ctx.lineTo(w - 12, y0);
  ctx.moveTo(x0, 12); ctx.lineTo(x0, h - 22);
  ctx.stroke();

  const env = {};
  params.forEach((p) => { env[p.name] = p.cur; });

  // 区域阴影填充（如二重积分夹出区域）
  const activeFill = fillCfg || (compiled.length === 2 && /积分|区域|透镜|夹/.test(String(spec.title || '')) ? { evalLow: compiled[0].evalFn, evalHigh: compiled[1].evalFn, xmin: NaN, xmax: NaN } : null);
  if (activeFill) {
   const fMin = Number.isFinite(activeFill.xmin) ? Math.max(xmin, activeFill.xmin) : xmin;
   const fMax = Number.isFinite(activeFill.xmax) ? Math.min(xmax, activeFill.xmax) : xmax;
   const samples = Math.max(180, Math.round(w * 0.6));
   const upperPts = [];
   const lowerPts = [];
   for (let i = 0; i <= samples; i++) {
    const xv = fMin + (i / samples) * (fMax - fMin);
    env.x = xv;
    const y1 = activeFill.evalLow(env);
    const y2 = activeFill.evalHigh(env);
    if (Number.isFinite(y1) && Number.isFinite(y2)) {
     upperPts.push([sx(xv), sy(Math.max(y1, y2))]);
     lowerPts.push([sx(xv), sy(Math.min(y1, y2))]);
    }
   }
   if (upperPts.length >= 2) {
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(upperPts[0][0], upperPts[0][1]);
    for (let i = 1; i < upperPts.length; i++) ctx.lineTo(upperPts[i][0], upperPts[i][1]);
    for (let i = lowerPts.length - 1; i >= 0; i--) ctx.lineTo(lowerPts[i][0], lowerPts[i][1]);
    ctx.closePath();
    ctx.fillStyle = accentCol;
    ctx.globalAlpha = 0.22;
    ctx.fill();
    ctx.restore();
   }
  }

  let totalValidPts = 0;
  compiled.forEach((fnObj, idx) => {
   ctx.beginPath();
   ctx.strokeStyle = palette[idx % palette.length];
   ctx.lineWidth = 2;
   const dMin = fnObj.domain ? Math.max(xmin, safeNum(fnObj.domain[0], xmin)) : xmin;
   const dMax = fnObj.domain ? Math.min(xmax, safeNum(fnObj.domain[1], xmax)) : xmax;
   const samples = Math.max(240, Math.round(w * 0.8));
   let pen = false;
   for (let i = 0; i <= samples; i++) {
    const xv = dMin + (i / samples) * (dMax - dMin);
    env.x = xv;
    const yv = fnObj.evalFn(env);
    if (!Number.isFinite(yv) || Math.abs(yv) > (ymax - ymin) * 8) {
     pen = false;
     continue;
    }
    totalValidPts += 1;
    const px = sx(xv), py = sy(yv);
    if (!pen) { ctx.moveTo(px, py); pen = true; }
    else ctx.lineTo(px, py);
   }
   ctx.stroke();
  });

  // 悬停十字辅助线、可选 markers 关键工作点与滑块联动实时特征点读数
  const rawMarkers = Array.isArray(spec.markers) ? spec.markers : [];
  const resolvedMarkers = [];
  for (const mk of rawMarkers.slice(0, 6)) {
   if (typeof mk === 'number' && Number.isFinite(mk)) {
    resolvedMarkers.push({ x: mk, label: '', fnIdx: 0 });
   } else if (mk && typeof mk === 'object') {
    const mx = safeNum(mk.x, NaN);
    if (Number.isFinite(mx)) {
     resolvedMarkers.push({ x: mx, label: String(mk.label || '').trim().slice(0, 18), fnIdx: Number(mk.fn_index ?? mk.curve ?? 0) || 0 });
    }
   }
  }
  // 无显式 markers 且存在可调参数时，自动在参数值/区间中点绘制动态工作点标记
  if (!resolvedMarkers.length && params.length && compiled.length) {
   const paramInDomain = params.find((p) => Number.isFinite(p.cur) && p.cur > xmin && p.cur < xmax);
   const autoX = paramInDomain ? paramInDomain.cur : (xmin + xmax) / 2;
   if (Number.isFinite(autoX)) {
    resolvedMarkers.push({ x: autoX, label: paramInDomain ? paramInDomain.name : '', fnIdx: 0, isAuto: true });
   }
  }

  const markerReadouts = [];
  resolvedMarkers.forEach((mk) => {
   if (mk.x < xmin || mk.x > xmax) return;
   const fnObj = compiled[mk.fnIdx] || compiled[0];
   if (!fnObj) return;
   env.x = mk.x;
   const yv = fnObj.evalFn(env);
   if (!Number.isFinite(yv)) return;
   const px = sx(mk.x);
   const py = sy(yv);
   const col = palette[(mk.fnIdx || 0) % palette.length];
   if (py >= 8 && py <= h - 18) {
    ctx.save();
    ctx.beginPath();
    ctx.fillStyle = cs.getPropertyValue('--bg-elev').trim() || '#fff';
    ctx.arc(px, py, 5.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.fillStyle = col;
    ctx.arc(px, py, 3.4, 0, Math.PI * 2);
    ctx.fill();
    const tagTxt = mk.label ? `${mk.label}: ${fmtPlotNum(yv)}` : `(${fmtPlotNum(mk.x)}, ${fmtPlotNum(yv)})`;
    ctx.font = '10.5px JetBrains Mono, monospace';
    ctx.fillStyle = col;
    const tw = ctx.measureText(tagTxt).width;
    const tx = px + 7 + tw <= w - 8 ? Math.max(30, px + 7) : Math.max(30, Math.min(w - tw - 8, px - tw - 7));
    const ty = py > 26 ? py - 7 : py + 15;
    ctx.fillText(tagTxt, tx, ty);
    ctx.restore();
   }
   const shortLbl = mk.label || (compiled.length > 1 ? String(fnObj.label || 'y').slice(0, 12) : 'y');
   markerReadouts.push(`${shortLbl}(${fmtPlotNum(mk.x)})=${fmtPlotNum(yv)}`);
  });

  if (hoverX !== null && Number.isFinite(hoverX) && hoverX >= xmin && hoverX <= xmax) {
   const hx = sx(hoverX);
   ctx.save();
   ctx.strokeStyle = ink3;
   ctx.lineWidth = 1;
   ctx.setLineDash([3, 3]);
   ctx.beginPath();
   ctx.moveTo(hx, 12);
   ctx.lineTo(hx, h - 22);
   ctx.stroke();
   ctx.setLineDash([]);
   const yTexts = [];
   compiled.forEach((fnObj, idx) => {
    const dMin = fnObj.domain ? Math.max(xmin, safeNum(fnObj.domain[0], xmin)) : xmin;
    const dMax = fnObj.domain ? Math.min(xmax, safeNum(fnObj.domain[1], xmax)) : xmax;
    if (hoverX < dMin || hoverX > dMax) return;
    env.x = hoverX;
    const yv = fnObj.evalFn(env);
    if (!Number.isFinite(yv)) return;
    const py = sy(yv);
    const col = palette[idx % palette.length];
    if (py >= 8 && py <= h - 18) {
     ctx.beginPath();
     ctx.fillStyle = col;
     ctx.arc(hx, py, 3.6, 0, Math.PI * 2);
     ctx.fill();
    }
    const shortLbl = compiled.length > 1 ? `${String(fnObj.label || `y${idx + 1}`).slice(0, 12)}=` : 'y=';
    yTexts.push(`${shortLbl}${fmtPlotNum(yv)}`);
   });
   ctx.restore();
   if (readoutEl) {
    readoutEl.textContent = `x=${fmtPlotNum(hoverX)}${yTexts.length ? ` · ${yTexts.join(' · ')}` : ''}`;
    readoutEl.classList.remove('hidden');
   }
  } else if (readoutEl) {
   if (markerReadouts.length) {
    readoutEl.textContent = markerReadouts.slice(0, 2).join(' · ');
    readoutEl.classList.remove('hidden');
   } else {
    readoutEl.classList.add('hidden');
   }
  }

  ctx.fillStyle = ink3;
  ctx.font = '11px JetBrains Mono, monospace';
  ctx.fillText(xmin.toFixed(1), 28, h - 5);
  ctx.fillText(xmax.toFixed(1), w - 38, h - 5);
  ctx.fillText(ymax.toFixed(1), 4, 18);
  ctx.fillText(ymin.toFixed(1), 4, h - 22);

  if (totalValidPts < 2) {
   ctx.fillStyle = ink3;
   ctx.font = '12px sans-serif';
   ctx.fillText('未能计算出有效曲线点（请检查函数表达式与坐标区间）', 36, Math.round(h / 2));
  }
 };

 const syncSlidersFromParams = () => {
  blk.querySelectorAll('input[type="range"]').forEach((inp) => {
   const p = params[Number(inp.dataset.pi)];
   if (!p) return;
   inp.value = String(p.cur);
   const pv = inp.parentElement?.querySelector('.pv');
   if (pv) pv.textContent = fmtPlotNum(p.cur);
  });
  if (summaryEl) summaryEl.textContent = buildParamSummary();
  syncPresetActive();
  draw();
 };

 blk.querySelectorAll('input[type="range"]').forEach((inp) => {
  inp.oninput = () => {
   const p = params[Number(inp.dataset.pi)];
   if (!p) return;
   p.cur = Number(inp.value);
   const pv = inp.parentElement?.querySelector('.pv');
   if (pv) pv.textContent = fmtPlotNum(p.cur);
   if (summaryEl) summaryEl.textContent = buildParamSummary();
   syncPresetActive();
   draw();
  };
 });

 blk.querySelector('[data-plot-reset]')?.addEventListener('click', () => {
  params.forEach((p) => { p.cur = p.initVal; });
  syncSlidersFromParams();
 });

 blk.querySelectorAll('[data-plot-preset]').forEach((btn) => {
  btn.addEventListener('click', () => {
   const pr = presets[Number(btn.dataset.plotPreset)];
   if (!pr) return;
   Object.entries(pr.values || {}).forEach(([k, v]) => {
    const pObj = params.find((x) => x.name === k);
    const num = Number(v);
    if (pObj && Number.isFinite(num)) {
     pObj.cur = Math.max(pObj.min, Math.min(pObj.max, num));
    }
   });
   syncSlidersFromParams();
  });
 });

 const updateHoverFromPointer = (ev) => {
  const rect = cv.getBoundingClientRect();
  const px = ev.clientX - rect.left;
  const w = rect.width || cv.clientWidth || 520;
  if (px < 28 || px > w - 12) {
   if (hoverX !== null) {
    hoverX = null;
    draw();
   }
   return;
  }
  const { xmin, xmax } = getBounds();
  hoverX = xmin + ((px - 28) / Math.max(1, w - 40)) * (xmax - xmin);
  draw();
 };
 cv?.addEventListener('pointerdown', (ev) => {
  updateHoverFromPointer(ev);
 });
 cv?.addEventListener('pointermove', (ev) => {
  if (ev.pointerType === 'touch' && ev.buttons === 0) return;
  updateHoverFromPointer(ev);
 });
 cv?.addEventListener('pointerup', (ev) => {
  if (ev.pointerType === 'touch' && hoverX !== null) {
   hoverX = null;
   draw();
  }
 });
 cv?.addEventListener('pointerleave', () => {
  if (hoverX !== null) {
   hoverX = null;
   draw();
  }
 });

 syncPresetActive();
 requestAnimationFrame(draw);
}

const _VISUAL_CACHE_URL_RE = /^\/api\/media\/visual-cache\/[a-f0-9]{16,64}$/;
const _TRUSTED_WIKIMEDIA_IMG_RE = /^https:\/\/upload\.wikimedia\.org\/wikipedia\/(?:commons|zh|en)\/[^\s"'<>]+$/i;
const _VERIFIED_FIG_URLS_KEY = 'kw_verified_fig_urls_v1';

function _getVerifiedDirectFigureSet() {
 if (typeof window === 'undefined') return null;
 if (!window.__kwVerifiedDirectFigureUrls) {
  const s = new Set();
  try {
   const saved = JSON.parse(localStorage.getItem(_VERIFIED_FIG_URLS_KEY) || '[]');
   if (Array.isArray(saved)) {
    for (const u of saved) {
     if (typeof u === 'string' && u.startsWith('https://')) s.add(u);
    }
   }
  } catch {}
  window.__kwVerifiedDirectFigureUrls = s;
 }
 return window.__kwVerifiedDirectFigureUrls;
}

export function registerVerifiedDirectFigureUrl(raw) {
 const u = safeHttpUrl(raw || '');
 if (!u || !u.startsWith('https://')) return false;
 const s = _getVerifiedDirectFigureSet();
 if (!s) return false;
 s.add(u);
 try {
  localStorage.setItem(_VERIFIED_FIG_URLS_KEY, JSON.stringify(Array.from(s).slice(-120)));
 } catch {}
 return true;
}

export function normalizePlotParams(rawParams) {
 const safePlotNum = (v, fb) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : fb;
 };
 const buildOne = (name, cfg) => {
  const cleanName = String(name || '').trim();
  if (!cleanName) return null;
  if (typeof cfg === 'number' || (typeof cfg === 'string' && cfg.trim() !== '' && Number.isFinite(Number(cfg)))) {
   const cur = Number(cfg);
   const span = Math.max(Math.abs(cur) * 2, 5);
   const min = cur >= 0 ? 0 : Number((cur - span).toFixed(3));
   const max = cur >= 0 ? Number(Math.max(cur * 2, 10).toFixed(3)) : Number((cur + span).toFixed(3));
   const step = Number.isInteger(cur) && max - min >= 5 ? 0.5 : 0.1;
   return { name: cleanName, label: '', unit: '', min, max, step, cur, initVal: cur };
  }
  if (!cfg || typeof cfg !== 'object') return null;
  const rawCur = cfg.value ?? cfg.default ?? cfg.init ?? cfg.val ?? cfg.initial;
  let min = safePlotNum(cfg.min ?? cfg.low ?? cfg.from, Number.isFinite(Number(rawCur)) ? Math.min(0, Number(rawCur)) : 1);
  let max = safePlotNum(cfg.max ?? cfg.high ?? cfg.to, Math.max(min + 10, 20));
  if (min > max) [min, max] = [max, min];
  if (min === max) max = min + 1;
  const cur = safePlotNum(rawCur, min);
  if (cur < min) min = cur;
  if (cur > max) max = cur;
  const autoStep = Number(((max - min) / 40).toPrecision(2)) || 0.1;
  const step = Math.abs(safePlotNum(cfg.step, autoStep)) || autoStep || 0.1;
  return {
   ...cfg,
   name: cleanName,
   label: cfg.label ? String(cfg.label).trim() : '',
   unit: cfg.unit ? String(cfg.unit).trim() : '',
   min,
   max,
   step,
   cur,
   initVal: cur,
  };
 };
 if (Array.isArray(rawParams)) {
  return rawParams
   .map((p, idx) => {
    if (!p || typeof p !== 'object') return null;
    const nm = p.name || p.id || p.key || p.symbol || `p${idx + 1}`;
    return buildOne(nm, p);
   })
   .filter(Boolean);
 }
 if (rawParams && typeof rawParams === 'object') {
  return Object.entries(rawParams)
   .map(([k, cfg]) => buildOne(cfg && typeof cfg === 'object' ? (cfg.name || cfg.id || k) : k, cfg))
   .filter(Boolean);
 }
 return [];
}

export function normalizePlotPresets(rawPresets) {
 const isPlainObj = (v) => Boolean(v && typeof v === 'object' && !Array.isArray(v));
 if (Array.isArray(rawPresets)) {
  return rawPresets
   .map((pr) => {
    if (!isPlainObj(pr)) return null;
    const lbl = String(pr.label || pr.name || pr.title || '').trim().slice(0, 28);
    const vals = isPlainObj(pr.values) ? pr.values : isPlainObj(pr.params) ? pr.params : isPlainObj(pr.args) ? pr.args : null;
    if (!lbl || !vals) return null;
    return { label: lbl, values: vals };
   })
   .filter(Boolean)
   .slice(0, 6);
 }
 if (isPlainObj(rawPresets)) {
  return Object.entries(rawPresets)
   .map(([k, v]) => {
    if (!isPlainObj(v)) return null;
    const nested = isPlainObj(v.values) ? v.values : isPlainObj(v.params) ? v.params : isPlainObj(v.args) ? v.args : null;
    const lbl = String((nested && (v.label || v.name || v.title)) || k).trim().slice(0, 28);
    const vals = nested || v;
    if (!lbl || !Object.keys(vals).length) return null;
    return { label: lbl, values: vals };
   })
   .filter(Boolean)
   .slice(0, 6);
 }
 return [];
}

export function isValidVisualCacheUrl(raw) {
 return _VISUAL_CACHE_URL_RE.test(String(raw || '').trim());
}

export function isAllowedFigureUrl(raw) {
 const s = String(raw || '').trim();
 if (!s) return false;
 if (_VISUAL_CACHE_URL_RE.test(s)) return true;
 if (_TRUSTED_WIKIMEDIA_IMG_RE.test(s)) return true;
 if (s.startsWith('https://')) {
  const set = _getVerifiedDirectFigureSet();
  if (set && set.has(s)) return true;
 }
 return false;
}

function mountFigureWidget(blk, data = {}, { onInsertFigureToNote } = {}) {
 const rawUrl = String(data?.url || '').trim();
 const title = String(data?.title || '事例示意图').trim();
 const caption = String(data?.caption || '').trim();
 const source = String(data?.source || '公开科普图库').trim();
 const concept = String(data?.concept || '').trim();
 const safeSrcUrl = safeHttpUrl(data?.source_url || '');
 const hasHttpsSource = Boolean(safeSrcUrl && safeSrcUrl.startsWith('https://'));

 if (!isAllowedFigureUrl(rawUrl)) {
  blk.innerHTML = `<figure class="kw-inline-figure is-blocked" data-kw-figure="1">
   <div class="tiny kw-figure-fallback">图片地址未通过本地安全校验，已拦截外部直链加载（请使用本机缓存或经工具检索核验的事例图，或改用函数/白板图解）。</div>
  </figure>`;
  return;
 }

 const resolvedUrl = rawUrl.startsWith('https://') ? rawUrl : apiUrl(rawUrl);
 const sourceLinkHtml = hasHttpsSource
  ? `<a class="kw-inline-figure-src" href="${esc(safeHttpUrl(data.source_url))}" target="_blank" rel="noopener noreferrer">${esc(source)} ↗</a>`
  : `<span class="kw-inline-figure-src">${esc(source)}</span>`;
 const capLabel = caption || title;

 blk.innerHTML = `<figure class="kw-inline-figure" data-kw-figure="1">
  <div class="kw-inline-figure-media is-loading" data-fig-stage>
   <img class="kw-inline-figure-img" src="${esc(resolvedUrl)}" alt="${esc(title)}" title="${esc(title)}" loading="lazy" decoding="async" referrerpolicy="no-referrer">
   ${onInsertFigureToNote ? `<button type="button" class="kw-inline-figure-save" data-fig-insert="1" title="存笔记" aria-label="存笔记">${ICONS.filePlus}</button>` : ''}
   <div class="tiny kw-figure-fallback hidden" data-fig-err>事例图暂不可用，可重新检索或改用白板图解。</div>
  </div>
  <figcaption class="kw-inline-figure-cap">
   <span class="kw-inline-figure-cap-txt">${renderInlineMath(capLabel)}</span>
   ${sourceLinkHtml}
  </figcaption>
 </figure>`;

 const stage = blk.querySelector('[data-fig-stage]');
 const img = blk.querySelector('.kw-inline-figure-img');
 const errEl = blk.querySelector('[data-fig-err]');

 const openLightbox = () => {
  openModal({
   title,
   width: 820,
   bodyHTML: `
    <div class="kw-figure-lightbox">
     <img src="${esc(resolvedUrl)}" alt="${esc(title)}" referrerpolicy="no-referrer">
     ${caption ? `<div class="kw-figure-caption" style="margin-top:10px">${renderInlineMath(caption)}</div>` : ''}
     <div class="kw-figure-meta" style="margin-top:6px"><span class="tiny">来源与许可：</span>${sourceLinkHtml}</div>
    </div>`,
   footHTML: `
    ${onInsertFigureToNote ? `<button type="button" class="btn sm" id="btnFigLbInsert">插入笔记</button>` : ''}
    <button type="button" class="btn sm primary" id="btnFigLbClose">关闭</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnFigLbClose')?.addEventListener('click', close);
    mRoot.querySelector('#btnFigLbInsert')?.addEventListener('click', () => {
     close();
     onInsertFigureToNote?.({
      url: rawUrl,
      resolvedUrl,
      title,
      caption,
      source,
      source_url: hasHttpsSource ? safeSrcUrl : '',
      concept,
     });
    });
   },
  });
 };

 if (img) {
  const onLoaded = () => stage?.classList.remove('is-loading');
  const onFailed = () => {
   stage?.classList.remove('is-loading');
   img.classList.add('hidden');
   errEl?.classList.remove('hidden');
  };
  if (img.complete) {
   if (img.naturalWidth > 0) onLoaded();
   else onFailed();
  } else {
   img.addEventListener('load', onLoaded, { once: true });
   img.addEventListener('error', onFailed, { once: true });
  }
  img.addEventListener('click', openLightbox);
 }
 blk.querySelector('[data-fig-insert]')?.addEventListener('click', (ev) => {
  ev.preventDefault();
  ev.stopPropagation();
  onInsertFigureToNote?.({
   url: rawUrl,
   resolvedUrl,
   title,
   caption,
   source,
   source_url: hasHttpsSource ? safeSrcUrl : '',
   concept,
  });
 });
}

/* ==================== 容错交互块 JSON 解析器（修复单反斜杠 LaTeX / 内部裸双引号 / 换行 / 尾逗号） ==================== */
export function stripQuizOptionPrefix(rawOpt = '') {
 return String(rawOpt ?? '')
  .replace(/^\s*[(（]?[A-Ha-h][)）]?\s*[.．、:：)）]\s*/, '')
  .trim();
}

function _extractBalancedJsonObject(raw) {
 const s = String(raw || '').trim();
 const start = s.indexOf('{');
 if (start < 0) return s;
 let depth = 0;
 let inStr = false;
 let escNext = false;
 for (let i = start; i < s.length; i++) {
  const ch = s[i];
  if (escNext) {
   escNext = false;
   continue;
  }
  if (ch === '\\' && inStr) {
   escNext = true;
   continue;
  }
  if (ch === '"') {
   inStr = !inStr;
   continue;
  }
  if (!inStr) {
   if (ch === '{') depth += 1;
   else if (ch === '}') {
    depth -= 1;
    if (depth === 0) return s.slice(start, i + 1);
   }
  }
 }
 return s.slice(start);
}

function _repairJsonForLenientParse(src) {
 const s = String(src || '');
 const out = [];
 const stack = [];
 let inStr = false;
 let isKey = false;
 let expectingKeyOrEnd = false;
 const LATEX_COLLIDE_RE = /^(?:frac|forall|times|text|to(?![a-zA-Z])|theta|tan(?![a-zA-Z])|tau|tilde|beta|binom|bar|bmod|right|rho|ne(?![a-zA-Z])|nabla|nu(?![a-zA-Z])|not(?![a-zA-Z]))/;

 const peekNonWs = (fromIdx) => {
  let j = fromIdx;
  while (j < s.length && /\s/.test(s[j])) j++;
  return { ch: j < s.length ? s[j] : '', idx: j };
 };

 for (let i = 0; i < s.length; i++) {
  const ch = s[i];
  if (!inStr) {
   if (ch === '{') {
    stack.push('{');
    expectingKeyOrEnd = true;
    out.push(ch);
   } else if (ch === '[') {
    stack.push('[');
    expectingKeyOrEnd = false;
    out.push(ch);
   } else if (ch === '}' || ch === ']') {
    stack.pop();
    expectingKeyOrEnd = false;
    out.push(ch);
   } else if (ch === ',') {
    const nxt = peekNonWs(i + 1);
    if (nxt.ch === '}' || nxt.ch === ']') continue; // strip trailing comma
    expectingKeyOrEnd = stack[stack.length - 1] === '{';
    out.push(ch);
   } else if (ch === ':') {
    expectingKeyOrEnd = false;
    out.push(ch);
   } else if (ch === '"') {
    inStr = true;
    isKey = expectingKeyOrEnd;
    out.push(ch);
   } else {
    out.push(ch);
   }
   continue;
  }

  // Inside a JSON string
  if (ch === '\r') continue;
  if (ch === '\n') {
   out.push('\\n');
   continue;
  }
  if (ch === '\t') {
   out.push('\\t');
   continue;
  }
  if (ch === '\\') {
   const next = s[i + 1] || '';
   if (next === '\\') {
    out.push('\\\\');
    i += 1;
    continue;
   }
   if (next === '"') {
    out.push('\\"');
    i += 1;
    continue;
   }
   if (next === 'u' && /^[0-9a-fA-F]{4}$/.test(s.slice(i + 2, i + 6))) {
    out.push(s.slice(i, i + 6));
    i += 5;
    continue;
   }
   // Detect single-backslash LaTeX commands colliding with \f \t \b \r \n (e.g. \frac, \times, \text, \to, \beta, \right, \ne)
   if (LATEX_COLLIDE_RE.test(s.slice(i + 1))) {
    out.push('\\\\');
    continue;
   }
   if ('/bfnrt'.includes(next)) {
    out.push('\\', next);
    i += 1;
    continue;
   }
   // Any other invalid JSON escape (\log, \alpha, \sum, \{, \}, \%, \le, \ge, \sqrt, etc.) -> double escape
   out.push('\\\\');
   continue;
  }
  if (ch === '"') {
   const nxt = peekNonWs(i + 1);
   let isRealClose = false;
   if (isKey) {
    isRealClose = nxt.ch === ':';
   } else {
    const container = stack[stack.length - 1] || '{';
    if (!nxt.ch) {
     isRealClose = true;
    } else if (nxt.ch === '}' || nxt.ch === ']') {
     isRealClose = true;
    } else if (nxt.ch === ',') {
     const afterComma = peekNonWs(nxt.idx + 1);
     if (container === '{') {
      // Must be followed by a JSON object key `"key":` or closing `}`
      isRealClose = afterComma.ch === '}' || (afterComma.ch === '"' && /^"[^"\r\n]{1,48}"\s*:/.test(s.slice(afterComma.idx)));
     } else {
      // Inside array: followed by next JSON value or `]`
      isRealClose = afterComma.ch === ']' || afterComma.ch === '"' || afterComma.ch === '{' || afterComma.ch === '[' || /[-0-9tfn]/.test(afterComma.ch);
     }
    }
   }
   if (isRealClose) {
    inStr = false;
    isKey = false;
    out.push('"');
   } else {
    out.push('\\"');
   }
   continue;
  }
  out.push(ch);
 }
 return out.join('');
}

function _hasCorruptedLatexControlChars(obj) {
 const check = (v) => {
  if (typeof v === 'string') {
   return /[\x08\x0c]/.test(v) || /\t(?:imes|ext|o(?![a-zA-Z])|heta|au|an(?![a-zA-Z])|ilde)/.test(v) || /\r(?:ight|ho)/.test(v);
  }
  if (Array.isArray(v)) return v.some(check);
  if (v && typeof v === 'object') return Object.values(v).some(check);
  return false;
 };
 return check(obj);
}

export function parseLenientBlockJson(raw) {
 const stripped = String(raw || '')
  .replace(/^\uFEFF/, '')
  .replace(/^\s*```[a-zA-Z0-9_-]*[ \t]*\r?\n?/, '')
  .replace(/\r?\n?\s*```\s*$/, '')
  .trim();
 if (!stripped) return null;

 // 1) Fast path: valid JSON without silent \frac/\times control-char corruption
 try {
  const direct = JSON.parse(stripped);
  if (direct && typeof direct === 'object' && !_hasCorruptedLatexControlChars(direct)) {
   return direct;
  }
 } catch {}

 // 2) Lenient state-machine repair on full & balanced `{...}` slice
 const candidates = [stripped];
 const balanced = _extractBalancedJsonObject(stripped);
 if (balanced && balanced !== stripped) candidates.push(balanced);
 for (const cand of candidates) {
  try {
   const repaired = _repairJsonForLenientParse(cand);
   const parsed = JSON.parse(repaired);
   if (parsed && typeof parsed === 'object') return parsed;
  } catch {}
 }

 // 3) Last resort: normalize smart quotes outside/around keys & retry
 try {
  const deQuoted = _extractBalancedJsonObject(stripped).replace(/[“”]/g, '"');
  const parsed = JSON.parse(_repairJsonForLenientParse(deQuoted));
  if (parsed && typeof parsed === 'object') return parsed;
 } catch {}

 return null;
}

function extractFallbackQuizData(raw) {
 const s = String(raw || '').trim();
 if (!s) return null;
 const grabStr = (keys) => {
  for (const k of keys) {
   const re = new RegExp(`"${k}"\\s*:\\s*"([\\s\\S]*?)"\\s*(?:,\\s*"(?:question|stem|options|answer|answer_text|explanation|concept|difficulty|qtype)"\\s*:|\\s*\\}|$)`);
   const m = s.match(re);
   if (m && m[1].trim()) return m[1].replace(/\\"/g, '"').replace(/\\n/g, '\n').trim();
  }
  return '';
 };
 const question = grabStr(['question', 'stem']);
 if (!question) return null;
 let options = [];
 const optM = s.match(/"options"\s*:\s*\[([\s\S]*?)\]/);
 if (optM) {
  const rawArr = optM[1];
  try {
   const parsedArr = JSON.parse(`[${_repairJsonForLenientParse(rawArr)}]`);
   if (Array.isArray(parsedArr)) options = parsedArr.map((x) => String(x || '').trim()).filter(Boolean);
  } catch {
   const parts = rawArr.split(/"\s*,\s*"/).map((p) => p.replace(/^[\s"]+|[\s"]+$/g, '').trim()).filter(Boolean);
   options = parts;
  }
 }
 let answer = 0;
 const ansNumM = s.match(/"answer"\s*:\s*(\d+)/);
 const ansStrM = s.match(/"answer"\s*:\s*"([^"\r\n]+)"/);
 if (ansNumM) answer = Number(ansNumM[1]);
 else if (ansStrM) answer = ansStrM[1].trim();
 const answer_text = grabStr(['answer_text']);
 const explanation = grabStr(['explanation']);
 const concept = grabStr(['concept']);
 return {
  question,
  ...(options.length ? { options } : {}),
  answer,
  ...(answer_text ? { answer_text } : {}),
  ...(explanation ? { explanation } : {}),
  ...(concept ? { concept } : {}),
 };
}

// 全局事件委托：任何视图（对话、笔记、题目解析、弹窗、同步文件）中的代码块与文件卡片均可一键复制，绝不复制题目标准答案本身
if (typeof document !== 'undefined' && !window.__kwGlobalCodeCopyBound) {
 window.__kwGlobalCodeCopyBound = true;
 document.addEventListener('click', (e) => {
  const codeBtn = e.target.closest?.('.copy-code-btn');
  if (codeBtn) {
   e.preventDefault();
   e.stopPropagation();
   const wrap = codeBtn.closest('.code-wrap');
   const codeEl = wrap?.querySelector('pre code') || wrap?.querySelector('pre');
   const raw = codeEl?.textContent || '';
   navigator.clipboard?.writeText(raw);
   const prev = codeBtn.textContent;
   codeBtn.textContent = '已复制';
   toast('代码已复制到剪贴板', '✓');
   setTimeout(() => {
    if (codeBtn.isConnected) codeBtn.textContent = prev || '复制代码';
   }, 1500);
   return;
  }
  const fileBtn = e.target.closest?.('.copy-file-btn');
  if (fileBtn) {
   e.preventDefault();
   e.stopPropagation();
   const raw = fileBtn.dataset.copyText || fileBtn.closest('.file-copy-host')?.dataset.copyText || '';
   navigator.clipboard?.writeText(raw);
   toast('文件内容已复制到剪贴板', '✓');
  }
 });
}
