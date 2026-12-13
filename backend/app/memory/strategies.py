"""7 种可切换记忆策略实现（SPEC §5）：V0–V6。"""
from __future__ import annotations

import json
import re
from typing import Any

import numpy as np

from .. import accel, config, db
from ..providers.base import ToolSpec
from ..providers.mock import register_mock
from ..providers.registry import embed_texts, llm_for
from ..util import cosine, count_tokens, from_blob, to_blob, top_k_cosine, truncate_tokens
from .base import ContextPack, LearningEvent, MemoryStrategy

V2_MEMORY_CHAR_LIMIT = 2200  # 对标 Hermes MEMORY.md 的硬字符上限（超出拒写并倒逼模型主动合并精简）
FROZEN_SNAPSHOT_CHAR_LIMIT = 1800  # 会话级冻结核心记忆硬上限（~600 tokens，100% 吃满 KV 提示缓存）

CONSOLIDATE_PROMPT = """你是长期学习记忆整理器。下面是一组较早的学习片段，请合并重复信息、保留最新进展与关键薄弱点，浓缩成 1-3 条极简中文陈述（总字数不超过 180 字）。
内容：
{items}
只输出 JSON：{{"summary": "浓缩后的阶段记忆"}}"""


# =================================================================== 离线模拟处理器
def _last_content(req) -> str:
    return req.messages[-1].content if req.messages else ""


def _mock_mem_extract(req) -> str:
    txt = _last_content(req)
    body = txt.split("事件内容：", 1)[-1].strip()
    facts: list[str] = []
    for line in re.split(r"[。\n；;！!]", body):
        s = line.strip()
        if not s:
            continue
        if any(k in s for k in ("喜欢", "偏好", "擅长", "目标", "考研", "卡在", "卡住", "不会", "不懂", "错", "学会", "掌握", "搞懂", "做对", "记住", "习惯")):
            facts.append(s[:120])
    if not facts and len(body) > 6 and ("我" in body or "学" in body):
        facts.append(body[:100])
    return json.dumps({"facts": facts[:3]}, ensure_ascii=False)


def _mock_session_summary(req) -> str:
    txt = _last_content(req).split("内容：", 1)[-1].strip()
    first = re.sub(r"\s+", " ", txt)[:160]
    return json.dumps({"summary": f"学习记录：{first}"}, ensure_ascii=False)


_TRIVIAL_MEMORY_RE = re.compile(
    r"^(?:你好|您好|嗨|哈喽|早上好|下午好|晚上好|谢谢|感谢|好的|明白|收到|嗯|哦|测试|hi|hello|hey|ok|okay|thanks|thank you)[!！。.,，?？\s]*$",
    re.I,
)
_NOISY_MEMORY_RE = re.compile(
    r"(?:只输出\s*JSON|\{\"triples\"|\{\"facts\"|的前置概念出发|带我循序渐进理解)",
    re.I,
)


def _is_noisy_memory_text(text: str | None) -> bool:
    s = str(text or "").strip()
    if not s or len(s) < 3:
        return True
    if _TRIVIAL_MEMORY_RE.match(s):
        return True
    if _NOISY_MEMORY_RE.search(s):
        return True
    # 过滤「用户 记录 你好」或「用户 掌握 的xxx」类残缺三元组
    parts = s.split()
    if len(parts) >= 3 and parts[0] == "用户":
        obj = " ".join(parts[2:]).strip()
        if not obj or obj.startswith(("的", "了", "吗", "呢")) or _TRIVIAL_MEMORY_RE.match(obj):
            return True
    return False


def _mock_triples(req) -> str:
    raw_txt = _last_content(req).split("事件：", 1)[-1].strip()
    txt = re.split(r"\n\s*只输出\b", raw_txt, maxsplit=1)[0].strip()
    if _is_noisy_memory_text(txt):
        return json.dumps({"triples": []}, ensure_ascii=False)
    triples: list[dict[str, str]] = []
    # 识别状态与偏好模式
    patterns = [
        (r"(?:学会了?|掌握了?|搞懂了?|做对了?|已掌握)\s*([A-Za-z0-9\u4e00-\u9fff·（）()_+-]{2,20})", "掌握"),
        (r"(?:卡在|卡住于?|不会|不懂|错在|混淆了?)\s*([A-Za-z0-9\u4e00-\u9fff·（）()_+-]{2,20})", "卡住"),
        (r"(?:喜欢|偏好)\s*([A-Za-z0-9\u4e00-\u9fff·（）()_+-]{2,20})", "偏好"),
        (r"(?:擅长|强项是)\s*([A-Za-z0-9\u4e00-\u9fff·（）()_+-]{2,20})", "擅长"),
        (r"(?:目标是|准备)\s*([A-Za-z0-9\u4e00-\u9fff·（）()_+-]{2,20})", "目标"),
        (r"(?:学习了?|在学|讲讲)\s*([A-Za-z0-9\u4e00-\u9fff·（）()_+-]{2,20})", "学习"),
    ]
    for pat, pred in patterns:
        for m in re.finditer(pat, txt):
            obj = re.sub(r"(?:了|吗|呢|呀|的)$", "", m.group(1).strip())
            if not obj or obj.startswith(("的", "了", "一下", "一点")) or "出发" in obj or len(obj) < 2:
                continue
            triples.append({"s": "用户", "p": pred, "o": obj})
    for m in re.finditer(r"([A-Za-z0-9\u4e00-\u9fff]{2,14})(?:与|和)([A-Za-z0-9\u4e00-\u9fff]{2,14})(?:相关|相似|同构|前置|有关)", txt):
        triples.append({"s": m.group(1), "p": "关联", "o": m.group(2)})
    if not triples and txt and len(txt) >= 8 and not _is_noisy_memory_text(txt):
        triples.append({"s": "用户", "p": "记录", "o": txt[:40]})
    return json.dumps({"triples": triples[:5]}, ensure_ascii=False)


def _mock_card(req) -> str:
    txt = _last_content(req).split("内容：", 1)[-1].strip()
    kws = list(dict.fromkeys(re.findall(r"[\u4e00-\u9fff]{2,6}|[A-Za-z]{3,12}", txt)))[:5]
    tags = ["学习记录"]
    if any(w in txt for w in ("错", "卡", "不会")):
        tags.append("难点")
    if any(w in txt for w in ("掌握", "学会", "做对")):
        tags.append("进展")
    return json.dumps({"keywords": kws, "tags": tags, "context": f"原子记忆：{txt[:90]}"}, ensure_ascii=False)


def _mock_evolve(req) -> str:
    txt = _last_content(req)
    m_old = re.search(r"旧上下文：(.+)", txt)
    m_new = re.search(r"新记忆：(.+)", txt)
    old_c = (m_old.group(1).strip() if m_old else "")[:80]
    new_c = (m_new.group(1).strip() if m_new else "")[:70]
    return json.dumps({"context": f"{old_c}；后续演化：{new_c}"}, ensure_ascii=False)


register_mock("mem_extract", _mock_mem_extract)
register_mock("mem_session_summary", _mock_session_summary)
register_mock("mem_triples", _mock_triples)
register_mock("mem_card", _mock_card)
register_mock("mem_evolve", _mock_evolve)


# =================================================================== 通用表操作助手
def _insert_item(strategy: str, kind: str, content: str, *, key: str = "", meta: dict | None = None,
                 vec: np.ndarray | None = None, importance: float = 0.6, valid_from: str | None = None,
                 valid_to: str | None = None, session_id: str | None = None, ts: str | None = None) -> str:
    iid = db.new_id()
    now = ts or db.now()
    db.insert("memory_items", {
        "id": iid, "strategy": strategy, "kind": kind, "key": key, "content": content,
        "meta": config.dumps(meta or {}), "embedding": to_blob(vec) if vec is not None else None,
        "importance": importance, "valid_from": valid_from or now, "valid_to": valid_to,
        "session_id": session_id, "created": now, "updated": now, "accessed": now,
    })
    return iid


def _list_items(strategy: str, kind: str | None = None, active_only: bool = False, limit: int = 300) -> list[dict[str, Any]]:
    sql = "SELECT * FROM memory_items WHERE strategy=?"
    params: list[Any] = [strategy]
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    if active_only:
        sql += " AND valid_to IS NULL"
    sql += " ORDER BY updated DESC, rowid DESC"
    if limit and limit > 0:
        sql += " LIMIT ?"
        params.append(int(limit))
    rows = db.q(sql, params)
    for r in rows:
        r["meta"] = config.loads(r.get("meta"), {})
    return rows


def _edit_or_delete(strategy: str, item_id: str, content: str | None) -> None:
    row = db.q1("SELECT id FROM memory_items WHERE id=? AND strategy=?", (item_id, strategy))
    if not row:
        raise ValueError(f"记忆条目不存在: {item_id}")
    if content is None:
        db.exec("DELETE FROM memory_items WHERE id=?", (item_id,))
    else:
        db.update("memory_items", "id", item_id, {"content": content, "updated": db.now()})


def _pack_frozen_lines(entries: list[tuple[str, str]], max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
    """按硬字符预算将 (item_id, line) 打包为会话级冻结核心记忆块，永不静默截断单行。"""
    cap = max(200, int(max_chars or FROZEN_SNAPSHOT_CHAR_LIMIT))
    lines: list[str] = []
    ids: list[str] = []
    used = 0
    for iid, raw_line in entries:
        ln = str(raw_line or "").strip()
        if not ln:
            continue
        add_len = len(ln) + (1 if lines else 0)
        if used + add_len > cap:
            continue
        lines.append(ln)
        if iid:
            ids.append(iid)
        used += add_len
    return "\n".join(lines), ids


async def _distill_older_entries(texts: list[str], prefix: str = "阶段学习回顾") -> str:
    """整理较旧记忆：当 memory 路由配置了真实 LLM 时做语义合并蒸馏；否则退回紧凑规则去重摘要。"""
    cleaned = [str(t or "").strip() for t in texts if str(t or "").strip()]
    if not cleaned:
        return ""
    try:
        llm = llm_for("memory")
        if str(llm.model.get("provider") or "").lower() != "mock":
            joined = "\n".join(f"- {t[:140]}" for t in cleaned[:14])
            data = await llm.json(
                CONSOLIDATE_PROMPT.format(items=joined),
                purpose="mem_consolidate",
                default={},
            )
            if isinstance(data, dict) and str(data.get("summary") or "").strip():
                return f"{prefix}：{str(data['summary']).strip()[:240]}"
    except Exception:  # noqa: BLE001
        pass
    digest = "；".join(t[:70] for t in cleaned[:10])
    return f"{prefix}：{digest[:220]}" if digest else ""


async def _rank_items(query: str, rows: list[dict[str, Any]], k: int = 8) -> list[tuple[dict[str, Any], float]]:
    """基于 C++17 SSE4.2 批量余弦相似度 + 词项命中 + 重要度 + 时效的多信号排序。"""
    if not rows:
        return []
    qvec = np.asarray((await embed_texts([query]))[0], dtype=np.float32)
    qdim = int(qvec.size)
    sims = np.zeros(len(rows), dtype=np.float32)
    valid_indices: list[int] = []
    valid_vecs: list[np.ndarray] = []
    for idx, r in enumerate(rows):
        emb = from_blob(r.get("embedding"))
        if emb is not None and int(emb.size) == qdim:
            valid_indices.append(idx)
            valid_vecs.append(emb)
    if valid_vecs:
        mat = np.stack(valid_vecs).astype(np.float32, copy=False)
        batch_scores = accel.batch_cosine(mat, qvec)
        for pos, sc_val in zip(valid_indices, batch_scores):
            sims[pos] = sc_val

    q_terms = set(re.findall(r"[\u4e00-\u9fff]{2,4}|[a-z0-9]{2,}", query.lower()))
    scored: list[tuple[dict[str, Any], float]] = []
    for idx, r in enumerate(rows):
        sim = float(sims[idx])
        txt = (r.get("content") or "") + " " + (r.get("key") or "")
        hit = sum(1 for t in q_terms if t in txt.lower())
        recency = max(0.0, 1.0 - idx * 0.015)
        score = sim * 0.65 + min(0.35, hit * 0.12) + float(r.get("importance") or 0.5) * 0.1 + recency * 0.05
        scored.append((r, round(score, 4)))
    scored.sort(key=lambda x: -x[1])
    return scored[:k]


def _event_text(ev: LearningEvent) -> str:
    if ev.kind == "quiz":
        st = "做对" if ev.data.get("correct") else f"做错（错因：{ev.data.get('cause', '未知')}）"
        return f"练习「{ev.data.get('concept', '')}」{st}：{ev.content}"
    if ev.kind == "signal":
        return f"学习信号 {ev.data.get('signal', ev.content)}（概念：{ev.data.get('concept', '')}）"
    return ev.content or json.dumps(ev.data, ensure_ascii=False)


# =================================================================== V0 · 滑动窗口基线
class V0SlidingWindow(MemoryStrategy):
    id = "v0"
    name = "V0 · 滑动窗口（基线）"
    description = "不保存跨会话长期记忆，仅依赖当前会话最近对话窗口，用作实验对照组。"

    async def ingest(self, ev: LearningEvent) -> None:
        return None

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        return ContextPack(self.id, "", [], 0, [])

    def edit(self, item_id: str, content: str | None) -> None:
        raise ValueError("V0 不存储长期记忆条目")


# =================================================================== V1 · ChatGPT 式（显式事实 + 历史会话摘要）
EXTRACT_PROMPT = """从下面的学习事件中提取值得长期记住的事实（如学习目标、偏好、已掌握概念、薄弱点/错题、近期进展）。
如果没有值得长期保存的事实，返回空数组。每条事实用一句简短陈述表达。
事件类型：{kind}
事件内容：{text}
只输出 JSON：{{"facts": ["事实1"]}}"""

SESSION_SUM_PROMPT = """请将下面这次学习会话总结为 1-2 句情节摘要（包含主题、掌握情况、卡住的地方）。
内容：{text}
只输出 JSON：{{"summary": "摘要"}}"""


class V1ChatGPTMemory(MemoryStrategy):
    id = "v1"
    name = "V1 · ChatGPT 式（显式记忆 + 会话摘要）"
    description = "自动抽取长期显式事实列表，并在会话结束时生成历史对话摘要做向量检索。"

    async def ingest(self, ev: LearningEvent) -> None:
        if ev.kind == "message" and ev.role == "assistant":
            return
        text = _event_text(ev).strip()
        if not text:
            return
        if ev.kind == "session_end":
            data = await llm_for("memory").json(SESSION_SUM_PROMPT.format(text=truncate_tokens(text, 1200)),
                                                purpose="mem_session_summary", default={"summary": text[:160]})
            s = (data or {}).get("summary") or text[:160]
            vec = (await embed_texts([s]))[0]
            _insert_item(self.id, "episode", s, key=ev.data.get("title", ""), vec=vec,
                         importance=0.7, session_id=ev.session_id, ts=ev.ts)
            return
        data = await llm_for("memory").json(EXTRACT_PROMPT.format(kind=ev.kind, text=truncate_tokens(text, 600)),
                                            purpose="mem_extract", default={"facts": []})
        facts = [str(f).strip() for f in ((data or {}).get("facts") or []) if str(f).strip()]
        if not facts:
            return
        vecs = await embed_texts(facts)
        existing = _list_items(self.id, kind="fact")
        for f, v in zip(facts, vecs):
            # 近似去重
            dup = next((r for r in existing if r.get("embedding") and cosine(v, from_blob(r["embedding"])) > 0.90), None)
            if dup:
                db.update("memory_items", "id", dup["id"], {"content": f, "embedding": to_blob(v), "updated": ev.ts})
            else:
                _insert_item(self.id, "fact", f, vec=v, importance=0.65, session_id=ev.session_id, ts=ev.ts)

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        rows = _list_items(self.id)
        ranked = await _rank_items(query, rows, k=10)
        lines: list[str] = []
        items: list[dict[str, Any]] = []
        used = 0
        for r, sc in ranked:
            line = f"- [{'会话摘要' if r['kind'] == 'episode' else '记忆'}] {r['content']}"
            t = count_tokens(line)
            if used + t > budget:
                break
            lines.append(line)
            used += t
            items.append({"id": r["id"], "kind": r["kind"], "content": r["content"], "score": sc})
        text = truncate_tokens("\n".join(lines), budget) if lines else ""
        return ContextPack(self.id, text, items, count_tokens(text), [])

    async def consolidate(self) -> dict[str, Any]:
        """去重近似事实并限制长期条目上限，避免无限增长。"""
        facts = _list_items(self.id, kind="fact", limit=400)
        episodes = _list_items(self.id, kind="episode", limit=120)
        removed = 0
        kept: list[tuple[dict[str, Any], np.ndarray | None]] = []
        for r in facts:
            emb = from_blob(r.get("embedding"))
            is_dup = False
            if emb is not None:
                for _, kemb in kept:
                    if kemb is not None and len(kemb) == len(emb) and cosine(emb, kemb) >= 0.90:
                        is_dup = True
                        break
            if is_dup:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                removed += 1
            else:
                kept.append((r, emb))
        if len(kept) > 120:
            for r, _ in kept[120:]:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                removed += 1
        if len(episodes) > 24:
            for r in episodes[24:]:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                removed += 1
        return {"strategy": self.id, "consolidated": removed}

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        facts = sorted(
            _list_items(self.id, kind="fact", limit=60),
            key=lambda r: (-float(r.get("importance") or 0.5), str(r.get("updated") or "")),
        )
        return _pack_frozen_lines([(r["id"], f"- {r['content']}") for r in facts[:14]], max_chars=max_chars)

    def inspect(self) -> list[dict[str, Any]]:
        return [{"id": r["id"], "kind": r["kind"], "content": r["content"], "updated": r["updated"]}
                for r in _list_items(self.id)]

    def edit(self, item_id: str, content: str | None) -> None:
        _edit_or_delete(self.id, item_id, content)


# =================================================================== V2 · Claude 式（Markdown 记忆文件 + memory 工具）
MEMORY_TOOL_SPEC = ToolSpec(
    name="memory",
    description="读写 _memories/ 目录下的 Markdown 记忆文件（command: view | create | str_replace | insert | delete | rename）。",
    parameters={
        "type": "object",
        "properties": {
            "command": {"type": "string", "enum": ["view", "create", "str_replace", "insert", "delete", "rename"]},
            "path": {"type": "string", "description": "相对 _memories/ 的文件路径，例如 learner_profile.md"},
            "file_text": {"type": "string"},
            "old_str": {"type": "string"},
            "new_str": {"type": "string"},
            "insert_line": {"type": "integer"},
            "new_path": {"type": "string"},
        },
        "required": ["command"],
    },
)


def _safe_mem_path(rel: str | None) -> str:
    p = (rel or "").strip().replace("\\", "/").lstrip("/")
    if p.startswith("_memories/"):
        p = p[len("_memories/"):]
    if ".." in p.split("/"):
        raise ValueError("非法记忆文件路径")
    if p and not p.endswith(".md"):
        p += ".md"
    return f"_memories/{p}" if p else "_memories"


class V2ClaudeFiles(MemoryStrategy):
    id = "v2"
    name = "V2 · Claude 式（记忆文件 + 工具读写）"
    description = "把记忆存为笔记库 _memories/ 下的标准 Markdown 文件，AI 可用 memory 工具增删改查，用户也可直接编辑。"

    def _vault(self):
        try:
            from ..vault import store
            return store
        except ImportError:
            return None

    def _read_file(self, rel: str) -> str | None:
        vp = _safe_mem_path(rel)
        st = self._vault()
        if st:
            n = st.read_note(vp)
            return n["body"] if n else None
        r = db.q1("SELECT content FROM memory_items WHERE strategy='v2' AND key=?", (vp,))
        return r["content"] if r else None

    def _write_file(self, rel: str, body: str) -> str:
        vp = _safe_mem_path(rel)
        st = self._vault()
        if st:
            st.write_note(vp, body=body, frontmatter={"type": "memory", "strategy": "v2"}, origin="ai")
        existing = db.q1("SELECT id FROM memory_items WHERE strategy='v2' AND key=?", (vp,))
        if existing:
            db.update("memory_items", "id", existing["id"], {"content": body, "updated": db.now()})
        else:
            _insert_item("v2", "file", body, key=vp)
        return vp

    def _list_files(self) -> list[dict[str, Any]]:
        st = self._vault()
        files: dict[str, dict[str, Any]] = {}
        if st:
            for n in st.list_notes("_memories"):
                note = st.read_note(n["path"])
                files[n["path"]] = {"id": n["path"], "kind": "file", "key": n["path"],
                                    "content": (note or {}).get("body", ""), "updated": n.get("mtime")}
        for r in _list_items("v2", kind="file"):
            files.setdefault(r["key"], {"id": r["key"], "kind": "file", "key": r["key"],
                                        "content": r["content"], "updated": r["updated"]})
        return list(files.values())

    async def ingest(self, ev: LearningEvent) -> None:
        if ev.kind == "message" and ev.role == "assistant":
            return
        text = _event_text(ev).strip()
        if not text:
            return
        data = await llm_for("memory").json(EXTRACT_PROMPT.format(kind=ev.kind, text=truncate_tokens(text, 600)),
                                            purpose="mem_extract", default={"facts": []})
        facts = [str(f).strip() for f in ((data or {}).get("facts") or []) if str(f).strip()]
        if not facts and ev.kind == "session_end":
            facts = [f"会话总结：{text[:120]}"]
        if not facts:
            return
        cur = self._read_file("learner_profile.md") or "# 学习者记忆档案\n\n## 记录\n"
        lines = [ln for ln in cur.splitlines() if ln.strip()]
        for f in facts:
            # 若已有同一知识点的旧难点记录而新事实表示已掌握，追加更新标记
            lines.append(f"- [{ev.ts[:10]}] {f}")
        if len(lines) > 60:
            lines = lines[:3] + lines[-55:]
        body = "\n".join(lines) + "\n"
        # 后台自动写入保持在硬预算内，避免撑爆静态冻结块
        while len(body) > V2_MEMORY_CHAR_LIMIT and len(lines) > 4:
            lines.pop(2)
            body = "\n".join(lines) + "\n"
        self._write_file("learner_profile.md", body)

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        files = self._list_files()
        if not files:
            return ContextPack(self.id, "记忆目录 _memories/ 当前为空（可用 memory 工具创建）。", [], 18, [MEMORY_TOOL_SPEC])
        dir_listing = "记忆文件目录：" + "、".join(f["key"] for f in files)
        # 按相关性挑行与文件
        q_terms = set(re.findall(r"[\u4e00-\u9fff]{2,4}|[a-z0-9]{2,}", query.lower()))
        snippets: list[tuple[float, dict[str, Any], str]] = []
        for f in files:
            matched_lines = []
            for ln in (f["content"] or "").splitlines():
                if not ln.strip() or ln.startswith("#"):
                    continue
                sc = sum(1 for t in q_terms if t in ln.lower())
                if sc > 0:
                    matched_lines.append((sc, ln))
            matched_lines.sort(key=lambda x: -x[0])
            chosen = [ln for _, ln in matched_lines[:6]] or [ln for ln in (f["content"] or "").splitlines()[-6:] if ln.strip()]
            body = "\n".join(chosen)
            total_sc = sum(s for s, _ in matched_lines[:6]) + (2.0 if "learner_profile" in f["key"] else 0.5)
            snippets.append((total_sc, f, body))
        snippets.sort(key=lambda x: -x[0])
        parts = [dir_listing]
        items = []
        used = count_tokens(dir_listing)
        for sc, f, body in snippets:
            block = f"### {f['key']}\n{truncate_tokens(body, max(80, budget // 2))}"
            t = count_tokens(block)
            if used + t > budget:
                break
            parts.append(block)
            used += t
            items.append({"id": f["key"], "kind": "file", "content": body, "score": round(sc, 2)})
        text = truncate_tokens("\n\n".join(parts), budget)
        return ContextPack(self.id, text, items, count_tokens(text), [MEMORY_TOOL_SPEC])

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        files = self._list_files()
        if not files:
            return "", []
        files.sort(key=lambda f: (0 if "learner_profile" in f["key"] else 1, f["key"]))
        entries: list[tuple[str, str]] = []
        for f in files[:3]:
            body = str(f.get("content") or "").strip()
            if not body:
                continue
            entries.append((f["key"], f"### {f['key']}\n{body[:min(900, max_chars)]}"))
        return _pack_frozen_lines(entries, max_chars=max_chars)

    def inspect(self) -> list[dict[str, Any]]:
        return self._list_files()

    def edit(self, item_id: str, content: str | None) -> None:
        vp = _safe_mem_path(item_id)
        st = self._vault()
        if content is None:
            if st and st.read_note(vp):
                st.delete_note(vp)
            db.exec("DELETE FROM memory_items WHERE strategy='v2' AND (id=? OR key=?)", (item_id, vp))
        else:
            self._write_file(vp, content)

    def clear(self) -> None:
        st = self._vault()
        if st:
            for n in st.list_notes("_memories"):
                try:
                    st.delete_note(n["path"])
                except Exception:  # noqa: BLE001
                    pass
        super().clear()

    async def call_tool(self, name: str, args: dict[str, Any]) -> str:
        if name != "memory":
            return f"未知工具: {name}"
        cmd = args.get("command")
        path = args.get("path") or ""

        def _budget_err(target_path: str, candidate: str) -> str | None:
            n_chars = len(candidate)
            if n_chars > V2_MEMORY_CHAR_LIMIT:
                over = n_chars - V2_MEMORY_CHAR_LIMIT
                return (
                    f"写入失败：记忆文件 {_safe_mem_path(target_path)} 将达到 {n_chars}/{V2_MEMORY_CHAR_LIMIT} 字"
                    f"（超出上限 {over} 字）。请先使用 str_replace 精简/合并旧条目，再重试写入。"
                )
            return None

        if cmd == "view":
            if not path or path.strip("/") in ("", "_memories"):
                files = self._list_files()
                return (
                    "记忆文件（单文件上限 " + str(V2_MEMORY_CHAR_LIMIT) + " 字）：\n"
                    + "\n".join(f"- {f['key']} ({len(f['content'])}/{V2_MEMORY_CHAR_LIMIT} 字)" for f in files)
                    if files
                    else "目录为空"
                )
            txt = self._read_file(path)
            if txt is None:
                return f"文件不存在: {path}"
            return f"[{_safe_mem_path(path)} · {len(txt)}/{V2_MEMORY_CHAR_LIMIT} 字]\n{txt}"
        if cmd == "create":
            new_body = args.get("file_text") or ""
            err = _budget_err(path or "notes.md", new_body)
            if err:
                return err
            vp = self._write_file(path or "notes.md", new_body)
            return f"已创建 {vp}（{len(new_body)}/{V2_MEMORY_CHAR_LIMIT} 字）"
        if cmd == "str_replace":
            txt = self._read_file(path)
            if txt is None:
                return f"文件不存在: {path}"
            old = args.get("old_str") or ""
            if old not in txt:
                return "未找到要替换的文本"
            updated = txt.replace(old, args.get("new_str") or "", 1)
            err = _budget_err(path, updated)
            if err:
                return err
            self._write_file(path, updated)
            return f"已更新 {_safe_mem_path(path)}（{len(updated)}/{V2_MEMORY_CHAR_LIMIT} 字）"
        if cmd == "insert":
            txt = self._read_file(path) or ""
            lines = txt.splitlines()
            idx = max(0, min(len(lines), int(args.get("insert_line") or len(lines))))
            lines.insert(idx, args.get("new_str") or args.get("file_text") or "")
            updated = "\n".join(lines) + "\n"
            err = _budget_err(path, updated)
            if err:
                return err
            self._write_file(path, updated)
            return f"已插入到 {_safe_mem_path(path)}（{len(updated)}/{V2_MEMORY_CHAR_LIMIT} 字）"
        if cmd == "delete":
            self.edit(path, None)
            return f"已删除 {_safe_mem_path(path)}"
        if cmd == "rename":
            txt = self._read_file(path)
            if txt is None:
                return f"文件不存在: {path}"
            new_vp = self._write_file(args.get("new_path") or "renamed.md", txt)
            self.edit(path, None)
            return f"已重命名为 {new_vp}"
        return f"未知 command: {cmd}"


# =================================================================== V3 · MemGPT / Letta 分层自管理记忆
V3_TOOLS = [
    ToolSpec("core_memory_append", "向常驻核心记忆块（persona | learner | goal）追加内容。",
             {"type": "object", "properties": {"block": {"type": "string", "enum": ["persona", "learner", "goal"]},
                                               "content": {"type": "string"}}, "required": ["block", "content"]}),
    ToolSpec("core_memory_replace", "替换核心记忆块中的片段。",
             {"type": "object", "properties": {"block": {"type": "string", "enum": ["persona", "learner", "goal"]},
                                               "old_content": {"type": "string"}, "new_content": {"type": "string"}},
              "required": ["block", "old_content", "new_content"]}),
    ToolSpec("archival_insert", "写入长期归档记忆（自动建立向量索引）。",
             {"type": "object", "properties": {"content": {"type": "string"}}, "required": ["content"]}),
    ToolSpec("archival_search", "在归档记忆中做语义检索。",
             {"type": "object", "properties": {"query": {"type": "string"}, "k": {"type": "integer"}}, "required": ["query"]}),
    ToolSpec("recall_search", "在过往对话回忆记忆中检索。",
             {"type": "object", "properties": {"query": {"type": "string"}, "k": {"type": "integer"}}, "required": ["query"]}),
]
CORE_LIMIT = 420


class V3MemGPTHierarchical(MemoryStrategy):
    id = "v3"
    name = "V3 · MemGPT / Letta 分层自管理"
    description = "操作系统式三级内存：常驻核心块（persona / learner / goal）+ 回忆检索 + 归档向量库 + 睡眠时整理。"

    def _ensure_core(self) -> dict[str, dict[str, Any]]:
        defaults = {
            "persona": "耐心、重直觉与数学结构之美的导师。",
            "learner": "",
            "goal": "",
        }
        blocks: dict[str, dict[str, Any]] = {}
        for k, val in defaults.items():
            row = db.q1("SELECT * FROM memory_items WHERE strategy='v3' AND kind='core' AND key=?", (k,))
            if not row:
                iid = _insert_item("v3", "core", val, key=k, importance=1.0)
                row = db.q1("SELECT * FROM memory_items WHERE id=?", (iid,))
            blocks[k] = row
        return blocks

    def _set_core(self, block: str, text: str, *, strict_budget: bool = False) -> tuple[bool, str]:
        blocks = self._ensure_core()
        if block not in blocks:
            raise ValueError(f"未知核心块: {block}")
        clean = (text or "").strip()
        if strict_budget and len(clean) > CORE_LIMIT:
            over = len(clean) - CORE_LIMIT
            return (
                False,
                f"写入失败：核心记忆块 {block} 将达到 {len(clean)}/{CORE_LIMIT} 字（超出上限 {over} 字）。"
                f"请先使用 core_memory_replace 精简/合并旧内容后再写入，或将较长细节写入 archival_insert。",
            )
        if len(clean) > CORE_LIMIT:
            # 后台自动写入溢出时，按条目边界保留最新段并把被挤出的早段沉淀，避免拦腰截断半句话
            segs = [s.strip() for s in re.split(r"[；;\n]+", clean) if s.strip()]
            kept: list[str] = []
            used = 0
            for seg in reversed(segs):
                add = len(seg) + (1 if kept else 0)
                if used + add > CORE_LIMIT and kept:
                    break
                kept.append(seg)
                used += add
            kept.reverse()
            clean = "；".join(kept)[-CORE_LIMIT:].strip()
        db.update("memory_items", "id", blocks[block]["id"], {"content": clean, "updated": db.now()})
        return True, f"{len(clean)}/{CORE_LIMIT} 字"

    async def ingest(self, ev: LearningEvent) -> None:
        text = _event_text(ev).strip()
        if not text:
            return
        vec = (await embed_texts([text]))[0]
        _insert_item("v3", "recall", text, key=ev.role or ev.kind, vec=vec, importance=0.5,
                     session_id=ev.session_id, ts=ev.ts)
        if ev.role == "assistant":
            return
        # 提取关键学习者更新写入 core / archival
        data = await llm_for("memory").json(EXTRACT_PROMPT.format(kind=ev.kind, text=truncate_tokens(text, 600)),
                                            purpose="mem_extract", default={"facts": []})
        for f in ((data or {}).get("facts") or []):
            fs = str(f).strip()
            if not fs:
                continue
            fv = (await embed_texts([fs]))[0]
            _insert_item("v3", "archival", fs, vec=fv, importance=0.75, session_id=ev.session_id, ts=ev.ts)
            blocks = self._ensure_core()
            target = "goal" if any(k in fs for k in ("目标", "考研", "考试", "计划")) else "learner"
            cur = blocks[target]["content"]
            merged = (cur + "；" + fs).strip("； ") if cur else fs
            self._set_core(target, merged)

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        blocks = self._ensure_core()
        core_lines = [f"[{k}] {b['content']}" for k, b in blocks.items() if b.get("content")]
        core_txt = "### 核心记忆块\n" + "\n".join(core_lines) if core_lines else ""
        items: list[dict[str, Any]] = [{"id": b["id"], "kind": f"core:{k}", "content": b["content"], "score": 1.0}
                                       for k, b in blocks.items() if b.get("content")]
        arch = await _rank_items(query, _list_items("v3", kind="archival"), k=6)
        rec = await _rank_items(query, _list_items("v3", kind="recall"), k=4)
        extra_lines: list[str] = []
        used = count_tokens(core_txt)
        for r, sc in arch + rec:
            tag = "归档" if r["kind"] == "archival" else "回忆"
            ln = f"- [{tag}] {r['content']}"
            t = count_tokens(ln)
            if used + t > budget:
                break
            extra_lines.append(ln)
            used += t
            items.append({"id": r["id"], "kind": r["kind"], "content": r["content"], "score": sc})
        full = "\n\n".join(p for p in (core_txt, "\n".join(extra_lines)) if p)
        text = truncate_tokens(full, budget)
        return ContextPack(self.id, text, items, count_tokens(text), list(V3_TOOLS))

    async def consolidate(self) -> dict[str, Any]:
        recalls = _list_items("v3", kind="recall")
        if len(recalls) <= 6:
            return {"strategy": self.id, "consolidated": 0}
        older = recalls[6:]
        summary = await _distill_older_entries([r["content"] for r in older[:15]], prefix="阶段整理摘要")
        if summary:
            vec = (await embed_texts([summary]))[0]
            _insert_item("v3", "archival", summary, vec=vec, importance=0.8)
        for r in older:
            db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
        return {"strategy": self.id, "consolidated": len(older)}

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        blocks = self._ensure_core()
        entries = [
            (b["id"], f"[{k}] {b['content']}")
            for k, b in blocks.items()
            if str(b.get("content") or "").strip()
        ]
        return _pack_frozen_lines(entries, max_chars=max_chars)

    def inspect(self) -> list[dict[str, Any]]:
        self._ensure_core()
        return [{"id": r["id"], "kind": f"{r['kind']}:{r['key']}" if r["key"] else r["kind"],
                 "content": r["content"], "updated": r["updated"]} for r in _list_items("v3")]

    def edit(self, item_id: str, content: str | None) -> None:
        _edit_or_delete("v3", item_id, content)

    async def call_tool(self, name: str, args: dict[str, Any]) -> str:
        blocks = self._ensure_core()
        if name == "core_memory_append":
            b = args.get("block", "learner")
            cur = blocks.get(b, {}).get("content", "")
            candidate = (cur + "\n" + (args.get("content") or "")).strip()
            ok, msg = self._set_core(b, candidate, strict_budget=True)
            return f"已追加到核心块 {b}（{msg}）" if ok else msg
        if name == "core_memory_replace":
            b = args.get("block", "learner")
            cur = blocks.get(b, {}).get("content", "")
            old_c = args.get("old_content") or ""
            if old_c and old_c not in cur:
                return f"未在核心块 {b} 中找到要替换的片段。"
            candidate = cur.replace(old_c, args.get("new_content") or "", 1) if old_c else (args.get("new_content") or "")
            ok, msg = self._set_core(b, candidate, strict_budget=True)
            return f"已更新核心块 {b}（{msg}）" if ok else msg
        if name == "archival_insert":
            c = (args.get("content") or "").strip()
            v = (await embed_texts([c]))[0]
            _insert_item("v3", "archival", c, vec=v, importance=0.8)
            return "已写入归档记忆"
        if name == "archival_search":
            hits = await _rank_items(args.get("query") or "", _list_items("v3", kind="archival"), k=int(args.get("k") or 5))
            return "\n".join(f"- {r['content']} ({sc})" for r, sc in hits) or "无匹配归档记忆"
        if name == "recall_search":
            hits = await _rank_items(args.get("query") or "", _list_items("v3", kind="recall"), k=int(args.get("k") or 5))
            return "\n".join(f"- {r['content']} ({sc})" for r, sc in hits) or "无匹配回忆"
        return f"未知工具: {name}"


# =================================================================== V4 · 时序知识图谱（Zep/Graphiti + HippoRAG）
TRIPLE_PROMPT = """请将下面的学习事件抽取为三元组 (s, p, o)。
主体通常为“用户”或概念名；谓词使用规范词：掌握 | 卡住 | 学习 | 偏好 | 擅长 | 目标 | 关联 | 前置。
事件：{text}
只输出 JSON：{{"triples": [{{"s": "用户", "p": "掌握", "o": "换元积分"}}]}}"""

EXCLUSIVE_PREDS = {
    "掌握": {"卡住", "不会", "薄弱"},
    "卡住": {"掌握"},
    "目标": {"目标"},
}

_PARAM_TOPIC_STEMS = ("每天", "每日", "每周", "时长", "分钟", "小时", "目标", "考试", "考研", "进度")


def _is_triple_conflict(p: str, old_p: str, old_o: str, new_o: str) -> bool:
    """判定新三元组 (s, p, new_o) 是否与旧三元组 (s, old_p, old_o) 语义冲突。"""
    if old_o == new_o and old_p == p:
        return False
    if old_p in EXCLUSIVE_PREDS.get(p, set()):
        if old_o == new_o or old_o in new_o or new_o in old_o or (p == "目标" and old_p == "目标"):
            return True
    # 同谓词参数化数值变更（如“每天学习75分钟”改为“每天学习30分钟”）
    if old_p == p and any(ch.isdigit() for ch in old_o) and any(ch.isdigit() for ch in new_o):
        if any(st in old_o and st in new_o for st in _PARAM_TOPIC_STEMS):
            return True
    return False


class V4TemporalGraph(MemoryStrategy):
    id = "v4"
    name = "V4 · 时序知识图谱（Graphiti + HippoRAG）"
    description = "将事件抽取为带有效期的时序三元组 (s, p, o)；状态变化时将旧边标记失效而非删除，支持历史追溯与子图扩散检索。"

    async def ingest(self, ev: LearningEvent) -> None:
        if ev.kind == "message" and ev.role == "assistant":
            return
        text = _event_text(ev).strip()
        if not text:
            return
        data = await llm_for("memory").json(TRIPLE_PROMPT.format(text=truncate_tokens(text, 500)),
                                            purpose="mem_triples", default={"triples": []})
        triples = [t for t in ((data or {}).get("triples") or []) if isinstance(t, dict) and t.get("s") and t.get("p") and t.get("o")]
        if not triples:
            return
        active = _list_items("v4", kind="triple", active_only=True)
        texts = [f"{t['s']} {t['p']} {t['o']}" for t in triples]
        vecs = await embed_texts(texts)
        for t, desc, v in zip(triples, texts, vecs):
            s, p, o = str(t["s"]).strip(), str(t["p"]).strip(), str(t["o"]).strip()
            key = f"{s}|{p}|{o}"
            # 冲突检测：互斥谓词或参数化数值更新时，将旧边标记 valid_to 保留历史轨迹
            for old in active:
                os_, op_, oo_ = (old.get("key") or "||").split("|", 2)
                if os_ == s and _is_triple_conflict(p, op_, oo_, o):
                    if old["key"] != key:
                        db.update("memory_items", "id", old["id"], {"valid_to": ev.ts, "updated": ev.ts})
            same = next((r for r in active if r.get("key") == key and r.get("valid_to") is None), None)
            if same:
                db.update("memory_items", "id", same["id"], {"updated": ev.ts})
            else:
                _insert_item("v4", "triple", desc, key=key, meta={"s": s, "p": p, "o": o},
                             vec=v, importance=0.8, valid_from=ev.ts, session_id=ev.session_id, ts=ev.ts)

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        all_rows = _list_items("v4", kind="triple")
        if not all_rows:
            return ContextPack(self.id, "", [], 0, [])
        ranked = await _rank_items(query, all_rows, k=12)
        # 1-hop 实体扩散（类 HippoRAG 子图激活）
        seed_entities: set[str] = set()
        for r, sc in ranked[:5]:
            m = r.get("meta") or {}
            if m.get("o") and m["o"] != "用户":
                seed_entities.add(m["o"])
            if m.get("s") and m["s"] != "用户":
                seed_entities.add(m["s"])
        seen = {r["id"] for r, _ in ranked}
        for r in all_rows:
            if r["id"] in seen:
                continue
            m = r.get("meta") or {}
            if m.get("s") in seed_entities or m.get("o") in seed_entities:
                ranked.append((r, 0.38))
                seen.add(r["id"])
        # 当前有效优先，但如果问题问历史（上周/之前/以前/曾经）也保留已失效边用于对比
        ask_hist = bool(re.search(r"上周|之前|以前|曾经|原来|变化|现在会", query))
        ranked.sort(key=lambda x: (0 if (x[0].get("valid_to") is None or ask_hist) else 1, -x[1]))
        lines: list[str] = []
        items: list[dict[str, Any]] = []
        used = 0
        for r, sc in ranked:
            vt = r.get("valid_to")
            vf = (r.get("valid_from") or "")[:10]
            status = f"有效自 {vf}" if not vt else f"历史 {vf}~{vt[:10]} 已失效/已更新"
            ln = f"- ({r['content']}) [{status}]"
            t = count_tokens(ln)
            if used + t > budget:
                break
            lines.append(ln)
            used += t
            items.append({"id": r["id"], "kind": "triple", "content": r["content"],
                          "valid_from": r.get("valid_from"), "valid_to": vt, "score": sc})
        text = truncate_tokens("\n".join(lines), budget)
        return ContextPack(self.id, text, items, count_tokens(text), [])

    async def consolidate(self) -> dict[str, Any]:
        """清理重复活动三元组并限制历史失效边规模。"""
        all_rows = _list_items("v4", kind="triple", limit=400)
        active = [r for r in all_rows if r.get("valid_to") is None]
        expired = [r for r in all_rows if r.get("valid_to") is not None]
        removed = 0
        seen_keys: set[str] = set()
        kept_active: list[dict[str, Any]] = []
        for r in active:
            k = str(r.get("key") or r.get("content") or "")
            if k and k in seen_keys:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                removed += 1
            else:
                if k:
                    seen_keys.add(k)
                kept_active.append(r)
        if len(kept_active) > 150:
            for r in kept_active[150:]:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                removed += 1
        if len(expired) > 50:
            for r in expired[50:]:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                removed += 1
        return {"strategy": self.id, "consolidated": removed}

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        active = sorted(
            _list_items("v4", kind="triple", active_only=True, limit=80),
            key=lambda r: (-float(r.get("importance") or 0.5), str(r.get("updated") or "")),
        )
        entries = [(r["id"], f"- ({r['content']}) [有效自 {(r.get('valid_from') or '')[:10]}]") for r in active[:16]]
        return _pack_frozen_lines(entries, max_chars=max_chars)

    def inspect(self) -> list[dict[str, Any]]:
        return [{"id": r["id"], "kind": "triple" if not r.get("valid_to") else "triple:expired",
                 "content": r["content"], "valid_from": r.get("valid_from"), "valid_to": r.get("valid_to"),
                 "updated": r["updated"]} for r in _list_items("v4", kind="triple")]

    def edit(self, item_id: str, content: str | None) -> None:
        _edit_or_delete("v4", item_id, content)


# =================================================================== V5 · A-MEM 卡片盒（Zettelkasten 原子演化）
CARD_PROMPT = """为下面这条学习记忆生成卡片盒元数据（关键词、标签、一句话上下文描述）。
内容：{text}
只输出 JSON：{{"keywords": ["词1"], "tags": ["标签"], "context": "一句话上下文"}}"""

EVOLVE_PROMPT = """新记忆与一张旧记忆卡片高度相关。请更新旧卡片的一句话上下文，使其体现知识联系或最新进展。
旧卡片：{old_text}
旧上下文：{old_ctx}
新记忆：{new_text}
只输出 JSON：{{"context": "更新后的上下文"}}"""


class V5AMemZettelkasten(MemoryStrategy):
    id = "v5"
    name = "V5 · A-MEM 卡片盒（双向链接与记忆演化）"
    description = "每条记忆存为带关键词、标签和双链的原子卡片；新卡片入库时自动链接相似旧卡片并反向演化旧卡片上下文。"

    async def ingest(self, ev: LearningEvent) -> None:
        if ev.kind == "message" and ev.role == "assistant":
            return
        text = _event_text(ev).strip()
        if not text:
            return
        meta = await llm_for("memory").json(CARD_PROMPT.format(text=truncate_tokens(text, 500)),
                                            purpose="mem_card", default={})
        if not isinstance(meta, dict):
            meta = {}
        ctx = str(meta.get("context") or text[:100])
        kws = [str(x) for x in (meta.get("keywords") or [])][:6]
        tags = [str(x) for x in (meta.get("tags") or [])][:4]
        vec = (await embed_texts([f"{text} {' '.join(kws)} {ctx}"]))[0]
        old_cards = _list_items("v5", kind="card")
        linked_ids: list[str] = []
        if old_cards:
            embs = [from_blob(c.get("embedding")) for c in old_cards]
            valid_pairs = [(c, e) for c, e in zip(old_cards, embs) if e is not None and len(e) == len(vec)]
            if valid_pairs:
                mat = np.stack([e for _, e in valid_pairs])
                for idx, sim in top_k_cosine(vec, mat, k=min(2, len(valid_pairs))):
                    if sim >= 0.25:
                        oc = valid_pairs[idx][0]
                        linked_ids.append(oc["id"])
                        om = oc.get("meta") or {}
                        evo = await llm_for("memory").json(
                            EVOLVE_PROMPT.format(old_text=oc["content"][:200], old_ctx=om.get("context", ""), new_text=text[:200]),
                            purpose="mem_evolve", default={"context": om.get("context", "")})
                        om["context"] = (evo or {}).get("context") or om.get("context", "")
                        om_links = list(dict.fromkeys((om.get("links") or [])))
                        om["links"] = om_links  # 稍后补新卡 id
                        db.update("memory_items", "id", oc["id"], {"meta": config.dumps(om), "updated": ev.ts})
        new_id = _insert_item("v5", "card", text, meta={"keywords": kws, "tags": tags, "context": ctx, "links": linked_ids},
                              vec=vec, importance=0.7, session_id=ev.session_id, ts=ev.ts)
        for lid in linked_ids:
            r = db.q1("SELECT meta FROM memory_items WHERE id=?", (lid,))
            if r:
                om = config.loads(r["meta"], {})
                om["links"] = list(dict.fromkeys([*(om.get("links") or []), new_id]))
                db.update("memory_items", "id", lid, {"meta": config.dumps(om)})

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        cards = _list_items("v5", kind="card")
        if not cards:
            return ContextPack(self.id, "", [], 0, [])
        by_id = {c["id"]: c for c in cards}
        ranked = await _rank_items(query, cards, k=6)
        expanded: list[tuple[dict[str, Any], float]] = list(ranked)
        seen = {c["id"] for c, _ in ranked}
        for c, sc in ranked[:3]:
            for lid in (c.get("meta") or {}).get("links") or []:
                if lid in by_id and lid not in seen:
                    expanded.append((by_id[lid], round(sc * 0.75, 4)))
                    seen.add(lid)
        lines: list[str] = []
        items: list[dict[str, Any]] = []
        used = 0
        for c, sc in expanded:
            m = c.get("meta") or {}
            ln = f"- [卡片#{c['id'][:4]}] {c['content']}（演化脉络：{m.get('context', '')}）"
            t = count_tokens(ln)
            if used + t > budget:
                break
            lines.append(ln)
            used += t
            items.append({"id": c["id"], "kind": "card", "content": c["content"], "meta": m, "score": sc})
        text = truncate_tokens("\n".join(lines), budget)
        return ContextPack(self.id, text, items, count_tokens(text), [])

    async def consolidate(self) -> dict[str, Any]:
        """整理卡片盒：合并高度相似重复卡（余弦 >= 0.88）、修复悬空双链、并执行卡片数量上限裁剪。"""
        cards = _list_items("v5", kind="card", limit=1000)
        if not cards:
            return {"strategy": self.id, "consolidated": 0, "merged": 0, "pruned": 0, "links_repaired": 0}
        merged = 0
        pruned = 0
        links_repaired = 0
        kept: list[dict[str, Any]] = []
        redirect: dict[str, str] = {}
        kept_vecs: list[Any] = []

        for c in cards:
            emb = from_blob(c.get("embedding"))
            dup_target = None
            if emb is not None:
                for kc, kemb in zip(kept, kept_vecs):
                    if kemb is not None and len(kemb) == len(emb) and cosine(emb, kemb) >= 0.88:
                        dup_target = kc
                        break
            if dup_target is None:
                # 文本规范化完全一致也合并
                norm_c = re.sub(r"\s+", "", str(c.get("content") or "")).lower()
                for kc in kept:
                    if norm_c and norm_c == re.sub(r"\s+", "", str(kc.get("content") or "")).lower():
                        dup_target = kc
                        break
            if dup_target is not None:
                # 合并关键词、标签、双向链接到保留卡，并删除重复卡
                km = dict(dup_target.get("meta") or {})
                cm = dict(c.get("meta") or {})
                km["keywords"] = list(dict.fromkeys([*(km.get("keywords") or []), *(cm.get("keywords") or [])]))[:8]
                km["tags"] = list(dict.fromkeys([*(km.get("tags") or []), *(cm.get("tags") or [])]))[:6]
                km["links"] = list(dict.fromkeys([
                    lid for lid in [*(km.get("links") or []), *(cm.get("links") or [])]
                    if lid and lid != dup_target["id"] and lid != c["id"]
                ]))
                if cm.get("context") and cm["context"] not in str(km.get("context") or ""):
                    km["context"] = f"{km.get('context', '')}；{cm['context']}".strip("；")[:240]
                dup_target["meta"] = km
                db.update("memory_items", "id", dup_target["id"], {
                    "meta": config.dumps(km),
                    "importance": min(1.0, max(float(dup_target.get("importance") or 0.7), float(c.get("importance") or 0.7)) + 0.05),
                    "updated": db.now(),
                })
                db.exec("DELETE FROM memory_items WHERE id=?", (c["id"],))
                redirect[c["id"]] = dup_target["id"]
                merged += 1
            else:
                kept.append(c)
                kept_vecs.append(emb)

        # 上限控制（最多保留 200 张卡片），优先裁剪最久未更新且无链接的低重要度卡片
        max_cards = 200
        if len(kept) > max_cards:
            scored = sorted(
                kept,
                key=lambda x: (
                    len((x.get("meta") or {}).get("links") or []) > 0,
                    float(x.get("importance") or 0.5),
                    str(x.get("updated") or ""),
                ),
            )
            to_drop = scored[: len(kept) - max_cards]
            drop_ids = {x["id"] for x in to_drop}
            for x in to_drop:
                db.exec("DELETE FROM memory_items WHERE id=?", (x["id"],))
                pruned += 1
            kept = [x for x in kept if x["id"] not in drop_ids]

        # 修复悬空链接并应用合并重定向
        alive_ids = {x["id"] for x in kept}
        for x in kept:
            xm = dict(x.get("meta") or {})
            raw_links = list(xm.get("links") or [])
            new_links = list(dict.fromkeys([
                redirect.get(lid, lid)
                for lid in raw_links
                if redirect.get(lid, lid) in alive_ids and redirect.get(lid, lid) != x["id"]
            ]))
            if new_links != raw_links:
                xm["links"] = new_links
                db.update("memory_items", "id", x["id"], {"meta": config.dumps(xm)})
                links_repaired += 1

        return {
            "strategy": self.id,
            "consolidated": merged + pruned + links_repaired,
            "merged": merged,
            "pruned": pruned,
            "links_repaired": links_repaired,
        }

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        cards = sorted(
            _list_items("v5", kind="card", limit=60),
            key=lambda r: (-float(r.get("importance") or 0.5), str(r.get("updated") or "")),
        )
        entries = [
            (c["id"], f"- {c['content']}（{(c.get('meta') or {}).get('context', '')[:60]}）")
            for c in cards[:10]
        ]
        return _pack_frozen_lines(entries, max_chars=max_chars)

    def inspect(self) -> list[dict[str, Any]]:
        return [{"id": c["id"], "kind": "card", "content": c["content"], "meta": c["meta"], "updated": c["updated"]}
                for c in _list_items("v5", kind="card")]

    def edit(self, item_id: str, content: str | None) -> None:
        _edit_or_delete("v5", item_id, content)


# =================================================================== V6 · 混合式（推荐默认）
class V6Hybrid(MemoryStrategy):
    id = "v6"
    name = "V6 · 混合式（画像 + 时序图谱 + 知识网 + 错题）"
    description = "融合可编辑核心画像、时序状态图谱、知识网紧凑子图、FSRS 错题记忆与情节摘要，按预算分配。"

    def __init__(self) -> None:
        self._v4 = V4TemporalGraph()
        self._v1 = V1ChatGPTMemory()
        self._v2 = V2ClaudeFiles()

    async def ingest(self, ev: LearningEvent) -> None:
        if ev.kind == "message" and ev.role == "assistant":
            return
        text = _event_text(ev).strip()
        if not text or _is_noisy_memory_text(text):
            return
        # 存一份本策略自身的可编辑状态/情节条目 + 时序三元组（仅抽取学习者真实发言与事件，不被助手长回复污染）
        data = await llm_for("memory").json(TRIPLE_PROMPT.format(text=truncate_tokens(text, 500)),
                                            purpose="mem_triples", default={"triples": []})
        triples = [
            t for t in ((data or {}).get("triples") or [])
            if isinstance(t, dict) and t.get("s") and t.get("p") and t.get("o")
            and not _is_noisy_memory_text(f"{t.get('s')} {t.get('p')} {t.get('o')}")
        ]
        active = _list_items("v6", kind="triple", active_only=True)
        if triples:
            texts = [f"{t['s']} {t['p']} {t['o']}" for t in triples]
            vecs = await embed_texts(texts)
            for t, desc, v in zip(triples, texts, vecs):
                s, p, o = str(t["s"]).strip(), str(t["p"]).strip(), str(t["o"]).strip()
                key = f"{s}|{p}|{o}"
                for old in active:
                    os_, op_, oo_ = (old.get("key") or "||").split("|", 2)
                    if os_ == s and _is_triple_conflict(p, op_, oo_, o):
                        if old["key"] != key:
                            db.update("memory_items", "id", old["id"], {"valid_to": ev.ts, "updated": ev.ts})
                same = next((r for r in active if r.get("key") == key and r.get("valid_to") is None), None)
                if same:
                    db.update("memory_items", "id", same["id"], {"updated": ev.ts})
                else:
                    _insert_item("v6", "triple", desc, key=key, meta={"s": s, "p": p, "o": o},
                                 vec=v, importance=0.85, valid_from=ev.ts, session_id=ev.session_id, ts=ev.ts)
        # 同时保存简洁情节记录，避免重复插入相同短句
        ep_text = text[:220]
        recent_eps = _list_items("v6", kind="episode", limit=12)
        if any(str(r.get("content") or "").strip().casefold() == ep_text.casefold() for r in recent_eps):
            return
        vec = (await embed_texts([ep_text]))[0]
        _insert_item("v6", "episode", ep_text, vec=vec, importance=0.65,
                     session_id=ev.session_id, ts=ev.ts)

    async def _retrieve_core(
        self,
        query: str,
        budget: int = 1200,
        *,
        include_shared_context: bool = True,
        exclude_ids: set[str] | None = None,
    ) -> ContextPack:
        sections: list[str] = []
        items: list[dict[str, Any]] = []
        excl = exclude_ids or set()

        # 1) 学习者画像（仅独立调用时拼入，context.py 调用时避免与 <learner> 重复）
        if include_shared_context:
            try:
                from ..learn import learner
                instr = learner.teaching_instruction()
                if instr:
                    sections.append(f"[画像] {instr}")
                    items.append({"id": "profile", "kind": "profile", "content": instr, "score": 1.0})
            except Exception:  # noqa: BLE001
                pass

        # 2) 时序三元组（按相关度阈值过滤，且跳过已冻结在静态前缀中的条目以节省未缓存 Token）
        has_q = bool((query or "").strip())
        triples = [
            r for r in _list_items("v6", kind="triple", limit=220)
            if r["id"] not in excl and not _is_noisy_memory_text(r.get("content"))
        ]
        if triples:
            tr_ranked = await _rank_items(query, triples, k=5)
            tr_lines = []
            for r, sc in tr_ranked:
                if has_q and float(sc or 0) < 0.34:
                    continue
                vt = r.get("valid_to")
                tag = "当前" if not vt else f"已于 {vt[:10]} 更新"
                tr_lines.append(f"- ({r['content']}) [{tag}]")
                items.append({"id": r["id"], "kind": "triple", "content": r["content"], "valid_to": vt, "score": sc})
                if len(tr_lines) >= 3:
                    break
            if tr_lines:
                sections.append("[时序状态]\n" + "\n".join(tr_lines))

        # 3) 知识网与错题（仅独立调用/记忆实验室拼入；context.py 已有专用槽位）
        if include_shared_context:
            try:
                from ..graph import graph
                concepts = [c for c in graph.list_concepts() if c.get("name") and c["name"] in query]
                if concepts:
                    sub = graph.serialize_compact(graph.subgraph([c["id"] for c in concepts[:3]], k=8))
                    if sub:
                        sections.append(f"[知识网]\n{sub}")
            except Exception:  # noqa: BLE001
                pass
            try:
                from ..learn import exercises
                wrongs = exercises.wrong_book()[:3]
                if wrongs:
                    w_lines = [f"- {w.get('stem', '')[:60]}（错因：{w.get('cause', '')}，连对 {w.get('streak', 0)}）" for w in wrongs]
                    sections.append("[错题本]\n" + "\n".join(w_lines))
            except Exception:  # noqa: BLE001
                pass

        # 4) 情节记忆补充（去重 + 相关度门控，仅注入与当前话题真正相关的过往片段）
        episodes = [
            r for r in _list_items("v6", kind="episode", limit=120)
            if r["id"] not in excl and not _is_noisy_memory_text(r.get("content"))
        ]
        if episodes:
            ep_ranked = await _rank_items(query, episodes, k=4)
            ep_lines, seen_ep = [], set()
            for r, sc in ep_ranked:
                if has_q and float(sc or 0) < 0.38:
                    continue
                ck = str(r.get("content") or "").strip().casefold()
                if ck in seen_ep:
                    continue
                seen_ep.add(ck)
                ep_lines.append(f"- [{(r.get('created') or '')[:10]}] {r['content']}")
                items.append({"id": r["id"], "kind": "episode", "content": r["content"], "score": sc})
                if len(ep_lines) >= 2:
                    break
            if ep_lines:
                sections.append("[近期记录]\n" + "\n".join(ep_lines))

        # 5) 合并 V2 显式记忆文件摘要（仅当存在未被冻结进静态前缀的记忆文件时拼入）
        try:
            v2_pack = await self._v2.retrieve(query, budget=min(280, max(120, budget // 4)))
            fresh_v2_items = [it for it in (v2_pack.items or []) if it.get("id") not in excl]
            if fresh_v2_items and v2_pack.text:
                sections.append(f"[手动记忆文件]\n{v2_pack.text}")
                items.extend(fresh_v2_items)
        except Exception:  # noqa: BLE001
            pass

        text = truncate_tokens("\n".join(sections), budget)
        return ContextPack(self.id, text, items, count_tokens(text), [MEMORY_TOOL_SPEC])

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        return await self._retrieve_core(query, budget=budget, include_shared_context=True)

    async def retrieve_memory_only(
        self,
        query: str,
        budget: int = 1200,
        session_id: str | None = None,
        *,
        exclude_ids: set[str] | None = None,
    ) -> ContextPack:
        return await self._retrieve_core(query, budget=budget, include_shared_context=False, exclude_ids=exclude_ids)

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        """提取 V6 稳定核心记忆（活跃有效三元组 + 手动记忆档案），冻结进会话静态前缀以复用 KV 缓存。"""
        entries: list[tuple[str, str]] = []
        triples = [
            r for r in _list_items("v6", kind="triple", active_only=True, limit=60)
            if not _is_noisy_memory_text(r.get("content"))
        ]
        triples.sort(key=lambda r: (-float(r.get("importance") or 0.5), str(r.get("updated") or "")))
        for r in triples[:12]:
            entries.append((r["id"], f"- ({r['content']}) [当前]"))
        try:
            v2_files = self._v2._list_files()
            v2_files.sort(key=lambda f: (0 if "learner_profile" in f["key"] else 1, f["key"]))
            for f in v2_files[:2]:
                body = str(f.get("content") or "").strip()
                if body:
                    entries.append((f["key"], f"### {f['key']}\n{body[:700]}"))
        except Exception:  # noqa: BLE001
            pass
        return _pack_frozen_lines(entries, max_chars=max_chars)

    async def consolidate(self) -> dict[str, Any]:
        """自动/手动整理 V6 记忆：清除噪声条目、浓缩超限情节、去重并裁剪过期与冗余三元组，防止记忆无限膨胀。"""
        consolidated = 0
        # 0) 清理历史残留的寒暄/提示词泄漏等噪声条目
        for row in _list_items("v6", limit=1500):
            if _is_noisy_memory_text(row.get("content")):
                db.exec("DELETE FROM memory_items WHERE id=?", (row["id"],))
                consolidated += 1

        # 1) 情节记忆：去重并保留最新 12 条，将超出部分蒸馏为 1 条阶段汇总后清理
        eps_raw = _list_items("v6", kind="episode", limit=1000)
        eps: list[dict[str, Any]] = []
        seen_ep: set[str] = set()
        for r in eps_raw:
            ck = str(r.get("content") or "").strip().casefold()
            if ck in seen_ep:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                consolidated += 1
                continue
            seen_ep.add(ck)
            eps.append(r)
        if len(eps) > 12:
            older = eps[12:]
            summary = await _distill_older_entries([r["content"] for r in older[:12]], prefix="阶段学习回顾")
            if summary:
                vec = (await embed_texts([summary]))[0]
                _insert_item("v6", "episode", summary, vec=vec, importance=0.75)
            for r in older:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
            consolidated += len(older)

        # 2) 三元组去重与上下限控制（活跃 <= 150，历史过期 <= 50）
        triples = _list_items("v6", kind="triple", limit=1000)
        seen_active_keys: set[str] = set()
        active_kept: list[dict[str, Any]] = []
        expired_kept: list[dict[str, Any]] = []
        for tr in triples:
            k = str(tr.get("key") or tr.get("content") or "").strip().lower()
            if tr.get("valid_to") is None:
                if k in seen_active_keys:
                    db.exec("DELETE FROM memory_items WHERE id=?", (tr["id"],))
                    consolidated += 1
                else:
                    seen_active_keys.add(k)
                    active_kept.append(tr)
            else:
                expired_kept.append(tr)
        if len(active_kept) > 150:
            for r in active_kept[150:]:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                consolidated += 1
        if len(expired_kept) > 50:
            for r in expired_kept[50:]:
                db.exec("DELETE FROM memory_items WHERE id=?", (r["id"],))
                consolidated += 1

        return {"strategy": self.id, "consolidated": consolidated}

    def inspect(self) -> list[dict[str, Any]]:
        return [{"id": r["id"], "kind": r["kind"] if not r.get("valid_to") else f"{r['kind']}:expired",
                 "content": r["content"], "valid_to": r.get("valid_to"), "updated": r["updated"]}
                for r in _list_items("v6")]

    def edit(self, item_id: str, content: str | None) -> None:
        _edit_or_delete("v6", item_id, content)

    async def call_tool(self, name: str, args: dict[str, Any]) -> str:
        return await self._v2.call_tool(name, args)


# =================================================================== 注册表（支持外挂插件/外部记忆服务注册）
STRATEGIES: dict[str, MemoryStrategy] = {
    s.id: s for s in (
        V0SlidingWindow(),
        V1ChatGPTMemory(),
        V2ClaudeFiles(),
        V3MemGPTHierarchical(),
        V4TemporalGraph(),
        V5AMemZettelkasten(),
        V6Hybrid(),
    )
}
BUILTIN_STRATEGY_IDS: frozenset[str] = frozenset(STRATEGIES.keys())


def register_strategy(strategy: MemoryStrategy, *, replace: bool = True) -> dict[str, str]:
    """注册自定义或外部记忆策略（如 Honcho / Mem0 / Graphiti 插件），注册后自动接入切换与 Memory Lab。"""
    if not isinstance(strategy, MemoryStrategy):
        raise TypeError("strategy 必须是 MemoryStrategy 子类实例")
    sid = str(getattr(strategy, "id", "") or "").strip().lower()
    if not sid or not re.match(r"^[a-z0-9][a-z0-9_-]{1,31}$", sid):
        raise ValueError("策略 id 需为 2-32 位小写字母、数字、下划线或短横线")
    if sid in BUILTIN_STRATEGY_IDS:
        raise ValueError(f"不能覆盖内置记忆策略: {sid}")
    if sid in STRATEGIES and not replace:
        raise ValueError(f"记忆策略已存在: {sid}")
    strategy.id = sid
    STRATEGIES[sid] = strategy
    return {"id": strategy.id, "name": strategy.name, "description": strategy.description}


def unregister_strategy(sid: str) -> bool:
    """注销外部注册的记忆策略（内置 V0-V6 不可注销）。"""
    key = str(sid or "").strip().lower()
    if key in BUILTIN_STRATEGY_IDS:
        raise ValueError(f"内置记忆策略不可注销: {key}")
    return STRATEGIES.pop(key, None) is not None


def get_strategy(sid: str | None) -> MemoryStrategy:
    s = STRATEGIES.get((sid or "v6").lower())
    if not s:
        raise ValueError(f"未知记忆策略: {sid}")
    return s


def list_strategies() -> list[dict[str, str]]:
    return [
        {"id": s.id, "name": s.name, "description": s.description, "builtin": s.id in BUILTIN_STRATEGY_IDS}
        for s in STRATEGIES.values()
    ]
