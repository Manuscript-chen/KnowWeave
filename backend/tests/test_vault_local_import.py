"""隔离测试：本地笔记导入（单/多文件、目录结构、冲突策略、DOCX/HTML/ZIP+图片重写、安全边界）。"""
from __future__ import annotations

import io
import json
import zipfile


def _make_minimal_docx(paragraphs: list[tuple[str, str | None]]) -> bytes:
    """构造最小合法 .docx 字节流，段落项为 (text, style_id_or_None)。"""
    body_parts: list[str] = []
    for txt, style_id in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style_id}"/></w:pPr>' if style_id else ""
        body_parts.append(f"<w:p>{ppr}<w:r><w:t>{txt}</w:t></w:r></w:p>")
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_parts)}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def _make_tiny_png() -> bytes:
    # 1x1 valid PNG bytes
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff"
        b"\xff?\x00\x05\xfe\x02\xfeA\xe2&\x05\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def test_import_md_txt_gbk_and_folder_structure(client):
    """验证 .md (含 frontmatter/公式/双链)、GBK 编码 .txt 与保留/扁平化目录结构导入。"""
    from app.vault import store

    md_bytes = (
        "---\ntags: [数学/级数]\n---\n# 傅里叶级数\n"
        "公式：$f(x) = \\sum c_n e^{inx}$，见 [[正交基]]。\n"
    ).encode("utf-8")
    txt_gbk = "特征值与特征向量的几何直观。".encode("gb18030")

    res = client.post(
        "/api/notes/import",
        files=[
            ("files", ("傅里叶级数.md", md_bytes, "text/markdown")),
            ("files", ("线性代数速记.txt", txt_gbk, "text/plain")),
        ],
        data={
            "folder": "导入集",
            "rel_paths": json.dumps(["高数/级数/傅里叶级数.md", "线代/线性代数速记.txt"]),
            "preserve_structure": "1",
            "conflict": "rename",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["count"] == 2
    paths = [x["path"] for x in body["imported"]]
    assert "导入集/高数/级数/傅里叶级数.md" in paths
    assert "导入集/线代/线性代数速记.md" in paths

    note_md = store.read_note("导入集/高数/级数/傅里叶级数.md")
    assert note_md is not None
    assert "[[正交基]]" in note_md["content"]
    assert "数学/级数" in (note_md.get("tags") or [])

    note_txt = store.read_note("导入集/线代/线性代数速记.md")
    assert note_txt is not None
    assert note_txt["content"].startswith("# 线性代数速记")
    assert "几何直观" in note_txt["content"]

    # FTS 全文检索立即命中导入内容
    hits = store.search("几何直观")
    assert any(h["path"] == "导入集/线代/线性代数速记.md" for h in hits)

    # 关闭 preserve_structure 时扁平化落入目标目录
    res_flat = client.post(
        "/api/notes/import",
        files=[("files", ("扁平笔记.md", b"# Flat\nhello", "text/markdown"))],
        data={
            "folder": "导入集",
            "rel_paths": json.dumps(["深层/子目录/扁平笔记.md"]),
            "preserve_structure": "0",
            "conflict": "rename",
        },
    )
    assert res_flat.status_code == 200, res_flat.text
    assert res_flat.json()["imported"][0]["path"] == "导入集/扁平笔记.md"


def test_import_conflict_policies_rename_skip_overwrite(client):
    """验证重名冲突三大策略：rename 自动编号 / skip 跳过 / overwrite 覆盖。"""
    from app.vault import store

    store.write_note("学习笔记/微积分.md", "# 微积分\n原始版本\n")

    # 1. rename
    r_ren = client.post(
        "/api/notes/import",
        files=[("files", ("微积分.md", b"# \xe5\xbe\xae\xe7\xa7\xaf\xe5\x88\x86\n\xe6\x96\xb0\xe7\x89\x88\xe6\x9c\xac\n", "text/markdown"))],
        data={"folder": "学习笔记", "conflict": "rename"},
    )
    assert r_ren.status_code == 200, r_ren.text
    assert r_ren.json()["imported"][0]["path"] == "学习笔记/微积分 1.md"
    assert r_ren.json()["imported"][0]["action"] == "renamed"

    # 2. skip
    r_skip = client.post(
        "/api/notes/import",
        files=[("files", ("微积分.md", b"# \xe5\xbe\xae\xe7\xa7\xaf\xe5\x88\x86\n\xe8\xb7\xb3\xe8\xbf\x87\xe7\x89\x88\n", "text/markdown"))],
        data={"folder": "学习笔记", "conflict": "skip"},
    )
    assert r_skip.status_code == 200, r_skip.text
    assert r_skip.json()["count"] == 0
    assert len(r_skip.json()["skipped"]) == 1
    assert "原始版本" in store.read_note("学习笔记/微积分.md")["content"]

    # 3. overwrite
    r_ow = client.post(
        "/api/notes/import",
        files=[("files", ("微积分.md", b"# \xe5\xbe\xae\xe7\xa7\xaf\xe5\x88\x86\n\xe8\xa6\x86\xe7\x9b\x96\xe5\x90\x8e\xe5\x86\x85\xe5\xae\xb9\n", "text/markdown"))],
        data={"folder": "学习笔记", "conflict": "overwrite"},
    )
    assert r_ow.status_code == 200, r_ow.text
    assert r_ow.json()["imported"][0]["action"] == "overwritten"
    assert "覆盖后内容" in store.read_note("学习笔记/微积分.md")["content"]


def test_import_docx_html_and_obsidian_zip_with_image_rewrite(client):
    """验证 .docx / .html 解析转 Markdown，以及 Obsidian .zip 嵌套导入 + 图片原子落库与链接改写。"""
    from app.vault import store

    docx_bytes = _make_minimal_docx([
        ("操作系统导论", "Heading1"),
        ("进程调度负责在就绪队列中选择下一个执行的进程。", None),
    ])
    html_bytes = b"<html><head><title>Web</title><script>alert(1)</script></head><body><h1>TCP</h1><p>Three-way handshake.</p></body></html>"

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(".obsidian/workspace.json", "{}")
        zf.writestr("__MACOSX/._ghost.md", "junk")
        zf.writestr("物理/images/circuit.png", _make_tiny_png())
        zf.writestr(
            "物理/电路笔记.md",
            "# 电路分析\n相对图：![原理](./images/circuit.png)\n嵌入图：![[circuit.png|示意图]]\n",
        )
    zip_bytes = zip_buf.getvalue()

    res = client.post(
        "/api/notes/import",
        files=[
            ("files", ("OS讲义.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
            ("files", ("网络笔记.html", html_bytes, "text/html")),
            ("files", ("obsidian_export.zip", zip_bytes, "application/zip")),
        ],
        data={"folder": "外部导入", "preserve_structure": "1", "conflict": "rename"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["count"] == 3
    paths = [x["path"] for x in body["imported"]]
    assert "外部导入/OS讲义.md" in paths
    assert "外部导入/网络笔记.md" in paths
    assert "外部导入/物理/电路笔记.md" in paths

    os_note = store.read_note("外部导入/OS讲义.md")
    assert "# 操作系统导论" in os_note["content"]
    assert "进程调度" in os_note["content"]

    html_note = store.read_note("外部导入/网络笔记.md")
    assert "Three-way handshake." in html_note["content"]
    assert "alert(1)" not in html_note["content"]

    phy_note = store.read_note("外部导入/物理/电路笔记.md")
    assert "/api/notes/assets/circuit-" in phy_note["content"]
    assert "![示意图](/api/notes/assets/circuit-" in phy_note["content"]
    assert "./images/circuit.png" not in phy_note["content"]


def test_import_security_blocks_traversal_reserved_and_bad_ext(client):
    """验证 zip-slip 路径穿越、保留内部目录、非法扩展名与空上传均被严格拦截。"""
    from app.vault import store

    # 1. 空上传
    r_empty = client.post("/api/notes/import", data={"folder": "测试"})
    assert r_empty.status_code == 400
    assert r_empty.json().get("error_code") == "ERR_KB_UPLOAD_MISSING"

    # 2. 不支持扩展名
    r_bad = client.post(
        "/api/notes/import",
        files=[("files", ("malware.exe", b"MZ\x90\x00", "application/octet-stream"))],
        data={"folder": "测试"},
    )
    assert r_bad.status_code == 400
    assert r_bad.json().get("error_code") == "ERR_INGEST_FORMAT_UNSUPPORTED"

    # 3. 保留内部目录 _memories / _assets / 路径穿越目标
    for bad_folder in ("_memories", "_assets", "../escape", ".obsidian"):
        r_res = client.post(
            "/api/notes/import",
            files=[("files", ("a.md", b"# hi", "text/markdown"))],
            data={"folder": bad_folder},
        )
        assert r_res.status_code == 400, f"folder={bad_folder} should fail: {r_res.text}"

    # 4. Zip-slip 成员路径穿越拦截，合法成员正常导入
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../../outside.md", "# evil")
        zf.writestr("safe/good.md", "# good note")
    r_zip = client.post(
        "/api/notes/import",
        files=[("files", ("mixed.zip", zbuf.getvalue(), "application/zip"))],
        data={"folder": "安全区"},
    )
    assert r_zip.status_code == 200, r_zip.text
    jb = r_zip.json()
    assert jb["count"] == 1
    assert jb["imported"][0]["path"] == "安全区/safe/good.md"
    assert any(e.get("error_code") == "ERR_VAULT_PATH_TRAVERSAL" for e in jb["errors"])
    assert not (store.vault_root().parent / "outside.md").exists()


def test_import_canvas_chunked_frontmatter_links_and_noise_filter(client):
    """验证 .canvas 导入、分批 defer_finalize、frontmatter 双链索引、色码/单字噪点拦截与目录学科归一。"""
    from app.graph import auto_link, curator, subjects
    from app.vault import parser as P, store

    # 1. 噪点标签拦截（#FFFFFF / #Š / #11反问题）
    parsed = P.parse_markdown(
        "---\n核心方法: \"[[多目标优化]]\"\ntags: [多目标优化, FFFFFF]\n---\n"
        "# 论文剖析\n配色用 #FFFFFF 和 #000000，OCR 噪点 #Š，清单 #11反问题。\n",
        "建模知识库/05-论文剖析/2025B.md",
    )
    assert "多目标优化" in parsed["tags"]
    assert "FFFFFF" not in parsed["tags"]
    assert "Š" not in parsed["tags"]
    assert "11反问题" not in parsed["tags"]
    assert any(lk["target"] == "多目标优化" for lk in parsed["links"])

    # 2. 学科归一：剥离知识库后缀而不破坏泛化容器拦截
    assert subjects.is_generic_subject("建模知识库") is True
    assert subjects.normalize_subject("", "多目标优化", note_path="建模知识库/03-概念页/多目标优化.md") == "运筹与建模"
    assert subjects.normalize_subject("", "散点图", note_path="可视化知识库/04-叶子页/散点图.md") == "数据可视化"

    # 3. 章节/分卷不误判重复标签
    assert curator._differs_only_in_series_index("chapter1", "chapter9") is True
    assert curator._differs_only_in_series_index("OpenStax Calculus Vol.1（微积分上册）", "OpenStax Calculus Vol.2（微积分中册）") is True
    assert curator._differs_only_in_series_index("傅里叶级数", "傅里叶级数展开") is False

    # 4. 分批导入 .md + .canvas 并统一 finalize_all
    r1 = client.post(
        "/api/notes/import",
        files=[
            ("files", ("多目标优化.md", "---\ntags: [多目标优化]\n---\n# 多目标优化\n帕累托前沿求解方法。\n".encode("utf-8"), "text/markdown")),
            ("files", ("地图.canvas", json.dumps({"nodes": [], "edges": []}).encode("utf-8"), "application/json")),
        ],
        data={
            "folder": "",
            "rel_paths": json.dumps(["建模知识库/03-概念页/多目标优化.md", "建模知识库/07-画布/地图.canvas"]),
            "defer_finalize": "1",
        },
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["count"] == 2

    r2 = client.post(
        "/api/notes/import",
        files=[
            ("files", ("案例分析.md", "---\n核心方法: \"[[多目标优化]]\"\ntags: [论文剖析]\n---\n# 案例分析\n本模型采用帕累托思路。\n".encode("utf-8"), "text/markdown")),
        ],
        data={
            "folder": "",
            "rel_paths": json.dumps(["建模知识库/05-论文剖析/案例分析.md"]),
            "defer_finalize": "0",
            "finalize_all": "1",
        },
    )
    assert r2.status_code == 200, r2.text
    assert any(c.endswith("地图.canvas") for c in store.list_canvases())
    # Frontmatter [[多目标优化]] 被索引为有效反链
    bl = store.backlinks("建模知识库/03-概念页/多目标优化.md")
    assert any(b["src"] == "建模知识库/05-论文剖析/案例分析.md" for b in bl)
    # 元标签 #论文剖析 被过滤不入图
    assert auto_link.is_meta_tag("论文剖析") is True


def test_ai_audit_and_apply_fixes_links_mentions_subjects_and_respects_folders(client):
    """验证 /api/notes/ai-audit 与 /api/notes/ai-apply：断链纠偏、正文自动补双链、补学科、结构保护整理。"""
    from app.vault import store

    store.write_note("可视化知识库/03-图表枢纽页/相关性热力图.md", "# 相关性热力图\n用于展示变量间相关矩阵。\n")
    store.write_note(
        "可视化知识库/02-可视化场景页/关联分析.md",
        "# 关联分析\n先画相关性热力图扫描全局，再参考 [[03-相关性热力图]]。\n```python\n# 相关性热力图 in code\n```\n",
    )
    store.write_note("散落笔记.md", "# 散落笔记\n讨论动态规划与状态转移。\n")

    # 结构保护：可视化知识库/ 下的笔记不应被拆散
    org = store.suggest_organization(only_root=False)
    vis_moves = [x for x in org if x["path"].startswith("可视化知识库/") and x["changed"]]
    assert vis_moves == []

    # 1. 执行 AI 体检
    r_aud = client.post("/api/notes/ai-audit", json={"use_ai": False})
    assert r_aud.status_code == 200, r_aud.text
    aud = r_aud.json()
    assert aud["ok"] is True
    fixable = aud["broken_links"]["fixable"]
    assert any(f["old_target"] == "03-相关性热力图" and f["suggested_target"] == "相关性热力图" for f in fixable)
    mentions = aud["auto_links"]["unlinked_mentions"]
    assert any(m["src"] == "可视化知识库/02-可视化场景页/关联分析.md" and m["target_title"] == "相关性热力图" for m in mentions)
    subjs = aud["corrections"]["missing_subjects"]
    assert any(s["path"] == "可视化知识库/03-图表枢纽页/相关性热力图.md" and s["suggested_subject"] == "数据可视化" for s in subjs)

    # 2. 执行纠错 + 自动双链 + 学科补齐
    ops = [
        fixable[0],
        next(m for m in mentions if m["target_title"] == "相关性热力图"),
        next(s for s in subjs if s["path"] == "可视化知识库/03-图表枢纽页/相关性热力图.md"),
    ]
    r_app = client.post("/api/notes/ai-apply", json={"ops": ops, "sync_graph": True})
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["applied_count"] == 3

    updated = store.read_note("可视化知识库/02-可视化场景页/关联分析.md")
    assert "[[相关性热力图]]" in updated["content"]
    assert "[[03-相关性热力图]]" not in updated["content"]
    # 代码块内文本绝不被误改
    assert "# 相关性热力图 in code" in updated["content"]
    assert "# [[相关性热力图]] in code" not in updated["content"]

    subj_note = store.read_note("可视化知识库/03-图表枢纽页/相关性热力图.md")
    assert subj_note["frontmatter"].get("subject") == "数据可视化"


def test_import_identical_dedup_folder_images_and_folder_hygiene_ops(client):
    """验证重复导入同内容自动跳过不刷副本、文件夹图片附件重写，以及目录体检清理空目录/外层包装目录/完全重复副本。"""
    from app.vault import store

    # 1. 文件夹上传附带图片 + 同内容重复导入不生成 "xxx 1.md"
    md_bytes = "# 图像测试\n图示：![架构](./imgs/arch.png)\n".encode("utf-8")
    r1 = client.post(
        "/api/notes/import",
        files=[
            ("files", ("arch.png", _make_tiny_png(), "image/png")),
            ("files", ("图像测试.md", md_bytes, "text/markdown")),
        ],
        data={
            "folder": "",
            "rel_paths": json.dumps(["实验/imgs/arch.png", "实验/图像测试.md"]),
            "preserve_structure": "1",
            "conflict": "rename",
        },
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["count"] == 1
    saved_md = store.read_note("实验/图像测试.md")
    assert saved_md is not None
    assert "/api/notes/assets/" in saved_md["content"]

    # 再次以 rename 策略上传完全相同的内容（使用落盘后文本确保逐字节一致），应判定 identical 并跳过
    r2 = client.post(
        "/api/notes/import",
        files=[("files", ("图像测试.md", saved_md["content"].encode("utf-8"), "text/markdown"))],
        data={
            "folder": "",
            "rel_paths": json.dumps(["实验/图像测试.md"]),
            "preserve_structure": "1",
            "conflict": "rename",
        },
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["count"] == 0
    assert any(s.get("reason") == "identical" for s in r2.json()["skipped"])

    # 2. 构造三类真实目录脏乱场景：空目录、外层“知识库/”包装目录、完全同内容重复副本
    store.create_folder("空置目录")
    store.write_note("知识库/建模知识库/01-方法/线性规划.md", "# 线性规划\n目标函数与线性约束。\n")
    store.write_note("实验/线性规划 1.md", "# 线性规划\n目标函数与线性约束。\n")

    aud_res = client.post("/api/notes/ai-audit", json={"use_ai": False})
    assert aud_res.status_code == 200, aud_res.text
    aud = aud_res.json()
    fops = aud["organize"]["folder_ops"]
    op_types = {x["op"] for x in fops}
    assert "delete_empty_folder" in op_types
    assert "unwrap_folder" in op_types
    assert "dedup_note" in op_types

    # 3. 一键执行目录清理：删除空目录、去掉外层包装“知识库/”、回收重复副本
    app_res = client.post("/api/notes/ai-apply", json={"ops": fops, "sync_graph": True})
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["applied_count"] >= 3
    assert "空置目录" not in store.list_folders()
    assert store.read_note("建模知识库/01-方法/线性规划.md") is not None
    assert store.read_note("实验/线性规划 1.md") is None


def test_builtin_ai_harness_vault_curation_and_folder_tools(client):
    """回归验证：内置对话 AI 原生具备笔记库体检、修断链、自动双链、目录治理与知识网同步能力，且严守私密/只读安全红线。"""
    import asyncio
    from app.harness import permissions, protocol, seed, tools
    from app.vault import store

    seed.seed()
    assert "vault_curator" in protocol.SKILL_DISCOVERY_HINTS
    assert all(k in protocol.COLD_TOOL_CATALOG for k in ("audit_vault", "curate_vault", "manage_vault_folders"))

    # 1. 核心热工具仍严格保持 <= 11（保 Prompt Cache），discover_extra_tools 一键配对解锁三件套
    bc_specs = protocol.build_protocol_tool_specs("hybrid_bc", mode="chat", baseline_specs=tools.specs())
    assert len(bc_specs) == 11

    disc_ctx = tools.ToolContext(mode="chat")
    disc_out = asyncio.run(tools.execute("discover_extra_tools", {"tool_name": "audit_vault"}, disc_ctx))
    unlocked_names = {s.name for s in disc_ctx.extra.get("unlocked_cold_tools", [])}
    assert {"audit_vault", "curate_vault", "manage_vault_folders"}.issubset(unlocked_names)
    assert "curate_vault" in disc_out and "manage_vault_folders" in disc_out

    # 2. 构造测试笔记库（含空目录、套娃目录、重复副本、断链、未链接提及与私密目录）
    store.create_folder("待删空目录")
    store.write_note(
        "知识库/建模知识库/01-方法/动态规划.md",
        "---\ntags: ['#FFFFFF']\n---\n# 动态规划\n核心是最优子结构与状态转移方程。\n",
    )
    store.write_note(
        "建模知识库/02-案例/资源分配.md",
        "# 资源分配\n本题可以用动态规划求解，也参考了 [[动态规划-旧名]]。\n",
    )
    store.write_note(
        "知识库/建模知识库/01-方法/线性规划.md",
        "# 线性规划\n单纯形法与对偶理论。\n",
    )
    store.write_note(
        "杂项/线性规划 1.md",
        "# 线性规划\n单纯形法与对偶理论。\n",
    )
    store.write_note("_private/机密日记.md", "# 机密日记\n绝不允许 AI 读取或修改。\n")

    # 3. audit_vault 只读体检（放行 reading 模式，拒绝 _private）
    ro_ctx = tools.ToolContext(mode="reading")
    aud_priv = asyncio.run(tools.execute("audit_vault", {"scope_folder": "_private"}, ro_ctx))
    assert "权限拦截" in aud_priv

    aud_out = asyncio.run(tools.execute("audit_vault", {"include_folders": True}, ro_ctx))
    assert "待删空目录" in aud_out
    assert "套娃目录" in aud_out or "unwrap_folder" in aud_out or "知识库/建模知识库" in aud_out
    assert "动态规划" in aud_out
    assert "机密日记" not in aud_out

    # 4. 只读教学模式物理拦截 curate_vault 与写向 manage_vault_folders，但放行 list
    deny_curate = asyncio.run(
        tools.execute("curate_vault", {"actions": ["clean_empty_folders"]}, ro_ctx)
    )
    assert "权限拦截" in deny_curate
    deny_mv = asyncio.run(
        tools.execute("manage_vault_folders", {"action": "create", "folder": "非法测试"}, ro_ctx)
    )
    assert "权限拦截" in deny_mv
    list_ro_pol, _ = tools.get_effective_policy("manage_vault_folders", mode="reading", args={"action": "list"})
    assert list_ro_pol == "auto"
    list_out = asyncio.run(tools.execute("manage_vault_folders", {"action": "list"}, ro_ctx))
    assert "待删空目录" in list_out
    assert "_private" not in list_out

    # 5. 私密路径在 curate_vault 与 manage_vault_folders 中永久拦截
    chat_ctx = tools.ToolContext(mode="chat")
    priv_curate = asyncio.run(
        tools.execute(
            "curate_vault",
            {"ops": [{"op": "move_note", "path": "_private/机密日记.md", "target_folder": "公开"}]},
            chat_ctx,
        )
    )
    assert "权限拦截" in priv_curate
    priv_folder = asyncio.run(
        tools.execute("manage_vault_folders", {"action": "rename", "folder": "_private", "new_folder": "泄露"}, chat_ctx)
    )
    assert "权限拦截" in priv_folder
    # 敏感路径硬墙检查（.env / .git）
    p_env, _, src_env = permissions.evaluate_permission(
        "manage_vault_folders", {"action": "create", "folder": ".git/hooks"}, mode="chat"
    )
    assert p_env == "deny" and src_env == "safety_guard"

    # 6. 正常自由对话下通过 curate_vault 一键治理（拆套娃、去重、删空目录、补双链、清噪点、补学科、同步知识网）
    cur_out = asyncio.run(
        tools.execute(
            "curate_vault",
            {
                "actions": [
                    "unwrap_wrapper_folders",
                    "dedup_copies",
                    "clean_empty_folders",
                    "insert_autolinks",
                    "clean_noise_tags",
                    "backfill_subjects",
                ],
                "sync_graph": True,
            },
            chat_ctx,
        )
    )
    assert "笔记库治理完成" in cur_out
    assert chat_ctx.extra.get("vault_mutated") is True
    assert "待删空目录" not in store.list_folders()
    assert store.read_note("建模知识库/01-方法/动态规划.md") is not None
    assert store.read_note("杂项/线性规划 1.md") is None
    case_note = store.read_note("建模知识库/02-案例/资源分配.md")
    assert case_note is not None and "[[动态规划]]" in case_note["content"]

    # 7. manage_vault_folders：建目录、批量移动、改名、删除空目录（且拒绝删非空目录）
    cr_out = asyncio.run(
        tools.execute("manage_vault_folders", {"action": "create", "folder": "运筹专题/临时收件"}, chat_ctx)
    )
    assert "已创建目录" in cr_out
    mv_out = asyncio.run(
        tools.execute(
            "manage_vault_folders",
            {
                "action": "move_notes",
                "note_paths": ["建模知识库/02-案例/资源分配.md"],
                "new_folder": "运筹专题/临时收件",
                "sync_graph": True,
            },
            chat_ctx,
        )
    )
    assert "成功 1 篇" in mv_out
    assert store.read_note("运筹专题/临时收件/资源分配.md") is not None

    # 非空目录不可通过 delete_empty 删除
    del_nonempty = asyncio.run(
        tools.execute("manage_vault_folders", {"action": "delete_empty", "folder": "运筹专题/临时收件"}, chat_ctx)
    )
    assert "出错" in del_nonempty or "ERR_" in del_nonempty

    ren_out = asyncio.run(
        tools.execute(
            "manage_vault_folders",
            {"action": "rename", "folder": "运筹专题/临时收件", "new_folder": "运筹专题/精选案例", "sync_graph": True},
            chat_ctx,
        )
    )
    assert "已将目录" in ren_out
    assert store.read_note("运筹专题/精选案例/资源分配.md") is not None


def test_curation_relinks_notes_and_clears_fixed_items_cleanly(client):
    """回归验证：执行补学科/清噪点/枢纽入图后不会把已有双链洗成假断链，且已修复项在复查中彻底清零。"""
    import json
    from app import db
    from app.vault import store

    store.write_note("建模知识库/01-方法/目标节点 (核心).md", "# 目标节点 (核心)\n核心定义。\n")
    store.write_note("建模知识库/02-案例/案例甲.md", "# 案例甲\n这里引用 [[目标节点 (核心)]] 与 [[目标节点 (核心)]]。\n")
    store.write_note(
        "建模知识库/02-案例/案例乙.md",
        "---\ntags: ['#FFFFFF', '建模']\n---\n# 案例乙\n同样引用 [[目标节点 (核心)]]。\n",
    )
    # 模拟旧版导入残留的 SQLite 噪点标签（新版 parser 已在写入时拦截）
    db.exec("UPDATE notes SET tags=? WHERE path=?", (json.dumps(["FFFFFF", "建模"], ensure_ascii=False), "建模知识库/02-案例/案例乙.md"))

    aud1 = client.post("/api/notes/ai-audit", json={"use_ai": False}).json()
    assert aud1["summary"]["resolved_links"] >= 2
    assert aud1["summary"]["missing_subject_count"] >= 3
    assert aud1["summary"]["noise_tags_count"] >= 1
    assert aud1["summary"]["hub_tag_count"] >= 1

    # 执行批量清噪点 + 批量补学科 + 枢纽入图
    ops = [
        {"op": "batch_clean_noise_tags"},
        {"op": "batch_set_subject"},
        *aud1["auto_links"]["hub_tag_candidates"],
    ]
    res = client.post("/api/notes/ai-apply", json={"ops": ops, "sync_graph": True})
    assert res.status_code == 200, res.text
    assert res.json()["applied_count"] >= 3

    # 复查：已修复项必须全部清零，且原有有效双链绝不能因 relink 遗漏变成断链！
    aud2 = client.post("/api/notes/ai-audit", json={"use_ai": False}).json()
    assert aud2["summary"]["broken_links"] == 0, aud2["broken_links"]
    assert aud2["summary"]["resolved_links"] >= 2
    assert aud2["summary"]["missing_subject_count"] == 0
    assert aud2["summary"]["noise_tags_count"] == 0
    assert aud2["summary"]["hub_tag_count"] == 0




