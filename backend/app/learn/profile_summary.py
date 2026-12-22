"""我的学习画像与记忆摘要汇总、离线自然语言拼装与对话式更新引擎。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import re
from typing import Any

from .. import config, db, net_guard
from ..errors import (
    DomainValueError,
    ERR_LEARN_SUMMARY_INPUT_EMPTY,
    ERR_LEARN_SUMMARY_INPUT_TOO_LONG,
)
from . import daily_plan, learner

log = logging.getLogger("kw.learn.profile_summary")

MEMORY_MD_FILENAME = "MEMORY.md"
_USER_EDITED_KEY = "profile_memory_md_user_edited"
_MAX_INSTRUCTION_LEN = 1000
_MAX_MARKDOWN_LEN = 16000
_DEFAULT_INJECT_MAX_CHARS = 1800
_CACHE_KEY_PREFIX = "profile_summary_cache_"
_SECTION_KEYS: tuple[str, ...] = (
    "overview",
    "study_style",
    "current_focus",
    "explanation_prefs",
    "weak_spots",
)

_STAGE_LABELS_ZH: dict[str, str] = {
    "middle": "初中阶段",
    "high": "高中阶段",
    "undergrad": "大学本科阶段",
    "graduate": "研究生与考研阶段",
    "postgrad": "研究生与科研阶段",
    "self": "自主进修阶段",
    "work": "职场进阶阶段",
}
_STAGE_LABELS_EN: dict[str, str] = {
    "middle": "middle school",
    "high": "high school",
    "undergrad": "undergraduate",
    "graduate": "graduate / exam prep",
    "postgrad": "postgraduate / research",
    "self": "independent study",
    "work": "professional upskilling",
}
_BASE_STYLE_ZH: dict[str, str] = {
    "guided": "温和引导，先建立直觉再逐步推进",
    "direct": "直奔重点，先给核心结论与关键步骤",
    "rigorous": "严谨学术，重视定义前提与边界反例",
    "encouraging": "耐心鼓励，温和拆解难点降低压力",
}
_BASE_STYLE_EN: dict[str, str] = {
    "guided": "gentle step-by-step guidance starting from intuition",
    "direct": "direct, concise conclusions and key formulas first",
    "rigorous": "rigorous definitions, preconditions, and edge-case checks",
    "encouraging": "warm, encouraging breakdowns that lower anxiety",
}

_CLAUSE_SPLIT_RE = re.compile(r"[，,；;。\n]+")
_QUESTION_RE = re.compile(
    r"(?:[?？]$|哪块最弱|哪里最弱|哪些薄弱|薄弱点是什么|总结一下|我最近学得怎么样|我目前什么情况|"
    r"\b(?:what|which|how|summarize|tell me about)\b)",
    re.I,
)
_GOAL_SWITCH_RE = re.compile(
    r"(?:改考|改成考|换成考|转考|主攻|目标改成|目标改为|备考目标改为|目标更新为|现在考|专注考|switch\s+(?:my\s+)?goal\s+to|focus\s+on|preparing\s+for)\s*([^\s，,；;。！？!?]{2,40})",
    re.I,
)
_DAILY_MIN_RE = re.compile(
    r"(?:每天|每日|日均)[^\d]{0,6}(\d{2,3})\s*(?:分钟|分)|(\d{2,3})\s*(?:min|mins|minutes)\s*(?:per\s+day|a\s+day|daily)",
    re.I,
)
_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_FORGET_RE = re.compile(
    r"(?:不用再提|别再提|不要再提|不再考|不考|忘掉|忘记|删掉关于|移除关于|去掉关于|清除关于|"
    r"stop\s+mentioning|forget(?:\s+about)?|no\s+longer\s+(?:studying|taking|preparing\s+for))\s*([^\s，,；;。！？!?]{2,40})",
    re.I,
)
_HABIT_DISABLE_RE = re.compile(
    r"(?:取消|关闭|关掉|停用|删掉|移除|disable|remove)\s*(?:这个|这条|之前)?(?:讲解)?习惯[：:\s]*([^，,；;。！？!?]{2,60})"
    r"|(?:取消|关掉|停用)\s*([^，,；;。！？!?]{2,40})(?:这条|这个)?习惯",
    re.I,
)
_HABIT_UPSERT_RE = re.compile(
    r"(?:以后|今后|讲解时|讲题时|平时讲解|推导时|每次讲解|回复时|写作时|始终|总是|请优先|prefer|always\s+explain|please\s+explain|never\s+skip)",
    re.I,
)
_MEMORY_UPSERT_RE = re.compile(
    r"(?:记住|记一下|补充背景|我的背景是|我目前是|我现在是|我是|remember\s+that|note\s+that|i\s+am\s+(?:a|an|studying))\s*([^，,；;。！？!?]{2,80})",
    re.I,
)


def _norm_lang(lang: str | None) -> str:
    s = str(lang or "zh-CN").strip().lower()
    if s.startswith("en"):
        return "en"
    if s.startswith("ja"):
        return "ja"
    return "zh-CN"


def _strip_corner_quotes(text: str) -> str:
    """清除直角引号与多余空白，确保文案风格统一自然。"""
    s = str(text or "").replace("「", "“").replace("」", "”").replace("『", "“").replace("』", "”")
    return re.sub(r"[ \t]+", " ", s).strip()


def _clean_md_corner_quotes(text: str) -> str:
    """清除 Markdown 文本中的直角引号，同时保留原有缩进与换行结构。"""
    return str(text or "").replace("「", "“").replace("」", "”").replace("『", "“").replace("』", "”")


def memory_md_path() -> Path:
    """返回学习记忆主档案 MEMORY.md 在隔离数据目录内的真实路径。"""
    return config.data_dir() / MEMORY_MD_FILENAME


def is_memory_md_user_edited() -> bool:
    """检查用户是否已亲手编辑并锁定 MEMORY.md（自动汇总绝不覆写）。"""
    try:
        return bool(db.get_setting(_USER_EDITED_KEY, False))
    except Exception:  # noqa: BLE001
        log.debug("Failed reading %s flag from kv_store", _USER_EDITED_KEY, exc_info=True)
        return False


def _atomic_write_memory_md(text: str) -> Path:
    path = memory_md_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{MEMORY_MD_FILENAME}.{os.getpid()}.{db.new_id()[:8]}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            log.debug("Failed removing temp MEMORY.md file %s", tmp, exc_info=True)
        raise
    return path


def _read_memory_md_disk() -> str | None:
    path = memory_md_path()
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.warning("Failed reading MEMORY.md from disk", exc_info=True)
        return None


def _truncate_markdown_chars(text: str, max_chars: int) -> str:
    s = str(text or "").strip()
    if not s or max_chars <= 0 or len(s) <= max_chars:
        return s
    lines = s.splitlines()
    out: list[str] = []
    used = 0
    for ln in lines:
        add = len(ln) + (1 if out else 0)
        if used + add > max_chars:
            if not out:
                out.append(ln[:max_chars].rstrip())
            break
        out.append(ln)
        used += add
    return "\n".join(out).rstrip()


def read_user_memory_md(
    *,
    max_chars: int = _DEFAULT_INJECT_MAX_CHARS,
    only_if_user_edited: bool = True,
) -> str:
    """读取用户亲手维护的 MEMORY.md 供动态对话上下文最高优先级注入；严格遵守 reference_saved_memories 开关。"""
    try:
        ts_prefs = config.get_teaching_style_prefs()
        if not bool(ts_prefs.get("reference_saved_memories", True)):
            return ""
    except Exception:  # noqa: BLE001
        log.debug("Failed reading teaching_style prefs before MEMORY.md read", exc_info=True)
        return ""
    if only_if_user_edited and not is_memory_md_user_edited():
        return ""
    raw = _read_memory_md_disk()
    if not raw or not raw.strip():
        return ""
    return _truncate_markdown_chars(_clean_md_corner_quotes(raw), max_chars)


def _has_online_llm() -> bool:
    try:
        if bool(net_guard.get_privacy_flags().get("airgapped")):
            return False
        from ..providers.registry import llm_for

        llm = llm_for("summarize")
        model = getattr(llm, "model", None) or {}
        prov = str(model.get("provider") or "").strip().lower()
        if prov in ("", "mock") or getattr(llm, "is_mock", False):
            return False
        return True
    except Exception:  # noqa: BLE001
        log.debug("Online LLM check unavailable for profile_summary; using local mode", exc_info=True)
        return False


def _clear_summary_caches() -> None:
    for lg in ("zh-CN", "en", "ja"):
        try:
            db.exec("DELETE FROM kv_store WHERE key=?", (f"{_CACHE_KEY_PREFIX}{lg}",))
        except Exception:  # noqa: BLE001
            log.debug("Failed clearing profile summary cache for %s", lg, exc_info=True)


def _collect_snapshot_data() -> dict[str, Any]:
    prof = learner.get_profile()
    saved_prefs = db.get_setting("user_preferences", {}) or {}
    pref_prof = saved_prefs.get("profile") if isinstance(saved_prefs, dict) and isinstance(saved_prefs.get("profile"), dict) else {}
    ts_prefs = config.get_teaching_style_prefs()
    mem_enabled = bool(ts_prefs.get("reference_saved_memories", True))
    hist_enabled = bool(ts_prefs.get("reference_chat_history", True))

    name = str(pref_prof.get("display_name") or prof.get("name") or "").strip()
    if name == "同学":
        name = ""
    stage = str(prof.get("stage") or pref_prof.get("stage") or "").strip()
    grade = str(prof.get("grade") or pref_prof.get("grade") or "").strip()
    major = str(prof.get("major") or pref_prof.get("major") or "").strip()
    goal_text = str(prof.get("goal") or "").strip()
    tracks = [str(t).strip() for t in (prof.get("learning_tracks") or pref_prof.get("learning_tracks") or []) if str(t).strip()]
    daily_minutes = int(prof.get("daily_minutes") or pref_prof.get("daily_minutes") or 60)

    goals = daily_plan.list_goals(active_only=True)
    prefs_dict = prof.get("prefs") if isinstance(prof.get("prefs"), dict) else {}
    all_rules = learner.normalize_habit_rules(prefs_dict.get("rules") or [], dedupe=True)
    active_habits = [r for r in all_rules if r.get("enabled", True)]

    memories: list[dict[str, Any]] = []
    if mem_enabled:
        try:
            memories = db.q(
                """SELECT id, kind, key, content, importance, updated
                   FROM memory_items
                   WHERE strategy='v6' AND valid_to IS NULL
                   ORDER BY CASE WHEN kind='core' THEN 0 ELSE 1 END,
                            COALESCE(importance, 0.5) DESC,
                            updated DESC
                   LIMIT 30"""
            )
        except Exception:  # noqa: BLE001
            log.debug("Failed reading memory_items for profile_summary", exc_info=True)
            memories = []

    concepts: list[dict[str, Any]] = []
    weak_concepts: list[dict[str, Any]] = []
    try:
        from ..graph import graph as g

        all_concepts = [c for c in g.list_concepts() if c.get("kind") != "idea"]
        concepts = all_concepts
        active_wrong_names: set[str] = set()
        for wr in db.q(
            "SELECT q.concepts AS concepts FROM wrong_book w "
            "JOIN questions q ON q.id = w.question_id WHERE COALESCE(w.graduated, 0) = 0"
        ):
            for cn in config.loads(wr.get("concepts"), []) or []:
                s_cn = str(cn or "").strip().casefold()
                if s_cn:
                    active_wrong_names.add(s_cn)

        weak_pool: list[tuple[int, float, dict[str, Any]]] = []
        for c in all_concepts:
            cid = str(c.get("id") or "")
            cname = str(c.get("name") or "").strip()
            if not cid or not cname:
                continue
            mastery = float(c.get("mastery") or 0.0)
            status = str(c.get("status") or "new").strip().lower()
            has_debt = cname.casefold() in active_wrong_names or cid.casefold() in active_wrong_names
            if not has_debt:
                try:
                    req = g.compute_mastery_requirements(cid, c)
                    has_debt = bool(req.get("has_debt"))
                except Exception:  # noqa: BLE001
                    log.debug("Failed computing mastery requirements for %s", cid, exc_info=True)
            if has_debt or status == "weak" or (status == "learning" and mastery < 0.65) or (0.0 < mastery < 0.55):
                weak_pool.append((
                    0 if has_debt else 1,
                    mastery,
                    {
                        "id": cid,
                        "name": cname,
                        "subject": str(c.get("subject") or "").strip(),
                        "mastery": round(max(0.0, min(1.0, mastery)), 3),
                    },
                ))
        weak_pool.sort(key=lambda x: (x[0], x[1], x[2]["name"]))
        weak_concepts = [item[2] for item in weak_pool[:8]]
    except Exception:  # noqa: BLE001
        log.debug("Failed reading concepts for profile_summary", exc_info=True)

    custom_instructions = str(ts_prefs.get("custom_instructions") or "").strip()
    is_empty = (
        not stage
        and not major
        and not goal_text
        and not tracks
        and not goals
        and not memories
        and not active_habits
        and not concepts
        and not custom_instructions
    )

    return {
        "name": name,
        "stage": stage,
        "grade": grade,
        "major": major,
        "goal_text": goal_text,
        "tracks": tracks,
        "daily_minutes": daily_minutes,
        "prefs": prefs_dict,
        "ts_prefs": ts_prefs,
        "custom_instructions": custom_instructions,
        "mem_enabled": mem_enabled,
        "hist_enabled": hist_enabled,
        "goals": goals,
        "memories": memories,
        "habits": active_habits,
        "concepts": concepts,
        "weak_concepts": weak_concepts,
        "is_empty": is_empty,
    }


def _compute_fingerprint(
    snap: dict[str, Any],
    lang_norm: str,
    *,
    user_edited: bool = False,
    md_sig: str = "",
) -> str:
    payload = {
        "lang": lang_norm,
        "name": snap["name"],
        "stage": snap["stage"],
        "grade": snap["grade"],
        "major": snap["major"],
        "goal_text": snap["goal_text"],
        "tracks": snap["tracks"],
        "daily_minutes": snap["daily_minutes"],
        "prefs": {k: snap["prefs"].get(k) for k in ("order", "way", "form", "pace", "length", "custom_note")},
        "ts_prefs": snap["ts_prefs"],
        "goals": [(g.get("id"), g.get("title"), g.get("target_date"), g.get("daily_minutes")) for g in snap["goals"]],
        "memories": [(m.get("id"), m.get("updated"), (m.get("content") or "")[:80]) for m in snap["memories"][:20]],
        "habits": [(h.get("id"), h.get("subject"), h.get("text"), h.get("updated_at")) for h in snap["habits"]],
        "weak_concepts": snap["weak_concepts"],
        "concept_count": len(snap["concepts"]),
        "user_edited": bool(user_edited),
        "md_sig": md_sig,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _build_structured_markdown(snap: dict[str, Any], lang_norm: str) -> str:
    if lang_norm == "en":
        return _build_structured_markdown_en(snap)
    return _build_structured_markdown_zh(snap)


def _build_structured_markdown_zh(snap: dict[str, Any]) -> str:
    """将当前学习数据组织成结构清晰、短小精悍的中文 MEMORY.md 要点档案。"""
    lines: list[str] = ["# 我的学习记忆档案", ""]

    # 1) 当前目标与方向
    lines.append("## 当前目标与方向")
    stage_lbl = _STAGE_LABELS_ZH.get(snap["stage"], snap["stage"])
    id_bits = [x for x in (snap["name"], stage_lbl, snap["grade"], snap["major"]) if x]
    goal_lines: list[str] = []
    if id_bits:
        goal_lines.append(f"- **学习背景**：{' · '.join(id_bits)}")
    if snap["goals"]:
        for g in snap["goals"][:4]:
            title = _strip_corner_quotes(str(g.get("title") or ""))
            if not title:
                continue
            td = str(g.get("target_date") or "").strip()
            suffix = f"（目标日期 {td}）" if td else ""
            goal_lines.append(f"- **主线目标**：{title}{suffix}")
    elif snap["goal_text"]:
        goal_lines.append(f"- **当前目标**：{_strip_corner_quotes(snap['goal_text'])}")
    if snap["tracks"]:
        goal_lines.append(f"- **重点方向**：{'、'.join(_strip_corner_quotes(t) for t in snap['tracks'][:5])}")
    if not goal_lines:
        goal_lines.append("- **待补充**：暂未登记明确学习目标，可直接编辑此处或在下方补充当前想攻克的科目")
    lines.extend(goal_lines)
    lines.append("")

    # 2) 学习节奏与习惯
    lines.append("## 学习节奏与习惯")
    p = snap["prefs"]
    ts = snap["ts_prefs"]
    order_txt = learner.PREF_OPTIONS["order"].get(str(p.get("order") or "inductive"), "先例子后定义")
    raw_way = str(p.get("way") or "lecture")
    base_style_key = str(ts.get("base_style") or "guided")
    # 默认 way=lecture 与默认 base_style=guided 在档案内部口径对齐，避免同页自相矛盾
    way_txt = "" if (raw_way == "lecture" and base_style_key == "guided") else learner.PREF_OPTIONS["way"].get(raw_way, "")
    form_txt = learner.PREF_OPTIONS["form"].get(str(p.get("form") or "text"), "文字为主")
    pace_map = {"slow": "偏细致从容", "normal": "张弛适中", "fast": "紧凑高效"}
    pace_txt = pace_map.get(str(p.get("pace") or "normal"), "张弛适中")
    lines.append(f"- **每日投入**：约 {snap['daily_minutes']} 分钟（{pace_txt}）")
    style_bits = [b for b in (order_txt, way_txt, form_txt) if b]
    lines.append(f"- **理解方式**：偏好{'、'.join(style_bits)}")
    lines.append("")

    # 3) 讲解与写作偏好
    lines.append("## 讲解与写作偏好")
    base_txt = _BASE_STYLE_ZH.get(base_style_key, _BASE_STYLE_ZH["guided"])
    lines.append(f"- **沟通基调**：{base_txt}")
    covered_cores: list[str] = []
    for g in snap["goals"][:4]:
        gt = str(g.get("title") or "").strip()
        if gt:
            covered_cores.append(learner._norm_rule_text_core(gt))
    if snap["goal_text"]:
        covered_cores.append(learner._norm_rule_text_core(snap["goal_text"]))
    for h in snap["habits"][:6]:
        txt = _strip_corner_quotes(str(h.get("text") or ""))
        if not txt:
            continue
        subj = _strip_corner_quotes(str(h.get("subject") or "global"))
        label = "通用习惯" if subj == "global" else f"{subj}习惯"
        lines.append(f"- **{label}**：{txt}")
        covered_cores.append(learner._norm_rule_text_core(txt))
    if snap["custom_instructions"]:
        lines.append(f"- **额外叮嘱**：{_strip_corner_quotes(snap['custom_instructions'][:140])}")
        covered_cores.append(learner._norm_rule_text_core(snap["custom_instructions"]))
    lines.append("")

    # 4) 长期记住的要点（自动格式化为自然人话，并跳过上方目标与习惯已覆盖的重复条目）
    lines.append("## 长期记住的要点")
    if not snap["mem_enabled"]:
        lines.append("- **已暂停参考**：当前关闭了参考已保存记忆，AI 对话暂不读取自动记忆与本档案")
    elif snap["memories"]:
        seen_mem: set[str] = set()
        added_mem = 0
        pred_prefix_map = {
            "卡住": "易卡点：",
            "掌握": "已掌握：",
            "擅长": "熟悉方向：",
            "偏好": "个人偏好：",
            "目标": "",
            "背景": "",
            "关注": "",
            "事实": "",
            "学习": "正在学习：",
            "记录": "",
            "复习": "近期复习：",
            "实践": "实践方向：",
            "使用": "常用工具：",
            "遇到": "遇到的问题：",
            "准备": "备考与准备：",
            "完成": "已完成：",
        }
        for m in snap["memories"]:
            raw_c = _strip_corner_quotes(str(m.get("content") or "").strip())
            m_tr = re.match(
                r"^用户\s*(卡住|掌握|擅长|偏好|目标|背景|关注|事实|学习|记录|复习|实践|使用|遇到|准备|完成)\s+(.+)$",
                raw_c,
            )
            if m_tr:
                pred_k, obj_txt = m_tr.group(1), m_tr.group(2).strip()
                c_txt = f"{pred_prefix_map.get(pred_k, '')}{obj_txt}"
            else:
                c_txt = raw_c
            if len(c_txt) < 3:
                continue
            obj_core = learner._norm_rule_text_core(m_tr.group(2) if m_tr else c_txt)
            if obj_core and len(obj_core) >= 4 and any(
                c and (obj_core == c or obj_core in c or c in obj_core)
                for c in covered_cores
            ):
                continue
            key_norm = obj_core or c_txt.casefold()
            if key_norm in seen_mem:
                continue
            seen_mem.add(key_norm)
            lines.append(f"- {c_txt[:100]}")
            added_mem += 1
            if added_mem >= 8:
                break
        if added_mem == 0:
            lines.append("- 暂无额外沉淀要点，上方目标与习惯已覆盖当前记录，也可随时直接补充")
    else:
        lines.append("- 暂无沉淀要点，随着对话与练习会自动积累，也可随时直接编辑补充")
    lines.append("")

    # 5) 近期重点关注
    lines.append("## 近期重点关注")
    if snap["weak_concepts"]:
        for c in snap["weak_concepts"][:6]:
            pct = int(round(float(c.get("mastery") or 0.0) * 100))
            subj = _strip_corner_quotes(str(c.get("subject") or ""))
            name = _strip_corner_quotes(str(c.get("name") or ""))
            subj_tag = f"（{subj}）" if subj else ""
            lines.append(f"- **{name}**{subj_tag}：当前掌握度 {pct}%，建议优先巩固")
    elif snap["concepts"]:
        lines.append(f"- **整体稳健**：已沉淀 {len(snap['concepts'])} 个知识点，暂未发现明显薄弱断点")
    else:
        lines.append("- 暂无明显薄弱点记录，完成答疑或随堂练习后会自动标出")

    return _clean_md_corner_quotes("\n".join(lines).rstrip() + "\n")


def _build_structured_markdown_en(snap: dict[str, Any]) -> str:
    """Compose a concise, scannable English MEMORY.md bullet archive."""
    lines: list[str] = ["# My Study Memory Archive", ""]

    lines.append("## Current Goals & Focus")
    stage_lbl = _STAGE_LABELS_EN.get(snap["stage"], snap["stage"])
    id_bits = [x for x in (snap["name"], stage_lbl, snap["grade"], snap["major"]) if x]
    goal_lines: list[str] = []
    if id_bits:
        goal_lines.append(f"- **Background**: {' · '.join(id_bits)}")
    if snap["goals"]:
        for g in snap["goals"][:4]:
            title = _strip_corner_quotes(str(g.get("title") or ""))
            if not title:
                continue
            td = str(g.get("target_date") or "").strip()
            suffix = f" (target date {td})" if td else ""
            goal_lines.append(f"- **Primary goal**: {title}{suffix}")
    elif snap["goal_text"]:
        goal_lines.append(f"- **Current goal**: {_strip_corner_quotes(snap['goal_text'])}")
    if snap["tracks"]:
        goal_lines.append(f"- **Key subjects**: {', '.join(_strip_corner_quotes(t) for t in snap['tracks'][:5])}")
    if not goal_lines:
        goal_lines.append("- **Open**: No active study goal yet; edit directly here or add one below")
    lines.extend(goal_lines)
    lines.append("")

    lines.append("## Study Pace & Habits")
    pace_map = {"slow": "unhurried and thorough", "normal": "balanced", "fast": "brisk and focused"}
    pace_txt = pace_map.get(str(snap["prefs"].get("pace") or "normal"), "balanced")
    lines.append(f"- **Daily commitment**: about {snap['daily_minutes']} minutes per day ({pace_txt})")
    lines.append("- **Learning flow**: examples first, paired with structured explanations")
    lines.append("")

    lines.append("## Explanation & Writing Preferences")
    ts = snap["ts_prefs"]
    base_txt = _BASE_STYLE_EN.get(str(ts.get("base_style") or "guided"), _BASE_STYLE_EN["guided"])
    lines.append(f"- **Default tone**: {base_txt}")
    for h in snap["habits"][:6]:
        txt = _strip_corner_quotes(str(h.get("text") or ""))
        if not txt:
            continue
        subj = _strip_corner_quotes(str(h.get("subject") or "global"))
        label = "General habit" if subj == "global" else f"{subj} habit"
        lines.append(f"- **{label}**: {txt}")
    if snap["custom_instructions"]:
        lines.append(f"- **Custom instruction**: {_strip_corner_quotes(snap['custom_instructions'][:140])}")
    lines.append("")

    lines.append("## Key Remembered Points")
    if not snap["mem_enabled"]:
        lines.append("- **Paused**: Saved memory reference is turned off; AI replies will not read this archive")
    elif snap["memories"]:
        seen_mem: set[str] = set()
        added_mem = 0
        en_pred_map = {
            "learn": "Studying: ",
            "learns": "Studying: ",
            "record": "",
            "records": "",
            "review": "Reviewing: ",
            "reviews": "Reviewing: ",
            "practice": "Practicing: ",
            "practices": "Practicing: ",
            "use": "Using: ",
            "uses": "Using: ",
            "encounter": "Issue noted: ",
            "encounters": "Issue noted: ",
            "prepare": "Preparing for: ",
            "prepares": "Preparing for: ",
            "complete": "Completed: ",
            "completes": "Completed: ",
            "master": "Mastered: ",
            "masters": "Mastered: ",
            "prefer": "Preference: ",
            "prefers": "Preference: ",
            "struggle": "Sticking point: ",
            "struggles": "Sticking point: ",
        }
        zh_to_en_pred_map = {
            "卡住": "Sticking point: ",
            "掌握": "Mastered: ",
            "擅长": "Strength: ",
            "偏好": "Preference: ",
            "目标": "",
            "背景": "",
            "关注": "",
            "事实": "",
            "学习": "Studying: ",
            "记录": "",
            "复习": "Reviewing: ",
            "实践": "Practicing: ",
            "使用": "Using: ",
            "遇到": "Issue noted: ",
            "准备": "Preparing for: ",
            "完成": "Completed: ",
        }
        for m in snap["memories"]:
            raw_c = _strip_corner_quotes(str(m.get("content") or ""))
            m_en = re.match(
                r"^(?:User|Learner)\s+(learns?|records?|reviews?|practices?|uses?|encounters?|prepares?|completes?|masters?|prefers?|struggles?)(?:\s+(?:for|with|on))?\s+(.+)$",
                raw_c,
                re.I,
            )
            m_zh = re.match(
                r"^用户\s*(卡住|掌握|擅长|偏好|目标|背景|关注|事实|学习|记录|复习|实践|使用|遇到|准备|完成)\s+(.+)$",
                raw_c,
            )
            if m_en:
                c_txt = f"{en_pred_map.get(m_en.group(1).lower(), '')}{m_en.group(2).strip()}"
            elif m_zh:
                c_txt = f"{zh_to_en_pred_map.get(m_zh.group(1), '')}{m_zh.group(2).strip()}"
            else:
                c_txt = raw_c
            if len(c_txt) < 3:
                continue
            key_norm = c_txt.casefold()
            if key_norm in seen_mem:
                continue
            seen_mem.add(key_norm)
            lines.append(f"- {c_txt[:100]}")
            added_mem += 1
            if added_mem >= 8:
                break
        if added_mem == 0:
            lines.append("- No saved memory bullets yet; edit here anytime to add facts you want remembered")
    else:
        lines.append("- No saved memory bullets yet; they will grow naturally as you study or edit this file")
    lines.append("")

    lines.append("## Recent Weak Spots")
    if snap["weak_concepts"]:
        for c in snap["weak_concepts"][:6]:
            pct = int(round(float(c.get("mastery") or 0.0) * 100))
            subj = _strip_corner_quotes(str(c.get("subject") or ""))
            name = _strip_corner_quotes(str(c.get("name") or ""))
            subj_tag = f" ({subj})" if subj else ""
            lines.append(f"- **{name}**{subj_tag}: current mastery {pct}%, prioritize review")
    elif snap["concepts"]:
        lines.append(f"- **On track**: {len(snap['concepts'])} concepts tracked with no urgent weak spots")
    else:
        lines.append("- No urgent weak spots detected yet")

    return _clean_md_corner_quotes("\n".join(lines).rstrip() + "\n")


def _build_local_sections(snap: dict[str, Any], lang_norm: str) -> dict[str, str]:
    if lang_norm == "en":
        return _build_local_sections_en(snap)
    return _build_local_sections_zh(snap)


def _build_local_sections_zh(snap: dict[str, Any]) -> dict[str, str]:
    if snap["is_empty"]:
        return {
            "overview": "随着你的对话、笔记和随堂练习不断积累，这里会自动沉淀成一份懂你的学习画像。你也可以直接在下方告诉我你当前的科目、目标或喜欢的讲解方式。",
            "study_style": f"目前默认按每日约 {snap['daily_minutes']} 分钟的节奏规划，优先采用先看例子再建立概念、循序渐进的引导方式。",
            "current_focus": "暂时还没有登记明确的学习目标或主攻科目，你可以随时在下方说一句，例如“这学期主攻操作系统和数据结构”。",
            "explanation_prefs": "当前保持温和引导的默认讲解风格，尚未添加特别的写作或推导偏好。",
            "weak_spots": "还没有发现需要重点补漏的错题或薄弱知识点，开始对话或完成几道练习后会自动在这里为你标出。",
        }

    # 1) 总览
    stage_lbl = _STAGE_LABELS_ZH.get(snap["stage"], snap["stage"])
    id_bits = [x for x in (stage_lbl, snap["grade"], snap["major"]) if x]
    who = f"{snap['name']}，" if snap["name"] else ""
    if id_bits:
        ov_head = f"{who}你目前处于{' · '.join(id_bits)}阶段"
    else:
        ov_head = f"{who}你正在知络中持续推进个人知识体系建设"
    if snap["tracks"]:
        ov_mid = f"，重点围绕{'、'.join(snap['tracks'][:4])}展开学习"
    elif snap["goals"]:
        ov_mid = f"，当前主线围绕“{snap['goals'][0].get('title', '')}”推进"
    elif snap["goal_text"]:
        ov_mid = f"，当前目标聚焦在“{snap['goal_text']}”"
    else:
        ov_mid = ""
    ov_tail = f"，整体保持每日约 {snap['daily_minutes']} 分钟的学习节奏。"
    if not snap["mem_enabled"]:
        ov_tail += "目前你已暂停参考已保存记忆，本页仅依据档案、目标与练习记录生成。"
    overview = ov_head + ov_mid + ov_tail

    # 2) 学习方式与节奏
    p = snap["prefs"]
    order_txt = learner.PREF_OPTIONS["order"].get(str(p.get("order") or "inductive"), "先例子后定义")
    way_txt = learner.PREF_OPTIONS["way"].get(str(p.get("way") or "lecture"), "直接讲授")
    form_txt = learner.PREF_OPTIONS["form"].get(str(p.get("form") or "text"), "文字为主")
    pace_map = {"slow": "偏细致从容", "normal": "张弛适中", "fast": "紧凑高效"}
    pace_txt = pace_map.get(str(p.get("pace") or "normal"), "张弛适中")
    study_style = (
        f"日常节奏{pace_txt}，每日计划投入约 {snap['daily_minutes']} 分钟；"
        f"理解新知识时偏好{order_txt}、以{way_txt}和{form_txt}相结合的方式推进。"
    )

    # 3) 当前科目与目标
    focus_parts: list[str] = []
    if snap["goals"]:
        g_descs = []
        for g in snap["goals"][:3]:
            t = str(g.get("title") or "").strip()
            td = str(g.get("target_date") or "").strip()
            g_descs.append(f"“{t}”（目标日期 {td}）" if td else f"“{t}”")
        focus_parts.append("正在推进的主线目标包括" + "、".join(g_descs))
    elif snap["goal_text"]:
        focus_parts.append(f"当前学习目标聚焦于“{snap['goal_text']}”")
    if snap["tracks"]:
        focus_parts.append("关注学科方向涵盖" + "、".join(snap["tracks"][:5]))
    if snap["memories"]:
        mem_snips = []
        for m in snap["memories"][:4]:
            c_txt = re.sub(r"^用户\s*(?:目标|背景|偏好|关注)\s*", "", str(m.get("content") or "").strip())
            if c_txt and len(c_txt) >= 4:
                mem_snips.append(c_txt[:42])
        if mem_snips:
            focus_parts.append("结合近期记忆沉淀，你近期格外关注：" + "；".join(mem_snips[:3]))
    current_focus = "。".join(focus_parts) + "。" if focus_parts else "尚未设定具体考试节点或长期主线目标，你可以直接在下方告诉我下一步想攻克的科目。"

    # 4) 讲解与写作偏好
    ts = snap["ts_prefs"]
    base_txt = _BASE_STYLE_ZH.get(str(ts.get("base_style") or "guided"), _BASE_STYLE_ZH["guided"])
    exp_parts: list[str] = [f"整体沟通基调偏向{base_txt}"]
    habit_txts: list[str] = []
    for h in snap["habits"][:5]:
        subj = str(h.get("subject") or "global")
        txt = str(h.get("text") or "").strip()
        if not txt:
            continue
        habit_txts.append(txt if subj == "global" else f"{subj}方面{txt}")
    if habit_txts:
        exp_parts.append("已记住的具体讲解习惯有：" + "；".join(habit_txts))
    if snap["custom_instructions"]:
        exp_parts.append(f"此外你额外叮嘱了“{snap['custom_instructions'][:90]}”")
    explanation_prefs = "。".join(exp_parts) + "。"

    # 5) 最近薄弱与关注点
    if snap["weak_concepts"]:
        names = [
            f"{c['name']}（{c['subject']}）" if c.get("subject") else c["name"]
            for c in snap["weak_concepts"][:5]
        ]
        weak_spots = f"近期在{'、'.join(names)}这几个知识点上掌握度偏低或仍有未销账错题，复习时建议优先回看并做一两道变式巩固。"
    elif snap["concepts"]:
        weak_spots = f"目前知识网中已沉淀 {len(snap['concepts'])} 个知识点，暂未发现明显的错题积压或薄弱断点，保持当前复盘频率即可。"
    else:
        weak_spots = "目前暂无明显的薄弱知识点记录，随着后续答疑与练习，需要重点巩固的概念会自动出现在这里。"

    return {
        "overview": _strip_corner_quotes(overview),
        "study_style": _strip_corner_quotes(study_style),
        "current_focus": _strip_corner_quotes(current_focus),
        "explanation_prefs": _strip_corner_quotes(explanation_prefs),
        "weak_spots": _strip_corner_quotes(weak_spots),
    }


def _build_local_sections_en(snap: dict[str, Any]) -> dict[str, str]:
    if snap["is_empty"]:
        return {
            "overview": "As you chat, take notes, and practice, KnowWeave will weave a clear picture of your learning journey here. You can also tell me your goals or preferred explanation style right below.",
            "study_style": f"Your default pace is set to about {snap['daily_minutes']} minutes per day, starting with intuitive examples before formal definitions.",
            "current_focus": "No active study goals or primary subjects are recorded yet. Share what you are working on below anytime.",
            "explanation_prefs": "Using the default gentle guided tone with no custom explanation rules added yet.",
            "weak_spots": "No weak concepts or unresolved mistakes have been detected yet. They will appear here automatically as you practice.",
        }

    stage_lbl = _STAGE_LABELS_EN.get(snap["stage"], snap["stage"])
    id_bits = [x for x in (stage_lbl, snap["grade"], snap["major"]) if x]
    who = f"{snap['name']}, " if snap["name"] else ""
    ov_head = f"{who}you are currently learning in the {' · '.join(id_bits)} stage" if id_bits else f"{who}you are building your personal knowledge base in KnowWeave"
    ov_tail = f" at a steady pace of roughly {snap['daily_minutes']} minutes per day."
    if not snap["mem_enabled"]:
        ov_tail += " Saved memory reference is currently paused, so this summary reflects only your profile, goals, and study records."
    overview = ov_head + ov_tail

    pace_map = {"slow": "unhurried and thorough", "normal": "balanced", "fast": "brisk and focused"}
    pace_txt = pace_map.get(str(snap["prefs"].get("pace") or "normal"), "balanced")
    study_style = f"You prefer a {pace_txt} cadence around {snap['daily_minutes']} minutes daily, blending clear examples with structured walkthroughs."

    focus_bits: list[str] = []
    if snap["goals"]:
        titles = ", ".join(f'"{g.get("title", "")}"' for g in snap["goals"][:3] if g.get("title"))
        if titles:
            focus_bits.append(f"Active goals include {titles}.")
    elif snap["goal_text"]:
        focus_bits.append(f'Current goal centers on "{snap["goal_text"]}".')
    if snap["tracks"]:
        focus_bits.append("Key tracks: " + ", ".join(snap["tracks"][:5]) + ".")
    current_focus = " ".join(focus_bits) if focus_bits else "No specific exam milestone or active goal is set yet."

    base_txt = _BASE_STYLE_EN.get(str(snap["ts_prefs"].get("base_style") or "guided"), _BASE_STYLE_EN["guided"])
    exp_bits = [f"Overall tone favors {base_txt}."]
    if snap["habits"]:
        exp_bits.append("Active habits: " + "; ".join(str(h.get("text") or "") for h in snap["habits"][:4] if h.get("text")) + ".")
    if snap["custom_instructions"]:
        exp_bits.append(f'Additional custom note: "{snap["custom_instructions"][:90]}".')
    explanation_prefs = " ".join(exp_bits)

    if snap["weak_concepts"]:
        names = ", ".join(c["name"] for c in snap["weak_concepts"][:5])
        weak_spots = f"Recent gaps or unresolved mistakes cluster around {names}. Reviewing these first will pay off quickly."
    else:
        weak_spots = "No urgent weak spots or overdue mistakes detected right now."

    return {
        "overview": _strip_corner_quotes(overview),
        "study_style": _strip_corner_quotes(study_style),
        "current_focus": _strip_corner_quotes(current_focus),
        "explanation_prefs": _strip_corner_quotes(explanation_prefs),
        "weak_spots": _strip_corner_quotes(weak_spots),
    }


async def _polish_sections_with_llm(
    local_sections: dict[str, str],
    snap: dict[str, Any],
    lang_norm: str,
) -> dict[str, str] | None:
    if not _has_online_llm() or snap["is_empty"]:
        return None
    from ..providers.registry import llm_for

    lang_hint = "English" if lang_norm == "en" else ("日本語" if lang_norm == "ja" else "自然温暖的简体中文")
    draft_json = json.dumps(local_sections, ensure_ascii=False)
    prompt = (
        f"请将下面这份学习者个人画像草稿润色为平实、真诚、像熟悉这位学生的老师写的自然档案段落（语言：{lang_hint}）。\n"
        "严格要求：\n"
        "1. 绝不编造草稿之外的事实、成绩或科目；\n"
        "2. 严禁出现任何程序开发黑话（如 JSON、数据库、槽位、钩子、V6、三元组）、广告/杂志腔、空泛夸奖和直角引号；\n"
        "3. 每段保持 1 至 2 句精炼自然的话；\n"
        '4. 严格输出 JSON：{"overview": "...", "study_style": "...", "current_focus": "...", "explanation_prefs": "...", "weak_spots": "..."}\n\n'
        f"画像草稿：{draft_json}"
    )
    try:
        llm = llm_for("summarize")
        parsed = await asyncio.wait_for(
            llm.json(prompt, purpose="session_summary", default=None, max_tokens=700, temperature=0.3),
            timeout=12.0,
        )
        if not isinstance(parsed, dict):
            return None
        out: dict[str, str] = {}
        for k in _SECTION_KEYS:
            val = _strip_corner_quotes(str(parsed.get(k) or ""))
            if not val:
                return None
            out[k] = val[:420]
        return out
    except Exception as exc:  # noqa: BLE001
        log.debug("Profile summary AI polish skipped/failed; using deterministic sections: %s", exc)
        return None


async def get_profile_summary(*, refresh: bool = False, lang: str = "zh-CN") -> dict[str, Any]:
    """获取学习记忆主档案 MEMORY.md 与自然语言摘要（带底层数据指纹缓存、手改锁定保护与离线零报错兜底）。"""
    lang_norm = _norm_lang(lang)
    snap = _collect_snapshot_data()
    user_edited = is_memory_md_user_edited()
    disk_md = _read_memory_md_disk() if user_edited else None
    if user_edited and disk_md is None:
        user_edited = False
    md_sig = hashlib.sha256((disk_md or "").encode("utf-8")).hexdigest()[:16] if user_edited else ""
    fp = _compute_fingerprint(snap, lang_norm, user_edited=user_edited, md_sig=md_sig)
    cache_key = f"{_CACHE_KEY_PREFIX}{lang_norm}"

    if not refresh:
        cached = db.get_setting(cache_key)
        if (
            isinstance(cached, dict)
            and cached.get("fingerprint") == fp
            and isinstance(cached.get("payload"), dict)
            and "markdown" in cached["payload"]
        ):
            # 确保非手改模式下磁盘上始终存在对应的 MEMORY.md
            if not user_edited and not memory_md_path().is_file():
                try:
                    _atomic_write_memory_md(str(cached["payload"].get("markdown") or ""))
                except Exception:  # noqa: BLE001
                    log.warning("Failed syncing cached MEMORY.md to disk", exc_info=True)
            return cached["payload"]

    sections = _build_local_sections(snap, lang_norm)
    mode = "local"
    if not snap["is_empty"]:
        polished = await _polish_sections_with_llm(sections, snap, lang_norm)
        if polished:
            sections = polished
            mode = "ai_polished"

    if user_edited:
        md_text = disk_md if disk_md is not None else ""
    else:
        md_text = _build_structured_markdown(snap, lang_norm)
        try:
            _atomic_write_memory_md(md_text)
        except Exception:  # noqa: BLE001
            log.warning("Failed persisting auto-generated MEMORY.md to disk", exc_info=True)

    effective_is_empty = bool(snap["is_empty"]) and not (user_edited and bool(md_text.strip()))

    payload: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "updated_at": db.now(),
        "memory_enabled": snap["mem_enabled"],
        "chat_history_enabled": snap["hist_enabled"],
        "is_empty": effective_is_empty,
        "file_name": MEMORY_MD_FILENAME,
        "is_user_edited": user_edited,
        "markdown": md_text,
        "sections": sections,
        "weak_concepts": snap["weak_concepts"],
        "source_counts": {
            "goals": len(snap["goals"]),
            "memories": len(snap["memories"]),
            "habits": len(snap["habits"]),
            "concepts": len(snap["concepts"]),
            "weak_concepts": len(snap["weak_concepts"]),
        },
    }
    try:
        db.set_setting(cache_key, {"fingerprint": fp, "payload": payload})
    except Exception:  # noqa: BLE001
        log.debug("Failed persisting profile_summary cache for %s", lang_norm, exc_info=True)
    return payload


async def save_profile_markdown(
    markdown: str = "",
    *,
    reset: bool = False,
    lang: str = "zh-CN",
) -> dict[str, Any]:
    """保存用户亲手编辑的 MEMORY.md，或在 reset=True 时解除锁定并重新按最新数据自动生成。"""
    lang_norm = _norm_lang(lang)
    if reset:
        try:
            learner.save_profile_snapshot("重置 MEMORY.md 前快照")
        except Exception:  # noqa: BLE001
            log.warning("Failed saving profile snapshot before resetting MEMORY.md", exc_info=True)
        db.set_setting(_USER_EDITED_KEY, False)
        _clear_summary_caches()
        try:
            from ..harness import context as ctxeng

            ctxeng.invalidate_all()
        except Exception:  # noqa: BLE001
            log.debug("Failed invalidating harness context after MEMORY.md reset", exc_info=True)
        return await get_profile_summary(refresh=True, lang=lang_norm)

    text = str(markdown if markdown is not None else "").replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > _MAX_MARKDOWN_LEN:
        raise DomainValueError(
            ERR_LEARN_SUMMARY_INPUT_TOO_LONG,
            status_code=400,
            params={"max": _MAX_MARKDOWN_LEN, "length": len(text)},
        )

    try:
        learner.save_profile_snapshot("编辑 MEMORY.md 前快照")
    except Exception:  # noqa: BLE001
        log.warning("Failed saving profile snapshot before saving MEMORY.md", exc_info=True)

    _atomic_write_memory_md(text)
    db.set_setting(_USER_EDITED_KEY, True)
    _clear_summary_caches()
    try:
        from ..harness import context as ctxeng

        ctxeng.invalidate_all()
    except Exception:  # noqa: BLE001
        log.debug("Failed invalidating harness context after MEMORY.md save", exc_info=True)
    return await get_profile_summary(refresh=False, lang=lang_norm)


def _remove_matching_bullets(lines: list[str], keyword: str) -> list[str]:
    kw = str(keyword or "").strip().casefold()
    if not kw:
        return lines
    out: list[str] = []
    for ln in lines:
        stripped = ln.lstrip()
        if (stripped.startswith("- ") or stripped.startswith("* ") or stripped.startswith("+ ")) and kw in stripped.casefold():
            continue
        out.append(ln)
    return out


def _insert_bullet_under_section(
    lines: list[str],
    heading_candidates: tuple[str, ...],
    default_heading: str,
    bullet: str,
) -> list[str]:
    clean_bullet = _clean_md_corner_quotes(bullet).strip()
    if not clean_bullet:
        return lines
    norm_target = clean_bullet.casefold()
    if any(ln.strip().casefold() == norm_target for ln in lines):
        return lines

    sec_idx = -1
    for idx, ln in enumerate(lines):
        low = ln.strip().casefold()
        if low.startswith("## ") and any(cand.casefold() in low for cand in heading_candidates):
            sec_idx = idx
            break

    if sec_idx >= 0:
        end_idx = len(lines)
        for j in range(sec_idx + 1, len(lines)):
            if lines[j].lstrip().startswith("## "):
                end_idx = j
                break
        insert_at = end_idx
        while insert_at > sec_idx + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines.insert(insert_at, clean_bullet)
        return lines

    if lines and lines[-1].strip():
        lines.append("")
    lines.append(default_heading)
    lines.append(clean_bullet)
    return lines


def _merge_changes_into_memory_md(
    existing_md: str,
    applied_pairs: list[tuple[dict[str, Any], dict[str, str]]],
    lang_norm: str,
) -> str:
    """将对话式更新同步合并进用户手改版 MEMORY.md，保留其他手写内容。"""
    text = str(existing_md or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines() if text.strip() else ([
        "# My Study Memory Archive" if lang_norm == "en" else "# 我的学习记忆档案"
    ])
    use_en = lang_norm == "en"

    for mut, ch in applied_pairs:
        kind = str(ch.get("kind") or mut.get("kind") or "").strip()
        if kind == "memory_forget":
            kw = str(mut.get("keyword") or "").strip()
            if kw:
                lines = _remove_matching_bullets(lines, kw)
        elif kind == "habit_disable":
            txt = str(mut.get("text") or "").strip()
            if txt:
                lines = _remove_matching_bullets(lines, txt)
        elif kind == "goal_update":
            summary = _strip_corner_quotes(str(ch.get("summary") or ""))
            if summary:
                bullet = f"- **Goal update**: {summary}" if use_en else f"- **目标更新**：{summary}"
                lines = _insert_bullet_under_section(
                    lines,
                    ("当前目标", "目标与方向", "current goals", "goals & focus"),
                    "## Current Goals & Focus" if use_en else "## 当前目标与方向",
                    bullet,
                )
        elif kind == "habit_upsert":
            txt = _strip_corner_quotes(str(mut.get("text") or ""))
            subj = _strip_corner_quotes(str(mut.get("subject") or "global"))
            if txt:
                if use_en:
                    lbl = "Explanation preference" if subj == "global" else f"{subj} preference"
                    bullet = f"- **{lbl}**: {txt}"
                else:
                    lbl = "讲解习惯" if subj == "global" else f"{subj}习惯"
                    bullet = f"- **{lbl}**：{txt}"
                lines = _insert_bullet_under_section(
                    lines,
                    ("讲解与写作偏好", "讲解偏好", "explanation", "writing preferences"),
                    "## Explanation & Writing Preferences" if use_en else "## 讲解与写作偏好",
                    bullet,
                )
        elif kind == "memory_upsert":
            content = _strip_corner_quotes(str(mut.get("content") or ""))
            if content:
                lines = _insert_bullet_under_section(
                    lines,
                    ("长期记住的要点", "记住的要点", "key remembered", "remembered points"),
                    "## Key Remembered Points" if use_en else "## 长期记住的要点",
                    f"- {content[:120]}",
                )

    return _clean_md_corner_quotes("\n".join(lines).rstrip() + "\n")


def _parse_update_intent_deterministic(
    instruction: str,
    current_summary: dict[str, Any],
    lang_norm: str,
) -> dict[str, Any]:
    """零 LLM 确定性意图拆分：准确识别目标修改、讲解习惯增删、记忆增忘与纯问答。"""
    text = instruction.strip()
    mutations: list[dict[str, Any]] = []
    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c.strip()]

    for cl in clauses:
        matched_clause = False

        # 1) 取消/停用习惯
        m_hd = _HABIT_DISABLE_RE.search(cl)
        if m_hd:
            target = (m_hd.group(1) or m_hd.group(2) or "").strip("“”\"' ")
            if target:
                mutations.append({"kind": "habit_disable", "text": target, "subject": "global"})
                matched_clause = True

        # 2) 忘掉 / 淡化旧背景或已放弃科目
        m_fg = _FORGET_RE.search(cl)
        if m_fg and not matched_clause:
            kw = m_fg.group(1).strip("“”\"' 的事了啦吧呢")
            if kw:
                mutations.append({"kind": "memory_forget", "keyword": kw})
                matched_clause = True

        # 3) 变更目标方向 / 每日时长 / 目标日期
        goal_payload: dict[str, Any] = {}
        m_gs = _GOAL_SWITCH_RE.search(cl)
        if m_gs:
            title_c = m_gs.group(1).strip("“”\"' 了啦吧呢")
            if title_c:
                goal_payload["title"] = title_c
        m_dm = _DAILY_MIN_RE.search(cl)
        if m_dm:
            dm_raw = m_dm.group(1) or m_dm.group(2)
            if dm_raw:
                dm_val = int(dm_raw)
                if 15 <= dm_val <= 720:
                    goal_payload["daily_minutes"] = dm_val
        m_dt = _DATE_RE.search(cl)
        if m_dt:
            goal_payload["target_date"] = m_dt.group(1)
        if goal_payload:
            mutations.append({"kind": "goal_update", **goal_payload})
            matched_clause = True

        # 4) 新增/调整讲解习惯
        if (not matched_clause) and _HABIT_UPSERT_RE.search(cl):
            clean_rule = re.sub(r"^(?:以后|今后|请|麻烦|希望|平时|每次)\s*", "", cl).strip("“”\"' ")
            if len(clean_rule) >= 3:
                mutations.append({"kind": "habit_upsert", "text": clean_rule[:90], "subject": "global"})
                matched_clause = True

        # 5) 显式新增记忆事实
        if not matched_clause:
            m_mem = _MEMORY_UPSERT_RE.search(cl)
            if m_mem:
                fact = m_mem.group(1).strip("“”\"' ")
                if len(fact) >= 2:
                    mutations.append({"kind": "memory_upsert", "content": fact[:160]})
                    matched_clause = True

    if mutations:
        return {"mutations": mutations, "qa_reply": ""}

    # 纯问答模式（零写库）
    secs = current_summary.get("sections") or {}
    weak = current_summary.get("weak_concepts") or []
    if lang_norm == "en":
        if re.search(r"weak|gap|mistake|review", text, re.I):
            qa = secs.get("weak_spots") or "No obvious weak spots have been recorded yet."
        elif re.search(r"goal|focus|plan|target", text, re.I):
            qa = secs.get("current_focus") or "No active goals are recorded yet."
        elif re.search(r"style|habit|explain|prefer", text, re.I):
            qa = secs.get("explanation_prefs") or secs.get("study_style") or ""
        else:
            qa = secs.get("overview") or "Here is your latest learning profile summary."
        return {"mutations": [], "qa_reply": _strip_corner_quotes(qa)}

    if re.search(r"弱|错题|补漏|不会|薄弱", text):
        if weak:
            w_names = "、".join(c["name"] for c in weak[:4])
            qa = f"从目前的学习记录来看，最需要优先巩固的是{w_names}。{secs.get('weak_spots') or ''}"
        else:
            qa = secs.get("weak_spots") or "目前还没有记录到明显的薄弱知识点。"
    elif re.search(r"目标|主线|考什么|重点|科目", text):
        qa = secs.get("current_focus") or "目前尚未设置具体的学习目标。"
    elif re.search(r"习惯|风格|讲解|偏好", text):
        qa = secs.get("explanation_prefs") or secs.get("study_style") or "目前采用温和引导的默认讲解风格。"
    else:
        qa = secs.get("overview") or "以上是你当前最新的学习画像。"
    return {"mutations": [], "qa_reply": _strip_corner_quotes(qa)}


async def _parse_update_intent_with_llm(
    instruction: str,
    current_summary: dict[str, Any],
    lang_norm: str,
) -> dict[str, Any] | None:
    if not _has_online_llm():
        return None
    from ..providers.registry import llm_for

    prompt = (
        "你是知络学习画像助手。请分析学习者在画像页底部输入框发来的这句话，判断它是纯询问画像内容，还是包含对学习目标、讲解习惯或长期记忆的更新要求。\n"
        f"当前学习画像摘要：{json.dumps(current_summary.get('sections') or {}, ensure_ascii=False)}\n"
        f"学习者输入：{instruction}\n\n"
        "请严格输出 JSON：\n"
        '{"qa_reply": "若为纯询问直接给 1-2 句温和自然的答复，否则留空", '
        '"mutations": ['
        '{"kind": "goal_update", "title": "新目标名(可选)", "daily_minutes": 60, "target_date": "YYYY-MM-DD(可选)"}, '
        '{"kind": "habit_upsert", "subject": "global或具体学科", "text": "简洁习惯描述"}, '
        '{"kind": "habit_disable", "subject": "global或具体学科", "text": "要停用的习惯关键词"}, '
        '{"kind": "memory_upsert", "content": "要记住的个人学习事实"}, '
        '{"kind": "memory_forget", "keyword": "要淡化或遗忘的旧背景/科目关键词"}'
        "]}\n"
        "注意：1) 纯提问时 mutations 必须为空数组 []；2) 讲解方式或回复偏好一律归入 habit_upsert/habit_disable，客观学习背景与学情事实才归入 memory_upsert/memory_forget，避免两边重复存；3) 严禁使用直角引号或技术术语。"
    )
    try:
        llm = llm_for("summarize")
        parsed = await asyncio.wait_for(
            llm.json(prompt, purpose="extract", default=None, max_tokens=500, temperature=0.1),
            timeout=10.0,
        )
        if not isinstance(parsed, dict):
            return None
        raw_muts = parsed.get("mutations")
        muts = [m for m in raw_muts if isinstance(m, dict) and m.get("kind")] if isinstance(raw_muts, list) else []
        qa = _strip_corner_quotes(str(parsed.get("qa_reply") or ""))
        if not muts and not qa:
            return None
        return {"mutations": muts, "qa_reply": qa}
    except Exception as exc:  # noqa: BLE001
        log.debug("Profile summary intent LLM parsing failed; falling back to rules: %s", exc)
        return None


def _apply_goal_update(mut: dict[str, Any], *, mem_enabled: bool, lang_norm: str) -> dict[str, str] | None:
    title = str(mut.get("title") or "").strip()[:80]
    target_date = str(mut.get("target_date") or "").strip()[:20]
    daily_minutes = mut.get("daily_minutes")
    dm_int: int | None = None
    if daily_minutes is not None:
        try:
            v = int(daily_minutes)
            if 15 <= v <= 720:
                dm_int = v
        except (TypeError, ValueError):
            dm_int = None

    fields: dict[str, Any] = {}
    if title:
        fields["title"] = title
    if target_date:
        fields["target_date"] = target_date
    if dm_int is not None:
        fields["daily_minutes"] = dm_int
    if not fields:
        return None

    active_goals = daily_plan.list_goals(active_only=True)
    if active_goals:
        daily_plan.update_goal(active_goals[0]["id"], fields)
    elif title:
        daily_plan.create_goal(title, target_date=target_date or None, daily_minutes=dm_int or 60)

    prof_patch: dict[str, Any] = {}
    if title:
        prof_patch["goal"] = title
    if dm_int is not None:
        prof_patch["daily_minutes"] = dm_int
    if prof_patch:
        learner.update_profile(prof_patch)

    if mem_enabled and title:
        try:
            from ..memory import strategies as mem_strat

            mem_strat.expire_retired_syllabus_memories(title, ts=db.now())
        except Exception:  # noqa: BLE001
            log.debug("Failed expiring retired syllabus memories during goal_update", exc_info=True)

    parts_zh: list[str] = []
    parts_en: list[str] = []
    if title:
        parts_zh.append(f"主线方向更新为“{title}”")
        parts_en.append(f'Goal updated to "{title}"')
    if dm_int is not None:
        parts_zh.append(f"每日时长调整为 {dm_int} 分钟")
        parts_en.append(f"Daily pace set to {dm_int} min")
    if target_date:
        parts_zh.append(f"目标日期设为 {target_date}")
        parts_en.append(f"Target date set to {target_date}")
    summary = "; ".join(parts_en) if lang_norm == "en" else "，".join(parts_zh)
    return {"kind": "goal_update", "summary": _strip_corner_quotes(summary)}


def _apply_habit_change(mut: dict[str, Any], *, lang_norm: str) -> dict[str, str] | None:
    kind = str(mut.get("kind") or "")
    text = str(mut.get("text") or "").strip()[:96]
    subject = str(mut.get("subject") or "global").strip() or "global"
    if not text:
        return None
    if kind == "habit_disable":
        # 先在已有启用习惯中做模糊子串匹配，避免要求用户一字不差背出原句
        prof = learner.get_profile()
        rules = learner.normalize_habit_rules((prof.get("prefs") or {}).get("rules") or [], dedupe=True)
        hit = next(
            (r for r in rules if r.get("enabled", True) and not r.get("pinned") and (text.casefold() in r["text"].casefold() or r["text"].casefold() in text.casefold())),
            None,
        )
        if hit:
            res = learner.adapt_habit_rule(
                subject=hit["subject"],
                text=hit["text"],
                action="disable",
                origin="manual",
                respect_auto_toggle=False,
            )
            if res.get("ok"):
                lbl = f'Disabled habit: {hit["text"]}' if lang_norm == "en" else f"已停用讲解习惯：{hit['text']}"
                return {"kind": "habit_disable", "summary": _strip_corner_quotes(lbl)}
        return None

    res = learner.adapt_habit_rule(
        subject=subject,
        text=text,
        action="upsert",
        origin="manual",
        respect_auto_toggle=False,
    )
    if res.get("ok"):
        lbl = f"Saved explanation preference: {text}" if lang_norm == "en" else f"新增讲解习惯：{text}"
        return {"kind": "habit_upsert", "summary": _strip_corner_quotes(lbl)}
    return None


def _apply_memory_change(mut: dict[str, Any], *, mem_enabled: bool, lang_norm: str) -> tuple[dict[str, str] | None, str]:
    kind = str(mut.get("kind") or "")
    if not mem_enabled:
        notice = (
            "Saved memory storage is currently paused, so this note was not saved to long-term memory."
            if lang_norm == "en"
            else "当前已关闭参考已保存记忆，暂未写入或改写长期记忆，本次仅作即时说明。"
        )
        return None, notice

    now_ts = db.now()
    if kind == "memory_forget":
        kw = str(mut.get("keyword") or "").strip()
        if not kw:
            return None, ""
        kw_low = kw.casefold()
        archived = 0
        for row in db.q("SELECT id, key, content FROM memory_items WHERE strategy='v6' AND valid_to IS NULL"):
            blob = f"{row.get('key') or ''} {row.get('content') or ''}".casefold()
            if kw_low in blob:
                db.update("memory_items", "id", row["id"], {"valid_to": now_ts, "updated": now_ts})
                archived += 1
        try:
            from ..memory import strategies as mem_strat

            archived += int(mem_strat.expire_retired_syllabus_memories(f"不再考{kw}", ts=now_ts) or 0)
        except Exception:  # noqa: BLE001
            log.debug("Failed expiring syllabus memories for keyword %s", kw, exc_info=True)
        lbl = (
            f'Archived {archived} memory record(s) related to "{kw}"'
            if lang_norm == "en"
            else (f"已归档 {archived} 条关于“{kw}”的旧记录" if archived else f"已标记不再重点提及“{kw}”")
        )
        return {"kind": "memory_forget", "summary": _strip_corner_quotes(lbl)}, ""

    if kind == "memory_upsert":
        content = str(mut.get("content") or "").strip()[:200]
        if not content:
            return None, ""
        key = f"用户|事实|{content[:60]}"
        existing = db.q1(
            "SELECT id FROM memory_items WHERE strategy='v6' AND valid_to IS NULL AND (key=? OR content=?)",
            (key, content),
        )
        if existing:
            db.update("memory_items", "id", existing["id"], {"content": content, "updated": now_ts})
        else:
            db.insert(
                "memory_items",
                {
                    "id": db.new_id(),
                    "strategy": "v6",
                    "kind": "core",
                    "key": key,
                    "content": content,
                    "importance": 0.85,
                    "valid_from": now_ts,
                    "created": now_ts,
                    "updated": now_ts,
                    "accessed": now_ts,
                },
            )
        lbl = f'Remembered: "{content[:60]}"' if lang_norm == "en" else f"已记入长期背景：{content[:60]}"
        return {"kind": "memory_upsert", "summary": _strip_corner_quotes(lbl)}, ""

    return None, ""


async def update_profile_summary(instruction: str, *, lang: str = "zh-CN") -> dict[str, Any]:
    """通过自然语言询问或更新学习画像（目标/习惯/记忆/纯问答），写入前自动保存画像快照。"""
    raw = str(instruction or "").strip()
    if not raw:
        raise DomainValueError(ERR_LEARN_SUMMARY_INPUT_EMPTY, status_code=400)
    if len(raw) > _MAX_INSTRUCTION_LEN:
        raise DomainValueError(
            ERR_LEARN_SUMMARY_INPUT_TOO_LONG,
            status_code=400,
            params={"max": _MAX_INSTRUCTION_LEN, "length": len(raw)},
        )

    lang_norm = _norm_lang(lang)
    current = await get_profile_summary(refresh=False, lang=lang_norm)
    mem_enabled = bool(current.get("memory_enabled", True))

    parsed = await _parse_update_intent_with_llm(raw, current, lang_norm)
    if parsed is None:
        parsed = _parse_update_intent_deterministic(raw, current, lang_norm)

    mutations = parsed.get("mutations") or []
    qa_reply = _strip_corner_quotes(str(parsed.get("qa_reply") or ""))

    if not mutations:
        reply_txt = qa_reply or (
            "I have checked your latest learning profile above."
            if lang_norm == "en"
            else "已对照你的最新学习画像整理答复，如需调整目标或讲解习惯也可以直接告诉我。"
        )
        return {
            "ok": True,
            "reply": _strip_corner_quotes(reply_txt),
            "applied_changes": [],
            "summary": current,
        }

    # 写变更前强制自动保存画像快照，保障可回溯
    try:
        learner.save_profile_snapshot("画像对话更新前快照")
    except Exception:  # noqa: BLE001
        log.warning("Failed saving profile snapshot before profile_summary update", exc_info=True)

    applied_changes: list[dict[str, str]] = []
    applied_pairs: list[tuple[dict[str, Any], dict[str, str]]] = []
    extra_notices: list[str] = []

    for mut in mutations:
        kind = str(mut.get("kind") or "").strip()
        if kind == "goal_update":
            ch = _apply_goal_update(mut, mem_enabled=mem_enabled, lang_norm=lang_norm)
            if ch:
                applied_changes.append(ch)
                applied_pairs.append((mut, ch))
        elif kind in ("habit_upsert", "habit_disable"):
            ch = _apply_habit_change(mut, lang_norm=lang_norm)
            if ch:
                applied_changes.append(ch)
                applied_pairs.append((mut, ch))
        elif kind in ("memory_upsert", "memory_forget"):
            ch, notice = _apply_memory_change(mut, mem_enabled=mem_enabled, lang_norm=lang_norm)
            if ch:
                applied_changes.append(ch)
                applied_pairs.append((mut, ch))
            if notice and notice not in extra_notices:
                extra_notices.append(notice)

    if applied_pairs and is_memory_md_user_edited():
        existing_md = _read_memory_md_disk()
        if existing_md is not None:
            try:
                merged_md = _merge_changes_into_memory_md(existing_md, applied_pairs, lang_norm)
                _atomic_write_memory_md(merged_md)
            except Exception:  # noqa: BLE001
                log.warning("Failed merging profile_summary update into user-edited MEMORY.md", exc_info=True)

    _clear_summary_caches()
    if applied_changes:
        try:
            from ..harness import context as ctxeng

            ctxeng.invalidate_all()
        except Exception:  # noqa: BLE001
            log.debug("Failed invalidating harness context after profile_summary update", exc_info=True)

    fresh_summary = await get_profile_summary(refresh=False, lang=lang_norm)

    if applied_changes:
        joined = "; ".join(c["summary"] for c in applied_changes) if lang_norm == "en" else "；".join(c["summary"] for c in applied_changes)
        if lang_norm == "en":
            reply = f"Updated your learning profile ({len(applied_changes)} change(s)): {joined}."
        else:
            reply = f"已为你同步更新学习画像：{joined}。"
        if extra_notices:
            reply = f"{reply} {' '.join(extra_notices)}"
    elif extra_notices:
        reply = " ".join(extra_notices)
    else:
        reply = (
            "No profile changes were needed for that message."
            if lang_norm == "en"
            else "这条消息暂未触发需要落库的画像改动，你可以说得更具体一点，例如“以后推导别跳步”或“改考数学二”。"
        )

    return {
        "ok": True,
        "reply": _strip_corner_quotes(reply),
        "applied_changes": applied_changes,
        "summary": fresh_summary,
    }
