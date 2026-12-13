> **[历史归档提示]** 本文档为早期前端 v2 草稿（已于 2026-12-13 正式归档）。现行双端 UI 架构、设计令牌、7 项一级导航与工程规范以 [DESIGN.md](../DESIGN.md)、[PRODUCT.md](../PRODUCT.md)、[docs/总架构与板块规划书.md](../docs/总架构与板块规划书.md) 及 `docs/plans/13–17` 为准。

# 前端 v2 规格（知络 KnowWeave · 历史归档）

> 目标：一个**以 AI 聊天为主界面**的学习应用（体验对标 ChatGPT / Claude 网页版），同时保留"线与反演"的几何美学。前端由后端 FastAPI 静态托管：`frontend/index.html` → `http://localhost:8765/`，静态资源路径前缀 `/assets/`（即 `frontend/` 目录，例如 `/assets/js/app.js`、`/assets/vendor/katex/katex.min.css`）。

## 0. 用户对旧原型的反馈（必须解决）
1. 缺少一个和 AI 聊天的主界面 → 新版首页就是聊天界面。
2. 动画不够好看、过渡不丝滑 → 只动画 transform/opacity；页面切换用 View Transitions API（不支持时淡入淡出）；统一缓动 `cubic-bezier(.22,1,.36,1)`；不要在主线程每帧重绘全屏 canvas；流式输出用平滑的打字效果（按帧批量追加，不要每字符重排）。
3. 有几个按钮位置偏移 → 统一用 flex/grid 对齐、统一按钮高度（32/36/40）、图标按钮正方形且图标居中；在 1440×900、1280×800、390×844（手机）三个尺寸下检查。
4. 自定义内容太少 → 设置中心要覆盖后端所有可配置项（见 §4）。
5. 公式显示问题 → 使用 KaTeX 渲染 `$...$`、`$$...$$`、`\(...\)`、`\[...\]`；Markdown 解析前先把公式保护起来（占位符）再还原，避免 marked 把 `_`、`*`、`\\` 吃掉；流式过程中也要正确渲染（每次增量渲染整条消息，节流 50ms）。

## 1. 技术约束
- 原生 ES Modules，无构建步骤。不使用框架（可写一个很小的组件/状态工具）。
- 已提供的本地库（`frontend/vendor/`）：
  - `vendor/katex/katex.min.js`（UMD，全局 `katex`）、`vendor/katex/katex.min.css`、`vendor/katex/auto-render.min.js`、`vendor/katex/fonts/`
  - `vendor/marked.esm.js`（`import { marked } from '/assets/vendor/marked.esm.js'`）
  - `vendor/purify.es.mjs`（DOMPurify，`import DOMPurify from ...`）——所有 Markdown 渲染结果必须经 DOMPurify 净化
  - `vendor/hljs/core.js`（ESM 默认导出 hljs）+ `vendor/hljs/languages/*.js`（ESM 默认导出语言定义，需 `hljs.registerLanguage`）+ `github.css` / `github-dark.css`
  - `vendor/mermaid.min.js`（UMD，全局 `mermaid`，体积大，**按需懒加载**）
- 不得引用任何外部 CDN。

## 2. 后端 API（全部以 `/api` 开头，JSON）
### 对话 `/api/chat`
- `GET /sessions?archived=&q=` → 会话列表（`id title mode persona_id model_id memory_strategy kb_ids settings pinned archived updated ended`）
- `POST /sessions {title?, mode: chat|tutor|feynman|quiz|reading, persona_id?, model_id?, memory_strategy?, kb_ids?, settings?}`
- `GET/PUT/DELETE /sessions/{id}`（PUT 可改 title、mode、persona_id、model_id、memory_strategy、kb_ids、settings、pinned、archived）
- `GET /sessions/{id}/messages` → 消息（`id role content tool_calls tool_call_id name meta created`；assistant 的 `meta.sources` 为引用来源，`meta.usage`；user 的 `meta.command`）
- `POST /sessions/{id}/send {content, images?: [dataURL], skills?: [id]}` → **SSE**
- `POST /sessions/{id}/regenerate` → SSE；`POST /sessions/{id}/edit {message_id, content}` → SSE
- `POST /runs/{run_id}/cancel`；`POST /runs/{run_id}/approve {call_id, allow}`
- `POST /sessions/{id}/end {style?}` → 草稿（`{id, payload: {title, subject, folder, body, concepts[], cards[], parking[], links: [{from,to,type,reason,confidence}], style}}`）
- `GET /drafts?status=pending|all`、`POST /drafts/{id}/accept {title?, body?, folder?, accepted_links?: [下标]}` → `{note, concepts, links, cards}`、`POST /drafts/{id}/reject`
- `POST /sessions/{id}/signal {kind: quiz_correct|quiz_wrong|lost|easy, concept?}` → `{adapt: {label,...}, concept?}`
- `GET /sessions/{id}/context` → 最近一次上下文报告；`GET /sessions/{id}/export` → Markdown 文本

SSE 事件（`event: <type>`，`data: JSON`）：
| type | 字段 | 前端处理 |
|---|---|---|
| run | run_id | 记录，用于停止 / 审批 |
| user_message | message | 用真实 id 替换本地临时消息 |
| context | report `{stages[{name,count,unit?,detail,ms?}], kept[{title,type,score,use}], title_only[], dropped[], protected[{title,kind}], memory{strategy,items}, tokens{}, slots{}, seeds[], zpd[], cached, ms}` | 右侧"知识包"面板动画展示 |
| text | delta | 追加到当前 AI 消息 |
| tool_call | id, name, args, policy | 显示可折叠的工具卡片（运行中） |
| permission | id, name, args | 显示"允许 / 拒绝"卡片 → approve 接口 |
| tool_result | id, name, result | 工具卡片显示结果 |
| compacted | messages, summary | 小提示"已压缩早期对话" |
| sources | sources[{n,title,text,type,ref}] | 引用 `[n]` 变为可悬停的芯片 + 消息底部来源列表 |
| guard | terms[] | 提示"拓展控制：已将超纲概念放入停车场" |
| citations | ok, invalid[], missing... | 引用问题提示（可选显示） |
| verify | claims[{text,supported,source_index}], supported_ratio | 消息底部"事后核查"徽章，可展开 |
| title | title | 更新会话标题（侧栏动画） |
| notice / hook_error | message | 轻提示 |
| usage | input, output, cached, cost, model | 消息底部小字 |
| error | message | 错误条 + 重试按钮 |
| cancelled / done | message_id | 结束流式 |

AI 消息中的结构化代码块（必须渲染成交互组件）：
- ` ```lesson {"title","main":[...],"branches":[...],"parking":[...]}` → 右侧"教案"面板 + 消息内紧凑卡片
- ` ```quiz {"question","options":[...],"answer":下标,"explanation","concept"}`（或 `answer_text` 简答）→ 可作答的选择题；作答后显示对错 + 解析，并调用 signal 接口（quiz_correct / quiz_wrong）
- ` ```plot {"title","x":[min,max],"y":[min,max],"functions":[{"fn","label"}],"params":[{"name","min","max","value","step"}]}` → canvas 函数图，参数滑块实时重绘。fn 是 JS 数学表达式：支持 sin cos tan asin acos atan exp log sqrt abs pow floor PI E、`^` 视为幂、参数名、`sum(k, a, b, expr)` 求和。**必须用安全的自写表达式解析器**（不能 eval / new Function 执行任意代码）。
- ` ```mermaid` → 懒加载 mermaid 渲染（主题跟随明暗）
- ` ```feynman {"right":[],"missing":[],"wrong":[],"followup"}` → 三色反馈卡
- 其他代码块：hljs 高亮 + 复制按钮

### Harness `/api/harness`
- `GET/PUT /settings`：`{max_steps, context_budget, history_budget_ratio, ai_filter, ai_compress, filter_threshold, strictness: strict|balanced|free, verify_answers, visual_level 0-3, extension{hops,branches,new_terms,difficulty_delta}, interleave_wrong, default_memory, default_persona, default_note_style, auto_title, compact_threshold, keep_tool_results, language}`
- `GET/POST /personas`、`PUT/DELETE /personas/{id}`（`name description system_prompt settings{mode}` builtin 不可删）
- `GET /templates?kind=note_style|prompt`、`POST /templates {kind,name,body}`、`PUT/DELETE /templates/{id}`；note_style body：`{structure:[...], tone, instructions, atomic?}`；prompt body：`{command:"/xx", template:"...{input}..."}`
- `GET/POST /skills`、`PUT/DELETE /skills/{id}`（`name description instructions tools[] trigger(正则) enabled`）
- `GET /hooks` → `{hooks[{id,event,action,config,enabled,ord,description}], events{}, actions{}}`；`POST /hooks`、`PUT/DELETE /hooks/{id}`
- `GET /tools` → `[{name,description,category,parameters,policy}]`；`PUT /tools/{name} {policy: auto|ask|deny}`
- `GET /commands` → 斜杠命令列表（输入框输入 `/` 时弹出）
- `GET /traces?session_id=` → 调用追踪（kind, name, model_id, tokens_in/out, cost, latency_ms, error, created）

### 系统 `/api/system`
- `GET /models` → `{models[{id,name,provider,base_url,model,context_window,max_output,supports_tools,supports_vision,price_in,price_out,enabled,has_key}], presets[], tasks{task: 描述}, routes{task: model_id}}`
- `POST /models {name,provider: openai|anthropic|mock,base_url,model,context_window,api_key,...}`、`PUT/DELETE /models/{id}`、`POST /models/{id}/test`
- `PUT /routes {routes: {task: model_id}}`
- `GET/PUT /settings`（任意键值；`*_api_key` 结尾的值会存入钥匙串，如 `tavily_api_key`）；前端外观设置也存这里（键 `ui`）
- `GET /usage?days=30`

### 其他模块（详见 backend/SPEC.md §1–§5，路径以那里为准）
- 笔记 `/api/notes/*`、知识库 `/api/kb/*`、知识网 `/api/graph*`、学习 `/api/learn/*`、记忆 `/api/memory/*`

## 3. 信息架构与页面
- **左侧栏**（可折叠；手机端为抽屉）：Logo、"新对话"按钮（附模式下拉：对话 / 导师讲解 / 费曼 / 练习）、会话搜索、会话列表（置顶 + 今天 / 昨天 / 7 天内 / 更早，悬停显示重命名 / 置顶 / 归档 / 删除）、底部导航：💬 对话 · □ 笔记 · ○ 知识网 · △ 学习中心 · ⚙ 设置
- **对话页（主界面）**：顶栏（可编辑标题、模式切换、模型选择、人格选择、记忆策略、知识库多选、右侧面板开关、导出）→ 消息列表（居中 max-width 780；用户消息右侧气泡；AI 消息全宽 Markdown；悬停操作：复制 / 重新生成 / 编辑（用户消息）/ 存为笔记）→ 输入区（自适应高度、`/` 命令弹窗、图片附件、Enter 发送 Shift+Enter 换行、发送 ↔ 停止按钮、导师模式下的快捷芯片"没听懂 / 太简单 / 画给我看 / 出道题"、"结束并总结"按钮）。空会话显示欢迎页：几何动画 + 4 个示例问题卡片 + 今日学习计划摘要。
- **右侧面板**（可折叠，标签）：知识包（上下文流水线报告）/ 教案（lesson 块 + 停车场）/ 来源 / 记忆（本轮注入的记忆条目）/ 追踪（本会话 traces、tokens、费用）
- **总结审阅弹窗**：左侧 Markdown 编辑 + 实时预览（KaTeX），右侧建议关联（逐条 ✓/✕）、概念、复习卡、停车场；风格下拉（来自 note_style 模板）可重新生成；确认入库后动画并提示可跳转到笔记 / 知识网。
- **笔记页**：文件树（新建 / 重命名 / 删除）、编辑器（源码 / 预览 / 分栏，KaTeX、`[[双链]]` 可点击、`[[` 自动补全）、反向链接 + 未链接提及、搜索（全文 / 语义 / 混合）、草稿箱（待审阅的 AI 总结）。
- **知识网页**：Canvas 力导向图（复用旧原型的视觉语言：形状 = 状态、光环 = 掌握度、线型 = 关系类型、虚线 = 待确认、语义缩放显示学科大陆），节点面板（摘要、关系、确认 / 拒绝 AI 建议链接、"开始学习"→ 新建导师会话并发送"讲讲 X"）、学习路径、洞察列表、重建摘要金字塔按钮。
- **学习中心**：今日计划（可勾选完成）、到期复习卡（翻转 + FSRS 四档评分）、错题本（按错因筛选、重做判分、AI 分析）、题库（题集 CRUD、导入、AI 生成、AI 检索经典题、练习作答判分）、目标、停车场、推荐、周报。
- **设置中心**（左侧分组导航）：模型与路由 · 人格 · 笔记风格 · 斜杠命令 · 技能 · 钩子 · 工具权限 · 对话与上下文（Harness 参数）· 记忆（策略、记忆透视编辑、Memory Lab 对比 / 投票 / 评测）· 知识库（CRUD、上传文件、检索测试）· 外观（主题浅/深/跟随系统、强调色、字体、字号、消息密度、动画强度、背景底纹）· 数据与用量（笔记库路径、重建索引、用量图表）· 关于。

## 4. 视觉与动效
- 设计语言延续"Line & Inversion"：1px 细线、单一强调色、几何图标（△□○◇）、浅色"纸" / 深色"墨"互为反演。
- 动效：页面切换 View Transitions（圆形揭示 / 镜像翻转二选一，可在外观中选）；消息进入 = 上移 8px + 淡入；侧栏与面板展开 = transform 平移；按钮按下 scale(.97)；加载 = 小号傅里叶本轮 canvas（只在可见时运行）；主题切换 = 圆形揭示。全部尊重 `prefers-reduced-motion` 与"动画强度"设置。
- 字体：系统中文字体 + Inter；代码 JetBrains Mono / Consolas；数学 KaTeX。
- 响应式：≥1200 三栏；860–1200 右侧面板变浮层；<860 单栏 + 抽屉 + 底部输入固定。
