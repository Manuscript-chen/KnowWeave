# 知络 KnowWeave · AI 学习 × 知识脉络全栈系统

面向公开用户的本地优先 AI 知识库与跨端自适应学习系统（支持完整中英双语），以 **Line & Inversion（线与反演）** 几何纸墨美学为视觉语言，贯通 **今日动态主线**、**多能力协奏对话与 Harness**、**Obsidian 兼容本地笔记库**、**双轨知识脉络网**、**全学段资料商城与自适应练习**、**网课伴学** 及 **双端加密互联**。

> **当前仓库定位（v6.0 公开发行候选）**：[Manuscript-chen/1](https://github.com/Manuscript-chen/1) 托管了知络全栈业务源码（`backend/`、`frontend/`、`mobile/` 原生壳、轻量离线种子包 `knowweave-content-packs/`）、四层自动化预检总门禁（[scripts/preflight.py](./scripts/preflight.py) 及其本地 Git 钩子 [.githooks/pre-commit](./.githooks/pre-commit) 与 CI 工作流 [.github/workflows/preflight.yml](./.github/workflows/preflight.yml)）、代码评审规范（[CODING_STANDARDS.md](./CODING_STANDARDS.md)）、领域词表（[GLOSSARY.md](./GLOSSARY.md)）、架构决策记录（[docs/adr/](./docs/adr/)）、产品与设计宪法（[PRODUCT.md](./PRODUCT.md) / [DESIGN.md](./DESIGN.md)）、`docs/plans/00–21` 蓝图以及 **27 张垂直切片工单（[docs/tickets/](./docs/tickets/)，`01`–`25` 与 `27` 已验收关闭，`26` 已过全部自动化四层门禁、待人工 Release 签名与真机验收）**。本地大型用户库、虚拟环境、移动端派生拷贝 `mobile/www/` 与密钥文件均已通过 `.gitignore` 严格隔离。

## 规划体系索引（Phase 2–4 核心蓝图）

- **[产品定位与品牌约束](./PRODUCT.md)**：公开发行自适应学习平台边界、7 项一级导航、网课伴学、全学段资料商城、全产物草稿箱审核及隐私红线。
- **[视觉设计系统与令牌规范](./DESIGN.md)**：书卷 / 纸墨 / 素白 3 套纯令牌皮肤、移动端功能球、桌面双栏、CSS `@layer` 分层治理、动效物理与 8 项外观交互分层布局。
- **[领域词表](./GLOSSARY.md)**：全站统一业务词根与禁用歧义词对照表。
- **[架构决策记录（ADR 0001–0008）](./docs/adr/)**：记录加密远程信封与外部公网中继拆分、双轨掌握度与手动覆盖、工程会话红绿对比隔离、V6 记忆隔离、包月配额与后台本地模型锁、分步白板去锁与 `plan_state`、合规资料抓取与草稿箱、零构建 CSS `@layer` 与后端英文错误码改造等不可逆关键取舍。
- **[总架构与板块规划书](./docs/总架构与板块规划书.md)**：六大子架构分工、7 大一级目的地耦合契约、全局约束红线、实码校准与四层测试门禁。
- **[专项子方案（`docs/plans/00–21`）](./docs/plans/)**：
  - `00` 编写模板 · `01–05` 业务资产域（今日动态改道 / 笔记兼容 / 图谱与手标掌握度 / 练习沙箱 / 全学段资料商城）
  - `06–09` AI 底座域（V6 记忆与缓存 / 轻纯净 RAG / 合规联网与 SSRF 护栏 / 云端主力模型与双轨预算锁）
  - `10–12` Harness 与多媒体域（`plan_state` 与项目协同 / 分步白板去锁与温和习惯卡 / 合规网课在线伴学）
  - `13–16` 视觉与双语域（CSS `@layer` 视觉系统 / 门把手交互与 8 项设定 / WebGL2 与图谱动画 / 中英全链路双语错误码架构）
  - `17–18` 跨端同步域（桌面与 Android 6.0+ 壳 / 端到端加密信封同步与 `.conflict` 防丢）
  - `19–21` 参数总字典、安全隐私门禁（含脱敏故障包）与 192 条历史问题追踪。
- **[技术栈清单](./docs/技术栈.md)**：真实核验的后端、C++17 原生加速核、前端 ES Modules、桌面 WebView2 壳与 Android Capacitor 6 组件版本清单。

## 一键启动（独立桌面 App）

- **Windows 独立桌面客户端（WebView2 内嵌无边框壳）**：双击项目根目录下的 **`知络 KnowWeave.exe`**。
  - 统一默认监听本机配置（支持按需在受控加密配对模式下对局域网放行同步与白名单远控），内置 Windows Job Object 随主窗关闭自动清理子进程；
  - 采用无边框自绘精简顶栏（跟随浅色/深色与 3 套纯令牌皮肤实时变色），支持单实例置顶聚焦、记住窗口位置大小、外链自动交由系统默认浏览器打开；
  - WebView2 托管接口库已内嵌进 exe；支持 `--devtools` 或 `KW_DEVTOOLS=1` 按需开启 DevTools。
- **重新编译 Windows 桌面壳**：运行 `backend\native\build_desktop.bat`。
- **命令行启动**：双击 `start.bat` / `start_lan.bat`，或执行：

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8765
```

浏览器访问 **http://127.0.0.1:8765/**。

## Android 手机端适配与双端加密互联

项目集成 Capacitor 6 Android 工程（`mobile/`），`minSdkVersion` 升级要求 **Android 6.0（API 23+）**，共享同一套无构建 `frontend/` 核心与后端能力：

- **定位与安全互联**：
  1. **轻量随身端 + 离线直连**：支持断网学习复习、独立云端模型提问与手标进度；
  2. **配对全能远程终端（同 Wi-Fi mDNS 自动发现 / 扫码配对 / 自建穿透）**：桌面默认处于可配对状态，扫码验证后双方建立**应用层端到端加密信封通道**，自动双向互转数据库并开放白名单桌面设置调整及防爆沙箱教学代码运行（严禁传输明文 API 密钥或任意主机命令；WebDAV 家用 NAS 私网连接采用显式开关校验；**官方公网中继服务端作为独立外部后端工程另行立项**；不再提供过时的 USB `adb reverse` 模式）。
- **改前端后打包同步**：运行 `mobile\build_apk.bat`（自动同步 `frontend/` 至 `mobile/www/` 并构建 APK；`frontend/` ↔ `mobile/www/` SHA-256 零漂移校验由 `scripts/preflight.py` Layer 3B 执行，可用 `--check-only` 做只读核验）。

## 目录结构

```text
AGENTS.md / CODING_STANDARDS.md        Agent 导航指针、Rule ↔ Enforcer 表与评审判断规范
docs/agents/                           工单追踪、分诊标签与领域词根读取规则
GLOSSARY.md / PRODUCT.md / DESIGN.md   唯一领域词表、公开版产品定位与「线与反演」设计宪法
docs/总架构与板块规划书.md             全站架构总纲与阶段 2–4 落地收口路线
docs/新版项目总规划与任务排期_20261213.md  阶段总排期与 01–27 工单映射台账
docs/adr/                              核心架构决策记录（ADR 0001–0008）
docs/plans/00–21                       22 份专项规划、参数字典与 192 条历史问题台账
docs/tickets/                          27 张垂直切片与 Expand–Contract 工单（01–27）
scripts/preflight.py                   零端口冲突四层发版预检总门禁（支持 --fast 极速内循环与 --check-only 只读核验）
.githooks/ & .github/workflows/        本地 pre-commit 极速钩子与 GitHub Actions 四层 CI 门禁
backend/                               Python 3.13 + FastAPI（11 路由域 / 305 OpenAPI 路由）+ C++17 kw_accel + 63 套隔离 pytest 回归套件与 33 项 Harness eval_suite
frontend/                              零构建原生 ES Modules（47 模块）+ 原生 CSS @layer（frontend/css/tokens.css，150 令牌）+ WebGL2 + WASM
mobile/                                Capacitor 6 Android 工程（API 23+，`www/` 由 sync_web.mjs 构建派生）
knowweave-content-packs/               轻量开源合法离线种子内容包（<=8 MB）
```

## 核心特性总览

1. **「今日动态主线 ↔ 多能力协奏对话」闭环**：
   - 今日主线打破开箱预设专业锁定，根据当天真实在学领域（即使跨学科零基础提问）实时重构剩余计划路径与前置补漏；
   - 对话支持自由选模型、挂载参考库 RAG、工程项目对话勾选文件“边学边干”（红绿差异预览确认+撤回，锁死密钥目录）、解除 4 句限制的分步白板协奏、内嵌可展开代码题、按需 `plan_state` 多步断点清单、语音与文件上传。
2. **「7 项统一一级导航 + 三级知识脉络网 + 合规网课伴学 + 资料商城」**：
   - 桌面左侧栏与手机功能球全面统一为 **`今日 / 对话 / 笔记 / 知识网 / 练习 / 网课 / 设置`**；知识网支持「L1 学科 → L2 分支 Tag / 概念 → L3 具体笔记 / 未创建双链」真实三级拓扑、Obsidian 组合查询/色组/力导向滑块/生长时间轴与双轨掌握度；网课支持本地媒体无缝播放、公开字幕拉取及防盗页面分屏听写伴学、卡点实时问 AI；
   - 练习与资料商城覆盖幼儿园至考研竞赛开源经典包与基础文献箱，支持公共网页/PDF 抽题与自定义任意目标语言翻译，**所有 AI 产出经草稿箱用户确认后入正式库**。
3. **Agent Harness 全套可扩展工坊**：
   - **内置 7 款核心插件**（`⊞` Obsidian 桥接、`∮` 欧拉符号工坊、`⊗` 跨学科同构棱镜、`⧖` FSRS 闪卡导出器、`⇄` 费曼反演镜、`⊢` 公理溯源守卫、`⟐` 逻辑因果链等）及 JSON 自定义清单；支持工具三档审批（自动 / 询问 / 禁止）、正交技能叠加与 6 套三语人格。
4. **双轨预算、V6 记忆与安全自愈**：
   - 首屏优先云端模型/包月套餐（无 Key 提供演示兜底）；未选中本地模型严禁后台私自唤醒本地推理；包月限次/Token 进度条与按量参考价上限分轨熔断；V6 独立记忆隔离 `_memories/`；纯本地两连崩自愈及用户自愿导出脱敏故障包。

## 自动化四层质量门禁与本地 Git 钩子

1. **首次克隆激活本地 pre-commit 钩子**（每次提交前自动运行 `scripts/preflight.py --fast`，约 6 秒覆盖静态卫生、双端 SHA-256、ES 语法、OpenAPI/CSS/i18n/Android 契约、隔离 SQLite `PRAGMA quick_check` 与 Harness `eval_suite`）：

```powershell
git config core.hooksPath .githooks
```

2. **开发内循环（极速门禁 `--fast`）与发版前全量四层门禁**（与 `.github/workflows/preflight.yml` CI 执行完全一致的单一命令，自动隔离临时库、绝不触碰端口 `8765`/`8767`）：

```powershell
# 极速内循环（Layers 1A / 2 / 3；加 --check-only 可只读核验 mobile/www SHA-256 不修改工作树）
backend\.venv\Scripts\python.exe scripts\preflight.py --fast
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only

# 全量四层发版门禁（追加 Layer 1B 全量隔离 pytest + Layer 4 桌面/手机双视口无头浏览器冒烟）
backend\.venv\Scripts\python.exe scripts\preflight.py
```

3. **按需运行单个后端测试集**（需隔离临时目录与 `KW_TESTING=1`）：

```powershell
$env:PYTHONPATH = "backend"; $env:KW_TESTING = "1"; $env:NO_PROXY = "127.0.0.1,localhost"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_release_packaging_and_four_layer_gate.py -q
```
