# KV 提示缓存只追加前缀架构（v2）、权威事例实图缓存、个性化教学风格与工作区表面规范

**Status:** Accepted (Partially updated by [ADR-0010](./0010-whole-app-visual-consistency-mobile-drawer-and-interactive-learning-profile.md): `search_visual_example` is now a fixed static hot tool with Bing CN HTTPS fallback, and the chat composer toolbar toggles were consolidated into the 3-group composer + Settings "图解与事例配图")

## 背景

在多轮长对话与跨功能实机使用中，我们识别出四类影响体验与成本的架构瓶颈：

1. **KV 提示缓存频繁断链与后台空转**：旧版每轮临时拼接 `<turn_context>` 却未保存线缆副本，导致次轮历史字节失配；中途切换图解档位、资料严格度或动态技能时直接改写 `system_static` 或 `tools` 的动态 `enum`；微压缩按滑动窗口逐轮原地改写早期消息；V6 记忆整理存在 `13 -> 13` 算术死循环且日常短问答逐轮触发碎片抽取；`session_summary` 与全站场景调用把可变动态块混入静态 `system` 前缀，拖累整体前缀缓存命中率。
2. **抽象概念缺权威实图与互动函数读数不足**：纯文字或手绘矢量难以直观呈现真实物理装置、电路拓扑、生物结构与经典图示；若直接允许模型外链互联网图片又会引入编造假链接、外链追踪与 XSS/SSRF 风险。同时参数曲线 `plot` 缺少滑块实时读数、一键重置、预设对比与悬停坐标反馈。
3. **缺少可控的全局教学风格定制与零污染无痕会话**：学习者需要类似私教调校的全局沟通基调、细粒度风格维度、自定义教学指令与记忆/历史总控开关，也需要在临时查杂题时一键开启不污染画像与知识网的临时无痕对话，且不能因设置切换击穿 KV 缓存。
4. **桌面工作区视觉拼接、今日首页左右失衡与本地模型预设局限**：全屏背景与侧栏顶栏拼接存在色层断层，今日首页左短右长出现大块空洞，滚动边界缺少轻柔渐隐，笔记文件夹缺全表事务重命名与安全删除，本地模型预设偏重单一 Ollama 入口。

## 决策

我们确立本阶段四项协同架构决策，作为前后端实现的共同依据：

### 1. KV 提示缓存只追加前缀架构（v2）

- **会话级不可变静态前缀（`frozen_prefix` v2，向下兼容 v1）**：会话首轮将 `visual_level`、`strictness`、`teaching_style`（含全局自定义指令摘要与签名）、`skill_catalog` 与初始 `mounted_kbs` 一并冻结写入 `session.meta["frozen_prefix"]` 并拼入 `system_static`。`prompts.build_static()` 统一使用单一精炼完整版 `BLOCK_SPEC`（保留 `BLOCK_SPEC_COMPACT` 模块常量导出以兼容既有单测）。会话第 2 至 N 轮中途切换图解档位、资料严格度、教学风格或增补技能时，不修改 `system_static`，仅在变更当轮动态层下发一次 `<runtime_override>`；连续开启的已下发技能在未压缩窗口内去重为单行延续标记。
- **静态稳定 `tools` Schema（零动态 `enum`）**：移除 `_spec_load_skill()` 从数据库实时拼接技能 ID 的 `enum`，新增只读冷工具统一登记入 `COLD_TOOL_CATALOG` 按需发现，确保同模式下顶层 `body["tools"]` JSON 字节序恒定不变。
- **隐藏线缆上下文（`Message.wire_context`）精确重放与同轮冻结**：Step 0 发请求前将本轮最终冻结的 `<turn_context>`（钳制上限内）持久化到当前用户消息的 `messages.meta["wire_context"]`。OpenAI 兼容与 Anthropic Provider 在重放未压缩历史时按与实时发送完全一致的模板还原，并防重拼接；同轮多步工具调用、`update_plan_state`、CoT 纠偏与中途 `steer` 插话均锚定并冻结在 `user_k`，不漂移至后续消息。API 返回消息列表、Markdown 导出、`messages_fts` 全文索引、会话压缩摘要、精炼分叉历史与 `session_end` 总结原文全部剥离 `wire_context`，确保 UI 与笔记零污染。对第三方 OpenAI 兼容网关默认不发非标字段，避免 HTTP 400。
- **离散水位锁存微压缩（`microcompact_pruned_ids`）**：在 `session.meta` 持久化已进入脱水/修剪形态的历史消息 ID；未压缩历史总 Token 未超过 `compact_budget * 0.75` 时严禁新增任何修剪，越过水位时集中批量推进一次，让相邻水位之间的多轮历史保持零字节变动。128K+ 大窗口模型的压缩预算适度放宽（首次上限 `32K`、续压上限 `26K`），减少长会话频繁全量清空缓存。（2026-12-22 修订注记：128K+ 大窗进一步升级为分层压缩底线 `win_floor 64K/56K` 并将压缩超时放宽至 `45s`，长期记忆上下文改用 `<study_memory>` 中性标签，进一步降低长对话误压缩与标签引导偏差。）
- **V6 记忆整理迟滞收缩与三层门控合批**：`V6Hybrid.consolidate()` 改为 `len(eps) >= 15` 时保留最新 10 条、将更早的至少 5 条批量蒸馏为 1 条汇总并删除旧条（由 `>= 15` 骤降至 `11`），彻底消除 `13 -> 13` 死循环；`hooks.py` 抬高自动整理触发门槛。普通聊天轮次的 `mem_triples` 抽取采用三层门控：纯确认短句本地零成本跳过，高信号个人状态、目标与卡点当轮即时抽取，常规学科问答按 4 轮轻量合批缓冲并在 `session_end` 前自动 flush（直接调用 `V6Hybrid.ingest()` 与非消息事件维持即时路径）。
- **`session_summary` 静态前缀上提与全站 `assembler` 分离传参**：拆分 `SUMMARY_SYSTEM_STATIC` 纯静态规则上提至 `system=`（稳定跨过 1024-token 缓存起算线），动态用户输入严格按“对话原文在前、已有概念在中、可变笔记风格在末”排布，令跨会话总结共享静态前缀且同会话切换笔记体裁重排时复用整段对话缓存；全站 `assembler.build_scenario_prompt()` 调用统一拆分为 `system=assembled.system_static, system_dynamic=assembled.system_dynamic`。

### 2. 权威事例实图本地缓存通道（`figure` + `visual_cache`）与交互滑块 `plot` 升级

- **白名单受控只读搜图与本机缓存**（已由 [ADR-0010](./0010-whole-app-visual-consistency-mobile-drawer-and-interactive-learning-profile.md) 升级为固定热工具并补齐 Bing CN 国内直连兜底）：初始版本在 `backend/app/harness/visual_examples.py` 新增只读搜图工具 `search_visual_example`，入口第一步校验 `airgapped_offline` 纯断网开关；主源通过 `https://` 访问 Wikimedia 与 Wikipedia 四域名白名单（`commons.wikimedia.org`、`upload.wikimedia.org`、`zh.wikipedia.org`、`en.wikipedia.org`），全部经 `httpx.AsyncClient(follow_redirects=False)` + `net_guard.safe_request(...)` 逐跳拦截 SSRF。采用 Wikipedia Pageimages 与 Wikimedia Commons 两级检索加 7 天本地查询缓存，过滤图标、徽标与低分辨率图片，仅放行 JPEG、PNG、WebP 与 SVG（SVG 扫描禁用脚本与事件属性）且单图 `<= 6 MB`，以内容 SHA-256 原子写入 `data_dir()/visual_cache/` 并按 200 张上限执行 LRU 清理。（2026-12-22 修订注记：`visual_examples` 新增过长查询自动缩词重试机制，减少多限定词导致的 0 命中。）
- **安全本机读取端点与前端硬白名单**：新增 `GET /api/media/visual-cache/{cache_id}`，硬校验 `[a-f0-9]{16,64}` 与目录边界防路径穿越，复用既有英文错误码（`ERR_MEDIA_PATH_BLOCKED`、`ERR_FILE_NOT_FOUND`），附加 `X-Content-Type-Options: nosniff`、长效不可变缓存头与收敛 CSP。前端 `figure` 渲染器仅放行匹配 `/^\/api\/media\/visual-cache\/[a-f0-9]{16,64}$/` 的图片路径，严禁加载外部任意图片 URL；出处链接须经 `safeHttpUrl` 且限定 `https://`；支持灯箱大图与一键插入笔记；断网或无合适真图时静默回退至 `plot` / `stepboard` / `mermaid`。
- **交互滑块 `plot` 升级**：在保持既有 `plot` 块 100% 向后兼容的前提下，补齐 `params` 滑块实时数值读数、一键重置参数、可选 `presets` 参数对比胶囊组，以及画布指针悬停十字虚线与实时 `(x, y)` 坐标读数。

### 3. 个性化教学风格（`TeachingStylePrefs`）与临时无痕对话（`incognito`）

- **结构化教学风格与双总控开关**：在 `AppPreferencesSchema` 下新增向后兼容的 `teaching_style` 分块，覆盖 4 种基础基调（`guided` / `direct` / `rigorous` / `encouraging`）、4 根三档细调维（情绪温度 `warmth`、启发引导度 `guidance`、排版结构化 `structure`、事例配图密度 `visual_examples`）、4000 字全局自定义教学指令（`custom_instructions`）及记忆/历史双总开关（`reference_saved_memories`、`reference_chat_history`）。全部子键登记入 `REMOTE_SAFE_PREF_KEYS`，支持增量 `PUT /api/system/preferences` 仅更新 `teaching_style` 不触碰 `profile`/`appearance`。全默认配置下 `build_teaching_style_section()` 返回空串以保持既有基线零改动；非默认时明确声明 L1 场景边界与安全护栏优先于个性化语气，并接入 `frozen_prefix` v2 冻结保缓存。
- **记忆与历史总控联动**：关闭 `reference_saved_memories` 时，跳过记忆快照、记忆检索、记忆摄入与记忆写工具暴露；关闭 `reference_chat_history` 时，`search_past_sessions` 停止查询 `messages_fts`。
- **临时无痕对话全链路零副作用短路**：创建会话支持 `incognito: true` 写入 `sessions.meta`，全链路短路读写：不参与 `find_active_session()` 恢复，不写入 `messages_fts`，不读不写 `memory_items`、`concepts`、`concept_behavior_events`、`daily_plan`、`wrong_book`、`review_cards`、`attempts`、停车场及学习打卡信号；持久化写状态工具返回只读提示；对话顶部展示克制提示条并支持一键“清空并退出”。
- **对话输入栏本轮快捷开关**（已由 [ADR-0010](./0010-whole-app-visual-consistency-mobile-drawer-and-interactive-learning-profile.md) 整合进 13→3 精简输入栏 `+` 菜单与设置页“图解与事例配图”）：本轮动态选项经 `quick_toggles` 注入当轮 `<turn_context>`，不改 `system_static`，同时保留悬浮渐变透明输入舱原貌与手机端零溢出。

### 4. 工作区表面与今日 Bento 布局架构

- **方案 A 舞台内置底纹与 L 形素雅外框**：将 `#shaderBg` 迁入 `#mainStage` 内部（`z-index: 0`）并由独立 `16px` 圆角浮纸画布裁切；桌面无横杠融合顶栏与左侧导航栏共用 `.shell` 外托盘底色构成 L 形素雅外框，消除左上衔接色差与双线割裂。
- **今日首页分段独立 7:5 Bento 拼图（v2/v1 兼容）**：8 个内容模块按 `wide`（12 列）、`standard`（7 列）、`compact`（5 列）、`tall`（5 列跨 2 行）规格编排，桌面端宽带内采用独立 `7fr : 5fr` 双列与 `9px` 紧贴间距（空列自动退化单列 `.is-single-col`），默认“均衡拼图”将“当前必复习 · 稳节奏”独立成卡置于左栏配 5 列竖长今日计划，支持原地拖拽换位、切换规格、收放隐藏组件库与设置页 3 套预设管理，自动平滑迁移旧版 v1 配置；手机端（`<= 860px`）按用户排序展开为线性单列。
- **全站统一 38px 滚动边缘动态渐隐**：使用 `data-edge-fade="x"|"y"` 纯 CSS `mask-image` 多段缓和曲线（桌面主滚动页顶部 `38px` / 底部 `30px`，手机端顶部 `32px` / 底部 `56px`），零 `backdrop-filter` 且自然透出方案 A 底纹与三皮肤深浅色。
- **笔记文件夹 6 表事务重命名与安全删除 + 顶部来源回溯**：`rename_folder()` 在单事务内同步 `notes`、`note_links`、`notes_fts`、`note_embeddings`、`review_cards`、`settings`（补嵌队列）及概念绑定（`concepts` / `concept_notes`），并原子重写站内双链与 `.canvas` 路径；`delete_folder()` 提供 `empty_only` / `move_to_root` / `trash` 三种模式并严禁符号链接越界；笔记预览顶部展示结构化来源属性并支持一键跳回生成该笔记的原对话。
- **通用本地模型预设**：扩展本机与局域网本地模型服务预设覆盖 Ollama（`:11434`）、LM Studio（`:1234`）、llama.cpp Server / SmolChat（`:8080`）、vLLM（`:8000`）、SGLang 及任意 OpenAI 兼容服务，并继续严守“未显式选中本地模型时后台任务零私自唤醒”与默认拦截未授权局域网端口。

## 曾考虑方案

- **放弃持久化 `wire_context`，仅靠精简动态上下文缓解缓存失配**：实现更轻，但只要 `user_k` 末尾在次轮缺失 `<turn_context>`，次轮前缀仍会在 `user_k` 处立刻断链，整条上一轮回复与工具调用结果无法命中缓存。
- **允许模型在 `figure` 块直接填写 Wikimedia 或任意外部图片 URL**：省去本机缓存与读取端点，但会暴露用户 IP、引入外链失效与 XSS/SSRF 风险，且无法在断网复习或插入本地笔记后稳定显示。
- **将个性化风格与无痕模式作为新独立一级导航或直接拼接到动态 `system` 顶部**：破坏七项统一一级目的地约束，或每次调整风格就击穿整场对话 KV 缓存。
- **把 `#shaderBg` 继续铺在整窗底层并用 `backdrop-filter` 叠加半透明侧栏与渐隐遮罩**：违反零毛玻璃性能与设计红线，且在三皮肤深浅色切换时产生边缘发灰与色层割裂。

## 约束与不变量

- **前缀与数据零污染**：`wire_context` 绝对不得出现在前端可见消息体、Markdown 导出、`messages_fts`、压缩摘要或笔记总结原文中；`body["tools"]` 严禁引入随数据库变化的动态 `enum`。
- **出网与媒体安全**：`search_visual_example` 严禁绕过 `net_guard.safe_request`、域名白名单或 `airgapped_offline`；前端 `figure` 卡片严禁放行非 `/api/media/visual-cache/[a-f0-9]{16,64}` 图片路径。
- **无痕零落盘**：`incognito` 会话全程不得向记忆、全文索引、知识网、错题本、复习卡或今日计划写入任何记录。
- **视觉与工程红线**：坚持零生效 `backdrop-filter`、零业务 `!important`、全部 CSS 归入 `@layer`、仅用 `tokens.css` 已定义令牌、零彩色系统 Emoji、严禁改动冻结的 `frontend/js/i18n_phrases.js`（新增文案同步补入 `frontend/js/i18n_ui_en.js`），保留底部悬浮渐变透明聊天输入舱原貌。

## 后果与回退护栏

- **多轮与重排缓存收益**：多轮对话（`chat` / `tutor` / `quiz`）与同会话笔记体裁重排维持高前缀缓存命中，后台碎片记忆调用与整理死循环显著削减，且保持既有 `eval_suite` 与全量隔离 `pytest` 零回退。
- **优雅降级与可回退**：老版本存档缺 `teaching_style` 或 `home_layout` 时由校验器自动回退默认值；纯断网或检索无果时事例实图平滑回退至内置交互图解；单次文件夹重命名或无痕会话清理均受事务与目录边界保护，支持安全回退而不损用户主权笔记资产。
