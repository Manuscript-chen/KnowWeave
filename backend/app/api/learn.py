"""学习引擎 API：画像 / 教学指令 / 老虎机 / FSRS 卡片 / 题库 / 判分 / 错题本 / 计划 / 推荐 / 周报 / 目标 / 停车场。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import logging
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from .. import config, db
from ..errors import AppError, reraise_app_error
from ..learn import NotFound, drafts as draft_store, exercises, fsrs, learner, planner

log = logging.getLogger("kw.api.learn")
router = APIRouter(prefix="/api/learn", tags=["learn"])


def _nf(e: NotFound):
    reraise_app_error(e, status_code=404, default_code="ERR_NOT_FOUND")


# ---------------------------------------------------------------- 画像 / 指令 / 老虎机 / 信号
@router.get("/profile")
def get_profile():
    return learner.get_profile()


@router.put("/profile")
async def put_profile(changes: dict[str, Any]):
    # 先弹出控制开关字段，避免传入 learner.update_profile() 触发未知字段 HTTP 400
    payload = dict(changes or {})
    seed_starter = bool(payload.pop("seed_starter", True))
    # 修改画像或讲解规则前先自动保存快照，支持一键回滚
    try:
        cur_prof = learner.get_profile()
        _save_profile_snapshot(cur_prof, reason="修改前自动快照")
    except Exception:  # noqa: BLE001
        log.warning("Failed to save profile snapshot before put_profile", exc_info=True)
    prof = learner.update_profile(payload)
    # 仅在用户主动填写非空学段/年级/专业且未关闭骨架初始化时才按需初始化起步骨架
    identity_submitted = any(k in payload and str(payload.get(k) or "").strip() for k in ("stage", "grade", "major"))
    if identity_submitted and seed_starter:
        stage = (prof.get("stage") or "").strip()
        major = (prof.get("major") or "").strip()
        if major or stage:
            try:
                if not exercises.list_sets():
                    exercises.ensure_starter_set(stage, major)
            except Exception:  # noqa: BLE001
                log.warning("Failed to ensure starter question set on put_profile", exc_info=True)
            try:
                from ..graph import graph as g
                if not g.list_concepts():
                    subj, skel = planner.starter_concepts_for_identity(stage, major)
                    prev_c = None
                    for idx, item in enumerate(skel):
                        c_row = await g.upsert_concept(item["name"], subj, item["summary"], status="learning" if idx == 0 else "new")
                        if prev_c:
                            g.add_link(prev_c["id"], c_row["id"], "prereq", f"先建立 {prev_c['name']} 再推进 {item['name']}", confirmed=True, origin="skeleton", confidence=0.85)
                        prev_c = c_row
            except Exception:  # noqa: BLE001
                log.warning("Failed to seed starter concept skeleton on put_profile", exc_info=True)
    if identity_submitted or "daily_minutes" in changes:
        try:
            planner.daily_plan(regenerate=True)
        except Exception:  # noqa: BLE001
            log.warning("Failed to regenerate daily plan on put_profile", exc_info=True)
    return prof


@router.get("/instruction")
def instruction(subject: str | None = None, task_kind: str = "teach", mode: str | None = None):
    text = learner.teaching_instruction(subject, task_kind=task_kind, mode=mode)
    return {
        "subject": subject,
        "task_kind": task_kind,
        "mode": mode,
        "text": text,
        "strategy": learner.current_strategy(subject),
    }


@router.get("/habits/subjects")
def habit_subjects():
    """返回可供分学科讲解习惯列表分组的学科清单。"""
    return {"subjects": learner.list_habit_subjects(), "global_key": learner.GLOBAL_HABIT_SUBJECT}


class HabitAdaptIn(BaseModel):
    subject: str = "global"
    category: str = "专属习惯"
    text: str
    action: str = "upsert"  # upsert | disable
    reason: str = ""
    origin: str = "manual"


@router.post("/habits/adapt")
def post_habit_adapt(body: HabitAdaptIn):
    try:
        return learner.adapt_habit_rule(
            subject=body.subject,
            category=body.category,
            text=body.text,
            action=body.action,
            reason=body.reason,
            origin=body.origin,
            respect_auto_toggle=(body.origin == "ai_observed"),
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/habits/dedupe")
def post_habit_dedupe():
    """自动语义去重并整理现有讲解习惯清单（变更前自动备份快照）。"""
    cur = learner.get_profile()
    old_rules = list((cur.get("prefs") or {}).get("rules") or [])
    new_rules = learner.normalize_habit_rules(old_rules, dedupe=True)
    removed = max(0, len(old_rules) - len(new_rules))
    if removed > 0:
        try:
            _save_profile_snapshot(cur, reason="习惯去重整理前快照")
        except Exception:  # noqa: BLE001
            log.warning("Failed to save profile snapshot before habit dedupe", exc_info=True)
        cur = learner.update_profile({"prefs": {"rules": new_rules}})
    return {"ok": True, "before": len(old_rules), "after": len(new_rules), "removed": removed, "profile": cur}


@router.get("/bandit")
def bandit(subject: str | None = None):
    return {"strategies": learner.STRATEGIES, "stats": learner.bandit_stats(subject)}


class RewardIn(BaseModel):
    subject: str | None = None
    strategy: str
    reward: float = Field(ge=0, le=1)


@router.post("/bandit")
def bandit_update(body: RewardIn):
    return learner.update_strategy(body.subject, body.strategy, body.reward)


class SignalIn(BaseModel):
    kind: str
    concept_id: str | None = None
    value: float | None = None
    subject: str | None = None


@router.post("/signal")
def signal(body: SignalIn):
    return learner.record_signal(body.kind, body.concept_id, body.value, body.subject)


class AdaptIn(BaseModel):
    signals: list[str] = []


@router.post("/adapt")
def adapt(body: AdaptIn):
    return learner.adapt_state(body.signals)


@router.get("/adaptive-home")
def adaptive_home():
    """返回根据学习者学段、专业、偏好、近期信号与老虎机策略生成的自适应首页蓝图。"""
    return learner.build_adaptive_home_blueprint()


class CalibrateAdaptIn(BaseModel):
    feedback_kind: str = "auto_ai"  # slower | faster | more_visual | more_code | more_socratic | auto_ai
    note: str = ""
    use_ai: bool = False
    subject: str | None = None


@router.post("/adapt/calibrate")
async def calibrate_adapt(body: CalibrateAdaptIn):
    """一键或 AI 自适应校准学习习惯：自动备份快照、更新偏好/规则与教学策略老虎机。"""
    try:
        _save_profile_snapshot(learner.get_profile(), reason=f"校准前快照 ({body.feedback_kind})")
    except Exception:  # noqa: BLE001
        log.warning("Failed to save profile snapshot before calibrate_adapt", exc_info=True)
    return await learner.calibrate_learning_habits(
        feedback_kind=body.feedback_kind,
        note=body.note,
        use_ai=body.use_ai,
        subject=body.subject,
    )


# ---------------------------------------------------------------- FSRS 卡片
@router.get("/cards/due")
def cards_due(kind: str | None = None, limit: int = 50):
    return fsrs.due_cards(kind=kind, limit=limit)


class CardIn(BaseModel):
    kind: str
    ref_id: str
    front: str = ""
    back: str = ""


@router.post("/cards")
def card_create(body: CardIn):
    return fsrs.new_card(body.kind, body.ref_id, body.front, body.back)


class ReviewIn(BaseModel):
    rating: int


@router.post("/cards/{card_id}/review")
def card_review(card_id: str, body: ReviewIn):
    try:
        card = fsrs.review(card_id, body.rating)
    except NotFound as e:
        raise _nf(e) from None
    # FSRS 复习结果同步回写概念掌握度信号，统一卡片复习与知识网掌握口径
    try:
        if card.get("kind") == "concept" and card.get("ref_id"):
            sig = "recall_good" if int(body.rating) >= 3 else "recall_bad"
            learner.record_signal(sig, concept_id=str(card["ref_id"]))
    except Exception:  # noqa: BLE001
        log.warning("Failed to record learner signal after FSRS review for card %s", card_id, exc_info=True)
    # 立即同步今日已复习计数、review 计划块状态与顶部计划进度
    try:
        updated_plan = _apply_manual_uncheck_guard(planner.daily_plan())
        planner._save_plan(updated_plan)
        card = {
            **card,
            "today_reviews": int(updated_plan.get("today_reviews") or 0),
            "plan_progress": updated_plan.get("progress") or {},
            "plan": updated_plan,
        }
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync daily plan after FSRS review for card %s", card_id, exc_info=True)
    return card


# ---------------------------------------------------------------- 题集
class SetIn(BaseModel):
    name: str
    source: str = "custom"
    description: str = ""


@router.get("/sets")
def sets_list():
    return exercises.list_sets()


@router.post("/sets")
def sets_create(body: SetIn):
    return exercises.create_set(body.name, body.source, body.description)


@router.get("/sets/{set_id}")
def sets_get(set_id: str):
    s = exercises.get_set(set_id)
    if not s:
        raise AppError("ERR_LEARN_SET_NOT_FOUND", status_code=404, params={"set_id": set_id})
    return {**s, "questions": exercises.list_questions(set_id=set_id)}


@router.delete("/sets/{set_id}")
def sets_delete(set_id: str):
    try:
        exercises.delete_set(set_id)
    except NotFound as e:
        raise _nf(e) from None
    return {"ok": True}


# ---------------------------------------------------------------- 题目
class QuestionIn(BaseModel):
    set_id: str | None = None
    stem: str
    qtype: str = "short"
    options: list[str] | None = None
    answer: str = ""
    explanation: str = ""
    concepts: list[str] | None = None
    difficulty: float = 0.5
    source: str = ""
    source_url: str = ""


class ImportIn(BaseModel):
    set_id: str
    text: str
    fmt: str = "markdown"


@router.get("/questions")
def questions_list(set_id: str | None = None, concept: str | None = None):
    return exercises.list_questions(set_id=set_id, concept=concept)


@router.post("/questions/import")
def questions_import(body: ImportIn):
    try:
        n = exercises.import_questions(body.set_id, body.text, body.fmt)
    except NotFound as e:
        raise _nf(e) from None
    return {"imported": n}


@router.post("/questions")
def questions_create(body: QuestionIn):
    try:
        return exercises.add_question(body.set_id, body.stem, body.qtype, body.options, body.answer,
                                      body.explanation, body.concepts, body.difficulty, body.source,
                                      body.source_url)
    except NotFound as e:
        raise _nf(e) from None


@router.get("/questions/{question_id}")
def questions_get(question_id: str):
    q = exercises.get_question(question_id)
    if not q:
        raise AppError("ERR_LEARN_QUESTION_NOT_FOUND", status_code=404, params={"question_id": question_id})
    return q


@router.put("/questions/{question_id}")
def questions_update(question_id: str, fields: dict[str, Any]):
    try:
        return exercises.update_question(question_id, fields)
    except NotFound as e:
        raise _nf(e) from None


@router.delete("/questions/{question_id}")
def questions_delete(question_id: str):
    try:
        exercises.delete_question(question_id)
    except NotFound as e:
        raise _nf(e) from None
    return {"ok": True}


class ChatQuizSaveIn(BaseModel):
    stem: str
    qtype: str = "choice"
    options: list[str] | None = None
    answer: str = ""
    explanation: str = ""
    concept: str = ""
    user_answer: str = ""
    correct: bool | None = None
    session_id: str | None = None
    add_to_wrong: bool = False


@router.post("/questions/from-chat")
def questions_from_chat(body: ChatQuizSaveIn):
    return exercises.save_chat_quiz(
        body.stem,
        qtype=body.qtype,
        options=body.options,
        answer=body.answer,
        explanation=body.explanation,
        concept=body.concept,
        user_answer=body.user_answer,
        correct=body.correct,
        session_id=body.session_id,
        add_to_wrong=body.add_to_wrong,
    )


class StarterPackIn(BaseModel):
    stage: str = ""
    major: str = ""
    force: bool = True


@router.post("/starter-pack")
def load_starter_pack(body: StarterPackIn | None = None):
    prof = learner.get_profile()
    stage = (body.stage if body else "") or prof.get("stage") or ""
    major = (body.major if body else "") or prof.get("major") or ""
    qset = exercises.ensure_starter_set(stage, major, force=body.force if body else True)
    planner.daily_plan(regenerate=True)
    return {"set": qset}


class InstallBankIn(BaseModel):
    bank_id: str = "all"


@router.get("/question-banks")
def get_question_banks():
    return {"banks": exercises.list_question_banks()}


@router.post("/question-banks/install")
def post_install_question_bank(body: InstallBankIn | None = None):
    bid = (body.bank_id if body else "all") or "all"
    try:
        sets = exercises.install_question_bank(bid)
    except NotFound as e:
        raise _nf(e) from None
    planner.daily_plan(regenerate=True)
    return {"sets": sets, "banks": exercises.list_question_banks()}


class AIArrangeIn(BaseModel):
    kind: str = "plan"  # plan | review | gaps | report
    focus: str = ""


def _recent_memory_bottlenecks_text(limit: int = 5) -> str:
    """零 LLM 成本提取 V6 长期记忆中近期活跃卡点与目标状态，用于滋养 T4 今日补短板与复习制卡。"""
    try:
        rows = db.q(
            "SELECT kind, key, content FROM memory_items "
            "WHERE strategy='v6' AND valid_to IS NULL AND kind IN ('triple', 'episode') "
            "ORDER BY updated DESC, rowid DESC LIMIT 24"
        )
    except Exception:  # noqa: BLE001
        log.debug("Failed loading V6 memory bottlenecks for T4 planner", exc_info=True)
        return ""
    lines: list[str] = []
    seen: set[str] = set()
    # 优先抽取「卡住/薄弱/目标」类有效三元组，再补少量含明确困惑词的近期情节
    for r in rows:
        content = str(r.get("content") or "").strip()
        if not content or len(content) < 4:
            continue
        k = content.casefold()
        if k in seen:
            continue
        if r.get("kind") == "triple" and any(w in content for w in ("卡住", "不会", "薄弱", "目标", "掌握")):
            seen.add(k)
            lines.append(f"- {content[:90]}")
        elif r.get("kind") == "episode" and any(w in content for w in ("卡在", "卡住", "不懂", "混淆", "总是错", "记不住")):
            seen.add(k)
            lines.append(f"- {content[:90]}")
        if len(lines) >= max(1, int(limit or 5)):
            break
    return "\n".join(lines)


@router.post("/ai-arrange")
async def post_ai_arrange(body: AIArrangeIn):
    """今日推荐中一键让 AI 智能生成到期记忆卡、梳理补短板路径、重排多任务计划或生成周度学习建议。"""
    from ..graph import graph as g
    from ..providers.registry import llm_for

    prof = learner.get_profile()
    goals = planner.list_goals(active_only=True) or planner.list_goals()
    concepts = g.list_concepts()
    kind = (body.kind or "plan").strip().lower()

    if kind == "review":
        from ..harness import assembler, expression
        # T4 规划诊断：优先挑薄弱/在学概念，附带概念摘要与高频错因（绝不混入口头讲解习惯）
        weak_concepts = sorted(
            [c for c in concepts if c.get("kind") != "idea" and float(c.get("mastery") or 0) < 0.78],
            key=lambda c: (0 if c.get("status") in ("learning", "review") else 1, float(c.get("mastery") or 0)),
        )[:4]
        seed_names = [c["name"] for c in weak_concepts] or [gl["title"] for gl in goals[:2]] or [prof.get("major") or "核心基础概念"]
        topic_str = "、".join(seed_names[:4])
        concept_briefs = "\n".join(
            f"- {c['name']}（掌握 {int(round(float(c.get('mastery') or 0) * 100))}%）：{(c.get('summary') or '核心概念')[:64]}"
            for c in weak_concepts
        ) or f"- {topic_str}"
        wrong_list = exercises.wrong_book()[:4]
        wrong_brief = "、".join(
            f"{w.get('cause') or '概念不清'}（{str((w.get('question') or {}).get('stem') or '')[:28]}）"
            for w in wrong_list
        ) or "暂无未毕业错题"
        mem_bottlenecks = _recent_memory_bottlenecks_text(limit=4)
        assembled = assembler.build_scenario_prompt(
            "daily_review_cards",
            task_payload=(
                f"请围绕以下薄弱概念、近期记忆卡点与错因生成 3 张简明实用的复习问答记忆卡：\n{concept_briefs}\n"
                f"近期错因参考：{wrong_brief}\n"
                + (f"近期学习记忆反映的具体卡点：\n{mem_bottlenecks}\n" if mem_bottlenecks else "")
                + "要求：每张卡直击成立前提、核心区别或高频易错边界（严禁只问“什么是XX”式的泛泛背诵题）；文字自然平实，不使用彩色 Emoji，公式用 $...$。\n"
                '严格输出 JSON：{"cards": [{"front": "正面核心提问", "back": "背面清晰解答与关键要点", "concept": "所属概念"}]}'
            ),
            include_learner=True,
            subject=prof.get("major") or (weak_concepts[0].get("subject") if weak_concepts else None),
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("quiz").json(assembled.user_prompt, system=sys_full, purpose="extract", default=None)
        except Exception:
            parsed = None
        raw_cards = (parsed or {}).get("cards") if isinstance(parsed, dict) else None
        if not isinstance(raw_cards, list) or not raw_cards:
            raw_cards = [
                {"front": f"如何用一句话说明 {nm} 解决的核心问题与成立前提？", "back": f"先明确 {nm} 的输入输出关系与边界条件，再结合典型场景验证。", "concept": nm}
                for nm in seed_names[:3]
            ]
        staged_drafts = []
        for item in raw_cards[:4]:
            if isinstance(item, dict) and str(item.get("front") or "").strip():
                ref = str(item.get("concept") or seed_names[0])[:64]
                front_clean, _ = expression.sanitize_learner_text(str(item["front"]).strip(), user_text=topic_str)
                raw_back = str(item.get("back") or "").strip()
                back_clean = expression.sanitize_learner_text(raw_back, user_text=topic_str)[0] if raw_back else ""
                staged_drafts.append(
                    _create_study_draft(
                        kind="card",
                        title=front_clean[:60],
                        payload={
                            "front": front_clean,
                            "back": back_clean,
                            "kind": "concept",
                            "ref_id": ref,
                            "concept": ref,
                        },
                        source_type="ai_review",
                        source_ref=ref,
                    )
                )
        # 草稿箱暂存未改写正式 review_cards，保留当前计划（不破坏已锁定主线或已打卡状态）
        new_plan = _apply_manual_uncheck_guard(planner.daily_plan())
        return {
            "kind": "review",
            "staged": True,
            "drafts_created": len(staged_drafts),
            "drafts": staged_drafts,
            "created_cards": 0,
            "cards": [],
            "plan": new_plan,
        }

    if kind == "gaps":
        from ..harness import assembler, expression
        # T4 规划诊断：真实传出已有概念掌握度 + 未毕业错题概念与错因（AI 分得清哪些已掌握、哪些是真短板）
        goal_titles = "、".join(gl["title"] for gl in goals[:3]) or body.focus or prof.get("major") or "跨学科核心基础"
        real_c = [c for c in concepts if c.get("kind") != "idea"]
        mastery_lines = [
            f"- {c['name']}（状态={c.get('status') or 'new'}，掌握度={int(round(float(c.get('mastery') or 0) * 100))}%）"
            for c in sorted(real_c, key=lambda x: (float(x.get("mastery") or 0), x.get("name") or ""))[:14]
        ]
        wrong_list = exercises.wrong_book()[:6]
        wrong_lines = [
            f"- 概念 {','.join((w.get('question') or {}).get('concepts') or ['未标注'])} · 错因={w.get('cause') or '概念不清'} · 错 {w.get('count') or 1} 次"
            for w in wrong_list
        ]
        mem_bottlenecks = _recent_memory_bottlenecks_text(limit=5)
        summary_slot = (
            "已有概念与真实掌握度：\n" + ("\n".join(mastery_lines) if mastery_lines else "暂无")
            + "\n未毕业错题概况：\n" + ("\n".join(wrong_lines) if wrong_lines else "暂无")
            + ("\n近期对话记忆反映的真实卡点与目标：\n" + mem_bottlenecks if mem_bottlenecks else "")
        )
        assembled = assembler.build_scenario_prompt(
            "daily_gaps",
            task_payload=(
                f"学习者正在推进：{goal_titles}。\n"
                "请结合上述已有概念的真实掌握度、错题情况与近期记忆卡点：\n"
                "1. 严格跳过掌握度 ≥75% 的已稳基础，不重复安排已掌握节点；\n"
                "2. 精准找出最值得优先补齐或串联的具体原子知识点（按前置依赖从前到后排序，数量按实际短板决定，一般 3–8 个）；每个节点必须是 15–25 分钟可讲透、可出题检验的单一概念/定理/机制/边界，严禁使用整章/课程名（如“数字电路基础”“离散数学基础”）或“基础导论/核心机制/典型方法/综合实战”等空泛模板名；\n"
                "3. 文字自然好懂，不用 Emoji，不堆砌标点。\n"
                '严格输出 JSON：{"subject": "方向简称", "steps": [{"name": "具体原子知识点名(2-16字)", "summary": "为何要先学它以及核心直觉(20-50字)"}], "advice": "一句温和清晰的学习顺序建议"}'
            ),
            slots={"summary": summary_slot},
            include_learner=True,
            subject=prof.get("major") or body.focus or None,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, purpose="extract", default=None)
        except Exception:
            parsed = None
        steps = (parsed or {}).get("steps") if isinstance(parsed, dict) else None
        if not isinstance(steps, list) or not steps:
            _, steps = planner.starter_concepts_for_identity(prof.get("stage") or "", prof.get("major") or "", goal_titles)
        subj = str((parsed or {}).get("subject") or prof.get("major") or "进阶路径")[:16]
        added_nodes = []
        prev_c = None
        for idx, st in enumerate(steps[:10]):
            if not isinstance(st, dict) or not str(st.get("name") or "").strip():
                continue
            sum_clean, _ = expression.sanitize_learner_text(str(st.get("summary") or "").strip()[:160], user_text=goal_titles)
            c_row = await g.upsert_concept(str(st["name"]).strip()[:32], subj, sum_clean,
                                           status="learning" if idx == 0 else "new")
            added_nodes.append(c_row)
            if prev_c and prev_c["id"] != c_row["id"]:
                g.add_link(prev_c["id"], c_row["id"], "prereq", "AI 补短板路径衔接", confirmed=True, origin="ai_gap", confidence=0.9)
            prev_c = c_row
        new_plan = planner.daily_plan(regenerate=True)
        advice_clean, _ = expression.sanitize_learner_text(
            str((parsed or {}).get("advice") or "建议按前置依赖从左到右逐个击破，每学完一个节点做 1 道小题巩固。"),
            user_text=goal_titles,
        )
        return {
            "kind": "gaps",
            "concepts": added_nodes,
            "advice": advice_clean,
            "plan": new_plan,
        }

    if kind == "report":
        from ..harness import assembler, expression
        from ..util import strip_thinking
        rep = planner.weekly_report()
        goal_str = "、".join(gl["title"] for gl in goals) or "多学科自由探索"
        recent_sigs = learner.recent_signals(10)
        sig_adapt = learner.adapt_state(recent_sigs)
        cause_counts: dict[str, int] = {}
        for w in exercises.wrong_book():
            cs = str(w.get("cause") or "概念不清")
            cause_counts[cs] = cause_counts.get(cs, 0) + 1
        top_causes = "、".join(f"{k}({v})" for k, v in sorted(cause_counts.items(), key=lambda kv: -kv[1])[:3]) or "暂无"
        assembled = assembler.build_scenario_prompt(
            "weekly_report",
            task_payload=(
                f"以下是学习者近 7 天的真实记录：累计学习 {rep.get('minutes', 0)} 分钟，做题 {rep.get('attempts', 0)} 道，"
                f"复习记忆卡 {rep.get('reviews', 0)} 次，待攻克错题 {rep.get('wrong', {}).get('active', 0)} 道，已掌握错题 {rep.get('wrong', {}).get('graduated', 0)} 道。\n"
                f"近期学习信号趋势：{recent_sigs or ['暂无']}（节奏评估：{sig_adapt['label']}）；高频错因 Top-3：{top_causes}。\n"
                f"当前学习目标：{goal_str}。\n"
                "请输出结构清晰、温和实用的周度学习点评与下周建议，不要输出任何思考过程，不要使用 Emoji。\n"
                '严格输出 JSON：{"items": [{"title": "本周节奏小结", "content": "一句话客观总结本周情况(30-45字)"}, {"title": "下周每日安排", "content": "具体可执行的每日时长与科目交替建议(30-50字)"}, {"title": "巩固与复盘重点", "content": "针对错题、记忆卡与概念梳理的具体建议(30-45字)"}]}'
            ),
            include_learner=True,
            subject=prof.get("major") or None,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("summarize").json(assembled.user_prompt, system=sys_full, purpose="report", max_tokens=520, default=None)
        except Exception:
            parsed = None
        raw_items = (parsed or {}).get("items") if isinstance(parsed, dict) else None
        clean_items: list[dict[str, str]] = []
        if isinstance(raw_items, list):
            for it in raw_items[:3]:
                if isinstance(it, dict) and str(it.get("content") or "").strip():
                    t_clean, _ = expression.sanitize_learner_text(strip_thinking(str(it.get("title") or "学习建议"))[:24], user_text=goal_str)
                    c_clean, _ = expression.sanitize_learner_text(strip_thinking(str(it.get("content") or "")), user_text=goal_str)
                    clean_items.append({
                        "title": t_clean,
                        "content": c_clean,
                    })
        if not clean_items:
            target_min = planner._daily_minutes()
            clean_items = [
                {
                    "title": "本周节奏小结",
                    "content": f"本周累计学习 {rep.get('minutes', 0)} 分钟、完成 {rep.get('attempts', 0)} 道题目、复习记忆卡 {rep.get('reviews', 0)} 次，练习节奏还可以更连续。",
                },
                {
                    "title": "下周每日安排",
                    "content": f"结合你设定的每日 {target_min} 分钟目标，建议围绕 {goal_str} 分段推进，先攻克前置概念，再配合针对性练习巩固。",
                },
                {
                    "title": "巩固与复盘重点",
                    "content": "每次做完题后把易混点收入错题与记忆卡，每天起步先回顾到期卡片，周末做一次简短笔记梳理。",
                },
            ]
        summary_txt = "\n".join(f"{idx + 1}. {it['title']}：{it['content']}" for idx, it in enumerate(clean_items))
        return {"kind": "report", "report": rep, "ai_items": clean_items, "ai_summary": summary_txt}

    # 默认 kind == "plan": 结合多目标与题库重新智能编排今日计划并给出今日导学建议
    if not exercises.list_sets():
        exercises.install_question_bank("all")
    new_plan = planner.daily_plan(regenerate=True)
    return {"kind": "plan", "plan": new_plan}


# ---------------------------------------------------------------- 出题 / 经典题 / 判分 / 错题
class GenerateIn(BaseModel):
    concept: str
    n: int = 5
    difficulty: float = 0.5
    set_id: str | None = None


@router.post("/generate")
async def generate(body: GenerateIn):
    try:
        staged = await exercises.generate_questions(
            body.concept,
            body.n,
            body.difficulty,
            body.set_id,
            stage_to_drafts=True,
        )
        return {
            "staged": True,
            "drafts_created": len(staged),
            "drafts": staged,
            "questions": [],
            "set": None,
        }
    except NotFound as e:
        raise _nf(e) from None


class ClassicIn(BaseModel):
    concept: str
    n: int = 8


@router.post("/search-classic")
async def search_classic(body: ClassicIn):
    return await exercises.search_classic(body.concept, body.n)


class GradeIn(BaseModel):
    question_id: str
    answer: str = ""
    session_id: str | None = None


@router.post("/grade")
async def grade(body: GradeIn):
    try:
        return await exercises.grade(body.question_id, body.answer, body.session_id)
    except NotFound as e:
        raise _nf(e) from None


@router.get("/wrong")
def wrong(cause: str | None = None, include_graduated: bool = False):
    return exercises.wrong_book(cause, include_graduated)


@router.post("/wrong/{question_id}/analyze")
async def wrong_analyze(question_id: str):
    try:
        return await exercises.analyze_wrong(question_id)
    except NotFound as e:
        raise _nf(e) from None


class InterleaveIn(BaseModel):
    concept_ids: list[str]
    k: int = 2


@router.post("/interleave")
def interleave(body: InterleaveIn):
    return exercises.pick_interleave(body.concept_ids, body.k)


# ---------------------------------------------------------------- 计划 / 推荐 / 周报
def _apply_manual_uncheck_guard(plan_obj: dict[str, Any], *, recalc: bool = True) -> dict[str, Any]:
    """保留用户显式取消勾选的任务块状态，防止练习块在当日作答后刷新回弹为已完成。"""
    blocks = plan_obj.get("blocks") or []
    changed = False
    for b in blocks:
        if isinstance(b, dict) and b.get("manual_unchecked") and b.get("done"):
            b["done"] = False
            changed = True
    if changed and recalc:
        plan_obj["progress"] = planner._progress(
            blocks,
            today_minutes=int(plan_obj.get("today_minutes") or 0),
            actual_explore=plan_obj.get("actual_explore"),
            today_reviews=int(plan_obj.get("today_reviews") or 0),
        )
    return plan_obj


@router.get("/plan")
def plan(date: str | None = None, regenerate: bool = False):
    return _apply_manual_uncheck_guard(planner.daily_plan(date, regenerate))


class CompleteIn(BaseModel):
    date: str | None = None
    index: int
    done: bool = True


@router.post("/plan/complete")
def plan_complete(body: CompleteIn):
    try:
        return _apply_manual_uncheck_guard(planner.complete_block(body.date, body.index, body.done))
    except ValueError as e:
        reraise_app_error(e, status_code=400)


class PlanPinIn(BaseModel):
    pinned: bool = True
    date: str | None = None


@router.post("/plan/pin")
def plan_pin(body: PlanPinIn):
    try:
        updated = _apply_manual_uncheck_guard(planner.set_mainline_pin(body.pinned, date=body.date))
        return {
            "ok": True,
            "pinned": bool(updated.get("pinned", False)),
            "date": updated.get("date"),
            "plan": updated,
        }
    except ValueError as e:
        reraise_app_error(e, status_code=400)


class PlanAdjustIn(BaseModel):
    action: str  # prioritize | defer | insert_prereq | set_budget | add_parking | promote_drawer | dismiss_rollover
    target: str = ""
    minutes: int | None = None
    reason: str = ""
    date: str | None = None
    session_id: str | None = None


@router.post("/plan/adjust")
def plan_adjust(body: PlanAdjustIn):
    try:
        res = planner.adjust_plan(
            body.action,
            target=body.target,
            minutes=body.minutes,
            reason=body.reason,
            date=body.date,
            session_id=body.session_id,
        )
        if isinstance(res, dict) and isinstance(res.get("plan"), dict):
            _apply_manual_uncheck_guard(res["plan"])
        return res
    except ValueError as e:
        reraise_app_error(e, status_code=400)


class InsertPrereqIn(BaseModel):
    concept: str
    anchor_name: str = ""
    date: str | None = None


@router.post("/plan/insert-prereq")
def plan_insert_prereq(body: InsertPrereqIn):
    try:
        plan_obj = _apply_manual_uncheck_guard(
            planner.insert_prereq_block(body.concept, anchor_name=body.anchor_name, date=body.date, auto=False)
        )
        return {"ok": True, "plan": plan_obj}
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/prereq-diagnostics")
def get_prereq_diagnostics(anchor: str | None = None, max_hops: int = 2):
    return planner.prereq_diagnostics(anchor_ref=anchor, max_hops=max_hops)


@router.get("/learning-paths")
def get_learning_paths(limit: int = 16):
    """返回全部可切换的在学学习路径入口（收口优先排序）与默认选中路径的完整不限长拓扑。"""
    return planner.list_learning_path_tracks(limit=limit)


@router.get("/learning-paths/{concept_id}")
def get_learning_path_by_concept(concept_id: str):
    """返回以指定在学知识点为锚点的完整不限长学习路径与真实有向边。"""
    detail = planner.build_learning_path_detail(concept_id)
    if detail is None:
        raise AppError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": concept_id})
    return detail


class CustomizePathIn(BaseModel):
    concept_id: str | None = None
    session_id: str | None = None  # 可选：指定从某场具体对话内容提炼专属原子学习路径
    topic: str = ""
    goal_note: str = ""
    mode: str = "auto"             # auto | prereq | decompose（粗粒度章节自动拆细为原子知识点链）
    replace_coarse: bool = True    # decompose 模式下对无笔记、无独立资产的宽泛骨架占位节点就地替换
    preview_only: bool = False
    approved_steps: list[dict[str, Any]] | None = None


def _would_create_prereq_cycle(src_id: str, dst_id: str) -> bool:
    """DAG 无环护栏：检查添加 prereq 边 src_id -> dst_id 是否会形成有向环。"""
    if src_id == dst_id:
        return True
    adj: dict[str, list[str]] = {}
    for lk in db.q("SELECT src, dst FROM concept_links WHERE type='prereq' AND valid_to IS NULL"):
        if lk.get("src") and lk.get("dst"):
            adj.setdefault(str(lk["src"]), []).append(str(lk["dst"]))
    stack = [dst_id]
    seen = {dst_id}
    while stack:
        cur = stack.pop()
        if cur == src_id:
            return True
        for nxt in adj.get(cur, ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return False


def _can_replace_coarse_node(concept: dict[str, Any] | None) -> bool:
    """判断一个粗粒度节点是否属于可安全就地替换的骨架占位（无绑定笔记、无高掌握度、无真实学习/测验/手标/闪卡记录；目标引用会自动迁移）。"""
    from ..graph import curator, graph as g

    if not concept or not curator.is_coarse_concept(concept):
        return False
    cid = str(concept.get("id") or "")
    if not cid:
        return False
    if concept.get("note_path") or g.get_concept_notes(cid):
        return False
    if float(concept.get("mastery") or 0.0) >= 0.25:
        return False
    protected_events = ("dialogue_understood", "quiz_passed", "usable_verified", "user_manual_mastery", "wrong_debt")
    ph = ",".join("?" for _ in protected_events)
    if db.q1(
        f"SELECT 1 AS hit FROM concept_behavior_events WHERE concept_id=? AND event_type IN ({ph}) LIMIT 1",
        (cid, *protected_events),
    ):
        return False
    if db.q1("SELECT 1 AS hit FROM review_cards WHERE kind='concept' AND ref_id=? LIMIT 1", (cid,)):
        return False
    return True


def _migrate_goals_for_decomposed_concept(old_name: str, old_id: str, new_names: list[str]) -> None:
    """把活跃学习目标中对粗粒度占位节点的引用替换为细化后的原子知识点列表。"""
    if not new_names:
        return
    old_name_ci = str(old_name or "").strip().casefold()
    old_id_s = str(old_id or "").strip()
    for gl in planner.list_goals(active_only=False):
        refs = [str(x).strip() for x in (gl.get("concepts") or []) if str(x).strip()]
        if not refs:
            continue
        replaced = False
        next_refs: list[str] = []
        seen_ci: set[str] = set()
        for r in refs:
            if r == old_id_s or r.casefold() == old_name_ci:
                replaced = True
                for nm in new_names:
                    k = nm.casefold()
                    if k not in seen_ci:
                        seen_ci.add(k)
                        next_refs.append(nm)
            else:
                k = r.casefold()
                if k not in seen_ci:
                    seen_ci.add(k)
                    next_refs.append(r)
        if replaced:
            planner.update_goal(gl["id"], {"concepts": next_refs})


def _collect_chat_and_study_context(
    *,
    topic: str,
    anchor_c: dict[str, Any] | None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """零 LLM 收集与当前主题/对话直接相关的真实聊天片段、已绑定笔记摘要与未毕业错题，
    让学习路径严格围绕「此刻具体在聊、在学、卡住的内容」生长，而非搬运整本教材目录。
    """
    from ..graph import graph as g
    from ..vault import store as vstore

    topic_low = str(topic or "").strip().casefold()
    anchor_id = str((anchor_c or {}).get("id") or "")

    # 1) 定位相关对话会话（显式 session_id > 关联概念/主题命中 > 最近 2 场活跃对话）
    picked_sessions: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    if session_id:
        sr = db.q1("SELECT id, title, topic, meta, updated FROM sessions WHERE id=? AND COALESCE(archived, 0)=0", (session_id,))
        if sr:
            picked_sessions.append(sr)
            seen_sids.add(str(sr["id"]))

    if len(picked_sessions) < 2:
        recent_rows = db.q(
            "SELECT id, title, topic, meta, updated FROM sessions WHERE COALESCE(archived, 0)=0 ORDER BY updated DESC LIMIT 16"
        )
        matched_rows: list[dict[str, Any]] = []
        fallback_rows: list[dict[str, Any]] = []
        for sr in recent_rows:
            sid = str(sr["id"])
            if sid in seen_sids:
                continue
            has_msg = db.q1(
                "SELECT 1 AS hit FROM messages WHERE session_id=? AND role='user' AND COALESCE(hidden, 0)=0 LIMIT 1",
                (sid,),
            )
            if not has_msg:
                continue
            smeta = config.loads(sr.get("meta"), {}) or {}
            t_blob = f"{sr.get('topic') or ''} {sr.get('title') or ''}".casefold()
            is_hit = bool(
                (anchor_id and str(smeta.get("last_active_concept_id") or "") == anchor_id)
                or (topic_low and len(topic_low) >= 2 and topic_low in t_blob)
            )
            if is_hit:
                matched_rows.append(sr)
            else:
                fallback_rows.append(sr)
        for sr in (matched_rows or fallback_rows[:1])[: 2 - len(picked_sessions)]:
            picked_sessions.append(sr)
            seen_sids.add(str(sr["id"]))

    chat_lines: list[str] = []
    grounded_sessions: list[dict[str, str]] = []
    raw_chat_text_parts: list[str] = []
    inferred_topic = ""
    for sr in picked_sessions:
        sid = str(sr["id"])
        msgs = list(
            reversed(
                db.q(
                    "SELECT role, content FROM messages "
                    "WHERE session_id=? AND COALESCE(hidden, 0)=0 AND role IN ('user', 'assistant') "
                    "AND content IS NOT NULL AND length(trim(content)) > 0 "
                    "ORDER BY rowid DESC LIMIT 6",
                    (sid,),
                )
            )
        )
        if not msgs:
            continue
        s_title = planner._clean_topic_label(sr.get("topic") or sr.get("title") or "") or "近期对话"
        grounded_sessions.append({"id": sid, "title": s_title[:36]})
        if not inferred_topic:
            smeta = config.loads(sr.get("meta"), {}) or {}
            lac = g.get_concept(str(smeta.get("last_active_concept_id") or "")) if smeta.get("last_active_concept_id") else None
            if lac and lac.get("name"):
                inferred_topic = str(lac["name"]).strip()
            elif s_title and not planner._GENERIC_SESSION_RE.match(s_title):
                inferred_topic = s_title
            else:
                first_u = next((str(m.get("content") or "").strip() for m in msgs if m.get("role") == "user"), "")
                inferred_topic = planner.truncate_math_safe(" ".join(first_u.split()), 24)
        chat_lines.append(f"【对话：{s_title}】")
        for m in msgs:
            role_lbl = "我问" if m["role"] == "user" else "导师答"
            lim = 200 if m["role"] == "user" else 140
            snippet = " ".join(str(m.get("content") or "").split())[:lim]
            if snippet:
                chat_lines.append(f"- {role_lbl}：{snippet}")
                raw_chat_text_parts.append(snippet)

    # 2) 当前概念已绑定的非私密笔记摘要
    note_lines: list[str] = []
    if anchor_id:
        for bn in g.get_concept_notes(anchor_id)[:2]:
            p = str(bn.get("path") or "")
            if not p or vstore.is_isolated_path(p):
                continue
            try:
                nt = vstore.read_note(p)
                if nt and not (nt.get("frontmatter") or {}).get("archived"):
                    body_s = " ".join(str(nt.get("body") or "").split())[:220]
                    note_lines.append(f"- 笔记《{nt.get('title') or p}》：{body_s}")
                    raw_chat_text_parts.append(body_s)
            except Exception:  # noqa: BLE001
                log.debug("Skip unreadable bound note %s for path context", p, exc_info=True)

    # 3) 相关未毕业错题
    wrong_lines: list[str] = []
    for w in exercises.wrong_book(include_graduated=False)[:12]:
        q = w.get("question") or {}
        q_concepts = [str(x).casefold() for x in (q.get("concepts") or [])]
        q_stem = " ".join(str(q.get("stem") or "").split())[:100]
        if (not topic_low) or any(topic_low in qc or qc in topic_low for qc in q_concepts if qc) or (topic_low in q_stem.casefold()):
            wrong_lines.append(f"- 错题（错因：{w.get('cause') or '概念不清'}）：{q_stem}")
            raw_chat_text_parts.append(q_stem)
        if len(wrong_lines) >= 3:
            break

    blocks: list[str] = []
    if chat_lines:
        blocks.append("近期具体聊天内容：\n" + "\n".join(chat_lines[:12]))
    if note_lines:
        blocks.append("当前在学笔记片段：\n" + "\n".join(note_lines))
    if wrong_lines:
        blocks.append("相关未过关错题：\n" + "\n".join(wrong_lines))

    return {
        "context_text": "\n\n".join(blocks),
        "raw_text": " ".join(raw_chat_text_parts),
        "grounded_sessions": grounded_sessions,
        "inferred_topic": inferred_topic,
    }


def _select_focused_atomic_steps(
    dom_steps: list[dict[str, str]],
    *,
    topic: str,
    chat_text: str,
    max_steps: int = 5,
) -> list[dict[str, str]]:
    """离线兜底时根据具体聊天关键词与目标主题，从原子链中挑出最紧扣当下学习的 3–5 步（保持原有逻辑顺序），绝不整本教材一股脑全倒出来。"""
    if len(dom_steps) <= max_steps:
        return [dict(s) for s in dom_steps]
    blob = f"{topic} {chat_text}".casefold()
    hit_scores: list[tuple[int, int]] = []
    for idx, st in enumerate(dom_steps):
        nm = str(st.get("name") or "")
        sm = str(st.get("summary") or "")
        tokens = [tok.casefold() for tok in re.split(r"[\s与和及的、·()（）/\-，。；：]+", nm) if len(tok) >= 2]
        score = 0
        for tok in tokens:
            if tok in blob:
                score += 4
            elif len(tok) >= 4:
                grams = {tok[i : i + 3] for i in range(len(tok) - 2)}
                score += sum(2 for gr in grams if gr in blob)
        if score == 0 and sm:
            sm_tokens = [tok.casefold() for tok in re.split(r"[\s与和及的、·()（）/\-，。；：]+", sm) if len(tok) >= 3]
            if any(tok in blob for tok in sm_tokens):
                score += 1
        if score > 0:
            hit_scores.append((idx, score))
    strong_hits = [idx for idx, sc in hit_scores if sc >= 2]
    hit_indices = strong_hits or [idx for idx, _ in hit_scores]
    if hit_indices:
        # 以命中点为中心取前 1 个直接前置 + 命中点 + 最多 1 个紧邻延伸，总数控制在 max_steps 内
        lo = max(0, min(hit_indices) - 1)
        hi = min(len(dom_steps), max(hit_indices) + 2)
        window = dom_steps[lo:hi]
        if len(window) > max_steps:
            # 优先保留命中点及其最近前置
            focus_end = max(hit_indices) + 1
            start_i = max(0, focus_end - max_steps)
            window = dom_steps[start_i:focus_end]
        return [dict(s) for s in window]
    return [dict(s) for s in dom_steps[:max_steps]]


@router.post("/learning-paths/customize")
async def customize_learning_path(body: CustomizePathIn):
    """围绕具体聊天内容与当前在学知识点按需定制克制、精准的原子知识点学习路径：
    - 零 LLM 自动收集具体对话片段、已绑笔记与错题卡点 + 常量窗口召回已有原子 Tag 词表；
    - 严格原子粒度（每个节点 15–25 分钟可讲透、可用 1–3 道具体题检验），聚焦当下真正在学/聊到的 3–5 步（长度不设硬上限，确有需要可自由延展）；
    - 当目标本身是宽泛章节名（如「数字电路基础」「离散数学基础」）或显式 `mode='decompose'` 时，
      自动进入「拆细为小知识点」模式，拆出具体原子知识点链，并在确认保存时按需替换无笔记的粗粒度骨架占位。
    """
    from ..graph import curator, graph as g
    from ..harness import assembler
    from ..providers.registry import llm_for

    anchor_c = g.get_concept(body.concept_id) if body.concept_id else None
    topic = str(body.topic or (anchor_c.get("name") if anchor_c else "") or "").strip()
    if anchor_c is None and topic:
        anchor_c = g.find_concept(topic)

    study_ctx = _collect_chat_and_study_context(
        topic=topic,
        anchor_c=anchor_c,
        session_id=body.session_id,
    )
    if not topic and study_ctx["inferred_topic"]:
        topic = study_ctx["inferred_topic"]
        if anchor_c is None:
            anchor_c = g.find_concept(topic)
    if not topic:
        raise AppError("ERR_LEARN_PATH_TOPIC_EMPTY", status_code=400)

    is_coarse_topic = curator.is_coarse_concept(anchor_c) if anchor_c else curator.is_coarse_concept_name(topic)
    req_mode = str(body.mode or "auto").strip().lower()
    if req_mode not in ("auto", "prereq", "decompose"):
        req_mode = "auto"
    resolved_mode = "decompose" if (req_mode == "decompose" or (req_mode == "auto" and is_coarse_topic)) else "prereq"
    can_replace = _can_replace_coarse_node(anchor_c) if resolved_mode == "decompose" else False

    prof = learner.get_profile()
    stage = (prof.get("stage") or "").strip()
    major = (prof.get("major") or "").strip()
    subj_hint = str((anchor_c or {}).get("subject") or major or topic).strip()[:24]

    tag_registry = [t for t in g.list_tag_registry() if not curator.is_coarse_concept_name(t["name"])][:20]
    existing_by_norm = {t["name"].strip().casefold(): t for t in tag_registry}
    tag_vocab_txt = "、".join(
        f"#{t['name']}({int(round(t['mastery'] * 100))}%)" for t in tag_registry
    ) or "暂无已有原子标签"

    parsed_steps: list[dict[str, Any]] = []
    resolved_subj = subj_hint
    fallback_used = False
    if isinstance(body.approved_steps, list) and body.approved_steps:
        parsed_steps = [s for s in body.approved_steps if isinstance(s, dict) and str(s.get("name") or "").strip()]
    else:
        if resolved_mode == "decompose":
            mode_instruction = (
                f"当前待拆细主题「{topic}」属于偏宽泛的课程或章节级大类。请结合上面的具体聊天内容、错题卡点与当前在学笔记，只围绕学习者此刻真正在碰的内容，拆出一条精炼、精准的【原子知识点链】。\n"
                "拆细要求：\n"
                "1. 克制聚焦、不贪多铺大纲：紧扣当前聊天与在学焦点，通常给 3 至 5 个最直接前后因果衔接的小知识点即可（确有更深链路依赖再自然延展，绝不要把整本教材目录全搬进来）；\n"
                "2. 每个节点必须是 15–25 分钟能讲透、能用 1–3 道具体题直接检验的最小知识单元（如「格雷码与补码」「德摩根定律」「卡诺图画圈化简」「建立时间与保持时间」「等价关系与等价类」）；\n"
                "3. 严禁保留或输出整章/整门课名（如「数字电路基础」「离散数学基础」「数据结构」），严禁使用「基础导论/核心机制/典型方法/综合实战/前置直觉」等空泛占位词；\n"
                "4. 若某原子知识点在已有标签词表里已存在，直接复用原标签名；缺失处新造精准清晰的短标签名。\n"
            )
        else:
            mode_instruction = (
                f"请严格结合上面的具体聊天内容、错题卡点与在学笔记，围绕目标知识点「{topic}」定制一条从关键前置小知识点到目标本身的学习路径（最后一步为「{topic}」）。\n"
                "粒度与克制要求：\n"
                "1. 只保留学习者此刻真正需要补齐的前置与衔接点（通常 3 至 5 步，不设硬上限，有真实必要再延展，绝不强行凑长或铺整本教材）；\n"
                "2. 每一步必须是具体可验证的原子知识点（单一概念/公式/定律/算法步骤/硬件机制），严禁输出整章名（如「数字电路基础」「微积分基础」）或「基础导论/前置直觉/核心机制/典型方法/综合实战」等空泛模板名；\n"
                "3. 优先复用已有原子知识标签词表里的名称，确实缺失的前置再造新标签名。\n"
            )
        summary_parts = [f"已有原子知识 Tag 词表（O(1) 局部）：{tag_vocab_txt}"]
        if study_ctx["context_text"]:
            summary_parts.append(study_ctx["context_text"])
        assembled = assembler.build_scenario_prompt(
            "goal_plan",
            task_payload=(
                f"目标主题：{topic}（所属方向：{subj_hint}）。\n"
                f"学习者背景：{stage} {major}。补充要求：{body.goal_note or '严格结合具体聊天内容与在学记录，按原子知识点粒度只拆最必要的前后依赖'}。\n"
                f"{mode_instruction}"
                "文字简洁自然，严禁 Emoji。\n"
                '严格输出 JSON：{"subject": "学科(2-8字)", "steps": [{"name": "具体原子知识点名(2-20字)", "summary": "为何要先学它以及核心检验点(15-50字)"}]}'
            ),
            slots={"summary": "\n\n".join(summary_parts)},
            include_learner=True,
            subject=subj_hint,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="extract")
        except Exception as exc:  # noqa: BLE001
            log.debug("customize_learning_path LLM fallback for %s: %s", topic, exc)
            parsed = None
        if isinstance(parsed, dict):
            resolved_subj = str(parsed.get("subject") or subj_hint).strip()[:24] or subj_hint
            raw_steps = parsed.get("steps") or parsed.get("concepts") or []
            if isinstance(raw_steps, list):
                cleaned_llm = [
                    s for s in raw_steps
                    if isinstance(s, dict)
                    and str(s.get("name") or "").strip()
                    and not (resolved_mode == "decompose" and str(s.get("name") or "").strip().casefold() == topic.casefold())
                ]
                non_template = [
                    s for s in cleaned_llm
                    if not curator._COARSE_TEMPLATE_SUFFIX_RE.search(str(s.get("name") or "").strip())
                ]
                if len(non_template) >= 2:
                    parsed_steps = non_template
                elif cleaned_llm:
                    parsed_steps = cleaned_llm

    if not parsed_steps:
        fallback_used = True
        domain_match = curator.atomic_decomposition_for_topic(f"{topic} {study_ctx['raw_text'][:240]}", resolved_subj)
        if domain_match:
            dom_subj, dom_steps = domain_match
            if not subj_hint or curator.is_coarse_concept_name(subj_hint):
                resolved_subj = dom_subj
            parsed_steps = _select_focused_atomic_steps(
                dom_steps,
                topic=topic,
                chat_text=study_ctx["raw_text"],
                max_steps=4,
            )
        else:
            related_existing = [
                {"name": t["name"], "summary": f"复用已有概念「{t['name']}」作为前置衔接（可自由增删改名）"}
                for t in tag_registry
                if t["name"].casefold() != topic.casefold()
                and (not resolved_subj or str(t.get("subject") or "").casefold() == resolved_subj.casefold())
            ][:2]
            if related_existing:
                parsed_steps = [*related_existing, {"name": topic, "summary": str((anchor_c or {}).get("summary") or f"目标知识点：{topic}")}]
            else:
                base = topic[:18]
                parsed_steps = [
                    {"name": f"{base}·前置定义", "summary": f"离线草案：建议改为当前聊天涉及的 1 个具体前置定义或定理（可编辑）。"},
                    {"name": topic, "summary": str((anchor_c or {}).get("summary") or f"目标知识点：{topic}")},
                ]

    # 整理步骤：长度不设短截断（允许最多 30 步原子链），去重并附已有标签复用/粗粒度检查标识
    norm_steps: list[dict[str, Any]] = []
    seen_s: set[str] = set()
    for st_item in parsed_steps[:30]:
        nm = str(st_item.get("name") or "").strip()[:48]
        if not nm:
            continue
        k = nm.casefold()
        if k in seen_s:
            continue
        seen_s.add(k)
        ex = existing_by_norm.get(k) or g.find_concept(nm)
        norm_steps.append({
            "name": nm,
            "summary": str(st_item.get("summary") or (ex.get("summary") if ex else "") or "").strip()[:160],
            "subject": str(st_item.get("subject") or (ex.get("subject") if ex else "") or resolved_subj).strip()[:24],
            "is_new_tag": ex is None,
            "is_coarse": curator.is_coarse_concept_name(nm),
            "existing_id": ex["id"] if ex else None,
            "mastery": round(float(ex.get("mastery") or 0.0), 3) if ex else 0.0,
        })

    # 仅在 prereq 模式保证目标知识点位于末尾；decompose 模式下不再把宽泛章节名重新塞回链尾
    if resolved_mode == "prereq" and topic.casefold() not in seen_s:
        norm_steps.append({
            "name": topic,
            "summary": str((anchor_c or {}).get("summary") or f"目标知识点：{topic}"),
            "subject": str((anchor_c or {}).get("subject") or resolved_subj),
            "is_new_tag": anchor_c is None,
            "is_coarse": curator.is_coarse_concept_name(topic),
            "existing_id": anchor_c["id"] if anchor_c else None,
            "mastery": round(float(anchor_c.get("mastery") or 0.0), 3) if anchor_c else 0.0,
        })

    if body.preview_only:
        return {
            "preview": True,
            "mode": resolved_mode,
            "is_coarse_topic": is_coarse_topic,
            "can_replace_coarse": can_replace,
            "fallback_used": fallback_used,
            "grounded_sessions": study_ctx["grounded_sessions"],
            "topic": topic,
            "subject": resolved_subj,
            "steps": norm_steps,
        }

    # 确认落库：经 DAG 无环护栏写入原子节点与 prereq 有向边
    saved_nodes: list[dict[str, Any]] = []
    links_added = 0
    cycles_blocked = 0
    for idx, st_item in enumerate(norm_steps):
        is_target = idx == len(norm_steps) - 1
        ex = g.get_concept(st_item["existing_id"]) if st_item.get("existing_id") else g.find_concept(st_item["name"], st_item["subject"])
        if ex:
            c_row = ex
        else:
            c_row = await g.upsert_concept(
                st_item["name"],
                st_item["subject"] or resolved_subj,
                st_item["summary"],
                status="learning" if is_target else "new",
                source_origin="chat" if body.session_id else "goal",
            )
        saved_nodes.append(c_row)
        if idx > 0:
            prev_c = saved_nodes[idx - 1]
            if prev_c["id"] != c_row["id"]:
                if _would_create_prereq_cycle(prev_c["id"], c_row["id"]):
                    cycles_blocked += 1
                else:
                    g.add_link(
                        prev_c["id"],
                        c_row["id"],
                        "prereq",
                        f"原子学习路径：{prev_c['name']} → {c_row['name']}",
                        confirmed=True,
                        origin="custom_path",
                        confidence=0.92,
                    )
                    links_added += 1

    # 若是对已有粗粒度章节节点拆细：无笔记骨架占位直接迁移关系与目标后就地替换；有笔记/掌握资产则以 part 归组保留
    replaced_coarse_id: str | None = None
    if resolved_mode == "decompose" and anchor_c and saved_nodes:
        saved_id_set = {n["id"] for n in saved_nodes}
        if anchor_c["id"] not in saved_id_set:
            if body.replace_coarse and can_replace:
                head_id = saved_nodes[0]["id"]
                tail_id = saved_nodes[-1]["id"]
                old_links = g.list_links(concept_id=anchor_c["id"])
                for lk in old_links:
                    ltype = lk.get("type") or "prereq"
                    if lk["src"] == anchor_c["id"] and lk["dst"] not in saved_id_set:
                        if ltype != "prereq" or not _would_create_prereq_cycle(tail_id, lk["dst"]):
                            g.add_link(tail_id, lk["dst"], ltype, lk.get("reason") or "", confirmed=lk.get("confirmed", True), origin=lk.get("origin") or "custom_path", confidence=float(lk.get("confidence") or 0.85))
                    elif lk["dst"] == anchor_c["id"] and lk["src"] not in saved_id_set:
                        if ltype != "prereq" or not _would_create_prereq_cycle(lk["src"], head_id):
                            g.add_link(lk["src"], head_id, ltype, lk.get("reason") or "", confirmed=lk.get("confirmed", True), origin=lk.get("origin") or "custom_path", confidence=float(lk.get("confidence") or 0.85))
                _migrate_goals_for_decomposed_concept(anchor_c["name"], anchor_c["id"], [n["name"] for n in saved_nodes])
                g.delete_concept(anchor_c["id"])
                replaced_coarse_id = anchor_c["id"]
            else:
                for sn in saved_nodes:
                    if sn["id"] != anchor_c["id"]:
                        g.add_link(sn["id"], anchor_c["id"], "part", f"拆细自「{anchor_c['name']}」", confirmed=True, origin="decompose", confidence=0.9)

    final_anchor_id = saved_nodes[-1]["id"] if saved_nodes else (anchor_c["id"] if anchor_c else "")
    # 若从具体会话定制，同步把最终原子焦点回写到 session.meta，让首页与该对话即时联动
    if body.session_id and final_anchor_id:
        try:
            from ..harness import sessions as _sess_mod
            s_row = _sess_mod.get_session(body.session_id)
            if s_row:
                _sess_mod.update_session(
                    body.session_id,
                    {"meta": {**(s_row.get("meta") or {}), "last_active_concept_id": final_anchor_id}},
                )
        except Exception:  # noqa: BLE001
            log.debug("Failed binding customized path anchor to session %s", body.session_id, exc_info=True)
    planner._invalidate_today_plan()
    return {
        "ok": True,
        "mode": resolved_mode,
        "anchor_id": final_anchor_id,
        "replaced_coarse_id": replaced_coarse_id,
        "grounded_sessions": study_ctx["grounded_sessions"],
        "links_added": links_added,
        "cycles_blocked": cycles_blocked,
        "path": planner.build_learning_path_detail(final_anchor_id) if final_anchor_id else None,
        "tracks": planner.list_learning_path_tracks()["tracks"],
    }


@router.get("/cross-insights")
def get_cross_insights(limit: int = 4):
    return planner.cross_insights(limit=max(1, min(12, int(limit))))


@router.get("/extensions")
def get_vertical_extensions(limit: int = 6):
    return planner.vertical_extensions(limit=max(1, min(12, int(limit))))


@router.get("/calendar")
def get_calendar_month(month: str | None = None):
    try:
        return planner.calendar_month(month)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/day/{date_str}")
def get_day_ledger(date_str: str):
    try:
        return planner.day_ledger(date_str)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/recommendations")
def recommendations():
    return planner.recommendations()


@router.get("/report")
def report():
    return planner.weekly_report()


# ---------------------------------------------------------------- 目标
class GoalIn(BaseModel):
    title: str
    target_date: str | None = None
    daily_minutes: int | None = None
    concepts: list[str] | None = None
    background: str = ""


class AIGoalPlanIn(BaseModel):
    title: str
    target_date: str | None = None
    daily_minutes: int = 60
    background: str = ""
    stage: str = ""
    grade: str = ""
    major: str = ""
    approved_concepts: list[dict[str, Any]] | None = None
    draft_cards: bool = True


@router.post("/goals/preview-plan")
async def goals_preview_plan(body: AIGoalPlanIn):
    """生成前可编辑学习计划预览（T4 模板，传入已有概念掌握度避免重复拆解已稳基础）。"""
    from ..graph import graph as g
    from ..harness import assembler
    from ..providers.registry import llm_for

    title = (body.title or "").strip()
    if not title:
        raise AppError("ERR_LEARN_GOAL_TITLE_EMPTY", status_code=400)
    prof = learner.get_profile()
    stage = (body.stage or prof.get("stage") or "").strip()
    grade = (body.grade or prof.get("grade") or "").strip()
    major = (body.major or prof.get("major") or "").strip()
    student_desc = " ".join(x for x in (stage, grade, major) if x).strip() or "普通学习者"
    existing_c = [
        f"{c['name']}({int(round(float(c.get('mastery') or 0) * 100))}%)"
        for c in g.list_concepts()
        if c.get("kind") != "idea"
    ][:12]
    summary_slot = f"已有概念与掌握度：{'、'.join(existing_c)}" if existing_c else "暂无已有概念"

    assembled = assembler.build_scenario_prompt(
        "goal_plan",
        task_payload=(
            f"学生身份：{student_desc}。\n学习目标：{title}。\n补充：{body.background or '贴合该学段与专业'}。\n"
            "请将该目标拆解为按前置依赖串联的【具体原子知识点链】（长度按真实逻辑深度灵活决定，通常 5–10 个，跳过已高掌握的基础），以及 2 张首轮复习卡草稿。\n"
            "严格粒度要求：每个节点必须是 15–25 分钟可讲透、可用 1–3 道具体题直接检验的小知识点（如「卡诺图画圈化简」「建立时间与保持时间」「等价关系与等价类」），"
            "严禁输出整门课/整章标题（如「数字电路基础」「离散数学基础」）或「基础导论/核心机制/典型方法/综合实战」等空泛模板词，不要使用 Emoji。\n"
            '严格输出 JSON：{"subject": "学科(2-6字)", "concepts": [{"name": "原子知识点名(2-20字)", "summary": "一句话核心检验点"}], "cards": [{"front": "问题", "back": "答案"}]}'
        ),
        slots={"summary": summary_slot},
        include_learner=True,
        subject=major or title,
    )
    sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
    parsed = None
    try:
        parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="extract")
    except Exception:
        parsed = None

    if not isinstance(parsed, dict) or not isinstance(parsed.get("concepts"), list) or not parsed.get("concepts"):
        from ..graph import curator
        dom_match = curator.atomic_decomposition_for_topic(f"{title} {major}", stage)
        if dom_match:
            dom_subj, dom_steps = dom_match
            picked_dom = _select_focused_atomic_steps(dom_steps, topic=title, chat_text=body.background or "", max_steps=4)
            parsed = {
                "subject": (major or dom_subj)[:16],
                "concepts": picked_dom,
                "cards": [{"front": f"请用一句话说出「{picked_dom[0]['name']}」的核心判定边界是什么？", "back": picked_dom[0]["summary"]}],
            }
        else:
            short_base = (major or title)[:16]
            parsed = {
                "subject": short_base,
                "concepts": [
                    {"name": title[:24], "summary": f"围绕「{title}」的起步入口（连接 AI 模型或手动增补前置原子知识点即可细化路径）。"},
                ],
                "cards": [{"front": f"学习「{title}」前最关键的定义与前提条件是什么？", "back": ""}],
            }
    return {
        "title": title,
        "subject": str(parsed.get("subject") or major or title)[:16],
        "concepts": [
            {"name": str(c.get("name") or "").strip()[:48], "summary": str(c.get("summary") or "").strip()[:160]}
            for c in (parsed.get("concepts") or [])
            if isinstance(c, dict) and str(c.get("name") or "").strip()
        ][:16],
        "cards": [
            {"front": str(cd.get("front") or "").strip(), "back": str(cd.get("back") or "").strip()}
            for cd in (parsed.get("cards") or [])
            if isinstance(cd, dict) and str(cd.get("front") or "").strip()
        ][:4],
    }


@router.post("/goals/ai-plan")
async def goals_ai_plan(body: AIGoalPlanIn):
    """利用当前接入的 AI 模型或用户已确认的预览计划，将学习目标拆解为概念节点、前置路径、复习卡草稿与今日计划。"""
    from ..graph import graph as g
    from ..providers.registry import llm_for

    title = (body.title or "").strip()
    if not title:
        raise AppError("ERR_LEARN_GOAL_TITLE_EMPTY", status_code=400)
    daily_min = max(1, min(1440, int(body.daily_minutes or 60)))

    prof = learner.get_profile()
    stage = (body.stage or prof.get("stage") or "").strip()
    grade = (body.grade or prof.get("grade") or "").strip()
    major = (body.major or prof.get("major") or "").strip()
    student_desc = " ".join(x for x in (stage, grade, major) if x).strip() or "普通学习者"

    # 单目标备注提取的偏好按学科隔离写入习惯清单，绝不覆写全局 prefs
    goal_scope_subj = (major or title)[:24]
    applied_labels, _ = learner.apply_goal_note_habits(body.background, goal_scope_subj)

    parsed = None
    if body.approved_concepts and isinstance(body.approved_concepts, list):
        parsed = {
            "subject": (major or title)[:16],
            "concepts": body.approved_concepts,
            "cards": [
                {
                    "front": f"请用自己的话解释「{str(c.get('name') or '').strip()}」的核心要点",
                    "back": str(c.get("summary") or "").strip(),
                }
                for c in body.approved_concepts[:3]
                if isinstance(c, dict) and str(c.get("name") or "").strip()
            ],
        }
    else:
        from ..harness import assembler
        existing_c = [
            f"{c['name']}({int(round(float(c.get('mastery') or 0) * 100))}%)"
            for c in g.list_concepts()
            if c.get("kind") != "idea"
        ][:12]
        summary_slot = f"已有概念与掌握度：{'、'.join(existing_c)}" if existing_c else "暂无已有概念"
        assembled = assembler.build_scenario_prompt(
            "goal_plan",
            task_payload=(
                f"学生身份：{student_desc}。\n"
                f"学习目标：{title}。\n"
                f"补充信息：{body.background or '请严格贴合该学段、年级与专业的课程标准和认知深度'}。\n"
                f"每日学习时长：{daily_min} 分钟；目标日期：{body.target_date or '持续学习'}。\n\n"
                "请严格匹配该学生的学段、年级与专业水平（跳过已高掌握的基础），将该目标拆解为一条按前置依赖衔接的【具体原子知识点链】（长度按真实逻辑深度灵活决定，一般 5–10 个），并附上 3 张适合首轮复习的记忆卡。\n"
                "严格粒度要求：每个知识点必须可在 15–25 分钟内讲透并出题检验（如「卡诺图画圈化简」「建立时间与保持时间」「等价关系与等价类」），严禁使用整章/课程大类名（如「数字电路基础」「离散数学基础」）或「基础导论/核心原理/典型方法/综合实战」等空泛模板词。\n"
                "文字要求：表述简洁自然，严禁使用任何 Emoji 表情符号，不要使用方头括号、直角引号或弯引号等特殊标点。\n"
                "严格输出 JSON 对象，格式如下：\n"
                '{"subject": "学科简称(2-8字)", '
                '"concepts": [{"name": "原子知识点名称(2-20字)", "summary": "一句话核心直觉与检验点(20-55字)"}], '
                '"cards": [{"front": "正面提问", "back": "背面简明答案"}]}'
            ),
            slots={"summary": summary_slot},
            include_learner=True,
            subject=goal_scope_subj,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        try:
            parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="extract")
        except Exception:
            parsed = None

    if not isinstance(parsed, dict) or not isinstance(parsed.get("concepts"), list) or not parsed.get("concepts"):
        from ..graph import curator
        dom_match = curator.atomic_decomposition_for_topic(f"{title} {major}", stage)
        if dom_match:
            dom_subj, dom_steps = dom_match
            picked_dom = _select_focused_atomic_steps(dom_steps, topic=title, chat_text=body.background or "", max_steps=4)
            parsed = {
                "subject": (major or dom_subj)[:16],
                "concepts": picked_dom,
                "cards": [
                    {"front": f"请说明「{picked_dom[0]['name']}」最核心的判定条件或边界是什么？", "back": picked_dom[0]["summary"]},
                ],
            }
        else:
            short_base = (major or title)[:16]
            parsed = {
                "subject": short_base,
                "concepts": [
                    {"name": title[:24], "summary": f"围绕「{title}」的起步入口（可在学习路径点「拆细/定制」继续展开原子前置链）。"},
                ],
                "cards": [
                    {"front": f"学习「{title}」最先需要厘清的核心定义与前提是什么？", "back": "明确定义边界、适用条件以及与已有知识的连接点。"},
                ],
            }

    subj = str(parsed.get("subject") or "核心主线").strip()[:16] or "核心主线"
    raw_concepts = [c for c in (parsed.get("concepts") or []) if isinstance(c, dict) and str(c.get("name") or "").strip()][:16]
    created_concepts: list[dict] = []
    for idx, item in enumerate(raw_concepts):
        cname = str(item["name"]).strip()[:32]
        csum = str(item.get("summary") or "").strip()[:160]
        st = "learning" if idx == 0 else "new"
        c_row = await g.upsert_concept(cname, subj, csum, status=st, source_origin="goal")
        if idx == 0:
            g.set_mastery(c_row["id"], 0.1, "learning")
        created_concepts.append(c_row)
        if idx > 0:
            prev_c = created_concepts[idx - 1]
            g.add_link(prev_c["id"], c_row["id"], "prereq", f"先掌握 {prev_c['name']} 再推进 {cname}", confirmed=True, origin="ai_goal", confidence=0.92)

    cards_created = 0
    drafts_created = 0
    for cd in (parsed.get("cards") or [])[:4]:
        if isinstance(cd, dict) and str(cd.get("front") or "").strip():
            ref = created_concepts[0]["id"] if created_concepts else "goal"
            front_txt = str(cd["front"]).strip()
            back_txt = str(cd.get("back") or "").strip()
            _create_study_draft(
                kind="card",
                title=front_txt[:60],
                payload={
                    "front": front_txt,
                    "back": back_txt,
                    "kind": "concept",
                    "ref_id": ref,
                    "concept": created_concepts[0]["name"] if created_concepts else title,
                },
                source_type="goal",
                source_ref=title,
            )
            drafts_created += 1

    # 将旧目标设为非主活跃或共存，创建新目标并重排今日计划
    concept_names = [c["name"] for c in created_concepts]
    goal = planner.create_goal(title, body.target_date or None, daily_min, concept_names)
    try:
        if not exercises.list_sets():
            exercises.ensure_starter_set(stage, major)
    except Exception:  # noqa: BLE001
        log.warning("Failed to ensure starter question set after smart goal create", exc_info=True)
    new_plan = planner.daily_plan(regenerate=True)
    return {
        "goal": goal,
        "concepts": created_concepts,
        "cards_created": cards_created,
        "drafts_created": drafts_created,
        "plan": new_plan,
        "applied_prefs": applied_labels,
    }


@router.get("/goals")
def goals_list(active_only: bool = False, include_archived: bool = False):
    return planner.list_goals(active_only=active_only and not include_archived)


@router.post("/goals")
async def goals_create(body: GoalIn):
    from ..graph import graph as g

    prof = learner.get_profile()
    stage = prof.get("stage") or ""
    major = prof.get("major") or ""

    subj, skel_items = planner.starter_concepts_for_identity(stage, major, body.title)
    raw_note = body.background or body.concepts or ""
    applied_labels, cleaned_concepts = learner.apply_goal_note_habits(raw_note, subj)
    if body.concepts and body.background:
        # 两者都传时合并非偏好概念
        _, _, extra_c = learner.extract_teaching_prefs_from_note(body.concepts)
        cleaned_concepts = list(dict.fromkeys([*extra_c, *cleaned_concepts]))
    if cleaned_concepts:
        node_specs = [{"name": nm[:32], "summary": f"围绕「{body.title}」的骨架节点：{nm}"} for nm in cleaned_concepts[:6]]
    else:
        node_specs = skel_items

    skeleton_concepts: list[dict] = []
    prev_c = None
    for idx, spec in enumerate(node_specs):
        try:
            c_row = await g.upsert_concept(
                spec["name"],
                subj,
                spec.get("summary") or "",
                status="learning" if idx == 0 else "new",
                source_origin="goal",
            )
            skeleton_concepts.append(c_row)
            if prev_c and prev_c["id"] != c_row["id"]:
                g.add_link(
                    prev_c["id"],
                    c_row["id"],
                    "prereq",
                    f"「{body.title}」骨架路径：{prev_c['name']} → {c_row['name']}",
                    confirmed=True,
                    origin="goal_skeleton",
                    confidence=0.88,
                )
            prev_c = c_row
        except Exception:  # noqa: BLE001
            log.warning("Failed to seed goal skeleton concept %s", spec.get("name"), exc_info=True)

    final_concepts = cleaned_concepts or [c["name"] for c in skeleton_concepts]
    goal = planner.create_goal(body.title, body.target_date, body.daily_minutes, final_concepts)
    try:
        if not exercises.list_sets():
            exercises.ensure_starter_set(stage, major)
    except Exception:  # noqa: BLE001
        log.warning("Failed to ensure starter question set after goal create", exc_info=True)
    new_plan = planner.daily_plan(regenerate=True)
    return {
        **goal,
        "goal": goal,
        "skeleton_concepts": skeleton_concepts,
        "applied_prefs": applied_labels,
        "plan": new_plan,
    }


@router.put("/goals/{goal_id}")
def goals_update(goal_id: str, fields: dict[str, Any]):
    try:
        return planner.update_goal(goal_id, fields)
    except NotFound as e:
        raise _nf(e) from None


@router.delete("/goals/{goal_id}")
def goals_delete(goal_id: str):
    try:
        planner.delete_goal(goal_id)
    except NotFound as e:
        raise _nf(e) from None
    return {"ok": True}


# ---------------------------------------------------------------- 停车场
class ParkingIn(BaseModel):
    name: str
    reason: str = ""
    session_id: str | None = None


@router.get("/parking")
def parking_list(done: bool = False):
    return planner.list_parking(done)


@router.post("/parking")
def parking_add(body: ParkingIn):
    return planner.add_parking(body.name, body.reason, body.session_id)


@router.put("/parking/{parking_id}/done")
def parking_done(parking_id: str):
    try:
        return planner.done_parking(parking_id)
    except NotFound as e:
        raise _nf(e) from None


# ---------------------------------------------------------------- P1-1 统一「今日」队列 + 冲刺参数 (exam/buffer/rollover)
def _get_sprint_config() -> dict[str, Any]:
    saved = db.get_setting("learn_sprint_config", {}) or {}
    uprefs = db.get_setting("user_preferences", {}) or {}
    up_sprint = uprefs.get("sprint_config") if isinstance(uprefs, dict) else {}
    if not isinstance(up_sprint, dict):
        up_sprint = {}
    goals = planner.list_goals(active_only=True) or planner.list_goals()
    default_exam = goals[0].get("target_date") if goals else ""
    prof = learner.get_profile()
    defaults = config.SprintConfigPrefs().model_dump()
    raw = {
        "exam_date": saved.get("exam_date") if saved.get("exam_date") is not None else (up_sprint.get("exam_date") if up_sprint.get("exam_date") is not None else (default_exam or defaults["exam_date"])),
        "daily_minutes": saved.get("daily_minutes") if saved.get("daily_minutes") is not None else (up_sprint.get("daily_minutes") if up_sprint.get("daily_minutes") is not None else (prof.get("daily_minutes") or defaults["daily_minutes"])),
        "buffer_days": saved.get("buffer_days") if saved.get("buffer_days") is not None else (up_sprint.get("buffer_days") if up_sprint.get("buffer_days") is not None else defaults["buffer_days"]),
        "rollover_hour": saved.get("rollover_hour") if saved.get("rollover_hour") is not None else (up_sprint.get("rollover_hour") if up_sprint.get("rollover_hour") is not None else defaults["rollover_hour"]),
    }
    try:
        return config.SprintConfigPrefs.model_validate(raw).model_dump()
    except ValidationError:
        return defaults


class SprintConfigIn(BaseModel):
    exam_date: str | None = None
    daily_minutes: config.StrictIntField | None = None
    buffer_days: config.StrictIntField | None = None
    rollover_hour: config.StrictIntField | None = None


@router.get("/sprint-config")
def get_sprint_config():
    return _get_sprint_config()


@router.put("/sprint-config")
def put_sprint_config(body: SprintConfigIn):
    cur = _get_sprint_config()
    inc = body.model_dump(exclude_unset=True)
    merged = {**cur, **inc}
    try:
        cfg = config.SprintConfigPrefs.model_validate(merged).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()) from None
    old_day = config.logical_today(rollover_hour=cur.get("rollover_hour")).isoformat()
    db.set_setting("learn_sprint_config", cfg)
    uprefs = db.get_setting("user_preferences", {}) or {}
    if isinstance(uprefs, dict):
        uprefs["sprint_config"] = dict(cfg)
        db.set_setting("user_preferences", uprefs)
    new_day = config.logical_today(rollover_hour=cfg["rollover_hour"]).isoformat()
    for d_inv in {old_day, new_day}:
        db.exec("DELETE FROM plans WHERE date=?", (d_inv,))
    return cfg


@router.get("/today-queue")
def get_today_queue(limit: int = 40):
    """P1-1 统一今日队列：合并到期闪卡 + 待重做错题 + 先修依赖优先的薄弱图谱节点 + 到期笔记。"""
    from ..graph import graph as g
    from ..vault import store as vstore

    cfg = _get_sprint_config()
    eff_today = config.logical_today(rollover_hour=cfg["rollover_hour"])
    eff_today_str = eff_today.isoformat()

    days_to_exam = planner.days_remaining_to(cfg["exam_date"], today=eff_today)

    in_buffer = days_to_exam is not None and 0 <= days_to_exam <= cfg["buffer_days"]

    items: list[dict[str, Any]] = []

    # 1. 到期闪卡（考前缓冲期自动暂停全新未学卡，只保留复习巩固卡；按换日口径统一取足量到期卡）
    due_cards = fsrs.due_cards(now=config.local_now().astimezone(timezone.utc), limit=max(100, limit))
    card_count = 0
    for c in due_cards:
        reps = int(c.get("reps") or 0)
        if in_buffer and reps == 0:
            continue
        card_count += 1
        items.append({
            "id": f"card:{c['id']}",
            "kind": "card",
            "ref_id": c["id"],
            "title": planner.truncate_math_safe(c.get("front") or "复习记忆卡", 56),
            "subtitle": f"间隔复习 · 已复习 {reps} 次",
            "priority": 95 if reps > 0 else 65,
            "source_ref": c.get("ref_id") or "",
            "card": c,
        })

    # 2. 待重做错题
    wrong_items = exercises.wrong_book(include_graduated=False)
    wrong_count = 0
    for w in wrong_items[:15]:
        q = w.get("question") or {}
        wrong_count += 1
        first_line = str(q.get("stem") or w.get("stem") or "待重做错题").splitlines()[0]
        stem = planner.truncate_math_safe(first_line, 56)
        items.append({
            "id": f"wrong:{w.get('question_id')}",
            "kind": "wrong",
            "ref_id": w.get("question_id"),
            "title": stem,
            "subtitle": f"错题重做 · 已错 {w.get('wrong_count', 1)} 次 · {w.get('last_cause') or '概念待巩固'}",
            "priority": 90 + min(8, int(w.get("wrong_count") or 1)),
            "wrong": w,
        })

    # 3. 薄弱图谱节点（先修依赖边 prereq 优先；无逻辑依赖时按「最近在学 + 掌握度高但未满」收口优先；过滤未触碰 kb_catalog）
    concepts = g.list_concepts()
    links = g.list_links()
    weak_ids = {c["id"] for c in concepts if float(c.get("mastery") or 0) < 0.8}
    prereq_children: dict[str, int] = {}
    for lk in links:
        if lk.get("type") in ("prereq", "part") and lk.get("dst") in weak_ids:
            prereq_children[lk["src"]] = prereq_children.get(lk["src"], 0) + 1

    node_count = 0
    for c in concepts:
        if c.get("kind") == "idea":
            continue
        mastery_val = float(c.get("mastery") or 0)
        status = c.get("status") or "new"
        if mastery_val >= 0.8 and status == "mastered":
            continue
        if str(c.get("source_origin") or "") == "kb_catalog" and status == "new" and mastery_val <= 0:
            continue
        if in_buffer and status == "new":
            continue
        node_count += 1
        dependents = prereq_children.get(c["id"], 0)
        pct = int(round(mastery_val * 100))
        if dependents > 0:
            prio = 84 + min(12, dependents * 4) + int(mastery_val * 4)
            sub_prefix = f"先修前置优先（影响 {dependents} 个下游节点）· "
        elif status in ("learning", "review") or mastery_val > 0:
            # 无逻辑依赖时，掌握度高但未满的在学概念优先收口
            prio = 74 + int(mastery_val * 14)
            sub_prefix = "临门收口优先 · " if mastery_val >= 0.45 else "正在学习 · "
        else:
            prio = 58
            sub_prefix = ""
        items.append({
            "id": f"node:{c['id']}",
            "kind": "node",
            "ref_id": c["id"],
            "title": c["name"],
            "subtitle": f"{sub_prefix}掌握度 {pct}% · {c.get('subject') or '综合'}",
            "mastery": pct,
            "prereq_dependents": dependents,
            "priority": prio,
            "source_note": c.get("note_path") or "",
            "concept": c,
        })

    # 4. 到期复习笔记（从笔记实体读取 frontmatter 中的 next_review）
    note_count = 0
    for n in vstore.list_notes():
        p = n.get("path") or ""
        if p.startswith(("_memories/", "_inbox/")) or vstore.is_private_path(p):
            continue
        fm = n.get("frontmatter") or {}
        if not fm and p:
            try:
                full_n = vstore.read_note(p)
                fm = (full_n or {}).get("frontmatter") or {}
            except Exception:  # noqa: BLE001
                fm = {}
        st = str(fm.get("status") or n.get("status") or "new")
        next_rev = str(fm.get("next_review") or "")
        is_due = bool(next_rev and next_rev <= eff_today_str)
        if not is_due and st not in ("review", "learning"):
            continue
        if st == "mastered" and not is_due:
            continue
        note_count += 1
        items.append({
            "id": f"note:{p}",
            "kind": "note",
            "ref_id": p,
            "title": n.get("title") or p,
            "subtitle": f"{'今日到期复习' if is_due else '待巩固笔记'} · 状态 {st}" + (f" · 下次 {next_rev}" if next_rev else ""),
            "mastery_state": st,
            "next_review": next_rev,
            "priority": 86 if is_due else 62,
        })

    # 区分「今日应办（到期闪卡 + 错题 + 到期笔记 + 今日计划焦点项）」与「知识库全量待学薄弱节点」，严格采用同一换日口径
    plan_today = planner.daily_plan(eff_today_str)
    plan_focus_blocks = [b for b in (plan_today.get("blocks") or []) if not b.get("done")]
    plan_focus_count = len(plan_focus_blocks)
    actionable_today = card_count + wrong_count + note_count + (plan_focus_count if plan_focus_count else min(node_count, 4))

    items.sort(key=lambda x: -float(x.get("priority") or 0))
    return {
        "effective_today": eff_today_str,
        "sprint_config": cfg,
        "days_to_exam": days_to_exam,
        "in_pre_exam_buffer": in_buffer,
        "counts": {
            "cards": card_count,
            "wrong": wrong_count,
            "nodes": node_count,
            "backlog_nodes": node_count,
            "plan_focus": plan_focus_count,
            "notes": note_count,
            "today_total": actionable_today,
            "total": actionable_today,
            "library_total": len(items),
        },
        "items": items[:max(10, min(100, limit))],
    }


# ---------------------------------------------------------------- P1-3 AI 待确认草稿箱 + 学习画像快照回滚
def _ensure_p1_tables() -> None:
    """Deprecated compatibility no-op: study_drafts and profile_snapshots are managed in app.db.MIGRATIONS."""
    db.conn()


def _save_profile_snapshot(prof: dict[str, Any], reason: str = "") -> dict[str, Any]:
    sid = f"ps_{db.new_id()[:10]}"
    now = db.now()
    db.insert(
        "profile_snapshots",
        {"id": sid, "reason": reason[:80], "profile_json": json.dumps(prof, ensure_ascii=False), "created": now},
        replace=True,
    )
    old = db.q("SELECT id FROM profile_snapshots ORDER BY created DESC LIMIT -1 OFFSET 10")
    for r in old:
        db.exec("DELETE FROM profile_snapshots WHERE id=?", (r["id"],))
    return {"id": sid, "reason": reason, "created": now}


@router.get("/profile/snapshots")
def list_profile_snapshots():
    rows = db.q("SELECT id, reason, created, profile_json FROM profile_snapshots ORDER BY created DESC LIMIT 10")
    out = []
    for r in rows:
        try:
            pj = json.loads(r.get("profile_json") or "{}")
        except Exception:  # noqa: BLE001
            pj = {}
        rules_cnt = len((pj.get("prefs") or {}).get("rules") or [])
        out.append({"id": r["id"], "reason": r["reason"], "created": r["created"], "rules_count": rules_cnt})
    return out


@router.post("/profile/rollback/{snap_id}")
def rollback_profile_snapshot(snap_id: str):
    row = db.q1("SELECT * FROM profile_snapshots WHERE id=?", (snap_id,))
    if not row:
        raise AppError("ERR_LEARN_PROFILE_SNAPSHOT_NOT_FOUND", status_code=404, params={"snap_id": snap_id})
    prev = json.loads(row["profile_json"])
    restored = learner.update_profile(prev)
    return {"ok": True, "profile": restored, "restored_from": snap_id}


def _create_study_draft(kind: str, title: str, payload: dict[str, Any], source_type: str = "", source_ref: str = "") -> dict[str, Any]:
    return draft_store.create_draft(kind, title, payload, source_type=source_type, source_ref=source_ref)


class DraftItemIn(BaseModel):
    kind: str = "card"  # card | question
    title: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    source_type: str = ""
    source_ref: str = ""


class DraftBatchIn(BaseModel):
    items: list[DraftItemIn] = Field(default_factory=list)


@router.get("/drafts")
def list_study_drafts(status: str = "pending", kind: str | None = None):
    return draft_store.list_drafts(status, kind=kind)


@router.post("/drafts")
def create_study_drafts(body: DraftBatchIn):
    created = [
        _create_study_draft(it.kind, it.title, it.payload, it.source_type, it.source_ref)
        for it in (body.items or [])
    ]
    return {"created": created, "count": len(created)}


@router.get("/drafts/{draft_id}")
def get_study_draft(draft_id: str):
    d = draft_store.get_draft(draft_id)
    if not d:
        raise AppError("ERR_LEARN_DRAFT_NOT_FOUND", status_code=404, params={"id": draft_id})
    return d


@router.put("/drafts/{draft_id}")
def update_study_draft(draft_id: str, fields: dict[str, Any]):
    existing = draft_store.get_draft(draft_id)
    if not existing:
        raise AppError("ERR_LEARN_DRAFT_NOT_FOUND", status_code=404, params={"id": draft_id})
    if existing["status"] != "pending":
        raise AppError("ERR_LEARN_DRAFT_ALREADY_PROCESSED", status_code=400, params={"id": draft_id})
    pl = dict(existing.get("payload") or {})
    prev_body = pl.get("body")
    if isinstance(fields.get("payload"), dict):
        pl.update(fields["payload"])
    for k in ("body", "folder", "subject", "style", "style_id", "style_name", "links", "front", "back", "stem", "answer", "explanation", "options"):
        if k in fields and fields[k] is not None:
            pl[k] = fields[k]
    title = str(fields.get("title") if fields.get("title") is not None else pl.get("title") or existing["title"])[:120]
    if existing["kind"] == "note":
        pl["title"] = title
        if pl.get("body") != prev_body:
            pl["raw_source_body"] = pl.get("body") or ""
            pl["body_edited_by_user"] = True
    updated = draft_store.update_draft_row(draft_id, title=title, payload=pl)
    if existing["kind"] == "note" and updated.get("session_id"):
        from ..harness import session_end
        session_end._record_session_draft_ref(
            updated["session_id"],
            draft_id,
            title=title,
            style_name=str(pl.get("style_name") or ""),
            status="pending",
            source=str(pl.get("source") or "summary"),
            message_id=str(pl.get("source_message_id") or ""),
        )
    return {"ok": True, **updated}


class DraftRestyleIn(BaseModel):
    style: str = "deep_logic"


@router.post("/drafts/{draft_id}/restyle")
async def restyle_study_draft(draft_id: str, body: DraftRestyleIn):
    from ..harness import session_end
    try:
        return await session_end.restyle_note_draft(draft_id, body.style)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


class DraftBatchActionIn(BaseModel):
    ids: list[str] | None = None
    kind: str | None = None


async def _commit_one_draft(draft: dict[str, Any]) -> dict[str, Any]:
    pl = dict(draft.get("payload") or {})
    kind = draft["kind"]
    if kind == "note":
        from ..harness import session_end
        committed = await session_end.accept_draft(draft["id"], {})
        return {"id": draft["id"], "kind": "note", "committed": committed}
    if kind == "card":
        front = str(pl.get("front") or draft["title"] or "").strip()
        back = str(pl.get("back") or "").strip()
        ref = str(pl.get("ref_id") or draft.get("source_ref") or f"draft:{draft['id']}")
        committed = fsrs.new_card(str(pl.get("kind") or "concept"), ref, front, back or "（待你补充回答）")
        draft_store.update_draft_row(
            draft["id"],
            payload={**pl, "result": {"card_id": committed["id"], "ref_id": ref}},
            status="committed",
        )
        return {"id": draft["id"], "kind": "card", "committed": committed}
    if kind == "graph_patch":
        from ..graph import curator
        ops = pl.get("ops") if isinstance(pl.get("ops"), list) else []
        committed = curator.apply_graph_patch_ops(ops)
        draft_store.update_draft_row(
            draft["id"],
            payload={**pl, "result": committed},
            status="committed",
        )
        return {"id": draft["id"], "kind": "graph_patch", "committed": committed}

    set_id = pl.get("set_id")
    if set_id and not exercises.get_set(str(set_id)):
        set_id = None
    if not set_id:
        target_name = str(pl.get("target_set_name") or "").strip()
        target_src = str(pl.get("target_set_source") or "ai_draft").strip()
        if target_name:
            set_id = exercises._find_or_create_set(target_name, target_src, "经草稿箱审阅确认入库")["id"]
        else:
            sets = exercises.list_sets()
            set_id = sets[0]["id"] if sets else exercises.create_set("AI 确认入库题集", "ai_draft", "经草稿箱审阅确认入库")["id"]
    src_val = str(pl.get("source") or draft.get("source_ref") or "ai_draft")
    committed = exercises.add_question(
        set_id=set_id,
        stem=str(pl.get("stem") or draft["title"] or "").strip(),
        qtype=str(pl.get("qtype") or "short"),
        options=pl.get("options"),
        answer=str(pl.get("answer") or ""),
        explanation=str(pl.get("explanation") or ""),
        concepts=pl.get("concepts") or ([pl["concept"]] if pl.get("concept") else None),
        difficulty=float(pl.get("difficulty", 0.5) if pl.get("difficulty") is not None else 0.5),
        source=src_val,
        source_url=str(pl.get("source_url") or ""),
        verified=int(pl.get("verified") or 0),
    )
    draft_store.update_draft_row(
        draft["id"],
        payload={**pl, "result": {"question_id": committed["id"], "set_id": committed["set_id"]}},
        status="committed",
    )
    return {"id": draft["id"], "kind": "question", "committed": committed}


@router.post("/drafts/{draft_id}/commit")
async def commit_study_draft(draft_id: str, body: dict[str, Any] | None = None):
    draft = draft_store.get_draft(draft_id)
    if not draft or draft["status"] != "pending":
        raise AppError("ERR_LEARN_DRAFT_PENDING_NOT_FOUND", status_code=404, params={"id": draft_id})
    if body:
        update_study_draft(draft_id, body)
        draft = draft_store.get_draft(draft_id)
    return await _commit_one_draft(draft)  # type: ignore[arg-type]


@router.post("/drafts/commit-all")
async def commit_all_study_drafts(body: DraftBatchActionIn | None = None):
    kind_filter = body.kind if body and body.kind and body.kind != "all" else None
    pending = draft_store.list_drafts("pending", kind=kind_filter, limit=500)
    if body and body.ids is not None:
        wanted = set(body.ids)
        pending = [d for d in pending if d["id"] in wanted]
    pending.reverse()  # 按创建先后顺序提交
    res = [await _commit_one_draft(d) for d in pending]
    return {"ok": True, "committed_count": len(res), "items": res}


@router.post("/drafts/discard-batch")
def discard_batch_study_drafts(body: DraftBatchActionIn):
    kind_filter = body.kind if body.kind and body.kind != "all" else None
    pending = draft_store.list_drafts("pending", kind=kind_filter, limit=500)
    if body.ids is not None:
        wanted = set(body.ids)
        targets = [d for d in pending if d["id"] in wanted]
    else:
        targets = pending
    discarded_ids = [d["id"] for d in targets if draft_store.discard_draft(d["id"])]
    return {"ok": True, "discarded_count": len(discarded_ids), "ids": discarded_ids}


@router.delete("/drafts/{draft_id}")
def delete_study_draft(draft_id: str):
    draft_store.discard_draft(draft_id)
    return {"ok": True}
