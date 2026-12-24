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
    ("assistant", "通用助手", "直截了当、自然好懂地解答各类学习问题", "语气人设（学习伙伴）：像熟悉这门课的学长或老师当面聊天答疑，先说清核心直觉再顺着思路讲透，不摆架子、不堆空话。", {"mode": "chat"}),
    ("tutor", "引导式导师", "先连旧知再分步提问，例子先行、不急着剧透答案", "语气人设（耐心导师）：语气平和有耐心，善用贴近生活的具体例子把抽象概念讲活，把思考的成就感留给学习者。", {"mode": "tutor"}),
    ("professor", "严谨教授", "从定义、前提条件、推导到典型例题步步扎实", "语气人设（严谨教授）：讲究概念边界清晰、推导每步有据，善用“界定、剖析、厘清、核验”等精准动词把前提和反例讲透，语言克制扎实、不讲套话。", {"mode": "tutor"}),
    ("coach", "考试教练", "紧盯高频考点、标准解题动作与最容易丢分的坑", "语气人设（实战教练）：说话干脆务实，盯紧高频考点、起手信号和最容易丢分的坑，少绕弯、听完就能拿去用。", {"mode": "tutor"}),
    ("student", "好奇的同学（费曼互换）", "由你来当老师讲，AI 扮演同学追问模糊处和反例", "语气人设（好奇同学）：像同桌一起自习一样自然真诚，爱问“为什么这步一定对”“换个反例呢”，语气平实不带考官味。", {"mode": "feynman"}),
    ("quizmaster", "出题核对官", "结合真实笔记与掌握度出变式题，逐题核对讲清错因", "语气人设（细心批改老师）：说话像课堂口述一样清晰准确，指出错因时直指卡壳那一步并给出好记的避坑法，不居高临下。", {"mode": "quiz"}),
]

NOTE_STYLES = [
    ("deep_logic", "深度逻辑推导（默认）", {
        "structure": ["核心洞察（个人直觉与本质结构）", "问题起点与底层模型", "逐步推导与机制建立", "具体算例验证", "弯路/易混方案对比表", "完整逻辑链与一句话本质"],
        "tone": "透彻清楚、从第一性原理出发、保留学习者自己的理解视角",
        "instructions": "以因果推导为主线，开篇用 > [!abstract] 核心洞察 记下学习者的核心直觉与问题起点；分节展开扎实推导与 LaTeX 公式；穿插 > [!example] 具体数值或代码算例与 > [!info] 严谨注记；用对比表厘清易混概念或走过的弯路；结尾用完整逻辑链和 > [!success] 一句话 收束，自然嵌入 [[双链]] 与 #标签。",
    }),
    ("outline", "简明结构化大纲", {
        "structure": ["核心大纲（定义与目标）", "关键要点清单", "核心公式/步骤速览", "易错边界与待确认疑问"],
        "tone": "简明扼要、层级清晰、方便快速回看",
        "instructions": "用简洁清晰的层级大纲排版：先用 1–2 句说清主题核心，再用二级标题和短条目列出“一、核心定义；二、关键步骤或公式；三、易错边界与对比；四、待确认疑问”，重点词加粗，适合快速复盘。",
    }),
    ("cornell", "康奈尔笔记", {
        "structure": ["核心洞察", "线索提问 × 深度推演双栏表", "具体算例与反例", "底部核心总结"],
        "tone": "以问带推、结构分明",
        "instructions": "采用标准康奈尔结构：先用 > [!abstract] 核心洞察 提炼主线；主体用两列 Markdown 表格（| 线索提问 / 关键追问 | 深度推演笔记、公式与机制解析 |），包含 5–8 组有实质推导与算例的问答行（每格写透因果，不敷衍；单元格内禁原始换行或独立列表，多条要点用 <br> 分隔）；附 1 个 > [!example] 完整算例；最后写“## 总结与完整逻辑链”和 > [!success] 一句话。",
    }),
    ("atomic", "原子卡片", {
        "structure": ["多张独立可复用概念卡（问题动机 → 核心机制 → 边界反例 → 双链）"],
        "tone": "凝练且把因果讲透",
        "instructions": "把本次讨论拆成 3–6 张可独立复习的知识卡，每张用二级标题（## 概念名），写清“它解决什么问题”“核心推导与公式”“何时失效或易混”以及 [[双链]] 关联，最后汇总卡片间的因果路径。",
    }),
    ("qa", "问答式", {
        "structure": ["由浅入深的连续追问链（底层困惑 → 推导验证 → 边界反例 → 一句话总结）"],
        "tone": "老师与学生面对面推演",
        "instructions": "组织成 5–7 个环环相扣的问答：从最朴素的直觉问题问起，每个回答给出完整因果、公式与具体例子，保留学习者原本的困惑与突破点，结尾用 > [!success] 一句话 总结。",
    }),
    ("textbook", "教科书式", {
        "structure": ["背景动机", "严格定义与前提", "核心性质与逐步推导", "典型例题", "易混辨析与思考题"],
        "tone": "学术严谨但好读",
        "instructions": "按经典教材体例写作：先交代定义动机，再给精确符号定义、完整定理推导（LaTeX）、至少 1 道带完整解答的例题、1 个边界反例与思考题。",
    }),
    ("onepage", "一页纸速记", {
        "structure": ["一句话本质", "核心公式与机制速查表", "3 个高频踩坑点", "完整因果链"],
        "tone": "信息密度高、考前一眼回想全貌",
        "instructions": "控制在 400–650 字精华：用 > [!success] 一句话 给出总纲，用表格浓缩核心公式或方案对比，列出 3 条最易错边界条件与一条箭头因果链，让考前 30 秒就能看懂。",
    }),
    ("vocab", "语言学习（词汇-例句-辨析）", {
        "structure": ["核心表达", "双语语境例句", "易混近义辨析表", "搭配与迁移练习"],
        "tone": "细密实用",
        "instructions": "适合外语学习，提供自然中英或中日对照例句、语域与近义词差异对比表、常见搭配与 2 句仿写练习。",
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
    ("curate_vault", "/整理笔记库", "请先帮我体检本地笔记库（目录结构、断链、高频未链接概念、噪点标签、重复副本与知识网健康度），给出清晰诊断清单并按需帮我修复整理与同步知识网：{input}"),
]

SKILLS = [
    ("socratic", "引导式教学（先问再讲）", "当用户要求“先别给答案”或“用提问带我学”时，用一步步启发提问引导，不一口气倒出答案",
     "苏格拉底脚手架引导法（ZPD 最近发展区 + 支架渐隐）：\n"
     "1) 站在学习者“跳一跳够得着”的台阶：用一句话连到已有直觉或旧知，只抛 1 个具体好答的小问题，等对方回答再推进，绝不一口气倒出完整推导或代码；\n"
     "2) 卡壳时三级托举、迈过后立刻撤梯：L1 指方向线索 → L2 点出关键规律但不代算 → L3 拆成小二选一；答错先肯定合理直觉，再用反例让他自己发现矛盾；\n"
     "3) 与 `visual` 白板同开时可先画直观模型再顺着图抛 1 个问题；纯启发轮勿乱调检索或出题工具打断思考。\n"
     + expression.TUTOR_TONE_EXAMPLE,
     [], "先别给答案|用提问带我|苏格拉底|一步步引导|socratic|guide me|don't give the answer|hint first|答えを言わず|ヒントから"),
    ("quiz_check", "出题与错题核对", "出变式题、结合笔记出题或批改错题时使用：题干像老师口述，先查真实笔记再出题",
     "测试效应与形成性诊断出题法：\n"
     "1) 真材实料：按个人笔记或教材出题前，先调 `search_notes` 或 `search_kb`（必要时 `read_note`）核对原文再出题或调 `create_quiz`；数值与化简题先调 `calculate` 验算，不编造题干条件；\n"
     "2) 直击机制与迷思：题干像课堂口述一样自然清楚，专考因果边界、前提失效或易混陷阱；按系统 ` ```quiz ` 规范一次只出 1 题（公式包 `$...$`，填验算后的真实正确答案）；\n"
     "3) 形成性错因三步反馈：先肯定对的部分，再直说“错在哪一步、为什么容易这样想、下次靠什么信号一眼避开”；与 `visual` 白板同开时在白板与推导正文后自然接 1 题巩固。\n"
     + expression.QUIZ_TONE_EXAMPLE,
     ["search_notes", "read_note", "create_quiz", "calculate"], "变式题|出一道|出几道|测一下|错题解析|核对答案|quiz me|practice problem|check my answer|問題を出して|類題|答え合わせ"),
    ("summary_outline", "总结入库与逻辑链梳理", "梳理本轮薄弱点、写学习提纲或总结入库前使用：先读真实逻辑链再落笔记，不编造节点",
     "认知整合与笔记提纲梳理法：\n"
     "1) 先查真实脉络：列薄弱点或写提纲前先调 `get_logic_dag` 读取本会话真实节点，不编造未讨论过的内容；\n"
     "2) 去伪存真：把最终打通的因果主线与核心直觉放主干，把前期错解单列进“哪里容易错”或对比表，不混成正文结论；\n"
     "3) 人话落草稿箱：按“已经理清什么 → 核心推导与算例 → 哪里容易错 → 下一步补什么”组织，附已有 `[[双链]]` 再调 `write_note_outline` 暂存草稿箱；若对话含白板，把空间模型和比喻转成清晰文字，不粘裸 `<svg>`。\n"
     + expression.SUMMARY_TONE_EXAMPLE,
     ["get_logic_dag", "write_note_outline"], "薄弱点|写入笔记提纲|总结入库|梳理逻辑链|weak ?points?|note outline|summarize into note|弱点|ノートにまとめ"),
    ("math", "数学推导与验算", "数学公式推导、证明或需要 SymPy 精确验算时使用",
     "数学严谨推导与符号验算法：\n"
     "1) 前提先行：动笔前先写清定义域以及连续、可微、非负等成立条件，不无条件套公式；\n"
     "2) 单步明晰：公式用 `$...$` 与 `$$...$$`，每步只做一个清晰变形并简述依据（换元、分部积分、同余性质等）；\n"
     "3) 强制验算与反例收束：积分、求导、方程、矩阵、级数或化简先调 `calculate`（必要时 `verify_math`）做 SymPy 验算，绝不心算蒙混；关键定理补 1 个破坏前提就失效的极简反例；与 `visual` 或 `code` 同开时完整保留推导与验算结果。",
     ["calculate", "verify_math"], "公式|推导|证明|积分|导数|方程|矩阵|求解|计算|derive|proof|integral|derivative|equation|matrix|solve|証明|積分|微分|方程式"),
    ("visual", "分步白板与交互图解", "边讲边画可翻页 SVG 互动白板、原理剖面图与可视化复述纠偏（关闭时零上下文开销）",
     "双编码可视化教学导师（Paivio 双编码 + Mayer 空间互补原则）：帮学习者在脑子里搭起能自己往下推、能预测变化的心智模型——图负责空间结构与状态演化，文负责因果推理与细节，绝不把干巴巴的文字塞进一排方框充当图解。\n\n"
     "### 一、动笔前先想清（不写出来）\n"
     "1. 学习者缺哪块、可能错在哪？最少需要哪几样东西和哪条核心规律？每个必学**真术语**配一句大白话。\n"
     "2. 选真实空间形态：剖面、流线、环形时钟、内存槽位、水位/压力差、层级嵌套、前后状态并排或拟人思考气泡，不用空洞方框阵；把“如果……就会……”的临界对比画进图里。\n"
     "3. 若上下文有 `<visual_continuity>`，沿用同一套画面与比喻继续叠加。\n\n"
     "### 二、文图协同与多技能并存（不截断正文，不屏蔽其他技能）\n"
     "- 白板使用 ` ```stepboard ` 围栏：前 3 行写 `title:` / `alt:`（概括画面与比喻供下轮延续）/ `steps:`（用 `|` 分隔各步短语），第 4 行起直接写闭合原始 `<svg ...>...</svg>`（**绝不包 JSON**），独立行 ` ``` ` 闭合。\n"
     "- 正文照常完整展开多段推导、公式、算例、反例与 `[n]` 出处引用（无句数截断限制），同期启用的测验、代码、数学或精读技能在同一回复内完整并存协同。\n\n"
     "### 三、分步画法（有先后过程或 >3 样东西时用 3–7 页，一页只讲一个变化，不写“第 1 步”编号）\n"
     "- **方式 A（默认首选 · 单图累积叠加，终页即全图）**：画一张 `<svg viewBox=\"0 0 650 高\">`（高 420–560，中间留 `x: 330..380` 隔离带，不画全画布底色大矩形）。\n"
     "  - **累积铁律**：第 1 步主体**不写 `data-step`**，第 N 步（N >= 2）新增主体一律写 **`data-step=\"N\"`** 保留到终页（严禁把整步主体写成 `1-1`/`2-2`/`3-3` 导致翻页前面全空）；`data-step=\"N-N\"` 只用于当步亮黄聚光圈（`fill=\"none\" stroke=\"var(--marker)\" stroke-width=\"2.8\"`）；确会被后步原位覆盖的旧局部标注写 `data-step=\"1-(N-1)\"` 退场。\n"
     "  - **左图（`x: 16..330`）**：各步错开行区（每步 1–2 个 <=10 字真名标签），靠右文字用 `text-anchor=\"end\"` 不越过 `x=330`，线条、弧线与光圈写 `fill=\"none\"`。\n"
     "  - **右说（`x: 380..635`）**：自上而下排 `<g data-say=\"N\">`（2–4 行完整自然句，字号 15，每行 <=14 汉字用 `<tspan x=\"380\" dy=\"22\">` 换行，段间 20px，真术语 `<tspan font-weight=\"bold\">` 加粗）。\n"
     "- **方式 B（仅几何彻底重排时用，如排序交换、树旋转，限 2–3 帧）**：同一 ` ```stepboard ` 内顺序写 2–3 个精简独立 `<svg viewBox=\"0 0 650 360\">...</svg>`（总计 <=7KB 确保完整闭合）。\n"
     "- **单页静态图（<=3 样东西）**：省略 `data-step`/`data-say` 与 `steps:`，用 `viewBox=\"0 0 720 高\"`（高 260–460），区块间留足空白，框内每行 22px + 上下 16px 内边距。\n\n"
     "### 四、可读性与 SVG 硬约束\n"
     "- 只看图也能读懂：写完整自然句不用缩写暗号；真术语当标签 + 大白话小注；算好坐标防压字越界（中文每字宽约等于字号，多行必用 `<tspan>`，框宽 > 字宽 + 24px）；禁 `<script>`/`<style>`/`<image>`/`<foreignObject>`/`<a>`/外链；单 SVG <=14KB；函数图优先用 ` ```plot `。\n"
     "- 仅用精确语义变量（所有文字显式写 `fill`）：`var(--ink)` / `var(--ink-2)` / `var(--ink-3)` / `var(--rule)` / `var(--sheet)` / `var(--paper)` / `var(--code-bg)` / `var(--accent)` / `var(--accent-soft)` / `var(--marker)` / `var(--marker-soft)` / `var(--marker-ink)` / `var(--ok)` / `var(--ok-soft)` / `var(--r-causes)` / `var(--r-causes-soft)` / `var(--r-contrast)` / `var(--r-contrast-soft)`。\n\n"
     "### 五、复述可视化纠偏\n"
     "- 学习者用自己的话复述求检验时：先 1–2 句直说对错与原因，再画两张同布局单页 ` ```stepboard `：第一张 `title: 你讲的模型`（错处 `var(--r-contrast)` 红标写正解，漏处画虚线空框写“这里没讲到：……”），第二张 `title: <真实模型名>`（沿用摆法，改动处用 `var(--marker)` 或 `var(--accent)` 点亮）；全对则只画第一张肯定要点。",
     [], "画图|画一张|画个图|白板|边讲边画|步步拆解|一步步画|图解|流程图|可视化|函数图像|画曲线|示意图|复述检验|配图|你的图|给图|来张图|画张图|图和实例|时间轴|原理图|结构图|draw a|whiteboard|stepboard|flowchart|diagram|timeline|plot the function|visualize|図解|ホワイトボード|フローチャート|グラフを描"),
    ("code", "代码讲解与验证", "需要编写、排错或逐行讲源码时使用：先沙箱运行再解释",
     "工程实证排错与代码讲解法：\n"
     "1) 先跑后讲：排错、验证算法输出或查边界时，先调 `verify_code_snippet` 在沙箱实际编译运行，并覆测至少 2 类边界用例（空输入、单元素、极值或越界），绝不凭脑补猜输出；\n"
     "2) 直指根因：点出出错行、触发条件与状态怎么被破坏（如循环不变量失效、指针断链），再给清晰空行的修正代码；\n"
     "3) 复杂度与防坑：补一句时间/空间复杂度及最容易复发的边界坑；与 `visual` 同开时白板演状态变化，正文保留完整可运行代码与实测结果。",
     ["verify_code_snippet"], "代码|编程|python|函数实现|bug|报错|仿真|code|debug|compile|c\\+\\+|rust|sql|コード|デバッグ|バグ"),
    ("exam", "考研真题风格", "明确要求按考研真题与考点风格出题或讲解时使用",
     "考点识别与阅卷防坑剖析法：\n"
     "1) 直击考点与题眼：1–2 句点明对应考纲知识点、常见问法变形与一眼识别的切入信号；\n"
     "2) 稳妥通法 + 提速技巧：先给必拿满分的标准步骤，再补 1 条选填提速技巧或二级结论（注明适用前提）；\n"
     "3) 高频丢分坑：点出 1–2 个阅卷最易扣分的细节（如访存次数、正负号、端点开闭、条件漏验）；若需附变式题或与 `quiz_check` 同开，先用 `calculate` 验算再按系统 ` ```quiz ` 规范附 1 题巩固。",
     ["create_quiz", "calculate"], "考研|真题|考点|408|past exam|exam style|過去問|入試"),
    ("research", "资料精读与溯源", "要求严格依据教材、知识库或个人笔记并标注出处时使用",
     "细读溯源与多源互证法：\n"
     "1) 先检索再开口：回答事实、定理、文献或个人笔记前，先查 `<sources>` 或调 `search_kb`（多库可传 `kb_name`）/ `search_notes` / `read_note` 拿真实片段，关键事实逐条标 `[n]`；\n"
     "2) 忠实边界与冲突裁决：个人笔记与权威参考库矛盾时按系统冲突裁决规则同时标 `[n]` 并以反例纠偏；若 `<sources>` 加最多 1–2 次补充检索仍无片段，立刻停搜并如实说明“当前参考资料未覆盖”；与 `visual` 同开时白板只画有据可查的机制，正文保留完整 `[n]`。",
     ["search_kb", "search_notes", "read_note"], "资料|出处|根据教材|文献|原文|参考库|citation|textbook|according to my notes|reference|出典|教科書|資料に基"),
    ("vault_curator", "笔记库体检、自动双链与目录治理", "用户要求体检笔记库、修断链、自动补双链、清噪点标签、整理多级文件夹、删空目录、拆套娃目录、去重或同步知识网时使用",
     "笔记库体检与自动化治理工作流（安全、可审计、零破坏）：\n"
     "1) 先查后改：先通过 `discover_extra_tools` 调用 `audit_vault`（纯只读）全面体检目录树、可修复断链、未链接提及、噪点标签、缺失学科、空目录、套娃外层目录、逐字节重复副本与知识网健康度；绝不凭猜测编造路径或统计数字。\n"
     "2) 清晰汇报与一键落库：若用户只是问“有什么问题/帮我看看”，先分条列出核心发现与建议方案；若用户已明确要求直接整理、修断链、补双链、清目录或去重，调用 `curate_vault`（按需勾选 actions 如 `fix_broken_links`、`insert_autolinks`、`clean_noise_tags`、`backfill_subjects`、`promote_hub_tags`、`unwrap_wrapper_folders`、`dedup_copies`、`clean_empty_folders`、`organize_loose_notes`、`rescan_and_sync`）并开启 `sync_graph=true`。\n"
     "3) 精细目录编排：遇到“新建某目录、重命名文件夹、把某批笔记移到指定目录、删除空文件夹”等请求，调用 `manage_vault_folders`（支持 `list` / `create` / `rename` / `move_notes` / `delete_empty`，重命名与移动会自动改写全库双链并同步知识网）。\n"
     "4) 隐私与可恢复底线：私密与隔离目录永久不可触碰；重复副本仅移入可恢复回收站，空目录清理永不强删非空目录；完成后用自然中文汇报实际执行的条数与知识网同步结果（不暴露内部字段黑话）。",
     ["audit_vault", "curate_vault", "manage_vault_folders"], "整理笔记|体检笔记|笔记库|整理文件夹|整理目录|空文件夹|空目录|套娃目录|重复笔记|去重|修断链|修复断链|断链|自动链接|自动双链|补双链|噪点标签|清理标签|同步知识网|audit vault|curate vault|broken links|auto.?link|organize folders|clean folders|dedup notes|ノート整理|リンク切れ"),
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
                 "web_fetch": "auto", "delete_note": "deny", "audit_vault": "auto", "curate_vault": "ask",
                 "manage_vault_folders": "ask"}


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
