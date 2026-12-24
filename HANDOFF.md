# 知络 KnowWeave · 项目交接总览（2026-12-23）

本文件是仓库的统一交接入口，用于让接手人或 Agent 在五分钟内摸清当前代码真值、文档优先级、已解决与待办事项，以及开发和发版门禁。

## 1. 一句话看懂这个项目

知络（KnowWeave）是一款本地优先、中英双语（`zh-CN` / `en`）的个人 AI 学习与笔记工作台，同一套零构建前端同时跑在 **Windows 独立桌面壳**（`知络 KnowWeave.exe`，WinForms + WebView2）、**桌面浏览器**和 **Android 6.0+ 手机壳**（Capacitor 6）上。用户所有笔记直接以标准 Markdown 存在本机硬盘（与 Obsidian 双向互通），AI 聊天、复习计划、三级知识网、练习商城和网课伴学共用同一份本地 SQLite 数据库。

## 2. 当前实测基线（2026-12-23 核验）

| 维度 | 现行真实状态 | 核验来源 |
|---|---|---|
| **版本号** | `v0.4.1`（Android `versionCode = 5`） | `version.json`、`scripts/sync_version.py` |
| **后端服务** | Python 3.13 + FastAPI：`107` 个 Python 模块、`11` 组路由共 `325` 条 OpenAPI 路径与 `390` 个方法（前端 `662` 处调用全对齐）、`net_guard.safe_stream()` 流式出网网关、`total_changes` 事务级内存读缓存、C++17 加速核 `kw_accel.dll` | `scripts/preflight.py` Layer 3D / 3I |
| **本地数据库** | SQLite WAL：`52` 张业务表（含 FTS5 影子表共 `67` 张），`PRAGMA user_version = 4`（含高频大小写与归档复合索引） | `backend/app/db.py`、Layer 1A |
| **零构建前端** | `57` 个原生 ES Modules（`812` 条具名导入）与 `21` 份本地第三方库、`4` 份分层 CSS（`11` 个 `@layer`、`181` 个令牌、`0` 生效毛玻璃、`0` 业务 `!important`） | Layer 3C / 3E |
| **双端资源同步** | `frontend/`、`mobile/www/` 与 `mobile/android/app/src/main/assets/public/` 共 `189` 份文件 SHA-256 完全一致（含 `mobile_seed_catalog.json`） | Layer 3B |
| **错误码与双语** | `535` 个后端 + `16` 个前端 `ERR_*` 错误码（共 `556` 条映射），后端 `0` 中文异常，`i18n_phrases.js` SHA-256 冻结锁定 | Layer 3G |
| **测试与评测** | `77` 个 pytest 测试文件、`34/34` 项 Harness 离线评测 `eval_suite`、28 站双端 `U1–U12` 巡检 `0 error`、静默异常棘轮 `59/87` | `pytest`、Layer 2 / 3I-3 / 4 |
| **工单完成度** | 主仓 `27` 张工单中 `01`–`25` 与 `27` 已验收关闭；`26` 全部自动化门禁通过，仅待人工 Release 签名与安卓真机实测 | `docs/tickets/README.md` |

## 3. 文档权威顺序（出现分歧以靠前者为准）

仓库里既有现行文档，也保留了早期归档草案，接手时按以下顺序查：

1. **现行宪法与决策（最高权威）**：
   - 领域名词：[GLOSSARY.md](./GLOSSARY.md)
   - 产品边界：[PRODUCT.md](./PRODUCT.md)
   - 视觉与交互规范：[DESIGN.md](./DESIGN.md)
   - 架构决策记录：[docs/adr/0001–0011](./docs/adr/)（注意：`0010` 已修订 `0009` 中搜图冷工具与聊天栏图解开关；`0011` 确立手机独立端解耦、`net_guard.safe_stream` 流式出网与电脑端三处下载提速）
   - 工程门禁与评审规范：[AGENTS.md](./AGENTS.md)、[CODING_STANDARDS.md](./CODING_STANDARDS.md)
2. **全局结构与排期**：
   - [docs/总架构与板块规划书.md](./docs/总架构与板块规划书.md)
   - [docs/技术栈.md](./docs/技术栈.md)
   - [docs/新版项目总规划与任务排期_20261213.md](./docs/新版项目总规划与任务排期_20261213.md)
   - [CHANGELOG.md](./CHANGELOG.md)
3. **专项细节与外部立项**：
   - 22 份分模块设计蓝图：`docs/plans/00–21`（其中 `00` 为模板，`21` 为历史 192 项问题台账）
   - 工单明细：`docs/tickets/issues/01–27`
   - 官方公网中继外部子工程交接：[docs/官方公网中继外部子工程立项书_20261213.md](./docs/官方公网中继外部子工程立项书_20261213.md)
   - 离线架构学习站：[docs/onboarding/index.html](./docs/onboarding/index.html)
4. **已归档草案（不再作为开发依据）**：
   - `backend/SPEC.md`、`frontend/FRONTEND_SPEC.md`、`docs/方案书.md`、`docs/技术架构.md`、`docs/前端设计规范.md`、`docs/自适应教学方案.md`、`docs/记忆与上下文方案.md`、`docs/全面体验与技术栈体检报告_20261210.md`。

## 4. 七大板块与核心设计约定

桌面左侧栏与手机主导航统一为固定七项：**`今日`、`对话`、`笔记`、`知识网`、`练习`、`网课`、`设置`**（资料商城收在 `练习` 顶栏页签和紧凑小窗内）。

- **双端导航与手机独立解耦（ADR-0010 / ADR-0011 现行口径）**：桌面端（`>= 861px`）固定左侧栏；手机端（`<= 860px`）默认采用**方案 2**——全站 7 页统一 `48px` 顶栏 + 左上角 `40×40px` `≡` 按钮，点开滑出完整共享侧滑抽屉（`#sidebar.mob-open`），圆形悬浮球退为设置内可选开关 `interaction.floating_ball`（默认关闭，关闭时严格 `pointer-events: none; visibility: hidden;`），继续禁用 `#mobileTabbar`。手机独立端与电脑后端全面解耦：冷启动零局域网盲扫、`offline_api.js` 契约对齐防白屏、内置 `mobile_seed_catalog.json` 15 套离线种子包、直连云端模型与 4 科普图源；存储提醒横幅 `.kw-guard-banner.is-warn` 手机端稳停顶部安全区并在对话页自动隐身避让（支持 7 天抑制与“去备份”解耦文案）。
- **今日**：打开不额外调大模型；支持跨专业实时改道、图钉锁定、目标累计进度 `goal_progress`、分段 `7:5` Bento 拼图拖拽与 `00:00` 可调切日时间 `logical_today()`。
- **对话与 Harness**：双端精简为 3 组核心控件且防高度回跳的聊天输入栏（桌面 1→40 字与 IME 合成零回落、手机两层 `>= 44px` 大输入舱零回落）；AI 回复统一 3 椭圆原子头像（`ICONS.tutorMark`），`bgMotion=0` 下保留傅里叶本轮微动效（`mountEpicycleSpinner`）；分步白板不设 4 句字数锁；3 步以上复杂任务在末尾挂 `plan_state`；`parseLenientBlockJson` 宽松容错恢复含未转义引号/单反斜杠 LaTeX 的题目块；支持单会话隔离的工程项目模式（红绿 diff 审批 + 回滚 + 敏感路径硬锁）和零读写临时无痕对话（`incognito`）；底层采用只追加前缀 KV 缓存 v2（`frozen_prefix`、隐藏 `wire_context`、离散水位微压缩、128K 大窗分层压缩底线 `64K/56K` 及 `45s` 超时、`<study_memory>` 中性记忆标签、11 个固定热工具零动态 `enum`）；`write_note_outline(create)` 草稿免阻塞直通；权威事例实图走热工具 `search_visual_example`（Wikimedia 主源 + Bing CN 兜底与长查询缩词重试，经 `net_guard` 落盘本机 `visual_cache/`，前端只放行 `/api/media/visual-cache/<hex>` 并以真无外框 `.kw-inline-figure` 与自然折行公式图注呈现），且 5 档双端个性化教学调教均已通过云端实测验证。
- **笔记与三级知识网**：本地 Markdown 与 Obsidian 互通，默认深度逻辑体裁 `deep_logic`，支持文件夹单事务重命名与三种安全删除、外部改盘监听和脏草稿保护；知识网呈现“L1 学科 → L2 分支 Tag 与概念 → L3 具体笔记与未创建双链”三级拓扑；掌握度统一走 `record_concept_event()`（被动阅读封顶 `0.72`，测验、闪卡复习、笔记理解自测与费曼复述全路径主动晋升掌握度，同时支持用户手标掌握）。
- **练习、网课、设置与电脑端三处下载提速**：AI 生成的笔记、闪卡和题目全部先入草稿箱（`study_drafts`），用户确认后再写正式库；桌面资料商城经 `net_guard.safe_stream` 支持多镜像 CDN 优先、5 路并发流式拉取与可视化下载队列（`StoreDownloadJob` + 顶栏 `.kw-dl-queue-panel` + 卡片实时进度/取消）；网课支持本地媒体、公开字幕抓取和防盗网页分屏听写；设置页顶部为“自定义知络”4 大分区（个性与讲解风格、本地可编辑 `MEMORY.md` 学习画像与“询问或更新”、图解与事例配图单源、技能与扩展），关于页升级流式版本更新暖纸传输卡（`UpdateStageJob` + 增量 SHA-256 + 取消清 `.tmp`）；Windows 原生安装向导 `installer.cs` 支持 4 源 PyPI 并发测速、64 KB 字节加权平滑解压、磁盘空间检测、可中止流式日志与 4 步暖纸向导。
- **隐私与预算红线**：`_private` 与 `airgapped_offline` 双独立开关；所有外联强制走 `net_guard.py` 防 SSRF；包月配额与按量金额分轨控制，未选中本地模型时后台严禁私自唤醒本地模型；缺少真实向量模型时仅做关键词检索，绝不写假向量；V6 长期记忆隔离于 `_memories/`；零静默遥测，仅允许用户手动导出脱敏故障包。

## 5. 当前工作区状态与剩余事项

- **Git 工作树现状**：当前本地工作树在 `9338ad8` 之上包含 2026-12-20 至 12-22 的完整迭代（v0.4.0 桌面发版与检查更新、`motion.js` / `shortcuts.js`、ADR-0009 KV 缓存 v2 与个性化风格、ADR-0010 全站 7 页视觉一致性与移动端方案 2 抽屉 / `MEMORY.md` / 双源热搜图、Round 3 全量收口含手机独立端解耦 / 无框实图 / 输入舱防跳 / 5 档双端个性化，以及 ADR-0011 `net_guard.safe_stream` 与电脑端 3 处下载提速重构），全部 4 层门禁与 28 站 `U1–U12` 巡检均已签发 PASS，尚未统一 commit，改动时注意避免误覆盖无关更改。
- **唯一待人工完成的发版步骤（工单 26）**：配置正式 `.jks` 签名证书后执行 `mobile\build_apk.bat release`，并在一台实体 Android 6.0+（API 23+）手机上完成安装、硬件 Keystore 读写与扫码配对同步验证。
- **独立外部子工程（不阻塞客户端发版）**：官方公网中继服务器 `EXT-01`（详见 [立项交接书](./docs/官方公网中继外部子工程立项书_20261213.md)）。
- **9 角色 30 天实战测试工程（可无缝接手续跑）**：全部角色卡、纯相对路径脚本与本地隔离存档已独立收纳至 [campaign_30d_lab/README.md](./campaign_30d_lab/README.md) 与 [campaign_30d_lab/STATUS.json](./campaign_30d_lab/STATUS.json)（已完成 P01/P02/P07，当前安全暂停于 P03 林同学 Day 24，其他 AI 打开即续跑）。

## 6. 日常开发与验收命令

```powershell
# 1. 首次克隆激活本地 pre-commit 钩子
git config core.hooksPath .githooks

# 2. 改过 frontend/ 后同步到 mobile/www/ 和 Android assets
node mobile\scripts\sync_web.mjs

# 3. 极速门禁（约 15 秒，加 --check-only 不修改工作树）
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only

# 4. 完结前完整四层门禁（隔离端口与临时目录，绝不碰 backend/data 与 8765/8767）
backend\.venv\Scripts\python.exe scripts\preflight.py

# 5. 运行单个后端测试文件
$env:PYTHONPATH="backend"; $env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_expression_and_presets.py -q
```
