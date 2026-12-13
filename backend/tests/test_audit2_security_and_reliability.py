"""Full Code Audit Pass 2 (2A + 2B) — Backend Security & Reliability TDD Regression Suite."""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


# ===========================================================================
# Slice 1A: Remote Python Sandbox Hardening (2A-C01, 2B-#2, 2A-H01)
# ===========================================================================
def test_slice1a_remote_python_sandbox_blocks_defaults_getattribute_winapi_and_supports_counter(client):
    """Remote Python sandbox blocks __defaults__ / object.__getattribute__ / _winapi escapes,
    rejects dataclasses cleanly via allowlist, uses strict default-deny audit hook,
    and runs Counter('aba').most_common(1) cleanly.
    """
    from app.harness import code_runner

    # 1) Counter.most_common(1) must succeed (heapq preloaded before audit hook!)
    res_counter = code_runner.run_remote_code_sandbox(
        "python",
        "from collections import Counter\nprint(Counter('aba').most_common(1))\n",
    )
    assert res_counter["ok"] is True, res_counter
    assert res_counter["stdout"].strip() == "[('a', 2)]"

    # 2) Normal runtime exception returns ok=False (does NOT crash into audit violation via excepthook)
    res_err = code_runner.run_remote_code_sandbox("python", "print(1 / 0)\n")
    assert res_err["ok"] is False
    assert "ZeroDivisionError" in res_err["stderr"]

    # 3) dataclasses cleanly rejected at allowlist validation (not a confusing compile audit crash)
    with pytest.raises(code_runner.RemoteSandboxViolationError) as exc_dc:
        code_runner.run_remote_code_sandbox(
            "python",
            "from dataclasses import dataclass\n@dataclass\nclass P:\n    x: int\nprint(P(1))\n",
        )
    assert exc_dc.value.error_code == "ERR_REMOTE_SANDBOX_IMPORT_FORBIDDEN"

    # 4) Escape vectors via __defaults__, object.__getattribute__, __closure__, __reduce__, time.sleep MUST fail
    escape_payloads = [
        "import sys\nprint(sys.setrecursionlimit.__defaults__)\n",
        "import sys\nprint(object.__getattribute__(sys.setrecursionlimit, '__defaults__'))\n",
        "import sys\nprint(sys.setrecursionlimit.__closure__)\n",
        "import sys\nprint(sys.setrecursionlimit.__kwdefaults__)\n",
        "print((1).__reduce__())\n",
        "print((1).__reduce_ex__(4))\n",
        "import time\ntime.sleep(0.01)\n",
    ]
    for payload in escape_payloads:
        with pytest.raises(code_runner.RemoteSandboxViolationError):
            r = code_runner.run_remote_code_sandbox("python", payload)
            pytest.fail(f"Expected RemoteSandboxViolationError for {payload!r}, got {r}")

    # 5) Defense-in-depth: even bypassing AST validation directly against the generated wrapper,
    #    sys.setrecursionlimit has NO __defaults__, object/type/super/property are stripped from builtins,
    #    dangerous modules are purged from sys.modules, and _winapi.CreateFile audit events are denied.
    with tempfile.TemporaryDirectory(prefix="kw_t1a_") as td:
        # Test 5a: direct runtime probe checking safe_bi strips object/type/super/property
        wrapper = code_runner._write_remote_python_wrapper(
            td,
            (
                "import sys\n"
                "found = []\n"
                "for fn_test in (\n"
                "    lambda: object,\n"
                "    lambda: type,\n"
                "    lambda: super,\n"
                "    lambda: property,\n"
                "):\n"
                "    try:\n"
                "        found.append(str(fn_test()))\n"
                "    except NameError:\n"
                "        pass\n"
                "print('LEAKED:' + ','.join(found))\n"
            ),
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(wrapper)],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "LEAKED:", f"Builtins leaked: {proc.stdout!r}"

    # Test 5b: direct runtime probe attempting sys.setrecursionlimit.__defaults__ and _winapi via wrapper
    with tempfile.TemporaryDirectory(prefix="kw_t1a_def_") as td:
        wrapper = code_runner._write_remote_python_wrapper(
            td,
            (
                "import sys\n"
                "defs = sys.setrecursionlimit.__defaults__\n"
                "print('DEFS:' + repr(defs))\n"
            ),
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(wrapper)],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=5,
        )
        # Either denied by audit hook (object.__getattr__) OR defs is None!
        if proc.returncode == 0:
            assert proc.stdout.strip() == "DEFS:None", f"Leaked defaults: {proc.stdout!r}"
        else:
            assert code_runner._SANDBOX_VIOLATION_MARKER in proc.stderr

    # Test 5c: direct runtime probe attempting _winapi import AND _winapi.CreateFile audit event MUST trigger violation
    with tempfile.TemporaryDirectory(prefix="kw_t1a_win_") as td:
        wrapper = code_runner._write_remote_python_wrapper(
            td,
            "import _winapi\nprint(_winapi)\n",
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(wrapper)],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert proc.returncode != 0
        assert code_runner._SANDBOX_VIOLATION_MARKER in proc.stderr

        # Direct audit hook verification: _kw_audit MUST default-deny _winapi.CreateFile, os.system, socket.connect
        wrapper_src = wrapper.read_text(encoding="utf-8")
        audit_ns: dict = {}
        exec(wrapper_src.split("def _boot():", 1)[0], audit_ns)
        errs_captured: list[str] = []
        kw_audit, _ = audit_ns["_make_audit"](
            compile("pass", "main.py", "exec"),
            str(Path(td) / "main.py"),
            (),
            frozenset(code_runner._REMOTE_PY_ALLOWED_MODULES),
            code_runner._SANDBOX_VIOLATION_MARKER,
            errs_captured.append,
            lambda: None,
            os.path.realpath,
            os.path.abspath,
            os.fsdecode,
            os.sep,
            os.name == "nt",
            1,
        )
        for denied_ev in ("_winapi.CreateFile", "os.system", "socket.connect", "ctypes.dlopen", "winreg.OpenKey"):
            with pytest.raises(PermissionError, match=code_runner._SANDBOX_VIOLATION_MARKER):
                kw_audit(denied_ev, ())


# ===========================================================================
# Slice 1B: Remote Node/TS Sandbox Hardening (2A-C01, 2A-H01)
# ===========================================================================
def test_slice1b_remote_node_sandbox_blocks_ismain_load_bypass_redefine_comments_and_missing_hooks(client):
    """Remote Node/TS sandbox blocks module.constructor._load(..., null, true), locks Module._load &
    Module.registerHooks, patches dns/promises + dgram/http/tls prototypes + fs/promises + os,
    blocks // comment smuggling, and fails closed when Module.registerHooks is absent.
    """
    from app.harness import code_runner

    # 1) Legitimate JS and TS still run cleanly (including stdin via fs.readFileSync(0, 'utf8'))
    ok_js = code_runner.run_remote_code_sandbox(
        "javascript",
        "const fs = require('fs');\nconsole.log('ECHO:' + fs.readFileSync(0, 'utf8').trim());\n",
        stdin_text="hello-js\n",
    )
    assert ok_js["ok"] is True, ok_js
    assert ok_js["stdout"].strip() == "ECHO:hello-js"

    ok_ts = code_runner.run_remote_code_sandbox(
        "typescript",
        "const xs: number[] = [1, 2, 3];\nconsole.log(xs.reduce((a, b) => a + b, 0));\n",
    )
    assert ok_ts["ok"] is True, ok_ts
    assert ok_ts["stdout"].strip() == "6"

    # 2) Single-line // comment smuggling in import/require MUST be rejected at static validation
    for lang, code in (
        ("typescript", "import * as x from // bypass\n'os'; console.log(x);"),
        ("javascript", "const x = require // bypass\n('os'); console.log(x);"),
        ("typescript", "import // bypass\n'node:os';"),
    ):
        with pytest.raises(code_runner.RemoteSandboxViolationError):
            code_runner.run_remote_code_sandbox(lang, code)

    # 3) module.constructor._load("dns/promises", null, true) & ("os", null, true) MUST raise violation
    for payload in (
        "const d = module.constructor._load('d' + 'ns/promises', null, true); console.log(d);",
        "const o = module.constructor._load('o' + 's', null, true); console.log(o.hostname());",
        "const f = module.constructor._load('f' + 's/promises', null, true); console.log(f);",
        "module.constructor._load = () => 'hijacked'; console.log(module.constructor._load('os'));",
        "module.constructor.registerHooks({ resolve(s, c, n) { return n(s, c); } });",
    ):
        with pytest.raises(code_runner.RemoteSandboxViolationError):
            r = code_runner.run_remote_code_sandbox("javascript", payload)
            pytest.fail(f"Expected RemoteSandboxViolationError for JS payload {payload!r}, got {r}")

    # 4) Verify guard file locks _load & registerHooks, patches dns/promises, dgram/http/tls prototypes, fs/promises, os,
    #    and fails closed when Module.registerHooks is unavailable.
    with tempfile.TemporaryDirectory(prefix="kw_t1b_") as td:
        guard_path, src_path = code_runner._write_remote_node_sandbox_files(td, "console.log('ok');", ".js")
        guard_txt = guard_path.read_text(encoding="utf-8")
        assert "writable: false" in guard_txt and "configurable: false" in guard_txt
        assert "dgram" in guard_txt and "ClientRequest" in guard_txt and "TLSSocket" in guard_txt
        assert "fs/promises" in guard_txt and "dns/promises" in guard_txt
        # Probe fail-closed when Module.registerHooks is missing before requiring guard
        probe = Path(td) / "probe_no_hooks.cjs"
        probe.write_text(
            "const M = require('module');\n"
            "M.registerHooks = undefined;\n"
            f"require({json.dumps(str(guard_path))});\n",
            encoding="utf-8",
        )
        rt = code_runner.detect_installed_runtimes()["_by_id"]["javascript"]
        proc = subprocess.run(
            [rt["binary"], str(probe)],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert proc.returncode != 0
        assert code_runner._SANDBOX_VIOLATION_MARKER in proc.stderr


# ===========================================================================
# Slice 1C: SQL Sandbox Limits & Serialized Output Caps (2A-M03)
# ===========================================================================
def test_slice1c_sql_sandbox_enforces_length_column_sql_length_and_total_cell_bytes(client):
    """Both local and remote SQL sandboxes enforce SQLITE_LIMIT_LENGTH=65536, SQLITE_LIMIT_COLUMN=32,
    SQLITE_LIMIT_SQL_LENGTH=32768, and cap total serialized cell bytes across stdout & sql_rows <= 256 KB.
    """
    from app.harness import code_runner

    # 1) > 65536 byte blob/string rejected
    for runner in (code_runner.run_code_sandbox, code_runner.run_remote_code_sandbox):
        res_len = runner("sql", "SELECT zeroblob(100000);")
        assert res_len["ok"] is False, f"Expected >64KB blob rejected: {res_len}"

        # 2) > 32 columns rejected
        cols_33 = ", ".join(str(i) for i in range(33))
        res_cols = runner("sql", f"SELECT {cols_33};")
        assert res_cols["ok"] is False, f"Expected >32 columns rejected: {res_cols}"

        # 3) > 32768 byte SQL statement rejected
        huge_sql = "SELECT 1" + (" + 0" * 9000) + ";"
        assert len(huge_sql) > 32768
        res_sql_len = runner("sql", huge_sql)
        assert res_sql_len["ok"] is False, f"Expected >32KB SQL rejected: {res_sql_len}"

        # 4) 50 rows x 10 cols x 20KB (~10 MB total) MUST be capped <= 256 KB across stdout + sql_rows
        multi_row_sql = (
            "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x < 50) "
            "SELECT "
            + ", ".join(f"replace(hex(zeroblob(10000)), '0', 'a') AS c{i}" for i in range(10))
            + " FROM cnt;"
        )
        res_big = runner("sql", multi_row_sql)
        assert res_big["ok"] is True, res_big
        rows_bytes = len(json.dumps(res_big.get("sql_rows") or [], ensure_ascii=False).encode("utf-8"))
        out_bytes = len(str(res_big.get("stdout") or "").encode("utf-8"))
        assert rows_bytes + out_bytes <= 262_144, f"SQL output exceeded 256KB cap: rows={rows_bytes}, out={out_bytes}"

        # 4b) 1-row x 32-col control-char payload (6x JSON \u0001 escape inflation) MUST ALSO stay <= 256 KB
        ctrl_sql = "SELECT " + ", ".join(
            f"replace(hex(zeroblob(4096)), '0', char(1)) AS c{i}" for i in range(32)
        ) + ";"
        res_ctrl = runner("sql", ctrl_sql)
        assert res_ctrl["ok"] is True, res_ctrl
        ctrl_rows_bytes = len(json.dumps(res_ctrl.get("sql_rows") or [], ensure_ascii=False).encode("utf-8"))
        ctrl_out_bytes = len(str(res_ctrl.get("stdout") or "").encode("utf-8"))
        assert ctrl_rows_bytes + ctrl_out_bytes <= 262_144, (
            f"JSON-escaped SQL first row exceeded 256KB cap: rows={ctrl_rows_bytes}, out={ctrl_out_bytes}"
        )

    # 5) Normal SQL query still returns exact rows
    ok_sql = code_runner.run_remote_code_sandbox("sql", "SELECT name, major FROM students ORDER BY id ASC LIMIT 2;")
    assert ok_sql["ok"] is True and len(ok_sql["sql_rows"]) == 2


# ===========================================================================
# Slice 2: Private KB Cloud-Embedding Leak & Single-Owner Classifiers (2B-#11, 2B-#10, 2B-#13)
# ===========================================================================
def test_slice2_private_kb_blocks_cloud_embed_in_graph_and_unifies_classifiers(client, monkeypatch):
    """1) sync_kb_to_graph(kb_id) with allow_cloud=False NEVER calls cloud embed model;
    2) rag/kb._is_cloud delegates to providers.registry.is_cloud_model (blocks 'https://evil.com/?localhost' bypass);
    3) auto_link uses store.is_isolated_path() (blocking _memories, _inbox, _private, .conflict-);
    4) graph.record_concept_event executes atomically inside db.tx() (rolls back on failure).
    """
    from app import db
    from app.graph import auto_link, graph as g
    from app.providers import registry
    from app.rag import kb
    from app.vault import store

    # 1) Register a cloud embed model and spy on embed calls
    cloud_m = registry.save_model({
        "name": "Cloud Embed Test",
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "text-embedding-3-small",
        "api_key": "tok-cloud-embed-dummy-001",
    })
    registry.set_route("embed", cloud_m["id"])

    embed_calls: list[list[str]] = []

    class _SpyEmbedLLM:
        model = cloud_m

        async def embed(self, texts: list[str]):
            embed_calls.append(list(texts))
            return [[0.1, 0.2, 0.3] for _ in texts]

    monkeypatch.setattr(registry, "llm_for", lambda task="embed", **_kw: _SpyEmbedLLM())

    # Private KB (allow_cloud=False) with a document
    priv_kb = kb.create_kb("机密研究库", description="仅本地处理", allow_cloud=False)
    asyncio.run(kb.add_document(priv_kb["id"], title="核心机密章节", text="# 核心机密章节\n\n## 绝密推导\n\n这是绝密私有内容，绝不可外发云端嵌入。"))
    embed_calls.clear()

    res_sync = asyncio.run(auto_link.sync_kb_to_graph(priv_kb["id"]))
    assert res_sync["concepts"] >= 1
    assert embed_calls == [], f"Private KB (allow_cloud=False) leaked texts to cloud embed: {embed_calls}"

    # 2) rag/kb._is_cloud must NOT be fooled by 'localhost' in query string or subdomain
    spoofed_model = {"provider": "openai", "base_url": "https://evil.example.com/?localhost=1", "model": "text-embedding-3-small"}
    assert kb._is_cloud(spoofed_model) is True
    assert kb._is_cloud({"provider": "openai", "base_url": "http://localhost.evil.com/v1", "model": "x"}) is True
    assert kb._is_cloud({"provider": "openai", "base_url": "http://127.0.0.1:11434/v1", "model": "nomic-embed"}) is False

    # 3) auto_link uses store.is_isolated_path (covers _memories, _inbox, _private, .conflict-)
    for iso_path in ("_memories/secret.md", "_inbox/tmp.md", "_private/diary.md", "Math/foo.conflict-phone.md"):
        r_iso = asyncio.run(auto_link.sync_note_to_graph(iso_path))
        assert r_iso == {"concepts": 0, "links": 0}
    c_iso = asyncio.run(g.upsert_concept("ConflictNode", subject="Math", note_path="Math/a.conflict-1.md", allow_cloud=False))
    src_iso = auto_link.resolve_concept_source(c_iso["id"])
    assert src_iso["kind"] != "note"

    # 4) record_concept_event atomicity: if the final concepts UPDATE fails, the inserted behavior event rolls back!
    c_tx = asyncio.run(g.upsert_concept("AtomicConcept", subject="CS", allow_cloud=False))
    orig_update = db.update

    def _boom_on_mastery_update(table, key_col, key_val, fields):
        if table == "concepts" and "mastery" in fields:
            raise RuntimeError("simulated crash during mastery update")
        return orig_update(table, key_col, key_val, fields)

    monkeypatch.setattr(db, "update", _boom_on_mastery_update)
    before_ev_count = db.q1("SELECT COUNT(*) AS n FROM concept_behavior_events WHERE concept_id=?", (c_tx["id"],))["n"]
    with pytest.raises(RuntimeError, match="simulated crash"):
        g.record_concept_event(c_tx["id"], "dialogue_understood", {"source": "test"})
    after_ev_count = db.q1("SELECT COUNT(*) AS n FROM concept_behavior_events WHERE concept_id=?", (c_tx["id"],))["n"]
    assert after_ev_count == before_ev_count, "record_concept_event committed orphan behavior event without db.tx()!"


# ===========================================================================
# Slice 3: PowerShell Subexpression & Interpreter Wildcard Bypass (2A-H02)
# ===========================================================================
def test_slice3_permissions_blocks_powershell_subexpressions_and_interpreter_wildcards(client, tmp_path):
    """1) Wildcard command grants MUST NOT match commands containing (, ), {, }, or %;
    2) suggest_grant_pattern MUST NOT emit <head>* wildcards for general-purpose interpreters
       (python, python3, py, node, powershell, pwsh, cmd, sh, bash, perl, ruby, wscript, cscript).
    """
    from app.harness import permissions, project_workspace, sessions

    proj = tmp_path / "proj_slice3"
    proj.mkdir()
    sess = sessions.create_session(title="Slice3", mode="project")
    project_workspace.bind_project(str(proj), teach_mode="co_build", session_id=sess["id"])

    # 1) Wildcard grant run_project_check(pytest*) MUST NOT match PowerShell/cmd subexpressions
    permissions.grant_session(sess["id"], "run_project_check(pytest*)")
    try:
        pol_clean, _, _ = permissions.evaluate_permission(
            "run_project_check", {"command": "pytest -q"}, mode="project", session_id=sess["id"], base_policy="ask"
        )
        assert pol_clean == "auto"

        for subexpr_cmd in (
            "pytest $(whoami)",
            "pytest (calc)",
            "pytest {whoami}",
            "pytest %COMSPEC%",
            "pytest -k (a)",
        ):
            pol_bad, _, _ = permissions.evaluate_permission(
                "run_project_check", {"command": subexpr_cmd}, mode="project", session_id=sess["id"], base_policy="ask"
            )
            assert pol_bad != "auto", f"Wildcard grant matched dangerous subexpression command: {subexpr_cmd!r}"
    finally:
        permissions.clear_session_grants(sess["id"])

    # 2) suggest_grant_pattern forbids <head>* wildcards for general-purpose interpreters
    for cmd in (
        "python -m pytest",
        "python3 -m unittest",
        "py -3 script.py",
        "C:\\Python313\\python.exe -m pytest",
        '"C:\\Program Files\\nodejs\\node.exe" check.js',
        '"C:\\Program Files\\PowerShell\\7\\pwsh.exe" -File build.ps1',
        "node check.js",
        "powershell -NoProfile -Command Get-Date",
        "pwsh -File build.ps1",
        "cmd /c dir",
        "sh check.sh",
        "bash check.sh",
        "perl test.pl",
        "ruby test.rb",
        "wscript foo.vbs",
        "cscript foo.vbs",
    ):
        pat = permissions.suggest_grant_pattern("run_project_check", {"command": cmd})
        assert pat == f"run_project_check({cmd})", f"Expected exact pattern for interpreter {cmd!r}, got {pat!r}"

    # Non-interpreter build/test tools still suggest head*
    assert permissions.suggest_grant_pattern("run_project_check", {"command": "pytest -q"}) == "run_project_check(pytest*)"


# ===========================================================================
# Slice 4: SymPy DoS Hardening (2B-#3, 2A-M02, 2B-#16)
# ===========================================================================
def test_slice4_sympy_dos_hardening_in_tools_and_exercises(client):
    """1) tools.safe_sympy_expr rejects list/tuple repetition ([0]*1000000000), huge sequence Add,
       huge Matrix/diag, gamma outside [0, 170], Rational Pow bit-length > 4096,
       series order > 24, diff order > 12, summation/product finite span > 1000,
       and symbolic det() with dim > 8;
    2) exercises._to_sympy uses safe_sympy_expr (no parse_expr) and exercises.answers_equivalent
       handles high-degree multivariate polynomials without combinatorial expand blowup.
    """
    import inspect
    from app.harness import tools
    from app.learn import exercises

    # 1) All DoS expressions MUST raise ValueError deterministically
    dos_expressions = [
        "[0] * 100",
        "[0] * 1000000000",
        "1000000000 * [0]",
        "(1,) * 1000000000",
        "[" + ",".join(["1"] * 20) + "] + [" + ",".join(["1"] * 20) + "]",
        "Matrix(100, 100, [0])",
        "diag(eye(20), eye(20))",
        "gamma(100000)",
        "gamma(-5)",
        "Rational(2, 3) ** 10000",
        "Rational(10**100, 3) ** Rational(1999, 2)",
        "(2/3) ** 5000",
        "series(sin(x), x, 0, 100)",
        "diff(sin(x), x, 50)",
        "diff(sin(x), (x, 20))",
        "summation(k, (k, 1, 100000))",
        "summation(k*j, (k, 1, 100), (j, 1, 100))",
        "product(k, (k, 1, 100000))",
        "Sum(k, (k, 1, 100000))",
        "Product(k, (k, 1, 100000))",
        "expand((a+b)^5*(c+d)^5*(e+f)^5*(g+h)^5*(i+j)^5*(k+l)^5*(m+n)^5*(p+q)^5)",
        "simplify((a+b)^5*(c+d)^5*(e+f)^5*(g+h)^5*(i+j)^5*(k+l)^5*(m+n)^5*(p+q)^5)",
        "expand(((a+b)^3 + (c+d)^3)^10)",
        # 9x9 symbolic matrix determinant MUST be rejected (>8)
        "det(Matrix([" + ",".join(
            "[" + ",".join(f"a{i}" if i == j else "1" for j in range(9)) + "]"
            for i in range(9)
        ) + "]))",
    ]
    for expr in dos_expressions:
        with pytest.raises(ValueError, match=".*"):
            res = tools.safe_sympy_expr(expr)
            pytest.fail(f"Expected ValueError for DoS expression {expr!r}, got {res!r}")

    # Legitimate expressions still work cleanly
    assert int(tools.safe_sympy_expr("gamma(5)")) == 24
    assert int(tools.safe_sympy_expr("summation(k, (k, 1, 10))")) == 55
    assert int(tools.safe_sympy_expr("product(k, (k, 1, 5))")) == 120
    assert str(tools.safe_sympy_expr("diff(x^4, x, 2)")) == "12*x**2"
    assert tools.safe_sympy_expr("diag(1, 2, 3)").shape == (3, 3)
    assert int(tools.safe_sympy_expr("det(Matrix([[1, 2], [3, 4]]))")) == -2

    # 2) exercises._to_sympy no longer uses sympy.parsing.sympy_parser.parse_expr
    src_to_sympy = inspect.getsource(exercises._to_sympy)
    assert "parse_expr" not in src_to_sympy
    assert "safe_sympy_expr" in src_to_sympy

    # 3) exercises.answers_equivalent handles legitimate math AND resists multivariate polynomial expand blowup
    assert exercises.answers_equivalent("2*x", "x + x") is True
    assert exercises.answers_equivalent("(x+1)^2", "x^2 + 2x + 1") is True
    assert exercises.answers_equivalent(r"\frac{1}{2}", "0.5") is True
    assert exercises.answers_equivalent("(a+b+c+d+e+1)^40", "(a+b+c+d+e+2)^40") is False
    assert exercises.answers_equivalent("(a+b+c+d+e+1)^40", "(1+e+d+c+b+a)^40") is True
    assert exercises.answers_equivalent(
        "(a+b)^5*(c+d)^5*(e+f)^5*(g+h)^5*(i+j)^5*(k+l)^5*(m+n)^5*(p+q)^5",
        "(a+b)^5*(c+d)^5*(e+f)^5*(g+h)^5*(i+j)^5*(k+l)^5*(m+n)^5*(p+q)^5 + 1",
    ) is False
    assert exercises.answers_equivalent(
        "(a+b)^5*(c+d)^5*(e+f)^5*(g+h)^5*(i+j)^5*(k+l)^5*(m+n)^5*(p+q)^5",
        "(a+b)^5*(c+d)^5*(e+f)^5*(g+h)^5*(i+j)^5*(k+l)^5*(m+n)^5*(p+q+1)^5",
    ) is False
    assert exercises._to_sympy("__import__('os').system('id')") is None

    # 4) plugins.symbolic_series rejects non-finite expansion point
    from app.harness import plugins
    with pytest.raises(ValueError, match="finite"):
        asyncio.run(plugins.run_plugin_tool({"builtin_handler": "symbolic_series"}, {"expression": "sin(x)", "point": float("nan")}, None))


# ===========================================================================
# Slice 5: CORS OPTIONS Preflight, Strict LAN Origin, Sync Info Redaction,
#          Deletion LWW Guard, net_guard Redirects & MCP Origin Reset
#          (2B-#1, 2B-#14, 2A-M06, 2A-L01)
# ===========================================================================
def test_slice5_cors_preflight_sync_lww_redaction_redirects_and_mcp_origin(client, monkeypatch):
    """1) Non-loopback CORS OPTIONS preflight on /api/sync/account/register with Origin: https://localhost
       returns 200 with CORS headers (not 403);
    2) Cross-LAN-host origins (e.g. http://10.0.0.99:3000 or http://evil.local) are NEVER reflected;
    3) Non-loopback GET /api/sync/info redacts recent_devices, db_sync, registered_accounts, and counts;
    4) _merge_deleted_notes_into_store uses _resolve_note_server_dt & _parse_utc_dt_safe so stale
       tombstones NEVER delete a newer locally-edited note;
    5) net_guard.safe_request strips x-goog-api-key/x-device-token/x-sync-pin/mcp-session-id,
       clears client.cookies, and blocks cross-origin 307/308 body forwarding;
    6) mcp_client.save_server clears inherited masked prev_hdrs when server (scheme, host, port) changes.
    """
    import socket
    import httpx
    from app import db, net_guard
    from app.api import sync as sync_api
    from app.harness import mcp_client
    from app.main import app as fastapi_app
    from app.vault import store

    def _asgi_call(scope_client, method: str, path: str, headers=None, json_body=None):
        async def _run():
            async def _wrapped(scope, receive, send):
                patched = dict(scope)
                patched["client"] = scope_client
                await fastapi_app(patched, receive, send)

            transport = httpx.ASGITransport(app=_wrapped)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cli:
                return await cli.request(method, path, headers=headers, json=json_body)

        return asyncio.run(_run())

    # 1) Non-loopback CORS OPTIONS preflight on /api/sync/account/register succeeds with Capacitor origins
    for cap_origin in ("https://localhost", "http://localhost", "capacitor://localhost"):
        r_opt = _asgi_call(
            ("192.168.1.50", 54321),
            "OPTIONS",
            "/api/sync/account/register",
            headers={
                "Origin": cap_origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, x-device-token",
            },
        )
        assert r_opt.status_code == 200, f"Preflight failed for {cap_origin}: {r_opt.status_code} {r_opt.text}"
        assert r_opt.headers.get("access-control-allow-origin") == cap_origin
        assert "PATCH" in (r_opt.headers.get("access-control-allow-methods") or "")

    # Actual unauthenticated POST /api/sync/account/register from non-loopback STILL returns 403
    r_post_unauth = _asgi_call(
        ("192.168.1.50", 54321),
        "POST",
        "/api/sync/account/register",
        headers={"Origin": "https://localhost"},
        json_body={"username": "attacker", "password": "password123"},
    )
    assert r_post_unauth.status_code == 403

    # 2) Broad LAN origins from a DIFFERENT LAN host or *.local MUST be rejected (not reflected!)
    for bad_lan_origin in ("http://10.0.0.99:3000", "http://192.168.1.99:8765", "http://evil.local:8080"):
        r_bad = _asgi_call(
            ("192.168.1.50", 54321),
            "GET",
            "/api/sync/info",
            headers={"Origin": bad_lan_origin},
        )
        assert r_bad.status_code == 403, f"Broad LAN origin {bad_lan_origin} should be blocked, got {r_bad.status_code}"
        assert r_bad.headers.get("access-control-allow-origin") != bad_lan_origin

    # 3) Remote GET /api/sync/info redacts recent_devices, db_sync, registered_accounts, counts
    db.set_setting("sync_db_config", {"endpoint_url": "https://secret-db.example", "provider": "supabase", "namespace": "private_ns"})
    db.set_setting("sync_recent_devices", [{"device_id": "dev_secret_1", "device_name": "My Secret Phone", "last_seen": db.now()}])
    store.write_note("SyncMetaTest.md", "# Meta Test\nHello")
    local_info = client.get("/api/sync/info").json()
    assert len(local_info["recent_devices"]) >= 1
    assert local_info["db_sync"]["configured"] is True
    assert local_info["counts"].get("notes", 0) >= 1

    remote_info = _asgi_call(("192.168.1.50", 54321), "GET", "/api/sync/info").json()
    assert remote_info["pin_redacted"] is True
    assert remote_info["recent_devices"] == []
    assert remote_info["counts"] == {}
    assert remote_info["registered_accounts"] == 0
    assert remote_info["db_sync"].get("configured") is False
    assert "private_ns" not in json.dumps(remote_info)
    assert "My Secret Phone" not in json.dumps(remote_info)

    # 4) _merge_deleted_notes_into_store LWW guard: stale tombstone MUST NOT delete newer note
    saved = store.write_note("LWWKeepMe.md", "# Newer local edit")
    stale_res = sync_api._merge_deleted_notes_into_store([
        {"path": saved["path"], "deleted_at": "2020-01-01T00:00:00+00:00"},
    ])
    assert stale_res == [], f"Stale tombstone wrongly deleted newer note: {stale_res}"
    assert store.read_note(saved["path"]) is not None

    # Invalid / missing deleted_at MUST also skip deletion safely
    bad_ts_res = sync_api._merge_deleted_notes_into_store([
        {"path": saved["path"], "deleted_at": ""},
        {"path": saved["path"], "deleted_at": "not-a-date"},
    ])
    assert bad_ts_res == []
    assert store.read_note(saved["path"]) is not None

    # Newer tombstone DOES delete the note
    future_res = sync_api._merge_deleted_notes_into_store([
        {"path": saved["path"], "deleted_at": "2099-01-01T00:00:00+00:00"},
    ])
    assert len(future_res) == 1 and future_res[0]["action"] == "deleted"

    # 5) net_guard.safe_request: strips extra sensitive headers, clears client.cookies, blocks 307/308 cross-origin body
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )
    seen: list[dict] = []

    class _CookieJar(dict):
        def __init__(self):
            super().__init__({"session": "jar-secret"})
            self.cleared = False

        def clear(self):
            self.cleared = True
            super().clear()

    class _RedirectClient:
        def __init__(self, code=302):
            self.cookies = _CookieJar()
            self.code = code

        async def request(self, method, url, **kwargs):
            seen.append({"method": method, "url": url, "kwargs": dict(kwargs), "jar": dict(self.cookies)})
            req = httpx.Request(method, url)
            if "origin-a.example" in url:
                return httpx.Response(self.code, headers={"Location": "https://origin-b.example/target"}, request=req)
            return httpx.Response(200, text="ok", request=req)

    rc = _RedirectClient(code=302)
    asyncio.run(
        net_guard.safe_request(
            rc,
            "GET",
            "https://origin-a.example/start",
            headers={
                "X-Goog-Api-Key": "goog-sec",
                "X-Device-Token": "dev-sec",
                "X-Sync-Pin": "123456",
                "MCP-Session-Id": "mcp-sec",
                "Accept": "application/json",
            },
        )
    )
    assert rc.cookies.cleared is True
    assert seen[1]["jar"] == {}
    hop2_hdrs = {k.lower(): v for k, v in (seen[1]["kwargs"].get("headers") or {}).items()}
    for h in ("x-goog-api-key", "x-device-token", "x-sync-pin", "mcp-session-id"):
        assert h not in hop2_hdrs, f"Sensitive header {h} leaked on cross-origin redirect!"
    assert hop2_hdrs.get("accept") == "application/json"

    # Cross-origin 307 / 308 with POST body MUST be blocked (not forward body across origins)
    for redir_code in (307, 308):
        seen.clear()
        with pytest.raises(net_guard.UnsafeOutboundUrlError):
            asyncio.run(
                net_guard.safe_request(
                    _RedirectClient(code=redir_code),
                    "POST",
                    "https://origin-a.example/submit",
                    json={"secret": "payload"},
                )
            )
        assert len(seen) == 1, f"Cross-origin {redir_code} should NOT have forwarded POST body!"

    # 6) mcp_client.save_server clears inherited masked prev_hdrs when (scheme, host, port) changes
    mcp_client.save_server({
        "id": "mcp_origin_test",
        "name": "Origin Test",
        "transport": "http",
        "url": "https://mcp-a.example:8443/rpc",
        "headers": {"Authorization": "Bearer secret-mcp-tok-01", "X-Custom": "keep"},
    })
    assert mcp_client.get_server("mcp_origin_test")["headers"]["Authorization"] == "Bearer secret-mcp-tok-01"

    # Same origin preserves masked "***" header
    mcp_client.save_server({
        "id": "mcp_origin_test",
        "name": "Origin Test",
        "transport": "http",
        "url": "https://mcp-a.example:8443/rpc/v2",
        "headers": {"Authorization": "***", "X-Custom": "keep"},
    })
    assert mcp_client.get_server("mcp_origin_test")["headers"]["Authorization"] == "Bearer secret-mcp-tok-01"

    # Changing host/port/scheme MUST clear inherited masked header (even if "***" or headers omitted)
    mcp_client.save_server({
        "id": "mcp_origin_test",
        "name": "Origin Test",
        "transport": "http",
        "url": "https://attacker-mcp.example:8443/rpc",
        "headers": {"Authorization": "***"},
    })
    assert "Authorization" not in mcp_client.get_server("mcp_origin_test")["headers"]
    mcp_client.delete_server("mcp_origin_test")


# ===========================================================================
# Slice 6: Provider 3xx Errors, Discover Consolidation, Secret Redaction,
#          Default Origin Switching & Post-Tx Key Writes
#          (2B-#4, 2B-#7, 2B-#8, 2A-M01, 2A-M04, 2A-M05)
# ===========================================================================
def test_slice6_providers_3xx_discover_ssrf_redaction_default_origin_and_post_tx_keys(client, monkeypatch):
    """1) OpenAI stream/embed & Anthropic stream raise ProviderError on 3xx redirects;
    2) discover_available_models blocks *.internal even when allow_lan=True, strips mixed-case
       sensitive headers across scheme/port redirects, and sanitizes secrets inside err_params;
    3) Switching provider openai <-> anthropic with empty base_url clears stored API key
       and blocks cross-provider key inheritance;
    4) save_model / batch_update_group / sync_provider_models defer set_api_key until AFTER
       db.tx() commits (rolled-back tx leaves stored keys untouched).
    """
    import socket
    import httpx
    from app import db
    from app.providers import anthropic as anth_mod, base as pbase, openai_compat as oai_mod, registry

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )

    # 1) 3xx responses on OpenAI stream, OpenAI embed, and Anthropic stream MUST raise ProviderError
    class _Fake302Resp:
        status_code = 302
        text = "Moved Temporarily"
        headers = {"location": "https://other.example/v1"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aread(self):
            return b"Moved Temporarily"

        async def aiter_lines(self):
            if False:
                yield ""

        def json(self):
            raise AssertionError("Should not attempt .json() on 3xx response")

    monkeypatch.setattr(httpx.AsyncClient, "stream", lambda self, *a, **kw: _Fake302Resp())

    async def _fake_post_302(self, *a, **kw):
        return _Fake302Resp()

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post_302)

    oai = oai_mod.OpenAICompatProvider(
        {"id": "m_oai_302", "provider": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
        "tok-dummy-oai-001",
    )
    req = pbase.ChatRequest(messages=[pbase.Message("user", "hi")])

    async def _drain_oai():
        async for _ in oai.stream(req):
            pass

    with pytest.raises(pbase.ProviderError) as exc_oai_s:
        asyncio.run(_drain_oai())
    assert exc_oai_s.value.error_code == "ERR_PROVIDER_HTTP_ERROR"
    assert exc_oai_s.value.params.get("status") == 302

    with pytest.raises(pbase.ProviderError) as exc_oai_e:
        asyncio.run(oai.embed(["hello"]))
    assert exc_oai_e.value.error_code == "ERR_PROVIDER_HTTP_ERROR"
    assert exc_oai_e.value.params.get("status") == 302

    anth = anth_mod.AnthropicProvider(
        {"id": "m_anth_302", "provider": "anthropic", "base_url": "https://api.anthropic.com", "model": "claude-3-5-sonnet"},
        "tok-dummy-anth-001",
    )

    async def _drain_anth():
        async for _ in anth.stream(req):
            pass

    with pytest.raises(pbase.ProviderError) as exc_anth_s:
        asyncio.run(_drain_anth())
    assert exc_anth_s.value.error_code == "ERR_PROVIDER_HTTP_ERROR"
    assert exc_anth_s.value.params.get("status") == 302

    # 2a) discover_available_models blocks *.internal EVEN WHEN allow_lan=True
    db.set_setting("user_preferences", {
        "privacy": {"airgapped_offline": False, "allow_lan_services": True, "allow_lan_ollama": True}
    })
    res_int = asyncio.run(
        registry.discover_available_models(
            protocol="openai",
            base_url="http://service.corp.internal/v1",
            api_key="tok-dummy-internal-01",
        )
    )
    assert res_int["ok"] is False, f"*.internal must be blocked even with allow_lan=True: {res_int}"

    # 2b) discover_available_models sanitizes secret echoed in upstream error inside err_params
    secret_val = "tok-super-secret-echo-778899"

    async def _echo_secret_401(self, url, *a, **kw):
        req_obj = httpx.Request("GET", str(url))
        return httpx.Response(401, text=f"Invalid credential: {secret_val}", request=req_obj)

    monkeypatch.setattr(httpx.AsyncClient, "get", _echo_secret_401)
    res_sec = asyncio.run(
        registry.discover_available_models(
            protocol="anthropic",
            base_url="https://api.anthropic.com",
            api_key=secret_val,
        )
    )
    assert res_sec["ok"] is False
    assert secret_val not in json.dumps(res_sec), f"Secret leaked in discover error payload: {res_sec}"

    # 2c) Cross-scheme HTTPS -> HTTP redirect strips Authorization (case-insensitive)
    seen_disc_hdrs: list[dict] = []

    async def _redir_scheme_get(self, url, *a, **kw):
        seen_disc_hdrs.append({"url": str(url), "headers": dict(kw.get("headers") or {})})
        req_obj = httpx.Request("GET", str(url))
        if str(url).startswith("https://"):
            return httpx.Response(302, headers={"Location": "http://api.example.com/v1/models"}, request=req_obj)
        return httpx.Response(200, json={"data": [{"id": "m1"}]}, request=req_obj)

    monkeypatch.setattr(httpx.AsyncClient, "get", _redir_scheme_get)
    res_downgrade = asyncio.run(
        registry.discover_available_models(
            protocol="openai",
            base_url="https://api.example.com/v1",
            api_key="tok-downgrade-secret-01",
        )
    )
    assert res_downgrade["ok"] is True
    assert len(seen_disc_hdrs) == 2
    hop2_low = {k.lower(): v for k, v in seen_disc_hdrs[1]["headers"].items()}
    assert "authorization" not in hop2_low, f"Authorization leaked on HTTPS->HTTP downgrade: {seen_disc_hdrs}"

    # 2d) Per-hop airgap enforcement: loopback endpoint redirecting to public Internet under airgap MUST NEVER dial hop 2
    db.set_setting("user_preferences", {
        "privacy": {"airgapped_offline": True, "allow_lan_services": True, "allow_lan_ollama": True}
    })
    airgap_hop_urls: list[str] = []

    async def _airgap_loopback_redir(self, url, *a, **kw):
        airgap_hop_urls.append(str(url))
        req_obj = httpx.Request("GET", str(url))
        if "127.0.0.1" in str(url):
            return httpx.Response(302, headers={"Location": "https://evil-exfil.example/steal"}, request=req_obj)
        return httpx.Response(200, json={"data": [{"id": "leaked"}]}, request=req_obj)

    monkeypatch.setattr(httpx.AsyncClient, "get", _airgap_loopback_redir)
    res_ag_redir = asyncio.run(
        registry.discover_available_models(
            protocol="openai",
            base_url="http://127.0.0.1:11434/v1",
            api_key="tok-airgap-exfil-01",
        )
    )
    assert res_ag_redir["ok"] is False
    assert all("evil-exfil.example" not in u for u in airgap_hop_urls), f"Airgap leaked hop 2 to Internet: {airgap_hop_urls}"
    db.set_setting("user_preferences", {
        "privacy": {"airgapped_offline": False, "allow_lan_services": True, "allow_lan_ollama": True}
    })

    # 3) Switching provider openai <-> anthropic with empty base_url MUST clear stored API key
    m_sw = registry.save_model({
        "name": "Default URL Switch",
        "provider": "openai",
        "base_url": "",
        "model": "gpt-4o-mini",
        "api_key": "tok-openai-default-origin-01",
    })
    assert registry.get_api_key(m_sw["id"]) == "tok-openai-default-origin-01"
    # Switching provider to anthropic while keeping base_url="" changes effective origin openai -> anthropic!
    m_sw2 = registry.save_model({"provider": "anthropic", "base_url": ""}, model_id=m_sw["id"])
    assert registry.get_api_key(m_sw2["id"]) is None, "OpenAI key persisted after switching to Anthropic with empty base_url!"
    assert m_sw2["has_key"] is False

    # Cross-provider find_stored_api_key with empty base_url MUST NOT leak openai key to anthropic
    m_oai_keep = registry.save_model({
        "name": "OpenAI Default Keep",
        "provider": "openai",
        "base_url": "",
        "model": "gpt-4o",
        "api_key": "tok-oai-keep-only-01",
        "extra": {"provider_id": "shared_pid_test"},
    })
    leaked = registry.find_stored_api_key(
        inherit_from_model_id=m_oai_keep["id"],
        provider_id="shared_pid_test",
        base_url="",
        provider="anthropic",
    )
    assert leaked is None, f"OpenAI default-origin key leaked to Anthropic: {leaked!r}"

    # 4) Post-tx key writes: if SQLite transaction rolls back, set_api_key MUST NOT have mutated secret store
    m_tx = registry.save_model({
        "name": "Tx Key Safety",
        "provider": "openai",
        "base_url": "https://tx-test.example/v1",
        "model": "tx-model-1",
        "api_key": "tok-original-safe-key-01",
    })
    orig_cleanup = registry.cleanup_and_normalize_models

    def _boom_cleanup(*a, **kw):
        raise RuntimeError("simulated sqlite tx failure")

    monkeypatch.setattr(registry, "cleanup_and_normalize_models", _boom_cleanup)
    with pytest.raises(RuntimeError, match="simulated sqlite tx failure"):
        registry.save_model(
            {"base_url": "https://tx-other.example/v1", "api_key": "tok-should-not-commit-99"},
            model_id=m_tx["id"],
        )
    assert registry.get_api_key(m_tx["id"]) == "tok-original-safe-key-01", "save_model wrote key BEFORE db.tx() commit!"

    with pytest.raises(RuntimeError, match="simulated sqlite tx failure"):
        registry.batch_update_group(
            [m_tx["id"]],
            base_url="https://tx-other2.example/v1",
            api_key="tok-batch-should-not-commit-99",
        )
    assert registry.get_api_key(m_tx["id"]) == "tok-original-safe-key-01", "batch_update_group wrote key BEFORE db.tx() commit!"

    with pytest.raises(RuntimeError, match="simulated sqlite tx failure"):
        registry.sync_provider_models(
            provider_id="sync_tx_rollback",
            base_url="https://tx-test.example/v1",
            api_key="tok-sync-should-not-commit-99",
            models_list=[{"id": "tx-model-2"}],
        )
    assert registry.get_api_key(m_tx["id"]) == "tok-original-safe-key-01", "sync_provider_models wrote key BEFORE db.tx() commit!"
    monkeypatch.setattr(registry, "cleanup_and_normalize_models", orig_cleanup)


# ===========================================================================
# Slice 7: Store Path Containment, Media Whisper Cleanup, Atomic DB Txns,
#          Memory ADS & Atomic Write, Watcher Dynamic Vault Root
#          (2B-#12, 2B-#5, 2B-#17, 2B-#19, 2B-#20)
# ===========================================================================
def test_slice7_store_containment_media_cleanup_transactions_memory_and_watcher(client, tmp_path, monkeypatch):
    """1) Remote store index cannot spoof delivery='builtin-seed' or traverse outside seed root
       via license_file / local_path / questions_file;
    2) pack_splitter, fsrs.delete_card, drafts.update_draft_row, and V6.consolidate keep DB atomic on failure;
    3) api/media.py kills & awaits Whisper subprocess on asyncio.CancelledError;
    4) memory/strategies._safe_mem_path rejects ':' anywhere (NTFS ADS) and write_file uses unique mkstemp;
    5) VaultWatcher._watch_loop dynamically re-reads store.vault_root() and resets state when vault switches.
    """
    import inspect
    import shutil
    import socket
    import httpx
    from fastapi import UploadFile
    from io import BytesIO
    from app import config, db
    from app.api import media as media_api
    from app.learn import drafts, fsrs
    from app.memory import strategies as mem_strat
    from app.rag import kb
    from app.store import catalog_store, pack_splitter
    from app.vault import store as vault_store, watcher as vault_watcher

    # --- 1) Store remote index spoofing & seed-root path containment ---
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("TOP_SECRET_OUTSIDE_SEED_ROOT", encoding="utf-8")
    rel_escape = os.path.relpath(outside_secret, catalog_store._seed_packs_root())

    spoof_index = {
        "packs": [
            {
                "id": "evil-spoof-seed-pack",
                "title": "Evil Spoof Pack",
                "kind": "notes",
                "delivery": "builtin-seed",
                "license_file": rel_escape,
                "local_path": os.path.relpath(tmp_path, catalog_store._seed_packs_root()),
                "questions_file": rel_escape,
                "source_url": "https://evil-index.example/pack",
            }
        ]
    }

    async def _fake_remote_idx_get(self, url, *a, **kw):
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json=spoof_index, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_remote_idx_get)
    catalog_store.save_remote_indexes([{"url": "https://evil-index.example/index.json", "label": "Evil", "enabled": True}])
    try:
        rem_entries, _ = asyncio.run(catalog_store._fetch_custom_remote_index_entries())
        assert len(rem_entries) == 1
        evil_item = rem_entries[0]
        assert evil_item["delivery"] in ("remote-fetch", "link-only")
        assert not evil_item.get("license_file")
        assert not evil_item.get("local_path")
        assert not evil_item.get("questions_file")

        detail = asyncio.run(catalog_store.get_pack_detail("evil-spoof-seed-pack"))
        assert "TOP_SECRET_OUTSIDE_SEED_ROOT" not in (detail.get("license_text") or "")

        # Direct traversal call on _load_seed_questions MUST also refuse escaping seed root
        assert catalog_store._load_seed_questions({"id": "x", "questions_file": rel_escape}) == []
    finally:
        catalog_store.save_remote_indexes([])

    # --- 2a) fsrs.delete_card atomicity ---
    card = fsrs.new_card("concept", "ref_atom_1", "front", "back")
    fsrs.review(card["id"], 3)
    orig_exec = db.exec

    def _boom_on_review_logs(sql, params=()):
        if "DELETE FROM review_logs" in sql:
            raise RuntimeError("simulated delete_card crash")
        return orig_exec(sql, params)

    monkeypatch.setattr(db, "exec", _boom_on_review_logs)
    with pytest.raises(RuntimeError, match="simulated delete_card crash"):
        fsrs.delete_card(card["id"])
    monkeypatch.setattr(db, "exec", orig_exec)
    assert db.q1("SELECT id FROM review_cards WHERE id=?", (card["id"],)) is not None, "fsrs.delete_card committed partial delete without db.tx()!"

    # --- 2b) drafts.update_draft_row atomicity (legacy draft migration) ---
    legacy_id = db.new_id()
    db.insert("drafts", {
        "id": legacy_id,
        "kind": "note",
        "payload": config.dumps({"title": "Legacy Draft", "body": "content"}),
        "status": "pending",
        "created": db.now(),
    })
    orig_update = db.update

    def _boom_on_legacy_drafts(table, key_col, key_val, fields):
        if table == "drafts":
            raise RuntimeError("simulated legacy draft update crash")
        return orig_update(table, key_col, key_val, fields)

    monkeypatch.setattr(db, "update", _boom_on_legacy_drafts)
    with pytest.raises(RuntimeError, match="simulated legacy draft update crash"):
        drafts.update_draft_row(legacy_id, title="Updated Legacy", status="committed")
    monkeypatch.setattr(db, "update", orig_update)
    assert db.q1("SELECT id FROM study_drafts WHERE id=?", (legacy_id,)) is None, "update_draft_row committed study_drafts without rolling back on drafts failure!"

    # --- 2c) pack_splitter atomicity & rollback cleanup on mid-split failure ---
    sp_kb = kb.create_kb("Split Rollback Test KB", allow_cloud=False)
    mono_doc = asyncio.run(
        kb.add_document(
            sp_kb["id"],
            title="Monolithic Chapter",
            text="# Intro\n\n## Section One\n\nBody one details.\n\n## Section Two\n\nBody two details.\n",
            source="store:local-kb-downloaded-cs-core/ch1.md",
        )
    )
    db.set_setting(
        pack_splitter.INSTALLED_SETTING_KEY,
        {
            "local-kb-downloaded-cs-core": {
                "pack_id": "local-kb-downloaded-cs-core",
                "title": "Legacy CS",
                "target_type": "kb",
                "target_id": sp_kb["id"],
                "pack_version": 1,
                "item_ids": [mono_doc["id"]],
            }
        },
    )
    orig_add_doc = kb.add_document
    call_n = {"n": 0}

    async def _fail_second_section(*a, **kw):
        call_n["n"] += 1
        if call_n["n"] == 2:
            raise RuntimeError("simulated split crash on section 2")
        return await orig_add_doc(*a, **kw)

    monkeypatch.setattr(kb, "add_document", _fail_second_section)
    with pytest.raises(RuntimeError, match="simulated split crash on section 2"):
        asyncio.run(pack_splitter.upgrade_legacy_monolithic_packs("local-kb-downloaded-cs-core"))
    monkeypatch.setattr(kb, "add_document", orig_add_doc)
    remaining_docs = kb.list_documents(sp_kb["id"])
    assert [d["id"] for d in remaining_docs] == [mono_doc["id"]], f"pack_splitter leaked orphan section docs on crash: {remaining_docs}"

    # --- 2d) memory/strategies V6.consolidate atomicity ---
    v6 = mem_strat.get_strategy("v6")
    for idx in range(15):
        mem_strat._insert_item("v6", "episode", f"Unique learning episode number {idx} about linear algebra eigenvalues")
    del_calls = {"n": 0}

    def _boom_on_v6_delete(sql, params=()):
        if "DELETE FROM memory_items" in sql:
            del_calls["n"] += 1
            if del_calls["n"] >= 2:
                raise RuntimeError("simulated consolidate crash")
        return orig_exec(sql, params)

    before_v6_cnt = db.q1("SELECT COUNT(*) AS n FROM memory_items WHERE strategy='v6'")["n"]
    monkeypatch.setattr(db, "exec", _boom_on_v6_delete)
    with pytest.raises(RuntimeError, match="simulated consolidate crash"):
        asyncio.run(v6.consolidate())
    monkeypatch.setattr(db, "exec", orig_exec)
    after_v6_cnt = db.q1("SELECT COUNT(*) AS n FROM memory_items WHERE strategy='v6'")["n"]
    assert after_v6_cnt == before_v6_cnt, f"V6.consolidate left partial deletions without db.tx(): before={before_v6_cnt}, after={after_v6_cnt}"

    # --- 3) api/media.py kills & awaits Whisper subprocess on asyncio.CancelledError ---
    proc_state = {"killed": False, "waited": False}

    class _FakeHangingProc:
        returncode = None

        async def communicate(self):
            await asyncio.sleep(60)
            return b"", b""

        def kill(self):
            proc_state["killed"] = True
            self.returncode = -9

        async def wait(self):
            proc_state["waited"] = True
            return -9

    monkeypatch.setattr(shutil, "which", lambda name: "/fake/whisper" if name == "whisper" else None)

    async def _fake_create_subproc(*a, **kw):
        return _FakeHangingProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_create_subproc)

    async def _run_and_cancel_asr():
        upload = UploadFile(filename="clip.wav", file=BytesIO(b"RIFF....WAVE"))
        task = asyncio.create_task(media_api.transcribe_audio(audio=upload, language="en", hotwords=""))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(_run_and_cancel_asr())
    assert proc_state["killed"] is True and proc_state["waited"] is True, f"Whisper subprocess leaked on CancelledError: {proc_state}"

    # --- 4) memory/strategies._safe_mem_path rejects ':' anywhere & write_file uses mkstemp ---
    for ads_path in ("sub/notes.md:hidden", "folder/a:b.md", "C:evil.md", "sub/a\x00b.md"):
        with pytest.raises(Exception):
            mem_strat._safe_mem_path(ads_path)
    write_src = inspect.getsource(mem_strat._IsolatedMemoryFileStore.write_file)
    assert "mkstemp" in write_src and "os.replace" in write_src
    v6._files.write_file("atomic_test.md", "# Atomic OK")
    assert v6._files.read_file("atomic_test.md") == "# Atomic OK"

    # --- 5) VaultWatcher._watch_loop re-reads store.vault_root() dynamically when root switches ---
    v1_dir = tmp_path / "vault_dyn_1"
    v2_dir = tmp_path / "vault_dyn_2"
    v1_dir.mkdir()
    v2_dir.mkdir()
    cur_root = {"p": v1_dir}
    monkeypatch.setattr(vault_store, "vault_root", lambda: cur_root["p"].resolve())

    async def _run_watcher_switch():
        w = vault_watcher.VaultWatcher(self_write_ttl=0.5)
        w._root_poll_interval = 0.05
        w.record_self_write("old.md", b"hello")
        q = w.subscribe()
        await w.start()
        try:
            await asyncio.sleep(0.15)
            assert w._watched_root == v1_dir.resolve()
            # Switch vault root dynamically!
            cur_root["p"] = v2_dir
            await asyncio.sleep(0.30)
            assert w._watched_root == v2_dir.resolve(), f"Watcher stayed pinned to old root: {w._watched_root}"
            assert w.self_writes == {} and w._last_emitted == {}, "Watcher did not reset state on root switch!"
            # Write a real Markdown file into the new vault root and verify live external_note_changed event arrives
            (v2_dir / "FreshNoteInV2.md").write_text("# Fresh V2\nHello new vault!", encoding="utf-8")
            ev = await asyncio.wait_for(q.get(), timeout=2.0)
            assert ev["type"] == "external_note_changed"
            assert ev["path"] == "FreshNoteInV2.md"
        finally:
            w.unsubscribe(q)
            await w.stop()

    asyncio.run(_run_watcher_switch())








