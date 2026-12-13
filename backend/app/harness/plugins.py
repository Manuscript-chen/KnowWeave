"""插件系统（Plugin Runtime）：内置插件与自定义插件的安装、启停、配置、命令与工具注入。

每个插件可声明：
- tools: 插件提供的工具列表（内置 handler 或声明式 sympy / http / template 工具）
- commands: 斜杠命令 [{command, template, description}]
- skills: 技能规则 [{name, trigger, instructions}]
- settings_schema: 可配置项 [{key, label, type, default}]
"""
from __future__ import annotations

import json
from typing import Any

from .. import config, db

BUILTIN_PLUGINS: list[dict[str, Any]] = [
    {
        "id": "knowledge-logic-dag",
        "name": "知识逻辑链画布",
        "version": "1.1.0",
        "author": "KnowWeave Core",
        "symbol": "⑂",
        "description": "随每轮对话自动梳理关键命题与推导连线，支持断线裁剪上下文、划词支线追问及一键跳回原对话。",
        "enabled": 1,
        "manifest": {
            "ui_mount": "chat_logic_dag",
            "commands": [
                {
                    "command": "/逻辑链",
                    "template": "请调用 extract_logic_dag 工具梳理当前对话与主题 {input} 的知识逻辑链（前置基石 -> 核心定义 -> 关键推导 -> 边界检验），并给出可继续深挖的支线。",
                }
            ],
            "tools": [
                {
                    "name": "extract_logic_dag",
                    "description": "提炼当前会话或指定主题的知识逻辑有向图（节点与因果推导连线），帮助学习者看清知识脉络。",
                    "category": "plugin:knowledge-logic-dag",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "topic": {"type": "string", "description": "聚焦的知识主题，留空则梳理当前会话"},
                        },
                        "required": [],
                    },
                    "builtin_handler": "extract_logic_dag",
                }
            ],
            "settings_schema": [
                {"key": "wires_control_context", "label": "连线决定模型上下文（断开连线即从下一问上下文排除）", "type": "boolean", "default": True},
                {"key": "semantic_zoom", "label": "启用三级语义缩放（完整知识卡 / 核心结论牌 / 节点简标）", "type": "boolean", "default": True},
                {"key": "show_minimap", "label": "显示画布缩略导航图", "type": "boolean", "default": True},
                {"key": "selection_clip", "label": "选中对话文字时显示摘入逻辑链追问浮条", "type": "boolean", "default": True},
            ],
        },
        "config": {
            "wires_control_context": True,
            "semantic_zoom": True,
            "show_minimap": True,
            "selection_clip": True,
        },
    },
    {
        "id": "obsidian-bridge",
        "name": "Obsidian 双向桥接",
        "version": "1.2.0",
        "author": "KnowWeave Core",
        "symbol": "⊞",
        "description": "整理笔记库结构，发现孤立笔记与未链接提及，一键生成学科目录索引页。",
        "enabled": 1,
        "manifest": {
            "commands": [
                {"command": "/目录索引", "template": "请调用 generate_moc 工具为「{input}」生成一份结构化目录索引笔记，并列出关键双链。"}
            ],
            "tools": [
                {
                    "name": "generate_moc",
                    "description": "扫描笔记库指定文件夹或主题，生成结构化学科目录索引页。",
                    "category": "plugin:obsidian-bridge",
                    "parameters": {
                        "type": "object",
                        "properties": {"folder": {"type": "string", "description": "文件夹或主题关键词，留空表示全库"}},
                        "required": [],
                    },
                    "builtin_handler": "generate_moc",
                }
            ],
            "settings_schema": [
                {"key": "include_unlinked", "label": "包含未链接提及", "type": "boolean", "default": True},
                {"key": "moc_folder", "label": "默认索引目录", "type": "string", "default": "_index"},
            ],
        },
        "config": {"include_unlinked": True, "moc_folder": "_index"},
    },
    {
        "id": "euler-math-lab",
        "name": "欧拉符号工坊",
        "version": "1.1.0",
        "author": "KnowWeave Core",
        "symbol": "∮",
        "description": "提供泰勒级数展开、符号求导积分与 LaTeX 标准排版的专用工具与命令。",
        "enabled": 1,
        "manifest": {
            "commands": [
                {"command": "/级数", "template": "请调用 symbolic_series 工具计算「{input}」的泰勒级数展开，并用几何直觉解释前几项。"}
            ],
            "tools": [
                {
                    "name": "symbolic_series",
                    "description": "使用 SymPy 对函数表达式做泰勒级数展开并输出标准 LaTeX。",
                    "category": "plugin:euler-math-lab",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "expression": {"type": "string", "description": "关于 x 的函数，如 sin(x) 或 exp(x)*cos(x)"},
                            "point": {"type": "number", "description": "展开中心，默认 0"},
                            "order": {"type": "integer", "description": "阶数，默认 6"},
                        },
                        "required": ["expression"],
                    },
                    "builtin_handler": "symbolic_series",
                }
            ],
            "skills": [
                {
                    "name": "欧拉符号规范",
                    "trigger": "级数|泰勒|洛朗|留数|欧拉",
                    "instructions": "展示级数展开时写出通项公式与收敛域，并用 $$...$$ 排版。",
                }
            ],
            "settings_schema": [
                {"key": "default_order", "label": "默认展开阶数", "type": "number", "default": 6},
            ],
        },
        "config": {"default_order": 6},
    },
    {
        "id": "cross-domain-prism",
        "name": "跨学科同构棱镜",
        "version": "1.0.0",
        "author": "KnowWeave Core",
        "symbol": "⊗",
        "description": "在知识脉络中发现跨学科同构关系，例如热力学熵与信息熵、负反馈电路与 PID 控制。",
        "enabled": 1,
        "manifest": {
            "commands": [
                {"command": "/同构", "template": "请调用 find_isomorphism 工具查找「{input}」在其他学科中的同构概念，并用结构对照表讲解。"}
            ],
            "tools": [
                {
                    "name": "find_isomorphism",
                    "description": "在知识网中查找与指定概念跨学科同构或共享底层思想的概念。",
                    "category": "plugin:cross-domain-prism",
                    "parameters": {
                        "type": "object",
                        "properties": {"concept": {"type": "string", "description": "概念名称"}},
                        "required": ["concept"],
                    },
                    "builtin_handler": "find_isomorphism",
                }
            ],
            "settings_schema": [
                {"key": "max_bridges", "label": "最大跨学科桥数", "type": "number", "default": 4},
            ],
        },
        "config": {"max_bridges": 4},
    },
    {
        "id": "anki-fsrs-export",
        "name": "FSRS 闪卡导出器",
        "version": "1.0.0",
        "author": "KnowWeave Core",
        "symbol": "⧖",
        "description": "将复习卡片或错题导出为标准表格文本或 Markdown 问答卡，便于多工具复用。",
        "enabled": 1,
        "manifest": {
            "commands": [
                {"command": "/闪卡", "template": "请调用 export_flashcards 工具汇总当前到期复习卡片，并补充 2 张针对「{input}」的高质量记忆卡。"}
            ],
            "tools": [
                {
                    "name": "export_flashcards",
                    "description": "读取当前 FSRS 复习卡片并格式化为 Anki TSV 预览。",
                    "category": "plugin:anki-fsrs-export",
                    "parameters": {
                        "type": "object",
                        "properties": {"limit": {"type": "integer", "description": "导出条数，默认 10"}},
                        "required": [],
                    },
                    "builtin_handler": "export_flashcards",
                }
            ],
            "settings_schema": [
                {"key": "separator", "label": "字段分隔符", "type": "string", "default": "\\t"},
            ],
        },
        "config": {"separator": "\\t"},
    },
    {
        "id": "feynman-mirror",
        "name": "费曼反演镜",
        "version": "1.0.0",
        "author": "KnowWeave Core",
        "symbol": "⇄",
        "description": "从正面直觉、反面反例与边界退化三个角度追问检验概念是否真正掌握。",
        "enabled": 1,
        "manifest": {
            "commands": [
                {"command": "/反演", "template": "对「{input}」执行三步反演检验：1) 一句话正命题直觉；2) 去掉一个关键条件后的反例；3) 参数趋于 0 或 ∞ 时的退化情形。"}
            ],
            "skills": [
                {
                    "name": "反演追问法",
                    "trigger": "反例|退化|边界条件|反演",
                    "instructions": "通过构造边界反例与极限退化情形（令参数→0 或 ∞）帮助学生看清定理成立的真正边界。",
                }
            ],
            "settings_schema": [],
        },
        "config": {},
    },
    {
        "id": "strict-axiom-guard",
        "name": "公理溯源守卫",
        "version": "1.0.0",
        "author": "KnowWeave Core",
        "symbol": "⊢",
        "description": "严格区分资料有据结论与通用推演，适合考前冲刺与严谨文献研读。",
        "enabled": 0,
        "manifest": {
            "skills": [
                {
                    "name": "公理级溯源",
                    "trigger": ".*",
                    "instructions": "对每一个关键定理或事实结论注明依据来源 [n]；若来自通用数学推导而非用户资料，请标注（公理推演）。",
                }
            ],
            "settings_schema": [],
        },
        "config": {},
    },
]


def seed_plugins() -> None:
    t = db.now()
    for p in BUILTIN_PLUGINS:
        if not db.q1("SELECT id FROM plugins WHERE id=?", (p["id"],)):
            db.insert("plugins", {
                "id": p["id"], "name": p["name"], "version": p["version"], "author": p["author"],
                "symbol": p["symbol"], "description": p["description"],
                "manifest": config.dumps(p["manifest"]), "config": config.dumps(p["config"]),
                "enabled": p["enabled"], "builtin": 1, "created": t,
            })


def _decode(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    row["manifest"] = config.loads(row.get("manifest"), {})
    row["config"] = config.loads(row.get("config"), {})
    return row


def list_plugins(enabled_only: bool = False) -> list[dict[str, Any]]:
    seed_plugins()
    sql = "SELECT * FROM plugins" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY builtin DESC, created"
    return [_decode(r) for r in db.q(sql)]


def get_plugin(pid: str) -> dict[str, Any] | None:
    seed_plugins()
    return _decode(db.q1("SELECT * FROM plugins WHERE id=?", (pid,)))


def save_plugin(data: dict[str, Any], pid: str | None = None) -> dict[str, Any]:
    seed_plugins()
    pid = pid or data.get("id") or f"plugin-{db.new_id()[:8]}"
    existing = get_plugin(pid)
    fields: dict[str, Any] = {}
    for k in ("name", "version", "author", "symbol", "description", "enabled"):
        if k in data and data[k] is not None:
            fields[k] = data[k]
    if "manifest" in data and data["manifest"] is not None:
        fields["manifest"] = config.dumps(data["manifest"]) if isinstance(data["manifest"], dict) else str(data["manifest"])
    if "config" in data and data["config"] is not None:
        fields["config"] = config.dumps(data["config"]) if isinstance(data["config"], dict) else str(data["config"])
    if existing:
        db.update("plugins", "id", pid, fields)
    else:
        db.insert("plugins", {
            "id": pid,
            "name": fields.get("name") or "未命名插件",
            "version": fields.get("version") or "0.1.0",
            "author": fields.get("author") or "User",
            "symbol": fields.get("symbol") or "⊕",
            "description": fields.get("description") or "",
            "manifest": fields.get("manifest") or config.dumps({"commands": [], "tools": [], "skills": []}),
            "config": fields.get("config") or "{}",
            "enabled": int(fields.get("enabled", 1)),
            "builtin": 0,
            "created": db.now(),
        })
    return get_plugin(pid)


def toggle_plugin(pid: str, enabled: bool) -> dict[str, Any]:
    p = get_plugin(pid)
    if not p:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_HARNESS_PLUGIN_NOT_FOUND", params={"pid": pid})
    db.update("plugins", "id", pid, {"enabled": 1 if enabled else 0})
    return get_plugin(pid)


def delete_plugin(pid: str) -> None:
    p = get_plugin(pid)
    if not p:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_HARNESS_PLUGIN_NOT_FOUND", params={"pid": pid})
    if p.get("builtin"):
        from ..errors import DomainValueError
        raise DomainValueError("ERR_HARNESS_BUILTIN_PLUGIN_PROTECTED", params={"pid": pid})
    db.exec("DELETE FROM plugins WHERE id=?", (pid,))


def validate_plugin_manifest(data: dict[str, Any]) -> dict[str, Any]:
    """对插件清单或轻量小工具规则执行诚实的静态校验（明确声明未实装独立运行时沙箱）。"""
    import re

    payload = data if isinstance(data, dict) else {}
    issues: list[str] = []
    rule_text = str(payload.get("rule_text") or "").strip()
    manifest = payload.get("manifest") if isinstance(payload.get("manifest"), dict) else {}
    secret_re = re.compile(r"(?:api[_-]?key|password|secret|access[_-]?token|private[_-]?key|\btoken\b)", re.I)
    url_re = re.compile(r"https?://", re.I)

    if rule_text:
        if len(rule_text) < 4:
            issues.append("规则内容过短，请写明具体触发场景与输出要求。")
        if len(rule_text) > 600:
            issues.append(f"规则内容超过 600 字上限（当前 {len(rule_text)} 字）。")
        if secret_re.search(rule_text):
            issues.append("规则文本包含敏感凭据关键词（api_key/token/secret/password），请移除。")
        if url_re.search(rule_text):
            issues.append("轻量规则不得内嵌外部 http/https 链接，请移除外链。")

    if manifest:
        for k in ("api_key", "secret", "token", "password"):
            if k in manifest or k in payload:
                issues.append(f"清单不得携带敏感字段：{k}。")
        for t in (manifest.get("tools") or []):
            if not isinstance(t, dict):
                issues.append("tools 清单项必须为对象。")
                continue
            if not t.get("builtin_handler"):
                kind = str(t.get("kind") or "template").strip().lower()
                if kind not in ("sympy", "http", "template"):
                    issues.append(f"工具 {t.get('name') or '?'} 的类型不受支持：{kind}。")
        for sk in (manifest.get("skills") or []):
            if isinstance(sk, dict):
                instr = str(sk.get("instructions") or "")
                if secret_re.search(instr):
                    issues.append(f"技能 {sk.get('name') or '?'} 包含敏感凭据关键词。")

    if not rule_text and not manifest:
        issues.append("请提供待校验的规则文本（rule_text）或插件清单（manifest）。")

    ok = len(issues) == 0
    return {
        "ok": ok,
        "sandbox_available": False,
        "check_mode": "static_lint_only",
        "issues": issues,
        "notice": (
            "仅执行规则与清单静态校验（独立运行时沙箱尚未实装）；静态检查未发现外链或敏感词，请确认权限说明后再启用。"
            if ok
            else "静态校验未通过（独立运行时沙箱尚未实装），请先修正以下问题。"
        ),
    }


# ------------------------------------------------------------------- 插件贡献的命令 / 技能 / 工具执行
def active_plugin_commands() -> list[dict[str, Any]]:
    cmds: list[dict[str, Any]] = []
    for p in list_plugins(enabled_only=True):
        for c in (p["manifest"].get("commands") or []):
            if c.get("command"):
                cmds.append({"id": f"plugin:{p['id']}:{c['command']}", "plugin": p["id"], "plugin_name": p["name"],
                             "symbol": p["symbol"], "command": c["command"], "template": c.get("template", "{input}")})
    return cmds


def active_plugin_skills() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in list_plugins(enabled_only=True):
        for i, s in enumerate(p["manifest"].get("skills") or []):
            out.append({
                "id": f"plugin:{p['id']}:{i}",
                "name": f"{p['symbol']} {s.get('name', p['name'])}",
                "description": p["description"],
                "instructions": s.get("instructions", ""),
                "tools": s.get("tools", []),
                "trigger": s.get("trigger", ""),
                "source": f"plugin:{p['id']}",
            })
    return out


def active_plugin_tools() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in list_plugins(enabled_only=True):
        for t in (p["manifest"].get("tools") or []):
            if t.get("name"):
                out.append({**t, "plugin_id": p["id"], "plugin_config": p.get("config") or {}})
    return out


async def run_plugin_tool(tool_def: dict[str, Any], args: dict[str, Any], ctx) -> str:
    bh = tool_def.get("builtin_handler")
    cfg = tool_def.get("plugin_config") or {}
    if bh == "extract_logic_dag":
        topic = (args.get("topic") or "").strip()
        sid = getattr(ctx, "session_id", None)
        if sid:
            from ..api.chat import get_session_logic_chain
            dag = get_session_logic_chain(sid)
            nodes = dag.get("nodes") or []
            edges = [e for e in (dag.get("edges") or []) if e.get("active", True)]
            lines = [f"# 知识逻辑链 · {topic or dag.get('topic') or '当前会话'}", ""]
            for nd in nodes[:12]:
                lines.append(f"- [{nd.get('relation') or nd.get('stage')}] {nd.get('title')}：{nd.get('summary') or ''}")
            if edges:
                id2t = {n["id"]: n["title"] for n in nodes}
                lines.append("\n上下文连线路径：")
                for ed in edges[:12]:
                    lines.append(f"- {id2t.get(ed['from'], ed['from'])} → {id2t.get(ed['to'], ed['to'])} ({ed.get('label') or '推导'})")
            return "\n".join(lines)
        return f"已就绪：请在右侧知识逻辑链画布中查看 {topic or '当前主题'} 的有向知识节点与上下文连线。"

    if bh == "generate_moc":
        from ..vault import store
        folder = (args.get("folder") or "").strip()
        notes = store.list_notes(folder or None)
        if not notes:
            return "当前没有匹配的笔记可生成目录索引。"
        by_folder: dict[str, list[dict]] = {}
        for n in notes:
            parts = n["path"].split("/")
            grp = parts[0] if len(parts) > 1 else "根目录"
            by_folder.setdefault(grp, []).append(n)
        lines = [f"# ⊞ 笔记目录索引{(' · ' + folder) if folder else ''}", ""]
        for grp, items in sorted(by_folder.items()):
            lines.append(f"## {grp} ({len(items)})")
            for it in items[:25]:
                st = it.get("status") or "note"
                lines.append(f"- [[{it['title']}]] · `{st}`")
            lines.append("")
        return "\n".join(lines)

    if bh == "symbolic_series":
        import sympy as sp
        from sympy.parsing.sympy_parser import parse_expr, standard_transformations, implicit_multiplication_application
        x = sp.Symbol("x")
        expr = parse_expr(args["expression"], transformations=standard_transformations + (implicit_multiplication_application,),
                          local_dict={"x": x, "pi": sp.pi, "e": sp.E, "E": sp.E})
        pt = float(args.get("point", 0) or 0)
        order = int(args.get("order") or cfg.get("default_order") or 6)
        ser = sp.series(expr, x, pt if pt != int(pt) else int(pt), order).removeO()
        return f"$$ {sp.latex(expr)} \\approx {sp.latex(ser)} + O\\left((x - {pt:g})^{{{order}}}\\right) $$"

    if bh == "find_isomorphism":
        from ..graph import graph
        c = graph.find_concept(args["concept"])
        insights = graph.insights(limit=int(cfg.get("max_bridges") or 5))
        lines = []
        if c:
            nb = graph.neighbors(c["id"], hops=2)
            cross = [x for x in nb if x["concept"].get("subject") != c.get("subject") or x["link"]["type"] in ("cross", "idea", "similar")]
            for x in cross[:6]:
                lines.append(f"- {c['name']} ↔ {x['concept']['name']}（{x['concept'].get('subject') or '思想'}，关系：{x['link']['type']}）{x['link'].get('reason') or ''}")
        for ins in insights[:4]:
            lines.append(f"- 跨域候选：{ins['a']} ↔ {ins['b']}（{ins['reason']}）")
        return "\n".join(lines) if lines else f"暂未在知识网中发现与「{args['concept']}」直接相连的跨学科同构节点。"

    if bh == "export_flashcards":
        from ..learn import fsrs
        limit = int(args.get("limit") or 10)
        cards = fsrs.due_cards(limit=limit) or db.q("SELECT * FROM review_cards LIMIT ?", (limit,))
        if not cards:
            return "当前暂无复习卡片。"
        lines = ["# ⧖ Anki TSV 预览（正面 \\t 背面）"]
        for c in cards:
            f = (c.get("front") or "").replace("\n", " ")
            b = (c.get("back") or "").replace("\n", " ")
            lines.append(f"{f}\t{b}")
        return "\n".join(lines)

    # 用户自定义插件声明的工具：委托给声明式执行器
    from .tools import run_declarative_tool
    return await run_declarative_tool(tool_def, args, ctx)
