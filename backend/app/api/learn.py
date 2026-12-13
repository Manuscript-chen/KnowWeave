"""学习引擎 API：画像 / 教学指令 / 老虎机 / FSRS 卡片 / 题库 / 判分 / 错题本 / 计划 / 推荐 / 周报 / 目标 / 停车场。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import logging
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
        assembled = assembler.build_scenario_prompt(
            "daily_review_cards",
            task_payload=(
                f"请围绕以下薄弱概念与错因生成 3 张简明实用的复习问答记忆卡：\n{concept_briefs}\n"
                f"近期错因参考：{wrong_brief}\n"
                "文字自然平实，不使用彩色 Emoji，不堆砌多余符号，公式用 $...$。\n"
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
        summary_slot = (
            "已有概念与真实掌握度：\n" + ("\n".join(mastery_lines) if mastery_lines else "暂无")
            + "\n未毕业错题概况：\n" + ("\n".join(wrong_lines) if wrong_lines else "暂无")
        )
        assembled = assembler.build_scenario_prompt(
            "daily_gaps",
            task_payload=(
                f"学习者正在推进：{goal_titles}。\n"
                "请结合上述已有概念的真实掌握度与错题情况（跳过掌握度 ≥75% 的已稳基础），找出最值得优先补齐或串联的 4 个前后衔接知识点，打通短板路径。\n"
                "文字自然好懂，不用 Emoji，不堆砌标点。\n"
                '严格输出 JSON：{"subject": "方向简称", "steps": [{"name": "知识点名(2-10字)", "summary": "为何要先学它以及核心直觉(20-45字)"}], "advice": "一句温和清晰的学习顺序建议"}'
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
        for idx, st in enumerate(steps[:5]):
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
            "请草拟 5 个循序渐进的学习阶段节点（跳过已高掌握的基础），以及 2 张首轮复习卡草稿，不要使用 Emoji 或特殊装饰符号。\n"
            '严格输出 JSON：{"subject": "学科(2-6字)", "concepts": [{"name": "节点名", "summary": "一句话说明"}], "cards": [{"front": "问题", "back": "答案"}]}'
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
        short_base = (major or title)[:16]
        parsed = {
            "subject": short_base,
            "concepts": [
                {"name": f"{short_base}基础导论", "summary": f"建立{title}的基础定义与直观认知"},
                {"name": f"{short_base}核心机制", "summary": f"理解{title}的关键规律与推导逻辑"},
                {"name": f"{short_base}典型方法", "summary": f"掌握{title}常见题型与解题步骤"},
                {"name": f"{short_base}综合实战", "summary": f"结合综合案例完成{title}巩固应用"},
            ],
            "cards": [{"front": f"学习{title}最先要厘清的核心概念是什么？", "back": ""}],
        }
    return {
        "title": title,
        "subject": str(parsed.get("subject") or major or title)[:16],
        "concepts": [
            {"name": str(c.get("name") or "").strip()[:32], "summary": str(c.get("summary") or "").strip()[:160]}
            for c in (parsed.get("concepts") or [])
            if isinstance(c, dict) and str(c.get("name") or "").strip()
        ][:8],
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
                "请严格匹配该学生的学段、年级与专业水平（跳过已高掌握的基础），将该目标拆解为 5 个由浅入深、具有前后依赖关系的核心知识点，并附上 3 张适合首轮复习的记忆卡。\n"
                "文字要求：表述简洁自然，严禁使用任何 Emoji 表情符号，不要使用方头括号、直角引号或弯引号等特殊标点。\n"
                "严格输出 JSON 对象，格式如下：\n"
                '{"subject": "学科简称(2-5字)", '
                '"concepts": [{"name": "概念名称(2-10字)", "summary": "一句话核心直觉说明(20-50字)"}], '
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
        short_base = (major or title)[:16]
        parsed = {
            "subject": short_base,
            "concepts": [
                {"name": f"{short_base}基础导论", "summary": f"结合{student_desc}认知水平建立{title}的基础概念框架。"},
                {"name": f"{short_base}核心原理", "summary": f"理解{title}的关键规律与基本推导逻辑。"},
                {"name": f"{short_base}典型方法", "summary": f"掌握解决{title}常见问题的标准思路与步骤。"},
                {"name": f"{short_base}综合实战", "summary": f"结合典型例题与实际场景完成{title}的巩固应用。"},
            ],
            "cards": [
                {"front": f"学习{title}最先需要掌握的核心基础是什么？", "back": "厘清基本定义、适用条件以及与前置知识的联系。"},
            ],
        }

    subj = str(parsed.get("subject") or "核心主线").strip()[:16] or "核心主线"
    raw_concepts = [c for c in (parsed.get("concepts") or []) if isinstance(c, dict) and str(c.get("name") or "").strip()][:8]
    created_concepts: list[dict] = []
    for idx, item in enumerate(raw_concepts):
        cname = str(item["name"]).strip()[:32]
        csum = str(item.get("summary") or "").strip()[:160]
        st = "learning" if idx == 0 else "new"
        c_row = await g.upsert_concept(cname, subj, csum, status=st)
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

    # 3. 薄弱图谱节点（先修依赖边 prereq 优先：先修节点薄弱时排在下游节点之前！）
    concepts = g.list_concepts()
    links = g.list_links()
    weak_ids = {c["id"] for c in concepts if float(c.get("mastery") or 0) < 0.72}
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
        if mastery_val >= 0.72 and status == "mastered":
            continue
        if in_buffer and status == "new":
            continue
        node_count += 1
        dependents = prereq_children.get(c["id"], 0)
        pct = int(round(mastery_val * 100))
        prio = 80 + min(15, dependents * 6) - int(pct * 0.25)
        items.append({
            "id": f"node:{c['id']}",
            "kind": "node",
            "ref_id": c["id"],
            "title": c["name"],
            "subtitle": (f"先修前置优先（影响 {dependents} 个下游节点）· " if dependents else "") + f"掌握度 {pct}% · {c.get('subject') or '综合'}",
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
