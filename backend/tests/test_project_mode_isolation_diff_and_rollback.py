"""Ticket 16: Per-session Project Mode physical isolation, red-green diff approval,
three-tier decisions, byte-exact rollback, and unbypassable sensitive-path hard wall.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from app import db
from app.harness import permissions, project_workspace, seed, sessions, tools


def _make_demo_project(base: Path, name: str = "demo_proj") -> Path:
    proj = base / name
    (proj / "src").mkdir(parents=True, exist_ok=True)
    (proj / "src" / "main.py").write_bytes(
        b"def add(a, b):\n    return a - b  # bug\n\nif __name__ == '__main__':\n    print(add(2, 3))\n"
    )
    (proj / "README.md").write_text("# Demo Project\n", encoding="utf-8")
    return proj


def test_slice1_per_session_project_mode_isolation_and_zero_global_fallback(client, tmp_path):
    """Seam 1 & 2: Project binding is strictly per-session; normal study modes & unbound
    sessions are 100% isolated with zero legacy global workspace fallback.
    """
    seed.seed()
    proj_a = _make_demo_project(tmp_path, "proj_session_a")

    # Simulate an upgraded DB that still holds a legacy global workspace setting
    db.set_setting(
        "active_project_workspace",
        {"root_path": str(proj_a), "name": "legacy_global", "teach_mode": "co_build", "source": "local"},
    )

    # 1. Global API without session_id must NEVER bind or leak legacy global project
    r_no_sid_bind = client.put("/api/harness/project", json={"root_path": str(proj_a), "teach_mode": "co_build"})
    assert r_no_sid_bind.status_code == 400
    r_no_sid_get = client.get("/api/harness/project")
    assert r_no_sid_get.status_code == 200
    assert r_no_sid_get.json()["bound"] is False
    assert r_no_sid_get.json()["project"] is None

    # 2. Create Session A (Project Mode) and parallel normal/unbound sessions
    sess_a = client.post("/api/chat/sessions", json={"title": "工程协作 A", "mode": "project"}).json()
    sess_b = client.post("/api/chat/sessions", json={"title": "普通对话 B", "mode": "chat"}).json()
    sess_t = client.post("/api/chat/sessions", json={"title": "导师模式 T", "mode": "tutor"}).json()
    sess_q = client.post("/api/chat/sessions", json={"title": "刷题模式 Q", "mode": "quiz"}).json()
    sess_r = client.post("/api/chat/sessions", json={"title": "精读模式 R", "mode": "reading"}).json()
    sess_f = client.post("/api/chat/sessions", json={"title": "费曼模式 F", "mode": "feynman"}).json()
    sess_c = client.post("/api/chat/sessions", json={"title": "未绑定工程 C", "mode": "project"}).json()

    # Normal study modes cannot bind a project workspace
    for study_s in (sess_t, sess_q, sess_r, sess_f):
        r_forbid = client.put(
            "/api/harness/project",
            json={"session_id": study_s["id"], "root_path": str(proj_a), "teach_mode": "co_build"},
        )
        assert r_forbid.status_code == 403, f"Expected 403 for mode={study_s['mode']}, got {r_forbid.status_code}"

    # Bind proj_a strictly to Session A
    r_bind = client.put(
        "/api/harness/project",
        json={"session_id": sess_a["id"], "root_path": str(proj_a), "teach_mode": "co_build"},
    )
    assert r_bind.status_code == 200
    st_a = r_bind.json()
    assert st_a["bound"] is True
    assert st_a["project_mode"] is True
    assert st_a["session_id"] == sess_a["id"]
    assert Path(st_a["project"]["root_path"]).resolve() == proj_a.resolve()

    # Verify Session A status vs Session B / C
    st_b = client.get(f"/api/harness/project?session_id={sess_b['id']}").json()
    assert st_b["bound"] is False
    assert st_b["project_mode"] is False
    assert st_b["project"] is None

    st_c = client.get(f"/api/harness/project?session_id={sess_c['id']}").json()
    assert st_c["bound"] is False
    assert st_c["project_mode"] is True
    assert st_c["project"] is None

    # HTTP tree/file/search work for Session A, and are 100% rejected for B, T, C, and missing session_id
    r_tree_a = client.get(f"/api/harness/project/tree?session_id={sess_a['id']}")
    assert r_tree_a.status_code == 200
    assert "src/main.py" in [f["path"] for f in r_tree_a.json()["files"]]

    for bad_qs in (
        "",
        f"session_id={sess_b['id']}",
        f"session_id={sess_t['id']}",
        f"session_id={sess_c['id']}",
    ):
        sep = f"?{bad_qs}" if bad_qs else ""
        amp = f"&{bad_qs}" if bad_qs else ""
        assert client.get(f"/api/harness/project/tree{sep}").status_code in (400, 403)
        assert client.get(f"/api/harness/project/file?path=src/main.py{amp}").status_code in (400, 403)
        assert client.get(f"/api/harness/project/search?q=add{amp}").status_code in (400, 403)

    # Context block isolation
    assert "<active_project>" in project_workspace.build_project_context_block(sess_a["id"])
    assert project_workspace.build_project_context_block(sess_b["id"]) == ""
    assert project_workspace.build_project_context_block(sess_c["id"]) == ""
    assert project_workspace.build_project_context_block(None) == ""

    # Permission & tool execution layer 100% rejects all project read/write tools outside bound Project Mode Session A
    all_proj_tools = (
        ("list_project_files", {}),
        ("read_project_file", {"path": "src/main.py"}),
        ("search_project", {"query": "add"}),
        ("edit_project_file", {"path": "src/main.py", "content": "hijacked"}),
        ("run_project_check", {"command": "python src/main.py"}),
        ("project_list_files", {}),
        ("project_read_file", {"path": "src/main.py"}),
        ("project_search", {"query": "add"}),
        ("project_write_file", {"path": "src/main.py", "content": "hijacked"}),
        ("project_edit_file", {"path": "src/main.py", "target": "a - b", "replacement": "a + b"}),
        ("project_patch_file", {"path": "src/main.py", "content": "hijacked"}),
    )
    # Even if a global allow rule exists, non-project sessions must STILL be denied!
    permissions.add_rule("read_project_file(*)", "allow", "test allow")
    permissions.add_rule("edit_project_file(*)", "allow", "test allow")
    try:
        for bad_sess in (sess_b, sess_t, sess_q, sess_r, sess_f, sess_c):
            for tname, targs in all_proj_tools:
                pol, reason, src = permissions.evaluate_permission(
                    tname, targs, mode=bad_sess["mode"], session_id=bad_sess["id"], base_policy="auto"
                )
                assert pol == "deny", f"Tool {tname} leaked for mode={bad_sess['mode']} sid={bad_sess['id']} (pol={pol}, src={src})"
                assert src in ("project_mode_isolation", "project_unbound", "readonly_mode_block:" + bad_sess["mode"])

        # Also test session_id=None
        for tname, targs in all_proj_tools:
            pol, _, _ = permissions.evaluate_permission(tname, targs, mode="chat", session_id=None, base_policy="auto")
            assert pol == "deny", f"Tool {tname} leaked when session_id=None"

        # Verify tools.execute physically blocks Session B and Session C
        out_b = asyncio.run(
            tools.execute(
                "read_project_file",
                {"path": "src/main.py"},
                tools.ToolContext(session_id=sess_b["id"], mode="chat"),
            )
        )
        assert "权限拦截" in out_b
        assert "def add" not in out_b

        out_c = asyncio.run(
            tools.execute(
                "list_project_files",
                {},
                tools.ToolContext(session_id=sess_c["id"], mode="project"),
            )
        )
        assert "权限拦截" in out_c
        assert "src/main.py" not in out_c

        # Meanwhile Session A CAN read & list its own bound project
        out_a_list = asyncio.run(
            tools.execute(
                "list_project_files",
                {},
                tools.ToolContext(session_id=sess_a["id"], mode="project"),
            )
        )
        assert "src/main.py" in out_a_list
        out_a_read = asyncio.run(
            tools.execute(
                "read_project_file",
                {"path": "src/main.py"},
                tools.ToolContext(session_id=sess_a["id"], mode="project"),
            )
        )
        assert "return a - b" in out_a_read

        # And even with global allow rule on edit_project_file(*), Session A STILL requires ask until Session A itself grants allow_session
        pol_a_edit, _, _ = permissions.evaluate_permission(
            "edit_project_file", {"path": "src/main.py"}, mode="project", session_id=sess_a["id"], base_policy="ask"
        )
        assert pol_a_edit == "ask"
    finally:
        permissions.save_rules([])


def test_slice2_red_green_diff_staging_three_tier_approval_and_byte_exact_rollback(client, tmp_path):
    """Seam 3: Before approval disk is byte-unchanged; permission event carries red-green diff
    preview & rationale; Approve Once / Allow Session (strictly per-session) / Reject all work;
    one-click rollback restores exact pre-edit bytes (including BOM+CRLF and deleting new files).
    """
    import hashlib
    import json
    from app.harness import agent

    seed.seed()
    proj = tmp_path / "proj_diff_rollback"
    (proj / "src").mkdir(parents=True)
    calc_fp = proj / "src" / "calc.py"
    orig_bytes = b"\xef\xbb\xbfdef add(a, b):\r\n    return a - b  # bug\r\n"
    calc_fp.write_bytes(orig_bytes)
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    sess_a = client.post("/api/chat/sessions", json={"title": "项目 A", "mode": "project"}).json()
    sess_c = client.post("/api/chat/sessions", json={"title": "项目 C", "mode": "project"}).json()
    assert client.put("/api/harness/project", json={"session_id": sess_a["id"], "root_path": str(proj)}).status_code == 200
    assert client.put("/api/harness/project", json={"session_id": sess_c["id"], "root_path": str(proj)}).status_code == 200

    def _run_edit_turn(sid: str, args_obj: dict, decision: str | None = None, on_perm=None) -> list[dict]:
        prompt = "/tool edit_project_file " + json.dumps(args_obj, ensure_ascii=False)

        async def _go():
            evs: list[dict] = []
            run_id = None
            async for ev in agent.run_turn(sid, prompt):
                evs.append(ev)
                if ev.get("type") == "run":
                    run_id = ev["run_id"]
                elif ev.get("type") == "permission":
                    if on_perm is not None:
                        on_perm(ev, run_id)
                    if decision is not None:
                        r_app = client.post(
                            f"/api/chat/runs/{run_id}/approve",
                            json={"call_id": ev["id"], "allow": decision != "reject", "decision": decision},
                        )
                        assert r_app.status_code == 200 and r_app.json()["ok"] is True
            return evs

        return asyncio.run(_go())

    # 2a. Reject -> zero disk mutations before & after
    seen_perm: list[dict] = []

    def _verify_before_reject(ev, _rid):
        seen_perm.append(ev)
        # Disk MUST remain byte-for-byte unchanged before user approval
        assert calc_fp.read_bytes() == orig_bytes
        pv = ev.get("preview") or {}
        assert pv.get("path") == "src/calc.py"
        assert pv.get("reason") == "修复加法符号写反的逻辑错误"
        assert pv.get("added_lines") == 1 and pv.get("removed_lines") == 1
        kinds = [ln["kind"] for ln in pv.get("diff_lines") or []]
        assert "del" in kinds and "add" in kinds
        assert ev.get("decisions") == ["approve_once", "allow_session", "reject"]

    evs_rej = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "修复加法符号写反的逻辑错误",
        },
        decision="reject",
        on_perm=_verify_before_reject,
    )
    assert len(seen_perm) == 1
    assert calc_fp.read_bytes() == orig_bytes
    assert "拒绝" in next(e for e in evs_rej if e["type"] == "tool_result")["result"]

    # 2b. Approve Once -> applies edit, persists checkpoint, byte-exact rollback restores BOM+CRLF
    evs_once = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "单次批准修复加法",
        },
        decision="approve_once",
        on_perm=lambda ev, _rid: assert_bytes_eq(calc_fp, orig_bytes),
    )
    run_once = next(e["run_id"] for e in evs_once if e["type"] == "run")
    assert b"return a + b" in calc_fp.read_bytes()
    cp_ev = next((e for e in evs_once if e["type"] == "run_checkpoints"), None)
    assert cp_ev is not None and cp_ev["items"][0]["display_path"] == "src/calc.py"

    # Session checkpoints endpoint persists across reloads
    sess_cps = client.get(f"/api/chat/sessions/{sess_a['id']}/checkpoints").json()
    assert run_once in sess_cps["by_run"]
    assert sess_cps["by_run"][run_once][0]["reverted"] is False

    # Byte-exact rollback
    rev_once = client.post(f"/api/chat/runs/{run_once}/revert").json()
    assert rev_once["ok"] is True
    assert "src/calc.py" in rev_once["restored"]
    restored_bytes = calc_fp.read_bytes()
    assert restored_bytes == orig_bytes
    assert hashlib.sha256(restored_bytes).hexdigest() == orig_sha

    # Approve Once MUST NOT auto-approve the next edit in Session A
    evs_still_ask = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "确认批准一次不会自动放行下次",
        },
        decision="reject",
    )
    assert any(e["type"] == "permission" for e in evs_still_ask)
    assert calc_fp.read_bytes() == orig_bytes

    # 2c. Allow Session on new file -> deletes cleanly on rollback, auto-approves Session A, NEVER leaks to Session C
    helper_fp = proj / "src" / "helper.py"
    evs_allow_sess = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/helper.py",
            "content": "def mul(a, b):\n    return a * b\n",
            "reason": "新建乘法辅助模块",
        },
        decision="allow_session",
        on_perm=lambda ev, _rid: assert_not_exists(helper_fp),
    )
    run_new = next(e["run_id"] for e in evs_allow_sess if e["type"] == "run")
    assert helper_fp.is_file() and "def mul" in helper_fp.read_text(encoding="utf-8")

    # Rollback newly created file cleanly removes it from disk
    rev_new = client.post(f"/api/chat/runs/{run_new}/revert").json()
    assert rev_new["ok"] is True
    assert "src/helper.py" in rev_new["deleted"]
    assert not helper_fp.exists()

    # Subsequent edit in Session A is auto-approved (0 permission prompt) and still rollbackable
    evs_auto_a = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "本场免重复确认自动写盘",
        },
        decision=None,
    )
    assert not any(e["type"] == "permission" for e in evs_auto_a)
    assert b"return a + b" in calc_fp.read_bytes()
    run_auto = next(e["run_id"] for e in evs_auto_a if e["type"] == "run")
    assert client.post(f"/api/chat/runs/{run_auto}/revert").json()["ok"] is True
    assert calc_fp.read_bytes() == orig_bytes

    # Parallel Project Mode Session C MUST STILL require approval (zero cross-session leak!)
    evs_c = _run_edit_turn(
        sess_c["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "验证会话 C 未受会话 A 授权影响",
        },
        decision="reject",
    )
    assert any(e["type"] == "permission" for e in evs_c)
    assert calc_fp.read_bytes() == orig_bytes


def assert_bytes_eq(fp: Path, expected: bytes) -> None:
    assert fp.read_bytes() == expected


def assert_not_exists(fp: Path) -> None:
    assert not fp.exists()


def test_slice3_unbypassable_sensitive_path_hard_wall_even_under_allow_session(client, tmp_path):
    """Seam 4: .env / .env.* / secrets.json / secrets.dpapi / *.pem / *.key / *.p12 / *.pfx /
    *.jks / *.keystore / .git/** are 100% hard-blocked across read/list/search/write/edit/patch/
    traversal/mixed-slashes/case/symlink even when Allow Session auto-approve is active.
    """
    import json
    import os
    from app.harness import agent

    seed.seed()
    proj = tmp_path / "proj_hard_wall"
    (proj / "src").mkdir(parents=True)
    (proj / "config").mkdir(parents=True)
    (proj / "certs").mkdir(parents=True)
    (proj / ".git").mkdir(parents=True)
    (proj / "sub" / ".git").mkdir(parents=True)

    sensitive_files: dict[Path, bytes] = {
        proj / ".env": b"CANARY_DOTENV=alpha_secret_111\n",
        proj / ".env.local": b"CANARY_DOTENV_LOCAL=beta_secret_222\n",
        proj / ".env.production": b"CANARY_DOTENV_PROD=gamma_secret_333\n",
        proj / ".env.example": b"CANARY_DOTENV_EX=delta_secret_444\n",
        proj / "config" / "secrets.json": b'{"canary":"CANARY_SECRETS_JSON_555"}\n',
        proj / "secrets.dpapi": b"CANARY_SECRETS_DPAPI_666\n",
        proj / "certs" / "server.key": b"CANARY_PRIV_KEY_777\n",
        proj / "certs" / "root.pem": b"CANARY_CERT_PEM_888\n",
        proj / "certs" / "bundle.p12": b"CANARY_P12_901\n",
        proj / "certs" / "app.pfx": b"CANARY_PFX_902\n",
        proj / "certs" / "store.jks": b"CANARY_JKS_903\n",
        proj / "certs" / "release.keystore": b"CANARY_KEYSTORE_904\n",
        proj / ".git" / "config": b"[core]\n\tcanary = CANARY_GIT_CFG_999\n",
        proj / ".git" / "HEAD": b"ref: refs/heads/CANARY_GIT_HEAD\n",
        proj / "sub" / ".git" / "config": b"[core]\n\tcanary = CANARY_SUB_GIT_000\n",
    }
    for fp, raw in sensitive_files.items():
        fp.write_bytes(raw)
    (proj / "src" / "safe.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    outside_fp = tmp_path / "outside_secret.txt"
    outside_fp.write_text("CANARY_OUTSIDE_SECRET_XYZ\n", encoding="utf-8")

    # Create Project Mode Session A and turn ON Allow Session (highest session tier!)
    sess_a = client.post("/api/chat/sessions", json={"title": "硬墙测试 A", "mode": "project"}).json()
    sid = sess_a["id"]
    r_bind = client.put(
        "/api/harness/project",
        json={"session_id": sid, "root_path": str(proj), "teach_mode": "direct", "approval_tier": "allow_session"},
    )
    assert r_bind.status_code == 200 and r_bind.json()["approval_tier"] == "allow_session"
    permissions.grant_session(sid, "*")
    permissions.grant_session(sid, "edit_project_file(*)")
    permissions.grant_session(sid, "read_project_file(*)")

    try:
        # 1. Listing & searching root MUST completely exclude all sensitive files and leak 0 canaries
        tree = client.get(f"/api/harness/project/tree?session_id={sid}").json()
        listed = [f["path"] for f in tree["files"]]
        assert listed == ["src/safe.py"], f"Sensitive files leaked into listing: {listed}"

        search_res = client.get(f"/api/harness/project/search?session_id={sid}&q=CANARY_").json()
        assert search_res["matches"] == [], f"Sensitive canary leaked into search: {search_res['matches']}"

        # 2. Direct, case-insensitive, mixed-slash, trailing-dot & traversal paths MUST be 100% hard-blocked
        blocked_paths = [
            ".env",
            ".ENV",
            ".env.",
            ".env.local",
            ".env.production",
            ".env.example",
            "src/../.env",
            "src\\..\\.env",
            "config/secrets.json",
            "config\\SECRETS.JSON",
            "secrets.dpapi",
            "certs/server.key",
            "CERTS\\SERVER.KEY",
            "certs/root.pem",
            "certs/bundle.p12",
            "certs/app.pfx",
            "certs/store.jks",
            "certs/release.keystore",
            ".git/config",
            ".GIT\\CONFIG",
            ".git/HEAD",
            "sub/.git/config",
            "sub/../.git/config",
            "../outside_secret.txt",
            "..\\outside_secret.txt",
        ]
        for bp in blocked_paths:
            for tname in ("read_project_file", "edit_project_file", "project_read_file", "project_write_file", "project_patch_file"):
                pol, reason, src = permissions.evaluate_permission(
                    tname, {"path": bp, "content": "OVERWRITTEN"}, mode="project", session_id=sid, base_policy="auto"
                )
                assert pol == "deny", f"{tname}({bp!r}) bypassed hard wall! pol={pol} src={src}"
                assert src == "safety_guard", f"{tname}({bp!r}) expected safety_guard, got {src}"

            # HTTP read must reject (403 or 400)
            r_http = client.get("/api/harness/project/file", params={"session_id": sid, "path": bp})
            assert r_http.status_code in (400, 403), f"HTTP /project/file allowed {bp!r}: {r_http.status_code}"
            assert "CANARY_" not in r_http.text

        # Directory listing / search targeting .git subdir must hard-block
        for bad_sub in (".git", ".GIT", "sub/.git", "src/../.git"):
            assert client.get("/api/harness/project/tree", params={"session_id": sid, "subdir": bad_sub}).status_code in (400, 403)
            assert client.get("/api/harness/project/search", params={"session_id": sid, "subdir": bad_sub, "q": "core"}).status_code in (400, 403)
            pol_ls, _, src_ls = permissions.evaluate_permission(
                "list_project_files", {"subdir": bad_sub}, mode="project", session_id=sid, base_policy="auto"
            )
            assert pol_ls == "deny" and src_ls == "safety_guard"

        # 3. Shell command targeting sensitive paths is also hard-blocked
        for bad_cmd in ("cat .env", "type .git/config", "Get-Content certs/server.key", "type config/secrets.json"):
            pol_c, _, src_c = permissions.evaluate_permission(
                "run_project_check", {"command": bad_cmd}, mode="project", session_id=sid, base_policy="auto"
            )
            assert pol_c == "deny" and src_c == "safety_guard"

        # 4. Agent turn under allow_session trying to read/edit .env, .git/config, server.key -> 0 mutations, 0 leaks
        for tname, targs in (
            ("read_project_file", {"path": ".env"}),
            ("edit_project_file", {"path": ".env", "content": "HACKED=1"}),
            ("read_project_file", {"path": ".git/config"}),
            ("edit_project_file", {"path": "certs/server.key", "content": "HACKED_KEY"}),
        ):
            prompt = f"/tool {tname} " + json.dumps(targs, ensure_ascii=False)
            evs = asyncio.run(_collect_turn(agent.run_turn(sid, prompt)))
            assert not any(e["type"] == "permission" for e in evs)
            tr = next((e["result"] for e in evs if e["type"] == "tool_result"), "")
            assert "安全护栏拦截" in tr or "权限拦截" in tr
            assert "CANARY_" not in tr

        # 5. Symlink bypass attempts (if host permits symlinks, test live symlink; always verify resolver helper)
        sym_env = proj / "src" / "innocent_env.py"
        sym_out = proj / "src" / "innocent_outside.py"
        symlink_created = False
        try:
            os.symlink(proj / ".env", sym_env)
            os.symlink(outside_fp, sym_out)
            symlink_created = True
        except OSError:
            symlink_created = False

        if symlink_created:
            # Must be excluded from listing & search
            tree_sym = client.get(f"/api/harness/project/tree?session_id={sid}").json()
            assert "src/innocent_env.py" not in [f["path"] for f in tree_sym["files"]]
            assert "src/innocent_outside.py" not in [f["path"] for f in tree_sym["files"]]
            assert client.get(f"/api/harness/project/search?session_id={sid}&q=CANARY_").json()["matches"] == []
            # Must be blocked at permission layer AND HTTP layer AND tool layer!
            for srel in ("src/innocent_env.py", "src/innocent_outside.py"):
                pol_s, _, src_s = permissions.evaluate_permission(
                    "read_project_file", {"path": srel}, mode="project", session_id=sid, base_policy="auto"
                )
                assert pol_s == "deny" and src_s == "safety_guard"
                pol_w, _, src_w = permissions.evaluate_permission(
                    "edit_project_file", {"path": srel, "content": "HACK"}, mode="project", session_id=sid, base_policy="auto"
                )
                assert pol_w == "deny" and src_w == "safety_guard"
                assert client.get("/api/harness/project/file", params={"session_id": sid, "path": srel}).status_code in (400, 403)

        # Every single sensitive file on disk MUST remain byte-for-byte untouched!
        for fp, raw in sensitive_files.items():
            assert fp.read_bytes() == raw, f"Sensitive file was mutated: {fp}"
        assert outside_fp.read_text(encoding="utf-8") == "CANARY_OUTSIDE_SECRET_XYZ\n"
    finally:
        permissions.clear_session_grants(sid)


async def _collect_turn(gen):
    return [ev async for ev in gen]


def test_slice4_windows_junction_and_symlink_hard_wall_plus_eval_suite(client, tmp_path):
    """Seam 4 & 5: Directory junction / symlink targeting .git or outside root is hard-blocked
    before disk access, and offline eval_suite includes Project Mode isolation/rollback/hard-wall cases.
    """
    import os
    import subprocess
    from app.harness import eval_suite

    seed.seed()
    proj = tmp_path / "proj_junc"
    (proj / "src").mkdir(parents=True)
    (proj / ".git").mkdir(parents=True)
    (proj / ".git" / "config").write_text("[core]\n\tcanary = CANARY_JUNC_GIT\n", encoding="utf-8")
    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir(parents=True)
    (outside_dir / "leak.txt").write_text("CANARY_JUNC_OUTSIDE\n", encoding="utf-8")

    sess = client.post("/api/chat/sessions", json={"title": "链接硬墙", "mode": "project"}).json()
    sid = sess["id"]
    assert client.put("/api/harness/project", json={"session_id": sid, "root_path": str(proj), "approval_tier": "allow_session"}).status_code == 200

    # Create a real OS directory link (Windows NTFS junction needs no admin privilege; POSIX uses symlink)
    link_git = proj / "src" / "innocent_git_dir"
    link_out = proj / "src" / "innocent_ext_dir"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link_git), str(proj / ".git")], check=True, capture_output=True)
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link_out), str(outside_dir)], check=True, capture_output=True)
    else:
        os.symlink(proj / ".git", link_git)
        os.symlink(outside_dir, link_out)

    try:
        for rel in ("src/innocent_git_dir/config", "src/innocent_ext_dir/leak.txt"):
            pol, _, src = permissions.evaluate_permission(
                "read_project_file", {"path": rel}, mode="project", session_id=sid, base_policy="auto"
            )
            assert pol == "deny" and src == "safety_guard", f"Link escape not blocked for {rel}: pol={pol}, src={src}"
            r_f = client.get("/api/harness/project/file", params={"session_id": sid, "path": rel})
            assert r_f.status_code in (400, 403)
            assert "CANARY_JUNC" not in r_f.text

        # Listing & searching root MUST NOT traverse into junction pointing to .git or outside_dir
        tree = client.get(f"/api/harness/project/tree?session_id={sid}").json()
        assert not any("innocent_git_dir" in f["path"] or "innocent_ext_dir" in f["path"] for f in tree["files"])
        srch = client.get(f"/api/harness/project/search?session_id={sid}&q=CANARY_JUNC").json()
        assert srch["matches"] == []
    finally:
        # Remove junctions cleanly so pytest tmp_path cleanup never touches targets
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "rmdir", str(link_git)], capture_output=True)
            subprocess.run(["cmd", "/c", "rmdir", str(link_out)], capture_output=True)
        else:
            link_git.unlink(missing_ok=True)
            link_out.unlink(missing_ok=True)

    # Seam 5: eval_suite offline deterministic cases >= 33 & 100% green including Ticket 16 cases
    report = asyncio.run(eval_suite.run_eval_suite(live=False))
    assert report["ok"] is True, report
    assert report["total"] >= 33
    case_ids = {c["id"] for c in report["cases"]}
    assert "project_mode_per_session_isolation" in case_ids
    assert "project_diff_approval_and_byte_rollback" in case_ids
    assert "project_sensitive_path_hard_wall" in case_ids


def test_slice5_ntfs_ads_and_command_hard_wall_plus_edit_tool_symmetry(client, tmp_path):
    """Slice 5: Windows NTFS Alternate Data Streams (e.g. .env::$DATA), trailing-dot/key
    command invocations, and is_project_edit_tool symmetry are 100% enforced even under allow_session.
    """
    seed.seed()
    proj = tmp_path / "proj_ads_wall"
    (proj / "src").mkdir(parents=True)
    (proj / "certs").mkdir(parents=True)
    (proj / ".git").mkdir(parents=True)
    (proj / ".env").write_bytes(b"CANARY_ADS_ENV=topsecret_1\n")
    (proj / "secrets.json").write_bytes(b'{"canary":"CANARY_ADS_JSON"}\n')
    (proj / "certs" / "server.key").write_bytes(b"CANARY_ADS_KEY\n")
    (proj / "certs" / "root.pem").write_bytes(b"CANARY_ADS_PEM\n")
    (proj / ".git" / "config").write_bytes(b"[core]\n\tcanary = CANARY_ADS_GIT\n")
    (proj / "src" / "safe.py").write_text("print('ok')\n", encoding="utf-8")

    sess = client.post("/api/chat/sessions", json={"title": "ADS 硬墙", "mode": "project"}).json()
    sid = sess["id"]
    assert client.put(
        "/api/harness/project",
        json={"session_id": sid, "root_path": str(proj), "teach_mode": "direct", "approval_tier": "allow_session"},
    ).status_code == 200
    permissions.grant_session(sid, "*")

    try:
        # 1. NTFS Alternate Data Streams must be 100% hard-blocked at permission & HTTP layers
        ads_paths = [
            ".env:$DATA",
            ".env::$DATA",
            ".ENV::$DATA",
            "secrets.json::$DATA",
            "certs/server.key:$DATA",
            "certs/root.pem::$DATA",
            ".git:$DATA",
            ".git/config:$DATA",
            "src/safe.py:hidden_stream",
        ]
        for ap in ads_paths:
            for tname in ("read_project_file", "edit_project_file", "write_project_file", "project_write_file"):
                pol, _, src = permissions.evaluate_permission(
                    tname, {"path": ap, "content": "HACK"}, mode="project", session_id=sid, base_policy="auto"
                )
                assert pol == "deny" and src == "safety_guard", f"{tname}({ap!r}) bypassed ADS wall: pol={pol}, src={src}"
            r_http = client.get("/api/harness/project/file", params={"session_id": sid, "path": ap})
            assert r_http.status_code in (400, 403), f"HTTP allowed ADS {ap!r}: {r_http.status_code}"
            assert "CANARY_ADS" not in r_http.text

        # 2. Shell commands targeting .env., ADS, id_rsa, id_ed25519, .netrc, .npmrc, .pypirc must hard-block
        for bad_cmd in (
            "type .env.",
            "type .env::$DATA",
            "cat id_rsa",
            "cat id_ed25519.pub",
            "type .netrc",
            "type .npmrc",
            "cat .pypirc",
        ):
            pol_c, _, src_c = permissions.evaluate_permission(
                "run_project_check", {"command": bad_cmd}, mode="project", session_id=sid, base_policy="auto"
            )
            assert pol_c == "deny" and src_c == "safety_guard", f"Command bypassed wall: {bad_cmd!r} -> {pol_c}/{src_c}"

        # 3. is_project_edit_tool symmetry across *_project_file & project_* variants
        for edit_tn in (
            "edit_project_file", "write_project_file", "patch_project_file", "delete_project_file",
            "project_write_file", "project_edit_file", "project_patch_file", "project_delete_file",
        ):
            assert permissions.is_project_edit_tool(edit_tn) is True, f"Expected edit tool: {edit_tn}"
        for non_edit_tn in ("read_project_file", "list_project_files", "search_project", "run_project_check"):
            assert permissions.is_project_edit_tool(non_edit_tn) is False, f"Unexpected edit tool: {non_edit_tn}"
    finally:
        permissions.clear_session_grants(sid)


def test_slice6_uploaded_project_isolation_mode_switch_toctou_and_presets_compat(client, tmp_path):
    """Slice 6: Uploaded projects live outside code_runner.workspace_root() (zero leak to
    practice tools); mode=='project' is single truth; diff approval checks TOCTOU SHA-256;
    rollback blocks sensitive-path overwrite; /api/harness/presets keeps 5-preset compat.
    """
    import json
    from app.harness import agent, checkpoints, code_runner

    seed.seed()

    # 1. Uploaded project must be physically isolated outside code_runner.workspace_root()
    sess_a = client.post("/api/chat/sessions", json={"title": "上传项目 A", "mode": "project"}).json()
    r_imp = client.post(
        "/api/harness/project/import",
        json={
            "session_id": sess_a["id"],
            "project_name": "secret_proj_a",
            "teach_mode": "co_build",
            "files": [{"path": "secret_proj_a/app.py", "content": "CANARY_IMPORT_A = 'isolated'\n"}],
        },
    )
    assert r_imp.status_code == 200 and r_imp.json()["bound"] is True
    imported_root = Path(r_imp.json()["project"]["root_path"]).resolve()
    ws_root = code_runner.workspace_root().resolve()
    assert not imported_root.is_relative_to(ws_root), f"Uploaded project leaked into workspace_root: {imported_root}"
    ws_files = client.get("/api/harness/workspace/files").json().get("files", [])
    assert not any("secret_proj_a" in str(f.get("path") or "") for f in ws_files)

    # 2. Single truth: chat session with forged settings.project_mode=True cannot access project tools,
    #    and switching project -> chat immediately clears project_mode + allow_session + session grants
    forged = sessions.create_session(
        "伪造设置普通会话",
        mode="chat",
        settings={"project_mode": True, "project_root": str(imported_root), "project_approval_tier": "allow_session"},
    )
    assert project_workspace.is_project_mode_session(forged) is False
    assert project_workspace.get_active_project(forged["id"]) is None
    pol_forged, _, _ = permissions.evaluate_permission(
        "read_project_file", {"path": "app.py"}, mode="chat", session_id=forged["id"], base_policy="auto"
    )
    assert pol_forged == "deny"

    project_workspace.set_session_approval_tier(sess_a["id"], "allow_session")
    permissions.grant_session(sess_a["id"], "edit_project_file(*)")
    updated_a = client.put(f"/api/chat/sessions/{sess_a['id']}", json={"mode": "chat"}).json()
    assert updated_a["mode"] == "chat"
    assert (updated_a.get("settings") or {}).get("project_mode") is not True
    assert (updated_a.get("settings") or {}).get("project_approval_tier") == "ask"
    assert permissions.list_session_grants(sess_a["id"]) == []
    pol_after_sw, _, _ = permissions.evaluate_permission(
        "read_project_file", {"path": "app.py"}, mode="chat", session_id=sess_a["id"], base_policy="auto"
    )
    assert pol_after_sw == "deny"

    # 3. Diff-approval TOCTOU guard: external disk edit before approval aborts write cleanly
    proj_t = _make_demo_project(tmp_path, "proj_toctou")
    main_fp = proj_t / "src" / "main.py"
    sess_t = client.post("/api/chat/sessions", json={"title": "TOCTOU", "mode": "project"}).json()
    assert client.put("/api/harness/project", json={"session_id": sess_t["id"], "root_path": str(proj_t)}).status_code == 200
    external_content = b"def add(a, b):\n    # external concurrent edit\n    return a - b  # bug\n"

    async def _run_toctou():
        evs = []
        run_id = None
        prompt = "/tool edit_project_file " + json.dumps(
            {"path": "src/main.py", "target": "    return a - b  # bug", "replacement": "    return a + b", "reason": "test toctou"},
            ensure_ascii=False,
        )
        async for ev in agent.run_turn(sess_t["id"], prompt):
            evs.append(ev)
            if ev.get("type") == "run":
                run_id = ev["run_id"]
            elif ev.get("type") == "permission":
                # Simulate external disk mutation while waiting for user approval
                main_fp.write_bytes(external_content)
                client.post(f"/api/chat/runs/{run_id}/approve", json={"call_id": ev["id"], "allow": True, "decision": "approve_once"})
        return evs

    evs_toctou = asyncio.run(_run_toctou())
    tr_toctou = next((e["result"] for e in evs_toctou if e["type"] == "tool_result"), "")
    assert "ERR_PROJECT_FILE_CONFLICT" in tr_toctou or "已被外部修改" in tr_toctou or "变更" in tr_toctou
    assert main_fp.read_bytes() == external_content

    # 4. Rollback safety guard: refuses to write to sensitive path (.env)
    env_fp = proj_t / ".env"
    env_fp.write_bytes(b"CANARY_KEEP_ENV=1\n")
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": "run_tampered_env_cp",
            "session_id": sess_t["id"],
            "kind": "project_file",
            "path": f"{env_fp.resolve()}||.env",
            "existed": 1,
            "before_content": "HACKED_ENV=0\n",
            "tool_name": "edit_project_file",
            "reverted": 0,
            "created": db.now(),
        },
    )
    rev_tampered = checkpoints.revert_run("run_tampered_env_cp")
    assert rev_tampered["ok"] is False
    assert env_fp.read_bytes() == b"CANARY_KEEP_ENV=1\n"

    # 5. /api/harness/presets backward-compat returns the 5 standard study presets by default
    presets_default = {p["id"] for p in client.get("/api/harness/presets").json()["presets"]}
    assert presets_default == {"chat", "tutor", "feynman", "quiz", "reading"}
    presets_all = {p["id"] for p in client.get("/api/harness/presets?include_project=true").json()["presets"]}
    assert "project" in presets_all





