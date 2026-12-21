"""开发者记忆实验室对比基线（V0–V5，ADR-0004；日常唯一默认 V6Hybrid 留在 strategies.py）。"""
from __future__ import annotations

import logging
import re
from typing import Any

import numpy as np

from .. import accel, config, db
from ..errors import DomainValueError
from ..providers.base import ToolSpec
from ..providers.registry import llm_for
from ..util import cosine, count_tokens, from_blob, to_blob, top_k_cosine, truncate_tokens
from .base import ContextPack, LearningEvent, MemoryStrategy
from .strategies import (
    FROZEN_SNAPSHOT_CHAR_LIMIT,
    MEMORY_TOOL_SPEC,
    TRIPLE_PROMPT,
    V2_MEMORY_CHAR_LIMIT,
    _IsolatedMemoryFileStore,
    _distill_older_entries,
    _edit_or_delete,
    _event_text,
    _insert_item,
    _is_noisy_memory_text,
    _is_triple_conflict,
    _list_items,
    _maybe_real_embed,
    _pack_frozen_lines,
    _rank_items,
    memory_lab_dir,
)

log = logging.getLogger("kw.memory.lab_baselines")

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
        raise DomainValueError("ERR_MEM_V0_READONLY")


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
            s_vecs = await _maybe_real_embed([s])
            _insert_item(self.id, "episode", s, key=ev.data.get("title", ""), vec=s_vecs[0] if s_vecs else None,
                         importance=0.7, session_id=ev.session_id, ts=ev.ts)
            return
        data = await llm_for("memory").json(EXTRACT_PROMPT.format(kind=ev.kind, text=truncate_tokens(text, 600)),
                                            purpose="mem_extract", default={"facts": []})
        facts = [str(f).strip() for f in ((data or {}).get("facts") or []) if str(f).strip()]
        if not facts:
            return
        vecs = await _maybe_real_embed(facts)
        existing = _list_items(self.id, kind="fact")
        for f, v in zip(facts, vecs):
            # 近似去重（无真实向量时退回规整文本精确去重）
            dup = next(
                (
                    r for r in existing
                    if (v is not None and r.get("embedding") and cosine(v, from_blob(r["embedding"])) > 0.90)
                    or str(r.get("content") or "").strip().casefold() == f.casefold()
                ),
                None,
            )
            if dup:
                upd_fields: dict[str, Any] = {"content": f, "updated": ev.ts}
                if v is not None:
                    upd_fields["embedding"] = to_blob(v)
                db.update("memory_items", "id", dup["id"], upd_fields)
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


# =================================================================== 独立物理存储（迁出 Vault，与普通笔记与实验室完全隔离）

class V2ClaudeFiles(MemoryStrategy):
    id = "v2"
    name = "V2 · Claude 式（记忆文件 + 工具读写）"
    description = "实验室基线：把记忆存为独立目录 KW_DATA/memory_lab/v2/ 下的 Markdown 文件，与普通笔记库和日常 V6 记忆物理隔离。"

    def __init__(self) -> None:
        self._files = _IsolatedMemoryFileStore("v2", lambda: memory_lab_dir("v2"))

    def _read_file(self, rel: str) -> str | None:
        return self._files.read_file(rel)

    def _write_file(self, rel: str, body: str) -> str:
        return self._files.write_file(rel, body)

    def _list_files(self) -> list[dict[str, Any]]:
        return self._files.list_files()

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
        cur = self._read_file("study_facts.md") or "# 学习者记忆档案\n\n## 记录\n"
        lines = [ln for ln in cur.splitlines() if ln.strip()]
        for f in facts:
            lines.append(f"- [{ev.ts[:10]}] {f}")
        if len(lines) > 60:
            lines = lines[:3] + lines[-55:]
        body = "\n".join(lines) + "\n"
        while len(body) > V2_MEMORY_CHAR_LIMIT and len(lines) > 4:
            lines.pop(2)
            body = "\n".join(lines) + "\n"
        self._write_file("study_facts.md", body)

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        text, items = self._files.retrieve_files(query, budget=budget)
        if not text:
            return ContextPack(self.id, "独立记忆目录当前为空（可用 memory 工具创建）。", [], 18, [MEMORY_TOOL_SPEC])
        return ContextPack(self.id, text, items, count_tokens(text), [MEMORY_TOOL_SPEC])

    def frozen_snapshot(self, max_chars: int = FROZEN_SNAPSHOT_CHAR_LIMIT) -> tuple[str, list[str]]:
        entries = self._files.frozen_file_entries(max_chars=max_chars, limit=3)
        if not entries:
            return "", []
        return _pack_frozen_lines(entries, max_chars=max_chars)

    def inspect(self) -> list[dict[str, Any]]:
        return self._files.list_files()

    def edit(self, item_id: str, content: str | None) -> None:
        if content is None:
            self._files.delete_file(item_id)
        else:
            self._files.write_file(item_id, content)

    def clear(self) -> None:
        self._files.clear_files()
        super().clear()

    async def call_tool(self, name: str, args: dict[str, Any]) -> str:
        return await self._files.call_tool(name, args)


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
            raise DomainValueError("ERR_MEM_CORE_BLOCK_UNKNOWN", params={"block": str(block)})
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
        r_vecs = await _maybe_real_embed([text])
        _insert_item("v3", "recall", text, key=ev.role or ev.kind, vec=r_vecs[0] if r_vecs else None, importance=0.5,
                     session_id=ev.session_id, ts=ev.ts)
        if ev.role == "assistant":
            return
        # 提取关键学习者更新写入 core / archival
        data = await llm_for("memory").json(EXTRACT_PROMPT.format(kind=ev.kind, text=truncate_tokens(text, 600)),
                                            purpose="mem_extract", default={"facts": []})
        facts = [str(f).strip() for f in ((data or {}).get("facts") or []) if str(f).strip()]
        f_vecs = await _maybe_real_embed(facts) if facts else []
        for fs, fv in zip(facts, f_vecs):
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
            s_vecs = await _maybe_real_embed([summary])
            _insert_item("v3", "archival", summary, vec=s_vecs[0] if s_vecs else None, importance=0.8)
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

        def _guard_v3(txt: str) -> str | None:
            try:
                from ..learn.learner import check_dialogue_memory_guardrail
                ok_g, _code, msg_g = check_dialogue_memory_guardrail(txt)
                return None if ok_g else msg_g
            except Exception:  # noqa: BLE001 - Fail-Closed
                log.exception("V3 记忆工具写前护栏异常，按 Fail-Closed 拒绝写入")
                return "代码级写前护栏校验异常，已按安全默认拒绝写入。"

        if name == "core_memory_append":
            b = args.get("block", "learner")
            add_txt = args.get("content") or ""
            gerr = _guard_v3(add_txt)
            if gerr:
                return gerr
            cur = blocks.get(b, {}).get("content", "")
            candidate = (cur + "\n" + add_txt).strip()
            ok, msg = self._set_core(b, candidate, strict_budget=True)
            return f"已追加到核心块 {b}（{msg}）" if ok else msg
        if name == "core_memory_replace":
            b = args.get("block", "learner")
            new_c = args.get("new_content") or ""
            gerr = _guard_v3(new_c)
            if gerr:
                return gerr
            cur = blocks.get(b, {}).get("content", "")
            old_c = args.get("old_content") or ""
            if old_c and old_c not in cur:
                return f"未在核心块 {b} 中找到要替换的片段。"
            candidate = cur.replace(old_c, new_c, 1) if old_c else new_c
            ok, msg = self._set_core(b, candidate, strict_budget=True)
            return f"已更新核心块 {b}（{msg}）" if ok else msg
        if name == "archival_insert":
            c = (args.get("content") or "").strip()
            gerr = _guard_v3(c)
            if gerr:
                return gerr
            a_vecs = await _maybe_real_embed([c])
            _insert_item("v3", "archival", c, vec=a_vecs[0] if a_vecs else None, importance=0.8)
            return "已写入归档记忆"
        if name == "archival_search":
            hits = await _rank_items(args.get("query") or "", _list_items("v3", kind="archival"), k=int(args.get("k") or 5))
            return "\n".join(f"- {r['content']} ({sc})" for r, sc in hits) or "无匹配归档记忆"
        if name == "recall_search":
            hits = await _rank_items(args.get("query") or "", _list_items("v3", kind="recall"), k=int(args.get("k") or 5))
            return "\n".join(f"- {r['content']} ({sc})" for r, sc in hits) or "无匹配回忆"
        return f"未知工具: {name}"

class V4TemporalGraph(MemoryStrategy):
    id = "v4"
    name = "V4 · 时序知识图谱（Graphiti + HippoRAG）"
    description = "将事件抽取为带有效期的时序三元组 (s, p, o)；状态变化时将旧边标记失效而非删除，支持历史追溯与子图扩散检索。"

    async def ingest(self, ev: LearningEvent) -> None:
        if ev.kind == "message" and ev.role == "assistant":
            return
        text = _event_text(ev).strip()
        if not text or _is_noisy_memory_text(text):
            return
        ctx_hint = truncate_tokens(str((ev.data or {}).get("context") or "无"), 140)
        data = await llm_for("memory").json(TRIPLE_PROMPT.format(context=ctx_hint, text=truncate_tokens(text, 500)),
                                            purpose="mem_triples", default={"triples": []})
        triples = [t for t in ((data or {}).get("triples") or []) if isinstance(t, dict) and t.get("s") and t.get("p") and t.get("o")]
        if not triples:
            return
        active = _list_items("v4", kind="triple", active_only=True)
        texts = [f"{t['s']} {t['p']} {t['o']}" for t in triples]
        vecs = await _maybe_real_embed(texts)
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
        c_vecs = await _maybe_real_embed([f"{text} {' '.join(kws)} {ctx}"])
        vec = c_vecs[0] if c_vecs else None
        old_cards = _list_items("v5", kind="card")
        linked_ids: list[str] = []
        if old_cards:
            matched_old: list[dict[str, Any]] = []
            if vec is not None:
                embs = [from_blob(c.get("embedding")) for c in old_cards]
                valid_pairs = [(c, e) for c, e in zip(old_cards, embs) if e is not None and len(e) == len(vec)]
                if valid_pairs:
                    mat = np.stack([e for _, e in valid_pairs])
                    for idx, sim in top_k_cosine(vec, mat, k=min(2, len(valid_pairs))):
                        if sim >= 0.25:
                            matched_old.append(valid_pairs[idx][0])
            else:
                new_tokens = set(re.findall(r"[\u4e00-\u9fff]{2}|[a-z0-9]{2,}", f"{text} {' '.join(kws)} {ctx}".lower()))
                kw_hits: list[tuple[float, dict[str, Any]]] = []
                for oc in old_cards:
                    om = oc.get("meta") or {}
                    old_str = f"{oc.get('content', '')} {' '.join(om.get('keywords') or [])} {om.get('context', '')}".lower()
                    old_tokens = set(re.findall(r"[\u4e00-\u9fff]{2}|[a-z0-9]{2,}", old_str))
                    if new_tokens and old_tokens:
                        ov = len(new_tokens & old_tokens) / max(1, min(len(new_tokens), len(old_tokens)))
                        if ov >= 0.22:
                            kw_hits.append((ov, oc))
                kw_hits.sort(key=lambda x: -x[0])
                matched_old = [oc for _, oc in kw_hits[:2]]
            for oc in matched_old:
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
