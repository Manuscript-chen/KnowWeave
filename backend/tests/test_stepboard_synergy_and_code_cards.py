"""Ticket 14 vertical-slice TDD tests:
1. Stepboard multi-skill synergy (zero 4-sentence cap, token headroom, unclosed SVG guard, multi-skill + RAG + citations + quiz).
2. Faithful session logic DAG (zero 2-char/generic substring ghost prereq nodes across hundreds of concepts; casual chitchat stays empty).
3. Inline code practice cards & isolated sandbox iframe runner (zero same-origin new Function/eval; strict sandbox="allow-scripts" contract).
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path


def test_stepboard_skill_and_prompts_remove_four_sentence_cap_and_support_synergy(client):
    """Slice 1: `visual` skill and `prompts.build_static` contain zero 4-sentence truncation locks
    and explicitly allow Stepboard diagrams to compose with deep prose, [n] citations, and co-enabled skills.
    """
    from app.harness import prompts, seed

    seed.seed()
    skills = client.get("/api/harness/skills").json()
    vis = next((s for s in skills if s["id"] == "visual"), None)
    assert vis is not None
    vis_instr = vis["instructions"]

    # Zero legacy 4-sentence / mutual-exclusion locks
    for forbidden in ("正文不超过 4 句", "正文不超过4句", "图前 1–2 句", "图后可选 1 句"):
        assert forbidden not in vis_instr, f"Legacy prose cap still present in visual skill: {forbidden}"

    # Must explicitly state diagram + deep derivation prose + [n] citations + co-enabled skills synergy
    assert "stepboard" in vis_instr.lower()
    assert "[n]" in vis_instr or "[1]" in vis_instr
    assert "正文" in vis_instr and ("协同" in vis_instr or "并存" in vis_instr or "同时" in vis_instr)

    # Check prompts.build_static at visual_level=3 for zh-CN, en, ja — no 2-3 sentence truncation cap
    hs_v3 = {
        "strictness": "balanced",
        "visual_level": 3,
        "extension": {"hops": 1, "branches": 2, "new_terms": 3, "difficulty_delta": 1},
    }
    persona = prompts.get_persona("assistant")
    static_zh = prompts.build_static(persona, "tutor", hs_v3, [], session_settings={"visual_level": 3, "language": "zh-CN"})
    assert "再用 2–3 句" not in static_zh
    assert "2-3 句" not in static_zh
    assert "stepboard" in static_zh.lower()

    static_en = prompts.build_static(persona, "tutor", hs_v3, [], session_settings={"visual_level": 3, "language": "en"})
    assert "concise text" not in static_en.lower()
    assert "stepboard" in static_en.lower()

    static_ja = prompts.build_static(persona, "tutor", hs_v3, [], session_settings={"visual_level": 3, "language": "ja"})
    assert "簡潔な解説" not in static_ja
    assert "stepboard" in static_ja.lower()


def test_unclosed_stepboard_svg_closing_guard_preserves_prose_and_citations():
    """Slice 2: Post-processing closes truncated/unclosed ```stepboard SVG blocks cleanly
    without losing trailing multi-paragraph prose, [1] citations, or ```quiz blocks.
    """
    from app.harness import expression

    # Case A: truncated mid-SVG at EOF without </g>, </svg>, or closing ```
    truncated = (
        "我们先看核心机制。\n\n"
        "```stepboard\n"
        "title: 补码环形表盘\n"
        "alt: 8 位表盘演示模运算\n"
        "steps: 建环 | 逆元\n"
        '<svg viewBox="0 0 600 320">\n'
        '  <g data-step="2">\n'
        '    <rect x="20" y="20" width="120" height="40"/>\n'
        '    <text x="80" y="45">溢出边界'
    )
    fixed_a, changed_a = expression.close_unclosed_stepboard_blocks(truncated)
    assert changed_a is True
    assert "</text>" in fixed_a
    assert "</g>" in fixed_a
    assert "</svg>" in fixed_a
    assert fixed_a.rstrip().endswith("```")

    # Case B: </svg> finished, model forgot closing ``` before trailing prose + [1] + ```quiz
    missing_fence = (
        "先看分步图示。\n\n"
        "```stepboard\n"
        "title: 模运算加法环\n"
        "alt: 256 格环形结构\n"
        "steps: 建环 | 减法转加法\n"
        '<svg viewBox="0 0 600 280"><circle cx="150" cy="140" r="80"/></svg>\n\n'
        "下面展开完整推导：根据同余定义 $a - b \\equiv a + (2^n - b) \\pmod{2^n}$ [1]。\n\n"
        "```quiz\n"
        '{"question": "8 位补码最小值是多少？", "options": ["-128", "-127", "0", "127"], "answer": 0, "explanation": "10000000 对应 -128"}\n'
        "```"
    )
    sanitized_b, cats_b = expression.sanitize_learner_text(missing_fence, user_text="推导补码")
    assert "stepboard_autoclose" in cats_b
    # Stepboard fence must close right after </svg>, leaving trailing prose & [1] & quiz outside the stepboard fence
    m_sb = re.search(r"```stepboard\s*\n([\s\S]*?)```", sanitized_b)
    assert m_sb is not None
    assert "</svg>" in m_sb.group(1)
    assert "下面展开完整推导" not in m_sb.group(1)
    assert "下面展开完整推导" in sanitized_b and "[1]" in sanitized_b
    assert "```quiz" in sanitized_b

    # Case C: already properly closed stepboard + prose passes through untouched
    valid = (
        "引言段。\n\n```stepboard\ntitle: T\nalt: A\nsteps: S1\n"
        '<svg viewBox="0 0 600 260"><circle cx="100" cy="100" r="40"/></svg>\n```\n\n'
        "第一段推导 [1]。\n\n第二段推导。\n\n第三段边界。\n\n第四段算例。\n\n第五段总结。"
    )
    fixed_c, changed_c = expression.close_unclosed_stepboard_blocks(valid)
    assert changed_c is False
    assert fixed_c == valid


def test_stepboard_rag_and_auxiliary_skill_synergy_single_turn(client):
    """Slice 3: Enabling Stepboard (`visual`) + RAG KB + an auxiliary skill (`quiz_check`) in one turn
    yields ALL of: closed ```stepboard SVG, multi-paragraph deep derivation prose (>4 sentences),
    [1] citation backed by `sources`, and follow-up ```quiz block, with high output token headroom
    and KV prefix reuse intact.
    """
    from app.harness import agent, sessions

    # Create a real KB with a document so RAG genuinely retrieves <sources> [1]
    kb = client.post("/api/kb", json={"name": "数字逻辑与补码教材", "description": "补码与模运算参考教材"}).json()
    kb_id = kb["id"]
    up = client.post(
        f"/api/kb/{kb_id}/documents",
        json={
            "title": "8 位补码与模 256 加法讲义",
            "text": (
                "8 位补码为什么把减法转成模 256 加法？\n"
                "在 8 位固定字长系统中，256 个位模式构成模 256 同余环。减法 a - b 可以等价改写为加上模 256 下的加法逆元：\n"
                "a - b ≡ a + (256 - b) (mod 256)。\n"
                "因此硬件只需要一套加法器电路就能同时完成补码加法与减法。对于 8 位有符号整数，最高位具有负权 -128，"
                "表示范围为 -128 到 +127，10000000 唯一表示 -128 且不存在负零；当 127 加 1 时沿模 256 环绕回 -128 产生有符号溢出。"
            ),
        },
    )
    assert up.status_code == 200

    sess = client.post(
        "/api/chat/sessions",
        json={"mode": "chat", "title": "补码多能力协奏", "model_id": "mock", "kb_ids": [kb_id]},
    ).json()
    sid = sess["id"]

    async def _collect(gen):
        return [ev async for ev in gen]

    # Turn 1 baseline (no skills) to prime prefix cache
    ev1 = asyncio.run(_collect(agent.run_turn(sid, "先简单介绍一下补码的定义", skills=[])))
    assert any(e.get("type") == "done" for e in ev1)

    # Turn 2: Stepboard + RAG + quiz_check co-enabled simultaneously
    ev2 = asyncio.run(
        _collect(
            agent.run_turn(
                sid,
                "请详细推导 8 位补码为什么把减法转成模 256 加法，并结合教材出处出一道随堂练习",
                skills=["visual", "quiz_check"],
            )
        )
    )

    sk_evs = [e for e in ev2 if e.get("type") == "skills_active"]
    assert sk_evs
    active_ids = {x["id"] for x in sk_evs[0].get("skills", [])}
    assert {"visual", "quiz_check"}.issubset(active_ids)

    src_evs = [e for e in ev2 if e.get("type") == "sources"]
    assert src_evs and len(src_evs[-1].get("sources") or []) >= 1

    usage_evs = [e for e in ev2 if e.get("type") == "usage"]
    assert usage_evs
    u2 = usage_evs[-1]
    assert u2.get("prefix_reused") is True
    assert int(u2.get("max_output_headroom") or 0) >= 20480

    # Check persisted final assistant reply
    msgs = sessions.list_messages(sid)
    ai_reply = [m for m in msgs if m["role"] == "assistant"][-1]["content"]

    # 1) Closed stepboard SVG block
    sb_match = re.search(r"```stepboard\s*\n([\s\S]*?)```", ai_reply)
    assert sb_match is not None and "<svg" in sb_match.group(1) and "</svg>" in sb_match.group(1)

    # 2) Multi-paragraph deep derivation prose (>4 sentences) outside stepboard & quiz
    prose_only = re.sub(r"```[\s\S]*?```", "", ai_reply).strip()
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", prose_only) if len(p.strip()) >= 12]
    sentences = [s.strip() for s in re.split(r"[。！？!?]+", prose_only) if len(s.strip()) >= 6]
    assert len(paragraphs) >= 3, f"Expected multi-paragraph prose, got {len(paragraphs)} paragraphs"
    assert len(sentences) >= 5, f"Expected >4 sentences (no 4-sentence cap), got {len(sentences)} sentences"

    # 3) [1] RAG citation present
    assert "[1]" in prose_only

    # 4) Co-enabled follow-up ```quiz block present and valid JSON
    q_match = re.search(r"```quiz\s*\n([\s\S]*?)```", ai_reply)
    assert q_match is not None
    q_obj = json.loads(q_match.group(1).strip())
    assert q_obj.get("question") and isinstance(q_obj.get("options"), list)


def test_faithful_logic_dag_zero_ghost_substring_prereqs_and_calm_on_casual_chat(client):
    """Slice 4: With 200+ unrelated multi-subject concepts (including 2-char traps like 系统/方法/问题/控制)
    in the database:
    - A single-topic study session NEVER injects ghost prerequisite steps or unrelated concept_ids via 2-char substring collision;
    - A casual chitchat session stays completely empty (is_empty=True, nodes=[]);
    - A session genuinely anchored on a real concept with a real prerequisite still links faithfully.
    """
    from app.graph import graph as G
    from app.harness import sessions

    async def _seed_many_concepts():
        # Seed 2-char generic trap concepts with unrelated discipline prerequisites
        traps = [
            ("系统", "自动控制理论", "经典控制系统导论"),
            ("方法", "社会学研究", "定性田野调查方法论"),
            ("问题", "哲学史", "先秦名家辩证法"),
            ("控制", "航空航天工程", "飞行器姿态动力学"),
            ("模型", "宏观经济学", "IS-LM 宏观均衡前提"),
            ("结构", "有机化学", "杂化轨道空间构型"),
            ("状态", "热力学", "热力学第零定律"),
            ("平衡", "生物化学", "酶促反应米氏方程"),
        ]
        for trap_name, subj, pre_name in traps:
            c_pre = await G.upsert_concept(pre_name, subj, f"{pre_name} 基础")
            c_trap = await G.upsert_concept(trap_name, subj, f"{subj}中的{trap_name}")
            G.add_link(c_pre["id"], c_trap["id"], "prereq", f"{pre_name} -> {trap_name}", confirmed=True)

        # Seed 210+ additional unrelated multi-discipline concepts
        subjects = ["生物学", "经济学", "有机化学", "历史学", "天体物理", "法学", "建筑学"]
        for i in range(210):
            subj = subjects[i % len(subjects)]
            await G.upsert_concept(f"{subj}专项概念_{i:03d}", subj, f"{subj} 知识点 {i}")

        # Seed one genuinely specific target concept with a real prerequisite
        c_mod = await G.upsert_concept("模运算与同余类", "计算机组成原理", "有限环模运算基础")
        c_tc = await G.upsert_concept("二进制补码表示", "计算机组成原理", "固定位宽补码编码")
        G.add_link(c_mod["id"], c_tc["id"], "prereq", "补码依赖模运算同余类", confirmed=True)

    asyncio.run(_seed_many_concepts())

    ghost_prereq_names = {
        "经典控制系统导论",
        "定性田野调查方法论",
        "先秦名家辩证法",
        "飞行器姿态动力学",
        "IS-LM 宏观均衡前提",
        "杂化轨道空间构型",
        "热力学第零定律",
        "酶促反应米氏方程",
    }
    trap_names = {"系统", "方法", "问题", "控制", "模型", "结构", "状态", "平衡"}
    trap_ids = {c["id"] for c in G.list_concepts() if c["name"] in trap_names}

    # 1) Single-topic study session containing generic words "系统/方法/问题/控制/模型/状态"
    s1 = client.post("/api/chat/sessions", json={"mode": "chat", "title": "哈希表冲突解决"}).json()
    sessions.add_message(
        s1["id"],
        "user",
        "请讲一下开放定址法和拉链法怎么解决哈希碰撞问题，这种方法在系统内存里怎么控制探测状态和模型结构？",
    )
    sessions.add_message(
        s1["id"],
        "assistant",
        "### 开放定址与拉链法的核心对比\n\n"
        "哈希表发生碰撞时，拉链法在每个槽位挂一条链表，而开放定址法通过线性探测或二次探测寻找下一个空闲槽位。\n\n"
        "### 装载因子与缓存局部性\n\n"
        "当装载因子超过 0.75 时，开放定址法的探测聚集会迅速抬高查询延迟，需要及时扩容重哈希。",
    )

    dag1 = client.get(f"/api/chat/sessions/{s1['id']}/logic-chain").json()
    assert dag1["is_empty"] is False
    assert len(dag1["nodes"]) == 1
    for nd in dag1["nodes"]:
        assert nd.get("concept_id") not in trap_ids, f"Ghost 2-char concept_id attached: {nd}"
        for ds in nd.get("detail_steps") or []:
            assert ds.get("title") not in ghost_prereq_names, f"Ghost prereq injected: {ds}"
            assert ds.get("badge") != "前置基石" or ds.get("title") not in ghost_prereq_names

    # 2) Casual chitchat session stays completely empty (even if it mentions generic words like 方法/问题/状态)
    s2 = client.post("/api/chat/sessions", json={"mode": "chat", "title": "新对话"}).json()
    sessions.add_message(s2["id"], "user", "你好，今天天气真好，就是有点累，最近状态一般，随便聊聊吧")
    sessions.add_message(s2["id"], "assistant", "你好！累了就先放松歇一会儿，不用勉强自己，随时想聊点轻松的话题我都陪你。")
    sessions.add_message(s2["id"], "user", "谢谢你，待会儿吃完饭再说，晚安")
    sessions.add_message(s2["id"], "assistant", "不客气，好好吃顿饭休息一下，晚安！")

    dag2 = client.get(f"/api/chat/sessions/{s2['id']}/logic-chain").json()
    assert dag2["is_empty"] is True
    assert dag2["nodes"] == []
    assert dag2["edges"] == []

    # 3) Session genuinely anchored on "二进制补码表示" still attaches its real prerequisite "模运算与同余类"
    s3 = client.post(
        "/api/chat/sessions",
        json={"mode": "tutor", "title": "二进制补码表示", "topic": "二进制补码表示"},
    ).json()
    sessions.add_message(s3["id"], "user", "请详细推导二进制补码表示为什么能把减法转成加法")
    sessions.add_message(
        s3["id"],
        "assistant",
        "### 补码的同余环模型\n\n在 8 位系统里，减法等价于加上模 256 的加法逆元。",
    )
    dag3 = client.get(f"/api/chat/sessions/{s3['id']}/logic-chain").json()
    assert dag3["is_empty"] is False
    assert len(dag3["nodes"]) == 1
    prereq_titles = [ds["title"] for ds in dag3["nodes"][0].get("detail_steps") or [] if ds.get("badge") == "前置基石"]
    assert "模运算与同余类" in prereq_titles
    assert not (set(prereq_titles) & ghost_prereq_names)


def test_frontend_code_runner_uses_isolated_sandbox_iframe_without_same_origin_or_new_function():
    """Slice 5: Frontend lightweight JS runner (`code_ide.js` & `code_practice_deck.js`) completely eliminates
    same-origin `new Function` / `eval(` execution and uses an isolated `<iframe sandbox="allow-scripts">`
    (strictly without `allow-same-origin`) + `postMessage` bridge, and exposes inline code card detection.
    """
    wt_root = Path(__file__).resolve().parents[2]
    code_ide_src = (wt_root / "frontend" / "js" / "code_ide.js").read_text(encoding="utf-8")
    deck_src = (wt_root / "frontend" / "js" / "code_practice_deck.js").read_text(encoding="utf-8")
    chat_view_src = (wt_root / "frontend" / "js" / "chat_view.js").read_text(encoding="utf-8")

    # 1) ZERO same-origin `new Function` or `eval(` anywhere in code_ide.js or code_practice_deck.js
    for fname, src in (("code_ide.js", code_ide_src), ("code_practice_deck.js", deck_src)):
        assert not re.search(r"\bnew\s+Function\b", src), f"Unsafe same-origin `new Function` found in {fname}"
        assert not re.search(r"(?<![.\w])eval\s*\(", src), f"Unsafe `eval(` found in {fname}"

    # 2) Isolated sandbox iframe contract: sandbox="allow-scripts" WITHOUT allow-same-origin + postMessage
    assert "export function runSandboxedJsInIframe" in code_ide_src
    assert "'allow-scripts'" in code_ide_src or '"allow-scripts"' in code_ide_src
    assert "allow-same-origin" not in code_ide_src
    assert "postMessage" in code_ide_src

    # 3) Inline expandable code practice card contract in code_practice_deck.js & chat_view.js
    assert "export function detectInlineCodeCard" in deck_src
    assert "data-inline-code-card" in chat_view_src
    assert "detectInlineCodeCard" in chat_view_src

    # 4) Mobile direct LLM visual skill also has zero 4-sentence cap
    mobile_llm_src = (wt_root / "frontend" / "js" / "mobile_direct_llm.js").read_text(encoding="utf-8")
    assert "正文不超过 4 句" not in mobile_llm_src
    assert "<= 4 sentences" not in mobile_llm_src
    assert "合計4文以内" not in mobile_llm_src


def test_agent_turn_autocloses_truncated_stepboard_and_emits_runnable_code_card(client):
    """Slice 6:
    (a) When a model stream is truncated mid-SVG inside ```visual, agent.run_turn auto-closes
        the SVG & code fence (emitting text_replace) and persists a closed Stepboard block.
    (b) A programming prompt returns a runnable JavaScript code block, and real Node.js execution
        of `detectInlineCodeCard` detects it while returning `null` on casual chat.
    """
    import subprocess
    from app.providers.mock import register_mock, _handlers

    def _parse_sse(raw: str) -> list[dict]:
        out: list[dict] = []
        for line in raw.splitlines():
            if line.startswith("data: "):
                try:
                    out.append(json.loads(line[6:]))
                except Exception:
                    pass
        return out

    # (a) Truncated SVG mid-stream recovery via agent.run_turn
    orig_handler = _handlers.get("chat")
    truncated_reply = (
        "先用分步白板看主干流程：\n\n"
        "```stepboard\n"
        "<!-- title: 断流收口测试白板 -->\n"
        '<svg viewBox="0 0 600 220" xmlns="http://www.w3.org/2000/svg">\n'
        '<g class="kw-step" data-step="1" data-note="第一步：建立输入边界">\n'
        '<rect x="20" y="30" width="160" height="60" rx="8" fill="#182030"/>\n'
        '<text x="40" y="65" fill="#fff">输入边界未闭合'
    )

    try:
        register_mock("chat", lambda _msgs: truncated_reply)
        sess_res = client.post("/api/chat/sessions", json={"title": "白板断流收口验证", "mode": "chat"})
        assert sess_res.status_code == 200
        sid = sess_res.json()["id"]

        events = _parse_sse(
            client.post(
                f"/api/chat/sessions/{sid}/send",
                json={"content": "请用分步白板推导这个状态机", "skills": ["visual"]},
            ).text
        )
        assert any(ev.get("type") == "text_replace" for ev in events), (
            "Expected text_replace event when truncated Stepboard SVG is auto-closed"
        )
        msgs = client.get(f"/api/chat/sessions/{sid}/messages").json()
        ai_text = next(m["content"] for m in reversed(msgs) if m["role"] == "assistant")
        assert "</svg>" in ai_text
        assert ai_text.count("```") % 2 == 0
    finally:
        if orig_handler is not None:
            register_mock("chat", orig_handler)

    # (b) Programming prompt produces runnable JS code block recognized by detectInlineCodeCard
    code_sess = client.post("/api/chat/sessions", json={"title": "JavaScript 随堂代码练习", "mode": "chat"}).json()
    code_sid = code_sess["id"]
    code_prompt = "请帮我写一段 JavaScript 代码实现数组求和并给我随堂编程练习"
    _parse_sse(
        client.post(
            f"/api/chat/sessions/{code_sid}/send",
            json={"content": code_prompt, "skills": []},
        ).text
    )
    code_msgs = client.get(f"/api/chat/sessions/{code_sid}/messages").json()
    code_ai = next(m["content"] for m in reversed(code_msgs) if m["role"] == "assistant")
    assert "```javascript" in code_ai.lower()

    # Execute real JS module logic (`detectInlineCodeCard` & `isLightweightBrowserJs`) under Node.js
    wt_root = Path(__file__).resolve().parents[2]
    deck_path = wt_root / "frontend" / "js" / "code_practice_deck.js"
    node_script = (
        "import fs from 'node:fs';"
        "const src = fs.readFileSync(process.argv[1], 'utf8')"
        "  .replace(/^import .*$/gm, 'const api = {}; const isMobileUnconfigured = () => false;');"
        "const mod = await import('data:text/javascript;base64,' + Buffer.from(src).toString('base64'));"
        "const aiText = process.argv[2];"
        "const userText = process.argv[3];"
        "const hit = mod.detectInlineCodeCard(aiText, userText, 'JavaScript 随堂代码练习');"
        "const miss = mod.detectInlineCodeCard('今天天气不错，保持好心情就好。', '你好呀', '新对话');"
        "console.log(JSON.stringify({ hit, miss }));"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script, str(deck_path), code_ai, code_prompt],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    parsed = json.loads(proc.stdout.strip())
    assert parsed["hit"] is not None, f"Expected inline code card detection hit, got: {parsed}"
    assert parsed["hit"]["lang"] == "javascript"
    assert parsed["hit"]["isLightweightWeb"] is True
    assert "console.log" in parsed["hit"]["starterCode"]
    assert parsed["miss"] is None, f"Casual chat must NOT trigger inline code card: {parsed['miss']}"


def test_review_hardening_multiframe_svg_comments_and_autotitled_casual_chat(client):
    """Slice 7 (Code-Review Hardening):
    1. Valid leading `<!-- title: ... -->` comment is preserved when stripping a trailing unclosed `<!--`.
    2. Way-B 2-frame Stepboard where frame 1 closes `</svg>` and frame 2 truncates mid-`<svg>` closes
       frame 2 INSIDE the fence without leaking raw `<svg` into prose.
    3. Multi-turn casual chitchat after `auto_title` replaces "新对话" STILL keeps logic DAG empty.
    4. Sandboxed iframe runner spawns a real Blob Worker (`new Worker`) with `worker-src blob:` and
       `finally` completion guard, zero `allow-same-origin`.
    """
    from app.harness import expression, sessions

    # 1) Leading valid comment + trailing unclosed comment
    frag_with_comments = (
        "```stepboard\n"
        "<!-- title: 注释保护测试 -->\n"
        '<svg viewBox="0 0 600 260" xmlns="http://www.w3.org/2000/svg">\n'
        '<g data-step="1"><rect x="10" y="10" width="80" height="40"/><!-- 未闭合尾巴'
    )
    fixed1, changed1 = expression.close_unclosed_stepboard_blocks(frag_with_comments)
    assert changed1 is True
    assert "<!-- title: 注释保护测试 -->" in fixed1, "Valid leading comment was wrongly stripped!"
    assert "<svg" in fixed1 and "</svg>" in fixed1
    assert "未闭合尾巴" not in fixed1
    assert fixed1.count("```") == 2

    # 2) Way-B 2-frame Stepboard where frame 1 closes </svg> and frame 2 truncates mid-<svg>
    two_frame_truncated = (
        "对比前后两帧：\n\n"
        "```stepboard\n"
        "title: 双帧截断保护\n"
        '<svg viewBox="0 0 650 360"><rect x="10" y="10" width="60" height="40"/></svg>\n'
        '<svg viewBox="0 0 650 360"><g data-step="2"><text x="20" y="40">第二帧截断'
    )
    fixed2, changed2 = expression.close_unclosed_stepboard_blocks(two_frame_truncated)
    assert changed2 is True
    assert fixed2.count("```") == 2
    assert len(re.findall(r"<svg\b", fixed2, re.I)) == 2
    assert len(re.findall(r"</svg\s*>", fixed2, re.I)) == 2
    # Nothing leaked after the closing ``` fence
    after_fence = fixed2.split("```")[-1].strip()
    assert after_fence == "", f"Truncated frame 2 leaked outside fence: {after_fence!r}"

    # 3) Multi-turn casual chitchat AFTER auto_title sets a non-default title
    sess = client.post("/api/chat/sessions", json={"title": "你好呀，今天天气不错", "mode": "chat"}).json()
    sid = sess["id"]
    sessions.add_message(sid, "user", "你好呀，今天天气不错")
    sessions.add_message(sid, "assistant", "你好！今天心情不错吧，想聊点什么？")
    sessions.add_message(sid, "user", "刚吃过午饭去公园散步回来，准备听会儿音乐")
    sessions.add_message(sid, "assistant", "听起来很惬意，放松一下挺好的！")
    dag = client.get(f"/api/chat/sessions/{sid}/logic-chain").json()
    assert dag["is_empty"] is True, f"Auto-titled multi-turn casual chat leaked DAG nodes: {dag['nodes']}"
    assert dag["nodes"] == []

    # 4) Isolated sandbox iframe Worker contract check
    wt_root = Path(__file__).resolve().parents[2]
    code_ide_src = (wt_root / "frontend" / "js" / "code_ide.js").read_text(encoding="utf-8")
    assert "worker-src blob:" in code_ide_src
    assert "new Worker(" in code_ide_src
    assert "activeWorker.terminate()" in code_ide_src
    assert "allow-same-origin" not in code_ide_src






