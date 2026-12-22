/* 知络 KnowWeave · 统一代码练习题库与「一面一题」翻页引擎 + 对话写码节点自动触发识别
 *
 * 原则：
 * - 顶栏「代码练习」与题库/学习库共用同一套练习器与题单，不另做第二套互不相关的代码窗；
 * - 一面一题、可上一题/下一题翻页，题面与编辑器同屏可看、可拖高；
 * - 当对话/讲解进入「需要动手写代码做练习」节点时，自动识别题目与模板代码并弹出对应练习页。
 */
import { api, isMobileUnconfigured } from './api.js?v=84';

export const DEFAULT_CODE_EXERCISES = [
  {
    id: 'ex-scratch',
    title: '自由代码草稿纸',
    subject: '通用练习',
    lang: 'python',
    path: 'practice/scratch.py',
    stem: '自由编写、运行并调试任意 Python、C、C++、SQL 或 JavaScript 代码片段，完成后点“请 AI 审阅辅导”就能把代码和运行结果一起发给 AI。',
    ioExample: '',
    hint: '右上角可以随时切换编程语言或填写标准输入（stdin）运行测试；点上方翻页按钮切换内置算法、嵌入式和 SQL 练习题。',
    starterCode:
      '# 在这里自由编写练习代码，完成后点“请 AI 审阅辅导”即可发送源码和运行结果\n\ndef main():\n    print("ready")\n\nif __name__ == "__main__":\n    main()\n',
    stdin: '',
  },
  {
    id: 'ex-graph-bfs',
    title: '图的广度优先遍历 (BFS)',
    subject: '数据结构',
    lang: 'python',
    path: 'practice/graph_bfs.py',
    stem: '给定无向图的邻接表 graph 与起点 start，请实现函数 bfs_order(graph, start)，按广度优先顺序返回访问到的节点列表（同层按邻接表给定顺序访问）。',
    ioExample: '输入：graph = {"A":["B","C"], "B":["D"], "C":["D"], "D":[]}\n起点：start = "A"\n输出：["A", "B", "C", "D"]',
    hint: '使用队列 deque 维护待访问节点，入队时立即加入 visited 集合，避免重复入队。',
    starterCode:
      'from collections import deque\n\ndef bfs_order(graph, start):\n    # TODO: 用队列与 visited 完成 BFS\n    # 按层遍历并返回访问顺序列表\n    pass\n\ng = {\n    "A": ["B", "C"],\n    "B": ["D"],\n    "C": ["D"],\n    "D": [],\n}\nprint(bfs_order(g, "A"))\n',
    stdin: '',
  },
  {
    id: 'ex-hash-two-sum',
    title: '哈希表两数之和查找',
    subject: '算法基础',
    lang: 'python',
    path: 'practice/two_sum.py',
    stem: '给定整数数组 nums 和目标值 target，使用哈希表在 O(n) 时间内找出和为 target 的两个数的下标 (i, j)。',
    ioExample: '输入：nums = [2, 7, 11, 15], target = 9\n输出：[0, 1]',
    hint: '遍历数组时用字典 seen 记下每个数值对应的下标，每次看看 target - x 是不是已经在 seen 里了。',
    starterCode:
      'def two_sum(nums, target):\n    seen = {}\n    # TODO: 用 seen 记录 值 -> 下标\n    # 查找两数之和为 target 的下标对\n    return []\n\nnums = [2, 7, 11, 15]\nprint(two_sum(nums, 9))\n',
    stdin: '',
  },
  {
    id: 'ex-ring-buffer',
    title: '嵌入式环形缓冲区入队与出队',
    subject: '嵌入式 C',
    lang: 'c',
    path: 'practice/ring_buffer.c',
    stem: '实现固定容量 N=8 的环形队列（Ring Buffer）入队 rb_push 与出队 rb_pop，确保满队列不覆盖未读数据、空队列安全返回 0。',
    ioExample: '依次写入 10, 20, 30 后读出两次，应依次输出：10 20',
    hint: '采用 (head + 1) % CAP == tail 判满（预留 1 槽）或单独维护 count 计数，注意无符号下标回绕。',
    starterCode:
      '#include <stdio.h>\n#define CAP 8\n\ntypedef struct {\n    int data[CAP];\n    int head, tail, count;\n} RingBuf;\n\nint rb_push(RingBuf *rb, int v) {\n    // TODO: 判满后写入 data[tail]\n    // 更新 tail 回绕并递增 count\n    return 0;\n}\n\nint rb_pop(RingBuf *rb, int *out) {\n    // TODO: 判空后读出 data[head]\n    // 更新 head 回绕并递减 count\n    return 0;\n}\n\nint main(void) {\n    RingBuf rb = {0};\n    rb_push(&rb, 10);\n    rb_push(&rb, 20);\n    rb_push(&rb, 30);\n    int a = 0, b = 0;\n    rb_pop(&rb, &a);\n    rb_pop(&rb, &b);\n    printf("%d %d\\n", a, b);\n    return 0;\n}\n',
    stdin: '',
  },
  {
    id: 'ex-sql-groupby',
    title: 'SQL 分组聚合与条件过滤',
    subject: '数据库 SQL',
    lang: 'sql',
    path: 'practice/group_agg.sql',
    stem: '在成绩表 scores(student, subject, score) 中，统计每个学科的平均分，并仅保留平均分不低于 85 分的学科，按平均分降序输出。',
    ioExample: '输出列：subject, avg_score（按 avg_score DESC 排序）',
    hint: '先 GROUP BY subject，再用 HAVING AVG(score) >= 85 过滤分组结果，而不是 WHERE。',
    starterCode:
      'CREATE TABLE scores (\n  student TEXT,\n  subject TEXT,\n  score REAL\n);\nINSERT INTO scores VALUES\n  ("Alice", "OS", 92),\n  ("Bob",   "OS", 84),\n  ("Alice", "DB", 90),\n  ("Bob",   "DB", 76);\n\n-- TODO: 查询平均分 >= 85 的学科\n-- 输出 subject, avg_score 降序\nSELECT\n  -- 在此补全 GROUP BY 与 HAVING\n',
    stdin: '',
  },
];

const LANG_EXT_MAP = {
  python: '.py',
  py: '.py',
  cpp: '.cpp',
  'c++': '.cpp',
  c: '.c',
  javascript: '.js',
  js: '.js',
  typescript: '.ts',
  ts: '.ts',
  java: '.java',
  sql: '.sql',
  go: '.go',
  rust: '.rs',
};

export function normalizeCodeLang(raw = '') {
  const s = String(raw || '').trim().toLowerCase();
  if (s === 'py' || s === 'python3') return 'python';
  if (s === 'c++' || s === 'cc' || s === 'cxx') return 'cpp';
  if (s === 'js' || s === 'node') return 'javascript';
  if (s === 'ts') return 'typescript';
  if (['python', 'cpp', 'c', 'java', 'javascript', 'typescript', 'sql', 'go', 'rust'].includes(s)) return s;
  return 'python';
}

export function inferCodeLangFromText(rawText = '') {
  const txt = String(rawText || '');
  if (/\bSELECT\b|\bFROM\b|\bSQL\b/i.test(txt)) return 'sql';
  if (/\bC\+\+|vector<|std::/i.test(txt)) return 'cpp';
  if (/\b#include\b|\bC语言|指针|缓冲区|环形缓冲|STM32|GPIO|单片机/i.test(txt)) return 'c';
  if (/\bJavaScript|\bJS\b|Node\.js|网页脚本|闭包|Promise|const\s+\w+\s*=/i.test(txt)) return 'javascript';
  return 'python';
}

export function defaultStarterCodeForLang(lang = 'python', { forInline = false } = {}) {
  const norm = normalizeCodeLang(lang);
  if (norm === 'javascript') {
    return '// 轻量 JS 隔离沙箱练习：可修改下方代码并直接运行\nfunction solve(nums) {\n  return nums.reduce((acc, x) => acc + x, 0);\n}\nconsole.log("输出:", solve([1, 2, 3, 4]));\n';
  }
  if (norm === 'sql') {
    return forInline
      ? '-- SQL 随堂练习（内置 students / courses / scores 示例表）\nSELECT s.name, ROUND(AVG(sc.score), 1) AS avg_score\nFROM students s JOIN scores sc ON s.id = sc.student_id\nGROUP BY s.id ORDER BY avg_score DESC;\n'
      : '-- 在此编写 SQL 查询并运行验证\nSELECT 1;\n';
  }
  if (norm === 'cpp') {
    return '#include <iostream>\n#include <vector>\nusing namespace std;\n\nint main() {\n    vector<int> nums = {2, 7, 11, 15};\n    cout << "size = " << nums.size() << "\\n";\n    return 0;\n}\n';
  }
  if (norm === 'c') {
    return '#include <stdio.h>\n\nint main(void) {\n    int a = 3, b = 4;\n    printf("sum = %d\\n", a + b);\n    return 0;\n}\n';
  }
  return forInline
    ? '# 随堂代码练习：可直接修改并运行检验\ndef solve(nums):\n    return sorted(nums)\n\nprint("输出:", solve([5, 2, 8, 1]))\n'
    : '# TODO: 根据上方题面编写并运行你的解答代码\ndef solve():\n    pass\n\nif __name__ == "__main__":\n    solve()\n';
}

export function buildExercisePath(title = '', lang = 'python', id = '') {
  const normLang = normalizeCodeLang(lang);
  const ext = LANG_EXT_MAP[normLang] || '.py';
  const slug =
    String(id || title || 'exercise')
      .toLowerCase()
      .replace(/[^a-z0-9_]+/g, '_')
      .replace(/^_+|_+$/g, '')
      .slice(0, 28) || 'exercise';
  return `practice/${slug}${ext}`;
}

/**
 * 从后端题库拉取编程类题目并标准化为同一套「一面一题」练习页结构
 */
export async function loadQuestionBankCodeExercises() {
  if (isMobileUnconfigured()) return [];
  try {
    const sets = await api.get('/api/learn/sets').catch(() => []);
    if (!Array.isArray(sets) || !sets.length) return [];
    const codeRe = /代码|编程|实现|函数|算法|Python|C\+\+|C语言|SQL|数据结构|链表|二叉树|图|排序|动态规划|指针|缓冲区|递归|复杂度|BFS|DFS|SELECT|def\s+|int\s+main/i;
    const pickedSets = sets.filter((s) => codeRe.test(`${s.name || ''} ${s.description || ''}`)).slice(0, 3);
    const out = [];
    for (const s of pickedSets) {
      const detail = await api.get(`/api/learn/sets/${encodeURIComponent(s.id)}`).catch(() => null);
      const qs = Array.isArray(detail?.questions) ? detail.questions : [];
      for (const q of qs.slice(0, 8)) {
        const stem = String(q.stem || '').trim();
        if (!stem || !codeRe.test(`${stem} ${s.name || ''}`)) continue;
        const lang = inferCodeLangFromText(stem);
        const codeMatch = stem.match(/```([a-zA-Z0-9+#-]*)\s*\n([\s\S]*?)```/);
        const starterCode = codeMatch
          ? codeMatch[2].trim() + '\n'
          : defaultStarterCodeForLang(lang);
        out.push({
          id: `bank:${q.id}`,
          title: (q.concept || s.name || '题库代码练习').slice(0, 26),
          subject: s.name || '题库习题',
          lang: codeMatch?.[1] ? normalizeCodeLang(codeMatch[1]) : lang,
          path: buildExercisePath(q.concept || q.id, lang, `q_${q.id}`),
          stem: stem.replace(/```[\s\S]*?```/g, '').trim().slice(0, 460) || stem.slice(0, 460),
          ioExample: q.answer ? `参考核对点：${String(q.answer).slice(0, 120)}` : '',
          hint: q.explanation ? String(q.explanation).slice(0, 180) : '',
          starterCode,
          stdin: '',
          fromBank: true,
        });
      }
    }
    return out;
  } catch {
    return [];
  }
}

/**
 * 识别对话/讲解是否已进入「需要动手写代码做练习」的节点：
 * 命中时提取题面、语言与起步代码，供聊天工作台自动弹出代码练习层。
 */
export function detectCodePracticeNeed(assistantText = '', userText = '', sessionTitle = '') {
  const ai = String(assistantText || '').trim();
  if (!ai || ai.length < 24) return null;

  // 显式代码练习指令/引导语识别
  const explicitPracticeRe =
    /(?:动手写(?:一下|一段)?代码|请你(?:试着|动手|尝试)?(?:编写|实现|写出|补全|完成)[\s\S]{0,18}(?:代码|函数|程序|算法|SQL|接口|类|循环|查询)|代码练习(?:题)?[:：]|编程(?:小)?练习[:：]|现在轮到你(?:来)?写(?:代码|函数|实现)|请在(?:右侧|下方)?代码(?:练习器|编辑器)中(?:完成|补全|实现)|尝试补全下面(?:的)?代码)/i;
  const todoCodeRe = /```(python|py|cpp|c\+\+|c|java|javascript|js|typescript|ts|sql|go|rust)\s*\n([\s\S]*?)```/i;
  const codeBlock = ai.match(todoCodeRe);
  const hasTodoSkeleton = Boolean(codeBlock && /(?:TODO|请补全|在此实现|填写你的代码|Your code here|\bpass\s*$)/im.test(codeBlock[2]));

  const hasPracticeTrigger = explicitPracticeRe.test(ai) || (hasTodoSkeleton && /(?:练习|实现|补全|试试|作业|题目|挑战|写一个)/i.test(ai));
  if (!hasPracticeTrigger) return null;

  // 提取题面段落
  const lang = codeBlock?.[1] ? normalizeCodeLang(codeBlock[1]) : inferCodeLangFromText(`${ai} ${userText}`);

  const headingMatch = ai.match(/(?:^|\n)#{1,4}\s*([^\n]{3,36})/);
  const triggerLine = ai
    .split(/\n+/)
    .map((l) => l.replace(/^[#>*\-\d.\s]+/, '').trim())
    .find((l) => explicitPracticeRe.test(l) || /(?:练习|实现|编写|补全)/.test(l));

  const title = (headingMatch?.[1] || sessionTitle || '随堂代码练习')
    .replace(/[*`#]+/g, '')
    .trim()
    .slice(0, 28);

  const plainBody = ai
    .replace(/```[\s\S]*?```/g, '')
    .replace(/^#{1,4}\s*[^\n]*\n+/m, '')
    .replace(/^#{1,4}\s*/gm, '')
    .replace(/[`*]+/g, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
  const stem = (triggerLine && plainBody.length > 260 ? `${triggerLine}\n${plainBody.slice(0, 240)}` : plainBody.slice(0, 320)).trim();

  const starterCode = codeBlock?.[2] ? `${codeBlock[2].trim()}\n` : defaultStarterCodeForLang(lang);

  return {
    id: `chat-ex-${Date.now().toString(36)}`,
    title,
    subject: '对话随堂写码',
    lang,
    path: buildExercisePath(title, lang, `chat_${Date.now().toString(36).slice(-4)}`),
    stem: stem || '根据当前对话节点的要求，在下方编辑器完成代码实现并运行验证。',
    ioExample: '',
    hint: '写完点上方 ▷ 运行代码 就能验证输出，或者点 请 AI 审阅辅导 让导师结合运行结果逐行帮你看看。',
    starterCode,
    stdin: '',
    autoTriggered: true,
    triggerReason: triggerLine ? triggerLine.slice(0, 36) : '对话进入写码练习节点',
  };
}

/**
 * 识别编程相关对话回复，供消息流内原地挂出可折叠展开的代码练习卡：
 * - 命中显式代码练习引导、含可运行代码围栏（JS/Python/C++/C/SQL/Java/Go/Rust），或用户明确问及编程实现时返回练习卡结构；
 * - 日常闲聊或纯非编程学科问答返回 null，不打扰消息流。
 */
export function detectInlineCodeCard(assistantText = '', userText = '', sessionTitle = '') {
  const ai = String(assistantText || '').trim();
  if (!ai || ai.length < 18) return null;

  const explicit = detectCodePracticeNeed(ai, userText, sessionTitle);
  if (explicit) {
    return {
      ...explicit,
      isLightweightWeb: explicit.lang === 'javascript',
    };
  }

  const fenceRe = /```(python|py|cpp|c\+\+|c|java|javascript|js|typescript|ts|sql|go|rust)[ \t]*\r?\n([\s\S]*?)```/gi;
  let lastFence = null;
  let m;
  while ((m = fenceRe.exec(ai)) !== null) {
    const body = String(m[2] || '').trim();
    if (body.length >= 8) {
      lastFence = { rawLang: m[1], body };
    }
  }

  const uText = String(userText || '').trim();
  // 收紧无代码围栏时的触发条件：仅当本轮用户提问显式要求写代码/编程实现，绝不因纯系统原理或“排错”二字强挂无关 def solve 模板
  const isProgrammingIntent =
    /(?:写(?:一段|个)?代码|代码练习|动手写(?:代码|程序)|函数实现|算法实现|写一个.{0,12}(?:函数|脚本|sql|查询语句|程序|类)|出(?:一)?道(?:编程|代码|算法)题|帮我写(?:一段|个)?(?:python|c\+\+|c语言|js|javascript|sql))/i.test(
      uText
    );

  if (!lastFence && !isProgrammingIntent) return null;

  const lang = lastFence ? normalizeCodeLang(lastFence.rawLang) : inferCodeLangFromText(`${ai} ${uText}`);

  const headingMatch = ai.match(/(?:^|\n)#{1,4}\s*([^\n]{2,36})/);
  const userTopicFallback = uText
    .replace(/[\r\n#>*`\[\]]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 24);
  const cleanTitle = (headingMatch?.[1] || userTopicFallback || sessionTitle || '随堂代码练习')
    .replace(/[*`#「」]+/g, '')
    .trim()
    .slice(0, 28);

  const starterCode = lastFence ? `${lastFence.body}\n` : defaultStarterCodeForLang(lang, { forInline: true });
  const plainSummary = ai
    .replace(/```[\s\S]*?```/g, '')
    .replace(/^[#>*\-\s]+/gm, '')
    .replace(/[*`]+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 140);

  return {
    id: `inline-ex-${lang}-${cleanTitle.slice(0, 12)}`,
    title: cleanTitle || '随堂代码练习',
    subject: '消息流随堂写码',
    lang,
    path: buildExercisePath(cleanTitle, lang, `inline_${lang}`),
    stem: plainSummary || '点开后可直接改写代码并实跑验证，也可点击“请 AI 逐行批改”获取诊断反馈。',
    ioExample: '',
    hint:
      lang === 'javascript'
        ? 'JavaScript 可在浏览器隔离沙箱（sandbox iframe）内直接安全运行，无需连接电脑。'
        : '电脑端或已配对连电脑的手机可直接安全运行；未连电脑时可切换 JS 隔离沙箱试跑或点“请 AI 逐行批改”。',
    starterCode,
    stdin: '',
    isLightweightWeb: lang === 'javascript',
    autoTriggered: true,
  };
}
