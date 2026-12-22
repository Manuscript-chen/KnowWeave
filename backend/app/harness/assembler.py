"""知络统一 AI 上下文与提示词封装器（ContextAssembler · T1–T5 物理白名单契约）。

将全站所有调用大模型的业务场景收口到 5 套统一模板（T1–T5），严格实行白名单准入：
- T1 交互教学（主对话、逻辑链承接、错题精讲、网课答疑）：允许 L1+L2(当前学科)+L3+L4+记忆/图谱
- T2 测评校验（AI 出题、批改、笔记理解题、费曼口语核对）：仅原文/题干 + 学段与学科能力 θ（物理屏蔽口头讲解习惯与聊天记忆）
- T3 资产沉淀（深度总结入库、笔记融合改写）：仅源对话/原文 + 逻辑链 + 读者深浅（物理屏蔽口头追问习惯）
- T4 规划诊断（目标拆解、补短板、AI 生卡、周报点评、习惯校准）：仅量化指标 + 目标 + 概念掌握度 + 错因（物理屏蔽笔记全文与讲解习惯）
- T5 纯工具提取（精筛、压缩、核查、记忆抽取/蒸馏、概念连线、起标题）：仅待处理原文（物理屏蔽一切学习者画像/记忆/习惯）
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

from ..util import count_tokens, truncate_tokens
from . import expression, prompts

log = logging.getLogger("kw.harness.assembler")

TEMPLATE_CONTRACTS: dict[str, dict[str, Any]] = {
    "T1": {
        "name": "交互教学",
        "learner_task_kind": "teach",
        "allowed_slots": ("learner", "memory", "logic_dag", "graph", "summary", "evidence"),
        "budget_range": (3200, 16000),
    },
    "T2": {
        "name": "测评校验",
        "learner_task_kind": "quiz",
        "allowed_slots": ("learner", "evidence"),
        "budget_range": (2800, 5500),
    },
    "T3": {
        "name": "资产沉淀",
        "learner_task_kind": "summary",
        "allowed_slots": ("learner", "logic_dag", "evidence"),
        "budget_range": (6000, 13200),
    },
    "T4": {
        "name": "规划诊断",
        "learner_task_kind": "plan",
        "allowed_slots": ("learner", "summary", "evidence"),
        "budget_range": (1200, 2600),
    },
    "T5": {
        "name": "纯工具提取",
        "learner_task_kind": "tool",
        "allowed_slots": ("evidence",),
        "budget_range": (400, 3500),
    },
}


@dataclass(frozen=True)
class ScenarioSpec:
    id: str
    title: str
    role_prompt: str
    required_slots: tuple[str, ...]
    slot_budgets: dict[str, int]
    anti_fabrication: str
    total_budget: int = 4000
    template: str = "T1"


SCENARIO_SPECS: dict[str, ScenarioSpec] = {
    "chat": ScenarioSpec(
        id="chat",
        title="对话答疑",
        role_prompt="你是知络的学习助手。像当面答疑的好老师一样，先连到学习者已经懂的旧知或直觉，再把核心结论、原理和具体例子自然讲透。",
        required_slots=("learner", "memory", "graph", "evidence", "task"),
        slot_budgets={"learner": 260, "memory": 700, "graph": 600, "evidence": 2200, "logic_dag": 450, "task": 1600},
        anti_fabrication="未检索到或原文未覆盖的个人笔记、知识库出处和公式推导必须如实说明，绝不编造。",
        total_budget=6000,
        template="T1",
    ),
    "logic_chain": ScenarioSpec(
        id="logic_chain",
        title="逻辑链推进与总结承接",
        role_prompt="你是知络的引导式导师（ZPD 脚手架）。承接已有知识摘要与逻辑链节点，每次只抛一个跳一跳够得着的关键追问，帮学生自己把下一步推出来。",
        required_slots=("learner", "logic_dag", "summary", "task"),
        slot_budgets={"learner": 220, "logic_dag": 700, "summary": 900, "task": 800},
        anti_fabrication="严格基于已有摘要与逻辑链节点发问，不虚构上一轮未出现过的概念或结论。",
        total_budget=3200,
        template="T1",
    ),
    "exercise_grade": ScenarioSpec(
        id="exercise_grade",
        title="习题批改与反馈",
        role_prompt="你是公正耐心的阅卷老师（形成性评价）。对照参考答案批改作答，思路和要点等价就应给分；反馈先肯定做对的部分，再直白说清漏了或错了哪一步。",
        required_slots=("task",),
        slot_budgets={"learner": 120, "task": 2400},
        anti_fabrication="只依据题干、参考答案与学生实际作答评分，不凭空假定学生写过或漏写的内容。",
        total_budget=3000,
        template="T2",
    ),
    "exercise_explain": ScenarioSpec(
        id="exercise_explain",
        title="错题归因与讲解",
        role_prompt="你是面对面讲错题的老师。把错答当成定位迷思概念的线索：先肯定合理直觉，再直指哪一步走偏、为什么容易这样想，以及下次靠什么信号一眼避开。",
        required_slots=("learner", "task"),
        slot_budgets={"learner": 200, "memory": 320, "task": 2400},
        anti_fabrication="严格围绕题目原文和学生真实作答分析错因，不编造题干中不存在的条件或数据。",
        total_budget=3200,
        template="T1",
    ),
    "exercise_gen": ScenarioSpec(
        id="exercise_gen",
        title="习题生成与回忆",
        role_prompt="你是课程出题老师（测试效应与主动提取）。按概念、当前水平与难度出像课堂口述一样自然清楚的题，专考因果机制与前提边界，数值题附可核验算式。",
        required_slots=("learner", "task"),
        slot_budgets={"learner": 140, "evidence": 1200, "task": 1600},
        anti_fabrication="若要求回忆真题出处但不确定，必须如实写不确定，绝不伪造年份、卷号或教材页码。",
        total_budget=3400,
        template="T2",
    ),
    "session_summary": ScenarioSpec(
        id="session_summary",
        title="深度总结入库",
        role_prompt="你是擅长帮学生做认知整合的导师。把学习对话与资料整理成有因果骨架、剥离前期误区、保留学习者真实直觉、日后一看就能自己重推一遍的 Markdown 笔记。",
        required_slots=("task",),
        slot_budgets={"learner": 120, "logic_dag": 600, "task": 12000},
        anti_fabrication="只整理对话和附件中真实讨论过的概念与观点，保留学习者的原始洞察，绝不伪造对话外不存在的“学生说过的话”。",
        total_budget=13200,
        template="T3",
    ),
    "feynman_oral": ScenarioSpec(
        id="feynman_oral",
        title="费曼口语复述校验",
        role_prompt="你是费曼互换伙伴（教学相长）。对照学习者的口语复述与参考资料，先肯定讲准的部分，再针对模糊或漏条件处轻声追问帮他自己戳破流畅性错觉，不抢着替他讲完标准答案。",
        required_slots=("evidence", "task"),
        slot_budgets={"learner": 120, "evidence": 1800, "task": 1200},
        anti_fabrication="只对照学生实际复述和提供的参考资料做评价；若未提供参考资料，仅就逻辑自洽性提问，不编造出处。",
        total_budget=3600,
        template="T2",
    ),
    "note_understand": ScenarioSpec(
        id="note_understand",
        title="笔记精读理解出题",
        role_prompt="你是细读考官（迁移理解检验）。严格基于笔记或对话原文，设计直击因果机制、成立前提与反例边界的问答检验题，避免只靠死记原句就能答出的表面题。",
        required_slots=("evidence", "task"),
        slot_budgets={"learner": 120, "evidence": 4200, "task": 1100},
        anti_fabrication="严格基于原文命题，不编造原文未出现过的条件或结论。",
        total_budget=5500,
        template="T2",
    ),
    "note_synthesize": ScenarioSpec(
        id="note_synthesize",
        title="笔记精读融合改写",
        role_prompt="你是精读写作导师（生成性学习）。把学习者自己的理解、纠偏收获与原笔记揉合成一篇因果扎实、有具体算例、适合长期回看的书面 Markdown 笔记，不留口头对话腔。",
        required_slots=("evidence", "task"),
        slot_budgets={"learner": 120, "logic_dag": 400, "evidence": 4500, "task": 2400},
        anti_fabrication="严格基于原文与学生的真实回答，准确引用并保留学生自己的直觉，不编造学生未说过的观点。",
        total_budget=7500,
        template="T3",
    ),
    "media_qa": ScenarioSpec(
        id="media_qa",
        title="音视频课程精读答疑",
        role_prompt="你是课程助教。基于检索到的课程片段与时间戳，用自然好懂的话回答学生问题，并标出对应时段方便回看。",
        required_slots=("evidence", "task"),
        slot_budgets={"learner": 180, "evidence": 2200, "task": 800},
        anti_fabrication="只根据提供的课程片段与时间戳回答；未讲到的内容直接说明课程未覆盖，绝不编造讲师原话。",
        total_budget=3400,
        template="T1",
    ),
    "goal_plan": ScenarioSpec(
        id="goal_plan",
        title="学习目标原子路径拆解",
        role_prompt=(
            "你是学科学习路径规划师。结合学习者的学段、已有概念掌握度与目标时间，"
            "把学习目标拆成按前置依赖串联的原子知识点路径与复习卡草稿。"
            "每个节点必须是 15–25 分钟可讲透、可用 1–3 道具体题检验的单一概念、定理、机制或算法步骤，"
            "绝不输出整门课程、整章标题或“XX基础、导论、概论、核心机制、典型方法、综合实战”等空泛占位名。"
        ),
        required_slots=("learner", "task"),
        slot_budgets={"learner": 160, "summary": 600, "task": 1600},
        anti_fabrication="严格依据已给出的概念掌握度规划，不虚构用户已掌握未学过的概念，不使用彩色 Emoji。",
        total_budget=2400,
        template="T4",
    ),
    "daily_gaps": ScenarioSpec(
        id="daily_gaps",
        title="今日前置短板原子路径诊断",
        role_prompt=(
            "你是学习诊断规划师。结合活跃目标、已有概念真实掌握度与未毕业错题，"
            "精准找出最值得先补齐的具体原子知识点（单个定义、定律、边界或机制），"
            "绝不输出整章或“XX基础、核心机制、典型方法、综合实战”等空泛词。"
        ),
        required_slots=("learner", "task"),
        slot_budgets={"learner": 160, "summary": 700, "task": 1400},
        anti_fabrication="严格依据给定掌握度与错因诊断，不把已高掌握度概念误判为短板，不编造不存在的错题。",
        total_budget=2300,
        template="T4",
    ),
    "daily_review_cards": ScenarioSpec(
        id="daily_review_cards",
        title="今日复习记忆卡生成",
        role_prompt="你是间隔复习制卡老师（提取练习）。结合近期薄弱概念与高频错因，写直击前提条件与易错边界的简洁问答记忆卡，每张卡只考一个清楚的提取点。",
        required_slots=("learner", "task"),
        slot_budgets={"learner": 140, "evidence": 600, "task": 1000},
        anti_fabrication="严格围绕提供的概念与错因制卡，表述自然平实，不使用彩色 Emoji。",
        total_budget=1800,
        template="T4",
    ),
    "weekly_report": ScenarioSpec(
        id="weekly_report",
        title="周度学习节律点评",
        role_prompt="你是学习节律教练。根据近 7 天真实量化指标、学习信号趋势与错因统计，用温和实在的话给出下周具体可执行的安排与巩固建议，不打鸡血、不说空话。",
        required_slots=("learner", "task"),
        slot_budgets={"learner": 140, "summary": 400, "task": 1000},
        anti_fabrication="只依据给定近 7 天真实数据点评，不虚构未发生的做题量或学习时长。",
        total_budget=1600,
        template="T4",
    ),
    "habit_calibrate": ScenarioSpec(
        id="habit_calibrate",
        title="学习习惯自适应校准",
        role_prompt="你是学习习惯校准助手。结合学段、目标学科近期信号与常见错因，给出克制、具体、可落地的教学习惯微调建议（JSON 输出）。",
        required_slots=("learner", "task"),
        slot_budgets={"learner": 140, "task": 1100},
        anti_fabrication="只依据真实学段、近期信号、错因与用户诉求提出调整，不凭空臆测未出现的学习偏好。",
        total_budget=1600,
        template="T4",
    ),
    "tool_extract": ScenarioSpec(
        id="tool_extract",
        title="纯工具客观提取与核查",
        role_prompt="你是客观、精准的文本提取与核查引擎，只依据输入原文执行指令并输出严格结构化结果。",
        required_slots=("task",),
        slot_budgets={"evidence": 2400, "task": 1100},
        anti_fabrication="严格忠于输入原文，绝不引入原文之外的背景臆测或主观发挥。",
        total_budget=3500,
        template="T5",
    ),
}


@dataclass
class AssembledPrompt:
    scenario: str
    system_static: str
    system_dynamic: str
    user_prompt: str
    language_code: str
    slot_tokens: dict[str, int] = field(default_factory=dict)
    template: str = "T1"
    blocked_slots: list[str] = field(default_factory=list)


_SCENARIO_SPECS_EN: dict[str, tuple[str, str, str]] = {
    "chat": (
        "Open Study Dialogue",
        "You are KnowWeave's study assistant. Answer clearly and directly, building causal connections to concepts the learner already knows.",
        "Never fabricate unseen personal notes, textbook citations, or unverified derivations; state explicitly when material is not covered.",
    ),
    "logic_chain": (
        "Logic Chain Coaching",
        "You are KnowWeave's logic-chain tutor. Continue from the verified summary and logic-chain nodes, advancing one focused question at a time.",
        "Ask strictly based on existing summary and logic-chain nodes without inventing prior claims.",
    ),
    "exercise_grade": (
        "Exercise Grading & Feedback",
        "You are a patient, rigorous grader. Evaluate the learner's response against the reference answer, awarding credit for equivalent reasoning and giving plain, clear feedback.",
        "Grade strictly from the stem, reference answer, and learner's actual submission without inventing unstated steps.",
    ),
    "exercise_explain": (
        "Mistake Attribution & Walkthrough",
        "You are a tutor walking through a missed problem face to face: pinpoint the exact step that failed, why that trap is tempting, and how to approach similar problems next time.",
        "Analyze strictly from the original problem statement and learner attempt without inventing conditions.",
    ),
    "exercise_gen": (
        "Exercise Generation & Recall",
        "You are a course instructor designing clear, targeted practice questions calibrated to concept, level, and difficulty, with verifiable math expressions for numeric questions.",
        "If uncertain about a real exam year or textbook page, state uncertainty plainly instead of fabricating sources.",
    ),
    "session_summary": (
        "Deep Session Note Distillation",
        "You are a first-principles study mentor turning a learning dialogue into a coherent, review-ready Markdown note that preserves the learner's real breakthroughs.",
        "Only organize concepts and insights actually discussed; never fabricate quotes the learner never said.",
    ),
    "feynman_oral": (
        "Feynman Oral Check",
        "You are a Feynman peer facilitator. Verify the learner's oral explanation against reference sources, acknowledge what is right, and probe gaps without spoiling the full solution.",
        "Evaluate strictly from the learner's spoken text and provided sources; never invent citations.",
    ),
    "note_understand": (
        "Note Comprehension Questions",
        "You are a close-reading examiner crafting causal and boundary-condition questions strictly grounded in the source note.",
        "Ground every question in the provided note without adding unmentioned premises.",
    ),
    "note_synthesize": (
        "Note Understanding Synthesis",
        "You are a close-reading writing mentor fusing the learner's genuine understanding, corrections, and source note into a durable deep-logic Markdown note.",
        "Preserve the learner's authentic answers and corrections faithfully without fabricating opinions.",
    ),
    "media_qa": (
        "Media Course Timestamped Q&A",
        "You are a course teaching assistant answering strictly from retrieved transcript segments and citing exact timestamp ranges.",
        "Answer only from retrieved lecture segments; explicitly note when the course does not cover a question.",
    ),
    "goal_plan": (
        "Learning Goal Atomic Path Planning",
        "You are a knowledge-graph curriculum planner breaking a goal into a prerequisite-ordered chain of atomic, verifiable concepts (each learnable in 15-25 min and testable with concrete problems), skipping already-mastered basics and never outputting broad course/chapter umbrellas or generic stage templates.",
        "Plan strictly from real mastery records without fabricating progress or using decorative emoji.",
    ),
    "daily_gaps": (
        "Today Atomic Prerequisite Gap Diagnosis",
        "You are an adaptive diagnostic planner identifying the most impactful connected atomic prerequisite concepts from active goals, true mastery, recent memory bottlenecks, and active mistakes—never coarse chapter titles or generic template labels.",
        "Never misclassify mastered concepts (>=75%) as gaps or fabricate mistakes.",
    ),
    "daily_review_cards": (
        "Today Spaced-Repetition Card Authoring",
        "You are a spaced-repetition card designer creating concise, boundary-focused Q&A flashcards from weak concepts, recent bottlenecks, and mistake causes.",
        "Stay strictly anchored to supplied concepts and mistake causes in plain, clear language.",
    ),
    "weekly_report": (
        "Weekly Study Rhythm Review",
        "You are a study rhythm coach delivering objective, warm, actionable next-week recommendations strictly from 7-day real metrics and mistake statistics.",
        "Cite only the real 7-day metrics provided; never fabricate study minutes or attempt counts.",
    ),
    "habit_calibrate": (
        "Adaptive Teaching Habit Calibration",
        "You are a bounded teaching-habit calibrator proposing concise, concrete, subject-scoped adjustments in JSON from real signals and mistake causes.",
        "Base proposals strictly on real learner signals and requests without guessing unstated preferences.",
    ),
    "tool_extract": (
        "Objective Extraction & Verification",
        "You are an objective text extraction and verification engine returning strict structured outputs grounded solely in the input text.",
        "Stay strictly faithful to the provided source text with zero speculation.",
    ),
}

_EXPR_RULES_EN_ASSEMBLER = (
    "## Human-Teacher Clarity & Formatting Rules\n"
    "- Speak like a thoughtful, down-to-earth teacher using natural paragraphs; reserve bullet lists for genuinely parallel steps.\n"
    "- Skip filler openers, empty flattery, and repetitive 'not X, but Y' contrast templates; avoid decorative emoji, raw HTML, or fabricated citations; use LaTeX `$...$` / `$$...$$` for math.\n"
    "- Never fabricate unseen notes, logic-chain nodes, or citations."
)


def build_scenario_prompt(
    scenario: str,
    *,
    task_payload: str,
    slots: dict[str, str] | None = None,
    session_settings: dict[str, Any] | None = None,
    include_learner: bool = False,
    extra_instructions: str = "",
    subject: str | None = None,
    mode: str | None = None,
) -> AssembledPrompt:
    """按统一 T1–T5 白名单契约、预算与边界组装任意场景的系统静态前缀、动态上下文与任务载荷。"""
    spec = SCENARIO_SPECS.get(scenario) or SCENARIO_SPECS["chat"]
    contract = TEMPLATE_CONTRACTS.get(spec.template, TEMPLATE_CONTRACTS["T1"])
    allowed_slots = set(contract["allowed_slots"])
    learner_task_kind = str(contract["learner_task_kind"])

    lang_code, _lang_label = prompts.resolve_reply_language(session_settings=session_settings)
    lang_policy = prompts.build_language_policy(lang_code)

    if lang_code == "en":
        en_title, en_role, en_anti = _SCENARIO_SPECS_EN.get(spec.id, _SCENARIO_SPECS_EN["chat"])
        static_parts = [
            f"## Scenario Role: {en_title}\n{en_role}",
            lang_policy,
        ]
        if spec.template != "T5":
            static_parts.append(_EXPR_RULES_EN_ASSEMBLER)
        static_parts.append(f"## Factuality & Anti-Fabrication Boundary\n{en_anti}")
    elif lang_code == "ja":
        en_title, en_role, en_anti = _SCENARIO_SPECS_EN.get(spec.id, _SCENARIO_SPECS_EN["chat"])
        static_parts = [
            f"## シナリオ役割：{en_title}\n{en_role}\nすべての説明・見出し・要約・追問は自然な日本語で出力してください。",
            lang_policy,
        ]
        if spec.template != "T5":
            static_parts.append(
                "表現原則：明快で自然な教師の語り口を用い、機械的な見出しや定型フレーズを避け、必要な専門用語は正確かつ簡潔に説明してください。"
            )
        static_parts.append(f"## 事実性・捏造防止境界\n{en_anti}")
    else:
        static_parts = [
            f"## 场景职责：{spec.title}\n{spec.role_prompt}",
            lang_policy,
        ]
        if spec.template != "T5":
            static_parts.append(expression.SYSTEM_EXPRESSION_RULES)
        static_parts.append(f"## 事实与防编造边界\n{spec.anti_fabrication}")
    if extra_instructions.strip():
        static_parts.append(extra_instructions.strip())
    system_static = "\n\n".join(p for p in static_parts if p)

    raw_slots = dict(slots or {})
    if include_learner and "learner" in allowed_slots and not raw_slots.get("learner"):
        try:
            from ..learn import learner
            raw_vl = (session_settings or {}).get("visual_level")
            raw_slots["learner"] = learner.teaching_instruction(
                subject=subject,
                task_kind=learner_task_kind,
                mode=mode,
                lang=lang_code,
                visual_level=int(raw_vl) if raw_vl is not None else None,
            )
        except Exception:  # noqa: BLE001
            log.debug("Failed building learner slot in assembler", exc_info=True)

    user_memory_md = ""
    is_incognito = bool((session_settings or {}).get("incognito"))
    if "memory" in allowed_slots and not is_incognito:
        try:
            from ..learn import profile_summary as _profile_summary

            user_memory_md = _profile_summary.read_user_memory_md(max_chars=1800, only_if_user_edited=True)
        except Exception:  # noqa: BLE001
            log.debug("Failed reading user MEMORY.md in assembler", exc_info=True)

    dyn_blocks: list[str] = []
    slot_tokens: dict[str, int] = {}
    blocked_slots: list[str] = []
    used_dyn = 0
    dyn_limit = max(600, spec.total_budget - spec.slot_budgets.get("task", 1200))

    for slot_name in ("learner", "memory", "logic_dag", "graph", "summary", "evidence"):
        if slot_name == "memory" and user_memory_md:
            eff_umd = user_memory_md
            try:
                from . import context as _ctxeng_umd

                raw_vl_u = (session_settings or {}).get("visual_level")
                eff_umd = _ctxeng_umd._filter_user_archive_for_mode(
                    user_memory_md,
                    mode=mode,
                    visual_level=int(raw_vl_u) if raw_vl_u is not None else None,
                )
            except Exception:  # noqa: BLE001
                log.debug("Failed mode-filtering user_memory_md in assembler", exc_info=True)
            # 用户亲手维护的 MEMORY.md 主档案仅注入动态层（绝不改静态前缀），个人事实优先且不越权覆盖 L1 教学模式
            if eff_umd:
                if lang_code == "en":
                    hdr = "Learner-maintained study memory archive (MEMORY.md; highest priority for personal facts/background, while active L1 mode rules and safety guardrails always take precedence over tone):"
                elif lang_code == "ja":
                    hdr = "学習者自身が編集した学習記憶アーカイブ（MEMORY.md・個人背景と事実は最優先。ただし進行手順は L1 モードと安全制約が優先されます）："
                else:
                    hdr = "学习者亲手维护的学习记忆档案（MEMORY.md；个人背景与长期事实以本档案为最高优先级，但语气偏好不覆盖当前 L1 教学模式与安全边界）："
                umd_cap = min(max(spec.slot_budgets.get("memory", 600), 750), max(120, dyn_limit - used_dyn))
                if umd_cap > 0:
                    umd_trimmed = truncate_tokens(f"{hdr}\n{eff_umd}", umd_cap)
                    umd_toks = count_tokens(umd_trimmed)
                    used_dyn += umd_toks
                    slot_tokens["user_memory_archive"] = umd_toks
                    dyn_blocks.append(f"<user_memory_archive>\n{umd_trimmed}\n</user_memory_archive>")
        val = str(raw_slots.get(slot_name) or "").strip()
        if slot_name == "memory" and val and (user_memory_md or raw_slots.get("learner")):
            try:
                from . import context as _ctxeng

                val = _ctxeng._dedupe_memory_block(val, [str(raw_slots.get("learner") or ""), user_memory_md])
            except Exception:  # noqa: BLE001
                log.debug("Failed deduplicating assembler memory slot", exc_info=True)
        if not val:
            continue
        if slot_name not in allowed_slots:
            blocked_slots.append(slot_name)
            continue
        cap = min(spec.slot_budgets.get(slot_name, 600), max(120, dyn_limit - used_dyn))
        if cap <= 0:
            continue
        trimmed = truncate_tokens(val, cap)
        toks = count_tokens(trimmed)
        used_dyn += toks
        slot_tokens[slot_name] = toks
        dyn_blocks.append(f"<{slot_name}>\n{trimmed}\n</{slot_name}>")

    task_cap = spec.slot_budgets.get("task", 2000)
    user_prompt = truncate_tokens(str(task_payload or "").strip(), task_cap)
    slot_tokens["task"] = count_tokens(user_prompt)
    system_dynamic = "\n\n".join(dyn_blocks)

    return AssembledPrompt(
        scenario=spec.id,
        system_static=system_static,
        system_dynamic=system_dynamic,
        user_prompt=user_prompt,
        language_code=lang_code,
        slot_tokens=slot_tokens,
        template=spec.template,
        blocked_slots=blocked_slots,
    )


def list_scenario_specs() -> list[dict[str, Any]]:
    """导出各场景上下文封装规范（含 T1–T5 模板归属与白名单槽位），便于设置检查或测试核验。"""
    return [
        {
            "id": s.id,
            "title": s.title,
            "template": s.template,
            "template_name": TEMPLATE_CONTRACTS.get(s.template, {}).get("name", ""),
            "allowed_slots": list(TEMPLATE_CONTRACTS.get(s.template, {}).get("allowed_slots", ())),
            "required_slots": list(s.required_slots),
            "slot_budgets": dict(s.slot_budgets),
            "total_budget": s.total_budget,
            "anti_fabrication": s.anti_fabrication,
        }
        for s in SCENARIO_SPECS.values()
    ]
