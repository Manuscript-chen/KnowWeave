# 知络 KnowWeave · 本地优先 AI 学习与知识库工作台

面向大众用户的本地优先 AI 学习与笔记应用（支持完整中英双语），采用简洁细线与纸墨配色，把 **今日计划**、**AI 导师对话**、**Obsidian 兼容本地笔记**、**三级知识网**、**练习与全学段资料商城**、**网课伴学** 和 **桌面手机加密同步** 串在一个工作台里。

> **快速接手**：先读 [HANDOFF.md](./HANDOFF.md)（5 分钟了解现状、文档权威顺序、最新实测指标与待办）。
>
> **当前基线（v0.4.1 / 2026-12-23 核验）**：本仓库托管知络全栈业务代码（`backend/`、`frontend/`、`mobile/` 原生壳、轻量离线种子包 `knowweave-content-packs/`）、四层自动化预检门禁（[scripts/preflight.py](./scripts/preflight.py)、[.githooks/pre-commit](./.githooks/pre-commit)、[.github/workflows/preflight.yml](./.github/workflows/preflight.yml)）、代码评审规范（[CODING_STANDARDS.md](./CODING_STANDARDS.md)）、领域词表（[GLOSSARY.md](./GLOSSARY.md)）、11 份架构决策记录（[docs/adr/0001–0011](./docs/adr/)）、产品与设计规范（[PRODUCT.md](./PRODUCT.md) 与 [DESIGN.md](./DESIGN.md)）、`docs/plans/00–21` 专项设计，以及 **27 张工单（[docs/tickets/](./docs/tickets/)：`01`–`25` 与 `27` 已关闭，`26` 已过全部自动化门禁、仅待人工 Release 签名与安卓真机验收）**。个人数据库、虚拟环境、移动端派生拷贝 `mobile/www/` 与密钥文件均由 `.gitignore` 严格隔离。

## 核心文档索引

- **[项目交接总览](./HANDOFF.md)**：最新实测指标、文档优先级、当前工作区状态与常用命令。
- **[产品定位与边界](./PRODUCT.md)**：公开版功能范围、七大一级导航、网课伴学、全学段资料商城、草稿箱审核与隐私红线。
- **[视觉设计系统与令牌规范](./DESIGN.md)**：书卷、纸墨、素白 3 套纯令牌皮肤、桌面左侧栏与手机端 `≡` 统一侧滑抽屉、CSS `@layer` 分层、动效与外观设置规范。
- **[领域词表](./GLOSSARY.md)**：全站统一业务名词与禁用歧义词对照表。
- **[架构决策记录（ADR 0001–0011）](./docs/adr/)**：记录加密同步与外部中继拆分、双轨掌握度、单会话工程模式、V6 记忆隔离、双轨配额与本地模型锁、分步白板与 `plan_state`、合规网课与草稿箱、零构建 CSS `@layer` 与英文错误码，以及 KV 缓存 v2、双源事例图热工具、手机端方案 2 抽屉、`MEMORY.md` 可编辑学习画像、手机独立端全面解耦与 `safe_stream` 流式下载队列等关键决策。
- **[总架构与板块规划书](./docs/总架构与板块规划书.md)**：四层架构、七大板块分工、核心源码推演、全局约束红线与四层质检体系。
- **[专项子方案（`docs/plans/00–21`）](./docs/plans/)**：按模块拆分的 22 份详细设计、全站参数字典与历史 192 条问题台账。
- **[技术栈清单](./docs/技术栈.md)**：经实码核验的后端、C++17 加速核、零构建前端、Windows 桌面壳与 Android Capacitor 6 组件清单。
- **[更新日志](./CHANGELOG.md)**：Keep a Changelog 格式版本记录，作为 GitHub Releases 与应用内检查更新的统一来源。

## 一键启动（独立桌面 App）

- **Windows 独立桌面客户端（WebView2 无边框壳）**：直接双击仓库根目录下的 **`知络 KnowWeave.exe`**。
  - 默认仅监听本机回环地址（在配对加密模式下按白名单放行局域网同步与安全远控），内置 Windows Job Object，关闭主窗时自动回收后台进程；
  - 顶栏随浅色、深色与 3 套皮肤同步变色，支持单实例置顶、记忆窗口位置大小、外链交系统默认浏览器打开；
  - 支持 `--devtools` 或 `KW_DEVTOOLS=1` 按需开启开发者工具。
- **重新编译 Windows 桌面壳**：运行 `backend\native\build_desktop.bat`；制作免本机 Python 安装器与便携包见 `scripts/build_embedded_python.ps1` 与 `packaging/windows/installer.iss`。
- **命令行启动**：双击 `start.bat` 或 `start_lan.bat`，或运行：

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8765
```

然后在浏览器打开 **http://127.0.0.1:8765/**。

## Android 手机端适配与双端加密同步

仓库内置 Capacitor 6 Android 工程（`mobile/`），最低要求 **Android 6.0（API 23+）**，与桌面端共用同一套零构建 `frontend/` 页面：

- **两种使用方式**：
  1. **日常随身学习与离线直连**：出门断网也能复习闪卡、看笔记、记想法、直连云端模型提问与手标掌握度；
  2. **扫码配对后的远程终端**：同 Wi-Fi 下通过 mDNS 自动发现或扫码配对，建立应用层端到端加密信封（X25519 + AES-256-GCM），自动同步数据库，并开放白名单设置调整与隔离沙箱内的教学代码运行（绝不传明文 API 密钥，不开放任意系统命令；家用 NAS WebDAV 私网连接需显式开启开关；**官方公网中继作为独立外部工程另行立项**；已淘汰旧版 USB `adb reverse`）。
- **改动前端后同步打包**：运行 `mobile\build_apk.bat`（自动同步 `frontend/` 到 `mobile/www/` 并构建 APK；`scripts/preflight.py` Layer 3B 负责校验 `frontend/`、`mobile/www/` 与 Android 打包资源的 SHA-256 一致性）。

## 目录结构

```text
HANDOFF.md                             项目交接总览（最新实测指标、文档优先级与待办）
AGENTS.md / CODING_STANDARDS.md        Agent 导航指针、Rule ↔ Enforcer 表与代码评审规范
GLOSSARY.md / PRODUCT.md / DESIGN.md   领域词表、产品边界与视觉设计规范
CHANGELOG.md / version.json            统一版本真源（v0.4.1）与 Keep a Changelog 更新日志
docs/agents/                           工单流程、分诊标签与领域文档读取约定
docs/总架构与板块规划书.md             全站架构总纲与核心源码推演
docs/新版项目总规划与任务排期_20261213.md  阶段总排期与 01–27 工单映射
docs/adr/                              11 份核心架构决策记录（ADR 0001–0011）
docs/plans/00–21                       22 份专项设计、参数字典与历史问题台账
docs/tickets/                          27 张垂直切片与重构工单（01–27）
scripts/preflight.py                   四层自动化预检门禁（支持 --fast 与 --check-only）
.githooks/ & .github/workflows/        本地 pre-commit 钩子、CI 门禁与自动发版流水线
backend/                               Python 3.13 + FastAPI（107 模块 / 11 路由域 / 325 路由）+ C++17 kw_accel + 77 套 pytest 与 34 项 eval_suite
frontend/                              零构建原生 ES Modules（57 模块）+ 4 份分层 CSS（181 令牌）+ WebGL2 + WASM
mobile/                                Capacitor 6 Android 工程（API 23+，www/ 由 sync_web.mjs 派生）
packaging/                             Windows Inno Setup 6 安装器脚本
knowweave-content-packs/               轻量开源离线种子内容包（<= 8 MB）
```

## 核心能力一览

1. **今日动态主线与多能力对话联动**
   - 今日首页不再锁死开箱所选专业，只要在对话、笔记或网课里开始学新方向，当天主线、学习路径、前置补漏与必复习卡片会实时跟着更新，并支持分段 `7:5` Bento 拼图拖拽排版。
   - 聊天输入栏精简为 3 组核心控件（左侧 `+` 聚合菜单、中间净输入框和可撤销胶囊、右侧语音与发送），支持分步白板（取消 4 句正文字数锁）、参考库引文、双源本地缓存事例实图、互动函数滑块、内嵌可运行代码题、按需 `plan_state` 多步清单、临时无痕对话，以及单会话隔离的工程项目模式（红绿 diff 确认落盘 + 一键撤回 + 敏感路径硬锁）。
2. **七大统一一级导航、三级知识网、网课伴学与资料商城**
   - 桌面左侧栏与手机统一顶栏 `≡` 侧滑抽屉（可选悬浮快捷球默认关闭）保持完全一致的七项入口：**`今日`、`对话`、`笔记`、`知识网`、`练习`、`网课`、`设置`**。
   - 笔记支持文件夹原子重命名与安全删除、外部改盘监听和脏草稿保护；知识网呈现“L1 学科 → L2 分支 Tag 与概念 → L3 具体笔记与未创建双链”三级结构，支持 Obsidian 组合查询、矿物墨色组、力导向滑块、生长时间轴与双轨掌握度。
   - 网课支持本地音视频播放、公开课程字幕抓取及防盗网页分屏听写伴学；练习顶栏内置全学段资料商城，支持免登录公开网页和 PDF 抽题以及任意目标语言翻译，**所有 AI 生成的笔记、闪卡和题目必须先过草稿箱由用户确认后再入正式库**。
3. **个性化设置、可编辑 `MEMORY.md` 与可扩展工坊**
   - 设置页顶部提供“自定义知络”四大分区：个性与讲解风格、本地可编辑 `MEMORY.md` 学习画像（支持直接编辑和自然语言“询问或更新”）、图解与事例配图单源控制，以及技能与扩展管理。
   - 内置 7 款核心插件与自定义技能清单，支持工具三档审批（自动、询问、禁止）、多技能叠加与 6 套导师人设。
4. **双轨预算、高命中 KV 缓存与本地安全自愈**
   - 优先引导云端模型与包月套餐，通用支持 Ollama、LM Studio、llama.cpp、vLLM、SGLang 等 OpenAI 兼容本地服务，且未显式选中本地模型时后台严禁私自唤醒本地推理；包月限次/Token 进度条与按量金额上限分轨控制。
   - 底层采用只追加前缀 KV 缓存架构 v2，减少多轮对话与笔记重排时的冷计算；V6 记忆独立隔离于 `_memories/`；本地两连崩自动进入安全自愈，仅允许用户手动导出脱敏故障包，不做后台静默上传。

## 自动化四层门禁与 Git 钩子

1. **首次克隆激活本地 pre-commit 钩子**（提交前自动运行 `scripts/preflight.py --fast`）：

```powershell
git config core.hooksPath .githooks
```

2. **开发内循环（`--fast`）与发版前全量四层门禁**（自动隔离临时库与端口，绝不触碰 `8765`/`8767`）：

```powershell
# 极速快检（Layers 1A / 2 / 3；加 --check-only 可只读核验 mobile/www SHA-256）
backend\.venv\Scripts\python.exe scripts\preflight.py --fast
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only

# 完整四层门禁（追加 Layer 1B 全量隔离 pytest 与 Layer 4 桌面/手机双视口 Chromium 冒烟）
backend\.venv\Scripts\python.exe scripts\preflight.py
```

3. **按需运行单个后端测试文件**：

```powershell
$env:PYTHONPATH = "backend"; $env:KW_TESTING = "1"; $env:NO_PROXY = "127.0.0.1,localhost"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_release_packaging_and_four_layer_gate.py -q
```
