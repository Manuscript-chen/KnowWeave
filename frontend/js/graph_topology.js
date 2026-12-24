/* 知络 KnowWeave · 知识网三级拓扑投影、Obsidian 查询语法解析、分组着色与局部方向邻域内核（纯函数无 DOM 依赖） */

export const MINERAL_GROUP_PALETTE = [
  { key: 'amber', label: '琥珀墨', light: '#9A521E', dark: '#DFA05B' },
  { key: 'indigo', label: '黛青', light: '#3B52A4', dark: '#8BA1F2' },
  { key: 'emerald', label: '松绿', light: '#1F6E54', dark: '#4CC39B' },
  { key: 'cyan', label: '青瓷', light: '#186980', dark: '#52C1DE' },
  { key: 'violet', label: '绛紫', light: '#6E42A8', dark: '#B28DF0' },
  { key: 'rose', label: '丹红', light: '#B83B33', dark: '#E87B74' },
  { key: 'graphite', label: '石墨', light: '#434A54', dark: '#A0AAB8' },
];

export const AUTO_FULL_NOTE_LIMIT = 120;

export function subjectHubId(subject) {
  return `subj_${String(subject || '未分类').trim() || '未分类'}`;
}

const _SUBJECT_ALIAS_EXACT = {
  'mysql与redis': '数据库与缓存',
  'mysql与redis缓存': '数据库与缓存',
  'mysql': '数据库与缓存',
  'redis': '数据库与缓存',
  '缓存技术': '数据库与缓存',
  '缓存': '数据库与缓存',
  '数据库': '数据库与缓存',
  '数据库系统': '数据库与缓存',
  '数据库原理': '数据库与缓存',
  '信号采样网课': '信号处理与采样',
  '物联网信号采样': '信号处理与采样',
  '信号采样': '信号处理与采样',
  '信号处理': '信号处理与采样',
  '数字信号处理': '信号处理与采样',
  '信号与系统': '信号处理与采样',
  'dsp': '信号处理与采样',
  'jvm': '后端与分布式系统',
  'jvm调优': '后端与分布式系统',
  'java后端': '后端与分布式系统',
  '后端工程': '后端与分布式系统',
  '后端开发': '后端与分布式系统',
  '分布式系统': '后端与分布式系统',
  '分布式': '后端与分布式系统',
  '高并发': '后端与分布式系统',
  '消息队列': '后端与分布式系统',
  'kafka': '后端与分布式系统',
  '操作系统': '操作系统',
  '操作系统原理': '操作系统',
  '408操作系统': '操作系统',
  'os': '操作系统',
  '计算机组成原理': '计算机组成原理',
  '计算机组成': '计算机组成原理',
  '计组': '计算机组成原理',
  '408计组': '计算机组成原理',
  'coa': '计算机组成原理',
  '数据结构与算法': '数据结构与算法',
  '数据结构与核心算法': '数据结构与算法',
  '数据结构': '数据结构与算法',
  '算法与图论': '数据结构与算法',
  '算法': '数据结构与算法',
  '计算机网络': '计算机网络',
  '计网': '计算机网络',
  '408计网': '计算机网络',
  '数字逻辑电路': '数字逻辑电路',
  '数字电路': '数字逻辑电路',
  '数字逻辑': '数字逻辑电路',
  '数电': '数字逻辑电路',
  '嵌入式系统': '嵌入式系统',
  '嵌入式': '嵌入式系统',
  '嵌入式开发': '嵌入式系统',
  '电子与嵌入式': '嵌入式系统',
  '单片机': '嵌入式系统',
  '模拟电路': '模拟电路',
  '模拟电子': '模拟电路',
  '模电': '模拟电路',
  '高等数学': '高等数学',
  '高数': '高等数学',
  '微积分': '高等数学',
  '线性代数': '线性代数',
  '线代': '线性代数',
  '概率统计': '概率统计',
  '概率论': '概率统计',
  '概率论与数理统计': '概率统计',
  '英语': '英语',
  '考研英语': '英语',
  '政治': '政治',
  '考研政治': '政治',
};

const _GENERIC_SUBJECT_SET = new Set([
  '', '通用', '未分类', '综合', '综合学习', '综合笔记', '其他', '其他主题',
  '学习笔记', '我的笔记', '学习梳理', '核心主线', '进阶路径', '默认', '杂项',
  '草稿', '笔记', '会话', '根目录', '对话摘录', 'general', 'misc', 'other', 'uncategorized', 'notes',
]);

export function normalizeSubjectLabel(raw) {
  let s = String(raw || '').trim();
  if (!s) return '未分类';
  // 去掉末尾括号备注，保留主体学科名
  s = s.replace(/\s*[（(][^）)]*[）)]\s*$/, '').trim();
  const low = s.toLowerCase();
  if (_GENERIC_SUBJECT_SET.has(low)) return '未分类';
  if (_SUBJECT_ALIAS_EXACT[low]) return _SUBJECT_ALIAS_EXACT[low];
  // 文件夹名与学科常见关键词归并（消除 4 学科裂变）
  if (/(?:mysql|redis|sql|innodb|缓存|数据库)/i.test(s)) return '数据库与缓存';
  if (/(?:信号采样|信号处理|傅里叶|采样定理|滤波|频谱|dsp)/i.test(s)) return '信号处理与采样';
  if (/(?:kafka|分布式|限流|熔断|微服务|消息队列|jvm|高并发|后端)/i.test(s)) return '后端与分布式系统';
  if (/(?:数电|数字逻辑|数字电路|触发器|卡诺图)/i.test(s)) return '数字逻辑电路';
  if (/(?:嵌入式|stm32|单片机|rtos|串口|外设)/i.test(s)) return '嵌入式系统';
  if (/(?:操作系统|进程|线程|虚拟内存|页表)/i.test(s)) return '操作系统';
  if (/(?:计算机网络|计网|tcp|http|网络协议)/i.test(s)) return '计算机网络';
  if (/(?:数据结构|算法|二叉树|动态规划|图论)/i.test(s)) return '数据结构与算法';
  return s || '未分类';
}

function _resolveNoteLogicalTs(nt) {
  if (!nt || typeof nt !== 'object') return 0;
  return parseTimestampMs(nt.created) || parseTimestampMs(nt.updated) || parseTimestampMs(nt.mtime);
}

function _resolveConceptLogicalTs(c) {
  if (!c || typeof c !== 'object') return 0;
  return parseTimestampMs(c.created) || parseTimestampMs(c.updated) || parseTimestampMs(c.note_mtime);
}

function _resolveUnresolvedLogicalTs(u, noteTsById) {
  if (!u || typeof u !== 'object') return 0;
  const direct = parseTimestampMs(u.created) || parseTimestampMs(u.updated);
  if (direct) return direct;
  let earliestRef = 0;
  for (const rid of u.referenced_by || []) {
    const rts = noteTsById?.get?.(rid) || 0;
    if (rts && (!earliestRef || rts < earliestRef)) earliestRef = rts;
  }
  return earliestRef || parseTimestampMs(u.mtime);
}

export function parseTimestampMs(val) {
  if (typeof val === 'number' && Number.isFinite(val) && val > 0) {
    return val < 1e11 ? val * 1000 : val;
  }
  if (typeof val === 'string' && val.trim()) {
    const n = Number(val);
    if (Number.isFinite(n) && n > 0) return n < 1e11 ? n * 1000 : n;
    const parsed = Date.parse(val);
    if (Number.isFinite(parsed) && parsed > 0) return parsed;
  }
  return 0;
}

export function isActiveConceptNode(n) {
  if (!n) return false;
  if (n.kind === 'note' || n.source_kind === 'note' || Boolean(n.note_path)) return true;
  if (Number(n.note_count || 0) > 0) return true;
  if (n.status === 'mastered' || n.status === 'learning' || n.status === 'review') return true;
  if (Number(n.mastery || 0) > 0) return true;
  if (Boolean(n.has_active_descendant)) return true;
  return false;
}

/**
 * 解析 Obsidian 风格组合查询：
 * 支持：纯关键词、#标签、tag:xxx、path:目录、subject:学科、file:文件名、is:类型/状态，以及前置 `-` 否定排除。
 */
export function parseGraphQuery(rawQuery) {
  const q = String(rawQuery || '').trim();
  if (!q) return { terms: [], raw: '' };
  const tokens = [];
  const re = /(-?(?:[a-zA-Z]+:)?(?:"[^"]*"|'[^']*'|[^\s]+))/g;
  let m;
  while ((m = re.exec(q)) !== null) {
    let tok = m[1];
    if (!tok) continue;
    let negate = false;
    if (tok.startsWith('-') && tok.length > 1) {
      negate = true;
      tok = tok.slice(1);
    }
    let field = 'any';
    let value = tok;
    const colonIdx = tok.indexOf(':');
    if (colonIdx > 0) {
      const prefix = tok.slice(0, colonIdx).toLowerCase();
      if (['tag', 'tags', 'path', 'folder', 'subject', 'subj', 'file', 'is', 'status'].includes(prefix)) {
        field = prefix === 'tags' ? 'tag' : prefix === 'folder' ? 'path' : prefix === 'subj' ? 'subject' : prefix;
        value = tok.slice(colonIdx + 1);
      }
    } else if (tok.startsWith('#') && tok.length > 1) {
      field = 'tag';
      value = tok.slice(1);
    }
    value = value.replace(/^["']|["']$/g, '').trim();
    if (field === 'tag') value = value.replace(/^#+/, '');
    if (!value) continue;
    tokens.push({ negate, field, value: value.toLowerCase() });
  }
  return { terms: tokens, raw: q };
}

function matchSingleTerm(node, term) {
  const v = term.value;
  const nameL = String(node.name || '').toLowerCase();
  const subjL = String(node.subject || '').toLowerCase();
  const pathL = String(node.note_path || node.path || '').toLowerCase();
  const folderL = String(node.folder || '').toLowerCase();
  const summaryL = String(node.summary || '').toLowerCase();
  const tagsL = (Array.isArray(node.tags) ? node.tags : []).map((t) => String(t || '').replace(/^#+/, '').toLowerCase());
  const aliasesL = (Array.isArray(node.aliases) ? node.aliases : []).map((a) => String(a || '').toLowerCase());
  const role = String(node.nodeRole || node.kind || '').toLowerCase();
  const st = String(node.status || '').toLowerCase();

  if (term.field === 'tag') {
    if (tagsL.some((t) => t === v || t.includes(v))) return true;
    if ((role === 'branch' || role === 'concept' || node.kind === 'concept') && nameL.includes(v)) return true;
    return false;
  }
  if (term.field === 'path') {
    return pathL.includes(v) || folderL.includes(v) || subjL.includes(v);
  }
  if (term.field === 'subject') {
    return subjL.includes(v);
  }
  if (term.field === 'file') {
    return (role === 'note_leaf' || Boolean(pathL)) && (nameL.includes(v) || pathL.includes(v));
  }
  if (term.field === 'status') {
    return st === v || (v === 'unlearned' && st === 'new');
  }
  if (term.field === 'is') {
    if (v === 'note' || v === 'notes') return role === 'note_leaf' || node.kind === 'note_leaf' || Boolean(pathL);
    if (v === 'subject' || v === 'hub') return role === 'subject' || node.kind === 'subject_hub';
    if (v === 'branch' || v === 'tag') return role === 'branch' || Boolean(node.is_tag_branch);
    if (v === 'concept') return role === 'concept' || (node.kind === 'concept' && !node.is_tag_branch);
    if (v === 'unresolved' || v === 'ghost') return role === 'unresolved' || node.kind === 'unresolved';
    if (v === 'idea') return node.kind === 'idea';
    if (v === 'untagged') return (role === 'note_leaf' || node.kind === 'note_leaf') && !node.has_knowledge_tags;
    return st === v;
  }
  return (
    nameL.includes(v) ||
    subjL.includes(v) ||
    pathL.includes(v) ||
    summaryL.includes(v) ||
    tagsL.some((t) => t.includes(v)) ||
    aliasesL.some((a) => a.includes(v))
  );
}

export function matchesGraphQuery(node, parsedQuery) {
  if (!parsedQuery || !parsedQuery.terms || !parsedQuery.terms.length) return true;
  for (let i = 0; i < parsedQuery.terms.length; i++) {
    const term = parsedQuery.terms[i];
    const hit = matchSingleTerm(node, term);
    if (term.negate) {
      if (hit) return false;
    } else if (!hit) {
      return false;
    }
  }
  return true;
}

export function resolveMineralColor(colorKey, isDark) {
  const hit = MINERAL_GROUP_PALETTE.find((p) => p.key === colorKey) || MINERAL_GROUP_PALETTE[0];
  return isDark ? hit.dark : hit.light;
}

export function evaluateGroupColor(node, groups, isDark) {
  if (!Array.isArray(groups) || !groups.length) return null;
  for (let i = 0; i < groups.length; i++) {
    const g = groups[i];
    if (!g || !g.query || !String(g.query).trim()) continue;
    const parsed = g._parsed || (g._parsed = parseGraphQuery(g.query));
    if (parsed.terms.length && matchesGraphQuery(node, parsed)) {
      return resolveMineralColor(g.colorKey, isDark);
    }
  }
  return null;
}

/**
 * 计算局部邻域（支持 1..3 跳与全部/仅入链/仅出链方向）。
 * 对 `part` 边（存储为 child -> parent）视为 parent -> child 向下归属方向，使入链/出链直觉一致。
 */
export function computeLocalNeighborhood(seedId, links, hops = 1, direction = 'both') {
  const visited = new Set();
  if (!seedId) return visited;
  visited.add(seedId);
  let frontier = new Set([seedId]);
  const maxHops = Math.max(1, Math.min(4, Number(hops || 1)));
  for (let step = 0; step < maxHops; step++) {
    const nextF = new Set();
    for (let i = 0; i < links.length; i++) {
      const l = links[i];
      const effSrc = l.type === 'part' ? l.dst : l.src;
      const effDst = l.type === 'part' ? l.src : l.dst;
      if (direction === 'out' || direction === 'both') {
        if (frontier.has(effSrc) && !visited.has(effDst)) {
          visited.add(effDst);
          nextF.add(effDst);
        }
      }
      if (direction === 'in' || direction === 'both') {
        if (frontier.has(effDst) && !visited.has(effSrc)) {
          visited.add(effSrc);
          nextF.add(effSrc);
        }
      }
    }
    if (!nextF.size) break;
    frontier = nextF;
  }
  return visited;
}

/**
 * 将后端 /api/graph 富导出投影为前端渲染用的三级真实拓扑节点与连边。
 */
export function buildGraphProjection(rawData, opts = {}) {
  const raw = rawData || { nodes: [], links: [], subjects: [], note_nodes: [], note_links: [], unresolved_links: [] };
  const rawConcepts = (Array.isArray(raw.nodes) ? raw.nodes : []).filter(
    (n) => n && n.id && String(n.name || '').trim().length > 0
  );
  const rawConceptLinks = Array.isArray(raw.links) ? raw.links : [];
  const rawNoteNodes = (Array.isArray(raw.note_nodes) ? raw.note_nodes : []).filter(
    (nt) => nt && nt.id && String(nt.title || nt.name || nt.path || '').trim().length > 0
  );
  const rawNoteLinks = Array.isArray(raw.note_links) ? raw.note_links : [];
  const rawUnresolved = (Array.isArray(raw.unresolved_links) ? raw.unresolved_links : []).filter(
    (u) => u && u.id && String(u.name || u.target || '').trim().length > 0
  );

  const tierMode = opts.tierMode || 'auto'; // auto | full | branch | notes
  const showUnlearned = Boolean(opts.showUnlearned);
  const showAI = opts.showAI !== false;
  const showSubjectHubsOpt = opts.showSubjectHubs !== false;
  const showNoteNodesOpt = opts.showNoteNodes !== false;
  const perspective = ['concepts', 'notes', 'fused'].includes(opts.perspective)
    ? opts.perspective
    : tierMode === 'notes'
    ? 'notes'
    : !showNoteNodesOpt
    ? 'concepts'
    : 'fused';
  const showUntaggedNotes = opts.showUntaggedNotes !== false;
  const showUnresolved = opts.showUnresolved !== false;
  const showTagsInNotesMode =
    typeof opts.showTagsInNotesMode === 'boolean'
      ? opts.showTagsInNotesMode
      : opts.perspective !== 'notes';
  const collapsedHubSubjects = opts.collapsedHubSubjects instanceof Set ? opts.collapsedHubSubjects : new Set();
  const expandedTagIds = opts.expandedTagIds instanceof Set ? opts.expandedTagIds : new Set();

  // 若旧缓存缺少 note_nodes，则从概念 linked_notes 优雅降级合成
  let normalizedNotes = rawNoteNodes;
  if (!normalizedNotes.length && rawConcepts.length) {
    const byPath = new Map();
    for (const c of rawConcepts) {
      const lns = Array.isArray(c.linked_notes) && c.linked_notes.length
        ? c.linked_notes
        : c.note_path
        ? [{ path: c.note_path, title: c.note_path.split('/').pop().replace(/\.md$/i, ''), mtime: c.note_mtime || 0, tags: c.tags || [] }]
        : [];
      for (const ln of lns) {
        if (!ln?.path) continue;
        const key = String(ln.path).toLowerCase();
        if (!byPath.has(key)) {
          const parts = ln.path.split('/');
          byPath.set(key, {
            id: `note_fallback_${byPath.size}_${ln.path}`,
            path: ln.path,
            title: ln.title || parts[parts.length - 1].replace(/\.md$/i, ''),
            folder: parts.length > 1 ? parts.slice(0, -1).join('/') : '',
            subject: normalizeSubjectLabel(c.subject),
            status: c.status || 'learning',
            mastery: Number(c.mastery || 0),
            mtime: Number(ln.mtime || c.note_mtime || 0),
            tags: Array.isArray(ln.tags) ? ln.tags : [],
            headings: [],
            concept_ids: [c.id],
            has_knowledge_tags: true,
          });
        } else {
          const ex = byPath.get(key);
          if (!ex.concept_ids.includes(c.id)) ex.concept_ids.push(c.id);
        }
      }
    }
    normalizedNotes = Array.from(byPath.values());
  }

  const keptNotesPool = showUntaggedNotes
    ? normalizedNotes
    : normalizedNotes.filter((nt) => nt.has_knowledge_tags || (Array.isArray(nt.concept_ids) && nt.concept_ids.length > 0));

  const effectiveTier =
    perspective === 'notes'
      ? 'notes'
      : tierMode === 'auto'
      ? keptNotesPool.length <= AUTO_FULL_NOTE_LIMIT
        ? 'full'
        : 'branch'
      : tierMode;

  const activeDirectIds = new Set(rawConcepts.filter((n) => isActiveConceptNode(n)).map((n) => n.id));
  const pendingRaw = rawConcepts.filter((n) => n.kind !== 'idea' && !activeDirectIds.has(n.id));
  const hiddenUnlearnedCount = pendingRaw.length;

  let keptConcepts;
  if (showUnlearned) {
    keptConcepts = rawConcepts;
  } else {
    const connectedIdeaIds = new Set();
    for (const l of rawConceptLinks) {
      if (activeDirectIds.has(l.src)) connectedIdeaIds.add(l.dst);
      if (activeDirectIds.has(l.dst)) connectedIdeaIds.add(l.src);
    }
    keptConcepts = rawConcepts.filter((n) => activeDirectIds.has(n.id) || (n.kind === 'idea' && connectedIdeaIds.has(n.id)));
  }
  const keptConceptIdSet = new Set(keptConcepts.map((c) => c.id));
  const keptConceptById = new Map(keptConcepts.map((c) => [c.id, c]));
  const noteLogicalTsById = new Map();
  for (const nt of keptNotesPool) {
    if (nt?.id) noteLogicalTsById.set(nt.id, _resolveNoteLogicalTs(nt));
  }
  const resolveNoteSubject = (nt) => {
    const rawSubj = normalizeSubjectLabel(nt?.subject || nt?.folder || '');
    if (rawSubj !== '未分类') return rawSubj;
    for (const cid of nt?.concept_ids || []) {
      const c = keptConceptById.get(cid);
      const cs = normalizeSubjectLabel(c?.subject);
      if (cs && cs !== '未分类') return cs;
    }
    return rawSubj;
  };

  const outNodes = [];
  const outLinks = [];
  const addedNodeIds = new Set();
  const seenEdgeKeys = new Set();
  const pushEdge = (edge) => {
    if (!edge || !edge.src || !edge.dst || edge.src === edge.dst) return;
    if (!addedNodeIds.has(edge.src) || !addedNodeIds.has(edge.dst)) return;
    const key = `${edge.src}->${edge.dst}|${edge.type}`;
    if (seenEdgeKeys.has(key)) return;
    seenEdgeKeys.add(key);
    outLinks.push(edge);
  };

  // ==================== 模式 A：纯笔记双链模式（Obsidian 原生视图） ====================
  if (effectiveTier === 'notes') {
    for (const nt of keptNotesPool) {
      const subj = resolveNoteSubject(nt);
      const ntName = String(nt.title || nt.name || nt.path || '').trim();
      if (!ntName) continue;
      outNodes.push({
        id: nt.id,
        name: ntName,
        subject: subj,
        kind: 'note_leaf',
        tier: 3,
        nodeRole: 'note_leaf',
        status: nt.status || 'learning',
        mastery: Number(nt.mastery || 0),
        importance: 0.55,
        summary: `笔记：${nt.path}`,
        note_path: nt.path,
        path: nt.path,
        folder: nt.folder || '',
        tags: nt.tags || [],
        headings: nt.headings || [],
        concept_ids: nt.concept_ids || [],
        has_knowledge_tags: Boolean(nt.has_knowledge_tags),
        source_kind: 'note',
        note_mtime: Number(nt.mtime || 0),
        ts: _resolveNoteLogicalTs(nt),
      });
      addedNodeIds.add(nt.id);
    }

    if (showTagsInNotesMode) {
      const usedConceptIds = new Set();
      for (const nt of keptNotesPool) {
        for (const cid of nt.concept_ids || []) {
          if (keptConceptIdSet.has(cid)) usedConceptIds.add(cid);
        }
      }
      for (const cid of usedConceptIds) {
        const c = keptConceptById.get(cid);
        if (!c) continue;
        outNodes.push({
          ...c,
          subject: normalizeSubjectLabel(c.subject),
          tier: 2,
          nodeRole: c.is_tag_branch ? 'branch' : 'concept',
          ts: _resolveConceptLogicalTs(c),
        });
        addedNodeIds.add(c.id);
      }
      for (const nt of keptNotesPool) {
        for (const cid of nt.concept_ids || []) {
          if (addedNodeIds.has(cid)) {
            pushEdge({
              id: `tn_${cid}_${nt.id}`,
              src: cid,
              dst: nt.id,
              type: 'tag_note',
              confirmed: true,
              reason: `标签挂载 · #${keptConceptById.get(cid)?.name || ''}`,
            });
          }
        }
      }
    } else if (keptNotesPool.length > 1) {
      // 解耦纯笔记网：不混入学习概念节点，按最具体的知识 #Tag 将同专题笔记以星型锚点紧致聚合（忽略过于宽泛的单段学科大标签，避免串成杂乱长链）
      const tagBuckets = new Map();
      for (const nt of keptNotesPool) {
        const seenKeys = new Set();
        for (const rawTag of nt.tags || []) {
          const cleanTag = String(rawTag || '').trim().replace(/^#+/, '');
          if (!cleanTag) continue;
          const segs = cleanTag.split('/').map((s) => s.trim()).filter(Boolean);
          // 若笔记已有更细的「学科/分支」多级标签，跳过纯单段宽泛学科名，避免全学科 20 篇笔记硬连成毛线团
          if (segs.length === 1 && (nt.tags || []).length > 1 && normalizeSubjectLabel(segs[0]) !== '未分类') {
            continue;
          }
          const k = (segs.length >= 2 ? segs.slice(0, 2).join('/') : cleanTag).toLowerCase();
          if (seenKeys.has(k)) continue;
          seenKeys.add(k);
          if (!tagBuckets.has(k)) tagBuckets.set(k, { label: segs.length >= 2 ? segs.slice(-1)[0] : cleanTag, noteIds: [] });
          tagBuckets.get(k).noteIds.push(nt.id);
        }
      }
      for (const { label, noteIds } of tagBuckets.values()) {
        if (noteIds.length < 2 || noteIds.length > 14) continue;
        if (noteIds.length <= 4) {
          for (let i = 0; i < noteIds.length; i++) {
            for (let j = i + 1; j < noteIds.length; j++) {
              pushEdge({
                id: `nt_tag_${label}_${noteIds[i]}_${noteIds[j]}`,
                src: noteIds[i],
                dst: noteIds[j],
                type: 'relates',
                confirmed: true,
                reason: `同专题标签 · #${label}`,
              });
            }
          }
        } else {
          const hubNoteId = noteIds[0];
          for (let i = 1; i < noteIds.length; i++) {
            pushEdge({
              id: `nt_tag_${label}_${hubNoteId}_${noteIds[i]}`,
              src: hubNoteId,
              dst: noteIds[i],
              type: 'relates',
              confirmed: true,
              reason: `同专题标签 · #${label}`,
            });
          }
        }
      }
    }

    if (showUnresolved) {
      for (const u of rawUnresolved) {
        const hasVisibleRef = (u.referenced_by || []).some((rid) => addedNodeIds.has(rid));
        if (!hasVisibleRef) continue;
        outNodes.push({
          id: u.id,
          name: u.name,
          subject: normalizeSubjectLabel(u.subject),
          kind: 'unresolved',
          tier: 3,
          nodeRole: 'unresolved',
          status: 'new',
          mastery: 0,
          importance: 0.25,
          summary: `尚未创建的双链目标 [[${u.target || u.name}]]（被 ${u.ref_count || 1} 篇笔记引用）`,
          target: u.target || u.name,
          folder_hint: u.folder_hint || '',
          ref_count: Number(u.ref_count || 1),
          referenced_by: u.referenced_by || [],
          ts: _resolveUnresolvedLogicalTs(u, noteLogicalTsById),
        });
        addedNodeIds.add(u.id);
      }
    }

    for (const nl of rawNoteLinks) {
      if (nl.unresolved && !showUnresolved) continue;
      pushEdge({
        id: nl.id,
        src: nl.src,
        dst: nl.dst,
        type: nl.unresolved ? 'unresolved_link' : 'note_wikilink',
        confirmed: true,
        order_idx: nl.order_idx,
        has_note_link: !nl.unresolved,
        reason: nl.unresolved ? `待创建双链 [[${nl.target}]]` : `笔记双链 [[${nl.target}]]`,
      });
    }

    return {
      nodes: outNodes,
      links: outLinks,
      perspective: 'notes',
      effectiveTier,
      hiddenUnlearnedCount,
      totalNoteCount: normalizedNotes.length,
      keptNoteCount: keptNotesPool.length,
      unresolvedCount: rawUnresolved.length,
      subjectNames: [...new Set(outNodes.map((n) => n.subject || '未分类'))],
    };
  }

  // ==================== 模式 B：三级真实拓扑（L1 学科总节点 → L2 分支 Tag/概念 → L3 具体笔记；或解耦纯学习概念网） ====================
  const showHubs = showSubjectHubsOpt;
  const includeNotes = perspective === 'concepts' ? false : showNoteNodesOpt;
  const includeAllLeaves = includeNotes && (perspective === 'fused' ? effectiveTier === 'full' : effectiveTier === 'full');

  // 先确定哪些 L3 笔记叶节点可见（全量展开 or 分支懒展开；解耦学习概念网不含笔记叶节点）
  // 对未写显式 #Tag 但标题/路径与已学概念匹配的笔记，自动建立概念↔笔记双向桥接，确保「概念×笔记融合」中每篇相关笔记都能精准挂载到对应概念上
  const conceptIdsByPathCi = new Map();
  const conceptIdByNameCi = new Map();
  for (const c of keptConcepts) {
    if (!c || c.kind === 'idea') continue;
    const cn = String(c.name || '').trim().toLowerCase();
    if (cn && !conceptIdByNameCi.has(cn)) conceptIdByNameCi.set(cn, c.id);
    for (const al of c.aliases || []) {
      const ak = String(al || '').trim().toLowerCase();
      if (ak && !conceptIdByNameCi.has(ak)) conceptIdByNameCi.set(ak, c.id);
    }
    const paths = [];
    if (c.note_path) paths.push(c.note_path);
    for (const ln of c.linked_notes || []) {
      if (ln?.path) paths.push(ln.path);
    }
    for (const p of paths) {
      const pk = String(p || '').trim().toLowerCase();
      if (!pk) continue;
      if (!conceptIdsByPathCi.has(pk)) conceptIdsByPathCi.set(pk, []);
      const arr = conceptIdsByPathCi.get(pk);
      if (!arr.includes(c.id)) arr.push(c.id);
    }
  }

  const visibleNotes = [];
  if (includeNotes) {
    for (const nt of keptNotesPool) {
      const mergedCids = [...(nt.concept_ids || [])];
      const pk = String(nt.path || '').trim().toLowerCase();
      if (pk && conceptIdsByPathCi.has(pk)) {
        for (const cid of conceptIdsByPathCi.get(pk)) {
          if (!mergedCids.includes(cid)) mergedCids.push(cid);
        }
      }
      if (!mergedCids.length) {
        const titleKey = String(nt.title || nt.name || '').trim().toLowerCase();
        const byTitle = titleKey ? conceptIdByNameCi.get(titleKey) : null;
        if (byTitle) mergedCids.push(byTitle);
      }
      const boundInKept = mergedCids.filter((cid) => keptConceptIdSet.has(cid));
      const subj = resolveNoteSubject(nt);
      if (collapsedHubSubjects.has(subj)) continue;
      if (includeAllLeaves) {
        visibleNotes.push({ nt, boundInKept, subj });
      } else {
        const hitExpandedTag = boundInKept.some((cid) => expandedTagIds.has(cid));
        const hitExpandedSubj = !boundInKept.length && expandedTagIds.has(subjectHubId(subj));
        if (hitExpandedTag || hitExpandedSubj) {
          visibleNotes.push({ nt, boundInKept, subj });
        }
      }
    }
  }
  const visibleNoteIds = new Set(visibleNotes.map((x) => x.nt.id));

  // 统计每个学科的概念数、笔记数、掌握度（用于合成 L1 学科总节点）
  const subjStats = new Map();
  const ensureSubjStat = (subj) => {
    const key = normalizeSubjectLabel(subj);
    if (!subjStats.has(key)) {
      subjStats.set(key, {
        subject: key,
        conceptIds: [],
        mastered: 0,
        learning: 0,
        masterySum: 0,
        notePaths: new Set(),
        untaggedNoteCount: 0,
        earliestTs: 0,
      });
    }
    return subjStats.get(key);
  };

  for (const c of keptConcepts) {
    if (c.kind === 'idea') continue;
    const st = ensureSubjStat(c.subject);
    st.conceptIds.push(c.id);
    const m = Number(c.mastery || 0);
    st.masterySum += m;
    if (c.status === 'mastered' || m >= 0.8) st.mastered += 1;
    else if (c.status === 'learning' || c.status === 'review' || m > 0) st.learning += 1;
    for (const ln of c.linked_notes || []) {
      if (ln?.path) st.notePaths.add(ln.path);
    }
    const ts = _resolveConceptLogicalTs(c);
    if (ts && (!st.earliestTs || ts < st.earliestTs)) st.earliestTs = ts;
  }
  if (includeNotes) {
    for (const nt of keptNotesPool) {
      const st = ensureSubjStat(resolveNoteSubject(nt));
      st.notePaths.add(nt.path);
      if (!nt.has_knowledge_tags) st.untaggedNoteCount += 1;
      const ts = _resolveNoteLogicalTs(nt);
      if (ts && (!st.earliestTs || ts < st.earliestTs)) st.earliestTs = ts;
    }
  }

  // 1) 写入 L1 学科总节点
  if (showHubs) {
    for (const [subj, st] of subjStats.entries()) {
      const hid = subjectHubId(subj);
      const cTotal = st.conceptIds.length;
      const avgM = cTotal ? st.masterySum / cTotal : 0;
      const hubStatus =
        cTotal > 0 && st.mastered === cTotal
          ? 'mastered'
          : st.mastered > 0 || st.learning > 0 || st.notePaths.size > 0
          ? 'learning'
          : 'new';
      outNodes.push({
        id: hid,
        name: subj,
        subject: subj,
        kind: 'subject_hub',
        tier: 1,
        nodeRole: 'subject',
        status: hubStatus,
        mastery: Number(avgM.toFixed(3)),
        importance: 1.0,
        summary: `${subj} · ${cTotal} 个分支与概念 · ${st.notePaths.size} 篇笔记`,
        _subjectTotal: cTotal + st.untaggedNoteCount,
        _subjectConceptCount: cTotal,
        _subjectNoteCount: st.notePaths.size,
        _subjectUntaggedCount: st.untaggedNoteCount,
        _subjectMastered: st.mastered,
        _subjectLearning: st.learning,
        _isCollapsedHub: collapsedHubSubjects.has(subj),
        _isSubjectHub: true,
        ts: st.earliestTs,
      });
      addedNodeIds.add(hid);
    }
  }

  // 2) 写入 L2 分支 Tag 与原子概念节点（折叠学科时隐藏该学科下属节点）
  for (const c of keptConcepts) {
    const subj = normalizeSubjectLabel(c.subject);
    if (c.kind !== 'idea' && showHubs && collapsedHubSubjects.has(subj)) continue;
    outNodes.push({
      ...c,
      subject: subj,
      tier: 2,
      nodeRole: c.kind === 'idea' ? 'idea' : c.is_tag_branch ? 'branch' : 'concept',
      _notesExpanded: includeAllLeaves || expandedTagIds.has(c.id),
      ts: _resolveConceptLogicalTs(c),
    });
    addedNodeIds.add(c.id);
  }

  // 3) 写入 L3 具体笔记叶节点
  for (const { nt, boundInKept, subj } of visibleNotes) {
    outNodes.push({
      id: nt.id,
      name: nt.title,
      subject: subj,
      kind: 'note_leaf',
      tier: 3,
      nodeRole: 'note_leaf',
      status: nt.status || 'learning',
      mastery: Number(nt.mastery || 0),
      importance: 0.45,
      summary: `笔记文件：${nt.path}`,
      note_path: nt.path,
      path: nt.path,
      folder: nt.folder || '',
      tags: nt.tags || [],
      headings: nt.headings || [],
      concept_ids: boundInKept.length ? boundInKept : (nt.concept_ids || []),
      has_knowledge_tags: Boolean(nt.has_knowledge_tags || boundInKept.length > 0),
      source_kind: 'note',
      note_mtime: Number(nt.mtime || 0),
      ts: _resolveNoteLogicalTs(nt),
    });
    addedNodeIds.add(nt.id);
  }

  // 4) 写入 L3 未创建双链占位节点
  if (showUnresolved && visibleNoteIds.size > 0) {
    for (const u of rawUnresolved) {
      const refs = (u.referenced_by || []).filter((rid) => visibleNoteIds.has(rid));
      if (!refs.length) continue;
      outNodes.push({
        id: u.id,
        name: u.name,
        subject: normalizeSubjectLabel(u.subject),
        kind: 'unresolved',
        tier: 3,
        nodeRole: 'unresolved',
        status: 'new',
        mastery: 0,
        importance: 0.25,
        summary: `待创建双链 [[${u.target || u.name}]]（被 ${u.ref_count || refs.length} 篇笔记引用）`,
        target: u.target || u.name,
        folder_hint: u.folder_hint || '',
        ref_count: Number(u.ref_count || refs.length),
        referenced_by: refs,
        ts: _resolveUnresolvedLogicalTs(u, noteLogicalTsById),
      });
      addedNodeIds.add(u.id);
    }
  }

  // 5) 组装 L2 概念间边（当 L3 笔记叶已展开时，避免重复的 note_link 概念投影边，保留语义边与 part 层级边）
  const hasSameSubjectPartParent = new Set();
  for (const l of rawConceptLinks) {
    if (!l.confirmed && !showAI) continue;
    if (!addedNodeIds.has(l.src) || !addedNodeIds.has(l.dst)) continue;
    if (l.type === 'part') {
      const cs = keptConceptById.get(l.src);
      const cp = keptConceptById.get(l.dst);
      if (cs && cp && normalizeSubjectLabel(cs.subject) === normalizeSubjectLabel(cp.subject)) {
        hasSameSubjectPartParent.add(l.src);
      }
    }
    if (includeAllLeaves && l.type === 'note_link') continue;
    pushEdge({ ...l });
  }

  // 6) L1 学科总节点 → 顶层分支/概念（无同学科 part 父节点者）
  if (showHubs) {
    for (const c of keptConcepts) {
      if (c.kind === 'idea' || !addedNodeIds.has(c.id)) continue;
      if (hasSameSubjectPartParent.has(c.id)) continue;
      const subj = normalizeSubjectLabel(c.subject);
      const hid = subjectHubId(subj);
      pushEdge({
        id: `sc_${hid}_${c.id}`,
        src: hid,
        dst: c.id,
        type: 'subj_contains',
        confirmed: true,
        reason: `归属学科“${subj}”`,
      });
    }
  }

  // 7) L2 标签/概念 → L3 笔记叶节点（无 Tag 笔记直接挂在 L1 学科总节点下）
  for (const { nt, boundInKept, subj } of visibleNotes) {
    const visibleParents = boundInKept.filter((cid) => addedNodeIds.has(cid));
    if (visibleParents.length) {
      for (const cid of visibleParents) {
        pushEdge({
          id: `tn_${cid}_${nt.id}`,
          src: cid,
          dst: nt.id,
          type: 'tag_note',
          confirmed: true,
          reason: `挂载于 #${keptConceptById.get(cid)?.name || ''}`,
        });
      }
    } else if (showHubs) {
      const hid = subjectHubId(subj);
      pushEdge({
        id: `sn_${hid}_${nt.id}`,
        src: hid,
        dst: nt.id,
        type: 'subj_contains',
        confirmed: true,
        reason: `学科目录笔记 · ${subj}`,
      });
    }
  }

  // 8) L3 笔记间 [[双链]] 与未创建双链边
  if (visibleNoteIds.size > 0) {
    for (const nl of rawNoteLinks) {
      if (nl.unresolved && !showUnresolved) continue;
      if (!addedNodeIds.has(nl.src) || !addedNodeIds.has(nl.dst)) continue;
      pushEdge({
        id: nl.id,
        src: nl.src,
        dst: nl.dst,
        type: nl.unresolved ? 'unresolved_link' : 'note_wikilink',
        confirmed: true,
        order_idx: nl.order_idx,
        has_note_link: !nl.unresolved,
        reason: nl.unresolved ? `待创建双链 [[${nl.target}]]` : `笔记双链 [[${nl.target}]]`,
      });
    }
  }

  return {
    nodes: outNodes,
    links: outLinks,
    perspective,
    effectiveTier,
    hiddenUnlearnedCount,
    totalNoteCount: normalizedNotes.length,
    keptNoteCount: keptNotesPool.length,
    unresolvedCount: rawUnresolved.length,
    subjectNames: [...subjStats.keys()],
  };
}
