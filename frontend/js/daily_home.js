/* 知络 KnowWeave · 主界面每日推荐形态渲染器
  - 集成动态旋转五瓣花交互导航 (mountPetalWheel)：花瓣旋转，点击任意花瓣绽放变形切入对应模块
  - 完整支持零用户信息的纯净空状态与一键制定/AI拆解学习目标
  - 数据全部复用 /api/learn/* 与 /api/graph/*，并支持离线缓存兜底
*/
import { api, cacheGet, cacheSet, getApiBase, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang, t, translateUiString } from './i18n.js?v=84';
import { hasConfiguredDirectModel } from './mobile_direct_llm.js?v=84';
import {
 autoDiscoverAndSyncLan,
 getPendingSyncConflicts,
 getSyncedBundle,
 recordLocalCardReviewForSync,
 recordLocalPlanCompletionForSync,
} from './sync_manager.js?v=84';
import { esc, toast, openModal, openServerConfigModal, stripThinkingText, renderStatusMark } from './ui.js?v=84';
import { renderMarkdown, renderInlineMath, truncateMathSafe } from './markdown.js?v=84';
import { getOriginFromEvent } from './transitions.js?v=84';
import { openGoalPlannerModal, openOnboardingModal, syncGlobalDemoModeIndicator } from './onboarding_goals.js?v=84';
import { ICONS } from './icons.js?v=84';
import { buildUnifiedTodayRecs, saveTodayClaim, recordConceptBehaviorEvent, cleanSubjectLabel, cleanReasonText } from './today_rec_store.js?v=84';
import { mountEmptyStarfield } from './starfield_empty.js?v=84';

const BLOCK_SYM = {
 new: ICONS.shapeNew,
 review: ICONS.shapeReview,
 wrong: ICONS.alert,
 practice: ICONS.shapeLearning,
};

const BLOCK_COLOR = {
 new: 'var(--accent)',
 review: 'var(--warn)',
 wrong: 'var(--err)',
 practice: 'var(--ink-2)',
};

function cleanBracketNoise(str) {
  return String(str || '').replace(/[「」『』]/g, '').trim();
}

function cleanPackBoilerplate(str) {
 return String(str || '')
  .replace(/本地内置讲义合集[：:][^·×\n]*/g, '跨科核心讲义')
  .replace(/[（(]\s*\d+\s*[篇题节章]\s*[)）]/g, '')
  .replace(/\s{2,}/g, ' ')
  .trim();
}

function distillConceptShort(raw, maxLen = 10) {
 let s = cleanPackBoilerplate(cleanBracketNoise(raw || ''))
  .replace(/\s*[（(][^）)]*[)）]/g, '')
  .trim();
 if (!s) return '核心概念';
 if (/[：:]/.test(s)) {
  const parts = s.split(/[：:]/).map((x) => x.trim()).filter(Boolean);
  if (parts.length >= 2) s = parts[1];
 }
 if (s.length > maxLen && /[、，]/.test(s)) {
  const segs = s.split(/[、，]/).map((x) => x.trim()).filter(Boolean);
  s = segs[0].length >= 4 ? segs[0] : segs.slice(0, 2).join('·');
 }
 if (s.length > maxLen && /与/.test(s)) {
  const segs = s.split('与').map((x) => x.trim()).filter(Boolean);
  if (segs[0] && segs[0].length >= 5) s = segs[0];
 }
 s = s.replace(/[与和及、·\s]+$/g, '').trim();
 if (s.length > maxLen) {
  const cut = s.slice(0, maxLen - 1).replace(/[与和及、·\s]+$/g, '');
  return `${cut}…`;
 }
 return s || '核心概念';
}

function inferTrueDiscipline(rawName, rawSubject = '') {
 const nameOnly = String(rawName || '');
 const rules = [
  [/傅里叶|微积分|极限|导数|积分|级数|泰勒|拉普拉斯|微分方程|线性代数|特征值|矩阵|正交|概率|贝叶斯/, '高等工程数学'],
  [/线性规划|\bLP\b|\bMIP\b|整数规划|最优化|数学建模|网络优化|网络流|蒙特卡洛|层次分析|预测模型/, '运筹与建模'],
  [/STM32|GPIO|EXTI|NVIC|SPI|I2C|UART|DMA|寄存器|volatile|嵌入式|外设|中断优先级/, '嵌入式系统'],
  [/卡诺图|布尔代数|德摩根|触发器|锁存器|状态机|\bFSM\b|Moore|Mealy|组合逻辑|时序约束|建立时间|竞争.?冒险|格雷码|Gray|数字电路/, '数字逻辑电路'],
  [/\bTCP\b|\bUDP\b|\bHTTP\b|\bIP\b|拥塞控制|可靠传输|滑动窗口|三次握手|路由协议|OSPF|计算机网络/, '计算机网络'],
  [/B\+?\s*树|复合索引|最左前缀|\bSQL\b|MVCC|WAL|事务\s*ACID|崩溃恢复|数据库/, '数据库系统'],
  [/虚拟内存|多级页表|缺页|Belady|进程调度|互斥同步|死锁|信号量|操作系统/, '操作系统'],
  [/Dijkstra|迪杰斯特拉|Kruskal|Prim|AOV|拓扑排序|最短路|\bBFS\b|\bDFS\b|图的遍历|图的存储|邻接表|邻接矩阵|二叉树|红黑树|二分查找|动态规划|贪心|分治/, '算法与图论'],
  [/离散数学|二元关系|命题逻辑|谓词|群论|等价关系|偏序|布尔格/, '离散数学'],
  [/vptr|vtable|虚函数|运行时多态|封装|继承|SOLID|面向对象|RAII|智能指针|asyncio|协程|生成器|装饰器|指针内存|可变默认参数/, '编程语言机理'],
  [/日语|英语|英文|法语|德语|西班牙语|韩语|外语|假名|五段动词|一段动词|て形|助词|时态|虚拟语气|从句|词汇|语法|雅思|托福|JLPT|N[1-5]\b|英文写作/, '外语学习'],
  [/物理|力学|电磁|麦克斯韦|热力学|光学|量子|相对论|牛顿|拉格朗日|哈密顿/, '物理'],
  [/有机化学|无机化学|物理化学|化学反应|分子轨道|电化学|化学键|酸碱平衡/, '化学'],
  [/生物学|细胞|基因|DNA|RNA|蛋白质|代谢|免疫|神经科学|解剖|生理/, '生物与医学'],
  [/经济学|宏观经济|微观经济|供需|边际效用|博弈论|金融|会计|资产定价|货币政策/, '经管与金融'],
 ];
 // 优先仅按概念名本身判定真实学科，绝不被合集包名（如「数据库、OS与网络」）串扰
 for (const [re, label] of rules) {
  if (re.test(nameOnly)) return label;
 }
 const cleanSub = cleanPackBoilerplate(cleanBracketNoise(rawSubject || ''));
 if (!/[、，,/]/.test(cleanSub)) {
  for (const [re, label] of rules) {
   if (re.test(cleanSub)) return label;
  }
 }
 let cleaned = cleanSubjectLabel(cleanSub);
 if (/[：:]/.test(cleaned)) cleaned = cleaned.split(/[：:]/)[0].trim();
 if (/[、，,/与]/.test(cleaned)) {
  const first = cleaned.split(/[、，,/与]/).map((x) => x.trim()).find((x) => x.length >= 2);
  if (first) cleaned = first;
 }
 if (!cleaned || /讲义|合集|知识库|会话文件/.test(cleaned)) return '跨科关联';
 return cleaned.length > 6 ? cleaned.slice(0, 6) : cleaned;
}

function areSameTopicOrDiscipline(fullA, fullB, domA, domB) {
 if (domA && domB && domA === domB && domA !== '跨科关联') return true;
 const norm = (s) => String(s || '').toLowerCase().replace(/[\s：:、，,（）()·\-_]/g, '');
 const a = norm(fullA);
 const b = norm(fullB);
 if (!a || !b) return true;
 if (a === b || (a.length >= 4 && b.includes(a)) || (b.length >= 4 && a.includes(b))) return true;
 const grams = (str) => {
  const set = new Set();
  for (let i = 0; i < str.length - 1; i++) set.add(str.slice(i, i + 2));
  return set;
 };
 const ga = grams(a);
 const gb = grams(b);
 if (!ga.size || !gb.size) return false;
 let inter = 0;
 for (const g of ga) if (gb.has(g)) inter++;
 const jaccard = inter / (ga.size + gb.size - inter);
 return jaccard >= 0.42;
}

function extractDomainFromName(raw, fallback = '关联学科') {
 return inferTrueDiscipline(raw, fallback);
}

function formatCleanInsight(ins) {
 let rawTitle = cleanPackBoilerplate(cleanBracketNoise(ins?.title || '')).replace(/^新关联[：:]\s*/, '');
 const rawSides = rawTitle.split(/\s*↔\s*/).map((x) => x.trim()).filter(Boolean);
 const sideA = rawSides[0] || '';
 const sideB = rawSides[1] || '';
 const shortA = distillConceptShort(sideA, 12);
 let shortB = distillConceptShort(sideB, 12);
 if (shortA && shortB && shortA === shortB && sideB) {
  shortB = sideB.length > 12 ? `${sideB.slice(0, 11)}…` : sideB;
 }
 const cleanPairTitle = sideA && sideB ? `${shortA} ↔ ${shortB}` : rawTitle || '跨学科概念关联';

 let rawDetail = cleanPackBoilerplate(cleanBracketNoise(ins?.detail || ''));
 let scorePct = null;
 const pctMatch = rawDetail.match(/(?:关联度|相似度)\s*([0-9.]+)\s*(%)?/);
 if (pctMatch) {
  const num = Number(pctMatch[1]);
  scorePct = pctMatch[2] === '%' || num > 1 ? Math.round(num) : Math.round(num * 100);
 }
 const oldMatch = rawDetail.match(/（([^（）]{2,18})）与.+?（([^（）]{2,18})）语义相近（相似度\s*([0-9.]+)）/);
 if (oldMatch) {
  scorePct = Math.round(Number(oldMatch[3] || 0.78) * 100);
  rawDetail = `${cleanPackBoilerplate(oldMatch[1])} × ${cleanPackBoilerplate(oldMatch[2])} · 底层模型与推导结构可相互迁移印证`;
 } else {
  rawDetail = rawDetail
   .replace(/·?\s*关联度\s*\d+%/g, '')
   .replace(/\s*·\s*·\s*/g, ' · ')
   .trim();
 }
 return {
  title: cleanPairTitle,
  fullA: sideA || shortA,
  fullB: sideB || shortB,
  shortA,
  shortB,
  scorePct,
  detail: rawDetail,
 };
}

/** SVG 文本不能自动换行：把概念名按「：」取主名后均衡折行，避免留孤字与底部百分比重叠。 */
function svgNameLines(name, perLine = 8, maxLines = 2) {
 const main = String(name || '').split(/[：:]/)[0].trim() || String(name || '').trim();
 const chars = Array.from(main);
 if (chars.length <= perLine + 1) return [main];
 if (maxLines === 2 && chars.length <= perLine * 2) {
  const splitAt = Math.ceil(chars.length / 2);
  return [chars.slice(0, splitAt).join(''), chars.slice(splitAt).join('')];
 }
 const lines = [];
 for (let i = 0; i < chars.length && lines.length < maxLines; i += perLine) lines.push(chars.slice(i, i + perLine).join(''));
 if (chars.length > perLine * maxLines) lines[maxLines - 1] = `${lines[maxLines - 1].slice(0, -1)}…`;
 return lines;
}
function svgNameTspans(name, x, perLine = 8) {
 return svgNameLines(name, perLine)
  .map((ln, i) => `<tspan x="${x}" dy="${i ? '1.25em' : '0'}">${esc(ln)}</tspan>`)
  .join('');
}
/**
 * Line & Inversion（线与反演）学习路径精密几何徽章（中心位于 (cx, cy)，外环半径 14.5）
 * - 外圈轨道 + 四方位罗盘微刻度 + 顺时针真实掌握度进度弧
 * - 内部数学几何基元按状态/分区严格区分：
 *   anchor（今日锚点）= 双环星芒准星；red（红区前置）= 警醒内接三角+中心核；
 *   yellow（黄区待稳）= 双层同心菱晶；green/mastered（已稳闭环）= 完整光环+反演圆心对勾；
 *   learning（在学演进）= 内接圆角方阵+核心点；new（未开始）= 虚线环+空心正三角。
 */
function renderPathMedallionSVG(cx, cy, { status = 'new', mastery = 0, zone = '' } = {}) {
 const m = Math.max(0, Math.min(1, Number(mastery || 0)));
 const isMastered = zone === 'green' || status === 'mastered';
 const isRed = zone === 'red';
 const isYellow = zone === 'yellow';
 const isAnchor = zone === 'anchor';
 const isLearning = !isMastered && !isRed && !isYellow && !isAnchor && status === 'learning';

 const col = isRed
  ? 'var(--err)'
  : isYellow
  ? 'var(--warn)'
  : isMastered
  ? 'var(--ok)'
  : isAnchor || isLearning
  ? 'var(--accent)'
  : 'var(--ink-3)';

 const rOuter = 14.5;
 const circ = 2 * Math.PI * rOuter;
 const arcLen = isMastered ? circ : Math.max(m > 0 ? circ * 0.08 : 0, circ * m);
 const dashOff = (circ - arcLen).toFixed(2);
 const softBg = isRed
  ? 'color-mix(in srgb, var(--err) 10%, var(--bg-elev))'
  : isYellow
  ? 'color-mix(in srgb, var(--warn) 10%, var(--bg-elev))'
  : isMastered
  ? 'color-mix(in srgb, var(--ok) 11%, var(--bg-elev))'
  : isAnchor
  ? 'color-mix(in srgb, var(--accent) 12%, var(--bg-elev))'
  : 'var(--bg-elev)';

 let coreSVG = '';
 if (isAnchor) {
  // 今日当前锚点：反演罗盘八芒星 + 内环
  coreSVG = `
   <circle cx="0" cy="0" r="8.6" fill="none" stroke="${col}" stroke-width="1" opacity="0.48"/>
   <polygon points="0,-7.2 2.1,-2.1 7.2,0 2.1,2.1 0,7.2 -2.1,2.1 -7.2,0 -2.1,-2.1" fill="${col}" opacity="0.18" stroke="${col}" stroke-width="1.25" stroke-linejoin="round"/>
   <circle cx="0" cy="0" r="2.2" fill="${col}"/>
  `;
 } else if (isRed) {
  // 红区薄弱前置：精密内接正三角 + 中心警示核点
  coreSVG = `
   <polygon points="0,-7.4 6.8,5 -6.8,5" fill="${col}" fill-opacity="0.12" stroke="${col}" stroke-width="1.35" stroke-linejoin="round"/>
   <line x1="0" y1="-3.1" x2="0" y2="0.8" stroke="${col}" stroke-width="1.45" stroke-linecap="round"/>
   <circle cx="0" cy="3.1" r="1.05" fill="${col}"/>
  `;
 } else if (isYellow) {
  // 黄区待巩固前置：双层反演菱晶
  coreSVG = `
   <polygon points="0,-7.6 7.6,0 0,7.6 -7.6,0" fill="${col}" fill-opacity="0.11" stroke="${col}" stroke-width="1.3" stroke-linejoin="round"/>
   <polygon points="0,-3.4 3.4,0 0,3.4 -3.4,0" fill="none" stroke="${col}" stroke-width="1.15" stroke-linejoin="round"/>
  `;
 } else if (isMastered) {
  // 绿区 / 已掌握：闭合双环 + 极简对勾
  coreSVG = `
   <circle cx="0" cy="0" r="8.4" fill="${col}" fill-opacity="0.14" stroke="${col}" stroke-width="1.2"/>
   <path d="M -3.8 0.3 L -1.1 3.1 L 4.1 -2.8" fill="none" stroke="${col}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"/>
  `;
 } else if (isLearning) {
  // 在学演进：内接圆角方阵 + 中心核点
  coreSVG = `
   <rect x="-6.1" y="-6.1" width="12.2" height="12.2" rx="2.4" fill="${col}" fill-opacity="0.10" stroke="${col}" stroke-width="1.3"/>
   <circle cx="0" cy="0" r="2.1" fill="${col}"/>
  `;
 } else {
  // 未开始：空心极简正三角
  coreSVG = `
   <polygon points="0,-6.6 6,4.6 -6,4.6" fill="none" stroke="${col}" stroke-width="1.25" stroke-linejoin="round" opacity="0.85"/>
   <circle cx="0" cy="1.1" r="1.1" fill="${col}" opacity="0.55"/>
  `;
 }

 const isDashedTrack = !isMastered && !isAnchor && m === 0;
 return `
  <g transform="translate(${cx}, ${cy})">
   <g class="kw-path-medallion">
    ${isAnchor ? `<circle cx="0" cy="0" r="18.2" fill="none" stroke="${col}" stroke-width="0.9" stroke-dasharray="2.5 3.5" opacity="0.45"/>` : ''}
    <circle cx="0" cy="0" r="${rOuter}" fill="${softBg}" stroke="var(--line-2)" stroke-width="1" ${isDashedTrack ? 'stroke-dasharray="2.5 2.5"' : ''}/>
    <g stroke="var(--ink-3)" stroke-width="0.9" opacity="0.42" stroke-linecap="round">
     <line x1="0" y1="-16.4" x2="0" y2="-14.7"/>
     <line x1="0" y1="14.7" x2="0" y2="16.4"/>
     <line x1="-16.4" y1="0" x2="-14.7" y2="0"/>
     <line x1="14.7" y1="0" x2="16.4" y2="0"/>
    </g>
    ${
     arcLen > 0
      ? `<circle cx="0" cy="0" r="${rOuter}" fill="none" stroke="${col}" stroke-width="2" stroke-linecap="round"
         stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${dashOff}" transform="rotate(-90)"/>`
      : ''
    }
    ${coreSVG}
   </g>
  </g>
 `;
}

function statusShapeSVG(status) {
 if (status === 'mastered') return '<circle cx="12" cy="12" r="7.6"/>';
 if (status === 'review') return '<polygon points="12,3.2 20.8,12 12,20.8 3.2,12"/>';
 if (status === 'learning') return '<rect x="5.2" y="5.2" width="13.6" height="13.6" rx="2.4"/>';
 return '<polygon points="12,3.2 20.6,18.2 3.4,18.2"/>';
}

function statusColor(status) {
 if (status === 'mastered') return 'var(--ok)';
 if (status === 'review') return 'var(--warn)';
 if (status === 'learning') return 'var(--accent)';
 return 'var(--ink-3)';
}

function daysUntil(dateStr) {
 if (!dateStr) return null;
 const m = String(dateStr).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
 if (!m) return null;
 const now = new Date();
 const targetUtc = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
 const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
 return Math.max(0, Math.round((targetUtc - todayUtc) / 86400000));
}

export class DailyHomeController {
 constructor(chatCtrl) {
  this.chat = chatCtrl;
  this.app = chatCtrl.app;
  this.data = null;
  this.cardIdx = 0;
  this.offline = false;
  this.loading = false;
  this._calMonthOffset = 0;
  this._calSelectedDate = null;
  this._calDayCache = {};
  this._calMonthCache = {};
  this._planDrawerOpen = false;
  this._dirty = false;
  this._insightIdx = 0;
  if (typeof window !== 'undefined' && !window.__kwDailyDirtyBound) {
   window.__kwDailyDirtyBound = true;
   window.addEventListener('kw:daily-dirty', () => {
    this._dirty = true;
    this._calDayCache = {};
    this._calMonthCache = {};
   });
  }
 }

 _monthStrForOffset(offset = 0, now = new Date()) {
  const d = new Date(now.getFullYear(), now.getMonth() + Number(offset || 0), 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
 }

 async load(force = false) {
  if (this.loading && !force) return;
  this.loading = true;
  try {
   const curMonth = this._monthStrForOffset(this._calMonthOffset || 0);
   const results = await Promise.allSettled([
    api.get('/api/learn/plan'),
    api.get('/api/learn/cards/due?limit=20'),
    api.get('/api/learn/wrong'),
    api.get('/api/learn/recommendations'),
    api.get('/api/learn/goals'),
    api.get('/api/learn/report'),
    api.get('/api/graph/insights?limit=16'),
    api.get('/api/graph/concepts'),
    api.get('/api/learn/today-queue?limit=32'),
    api.get('/api/learn/adaptive-home'),
    api.get('/api/learn/prereq-diagnostics'),
    api.get('/api/learn/cross-insights?limit=6'),
    api.get('/api/learn/extensions?limit=6'),
    api.get(`/api/learn/calendar?month=${encodeURIComponent(curMonth)}`),
    api.get('/api/learn/learning-paths?limit=16'),
   ]);

   const allFailed = results.every((r) => r.status === 'rejected');
   if (allFailed) {
    this.offline = true;
    const cached = cacheGet('daily_bundle');
    if (cached) {
     this.data = cached;
     return;
    }
   } else {
    this.offline = false;
   }

   const val = (i, fallback) => (results[i].status === 'fulfilled' ? results[i].value : fallback);
   const plan = val(0, { total_minutes: 0, blocks: [], progress: { done: 0, total: 0, ratio: 0 } });
   const cards = val(1, []);
   const wrong = val(2, []);
   const recs = val(3, []);
   const goals = val(4, []);
   const report = val(5, {
    minutes: 0,
    attempts: 0,
    correct: 0,
    accuracy: null,
    reviews: 0,
    wrong: { active: 0, graduated: 0 },
    daily: [],
    suggestions: [],
   });
   const insights = val(6, []);
   const concepts = val(7, []);
   let todayQueue = val(8, null);
   const adaptive = val(9, null);
   const prereqDiag = val(10, null);
   const crossInsights = val(11, null);
   const extensions = val(12, []);
   const calMonth = val(13, null);
   const learningPathsRaw = val(14, null);
   if (calMonth?.month) {
    this._calMonthCache[calMonth.month] = calMonth;
   }
   if (!todayQueue) {
    todayQueue = await this._buildOfflineTodayQueue({ cards, wrong, concepts });
   }

   let learningPaths = learningPathsRaw && typeof learningPathsRaw === 'object'
    ? {
       tracks: Array.isArray(learningPathsRaw.tracks) ? learningPathsRaw.tracks : [],
       total_tracks: Number(learningPathsRaw.total_tracks || 0),
       recent_sessions: Array.isArray(learningPathsRaw.recent_sessions) ? learningPathsRaw.recent_sessions : [],
       active_id: learningPathsRaw.active_id || '',
       active_path: learningPathsRaw.active_path || null,
      }
    : { tracks: [], total_tracks: 0, recent_sessions: [], active_id: '', active_path: null };

   // 若用户刚手动切换过某条在学路径且该节点仍在候选中，则保留选中并拉取其最新路径
   if (
    this._selectedPathId &&
    learningPaths.tracks.some((tr) => tr.id === this._selectedPathId) &&
    this._selectedPathId !== learningPaths.active_id &&
    !this.offline
   ) {
    try {
     const customDetail = await api.get(`/api/learn/learning-paths/${encodeURIComponent(this._selectedPathId)}`);
     if (customDetail) {
      learningPaths.active_id = this._selectedPathId;
      learningPaths.active_path = customDetail;
     }
    } catch {}
   } else if (learningPaths.active_id) {
    this._selectedPathId = learningPaths.active_id;
   }

   let pathConcepts = Array.isArray(learningPaths.active_path?.nodes) ? learningPaths.active_path.nodes : [];
   const activeGoals = (goals || []).filter((g) => g.active);
   const heroTarget = this._pickHeroConcept(plan, concepts, activeGoals.length ? activeGoals : goals);
   const pathTargetId = learningPaths.active_id || prereqDiag?.anchor?.id || heroTarget?.id;
   if (!pathConcepts.length && pathTargetId && !this.offline) {
    try {
     const pRes = await api.get(`/api/graph/path?target=${encodeURIComponent(pathTargetId)}`);
     pathConcepts = (pRes.concepts || []).filter(Boolean);
    } catch {}
   }

   this.data = {
    plan,
    cards,
    wrong,
    recs,
    goals,
    report,
    insights,
    concepts,
    pathConcepts,
    learningPaths,
    todayQueue,
    adaptive,
    prereqDiag: learningPaths.active_path?.diagnostics || prereqDiag,
    crossInsights,
    extensions,
    calMonth,
   };
   this._dirty = false;
   if (!this.offline) {
    cacheSet('daily_bundle', this.data);
   }
   if (this.cardIdx >= cards.length) this.cardIdx = 0;
  } finally {
   this.loading = false;
  }
 }

 async _buildOfflineTodayQueue({ cards = [], wrong = [], concepts = [] }) {
  const bundle = await getSyncedBundle().catch(() => null);
  const localNotes = (bundle?.notes || []).filter((n) => !n.is_memory);
  let cfg = { exam_date: '', daily_minutes: 60, buffer_days: 3, rollover_hour: 0 };
  try {
   const raw = localStorage.getItem('kw_sprint_cfg_v1');
   if (raw) cfg = { ...cfg, ...JSON.parse(raw) };
  } catch {}
  const items = [];
  (cards || []).slice(0, 10).forEach((c) => {
   items.push({ id: `card:${c.id}`, kind: 'card', ref_id: c.id, title: truncateMathSafe(c.front || '复习卡', 56), subtitle: '到期闪卡复习', card: c });
  });
  (wrong || []).slice(0, 8).forEach((w) => {
   items.push({ id: `wrong:${w.question_id}`, kind: 'wrong', ref_id: w.question_id, title: truncateMathSafe(w.question?.stem || w.stem || '错题', 56), subtitle: '错题待重做', wrong: w });
  });
  (concepts || []).filter((c) => Number(c.mastery || 0) < 0.72).slice(0, 8).forEach((c) => {
   items.push({ id: `node:${c.id}`, kind: 'node', ref_id: c.id, title: c.name, subtitle: `掌握度 ${Math.round((c.mastery || 0) * 100)}%`, mastery: Math.round((c.mastery || 0) * 100), concept: c });
  });
  localNotes.slice(0, 6).forEach((n) => {
   items.push({ id: `note:${n.path}`, kind: 'note', ref_id: n.path, title: n.title || n.path, subtitle: '离线同步笔记待回顾' });
  });
  return {
   effective_today: new Date().toISOString().slice(0, 10),
   sprint_config: cfg,
   days_to_exam: null,
   in_pre_exam_buffer: false,
   counts: {
    cards: items.filter((x) => x.kind === 'card').length,
    wrong: items.filter((x) => x.kind === 'wrong').length,
    nodes: items.filter((x) => x.kind === 'node').length,
    notes: items.filter((x) => x.kind === 'note').length,
    total: items.length,
   },
   items,
  };
 }

 _pickHeroConcept(plan, concepts, goals) {
  const realConcepts = (concepts || []).filter((c) => c && c.kind !== 'idea');
  const findReal = (idOrName) => {
   const raw = String(idOrName || '').trim();
   if (!raw) return null;
   const low = raw.toLowerCase();
   return realConcepts.find((c) => String(c.id || '') === raw || String(c.name || '').trim().toLowerCase() === low) || null;
  };
  const newBlock =
   (plan?.blocks || []).find((b) => b.kind === 'new' && !b.done) ||
   (plan?.blocks || []).find((b) => b.kind === 'new');

  // 1) 若今日主线已实时切换到当前实质学习主题，优先返回该主题（即便概念尚未入图也绝不回退到旧预设专业）
  const ml = plan?.mainline || null;
  if (ml?.topic && ml.source === 'activity' && !plan?.pinned) {
   const mlHit = findReal(ml.concept_id) || findReal(ml.topic);
   if (mlHit) return mlHit;
   return {
    id: ml.concept_id || '',
    name: ml.topic,
    subject: ml.subject || newBlock?.subject || '',
    summary: ml.summary || newBlock?.detail || '已随当前学习主题实时切换今日主线',
    mastery: Number(newBlock?.mastery || 0),
    status: 'learning',
    _fromMainline: true,
   };
  }
  if (newBlock) {
   const refHit = findReal(newBlock.concept_id || newBlock.refs?.[0]) || findReal(newBlock.concept_name);
   if (refHit) return refHit;
   const cleanName = String(newBlock.concept_name || newBlock.title || '')
    .replace(/^(?:学习新概念|前置补漏)[：:\s]*/, '')
    .trim();
   if (cleanName) {
    return {
     id: newBlock.concept_id || '',
     name: cleanName,
     subject: newBlock.subject || '',
     summary: newBlock.detail || '',
     mastery: Number(newBlock.mastery || 0),
     status: newBlock.concept_status || 'learning',
    };
   }
  }
  const learning = realConcepts.filter((c) => c.status === 'learning');
  if (learning.length) return learning[0];
  const latestGoal = goals?.length ? goals[goals.length - 1] : null;
  const goalConceptName = latestGoal?.concepts?.[0];
  if (goalConceptName) {
   const hit = findReal(goalConceptName);
   if (hit) return hit;
  }
  return realConcepts[0] || null;
 }

 renderInto(container) {
  if (!container) return;
  this._stopAstroRaf?.();
  this._stopAstroRaf = null;
  this._stopInsightRaf?.();
  this._stopInsightRaf = null;
  const d = this.data || {
   plan: { total_minutes: 0, blocks: [], progress: { done: 0, total: 0, ratio: 0 } },
   cards: [],
   wrong: [],
   recs: [],
   goals: [],
   report: {
    minutes: 0,
    attempts: 0,
    correct: 0,
    accuracy: null,
    reviews: 0,
    wrong: { active: 0, graduated: 0 },
    daily: [],
    suggestions: [],
   },
   insights: [],
   concepts: [],
   pathConcepts: [],
  };
  const {
   plan,
   cards,
   wrong,
   recs,
   goals,
   report,
   insights,
   concepts,
   pathConcepts,
   adaptive: rawAdaptive,
   prereqDiag = null,
   crossInsights = null,
   extensions = [],
   calMonth = null,
  } = d;
  const adaptive = rawAdaptive || {
   stage_key: 'neutral',
   has_identity: false,
   stage_label: '纯净中立模式',
   headline: t('home.empty_title'),
   tagline: t('home.empty_sub'),
   recommended_block_minutes: 25,
   tone_badge: '节奏中 · 直接讲授 · 文字为主',
   active_strategy: { id: 'example_analogy', name: '例子先行+类比', label: '' },
   adapt_state: { pace: 'normal', label: '保持当前节奏' },
   prefs_summary: { rules_count: 0, rules_preview: [] },
   starter_prompts: [],
   calibration_chips: [
    { id: 'slower', label: '放慢·多举生活例子', desc: '降低单步难度，多举生活类比', active: false },
    { id: 'faster', label: '加快·加深原理推导', desc: '减少铺垫，直接推导与反例', active: false },
    { id: 'more_visual', label: '多配图解·直觉优先', desc: '关键步骤配图解流程图', active: false },
    { id: 'more_code', label: '多看代码与完整例题', desc: '代码与完整例题拆解', active: false },
    { id: 'more_socratic', label: '先提问引导我思考', desc: '苏格拉底追问启发自推', active: false },
   ],
  };

  const lang = getUiLang();
  const tx = (zh, en, ja) => (lang === 'en' ? en : lang === 'ja' ? ja : zh);
  const now = new Date();
  const wk = '日一二三四五六'[now.getDay()];
  const dateHeaderLine =
   lang === 'en'
    ? new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', weekday: 'short' }).format(now)
    : lang === 'ja'
    ? `${now.getMonth() + 1}月${now.getDate()}日（${wk}）`
    : `${now.getMonth() + 1} 月 ${now.getDate()} 日 · 周${wk}`;
  const hr = now.getHours();
  const greetWord =
   hr < 6
    ? tx('夜深了', 'Good late evening', '遅くまでお疲れさまです')
    : hr < 12
    ? tx('早上好', 'Good morning', 'おはようございます')
    : hr < 18
    ? tx('下午好', 'Good afternoon', 'こんにちは')
    : tx('晚上好', 'Good evening', 'こんばんは');
  const rawName = document.getElementById('userDisplayName')?.textContent?.trim() || '';
  const defaultLearnerNames = new Set(['学习者', 'Learner', '学習者']);
  const greetTitle =
   rawName && !defaultLearnerNames.has(rawName)
    ? lang === 'en'
      ? `${greetWord}, ${rawName}`
      : lang === 'ja'
      ? `${greetWord}、${rawName}さん`
      : `${greetWord}，${rawName}`
    : greetWord;

  const activeGoals = (goals || []).filter((g) => g.active);
  const goal = activeGoals[activeGoals.length - 1] || goals[goals.length - 1] || null;
  const remDays =
   goal && goal.days_remaining !== undefined && goal.days_remaining !== null
    ? Number(goal.days_remaining)
    : goal
    ? daysUntil(goal.target_date)
    : null;
  const progRatio = Number(plan.progress?.ratio || 0);
  const progPct = Math.round(progRatio * 100);
  const planInProg = Number(plan.progress?.in_progress || 0);
  const planDone = Number(plan.progress?.done || 0);
  const localIsoFallback = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  const todayIsoKey = plan.date || report?.until || localIsoFallback;
  const reportTodayRow = (report?.daily || []).find((r) => r?.date === todayIsoKey) || null;
  const todayReviewsCnt = Number(plan.today_reviews ?? plan.progress?.today_reviews ?? reportTodayRow?.reviews ?? 0);
  const distinctCardsCount = new Set((cards || []).map((c) => c?.id).filter(Boolean)).size || cards.length;
  const planPinned = Boolean(plan.pinned);
  const mainlineInfo = plan.mainline || null;
  try {
   // 手机功能球外圈细环显示今日计划进度
   window.__kwPlanProgress = plan.progress || null;
   window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail: plan.progress || null }));
  } catch {}
  const ringLen = 175.9;
  const ringOffset = (ringLen * (1 - Math.min(1, Math.max(0, progRatio)))).toFixed(1);
  const paceLabel = !goal && !(plan.blocks || []).length
   ? { text: tx('点击制定首个目标 →', 'Set your first goal →', '最初の目標を設定 →'), color: 'var(--accent)' }
   : progRatio >= 0.7 || (plan.blocks?.length && planDone >= plan.blocks.length)
   ? { text: tx('今日进度领先', 'Ahead of pace', '順調に進行中'), color: 'var(--ok)' }
   : planDone > 0 || planInProg > 0 || progRatio > 0 || plan.progress?.status === 'in_progress'
   ? { text: planInProg > 0 && !planDone ? tx(`进行中 · ${planInProg} 项`, `In progress · ${planInProg}`, `進行中 · ${planInProg} 件`) : tx('进行中', 'In progress', '進行中'), color: 'var(--ok)' }
   : { text: tx('今日待启动', 'Ready to start', '開始待ち'), color: 'var(--ink-3)' };

  const hero = this._pickHeroConcept(plan, concepts, activeGoals.length ? activeGoals : goals);
  const heroTitlePrelim = hero?.name || '';
  const activeSessionsList = (this.chat.sessions || []).filter((s) => !s.archived && !s.ended);
  const genericSessReEarly = /^(?:新对话|学习会话|导师会话|费曼会话|出题会话|精读会话|对照推演会话|AI\s*对话|对话)$/i;
  const meaningfulSessions = activeSessionsList.filter(
   (s) => Number(s.message_count || 0) > 0 || (s.title && !genericSessReEarly.test(String(s.title).trim()))
  );
  const sameTopicSess = heroTitlePrelim
   ? meaningfulSessions.find((s) => {
      const st = String(s.topic || s.title || '').toLowerCase();
      return st.includes(heroTitlePrelim.toLowerCase());
     })
   : null;
  const otherTopicSess = meaningfulSessions.find((s) => !sameTopicSess || s.id !== sameTopicSess.id) || null;
  const hasMeaningfulSess = Boolean(otherTopicSess);
  const lastSess = otherTopicSess || null;

  const heroWrongCount = hero
   ? wrong.filter((w) => {
     const q = w.question || w;
     const stem = q.stem || '';
     const qConcepts = q.concepts || [];
     return stem.includes(hero.name) || qConcepts.includes(hero.name);
    }).length
   : 0;

  const curCard = cards[this.cardIdx] || null;
  const gaps = (recs || []).filter((r) => r.kind === 'gap');
  const insightRecs = (recs || []).filter((r) => r.kind === 'insight');
  const parkingRecs = (recs || []).filter((r) => r.kind === 'parking');
  const topInsight = insights?.[0] || null;
  const tutorTitle = translateUiString(this.app.tutorName || 'AI 导师');
  const trackCnt = (this.app.userTracks || []).length;
  const tracksExtra = trackCnt ? tx(` · ${trackCnt} 专题`, ` · ${trackCnt} tracks`, ` · ${trackCnt} テーマ`) : '';
  const showServerBtn = this.offline || isNativeMobileShell() || Boolean(localStorage.getItem('kw_api_base'));
  const hasDirectLlm = hasConfiguredDirectModel();
  /* 状态文案如实反映模型配置：未配置真实模型（路由到内置 mock）时不再写「已就绪」 */
  const chatMetaForStatus = this.app?.chat?.meta || {};
  const routedTutorId = chatMetaForStatus.routes?.tutor || chatMetaForStatus.routes?.chat || '';
  const tutorIsDemo = !hasDirectLlm && (this.offline || (chatMetaForStatus.demo_mode === true) || (Array.isArray(chatMetaForStatus.models) && chatMetaForStatus.models.length > 0 && (!routedTutorId || routedTutorId === 'mock')));
  const tutorStatusShort = tutorIsDemo ? tx('离线演示模式', 'Offline Demo Mode', 'オフラインデモ') : tx(`${esc(tutorTitle)} 已就绪`, `${esc(tutorTitle)} Ready`, `${esc(tutorTitle)} 準備完了`);
  const tutorStatusLong = tutorIsDemo ? tx('◇ 离线演示模式 · 未配置云端密钥，零报错畅游全功能（随时可配模型）', '◇ Offline Demo Mode · Zero-error preview without an API key (connect anytime)', '◇ オフラインデモモード · キー未設定でもエラーなしで体験可能') : tx(`${esc(tutorTitle)} 已就绪`, `${esc(tutorTitle)} Ready`, `${esc(tutorTitle)} 準備完了`);
  const hideOfflineBanner = sessionStorage.getItem('kw_hide_daily_offline') === '1';
  const conflictCnt = getPendingSyncConflicts().length;
  const tq = d.todayQueue || { items: [], counts: { cards: 0, wrong: 0, nodes: 0, notes: 0, total: 0 }, sprint_config: { rollover_hour: 0, buffer_days: 3, daily_minutes: 60 } };
  const tqFilter = this._tqFilter || 'all';
  const tqFiltered = tqFilter === 'all' ? (tq.items || []) : (tq.items || []).filter((it) => it.kind === tqFilter);
  const TQ_KIND_LBL = { card: '闪卡', wrong: '错题', node: '薄弱节点', note: '笔记' };
  const TQ_KIND_CLS = { card: 'accent', wrong: 'err', node: 'warn', note: 'ok' };
  const tqExpanded = Boolean(this._tqExpanded);
  const genericSessRe = /^(?:新对话|学习会话|对照推演会话|AI\s*对话|对话)$/i;
  const hasHistory = (this.chat?.sessions || []).some(
   (s) => Number(s.message_count || 0) > 0 || (s.title && !genericSessRe.test(String(s.title).trim()))
  );
  const recBundle = buildUnifiedTodayRecs({
   dailyData: d,
   kbs: this.chat?.meta?.kbs || [],
   userTracks: this.app?.userTracks || [],
   offset: this.chat?.starterOffset || 0,
   preferBeyondPlan: true,
   hasHistory,
  });
  const isLocalPreviewHost = typeof location !== 'undefined' && (location.hostname === '127.0.0.1' || location.hostname === 'localhost');
  const forcePreviewEmpty = isLocalPreviewHost && new URLSearchParams(location.search || '').get('kw_preview_empty') === '1';
  const forcePreviewBanner = isLocalPreviewHost && new URLSearchParams(location.search || '').get('kw_preview_banner') === '1';
  const isBrandNewEmpty = Boolean(
   forcePreviewEmpty ||
   (recBundle.isEmptyUser &&
    !goal &&
    !(plan.blocks || []).length &&
    !cards.length &&
    !wrong.length &&
    !concepts.length &&
    !(tq.items || []).length)
  );
  const priNew = recBundle.primaryNew;
  const priRev = recBundle.primaryReview;
  const heroTitle = hero?.name || priNew?.title || '开启今日学习主线';
  const heroSubjClean = cleanSubjectLabel(hero?.subject || priNew?.subject || '');
  const heroDesc = cleanReasonText(
   hero?.summary ||
   priNew?.reason ||
   '从已掌握的前置概念出发，结合个人记忆与图解循序展开。'
  );
  const heroChainNodes = (() => {
   const src = (pathConcepts && pathConcepts.length >= 2 ? pathConcepts : (concepts || []).filter((c) => c.kind !== 'idea')).slice(0, 8);
   if (!src.length) return [];
   const idx = src.findIndex((c) => c.name === heroTitle || (hero?.id && c.id === hero.id));
   if (idx > 0) return src.slice(Math.max(0, idx - 1), idx + 2);
   return src.slice(0, 3);
  })();
  const realConcepts = (concepts || []).filter((c) => c.kind !== 'idea');
  const mSum = plan.mastery_summary || {};
  const masteredConceptCnt = mSum.mastered ?? realConcepts.filter((c) => c.status === 'mastered').length;
  const learningConceptCnt = mSum.learning ?? realConcepts.filter((c) => c.status === 'learning').length;
  const totalConceptCnt = mSum.total ?? realConcepts.length;
  const masteredPct = totalConceptCnt ? Math.round((masteredConceptCnt / totalConceptCnt) * 100) : 0;
  const avgMasteryPct = Math.round(
   Number(
    mSum.avg_mastery !== undefined
     ? mSum.avg_mastery
     : totalConceptCnt
     ? realConcepts.reduce((acc, c) => acc + Number(c.mastery || 0), 0) / totalConceptCnt
     : 0
   ) * 100
  );
  const normReportDaily = this._normalizeReportDaily(report);
  const displayReportMinutes = (() => {
   const sumDaily = normReportDaily.reduce((acc, r) => acc + Number(r.minutes || 0), 0);
   if (sumDaily > 0) return sumDaily;
   const m = Number(report.minutes || 0);
   if (m > 0) return m;
   const att = Number(report.attempts || 0);
   const rev = Number(report.reviews || 0);
   return att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
  })();
  const planHeaderMinutes = (plan.blocks || []).length
   ? Number(plan.progress?.minutes_total || plan.total_minutes || 0)
   : Number(plan.total_minutes || 0);
  const todayCardsCnt = Number(tq.counts?.cards ?? 0);
  const todayWrongCnt = Number(tq.counts?.wrong ?? 0);
  const todayNotesCnt = Number(tq.counts?.notes ?? 0);
  const todayPlanPendingCnt = (plan.blocks || []).filter((b) => !b.done).length;
  const todayPlanFocusCnt = Number(tq.counts?.plan_focus ?? todayPlanPendingCnt);
  const todayActionTotal =
   tq.counts?.today_total !== undefined && tq.counts?.today_total !== null
    ? Number(tq.counts.today_total)
    : todayCardsCnt + todayWrongCnt + todayNotesCnt + todayPlanFocusCnt;
  const backlogNodesCnt = Number(tq.counts?.backlog_nodes ?? tq.counts?.nodes ?? 0);
  const todayActionPreview = [
   ...(tq.items || []).filter((it) => it.kind !== 'node'),
   ...(tq.items || []).filter((it) => it.kind === 'node'),
  ].slice(0, 3);

  const isMob = isNativeMobileShell() || (typeof window !== 'undefined' && (window.innerWidth || 1280) <= 860);
  container.innerHTML = `
   <div class="daily-topbar">
    <button type="button" class="icon-btn mobile-bar" id="btnDailyMobileSb" title="打开对话列表" aria-label="打开对话列表">
     <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M2 4h12M2 8h12M2 12h12"/></svg>
    </button>
    <button type="button" class="icon-btn kw-expand-sb-btn hide-on-mobile" id="btnDailyExpandSb" title="展开对话侧栏 (Ctrl+B)" aria-label="展开对话侧栏">
     ${ICONS.sidebarToggle}
    </button>
    <div class="daily-crumb">
     <span class="daily-sun-ico" style="color:var(--accent);display:inline-grid;place-items:center">
      <svg viewBox="0 0 18 18" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round"><circle cx="9" cy="9" r="3.2"/><path d="M9 1.8v2.1M9 14.1v2.1M1.8 9h2.1M14.1 9h2.1M3.9 3.9l1.5 1.5M12.6 12.6l1.5 1.5M14.1 3.9l-1.5 1.5M5.4 12.6l-1.5 1.5"/></svg>
     </span>
     <span>今日</span>
     <span class="tiny hide-on-mobile">学习总览</span>
    </div>
    ${
     showServerBtn
      ? `<button type="button" class="btn sm ghost kw-top-conn-btn" id="btnServerCfg" title="${isMob ? '连接电脑或配手机模型' : '连接手机与本机服务'}">
         <span class="kw-conn-dot" style="background:${!this.offline || hasDirectLlm ? 'var(--ok)' : 'var(--warn)'}"></span>
         <span class="hide-on-mobile">${!this.offline ? '本机服务' : hasDirectLlm ? '直连已就绪' : '配置模型'}</span>
         <span class="mobile-only-inline">${!this.offline ? '已连电脑' : hasDirectLlm ? '手机直连' : '去配模型'}</span>
        </button>`
      : ''
    }
    <div style="flex:1"></div>
    <button type="button" class="btn sm kw-conflict-badge" data-global-conflict-badge="1" id="btnDailyConflicts" style="${conflictCnt ? '' : 'display:none'}" title="有待确认的同步冲突">${ICONS.alert}<span>${conflictCnt} 组冲突</span></button>
    <button type="button" class="btn sm ghost hide-on-mobile" id="btnTopEduIdentity" title="${esc(`${this.app.userEduLabel || '设置学习背景'}${trackCnt ? ` · ${trackCnt} 项跨科任务` : ''}（点击修改）`)}">
     <span>${esc(this.app.userEduLabel || '设置学习背景')}${esc(tracksExtra)}</span>
    </button>
    <button type="button" class="btn sm ghost" id="btnSprintCfg" title="设置每日切日时间（0–12 点）与考前冲刺缓冲">
     <span>切日 ${String(Number(tq.sprint_config?.rollover_hour ?? 0)).padStart(2, '0')}:00</span>
    </button>
    <button type="button" class="btn sm ghost" id="btnTopGoalPlanner" title="制定学习目标或管理手头任务">
     <span>${activeGoals.length ? `${esc(t('home.goals'))} (${activeGoals.length})` : esc(t('home.set_goal'))}</span>
    </button>
    <button type="button" class="btn sm" id="btnSwitchToChat" title="切到 AI 对话界面">
     <span>${esc(t('home.enter_chat'))}</span>
    </button>
   </div>

   <div class="scroll-page daily-scroll">
    <div class="page-wrap daily-wrap">
     ${
      ((this.offline && !hasDirectLlm) || forcePreviewBanner) && !hideOfflineBanner
       ? `<div class="kw-banner-grow ${this._bannerShownOnce ? 'is-open' : ''}" id="dailyBannerWrap"><div class="kw-banner-grow-inner">
          <div class="kw-slim-banner info" id="dailyOfflineBanner">
           <span class="kw-slim-dot"></span>
           <span class="kw-slim-txt" id="dailyOfflineStatusTxt">${
            isMob
             ? '配好模型即可直接提问，连电脑可同步资料'
             : '本机服务未响应，可配直连模型或检查连接'
           }</span>
           <div class="kw-slim-acts">
            <button type="button" class="btn sm primary" id="btnOfflineDirectModel">配模型</button>
            ${isMob ? `<button type="button" class="btn sm" id="btnOfflineQuickDiscover">连电脑</button>` : `<button type="button" class="btn sm" id="btnOfflineCfg">连手机</button>`}
            <button type="button" class="kw-slim-close" id="btnDismissOfflineBanner" title="收起提示" aria-label="关闭提示">×</button>
           </div>
          </div>
         </div></div>`
       : ''
     }

     ${
      isBrandNewEmpty
       ? `<header class="daily-head">
          <div class="daily-head-main">
           <div class="tiny mono daily-date-line">${esc(dateHeaderLine)}</div>
           <h1 class="daily-greet-title">${esc(greetTitle)}</h1>
          </div>
          <div class="kw-stage-pill-box" data-stage-key="${esc(adaptive.stage_key || 'neutral')}">
           <span class="kw-meta-tag">${esc(adaptive.stage_label || '纯净中立模式')}</span>
           <span class="tiny mono">建议 ${Number(adaptive.recommended_block_minutes || 25)}′/节</span>
          </div>
         </header>
         <article class="card daily-empty-welcome" data-stage-key="${esc(adaptive.stage_key || 'neutral')}">
          <div class="daily-empty-badge">
           <span>${tutorStatusLong}</span>
           <span class="tiny" style="opacity:.75">· ${esc(adaptive.tone_badge || '')}</span>
          </div>
          <h2 class="daily-empty-title">${esc(adaptive.headline || t('home.empty_title'))}</h2>
          <p class="muted daily-empty-sub">${esc(adaptive.tagline || t('home.empty_sub'))}</p>
          <div class="daily-quick-ask" style="margin:4px 0 6px">
           <input class="input" id="dailyQuickInput" placeholder="${esc(tx(`直接问 ${tutorTitle} 任何问题…`, `Ask ${tutorTitle} anything…`, `${tutorTitle}に何でも質問…`))}" enterkeyhint="send" autocomplete="off">
           <button type="button" class="btn sm primary" id="btnDailyQuickSend">${esc(t('home.ask_now'))}</button>
          </div>
          <div class="daily-empty-actions">
           ${tutorIsDemo ? `<button type="button" class="btn sm primary" id="btnEmptySetupCloudModel">${esc(tx('接入云端 / 套餐模型 →', 'Connect Cloud / Plan Model →', 'クラウド・月額モデルを設定 →'))}</button>` : ''}
           <button type="button" class="btn sm" id="btnEmptyGoChat">${esc(t('home.enter_chat'))}</button>
           <button type="button" class="btn sm" id="btnEmptyGoStore">${esc(t('home.open_store'))}</button>
           <button type="button" class="btn sm ghost" id="btnHeroSetGoal">◎ ${esc(t('home.set_goal'))}</button>
           <button type="button" class="btn sm ghost" id="btnHeroInitGuide">${adaptive.has_identity ? '切换学段与方向' : '告诉 AI 我的学段'}</button>
          </div>
          <div class="tiny" id="dailyEmptyHonestHint" style="margin-top:10px;color:var(--ink-3);line-height:1.6">
           尚未产生真实学习记录，不展示预设模板推荐；在对话、笔记或题库开始学习后，今日主线、前置补漏、遗忘复习与跨学科关联将由真实知识图谱与遗忘曲线自动生成。
          </div>
         </article>
         ${this._renderAdaptiveCalibrationStrip(adaptive)}`
       : `
     <header class="daily-head">
      <div class="daily-head-main">
       <div class="tiny mono daily-date-line">${esc(dateHeaderLine)}</div>
       <h1 class="daily-greet-title">${esc(greetTitle)}</h1>
      </div>
      <div class="daily-goal-box" id="dailyGoalRingBtn" role="button" tabindex="0" title="点这里制定或修改学习目标" style="cursor:pointer">
       <svg class="daily-goal-ring-svg" viewBox="0 0 80 80" width="70" height="70" aria-label="今日完成度">
        <circle cx="40" cy="40" r="34" fill="none" stroke="var(--line)" stroke-width="1"/>
        <circle cx="40" cy="40" r="28" fill="none" stroke="var(--line)" stroke-width="2"/>
        <circle id="dailyGoalRingArc" cx="40" cy="40" r="28" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round"
         stroke-dasharray="${ringLen}" stroke-dashoffset="${this._ringAnimated ? ringOffset : ringLen}" data-target-offset="${ringOffset}" transform="rotate(-90 40 40)"
         style="transition:stroke-dashoffset 600ms var(--ease-out)"/>
        <text id="dailyGoalRingPct" x="40" y="46" text-anchor="middle" font-size="18" font-weight="600" fill="var(--ink)" class="mono kw-num">${progPct}%</text>
       </svg>
       <div class="daily-goal-meta">
        <div class="tiny daily-goal-sub" title="${goal ? esc(goal.title) : ''}">${goal ? esc(goal.title) : tx('尚未设定目标', 'No goal set', '目標未設定')}</div>
        <div class="daily-goal-main">
         ${
          goal
           ? remDays !== null
            ? tx(`距目标 <span class="mono">${remDays}</span> 天`, `<span class="mono">${remDays}</span>d to target`, `目標まで <span class="mono">${remDays}</span> 日`)
            : tx(`每日 <span class="mono">${goal.daily_minutes || 60}</span> 分钟`, `<span class="mono">${goal.daily_minutes || 60}</span> min / day`, `1日 <span class="mono">${goal.daily_minutes || 60}</span> 分`)
           : tx('+ 制定目标', '+ Set Goal', '+ 目標を設定')
         }
        </div>
        <div class="tiny daily-goal-pace" id="dailyGoalPace">${
         (plan.blocks || []).length
          ? `${plan.progress?.done || 0}/${plan.progress?.total || 0} · `
          : ''
        }<span style="color:${paceLabel.color}">${paceLabel.text}</span></div>
       </div>
      </div>
     </header>

     ${this._renderAdaptiveCalibrationStrip(adaptive)}

     <div class="daily-grid daily-row-top">
      <!-- 第一排：左 今日主卡（span-7） + 右 今日计划（span-5） -->
      <article class="card corner daily-hero span-7">
       <div class="daily-hero-inner">
        <div class="daily-hero-content" style="min-width:0">
         ${
          hero || priNew
           ? `
            <div class="daily-hero-eyebrow-row">
             <span class="daily-hero-kicker">
              <span>${recBundle.hasReviewBeforeNew ? tx('今日主线 · 先复习再学新', "Today's Focus · Review First", '今日のメイン · 復習してから新学習') : tx('今日主线', "Today's Focus", '今日のメイン')}</span>
             </span>
             ${planPinned ? `<span class="kw-meta-tag is-warn" id="dailyHeroPinnedTag" title="今日主线已锁定：跨科探索仅记录学习时长与概念事件">主线已锁定</span>` : mainlineInfo?.source === 'activity' ? `<span class="kw-meta-tag is-ok" id="dailyHeroLiveTag" title="${esc(mainlineInfo.switched_from ? `已由「${mainlineInfo.switched_from}」实时切换` : '随当前学习实时切换')}">实时主线</span>` : ''}
             ${heroSubjClean ? `<span class="kw-meta-tag">${esc(heroSubjClean)}</span>` : ''}
             ${Number(plan.today_minutes || 0) > 0 ? `<span class="kw-meta-tag kw-num" title="今日累计真实学习时长（含对话、做题与复习）">今日已学 ${Number(plan.today_minutes || 0)} 分钟</span>` : ''}
             ${todayReviewsCnt > 0 ? `<span class="kw-meta-tag kw-num" id="dailyHeroReviewsBadge" data-today-reviews="${todayReviewsCnt}" title="今日已完成记忆卡复习次数">今日已复习 ${todayReviewsCnt} 次</span>` : ''}
             ${hero ? `<span class="kw-meta-tag kw-num" title="仅代表当前知识点 ${esc(heroTitle)} 的掌握度">${tx(`本节点掌握 ${Math.round(Number(hero.mastery || 0) * 100)}%`, `Node Mastery ${Math.round(Number(hero.mastery || 0) * 100)}%`, `習得度 ${Math.round(Number(hero.mastery || 0) * 100)}%`)}</span>` : ''}
             ${tutorIsDemo ? `<button type="button" class="kw-text-link tiny" id="btnHeroModelHint" title="当前未配置在线模型，正以离线演示模式运行">${tx('◇ 离线演示模式 · 去配置模型 →', '◇ Offline Demo Mode · Setup Model →', '◇ オフラインデモ · モデル設定 →')}</button>` : ''}
            </div>
            <h2 class="daily-hero-title">${renderInlineMath(heroTitle)}</h2>
            <p class="muted daily-hero-desc">${renderInlineMath(heroDesc)}</p>
            ${
             recBundle.hasReviewBeforeNew && priRev
              ? `<div class="daily-review-hint-bar ${priRev.kind === 'wrong' ? 'is-wrong' : 'is-review'}">
                  <span class="kw-meta-tag ${priRev.kind === 'wrong' ? 'is-err' : 'is-warn'}">${priRev.kind === 'wrong' ? '错题复习' : '到期复习'}</span>
                  <span class="daily-review-hint-txt">${renderInlineMath(priRev.title)}</span>
                 </div>`
              : ''
            }
            <div class="daily-hero-actions">
             ${
              recBundle.hasReviewBeforeNew && priRev
               ? `<button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroReviewFirst" data-rec-id="${esc(priRev.id)}" data-rec-title="${esc(priRev.title)}" data-rec-mode="${esc(priRev.mode)}" data-rec-prompt="${esc(priRev.prompt)}">
                   <span>先复习再学新 →</span>
                  </button>
                  <button type="button" class="btn sm daily-hero-cta-sub" id="btnHeroStartTutor" data-concept="${esc(heroTitle)}" data-concept-id="${esc(hero?.id || priNew?.conceptId || '')}" data-rec-id="${esc(priNew?.id || '')}">
                   <span>直接新学</span>
                  </button>`
               : sameTopicSess
               ? `<button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroContinueTopic" data-sid="${esc(sameTopicSess.id)}" title="继续上次关于 ${esc(heroTitle)} 的对话">
                   <span>继续学习 · ${esc(distillConceptShort(heroTitle, 8))} →</span>
                  </button>
                  <button type="button" class="btn sm daily-hero-cta-sub" id="btnHeroStartTutor" data-concept="${esc(heroTitle)}" data-concept-id="${esc(hero?.id || priNew?.conceptId || '')}" data-rec-id="${esc(priNew?.id || '')}" title="围绕 ${esc(heroTitle)} 新开一条全新对话">
                   <span>新开对话重学</span>
                  </button>`
               : `<button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroStartTutor" data-concept="${esc(heroTitle)}" data-concept-id="${esc(hero?.id || priNew?.conceptId || '')}" data-rec-id="${esc(priNew?.id || '')}" title="围绕 ${esc(heroTitle)} 新开一节导师课">
                   <span>新学 · ${esc(distillConceptShort(heroTitle, 8))} →</span>
                  </button>`
             }
             ${
              hasMeaningfulSess && lastSess
               ? `<button type="button" class="btn sm ghost daily-hero-cta-resume" id="btnHeroResumeSess" data-sid="${esc(lastSess.id)}" title="继续另一条未结束会话：${esc(lastSess.title || '上次对话')}">
                  <span class="kw-resume-lbl">回到上次：${esc(lastSess.title || '上次对话')}</span>
                 </button>`
               : !sameTopicSess
               ? `<button type="button" class="btn sm ghost daily-hero-cta-resume" id="btnHeroSetGoal">多任务目标</button>`
               : ''
             }
            </div>
           `
           : `
            <div class="daily-hero-eyebrow-row">
             <span class="daily-hero-kicker"><span>${esc(tx(`全新知识空间 · ${tutorTitle} 已连接`, `Fresh Workspace · ${tutorTitle} Ready`, `新しい学習空間 · ${tutorTitle} 接続済み`))}</span></span>
            </div>
            <h2 class="daily-hero-title">开启你的第一个学习主题</h2>
            <p class="muted daily-hero-desc">
             ${esc(tx(`先设定学习目标，让 ${tutorTitle} 自动拆解知识路径与每日计划。`, `Set a study goal so ${tutorTitle} can map your learning path and daily plan.`, `学習目標を設定すると、${tutorTitle} が学習パスと今日の計画を自動で作成します。`))}
            </p>
            <div class="daily-hero-actions">
             <button type="button" class="btn sm primary daily-hero-cta-main" id="btnHeroInitGuide">
              <span>设置学段与专业</span>
             </button>
             <button type="button" class="btn sm daily-hero-cta-sub" id="btnHeroSetGoal">
              <span>制定学习目标</span>
             </button>
            </div>
           `
         }
        </div>
        <div class="daily-hero-figure">
         ${this._renderTodayAstrolabeSVG({ heroTitle, hero, plan, gaps })}
        </div>
       </div>

       ${
        (hero || priNew) && heroChainNodes.length
         ? `<div class="kw-hero-chain">
             <div class="kw-hero-chain-hd">
              <span class="tiny">当前知识脉络定位（各节点掌握度）</span>
              <button type="button" class="kw-text-link tiny" id="btnHeroOpenGraph">图谱全局 (${totalConceptCnt}) →</button>
             </div>
             <div class="kw-hero-chain-track">
              ${heroChainNodes
               .map((cn, cIdx) => {
                const isCur = cn.name === heroTitle || (hero?.id && cn.id === hero.id);
                const pct = Math.round(Number(cn.mastery || 0) * 100);
                return `${cIdx > 0 ? '<span class="kw-chain-sep" aria-hidden="true">→</span>' : ''}
                 <button type="button" class="kw-chain-node ${isCur ? 'is-current' : ''}" data-path-concept="${esc(cn.name)}" title="点击围绕 ${esc(cn.name)} 展开学习">
                  <span class="kw-chain-name">${esc(cn.name)}</span>
                  <span class="kw-chain-pct mono">${pct}%</span>
                 </button>`;
               })
               .join('')}
             </div>
            </div>`
         : ''
       }

       <div class="daily-hero-bottom">
        <div class="daily-quick-ask">
         <input class="input" id="dailyQuickInput" placeholder="${esc(tx(`直接问 ${tutorTitle} 任何问题…`, `Ask ${tutorTitle} anything…`, `${tutorTitle}に何でも質問…`))}" enterkeyhint="send" autocomplete="off">
         <button type="button" class="btn sm" id="btnDailyQuickSend">提问 →</button>
        </div>
       </div>
      </article>

      <!-- 2. 今日计划（span-5，与左侧主卡并排构成首屏第一排 7+5 紧凑骨架） -->
      <article class="card daily-expandable span-5" id="dailyPlanCard">
       <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
        <div style="cursor:pointer" data-expand-card="plan" title="点击放大查看今日完整计划与多目标详情">
         <b>${esc(t('home.today_plan'))} (${planHeaderMinutes} ${esc(t('unit.min'))})</b>
         <div class="tiny">勾选完成 · 点击直接进入</div>
        </div>
        <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap">
         <button type="button" class="btn sm ${planPinned ? 'primary' : 'ghost'}" id="btnDailyPinMainline" data-pinned="${planPinned ? '1' : '0'}" aria-pressed="${planPinned ? 'true' : 'false'}" title="${planPinned ? '已锁定今日主线：跨科探索仅记录学习时长与概念事件，不改写剩余计划块（点击解锁）' : '锁定今日主线：跨科探索仅记录学习时长与概念事件，不改写当日剩余计划块'}">
          <span style="display:inline-flex;align-items:center;gap:4px">${planPinned ? ICONS.pinFilled : ICONS.pin}<span>${planPinned ? '已锁主线' : '锁主线'}</span></span>
         </button>
         <button type="button" class="btn sm ghost" id="btnDailyAiPlan" title="让 AI 结合多任务目标与题库智能编排">AI 编排</button>
         <button type="button" class="btn sm ghost" data-expand-card="plan">放大</button>
        </div>
       </div>
       <div class="daily-plan-list">
        ${
         (plan.blocks || []).length
          ? (plan.blocks || [])
            .slice(0, 5)
            .map(
             (b, idx) => `<div class="daily-plan-row kw-num-row ${b.done ? 'done' : ''} ${b.kind === 'prereq' ? 'is-prereq-block' : ''}" data-plan-row-idx="${idx}">
              <label class="daily-plan-check">
               <span class="kw-num-idx kw-num">${String(idx + 1).padStart(2, '0')}</span>
               <span class="kw-spring-check">
                <input type="checkbox" data-daily-plan-idx="${idx}" ${b.done ? 'checked' : ''}>
                <span class="kw-spring-box" aria-hidden="true">
                 <span class="kw-spring-fill"></span>
                 <svg class="kw-spring-tick" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2.8 7.4l2.8 2.8 5.6-6"/></svg>
                </span>
               </span>
               <span class="daily-plan-txt">
                <span class="daily-plan-title">
                 ${b.kind === 'prereq' ? '<span class="kw-meta-tag is-err" style="margin-right:4px">前置补漏</span>' : ''}
                 ${renderInlineMath(b.title)}
                </span>
                <span class="tiny daily-plan-detail" style="display:block">${renderInlineMath(cleanReasonText(b.detail || ''))}</span>
               </span>
              </label>
              <div style="display:flex;align-items:center;gap:6px;flex:none">
               <span class="mono tiny kw-num">${b.minutes}′</span>
               <button type="button" class="btn sm ghost" data-plan-go="${idx}" data-kind="${esc(
              b.kind
             )}" data-title="${esc(b.title)}" data-ref="${esc(b.refs?.[0] || '')}">去完成</button>
              </div>
             </div>`
            )
            .join('')
          : `<div style="padding:18px 8px;text-align:center">
             <div class="muted" style="font-size:13px;margin-bottom:8px">今天还没有排具体任务</div>
             <button type="button" class="btn sm" id="btnEmptyPlanGoal">+ 制定目标生成计划</button>
            </div>`
        }
       </div>
       ${
        Array.isArray(plan.actual_explore) && plan.actual_explore.length
         ? `<div class="kw-plan-explore-strip">
             <span class="tiny" style="flex:none;color:var(--ink-2)">今日实学：</span>
             <div class="kw-plan-explore-items">
              ${plan.actual_explore
               .slice(0, 3)
               .map(
                (ex) => `<button type="button" class="kw-plan-explore-chip" data-explore-sid="${esc(ex.session_id || '')}" data-explore-topic="${esc(ex.topic || '')}" title="点击回到该对话继续学习">
                 <span>${esc(ex.topic || '自由学习')}</span>
                 <span class="mono tiny">${Number(ex.minutes || 1)}′</span>
                </button>`
               )
               .join('')}
             </div>
            </div>`
         : ''
       }
       ${(() => {
        const drw = plan.drawer || { rollover: [], parking: [], total: 0 };
        const roll = Array.isArray(drw.rollover) ? drw.rollover : [];
        const park = Array.isArray(drw.parking) ? drw.parking : [];
        const drwTotal = roll.length + park.length;
        if (!drwTotal) return '';
        const open = Boolean(this._planDrawerOpen);
        return `<div class="kw-plan-drawer ${open ? 'is-open' : ''}">
          <button type="button" class="kw-plan-drawer-toggle" id="btnTogglePlanDrawer" aria-expanded="${open}">
           <span>顺延与稍后查 (${drwTotal})</span>
           <span class="tiny">${roll.length ? `顺延 ${roll.length}` : ''}${roll.length && park.length ? ' · ' : ''}${park.length ? `稍后查 ${park.length}` : ''}</span>
           <svg class="kw-fold-chev ${open ? 'is-open' : ''}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
          </button>
          ${
           open
            ? `<div class="kw-plan-drawer-list">
                ${roll
                 .map(
                  (r) => `<div class="kw-plan-drawer-row">
                   <span class="kw-meta-tag is-warn">顺延</span>
                   <span class="kw-plan-drawer-title">${renderInlineMath(r.title || '')}</span>
                   <button type="button" class="btn sm ghost" data-drawer-promote="${esc(r.id || r.title)}">提上今日</button>
                   <button type="button" class="btn sm ghost" data-drawer-dismiss="${esc(r.title || '')}" title="清除此顺延项">×</button>
                  </div>`
                 )
                 .join('')}
                ${park
                 .map(
                  (p) => `<div class="kw-plan-drawer-row">
                   <span class="kw-meta-tag">稍后查</span>
                   <span class="kw-plan-drawer-title">${renderInlineMath(p.name || '')}</span>
                   <button type="button" class="btn sm ghost" data-drawer-promote="${esc(p.id || p.name)}">提上今日</button>
                   <button type="button" class="btn sm ghost" data-drawer-park-done="${esc(p.id)}" title="标记已完成">✓</button>
                  </div>`
                 )
                 .join('')}
               </div>`
            : ''
          }
         </div>`;
       })()}
      </article>
     </div>

     <!-- 中下排采用独立双列 Masonry（7fr 左列 + 5fr 右列，互不拉伸，彻底消除卡片留白） -->
     <div class="daily-bento-cols">
      <div class="daily-bento-col is-left">
       <!-- 左列 1：不限长可切换学习路径 · 按在学知识点定制与前置体检 -->
       <article class="card daily-expandable" id="dailyLearningPathCard">
        <div class="row-between" style="margin-bottom:6px;flex-wrap:wrap;gap:6px">
         <div style="cursor:pointer" data-expand-card="path" title="点击展开完整学习路径与前置节点">
          <b>${esc(t('home.learning_path'))}</b>
          <span class="tiny" id="dailyPathAnchorLbl" style="margin-left:6px">${(() => {
           const lp = d.learningPaths || {};
           const ap = lp.active_path;
           const activeTr = (lp.tracks || []).find((tr) => tr.id === lp.active_id);
           const ancName = ap?.anchor?.name || prereqDiag?.anchor?.name || '';
           const len = ap?.length || pathConcepts.length || 0;
           if (!ancName) return '按你的聊天与在学内容提炼原子路径';
           const srcCue =
            activeTr?.source_tag === 'chat'
             ? ' · 源自对话'
             : activeTr?.source_tag === 'note'
             ? ' · 关联笔记'
             : '';
           return `当前：${esc(ancName)}${len > 1 ? ` · 共 ${len} 步` : ' · 独立在学'}${srcCue}`;
          })()}</span>
         </div>
         <div style="display:flex;gap:4px;flex-wrap:wrap">
          ${
           d.learningPaths?.active_path?.anchor?.is_coarse
            ? `<button type="button" class="btn sm" id="btnDecomposeCurPath" title="把宽泛的章节大类拆细为 15–25 分钟可验证的具体小知识点链">拆细为小知识点</button>`
            : ''
          }
          ${
           (d.learningPaths?.recent_sessions || []).length
            ? `<button type="button" class="btn sm ghost" id="btnCustomizeFromChat" title="直接结合最近具体聊天内容与在学笔记，提炼 3–5 步原子知识点路径">按聊天定制</button>`
            : ''
          }
          <button type="button" class="btn sm ghost" id="btnCustomizeCurPath" title="围绕当前在学知识点或对话内容定制原子学习路径">定制路径</button>
          <button type="button" class="btn sm ghost" id="btnAiDiagnoseGaps">AI 梳理短板</button>
          <button type="button" class="btn sm ghost" data-expand-card="path">放大</button>
          <button type="button" class="btn sm ghost" id="btnDailyToGraph">${esc(t('home.go_graph'))}</button>
         </div>
        </div>
        ${(() => {
         const tracks = d.learningPaths?.tracks || [];
         const activeId = d.learningPaths?.active_id || '';
         if (!tracks.length) return '';
         const maxDefault = 6;
         let visibleTracks = tracks;
         let hiddenCount = 0;
         if (!this._showAllPathTracks && tracks.length > maxDefault) {
          visibleTracks = tracks.slice(0, maxDefault);
          if (activeId && !visibleTracks.some((tr) => tr.id === activeId)) {
           const activeObj = tracks.find((tr) => tr.id === activeId);
           if (activeObj) visibleTracks = [...visibleTracks.slice(0, maxDefault - 1), activeObj];
          }
          hiddenCount = Math.max(0, tracks.length - visibleTracks.length);
         }
         const srcLabel = (tr) => {
          if (tr.source_tag === 'chat') return tr.session_title ? `来自对话《${tr.session_title}》` : '来自近期对话';
          if (tr.source_tag === 'note' && tr.note_count) return `关联 ${tr.note_count} 篇笔记`;
          if (tr.source_tag === 'goal') return '当前目标起点';
          return '近期在学';
         };
         return `<div class="kw-path-track-bar" id="dailyPathTrackBar" role="tablist" aria-label="切换在学知识点路径">
           ${visibleTracks
            .map((tr) => {
             const isOn = tr.id === activeId;
             const pct = Math.round(Number(tr.mastery || 0) * 100);
             const tip = `${tr.full_name || tr.name} · ${srcLabel(tr)} · 掌握 ${pct}%${
              tr.is_coarse ? ' · 偏宽泛，可拆细为小知识点' : tr.path_length > 1 ? ` · ${tr.path_length} 步路径` : ' · 点击可定制路径'
             }`;
             return `<button type="button" role="tab" aria-selected="${isOn ? 'true' : 'false'}" class="kw-path-track-btn ${isOn ? 'is-active' : ''}" data-select-path="${esc(tr.id)}" title="${esc(tip)}">
               <span class="kw-pt-name">${esc(tr.name)}</span>
               <span class="mono tiny kw-num">${pct}%</span>
              </button>`;
            })
            .join('')}
           ${
            tracks.length > maxDefault
             ? `<button type="button" class="kw-path-track-btn" id="btnToggleAllPathTracks" title="${
                this._showAllPathTracks ? '收起其余在学路径' : `展开其余 ${hiddenCount} 条在学路径`
               }">${this._showAllPathTracks ? '收起' : `+${hiddenCount} 更多`}</button>`
             : ''
           }
          </div>`;
        })()}
        <div id="dailyPathStageBody">
         ${this._renderPathSVG(pathConcepts, gaps, concepts, plan, prereqDiag, d.learningPaths?.active_path || null, d.learningPaths?.recent_sessions || [])}
        </div>
        ${(() => {
         const ap = d.learningPaths?.active_path || null;
         const curDiag = ap?.diagnostics || prereqDiag;
         const coarseNodes = (ap?.nodes || []).filter((n) => n.is_coarse);
         const coarseTarget = ap?.anchor?.is_coarse ? ap.anchor : coarseNodes[0] || null;
         const coarseHTML = coarseTarget
          ? `<div class="kw-gap-pill-row">
            <span class="tiny" style="flex:none">「${esc(coarseTarget.name)}」粒度偏宽泛（整章/大类），建议拆细为具体小知识点链：</span>
            <button type="button" class="btn sm" data-decompose-anchor="${esc(coarseTarget.id)}" data-decompose-topic="${esc(coarseTarget.full_name || coarseTarget.name)}">拆细「${esc(coarseTarget.name)}」→</button>
           </div>`
          : '';
         const diagList = [
          ...((curDiag?.red_nodes || []).map((n) => ({ ...n, zone: 'red' }))),
          ...((curDiag?.yellow_nodes || []).map((n) => ({ ...n, zone: 'yellow' }))),
         ].slice(0, 6);
         const nextSteps = (ap?.next_steps || []).slice(0, 3);
         const relatedLessons = (ap?.related_lessons || []).slice(0, 3);
         const diagHTML = diagList.length
          ? `<div class="kw-gap-pill-row">
            <span class="tiny" style="flex:none">前置体检：</span>
            ${diagList
             .map(
              (nd) => `<span class="kw-prereq-chip is-zone-${nd.zone}">
               <button type="button" class="kw-prereq-chip-main" data-gap-tutor="${esc(nd.full_name || nd.name)}" title="${esc(`${nd.full_name || nd.name}（${nd.reason}）点击立即补齐`)}">
                <span>${esc(nd.name)}</span>
                <span class="mono tiny">${Math.round(Number(nd.mastery || 0) * 100)}%</span>
               </button>
               <button type="button" class="kw-prereq-chip-add" data-insert-prereq="${esc(nd.id || nd.name)}" data-insert-anchor="${esc(curDiag?.anchor?.name || '')}" title="一键插入今日计划首位">+计划</button>
              </span>`
             )
             .join('')}
           </div>`
          : '';
         const nextHTML = nextSteps.length
          ? `<div class="kw-gap-pill-row">
            <span class="tiny" style="flex:none">后续解锁：</span>
            ${nextSteps
             .map(
              (ns) => `<button type="button" class="kw-gap-pill" data-select-path="${esc(ns.id)}" title="${esc(ns.reason || ns.full_name)}">
               <span class="kw-gap-pill-txt">${esc(ns.name)} →</span>
              </button>`
             )
             .join('')}
           </div>`
          : '';
         const lessonHTML = relatedLessons.length
          ? `<div class="kw-gap-pill-row">
            <span class="tiny" style="flex:none">关联网课：</span>
            ${relatedLessons
             .map(
              (ml) => `<button type="button" class="kw-gap-pill" data-open-media-lesson="${esc(ml.id)}" title="${esc(ml.title)}">
               <span class="kw-gap-pill-txt">${esc(ml.title)}${ml.progress_pct ? ` · ${ml.progress_pct}%` : ''} →</span>
              </button>`
             )
             .join('')}
           </div>`
          : '';
         if (coarseHTML || diagHTML || nextHTML || lessonHTML) return coarseHTML + diagHTML + nextHTML + lessonHTML;
         if (ap && ap.length <= 1 && ap.anchor?.name) {
          return `<div class="kw-gap-pill-row">
            <span class="tiny" style="flex:none">「${esc(ap.anchor.name)}」暂无前置连边，可按你的掌握度定制专属原子学习路径：</span>
            <button type="button" class="btn sm" data-customize-anchor="${esc(ap.anchor.id)}" data-customize-topic="${esc(ap.anchor.full_name || ap.anchor.name)}">定制「${esc(ap.anchor.name)}」路径 →</button>
           </div>`;
         }
         return '';
        })()}
       </article>

       <!-- 左列 2：延伸切入专题（纵向 1 跳优先，不足 4 项自动无缝补满 2×2 不留空洞） -->
       <article class="card" id="dailyUnifiedRecsCard" style="padding:11px 13px">
        <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
         <div style="min-width:0;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap">
          <b style="font-size:13.5px">${esc(t('home.ext_topics'))}</b>
          <span class="tiny">${extensions.length ? (extensions.some((x) => x.anchor_engaged) ? '基于已学知识向外延伸 1 步' : '沿知识图谱前置关系向外延伸 1 步') : '图谱未掌握节点与多元方向'}</span>
         </div>
         <button type="button" class="btn sm ghost" id="btnHomeRotateRecs">${ICONS.refresh}<span>${esc(t('home.rotate'))}</span></button>
        </div>
        <div class="daily-rec-grid is-2x2">
         ${(() => {
          const extMapped = (extensions || []).slice(0, 4).map((ex) => ({
           id: ex.id,
           title: ex.target_concept,
           subject: ex.subject || ex.relation_label || '延伸专题',
           anchor: ex.anchor_concept || '',
           anchorEngaged: Boolean(ex.anchor_engaged),
           reason: ex.cut_in_reason || '',
           mode: 'tutor',
           conceptId: ex.target_id || '',
           prompt: ex.entry_prompt || (ex.anchor_engaged ? `从已学的${ex.anchor_concept}切入讲讲${ex.target_concept}` : `先简短铺垫${ex.anchor_concept}，再带我切入${ex.target_concept}`),
           conceptStatus: ex.status || 'new',
           conceptMastery: Number(ex.mastery || 0),
           relationLabel: ex.relation_label || '延伸',
          }));
          const seenT = new Set(extMapped.map((x) => String(x.title || '').trim().toLowerCase()));
          const backfill = (recBundle.top4 || []).filter((x) => !seenT.has(String(x.title || '').trim().toLowerCase()));
          const cardsToShow = [...extMapped, ...backfill].slice(0, 4);
          if (!cardsToShow.length) {
           return `<div class="tiny" style="grid-column:1/-1;padding:12px 2px;color:var(--ink-3);line-height:1.55">当前尚未形成可延伸的知识图谱邻域；继续学习新概念或建立关联笔记后，将自动呈现 1 跳延伸专题。</div>`;
          }
          return cardsToShow
           .map(
            (rc) => `<button type="button" class="daily-rec-card ${rc.claimed ? 'is-claimed' : ''}" data-claim-rec-id="${esc(rc.id)}" data-claim-rec-title="${esc(rc.title)}" data-claim-rec-mode="${esc(rc.mode)}" data-claim-rec-concept="${esc(rc.conceptId || '')}" data-claim-rec-prompt="${esc(rc.prompt)}">
             <div class="row-between" style="gap:6px;margin-bottom:3px;width:100%">
              <span class="kw-meta-tag ${rc.kind === 'wrong' ? 'is-err' : rc.kind === 'review' ? 'is-warn' : ''}">${esc(rc.subject || '延伸专题')}</span>
              ${
               rc.relationLabel
                ? `<span class="tiny" style="color:var(--ink-3)">${esc(rc.relationLabel)} →</span>`
                : rc.conceptStatus === 'mastered' || Number(rc.conceptMastery || 0) >= 0.8
                ? `<span class="kw-meta-tag is-ok">已掌握</span>`
                : rc.conceptStatus === 'review'
                ? `<span class="kw-meta-tag is-warn">待复习</span>`
                : rc.conceptStatus === 'learning' && Number(rc.conceptMastery || 0) >= 0.25
                ? `<span class="kw-meta-tag">在学 ${Math.round(Number(rc.conceptMastery || 0) * 100)}%</span>`
                : `<span class="tiny" style="color:var(--ink-3);display:inline-flex;align-items:center;gap:2px">切入 <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 2.5L8 6l-3.5 3.5"/></svg></span>`
              }
             </div>
             <div class="daily-rec-title">${renderInlineMath(rc.title)}</div>
             ${rc.anchor ? `<div class="tiny kw-ext-anchor">${rc.anchorEngaged ? '关联已学' : '关联前置'}：${esc(rc.anchor)}</div>` : ''}
             <div class="tiny daily-rec-reason">${renderInlineMath(rc.reason || '')}</div>
            </button>`
           )
           .join('');
         })()}
        </div>
       </article>
      </div>

      <div class="daily-bento-col is-right">
       <!-- 右列 1：跨学科观察（无交集时紧凑收起，不占空洞） -->
       <article class="card daily-expandable" id="dailyInsightCard">
        ${this._renderInsightCardInnerHTML(insights, insightRecs, [], concepts, crossInsights)}
       </article>

       <!-- 右列 2：今日复习 + 可点击时光日历（下方原地展开账单，绝不拉伸左列） -->
       <article class="card daily-expandable" id="dailyFlashCard">
        <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
         <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <b>${curCard ? `${esc(t('home.flashcards'))} (${this.cardIdx + 1}/${cards.length})` : wrong.length ? `${esc(t('home.mistakes'))} (${wrong.length})` : esc(t('home.rhythm'))}</b>
          <span class="kw-meta-tag kw-num" id="dailyTodayReviewsBadge" data-today-reviews="${todayReviewsCnt}" title="今日已完成的记忆卡复习次数">今日已复习 ${todayReviewsCnt} 次</span>
         </div>
         <div style="display:flex;gap:4px;align-items:center;flex-wrap:wrap">
          <button type="button" class="btn sm ghost" data-expand-card="flash">${esc(t('home.flashcards'))} (${distinctCardsCount})</button>
          <button type="button" class="btn sm ghost" id="btnDailyToWrong">${esc(t('home.mistakes'))} (${wrong.length})</button>
          <button type="button" class="btn sm ghost" data-expand-card="report">${esc(t('home.report_btn'))}</button>
         </div>
        </div>
        ${
         curCard
          ? `
          <div class="flash-stage is-compact" id="dailyFlashStage" data-card-id="${esc(curCard.id || '')}" data-requeued="${curCard._requeued ? '1' : '0'}">
           <div class="flash-inner" id="dailyFlashInner">
            <div class="flash-face front">
             <div class="tiny" style="margin-bottom:3px;display:flex;align-items:center;gap:6px">
              <span>正面提问 · 点击翻面</span>
              ${curCard._requeued ? '<span class="kw-meta-tag is-warn">本轮重现</span>' : ''}
             </div>
             <div class="prose">${renderMarkdown(curCard.front || '')}</div>
            </div>
            <div class="flash-face back">
             <div class="tiny" style="margin-bottom:3px">背面解答</div>
             <div class="prose">${renderMarkdown(curCard.back || '')}</div>
            </div>
            <div class="flash-mirror"></div>
           </div>
          </div>
          <div style="display:flex;justify-content:center;gap:5px;margin-top:6px;flex-wrap:wrap">
           <button type="button" class="btn sm" data-daily-rate="1">没想起来</button>
           <button type="button" class="btn sm" data-daily-rate="2">有点吃力</button>
           <button type="button" class="btn sm primary" data-daily-rate="3">记住了</button>
           <button type="button" class="btn sm" data-daily-rate="4">很熟练</button>
          </div>
         `
          : wrong.length
            ? `
            <div style="display:grid;gap:6px">
             ${wrong
              .slice(0, 2)
              .map((w) => {
               const stem = w.question?.stem || w.stem || '';
               return `<div class="daily-wrong-row">
                <div class="prose" style="font-size:12.6px;margin-bottom:4px">${renderInlineMath(stem)}</div>
                <div class="row-between" style="gap:6px;flex-wrap:wrap">
                 <div style="display:flex;gap:5px;align-items:center">
                  <span class="chip err">${esc(w.cause || '待归因')}</span>
                  <span class="tiny mono">错 ${w.count || 1} 次 · ${w.streak || 0}/3</span>
                 </div>
                 <button type="button" class="btn sm" data-wrong-tutor="${esc(w.question_id)}" data-stem="${esc(stem)}">AI 带练 →</button>
                </div>
               </div>`;
              })
              .join('')}
            </div>
           `
            : `
            <div id="dailyWeeklyReportCard" style="cursor:pointer" title="点击查看近 7 天详细学习周报">
             <div class="daily-report-metrics daily-report-metrics-compact" style="margin-bottom:6px">
              <div><div class="tiny">本周累计</div><b>${displayReportMinutes} 分钟</b></div>
              <div><div class="tiny">刷题表现</div><b>${report.attempts || 0} 题${
                report.accuracy !== null && report.accuracy !== undefined ? ` · ${Math.round(report.accuracy * 100)}%` : ''
               }</b></div>
              <div><div class="tiny">记忆卡复习</div><b>${report.reviews || 0} 次</b></div>
              <div title="全图谱已掌握 ${masteredConceptCnt} / ${totalConceptCnt}（${masteredPct}%）· 在学 ${learningConceptCnt} · 节点均分 ${avgMasteryPct}%"><div class="tiny">全图谱掌握</div><b>${masteredConceptCnt} / ${totalConceptCnt}</b></div>
             </div>
            </div>
           `
        }
        <div class="kw-weekly-sub-block">
         <div class="row-between" style="margin-bottom:4px">
          <span class="tiny">点击任意日期原地展开当日学习记录</span>
          <button type="button" class="kw-text-link tiny" data-expand-card="report">7天周报 (${displayReportMinutes}′) →</button>
         </div>
         <div data-mcal-mount="inline">
          ${this._renderMonthCalendar(this._calMonthOffset || 0, new Date(), calMonth, this._calSelectedDate)}
         </div>
         <div id="dailyCalLedgerMount" class="kw-cal-ledger-host">
          ${this._calSelectedDate && this._calDayCache[this._calSelectedDate] ? this._renderDayLedgerHTML(this._calDayCache[this._calSelectedDate]) : ''}
         </div>
        </div>
       </article>
      </div>
     </div>`
     }
    </div>
   </div>
  `;

  this.bindEvents(container);
 }

 _renderAdaptiveCalibrationStrip(adaptive) {
  const chips = (adaptive?.calibration_chips || []).slice(0, 5);
  const stratName = adaptive?.active_strategy?.name || '例子先行+类比';
  const stageLbl = adaptive?.stage_label || '纯净中立模式';
  const rulesCnt = Number(adaptive?.prefs_summary?.rules_count || 0);
  return `
   <section class="kw-adapt-ribbon" id="dailyAdaptiveBar" data-stage-key="${esc(adaptive?.stage_key || 'neutral')}">
    <div class="kw-adapt-ribbon-meta">
     <span class="kw-meta-tag">${esc(stageLbl)}</span>
     <span class="tiny kw-adapt-status" title="${esc(adaptive?.tone_badge || '')}">当前策略：${esc(stratName)}${rulesCnt ? ` · ${rulesCnt} 条习惯` : ''}</span>
    </div>
    <div class="kw-adapt-chips" role="group" aria-label="一键调节 AI 讲解习惯">
     ${chips
      .map(
       (c) => `<button type="button" class="kw-adapt-chip ${c.active ? 'is-active' : ''}" data-cal-chip="${esc(c.id)}" title="${esc(c.desc || c.label)}">${esc(c.label)}</button>`
      )
      .join('')}
     <button type="button" class="btn sm kw-adapt-ai-btn" id="btnDailyAiCalibrate" title="让 AI 结合你的学段、近期信号与错题自动定制讲解习惯">AI 自适应校准</button>
    </div>
   </section>
  `;
 }

 _openAiCalibrationModal(adaptive, refreshAll) {
  const curRules = adaptive?.prefs_summary?.rules_preview || [];
  openModal({
   title: 'AI 学习习惯自适应校准',
   width: 490,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     <div class="tiny" style="line-height:1.55">
      当前模式：<b>${esc(adaptive?.stage_label || '纯净中立模式')}</b> · 策略：<b>${esc(adaptive?.active_strategy?.name || '例子先行+类比')}</b>（${esc(adaptive?.tone_badge || '')}）
     </div>
     ${
      curRules.length
       ? `<div class="kw-cal-cur-rules">
           <div class="tiny" style="margin-bottom:4px">当前生效的个性化规则：</div>
           ${curRules.map((r) => `<div class="tiny" style="color:var(--ink-2)">· ${esc(r)}</div>`).join('')}
          </div>`
       : ''
     }
     <div>
      <div class="tiny" style="margin-bottom:5px">告诉 AI 你最近的学习感受或习惯要求（可选，留空则由 AI 按学段与近期记录自动诊断）：</div>
      <textarea class="input" id="calNoteInput" rows="3" placeholder="例如：公式推导总是跳太快，希望先画受力图/状态图再给符号；每讲完一个概念就出一道易错辨析题"></textarea>
     </div>
     <div class="tiny" style="color:var(--ink-3)">校准前会自动存一份备份，随时能在 设置 → 讲解习惯 里恢复。</div>
    </div>`,
   footHTML: `
    <button type="button" class="btn ghost" id="btnCalCancel">取消</button>
    <button type="button" class="btn primary" id="btnCalRunAi">立即由 AI 分析并校准</button>`,
   onMount: (mRoot, close) => {
    mRoot.querySelector('#btnCalCancel').onclick = close;
    mRoot.querySelector('#btnCalRunAi').onclick = async () => {
     const btn = mRoot.querySelector('#btnCalRunAi');
     const note = (mRoot.querySelector('#calNoteInput')?.value || '').trim();
     btn.disabled = true;
     btn.textContent = 'AI 正在分析并校准…';
     try {
      const res = await api.post('/api/learn/adapt/calibrate', {
       feedback_kind: 'auto_ai',
       note,
       use_ai: true,
      });
      close();
      toast(res.summary || 'AI 已更新你的学习习惯与教学策略', '✓');
      await refreshAll();
     } catch (err) {
      btn.disabled = false;
      btn.textContent = '立即由 AI 分析并校准';
      toast(err.message || '校准失败', '△');
     }
    };
   },
  });
 }

  /**
   * 可点击时光日历（支持原地展开当日学习账单，以及周报弹窗复用）
   */
 _renderMonthCalendar(monthOffset = 0, now = new Date(), calMonth = null, selectedDate = null) {
  const lang = getUiLang();
  const WEEKDAYS = lang === 'en' ? ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'] : lang === 'ja' ? ['月', '火', '水', '木', '金', '土', '日'] : ['一', '二', '三', '四', '五', '六', '日'];
  const realY = now.getFullYear();
  const realM = now.getMonth();
  const realD = now.getDate();

  const viewFirst = new Date(realY, realM + Number(monthOffset || 0), 1);
  const vy = viewFirst.getFullYear();
  const vm = viewFirst.getMonth();
  const monthKey = `${vy}-${String(vm + 1).padStart(2, '0')}`;
  const mData = (calMonth && calMonth.month === monthKey ? calMonth : this._calMonthCache?.[monthKey]) || null;
  const dayMap = new Map();
  for (const row of mData?.days || []) {
   if (row?.date) dayMap.set(row.date, row);
  }
  const leadCount = (viewFirst.getDay() + 6) % 7; // 周一为首列 (0..6)
  const daysInMonth = new Date(vy, vm + 1, 0).getDate();
  const totalCells = Math.ceil((leadCount + daysInMonth) / 7) * 7;

  const cellsHTML = [];
  for (let idx = 0; idx < totalCells; idx++) {
   const dayOffset = idx - leadCount + 1;
   const cellDate = new Date(vy, vm, dayOffset);
   const cy = cellDate.getFullYear();
   const cm = cellDate.getMonth();
   const cd = cellDate.getDate();
   const iso = `${cy}-${String(cm + 1).padStart(2, '0')}-${String(cd).padStart(2, '0')}`;
   const isOutside = cm !== vm || cy !== vy;
   const isToday = cy === realY && cm === realM && cd === realD;
   const isSel = selectedDate === iso;
   const info = !isOutside ? dayMap.get(iso) : null;
   const lv = Number(info?.level || 0);
   const mins = Number(info?.minutes || 0);
   const cls = ['kw-mcal-cell'];
   if (isOutside) cls.push('is-outside');
   if (isToday) cls.push('is-today');
   if (isSel) cls.push('is-selected');
   if (lv > 0) cls.push(`is-lv-${Math.min(4, lv)}`);
   const tip = isOutside ? '' : mins > 0 ? `${iso} · 学习 ${mins} 分钟（点击查看当日详情）` : `${iso} · 点击查看当日记录`;
   if (isOutside) {
    cellsHTML.push(`<span class="${cls.join(' ')}"><span class="kw-mcal-num">${cd}</span></span>`);
   } else {
    cellsHTML.push(`<button type="button" class="${cls.join(' ')}" data-cal-day="${iso}" title="${esc(tip)}"${isToday ? ' aria-current="date"' : ''} aria-pressed="${isSel}"><span class="kw-mcal-num">${cd}</span></button>`);
   }
  }

  return `
   <div class="kw-mcal" role="group" aria-label="${vy}年${vm + 1}月日历">
    <div class="kw-mcal-hd">
     <button type="button" class="kw-mcal-title" data-mcal-reset="1" title="${monthOffset ? '点击回到本月' : `${vy}年${vm + 1}月`}">${vy}年${vm + 1}月${mData?.active_days ? ` · 活跃 ${mData.active_days} 天` : ''}</button>
     <div class="kw-mcal-nav">
      <button type="button" class="kw-mcal-arrow" data-mcal-step="-1" title="上个月" aria-label="上个月">
       <svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.8 3.2L5 7l3.8 3.8"/></svg>
      </button>
      <button type="button" class="kw-mcal-arrow" data-mcal-step="1" title="下个月" aria-label="下个月">
       <svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5.2 3.2L9 7l-3.8 3.8"/></svg>
      </button>
     </div>
    </div>
    <div class="kw-mcal-weekdays" aria-hidden="true">
     ${WEEKDAYS.map((w) => `<span>${w}</span>`).join('')}
    </div>
    <div class="kw-mcal-grid">
     ${cellsHTML.join('')}
    </div>
   </div>
  `;
 }

 _renderDayLedgerHTML(ledger) {
  if (!ledger) return '';
  const d = esc(ledger.date || '');
  const mins = Number(ledger.minutes || 0);
  const rev = ledger.reviews || { total: 0, good: 0, again: 0 };
  const att = ledger.attempts || { total: 0, correct: 0, wrong: 0, items: [] };
  const sess = Array.isArray(ledger.sessions) ? ledger.sessions : [];
  const concepts = Array.isArray(ledger.concepts) ? ledger.concepts : [];
  const notes = Array.isArray(ledger.notes) ? ledger.notes : [];

  if (ledger.is_empty) {
   return `<div class="kw-cal-ledger">
    <div class="row-between" style="margin-bottom:4px">
     <b class="tiny" style="color:var(--ink)">${d} · 当日学习账单</b>
     <button type="button" class="kw-text-link tiny" data-cal-close="1">收起</button>
    </div>
    <div class="tiny">这一天没有学习、复习或笔记记录。</div>
   </div>`;
  }

  return `<div class="kw-cal-ledger">
   <div class="row-between" style="margin-bottom:6px;gap:6px">
    <b class="tiny" style="color:var(--ink)">${d} · 学习 ${mins} 分钟</b>
    <button type="button" class="kw-text-link tiny" data-cal-close="1">收起</button>
   </div>
   <div class="kw-cal-ledger-stats tiny mono">
    <span>对话 ${sess.length} 场${ledger.chat_minutes ? ` (${ledger.chat_minutes}′)` : ''}</span>
    <span>复习 ${rev.total} 次${rev.total ? ` (记住 ${rev.good})` : ''}</span>
    <span>做题 ${att.total} 道${att.total ? ` (对 ${att.correct})` : ''}</span>
    ${notes.length ? `<span>笔记 ${notes.length} 篇</span>` : ''}
   </div>
   ${
    concepts.length
     ? `<div class="kw-cal-ledger-sec">
         <span class="tiny">推进知识点：</span>
         ${concepts
          .slice(0, 5)
          .map((c) => `<span class="kw-meta-tag">${esc(c.name)} ${Math.round(Number(c.mastery || 0) * 100)}%</span>`)
          .join('')}
        </div>`
     : ''
   }
   ${
    sess.length
     ? `<div class="kw-cal-ledger-sec">
         ${sess
          .slice(0, 4)
          .map(
           (s) => `<button type="button" class="kw-cal-ledger-link" data-ledger-sid="${esc(s.id)}">
            <span>对话 · ${esc(s.title)}</span>
            <span class="mono tiny">${Number(s.minutes || 1)}′ →</span>
           </button>`
          )
          .join('')}
        </div>`
     : ''
   }
   ${
    notes.length
     ? `<div class="kw-cal-ledger-sec">
         ${notes
          .slice(0, 3)
          .map(
           (n) => `<button type="button" class="kw-cal-ledger-link" data-ledger-note="${esc(n.path)}">
            <span>笔记 · ${esc(n.title)}</span>
            <span class="tiny">打开 →</span>
           </button>`
          )
          .join('')}
        </div>`
     : ''
   }
   ${
    att.wrong > 0
     ? `<div class="kw-cal-ledger-sec">
         <button type="button" class="kw-cal-ledger-link" data-ledger-wrong="1">
          <span>当日错题 ${att.wrong} 道（点去错题本复盘）</span>
          <span class="tiny">去复盘 →</span>
         </button>
        </div>`
     : ''
   }
  </div>`;
 }

 _bindDayLedgerActions(ledgerHost) {
  if (!ledgerHost) return;
  ledgerHost.querySelector('[data-cal-close]')?.addEventListener('click', () => {
   this._calSelectedDate = null;
   ledgerHost.innerHTML = '';
   const hostCard = ledgerHost.closest('.kw-weekly-sub-block, .is-modal-cal') || document;
   hostCard.querySelectorAll('.kw-mcal-cell.is-selected').forEach((el) => {
    el.classList.remove('is-selected');
    el.setAttribute('aria-pressed', 'false');
   });
  });
  ledgerHost.querySelectorAll('[data-ledger-sid]').forEach((b) => {
   b.onclick = async (e) => {
    const sid = b.dataset.ledgerSid;
    if (sid) await this.chat.selectSession(sid, getOriginFromEvent(e));
   };
  });
  ledgerHost.querySelectorAll('[data-ledger-note]').forEach((b) => {
   b.onclick = () => {
    const p = b.dataset.ledgerNote;
    if (p) this.app.openNoteByPath(p);
   };
  });
  ledgerHost.querySelectorAll('[data-ledger-wrong]').forEach((b) => {
   b.onclick = (e) => {
    this.app.learn.tab = 'wrong';
    this.app.switchView('learn', null, getOriginFromEvent(e));
   };
  });
 }

 _bindMonthCalendarMount(mountEl, getOffset, setOffset, ledgerHost = null) {
  if (!mountEl) return;
  if (ledgerHost) this._bindDayLedgerActions(ledgerHost);
  mountEl.onclick = async (e) => {
   const stepBtn = e.target.closest('[data-mcal-step]');
   const resetBtn = e.target.closest('[data-mcal-reset]');
   const dayBtn = e.target.closest('[data-cal-day]');
   if (!stepBtn && !resetBtn && !dayBtn) return;
   e.stopPropagation();

   if (dayBtn) {
    const iso = dayBtn.dataset.calDay;
    if (!iso) return;
    if (this._calSelectedDate === iso) {
     this._calSelectedDate = null;
     mountEl.innerHTML = this._renderMonthCalendar(getOffset(), new Date(), null, null);
     if (ledgerHost) ledgerHost.innerHTML = '';
     return;
    }
    this._calSelectedDate = iso;
    mountEl.innerHTML = this._renderMonthCalendar(getOffset(), new Date(), null, iso);
    if (ledgerHost) {
     if (this._calDayCache[iso]) {
      ledgerHost.innerHTML = this._renderDayLedgerHTML(this._calDayCache[iso]);
      this._bindDayLedgerActions(ledgerHost);
     } else {
      ledgerHost.innerHTML = `<div class="kw-cal-ledger"><span class="tiny">正在读取 ${esc(iso)} 的学习记录…</span></div>`;
      try {
       const ledger = await api.get(`/api/learn/day/${encodeURIComponent(iso)}`);
       this._calDayCache[iso] = ledger;
       if (this._calSelectedDate === iso) {
        ledgerHost.innerHTML = this._renderDayLedgerHTML(ledger);
        this._bindDayLedgerActions(ledgerHost);
       }
      } catch (err) {
       ledgerHost.innerHTML = `<div class="kw-cal-ledger"><span class="tiny">读取 ${esc(iso)} 失败：${esc(err?.message || '请稍后重试')}</span></div>`;
      }
     }
    }
    return;
   }

   const next = stepBtn ? getOffset() + Number(stepBtn.dataset.mcalStep || 0) : 0;
   setOffset(next);
   const mKey = this._monthStrForOffset(next);
   if (!this._calMonthCache[mKey] && !this.offline) {
    try {
     const fetched = await api.get(`/api/learn/calendar?month=${encodeURIComponent(mKey)}`);
     if (fetched?.month) this._calMonthCache[fetched.month] = fetched;
    } catch {}
   }
   mountEl.innerHTML = this._renderMonthCalendar(next, new Date(), this._calMonthCache[mKey] || null, this._calSelectedDate);
  };
 }

 _buildInsightPairs(insights = [], insightRecs = [], concepts = []) {
  const validConcepts = (concepts || []).filter((c) => c?.name && !/知识库$/.test(c.name) && c.kind !== 'idea');
  const resolveNode = (ref, fallbackSub = '') => {
   if (ref && typeof ref === 'object') {
    const nm = ref.name || ref.id || '核心概念';
    return { full: nm, short: distillConceptShort(nm, 10), domain: inferTrueDiscipline(nm, ref.subject || fallbackSub) };
   }
   const hit = (concepts || []).find((c) => c.id === ref || c.name === ref);
   if (hit) {
    return { full: hit.name, short: distillConceptShort(hit.name, 10), domain: inferTrueDiscipline(hit.name, hit.subject || fallbackSub) };
   }
   const nm = String(ref || '核心概念');
   return { full: nm, short: distillConceptShort(nm, 10), domain: inferTrueDiscipline(nm, fallbackSub) };
  };

  const pairs = [];
  const seenKeys = new Set();
  const pushUniquePair = (nodeA, nodeB, scorePct, bridgeTag, customSummary = '') => {
   if (!nodeA?.full || !nodeB?.full) return false;
   if (areSameTopicOrDiscipline(nodeA.full, nodeB.full, nodeA.domain, nodeB.domain)) return false;
   const key = [nodeA.short, nodeB.short].sort().join('||');
   if (seenKeys.has(key)) return false;
   seenKeys.add(key);
   const summary =
    customSummary ||
    `${nodeA.domain} × ${nodeB.domain} · 底层状态演化与求解结构可跨学科相互迁移印证`;
   pairs.push({
    nodeA,
    nodeB,
    scorePct,
    bridgeTag,
    title: `${nodeA.short} ↔ ${nodeB.short}`,
    summary,
    askPrompt: `请从底层数学与结构同构的角度，为我深度串讲 ${nodeA.domain} 的 ${nodeA.full} 与 ${nodeB.domain} 的 ${nodeB.full} 的内在共性、形式化映射以及解题或工程方法如何相互迁移。`,
   });
   return true;
  };

  // 1. 先吸纳后端图谱洞察中真正跨学科且非同义镜像的关联对
  const maxLen = Math.max(insights?.length || 0, insightRecs?.length || 0);
  for (let i = 0; i < maxLen; i++) {
   const gIns = insights?.[i] || null;
   const rIns = insightRecs?.[i] || null;
   const fmt = rIns ? formatCleanInsight(rIns) : null;
   let nodeA = null;
   let nodeB = null;
   if (gIns && (gIns.a || gIns.b || gIns.a_name || gIns.b_name)) {
    nodeA = resolveNode(gIns.a || gIns.a_name, gIns.a_subject || '');
    nodeB = resolveNode(gIns.b || gIns.b_name, gIns.b_subject || '');
   } else if (fmt?.fullA && fmt?.fullB) {
    const domParts = (fmt.detail || '').split(/[×·]/).map((x) => x.trim()).filter(Boolean);
    nodeA = resolveNode(fmt.fullA, domParts[0] || '');
    nodeB = resolveNode(fmt.fullB, domParts[1] || '');
   }
   if (!nodeA || !nodeB) continue;
   const rawScore = gIns?.score ?? gIns?.similarity ?? null;
   const scorePct =
    rawScore !== null && rawScore !== undefined && Number(rawScore) > 0
     ? Math.max(50, Math.min(99, Math.round(Number(rawScore) > 1 ? Number(rawScore) : Number(rawScore) * 100)))
     : null;
   const cleanReason = `${nodeA.domain} × ${nodeB.domain} · 底层模型与推导结构可跨领域相互迁移印证`;
   pushUniquePair(nodeA, nodeB, scorePct, '跨科关联', cleanReason);
  }
  return pairs.slice(0, 6);
 }

 _mapCrossInsights(crossInsights) {
  return (Array.isArray(crossInsights) ? crossInsights : []).map((ci) => ({
   title: ci.title || `${ci.anchor_known} ↔ ${ci.target_concept}`,
   nodeA: { full: ci.anchor_known, short: distillConceptShort(ci.anchor_known, 10), domain: ci.domain_a || '学科 A' },
   nodeB: { full: ci.target_concept, short: distillConceptShort(ci.target_concept, 10), domain: ci.domain_b || '学科 B' },
   bridgeTag: ci.bridge_tag || '跨学科同构',
   anchorEngaged: Boolean(ci.anchor_engaged),
   stepKnown: ci.step_known || '',
   summary: ci.bridge_insight || '',
   askPrompt: ci.entry_prompt || (ci.anchor_engaged ? `从已学的${ci.anchor_known}切入串讲${ci.target_concept}` : `把${ci.anchor_known}和${ci.target_concept}放在一起对比串讲`),
  }));
 }

 _renderInsightCardInnerHTML(insights = [], insightRecs = [], parkingRecs = [], concepts = [], crossInsights = null) {
  const pairs = Array.isArray(crossInsights)
   ? this._mapCrossInsights(crossInsights)
   : this._buildInsightPairs(insights, insightRecs, concepts);
  const total = pairs.length;
  const idx = total ? ((this._insightIdx % total) + total) % total : 0;
  const cur = pairs[idx] || null;

  return `
   <div class="row-between" style="margin-bottom:4px;flex-wrap:wrap;gap:6px">
    <div style="display:flex;align-items:center;gap:7px;min-width:0">
     <b style="cursor:pointer" data-expand-card="insight" title="点击查看全部跨学科关联发现">${esc(t('home.cross_obs'))}</b>
     <span class="kw-meta-tag is-idea">${cur ? esc(cur.bridgeTag) : '等待跨科交集'}</span>
    </div>
    <div style="display:flex;align-items:center;gap:3px;flex:none">
     ${
      total > 1
       ? `<div class="kw-ins-pager" role="group" aria-label="切换跨学科观察组">
           <button type="button" class="kw-mcal-arrow" data-ins-step="-1" title="上一组关联" aria-label="上一组关联">
            <svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="M8.8 3.2L5 7l3.8 3.8"/></svg>
           </button>
           <span class="mono tiny kw-ins-pager-num">${idx + 1}/${total}</span>
           <button type="button" class="kw-mcal-arrow" data-ins-step="1" title="下一组关联" aria-label="下一组关联">
            <svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="M5.2 3.2L9 7l-3.8 3.8"/></svg>
           </button>
          </div>`
       : ''
     }
     ${
      cur
       ? `<button type="button" class="btn sm ghost" data-ins-ask="${esc(cur.askPrompt)}" data-ins-title="${esc(cur.title)}" title="${cur.anchorEngaged ? '从已学概念切入串讲跨学科共性' : '对比串讲这一组跨学科共性'}">串讲</button>`
       : ''
     }
     <button type="button" class="btn sm ghost" data-expand-card="insight">放大</button>
    </div>
   </div>

   ${cur ? this._renderInsightResonanceSVG(cur) : ''}

   <div style="margin-top:4px;display:grid;gap:5px">
    ${
     cur
      ? `<div class="kw-insight-caption" data-ins-ask="${esc(cur.askPrompt)}" data-ins-title="${esc(cur.title)}" style="cursor:pointer" title="点击请 AI 深度串讲这一组跨学科同构原理">
          ${cur.stepKnown ? `<div class="tiny" style="color:var(--ink-2)">${esc(cur.stepKnown)}</div>` : ''}
          <div class="row-between" style="gap:6px">
           <div class="kw-insight-cap-title">${renderInlineMath(cur.title)}</div>
           <span class="tiny kw-ins-cta-txt">${cur.anchorEngaged ? '从已学切入 →' : '对比切入 →'}</span>
          </div>
          <div class="tiny kw-insight-cap-sub">${renderInlineMath(cur.summary)}</div>
         </div>`
      : `<div class="tiny" style="line-height:1.55;padding:10px 2px">当前尚未检测到跨两个不同学科的底层同构关联；随着多学科笔记与对话积累，此处会自动亮起（绝不硬凑伪关联）。</div>`
    }
   </div>
  `;
 }

 /**
  * 跨学科观察 · 双域交汇谐振仪（Coupled Dual-Domain Harmonic Bridge，原版动态实现）
  * - 左右双学科场环反向微旋，中间双共轭驻波弦随相位实时呼吸起伏
  * - 两枚双向流光粒子沿上下谐振弦往返穿梭，交汇于中央同构菱晶核并激起柔波脉冲
  * - 已移除写死的假百分比（91%），尊重系统「减少动态效果」
  */
 _renderInsightResonanceSVG(pair) {
  if (!pair) {
   return `
    <div class="kw-ins-stage">
     <svg viewBox="0 0 340 94" class="daily-insight-svg" aria-label="等待发现跨学科关联">
      <circle cx="116" cy="42" r="24" fill="none" stroke="var(--line-2)" stroke-dasharray="3 3.5"/>
      <circle cx="224" cy="42" r="24" fill="none" stroke="var(--line-2)" stroke-dasharray="3 3.5"/>
      <line x1="140" y1="42" x2="200" y2="42" stroke="var(--line-2)" stroke-dasharray="2.5 3"/>
      <polygon points="170,36 176,42 170,48 164,42" fill="var(--bg-elev)" stroke="var(--idea)" stroke-width="1.2"/>
      <text x="170" y="82" text-anchor="middle" fill="var(--ink-3)" font-size="11.2">添加目标或笔记后自动织出跨学科同构谐振</text>
     </svg>
    </div>
   `;
  }

  const { nodeA, nodeB, bridgeTag, askPrompt, title } = pair;
  return `
   <div class="kw-ins-stage" data-ins-stage="1">
    <svg viewBox="0 0 340 108" class="daily-insight-svg kw-ins-resonance-svg" aria-label="跨学科双域谐振图：${esc(title)}">
     <!-- 尺规基准轴与刻度线 -->
     <g stroke="var(--line)" stroke-width="0.85" stroke-dasharray="2 2.8">
      <line x1="14" y1="52" x2="38" y2="52"/>
      <line x1="98" y1="52" x2="148" y2="52"/>
      <line x1="192" y1="52" x2="242" y2="52"/>
      <line x1="302" y1="52" x2="326" y2="52"/>
     </g>
     <g stroke="var(--line-2)" stroke-width="0.8" opacity="0.55">
      <line x1="170" y1="22" x2="170" y2="26"/>
      <line x1="170" y1="78" x2="170" y2="82"/>
     </g>

     <!-- 中央双域交汇透镜弧（Vesica Piscis Lens） -->
     <g fill="none" stroke="var(--idea)" stroke-width="0.9" opacity="0.28">
      <path d="M 170 29 A 28 28 0 0 1 170 75"/>
      <path d="M 170 29 A 28 28 0 0 0 170 75"/>
     </g>
     <circle class="kw-ins-pulse-ring" cx="170" cy="52" r="12" fill="none" stroke="var(--kw-ins-copper)" stroke-width="1.05" opacity="0.3"/>

     <!-- 双共轭呼吸谐振波弦（JS 实时驱动相位：左紫域 ↔ 右赤铜域） -->
     <path class="kw-ins-wave-a" d="M 80 52 C 112 30, 140 30, 170 52 C 200 74, 228 74, 260 52" fill="none" stroke="var(--idea)" stroke-width="1.3" opacity="0.78"/>
     <path class="kw-ins-wave-b" d="M 80 52 C 112 74, 140 74, 170 52 C 200 30, 228 30, 260 52" fill="none" stroke="var(--kw-ins-copper)" stroke-width="1.25" stroke-dasharray="3.4 2.8" opacity="0.8"/>

     <!-- 双向穿梭流光粒子与柔晕（A->B 紫光 与 B->A 赤铜光） -->
     <circle class="kw-ins-photon-ab-halo" cx="125" cy="36" r="5.6" fill="var(--idea)" opacity="0.18"/>
     <circle class="kw-ins-photon-ab" cx="125" cy="36" r="2.7" fill="var(--idea)"/>
     <circle class="kw-ins-photon-ba-halo" cx="215" cy="36" r="5.6" fill="var(--kw-ins-copper)" opacity="0.2"/>
     <circle class="kw-ins-photon-ba" cx="215" cy="36" r="2.6" fill="var(--kw-ins-copper)"/>

     <!-- 左学科场环 A (cx=68, cy=52 · 紫域) -->
     <g class="kw-ins-field-a">
      <circle cx="68" cy="52" r="27" fill="none" stroke="var(--idea)" stroke-width="0.95" stroke-dasharray="3.6 3.2" opacity="0.44"/>
      <circle cx="95" cy="52" r="2" fill="var(--idea)" opacity="0.85"/>
      <circle cx="41" cy="52" r="1.4" fill="var(--idea)" opacity="0.48"/>
     </g>
     <g class="kw-ins-hub" data-path-concept="${esc(nodeA.full)}" style="cursor:pointer">
      <title>${esc(nodeA.domain)} · ${esc(nodeA.full)}（点击围绕此概念学习）</title>
      <text x="68" y="14" text-anchor="middle" font-size="10.2" font-weight="500" fill="var(--idea)" opacity="0.9">${esc(nodeA.domain)}</text>
      <circle cx="68" cy="52" r="12" fill="var(--bg-elev)" stroke="var(--idea)" stroke-width="1.4"/>
      <circle cx="68" cy="52" r="3.3" fill="var(--idea)"/>
      <text x="68" y="98" text-anchor="middle" font-size="11.3" font-weight="600" fill="var(--ink)">${esc(nodeA.short)}</text>
     </g>

     <!-- 右学科场环 B (cx=272, cy=52 · 暖赤铜) -->
     <g class="kw-ins-field-b">
      <circle cx="272" cy="52" r="27" fill="none" stroke="var(--kw-ins-copper)" stroke-width="0.95" stroke-dasharray="3.6 3.2" opacity="0.45"/>
      <circle cx="245" cy="52" r="2" fill="var(--kw-ins-copper)" opacity="0.85"/>
      <circle cx="299" cy="52" r="1.4" fill="var(--kw-ins-copper)" opacity="0.48"/>
     </g>
     <g class="kw-ins-hub" data-path-concept="${esc(nodeB.full)}" style="cursor:pointer">
      <title>${esc(nodeB.domain)} · ${esc(nodeB.full)}（点击围绕此概念学习）</title>
      <text x="272" y="14" text-anchor="middle" font-size="10.2" font-weight="500" fill="var(--kw-ins-copper)" opacity="0.92">${esc(nodeB.domain)}</text>
      <circle cx="272" cy="52" r="12" fill="var(--bg-elev)" stroke="var(--kw-ins-copper)" stroke-width="1.4"/>
      <circle cx="272" cy="52" r="3.3" fill="var(--kw-ins-copper)"/>
      <text x="272" y="98" text-anchor="middle" font-size="11.3" font-weight="600" fill="var(--ink)">${esc(nodeB.short)}</text>
     </g>

     <!-- 中央同构菱晶交汇核 (cx=170, cy=52；不展示写死假分数) -->
     <g class="kw-ins-core" data-ins-ask="${esc(askPrompt)}" data-ins-title="${esc(title)}" style="cursor:pointer">
      <title>点击请 AI 深度串讲 ${esc(title)} 的底层同构机理</title>
      <circle cx="170" cy="52" r="12.2" fill="var(--bg-elev)" stroke="var(--line-2)" stroke-width="0.95"/>
      <g class="kw-ins-prism">
       <polygon points="170,43.8 178.2,52 170,60.2 161.8,52" fill="var(--bg-elev)" stroke="var(--idea)" stroke-width="1.4" stroke-linejoin="round"/>
       <circle cx="170" cy="52" r="2.2" fill="var(--kw-ins-copper)"/>
      </g>
      <text x="170" y="92" text-anchor="middle" font-size="9.8" fill="var(--idea)" font-weight="550">${esc(bridgeTag || '跨科关联')}</text>
     </g>
    </svg>
   </div>
  `;
 }

 /**
  * 今日推荐主卡右侧 · 可动尺规浑天星盘（Interactive Animated Astrolabe，原版动态实现）
  * - 无外框直接浮于纸面，杜绝图内杂乱截断文字
  * - 72 刻度外环 + 偏心黄道环 + 双倾角浑天椭圆轨 + 窥衡指针 + 任务行星珠 + 中心八芒主星
  * - 持续静谧旋转，支持鼠标悬停视差牵引与点按拨动旋转（尊重系统「减少动态效果」）
  */
 _renderTodayAstrolabeSVG({ heroTitle = '', hero = null, plan = {}, gaps = [] } = {}) {
  const masteryRatio = Math.max(0.08, Math.min(1, Number(hero?.mastery ?? 0.12)));
  const rCore = 19;
  const circ = (2 * Math.PI * rCore).toFixed(2);
  const dashOff = (2 * Math.PI * rCore * (1 - masteryRatio)).toFixed(2);

  const blocks = Array.isArray(plan?.blocks) ? plan.blocks : [];
  const orbitTasks = (blocks.length ? blocks : [{ title: heroTitle || '今日主线', done: false }, ...(gaps || []).slice(0, 2)])
   .slice(0, 3);

  // 72 枚精密角度刻度（每 5° 一刻，每 30° 主刻度加长）
  const degreeTicks = Array.from({ length: 72 }, (_, i) => {
   const deg = i * 5;
   const rad = ((deg - 90) * Math.PI) / 180;
   const isMajor = i % 6 === 0;
   const isMid = !isMajor && i % 3 === 0;
   const rOuter = 82;
   const rInner = isMajor ? 75.2 : isMid ? 77.6 : 79.4;
   const x1 = (100 + Math.cos(rad) * rInner).toFixed(2);
   const y1 = (96 + Math.sin(rad) * rInner).toFixed(2);
   const x2 = (100 + Math.cos(rad) * rOuter).toFixed(2);
   const y2 = (96 + Math.sin(rad) * rOuter).toFixed(2);
   return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${isMajor ? 'var(--ink-2)' : 'var(--line-2)'}" stroke-width="${isMajor ? '1.15' : '0.75'}" opacity="${isMajor ? '0.72' : '0.62'}"/>`;
  }).join('');

  // 轨道上的 3 枚行星珠（对应今日计划/前置节点，悬停可看标题，点击直达）
  const planetConfigs = [
   { cx: 158, cy: 65, r: 4.2, ring: 7.2, tone: 'var(--accent)' },
   { cx: 47, cy: 71, r: 3.6, ring: 6.2, tone: 'var(--kw-cal-today, #A45023)' },
   { cx: 136, cy: 146, r: 3.4, ring: 5.8, tone: 'var(--ok)' },
  ];
  const planetsHTML = planetConfigs
   .map((cfg, idx) => {
    const task = orbitTasks[idx];
    const title = String(task?.title || heroTitle || '学习节点').replace(/^(?:学习新概念|补短板)[：:\s]*/, '');
    const done = Boolean(task?.done);
    return `
     <g class="kw-astro-planet" data-path-concept="${esc(title)}" style="cursor:pointer">
      <title>${esc(title)}${done ? '（已完成）' : '（点击切入学习）'}</title>
      <circle cx="${cfg.cx}" cy="${cfg.cy}" r="${cfg.ring}" fill="none" stroke="${cfg.tone}" stroke-width="0.85" opacity="0.38"/>
      <circle cx="${cfg.cx}" cy="${cfg.cy}" r="${cfg.r}" fill="${done ? cfg.tone : 'var(--bg-elev)'}" stroke="${cfg.tone}" stroke-width="1.35"/>
      ${done ? '' : `<circle cx="${cfg.cx}" cy="${cfg.cy}" r="1.45" fill="${cfg.tone}"/>`}
     </g>`;
   })
   .join('');

  return `
   <div class="kw-astrolabe-stage" id="dailyAstrolabeStage" title="轻点可拨动星盘旋转 · 点击轨道星珠可切入对应主题">
    <svg viewBox="0 0 200 192" class="kw-today-astrolabe" aria-label="今日学习星盘">
     <!-- 顶耳悬环（古典星盘冠环 Trone & Ring） -->
     <circle cx="100" cy="7.5" r="4.2" fill="none" stroke="var(--line-2)" stroke-width="1.1"/>
     <path d="M 95.5 13.5 Q 100 10.5 104.5 13.5" fill="none" stroke="var(--line-2)" stroke-width="1.1" stroke-linecap="round"/>

     <!-- 静息子午十字准线（留出中心呼吸区，不横穿主星） -->
     <g stroke="var(--line)" stroke-width="0.85">
      <line x1="12" y1="96" x2="72" y2="96"/>
      <line x1="128" y1="96" x2="188" y2="96"/>
      <line x1="100" y1="14" x2="100" y2="68"/>
      <line x1="100" y1="124" x2="100" y2="180"/>
     </g>

     <!-- 第 1 层：慢速顺时针旋转的外层分度盘 (84s/圈) -->
     <g class="kw-astro-layer-dial">
      <circle cx="100" cy="96" r="82.5" fill="none" stroke="var(--line-2)" stroke-width="1.05"/>
      <circle cx="100" cy="96" r="74.5" fill="none" stroke="var(--line)" stroke-width="0.8"/>
      ${degreeTicks}
     </g>

     <!-- 第 2 层：视差响应的双倾角浑天椭圆轨 -->
     <g class="kw-astro-layer-orbits">
      <ellipse cx="100" cy="96" rx="71" ry="27" transform="rotate(-26 100 96)" fill="none" stroke="var(--accent)" stroke-width="1.05" opacity="0.34"/>
      <ellipse cx="100" cy="96" rx="64" ry="22" transform="rotate(32 100 96)" fill="none" stroke="var(--line-2)" stroke-width="0.95" stroke-dasharray="2.8 3.4"/>
     </g>

     <!-- 第 3 层：反向旋转的古典偏心黄道环 (Ecliptic Circle, 52s/圈) -->
     <g class="kw-astro-layer-ecliptic">
      <circle cx="107" cy="90" r="53.5" fill="none" stroke="var(--ink-2)" stroke-width="0.95" opacity="0.28"/>
      <circle cx="107" cy="90" r="39.5" fill="none" stroke="var(--line-2)" stroke-width="0.85" stroke-dasharray="2 3.2"/>
      <circle cx="160.5" cy="90" r="2.7" fill="var(--bg-elev)" stroke="var(--ink-2)" stroke-width="1.15" opacity="0.7"/>
     </g>

     <!-- 第 4 层：窥衡指针 (Alidade) 与轨道行星珠 (34s/圈) -->
     <g class="kw-astro-layer-alidade">
      <line x1="36" y1="126" x2="164" y2="66" stroke="var(--accent)" stroke-width="0.9" opacity="0.38"/>
      <circle cx="36" cy="126" r="2" fill="var(--accent)" opacity="0.45"/>
      <circle cx="164" cy="66" r="2" fill="var(--accent)" opacity="0.45"/>
      ${planetsHTML}
     </g>

     <!-- 第 5 层：中心主星、掌握度进度弧与八芒罗盘星 -->
     <g class="kw-astro-core" data-path-concept="${esc(heroTitle || '今日主线')}" style="cursor:pointer">
      <title>今日主线：${esc(heroTitle || '核心概念')}（掌握度 ${Math.round(masteryRatio * 100)}%）</title>
      <circle cx="100" cy="96" r="${rCore}" fill="var(--bg-elev)" stroke="var(--line-2)" stroke-width="1.05"/>
      <circle cx="100" cy="96" r="${rCore}" fill="none" stroke="var(--accent)" stroke-width="1.85" stroke-linecap="round"
       stroke-dasharray="${circ}" stroke-dashoffset="${dashOff}" transform="rotate(-90 100 96)"/>
      <g class="kw-astro-star" stroke="var(--accent)" stroke-width="1.15" stroke-linecap="round">
       <path d="M 100 87.5 L 100 104.5 M 91.5 96 L 108.5 96"/>
       <path d="M 94.8 90.8 L 105.2 101.2 M 105.2 90.8 L 94.8 101.2" opacity="0.52"/>
      </g>
      <circle cx="100" cy="96" r="2.5" fill="var(--accent)"/>
     </g>
    </svg>
   </div>
  `;
 }

 _renderPathSVG(pathConcepts, gaps, allConcepts, plan = {}, prereqDiag = null, activePathDetail = null, recentSessions = []) {
  const realMap = new Map();
  for (const c of allConcepts || []) {
   if (!c || c.kind === 'idea') continue;
   const nm = String(c.name || '').trim();
   if (nm) realMap.set(nm.toLowerCase(), c);
   if (c.id) realMap.set(String(c.id), c);
  }
  const resolveReal = (nameOrId) => {
   const key = String(nameOrId || '').trim();
   return realMap.get(key) || realMap.get(key.toLowerCase()) || null;
  };

  // 不截断长度、绝不拿无关节点硬凑 4 个假前置！严格按真实拓扑路径渲染
  let items = [];
  let hasRealEdges = false;
  if (activePathDetail && Array.isArray(activePathDetail.nodes) && activePathDetail.nodes.length) {
   items = activePathDetail.nodes.map((n) => ({
    id: n.id,
    name: n.name || n.full_name || '',
    fullName: n.full_name || n.name || '',
    status: n.status || 'new',
    mastery: Number(n.mastery || 0),
    zone: n.zone || '',
    reason: n.reason || '',
   }));
   hasRealEdges = Array.isArray(activePathDetail.edges) && activePathDetail.edges.length > 0;
  } else if (prereqDiag?.anchor && Array.isArray(prereqDiag.nodes) && prereqDiag.nodes.length) {
   const byHopDesc = [...prereqDiag.nodes].sort((a, b) => Number(b.hop || 1) - Number(a.hop || 1));
   items = [
    ...byHopDesc.map((n) => ({
     id: n.id,
     name: n.name,
     fullName: n.full_name || n.name,
     status: n.status || 'review',
     mastery: Number(n.mastery || 0),
     zone: n.zone,
     reason: n.reason,
    })),
    {
     id: prereqDiag.anchor.id,
     name: prereqDiag.anchor.name,
     fullName: prereqDiag.anchor.full_name || prereqDiag.anchor.name,
     status: prereqDiag.anchor.status || 'learning',
     mastery: Number(prereqDiag.anchor.mastery || 0),
     zone: 'anchor',
     reason: '今日当前学习锚点',
    },
   ];
   hasRealEdges = items.length >= 2;
  } else if (Array.isArray(pathConcepts) && pathConcepts.length) {
   items = pathConcepts
    .filter((c) => c && c.kind !== 'idea')
    .map((c, idx, arr) => {
     const hit = resolveReal(c.id || c.name) || c;
     return {
      id: hit.id || c.id || '',
      name: String(hit.name || '').trim(),
      fullName: String(hit.name || '').trim(),
      status: hit.status || 'new',
      mastery: Number(hit.mastery || 0),
      zone: idx === arr.length - 1 ? 'anchor' : '',
     };
    });
   hasRealEdges = items.length >= 2;
  }

  if (!items.length) {
   const latestSess = Array.isArray(recentSessions) && recentSessions.length ? recentSessions[0] : null;
   if (latestSess) {
    return `<div style="padding:18px 0;display:flex;flex-direction:column;align-items:flex-start;gap:8px">
     <div class="tiny">暂未绑定固定路线，可直接按你最近的聊天内容提炼 3–5 步原子知识点路径（不铺满整本教材）。</div>
     <button type="button" class="btn sm" data-customize-session="${esc(latestSess.id)}">从对话《${esc(latestSess.title)}》提炼原子路径 →</button>
    </div>`;
   }
   return `<div class="tiny" style="padding:22px 0">开始具体提问、或为笔记添加 #Tag 后，这里会按你的实际聊天与在学进度展示精简的原子知识点路径。</div>`;
  }

  // 动态宽度：节点多时不压扁截断，自动平滑横向滚动；边严格按真实 DAG 连边绘制（分叉前置用弧线直连真实下游，绝不画假相邻箭头）
  const step = items.length === 1 ? 260 : 136;
  const w = Math.max(items.length === 1 ? 280 : 520, items.length * step);
  const idxById = new Map(items.map((it, idx) => [String(it.id || ''), idx]));
  const rawEdges = Array.isArray(activePathDetail?.edges) ? activePathDetail.edges : null;
  const realEdgePairs = [];
  if (rawEdges) {
   const seenEdge = new Set();
   for (const e of rawEdges) {
    const iu = idxById.get(String(e.src || ''));
    const iv = idxById.get(String(e.dst || ''));
    if (iu === undefined || iv === undefined || iu >= iv) continue;
    const ek = `${iu}->${iv}`;
    if (seenEdge.has(ek)) continue;
    seenEdge.add(ek);
    realEdgePairs.push({ iu, iv, reason: e.reason || '' });
   }
  } else if (hasRealEdges) {
   for (let i = 1; i < items.length; i++) realEdgePairs.push({ iu: i - 1, iv: i, reason: '' });
  }
  const hasSkipArcs = realEdgePairs.some((p) => p.iv > p.iu + 1);
  const cy = hasSkipArcs ? 38 : 27;
  const svgH = hasSkipArcs ? 118 : 106;
  const edgeSVG = realEdgePairs
   .map(({ iu, iv, reason }) => {
    const x1 = step * (iu + 0.5) + 21;
    const x2 = step * (iv + 0.5) - 21;
    if (x2 <= x1 + 6) return '';
    const prevDone = items[iu]?.zone === 'green' || items[iu]?.status === 'mastered';
    const edgeCol = prevDone ? 'var(--ok)' : 'var(--line-2)';
    const titleTag = reason ? `<title>${esc(reason)}</title>` : '';
    if (iv === iu + 1) {
     const mx = ((x1 + x2) / 2).toFixed(1);
     return `
      <g>${titleTag}
       <line x1="${x1}" y1="${cy}" x2="${x2}" y2="${cy}" stroke="${edgeCol}" stroke-width="1" opacity="0.55"/>
       <line x1="${x1}" y1="${cy}" x2="${x2}" y2="${cy}" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="3 6" opacity="0.52" class="daily-flow-line"/>
       <polygon points="${Number(mx) - 2.4},${cy - 2.4} ${Number(mx) + 2.4},${cy} ${Number(mx) - 2.4},${cy + 2.4}" fill="var(--bg-elev)" stroke="var(--ink-3)" stroke-width="1.15" stroke-linejoin="round"/>
      </g>`;
    }
    const sx = step * (iu + 0.5);
    const tx = step * (iv + 0.5);
    const midX = ((sx + tx) / 2).toFixed(1);
    const span = iv - iu;
    const arcY = Math.max(5, cy - 22 - Math.min(14, (span - 2) * 5));
    const yStart = cy - 16;
    return `
     <g>${titleTag}
      <path d="M ${sx} ${yStart} Q ${midX} ${arcY} ${tx} ${yStart}" fill="none" stroke="${edgeCol}" stroke-width="1.1" stroke-dasharray="3 3" opacity="0.68"/>
      <polygon points="${tx - 3},${yStart - 4} ${tx + 2.6},${yStart - 1} ${tx - 3},${yStart + 2}" fill="var(--bg-elev)" stroke="var(--ink-3)" stroke-width="1.05" stroke-linejoin="round"/>
     </g>`;
   })
   .join('');

  return `
   <div class="kw-path-scroll-wrap">
    <svg viewBox="0 0 ${w} ${svgH}" class="daily-path-svg" style="width:${items.length > 4 ? `${w}px` : '100%'};min-width:${items.length > 4 ? `${w}px` : '0'};max-width:${items.length > 4 ? 'none' : '100%'};height:${svgH}px;display:block">
     ${edgeSVG}
     ${items
      .map((c, i) => {
       const cx = items.length === 1 ? w * 0.5 : step * (i + 0.5);
       const mPct = Math.round(Number(c.mastery || 0) * 100);
       const rawN = String(c.name || '');
       const perLine = items.length > 3 ? 8 : 10;
       const linesCount = svgNameLines(rawN, perLine).length;
       const zoneLbl = c.zone === 'red' ? '前置红区' : c.zone === 'yellow' ? '前置待稳' : c.zone === 'anchor' ? '当前学习' : c.status === 'mastered' ? '已稳' : '掌握';
       const pctCol = c.zone === 'red' ? 'var(--err)' : c.zone === 'yellow' ? 'var(--warn)' : c.zone === 'anchor' ? 'var(--accent)' : c.status === 'mastered' ? 'var(--ok)' : 'var(--ink-3)';
       const nameY = cy + 34;
       const pctY = linesCount > 1 ? cy + 70 : cy + 53;
       return `
        <g class="daily-path-node" data-path-concept="${esc(c.fullName || c.name)}" style="cursor:pointer">
         <title>${esc(c.fullName || c.name)} · 掌握度 ${mPct}%${c.reason ? `（${c.reason}）` : ''}（点击开始学习）</title>
         ${renderPathMedallionSVG(cx, cy, c)}
         <text y="${nameY}" text-anchor="middle" font-size="12" font-weight="${c.zone === 'anchor' ? '600' : '500'}" fill="var(--ink)">${svgNameTspans(rawN, cx, perLine)}</text>
         <text x="${cx}" y="${pctY}" text-anchor="middle" font-size="11" fill="${pctCol}" class="kw-num">${zoneLbl} ${mPct}%</text>
        </g>
       `;
      })
      .join('')}
    </svg>
   </div>
  `;
 }

 _normalizeReportDaily(report) {
  const rows = Array.isArray(report?.daily) ? report.daily : [];
  return rows.map((row) => {
   const rawM = Number(row?.minutes || 0);
   const att = Number(row?.attempts || 0);
   const rev = Number(row?.reviews || 0);
   const mins = rawM > 0 ? rawM : att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
   return { ...row, minutes: mins, attempts: att, reviews: rev };
  });
 }

 _renderWeeklyBars(daily) {
  if (!daily.length) return '';
  const norm = daily.map((d) => {
   const rawM = Number(d?.minutes || 0);
   const att = Number(d?.attempts || 0);
   const rev = Number(d?.reviews || 0);
   const mins = rawM > 0 ? rawM : att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
   return { ...d, minutes: mins, attempts: att, reviews: rev };
  });
  const maxMin = Math.max(15, ...norm.map((d) => Number(d.minutes || 0)));
  return `
   <div class="daily-week-bars" aria-label="近7天每日学习分钟">
    ${norm
     .map((d) => {
      const mins = Math.max(0, Number(d.minutes || 0));
      const pct = mins > 0 ? Math.max(14, Math.round((mins / maxMin) * 100)) : 0;
      const rawDate = String(d.date || '');
      const mdMatch = rawDate.match(/(\d{2})-(\d{2})$/);
      const shortLbl = mdMatch ? `${Number(mdMatch[1])}/${Number(mdMatch[2])}` : rawDate.slice(5);
      const revCnt = Number(d.reviews || 0);
      return `<div class="daily-bar-col" title="${esc(rawDate)}: ${mins} 分钟 · ${d.attempts || 0} 题 · ${revCnt} 次复习">
       <span class="mono tiny daily-bar-val">${mins > 0 ? `${mins}′` : '0'}</span>
       <div class="daily-bar-track">${mins > 0 ? `<div class="daily-bar-fill" style="height:${pct}%"></div>` : ''}</div>
       <span class="mono tiny daily-bar-lbl">${esc(shortLbl)}</span>
      </div>`;
     })
     .join('')}
   </div>
  `;
 }

 bindEvents(container) {
  const refreshAll = async () => {
   await this.load(true);
   this.renderInto(container);
  };

  const openGoals = () => openGoalPlannerModal(this.app, refreshAll);

  container.querySelector('#btnTopGoalPlanner')?.addEventListener('click', openGoals);
  container.querySelector('#dailyGoalRingBtn')?.addEventListener('click', openGoals);
  container.querySelector('#btnHeroSetGoal')?.addEventListener('click', openGoals);
  container.querySelector('#btnEmptyPlanGoal')?.addEventListener('click', openGoals);
  container.querySelector('#btnEmptySetupCloudModel')?.addEventListener('click', () => {
   this.app.switchView('studio', 'models');
  });
  container.querySelector('#btnEmptyGoChat')?.addEventListener('click', (e) => {
   this.chat.setHomeMode('chat', getOriginFromEvent(e));
  });
  syncGlobalDemoModeIndicator(this.app, this.app?.chat?.meta || null);
  container.querySelector('#btnEmptyGoStore')?.addEventListener('click', (e) => {
   this.app.switchView('store', { fullView: true, tab: 'all', returnView: 'daily' }, e);
  });
  container.querySelector('#btnHeroInitGuide')?.addEventListener('click', () => {
   openOnboardingModal(this.app, refreshAll);
  });
  container.querySelector('#btnTopEduIdentity')?.addEventListener('click', () => {
   openOnboardingModal(this.app, refreshAll);
  });

  // 自适应起步卡片：点击直接按该学段推荐的切入模式开课
  container.querySelectorAll('[data-adaptive-starter]').forEach((btn) => {
   btn.onclick = async (e) => {
    const mode = btn.dataset.spMode || 'tutor';
    const title = btn.dataset.spTitle || '起步学习';
    const prompt = btn.dataset.spPrompt || `请带我学习${title}`;
    await this.chat.createNewSession(mode, prompt, title, getOriginFromEvent(e));
   };
  });

  // 一键习惯校准芯片：点击立即写入偏好、策略老虎机并刷新今日页
  container.querySelectorAll('[data-cal-chip]').forEach((btn) => {
   btn.onclick = async () => {
    const kind = btn.dataset.calChip;
    if (!kind) return;
    btn.disabled = true;
    try {
     const res = await api.post('/api/learn/adapt/calibrate', { feedback_kind: kind, use_ai: false });
     toast(res.summary || '已校准讲解习惯，下轮对话立即生效', '✓');
     await refreshAll();
    } catch (err) {
     btn.disabled = false;
     toast(err.message || '校准失败', '△');
    }
   };
  });

  // AI 自适应校准弹窗
  container.querySelector('#btnDailyAiCalibrate')?.addEventListener('click', () => {
   this._openAiCalibrationModal(this.data?.adaptive || {}, refreshAll);
  });

  container.querySelector('#btnDailyMobileSb')?.addEventListener('click', () => {
   document.getElementById('sidebar')?.classList.toggle('mobile-open');
  });
  container.querySelector('#btnDailyExpandSb')?.addEventListener('click', () => {
   document.getElementById('shell')?.classList.toggle('collapsed');
  });

  container.querySelector('#btnDailyConflicts')?.addEventListener('click', () => {
   this.app.switchView('studio', 'sync', null, { fast: true });
  });

  container.querySelector('#btnHomeRotateRecs')?.addEventListener('click', () => {
   const prevOff = this.chat.starterOffset || 0;
   const recsCnt = (this.data?.concepts || []).filter((c) => c.kind !== 'idea' && c.status !== 'mastered').length + (this.data?.recs || []).length;
   if (recsCnt <= 4) {
    toast('当前候选专题均已展示，添加更多目标或题库后可切换更多方向', '◎');
    return;
   }
   this.chat.starterOffset = prevOff + 4;
   this.renderInto(container);
  });

  container.querySelectorAll('[data-claim-rec-id]').forEach((btn) => {
   btn.onclick = async (e) => {
    const recId = btn.dataset.claimRecId;
    const title = btn.dataset.claimRecTitle || '今日推荐';
    const mode = btn.dataset.claimRecMode || 'tutor';
    const conceptId = btn.dataset.claimRecConcept || '';
    const prompt = btn.dataset.claimRecPrompt || `请带我系统学习一下${title}`;
    saveTodayClaim(recId, { status: 'opened', title });
    await this.chat.createNewSession(mode, prompt, title, getOriginFromEvent(e), { topic: title });
   };
  });

  container.querySelector('#btnHeroReviewFirst')?.addEventListener('click', async (e) => {
   const btn = e.currentTarget;
   const recId = btn.dataset.recId;
   const title = btn.dataset.recTitle || '今日复习';
   const mode = btn.dataset.recMode || 'tutor';
   const prompt = btn.dataset.recPrompt || `先帮我复习巩固一下${title}`;
   saveTodayClaim(recId, { status: 'opened', title });
   await this.chat.createNewSession(mode, prompt, `复习 · ${title}`, getOriginFromEvent(e), { topic: title });
  });

  container.querySelectorAll('[data-tq-note-rev]').forEach((b) => {
   b.onclick = async (e) => {
    e.stopPropagation();
    const path = b.dataset.tqNoteRev;
    const isMastered = b.dataset.mastered === '1';
    const days = b.dataset.days ? Number(b.dataset.days) : null;
    try {
     await api.post('/api/notes/review', isMastered ? { path, mastery_state: 'mastered' } : { path, days });
     toast(isMastered ? '笔记已标记为已掌握' : `已安排 ${days} 天后再次复习该笔记`, '✓');
     await refreshAll();
    } catch (err) {
     toast(err.message || '离线模式暂存失败', '△');
    }
   };
  });

  container.querySelectorAll('.tq-row[data-tq-open], .tq-preview-chip[data-tq-open]').forEach((row) => {
   row.onclick = async () => {
    const kind = row.dataset.tqKind;
    const ref = row.dataset.tqRef;
    const title = row.dataset.tqTitle;
    saveTodayClaim(row.dataset.tqOpen, { status: 'opened', title });
    if (kind === 'note' && ref) {
     this.app.openNoteByPath(ref);
    } else if (kind === 'node') {
     this.chat.createNewSession('tutor', `帮我巩固薄弱知识点：${title}，从前置基础切入，再出一道小题考考我。`, `巩固 · ${title}`, null, { topic: title });
    } else if (kind === 'wrong') {
     this.app.learn.tab = 'wrong';
     await this.app.switchView('learn');
    } else if (kind === 'card') {
     this.app.learn.tab = 'overview';
     await this.app.switchView('learn');
    }
   };
  });

  container.querySelector('#btnSprintCfg')?.addEventListener('click', () => {
   const cfg = this.data?.todayQueue?.sprint_config || { exam_date: '', daily_minutes: 60, buffer_days: 3, rollover_hour: 0 };
   openModal({
    title: '考前冲刺与每日换日设置',
    width: 460,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div>
       <div class="tiny" style="margin-bottom:4px">目标考试 / 验收日期（选填）</div>
       <input class="input" type="date" id="spExamDate" value="${esc(cfg.exam_date || '')}">
      </div>
      <div class="grid-2" style="gap:10px">
       <div>
        <div class="tiny" style="margin-bottom:4px">每日学习分钟数（1–720）</div>
        <input class="input" type="number" id="spDailyMin" min="1" max="720" step="1" value="${Number(cfg.daily_minutes || 60)}">
       </div>
       <div>
        <div class="tiny" style="margin-bottom:4px">考前缓冲期天数（自动暂停新卡）</div>
        <input class="input" type="number" id="spBufferDays" min="0" max="14" step="1" value="${Number(cfg.buffer_days ?? 3)}">
       </div>
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">每日切日时间（默认 00:00，支持 0–12 点按作息自定义）</div>
       <select class="input" id="spRolloverHr">
        ${Array.from({ length: 13 }, (_, h) => `<option value="${h}" ${Number(cfg.rollover_hour ?? 0) === h ? 'selected' : ''}>${h === 0 ? '00:00（午夜零点）' : `凌晨 ${String(h).padStart(2, '0')}:00 换日`}</option>`).join('')}
       </select>
      </div>
     </div>`,
    footHTML: `<button type="button" class="btn primary" id="btnSaveSprintCfg">保存并刷新队列</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnSaveSprintCfg').onclick = async () => {
      const dm = Number(mRoot.querySelector('#spDailyMin')?.value);
      const bd = Number(mRoot.querySelector('#spBufferDays')?.value);
      const rh = Number(mRoot.querySelector('#spRolloverHr')?.value ?? 0);
      if (!Number.isInteger(dm) || dm < 1 || dm > 720) {
       toast('每日学习时长需为 1–720 之间的整数分钟', '△');
       return;
      }
      if (!Number.isInteger(bd) || bd < 0 || bd > 14) {
       toast('考前缓冲期天数需在 0–14 之间', '△');
       return;
      }
      if (!Number.isInteger(rh) || rh < 0 || rh > 12) {
       toast('切日时间需在 0–12 点之间', '△');
       return;
      }
      const nextCfg = {
       exam_date: mRoot.querySelector('#spExamDate')?.value || '',
       daily_minutes: dm,
       buffer_days: bd,
       rollover_hour: rh,
      };
      try {
       await api.put('/api/learn/sprint-config', nextCfg);
       try {
        localStorage.setItem('kw_sprint_cfg_v1', JSON.stringify(nextCfg));
       } catch {}
       close();
       toast('冲刺与换日参数已保存', '✓');
       await refreshAll();
      } catch (err) {
       toast(err?.message || '保存失败，请检查参数范围', '△');
      }
     };
    },
   });
  });

  container.querySelector('#btnServerCfg')?.addEventListener('click', () => {
   openServerConfigModal(async () => {
    await this.chat.refreshMeta().catch(() => {});
    await this.chat.refreshSessions().catch(() => {});
    await refreshAll();
   });
  });

  const emptyWel = container.querySelector('.daily-empty-welcome');
  if (emptyWel) mountEmptyStarfield(emptyWel);

  // 顶部提示条平滑高度长出（240ms --ease-out，下方卡片位移跟随不跳）
  const bannerWrap = container.querySelector('#dailyBannerWrap');
  if (bannerWrap && !bannerWrap.classList.contains('is-open')) {
   this._bannerShownOnce = true;
   requestAnimationFrame(() => bannerWrap.classList.add('is-open'));
  }

  // 首页目标进度细环：首次加载时顺时针填满一次（600ms），减少动态效果下直接落位
  const ringArc = container.querySelector('#dailyGoalRingArc');
  if (ringArc && !this._ringAnimated) {
   this._ringAnimated = true;
   const targetOffset = ringArc.dataset.targetOffset;
   const reduced =
    Number(document.documentElement.dataset.motion ?? 2) === 0 ||
    window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
   if (reduced) {
    ringArc.style.transition = 'none';
    ringArc.setAttribute('stroke-dashoffset', targetOffset);
   } else {
    requestAnimationFrame(() => {
     requestAnimationFrame(() => ringArc.setAttribute('stroke-dashoffset', targetOffset));
    });
   }
  }

  container.querySelector('#btnDismissOfflineBanner')?.addEventListener('click', () => {
   sessionStorage.setItem('kw_hide_daily_offline', '1');
   const wrap = container.querySelector('#dailyBannerWrap');
   if (wrap) {
    wrap.classList.remove('is-open');
    setTimeout(() => wrap.remove(), 250);
   } else {
    container.querySelector('#dailyOfflineBanner')?.remove();
   }
  });

  container.querySelector('#btnOfflineDirectModel')?.addEventListener('click', () => {
   this.app.switchView('studio', 'models');
  });

  container.querySelector('#btnOfflineQuickDiscover')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   const statusEl = container.querySelector('#dailyOfflineStatusTxt');
   btn.disabled = true;
   btn.textContent = '正在找…';
   try {
    const res = await autoDiscoverAndSyncLan({
     onProgress: (txt) => {
      if (statusEl) statusEl.textContent = txt;
     },
    });
    toast(`连上电脑 ${res.serverName || '知络电脑'} 了，学习资料已同步到手机`, '✓', 3500);
    await refreshAll();
   } catch (e) {
    toast(e.message || '没找到同一 Wi-Fi 下的电脑', '△', 4200);
    if (statusEl) statusEl.textContent = '没找到同一 Wi-Fi 下的电脑，可以直接点去配模型在手机上聊';
    btn.disabled = false;
    btn.textContent = '连电脑';
   }
  });

  container.querySelector('#btnOfflineCfg')?.addEventListener('click', () => {
   this.app.switchView('studio', 'sync');
  });

  container.querySelector('#btnSwitchToChat')?.addEventListener('click', (e) => {
   this.chat.setHomeMode('chat', e);
  });

  container.querySelector('#btnHeroModelHint')?.addEventListener('click', () => {
   this.app.switchView('studio', 'models');
  });

  container.querySelector('#btnHeroContinueTopic')?.addEventListener('click', async (e) => {
   const sid = e.currentTarget.dataset.sid;
   if (sid) await this.chat.selectSession(sid, getOriginFromEvent(e));
  });

  container.querySelector('#btnHeroStartTutor')?.addEventListener('click', (e) => {
   const btn = e.currentTarget;
   const cname = btn.dataset.concept || '当前主题';
   const cid = btn.dataset.conceptId || '';
   const recId = btn.dataset.recId || '';
   if (recId) saveTodayClaim(recId, { status: 'opened', title: cname });
   document.getElementById('sidebar')?.classList.remove('mobile-open');
   this.chat.createNewSession(
    'tutor',
    `讲讲${cname}，从我已经掌握的前置概念出发，带我循序渐进理解。`,
    `学习 · ${cname}`,
    getOriginFromEvent(e),
    { topic: cname }
   );
  });

  container.querySelector('#btnHeroResumeSess')?.addEventListener('click', async (e) => {
   const sid = e.currentTarget.dataset.sid;
   const origin = getOriginFromEvent(e);
   await this.chat.selectSession(sid, origin);
  });

  const quickInp = container.querySelector('#dailyQuickInput');
  const sendQuick = (ev) => {
   const q = (quickInp?.value || '').trim();
   if (!q) {
    this.chat.setHomeMode('chat', ev);
    return;
   }
   quickInp.value = '';
   this.chat.createNewSession('chat', q, '', getOriginFromEvent(ev));
  };
  container.querySelector('#btnDailyQuickSend')?.addEventListener('click', sendQuick);
  quickInp?.addEventListener('keydown', (e) => {
   if (e.key === 'Enter') {
    e.preventDefault();
    sendQuick(e);
   }
  });

  container.querySelector('#btnDailyPinMainline')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   const nextPin = !Boolean(this.data?.plan?.pinned);
   btn.disabled = true;
   try {
    const res = await api.post('/api/learn/plan/pin', { pinned: nextPin });
    if (res?.plan) this.data.plan = res.plan;
    else if (this.data?.plan) this.data.plan.pinned = nextPin;
    this.renderInto(container);
    toast(
     nextPin
      ? '已锁定今日主线：跨科探索仅记录学习时长与概念事件，不再改写剩余计划块'
      : '已解除主线锁定：后续跨科新主题将实时切换今日主线',
     '✓',
     3600
    );
   } catch (e) {
    btn.disabled = false;
    toast(e.message || '切换主线锁定失败', '✕');
   }
  });

  container.querySelector('#btnDailyAiPlan')?.addEventListener('click', async () => {
   toast('AI 正在结合你的多任务目标与题库重新编排今日计划…', '✓');
   try {
    const res = await api.post('/api/learn/ai-arrange', { kind: 'plan' });
    this.data.plan = res.plan;
    this.renderInto(container);
    toast('今日计划已由 AI 重新编排完成', '✓');
   } catch (e) {
    toast(e.message || '编排失败', '✕');
   }
  });

  container.querySelector('#btnAiDiagnoseGaps')?.addEventListener('click', async () => {
   toast('AI 正在梳理前置短板并补充学习路径节点…', '✓');
   try {
    const res = await api.post('/api/learn/ai-arrange', { kind: 'gaps' });
    await refreshAll();
    toast(res.advice || '已更新补短板学习路径', '✓', 4200);
   } catch (e) {
    toast(e.message || '梳理路径失败', '✕');
   }
  });

  // 切换不同在学知识点的专属学习路径（带单调 _pathSwitchSeq 防并发乱序）
  container.querySelectorAll('[data-select-path]').forEach((btn) => {
   btn.addEventListener('click', async (ev) => {
    ev.stopPropagation();
    const cid = btn.dataset.selectPath;
    if (!cid || this.offline) return;
    const seq = (this._pathSwitchSeq = (this._pathSwitchSeq || 0) + 1);
    this._selectedPathId = cid;
    try {
     const detail = await api.get(`/api/learn/learning-paths/${encodeURIComponent(cid)}`);
     if (seq !== this._pathSwitchSeq || !container.isConnected) return;
     if (this.data) {
      this.data.learningPaths = {
       ...(this.data.learningPaths || { tracks: [] }),
       active_id: cid,
       active_path: detail,
      };
      this.data.pathConcepts = detail?.nodes || [];
      if (detail?.diagnostics) this.data.prereqDiag = detail.diagnostics;
     }
     this.renderInto(container);
    } catch (e) {
     toast(e?.message || '切换学习路径失败', '✕');
    }
   });
  });

  // 展开/收起更多在学路径标签
  container.querySelector('#btnToggleAllPathTracks')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   this._showAllPathTracks = !this._showAllPathTracks;
   this.renderInto(container);
  });

  // 按当前在学知识点或具体聊天内容定制原子学习路径（或拆细宽泛章节节点）
  const openCustomize = (conceptId, topicName, mode = 'auto', sessionId = '') => {
   this._openCustomizePathModal({ conceptId, topicName, mode, sessionId, onSaved: refreshAll });
  };
  container.querySelector('#btnDecomposeCurPath')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   const ap = this.data?.learningPaths?.active_path;
   openCustomize(ap?.anchor?.id || '', ap?.anchor?.full_name || ap?.anchor?.name || '', 'decompose');
  });
  container.querySelector('#btnCustomizeFromChat')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   const lp = this.data?.learningPaths || {};
   const activeTr = (lp.tracks || []).find((tr) => tr.id === lp.active_id);
   const latestSid = activeTr?.session_id || lp.recent_sessions?.[0]?.id || '';
   openCustomize('', '', 'auto', latestSid);
  });
  container.querySelector('#btnCustomizeCurPath')?.addEventListener('click', (ev) => {
   ev.stopPropagation();
   const lp = this.data?.learningPaths || {};
   const ap = lp.active_path;
   const activeTr = (lp.tracks || []).find((tr) => tr.id === lp.active_id);
   openCustomize(ap?.anchor?.id || '', ap?.anchor?.full_name || ap?.anchor?.name || '', 'auto', activeTr?.session_id || '');
  });
  container.querySelectorAll('[data-customize-session]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    openCustomize('', '', 'auto', btn.dataset.customizeSession || '');
   });
  });
  container.querySelectorAll('[data-decompose-anchor]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    openCustomize(btn.dataset.decomposeAnchor || '', btn.dataset.decomposeTopic || '', 'decompose');
   });
  });
  container.querySelectorAll('[data-open-media-lesson]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    const lid = btn.dataset.openMediaLesson;
    if (lid) this.app?.switchView?.('media', lid);
   });
  });
  container.querySelectorAll('[data-customize-anchor]').forEach((btn) => {
   btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    openCustomize(btn.dataset.customizeAnchor || '', btn.dataset.customizeTopic || '');
   });
  });

  // 原版星盘交互与轨道微动引擎：SVG 原生坐标中心 rotate(deg 100 96) + 视差牵引 + 阻尼惯性拨动，尊重「减少动态效果」
  this._stopAstroRaf?.();
  this._stopAstroRaf = null;
  if (this._astroRaf) {
   cancelAnimationFrame(this._astroRaf);
   this._astroRaf = 0;
  }
  const heroCard = container.querySelector('.daily-hero');
  const astroStage = container.querySelector('#dailyAstrolabeStage');
  if (heroCard && astroStage) {
   const dialG = astroStage.querySelector('.kw-astro-layer-dial');
   const eclipG = astroStage.querySelector('.kw-astro-layer-ecliptic');
   const alidG = astroStage.querySelector('.kw-astro-layer-alidade');
   const orbG = astroStage.querySelector('.kw-astro-layer-orbits');
   const starG = astroStage.querySelector('.kw-astro-star');

   let aDial = 0;
   let aEclip = 0;
   let aAlid = 0;
   let boostVel = 0; // deg/s 拨动角速度惯性
   let targetPx = 0;
   let targetPy = 0;
   let curPx = 0;
   let curPy = 0;
   let lastTs = performance.now();

   const reduced = this._isReducedMotionPreferred();
   astroStage.dataset.astroAnimated = reduced ? '0' : '1';

   const onHeroMove = (e) => {
    const r = astroStage.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const nx = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / 140));
    const ny = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / 120));
    targetPx = nx * 4.8;
    targetPy = ny * 4.8;
   };
   const onHeroLeave = () => {
    targetPx = 0;
    targetPy = 0;
   };
   const onAstroClick = (e) => {
    if (e.target.closest('[data-path-concept]')) return;
    boostVel = Math.min(260, boostVel + 125);
   };
   heroCard.addEventListener('pointermove', onHeroMove, { passive: true });
   heroCard.addEventListener('pointerleave', onHeroLeave);
   astroStage.addEventListener('click', onAstroClick);

   if (!reduced) {
    const tickAstro = (now) => {
     if (!astroStage.isConnected) {
      this._astroRaf = 0;
      return;
     }
     const dt = Math.min(0.08, Math.max(0.001, (now - lastTs) * 0.001));
     lastTs = now;

     const chatViewActive = Boolean(document.getElementById('view-chat')?.classList.contains('active'));
     if (!document.hidden && chatViewActive && this.chat?.homeMode === 'daily' && !this._isReducedMotionPreferred()) {
      boostVel *= Math.pow(0.22, dt); // 平滑阻尼衰减
      if (Math.abs(boostVel) < 0.15) boostVel = 0;

      aDial = (aDial + (4.2 + boostVel * 0.35) * dt) % 360;
      aEclip = (aEclip - (6.8 + boostVel * 0.6) * dt) % 360;
      aAlid = (aAlid + (11.2 + boostVel) * dt) % 360;

      curPx += (targetPx - curPx) * Math.min(1, dt * 9);
      curPy += (targetPy - curPy) * Math.min(1, dt * 9);
      const starScale = 1 + 0.07 * Math.sin(now * 0.0016);

      dialG?.setAttribute('transform', `rotate(${aDial.toFixed(2)} 100 96)`);
      eclipG?.setAttribute('transform', `rotate(${aEclip.toFixed(2)} 100 96)`);
      alidG?.setAttribute('transform', `rotate(${aAlid.toFixed(2)} 100 96)`);
      orbG?.setAttribute('transform', `translate(${curPx.toFixed(2)} ${curPy.toFixed(2)})`);
      starG?.setAttribute('transform', `translate(100 96) scale(${starScale.toFixed(3)}) translate(-100 -96)`);
      astroStage.dataset.astroDeg = aDial.toFixed(2);
     }
     this._astroRaf = requestAnimationFrame(tickAstro);
    };
    this._astroRaf = requestAnimationFrame(tickAstro);
   }

   this._stopAstroRaf = () => {
    if (this._astroRaf) {
     cancelAnimationFrame(this._astroRaf);
     this._astroRaf = 0;
    }
    heroCard.removeEventListener('pointermove', onHeroMove);
    heroCard.removeEventListener('pointerleave', onHeroLeave);
    astroStage.removeEventListener('click', onAstroClick);
   };
  }

  // 跨学科观察 · 原版双域谐振波与流光粒子动画 + 多组原地翻页
  this._mountInsightResonanceCard(container, refreshAll);

  const inlineLedgerHost = container.querySelector('#dailyCalLedgerMount');
  container.querySelectorAll('[data-mcal-mount="inline"]').forEach((mountEl) => {
   this._bindMonthCalendarMount(
    mountEl,
    () => this._calMonthOffset || 0,
    (v) => {
     this._calMonthOffset = v;
    },
    inlineLedgerHost
   );
  });

  // 今日计划底部「顺延与稍后查」抽屉 + 今日实学回跳 + 前置体检一键插队
  container.querySelector('#btnTogglePlanDrawer')?.addEventListener('click', () => {
   this._planDrawerOpen = !this._planDrawerOpen;
   this.renderInto(container);
  });
  container.querySelectorAll('[data-explore-sid]').forEach((btn) => {
   btn.onclick = async (e) => {
    const sid = btn.dataset.exploreSid;
    const topic = btn.dataset.exploreTopic || '';
    if (sid) await this.chat.selectSession(sid, getOriginFromEvent(e));
    else if (topic) this.chat.createNewSession('tutor', `继续学习：${topic}`, `学习 · ${topic}`, getOriginFromEvent(e), { topic });
   };
  });
  container.querySelectorAll('[data-drawer-promote]').forEach((btn) => {
   btn.onclick = async () => {
    const target = btn.dataset.drawerPromote;
    if (!target) return;
    try {
     const res = await api.post('/api/learn/plan/adjust', { action: 'promote_drawer', target });
     if (res?.plan) this.data.plan = res.plan;
     toast(res?.summary || '已提上今日计划首位', '✓');
     await refreshAll();
    } catch (err) {
     toast(err.message || '提上今日计划失败', '△');
    }
   };
  });
  container.querySelectorAll('[data-drawer-dismiss]').forEach((btn) => {
   btn.onclick = async () => {
    const target = btn.dataset.drawerDismiss;
    if (!target) return;
    try {
     await api.post('/api/learn/plan/adjust', { action: 'dismiss_rollover', target });
     await refreshAll();
    } catch (err) {
     toast(err.message || '清除失败', '△');
    }
   };
  });
  container.querySelectorAll('[data-drawer-park-done]').forEach((btn) => {
   btn.onclick = async () => {
    const pid = btn.dataset.drawerParkDone;
    if (!pid) return;
    try {
     await api.put(`/api/learn/parking/${encodeURIComponent(pid)}/done`, {});
     await refreshAll();
    } catch (err) {
     toast(err.message || '操作失败', '△');
    }
   };
  });
  container.querySelectorAll('[data-insert-prereq]').forEach((btn) => {
   btn.onclick = async (e) => {
    e.stopPropagation();
    const concept = btn.dataset.insertPrereq;
    const anchorName = btn.dataset.insertAnchor || '';
    if (!concept) return;
    try {
     const res = await api.post('/api/learn/plan/insert-prereq', { concept, anchor_name: anchorName });
     if (res?.plan) this.data.plan = res.plan;
     toast('已将该前置概念插入今日计划首位', '✓');
     this.renderInto(container);
    } catch (err) {
     toast(err.message || '插入今日计划失败', '△');
    }
   };
  });
  container.querySelector('#dailyWeeklyReportCard')?.addEventListener('click', (e) => {
   if (e.target.closest('button')) return;
   this.openCardDetailModal('report', container, refreshAll, e.currentTarget);
  });
  container.querySelectorAll('[data-expand-card]').forEach((el) => {
   el.addEventListener('click', (e) => {
    e.stopPropagation();
    this.openCardDetailModal(el.dataset.expandCard, container, refreshAll, el.closest('.card'));
   });
  });

  container.querySelectorAll('[data-daily-plan-idx]').forEach((cb) => {
   cb.onchange = async () => {
    const idx = Number(cb.dataset.dailyPlanIdx);
    const checked = cb.checked;
    const blocks = this.data?.plan?.blocks || [];
    if (blocks[idx]) blocks[idx].done = checked;
    const doneCnt = blocks.filter((b) => b.done).length;
    const totalCnt = blocks.length;
    const ratio = totalCnt ? doneCnt / totalCnt : 0;
    if (this.data?.plan) {
     this.data.plan.progress = { done: doneCnt, total: totalCnt, ratio };
    }
    // 原地更新行状态、Status Mark、首页进度细环与手机功能球进度环，让 Spring Check 200ms 动画完整播完
    const row = cb.closest('.daily-plan-row');
    row?.classList.toggle('done', checked);
    const smHost = row?.querySelector('[data-plan-sm]');
    if (smHost) smHost.innerHTML = renderStatusMark(checked ? 'done' : 'pending', checked ? '已完成' : '待开始');
    const arc = container.querySelector('#dailyGoalRingArc');
    const pctEl = container.querySelector('#dailyGoalRingPct');
    const paceEl = container.querySelector('#dailyGoalPace');
    const ringLen = 175.9;
    if (arc) arc.setAttribute('stroke-dashoffset', (ringLen * (1 - Math.min(1, Math.max(0, ratio)))).toFixed(1));
    if (pctEl) pctEl.textContent = `${Math.round(ratio * 100)}%`;
    if (paceEl && totalCnt) {
     const pLbl = ratio >= 0.7 ? { text: '今日进度领先', color: 'var(--ok)' } : ratio > 0 ? { text: '进行中', color: 'var(--ok)' } : { text: '今日待启动', color: 'var(--ink-3)' };
     paceEl.innerHTML = `${doneCnt}/${totalCnt} · <span style="color:${pLbl.color}">${pLbl.text}</span>`;
    }
    try {
     window.__kwPlanProgress = this.data?.plan?.progress || null;
     window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail: this.data?.plan?.progress || null }));
    } catch {}
    if (isMobileUnconfigured()) {
     const localPlan = await recordLocalPlanCompletionForSync(idx, checked).catch(() => null);
     if (localPlan && Array.isArray(localPlan.blocks)) this.data.plan = localPlan;
    } else {
     try {
      const updated = await api.post('/api/learn/plan/complete', { index: idx, done: checked });
      if (updated && Array.isArray(updated.blocks)) this.data.plan = updated;
     } catch {
      const localPlan = await recordLocalPlanCompletionForSync(idx, checked).catch(() => null);
      if (localPlan && Array.isArray(localPlan.blocks)) this.data.plan = localPlan;
     }
    }
   };
  });

  container.querySelectorAll('[data-plan-go]').forEach((btn) => {
   btn.onclick = async (e) => {
    const kind = btn.dataset.kind;
    const title = btn.dataset.title || '';
    const origin = getOriginFromEvent(e);
    if (kind === 'prereq') {
     const concept = title.replace(/^前置补漏[：:\s]*/, '').trim() || '前置概念';
     this.chat.createNewSession('tutor', `帮我用 5–10 分钟快速补齐前置基础「${concept}」，讲清核心定义和最易错条件，再出一道小题确认我过关。`, `补短板 · ${concept}`, origin, { topic: concept, reuseExisting: true });
    } else if (kind === 'new') {
     const concept = title.replace(/^(?:学习新概念：|起步导学：)/, '').trim() || '当前概念';
     this.chat.createNewSession('tutor', `讲讲${concept}，从我已经掌握的前置概念出发。`, `学习 · ${concept}`, origin, { topic: concept, reuseExisting: true });
    } else if (kind === 'review') {
     if (this.data?.cards?.length && !this._insightsOpen) {
      this._insightsOpen = true;
      this.renderInto(container);
     }
     const flashEl = container.querySelector('#dailyFlashCard');
     if (this.data?.cards?.length && flashEl) {
      flashEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      flashEl.animate([{ borderColor: 'var(--accent)' }, { borderColor: 'var(--line)' }], { duration: 900 });
     } else {
      this.app.learn.tab = 'overview';
      this.app.switchView('learn', null, origin);
     }
    } else if (kind === 'wrong') {
     this.app.learn.tab = 'wrong';
     this.app.switchView('learn', null, origin);
    } else {
     this.app.learn.tab = 'practice';
     await this.app.switchView('learn', null, origin);
     if (this.app.learn.data?.sets?.[0]) {
      this.app.learn.loadSetQuestions(this.app.learn.data.sets[0].id);
     }
    }
   };
  });

  const flashInner = container.querySelector('#dailyFlashInner');
  container.querySelector('#dailyFlashStage')?.addEventListener('click', () => {
   flashInner?.classList.toggle('flipped');
   flashInner?.classList.remove('flipping');
   void flashInner?.offsetWidth;
   flashInner?.classList.add('flipping');
  });

  const rateBtns = Array.from(container.querySelectorAll('[data-daily-rate]'));
  rateBtns.forEach((btn) => {
   btn.onclick = async () => {
    const card = this.data?.cards?.[this.cardIdx];
    if (!card) return;
    const rating = Number(btn.dataset.dailyRate);
    rateBtns.forEach((b) => { b.disabled = true; });
    try {
     let r;
     if (isMobileUnconfigured()) {
      r = await recordLocalCardReviewForSync(card.id, rating);
     } else {
      try {
       r = await api.post(`/api/learn/cards/${card.id}/review`, { rating });
      } catch (revErr) {
       if (revErr?.isOffline) r = await recordLocalCardReviewForSync(card.id, rating);
       else throw revErr;
      }
     }
     if (rating === 1 && Array.isArray(this.data?.cards)) {
      // 选「没想起来 (1)」时把该卡排回本轮队尾稍后重现，强化短期巩固
      this.data.cards.push({ ...card, _requeued: true });
      toast('已排入本轮尾部稍后重现这张卡片', '↻');
     } else {
      toast(r?.offline_queued ? '复习进度已暂存本机，下次同步自动更新到电脑' : `复习进度已更新 · 下次复习 ${(r?.due || '').slice(0, 10)}`, '✓');
     }
     if (r?.plan && Array.isArray(r.plan.blocks)) {
      this.data.plan = r.plan;
     } else if (this.data?.plan) {
      const nextRev = Number(r?.today_reviews ?? (Number(this.data.plan.today_reviews || 0) + 1));
      this.data.plan.today_reviews = nextRev;
      if (this.data.plan.progress) {
       this.data.plan.progress.today_reviews = nextRev;
       if (this.data.plan.progress.status === 'pending') this.data.plan.progress.status = 'in_progress';
      }
     }
     if (this.data?.report) {
      this.data.report.reviews = Number(this.data.report.reviews || 0) + 1;
      const nowD = new Date();
      const localFallback = `${nowD.getFullYear()}-${String(nowD.getMonth() + 1).padStart(2, '0')}-${String(nowD.getDate()).padStart(2, '0')}`;
      const todayKey = this.data?.plan?.date || this.data?.report?.until || localFallback;
      const rowToday = (this.data.report.daily || []).find((row) => row?.date === todayKey);
      if (rowToday) rowToday.reviews = Number(rowToday.reviews || 0) + 1;
     }
     try {
      window.__kwPlanProgress = this.data?.plan?.progress || null;
      window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail: this.data?.plan?.progress || null }));
     } catch {}
     this.cardIdx++;
     this.renderInto(container);
    } catch (e) {
     rateBtns.forEach((b) => { b.disabled = false; });
     toast(e.message || '提交评分失败', '✕');
    }
   };
  });

  container.querySelector('#btnDailyToWrong')?.addEventListener('click', (e) => {
   this.app.learn.tab = 'wrong';
   this.app.switchView('learn', null, getOriginFromEvent(e));
  });
  container.querySelectorAll('[data-wrong-tutor]').forEach((btn) => {
   btn.onclick = async (e) => {
    const stem = btn.dataset.stem || '这道错题';
    this.chat.createNewSession('tutor', `请带我一步步分析并攻克这道错题：${stem}`, '错题带练', getOriginFromEvent(e));
   };
  });

  container.querySelector('#btnDailyToGraph')?.addEventListener('click', (e) => {
   this.app.switchView('graph', null, getOriginFromEvent(e));
  });
  container.querySelector('#btnHeroOpenGraph')?.addEventListener('click', (e) => {
   this.app.switchView('graph', null, getOriginFromEvent(e));
  });
  container.querySelectorAll('[data-path-concept], [data-gap-tutor]').forEach((el) => {
   const trigger = (e) => {
    const isGap = Boolean(el.dataset.gapTutor);
    const cname = el.dataset.pathConcept || el.dataset.gapTutor;
    if (!cname) return;
    const prefix = isGap ? '补短板' : '学习';
    const prompt = isGap ? `讲讲${cname}，帮我补齐前置短板。` : `讲讲${cname}，从我已经掌握的前置概念出发，带我循序渐进理解。`;
    this.chat.createNewSession('tutor', prompt, `${prefix} · ${cname}`, getOriginFromEvent(e), { topic: cname, reuseExisting: true });
   };
   el.onclick = trigger;
   el.onkeydown = (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
     e.preventDefault();
     trigger(e);
    }
   };
  });
 }

 async _triggerAiGenFlashCards(refreshAll, { onBeforeClose = null } = {}) {
  const res = await api.post('/api/learn/ai-arrange', { kind: 'review' });
  onBeforeClose?.();
  await refreshAll();
  const stagedCnt = Number(res?.drafts_created ?? 0);
  if (res?.staged || stagedCnt > 0) {
   toast(`已生成 ${stagedCnt} 张复习卡草稿，已暂存至草稿箱待审阅`, '✓', 4200);
  } else {
   toast(`AI 已为你生成 ${Number(res?.created_cards || 0)} 张复习记忆卡`, '✓');
  }
  return res;
 }

 openCardDetailModal(kind, container, refreshAll, originEl = null) {
  const d = this.data || {};
  const { plan = {}, cards = [], wrong = [], recs = [], goals = [], report = {}, concepts = [], pathConcepts = [] } = d;
  const tutorTitle = this.app.tutorName || 'AI 导师';
  const openModalFlip = (opts) => openModal({ ...opts, originEl });

  if (kind === 'report') {
   const modalDaily = this._normalizeReportDaily(report);
   const modalReportMinutes = (() => {
    const sumDaily = modalDaily.reduce((acc, r) => acc + Number(r.minutes || 0), 0);
    if (sumDaily > 0) return sumDaily;
    const m = Number(report.minutes || 0);
    if (m > 0) return m;
    const att = Number(report.attempts || 0);
    const rev = Number(report.reviews || 0);
    return att > 0 || rev > 0 ? Math.max(1, Math.ceil(att * 2 + rev * 1.5)) : 0;
   })();
   const dailyRows = modalDaily
    .map(
     (row) => `<div class="report-day-tr">
      <span class="mono">${esc((row.date || '').slice(5) || row.date || '')}</span>
      <span><b>${row.minutes}</b> 分钟</span>
      <span><b>${row.attempts}</b> 题</span>
      <span><b>${row.reviews}</b> 次复习</span>
     </div>`
    )
    .join('');

   const renderReportAiItems = (items, fallbackText = '') => {
    if (Array.isArray(items) && items.length) {
     return `<div class="report-step-list">
      ${items
       .map(
        (it, idx) => `<div class="report-step-card">
         <span class="report-step-num">0${idx + 1}</span>
         <div style="min-width:0">
          <b>${esc(stripThinkingText(it.title || `建议 ${idx + 1}`))}</b>
          <div class="muted" style="font-size:13px;margin-top:2px;line-height:1.65">${esc(stripThinkingText(it.content || ''))}</div>
         </div>
        </div>`
       )
       .join('')}
     </div>`;
    }
    const cleaned = stripThinkingText(fallbackText);
    if (!cleaned) {
     return `<div class="tiny" style="line-height:1.7">点击右上角 生成有序点评 ，系统将结合你的做题准确率、错题与多任务目标生成分步下周建议。</div>`;
    }
    const lines = cleaned.split(/\n+/).map((x) => x.trim()).filter(Boolean);
    return `<div class="report-step-list">
     ${lines
      .map(
       (ln, idx) => `<div class="report-step-card">
        <span class="report-step-num">0${idx + 1}</span>
        <div style="min-width:0;font-size:13px;line-height:1.65">${esc(ln.replace(/^\d+[\.、．]\s*/, ''))}</div>
       </div>`
      )
      .join('')}
    </div>`;
   };

   const focusConcepts = (concepts || [])
    .filter((c) => c && c.kind !== 'idea' && c.status !== 'mastered' && c.name)
    .slice(0, 2)
    .map((c) => c.name);
   const focusSuffix = focusConcepts.length ? `（优先巩固：${focusConcepts.join('、')}）` : '';
   const activeDaysCnt = modalDaily.filter((r) => r.minutes > 0).length;
   const sanitizedSuggestions = (report.suggestions || [])
    .map((s) => stripThinkingText(s))
    .filter(Boolean)
    .map((s) => {
     if (/正确率很高.*适当提高题目难度/.test(s)) {
      const att = Number(report.attempts || 0);
      const rev = Number(report.reviews || 0);
      const accTxt = report.accuracy !== null && report.accuracy !== undefined ? `${Math.round(report.accuracy * 100)}%` : '—';
      return att < 5
       ? `近 7 天完成 ${att} 道练习（正确率 ${accTxt}、活跃 ${activeDaysCnt} 天），样本偏少，建议围绕同一知识点再做 3~5 道变式题验证掌握程度${focusSuffix}。`
       : `近 7 天完成 ${att} 道练习（正确率 ${accTxt}）、复习 ${rev} 次（累计 ${modalReportMinutes} 分钟，活跃 ${activeDaysCnt} 天），当前题型稳健；建议做综合应用题或费曼复述检验${focusSuffix}。`;
     }
     return s;
    });
   const defaultItems = sanitizedSuggestions.length
    ? sanitizedSuggestions.slice(0, 3).map((s, idx) => ({
      title: idx === 0 ? '本周学情观察' : idx === 1 ? '下周节奏建议' : '重点巩固动作',
      content: s,
     }))
    : [];

   openModalFlip({
    title: `本周学习详细报告（${report.since || '近 7 天'} ~ ${report.until || '今日'}）`,
    width: 780,
    bodyHTML: `
     <div style="display:grid;gap:10px">
      <div class="report-stat-grid">
       <div class="card" style="padding:9px 12px"><div class="tiny">累计学习时长</div><div style="font-size:18px;font-weight:700;margin-top:2px">${modalReportMinutes} <span style="font-size:12px;font-weight:400">分钟</span></div></div>
       <div class="card" style="padding:9px 12px"><div class="tiny">练习与正确率</div><div style="font-size:18px;font-weight:700;margin-top:2px">${report.attempts || 0} 题 <span style="font-size:12px;color:var(--ok)">${report.accuracy !== null && report.accuracy !== undefined ? `${Math.round(report.accuracy * 100)}%` : ''}</span></div></div>
       <div class="card" style="padding:9px 12px"><div class="tiny">记忆卡复习</div><div style="font-size:18px;font-weight:700;margin-top:2px">${report.reviews || 0} <span style="font-size:12px;font-weight:400">次</span></div></div>
       <div class="card" style="padding:9px 12px"><div class="tiny">错题攻克进度</div><div style="font-size:15.5px;font-weight:700;margin-top:4px;white-space:nowrap">待清 ${report.wrong?.active || 0} / 已掌握 ${report.wrong?.graduated || 0}</div></div>
      </div>

      <div class="card" style="padding:11px 14px">
       <b style="display:block;margin-bottom:8px;font-size:13.5px">学习月历与近 7 天投入分布</b>
       <div class="report-cal-trend-grid">
        <div>
         <div class="kw-mcal-mount is-modal-cal" data-mcal-mount="modal">
          ${this._renderMonthCalendar(this._calMonthOffset || 0, new Date(), d.calMonth || null, this._calSelectedDate)}
         </div>
         <div id="modalCalLedgerMount" class="kw-cal-ledger-host">
          ${this._calSelectedDate && this._calDayCache[this._calSelectedDate] ? this._renderDayLedgerHTML(this._calDayCache[this._calSelectedDate]) : ''}
         </div>
        </div>
        <div class="report-bars-and-rows">
         <div class="tiny" style="margin-bottom:4px;font-weight:500;color:var(--ink-2)">近 7 天每日学习量（分钟）</div>
         <div class="report-bars-wrap">${this._renderWeeklyBars(modalDaily) || '<div class="tiny">暂无每日记录</div>'}</div>
         <div class="report-day-table" style="margin-top:8px">${dailyRows || '<div class="tiny" style="padding:8px 10px">暂无每日记录</div>'}</div>
        </div>
       </div>
      </div>

      <div class="card" style="padding:11px 14px">
       <div class="row-between" style="margin-bottom:7px;flex-wrap:wrap;gap:8px">
        <b>${esc(tutorTitle)} · 本周学习点评与下周建议</b>
        <button type="button" class="btn sm primary" id="btnModalAiReport">生成有序点评</button>
       </div>
       <div id="modalAiReportBox">
        ${renderReportAiItems(defaultItems)}
       </div>
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnReportAskTutor">带着周报找 ${esc(tutorTitle)} 规划下周 →</button>
     <button type="button" class="btn primary" id="btnCloseReportModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
      let modalCalOff = this._calMonthOffset || 0;
      this._bindMonthCalendarMount(
       mRoot.querySelector('[data-mcal-mount="modal"]'),
       () => modalCalOff,
       (v) => {
        modalCalOff = v;
        this._calMonthOffset = v;
        container?.querySelectorAll('[data-mcal-mount="inline"]').forEach((el) => {
         el.innerHTML = this._renderMonthCalendar(v, new Date(), null, this._calSelectedDate);
        });
       },
       mRoot.querySelector('#modalCalLedgerMount')
      );
     mRoot.querySelector('#btnCloseReportModal').onclick = close;
     mRoot.querySelector('#btnModalAiReport').onclick = async (ev) => {
      const b = ev.currentTarget;
      const box = mRoot.querySelector('#modalAiReportBox');
      b.disabled = true;
      b.textContent = '生成中…';
      try {
       const res = await api.post('/api/learn/ai-arrange', { kind: 'report' });
       if (box) {
        box.innerHTML = renderReportAiItems(res.ai_items, res.ai_summary || '');
       }
      } catch (err) {
       toast(err.message || '生成失败', '✕');
      } finally {
       b.disabled = false;
       b.textContent = '重新生成点评';
      }
     };
     mRoot.querySelector('#btnReportAskTutor').onclick = () => {
      close();
      this.chat.createNewSession(
       'chat',
       `我本周累计学习了 ${report.minutes || 0} 分钟、做题 ${report.attempts || 0} 道、复习记忆卡 ${report.reviews || 0} 次，目前有 ${report.wrong?.active || 0} 道待清错题。请帮我制定一份轻松可执行的下周多任务学习安排。`,
       '下周学习规划'
      );
     };
    },
   });
   return;
  }

  if (kind === 'plan') {
   const activeModalGoals = (goals || []).filter((g) => g && g.active !== false);
   const modalPlanMins = (plan.blocks || []).length
    ? Number(plan.progress?.minutes_total || plan.total_minutes || 0)
    : Number(plan.total_minutes || 0);
   openModalFlip({
    title: `今日完整任务计划（共 ${modalPlanMins} 分钟）`,
    width: 700,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <div class="tiny">当前活跃任务目标：${activeModalGoals.length ? activeModalGoals.map((g) => esc(g.title)).join('、') : '自由学习模式'}</div>
       <div style="display:flex;gap:6px">
        <button type="button" class="btn sm" id="btnModalManageGoals">管理多任务目标</button>
        <button type="button" class="btn sm primary" id="btnModalAiPlan">AI 重新智能编排</button>
       </div>
      </div>
      <div style="display:grid;gap:8px" id="modalPlanBlocks">
       ${
        (plan.blocks || []).length
         ? (plan.blocks || [])
           .map(
            (b, idx) => `<div class="card" style="padding:12px 14px;display:flex;justify-content:space-between;align-items:center;gap:12px">
             <div>
              <div style="font-weight:600;font-size:14.5px;${b.done ? 'text-decoration:line-through;color:var(--ink-3)' : ''}">${renderInlineMath(b.title)}</div>
              <div class="tiny" style="margin-top:4px;line-height:1.55">${renderInlineMath(b.detail || '')}</div>
             </div>
             <div style="display:flex;align-items:center;gap:8px;flex:none">
              <span class="chip">${b.minutes} 分钟</span>
              <button type="button" class="btn sm primary" data-modal-plan-start="${idx}">立即开始 →</button>
             </div>
            </div>`
           )
           .join('')
         : `<div class="card" style="padding:24px;text-align:center">暂无任务块，点击右上角 AI 重新智能编排 即可生成。</div>`
       }
      </div>
     </div>
    `,
    footHTML: `<button type="button" class="btn primary" id="btnClosePlanModal">关闭</button>`,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnClosePlanModal').onclick = close;
     mRoot.querySelector('#btnModalManageGoals').onclick = () => {
      close();
      openGoalPlannerModal(this.app, refreshAll);
     };
     mRoot.querySelector('#btnModalAiPlan').onclick = async () => {
      await api.post('/api/learn/ai-arrange', { kind: 'plan' });
      close();
      await refreshAll();
      toast('AI 已重新编排今日任务', '✓');
     };
     mRoot.querySelectorAll('[data-modal-plan-start]').forEach((b) => {
      b.onclick = () => {
       const idx = Number(b.dataset.modalPlanStart);
       close();
       container.querySelector(`[data-plan-go="${idx}"]`)?.click();
      };
     });
    },
   });
   return;
  }

  if (kind === 'flash') {
   const uniqueCards = [];
   const seenCardIds = new Set();
   for (const c of cards || []) {
    if (!c) continue;
    const cid = c.id || '';
    if (cid && seenCardIds.has(cid)) continue;
    if (cid) seenCardIds.add(cid);
    uniqueCards.push(c);
   }
   openModalFlip({
    title: `到期复习记忆卡详情（共 ${uniqueCards.length} 张）`,
    width: 720,
    bodyHTML: `
     <div style="display:grid;gap:12px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <span class="tiny">点击任意卡片即可查看背面完整解答，也可让 AI 自动补充新记忆卡或直接抽背</span>
       <div style="display:flex;gap:6px">
        <button type="button" class="btn sm" id="btnModalAiQuiz">让 ${esc(tutorTitle)} 对话抽背</button>
        <button type="button" class="btn sm primary" id="btnModalGenCards">AI 生成新记忆卡</button>
       </div>
      </div>
      <div style="display:grid;gap:10px;max-height:58vh;overflow-y:auto">
       ${
        uniqueCards.length
         ? uniqueCards
           .map(
            (c, i) => `<details class="card" style="padding:12px 14px" ${i === 0 ? 'open' : ''}>
             <summary style="cursor:pointer;font-weight:600;font-size:14px">${i + 1}. ${renderInlineMath(truncateMathSafe(c.front || '', 84))}</summary>
             <div class="prose" style="margin-top:10px;padding-top:10px;border-top:1px solid var(--line);font-size:13.5px">${renderMarkdown(c.back || '')}</div>
            </details>`
           )
           .join('')
         : `<div class="card" style="padding:28px;text-align:center">当前暂无到期卡片，点击右上角 AI 生成新记忆卡 即可围绕当前所学快速制卡。</div>`
       }
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnModalOpenDrafts">去草稿箱审阅 →</button>
     <button type="button" class="btn primary" id="btnCloseFlashModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnCloseFlashModal').onclick = close;
     mRoot.querySelector('#btnModalOpenDrafts').onclick = () => {
      close();
      this.app.learn.tab = 'drafts';
      this.app.switchView('learn', 'drafts');
     };
     mRoot.querySelector('#btnModalGenCards').onclick = async (ev) => {
      const btn = ev.currentTarget;
      btn.disabled = true;
      btn.textContent = '正在生成草稿…';
      try {
       await this._triggerAiGenFlashCards(refreshAll, { onBeforeClose: close });
      } catch (e) {
       btn.disabled = false;
       btn.textContent = 'AI 生成新记忆卡';
       toast(e.message || '生成记忆卡失败', '✕');
      }
     };
     mRoot.querySelector('#btnModalAiQuiz').onclick = () => {
      close();
      this.chat.createNewSession('quiz', '请结合我最近学的知识点，逐题抽背考考我。', 'AI 记忆抽背');
     };
    },
   });
   return;
  }

  if (kind === 'wrong') {
   openModal({
    title: `错题巩固清单（共 ${wrong.length} 道待攻克）`,
    width: 740,
    bodyHTML: `
     <div style="display:grid;gap:10px;max-height:62vh;overflow-y:auto">
      ${
       wrong.length
        ? wrong
          .map(
           (w) => `<div class="card" style="padding:14px">
            <div class="row-between" style="margin-bottom:8px;flex-wrap:wrap;gap:6px">
             <div>
              <span class="chip err">${esc(w.cause || '待归因')}</span>
              <span class="tiny mono" style="margin-left:6px">错 ${w.count || 1} 次 · 连对 ${w.streak || 0}/3 毕业</span>
             </div>
             <button type="button" class="btn sm primary" data-modal-wtutor="${esc(w.question?.stem || w.stem || '')}">让 ${esc(tutorTitle)} 分步带练 →</button>
            </div>
            <div class="prose" style="font-size:14px">${renderMarkdown(w.question?.stem || w.stem || '')}</div>
           </div>`
          )
          .join('')
        : `<div class="card" style="padding:28px;text-align:center">太棒了，当前没有待攻克的错题。可前往 题库与练习 挑战多学科精选题目。</div>`
      }
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnModalGoLearnWrong">前往题库错题集页面 →</button>
     <button type="button" class="btn primary" id="btnCloseWrongModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnCloseWrongModal').onclick = close;
     mRoot.querySelector('#btnModalGoLearnWrong').onclick = () => {
      close();
      this.app.learn.tab = 'wrong';
      this.app.switchView('learn');
     };
     mRoot.querySelectorAll('[data-modal-wtutor]').forEach((b) => {
      b.onclick = () => {
       close();
       this.chat.createNewSession('tutor', `请带我一步步拆解并彻底弄懂这道错题：${b.dataset.modalWtutor}`, '错题分步带练');
      };
     });
    },
   });
   return;
  }

  if (kind === 'path') {
   const gaps = (recs || []).filter((r) => r.kind === 'gap');
   const activePathDetail = d.learningPaths?.active_path || null;
   const nodes = activePathDetail?.nodes?.length ? activePathDetail.nodes : pathConcepts?.length ? pathConcepts : [];
   openModal({
    title: '完整学习路径放大视图（不限长度）',
    width: 820,
    bodyHTML: `
     <div style="display:grid;gap:14px">
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <span class="tiny">共 ${nodes.length} 步 · 点击图中或下方任意知识点即可进入 ${esc(tutorTitle)} 分步讲解</span>
       <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button type="button" class="btn sm" id="btnModalCustomizePath">定制此知识点路径</button>
        <button type="button" class="btn sm primary" id="btnModalAiPath">让 AI 诊断并补齐前置节点</button>
       </div>
      </div>
      <div class="card" style="padding:16px">${this._renderPathSVG(pathConcepts, gaps, concepts, plan, d.prereqDiag, activePathDetail)}</div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(210px, 1fr));gap:10px;max-height:42vh;overflow-y:auto">
       ${
        nodes.length
         ? nodes
           .map(
            (c, idx) => `<div class="card" style="padding:12px;display:flex;flex-direction:column;justify-content:space-between;gap:8px">
             <div>
              <div class="row-between"><b><span class="mono tiny kw-num" style="margin-right:4px">${String(idx + 1).padStart(2, '0')}</span>${renderInlineMath(c.full_name || c.name)}</b><span class="chip kw-num">${Math.round(Number(c.mastery || 0) * 100)}%</span></div>
              <div class="tiny" style="margin-top:4px;line-height:1.5">${renderInlineMath(c.summary || c.reason || c.subject || '核心路径节点')}</div>
             </div>
             <button type="button" class="btn sm" data-modal-node-tutor="${esc(c.full_name || c.name)}">请 ${esc(tutorTitle)} 讲解 →</button>
            </div>`
           )
           .join('')
         : `<div class="tiny">暂无路径节点，点击上方「定制此知识点路径」即可自由生成专属路径。</div>`
       }
      </div>
     </div>
    `,
    footHTML: `
     <button type="button" class="btn" id="btnModalOpenFullGraph">在完整知识树中打开 →</button>
     <button type="button" class="btn primary" id="btnClosePathModal">关闭</button>
    `,
    onMount: (mRoot, close) => {
     mRoot.querySelector('#btnClosePathModal').onclick = close;
     mRoot.querySelector('#btnModalCustomizePath')?.addEventListener('click', () => {
      close();
      this._openCustomizePathModal({
       conceptId: activePathDetail?.anchor?.id || '',
       topicName: activePathDetail?.anchor?.full_name || activePathDetail?.anchor?.name || '',
       onSaved: async () => {
        await this.load(true);
        this.renderInto(container);
       },
      });
     });
     mRoot.querySelector('#btnModalOpenFullGraph').onclick = () => {
      close();
      this.app.switchView('graph');
     };
     mRoot.querySelector('#btnModalAiPath').onclick = () => {
      close();
      container.querySelector('#btnAiDiagnoseGaps')?.click();
     };
     mRoot.querySelectorAll('[data-modal-node-tutor]').forEach((b) => {
      b.onclick = () => {
       close();
       this.chat.createNewSession('tutor', `讲讲${b.dataset.modalNodeTutor}，帮我把前置基础和核心原理串起来。`, `学习 · ${b.dataset.modalNodeTutor}`);
      };
     });
    },
   });
   return;
  }

  // insight: 跨学科关联与稍后待学清单详情
  this._openInsightDetailModal(d, openModalFlip);
 }

 _openCustomizePathModal({ conceptId = '', topicName = '', mode = 'auto', sessionId = '', onSaved = null } = {}) {
  const recentSessions = Array.isArray(this.data?.learningPaths?.recent_sessions)
   ? this.data.learningPaths.recent_sessions
   : [];
  let draftSteps = [];
  let resolvedSubject = '';
  let activeMode = mode === 'decompose' ? 'decompose' : mode === 'prereq' ? 'prereq' : 'auto';
  let activeSessionId = String(sessionId || '');
  let topicAutoFilled = !String(topicName || '').trim();
  let canReplaceCoarse = false;
  let replaceCoarse = true;
  openModal({
   title:
    activeMode === 'decompose'
     ? '拆细为具体原子知识点路径'
     : activeSessionId && !topicName
     ? '按具体聊天内容提炼原子路径'
     : '按在学与聊天内容定制原子路径',
   width: 640,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     ${
      recentSessions.length
       ? `<div style="display:grid;gap:6px">
         <label class="tiny" for="kwCustPathSession">结合具体聊天内容（按你聊到的困惑提炼 3–5 步原子路径，不硬铺整本教材）</label>
         <select class="input" id="kwCustPathSession">
          <option value="">自动关联与主题相关的最近对话与在学笔记</option>
          ${recentSessions
           .map((s) => {
            const qBrief = s.last_question && s.last_question !== s.title ? ` — ${String(s.last_question).slice(0, 26)}` : '';
            return `<option value="${esc(s.id)}" ${s.id === activeSessionId ? 'selected' : ''}>${esc(`${s.title}${qBrief}`)}</option>`;
           })
           .join('')}
         </select>
        </div>`
       : ''
     }
     <div style="display:grid;gap:6px">
      <label class="tiny" for="kwCustPathTopic">聚焦知识点（选定对话时可留空，自动按聊天内容提取）</label>
      <input class="input" id="kwCustPathTopic" value="${esc(topicName)}" placeholder="如：卡诺图画圈化简、建立时间与保持时间、傅里叶级数…">
     </div>
     <div class="row-between" style="flex-wrap:wrap;gap:8px">
      <div class="seg" id="kwCustModeSeg" role="tablist" aria-label="路径生成方式">
       <button type="button" data-cust-mode="prereq" class="${activeMode === 'prereq' ? 'on' : ''}">补前置路径</button>
       <button type="button" data-cust-mode="decompose" class="${activeMode === 'decompose' ? 'on' : ''}">拆细为小知识点</button>
      </div>
      <label class="tiny hidden" id="kwCustReplaceWrap" style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">
       <input type="checkbox" id="kwCustReplaceCoarseChk" checked>
       <span>保存时替换原宽泛章节占位</span>
      </label>
     </div>
     <div style="display:grid;gap:6px">
      <label class="tiny" for="kwCustPathNote">定制偏好（可选，如侧重底层推导、跳过某前置或聚焦某段对话问题）</label>
      <input class="input" id="kwCustPathNote" placeholder="可留空，每个节点保持 15–25 分钟可讲透、可做题检验的具体小知识点粒度">
     </div>
     <div class="row-between">
      <span class="tiny" id="kwCustPathHint">只提炼与当前聊天和在学内容紧耦合的小知识点，可自由改名、排序与增删。</span>
      <button type="button" class="btn sm" id="btnCustPathPreview">生成原子路径预览</button>
     </div>
     <div id="kwCustPathStepsBox" style="display:grid;gap:6px;max-height:36vh;overflow-y:auto"></div>
     <div style="display:flex;gap:6px">
      <input class="input" id="kwCustNewStepInp" placeholder="+ 手动追加一个具体原子知识点名称（如：德摩根定律）" style="flex:1">
      <button type="button" class="btn sm" id="btnCustAddStep">加入步骤</button>
     </div>
    </div>
   `,
   footHTML: `
    <button type="button" class="btn" id="btnCustPathCancel">取消</button>
    <button type="button" class="btn primary" id="btnCustPathSave">确认保存路径</button>
   `,
   onMount: (mRoot, close) => {
    const sessionSel = mRoot.querySelector('#kwCustPathSession');
    const topicInp = mRoot.querySelector('#kwCustPathTopic');
    const noteInp = mRoot.querySelector('#kwCustPathNote');
    const stepsBox = mRoot.querySelector('#kwCustPathStepsBox');
    const newStepInp = mRoot.querySelector('#kwCustNewStepInp');
    const modeSeg = mRoot.querySelector('#kwCustModeSeg');
    const replaceWrap = mRoot.querySelector('#kwCustReplaceWrap');
    const replaceChk = mRoot.querySelector('#kwCustReplaceCoarseChk');
    const hintEl = mRoot.querySelector('#kwCustPathHint');

    topicInp?.addEventListener('input', () => {
     topicAutoFilled = !String(topicInp.value || '').trim();
    });

    const syncModeUi = () => {
     modeSeg?.querySelectorAll('[data-cust-mode]').forEach((b) => {
      b.classList.toggle('on', b.dataset.custMode === (activeMode === 'auto' ? 'prereq' : activeMode));
     });
     if (replaceWrap) replaceWrap.classList.toggle('hidden', !(activeMode === 'decompose' && canReplaceCoarse));
    };

    const renderSteps = () => {
     syncModeUi();
     if (!draftSteps.length) {
      stepsBox.innerHTML = `<div class="tiny" style="padding:10px;border:1px dashed var(--line);border-radius:var(--radius-sm)">点击「生成原子路径预览」或手动追加具体小知识点。</div>`;
      return;
     }
     stepsBox.innerHTML = draftSteps
      .map(
       (s, i) => `<div class="card" style="padding:8px 10px;display:flex;align-items:center;gap:8px">
        <span class="mono tiny kw-num">${String(i + 1).padStart(2, '0')}</span>
        <div style="flex:1;min-width:0">
         <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <input class="input" data-cust-name="${i}" value="${esc(s.name)}" style="height:26px;font-size:12.5px;font-weight:500;padding:2px 7px;flex:1 1 160px;min-width:120px">
          <span class="chip ${s.is_new_tag ? 'accent' : ''}">${s.is_new_tag ? '新造 #Tag' : '复用 #Tag'}</span>
          ${s.is_coarse ? `<span class="chip" title="该节点偏宽泛，建议改成更具体的原子知识点">偏泛</span>` : ''}
         </div>
         ${s.summary ? `<div class="tiny" style="margin-top:3px">${esc(s.summary)}</div>` : ''}
        </div>
        <div style="display:inline-flex;gap:2px;flex:none">
         <button type="button" class="btn sm ghost" data-cust-up="${i}" ${i === 0 ? 'disabled' : ''} title="上移">↑</button>
         <button type="button" class="btn sm ghost" data-cust-dn="${i}" ${i === draftSteps.length - 1 ? 'disabled' : ''} title="下移">↓</button>
         <button type="button" class="btn sm ghost" data-cust-rm="${i}" title="移除该步骤">×</button>
        </div>
       </div>`
      )
      .join('');
     stepsBox.querySelectorAll('[data-cust-name]').forEach((inp) => {
      inp.oninput = () => {
       const idx = Number(inp.dataset.custName);
       if (draftSteps[idx]) draftSteps[idx].name = String(inp.value || '').trim().replace(/^#+/, '');
      };
     });
     stepsBox.querySelectorAll('[data-cust-up]').forEach((b) => {
      b.onclick = () => {
       const idx = Number(b.dataset.custUp);
       if (idx > 0) {
        [draftSteps[idx - 1], draftSteps[idx]] = [draftSteps[idx], draftSteps[idx - 1]];
        renderSteps();
       }
      };
     });
     stepsBox.querySelectorAll('[data-cust-dn]').forEach((b) => {
      b.onclick = () => {
       const idx = Number(b.dataset.custDn);
       if (idx < draftSteps.length - 1) {
        [draftSteps[idx], draftSteps[idx + 1]] = [draftSteps[idx + 1], draftSteps[idx]];
        renderSteps();
       }
      };
     });
     stepsBox.querySelectorAll('[data-cust-rm]').forEach((b) => {
      b.onclick = () => {
       draftSteps.splice(Number(b.dataset.custRm), 1);
       renderSteps();
      };
     });
    };

    const runPreview = async () => {
     const tVal = String(topicInp.value || '').trim();
     if (!tVal && !activeSessionId) {
      toast('请先填写目标知识点，或选择一段最近对话', '!');
      return;
     }
     stepsBox.innerHTML = `<div class="tiny" style="padding:10px">正在结合具体聊天记录、在学笔记与已有原子 #Tag 提炼路径…</div>`;
     try {
      const res = await api.post('/api/learn/learning-paths/customize', {
       concept_id: conceptId || undefined,
       session_id: activeSessionId || undefined,
       topic: tVal,
       goal_note: String(noteInp.value || '').trim(),
       mode: activeMode,
       preview_only: true,
      });
      resolvedSubject = res.subject || '';
      if (!tVal && res.topic) {
       topicInp.value = res.topic;
       topicAutoFilled = true;
      }
      if (res.mode === 'decompose' || res.mode === 'prereq') activeMode = res.mode;
      canReplaceCoarse = Boolean(res.can_replace_coarse);
      draftSteps = Array.isArray(res.steps) ? res.steps : [];
      if (hintEl) {
       const grounded = Array.isArray(res.grounded_sessions) ? res.grounded_sessions : [];
       const gLabel = grounded.length ? `已结合对话${grounded.map((s) => `《${s.title}》`).join('、')}` : '';
       if (gLabel) {
        hintEl.textContent = `${gLabel}提炼 ${draftSteps.length} 步原子路径（可改名、排序或增删）。`;
       } else {
        hintEl.textContent =
         res.mode === 'decompose'
          ? `已将宽泛主题聚焦拆细为 ${draftSteps.length} 个原子知识点（可自由改名、排序或增删）。`
          : res.fallback_used
          ? '当前为离线精简草案，可直接编辑为具体小知识点，或连接云端模型获得更精准拆解。'
          : `已生成 ${draftSteps.length} 步原子前置路径（可自由改名、排序与增删）。`;
       }
      }
      renderSteps();
     } catch (e) {
      stepsBox.innerHTML = `<div class="tiny" style="color:var(--err)">${esc(e?.message || '生成预览失败')}</div>`;
     }
    };

    sessionSel?.addEventListener('change', () => {
     activeSessionId = String(sessionSel.value || '');
     if (activeSessionId && topicAutoFilled) topicInp.value = '';
     if (activeSessionId || String(topicInp.value || '').trim()) runPreview();
    });
    modeSeg?.querySelectorAll('[data-cust-mode]').forEach((b) => {
     b.onclick = () => {
      activeMode = b.dataset.custMode || 'prereq';
      syncModeUi();
      if (String(topicInp.value || '').trim() || activeSessionId) runPreview();
     };
    });
    replaceChk?.addEventListener('change', () => {
     replaceCoarse = Boolean(replaceChk.checked);
    });

    renderSteps();
    if (topicName || activeSessionId) runPreview();

    mRoot.querySelector('#btnCustPathPreview').onclick = runPreview;
    mRoot.querySelector('#btnCustAddStep').onclick = () => {
     const nm = String(newStepInp.value || '').trim().replace(/^#+/, '');
     if (!nm) return;
     const insertIdx = activeMode === 'decompose' ? draftSteps.length : Math.max(0, draftSteps.length - 1);
     draftSteps.splice(insertIdx, 0, { name: nm, summary: '', subject: resolvedSubject, is_new_tag: true, is_coarse: false });
     newStepInp.value = '';
     renderSteps();
    };
    mRoot.querySelector('#btnCustPathCancel').onclick = close;
    mRoot.querySelector('#btnCustPathSave').onclick = async () => {
     const cleanSteps = draftSteps.filter((s) => String(s?.name || '').trim());
     const tVal = String(topicInp.value || '').trim() || String(cleanSteps[cleanSteps.length - 1]?.name || '').trim();
     if (!tVal && !activeSessionId) {
      toast('请先填写目标知识点或选择对话', '!');
      return;
     }
     try {
      const res = await api.post('/api/learn/learning-paths/customize', {
       concept_id: conceptId || undefined,
       session_id: activeSessionId || undefined,
       topic: tVal,
       goal_note: String(noteInp.value || '').trim(),
       mode: activeMode,
       replace_coarse: replaceCoarse,
       preview_only: false,
       approved_steps: cleanSteps.length ? cleanSteps : undefined,
      });
      if (res?.anchor_id) this._selectedPathId = res.anchor_id;
      close();
      const savedTopic = res?.topic || tVal;
      toast(
       res?.replaced_coarse_id
        ? `已将「${savedTopic}」拆细为 ${res?.path?.length || cleanSteps.length} 个原子知识点并替换旧占位`
        : `已保存「${savedTopic}」原子学习路径（${res?.path?.length || cleanSteps.length} 步）`,
       '✓'
      );
      if (onSaved) await onSaved();
     } catch (e) {
      toast(e?.message || '保存定制路径失败', '✕');
     }
    };
   },
  });
 }

 _isReducedMotionPreferred() {
  // 仅响应操作系统级「减少动态效果」无障碍偏好；用户将页面背景纹路设为静置（motion=0）时，
  // 仍保留今日推荐主卡星盘与跨学科双域谐振波两处独立动态视觉。
  return Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
 }

 _startInsightResonanceLoop(stageEl, isActiveFn = () => true) {
  const svg = stageEl?.querySelector('.kw-ins-resonance-svg');
  if (!svg) return () => {};
  const fieldA = svg.querySelector('.kw-ins-field-a');
  const fieldB = svg.querySelector('.kw-ins-field-b');
  const waveA = svg.querySelector('.kw-ins-wave-a');
  const waveB = svg.querySelector('.kw-ins-wave-b');
  const photonAB = svg.querySelector('.kw-ins-photon-ab');
  const photonABHalo = svg.querySelector('.kw-ins-photon-ab-halo');
  const photonBA = svg.querySelector('.kw-ins-photon-ba');
  const photonBAHalo = svg.querySelector('.kw-ins-photon-ba-halo');
  const prism = svg.querySelector('.kw-ins-prism');
  const pulseRing = svg.querySelector('.kw-ins-pulse-ring');

  if (this._isReducedMotionPreferred()) {
   stageEl.dataset.insAnimated = '0';
   return () => {};
  }
  stageEl.dataset.insAnimated = '1';

  let hovered = false;
  let boost = 0;
  const onEnter = () => { hovered = true; };
  const onLeave = () => { hovered = false; };
  stageEl.addEventListener('pointerenter', onEnter, { passive: true });
  stageEl.addEventListener('pointerleave', onLeave, { passive: true });

  const x0 = 80;
  const x1 = 260;
  const span = x1 - x0;
  const cy = 52;
  const samples = 28;
  let phase = 0;
  let travel = 0;
  let rot = 0;
  let last = performance.now();
  let rafId = 0;

  const evalWaveY = (u, ph, sign, amp) => {
   const envelope = Math.sin(Math.PI * u);
   const standing = Math.sin(2 * Math.PI * u) * Math.cos(ph) + 0.34 * Math.sin(Math.PI * u) * Math.sin(ph * 0.7);
   return cy + sign * amp * envelope * standing;
  };

  const buildPath = (ph, sign, amp) => {
   let d = `M ${x0} ${cy}`;
   for (let i = 1; i <= samples; i++) {
    const u = i / samples;
    const x = x0 + span * u;
    const y = evalWaveY(u, ph, sign, amp);
    d += ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
   }
   return d;
  };

  const tick = (now) => {
   if (!svg.isConnected) return;
   const dt = Math.min(0.08, Math.max(0.001, (now - last) * 0.001));
   last = now;

   if (!document.hidden && isActiveFn() && !this._isReducedMotionPreferred()) {
    const targetBoost = hovered ? 1 : 0;
    boost += (targetBoost - boost) * Math.min(1, dt * 6);
    const speedMul = 1 + boost * 0.65;

    phase += dt * 2.15 * speedMul;
    travel = (travel + dt * 0.34 * speedMul) % 1;
    rot = (rot + dt * 16 * speedMul) % 360;

    const amp = 19.5 + boost * 4.5;
    waveA?.setAttribute('d', buildPath(phase, 1, amp));
    waveB?.setAttribute('d', buildPath(phase + 0.55, -1, amp * 0.94));

    fieldA?.setAttribute('transform', `rotate(${rot.toFixed(2)} 68 52)`);
    fieldB?.setAttribute('transform', `rotate(${(-rot * 0.88).toFixed(2)} 272 52)`);

    const uAB = travel;
    const xAB = (x0 + span * uAB).toFixed(1);
    const yAB = evalWaveY(uAB, phase, 1, amp).toFixed(1);
    photonAB?.setAttribute('cx', xAB);
    photonAB?.setAttribute('cy', yAB);
    photonABHalo?.setAttribute('cx', xAB);
    photonABHalo?.setAttribute('cy', yAB);

    const uBA = 1 - travel;
    const xBA = (x0 + span * uBA).toFixed(1);
    const yBA = evalWaveY(uBA, phase + 0.55, -1, amp * 0.94).toFixed(1);
    photonBA?.setAttribute('cx', xBA);
    photonBA?.setAttribute('cy', yBA);
    photonBAHalo?.setAttribute('cx', xBA);
    photonBAHalo?.setAttribute('cy', yBA);

    const meetDist = Math.abs(travel - 0.5);
    const pulse = Math.max(0, 1 - meetDist * 4.2);
    const prismRot = Math.sin(phase * 0.5) * (8 + boost * 6);
    const prismScale = 1 + pulse * 0.15;
    prism?.setAttribute('transform', `translate(170 52) rotate(${prismRot.toFixed(1)}) scale(${prismScale.toFixed(3)}) translate(-170 -52)`);
    if (pulseRing) {
     const rRing = 12.2 + (1 - meetDist * 2) * 9.5;
     pulseRing.setAttribute('r', Math.max(12, Math.min(22, rRing)).toFixed(1));
     pulseRing.setAttribute('opacity', (0.14 + pulse * 0.38).toFixed(2));
    }
    stageEl.dataset.insPhase = phase.toFixed(3);
   }
   rafId = requestAnimationFrame(tick);
  };
  rafId = requestAnimationFrame(tick);
  return () => {
   cancelAnimationFrame(rafId);
   stageEl.removeEventListener('pointerenter', onEnter);
   stageEl.removeEventListener('pointerleave', onLeave);
  };
 }

 _mountInsightResonanceCard(container, refreshAll) {
  const card = container.querySelector('#dailyInsightCard');
  if (!card) return;
  this._stopInsightRaf?.();

  const wireCardHandlers = () => {
   this._stopInsightRaf?.();
   const stage = card.querySelector('[data-ins-stage]');
   if (stage) {
    this._stopInsightRaf = this._startInsightResonanceLoop(
     stage,
     () => Boolean(document.getElementById('view-chat')?.classList.contains('active')) && this.chat?.homeMode === 'daily',
    );
   }
   card.querySelectorAll('[data-expand-card="insight"]').forEach((el) => {
    el.onclick = (e) => {
     e.stopPropagation();
     this.openCardDetailModal('insight', container, refreshAll, card);
    };
   });
   card.querySelectorAll('[data-ins-step]').forEach((btn) => {
    btn.onclick = (e) => {
     e.stopPropagation();
     const d = this.data || {};
     const insRecs = (d.recs || []).filter((r) => r.kind === 'insight');
     const parkRecs = (d.recs || []).filter((r) => r.kind === 'parking');
     this._insightIdx = (this._insightIdx || 0) + Number(btn.dataset.insStep || 0);
     card.innerHTML = this._renderInsightCardInnerHTML(d.insights || [], insRecs, parkRecs, d.concepts || [], d.crossInsights ?? null);
     wireCardHandlers();
    };
   });
   card.querySelectorAll('[data-ins-ask]').forEach((el) => {
    el.onclick = (e) => {
     e.stopPropagation();
     const prompt = el.dataset.insAsk;
     const title = el.dataset.insTitle || '跨学科同构串讲';
     if (!prompt) return;
     this.chat.createNewSession('tutor', prompt, `跨科 · ${title}`, getOriginFromEvent(e));
    };
   });
   card.querySelectorAll('[data-path-concept]').forEach((el) => {
    el.onclick = (e) => {
     e.stopPropagation();
     const cname = el.dataset.pathConcept;
     if (!cname) return;
     this.chat.createNewSession('tutor', `讲讲${cname}的核心原理，并点出它与其他学科概念的共通结构。`, `学习 · ${cname}`, getOriginFromEvent(e));
    };
   });
  };
  wireCardHandlers();
 }

 _openInsightDetailModal(d, openModalFlip) {
  const { recs = [], insights = [], concepts = [], crossInsights = null } = d;
  const insightRecs = (recs || []).filter((r) => r.kind === 'insight');
  const parkingRecs = (recs || []).filter((r) => r.kind === 'parking');
  const pairs = Array.isArray(crossInsights)
   ? this._mapCrossInsights(crossInsights)
   : this._buildInsightPairs(insights, insightRecs, concepts);
  const activePair = pairs.length ? pairs[((this._insightIdx % pairs.length) + pairs.length) % pairs.length] : null;
  let stopModalRaf = null;

  openModalFlip({
   title: '跨学科同构观察与稍后待学清单',
   width: 680,
   bodyHTML: `
    <div style="display:grid;gap:12px">
     ${
      activePair
       ? `<div class="card" style="padding:12px 14px;background:color-mix(in srgb, var(--bg-subtle) 45%, var(--bg-elev))">
           ${this._renderInsightResonanceSVG(activePair)}
          </div>`
       : ''
     }
     <div class="card" style="padding:12px 14px">
      <b style="display:block;margin-bottom:6px">已发现的跨学科同构连接 (${pairs.length})</b>
      ${
       pairs.length
        ? pairs
          .map(
           (p) => `<div class="row-between" style="padding:9px 0;border-bottom:1px dashed var(--line);gap:12px">
            <div style="min-width:0;flex:1">
             <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span style="font-size:13.8px;font-weight:600;color:var(--ink)">${renderInlineMath(p.title)}</span>
              <span class="kw-meta-tag is-idea">${esc(p.bridgeTag)}</span>
             </div>
             <div class="tiny" style="margin-top:3px;line-height:1.48">${renderInlineMath(p.summary)}</div>
            </div>
            <button type="button" class="btn sm primary" data-modal-ins-prompt="${esc(p.askPrompt)}" data-modal-ins-title="${esc(p.title)}">AI 深度串讲 →</button>
           </div>`
          )
          .join('')
        : `<div class="tiny">随着你在不同学科做笔记和对话，这里会自动展示跨领域的知识共性与类比连接。</div>`
      }
     </div>
     <div class="card" style="padding:12px 14px">
      <b style="display:block;margin-bottom:6px">稍后待学清单 (${parkingRecs.length})</b>
      ${
       parkingRecs.length
        ? parkingRecs
          .map((p) => {
           const cleanName = cleanBracketNoise(p.title).replace(/^停车场[：:]/, '');
           return `<div class="row-between" style="padding:8px 0;border-bottom:1px dashed var(--line);gap:12px">
            <div style="min-width:0">
             <div style="font-size:13.5px;font-weight:600">${esc(cleanName)}</div>
             <div class="tiny" style="margin-top:2px">${esc(cleanPackBoilerplate(cleanBracketNoise(p.detail || '')))}</div>
            </div>
            <button type="button" class="btn sm" data-modal-ins-prompt="${esc(`请结合我学过的内容，为我循序渐进讲解：${cleanName}`)}" data-modal-ins-title="${esc(cleanName)}">现在开始学 →</button>
           </div>`;
          })
          .join('')
        : `<div class="tiny">对话中暂缓展开的进阶支线概念会安静暂存于此。</div>`
      }
     </div>
    </div>
   `,
   footHTML: `<button type="button" class="btn primary" id="btnCloseInsModal">关闭</button>`,
   onMount: (mRoot, close) => {
    const mStage = mRoot.querySelector('[data-ins-stage]');
    if (mStage) stopModalRaf = this._startInsightResonanceLoop(mStage);
    const cleanClose = () => {
     stopModalRaf?.();
     close();
    };
    mRoot.querySelector('#btnCloseInsModal').onclick = cleanClose;
    mRoot.querySelectorAll('[data-modal-ins-prompt]').forEach((b) => {
     b.onclick = () => {
      cleanClose();
      this.chat.createNewSession('tutor', b.dataset.modalInsPrompt, `跨科 · ${b.dataset.modalInsTitle || '拓展'}`);
     };
    });
   },
  });
 }
}
