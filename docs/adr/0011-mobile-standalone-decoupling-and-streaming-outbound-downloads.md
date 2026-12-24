# 手机独立端全面解耦、流式安全出网网关（`safe_stream`）与电脑端三处下载提速重构

**Status:** Accepted

## 背景

在第 3 轮 07 号手机通勤老张 30 天重度实测以及电脑端下载体验全量复盘中，我们识别出三类架构级边界缺陷：

1. **手机端与电脑后端耦合过紧导致独立冷启摩擦与离线契约断裂**：未配对电脑时，手机独立端在冷启动期间会盲扫局域网刷出大量失败连接；离线接口层 `offline_api.js` 中 `/api/learn/calendar` 返回字典而非数组，导致拥有本地笔记的老用户独立冷启进入今日页直接白屏；存储提醒横幅停在底部压住发送按钮且措辞仍绑定“去同步”；离线资料商城缺少内置种子目录。
2. **电脑端三处核心下载链路缺少流式传输、并发提速与透明队列**：
   - 资料商城把 GitHub Raw 排在 CDN 镜像之前且每文件串行死等超时，缺少后台并发队列以及实时网速、进度与取消能力；
   - 设置关于页版本更新用同步 `safe_request()` 整包读进内存（`resp.content`），既占内存又无分块进度、网速和取消清理；
   - Windows 原生安装向导（`backend/native/installer.cs`）未做国内 PyPI 镜像测速、解压按文件数粗跳、`RunCmd()` 静默卡死进度条且无法中止。
3. **聊天气泡实图框感过重、输入舱打字回跳与题目容错不足**：浅色纸面下带外框的实图卡割裂阅读流，390px 窄屏公式图注易被单行截断；逐字打字与中文 IME 合成态输入舱偶发高度回跳；模型输出含未转义引号或单反斜杠 LaTeX 的 `quiz` 块容易解析失败出现坏块。

## 决策

### 1. 手机独立端全面解耦（Standalone-First Mobile Architecture）

- **零电脑依赖与零局域网盲扫**：手机独立冷启动不再自动盲扫局域网或向本机 `/api/**` 发无效探测请求；`frontend/js/offline_api.js` 严格对齐 FastAPI 接口契约（含离线日历数组结构），确保已有本地笔记的老用户独立冷启动零白屏、零控制台报错。
- **离线种子目录与端侧直连**：新增 `frontend/data/mobile_seed_catalog.json`（15 套离线种子学习包，随 `sync_web.mjs` 同步至 `mobile/www/` 与 Android 资产共 `189` 份文件 SHA-256 一致），消除“请先连接电脑”死墙；手机端支持直接连接外部云端模型并完整兑现 5 档个性化教学调教，以及直连 4 科普图源执行事例图检索与优雅回退。配对电脑远程终端明确定位为纯可选的备份与隔离沙箱进阶能力。
- **顶部安全停靠与对话避让提醒横幅**：`.kw-guard-banner.is-warn` 在手机端固定停靠顶部安全区下方（`top: calc(var(--kw-safe-top) + var(--mob-topbar-h) + 8px)`），进入对话页（`#view-chat.active`）、打开侧抽屉或弹窗时自动隐身且 `pointer-events: none` 绝不挡发送按钮；按钮文案解耦为“去备份”，关闭后写入 7 天抑制时间戳。

### 2. 流式安全出网网关（`net_guard.safe_stream`）与电脑端三处下载提速重构

- **统一 Fail-Closed 流式出网网关**：在 `backend/app/net_guard.py` 新增 `@asynccontextmanager async def safe_stream(...)`，复用与 `safe_request()` 相同的 `airgapped_offline` 纯断网拦截、逐跳 Fail-Closed SSRF 校验和跨源重定向凭据剥离，并向调用方按块透传响应流，满足 Layer 3I-2 零裸出网门禁。
- **资料商城 CDN 优先并发引擎与 `StoreDownloadJob` 队列**：
  - 保留原有 `_candidate_remote_urls()` 2 元返回契约与同步 `POST /api/store/packs/{pack_id}/install` 向后兼容；
  - 新增 `_ordered_mirror_candidates()`（jsDelivr CDN → Fastly jsDelivr → GitHub Raw，带进程内线路亲和与失败冷却）、`asyncio.Semaphore(5)` 并发流式拉取（按原顺序归并）及后台任务队列 `StoreDownloadJob`；
  - 新增 4 条队列接口：`POST /api/store/packs/{pack_id}/install/start`、`GET /api/store/downloads`、`POST /api/store/downloads/{job_id}/cancel`、`POST /api/store/downloads/clear`（配套英文错误码 `ERR_STORE_DOWNLOAD_NOT_FOUND`、`ERR_STORE_DOWNLOAD_CANCELLED`），取消时绝不污染已安装列表并回滚空容器；前端提供顶栏下载队列浮板 `.kw-dl-queue-panel` 与卡片内三行实时进度 `.kw-dl-card-prog`。
- **关于页流式更新暂存与暖纸传输卡**：
  - `backend/app/updater.py` 经 `net_guard.safe_stream` 以 64 KB 分块落 `.tmp` 并同步增量计算 SHA-256（支持可选镜像前缀回退且绝不放宽校验），新增 3 条 loopback-only 接口：`POST /api/system/update/stage/start`、`GET /api/system/update/stage/{job_id}`、`POST /api/system/update/stage/{job_id}/cancel`（配套 `ERR_UPDATE_JOB_NOT_FOUND`、`ERR_UPDATE_CANCELLED`），取消时立即中断流并删除 `.tmp` 文件；
  - 设置 → 关于页以暖纸传输卡 `.kw-update-transfer-card` 实时呈现阶段、确定百分比、MB 进度、速率、剩余时间、SHA-256 校验摘要及取消/重试操作，切页再返回无缝续看。
- **Windows 原生 4 源镜像测速分步安装向导（严格保持 C# 5.0 兼容性）**：
  - `backend/native/installer.cs` 严格遵守 `.NET Framework 4.0` `csc.exe` 与既有 7 个程序集约束，保留原有 `RunCmd(...)` 方法签名及其超时 `p.Kill()` 契约，紧邻新增流式执行器 `RunCmdStreaming(...)` 与 `CancellationToken` 取消机制（可回收子进程树）；
  - 集成 4 源 PyPI 并发 `HEAD` 测速（清华、阿里云、中科大、PyPI 官方）自动择优与顺延容错、64 KB 字节加权平滑解压与实时磁盘空间检测，升级为 `640×520`（展开日志 `640×640`）暖纸 4 步图形向导。

### 3. 无框自然内嵌实图、双端输入舱防跳与题目容错

- **真无框实图 `.kw-inline-figure`**：去除外层 `.widget-card` 描边与顶栏，保留透明底、图片 `6px` 圆角（`max-height: 340px`）、右上角轻悬浮“存笔记”按钮与底部自然折行（`white-space: normal`）的 KaTeX 行内公式图注和来源链接，依然严守 `/api/media/visual-cache/<hex>` 路径白名单。
- **输入舱防跳、原子头像与宽松题目解析**：桌面输入舱 1→40 字逐字与 IME 合成态单调平稳增高零回跳，手机端采用 `>= 44px` 初始高两层大输入舱零回跳；AI 标识统一为 3 椭圆原子线稿 `ICONS.tutorMark` 并在 `bgMotion=0` 下保持傅里叶本轮微动效 `mountEpicycleSpinner`；前端 `parseLenientBlockJson` 对未转义引号、单反斜杠 LaTeX 与尾逗号做容错恢复，极端坏块降级为可读提示卡绝不空白。

## 曾考虑方案

- **在 `catalog_store.py` 与 `updater.py` 直接调用 `httpx.AsyncClient.stream()` 并对 Layer 3I-2 开白名单例外**：实现快但撕开 SSRF 与纯断网单一网关防线，长期维护隐患高。
- **把 `installer.cs` 迁移至 .NET 8 / WPF 或外部安装包工具**：引入重型运行时与外部工具链依赖，破坏既有零依赖单文件构建与 CI 回归门禁。
- **让手机端在未配对电脑时退回只读预览壳**：割裂随身学习体验，无法支撑通勤离线独立使用。

## 约束与不变量

- **单一出网与零泄露底线**：全后端流式与非流式出网一律经 `net_guard.safe_stream` / `safe_request`，绝不绕过 `airgapped_offline` 与 Fail-Closed SSRF 校验；更新包无论走何镜像都必须通过严格 SHA-256 与 Zip-Slip 校验，取消必须清理 `.tmp`。
- **既有契约向后兼容**：保留 `_candidate_remote_urls()` 2 元顺序、同步 `install` / `stage` 路由、`installer.cs` `RunCmd` 及其 `p.Kill()` 契约与 `/VERYSILENT` 静默参数。
- **零漂移与零污染门禁**：`frontend/`、`mobile/www/` 与 Android 资产维持 `189` 文件 SHA-256 一致；维持 0 毛玻璃、0 业务 `!important`、冻结 `i18n_phrases.js`、4 个新 `ERR_*` 中英双语齐全与 0 彩色系统 Emoji。

## 后果与回退护栏

- **端到端体验跃升**：手机独立端可零报错离线开箱使用并直连云端模型完成 5 档个性化对话；电脑端资料商城下载、版本更新和 Windows 安装告别卡死与黑盒等待。
- **隔离可回退**：所有新异步队列与流式接口均为增量扩展且保留旧同步接口；安装向导支持随时安全中止并恢复可重装态；离线种子包仅补足空缺目录，绝不覆盖用户已有笔记。
