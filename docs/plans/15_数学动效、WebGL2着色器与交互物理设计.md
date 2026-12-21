# 专项子方案 15：数学动效、WebGL2 着色器与交互物理设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 专篇定义全站 4 阶时长标尺与 4 档自适应动效分级、WebGL2 GLSL 300 es 数学几何背景场、深浅色与皮肤圆反演以及三拍几何化圆转场、纤细线稿旋轮线引擎与双端圆形功能球导航、空态星野底纹、今日主卡尺规浑天星盘与双域谐振仪、卡片 FLIP 模态过渡以及知识网 Web Worker 与 WASM 物理核 |
| **当前状态** | `[部分落地]`（八大数学动效与交互物理子引擎、`tokens.css` 单源令牌与 11 层 CSS `@layer` 及 `@layer a11y` 级联基座、全站零生效毛玻璃与零业务 `!important` 及黄金螺线刷新白屏修复、手机端 WebGL2 默认静态省电 `appearance.mobile_motion: None` 映射为 `0` 与手动开启隔离及提示音、两连崩安全模式与 `kw_corner_dial_v9` 清理，以及知识网三级真实拓扑 `graph_topology.js` 配合 `graph_worker.js` 四项实时力导向滑块、`anchorWeight`、生长时间轴回放、`showUnlearned = false` 与 `_celebrations` 成就脉冲均已合入主线并通过四层门禁；剩余仅保留真机 5 次冷热重启复验工单 26 与少量 P2 物理精调项，详见第 11 节） |
| **后端核心代码** | [config.py](../../backend/app/config.py)、[api/system.py](../../backend/app/api/system.py)、[preflight.py](../../scripts/preflight.py) |
| **前端核心代码** | [tokens.css](../../frontend/css/tokens.css)、[app.css](../../frontend/css/app.css)、[skins.css](../../frontend/css/skins.css)、[spiro.css](../../frontend/css/spiro.css)、[shader_bg.js](../../frontend/js/shader_bg.js)、[mathematical_field.frag](../../frontend/shaders/mathematical_field.frag)、[transitions.js](../../frontend/js/transitions.js)、[spiro_engine.js](../../frontend/js/spiro_engine.js)、[spiro_floating.js](../../frontend/js/spiro_floating.js)、[spiro_actions.js](../../frontend/js/spiro_actions.js)、[starfield_empty.js](../../frontend/js/starfield_empty.js)、[daily_home.js](../../frontend/js/daily_home.js)、[graph_topology.js](../../frontend/js/graph_topology.js)、[graph_worker.js](../../frontend/js/graph_worker.js)、[physics.wat](../../frontend/wasm/physics.wat)、[graph_view.js](../../frontend/js/graph_view.js)、[ui.js](../../frontend/js/ui.js)、[main.js](../../frontend/js/main.js)、[boot_guard.js](../../frontend/js/boot_guard.js)、[studio_view.js](../../frontend/js/studio_view.js)（规范依据见 [DESIGN.md](../../DESIGN.md)、[PRODUCT.md](../../PRODUCT.md)、[GLOSSARY.md](../../GLOSSARY.md) 与 [ADR 0008](../adr/0008-zero-build-css-layer-en-i18n-and-local-diagnostics.md)） |
| **最后核验日期** | 2026-12-14（全量对照主线源码与 `scripts/preflight.py` 核验：工单 13、17、18、19、22、25 与 27 已合入主线；后端 63 个测试文件共 510 项测试、33 项离线评测、179 项网页静态资产 SHA-256 零漂移、Layer 3E 零生效毛玻璃与零业务 `!important`、Layer 4 双视口 7 目的地冒烟全绿） |
| **关联子方案** | [00 编写规范](./00_计划书编写规范与统一模板.md)、[01 今日与对话](./01_今日与对话双向联动设计.md)、[03 知识网图谱](./03_知识网图谱与双证据真相源设计.md)、[13 前端视觉系统](./13_前端UI视觉设计系统与组件规范.md)、[14 按键与可供性](./14_按键体系、触感反馈与交互可供性设计.md)、[17 多客户端适配](./17_多客户端适配与多端口运行架构设计.md)、[19 参数总字典](./19_全站可调参数总字典与场景调优手册.md)、[21 问题汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

学习型软件中的动效必须服务于空间因果表达与视觉专注，而不能沦为抢夺注意力的装饰噱头或吞噬电池的 GPU 负担。如果背景纹理对比度过高，长篇数学推导就会显得杂乱刺眼；如果移动端在冷启动时盲目空转全屏着色器循环，中低端手机便会出现发热掉帧甚至渲染进程内存回收崩溃；如果力导向图谱直接在主线程运行平方级斥力计算，数百篇笔记展开瞬间就会卡死界面交互。基于上述工程约束，知络将尺规作图、共形圆反演、黄金对数螺线、傅里叶内摆线与经典力导向物理封装为低对比、可按端别与无障碍偏好精准分级的数学动效与交互物理体系，使纸墨界面在克制静谧与生动物理反馈之间取得平衡。

为了确保每一项视觉与物理指标均可量化复现，本模块确立以下 5 项核心验收指标：

1. **正文区低对比可读性（中心区上限 `<= 4%`、基准约 `3.2%`）**：WebGL2 数学几何背景场在视口中心读字区经 `edgeWeight = 0.76` 径向衰减后，中心读字区对比度硬上限统一不超过 `4%`（实码深色 `3.19%`、浅色 `2.89%`），外围强调弧峰值透明度封顶 `6.2%`（`maxAlpha = 0.062`），全屏 GPU 预乘合成零 GLSL 编译与链接错误。
2. **双端静态与动效分层及无障碍降级**：桌面端支持 4 档动效（关闭、轻柔、标准流动、跟随鼠标，默认 `motion = 2`）；移动端（宽度不超过 `860px`）冷启动默认执行静态低耗单帧（`appearance.mobile_motion: None` 映射为 `0`、`effectiveMotion = 0`、`loopRunning === false`，设置预览画布 `#mobBgLiveCanvas` 同步零动画帧静置），同时允许用户在设置中手动点选轻柔微动（`1`）或跟随触控（`3`）并独立持久化于 `mobile_motion`，绝不污染桌面默认 `motion = 2`；操作系统开启 `prefers-reduced-motion: reduce` 后，由 `@layer a11y` 统一收敛为不超过 `140ms` 的纯淡入或静帧。
3. **双端圆形功能球精密同心与 7 瓣对齐**：手机端中下方 `44×44px` 核心与展开 7 瓣导航钮（今日、对话、笔记、知识网、练习、网课、设置，与桌面侧栏 7 项一级目的地完全对称并永久删除 `#mobileTabbar`）居中误差不超过 `1px`、整段展开耗时不超过 `292ms`、退场耗时约 `270ms` 且不长于入场、圆心漂移为 `0px`，采用局部 GPU `translate3d` 画布（手机 `260×260px`、桌面 `320×320px`），输入框聚焦时透明隐身完整避让软键盘与发送区。
4. **独立动态视觉语义分离**：今日主卡右侧 72 刻度尺规浑天星盘（三层角速度 `+4.2°/s`、`-6.8°/s`、`+11.2°/s`）与跨学科双域谐振仪（28 采样点耦合驻波）仅响应操作系统级 `prefers-reduced-motion: reduce`；用户将背景纹理调至静置（`data-motion="0"`）时，两处核心仪盘仍维持连续帧递增（`data-astro-deg` 与 `data-ins-phase` 严格递增）。
5. **三级真实拓扑图谱物理、实时滑块与生长回放**：知识网 `graph_topology.js`、`graph_worker.js` 与 `graph_view.js` 构建 L1 学科总节点至 L2 分支标签与概念再至 L3 笔记叶节点与未创建双链的三级物理拓扑，支持四项实时力导向滑块（`center`、`repel`、`link`、`distance`）、分节点 `anchorWeight`、三级差异化边静止长度与刚度以及 `#graphTimelapseBar` 生长时间轴回放（260 节点以内走 `physics.wasm?v=84`，超过 180 节点纯 JS 走 `260px` 空间网格，早停 `maxStepSq < 0.12`，超时保护 `2600ms`）；默认保持 `showUnlearned = false` 并提供一键显隐开关；新笔记入库或节点达成掌握时播放 `_celebrations`（`900ms` 脉冲光环、`480ms` 连线逐条描边与 `1.24×` 节点微弹）；桌面 `100ms` 内连续速切 5 个一级视图后，活跃主视图数量恒为 `1`。

---

## 2. 子架构、核心函数与源码讲解

### 2.1 子架构总览与数据流向

知络的动效与物理体系涵盖全屏 WebGL2 着色器、视图切页转场、局部 Canvas 2D 旋轮线、空态星野、SVG 天文仪盘、UI 微物理以及后台 Worker 加 WebAssembly 图谱求解器八个子引擎。为了避免各子引擎各自轮询环境变量造成功耗失控或互相抢占 GPU 预算，系统把“偏好配置、纹理能力矩阵与运行环境探针”收敛到统一的顶层调度闸门中，再按资源互让与无障碍双轨原则向下分发控制信号。

具体而言，首先，[index.html](../../frontend/index.html) 率先加载单源 [tokens.css](../../frontend/css/tokens.css) 并同步恢复本地外观属性与安全模式标记；随后，[studio_view.js](../../frontend/js/studio_view.js#L64-L169)、[main.js](../../frontend/js/main.js#L475-L490) 与 [shader_bg.js](../../frontend/js/shader_bg.js#L6-L8,L247-L261) 共同遵守同一份纹理能力矩阵（`none` 上限 `0`、`polar` 上限 `2`、其余 `3`，移动端仅 `inversion_grid` 开放跟随触控），把桌面 `motion` 与手机独立 `mobile_motion` 归一化为唯一生效档位 `effectiveMotion`。其次，系统在资源调度上实现严格互让：当知识网 `#view-graph.active` 处于活跃态、开启专注模式 `data-focus="1"`、页面切入后台 `document.hidden` 或两连崩安全修复模式 `data-safe-mode="1"` 时，背景 WebGL2 循环立即停帧让出 GPU；而在语义隔离上，今日主卡星盘与双域谐振仪特意由 [daily_home.js](../../frontend/js/daily_home.js#L3726) `_isReducedMotionPreferred()` 独立判定，仅服从系统级减动效总闸，不被背景静置误杀。

#### 子系统整体架构图

```mermaid
flowchart LR
    subgraph GATE["全局动效配置与调度闸门"]
        PREF["偏好接口与双端独立配置<br/>config.py 与 kw_local_prefs_v1"]
        META["令牌与纹理能力矩阵<br/>tokens.css 与 BG_MOTIF_OPTIONS"]
        ENV["运行环境与安全模式探针<br/>data-motion、reduced-motion、focus、safe-mode"]
    end

    subgraph ENGINES["八大数学动效与交互物理子引擎"]
        GL["WebGL2 数学几何背景场<br/>shader_bg.js 与 mathematical_field.frag"]
        TR["圆反演与三拍化圆转场<br/>main.js 与 transitions.js"]
        SP["纤细旋轮线与七瓣功能球<br/>spiro_engine.js 与 spiro_floating.js"]
        ST["空态稀疏单色星野<br/>starfield_empty.js"]
        DA["今日星盘与双域谐振仪<br/>daily_home.js"]
        UI["微物理组件与 FLIP 弹窗<br/>ui.js"]
        GP["三级知识网物理与生长回放<br/>graph_worker.js、physics.wat 与 graph_view.js"]
    end

    PREF --> META
    META --> ENV
    ENV --> GL
    ENV --> TR
    ENV --> SP
    ENV --> ST
    ENV --> UI
    ENV --> GP
    ENV -.->|"仅系统级减少动态效果"| DA
    DA -.->|"广播今日进度事件"| SP
    GP -.->|"图谱活跃时暂停背景循环"| GL
```

#### 从设置调参到资源让渡与物理求解的完整时序图

```mermaid
sequenceDiagram
    participant U as "用户终端"
    participant ST as "设置控制器 studio_view.js"
    participant GL as "背景着色器 shader_bg.js"
    participant TR as "三拍转场 transitions.js"
    participant GV as "知识网视图 graph_view.js"
    participant WK as "物理核 graph_worker.js 与 WASM"

    U->>ST: 在外观面板选择纹理或动效档位
    ST->>GL: 归一化端别上限并调用 configure
    GL->>GL: 手机静态档仅绘单帧，动态档按节流间隔启动 rAF
    U->>TR: 点击导航切换至知识网视图
    TR->>TR: 递增 activeToken 抢占旧转场并执行三拍化圆或淡入
    TR->>GV: 提交激活知识网视图 DOM
    GV->>GL: #view-graph 激活促使背景循环自动休眠让出 GPU
    GV->>WK: 投递三级节点、anchorWeight 与四项 forces 滑块参数
    WK-->>GV: WASM 或空间网格早停收敛后回传位置数组
```

从两张图可以清晰看到，整套动效体系并不是各写各的定时器，而是围绕“低功耗让渡、单点能力裁剪、无障碍双轨解耦、重计算移出主线程”四项工程原则协同运转。

---

### 2.2 核心业务流程图

为了清楚表达三个最易出错的算法决策过程，下文分别给出 WebGL2 有效动效裁剪与自动休眠、三拍几何化圆转场竞态防残影、以及知识网三路斥力择优与早停收敛三张核心流程图。

#### 流程图 1：WebGL2 背景着色器有效动效裁剪与资源让渡

```mermaid
flowchart TD
    SYNC(["调用 shader._syncLoop"]) --> GUARD{"上下文丢失或标签页隐藏"}
    GUARD -->|"是"| STOP(["取消 rAF 保持静默"])
    GUARD -->|"否"| CLEAR_CHK{"处于专注模式、安全模式或纯色纹理"}
    CLEAR_CHK -->|"是"| CLEAR["透明清空画布缓冲并停帧"]
    CLEAR_CHK -->|"否"| GRAPH_CHK{"知识网视图处于活跃状态"}
    GRAPH_CHK -->|"是"| STOP
    GRAPH_CHK -->|"否"| EFF["计算 _effectiveMotion 有效档位"]
    EFF --> ZERO{"有效档位归零（含系统减动效或手机冷启默认）"}
    ZERO -->|"是"| ONCE["重置静态光标坐标并仅绘制单帧"]
    ZERO -->|"否"| LOOP["按端别节流间隔启动 rAF 渲染循环"]
    LOOP --> MOB_SLEEP{"手机跟随触控已松手且阻尼与唤醒期均已归零"}
    MOB_SLEEP -->|"是"| SLEEP["补绘最终定格帧并自动停帧省电"]
    MOB_SLEEP -->|"否"| LOOP
```

这一流程兼顾了视觉体验与续航底线：手机端冷启走 `ONCE` 单帧路径保证零空转；即使用户在手机上主动开启圆反演网格的跟随触控模式，手指离开并在约 `1.8` 秒阻尼回弹完毕后，循环也会自动停帧休眠，待下次触碰再由 `_wakeFollowLoop()` 瞬时唤醒。

#### 流程图 2：三拍几何化圆切页转场与 `activeToken` 竞态保护

```mermaid
flowchart TD
    CALL(["调用 runMorphTransition"]) --> PREEMPT["递增 activeToken 并跳过未完旧 ViewTransition"]
    PREEMPT --> RM{"处于减动效或 data-motion 归零"}
    RM -->|"是"| FADE["立即提交 onCommit 并播放 140ms 纯淡入"]
    RM -->|"否"| BEAT1["第 1 拍：六瓣玫瑰收拢化为正圆（70ms 或 95ms）"]
    BEAT1 --> CHECK{"当前 token 仍等于最新 activeToken"}
    CHECK -->|"否"| ABORT(["已被更新切页抢占立即中止"])
    CHECK -->|"是"| WAVE["同步触发细线波前外扩并设定清场定时器"]
    WAVE --> VT{"允许使用 ViewTransition 且浏览器支持"}
    VT -->|"是"| RUN_VT["启动圆形揭示并在 54% 时点触发第 3 拍弹性回缩"]
    VT -->|"否"| WAAPI["提交新视图并执行 WAAPI clipPath 圆形裁剪与弹性定格"]
    RUN_VT --> CLEAN["移除 view-switching 类并隐藏转场门户"]
    WAAPI --> CLEAN
```

快速连续点击多个导航按钮是前端切页转场最容易留下旧快照残影或隐藏门户不退场的场景。借助单调递增的 `activeToken` 竞态锁、同步跳过未完旧过渡以及统一兜底定时器 `cleanupTimer`，无论用户手速多快，永远只有最新一次切换能够落位生效。

#### 流程图 3：知识网三级拓扑力导向物理三路斥力择优与早停

```mermaid
flowchart TD
    MSG(["Worker 收到布局任务与四项 forces 滑块"]) --> PACK["钳制四项力系数、读取 anchorWeight 并过滤越界边打包 SoA 数组"]
    PACK --> BRANCH{"按节点规模 n 与 WASM 就绪态三路择优"}
    BRANCH -->|"n 不超过 260 且加载 physics.wasm"| WASM["写入线性内存调用 step_repulsion 精确加速"]
    BRANCH -->|"无 WASM 且 n 大于 180"| GRID["划分 260px 空间网格扫描 3x3 邻域近似线性斥力"]
    BRANCH -->|"其余小规模图谱"| JS_N2["纯 JS 精确成对斥力迭代"]
    WASM --> SPRING["按三级边表施加胡克弹簧引力"]
    GRID --> SPRING
    JS_N2 --> SPRING
    SPRING --> DAMP["叠加分节点重力并按 0.8 阻尼积分更新位置与最大位移平方"]
    DAMP --> EARLY{"已运行至少 35 步且最大单步位移平方小于 0.12"}
    EARLY -->|"是"| DONE(["提前收敛并回传 positions、wasm 与 stepsRun"])
    EARLY -->|"否"| NEXT{"达到自适应总步数上限"}
    NEXT -->|"否"| BRANCH
    NEXT -->|"是"| DONE
```

把小中图交给 WebAssembly、超大图无缝切换 260px 空间网格、再配合 35 步后的动能早停阈值，使知识网在几十个概念与数百篇笔记两种跨度下都能在主线程零卡顿的前提下快速稳定成图。

---

### 2.3 实现本模块编写的核心函数

#### 后端、着色器与 WASM 核心模块清单

| 所在文件 | 函数或模块名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [config.py](../../backend/app/config.py#L121,L127-L129) | `AppearancePrefs`（`motion`、`mobile_motion`、`canvas_motif`、`guide_style`） | 声明桌面与手机独立动效档位、几何纹理与引导图形的单源配置模式 | 接收偏好字典；输出经边界校验后的强类型模型 |
| [tokens.css](../../frontend/css/tokens.css#L144-L162,L227-L247) | 四阶动效时长、缓动曲线与减动效裁剪令牌 | 定义 `120 / 240 / 320 / 480ms` 四阶时长、四条三次贝塞尔曲线、`30ms` 错峰及 `data-motion="0/1"` 降级 | 响应 `html[data-motion]` 与系统媒体查询；输出全站统一时长与曲线变量 |
| [mathematical_field.frag](../../frontend/shaders/mathematical_field.frag#L1-L206) | GLSL 300 es 五套数学几何片元着色器 | 实现 `inversion_grid`、`golden_spiral`、`lissajous`、`polar` 与 `none` 五种底纹，以解析导数抗锯齿、中心 `0.76` 衰减与预乘 Alpha 输出 | 接收 9 个 uniform（分辨率、焦点、时间、纹理、极性、墨色、强调色、跟随与脉冲）；输出预乘 `fragColor` |
| [physics.wat](../../frontend/wasm/physics.wat#L7-L55) | `step_repulsion(n, rep)` | 2 页线性内存 WebAssembly N 体斥力核心，双精度批量更新所有节点对的速度矢量 | 输入节点数 `n` 与斥力系数 `rep`；原地改写线性内存中 `vx` 与 `vy` 区域 |

#### 前端动效与交互物理核心函数清单

| 所在文件 | 函数或模块名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [shader_bg.js](../../frontend/js/shader_bg.js#L16-L385) | `MathematicalShaderCanvas`（`init`、`_effectiveMotion`、`_syncLoop`、`getDebugState`） | 管理低功耗 WebGL2 上下文、丢失恢复、端别与安全模式有效档位裁剪、节流循环、手机松手自动休眠及状态探针 | 接收 `<canvas>` 与 `{ motif, motion }` 配置；控制 GPU 绘制与循环生命周期 |
| [transitions.js](../../frontend/js/transitions.js#L76-L238) | `runMorphTransition()` 与 `prefersReducedMotion()` | 驱动三拍几何化圆切页、竞态令牌抢占、View Transition 与 WAAPI 圆形裁剪兜底及减动效 `140ms` 淡入 | 接收点击原点、出入视图节点、`useViewTransition` 与 `onCommit`；异步完成过渡并清场 |
| [spiro_engine.js](../../frontend/js/spiro_engine.js#L49-L161) 与 [spiro_floating.js](../../frontend/js/spiro_floating.js) | `SpiroOrganismEngine` 与 `FloatingSpiroWidget` | 维护五态内摆线状态机、局部 GPU 画布脏矩形绘制、6 套引导图形、双端 7 瓣圆盘、进度环与软键盘隐身 | 响应指针、视口、快捷键与 `kw:plan-progress`；更新局部画布与路由 |
| [starfield_empty.js](../../frontend/js/starfield_empty.js#L19-L115) | `mountEmptyStarfield()` | 在空态欢迎卡挂载确定性线性同余稀疏单色星野（桌面 28 颗配偶发流星、手机 14 颗静态）并自动随主题重绘销毁 | 接收宿主容器节点；挂载 `.kw-empty-stars` 画布并在脱离文档时停帧 |
| [daily_home.js](../../frontend/js/daily_home.js#L2568-L2652,L3726-L3844) | 72 刻度尺规浑天星盘循环与 `_startInsightResonanceLoop()` | 独立响应系统级减动效，驱动三层天文旋转、点击 `+125°/s` 指数阻尼拨动与 28 采样点耦合双域驻波 | 绑定星盘与谐振仪容器；每帧更新 SVG 属性及测试探针 `data-astro-deg`、`data-ins-phase` |
| [graph_worker.js](../../frontend/js/graph_worker.js#L11-L245) 与 [graph_view.js](../../frontend/js/graph_view.js) | Worker 物理求解器、`computeForceLayout()`、`_stepLivePhysics()` 与 `_startTimelapse()` | 后台执行四滑块可调三级力导向物理、主线程胡克弹簧拖拽、知识生长时间轴回放与 `900ms` `_celebrations` 成就脉冲 | 接收三维拓扑与物理参数；输出节点坐标并驱动画布交互与回放 |

---

### 2.4 关键源码的分步逻辑推演（读完即可照写实现）

下文选取 WebGL2 调度与预乘合成、三拍几何化圆转场、知识网 Worker 加 WASM 物理核、以及今日星盘与双域谐振仪四段核心代码，按真实执行顺序拆步推演，每步紧跟仓库原样源码。

---

#### 着色器与调度推演 1：WebGL2 有效动效归一化、手机自动休眠与预乘低对比合成

对应源码：[frontend/js/shader_bg.js](../../frontend/js/shader_bg.js#L247-L347) 与 [frontend/shaders/mathematical_field.frag](../../frontend/shaders/mathematical_field.frag#L196-L206)。

**输入与输出契约**：`_effectiveMotion()` 综合安全模式、纹理上限、系统无障碍偏好与端别能力，返回 `0` 至 `3` 的最终有效档位；`_syncLoop()` 据此决定清屏、单帧绘制或节流循环及手机自动休眠；片元着色器末尾对中心读字区实施衰减并以预乘 Alpha 输出。

**第 1 步：五道闸门归一化有效动效档位 `_effectiveMotion()`**。计算实际档位前必须按优先级层层拦截：安全修复模式（`if (this._isSafeMode())`）、纯色静谧纹理（`MOTIF_MAP[this.motif] === -1`）以及操作系统减动效偏好（`prefers-reduced-motion: reduce`）三者具有最高否决权，命中任一即直接返回 `0`。通过总闸后，再按纹理能力表 `MOTIF_MAX_MOTION`（如 `polar` 封顶 `2`）钳制输入值 `raw`；若当前处于移动视口（`innerWidth <= 860`），仅当 `raw >= 3` 且当前纹理在 `MOTIF_MOBILE_FOLLOW` 白名单（即圆反演网格）才放行 `3`，否则压缩为静止 `0` 或轻柔 `1`，杜绝手机端对不支持纹理开启重交互循环。

```js
 _effectiveMotion() {
  if (this._isSafeMode()) return 0;
  if (MOTIF_MAP[this.motif] === -1) return 0;
  if (this._rmMq?.matches || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) {
   return 0;
  }
  const motifCap = MOTIF_MAX_MOTION[this.motif] ?? 3;
  const raw = Math.max(0, Math.min(motifCap, Number(this.motion) || 0));
  if (innerWidth <= 860) {
   // 手机端：仅「圆反演网格」支持跟随触控 (3)，其余纹理保持静止 (0) / 轻柔 (1)
   if (raw >= 3 && MOTIF_MOBILE_FOLLOW[this.motif]) return 3;
   return raw >= 1 ? Math.min(1, motifCap) : 0;
  }
  return raw;
 }
```

**第 2 步：资源互让、分端节流循环与手机松手自动休眠**。进入 `_syncLoop()` 后先取消旧循环 `cancelAnimationFrame(this.raf)` 防止多循环叠加。接着检查四类让渡条件：无上下文、丢失上下文或标签页隐藏时直接退出；专注模式、安全模式或纯色纹理时透明清屏并退出；知识网视图 `#view-graph.active` 激活时立即停帧让出 GPU。当 `effMotion > 0` 启动 `tick` 循环时，不仅在每帧内复查暂停条件与节流间隔 `minInterval`（手机轻柔 `72ms`、活跃跟随 `28ms`；桌面标准 `33ms`、活跃跟随 `22ms`），还为手机端跟随触控写入了一条关键省电终止条件：松手后一旦 `followStrength < 0.008`、`pulse < 0.01` 且超过 `1800ms` 唤醒窗口，立刻归零补绘一帧静帧并退出 `rAF`，直到下次手指触碰再唤醒；而当 `effMotion === 0` 时则走 `else` 分支仅执行一次 `renderOnce()`。

```js
 _syncLoop() {
  cancelAnimationFrame(this.raf);
  this.raf = 0;
  if (!this.gl || this.contextLost || document.hidden) return;
  const focus = this._isFocusMode();
  const safe = this._isSafeMode();
  if (this.canvas) this.canvas.style.opacity = focus || safe ? '0' : '1';
  if (focus || safe || MOTIF_MAP[this.motif] === -1) {
   this.gl.clearColor(0, 0, 0, 0);
   this.gl.clear(this.gl.COLOR_BUFFER_BIT);
   return;
  }
  const isMob = innerWidth <= 860;
  const graphActive = document.getElementById('view-graph')?.classList.contains('active');
  if (graphActive) {
   return;
  }
  const effMotion = this._effectiveMotion();
  const shouldAnimate = effMotion > 0;
  if (shouldAnimate) {
   const timeScale = isMob ? (effMotion >= 3 ? 0.65 : 0.38) : effMotion >= 3 ? 1.35 : effMotion === 2 ? 1.05 : 0.48;
   let lastDrawAt = 0;
   const tick = (now) => {
    const effNow = this._effectiveMotion();
    if (effNow <= 0 || document.hidden || this._isFocusMode()) {
     this.raf = 0;
     this.renderOnce();
     return;
    }
    const dist = Math.hypot(this.targetPointer[0] - this.pointer[0], this.targetPointer[1] - this.pointer[1]);
    const activeFollow = effNow >= 3 && (this.pointerInside || dist > 0.8 || this.followStrength > 0.015 || now < (this._followWakeUntil || 0));
    const minInterval = isMob ? (effNow >= 3 ? (activeFollow ? 28 : 72) : 72) : effNow >= 3 ? (activeFollow ? 22 : 40) : effNow === 1 ? 45 : 33;
    if (now - lastDrawAt >= minInterval) {
     lastDrawAt = now;
     if (effNow >= 3) {
      const lerp = isMob ? 0.22 : 0.15;
      this.pointer[0] += (this.targetPointer[0] - this.pointer[0]) * lerp;
      this.pointer[1] += (this.targetPointer[1] - this.pointer[1]) * lerp;
      const targetFollow = this.pointerInside ? 1.0 : 0.0;
      const ease = isMob ? (this.pointerInside ? 0.24 : 0.10) : 0.12;
      this.followStrength += (targetFollow - this.followStrength) * ease;
      this.pulse *= 0.90;
      if (isMob && !this.pointerInside && this.followStrength < 0.008 && this.pulse < 0.01 && now >= (this._followWakeUntil || 0)) {
       this.followStrength = 0;
       this.pulse = 0;
       this._draw((now - this.t0) * 0.001 * timeScale);
       this.raf = 0;
       return;
      }
     } else {
      const sec = (now - this.t0) * 0.001 * timeScale;
      this.pointer[0] = innerWidth * (0.58 + 0.11 * Math.sin(sec * 0.42));
      this.pointer[1] = innerHeight * (0.48 + 0.10 * Math.cos(sec * 0.34));
      this.followStrength += ((effNow > 0 ? 0.28 : 0.0) - this.followStrength) * 0.1;
      this.pulse *= 0.88;
     }
     this._draw((now - this.t0) * 0.001 * timeScale);
    }
    this.raf = requestAnimationFrame(tick);
   };
   this.raf = requestAnimationFrame(tick);
  } else {
   this.pointer = [innerWidth * 0.62, innerHeight * 0.48];
   this.renderOnce();
  }
 }
```

**第 3 步：GLSL 中心读字区径向衰减与预乘 Alpha 防黑边输出**。在片元着色器合成出口，先把像素坐标归一化到以屏幕中心为原点的 `norm`，利用 `smoothstep(0.18, 0.62, length(norm))` 把中心区域乘上 `0.76` 衰减因子，使浅色基准中心透明度精确落于 `0.038 * 0.76 = 2.89%`、深色落于 `0.042 * 0.76 = 3.19%`（稳居 `4%` 红线以下），外围强调线峰值钳制在 `0.062`。最后刻意以预乘格式 `vec4(col * a, a)` 输出，与上下文配置 `premultipliedAlpha: true` 严格匹配，彻底根治 Windows DirectComposition 合成器的暗边与闪烁杂色。

```glsl
    // 严格克制对比度：有文字的中心区域柔和通透，外围留出细腻几何层次；光标近域强调色略提清晰度
    vec2 norm = (uv / max(u_res, vec2(1.0))) - vec2(0.5);
    float edgeWeight = mix(0.76, 1.0, smoothstep(0.18, 0.62, length(norm)));
    float baseOpacity = (u_dark == 1 ? 0.042 : 0.038) * edgeWeight;
    float accentOpacity = (u_dark == 1 ? 0.052 : 0.046) * edgeWeight;
    vec3 col = mix(u_ink, u_accent, clamp(accentAlpha * 1.8, 0.0, 1.0));
    float maxAlpha = mix(0.048, 0.062, clamp(accentAlpha, 0.0, 1.0));
    float a = clamp(lineAlpha * baseOpacity + accentAlpha * accentOpacity, 0.0, maxAlpha);
    // 预乘 Alpha 输出，彻底消除 Windows WebGL2 DirectComposition 黑边/闪烁杂色
    fragColor = vec4(col * a, a);
}
```

---

#### 前端源码推演 2：三拍几何化圆切页转场与 `activeToken` 竞态防残影

对应源码：[frontend/js/transitions.js](../../frontend/js/transitions.js#L76-L238)。

**输入与输出契约**：`runMorphTransition()` 接收点击坐标 `(originX, originY)`、出入视图元素、`useViewTransition` 开关与提交回调 `onCommit`；在减动效态走 `140ms` 纯淡入，在正常态完成第 1 拍化圆、第 2 拍圆形扩张与第 3 拍弹性回缩，并在任意并发连点下确保最新一次切换独占 DOM。

**第 1 步：自增竞态令牌、清理旧转场与减动效极速捷径**。入口立即递增模块级计数器 `activeToken` 存入局部常量 `token`，取消未到期的 `cleanupTimer` 并尝试跳过仍在进行的 `activeVT`，顺手剥离残留的 `view-switching` 类。随后检查 `prefersReducedMotion()`：若用户将动效设为 `0` 或开启系统减动效，立即执行 `await onCommit?.()` 并仅对新视图播放 `140ms` 纯透明度淡入后直接返回，绝不挂载旋转花瓣与裁剪遮罩。

```js
export async function runMorphTransition({
 originX,
 originY,
 outgoingEl = null,
 incomingEl = null,
 useViewTransition = true,
 onCommit,
}) {
 const token = ++activeToken;
 clearTimeout(cleanupTimer);
 if (activeVT) {
  try { activeVT.skipTransition(); } catch {}
  activeVT = null;
 }
 const root = document.documentElement;
 root.classList.remove('view-switching');

 const vw = window.innerWidth || 390;
 const vh = window.innerHeight || 844;
 const ox = Number.isFinite(originX) ? originX : vw / 2;
 const oy = Number.isFinite(originY) ? originY : vh / 2;

 if (prefersReducedMotion()) {
  await onCommit?.();
  if (incomingEl) {
   incomingEl.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 140, easing: 'ease-out' });
  }
  return;
 }
```

**第 2 步：第 1 拍六瓣玫瑰收拢化圆与异步等待后的令牌复检**。函数按轻柔档与标准档选定三拍时长（`70/300/220ms` 或 `95/410/300ms`），并用 `Math.hypot` 算出原点至最远视口角半径 `maxR`。挂载 `#kwMorphPortal` 后，在原点处用 WAAPI 同步驱动六瓣玫瑰轮廓缩放旋转淡出与 `r = 18` 正圆显形。等待 `morphToCircleMs` 结束后，第一行代码就是 `if (token !== activeToken) return;`：只要在这几十毫秒内用户又点了别的导航项，本次旧转场立即静默退出，不覆盖更新的界面切换。

```js
 const motion = Number(root.dataset.motion ?? 2);
 const morphToCircleMs = motion === 1 ? 70 : 95;
 const expandMs = motion === 1 ? 300 : 410;
 const reboundMs = motion === 1 ? 220 : 300;
 const maxR = Math.hypot(Math.max(ox, vw - ox), Math.max(oy, vh - oy)) + 24;

 const portal = ensureCirclePortal();
 const anchor = portal.querySelector('#kwCircleAnchor');
 const morphSvg = portal.querySelector('.kw-circle-morph-svg');
 const petalPath = portal.querySelector('.kw-morph-to-circle');
 const pureCircle = portal.querySelector('.kw-morph-target-circle');
 const waveRing = portal.querySelector('#kwWaveRing');
 const reboundRing = portal.querySelector('#kwReboundRing');

 anchor.style.left = `${Math.round(ox)}px`;
 anchor.style.top = `${Math.round(oy)}px`;
 portal.classList.remove('hidden');

 // 第 1 拍：几何图形收拢化为正圆（图形 → 圆）
 petalPath.setAttribute('d', SHAPE_ROSETTE_D);
 waveRing.style.opacity = '0';
 reboundRing.style.opacity = '0';
 morphSvg.style.opacity = '1';

 const morphAnim = morphSvg.animate(
  [
   { transform: 'scale(1.18) rotate(-22deg)', opacity: 0.85 },
   { transform: 'scale(0.86) rotate(0deg)', opacity: 1 },
  ],
  { duration: morphToCircleMs, easing: EASE_OUT, fill: 'forwards' }
 );
 petalPath.animate([{ opacity: 0.95 }, { opacity: 0 }], {
  duration: morphToCircleMs,
  easing: 'ease-out',
  fill: 'forwards',
 });
 pureCircle.animate(
  [
   { opacity: 0.15, transform: 'scale(1.22)' },
   { opacity: 1, transform: 'scale(1)' },
  ],
  { duration: morphToCircleMs, easing: EASE_OUT, fill: 'forwards' }
 );

 await new Promise((r) => setTimeout(r, morphToCircleMs));
 if (token !== activeToken) return;
 try { morphAnim.cancel(); } catch {}
 morphSvg.style.opacity = '0';
```

**第 3 步：第 2 拍细线波前外扩、双路径揭示与安全清场**。波前圆环 `#kwWaveRing` 启动外扩的同时，预埋带令牌守卫的 `finishCleanup()` 与保底定时器 `cleanupTimer`，确保极端中断后门户也不会长期滞留可见。若调用方显式允许且环境支持 View Transitions API，则写入 `--vt-*` 变量并在 `54%` 时点触发第 3 拍 `runElasticRebound`；而普通切页统一传入 `useViewTransition: false` 避开跨视图快照残影，直接进入下方 WAAPI 路径：先提交 `onCommit()` 更新 DOM，再在 `incomingEl` 上以 `clipPath: circle(18px) -> circle(maxR)` 协同 `scale(1.02) -> scale(0.996) -> scale(1)` 一次完成圆形揭示与微幅弹性定格。

```js
 const finishCleanup = () => {
  if (token !== activeToken) return;
  root.classList.remove('view-switching');
  portal.classList.add('hidden');
 };
 cleanupTimer = window.setTimeout(finishCleanup, expandMs + reboundMs + 140);

 // 第 2 拍：仅在显式启用时使用 ViewTransition，避免切页时旧视图快照残影重叠
 if (useViewTransition && document.startViewTransition) {
  try {
   root.style.setProperty('--vt-x', `${Math.round(ox)}px`);
   root.style.setProperty('--vt-y', `${Math.round(oy)}px`);
   root.style.setProperty('--vt-r', `${Math.ceil(maxR)}px`);
   root.style.setProperty('--vt-dur', `${expandMs}ms`);
   root.classList.add('view-switching');

   const vt = document.startViewTransition(() => {
    onCommit?.();
   });
   activeVT = vt;
   vt.ready
    ?.then(() => {
     setTimeout(runElasticRebound, Math.round(expandMs * 0.54));
    })
    .catch(() => {});
   await vt.finished.catch(() => {});
   if (activeVT === vt) activeVT = null;
   setTimeout(finishCleanup, Math.round(reboundMs * 0.55));
   return;
  } catch {
   root.classList.remove('view-switching');
  }
 }

 // 无 View Transitions API 时的同款圆形扩散 + 弹性伸缩兜底
 await onCommit?.();
 if (incomingEl) {
  await incomingEl
   .animate(
    [
     { clipPath: `circle(18px at ${Math.round(ox)}px ${Math.round(oy)}px)`, transform: 'scale(1.02)' },
     { clipPath: `circle(${Math.ceil(maxR)}px at ${Math.round(ox)}px ${Math.round(oy)}px)`, transform: 'scale(0.996)', offset: 0.78 },
     { clipPath: `circle(${Math.ceil(maxR)}px at ${Math.round(ox)}px ${Math.round(oy)}px)`, transform: 'scale(1)' },
    ],
    { duration: expandMs + 80, easing: EASE_OUT, fill: 'none' }
   )
   .finished.catch(() => {});
 }
 finishCleanup();
}
```

---

#### Worker 与 WASM 源码推演 3：知识网三级物理核、三路斥力择优与早停收敛

对应源码：[frontend/js/graph_worker.js](../../frontend/js/graph_worker.js#L34-L245) 与 [frontend/wasm/physics.wat](../../frontend/wasm/physics.wat#L7-L55)。

**输入与输出契约**：Worker 接收 `{ id, nodes, edges, centers, forces, steps }`；先过滤非法越界边并按三级拓扑赋予差异化边弹簧参数，随后在 WASM、260px 空间网格与纯 JS 三路斥力中择优迭代，结合分节点 `anchorWeight` 阻尼更新并在收敛时早停，最后回传 `{ id, positions, wasm, stepsRun }`。

**第 1 步：钳制四项实时物理滑块、分配 SoA 连续数组并拦截越界边**。空图直接返回空数组避免后续除零。四项来自工作台滑块的物理参数（`center`、`repel`、`link`、`distance`）统一经 `clampNum()` 钳制在安全区间，防止异常大值引起数值爆炸；迭代步数随节点数自动分档（80 点内 200 步、550 点以上收敛至 80 步）。打包边表时，关键防线 `if (e.si < 0 || e.ti < 0 || e.si >= n || e.ti >= n) continue;` 同时守住下界与上界（根治 `KW-134` 越界边导致 `NaN` 污染整图），并根据 `tag_note`、`part`、`subj_contains`、`unresolved_link`、`note_wikilink`、`idea` 与 `cross` 七类边分别设定基准静止长度与刚度再乘以用户滑块倍率。

```js
onmessage = async (ev) => {
  const { id, nodes, edges, centers, forces } = ev.data;
  const n = nodes.length;
  if (n === 0) {
    postMessage({ id, positions: [], wasm: false, stepsRun: 0 });
    return;
  }

  const fCfg = forces || {};
  const centerScale = clampNum(fCfg.center, 0.15, 3.0, 1.0);
  const repelScale = clampNum(fCfg.repel, 0.25, 3.0, 1.0);
  const linkScale = clampNum(fCfg.link, 0.2, 3.0, 1.0);
  const distScale = clampNum(fCfg.distance, 0.45, 2.2, 1.0);

  const defaultSteps = n <= 80 ? 200 : n <= 220 ? 150 : n <= 550 ? 110 : 80;
  const steps = Math.min(ev.data.steps || defaultSteps, defaultSteps);
  const hasWasm = n <= 260 ? await ensureWasm() : false;

  const x = new Float64Array(n);
  const y = new Float64Array(n);
  const vx = new Float64Array(n);
  const vy = new Float64Array(n);
  const cx = new Float64Array(n);
  const cy = new Float64Array(n);
  const gravMul = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    x[i] = nodes[i].x;
    y[i] = nodes[i].y;
    const c = centers[i];
    cx[i] = c ? c[0] : 0;
    cy[i] = c ? c[1] : 0;
    gravMul[i] = nodes[i].anchorWeight ? clampNum(nodes[i].anchorWeight, 0.4, 3.0, 1.0) : 1.0;
  }

  const m = edges.length;
  const eSrc = new Int32Array(m);
  const eDst = new Int32Array(m);
  const eRest = new Float64Array(m);
  const eStiff = new Float64Array(m);
  let validM = 0;
  for (let idx = 0; idx < m; idx++) {
    const e = edges[idx];
    if (e.si < 0 || e.ti < 0 || e.si >= n || e.ti >= n) continue;
    eSrc[validM] = e.si;
    eDst[validM] = e.ti;
    const t = e.type || '';
    let baseRest = 135;
    let baseStiff = 0.032;
    if (t === 'tag_note') {
      baseRest = 82;
      baseStiff = 0.056;
    } else if (t === 'part') {
      baseRest = 104;
      baseStiff = 0.05;
    } else if (t === 'subj_contains') {
      baseRest = 122;
      baseStiff = 0.046;
    } else if (t === 'unresolved_link') {
      baseRest = 94;
      baseStiff = 0.03;
    } else if (t === 'note_wikilink' || t === 'note_link') {
      baseRest = 116;
      baseStiff = 0.036;
    } else if (t === 'idea') {
      baseRest = 195;
      baseStiff = 0.015;
    } else if (t === 'cross') {
      baseRest = 248;
      baseStiff = 0.022;
    }
    eRest[validM] = baseRest * distScale;
    eStiff[validM] = baseStiff * linkScale;
    validM++;
  }
```

**第 2 步：WASM 线性内存精确斥力与空间网格近线性斥力切换**。当节点数不超过 `260` 且 [physics.wasm](../../frontend/wasm/physics.wat) 实例化成功时，将 `x`、`y`、`vx`、`vy` 依次布局在 2 页线性内存 `[0..n-1]`、`[n..2n-1]`、`[2n..3n-1]`、`[3n..4n-1]` 中，交由 WASM `step_repulsion(n, repK)` 内层双循环以软化距离平方 $d^2 = \Delta x^2 + \Delta y^2 + 4$ 同步更新反作用力对；当节点数超过 `260`（或无 WASM 且 `n > 180`）时，自动切入 `cellSize = 260` 的 `3×3` 邻域空间网格桶，跳过距离平方大于 `cutoff2` 的远距点对，把复杂度降至近线性。

```wat
(module
  (memory (export "memory") 2)
  (func (export "step_repulsion") (param $n i32) (param $rep f64)
    (local $i i32) (local $j i32)
    (local $xi f64) (local $yi f64) (local $dx f64) (local $dy f64)
    (local $d2 f64) (local $d f64) (local $f f64) (local $fx f64) (local $fy f64)
    (local $off_y i32) (local $off_vx i32) (local $off_vy i32)
    (local $pi i32) (local $pj i32)
    (local.set $off_y (i32.shl (local.get $n) (i32.const 3)))
    (local.set $off_vx (i32.mul (local.get $off_y) (i32.const 2)))
    (local.set $off_vy (i32.mul (local.get $off_y) (i32.const 3)))
    (local.set $i (i32.const 0))
    (block $break_i
      (loop $loop_i
        (br_if $break_i (i32.ge_s (local.get $i) (local.get $n)))
        (local.set $pi (i32.shl (local.get $i) (i32.const 3)))
        (local.set $xi (f64.load (local.get $pi)))
        (local.set $yi (f64.load (i32.add (local.get $off_y) (local.get $pi))))
        (local.set $j (i32.add (local.get $i) (i32.const 1)))
        (block $break_j
          (loop $loop_j
            (br_if $break_j (i32.ge_s (local.get $j) (local.get $n)))
            (local.set $pj (i32.shl (local.get $j) (i32.const 3)))
            (local.set $dx (f64.sub (local.get $xi) (f64.load (local.get $pj))))
            (local.set $dy (f64.sub (local.get $yi) (f64.load (i32.add (local.get $off_y) (local.get $pj)))))
            (local.set $d2 (f64.add (f64.add (f64.mul (local.get $dx) (local.get $dx)) (f64.mul (local.get $dy) (local.get $dy))) (f64.const 4.0)))
            (local.set $d (f64.sqrt (local.get $d2)))
            (local.set $f (f64.div (local.get $rep) (local.get $d2)))
            (local.set $fx (f64.mul (f64.div (local.get $dx) (local.get $d)) (local.get $f)))
            (local.set $fy (f64.mul (f64.div (local.get $dy) (local.get $d)) (local.get $f)))
            ;; vx[i] += fx; vy[i] += fy; vx[j] -= fx; vy[j] -= fy
            (f64.store (i32.add (local.get $off_vx) (local.get $pi))
              (f64.add (f64.load (i32.add (local.get $off_vx) (local.get $pi))) (local.get $fx)))
            (f64.store (i32.add (local.get $off_vy) (local.get $pi))
              (f64.add (f64.load (i32.add (local.get $off_vy) (local.get $pi))) (local.get $fy)))
            (f64.store (i32.add (local.get $off_vx) (local.get $pj))
              (f64.sub (f64.load (i32.add (local.get $off_vx) (local.get $pj))) (local.get $fx)))
            (f64.store (i32.add (local.get $off_vy) (local.get $pj))
              (f64.sub (f64.load (i32.add (local.get $off_vy) (local.get $pj))) (local.get $fy)))
            (local.set $j (i32.add (local.get $j) (i32.const 1)))
            (br $loop_j)
          )
        )
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $loop_i)
      )
    )
  )
)
```

**第 3 步：胡克弹簧边引力、分节点锚定阻尼积分与动能早停收敛**。完成斥力计算后，遍历全部 `validM` 条有效边按胡克定律向两端节点施加对称弹力（`d || 1.0` 防止重合节点除零）。随后结合 `gravMul[i]`（学科总节点 `1.85` 稳住重心、笔记叶 `0.65` 灵活外延）乘入 `0.8` 速度阻尼更新全部坐标，同时追踪本步最大位移平方 `maxStepSq`。跑满前 `35` 步后，只要最大位移平方低于 `0.12`（即最活跃节点单步移动已不足 `0.35px`），立即 `break` 提前收敛并返回结果。

```js
    for (let ei = 0; ei < validM; ei++) {
      const a = eSrc[ei];
      const b = eDst[ei];
      const dx = x[b] - x[a];
      const dy = y[b] - y[a];
      const d = Math.sqrt(dx * dx + dy * dy) || 1.0;
      const f = ((d - eRest[ei]) * eStiff[ei] * alpha) / d;
      const fx = dx * f;
      const fy = dy * f;
      vx[a] += fx;
      vy[a] += fy;
      vx[b] -= fx;
      vy[b] -= fy;
    }

    const gravBase = 0.025 * centerScale * alpha;
    let maxStepSq = 0;
    for (let i = 0; i < n; i++) {
      const g = gravBase * gravMul[i];
      const nvx = (vx[i] + (cx[i] - x[i]) * g) * 0.8;
      const nvy = (vy[i] + (cy[i] - y[i]) * g) * 0.8;
      vx[i] = nvx;
      vy[i] = nvy;
      x[i] += nvx;
      y[i] += nvy;
      const sq = nvx * nvx + nvy * nvy;
      if (sq > maxStepSq) maxStepSq = sq;
    }
    // 收敛早停：跑满前 35 步且最大单步位移 < 0.35px 时提前结束
    if (s >= 35 && maxStepSq < 0.12) {
      break;
    }
  }

  const positions = new Array(n);
  for (let i = 0; i < n; i++) {
    positions[i] = [x[i], y[i]];
  }
  postMessage({ id, positions, wasm: useWasm, stepsRun });
};
```

---

#### 前端源码推演 4：今日主卡 72 刻度星盘与双域谐振仪的无障碍隔离循环

对应源码：[frontend/js/daily_home.js](../../frontend/js/daily_home.js#L2586-L2641) 与 [frontend/js/daily_home.js](../../frontend/js/daily_home.js#L3726-L3844)。

**输入与输出契约**：两处核心 SVG 视觉仅在系统未开启减少动态效果时启动 `rAF` 帧循环，在用户切至其他视图或标签页隐藏时自动暂停更新，并在节点卸载时自销毁零泄漏，同时向 `dataset.astroDeg` 与 `dataset.insPhase` 输出可测相位探针。

**第 1 步：严格仅读取系统无障碍总闸 `_isReducedMotionPreferred()`**。早期曾把 `data-motion="0"` 混入判断，导致用户仅仅想关闭背景几何纹理时连带冻僵首页星盘。现在 `_isReducedMotionPreferred()` 严格只查询 `window.matchMedia('(prefers-reduced-motion: reduce)').matches`，与 `app.css` `@layer a11y` 中的豁免选择器配合，清晰区分无障碍减动效与应用内背景静置。

```js
 _isReducedMotionPreferred() {
  // 仅响应操作系统级「减少动态效果」无障碍偏好；用户将页面背景纹路设为静置（motion=0）时，
  // 仍保留今日推荐主卡星盘与跨学科双域谐振波两处独立动态视觉。
  return Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
 }
```

**第 2 步：星盘三层独立角速度、点击 `+125°/s` 指数阻尼拨动与视差更新**。指针移入主卡时把相对偏移映射为 `±4.8px` 椭圆轨视差目标；点击非星珠区域叠加 `+125°/s` 角速度脉冲并封顶 `260°/s`。每帧先将 `dt` 钳制在 `[0.001, 0.08]` 秒防切后台归来跳变，仅在标签页可见、处于今日主形态且系统未开减动效时更新：惯性速度按指数阻尼 `boostVel *= Math.pow(0.22, dt)` 衰减（低于 `0.15` 归零），三层圆环分别按 `+4.2`、`-6.8`、`+11.2°/s` 叠加比例脉冲旋转，最后写回 `astroStage.dataset.astroDeg`。

```js
   const onAstroClick = (e) => {
    if (e.target.closest('[data-path-concept]')) return;
    boostVel = Math.min(260, boostVel + 125);
   };
   heroCard.addEventListener('pointermove', onHeroMove, { passive: true });
   heroCard.addEventListener('pointerleave', onHeroLeave);
   astroStage.addEventListener('click', onAstroClick);

   if (!reduced) {
    const tickAstro = (now) => {
     if (!astroStage.isConnected) {
      this._astroRaf = 0;
      return;
     }
     const dt = Math.min(0.08, Math.max(0.001, (now - lastTs) * 0.001));
     lastTs = now;

     const chatViewActive = Boolean(document.getElementById('view-chat')?.classList.contains('active'));
     if (!document.hidden && chatViewActive && this.chat?.homeMode === 'daily' && !this._isReducedMotionPreferred()) {
      boostVel *= Math.pow(0.22, dt); // 平滑阻尼衰减
      if (Math.abs(boostVel) < 0.15) boostVel = 0;

      aDial = (aDial + (4.2 + boostVel * 0.35) * dt) % 360;
      aEclip = (aEclip - (6.8 + boostVel * 0.6) * dt) % 360;
      aAlid = (aAlid + (11.2 + boostVel) * dt) % 360;

      curPx += (targetPx - curPx) * Math.min(1, dt * 9);
      curPy += (targetPy - curPy) * Math.min(1, dt * 9);
      const starScale = 1 + 0.07 * Math.sin(now * 0.0016);

      dialG?.setAttribute('transform', `rotate(${aDial.toFixed(2)} 100 96)`);
      eclipG?.setAttribute('transform', `rotate(${aEclip.toFixed(2)} 100 96)`);
      alidG?.setAttribute('transform', `rotate(${aAlid.toFixed(2)} 100 96)`);
      orbG?.setAttribute('transform', `translate(${curPx.toFixed(2)} ${curPy.toFixed(2)})`);
      starG?.setAttribute('transform', `translate(100 96) scale(${starScale.toFixed(3)}) translate(-100 -96)`);
      astroStage.dataset.astroDeg = aDial.toFixed(2);
     }
     this._astroRaf = requestAnimationFrame(tickAstro);
    };
    this._astroRaf = requestAnimationFrame(tickAstro);
   }
```

**第 3 步：跨学科双域谐振仪 28 点包络耦合驻波与中点交汇脉冲**。`_startInsightResonanceLoop()` 在 `x ∈ [80, 260]` 区间以 28 个采样点实时构造正反相两条包络耦合驻波 $y(u) = c_y \pm A\sin(\pi u)\bigl(\sin(2\pi u)\cos\phi + 0.34\sin(\pi u)\sin(0.7\phi)\bigr)$；两枚流光粒子沿波轨相向巡航，当巡航进度 `travel` 经过中点 `0.5` 时算出交汇脉冲 `pulse`，驱动中心棱镜放大 `15%` 与脉冲环半径在 `12` 至 `22px` 间扩张，同时写回 `stageEl.dataset.insPhase` 并返回一个清理闭包，便于首页卡片与放大弹窗安全复用。

```js
  const evalWaveY = (u, ph, sign, amp) => {
   const envelope = Math.sin(Math.PI * u);
   const standing = Math.sin(2 * Math.PI * u) * Math.cos(ph) + 0.34 * Math.sin(Math.PI * u) * Math.sin(ph * 0.7);
   return cy + sign * amp * envelope * standing;
  };

  const buildPath = (ph, sign, amp) => {
   let d = `M ${x0} ${cy}`;
   for (let i = 1; i <= samples; i++) {
    const u = i / samples;
    const x = x0 + span * u;
    const y = evalWaveY(u, ph, sign, amp);
    d += ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
   }
   return d;
  };

  const tick = (now) => {
   if (!svg.isConnected) return;
   const dt = Math.min(0.08, Math.max(0.001, (now - last) * 0.001));
   last = now;

   if (!document.hidden && isActiveFn() && !this._isReducedMotionPreferred()) {
    const targetBoost = hovered ? 1 : 0;
    boost += (targetBoost - boost) * Math.min(1, dt * 6);
    const speedMul = 1 + boost * 0.65;

    phase += dt * 2.15 * speedMul;
    travel = (travel + dt * 0.34 * speedMul) % 1;
    rot = (rot + dt * 16 * speedMul) % 360;

    const amp = 19.5 + boost * 4.5;
    waveA?.setAttribute('d', buildPath(phase, 1, amp));
    waveB?.setAttribute('d', buildPath(phase + 0.55, -1, amp * 0.94));

    const meetDist = Math.abs(travel - 0.5);
    const pulse = Math.max(0, 1 - meetDist * 4.2);
    const prismRot = Math.sin(phase * 0.5) * (8 + boost * 6);
    const prismScale = 1 + pulse * 0.15;
    prism?.setAttribute('transform', `translate(170 52) rotate(${prismRot.toFixed(1)}) scale(${prismScale.toFixed(3)}) translate(-170 -52)`);
    if (pulseRing) {
     const rRing = 12.2 + (1 - meetDist * 2) * 9.5;
     pulseRing.setAttribute('r', Math.max(12, Math.min(22, rRing)).toFixed(1));
     pulseRing.setAttribute('opacity', (0.14 + pulse * 0.38).toFixed(2));
    }
    stageEl.dataset.insPhase = phase.toFixed(3);
   }
   rafId = requestAnimationFrame(tick);
  };
```

---

## 3. 功能规格与运行流程

### 3.1 全局四阶时长标尺、四档动效分级与无障碍调度闸门 `[已落地]`

为了让全站动效拥有统一的物理节奏并避免散落硬编码毫秒值，[tokens.css](../../frontend/css/tokens.css#L10,L144-L162,L227-L247) 在单一令牌层声明了全站 4 阶时长、4 条缓动曲线与错峰步长：`--dur-micro: 120ms`（微交互）、`--dur-comp: 240ms`（组件显隐）、`--dur-layout: 320ms`（布局与 FLIP 展开）、`--dur-story: 480ms`（叙事与连线描边），搭配 `--ease-micro`、`--ease-out`、`--ease-in-out`、`--ease-spring` 与 `--stagger: 30ms`。当切换至轻柔档（`data-motion="1"`）时自动消除回弹与错峰（`--ease-spring: var(--ease-out); --stagger: 0ms`）；当切至关闭档（`data-motion="0"`）或系统减动效时将组件、布局与叙事时长压缩至 `120ms`，并由位于最高层 `@layer a11y` 的 7 条备案规则统一收口（同时保留 Toast、功能球遮罩、资料小窗与顶部提示条的 `120ms` 纯透明度淡入淡出）。

在双端独立持久化上，桌面端调节 `#apMotionSeg` 写入 `appearance.motion`（默认 `2`），手机端调节 `#mobMotionSeg` 独立写入 `appearance.mobile_motion`（默认 `None`，冷启映射为 `0` 静态省电），由 `persistAppearancePatch()` 同步写本地并在 `240ms` 防抖与 `pagehide keepalive` 后提交 `PUT /api/system/preferences`。离线状态下直接落本地存储与同步队列，界面切换零报错。

**验收标准**：切换四档动效后，`--stagger` 在 `0` 与 `1` 档为 `0ms`、在 `2` 与 `3` 档为 `30ms`；开启系统 `prefers-reduced-motion: reduce` 后 `app.shader.getDebugState().effectiveMotion === 0` 且 `loopRunning === false`；刷新后桌面 `motion` 与手机 `mobile_motion` 各自独立保持。

---

### 3.2 WebGL2 GLSL 300 es 数学几何背景场与设置实时预览仪 `[部分落地]`

[shader_bg.js](../../frontend/js/shader_bg.js#L16-L98) 以低功耗参数（`alpha: true`、`antialias: false`、`premultipliedAlpha: true`、`powerPreference: 'low-power'`、`failIfMajorPerformanceCaveat: true`）在 `<canvas id="shaderBg">` 上创建 WebGL2 上下文，采用单覆盖大三角形 `[-1,-1, 3,-1, -1,3]` 零几何开销管线加载 [mathematical_field.frag](../../frontend/shaders/mathematical_field.frag)（`?v=84`），并完整监听 `webglcontextlost`、`webglcontextrestored`、`pagehide`、`visibilitychange` 及属性变更，同时在片元中修复 `atan(0, 0)` 奇异点根治黄金螺线刷新白屏（`KW-116`）。

#### 五套数学几何纹理算法与端别能力矩阵

| 纹理标识与名称 | 着色器编号 | 桌面最高档位 | 手机支持档位 | 核心数学建模与视觉特性 |
|---|---|---|---|---|
| `none`（纯色静谧） | `-1` | `0` | `0` | 清空缓冲 `clearColor(0,0,0,0)` 并停帧，设置页隐藏动效分段器并展示节能提示 |
| `inversion_grid`（圆反演网格，默认） | `0` | `3` | `0`、`1`、`3`（支持跟随触控） | 光标高斯半径 $\sigma = 0.21\min(W,H)$，叠加透镜畸变、切向剪切、冲量波纹与局部圆反演弯折，以 `fwidth` 抗锯齿绘 `64px` 网格，远处锚定原位 |
| `golden_spiral`（黄金螺线） | `1` | `3` | `0`、`1` | 极点固定黄金分割点 $(0.618W, 0.5H)$，常数 $b = \frac{2\ln\phi}{\pi}$，以解析梯度 `dFdx`、`dFdy` 消除 $\pm\pi$ 撕裂接缝，光标耦合旋转相位并点亮切向弧光 |
| `lissajous`（谐振波纹） | `2` | `3` | `0`、`1` | 双轴耦合驻波势场与光标高斯衰减行波（$\sigma = 0.32\min(W,H)$）叠加，经 `fwidth` 提取多层级等相线与干涉波脊 |
| `polar`（极坐标星环） | `3` | `2`（锁定对称） | `0`、`1` | `72px` 步长同心呼吸星环、12 条岁差主子午线、外环 24 条精细刻度与双轨反向巡航强调弧，绝不跟随光标扭曲 |

性能治理方面，画布 DPR 封顶为手机 `0.85`、桌面 `1.2`；设置页由 [studio_view.js](../../frontend/js/studio_view.js#L170-L435) 的 `mountBgLivePreviewCanvas()` 提供 2D 实时缩略预览（静态档零 rAF 仅绘单帧）。当前 `shader_bg.js` 指针与脉冲衰减仍采用固定帧步 `lerp`，帧率无关时间步归一化 $1 - e^{-k\,\Delta t}$ 与低帧率低电量自动降级已登记于第 11.2 节 P2 深化项。

**验收标准**：5 套纹理切换与刷新后控制台零 WebGL 编译错误且页面不白屏；中心读字区对比度不超过 `4%`；桌面黄金螺线跟随光标移动时极点恒定在 `(0.618W, 0.5H)` 零平移；手机冷启默认 `data-motion="0"`、`loopRunning === false` 且预览画布零帧递增；切入知识网、专注模式或安全模式时 `loopRunning === false`。

---

### 3.3 主题圆反演与三拍几何化圆切页转场引擎 `[部分落地]`

为了在主题切换与跨模块切换时建立清晰的空间因果感，系统将动画按场景精准分为两条路径：其一，桌面端交互式切换明暗主题或皮肤时，[main.js](../../frontend/js/main.js#L648-L715,L764-L825) 以点击点为圆心计算最远角半径并调用 `document.startViewTransition(commit)` 播放 `0.55s` 圆形揭示，对三个状态 Promise 统一 `.catch(() => {})` 容错，而在 Android 原生壳、冷启与减动效态直接同步提交避免闪屏；其二，桌面端主导航切页与今日对话互切调用 [transitions.js](../../frontend/js/transitions.js#L76-L238) `runMorphTransition()` 并统一传入 `useViewTransition: false`，通过第 1 拍六瓣玫瑰收圆（`70ms` 或 `95ms`）、第 2 拍细线波前外扩配合 WAAPI `clipPath` 圆形裁剪与弹性微缩定格完成零残影过渡，而移动端切一级视图则直接同步提交保证触屏首帧响应。

**验收标准**：桌面端 `100ms` 间隔连切 5 个一级视图，终态 `.view.active` 与 `.nav-btn.active` 数量恒为 `1`、零未捕获异常且 `#kwMorphPortal` 保持 `.hidden`；切换主题中途缩放窗口零 `InvalidStateError`。

---

### 3.4 纤细线稿旋轮线引擎与双端圆形功能球导航 `[部分落地]`

[spiro_engine.js](../../frontend/js/spiro_engine.js#L49-L161) 的 `SpiroOrganismEngine` 维护静息、展开中、已展开、收起中与切换变形五态状态机，通过 `evalHypoPoint()` 按最大公约数闭环圈数（封顶 14 圈）绘制 5 套密织内摆线预设，并支持 6 套用户引导图形（细线圆默认、星盘罗盘、晶格棱镜、双轨星环、密织旋轮与极简流体）。为了根治早期全屏画布导致的移动 WebView 纹理掉帧，[spiro.css](../../frontend/css/spiro.css) 与 [spiro_floating.js](../../frontend/js/spiro_floating.js) 采用局部硬件合成画布（桌面 `320×320px`、手机 `260×260px`），配合 `translate3d`、`contain: layout style paint`、DPR 封顶（手机 `1.4`、桌面 `1.65`）、脏矩形局部清理与静息帧率节流（手机 `54ms`、桌面 `36ms`，密织采样点手机减半至 `340`）。

三端默认形态与交互上，手机端中下方居中展示 `44×44px` 核心球（外环 `1.5px` 今日进度弧，监听 `kw:plan-progress`），点按后 7 枚对称导航瓣在 `<= 292ms` 内顺时针错峰展开（铺 72% 纯纸色零模糊遮罩），收起按逆序约 `270ms` 归巢，聚焦任意输入框自动隐身；桌面 WebView2 壳默认右下角停靠（`68×68px` 热区），普通浏览器默认收敛为右下角 `28×28px` 重开圆点并可由 `Alt+S` 随时唤出；双端拖拽坐标分别持久化于 `kw_corner_dial_v9` 并已纳入 `boot_guard.js` 安全清理清单；切换语种时由 `refreshLanguage()` 与 `_syncBallLabel()` 保持英文零中文残留。

**验收标准**：手机端 `#spiroCoreHit` 中心横坐标居中误差不超过 `1px`、展开收起圆心偏移 `0px`、`#mobileTabbar` 节点数为 `0`、入场不超过 `292ms`、退场不超过 `270ms`；桌面端 `Alt+S` 显隐与拖拽刷新后位置误差不超过 `2px`。

---

### 3.5 空状态与欢迎页稀疏单色星野底纹 `[已落地]`

为了只在尚无正文的空态欢迎卡片背后增添克制质感而不干扰任何正式阅读页，[starfield_empty.js](../../frontend/js/starfield_empty.js#L19-L115) 仅在今日空库欢迎态与对话空会话欢迎卡上调用 `mountEmptyStarfield()`。画布使用线性同余随机数（初始种子 `1337`）生成确定性单色微点（桌面 `28` 颗、手机 `14` 颗，半径 `0.85` 至 `1.50px`，基准透明度上限 `0.22`）；在手机端、标签页隐藏、`data-motion <= 1` 或系统减动效时仅绘单帧静点，仅桌面 `data-motion >= 2` 以 `33ms` 节流循环微呼吸并每 `6.2` 至 `10.0` 秒划过一道 `0.9px` 单色细流星（生命周期 `760ms`）。一旦用户发送首条消息进入正文阅读，欢迎卡片卸载，星野画布随宿主脱离 DOM 自动停帧销毁。

**验收标准**：桌面空欢迎页存在 1 个 `.kw-empty-stars` 画布，有消息会话正文区计数为 `0`；手机端或桌面切至轻柔档后零持续 rAF 回调。

---

### 3.6 今日主卡 72 刻度尺规浑天星盘、双域谐振仪与路径徽章交互 `[已落地]`

今日首页两处独立动态视觉由 [daily_home.js](../../frontend/js/daily_home.js) 承载：其一，72 刻度尺规浑天星盘（`viewBox="0 0 200 192"`，桌面 `148×142px`、手机 `102×98px`）含 5 个独立图层，外圈分度盘、偏心黄道环与窥衡行星珠分别按 `+4.2`、`-6.8`、`+11.2°/s` 慢速旋转，指针移动触发 `±4.8px` 椭圆轨视差，点击星盘非星珠区域叠加 `+125°/s` 脉冲并按 `0.22^dt` 指数阻尼平滑回稳；其二，跨学科双域谐振仪（`viewBox="0 0 340 108"`，彻底移除旧版硬编码假分数）实时绘制 28 采样点反相耦合驻波，双学科场环反向旋转，两枚流光粒子相向巡航并在中点交汇触发棱镜缩放与脉冲环扩张，悬停时波幅由 `19.5px` 增至 `24.0px`、速率升至 `1.65×`。两处视觉均仅响应系统级减动效，同时今日学习路径徽章将定位 `transform="translate(cx, cy)"` 与悬停缩放入内外双层 `<g>` 物理隔离，彻底根治悬停瞬移左上角缺陷（`KW-133`）。

**验收标准**：在 `data-motion="0"` 且系统未开减动效下，间隔 `400ms` 读取 `dataset.astroDeg` 与 `dataset.insPhase` 均严格递增；开启系统减动效后 `dataset.astroAnimated` 与 `dataset.insAnimated` 均为 `'0'`；悬停路径徽章中心坐标漂移小于 `1px`。

---

### 3.7 卡片原地 FLIP 模态过渡、焦点栈、流动分段滑块、按压微光与闪卡 3D 翻转 `[已落地]`

[ui.js](../../frontend/js/ui.js) 将全站微物理收口为四项低延迟 GPU 合成机制：第一，`openModal()` 采集来源卡片 `fromRect` 与挂载后 `.modal-box` 的 `toRect`，钳制缩放比在 `[0.45, 1.05]` 执行 `320ms` 原地 FLIP 展开与防重入 `220ms` 逆向收回，并与 `_overlayStack` 多栈焦点陷阱和 LIFO `Esc` 闭环协同；第二，`attachFluidSegSlider()` 注入纯 GPU `.kw-seg-glide` 游标并由 `ResizeObserver` 零动画对齐尺寸，配套 `openHsvColorPickerModal()` 提供 `>= 44×44px` 触控选色；第三，全局被动 `pointerdown` 零 DOM 增删写入 `--tap-x` 与 `--tap-y`，`playSoundCue()` 按需合成轻柔本地提示音；第四，记忆卡 `.flash-stage`（`perspective: 1100px`）通过 `rotateY(180deg)` 与中轴细光实现 `0.55s` 纸面 3D 镜像翻转，并在 `data-motion="0"` 或系统减动效下于 `@layer a11y` 缩至 `0.001ms` 直接切面零眩晕。

**验收标准**：多层嵌套弹窗 `Tab` 与 `Shift+Tab` 零逃逸且按 `Esc` 逐层归还焦点；`data-motion="0"` 下点击闪卡直接切面零 3D 旋转残留。

---

### 3.8 知识网三级拓扑、`graph_worker.js` 可调物理核、生长时间轴回放与成就脉冲 `[已落地]`

知识网经工单 27 升级为三级真实拓扑工作台（L1 学科总节点至 L2 分支标签与概念再至 L3 具体笔记叶节点与未创建双链，120 篇内自动全三级）。后台 [graph_worker.js](../../frontend/js/graph_worker.js) 实时消费工作台四项物理滑块（`center`、`repel`、`link`、`distance`，默认全 `1.0`）与分节点锚定权重（`subject_hub: 1.85`、`note_leaf` 与 `unresolved: 0.65`、其余 `1.0`），260 节点内调用 `physics.wasm?v=84`，超 180 节点纯 JS 走 `260px` 空间网格并设 `2600ms` 超时保护与签名防陈旧回写。

主线程 [graph_view.js](../../frontend/js/graph_view.js) 提供四项关键体验：第一，`this.showUnlearned = false` 默认隐藏未规划节点并由 `#gShowUnlearnedChk` 一键显隐；第二，`#graphTimelapseBar` 按时间戳、层级与名称排序执行知识生长回放（步长 `Math.max(90, Math.round(320 / speed))`，减动效态直达终态，关闭与切离自动清定时器）；第三，拖拽节点按 1 跳 `0.92`、2 跳 `0.44` 胡克弹簧牵连邻居，松手后 `simAlpha` 衰减至 `<= 0.006` 自动停帧，画布边缘采用同纸底色径向渐隐彻底杜绝暗边迷雾黑斑；第四，新笔记入库或概念达成掌握（含手动标为学会）时触发 `_celebrations`（`900ms` 单线脉冲光环、`480ms` 错峰 `55ms` 连线尺规描边与 `1.24×` 节点微弹，零粒子炸裂）。

**验收标准**：200 节点首次关联图 Worker 耗时小于 `250ms` 且命中 `wasm === true`；四滑块正确透传并支持一键重置 `1.0`；默认 `showUnlearned === false`；注入越界边后返回坐标零 `NaN`；成就脉冲 `900ms` 内自动清零，拖拽松手 2 秒内 `simAlpha` 归零停帧。

---

## 4. 用户使用路径

### 4.1 首次冷启动路径

首次打开应用时，首屏脚本于 `16ms` 内同步写入默认浅色书卷暖纸 `#F6F2E9`、琥珀 `#9A521E`、桌面 `motion = 2` 或手机 `mobile_motion = None`（冷启静态 `data-motion="0"`）与细线圆功能球样式，首帧呈现零闪屏。随后 Windows 桌面壳右下角浮现细线旋轮导览盘、普通浏览器收敛为 `28px` 轻巧圆点、手机端中下方正中浮现 `44px` 功能球。空库首次落地今日或对话欢迎页时，欢迎卡片浮现确定性单色稀疏星野，随后 `shader.init()` 异步编译着落低于 `4%` 中心对比度的圆反演网格；系统完成交互握手后 `boot_guard.js` 归零未就绪计数。

### 4.2 日常使用闭环路径

日常使用中，用户在设置外观手感页点选 5 套几何纹理瓦片与动效档位时，局部 2D 实时预览仪与全屏 WebGL2 背景同步联动；手机端自定义颜色弹出大触控 HSV 调色盘，全部偏好经 `240ms` 防抖与 `pagehide` 保底写回双端。返回今日页后，主卡 72 刻度星盘沉静慢转并支持点击拨动，勾选任务推进手机功能球外环 `1.5px` 进度弧，点击放大卡片触发 `320ms` FLIP 原地展开；切换至知识网时背景着色器自动让渡 GPU，三级拓扑经后台物理核求解落位，用户可实时拖动四项力滑块、播放生长时间轴回放、拖拽弹性节点或在达成掌握时观赏安静的绿色脉冲光环；切至练习即可体验纸面 3D 镜像翻卡。

### 4.3 异常、降级与空态恢复路径

当 Android 切后台导致 GPU 上下文被回收触发 `webglcontextlost` 时，`shader_bg.js` 立即取消动画帧防止闪退，回到前台触发 `webglcontextrestored` 后自动重建管线；若设备无 WebGL2 支持或硬件性能严重受限，页面静默退回纯净纸面且业务零受损。若连续两次启动未完成就绪握手或主动访问 `?safe=1`，`boot_guard.js` 激活两连崩安全修复模式，强制 `data-safe-mode="1"` 静置着色器、停用第三方插件并展示脱敏诊断包导出与恢复横幅，完整保护学习数据。当系统开启减少动态效果或进入专注模式时，全站动效按无障碍与静默规范无缝收敛。

---

## 5. 模块间通信契约

下表仅列出本模块与其他板块允许的接口、事件与数据方向，全部越界禁区见第 7 节对应 `L-xx` 条目。

| 交互方向 | 允许的接口、事件或共享载体 | 用途说明 | 关联约束 |
|---|---|---|---|
| **设置（专项 13 与 19）至动效内核（专项 15）** | `app.shader.configure({ motif, motion })`、`app.shader.syncTheme()`、`app.applyGuideStyle(id)`、`app.applyTheme()`、`app.applySkin()` | 实时同步纹理、动效档位、主题色、皮肤与功能球引导样式 | `L-01`、`L-05`、`L-08` |
| **前端动效层（专项 15）与后端系统接口** | `GET` 与 `PUT /api/system/preferences`（字段 `canvas_motif`、`motion`、`mobile_motion`、`guide_style`、`appearance_updated_at`、`sound_cue`） | 读取与持久化双端独立动效配置，配合 `kw_local_prefs_v1` 双写 | `L-08`、`L-13` |
| **今日（专项 01）至功能球（专项 15）** | `window` 自定义事件 `kw:plan-progress`（`{ done, total }`）与缓存 `window.__kwPlanProgress` | 同步今日计划完成度至手机功能球外环 `1.5px` 进度弧与无障碍标签 | `L-06`、`L-12` |
| **功能球（专项 15）至全局导航（专项 01 与 14）** | `app.switchView(view, param, origin)`、`app.chat.setHomeMode(mode, origin)` 与 `SpiroActionRegistry` | 以展开圆心为原点路由跳转并同步高亮 | `L-06`、`L-07` |
| **全局壳（`main.js`、`chat_view.js`）至转场（专项 15）** | `runMorphTransition({ originX, originY, outgoingEl, incomingEl, useViewTransition, onCommit })` 与 `getOriginFromEvent()` | 驱动三拍几何化圆切页并维护 `activeToken` 竞态锁 | `L-04`、`L-10` |
| **知识网（专项 03）与物理核（专项 15）** | `Worker.postMessage({ id, nodes, edges, centers, forces, steps })` 与 `onmessage({ id, positions, wasm, stepsRun })`、`#view-graph.active` 观测 | 后台求解三级可调力导向坐标，图谱活跃时令 WebGL2 自动让渡 GPU | `L-02`、`L-11` |
| **启动守卫（专项 20）至着色器（专项 15）** | `isSafeModeActive()` 与 `recordRuntimeEvent()` | 连崩安全模式下跳过 WebGL2 初始化并记录脱敏运行事件 | `L-02`、`L-13` |
| **宿主原生壳（专项 17）与动效层（专项 15）** | `isNativeMobileShell()`、`window.KnowWeaveNative` 与 `window.chrome.webview.postMessage` | 识别桌面壳默认开启功能球、Android 壳禁用 `startViewTransition` 并同步顶栏色 | `L-04`、`L-06`、`L-14` |

---

## 6. 可调参数清单

| 参数名 | 定义位置 | 默认值与范围 | 暴露层级 | 调整后的实际影响 |
|---|---|---|---|---|
| `appearance.canvas_motif` | [config.py](../../backend/app/config.py#L129)、[shader_bg.js](../../frontend/js/shader_bg.js#L6) | `inversion_grid`（可选 `none`、`inversion_grid`、`golden_spiral`、`lissajous`、`polar`） | L1 日常（设置外观） | 切换 WebGL2 背景数学几何纹理或完全关闭背景渲染 |
| `appearance.motion` | [config.py](../../backend/app/config.py#L127)、[studio_view.js](../../frontend/js/studio_view.js#L121) | 桌面默认 `2`；整数 `0` 至 `3`（受纹理 `maxMotion` 裁剪） | L1 日常（桌面设置外观） | 控制桌面端 4 档背景动效速率、缓动错峰与闪卡翻转 |
| `appearance.mobile_motion` | [config.py](../../backend/app/config.py#L128)、[shader_bg.js](../../frontend/js/shader_bg.js#L23,L255-L259)、[studio_view.js](../../frontend/js/studio_view.js#L125-L128) | `None`（手机冷启映射为 `0` 静态省电）；可选 `0`、`1`、`3`（仅圆反演网格支持 `3`） | L1 日常（手机设置 `#mobMotionSeg`） | 手机端默认零 rAF 静态低耗帧，手动开启后独立持久化，不影响桌面 `motion` |
| `appearance.guide_style` | [config.py](../../backend/app/config.py#L121)、[spiro_engine.js](../../frontend/js/spiro_engine.js#L10) | `circle`（可选 `circle`、`compass`、`prism`、`orbit`、`spiro`、`minimal`） | L1 日常（设置外观） | 切换功能球中心几何线稿与展开轨道图案 |
| `interaction.sound_cue` | [config.py](../../backend/app/config.py#L141)、[ui.js](../../frontend/js/ui.js#L292) | `False`（布尔开关） | L1 日常（设置折叠 4 项） | 启停零依赖 Web Audio 轻量交互提示音 |
| `kw_corner_dial_v9` | [spiro_floating.js](../../frontend/js/spiro_floating.js#L14)、[boot_guard.js](../../frontend/js/boot_guard.js#L18-L24) | `{ visible, desktopPos: null, mobilePos: null }`，比例坐标范围 `rx ∈ [0.04, 0.96]`、`ry ∈ [0.05, 0.96]` | L2 自动记忆 | 分别持久化桌面与手机端功能球显隐及相对停靠坐标 |
| `kw_guide_style_explicit_v2` | [main.js](../../frontend/js/main.js#L555) | 字符串（6 种 `GUIDE_STYLES` 之一） | L2 自动记忆 | 本地显式锁定用户选择的功能球样式，防止启动覆盖 |
| `graph.forces`（`center`、`repel`、`link`、`distance`） | [graph_view.js](../../frontend/js/graph_view.js#L42,L344-L359)、[graph_worker.js](../../frontend/js/graph_worker.js#L42-L46) | 默认全 `1.0`；界面滑块 `0.2` 至 `2.5`（距离 `0.5` 至 `2.0`），Worker 钳制 `0.15` 至 `3.0`（距离 `0.45` 至 `2.2`） | L1 日常（知识网工作台） | 实时重算知识网中心引力、斥力、连线刚度与边静止距离 |
| `--dur-micro`、`--dur-comp`、`--dur-layout`、`--dur-story` | [tokens.css](../../frontend/css/tokens.css#L144-L148,L231-L246) | `120ms`、`240ms`、`320ms`、`480ms`；减动效与 `data-motion="0"` 后三者降至 `120ms` | L3 视觉令牌 | 统一全站微交互、面板显隐、布局展开与叙事弧线时长 |
| `--ease-micro`、`--ease-out`、`--ease-in-out`、`--ease-spring` 与 `--stagger` | [tokens.css](../../frontend/css/tokens.css#L149-L154,L227-L246) | 四条三次贝塞尔曲线配 `30ms`（档位 `0` 与 `1` 及减动效 `--stagger` 归 `0ms`） | L3 视觉令牌 | 控制全站加减速曲线、微回弹与错峰节奏 |
| `MOTIF_MAX_MOTION` 与 `MOTIF_MOBILE_FOLLOW` | [shader_bg.js](../../frontend/js/shader_bg.js#L7-L8)、[studio_view.js](../../frontend/js/studio_view.js#L64-L120) | `polar: 2`、`none: 0`、其余 `3`；移动端仅 `inversion_grid: true` | L4 源码常量 | 单一纹理与端别能力矩阵，驱动设置 UI 裁剪与着色器上限 |
| 背景 DPR 与节流帧间隔 | [shader_bg.js](../../frontend/js/shader_bg.js#L185,L313) | DPR 手机 `0.85`、桌面 `1.2`；间隔桌面 `22` 至 `45ms`、手机 `28` 至 `72ms` | L4 源码常量 | 平衡高分屏锐度与中低端移动设备 GPU 功耗发热 |
| 背景中心衰减与峰值透明度 | [mathematical_field.frag](../../frontend/shaders/mathematical_field.frag#L196-L203) | 中心权重 `0.76`；中心浅色 `2.89%`、深色 `3.19%`（上限不超过 `4%`）；外围峰值不超过 `6.2%` | L4 着色器常量 | 控制中心读字区低对比通透度与边缘微光清晰度 |
| 时间步归一化与自动降级阈值（P2 规划中） | [shader_bg.js](../../frontend/js/shader_bg.js#L317-L337)、[graph_view.js](../../frontend/js/graph_view.js#L1376-L1378) | 目标 `1 - Math.exp(-k * dt)`（`dt <= 0.05s`）加连续 8 帧超过 `33ms` 或电量不高于 `20%` 未充电回落静态帧 | L4 源码演进项（P2） | 保证 60Hz 与 120Hz 阻尼一致并在低帧率或低电量下自动省电 |
| `showUnlearned`、`_celebrations` 与 `_timelapse` | [graph_view.js](../../frontend/js/graph_view.js#L119,L157,L1198,L4425) | `showUnlearned = false`；脉冲 `900ms` 加连线 `480ms` 加微弹 `1.24×`；回放步长 `max(90, round(320 / speed))` | L1 开关与 L4 常量 | 默认隐藏未规划节点；成就脉冲与生长回放按系统减动效降级 |
| 三拍转场分拍时长 | [transitions.js](../../frontend/js/transitions.js#L107-L109) | 轻柔档 `70 / 300 / 220ms`；标准与跟随档 `95 / 410 / 300ms`；减动效 `140ms` | L4 源码常量 | 调整化圆、扩散揭示与弹性回落三拍节奏 |
| 旋轮线采样密度、DPR 与自动变形周期 | [spiro_engine.js](../../frontend/js/spiro_engine.js) | 静息间隔手机 `54ms`、桌面 `36ms`；自动变形间隔 `7200ms`、时长 `2200ms`；DPR 手机 `1.4`、桌面 `1.65`；采样 `340 / 780 / 140` | L4 源码常量 | 控制密织内摆线平滑度与移动端 2D Canvas CPU 占比 |
| 空态星野点数、种子与流星间隔 | [starfield_empty.js](../../frontend/js/starfield_empty.js#L32-L105) | 桌面 `28` 颗、手机 `14` 颗；`seed = 1337`；流星间隔 `6.2` 至 `10.0s`、周期 `760ms`；DPR `1.5` 与 `2.0` | L4 源码常量 | 决定空态星点疏密、确定性排布与流星克制度 |
| 今日星盘角速度与拨动阻尼 | [daily_home.js](../../frontend/js/daily_home.js#L2568-L2650) | 分度盘 `+4.2`、黄道 `-6.8`、窥衡 `+11.2 °/s`；点击 `+125 °/s`（封顶 `260 °/s`）；阻尼 `0.22^dt`；视差 `±4.8px` | L4 源码常量 | 调节主卡浑天星盘静谧旋转与拨动惯性手感 |
| 知识网物理步数、`anchorWeight`、边表与早停阈值 | [graph_worker.js](../../frontend/js/graph_worker.js#L49-L235) | 步数 `200 / 150 / 110 / 80`；WASM 上限 `n <= 260`；`anchorWeight` `1.85 / 1.0 / 0.65`；网格 `260px`；`repK = 6800 * repelScale * alpha`；阻尼 `0.8`；早停 `s >= 35 && maxStepSq < 0.12` | L4 源码常量 | 平衡三级拓扑聚合清晰度、WASM 与空间网格切换点及布局求解延迟 |

---

## 7. 设计限制与工程红线

本节集中收纳本模块全部工程禁区（`L-01` 至 `L-15`）、反事实后果与核验方式。

- **`L-01` 视觉克制与无毛玻璃无粒子红线**：严禁在背景、卡片、弹窗、顶栏或高频变换节点上新增生效 `backdrop-filter: blur(...)`、业务 `!important`、未分层 CSS、霓虹发光阴影、商业弹跳曲线、3D 首屏英雄动画、彩色系统 Emoji 或图片底纹；`spiro` 线稿严禁添加深色实底填充。违反此项会损害纸墨阅读专注度并在 Android WebView 引发合成闪屏（`KW-111`、`KW-131`）。核验方式为 `scripts/preflight.py` Layer 3E 与 Layer 3F-1 强制门禁。
- **`L-02` 背景对比度上限、手机静态省电默认与资源让渡护栏**：WebGL2 背景中心读字区对比度严格不得超过 `4%`（外围峰值不超过 `6.2%`）；手机端首次冷启默认必须走静态低耗单帧（`mobile_motion: None` 映射为 `0`、`loopRunning === false`），禁止未经用户显式开启就在移动端空转 rAF；双端在标签页隐藏、专注模式、知识网活跃、纯色纹理、系统减动效与两连崩安全模式下必须暂停并清空缓冲。违反此项会导致移动端发热耗电与正文辨识下降（`KW-128`、`KW-141`）。核验方式为 `test_slice6_mobile_first_launch_static_motion_zero_and_explicit_opt_in` 与 `getDebugState()` 断言。
- **`L-03` 纹理与端别能力边界**：禁止在跟随模式下整体平移黄金螺线或极坐标星环的极点，所有跟随效果必须限定为固定极点配合近域空间扭曲或相位耦合；`none` 锁定 `0`、`polar` 封顶 `2`，手机端仅对 `inversion_grid` 开放跟随触控，禁止向触屏端误露跟随鼠标文案。违反此项会破坏构图稳定性并误导用户（`KW-128`、`KW-157`）。核验方式为核对 `BG_MOTIF_OPTIONS` 与 `MOTIF_MAX_MOTION`、`MOTIF_MOBILE_FOLLOW` 一致性。
- **`L-04` View Transitions API 适用边界与异常防护**：`document.startViewTransition()` 仅允许在非 Android 原生壳的明暗与皮肤切换中使用，普通视图切换必须传入 `useViewTransition: false` 走 WAAPI 圆形裁剪；所有调用点必须对 `ready`、`updateCallbackDone` 与 `finished` 捕获异常，严禁遗留未处理拒绝。违反此项会引发 Android 切肤瞬闪、旧页残影与缩放期 `InvalidStateError`（`KW-129`、`KW-156`）。核验方式为切页与缩放并发断言零报错。
- **`L-05` 无障碍偏好与背景静置严格解耦**：`prefers-reduced-motion: reduce` 属于系统级无障碍总闸，开启时全站（含星盘、谐振仪、转场、功能球、闪卡与按钮）同步降级；而应用内背景静置 `data-motion="0"` 不得冻结今日主卡星盘与双域谐振仪。违反此项会误杀核心首页动态仪盘（`KW-132`）。核验方式为 `data-motion="0"` 下双帧采样探针递增、系统减动效下归零。
- **`L-06` 应用内 7 瓣圆形功能球导航宪法与跨应用悬浮窗废止**：严禁重新引入跨应用系统悬浮窗或恢复已删除的 `#mobileTabbar` 与左滑抽屉重复 `#mainNav`；外圈 7 瓣与桌面 7 项导航完全对称，采用局部画布（桌面 `320×320px`、手机 `260×260px`），禁止回退全屏画布，手机端底部保留至少 `96px + safe-area` 净空。违反此项会重演权限风险、纹理掉帧与导航错位（`KW-121`、`KW-140`、`KW-142`）。核验方式为 Manifest 检查、Layer 3E 与 Layer 4 几何校验。
- **`L-07` 功能球同心与退场时长约束**：功能球展开与收起期间画布圆心与核心球心水平偏差不超过 `1px`，禁止使用简写 `transition: opacity` 覆写 `transform` 造成画布瞬移跳变；退场总时长必须不大于入场总时长（退场约 `270ms` 不大于入场 `292ms`）。违反此项会导致收起滞空分离（`KW-130`）。核验方式为受控时钟逐帧采样球心与画布中心坐标差。
- **`L-08` 动效与布局隔离**：切换纹理、动效档位或功能球样式不得改动栅格列宽、圆角或内容高度；仅允许动画合成属性（`transform`、`opacity`、`clip-path` 及 SVG 属性），禁止在高频动画帧中修改布局几何或同步读取 `getComputedStyle` 触发布局回流。违反此项会引发 60fps 掉帧（`KW-110`、`KW-129`）。核验方式为 Performance 面板零强制重排警告。
- **`L-09` 空态星野场域边界**：`mountEmptyStarfield()` 仅允许挂载在无正文内容的空态欢迎页，严禁铺设在有对话消息、笔记正文、题库解析或设置长列表的阅读视图下。违反此项会让背景微点与数学公式标点混淆。核验方式为有消息页 DOM 断言 `.kw-empty-stars` 数量为 `0`。
- **`L-10` 转场竞态与 SVG 悬停隔离**：视图异步切换必须经 `activeToken` 与 `_switchSeq` 最新胜出取消旧转场；SVG 元素严禁在同一节点混用定位属性 `transform="translate(...)"` 与 CSS `:hover { transform: scale(...) }`，必须用内外双层 `<g>` 物理隔离。违反此项会导致连切卡死残影或悬停瞬移左上角（`KW-015`、`KW-105`、`KW-133`）。核验方式为连切 5 视图与路径徽章悬停位移断言。
- **`L-11` 图谱物理主线程禁忌与越界边防线**：禁止在主线程同步执行 $O(N^2)$ 全图力导向迭代，全图求解必须交由 `graph_worker.js` 与 `physics.wasm`；Worker 必须在计算前拦截 `si < 0 || ti < 0 || si >= n || ti >= n` 越界边；WASM 2 页线性内存保守限定 `n <= 260`，禁止越界写入。违反此项会导致主线程假死与 `NaN` 污染画布（`KW-134`）。核验方式为 Worker 越界边与大图单测。
- **`L-12` 跨学科谐振仪数据诚实约束**：跨学科双域谐振仪禁止硬编码任何虚构匹配分数（如旧版写死的 `91%`），无真实跨学科关联时卡片须紧凑收起。违反此项会损害学习数据真实性（`KW-132`）。核验方式为静态扫描源码与渲染文本零硬编码假分数。
- **`L-13` 隐私安全与工作区隔离约束**：所有前端动效脚本、日志与诊断输出不得记录明文 API Key、Token、密码、局域网 IP 或 `127.0.0.1` 回环地址（统一经 `boot_guard.js:sanitizeDiagnosticText()` 脱敏）；工作区严格限定在仓库根目录内，不得干扰保留端口。核验方式为脱敏诊断包零密钥与内网 IP 校验。
- **`L-14` 双端资产一致性红线**：修改 `frontend/` 下任一着色器、动效脚本、WASM 或样式表后，必须执行 `node mobile/scripts/sync_web.mjs` 保持双端 179 项网页资产 SHA-256 零漂移。核验方式为 Layer 3B 校验差异为 `0`。
- **`L-15` 知识网三级拓扑边界与禁止暗边迷雾黑斑及辐射布局**：知识网永久收敛为脉络树、关联图与列表三态及三级真实拓扑，必须保留 `showUnlearned = false` 默认隐藏未规划节点加一键开关、四项物理滑块、生长时间轴回放与 `900ms` 单线成就脉冲；严禁恢复未学区域暗边迷雾黑斑或辐射同心圆布局，成就动效严禁使用粒子炸裂。违反此项会破坏纸墨清澈观感（`KW-031`）。核验方式为 `test_graph_three_tier_and_obsidian_parity.py` 与初始状态断言。

---

## 8. 测试方法与真实测试代码解析

### 8.1 测试体系与设计思路

数学动效与交互物理横跨 GLSL 着色器、WebGL2 状态机、Canvas 与 SVG 帧循环、后台 WASM 物理核以及多视口浏览器行为。因此，本模块结合了四层发版静态门禁（Layer 3B 双端哈希、Layer 3E 零毛玻璃与零业务 `!important`）、后端偏好与三级拓扑导出接口单测，以及无头 Chromium 实时状态探针（如 `window.KWApp.shader.getDebugState()`、预览画布 `dataset.previewFrames`、星盘 `dataset.astroDeg` 与多栈弹窗键盘仿真），从而在不依赖肉眼主观判断的情况下，用确定性数值指标守住低功耗与零白屏底线。

常用执行命令如下：

```powershell
# 1. 日常只读快检（Layer 3A-3I 静态契约 + Layer 1A 数据库 + Layer 2 33 项离线评测）
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only

# 2. 动效、手机静态省电、黄金螺线防白屏与三级知识网物理专项回归（隔离环境）
$env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_appearance_prefs_hsv_and_mobile_bg.py backend\tests\test_css_layer_and_tokens_expand.py backend\tests\test_css_zero_important_blur_and_a11y_contract.py backend\tests\test_graph_three_tier_and_obsidian_parity.py backend\tests\test_crash_safe_recovery_and_sanitized_bundle.py -v
```

#### 核心自动化测试与门禁文件对照表

| 测试文件或门禁层 | 关键用例或检查项 | 覆盖范围 |
|---|---|---|
| [test_appearance_prefs_hsv_and_mobile_bg.py](../../backend/tests/test_appearance_prefs_hsv_and_mobile_bg.py) | 6 条切片（含 `test_slice6_mobile_first_launch_static_motion_zero_and_explicit_opt_in`） | `AppearancePrefs` 与 `mobile_motion` 接口校验、手机冷启 `data-motion="0"`、`loopRunning === false`、预览画布零 rAF、手动开启持久化及与桌面 `motion = 2` 隔离 |
| [test_css_layer_and_tokens_expand.py](../../backend/tests/test_css_layer_and_tokens_expand.py) | 5 条切片 | `tokens.css` 11 层 `@layer` 顺序、四阶动效与层级刻度、6 组皮肤明暗对比度与零未分层规则 |
| [test_css_zero_important_blur_and_a11y_contract.py](../../backend/tests/test_css_zero_important_blur_and_a11y_contract.py) | 5 条切片（含 `test_slice3`、`test_slice4`、`test_slice5`） | 零生效毛玻璃与零业务 `!important`、黄金螺线刷新防白屏（`KW-116`）、FLIP 多栈弹窗焦点陷阱与 4 视口 7 目的地功能球导航零溢出 |
| [test_graph_three_tier_and_obsidian_parity.py](../../backend/tests/test_graph_three_tier_and_obsidian_parity.py) | 3 条切片 | 三级拓扑导出与私密目录硬隔离、`graph_topology.js` 智能三级阈值、组合查询、7 色矿物墨色组与局部跳数邻域 |
| [test_crash_safe_recovery_and_sanitized_bundle.py](../../backend/tests/test_crash_safe_recovery_and_sanitized_bundle.py) | 6 条切片 | 两连崩安全修复模式强制静置 WebGL2 着色器与脱敏故障包导出 |
| [test_plugins_and_e2e.py](../../backend/tests/test_plugins_and_e2e.py#L64-L73) | 外观纹理持久化与配置导入导出往返 | `PUT /api/system/preferences` 写入 `canvas_motif = "golden_spiral"` 无损往返 |
| [scripts/preflight.py](../../scripts/preflight.py)（Layer 3B、3E 与 4） | 双端哈希一致性、CSS 契约与双视口冒烟 | 179 项网页资产 SHA-256 零漂移、禁用 `#mobileTabbar`、双视口 7 目的地及英文零中文残留 |

#### 待补充自动化用例（P2 规划增强项）

| 计划用例名 | 输入条件 | 预期断言 |
|---|---|---|
| `test_appearance_motif_guide_enum_validation` | 向 `PUT /api/system/preferences` 提交非法 `canvas_motif` 或 `guide_style` | 后端收紧 `Literal` 白名单后拒绝非法值或安全归一并按纹理上限钳制 `motion` |
| `test_shader_dt_normalization_and_fps_battery_degrade` | 60Hz 与 120Hz 时钟测指针半衰期，并注入连续 8 帧超过 `33ms` 或 `15%` 未充电电量 | 跨刷新率收敛时间差小于 `10ms`；触发降级后 `autoDegraded === true` 且 `loopRunning === false` |
| `test_graph_worker_oob_edge_and_zero_copy_wasm` | 派发含越界边与自定义 `forces` 的 200 节点任务及 600 节点大图任务 | 坐标零 `NaN`、200 点命中 WASM、600 点启用空间网格小于 `500ms`、零拷贝优化误差小于 `1e-9` |
| `test_motion_zero_preserves_astrolabe_and_resonance` | 桌面设 `motion = 0`（不开启系统减动效）间隔 `450ms` 双采样探针 | 背景 `loopRunning === false`，星盘角度与谐振仪相位严格递增；开启系统减动效后两者归 `0` |
| `test_rapid_view_switch_race_and_resize` | 桌面 `1280×800` 以 `100ms` 间隔连切 5 个导航并中途缩放切主题 | 零报错、终态唯一 `.view.active` 与 `.nav-btn.active`、`#kwMorphPortal` 保持 `.hidden` |

---

### 8.2 真实测试代码的分步推演（读完即可照写测试）

下文选取两条仓库内真实回归测试，按前置隔离环境搭建、探针观测与端别隔离断言拆步解析，每步紧跟仓库原样测试代码。

#### 真实测试 1：手机冷启静态低耗默认、预览画布零空转与桌面端动效隔离

对应测试：[backend/tests/test_appearance_prefs_hsv_and_mobile_bg.py](../../backend/tests/test_appearance_prefs_hsv_and_mobile_bg.py#L922-L1058)。

**第 1 步：全新空白手机 `390×844` 上下文冷启动，断言静态低耗且零持续 rAF 循环**。测试先起隔离后端并创建全新的触摸手机上下文（无任何历史 `localStorage`），首屏载入完成后读取 `html[data-motion]` 与 `window.KWApp.shader.getDebugState()`，连续五道断言证明手机冷启必定处于静态省电态：`dataMotion === "0"`、`mobile === True`、`configuredMotion === 0`、`effectiveMotion === 0` 且核心节能指标 `loopRunning === False`。

```python
                # 1) Clean blank mobile first launch (390x844, fresh DB, empty localStorage)
                ctx_mob = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", has_touch=True)
                p_mob = ctx_mob.new_page()
                errs: list[str] = []
                p_mob.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                p_mob.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                p_mob.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                p_mob.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                p_mob.wait_for_selector("#shell", timeout=10000)
                p_mob.wait_for_timeout(500)
                _dismiss_onboarding(p_mob)

                init_mob = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert init_mob["dataMotion"] == "0", f"Mobile first launch not motion=0: {init_mob}"
                assert init_mob["shader"] is not None, init_mob
                assert init_mob["shader"]["mobile"] is True, init_mob
                assert init_mob["shader"]["configuredMotion"] == 0, init_mob
                assert init_mob["shader"]["effectiveMotion"] == 0, init_mob
                assert init_mob["shader"]["loopRunning"] is False, (
                    f"Mobile first launch unexpectedly started continuous rAF GPU loop: {init_mob}"
                )
```

**第 2 步：进入手机设置页双采样预览画布帧数，随后手动切至轻柔微动并验证独立持久化**。为了确保设置页里的 2D 缩略预览画布也没有在静止档偷偷空转，测试直达 `/?view=studio`，间隔 `320ms` 两次读取 `#mobBgLiveCanvas` 的 `previewRafRunning` 与 `previewFrames`，断言仅绘完 1 帧后帧数不再递增。紧接着点击 `#mobMotionSeg button[data-v="1"]`，等待防抖落盘后同时核对实时状态、后端 `/api/system/preferences` 中 `appearance.mobile_motion == 1` 以及刷新页面后的持久恢复。

```python
                # 2) Open mobile Settings -> verify '静止' (data-v="0") is active and preview canvas has zero continuous rAF loop
                p_mob.goto(f"{base_url}/?view=studio&lang=zh-CN", wait_until="networkidle")
                p_mob.wait_for_selector("#mobMotionSeg", state="visible", timeout=10000)
                assert p_mob.locator('#mobMotionSeg button[data-v="0"].on').count() == 1
                p_mob.wait_for_timeout(180)
                prev_snap1 = p_mob.evaluate(
                    """() => {
                        const c = document.getElementById('mobBgLiveCanvas');
                        return {
                            rafRunning: c?.dataset?.previewRafRunning || '',
                            frames: Number(c?.dataset?.previewFrames || 0),
                            shaderLoop: Boolean(window.KWApp?.shader?.getDebugState?.()?.loopRunning),
                        };
                    }"""
                )
                p_mob.wait_for_timeout(320)
                prev_snap2 = p_mob.evaluate(
                    """() => {
                        const c = document.getElementById('mobBgLiveCanvas');
                        return {
                            rafRunning: c?.dataset?.previewRafRunning || '',
                            frames: Number(c?.dataset?.previewFrames || 0),
                            shaderLoop: Boolean(window.KWApp?.shader?.getDebugState?.()?.loopRunning),
                        };
                    }"""
                )
                assert prev_snap1["rafRunning"] == "0" and prev_snap2["rafRunning"] == "0", (prev_snap1, prev_snap2)
                assert prev_snap1["shaderLoop"] is False and prev_snap2["shaderLoop"] is False, (prev_snap1, prev_snap2)
                assert prev_snap1["frames"] >= 1 and prev_snap2["frames"] == prev_snap1["frames"], (
                    f"Preview canvas kept spinning rAF at motion=0: {prev_snap1} -> {prev_snap2}"
                )

                p_mob.click('#mobMotionSeg button[data-v="1"]')
                p_mob.wait_for_timeout(450)
                opted_in = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert opted_in["dataMotion"] == "1", opted_in
                assert opted_in["shader"]["effectiveMotion"] == 1, opted_in

                srv_after_optin = p_mob.evaluate("() => fetch('/api/system/preferences').then((r) => r.json())")
                assert srv_after_optin["appearance"]["mobile_motion"] == 1, srv_after_optin["appearance"]

                # 3) Reload mobile -> explicit opt-in persists!
                p_mob.reload(wait_until="networkidle")
                p_mob.wait_for_selector("#mobMotionSeg", state="visible", timeout=10000)
                p_mob.wait_for_timeout(300)
                after_reload_optin = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                        btn1On: Boolean(document.querySelector('#mobMotionSeg button[data-v="1"].on')),
                    })"""
                )
                assert after_reload_optin["dataMotion"] == "1", after_reload_optin
                assert after_reload_optin["shader"]["effectiveMotion"] == 1, after_reload_optin
                assert after_reload_optin["btn1On"] is True, after_reload_optin
```

**第 3 步：手机切回静止后新开桌面 `1440×900` 上下文，证明双端动效字段完全隔离**。在手机切回 `0` 并刷新确认恢复静态低耗后，测试在同一个后端上打开全新桌面 `1440×900` 上下文，断言桌面端依然保持 `dataMotion === "2"` 与 `effectiveMotion === 2`，彻底锁死手机省电配置绝不污染桌面端体验。

```python
                # 5) Clean desktop context (1440x900) keeps default desktop motion=2 unaffected by mobile_motion=0
                ctx_desk = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                p_desk = ctx_desk.new_page()
                p_desk.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                p_desk.wait_for_selector("#mainNav", timeout=10000)
                p_desk.wait_for_timeout(400)
                desk_mo = p_desk.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert desk_mo["dataMotion"] == "2", f"Desktop default motion was affected by mobile static setting: {desk_mo}"
                assert desk_mo["shader"]["effectiveMotion"] == 2, desk_mo
                ctx_desk.close()
```

---

#### 真实测试 2：三级知识网拓扑导出、未创建双链占位与私密目录硬隔离验证

对应测试：[backend/tests/test_graph_three_tier_and_obsidian_parity.py](../../backend/tests/test_graph_three_tier_and_obsidian_parity.py#L6-L90)。

**第 1 步：构造跨学科三篇测试笔记，覆盖三级层级标签、无标签笔记、双向链接与图片嵌入**。图谱物理核消费的正是 `/api/graph` 输出的三级节点与边表。用例首先创建三篇真实笔记：两篇带有三段标签 `数学/微积分/泰勒展开` 且互相双链并同时引用尚未创建的 `[[欧拉公式占位]]` 与嵌入图片 `![[demo.png]]`；第三篇故意不打任何知识标签而放进嵌入式目录，用于验证无标签笔记既不会污染 `concepts` 概念表，又能按目录归属学科正常投影到 `note_nodes`。

```python
def test_three_tier_tag_hierarchy_note_nodes_and_unresolved_wikilinks(client):
    """三段层级标签保留中间分支活跃性，多篇笔记与无 Tag 笔记完整导出至 note_nodes，未创建双链进入 unresolved_links。"""
    n1 = client.post(
        "/api/notes/create",
        json={
            "title": "泰勒展开推导",
            "folder": "数学",
            "body": "# 泰勒展开推导\n\n参考 [[余项错题本]] 与 [[欧拉公式占位]] 以及 ![[demo.png]]。\n",
            "frontmatter": {"tags": ["数学/微积分/泰勒展开"]},
        },
    )
    assert n1.status_code == 200
    p1 = n1.json()["path"]

    n2 = client.post(
        "/api/notes/create",
        json={
            "title": "余项错题本",
            "folder": "数学",
            "body": "# 余项错题本\n\n联动 [[泰勒展开推导]] 与 [[欧拉公式占位]]。\n",
            "frontmatter": {"tags": ["数学/微积分/泰勒展开", "数学/级数收敛"]},
        },
    )
    assert n2.status_code == 200
    p2 = n2.json()["path"]

    # 未打任何知识 Tag 的笔记：不污染 concepts 表，但会完整投影到 note_nodes 并按目录归属学科
    n3 = client.post(
        "/api/notes/create",
        json={
            "title": "STM32时钟树速记",
            "folder": "嵌入式",
            "body": "# STM32时钟树速记\n\n回顾 [[泰勒展开推导]] 的频域类比。\n",
        },
    )
    assert n3.status_code == 200
    p3 = n3.json()["path"]
```

**第 2 步：校验三级中间分支结构活跃性、无标签笔记归属与未创建双链过滤**。调用 `GET /api/graph?auto_sync=1` 后，测试依次验证三大拓扑不变量：其一，中间分支节点微积分虽然自身尚无独立复习记录，但因为下方挂着活跃概念泰勒展开，必须标记 `is_tag_branch` 与 `has_active_descendant` 为真并由 `part` 边相连，从而避免在默认 `showUnlearned = false` 过滤时把整棵学科树腰斩；其二，无标签嵌入式笔记不进入 `nodes`，但完整出现在 `note_nodes` 中并归属嵌入式学科；其三，未创建双链 `欧拉公式占位` 准确统计 `ref_count == 2` 并产生 `unresolved: True` 虚线边，同时图片嵌入 `demo.png` 被干净过滤不混入占位节点。

```python
    g_data = client.get("/api/graph", params={"auto_sync": 1}).json()
    nodes = g_data["nodes"]
    links = g_data["links"]
    note_nodes = g_data["note_nodes"]
    note_links = g_data["note_links"]
    unresolved = g_data["unresolved_links"]

    # 1. 中间分支 Tag（微积分）虽本身为 new，但因下方挂有活跃概念泰勒展开，必须标记 is_tag_branch & has_active_descendant
    branch = next((n for n in nodes if n["name"] == "微积分"), None)
    leaf = next((n for n in nodes if n["name"] == "泰勒展开"), None)
    series = next((n for n in nodes if n["name"] == "级数收敛"), None)
    assert branch is not None and leaf is not None and series is not None
    assert branch["is_tag_branch"] is True
    assert branch["has_active_descendant"] is True
    assert any(l["type"] == "part" and l["src"] == leaf["id"] and l["dst"] == branch["id"] for l in links)

    # 2. 无 Tag 笔记未污染 concepts，但在 note_nodes 中完整可见且自动归属目录学科“嵌入式”
    assert all(n["name"] != "STM32时钟树速记" for n in nodes)
    nn_by_path = {nt["path"]: nt for nt in note_nodes}
    assert set(nn_by_path.keys()) >= {p1, p2, p3}
    assert nn_by_path[p3]["subject"] == "嵌入式"
    assert nn_by_path[p3]["has_knowledge_tags"] is False
    assert nn_by_path[p3]["concept_ids"] == []

    # 3. 笔记间 [[双链]] 与未创建双链虚线节点正确导出，图片嵌入被过滤
    id1, id2, id3 = nn_by_path[p1]["id"], nn_by_path[p2]["id"], nn_by_path[p3]["id"]
    assert any(e["src"] == id1 and e["dst"] == id2 and e["unresolved"] is False for e in note_links)
    assert any(e["src"] == id3 and e["dst"] == id1 and e["unresolved"] is False for e in note_links)

    ghost = next((u for u in unresolved if u["name"] == "欧拉公式占位"), None)
    assert ghost is not None
    assert ghost["ref_count"] == 2
    assert set(ghost["referenced_by"]) == {id1, id2}
    assert all("demo.png" not in u["name"] for u in unresolved)
    assert any(e["src"] == id1 and e["dst"] == ghost["id"] and e["unresolved"] is True for e in note_links)
```

---

### 8.3 人工验收、故障注入与排查技巧

#### 桌面视口（`1280×800`）人工验收步骤

1. **冷启动与默认纹理**：清空 `localStorage` 后启动应用，确认首屏即刻呈书卷暖纸 `#F6F2E9` 无闪黑、背景呈现极淡圆反演网格、控制台零错误、普通浏览器右下角见 `28px` 唤出圆点而桌面壳见细线旋轮圆盘。
2. **纹理能力矩阵切换**：在设置外观手感依次点选纯色静谧、极坐标星环、黄金螺线、谐振波纹与圆反演网格，核验纯色静谧隐藏动效分段器、极坐标星环自动隐藏跟随鼠标、黄金螺线移动光标极点零平移且刷新后主壳完整不白屏。
3. **三拍转场与明暗圆反演**：点击浅深反演钮验证 `550ms` 圆形扫屏；快速连切 5 个一级导航确认终态仅单视图与单导航高亮、零残影。
4. **今日星盘、谐振仪与路径徽章**：在动效关闭档验证背景静置而星盘与谐振仪仍平滑运转且点击星盘产生惯性拨动，谐振仪无虚构分数，悬停学习路径徽章原地微放大零偏移，点击卡片放大钮播放 FLIP 展开并按 `Esc` 收回。
5. **功能球拖拽与资源让渡**：按 `Alt+S` 唤出功能球，拖至左下角刷新确认位置保留、拖回右下角 `28px` 内自动磁吸；切入知识网确认 `window.KWApp.shader.getDebugState().loopRunning === false`。

#### 手机视口（`360×780`）人工验收步骤

1. **功能球居中与底栏消除**：冷启确认底部无横条标签栏、抽屉无重复导航、中下方正中可见 `44px` 功能球且外环随任务推进。
2. **展开同心与输入避让**：轻点功能球验证纯纸色零模糊遮罩与 7 瓣顺时针展开及逆序收起无跳变；点击对话输入框验证功能球透明隐身让出底部，收起键盘后复现。
3. **手机静态省电与显式开启**：进入设置确认默认选中静止（`loopRunning === false`，预览画布零 rAF）；手动点选轻柔微动或圆反演网格跟随触控，在空白区滑动体验局部弹性弯折，松手约 2 秒后自动休眠，刷新持久且不改动桌面默认 `motion = 2`。
4. **空态星野、知识网滑块回放与闪卡**：空对话页见 14 颗静态墨点无流星；知识网默认隐藏未规划节点、四项物理滑块与生长回放流畅不挡功能球、手标学会亮起绿色脉冲；静止档点击闪卡直接切面零旋转眩晕。

#### 边界与故障注入验证表

| 故障或边界场景 | 注入方法 | 预期系统表现 |
|---|---|---|
| **WebGL2 上下文丢失与恢复** | Console 执行 `const ext = window.KWApp.shader.gl.getExtension('WEBGL_lose_context'); ext.loseContext();` 2 秒后再 `ext.restoreContext()` | 丢失瞬间 `contextLost === true`、`raf === 0` 且零白屏报错；恢复后自动重编译并续绘 |
| **系统开启减少动态效果** | DevTools Rendering 勾选 `prefers-reduced-motion: reduce` | 背景单帧静止、星盘与谐振仪静置、切页降为 `140ms` 淡入、弹窗与功能球降为 `120ms` 淡入、按钮取消位移 |
| **安全修复模式（连崩降级）** | 访问 `?safe=1` 或将 `kw_web_boot_guard_v1` 的 `consecutiveFailures` 设为 `2` 后刷新 | 顶部展示安全修复横幅、`shader.gl === null` 跳过初始化，全部学习数据完好可读 |
| **离线断网改外观** | DevTools 切 Offline 后在设置页切纹理、动效与功能球样式并刷新 | 本地 `kw_local_prefs_v1` 即时生效且刷新不回退，零未捕获异常弹窗 |
| **500 以上节点大图与越界边** | 构造 600 节点并掺入越界索引边发往 `graph_worker.js` | 自动切 `260px` 空间网格、步数上限 `80` 并拦截越界边，零 `NaN` 且主线程不卡死 |
| **三语切换** | 依次切至 `zh-CN`、`en` 与 `ja` 并展开功能球与查看动效状态标签 | 功能球 7 项导航与关闭文案实时同步目标语种，英文零回写中文（`KW-137`） |
| **跨断点动态缩放** | 不刷新直接拖动视口跨越 `860px` 阈值多次 | 功能球重算轨道半径、画布尺寸与停靠位置 |
| **专注模式与切后台** | 设 `document.documentElement.dataset.focus = '1'` 或切至其他标签页 | 背景画布透明清空且 `loopRunning === false`，退出后平滑恢复 |

#### 调试与排障技巧

在 DevTools Console 中可直接运行以下实时探针排查状态与性能：通过 `window.KWApp.shader.getDebugState()` 查看 `{ motif, configuredMotion, effectiveMotion, mobile, focusMode, safeMode, loopRunning, dark }`；通过 `window.KWApp.spiroWidget.engine.state` 与 `localStorage.getItem('kw_corner_dial_v9')` 查验功能球状态机与持久化比例坐标；通过 `document.querySelector('#dailyAstrolabeStage')?.dataset.astroDeg` 与 `document.querySelector('[data-ins-stage]')?.dataset.insPhase` 确认双仪盘帧递增；在 Rendering 面板勾选 Paint flashing 与 Layer borders 核对拖动功能球时零整页重绘，在 Performance 面板录帧确认零紫色 Forced Reflow 长任务；复现渲染异常时附带 `?safe=1` 快速隔离着色器并在设置系统页一键导出脱敏故障包。

---

## 9. 参考项目与借鉴思路

| 名称 | 类型 | 核实链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **The Book of Shaders** | 开源项目与教程站 | https://thebookofshaders.com/ 与 https://github.com/patriciogonzalezvivo/thebookofshaders | GLSL 片元着色器极坐标变换、周期函数等相线构图与 `smoothstep` 低对比纸感线条算法 | 第 3.2 节 |
| **Inigo Quilez 2D Distance & Gradient Functions** | 技术文档站 | https://iquilezles.org/articles/distgradfunctions2d/ | 闭式解析梯度配合屏幕偏导数 `dFdx`、`dFdy` 实现像素级等宽抗锯齿，根除 `atan` 在 $\pm\pi$ 处的撕裂接缝 | 第 3.2 节 |
| **WebGL2 Fundamentals** | 动画与技术站 | https://webgl2fundamentals.org/ | 全屏单大三角形零几何开销管线、预乘 Alpha 合成、DPR 分端封顶及 `webglcontextlost` 恢复规范 | 第 2.4、3.2、7 节 |
| **Chrome Developers View Transitions API** | 标准官方文档 | https://developer.chrome.com/docs/web-platform/view-transitions | `document.startViewTransition()` 配合 `Math.hypot` 最远角半径圆形揭示、三态 Promise 容错与减动效降级 | 第 2.4、3.3 节 |
| **Motion 与 animations.dev** | 开源项目与动效标杆 | https://github.com/motiondivision/motion 与 https://animations.dev | 短时长微交互标尺、退场快于或等于入场、自定义缓出曲线与起点感知 FLIP 原地放大过渡 | 第 3.1、3.3、3.7 节 |
| **Bartosz Ciechanowski Mechanical Watch** | 交互演示站 | https://ciechanow.ski/mechanical-watch/ | 精密天文仪器与齿轮系多层独立角速度旋转、点击惯性拨动阻尼反馈与克制线稿层次 | 第 2.4、3.4、3.6 节 |
| **d3-force 与 Obsidian Graph View** | 开源项目与标杆产品 | https://github.com/d3/d3-force 与 https://help.obsidian.md/Plugins/Graph+view | Velocity Verlet 速度阻尼衰减、`alpha` 退火、空间网格近线性斥力与弹性拖拽物理交互 | 第 2.4、3.8 节 |

---

## 10. 历史问题与踩坑复盘

本模块完整历史问题归档见 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，下表梳理模块 15 专属 7 条及高度耦合的跨模块踩坑教训：

| 问题编号 | 问题摘要 | 当前状态 | 根因与核心防线 |
|---|---|---|---|
| `KW-128` | WebGL2 背景 `motion = 2` 静止、预乘 Alpha 黑边、$\pm\pi$ 极角裂痕、跟随鼠标整体平移极点及移动端触控一刀切禁用 | 已修复 | 补齐预乘 Alpha、解析导数抗锯齿与固定极点局部扭曲，并以 `BG_MOTIF_OPTIONS`、`MOTIF_MAX_MOTION` 与 `MOTIF_MOBILE_FOLLOW` 统一驱动界面与着色器 |
| `KW-129` | 切页 CPU 回流掉帧、`startViewTransition` 未捕获 `DOMException`、手机端全屏画布与滚动模糊卡顿 | 已修复 | 普通切页改为 `useViewTransition: false` 走 WAAPI 圆形裁剪，仅明暗与切肤启用 View Transition 并全捕获三态 Promise；手机功能球迁至局部 GPU 画布 |
| `KW-130` | 万花尺单根曲线反复返工、390px 遮挡卡片及重构后 7 项逐帧时序与瞬移缺陷 | 已修复 | 先定状态机分镜再编码；CSS 状态覆写显式列全过渡属性避免简写 `transition: opacity` 覆盖 `transform` 导致瞬移跳变 |
| `KW-131` | 逻辑链画布连线全量重建闪屏、拖拽卡顿与窄屏浮条遮挡节点按钮 | 已修复 | 改用 SVG 复用池、零毛玻璃与 GPU `translate3d` 配合 `rAF` 合帧消除 Android WebView 闪屏 |
| `KW-132` | 今日主卡星盘与双域谐振仪遭误撤、被 `data-motion="0"` 误冻结及曾残留硬编码 `91%` 假分数 | 已修复 | 完整恢复 72 刻度星盘与双域谐振仪、彻底清除假分数，并将 `_isReducedMotionPreferred()` 收紧为仅响应系统级减动效 |
| `KW-133` | 今日学习路径节点徽章悬停时瞬移至画布左上角 | 已修复 | 同一 SVG 元素混用定位属性与 CSS `:hover` 缩放导致坐标覆写；改内外双层 `<g>` 物理隔离根治 |
| `KW-134` | 过期原型页 `/spiro` 黑屏崩溃，以及 `graph_worker.js` 缺越界边上界校验注入 `NaN` | 已修复 | 清理废弃原型路由；`graph_worker.js` 补齐 `si >= n || ti >= n` 双边越界拦截 |
| `KW-121` | 圆形功能球高频回归（13 次）：黑边、遮挡发送与密钥框、不同心、与底栏摇摆及 360px 偶发不可见 | 已修复 | 工单 13、18、22 与 25 永久删除 `#mobileTabbar`、对齐双端 7 目的地、纳入 `boot_guard.js` 清理并通过四视口几何门禁；桌面壳跨断点显隐微修列为 P2 |
| `KW-116` | 切黄金螺线刷新后偶发主壳白屏、设置遮罩失效与直达 `?view=studio` 空白 | 已修复 | 工单 18 修复 GLSL `atan(0, 0)` 奇点、`isContextLost()` 兜底、冷启禁用根级 `startViewTransition`、`pagehide` 刷盘及 `/?view=studio` 路由 |
| `KW-141` | Android 杀进程重开及切后台 WebGL2 渲染进程回收后连续崩溃 | 部分修复 | 工单 25 落地两连崩安全自愈模式，配合低功耗参数、上下文恢复与 `MainActivity.java` `onRenderProcessGone()`；实体机 5 次冷热重启复验随工单 26 人工签收 |
| `KW-137` 与 `KW-144` | 功能球标签动态路径回写中文；双端 7 文件失步 | 已修复 | 工单 22 补齐英文翻译并通过 Layer 4 EN 零中文门禁；`sync_web.mjs` 配合 Layer 3B 锁死 179 项资产一致 |

---

## 11. 计划与实码差异及后续待办

### 11.1 已收口校准记录（2026-12-14 核验）

| 校准项 | 关联工单或门禁 | 2026-12-14 主线落地实况 |
|---|---|---|
| **单源令牌与 11 层 CSS `@layer` 及 `@layer a11y`** | 工单 17 与 18、Layer 3E | [tokens.css](../../frontend/css/tokens.css) 统一管理四阶时长、缓动、密度与 11 级单调层级；全部样式表入层，实现 0 生效毛玻璃与 0 业务 `!important`（备案 7 处无障碍减动效） |
| **黄金螺线刷新白屏、直达设置与多栈弹窗焦点陷阱（`KW-116`）** | 工单 18 | 修复 `atan(0, 0)` 奇点与冷启 `startViewTransition`、补齐 `pagehide keepalive` 冲刷、`closeAllMobileDrawers()` 跨 `860px` 清理及 `_overlayStack` 焦点陷阱与 LIFO `Esc` |
| **手机端 WebGL2 默认静态省电与双端动效隔离** | 工单 19 | [config.py](../../backend/app/config.py#L128) 新增 `AppearancePrefs.mobile_motion`，手机冷启默认 `data-motion="0"`、`loopRunning === false` 与预览画布零 rAF，手动点选后独立持久化且不影响桌面 `motion = 2` |
| **双端 7 项一级目的地对称与删除 `#mobileTabbar`** | 工单 13 与 22、Layer 3E 与 4 | 补齐桌面侧栏网课并永久删除 `#mobileTabbar`；`spiro_actions.js` 7 瓣与桌面完全对齐且英文零中文残留 |
| **两连崩安全自愈与 `kw_corner_dial_v9` 缓存清理** | 工单 25 | [boot_guard.js](../../frontend/js/boot_guard.js#L18-L37) 纳入 `v3` 与 `v9` 键清理，两连崩自动强制静置 WebGL2 |
| **知识网三级拓扑、`graph_worker.js` 四滑块与生长时间轴回放** | 工单 27 | 新增 [graph_topology.js](../../frontend/js/graph_topology.js)；[graph_worker.js](../../frontend/js/graph_worker.js) 接入 `physics.wasm?v=84`、四项实时 `forces`、分节点 `anchorWeight` 与三级边表；[graph_view.js](../../frontend/js/graph_view.js) 落地生长回放、`showUnlearned = false`、同纸底色柔边与 `900ms` 成就脉冲 |
| **双端静态资产 SHA-256 零漂移（`KW-144`）** | 工单 01、Layer 3B | `node mobile/scripts/sync_web.mjs` 与 Layer 3B 持续锁死 179 项网页资产零漂移，`mobile/www/` 归位 gitignored 派生输出 |

### 11.2 活跃待办清单（仅保留真实未落地项）

#### P1（实机人工签收）

1. **Android 实体机 5 次冷热重启 WebGL2 恢复复验（`KW-141`，归属 `ready-for-human` 工单 26）**：在 Android 实体机执行 `adb shell am force-stop` 连续 5 次冷热启动与前后台切换，核验 `shader_bg.js` `webglcontextlost` 与 `webglcontextrestored` 及 `MainActivity.java` `onRenderProcessGone()` 零崩退。

#### P2（物理深调、健壮性加固与代码洁净度）

2. **`shader_bg.js` 与 `graph_view.js` 帧率无关时间步归一化及低帧率低电量自动降级**：将 [shader_bg.js](../../frontend/js/shader_bg.js#L317-L337) 固定帧 `lerp` 与脉冲衰减以及 [graph_view.js](../../frontend/js/graph_view.js#L1376-L1378) 相机滑翔系数 `0.18` 统一迁为 `1 - Math.exp(-k * dt)`（钳制 `dt <= 0.05s`）；补齐连续 8 帧超过 `33ms` 或 `navigator.getBattery()` 低电量不高于 `20%` 未充电自动回落静态帧并在 `getDebugState()` 曝光 `autoDegraded` 与 `degradeReason`。验收标准为 60Hz 与 120Hz 指针追随半衰期差小于 `10ms`，注入高帧耗时或 `15%` 低电量后自动降级使 `loopRunning === false`。
3. **后端 `AppearancePrefs` 补齐 `canvas_motif` 与 `guide_style` 枚举白名单与上限钳制**：在 [config.py](../../backend/app/config.py#L121,L129) 将两字段收紧为 `Literal` 枚举并按 `none` 映射 `0`、`polar` 映射 `2` 钳制 `motion` 与 `mobile_motion`，补齐对应 pytest 单测。验收标准为提交非法纹理或样式名时返回结构化 `ERR_*` 错误或安全归一值。
4. **修正跨断点桌面壳功能球显隐判断并清理遗留死代码**：将 [spiro_floating.js](../../frontend/js/spiro_floating.js#L698) `onViewportChange` 中的 `this.visible = nowMob` 修正为 `nowMob || isNativeDesktopApp()`；移除零引用的 `mountEmbeddedSpiroHero()`（[spiro_floating.js](../../frontend/js/spiro_floating.js#L778-L858)）与废弃 `.petal-wheel-*` 样式（[app.css](../../frontend/css/app.css#L211)）。验收标准为静态扫描零悬空引用，Windows 桌面壳跨 `860px` 缩放后功能球显隐稳定。
5. **统一转场弹簧曲线并补全 `vt.updateCallbackDone` 捕获**：统一 [transitions.js](../../frontend/js/transitions.js#L10) 与 [tokens.css](../../frontend/css/tokens.css#L153) 的弹簧曲线定义；在 [transitions.js](../../frontend/js/transitions.js#L209-L214) 补全 `vt.updateCallbackDone?.catch(() => {})`。验收标准为全站保留单一弹簧曲线口径且并发切页缩放零未捕获异常。
6. **优化 `graph_worker.js` WASM 真零拷贝内存视图**：将 [graph_worker.js](../../frontend/js/graph_worker.js#L129-L135) 每步 `memF64.set()` 与 `subarray()` 拷贝改造为直接绑定在 `wasmExports.memory.buffer` 上的 `Float64Array` 子视图运算。验收标准为 260 节点 150 步求解耗时较基线下降至少 `15%` 且输出坐标误差小于 `1e-9`。
