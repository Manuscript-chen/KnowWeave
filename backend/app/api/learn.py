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
from ..learn import NotFound, analytics, daily_plan, drafts as draft_store, exercises, fsrs, learner, paths, planner, profile_summary

log = logging.getLogger("kw.api.learn")
router = APIRouter(prefix="/api/learn", tags=["learn"])


def _nf(e: NotFound):
    reraise_app_error(e, status_code=404, default_code="ERR_NOT_FOUND")


# ---------------------------------------------------------------- 画像 / 指令 / 老虎机 / 信号
@router.get("/profile")
def get_profile():
    return learner.get_profile()


@router.get("/profile-summary")
async def get_profile_summary(refresh: bool = False, lang: str = "zh-CN"):
    return await profile_summary.get_profile_summary(refresh=refresh, lang=lang)


class ProfileSummaryUpdateIn(BaseModel):
    instruction: str = ""
    lang: str = "zh-CN"


@router.post("/profile-summary/update")
async def post_profile_summary_update(body: ProfileSummaryUpdateIn):
    try:
        return await profile_summary.update_profile_summary(body.instruction, lang=body.lang)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


class ProfileSummaryMarkdownIn(BaseModel):
    markdown: str = ""
    reset: bool = False
    lang: str = "zh-CN"


@router.put("/profile-summary/markdown")
async def put_profile_summary_markdown(body: ProfileSummaryMarkdownIn):
    try:
        return await profile_summary.save_profile_markdown(
            body.markdown,
            reset=body.reset,
            lang=body.lang,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.put("/profile")
async def put_profile(changes: dict[str, Any]):
    # 先弹出控制开关字段，避免传入 learner.update_profile() 触发未知字段 HTTP 400
    payload = dict(changes or {})
    seed_starter = bool(payload.pop("seed_starter", True))
    # 修改画像或讲解规则前先自动保存快照，支持一键回滚
    try:
        cur_prof = learner.get_profile()
        learner.save_profile_snapshot("修改前自动快照")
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
            learner.save_profile_snapshot("习惯去重整理前快照")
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
        learner.save_profile_snapshot(f"校准前快照 ({body.feedback_kind})")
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
def cards_due(kind: str | None = None, limit: int = 50, include_wrong: bool = False):
    return fsrs.list_today_due_cards(
        exclude_active_wrong=not include_wrong,
        kind=kind,
        limit=limit,
    )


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


_CARD_REF_PREFIX_RE = re.compile(r"^(?:draft|session|media|note|card|concept)\s*:\s*", re.I)


def _resolve_card_concept_ids(card: dict[str, Any]) -> list[str]:
    """将 FSRS 复习卡反查为关联概念 ID 列表（兼容 concept UUID、.md 笔记路径与 card/front 标题匹配）。"""
    from ..graph import graph as g

    ref_id = str(card.get("ref_id") or "").strip()
    kind = str(card.get("kind") or "").strip().lower()
    front = str(card.get("front") or "").strip()
    found: list[str] = []
    seen: set[str] = set()

    def _add(cid: str | None) -> None:
        s = str(cid or "").strip()
        if s and s not in seen:
            seen.add(s)
            found.append(s)

    # 1) 直接命中 concepts.id
    if ref_id:
        direct = g.get_concept(ref_id)
        if direct:
            _add(direct["id"])
            return found

    # 2) ref_id 为 Markdown 笔记路径（经 concept_notes、concepts.note_path 与笔记 tags 反查）
    if ref_id and (".md" in ref_id.lower() or "/" in ref_id or "\\" in ref_id):
        norm_p = ref_id.replace("\\", "/").lstrip("/")
        for row in db.q(
            "SELECT DISTINCT concept_id FROM concept_notes WHERE lower(note_path)=lower(?)",
            (norm_p,),
        ):
            _add(row.get("concept_id"))
        for row in db.q(
            "SELECT id FROM concepts WHERE lower(note_path)=lower(?)",
            (norm_p,),
        ):
            _add(row.get("id"))
        if not found:
            nrow = db.q1("SELECT tags, title FROM notes WHERE lower(path)=lower(?)", (norm_p,))
            if nrow:
                for tg in (config.loads(nrow.get("tags"), []) or []):
                    t_clean = str(tg or "").strip().lstrip("#")
                    if t_clean:
                        hc = g.find_concept(t_clean)
                        if hc:
                            _add(hc["id"])
                if not found and nrow.get("title"):
                    hc = g.find_concept(str(nrow["title"]))
                    if hc:
                        _add(hc["id"])
        if found:
            return found[:6]

    # 3) 对 concept/card/note 类卡片，清洗 ref_id 前缀与 front 正文匹配最多 2 个核心概念
    if kind in ("concept", "card", "note"):
        cleaned_ref = _CARD_REF_PREFIX_RE.sub("", ref_id).strip() if ref_id else ""
        if cleaned_ref and not (".md" in cleaned_ref.lower() or "/" in cleaned_ref):
            hc = g.find_concept(cleaned_ref)
            if hc:
                _add(hc["id"])
                return found
        if front:
            hc_front = g.find_concept(front)
            if hc_front:
                _add(hc_front["id"])
                return found
            front_low = front.casefold()
            front_compact = re.sub(r"[\s_\-·/()（）\[\]【】?？:：，,。.]+", "", front_low)
            candidates: list[tuple[int, str]] = []
            for crow in db.q("SELECT id, name FROM concepts WHERE COALESCE(kind, 'concept') != 'idea'"):
                cname = str(crow.get("name") or "").strip()
                if len(cname) < 2:
                    continue
                c_low = cname.casefold()
                c_compact = re.sub(r"[\s_\-·/()（）\[\]【】]+", "", c_low)
                if (len(c_low) >= 2 and c_low in front_low) or (len(c_compact) >= 2 and c_compact in front_compact):
                    candidates.append((len(c_compact), str(crow["id"])))
            candidates.sort(key=lambda x: x[0], reverse=True)
            for _ln, cid in candidates[:2]:
                _add(cid)

    return found[:6]


@router.post("/cards/{card_id}/review")
def card_review(card_id: str, body: ReviewIn):
    try:
        card = fsrs.review(card_id, body.rating)
    except NotFound as e:
        raise _nf(e) from None
    # FSRS 复习结果全路径反查关联概念并回写掌握度信号，统一闪卡复习与知识网掌握口径
    linked_cids: list[str] = []
    try:
        from ..graph import graph as g

        linked_cids = _resolve_card_concept_ids(card)
        rating_int = int(body.rating)
        sig = "recall_good" if rating_int >= 3 else "recall_bad"
        ev_type = "card_recalled" if rating_int >= 3 else "deferred"
        ev_payload = {
            "card_id": card_id,
            "rating": rating_int,
            "reps": int(card.get("reps") or 0),
            "source": "flashcard_recall",
        }
        for cid in linked_cids:
            g.record_concept_event(cid, ev_type, ev_payload)
            learner.record_signal(sig, concept_id=cid, emit_graph_event=False)
    except Exception:  # noqa: BLE001
        log.warning("Failed to record learner signal after FSRS review for card %s", card_id, exc_info=True)
    # 立即同步今日已复习计数、review 计划块状态与顶部计划进度
    try:
        updated_plan = daily_plan.sync_plan_after_card_review()
        card = {
            **card,
            "linked_concept_ids": linked_cids,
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



_recent_memory_bottlenecks_text = paths._recent_memory_bottlenecks_text


@router.post("/ai-arrange")
async def post_ai_arrange(body: AIArrangeIn):
    """今日推荐中一键让 AI 智能生成到期记忆卡、梳理补短板路径、重排多任务计划或生成周度学习建议。"""
    return await paths.ai_arrange(kind=body.kind, focus=body.focus)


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
    reasoning: str = ""


@router.post("/grade")
async def grade(body: GradeIn):
    try:
        return await exercises.grade(body.question_id, body.answer, body.session_id, reasoning=body.reasoning)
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




# ---------------------------------------------------------------- 计划 / 学习路径 / 推荐 / 周报
@router.get("/plan")
def plan(date: str | None = None, regenerate: bool = False):
    return daily_plan.daily_plan(date, regenerate)


class CompleteIn(BaseModel):
    date: str | None = None
    index: int
    done: bool = True


@router.post("/plan/complete")
def plan_complete(body: CompleteIn):
    try:
        return daily_plan.complete_block(body.date, body.index, body.done)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


class PlanPinIn(BaseModel):
    pinned: bool = True
    date: str | None = None


@router.post("/plan/pin")
def plan_pin(body: PlanPinIn):
    """锁定/解锁今日主线：锁定后对话中切到其他领域不再自动改写今日计划。"""
    try:
        updated = daily_plan.enforce_manual_uncheck_guard(daily_plan.set_mainline_pin(body.pinned, date=body.date))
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
        res = daily_plan.adjust_plan(
            body.action,
            target=body.target,
            minutes=body.minutes,
            reason=body.reason,
            date=body.date,
            session_id=body.session_id,
        )
        if isinstance(res, dict) and isinstance(res.get("plan"), dict):
            daily_plan.enforce_manual_uncheck_guard(res["plan"])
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
        plan_obj = daily_plan.enforce_manual_uncheck_guard(
            daily_plan.insert_prereq_block(body.concept, anchor_name=body.anchor_name, date=body.date, auto=False)
        )
        return {"ok": True, "plan": plan_obj}
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/prereq-diagnostics")
def get_prereq_diagnostics(anchor: str | None = None, max_hops: int = 2):
    return paths.prereq_diagnostics(anchor_ref=anchor, max_hops=max_hops)


@router.get("/learning-paths")
def get_learning_paths(limit: int = 16):
    """返回所有活跃学习路径（含进度、主线顺序、最近会话入口与当前焦点的完整拓扑链）。"""
    return paths.list_learning_path_tracks(limit=limit)


@router.get("/learning-paths/{concept_id}")
def get_learning_path_by_concept(concept_id: str, include: str = ""):
    extra_ids = [x.strip() for x in (include or "").split(",") if x.strip()]
    detail = paths.build_learning_path_detail(concept_id, include_ids=extra_ids or None)
    if detail is None:
        raise AppError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": concept_id})
    return detail


@router.delete("/learning-paths/{concept_id}")
def delete_learning_path_by_concept(concept_id: str, include: str = ""):
    extra_ids = [x.strip() for x in (include or "").split(",") if x.strip()]
    return paths.dismiss_learning_path(concept_id, include_ids=extra_ids or None)


class CustomizePathIn(BaseModel):
    concept_id: str | None = None
    session_id: str | None = None
    topic: str = ""
    goal_note: str = ""
    mode: str = "auto"
    replace_coarse: bool = True
    preview_only: bool = False
    approved_steps: list[dict[str, Any]] | None = None


@router.post("/learning-paths/customize")
async def customize_learning_path(body: CustomizePathIn):
    return await paths.customize_learning_path(
        concept_id=body.concept_id,
        session_id=body.session_id,
        topic=body.topic,
        goal_note=body.goal_note,
        mode=body.mode,
        replace_coarse=body.replace_coarse,
        preview_only=body.preview_only,
        approved_steps=body.approved_steps,
    )


@router.get("/cross-insights")
def get_cross_insights(limit: int = 4):
    return analytics.cross_insights(limit=max(1, min(12, int(limit))))


@router.get("/extensions")
def get_vertical_extensions(limit: int = 6):
    return analytics.vertical_extensions(limit=max(1, min(12, int(limit))))


@router.get("/calendar")
def get_calendar_month(month: str | None = None):
    try:
        return analytics.calendar_month(month)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/day/{date_str}")
def get_day_ledger(date_str: str):
    try:
        return analytics.day_ledger(date_str)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/recommendations")
def recommendations():
    return analytics.recommendations()


@router.get("/report")
def report():
    return analytics.weekly_report()


# ---------------------------------------------------------------- 目标
class GoalIn(BaseModel):
    title: str
    target_date: str | None = None
    daily_minutes: int | None = None
    concepts: list[str] | str | None = None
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
    return await paths.goals_preview_plan(
        title=body.title,
        target_date=body.target_date,
        daily_minutes=body.daily_minutes,
        background=body.background,
        stage=body.stage,
        grade=body.grade,
        major=body.major,
        approved_concepts=body.approved_concepts,
        draft_cards=body.draft_cards,
    )


@router.post("/goals/ai-plan")
async def goals_ai_plan(body: AIGoalPlanIn):
    return await paths.goals_ai_plan(
        title=body.title,
        target_date=body.target_date,
        daily_minutes=body.daily_minutes,
        background=body.background,
        stage=body.stage,
        grade=body.grade,
        major=body.major,
        approved_concepts=body.approved_concepts,
        draft_cards=body.draft_cards,
    )


@router.get("/goals")
def goals_list(active_only: bool = False, include_archived: bool = False):
    return daily_plan.list_goals(active_only=active_only and not include_archived)


@router.post("/goals")
async def goals_create(body: GoalIn):
    return await paths.create_goal_with_starter(
        title=body.title,
        target_date=body.target_date,
        daily_minutes=body.daily_minutes,
        concepts=body.concepts,
        background=body.background,
    )


@router.put("/goals/{goal_id}")
def goals_update(goal_id: str, fields: dict[str, Any]):
    try:
        return daily_plan.update_goal(goal_id, fields)
    except NotFound as e:
        raise _nf(e) from None


@router.delete("/goals/{goal_id}")
def goals_delete(goal_id: str):
    try:
        daily_plan.delete_goal(goal_id)
    except NotFound as e:
        raise _nf(e) from None
    return {"ok": True}


# ---------------------------------------------------------------- 停车场
class ParkingIn(BaseModel):
    name: str
    reason: str = ""
    session_id: str | None = None


@router.get("/parking")
def parking_list(status: str | None = "open"):
    st = str(status if status is not None else "open").strip().lower()
    if st == "all":
        done_flag: bool | None = None
    elif st in ("done", "closed", "completed", "1", "true"):
        done_flag = True
    elif st in ("open", "pending", "todo", "0", "false", ""):
        done_flag = False
    else:
        raise AppError("ERR_INVALID_REQUEST", status_code=400, params={"status": st})
    return daily_plan.list_parking(done=done_flag)


@router.post("/parking")
def parking_add(body: ParkingIn):
    return daily_plan.add_parking(body.name, body.reason, body.session_id)


@router.put("/parking/{parking_id}/done")
def parking_done(parking_id: str):
    try:
        return daily_plan.done_parking(parking_id)
    except NotFound as e:
        raise _nf(e) from None


# ---------------------------------------------------------------- 统一「今日」队列 + 冲刺参数
class SprintConfigIn(BaseModel):
    exam_date: str | None = None
    daily_minutes: config.StrictIntField | None = None
    buffer_days: config.StrictIntField | None = None
    rollover_hour: config.StrictIntField | None = None


@router.get("/sprint-config")
def get_sprint_config():
    return daily_plan.get_sprint_config()


@router.put("/sprint-config")
def put_sprint_config(body: SprintConfigIn):
    try:
        return daily_plan.update_sprint_config(body.model_dump(exclude_unset=True))
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()) from None


@router.get("/today-queue")
def get_today_queue(limit: int = 40):
    return daily_plan.get_today_queue(limit=limit)


# ---------------------------------------------------------------- 学习画像快照回滚 + 统一草稿箱
def _ensure_p1_tables() -> None:
    """Deprecated compatibility no-op: study_drafts and profile_snapshots are managed in app.db.MIGRATIONS."""
    db.conn()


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
        draft_store.create_draft(it.kind, it.title, it.payload, source_type=it.source_type, source_ref=it.source_ref)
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
    updated = draft_store.update_draft(draft_id, fields)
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


@router.post("/drafts/{draft_id}/commit")
async def commit_study_draft(draft_id: str, body: dict[str, Any] | None = None):
    return await draft_store.commit_draft(draft_id, body)


@router.post("/drafts/commit-all")
async def commit_all_study_drafts(body: DraftBatchActionIn | None = None):
    return await draft_store.commit_batch(
        ids=body.ids if body else None,
        kind=body.kind if body else None,
    )


@router.post("/drafts/discard-batch")
def discard_batch_study_drafts(body: DraftBatchActionIn):
    return draft_store.discard_batch(ids=body.ids, kind=body.kind)


@router.delete("/drafts/{draft_id}")
def delete_study_draft(draft_id: str):
    draft_store.discard_draft(draft_id)
    return {"ok": True}
