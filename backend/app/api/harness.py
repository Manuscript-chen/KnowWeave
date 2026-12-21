"""Harness 配置 API：人格、模板（笔记风格 / 提示词）、技能、钩子、工具权限、追踪、Harness 设置。"""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from .. import config, db
from ..errors import AppError, reraise_app_error
from ..harness import code_runner, hooks, plugins, project_workspace, prompts, seed, tools

router = APIRouter(prefix="/api/harness", tags=["harness"])


# ---------------------------------------------------------------- 设置
@router.get("/settings")
def get_settings():
    return seed.settings()


@router.get("/protocols")
def get_protocols():
    from ..harness import protocol
    cur = protocol.normalize_protocol(seed.settings().get("harness_protocol"))
    return {"current": cur, "modes": list(protocol.PROTOCOL_MODES.values())}


@router.get("/presets")
def get_mode_presets(lang: str | None = None, include_project: bool = False):
    code, _ = prompts.resolve_reply_language({"language": lang} if lang else None, seed.settings())
    return {"presets": prompts.list_mode_presets(code, include_project=include_project), "language": code}


@router.put("/settings")
def put_settings(changes: dict):
    return seed.update_settings(changes)


# ---------------------------------------------------------------- 人格
class PersonaIn(BaseModel):
    name: str | None = None
    description: str | None = None
    system_prompt: str | None = None
    settings: dict | None = None


@router.get("/personas")
def personas():
    rows = db.q("SELECT * FROM personas ORDER BY builtin DESC, created")
    for r in rows:
        r["settings"] = config.loads(r.get("settings"), {})
    return rows


@router.post("/personas")
def create_persona(p: PersonaIn):
    pid = db.new_id()
    db.insert("personas", {"id": pid, "name": p.name or "新人格", "description": p.description or "",
                           "system_prompt": p.system_prompt or "", "settings": config.dumps(p.settings or {}),
                           "builtin": 0, "created": db.now()})
    return db.q1("SELECT * FROM personas WHERE id=?", (pid,))


@router.put("/personas/{pid}")
def update_persona(pid: str, p: PersonaIn):
    f = p.model_dump(exclude_none=True)
    if "settings" in f:
        f["settings"] = config.dumps(f["settings"])
    db.update("personas", "id", pid, f)
    return db.q1("SELECT * FROM personas WHERE id=?", (pid,))


@router.delete("/personas/{pid}")
def delete_persona(pid: str):
    r = db.q1("SELECT builtin FROM personas WHERE id=?", (pid,))
    if r and r["builtin"]:
        raise AppError("ERR_HARNESS_BUILTIN_PERSONA_PROTECTED", status_code=400)
    db.exec("DELETE FROM personas WHERE id=?", (pid,))
    return {"ok": True}


# ---------------------------------------------------------------- 模板
class TemplateIn(BaseModel):
    kind: str | None = None          # note_style | prompt
    name: str | None = None
    body: dict | None = None


@router.get("/templates")
def templates(kind: str | None = None):
    rows = db.q("SELECT * FROM templates WHERE (? IS NULL OR kind=?) ORDER BY builtin DESC, created", (kind, kind))
    for r in rows:
        r["body"] = config.loads(r["body"], {})
    return rows


@router.post("/templates")
def create_template(t: TemplateIn):
    if t.kind not in ("note_style", "prompt"):
        raise AppError("ERR_HARNESS_TEMPLATE_KIND_INVALID", status_code=400, params={"kind": str(t.kind or "")})
    prefix = "style" if t.kind == "note_style" else "prompt"
    tid = f"{prefix}:{db.new_id()}"
    db.insert("templates", {"id": tid, "kind": t.kind, "name": t.name or "新模板", "body": config.dumps(t.body or {}),
                            "builtin": 0, "created": db.now()})
    return db.q1("SELECT * FROM templates WHERE id=?", (tid,))


@router.put("/templates/{tid}")
def update_template(tid: str, t: TemplateIn):
    f = {}
    if t.name is not None:
        f["name"] = t.name
    if t.body is not None:
        f["body"] = config.dumps(t.body)
    db.update("templates", "id", tid, f)
    return db.q1("SELECT * FROM templates WHERE id=?", (tid,))


@router.delete("/templates/{tid}")
def delete_template(tid: str):
    r = db.q1("SELECT builtin FROM templates WHERE id=?", (tid,))
    if r and r["builtin"]:
        raise AppError("ERR_HARNESS_BUILTIN_TEMPLATE_PROTECTED", status_code=400)
    db.exec("DELETE FROM templates WHERE id=?", (tid,))
    return {"ok": True}


# ---------------------------------------------------------------- 技能
class SkillIn(BaseModel):
    name: str | None = None
    description: str | None = None
    instructions: str | None = None
    tools: list[str] | None = None
    trigger: str | None = None
    trigger_keywords: list[str] | str | None = None
    enabled: int | None = None


def _resolve_skill_trigger(s: SkillIn) -> str | None:
    if s.trigger is not None and str(s.trigger).strip():
        return str(s.trigger).strip()
    if s.trigger_keywords is not None:
        if isinstance(s.trigger_keywords, list):
            parts = [str(k).strip() for k in s.trigger_keywords if str(k).strip()]
            return "|".join(parts)
        return str(s.trigger_keywords).strip()
    return s.trigger


@router.get("/skills")
def skills(include_archived: bool = False):
    if include_archived:
        rows = db.q("SELECT * FROM skills ORDER BY builtin DESC, created")
    else:
        rows = db.q(
            "SELECT * FROM skills WHERE COALESCE(status, 'active') != 'archived' ORDER BY builtin DESC, created"
        )
    for r in rows:
        r["tools"] = config.loads(r.get("tools"), [])
        r["origin"] = str(r.get("origin") or ("builtin" if r.get("builtin") else "user"))
        r["status"] = str(r.get("status") or "active")
        r["use_count"] = int(r.get("use_count") or 0)
        r["last_used"] = str(r.get("last_used") or "")
    return rows


@router.post("/skills")
def create_skill(s: SkillIn):
    sid = db.new_id()
    trig = _resolve_skill_trigger(s) or ""
    db.insert("skills", {"id": sid, "name": s.name or "新技能", "description": s.description or "",
                         "instructions": s.instructions or "", "tools": config.dumps(s.tools or []),
                         "trigger": trig, "enabled": 1 if s.enabled is None else s.enabled, "builtin": 0, "created": db.now()})
    return db.q1("SELECT * FROM skills WHERE id=?", (sid,))


@router.put("/skills/{sid}")
def update_skill(sid: str, s: SkillIn):
    f = s.model_dump(exclude_none=True)
    trig = _resolve_skill_trigger(s)
    f.pop("trigger_keywords", None)
    if trig is not None:
        f["trigger"] = trig
    if "tools" in f:
        f["tools"] = config.dumps(f["tools"])
    db.update("skills", "id", sid, f)
    return db.q1("SELECT * FROM skills WHERE id=?", (sid,))


@router.delete("/skills/{sid}")
def delete_skill(sid: str):
    r = db.q1("SELECT builtin FROM skills WHERE id=?", (sid,))
    if r and r["builtin"]:
        raise AppError("ERR_HARNESS_BUILTIN_SKILL_PROTECTED", status_code=400)
    db.exec("DELETE FROM skills WHERE id=? AND builtin=0", (sid,))
    return {"ok": True}


class SkillMatchIn(BaseModel):
    text: str
    explicit: list[str] | None = None


@router.post("/skills/match")
def match_skills(body: SkillMatchIn):
    matched = prompts.active_skills(body.text, body.explicit)
    return {"text": body.text, "matched": matched, "count": len(matched)}


class SkillCurateIn(BaseModel):
    stale_days: int = 14
    archive_days: int = 30


@router.post("/skills/curate")
def curate_skills(body: SkillCurateIn | None = None):
    from ..harness import protocol
    st = body.stale_days if body else 14
    ar = body.archive_days if body else 30
    return protocol.curate_stale_skills(stale_days=st, archive_days=ar)


# ---------------------------------------------------------------- 钩子
@router.get("/hooks")
def list_hooks():
    return {"hooks": hooks.list_hooks(), "events": hooks.EVENTS,
            "actions": {k: v[0] for k, v in hooks.ACTIONS.items()}}


@router.post("/hooks")
def create_hook(data: dict):
    return hooks.save_hook(data)


@router.put("/hooks/{hid}")
def update_hook(hid: str, data: dict):
    return hooks.save_hook(data, hid)


@router.delete("/hooks/{hid}")
def delete_hook(hid: str):
    hooks.delete_hook(hid)
    return {"ok": True}


# ---------------------------------------------------------------- 工具与自定义工具
@router.get("/tools")
def list_tools():
    return tools.list_tools()


class ToolUpdateIn(BaseModel):
    policy: str | None = None
    description: str | None = None
    category: str | None = None
    kind: str | None = None
    parameters: dict | None = None
    definition: dict | None = None
    enabled: int | None = None


@router.post("/tools")
def create_custom_tool(data: dict):
    return tools.save_custom_tool(data)


@router.put("/tools/{name}")
def update_tool(name: str, p: ToolUpdateIn):
    if any(v is not None for v in (p.description, p.kind, p.parameters, p.definition, p.enabled)):
        existing = next((t for t in tools.list_tools() if t["name"] == name), None)
        if existing and not existing.get("builtin"):
            merged = {**existing, **p.model_dump(exclude_none=True)}
            return tools.save_custom_tool(merged, name=name)
    if p.policy:
        tools.set_policy(name, p.policy)
    return {"ok": True}


@router.delete("/tools/{name}")
def delete_tool(name: str):
    tools.delete_custom_tool(name)
    return {"ok": True}


class ToolRunIn(BaseModel):
    args: dict = {}


@router.post("/tools/{name}/run")
async def run_tool(name: str, body: ToolRunIn):
    return await tools.run_tool_direct(name, body.args)


@router.get("/tool-spills/{spill_id}")
def read_tool_spill_endpoint(spill_id: str, offset: int = 0, limit: int = 3200):
    """按 spill_id 与 offset/limit 分段无损读取落盘的超长工具原始输出。"""
    try:
        return tools.read_tool_spill_chunk(spill_id, offset=offset, limit=limit)
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    except FileNotFoundError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_FILE_NOT_FOUND")


# ---------------------------------------------------------------- 插件系统
@router.get("/plugins")
def list_plugins():
    return plugins.list_plugins()


@router.post("/plugins")
def install_plugin(data: dict):
    return plugins.save_plugin(data)


@router.post("/plugins/validate")
def validate_plugin(data: dict):
    return plugins.validate_plugin_manifest(data)


@router.put("/plugins/{pid}")
def update_plugin(pid: str, data: dict):
    return plugins.save_plugin(data, pid=pid)


class PluginToggleIn(BaseModel):
    enabled: bool


@router.put("/plugins/{pid}/toggle")
def toggle_plugin(pid: str, body: PluginToggleIn):
    return plugins.toggle_plugin(pid, body.enabled)


@router.delete("/plugins/{pid}")
def uninstall_plugin(pid: str):
    plugins.delete_plugin(pid)
    return {"ok": True}


@router.get("/plugins/{pid}/export")
def export_plugin(pid: str):
    p = plugins.get_plugin(pid)
    if not p:
        raise AppError("ERR_HARNESS_PLUGIN_NOT_FOUND", status_code=404, params={"pid": pid})
    return p


# ---------------------------------------------------------------- 斜杠命令（含已启用插件命令）
@router.get("/commands")
def commands():
    base = [{"id": t["id"], "source": "builtin" if t["builtin"] else "custom", **config.loads(t["body"], {})}
            for t in db.q("SELECT * FROM templates WHERE kind='prompt' ORDER BY builtin DESC, created")]
    return base + plugins.active_plugin_commands()


# ---------------------------------------------------------------- 追踪
@router.get("/traces")
def traces(session_id: str | None = None, limit: int = 200):
    rows = db.q("SELECT * FROM traces WHERE (? IS NULL OR session_id=?) ORDER BY created DESC LIMIT ?",
                (session_id, session_id, limit))
    for r in rows:
        r["input"] = config.loads(r.get("input"), r.get("input"))
        r["output"] = config.loads(r.get("output"), r.get("output"))
    return rows


# ---------------------------------------------------------------- 练习代码工作区与多语言代码检验沙箱
class WorkspaceFileIn(BaseModel):
    path: str
    content: str


class CodeCheckIn(BaseModel):
    language: str = "python"
    code: str
    stdin: str = ""
    test_cases: list[dict] | None = None
    setup_sql: str = ""


@router.get("/workspace/files")
def get_workspace_files(session_id: str | None = None):
    return code_runner.list_user_files(session_id=session_id)


@router.get("/workspace/file")
def get_workspace_file(path: str, session_id: str | None = None):
    try:
        return code_runner.read_user_file(path, session_id=session_id, with_line_numbers=True)
    except FileNotFoundError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_FILE_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.put("/workspace/file")
def put_workspace_file(body: WorkspaceFileIn):
    try:
        return code_runner.write_workspace_file(body.path, body.content)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.delete("/workspace/file")
def del_workspace_file(path: str):
    try:
        return code_runner.delete_workspace_file(path)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/code/runtimes")
async def get_code_runtimes(refresh: bool = False):
    import asyncio
    return await asyncio.to_thread(code_runner.public_runtime_report, refresh)


@router.post("/code/check")
async def post_code_check(body: CodeCheckIn):
    import asyncio
    return await asyncio.to_thread(
        code_runner.run_code_sandbox,
        body.language,
        body.code,
        body.stdin,
        body.test_cases,
        body.setup_sql,
    )


# ---------------------------------------------------------------- 本地项目工作区（单会话工程项目模式物理隔离）
class ProjectBindIn(BaseModel):
    session_id: str | None = None
    root_path: str | None = None
    teach_mode: str | None = None
    name: str = ""
    enable_project_mode: bool = False
    mounted_files: list[str] | None = None
    approval_tier: str | None = None


class ProjectImportIn(BaseModel):
    session_id: str | None = None
    project_name: str = "uploaded_project"
    teach_mode: str = "co_build"
    enable_project_mode: bool = False
    files: list[dict]


@router.get("/project")
def get_active_project_status(session_id: str | None = None):
    return project_workspace.get_project_status(session_id=session_id)


@router.put("/project")
def bind_or_update_project(body: ProjectBindIn):
    if not (body.session_id or "").strip():
        raise AppError("ERR_PROJECT_SESSION_REQUIRED", status_code=400)
    try:
        if body.root_path and body.root_path.strip():
            status = project_workspace.bind_project(
                body.root_path,
                teach_mode=body.teach_mode or "co_build",
                name=body.name,
                session_id=body.session_id,
                enable_project_mode=bool(body.enable_project_mode),
                mounted_files=body.mounted_files,
            )
            if body.approval_tier is not None:
                return project_workspace.update_session_project(body.session_id, approval_tier=body.approval_tier)
            return status
        return project_workspace.update_session_project(
            body.session_id,
            teach_mode=body.teach_mode,
            mounted_files=body.mounted_files,
            approval_tier=body.approval_tier,
        )
    except PermissionError as e:
        reraise_app_error(e, status_code=403, default_code="ERR_PERMISSION_DENIED")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.delete("/project")
def unbind_active_project(session_id: str | None = None):
    if not (session_id or "").strip():
        raise AppError("ERR_PROJECT_SESSION_REQUIRED", status_code=400)
    try:
        return project_workspace.unbind_project(session_id=session_id)
    except PermissionError as e:
        reraise_app_error(e, status_code=403, default_code="ERR_PERMISSION_DENIED")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/project/pick")
async def pick_local_project_folder(request: Request):
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise AppError("ERR_PROJECT_PICKER_DESKTOP_ONLY", status_code=403)
    import asyncio
    try:
        chosen = await asyncio.to_thread(project_workspace.pick_local_folder_dialog)
    except Exception as e:  # noqa: BLE001
        reraise_app_error(e, status_code=400, default_code="ERR_PROJECT_PICKER_UNAVAILABLE")
    if not chosen:
        return {"cancelled": True, "path": ""}
    return {"cancelled": False, "path": chosen}


@router.post("/project/import")
def import_project_folder(body: ProjectImportIn):
    if not (body.session_id or "").strip():
        raise AppError("ERR_PROJECT_SESSION_REQUIRED", status_code=400)
    try:
        return project_workspace.import_uploaded_project_files(
            body.project_name,
            body.files,
            teach_mode=body.teach_mode,
            session_id=body.session_id,
            enable_project_mode=bool(body.enable_project_mode),
        )
    except PermissionError as e:
        reraise_app_error(e, status_code=403, default_code="ERR_PERMISSION_DENIED")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/project/tree")
def get_project_tree(session_id: str | None = None, subdir: str = "", q: str = "", max_files: int = 300):
    if not (session_id or "").strip():
        raise AppError("ERR_PROJECT_SESSION_REQUIRED", status_code=400)
    try:
        return project_workspace.list_project_files(subdir=subdir, query=q, max_files=max_files, session_id=session_id)
    except PermissionError as e:
        reraise_app_error(e, status_code=403, default_code="ERR_PERMISSION_DENIED")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/project/file")
def get_project_file(path: str, session_id: str | None = None, start_line: int = 1, end_line: int | None = None):
    if not (session_id or "").strip():
        raise AppError("ERR_PROJECT_SESSION_REQUIRED", status_code=400)
    try:
        return project_workspace.read_project_file(
            path,
            start_line=start_line,
            end_line=end_line,
            with_line_numbers=True,
            session_id=session_id,
        )
    except PermissionError as e:
        reraise_app_error(e, status_code=403, default_code="ERR_PERMISSION_DENIED")
    except FileNotFoundError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_FILE_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/project/search")
def search_project_code(q: str, session_id: str | None = None, subdir: str = "", regex: bool = False):
    if not (session_id or "").strip():
        raise AppError("ERR_PROJECT_SESSION_REQUIRED", status_code=400)
    try:
        return project_workspace.search_project(query=q, subdir=subdir, is_regex=regex, session_id=session_id)
    except PermissionError as e:
        reraise_app_error(e, status_code=403, default_code="ERR_PERMISSION_DENIED")
    except ValueError as e:
        reraise_app_error(e, status_code=400)
