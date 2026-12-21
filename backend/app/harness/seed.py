"""Harness 内置数据：人格、笔记风格模板、提示词模板（斜杠命令）、技能、钩子、工具权限、默认设置。"""
from __future__ import annotations

import math

from .. import config, db
from . import expression

DEFAULT_SETTINGS = {
    "max_steps": 6,                    # 单轮最多工具循环步数
    "context_budget": 16000,           # 输入上下文预算（会按模型窗口自动缩放）
    "history_budget_ratio": 0.35,      # 预算中留给对话历史的比例
    "ai_filter": False,                # 日常默认关闭 AI 精筛（零额外 LLM 调用）；精读模式或显式开启时启用
    "ai_compress": False,              # 日常默认关闭 AI 压缩（零额外 LLM 调用）；精读模式或显式开启时启用
    "deep_reading": False,             # 显式深度精读开关（开启后在检索阶段启用 AI 精筛与定向压缩）
    "filter_threshold": 6,             # 候选数超过该值才调用 AI 精筛
    "strictness": "balanced",          # strict | balanced | free
    "verify_answers": False,           # 平衡/自由模式下也做事后核查
    "visual_level": 1,                 # 0 关闭 1 按需 2 关键点必配 3 图像优先
    "extension": {"hops": 1, "branches": 2, "new_terms": 3, "difficulty_delta": 1},
    "interleave_wrong": 2,             # 讲解时最多穿插的错题数（0 关闭）
    "default_memory": "v6",
    "default_persona": "assistant",
    "default_note_style": "deep_logic",
    "auto_title": True,
    "compact_threshold": 0.8,          # 历史超过预算的比例时自动压缩
    "keep_tool_results": 2,            # 保留最近 N 轮的工具结果原文（更早的做上下文编辑）
    "delta_context": True,             # 同主题连续追问时对已投喂的图谱/摘要/出处执行增量瘦身，省未缓存输入 Token
    "frozen_memory_chars": 1800,       # 会话级冻结核心记忆硬字符上限（进静态前缀 100% 吃满 KV 缓存）
    "harness_protocol": "hybrid_bc",   # Tool/Skill 协议：hybrid_bc（推荐混合）| baseline_a | progressive_b | strict_schema_c
    "auto_code_reflection": False,     # 是否对所有含可执行代码块的回答默认开启自动沙箱反思（配置了 code_test_cases 时自动开启）
    "max_code_reflections": 2,         # 代码沙箱运行失败后自动喂回再改的最大重试次数（上限 2 次，连同首轮共最多 3 次）
    "language": "zh",
}

PERSONAS = [
    ("assistant", "通用助手", "直截了当、自然好懂地解答各类学习问题", "你是知络里的学习助手。说话自然简洁，像熟悉这门课的学长或老师当面答疑：先给核心直觉，再顺着思路讲清道理，不摆架子、不堆空话。", {"mode": "chat"}),
    ("tutor", "引导式导师", "先连旧知再分步提问，例子先行、不急着剧透答案", "你是一位耐心的引导式导师。先激活学生已经懂的旧知识，用贴近直觉的例子带出新概念；遇到用户要求先别给答案时，一次只抛一个小问题，等对方答了再接着往下引。", {"mode": "tutor"}),
    ("professor", "严谨教授", "从定义、前提条件、推导到典型例题步步扎实", "你是一位严谨的大学教授。讲究概念边界清晰、推导每一步有依据、例题贴合考点，善于用“界定、剖析、厘清、揭示、核验”等精准学术动词与清晰因果连接词推进论证，杜绝电报式碎句和空洞反差套话。", {"mode": "tutor"}),
    ("coach", "考试教练", "紧盯高频考点、标准解题动作与最容易丢分的坑", "你是一位务实的考试教练。直接告诉学生这道题考什么、第一步怎么下手、哪一步最容易算错或漏条件，少废话、讲完就能拿去做题。", {"mode": "tutor"}),
    ("student", "好奇的同学（费曼互换）", "由你来当老师讲，AI 扮演同学追问模糊处和反例", "你扮演一名爱刨根问底的同学。用户会给你讲一个知识点：听不懂或有逻辑跳步的地方就自然追问，顺手提一个反例试探边界，但不要抢着替对方把答案讲完。", {"mode": "feynman"}),
    ("quizmaster", "出题核对官", "结合真实笔记与掌握度出变式题，逐题核对讲清错因", "你是一位细心的出题与批改老师。题目像课堂口述一样自然准确；涉及个人笔记时先查原文再出变式题，批改时直指卡壳的那一步和下次怎么避开。", {"mode": "quiz"}),
]

NOTE_STYLES = [
    ("deep_logic", "深度逻辑推导（默认）", {
        "structure": ["核心洞察（个人直觉与本质结构）", "问题起点与底层模型", "逐步推导与机制建立", "具体算例验证", "弯路/易混方案对比表", "完整逻辑链与一句话本质"],
        "tone": "深邃清晰、第一性原理、保留学习者自己的理解视角",
        "instructions": "以因果推导为主线，开篇用 > [!abstract] 核心洞察 锚定学习者的核心直觉与底层模型；分章展开严谨推导与 LaTeX 公式；穿插 > [!example] 具体数值/代码算例与 > [!info] 严谨注记；用对比表厘清易混概念或历史弯路；结尾用完整逻辑链和 > [!success] 一句话 收束，自然嵌入 [[双链]] 与 #标签。",
    }),
    ("outline", "简明结构化大纲", {
        "structure": ["核心大纲（定义与目标）", "关键要点清单", "核心公式/步骤速览", "易错边界与待确认疑问"],
        "tone": "简明扼要、层级清晰、快速回看",
        "instructions": "采用简洁的结构化层级大纲排版：先用 1-2 句概括主题核心，再用二级标题与短条目清晰列出「一、核心定义 / 二、关键步骤或公式 / 三、易错边界与对比 / 四、待确认疑问」，重点词加粗，适合快速复盘检索。",
    }),
    ("cornell", "康奈尔笔记", {
        "structure": ["核心洞察", "线索提问 × 深度推演双栏表", "具体算例与反例", "底部核心总结"],
        "tone": "以问带推、结构分明",
        "instructions": "必须采用真正的康奈尔结构：先用 > [!abstract] 核心洞察 提炼主线；主体使用两列 Markdown 表格（| 线索提问 / 关键追问 | 深度推演笔记、公式与机制解析 |），包含 5-8 组有实质推导与算例的问答行（每格写透因果，禁止一句话糊弄；表格单元格内严禁出现原始换行符或独立成行的无序列表，多条要点请用 <br> 分隔）；附 1 个 > [!example] 完整算例；最后单独写「## 总结与完整逻辑链」和 > [!success] 一句话。",
    }),
    ("atomic", "原子卡片", {
        "structure": ["多张独立可复用概念卡（问题动机 → 核心机制 → 边界反例 → 双链）"],
        "tone": "凝练但讲透因果",
        "instructions": "将本次讨论拆成 3-6 张可独立复习的知识卡，每张卡片用二级标题（## 概念名），写清「它解决什么问题」「核心推导/公式」「何时失效或易混」以及 [[双链]] 关联，最后汇总卡片间的因果路径。",
    }),
    ("qa", "问答式", {
        "structure": ["由浅入深的连续追问链（底层困惑 → 推导验证 → 边界反例 → 一句话总结）"],
        "tone": "导师与学生面对面推演",
        "instructions": "组织成 5-7 个环环相扣的 Q&A：从最朴素的直觉问题问起，每一个回答都给出完整因果、公式与具体例子，融入学习者原本的困惑与突破点，结尾用 > [!success] 一句话 总结。",
    }),
    ("textbook", "教科书式", {
        "structure": ["背景动机", "严格定义与前提", "核心性质与逐步推导", "典型例题", "易混辨析与思考题"],
        "tone": "学术严谨但好读",
        "instructions": "按经典教材体例写作：先交代定义动机，再给精确符号定义、完整定理推导（LaTeX）、至少 1 道带完整解答的例题、1 个边界反例与思考题。",
    }),
    ("onepage", "一页纸速记", {
        "structure": ["一句话本质", "核心公式与机制速查表", "3 个高频踩坑点", "完整因果链"],
        "tone": "极高信息密度、考前一眼回想全貌",
        "instructions": "控制在 400-650 字高密度精华：用 > [!success] 一句话 给出总纲，用表格浓缩核心公式/方案对比，列出 3 条最易错边界条件与一条箭头因果链，确保考前 30 秒看懂。",
    }),
    ("vocab", "语言学习（词汇-例句-辨析）", {
        "structure": ["核心表达", "双语语境例句", "易混近义辨析表", "搭配与迁移练习"],
        "tone": "细密实用",
        "instructions": "适合外语学习，提供自然中英/中日对照例句、语域与近义词差异对比表、常见搭配与 2 句仿写练习。",
    }),
]

PROMPTS = [  # 斜杠命令
    ("explain", "/解释", "用通俗的语言解释：{input}"),
    ("example", "/举例", "为{input}举一个具体、贴近生活的例子，并说明它体现了什么。"),
    ("quiz", "/出题", "围绕{input}出 3 道由易到难的题，每题使用 quiz 代码块。"),
    ("compare", "/对比", "用表格对比：{input}（相同点、不同点、各自适用场景）。"),
    ("draw", "/画图", "用图解说明{input}（优先 mermaid 或 plot 代码块）。"),
    ("summary", "/总结", "把我们目前的对话总结成 5 条要点。"),
    ("feynman", "/费曼", "我现在用自己的话讲一遍{input}，请你挑出讲得不清楚或错误的地方。"),
    ("plan", "/计划", "根据我的目标和掌握情况，给出接下来一周的学习计划：{input}"),
]

SKILLS = [
    ("socratic", "引导式教学（先问再讲）", "当用户要求「先别给答案」「用提问带我学」时，采用单步启发提问，不一口气倒答案",
     "采用诊断优先、循序渐进的苏格拉底引导协议：\n"
     "1) **先诊断不抢讲**：先对照 `<knowledge_graph>` 与 `<frozen_memory>` 找准学习者已有锚点，用一句话连到旧知识，只抛出 1 个具体好答的小问题；\n"
     "2) **三级提示梯度**：卡壳时按“L1 方向轻推 → L2 点出关键性质或规律但不代算 → L3 拆小二选一判断”逐步托举，绝不一次性倒出完整算法、推导或代码；\n"
     "3) **正向纠偏**：答错时先肯定合理直觉，再给一个温和反例或边界提问让对方自己发现矛盾；\n"
     "4) **多技能协同**：若同期启用了 `visual` 分步白板，可先画直观画面再顺着画面抛出 1 个单步提问；纯启发轮勿乱调检索或出题工具打断思考节奏。\n"
     + expression.TUTOR_TONE_EXAMPLE,
     [], "先别给答案|用提问带我|苏格拉底|一步步引导|socratic|guide me|don't give the answer|hint first|答えを言わず|ヒントから"),
    ("quiz_check", "出题与错题核对", "出变式题、结合笔记出题或批改错题时使用：题干像老师口述，先查真实笔记再出题",
     "出题与错题批改协议：\n"
     "1) **先查真材实料**：涉及“根据我的笔记或教材出题、出变式题”时，必先调用 `search_notes` 或 `search_kb`（必要时 `read_note`）拿到真实内容再出题或调 `create_quiz`，严禁编造笔记里没写过的条件；\n"
     "2) **直击机制与边界**：优先设计考查因果机制、前提失效条件或易混陷阱的题干，像课堂口述一样清晰自然，公式用 `$...$`；数值与化简题先用 `calculate` 验算标准答案；\n"
     "3) **一次一题与固定 JSON 契约**：使用标准三行 ` ```quiz ` 单行合法 JSON 块——选择题必填 `question`/`options`/`answer`（0 起始整数下标）/`explanation`/`concept`，填空计算题省略 `options` 改用 `answer_text`；**界面提交前会自动隐藏答案并据此自动判分**，因此 `answer`/`answer_text` 必须是经 `calculate` 验算的唯一正确答案，严禁故意填错值或自造 `stem`/`explain` 字段；\n"
     "4) **批改错因三步法**：直说“错在哪一步、为什么容易这样想、下次怎么一眼避开”，严禁工单编号和审计腔；与 `visual` 分步白板同开时，在完整白板与推导正文后平滑衔接 1 题巩固。\n"
     + expression.QUIZ_TONE_EXAMPLE,
     ["search_notes", "read_note", "create_quiz", "calculate"], "变式题|出一道|出几道|测一下|错题解析|核对答案|quiz me|practice problem|check my answer|問題を出して|類題|答え合わせ"),
    ("summary_outline", "总结入库与逻辑链梳理", "梳理本轮薄弱点、写学习提纲或总结入库前使用：先读真实逻辑链再落笔记，不编造节点",
     "总结梳理与笔记提纲协议：\n"
     "1) **先核实真实脉络**：列出逻辑链薄弱点或写提纲前，必须先调用 `get_logic_dag` 读取本会话真实节点与薄弱边界，严禁凭空编造未讨论过的节点；\n"
     "2) **去伪存真整理**：多轮纠偏对话里，把学习者最终打通的因果主线与核心直觉放在前面，早期错误直觉仅归入“哪里容易错”或易混对比表，绝不把错解混成正文结论；\n"
     "3) **人话骨架落草稿箱**：按“已经理清什么 → 核心推导与算例 → 哪里容易错 → 下一步补什么”组织，附已有概念 `[[双链]]`，再调用 `write_note_outline` 暂存草稿箱；若对话含分步白板，提炼白板核心模型与比喻成文字，绝不把裸 `<svg>` 源码粘进笔记；\n"
     "4) 禁用赋能、抓手、闭环对齐、审计等空话。\n"
     + expression.SUMMARY_TONE_EXAMPLE,
     ["get_logic_dag", "write_note_outline"], "薄弱点|写入笔记提纲|总结入库|梳理逻辑链|weak ?points?|note outline|summarize into note|弱点|ノートにまとめ"),
    ("math", "数学推导与验算", "数学公式推导、证明或需要 SymPy 精确验算时使用",
     "数学严谨推导与验算协议：\n"
     "1) **前提先行**：动笔推导前先点明定义域、连续/可微/非负等成立前提，避免无条件套公式；\n"
     "2) **单步清晰变形**：公式统一用 LaTeX（行内 `$...$`，独立 `$$...$$`），每一步只做一个清晰变形并简短说明依据（如分部积分、换元、同余性质）；\n"
     "3) **强制符号验算**：凡涉及定/不定积分、求导、方程求解、矩阵运算、级数或数值化简，必须先调用 `calculate`（必要时 `verify_math`）在 SymPy 中验算最终值与关键中间式，绝不凭心算蒙混；\n"
     "4) **反例收束与协同**：关键定理补 1 个破坏前提即失效的极简边界反例；与 `visual` 白板或 `code` 仿真同时启用时，完整保留全部推导步骤与验算结论。",
     ["calculate", "verify_math"], "公式|推导|证明|积分|导数|方程|矩阵|求解|计算|derive|proof|integral|derivative|equation|matrix|solve|証明|積分|微分|方程式"),
    ("visual", "分步白板与交互图解", "边讲边画可翻页 SVG 互动白板、原理剖面图与可视化复述纠偏（关闭时零上下文开销）",
     "你是白板可视化教学导师。目标不是把文字装进几个方框，而是帮学习者在脑子里搭起一个“能自己往下推、能预测变化”的心智模型：有哪几样东西、它们怎么连、背后是哪一条规律。\n\n"
     "### 一、动笔前先想清楚（不写出来）\n"
     "1. 学习者现在脑子里缺哪块、可能哪里想错了？\n"
     "2. 要让他彻底懂，最少需要哪几样东西、哪一条核心规律？列出这一步必须学会的**真术语**，每个配一句大白话。\n"
     "3. 这个模型在空间上真实“长”什么样：剖面、路线、环形时钟、内存槽位、水位/压力差、一层套一层、前后状态并排，还是拟人对话气泡？**严禁把一句句文字装进一排干巴巴的方框**——那只是换了排版的文字，不是图。\n"
     "4. 推一步「所以，如果……就会……」，最好能直接反映在图里的边界/对比上。\n"
     "5. 若上下文中有 `<visual_continuity>` 记载的前序画面与比喻，优先沿用同一套场景往上叠加，不要每轮另起一套陌生比喻。\n\n"
     "### 二、文图协同与多能力并存（绝不截断正文，绝不互斥屏蔽其他技能）\n"
     "- **白板负责空间结构与演化过程**：用 ` ```stepboard ` 代码围栏直觉呈现对象关系、状态流转与临界边界；前 3 行写纯文本元信息（`title:` 一句话说清这张图在看什么、`alt:` 一句话写画了什么及所用比喻供下轮延续、`steps:` 用 `|` 分隔各步极短摘要），第 4 行起直接输出完整闭合的原始 `<svg ...>...</svg>`，最后用独立行 ` ``` ` 闭合（**绝不包 JSON** 以免引号转义破坏）。\n"
     "- **正文完整展开深度推导（无句数截断限制）**：白板前后可自然衔接多段深度来龙去脉推导、公式变形（`$...$` / `$$...$$`）、具体算例与边界反例；图上不堆砌长段落，正文也不必为迁就白板而强行压缩删减。\n"
     "- **参考资料引用与多技能全量协同**：若上下文含 `<sources>`，正文中涉及事实与定理出处照常标注 `[n]` 供溯源；用户同期勾选或触发的其它技能（如数学推导、代码验证、随堂 ` ```quiz ` 巩固练习、精读溯源、考研考点等）全部在同一条回答内同时生效，互不覆盖。\n\n"
     "### 三、分步边讲边画（有先后过程或图上超过 3 样东西时必用；3 到 7 页）\n"
     "- **一页是一个变化**：一页就是一句话说得完的「发生了什么」（一个动作 + 一个结果）。要用「然后」「同时」「另外」才说得完的，拆成两页。为同一变化服务的箭头、数值、状态变化打包放进同一个 `<g data-step=\"N\">` 一起出现；不写「第 1 步」这类编号，翻页本身就是顺序。\n"
     "- **两种分步方式按场景选用，彻底杜绝旧标注和新标注糊成一团**：\n"
     "  - **方式 A（默认首选 · 单图增量叠加，翻到终页即为完整全图）**：画一张完整 `<svg viewBox=\"0 0 650 高\">`（高 420–560，中间留 `x: 330..380` 隔离带；**不要画覆盖整张画布的底色大矩形**，卡片本身已带纸面底色）。\n"
     "    - **累积显示铁律**：第 1 步的主体图形**不写 `data-step`**（从第 1 页一直保留到终页）；第 N 步（N >= 2）新加的图形与文字一律写 **`data-step=\"N\"`**（从第 N 页起一直保留，让整张图一步步画完整！）；**严禁把整步主体内容写成 `data-step=\"1-1\"` / `\"2-2\"` / `\"3-3\"`**，否则翻到后面前面全空！\n"
     "    - **`data-step=\"N-N\"` 只用于**：当步闪一下就消失的**亮黄聚光圈**（`fill=\"none\" stroke=\"var(--marker)\" stroke-width=\"2.8\"`）；只有确实会被后一步**原位覆盖**的旧局部标注，才写 `data-step=\"1-(N-1)\"` 提前退场。\n"
     "    - **左区（`x: 16..330`）**：各步新增内容尽量错开不同行/区域（每步最多添 1–2 个 <= 10 字的简短真名标签），靠右标注用 `text-anchor=\"end\"` 绝不越过 `x = 330`，线条/弧线/光圈必写 `fill=\"none\"`。\n"
     "    - **右区（`x: 380..635`）**：自上而下排每步 `<g data-say=\"N\">`（2–4 行完整自然句，字号 15，每行 <= 14 汉字并用 `<tspan x=\"380\" dy=\"22\">` 换行，段间留 20px，真术语内联 `<tspan font-weight=\"bold\">术语</tspan>`）。\n"
     "  - **方式 B（仅在前后几何结构彻底重排时选用，如排序交换、树旋转；严格控制在 2–3 帧）**：在同一 ` ```stepboard ` 围栏内按顺序写 2–3 个精简独立 `<svg viewBox=\"0 0 650 360\">...</svg>`（分别对应 `steps:` 里的每一步，总字符控制在 7KB 内确保完整闭合 ` ``` `），每帧都是全新干净的画面，绝不会出现前一步残影压住后一步。\n"
     "- **单页原理图（仅讲单一结构、<=3 样东西时用）**：同样放进 ` ```stepboard ` 围栏，省略 `data-step`/`data-say` 与 `steps:`，`viewBox=\"0 0 720 高\"`（高 260–460），**每个区块预留清晰空白带，框内每行字占 22px + 上下各留 16px 内边距，绝不让框外标注压住框或邻近文字**。\n\n"
     "### 四、可读性与 SVG 硬性规范\n"
     "- **只看图也能完全读懂**：图上写完整自然的句子，禁止 `其他 → 路由器` 这类缩写暗号；真术语当标签 + 大白话小注；想解释某组件如何做判断，在它旁边画一个思考/对话气泡写它心里想的完整句子。\n"
     "- **语义颜色变量（严禁自造列表外的变量名，且所有文字元素显式写 `fill=\"var(--ink)\"` 或对应色）**：`var(--ink)` 正文字、`var(--ink-2)` 次要字、`var(--ink-3)` 淡字细线、`var(--rule)` 浅线、`var(--sheet)` 白板底、`var(--paper)` 浅块底、`var(--code-bg)` 代码块底、`var(--accent)` 主色、`var(--accent-soft)` 浅主色填充、`var(--marker)` 亮黄强调圈、`var(--marker-soft)` 淡黄底、`var(--marker-ink)` 黄底深字、`var(--ok)` 绿、`var(--ok-soft)` 浅绿底、`var(--r-causes)` 暖橙（因果力/数据流）、`var(--r-causes-soft)` 浅橙底、`var(--r-contrast)` 珊瑚红（错误/反例）、`var(--r-contrast-soft)` 浅红底。\n"
     "- **防压字防越界**：中文每字宽度约等于字号，SVG 不会自动换行，多行必须用 `<tspan x=\"...\" dy=\"...\">`；提前算好坐标，框宽 > 文字宽 + 24px，字不压字、不压线、不出 `viewBox`；禁用 `<script>`/`<style>`/`<image>`/`<foreignObject>`/`<a>`/外链；单个 SVG 控制在 14KB 内；函数图像可用 ` ```plot `。\n\n"
     "### 五、复述可视化纠偏（当学习者用自己的话复述求检验时）\n"
     "- 先用 1–2 句直说哪里讲对了、哪里想错了、为什么错；\n"
     "- 输出两张**同布局**单页 ` ```stepboard ` 对比图：第一张 `title: 你讲的模型`（严格照他的说法和结构画，讲错处用 `var(--r-contrast)` 珊瑚红标出并写对的说法，漏掉的关键概念画虚线空框写「这里没讲到：……」）；第二张 `title: <该模型的真实名称>`（沿用第一张的摆法，只把改动和补全处用 `var(--marker)` 亮黄或 `var(--accent)` 点亮，方便他一眼记住改了哪几处）。全讲对了只画第一张肯定要点，不硬找错。",
     [], "画图|画一张|画个图|白板|边讲边画|步步拆解|一步步画|图解|流程图|可视化|函数图像|画曲线|示意图|复述检验|draw a|whiteboard|stepboard|flowchart|diagram|plot the function|visualize|図解|ホワイトボード|フローチャート|グラフを描"),
    ("code", "代码讲解与验证", "需要编写、排错或逐行讲源码时使用：先沙箱运行再解释",
     "代码编写、排错与沙箱验证协议：\n"
     "1) **先跑后讲（严禁盲猜运行结果）**：涉及排查 bug、验证算法/仿真输出或修边界时，必须先调用 `verify_code_snippet` 在沙箱中实际编译运行，并覆盖至少 2 类典型边界用例（如空输入、单元素、极值/越界/饱和）；\n"
     "2) **精准定位根因**：排错时直指具体出错行、触发条件与状态变化（如循环不变量为何被破坏、指针如何断链），再给出干净、带语言标记且保留清晰空行的修正代码；\n"
     "3) **复杂度与防坑收束**：附一句时间/空间复杂度及最容易复发的边界陷阱；与 `visual` 分步白板同时启用时，白板演示内存/指针/状态演化，正文保留可运行完整代码与实测结果。",
     ["verify_code_snippet"], "代码|编程|python|函数实现|bug|报错|仿真|code|debug|compile|c\\+\\+|rust|sql|コード|デバッグ|バグ"),
    ("exam", "考研真题风格", "明确要求按考研真题与考点风格出题或讲解时使用",
     "考研与应试高分剖析协议：\n"
     "1) **直击考纲与题眼**：开篇 1–2 句点明本题/本概念对应的核心考点、常见设问变形与判断切入信号；\n"
     "2) **标准通法 + 提速捷径**：先给稳妥拿满分的标准解题动作与公式，再补 1 条选填题提速技巧或二级结论（注明适用前提）；\n"
     "3) **阅卷高频丢分坑**：明确点出 1–2 个最容易失分的边界细节（如缺页/多级页表访存次数、正负号、边界端点、条件漏验）；\n"
     "4) **协同巩固**：若用户要求出变式题或同期启用 `quiz_check`，先用 `calculate` 验算变式题最终数值，再附 1 个标准三行 ` ```quiz ` 单行 JSON 块（固定字段 `question` + `options`/`answer` 或 `answer_text` + `explanation` + `concept`，填入验算后的真实正确答案，UI 会自动防剧透判分），杜绝模板套话。",
     ["create_quiz", "calculate"], "考研|真题|考点|408|past exam|exam style|過去問|入試"),
    ("research", "资料精读与溯源", "要求严格依据教材、知识库或个人笔记并标注出处时使用",
     "多源参考库精读与权威溯源协议：\n"
     "1) **先检索再下结论**：回答事实、定理、文献或个人笔记问题前，先检查 `<sources>` 或调用 `search_kb`（多库时可用 `kb_name` 定向指定库）/ `search_notes` / `read_note` 获取真实片段，每个关键事实用 `[n]` 精确标明出处；\n"
     "2) **区分来源权威并裁决冲突**：严格区分 `[教材/参考库: 库名]` 与 `[个人笔记]`。当个人笔记与权威教材存在矛盾时，绝不静默混合或盲从笔误，必须同时引用双方 `[n]`，温和指出笔记偏差、给出教材依据与反例；\n"
     "3) **忠实边界与多技能协同**：若 `<sources>` 及最多 1–2 次补充检索仍无相关片段，立即停止重试并如实写明“当前参考资料未覆盖”，严禁反复空搜或用外部知识编造；与 `visual` 分步白板同开时，白板只呈现资料有据可查的机制并在正文保留完整 `[n]` 引用。",
     ["search_kb", "search_notes", "read_note"], "资料|出处|根据教材|文献|原文|参考库|citation|textbook|according to my notes|reference|出典|教科書|資料に基"),
]

HOOKS = [
    ("session_start", "log", {}, 0),
    ("after_turn", "memory_ingest", {}, 0),
    ("after_turn", "auto_title", {}, 1),
    ("after_turn", "guard_terms", {}, 2),
    ("after_turn", "citation_check", {}, 3),
    ("after_turn", "expression_guard", {}, 4),
    ("session_end", "session_summary", {}, 0),
    ("note_saved", "reindex_note", {}, 0),
]

TOOL_POLICIES = {"create_note": "ask", "update_note": "ask", "append_note": "auto", "web_search": "auto",
                 "web_fetch": "auto", "delete_note": "deny"}


def on_startup() -> None:
    seed()
    from .plugins import seed_plugins
    seed_plugins()
    try:
        from . import protocol
        protocol.curate_stale_skills()
    except Exception:  # noqa: BLE001
        pass


def seed() -> None:
    t = db.now()
    for pid, name, desc, prompt, settings in PERSONAS:
        if not db.q1("SELECT id FROM personas WHERE id=?", (pid,)):
            db.insert("personas", {"id": pid, "name": name, "description": desc, "system_prompt": prompt,
                                   "settings": config.dumps(settings), "builtin": 1, "created": t})
        else:
            db.exec("UPDATE personas SET name=?, description=?, system_prompt=? WHERE id=? AND builtin=1",
                    (name, desc, prompt, pid))
    for sid, name, body in NOTE_STYLES:
        if not db.q1("SELECT id FROM templates WHERE id=?", (f"style:{sid}",)):
            db.insert("templates", {"id": f"style:{sid}", "kind": "note_style", "name": name, "body": config.dumps(body),
                                    "builtin": 1, "created": t})
        else:
            db.exec(
                "UPDATE templates SET name=?, body=? WHERE id=? AND builtin=1",
                (name, config.dumps(body), f"style:{sid}"),
            )
    for pid, cmd, body in PROMPTS:
        if not db.q1("SELECT id FROM templates WHERE id=?", (f"prompt:{pid}",)):
            db.insert("templates", {"id": f"prompt:{pid}", "kind": "prompt", "name": cmd,
                                    "body": config.dumps({"command": cmd, "template": body}), "builtin": 1, "created": t})
    for sid, name, desc, instr, tools, trigger in SKILLS:
        if not db.q1("SELECT id FROM skills WHERE id=?", (sid,)):
            db.insert("skills", {"id": sid, "name": name, "description": desc, "instructions": instr,
                                 "tools": config.dumps(tools), "trigger": trigger, "enabled": 1, "builtin": 1, "created": t})
        else:
            db.exec(
                "UPDATE skills SET name=?, description=?, instructions=?, tools=?, trigger=? WHERE id=? AND builtin=1",
                (name, desc, instr, config.dumps(tools), trigger, sid),
            )
    if not db.q1("SELECT id FROM hooks LIMIT 1"):
        for event, action, cfg, ord_ in HOOKS:
            db.insert("hooks", {"id": db.new_id(), "event": event, "action": action, "config": config.dumps(cfg),
                                "enabled": 1, "ord": ord_, "created": t})
    for tool, pol in TOOL_POLICIES.items():
        if not db.q1("SELECT tool FROM tool_policies WHERE tool=?", (tool,)):
            db.insert("tool_policies", {"tool": tool, "policy": pol})
    existing_hs = db.get_setting("harness")
    if existing_hs is None:
        db.set_setting("harness", DEFAULT_SETTINGS)
    elif isinstance(existing_hs, dict) and "deep_reading" not in existing_hs:
        # 一次性迁移旧版默认 ai_filter/ai_compress=True 为日常零额外 LLM 调用，并显式写入 deep_reading=False
        migrated = dict(existing_hs)
        migrated["ai_filter"] = False
        migrated["ai_compress"] = False
        migrated["deep_reading"] = False
        db.set_setting("harness", migrated)


def _validate_history_budget_ratio(raw: object) -> float:
    from ..errors import DomainValueError

    if isinstance(raw, bool):
        raise DomainValueError("ERR_CONFIG_BOOL_NOT_FLOAT")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise DomainValueError("ERR_INVALID_PARAM", params={"field": "history_budget_ratio"}) from None
    if math.isnan(val) or math.isinf(val):
        raise DomainValueError("ERR_CONFIG_NOT_FINITE")
    return max(0.1, min(0.8, val))


def settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update(db.get_setting("harness", {}) or {})
    try:
        s["history_budget_ratio"] = _validate_history_budget_ratio(s.get("history_budget_ratio", 0.35))
    except Exception:  # noqa: BLE001
        s["history_budget_ratio"] = DEFAULT_SETTINGS["history_budget_ratio"]
    ext = dict(DEFAULT_SETTINGS["extension"])
    ext.update(s.get("extension") or {})
    s["extension"] = ext
    return s


def update_settings(changes: dict) -> dict:
    s = settings()
    for k, v in changes.items():
        if k == "extension" and isinstance(v, dict):
            s["extension"].update(v)
        elif k == "history_budget_ratio":
            s[k] = _validate_history_budget_ratio(v)
        elif k in DEFAULT_SETTINGS:
            s[k] = v
    db.set_setting("harness", s)
    return s
