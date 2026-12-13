# 专项子方案 15：数学动效、WebGL2 着色器与交互物理设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 专篇定义全站 4 阶时长标尺与 4 档自适应动效分级、WebGL2 GLSL 300 es 数学几何背景场、深浅色/皮肤圆反演与三拍几何化圆转场、纤细线稿旋轮线引擎与双端圆形功能球导航、空态星野底纹、今日主卡尺规浑天星盘与双域谐振仪、卡片 FLIP 模态过渡与知识网 Web Worker/WASM 物理核 |
| **当前状态** | `[部分落地]`（核心八大动效物理引擎、`graph_view.js` Obsidian 级物理、`showUnlearned = false` 与 `_celebrations` 成就脉冲均已并入主线运行；移动端「允许流动背景（实验）」开关、时间步增量归一化 `1 - exp(-k*dt)`、低帧率/低电量自动回落、后端 `appearance` 白名单校验、图谱径向暗边核查、跨断点桌面壳显隐边界与 WASM 真零拷贝内存视图待收口，详见第 11 节） |
| **核心代码范围** | [DESIGN.md](../../DESIGN.md)、[PRODUCT.md](../../PRODUCT.md)、[GLOSSARY.md](../../GLOSSARY.md)、[ADR 0008](../adr/0008-zero-build-css-layer-en-i18n-and-local-diagnostics.md)、[shader_bg.js](../../frontend/js/shader_bg.js)、[mathematical_field.frag](../../frontend/shaders/mathematical_field.frag)、[transitions.js](../../frontend/js/transitions.js)、[spiro_engine.js](../../frontend/js/spiro_engine.js)、[spiro_floating.js](../../frontend/js/spiro_floating.js)、[spiro_actions.js](../../frontend/js/spiro_actions.js)、[spiro.css](../../frontend/css/spiro.css)、[starfield_empty.js](../../frontend/js/starfield_empty.js)、[daily_home.js](../../frontend/js/daily_home.js)、[graph_worker.js](../../frontend/js/graph_worker.js)、[physics.wat](../../frontend/wasm/physics.wat)、[graph_view.js](../../frontend/js/graph_view.js)、[ui.js](../../frontend/js/ui.js)、[main.js](../../frontend/js/main.js)、[studio_view.js](../../frontend/js/studio_view.js)、[app.css](../../frontend/css/app.css)、[skins.css](../../frontend/css/skins.css)、[system.py](../../backend/app/api/system.py) |
| **最后核验日期** | 2026-12-13（全量对照源码行号核验：确认 `spiro_actions.js` 7 瓣、`graph_view.js` `showUnlearned = false` 与 `_celebrations`；后端回归 `210 passed`） |
| **关联子方案** | [01 今日与对话联动](./01_今日与对话双向联动设计.md)、[03 知识网图谱](./03_知识网图谱与双证据真相源设计.md)、[13 前端视觉系统](./13_前端UI视觉设计系统与组件规范.md)、[14 按键与交互可供性](./14_按键体系、触感反馈与交互可供性设计.md)、[17 多客户端适配](./17_多客户端适配与多端口运行架构设计.md)、[19 全站可调参数总字典](./19_全站可调参数总字典与场景调优手册.md) |

---

## 1. 目标与验收效果

知络将尺规作图、共形变换、黄金对数螺线、傅里叶内摆线与经典力导向物理封装为低功耗、低对比、可按设备与无障碍偏好自适应降级的数学动效与交互物理体系，使动效清晰传达空间因果并维持正文阅读专注度。

**核心可测量验收效果**：

1. **正文区低对比可读性（统一中心区 `<= 4%`、基准 `~3.2%`）**：WebGL2 数学几何背景场在视口中心读字区经 `edgeWeight = 0.76` 径向衰减后，**中心读字区对比度硬上限统一为 `<= 4%`（基准约 `~3.2%`，实码深色 `3.19%` / 浅色 `2.89%`）**，外围强调弧峰值透明度封顶 `6.2%`（`maxAlpha = 0.062`），全屏 GPU 合成零 GLSL 编译错误。
2. **双端默认静态/动效分层与帧率无关归一化**：桌面端支持 4 档动效（`关闭 / 轻柔 / 标准流动 / 跟随鼠标`），移动端（`<= 860px`）默认执行**静态低耗帧**（`effectiveMotion = 0`，`loopRunning === false`）并在设置保留「允许流动背景（实验）」手动开关；全站交互物理插值按时间步增量归一化 `1 - exp(-k * dt)`（含 `dt <= 50ms` 钳制）并在低帧率（连续 8 帧 `> 33ms`）或低电量（`!charging && level <= 0.20`）时自动回落静态省电帧；系统开启 `prefers-reduced-motion: reduce` 后全站收敛为 `<= 140ms` 纯淡入或静帧。
3. **双端圆形功能球精密同心与 7 瓣对齐**：手机端（`<= 860px`）中下方 `44×44px` 核心、`52×52px` 展开 7 瓣导航钮（`今日 / 对话 / 笔记 / 知识网 / 练习 / 网课 / 设置`，与桌面 7 导航完全对称），居中误差 `<= 1px`、整段展开耗时 `<= 292ms`（退场 `~270ms <=` 入场）、圆心漂移 `0px`，采用 `260×260px`（桌面 `320×320px`）局部 GPU `translate3d` 画布，输入框聚焦时 `opacity: 0` 完整避让软键盘与发送区。
4. **独立动态视觉语义分离**：今日主卡右侧 72 刻度尺规浑天星盘（`+4.2 / -6.8 / +11.2 °/s`）与跨学科双域谐振仪（28 采样点耦合驻波）仅响应操作系统级 `prefers-reduced-motion: reduce`；用户将背景纹理调至静置（`data-motion="0"`）时，两处图形维持连续帧递增（`data-astro-deg` 与 `data-ins-phase` 递增）。
5. **Obsidian 级图谱物理、未规划隐藏与成就脉动**：知识网 `graph_view.js` 模仿 Obsidian 物理弹性布局（260 节点以内走 `physics.wasm`，超 180 节点纯 JS 走 `260px` 空间网格，早停 `maxStepSq < 0.12`，超时保护 `2600ms`）；默认保留 `showUnlearned = false` 隐藏未规划节点并提供一键显隐开关；新笔记或新节点达成时播放 `_celebrations`（`560ms` 脉冲光环 + `480ms` 描边）成就动效；100ms 内连续速切 5 个一级视图后，活跃主视图数量恒为 `1`。

---

## 2. 子架构与数据流

```mermaid
flowchart LR
    subgraph Gate["全局动效配置与调度闸门"]
        PREF["外观偏好 API 与本地双写\nGET/PUT /api/system/preferences\nkw_local_prefs_v1"]
        META["纹理能力元数据矩阵\nBG_MOTIF_OPTIONS / MOTIF_MAX_MOTION\nMOTIF_MOBILE_FOLLOW"]
        ENV["运行环境探针\ndata-motion / prefers-reduced-motion\ndata-focus / visibilitychange / isSafeModeActive"]
    end

    subgraph Engines["八大数学动效与交互物理子引擎"]
        GL["WebGL2 数学几何背景场\nshader_bg.js + mathematical_field.frag\n单三角形全屏预乘 Alpha"]
        TR["圆反演与三拍化圆转场\nmain.js applyTheme/applySkin\ntransitions.js runMorphTransition"]
        SP["纤细旋轮线与圆形功能球\nspiro_engine.js + spiro_floating.js\n320/260 局部画布 + 进度弧"]
        ST["空态稀疏单色星野\nstarfield_empty.js\n28/14 确定性星点"]
        DA["今日星盘与双域谐振仪\ndaily_home.js SVG rAF\n仅响应系统减少动态效果"]
        UI["微物理组件动效\nui.js FLIP / 流动分段滑块\n按压坐标 + 闪卡 3D 翻转"]
        GP["知识网双线程物理核\ngraph_worker.js + physics.wasm\ngraph_view.js 胡克弹簧牵连"]
    end

    PREF --> META
    META --> ENV
    ENV --> GL
    ENV --> TR
    ENV --> SP
    ENV --> ST
    ENV --> UI
    ENV --> GP
    ENV -. "仅系统级 prefers-reduced-motion" .-> DA
    DA -. "CustomEvent kw:plan-progress" .-> SP
    GP -. "#view-graph.active 暂停背景循环" .-> GL
```

**架构数据流说明**：

1. **首屏零闪烁恢复**：`frontend/index.html:19-85` 在 `<head>` 阶段同步读取原生 `KnowWeaveNative` 或 `localStorage` 中的 `kw_local_prefs_v1`，在首帧绘制前写入 `data-theme`、`data-skin`、`data-palette`、`data-guide-style`、`data-btn-style`、`data-motion`，并同步通知宿主窗口顶栏/状态栏底色。
2. **单一能力矩阵与端别省电裁剪**：前端 [studio_view.js](../../frontend/js/studio_view.js#L57-L125)、[main.js](../../frontend/js/main.js#L398-L416) 与 [shader_bg.js](../../frontend/js/shader_bg.js#L6-L8) 按纹理上限（`none:0`、`polar:2`、其余 `3`）与端别能力统一归一化有效动效档位 `effectiveMotion`——桌面支持 4 档调节，移动端（`<= 860px`）默认走静态省电单帧（`effectiveMotion = 0`）并仅在用户显式开启「允许流动背景（实验）」开关后放开轻柔微动与 `inversion_grid` 触控跟随。
3. **资源互让、帧率自适应与故障熔断**：进入知识网视图（`#view-graph.active`）时背景 WebGL2 循环自动暂停让出 GPU 预算；低帧率滑动观测或低电量信号触发时自动降级回落静态单帧；连续异常启动触发 [boot_guard.js](../../frontend/js/boot_guard.js#L99-L120) 安全修复模式（或 URL 附带 `?safe=1`）时，[main.js](../../frontend/js/main.js#L161-L174) 直接跳过 WebGL2 初始化，保证核心学习功能可用。
4. **语义解耦双轨**：页面级背景与过渡动效受 `data-motion` 与系统 `prefers-reduced-motion` 双重控制；今日主卡星盘与双域谐振仪由 `daily_home.js:_isReducedMotionPreferred()` 独立判定，仅响应系统级无障碍偏好。

---

## 3. 功能规格与情节流程

### 3.1 全局四阶时长标尺、四档动效分级与无障碍调度闸门 `[已落地]`

目的：以单一 CSS 令牌表和运行时分级规则统一全站动画节奏、缓动曲线与降级表现。

- **触发**：
  1. 页面冷启动（[index.html](../../frontend/index.html#L82) 与 [main.js](../../frontend/js/main.js#L398-L416) `applyUserPreferences()`）；
  2. 用户在「设置 → 外观手感」切换动效档位（桌面 `#apMotionSeg` / 手机 `#mobMotionSeg`）；
  3. 操作系统切换「减少动态效果」（`matchMedia('(prefers-reduced-motion: reduce)')`）、应用切换专注模式（`data-focus="1"`）或标签页切入后台（`visibilitychange` / `pagehide`）。
- **流程**：
  1. **CSS 令牌定义**：[app.css](../../frontend/css/app.css#L82-L91) 声明四阶时长与缓动令牌：`--dur-micro: 120ms`（别名 `--dur-fast`）、`--dur-comp: 240ms`、`--dur-layout: 320ms`、`--dur-story: 480ms`；缓动曲线 `--ease-micro: cubic-bezier(0.2, 0, 0, 1)`、`--ease-out: cubic-bezier(0.22, 1, 0.36, 1)`（别名 `--ease`）、`--ease-in-out: cubic-bezier(0.65, 0, 0.35, 1)`、`--ease-spring: cubic-bezier(0.3, 1.12, 0.6, 1)` 与错峰步长 `--stagger: 30ms`。
  2. **按档位裁剪令牌**：[app.css](../../frontend/css/app.css#L96-L116) 对 `html[data-motion="1"]` 取消回弹与错峰（`--ease-spring: var(--ease-out); --stagger: 0ms`）；对 `html[data-motion="0"]` 与 `@media (prefers-reduced-motion: reduce)` 将组件/布局/叙事时长统一压至 `120ms`，并在 [app.css](../../frontend/css/app.css#L6715-L6737) 把通用过渡与动画缩至 `0.001ms`，同时为 Toast、功能球遮罩、资料小窗与顶部提示条保留 `120ms` 纯透明度淡入淡出。
  3. **偏好持久化**：用户点击动效档位按钮后，[studio_view.js](../../frontend/js/studio_view.js#L2168-L2179) 经 `normalizeBgMotion()` 归一化并写入 `document.documentElement.dataset.motion`，同步调用 `app.shader.configure()` 与 `app.persistAppearancePatch()`（[main.js](../../frontend/js/main.js#L328-L358)）。
  4. **后端存取**：`persistAppearancePatch()` 立即写本地 `kw_local_prefs_v1` 并经 `350ms` 防抖调用 `PUT /api/system/preferences`（[system.py](../../backend/app/api/system.py#L257-L292)），后端合并 `DEFAULT_USER_PREFS["appearance"]`（默认 `motion: 2`）落入 SQLite `settings` 表并返回完整偏好 JSON。
- **用户可见效果**：
  - 桌面端分段器显示「关闭 / 轻柔 / 标准流动 / 跟随鼠标」（按所选纹理裁剪选项，纯色静谧隐藏分段器显示提示文案「纯色纸面无几何纹理，保持静止节能」）；手机端默认走静态省电单帧（`loopRunning === false`），设置中显示「允许流动背景（实验）」开关（开启后呈现「静止 / 轻柔微动」，选中圆反演网格时可选「跟随触控」）。
  - 切至「关闭」或开启系统减少动态效果后，按钮按压取消位移（[skins.css](../../frontend/css/skins.css#L253-L277) `transform: none`）、浮层与提示改为 `120ms` 淡入、WebGL2 背景立即停在单帧静止画面。
  - 离线无后端时仅落本地存储与同步队列（`saveLocalUserPreferencesForSync`），界面切换即时生效无报错弹窗。
- **数据写回**：
  - 后端 SQLite `settings` 表 `key = 'user_preferences'`（字段 `appearance.motion`、`appearance_updated_at`）；
  - 前端 `localStorage` / Android `SharedPreferences` 键 `kw_local_prefs_v1`；DOM 属性 `html[data-motion]`。
- **验收标准**：
  - 切换 `0/1/2/3` 四档后，读取 `getComputedStyle(document.documentElement)` 确认 `--stagger` 在档位 `0/1` 为 `0ms`、在档位 `2/3` 为 `30ms`；
  - 开启浏览器 `prefers-reduced-motion: reduce` 模拟后，全站 `app.shader.getDebugState().effectiveMotion === 0` 且 `loopRunning === false`；刷新页面后所选档位保持一致。

---

### 3.2 WebGL2 GLSL 300 es 数学几何背景场与设置实时预览仪 `[部分落地]`

目的：在正文背后渲染低对比、预乘 Alpha、零接缝的数学几何底纹，并在设置页提供同步交互的 2D 实时预览卡。

- **触发**：
  1. 应用启动完成（非安全模式下 [main.js](../../frontend/js/main.js#L161-L174) 异步执行 `this.shader.init()`）；
  2. 用户在设置页点击纹理瓦片（`#apMotifGrid` / `#mobMotifGrid`）或移动光标/触控按压页面；
  3. 主题、皮肤、强调色变化（`this.shader.syncTheme()`）或窗口尺寸变化（`resize`）。
- **流程**：
  1. **低功耗 WebGL2 上下文与管线初始化**：[shader_bg.js](../../frontend/js/shader_bg.js#L38-L96) 对 `<canvas id="shaderBg">` 请求 `webgl2`（`alpha: true, antialias: false, premultipliedAlpha: true, powerPreference: 'low-power', failIfMajorPerformanceCaveat: true`）；拉取 [mathematical_field.frag](../../frontend/shaders/mathematical_field.frag)（`?v=84`），编译顶点/片元着色器，创建全屏覆盖单大三角形顶点缓冲 `[-1,-1, 3,-1, -1,3]` 并缓存 9 个 uniform（`u_res`、`u_focus`、`u_time`、`u_motif`、`u_dark`、`u_ink`、`u_accent`、`u_follow`、`u_pulse`）。
  2. **上下文丢失与生命周期护栏**：监听 `webglcontextlost`（`preventDefault()` 并取消 rAF、标记 `contextLost = true`）、`webglcontextrestored`（自动调用 `init()` 重建管线）、`pagehide`、`visibilitychange` 及 `MutationObserver` 监听 `data-focus`（[shader_bg.js](../../frontend/js/shader_bg.js#L52-L66,L154-L162)）。
  3. **五套数学几何着色器算法**（[mathematical_field.frag](../../frontend/shaders/mathematical_field.frag#L26-L204)）：
     - `none`（`u_motif = -1`，`maxMotion = 0`）：清空帧缓冲 `clearColor(0,0,0,0)` 并停止 rAF 循环；
     - `inversion_grid`（`u_motif = 0`，默认，`maxMotion = 3`，双端可跟随）：光标高斯影响半径 $\sigma = 0.21 \cdot \min(W, H)$，在 `applyGridSpaceWarp()` 叠加透镜畸变 `lensWarp`（系数 $0.28 + 0.08\,\text{pulse}$）、切向剪切 `shearWarp`（系数 $0.075$）、冲量波纹 `rippleWarp`（波数 $24/\min(W,H)$）与局部圆反演弯折 `localInv`（权重 $0.42\,u_{\text{follow}} \cdot \text{gauss}$），以 `fwidth` 抗锯齿绘制 `64px` 等距网格，远离光标处严格锚定原位；
     - `golden_spiral`（`u_motif = 1`，`maxMotion = 3`，仅桌面可跟随）：极点固定在黄金分割点 $(0.618W, 0.5H)$，常数 $b = \frac{2\ln\phi}{\pi} \approx 0.3063489$，绘制 3 条等角主旋臂、稀疏正交共轭轨与等比参照弧 $r_k = r_0 \phi^k$；通过解析梯度投影 `dFdx(q)`/`dFdy(q)` 计算像素距离消除 `atan` 在 $\pm\pi$ 处的接缝撕裂；光标平滑耦合旋转相位 `cursorPhase` 并沿近域主旋臂点亮切向弧光；
     - `lissajous`（`u_motif = 2`，`maxMotion = 3`，仅桌面可跟随）：双轴耦合驻波势场 `bgField` 与光标高斯衰减行波 `srcWave`（$\sigma = 0.32\min(W,H)$）线性叠加，经 `fwidth` 提取多层级等相线与干涉波脊；
     - `polar`（`u_motif = 3`，`maxMotion = 2`，双端锁定同心对称）：以 `72px` 步长绘制带径向呼吸波（幅值 `2.8px`）的同心测地星环、12 条慢速岁差主子午线、外环 24 条精细刻度与双轨反向巡航强调弧。
  4. **低对比与预乘 Alpha 合成**：[mathematical_field.frag](../../frontend/shaders/mathematical_field.frag#L195-L203) 按距屏心归一化距离以 `edgeWeight = mix(0.76, 1.0, smoothstep(0.18, 0.62, length(norm)))` 衰减中心读字区；浅色 `baseOpacity = 0.038`（中心区 `2.89%`）/ `accentOpacity = 0.046`，深色 `0.042`（中心区 `3.19%` ≈ `~3.2%` 基准）/ `0.052`，统一保证中心读字区对比度 `<= 4%`（`<= 0.04`），外围强调总透明度钳制在 `maxAlpha = mix(0.048, 0.062, accentAlpha)`（峰值 `<= 6.2%`），最终以预乘形式 `vec4(col * a, a)` 输出。
  5. **分端静态默认、时间步归一化与自动降级回落**：[shader_bg.js](../../frontend/js/shader_bg.js#L183-L185,L248-L332) 将画布 DPR 封顶为手机 `0.85` / 桌面 `1.2`。桌面支持 4 档动效（帧间隔 `45ms` 轻柔 / `33ms` 标准 / `22–40ms` 跟随）；**手机端（`<= 860px`）默认走静态低耗单帧**（冷启调用 `renderOnce()` 后停止 rAF 循环），仅当用户在设置手动开启「允许流动背景（实验）」时才激活手机流动帧（`72ms` 轻柔微动，或 `inversion_grid` `28ms` 活跃 / 松手超过 `1800ms` 自动休眠）。指针与阻尼插值规划统一升级为帧率无关的时间步增量归一化 `factor = 1 - Math.exp(-k * dt)`（钳制 `dt <= 0.05s`）；同步建立滑动窗口帧率与低电量检测（连续 8 帧 `> 33ms` 或 `navigator.getBattery()` 低于 `20%` 未充电），触及即自动降级回落静态单帧并在 `getDebugState()` 曝光 `autoDegraded` 与 `degradeReason`。进入 `#view-graph.active` 时暂停循环。
  6. **设置页 2D 实时预览仪**：[studio_view.js](../../frontend/js/studio_view.js#L165-L430) 的 `mountBgLivePreviewCanvas()` 在外观面板提供局部 Canvas 2D 实时缩略预览（同步响应悬停/触摸与状态标签，例如「圆反演网格（移动光标预览）」或「圆反演网格（滑动手指预览）」）。
- **用户可见效果**：
  - 纸面背景呈现极淡的尺规线稿几何纹理（中心读字区基准约 `3.2%` 极轻透），切深浅色或 7 套强调色时线稿色与微光弧同步变色，无黑边或闪烁杂色；手机端开箱保持静谧低耗单帧纹理，若在设置开启「允许流动背景（实验）」则可微动或指尖交互并在低帧/低电量下自动回稳。
  - 在设置页切到「极坐标星环」时，桌面端动效分段器自动收敛为「关闭 / 轻柔 / 标准流动」（自动隐藏「跟随鼠标」）并显示提示「极坐标星环保持严格同心对称，适合静止、轻柔与标准流动」；切到「纯色静谧」时隐藏分段器并清空背景画布。
  - 若设备不支持 WebGL2 或硬件性能严重受限（`failIfMajorPerformanceCaveat: true` 返回 `null`），`shader.init()` 静默返回 `false`，页面保持干净纯色纸面，其余全部功能正常运行。
- **数据写回**：
  - 后端 `PUT /api/system/preferences` 写入 `appearance.canvas_motif`、`appearance.motion` 与手机端 `appearance.mobile_flow_bg`（规划）；
  - 前端双写 `kw_local_prefs_v1`。
- **验收标准**：
  - 5 套纹理切换与页面刷新后控制台零 WebGL 编译/链接错误，且 `document.body.innerHTML.length > 5000`（无 `KW-116` 白屏）；中心读字区采样像素对背景差值对比度 `<= 4%`；
  - 桌面端开启「黄金螺线」+「跟随鼠标」移动光标时，极点坐标恒定在 `(0.618W, 0.5H)` 零平移；
  - 手机 `360×780` 视口默认状态下 `app.shader.getDebugState().loopRunning === false`（静态省电帧）；开启「允许流动背景（实验）」并按压圆反演网格时 `loopRunning === true`，松手约 `2.5s` 内自动归零休眠；
  - 切入「知识网」或开启专注模式（`data-focus="1"`）或模拟连续 8 帧 `> 33ms` / 低电量 `<= 20%` 时，`loopRunning === false`。

---

### 3.3 主题圆反演与三拍几何化圆切页转场引擎 `[部分落地]`

目的：以点击坐标为原点，通过纯 GPU 合成的圆形扩张揭示强化主题切换与视图切换的空间因果连续性。

- **触发**：
  1. **明暗/皮肤圆反演**：点击侧栏明暗切换钮（`#btnThemeInvert`）、快捷皮肤菜单项或设置页皮肤/明暗按钮，调用 [main.js](../../frontend/js/main.js#L484-L519) `applySkin()` 或 [main.js](../../frontend/js/main.js#L620-L669) `applyTheme()`；
  2. **三拍几何化圆切页**：桌面端点击主导航切换一级视图（[main.js](../../frontend/js/main.js#L749-L930) `switchView()`），或在「今日 ↔ 对话」之间切换主界面形态（[chat_view.js](../../frontend/js/chat_view.js#L175-L226) `setHomeMode()`）。
- **流程**：
  1. **明暗/皮肤圆反演分支**：当浏览器支持 `document.startViewTransition`、非减动效且非 Android 原生壳（`!isNativeMobileShell()`）时，以触发点 `(clientX, clientY)` 计算至视口最远角半径 $R_{\max} = \operatorname{hypot}(\max(x, W-x), \max(y, H-y))$，写入 `--vt-x`、`--vt-y`、`--vt-r`，添加 `html.theme-inverting` 启动 `document.startViewTransition(commit)`，播放 `kwCircleReveal`（[app.css](../../frontend/css/app.css#L335,L339-L342)，`0.55s var(--ease)`），并对 `vt.ready`、`vt.updateCallbackDone`、`vt.finished` 全部附加 `.catch(() => {})` 防未捕获 `DOMException`。Android WebView 与减动效态直接同步执行 `commit()` 规避瞬闪。
  2. **切页三拍转场准备与竞态锁**：[transitions.js](../../frontend/js/transitions.js#L76-L123) `runMorphTransition()` 递增全局 `activeToken`，跳过未结束的旧转场；若 `prefersReducedMotion()` 为真，直接执行 `onCommit()` 并对新视图播放 `140ms` 纯透明度淡入；移动端切一级视图（[main.js](../../frontend/js/main.js#L907-L911) `fast || isMob`）直接同步提交视图以优先保证触屏首帧速度。
  3. **第 1 拍 · 图形化圆**：在 `#kwMorphPortal`（`z-index: 260`，`pointer-events: none`）内以 `(ox, oy)` 定位 72 采样点六瓣玫瑰极坐标路径 $r(\theta) = 24\,(1 + 0.24\cos 6\theta + 0.08\cos 12\theta)$，经 `70ms`（轻柔档）或 `95ms`（标准/跟随档）执行 `scale(1.18) rotate(-22deg) → scale(0.86) rotate(0deg)` 淡出并显露出 `r = 18` 正圆（[transitions.js](../../frontend/js/transitions.js#L124-L153)）。
  4. **第 2 拍 · 向外圆形扩散**：同步启动 `#kwWaveRing` 细线波前外扩（时长 `expandMs = 300ms / 410ms`）。当前全站切页调用方（[main.js](../../frontend/js/main.js#L924) 与 [chat_view.js](../../frontend/js/chat_view.js#L224)）统一传 `useViewTransition: false` 以避免跨视图快照残影，故执行 WAAPI 圆形裁剪兜底（[transitions.js](../../frontend/js/transitions.js#L224-L237)）：先提交新 DOM，再对 `incomingEl` 播放 `clipPath: circle(18px) → circle(maxR)` 协同 `scale(1.02) → scale(0.996) @ 0.78 → scale(1)`（总时长 `expandMs + 80ms`）。若显式传入 `useViewTransition: true` 且环境支持，则走 `html.view-switching` + `runElasticRebound()`（延迟 `0.54 × expandMs` 触发 `reboundMs = 220ms / 300ms` 的弹性回缩与 `#kwReboundRing` 内收）。
  5. **收尾清理**：到达目标态后移除 `view-switching`、隐藏 `#kwMorphPortal` 并清除 `clip-path` 行内样式（[main.js](../../frontend/js/main.js#L927-L928)）；侧栏导航高亮在 `switchView` 入口即由 `syncNavShape()` 同步锁定，避免快速连点出现双高亮。
- **用户可见效果**：
  - 桌面端点击「浅色/深色」时，新主题从按钮位置呈完整圆面在 `550ms` 内丝滑扫过全屏，顶部窗口栏色值同步更新。
  - 桌面端在「今日 ↔ 对话」或跨板块切换时，点击处闪现一枚细线玫瑰花瓣在 `95ms` 内收圆，随后波纹细环伴随新页面圆形揭示向外展开并微幅回缩定格，全程无白屏或旧页残影。
  - 开启「关闭」动效档或系统减少动态效果后，切页改为 `140ms` 柔和淡入，明暗切换瞬时完成。
- **数据写回**：
  - 仅更新临时运行时 DOM 状态（`#kwMorphPortal`、`html.theme-inverting`、`html.view-switching`、导航 `.active` 类）；主题与皮肤持久化由 `persistAppearancePatch()` 写入 `kw_local_prefs_v1` 与 `PUT /api/system/preferences`。
- **验收标准**：
  - 桌面端在 `100ms` 间隔内连续速切「今日 → 笔记 → 知识网 → 练习 → 对话」5 次，最终 `.view.active` 节点数恒为 `1`、侧栏 `.nav-btn.active` 数量恒为 `1`、控制台零未捕获异常且 `#kwMorphPortal` 终态含 `.hidden`；
  - 桌面端切换明暗主题中途触发窗口 `resize`，控制台零 `InvalidStateError` / `TimeoutError`。

---

### 3.4 纤细线稿旋轮线引擎与双端圆形功能球导航 `[部分落地]`

目的：以单根超细线稿多层内摆线几何体承载双端差异化的圆形快捷导航，桌面端作为右下角可拖导览盘，手机端作为底部居中唯一主导航器。

- **触发**：
  1. 应用初始化挂载 `new FloatingSpiroWidget({ app })`（[main.js](../../frontend/js/main.js#L146-L150)）；
  2. 用户点击功能球核心（`#spiroCoreHit`）展开/收起、按住拖动超 `7px` 移位、点击圆周导航钮跳转、点击关闭/重开小圆点、或桌面按快捷键 `Alt+S` / `Esc`；
  3. 首页广播今日计划完成度 `window.dispatchEvent(new CustomEvent('kw:plan-progress', { detail }))`（[daily_home.js](../../frontend/js/daily_home.js#L618,L2859)）；
  4. 用户在设置页切换 6 套引导图形（`appearance.guide_style`）。
- **流程**：
  1. **五态状态机与内摆线几何计算**：[spiro_engine.js](../../frontend/js/spiro_engine.js#L49-L161) `SpiroOrganismEngine` 维护 `idle | unfolding | expanded | collapsing | morphing_switch` 五态；内摆线求值 `evalHypoPoint(R, r, d, radiusScale, uNorm, rot)` 按 $\gcd(R, r)$ 计算闭环圈数（封顶 `14` 圈），预置 5 套密织内摆线预设（`23:7` 廿三重密织莲、`25:8` 廿五曜星环、`19:6` 十九叶网纹、`21:8` 廿一重蔓藤、`17:5` 十七旋星芒），静息态每 `7200ms` 启动一次 `2200ms` `easeInOutSine` 自动形态渐变；支持 6 套用户引导图形（`circle` 细线圆默认、`compass` 星盘罗盘、`prism` 晶格棱镜、`orbit` 双轨星环、`spiro` 密织旋轮、`minimal` 极简流体）。
  2. **局部硬件合成画布与省电节流**：[spiro.css](../../frontend/css/spiro.css#L58-L69,L366-L371) 与 [spiro_floating.js](../../frontend/js/spiro_floating.js#L358-L360) 放弃全屏画布，桌面固定 `320×320px`、手机固定 `260×260px`，统一经 `translate3d(x, y, 0)` 定位并开启 `contain: layout style paint`；绘制 DPR 封顶手机 `1.4` / 桌面 `1.65`（[spiro_engine.js](../../frontend/js/spiro_engine.js#L494)），稳态静息帧间隔节流至手机 `54ms` / 桌面 `36ms`，`spiro` 样式采样点数手机减半至 `340`（桌面 `780`、展开圆环 `140`），且仅清理脏矩形 `_dirtyBox`；手机端与轻柔档启用 `_isCalmDial()` 省略外扩涟漪与加速自转。
  3. **三端默认可见性与几何位置**：[spiro_floating.js](../../frontend/js/spiro_floating.js#L59-L81,L269-L342) 按端别决定默认显隐——手机端（`<= 860px`）与 Windows WebView2 桌面壳默认展开可见，普通 Web 浏览器默认收起为右下角 `28×28px` 极小唤出圆点（手机收起后为底部居中 `40×40px` 圆点）；手机端静息功能球核心 `.spiro-core-hit` 为 `44×44px`（外环 `1.5px` 今日进度弧 `.kw-ball-arc`，内部展示当前页线性图标），水平居中于 `vw * 0.5`、纵坐标紧贴底部安全区（对话输入态自动避让 `.composer-dock` 上方）；桌面端默认位于右下角 `(vw - 44, vh - 44)`，核心区 `68×68px`。
  4. **展开、收起、拖拽吸附与软键盘隐身**：点击核心后轨道平滑上浮至视口安全中心，7 枚导航按钮（来自 [spiro_actions.js](../../frontend/js/spiro_actions.js#L32-L105)，手机尺寸 `52×52px`、轨道半径 `84–92px`，桌面轨道半径 `110px`）自 12 点方向顺时针错峰弹出（`220ms` + 步长 `12ms`，整段 `<= 292ms`），手机端铺 72% 纸色半透明遮罩（零模糊）；收起时按逆序更快收回（`170ms` + 步长 `10ms`，`110ms` 后回落静息位，总退场约 `270ms`）；拖拽偏移超 `7px` 进入 rAF 合帧跟随，松手距默认位 `<= 28px` 自动磁吸复位；手机端任意 `input`/`textarea`/`select`/`contentEditable` 聚焦或打开移动端抽屉/弹窗时，功能球通过 `.is-typing-tuck` 切至 `opacity: 0; pointer-events: none`。
  5. **路由执行与语言同步**：点击转盘项触发 `engine.selectNode(idx)` → `onSweepStart` → `_executeAction(node)`，携带展开圆心坐标调用 `app.switchView()` 或 `app.chat.setHomeMode()`；切换语言时调用 `refreshLanguage()` 重建注册表文案。
- **用户可见效果**：
  - 手机端底部中央可见一枚精致 `44px` 细线白底圆形球，随今日计划勾选顺时针填满主题色外圈细弧；轻点后纸色薄幕渐显，7 个圆钮同心顺时针绽放，中心图标旋转为关闭 `×`；再次点击球心、遮罩或按 `Esc` 后圆钮逆序归巢。
  - 桌面端右下角可见极细黑线（深色浅白线）零实底的几何旋轮线，悬停微加速并显露角落复位/关闭小钮，按住可拖至屏幕任意位置并在刷新后保持相对比例位置。
  - 减动效模式或 `data-motion="0"` 下，转盘按钮原地按 `120ms` 纯透明度显隐，零缩放位移。
- **数据写回**：
  - 显隐与双端归一化拖拽坐标写入 `localStorage` 键 `kw_corner_dial_v9`（结构 `{ visible, desktopPos: {rx, ry} | null, mobilePos: {rx, ry} | null }`）；
  - 引导样式写入 `localStorage` 键 `kw_guide_style_explicit_v2`、本地 `kw_local_prefs_v1` 及后端 `PUT /api/system/preferences`（`appearance.guide_style`）。
- **验收标准**：
  - 手机 `360×780` 视口下实测 `#spiroCoreHit` 中心横坐标与 `180px` 误差 `<= 1px`，展开与收起前后圆心水平偏移 `0px`，且与聊天发送键、API 密钥输入框零重叠；
  - 受控时钟逐帧采样（`0–300ms`）确认入场 `<= 292ms`、退场 `<= 270ms`，无半透画布瞬移跳变；
  - 桌面端按 `Alt+S` 切换隐藏/唤出并拖拽至屏幕左下角刷新后位置保持误差 `<= 2px`。

---

### 3.5 空状态与欢迎页稀疏单色星野底纹 `[已落地]`

目的：仅在尚无正文的空态与欢迎卡片背后提供极轻盈的确定性单色星点与偶发细流星，保持阅读页纸面绝对洁净。

- **触发**：
  1. 「今日」空库欢迎态渲染完成，调用 `mountEmptyStarfield(emptyWel)`（[daily_home.js](../../frontend/js/daily_home.js#L2475)）；
  2. 「对话」空会话欢迎卡片渲染完成，调用 `mountEmptyStarfield(welcomeBox)`（[chat_view.js](../../frontend/js/chat_view.js#L2355)）。
- **流程**：
  1. **宿主挂载与去重**：[starfield_empty.js](../../frontend/js/starfield_empty.js#L19-L29) 检查宿主是否已有 `.kw-empty-stars`，为其加 `.kw-has-empty-stars` 并在首子节点插入 `<canvas class="kw-empty-stars" aria-hidden="true">`；CSS [app.css](../../frontend/css/app.css#L532-L542) 保证正文内容层级位于画布之上。
  2. **确定性星点生成**：使用线性同余随机数（初始种子 `seed = 1337`、`16807 mod 2147483647`）生成均匀分布微点：桌面 `28` 颗、手机（`<= 860px`）减半至 `14` 颗，半径 `0.85–1.50px`，基准透明度 `0.09–0.20`（上限 `0.22`）。
  3. **分端静止与桌面流星**：`canAnimate()`（[starfield_empty.js](../../frontend/js/starfield_empty.js#L66-L73)）在手机端、`document.hidden`、`data-motion <= 1` 或 `prefers-reduced-motion: reduce` 时均返回 `false`，仅绘一帧静态星点；仅桌面 `data-motion >= 2` 启动 `33ms` 节流循环（`~30fps`），微点按正弦微呼吸，并首次间隔 `6.2–9.6s`、后续间隔 `6.2–10.0s` 划过一道 `0.9px` 单色线性渐变细流星（生命周期 `760ms`，峰值透明度 `0.22`）。
  4. **响应与自动销毁**：DPR 封顶为手机 `1.5` / 桌面 `2.0`；通过 `ResizeObserver`、`visibilitychange` 与 `MutationObserver`（监听 `data-theme`、`data-motion`、`data-skin`）动态重绘并读取最新 `--ink` RGB，宿主脱离 DOM 时自动停帧清理。
- **用户可见效果**：
  - 首次进入空对话页或空库今日页时，卡片背景浮现稀疏柔和的单色墨点（深色为浅白微点），桌面每隔 6–10 秒偶尔有一道极细单色流星掠过；发送第一条消息进入正文阅读后，欢迎卡片卸载、星野画布同步消失。
- **数据写回**：纯前端视觉层，零持久化写入。
- **验收标准**：
  - 桌面空欢迎页存在 1 个 `.kw-empty-stars` 画布，有消息的会话正文区 `.kw-empty-stars` 数量为 `0`；
  - 手机 `360×780` 或桌面切至 `data-motion="1"` 后，星野仅渲染单帧静态点且零 rAF 回调持续触发。

---

### 3.6 今日主卡 72 刻度尺规浑天星盘、双域谐振仪与路径徽章交互 `[已落地]`

目的：以天文尺规与物理耦合驻波可视化今日学习主线与跨学科联结，并在关闭背景纹理时依然保留主界面生命力。

- **触发**：
  1. 「今日」首页渲染完成后绑定 `#dailyAstrolabeStage`（[daily_home.js](../../frontend/js/daily_home.js#L2651-L2735)）与 `#dailyInsightCard` 内的 `[data-ins-stage]`（[daily_home.js](../../frontend/js/daily_home.js#L3518-L3545)）；
  2. 点击「跨学科观察」卡片放大至详情弹窗时，在弹窗内复用 `_startInsightResonanceLoop()`（[daily_home.js](../../frontend/js/daily_home.js#L3637)）；
  3. 用户在星盘区域移动指针、点击拨动星盘、点击轨道行星珠，或悬停学习路径节点徽章。
- **流程**：
  1. **72 刻度尺规浑天星盘**（[daily_home.js](../../frontend/js/daily_home.js#L1989-L2093,L2651-L2735)）：
     - SVG（`viewBox="0 0 200 192"`，桌面容器 `148×142px`、手机 `102×98px`）含 5 个独立图层：外层 72 刻度分度盘（每 `5°` 一刻，基准顺时针 `+4.2°/s`）、视差双倾角浑天椭圆轨（随指针相对偏移插值，最大位移 `±4.8px`，响应率 `dt × 9`）、偏心黄道环（逆时针 `-6.8°/s`）、窥衡指针与最多 3 枚任务行星珠（顺时针 `+11.2°/s`，点击星珠按 `data-path-concept` 切入对应主题）及中心八芒星与掌握度弧（按 `0.0016 rad/ms` 做 `±7%` 呼吸缩放）。
     - 点击星盘非星珠区域叠加 `+125°/s` 角速度脉冲（封顶 `260°/s`），随后按指数阻尼 `boostVel *= 0.22^dt` 平滑回落（`< 0.15°/s` 归零），同步更新测试探针 `dataset.astroDeg`。
  2. **跨学科双域谐振仪**（[daily_home.js](../../frontend/js/daily_home.js#L3404-L3516)）：
     - SVG（`viewBox="0 0 340 108"`，移除全部硬编码假分数）在 `x ∈ [80, 260]` 区间以 `28` 采样点实时计算两条反相包络耦合驻波 $y(u) = c_y \pm A\sin(\pi u)\bigl(\sin(2\pi u)\cos\phi + 0.34\sin(\pi u)\sin(0.7\phi)\bigr)$；双学科场环分别按 `+16°/s` 与 `-14.08°/s` 反向旋转；两枚流光粒子沿波轨相向巡航（周期速率 `0.34/s`），交汇于中点 `u = 0.5` 时触发中心棱镜缩放（`+15%`）与脉冲环扩张（半径 `12–22px`）；鼠标悬停时波幅由 `19.5px` 平滑增至 `24.0px`、速率升至 `1.65×`，同步更新测试探针 `dataset.insPhase`。
  3. **系统级无障碍隔离**：两处动画均通过 `_isReducedMotionPreferred()`（[daily_home.js](../../frontend/js/daily_home.js#L3398-L3402)）仅检查 `prefers-reduced-motion: reduce`，同时 [app.css](../../frontend/css/app.css#L6715) 在 `[data-motion="0"]` 全局清零选择器中豁免 `.kw-astrolabe-stage`、`.kw-today-astrolabe`、`.kw-ins-stage`、`.kw-ins-resonance-svg`；切离「今日」或隐藏标签页时跳过更新，DOM 卸载自动取消 rAF。
  4. **学习路径几何徽章双层防偏移**：[daily_home.js](../../frontend/js/daily_home.js#L275-L294) 与 [app.css](../../frontend/css/app.css#L13924-L13931) 将定位属性 `transform="translate(cx, cy)"` 放在外层 `<g>`，将悬停缩放 `.daily-path-node:hover .kw-path-medallion`（`150ms var(--ease-out)`）放在内层，彻底避免 CSS `transform` 覆写 SVG 坐标（`KW-133`）。
- **用户可见效果**：
  - 首页首屏右侧星盘以沉静天文仪节奏慢转，轻点即获物理惯性拨动后缓缓归稳；跨学科卡片中双学科波纹交织传递微光，无外框且无虚构分数；悬停学习路径节点徽章原地轻微放大无偏移。
  - 将背景几何纹路设为「关闭（`motion=0`）」后，星盘与谐振仪依然流畅转动；开启系统「减少动态效果」后两者静置（`data-astro-animated="0"`、`data-ins-animated="0"`）。
- **数据写回**：纯前端视觉交互；点击星珠触发业务路由跳转。
- **验收标准**：
  - 在 `data-motion="0"` 且系统未开减少动效下，间隔 `400ms` 读取 `#dailyAstrolabeStage.dataset.astroDeg` 与 `[data-ins-stage].dataset.insPhase`，确认两次数值均严格递增；
  - 开启 `prefers-reduced-motion: reduce` 刷新后，`dataset.astroAnimated === '0'` 且 `dataset.insAnimated === '0'`；
  - 悬停学习路径节点时，节点外接盒中心坐标漂移 `< 1px`。

---

### 3.7 卡片原地 FLIP 模态过渡、流动分段滑块、按压微光与闪卡 3D 翻转 `[已落地]`

目的：为弹窗展开、分段切换、触控按压与记忆卡复习提供低延迟 GPU 合成微物理反馈。

- **触发**：
  1. 点击「今日」卡片右上角放大钮（传入 `originEl` 给 [ui.js](../../frontend/js/ui.js#L623-L747) `openModal()`）；
  2. 点击经 `attachFluidSegSlider()` 增强的分段控件（[ui.js](../../frontend/js/ui.js#L1088-L1124)）；
  3. 按下任意可交互按钮/卡片触发全局 `pointerdown` 监听（[ui.js](../../frontend/js/ui.js#L1128-L1142)）；
  4. 点击「今日」或「练习」记忆卡正反面（[daily_home.js](../../frontend/js/daily_home.js#L2915-L2919)、[learn_view.js](../../frontend/js/learn_view.js#L691)）。
- **流程**：
  1. **模态框 FLIP 原地放大/回弹**：`openModal()` 采集触发卡 `fromRect` 与挂载后 `.modal-box` 的 `toRect`，计算中心偏移 `(dx, dy)` 与缩放比 `(sx, sy)`（钳制在 `[0.45, 1.05]`），执行 `320ms` `cubic-bezier(0.22, 1, 0.36, 1)` GPU 展开动画；关闭时重算 `liveOriginRect`，执行 `220ms` `cubic-bezier(0.65, 0, 0.35, 1)` 逆向缩回并带 `260ms` 兜底清理；减动效或 `data-motion="0"` 下退化为 `120ms` 纯透明度淡入与即时关闭。
  2. **流动分段滑块**：`attachFluidSegSlider(segEl)` 在分段容器首部插入 `<span class="kw-seg-glide">`，读取激活项 `offsetWidth`/`offsetHeight`/`offsetLeft`/`offsetTop` 后经 `translate3d` 驱动游标顺滑滑移，并用 `ResizeObserver` 零动画同步尺寸变化。
  3. **零 DOM 增删按压坐标**：全局被动 `pointerdown` 监听器命中白名单可交互控件时，计算落点相对坐标写入 CSS 变量 `--tap-x` 与 `--tap-y`，由 CSS 渲染轻量按压微光反馈。
  4. **闪卡 3D 镜像翻转**：`.flash-stage` 设 `perspective: 1100px`，`.flash-inner` 设 `transform-style: preserve-3d; transition: transform 0.55s var(--ease)`，切换 `.flipped` 旋转 `rotateY(180deg)` 并在 `.flipping` 态沿中轴线 `.flash-mirror` 播放 `0.55s` 细光闪动（[app.css](../../frontend/css/app.css#L1315-L1320,L3439-L3453)）；当 `data-motion="0"` 或 `prefers-reduced-motion: reduce` 时，[app.css](../../frontend/css/app.css#L6715-L6722) 自动将过渡与动画缩至 `0.001ms` 实现直接切面。
- **用户可见效果**：
  - 点击今日卡片详情时弹窗仿佛从原卡片原地展开，关闭时丝滑收归原卡位置；分段器滑块紧随指尖平滑滑动；闪卡翻转有清晰纸面翻页空间感且在关闭动效档立即切面零眩晕。
- **数据写回**：纯前端瞬时动画与 DOM 状态；闪卡评分数据写回由专项 04 处理。
- **验收标准**：
  - 正常动效下从今日卡片打开/关闭详情弹窗无布局抖动，关闭后 `#modalRoot` 回归 `.hidden` 且焦点返还触发元素；
  - `data-motion="0"` 下点击闪卡立即显示背面（过渡时长 `<= 1ms`），零 3D 旋转残留。

---

### 3.8 知识网 Obsidian 级物理核、默认隐未规划节点与成就脉冲动效 `[部分落地]`

目的：借鉴 Obsidian Graph View 平滑弹性交互，将高复杂度图谱斥力求解移出主线程，保留标准视图默认隐藏未规划节点与一键切换开关，并在新建笔记或节点达成时播放轻量成就脉冲，维持清晰纸墨观感。

- **触发**：
  1. 进入「知识网」切至关联图（`layout === 'force'`），触发 [graph_view.js](../../frontend/js/graph_view.js#L711-L790) `computeForceLayout()`；
  2. 点击顶部「未规划节点」开关（`#gShowUnlearnedChk`，默认 `showUnlearned = false`）或切换脉络树/关联图布局（`320ms` 错峰形变）；
  3. 拖拽节点或缩放镜头触发 `_stepLivePhysics()`（[graph_view.js](../../frontend/js/graph_view.js#L834-L970)）；
  4. 新笔记入库关联概念或节点首次触发自动/手动「标为学会」达成掌握时，调用 `_triggerMasteryCelebration(node)`（[graph_view.js](../../frontend/js/graph_view.js#L659-L682,L2036-L2054)）。
- **流程**：
  1. **后台 Worker 求解与三档路径分流**（[graph_worker.js](../../frontend/js/graph_worker.js#L28-L205)）：
     - **自适应步数**：按节点数 $n$ 分档：`n <= 80` 取 `200` 步、`n <= 220` 取 `150` 步、`n <= 550` 取 `110` 步、`n > 550` 取 `80` 步；
     - **边表越界防御与 SoA 打包**：过滤 `si < 0 || ti < 0 || si >= n || ti >= n` 的非法边（`KW-134`），按边类型赋予静止长度与刚度（`idea: 195px / 0.015`、`cross: 250px / 0.032`、常规 `135px / 0.032`）；
     - **斥力求解三路择优**：`n <= 260` 且成功加载 [physics.wasm](../../frontend/wasm/physics.wasm)（2 页线性内存，`step_repulsion(n, repK)`，斥力系数 `repK = 6800 * alpha`）时走 WASM 加速；否则当 `n > 180` 时启用 `cellSize = 260px`、`cutoff = 1.45 × cellSize` 的 3×3 邻域空间网格近 $O(N)$ 斥力；小规模回退路径走精确 $O(N^2)$ 斥力；
     - **引力、阻尼与动能早停**：每步叠加学科重心引力 `grav = 0.025 * alpha` 与速度阻尼 `× 0.8`，跑满前 `35` 步后若最大节点单步平方位移 `maxStepSq < 0.12`（即 `< 0.346px`）立即早停返回 `{ id, positions, wasm, stepsRun }`；主线程设 `2600ms` 超时保护与图谱签名防陈旧回写。
  2. **Obsidian 级主线程弹性物理、默认隐未规划节点与时间步归一化**（[graph_view.js](../../frontend/js/graph_view.js#L61,L155,L331,L817-L970)）：
     - **未规划节点默认隐藏与一键开关**：`this.showUnlearned = false` 默认隐藏尚未学习或未纳入规划的节点，顶部显示「已藏 N 个未规划节点」状态提示与 `#gShowUnlearnedChk` 一键开关，点击即时显隐并重跑布局过渡。
     - **相机滑翔与布局切换形变**：每帧按时间步归一化系数 `1 - exp(-k * dt)`（当前实码 `0.18` 逐步迁为 `dt` 无关指数平滑）逼近 `camTarget`；前 12 个节点按 `16ms` 错峰、持续 `320ms` `outExpo`（$1 - 2^{-10u}$）平滑移至目标坐标（减动效或 `data-motion="0"` 时立即到位）。
     - **Obsidian 级拖拽邻域胡克弹簧**：构建 1 跳权重 `0.92`、2 跳权重 `0.44` 的耦合权重表，拉动节点时按弹簧刚度（常规 `0.095`、跨科/想法 `0.055`）、防重叠最小间距 `68px` 与阻尼 `0.76`（速度上限 `22px/帧`）自然牵连邻居，松手后 `simAlpha` 随时间步按指数衰减至 `<= 0.006` 自动归稳停帧；清理画布边缘过重径向暗角（`graph_view.js:1300,1356`），保证通透纸感。
  3. **`_celebrations` 成就脉冲与连线描边动画**（[graph_view.js](../../frontend/js/graph_view.js#L81,L659-L682,L2036-L2054)）：
     - 新建笔记入库形成概念节点或节点首次达标点亮（含手动「标为学会」）时，向 `this._celebrations` 压入 `560ms` 脉冲动画（`easeOut = 1 - (1 - p)^2.4` 从 `baseR` 向外扩 `18px` `1.5px` 单线 `--ok` 光环并渐隐），同步触发至多 `12` 条直连边（手机 `6` 条）的 `480ms` 尺规逐条描边 `_edgeDrawAnims` 与节点 `1.18×` 微弹回稳（无粒子飞散）。`motion === 0` 或 `prefers-reduced-motion: reduce` 时跳过动画直接定格。
- **用户可见效果**：
  - 打开知识网默认聚焦已学与笔记核心节点（页面清爽无 200+ 未学点拥堵），点按开关即可一键查看全部未规划节点；拖拽任意节点时，1–2 跳关联节点像被轻细弹簧牵引般顺滑联动、松手迅速阻尼停稳；背景 WebGL2 同步暂停以保持满帧顺滑。
  - 新建笔记落地或首次点亮「已掌握」时，节点向外绽开一道安静清晰的翡翠色单线同心脉冲光环与连线描边。
- **数据写回**：计算所得布局坐标驻留前端内存节点对象（`n.x / n.y / n.tx / n.ty / n.fx / n.fy`），`showUnlearned` 为瞬态视图开关，不写回后端图谱表。
- **验收标准**：
  - 200 节点图谱首次关联图布局 Worker 耗时 `< 250ms` 且 `wasm === true`（回退环境亦 `< 400ms`）；
  - 标准进入知识网 `showUnlearned === false`，点击 `#gShowUnlearnedChk` 后隐藏未规划节点即时加入图谱并完成弹性布局；
  - 注入含 `si: -1` 与 `ti: n + 5` 的越界边消息至 `graph_worker.js`，返回坐标数组中 `NaN` 数量恒为 `0`；
  - 新笔记入库或触发节点掌握时 `_celebrations` 队列产生 1 条脉冲记录并于 `600ms` 内自动清零归稳；拖拽松手后 `2s` 内 `simAlpha === 0` 且渲染循环自动停止。

---

## 4. 用户引导路径

### 4.1 路径 A：冷启动（首次打开应用）

1. **首帧同步着色（`< 16ms`）**：浏览器/WebView 解析 [index.html](../../frontend/index.html#L19-L85)，无本地缓存时沿用开箱默认值 `theme="light"`、`skin="atelier"`（书卷暖纸 `#F6F2E9`）、`palette="amber"`（暖棕琥珀 `#9A521E`）、`motion="2"`、`guideStyle="circle"`，屏幕直接呈现柔和暖纸底色，无深浅色闪烁。
2. **核心壳与功能球挂载**：[main.js](../../frontend/js/main.js#L146-L154) 挂载应用内圆形功能球——Windows 桌面壳右下角浮现细线圆导览盘，普通浏览器右下角收敛为极小 `28px` 唤出圆点，手机端（`<= 860px`）中下方正中浮现 `44px` 细线功能球。
3. **空态星野与后台着色器就绪**：空库首次落地「今日」或「对话」欢迎页时，欢迎卡片内衬稀疏确定性单色星点（桌面 28 颗 / 手机 14 颗）；随后 `shader.init()` 异步完成 WebGL2 编译，纸面底纹缓缓浮现低于 3% 中心对比度的圆反演网格；系统持续稳定运行 `4000ms` 后 [boot_guard.js](../../frontend/js/boot_guard.js#L157) 清零启动失败计数。

### 4.2 路径 B：日常使用（调参、切页与物理交互）

1. **在设置页定制质感与动效**：打开「设置 → 外观手感」，用户点选 5 套几何纹理瓦片与对应动效档位，右侧实时预览卡（`mountBgLivePreviewCanvas`）与背后全屏 WebGL2 背景即时联动，分段器滑块经 `translate3d` 跟手滑动；点选 6 套功能球样式实时切换右下角/底部几何图案；全部修改经 `350ms` 防抖自动写入本地与后端。
2. **今日查看与切页流转**：在「今日」首页，主卡右侧 72 刻度星盘低速分层旋转，点击可轻拨加速；勾选今日计划项后，手机功能球外环 `1.5px` 进度弧顺时针推进；点击主卡或导航切换至「对话」，桌面端从点击坐标展开三拍几何化圆转场，手机端即时平滑切入；在卡片右上角点击放大，弹窗以 `320ms` FLIP 原地放大，按 `Esc` 后 `220ms` 收回原位。
3. **知识网拖拽与复习翻卡**：切入「知识网」时背景 WebGL2 自动暂停，WASM/空间网格 Worker 在后台求解后 320ms 错峰落位，默认隐藏未规划节点（可一键切开），拖拽节点呈现 Obsidian 级弹性弹簧牵连，新笔记入库或概念掌握点亮时播放 `_celebrations` 脉冲光环；切入「练习」点击闪卡执行 3D 镜像翻转复习。

### 4.3 路径 C：异常、降级与空态恢复

1. **WebGL2 不可用或 GPU 上下文被回收**：Android 切后台触发 `webglcontextlost` 时，`shader_bg.js` 自动挂起 rAF 防止崩退；回到前台触发 `webglcontextrestored` 后自动重建管线；若设备无 WebGL2 支持或触发软件模拟性能警告，页面无报错无缝退化为纯净纸面。
2. **连续异常启动自动安全模式**：若连续 2 次在 4 秒稳定窗口内异常崩溃（或用户主动访问 `?safe=1`），`boot_guard.js` 激活安全修复模式，[main.js](../../frontend/js/main.js#L161) 跳过 WebGL2 着色器初始化并展示顶部可一键退出的修复横幅，保护全部学习数据完好。
3. **无障碍与专注模式**：操作系统开启「减少动态效果」后，WebGL2 停于静止单帧、星盘与谐振仪静置、三拍转场降为 `140ms` 淡入、弹窗与功能球降为 `120ms` 纯透明度、按钮与闪卡取消位移和 3D 旋转；开启专注模式（`data-focus="1"`）后背景着色器淡出并暂停渲染循环。

---

## 5. 耦合契约

下表仅列出本模块与其他板块及底座之间允许的接口、事件与数据方向；全部越界边界约束见第 7 节对应编号。

| 交互方向 | 允许的接口 / 事件 / 共享数据 | 用途说明 | 关联约束 |
|---|---|---|---|
| **设置（13/19） → 动效内核（15）** | `app.shader.configure({ motif, motion })`、`app.shader.syncTheme()`、`app.applyGuideStyle(id)`、`app.applyTheme()`、`app.applySkin()` | 实时同步纹理、动效档位、主题色、皮肤与功能球引导样式 | `L-01`、`L-05`、`L-08` |
| **前端动效层（15） ↔ 后端系统接口** | `GET /api/system/preferences`、`PUT /api/system/preferences`（字段 `appearance.canvas_motif` / `motion` / `guide_style` / `appearance_updated_at`） | 读取与持久化外观动效配置，配合 `kw_local_prefs_v1` 时间戳双写 | `L-08`、`L-13` |
| **今日（01） → 功能球（15）** | `window` 自定义事件 `kw:plan-progress`（载荷 `{ done, total }`）与缓存 `window.__kwPlanProgress` | 同步今日计划完成进度至手机功能球外圈 `1.5px` 进度弧与无障碍标签 | `L-06`、`L-12` |
| **功能球（15） → 全局导航（01/14）** | `app.switchView(view, param, origin)`、`app.chat.setHomeMode(mode, origin)`、`SpiroActionRegistry` | 以展开圆心为原点路由跳转并同步高亮状态 | `L-06`、`L-07` |
| **全局壳（main.js/chat_view.js） → 转场（15）** | `runMorphTransition({ originX, originY, outgoingEl, incomingEl, useViewTransition, onCommit })`、`getOriginFromEvent()` | 驱动三拍几何化圆切页并维护 `activeToken` 竞态保护 | `L-04`、`L-10` |
| **知识网（03） ↔ 物理核（15）** | `Worker.postMessage({ id, nodes, edges, centers, steps })` / `onmessage({ id, positions, wasm, stepsRun })`、`#view-graph.active` 状态观测 | 后台求解力导向坐标，并在图谱活跃时让背景 WebGL2 暂停释放 GPU | `L-02`、`L-11` |
| **启动守卫（20） → 着色器（15）** | `isSafeModeActive()`、`recordRuntimeEvent()` | 连崩安全修复模式下跳过 WebGL2 初始化并导出脱敏诊断状态 | `L-02`、`L-13` |
| **宿主原生壳（17） ↔ 动效层（15）** | `isNativeMobileShell()`、`window.KnowWeaveNative`、`window.chrome.webview.postMessage` | 识别桌面壳默认开启功能球、Android 壳禁用 `startViewTransition` 并同步顶栏色 | `L-04`、`L-06`、`L-14` |

---

## 6. 可调参数

| 参数名 | 定义位置（文件:行） | 默认值与范围 | 暴露层级 | 调整影响 |
|---|---|---|---|---|
| `appearance.canvas_motif` | [system.py:209](../../backend/app/api/system.py#L209)、[shader_bg.js:6](../../frontend/js/shader_bg.js#L6) | `inversion_grid`；枚举 `none \| inversion_grid \| golden_spiral \| lissajous \| polar` | L1 日常（设置 → 外观） | 切换 WebGL2 背景数学几何纹理或完全关闭背景渲染 |
| `appearance.motion` | [system.py:208](../../backend/app/api/system.py#L208)、[studio_view.js:114](../../frontend/js/studio_view.js#L114) | 桌面 `2`、手机默认静态省电 `0`；整数 `0–3`（受纹理 `maxMotion` 与手机端裁剪） | L1 日常（设置 → 外观） | 桌面支持 4 档调节；手机端默认静态低耗帧，联动控制背景速率、缓动错峰与闪卡翻转 |
| `appearance.mobile_flow_bg`（规划） | [studio_view.js](../../frontend/js/studio_view.js)、[shader_bg.js](../../frontend/js/shader_bg.js) | `False`（布尔开关，手机端 `<= 860px` 专属） | L1 日常（手机设置 → 允许流动背景（实验）） | 默认关闭保持静态低耗帧，手动开启后在手机端放行轻柔微动与 `inversion_grid` 触控跟随 |
| `appearance.guide_style` | [system.py:203](../../backend/app/api/system.py#L203)、[spiro_engine.js:10](../../frontend/js/spiro_engine.js#L10) | `circle`；枚举 `circle \| compass \| prism \| orbit \| spiro \| minimal` | L1 日常（设置 → 外观） | 切换功能球中心几何线稿与展开轨道图案 |
| `kw_corner_dial_v9` | [spiro_floating.js:14](../../frontend/js/spiro_floating.js#L14) | `{ visible, desktopPos: null, mobilePos: null }`，`rx ∈ [0.04, 0.96]`、`ry ∈ [0.05, 0.96]` | L2 自动记忆 | 分别持久化桌面与手机端功能球显隐及相对比例停靠坐标 |
| `kw_guide_style_explicit_v2` | [main.js:148](../../frontend/js/main.js#L148)、[main.js:572](../../frontend/js/main.js#L572) | 字符串（6 种 `GUIDE_STYLES` ID 之一） | L2 自动记忆 | 本地显式锁定用户选择的功能球样式，防止启动覆盖 |
| `--dur-micro / comp / layout / story` | [app.css:82-86](../../frontend/css/app.css#L82-L86) | `120ms / 240ms / 320ms / 480ms`；减动效态后三者降至 `120ms` | L3 视觉令牌 | 统一全站微交互、面板显隐、布局展开与叙事弧线时长 |
| `--ease-micro / out / in-out / spring` & `--stagger` | [app.css:87-91](../../frontend/css/app.css#L87-L91) | 四条三次贝塞尔曲线 + `30ms`（档位 `0/1` 与减动效态 `--stagger` 归 `0ms`） | L3 视觉令牌 | 控制全站加速减速曲线、微回弹（~2%）与列表/转盘错峰节奏 |
| `MOTIF_MAX_MOTION` / `MOTIF_MOBILE_FOLLOW` | [shader_bg.js:7-8](../../frontend/js/shader_bg.js#L7-L8)、[studio_view.js:57-108](../../frontend/js/studio_view.js#L57-L108) | `polar: 2`、`none: 0`、其余 `3`；移动端仅 `inversion_grid: true` | L4 源码常量 | 单一纹理×端别能力矩阵，驱动设置 UI 可选项裁剪与着色器上限 |
| 背景 DPR 与节流帧间隔 | [shader_bg.js:184](../../frontend/js/shader_bg.js#L184)、[shader_bg.js:304](../../frontend/js/shader_bg.js#L304) | DPR 手机 `0.85` / 桌面 `1.2`；间隔桌面 `22–45ms` / 手机 `28–72ms` | L4 源码常量 | 平衡高分屏锐度与中低端移动设备 GPU 功耗发热 |
| 背景中心衰减与峰值透明度 | [mathematical_field.frag:196-200](../../frontend/shaders/mathematical_field.frag#L196-L200) | 中心权重 `0.76`；中心基线约 `~3.2%`（浅 `2.89%` / 深 `3.19%`，上限 `<= 4%`）；外围峰值 `<= 6.2%` | L4 着色器常量 | 控制背景几何场在中心读字区极低对比通透度与边缘微光清晰度 |
| 时间步归一化与自动降级阈值 | [shader_bg.js](../../frontend/js/shader_bg.js)（规划） | `1 - Math.exp(-k * dt)`（`dt <= 0.05s`）；连续 8 帧 `> 33ms` 或电量 `<= 20%` 未充电 | L4 源码常量 | 保证 60/120Hz 阻尼一致性并在低帧率/低电量下自动回落静态省电帧 |
| `showUnlearned` / `_celebrations` | [graph_view.js:61,81,675](../../frontend/js/graph_view.js#L61) | `showUnlearned = false`；脉冲光环 `560ms`（扩散 `+18px`）+ 连线 `480ms` | L1 顶栏开关 / L4 常量 | 默认隐藏未规划节点并支持一键切换；新笔记或节点达成时播放成就脉冲 |
| 三拍转场分拍时长 | [transitions.js:107-109](../../frontend/js/transitions.js#L107-L109) | 轻柔档 `70 / 300 / 220ms`；标准/跟随档 `95 / 410 / 300ms`；减动效 `140ms` | L4 源码常量 | 调整化圆、扩散揭示与弹性回落三拍节奏 |
| 旋轮线采样密度、DPR 与自动变形周期 | [spiro_engine.js:359,392,397,494,760](../../frontend/js/spiro_engine.js#L359) | 静息间隔手机 `54ms`/桌面 `36ms`；自动变形间隔 `7200ms`/时长 `2200ms`；DPR 手机 `1.4`/桌面 `1.65`；采样 `340/780/140` | L4 源码常量 | 控制密织内摆线细丝平滑度与移动端 2D Canvas CPU 占比 |
| 空态星野点数、种子与流星间隔 | [starfield_empty.js:32,35,50,60,98,105](../../frontend/js/starfield_empty.js#L32) | 桌面 `28` / 手机 `14` 颗；`seed = 1337`；流星间隔 `6.2–10.0s` / 周期 `760ms`；DPR `1.5/2.0` | L4 源码常量 | 决定空态星点疏密、确定性排布与流星克制度 |
| 今日星盘角速度与拨动阻尼 | [daily_home.js:2686,2703-2708](../../frontend/js/daily_home.js#L2686) | 分度盘 `+4.2` / 黄道 `-6.8` / 窥衡 `+11.2 °/s`；点击 `+125 °/s`（上限 `260 °/s`）；阻尼 `0.22^dt`；视差 `±4.8px` | L4 源码常量 | 调节主卡浑天星盘静谧旋转与拨动惯性手感 |
| 知识网物理步数、空间网格与早停阈值 | [graph_worker.js:37,39,74,83,185,195](../../frontend/js/graph_worker.js#L37) | 步数 `200/150/110/80`；WASM 上限 `n <= 260`；网格 `260px`；`repK = 6800*alpha`；阻尼 `0.8`；早停 `s >= 35 && maxStepSq < 0.12` | L4 源码常量 | 平衡大图收敛质量、WASM/空间网格切换点与布局求解延迟 |

---

## 7. 限制与约束

本节集中收纳所有设计边界、禁止事项、反例防护、性能上限及本模块相关的已定稿决策。

- **`L-01` 视觉克制与无玻璃无粒子红线**（2026-12-09 定稿）：严禁在背景、卡片、弹窗、顶栏或高频变换节点上新增 `backdrop-filter: blur(...)` 毛玻璃、霓虹发光阴影、商业弹跳 `bounce-easing` 曲线、3D 首屏英雄动画、彩色系统 Emoji 或图片底纹；`spiro` 线稿严禁添加深色实底填充。**原因**：保障纸墨阅读专注度并避免 Android WebView 变换层叠加模糊引起的合成闪屏（`KW-111`、`KW-131`）。**检查方式**：CSS 静态扫描检查新增 `backdrop-filter` 与 `bounce` 关键字，全站图标仅引用 [icons.js](../../frontend/js/icons.js)。
- **`L-02` 背景对比度上限、手机静态省电默认与自动降级护栏**：WebGL2 背景几何场在中心读字区对比度严格不得超过 `4%`（基准约 `~3.2%`，外围强调峰值 `<= 6.2%`）；手机端（`<= 860px`）默认必须走静态低耗单帧，禁止未获用户开启「允许流动背景（实验）」开关前在移动端持续空转 rAF；桌面与手机端在 `document.hidden`、`data-focus="1"`、`#view-graph.active`、`motif === 'none'`、`prefers-reduced-motion: reduce`、安全修复模式（`isSafeModeActive()`）以及低帧率（连续 8 帧 `> 33ms`）/ 低电量（未充电且 `<= 20%`）下必须自动暂停或回落静态单帧，且运动插值必须使用 `1 - exp(-k * dt)` 时间步归一化，严禁无视刷新率写死帧衰减常数。**原因**：保障中心读字专注度、跨刷新率手感一致及移动设备续航与渲染稳定性（`KW-128`、`KW-141`）。**检查方式**：检查 `app.shader.getDebugState().loopRunning` 在静态/省电/降级条件下均为 `false`，中心采样差值 `<= 4%`。
- **`L-03` 纹理×端别能力边界**（2026-12-10 定稿）：禁止在「跟随鼠标 / 跟随触控」模式下整体平移黄金螺线或极坐标星环的极点，所有跟随效果必须限定为固定极点 + 光标近域局部空间扭曲或相位耦合；纯色静谧（`none`）固定静止（`maxMotion = 0`），极坐标星环（`polar`）仅开放至标准流动（`maxMotion = 2`），手机端（`<= 860px`）仅对圆反演网格（`inversion_grid`）开放「跟随触控」，禁止向不支持的纹理或触屏端误露「跟随鼠标」选项。**原因**：保持几何构图稳定性并杜绝触屏误导文案（`KW-128`、`KW-157`）。**检查方式**：单元测试与 UI 巡检核对 `BG_MOTIF_OPTIONS` 与 `MOTIF_MAX_MOTION`/`MOTIF_MOBILE_FOLLOW` 完全一致。
- **`L-04` View Transitions API 适用边界与异常防护**：`document.startViewTransition()` 仅允许在非 Android 原生壳的明暗主题与皮肤切换（`applyTheme` / `applySkin`）中启用，普通视图切换（`switchView` / `setHomeMode`）必须传入 `useViewTransition: false` 走 WAAPI 圆形裁剪路径；任何调用 `startViewTransition` 处必须对 `ready`、`updateCallbackDone`、`finished` 全部捕获异常，严禁遗留未处理 Promise rejection（`unhandledrejection`）。**原因**：消除 Android WebView 切肤瞬闪与普通切页旧快照残影及缩放期 `InvalidStateError`（`KW-129`、`KW-156`）。**检查方式**：E2E 切页与切主题中途 `resize` 断言 `console.error` 与 `pageerror` 为 `0`。
- **`L-05` 无障碍偏好与背景静置严格解耦**（2026-12-09 定稿）：`prefers-reduced-motion: reduce` 属于系统级无障碍总闸，开启时全站（含星盘、谐振仪、转场、功能球、闪卡与按钮）必须同步降级；而用户将背景纹理设为静置（`data-motion="0"`）不得冻结今日主卡 72 刻度星盘与跨学科双域谐振仪。**原因**：用户关闭背景流动通常为减少阅读干扰，同时仍期望主卡与跨科观察保留动态生机（`KW-132`）。**检查方式**：自动化脚本在 `data-motion="0"` 下采样 `data-astro-deg` 与 `data-ins-phase` 确认双帧递增，在 `prefers-reduced-motion: reduce` 下确认两者归 `0`。
- **`L-06` 应用内 7 瓣圆形功能球导航宪法与跨应用悬浮窗废止**（2026-12-13 对齐定稿）：严禁重新引入跨应用操作系统级悬浮窗（已永久移除 Android `SpiroOverlayService`/`SYSTEM_ALERT_WINDOW` 与 Windows `知络万花尺悬浮窗.exe`）；严禁在手机端保留或恢复底部横条标签栏 `#mobileTabbar`（须彻底删除遗留 DOM）或在左滑抽屉重复显示主导航 `#mainNav`；应用内功能球外圈 7 瓣（`今日 / 对话 / 笔记 / 知识网 / 练习 / 网课 / 设置`）必须与桌面 7 项导航完全对称，采用局部画布（桌面 `320×320px` / 手机 `260×260px`），禁止回退为 `100vw×100vh` 全屏画布，手机端页面底部保留 `>= 96px + safe-area` 净空。**原因**：消除系统高敏权限风险、手机 WebView 纹理重传掉帧与双端导航错位（`KW-121`、`KW-140`、`KW-142`）。**检查方式**：`AndroidManifest.xml` 零 `SYSTEM_ALERT_WINDOW`；手机 `360×780` 断言 `#mobileTabbar` 不存在且功能球与底层控件零重叠。
- **`L-07` 功能球同心与退场时长约束**：功能球展开与收起期间，画布圆心与核心球心必须保持重合（水平偏差 `<= 1px`），禁止使用简写 CSS `transition: opacity ...` 覆写 `transform` 过渡导致半透画布瞬移跳变；退场总时长必须小于或等于入场总时长（当前退场 `~270ms <=` 入场 `~292ms`）。**原因**：防止收起滞空分离与闪烁跳变（`KW-130`）。**检查方式**：受控时钟 `0–300ms` 逐帧采样球心与画布中心矩形坐标差。
- **`L-08` 动效与外设状态隔离（零越权修改布局）**：切换背景纹理、动效档位或功能球样式不得改动页面栅格列宽、圆角或内容高度；仅允许对 `transform`、`opacity`、`clip-path` 与 SVG `transform`/`d`/`stroke-dashoffset` 做动画，禁止在高频动画帧中修改 `width`/`height`/`top`/`left` 或同步读取 `getComputedStyle`/`clientWidth` 触发布局回流（主题颜色须缓存）。**原因**：维持 60fps 合成线程性能与跨皮肤布局恒定（`KW-110`、`KW-129`）。**检查方式**：Chrome DevTools Performance 面板录帧确认动画期无强制重排（Forced Reflow）警告。
- **`L-09` 空态星野场域边界**：`mountEmptyStarfield()` 仅允许挂载在无正文内容的空态卡片与欢迎页，严禁铺设在有对话消息、笔记正文、题库解析或设置长列表的阅读视图下。**原因**：防止背景微点与数学公式、标点符号视觉混淆。**检查方式**：有消息会话页与笔记阅读页 DOM 断言 `.kw-empty-stars` 数量为 `0`。
- **`L-10` 转场与 SVG 悬停隔离**：视图异步切换必须经 `activeToken` / `_switchSeq` 最新胜出（latest-wins）取消旧转场；SVG 元素严禁在同一节点同时书写定位属性 `transform="translate(...)"` 与 CSS `:hover { transform: scale(...) }`，必须用外层定位 `<g>` 与内层缩放节点物理隔离。**原因**：杜绝连续切页卡死残影（`KW-015`、`KW-105`）与悬停瞬移左上角（`KW-133`）。**检查方式**：快速连切 5 视图 E2E 断言与路径徽章悬停外接盒位移 `< 1px`。
- **`L-11` 图谱物理主线程禁忌与越界边防线**：禁止在主线程同步执行 $O(N^2)$ 全图力导向迭代，全图求解必须交由 Web Worker（`graph_worker.js` + `physics.wasm`）；Worker 必须在计算前拦截 `si < 0 || ti < 0 || si >= n || ti >= n` 越界边；WASM 内存页为 2 页（128KB，每节点 4 个 `f64` 共 32 字节，理论上限 `4096` 节点，实码保守限定 `n <= 260`），禁止越界写入线性内存。**原因**：避免主线程掉帧与 `NaN` 坐标污染整个画布（`KW-134`）。**检查方式**：Worker 越界边与大规模节点单测。
- **`L-12` 跨学科谐振仪数据诚实约束**（2026-12-09 定稿）：跨学科双域谐振仪中禁止硬编码任何虚构匹配分数（如旧版写死的 `91%`），无真实跨学科关联时卡片须紧凑收起。**原因**：维护学习数据真实性（`KW-132`）。**检查方式**：静态检查 `daily_home.js` 与页面渲染文本零硬编码 `91%`。
- **`L-13` 隐私安全与工作区隔离约束**（2026-12-07 / 2026-12-12 定稿）：本模块所有前端脚本、日志与诊断输出不得记录明文 API Key、Token、密码、局域网 IP 或 `127.0.0.1` 回环地址（所有运行时事件须经 `boot_guard.js:sanitizeDiagnosticText()` 脱敏）；工作区严格限定在 `c:\Users\Lenovo\Desktop\智能ai嵌入式知识库app`，不得影响 `8767` 保留端口与其他非知络项目。**原因**：满足全站隐私红线与环境隔离。**检查方式**：导出脱敏诊断包后正则校验零密钥与内网 IP 残留。
- **`L-14` 双端资产一致性红线**：修改 `frontend/` 下任一着色器、动效脚本或样式表后，发版前必须执行 `mobile/build_apk.bat`（串联 `sync_web.mjs → cap sync android → assembleDebug`）同步至 `mobile/www/`，禁止仅更新桌面端而遗留旧版 APK 资产。**原因**：防止手机端丢失最新动效修复与安全补丁（`KW-144`）。**检查方式**：SHA-256 比对 `frontend/` 与 `mobile/www/` 全量资产哈希 `0` 漂移。
- **`L-15` 知识网 Obsidian 物理边界与禁止暗边迷雾黑斑/辐射布局**：知识网视图永久收敛为「脉络树 / 关联图 / 列表」三态，必须保留 `showUnlearned = false` 默认隐藏未规划节点 + 一键显隐开关及新笔记/新节点达成 `_celebrations` 成就脉冲动画；**严禁恢复「未学区域暗边迷雾黑斑（Dark Fog Overlay）」或「辐射同心圆布局（Radial Layout）」**，并不得在背景或坐标网格叠加过重暗角形成四周黑斑；成就动效严禁使用粒子炸裂。**原因**：保持 Obsidian 级清澈纸墨画布与聚焦学习体验，杜绝无效辐射图与暗边脏污回归（`KW-031`、子方案 03 `L-07`）。**检查方式**：检查 `graph_view.js` 零辐射布局分支与暗边迷雾滤镜，初始加载断言 `showUnlearned === false` 且 `#gShowUnlearnedChk` 存在。

---

## 8. 测试方法与技巧

### 8.1 自动化测试

#### 已有后端回归用例（实码核验通过）

- 运行全量后端回归：`cd backend; .\.venv\Scripts\python.exe -m pytest -q`（2026-12-12 基线：`210 passed`，约 30s）。
- 与本模块直接相关的既有后端用例：
  - [backend/tests/test_plugins_and_e2e.py:64-73](../../backend/tests/test_plugins_and_e2e.py#L64-L73) — `test_plugins_tools_skills_and_preferences`：验证 `PUT /api/system/preferences` 持久化 `appearance.canvas_motif = "golden_spiral"` 与 `export-config` / `import-config` 往返无损。

#### 待补充自动化用例（用例名 · 输入 · 预期）

| 用例名 | 输入 | 预期 |
|---|---|---|
| `test_appearance_motion_motif_validation`（后端 pytest） | 向 `PUT /api/system/preferences` 分别提交合法值与非法值（`canvas_motif: "invalid_x"`、`motion: 99`、`motion: -3`、`guide_style: "unknown"`） | 合法值原样持久化；非法纹理回退 `inversion_grid`，`motion` 按纹理上限钳制至 `0–3`（`none→0`、`polar→2`），非法样式回退 `circle` |
| `test_webgl_all_motifs_reload_no_blank`（Playwright E2E） | 桌面 `1280×800` 下依次将 `canvas_motif` 切为 `none` / `inversion_grid` / `golden_spiral` / `lissajous` / `polar`，每次刷新页面并采集控制台错误与 `document.body.innerHTML.length` | 5 次刷新均零 GLSL/JS 错误、`body` 长度 `> 5000`、`app.shader.getDebugState().motif` 与所选一致（回归 `KW-116`、`KW-128`） |
| `test_motion_zero_preserves_astrolabe_and_resonance`（Playwright E2E） | 桌面设置 `appearance.motion = 0`（不开启系统减少动效），在今日页间隔 `450ms` 两次读取 `#dailyAstrolabeStage.dataset.astroDeg` 与 `[data-ins-stage].dataset.insPhase` | 背景 `effectiveMotion === 0` 且 `loopRunning === false`，同时星盘角度与谐振仪相位均严格递增；开启 `reducedMotion: 'reduce'` 后两者均置 `0`（回归 `KW-132`） |
| `test_spiro_mobile_geometry_and_frame_timing`（Playwright E2E） | 手机 `360×780` 视口测量 `#spiroCoreHit` 中心 X、展开 7 项后圆心与按钮矩形、软键盘聚焦 `input` 后样式及收起 0–300ms 逐帧坐标 | 居中误差 `<= 1px`、展开收起圆心水平偏移 `0px`、`#mobileTabbar` DOM 不存在、聚焦输入框时 `opacity === '0'`、退场总时长 `<=` 入场（回归 `KW-121`、`KW-130`） |
| `test_mobile_webgl_static_default_and_degrade`（Playwright E2E） | 手机 `360×780` 默认加载观察 `getDebugState()`；手动开启「允许流动背景（实验）」并模拟连续 8 帧 `> 33ms` 或 `getBattery` 低电量 `15%` 未充电 | 默认态 `effectiveMotion === 0` 且 `loopRunning === false`；开启实验开关后可流动，注入低帧率或低电量后自动降级 `autoDegraded === true` 且 `loopRunning === false` |
| `test_graph_obsidian_physics_unlearned_and_celebration`（Playwright E2E） | 打开「知识网」检查初始 `showUnlearned` 状态、切换 `#gShowUnlearnedChk` 显隐、新建笔记或点击「标为学会」触发掌握 | 默认 `showUnlearned === false` 且显示未规划计数；切换开关即时显隐并流畅物理布局；达成瞬间 `_celebrations` 触发单线光环脉冲并在 `600ms` 归稳，无暗边迷雾或辐射布局 |
| `test_rapid_view_switch_race_and_resize`（Playwright E2E） | 桌面 `1280×800` 在 `100ms` 间隔连续点击 5 个主导航并中途触发 `setViewportSize(1024, 720)`，同步切换浅/深色主题 | `pageerror === 0`、终态 `.view.active` 数量恒为 `1`、`.nav-btn.active` 数量恒为 `1`、`#kwMorphPortal` 含 `.hidden`（回归 `KW-015`、`KW-129`） |
| `test_graph_worker_oob_edge_and_early_stop`（Node/Playwright 单测） | 向 `graph_worker.js` 派发 `n = 200` 含越界边 `{si: -1, ti: 2}`、`{si: 0, ti: 205}` 的布局任务，以及 `n = 600` 大图任务 | 返回坐标零 `NaN`/`Infinity`；`n = 200` 命中 WASM（`wasm === true`）；`n = 600` 启用空间网格且总求解耗时 `< 500ms`（回归 `KW-134`） |
| `test_flashcard_motion_zero_no_rotation_duration`（Playwright E2E） | 设 `data-motion="0"` 后点击 `#dailyFlashInner` / `#flashInner` 翻卡 | 计算样式 `transitionDuration` 约为 `0.001ms`，立即展示背面答案零旋转过渡 |
| `test_frontend_mobile_asset_hash_parity`（PowerShell / CI 巡检） | 计算 `frontend/` 与 `mobile/www/` 共有静态文件的 SHA-256 哈希集合 | 差异文件数为 `0`（回归 `KW-144`） |

### 8.2 手工验收脚本

#### A. 桌面视口（`1280×800`）

1. **冷启动与默认纹理**：清空 `localStorage` 后打开应用 → 预期首屏即刻以书卷暖纸 `#F6F2E9` 呈现无闪黑；背景出现极淡圆反演网格；控制台零错误；普通浏览器右下角见 `28px` 唤出圆点，桌面壳见细线旋轮圆盘。
2. **纹理能力矩阵切换**：进入「设置 → 外观手感」，依次点击「纯色静谧」「极坐标星环」「黄金螺线」「谐振波纹」「圆反演网格」→ 预期「纯色静谧」隐藏动效分段器；「极坐标星环」仅显 3 档无「跟随鼠标」；切至「黄金螺线」+「跟随鼠标」移动光标，极点固定右偏黄金分割位、旋臂沿光标泛起切向微光；按 `F5` 刷新后主壳完整不白屏。
3. **三拍转场与明暗圆反演**：点击侧栏浅/深色按钮 → 预期从按钮处圆形扫屏 `550ms` 完成切换；依次点击「今日 → 对话 → 笔记 → 知识网 → 练习」，并尝试快速连切 3 项 → 预期三拍化圆扩散顺滑，终态仅单视图激活且侧栏仅单点高亮。
4. **今日星盘、谐振仪与路径徽章**：切回「今日」并设动效为「关闭（`0`）」→ 预期背景纹路静置，主卡右侧 72 刻度星盘仍慢速分层自转、点击获得惯性加速并柔和减速；跨学科双域谐振仪双波流动无「91%」假分数；悬停学习路径节点徽章仅原地微放大零左上角偏移；点击卡片右上角放大钮以 FLIP 展开、按 `Esc` 收回原位。
5. **功能球拖拽与快捷键**：按 `Alt+S` 唤出右下角功能球，按住拖至左下角松手再拖回默认位 `28px` 内 → 预期拖至左下角刷新后坐标保留，拖回右下角近邻处自动吸附默认角；点击球心展开 7 项圆盘、点击「知识网」跳转，确认 `app.shader.getDebugState().loopRunning === false`。

#### B. 手机视口（`360×780`）

1. **功能球居中与底栏消除**：在 DevTools `360×780`（或 Android 真机）冷启应用 → 预期页面底部无横条标签栏、左滑抽屉无重复主导航，底部中央正中呈现 `44px` 圆形功能球且外环随今日计划勾选顺时针推进。
2. **展开同心、退场时序与避让**：轻点功能球 → 预期纸色薄幕无模糊渐显，7 个 `52px` 圆钮同心顺时针弹出、中心图标变 `×`；点遮罩收回时圆钮逆序归巢无跳变；切至「对话」并点击底部输入框 → 预期功能球完全隐身（`opacity: 0`）不遮挡发送钮与输入文字；收起键盘后自动复现。
3. **手机端纹理与静态省电开关**：进入「设置 → 外观手感」→ 预期手机端默认显示静态低耗背景（无持续流动画帧）；打开「允许流动背景（实验）」开关后，动效分段器在选中「圆反演网格」时显示「静止 / 轻柔微动 / 跟随触控」，切到「黄金螺线」或「谐振波纹」时自动隐藏「跟随触控」；选「圆反演网格 + 跟随触控」后在屏幕空白处按压滑动，背景网格随指尖产生局部弹性弯折，松手约 2 秒后恢复静止省电。
4. **空态星野、知识网脉冲与闪卡**：新建空白对话进入欢迎态 → 预期背景浮现 14 颗静态墨点且无流星；切至「知识网」确认默认隐藏未规划节点，点开一键开关即刻展现全网；新建笔记或将节点「标为学会」确认节点绽开绿色脉冲光环；切至「练习」打开闪卡，将动效调至「静止」后点卡面 → 预期直接切换正背面零旋转眩晕。

### 8.3 边界与故障注入

| 故障 / 边界场景 | 注入方法 | 预期系统表现 |
|---|---|---|
| **WebGL2 上下文丢失与恢复** | DevTools Console 执行 `const ext = app.shader.gl.getExtension('WEBGL_lose_context'); ext.loseContext();` 等待 2 秒后执行 `ext.restoreContext()` | 丢失瞬间 `app.shader.contextLost === true`、`raf === 0` 且界面零白屏零报错；恢复后自动重编译着色器并恢复绘制 |
| **系统开启减少动态效果** | DevTools Rendering 面板勾选 `Emulate CSS media feature prefers-reduced-motion: reduce` | 背景停单帧静止；今日星盘与双域谐振仪静置（`data-astro-animated="0"`、`data-ins-animated="0"`）；切页退化 `140ms` 淡入；功能球与弹窗退化 `120ms` 淡入；按钮取消下压位移 |
| **安全修复模式（连崩降级）** | 访问 `http://127.0.0.1:8765/?safe=1`（或将 `kw_web_boot_guard_v1` 中 `consecutiveFailures` 设为 `2` 后刷新） | 顶部展示安全修复横幅；`app.shader.gl === null`（跳过 WebGL2 初始化）；全部学习业务与本地数据保持完整可读 |
| **离线断网改外观** | DevTools Network 切至 `Offline`，在设置页切换纹理、动效档与功能球样式并刷新 | 本地 `kw_local_prefs_v1` 立即生效且刷新不回退，断网状态下零未捕获 Promise 报错弹窗 |
| **500+ 节点大图与越界边** | 知识网加载大规模图谱（或 Console 构造 600 节点发往 `graph_worker.js` 并掺入越界索引边） | Worker 自动切换 `cellSize = 260px` 空间网格、上限 `80` 步且过滤越界边，无 `NaN` 且主线程 UI 保持可点不卡死 |
| **中/英/日三语切换** | 在设置页依次切换 `zh-CN / en / ja` 并展开功能球与查看动效状态标签 | 功能球 7 项导航与关闭标签实时同步更新；检查 `spiro_floating.js` `_syncBallLabel()` 保持目标语言无回写中文（重点回归 `KW-137`） |
| **跨断点动态缩放（`1280 ↔ 360`）** | 不刷新页面直接拖动 DevTools 视口宽度跨越 `860px` 阈值多次 | 功能球自动重新计算轨道半径、画布尺寸与停靠位置；复核桌面壳宽窄切换可见性状态无丢失 |
| **专注模式与切后台** | Console 设 `document.documentElement.dataset.focus = '1'` 或切至其他浏览器标签页 | `#shaderBg` 透明并清空缓冲，`app.shader.getDebugState().loopRunning === false`；切回前台且退出专注模式后平滑恢复 |

### 8.4 调试与排障技巧

1. **实时状态探针（浏览器 DevTools Console）**：
   - 检查 WebGL2 背景实时状态：`window.app.shader.getDebugState()`（返回 `{ motif, configuredMotion, effectiveMotion, mobile, focusMode, loopRunning, dark }`）；
   - 检查功能球状态机与记忆坐标：`window.app.spiroWidget.engine.state` 与 `localStorage.getItem('kw_corner_dial_v9')`；
   - 核对今日动态 SVG 帧递增：`document.querySelector('#dailyAstrolabeStage')?.dataset.astroDeg` 与 `document.querySelector('[data-ins-stage]')?.dataset.insPhase`；
   - 核对后端外观落库值：`fetch('/api/system/preferences').then(r => r.json()).then(d => console.table(d.appearance))`。
2. **性能与合成层排查（Chrome / WebView2 DevTools）**：
   - 打开 `Rendering` 面板勾选 **Paint flashing** 与 **Layer borders**，拖动功能球或展开转盘时确认仅触发 GPU 合成层位移，无整页绿色重绘闪烁；
   - 打开 `Performance` 面板录制 3 秒背景流动与知识网拖拽，确认无紫色 `Recalculate Style` / `Layout` 长任务（强制同步回流）；
   - 在 `Sources` 面板对 `shader_bg.js:_compile` 与 `transitions.js:runMorphTransition` 打断点，可单步核对 GLSL 编译日志与 `activeToken` 竞态取消过程。
3. **脱敏诊断包与安全模式复现**：
   - 复现异常后在「设置 → 系统」点击导出诊断包（[boot_guard.js](../../frontend/js/boot_guard.js#L31-L55) 自动记录最近 80 条脱敏运行时事件与安全模式/渲染进程恢复计数）；
   - 通过 URL 参数 `?safe=1` 快速隔离判断崩溃是否由 WebGL2 着色器引起；排查双端不一致时在仓库根目录用 `Get-FileHash` 比对 `frontend/` 与 `mobile/www/` 哈希。

---

## 9. 参考项目与可借鉴点

| 名称 | 类型 | 真实链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **The Book of Shaders** | 开源项目 / 交互教程站 | https://thebookofshaders.com/（源码：https://github.com/patriciogonzalezvivo/thebookofshaders） | GLSL 片元着色器极坐标变换、周期函数等相线构图与 `smoothstep` 低对比纸感线条算法 | 第 3.2 节（WebGL2 数学几何背景场） |
| **Inigo Quilez · 2D Distance & Gradient Functions** | 技术论文 / 算法文档站 | https://iquilezles.org/articles/distgradfunctions2d/ | 闭式解析梯度配合屏幕偏导数 `dFdx`/`dFdy` 实现像素级等宽抗锯齿，根除 `atan` 在 $\pm\pi$ 处的撕裂接缝 | 第 3.2 节（`mathematical_field.frag` 黄金螺线与波纹） |
| **WebGL2 Fundamentals** | 动画与交互技术文档站 | https://webgl2fundamentals.org/ | 全屏单大三角形零几何开销渲染管线、预乘 Alpha 合成、DPR 分端封顶及 `webglcontextlost`/`restored` 恢复规范 | 第 3.2 节、第 7 节（`L-02`） |
| **Chrome Developers · View Transitions API** | 标准官方文档 | https://developer.chrome.com/docs/web-platform/view-transitions | `document.startViewTransition()` + `Math.hypot` 最远角半径圆形揭示、三态 Promise 容错与 `prefers-reduced-motion` 降级 | 第 3.3 节（主题圆反演与三拍转场） |
| **Motion (`motiondivision/motion`) & animations.dev** | 开源项目 / 动效工程标杆站 | https://github.com/motiondivision/motion 与 https://animations.dev | 短时长微交互标尺（`< 300ms`）、退场快于或等于入场、自定义 `ease-out` 曲线与起点感知 FLIP 原地放大过渡 | 第 3.1 节、第 3.3 节、第 3.7 节 |
| **Bartosz Ciechanowski · Mechanical Watch** | 动画与交互演示站 | https://ciechanow.ski/mechanical-watch/ | 精密天文仪器与齿轮系的多层独立角速度旋转、点击惯性拨动阻尼反馈与克制线稿信息层次 | 第 3.4 节（旋轮线）、第 3.6 节（72 刻度星盘与双域谐振仪） |
| **d3-force (`d3/d3-force`) & Obsidian Graph View** | 开源项目 / 标杆产品 | https://github.com/d3/d3-force 与 https://help.obsidian.md/Plugins/Graph+view | Velocity Verlet 速度阻尼衰减、`alpha` 退火调度、空间划分近线性斥力计算与 Obsidian 级弹性拖拽物理及聚焦过滤交互 | 第 3.8 节（知识网 Worker/WASM 物理核与胡克弹簧牵连） |

---

## 10. 历史问题与踩坑记录

本模块完整历史问题归档见 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，下表梳理模块 15 专属 7 条及高度耦合的跨模块踩坑教训：

| 问题编号 | 问题摘要 | 当前状态 | 根因与核心教训 |
|---|---|---|---|
| `KW-128` | WebGL2 动态背景 `motion=2` 静止、预乘 Alpha 黑边、`±π` 极角裂痕、跟随鼠标整体平移极点及移动端触控一刀切禁用 | 已修复 | 着色器缺少预乘 Alpha 与解析导数抗锯齿，早期直接平移极点且缺单一纹理×端别能力表；必须以 `BG_MOTIF_OPTIONS`/`MOTIF_MAX_MOTION`/`MOTIF_MOBILE_FOLLOW` 统一驱动 UI 与着色器。 |
| `KW-129` | 切页 CPU 回流掉帧、`startViewTransition` 未捕获 `DOMException`、手机端全屏画布与滚动模糊卡顿 | 已修复 | 普通切页启用 root View Transition 留快照残影且三态 Promise 漏 `.catch()`；已改为仅明暗/切肤启用 View Transition、普通切页走 WAAPI 裁剪兜底，手机功能球改局部 GPU 画布。 |
| `KW-130` | 万花尺单根曲线外扩聚回反复返工、390px 遮挡卡片及重构后 7 项逐帧时序/瞬移缺陷 | 已修复 | 复杂动效编码前须先定状态机分镜；CSS 状态覆写必须显式列全过渡属性避免简写 `transition: opacity` 覆盖 `transform` 造成 `76–88px` 瞬移跳变；保留受控时钟逐帧复验。 |
| `KW-131` | 逻辑链画布连线全量重建闪屏、拖拽卡顿与窄屏浮条遮挡节点按钮 | 已修复 | 拖拽每帧写 `innerHTML` 并在变换节点叠加 `backdrop-filter: blur` 致 Android WebView 闪屏；改 SVG 复用池、零模糊与 GPU `translate3d` + rAF 合帧后恢复流畅。 |
| `KW-132` | 今日主卡星盘与双域谐振仪遭误撤、被 `data-motion="0"` 误冻结及曾残留硬编码 `91%` 假分数 | 已修复 | 早期把背景纹理静置与操作系统无障碍减少动效混为一谈；已按原版恢复 72 刻度星盘与双域谐振仪、彻底移除假分数，并将 `_isReducedMotionPreferred()` 严格收紧为系统级偏好。 |
| `KW-133` | 今日学习路径节点徽章悬停时瞬移至画布左上角 | 已修复 | 同一 SVG 元素混用定位属性 `transform="translate(cx,cy)"` 与 CSS `:hover { transform: scale(...) }` 导致坐标被覆盖；改内外双层 `<g>` 物理隔离根治。 |
| `KW-134` | 过期原型页 `/spiro`（`spirograph.html`）黑屏崩溃，及 `graph_worker.js` 缺越界边上界校验注入 `NaN` | 已修复 | 移除废弃原型页须同步清路由与入口；`graph_worker.js:64` 已补齐 `si >= n || ti >= n` 上界拦截。 |
| `KW-121` | 圆形功能球高频回归（13 次）：花型黑边、遮挡发送与密钥框、展开不同心、在底栏 `#mobileTabbar` 间摇摆、误删应用内球及 360px 特定态不可见 | 部分修复 | 跨会话须固守「单一应用内同圆心功能球 + 移除手机底栏与 OS 跨应用悬浮窗」宪法；360px Code Pad / 特定抽屉态可见性与跨断点同步仍需写入发版几何门禁。 |
| `KW-116` | 切「黄金螺线」纹理刷新后偶发主壳白屏、设置关闭遮罩失效与直达 `?view=studio` 空白 | 未修复 | 需在主壳挂载与纹理初始化补强错误边界、核查黄金螺线偏好加载竞态并将 5 纹理切换+刷新纳入 CI 回归。 |
| `KW-141` | Android 杀进程重开及切后台 WebGL2 渲染进程回收后连续崩溃 | 部分修复 | 已加固 `shader_bg.js` 低功耗参数与 `webglcontextlost` 恢复、`MainActivity.java` `onRenderProcessGone()` 及 `boot_guard.js` 连崩安全模式，尚待实体机 `adb` 5 次冷热循环复验。 |
| `KW-137` / `KW-144` | 功能球标签在部分动态路径回写中文（`KW-137`）；`frontend/` 与 `mobile/www/` 7 文件失步（含 `index.html`、`app.css`、`daily_home.js`、`studio_view.js`，`KW-144`） | 未修复 / 部分修复 | 切语言后统一走 `t()` / `translateUiString()` 并在发版前强制跑 `mobile/build_apk.bat` 与 SHA-256 哈希核验。 |

---

## 11. 计划与实码差异及待办

### 11.1 计划与实码差异对照表（2026-12-13 核验）

| 差异项 | 原计划 / 跨文档口径 | 2026-12-13 实码现状 | 处理结论 |
|---|---|---|---|
| **WebGL2 中心读字区对比度口径** | 原计划 15 与早期 `DESIGN.md` 对中心 `<= 4%` 与 `~3.2%` 叙述略显分散 | [mathematical_field.frag:196-200](../../frontend/shaders/mathematical_field.frag#L196-L200) 中心区经 `edgeWeight = 0.76` 衰减至深色 `3.19%`（`~3.2%` 基准）/ 浅色 `2.89%`，边缘基线 `3.8%` / `4.2%`，外围强调弧峰值封顶 `<= 6.2%` | 统一口径为**中心读字区对比度上限 `<= 4%`、基准 `~3.2%`**，外围强调峰值 `<= 6.2%` |
| **手机端 WebGL2 静态省电、时间步归一化与降级** | 原 15 号写手机端直接运行 `72ms` 流动且缺电池降级和 `dt` 指数归一化 | [shader_bg.js:248-252,304-315](../../frontend/js/shader_bg.js#L248-L252) 对手机 `motion >= 1` 走 `72ms` 帧率并写死帧比例 `lerp`，缺设置「允许流动背景（实验）」显式开关、缺帧耗时滑动窗口与低电量自动回落 | 确立移动端（`<=860px`）**默认静态低耗帧** + 手动实验开关、统一时间步增量归一化 `1 - exp(-k*dt)` 及低帧率/低电量自动降级（P1） |
| **知识网 Obsidian 物理、隐藏未规划与成就脉冲** | 早期文档曾提辐射布局或暗边迷雾且漏记 `_celebrations` 触发扩展 | [graph_view.js:61,155,660-682,2036](../../frontend/js/graph_view.js#L61) 已落地 Obsidian 弹性布局、`showUnlearned = false` 默认隐藏未规划节点 + 一键开关与 `_celebrations` 脉冲动画；第 `1300/1356` 行仍留径向暗角渐隐 | 明确保留 Obsidian 弹性物理、`showUnlearned = false` 与新笔记/新节点达成 `_celebrations` 脉冲，并在 §7（`L-15`）约束退场暗边迷雾与辐射布局，同步清理过重暗角 |
| **7 项统一一级导航与 `#mobileTabbar` 清理** | 曾有主导航 6 项 vs 功能球 7 项的摇摆争议 | [spiro_actions.js:32-105](../../frontend/js/spiro_actions.js#L32-L105) 已有 7 瓣（含 `nav_media` 网课），桌面侧栏将补全「网课」对齐为 **7 项** | 保留 `nav_media`，统一桌面与手机功能球为 7 项一级导航，彻底删去遗留 `#mobileTabbar`；同步核验 EN 下功能球零中文回写 |
| **缓动曲线定义分裂** | 原计划称统一 `EASE_SPRING = cubic-bezier(0.16, 1, 0.3, 1)` | [app.css:87-91](../../frontend/css/app.css#L87-L91) 定义 4 条曲线且 `--ease-spring: cubic-bezier(0.3, 1.12, 0.6, 1)`（带 ~2% 超调），而 [transitions.js:10](../../frontend/js/transitions.js#L10) 局部写 `cubic-bezier(0.16, 1, 0.3, 1)` | 已在本文如实记录；排入 P2 统一缓动令牌来源 |
| **三拍转场 ViewTransition 与回声环实况** | 原计划称第 2 拍协同 View Transitions API、第 3 拍回声圆环收敛 | [main.js:924](../../frontend/js/main.js#L924) 与 [chat_view.js:224](../../frontend/js/chat_view.js#L224) 均传 `useViewTransition: false` 走 WAAPI `clip-path`（总时长 `450ms / 585ms`），该分支未触发 `#kwReboundRing`；View Transitions 仅用于 `applyTheme` / `applySkin`（`550ms`），且手机切一级视图跳过转场 | 本文已如实对齐实码；保留 `vt.updateCallbackDone` 补全与兜底分支回声环评估进 P2 |
| **手机功能球尺寸与局部画布尺寸** | 早期多个子方案笼统称手机功能球 `52px`、画布 `320×320` | [spiro.css:62-63,366-368,406,527](../../frontend/css/spiro.css#L62-L63) 手机核心球 `.spiro-core-hit` 为 **`44×44px`**（仅 SVG `viewBox` 为 `52×52`），展开后的 7 枚圆钮为 **`52×52px`**；局部画布桌面 **`320×320px`**、手机 **`260×260px`**；且手机软键盘聚焦为 `opacity: 0` 完全隐身 | 全仓 `DESIGN.md` 与 `13/14/15` 已统一此精确口径 |
| **死代码、旧缓存键与 WASM 拷贝** | 原计划未提残留死代码，总架构称「WASM 零拷贝」 | [spiro_floating.js:740-820](../../frontend/js/spiro_floating.js#L740-L820) 残留零引用 `mountEmbeddedSpiroHero()`；[app.css:378-440](../../frontend/css/app.css#L378-L440) 残留旧 `.petal-wheel-*` 样式；[boot_guard.js:17](../../frontend/js/boot_guard.js#L17) 残留旧键 `kw_corner_dial_v3`；[spiro_floating.js:681-684](../../frontend/js/spiro_floating.js#L681-L684) 跨断点 `onViewportChange` 漏判 `isNativeDesktopApp()`；[graph_worker.js:14,90-96](../../frontend/js/graph_worker.js#L14) 缺 `?v=` 版本串且每步拷贝数组；[system.py:208,257-292](../../backend/app/api/system.py#L208) 注释过期且缺 `appearance` 白名单校验 | 全部拆分为明确 P0/P1/P2 待办项 |
| **双端静态资产漂移（`KW-144`）** | 要求桌面前端与 APK 静态资产一致 | 哈希比对显示核心动效引擎一致，但承载它们的 `index.html`、`css/app.css`、`js/daily_home.js`、`js/studio_view.js` 与 `mobile/www/` 存在漂移 | 排入 P0 待办，随发版同步重打 APK |

### 11.2 优先级待办清单

#### P0（高危稳定性与双端一致）

1. **排查并根治「切换黄金螺线刷新白屏」并补齐 5 纹理全链路 E2E（`KW-116`）**
   - 改动范围：核查 [main.js](../../frontend/js/main.js#L161-L174,L398-L416) 与 [studio_view.js](../../frontend/js/studio_view.js#L2192-L2207) 在切换 `golden_spiral` 后写入 `kw_local_prefs_v1`、后端落库与首屏挂载链路，为主壳启动补充错误边界与降级兜底。
   - 验收标准：Playwright 桌面 `1280×800` 与手机 `360×780` 依次切换全部 5 套 `canvas_motif` 并连续刷新各 3 次，零白屏（`body` 长度 `> 5000`）、零控制台错误。
2. **修复 360px 特定抽屉/Code Pad 态功能球可见性与跨断点桌面壳显隐判断（`KW-121`），删除 `#mobileTabbar` 并同步双端静态资产（`KW-144`）**
   - 改动范围：修正 [spiro_floating.js:681-684](../../frontend/js/spiro_floating.js#L681-L684) 跨断点恢复逻辑为 `nowMob || isNativeDesktopApp()`，核查 360px Code Pad/抽屉关闭后的显隐状态机，删除 `index.html` 遗留 `#mobileTabbar`，执行 `mobile/build_apk.bat` 同步 `frontend/` 至 `mobile/www/` 并完成实体机/模拟器 5 次冷热启动复验（`KW-141`）。
   - 验收标准：`frontend/` 与 `mobile/www/` 全文件 SHA-256 差异为 `0`；`#mobileTabbar` 节点数为 `0`；`360×780` 打开/关闭 Code Pad 与侧边抽屉后功能球 100% 可见、居中误差 `<= 1px`；Android 连续 `force-stop` 重启 5 次零崩溃。

#### P1（省电策略、时间步归一化、图谱交互与后端健壮性）

3. **落地手机端 WebGL2 默认静态省电策略、「允许流动背景（实验）」开关、时间步增量归一化及低帧率/低电量自动降级 `[规划中]`**
   - 改动范围：在 [shader_bg.js](../../frontend/js/shader_bg.js#L248-L332)、[studio_view.js](../../frontend/js/studio_view.js#L137-L163) 与 [graph_view.js](../../frontend/js/graph_view.js#L817-L970) 落地移动端默认 `effectiveMotion = 0` 静态单帧、设置「允许流动背景（实验）」开关（`appearance.mobile_flow_bg`）；将指针/弹簧/相机阻尼改写为 `1 - Math.exp(-k * dt)`（钳制 `dt <= 0.05s`）；在渲染循环内检测连续 8 帧 `> 33ms` 与 `navigator.getBattery()` 低电量（`!charging && level <= 0.20`），触发自动回落静态帧并在 `getDebugState()` 暴露 `autoDegraded` 与 `degradeReason`。
   - 验收标准：手机 `360×780` 默认加载 `loopRunning === false`；开启实验开关且模拟 6× CPU 节流或 15% 电量 5 秒内自动降级使 `loopRunning === false`；60Hz 与 120Hz 视口指针追随收敛半衰时间差 `< 10ms`。
4. **完善知识网 Obsidian 级物理、新笔记/新节点 `_celebrations` 触发及清理过重径向暗角**
   - 改动范围：在 [graph_view.js](../../frontend/js/graph_view.js#L659-L682,L1300-L1361) 确保新建笔记入库及概念首次达标/手动「标为学会」均触发 `_celebrations` 成就脉冲，保留 `showUnlearned = false` 与 `#gShowUnlearnedChk` 一键切换，弱化或移除第 1300/1356 行过重径向暗角防止暗边黑斑感，确认全图零辐射布局与暗边迷雾。
   - 验收标准：默认 `showUnlearned === false`；新建笔记或手标掌握时 `_celebrations` 正常播放 560ms 脉冲；画布边缘无暗边迷雾遮罩。
5. **为后端 `PUT /api/system/preferences` 补齐 `appearance` 白名单校验与注释对齐**
   - 改动范围：在 [system.py:208,257-292](../../backend/app/api/system.py#L208) 更新 `motion` 注释为 `0 关闭 | 1 轻柔 | 2 标准流动 | 3 跟随鼠标`，增加 `VALID_MOTIFS`、`VALID_GUIDE_STYLES` 与 `mobile_flow_bg` 校验并将 `motion` 按纹理上限钳制，新增对应 pytest 单测。
   - 验收标准：`pytest` 新增用例全绿，向 `/api/system/preferences` 提交非法 `canvas_motif` / `motion` / `guide_style` 均返回规范化后的安全值。
6. **对齐 7 项功能球导航标签并核验多语言零回写（`KW-137`）**
   - 改动范围：保持 [spiro_actions.js:32-105](../../frontend/js/spiro_actions.js#L32-L105) 全量 7 项导航（含 `nav_media` 网课）与桌面 7 导航对称；核查 [spiro_floating.js:416-430](../../frontend/js/spiro_floating.js#L416-L430) 在 EN 模式下（及轻量 JA 外壳下）零中文回写。
   - 验收标准：桌面侧栏、功能球与命令面板均为 7 项一级目的地；EN 模式下 `#spiroCoreHit` 的 `aria-label` 与所有 `.spiro-dial-item` 文本中文字符数为 `0`。

#### P2（代码洁净度、统一令牌与微性能深调）

7. **清理遗留死代码、旧样式与失效存储键**
   - 改动范围：移除零引用的 `mountEmbeddedSpiroHero()`（[spiro_floating.js:740-820](../../frontend/js/spiro_floating.js#L740-L820)）与废弃 `.petal-wheel-*` 样式（[app.css:378-440](../../frontend/css/app.css#L378-L440)）；将 [boot_guard.js:17](../../frontend/js/boot_guard.js#L17) 的 `kw_corner_dial_v3` 更新为 `kw_corner_dial_v9`（同时兼容清理历史旧键）。
   - 验收标准：静态引用扫描零悬空导入，触发安全模式「重置界面布局缓存」后 `kw_corner_dial_v9` 被正确清空。
8. **统一转场弹簧曲线、补全 `vt.updateCallbackDone` 捕获与 WAAPI 回声环对齐**
   - 改动范围：将 [transitions.js:10](../../frontend/js/transitions.js#L10) 与 [app.css:90](../../frontend/css/app.css#L90) 的弹簧曲线口径统一（从 CSS 变量读取或同步更新常量）；在 [transitions.js:208-214](../../frontend/js/transitions.js#L208-L214) 补全 `vt.updateCallbackDone?.catch(() => {})`，并评估在 `useViewTransition: false` 兜底路径同步播放轻量化 `#kwReboundRing`（确保总时长不超 `585ms`）。
   - 验收标准：全站仅保留一套可查证的缓动曲线定义，切页与缩放并发场景零未捕获异常。
9. **优化 `graph_worker.js` WASM 真零拷贝与静态版本串**
   - 改动范围：在 [graph_worker.js:14,90-96](../../frontend/js/graph_worker.js#L14) 为 `physics.wasm` 补齐与全站一致的 `?v=84` 版本串，改用直接绑定在 `wasmExports.memory.buffer` 上的 `Float64Array` 子视图消除每步 `memF64.set()` 与 `subarray()` 拷贝。
   - 验收标准：Network 面板确认 `physics.wasm?v=` 命中版本缓存；260 节点 150 步求解耗时较基线下降 `>= 15%` 且输出坐标与改造前误差 `< 1e-9`。
