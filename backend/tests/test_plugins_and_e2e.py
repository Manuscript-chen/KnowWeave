"""插件系统、自定义工具、技能触发测试器、用户偏好与端到端闭环集成测试。"""
import asyncio


def test_plugins_custom_tools_skills_and_preferences(client):
    # 1. 插件列表与内置插件工具运行
    pls = client.get("/api/harness/plugins").json()
    assert len(pls) >= 6
    euler = next(p for p in pls if p["id"] == "euler-math-lab")
    assert euler["symbol"] == "∮"

    # 直接测试插件工具 symbolic_series
    run_res = client.post("/api/harness/tools/symbolic_series/run", json={"args": {"expression": "sin(x)", "order": 6}}).json()
    assert run_res["ok"] and "x^{3}" in run_res["output"] or "x^3" in run_res["output"] or "\\frac{x^{3}}{6}" in run_res["output"]

    # 禁用插件后，其斜杠命令与工具随之移除
    cmds_before = [c["command"] for c in client.get("/api/harness/commands").json()]
    assert "/级数" in cmds_before
    client.put("/api/harness/plugins/euler-math-lab/toggle", json={"enabled": False})
    cmds_after = [c["command"] for c in client.get("/api/harness/commands").json()]
    assert "/级数" not in cmds_after
    client.put("/api/harness/plugins/euler-math-lab/toggle", json={"enabled": True})

    # 2. 自定义 SymPy 工具创建、测试执行与删除
    ct = client.post("/api/harness/tools", json={
        "name": "derivative_x",
        "description": "对关于 x 的表达式求一阶导数",
        "kind": "sympy",
        "parameters": {"type": "object", "properties": {"fn": {"type": "string"}}, "required": ["fn"]},
        "definition": {"expression": "diff({fn}, x)"},
    }).json()
    assert ct["name"] == "derivative_x"
    tr = client.post("/api/harness/tools/derivative_x/run", json={"args": {"fn": "x**4 + 2*x"}}).json()
    assert tr["ok"] and "4 x^{3}" in tr["output"]
    assert client.delete("/api/harness/tools/derivative_x").status_code == 200

    # 3. 安装用户自定义插件并在对话中触发其命令
    custom_pl = client.post("/api/harness/plugins", json={
        "id": "laplace-helper",
        "name": "拉普拉斯助手",
        "symbol": "ℒ",
        "description": "微分方程积分变换快捷插件",
        "manifest": {
            "commands": [{"command": "/拉氏", "template": "用拉普拉斯变换求解：{input}"}],
            "tools": [{
                "name": "laplace_pair",
                "description": "输出拉普拉斯常见变换对提示",
                "kind": "template",
                "parameters": {"type": "object", "properties": {"fn": {"type": "string"}}},
                "definition": {"template": "变换对象：{fn} → 频域分析 S 平面"},
            }],
        },
    }).json()
    assert custom_pl["id"] == "laplace-helper"
    r_lp = client.post("/api/harness/tools/laplace_pair/run", json={"args": {"fn": "exp(-a*t)"}}).json()
    assert r_lp["ok"] and "exp(-a*t)" in r_lp["output"]

    # 4. 技能触发测试器
    m = client.post("/api/harness/skills/match", json={"text": "请帮我推导这个定积分公式并画图"}).json()
    matched_ids = {s["id"] for s in m["matched"]}
    assert "math" in matched_ids and "visual" in matched_ids

    # 5. 用户偏好设置与配置备份导入导出
    prefs = client.put("/api/system/preferences", json={
        "profile": {"display_name": "阿基米德", "symbol": "∮"},
        "appearance": {"theme": "dark", "canvas_motif": "golden_spiral"},
    }).json()
    assert prefs["profile"]["display_name"] == "阿基米德"
    assert prefs["appearance"]["canvas_motif"] == "golden_spiral"

    bundle = client.get("/api/system/export-config").json()
    assert bundle["preferences"]["profile"]["display_name"] == "阿基米德"
    assert client.post("/api/system/import-config", json=bundle).json()["ok"]


def test_full_learning_closed_loop(client):
    """完整闭环：预置演示数据 → 导师会话检索知识库与错题穿插 → 结束生成草稿 → 审阅入库并连入知识网。"""
    seed_res = client.post("/api/system/seed-demo").json()
    assert seed_res["ok"]

    kbs = client.get("/api/kb").json()
    assert kbs
    sess = client.post("/api/chat/sessions", json={
        "title": "傅里叶级数精学",
        "mode": "tutor",
        "memory_strategy": "v6",
        "kb_ids": [kbs[0]["id"]],
    }).json()

    with client.stream("POST", f"/api/chat/sessions/{sess['id']}/send", json={"content": "讲讲傅里叶级数的正交性推导"}) as r:
        sse = "".join(r.iter_text())
    assert "event: context" in sse and "event: done" in sse

    ctx_rep = client.get(f"/api/chat/sessions/{sess['id']}/context").json()
    assert ctx_rep["stages"] and len(ctx_rep["protected"]) >= 1

    draft = client.post(f"/api/chat/sessions/{sess['id']}/end", json={"style": "outline"}).json()
    assert draft["status"] == "pending"
    accepted = client.post(f"/api/chat/drafts/{draft['id']}/accept", json={"accepted_links": [0]}).json()
    assert accepted["note"].endswith(".md")

    g = client.get("/api/graph").json()
    assert len(g["nodes"]) >= 14 and len(g["links"]) >= 10

    # 多会话分叉（Fork）与专家子会话委派（Sub-session Delegation）+ 原生 C++17 核基准检查
    forked = client.post(f"/api/chat/sessions/{sess['id']}/fork", json={"title": "傅里叶·费曼反演分支", "mode": "feynman"}).json()
    assert forked["mode"] == "feynman" and forked["meta"]["parent_session_id"] == sess["id"]
    assert len(client.get(f"/api/chat/sessions/{forked['id']}/messages").json()) >= 2

    with client.stream("POST", f"/api/chat/sessions/{sess['id']}/send",
                       json={"content": '/tool delegate_subsession {"role": "solver", "task": "验证正交积分恒为零"}'}) as r:
        sub_sse = "".join(r.iter_text())
    assert "子会话 #" in sub_sse
    subs = client.get(f"/api/chat/sessions/{sess['id']}/subsessions").json()
    assert len(subs) >= 2

    st = client.get("/api/system/stack").json()
    assert st["native_loaded"] is True and st["speedup_vs_py"] > 0
    assert int(st["abi_version"]) >= 1 and float(st["pure_python_est_ms"]) > 0
    import numpy as np
    from app import accel

    mat = np.array([[1.0, 0.0], [0.0, 1.0], [3.0, 4.0]], dtype=np.float32)
    qv = np.array([3.0, 4.0], dtype=np.float32)
    sims = accel.batch_cosine(mat, qv)
    assert np.allclose(sims, np.array([0.6, 0.8, 1.0], dtype=np.float32), atol=1e-5)
