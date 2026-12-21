"""隔离单测：问题 7（笔记文件夹重命名与安全删除）+ 问题 6（本地模型泛化与后台锁）。"""
from __future__ import annotations

import asyncio

import numpy as np
import pytest


def test_folder_rename_rewrites_links_canvas_and_six_sqlite_tables(client):
    """重命名含嵌套子目录的文件夹，验证磁盘、6 张 SQLite 表、向量保留、双链改写与 Canvas 同步。"""
    from app import db
    from app.graph import auto_link, graph
    from app.util import to_blob
    from app.vault import store

    # 1. 创建目标文件夹与嵌套笔记（含别名与标签）
    store.write_note(
        "数学/微积分.md",
        "---\ntags: [微积分]\naliases: [高数别名]\n---\n# 微积分\n参考 [[数学/级数/傅里叶]] 与 [[高数别名]]。\n",
    )
    store.write_note(
        "数学/级数/傅里叶.md",
        "---\ntags: [傅里叶级数]\n---\n# 傅里叶\n频域展开基础。\n",
    )
    # 外部引用笔记（含路径双链、锚点+别名、嵌入双链、别名命中与代码块内不可改写双链）
    store.write_note(
        "物理/波动.md",
        (
            "# 波动方程\n"
            "推导见 [[数学/微积分#定义|微积分基础]]。\n"
            "嵌入见 ![[数学/级数/傅里叶]]。\n"
            "别名链接 [[高数别名]] 不应被改写。\n"
            "```markdown\n"
            "[[数学/微积分]]\n"
            "```\n"
        ),
    )
    # Canvas 引用文件夹内笔记与附件
    store.write_canvas(
        "总览.canvas",
        {
            "nodes": [
                {"id": "n1", "type": "file", "file": "数学/微积分.md", "x": 0, "y": 0, "width": 240, "height": 120},
                {"id": "n2", "type": "file", "file": "数学/级数/傅里叶.md", "x": 300, "y": 0, "width": 240, "height": 120},
            ],
            "edges": [{"id": "e1", "fromNode": "n1", "toNode": "n2"}],
        },
    )

    # 写入向量与知识网概念绑定
    vec_blob = to_blob(np.array([0.25, 0.5, 0.75, 0.1], dtype=np.float32))
    db.insert(
        "note_embeddings",
        {"path": "数学/微积分.md", "hash": "h1", "embedding": vec_blob},
        replace=True,
    )
    asyncio.run(auto_link.sync_note_to_graph("数学/微积分.md"))
    asyncio.run(auto_link.sync_note_to_graph("数学/级数/傅里叶.md"))
    c_calc = graph.find_concept("微积分")
    assert c_calc is not None

    # 2. 调用重命名接口
    res = client.post("/api/notes/folders/rename", json={"old": "数学", "new": "高等数学"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["old_folder"] == "数学"
    assert body["new_folder"] == "高等数学"
    assert body["moved_count"] == 2
    assert body["path_map"] == {
        "数学/微积分.md": "高等数学/微积分.md",
        "数学/级数/傅里叶.md": "高等数学/级数/傅里叶.md",
    }
    assert "高等数学" in body["folders"]
    assert "高等数学/级数" in body["folders"]
    assert "数学" not in body["folders"]

    # 3. 验证磁盘与 6 张 SQLite 表原子同步
    assert not (store.vault_root() / "数学").exists()
    assert (store.vault_root() / "高等数学" / "微积分.md").is_file()
    assert (store.vault_root() / "高等数学" / "级数" / "傅里叶.md").is_file()

    # notes & notes_fts
    assert db.q1("SELECT path FROM notes WHERE path=?", ("数学/微积分.md",)) is None
    assert db.q1("SELECT path FROM notes WHERE path=?", ("高等数学/微积分.md",)) is not None
    assert db.q1("SELECT path FROM notes_fts WHERE path=?", ("数学/微积分.md",)) is None
    assert db.q1("SELECT path FROM notes_fts WHERE path=?", ("高等数学/微积分.md",)) is not None

    # note_embeddings 保留原向量
    assert db.q1("SELECT path FROM note_embeddings WHERE path=?", ("数学/微积分.md",)) is None
    emb_row = db.q1("SELECT path, embedding FROM note_embeddings WHERE path=?", ("高等数学/微积分.md",))
    assert emb_row is not None and emb_row["embedding"] == vec_blob

    # concept_notes & concepts.note_path
    assert db.q("SELECT * FROM concept_notes WHERE note_path LIKE '数学/%'") == []
    cn_rows = db.q("SELECT note_path FROM concept_notes WHERE concept_id=?", (c_calc["id"],))
    assert any(r["note_path"] == "高等数学/微积分.md" for r in cn_rows)
    c_calc_after = db.q1("SELECT note_path FROM concepts WHERE id=?", (c_calc["id"],))
    assert c_calc_after is not None and c_calc_after["note_path"] == "高等数学/微积分.md"

    # 外部笔记双链改写（保留锚点/别名/嵌入；不误改别名链接与代码块内文本）
    phys = store.read_note("物理/波动.md")
    assert phys is not None
    assert "[[高等数学/微积分#定义|微积分基础]]" in phys["content"]
    assert "![[高等数学/级数/傅里叶]]" in phys["content"]
    assert "[[高数别名]]" in phys["content"]
    assert "```markdown\n[[数学/微积分]]\n```" in phys["content"]

    # 内部笔记双链也同步改写且 note_links.dst_path 指向新路径
    calc_note = store.read_note("高等数学/微积分.md")
    assert calc_note is not None
    assert "[[高等数学/级数/傅里叶]]" in calc_note["content"]
    links_phys = store.outlinks("物理/波动.md")
    dsts = {lk["dst_path"] for lk in links_phys}
    assert "高等数学/微积分.md" in dsts
    assert "高等数学/级数/傅里叶.md" in dsts

    # Canvas file 节点同步
    cv = store.read_canvas("总览.canvas")
    cv_files = {n["file"] for n in cv["nodes"]}
    assert cv_files == {"高等数学/微积分.md", "高等数学/级数/傅里叶.md"}


def test_folder_rename_case_only_and_security_guardrails(client):
    """验证大小写重命名（Windows 两步 replace）、循环路径、重名冲突及安全边界拦截。"""
    from app.vault import store

    store.write_note("stm32/gpio.md", "# GPIO\n推挽输出。\n")
    store.write_note("目标目录/已存在.md", "# 已存在\n")

    # 1. 纯大小写重命名（stm32 -> STM32）
    r_case = client.post("/api/notes/folders/rename", json={"old": "stm32", "new": "STM32"})
    assert r_case.status_code == 200, r_case.text
    assert r_case.json()["new_folder"] == "STM32"
    assert "STM32" in r_case.json()["folders"]
    assert store.read_note("STM32/gpio.md") is not None

    # 2. 同名空操作返回 moved_count=0
    r_noop = client.post("/api/notes/folders/rename", json={"old": "STM32", "new": "STM32"})
    assert r_noop.status_code == 200
    assert r_noop.json()["moved_count"] == 0

    # 3. 循环路径拦截（400 ERR_VAULT_FOLDER_CYCLE）
    r_cycle = client.post("/api/notes/folders/rename", json={"old": "STM32", "new": "STM32/外设"})
    assert r_cycle.status_code == 400
    assert r_cycle.json()["error_code"] == "ERR_VAULT_FOLDER_CYCLE"

    # 4. 目标目录已存在（409 ERR_VAULT_TARGET_EXISTS）
    r_exists = client.post("/api/notes/folders/rename", json={"old": "STM32", "new": "目标目录"})
    assert r_exists.status_code == 409
    assert r_exists.json()["error_code"] == "ERR_VAULT_TARGET_EXISTS"

    # 5. 不存在的目录（404 ERR_VAULT_FOLDER_NOT_FOUND）
    r_nf = client.post("/api/notes/folders/rename", json={"old": "不存在目录", "new": "新目录"})
    assert r_nf.status_code == 404
    assert r_nf.json()["error_code"] == "ERR_VAULT_FOLDER_NOT_FOUND"

    # 6. 非目录（指向具体笔记文件 -> 400 ERR_VAULT_NOT_A_FOLDER）
    r_not_dir = client.post("/api/notes/folders/rename", json={"old": "STM32/gpio.md", "new": "新目录"})
    assert r_not_dir.status_code == 400
    assert r_not_dir.json()["error_code"] == "ERR_VAULT_NOT_A_FOLDER"

    # 7. 安全边界拦截：根目录、隐藏目录、内部目录、私密目录、路径穿越
    (store.vault_root() / "_private").mkdir(parents=True, exist_ok=True)
    (store.vault_root() / "_inbox").mkdir(parents=True, exist_ok=True)
    (store.vault_root() / "_memories").mkdir(parents=True, exist_ok=True)
    (store.vault_root() / ".trash").mkdir(parents=True, exist_ok=True)

    for bad_folder, expect_codes in [
        ("", (400,)),
        ("根目录", (400,)),
        (".trash", (400,)),
        (".obsidian", (400,)),
        ("_inbox", (403,)),
        ("_memories", (403,)),
        ("_private", (403,)),
        ("../outside", (400,)),
    ]:
        rr = client.post("/api/notes/folders/rename", json={"old": bad_folder, "new": "安全目标"})
        assert rr.status_code in expect_codes, f"rename {bad_folder!r} got {rr.status_code}: {rr.text}"
        rd = client.delete("/api/notes/folders", params={"folder": bad_folder, "mode": "empty_only"})
        assert rd.status_code in expect_codes, f"delete {bad_folder!r} got {rd.status_code}: {rd.text}"

    # 也不允许把普通目录重命名为私密/内部目录
    r_to_priv = client.post("/api/notes/folders/rename", json={"old": "STM32", "new": "_private/sub"})
    assert r_to_priv.status_code == 403
    assert r_to_priv.json()["error_code"] == "ERR_PRIVATE_VAULT_ISOLATED"


def test_folder_delete_empty_reject_nonempty_move_to_root_and_trash_restore(client):
    """覆盖空删、非空拒删（409 + note_count）、move_to_root（含撞名 -2）与 trash + 回收站还原。"""
    from app import db
    from app.graph import auto_link, graph
    from app.vault import store

    # A. 空文件夹（含空子目录）允许 empty_only 直接安全清理
    client.post("/api/notes/folders", json={"folder": "空目录/空子目录"})
    r_empty = client.delete("/api/notes/folders", params={"folder": "空目录", "mode": "empty_only"})
    assert r_empty.status_code == 200, r_empty.text
    assert r_empty.json()["deleted_folder"] == "空目录"
    assert "空目录" not in r_empty.json()["folders"]
    assert not (store.vault_root() / "空目录").exists()

    # B. 非空文件夹在 empty_only 模式下被 409 拒绝并附带 note_count
    store.write_note("同名笔记.md", "# 根目录已存在的同名笔记\n")
    store.write_note("算法/同名笔记.md", "---\ntags: [动态规划]\n---\n# 算法里的同名笔记\n")
    store.write_note("算法/图论/最短路.md", "# 最短路\n参见 [[算法/同名笔记]]。\n")
    (store.vault_root() / "算法" / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    asyncio.run(auto_link.sync_note_to_graph("算法/同名笔记.md"))

    r_refuse = client.delete("/api/notes/folders", params={"folder": "算法", "mode": "empty_only"})
    assert r_refuse.status_code == 409, r_refuse.text
    err = r_refuse.json()
    assert err["error_code"] == "ERR_VAULT_FOLDER_NOT_EMPTY"
    assert err["params"]["note_count"] == 2
    assert (store.vault_root() / "算法").is_dir()

    # C. mode=move_to_root：笔记移回根目录（撞名自动 -2 不覆盖）、附件移出、双链与知识网保持存活
    r_move = client.delete("/api/notes/folders", params={"folder": "算法", "mode": "move_to_root"})
    assert r_move.status_code == 200, r_move.text
    mdata = r_move.json()
    assert mdata["mode"] == "move_to_root"
    assert mdata["path_map"]["算法/同名笔记.md"] == "同名笔记-2.md"
    assert mdata["path_map"]["算法/图论/最短路.md"] == "最短路.md"
    assert mdata["path_map"]["算法/diagram.png"] == "diagram.png"
    assert not (store.vault_root() / "算法").exists()
    assert (store.vault_root() / "diagram.png").is_file()
    # 原根目录同名笔记未被覆盖
    assert "根目录已存在的同名笔记" in (store.read_note("同名笔记.md") or {}).get("content", "")
    assert "算法里的同名笔记" in (store.read_note("同名笔记-2.md") or {}).get("content", "")
    # 双链自动改写指向 同名笔记-2
    sp_note = store.read_note("最短路.md")
    assert sp_note is not None and "[[同名笔记-2]]" in sp_note["content"]
    # 知识网概念绑定同步到 同名笔记-2.md
    c_dp = graph.find_concept("动态规划")
    assert c_dp is not None and c_dp["note_path"] == "同名笔记-2.md"

    # D. mode=trash：整目录移入回收站、清理索引与纯笔记孤儿概念，且可通过回收站接口无损恢复
    store.write_note("待删专题/量子力学.md", "---\ntags: [量子纠缠独有概念]\n---\n# 量子力学\n波函数。\n")
    asyncio.run(auto_link.sync_note_to_graph("待删专题/量子力学.md"))
    assert graph.find_concept("量子纠缠独有概念") is not None

    r_trash = client.delete("/api/notes/folders", params={"folder": "待删专题", "mode": "trash"})
    assert r_trash.status_code == 200, r_trash.text
    tdata = r_trash.json()
    assert tdata["mode"] == "trash"
    assert tdata["affected_count"] == 1
    assert tdata["trash_paths"] == ["待删专题/量子力学.md"]
    assert not (store.vault_root() / "待删专题").exists()
    assert db.q1("SELECT path FROM notes WHERE path=?", ("待删专题/量子力学.md",)) is None
    assert graph.find_concept("量子纠缠独有概念") is None

    # 回收站可见并可无损恢复
    tr_list = client.get("/api/notes/trash").json()["items"]
    assert any(it["trash_path"] == "待删专题/量子力学.md" for it in tr_list)
    r_restore = client.post("/api/notes/trash/restore", json={"trash_path": "待删专题/量子力学.md"})
    assert r_restore.status_code == 200, r_restore.text
    assert store.read_note("待删专题/量子力学.md") is not None

    # 再次删除同一目录触发回收站撞名（带 14 位时间戳后缀），依然可无损恢复回原路径
    (store.vault_root() / ".trash" / "待删专题" / "量子力学.md").parent.mkdir(parents=True, exist_ok=True)
    (store.vault_root() / ".trash" / "待删专题" / "量子力学.md").write_text("older trash copy", encoding="utf-8")
    r_trash2 = client.delete("/api/notes/folders", params={"folder": "待删专题", "mode": "trash"})
    assert r_trash2.status_code == 200
    stamped_path = r_trash2.json()["trash_paths"][0]
    assert stamped_path != "待删专题/量子力学.md" and stamped_path.startswith("待删专题/量子力学 ")
    r_restore2 = client.post("/api/notes/trash/restore", json={"trash_path": stamped_path})
    assert r_restore2.status_code == 200
    assert r_restore2.json()["note"]["path"] == "待删专题/量子力学.md"


def test_local_model_presets_lan_ports_alias_and_bg_lock(client):
    """验证问题 6：6 大本地模型预置、LM Studio/vLLM 局域网判定、后台禁用锁与 allow_lan_local_llm 别名兼容。"""
    from app import config
    from app.providers import registry
    from app.providers.base import ProviderError

    # 1. PRESETS 包含完整本地推理引擎家族且均标 billing_mode=local
    r_models = client.get("/api/system/models")
    assert r_models.status_code == 200
    presets = r_models.json()["presets"]
    local_presets = [p for p in presets if p.get("billing_mode") == "local"]
    urls = {p["base_url"] for p in local_presets}
    names = " ".join(p["name"] for p in local_presets)
    assert len(local_presets) >= 6
    assert "http://localhost:11434/v1" in urls
    assert "http://localhost:1234/v1" in urls
    assert "http://localhost:8080/v1" in urls
    assert "http://localhost:8000/v1" in urls
    assert "http://localhost:30000/v1" in urls
    for kw in ("Ollama", "LM Studio", "llama.cpp", "vLLM", "SGLang"):
        assert kw in names

    # 2. is_local_model() 识别回环、显式 local 以及局域网私网 IP + 本地推理端口，不误伤公网云端
    assert registry.is_local_model({"provider": "openai", "base_url": "http://localhost:1234/v1"}) is True
    assert registry.is_local_model({"provider": "openai", "base_url": "http://192.168.1.50:1234/v1"}) is True
    assert registry.is_local_model({"provider": "openai", "base_url": "http://10.0.0.8:8000/v1"}) is True
    assert registry.is_local_model({"provider": "openai", "base_url": "http://172.16.2.5:30000/v1"}) is True
    assert registry.is_local_model({"provider": "openai", "base_url": "http://192.168.1.50:8080/v1"}) is True
    assert registry.is_local_model({"provider": "openai", "base_url": "https://api.openai.com/v1"}) is False
    assert registry.is_local_model({"provider": "openai", "base_url": "https://example.com:8000/v1"}) is False

    # 3. allow_lan_local_llm 别名自动归一化同步至 allow_lan_ollama，且 is_lan_allowed("local_llm"/"ollama") 一致
    assert config.is_lan_allowed("local_llm") is False
    assert config.is_lan_allowed("ollama") is False
    r_pref = client.put("/api/system/preferences", json={"privacy": {"allow_lan_local_llm": True}})
    assert r_pref.status_code == 200, r_pref.text
    assert r_pref.json()["privacy"]["allow_lan_ollama"] is True
    assert config.is_lan_allowed("local_llm") is True
    assert config.is_lan_allowed("ollama") is True

    # 4. 本机 LM Studio (:1234) 与局域网 vLLM (:8000) 免强制 Key，且同样受 check_local_model_lock 后台任务锁保护
    m_lms = registry.save_model({
        "name": "LM Studio Qwen",
        "provider": "openai",
        "base_url": "http://localhost:1234/v1",
        "model": "qwen2.5-7b-instruct",
    })
    m_vllm = registry.save_model({
        "name": "LAN vLLM",
        "provider": "openai",
        "base_url": "http://192.168.1.50:8000/v1",
        "model": "llama-3.1-8b",
    })
    assert m_lms["has_key"] is True
    assert m_vllm["has_key"] is True

    # 仅将 chat 路由到 LM Studio / vLLM，未路由给 title / memory 后台任务 -> 必须拦截
    for m_local in (m_lms, m_vllm):
        with pytest.raises(ProviderError) as ei_title:
            registry.check_local_model_lock(m_local, task="title", purpose="title")
        assert ei_title.value.error_code == "ERR_PROVIDER_LOCAL_LOCK_BG"
        assert ei_title.value.status_code == 403

        with pytest.raises(ProviderError) as ei_mem:
            registry.check_local_model_lock(m_local, task="memory", purpose="mem_consolidate")
        assert ei_mem.value.error_code == "ERR_PROVIDER_LOCAL_LOCK_BG"
        assert ei_mem.value.status_code == 403
