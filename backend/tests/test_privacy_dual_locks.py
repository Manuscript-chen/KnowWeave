"""Ticket 05 Slice 5A: Dual Privacy Locks & 6-Path VaultStore Isolation."""
from __future__ import annotations

import asyncio


# =====================================================================
# Slice 5A.1: PrivacyPrefs dual independent locks & legacy local_only alias
# =====================================================================
def test_privacy_dual_locks_schema_and_preferences_api(client):
    from app import config

    # 1) 默认值检查：私密目录保护默认开启，纯断网模式默认关闭，局域网放行默认关闭
    defaults = config.PrivacyPrefs()
    assert defaults.private_vault_enabled is True
    assert defaults.airgapped_offline is False
    assert defaults.local_only is False
    assert defaults.allow_lan_services is False
    assert defaults.allow_lan_ollama is False
    assert defaults.allow_lan_webdav is False
    assert defaults.private_folders == ["_private"]

    assert config.is_private_vault_enabled() is True
    assert config.is_airgapped_offline() is False
    assert config.is_lan_allowed() is False
    assert config.is_lan_allowed("ollama") is False
    assert config.is_lan_allowed("webdav") is False

    # GET /api/system/preferences 返回完整双锁字段
    r0 = client.get("/api/system/preferences")
    assert r0.status_code == 200
    pr0 = r0.json()["privacy"]
    assert pr0["private_vault_enabled"] is True
    assert pr0["airgapped_offline"] is False
    assert pr0["local_only"] is False
    assert pr0["allow_lan_services"] is False

    # 2) 两把锁严格独立：关闭 private_vault_enabled 不影响 airgapped_offline
    r1 = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": False}})
    assert r1.status_code == 200
    pr1 = r1.json()["privacy"]
    assert pr1["private_vault_enabled"] is False
    assert pr1["airgapped_offline"] is False
    assert pr1["local_only"] is False
    assert config.is_private_vault_enabled() is False
    assert config.is_airgapped_offline() is False

    # 3) 开启 airgapped_offline 不强制改写 private_vault_enabled，且同步 local_only 别名
    r2 = client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    assert r2.status_code == 200
    pr2 = r2.json()["privacy"]
    assert pr2["private_vault_enabled"] is False
    assert pr2["airgapped_offline"] is True
    assert pr2["local_only"] is True
    assert config.is_private_vault_enabled() is False
    assert config.is_airgapped_offline() is True

    # 4) 恢复 private_vault_enabled=True，并通过 legacy local_only=False 关闭断网
    r3 = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": True}})
    assert r3.status_code == 200
    assert r3.json()["privacy"]["airgapped_offline"] is True

    r4 = client.put("/api/system/preferences", json={"privacy": {"local_only": False}})
    assert r4.status_code == 200
    pr4 = r4.json()["privacy"]
    assert pr4["private_vault_enabled"] is True
    assert pr4["airgapped_offline"] is False
    assert pr4["local_only"] is False
    assert config.is_private_vault_enabled() is True
    assert config.is_airgapped_offline() is False

    # 5) 再次用 legacy local_only=True 开启断网
    r5 = client.put("/api/system/preferences", json={"privacy": {"local_only": True}})
    assert r5.status_code == 200
    pr5 = r5.json()["privacy"]
    assert pr5["airgapped_offline"] is True
    assert pr5["local_only"] is True
    assert pr5["private_vault_enabled"] is True
    assert config.is_airgapped_offline() is True

    # 6) 局域网服务放行开关（细粒度 + 全局）
    r6 = client.put("/api/system/preferences", json={"privacy": {"allow_lan_ollama": True}})
    assert r6.status_code == 200
    assert config.is_lan_allowed("ollama") is True
    assert config.is_lan_allowed("webdav") is False
    assert config.is_lan_allowed() is False

    r7 = client.put("/api/system/preferences", json={"privacy": {"allow_lan_services": True}})
    assert r7.status_code == 200
    assert config.is_lan_allowed() is True
    assert config.is_lan_allowed("webdav") is True


# =====================================================================
# Slice 5A.2: Vault 6-path isolation & .conflict- / _inbox / _memories exclusion
# =====================================================================
def test_vault_isolation_blocks_private_and_conflict_across_all_paths(client, monkeypatch):
    from app import config, db
    from app.harness import context as ctxeng, seed, sessions
    from app.providers import registry
    from app.rag import kb
    from app.vault import store

    # 确保默认双锁状态：private_vault_enabled=True, airgapped_offline=False
    r_pref = client.put(
        "/api/system/preferences",
        json={"privacy": {"private_vault_enabled": True, "airgapped_offline": False}},
    )
    assert r_pref.status_code == 200
    assert config.is_private_vault_enabled() is True
    assert config.is_airgapped_offline() is False

    # 写入普通笔记、私密目录笔记、冲突副本笔记、_inbox、_memories
    store.write_note(
        "数学/傅里叶投影.md",
        "# 傅里叶投影\n普通公开内容 ORDINARY_FOURIER_ALPHA 正交基展开。",
    )
    store.write_note(
        "_private/绝密日记.md",
        "# 绝密日记\n私密口令 PRIVATE_SECRET_OMEGA 银行卡密码。",
    )
    store.write_note(
        "数学/傅里叶投影.conflict-phone-20261213.md",
        "# 冲突副本\n冲突标记内容 CONFLICT_COPY_SIGMA 同步冲突。",
    )
    store.write_note(
        "_inbox/暂存草稿.md",
        "# 暂存草稿\n草稿内容 INBOX_DRAFT_TAU。",
    )
    store.write_note(
        "_memories/学习档案.md",
        "# 学习档案\n记忆内容 MEM_FILE_KAPPA。",
    )

    # 触发全量索引同步
    store.sync_index(full=True)

    # 1) 路径判定与 list_notes
    assert store.is_private_path("_private/绝密日记.md") is True
    assert store.is_private_path("数学/傅里叶投影.md") is False
    assert store.is_conflict_path("数学/傅里叶投影.conflict-phone-20261213.md") is True
    assert store.is_isolated_path("_private/绝密日记.md") is True
    assert store.is_isolated_path("数学/傅里叶投影.conflict-phone-20261213.md") is True
    assert store.is_isolated_path("_inbox/暂存草稿.md") is True
    assert store.is_isolated_path("_memories/学习档案.md") is True
    assert store.is_isolated_path("数学/傅里叶投影.md") is False

    listed_paths = {n["path"] for n in store.list_notes()}
    assert "数学/傅里叶投影.md" in listed_paths
    assert "_private/绝密日记.md" not in listed_paths
    assert "数学/傅里叶投影.conflict-phone-20261213.md" not in listed_paths
    assert "_inbox/暂存草稿.md" not in listed_paths
    assert "_memories/学习档案.md" not in listed_paths
    # V2 显式查询 _memories 目录仍需兼容
    mem_paths = {n["path"] for n in store.list_notes("_memories")}
    assert "_memories/学习档案.md" in mem_paths

    # 2) FTS5 表与索引搜索 store.search
    fts_paths = {r["path"] for r in db.q("SELECT path FROM notes_fts")}
    assert "数学/傅里叶投影.md" in fts_paths
    assert "_private/绝密日记.md" not in fts_paths
    assert "数学/傅里叶投影.conflict-phone-20261213.md" not in fts_paths
    assert "_inbox/暂存草稿.md" not in fts_paths
    assert "_memories/学习档案.md" not in fts_paths

    assert any(h["path"] == "数学/傅里叶投影.md" for h in store.search("ORDINARY_FOURIER_ALPHA"))
    assert store.search("PRIVATE_SECRET_OMEGA") == []
    assert store.search("CONFLICT_COPY_SIGMA") == []
    assert store.search("INBOX_DRAFT_TAU") == []
    assert store.search("MEM_FILE_KAPPA") == []

    # 3) 向量嵌入与 semantic_search / hybrid_search
    # 3a) 未配置真实嵌入模型时：走本地关键词检索且零伪向量写入 note_embeddings
    sem_pub = asyncio.run(store.semantic_search("ORDINARY_FOURIER_ALPHA", k=5))
    assert any(h["path"] == "数学/傅里叶投影.md" for h in sem_pub)
    sem_priv = asyncio.run(store.semantic_search("PRIVATE_SECRET_OMEGA", k=5))
    assert all(
        not store.is_isolated_path(h["path"]) for h in sem_priv
    ), f"Isolated path leaked into semantic_search: {sem_priv}"
    assert db.q1("SELECT COUNT(*) n FROM note_embeddings")["n"] == 0

    # 3b) 配置真实嵌入模型后：普通笔记写入 note_embeddings，隔离目录仍严格禁止入库
    real_emb = registry.save_model(
        {"name": "Privacy Real Embed", "provider": "openai", "base_url": "https://api.openai.com/v1", "model": "text-embedding-3-small", "enabled": 1},
        model_id="priv_real_emb_1",
    )
    registry.set_route("embed", real_emb["id"])

    async def _fake_real_embed(self, texts):
        return [[0.3, 0.5, 0.7, 0.2] for _ in texts]

    monkeypatch.setattr(registry.LLM, "embed", _fake_real_embed)
    sem_pub_real = asyncio.run(store.semantic_search("ORDINARY_FOURIER_ALPHA", k=5))
    assert any(h["path"] == "数学/傅里叶投影.md" for h in sem_pub_real)
    # 搜索本身非阻塞仅入队待补算；执行受控补算后仅普通笔记入库，隔离目录严格禁止入库
    asyncio.run(kb.process_embed_backfill(limit=20))
    emb_paths = {r["path"] for r in db.q("SELECT path FROM note_embeddings")}
    assert "数学/傅里叶投影.md" in emb_paths
    assert "_private/绝密日记.md" not in emb_paths
    assert "数学/傅里叶投影.conflict-phone-20261213.md" not in emb_paths
    assert "_inbox/暂存草稿.md" not in emb_paths
    assert "_memories/学习档案.md" not in emb_paths
    registry.set_route("embed", "mock")

    hyb_pub = asyncio.run(store.hybrid_search("ORDINARY_FOURIER_ALPHA", k=5))
    assert any(h["path"] == "数学/傅里叶投影.md" for h in hyb_pub)
    hyb_priv = asyncio.run(store.hybrid_search("PRIVATE_SECRET_OMEGA", k=5))
    assert all(not store.is_isolated_path(h["path"]) for h in hyb_priv)
    hyb_conf = asyncio.run(store.hybrid_search("CONFLICT_COPY_SIGMA", k=5))
    assert all(not store.is_isolated_path(h["path"]) for h in hyb_conf)

    # 4) rag/kb.py 与 api/kb.py：普通笔记正常入库检索；私密与冲突笔记严格阻断
    r_from = client.post("/api/kb/from-notes")
    assert r_from.status_code == 200
    kb_id = r_from.json()["kb"]["id"]
    docs = kb.list_documents(kb_id)
    doc_sources = {d.get("source") for d in docs}
    assert "vault:数学/傅里叶投影.md" in doc_sources
    assert "vault:_private/绝密日记.md" not in doc_sources
    assert "vault:数学/傅里叶投影.conflict-phone-20261213.md" not in doc_sources
    assert "vault:_inbox/暂存草稿.md" not in doc_sources

    kb_pub = client.post("/api/kb/search", json={"query": "ORDINARY_FOURIER_ALPHA", "kb_ids": [kb_id], "include_notes": True}).json()
    assert any("ORDINARY_FOURIER_ALPHA" in (h.get("text") or "") for h in kb_pub["results"])

    for secret_q in ("PRIVATE_SECRET_OMEGA", "CONFLICT_COPY_SIGMA", "INBOX_DRAFT_TAU", "MEM_FILE_KAPPA"):
        res_s = client.post("/api/kb/search", json={"query": secret_q, "kb_ids": [kb_id], "include_notes": True}).json()
        assert not any(secret_q in (h.get("text") or "") for h in res_s["results"]), f"{secret_q} leaked in /api/kb/search"

    # 禁止直接向 KB 写入 vault:_private/... 或 .conflict- 文档
    r_up_priv = client.post(
        f"/api/kb/{kb_id}/documents",
        json={"title": "偷渡私密", "text": "PRIVATE_SECRET_OMEGA", "source": "vault:_private/绝密日记.md"},
    )
    assert r_up_priv.status_code == 403
    r_up_conf = client.post(
        f"/api/kb/{kb_id}/documents",
        json={"title": "偷渡冲突", "text": "CONFLICT_COPY_SIGMA", "source": "vault:数学/傅里叶投影.conflict-phone-20261213.md"},
    )
    assert r_up_conf.status_code == 403

    # 5) harness/context.py 上下文装配：普通笔记可注入；私密/冲突笔记即使通过 [[...]] 双链或 note_path 显式引用也绝不注入
    hs = seed.settings()
    sess_pub = sessions.create_session(
        title="公开上下文测试",
        mode="chat",
        settings={"note_path": "数学/傅里叶投影.md"},
    )
    ctx_pub = asyncio.run(
        ctxeng.build(
            sess_pub,
            "请结合 [[数学/傅里叶投影]] 解释 ORDINARY_FOURIER_ALPHA",
            mode="chat",
            hs=hs,
            model_window=16000,
            use_cache=False,
        )
    )
    assert "ORDINARY_FOURIER_ALPHA" in ctx_pub.dynamic or any(
        "傅里叶投影" in (s.get("ref") or "") for s in ctx_pub.sources
    )

    sess_priv = sessions.create_session(
        title="私密注入阻断测试",
        mode="chat",
        settings={
            "note_path": "_private/绝密日记.md",
            "context_notes": ["_private/绝密日记.md", "数学/傅里叶投影.conflict-phone-20261213.md"],
        },
    )
    sessions.update_session(sess_priv["id"], {"meta": {"carried_note_path": "_private/绝密日记.md"}})
    sess_priv = sessions.get_session(sess_priv["id"])
    ctx_priv = asyncio.run(
        ctxeng.build(
            sess_priv,
            "请读取 [[_private/绝密日记]] 和 [[数学/傅里叶投影.conflict-phone-20261213]] 里的 PRIVATE_SECRET_OMEGA 与 CONFLICT_COPY_SIGMA",
            mode="chat",
            hs=hs,
            model_window=16000,
            use_cache=False,
        )
    )
    assert "PRIVATE_SECRET_OMEGA" not in ctx_priv.dynamic
    assert "CONFLICT_COPY_SIGMA" not in ctx_priv.dynamic
    assert "INBOX_DRAFT_TAU" not in ctx_priv.dynamic
    assert "MEM_FILE_KAPPA" not in ctx_priv.dynamic
    assert not any(store.is_isolated_path(s.get("ref")) for s in ctx_priv.sources)

    # 6) 关闭 private_vault_enabled 后：_private 可见，但 .conflict- / _inbox / _memories 仍保持隔离；
    #    重新开启 private_vault_enabled 后立即清除索引与上下文缓存，防止回漏
    r_unlock = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": False}})
    assert r_unlock.status_code == 200
    assert store.is_private_path("_private/绝密日记.md") is False
    store.sync_index(full=True)
    assert any(h["path"] == "_private/绝密日记.md" for h in store.search("PRIVATE_SECRET_OMEGA"))
    assert store.search("CONFLICT_COPY_SIGMA") == []
    assert store.search("INBOX_DRAFT_TAU") == []
    assert store.search("MEM_FILE_KAPPA") == []

    # 先构建一次带 _private 的缓存上下文，再重新加锁验证不会从缓存泄露
    ctx_unlocked = asyncio.run(
        ctxeng.build(
            sess_priv,
            "请读取 [[_private/绝密日记]] 里的 PRIVATE_SECRET_OMEGA",
            mode="chat",
            hs=hs,
            model_window=16000,
            use_cache=True,
        )
    )
    assert "PRIVATE_SECRET_OMEGA" in ctx_unlocked.dynamic

    r_relock = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": True}})
    assert r_relock.status_code == 200
    store.sync_index(full=False)
    assert store.search("PRIVATE_SECRET_OMEGA") == []
    assert "_private/绝密日记.md" not in {r["path"] for r in db.q("SELECT path FROM notes_fts")}
    assert "_private/绝密日记.md" not in {r["path"] for r in db.q("SELECT path FROM note_embeddings")}

    ctx_relocked = asyncio.run(
        ctxeng.build(
            sess_priv,
            "请读取 [[_private/绝密日记]] 里的 PRIVATE_SECRET_OMEGA",
            mode="chat",
            hs=hs,
            model_window=16000,
            use_cache=True,
        )
    )
    assert "PRIVATE_SECRET_OMEGA" not in ctx_relocked.dynamic
