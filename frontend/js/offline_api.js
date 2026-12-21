/* 知络 KnowWeave · 离线只读路由合成深模块（从同步数据包与本地缓存合成 GET 响应） */

const SYNC_BUNDLE_LS_KEY = 'kw_sync_bundle_v1';

export function readSyncedBundleSync() {
  if (typeof window !== 'undefined' && window.__KW_SYNC_BUNDLE__) {
    return window.__KW_SYNC_BUNDLE__;
  }
  try {
    const raw = localStorage.getItem(SYNC_BUNDLE_LS_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function synthesizeOfflineFallback(method, path, { cacheGet, mergeUserPreferencesLww }) {
  if (method !== 'GET') return undefined;
  const cached = cacheGet(path);
  const bundle = readSyncedBundleSync();

  const [pathname, qs = ''] = String(path || '').split('?');
  const params = new URLSearchParams(qs);

  if (bundle) {
    const allNotes = Array.isArray(bundle.notes) ? bundle.notes : [];
    const userNotes = allNotes.filter((n) => !n.is_memory);
    const kbDocs = Array.isArray(bundle.kb_docs) ? bundle.kb_docs : [];
    const memories = Array.isArray(bundle.memories) ? bundle.memories : [];
    const learn = bundle.learn || {};

    if (pathname === '/api/notes/list') {
      return userNotes.map((n) => ({
        path: n.path,
        title: n.title || n.path.split('/').pop().replace(/\.md$/i, ''),
        updated: n.updated || bundle.server_time || '',
        size: n.size || (n.content || '').length,
        tags: n.tags || [],
        offline_synced: true,
      }));
    }
    if (pathname === '/api/notes/read') {
      const target = params.get('path') || '';
      const found = allNotes.find((n) => n.path === target);
      if (found) {
        return {
          path: found.path,
          title: found.title || found.path,
          content: found.content ?? found.body ?? '',
          body: found.body ?? found.content ?? '',
          updated: found.updated || '',
          links: [],
          backlinks: [],
          offline_synced: true,
        };
      }
    }
    if (pathname === '/api/kb') {
      const map = new Map();
      for (const k of Array.isArray(bundle.kbs) ? bundle.kbs : []) {
        if (!k?.id) continue;
        map.set(k.id, {
          id: k.id,
          name: k.name || '参考资料库',
          description: k.description || '从电脑同步到手机里的离线资料',
          doc_count: Number(k.doc_count || 0),
          chunk_count: Number(k.chunk_count || 0),
          total_chars: 0,
          allow_cloud: k.allow_cloud !== false,
        });
      }
      const docCountByKb = new Map();
      const chunkCountByKb = new Map();
      const charsByKb = new Map();
      for (const d of kbDocs) {
        const id = d.kb_id || d.kb_name || 'synced-kb';
        if (!map.has(id)) {
          map.set(id, {
            id,
            name: d.kb_name || '同步过来的参考资料',
            description: '从电脑同步到手机里的离线资料',
            doc_count: 0,
            chunk_count: 0,
            total_chars: 0,
            allow_cloud: true,
          });
        }
        docCountByKb.set(id, (docCountByKb.get(id) || 0) + 1);
        const dc = Number(d.chunk_count || Math.max(1, Math.ceil(Number(d.chars || (d.text || '').length || 0) / 600)));
        chunkCountByKb.set(id, (chunkCountByKb.get(id) || 0) + dc);
        charsByKb.set(id, (charsByKb.get(id) || 0) + Number(d.chars || (d.text || '').length || 0));
      }
      for (const [id, item] of map.entries()) {
        if (docCountByKb.has(id)) {
          item.doc_count = docCountByKb.get(id);
          item.chunk_count = chunkCountByKb.get(id);
          item.total_chars = charsByKb.get(id);
        }
      }
      return [...map.values()];
    }
    if (pathname === '/api/kb/catalog') {
      return [];
    }
    const kbDocsMatch = pathname.match(/^\/api\/kb\/([^/]+)\/(?:docs|documents)$/);
    if (kbDocsMatch) {
      const kid = decodeURIComponent(kbDocsMatch[1]);
      return kbDocs
        .filter((d) => (d.kb_id || d.kb_name || 'synced-kb') === kid)
        .map((d) => {
          const chars = Number(d.chars || (d.text || '').length || 0);
          return {
            id: d.doc_id || d.title,
            title: d.title || '未命名资料',
            source: d.source || 'lan_sync',
            added: d.added || '',
            chars,
            chunk_count: Number(d.chunk_count || Math.max(1, Math.ceil(chars / 600))),
            text: d.text || '',
          };
        });
    }
    if (pathname === '/api/system/preferences') {
      let localP = {};
      try {
        const rawP =
          (window.KnowWeaveNative?.getItem?.('kw_local_prefs_v1') || '') ||
          localStorage.getItem('kw_local_prefs_v1') ||
          '';
        if (rawP) localP = JSON.parse(rawP) || {};
      } catch {}
      return mergeUserPreferencesLww(localP, bundle.user_preferences || {}, { learnProfile: learn.profile });
    }

    if (pathname === '/api/chat/sessions') {
      const wantArchived = params.get('archived') === 'true' || params.get('archived') === '1';
      if (wantArchived) return [];
      const q = (params.get('q') || '').trim().toLowerCase();
      const cachedList = Array.isArray(cacheGet('/api/chat/sessions')) ? cacheGet('/api/chat/sessions') : [];
      const syncedList = Array.isArray(bundle.chat_sessions) ? bundle.chat_sessions : [];
      const byId = new Map();
      for (const s of syncedList) {
        if (s?.id) byId.set(String(s.id), { ...s, messages: undefined });
      }
      for (const s of cachedList) {
        if (!s?.id) continue;
        const prev = byId.get(String(s.id));
        if (!prev || String(s.updated || '') >= String(prev.updated || '')) {
          byId.set(String(s.id), { ...(prev || {}), ...s });
        }
      }
      let merged = [...byId.values()].filter((s) => !s.archived);
      if (q) {
        merged = merged.filter(
          (s) =>
            String(s.title || '').toLowerCase().includes(q) ||
            String(s.topic || '').toLowerCase().includes(q) ||
            String(s.summary || '').toLowerCase().includes(q)
        );
      }
      merged.sort((a, b) => String(b.updated || '').localeCompare(String(a.updated || '')));
      return merged;
    }

    const chatMsgMatch = pathname.match(/^\/api\/chat\/sessions\/([^/]+)\/messages$/);
    if (chatMsgMatch) {
      const sid = decodeURIComponent(chatMsgMatch[1]);
      let localMsgs = [];
      try {
        const rawM =
          (window.KnowWeaveNative?.getItem?.(`kw_local_msgs_v1:${sid}`) || '') ||
          localStorage.getItem(`kw_local_msgs_v1:${sid}`) ||
          '';
        if (rawM) {
          const parsedM = JSON.parse(rawM);
          if (Array.isArray(parsedM?.messages)) localMsgs = parsedM.messages;
        }
      } catch {}
      const syncedSess = (Array.isArray(bundle.chat_sessions) ? bundle.chat_sessions : []).find((s) => String(s?.id) === sid);
      const syncedMsgs = Array.isArray(syncedSess?.messages) ? syncedSess.messages : [];
      const byMid = new Map();
      for (const m of syncedMsgs) if (m?.id) byMid.set(String(m.id), m);
      for (const m of localMsgs) if (m?.id) byMid.set(String(m.id), m);
      const out = [...byMid.values()].sort((a, b) => String(a.created || '').localeCompare(String(b.created || '')));
      if (out.length || syncedSess) return out;
    }

    if (pathname === '/api/learn/profile' && learn.profile) return learn.profile;
    if (pathname === '/api/learn/goals') return Array.isArray(learn.goals) ? learn.goals : [];
    if (pathname === '/api/learn/plan') {
      if (learn.plan && typeof learn.plan === 'object') return learn.plan;
      const goals = Array.isArray(learn.goals) ? learn.goals.filter((g) => g.active !== false) : [];
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      const blocks = [];
      if (cards.length) blocks.push({ kind: 'review', title: `到期闪卡复习 (${Math.min(cards.length, 15)} 张)`, minutes: 15, done: false });
      for (const g of goals.slice(0, 3)) {
        blocks.push({ kind: 'study', title: g.title, minutes: Math.min(30, Number(g.daily_minutes || 25)), done: false });
      }
      return {
        date: new Date().toISOString().slice(0, 10),
        total_minutes: Number(learn.profile?.daily_minutes || 60),
        blocks,
        progress: { done: 0, total: blocks.length, ratio: 0 },
      };
    }
    if (pathname === '/api/learn/cards/due') {
      const lim = Number(params.get('limit') || 50) || 50;
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      return cards.slice(0, lim);
    }
    if (pathname === '/api/learn/recommendations') {
      return Array.isArray(learn.recommendations) ? learn.recommendations : [];
    }
    if (pathname === '/api/learn/parking') {
      return Array.isArray(learn.parking) ? learn.parking : [];
    }
    if (pathname === '/api/learn/report') {
      return learn.report && typeof learn.report === 'object'
        ? learn.report
        : { minutes: 0, attempts: 0, correct: 0, accuracy: null, reviews: 0, wrong: { active: (learn.wrong_book || []).length, graduated: 0 }, daily: [], suggestions: [] };
    }
    if (pathname === '/api/learn/sprint-config') {
      return learn.sprint_config && typeof learn.sprint_config === 'object'
        ? learn.sprint_config
        : { daily_minutes: Number(learn.profile?.daily_minutes || 60), rollover_hour: 0 };
    }
    if (pathname === '/api/learn/adaptive-home' && learn.adaptive_home) {
      return learn.adaptive_home;
    }
    if (pathname === '/api/learn/today-queue') {
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      const wrong = Array.isArray(learn.wrong_book) ? learn.wrong_book : [];
      const planBlocks = Array.isArray(learn.plan?.blocks) ? learn.plan.blocks : [];
      const items = [];
      for (const c of cards.slice(0, 10)) {
        items.push({ kind: 'card', id: c.id, title: c.front || '闪卡复习', ref_id: c.id, priority: 90, done: false });
      }
      for (const w of wrong.slice(0, 8)) {
        items.push({ kind: 'wrong', id: w.question_id, title: w.stem || w.cause || '错题巩固', ref_id: w.question_id, priority: 85, done: false });
      }
      for (const b of planBlocks.slice(0, 6)) {
        items.push({ kind: 'plan', title: b.title || b.topic || '今日学习块', minutes: b.minutes || 20, priority: 70, done: Boolean(b.done) });
      }
      return {
        date: new Date().toISOString().slice(0, 10),
        total: items.length,
        items,
        plan: learn.plan || { total_minutes: Number(learn.profile?.daily_minutes || 60), blocks: planBlocks },
      };
    }
    if (pathname === '/api/graph') {
      const g = bundle.graph || {};
      const nodes = (Array.isArray(g.nodes) ? g.nodes : []).map((n) => ({
        ...n,
        source_kind: n.source_kind || (n.note_path ? 'note' : null),
      }));
      const edges = Array.isArray(g.links) ? g.links : Array.isArray(g.edges) ? g.edges : [];
      const subjects = Array.isArray(g.subjects) && g.subjects.length
        ? g.subjects
        : [...new Set(nodes.map((n) => String(n.subject || '').trim()).filter(Boolean))];
      return { nodes, edges, links: edges, subjects };
    }
    if (pathname === '/api/graph/concepts') {
      const g = bundle.graph || {};
      return Array.isArray(g.nodes) ? g.nodes : [];
    }
    if (pathname === '/api/graph/insights') {
      return [];
    }
    if (pathname === '/api/learn/sets') return Array.isArray(learn.question_sets) ? learn.question_sets : [];
    if (pathname === '/api/learn/questions') {
      const sid = params.get('set_id');
      const qsList = Array.isArray(learn.questions) ? learn.questions : [];
      return sid ? qsList.filter((q) => q.set_id === sid) : qsList;
    }
    if (pathname === '/api/learn/wrong') return Array.isArray(learn.wrong_book) ? learn.wrong_book : [];
    if (pathname === '/api/learn/due') {
      const cards = Array.isArray(learn.cards) ? learn.cards : [];
      return { cards, count: cards.length };
    }
    if (pathname === '/api/memory/items' || pathname === '/api/memory/inspect' || /^\/api\/memory\/[^/]+\/items$/.test(pathname)) {
      return Array.isArray(memories) && /^\/api\/memory\/[^/]+\/items$/.test(pathname)
        ? memories
        : { active: 'v6', items: memories, strategies: [] };
    }
  }

  if (pathname === '/api/harness/plugins') {
    return cached || [
      { id: 'knowledge-logic-dag', name: '知识逻辑链画布', version: '2.1.0', author: '知络内置', builtin: true, enabled: true, symbol: '⑂', description: '随每轮对话自动提炼关键逻辑节点，支持展开详细推导链与跨会话分支关联。', manifest: { ui_mount: 'chat_logic_dag' } },
      { id: 'vault-linker', name: '双链笔记归档', version: '1.4.0', author: '知络内置', builtin: true, enabled: true, symbol: '⊞', description: '将对话中的重要推导一键沉淀为结构化笔记并自动关联既有概念。', manifest: {} },
      { id: 'fsrs-flashcard', name: '间隔复习记忆卡', version: '1.3.0', author: '知络内置', builtin: true, enabled: true, symbol: '⧖', description: '按遗忘曲线安排每日到期记忆卡与薄弱点抽背复习。', manifest: {} },
      { id: 'feynman-coach', name: '费曼复述对练', version: '1.2.0', author: '知络内置', builtin: true, enabled: true, symbol: '⇄', description: '由你主讲概念核心逻辑，AI 扮演求知同伴追问隐含条件与边界反例。', manifest: {} },
    ];
  }
  if (pathname === '/api/harness/personas') {
    return cached || [
      { id: 'tutor', name: '循序启发导师', builtin: true, description: '从已掌握的前置概念出发，结合直观例子与小步提问循序带学', system_prompt: '从学习者熟悉的前置概念切入，先给直观例子再给定义与推导。' },
      { id: 'assistant', name: '精炼直答助手', builtin: true, description: '结论先行、层次清晰，适合快速查漏补缺与概念辨析', system_prompt: '结论先行，用简洁自然的中文直接回答核心问题。' },
      { id: 'student', name: '费曼求知同伴', builtin: true, description: '认真倾听你的讲解，针对跳步与模糊边界温和追问', system_prompt: '扮演认真好学的同伴，听用户讲解概念并追问隐含前提。' },
      { id: 'quizmaster', name: '专项出题教练', builtin: true, description: '围绕目标考点生成针对性练习题与错因拆解', system_prompt: '围绕当前知识点设计高质量检测题，作答后再给详细解析。' },
    ];
  }
  if (pathname === '/api/harness/skills') {
    return cached || [
      { id: 'sk_code_trace', name: '代码边界与复杂度剖析', builtin: true, enabled: 1, trigger: '代码|算法|函数|指针|复杂度', description: '讲解程序代码时自动梳理状态变化、边界输入与时间空间复杂度' },
      { id: 'sk_math_intuition', name: '公式几何直觉拆解', builtin: true, enabled: 1, trigger: '公式|定理|积分|矩阵|特征值', description: '遇到数学公式时先解释物理或几何意义，再展开代数变形' },
      { id: 'sk_hw_timing', name: '硬件时序与寄存器机理', builtin: true, enabled: 1, trigger: '嵌入式|中断|总线|寄存器|电路', description: '结合信号流向与工程常见误区解释底层硬件工作过程' },
    ];
  }
  if (pathname === '/api/harness/tools') {
    return cached || [
      { name: 'search_notes', category: '本地笔记检索', builtin: true, policy: 'auto', description: '在已保存的学习笔记与同步资料中检索相关段落' },
      { name: 'build_quiz_card', category: '互动练习', builtin: true, policy: 'auto', description: '生成可交互选择题与随堂检验卡片' },
      { name: 'code_sandbox', category: '代码编译沙箱', builtin: true, policy: 'auto', description: '连接电脑后端时调用隔离编译环境验证多语言代码输出' },
    ];
  }
  if (cached !== null) return cached;
  return undefined;
}
