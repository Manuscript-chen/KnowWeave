/* 知络 KnowWeave · 今日推荐同源池 + 掌握行为事件双端回写中心
 *
 * 定稿规则：
 * 1. 首页「今日推荐」与对话页「四张建议卡」共用同一个推荐池与同一套领取/回写状态；
 * 2. 生成依据：学习目标 + 到期复习 + 错题欠债 + 未掌握前置；
 * 3. 已掌握 = 「对话理解完成」且「已写关联笔记」，缺一不可；用行为事件记录而非模型猜想。
 */
import { api, isMobileUnconfigured } from './api.js?v=84';
import { truncateMathSafe } from './markdown.js?v=84';

const CLAIM_KEY = 'kw_today_rec_claims_v1';
const LOCAL_EVENTS_KEY = 'kw_concept_events_v1';

function todayKey() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export function loadTodayClaims() {
  try {
    const raw = localStorage.getItem(CLAIM_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (parsed?.date !== todayKey()) return {};
    return parsed.claims || {};
  } catch {
    return {};
  }
}

export function saveTodayClaim(recId, meta = {}) {
  if (!recId) return;
  const claims = loadTodayClaims();
  claims[recId] = {
    claimedAt: Date.now(),
    status: meta.status || 'claimed',
    sessionId: meta.sessionId || '',
    title: meta.title || '',
  };
  try {
    localStorage.setItem(CLAIM_KEY, JSON.stringify({ date: todayKey(), claims }));
  } catch {}
  try {
    window.dispatchEvent(new CustomEvent('kw:today-recs-updated', { detail: { recId, meta } }));
  } catch {}
}

export function loadLocalConceptEvents() {
  try {
    const raw = localStorage.getItem(LOCAL_EVENTS_KEY);
    return raw ? JSON.parse(raw) || {} : {};
  } catch {
    return {};
  }
}

function saveLocalConceptEvents(map) {
  try {
    localStorage.setItem(LOCAL_EVENTS_KEY, JSON.stringify(map || {}));
  } catch {}
}

export function getConceptMasteryStatusLocal(conceptNameOrId) {
  const key = String(conceptNameOrId || '').trim().toLowerCase();
  const map = loadLocalConceptEvents();
  const arr = Array.isArray(map[key]) ? map[key] : [];
  const types = new Set(arr.map((e) => e.event_type));
  const dialogue_understood = types.has('dialogue_understood');
  const note_written = types.has('note_written');
  let has_debt = false;
  for (let i = arr.length - 1; i >= 0; i--) {
    if (arr[i].event_type === 'debt_cleared') break;
    if (arr[i].event_type === 'wrong_debt') {
      has_debt = true;
      break;
    }
  }
  return {
    dialogue_understood,
    note_written,
    has_debt,
    can_master: dialogue_understood && note_written && !has_debt,
    stage:
      dialogue_understood && note_written && !has_debt
        ? '已掌握'
        : has_debt
        ? '待巩固错题'
        : types.has('deferred')
        ? '先放一放'
        : dialogue_understood || note_written || types.has('dialogue_learning')
        ? '学习中'
        : types.has('touched')
        ? '看过一点'
        : '还没开始',
  };
}

export async function recordConceptBehaviorEvent({ conceptId = '', conceptName = '', eventType = 'touched', payload = {} } = {}) {
  const cleanName = String(conceptName || '').trim();
  const key = (conceptId || cleanName).trim().toLowerCase();
  if (key) {
    const map = loadLocalConceptEvents();
    const list = Array.isArray(map[key]) ? map[key] : [];
    list.push({ event_type: eventType, payload, ts: Date.now() });
    map[key] = list.slice(-40);
    if (cleanName && cleanName.toLowerCase() !== key) {
      const list2 = Array.isArray(map[cleanName.toLowerCase()]) ? map[cleanName.toLowerCase()] : [];
      list2.push({ event_type: eventType, payload, ts: Date.now() });
      map[cleanName.toLowerCase()] = list2.slice(-40);
    }
    saveLocalConceptEvents(map);
  }

  let serverRes = null;
  if (!isMobileUnconfigured()) {
    try {
      if (conceptId) {
        serverRes = await api.post(`/api/graph/concepts/${encodeURIComponent(conceptId)}/events`, {
          event_type: eventType,
          note_path: payload?.note_path || undefined,
          session_id: payload?.session_id || undefined,
          detail: payload?.detail || undefined,
        });
      } else if (cleanName) {
        serverRes = await api.post('/api/graph/concepts/event-by-name', {
          name: cleanName,
          event_type: eventType,
          payload,
        });
      }
    } catch {}
  }

  try {
    window.dispatchEvent(new CustomEvent('kw:today-recs-updated', { detail: { conceptId, conceptName: cleanName, eventType } }));
  } catch {}
  return serverRes;
}

const CODE_HINT_RE =
  /代码|算法|编程|数据结构|链表|二叉树|图论|BFS|DFS|最短路|排序|动态规划|Python|C\+\+|STM32|GPIO|中断|外设|寄存器|指针|缓冲区|SQL|数据库|索引|脚本|并发/i;

export function cleanSubjectLabel(raw) {
  let s = String(raw || '').trim();
  if (!s) return '';
  const FIX_MAP = {
    计算机科: '计算机科学',
    软件工程与: '软件工程',
    电子信息工: '电子信息',
    人工智能与: '人工智能',
    自动化与控: '自动化',
    通信工程与: '通信工程',
  };
  if (FIX_MAP[s]) return FIX_MAP[s];
  if (s.length > 12) s = s.replace(/(?:核心)?学习计划$/, '').trim();
  return s;
}

export function cleanReasonText(raw) {
  return String(raw || '')
    .replace(/FSRS\s*到期/gi, '到点该复习了')
    .replace(/[【】「」『』〔〕]/g, '')
    .replace(/[:：]{2,}/g, '：')
    .replace(/：\s*[、，,;；]+/g, '：')
    .trim();
}

/**
 * 构建首页「今日推荐」与对话页「四张建议卡」共用推荐池
 * 生成依据：目标 + 到期复习 + 错题欠债 + 未掌握前置
 */
export function buildUnifiedTodayRecs({ dailyData = null, session = null, kbs = [], userTracks = [], offset = 0, preferBeyondPlan = false, hasHistory = false } = {}) {
  const d = dailyData || {};
  const claims = loadTodayClaims();
  const pool = [];
  const seen = new Set();
  const genericRe = /^(?:新对话|学习会话|对照推演会话|AI\s*对话|对话)$/i;
  const planTitles = new Set(
    (d.plan?.blocks || []).map((b) =>
      String(b.concept || b.title || '')
        .replace(/^(学习新概念|复习)[:：\s]*/, '')
        .trim()
        .toLowerCase()
    )
  );

  const conceptById = new Map();
  const conceptByName = new Map();
  for (const c of d.concepts || []) {
    if (!c || c.kind === 'idea') continue;
    if (c.id) conceptById.set(String(c.id), c);
    const nk = String(c.name || '').trim().toLowerCase();
    if (nk) conceptByName.set(nk, c);
  }

  const pushItem = ({ id, title, subject = '', kind = 'concept', reason = '', mode = 'tutor', conceptId = '', prompt = '', refId = '' }) => {
    const cleanRaw = String(title || '').replace(/^(?:[#*\-•]+\s*|\d+[.、)]\s*)/, '').trim();
    const clean = truncateMathSafe(cleanRaw, 42);
    const visLen = clean.replace(/\$[^$]+\$/g, 'xxxxxx').length;
    if (!clean || visLen < 2 || visLen > 52 || clean.length > 120 || genericRe.test(clean)) return;
    const key = clean.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    const cleanSubj = cleanSubjectLabel(subject);
    const cleanRsn = cleanReasonText(reason) || (cleanSubj ? `源自 ${cleanSubj}` : '延伸探索');
    const isCode = CODE_HINT_RE.test(`${clean} ${cleanSubj}`);
    const recId = id || `${kind}:${key.slice(0, 24)}`;
    const claimInfo = claims[recId] || null;
    const localSt = getConceptMasteryStatusLocal(conceptId || clean);
    const realC = (conceptId && conceptById.get(String(conceptId))) || conceptByName.get(key) || null;
    const realStatus = String(realC?.status || 'new');
    const realMastery = Number(realC?.mastery || 0);
    pool.push({
      id: recId,
      title: clean,
      subject: cleanSubj,
      kind,
      reason: cleanRsn,
      mode,
      isCode,
      conceptId,
      refId,
      inTodayPlan: planTitles.has(key),
      claimed: Boolean(claimInfo),
      claimStatus: claimInfo?.status || '',
      conceptStatus: realStatus,
      conceptMastery: realMastery,
      behaviorStage: localSt.stage,
      prompt:
        prompt ||
        (mode === 'quiz'
          ? `请围绕 ${clean} 出一道包含易错边界的互动检测题，作答前不要直接剧透答案`
          : mode === 'feynman'
          ? `我想用费曼复述检验自己对 ${clean} 的掌握程度，请先提一个核心问题让我开口讲，再指出漏洞`
          : `请用分步带学梳理 ${clean} 的前置逻辑与核心直觉，再附一道简短检验题`),
    });
  };

  // 1) 错题欠债优先
  (d.wrong || []).slice(0, 4).forEach((w) => {
    const stem = String(w.question?.stem || w.stem || '').split(/\r?\n/)[0].trim();
    const cname = w.question?.concept || w.concept || truncateMathSafe(stem, 32);
    pushItem({
      id: `wrong:${w.question_id || cname}`,
      title: cname,
      subject: '错题巩固',
      kind: 'wrong',
      reason: `答错过 ${w.count || 1} 次 · 趁热巩固一下`,
      mode: 'quiz',
      refId: w.question_id || '',
      prompt: `帮我拆解这道高频错题的核心易错点并出 1 道变式检验：${String(stem).slice(0, 200)}`,
    });
  });

  // 2) 到期复习闪卡
  (d.cards || []).slice(0, 3).forEach((c) => {
    const front = String(c.front || '').replace(/[#*`\n]+/g, ' ').trim();
    if (!front) return;
    pushItem({
      id: `card:${c.id}`,
      title: truncateMathSafe(front, 32),
      subject: '到期复习',
      kind: 'review',
      reason: '今天该回头看一眼了',
      mode: 'tutor',
      refId: c.id || '',
      prompt: `请先带我快速回顾一下：${truncateMathSafe(front, 72)}，再用一道追问确认我真懂了`,
    });
  });

  // 3) 活跃目标与今日计划块（不再用 .slice(0, 32) 硬切残词，交由前端双行省略优雅截断）
  const pushPlanBlocks = () => {
    (d.plan?.blocks || []).forEach((b) => {
      const cleanT = String(b.concept || b.title || '').replace(/^(学习新概念|复习)[:：\s]*/, '').trim();
      pushItem({
        id: `plan:${b.refs?.[0] || cleanT}`,
        title: cleanT,
        subject: b.subject || b.goal_title || '今日主线',
        kind: b.kind === 'review' ? 'review' : 'goal',
        reason: b.detail ? cleanReasonText(b.detail) : '今日计划安排',
        mode: b.kind === 'practice' ? 'quiz' : 'tutor',
        conceptId: b.refs?.[0] || '',
      });
    });
  };

  if (!preferBeyondPlan) {
    pushPlanBlocks();
  }

  // 4) 未掌握前置 / 薄弱图谱节点与目标扩展概念（按真实学科分面，避免 4 张卡全部重复标成「薄弱前置」或同文案）
  const inferNodeBadge = (title, rawSubj) => {
    const cleaned = cleanSubjectLabel(rawSubj || '');
    if (cleaned && cleaned !== '薄弱前置' && cleaned !== '综合') return cleaned;
    const t = String(title || '').toLowerCase();
    if (/数据结构|链表|二叉树|栈|队列|哈希|图论|红黑树|堆/.test(t)) return '数据结构';
    if (/算法|排序|二分|动态规划|贪心|bfs|dfs|dijkstra|kruskal/.test(t)) return '算法设计';
    if (/操作系统|进程|线程|死锁|页表|虚拟内存|调度/.test(t)) return '操作系统';
    if (/tcp|udp|http|网络|ip|路由/.test(t)) return '计算机网络';
    if (/sql|数据库|索引|事务|b\+/.test(t)) return '数据库';
    if (/数字电路|逻辑门|卡诺图|锁存器|触发器|状态机|嵌入式|stm32|gpio|中断|指针/.test(t)) return '硬件与嵌入式';
    if (/傅里叶|拉普拉斯|微积分|导数|积分|矩阵|线性代数|特征值|概率|离散数学/.test(t)) return '数学基础';
    if (/日语|英语|英文|法语|德语|外语|假名|五段动词|一段动词|て形|助词|时态|词汇|语法/.test(t)) return '外语学习';
    if (/化学|分子|反应|有机|无机/.test(t)) return '化学';
    if (/物理|力学|电磁|光学|量子/.test(t)) return '物理';
    if (/经济|金融|会计|博弈论/.test(t)) return '经管与金融';
    return '延伸专题';
  };
  const inferNodeReason = (it) => {
    const sum = cleanReasonText(it.concept?.summary || '');
    if (sum && sum.length >= 6) return sum;
    const sub = String(it.subtitle || '')
      .replace(/先修前置优先（影响\s*\d+\s*个下游节点）·\s*/g, '')
      .replace(/掌握度\s*\d+%\s*·?\s*/g, '')
      .trim();
    if (sub && sub !== '综合' && sub.length >= 6) return `围绕 ${it.title} 梳理关键机制与前置衔接`;
    return `从核心定义与典型例题切入，打通 ${it.title} 的关键环节`;
  };
  (d.todayQueue?.items || [])
    .filter((it) => it.kind === 'node')
    .slice(0, 12)
    .forEach((it) => {
      pushItem({
        id: `node:${it.ref_id}`,
        title: it.title,
        subject: inferNodeBadge(it.title, it.concept?.subject),
        kind: Number(it.prereq_dependents || 0) > 0 ? 'prereq' : 'learning',
        reason: inferNodeReason(it),
        mode: 'tutor',
        conceptId: it.ref_id || '',
      });
    });

  (d.concepts || [])
    .filter((c) => c.status !== 'mastered' && c.kind !== 'idea' && !(c.source_origin === 'kb_catalog' && c.status === 'new' && Number(c.mastery || 0) <= 0))
    .sort((a, b) => Number(b.mastery || 0) - Number(a.mastery || 0))
    .slice(0, 12)
    .forEach((c) => {
      pushItem({
        id: `concept:${c.id}`,
        title: c.name,
        subject: inferNodeBadge(c.name, c.subject),
        kind: 'learning',
        reason: c.summary ? cleanReasonText(c.summary) : `从定义到反例，系统梳理 ${c.name} 的适用边界`,
        mode: 'tutor',
        conceptId: c.id,
      });
    });

  (d.goals || [])
    .filter((g) => g.active !== false && g.status !== 'paused')
    .forEach((g) => {
      const subj = cleanSubjectLabel(g.subject || g.title || '活跃目标');
      (g.concepts || []).slice(0, 6).forEach((c) => {
        const cname = typeof c === 'string' ? c : c?.name || c?.title;
        pushItem({
          title: cname,
          subject: subj,
          kind: 'goal',
          reason: `目标脉络：${cleanSubjectLabel(g.title || subj)}`,
          mode: 'tutor',
        });
      });
    });

  if (preferBeyondPlan) {
    pushPlanBlocks();
  }

  if (session?.topic) pushItem({ title: session.topic, subject: '当前会话', kind: 'session' });
  (kbs || []).slice(0, 2).forEach((kb) => pushItem({ title: kb.name, subject: '已挂载资料', kind: 'kb' }));

  const activeGoalsList = (d.goals || []).filter((g) => g.active !== false && g.status !== 'paused');
  const hasRealSignals =
    Boolean(
      hasHistory ||
        activeGoalsList.length ||
        (d.concepts || []).length ||
        (d.wrong || []).length ||
        (d.cards || []).length ||
        (d.plan?.blocks || []).length ||
        (d.todayQueue?.items || []).length ||
        (kbs || []).length ||
        (session && (Number(session.message_count || 0) > 0 || (session.title && !genericRe.test(String(session.title).trim()))))
    );
  if (hasRealSignals) {
    (userTracks || []).forEach((tr) =>
      pushItem({
        id: `track:${tr}`,
        title: `${tr}核心脉络与入门导学`,
        subject: tr,
        kind: 'track',
        reason: '梳理先修概念、关键机制与一道检验小题',
        mode: 'tutor',
        prompt: `请按先修逻辑带我梳理「${tr}」的核心脉络、最关键的入门直觉，并附一道简短检验题`,
      })
    );
  }

  if (!hasRealSignals) {
    return {
      isEmptyUser: true,
      pool: [],
      top4: [],
      primaryNew: null,
      primaryReview: null,
      hasReviewBeforeNew: false,
      contextHint: '',
    };
  }

  const n = Math.max(1, pool.length);
  const off = ((offset || 0) % n + n) % n;
  const rotated = [...pool.slice(off), ...pool.slice(0, off)];
  // 优先挑出不同学科的 4 张卡，避免同一屏 4 张卡角标/学科说明两两重复
  const top4 = [];
  const usedSubjects = new Set();
  for (const item of rotated) {
    if (top4.length >= 4) break;
    const subjKey = String(item.subject || '').trim();
    if (subjKey && usedSubjects.has(subjKey)) continue;
    top4.push(item);
    if (subjKey) usedSubjects.add(subjKey);
  }
  for (const item of rotated) {
    if (top4.length >= 4) break;
    if (!top4.includes(item)) top4.push(item);
  }

  const reviewItems = pool.filter((x) => x.kind === 'wrong' || x.kind === 'review');
  const newItems = pool.filter((x) => x.kind !== 'wrong' && x.kind !== 'review');
  const primaryNew = newItems[0] || pool[0] || null;
  const primaryReview = reviewItems[0] || null;

  return {
    isEmptyUser: false,
    pool,
    top4,
    primaryNew,
    primaryReview,
    hasReviewBeforeNew: Boolean(primaryReview),
    contextHint:
      primaryNew?.subject ||
      (activeGoalsList.length ? activeGoalsList[activeGoalsList.length - 1]?.title : '') ||
      '今日目标与复习进度',
  };
}
