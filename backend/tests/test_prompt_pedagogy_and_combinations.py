"""Prompt pedagogy, anti-AI human-teacher voice, deduplication, and combination-matrix regression tests."""
from __future__ import annotations

import pathlib
import re

from app.harness import assembler, context, expression, prompts, protocol, seed, session_end
from app.util import count_tokens

_MODES = ("chat", "tutor", "feynman", "quiz", "reading", "project")
_PERSONAS = ("assistant", "tutor", "professor", "coach", "student", "quizmaster")
_LANGS = ("zh-CN", "en", "ja")


def test_pedagogical_grounding_across_all_modes_zh_and_en(client):
    seed.seed()
    hs = seed.settings()
    p = prompts.get_persona("assistant")

    zh_markers = {
        "chat": ("先行组织者", "单步支架"),
        "tutor": ("最近发展区", "脚手架", "渐隐"),
        "feynman": ("流畅性错觉", "Protégé Effect"),
        "quiz": ("测试效应", "形成性诊断"),
        "reading": ("细读法", "原文"),
        "project": ("认知学徒制", "红绿差异"),
    }
    for mode, tokens in zh_markers.items():
        st = prompts.build_static(p, mode, hs, [], {"language": "zh-CN"})
        for tok in tokens:
            assert tok in st, f"ZH mode={mode} missing pedagogical anchor {tok!r}"

    en_markers = {
        "chat": ("Advance Organizer", "Direct Instruction"),
        "tutor": ("Zone of Proximal Development", "scaffolding", "fade"),
        "feynman": ("Protege Effect", "illusion of fluency"),
        "quiz": ("Testing Effect", "Formative Assessment"),
        "reading": ("Close Reading",),
        "project": ("Cognitive Apprenticeship",),
    }
    for mode, tokens in en_markers.items():
        st = prompts.build_static(p, mode, hs, [], {"language": "en"})
        for tok in tokens:
            assert tok in st, f"EN mode={mode} missing pedagogical anchor {tok!r}"


def test_human_teacher_voice_and_anti_slop_in_prompts(client):
    seed.seed()
    hs = seed.settings()

    # Expression rules teach natural teacher phrasing instead of forcing stiff essay connectors
    assert "不要硬塞“由于、在此基础上、进而、然而" in expression.SYSTEM_EXPRESSION_RULES
    assert "therefore, consequently, in contrast, moreover" not in prompts._EXPR_RULES_EN
    assert "seamlessly" not in protocol.build_progressive_skill_section(None, lang_code="en")[0].lower()

    # Check ZH static prompts across all modes x personas for corner quotes and accidental slop outside negative lists
    for mode in _MODES:
        for pid in _PERSONAS:
            st_zh = prompts.build_static(prompts.get_persona(pid), mode, hs, [], {"language": "zh-CN"})
            assert "「" not in st_zh and "」" not in st_zh, f"Corner quote leaked in ZH {mode}/{pid}"
            body = st_zh.replace(expression.SYSTEM_EXPRESSION_RULES, "")
            for slop in ("思想结晶", "精辟收束", "对标顶级", "在此基础上", "赋能", "让我们一起探索", "综上所述"):
                assert slop not in body, f"AI slop {slop!r} leaked into ZH {mode}/{pid}"

            st_en = prompts.build_static(prompts.get_persona(pid), mode, hs, [], {"language": "en"})
            assert not re.search(r"[\u4e00-\u9fff]", st_en), f"CJK leaked into EN {mode}/{pid}"
            for slop_en in ("seamlessly", "highest-leverage", "delve into"):
                assert slop_en not in st_en.lower(), f"EN slop {slop_en!r} leaked into EN {mode}/{pid}"

    # Check all 16 assembler scenarios (ZH & EN)
    for sid in assembler.SCENARIO_SPECS:
        ap_zh = assembler.build_scenario_prompt(sid, task_payload="test")
        ap_en = assembler.build_scenario_prompt(sid, task_payload="test", session_settings={"language": "en"})
        assert "「" not in ap_zh.system_static and "」" not in ap_zh.system_static
        assert not re.search(r"[\u4e00-\u9fff]", ap_en.system_static)
        assert "highest-leverage" not in ap_en.system_static.lower()

    # Check mobile offline prompt uses natural voice (no forced essay connector mandate)
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    mobile_js = (repo_root / "frontend" / "js" / "mobile_direct_llm.js").read_text(encoding="utf-8")
    assert "段内善用“因此、由此可见、然而、相比之下、进而”" not in mobile_js
    assert "不要硬塞“由于、在此基础上、进而、然而、综上所述”" in mobile_js


def test_combination_matrix_no_cross_layer_contradictions(client):
    seed.seed()
    hs = seed.settings()

    # 1. L1 > L3 persona precedence across all protected modes and cross-role chat combinations
    for lang in _LANGS:
        for mode in _MODES:
            for pid in _PERSONAS:
                st = prompts.build_static(prompts.get_persona(pid), mode, hs, [], {"language": lang})
                needs_guard = mode in ("tutor", "feynman", "quiz", "reading", "project") or (
                    mode == "chat" and pid in ("tutor", "student", "quizmaster")
                )
                if needs_guard:
                    if lang == "zh-CN":
                        assert "L1 场景模式优先于 L3 语气人设" in st, f"Missing L1>L3 guard in ZH {mode}/{pid}"
                    elif lang == "en":
                        assert "Layer Precedence: L1 Mode" in st, f"Missing L1>L3 guard in EN {mode}/{pid}"
                    else:
                        assert "ルール優先順位：L1モード" in st, f"Missing L1>L3 guard in JA {mode}/{pid}"

    # 2. Feynman contrast stepboard explicitly defers when diagrams are off
    assert "未关闭图解" in prompts.MODE_RULES["feynman"]
    assert "unless diagrams are turned off" in prompts._MODE_RULES_EN["feynman"]
    assert "図解がオフでない限り" in prompts._MODE_RULES_JA["feynman"]

    # 3. Teaching style x Mode x Visual Level x Language (2,592 combinations)
    defaults = {
        "base_style": "guided",
        "warmth": "default",
        "guidance": "default",
        "structure": "default",
        "visual_examples": "default",
        "custom_instructions": "",
    }
    for lang in _LANGS:
        for mode in _MODES:
            for vl in (0, 1, 2, 3):
                assert prompts.build_teaching_style_section(defaults, lang_code=lang, mode=mode, visual_level=vl) == ""
                for base in ("guided", "direct", "rigorous", "encouraging"):
                    for guid in ("default", "less", "more"):
                        for vis_ex in ("default", "less", "more"):
                            if base == "guided" and guid == "default" and vis_ex == "default":
                                continue
                            ts = {**defaults, "base_style": base, "guidance": guid, "visual_examples": vis_ex}
                            blk = prompts.build_teaching_style_section(ts, lang_code=lang, mode=mode, visual_level=vl)
                            assert blk
                            if mode in ("tutor", "feynman", "quiz"):
                                for clash in ("一次讲透", "instead of holding back answers", "明快に解説と結論を示す"):
                                    assert clash not in blk, f"Mode clash in {lang}/{mode}/{base}/{guid}: {clash!r}"
                            if vl == 0 and vis_ex == "more":
                                for vclash in ("search_visual_example", "```figure", "```plot"):
                                    assert vclash not in blk, f"Visual=0 clash in {lang}/{mode}: {vclash!r}"


def test_prompt_deduplication_and_token_budgets(client):
    seed.seed()
    hs = seed.settings()
    p = prompts.get_persona("assistant")

    # Project mode uses compact block spec (no permanent stepboard spec overhead)
    st_project = prompts.build_static(p, "project", hs, [], {})
    assert "```stepboard" not in st_project

    # Static prompt token ceilings after deduplication
    st_chat = prompts.build_static(p, "chat", hs, [], {})
    st_tutor = prompts.build_static(prompts.get_persona("tutor"), "tutor", hs, [], {})
    assert count_tokens(st_chat) <= 3600
    assert count_tokens(st_tutor) <= 4500
    assert count_tokens(st_project) <= 3600

    # Tutor + 3 skills combined budget stays compact
    sk_map = {s["id"]: s for s in prompts.active_skills("", explicit=["socratic", "visual", "quiz_check"])}
    combo = st_tutor + "\n\n" + "\n\n".join(sk_map[k]["instructions"] for k in ("socratic", "visual", "quiz_check"))
    assert count_tokens(combo) <= 7000

    # Skills do not duplicate BLOCK_SPEC quiz JSON schema or SVG specs
    assert "answer_text" not in sk_map["quiz_check"]["instructions"]
    all_sk = {s["id"]: s for s in prompts.active_skills("", explicit=[s[0] for s in seed.SKILLS])}
    assert "answer_text" not in all_sk["exam"]["instructions"]
    assert "viewBox" not in all_sk["socratic"]["instructions"]
    assert "闭环对齐" not in all_sk["summary_outline"]["instructions"]

    # Dynamic prereq cue stays compact without reprinting the full JSON schema every turn
    for lang in _LANGS:
        for has_g in (True, False):
            cue = context._build_prereq_recency_cue(
                "请讲一下卡诺图无关项怎么画圈",
                mode="tutor",
                strict_mode=False,
                lang_code=lang,
                has_graph_context=has_g,
            )
            assert "<prereq_check>" in cue
            assert "estimated_min" not in cue
            assert count_tokens(cue) <= 115

    # Summary static system preserves > 1100 tokens for prompt-cache eligibility
    assert count_tokens(session_end.SUMMARY_SYSTEM_STATIC) > 1100
