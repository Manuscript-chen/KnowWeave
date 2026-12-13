"""对话 API：会话 CRUD、流式发送（SSE）、重新生成、编辑、取消、工具审批、结束总结、草稿、学习信号。"""
from __future__ import annotations

import base64
import json
import re

from fastapi import APIRouter, Request, UploadFile
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from ..errors import AppError, DomainValueError, reraise_app_error
from ..harness import agent, context as ctxeng, session_end, sessions
from ..rag import ingest

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _sse(gen):
    async def stream():
        try:
            async for ev in gen:
                yield f"event: {ev.get('type', 'message')}\ndata: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
        finally:
            await gen.aclose()
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class SessionIn(BaseModel):
    title: str | None = None
    mode: str | None = None
    persona_id: str | None = None
    model_id: str | None = None
    memory_strategy: str | None = None
    kb_ids: list[str] | None = None
    settings: dict | None = None
    topic: str | None = None
    reuse_existing: bool | None = None
    archived: int | None = None
    pinned: int | None = None
    meta: dict | None = None
    summary: str | None = None


@router.get("/sessions")
def list_sessions(archived: bool = False, q: str | None = None):
    return sessions.list_sessions(archived, q)


@router.post("/sessions")
def create_session(s: SessionIn):
    d = s.model_dump(exclude_none=True)
    d.pop("archived", None)
    d.pop("pinned", None)
    d.pop("meta", None)
    d.pop("summary", None)
    return sessions.create_session(**d)


@router.get("/sessions/{sid}")
def get_session(sid: str):
    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return s


@router.put("/sessions/{sid}")
def update_session(sid: str, s: SessionIn):
    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    ctxeng.invalidate(sid)
    d = s.model_dump(exclude_none=True)
    d.pop("reuse_existing", None)
    return sessions.update_session(sid, d)


@router.delete("/sessions/{sid}")
def delete_session(sid: str):
    sessions.delete_session(sid)
    return {"ok": True}


@router.post("/sessions/{sid}/distill-handoff")
async def distill_handoff(sid: str, body: dict | None = None):
    """将源会话与附件精炼为 ~300-420 字结构化承接摘要，供分叉或逻辑梳理新会话节省上下文使用。"""
    b = body or {}
    return await session_end.distill_session_handoff(
        sid,
        upto_message_id=b.get("upto_message_id"),
        focus=str(b.get("focus") or "fork"),
    )


@router.post("/sessions/{sid}/fork")
async def fork(sid: str, body: dict | None = None):
    b = body or {}
    compact = bool(b.get("compact", True))
    distilled_summary = b.get("distilled_summary")
    if compact and not distilled_summary:
        try:
            d = await session_end.distill_session_handoff(
                sid,
                upto_message_id=b.get("upto_message_id"),
                focus="fork",
            )
            distilled_summary = d.get("digest") or None
        except Exception:  # noqa: BLE001
            distilled_summary = None
    return sessions.fork_session(
        sid,
        upto_message_id=b.get("upto_message_id"),
        title=b.get("title"),
        mode=b.get("mode"),
        persona_id=b.get("persona_id"),
        model_id=b.get("model_id"),
        memory_strategy=b.get("memory_strategy"),
        compact=compact,
        distilled_summary=distilled_summary,
    )


@router.get("/sessions/{sid}/subsessions")
def subsessions(sid: str):
    return sessions.list_subsessions(sid)


@router.get("/sessions/{sid}/messages")
def messages(sid: str, include_tools: bool = True):
    rows = sessions.list_messages(sid)
    return rows if include_tools else [r for r in rows if r["role"] in ("user", "assistant")]


@router.get("/sessions/{sid}/export", response_class=PlainTextResponse)
def export(sid: str):
    return sessions.export_markdown(sid)


@router.get("/sessions/{sid}/context")
def context_report(sid: str):
    rep = dict(ctxeng.last_report(sid) or {})
    s = sessions.get_session(sid)
    if s and (s.get("meta") or {}).get("context_usage"):
        rep["context_usage"] = s["meta"]["context_usage"]
    return rep


class LogicDagPatchIn(BaseModel):
    positions: dict[str, dict[str, float]] | None = None
    toggle_edge: str | None = None
    add_edge: dict | None = None
    remove_edge: str | None = None
    add_clip: dict | None = None
    remove_clip: str | None = None
    focus_node_id: str | None = None
    reset_layout: bool = False


class LogicBranchSessionIn(BaseModel):
    node_id: str | None = None
    step_title: str | None = None
    message_id: str | None = None
    quote: str | None = None
    title: str | None = None


class LogicLinkSessionIn(BaseModel):
    target_session_id: str
    from_node_id: str | None = None
    label: str | None = None


class CarrySummaryIn(BaseModel):
    summary_markdown: str = ""
    focus_topic: str = ""
    source_session_id: str = ""
    note_path: str = ""
    finalized_chain: dict | None = None
    ask_ai_opening: bool = True


_GENERIC_HEADING_RE = re.compile(
    r"^(?:核心直觉(?:一句话)?|一句话(?:总结|直觉|核心)?|主线\s*\d*|总结|小结|思考|延伸|下一步|复习建议|引言|概述|前言|结论)$"
)
_GENERIC_SESSION_TITLE_RE = re.compile(
    r"^(?:新对话|新的学习|学习会话|导师会话|费曼会话|出题会话|精读会话|对照推演会话|并排对照会话|AI\s*对话|对话|默认会话|New\s+Chat|新しいチャット)$",
    re.I,
)
_GENERIC_CONCEPT_TERMS: frozenset[str] = frozenset({
    "系统", "方法", "问题", "控制", "模型", "结构", "状态", "过程", "机制", "原理",
    "基础", "概念", "定义", "分析", "设计", "实现", "应用", "计算", "理论", "数据",
    "算法", "程序", "代码", "函数", "对象", "关系", "网络", "空间", "时间", "变换",
    "优化", "平衡", "测试", "练习", "总结", "复习", "学习", "教学", "笔记", "题目",
    "信号", "能量", "运动", "材料", "规则", "语言", "逻辑", "环境", "内存", "存储",
    "接口", "模式", "策略", "参数", "条件", "边界", "特征", "属性", "类型", "操作",
    "任务", "目标", "计划", "方案", "管理", "安全", "性能", "效率", "结果", "输出",
    "输入", "变化", "影响", "作用", "意义", "价值", "核心", "关键", "重点", "难点",
    "工程", "科学", "技术", "数学", "物理", "化学", "历史", "经济", "哲学", "社会",
    "世界", "人类", "生活", "工作", "工具", "软件", "硬件", "设备", "资源", "信息",
    "内容", "形式", "质量", "数量", "程度", "水平", "方向", "位置", "范围", "大小",
    "高低", "多少", "思考", "理解", "记忆", "习惯", "情绪", "天气", "休息",
    "system", "method", "problem", "control", "model", "structure", "state",
    "process", "data", "code", "test", "function", "object", "network", "time",
})
_CONTAINER_CONCEPT_RE = re.compile(r"(?:知识库|讲义合集|题库|会话文件|资料包)$")
_CASUAL_CHAT_RE = re.compile(
    r"(?:你好|您好|嗨|哈喽|早安|早上好|中午好|下午好|晚上好|晚安|在吗|谢谢|感谢|辛苦了|"
    r"再见|拜拜|哈哈|好的|嗯嗯|收到|没关系|今天天气|天气真好|天气不错|好累|好困|吃饭|吃什么|午饭|晚饭|"
    r"散步|听歌|音乐|电影|咖啡|奶茶|睡觉|睡了|起床|周末|放松|随便聊聊|陪我聊|聊聊天|心情|累了|休息一下|"
    r"\b(?:hello|hi|hey|thanks|thank you|bye|good morning|good night|how are you)\b)",
    re.I,
)
_STUDY_INTENT_RE = re.compile(
    r"(?:讲讲|讲解|解释|推导|证明|原理|机制|定义|定理|公式|算法|复杂度|数据结构|实现|代码|编程|"
    r"报错|bug|笔记|总结|梳理|逻辑链|脉络|出题|测验|练习|错题|复习|对比|区别|为什么|怎么算|如何实现|"
    r"怎么做|考什么|考点|前置|概念|矩阵|函数|积分|微分|概率|链表|二叉树|图论|邻接|哈希|排序|补码|"
    r"进程|线程|死锁|页表|数据库|sql|http|tcp|电路|寄存器|单片机|嵌入式|傅里叶|拉普拉斯|泰勒|"
    r"explain|derive|prove|algorithm|complexity|implement|debug|quiz|note|logic|theorem|formula)",
    re.I,
)
_STUDY_BLOCK_RE = re.compile(
    r"```(?:lesson|quiz|plot|stepboard|whiteboard|mermaid|prereq|feynman|"
    r"python|py|cpp|c\+\+|c|java|javascript|js|typescript|ts|sql|rust|go)\b"
    r"|\$\$[\s\S]+?\$\$|(?<![\\$])\$(?!\s)[^$\n]{2,}(?<!\s)\$|\[\[[^\[\]\n]{2,40}\]\]"
    r"|(?:^|\n)#{1,3}\s+\S",
    re.I,
)


def _clean_anchor_label(raw: str | None) -> str:
    txt = re.sub(r"^(?:学习|补短板|巩固|复习|跨科|补前置|支线)\s*[·：:]\s*", "", str(raw or "")).strip()
    return "" if _GENERIC_SESSION_TITLE_RE.match(txt) else txt


def _is_generic_concept_term(name: str) -> bool:
    nm = str(name or "").strip()
    if len(nm) < 2 or _CONTAINER_CONCEPT_RE.search(nm):
        return True
    return nm.lower() in _GENERIC_CONCEPT_TERMS


def _concept_matches_text_strict(name: str, hay: str, *, allow_exact_only: bool = False) -> bool:
    """严格匹配领域概念，杜绝 2 字中文通用词或英文短词的偶然子串撞词。"""
    nm = str(name or "").strip()
    h = str(hay or "").strip()
    if not nm or not h:
        return False
    nm_low = nm.lower()
    h_low = h.lower()
    if nm_low == h_low:
        return True
    if allow_exact_only:
        return False
    if _is_generic_concept_term(nm):
        return False
    # 纯 ASCII 术语必须整词边界匹配且长度 >= 4（如 BFS/DFS 等仅通过显式主题/标题或精确边界）
    if re.fullmatch(r"[A-Za-z0-9_+.# -]+", nm):
        if len(nm) < 4:
            return False
        return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(nm)}(?![A-Za-z0-9_])", h, re.I))
    # 含中文的 2 字概念绝不靠子串撞词匹配（仅允许精确主题/标题/工具/双链命中）
    cjk_len = len(re.findall(r"[\u4e00-\u9fff]", nm))
    if len(nm) <= 2 or (cjk_len <= 2 and len(nm) <= 3):
        return False
    return nm_low in h_low


def _match_faithful_session_concepts(
    all_concepts: list[dict],
    *,
    session: dict,
    user_texts: list[str],
    tool_concepts: list[str],
    wikilinks: list[str],
) -> tuple[list[dict], bool]:
    """仅围绕本场对话真实主题、用户原话、工具参数或双链忠实匹配概念，返回 (候选概念列表, 是否高置信度主锚点)。"""
    clean_topic = _clean_anchor_label(session.get("topic"))
    clean_title = _clean_anchor_label(session.get("title"))
    last_cid = str((session.get("meta") or {}).get("last_active_concept_id") or "").strip()
    explicit_anchors = {a.lower() for a in (clean_topic, clean_title, *tool_concepts, *wikilinks) if a}
    user_hay = "\n".join(t for t in user_texts if t)
    title_hay = " ".join(x for x in (clean_topic, clean_title) if x)

    # 1. 最高优先级：显式会话主题/标题/双链/工具精确命中
    exact_hits: list[dict] = []
    for c in all_concepts:
        nm = str(c.get("name") or "").strip()
        if not nm or _CONTAINER_CONCEPT_RE.search(nm):
            continue
        if nm.lower() in explicit_anchors:
            exact_hits.append(c)
        elif last_cid and c.get("id") == last_cid and not _is_generic_concept_term(nm):
            if (title_hay and nm.lower() in title_hay.lower()) or (user_hay and nm.lower() in user_hay.lower()):
                exact_hits.append(c)
    if exact_hits:
        exact_hits.sort(key=lambda c: -len(str(c.get("name") or "")))
        return exact_hits, True

    # 2. 次优先级：高特异性领域概念（>=3 字非通用词 / >=4 字符英文整词）在会话主题/标题或用户提问中出现
    scored: list[tuple[int, int, dict]] = []
    for c in all_concepts:
        nm = str(c.get("name") or "").strip()
        if _is_generic_concept_term(nm):
            continue
        in_title = bool(title_hay and _concept_matches_text_strict(nm, title_hay))
        in_user = bool(user_hay and _concept_matches_text_strict(nm, user_hay))
        if in_title or in_user:
            scored.append((2 if in_title else 1, len(nm), c))
    if not scored:
        return [], False
    scored.sort(key=lambda x: (-x[0], -x[1]))
    top_priority, top_len, _ = scored[0]
    is_high_conf = bool(top_priority == 2 or top_len >= 4)
    return [x[2] for x in scored[:4]], is_high_conf


def _turn_needs_logic_dag(session: dict, turn: dict) -> bool:
    """判断本轮对话是否确实需要梳理知识脉络或关联笔记/题目；纯日常闲聊返回 False。"""
    u_msg = turn.get("user") or {}
    u_txt = str(u_msg.get("content") or "").strip()
    u_meta = u_msg.get("meta") or {}
    ai_msgs = turn.get("assistants") or []
    tool_list = turn.get("tools") or []

    # 显式工具调用、附件、图片、RAG 出处或会话显式主题，必然保留逻辑节点
    if tool_list or u_meta.get("attachments") or u_meta.get("images"):
        return True
    if any((a.get("meta") or {}).get("sources") for a in ai_msgs):
        return True

    raw_ai = "\n\n".join(str(a.get("content") or "") for a in ai_msgs if a.get("content"))
    no_think = re.sub(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", "", raw_ai, flags=re.I).strip()
    if _STUDY_BLOCK_RE.search(no_think) or _STUDY_BLOCK_RE.search(u_txt):
        return True
    if re.search(r"(?:^|\n)\s*1[\.、]\s*\*\*[^*\n]{2,24}\*\*", no_think):
        return True

    if _STUDY_INTENT_RE.search(u_txt):
        return True

    clean_topic = _clean_anchor_label(session.get("topic"))
    clean_title = _clean_anchor_label(session.get("title"))
    is_study_mode = str(session.get("mode") or "chat") in ("tutor", "reading", "quiz", "feynman")
    title_has_study_signal = bool(
        clean_title and not _CASUAL_CHAT_RE.search(clean_title) and _STUDY_INTENT_RE.search(clean_title)
    )

    # 纯日常闲聊/问候/情绪寒暄（无上述学习信号）直接过滤，绝不因首轮 auto_title 变成非默认标题就拉出逻辑节点
    if _CASUAL_CHAT_RE.search(u_txt) and not clean_topic:
        return False

    if clean_topic or is_study_mode or title_has_study_signal:
        # 即使在学习会话中，极短礼貌收尾（如“谢谢”“晚安”）也不生成冗余逻辑节点
        short_clean = re.sub(r"[\s，,。！!？?~～、]+", "", u_txt)
        if len(short_clean) <= 10 and _CASUAL_CHAT_RE.search(u_txt):
            return False
        return True

    # 自由对话且无显式学习主题/结构块：仅对较实质性的知识追问（含问句且非日常寒暄）建节点
    return len(u_txt) >= 18 and ("？" in u_txt or "?" in u_txt) and not _CASUAL_CHAT_RE.search(u_txt)


def _build_session_logic_dag(sid: str) -> dict:
    """提炼当前会话的精简「关键知识逻辑链 (Macro Key Logic DAG + Expandable Micro Steps + Multi-Session Links)」。"""
    import re
    from ..graph import graph as G
    from ..harness import expression as _expr, plugins as pl_mod

    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})

    pl_info = pl_mod.get_plugin("knowledge-logic-dag") or {}
    plugin_enabled = bool(pl_info.get("enabled", 1))
    plugin_cfg = pl_info.get("config") or {}

    s_meta = dict(s.get("meta") or {})
    dag_state = dict(s_meta.get("logic_dag_state") or {})
    saved_pos: dict = {
        k: v
        for k, v in dict(dag_state.get("positions") or {}).items()
        if not str(k).startswith("seed_")
    }
    pruned_set: set[str] = set(dag_state.get("pruned_edges") or [])
    custom_edges: list[dict] = list(dag_state.get("custom_edges") or [])
    clip_nodes: list[dict] = list(dag_state.get("clip_nodes") or [])
    linked_sessions_raw: list[dict] = list(dag_state.get("linked_sessions") or [])
    branch_origin: dict | None = s_meta.get("branch_origin") if isinstance(s_meta.get("branch_origin"), dict) else None
    focus_nid: str | None = dag_state.get("focus_node_id") or None

    msgs = sessions.list_messages(sid)
    all_concepts = G.list_concepts()
    generic_re = re.compile(
        r"^(?:核心直觉(?:一句话)?|核心结论|一句话(?:总结|直觉|核心|结论)?|主线\s*\d*|总结|小结|本节小结|小测验|随堂测验|思考|延伸|下一步|复习建议|引言|概述|前言|结论)$"
    )
    conversational_q_re = re.compile(
        r"(?:你现在|我觉得|感受不到|会不会|太快|太慢|太难|继续|接着讲|再讲|明白|好的|谢谢|为什么这么|怎么理解这个)"
    )

    sess_topic_hint = str(s.get("title") or "")

    def readable_math_txt(raw: str) -> str:
        t, _ = _expr.sanitize_learner_text(str(raw or ""), user_text=sess_topic_hint)
        t = re.sub(r"\\text\{([^{}]*)\}", r"\1", t)
        t = re.sub(r"\\(?:mathcal|mathbf|mathrm|mathbb)\{([^{}]*)\}", r"\1", t)
        rep_map = [
            (r"\\times\b", "×"),
            (r"\\cdot\b", "·"),
            (r"\\infty\b", "∞"),
            (r"\\(?:le|leq)\b", "≤"),
            (r"\\(?:ge|geq)\b", "≥"),
            (r"\\neq\b", "≠"),
            (r"\\(?:to|rightarrow)\b", "→"),
            (r"\\leftrightarrow\b", "↔"),
            (r"\\approx\b", "≈"),
            (r"\\in\b", "∈"),
            (r"\\subseteq\b", "⊆"),
            (r"\\pm\b", "±"),
        ]
        for pat, val in rep_map:
            t = re.sub(pat, val, t)
        t = t.replace("$$", "").replace("$", "")
        t = re.sub(r"[「」『』［］]", "", t)
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t).replace("**", "")
        t = re.sub(r"`([^`]+)`", r"\1", t)
        t = re.sub(r"^#{1,6}\s*", "", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    def clean_keep_math(raw: str) -> str:
        t, _ = _expr.sanitize_learner_text(str(raw or ""), user_text=sess_topic_hint)
        t = re.sub(r"[「」『』［］]", "", t)
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t).replace("**", "")
        t = re.sub(r"^#{1,6}\s*", "", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    def strip_num_prefix(h: str) -> str:
        return re.sub(r"^(?:主线\s*\d+[\.、：:\s—-]*|\d+[\.、]\s*|[一二三四五六七八九十]+[、\.]\s*)", "", h).strip()

    def distill_question_topic(question_txt: str) -> str:
        q = readable_math_txt(re.sub(r"^/\S+\s*", "", question_txt))
        q = re.sub(
            r"^(?:我(?:现在|今天|想|要|准备)*(?:学习|学一下|学|了解|复习|看看)|请(?:用[^\s，,]+)?(?:帮我|为我|带我)?(?:详细|深入|一步步)?(?:讲讲|讲透|解释|梳理|拆解|分析|说明|看看|学习|围绕))\s*",
            "",
            q,
        )
        q = q.replace("里面的", "中的").replace("里边的", "中的")
        q = re.split(r"[，,。？?；;\n]", q)[0].strip()
        return q[:24].strip()

    def distill_macro_turn_title(question_txt: str, lesson_title: str, sub_headings: list[str], first_para: str) -> str:
        lt = strip_num_prefix(readable_math_txt(lesson_title))
        if 3 <= len(lt) <= 26 and not generic_re.match(lt):
            return lt
        q_topic = distill_question_topic(question_txt)
        is_conv_q = bool(conversational_q_re.search(question_txt)) or len(q_topic) > 14 or len(q_topic) < 2
        meaningful_subs = []
        for sh in sub_headings:
            cleaned = strip_num_prefix(readable_math_txt(sh))
            cleaned = re.split(r"[—\-：:（(]", cleaned)[0].strip()
            if 2 <= len(cleaned) <= 22 and not generic_re.match(cleaned):
                meaningful_subs.append(cleaned)
        if meaningful_subs:
            if not is_conv_q and q_topic:
                sub0 = meaningful_subs[0]
                if q_topic in sub0 or sub0 in q_topic:
                    if len(meaningful_subs) >= 2 and len(f"{sub0}与{meaningful_subs[1]}") <= 26:
                        return f"{sub0}与{meaningful_subs[1]}"
                    return sub0 if len(sub0) >= len(q_topic) else q_topic
                combined = f"{q_topic} · {sub0}"
                if len(combined) <= 26:
                    return combined
            if len(meaningful_subs) >= 2 and len(f"{meaningful_subs[0]} · {meaningful_subs[1]}") <= 28:
                return f"{meaningful_subs[0]} · {meaningful_subs[1]}"
            return meaningful_subs[0][:26]
        if q_topic and not is_conv_q:
            return q_topic[:26]
        fp = strip_num_prefix(readable_math_txt(first_para))
        return (fp[:24] or q_topic[:24] or "核心知识命题").strip()

    nodes: list[dict] = []
    edges: list[dict] = []
    related_sessions: list[dict] = []

    def add_node(
        *,
        node_id: str,
        stage: str,
        title: str,
        relation: str,
        summary: str = "",
        quote: str = "",
        default_x: int = 44,
        default_y: int = 28,
        message_id: str | None = None,
        turn_mids: list[str] | None = None,
        target_session_id: str | None = None,
        anchor_text: str = "",
        anchor_kind: str = "",
        concept_id: str | None = None,
        removable: bool = False,
        detail_steps: list[dict] | None = None,
        inherited_propositions: list[str] | None = None,
    ) -> str:
        pos_override = saved_pos.get(node_id)
        px = int(pos_override["x"]) if isinstance(pos_override, dict) and "x" in pos_override else int(default_x)
        py = int(pos_override["y"]) if isinstance(pos_override, dict) and "y" in pos_override else int(default_y)
        nodes.append({
            "id": node_id,
            "step": len(nodes) + 1,
            "stage": stage,
            "title": readable_math_txt(title)[:34] or "核心知识命题",
            "relation": readable_math_txt(relation)[:16],
            "summary": readable_math_txt(summary)[:88],
            "quote": readable_math_txt(quote)[:140],
            "x": px,
            "y": py,
            "message_id": message_id,
            "turn_mids": turn_mids or ([message_id] if message_id else []),
            "target_session_id": target_session_id or (sid if message_id else None),
            "anchor_text": readable_math_txt(anchor_text)[:36],
            "anchor_kind": anchor_kind,
            "concept_id": concept_id,
            "removable": removable,
            "detail_steps": detail_steps or [],
            "detail_count": len(detail_steps or []),
            "inherited_propositions": inherited_propositions or [],
        })
        return node_id

    def add_edge(src_id: str, dst_id: str, label: str = "", wire_kind: str = "main", edge_id: str | None = None, custom: bool = False):
        if not src_id or not dst_id or src_id == dst_id:
            return
        eid = edge_id or f"w_{src_id}__{dst_id}"
        if any(e["id"] == eid or (e["from"] == src_id and e["to"] == dst_id) for e in edges):
            return
        edges.append({
            "id": eid,
            "from": src_id,
            "to": dst_id,
            "label": readable_math_txt(label)[:14],
            "wire_kind": wire_kind,
            "active": eid not in pruned_set,
            "custom": custom,
        })

    # 解析真实对话轮次（未提问时不伪造任何默认种子节点）
    turns: list[dict] = []
    idx = 0
    while idx < len(msgs):
        m = msgs[idx]
        if m.get("role") == "user":
            u_msg = m
            ai_list, tool_list, all_turn_mids = [], [], [m["id"]]
            idx += 1
            while idx < len(msgs) and msgs[idx].get("role") != "user":
                cur_m = msgs[idx]
                all_turn_mids.append(cur_m["id"])
                if cur_m.get("role") == "assistant":
                    ai_list.append(cur_m)
                elif cur_m.get("role") == "tool":
                    tool_list.append(cur_m)
                idx += 1
            turns.append({"user": u_msg, "assistants": ai_list, "tools": tool_list, "mids": all_turn_mids})
        else:
            idx += 1

    # 校验并收集跨会话关联（上游源会话 + 下游分支/关联会话）
    upstream_entries: list[dict] = []
    downstream_entries: list[dict] = []
    seen_rel_sids: set[str] = set()

    if branch_origin and branch_origin.get("parent_session_id"):
        psid = str(branch_origin["parent_session_id"])
        psess = sessions.get_session(psid)
        if psess and psid != sid:
            digest = (branch_origin.get("summary_digest") or "").strip()
            if not digest:
                raw_inh = list(branch_origin.get("inherited_propositions") or [])
                from ..harness import plan_state as _ps_mod
                digest = readable_math_txt("；".join(p.lstrip("- ") for p in raw_inh[-2:]))[:170] or readable_math_txt(_ps_mod.strip_plan_marker(psess.get("summary")) or psess.get("title") or "")[:160]
            upstream_entries.append({
                "session_id": psid,
                "session_title": psess.get("title") or branch_origin.get("parent_session_title") or "上游会话",
                "from_title": branch_origin.get("parent_node_title") or "",
                "message_id": branch_origin.get("parent_message_id"),
                "quote": branch_origin.get("quote") or "",
                "summary_digest": digest,
                "inherited_propositions": [f"- [源会话摘要 · {psess.get('title') or '源会话'}] {digest}"] if digest else [],
            })
            seen_rel_sids.add(psid)
            related_sessions.append({
                "session_id": psid,
                "title": psess.get("title") or "上游会话",
                "direction": "upstream",
                "via_title": branch_origin.get("parent_node_title") or "分支起点",
                "summary_digest": digest,
            })

    valid_linked_records: list[dict] = []
    for lk in linked_sessions_raw:
        if not isinstance(lk, dict):
            continue
        tsid = str(lk.get("session_id") or "").strip()
        if not tsid or tsid == sid:
            continue
        tsess = sessions.get_session(tsid)
        if not tsess:
            continue
        valid_linked_records.append(lk)
        direction = str(lk.get("direction") or "child")
        lk_digest = (lk.get("summary_digest") or "").strip()
        if not lk_digest:
            raw_inh = list(lk.get("inherited_propositions") or [])
            from ..harness import plan_state as _ps_mod
            lk_digest = readable_math_txt("；".join(p.lstrip("- ") for p in raw_inh[-2:]))[:170] or readable_math_txt(_ps_mod.strip_plan_marker(tsess.get("summary")) or tsess.get("title") or "")[:160]
        if direction == "upstream":
            if tsid not in seen_rel_sids:
                upstream_entries.append({
                    "session_id": tsid,
                    "session_title": tsess.get("title") or lk.get("title") or "关联上游会话",
                    "from_title": lk.get("from_title") or "",
                    "message_id": lk.get("message_id"),
                    "quote": lk.get("quote") or "",
                    "summary_digest": lk_digest,
                    "inherited_propositions": [f"- [关联会话摘要 · {tsess.get('title') or '关联会话'}] {lk_digest}"] if lk_digest else [],
                })
                seen_rel_sids.add(tsid)
                related_sessions.append({
                    "session_id": tsid,
                    "title": tsess.get("title") or "关联会话",
                    "direction": "upstream",
                    "via_title": lk.get("from_title") or "跨会话关联",
                    "summary_digest": lk_digest,
                })
        else:
            downstream_entries.append({
                **lk,
                "session_id": tsid,
                "title": tsess.get("title") or lk.get("title") or "分支会话",
                "direction": direction,
                "summary_digest": lk_digest,
            })
            if tsid not in seen_rel_sids:
                seen_rel_sids.add(tsid)
                related_sessions.append({
                    "session_id": tsid,
                    "title": tsess.get("title") or "分支会话",
                    "direction": direction,
                    "via_title": lk.get("from_title") or "分支追问",
                    "summary_digest": lk_digest,
                })

    # 若会话承接了「总结入库」已梳理定稿的逻辑链，保留定稿节点并作为本会话画布基线
    finalized_chain = s_meta.get("finalized_logic_chain") if isinstance(s_meta.get("finalized_logic_chain"), dict) else None
    finalized_nodes_raw = list((finalized_chain or {}).get("nodes") or [])
    finalized_edges_raw = list((finalized_chain or {}).get("edges") or [])

    # 若尚未发出任何提问、无摘录节点、无定稿承接链且无跨会话关联，保持画布纯净为空（绝不凭空生成逻辑链！）
    if not turns and not clip_nodes and not upstream_entries and not downstream_entries and not finalized_nodes_raw:
        if dag_state.get("positions") != saved_pos:
            dag_state["positions"] = saved_pos
            s_meta["logic_dag_state"] = dag_state
            sessions.update_session(sid, {"meta": s_meta})
        raw_title = s.get("title") if s.get("title") not in ("新对话", "新的学习", "学习会话") else ""
        return {
            "plugin": {"id": "knowledge-logic-dag", "enabled": plugin_enabled, "config": plugin_cfg},
            "topic": readable_math_txt(raw_title or "待开启对话"),
            "is_empty": True,
            "nodes": [],
            "edges": [],
            "related_sessions": [],
            "focus_node_id": None,
            "active_lineage_ids": [],
            "excluded_message_ids": [],
            "will_send": {
                "active_nodes": [],
                "pruned_nodes": [],
                "pruned_count": 0,
                "wires_control_context": bool(plugin_enabled and plugin_cfg.get("wires_control_context", True)),
            },
            "context_usage": s_meta.get("context_usage"),
        }

    cur_y = 26
    origin_node_ids: list[str] = []
    for u_i, up in enumerate(upstream_entries):
        up_nid = f"origin_{up['session_id'][:8]}"
        via = f" → {up['from_title']}" if up.get("from_title") else ""
        digest_txt = (up.get("summary_digest") or "").strip() or f"源自会话 {up['session_title']}{via}"
        inh = [f"- [跨会话摘要 · {up['session_title']}] {digest_txt}"]
        add_node(
            node_id=up_nid,
            stage="session_origin",
            title=f"{up['session_title']}{via}",
            relation="源会话摘要 ↖",
            summary=digest_txt[:110],
            quote=up.get("quote") or "",
            default_x=44 + u_i * 256,
            default_y=cur_y,
            message_id=up.get("message_id"),
            target_session_id=up["session_id"],
            inherited_propositions=inh,
            detail_steps=[
                {
                    "badge": "跨会话摘要",
                    "title": up["session_title"],
                    "summary": digest_txt,
                    "raw_summary": digest_txt,
                }
            ],
        )
        origin_node_ids.append(up_nid)

    if origin_node_ids:
        cur_y += 136

    if finalized_nodes_raw:
        fin_id_map: dict[str, str] = {}
        for f_i, fn in enumerate(finalized_nodes_raw[:12]):
            if not isinstance(fn, dict):
                continue
            orig_id = str(fn.get("id") or f"fin_{f_i + 1}")
            nid = orig_id if not any(x["id"] == orig_id for x in nodes) else f"fin_{f_i + 1}_{orig_id[:6]}"
            fin_id_map[orig_id] = nid
            add_node(
                node_id=nid,
                stage=str(fn.get("stage") or "core"),
                title=str(fn.get("title") or f"定稿节点 {f_i + 1}"),
                relation=str(fn.get("relation") or "已梳理定稿"),
                summary=str(fn.get("summary") or ""),
                quote=str(fn.get("quote") or ""),
                default_x=int(fn.get("x") or 44),
                default_y=int(fn.get("y") or cur_y),
                target_session_id=sid,
                detail_steps=fn.get("detail_steps") if isinstance(fn.get("detail_steps"), list) else [],
            )
            nodes[-1]["finalized"] = True
            cur_y = max(cur_y + 154, int(nodes[-1]["y"]) + 154)
        for fe in finalized_edges_raw[:24]:
            if not isinstance(fe, dict):
                continue
            src = fin_id_map.get(str(fe.get("from") or ""))
            dst = fin_id_map.get(str(fe.get("to") or ""))
            if src and dst:
                add_edge(src, dst, str(fe.get("label") or "定稿递进"), str(fe.get("wire_kind") or "main"))
        if not finalized_edges_raw and len(fin_id_map) >= 2:
            seq_ids = list(fin_id_map.values())
            for a_id, b_id in zip(seq_ids, seq_ids[1:]):
                add_edge(a_id, b_id, "定稿递进", "main")
        if origin_node_ids and fin_id_map:
            first_fin = next(iter(fin_id_map.values()))
            for oid in origin_node_ids:
                add_edge(oid, first_fin, "承接定稿", "reference")

    user_texts = [str(t["user"].get("content") or "")[:600] for t in turns[-10:]]
    tool_concepts: list[str] = []
    wikilinks: list[str] = []
    for t_item in turns[-10:]:
        u_c = str(t_item["user"].get("content") or "")
        for wl in re.findall(r"\[\[([^\[\]|#\n]{2,40})(?:[#|][^\[\]\n]*)?\]\]", u_c):
            wikilinks.append(wl.strip())
        for a_m in t_item.get("assistants") or []:
            for tc in a_m.get("tool_calls") or []:
                args = tc.get("arguments") if isinstance(tc, dict) else None
                if isinstance(args, dict):
                    for k_arg in ("concept", "name", "target"):
                        val_arg = str(args.get(k_arg) or "").strip()
                        if val_arg:
                            tool_concepts.append(val_arg)

    matched_concepts, has_high_conf_anchor = _match_faithful_session_concepts(
        all_concepts,
        session=s,
        user_texts=user_texts,
        tool_concepts=tool_concepts,
        wikilinks=wikilinks,
    )

    prereq_step_for_first_turn: dict | None = None
    if matched_concepts and has_high_conf_anchor:
        try:
            p_chain = G.learning_path(matched_concepts[0]["id"])
            for pre_cid in p_chain[:-1][-1:]:
                pc = G.get_concept(pre_cid)
                if pc and not _is_generic_concept_term(pc.get("name") or ""):
                    prereq_step_for_first_turn = {
                        "badge": "前置基石",
                        "title": readable_math_txt(pc["name"]),
                        "summary": readable_math_txt(pc.get("summary") or f"{matched_concepts[0]['name']} 的前置支撑概念"),
                        "raw_summary": clean_keep_math(pc.get("summary") or ""),
                        "concept_id": pc["id"],
                    }
        except Exception:  # noqa: BLE001
            pass

    prev_anchor_id: str | None = None
    msg_to_primary_node: dict[str, str] = {}
    branch_lane = 0

    # 过滤纯日常闲聊轮次：只在确实需要梳理知识脉络或联系笔记/题目时围绕本场对话主干拉出节点
    substantive_turns = [t_item for t_item in turns[-12:] if _turn_needs_logic_dag(s, t_item)]

    # 每一轮有效学习问答仅生成一个「关键核心逻辑节点」，详细推导步骤收纳在 detail_steps 中供点击展开查看
    for t_idx, turn in enumerate(substantive_turns):
        turn_no = t_idx + 1
        u_msg = turn["user"]
        u_txt = str(u_msg.get("content") or "").strip()
        ai_msgs = turn["assistants"]
        turn_mids = turn["mids"]

        turn_entry_parent = prev_anchor_id
        u_parent_override = (u_msg.get("meta") or {}).get("logic_parent_id")
        is_side_branch = False
        if u_parent_override and any(n["id"] == u_parent_override for n in nodes):
            turn_entry_parent = u_parent_override
            if u_parent_override != prev_anchor_id:
                is_side_branch = True
                branch_lane += 1

        parent_node_obj = next((n for n in nodes if n["id"] == turn_entry_parent), None)
        node_x = (parent_node_obj["x"] + 264) if (is_side_branch and parent_node_obj) else 44
        node_y = (parent_node_obj["y"] + 138) if (is_side_branch and parent_node_obj) else cur_y

        if not ai_msgs:
            # 历史中被中断取消且无 AI 回复的纯催促语（如“我们继续”“会不会太快了”）不生成孤立冗余节点
            if t_idx < len(substantive_turns) - 1 or conversational_q_re.search(u_txt):
                continue
            p_title = distill_question_topic(u_txt) or "思考推导中"
            nid = add_node(
                node_id=f"k_{u_msg['id'][:8]}",
                stage="core",
                title=p_title,
                relation=f"第 {turn_no} 步",
                summary=readable_math_txt(u_txt)[:78],
                default_x=node_x,
                default_y=node_y,
                message_id=u_msg["id"],
                turn_mids=turn_mids,
                target_session_id=sid,
                anchor_text=p_title[:18],
            )
            if turn_entry_parent:
                add_edge(turn_entry_parent, nid, "支线追问" if is_side_branch else "递进推导", "branch" if is_side_branch else "main")
            else:
                for oid in origin_node_ids:
                    add_edge(oid, nid, "跨会话承接", "reference")
            prev_anchor_id = nid
            msg_to_primary_node[u_msg["id"]] = nid
            if not is_side_branch:
                cur_y += 140
            continue

        primary_ai = ai_msgs[-1]
        ai_mid = primary_ai["id"]
        raw_ai = "\n\n".join(str(a.get("content") or "") for a in ai_msgs if a.get("content"))
        no_think = re.sub(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", "", raw_ai, flags=re.I).strip()

        has_quiz = bool(re.search(r"```quiz\b", no_think, flags=re.I))
        has_code = bool(re.search(r"```(?:python|py|cpp|c\+\+|c|java|ts|typescript|cs|csharp|sql|js|javascript|rust|go)\b", no_think, flags=re.I)) or any(
            t.get("name") in ("verify_code_snippet", "read_user_file", "write_practice_file")
            for t in turn["tools"]
        )

        detail_steps: list[dict] = []
        if t_idx == 0 and prereq_step_for_first_turn:
            detail_steps.append(prereq_step_for_first_turn)

        lm = re.search(r"```lesson\s+(\{[\s\S]*?\})\s*```", no_think, flags=re.I)
        lesson_title = ""
        lesson_steps: list[str] = []
        if lm:
            try:
                l_obj = json.loads(lm.group(1))
                lesson_title = str(l_obj.get("title") or "")
                lesson_steps = [str(x) for x in (l_obj.get("main") or [])[:5] if str(x).strip()]
            except Exception:  # noqa: BLE001
                pass

        stripped = re.sub(r"```[\s\S]*?```", "", no_think).strip()
        raw_sections = list(re.finditer(r"(?:^|\n)(#{1,3})\s+([^\n]{2,56})\n+([\s\S]*?)(?=(?:\n#{1,3}\s+)|$)", stripped))

        sub_headings: list[str] = []
        for s_i, sm in enumerate(raw_sections[:6]):
            h_raw = sm.group(2).strip()
            body_raw = (sm.group(3) or "").strip()
            first_ln = next(
                (ln.strip().lstrip("-* ").strip() for ln in body_raw.splitlines() if len(ln.strip().lstrip("-* >|")) >= 4),
                "",
            )
            h_clean = readable_math_txt(h_raw)
            sub_headings.append(h_clean)
            is_gen = bool(generic_re.match(strip_num_prefix(h_clean)))
            badge = "核心直觉" if is_gen else f"逻辑 {len(detail_steps) + 1}"
            detail_steps.append({
                "badge": badge,
                "title": strip_num_prefix(h_clean) if not is_gen else h_clean,
                "summary": readable_math_txt(first_ln)[:84],
                "raw_summary": clean_keep_math(first_ln)[:110],
                "message_id": ai_mid,
                "anchor_text": h_clean[:28],
                "anchor_kind": "",
            })

        if not raw_sections and lesson_steps:
            for ls_i, ls_txt in enumerate(lesson_steps):
                sub_headings.append(ls_txt)
                detail_steps.append({
                    "badge": f"主线 {ls_i + 1}",
                    "title": readable_math_txt(ls_txt)[:36],
                    "summary": "",
                    "raw_summary": clean_keep_math(ls_txt)[:96],
                    "message_id": ai_mid,
                    "anchor_text": readable_math_txt(ls_txt)[:22],
                    "anchor_kind": "",
                })

        if not raw_sections and not lesson_steps:
            num_matches = re.findall(
                r"(?:^|\n)\s*\d+[\.、]\s*(?:\*\*([^*]{2,36})\*\*[:：]?\s*([^\n]{0,90})|([^\n：:。]{3,32})[：:]\s*([^\n]{0,90}))",
                stripped,
            )
            for nm_i, nm in enumerate(num_matches[:5]):
                pt = (nm[0] or nm[2] or "").strip()
                ps = (nm[1] or nm[3] or "").strip()
                if pt:
                    sub_headings.append(pt)
                    detail_steps.append({
                        "badge": f"要点 {nm_i + 1}",
                        "title": readable_math_txt(pt)[:34],
                        "summary": readable_math_txt(ps)[:84],
                        "raw_summary": clean_keep_math(ps)[:110],
                        "message_id": ai_mid,
                        "anchor_text": readable_math_txt(pt)[:24],
                        "anchor_kind": "",
                    })

        if has_code:
            detail_steps.append({
                "badge": "代码验证",
                "title": "代码实现与沙箱检验",
                "summary": "点击定位至本轮代码段或试运行检验面板",
                "raw_summary": "点击定位至本轮代码段或试运行检验面板",
                "message_id": ai_mid,
                "anchor_text": "",
                "anchor_kind": "code",
            })
        if has_quiz:
            detail_steps.append({
                "badge": "随堂检验",
                "title": "互动题目边界自测",
                "summary": "点击定位至随堂题目卡片验证理解边界",
                "raw_summary": "点击定位至随堂题目卡片验证理解边界",
                "message_id": ai_mid,
                "anchor_text": "",
                "anchor_kind": "quiz",
            })

        first_para = next(
            (ln.strip().lstrip("-* >") for ln in stripped.splitlines() if len(ln.strip()) >= 8 and not ln.strip().startswith("#")),
            stripped[:90],
        )
        macro_title = distill_macro_turn_title(u_txt, lesson_title, sub_headings, first_para)

        # 生成高信息密度的单行概要：优先串接内部非通用子逻辑标题
        substantive_titles = [
            st_item["title"]
            for st_item in detail_steps
            if st_item.get("badge") not in ("代码验证", "随堂检验", "前置基石")
            and not generic_re.match(st_item["title"])
        ]
        if len(substantive_titles) >= 2:
            macro_summary = " → ".join(t[:14] for t in substantive_titles[:3])
        else:
            macro_summary = readable_math_txt(first_para)[:82]

        hit_c = next(
            (
                c for c in matched_concepts
                if c.get("name")
                and (
                    _concept_matches_text_strict(c["name"], macro_title, allow_exact_only=False)
                    or _concept_matches_text_strict(c["name"], u_txt, allow_exact_only=False)
                    or (has_high_conf_anchor and t_idx == 0)
                )
            ),
            matched_concepts[0] if (t_idx == 0 and matched_concepts and has_high_conf_anchor) else None,
        )

        nid = add_node(
            node_id=f"k_{ai_mid[:8]}_0",
            stage="core" if t_idx == 0 else ("derive" if not is_side_branch else "clip"),
            title=macro_title,
            relation="核心基石" if t_idx == 0 else ("支线推演" if is_side_branch else f"逻辑推进 #{turn_no}"),
            summary=macro_summary,
            default_x=node_x,
            default_y=node_y,
            message_id=ai_mid,
            turn_mids=turn_mids,
            target_session_id=sid,
            anchor_text=sub_headings[0] if sub_headings else macro_title,
            concept_id=(hit_c or {}).get("id"),
            detail_steps=detail_steps,
        )
        msg_to_primary_node[ai_mid] = nid
        msg_to_primary_node[u_msg["id"]] = nid

        if turn_entry_parent:
            add_edge(
                turn_entry_parent,
                nid,
                "支线展开" if is_side_branch else "逻辑递进",
                "branch" if is_side_branch else "main",
            )
        else:
            for oid in origin_node_ids:
                add_edge(oid, nid, "跨会话承接", "reference")

        prev_anchor_id = nid
        if not is_side_branch:
            cur_y = max(cur_y + 138, node_y + 138)

    existing_ids = {n["id"] for n in nodes}

    # 用户手动添加或划词摘录的支线节点
    for idx_c, cn in enumerate(clip_nodes):
        cid = str(cn.get("id") or f"clip_{idx_c}")
        if cid in existing_ids:
            continue
        parent_id = cn.get("parent_id")
        if parent_id and parent_id not in existing_ids:
            # 兼容旧版细粒度节点 ID（如 k_xxxx_2 -> k_xxxx_0）
            prefix_m = re.match(r"^(k_[a-zA-Z0-9]+)_", str(parent_id))
            if prefix_m and f"{prefix_m.group(1)}_0" in existing_ids:
                parent_id = f"{prefix_m.group(1)}_0"
            else:
                parent_id = None
        if not parent_id and cn.get("message_id"):
            parent_id = msg_to_primary_node.get(cn["message_id"])
        if not parent_id and nodes:
            parent_id = nodes[-1]["id"]
        parent_node = next((n for n in nodes if n["id"] == parent_id), None)
        def_x = int(cn.get("x") if cn.get("x") is not None else ((parent_node["x"] + 264) if parent_node else 44))
        def_y = int(cn.get("y") if cn.get("y") is not None else ((parent_node["y"] + 24) if parent_node else cur_y))
        add_node(
            node_id=cid,
            stage="clip",
            title=str(cn.get("title") or "摘录知识要点"),
            relation="摘录支线",
            summary=str(cn.get("summary") or cn.get("quote") or ""),
            quote=str(cn.get("quote") or ""),
            default_x=def_x,
            default_y=def_y,
            message_id=cn.get("message_id"),
            target_session_id=sid,
            anchor_text=str(cn.get("quote") or cn.get("title") or "")[:24],
            removable=True,
        )
        existing_ids.add(cid)
        if parent_id and parent_id in existing_ids:
            add_edge(parent_id, cid, "摘录延伸", "branch", edge_id=f"w_{parent_id}__{cid}")

    # 下游分支新会话 / 多会话关联门户节点
    for idx_d, dn in enumerate(downstream_entries):
        tsid = dn["session_id"]
        portal_id = f"portal_{tsid[:8]}"
        if portal_id in existing_ids:
            continue
        from_nid = dn.get("from_node_id")
        if from_nid and from_nid not in existing_ids:
            prefix_m = re.match(r"^(k_[a-zA-Z0-9]+)_", str(from_nid))
            if prefix_m and f"{prefix_m.group(1)}_0" in existing_ids:
                from_nid = f"{prefix_m.group(1)}_0"
            else:
                from_nid = None
        if not from_nid and nodes:
            from_nid = nodes[-1]["id"]
        p_node = next((n for n in nodes if n["id"] == from_nid), None)
        def_x = (p_node["x"] + 268) if p_node else 308
        def_y = (p_node["y"] + idx_d * 118) if p_node else (cur_y + idx_d * 118)
        is_peer = dn.get("direction") == "peer"
        add_node(
            node_id=portal_id,
            stage="session_branch",
            title=dn["title"],
            relation="关联会话 ⇄" if is_peer else "分支会话 ↗",
            summary=(f"由 [{readable_math_txt(dn.get('from_title') or '')}] 延伸 · 点击切换至该会话" if dn.get("from_title") else "已建立跨会话关联 · 点击直达对应会话"),
            default_x=def_x,
            default_y=def_y,
            target_session_id=tsid,
        )
        existing_ids.add(portal_id)
        if from_nid and from_nid in existing_ids:
            add_edge(
                from_nid,
                portal_id,
                dn.get("label") or ("会话关联" if is_peer else "新会话追问"),
                "portal",
                edge_id=f"w_{from_nid}__{portal_id}",
            )

    for ce in custom_edges:
        f_id, t_id = ce.get("from"), ce.get("to")
        if f_id in existing_ids and t_id in existing_ids and f_id != t_id:
            add_edge(
                f_id,
                t_id,
                ce.get("label") or "合流上下文",
                ce.get("wire_kind") or "branch",
                edge_id=ce.get("id") or f"cw_{f_id}__{t_id}",
                custom=True,
            )

    if focus_nid and focus_nid not in existing_ids:
        prefix_m = re.match(r"^(k_[a-zA-Z0-9]+)_", str(focus_nid))
        if prefix_m and f"{prefix_m.group(1)}_0" in existing_ids:
            focus_nid = f"{prefix_m.group(1)}_0"
        else:
            focus_nid = None

    in_adj: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    all_in_count: dict[str, int] = {n["id"]: 0 for n in nodes}
    out_adj: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for ed in edges:
        if ed.get("wire_kind") == "portal":
            continue
        all_in_count[ed["to"]] = all_in_count.get(ed["to"], 0) + 1
        if ed.get("active", True):
            in_adj.setdefault(ed["to"], []).append(ed["from"])
            out_adj.setdefault(ed["from"], []).append(ed["to"])

    core_nodes = [n for n in nodes if n["stage"] != "session_branch"]
    active_lineage: set[str] = set()
    if focus_nid:
        stack = [focus_nid]
        while stack:
            cur_id = stack.pop()
            if cur_id in active_lineage:
                continue
            active_lineage.add(cur_id)
            for p_id in in_adj.get(cur_id, []):
                if p_id not in active_lineage:
                    stack.append(p_id)
    else:
        roots = [n["id"] for n in core_nodes if all_in_count.get(n["id"], 0) == 0]
        if not roots and core_nodes:
            roots = [core_nodes[0]["id"]]
        stack = list(roots)
        while stack:
            cur_id = stack.pop()
            if cur_id in active_lineage:
                continue
            active_lineage.add(cur_id)
            for nxt_id in out_adj.get(cur_id, []):
                if nxt_id not in active_lineage:
                    stack.append(nxt_id)

    active_mids: set[str] = set()
    inactive_mids: set[str] = set()
    for n in core_nodes:
        for mid_item in n.get("turn_mids") or []:
            if not mid_item:
                continue
            if n["id"] in active_lineage:
                active_mids.add(mid_item)
            else:
                inactive_mids.add(mid_item)
    excluded_mids = sorted(inactive_mids - active_mids)

    for n in nodes:
        n["in_context"] = (n["id"] in active_lineage) if n["stage"] != "session_branch" else True

    active_ordered = [
        {
            "id": n["id"],
            "title": n["title"],
            "stage": n["stage"],
            "relation": n["relation"],
            "summary": n["summary"],
            "quote": n.get("quote") or "",
            "inherited_propositions": n.get("inherited_propositions") or [],
        }
        for n in core_nodes
        if n["id"] in active_lineage
    ]
    pruned_nodes = [
        {"id": n["id"], "title": n["title"], "stage": n["stage"]}
        for n in core_nodes
        if n["id"] not in active_lineage
    ]

    prop_lines: list[str] = []
    cross_summaries: list[str] = []
    for x in active_ordered[-8:]:
        if x["stage"] == "session_origin":
            for ip in (x.get("inherited_propositions") or [])[:1]:
                line = ip if ip.startswith("- ") else f"- {ip}"
                cross_summaries.append(line)
        else:
            tail = f"（摘录：{x['quote']}）" if x.get("quote") else (f"：{x['summary']}" if x.get("summary") else "")
            prop_lines.append(f"- [{x['relation']}] {x['title']}{tail}")

    # 对于伙伴关联会话 (peer)，若对应 portal 连线未被用户剪断，同样仅注入精炼跨会话摘要（绝不灌入对方完整历史对话）
    for dn in downstream_entries:
        if dn.get("direction") == "peer" and dn.get("summary_digest"):
            portal_id = f"portal_{dn['session_id'][:8]}"
            portal_pruned = any(
                ed.get("to") == portal_id and not ed.get("active", True)
                for ed in edges
            )
            if not portal_pruned:
                cross_summaries.append(f"- [关联会话摘要 · {dn['title']}] {dn['summary_digest']}")

    if not nodes:
        dag_state["positions"] = saved_pos
        dag_state["linked_sessions"] = valid_linked_records
        dag_state["computed_excluded_mids"] = []
        dag_state["computed_focus_node_id"] = None
        dag_state["computed_active_propositions"] = []
        dag_state["computed_cross_summaries"] = []
        s_meta["logic_dag_state"] = dag_state
        sessions.update_session(sid, {"meta": s_meta})
        raw_title = s.get("title") if not _GENERIC_SESSION_TITLE_RE.match(str(s.get("title") or "").strip()) else ""
        return {
            "plugin": {"id": "knowledge-logic-dag", "enabled": plugin_enabled, "config": plugin_cfg},
            "topic": readable_math_txt(raw_title or "待梳理知识脉络"),
            "is_empty": True,
            "empty_reason": "casual_chat",
            "nodes": [],
            "edges": [],
            "related_sessions": related_sessions,
            "focus_node_id": None,
            "active_lineage_ids": [],
            "excluded_message_ids": [],
            "will_send": {
                "active_nodes": [],
                "pruned_nodes": [],
                "pruned_count": 0,
                "wires_control_context": bool(plugin_enabled and plugin_cfg.get("wires_control_context", True)),
            },
            "context_usage": s_meta.get("context_usage"),
        }

    dag_state["positions"] = saved_pos
    dag_state["linked_sessions"] = valid_linked_records
    dag_state["computed_excluded_mids"] = excluded_mids
    dag_state["computed_focus_node_id"] = focus_nid
    dag_state["computed_active_propositions"] = prop_lines[-8:]
    dag_state["computed_cross_summaries"] = cross_summaries[:4]
    s_meta["logic_dag_state"] = dag_state
    sessions.update_session(sid, {"meta": s_meta})

    topic_title = readable_math_txt(s.get("title") or (matched_concepts[0]["name"] if (matched_concepts and has_high_conf_anchor) else "知识逻辑链"))
    return {
        "plugin": {"id": "knowledge-logic-dag", "enabled": plugin_enabled, "config": plugin_cfg},
        "topic": topic_title,
        "is_empty": False,
        "nodes": nodes,
        "edges": edges,
        "related_sessions": related_sessions,
        "focus_node_id": focus_nid,
        "active_lineage_ids": list(active_lineage),
        "excluded_message_ids": excluded_mids,
        "will_send": {
            "active_nodes": [
                {"id": x["id"], "title": x["title"], "stage": x["stage"], "relation": x["relation"]}
                for x in active_ordered
            ],
            "pruned_nodes": pruned_nodes,
            "pruned_count": len(pruned_nodes),
            "wires_control_context": bool(plugin_enabled and plugin_cfg.get("wires_control_context", True)),
        },
        "context_usage": s_meta.get("context_usage"),
    }


def _summarize_session_for_cross_link(
    src_sess: dict,
    dag_nodes: list[dict] | None = None,
    *,
    focus_title: str = "",
    quote: str = "",
) -> str:
    """提炼单段高密度跨会话摘要（<=180字），跨会话关联/分支时只传递摘要，绝不把源会话完整上下文直接灌入。"""
    import re

    def _clean(t: str) -> str:
        s_txt = re.sub(r"```[\s\S]*?```", "", str(t or ""))
        s_txt = re.sub(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", "", s_txt, flags=re.I)
        s_txt = re.sub(r"[#*_`「」『』]", "", s_txt)
        s_txt = re.sub(r"\s+", " ", s_txt).strip()
        return s_txt

    parts: list[str] = []
    existing_sum = _clean(src_sess.get("summary") or "")
    core_nodes = [
        n for n in (dag_nodes or [])
        if n.get("stage") not in ("session_branch", "session_origin")
    ]
    if existing_sum:
        parts.append(existing_sum[:110])
    elif core_nodes:
        key_titles = " → ".join(_clean(n.get("title") or "")[:20] for n in core_nodes[-3:] if n.get("title"))
        last_sum = _clean(core_nodes[-1].get("summary") or "")[:68]
        parts.append(f"脉络：{key_titles}" + (f"（要点：{last_sum}）" if last_sum else ""))
    else:
        src_msgs = [m for m in sessions.list_messages(src_sess["id"]) if m.get("role") in ("user", "assistant")]
        if src_msgs:
            last_ai = next((_clean(m.get("content") or "") for m in reversed(src_msgs) if m.get("role") == "assistant" and m.get("content")), "")
            first_u = next((_clean(m.get("content") or "") for m in src_msgs if m.get("role") == "user" and m.get("content")), "")
            snippet = (f"围绕{first_u[:28]}，核心结论：{last_ai[:72]}" if last_ai else first_u[:90]).strip()
            if snippet:
                parts.append(snippet)

    if focus_title:
        ft = _clean(focus_title)[:32]
        if ft and all(ft not in p for p in parts):
            parts.append(f"切入点：{ft}")
    if quote:
        qt = _clean(quote)[:56]
        if qt:
            parts.append(f"摘录：{qt}")

    digest = "；".join(p for p in parts if p).strip()
    return (digest or _clean(src_sess.get("title") or "关联学习脉络"))[:180]


@router.get("/sessions/{sid}/logic-chain")
def get_session_logic_chain(sid: str):
    return _build_session_logic_dag(sid)


@router.post("/sessions/{sid}/carry-summary")
async def carry_summary_to_session(sid: str, body: CarrySummaryIn):
    """总结入库承接：将摘要、渐进追问提示词与已梳理逻辑链持久化到新会话，并产出 AI 首个单步追问。"""
    import asyncio
    from ..providers.base import Message
    from ..providers.registry import llm_for

    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_TARGET_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})

    topic_lbl = (body.focus_topic or s.get("title") or "本知识点").strip()
    summary_md = (body.summary_markdown or "").strip()
    progressive_rule = (
        "承接总结渐进追问规范：你已拿到上一轮整理好的知识点摘要与定稿逻辑链。"
        "不要一次抛出多道问题或长篇复述；每次只围绕 1 个核心因果、前提条件或薄弱边界提出 1 个简短追问，"
        "等学习者用自己的话说清楚后再推进下一个点。用平实老师口吻提问，不编造逻辑链里没有的内容。"
    )

    # 归一化并保存已梳理逻辑链（若未显式传入且有源会话，自动从源会话抓取）
    fin_chain = body.finalized_chain if isinstance(body.finalized_chain, dict) else None
    if (not fin_chain or not fin_chain.get("nodes")) and body.source_session_id:
        try:
            src_dag = _build_session_logic_dag(body.source_session_id)
            if src_dag.get("nodes"):
                fin_chain = {
                    "topic": topic_lbl,
                    "finalized": True,
                    "nodes": [
                        {
                            "id": n.get("id"),
                            "stage": n.get("stage", "core"),
                            "relation": n.get("relation", "已梳理定稿"),
                            "title": n.get("title", ""),
                            "summary": n.get("summary", ""),
                            "x": n.get("x", 44),
                            "y": n.get("y", 28),
                            "finalized": True,
                        }
                        for n in (src_dag.get("nodes") or [])[:12]
                    ],
                    "edges": [
                        {"from": e.get("from"), "to": e.get("to"), "label": e.get("label", "定稿递进"), "wire_kind": e.get("wire_kind", "main"), "active": True}
                        for e in (src_dag.get("edges") or [])[:20]
                        if e.get("active", True)
                    ],
                }
        except Exception:  # noqa: BLE001
            fin_chain = None
    if not fin_chain or not fin_chain.get("nodes"):
        fin_chain = {
            "topic": topic_lbl,
            "finalized": True,
            "nodes": [
                {
                    "id": "fin_seed_1",
                    "stage": "core",
                    "relation": "定稿总结",
                    "title": topic_lbl[:32],
                    "summary": summary_md.replace("#", "").replace("\n", " ").strip()[:88],
                    "x": 44,
                    "y": 28,
                    "finalized": True,
                }
            ],
            "edges": [],
        }

    settings = dict(s.get("settings") or {})
    old_ci = str(settings.get("custom_instructions") or "").strip()
    if progressive_rule not in old_ci:
        settings["custom_instructions"] = f"{old_ci}\n\n{progressive_rule}".strip() if old_ci else progressive_rule

    meta = dict(s.get("meta") or {})
    meta["carried_summary_from"] = body.source_session_id or meta.get("carried_summary_from") or ""
    meta["parent_session_id"] = body.source_session_id or meta.get("parent_session_id") or ""
    meta["carried_note_path"] = body.note_path or ""
    meta["focus_topic"] = topic_lbl
    meta["summary_finalized"] = True
    meta["finalized_logic_chain"] = fin_chain

    short_summary = summary_md[:600] if summary_md else f"主题：{topic_lbl}"
    sessions.update_session(sid, {"summary": short_summary, "settings": settings, "meta": meta})
    ctxeng.invalidate(sid)

    # 生成 AI 首个渐进追问（优先实时调用模型，离线/超时则平滑回退到定制单步追问）
    ai_followup = ""
    if body.ask_ai_opening and summary_md:
        try:
            llm = llm_for("tutor")
            if llm.model.get("provider") != "mock":
                from ..harness import assembler
                node_titles = " → ".join(str(n.get("title") or "") for n in (fin_chain.get("nodes") or [])[:6] if n.get("title"))
                assembled = assembler.build_scenario_prompt(
                    "logic_chain",
                    task_payload=(
                        f"主题：{topic_lbl}\n"
                        "请只提出第 1 个简短、聚焦机制或薄弱边界的渐进式追问（不超过 90 字，只问 1 个问题，不要长篇复述摘要）。"
                    ),
                    slots={"logic_dag": node_titles or topic_lbl, "summary": summary_md},
                    session_settings=settings,
                    include_learner=True,
                    subject=topic_lbl,
                    mode="tutor",
                    extra_instructions=progressive_rule,
                )
                sys_full = (
                    f"{assembled.system_static}\n\n{assembled.system_dynamic}"
                    if assembled.system_dynamic
                    else assembled.system_static
                )
                ai_followup = (
                    await asyncio.wait_for(
                        llm.text(assembled.user_prompt, system=sys_full, purpose="tutor", session_id=sid),
                        timeout=12.0,
                    )
                ).strip()
        except Exception:  # noqa: BLE001
            ai_followup = ""

    if not ai_followup:
        ai_followup = (
            f"我们先从最关键的一步开始核对：用你自己的话简短说说，{topic_lbl} 里最容易踩坑的前提条件或边界是什么？"
        )
    else:
        from ..harness import expression
        ai_followup, _ = expression.sanitize_learner_text(ai_followup, user_text=topic_lbl)

    note_hint = f"\n\n> 已保存 Markdown 笔记：`{body.note_path}` · 已保留定稿逻辑链（{len(fin_chain.get('nodes') or [])} 个节点）" if body.note_path else f"\n\n> 已保留定稿逻辑链（{len(fin_chain.get('nodes') or [])} 个节点）"
    opening_md = (
        f"### 已承接上一轮学习摘要 · {topic_lbl}\n\n"
        f"{summary_md[:1600]}"
        f"{note_hint}\n\n---\n\n"
        f"**下一步思考**：{ai_followup}"
    )
    msg = sessions.add_message(
        sid,
        "assistant",
        opening_md,
        meta={
            "carried_summary_seed": True,
            "source_session_id": body.source_session_id,
            "note_path": body.note_path,
            "summary_finalized": True,
        },
    )
    dag = _build_session_logic_dag(sid)
    return {"ok": True, "session": sessions.get_session(sid), "message": msg, "logic_chain": dag}


@router.post("/sessions/{sid}/branch-session")
def branch_logic_to_new_session(sid: str, body: LogicBranchSessionIn):
    """从当前会话的某个逻辑节点（或详细子步骤/选中文本）衍生一个新会话，仅携带精炼跨会话摘要而非全部历史上下文。"""
    from .. import db

    parent = sessions.get_session(sid)
    if not parent:
        raise AppError("ERR_CHAT_SOURCE_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})

    dag = _build_session_logic_dag(sid)
    nodes = dag.get("nodes") or []
    target_nid = (body.node_id or "").strip()
    anchor_node = next((n for n in nodes if n["id"] == target_nid), None)
    if not anchor_node and body.message_id:
        anchor_node = next((n for n in nodes if body.message_id in (n.get("turn_mids") or [])), None)
    if not anchor_node and nodes:
        core_ns = [n for n in nodes if n["stage"] != "session_branch"]
        anchor_node = core_ns[-1] if core_ns else nodes[-1]

    focus_label = (body.step_title or (anchor_node["title"] if anchor_node else "") or (body.quote or "")[:22] or "分支追问").strip()
    anchor_subset = [n for n in nodes if n["stage"] not in ("session_branch", "session_origin")]
    if anchor_node and anchor_node in anchor_subset:
        anchor_subset = anchor_subset[: anchor_subset.index(anchor_node) + 1]

    summary_digest = _summarize_session_for_cross_link(
        parent,
        anchor_subset,
        focus_title=focus_label,
        quote=body.quote or "",
    )
    inherited_props = [f"- [源会话摘要 · {parent.get('title') or '源会话'}] {summary_digest}"]

    new_title = (body.title or f"支线 · {focus_label[:22]}").strip()
    child = sessions.create_session(
        title=new_title,
        mode=parent.get("mode") or "tutor",
        persona_id=parent.get("persona_id"),
        model_id=parent.get("model_id"),
        memory_strategy=parent.get("memory_strategy"),
        kb_ids=parent.get("kb_ids") or [],
        settings=parent.get("settings") or {},
        topic=focus_label[:32],
    )

    child_meta = dict(child.get("meta") or {})
    child_meta["parent_session_id"] = sid
    child_meta["branch_origin"] = {
        "parent_session_id": sid,
        "parent_session_title": parent.get("title") or "源会话",
        "parent_node_id": anchor_node["id"] if anchor_node else None,
        "parent_node_title": focus_label,
        "parent_message_id": body.message_id or (anchor_node.get("message_id") if anchor_node else None),
        "quote": (body.quote or "").strip()[:140],
        "summary_digest": summary_digest,
        "inherited_propositions": inherited_props,
        "created": db.now(),
    }
    child = sessions.update_session(child["id"], {"meta": child_meta})

    # 在父会话中同步登记下游分支会话，实现双向多会话图谱联动
    p_meta = dict(parent.get("meta") or {})
    p_dag = dict(p_meta.get("logic_dag_state") or {})
    p_links = list(p_dag.get("linked_sessions") or [])
    p_links.append({
        "session_id": child["id"],
        "title": new_title,
        "direction": "child",
        "from_node_id": anchor_node["id"] if anchor_node else None,
        "from_title": focus_label,
        "label": "新会话追问",
        "created": db.now(),
    })
    p_dag["linked_sessions"] = p_links
    p_meta["logic_dag_state"] = p_dag
    sessions.update_session(sid, {"meta": p_meta})

    return {
        "ok": True,
        "parent_session_id": sid,
        "child_session": child,
        "inherited_count": len(inherited_props),
    }


@router.post("/sessions/{sid}/link-session")
def link_existing_session(sid: str, body: LogicLinkSessionIn):
    """将当前会话与另一个已有会话建立双向知识逻辑关联。"""
    from .. import db

    s = sessions.get_session(sid)
    target = sessions.get_session(body.target_session_id)
    if not s or not target:
        raise AppError("ERR_CHAT_LINK_SESSION_NOT_FOUND", status_code=404)
    if sid == body.target_session_id:
        raise AppError("ERR_CHAT_LINK_SELF", status_code=400)

    dag = _build_session_logic_dag(sid)
    nodes = [n for n in (dag.get("nodes") or []) if n["stage"] != "session_branch"]
    from_nid = (body.from_node_id or "").strip() or (nodes[-1]["id"] if nodes else None)
    from_node = next((n for n in nodes if n["id"] == from_nid), None)
    from_title = from_node["title"] if from_node else (s.get("title") or "关联起点")

    target_dag = _build_session_logic_dag(target["id"])
    target_nodes = [n for n in (target_dag.get("nodes") or []) if n["stage"] != "session_branch"]
    src_summary = _summarize_session_for_cross_link(s, nodes, focus_title=from_title)
    target_summary = _summarize_session_for_cross_link(target, target_nodes)

    # 1. 当前会话记录关联伙伴会话（仅保存目标会话精炼摘要，绝不复制完整上下文）
    s_meta = dict(s.get("meta") or {})
    s_dag = dict(s_meta.get("logic_dag_state") or {})
    s_links = [x for x in list(s_dag.get("linked_sessions") or []) if x.get("session_id") != target["id"]]
    s_links.append({
        "session_id": target["id"],
        "title": target.get("title") or "关联会话",
        "direction": "peer",
        "from_node_id": from_nid,
        "from_title": from_title,
        "label": (body.label or "跨会话关联")[:14],
        "summary_digest": target_summary,
        "created": db.now(),
    })
    s_dag["linked_sessions"] = s_links
    s_meta["logic_dag_state"] = s_dag
    sessions.update_session(sid, {"meta": s_meta})

    # 2. 目标会话同步记录上游关联并仅继承源会话核心摘要
    inherited = [f"- [关联会话摘要 · {s.get('title') or '关联源会话'}] {src_summary}"]
    t_meta = dict(target.get("meta") or {})
    t_dag = dict(t_meta.get("logic_dag_state") or {})
    t_links = [x for x in list(t_dag.get("linked_sessions") or []) if x.get("session_id") != sid]
    t_links.append({
        "session_id": sid,
        "title": s.get("title") or "关联源会话",
        "direction": "upstream",
        "from_title": from_title,
        "message_id": from_node.get("message_id") if from_node else None,
        "summary_digest": src_summary,
        "inherited_propositions": inherited,
        "created": db.now(),
    })
    t_dag["linked_sessions"] = t_links
    t_meta["logic_dag_state"] = t_dag
    sessions.update_session(target["id"], {"meta": t_meta})

    return _build_session_logic_dag(sid)


@router.delete("/sessions/{sid}/link-session/{other_sid}")
def unlink_related_session(sid: str, other_sid: str):
    """解除两个会话之间的知识逻辑关联。"""
    for a_id, b_id in ((sid, other_sid), (other_sid, sid)):
        sess = sessions.get_session(a_id)
        if not sess:
            continue
        meta = dict(sess.get("meta") or {})
        bo = meta.get("branch_origin")
        if isinstance(bo, dict) and bo.get("parent_session_id") == b_id:
            meta.pop("branch_origin", None)
        if meta.get("parent_session_id") == b_id:
            meta.pop("parent_session_id", None)
        st = dict(meta.get("logic_dag_state") or {})
        st["linked_sessions"] = [x for x in list(st.get("linked_sessions") or []) if x.get("session_id") != b_id]
        meta["logic_dag_state"] = st
        sessions.update_session(a_id, {"meta": meta})
    return _build_session_logic_dag(sid)


@router.put("/sessions/{sid}/logic-chain")
def patch_session_logic_chain(sid: str, body: LogicDagPatchIn):
    """持久化更新知识逻辑链画布：节点移动、连线断开/恢复、跨支线连线、对话段落摘录节点与焦点切换。"""
    from .. import db

    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    s_meta = dict(s.get("meta") or {})
    st = dict(s_meta.get("logic_dag_state") or {})
    positions = dict(st.get("positions") or {})
    pruned = set(st.get("pruned_edges") or [])
    custom_edges = list(st.get("custom_edges") or [])
    clip_nodes = list(st.get("clip_nodes") or [])

    if body.reset_layout:
        positions = {}

    if body.positions:
        for nid, xy in body.positions.items():
            if isinstance(xy, dict) and "x" in xy and "y" in xy:
                positions[str(nid)] = {"x": round(float(xy["x"]), 1), "y": round(float(xy["y"]), 1)}

    if body.toggle_edge:
        eid = body.toggle_edge.strip()
        if eid in pruned:
            pruned.discard(eid)
        else:
            pruned.add(eid)

    if body.add_edge and isinstance(body.add_edge, dict):
        f_id = str(body.add_edge.get("from") or "").strip()
        t_id = str(body.add_edge.get("to") or "").strip()
        if f_id and t_id and f_id != t_id:
            eid = f"cw_{f_id}__{t_id}"
            pruned.discard(eid)
            if not any(e.get("id") == eid for e in custom_edges):
                custom_edges.append({
                    "id": eid,
                    "from": f_id,
                    "to": t_id,
                    "label": str(body.add_edge.get("label") or "合流上下文")[:16],
                    "wire_kind": str(body.add_edge.get("wire_kind") or "branch"),
                })

    if body.remove_edge:
        reid = body.remove_edge.strip()
        before_len = len(custom_edges)
        custom_edges = [e for e in custom_edges if e.get("id") != reid]
        if len(custom_edges) == before_len:
            pruned.add(reid)

    if body.add_clip and isinstance(body.add_clip, dict):
        cid = f"clip_{db.new_id()[:8]}"
        quote = str(body.add_clip.get("quote") or "").strip()
        title = str(body.add_clip.get("title") or quote[:24] or "摘录知识节点").strip()
        clip_item = {
            "id": cid,
            "title": title[:38],
            "summary": str(body.add_clip.get("summary") or quote)[:96],
            "quote": quote[:160],
            "message_id": body.add_clip.get("message_id"),
            "parent_id": body.add_clip.get("parent_id"),
            "x": body.add_clip.get("x"),
            "y": body.add_clip.get("y"),
        }
        clip_nodes.append(clip_item)
        if body.add_clip.get("set_focus"):
            st["focus_node_id"] = cid

    if body.remove_clip:
        rcid = body.remove_clip.strip()
        clip_nodes = [c for c in clip_nodes if c.get("id") != rcid]
        custom_edges = [e for e in custom_edges if e.get("from") != rcid and e.get("to") != rcid]
        positions.pop(rcid, None)
        if st.get("focus_node_id") == rcid:
            st["focus_node_id"] = None

    if body.focus_node_id is not None:
        st["focus_node_id"] = body.focus_node_id.strip() or None

    st["positions"] = positions
    st["pruned_edges"] = sorted(pruned)
    st["custom_edges"] = custom_edges
    st["clip_nodes"] = clip_nodes
    s_meta["logic_dag_state"] = st
    sessions.update_session(sid, {"meta": s_meta})
    return _build_session_logic_dag(sid)


_IMAGE_EXTS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
_CODE_TEXT_EXTS = {
    ".py", ".c", ".cpp", ".cc", ".h", ".hpp", ".js", ".mjs", ".ts", ".tsx", ".jsx",
    ".sql", ".java", ".rs", ".go", ".sh", ".bat", ".ps1", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".tex", ".log", ".xml", ".svg", ".css",
}
_MAX_UPLOAD_BYTES = 16 * 1024 * 1024


@router.post("/upload-attachment")
async def upload_attachment(request: Request) -> dict:
    """解析聊天框拍照/图片上传或文档/代码文件上传（返回图片 DataURL 或抽取后的文本）。"""
    ctype = request.headers.get("content-type", "")
    if not ctype.startswith("multipart/form-data"):
        raise AppError("ERR_CHAT_UPLOAD_MULTIPART_REQUIRED", status_code=400)
    form = await request.form()
    uploads = [v for key in ("file", "files") for v in form.getlist(key) if hasattr(v, "read") and hasattr(v, "filename")]
    if not uploads:
        raise AppError("ERR_CHAT_UPLOAD_MISSING", status_code=400)

    items: list[dict] = []
    errors: list[dict] = []
    first_exc: Exception | None = None
    for up in uploads:
        fname = ingest.safe_basename(up.filename) or "upload.bin"
        ext = ingest.file_ext(fname)
        raw_mime = (up.content_type or "").split(";")[0].strip().lower()
        try:
            data = await up.read(_MAX_UPLOAD_BYTES + 1)
            if len(data) > _MAX_UPLOAD_BYTES:
                raise DomainValueError("ERR_FILE_TOO_LARGE", status_code=400, params={"max_mb": 16})
            if not data:
                raise DomainValueError("ERR_CHAT_UPLOAD_EMPTY", status_code=400)

            if raw_mime.startswith("image/") or ext in _IMAGE_EXTS:
                mime = raw_mime if raw_mime.startswith("image/") else _IMAGE_EXTS.get(ext, "image/png")
                b64 = base64.b64encode(data).decode("ascii")
                items.append({
                    "kind": "image",
                    "filename": fname,
                    "mime": mime,
                    "size": len(data),
                    "data_url": f"data:{mime};base64,{b64}",
                })
            elif ext in ingest.SUPPORTED_EXTS:
                pages = ingest.extract_text(fname, data)
                full_txt = "\n\n".join(p["text"] for p in pages if p.get("text")).strip()
                items.append({
                    "kind": "document",
                    "filename": fname,
                    "size": len(data),
                    "chars": len(full_txt),
                    "text": full_txt[:32000],
                })
            elif ext in _CODE_TEXT_EXTS or raw_mime.startswith("text/"):
                full_txt = ingest.decode_bytes(data).replace("\r\n", "\n").strip()
                try:
                    from ..harness import code_runner
                    code_runner.mirror_uploaded_file(fname, full_txt)
                except Exception:  # noqa: BLE001
                    pass
                items.append({
                    "kind": "code" if ext in _CODE_TEXT_EXTS else "document",
                    "filename": fname,
                    "size": len(data),
                    "chars": len(full_txt),
                    "text": full_txt[:32000],
                })
            else:
                raise DomainValueError(
                    "ERR_CHAT_UPLOAD_TYPE_UNSUPPORTED",
                    status_code=400,
                    params={"format": ext or raw_mime},
                )
        except ValueError as e:
            if first_exc is None:
                first_exc = e
            err_code = e.error_code if isinstance(e, AppError) else "ERR_INVALID_REQUEST"
            err_params = dict(e.params) if isinstance(e, AppError) else {"reason": str(e)}
            errors.append({
                "filename": fname,
                "error": err_code if isinstance(e, AppError) else str(e),
                "error_code": err_code,
                "params": err_params,
            })
        finally:
            await up.close()

    if not items and errors:
        if first_exc is not None:
            reraise_app_error(first_exc, status_code=400)
        raise AppError(
            str(errors[0].get("error_code") or "ERR_INVALID_REQUEST"),
            status_code=400,
            params=errors[0].get("params") if isinstance(errors[0].get("params"), dict) else None,
        )
    return {"items": items, "errors": errors}


class SendIn(BaseModel):
    content: str = ""
    images: list[str] | None = None
    attachments: list[dict] | None = None
    skills: list[str] | None = None
    logic_parent_id: str | None = None


@router.post("/sessions/{sid}/send")
async def send(sid: str, body: SendIn):
    return _sse(
        agent.run_turn(
            sid,
            body.content,
            images=body.images,
            attachments=body.attachments,
            skills=body.skills,
            logic_parent_id=body.logic_parent_id,
        )
    )


@router.post("/sessions/{sid}/regenerate")
async def regenerate(sid: str):
    try:
        from ..harness import context as _ctx
        _ctx.invalidate(sid)
    except Exception:  # noqa: BLE001
        pass
    return _sse(agent.run_turn(sid, regenerate=True))


class EditIn(BaseModel):
    message_id: str
    content: str


@router.post("/sessions/{sid}/edit")
async def edit(sid: str, body: EditIn):
    return _sse(agent.run_turn(sid, body.content, edit_message_id=body.message_id))


@router.post("/runs/{run_id}/cancel")
async def cancel(run_id: str):
    return {"ok": agent.cancel(run_id)}


class ApproveIn(BaseModel):
    call_id: str
    allow: bool = True
    decision: str | None = None  # approve_once | allow_session | reject


@router.post("/runs/{run_id}/approve")
async def approve(run_id: str, body: ApproveIn):
    return {"ok": agent.approve(run_id, body.call_id, body.allow, decision=body.decision)}


class SteerIn(BaseModel):
    text: str


@router.post("/runs/{run_id}/steer")
async def steer(run_id: str, body: SteerIn):
    """生成中途插话纠偏：将学习者补充要求注入本轮步间队列。"""
    return {"ok": agent.steer(run_id, body.text)}


@router.get("/sessions/{sid}/checkpoints")
def session_checkpoints(sid: str):
    from ..harness import checkpoints
    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return {"session_id": sid, "by_run": checkpoints.list_session_checkpoints(sid)}


@router.get("/runs/{run_id}/checkpoints")
def run_checkpoints(run_id: str):
    from ..harness import checkpoints
    return {"run_id": run_id, "items": checkpoints.list_run_checkpoints(run_id)}


@router.post("/runs/{run_id}/revert")
def revert_run(run_id: str):
    """一键撤回指定轮次的全部笔记、练习区代码与工程项目文件写操作（字节级无损还原）。"""
    from ..harness import checkpoints
    return checkpoints.revert_run(run_id)


class EndIn(BaseModel):
    style: str | None = None


@router.post("/sessions/{sid}/end")
async def end(sid: str, body: EndIn):
    return await session_end.create_draft(sid, body.style)


class MessageDraftIn(BaseModel):
    message_id: str | None = None
    title: str | None = None
    body: str | None = None
    folder: str | None = None
    subject: str | None = None
    style: str | None = None


@router.post("/sessions/{sid}/message-draft")
async def create_message_draft(sid: str, body: MessageDraftIn):
    return await session_end.create_message_draft(
        sid,
        message_id=body.message_id or "",
        title=body.title or "",
        body=body.body or "",
        folder=body.folder or "",
        subject=body.subject or "",
        style_id=body.style,
    )


@router.get("/drafts")
def drafts(status: str | None = "pending", session_id: str | None = None):
    return session_end.list_drafts(status if status != "all" else None, session_id=session_id)


@router.get("/drafts/{did}")
def draft(did: str):
    d = session_end.get_draft(did)
    if not d:
        raise AppError("ERR_CHAT_DRAFT_NOT_FOUND", status_code=404, params={"draft_id": did})
    return d


class AcceptIn(BaseModel):
    title: str | None = None
    body: str | None = None
    folder: str | None = None
    subject: str | None = None
    accepted_links: list[int] | None = None
    links: list[dict] | None = None


@router.put("/drafts/{did}")
def update_draft(did: str, body: AcceptIn):
    try:
        return session_end.update_draft(did, body.model_dump(exclude_none=True))
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/drafts/{did}/restyle")
async def restyle_draft(did: str, body: EndIn):
    try:
        return await session_end.restyle_note_draft(did, body.style or "deep_logic")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/drafts/{did}/accept")
async def accept(did: str, body: AcceptIn):
    try:
        return await session_end.accept_draft(did, body.model_dump(exclude_none=True))
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/drafts/{did}/reject")
def reject(did: str):
    session_end.reject_draft(did)
    return {"ok": True}


class SignalIn(BaseModel):
    kind: str                    # quiz_correct | quiz_wrong | lost | easy | recall_good | recall_bad
    concept: str | None = None
    value: float | None = None


class HighlightItem(BaseModel):
    id: str
    text: str
    color: str = "amber"


class MessageHighlightsIn(BaseModel):
    highlights: list[HighlightItem] = []


@router.patch("/messages/{mid}/highlights")
def update_message_highlights(mid: str, body: MessageHighlightsIn):
    """保存学习者在某条回答中划词标黄的重点片段（持久化在 message.meta.highlights，供复习与深度笔记自动引用）。"""
    import re

    m = sessions.get_message(mid)
    if not m:
        raise AppError("ERR_CHAT_MESSAGE_NOT_FOUND", status_code=404, params={"message_id": mid})
    cleaned: list[dict] = []
    seen_txt: set[str] = set()
    for item in (body.highlights or [])[:30]:
        txt = re.sub(r"\s+", " ", str(item.text or "")).strip()[:360]
        if len(txt) < 2 or txt in seen_txt:
            continue
        seen_txt.add(txt)
        cleaned.append({
            "id": str(item.id or f"hl_{len(cleaned) + 1}")[:40],
            "text": txt,
            "color": str(item.color or "amber")[:16],
        })
    meta = dict(m.get("meta") or {})
    meta["highlights"] = cleaned
    sessions.update_message(mid, {"meta": meta})
    return {"ok": True, "message_id": mid, "highlights": cleaned}


class PlanStateIn(BaseModel):
    steps: list[dict] | None = None
    focus: str | None = None
    collapsed: bool | None = None


class PlanStepPatchIn(BaseModel):
    status: str | None = None
    note: str | None = None
    title: str | None = None
    auto_advance: bool = True


@router.get("/sessions/{sid}/plan")
def get_session_plan(sid: str):
    """获取当前会话的多步骤计划状态（<3 步保持隐身 active=False）。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return {"session_id": sid, **plan_state.get_plan(sid)}


@router.put("/sessions/{sid}/plan")
def put_session_plan(sid: str, body: PlanStateIn):
    """设置或更新当前会话计划状态（严格遵守 <3 步隐身规则）。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    try:
        plan = plan_state.set_plan(
            sid,
            steps=body.steps,
            focus=body.focus,
            collapsed=body.collapsed,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    return {"session_id": sid, **plan}


@router.patch("/sessions/{sid}/plan/steps/{step_id}")
def patch_session_plan_step(sid: str, step_id: str, body: PlanStepPatchIn):
    """更新单个计划步骤状态或备注，完成当前步时自动推进焦点到下一个待办步。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    try:
        plan = plan_state.update_step(
            sid,
            step_id,
            status=body.status,
            note=body.note,
            title=body.title,
            auto_advance=body.auto_advance,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    return {"session_id": sid, **plan}


@router.delete("/sessions/{sid}/plan")
def delete_session_plan(sid: str):
    """清空并隐藏当前会话的计划状态。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return {"session_id": sid, **plan_state.clear_plan(sid)}


@router.post("/sessions/{sid}/plan/restore")
def restore_session_plan(sid: str, body: dict):
    """从跨端同步会话载荷精确还原已完成、当前焦点与待办步骤。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    try:
        plan = plan_state.restore_plan_from_payload(sid, body or {})
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    return {"session_id": sid, **plan}


@router.post("/sessions/{sid}/compact")
async def compact_session_history(sid: str):
    """手动一键压缩早期对话上下文，释放窗口预算并保持最近核心轮次不断裂。"""
    from ..harness import plan_state as _plan_state

    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    rows = sessions.list_messages(sid)
    meta = dict(s.get("meta") or {})
    upto = meta.get("compacted_upto")
    if upto:
        ids = [r["id"] for r in rows]
        if upto in ids:
            rows = rows[ids.index(upto) + 1 :]
    if len(rows) < 4:
        return {"ok": True, "compacted": 0, "summary": _plan_state.strip_plan_marker(s.get("summary") or "")}

    keep_from = max(1, len(rows) - 4)
    while keep_from > 0 and rows[keep_from]["role"] != "user":
        keep_from -= 1
    if keep_from <= 0:
        return {"ok": True, "compacted": 0, "summary": _plan_state.strip_plan_marker(s.get("summary") or "")}

    old = rows[:keep_from]
    prev_sum = _plan_state.strip_plan_marker(s.get("summary") or "")
    summary = await agent.compact_rows(sid, old, prev_summary=prev_sum, timeout=18.0)

    meta["compacted_upto"] = old[-1]["id"]
    stored_sum = _plan_state.preserve_plan_in_summary(sid, summary)
    sessions.update_session(sid, {"summary": stored_sum, "meta": meta})
    ctxeng.invalidate(sid)
    return {"ok": True, "compacted": len(old), "summary": summary}


@router.post("/sessions/{sid}/signal")
async def signal(sid: str, body: SignalIn):
    """前端交互信号（小测作答、没听懂、太简单）→ 学习者模型与掌握度。"""
    out: dict = {"ok": True}
    try:
        from ..learn import learner
        cid, subject = None, None
        if body.concept:
            try:
                from ..graph import graph
                c = graph.find_concept(body.concept)
                if c:
                    cid, subject = c["id"], c.get("subject")
            except ImportError:
                pass
        learner.record_signal(body.kind, cid, body.value, subject)
        s = sessions.get_session(sid) or {}
        meta = s.get("meta") or {}
        sig = (meta.get("signals") or [])[-9:] + [body.kind]
        meta["signals"] = sig
        sessions.update_session(sid, {"meta": meta})
        out["adapt"] = learner.adapt_state(sig)
        if cid:
            from ..graph import graph
            out["concept"] = graph.get_concept(cid)
    except ImportError:
        pass
    return out
