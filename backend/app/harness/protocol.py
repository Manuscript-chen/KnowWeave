"""Tool / Skill 书写协议与对照实验模块（方案 A / B / C / 推荐混合 B+C）。

设计借鉴（仅吸收架构思路，全部自研实现）：
- Agent Skills 渐进披露（Discovery 仅暴露 name+description → 命中后再按需加载完整 instructions）
- 按需技能激活与前端轻量「已激活技能」胶囊
- Function Calling 精简工具面（<12 核心工具）、明确 When/When-Not 描述与严格 JSON Schema（additionalProperties=false + required + enum）
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .. import config, db
from ..providers.base import ToolSpec

SKILL_MAX_CHARS = 2400  # 程序性记忆技能指令硬上限（对标 Hermes 防止技能膨胀）
SKILL_STALE_DAYS = 14
SKILL_ARCHIVE_DAYS = 30

PROTOCOL_MODES: dict[str, dict[str, str]] = {
    "hybrid_bc": {
        "id": "hybrid_bc",
        "label": "默认推荐（按需加载技能 + 严格参数工具）",
        "short": "默认推荐 B+C",
        "desc": "先只暴露精简技能目录，命中后再按需读取细则；常用工具收束为 10 项并严格校验参数，冷门工具用时再解锁。",
    },
    "baseline_a": {
        "id": "baseline_a",
        "label": "方案 A：基线对照（全量工具 + 关键词注入）",
        "short": "方案 A 基线",
        "desc": "直接暴露全量工具，并用关键词正则把命中的技能整段写进系统提示。",
    },
    "progressive_b": {
        "id": "progressive_b",
        "label": "方案 B：按需技能目录（渐进披露）",
        "short": "方案 B 渐进",
        "desc": "仅暴露技能名称与适用场景，命中后再加载全文；常用工具保持在 10 项，冷门工具延迟解锁。",
    },
    "strict_schema_c": {
        "id": "strict_schema_c",
        "label": "方案 C：严格参数工具优先",
        "short": "方案 C 严格",
        "desc": "系统提示只留简短路由规则，不预塞技能正文；核心动作全部收束为严格参数工具。",
    },
}

DEFAULT_PROTOCOL = "hybrid_bc"

# 每个内置技能的精炼目录描述（Discovery 阶段明确何时用 + 何时勿用负边界；Skill 管怎么教，Tool 管动作）
SKILL_DISCOVERY_HINTS: dict[str, str] = {
    "socratic": "要求先别给答案/提问引导时用；自由对话直接要结论时勿调",
    "quiz_check": "出变式题、按笔记出题或核对错题时用；纯初学概念未要出题勿调",
    "summary_outline": "列本轮逻辑链薄弱点、总结沉淀或写笔记提纲时用；日常单问勿调",
    "math": "多步公式推导、定理证明或需验算时用；非数学闲聊/极简口算勿调",
    "visual": "画图、分步白板、装置与电路及空间原理剖面、时间轴、函数图或复述对照图时主动调用；纯闲聊勿调",
    "code": "写、改、排错源码或跑代码仿真验证时用；纯概念文字笔记整理勿调",
    "exam": "明确要求按考研或竞赛真题与阅卷考点剖析时用；兴趣通识或低学段入门勿调",
    "research": "严格对照参考库、教材或笔记标 [n] 溯源，或核查笔记冲突时用；纯闲聊勿调",
    "vault_curator": "体检、整理笔记库、修复断链、自动补双链、清理噪点标签与空目录或重复副本并同步知识网时主动调用；普通学习答疑勿调",
}

COLD_TOOL_CATALOG: dict[str, str] = {
    "audit_vault": "只读体检本地笔记库：扫描目录树、可自动纠偏断链、高频未链接概念、噪点标签、缺学科笔记、空/套娃目录、重复副本与知识网健康度",
    "curate_vault": "原子批量治理笔记库：一键修断链、自动补双链、清噪点标签、补学科、枢纽入图、删空目录、拆套娃目录、重复副本移回收站、散乱笔记归位并同步知识网",
    "manage_vault_folders": "管理笔记库多级文件夹：查看目录树(list)、建目录(create)、改名/迁移目录并更新双链(rename)、批量移动笔记(move_notes)、删空目录(delete_empty)",
    "create_note": "在笔记库中新建一篇 Markdown 笔记",
    "update_note": "更新/覆盖指定路径的 Markdown 笔记",
    "append_note": "在指定笔记末尾追加内容",
    "get_concept": "查询知识网中的概念摘要、掌握度与关联节点",
    "verify_math": "SymPy 逐步验证数学推导与恒等式",
    "web_search": "多源联网搜索实时网页（免费默认可用，支持自建 SearXNG / Tavily 与域名筛选）",
    "web_fetch": "按 URL 抓取并提纯指定网页正文（支持按问题定向提炼与 15 分钟缓存）",
    "generate_moc": "扫描笔记库生成学科目录索引",
    "symbolic_series": "泰勒级数展开与通项推导",
    "find_isomorphism": "跨学科同构概念查找",
    "export_flashcards": "导出间隔复习闪卡表格",
    "delegate_subsession": "委派独立专家子会话处理复杂子任务",
    "expand_neighbors": "展开知识网概念多跳邻居",
    "learning_path": "规划从已学概念到目标概念的前置路径",
    "get_wrong_questions": "查询某概念关联的历史错题",
    "add_to_parking": "将超出当前主线的拓展概念放入暂缓待学清单",
    "resolve_parking": "将本轮已讲透或解决的暂缓待学（停车场/稍后查）条目标记完成并从首页抽屉销账",
    "adjust_today_plan": "仅在用户明确要求调整今日学习计划时调用：置顶某主题、顺延某任务、插入前置补漏、调整今日时长预算或暂存稍后查（绝不改动长期目标）",
    "update_learning_goal": "仅在学习者明确变更长期备考目标、改考科目/考纲、调整目标日期或长期每日学习时长时调用：同步更新长期目标、刷新今日计划并令冲突的旧考纲记忆失效",
    "adapt_teaching_habit": "当学习者明确表达对某学科的讲解偏好或互动中出现稳定接收习惯时，按学科记录或微调未锁定的讲解习惯（绝不修改用户锁定的规则，遵循自动微调开关）",
    "list_user_files": "列出代码练习区与上传附件列表",
    "read_user_file": "读取代码练习区或会话上传文件",
    "write_practice_file": "创建或修改练习工作区代码文件",
    "list_project_files": "列出当前已关联本地项目的目录与源码文件",
    "search_project": "在已关联本地项目中按关键词/正则全文检索代码",
    "read_project_file": "按行号分段读取已关联本地项目的源码文件",
    "edit_project_file": "精准局部修改或新建已关联本地项目文件（自动保存可撤回快照）",
    "run_project_check": "在已关联本地项目根目录运行编译或测试验证命令",
    "search_store_packs": "检索资料广场中可下载的开放题库、经典题型、竞赛题与开放讲义目录",
    "read_tool_output": "按消息定位符 (msg_id/call_id) 回读本会话早期被修剪的工具完整原始输出",
    "search_past_sessions": "跨历史会话 FTS5 全文检索过往对话原文（回忆过去讨论过的推导、反例或结论）",
    "manage_skill": "程序性记忆：自主查看、创建、原地修订、归档或恢复可复用解题/教学技能（保留原编号与既有工具配置，含 14/30 天老化治理）",
}


def normalize_protocol(raw: str | None) -> str:
    v = str(raw or "").strip().lower()
    return v if v in PROTOCOL_MODES else DEFAULT_PROTOCOL


def _parse_local_skill_md(path) -> dict[str, Any] | None:
    """支持 Agent Skills 开放格式（skills/<id>/SKILL.md）：发现阶段仅读 frontmatter，激活后再读正文。"""
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None
    meta: dict[str, str] = {}
    body = raw.strip()
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip().strip('"').strip("'")
            body = parts[2].strip()
    sid = meta.get("id") or meta.get("name") or path.parent.name
    if not sid:
        return None
    return {
        "id": sid,
        "name": meta.get("title") or meta.get("name") or sid,
        "description": meta.get("description") or "",
        "instructions": body,
        "tools": [x.strip() for x in (meta.get("tools") or "").split(",") if x.strip()],
        "trigger": meta.get("trigger") or "",
        "source": "skill_md",
    }


def list_all_enabled_skills() -> list[dict[str, Any]]:
    rows = db.q(
        "SELECT * FROM skills WHERE enabled=1 AND COALESCE(status, 'active') != 'archived' "
        "ORDER BY builtin DESC, created"
    )
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for r in rows:
        sid = r["id"]
        seen_ids.add(sid)
        out.append({
            "id": sid,
            "name": r.get("name") or sid,
            "description": SKILL_DISCOVERY_HINTS.get(sid) or r.get("description") or "",
            "instructions": r.get("instructions") or "",
            "tools": config.loads(r.get("tools"), []),
            "trigger": r.get("trigger") or "",
            "status": r.get("status") or "active",
            "origin": r.get("origin") or ("builtin" if r.get("builtin") else "user"),
            "use_count": int(r.get("use_count") or 0),
            "last_used": r.get("last_used"),
            "source": "skill",
        })
    try:
        sdir = config.skills_dir()
        if sdir.exists():
            for md_file in sorted(sdir.glob("*/SKILL.md")):
                parsed = _parse_local_skill_md(md_file)
                if parsed and parsed["id"] not in seen_ids:
                    seen_ids.add(parsed["id"])
                    out.append(parsed)
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import plugins
        for ps in plugins.active_plugin_skills():
            if ps["id"] not in seen_ids:
                seen_ids.add(ps["id"])
                out.append({
                    "id": ps["id"],
                    "name": ps["name"],
                    "description": ps.get("description") or "",
                    "instructions": ps.get("instructions") or "",
                    "tools": ps.get("tools") or [],
                    "trigger": ps.get("trigger") or "",
                    "source": ps.get("source") or "plugin",
                })
    except Exception:  # noqa: BLE001
        pass
    return out


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def touch_skill(skill_id: str) -> None:
    """记录技能使用时间与频次；若技能处于 stale 陈旧状态则自动激活为 active。"""
    sid = (skill_id or "").strip()
    if not sid:
        return
    try:
        row = db.q1("SELECT id, status FROM skills WHERE id=?", (sid,))
        if not row:
            return
        now = db.now()
        next_status = "active" if (row.get("status") or "active") == "stale" else (row.get("status") or "active")
        db.exec(
            "UPDATE skills SET last_used=?, use_count=COALESCE(use_count, 0) + 1, status=? WHERE id=?",
            (now, next_status, sid),
        )
    except Exception:  # noqa: BLE001
        pass


def curate_stale_skills(
    stale_days: int = SKILL_STALE_DAYS,
    archive_days: int = SKILL_ARCHIVE_DAYS,
    *,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """程序性记忆老化治理（对标 Hermes 14/30 天生命周期）：非内置技能 14 天未用标 stale，30 天未用自动归档。"""
    now_dt = _parse_iso_dt(now_iso) or config.utc_now()
    rows = db.q("SELECT id, name, created, last_used, status, enabled, builtin, origin FROM skills WHERE builtin=0")
    stale_ids: list[str] = []
    archived_ids: list[str] = []
    for r in rows:
        cur_status = str(r.get("status") or "active")
        if cur_status == "archived":
            continue
        ref_dt = _parse_iso_dt(r.get("last_used")) or _parse_iso_dt(r.get("created"))
        if ref_dt is None:
            continue
        age_days = (now_dt - ref_dt).total_seconds() / 86400.0
        if age_days >= float(archive_days):
            db.update("skills", "id", r["id"], {"status": "archived", "enabled": 0})
            archived_ids.append(r["id"])
        elif age_days >= float(stale_days) and cur_status != "stale":
            db.update("skills", "id", r["id"], {"status": "stale"})
            stale_ids.append(r["id"])
    return {
        "checked": len(rows),
        "marked_stale": len(stale_ids),
        "archived": len(archived_ids),
        "stale_ids": stale_ids,
        "archived_ids": archived_ids,
    }


def manage_skill_action(
    action: str,
    *,
    skill_id: str = "",
    name: str = "",
    description: str = "",
    instructions: str = "",
    old_str: str = "",
    new_str: str = "",
    trigger: str = "",
    tools: list[str] | None = None,
) -> dict[str, Any]:
    """管理程序性记忆技能（get / create / patch / archive / restore / list），保护内置技能、原地更新保留工具并执行硬字数上限。"""
    act = str(action or "").strip().lower()
    if act == "list":
        rows = db.q(
            "SELECT id, name, description, instructions, tools, builtin, enabled, origin, status, use_count, last_used, created "
            "FROM skills ORDER BY builtin DESC, COALESCE(last_used, created) DESC"
        )
        items = [
            {
                "id": r["id"],
                "name": r["name"],
                "description": r.get("description") or "",
                "tools": config.loads(r.get("tools"), []) or [],
                "builtin": bool(r.get("builtin")),
                "enabled": bool(r.get("enabled")),
                "origin": r.get("origin") or ("builtin" if r.get("builtin") else "user"),
                "status": r.get("status") or "active",
                "use_count": int(r.get("use_count") or 0),
                "last_used": r.get("last_used"),
                "chars": len(r.get("instructions") or ""),
            }
            for r in rows
        ]
        return {"ok": True, "action": "list", "skills": items}

    sid = str(skill_id or "").strip().lower()
    if act == "get":
        if not sid:
            return {"ok": False, "error": "查看技能详情需要指定目标技能标识。"}
        row = db.q1("SELECT * FROM skills WHERE id=?", (sid,))
        if not row:
            return {"ok": False, "error": f"未找到指定技能：{sid}"}
        return {
            "ok": True,
            "action": "get",
            "skill": {
                "id": row["id"],
                "name": row["name"],
                "description": row.get("description") or "",
                "instructions": row.get("instructions") or "",
                "trigger": row.get("trigger") or "",
                "tools": config.loads(row.get("tools"), []) or [],
                "builtin": bool(row.get("builtin")),
                "enabled": bool(row.get("enabled")),
                "origin": row.get("origin") or ("builtin" if row.get("builtin") else "user"),
                "status": row.get("status") or "active",
                "use_count": int(row.get("use_count") or 0),
                "last_used": row.get("last_used"),
                "chars": len(row.get("instructions") or ""),
                "limit": SKILL_MAX_CHARS,
            },
        }

    if act == "create":
        if not sid or not re.match(r"^[a-z0-9][a-z0-9_-]{1,39}$", sid):
            return {"ok": False, "error": "技能标识需为 2-40 位小写字母、数字、下划线或短横线。"}
        existing = db.q1("SELECT id, name, builtin, status FROM skills WHERE id=?", (sid,))
        if existing:
            ex_name = str(existing.get("name") or sid)
            if existing.get("builtin"):
                return {"ok": False, "error": f"系统内置技能“{ex_name}”不可覆写，请另起一个新的标识。"}
            if str(existing.get("status") or "") == "archived":
                return {"ok": False, "error": f"技能“{ex_name}”已归档，如需沿用请直接恢复并原地修订，无需另建副本。"}
            return {"ok": False, "error": f"技能“{ex_name}”已存在，请直接原地修订现有内容，无需新建副本或改名。"}
        body = str(instructions or "").strip()
        if not body:
            return {"ok": False, "error": "技能执行步骤不能为空。"}
        if len(body) > SKILL_MAX_CHARS:
            return {
                "ok": False,
                "error": f"技能指令长度 {len(body)}/{SKILL_MAX_CHARS} 字超出上限（超 {len(body) - SKILL_MAX_CHARS} 字），请精炼为可复用步骤后再保存。",
            }
        now = db.now()
        clean_tools = [str(x).strip() for x in (tools or []) if str(x).strip()]
        clean_name = (str(name or sid).strip())[:60]
        db.insert("skills", {
            "id": sid,
            "name": clean_name,
            "description": str(description or "").strip()[:160],
            "instructions": body,
            "tools": config.dumps(clean_tools),
            "trigger": str(trigger or "").strip()[:200],
            "enabled": 1,
            "builtin": 0,
            "created": now,
            "last_used": now,
            "use_count": 1,
            "status": "active",
            "origin": "agent",
        })
        return {
            "ok": True,
            "action": "create",
            "skill_id": sid,
            "name": clean_name,
            "tools": clean_tools,
            "chars": len(body),
            "limit": SKILL_MAX_CHARS,
        }

    if not sid:
        return {"ok": False, "error": "该操作需要指定目标技能标识。"}
    row = db.q1("SELECT * FROM skills WHERE id=?", (sid,))
    if not row:
        return {"ok": False, "error": f"未找到指定技能：{sid}"}
    row_name = str(row.get("name") or sid)
    if row.get("builtin"):
        return {"ok": False, "error": f"系统内置技能“{row_name}”受保护，不可修改或归档。"}

    if act == "patch":
        cur_instr = str(row.get("instructions") or "")
        upd: dict[str, Any] = {"last_used": db.now(), "status": "active", "enabled": 1}
        if old_str:
            if old_str not in cur_instr:
                return {
                    "ok": False,
                    "error": f"未在技能“{row_name}”现有正文中匹配到待替换片段，请先查看该技能全文后再原地修订。",
                }
            next_instr = cur_instr.replace(old_str, new_str, 1)
        elif instructions:
            next_instr = str(instructions).strip()
        else:
            next_instr = cur_instr
        if len(next_instr) > SKILL_MAX_CHARS:
            return {
                "ok": False,
                "error": f"修订后技能正文将达到 {len(next_instr)}/{SKILL_MAX_CHARS} 字（超 {len(next_instr) - SKILL_MAX_CHARS} 字），请先合并精简旧步骤。",
            }
        if next_instr != cur_instr:
            upd["instructions"] = next_instr
        if description:
            upd["description"] = str(description).strip()[:160]
        if trigger:
            upd["trigger"] = str(trigger).strip()[:200]
        if name:
            upd["name"] = str(name).strip()[:60]
        # 仅在显式传入 tools 时更新工具列表；未传时原样保留既有 tools 绝不清空
        if tools is not None:
            clean_tools = [str(x).strip() for x in tools if str(x).strip()]
            upd["tools"] = config.dumps(clean_tools)
            final_tools = clean_tools
        else:
            final_tools = config.loads(row.get("tools"), []) or []
        db.update("skills", "id", sid, upd)
        return {
            "ok": True,
            "action": "patch",
            "skill_id": sid,
            "name": upd.get("name") or row_name,
            "tools": final_tools,
            "chars": len(next_instr),
            "limit": SKILL_MAX_CHARS,
        }

    if act == "archive":
        db.update("skills", "id", sid, {"status": "archived", "enabled": 0})
        return {"ok": True, "action": "archive", "skill_id": sid, "name": row_name}

    if act == "restore":
        db.update("skills", "id", sid, {"status": "active", "enabled": 1, "last_used": db.now()})
        return {"ok": True, "action": "restore", "skill_id": sid, "name": row_name}

    return {"ok": False, "error": f"不支持的操作类型：{action}（支持查看列表、查看详情、新建、原地修订、归档或恢复）。"}


def get_skill_by_id(skill_id: str) -> dict[str, Any] | None:
    target = (skill_id or "").strip()
    if not target:
        return None
    for s in list_all_enabled_skills():
        if s["id"] == target or s["name"] == target:
            return s
    return None


_SKILL_CATALOG_EN: dict[str, tuple[str, str]] = {
    "socratic": ("Socratic Guidance", "Use when asked for hints first or step-by-step questioning; avoid when direct answers are requested in chat mode."),
    "quiz_check": ("Quiz & Mistake Check", "Use to generate targeted/note-grounded variants or grade errors; avoid during pure first-time explanations."),
    "summary_outline": ("Summary & Outline", "Use when listing logic-chain weakpoints or writing note outlines (call get_logic_dag first); avoid on simple Q&A."),
    "math": ("Math Derivation & Verification", "Use for multi-step proofs/derivations requiring LaTeX and SymPy calculate verification; avoid on non-math chatter."),
    "visual": ("Interactive Stepboard", "Proactively use for diagrams, step-by-step visual walkthroughs, physical apparatus, timelines, spatial mechanisms, or contrast whiteboards; avoid on casual chatter."),
    "code": ("Code Walkthrough & Sandbox", "Use when writing, debugging, or simulating code via verify_code_snippet; avoid on pure prose note edits."),
    "exam": ("Exam Preparation", "Use when explicitly asked for exam patterns, scoring rubrics, and pitfalls; avoid on casual or early-grade intuition."),
    "research": ("Multi-Source Grounded Reading", "Use for strict textbook/note citations [n] and resolving note-vs-textbook conflicts; avoid on open brainstorming."),
    "vault_curator": ("Vault Audit, Auto-Linking & Folder Organization", "Use when auditing notes, fixing broken wikilinks, adding auto-links, cleaning noise tags/empty or wrapper folders/duplicates, organizing directories, or syncing the knowledge graph."),
    "plugin:euler-math-lab:0": ("Euler Symbolic Math", "Use for Taylor series expansion, symbolic calculus, and rigorous LaTeX formatting."),
    "plugin:feynman-mirror:0": ("Feynman Inversion Probe", "Use to probe understanding from intuition, counterexamples, and boundary degradation."),
    "plugin:strict-axiom-guard:0": ("Axiom-Level Grounding", "Use for strict premise-by-premise source verification."),
}

_SKILL_CATALOG_JA: dict[str, tuple[str, str]] = {
    "socratic": ("ソクラテス式ガイド", "ヒント優先や段階的質問を求められた時に使用。自由対話の直接回答要求では不要。"),
    "quiz_check": ("演習・誤答チェック", "類題作成・ノート出題・誤答診断に使用。初回概念説明のみでは不要。"),
    "summary_outline": ("要約と構成整理", "弱点整理やノート構成作成前に get_logic_dag で確認して使用。単発質問では不要。"),
    "math": ("数式導出と検算", "多段階の証明・導出・calculate 検算が必要な時に使用。雑談では不要。"),
    "visual": ("インタラクティブ図解", "図解・ステップ白板・物理装置・時系列・空間構造・対比図を分かりやすく示す時に積極活用（雑談のみでは不要）。"),
    "code": ("コード解説と実行検証", "実装・デバッグ・シミュレーションで verify_code_snippet を実行して解説する時に使用。"),
    "exam": ("試験対策スタイル", "過去問傾向・頻出論点・減点ポイントを明示要求された時に使用。"),
    "research": ("複数資料精読と出典調停", "参考ライブラリやノートの [n] 出典明示・矛盾確認が必要な時に使用。"),
    "vault_curator": ("ノート庫診断・自動リンク・フォルダ整理", "リンク切れ修正、自動双方向リンク補完、ノイズタグ・空/重複フォルダ整理、知識グラフ同期を行う時に使用。"),
    "plugin:euler-math-lab:0": ("オイラー記号数学", "テイラー展開・記号微積分・LaTeX 整形が必要な時に使用。"),
    "plugin:feynman-mirror:0": ("ファインマン反転質問", "直感・反例・境界条件の3視点から理解を検証する時に使用。"),
    "plugin:strict-axiom-guard:0": ("公理レベル出典検証", "厳格な前提確認と出典検証が必要な時に使用。"),
}


def build_progressive_skill_section(
    pinned_ids: list[str] | None = None,
    *,
    lang_code: str = "zh",
) -> tuple[str, list[dict[str, Any]]]:
    """方案 B / 混合 B+C：仅注入精简技能目录（name + when/when-not + 多技能协同规则）；仅用户显式置顶的技能才直接展开正文。"""
    all_skills = sorted(list_all_enabled_skills(), key=lambda x: str(x.get("id") or ""))
    pinned_set = set(pinned_ids or [])
    pinned_objs = [s for s in all_skills if s["id"] in pinned_set]

    if lang_code == "en":
        catalog_lines = [
            "## On-Demand Skill Catalog (call `load_skill` ONLY when user intent matches; multiple skills compose together in one turn without suppressing prose or citations)",
        ]
        for s in all_skills:
            en_pair = _SKILL_CATALOG_EN.get(str(s["id"]))
            if en_pair:
                catalog_lines.append(f"- `{s['id']}` ({en_pair[0]}): {en_pair[1]}")
            else:
                clean_name = str(s["name"] or "").lstrip("∮⇄✦◈◎○□△ ").strip() or str(s["name"])
                catalog_lines.append(f"- `{s['id']}` ({clean_name}): {s['description']}")
    elif lang_code == "ja":
        catalog_lines = [
            "## オンデマンド技能カタログ（意図が一致するときのみ `load_skill` を呼び出す；複数技能は本文・出典を削らず同時協調可能）",
        ]
        for s in all_skills:
            ja_pair = _SKILL_CATALOG_JA.get(str(s["id"]))
            if ja_pair:
                catalog_lines.append(f"- `{s['id']}`（{ja_pair[0]}）: {ja_pair[1]}")
            else:
                clean_name = str(s["name"] or "").lstrip("∮⇄✦◈◎○□△ ").strip() or str(s["name"])
                catalog_lines.append(f"- `{s['id']}`（{clean_name}）: {s['description']}")
    else:
        catalog_lines = [
            "## 按需技能目录（仅意图匹配时先调 `load_skill`，无关不调；多技能同时命中时协同生效，绝不互相覆盖或截断正文与 `[n]` 出处）",
        ]
        for s in all_skills:
            clean_name = str(s["name"] or "").lstrip("∮⇄✦◈◎○□△ ").strip() or str(s["name"])
            catalog_lines.append(f"- `{s['id']}`({clean_name}): {s['description']}")
    block = "\n".join(catalog_lines)

    if pinned_objs:
        hdr = "## Pinned Skill:" if lang_code == "en" else ("## 固定された技能：" if lang_code == "ja" else "## 用户已置顶技能：")
        pinned_blocks = [f"{hdr} {s['name']}\n{s['instructions']}" for s in pinned_objs]
        block = block + "\n\n" + "\n\n".join(pinned_blocks)
    return block, pinned_objs


def build_strict_routing_section() -> str:
    """方案 C：极简工具路由规范，不预塞长技能正文。"""
    return (
        "## 工具路由规则（严格 Schema 优先）\n"
        "1. 用户要求“先别给答案、用提问带学”时，直接按单步脚手架提问引导，不调检索或写入工具。\n"
        "2. 用户要求“按我的笔记出题或查资料”时，先调 `search_notes`（需全文再调 `read_note`），再基于真实内容调 `create_quiz` 或核对。\n"
        "3. 用户要求“列逻辑链薄弱点并写笔记提纲”时，先调 `get_logic_dag` 读真实节点，再调 `write_note_outline` 写入，不编造节点。\n"
        "4. 工具参数严守枚举与必填字段，不传空泛大段文本。"
    )


def _strict_schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


def _spec_load_skill(strict: bool = False) -> ToolSpec:
    desc = "按需读取技能教法全文（仅意图匹配目录时调用）。"
    prop = {"type": "string", "description": "要加载的技能 ID（取自系统提示技能目录或动态增补技能列表）"}
    params = _strict_schema({"skill_id": prop}, ["skill_id"]) if strict else {"type": "object", "properties": {"skill_id": prop}, "required": ["skill_id"]}
    return ToolSpec("load_skill", desc, params)


def _spec_search_notes(strict: bool = False) -> ToolSpec:
    desc = "检索用户个人笔记返回路径与摘录。"
    if strict:
        params = _strict_schema(
            {
                "query": {"type": "string"},
                "k": {"type": "integer", "enum": [3, 5, 8]},
            },
            ["query", "k"],
        )
    else:
        params = {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer"},
            },
            "required": ["query"],
        }
    return ToolSpec("search_notes", desc, params)


def _spec_read_note(strict: bool = False) -> ToolSpec:
    desc = "按 path 读取笔记全文（须先检索获路径）。"
    props = {"path": {"type": "string"}}
    params = _strict_schema(props, ["path"]) if strict else {"type": "object", "properties": props, "required": ["path"]}
    return ToolSpec("read_note", desc, params)


def _spec_search_kb(strict: bool = False) -> ToolSpec:
    desc = "检索参考教材/知识库片段（多库挂载时可用 kb_name 定向指定某一参考库）。"
    if strict:
        params = _strict_schema(
            {
                "query": {"type": "string"},
                "k": {"type": "integer", "enum": [3, 5]},
                "kb_name": {"type": "string"},
            },
            ["query", "k"],
        )
    else:
        params = {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer"},
                "kb_name": {"type": "string"},
            },
            "required": ["query"],
        }
    return ToolSpec("search_kb", desc, params)


def _spec_get_logic_dag(strict: bool = False) -> ToolSpec:
    desc = "读取当前会话真实逻辑链与薄弱点（列薄弱点前必调，勿编造）。"
    props = {
        "focus": {"type": "string", "enum": ["weakpoints_only", "all"]},
        "topic": {"type": "string"},
    }
    params = _strict_schema(props, ["focus"]) if strict else {"type": "object", "properties": props, "required": ["focus"]}
    return ToolSpec("get_logic_dag", desc, params)


def _spec_create_quiz(strict: bool = False) -> ToolSpec:
    desc = "生成练习/变式题并入库（按笔记出题时先 search_notes）。"
    if strict:
        params = _strict_schema(
            {
                "concept": {"type": "string"},
                "n": {"type": "integer", "enum": [1, 2, 3]},
                "style": {"type": "string", "enum": ["variant", "diagnostic", "recall"]},
            },
            ["concept", "n", "style"],
        )
    else:
        params = {
            "type": "object",
            "properties": {
                "concept": {"type": "string"},
                "n": {"type": "integer"},
                "style": {"type": "string", "enum": ["variant", "diagnostic", "recall"]},
            },
            "required": ["concept"],
        }
    return ToolSpec("create_quiz", desc, params)


def _spec_write_note_outline(strict: bool = False) -> ToolSpec:
    desc = "结构化写入笔记提纲（新建或追加）。"
    props = {
        "action": {"type": "string", "enum": ["create", "append"]},
        "title": {"type": "string"},
        "target_path": {"type": "string"},
        "sections": {"type": "array", "items": {"type": "string"}},
    }
    params = _strict_schema(props, ["action", "title", "sections"]) if strict else {"type": "object", "properties": props, "required": ["action", "title", "sections"]}
    return ToolSpec("write_note_outline", desc, params)


def _spec_calculate(strict: bool = False) -> ToolSpec:
    desc = "SymPy 精确计算、化简与等价验算。"
    props = {
        "expression": {"type": "string"},
        "mode": {"type": "string", "enum": ["simplify", "verify_equal"]},
        "compare_expression": {"type": "string"},
    }
    params = _strict_schema(props, ["expression", "mode"]) if strict else {"type": "object", "properties": props, "required": ["expression"]}
    return ToolSpec("calculate", desc, params)


def _spec_verify_code(strict: bool = False) -> ToolSpec:
    desc = "沙箱编译运行检验代码（传 code 或 file_path，支持 test_cases）。"
    langs = ["python", "cpp", "c", "sql", "javascript", "typescript", "java", "csharp", "rust", "go", "bash", "powershell"]
    props = {
        "language": {"type": "string", "enum": langs},
        "code": {"type": "string"},
        "file_path": {"type": "string"},
        "stdin": {"type": "string"},
        "test_cases": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "input": {"type": "string"},
                    "expected": {"type": "string"},
                },
            },
        },
    }
    params = _strict_schema(props, ["language"]) if strict else {"type": "object", "properties": props, "required": ["language"]}
    return ToolSpec("verify_code_snippet", desc, params)


def _spec_search_visual_example(strict: bool = False) -> ToolSpec:
    desc = (
        "仅在讲解真实实物结构（电路拓扑、硬件芯片、生物解剖、地理地貌、物理实验装置或用户明确要求配实图）时调用，"
        "检索并本机缓存权威科普事例实图，返回安全路径 /api/media/visual-cache/<id> 供输出 ```figure 卡。"
        "纯 SQL、代码语法、算法文字问答、数学推导或常规概念对比严禁调用本工具。"
    )
    props = {
        "query": {"type": "string", "description": "要配图的中文或英文核心概念与实物名称"},
        "en_query": {"type": "string", "description": "可选：英文学术检索词，有助命中高清原理图"},
        "limit": {"type": "integer", "description": "返回图片张数（1-3，默认 2）"},
    }
    params = _strict_schema(props, ["query"]) if strict else {"type": "object", "properties": props, "required": ["query"]}
    return ToolSpec("search_visual_example", desc, params)


def _spec_discover_extra_tools(strict: bool = False, extra_names: list[str] | None = None) -> ToolSpec:
    cold_names = list(dict.fromkeys([*COLD_TOOL_CATALOG.keys(), *(extra_names or [])]))
    desc = "按需查询或代理调用扩展工具（笔记库体检整理/目录治理、笔记读写、知识网、联网、工作区、停车场与子会话）；仅传 tool_name 查 Schema，附带 arguments 可直接代理执行且不改动工具列表。"
    props = {
        "tool_name": {"type": "string", "enum": cold_names},
        "arguments": {"type": "object", "additionalProperties": True},
    }
    params = _strict_schema(props, ["tool_name"]) if strict else {"type": "object", "properties": props, "required": ["tool_name"]}
    return ToolSpec("discover_extra_tools", desc, params)


def _spec_add_to_parking(strict: bool = False) -> ToolSpec:
    desc = "把超出本轮讨论范围的进阶问题放入暂存列表（以后再学）。"
    props = {
        "name": {"type": "string"},
        "reason": {"type": "string"},
    }
    params = _strict_schema(props, ["name", "reason"]) if strict else {"type": "object", "properties": props, "required": ["name"]}
    return ToolSpec("add_to_parking", desc, params)


def build_protocol_tool_specs(
    protocol_mode: str,
    *,
    mode: str = "chat",
    baseline_specs: list[ToolSpec] | None = None,
    denied_names: set[str] | None = None,
    unlocked_cold_tools: list[ToolSpec] | None = None,
) -> list[ToolSpec]:
    """根据协议方案返回当轮暴露给模型的工具列表。"""
    pm = normalize_protocol(protocol_mode)
    denied = denied_names or set()
    if pm == "baseline_a":
        new_proto_tools = {"load_skill", "get_logic_dag", "write_note_outline", "discover_extra_tools", "invoke_extra_tool"}
        return [s for s in (baseline_specs or []) if s.name not in new_proto_tools]

    if mode == "feynman":
        strict = pm in ("strict_schema_c", "hybrid_bc")
        specs = [_spec_search_notes(strict), _spec_add_to_parking(strict)]
        if pm in ("progressive_b", "hybrid_bc"):
            specs.insert(0, _spec_load_skill(strict))
        return [s for s in specs if s.name not in denied]

    core_names = {
        "load_skill", "search_notes", "read_note", "search_kb", "get_logic_dag",
        "create_quiz", "write_note_outline", "calculate", "verify_code_snippet",
        "search_visual_example", "discover_extra_tools",
    }
    extra_discoverable = [
        s.name for s in (baseline_specs or [])
        if s.name not in core_names and s.name != "invoke_extra_tool" and s.name not in denied
    ]
    if pm == "progressive_b":
        # 方案 B：11 个固定核心热工具（< 12）+ 描述驱动 + 延迟发现冷门/插件/自定义工具
        specs = [
            _spec_load_skill(False),
            _spec_search_notes(False),
            _spec_read_note(False),
            _spec_search_kb(False),
            _spec_get_logic_dag(False),
            _spec_create_quiz(False),
            _spec_write_note_outline(False),
            _spec_calculate(False),
            _spec_verify_code(False),
            _spec_search_visual_example(False),
            _spec_discover_extra_tools(False, extra_discoverable),
        ]
    elif pm == "strict_schema_c":
        # 方案 C：严格 Schema 固定核心工具（含直连事例图检索与按需扩展工具发现）
        specs = [
            _spec_search_notes(True),
            _spec_read_note(True),
            _spec_search_kb(True),
            _spec_get_logic_dag(True),
            _spec_create_quiz(True),
            _spec_write_note_outline(True),
            _spec_calculate(True),
            _spec_verify_code(True),
            _spec_search_visual_example(True),
            _spec_discover_extra_tools(True, extra_discoverable),
        ]
    else:
        # 推荐混合 B+C：11 个固定核心热工具（0 动态 enum，每轮序列化字节 100% 稳定，保 KV 缓存）
        specs = [
            _spec_load_skill(True),
            _spec_search_notes(True),
            _spec_read_note(True),
            _spec_search_kb(True),
            _spec_get_logic_dag(True),
            _spec_create_quiz(True),
            _spec_write_note_outline(True),
            _spec_calculate(True),
            _spec_verify_code(True),
            _spec_search_visual_example(True),
            _spec_discover_extra_tools(True, extra_discoverable),
        ]

    seen = {s.name for s in specs}
    for ut in unlocked_cold_tools or []:
        if ut.name not in seen and ut.name not in denied:
            seen.add(ut.name)
            specs.append(ut)
    return [s for s in specs if s.name not in denied]
