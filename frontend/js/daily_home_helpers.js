/* 知络 KnowWeave · 今日主线纯格式化、真实学科推断、跨科洞察清洗与 Line & Inversion SVG 路径徽章模块 */
import { esc } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';
import { cleanSubjectLabel } from './today_rec_store.js?v=84';

export const BLOCK_SYM = {
  new: ICONS.shapeNew,
  review: ICONS.shapeReview,
  wrong: ICONS.alert,
  practice: ICONS.shapeLearning,
};

export const BLOCK_COLOR = {
  new: 'var(--accent)',
  review: 'var(--warn)',
  wrong: 'var(--err)',
  practice: 'var(--ink-2)',
};

export function cleanBracketNoise(str) {
  return String(str || '').replace(/[「」『』]/g, '').trim();
}

export function cleanPackBoilerplate(str) {
  return String(str || '')
    .replace(/本地内置讲义合集[：:][^·×\n]*/g, '跨科核心讲义')
    .replace(/[（(]\s*\d+\s*[篇题节章]\s*[)）]/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export function distillConceptShort(raw, maxLen = 10) {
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

export function inferTrueDiscipline(rawName, rawSubject = '') {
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

export function areSameTopicOrDiscipline(fullA, fullB, domA, domB) {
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

export function extractDomainFromName(raw, fallback = '关联学科') {
  return inferTrueDiscipline(raw, fallback);
}

export function formatCleanInsight(ins) {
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

export function svgNameLines(name, perLine = 8, maxLines = 2) {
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

export function svgNameTspans(name, x, perLine = 8) {
  return svgNameLines(name, perLine)
    .map((ln, i) => `<tspan x="${x}" dy="${i ? '1.25em' : '0'}">${esc(ln)}</tspan>`)
    .join('');
}

export function renderPathMedallionSVG(cx, cy, { status = 'new', mastery = 0, zone = '' } = {}) {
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
    coreSVG = `
     <circle cx="0" cy="0" r="8.6" fill="none" stroke="${col}" stroke-width="1" opacity="0.48"/>
     <polygon points="0,-7.2 2.1,-2.1 7.2,0 2.1,2.1 0,7.2 -2.1,2.1 -7.2,0 -2.1,-2.1" fill="${col}" opacity="0.18" stroke="${col}" stroke-width="1.25" stroke-linejoin="round"/>
     <circle cx="0" cy="0" r="2.2" fill="${col}"/>
    `;
  } else if (isRed) {
    coreSVG = `
     <polygon points="0,-7.4 6.8,5 -6.8,5" fill="${col}" fill-opacity="0.12" stroke="${col}" stroke-width="1.35" stroke-linejoin="round"/>
     <line x1="0" y1="-3.1" x2="0" y2="0.8" stroke="${col}" stroke-width="1.45" stroke-linecap="round"/>
     <circle cx="0" cy="3.1" r="1.05" fill="${col}"/>
    `;
  } else if (isYellow) {
    coreSVG = `
     <polygon points="0,-7.6 7.6,0 0,7.6 -7.6,0" fill="${col}" fill-opacity="0.11" stroke="${col}" stroke-width="1.3" stroke-linejoin="round"/>
     <polygon points="0,-3.4 3.4,0 0,3.4 -3.4,0" fill="none" stroke="${col}" stroke-width="1.15" stroke-linejoin="round"/>
    `;
  } else if (isMastered) {
    coreSVG = `
     <circle cx="0" cy="0" r="8.4" fill="${col}" fill-opacity="0.14" stroke="${col}" stroke-width="1.2"/>
     <path d="M -3.8 0.3 L -1.1 3.1 L 4.1 -2.8" fill="none" stroke="${col}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"/>
    `;
  } else if (isLearning) {
    coreSVG = `
     <rect x="-6.1" y="-6.1" width="12.2" height="12.2" rx="2.4" fill="${col}" fill-opacity="0.10" stroke="${col}" stroke-width="1.3"/>
     <circle cx="0" cy="0" r="2.1" fill="${col}"/>
    `;
  } else {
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

export function statusShapeSVG(status) {
  if (status === 'mastered') return '<circle cx="12" cy="12" r="7.6"/>';
  if (status === 'review') return '<polygon points="12,3.2 20.8,12 12,20.8 3.2,12"/>';
  if (status === 'learning') return '<rect x="5.2" y="5.2" width="13.6" height="13.6" rx="2.4"/>';
  return '<polygon points="12,3.2 20.6,18.2 3.4,18.2"/>';
}

export function statusColor(status) {
  if (status === 'mastered') return 'var(--ok)';
  if (status === 'review') return 'var(--warn)';
  if (status === 'learning') return 'var(--accent)';
  return 'var(--ink-3)';
}

const _DOMAIN_ENTITY_MARKERS = [
  ['mysql', /(?:mysql|innodb|mvcc|b\+?树|联合索引|最左前缀|回表|聚簇索引|binlog|redo\s*log)/i],
  ['redis', /(?:redis|缓存穿透|缓存击穿|缓存雪崩|布隆过滤器|aof|rdb|哨兵|跳表)/i],
  ['kafka', /(?:kafka|消息队列|削峰|泄洪|分区|消费组|offset|零拷贝|积压)/i],
  ['signal', /(?:采样定理|奈奎斯特|nyquist|傅里叶|fft|混叠|低通滤波|频谱|信号采样)/i],
  ['jvm', /(?:jvm|垃圾回收|gc|g1|cms|类加载|堆内存|栈帧|字节码)/i],
  ['os', /(?:虚拟内存|页表|tlb|缺页中断|进程调度|死锁|信号量)/i],
  ['net', /(?:tcp|udp|三次握手|拥塞控制|滑动窗口|http|dns|ospf)/i],
  ['embedded', /(?:stm32|gpio|nvic|spi|i2c|uart|dma|寄存器|单片机|rtos)/i],
];

function _extractConceptTokens(text) {
  const raw = String(text || '').trim();
  if (!raw) return [];
  const tokens = new Set();
  for (const m of raw.matchAll(/[A-Za-z][A-Za-z0-9_+.-]{1,}/g)) {
    tokens.add(m[0].toLowerCase());
  }
  const cjkRuns = raw.match(/[\u4e00-\u9fff]{2,}/g) || [];
  const stopRe = /^(?:原理|概念|基础|机制|策略|总结|梳理|学习|复习|专题|核心|应用|分析|入门)$/;
  for (const run of cjkRuns) {
    if (!stopRe.test(run)) tokens.add(run);
    for (let i = 0; i <= run.length - 2; i++) {
      const bi = run.slice(i, i + 2);
      if (!stopRe.test(bi)) tokens.add(bi);
    }
  }
  return Array.from(tokens);
}

export function isReasonRelevantToConcept(reason, targetConcept, anchorConcept = '') {
  const text = String(reason || '').trim();
  const target = String(targetConcept || '').trim();
  if (!text || !target) return true;
  const textLow = text.toLowerCase();
  const combinedTarget = `${target} ${anchorConcept || ''}`;
  const targetTokens = _extractConceptTokens(target);
  const hasTargetHit = targetTokens.some((tok) => textLow.includes(tok));

  // 检测简介中是否出现了与目标/锚点概念明显不属于同一技术领域的实体（杜绝多话题会话摘录串台）
  const targetDomains = new Set();
  const reasonDomains = new Set();
  for (const [dom, re] of _DOMAIN_ENTITY_MARKERS) {
    if (re.test(combinedTarget)) targetDomains.add(dom);
    if (re.test(text)) reasonDomains.add(dom);
  }
  if (reasonDomains.size > 0 && !hasTargetHit) {
    const hasOverlapDomain = Array.from(reasonDomains).some((d) => targetDomains.has(d));
    if (!hasOverlapDomain) return false;
  }
  if (targetDomains.size > 0 && reasonDomains.size > 0 && !hasTargetHit) {
    const foreignDomains = Array.from(reasonDomains).filter((d) => !targetDomains.has(d));
    if (foreignDomains.length > 0) return false;
  }
  return true;
}

export function sanitizeRecommendationReason(reason, targetConcept, anchorConcept = '', fallback = '') {
  const raw = String(reason || '').trim();
  const target = String(targetConcept || '').trim();
  const anchor = String(anchorConcept || '').trim();
  const defaultFb =
    fallback ||
    (anchor
      ? `从“${anchor}”自然延伸到“${target || '下一主题'}”的核心机理与边界`
      : target
      ? `围绕“${target}”梳理核心机制、适用条件与典型反例`
      : '沿着已有知识脉络向外延伸 1 步。');
  if (!raw) return defaultFb;
  if (isReasonRelevantToConcept(raw, target, anchor)) return raw;
  // 若整段存在跨话题串台，尝试筛选包含目标概念关键词的单句
  const targetTokens = _extractConceptTokens(target);
  const sentences = raw.split(/[。！？!?\n;；]+/).map((s) => s.trim()).filter(Boolean);
  const matched = sentences.find((s) => {
    const sl = s.toLowerCase();
    return targetTokens.some((tok) => sl.includes(tok)) && isReasonRelevantToConcept(s, target, anchor);
  });
  return matched || defaultFb;
}

export function daysUntil(dateStr, todayRef = null) {
  if (!dateStr) return null;
  const m = String(dateStr).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return null;
  const now = todayRef instanceof Date && !Number.isNaN(todayRef.getTime()) ? todayRef : new Date();
  const targetUtc = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((targetUtc - todayUtc) / 86400000);
}
