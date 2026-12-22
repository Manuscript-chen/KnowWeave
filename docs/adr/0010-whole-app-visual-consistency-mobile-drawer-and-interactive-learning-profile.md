# 全站 7 页双端视觉一致性重构、移动端统一侧滑导航抽屉、可对话更新学习画像与双源本地事例图热工具

**Status:** Accepted

## 背景

在 01 号学习者完整 30 天真实存档克隆的 46 张手机实拍体检（`390×844` 深浅双主题、`360×780` 窄屏与 `390×544` 软键盘态）与双端长程实测中，我们定位出四类必须统筹根治的结构性问题：

1. **手机端右下角常驻悬浮球四处遮挡且带出隐形点击黑洞**：实拍共检出 27 项移动端界面与交互缺陷（含 10 项 P0 严重问题）：右下角常驻功能球直接压死 6 个页面的高频操作按钮，并在隐藏态因后代 `#spiroCoreHit` 保留 `pointer-events: auto` 留下 `68×68px` 隐形点击黑洞；对话页逻辑链底抽屉塌缩至 `0px`、顶栏堆叠 4 层固定条且输入栏挤入 13 个外挂按钮；知识网 201 节点默认脉络树在窄屏首屏全白且 `#graphDrawer` 底缘因外壳 `mask-image` 透明透字；目标弹窗背景胶囊左右硬裁切且提交键滚出视野；13 处高频表单字号 `< 16px` 触发系统自动放大；笔记、练习、资料商城与网课存在元数据/筛选墙霸屏、微缩热区、桌面残留文案及双边框套娃问题。
2. **双端设置页巨卡墙拥挤且缺少可读可改的学习画像**：旧版外观设置页把 7 套字体大卡、手感卡、纹理卡与首页模块配置全平铺在一页，手机端连续滑动五六屏且控件换行错位；聊天栏外挂 3 个互相打架的图解开关（图解档位 / 分步白板 / 事例配图）；用户无法用自然语言查看系统究竟如何理解自己，也不能一句话直接修正目标、习惯与记忆。
3. **真事例图在国内网络受阻且冷工具两跳触发率偏低**：此前 `search_visual_example` 藏在 `COLD_TOOL_CATALOG` 需要模型先发现再调用，且只连单一 Wikimedia / Wikipedia 源，部分国内网络直连易超时或遭非联系式 UA 拦截，导致模型无法稳定产出本地缓存实图卡。
4. **后台一致性遗留缺陷**：通过代理路径创建的自造技能未触发前端实时刷新；嵌套在缩进列表或引用块内的围栏代码把 `#define` / `#include` / `#pragma` 误收入笔记标签库；AI 推荐标签粘连重复 `(学科)` 后缀；网课随堂笔记硬截课程标题当学科且草稿箱裸露 `media:ml_...` 原始编号。

## 决策

### 1. 移动端主导航切换为方案 2（统一左上角 `≡` 共享侧滑抽屉 + 可选悬浮球开关）

- **默认导航与可选增强分离**：在 `backend/app/config.py` `InteractionPrefs` 新增向后兼容字段 `floating_ball: bool = False`。移动端（`<= 860px`）默认彻底关闭右下角常驻悬浮球与底部唤出小点，改为全站 7 个一级页统一呈现 `48px` 单层顶栏与左上角 `40×40px` 圆形 `≡` 按钮（`.kw-mob-menu-btn`），点击滑出复用的 `#sidebar.mob-open` 共享主导航抽屉，完整承载全部 7 项一级目的地（`#mainNav`）、近期会话、新开/临时无痕对话与深浅色快切，不阉割任何桌面核心板块。
- **彻底封死隐形指针劫持**：仅当用户在“设置 → 按钮手感与界面密度”显式打开 `floating_ball` 时才挂载悬浮快捷球；所有隐藏态与淡出态在 `spiro.css` 中强制 `pointer-events: none; visibility: hidden;` 并将 `#spiroCoreHit` 移出键盘焦点序列（`tabindex="-1"`），彻底消除点击黑洞。继续严格禁止底部常驻标签栏 `#mobileTabbar`。
- **门禁与回归测试同步升级**：同步更新 `scripts/preflight.py` Layer 4 与 4 份移动端集成测试——默认路径改走 `.kw-mob-menu-btn` → `#mainNav` 遍历全站 7 页并断言悬浮球零阻挡，专项测试显式打开 `floating_ball: true` 后继续校验 7 枚花瓣零裁切与字号合规，测试强度只增不减。

### 2. 全站 7 页双端视觉与直觉设计宪法、渐进披露与聊天栏 13→3 减负

- **全站统一视觉底线**：任何一级页首屏核心内容占比 `>= 75%`；严禁卡片套卡片的双层描边套娃；单屏可见区域至多保留 1 颗实心主色按钮；清除普通学习者界面的开发黑话（如“有界预算”“写前校验”“raw tools”“media:ml_...”）；默认折叠 0 条空学科胶囊墙、就绪态影音环境横幅、笔记只读态 `#Tag` 与 YAML 属性区、笔记目录标签云与资料商城多排筛选条。
- **统一空间动效与触控规范**：二级子页统一采用水平平滑推入/退出（`transform: translateX(...)`, `240ms var(--ease-out)`），移动弹出面板（逻辑链抽屉 `76dvh`、迷你资料商城、知识网筛选/图例）统一采用贴底全宽 Bottom Sheet（`bottom: 0`, `border-radius: 16px 16px 0 0`, `translateY`, `220ms var(--ease-out)`）；移动端所有可编辑 `<input>/<textarea>/<select>` 强制 `font-size >= 16px` 杜绝自动缩放；非焦点态 `:hover` 统一包入 `@media (hover: hover) and (pointer: fine)` 消除触屏粘滞；监听 `visualViewport` 在软键盘态通过 `.is-kb-open` 自动收起辅助横条；Markdown 表格统一包 `.kw-table-wrap` 横向滚动防中文竖排崩溃；知识网移动端大库默认采用 `force` 布局折叠学科枢纽配安全 `fitCamera` 根治全白，并移除 `#graphDrawer` 外壳 `mask-image`（仅作用于内部滚动体 `.graph-drawer-body`）根治底缘透字。（2026-12-22 修订注记：手机端共享侧滑抽屉切页改为同步瞬切消除关闭拖影；桌面端 Toast 改为右上角防遮挡浮层，避开顶部居中搜索与页面核心按钮。）
- **双端聊天栏 13→3 减负与桌面红线守卫**：双端聊天输入栏统一收敛为 3 组核心控件（左侧圆形 `+` 聚合菜单/抽屉、中间净输入框配按需可撤除的活跃轻胶囊、右侧语音与发送/停止），清除外挂在输入栏上的 3 个冲突图解开关；同时严格保留桌面端浮空微透明渐变 `.composer-dock`、`.messages-scroll` 底部渐隐、`#shaderBg` 位于 `#mainStage` 内的 L 型素雅外框与今日首页分段 `7:5` Bento `9px` 紧致间距。

### 3. ChatGPT 级设置架构与可对话更新的散文式“我的学习画像” API

- **清爽设置信息架构**：设置首页重构为顶部醒目的“自定义知络”入口卡 + 54px 分组单行列表（图标 + 标题 + 当前生效值摘要 + `›`，点击推入专属子页，彻底收拢原来 5 屏外观大卡，底层工具权限、钩子与诊断隔离进“高级选项”）+ 底部悬浮“搜索设置”胶囊（纯实色微影，0 `backdrop-filter`）。
- **“自定义知络” 4 大分区**：
  1. **个性与讲解风格**：基础语气 + 绝对等宽对齐的 4 根三档滑杆（`.kw-tri-seg`：语气温度、引导深度、标题和列表、事例图与类比）+ 4000 字全局自定义指令 + 折叠态且仅含真实数据的多行自适应分学科习惯；
  2. **我的学习画像与记忆档案（`MEMORY.md`）**：新增领域模块 `backend/app/learn/profile_summary.py` 与路由 `GET /api/learn/profile-summary`、`PUT /api/learn/profile-summary/markdown`、`POST /api/learn/profile-summary/update`（配套英文错误码 `ERR_LEARN_SUMMARY_INPUT_EMPTY`、`ERR_LEARN_SUMMARY_INPUT_TOO_LONG`）。学习画像升级为真正落盘本机的可编辑 Markdown 档案 **`MEMORY.md`**（“我的记忆档案”）：默认以 5 段自然散文（总览、学习方式与节奏、当前科目与目标、讲解与写作偏好、最近薄弱与关注点）呈现并带指纹缓存、离线确定性拼装与可选润色；支持前端 `[阅读 | 编辑 .md]` 直接手改落盘，用户手改版享有最高优先级、刷新绝不覆盖，并通过动态 `<user_memory_archive>` 块零 KV 缓存开销实时注入 T1 教学对话；严守 `reference_saved_memories` 隐私开关，底部保留“询问或更新”悬浮胶囊在写前自动保存画像快照，将日常口语联动分流为目标变更、习惯增改、记忆增忘或纯问答答复；
  3. **图解与事例配图**：单一事实源统一控制图解丰富度（精简文字 / 按需配图 / 每讲必配）、分步白板开关与真实事例图片卡开关；
  4. **技能与扩展**：顶部已启用紧凑图标行 + 无边框简洁开关列表 + 底部搜索胶囊。

### 4. 真事例图提升为固定静态热工具 + 双源本地缓存兜底 + P02 后台一致性修复

- **固定静态热工具不破 KV 缓存**：在 `backend/app/harness/protocol.py` 新增静态规格 `_spec_search_visual_example()`（仅 `query`、`en_query`、`limit`，0 动态 `enum`），将 `search_visual_example` 从冷门目录提升至核心固定热工具集（固定 11 个热工具，每轮 `tools` JSON 逐字节恒定不变），提示词直接引导按需调用，不再绕行 `discover_extra_tools` 两跳发现。
- **Wikimedia 合规主源 + Bing CN 国内直连兜底**：升级 `visual_examples.py` 为符合 Wikimedia Robot Policy 的联系式 User-Agent；仅当 Wikimedia / Wikipedia 主源返回 0 张可用真图或网络超时不可达时，自动触发 `_fetch_bing_cn_candidates`（`https://cn.bing.com/images/async`）国内直连兜底。双源下载一律强制走 `net_guard.safe_request(allow_lan=False, allow_loopback=False, max_redirects=3, check_airgapped=True)`、仅允许 `https://`、严格限制 `<= 6 MB` 与安全图片魔数/SVG 清零校验，落盘至 `data_dir()/visual_cache/` 并只向前端暴露 `/api/media/visual-cache/{cache_id}`；开启 `airgapped_offline` 时零外联短路回退至互动 `plot`（补齐 `markers` 关键点、滑块实时读数与触屏滑动）或分步白板。（2026-12-22 修订注记：`visual_examples` 补充长查询自动缩词重试，显著提升复合工科/理科学术词条实图命中率。）
- **P02 四项后端一致性打包修复**：`_manage_skill` 在直调与代理路径均标记 `skills_mutated` 并由 `agent.py` 推送 SSE `{"type": "skills_updated"}`，`GET /api/harness/skills` 默认过滤已归档技能；`vault/parser.py` 升级缩进与引用嵌套围栏识别并过滤 C/C++ 预处理指令标签与 6/8 位十六进制色码；`graph/curator.py` 清洗 AI 推荐标签粘连的 `(学科)` 后缀；`media/lessons.py` 规范化网课笔记学科且 `learn/drafts.py` 批量输出人类可读 `source_label`。

## 曾考虑方案

- **继续把右下角悬浮球保留为手机默认导航并不断叠加局部 CSS 避让补丁**：无法根治手机右下角高频控件冲突，且每新增抽屉或小窗就会反复出现遮挡和点击黑洞工程债。
- **在手机端启用固定底部 5 键标签栏 `#mobileTabbar`**：违背产品既定禁止底部栏的品牌契约与 Layer 3E 静态门禁，且仍会挤占 390px 竖屏与软键盘高度，并迫使 7 项一级目的地拆散藏匿。
- **继续把 `search_visual_example` 留在冷工具目录或仅依赖单一 Wikimedia 源**：两跳工具发现显著拉低真实配图意愿，且国内网络直连受阻时长期返回空结果。
- **在设置里直接平铺原始记忆条目表与完整 5 屏外观大卡片**：信息噪音过高，普通学习者难以一眼理解并自然校准系统对自己的认知。

## 约束与不变量

- **样式与门禁不变量**：维持 `0` 活跃 `backdrop-filter`、`0` 业务 `!important`、全部 CSS 归入 `@layer`、仅用 `tokens.css` 已定义令牌、严禁 `#mobileTabbar` 与 `<input type="color">`、0 彩色系统 Emoji、冻结 `frontend/js/i18n_phrases.js`（新增文案同步补入 `frontend/js/i18n_ui_en.js` 且 `/?lang=en` 零中文泄漏）。
- **缓存与安全不变量**：固定核心热工具清单 0 动态 `enum` 维持跨轮 KV 前缀 100% 稳定；`MEMORY.md` 通过动态 `<user_memory_archive>` 块注入 T1 对话且用户手改版享有最高优先级、刷新绝不覆盖；双源搜图下载严守 `net_guard` SSRF 拦截与 `airgapped_offline` 零外联；前端 `.kw-figure-card` 严禁放行非 `/api/media/visual-cache/[a-f0-9]{16,64}` 图片路径；学习画像更新前必存快照且严守 `reference_saved_memories` 开关。
- **桌面视觉资产不变量**：桌面端 `.composer-dock` 浮空微透明渐变、`.messages-scroll` 底部渐隐、`#shaderBg` 位于 `#mainStage` 内的 L 型外框与桌面今日 7:5 Bento `9px` 间距不得回退。

## 后果与回退护栏

- **移动端体验与双端一致性**：46 张手机体检暴露的 27 项问题全部逐一清零，全站 7 页在桌面宽屏与手机竖屏上拥有统一清爽的视觉语言与完整导航；习惯旧悬浮球的用户仍可在设置中随时打开 `interaction.floating_ball`。
- **可回退与离线韧性**：`GET /api/learn/profile-summary` 内置确定性本地拼装器，离线或无在线模型时立即可用；`POST /api/learn/profile-summary/update` 写前自动保存画像快照可随时回退；真事例图双源均无果或处于纯断网模式时平滑回退至内置可交互 `plot` 与分步白板，绝不报错或编造外部链接。
