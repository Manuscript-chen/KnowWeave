/* KnowWeave · Modular English (en) UI Translation Extension
 * Keeps frontend/js/i18n_phrases.js strictly frozen per ADR-0008 / Ticket 20.
 * Covers all 7 primary destinations, Content Store (full + mini-window), all 14 Settings panels
 * (desktop + mobile), Project Mode workspace, Onboarding, Diagnostics, and interactive popovers.
 */

export const EXTRA_EXACT_PHRASES = {
  // === Global Shell, Sidebar & Navigation ===
  '知络 · 今日': 'KnowWeave · Today',
  '知络 KnowWeave': 'KnowWeave',
  '收起或展开侧栏': 'Collapse or expand sidebar',
  '展开 / 收起侧栏': 'Expand / collapse sidebar',
  '收起侧栏': 'Collapse sidebar',
  '主导航': 'Main navigation',
  '今日推荐': 'Today',
  '对话工作台': 'Chat Workbench',
  '网课伴学': 'Courses',
  '选择对话方式': 'Choose chat mode',
  '个人资料与外观': 'Profile & Appearance',
  '切换皮肤': 'Switch paper skin',
  '切换浅色或深色': 'Toggle light or dark mode',
  '切换浅色 / 深色': 'Toggle light / dark mode',
  '唤出圆盘导航 (Alt+S)': 'Open orbital nav (Alt+S)',
  '唤出右下角圆盘导航': 'Open orbital navigation',
  '点一下展开导航，按住可挪位置': 'Tap to expand nav, hold to drag',
  '点一下唤出圆环导航': 'Tap to open orbital nav',
  '唤出底部圆环导航': 'Open bottom orbital nav',
  '打开侧栏': 'Open sidebar',
  '打开对话列表': 'Open chat list',
  '返回工作区': 'Back to workspace',
  '快速切换设置项': 'Quick jump settings',
  '关闭设置 (Esc)': 'Close Settings (Esc)',
  '设置分组': 'Settings sections',
  '分区': 'Jump',
  '离线演示模式': 'Offline Demo Mode',
  '配模型 →': 'Setup →',
  '离线演示模式 · 配置云端模型': 'Offline Demo Mode · Setup Model',
  '离线演示模式 · 未配密钥也可零报错体验': 'Offline Demo Mode · Zero-error preview',
  '配置云端模型 →': 'Setup Model →',
  'AI 导师': 'AI Tutor',
  '向右滑动': 'Scroll right',
  '向右滑动工具栏': 'Scroll toolbar right',
  '向左滑动': 'Scroll left',
  '向左滑动工具栏': 'Scroll toolbar left',

  // === Today / Daily Home (including Populated Demo States) ===
  '今日累计真实学习时长（含对话、做题与复习）': 'Total actual study time today (chat, practice, and review)',
  '当前未配置在线模型，正以离线演示模式运行': 'No cloud model configured yet — running in Offline Demo Mode',
  '错题复习': 'Mistake Review',
  '前置补漏': 'Prereq Gap',
  '前置体检：': 'Prereq Check:',
  '+计划': '+Plan',
  '一键插入今日计划首位': 'Insert at top of today\'s plan',
  '基于已学知识向外延伸 1 步': '1-step expansion from concepts you have studied',
  '进阶延伸 →': 'Advance →',
  '下游解锁 →': 'Unlock Next →',
  '跨学科同构': 'Cross-Disciplinary Link',
  '对比切入 →': 'Compare & Study →',
  '从已学切入 →': 'Start from Studied →',
  '对比串讲这一组跨学科共性': 'Compare this cross-disciplinary conceptual bridge',
  '背面解答': 'Answer (Back)',
  '方法不会': 'Method Gap',
  '概念不清': 'Concept Gap',
  '计算失误': 'Calculation Slip',
  '审题偏差': 'Misread Prompt',
  '记忆遗忘': 'Memory Lapse',
  '还没标错因': 'Untagged Cause',
  '补短板': 'Fill Gap',
  '纵向延伸': 'Go Deeper',
  '当前目标：': 'Current Goal: ',
  '有未过关错题': 'has open mistakes',
  '连对 3 次就过关': '3 correct in a row to clear',
  '设置学习背景': 'Set study background',
  '设置学习背景（点击修改）': 'Set study background (click to edit)',
  '设置每日切日时间（0–12 点）与考前冲刺缓冲': 'Set daily cutoff hour (0–12) & exam sprint buffer',
  '空白知识工作台': 'Blank Knowledge Workspace',
  '未预设任何学段与学科模板；随时直接提问或记录笔记，知络会随互动逐步贴合你的习惯。':
    'No preset grade or subject template; ask anything or take notes anytime and KnowWeave adapts naturally.',
  '尚未产生真实学习记录，不展示预设模板推荐；在对话、笔记或题库开始学习后，今日主线、前置补漏、遗忘复习与跨学科关联将由真实知识图谱与遗忘曲线自动生成。':
    'No study history yet, so no canned templates are shown. Once you chat, take notes, or practice, your daily mainline, prerequisites, spaced review, and cross-topic links will generate from your real graph.',
  '全新知识空间 · AI 导师 已连接': 'Fresh Workspace · AI Tutor Ready',
  '先设定学习目标，让 AI 导师 自动拆解知识路径与每日计划。':
    'Set a study goal first so AI Tutor can map your learning path and daily plan.',
  '设置学段与专业': 'Set Stage & Major',
  '锁主线': 'Pin Mainline',
  '锁定今日主线：跨科探索仅记录学习时长与概念事件，不改写当日剩余计划块':
    'Pin today\'s mainline: cross-topic exploration logs progress without rewriting today\'s remaining blocks',
  '让 AI 结合多任务目标与题库智能编排': 'Let AI schedule around your goals and question sets',
  '当前尚未形成可延伸的知识图谱邻域；继续学习新概念或建立关联笔记后，将自动呈现 1 跳延伸专题。':
    'No adjacent knowledge graph topics yet. Learn new concepts or link notes to surface 1-hop recommendations.',
  '等待跨科交集': 'Awaiting Cross-Topic Links',
  '当前尚未检测到跨两个不同学科的底层同构关联；随着多学科笔记与对话积累，此处会自动亮起（绝不硬凑伪关联）。':
    'No cross-disciplinary structural links detected yet. As you study multiple subjects, genuine links will appear here.',
  '全图谱掌握': 'Graph Mastery',
  '点击任意日期原地展开当日学习记录': 'Click any date to inspect that day\'s study log',
  '轻点可拨动星盘旋转 · 点击轨道星珠可切入对应主题':
    'Tap to spin the astrolabe · click an orbital node to jump into that topic',
  '今日已完成的记忆卡复习次数': 'Flashcard reviews completed today',
  '点击查看近 7 天详细学习周报': 'Click to view your 7-day learning report',
  '一键调节 AI 讲解习惯': 'Quick-adjust AI teaching style',
  '降低单步难度，先用生活类比讲直观，再慢慢引入术语':
    'Ease step difficulty: start with everyday analogies before formal terms',
  '略过基础铺垫，直奔核心定义、严密推导与反例边界':
    'Skip basics: go straight to definitions, rigorous proofs, and counterexamples',
  '优先画结构图、流程图或几何直观，看清关系再记符号':
    'Lead with diagrams, flowcharts, or geometric intuition before formulas',
  '通过最小可运行范例或完整解题拆解来理解抽象概念':
    'Explain abstract ideas via minimal runnable examples or step-by-step solutions',
  '苏格拉底式追问，少直接给答案，带我自己推出来':
    'Socratic questioning: avoid giving away answers and guide me to derive them',
  '让 AI 结合你的学段、近期信号与错题自动定制讲解习惯':
    'Auto-calibrate teaching habits from your stage, recent signals, and mistakes',
  '情境故事': 'Story Context',
  '费曼复述': 'Feynman Recall',
  '例子先行+类比': 'Examples + Analogy',
  '定义推导': 'Definition & Proof',
  '苏格拉底提问': 'Socratic Inquiry',
  '图解优先': 'Visual First',
  '代码类比': 'Code Analogy',
  '范例拆解': 'Worked Example',
  '直观图解': 'Visual Intuition',
  '严密推导': 'Rigorous Proof',
  '例题驱动': 'Example-Driven',
  '苏格拉底追问': 'Socratic Q&A',
  '直接讲授': 'Direct Teaching',
  '启发引导': 'Guided Inquiry',
  '文字为主': 'Text-First',
  '图解为主': 'Diagram-First',
  '图文并重': 'Balanced Visuals',
  '代码为主': 'Code-First',
  '节奏慢': 'Gentle Pace',
  '节奏中': 'Balanced Pace',
  '节奏快': 'Fast Pace',

  // === Onboarding & Cloud Model Presets ===
  '阿里云百炼 Token Plan': 'Alibaba Bailian Token Plan',
  '千问 AI Token Plan': 'Qwen AI Token Plan',
  '智谱 Coding Plan': 'Zhipu Coding Plan',
  'DeepSeek（按量）': 'DeepSeek (Pay-as-you-go)',
  '阿里云百炼（按量）': 'Alibaba Bailian (Pay-as-you-go)',
  'Claude（Anthropic）': 'Claude (Anthropic)',
  '包月配额轨 · 按每日次数/Token 额度防护（不计算虚构美元）':
    'Subscription quota rail · tracks daily calls/tokens (no synthetic USD estimates)',
  '包月配额轨 · 套餐专属 Key（常见前缀 sk-sp-…）':
    'Subscription quota rail · plan-specific API key',
  '包月配额轨 · Coding Plan 专属接口，支持次数/Token 双额度条':
    'Subscription quota rail · Coding Plan endpoint with dual call/token meters',
  '按量参考轨 · 支持可编辑参考单价与每日美元红线':
    'Pay-as-you-go rail · editable unit pricing and daily USD cap',
  '按量参考轨 · 标准按量接口，汇总对话/摘要/记忆/嵌入/重排开销':
    'Pay-as-you-go rail · aggregates chat, summary, memory, embed, and rerank cost',
  '按量参考轨 · 官方 OpenAI 接口': 'Pay-as-you-go rail · official OpenAI endpoint',
  '按量参考轨 · 原生 Anthropic 协议与提示缓存':
    'Pay-as-you-go rail · native Anthropic protocol & prompt caching',

  // === Chat Workbench & Popovers ===
  '新对话': 'New Chat',
  '新开一轮对话': 'Start a new chat',
  '新建文件': 'New File',
  '文件': 'File',
  '存笔记': 'Save Note',
  '聊完把重点存成手机笔记，顺便更新掌握进度': 'Distill key takeaways into a note and update mastery',
  '展开或收起下方知识逻辑链': 'Toggle Knowledge Logic Chain below',
  '打开下方代码练习面板，边聊边写代码': 'Open Code Pad below to code alongside tutoring',
  '尚未绑定项目目录': 'No project folder bound',
  '问个问题、拍道题，或者贴段代码…': 'Ask, snap, or paste code…',
  '↻ 换一批': '↻ Refresh',
  '换一批推荐话题': 'Refresh suggested topics',
  '随时提问、贴代码试跑、传讲义或题目截图；右侧逻辑链会随对话自动生长，点节点可跳回对应步骤追问。':
    'Ask anything, run code, or attach slides and screenshots. Your logic chain grows automatically on the right — click any node to follow up.',
  '错题巩固': 'Mistake Drill',
  '今天该回头看一眼了': 'Due for a quick review today',
  '今日主线': 'Today\'s Mainline',
  '参考库': 'Libraries',
  '搜索、自动推荐并挂载参考知识库': 'Search, auto-recommend, and attach reference libraries',
  '● 角色伴跑': '● Mascot',
  '○ 角色伴跑': '○ Mascot',
  '切换模型角色伴跑动画 / 极简纯白滑块': 'Toggle animated mascot runner / minimal slider',
  '系统提示词': 'System Prompt',
  '可用工具': 'Available Tools',
  '对话消息': 'Chat History',
  '知识库与记忆': 'Library & Memory',
  '技能与逻辑链': 'Skills & Logic Chain',
  '各部分占当前上下文总窗口的真实比例': 'Actual share of each component in the active context window',
  '静态系统前缀与动态记忆已分离，接入支持缓存的在线模型后可命中':
    'Static system prefix and dynamic memory are separated — prompt cache hits activate with supported cloud models',
  '上下文窗口': 'Context Window',
  '轻量极速': 'Fast & Compact',
  '标准对话': 'Standard Chat',
  '扩展长文': 'Extended Context',
  '超长脉络': 'Long Context',
  '超长整书': 'Book-Scale',
  '百万全量': '1M Full Context',
  '模型满血': 'Max Native Window',
  '思考程度': 'Reasoning Depth',
  '关闭': 'Off',
  '极简': 'Minimal',
  '轻量': 'Light',
  '均衡': 'Balanced',
  '深度': 'Deep',
  '极限': 'Max',
  '轻量思考': 'Light Reasoning',
  '均衡推演': 'Balanced Reasoning',
  '深度思考': 'Deep Reasoning',
  '极限推演': 'Max Reasoning',
  '适合基础概念梳理与快速问答': 'Best for quick concept checks and snappy Q&A',
  '兼顾响应速度与多步推导严密性': 'Balances response speed with multi-step rigor',
  '充分展开定理证明、复杂算法与边界排查': 'Unpacks full theorem proofs, complex algorithms, and edge cases',
  '快速推理与代码补全': 'Fast reasoning and code completion',
  '标准思考程度': 'Standard reasoning depth',
  '复杂数学证明与算法规划': 'Complex math proofs and algorithm planning',
  '简短快速构思（约 2K 思考预算）': 'Brief fast thinking (~2K reasoning budget)',
  '兼顾速度与严密推导（约 6K 思考预算）': 'Balances speed and rigorous derivation (~6K reasoning budget)',
  '深入多步推导与反例核查（约 16K 思考预算）': 'Deep multi-step derivation and counterexample checks (~16K budget)',
  '全力展开长链条数学证明与难题攻坚（32K 预算）': 'Full-power long-chain proofs and hard problems (32K budget)',
  '逻辑链': 'Logic Graph',
  '双栏对照': 'Split View',
  '今天想弄懂哪个问题？': 'What would you like to understand today?',
  '直接输入任何问题、题目或代码即可开聊；也可以先导入开放题库或定个小目标。':
    'Type any question, problem, or code to begin — or import an open question bank or set a study goal.',
  '直接开始提问': 'Start Asking',
  '↓ 导入题库或资料': '↓ Import Packs & Notes',
  '◎ 定个学习目标': '◎ Set a Study Goal',
  '按 Enter 发送，Shift+Enter 换行': 'Press Enter to send, Shift+Enter for newline',
  '知识逻辑链': 'Knowledge Logic Chain',
  '主线': 'Mainline',
  '支线': 'Side',
  '跨会话': 'Cross-Chat',
  '双击可重命名会话': 'Double-click to rename chat',
  '新建会话标签': 'New chat tab',
  '在当前会话下新建文件（归属此会话，显示在左侧该会话下方）':
    'Create a file under this chat session (listed beneath it in the sidebar)',
  '聊完把重点整理成笔记存入本机库，并更新掌握进度':
    'Distill key takeaways into local notes and update concept mastery',
  '展开或收起右侧知识逻辑链（没节点时会自动收窄不挡视线）':
    'Toggle right-side Knowledge Logic Chain (auto-collapses when empty)',
  '左右双栏并排看两段对话，方便读资料对照提问或对比两种解法':
    'View two chats side by side to compare solutions or study with sources',
  '打开右侧代码练习器，边看讲解边写代码试运行':
    'Open the right-side Code Pad to write and run code alongside tutoring',
  '当前跟随任务默认路由模型（点击可切换）': 'Following default task route model (click to switch)',
  '输入问题、题目或代码…': 'Ask a question, paste a problem, or enter code…',
  '上传文件/图片、切换对话模式、挂载知识库与教学调节':
    'Upload files/images, switch mode, attach library, or tune teaching style',
  '更多输入与模式选项': 'More input & mode options',
  '上下文与思考调节': 'Context & reasoning controls',
  '语音听写输入': 'Voice dictation input',
  '左右拖动调宽，松手吸附收起 / 标准 / 半屏（双击恢复标准宽度）':
    'Drag to resize; snaps to collapsed / standard / half-screen (double-click to reset)',
  '展开知识逻辑链': 'Expand Knowledge Logic Chain',
  '展开或收起即将注入下一问的活跃知识脉络':
    'Toggle active knowledge lineage injected into the next turn',
  '知识逻辑链画布设置': 'Logic chain canvas settings',
  '缩放与居中控制': 'Zoom & recenter controls',
  '收起脉络抽屉': 'Collapse lineage drawer',
  '附件、模式与教学调节': 'Attachments, Mode & Teaching Style',
  '上传文档 / 代码文件': 'Upload Document / Code File',
  'Markdown、PDF、Word 或源码': 'Markdown, PDF, Word, or source code',
  '新开工程项目模式对话': 'New Project Mode Chat',
  '单会话物理隔离挂载本地代码目录，红绿差异审批并可一键撤回':
    'Per-session isolated local codebase mount with diff approval & 1-click rollback',
  '管理本会话项目目录': 'Manage Session Project Folder',
  '为当前工程项目模式对话选择本地目录': 'Select a local folder for this Project Mode chat',
  '拍照 / 上传图片': 'Camera / Upload Image',
  '拍题识图与公式解析': 'Photo problem OCR & formula analysis',
  '切换对话模式': 'Switch Chat Mode',
  '挂载参考知识库': 'Attach Reference Library',
  '选择教材或个人资料库': 'Choose textbooks or personal libraries',
  '教学调节与风格': 'Teaching Style & Tuning',
  '讲解习惯、图解配比与资料严格度': 'Habits, diagram ratio & source strictness',
  '费曼口语复述体检': 'Feynman Oral Recall Check',
  '三栏检验已讲清、遗漏卡与引导追问': 'Check mastered points, gaps & guided follow-ups',
  '自由问答': 'Free Chat',
  '置顶会话': 'Pin chat',
  '更多操作（新建文件/归档/重命名/分叉/永久删除）':
    'More actions (new file / archive / rename / fork / delete)',
  '更多会话操作': 'More chat actions',
  '点击切换当前教学对话模式': 'Click to switch chat teaching mode',

  // === Project Mode Workspace ===
  '工程项目对话': 'Project Mode Chat',
  '工程项目模式': 'Project Mode',
  '单会话隔离：尚未挂载本地项目目录（.env / 私钥 / .git 永久物理屏蔽）':
    'Session-isolated: no local folder bound yet (.env / private keys / .git permanently blocked)',
  '单会话隔离：尚未挂载本地项目目录': 'Session-isolated: no local folder bound yet',
  '每次差异确认': 'Confirm Every Diff',
  '本场免重复确认': 'Auto-Approve This Session',
  '每次写盘前展示改前改后红绿差异预览卡与修改理由，未经批准硬盘零改动':
    'Shows a before/after diff preview & reason before every write; disk stays untouched without approval',
  '仅对当前工程会话自动放行后续源码修改（不影响其他会话；.env / 私钥 / .git 硬规则仍 100% 拦截）':
    'Auto-approves source edits in this session only (other chats unaffected; .env / keys / .git remain 100% blocked)',
  '选择 / 绑定项目目录': 'Bind Project Folder',
  '项目目录': 'Project Folder',
  '为当前工程项目模式会话绑定本地项目目录': 'Bind a local project directory to this Project Mode session',
  '本工程会话尚未绑定项目目录': 'No Project Folder Bound to This Session',
  '单会话物理隔离': 'Session-Isolated',
  '此目录绑定仅对当前工程会话生效，绝不影响其他学习/刷题/精读会话。':
    'This folder binding applies only to this Project Mode session and never leaks into other chats.',
  '离线模式可先导入源码文件到本会话；连接本机后端后可直接绑定电脑上的真实项目目录。':
    'Offline mode can import source files into this session; connect your desktop backend to bind a live folder.',
  '安全硬墙：.env / .env.* / secrets.json / *.pem / *.key / .git/** 永久只拒不读不改，不受审批档位影响。':
    'Hard security wall: .env, .env.*, secrets.json, *.pem, *.key, and .git/** are permanently blocked regardless of approval tier.',
  '选择本地文件夹': 'Choose Local Folder',
  '导入文件夹': 'Import Folder',
  '导入源码文件': 'Import Source Files',
  '重新扫描项目目录': 'Rescan project folder',
  '断开本项目': 'Unbind Project',
  '绑定到本会话': 'Bind to Session',
  '输入或粘贴本机项目绝对路径，如 D:\\Projects\\STM32_Car':
    'Enter or paste an absolute local project path, e.g. D:\\Projects\\STM32_Car',
  'AI 协作教学方式': 'AI Co-Building Mode',
  '边做边教': 'Co-Build & Teach',
  '只看只教': 'Read-Only Tutor',
  '高效修改': 'Focused Edits',
  'AI 先读项目源码，分小步修改代码并讲解每处设计原理与验证方式（每次改文件先出红绿差异卡审批，写盘自动留字节级撤回快照）':
    'AI reads your code, makes small guided edits explaining design & checks (with diff approval and 1-click snapshots)',
  'AI 仅只读分析项目与引用行号，不直接修改本地文件，逐步引导你自己动手写代码':
    'AI analyzes files read-only with line citations and guides you to write changes yourself',
  'AI 定位后提出精准改动与理由，经你红绿差异审批后写盘并简明总结改动与知识点':
    'AI proposes targeted edits with rationale, applies them upon diff approval, and summarizes key takeaways',
  '本会话写盘审批档位': 'Session Write Approval Tier',
  '最近用过的项目目录（点击挂载到本会话）': 'Recent Project Folders (click to bind to this session)',
  '挂载 →': 'Bind →',
  '带我读懂项目架构': 'Walk through architecture',
  '边做边教排查改进': 'Review & improve together',
  '制定源码阅读顺序': 'Build code reading order',
  '筛选项目文件路径…': 'Filter project file paths…',
  '勾选此文件作为本会话聚焦源码': 'Pin this file as focused context for this session',
  '引用此文件到对话输入框': 'Cite this file in chat input',
  '@引用': '@Cite',
  '未匹配到文件': 'No matching files',
  '结合此文件边做边教 →': 'Co-build with this file →',
  '点击左侧任意源码文件即可预览带行号内容，或点击「@引用」将文件带入本会话输入框。':
    'Select any source file on the left to preview numbered lines, or click @Cite to reference it in chat.',
  '本会话隔离': 'Session Isolated',

  // === Notes ===
  '还没有笔记': 'No notes yet',
  '你可以在这台电脑上直接新建 Markdown 笔记（支持公式与双链），或者连上同一无线网络下的手机双向同步笔记。':
    'Create Markdown notes with math and wikilinks here, or pair your phone over LAN for two-way sync.',
  '在正文用': 'Use',
  '或': 'or',
  '建立层级索引；输入': 'in body to build outline headings; type',
  '可快速引用任意小节。': 'to quickly link any section.',
  '打开资料商城下载开放讲义与 PDF 练习册': 'Open Content Store to download open notes & PDF worksheets',
  '收起右侧索引栏': 'Collapse right outline pane',
  '大纲 · 索引': 'Outline & Links',
  'Outline · 索引': 'Outline & Links',
  '右键或点右侧图标可置顶、归档、重命名、永久删除': 'Right-click or use icons to pin, archive, rename, or delete',
  '置顶笔记': 'Pin note',
  '归档笔记（不删除，可随时在底部已归档中恢复）': 'Archive note (recoverable anytime from Archived)',
  '更多操作（重命名/移动/复制/永久删除）': 'More actions (rename / move / duplicate / delete)',
  '打开 Obsidian 风格 #小标题大纲、反向链接与 #标签互查面板':
    'Toggle Obsidian-style #headings outline, backlinks & #tag panel',
  'AI 深讲、理解自测与逻辑链提炼': 'AI deep dive, self-check quiz & logic chain extraction',

  // === Graph ===
  '跨学科关联': 'Cross-Disciplinary Links',
  '展开尚未学习的规划节点': 'Show unstudied planned concepts',
  '知识网默认只聚焦你已学过、正在学和自己写下的笔记关联；开始学习或创建笔记后，这里会自动生长。':
    'The graph focuses on concepts you have studied and links from your own notes. Start learning or writing notes to watch it grow.',
  '搜知识点或学科…': 'Search concepts or subjects…',
  '搜知识点或学科': 'Search concepts or subjects',
  '易混辨析、资料同步与摘要重建': 'Confusions, sync & summary rebuild',

  // === Practice / Learn ===
  '数字逻辑与嵌入式': 'Digital Logic & Embedded',
  '数据结构与算法': 'Data Structures & Algorithms',
  '操作系统与计算机网络': 'OS & Computer Networks',
  '高等数学与微积分': 'Calculus & Advanced Math',
  'Python 编程与 SQL 数据查询': 'Python & SQL Queries',
  '数据结构基础': 'Data Structures Basics',
  '二叉树与图遍历': 'Binary Trees & Graph Traversal',
  'STM32 中断与外设': 'STM32 Interrupts & Peripherals',
  'SQL 联合查询': 'SQL Joins & Aggregations',
  '点击左侧导入官方题库，或在上方输入主题直接开始练习':
    'Import a built-in bank on the left, or enter any topic above to practice right away',
  '打开资料商城浏览与一键下载开放题库、竞赛题和课程讲义':
    'Open Content Store to browse and install open question banks, contest problems, and guides',
  '涵盖格雷码、卡诺图化简、锁存器与触发器、STM32 GPIO、NVIC 中断与 SPI 总线经典真题。':
    'Covers Gray code, Karnaugh maps, latches/flip-flops, STM32 GPIO, NVIC interrupts, and SPI bus.',
  '涵盖层序遍历 BFS 队列、完全二叉树高度、前中后序还原、邻接表复杂度与二分查找边界。':
    'Covers level-order BFS, complete binary tree height, traversal reconstruction, adjacency lists, and binary search bounds.',
  '涵盖虚拟内存 Belady 异常、FIFO 缺页中断计算、进程线程资源模型与 TCP 三次握手序号。':
    'Covers virtual memory Belady anomaly, FIFO page faults, process/thread models, and TCP 3-way handshake.',
  '涵盖重要极限配凑、乘积求导法则、对称区间奇偶定积分与傅里叶级数三角正交性。':
    'Covers key limits, product rule, symmetric definite integrals, and Fourier series orthogonality.',
  '涵盖双端队列 deque、函数可变默认参数避坑、SQL 排序分页 LIMIT 与 GROUP BY HAVING 聚合。':
    'Covers Python deque, mutable default pitfalls, SQL LIMIT pagination, and GROUP BY HAVING aggregation.',
  '所有 AI 生成的笔记、复习闪卡与练习题都先暂存在此；未经你批准不会写入正式笔记库、复习卡表或题库。':
    'All AI-generated notes, flashcards, and questions are staged here first; nothing is saved to your formal vault or sets without your approval.',
  '草稿箱已经清空 ✓ 你在对话总结、单条回答转存、AI 闪卡提炼或 AI 出题中生成的内容，都会先暂存在这里等你审阅确认。':
    'Drafts inbox is clear ✓ Notes, flashcards, and questions generated by AI will appear here for your review before commit.',
  '尚未生成今日任务块，制定学习目标后将自动按每日时长编排。':
    'No daily study blocks yet. Set a study goal to generate a timed schedule automatically.',
  '对话中遇到超纲或暂缓展开的支线概念时，可一键加入此处，避免打断当前主线推导。':
    'Park off-track or advanced concepts encountered during chat here so you can stay focused on the mainline.',
  '今日已清零': 'All Caught Up Today',
  '我的题集': 'My Sets',
  '点击条目直接切入对话': 'Click any item to open in chat',
  '当前前置基础稳固，可继续按左侧今日计划推进主线概念。':
    'Prerequisites look solid — keep advancing along your daily plan on the left.',
  '逐条审阅': 'Review Each',
  '全部批准入库': 'Approve All',

  // === Media / Courses ===
  '导入音视频 / 链接': 'Import Media / URL',
  '导入课程': 'Import Course',
  '导入本地音视频 / 网络课程（合规双模）': 'Import Local Media / Course URL (Compliant Dual-Mode)',
  '导入音视频或网络课程': 'Import Media or Course',
  '本地音视频与字幕': 'Local Audio/Video & Subtitles',
  '网络课程链接（合规双模）': 'Course URL (Compliant Dual-Mode)',
  '选择或拖放本地': 'Select or drop local',
  '音视频与': 'audio/video and',
  '字幕，支持 HTTP Range 206 流畅拖动播放与字幕时间轴跳秒。':
    'subtitles for smooth HTTP Range 206 seeking and timeline jump.',
  '或直接粘贴带时间戳讲稿（如 [00:15] 讲义内容）': 'Or paste a timestamped transcript (e.g. [00:15] lecture note)',
  '导入本地课程 →': 'Import Local Course →',
  '合规双模说明：': 'Compliant Dual-Mode Policy:',
  '公开免登录且带字幕的课程链接，经安全网关合规提取时间轴字幕；遇到需登录、付费或加密防盗的商业网课，严禁破解或盗取视频源，将自动进入':
    'Public login-free captioned URLs extract timeline subtitles safely; login-gated or paid courses never bypass DRM and automatically open in',
  '内置分屏浏览原网页 + 本地实时听写/速记': 'Built-in Split-Screen Viewer + Live Local Dictation',
  '伴学模式。': 'companion mode.',
  '课程网页或公开字幕链接': 'Course webpage or public subtitle URL',
  '课程标题（留空则自动读取网页标题）': 'Course title (leave blank to auto-detect)',
  '处理方式': 'Import Mode',
  '自动：公开页提取字幕，受保护商业页切入分屏伴学': 'Auto: extract public captions, fall back to split-screen companion',
  '直接开启分屏伴学 + 实时听写（不联网抓取页面）': 'Open Split-Screen Companion + Live Dictation directly (no fetch)',
  '合规导入网络课程 →': 'Import Course URL →',
  '例如：STM32 定时器与 PWM 原理精讲': 'e.g. STM32 Timers & PWM Fundamentals',
  '[00:00] 本节先回顾时钟树与预分频器概念\n[01:20] 当 ARR 设为 999、PSC 设为 71 时 PWM 频率为 1kHz':
    '[00:00] Review clock tree and prescaler basics\n[01:20] With ARR=999 and PSC=71, PWM frequency is 1 kHz',
  '例如：MIT 18.06 线性代数公开课': 'e.g. MIT 18.06 Linear Algebra Lecture',
  'Range 206 流式播放：就绪': 'Range 206 Streaming: Ready',
  'Range 206 流式播放：需电脑端': 'Range 206 Streaming: Desktop Required',
  '公开字幕提取：就绪': 'Public Caption Extract: Ready',
  '公开字幕提取：纯断网已暂停': 'Public Caption Extract: Paused (Air-Gapped)',
  '分屏听写伴学：就绪': 'Split-Screen Dictation: Ready',
  '系统 ffmpeg：未安装': 'System ffmpeg: Not Installed',
  '系统 ffmpeg：已检测到': 'System ffmpeg: Detected',
  'Whisper CLI：未安装': 'Whisper CLI: Not Installed',
  'Whisper CLI：已检测到': 'Whisper CLI: Detected',
  '合规声明：零盗源/零破解爬虫': 'Compliance: Zero Scraping / Zero DRM Bypass',
  '支持将本地': 'Drag local',
  '拖入此区域进行 HTTP Range 断点流式播放，或导入': 'files here for HTTP Range streaming, or import',
  '字幕；粘贴公开网课链接可合规提取时间轴字幕，受保护商业网课支持内置分屏浏览配合本地实时听写。':
    'subtitles. Paste public course URLs for compliant caption extraction; protected courses use split-screen viewing with live local dictation.',
  '合规分屏伴学工作台': 'Compliant Split-Screen Companion',

  // === Settings: Appearance & General (Desktop + Mobile) ===
  '应用内圆形导览球样式（仅在应用内显示，Alt+S 显隐）':
    'In-App Orbital Guide Style (in-app only, Alt+S to toggle)',
  '每日切日时间': 'Daily Cutoff Hour',
  '默认 00:00（午夜零点）换日；支持 0–12 点按作息自定义':
    'Defaults to 00:00 (midnight); customize between 00:00 and 12:00 to match your schedule',
  '00:00（午夜零点）': '00:00 (Midnight)',
  '默认免费多源并发可用，免配密钥；有填自建 SearXNG 时自动优先':
    'Free multi-source search works out of the box with no API key; self-hosted SearXNG takes priority if set',
  '自动': 'Auto',
  '控制单次塞进对话的网页摘录长度，内置 15 分钟本地缓存':
    'Controls max web excerpt length per turn (with built-in 15-min local cache)',
  '调用网页精读遇到长文时，先按本次问题摘出要点，减少无关内容占上下文':
    'For long web pages, extract only key passages relevant to your current question to save context',
  '选填本地或自建地址（项目 deploy/searxng 目录附带一键 Docker 模板）':
    'Optional self-hosted URL (see deploy/searxng for a 1-click Docker setup)',
  '选填 Tavily API Key，作为自动兜底或仅 Tavily 模式的专用源':
    'Optional Tavily API key used as fallback or dedicated Tavily-only search',
  '私密目录隔离保护': 'Private Vault Isolation',
  '开启后，_private/ 私密目录及冲突副本在全文检索、向量索引、AI 上下文、云端模型与同步通道中强制隔离':
    'When enabled, _private/ notes and conflict copies are strictly excluded from search, indexing, AI context, cloud models, and sync',
  '纯断网模式': 'Air-Gapped Offline Mode',
  '开启后，立即切断全应用联网检索与云端模型请求，本地笔记、复习与离线资料仍可正常使用':
    'Immediately blocks all outbound web search and cloud LLM requests; local notes, review, and offline packs remain usable',
  '配置备份与恢复默认': 'Backup & Factory Reset',
  '恢复默认会清空学习数据、登出同步并重置界面，完整保留 Token Plan 与 API 密钥':
    'Clears study data, signs out of sync, and resets UI while preserving Token Plans and API keys',
  '恢复默认状态（保留 API）': 'Reset Workspace (Keep API Keys)',
  '减小字号': 'Decrease font size',
  '全局字号': 'Global font size',
  '增大字号': 'Increase font size',
  '缩小公式': 'Decrease math scale',
  '公式单独大小': 'Math formula scale',
  '放大公式': 'Increase math scale',
  '暖棉纸底色、出版级双细线与温润阅读纸感':
    'Warm cotton paper background, editorial hairlines, and gentle reading contrast',
  '默认纯细线同心圆环，轻盈克制，展开为同心圆形功能环':
    'Minimal concentric hairline rings expanding into a circular orbital menu',
  '四向菱形指针与方位框，干练清晰': 'Four-way diamond compass pointer and crisp frame',
  '六边形建筑线稿与锐利内三角': 'Hexagonal architectural linework with sharp inner triangle',
  '倾斜行星轨道与卫星光点': 'Tilted planetary orbit with satellite indicator',
  '四叶编织几何结自动形变': 'Four-lobe geometric knot with subtle morphing',
  '轻盈双波浪流体曲线，视觉最克制': 'Minimal dual-wave fluid curve with restrained motion',
  '如 http://127.0.0.1:8088': 'e.g. http://127.0.0.1:8088',
  '选填，粘贴 Tavily Key': 'Optional — paste Tavily API key',
  '已连电脑': 'PC Connected',
  'Default · 暖纸': 'Default · Warm Paper',
  '默认 · 暖纸': 'Default · Warm Paper',
  '浅纸细线': 'Light Hairline',
  '阅读字体': 'Reading Font',
  '现代无衬线': 'Modern Sans',
  '出版宋体': 'Editorial Serif',
  '按钮触感': 'Button Feel',
  '直接按压下方选项感受手感并应用至全站': 'Tap an option below to preview its tactile feel site-wide',
  '背景纹理与动效': 'Background Geometry & Motion',
  '背景动效': 'Background Motion',
  '应用内圆盘导览球图标': 'In-App Orbital Guide Icon',
  '底部圆形功能球的线稿样式（仅在知络应用内显示）':
    'Linework style of the bottom orbital dial (visible inside KnowWeave only)',
  '连接电脑与模型状态': 'PC sync & model status',
  '点此设置学段、专业方向与昵称头像': 'Tap to set study stage, major, display name & avatar',
  '手机模型设置': 'Mobile Model Setup',
  '填密钥直连或本机离线': 'Direct API key or offline mode',
  'AI 怎么跟我说话': 'How AI Speaks to Me',
  '换老师或同伴语气': 'Switch tutor or peer persona',
  '手机里的参考资料': 'On-Device Reference Library',
  '同步或导入的教材讲义': 'Synced or imported textbooks & notes',
  '记住我的学习习惯': 'Remember My Study Habits',
  '看 AI 记住了什么': 'Inspect what AI remembers',
  '笔记模板与常用指令': 'Note Templates & Commands',
  '整理笔记与快捷口令': 'Note styles & slash shortcuts',
  '聊天长度与资料核对': 'Context Budget & Grounding',
  '每次带多少资料聊': 'Control context budget & checks',
  '实时连电脑中': 'Live Sync with PC',
  '登出并重置': 'Sign Out & Reset',
  '好用的学习扩展': 'Study Extensions',
  '学习包与逻辑图': 'Learning packs & logic canvas',
  'AI 自动小技能': 'Auto Teaching Skills',
  '讲代码公式时自动帮忙': 'Auto-activates for code & math',
  '小工具权限': 'Tool Permissions',
  '哪些工具可以直接用': 'Control which tools run automatically',
  '自动小动作': 'Automated Triggers',
  '聊完自动触发的动作': 'Post-turn & post-save automations',
  '手机运行状态': 'Runtime & Diagnostics',
  '手机连接与调用记录': 'Connection & trace history',
  '手机离线缓存提醒': 'Offline Storage Notice',
  '手机空间快满时，系统可能会清掉离线缓存，记得常连电脑同步或导出一份备份包。':
    'When device storage gets low, the OS may clear browser cache. Sync with PC or export a backup regularly.',
  '去同步备份': 'Sync & Backup',
  '关闭提醒': 'Dismiss notice',

  // === Settings: Models ===
  '模型服务、验活与预算双轨': 'Model Services, Health Probe & Dual Budget',
  '◇ 离线演示模式': '◇ Offline Demo Mode',
  '一键验活全部账号': 'Probe All Accounts',
  '自定义接口': 'Custom Endpoint',
  '◇ 当前处于离线演示模式（未配置云端 API 密钥 · 全站零报错体验）':
    '◇ Running in Offline Demo Mode (no cloud API key configured · zero-error preview)',
  '推荐先接入阿里云百炼 Token Plan / 千问 / 智谱 Coding Plan 等包月套餐，或 DeepSeek / OpenAI / Claude 按量接口。':
    'Connect a subscription plan (Bailian / Qwen / Zhipu Coding Plan) or pay-as-you-go API (DeepSeek / OpenAI / Claude).',
  '+ 立即接入云端 / 套餐': '+ Connect Cloud / Plan',
  '密钥存储：隔离临时内存': 'Key Storage: Isolated Memory',
  '受限或测试模式下仅留存当前进程内存，不写入磁盘或系统凭据库':
    'In restricted/testing mode, keys live only in process memory and are never written to disk or OS keystore',
  '允许连接本机 / 局域网 Ollama 模型服务': 'Allow Local / LAN Ollama Model Service',
  '默认遵循 Fail-Closed 安全策略拦截回环与内网发现地址；且':
    'Blocks loopback & LAN discovery endpoints by default (Fail-Closed); furthermore,',
  '后台本地模型绝对禁用锁': 'Background Local-Model Hard Lock',
  '始终生效——未显式将任务路由到本地模型时，后台记忆/知识库/标题/推荐严禁私自唤醒本机 Ollama。':
    'is always active — background memory, KB, title, and recommendation jobs never silently wake local Ollama unless explicitly routed.',
  '预算双轨闸门与可编辑参考价目表': 'Dual-Rail Budget Gate & Editable Reference Pricing',
  '逻辑日': 'Logical Day',
  '· 遵循全局切日时间': '· Follows global cutoff hour',
  '自动清零重算': 'auto-resets daily',
  '✓ 后台本地模型禁用锁：生效中': '✓ Background Local-Model Lock: Active',
  '包月 / 套餐 / 免费配额轨': 'Subscription / Plan / Free Quota Rail',
  '✓ 配额正常': '✓ Quota Healthy',
  '面向 Token Plan / Coding Plan 与免费模型，仅统计次数与 Token 进度，不展示虚构美元账单。':
    'For Token Plans, Coding Plans & free tiers — tracks call and token quotas without synthetic USD bills.',
  '今日调用次数': 'Today\'s Calls',
  '次（不限）': 'calls (unlimited)',
  '今日 Token 额度': 'Today\'s Token Quota',
  'Tokens（不限）': 'tokens (unlimited)',
  '每日次数上限 (0=不限)': 'Daily call cap (0 = unlimited)',
  '每日 Token 上限 (0=不限)': 'Daily token cap (0 = unlimited)',
  '按量计费参考红线轨 (USD)': 'Pay-as-You-Go Reference Cap (USD)',
  '✓ 预算正常': '✓ Budget Healthy',
  '按下方可编辑参考单价汇总主对话与后台辅助（摘要 / 记忆 / 嵌入 / 重排）。':
    'Aggregates chat and background calls (summary / memory / embed / rerank) using the editable rates below.',
  '今日参考估算': 'Today\'s Estimate',
  'USD（不限）': 'USD (unlimited)',
  '每日红线 USD (0=不限)': 'Daily USD cap (0 = unlimited)',
  '后台调用上限 (0=不限)': 'Background call cap (0 = unlimited)',
  '可编辑参考价目表（USD / 1M Tokens · 点击展开自定义按量模型单价）':
    'Editable Reference Price Table (USD / 1M tokens · click to customize rates)',
  '模型标识 / 规则': 'Model Pattern',
  '输入 $/1M': 'Input $/1M',
  '输出 $/1M': 'Output $/1M',
  '嵌入/重排 $/1M': 'Embed/Rerank $/1M',
  '通义千问 Qwen-Plus': 'Qwen-Plus',
  '允许后台辅助任务（自动命名 / 摘要 / 概念抽取）在预算内沿用云端主模型':
    'Allow background helpers (auto-title / summary / concept extraction) to share the main cloud model within budget',
  '保存双轨预算与参考单价': 'Save Dual-Rail Budget & Pricing',
  '默认主力：': 'Primary Default: ',
  '离线模拟模型': 'Offline Mock Model',
  '+ 添加服务端模型': '+ Add Server Model',
  '还没添加服务端模型，点右上角 + 添加服务端模型 就能选主流平台或自定义接口。':
    'No server models added yet. Click "+ Add Server Model" above to pick a provider or custom endpoint.',
  '内置占位': 'Built-in Placeholder',
  '测速': 'Ping',
  '按任务模型路由分工（未显式选中本地模型时，后台任务绝不唤醒本地推理端口）':
    'Task-Based Model Routing (background tasks never wake local inference ports unless explicitly assigned)',
  '· 日常问答与自由对话': '· Daily Q&A & free chat',
  '· 分步讲解与辅导': '· Step-by-step tutoring',
  '· 笔记归纳与梳理': '· Note synthesis & outlining',
  '· 知识点提取与脉络连接': '· Concept & graph extraction',
  '· 长对话重点精简': '· Long-chat compaction',
  '· 长期学习记忆整理': '· Long-term memory updates',
  '· 出题与解答批改': '· Quiz generation & grading',
  '· 资料出处与事实核对': '· Citation & grounding check',
  '· 自动生成短标题': '· Automatic short titles',
  '· 语义检索向量计算': '· Semantic embeddings',
  '· 检索结果语义重排 (Reranker)': '· Retrieval reranking',
  '保存任务路由分工': 'Save Task Routes',
  '并发探测全部已配置云端账号，精准识别 401/403 失效密钥（默认不唤醒本地 Ollama）':
    'Probes all configured cloud accounts concurrently to detect invalid 401/403 keys (does not wake local Ollama)',
  '允许本机与局域网模型服务访问': 'Allow local & LAN model service connections',
  '新增模型标识（如 my-model）': 'New model pattern (e.g. my-model)',

  // === Settings: Habits ===
  'AI 分学科讲解习惯清单': 'Subject-Scoped AI Teaching Habits',
  'AI 按学科自动微调': 'Auto-tune per subject',
  '去重整理': 'Deduplicate',
  '历史版本': 'History',
  '按学科分组生效：聊哪门课只注入「通用底线 + 该学科」习惯，互不串味；费曼/出题/精读模式下系统会自动屏蔽冲突习惯。点行末锁头可禁止 AI 改动（代码级写前护栏强制拦截）。':
    'Scoped by subject: only "Global Baseline + Active Subject" habits are injected. Conflicting rules are auto-muted in Feynman/Quiz/Reader modes. Lock any row to block AI edits.',
  '近 30 天活跃': 'Active (30d)',
  '天': 'days',
  '连续坚持': 'Streak',
  '有效笔记': 'Notes',
  '篇': 'items',
  '近 30 天复习': 'Reviews (30d)',
  '有界预算：启用': 'Bounded budget: active',
  '/520 字 · 锁定': '/520 chars · locked',
  '条 · 槽位上限': ' · slot cap',
  '通用底线': 'Global Baseline',
  '数学': 'Mathematics',
  '物理': 'Physics',
  '计算机': 'Computer Science',
  '英语': 'English',
  '+ 新学科': '+ Subject',
  '套用到通用底线：': 'Apply preset to Global Baseline:',
  '代码与工程实战': 'Code & Engineering',
  '严密数理推导': 'Rigorous Math Proofs',
  '启发式追问': 'Guided Questioning',
  '切入顺序': 'Entry Order',
  '互动方式': 'Interaction',
  '表达形式': 'Presentation',
  '代码规范': 'Code Style',
  '随堂检验': 'Check-In Quiz',
  '节奏深度': 'Pacing & Depth',
  '目标偏好': 'Goal Focus',
  'AI 习惯校准': 'AI Calibration',
  '预设': 'Preset',
  '已锁定': 'Locked',
  'AI 观察': 'AI Observed',
  '专属习惯': 'Custom Habit',
  '添加': 'Add',
  '常用：': 'Quick add:',
  '+ [数学] 先给严格定义与成立前提，再逐步推导，不需生活类比':
    '+ [Math] Give formal definitions & preconditions first, then derive step-by-step without analogies',
  '+ [嵌入式与C++] 代码示例优先使用 C++17 与寄存器时序分析并附边界注释':
    '+ [Embedded/C++] Prefer C++17 examples with register timing notes and boundary comments',
  '+ 每讲完一个核心概念追问一道易错边界小题':
    '+ Follow each core concept with one quick edge-case check question',
  '+ 先给精炼核心结论，再展开推导细节':
    '+ State the concise core takeaway first, then unpack the full derivation',
  '开启后，AI 在对话中识别到你对某门课的稳定偏好时，可自动记入对应学科（绝不改动你锁定的条目）':
    'When enabled, AI records stable per-subject preferences observed in chat (locked rows are never modified)',
  '合并同一学科下语义重复的习惯，省上下文预算': 'Merge duplicate habits within each subject to save context budget',
  '按学科筛选习惯': 'Filter habits by subject',
  '为其他学科新增专属习惯分组': 'Add a habit group for another subject',
  '启用或暂停': 'Enable or pause',
  '输入讲解习惯说明…': 'Describe a teaching habit…',
  '已锁定（AI 不可改动，点击解锁）': 'Locked (protected from AI edits; click to unlock)',
  '点击锁定（防止 AI 自动修改或覆盖）': 'Click to lock (prevent AI auto-edits)',
  '添加讲解要求，如：数学先给严格定义再推导…': 'Add a teaching rule, e.g. Define axioms before proofs in Math…',

  // === Settings: Personas ===
  '教学角色与对话预设': 'Tutor Personas & Chat Presets',
  '所有预设默认遵循自然老师口吻与不编造事实边界，可直接编辑任意角色的系统提示或新建专属角色。':
    'All presets use a natural teaching tone with strict anti-hallucination guardrails. Edit any prompt or create your own.',
  '通用助手': 'General Tutor',
  '自由对话': 'Free Chat',
  '直截了当、自然好懂地解答各类学习问题': 'Clear, direct, and approachable explanations for any study question',
  '自定义': 'Customize',
  '引导式导师': 'Guided Mentor',
  '引导教学': 'Guided',
  '先连旧知再分步提问，例子先行、不急着剧透答案':
    'Connects prior knowledge, leads with examples, and guides step by step without spoiling answers',
  '严谨教授': 'Rigorous Professor',
  '从定义、前提条件、推导到典型例题步步扎实':
    'Builds systematically from definitions and preconditions through proofs to canonical examples',
  '考试教练': 'Exam Coach',
  '紧盯高频考点、标准解题动作与最容易丢分的坑':
    'Focuses on high-yield exam topics, standard solution steps, and common pitfalls',
  '好奇的同学（费曼互换）': 'Curious Peer (Feynman)',
  '费曼互换': 'Feynman',
  '由你来当老师讲，AI 扮演同学追问模糊处和反例':
    'You teach the topic while AI plays a curious peer probing gaps and counterexamples',
  '出题核对官': 'Quiz Examiner',
  '出题核对': 'Quiz & Check',
  '结合真实笔记与掌握度出变式题，逐题核对讲清错因':
    'Generates variants from your notes & mastery, grading each step and diagnosing mistakes',

  // === Settings: Templates & Slash Commands ===
  '笔记模板与斜杠快捷命令': 'Note Templates & Slash Commands',
  '所有笔记整理风格和聊天': 'All note synthesis styles and chat',
  '均可在输入框中直接修改或新建，保存后立即在对话框生效。':
    'can be edited or created directly below and take effect immediately in Chat.',
  '保存模板': 'Save Template',
  '命令触发词（自动补齐': 'Command trigger (auto-prefixed with',
  '开头）': ')',
  '展开提示词模板（用': 'Prompt expansion template (use',
  '代表你在命令后输入的内容）': 'for the text typed after the command)',
  '内置可改': 'Editable Built-in',
  '保存命令': 'Save Command',
  '模板名称': 'Template name',
  '风格标签': 'Style tag',
  '笔记整理格式要求…': 'Note formatting instructions…',
  '/命令名': '/command',
  '展开提示词（支持 {input} 占位）…': 'Prompt template (supports {input} placeholder)…',

  // === Settings: Context & Budget Guard ===
  '费用预算防护与对话护栏': 'Cost Guardrails & Context Controls',
  '每日预算熔断与上下文护栏': 'Daily Budget Breaker & Context Guard',
  '模型费用可见性与每日预算熔断': 'Model Cost Visibility & Daily Cap',
  '预算正常': 'Budget Healthy',
  '今日估算花费：': 'Today\'s estimated spend:',
  '次 · 后台辅助调用（命名/总结/抽取/核查）': ' · background helper calls (title / summary / extract / verify)',
  'x · 后台辅助调用（命名/总结/抽取/核查）': ' · background helper calls (title / summary / extract / verify)',
  '每日费用上限 (USD，0=不限)': 'Daily spend cap (USD, 0 = unlimited)',
  '每日后台辅助调用上限 (0=不限)': 'Daily background helper cap (0 = unlimited)',
  '允许后台辅助任务（自动命名 / 总结 / 概念抽取 / 核查）借用付费主模型':
    'Allow background tasks (auto-title / summary / concept extraction / grounding) to use paid main model',
  '保存预算与护栏设置': 'Save Budget & Guardrails',
  '上下文筛选与压缩流水线': 'Context Selection & Compaction Pipeline',
  '单轮输入总预算（字数/词元）': 'Per-turn input budget (tokens)',
  '单轮最大工具循环步数': 'Max tool loop steps per turn',
  '启用 AI 0–3 分精筛丢弃无关候选': 'Enable AI 0–3 relevance scoring to drop weak candidates',
  '启用面向当前问题的定向压缩': 'Enable question-focused context compaction',
  '回答后逐句执行事后防幻觉核查': 'Run post-answer grounding verification',
  '最近发展区（防讲偏/防过深）与错题穿插': 'Zone of Proximal Development & Mistake Interleaving',
  '最大拓展关系跳数': 'Max graph expansion hops',
  '每次支线上限': 'Max side branches per turn',
  '单次新术语上限': 'Max new terms per turn',
  '讲解穿插旧错题上限': 'Max interleaved past mistakes',

  // === Settings: Knowledge Base (RAG) ===
  '长期记忆（V6）': 'Long-Term Memory (V6)',
  '当前检索内核：纯净本地 FTS5/BM25 关键词检索': 'Active Retrieval Engine: Pure Local FTS5 / BM25 Keyword Search',
  '零伪向量 · 日常零额外 LLM 精筛': 'Zero Fake Vectors · Zero Extra LLM Calls',
  '待补算切块': 'Pending chunks',
  '· 待补算笔记': '· pending notes',
  '· 库内伪向量残留': '· legacy fake vectors',
  '配置真实嵌入模型后可按需补算': 'Configure a real embedding model to compute vectors on demand',
  '官方精选学科库': 'Official Curated Libraries',
  '安装后自动连入知识脉络': 'Automatically links into your knowledge graph upon install',
  '数字电路与嵌入式开发知识库': 'Digital Logic & Embedded Systems Library',
  '安装': 'Install',
  '涵盖布尔代数与卡诺图化简、触发器与建立保持时间约束、同步状态机设计，以及 STM32 GPIO/EXTI/NVIC/I2C/SPI 寄存器与外设协同机制。':
    'Covers Boolean algebra, K-maps, flip-flops & setup/hold timing, synchronous FSMs, and STM32 GPIO/EXTI/NVIC/I2C/SPI peripherals.',
  '组合逻辑、卡诺图与竞争冒险': 'Combinational Logic, K-Maps & Hazards',
  '触发器、时序约束与同步状态机': 'Flip-Flops, Timing & Synchronous FSMs',
  'STM32 核心外设机制（GPIO·EXTI·NVIC·I2C·SPI）': 'STM32 Peripherals (GPIO · EXTI · NVIC · I2C · SPI)',
  '数据结构与核心算法知识库': 'Data Structures & Core Algorithms Library',
  '计算机与算法': 'CS & Algorithms',
  '涵盖二叉树与堆结构性质、图论邻接表 BFS/DFS/拓扑排序与 Dijkstra 最短路、二分查找循环不变量及排序哈希复杂度分析。':
    'Covers trees/heaps, graph BFS/DFS/topological sort & Dijkstra, binary search invariants, and sorting/hashing complexity.',
  '树、二叉树遍历与堆结构性质': 'Trees, Traversals & Heap Properties',
  '图论邻接表、BFS·DFS 与最短路算法': 'Adjacency Lists, BFS/DFS & Shortest Paths',
  '二分边界不变量、排序复杂度与哈希表': 'Binary Search Invariants, Sorting & Hash Tables',
  '高等数学与工程数学知识库': 'Calculus & Engineering Math Library',
  '数学基础': 'Math Foundations',
  '涵盖极限与麦克劳林泰勒展开、定积分奇偶对称性与分部换元技巧、傅里叶级数正交投影，以及矩阵特征值与奇异值核心直觉。':
    'Covers limits, Taylor series, definite integration techniques, Fourier orthogonal projection, and eigenvalues/SVD.',
  '极限、泰勒展开与微分核心法则': 'Limits, Taylor Expansions & Differentiation',
  '定积分奇偶对称性、换元与分部积分': 'Definite Integrals, Substitution & Parts',
  '傅里叶级数正交投影与特征值分解': 'Fourier Orthogonal Projection & Eigendecomposition',
  'C/C++、Python 与 SQL 实战知识库': 'C/C++, Python & SQL Practical Library',
  '编程与数据库': 'Programming & Databases',
  '涵盖嵌入式 C/C++ volatile 与 RAII 内存安全、Python 可变默认参数与生成器机制、SQL 查询逻辑执行顺序与 B+ 树最左前缀索引优化。':
    'Covers embedded C/C++ volatile & RAII, Python mutable defaults & generators, and SQL execution order & B+ tree indexes.',
  'C与C++指针内存管理与嵌入式编程规范': 'C/C++ Pointers, Memory & Embedded Practices',
  'Python 高效容器机制、装饰器与异步并发': 'Python Containers, Decorators & Async',
  'SQL 查询执行顺序、连接聚合与复合索引优化': 'SQL Execution Order, Joins & Composite Indexes',
  '当前尚未创建自定义知识库': 'No custom libraries created yet',
  '可点击上方 一键安装全部精选知识库 立即获得四大基础学科参考库，也可上传课程讲义/PDF 教材建立专属资料库。':
    'Install the curated libraries above to get started immediately, or upload course slides and PDFs to build your own.',
  '新建资料库': 'New Library',
  '查看资料列表': 'View Documents',
  '上传 PDF/DOCX/MD': 'Upload PDF/DOCX/MD',
  '粘贴文本入库': 'Paste Text',
  '在脉络中查看': 'View in Graph',
  '本地 FTS5/BM25 关键词检索即时测试（零伪向量 · 零额外 LLM 调用）':
    'Live Local FTS5/BM25 Retrieval Probe (zero fake vectors · zero LLM calls)',
  'STM32 NVIC 抢占优先级与 BSRR': 'STM32 NVIC Preemption Priority & BSRR',
  '建立时间与保持时间约束公式': 'Setup & Hold Time Constraints',
  'Dijkstra 最短路适用条件': 'Dijkstra Shortest Path Preconditions',
  '傅里叶级数正交投影': 'Fourier Series Orthogonal Projection',
  'SQL 最左前缀复合索引': 'SQL Leftmost-Prefix Composite Index',
  '检索证据 →': 'Search Evidence →',
  '刷新全部参考库、同步笔记新增条目并重建脉络索引':
    'Refresh all libraries, sync new notes, and rebuild search index',
  '输入关键词或问题测试知识库检索…': 'Enter keywords or a question to test retrieval…',

  // === Settings: Long-Term Memory (V6) ===
  '日常唯一生效：V6 混合记忆（物理隔离空间）': 'Active Runtime: V6 Hybrid Memory (Physically Isolated)',
  '零混入笔记 Vault': 'Zero Vault Pollution',
  '记忆文件独立存放于应用数据目录（': 'Memory files are stored separately under app data (',
  '），不进入笔记列表、全文搜索、知识网与同步清单；实验基线评测已收于下方开发者折叠实验室，与日常记忆物理隔离。':
    ') and never mix into Notes, search, Graph, or sync manifests. Experimental baselines live in the collapsed Developer Lab below.',
  '长期学习轨迹与独立混合记忆': 'Long-Term Learning Trajectory & Hybrid Memory',
  '长期记忆管理（V6 混合记忆）': 'Long-Term Memory Manager (V6 Hybrid)',
  '当前记忆条目与手动修正（V6 物理隔离空间）': 'Current Memory Entries & Manual Edits (V6 Isolated)',
  '写入': 'Save',
  '当前暂无长期记忆条目': 'No long-term memory entries yet',
  'A/B 并排对比实验（隔离基线评测）': 'A/B Side-by-Side Comparison (Isolated Eval)',
  'V1 · 自动记事实（类似 ChatGPT 记忆）': 'V1 · Auto Fact Log (ChatGPT-style)',
  'V6 · 混合记忆（画像+图谱+错题，推荐）': 'V6 · Hybrid Memory (Profile + Graph + Mistakes, Recommended)',
  '对比回答 →': 'Compare Replies →',
  '模拟学生 30 天轨迹自动化评测': 'Simulated 30-Day Learner Benchmark',
  '点击右上角运行 22 事件 × 8 探针自动化基准评测': 'Click top-right to run the 22-event × 8-probe benchmark',
  '实验基线记忆透视': 'Baseline Memory Inspector',
  'V6 · 混合式（日常唯一默认 · 物理隔离）': 'V6 · Hybrid (Default · Physically Isolated)',
  '手动写入一条长期学习记忆事实…': 'Manually add a long-term memory fact…',

  // === Settings: Plugins & Learning Packs ===
  '扩展能力包': 'Extensions & Learning Packs',
  '零代码学习包（.kwpack.json · 本机即开即用，也可同步手机）':
    'No-Code Learning Packs (.kwpack.json · Ready Locally & Syncs to Mobile)',
  '打开开关就能生效专属讲解习惯，还能把配套复习卡送进草稿箱，支持单文件导出分享。':
    'Toggle on to activate tailored teaching habits, stage bundled flashcards into Drafts, or export as a single file.',
  '嵌入式寄存器与外设速查包': 'Embedded Registers & Peripherals Pack',
  '本机可用 · 可同步手机': 'Local Ready · Mobile Syncable',
  '讲硬件外设时自动按位宽表格说明关键寄存器，并附带 2 张复习卡草稿。':
    'Explains hardware peripherals with bit-width register tables and includes starter flashcard drafts.',
  '权限：仅提示词与草稿卡': 'Scope: Prompts & Draft Cards Only',
  '送卡片至草稿箱': 'Send Cards to Drafts',
  '导出 .kwpack': 'Export .kwpack',
  '数学定理直觉与反例包': 'Math Theorem Intuition & Counterexamples Pack',
  '先用几何或数值直觉解释定理条件，再举一个去掉条件就失效的反例。':
    'Explains theorem hypotheses intuitively first, then shows a counterexample when a hypothesis is dropped.',
  '费曼口语自测追问包': 'Feynman Oral Self-Test Pack',
  '每次我复述完知识点后，先列讲清楚的地方与遗漏点，讲错处只给引导追问不直接给答案。':
    'After each recall, lists mastered points & gaps and probes errors with guided questions instead of giving answers.',
  '自然语言生成轻量学习小工具（提案 → 权限清单 → 规则静态检查 → 批准安装 → 版本回滚）':
    'Natural-Language Mini Tools (Proposal → Permissions → Static Check → Approve → Rollback)',
  '描述你需要的小工具，先预览权限清单并执行规则静态检查（当前未实装独立运行时沙箱，仅检查外链、敏感词与长度），经你批准后才启用；密钥始终只存系统安全库，绝不写进工具包。':
    'Describe the mini tool you want, inspect its permission manifest and static rule checks (no standalone runtime sandbox yet — checks external links, sensitive words, and size), then approve to enable. Keys stay in the OS keystore.',
  '生成工具提案 →': 'Generate Tool Proposal →',
  '暂未批准安装自然语言小工具。在上方输入想法即可先预览权限清单并执行规则静态检查。':
    'No natural-language mini tools installed yet. Enter an idea above to preview permissions and static checks.',
  '例如：把十进制整数转成二进制/十六进制并标出位宽；或按步骤检查微积分换元法边界…':
    'e.g. Convert decimal integers to binary/hex with bit widths, or check calculus substitution bounds…',
  '开发者扩展清单 · 已用好懂的标签标出本机权限与连手机可用性':
    'Developer Extension Registry · clear badges for local permissions and mobile compatibility',
  '开发者扩展清单 · 已用通俗标签标出权限范围与移动端可用性':
    'Developer Extension Registry · clear badges for permission scope and mobile availability',
  'KnowWeave Core / 内置核心': 'KnowWeave Core / Built-in',
  '本机与连手机都能用': 'Desktop & Mobile Ready',
  '电脑端专属 · 本机直接运行': 'Desktop Only · Local Runtime',
  '手机/电脑通用': 'Mobile & Desktop',
  '仅配对电脑可用': 'Paired Desktop Only',
  '界面画布渲染': 'Canvas UI Renderer',
  '只读学习资料辅助': 'Read-Only Study Aid',
  '仅提示词规则（零敏感权限）': 'Prompt Rules Only (Zero Sensitive Permissions)',
  '打开画布 →': 'Open Canvas →',
  '配置': 'Configure',
  '清单': 'Manifest',
  '知识逻辑链画布': 'Knowledge Logic Chain Canvas',
  '随每轮对话自动梳理关键命题与推导连线，支持断线裁剪上下文、划词支线追问及一键跳回原对话。':
    'Automatically maps key claims and derivation edges per turn with context pruning, side-branch inquiry, and jump-to-turn.',
  'Obsidian 双向桥接': 'Obsidian Two-Way Bridge',
  '整理笔记库结构，发现孤立笔记与未链接提及，一键生成学科目录索引页。':
    'Organizes vault structure, detects orphan notes and unlinked mentions, and generates subject index pages.',
  '欧拉符号工坊': 'Euler Symbolic Workbench',
  '提供泰勒级数展开、符号求导积分与 LaTeX 标准排版的专用工具与命令。':
    'Provides dedicated tools and commands for Taylor expansions, symbolic calculus, and clean LaTeX formatting.',
  '跨学科同构棱镜': 'Cross-Disciplinary Isomorphism Prism',
  '在知识脉络中发现跨学科同构关系，例如热力学熵与信息熵、负反馈电路与 PID 控制。':
    'Discovers structural analogies across subjects, such as thermodynamic vs. information entropy or op-amp feedback vs. PID.',
  'FSRS 闪卡导出器': 'FSRS Flashcard Exporter',
  '将复习卡片或错题导出为标准表格文本或 Markdown 问答卡，便于多工具复用。':
    'Exports FSRS flashcards and mistakes as standard TSV or Markdown Q&A decks for external tools.',
  '费曼反演镜': 'Feynman Inversion Mirror',
  '从正面直觉、反面反例与边界退化三个角度追问检验概念是否真正掌握。':
    'Probes true mastery from three angles: intuition, counterexamples, and degenerate boundary cases.',
  '公理溯源守卫': 'Axiom Grounding Guard',
  '严格区分资料有据结论与通用推演，适合考前冲刺与严谨文献研读。':
    'Strictly separates source-grounded claims from general reasoning for exam prep and rigorous literature reading.',
  '+ 新建 /命令': '+ New /command',

  // === Settings: Skills ===
  '专项教学技能与挂载方式': 'Specialized Teaching Skills & Routing',
  '技能只管怎么教，工具负责查资料与验算；聊到对应场景时按需激活，输入框上方会出现可取消的小标签。':
    'Skills guide how AI teaches while tools fetch facts and verify math. Active skills appear as dismissible chips above the composer.',
  '技能与工具挂载模式': 'Skill & Tool Mounting Protocol',
  '默认推荐 B+C': 'Recommended B+C',
  '默认推荐（按需加载技能 + 严格参数工具）': 'Recommended (On-Demand Skills + Strict-Schema Tools)',
  '先只暴露精简技能目录，命中后再按需读取细则；常用工具收束为 10 项并严格校验参数，冷门工具用时再解锁。':
    'Exposes a compact skill index and loads full instructions on match; keeps 10 core strict tools active and unlocks niche tools on demand.',
  '方案 A：基线对照（全量工具 + 关键词注入）': 'Plan A: Baseline (All Tools + Keyword Injection)',
  '直接暴露全量工具，并用关键词正则把命中的技能整段写进系统提示。':
    'Exposes every tool upfront and injects full matched skill blocks into the system prompt.',
  '方案 B：按需技能目录（渐进披露）': 'Plan B: On-Demand Skill Index (Progressive Disclosure)',
  '仅暴露技能名称与适用场景，命中后再加载全文；常用工具保持在 10 项，冷门工具延迟解锁。':
    'Lists only skill names and triggers, loading details on match while keeping 10 core tools active.',
  '方案 C：严格参数工具优先': 'Plan C: Strict-Schema Tools First',
  '系统提示只留简短路由规则，不预塞技能正文；核心动作全部收束为严格参数工具。':
    'Keeps system prompts minimal with short routing rules and strict typed core tools.',
  '语境触发检测': 'Trigger Match Probe',
  '测试匹配 →': 'Test Match →',
  '编辑细则': 'Edit Details',
  '先别给答案': 'No answer yet',
  '用提问带我': 'Guide by Q&A',
  '苏格拉底': 'Socratic',
  '一步步引导': 'Step-by-step',
  '当用户要求 先别给答案 用提问带我学 时，采用单步启发提问，不一口气倒答案':
    'Uses single-step Socratic hints instead of giving away full answers when asked to guide step by step',
  '变式题': 'Variant',
  '出一道': 'Make 1 problem',
  '出几道': 'Make problems',
  '测一下': 'Quiz me',
  '错题解析': 'Mistake review',
  '核对答案': 'Check answer',
  '查笔记': 'Search Notes',
  '读笔记': 'Read Note',
  '生成练习': 'Generate Quiz',
  '公式验算': 'Math Verify',
  '出变式题、结合笔记出题或批改错题时使用：题干像老师口述，先查真实笔记再出题':
    'Used for variant problems, note-based quizzes, and grading mistakes: checks real notes first and writes natural teacher-style stems',
  '薄弱点': 'Weak spots',
  '写入笔记提纲': 'Write outline',
  '总结入库': 'Save summary',
  '梳理逻辑链': 'Trace logic chain',
  '读逻辑链': 'Read Logic Chain',
  '写提纲': 'Write Outline',
  '梳理本轮薄弱点、写学习提纲或总结入库前使用：先读真实逻辑链再落笔记，不编造节点':
    'Used before summarizing weak points or writing outlines: inspects the real logic chain first without inventing nodes',
  '公式': 'Formula',
  '推导': 'Derive',
  '证明': 'Proof',
  '积分': 'Integral',
  '导数': 'Derivative',
  '方程': 'Equation',
  '数学公式推导、证明或需要 SymPy 精确验算时使用':
    'Used for mathematical derivations, proofs, and exact SymPy verification',
  '画图': 'Draw diagram',
  '画一张': 'Sketch one',
  '画个图': 'Visual sketch',
  '白板': 'Whiteboard',
  '边讲边画': 'Draw as you explain',
  '步步拆解': 'Step breakdown',
  '边讲边画可翻页 SVG 互动白板、原理剖面图与可视化复述纠偏（关闭时零上下文开销）':
    'Draws paginated SVG whiteboards, schematic diagrams, and visual recall comparisons (zero overhead when off)',
  '代码': 'Code',
  '编程': 'Programming',
  '函数实现': 'Implementation',
  '报错': 'Debug error',
  '沙箱运行': 'Sandbox Run',
  '需要编写、排错或逐行讲源码时使用：先沙箱运行再解释':
    'Used for writing, debugging, or walking through source code: verifies in local sandbox before explaining',
  '考研': 'Grad Exam',
  '真题': 'Past paper',
  '考点': 'Key point',
  '過去問': 'Past exam',
  '明确要求按考研真题与考点风格出题或讲解时使用':
    'Used when exam-style problem breakdowns and high-yield rubric checklists are requested',
  '资料': 'Sources',
  '出处': 'Citations',
  '根据教材': 'Per textbook',
  '文献': 'Literature',
  '原文': 'Original text',
  '查知识库': 'Search Library',
  '要求严格依据教材、知识库或个人笔记并标注出处时使用':
    'Used when strict grounding in textbooks, libraries, or personal notes with citations is required',

  // === Settings: Tools & MCP ===
  '辅助工具权限与试运行': 'Tool Permissions & Dry-Run',
  '常用 10 项核心工具默认按严格参数运行，冷门工具与外部 MCP 工具按需解锁；只读检索支持自动并发提速。':
    '10 core tools run with strict schemas by default; niche and external MCP tools unlock on demand. Read-only searches run concurrently.',
  '支持接入标准 HTTP 或本地 Stdio MCP 服务；探测后的工具自动挂入按需发现池，不增加常驻开销':
    'Connect standard HTTP or local Stdio MCP servers; discovered tools join the on-demand pool with zero idle prompt cost.',
  '未接入': 'Not Connected',
  '知识库': 'Library',
  '询问': 'Ask',
  '禁止': 'Block',
  '试运行': 'Dry-Run',
  '内置工具': 'Built-in',
  '数学验算': 'Math Verify',
  '联网搜索': 'Web Search',
  '按需调度': 'On-Demand',
  '代码练习区': 'Code Pad',
  '练习与题库': 'Practice & Sets',
  '逻辑链画布': 'Logic Canvas',
  '目录索引': 'Index Builder',
  '符号数学': 'Symbolic Math',
  '跨科同构': 'Cross-Discipline',
  '闪卡导出': 'Flashcard Export',
  '在用户的笔记库中检索（全文 + 语义）。返回带编号的资料，回答时用 [n] 引用。':
    'Search the user\'s notes vault (full-text + semantic) and return numbered excerpts for [n] citations.',
  '读取一篇笔记的完整内容。': 'Read the full content of a note.',
  '在笔记库中新建一篇 Markdown 笔记。': 'Create a new Markdown note in the vault.',
  '用新内容覆盖一篇笔记。': 'Overwrite an existing note with updated content.',
  '在笔记末尾追加内容。': 'Append content to the end of a note.',
  '在知识库（教材、资料）中检索证据。返回带编号的资料，回答时用 [n] 引用。':
    'Search reference libraries (textbooks & guides) and return numbered evidence for [n] citations.',
  '查询知识网中的概念：摘要、掌握度、关联概念。':
    'Look up a concept in the knowledge graph: summary, mastery, and linked concepts.',
  '展开知识网中某概念的多跳邻居（用于寻找类比、前置知识）。':
    'Expand multi-hop neighbors of a concept to locate analogies and prerequisites.',
  '给出从已掌握知识到目标概念的学习路径。':
    'Compute a learning path from mastered concepts to a target concept.',
  '获取与某概念相关的错题（用于穿插讲解）。':
    'Retrieve past mistakes related to a concept for interleaved review.',
  '把超出本次学习范围的内容放入“停车场”（以后再学）。':
    'Park an out-of-scope concept into the Study Later queue.',
  '仅在用户明确要求调整今日学习计划时调用（不得擅自修改长期目标）：支持置顶主题、顺延任务、插入前置补漏、调整今日预算分钟数或放入稍后查抽屉。':
    'Adjust today\'s plan only when explicitly asked (never alters long-term goals): pin, defer, add prerequisite review, or change daily minutes.',
  '当学习者明确表达对某门学科的讲解偏好（例如“数学直接给定义再推导”“嵌入式先给寄存器和 C++ 代码”），或在多轮互动中表现出稳定偏好时，按学科记录或微调未锁定的讲解习惯。硬护栏：绝不修改用户已锁定(pinned)的习惯，单学科上限 4 条且自动去重。':
    'Record or refine unlocked per-subject teaching habits when clear preferences emerge (never alters locked habits; max 4 per subject).',
  '围绕概念生成练习题并暂存至草稿箱，等待学习者审阅确认后正式入题库。':
    'Generate practice questions for a concept and stage them in Drafts for user review.',
  '用 SymPy 精确计算 / 化简 / 求导 / 积分，或等价性核验。表达式使用 SymPy 语法。':
    'Compute, simplify, differentiate, integrate, or verify equivalence exactly with SymPy.',
  '判断两个数学表达式是否等价（SymPy）。': 'Check whether two mathematical expressions are equivalent using SymPy.',
  '多源联网搜索实时网页（默认免费多源并发可用，支持自建 SearXNG / Tavily、15 分钟缓存与域名筛选；需精读某条网页全文时再调 web_fetch）。':
    'Multi-source live web search (free default, optional SearXNG/Tavily, 15-min cache & domain filters; use web_fetch for full reading).',
  '抓取并提纯指定公网 URL 的正文为干净 Markdown（内置 SSRF 防护与 15 分钟缓存；传入 question 可定向提炼关键内容以节省上下文）。':
    'Fetch and extract clean Markdown from a public URL (SSRF-guarded, 15-min cache; optional question-focused distillation).',
  '开启一个独立的专家子会话（solver 解题 | researcher 检索深研 | critic 反例审视 | quizmaster 命题）处理子任务（最大深度 1），返回包含结论 / 依据 / 不确定处的结构化结果与子会话 ID。':
    'Spawn an isolated specialist sub-session (solver / researcher / critic / quizmaster, max depth 1) returning structured findings.',
  '列出用户的代码练习工作区文件、当前对话已上传的代码/文档附件以及最近笔记文件，帮助查看用户有哪些代码或文档可供阅读和修改。':
    'List code pad workspace files, uploaded chat attachments, and recent notes available for reading or editing.',
  '读取用户的代码文件、当前对话上传的附件或笔记（带行号），用于查看用户的练习代码、审阅定位 Bug 或配合讲解。':
    'Read workspace code, uploaded attachments, or notes with line numbers for review and debugging.',
  '在用户的代码练习工作区创建或修改代码文件，并返回修改前后 Diff 摘要，帮助用户修改练习代码或提供可运行的示例文件。':
    'Create or edit files in the Code Pad workspace and return a before/after diff summary.',
  '在本地安全沙箱中自动调用本机编译器运行检验 Python / C++17 / C11 / Java / JavaScript / TypeScript / C# / SQL / Rust / Go / Shell 代码（支持直接传 code 或指定练习工作区 file_path，以及 stdin 输入与测试用例）。':
    'Compile and run Python / C++17 / C11 / Java / JS / TS / C# / SQL / Rust / Go / Shell code in a local sandbox with optional stdin and tests.',
  '按需加载指定技能的完整教学细则（渐进披露）。仅在用户意图明确匹配技能目录中的某一项时调用。':
    'Load full instructions for a matched skill on demand (progressive disclosure).',
  '读取当前会话（或指定主题）的真实知识逻辑链节点、推导连线与未检验/薄弱点列表；总结薄弱点或基于逻辑链写笔记提纲前必须调用。':
    'Inspect real logic-chain nodes, derivation links, and weak points in the current session before summarizing or outlining.',
  '将已核实的逻辑链薄弱点或学习要点结构化写入 Markdown 笔记提纲（新建或追加）。':
    'Write verified logic-chain takeaways or weak spots into a structured Markdown note outline.',
  '延迟加载冷门扩展工具（联网搜索、笔记目录索引、泰勒级数、跨学科同构、闪卡导出、工作区读写、专家子会话等）。':
    'Unlock niche tools on demand (web search, vault index, Taylor series, analogies, flashcard export, workspace I/O, sub-sessions).',
  '检索知络资料广场中的开放题库、经典题型、竞赛题与开放讲义（只读查询，返回可下载包列表与许可证，不自动下载）。':
    'Search the KnowWeave Resource Store catalog (read-only; returns pack metadata and licenses without auto-installing).',
  '按溢写标识 (spill_id) 或会话日志定位符 (msg_id / call_id) 分段无损回读超长工具完整原始输出，避免重复调用写入类或高耗时工具。':
    'Read back paginated chunks of spilled long tool outputs by spill_id or call_id without re-running expensive tools.',
  '按 spill_id 与 offset/limit 分段无损读取落盘的超长工具原始输出。':
    'Read spilled tool outputs losslessly by spill_id and offset/limit.',
  '跨历史会话 FTS5 全文检索过往对话原文（类似 Hermes session_search），用于按需找回几周前讨论过的推导、反例或结论，避免把历史全塞进上下文。':
    'Full-text FTS5 search across past chat sessions to recall earlier derivations or counterexamples on demand.',
  '程序性记忆技能管理（对标 Hermes skill_manage）：在总结出可复用的解题套路、错因排查清单或专属教学流程后，自主 create / patch / archive / restore / list 个人技能（受单技能 2400 字硬上限与 14/30 天老化治理约束，内置技能受保护不可覆写）。':
    'Manage reusable personal skills (create / patch / archive / restore / list; capped at 2400 chars with aging governance; built-ins protected).',
  '列出当前已关联本地项目中的目录与源码文件（自动过滤 .git / node_modules / __pycache__ / build 等噪声目录），用于先摸清项目结构再动手讲解或修改。':
    'List directories and source files in the bound local project (auto-filters .git, node_modules, __pycache__, and build outputs).',
  '在当前已关联本地项目的源码中按关键词或正则表达式全局检索匹配行（返回文件路径与行号），用于快速定位函数、类、报错信息或配置项。':
    'Search bound project source code by keyword or regex, returning matching file paths and line numbers.',
  '按行号范围读取当前已关联本地项目中的源码或配置文件（带行号），用于逐行阅读、定位 Bug 或边改边教。':
    'Read a line range from a bound project source or config file with line numbers.',
  '在当前已关联本地项目中精准局部修改（传入 target 与 replacement）或新建/覆写文件（传入 content），自动保存可一键撤回的检查点并返回 Diff。修改前请先用 read_project_file 看清原文，务必通过 reason 讲清修改理由。':
    'Apply targeted edits or create/overwrite files in the bound project with automatic rollback checkpoints and diff previews.',
  '在当前已关联本地项目根目录执行编译、单测或静态检查命令（如 pytest / python / cmake / make / npm test / node / g++ / cargo check），用于验证刚修改的代码是否正确。':
    'Run allowlisted build, test, or lint commands (pytest, python, cmake, npm test, node, g++, cargo check) inside the bound project root.',
  '仅在 3 步及以上复杂多步骤学习或实战任务中维护会话级任务进度清单与当前焦点（1–2 步轻巧问答严禁调用，保持隐身零开销）。':
    'Maintain a session task plan checklist for complex multi-step tasks (3+ steps; unused for simple 1–2 step Q&A).',
  '提炼当前会话或指定主题的知识逻辑有向图（节点与因果推导连线），帮助学习者看清知识脉络。':
    'Extract a directed knowledge logic graph of concepts and causal links for the current session.',
  '扫描笔记库指定文件夹或主题，生成结构化学科目录索引页。':
    'Scan a vault folder or subject to generate a structured index note.',
  '使用 SymPy 对函数表达式做泰勒级数展开并输出标准 LaTeX。':
    'Compute Taylor series expansions using SymPy and format them in LaTeX.',
  '在知识网中查找与指定概念跨学科同构或共享底层思想的概念。':
    'Find cross-disciplinary concepts in the graph that share structural isomorphisms.',
  '读取当前 FSRS 复习卡片并格式化为 Anki TSV 预览。':
    'Read active FSRS flashcards and format an Anki-compatible TSV preview.',

  // === Settings: Hooks ===
  '自动化触发器（生命周期钩子）': 'Automation Triggers (Lifecycle Hooks)',
  '管理对话后自动写入记忆、术语防超纲校验及外部 Webhook 回调通知。':
    'Configure post-turn memory writes, terminology guardrails, and optional outbound webhooks.',
  '把本轮对话写入当前记忆策略': 'Ingest each turn into the active memory strategy',
  '首轮对话后自动生成会话标题': 'Auto-generate a chat title after the first turn',
  '导师模式：检测超出最近发展区的未学术语并放入停车场':
    'Tutor mode: detect unfamiliar out-of-scope terms and park them for later',
  '检查 [n] 引用是否越界或缺失': 'Verify [n] citations are valid and in range',
  '轻量规则抽检：排查审计腔、工单编号、空话与装饰符号噪声':
    'Lightweight style lint: catch robotic boilerplate, ticket numbers, and decorative clutter',
  '笔记保存后增量索引': 'Incrementally index notes after saving',
  '结束会话时生成总结草稿': 'Stage a summary note draft when ending a session',
  '记录到追踪日志': 'Record event into local trace log',

  // === Settings: Sync & Remote Terminal ===
  '多设备连接与同步': 'Multi-Device Pairing & Sync',
  '二维码常驻可扫，支持同时配对多台手机/平板或重装设备随时重扫接入（绝不同步 API 密钥）。':
    'Always-ready QR pairing for multiple phones/tablets or fresh reinstalls (API keys are never synced).',
  '无线通道已就绪 · 等手机连入': 'LAN Channel Ready · Waiting for Mobile',
  '◎ 刷新已配对的手机设备列表': '◎ Refresh Paired Devices',
  '现在还没有手机连进来。让你的手机和这台电脑连在同一个 Wi-Fi（或手机热点），打开手机知络的 连接电脑与同步 页搜一下这台电脑，或者直接扫下面的二维码、粘贴配对码就能连上。':
    'No mobile device paired yet. Connect your phone and PC to the same Wi-Fi (or hotspot), open Connect & Sync on mobile, or scan the QR code / paste the pairing code below.',
  '同 Wi-Fi mDNS 自动发现（就绪）': 'Same-Wi-Fi mDNS Auto-Discovery (Ready)',
  '开箱即处于安全配对态，无需数据线。首次扫码即完成':
    'Secure pairing is ready out of the box with no cables. Your first scan completes',
  'X25519 密钥协商': 'X25519 Key Exchange',
  '并签发持久设备令牌，后续同步与远控全部经':
    'and issues a persistent device token; all subsequent sync & remote actions travel inside',
  '防重放加密信封封装，界面与日志零明文内网地址暴露。':
    'replay-protected encrypted envelopes with zero plaintext LAN IPs in UI or logs.',
  '↻ 刷新验证码': '↻ Rotate PIN',
  '新设备要求验证码': 'Require PIN for new devices',
  '配对远程终端（Paired Remote Terminal）': 'Paired Remote Terminal',
  '配对就绪 · 零未授权访问': 'Pairing Ready · Zero Unauthorized Access',
  '白名单调参（外观/时长/切日）': 'Allowlisted Settings (UI / Minutes / Cutoff)',
  '防爆代码沙箱代跑': 'Hardened Code Sandbox Runner',
  '403 禁明文密钥/抹库/覆库/MCP/越界文件': '403 Blocks Keys / Wipe / Overwrite / MCP / Escapes',
  '离线双端做题、闪卡与行为事件自动无损取并集，手标掌握度按最新操作时间戳收敛，笔记并发修改自动留存同目录 .conflict 副本（零检索索引污染）；配对终端仅限白名单调参与防爆沙箱代跑，越权操作 100% 返回 403。':
    'Offline quizzes, flashcards, and events merge losslessly; manual mastery converges by latest timestamp; concurrent note edits preserve .conflict siblings (excluded from search). Remote terminal allows only whitelisted settings and sandbox runs (unauthorized actions return 403).',
  '1. 让手机和这台电脑连在同一个 Wi-Fi（或电脑连手机热点），在手机知络里搜一下这台电脑，或者扫上方二维码就能连上；':
    '1. Put phone and PC on the same Wi-Fi (or hotspot), then search or scan the QR code above in KnowWeave Mobile.',
  '2. 连上以后，这台电脑上的笔记、PDF 资料库、记忆和题库都能双向同步到手机，手机也能借这台电脑的编译器跑多语言代码（两边各自的模型密钥只存在本机，绝不同步外发）；':
    '2. Notes, PDFs, memory, and question sets sync two-way, and mobile can run multi-language code on your PC compiler (API keys always stay device-local).',
  '3. 要是手机搜不到这台电脑，看看电脑防火墙或代理软件有没有拦住局域网，或者直接复制上方配对码发到手机粘贴。':
    '3. If discovery fails, check firewall/VPN LAN rules or copy and paste the pairing code directly into mobile.',
  '笔记文档': 'Notes',
  '打开笔记库 →': 'Open Notes →',
  '学习记忆': 'Study Memory',
  '筛选记忆 →': 'Filter Memory →',
  '知识库资料': 'Reference Libraries',
  '浏览资料 →': 'Browse Libraries →',
  '计划、目标与题库': 'Plans, Goals & Sets',
  '打开学习计划与题库 →': 'Open Practice & Plans →',
  '对话记录': 'Chat History',
  '前往对话继续追问 →': 'Continue in Chat →',
  '学段与专业设置': 'Stage & Major',
  '未设置': 'Not Set',
  '点击查看/修改 →': 'View / Edit →',
  '同步完成后，电脑上的对话记录、学习计划、学段与专业设置、笔记、参考资料、记忆和题库都会完整同步到手机离线库，手机端的聊天、打卡、专业调整和笔记编辑下次同步时自动双向合回电脑。':
    'After syncing, chats, study plans, stage/major, notes, libraries, memory, and question sets stay available offline on mobile and merge two-way on the next sync.',
  '这台电脑的同步内容预览（点右侧载入后即可预览本机待同步内容）':
    'Sync Content Preview (click top-right to load local snapshot)',
  '还没有载入这台电脑的同步预览快照。点右上方的“载入本机最新数据”，就能在这里集中翻看这台电脑准备同步给手机的笔记、参考资料、记忆和题库。':
    'No local sync preview loaded yet. Click "Load Local Snapshot" above to inspect notes, libraries, memory, and sets queued for mobile.',
  '开启后首次配对的新手机需核对 6 位验证码（已授权手机持持久令牌不受影响）':
    'When enabled, first-time pairing requires the 6-digit PIN (already paired devices keep their tokens)',

  // === Settings: Runtime Stack & Diagnostics ===
  '多语言协同加速 · C++17 SIMD + C/Java 编译缓存 + SQLite MMAP + WASM + GLSL':
    'Polyglot Acceleration · C++17 SIMD + C/Java Compile Cache + SQLite MMAP + WASM + GLSL',
  '运行状态、诊断修复与调用追踪': 'Runtime Status, Diagnostics & Traces',
  'C++17 SIMD 向量检索核（已脱敏路径）': 'C++17 SIMD Vector Kernel (Sanitized Path)',
  '回退模式': 'Fallback Mode',
  '4000 × 256 维余弦检索：': '4000 × 256-dim cosine search:',
  'C++17 单趟 UTF-8 分词与预算核': 'C++17 Single-Pass UTF-8 Tokenizer',
  '64KB 双语+代码扫描：': '64KB bilingual + code scan:',
  '累计模型调度与估算费用': 'Total Model Calls & Estimated Cost',
  '六层多语言协同加速矩阵': '6-Layer Polyglot Acceleration Matrix',
  '语言与引擎层': 'Engine Layer',
  '承担的高频性能职责': 'Hot-Path Workload',
  '实测性能指标': 'Measured Benchmark',
  '状态': 'Status',
  '4路展开批量余弦检索 · 单趟 UTF-8 双语 Token 扫描 · PageRank 图扩散 · FSRS 衰减':
    '4-way unrolled cosine search · single-pass UTF-8 token scan · PageRank · FSRS decay',
  'C / C++ / Java / C# 编译产物增量缓存': 'C / C++ / Java / C# Incremental Compile Cache',
  '基于 SHA-256 源码指纹复用已编译二进制 (.exe / .class)，多组测试输入免重复编译秒级运行':
    'Reuses compiled binaries (.exe / .class) by SHA-256 source hash for instant multi-case runs',
  '热缓存运行 ~14 ms（较冷编译提速 60~85×）': 'Warm cache ~14 ms (60–85× faster than cold build)',
  '运行中': 'Active',
  'SQLite C 引擎 (WAL + 128MB MMAP + FTS5)': 'SQLite C Engine (WAL + 128MB MMAP + FTS5)',
  '内存映射零拷贝读取 · 32MB 页缓存 · Trigram 全文索引与向量二进制块':
    'Zero-copy mmap reads · 32MB page cache · Trigram FTS5 & binary vector blobs',
  'WAL 并发事务 + 128MB 内存映射': 'WAL concurrent writes + 128MB mmap',
  'WebAssembly + 零分配 TypedArray Worker': 'WebAssembly + Zero-Alloc TypedArray Worker',
  '浏览器离线线程 N-Body 斥力与弹簧物理布局（physics.wasm + 连续类型数组）':
    'Off-thread N-body repulsion & spring graph layout (physics.wasm + contiguous TypedArrays)',
  '主线程 0 阻塞 · 60fps 平滑缩放': 'Zero main-thread jank · 60fps smooth zoom',
  '多会话上下文编排 · 跨会话摘要蒸馏 · 长期记忆实验室 · 符号数学推演':
    'Multi-session orchestration · cross-chat distillation · V6 memory · SymPy math',
  '异步 SSE 流式低延迟调度': 'Async low-latency SSE streaming',
  'WebGL2 GLSL 300 es 着色器': 'WebGL2 GLSL 300 es Shaders',
  'GPU 硬件加速几何线稿底纹、圆反演网格与低功耗帧率自适应渲染':
    'GPU-accelerated geometric linework, circle-inversion grid & adaptive frame pacing',
  'GPU 片段着色器并行渲染': 'Parallel GPU fragment rendering',
  '类型': 'Type',
  '调用名称': 'Call Name',
  '输入': 'Input',
  '输出': 'Output',
  '估算费用': 'Est. Cost',
  '耗时': 'Latency',

  // === Content Store Chrome, Filters & Built-in Catalog ===
  '紧凑小窗': 'Mini Window',
  '公开网页/PDF 抽题': 'Web/PDF Extract',
  '网页/PDF抽题': 'Web/PDF Extract',
  '全学段': 'All Stages',
  '幼儿园': 'Pre-K',
  '小学': 'Primary',
  '初中': 'Middle School',
  '高中': 'High School',
  '大学': 'University',
  '竞赛': 'Contests',
  '语言与考证': 'Languages & Certs',
  '通用与职业': 'General & Career',
  '启蒙认知': 'Early Learning',
  '化学': 'Chemistry',
  '生物': 'Biology',
  '语文': 'Chinese Lit',
  '英语与外语': 'Languages',
  '历史': 'History',
  '地理': 'Geography',
  '政治': 'Civics',
  '计算机系统': 'Computer Systems',
  '数字电路': 'Digital Logic',
  '嵌入式': 'Embedded',
  '电子信息': 'Electronics',
  '经济与通识': 'Economics & Liberal Arts',
  '基础文献参考箱': 'Core Reference Box',
  '题型 / 标签': 'Type / Tag',
  '难度': 'Difficulty',
  '语言': 'Language',
  '许可证': 'License',
  '当前显示': 'Showing',
  '项': 'items',
  '开放题库': 'Open Quiz Bank',
  '经典': 'Classic',
  '附配图': 'Illustrated',
  '多语翻译': 'Translate',
  '自测问答': 'Self-Check Q&A',
  '无标准答案': 'Open-Ended',
  '编程练习': 'Coding Practice',
  '附测试用例': 'With Test Cases',
  '中文补充': 'CN Starter',
  '含解析': 'With Solutions',
  'PDF 练习册': 'PDF Worksheets',
  'PDF练习册': 'PDF Worksheets',
  '开放讲义': 'Open Guides',
  '开放教材': 'Open Textbook',
  '自动转Markdown': 'Auto Markdown',
  '学习路线': 'Roadmap',
  '中文起步': 'Starter Bank',
  '内置精选': 'Built-in Curated',
  '中文讲义': 'Study Guide',
  '经典知识点': 'Core Concepts',
  '初中核心': 'Middle School Core',
  '文献参考箱': 'Reference Box',
  '学术检索': 'Academic Search',
  '小学基础': 'Primary Core',
  '学前启蒙': 'Early Learning',
  '联网拉取': 'Online Fetch',
  '离线可用': 'Offline Ready',
  '词汇': 'Vocabulary',
  '高频考点': 'High-Yield',
  '高中基础': 'High School Core',
  '远程题库': 'Remote Bank',
  '人文基础': 'Humanities',
  '外部站点': 'External Site',
  '仅外链': 'Link Only',
  '外链直达': 'Direct Link',
  '外链': 'Link',
  '文献直达': 'Direct Ref',
  '动画图解': 'Animated Guide',
  '多学科': 'Multi-Subject',
  '名校公开课': 'OpenCourseWare',
  '人文社科': 'Humanities & Social Sci',
  '公版读物': 'Public Domain',
  '全学科': 'All Subjects',
  '官方公益': 'Public Education',
  '开放获取': 'Open Access',
  '经典典籍': 'Classic Texts',
  '考研大纲': 'Exam Syllabus',
  '开源导入': 'Open Import',
  '知络原创': 'KnowWeave Original',
  '原创': 'Original',
  '双语': 'Bilingual',
  '英文': 'English',
  '中文': 'Chinese',
  '日文': 'Japanese',
  '加入练习': 'Add to Practice',
  '加入知识库': 'Add to Library',
  '详情': 'Details',
  '未下载': 'Not Installed',
  '已下载': 'Installed',
  '下载导入中': 'Downloading',
  '下载导入中…': 'Downloading…',
  '重新下载导入': 'Re-download',
  '同步中…': 'Syncing…',
  '开放资料': 'Open Material',
  '打开紧凑悬浮小窗快速浏览与下载': 'Open compact floating window for quick browsing and installs',
  '从免登录公开教育网页或公开 PDF 合法抽题送入草稿箱':
    'Extract practice questions from public login-free pages or PDFs into Drafts',
  '跨包按学科、难度、题型挑题合成一份题库': 'Mix questions across packs by subject, difficulty, and type',
  '配置远程目录索引 JSON 地址以扩展商城': 'Configure remote catalog index JSON URLs to extend the store',
  '随软件预置在本地，断网也可立即导入': 'Bundled locally for instant offline import',
  '点击查看详情、许可证与样例预览': 'Click to view details, license & sample preview',
  '支持跟随偏好语言或任意自定义目标语言翻译': 'Translate into your UI language or any custom target language',
  '点击后从开放源站实时拉取': 'Fetches live from the open upstream source when clicked',
  '展开完整资料商城（支持全学段与多维筛选）': 'Expand full Resource Store with multi-dimensional filters',
  '免登录公开网页或公开 PDF 抽题入草稿箱': 'Extract questions from public pages or PDFs into Drafts',
  '跨包按学科/题型/难度挑题': 'Mix questions across packs by subject/type/difficulty',
  '配置远程目录地址': 'Configure remote catalog URLs',
  '搜全学段题库、文献参考箱或讲义…': 'Search packs, reference boxes, or guides…',
  '当前筛选条件下没有匹配的资源包': 'No packs match your current filters',
  '可以重置筛选看看更多学科，或者点上方 + 导入我的题库/资料 直接导入本地文件。':
    'Reset filters to browse more subjects, or click "+ Import Own Pack" above to add local files.',
  '查看全部开放资源': 'View All Open Resources',
  '正在加载资料商城目录…': 'Loading Resource Store catalog…',

  // === Built-in Content Store Pack Titles, Descriptions & Attributions ===
  '数电经典题型：Kuphaldt Socratic 数字电路练习（155 题，英文原题，带答案与教师备注）':
    'Digital Logic Classics: Kuphaldt Socratic Electronics (155 Qs, English, Answers & Notes)',
  'Tony Kuphaldt《Socratic Electronics》经典数电题集，覆盖逻辑门、布尔代数、锁存器/触发器、时序图与计数器，含 155 题答案、教师注释及 226 张电路图。':
    'Classic digital circuits set from Tony Kuphaldt\'s Socratic Electronics covering logic gates, Boolean algebra, flip-flops, timing diagrams, and counters (155 answers + 226 diagrams).',
  '竞赛题：JOI 日本信息学奥赛 预选赛编程题（101 题，2006–2022，日文原题）':
    'Contest: JOI Japanese Olympiad in Informatics Qualifiers (101 Problems, 2006–2022)',
  '日本信息学奥赛（JOI）2006–2022 预选赛真实竞赛编程题，完整保留输入输出样例与 65 张原题图，附 AtCoder 评测直达链接。':
    'Real JOI 2006–2022 preliminary programming problems with I/O samples, 65 figures, and AtCoder judge links.',
  '数字逻辑中文选择题（80 题，带答案）': 'Digital Logic Multiple-Choice Bank (80 Qs, with Answers)',
  '面向数字逻辑课程的 80 道中文选择题，涵盖数制编码、卡诺图、组合与时序逻辑，附标准答案与 13 张矢量电路图。':
    '80 digital logic multiple-choice questions covering number systems, K-maps, combinational & sequential logic, with 13 SVG diagrams.',
  '嵌入式自测问答题（49 题，英文，源站无答案）': 'Embedded Systems Self-Check Q&A (49 Qs, English, Open-Ended)',
  '嵌入式系统自测简答题 49 道（英文原题），覆盖单片机基础、外设、总线与实时系统概念，适合口头自查或让导师追问。':
    '49 English short-answer questions on MCU fundamentals, peripherals, buses, and RTOS concepts — ideal for self-quizzing or Socratic drills.',
  '经典编程练习：Exercism（34 题：进制转换、栈、链表、二分、二叉树、循环队列、背包等，英文，附标准测试用例）':
    'Classic Coding Drills: Exercism (34 Problems with Canonical Test Cases)',
  'Exercism 开源题库精选 34 道经典编程题（进制转换、栈、链表、二分查找、二叉树、循环队列、找零与背包 DP 等），附标准 canonical-data 测试用例。':
    '34 curated open-source Exercism coding tasks (stacks, linked lists, binary search, trees, ring buffers, DP) with canonical test data.',
  '原创中文题：数字电路 + STM32/总线/中断（16 题）': 'Starter Set: Digital Logic + STM32 / Bus / Interrupts (16 Qs)',
  '知络整理的 16 道中文嵌入式起步补充题，覆盖数字电路基础、STM32 GPIO、中断优先级与 I2C/SPI 总线。':
    '16 curated embedded starter questions covering digital logic basics, STM32 GPIO, interrupt priority, and I2C/SPI buses.',
  '原创中文题：数据结构与算法（16 题）': 'Starter Set: Data Structures & Algorithms (16 Qs)',
  '知络整理的 16 道中文数据结构与算法起步题，覆盖栈队列、树与二叉树、图遍历与二分边界。':
    '16 curated DSA starter questions covering stacks, queues, trees, graph traversal, and binary search boundaries.',
  'Kuphaldt 数字电路练习册 PDF 5 份（逻辑门、布尔代数、二进制、触发器、计数器）':
    'Kuphaldt Digital Logic PDF Worksheets (5 Sets: Gates, Boolean, Binary, Flip-Flops, Counters)',
  'Tony Kuphaldt 数字电路 PDF 练习册 5 份（逻辑门、布尔代数、二进制、触发器、计数器），带完整答案与图示，导入时自动按页抽取进知识库。':
    '5 illustrated PDF worksheets by Tony Kuphaldt with full answers; auto-extracted page by page into your Reference Library.',
  'Wikibooks 数据结构 / 嵌入式 5 页（wikitext 源码）': 'Wikibooks Data Structures & Embedded (5 Guides)',
  '英文 Wikibooks 数据结构（链表/栈队列/树）与嵌入式中断专题 5 篇原文，导入时自动转换为干净 Markdown 写入知识库。':
    '5 English Wikibooks chapters on data structures and embedded interrupts, auto-converted to clean Markdown on import.',
  '中文数字逻辑学习资料：7 章 + Verilog 附录 + 术语表 + 56 张配图':
    'Digital Logic Study Guide: 7 Chapters + Verilog Appendix + Glossary + 56 Figures',
  '中文数字逻辑系统讲义，含 7 章正文、8 篇模块笔记、Verilog 附录、278 条术语表与 56 张 SVG 原理图，可直接导入知识库检索。':
    'Comprehensive 7-chapter digital logic guide with Verilog appendix, 278-term glossary, and 56 SVG schematics.',
  '英文嵌入式学习路线 10 个模块 + 术语表': 'Embedded Systems Roadmap: 10 Modules + Glossary (English)',
  '英文嵌入式系统学习路线 10 大模块与完整术语表，从电子基础、C 语言到 STM32 与 RTOS 分步展开。':
    '10-module English embedded engineering roadmap from electronics & C to STM32 and RTOS with a full glossary.',
  '数字逻辑与嵌入式基础题库': 'Digital Logic & Embedded Fundamentals Bank',
  '数据结构与算法核心题库': 'Data Structures & Algorithms Core Bank',
  'Python 编程与 SQL 数据查询题库': 'Python & SQL Queries Bank',
  '操作系统与计算机网络题库': 'OS & Computer Networks Bank',
  '高等数学与微积分基础题库': 'Calculus & Advanced Math Bank',
  '初中经典学科纲要：函数几何全等、力学电学与化学方程式':
    'Middle School Core Compendium: Algebra, Geometry, Physics & Chemistry',
  '覆盖初中 7–9 年级数学（一次/二次函数、全等与相似三角形）、物理（牛顿第一定律、压强浮力、欧姆定律）与化学（质量守恒与酸碱盐）的核心定理离线速查包。':
    'Offline Grade 7–9 reference pack covering linear/quadratic functions, triangle congruence, Newton\'s laws, Ohm\'s law, and chemical equations.',
  '基础文献参考箱：学术论文精读法、SPDX 开放协议与引用规范手册':
    'Core Reference Box: 3-Pass Paper Reading, SPDX Licenses & Citation Handbook',
  '知络内置基础文献参考箱离线入门手册，涵盖三遍论文阅读法（Keshav 3-Pass）、arXiv / PubMed Central / DOAJ 检索策略、BibTeX 引文格式与开源内容 SPDX 许可对照表。':
    'Built-in offline guide to Keshav\'s 3-Pass paper reading method, arXiv/PMC/DOAJ search strategies, BibTeX citations, and SPDX licenses.',
  '小学核心知识点梳理：四则运算巧算、分数几何与阅读表达':
    'Primary School Core Guide: Arithmetic, Fractions, Geometry & Reading',
  '面向小学 1–6 年级的离线基础知识点讲义包，串联运算律、分数小数互化、平面图形面积推导及记叙文六要素方法，可一键导入参考资料库随时检索。':
    'Offline Grade 1–6 study pack covering arithmetic properties, fractions/decimals, plane area formulas, and reading comprehension.',
  '幼儿园启蒙认知：数感图形、四季自然与语言韵律卡片包':
    'Early Learning Pack: Number Sense, Shapes, Seasons & Rhythm Cards',
  '面向 3–6 岁学前儿童的离线启蒙知识点卡片集，涵盖 10 以内数感与几何图形观察、植物与天气自然认知、拼音声韵与生活好习惯亲子互动引导。':
    'Offline ages 3–6 interactive discovery cards for early counting, shapes, nature/seasons, and phonics.',
  '大学英语六级（CET-6）高频核心词汇练习包（80 题）': 'CET-6 High-Frequency Vocabulary Pack (80 Qs)',
  '源自 MIT 开源项目 Qwerty Learner 的 CET-6 核心词表，联网拉取后自动生成 80 道中英释义选择题。':
    'Derived from MIT-licensed Qwerty Learner CET-6 wordlists; builds 80 bilingual vocabulary multiple-choice drills.',
  '大学英语四级 / 考研核心高频词汇练习包（中英释义抽测）': 'CET-4 / Exam High-Frequency Vocabulary Pack (80 Qs)',
  '源自 MIT 开源项目 Qwerty Learner 的大学英语四级高频词表，联网拉取后自动生成 80 道中英释义选择题，适合随时刷词与间隔复习。':
    'Derived from MIT-licensed Qwerty Learner CET-4 wordlists; builds 80 vocabulary drills for spaced review.',
  '考研英语高频核心词汇练习包（80 题中英释义抽测）': 'Grad-Exam High-Frequency Vocabulary Pack (80 Qs)',
  '源自 MIT 开源项目 Qwerty Learner 的考研核心词表，联网拉取后自动生成 80 道中英释义选择题，保留 MIT 署名与许可。':
    'Derived from MIT-licensed Qwerty Learner grad-exam wordlists; generates 80 bilingual vocabulary questions.',
  '高中英语 3500 核心词汇抽测包（80 题）': 'High School 3500 Core Vocabulary Pack (80 Qs)',
  '源自 MIT 开源项目 Qwerty Learner 的高中英语 3500 核心词表，适合高中与英语基础巩固。':
    'Derived from MIT-licensed Qwerty Learner 3500 high-school wordlist for foundational English drills.',
  'Open Quiz Commons：SQL 查询、连接与分组聚合选择题（58 题）':
    'Open Quiz Commons: SQL Queries, Joins & Aggregations (58 Qs)',
  'CC BY-SA 4.0 开放数据库选择题集，覆盖 SELECT/WHERE 过滤、多表 JOIN、GROUP BY 聚合与子查询/CTE，支持一键拉取入库与多语翻译。':
    'CC BY-SA 4.0 SQL question bank covering SELECT/WHERE, multi-table JOINs, GROUP BY, and CTEs.',
  'Open Quiz Commons：Python 与编程基础英文选择题': 'Open Quiz Commons: Python & Programming Basics (English)',
  '社区开放选择题集（CC BY-SA 4.0），联网拉取原始 JSON 题目直接导入练习题库，适合检验语法细节与执行结果判断。':
    'Community CC BY-SA 4.0 Python quiz bank fetched from upstream JSON to sharpen syntax and output tracing.',
  'Open Quiz Commons：机器学习与神经网络基础选择题（48 题）':
    'Open Quiz Commons: Machine Learning & Neural Networks (48 Qs)',
  'CC BY-SA 4.0 开放人工智能基础选择题集，涵盖监督/无监督学习、模型评估指标、神经网络与 scikit-learn 实践。':
    'CC BY-SA 4.0 ML fundamentals bank covering supervised/unsupervised learning, metrics, neural nets, and scikit-learn.',
  'Open Quiz Commons：Rust 所有权、Trait 与并发选择题（45 题）':
    'Open Quiz Commons: Rust Ownership, Traits & Concurrency (45 Qs)',
  'CC BY-SA 4.0 开放系统编程选择题集，覆盖 Rust 所有权与借用检查、Trait 泛型、错误处理与异步并发。':
    'CC BY-SA 4.0 Rust bank covering ownership/borrowing, generics & traits, error handling, and async concurrency.',
  'Open Quiz Commons：JavaScript 函数式、面向对象与设计模式（28 题）':
    'Open Quiz Commons: JavaScript Functional, OOP & Patterns (28 Qs)',
  'CC BY-SA 4.0 开放前端与脚本语言选择题集，涵盖高阶函数、原型链、常用设计模式与性能优化。':
    'CC BY-SA 4.0 JavaScript bank covering higher-order functions, prototypes, design patterns, and performance.',
  'OI-Wiki 数学专题：数论、排列组合与线性代数矩阵':
    'OI-Wiki Math: Number Theory, Combinatorics & Matrix Algebra',
  '覆盖高中竞赛与大学离散数学常用的最大公约数、素数筛法、排列组合、概率期望与矩阵快速幂 5 篇中文讲义。':
    '5 competitive-math guides covering GCD, prime sieves, combinatorics, probability, and matrix exponentiation.',
  'OI-Wiki 算法精讲：动态规划核心专题（背包 / 区间 / 树形 DP）':
    'OI-Wiki Algorithms: Dynamic Programming (Knapsack / Interval / Tree DP)',
  '联网拉取 OI-Wiki 动态规划 5 篇经典中文讲义，系统覆盖状态定义、转移方程、背包九讲基础、区间 DP 与树形 DP。':
    '5 classic OI-Wiki DP guides covering state transitions, knapsack variants, interval DP, and tree DP.',
  'OI-Wiki 算法精讲：图论基础、最短路与最小生成树':
    'OI-Wiki Algorithms: Graph Basics, Shortest Paths & MST',
  '来自开放竞赛百科 OI-Wiki 的 5 篇核心图论中文讲义（图论基础、拓扑排序、最短路、最小生成树、最近公共祖先），联网拉取 Markdown 并直接导入知识库。':
    '5 core OI-Wiki graph guides (basics, topological sort, shortest paths, MST, LCA) imported directly as Markdown.',
  '中文维基教科书：初中数学代数与平面几何开放讲义': 'Wikibooks: Middle School Algebra & Plane Geometry',
  '面向初中阶段的开放数学讲义（整式分式、方程与不等式、平面几何基础），遵循 CC BY-SA 4.0，一键拉取入参考资料库。':
    'Open CC BY-SA 4.0 middle school math guides on polynomials, equations, inequalities, and plane geometry.',
  '中文维基教科书：文言文常考虚词与中外历史脉络讲义': 'Wikibooks: Classical Literature & World History Guides',
  '面向初中与高中阶段的人文开放读本（文言文阅读方法、中国近代史与世界史脉络），按 CC BY-SA 4.0 许可拉取入库。':
    'Open CC BY-SA 4.0 secondary humanities guides covering classical reading strategies and modern/world history.',
  '中文维基教科书：高中化学元素周期律、化学键与平衡讲义': 'Wikibooks: High School Chemistry (Periodic Law & Equilibrium)',
  '面向高中生的中文化学开放讲义（物质的量、氧化还原、元素周期律与化学平衡），遵循 CC BY-SA 4.0，一键拉取入库。':
    'Open CC BY-SA 4.0 high school chemistry guides on stoichiometry, redox, periodic trends, and chemical equilibrium.',
  '中文维基教科书：高中数学函数、三角与解析几何讲义': 'Wikibooks: High School Math (Functions, Trig & Conics)',
  '面向高中生的中文开放数学讲义（集合与函数、三角函数、数列与圆锥曲线），联网拉取后自动清洗格式写入知识库。':
    'Open CC BY-SA 4.0 high school math guides on sets, functions, trigonometry, sequences, and conic sections.',
  '中文维基教科书：高中物理力学、能量与电磁学讲义': 'Wikibooks: High School Physics (Mechanics & Electromagnetism)',
  '按 CC BY-SA 4.0 协议开放的中文高中物理专题页面（牛顿运动定律、动量与能量、电场、磁场），联网拉取后自动转为 Markdown 导入知识库。':
    'Open CC BY-SA 4.0 high school physics guides on Newton\'s laws, energy/momentum, and electric/magnetic fields.',
  '中文维基教科书：高中生物细胞结构与遗传规律讲义': 'Wikibooks: High School Biology (Cells & Genetics)',
  '涵盖细胞代谢、有丝与减数分裂及孟德尔遗传定律的高中生物开放中文资料（CC BY-SA 4.0），支持直接拉取导入知识库。':
    'Open CC BY-SA 4.0 high school biology guides on cell metabolism, mitosis/meiosis, and Mendelian genetics.',
  'AtCoder 编程竞赛题库（ABC / ARC / AGC）': 'AtCoder Competitive Programming Archive (ABC / ARC / AGC)',
  '日本高质量算法竞赛平台，每周举办 Beginner / Regular / Grand Contest，题目思维密度高；除 JOI 开放题包外，其余场次受版权保护仅支持外链跳转。':
    'High-signal Japanese algorithm contest platform hosting weekly ABC/ARC/AGC rounds (link-only due to copyright).',
  'Codeforces 国际算法竞赛题库': 'Codeforces Global Algorithm Problemset',
  '全球覆盖面最广的算法竞赛题库与评分阶梯（Div.1–Div.4），支持按难度分值与算法标签选题；因网站材料禁止商业再分发，仅提供外链直达。':
    'Wide-coverage competitive programming archive rated across Div.1–Div.4 by difficulty and tags (link-only).',
  'Hello 算法（动画图解数据结构与算法开源书）': 'Hello Algo (Animated Open-Source DSA Book)',
  '广受好评的中文数据结构与算法动画图解教程，配有多语言可运行代码；因采用 CC BY-NC-SA 4.0 非商用限制，此处提供官网直达入口。':
    'Acclaimed animated DSA handbook with multi-language runnable code (direct link under CC BY-NC-SA 4.0).',
  'LibreTexts 多学科开放教科书总库（数理化生·工程·地学）': 'LibreTexts Open Textbook Libraries (STEM & Humanities)',
  '美国高校共建的开放教科书平台，细分数学、物理、化学、生物、工程、地理与人文子库，提供按章节阅读与官方导出。':
    'University-led open textbook network spanning math, physics, chemistry, biology, engineering, and humanities.',
  'MIT OpenCourseWare（麻省理工开放课程与讲义习题）': 'MIT OpenCourseWare (Lectures, Notes & Problem Sets)',
  'MIT 官方公开的 2500+ 门课程讲义、作业题与实验资料，覆盖线性代数（18.06）、电路（6.002）、算法导论（6.006）等世界经典课程。':
    '2,500+ official MIT courses with lecture notes and problem sets including 18.06, 6.002, and 6.006.',
  'OpenStax《Calculus Volume 1–3》微积分开放教材（官网免费阅读/PDF）':
    'OpenStax Calculus Volumes 1–3 (Free Web & PDF)',
  '莱斯大学 OpenStax 出品的同行评审大学微积分全三册教材与课后习题，官方免费提供网页版与高清 PDF 下载。':
    'Peer-reviewed 3-volume university calculus textbooks and exercises published free by OpenStax, Rice University.',
  'OpenStax《Chemistry 2e & Biology 2e》化学与生物开放教材': 'OpenStax Chemistry 2e & Biology 2e Textbooks',
  '涵盖普通化学（原子结构、化学键、热力学、平衡）与普通生物学（细胞、遗传、进化、生态）的权威开放教材与随堂练习。':
    'Peer-reviewed open textbooks covering general chemistry and general biology with end-of-chapter exercises.',
  'OpenStax《University Physics Volume 1–3》大学物理开放教材': 'OpenStax University Physics Volumes 1–3',
  '覆盖经典力学、热学、电磁学、光学与近代物理的英文开放教材，含大量例题与概念思考题，官网免费获取 PDF。':
    '3-volume open physics series spanning mechanics, thermodynamics, electromagnetism, optics, and modern physics.',
  'OpenStax《World History & Principles of Economics》世界史与经济学教材':
    'OpenStax World History & Principles of Economics',
  '涵盖古代至当代世界史、微观与宏观经济学原理的免费开放教材，适合人文社科与经管通识学习。':
    'Open textbooks covering world history alongside micro- and macroeconomic principles.',
  '启蒙绘本与公版儿童读物开放书库（Kindergarten / Primary）':
    'Public Domain Children\'s Bookshelf (Pre-K / Primary)',
  '精选公版经典童话、寓言与自然启蒙图文读物开放目录，适合幼儿园与小学低年级亲子共读，无登录门槛直接访问。':
    'Curated public-domain fables, illustrated classics, and nature stories for Pre-K and early primary readers.',
  '国家中小学智慧教育平台（小学 / Middle School / 高中全学科官方资源）':
    'National Smart Education Platform (K–12 Official Public Courses)',
  '国家中小学智慧教育平台（小学 / 初中 / 高中全学科官方资源）':
    'National Smart Education Platform (K–12 Official Public Courses)',
  '教育部主办的公益学习平台，覆盖小学至高中全学段语文、数学、英语、物理、化学、生物、历史、地理、政治同步课程与电子教材。':
    'Public K–12 education portal offering synchronized lessons and official textbooks across all school subjects.',
  '基础文献参考箱 · DOAJ 开放获取同行评审期刊总目录':
    'Reference Box · DOAJ Open-Access Peer-Reviewed Journals',
  '覆盖自然科学、工程、人文与社科的独立同行评审开放获取期刊检索目录，全部条目公开免付费墙访问。':
    'Independent directory of peer-reviewed open-access journals across sciences, engineering, and humanities.',
  '基础文献参考箱 · PubMed Central (PMC) 生命科学与医学开放文献库':
    'Reference Box · PubMed Central (PMC) Life Sciences Archive',
  '美国国立医学图书馆（NLM/NIH）维护的生物医学与生命科学全文开放获取文献库，支持免费阅读全文与公开许可子集检索。':
    'Full-text biomedical and life sciences open-access archive maintained by NLM / NIH.',
  '基础文献参考箱 · arXiv 开放预印本库（数学 / 物理 / 计算机 / AI）':
    'Reference Box · arXiv Open Preprints (Math / Physics / CS / AI)',
  '康奈尔大学维护的全球开放获取科研预印本总库，提供全部公开 PDF 与源码直达，适合大学、考研与竞赛阶段追踪经典基础文献。':
    'Global open-access research preprint archive hosted by Cornell University with direct PDF & source access.',
  '基础文献参考箱 · 维基文库（公版古籍、科学原著与经典文献）':
    'Reference Box · Wikisource (Public-Domain Classics & Primary Texts)',
  '收录经校对的公版经典文献、历史典籍、古代诗文与科学经典原著，支持免登录在线阅读与合规引用。':
    'Proofread public-domain primary texts, historical archives, and classic scientific works for open reading.',
  '洛谷 Luogu（中文算法与信息学竞赛题库）': 'Luogu (Algorithm & Informatics Olympiad Portal)',
  '国内主流信息学奥赛（CSP-J/S、NOIP、省选）与算法刷题社区，含官方题单与在线评测；受用户协议限制仅支持跳转原站练习，不缓存题面。':
    'Popular informatics olympiad & algorithm training portal with curated lists and online judge (link-only).',
  '计算机学科专业基础（408）考研复习大纲与社区指引': 'CS 408 Graduate Exam Syllabus & Community Guide',
  '面向 408 考研四科（数据结构、组成原理、操作系统、计算机网络）的公开知识大纲索引；真题试卷涉及版权，知络不收录或搬运原卷，仅提供公开指引链接。':
    'Public syllabus index for DS, Computer Org, OS, and Networks (copyrighted exam papers are never mirrored).',

  // === Store Licenses & Attributions ===
  '知络种子内容包': 'KnowWeave Seed Pack',
  '知络 KnowWeave 内置题库': 'KnowWeave Built-in Bank',
  '知络 KnowWeave 内置知识库': 'KnowWeave Built-in Library',
  '知络 KnowWeave 中学学科组': 'KnowWeave Secondary Curriculum',
  '知络 KnowWeave 文献参考组': 'KnowWeave Reference Group',
  '知络 KnowWeave 基础教育整理': 'KnowWeave Primary Curriculum',
  '知络 KnowWeave 启蒙课程组': 'KnowWeave Early Learning',
  'JOI（日本情報オリンピック）/ joi-md': 'JOI (Japanese Olympiad in Informatics) / joi-md',
  'dsh-digital-logic-lectern（刘柏铭 等）': 'dsh-digital-logic-lectern Contributors',
  'OI-Wiki 贡献者（CC BY-SA 4.0 + SATA）': 'OI-Wiki Contributors (CC BY-SA 4.0 + SATA)',
  '中文维基教科书贡献者 (zh.wikibooks.org)': 'Wikibooks Contributors (zh.wikibooks.org)',
  '维基文库贡献者 (zh.wikisource.org)': 'Wikisource Contributors (zh.wikisource.org)',
  'krahets / Hello 算法': 'krahets / Hello Algo',
  '国家中小学智慧教育平台': 'National Smart Education Platform',
  '洛谷 Luogu': 'Luogu',
  '公开考研大纲索引': 'Public Grad-Exam Syllabus Index',
  '原创（知络内容整理）': 'Original (KnowWeave Curated)',
  '原创（知络内置起步题库）': 'Original (KnowWeave Starter Bank)',
  '原创（知络内置精选讲义）': 'Original (KnowWeave Curated Guide)',
  'CC BY-SA 4.0（与 GFDL 双许可）': 'CC BY-SA 4.0 (Dual-licensed with GFDL)',
  'CC BY 4.0（知络原创初中核心纲要）': 'CC BY 4.0 (KnowWeave Middle School Core)',
  'CC BY 4.0（知络原创小学知识点）': 'CC BY 4.0 (KnowWeave Primary Core)',
  'CC BY 4.0（知络原创启蒙整理）': 'CC BY 4.0 (KnowWeave Early Learning)',
  '仅外链（权利归 AtCoder / 出题方；JOI 题包已按 CC BY-SA 4.0 单独收录）':
    'Link Only (Rights belong to AtCoder/authors; JOI pack separately licensed CC BY-SA 4.0)',
  '仅外链（网站条款禁止再分发）': 'Link Only (Site terms prohibit redistribution)',
  'CC BY-NC-SA 4.0（非商业限制，外链直达官网）': 'CC BY-NC-SA 4.0 (Non-commercial; direct link)',
  'CC BY / CC BY-NC-SA（各章节许可不同，跳转官网阅读）': 'CC BY / CC BY-NC-SA (Per-chapter license; view on site)',
  'CC BY-NC-SA 4.0（外链官网阅读）': 'CC BY-NC-SA 4.0 (View on official site)',
  'CC BY-NC-SA 4.0（跳转 OpenStax 官网下载）': 'CC BY-NC-SA 4.0 (Download on OpenStax)',
  'CC BY 4.0（跳转 OpenStax 官网下载）': 'CC BY 4.0 (Download on OpenStax)',
  'Public Domain（公版开放读物，跳转官网浏览）': 'Public Domain (Open reading on official site)',
  '仅外链（官方公益平台，跳转官网浏览）': 'Link Only (Official public portal)',
  'CC BY / Open Access（外链官网检索）': 'CC BY / Open Access (Search on official site)',
  'Open Access / CC BY（遵循各期刊开放获取条款，外链官网查阅）':
    'Open Access / CC BY (Per-journal open-access terms; view on site)',
  'Open Access / CC BY（各篇论文遵循作者指定许可，外链官网查阅）':
    'Open Access / CC BY (Per-paper author license; view on site)',
  'Public Domain / CC BY-SA 4.0（外链官网阅读）': 'Public Domain / CC BY-SA 4.0 (Read on official site)',
  '仅外链（用户协议限个人非商业使用，不允许再分发题目）':
    'Link Only (Personal non-commercial use only; no redistribution)',
  '仅外链（试卷版权归属原命题机构，绝不搬运真题原卷）':
    'Link Only (Copyright belongs to exam boards; papers are never mirrored)',
  '知络预置的本地 Markdown 核心讲义合集，覆盖图论最短路、动态规划、离散数学、操作系统、B+树数据库、TCP/IP、数电与数学建模，完全离线秒导。':
    'Pre-installed local Markdown lecture bundle covering graph shortest paths, DP, discrete math, OS, B+ tree DB, TCP/IP, digital logic, and mathematical modeling — instant offline import.',
  '多源开放许可': 'Multi-source Open License',
  '多源开放许可（含 CC BY-SA 4.0 / CC BY-NC-SA 4.0 / GFDL 等，详见各文档头声明，仅限个人学习非商用）':
    'Multi-source Open License (CC BY-SA 4.0 / CC BY-NC-SA 4.0 / GFDL; see per-doc headers, personal non-commercial use)',
  '各篇讲义遵循原作者与原项目许可协议（含 OI-Wiki、Hello 算法、Datawhale 等，署名与条款详见每篇文档头部元数据）':
    'Each lecture follows its original author & project license (OI-Wiki, Hello Algo, Datawhale, etc.; see per-doc header metadata)',
};

export const EXTRA_PATTERN_RULES = [
  // Calendar & date cells
  [/^(\d{4})年(\d{1,2})月\s*·\s*活跃\s*(\d+)\s*天$/, (_, y, m, d) => `${y}-${String(m).padStart(2, '0')} · ${d} active day(s)`, (_, y, m, d) => `${y}年${m}月 · 学習 ${d}日`],
  [/^活跃\s*(\d+)\s*天$/, (_, d) => `${d} active day(s)`, (_, d) => `学習 ${d}日`],
  [/^(\d{4})年(\d{1,2})月日历$/, (_, y, m) => `${y}-${String(m).padStart(2, '0')} Calendar`, (_, y, m) => `${y}年${m}月カレンダー`],
  [/^(\d{4}-\d{2})\s*·\s*活跃\s*(\d+)\s*天$/, (_, ym, d) => `${ym} · ${d} active day(s)`, (_, ym, d) => `${ym} · 学習 ${d}日`],
  [/^(\d{4}-\d{2}-\d{2})\s*·\s*点击查看当日记录$/, (_, d) => `${d} · Click to view daily log`, (_, d) => `${d} · クリックして記録を表示`],
  [/^(\d{4}-\d{2}-\d{2})\s*·\s*学习\s*(\d+)\s*分钟（点击查看当日详情）$/, (_, d, m) => `${d} · Studied ${m} min (click for details)`, (_, d, m) => `${d} · ${m}分学習（詳細を表示）`],

  // Today / Practice / Graph / Notes populated patterns
  [/^今日已学\s*(\d+)\s*分钟$/, (_, m) => `Studied ${m} min today`, (_, m) => `本日 ${m}分学習`],
  [/^前置补漏：(.+)$/, (_, c) => `Prereq Gap: ${c}`, (_, c) => `前提補強：${c}`],
  [/^学(.+?)前建议先补\s*·\s*掌握度\s*(\d+)%(?:\s*·\s*(.+))?$/, (_, c, p, extra) => `Review before ${c} · Mastery ${p}%${extra ? ` · ${extra}` : ''}`, (_, c, p, extra) => `${c}の前に補強推奨 · 習得度 ${p}%${extra ? ` · ${extra}` : ''}`],
  [/^重做\s*(\d+)\s*道错题$/, (_, n) => `Redo ${n} mistake(s)`, (_, n) => `間違い ${n}問を復習`],
  [/^练习\s*(\d+)\s*道题$/, (_, n) => `Practice ${n} question(s)`, (_, n) => `${n}問を演習`],
  [/^巩固在学概念：(.+)$/, (_, c) => `Reinforce concept: ${c}`, (_, c) => `学習中の概念を定着：${c}`],
  [/^错因：(.+?)；连对\s*(\d+)\s*次就过关$/, (_, cause, n) => `Cause: ${cause}; ${n} correct in a row to clear`, (_, cause, n) => `原因：${cause}；${n}回連続正解で定着`],
  [/^当前锚点：(.+)$/, (_, c) => `Current Anchor: ${c}`, (_, c) => `現在の起点：${c}`],
  [/^已稳\s*(\d+)%$/, (_, p) => `Solid ${p}%`, (_, p) => `定着 ${p}%`],
  [/^前置红区\s*(\d+)%$/, (_, p) => `Prereq Gap ${p}%`, (_, p) => `要補強 ${p}%`],
  [/^前置待稳\s*(\d+)%$/, (_, p) => `Prereq Weak ${p}%`, (_, p) => `確認中 ${p}%`],
  [/^当前学习\s*(\d+)%$/, (_, p) => `Studying ${p}%`, (_, p) => `学習中 ${p}%`],
  [/^掌握\s*(\d+)%$/, (_, p) => `Mastery ${p}%`, (_, p) => `習得 ${p}%`],
  [/^关联已学：(.+)$/, (_, c) => `From Studied: ${c}`, (_, c) => `既習関連：${c}`],
  [/^关联前置：(.+)$/, (_, c) => `From Prereq: ${c}`, (_, c) => `前提関連：${c}`],
  [/^承接你已学的「(.+?)」\s*·\s*(.+)$/, (_, c, rest) => `Builds on "${c}" · ${rest}`, (_, c, rest) => `既習「${c}」の発展 · ${rest}`],
  [/^关联前置「(.+?)」\s*·\s*(.+)$/, (_, c, rest) => `Prerequisite "${c}" · ${rest}`, (_, c, rest) => `前提「${c}」に関連 · ${rest}`],
  [/^笔记《(.+?)》双链关联$/, (_, n) => `Linked via note "${n}"`, (_, n) => `ノート「${n}」の双方向リンク`],
  [/^图谱跨科关联\s*·\s*(.+?)（尚未实学）$/, (_, pair) => `Graph Cross-Link · ${pair} (Unstudied)`, (_, pair) => `グラフ分野横断 · ${pair}（未学習）`],
  [/^图谱跨科关联\s*·\s*(.+)$/, (_, pair) => `Graph Cross-Link · ${pair}`, (_, pair) => `グラフ分野横断 · ${pair}`],
  [/^仅代表当前知识点\s*(.+?)\s*的掌握度$/, (_, c) => `Mastery for current concept "${c}" only`, (_, c) => `現在の概念「${c}」の習得度`],
  [/^点击围绕\s*(.+?)\s*展开学习$/, (_, c) => `Click to study "${c}"`, (_, c) => `クリックして「${c}」を学習`],
  [/^(.+?)（掌握度\s*(\d+)%(?:\s*·\s*(.+?))?）点击立即补齐$/, (_, c, p, ex) => `${c} (Mastery ${p}%${ex ? ` · ${ex}` : ''}) — click to reinforce`, (_, c, p, ex) => `${c}（習得度 ${p}%${ex ? ` · ${ex}` : ''}）クリックして補強`],
  [/^跨学科双域谐振图：(.+)$/, (_, t) => `Cross-disciplinary resonance diagram: ${t}`, (_, t) => `分野横断共鳴図：${t}`],
  [/^继续另一条未结束会话：(.+)$/, (_, t) => `Resume active chat: ${t}`, (_, t) => `未完了の対話を再開：${t}`],
  [/^结合\s*(.+?)\s*推荐切入$/, (_, src) => `Suggested from ${src}`, (_, src) => `${src}からのおすすめ`],
  [/^答错过\s*(\d+)\s*次\s*·\s*趁热巩固一下$/, (_, n) => `Missed ${n}x · review while fresh`, (_, n) => `${n}回誤答 · 今のうちに復習`],
  [/^已使用\s*([\d.]+[KM]?)\s*\/\s*([\d.]+[KM]?)$/, (_, u, t) => `Used ${u} / ${t}`, (_, u, t) => `使用済 ${u} / ${t}`],
  [/^(系统提示词|可用工具|对话消息|知识库与记忆|技能与逻辑链):\s*([\d,]+)\s*Tokens\s*\(([^)]+)\)$/, (_, k, n, p) => `${k}: ${n} Tokens (${p})`, (_, k, n, p) => `${k}: ${n} Tokens (${p})`],
  [/^#\s*标签索引\s*\((\d+)\)$/, (_, n) => `# Tag Index (${n})`, (_, n) => `# タグ索引 (${n})`],
  [/^点击按\s*(#\S+)\s*互查关联笔记$/, (_, tag) => `Filter linked notes by ${tag}`, (_, tag) => `${tag} の関連ノートを表示`],
  [/^掌握状态：(.+?)\s*·\s*点击设置复习排期$/, (_, st) => `Mastery: ${st} · Click to schedule review`, (_, st) => `習得状態：${st} · 復習予定を設定`],
  [/^掌握状态：(.+)$/, (_, st) => `Mastery: ${st}`, (_, st) => `習得状態：${st}`],
  [/^已掌握\s*(\d+)\/(\d+)\s*\((\d+)%\)\s*·\s*学习\/巩固中\s*(\d+)$/, (_, a, b, p, c) => `Mastered ${a}/${b} (${p}%) · In progress ${c}`, (_, a, b, p, c) => `習得 ${a}/${b} (${p}%) · 学習中 ${c}`],
  [/^(\d+)\/(\d+)\s*已完成$/, (_, a, b) => `${a}/${b} Done`, (_, a, b) => `${a}/${b} 完了`],
  [/^待复习\s*(\d+)\s*\/\s*(\d+)$/, (_, a, b) => `Due ${a} / ${b}`, (_, a, b) => `復習待ち ${a} / ${b}`],
  [/^·\s*截止\s*(\d{4}-\d{2}-\d{2})$/, (_, d) => `· Due ${d}`, (_, d) => `· 期限 ${d}`],
  [/^累计错\s*(\d+)\s*次\s*·\s*连对\s*(\d+)\/(\d+)$/, (_, w, s, t) => `Missed ${w}x · Streak ${s}/${t}`, (_, w, s, t) => `誤答 ${w}回 · 連続正解 ${s}/${t}`],
  [/^署名：(.+)$/, (_, a) => `Source: ${a}`, (_, a) => `出典：${a}`],
  [/^(\d+)\s*篇文档\s*·\s*(\d+)\s*切块$/, (_, d, c) => `${d} doc(s) · ${c} chunk(s)`, (_, d, c) => `${d}件 · ${c}チャンク`],
  [/^对话快捷指令\((\d+)\)$/, (_, n) => `Slash Commands (${n})`, (_, n) => `コマンド(${n})`],
  [/^快捷指令\s*(\d+)\s*项$/, (_, n) => `${n} command(s)`, (_, n) => `コマンド ${n}件`],
  [/^辅助能力\s*(\d+)\s*项$/, (_, n) => `${n} tool(s)`, (_, n) => `ツール ${n}件`],

  // Daily cutoff / sprint / rhythm / status
  [/^切日\s*(\d{1,2}:\d{2})$/, (_, hm) => `Cutoff ${hm}`, (_, hm) => `切替 ${hm}`],
  [/^建议\s*(\d+)′\/节$/, (_, n) => `Suggested ${n}′/session`, (_, n) => `推奨 ${n}分/回`],
  [/^当前策略：(.+)$/, (_, rest) => `Strategy: ${rest}`, (_, rest) => `現在の戦略：${rest}`],
  [/^全新知识空间\s*·\s*(.+?)\s*已连接$/, (_, name) => `Fresh Workspace · ${name} Ready`, (_, name) => `新しい学習空間 · ${name} 接続済み`],
  [/^先设定学习目标，让\s*(.+?)\s*自动拆解知识路径与每日计划。$/, (_, name) => `Set a study goal so ${name} can map your learning path and daily plan.`, (_, name) => `学習目標を設定すると、${name} が学習パスと今日の計画を自動で作成します。`],
  [/^·\s*(节奏.+)$/, (_, rest) => `· ${rest}`, (_, rest) => `· ${rest}`],
  [/^(\d+)\s*条习惯$/, (_, n) => `${n} habits`, (_, n) => `${n}件の習慣`],
  [/^协同策略\s*(\d+)\s*种$/, (_, n) => `${n} adaptive strategies`, (_, n) => `適応戦略 ${n}種`],
  [/^按学段\(([^)]+)\)与近期学习信号校准$/, (_, st) => `Calibrated by stage (${st}) & recent signals`, (_, st) => `学段(${st})と学習履歴で調整`],
  [/^今日已复习\s*(\d+)\s*次$/, (_, n) => `${n} reviews today`, (_, n) => `本日の復習 ${n}回`],
  [/^7天周报\s*\((\d+)′\)\s*→$/, (_, n) => `7-Day Report (${n}′) →`, (_, n) => `7日週報 (${n}分) →`],
  [
    /^全图谱已掌握\s*(\d+)\s*\/\s*(\d+)（(\d+)%）·\s*在学\s*(\d+)\s*·\s*节点均分\s*(\d+)%$/,
    (_, a, b, p, l, avg) => `Graph mastered ${a}/${b} (${p}%) · Learning ${l} · Avg ${avg}%`,
    (_, a, b, p, l, avg) => `習得 ${a}/${b} (${p}%) · 学習中 ${l} · 平均 ${avg}%`,
  ],
  [/^(\d{2}:\d{2})（午夜零点）$/, (_, hm) => `${hm} (Midnight)`, (_, hm) => `${hm}（午前0時）`],
  [/^(\d{2}:\d{2})（凌晨\s*(\d+)\s*点）$/, (_, hm) => `${hm} (Early AM)`, (_, hm, h) => `${hm}（午前${h}時）`],
  [/^(\d{2}:\d{2})（上午\s*(\d+)\s*点）$/, (_, hm) => `${hm} (Morning)`, (_, hm, h) => `${hm}（午前${h}時）`],
  [/^(\d{2}:\d{2})（中午\s*(\d+)\s*点）$/, (_, hm) => `${hm} (Noon)`, (_, hm, h) => `${hm}（正午）`],

  // Store badges, counters & mini-window meta
  [/^(\d+)\s*项开放资源$/, (_, n) => `${n} Open Resources`, (_, n) => `${n}件の公開資料`],
  [/^内置\s*(\d+)\s*道离线题$/, (_, n) => `${n} Offline Questions`, (_, n) => `内蔵 ${n}問`],
  [/^(\d+)\s*Qs\s*·\s*([^·]+?)\s*·\s*(.+)$/, (_, n, sz, lang) => `${n} Qs · ${sz} · ${lang}`, (_, n, sz, lang) => `${n}問 · ${sz} · ${lang}`],
  [/^本地内置讲义合集：算法图论、离散数学、OS、数据库与数学建模（(\d+)\s*篇）$/, (_, n) => `Local Built-in Lecture Bundle: Algorithms, Discrete Math, OS, DB & Modeling (${n} docs)`, (_, n) => `ローカル内蔵講義集：アルゴリズム・離散数学・OS・DB・数理モデル（${n}件）`],
  [/^·\s*(英文|中文|日文|双语)\s*·\s*许可\s*(.+)$/, (_, l, lic) => `· ${l} · License ${lic}`, (_, l, lic) => `· ${l} · ライセンス ${lic}`],
  [/^(English|Chinese|Japanese|双语|英文|中文|日文)\s*·\s*许可\s*(.+)$/, (_, l, lic) => `${l} · License ${lic}`, (_, l, lic) => `${l} · ライセンス ${lic}`],
  [/^(开放题库|编程练习|PDF 练习册|开放讲义|文献参考箱|外部站点)\s*·$/, (_, k) => `${k} ·`, (_, k) => `${k} ·`],
  [/^·\s*(开源导入|知络原创|仅外链)$/, (_, o) => `· ${o}`, (_, o) => `· ${o}`],

  // Project Mode & Chat dynamic strings
  [/^工程项目工作区\s*·\s*(.+)$/, (_, rest) => `Project Workspace · ${rest}`, (_, rest) => `プロジェクト作業領域 · ${rest}`],
  [/^当前：(.+?)（自由\/辅导\/费曼\/刷题\/伴读\/工程）$/, (_, m) => `Current: ${m} (Free / Tutor / Feynman / Quiz / Reader / Project)`, (_, m) => `現在：${m}`],
  [/^已绑定：(.+?)（(.+?)）$/, (_, name, mode) => `Bound: ${name} (${mode})`, (_, name, mode) => `連携済：${name}（${mode}）`],
  [/^(.+?)\s*·\s*(\d+)\s*个源码文件$/, (_, root, n) => `${root} · ${n} source files`, (_, root, n) => `${root} · ソース ${n}件`],
  [
    /^上下文使用量\s*([\d,]+)\s*\/\s*([\d,]+)\s*Tokens（点击查看缓存命中与分项占比）$/,
    (_, used, cap) => `Context usage ${used} / ${cap} tokens (click for cache hit & breakdown)`,
    (_, used, cap) => `コンテキスト使用量 ${used} / ${cap} Tokens`,
  ],
  [/^按学科归类整理与批量收纳笔记\s*\((\d+)\)$/, (_, n) => `Organize & file notes by subject (${n})`, (_, n) => `教科別にノートを整理 (${n})`],

  // Practice / Drafts / Settings counters
  [/^统一 AI 待审草稿箱\s*\((\d+)\)$/, (_, n) => `AI Review Drafts (${n})`, (_, n) => `AI下書き受信箱 (${n})`],
  [/^今日编排计划\s*\((\d+)\s*分钟\)$/, (_, n) => `Today's Scheduled Plan (${n} min)`, (_, n) => `今日の学習計画 (${n}分)`],
  [/^稍后待学清单\s*\((\d+)\)$/, (_, n) => `Study Later Queue (${n})`, (_, n) => `あとで学ぶリスト (${n})`],
  [/^全部\s*\((\d+)\)$/, (_, n) => `All (${n})`, (_, n) => `すべて (${n})`],
  [/^笔记\s*\((\d+)\)$/, (_, n) => `Notes (${n})`, (_, n) => `ノート (${n})`],
  [/^闪卡\s*\((\d+)\)$/, (_, n) => `Cards (${n})`, (_, n) => `カード (${n})`],
  [/^题目\s*\((\d+)\)$/, (_, n) => `Questions (${n})`, (_, n) => `問題 (${n})`],
  [/^对话\s*\((\d+)\)$/, (_, n) => `Chats (${n})`, (_, n) => `対話 (${n})`],
  [/^计划与题库\s*\((\d+)\)$/, (_, n) => `Plans & Sets (${n})`, (_, n) => `計画・問題集 (${n})`],
  [/^笔记生成模板\s*\((\d+)\)$/, (_, n) => `Note Templates (${n})`, (_, n) => `ノートテンプレート (${n})`],
  [/^斜杠快捷命令\s*\((\d+)\)$/, (_, n) => `Slash Commands (${n})`, (_, n) => `スラッシュコマンド (${n})`],
  [/^学习包\s*\((\d+)\)$/, (_, n) => `Learning Packs (${n})`, (_, n) => `学習パック (${n})`],
  [/^小工具\s*\((\d+)\)$/, (_, n) => `Mini Tools (${n})`, (_, n) => `ミニツール (${n})`],
  [/^开发者插件\s*\((\d+)\)$/, (_, n) => `Developer Plugins (${n})`, (_, n) => `開発者プラグイン (${n})`],
  [/^安装全部官方库\s*\((\d+)\)$/, (_, n) => `Install All Official Libraries (${n})`, (_, n) => `公式ライブラリを一括導入 (${n})`],
  [/^最近调用追踪记录\s*\((\d+)\)$/, (_, n) => `Recent Call Traces (${n})`, (_, n) => `最近の呼び出し履歴 (${n})`],
  [/^已启用\s*(\d+)\s*\/\s*(\d+)$/, (_, a, b) => `Enabled ${a} / ${b}`, (_, a, b) => `有効 ${a} / ${b}`],
  [/^共\s*(\d+)\s*条$/, (_, n) => `${n} items`, (_, n) => `計 ${n}件`],
  [/^(\d+)\s*个库$/, (_, n) => `${n} libraries`, (_, n) => `${n}件`],
  [/^(\d+)\s*套$/, (_, n) => `${n} sets`, (_, n) => `${n}セット`],
  [/^(\d+)\s*条$/, (_, n) => `${n} items`, (_, n) => `${n}件`],
  [/^(\d+)\s*份$/, (_, n) => `${n} docs`, (_, n) => `${n}件`],
  [/^(\d+)\s*段$/, (_, n) => `${n} chats`, (_, n) => `${n}件`],
  [/^全部\s+(\d+)$/, (_, n) => `All ${n}`, (_, n) => `すべて ${n}`],
  [/^主流平台\s+(\d+)$/, (_, n) => `Major Providers ${n}`, (_, n) => `主要プロバイダ ${n}`],
  [/^自定义\s+(\d+)$/, (_, n) => `Custom ${n}`, (_, n) => `カスタム ${n}`],
  [/^服务端模型与路由（(\d+)\s*组\s*·\s*共\s*(\d+)\s*个）$/, (_, g, t) => `Server Models & Routes (${g} groups · ${t} total)`, (_, g, t) => `サーバーモデルとルーティング（${g}組 · 計${t}件）`],
  [/^v([0-9.]+)\s*·\s*规则\s*(\d+)\s*条\s*·\s*附卡\s*(\d+)\s*张$/, (_, v, r, c) => `v${v} · ${r} rule(s) · ${c} card(s)`, (_, v, r, c) => `v${v} · ルール${r}件 · カード${c}枚`],

  // Models / Context / Stack metrics
  [/^（累计\s*(\$[\d.]+)）\s*·\s*今日主对话$/, (_, amt) => `(Total ${amt}) · Today's Chat`, (_, amt) => `（累計 ${amt}）· 本日の対話`],
  [
    /^对话\s*(\$[\d.]+)\s*·\s*摘要\s*(\$[\d.]+)\s*·\s*记忆\s*(\$[\d.]+)\s*·\s*嵌入\s*(\$[\d.]+)\s*·\s*重排\s*(\$[\d.]+)$/,
    (_, a, b, c, d, e) => `Chat ${a} · Summary ${b} · Memory ${c} · Embed ${d} · Rerank ${e}`,
    (_, a, b, c, d, e) => `対話 ${a} · 要約 ${b} · 記憶 ${c} · 埋込 ${d} · 再順位 ${e}`,
  ],
  [
    /^今日\s*(\$[\d.]+)（后台\s*([\d,]+)\s*次）·\s*累计入\s*([\d,]+)\s*\/\s*出\s*([\d,]+)$/,
    (_, amt, bg, inp, out) => `Today ${amt} (${bg} bg) · Total In ${inp} / Out ${out}`,
    (_, amt, bg, inp, out) => `本日 ${amt}（裏 ${bg}回）· 累計 入力${inp} / 出力${out}`,
  ],
  [/^C\+\+17 SIMD 原生核 \(便携 x86-64 SSE4\.2 · ABI v(\d+)\)$/, (_, v) => `C++17 SIMD Native Kernel (Portable x86-64 SSE4.2 · ABI v${v})`, (_, v) => `C++17 SIMD ネイティブ核 (x86-64 SSE4.2 · ABI v${v})`],
  [/^余弦\s*([\d.]+)\s*ms\s*\(([\d.]+×)\)\s*·\s*分词\s*([\d.]+)\s*ms\s*\(([\d.]+×)\)$/, (_, c, cx, t, tx) => `Cosine ${c} ms (${cx}) · Tokenize ${t} ms (${tx})`, (_, c, cx, t, tx) => `コサイン ${c} ms (${cx}) · 分割 ${t} ms (${tx})`],
  [/^（纯 Python\s*([\d.]+)\s*ms）$/, (_, ms) => `(Pure Python ${ms} ms)`, (_, ms) => `（純Python ${ms} ms）`],
  [/^（正则\s*([\d.]+)\s*ms）$/, (_, ms) => `(Regex ${ms} ms)`, (_, ms) => `（正規表現 ${ms} ms）`],
  [/^([\d.]+×)\s*提速\s*·\s*零分配$/, (_, x) => `${x} faster · zero-alloc`, (_, x) => `${x}高速化 · ゼロ割当`],
  [/^([\d.]+×)\s*提速\s*·\s*(?:运行中|Active)$/, (_, x) => `${x} faster · Active`, (_, x) => `${x}高速化 · 稼働中`],

  // Sync dynamic identifiers
  [/^本机名称：(.+?)\s*·\s*默认配对就绪$/, (_, host) => `Host: ${host} · Pairing Ready`, (_, host) => `ホスト名：${host} · ペアリング準備完了`],
  [/^新设备验证码\s*(\d+)$/, (_, pin) => `New Device PIN ${pin}`, (_, pin) => `新規端末PIN ${pin}`],
  [/^指纹\s*([0-9A-Fa-f-]+)$/, (_, fp) => `Fingerprint ${fp}`, (_, fp) => `指紋 ${fp}`],
];
