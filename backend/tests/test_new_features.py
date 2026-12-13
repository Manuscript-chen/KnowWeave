"""本轮新增功能与 P0/P1 修复回归测试（A1-A8 / B P0-P2）。"""
import asyncio
import httpx


def test_custom_daily_minutes_and_stage_plan_linkage(client):
    # A1 + P1-7: 自定义学习时长 + 学段变更后生成起步计划与骨架概念
    res = client.put(
        "/api/learn/profile",
        json={
            "name": "大一同学",
            "stage": "大一",
            "major": "电子与嵌入式",
            "daily_minutes": 75,
        },
    )
    assert res.status_code == 200
    prof = res.json()
    assert prof["daily_minutes"] == 75
    plan = client.get("/api/learn/plan").json()
    assert plan["total_minutes"] == 75
    assert plan["blocks"]
    titles = " ".join(b.get("title", "") for b in plan["blocks"])
    # 不应只是空占位「整理今日笔记」
    assert "电子" in titles or "起步" in titles or "Gray" in titles or "数字电路" in titles


def test_goal_skeleton_nodes_and_pref_extraction(client):
    # A5 + P2-11: 保存目标预生成骨架节点，并把备注里的学习偏好映射到教学画像
    client.put("/api/learn/profile", json={"stage": "大一", "major": "数字电路与嵌入式"})
    res = client.post(
        "/api/learn/goals",
        json={
            "title": "数字逻辑与STM32入门",
            "daily_minutes": 45,
            "background": "先机制推导再刷题，多用生活类比",
            "concepts": ["组合逻辑", "时序电路"],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["skeleton_concepts"]) >= 2
    assert body.get("applied_prefs")
    prof = client.get("/api/learn/profile").json()
    # 引擎 B 升级：单目标备注提取的偏好按学科隔离写入习惯列表，不再覆写全局 prefs
    assert prof["prefs"]["order"] == "inductive"
    goal_rules = [r for r in (prof["prefs"].get("rules") or []) if r.get("category") == "目标偏好"]
    assert goal_rules and goal_rules[0]["subject"] != "global"
    assert "先定义后例子" in goal_rules[0]["text"]
    assert ("推导" in goal_rules[0]["text"]) or ("类比" in goal_rules[0]["text"])
    # 骨架节点已落入知识图谱
    g_list = client.get("/api/graph/concepts").json()
    assert len(g_list) >= 2


def test_starter_pack_and_chat_quiz_save(client):
    # P1-5: 电子与嵌入式起步题包
    sp = client.post("/api/learn/starter-pack", json={"stage": "大一", "major": "电子与嵌入式", "force": True})
    assert sp.status_code == 200
    qs = client.get(f"/api/learn/questions?set_id={sp.json()['set']['id']}").json()
    assert len(qs) >= 2
    assert any("Gray" in q["stem"] or "SR" in q["stem"] or "GPIO" in q["stem"] for q in qs)

    # P0-3: 对话随堂检测题一键收入题库 + 错题本
    saved = client.post(
        "/api/learn/questions/from-chat",
        json={
            "stem": "4 位二进制 Gray 码相邻两位变化几位？",
            "qtype": "choice",
            "options": ["A. 1位", "B. 2位"],
            "answer": "A",
            "explanation": "Gray 码定义要求相邻码字仅 1 位翻转。",
            "concept": "数字电路",
            "user_answer": "B",
            "correct": False,
            "add_to_wrong": True,
        },
    )
    assert saved.status_code == 200
    sq = saved.json()
    assert sq["question"]["answer"] == "A"
    assert sq["wrong_book"] is not None
    wb = client.get("/api/learn/wrong").json()
    assert any(w["question_id"] == sq["question"]["id"] for w in wb)


def test_note_understand_questions_and_synthesis(client):
    # A4: 先问理解题，再结合用户作答+修正生成梳理（无僵硬模板词）
    wr = client.put("/api/notes/write", json={"path": "电子/触发器机制.md", "content": "# D 触发器\n在时钟上升沿采样输入 D 并锁存输出 Q。"})
    assert wr.status_code == 200
    qres = client.post("/api/notes/understand/questions", json={"path": "电子/触发器机制.md"})
    assert qres.status_code == 200
    questions = qres.json()["questions"]
    assert len(questions) >= 2

    sres = client.post(
        "/api/notes/understand/synthesize",
        json={
            "path": "电子/触发器机制.md",
            "qa": [
                {"question": questions[0]["question"], "user_answer": "我觉得就是时钟一响就把 D 抄到 Q 里保持住。"},
            ],
        },
    )
    assert sres.status_code == 200
    sdata = sres.json()
    assert sdata["corrections"]
    assert sdata["synthesis_markdown"]
    assert "数学领域 / 问题性质 / 建模逻辑" not in sdata["synthesis_markdown"]


def test_kb_fallback_and_from_notes(client):
    # P1-6: 无外部 KB 时搜索回退到笔记并可一键从笔记建库
    wr = client.put("/api/notes/write", json={"path": "嵌入式/SPI总线.md", "content": "# SPI 四线制\nMOSI MISO SCLK CS 支持全双工同步通信。"})
    assert wr.status_code == 200
    fb = client.post("/api/kb/search", json={"query": "SPI"}).json()
    assert fb["fallback_mode"] is True
    assert any("SPI" in (r.get("title", "") + r.get("text", "")) for r in fb["results"])

    built = client.post("/api/kb/from-notes")
    assert built.status_code == 200
    assert built.json()["imported"] >= 1
    after = client.post("/api/kb/search", json={"query": "SPI"}).json()
    assert after["fallback_mode"] is False
    assert after["kb_count"] >= 1


def test_sync_no_secrets_pair_pull_and_conflict(client):
    # A8: 电脑<->手机局域网配对、拉取与 LWW+冲突副本，且绝不泄露密钥
    from app.providers import registry
    fake_secret = "sk-" + "secret-do-not-leak-999"
    registry.set_api_key("deepseek", fake_secret)
    wr = client.put("/api/notes/write", json={"path": "笔记A.md", "content": "# 原始标题\n第一版内容"})
    assert wr.status_code == 200

    info = client.get("/api/sync/info").json()
    assert len(info["pin"]) == 6
    assert fake_secret not in str(info)

    pair = client.post("/api/sync/pair", json={"pin": info["pin"], "device_name": "测试手机"})
    assert pair.status_code == 200 and pair.json()["paired"] is True

    pulled = client.get(f"/api/sync/pull?pin={info['pin']}").json()
    assert fake_secret not in str(pulled)
    note_a = next(n for n in pulled["notes"] if n["path"] == "笔记A.md")

    # 模拟电脑端已被更新，手机端拿着旧 base_hash + 更早时间戳推送 -> 保留双方不丢数据
    client.put("/api/notes/write", json={"path": "笔记A.md", "content": "# 电脑更新版\n较新内容"})
    push = client.post(
        "/api/sync/push",
        headers={"X-Sync-Pin": info["pin"]},
        json={
            "device_name": "测试手机",
            "notes": [
                {
                    "path": "笔记A.md",
                    "content": "# 手机较旧编辑\n冲突内容",
                    "base_hash": note_a["hash"],
                    "updated_at": "2020-01-01T00:00:00+00:00",
                }
            ],
        },
    ).json()
    assert push["conflicts"]
    conflict_path = push["conflicts"][0]["conflict_copy"]
    all_paths = {n["path"] for n in client.get("/api/notes/list").json()}
    assert conflict_path in all_paths


def test_memory_v1_connect_error_auto_fallback(monkeypatch):
    # P0-4: V1 出现 ConnectError 时返回可读中文说明并自动降级到 V6/V0
    from app.harness import hooks
    from app.memory import strategies

    class _BoomStrat:
        async def ingest(self, ev):
            raise httpx.ConnectError("Connection refused")

    orig_get = strategies.get_strategy

    def _patched_get(sid):
        if sid == "v1":
            return _BoomStrat()
        return orig_get(sid)

    monkeypatch.setattr(strategies, "get_strategy", _patched_get, raising=True)
    ctx = hooks.HookContext(
        event="after_turn",
        session={"id": "s1", "memory_strategy": "v1"},
        user_text="解释一下 SPI 时序",
        answer="SPI 有四根线。",
    )
    events = asyncio.run(hooks._memory_ingest(ctx, {}))
    assert events and events[0]["type"] == "memory_fallback"
    assert events[0]["from"] == "v1"
    assert events[0]["to"] in ("v6", "v0")
    assert events[0]["retryable"] is True
    assert events[0].get("notice_code") == "ERR_MEM_FALLBACK_INGEST" or "ERR_MEM_FALLBACK_INGEST" in events[0]["reason"]


def test_foundation_question_banks_and_grading(client):
    # 多学科基础题库（5 科 24 题）目录、导入与判分校验
    cat = client.get("/api/learn/question-banks").json()
    assert len(cat["banks"]) == 5
    assert sum(b["question_count"] for b in cat["banks"]) >= 24

    inst = client.post("/api/learn/question-banks/install", json={"bank_id": "all"})
    assert inst.status_code == 200
    sets = inst.json()["sets"]
    assert len(sets) == 5

    # 抽检各学科题库判分（填空 + 选择）
    all_qs = client.get("/api/learn/questions").json()
    assert len(all_qs) >= 24

    q_fifo = next(q for q in all_qs if "FIFO" in q["stem"] and q["qtype"] == "blank")
    g1 = client.post("/api/learn/grade", json={"question_id": q_fifo["id"], "answer": "9"}).json()
    assert g1["correct"] is True

    q_sql = next(q for q in all_qs if "ORDER BY Score DESC" in q["stem"])
    g2 = client.post("/api/learn/grade", json={"question_id": q_sql["id"], "answer": "LIMIT 3"}).json()
    assert g2["correct"] is True

    q_tree = next(q for q in all_qs if "700" in q["stem"])
    g3 = client.post("/api/learn/grade", json={"question_id": q_tree["id"], "answer": "10"}).json()
    assert g3["correct"] is True


def test_multimodal_photo_and_file_upload_in_chat(client):
    # 聊天框拍照/图片上传与源码/文本文件上传解析及多模态发送
    tiny_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
        b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    code_bytes = b"def add(a, b):\n    return a + b\n"
    up = client.post(
        "/api/chat/upload-attachment",
        files=[
            ("files", ("circuit.png", tiny_png, "image/png")),
            ("files", ("helper.py", code_bytes, "text/x-python")),
        ],
    )
    assert up.status_code == 200
    items = up.json()["items"]
    assert len(items) == 2
    img_item = next(x for x in items if x["kind"] == "image")
    code_item = next(x for x in items if x["kind"] == "code")
    assert img_item["data_url"].startswith("data:image/png;base64,")
    assert "return a + b" in code_item["text"]

    sess = client.post("/api/chat/sessions", json={"mode": "chat"}).json()
    sse = client.post(
        f"/api/chat/sessions/{sess['id']}/send",
        json={
            "content": "帮我看看这张电路图和代码文件",
            "images": [img_item["data_url"]],
            "attachments": [code_item],
        },
    )
    assert sse.status_code == 200
    msgs = client.get(f"/api/chat/sessions/{sess['id']}/messages").json()
    u_msg = next(m for m in msgs if m["role"] == "user")
    assert len(u_msg["meta"]["images"]) == 1
    assert u_msg["meta"]["attachments"][0]["filename"] == "helper.py"


def test_multitrack_prefs_custom_tutor_and_ai_arrange(client):
    # 自定义 AI 导师称呼、自定义头像、多元并行任务与今日推荐 AI 一键安排
    pr = client.put(
        "/api/system/preferences",
        json={
            "profile": {
                "display_name": "小陈",
                "tutor_name": "AI 导师",
                "avatar_image": "data:image/png;base64,iVBORw0KGgo=",
                "learning_tracks": ["编程与数据结构", "英语阅读与学术写作"],
            }
        },
    )
    assert pr.status_code == 200
    p_out = pr.json()["profile"]
    assert p_out["tutor_name"] == "AI 导师"
    assert "英语阅读与学术写作" in p_out["learning_tracks"]

    lp = client.put("/api/learn/profile", json={"learning_tracks": ["编程与数据结构", "高等数学与线代"]})
    assert lp.status_code == 200
    assert "高等数学与线代" in lp.json()["learning_tracks"]

    for kind in ("review", "gaps", "report", "plan"):
        ar = client.post("/api/learn/ai-arrange", json={"kind": kind})
        assert ar.status_code == 200
        assert ar.json()["kind"] == kind


def test_model_dedup_and_token_plan_tag_cleanup(client):
    # 验证去除 (Token Plan) / （均衡主力） / （极速轻量） 等冗余标签，且相同 (provider, base_url, model) 不会产生重复项
    m1 = client.post(
        "/api/system/models",
        json={
            "name": "千问 Qwen4-Max (Token Plan)",
            "provider": "openai",
            "base_url": "https://example-api.local/v1",
            "model": "qwen4-max",
            "context_window": 128000,
        },
    ).json()
    assert "Token Plan" not in m1["name"]

    # 再次以带冗余后缀的名称提交同一接口+模型，应自动合并而非重复新建
    m2 = client.post(
        "/api/system/models",
        json={
            "name": "千问 Qwen4-Max（均衡主力）",
            "provider": "openai",
            "base_url": "https://example-api.local/v1/",
            "model": "qwen4-max",
            "context_window": 128000,
        },
    ).json()
    assert m2["id"] == m1["id"]
    assert "均衡主力" not in m2["name"]

    # 用户手动改名后也不会出现多份重复项
    renamed = client.put(f"/api/system/models/{m1['id']}", json={"name": "我的主推理模型"}).json()
    assert renamed["name"] == "我的主推理模型"
    all_models = client.get("/api/system/models").json()["models"]
    same_rows = [x for x in all_models if x.get("model") == "qwen4-max"]
    assert len(same_rows) == 1


def test_notes_and_kb_auto_generate_graph_and_overlay_sources(client):
    # Tag 驱动多对多入图：新建含知识 #Tag 与双链（指向已有概念）的笔记时，知识脉络自动长出对应概念节点并支持双向叠览溯源
    client.post(
        "/api/graph/concepts",
        json={"name": "GPIO开漏模式", "subject": "嵌入式系统", "summary": "开漏输出需外接上拉电阻"},
    )
    created = client.post(
        "/api/notes/create",
        json={
            "title": "I2C总线仲裁机制",
            "folder": "嵌入式系统",
            "body": "# I2C总线仲裁机制\n\nI2C 依靠开漏输出与上拉电阻实现线与逻辑。\n\n## 开漏线与原理\n\n任何节点拉低 SDA 即呈现低电平，关联 [[GPIO开漏模式]]。\n",
            "frontmatter": {"tags": ["嵌入式系统/I2C总线仲裁机制", "嵌入式系统/开漏线与原理"]},
        },
    ).json()
    assert created["path"].endswith(".md")

    subg = client.get("/api/graph/for-note", params={"path": created["path"]}).json()
    node_names = {n["name"] for n in subg["nodes"]}
    assert "I2C总线仲裁机制" in node_names
    assert "开漏线与原理" in node_names
    assert "GPIO开漏模式" in node_names

    main_node = next(n for n in subg["nodes"] if n["name"] == "I2C总线仲裁机制")
    src = client.get(f"/api/graph/concepts/{main_node['id']}/source").json()["source"]
    assert src["kind"] == "note"
    assert src["path"] == created["path"]
    assert "线与逻辑" in src["body"]


def test_foundation_kb_catalog_install_and_hybrid_search(client):
    # 四套精选基础知识库安装、自动同步知识脉络节点及多学科混合检索测试
    cat = client.get("/api/kb/catalog").json()
    assert len(cat) == 4

    inst = client.post("/api/kb/catalog/install", json={"catalog_id": "all"})
    assert inst.status_code == 200
    data = inst.json()
    assert data["installed_count"] == 4
    assert data["docs_added"] == 12

    # 抽检四大知识库检索命中
    q_stm = client.post("/api/kb/search", json={"query": "STM32 GPIO BSRR 原子操作与 NVIC 抢占优先级", "k": 4}).json()
    assert q_stm["results"] and any("BSRR" in r["text"] or "NVIC" in r["text"] for r in q_stm["results"])

    q_algo = client.post("/api/kb/search", json={"query": "Dijkstra 非负权单源最短路负权边限制", "k": 4}).json()
    assert q_algo["results"] and any("Dijkstra" in r["text"] for r in q_algo["results"])

    q_math = client.post("/api/kb/search", json={"query": "傅里叶级数三角函数正交性与吉布斯现象", "k": 4}).json()
    assert q_math["results"] and any("傅里叶" in r["text"] or "正交" in r["text"] for r in q_math["results"])

    q_sql = client.post("/api/kb/search", json={"query": "SQL B+ 树复合索引最左前缀原则", "k": 4}).json()
    assert q_sql["results"] and any("最左前缀" in r["text"] for r in q_sql["results"])

    # 验证知识库安装默认不污染个人知识网；显式同步 include_kb=1 后生成 KB 参考节点并支持叠览读取原文
    g_default = client.get("/api/graph").json()
    assert [n for n in g_default["nodes"] if n.get("source_kind") == "kb"] == []

    sync_res = client.post("/api/graph/sync-sources", params={"include_kb": True})
    assert sync_res.status_code == 200
    g_exp = client.get("/api/graph").json()
    kb_nodes = [n for n in g_exp["nodes"] if n.get("source_kind") == "kb"]
    assert len(kb_nodes) >= 4
    kb_src = client.get(f"/api/graph/concepts/{kb_nodes[0]['id']}/source").json()["source"]
    assert kb_src["kind"] == "kb" and kb_src["body"]


def test_account_db_sync_and_multi_palette_prefs(client):
    # 1. 多主题配色偏好保存与读取
    pr = client.put(
        "/api/system/preferences",
        json={"appearance": {"theme": "dark", "palette": "emerald", "custom_accent": "#10B981"}},
    )
    assert pr.status_code == 200
    ap = pr.json()["appearance"]
    assert ap["palette"] == "emerald"
    assert ap["custom_accent"] == "#10B981"

    # 2. 学习账号注册、登录、数据库双向合并同步与快照导出（零密钥泄露）
    reg = client.post(
        "/api/sync/account/register",
        json={"username": "embed_learner", "password": "test_sync_password_123", "device_name": "PC"},
    )
    assert reg.status_code == 200
    reg_data = reg.json()
    token = reg_data["sync_token"]
    assert token and "password" not in str(reg_data)

    login = client.post(
        "/api/sync/account/login",
        json={"username": "embed_learner", "password": "test_sync_password_123", "device_name": "Mobile"},
    )
    assert login.status_code == 200
    mob_token = login.json()["sync_token"]

    sync_res = client.post(
        "/api/sync/account/sync",
        headers={"Authorization": f"Bearer {mob_token}"},
        json={
            "device_name": "Mobile",
            "notes": [
                {
                    "path": "嵌入式/SPI四线通信笔记.md",
                    "content": "# SPI四线通信笔记\n\nCPOL 与 CPHA 组合出四种时钟模式。\n",
                    "updated_at": "2026-12-07T10:00:00+00:00",
                }
            ],
        },
    )
    assert sync_res.status_code == 200
    s_body = sync_res.json()
    assert s_body["revision"] >= 2
    assert any(n["path"] == "嵌入式/SPI四线通信笔记.md" for n in s_body["bundle"]["notes"])

    # 3. 外部云数据库连接配置（密钥加密保存不回显）与便携快照导出
    cfg = client.put(
        "/api/sync/db-config",
        json={
            "provider": "turso",
            "endpoint_url": "https://demo-db.turso.io",
            "namespace": "embed_learner",
            "secret": "dummy_db_token_for_test_only",
        },
    )
    assert cfg.status_code == 200
    cfg_json = cfg.json()
    assert cfg_json["has_secret"] is True
    assert "dummy_db_token_for_test_only" not in str(cfg_json)

    snap = client.get("/api/sync/export-db").json()
    assert snap["format"] == "knowweave-db-snapshot-v2"
    assert "dummy_db_token_for_test_only" not in str(snap)


def test_strip_thinking_and_ordered_weekly_report(client):
    """验证 <think> 思考过程在所有工具化 JSON/摘要出口均被彻底剥离，且周报返回 3 项有序分步建议。"""
    from app.util import parse_json, strip_thinking

    leaked = (
        "<think>我们需要回答用户中文请求。字数计数：这(1)周(2)...</think> "
        "这周你做了3道题，节奏还比较散。下周建议每天固定20分钟交替推进。"
    )
    cleaned = strip_thinking(leaked)
    assert "<think>" not in cleaned
    assert "</think>" not in cleaned
    assert "字数计数" not in cleaned
    assert cleaned.startswith("这周你做了3道题")

    parsed = parse_json('<think>内部推理草稿 {"bad": 1}</think>\n{"summary": "正式结论", "steps": [1, 2, 3]}')
    assert parsed == {"summary": "正式结论", "steps": [1, 2, 3]}

    rep = client.post("/api/learn/ai-arrange", json={"kind": "report"})
    assert rep.status_code == 200
    body = rep.json()
    assert body["kind"] == "report"
    assert "<think>" not in (body.get("ai_summary") or "")
    assert "</think>" not in (body.get("ai_summary") or "")
    items = body.get("ai_items") or []
    assert len(items) == 3
    for it in items:
        assert it["title"]
        assert it["content"]
        assert "<think>" not in it["content"]


def test_custom_teaching_preference_and_inline_harness_crud(client):
    """验证 AI 讲解习惯偏好支持 custom 与自由输入 custom_note，且新建/编辑人格与斜杠命令完整生效。"""
    from app.learn import learner

    lp = client.put(
        "/api/learn/profile",
        json={
            "prefs": {
                "order": "custom",
                "way": "analogy",
                "form": "custom",
                "custom_note": "讲嵌入式外设时先列出寄存器位宽，每段结束出一道代码小测",
            }
        },
    )
    assert lp.status_code == 200
    lp_data = lp.json()
    assert lp_data["prefs"]["order"] == "custom"
    assert "寄存器位宽" in lp_data["prefs"]["custom_note"]

    inst = learner.teaching_instruction()
    assert "#用户自定义讲解要求" in inst
    assert "寄存器位宽" in inst

    # 内联新建并直接编辑人格与斜杠命令
    p = client.post(
        "/api/harness/personas",
        json={"name": "嵌入式实战教练", "description": "聚焦寄存器与时序调试", "prompt": "先看硬件手册与波形。"},
    ).json()
    p_up = client.put(
        f"/api/harness/personas/{p['id']}",
        json={"name": "嵌入式代码导师", "description": "寄存器+C代码走读", "prompt": "先分析边界与中断安全。"},
    ).json()
    assert p_up["name"] == "嵌入式代码导师"

    cmd = client.post(
        "/api/harness/templates",
        json={"kind": "prompt", "name": "代码走读", "body": {"command": "/走读", "symbol": "</>", "template": "请逐行走读代码：{arg}"}},
    ).json()
    cmds = client.get("/api/harness/commands").json()
    assert any(c.get("command") == "/走读" for c in cmds)
    assert cmd["id"].startswith("prompt:")


def test_notes_folder_creation_move_and_batch_organize(client):
    """验证笔记库支持自定义多级空文件夹、文件夹内建笔记、移动目录与智能归类批量收纳。"""
    f_res = client.post("/api/notes/folders", json={"folder": "嵌入式笔记/STM32驱动"})
    assert f_res.status_code == 200
    folders = client.get("/api/notes/folders").json()["folders"]
    assert "嵌入式笔记" in folders
    assert "嵌入式笔记/STM32驱动" in folders

    # 创建两篇根目录散落笔记，验证整理收纳规划与应用
    n1 = client.post(
        "/api/notes/create",
        json={"title": "USART串口DMA接收", "folder": "", "body": "# USART串口DMA接收\n\n使用空闲中断 IDLE 配合环形缓冲区接收不定长帧。\n"},
    ).json()
    assert n1["path"] == "USART串口DMA接收.md"

    mv = client.post("/api/notes/move", json={"paths": [n1["path"]], "target_folder": "嵌入式笔记/STM32驱动"})
    assert mv.status_code == 200
    assert mv.json()["moved"][0]["path"] == "嵌入式笔记/STM32驱动/USART串口DMA接收.md"

    n2 = client.post(
        "/api/notes/create",
        json={"title": "Dijkstra最短路推导", "folder": "", "body": "# Dijkstra最短路推导\n\n贪心松弛与最小堆优化数据结构算法。\n"},
    ).json()
    plan = client.post("/api/notes/organize-plan", json={}).json()
    assert "items" in plan
    target_moves = [
        {"path": m["path"], "target_folder": m["suggested_folder"]}
        for m in plan["items"]
        if m["path"] == n2["path"]
    ]
    assert target_moves and target_moves[0]["target_folder"] == "数据结构与算法"
    ap = client.post("/api/notes/organize-apply", json={"moves": target_moves}).json()
    assert ap["count"] == 1


def test_harness_code_sandbox_and_universal_file_tools(client):
    """验证 Python / C++17 / SQL / JS 多语言代码检验沙箱与 Harness 代码文件读写检验工具。"""
    import asyncio
    from app.harness import tools

    # 1. Python 运行检验与语法报错检验
    py_ok = client.post(
        "/api/harness/code/check",
        json={"language": "python", "code": "nums = [4, 1, 3, 2]\nprint(sum(nums), sorted(nums))"},
    ).json()
    assert py_ok["ok"] is True
    assert "10 [1, 2, 3, 4]" in py_ok["stdout"]

    py_err = client.post(
        "/api/harness/code/check",
        json={"language": "python", "code": "def broken(\n    return 1"},
    ).json()
    assert py_err["ok"] is False
    assert py_err["stage"] == "syntax"

    # 2. SQL 内存数据库检验（内置 students/courses/scores 练习表）
    sql_ok = client.post(
        "/api/harness/code/check",
        json={"language": "sql", "code": "SELECT name, major FROM students ORDER BY id LIMIT 2;"},
    ).json()
    assert sql_ok["ok"] is True
    assert sql_ok["stdout"]

    # 3. C++17 编译与运行检验（若本机已安装 g++）
    import shutil
    if shutil.which("g++"):
        cpp_ok = client.post(
            "/api/harness/code/check",
            json={
                "language": "cpp",
                "code": "#include <iostream>\nint main(){ std::cout << (1 << 4) << std::endl; return 0; }",
            },
        ).json()
        assert cpp_ok["ok"] is True
        assert "16" in cpp_ok["stdout"]

    # 4. 练习代码工作区 CRUD 与 Harness 工具直接读写检验
    ws_list = client.get("/api/harness/workspace/files").json()
    assert len(ws_list["workspace_files"]) >= 1

    put_f = client.put(
        "/api/harness/workspace/file",
        json={"path": "practice/fib_test.py", "content": "def fib(n):\n    return n if n < 2 else fib(n-1)+fib(n-2)\nprint(fib(6))\n"},
    ).json()
    assert put_f["path"] == "practice/fib_test.py"

    tctx = tools.ToolContext(session_id="test-sess", kb_ids=[])
    read_out = asyncio.run(tools.execute("read_user_file", {"path": "practice/fib_test.py"}, tctx))
    assert "fib(n-1)" in read_out

    verify_out = asyncio.run(
        tools.execute("verify_code_snippet", {"language": "python", "file_path": "practice/fib_test.py"}, tctx)
    )
    assert "8" in verify_out


def test_chat_logic_chain_and_context_usage_cache_metrics(client):
    """验证知识逻辑链画布插件（knowledge-logic-dag）：连线即上下文裁剪、摘录支线、跨支线拉线、坐标持久化，以及干净的跨学科关联文案。"""
    import asyncio
    from app.graph import graph as G
    from app.learn import planner

    # 1. 验证插件注册、默认启用及 /逻辑链 命令与 extract_logic_dag 工具
    pls = client.get("/api/harness/plugins").json()
    ldag_pl = next((p for p in pls if p["id"] == "knowledge-logic-dag"), None)
    assert ldag_pl is not None and ldag_pl["enabled"] == 1
    cmds = client.get("/api/harness/commands").json()
    assert any(c.get("command") == "/逻辑链" for c in cmds)

    # 2. 发送两轮对话，验证自动提炼有向知识节点与连线、上下文缓存命中指标
    sess = client.post("/api/chat/sessions", json={"mode": "tutor", "title": "二叉树与图论遍历"}).json()
    sid = sess["id"]

    r1 = client.post(f"/api/chat/sessions/{sid}/send", json={"content": "请讲讲二叉树层序遍历与 BFS 队列原理"})
    assert r1.status_code == 200
    r2 = client.post(f"/api/chat/sessions/{sid}/send", json={"content": "它的时间复杂度是多少？"})
    assert r2.status_code == 200

    dag = client.get(f"/api/chat/sessions/{sid}/logic-chain").json()
    assert dag["plugin"]["id"] == "knowledge-logic-dag"
    assert len(dag["nodes"]) >= 2
    assert len(dag["edges"]) >= 1
    usage = dag.get("context_usage")
    assert usage is not None and usage["prefix_reused"] is True and usage["prefix_tokens"] > 0 and usage["provider_cached"] == 0

    # 3. 连线即上下文（Wires are the context）：断开连线可排除下游节点，再次切换恢复
    e0 = dag["edges"][-1]["id"]
    cut_dag = client.put(f"/api/chat/sessions/{sid}/logic-chain", json={"toggle_edge": e0}).json()
    cut_edge = next(e for e in cut_dag["edges"] if e["id"] == e0)
    assert cut_edge["active"] is False
    assert cut_dag["will_send"]["pruned_count"] >= 1

    restored_dag = client.put(f"/api/chat/sessions/{sid}/logic-chain", json={"toggle_edge": e0}).json()
    assert next(e for e in restored_dag["edges"] if e["id"] == e0)["active"] is True

    # 4. 选中对话段落摘入逻辑链节点（Clip Node）、拖拽坐标持久化与自定义跨支线连线
    first_nid = restored_dag["nodes"][0]["id"]
    clipped_dag = client.put(
        f"/api/chat/sessions/{sid}/logic-chain",
        json={
            "add_clip": {
                "title": "队列先进先出保证按层扩展",
                "quote": "BFS 利用 FIFO 队列保证距离起点为 d 的节点先于 d+1 被访问",
                "parent_id": first_nid,
                "set_focus": True,
            }
        },
    ).json()
    clip_node = next(n for n in clipped_dag["nodes"] if n["stage"] == "clip")
    assert clipped_dag["focus_node_id"] == clip_node["id"]

    moved_dag = client.put(
        f"/api/chat/sessions/{sid}/logic-chain",
        json={"positions": {clip_node["id"]: {"x": 388, "y": 210}}},
    ).json()
    moved_node = next(n for n in moved_dag["nodes"] if n["id"] == clip_node["id"])
    assert moved_node["x"] == 388 and moved_node["y"] == 210

    # 5. 验证跨学科洞察不会把同学科大类或知识库容器名误判为跨学科关联，且推荐文案零「」括号噪音
    asyncio.run(G.upsert_concept("STM32 核心外设机制（GPIO·EXTI·NVIC·I2C·SPI）", subject="数字电路与嵌入式开发", summary="微控制器外设与中断控制"))
    asyncio.run(G.upsert_concept("微控制器与外设", subject="数字电路与嵌入式", summary="微控制器外设与中断接口"))
    asyncio.run(G.upsert_concept("数据结构与核心算法知识库", subject="数据结构与核心算法", summary="图论算法与数据结构"))
    ins_list = G.insights(limit=10)
    for ins in ins_list:
        assert not ins["a_name"].endswith("知识库") and not ins["b_name"].endswith("知识库")
        assert not ("数字电路" in (ins["a_subject"] or "") and "数字电路" in (ins["b_subject"] or ""))
        assert "「" not in ins["reason"] and "」" not in ins["reason"]

    recs = planner.recommendations()
    for r in recs:
        assert "「" not in r["title"] and "」" not in r["title"]
        assert "「" not in (r.get("detail") or "") and "」" not in (r.get("detail") or "")
        assert not r["title"].startswith("新关联：")


def test_runtime_autodetect_empty_logic_dag_and_multisession_branching(client):
    """验证本机编译器自动检测、多语言执行、未提问时逻辑链为空、每轮精简单节点+可展开详细子逻辑、跨会话分支与双向关联。"""
    # 1. 本机编译器与运行时自动探测
    rt = client.get("/api/harness/code/runtimes").json()
    assert rt["available_count"] >= 2  # 至少包含 Python 与内置 SQLite
    ids = {r["id"] for r in rt["runtimes"]}
    assert {"python", "cpp", "java", "javascript", "typescript", "csharp", "sql"} <= ids

    # 若本机检测到 Java / C#，验证真实编译与标准输入输出闭环
    avail_map = {r["id"]: r for r in rt["runtimes"] if r["available"]}
    if "java" in avail_map:
        j_res = client.post(
            "/api/harness/code/check",
            json={
                "language": "java",
                "code": 'import java.util.*; public class Main { public static void main(String[] a){ Scanner s=new Scanner(System.in); System.out.println(s.nextInt()*3); } }',
                "stdin": "14",
            },
        ).json()
        assert j_res["ok"] is True and "42" in j_res["stdout"]

    # 2. 新建会话尚未发问时，逻辑链必须为空（绝不伪造默认节点）
    empty_sess = client.post("/api/chat/sessions", json={"mode": "tutor", "title": "新对话"}).json()
    empty_dag = client.get(f"/api/chat/sessions/{empty_sess['id']}/logic-chain").json()
    assert empty_dag["is_empty"] is True
    assert empty_dag["nodes"] == []
    assert empty_dag["edges"] == []

    # 3. 发送 1 轮提问只生成 1 个关键核心节点，且内部包含详细逻辑步骤 detail_steps
    client.post(f"/api/chat/sessions/{empty_sess['id']}/send", json={"content": "请讲解图的邻接矩阵与邻接表存储结构"})
    dag1 = client.get(f"/api/chat/sessions/{empty_sess['id']}/logic-chain").json()
    assert dag1["is_empty"] is False
    assert len(dag1["nodes"]) == 1
    assert isinstance(dag1["nodes"][0]["detail_steps"], list)

    # 4. 从关键节点衍生分支新会话，验证父子双向多会话关联
    node0_id = dag1["nodes"][0]["id"]
    fork_res = client.post(
        f"/api/chat/sessions/{empty_sess['id']}/branch-session",
        json={"node_id": node0_id, "step_title": "邻接表在稀疏图中的空间优势"},
    ).json()
    assert fork_res["ok"] is True
    child_sid = fork_res["child_session"]["id"]

    parent_dag = client.get(f"/api/chat/sessions/{empty_sess['id']}/logic-chain").json()
    assert any(n["stage"] == "session_branch" and n["target_session_id"] == child_sid for n in parent_dag["nodes"])
    assert any(rs["session_id"] == child_sid for rs in parent_dag["related_sessions"])

    child_dag = client.get(f"/api/chat/sessions/{child_sid}/logic-chain").json()
    origin_nodes = [n for n in child_dag["nodes"] if n["stage"] == "session_origin" and n["target_session_id"] == empty_sess["id"]]
    assert len(origin_nodes) == 1
    # 跨会话仅传递精炼单条摘要，绝不复制源会话全部历史消息或堆叠全部上下文
    assert len(origin_nodes[0]["inherited_propositions"]) == 1
    assert client.get(f"/api/chat/sessions/{child_sid}/messages").json() == []

    # 5. 与任意第三个已有会话建立双向关联并可解除
    peer_sess = client.post("/api/chat/sessions", json={"mode": "chat", "title": "最短路 Dijkstra 笔记"}).json()
    linked_dag = client.post(
        f"/api/chat/sessions/{empty_sess['id']}/link-session",
        json={"target_session_id": peer_sess["id"], "from_node_id": node0_id},
    ).json()
    assert any(rs["session_id"] == peer_sess["id"] for rs in linked_dag["related_sessions"])

    unlinked_dag = client.delete(f"/api/chat/sessions/{empty_sess['id']}/link-session/{peer_sess['id']}").json()
    assert not any(rs["session_id"] == peer_sess["id"] for rs in unlinked_dag["related_sessions"])


def test_reasoning_effort_context_window_and_safe_compaction(client):
    import asyncio
    from app.providers.base import Message, ChatRequest
    from app.providers.openai_compat import OpenAICompatProvider
    from app.harness.agent import load_history
    from app.harness import sessions as sess_mod
    from app.util import count_tokens

    qwen_prov = OpenAICompatProvider(
        {
            "id": "qwen4-max-tp",
            "name": "千问 Qwen4-Max",
            "provider": "openai",
            "base_url": "https://example-api.local/v1",
            "model": "qwen4-max",
            "context_window": 128000,
            "max_output": 4096,
            "extra": {"body": {"enable_thinking": False}},
        },
        "test-key",
    )
    req_high = ChatRequest(
        messages=[Message(role="user", content="证明 Dijkstra 贪心正确性")],
        reasoning_effort="high",
        context_window_override=64000,
    )
    body_high = qwen_prov._body(req_high)
    assert body_high["enable_thinking"] is True
    assert body_high.get("thinking_budget", 0) >= 8192

    req_off = ChatRequest(
        messages=[Message(role="user", content="简答")],
        reasoning_effort="off",
    )
    body_off = qwen_prov._body(req_off)
    assert body_off["enable_thinking"] is False
    assert "thinking_budget" not in body_off

    # GLM-5 系列禁止 enable_thinking=False，当用户设为 off 时必须转为 minimal 而不发 enable_thinking=False
    glm_prov = OpenAICompatProvider(
        {
            "id": "glm-54-tp",
            "name": "智谱 GLM-5.4",
            "provider": "openai",
            "base_url": "https://example-api.local/v1",
            "model": "glm-5",
            "context_window": 128000,
            "max_output": 4096,
        },
        "test-key",
    )
    glm_off_body = glm_prov._body(req_off)
    assert glm_off_body.get("enable_thinking") is not False
    assert glm_off_body.get("reasoning_effort") == "minimal"

    # 会话级上下文窗口与思考程度持久化 + 5 维上下文用量 + 手动/超长压缩防崩溃验证
    sess = client.post(
        "/api/chat/sessions",
        json={
            "mode": "tutor",
            "title": "长窗口与思考程度测试",
            "settings": {
                "reasoning_effort": "high",
                "context_window": 32000,
                "context_budget": 12000,
            },
        },
    ).json()
    sid = sess["id"]
    assert sess["settings"]["reasoning_effort"] == "high"
    assert sess["settings"]["context_window"] == 32000

    # 连续发送多轮大文本消息，验证不会因窗口增长或单条超大文本而崩溃
    for idx in range(7):
        big_text = f"第{idx + 1}轮图论推导：" + ("最短路松弛条件 d[v] <= d[u] + w(u,v) · " * 90)
        r = client.post(f"/api/chat/sessions/{sid}/send", json={"content": big_text})
        assert r.status_code == 200

    sess_after = client.get(f"/api/chat/sessions/{sid}").json()
    cu = (sess_after.get("meta") or {}).get("context_usage") or {}
    assert cu.get("window_limit") == 32000
    assert cu.get("reasoning_effort") == "high"
    bd = cu.get("breakdown") or {}
    for k in ("system_prompt", "tools_and_subagents", "history", "memory_and_rag", "skills_and_dag"):
        assert k in bd

    # 验证手动压缩端点 /api/chat/sessions/{sid}/compact 正常工作
    comp = client.post(f"/api/chat/sessions/{sid}/compact")
    assert comp.status_code == 200
    comp_data = comp.json()
    assert comp_data["ok"] is True

    # 验证极小窗口下 load_history 硬上限保护不会让历史 token 溢出窗口
    sess_obj = sess_mod.get_session(sid)
    hist, _, _ = asyncio.run(load_history(sess_obj, budget=1200, hs={}, model_window=2400))
    total_hist_tok = sum(count_tokens(m.content or "") for m in hist)
    assert total_hist_tok <= 2400


def test_polyglot_native_accel_and_compile_cache(client):
    import numpy as np
    from app import accel

    bench = client.get("/api/system/stack").json()
    assert bench["native_loaded"] is True
    assert bench["utf8_tokenizer_native"] is True
    assert int(bench["abi_version"]) >= 1
    assert bench["kernel_ms"] > 0 and bench["pure_python_est_ms"] > 0 and bench["speedup_vs_py"] > 0
    assert bench["token_scan_ms"] > 0 and bench["token_py_ms"] > 0 and bench["token_speedup_vs_py"] > 0

    # 验证 C++17 SIMD 批量余弦核与 FSRS 衰减核的确定性数值一致性（不依赖易抖动的 CPU 墙钟加速比）
    rng = np.random.default_rng(7)
    mat = rng.standard_normal((32, 64)).astype(np.float32)
    qv = rng.standard_normal(64).astype(np.float32)
    got_cos = accel.batch_cosine(mat, qv)
    ref_cos = (mat @ qv) / (np.linalg.norm(mat, axis=1) * float(np.linalg.norm(qv)))
    assert np.allclose(got_cos, ref_cos, atol=1e-5)

    el = np.array([0.0, 1.0, 7.0, 30.0], dtype=np.float64)
    st = np.array([5.0, 5.0, 10.0, 12.0], dtype=np.float64)
    got_r = accel.fsrs_retrievability_batch(el, st)
    ref_r = np.power(1.0 + (19.0 / 81.0) * (el / st), -0.5)
    assert np.allclose(got_r, ref_r, atol=1e-9)

    # 验证 C++17 单趟 UTF-8 分词核与 Python 参考实现一致性
    sample = "图论最短路 Dijkstra O((V + E) log V)：int dist[100]; return 0;"
    assert abs(accel.fast_count_tokens(sample) - accel.py_count_tokens_ref(sample)) <= 2

    # 验证 C++17 SHA-256 二进制增量缓存：二次不同输入运行直接命中缓存免编译
    cpp_src = "#include <iostream>\nusing namespace std;\nint main(){ int a,b; if(!(cin>>a>>b)) return 0; cout << (a+b) << endl; return 0; }"
    r1 = client.post("/api/harness/code/check", json={"language": "cpp", "code": cpp_src, "stdin": "19 23"}).json()
    if r1.get("stage") != "runtime_missing":
        assert r1["ok"] is True and "42" in r1["stdout"]
        r2 = client.post("/api/harness/code/check", json={"language": "cpp", "code": cpp_src, "stdin": "100 250"}).json()
        assert r2["ok"] is True and "350" in r2["stdout"]
        assert r2.get("cache_hit") is True


def test_lan_ping_and_direct_sync_no_secrets(client):
    from app.providers import registry

    lan_secret = "sk-" + "never-expose-lan-secret-123"
    registry.set_api_key("openai", lan_secret)
    client.put("/api/notes/write", json={"path": "图论/最短路笔记.md", "content": "# Dijkstra\n非负权单源最短路径"})

    ping = client.get("/api/sync/ping")
    assert ping.status_code == 200
    pdata = ping.json()
    assert pdata["ok"] is True
    assert pdata["app"] == "knowweave"
    assert pdata["counts"]["notes"] >= 1
    assert lan_secret not in str(pdata)

    ls = client.post(
        "/api/sync/lan-sync",
        json={
            "device_name": "Android 真机测试",
            "notes": [
                {
                    "path": "手机速记/课堂灵感.md",
                    "content": "# 手机离线记录\nBFS 队列层次遍历",
                }
            ],
        },
    )
    assert ls.status_code == 200
    ldata = ls.json()
    assert ldata["ok"] is True
    assert lan_secret not in str(ldata)
    paths = {n["path"] for n in ldata["bundle"]["notes"]}
    assert "图论/最短路笔记.md" in paths
    assert "手机速记/课堂灵感.md" in paths







