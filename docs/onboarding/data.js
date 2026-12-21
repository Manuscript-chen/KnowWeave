/* 自动核验自当前 KnowWeave 仓库的离线学习站数据（零外部依赖，可直接 file:// 打开） */
window.ONBOARDING_DATA = {
  "structure": {
    "intro": "很多零基础新人第一次打开一个真实项目，看到十几个文件夹会瞬间发懵。其实软件工程分目录的逻辑跟整理一个家一模一样——把{{term:frontend|前端}}门面、{{term:backend|后端}}核心业务、{{term:pytest|自动化测试}}、设计文档和个人隐私数据彻底分开，目的是让每个人改一个地方时，绝不会把别处碰坏，也不会把密码和私人笔记意外发到网上。",
    "analogies": [
      {
        "role": "产品说明书与图纸",
        "room": "设计室",
        "desc": "动手盖房子前先画好平面图、定好尺寸和红线，后面不管谁接手都不会把承重墙拆掉。",
        "repo": "PRODUCT.md、DESIGN.md、GLOSSARY.md、docs/adr/"
      },
      {
        "role": "用户看得见的界面",
        "room": "迎客大厅",
        "desc": "客人进门看到菜单、桌椅和灯光，但不该让客人直接钻进后厨翻冰箱或碰燃气灶。",
        "repo": "frontend/（原生 HTML、CSS、ES Modules 脚本）"
      },
      {
        "role": "算账与存数据的业务",
        "room": "核心后厨",
        "desc": "接单、配菜、炒菜、算账、留底单全部集中在有卫生规范的后台区域按工位分工。",
        "repo": "backend/app/（api、vault、learn、graph、harness 等）"
      },
      {
        "role": "自动化测试与门禁",
        "room": "质检安检口",
        "desc": "每道菜端出去之前先过品控和食品安全检查，防止加新菜时把招牌菜做咸了。",
        "repo": "backend/tests/、scripts/preflight.py、.githooks/"
      },
      {
        "role": "配置与隐私数据隔离",
        "room": "密码保险柜",
        "desc": "店里的菜谱（源码）可以公开分享，但客人的私人日记、账本和保险柜钥匙绝不能一起打包寄出去。",
        "repo": ".gitignore 隔离 backend/data/、backend/vault/、secrets.dpapi"
      },
      {
        "role": "桌面壳与手机壳包装",
        "room": "外卖打包台",
        "desc": "同一份做好的菜，堂食直接上盘子，外卖装进保温盒——壳子换了，里面的核心菜谱完全复用。",
        "repo": "backend/native/（Windows 壳）、mobile/（Android 壳）"
      }
    ],
    "directories": [
      {
        "id": "root-specs",
        "path": "README.md / PRODUCT.md / DESIGN.md / GLOSSARY.md",
        "generic": "项目总说明书与设计宪法（根目录）",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "用人话讲清“这个软件给谁用、有哪些核心板块、长什么样、每个业务名词唯一叫什么”。不写代码，只定共识和红线。",
        "whySeparate": "如果这些规则散落在代码注释里，新人必须读完上万行代码才知道“AI 产物为什么要先进草稿箱”或“为什么不能用彩色 Emoji”。把它们放在仓库一进门的根目录，10 分钟就能建立全局心智模型。",
        "files": [
          {
            "name": "PRODUCT.md",
            "note": "产品定位、7 大一级导航、隐私底线与 5 条核心原则"
          },
          {
            "name": "DESIGN.md",
            "note": "纸墨视觉系统、配色令牌、桌面与手机双人体工学规范"
          },
          {
            "name": "GLOSSARY.md",
            "note": "全站唯一业务词表（如双证据评估、切日时间、草稿箱）"
          },
          {
            "name": "README.md",
            "note": "仓库导航、一键启动命令与四层质量门禁用法"
          }
        ],
        "jumps": [
          {
            "label": "看第 1 天先读文件",
            "action": "scroll",
            "target": "dayOneCard"
          }
        ]
      },
      {
        "id": "frontend",
        "path": "frontend/",
        "generic": "前端用户界面层（浏览器直接运行）",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "承载用户看到的一切页面与交互：7 个主工作台（今日、对话、笔记、知识网、练习、网课、设置）、样式皮肤、Markdown/公式渲染以及向后端发请求的客户端。",
        "whySeparate": "知络的同一套 frontend/ 会被三种外壳直接复用（普通浏览器、Windows 桌面 exe、Android 手机 App）。把它和后端彻底拆开后，改界面排版无需重启核心业务，也方便通过 scripts/preflight.py 做独立的样式与安全扫描。",
        "files": [
          {
            "name": "frontend/index.html",
            "note": "单页应用总骨架，挂接样式与主脚本"
          },
          {
            "name": "frontend/js/main.js",
            "note": "前端启动总控 KnowWeaveApp.boot() 与视图切换"
          },
          {
            "name": "frontend/js/api.js",
            "note": "统一 HTTP/SSE 请求客户端、局域网断路器与离线缓存"
          },
          {
            "name": "frontend/js/notes_view.js",
            "note": "笔记工作台界面、分栏编辑与未保存脏草稿保护"
          },
          {
            "name": "frontend/css/tokens.css",
            "note": "全站唯一的颜色、字号与圆角设计令牌源"
          }
        ],
        "jumps": [
          {
            "label": "去 L1 鸟瞰图看前端位置",
            "action": "arch",
            "layer": "l1",
            "node": "frontend"
          }
        ]
      },
      {
        "id": "backend-api",
        "path": "backend/app/api/",
        "generic": "后端 HTTP 接口与路由层（对外窗口）",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "按业务拆成 11 个{{term:route|路由}}文件（notes、chat、learn、graph、kb、media、memory、store、sync、harness、system），负责接收前端发来的请求、校对参数格式、转交给内部业务模块，再把结果包装成 {{term:http-json|JSON}} 或 {{term:sse|SSE}} 返回。",
        "whySeparate": "路由层只当“接待员”，不自己写复杂算法或直接操心底层文件细节。这样同一套业务逻辑（如保存笔记、计算 FSRS）既能给网页接口调，也能给 AI 工具或测试脚本直接调用，避免代码复制两份。",
        "files": [
          {
            "name": "backend/app/main.py",
            "note": "总入口：挂载 11 个路由、注册本机回环安全中间件"
          },
          {
            "name": "backend/app/api/notes.py",
            "note": "笔记读写、新建、删除、重命名与实时外部变更推送"
          },
          {
            "name": "backend/app/api/learn.py",
            "note": "学习画像、FSRS 闪卡复习、题库与统一草稿箱接口"
          },
          {
            "name": "backend/app/api/chat.py",
            "note": "对话会话管理、SSE 流式提问与工具权限审批"
          }
        ],
        "jumps": [
          {
            "label": "看 L2 笔记保存链路",
            "action": "arch",
            "layer": "l2",
            "scenario": "note-save"
          }
        ]
      },
      {
        "id": "backend-vault",
        "path": "backend/app/vault/",
        "generic": "核心业务域 · 本地 Markdown 笔记库",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "负责把用户的本地 .md 文件当成“唯一真相来源”：解析 YAML 属性头与双链、安全校验路径防穿越、原子写盘防损坏、维护 SQLite 可重建索引、监听外部编辑器改动并隔离 _private 私密目录。",
        "whySeparate": "知络的核心承诺是“笔记主权归你硬盘”。把所有和文件系统、编码解码、路径安全相关的逻辑集中收口到 vault/，其他模块只需调用 read_note / write_note，绝不会各自拼路径埋下安全漏洞。",
        "files": [
          {
            "name": "backend/app/vault/parser.py",
            "note": "零依赖纯函数 Markdown 解析器（新人第一天必读！）"
          },
          {
            "name": "backend/app/vault/store.py",
            "note": "路径安全、原子写入、私密隔离、双链解析与全文搜索"
          },
          {
            "name": "backend/app/vault/watcher.py",
            "note": "监听外部编辑器（如 Obsidian）改文件，防止覆盖脏草稿"
          }
        ],
        "jumps": [
          {
            "label": "去 L3 看 parser.py 积木图",
            "action": "arch",
            "layer": "l3",
            "module": "parser"
          },
          {
            "label": "挑战第 01 关 split_frontmatter",
            "action": "challenge",
            "id": "c01"
          }
        ]
      },
      {
        "id": "backend-learn",
        "path": "backend/app/learn/",
        "generic": "核心业务域 · 复习调度、草稿箱与学习计划",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "管理所有“怎么把知识学牢”的引擎：{{term:fsrs|FSRS}} 间隔重复算法、AI 产物统一{{term:staging-drafts|草稿箱}}审核、动态今日主线、错题本与自适应讲解习惯。",
        "whySeparate": "学习算法（公式计算、复习排期、草稿审核状态流转）有自己独立的数据表和数学不变量，与笔记文件读写、AI 聊天界面解耦后，才能被 pytest 单独快速验证。",
        "files": [
          {
            "name": "backend/app/learn/fsrs.py",
            "note": "FSRS-4.5 遗忘曲线与间隔天数计算引擎"
          },
          {
            "name": "backend/app/learn/drafts.py",
            "note": "统一草稿箱：预览、编辑、4 类适配器入库与批量丢弃"
          },
          {
            "name": "backend/app/learn/daily_plan.py",
            "note": "跨学科实时动态「今日主线」生成与复习同步"
          },
          {
            "name": "backend/app/learn/learner.py",
            "note": "学习者画像、习惯卡衰减与教学策略自适应"
          }
        ],
        "jumps": [
          {
            "label": "去 L3 看 fsrs.py 积木图",
            "action": "arch",
            "layer": "l3",
            "module": "fsrs"
          },
          {
            "label": "挑战第 05 关 FSRS 公式",
            "action": "challenge",
            "id": "c05"
          }
        ]
      },
      {
        "id": "backend-core",
        "path": "backend/app/config.py / db.py / errors.py / net_guard.py",
        "generic": "底层基础设施与安全底座（全局共享）",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "提供全系统共用的基础能力：单一配置真值与切日时钟（config.py）、SQLite 连接与版本化迁移（db.py）、结构化英文错误码（errors.py）、出网 SSRF 安检门（net_guard.py）与脱敏故障包（crash_bundle.py）。",
        "whySeparate": "如果每个业务模块自己算“今天是几号”、自己连数据库、自己发网络请求，就会出现日历差一天、测试写脏真实库、绕过断网开关偷联网等灾难。收口成共享底座后，一处加固全站受益。",
        "files": [
          {
            "name": "backend/app/config.py",
            "note": "Pydantic 配置校验、logical_today() 切日时钟、测试环境硬隔离"
          },
          {
            "name": "backend/app/db.py",
            "note": "SQLite WAL 连接管理、PRAGMA user_version 迁移与事务"
          },
          {
            "name": "backend/app/net_guard.py",
            "note": "Fail-Closed SSRF 出网安检门与纯断网模式拦截"
          },
          {
            "name": "backend/app/errors.py",
            "note": "AppError 与 {detail, error_code, params} 双语错误契约"
          },
          {
            "name": "backend/app/crash_bundle.py",
            "note": "5 类敏感信息脱敏清理，仅支持用户手动本地导出"
          }
        ],
        "jumps": [
          {
            "label": "挑战第 04 关 logical_today",
            "action": "challenge",
            "id": "c04"
          },
          {
            "label": "挑战第 11 关 SSRF 安检门",
            "action": "challenge",
            "id": "c11"
          }
        ]
      },
      {
        "id": "backend-tests",
        "path": "backend/tests/",
        "generic": "自动化测试与回归质检套件",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "包含 60+ 份 {{term:pytest|自动化测试}} 文件，用隔离临时目录自动验证每个函数、接口、安全锁和边界场景是否按约定工作。",
        "whySeparate": "测试代码永远不能和正式上线代码混在一个目录里，且必须通过 conftest.py 注入独立临时目录与 KW_TESTING=1，保证测试可以放心折腾、删改、造极端数据，却绝对碰不到你自己的真实笔记库。",
        "files": [
          {
            "name": "backend/tests/conftest.py",
            "note": "隔离夹具：为每次测试创建临时 KW_DATA / KW_VAULT"
          },
          {
            "name": "backend/tests/test_vault.py",
            "note": "验证 Markdown 解析、双链重命名与路径穿越拦截"
          },
          {
            "name": "backend/tests/test_learn.py",
            "note": "验证 FSRS 间隔递增、题库判分与错题毕业"
          },
          {
            "name": "backend/tests/test_ssrf_fail_closed.py",
            "note": "验证 SSRF 拦截与纯断网模式零外发请求"
          }
        ],
        "jumps": [
          {
            "label": "去源码闯关看每题守护测试",
            "action": "tab",
            "tab": "challenges"
          }
        ]
      },
      {
        "id": "gitignore-runtime",
        "path": ".gitignore 与运行期隔离区（backend/data/ 等）",
        "generic": "配置、隐私数据与派生构建隔离",
        "priority": "must",
        "priorityLabel": "必看",
        "responsibility": "通过根目录 .gitignore 把用户真实数据库（backend/data/kw.sqlite）、真实笔记（backend/vault/）、加密密钥（secrets.dpapi）、虚拟环境（backend/.venv/）和移动端派生拷贝（mobile/www/）挡在 Git 版本库之外。",
        "whySeparate": "代码仓库是“程序图纸”，不是“私人硬盘备份”。一旦把数据库、API 密钥或个人隐私笔记误提交进 Git，不仅仓库会膨胀到几百 MB，更会造成严重的密钥与隐私泄露。",
        "files": [
          {
            "name": ".gitignore",
            "note": "明确屏蔽数据、密钥、构建缓存，同时用 !backend/app/vault/ 保护源码不被误隐藏"
          },
          {
            "name": "start.bat",
            "note": "本地一键启动脚本（绑定 127.0.0.1:8765）"
          },
          {
            "name": "backend/requirements.txt",
            "note": "声明后端需要安装的 Python 依赖清单"
          }
        ],
        "jumps": [
          {
            "label": "查 .gitignore 大白话解释",
            "action": "glossary",
            "term": "gitignore"
          }
        ]
      },
      {
        "id": "backend-graph",
        "path": "backend/app/graph/",
        "generic": "核心业务域 · 知识脉络网与掌握度状态机",
        "priority": "know",
        "priorityLabel": "了解",
        "responsibility": "维护概念节点与前置/关联边、根据笔记 #Tag 多对多构图并回收幽灵节点，以及用{{term:dual-evidence|双证据评估}} + 手标覆盖双轨计算概念掌握度。",
        "whySeparate": "知识网既是「笔记」的宏观映射，又是「今日主线」和「练习」判断你学会了多少的唯一权威依据，独立成模块后能保证所有板块看的是同一本掌握度账本。",
        "files": [
          {
            "name": "backend/app/graph/graph.py",
            "note": "概念 CRUD、行为事件账本与 _apply_mastery_transition 状态机"
          },
          {
            "name": "backend/app/graph/auto_link.py",
            "note": "按 #Tag 自动构图、过滤元标签、删笔记时反向清理幽灵节点"
          },
          {
            "name": "backend/app/graph/curator.py",
            "note": "图谱补丁审阅与结构治理"
          }
        ],
        "jumps": [
          {
            "label": "挑战第 10 关 双证据掌握度",
            "action": "challenge",
            "id": "c10"
          }
        ]
      },
      {
        "id": "backend-harness",
        "path": "backend/app/harness/",
        "generic": "核心业务域 · AI 导师编排与工具安全工坊",
        "priority": "know",
        "priorityLabel": "了解",
        "responsibility": "编排一轮完整的 AI 对话循环：拼装上下文、流式生成文字、决定 AI 能否调用读写工具（四层权限护栏）、管理多步计划清单（plan_state）、记录写前快照回滚，以及内置 28+ 项离线确定性评测集。",
        "whySeparate": "AI 对话最容易失控（上下文超长、模型乱调危险工具、改坏工程代码）。单独划出 harness（马具/缰绳）目录，就是给大模型套上安全缰绳和可复现的评测标尺。",
        "files": [
          {
            "name": "backend/app/harness/agent.py",
            "note": "核心对话循环 run_turn()，通过 SSE 推送事件"
          },
          {
            "name": "backend/app/harness/permissions.py",
            "note": "四层权限评估与 .env/.git/私钥不可绕过硬墙"
          },
          {
            "name": "backend/app/harness/context.py",
            "note": "上下文窗口预算、压缩与引用组装"
          },
          {
            "name": "backend/app/harness/eval_suite.py",
            "note": "离线确定性评测集（门禁 Layer 2 自动运行）"
          }
        ],
        "jumps": [
          {
            "label": "看 L2 AI 提问与把关链路",
            "action": "arch",
            "layer": "l2",
            "scenario": "ai-chat"
          }
        ]
      },
      {
        "id": "backend-ext",
        "path": "backend/app/providers/ + rag/ + memory/ + media/ + store/ + sync/",
        "generic": "扩展能力域（模型预算、检索、记忆、网课、商城、同步）",
        "priority": "know",
        "priorityLabel": "了解",
        "responsibility": "各自专注一项扩展能力：对接各类大模型并卡死双轨预算与本地模型锁（providers/）、参考库关键词检索（rag/）、V6 混合记忆（memory/）、网课伴学（media/）、资料商城（store/）以及端到端加密双端同步（sync/）。",
        "whySeparate": "每项能力变化节奏不同（例如换一家大模型接口或改资料商城拆包逻辑），按领域分小抽屉存放后，改动某一项时完全不会影响核心笔记和复习功能。",
        "files": [
          {
            "name": "backend/app/providers/budget.py",
            "note": "双轨预算闸门与后台本地模型禁用锁"
          },
          {
            "name": "backend/app/providers/secrets.py",
            "note": "桌面硬件加密存储 API 密钥（拒绝明文落盘）"
          },
          {
            "name": "backend/app/rag/kb.py",
            "note": "参考资料库切块、FTS 关键词检索与引用校验"
          },
          {
            "name": "backend/app/sync/merge.py",
            "note": "跨端增量合并与 .conflict 冲突副本防丢"
          }
        ],
        "jumps": [
          {
            "label": "挑战第 12 关 本地模型禁用锁",
            "action": "challenge",
            "id": "c12"
          }
        ]
      },
      {
        "id": "docs-scripts",
        "path": "docs/ + scripts/preflight.py + .githooks/ + .github/",
        "generic": "工程文档、架构决策与四层发版安检门",
        "priority": "know",
        "priorityLabel": "了解",
        "responsibility": "沉淀架构决策记录（ADR 0001–0008）、专项方案（plans/）与垂直工单（tickets/）；scripts/preflight.py 汇总静态安全、契约对齐、隔离测试与双视口无头浏览器冒烟四层门禁。",
        "whySeparate": "把“为什么当初这样设计”写成 ADR，把“以后绝不许再犯的错”固化进自动化门禁脚本，就能让项目越做越稳而不是越改越脆。",
        "files": [
          {
            "name": "scripts/preflight.py",
            "note": "四层自动化预检总门禁（--fast 约 6 秒极速自检）"
          },
          {
            "name": ".githooks/pre-commit",
            "note": "每次提交代码前自动跑极速门禁的本地钩子"
          },
          {
            "name": ".github/workflows/preflight.yml",
            "note": "代码推到 GitHub 后自动跑全量四层门禁的 CI 配置"
          },
          {
            "name": "docs/adr/",
            "note": "8 份不可逆关键架构决策记录"
          }
        ],
        "jumps": [
          {
            "label": "查自动化测试名词卡",
            "action": "glossary",
            "term": "pytest"
          }
        ]
      },
      {
        "id": "shells-packs",
        "path": "mobile/ + backend/native/ + knowweave-content-packs/ + deploy/",
        "generic": "跨端外壳、离线种子包与可选部署配置",
        "priority": "skip",
        "priorityLabel": "暂跳过",
        "responsibility": "mobile/ 是 Capacitor 6 安卓工程；backend/native/ 是 Windows 无边框 WebView2 桌面壳与 C++17 加速模块；knowweave-content-packs/ 放轻量开源离线题集种子；deploy/ 放可选本地搜索服务配置。",
        "whySeparate": "这些目录涉及安卓 Gradle、C# 桌面壳或 C++ 编译环境，和日常业务代码关系松散。零基础新人第一周完全不需要碰它们，等你彻底看懂后端 Python 和前端 JS 之后再按需了解。",
        "files": [
          {
            "name": "mobile/scripts/sync_web.mjs",
            "note": "把 frontend/ 同步拷贝到派生目录 mobile/www/ 的脚本"
          },
          {
            "name": "backend/native/launcher.cs",
            "note": "Windows 桌面客户端 WebView2 无边框启动壳源码"
          },
          {
            "name": "knowweave-content-packs/manifest.json",
            "note": "轻量离线种子内容包目录清单（体积 <= 8 MB）"
          },
          {
            "name": "deploy/searxng/docker-compose.yml",
            "note": "可选自建聚合搜索容器编排配置"
          }
        ],
        "jumps": [
          {
            "label": "去 L1 看外壳层如何包裹前端",
            "action": "arch",
            "layer": "l1",
            "node": "shells"
          }
        ]
      }
    ],
    "dayOneFiles": [
      {
        "id": "d1-1",
        "file": "PRODUCT.md",
        "why": "5 分钟看懂知络是什么、7 个一级界面分别干嘛、有哪些绝不退让的隐私与安全红线。",
        "action": {
          "label": "查看目录说明",
          "type": "dir",
          "id": "root-specs"
        }
      },
      {
        "id": "d1-2",
        "file": "start.bat",
        "why": "只有 5 行！一眼看懂怎么用虚拟环境把本地服务器在 127.0.0.1:8765 跑起来。",
        "action": {
          "label": "看 L2 启动链路",
          "type": "arch",
          "layer": "l2",
          "scenario": "startup"
        }
      },
      {
        "id": "d1-3",
        "file": "backend/app/vault/parser.py",
        "why": "纯文字处理、零数据库零网络依赖。先读开头的 split_frontmatter（16 行），瞬间体会真实项目代码长啥样。",
        "action": {
          "label": "直接闯第 01 关",
          "type": "challenge",
          "id": "c01"
        }
      },
      {
        "id": "d1-4",
        "file": "backend/app/config.py",
        "why": "看 logical_today()（13 行）与 data_dir()，明白什么叫“切日时间”和“测试环境隔离”。",
        "action": {
          "label": "直接闯第 04 关",
          "type": "challenge",
          "id": "c04"
        }
      },
      {
        "id": "d1-5",
        "file": "backend/app/learn/fsrs.py",
        "why": "看 forgetting_curve() 和 next_interval()，体会一个高中数学函数如何变成真实的复习算法。",
        "action": {
          "label": "直接闯第 05 关",
          "type": "challenge",
          "id": "c05"
        }
      }
    ],
    "roadmap": [
      {
        "stage": "STAGE 01",
        "time": "第 1 天上午",
        "title": "跑通体感：先当一次真实用户",
        "goal": "不急着读代码。先运行程序点一遍 7 大界面：建一篇笔记、加一个 #标签、翻一张复习卡、发一句 AI 提问，在脑子里建立“软件长什么样”的直观画面。",
        "files": [
          "PRODUCT.md",
          "start.bat",
          "backend/app/main.py（只看顶部注释与 /api/health）"
        ],
        "outcome": "达成标志：能用大白话说清前端页面和本地后端是如何连上的。"
      },
      {
        "stage": "STAGE 02",
        "time": "第 1~2 天",
        "title": "零依赖纯函数：先啃最短最干净的积木",
        "goal": "挑不涉及数据库、不连外网的纯函数读：输入一段文本或数字，算出结果就返回。用本学习站的 Lv.1 闯关题（01–04 关）配合左右逐行翻译，消除对代码语法的恐惧。",
        "files": [
          "backend/app/vault/parser.py",
          "backend/app/config.py",
          "backend/app/learn/fsrs.py"
        ],
        "outcome": "达成标志：能看懂 if 判断、循环、字符串切分与边界兜底逻辑。"
      },
      {
        "stage": "STAGE 03",
        "time": "第 3~4 天",
        "title": "单条最短用户链路：串通前后端与存储",
        "goal": "只盯一件事——“点击保存笔记”或“点完闪卡评分”。对照 L2 分步链路图，从前端按钮一路跟到 API 路由、路径安检、原子写盘、SQLite 索引更新，完整走通一条竖切路径。",
        "files": [
          "frontend/js/notes_view.js",
          "backend/app/api/notes.py",
          "backend/app/vault/store.py",
          "backend/tests/test_vault.py"
        ],
        "outcome": "达成标志：清楚一个按钮点下去之后，数据在 5 个文件之间是怎么接力的。"
      },
      {
        "stage": "STAGE 04",
        "time": "第 5 天起",
        "title": "扩展业务域与安全红线：看懂大型工程护栏",
        "goal": "再去读草稿箱审核（drafts.py）、双证据掌握度状态机（graph.py）、SSRF 出网安检门（net_guard.py）、本地模型锁（budget.py）与 AI 权限护栏（permissions.py）。",
        "files": [
          "backend/app/learn/drafts.py",
          "backend/app/graph/graph.py",
          "backend/app/net_guard.py",
          "backend/app/providers/budget.py"
        ],
        "outcome": "达成标志：能看懂为什么公开发行软件要把一半精力花在防呆、防刷与安全边界上。"
      }
    ]
  },
  "architecture": {
    "l1": {
      "nodes": [
        {
          "id": "shells",
          "x": 24,
          "y": 20,
          "w": 672,
          "h": 64,
          "kicker": "LAYER 01 · 运行外壳",
          "title": "多端运行外壳（同一套前端三处复用）",
          "sub": "浏览器 localhost:8765  |  知络 KnowWeave.exe (WebView2)  |  mobile/ (Android Capacitor 6)",
          "analogy": "就像同一本精装书，你可以直接摊在书桌上读（浏览器），也可以装进防尘书套（Windows 桌面壳）或口袋便携本（Android 手机壳）里随身带着看。",
          "plain": "外壳层本身不重复写核心业务逻辑，只负责提供窗口、图标、系统硬件加密密钥库、扫码摄像头或离线启动容器，把真正的界面交给内部的 frontend/ 来画。",
          "inOut": "输入：用户的点击、键盘、触控、窗口操作 → 交给下方「前端工作台层」处理。",
          "dirs": [
            {
              "path": "start.bat",
              "note": "命令行一键启动本地 Uvicorn 服务"
            },
            {
              "path": "backend/native/launcher.cs",
              "note": "Windows 无边框 WebView2 桌面壳"
            },
            {
              "path": "mobile/scripts/sync_web.mjs",
              "note": "把 frontend/ 同步成移动端打包资产"
            }
          ],
          "challenges": []
        },
        {
          "id": "frontend",
          "x": 24,
          "y": 116,
          "w": 672,
          "h": 76,
          "kicker": "LAYER 02 · 用户界面层",
          "title": "零构建原生前端工作台（7 大一级目的地）",
          "sub": "frontend/index.html · css/tokens.css (@layer) · js/main.js · api.js · notes_view.js · chat_view.js · learn_view.js",
          "analogy": "就像餐厅明亮整洁的前台和大厅：负责把菜单排版好看、收客人点单、实时播报菜品进度，并把点单统一打包发给后厨窗口。",
          "plain": "知络前端不依赖复杂的打包编译工具，浏览器原生直接加载 ES Modules。所有与后端通信都统一走 api.js（支持普通 JSON 请求、SSE 流式打字机以及手机端断网离线回退缓存）。",
          "inOut": "向下通过 HTTP JSON / SSE 向「后端安检与路由网关」发请求；向上把结果渲染成纸墨页面、图谱与公式。",
          "dirs": [
            {
              "path": "frontend/js/main.js",
              "note": "启动总控、主题皮肤切换与全局快捷键"
            },
            {
              "path": "frontend/js/api.js",
              "note": "统一 API 客户端、局域网断路器与 SSE 流解析"
            },
            {
              "path": "frontend/js/markdown.js",
              "note": "DOMPurify 安全防 XSS 渲染 + 公式 + 代码高亮"
            },
            {
              "path": "frontend/css/tokens.css",
              "note": "书卷/纸墨/素白 3 套皮肤的颜色与排版变量"
            }
          ],
          "challenges": []
        },
        {
          "id": "gateway",
          "x": 24,
          "y": 224,
          "w": 672,
          "h": 68,
          "kicker": "LAYER 03 · 后端安检与路由网关",
          "title": "FastAPI 入口安全中间件 + 11 大业务 API 路由",
          "sub": "backend/app/main.py (Loopback/Host/CORS 守卫) → backend/app/api/{notes,chat,learn,graph,kb,media,memory,store,sync,harness,system}.py",
          "analogy": "就像大厦一楼的安保闸机 + 前台分诊台：先核验来访者是不是本机或已配对的自家手机，确认无害后，再按门牌号分派到 11 个专业科室。",
          "plain": "所有前端请求都会先经过 main.py 的 _guard_sensitive_local_origins 安检（防恶意网页跨站调用、防 DNS 重绑定），校验通过后由对应 api/*.py 校对输入参数并调用核心引擎。",
          "inOut": "接收前端 HTTP/SSE 请求 → 校验通过后派发到「核心业务引擎层」 → 将结果或标准 ERR_* 错误码返回给前端。",
          "dirs": [
            {
              "path": "backend/app/main.py",
              "note": "FastAPI 实例、生命周期 startup、安全中间件与 11 路由挂载"
            },
            {
              "path": "backend/app/api/notes.py",
              "note": "笔记树、读写、新建、删除与磁盘变更 SSE"
            },
            {
              "path": "backend/app/api/learn.py",
              "note": "FSRS 闪卡、今日计划、题库与统一草稿箱 API"
            },
            {
              "path": "backend/app/api/chat.py",
              "note": "对话流式发送（/send）、分叉与工具审批"
            }
          ],
          "challenges": []
        },
        {
          "id": "domains",
          "x": 24,
          "y": 324,
          "w": 324,
          "h": 116,
          "kicker": "LAYER 04A · 核心业务引擎",
          "title": "六大核心业务模块",
          "sub": "vault/ · learn/ · graph/ · harness/ · media/ · store/",
          "analogy": "就像医院里的六个核心专业科室：笔记库科、复习与草稿箱科、知识网科、AI 导师编排科、网课伴学科、资料商城科，各司其职。",
          "plain": "软件真正值钱的业务逻辑全在这里：Markdown 纯解析与双链维护、FSRS 遗忘算法、草稿箱人工把关、双证据概念掌握度状态机、AI 工具四层权限审批等。",
          "inOut": "接收路由层传来的参数 → 执行核心规则计算 → 通过底座层校验安全后，写入双轨存储层。",
          "dirs": [
            {
              "path": "backend/app/vault/",
              "note": "Markdown 解析、安全存储、私密隔离与监听"
            },
            {
              "path": "backend/app/learn/",
              "note": "FSRS 复习、草稿箱、动态今日主线与习惯卡"
            },
            {
              "path": "backend/app/graph/",
              "note": "Tag 自动构图与双证据掌握度状态机"
            },
            {
              "path": "backend/app/harness/",
              "note": "Agent 对话循环、上下文组装、权限与评测集"
            }
          ],
          "challenges": [
            "c01",
            "c02",
            "c03",
            "c05",
            "c06",
            "c07",
            "c08",
            "c09",
            "c10"
          ]
        },
        {
          "id": "foundation",
          "x": 372,
          "y": 324,
          "w": 324,
          "h": 116,
          "kicker": "LAYER 04B · 安全防线与底座",
          "title": "配置时钟、预算锁、出网安检与加密同步",
          "sub": "config.py · net_guard.py · providers/ · errors.py · sync/ · crash_bundle.py",
          "analogy": "就像大楼的水电总闸、消防报警器和保安室：统一校准全楼时钟、控制电费预算红线、检查进出快递防止夹带危险品。",
          "plain": "为所有业务模块提供不可绕过的统一护栏：按用户切日时间算逻辑日、Fail-Closed SSRF 出网拦截、双轨预算与本地模型禁用锁、跨端 AEAD 加密信封，以及 5 类脱敏故障诊断包。",
          "inOut": "被核心业务模块调用，统一把关对外网络、大模型调用、密钥读取与错误格式化。",
          "dirs": [
            {
              "path": "backend/app/config.py",
              "note": "Pydantic 单一配置真值、logical_today() 与测试隔离"
            },
            {
              "path": "backend/app/net_guard.py",
              "note": "Fail-Closed SSRF 拦截与纯断网模式总闸"
            },
            {
              "path": "backend/app/providers/budget.py",
              "note": "包月/按量双轨预算与后台本地模型禁用锁"
            },
            {
              "path": "backend/app/crash_bundle.py",
              "note": "脱敏故障包构建器（零后台静默上传）"
            }
          ],
          "challenges": [
            "c04",
            "c11",
            "c12"
          ]
        },
        {
          "id": "storage",
          "x": 24,
          "y": 472,
          "w": 672,
          "h": 74,
          "kicker": "LAYER 05 · 双轨持久化存储（被 .gitignore 严密隔离）",
          "title": "硬盘 Markdown 笔记库（唯一真值） + SQLite WAL 数据库（可重建索引与状态）",
          "sub": "vault/*.md (Obsidian 兼容，原子写入)   +   data/kw.sqlite (FTS5 全文索引 · concepts · review_cards · study_drafts · sessions)",
          "analogy": "就像图书馆的“纸质原版藏书室 + 电脑检索目录”：笔记原文永远是你硬盘上打开就能读的 .md 文件，SQLite 既当高速检字目录，又存复习进度、草稿箱和对话记录。",
          "plain": "即使某天把 SQLite 里的笔记索引删掉，重启后扫描硬盘上的 .md 也能无损重建；而任何重要数据目录都通过 .gitignore 排除在 Git 之外，并由 KW_TESTING=1 在测试时强制隔离开。",
          "inOut": "只接受 vault/store.py 与 db.py 的受控读写（含原子替换与事务保护）。",
          "dirs": [
            {
              "path": "backend/app/db.py",
              "note": "SQLite WAL 连接、PRAGMA user_version 迁移与事务"
            },
            {
              "path": "backend/app/vault/store.py",
              "note": "Markdown 原子读写、增量扫描与 FTS5 索引同步"
            },
            {
              "path": ".gitignore",
              "note": "将运行期 data/、vault/ 与密钥挡在代码仓库外"
            }
          ],
          "challenges": [
            "c06",
            "c07",
            "c08"
          ]
        }
      ]
    },
    "l2": [
      {
        "id": "startup",
        "title": "场景 1：双击启动并打开首页",
        "subtitle": "从运行 start.bat 到浏览器画出 7 大工作台的 5 步接力",
        "steps": [
          {
            "num": "01",
            "short": "启动服务",
            "file": "start.bat",
            "fn": "uvicorn app.main:app --host 127.0.0.1 --port 8765",
            "what": "使用项目专属虚拟环境 backend/.venv 启动本地后端服务器，并明确只绑定本机回环地址 127.0.0.1:8765，外网陌生人连不进来。",
            "handoff": "启动参数：\n  Python: backend/.venv/Scripts/python.exe\n  入口对象: app.main:app\n  监听地址: http://127.0.0.1:8765",
            "challengeId": null
          },
          {
            "num": "02",
            "short": "挂载与安检",
            "file": "backend/app/main.py",
            "fn": "lifespan() + ROUTERS 挂载 + _guard_sensitive_local_origins()",
            "what": "FastAPI 装载全部 11 个业务路由模块，挂载 /assets 前端静态文件目录，安装 Host/Origin 安全守卫，并拉起生命周期里的 startup()、mDNS 发现和笔记文件监听器。",
            "handoff": "已就绪路由清单（11 域）：\n  system, notes, kb, graph, learn, memory,\n  chat, harness, sync, media, store",
            "challengeId": null
          },
          {
            "num": "03",
            "short": "数据库自检",
            "file": "backend/app/db.py",
            "fn": "conn() → apply_migrations()",
            "what": "打开 kw.sqlite 并切到高性能 WAL 模式，检查 PRAGMA user_version 版本号；若是新库或旧版库，在事务内安全升级表结构并跑一次 PRAGMA quick_check 验证文件完好无损。",
            "handoff": "数据库状态：\n  mode = WAL (防锁表)\n  schema_version = 最新版本\n  integrity = \"ok\"",
            "challengeId": null
          },
          {
            "num": "04",
            "short": "扫描笔记索引",
            "file": "backend/app/vault/store.py",
            "fn": "on_startup() → scan()",
            "what": "遍历硬盘笔记库里的 .md 文件（自动跳过 .obsidian 等隐藏目录和越界符号链接），把标题、标签、双链同步进 SQLite 索引表，同时把 _private 等隔离目录排除在 AI 检索之外。",
            "handoff": "扫描摘要：\n  { added: 新增篇数, updated: 变更篇数,\n    removed: 清理篇数, skipped_private: 已隔离 }",
            "challengeId": "c08"
          },
          {
            "num": "05",
            "short": "前端渲染首屏",
            "file": "frontend/js/main.js",
            "fn": "KnowWeaveApp.boot()",
            "what": "浏览器打开 http://127.0.0.1:8765/ 后，先跑两连崩启动保护（boot_guard），再请求 GET /api/system/preferences 拉取皮肤、语种与外观偏好，最后渲染 7 大一级目的地。",
            "handoff": "首屏拉取：\n  GET /api/system/preferences → 皮肤 atelier + 浅色 + zh-CN\n  初始化视图 → 今日 / 对话 / 笔记 / 知识网 / 练习 / 网课 / 设置",
            "challengeId": null
          }
        ]
      },
      {
        "id": "note-save",
        "title": "场景 2：新建并保存一篇带 #Tag 的笔记",
        "subtitle": "从你在编辑器点“保存”到安全落盘并自动点亮知识网节点",
        "steps": [
          {
            "num": "01",
            "short": "前端发请求",
            "file": "frontend/js/notes_view.js",
            "fn": "NotesController → api.post('/api/notes/create') / api.put('/api/notes/write')",
            "what": "你输入标题（例如“傅里叶级数”）和含 #数学/傅里叶级数 标签的正文后点击保存。前端先把未保存内容记入本地防丢快照，再通过 api.js 发出 JSON 请求。",
            "handoff": "HTTP 请求体 (JSON)：\n  POST /api/notes/create\n  {\n    \"title\": \"傅里叶级数\",\n    \"body\": \"核心思想... #数学/傅里叶级数\",\n    \"folder\": \"数学\"\n  }",
            "challengeId": null
          },
          {
            "num": "02",
            "short": "路由校验收单",
            "file": "backend/app/api/notes.py",
            "fn": "create() / write() + _call()",
            "what": "路由层先用 Pydantic 模型（CreateIn / WriteIn）核对字段类型是否正确，再把活交给 store 层，并用 _call() 兜住所有异常，翻译成前端可双语显示的 ERR_* 错误码。",
            "handoff": "校验通过的入参 → 调用：\n  store.create_note(title, body, folder, frontmatter)\n  异常兜底：ValueError → HTTP 400 + ERR_*",
            "challengeId": null
          },
          {
            "num": "03",
            "short": "路径安检与原子写",
            "file": "backend/app/vault/store.py",
            "fn": "sanitize_filename() → _norm_rel() → _atomic_write()",
            "what": "先洗掉标题里的问号/保留字，再做 8 重路径防穿越安检（绝不许写到笔记库外面），最后先写同目录隐藏临时文件 .kw-*.tmp 再原子替换成正式 .md，断电也不会写坏旧文件。",
            "handoff": "磁盘落盘产物：\n  相对路径: \"数学/傅里叶级数.md\"\n  写入方式: .kw-xxxx.tmp → os.replace() 原子换名",
            "challengeId": "c07"
          },
          {
            "num": "04",
            "short": "纯函数拆解笔记",
            "file": "backend/app/vault/parser.py",
            "fn": "parse_markdown() → split_frontmatter() + split_link_inner()",
            "what": "把刚落盘的文本交给零依赖纯函数解析器：切开顶部 YAML 属性头、跳过代码块、提取全部 #标签、标题大纲和 [[双链]]，更新 SQLite 的 notes、note_links 与全文搜索索引。",
            "handoff": "解析结果字典：\n  { title: \"傅里叶级数\",\n    tags: [\"数学/傅里叶级数\"],\n    links: [...], headings: [...] }",
            "challengeId": "c01"
          },
          {
            "num": "05",
            "short": "自动织入知识网",
            "file": "backend/app/graph/auto_link.py",
            "fn": "sync_note_to_graph() + _emit_note_written_event()",
            "what": "过滤掉 #待办、#草稿 等流程元标签，把真正的知识标签 #数学/傅里叶级数 同步为知识网概念节点并建立多对多绑定，同时记录一条 note_written 行为事件（单边仍受 0.72 封顶保护）。",
            "handoff": "知识网更新：\n  概念节点: \"傅里叶级数\" (学科: 数学)\n  绑定关系: concept_notes 写入\n  行为事件: note_written → 返回完整笔记 JSON 给前端",
            "challengeId": "c10"
          }
        ]
      },
      {
        "id": "flashcard-review",
        "title": "场景 3：背完一张复习闪卡并更新今日进度",
        "subtitle": "点击“良好”之后，科学遗忘曲线、知识网掌握度与今日主线如何三方联动",
        "steps": [
          {
            "num": "01",
            "short": "用户点击评分",
            "file": "frontend/js/learn_view.js",
            "fn": "api.post('/api/learn/cards/' + card.id + '/review', { rating })",
            "what": "你在复习卡界面回想完答案、翻面核对后，点击 4 档评分之一（1 重来 / 2 困难 / 3 良好 / 4 简单），前端把卡片 ID 和数字评分发给后端。",
            "handoff": "HTTP 请求：\n  POST /api/learn/cards/a1b2c3d4e5f6/review\n  Body: { \"rating\": 3 }   # 3 = Good（良好）",
            "challengeId": null
          },
          {
            "num": "02",
            "short": "学习路由接单",
            "file": "backend/app/api/learn.py",
            "fn": "card_review(card_id, body)",
            "what": "接收评分请求后，依次编排三件事：让 FSRS 算下次复习时间、把主动回忆结果回灌到学习者信号与知识网、最后刷新今日主线进度。",
            "handoff": "三段串联调度：\n  1) fsrs.review(card_id, 3)\n  2) learner.record_signal('recall_good', concept_id)\n  3) daily_plan.sync_plan_after_card_review()",
            "challengeId": null
          },
          {
            "num": "03",
            "short": "FSRS 算下次间隔",
            "file": "backend/app/learn/fsrs.py",
            "fn": "forgetting_curve() → next_interval() → _schedule() → review()",
            "what": "根据距上次复习的天数算出遗忘概率 R，再算出新的记忆稳定度 S 和下次间隔天数（强制保证 Hard < Good < Easy 严格递增），把新到期时间写进 review_cards 并留一条 review_logs。",
            "handoff": "FSRS 计算输出：\n  stability: 3.71 → 11.42 天\n  scheduled_days: 11 天后到期\n  state: \"review\"",
            "challengeId": "c05"
          },
          {
            "num": "04",
            "short": "推进概念掌握度",
            "file": "backend/app/graph/graph.py",
            "fn": "_apply_mastery_transition()",
            "what": "卡片主动回忆成功属于“主动验证证据”（card_recalled）。如果该概念同时已有笔记沉淀且无未还清错题债，系统即可突破 0.72 封顶，正式自动晋升为 mastered（已掌握）。",
            "handoff": "状态机转移：\n  事件: card_recalled (主动回忆证据)\n  双证据满足? 是 → mastery 升至 >= 0.85, status = \"mastered\"",
            "challengeId": "c10"
          },
          {
            "num": "05",
            "short": "按切日点刷新今日",
            "file": "backend/app/config.py + backend/app/learn/daily_plan.py",
            "fn": "logical_today() → sync_plan_after_card_review()",
            "what": "按你设置的切日时间（rollover_hour，比如 00:00 或 04:00）统计“逻辑今天”已完成的复习总数，把更新后的卡片与今日计划进度条一并返回给前端立即刷新界面。",
            "handoff": "返回给前端的 JSON：\n  { ...card,\n    \"today_reviews\": 12,\n    \"plan_progress\": { \"done\": 3, \"total\": 5 } }",
            "challengeId": "c04"
          }
        ]
      },
      {
        "id": "ai-chat",
        "title": "场景 4：向 AI 导师提问并把总结存进草稿箱",
        "subtitle": "一次对话背后如何串起流式推送、隐私隔离、预算安全锁与草稿箱人工验货",
        "steps": [
          {
            "num": "01",
            "short": "开启 SSE 流对话",
            "file": "frontend/js/chat_view.js + frontend/js/api.js",
            "fn": "streamTurn() → api.streamSSE('/api/chat/sessions/{sid}/send')",
            "what": "你在对话框按下发送，前端不干等整段回答，而是用 streamSSE 建立一条流式接收通道，边收后端吐出的字块边实时渲染公式与分步白板。",
            "handoff": "HTTP SSE 流式请求：\n  POST /api/chat/sessions/{sid}/send\n  Body: { \"content\": \"请讲透傅里叶级数直觉\", \"skills\": [...] }",
            "challengeId": null
          },
          {
            "num": "02",
            "short": "组装安全上下文",
            "file": "backend/app/api/chat.py + backend/app/harness/agent.py",
            "fn": "send() → agent.run_turn() → ctxeng.build()",
            "what": "后端把你的问题、学习者习惯卡、参考库 RAG 引文、历史摘要组装进提示词——全程自动调用 store.is_isolated_path() 跳过 _private 私密笔记，绝不把私人日记塞给大模型。",
            "handoff": "发给大模型的上下文：\n  [系统指令 + 习惯卡] + [公开笔记/RAG 引文] + [历史消息]\n  隔离保证：_private/* 与 .conflict-* 零混入",
            "challengeId": "c08"
          },
          {
            "num": "03",
            "short": "预算锁与出网安检",
            "file": "backend/app/providers/budget.py + backend/app/net_guard.py",
            "fn": "check_local_model_lock() + validate_outbound_url_detail()",
            "what": "真正发请求前必须连过两道闸门：第一道核验双轨预算且锁死未选中的本地模型（防后台偷跑吃满内存）；第二道检查纯断网开关和目标 URL（Fail-Closed 防 SSRF）。",
            "handoff": "安全放行校验：\n  1) 本地模型锁: 仅用户显式选中才放行\n  2) 纯断网锁: 关闭\n  3) SSRF 检查: 公网 HTTPS 合法 → 放行调用模型",
            "challengeId": "c11"
          },
          {
            "num": "04",
            "short": "工具调用硬墙审批",
            "file": "backend/app/harness/permissions.py",
            "fn": "check_sensitive_path_detail()",
            "what": "如果 AI 在思考过程中想调用工具读取或修改项目代码文件，必须先过四层权限引擎：任何触碰 .env、.git、.ssh 或私钥的路径会被不可绕过的安全硬墙直接拒死。",
            "handoff": "权限评估结果：\n  .env / .git / secrets.dpapi → 永久 DENY\n  普通学习工具 → 按用户设置的 allow / ask 策略执行",
            "challengeId": "c12"
          },
          {
            "num": "05",
            "short": "先进草稿箱再入库",
            "file": "backend/app/learn/drafts.py",
            "fn": "create_draft() →（用户预览确认）→ commit_draft()",
            "what": "对话结束后你想让 AI 整理成笔记或闪卡：系统绝不静默覆盖你的正式笔记库，而是先存进 study_drafts 草稿箱，等你点开预览修改并点击“确认入库”后，才按类型分派正式写入。",
            "handoff": "草稿箱状态机：\n  AI 生成 → status = \"pending\" (暂存 study_drafts)\n  用户确认 → commit_draft() → status = \"committed\" + 写入正式库",
            "challengeId": "c09"
          }
        ]
      }
    ],
    "l3": [
      {
        "id": "parser",
        "title": "模块 A：Markdown 纯函数解析器",
        "file": "backend/app/vault/parser.py",
        "summary": "全仓库最适合新人第一天拆解的模块：600 行纯文字逻辑，零数据库、零网络、零磁盘读写，像一条干净的零件流水线，把一篇纯文本 Markdown 拆解成结构化数据。",
        "blocks": [
          {
            "id": "p1",
            "name": "split_frontmatter()",
            "lines": "L54–L69",
            "role": "入口第 1 棒：剥离属性头",
            "input": "原始笔记全文字符串 text",
            "output": "(yaml 文本或 None, 正文文本, 正文起始行号)",
            "explain": "先统一换行符和去掉 BOM 隐形字符，判断首行是不是 ---，把顶部属性区和正文干净切开，同时记下正文偏移行号，保证后面编辑器跳转行号不错位。",
            "challengeId": "c01"
          },
          {
            "id": "p2",
            "name": "parse_yaml()",
            "lines": "L73–L84",
            "role": "第 2 棒：解析 YAML 属性",
            "input": "切出来的 yaml_text",
            "output": "键值对字典 dict（解析失败也安全返回 {}，永不崩溃）",
            "explain": "自实现的轻量 YAML 子集解析器，支持标题、标签列表、别名和嵌套字典；就算用户手滑把 YAML 写错语法，也稳妥返回空字典绝不让整篇笔记打不开。",
            "challengeId": null
          },
          {
            "id": "p3",
            "name": "content_lines()",
            "lines": "L445–L471",
            "role": "第 3 棒：屏蔽代码块与注释",
            "input": "全文 text",
            "output": "逐行产出 (1起始行号, 字符偏移, 屏蔽后的行, 原始行)",
            "explain": "跳过 frontmatter 和 ``` 代码块，并把行内代码 `...` 和 %%注释%% 替换成等长空格——这样代码里写的 #include 或 [[示例]] 绝不会被误认成笔记标签或双链，而且字符位置丝毫不偏！",
            "challengeId": null
          },
          {
            "id": "p4",
            "name": "split_link_inner()",
            "lines": "L474–L497",
            "role": "第 4 棒：拆解 [[双链]] 内部",
            "input": "方括号里的字符串（如 \"微积分#泰勒|展开\"）",
            "output": "(目标名, 锚点, 别名, 目标起始下标, 目标结束下标)",
            "explain": "兼容表格里的转义竖线 \\|、标题锚点 # 和块引用 ^，顺带精确算出目标名在原字符串里的位置，方便笔记重命名时精准原地替换。",
            "challengeId": "c02"
          },
          {
            "id": "p5",
            "name": "parse_markdown()",
            "lines": "L563–L631",
            "role": "总装终点：汇总结构化笔记",
            "input": "笔记文本 text + 相对路径 path",
            "output": "{frontmatter, body, title, tags, aliases, headings, links, blocks}",
            "explain": "把上面 4 块积木拼在一起：合并 frontmatter 标签与正文标签、去重、按优先级决定最终标题（属性标题 > 文件名 > 一级标题 > 未命名），交给 store.py 建立索引。",
            "challengeId": null
          }
        ]
      },
      {
        "id": "fsrs",
        "title": "模块 B：FSRS-4.5 科学复习引擎",
        "file": "backend/app/learn/fsrs.py",
        "summary": "把“大脑何时快忘掉一张卡片”的认知科学公式拆成 5 块小积木：前面 3 块是纯数学公式，第 4 块负责把 4 种评分排成递增方案，最后 1 块写回数据库。",
        "blocks": [
          {
            "id": "f1",
            "name": "forgetting_curve()",
            "lines": "L69–L73",
            "role": "第 1 棒：算此刻还记得多少",
            "input": "距上次复习天数 elapsed_days、当前稳定度 stability",
            "output": "记忆可提取概率 R（0.0 ~ 1.0）",
            "explain": "套用幂律遗忘曲线公式算出你现在大概有多大概率还记得这张卡；同时防住稳定度 <= 0 除零和系统时钟回拨导致的负天数。",
            "challengeId": "c05"
          },
          {
            "id": "f2",
            "name": "next_recall_stability() / next_forget_stability()",
            "lines": "L89–L97",
            "role": "第 2 棒：更新记忆稳定度 S",
            "input": "当前难度 D、旧稳定度 S、提取率 R、用户评分",
            "output": "更新后的新稳定度 S'",
            "explain": "回忆成功时，根据难度和“快忘掉时回想起来更巩固”的规律拉长稳定度；若点了重来（遗忘），则按遗忘公式缩回稳定度且绝不超过遗忘前的 S。",
            "challengeId": null
          },
          {
            "id": "f3",
            "name": "next_interval()",
            "lines": "L100–L105",
            "role": "第 3 棒：稳定度换算间隔天数",
            "input": "新稳定度 stability、目标保持率 retention（默认 0.9）",
            "output": "下次复习间隔整数天数（1 ~ 36500 天）",
            "explain": "已知目标保持率（比如希望在还剩 90% 概率记得时恰好复习），反解遗忘曲线得出间隔天数，并严格截断在 1 天到 100 年之间。",
            "challengeId": "c05"
          },
          {
            "id": "f4",
            "name": "_schedule()",
            "lines": "L157–L194",
            "role": "第 4 棒：推演 4 档按钮排期",
            "input": "当前卡片记录 card + 当前 UTC 时间 now",
            "output": "4 种评分（1 重来 / 2 困难 / 3 良好 / 4 简单）各自的新状态与到期日",
            "explain": "一次算出 4 个按钮的结果供前端预览，并做关键的“单调递增校准”（good = max(good, hard + 1)），避免出现点“简单”比点“良好”间隔还短的怪事。",
            "challengeId": null
          },
          {
            "id": "f5",
            "name": "review()",
            "lines": "L206–L235",
            "role": "第 5 棒：落库更新与记复习日志",
            "input": "卡片 ID card_id、评分 rating (1..4)",
            "output": "更新后的完整卡片字典",
            "explain": "校验评分合法、查找卡片、调用 _schedule() 拿结果，在同一数据库事务里更新 review_cards 表并向 review_logs 表追加一条历史记录。",
            "challengeId": null
          }
        ]
      },
      {
        "id": "store",
        "title": "模块 C：笔记安全读写与隐私隔离网关",
        "file": "backend/app/vault/store.py",
        "summary": "把用户敲下的文字变成硬盘上安全可靠的 .md 文件，绝不只有 open().write() 一行那么简单！这里展示了知络保护本地文件主权的 5 层防线。",
        "blocks": [
          {
            "id": "s1",
            "name": "sanitize_filename()",
            "lines": "L625–L634",
            "role": "第 1 棒：清洗合法文件名",
            "input": "用户输入的任意标题（可能含 ? * / CON 等）",
            "output": "跨系统安全的文件名（不含 .md 后缀）",
            "explain": "把操作系统和双链语法不允许的字符替换为空格、限制 120 字符长度、空串兜底为“未命名”，并避开 Windows 保留设备名 CON / NUL。",
            "challengeId": "c03"
          },
          {
            "id": "s2",
            "name": "_norm_rel()",
            "lines": "L82–L125",
            "role": "第 2 棒：8 重路径防穿越安检",
            "input": "外部传入的相对路径字符串",
            "output": "规范化且保证位于笔记库内部的 POSIX 相对路径",
            "explain": "逐层拦断空字节、绝对路径、盘符、.. 向上穿越、隐藏目录和越界符号链接，是守住本地文件系统的第一道铁门。",
            "challengeId": "c06"
          },
          {
            "id": "s3",
            "name": "_atomic_write()",
            "lines": "L227–L240",
            "role": "第 3 棒：临时文件原子替换落盘",
            "input": "目标路径 full + UTF-8 字节流 data",
            "output": "无返回值（确保要么全新完好、要么旧文件毫发无损）",
            "explain": "先在同一目录创建以点开头的临时文件 .kw-*.tmp 写完内容，再一步 os.replace() 原子换名；中途出异常自动清理残余临时文件。",
            "challengeId": "c07"
          },
          {
            "id": "s4",
            "name": "write_note()",
            "lines": "L591–L622",
            "role": "第 4 棒：写盘 + 通知监听 + 刷新索引",
            "input": "路径 path + 正文/frontmatter",
            "output": "最新解析后的完整笔记字典",
            "explain": "把前面 3 块串起来：先告诉文件监听器“这次是我自己写的，别误报外部冲突”，再原子写盘、重建 SQLite 索引并重算受影响的双链。",
            "challengeId": null
          },
          {
            "id": "s5",
            "name": "is_private_path() / is_isolated_path()",
            "lines": "L1354–L1381",
            "role": "第 5 棒：私密与冲突文件隔离墙",
            "input": "笔记相对路径 rel_path",
            "output": "True（应隔离）/ False（可参与检索与 AI 上下文）",
            "explain": "统一挡住同步冲突副本（.conflict-）、内部记忆/收件箱目录（_memories/_inbox）以及开启保护的私密目录（默认 _private/），守护用户隐私底线。",
            "challengeId": "c08"
          }
        ]
      }
    ]
  },
  "challenges": [
    {
      "id": "c01",
      "num": "01",
      "level": 1,
      "levelLabel": "Lv.1 纯函数入门",
      "title": "剥离笔记顶部的 YAML 属性头",
      "fnName": "split_frontmatter()",
      "file": "backend/app/vault/parser.py",
      "lineRange": "L54–L69",
      "what": "输入一篇完整的 {{term:markdown-fm|Markdown}} 笔记全文，检查开头有没有夹在两行 `---` 之间的 YAML 属性块，把它和正文干干净净拆成两部分，顺带算出正文从第几行开始。",
      "userNeed": "用户在笔记顶部写标签、别名和学习状态（Obsidian 兼容格式）时，界面需要把属性单独展示在信息条里，正文区只清爽显示文章本身，且点击大纲跳转行号必须完全准确。",
      "faultIfMissing": "打开任何带属性的笔记，正文开头都会露出一大坨 `--- tags: [数学] ---` 的机器代码；而且因为没算上属性块占的行数，编辑器跳转大纲标题时会全篇错位好几行！",
      "inputDesc": "text: str — 笔记完整文本（可能来自 Windows 或 macOS，可能有也可能没有属性头）。",
      "outputDesc": "(yaml文本或 None, 正文文本, 正文起始0起始行号) — 例如拆出属性块占了 4 行，就返回正文从第 4 行起。",
      "pitfalls": [
        {
          "key": "A",
          "text": "Windows 换行符与隐形 BOM 头：Windows 记事本存的文件常带 `\\r\\n` 换行和开头看不见的 `\\ufeff`（UTF-8 BOM），不先清理就会让第一行看似是 `---` 却怎么也匹配不上。"
        },
        {
          "key": "B",
          "text": "正文中途的分割线误判：Markdown 正文里经常用 `---` 画水平分割线，但属性头只能出现在**全篇第 1 行**，不能在文章中间胡乱切开。"
        },
        {
          "key": "C",
          "text": "有头无尾的残缺标记：如果用户第一行写了 `---` 但后面忘了写闭合的 `---`（或 YAML 合法结束符 `...`），绝不能把整篇笔记吞没，必须安全当成“没有属性头”原样返回。"
        }
      ],
      "hints": [
        "先把输入文本统一成同一种换行符（`\\n`），并检查开头有没有隐形的 `\\ufeff`；如果第 0 行去掉右边空格后不是 `---`，直接结束并返回 `(None, 全文, 0)`。",
        "确认第 0 行是 `---` 后，从第 1 行往后逐行找第一个等于 `---` 或 `...` 的闭合行 `j`：第 `1` 到 `j-1` 行拼起来就是 YAML，第 `j+1` 行往后就是正文，正文起始行号正好是 `j + 1`；若找到末尾都没闭合，退回 `(None, 全文, 0)`。"
      ],
      "lines": [
        {
          "ln": 54,
          "code": "def split_frontmatter(text: str) -> tuple[str | None, str, int]:",
          "explain": "定义函数：接收一段笔记文本 text，承诺返回三样东西——YAML 字符串（或 None）、正文字符串、正文起始行号。",
          "pitfall": null
        },
        {
          "ln": 55,
          "code": "    \"\"\"切分 frontmatter。",
          "explain": "文档说明：用一句话标明函数用途。",
          "pitfall": null
        },
        {
          "ln": 56,
          "code": "",
          "explain": "（空行，让文档注释更易读）",
          "pitfall": null
        },
        {
          "ln": 57,
          "code": "    返回 ``(yaml 文本或 None, 正文, 正文起始的 0 起始行号)``。frontmatter 必须从第一行 ``---`` 开始，",
          "explain": "说明返回值格式以及规则：属性头必须从第 1 行 --- 起步。",
          "pitfall": null
        },
        {
          "ln": 58,
          "code": "    以单独一行 ``---`` 或 ``...`` 结束；没有闭合标记时视为没有 frontmatter。",
          "explain": "说明闭合标记可以是 --- 或 ...；找不到闭合就视为没有属性头。",
          "pitfall": null
        },
        {
          "ln": 59,
          "code": "    \"\"\"",
          "explain": "文档说明结束。",
          "pitfall": null
        },
        {
          "ln": 60,
          "code": "    t = (text or \"\").replace(\"\\r\\n\", \"\\n\")",
          "explain": "先兜底处理空值（text or \"\"），再把 Windows 的 \\r\\n 全部统一成 \\n，避免行尾多出回车符导致比对失败。",
          "pitfall": "A"
        },
        {
          "ln": 61,
          "code": "    if t.startswith(\"\\ufeff\"):",
          "explain": "检查文本开头是不是藏着看不见的 UTF-8 BOM 字节标记（\\ufeff）。",
          "pitfall": "A"
        },
        {
          "ln": 62,
          "code": "        t = t[1:]",
          "explain": "如果有 BOM，就切掉第 0 个字符，防止它粘在 --- 前面变成 \"\\ufeff---\" 而识别失败。",
          "pitfall": "A"
        },
        {
          "ln": 63,
          "code": "    lines = t.split(\"\\n\")",
          "explain": "按换行符把整篇笔记切成“行列表”，方便逐行检查。",
          "pitfall": null
        },
        {
          "ln": 64,
          "code": "    if not lines or lines[0].rstrip() != \"---\":",
          "explain": "检查列表是否为空，或者第 0 行去掉右侧空白后是不是严格等于 \"---\"（只认第 1 行，避免误切正文分割线）。",
          "pitfall": "B"
        },
        {
          "ln": 65,
          "code": "        return None, t, 0",
          "explain": "只要第 1 行不是 ---，说明没有属性头：直接返回 (None, 原文, 正文从第 0 行开始)。",
          "pitfall": "B"
        },
        {
          "ln": 66,
          "code": "    for j in range(1, len(lines)):",
          "explain": "从第 1 行（索引 1）开始往后逐行扫描，寻找闭合标记。",
          "pitfall": null
        },
        {
          "ln": 67,
          "code": "        if lines[j].rstrip() in (\"---\", \"...\"):",
          "explain": "只要某一行去掉右侧空白后等于 \"---\" 或 YAML 规范允许的 \"...\"，就找到了结束位置 j。",
          "pitfall": "C"
        },
        {
          "ln": 68,
          "code": "            return \"\\n\".join(lines[1:j]), \"\\n\".join(lines[j + 1:]), j + 1",
          "explain": "切出 1..j-1 行拼成 YAML，把 j+1 之后拼成正文，并把正文起始行号 j+1 一并返回。",
          "pitfall": null
        },
        {
          "ln": 69,
          "code": "    return None, t, 0",
          "explain": "如果循环走到最后一行都没找到闭合标记，宁可当普通正文原样返回，绝不丢掉用户的任何内容。",
          "pitfall": "C"
        }
      ],
      "testFile": "backend/tests/test_vault.py",
      "testNames": "test_parse_markdown_features",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_vault.py -k test_parse_markdown_features -q"
    },
    {
      "id": "c02",
      "num": "02",
      "level": 1,
      "levelLabel": "Lv.1 纯函数入门",
      "title": "拆解 [[双链]] 括号里的目标、锚点与别名",
      "fnName": "split_link_inner()",
      "file": "backend/app/vault/parser.py",
      "lineRange": "L474–L497",
      "what": "给它一段 {{term:wikilink|双链}} 括号里的文字（比如 `微积分#泰勒展开|泰勒公式` 或 `电路^block1`），精准拆出“目标笔记名、标题/块锚点、显示别名”，以及目标名在字符串中的起止下标。",
      "userNeed": "用户在笔记里用 Obsidian 风格双链串联知识、点击直接跳到某篇笔记的指定小节，并在重命名笔记时自动把全库指向它的双链无缝更新。",
      "faultIfMissing": "带 `#小节` 或 `|别名` 的双链全部跳不准；放在 Markdown 表格里的 `[[笔记\\|别名]]` 会把反斜杠错当文件名；重命名笔记时也无法只改目标名而保留用户写的别名和空格。",
      "inputDesc": "inner: str — 去掉外层 `[[` 和 `]]` 之后的内部字符串，如 `\" 数学/线性代数 #特征值 | 特征值笔记 \"`。",
      "outputDesc": "(target, anchor, alias, target_start, target_end) — 拆好的 3 段语义信息 + 目标在 inner 里的精确起止下标。",
      "pitfalls": [
        {
          "key": "A",
          "text": "Markdown 表格里的转义竖线 `\\|`：在表格单元格里直接写 `|` 会把表格劈成两列，所以用户必须写成 `[[目标\\|别名]]`；拆别名时必须顺手把 `|` 前面那个 `\\` 吃掉，否则目标名末尾会多一个反斜杠。"
        },
        {
          "key": "B",
          "text": "标题锚点 `#` 与块引用 `^` 的先后关系：既有 `目标#标题`、也有 `目标^块id`，还有 `目标#^块id`。谁先出现谁作数，而且纯 `目标^id` 时需要统一补上前导 `^` 让调用方一眼区分标题和块。"
        },
        {
          "key": "C",
          "text": "重命名时保原格式偏移：用户可能在括号里打了空格（如 `[[  傅里叶 | 简称]]`），去掉空格拿净目标名 `target` 之后，还得算出前导空格数 `lead`，才能精准定位原文本的替换范围。"
        }
      ],
      "hints": [
        "按由外到内的顺序切：先找竖线 `|` 把右边的别名切走（记得检查 `|` 前一位是不是反斜杠 `\\`），剩下左边部分 `head` 再去找 `#` 和 `^`。",
        "得到未去空格的 `tgt_raw` 后，用 `len(tgt_raw) - len(tgt_raw.lstrip())` 就能巧妙算出目标文字左边有多少个空格，也就是 `target_start`！"
      ],
      "lines": [
        {
          "ln": 474,
          "code": "def split_link_inner(inner: str) -> tuple[str, str | None, str | None, int, int]:",
          "explain": "定义纯函数：输入双链内部字符串 inner，返回 (目标, 锚点, 别名, 目标起点, 目标终点) 五元组。",
          "pitfall": null
        },
        {
          "ln": 475,
          "code": "    \"\"\"拆分 ``[[...]]`` 内部文本。",
          "explain": "文档注释：说明函数用于拆分 [[...]] 内部文本。",
          "pitfall": null
        },
        {
          "ln": 476,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 477,
          "code": "    返回 ``(target, anchor, alias, target_start, target_end)``；target_start/end 为 target 在 inner 中的偏移。",
          "explain": "解释 5 个返回值的含义与偏移量基准。",
          "pitfall": null
        },
        {
          "ln": 478,
          "code": "    anchor：标题锚点为 ``\"标题\"``，块引用统一为 ``\"^块id\"``（兼容 ``目标^id`` 与 ``目标#^id``）。",
          "explain": "约定锚点格式：标题不带前缀，块引用统一以 ^ 开头。",
          "pitfall": null
        },
        {
          "ln": 479,
          "code": "    \"\"\"",
          "explain": "文档注释结束。",
          "pitfall": null
        },
        {
          "ln": 480,
          "code": "    pipe = inner.find(\"|\")",
          "explain": "先在整串里找第一个竖线 | 的下标位置（找不到会返回 -1）。",
          "pitfall": null
        },
        {
          "ln": 481,
          "code": "    if pipe >= 0:",
          "explain": "如果找到了竖线 |，说明用户写了显示别名。",
          "pitfall": null
        },
        {
          "ln": 482,
          "code": "        alias: str | None = inner[pipe + 1:].strip() or None",
          "explain": "取竖线后面的文本去掉两端空白作为 alias；若竖线后是空的就归一化成 None。",
          "pitfall": null
        },
        {
          "ln": 483,
          "code": "        head_end = pipe - 1 if pipe > 0 and inner[pipe - 1] == \"\\\\\" else pipe",
          "explain": "关键细节：如果竖线紧前面是反斜杠 \\（表格转义写法 \\|），把切点再往前退 1 位，把反斜杠排除出目标名！",
          "pitfall": "A"
        },
        {
          "ln": 484,
          "code": "        head = inner[:head_end]",
          "explain": "截取竖线（或 \\|）左边的部分作为 head，供下一步继续拆锚点。",
          "pitfall": "A"
        },
        {
          "ln": 485,
          "code": "    else:",
          "explain": "如果没找到竖线 |，走这个分支。",
          "pitfall": null
        },
        {
          "ln": 486,
          "code": "        alias = None",
          "explain": "没有别名，置为 None。",
          "pitfall": null
        },
        {
          "ln": 487,
          "code": "        head = inner",
          "explain": "整段 inner 都是待拆锚点的 head。",
          "pitfall": null
        },
        {
          "ln": 488,
          "code": "    i_hash, i_caret = head.find(\"#\"), head.find(\"^\")",
          "explain": "分别查找标题分隔符 # 和块引用分隔符 ^ 在 head 中的位置。",
          "pitfall": "B"
        },
        {
          "ln": 489,
          "code": "    if i_hash >= 0 and (i_caret < 0 or i_hash < i_caret):",
          "explain": "如果存在 #，且（没有 ^ 或者 # 出现在 ^ 前面），说明按 # 来切分（兼容 目标#标题 和 目标#^块id）。",
          "pitfall": "B"
        },
        {
          "ln": 490,
          "code": "        tgt_raw, anchor = head[:i_hash], (head[i_hash + 1:].strip() or None)",
          "explain": "# 左边是原始目标 tgt_raw，右边去掉空白后就是 anchor（为空则转 None）。",
          "pitfall": "B"
        },
        {
          "ln": 491,
          "code": "    elif i_caret >= 0:",
          "explain": "否则如果存在 ^（例如 目标^block1 这种简写形式），按 ^ 来切分。",
          "pitfall": "B"
        },
        {
          "ln": 492,
          "code": "        tgt_raw, anchor = head[:i_caret], \"^\" + head[i_caret + 1:].strip()",
          "explain": "^ 左边是原始目标，右边补回前导 \"^\" 统一标记为块引用。",
          "pitfall": "B"
        },
        {
          "ln": 493,
          "code": "    else:",
          "explain": "既没有 # 也没有 ^ 的最常见普通双链。",
          "pitfall": null
        },
        {
          "ln": 494,
          "code": "        tgt_raw, anchor = head, None",
          "explain": "整个 head 都是原始目标，锚点为 None。",
          "pitfall": null
        },
        {
          "ln": 495,
          "code": "    target = tgt_raw.strip()",
          "explain": "去掉目标名两端的空白，得到干净的 target 笔记名。",
          "pitfall": "C"
        },
        {
          "ln": 496,
          "code": "    lead = len(tgt_raw) - len(tgt_raw.lstrip())",
          "explain": "用“原长减去去掉左空白后的长度”算出前导空格数 lead，即 target 在 inner 里的起始下标。",
          "pitfall": "C"
        },
        {
          "ln": 497,
          "code": "    return target, anchor, alias, lead, lead + len(target)",
          "explain": "返回全部 5 项结果，终点下标等于 lead + len(target)，方便改名时精准原地替换。",
          "pitfall": "C"
        }
      ],
      "testFile": "backend/tests/test_vault.py",
      "testNames": "test_parse_markdown_features / test_store_crud_links_and_rename",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_vault.py -q"
    },
    {
      "id": "c03",
      "num": "03",
      "level": 1,
      "levelLabel": "Lv.1 纯函数入门",
      "title": "把任意笔记标题洗成跨系统安全文件名",
      "fnName": "sanitize_filename()",
      "file": "backend/app/vault/store.py",
      "lineRange": "L625–L634",
      "what": "接收用户随手打的笔记标题（可能包含问号、斜杠、超长段落、纯符号甚至系统保留字），清洗成 Windows / macOS / Obsidian 都完全合法的安全文件名。",
      "userNeed": "学习者新建笔记时想怎么起标题都行——比如“什么是 TCP/IP?”或“A:B 对比”——点击创建就能立刻顺利保存成 .md 文件，不弹莫名其妙的系统错误。",
      "faultIfMissing": "标题里只要出现 `?`、`*`、`:`、`/` 等常见中文学习符号，Windows 直接拒绝创建文件导致保存报错；如果标题刚好叫 `CON`、`AUX` 或 `NUL`，Windows 会把它当成硬件设备名导致程序卡死或写丢！",
      "inputDesc": "title: str — 用户输入的原始标题，例如 `\"什么是 HTTP/2?  \"`、`\"???\"` 或 `\"CON\"`。",
      "outputDesc": "str — 清洗后的安全文件名（不含 `.md` 后缀），例如 `\"什么是 HTTP 2\"`、`\"未命名\"`、`\"CON_\"`。",
      "pitfalls": [
        {
          "key": "A",
          "text": "非法字符与首尾点/空格：不仅要去掉 Windows 禁止的 `\\/:*?\"<>|` 和 Obsidian 双链冲突符 `#^[]`，还要去掉开头和结尾的点与空格（Windows 文件系统会偷偷吞掉末尾的点和空格，引发前后路径不一致）。"
        },
        {
          "key": "B",
          "text": "洗完变空与超长截断的连锁坑：如果用户标题全是 `???`，洗完会变成空串，必须兜底成 `\"未命名\"`；如果标题 200 字被截断到 120 字，刚好截在空格或点上，必须再做一次 `rstrip(\" .\")`！"
        },
        {
          "key": "C",
          "text": "Windows 历史保留设备名陷阱：Windows 至今把 `CON`、`PRN`、`AUX`、`NUL`、`COM1`–`COM9`、`LPT1`–`LPT9`（哪怕带后缀如 `CON.txt`，不区分大小写）视为系统设备，必须识别并加 `_` 避让。"
        }
      ],
      "hints": [
        "分三步走：先用正则把非法字符统一替换成空格并压缩连续空格；再截断到最大长度（120）并再次清理尾巴上的空格和点；最后检查空串兜底。",
        "检测 Windows 保留名时要注意两点：一是不区分大小写（`.upper()`），二是只取第一个点之前的词干（`s.split(\".\")[0]`），比如 `nul.bak` 也是非法的！"
      ],
      "lines": [
        {
          "ln": 625,
          "code": "def sanitize_filename(title: str) -> str:",
          "explain": "定义纯函数：输入任意标题字符串 title，返回安全文件名字符串。",
          "pitfall": null
        },
        {
          "ln": 626,
          "code": "    \"\"\"把标题转成安全文件名（不含扩展名）：去除 Windows/Obsidian 非法字符、保留名、首尾点与空格。\"\"\"",
          "explain": "文档说明：明确要去除非法字符、保留名以及首尾点与空格。",
          "pitfall": null
        },
        {
          "ln": 627,
          "code": "    s = _ILLEGAL_NAME.sub(\" \", title or \"\")",
          "explain": "用预编译正则 _ILLEGAL_NAME 把 \\/:*?\"<>|#^[ ] 和控制字符替换成空格（先用 title or \"\" 防空值报错）。",
          "pitfall": "A"
        },
        {
          "ln": 628,
          "code": "    s = re.sub(r\"\\s+\", \" \", s).strip().strip(\".\").strip()",
          "explain": "把连续多个空格压成 1 个空格，再依次去掉首尾空白、首尾点号、以及剥掉点后露出的新首尾空白。",
          "pitfall": "A"
        },
        {
          "ln": 629,
          "code": "    s = s[:120].rstrip(\" .\")",
          "explain": "限制文件名最长 120 字符防超出路径上限，并立刻再 rstrip(\" .\")——防止截断位置正好落在空格或点上！",
          "pitfall": "B"
        },
        {
          "ln": 630,
          "code": "    if not s:",
          "explain": "检查经过前面清洗后，字符串是不是变成空的了（例如原标题是 \"???\" 或 \"...\"）。",
          "pitfall": "B"
        },
        {
          "ln": 631,
          "code": "        s = \"未命名\"",
          "explain": "如果为空，兜底命名为 \"未命名\"，保证一定能创建出合法文件。",
          "pitfall": "B"
        },
        {
          "ln": 632,
          "code": "    if s.split(\".\")[0].upper() in _WIN_RESERVED:",
          "explain": "取第一个点之前的词干转大写，检查是否撞上 Windows 保留设备名集合 _WIN_RESERVED（CON/NUL/PRN/COM1.. 等）。",
          "pitfall": "C"
        },
        {
          "ln": 633,
          "code": "        s += \"_\"",
          "explain": "若撞上系统保留名，在末尾补一个下划线 \"_\"（如 CON → CON_），彻底避开系统保留字陷阱。",
          "pitfall": "C"
        },
        {
          "ln": 634,
          "code": "    return s",
          "explain": "返回干净、安全、跨平台可用的最终文件名。",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_vault.py",
      "testNames": "test_store_crud_links_and_rename",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_vault.py -k test_store_crud_links_and_rename -q"
    },
    {
      "id": "c04",
      "num": "04",
      "level": 1,
      "levelLabel": "Lv.1 纯函数入门",
      "title": "按自定义切日点计算“今天是哪一天”",
      "fnName": "logical_today()",
      "file": "backend/app/config.py",
      "lineRange": "L336–L348",
      "what": "根据用户设置的“切日时间”（`rollover_hour`，0~12 点，默认 0 点），计算某个时刻在学习统计里应该算作哪一个逻辑自然日。",
      "userNeed": "很多学生习惯学到凌晨 1~2 点再背完当天的复习卡。把切日点设为凌晨 4 点后，凌晨 2:30 学习的记录依然算作“昨天那轮学习”，今日计划、打卡坚持天数和 AI 每日预算步调完全一致。",
      "faultIfMissing": "如果各模块各自调用 Python 自带的 `date.today()`，熬夜过 0 点后今日计划会突然清空重置、连续打卡莫名其妙断签、而且 UTC 时间和本地时区混用还会让海外用户晚上 8 点就提前切日！（本项目门禁 Layer 3I-4 甚至明令禁止直接写 `date.today()`）",
      "inputDesc": "now_dt: datetime | None（可不传，默认取当前本地时间；测试时可传入任意模拟时刻），rollover_hour: int | None（可不传，默认读用户设置）。",
      "outputDesc": "datetime.date — 所属的逻辑学习日期，如切日点 4 点时，12 月 14 日 02:30 返回 `2026-12-13`。",
      "pitfalls": [
        {
          "key": "A",
          "text": "可测试性设计：绝不能把“当前系统时间”写死在函数里面没法替换；允许传入 `now_dt` 和 `rollover_hour`，测试脚本才能瞬间模拟“凌晨 02:30 + 东八区 + 切日点 4 点”而不用真的熬夜等凌晨！"
        },
        {
          "key": "B",
          "text": "带时区 vs 不带时区（naive vs aware）混入：数据库里存的时间戳通常是 UTC（世界标准时），而函数有时会收到没带时区的本地时间——必须统一换算到同一本地时区再比对小时数。"
        },
        {
          "key": "C",
          "text": "严格小于 `<` 还是小于等于 `<=`：如果切日点是 4 点，03:59 属于前一天，但整点 04:00:00 已经正式进入新的一天，所以必须是 `dt.hour < rh` 而不是 `<=`！"
        }
      ],
      "hints": [
        "先通过 `local_now()` 拿到当前本地时间和本地时区 `tz`；根据传入的 `now_dt` 是 None、无时区还是带时区，分别归一化成本地时区的 `dt`。",
        "拿到切日小时 `rh` 后，只看 `dt.hour < rh` 这一条件：如果还没到切日点，就把 `dt` 减去 1 天（`timedelta(days=1)`），最后取 `.date()`。"
      ],
      "lines": [
        {
          "ln": 336,
          "code": "def logical_today(now_dt: datetime | None = None, rollover_hour: int | None = None) -> _date:",
          "explain": "定义全站统一日期入口：允许外部按需注入测试时间 now_dt 和切日小时 rollover_hour。",
          "pitfall": "A"
        },
        {
          "ln": 337,
          "code": "    \"\"\"按切日时间（rollover_hour）计算逻辑自然日；默认使用本地当前时间与配置切日点。\"\"\"",
          "explain": "文档说明：按切日时间计算逻辑自然日。",
          "pitfall": null
        },
        {
          "ln": 338,
          "code": "    cur_local = local_now()",
          "explain": "调用统一时钟入口 local_now() 获取当前带本地时区的时刻。",
          "pitfall": null
        },
        {
          "ln": 339,
          "code": "    tz = cur_local.tzinfo",
          "explain": "提取电脑当前的本地时区对象 tz（例如东八区 UTC+8）。",
          "pitfall": "B"
        },
        {
          "ln": 340,
          "code": "    if now_dt is None:",
          "explain": "如果调用方没传 now_dt（正常线上运行时），直接使用刚刚取到的当前本地时间。",
          "pitfall": "A"
        },
        {
          "ln": 341,
          "code": "        dt = cur_local",
          "explain": "把 dt 设为 cur_local。",
          "pitfall": null
        },
        {
          "ln": 342,
          "code": "    elif now_dt.tzinfo is None:",
          "explain": "如果传入的 now_dt 是“不带时区信息”的朴素时间（naive datetime）...",
          "pitfall": "B"
        },
        {
          "ln": 343,
          "code": "        dt = now_dt.replace(tzinfo=tz)",
          "explain": "直接给它贴上本地时区标签（不改几点几分），防止后面跨时区运算报错。",
          "pitfall": "B"
        },
        {
          "ln": 344,
          "code": "    else:",
          "explain": "如果传入的 now_dt 已经带有时区（例如数据库里取出的 UTC 时间）...",
          "pitfall": "B"
        },
        {
          "ln": 345,
          "code": "        dt = now_dt.astimezone(tz)",
          "explain": "用 astimezone(tz) 换算成对应的本地钟表时间（比如 UTC 18:30 → 北京时间次日 02:30）。",
          "pitfall": "B"
        },
        {
          "ln": 346,
          "code": "    rh = get_rollover_hour() if rollover_hour is None else int(rollover_hour)",
          "explain": "如果调用方没指定 rollover_hour，就从用户配置读取切日小时，否则使用传入值。",
          "pitfall": "A"
        },
        {
          "ln": 347,
          "code": "    eff = dt - timedelta(days=1) if dt.hour < rh else dt",
          "explain": "核心一行：如果当前本地小时数严格小于切日点 rh（如 2 < 4），逻辑日期回拨 1 天；到达整点（4 == 4）则算新的一天。",
          "pitfall": "C"
        },
        {
          "ln": 348,
          "code": "    return eff.date()",
          "explain": "去掉时分秒，只返回干净的日期对象（YYYY-MM-DD）。",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_settings_and_rollover.py",
      "testNames": "test_logical_today_and_bounds_at_0230_with_tz_offset",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_settings_and_rollover.py -k test_logical_today -q"
    },
    {
      "id": "c05",
      "num": "05",
      "level": 2,
      "levelLabel": "Lv.2 算法与数据安全",
      "title": "FSRS 记忆遗忘曲线与下次复习天数推算",
      "fnName": "forgetting_curve() + next_interval()",
      "file": "backend/app/learn/fsrs.py",
      "lineRange": "L69–L73, L100–L105",
      "what": "一对互为反函数的 {{term:fsrs|FSRS}} 核心数学积木：前者根据“过了几天”和“记忆稳定度 S”算出此刻还记得的概率 R；后者根据“希望保持 90% 记住率”反推出下次该隔几天复习。",
      "userNeed": "让软件像一位懂记忆规律的私教，在你“刚好快要忘掉、但还能努力想起来”的那一天把复习闪卡推到你面前，用最少复习次数换最高长期留存。",
      "faultIfMissing": "没法做科学间隔排期，所有卡片只能死板按固定天数重复；更糟的是，如果公式里少了防除零和范围截断保护，一张新卡（稳定度 0）就会直接触发 `ZeroDivisionError` 崩溃，或者把复习日期排到公元 99999 年把日历撑爆！",
      "inputDesc": "forgetting_curve(已过天数, 稳定度S)；next_interval(稳定度S, 目标保持率0.9)。常量 DECAY=-0.5，FACTOR=19/81。",
      "outputDesc": "forgetting_curve 返回 0.0~1.0 记住概率 R；next_interval 返回 1~36500 之间的整数复习间隔天数。",
      "pitfalls": [
        {
          "key": "A",
          "text": "稳定度 `<= 0` 的除零炸弹：公式分母是 `stability`，全新卡片或异常旧数据的稳定度可能为 `0`，直接代入除法会瞬间抛除零异常。"
        },
        {
          "key": "B",
          "text": "系统时钟回拨产生负天数：如果用户调整过电脑时间或跨时区同步，算出 `elapsed_days = -0.3` 天，若不先用 `max(0.0, elapsed_days)` 钳住，会算出大于 100% 的荒谬记住率甚至负数开方报错。"
        },
        {
          "key": "C",
          "text": "非法保持率与极端间隔天数：`retention` 必须严格落在 `(0, 1)` 开区间（0 或 1 会让幂函数算无穷大或 0），算出来的天数也必须用 `_clamp(..., 1, 36500)` 限制在至少 1 天、最多 100 年内。"
        }
      ],
      "hints": [
        "写任何带除法或对数/幂次的业务公式，第一反应永远是看“分母会不会等于 0？”以及“输入会不会是负数或越界？”。",
        "在 `next_interval` 里，算出的理论天数 `ivl` 是浮点数（比如 0.3 天或 50000 天），需要四舍五入后同时设下限 1 天和上限 `MAX_INTERVAL_DAYS`（36500 天）。"
      ],
      "lines": [
        {
          "ln": 69,
          "code": "def forgetting_curve(elapsed_days: float, stability: float) -> float:",
          "explain": "定义遗忘曲线函数：输入已过天数 elapsed_days 和记忆稳定度 stability，返回记住概率 R。",
          "pitfall": null
        },
        {
          "ln": 70,
          "code": "    \"\"\"经过 elapsed_days 天后的可提取概率 R。\"\"\"",
          "explain": "文档说明：计算经过 elapsed_days 天后的可提取概率 R。",
          "pitfall": null
        },
        {
          "ln": 71,
          "code": "    if stability <= 0:",
          "explain": "安全前置检查：如果稳定度 <= 0（新卡或无效数据），不能让它进分母做除法！",
          "pitfall": "A"
        },
        {
          "ln": 72,
          "code": "        return 0.0",
          "explain": "直接返回 0.0（完全未记住），优雅避开 ZeroDivisionError 崩溃。",
          "pitfall": "A"
        },
        {
          "ln": 73,
          "code": "    return (1 + FACTOR * max(0.0, elapsed_days) / stability) ** DECAY",
          "explain": "套用 FSRS-4.5 幂律公式，并用 max(0.0, elapsed_days) 兜住系统时间回拨产生的负天数。",
          "pitfall": "B"
        },
        {
          "ln": 100,
          "code": "def next_interval(stability: float, retention: float = DEFAULT_RETENTION) -> int:",
          "explain": "定义间隔天数函数：按目标保持率（默认 0.9，即还剩 90% 概率记住时复习）反推间隔天数。",
          "pitfall": null
        },
        {
          "ln": 101,
          "code": "    \"\"\"按目标保持率计算的间隔天数（四舍五入，1 ~ 36500）。\"\"\"",
          "explain": "文档说明：结果四舍五入并限制在 1 ~ 36500 天。",
          "pitfall": null
        },
        {
          "ln": 102,
          "code": "    if not 0 < retention < 1:",
          "explain": "校验目标保持率必须严格大于 0 且小于 1（0 或 1 都会导致数学奇点）。",
          "pitfall": "C"
        },
        {
          "ln": 103,
          "code": "        raise DomainValueError(\"ERR_LEARN_FSRS_RETENTION_RANGE\")",
          "explain": "参数非法时抛出标准英文错误码 ERR_LEARN_FSRS_RETENTION_RANGE，供前端双语提示。",
          "pitfall": "C"
        },
        {
          "ln": 104,
          "code": "    ivl = stability / FACTOR * (retention ** (1 / DECAY) - 1)",
          "explain": "遗忘曲线的反函数：当 retention=0.9 时，括号里刚好等于 FACTOR，于是 ivl 恰好等于 stability。",
          "pitfall": null
        },
        {
          "ln": 105,
          "code": "    return int(_clamp(round(ivl), 1, MAX_INTERVAL_DAYS))",
          "explain": "把浮点天数四舍五入，并用 _clamp 钳在 [1, 36500] 区间内转为整数（防止出现 0 天死循环或溢出日期上限）。",
          "pitfall": "C"
        }
      ],
      "testFile": "backend/tests/test_learn.py",
      "testNames": "test_fsrs_monotonic_intervals",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_learn.py -k test_fsrs_monotonic_intervals -q"
    },
    {
      "id": "c06",
      "num": "06",
      "level": 2,
      "levelLabel": "Lv.2 算法与数据安全",
      "title": "8 重笔记路径安全安检门（拦截路径穿越）",
      "fnName": "_norm_rel()",
      "file": "backend/app/vault/store.py",
      "lineRange": "L82–L125",
      "what": "几乎所有笔记读、写、删、改名接口的第一道守门员：把外部传入的路径统一成 `/` 斜杠格式，并进行 8 重严格校验，死死把一切文件操作锁在笔记库根目录以内。",
      "userNeed": "用户在界面上按文件夹整理笔记时，系统要兼容 Windows 反斜杠和自动补 `.md` 后缀，同时绝对保证任何异常输入或恶意构造路径都伤不到电脑其他文件夹。",
      "faultIfMissing": "一旦缺少这道门禁，攻击者只需向笔记读取或写入接口传 `../../Windows/System32/...` 或 `C:/Users/...`，就能借后端进程权限偷看甚至覆盖你电脑里的任意文件（高危 {{term:path-traversal|路径穿越}} 漏洞）！",
      "inputDesc": "path: Any（外部传入路径）、ext: str | None（期望后缀如 `.md`）、allow_empty: bool（是否允许表示根目录的空路径）。",
      "outputDesc": "str — 绝对安全、统一为正斜杠的笔记库相对路径（如 `\"数学/傅里叶.md\"`）；一旦违规立刻抛对应 `ERR_VAULT_PATH_*` 错误码。",
      "pitfalls": [
        {
          "key": "A",
          "text": "绝对路径、盘符与空字节注入：拒绝 `\\x00` 空字节（C 语言底层截断攻击常用）、`/` 开头绝对路径和 `C:` 等 Windows 盘符。"
        },
        {
          "key": "B",
          "text": "逐段拦截 `..`、隐藏目录与系统怪名：不仅挡住 `..` 上跳，还要挡住 `.obsidian`/`.git` 等点开头隐藏段、Windows 禁用符号、末尾空格/点以及 `CON`/`NUL` 保留设备名。"
        },
        {
          "key": "C",
          "text": "终极物理坐标复核（防符号链接逃逸）：就算路径字符串看起来全合法，万一目录里藏了一个指向库外的快捷方式/符号链接怎么办？最后必须 `.resolve()` 解析真实物理绝对路径，确认 `full.is_relative_to(root)` 才算真正过关！"
        }
      ],
      "hints": [
        "安全检查遵循“先格式归一化，再逐段排查，最后物理落地复核”三层思路：先把 `\\` 全转成 `/`，再按 `/` 切开逐段审。",
        "为什么前面已经挡掉了 `..`，第 121–124 行还要把 `(root / rel).resolve()` 和 `root` 比一次？因为操作系统里的软链接（symlink）可以让一个看起来很乖的子文件夹名实际指向 C 盘其他地方！"
      ],
      "lines": [
        {
          "ln": 82,
          "code": "def _norm_rel(path: Any, ext: str | None = None, *, allow_empty: bool = False) -> str:",
          "explain": "定义路径安检函数：接收待检路径 path、可选自动补全扩展名 ext、以及是否允许空路径（代表根目录）。",
          "pitfall": null
        },
        {
          "ln": 83,
          "code": "    \"\"\"规范化并校验相对路径，返回 POSIX 相对路径。",
          "explain": "文档说明：规范化并校验相对路径。",
          "pitfall": null
        },
        {
          "ln": 84,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 85,
          "code": "    规则：反斜杠转正斜杠；拒绝绝对路径/盘符/``..``/隐藏段（以 ``.`` 开头）/Windows 非法字符/",
          "explain": "列出全部禁止项：绝对路径、盘符、..、隐藏目录、Windows 非法字符等。",
          "pitfall": null
        },
        {
          "ln": 86,
          "code": "    以空格或点结尾的段；解析后必须仍位于 vault 根目录内（防符号链接逃逸）。",
          "explain": "强调最终物理路径必须落在 vault 根目录内，防符号链接逃逸。",
          "pitfall": null
        },
        {
          "ln": 87,
          "code": "    ``ext`` 不为空时，若路径不以该扩展名结尾则自动补上。",
          "explain": "说明 ext 非空时自动补扩展名。",
          "pitfall": null
        },
        {
          "ln": 88,
          "code": "    \"\"\"",
          "explain": "文档说明结束。",
          "pitfall": null
        },
        {
          "ln": 89,
          "code": "    if path is None:",
          "explain": "如果传入 None，先转成空字符串以便后面统一按 allow_empty 处理。",
          "pitfall": null
        },
        {
          "ln": 90,
          "code": "        path = \"\"",
          "explain": "置为空串。",
          "pitfall": null
        },
        {
          "ln": 91,
          "code": "    if not isinstance(path, str):",
          "explain": "检查类型：如果传进来数字、字典之类非字符串，立刻拒绝。",
          "pitfall": null
        },
        {
          "ln": 92,
          "code": "        raise DomainValueError(\"ERR_VAULT_PATH_NOT_STRING\")",
          "explain": "抛出结构化错误码 ERR_VAULT_PATH_NOT_STRING。",
          "pitfall": null
        },
        {
          "ln": 93,
          "code": "    p = path.strip().replace(\"\\\\\", \"/\")",
          "explain": "去掉两端空格，把 Windows 反斜杠 \\ 统一替换成跨平台通用的正斜杠 /。",
          "pitfall": null
        },
        {
          "ln": 94,
          "code": "    if \"\\x00\" in p:",
          "explain": "检查是否夹带了非法的空字节 \\x00（经典路径截断攻击特征）。",
          "pitfall": "A"
        },
        {
          "ln": 95,
          "code": "        raise DomainValueError(\"ERR_VAULT_PATH_ILLEGAL_CHARS\", params={\"path\": path})",
          "explain": "发现空字节直接拦截报错。",
          "pitfall": "A"
        },
        {
          "ln": 96,
          "code": "    if p.startswith(\"/\") or re.match(r\"^[A-Za-z]:\", p):",
          "explain": "检查是否以 / 开头（Linux/macOS 绝对路径）或以字母加冒号开头如 C:（Windows 盘符绝对路径）。",
          "pitfall": "A"
        },
        {
          "ln": 97,
          "code": "        raise DomainValueError(\"ERR_VAULT_PATH_ABSOLUTE\", params={\"path\": path})",
          "explain": "绝对路径一律拒绝，只允许传相对笔记库的路径。",
          "pitfall": "A"
        },
        {
          "ln": 98,
          "code": "    parts: list[str] = []",
          "explain": "准备一个空列表 parts，用来收集通过安检的每一段文件夹/文件名。",
          "pitfall": null
        },
        {
          "ln": 99,
          "code": "    for seg in p.split(\"/\"):",
          "explain": "按正斜杠 / 把路径劈成一段一段逐个审。",
          "pitfall": null
        },
        {
          "ln": 100,
          "code": "        if seg in (\"\", \".\"):",
          "explain": "忽略多余的空段（比如连续双斜杠 //）和无害的当前目录标记 . 。",
          "pitfall": null
        },
        {
          "ln": 101,
          "code": "            continue",
          "explain": "跳过这一段继续检查下一段。",
          "pitfall": null
        },
        {
          "ln": 102,
          "code": "        if seg == \"..\":",
          "explain": "核心红线：只要任何一段是 \"..\"（企图往上一级目录逃跑）...",
          "pitfall": "B"
        },
        {
          "ln": 103,
          "code": "            raise DomainValueError(\"ERR_VAULT_PATH_TRAVERSAL\", params={\"path\": path})",
          "explain": "立刻抛出 ERR_VAULT_PATH_TRAVERSAL 拦死路径穿越！",
          "pitfall": "B"
        },
        {
          "ln": 104,
          "code": "        if seg.startswith(\".\"):",
          "explain": "禁止访问以点 \".\" 开头的隐藏目录或文件（如 .git、.obsidian、.trash、临时 .kw-*.tmp）。",
          "pitfall": "B"
        },
        {
          "ln": 105,
          "code": "            raise DomainValueError(\"ERR_VAULT_PATH_HIDDEN\", params={\"path\": path})",
          "explain": "抛出隐藏路径拒绝错误。",
          "pitfall": "B"
        },
        {
          "ln": 106,
          "code": "        if _ILLEGAL_SEG.search(seg):",
          "explain": "检查该段是否包含 Windows/文件系统禁止字符（<>:\"|?* 或控制字符）。",
          "pitfall": "B"
        },
        {
          "ln": 107,
          "code": "            raise DomainValueError(\"ERR_VAULT_PATH_ILLEGAL_CHARS\", params={\"path\": path})",
          "explain": "抛出非法字符错误。",
          "pitfall": "B"
        },
        {
          "ln": 108,
          "code": "        if seg != seg.rstrip(\" .\"):",
          "explain": "检查段尾是否带空格或点（Windows 会偷偷删掉尾点导致读写错位）。",
          "pitfall": "B"
        },
        {
          "ln": 109,
          "code": "            raise DomainValueError(\"ERR_VAULT_PATH_TRAILING_CHAR\", params={\"path\": path})",
          "explain": "抛出尾字符非法错误。",
          "pitfall": "B"
        },
        {
          "ln": 110,
          "code": "        stem_upper = seg.split(\".\", 1)[0].upper()",
          "explain": "提取该段第一个点之前的主名称并转成大写。",
          "pitfall": "B"
        },
        {
          "ln": 111,
          "code": "        if stem_upper in _WIN_RESERVED:",
          "explain": "检查是否命中 Windows 系统保留设备名（CON/PRN/AUX/NUL/COM1..）。",
          "pitfall": "B"
        },
        {
          "ln": 112,
          "code": "            raise DomainValueError(\"ERR_VAULT_PATH_RESERVED\", params={\"name\": seg})",
          "explain": "命中系统保留名直接拦截。",
          "pitfall": "B"
        },
        {
          "ln": 113,
          "code": "        parts.append(seg)",
          "explain": "通过全部单段体检，安全加入 parts 列表。",
          "pitfall": null
        },
        {
          "ln": 114,
          "code": "    if not parts:",
          "explain": "如果切完一段都没剩（说明路径为空）...",
          "pitfall": null
        },
        {
          "ln": 115,
          "code": "        if allow_empty:",
          "explain": "若调用方允许空路径（比如列出根目录文件夹），返回空串 \"\"。",
          "pitfall": null
        },
        {
          "ln": 116,
          "code": "            return \"\"",
          "explain": "返回空串。",
          "pitfall": null
        },
        {
          "ln": 117,
          "code": "        raise DomainValueError(\"ERR_VAULT_PATH_EMPTY\")",
          "explain": "否则（比如想读写某篇具体笔记却没给路径），抛出空路径错误。",
          "pitfall": null
        },
        {
          "ln": 118,
          "code": "    rel = \"/\".join(parts)",
          "explain": "把所有安全片段重新用 / 拼成标准相对路径。",
          "pitfall": null
        },
        {
          "ln": 119,
          "code": "    if ext and not rel.lower().endswith(ext):",
          "explain": "如果调用方要求特定扩展名（如 .md）且当前路径末尾还没有它...",
          "pitfall": null
        },
        {
          "ln": 120,
          "code": "        rel += ext",
          "explain": "自动贴心补上扩展名（如 \"数学/微积分\" → \"数学/微积分.md\"）。",
          "pitfall": null
        },
        {
          "ln": 121,
          "code": "    root = vault_root()",
          "explain": "读取当前笔记库根目录的真实物理绝对路径。",
          "pitfall": "C"
        },
        {
          "ln": 122,
          "code": "    full = (root / rel).resolve()",
          "explain": "把根目录与相对路径拼起来，并调用 .resolve() 穿透所有符号链接算出硬盘真实落点。",
          "pitfall": "C"
        },
        {
          "ln": 123,
          "code": "    if full != root and not full.is_relative_to(root):",
          "explain": "终极复核：确认真实物理路径要么等于根目录本身，要么严格位于根目录子树内！",
          "pitfall": "C"
        },
        {
          "ln": 124,
          "code": "        raise DomainValueError(\"ERR_VAULT_PATH_ESCAPE\", params={\"path\": path})",
          "explain": "一旦发现通过符号链接逃出了笔记库，立刻抛 ERR_VAULT_PATH_ESCAPE 拦下。",
          "pitfall": "C"
        },
        {
          "ln": 125,
          "code": "    return rel",
          "explain": "8 重安检全部通过，放心返回干净的 POSIX 相对路径。",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_vault.py",
      "testNames": "test_search_and_security",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_vault.py -k test_search_and_security -q"
    },
    {
      "id": "c07",
      "num": "07",
      "level": 2,
      "levelLabel": "Lv.2 算法与数据安全",
      "title": "临时文件原子替换（断电也写不坏笔记）",
      "fnName": "_atomic_write()",
      "file": "backend/app/vault/store.py",
      "lineRange": "L227–L240",
      "what": "把新笔记内容写入硬盘时，绝不直接抹掉原文件覆盖，而是先在同目录下写一个 `.kw-*.tmp` 隐藏临时文件，写完后再用操作系统级原子命令 `os.replace()` 一步换名。",
      "userNeed": "用户在笔记本上写了几千字珍贵学习笔记，点击保存时哪怕恰好没电关机、程序闪退或磁盘空间突然满掉，旧版本笔记也绝对完整无损，不会变成半截乱码或 0 字节空文件。",
      "faultIfMissing": "普通的 `open(path, 'w')` 一打开就会立刻把原文件清空成 0 字节，再慢慢写入新内容；只要在写入中途出任何意外，用户原本辛苦写的整篇笔记就彻底人间蒸发了！",
      "inputDesc": "full: Path（目标笔记绝对路径）、data: bytes（编码好的 UTF-8 笔记字节流）。",
      "outputDesc": "None（成功则目标文件原子更新为 data；失败则清理临时文件并把异常原样抛出，原文件毫发无损）。",
      "pitfalls": [
        {
          "key": "A",
          "text": "临时文件必须建在**同一个文件夹**且以 `.` 开头：跨盘符/跨分区移动不是原子操作会直接失败；以 `.` 开头（`.kw-*.tmp`）是为了让笔记库扫描器自动忽略它，不会在界面文件树里闪出一堆奇怪的临时文件。"
        },
        {
          "key": "B",
          "text": "先关文件句柄再替换：在 Windows 上，一个正被打开还没关闭的文件是无法被 `os.replace()` 移动或改名的，所以必须先退出 `with os.fdopen(...)` 区块确保刷盘关闭，再调用 `os.replace(tmp, full)`。"
        },
        {
          "key": "C",
          "text": "异常时的垃圾回收（`except BaseException`）：哪怕中途遇到磁盘满甚至用户按 Ctrl+C 中断，都要把写了一半的 `.tmp` 垃圾文件删掉，同时不能把真正的报错吞掉（末尾必须 `raise`）。"
        }
      ],
      "hints": [
        "想想生活中换桌布的方法：先在旁边铺好新桌布、摆好碗筷，再一瞬间整个换上去，而不是先把旧桌布抽走让碗筷掉一地。",
        "注意用 `except BaseException:`（比普通 `Exception` 覆盖更广，连键盘中断也能兜住），清理完临时文件后再用裸 `raise` 把原始错误继续往上报，千万别悄悄吞掉错误！"
      ],
      "lines": [
        {
          "ln": 227,
          "code": "def _atomic_write(full: Path, data: bytes) -> None:",
          "explain": "定义原子写盘工具函数：接收目标文件路径 full 和完整字节流 data。",
          "pitfall": null
        },
        {
          "ln": 228,
          "code": "    \"\"\"原子写入：先写同目录临时文件（以 . 开头，扫描会忽略）再 os.replace。\"\"\"",
          "explain": "文档说明：先写同目录点开头临时文件，再通过 os.replace 原子替换。",
          "pitfall": null
        },
        {
          "ln": 229,
          "code": "    full.parent.mkdir(parents=True, exist_ok=True)",
          "explain": "如果笔记所在的父文件夹还不存在，自动递归创建出来（已存在则静默跳过）。",
          "pitfall": null
        },
        {
          "ln": 230,
          "code": "    fd, tmp = tempfile.mkstemp(dir=str(full.parent), prefix=\".kw-\", suffix=\".tmp\")",
          "explain": "在目标文件的“同一个目录”下安全创建一个唯一命名的隐藏临时文件（.kw-随机串.tmp），防止跨盘非原子且避开扫描器。",
          "pitfall": "A"
        },
        {
          "ln": 231,
          "code": "    try:",
          "explain": "开启异常处理保护块，保证中途失败一定能打扫战场。",
          "pitfall": "C"
        },
        {
          "ln": 232,
          "code": "        with os.fdopen(fd, \"wb\") as f:",
          "explain": "把操作系统底层文件描述符 fd 包装成 Python 二进制写文件对象，离开 with 块会自动关闭并刷出缓冲。",
          "pitfall": "B"
        },
        {
          "ln": 233,
          "code": "            f.write(data)",
          "explain": "把全部新笔记字节一次性写入临时文件（此时原正式文件一根汗毛都没动）。",
          "pitfall": null
        },
        {
          "ln": 234,
          "code": "        os.replace(tmp, full)",
          "explain": "等临时文件彻底关闭后，调用操作系统原子换名 os.replace(tmp, full)——在文件系统视角，切换在一瞬间完成！",
          "pitfall": "B"
        },
        {
          "ln": 235,
          "code": "    except BaseException:",
          "explain": "万一上面写入或换名中途出任何状况（磁盘满、权限错、甚至强行中断 BaseException）...",
          "pitfall": "C"
        },
        {
          "ln": 236,
          "code": "        try:",
          "explain": "再套一层保护尝试删掉半成品临时文件。",
          "pitfall": "C"
        },
        {
          "ln": 237,
          "code": "            os.unlink(tmp)",
          "explain": "删除残留的 tmp 文件，防止硬盘里越积越多垃圾临时文件。",
          "pitfall": "C"
        },
        {
          "ln": 238,
          "code": "        except OSError:",
          "explain": "如果连删临时文件也失败（比如磁盘掉线），只记一条警告日志，不覆盖真正的根因异常。",
          "pitfall": "C"
        },
        {
          "ln": 239,
          "code": "            log.warning(\"Failed to remove temporary vault file after atomic write error: %s\", tmp, exc_info=True)",
          "explain": "记录详细排查日志。",
          "pitfall": null
        },
        {
          "ln": 240,
          "code": "        raise",
          "explain": "把刚才发生的真实保存异常继续向上抛出，让前端如实告知用户“保存失败”，绝不瞒报！",
          "pitfall": "C"
        }
      ],
      "testFile": "backend/tests/test_vault.py",
      "testNames": "test_store_crud_links_and_rename",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_vault.py -q"
    },
    {
      "id": "c08",
      "num": "08",
      "level": 3,
      "levelLabel": "Lv.3 核心业务状态机",
      "title": "私密笔记与冲突副本统一隔离墙",
      "fnName": "is_private_path() + is_isolated_path()",
      "file": "backend/app/vault/store.py",
      "lineRange": "L1354–L1381",
      "what": "全站笔记检索、知识网构图、AI 上下文和跨端同步共用的“隔离安检员”：一眼认出哪些路径属于私密目录（默认 `_private/`）、内部目录（`_memories/`、`_inbox/`）或跨端同步冲突副本（`.conflict-`）。",
      "userNeed": "用户在 `_private/` 里写个人日记或敏感笔记时，可以放心联网向云端 AI 提问其他学习内容——因为“私密目录隔离”和“整机纯断网”是两把独立锁，私密内容绝不会被检索出来发给云端。",
      "faultIfMissing": "私密日记会被全文搜索或 AI 上下文悄悄捞出来发给云端大模型造成隐私泄露；跨端同步万一产生 `.conflict-` 冲突备份文件，也会混进知识网变成一堆重复乱节点。",
      "inputDesc": "rel_path: str | None（笔记相对路径），以及可选开关 include_private / include_internal（默认全为 False，即默认隔离）。",
      "outputDesc": "bool — 返回 True 表示“此路径处于隔离区，禁止混入搜索/图谱/AI 上下文”；返回 False 表示普通公开学习笔记。",
      "pitfalls": [
        {
          "key": "A",
          "text": "与“纯断网开关”独立解耦：`is_private_path` 首先检查 `config.is_private_vault_enabled()`，只有用户开启私密目录保护时才隔离，绝不能把“私密目录开关”和“整机断网开关”混成同一个布尔值。"
        },
        {
          "key": "B",
          "text": "嵌套子目录与同名文件区分：用户既可能把文件放顶层 `_private/日记.md`，也可能放嵌套目录 `生活/_private/日记.md`（所以要检查 `pnorm in parts[:-1]`）；但反过来，如果用户在根目录建了篇普通笔记叫 `_private.md`，`parts[:-1]` 是空的，不该误伤！"
        },
        {
          "key": "C",
          "text": "冲突副本永远隔离：在 `is_isolated_path` 中，`.conflict-` 冲突副本排在第一行无条件返回 `True`——就算调用方显式传了 `include_private=True`，也不能把未合并的冲突副本混进 AI 和图谱。"
        }
      ],
      "hints": [
        "路径比较前一定要先统一格式：去掉首尾空格、`\\` 转 `/`、去掉开头的 `/`、统一转小写（因为 Windows 文件夹不区分大小写，`_PRIVATE` 和 `_private` 是同一个目录！）。",
        "把 `parts = clean.split(\"/\")` 切开后，`parts[:-1]` 正好是“所有父级目录名列表（不含最后的文件名）”，用来判断任意深度的嵌套私密目录非常巧妙！"
      ],
      "lines": [
        {
          "ln": 1354,
          "code": "def is_private_path(rel_path: str | None) -> bool:",
          "explain": "定义私密路径判断函数：输入笔记相对路径，返回是否命中私密目录保护。",
          "pitfall": null
        },
        {
          "ln": 1355,
          "code": "    \"\"\"判断笔记相对路径是否落入任一启用保护的私密文件夹（如 _private/Secret.md）。\"\"\"",
          "explain": "文档说明：判断是否落入任一启用保护的私密文件夹。",
          "pitfall": null
        },
        {
          "ln": 1356,
          "code": "    if not config.is_private_vault_enabled():",
          "explain": "先读独立的“私密目录开关”：如果用户主动关闭了私密保护，直接放行返回 False。",
          "pitfall": "A"
        },
        {
          "ln": 1357,
          "code": "        return False",
          "explain": "返回 False。",
          "pitfall": "A"
        },
        {
          "ln": 1358,
          "code": "    clean = str(rel_path or \"\").strip().replace(\"\\\\\", \"/\").lstrip(\"/\")",
          "explain": "路径归一化：兜底空值、去首尾空白、反斜杠转正斜杠、剥掉前导斜杠。",
          "pitfall": null
        },
        {
          "ln": 1359,
          "code": "    if not clean:",
          "explain": "如果归一化后是空路径，不是私密笔记，返回 False。",
          "pitfall": null
        },
        {
          "ln": 1360,
          "code": "        return False",
          "explain": "返回 False。",
          "pitfall": null
        },
        {
          "ln": 1361,
          "code": "    parts = [p.lower() for p in clean.split(\"/\") if p]",
          "explain": "按 / 切成小写路径段列表（兼容 Windows 大小写不敏感，防 _PRIVATE 绕过）。",
          "pitfall": "B"
        },
        {
          "ln": 1362,
          "code": "    if not parts:",
          "explain": "若切完为空列表，返回 False。",
          "pitfall": null
        },
        {
          "ln": 1363,
          "code": "        return False",
          "explain": "返回 False。",
          "pitfall": null
        },
        {
          "ln": 1364,
          "code": "    for pf in private_folders():",
          "explain": "遍历用户配置的全部私密目录名（默认是 [\"_private\"]，也支持用户自定义多个目录）。",
          "pitfall": null
        },
        {
          "ln": 1365,
          "code": "        pnorm = pf.replace(\"\\\\\", \"/\").strip(\"/\").lower()",
          "explain": "把配置里的私密目录名也做同样的斜杠和小写归一化。",
          "pitfall": null
        },
        {
          "ln": 1366,
          "code": "        if not pnorm:",
          "explain": "跳过配置里的空白项，防空串误匹配全部文件。",
          "pitfall": null
        },
        {
          "ln": 1367,
          "code": "            continue",
          "explain": "继续看下一项。",
          "pitfall": null
        },
        {
          "ln": 1368,
          "code": "        if clean.lower() == pnorm or clean.lower().startswith(pnorm + \"/\") or pnorm in parts[:-1]:",
          "explain": "三种命中条件：刚好是该目录本身、以 \"私密目录/\" 开头、或任意父级目录段命中该名（parts[:-1] 巧妙避开最后一段文件名）。",
          "pitfall": "B"
        },
        {
          "ln": 1369,
          "code": "            return True",
          "explain": "只要命中任意一条，立刻判定为私密路径返回 True！",
          "pitfall": "B"
        },
        {
          "ln": 1370,
          "code": "    return False",
          "explain": "全部私密规则都没命中，返回 False。",
          "pitfall": null
        },
        {
          "ln": 1371,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 1372,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 1373,
          "code": "def is_isolated_path(rel_path: str | None, *, include_private: bool = False, include_internal: bool = False) -> bool:",
          "explain": "定义全站统一的隔离收口函数：所有搜索、图谱、RAG、同步只需调用这一个入口。",
          "pitfall": null
        },
        {
          "ln": 1374,
          "code": "    \"\"\"统一隔离判断：始终排除 .conflict- 冲突副本；默认排除 _memories/_inbox 与开启中的私密目录。\"\"\"",
          "explain": "文档说明：始终排除冲突副本，默认排除内部工作区与私密目录。",
          "pitfall": null
        },
        {
          "ln": 1375,
          "code": "    if is_conflict_path(rel_path):",
          "explain": "最高优先级：只要是同步产生的 .conflict- 冲突备份文件...",
          "pitfall": "C"
        },
        {
          "ln": 1376,
          "code": "        return True",
          "explain": "无条件隔离返回 True，防止未解决冲突污染知识网和 AI。",
          "pitfall": "C"
        },
        {
          "ln": 1377,
          "code": "    if not include_internal and _is_internal_path(rel_path):",
          "explain": "除非调用方显式要求包含内部目录，否则排除 _memories/ 和 _inbox/。",
          "pitfall": null
        },
        {
          "ln": 1378,
          "code": "        return True",
          "explain": "返回 True 隔离内部目录。",
          "pitfall": null
        },
        {
          "ln": 1379,
          "code": "    if not include_private and is_private_path(rel_path):",
          "explain": "除非调用方显式要求包含私密笔记，否则委托 is_private_path() 检查私密目录。",
          "pitfall": "A"
        },
        {
          "ln": 1380,
          "code": "        return True",
          "explain": "返回 True 隔离私密笔记。",
          "pitfall": null
        },
        {
          "ln": 1381,
          "code": "    return False",
          "explain": "三关全过，说明这是一篇可以正常参与检索与 AI 学习的普通笔记。",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_privacy_dual_locks.py",
      "testNames": "test_vault_isolation_blocks_private_and_conflict_across_all_paths",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_privacy_dual_locks.py -q"
    },
    {
      "id": "c09",
      "num": "09",
      "level": 3,
      "levelLabel": "Lv.3 核心业务状态机",
      "title": "AI 草稿箱统一审核入库分派器",
      "fnName": "commit_draft()",
      "file": "backend/app/learn/drafts.py",
      "lineRange": "L392–L420",
      "what": "知络“{{term:staging-drafts|草稿箱把关}}”原则的终审放行口：当用户在草稿箱预览完 AI 生成的笔记、复习卡、练习题或图谱补丁并点“确认入库”时，校验状态、保存临门一脚的微调，并按类型交给 4 个专用适配器正式落库。",
      "userNeed": "AI 写完总结或出了几道题后，用户先检查有没有胡说八道、顺手改两个错别字，点一下“确认入库”就能自动送进笔记库、FSRS 复习卡表、题库或知识网，且绝不会点两下就重复入库两份。",
      "faultIfMissing": "没有统一状态校验和分派，用户手抖双击“确认入库”会生成两张一模一样的闪卡或两篇重复笔记；而且对话界面和练习界面的草稿逻辑会写成两套互相打架的代码。",
      "inputDesc": "draft_id: str（草稿编号）、edits: dict | None（用户确认前顺手做的修改）、require_kind（是否限定类型）、chat_scope（是否来自对话侧栏入口）。",
      "outputDesc": "{\"id\": draft_id, \"kind\": 类型, \"committed\": 正式入库后的新对象}。",
      "pitfalls": [
        {
          "key": "A",
          "text": "防重复提交（幂等与状态守门）：必须严格检查草稿存在且 `draft[\"status\"] == \"pending\"`！已经提交（`committed`）或已丢弃（`discarded`）的草稿再点确认必须直接报错拦截。"
        },
        {
          "key": "B",
          "text": "多类型扩展用“适配器字典”代替一长串 if/elif：草稿有 `note`、`card`、`question`、`graph_patch` 4 种，把对应入库函数放进 `_COMMIT_ADAPTERS` 字典按 `kind` 查表分派，以后加第 5 种草稿几乎不用改主流程！"
        },
        {
          "key": "C",
          "text": "笔记草稿 vs 其他草稿的编辑落盘差异：复习卡/题目的临时修改先调用 `update_draft` 原地保存再重读，而笔记草稿还附带用户勾选的“接受哪些知识关联链接（`accepted_links`）”，需要连同 `edits` 一起交给 `_commit_note_adapter` 一步原子完成。"
        }
      ],
      "hints": [
        "先做三连安检：① 这条草稿存在且处于 `pending` 待审态吗？② 如果调用方限定了类型（比如只准交笔记），类型对得上吗？③ 字典 `_COMMIT_ADAPTERS` 里找得到这种类型的入库函数吗？",
        "仔细看第 416–419 行：为什么 `if edits and kind != \"note\"` 要先调 `update_draft` 再 `get_draft` 重新读一遍？因为后面的 `adapter(draft, ...)` 需要拿到包含用户最新修改的完整草稿字典！"
      ],
      "lines": [
        {
          "ln": 392,
          "code": "async def commit_draft(",
          "explain": "定义异步函数 commit_draft（因为入库可能涉及图谱同步等异步操作）。",
          "pitfall": null
        },
        {
          "ln": 393,
          "code": "    draft_id: str,",
          "explain": "接收要确认入库的草稿 ID。",
          "pitfall": null
        },
        {
          "ln": 394,
          "code": "    edits: dict[str, Any] | None = None,",
          "explain": "可选接收用户在预览弹窗里顺手改过的字段 edits。",
          "pitfall": null
        },
        {
          "ln": 395,
          "code": "    *,",
          "explain": "星号 * 表示后面的参数必须按名字传，防止调用方传错位置。",
          "pitfall": null
        },
        {
          "ln": 396,
          "code": "    require_kind: str | None = None,",
          "explain": "可选限定类型（例如对话接口限定只能提交 note 笔记草稿）。",
          "pitfall": null
        },
        {
          "ln": 397,
          "code": "    chat_scope: bool = False,",
          "explain": "标记调用来源是否为对话侧栏，用于返回最贴切的错误码。",
          "pitfall": null
        },
        {
          "ln": 398,
          "code": ") -> dict[str, Any]:",
          "explain": "声明返回值是包含入库结果的字典。",
          "pitfall": null
        },
        {
          "ln": 399,
          "code": "    \"\"\"统一提交单条待审草稿（按类型分派至 4 个内部 commit adapter）。\"\"\"",
          "explain": "文档说明：统一提交单条待审草稿并分派至 4 个内部适配器。",
          "pitfall": null
        },
        {
          "ln": 400,
          "code": "    draft = get_draft(draft_id)",
          "explain": "从统一事实源 study_drafts（兼容旧表）查出这条草稿。",
          "pitfall": null
        },
        {
          "ln": 401,
          "code": "    if not draft or draft[\"status\"] != \"pending\":",
          "explain": "核心状态门禁：草稿不存在，或者状态已经不是 pending（比如早就提交或丢弃了）就立刻拦下防重！",
          "pitfall": "A"
        },
        {
          "ln": 402,
          "code": "        if chat_scope:",
          "explain": "如果是从对话侧栏入口调过来的...",
          "pitfall": "A"
        },
        {
          "ln": 403,
          "code": "            raise DomainValueError(\"ERR_CHAT_DRAFT_NOT_PENDING\", params={\"draft_id\": draft_id})",
          "explain": "抛出对话域的“草稿非待审态”错误码。",
          "pitfall": "A"
        },
        {
          "ln": 404,
          "code": "        raise DomainValueError(\"ERR_LEARN_DRAFT_PENDING_NOT_FOUND\", status_code=404, params={\"id\": draft_id})",
          "explain": "否则抛出学习域的 404 “未找到待审草稿”错误码。",
          "pitfall": "A"
        },
        {
          "ln": 405,
          "code": "    if require_kind and draft.get(\"kind\") != require_kind:",
          "explain": "如果入口限定了草稿类型（如 require_kind='note'），但实际类型不匹配...",
          "pitfall": null
        },
        {
          "ln": 406,
          "code": "        if chat_scope and require_kind == \"note\":",
          "explain": "对话入口专用的“不是笔记草稿”错误提示。",
          "pitfall": null
        },
        {
          "ln": 407,
          "code": "            raise DomainValueError(\"ERR_CHAT_DRAFT_NOT_NOTE\", params={\"draft_id\": draft_id})",
          "explain": "抛出 ERR_CHAT_DRAFT_NOT_NOTE。",
          "pitfall": null
        },
        {
          "ln": 408,
          "code": "        raise DomainValueError(\"ERR_LEARN_DRAFT_KIND_INVALID\", params={\"kind\": str(draft.get(\"kind\") or \"\")})",
          "explain": "通用入口抛出 ERR_LEARN_DRAFT_KIND_INVALID。",
          "pitfall": null
        },
        {
          "ln": 409,
          "code": "",
          "explain": "（空行，分隔校验段与分派段）",
          "pitfall": null
        },
        {
          "ln": 410,
          "code": "    kind = str(draft[\"kind\"])",
          "explain": "取出草稿类型字符串（note / card / question / graph_patch）。",
          "pitfall": "B"
        },
        {
          "ln": 411,
          "code": "    adapter = _COMMIT_ADAPTERS.get(kind)",
          "explain": "从策略字典 _COMMIT_ADAPTERS 里按类型查出对应的正式入库函数（比写四大段 if/elif 清爽得多）。",
          "pitfall": "B"
        },
        {
          "ln": 412,
          "code": "    if adapter is None:",
          "explain": "防御性检查：万一数据库里混进了未知类型，找不到适配器...",
          "pitfall": "B"
        },
        {
          "ln": 413,
          "code": "        raise DomainValueError(\"ERR_LEARN_DRAFT_KIND_INVALID\", params={\"kind\": kind})",
          "explain": "立即抛非法类型错误，绝不硬着头皮执行。",
          "pitfall": "B"
        },
        {
          "ln": 414,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 415,
          "code": "    # 非笔记草稿如携带编辑字段先原地落盘；笔记草稿把 accepted_links/edits 交给 note adapter 一步完成",
          "explain": "注释说明笔记草稿与非笔记草稿在处理 edits 时的分工。",
          "pitfall": "C"
        },
        {
          "ln": 416,
          "code": "    if edits and kind != \"note\":",
          "explain": "如果用户确认前改过内容，且不是笔记草稿（而是闪卡、题目或图谱补丁）...",
          "pitfall": "C"
        },
        {
          "ln": 417,
          "code": "        update_draft(draft_id, edits, require_kind=require_kind, chat_scope=chat_scope)",
          "explain": "先把用户的修改写回草稿记录，确保草稿历史和入库内容一致。",
          "pitfall": "C"
        },
        {
          "ln": 418,
          "code": "        draft = get_draft(draft_id)  # type: ignore[assignment]",
          "explain": "重新读取更新后的最新草稿对象，传给下一步适配器。",
          "pitfall": "C"
        },
        {
          "ln": 419,
          "code": "    committed = await adapter(draft, edits if kind == \"note\" else None)  # type: ignore[arg-type]",
          "explain": "异步调用对应的入库适配器（若是笔记草稿，把 edits 直接透传给笔记适配器一步落盘并建图谱关联）。",
          "pitfall": "C"
        },
        {
          "ln": 420,
          "code": "    return {\"id\": draft_id, \"kind\": kind, \"committed\": committed}",
          "explain": "返回标准回执：草稿 ID、类型以及正式落库后的新记录。",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_drafts_staging_gate.py",
      "testNames": "test_slice6_single_and_batch_approve_and_discard_with_provenance",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_drafts_staging_gate.py -k test_slice6 -q"
    },
    {
      "id": "c10",
      "num": "10",
      "level": 3,
      "levelLabel": "Lv.3 核心业务状态机",
      "title": "双证据防刷与手标覆盖的掌握度状态机",
      "fnName": "_apply_mastery_transition()",
      "file": "backend/app/graph/graph.py",
      "lineRange": "L883–L978",
      "what": "全站概念掌握度的“唯一裁判规则”：每当发生一条学习行为事件（看笔记、答对题、答错题、用户手动标为学会、错题毕业清债），根据当前掌握度、状态和证据摘要，确定性地算出新掌握度和新状态。",
      "userNeed": "既防止“点开笔记扫两眼就虚标 100% 已掌握”的刷分假象（自动掌握须过{{term:dual-evidence|双证据评估}}），又尊重用户亲自点击“我本来就会了”的手标主权；同时万一后面真题做错了，还能温和提醒复习而不是一棒子清零。",
      "faultIfMissing": "如果实时记账和手机-电脑同步重放各写一套加减分逻辑，双端同步完同一个知识点的掌握度就会对不上；或者用户明明手标了“已掌握”，再点开笔记翻一下竟然又被自动逻辑打回 0.72！",
      "inputDesc": "et（事件类型）、cur_m（当前 0~1 掌握度）、cur_st（当前状态 new/learning/review/mastered）、req（双证据与错题债分析字典）、可选 manual_m/manual_st。",
      "outputDesc": "(新掌握度保留3位小数, 新状态) — 纯确定性计算，实时记账与跨端重放 100% 零漂移。",
      "pitfalls": [
        {
          "key": "A",
          "text": "被动浏览与单边完成严守 `0.72` 封顶：只看笔记（`note_viewed`）或只有笔记/只有做题单边完成，掌握度一律封顶在 `AUTO_PASSIVE_CAP = 0.72` 且停在 `learning`，必须双证据齐全且无错题债才能自动进 `mastered`！"
        },
        {
          "key": "B",
          "text": "尊重手标主权，但真题答错必须温和纠偏：`user_manual_mastery` 立即生效且不受后续 `note_viewed` / `touched` 破坏；但一旦真题答错（`wrong_debt`），哪怕是手标已掌握也会温和回调到 `WRONG_DEBT_CAP = 0.45` 进入 `review`——且注意如果原本是 `0.0` 分，答错绝不能虚抬成 `0.10`！"
        },
        {
          "key": "C",
          "text": "有错题债期间不提前毕业，清债后按原轨恢复：存在未清错题债（`req[\"has_debt\"]`）时，只答对 1 次最多涨到 `0.65` 仍保持 `review`；等连续答对触发 `debt_cleared` 清债后，若原先有手标或双证据齐全则自动恢复 `mastered`。"
        }
      ],
      "hints": [
        "这是一个经典的“有限状态机（if / elif 分支表）”：不要被 90 行吓到，把它拆成 7 种事件卡片逐张看——`user_manual_mastery`、`wrong_debt`、`debt_cleared`、`touched`、`note_viewed`、`deferred/dialogue_learning`、以及最后的“有效学习事件”。",
        "看 `wrong_debt` 分支（L900–L908）那个小细节：如果 `cur_m > 0.45` 就降到 `0.45`；如果 `0 < cur_m <= 0.45` 就微扣 `0.05`（最低保底 `0.10`）；如果原本就是 `0.0`，必须保持 `0.0`！"
      ],
      "lines": [
        {
          "ln": 883,
          "code": "def _apply_mastery_transition(",
          "explain": "定义唯一掌握度状态转移函数（实时更新与跨端事件重放共用，确保双端算出来分毫不差）。",
          "pitfall": null
        },
        {
          "ln": 884,
          "code": "    et: str,",
          "explain": "参数 et：本次发生的事件名（如 note_viewed / quiz_passed / wrong_debt / user_manual_mastery）。",
          "pitfall": null
        },
        {
          "ln": 885,
          "code": "    cur_m: float,",
          "explain": "参数 cur_m：事件发生前的掌握度分数（0.0 到 1.0）。",
          "pitfall": null
        },
        {
          "ln": 886,
          "code": "    cur_st: str,",
          "explain": "参数 cur_st：事件发生前的状态（new / idea / learning / review / mastered）。",
          "pitfall": null
        },
        {
          "ln": 887,
          "code": "    req: dict,",
          "explain": "参数 req：汇总了双证据是否齐全、是否有手标覆盖、是否有未还清错题债的分析字典。",
          "pitfall": null
        },
        {
          "ln": 888,
          "code": "    *,",
          "explain": "星号表示后面两个手标参数只能按关键字传入。",
          "pitfall": null
        },
        {
          "ln": 889,
          "code": "    manual_m: float | None = None,",
          "explain": "可选参数 manual_m：用户手动滑块/标为学会设定的目标分数。",
          "pitfall": null
        },
        {
          "ln": 890,
          "code": "    manual_st: str | None = None,",
          "explain": "可选参数 manual_st：用户手动设定的目标状态。",
          "pitfall": null
        },
        {
          "ln": 891,
          "code": ") -> tuple[float, str]:",
          "explain": "返回 (新掌握度, 新状态) 二元组。",
          "pitfall": null
        },
        {
          "ln": 892,
          "code": "    \"\"\"单一掌握度状态转移函数（实时记账与同步事件重放共用，确保双端零漂移）。\"\"\"",
          "explain": "文档说明：单一状态转移真值，保证实时与同步重放零漂移。",
          "pitfall": null
        },
        {
          "ln": 893,
          "code": "    next_m = cur_m",
          "explain": "默认新掌握度先保持原值不变。",
          "pitfall": null
        },
        {
          "ln": 894,
          "code": "    next_st = cur_st",
          "explain": "默认新状态先保持原值不变。",
          "pitfall": null
        },
        {
          "ln": 895,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 896,
          "code": "    if et == \"user_manual_mastery\" and manual_m is not None and manual_st is not None:",
          "explain": "分支 1：用户显式触发“标为学会”或手动调节掌握度滑块。",
          "pitfall": "B"
        },
        {
          "ln": 897,
          "code": "        # 显式手动标定立即生效，不受 0.72 自动上限拦截",
          "explain": "注释说明：手标主权立即生效，不受自动 0.72 上限限制。",
          "pitfall": "B"
        },
        {
          "ln": 898,
          "code": "        next_m = manual_m",
          "explain": "直接采纳用户指定的分数。",
          "pitfall": "B"
        },
        {
          "ln": 899,
          "code": "        next_st = manual_st",
          "explain": "直接采纳用户指定的状态。",
          "pitfall": "B"
        },
        {
          "ln": 900,
          "code": "    elif et == \"wrong_debt\":",
          "explain": "分支 2：真题答错触发“错题债务”（wrong_debt）。",
          "pitfall": "B"
        },
        {
          "ln": 901,
          "code": "        # 错题债务温和回调（对自动掌握与手标掌握均生效，不直接清零，亦不把 0 掌握度虚抬）",
          "explain": "注释说明：对自动掌握和手标掌握一律温和回调，不清零也不虚抬 0 分。",
          "pitfall": "B"
        },
        {
          "ln": 902,
          "code": "        if cur_m > WRONG_DEBT_CAP:",
          "explain": "如果原本分数高于 0.45（比如 0.90 已掌握）...",
          "pitfall": "B"
        },
        {
          "ln": 903,
          "code": "            next_m = WRONG_DEBT_CAP",
          "explain": "温和回落到 0.45（WRONG_DEBT_CAP），提醒重新巩固但不清零打击信心。",
          "pitfall": "B"
        },
        {
          "ln": 904,
          "code": "        elif cur_m > 0:",
          "explain": "如果原本分数在 0 到 0.45 之间...",
          "pitfall": "B"
        },
        {
          "ln": 905,
          "code": "            next_m = max(0.10, round(cur_m - 0.05, 3))",
          "explain": "小幅下调 0.05，最低保留 0.10。",
          "pitfall": "B"
        },
        {
          "ln": 906,
          "code": "        else:",
          "explain": "如果原本就是 0.0（还没学过就做错题）...",
          "pitfall": "B"
        },
        {
          "ln": 907,
          "code": "            next_m = 0.0",
          "explain": "必须保持 0.0，绝不把 0 分荒谬地抬成 0.10！",
          "pitfall": "B"
        },
        {
          "ln": 908,
          "code": "        next_st = \"review\"",
          "explain": "统一转入 \"review\"（待巩固复习）状态。",
          "pitfall": "B"
        },
        {
          "ln": 909,
          "code": "    elif et == \"debt_cleared\":",
          "explain": "分支 3：错题连续答对达标，“错题毕业清债”（debt_cleared）。",
          "pitfall": "C"
        },
        {
          "ln": 910,
          "code": "        # 连续答对毕业清债：若此前存在有效手标或双证据齐全则恢复，否则保持在双证据封顶内",
          "explain": "注释说明：按原先是否有手标或双证据齐全决定恢复到哪一档。",
          "pitfall": "C"
        },
        {
          "ln": 911,
          "code": "        man = req.get(\"manual_override\")",
          "explain": "取出此前保存的手动标定记录。",
          "pitfall": "C"
        },
        {
          "ln": 912,
          "code": "        if req.get(\"manual_override_active\") and isinstance(man, dict):",
          "explain": "如果清债后手标覆盖重新生效...",
          "pitfall": "C"
        },
        {
          "ln": 913,
          "code": "            man_m = float(man.get(\"mastery\") or 0.0)",
          "explain": "读出用户当时手标的分数。",
          "pitfall": "C"
        },
        {
          "ln": 914,
          "code": "            man_st = str(man.get(\"status\") or \"learning\")",
          "explain": "读出用户当时手标的状态。",
          "pitfall": "C"
        },
        {
          "ln": 915,
          "code": "            next_m = max(cur_m, man_m)",
          "explain": "分数恢复到当前值与手标值的较高者。",
          "pitfall": "C"
        },
        {
          "ln": 916,
          "code": "            next_st = \"mastered\" if (man_st == \"mastered\" or next_m >= MASTERED_AT) else man_st",
          "explain": "若达到已掌握门槛（MASTERED_AT = 0.80）则恢复 mastered。",
          "pitfall": "C"
        },
        {
          "ln": 917,
          "code": "        elif req[\"can_master_auto\"]:",
          "explain": "否则，如果自动双证据本身已齐全（can_master_auto）...",
          "pitfall": "C"
        },
        {
          "ln": 918,
          "code": "            next_m = max(cur_m, 0.85)",
          "explain": "恢复到至少 0.85。",
          "pitfall": "C"
        },
        {
          "ln": 919,
          "code": "            next_st = \"mastered\"",
          "explain": "状态恢复为 mastered。",
          "pitfall": "C"
        },
        {
          "ln": 920,
          "code": "        else:",
          "explain": "如果既无手标也缺双证据...",
          "pitfall": "C"
        },
        {
          "ln": 921,
          "code": "            next_m = min(AUTO_PASSIVE_CAP, max(cur_m, 0.55))",
          "explain": "恢复到学习态，严格封顶在 0.72 以内（至少 0.55）。",
          "pitfall": "A"
        },
        {
          "ln": 922,
          "code": "            next_st = \"learning\"",
          "explain": "状态回到 learning。",
          "pitfall": "C"
        },
        {
          "ln": 923,
          "code": "    elif et == \"touched\":",
          "explain": "分支 4：仅仅点开卡片看了一眼（touched）。",
          "pitfall": null
        },
        {
          "ln": 924,
          "code": "        # 仅浏览/点击卡片记入行为日志，绝不凭空把未开始节点标成「学习中」或覆盖用户手标掌握度",
          "explain": "只留访问记录，不凭空改变分数或把未开始标成学习中。",
          "pitfall": null
        },
        {
          "ln": 925,
          "code": "        next_m = cur_m",
          "explain": "分数保持不变。",
          "pitfall": null
        },
        {
          "ln": 926,
          "code": "        next_st = cur_st",
          "explain": "状态保持不变。",
          "pitfall": null
        },
        {
          "ln": 927,
          "code": "    elif et == \"note_viewed\":",
          "explain": "分支 5：被动打开并浏览概念关联笔记（note_viewed）。",
          "pitfall": "A"
        },
        {
          "ln": 928,
          "code": "        # 被动打开/浏览概念关联笔记：严守双证据上限（<= 0.72），且绝不压低或覆写有效手标掌握度",
          "explain": "注释强调：严格受 0.72 上限约束，且绝不覆写手标或已掌握状态。",
          "pitfall": "A"
        },
        {
          "ln": 929,
          "code": "        if req[\"has_debt\"] or req[\"manual_override_active\"] or cur_st == \"mastered\" or req[\"can_master\"]:",
          "explain": "如果当前有错题债、有生效手标、已掌握或已满足掌握条件，直接保持原样不动！",
          "pitfall": "B"
        },
        {
          "ln": 930,
          "code": "            next_m = cur_m",
          "explain": "分数不变。",
          "pitfall": "B"
        },
        {
          "ln": 931,
          "code": "            next_st = cur_st",
          "explain": "状态不变。",
          "pitfall": "B"
        },
        {
          "ln": 932,
          "code": "        else:",
          "explain": "否则属于普通学习中翻看笔记...",
          "pitfall": "A"
        },
        {
          "ln": 933,
          "code": "            next_m = min(AUTO_PASSIVE_CAP, round(cur_m + 0.08, 3)) if cur_m < AUTO_PASSIVE_CAP else AUTO_PASSIVE_CAP",
          "explain": "每次温和加 0.08，但死死封顶在 AUTO_PASSIVE_CAP (0.72)，看一百遍也刷不到已掌握！",
          "pitfall": "A"
        },
        {
          "ln": 934,
          "code": "            next_st = \"review\" if cur_st == \"review\" else \"learning\"",
          "explain": "若原本在 review 则保持 review，否则标为 learning。",
          "pitfall": "A"
        },
        {
          "ln": 935,
          "code": "    elif et == \"deferred\":",
          "explain": "分支 6：用户主动点“延后稍后再学”（deferred）。",
          "pitfall": null
        },
        {
          "ln": 936,
          "code": "        if req[\"manual_override_active\"]:",
          "explain": "若存在生效手标，依然尊重手标不动它。",
          "pitfall": "B"
        },
        {
          "ln": 937,
          "code": "            next_m = cur_m",
          "explain": "分数不变。",
          "pitfall": null
        },
        {
          "ln": 938,
          "code": "            next_st = cur_st",
          "explain": "状态不变。",
          "pitfall": null
        },
        {
          "ln": 939,
          "code": "        else:",
          "explain": "普通自动轨的延后处理。",
          "pitfall": null
        },
        {
          "ln": 940,
          "code": "            next_st = \"review\" if (cur_m > 0 or cur_st == \"review\") else \"learning\"",
          "explain": "有进度则切到 review 待复习，否则保持 learning。",
          "pitfall": null
        },
        {
          "ln": 941,
          "code": "            next_m = min(cur_m, AUTO_PASSIVE_CAP)",
          "explain": "确保不超过 0.72。",
          "pitfall": "A"
        },
        {
          "ln": 942,
          "code": "    elif et == \"dialogue_learning\":",
          "explain": "分支 7：在对话中刚开始探讨该概念（dialogue_learning）。",
          "pitfall": null
        },
        {
          "ln": 943,
          "code": "        if req[\"manual_override_active\"]:",
          "explain": "同样先保护生效中的手标。",
          "pitfall": "B"
        },
        {
          "ln": 944,
          "code": "            next_m = cur_m",
          "explain": "分数不变。",
          "pitfall": null
        },
        {
          "ln": 945,
          "code": "            next_st = cur_st",
          "explain": "状态不变。",
          "pitfall": null
        },
        {
          "ln": 946,
          "code": "        else:",
          "explain": "普通自动轨起步推进。",
          "pitfall": null
        },
        {
          "ln": 947,
          "code": "            next_m = min(AUTO_PASSIVE_CAP, max(cur_m, 0.15))",
          "explain": "至少推进到 0.15（且不超过 0.72）。",
          "pitfall": "A"
        },
        {
          "ln": 948,
          "code": "            if next_st == \"new\":",
          "explain": "如果原本是未开始（new）...",
          "pitfall": null
        },
        {
          "ln": 949,
          "code": "                next_st = \"learning\"",
          "explain": "点亮为 learning（学习中）。",
          "pitfall": null
        },
        {
          "ln": 950,
          "code": "    elif req[\"has_debt\"]:",
          "explain": "分支 8：只要当前还背着未还清的错题债（has_debt）...",
          "pitfall": "C"
        },
        {
          "ln": 951,
          "code": "        # 存在未解除错题债务时，答对单次/回忆通过但尚未毕业保持待巩固态，不提前标为已掌握",
          "explain": "在连续答对毕业前，绝不允许单次答对就偷跑回 mastered！",
          "pitfall": "C"
        },
        {
          "ln": 952,
          "code": "        if et in (\"quiz_passed\", \"card_recalled\"):",
          "explain": "如果是单次测验答对或闪卡回忆通过...",
          "pitfall": "C"
        },
        {
          "ln": 953,
          "code": "            next_m = min(0.65, max(cur_m, round(cur_m + 0.06, 3)))",
          "explain": "允许每次小步回血 +0.06，但封顶在 0.65。",
          "pitfall": "C"
        },
        {
          "ln": 954,
          "code": "        else:",
          "explain": "其他事件在欠债期间不得高过欠债上限。",
          "pitfall": "C"
        },
        {
          "ln": 955,
          "code": "            next_m = min(cur_m, WRONG_DEBT_CAP)",
          "explain": "分数压回 <= 0.45。",
          "pitfall": "C"
        },
        {
          "ln": 956,
          "code": "        next_st = \"review\"",
          "explain": "状态继续留在 review 提醒巩固。",
          "pitfall": "C"
        },
        {
          "ln": 957,
          "code": "    elif et in (\"dialogue_understood\", \"note_written\", \"quiz_passed\", \"card_recalled\", \"usable_verified\"):",
          "explain": "分支 9：真正有含金量的学习事件（对话理解、写笔记、测验通过、闪卡回忆、实战验收）。",
          "pitfall": "A"
        },
        {
          "ln": 958,
          "code": "        if req[\"manual_override_active\"]:",
          "explain": "如果用户手标仍然生效（比如用户特意手动调低或早已标学会）...",
          "pitfall": "B"
        },
        {
          "ln": 959,
          "code": "            # 手标仍生效时（如用户手标为学会或手标调低后编辑笔记）保留手标状态，不擅自回弹",
          "explain": "尊重用户手标，不擅自覆盖或回弹。",
          "pitfall": "B"
        },
        {
          "ln": 960,
          "code": "            next_m = cur_m",
          "explain": "分数保持不变。",
          "pitfall": "B"
        },
        {
          "ln": 961,
          "code": "            next_st = cur_st",
          "explain": "状态保持不变。",
          "pitfall": "B"
        },
        {
          "ln": 962,
          "code": "        elif req[\"can_master_auto\"]:",
          "explain": "如果主动验证 + 笔记沉淀双证据都齐了（can_master_auto）...",
          "pitfall": "A"
        },
        {
          "ln": 963,
          "code": "            next_m = max(cur_m, 0.9 if et == \"usable_verified\" else 0.85)",
          "explain": "正式晋升至 0.85（实战验收可达 0.90）！",
          "pitfall": "A"
        },
        {
          "ln": 964,
          "code": "            next_st = \"mastered\"",
          "explain": "状态正式升级为 mastered（已掌握）！",
          "pitfall": "A"
        },
        {
          "ln": 965,
          "code": "        elif cur_st == \"mastered\":",
          "explain": "如果本身已经是 mastered...",
          "pitfall": null
        },
        {
          "ln": 966,
          "code": "            next_m = max(cur_m, MASTERED_AT)",
          "explain": "维持在至少 0.80 以上。",
          "pitfall": null
        },
        {
          "ln": 967,
          "code": "            next_st = \"mastered\"",
          "explain": "保持 mastered。",
          "pitfall": null
        },
        {
          "ln": 968,
          "code": "        else:",
          "explain": "否则说明只完成了单边（比如只写了笔记没做题，或只做题没笔记）...",
          "pitfall": "A"
        },
        {
          "ln": 969,
          "code": "            # 单边完成封顶 0.72，必须同时具备主动验证与关联笔记才能自动进入 mastered",
          "explain": "严守双证据铁律：单边完成最高只能到 0.72！",
          "pitfall": "A"
        },
        {
          "ln": 970,
          "code": "            base = (",
          "explain": "计算本次单边推进后的基准分：",
          "pitfall": "A"
        },
        {
          "ln": 971,
          "code": "                0.62",
          "explain": "写笔记/对话理解/验证起步 0.62...",
          "pitfall": "A"
        },
        {
          "ln": 972,
          "code": "                if et in (\"dialogue_understood\", \"note_written\", \"usable_verified\")",
          "explain": "匹配这三类重度单边事件。",
          "pitfall": "A"
        },
        {
          "ln": 973,
          "code": "                else min(AUTO_PASSIVE_CAP, round(cur_m + (0.08 if et == \"card_recalled\" else 0.12), 3))",
          "explain": "闪卡回忆每次 +0.08、测验每次 +0.12，仍封顶在 0.72。",
          "pitfall": "A"
        },
        {
          "ln": 974,
          "code": "            )",
          "explain": "基准分表达式结束。",
          "pitfall": null
        },
        {
          "ln": 975,
          "code": "            next_m = min(AUTO_PASSIVE_CAP, max(cur_m, base))",
          "explain": "取当前分与基准分的较高者，但最终用 min(0.72, ...) 锁死天花板。",
          "pitfall": "A"
        },
        {
          "ln": 976,
          "code": "            next_st = \"learning\"",
          "explain": "停留在 learning，直到另一条证据补齐再自动升级。",
          "pitfall": "A"
        },
        {
          "ln": 977,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 978,
          "code": "    return round(next_m, 3), next_st",
          "explain": "统一把最终掌握度四舍五入保留 3 位小数，连同新状态返回。",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_dual_track_mastery_and_graph.py",
      "testNames": "test_passive_note_reads_strictly_capped_at_072_without_quiz_or_feynman / test_wrong_answer_decays_manual_mastery_and_clears_on_graduation_or_reoverride",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_dual_track_mastery_and_graph.py -q"
    },
    {
      "id": "c11",
      "num": "11",
      "level": 4,
      "levelLabel": "Lv.4 安全与防线实战",
      "title": "Fail-Closed SSRF 全站出网安检门",
      "fnName": "validate_outbound_url_detail()",
      "file": "backend/app/net_guard.py",
      "lineRange": "L173–L229",
      "what": "全系统发起外部网络请求（抓公开课字幕、联网搜索、调云端大模型、公开网页抽题）前必经的安检总闸：检查网址协议、主机名、IP 地址以及 DNS 解析出的真实 IP，遵循 {{term:fail-closed|默认拒绝原则}} 挡死 {{term:ssrf|SSRF 攻击}}。",
      "userNeed": "用户可以放心把网上找到的公开课程链接或 PDF 链接贴进知络抽题、伴学，不用担心恶意网页暗藏陷阱去扫描你家里的 Wi-Fi 路由器、NAS 或电脑本地服务。",
      "faultIfMissing": "攻击者只要诱导你粘贴一个 `http://127.0.0.1:8765/...`、`file:///C:/...`、或者一个表面看似普通域名却把 DNS 偷偷指到 `192.168.1.1` 的网址，后端就会替他把你内网和本机摸个底朝天！",
      "inputDesc": "url: str（待访问网址），以及显式权限开关 allow_lan（默认关）、allow_loopback（默认关）、resolve_dns（默认开）。",
      "outputDesc": "(是否放行 bool, 错误码 str, 参数字典 dict) — 通过返回 `(True, \"\", {})`，拦下返回 `(False, \"ERR_SSRF_*\", {...})`。",
      "pitfalls": [
        {
          "key": "A",
          "text": "协议白名单与长度上限：网址超过 2048 字符或协议不是 `http`/`https`（比如 `file://` 读本地文件、`ftp://`、`gopher://`）立刻拒之门外。"
        },
        {
          "key": "B",
          "text": "云元数据与本机/局域网主机名黑名单：直接封死云厂商元数据地址（`metadata.google.internal`、`.internal`）、本机回环名（`localhost`、`.localhost`）和局域网后缀（`.local`/`.lan`/`.home`/`.arpa`）。"
        },
        {
          "key": "C",
          "text": "DNS 真实 IP 逐个核验 + Fail-Closed 兜底：哪怕网址写的是一个正规公网域名，也要用 `socket.getaddrinfo()` 查它指向的**每一个**真实 IP——只要其中任意一个落入私网/回环段，或者 DNS 干脆查失败报错，统统默认拒绝绝不侥幸放行！"
        }
      ],
      "hints": [
        "做安全校验千万别只做“字符串黑名单”——如果只检查网址里有没有写 `127.0.0.1`，攻击者注册一个域名把它解析到 `127.0.0.1` 就能轻松绕过，所以必须把 DNS 解析出来的 IP 列表也逐一过一遍 `is_forbidden_ip()`。",
        "看看第 224–227 行：当 DNS 解析抛网络异常时，它返回的不是 `True` 放行，而是 `(False, \"ERR_SSRF_DNS_FAILED\")`，这就是教科书级的 Fail-Closed（默认拒绝）！"
      ],
      "lines": [
        {
          "ln": 173,
          "code": "def validate_outbound_url_detail(",
          "explain": "定义全站出网安检核心函数，返回三元组 (是否放行, 英文错误码, 附加参数)。",
          "pitfall": null
        },
        {
          "ln": 174,
          "code": "    url: str,",
          "explain": "待检验的外部网址字符串。",
          "pitfall": null
        },
        {
          "ln": 175,
          "code": "    *,",
          "explain": "星号要求后面的安全放行开关必须显式具名传入，防手滑传错位置。",
          "pitfall": null
        },
        {
          "ln": 176,
          "code": "    allow_lan: bool = False,",
          "explain": "默认拒绝访问局域网（除非用户在设置里显式允许局域网 WebDAV/Ollama）。",
          "pitfall": null
        },
        {
          "ln": 177,
          "code": "    allow_loopback: bool = False,",
          "explain": "默认拒绝访问本机回环地址。",
          "pitfall": null
        },
        {
          "ln": 178,
          "code": "    resolve_dns: bool = True,",
          "explain": "默认开启真实 DNS 解析核验。",
          "pitfall": null
        },
        {
          "ln": 179,
          "code": "    allow_tun_fake_ip: bool = True,",
          "explain": "允许 DNS 解析命中代理网卡常见的 TUN Fake-IP（198.18.0.0/15），但不允许直接写死该 IP 字面量。",
          "pitfall": null
        },
        {
          "ln": 180,
          "code": ") -> tuple[bool, str, dict[str, Any]]:",
          "explain": "声明返回类型为 (bool, str, dict)。",
          "pitfall": null
        },
        {
          "ln": 181,
          "code": "    \"\"\"Fail-Closed SSRF 校验，返回 `(ok, error_code, params)`。\"\"\"",
          "explain": "文档说明：Fail-Closed SSRF 校验。",
          "pitfall": null
        },
        {
          "ln": 182,
          "code": "    u = str(url or \"\").strip()",
          "explain": "去掉网址两端空白并兜底空值。",
          "pitfall": "A"
        },
        {
          "ln": 183,
          "code": "    if not u:",
          "explain": "空网址直接拦截。",
          "pitfall": "A"
        },
        {
          "ln": 184,
          "code": "        return False, \"ERR_URL_EMPTY\", {}",
          "explain": "返回 ERR_URL_EMPTY。",
          "pitfall": "A"
        },
        {
          "ln": 185,
          "code": "    if len(u) > _MAX_URL_LEN:",
          "explain": "超过 2048 字符的超长异常网址直接拒绝，防内存/正则滥用。",
          "pitfall": "A"
        },
        {
          "ln": 186,
          "code": "        return False, \"ERR_URL_TOO_LONG\", {}",
          "explain": "返回 ERR_URL_TOO_LONG。",
          "pitfall": "A"
        },
        {
          "ln": 187,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 188,
          "code": "    p = urlparse(u)",
          "explain": "用标准库 urlparse 拆解网址的协议、主机、端口和路径。",
          "pitfall": "A"
        },
        {
          "ln": 189,
          "code": "    if p.scheme not in (\"http\", \"https\") or not p.netloc:",
          "explain": "协议白名单：只允许 http 和 https 且必须有主机部分（一刀切挡住 file://、javascript:、ftp://）。",
          "pitfall": "A"
        },
        {
          "ln": 190,
          "code": "        return False, \"ERR_URL_SCHEME_UNSUPPORTED\", {}",
          "explain": "返回不支持协议错误码。",
          "pitfall": "A"
        },
        {
          "ln": 191,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 192,
          "code": "    host = (p.hostname or \"\").strip().lower().rstrip(\".\")",
          "explain": "提取主机名，转小写并去掉末尾多余的点（防止 localhost. 这种末尾加点绕过技巧！）。",
          "pitfall": "B"
        },
        {
          "ln": 193,
          "code": "    if not host:",
          "explain": "主机名为空则拦截。",
          "pitfall": "B"
        },
        {
          "ln": 194,
          "code": "        return False, \"ERR_URL_HOST_INVALID\", {}",
          "explain": "返回 ERR_URL_HOST_INVALID。",
          "pitfall": "B"
        },
        {
          "ln": 195,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 196,
          "code": "    if host in _ALWAYS_BLOCKED_METADATA_HOSTS or host.endswith(\".internal\"):",
          "explain": "第一道黑名单：永久封死云主机元数据域名（如 metadata.google.internal）及所有 .internal 内部域。",
          "pitfall": "B"
        },
        {
          "ln": 197,
          "code": "        return False, \"ERR_SSRF_BLOCKED_HOST\", {\"host\": host}",
          "explain": "返回主机拦截错误码。",
          "pitfall": "B"
        },
        {
          "ln": 198,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 199,
          "code": "    if host in _LOOPBACK_HOSTNAMES or host.endswith(\".localhost\"):",
          "explain": "第二道黑名单：识别 localhost 以及 *.localhost 全部本机回环域名。",
          "pitfall": "B"
        },
        {
          "ln": 200,
          "code": "        if allow_loopback:",
          "explain": "只有明确开了 allow_loopback（如本机合法 Ollama）才放行。",
          "pitfall": "B"
        },
        {
          "ln": 201,
          "code": "            return True, \"\", {}",
          "explain": "允许放行。",
          "pitfall": null
        },
        {
          "ln": 202,
          "code": "        return False, \"ERR_SSRF_BLOCKED_HOST\", {\"host\": host}",
          "explain": "否则直接拦截，绝不让外发请求打回本机！",
          "pitfall": "B"
        },
        {
          "ln": 203,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 204,
          "code": "    if not allow_lan and host.endswith((\".local\", \".lan\", \".home\", \".arpa\")):",
          "explain": "在未允许局域网时，直接拦住 .local / .lan / .home / .arpa 等局域网专用后缀。",
          "pitfall": "B"
        },
        {
          "ln": 205,
          "code": "        return False, \"ERR_SSRF_LAN_BLOCKED\", {\"host\": host}",
          "explain": "返回局域网拦截错误码。",
          "pitfall": "B"
        },
        {
          "ln": 206,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 207,
          "code": "    # IP 字面量直接校验（禁止字面量 Fake-IP）",
          "explain": "注释：如果用户直接填了数字 IP 而不是域名，走字面量检查且禁止 Fake-IP。",
          "pitfall": "C"
        },
        {
          "ln": 208,
          "code": "    ip_cand = host.split(\"%\", 1)[0]",
          "explain": "去掉 IPv6 可能附带的网卡区号后缀（如 %eth0）。",
          "pitfall": "C"
        },
        {
          "ln": 209,
          "code": "    if _try_parse_ip(ip_cand) is not None:",
          "explain": "尝试把主机名当成 IP 地址解析；若成功说明它是纯 IP 字面量。",
          "pitfall": "C"
        },
        {
          "ln": 210,
          "code": "        if is_forbidden_ip(ip_cand, allow_lan=allow_lan, allow_loopback=allow_loopback, allow_tun_fake_ip=False):",
          "explain": "调用 is_forbidden_ip 检查它是不是回环、私网、云元数据 169.254.x.x 或 CGNAT 地址段。",
          "pitfall": "C"
        },
        {
          "ln": 211,
          "code": "            return False, \"ERR_SSRF_BLOCKED_IP\", {\"host\": host}",
          "explain": "命中禁止 IP 段立即拦截！",
          "pitfall": "C"
        },
        {
          "ln": 212,
          "code": "        return True, \"\", {}",
          "explain": "确认是合法公网 IP 后放行。",
          "pitfall": null
        },
        {
          "ln": 213,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 214,
          "code": "    if resolve_dns:",
          "explain": "如果是普通域名且开启了 DNS 解析校验...",
          "pitfall": "C"
        },
        {
          "ln": 215,
          "code": "        try:",
          "explain": "套 try 准备查 DNS，并保证出任何异常都默认拒绝。",
          "pitfall": "C"
        },
        {
          "ln": 216,
          "code": "            port = p.port or (443 if p.scheme == \"https\" else 80)",
          "explain": "确定端口号（https 默认 443，http 默认 80）。",
          "pitfall": null
        },
        {
          "ln": 217,
          "code": "            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)",
          "explain": "向系统查询该域名对应的全部真实 IP 地址记录。",
          "pitfall": "C"
        },
        {
          "ln": 218,
          "code": "            ips = {info[4][0] for info in infos if info and info[4]}",
          "explain": "把解析出的所有 IP 收集去重成集合 ips。",
          "pitfall": "C"
        },
        {
          "ln": 219,
          "code": "            if not ips:",
          "explain": "如果 DNS 什么 IP 都没返回...",
          "pitfall": "C"
        },
        {
          "ln": 220,
          "code": "                return False, \"ERR_SSRF_DNS_EMPTY\", {\"host\": host}",
          "explain": "遵循 Fail-Closed 直接拒绝，绝不赌运气放行。",
          "pitfall": "C"
        },
        {
          "ln": 221,
          "code": "            for ip_s in ips:",
          "explain": "逐个审查该域名解析出来的每一个 IP（防止黑客配一个公网 IP + 一个内网 IP 混水摸鱼）。",
          "pitfall": "C"
        },
        {
          "ln": 222,
          "code": "                if is_forbidden_ip(ip_s, allow_lan=allow_lan, allow_loopback=allow_loopback, allow_tun_fake_ip=allow_tun_fake_ip):",
          "explain": "只要有哪怕一个 IP 落在禁止网段...",
          "pitfall": "C"
        },
        {
          "ln": 223,
          "code": "                    return False, \"ERR_SSRF_DNS_PRIVATE\", {\"host\": host}",
          "explain": "立刻整单拦截，返回 ERR_SSRF_DNS_PRIVATE！",
          "pitfall": "C"
        },
        {
          "ln": 224,
          "code": "        except (socket.gaierror, OSError):",
          "explain": "如果 DNS 查询失败或网络报错...",
          "pitfall": "C"
        },
        {
          "ln": 225,
          "code": "            return False, \"ERR_SSRF_DNS_FAILED\", {\"host\": host}",
          "explain": "默认拒绝并返回 ERR_SSRF_DNS_FAILED。",
          "pitfall": "C"
        },
        {
          "ln": 226,
          "code": "        except Exception:  # noqa: BLE001",
          "explain": "任何意料之外的异常兜底...",
          "pitfall": "C"
        },
        {
          "ln": 227,
          "code": "            return False, \"ERR_SSRF_BLOCKED\", {}",
          "explain": "依然坚决拒绝返回 ERR_SSRF_BLOCKED（宁可误杀不可漏放）。",
          "pitfall": "C"
        },
        {
          "ln": 228,
          "code": "",
          "explain": "（空行）",
          "pitfall": null
        },
        {
          "ln": 229,
          "code": "    return True, \"\", {}",
          "explain": "所有安检关口全部通过，安全放行！",
          "pitfall": null
        }
      ],
      "testFile": "backend/tests/test_ssrf_fail_closed.py",
      "testNames": "test_net_guard_validate_outbound_url_fail_closed",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_ssrf_fail_closed.py -k test_net_guard_validate_outbound_url_fail_closed -q"
    },
    {
      "id": "c12",
      "num": "12",
      "level": 4,
      "levelLabel": "Lv.4 安全与防线实战",
      "title": "后台本地模型绝对禁用锁（防电脑卡死）",
      "fnName": "check_local_model_lock()",
      "file": "backend/app/providers/budget.py",
      "lineRange": "L86–L115",
      "what": "每次准备向本地大模型（如本机 Ollama）发推理请求前执行的“唤醒防盗锁”：除非用户明确把该后台任务或前台对话路由到了这个本地模型，否则直接抛出 403 禁止唤醒！",
      "userNeed": "绝大多数大众用户用的是轻薄本、没有高端显卡，平时主要配云端模型。如果软件后台偷偷跑起本地模型去总结标题、整理记忆或做向量化，电脑会瞬间风扇起飞、内存爆满甚至卡死。",
      "faultIfMissing": "哪怕用户明明在界面选了云端模型，只要电脑里以前装过 Ollama，后台定时记忆整理或自动起标题就会悄悄把几个 GB 的本地模型拉进内存，把整台电脑拖成幻灯片！",
      "inputDesc": "model: dict（待调用的模型配置）、task（任务类型如 chat/summarize）、purpose（细分用途如 mem_consolidate/test）、explicit_override（是否用户当场手动指定）。",
      "outputDesc": "None（合规放行）；一旦越权偷跑本地模型，立刻抛出 403 `ProviderError` 拦截。",
      "pitfalls": [
        {
          "key": "A",
          "text": "精准识别适用范围：云端模型（如 GPT/DeepSeek/Qwen）不归这把锁管，直接放行；用户自己在设置页点“测试连接”（`purpose == \"test\"`）也必须放行，不然用户测不了自己刚配好的 Ollama。"
        },
        {
          "key": "B",
          "text": "把五花八门的后台用途归并严管：像 `mem_consolidate`、`mem_extract`、`title`、`compact`、`embed`、`rerank` 等全部归入后台辅助任务（`bg_task`）；只要落入后台任务，哪怕传了 `explicit_override` 也不认账，必须精确匹配 `routes.get(bg_task) == mid` 才放行！"
        },
        {
          "key": "C",
          "text": "前台对话允许显式切换，但仍禁隐式偷跑：非后台任务（比如主对话窗）若用户当场手动点了某本地模型（`explicit_override=True`）允许放行；否则必须检查该模型是否真的在用户有效路由表里，没路由照样 403 拦下。"
        }
      ],
      "hints": [
        "留意代码里把“后台辅助任务”和“前台主对话”分开对待的优先级：先把 `bg_task` 的判断放在 `if explicit_override:` 前面——这样后台任务就绝对不可能靠一个 override 开关蒙混过关！",
        "看第 101 行那条三段 `or` 链：它先查映射表 `_PURPOSE_TO_BG_TASK`，再兜底任何 `mem_` 开头的记忆任务，最后再兜底 `task` 参数本身，滴水不漏地把所有后台任务一网打尽。"
      ],
      "lines": [
        {
          "ln": 86,
          "code": "def check_local_model_lock(",
          "explain": "定义后台本地模型禁用锁函数（ADR-0005 核心不变量）。",
          "pitfall": null
        },
        {
          "ln": 87,
          "code": "    model: dict | None,",
          "explain": "即将被调用的模型信息字典。",
          "pitfall": null
        },
        {
          "ln": 88,
          "code": "    *,",
          "explain": "星号强制后面参数具名传递。",
          "pitfall": null
        },
        {
          "ln": 89,
          "code": "    task: str | None = None,",
          "explain": "任务槽位名（如 chat / summarize / embed）。",
          "pitfall": null
        },
        {
          "ln": 90,
          "code": "    purpose: str | None = None,",
          "explain": "具体调用目的（如 mem_consolidate / title / test）。",
          "pitfall": null
        },
        {
          "ln": 91,
          "code": "    explicit_override: bool = False,",
          "explain": "前台是否由用户当场显式点名使用该模型（默认 False）。",
          "pitfall": null
        },
        {
          "ln": 92,
          "code": ") -> None:",
          "explain": "通过不返回值，违规直接抛异常中止调用。",
          "pitfall": null
        },
        {
          "ln": 93,
          "code": "    \"\"\"后台本地模型绝对禁用锁：未显式路由本地模型时，禁止向本机 Ollama 等推理端口发起任何请求。\"\"\"",
          "explain": "文档说明：未显式路由本地模型时，禁止向本机推理端口发任何请求。",
          "pitfall": null
        },
        {
          "ln": 94,
          "code": "    from . import registry as _reg",
          "explain": "延迟导入 registry 模块，避免模块间循环引用。",
          "pitfall": null
        },
        {
          "ln": 95,
          "code": "    if not _reg.is_local_model(model):",
          "explain": "先判断这个模型是不是本地模型（如 Ollama / 本机端口）；如果是云端 API 模型...",
          "pitfall": "A"
        },
        {
          "ln": 96,
          "code": "        return",
          "explain": "直接放行，这把锁只管本地模型。",
          "pitfall": "A"
        },
        {
          "ln": 97,
          "code": "    p_low = str(purpose or \"\").strip().lower()",
          "explain": "把 purpose 统一去空白转小写方便比对。",
          "pitfall": "A"
        },
        {
          "ln": 98,
          "code": "    if p_low == \"test\":",
          "explain": "如果这次是用户在设置里主动点的“测试连接”按钮...",
          "pitfall": "A"
        },
        {
          "ln": 99,
          "code": "        return",
          "explain": "放行！不能把用户自己的连通性测试给锁死。",
          "pitfall": "A"
        },
        {
          "ln": 100,
          "code": "    t_low = str(task or \"\").strip().lower()",
          "explain": "把 task 统一去空白转小写。",
          "pitfall": null
        },
        {
          "ln": 101,
          "code": "    bg_task = _PURPOSE_TO_BG_TASK.get(p_low) or (\"memory\" if p_low.startswith(\"mem_\") else \"\") or (t_low if t_low in _AUX_BG_TASKS else \"\")",
          "explain": "三重兜底识别“是不是后台辅助任务”：先查用途映射表，再兜所有 mem_ 开头记忆任务，再查是否属于 _AUX_BG_TASKS。",
          "pitfall": "B"
        },
        {
          "ln": 102,
          "code": "    mid = str((model or {}).get(\"id\") or \"\")",
          "explain": "取出待调用模型的唯一 ID。",
          "pitfall": null
        },
        {
          "ln": 103,
          "code": "    routes = _reg.get_routes()",
          "explain": "读取用户当前保存的模型任务路由配置表。",
          "pitfall": null
        },
        {
          "ln": 104,
          "code": "    if bg_task:",
          "explain": "如果判定为后台辅助任务（注意排在 explicit_override 之前，优先级最高！）...",
          "pitfall": "B"
        },
        {
          "ln": 105,
          "code": "        if routes.get(bg_task) != mid:",
          "explain": "严格核对：用户是否明确把这个后台槽位分配给了当前本地模型 ID？",
          "pitfall": "B"
        },
        {
          "ln": 106,
          "code": "            raise ProviderError(",
          "explain": "只要不是用户亲自指派给它的，立刻抛 403 阻止偷跑！",
          "pitfall": "B"
        },
        {
          "ln": 107,
          "code": "                \"ERR_PROVIDER_LOCAL_LOCK_BG\",",
          "explain": "抛出结构化错误码 ERR_PROVIDER_LOCAL_LOCK_BG。",
          "pitfall": "B"
        },
        {
          "ln": 108,
          "code": "                status_code=403,",
          "explain": "HTTP 状态码 403（禁止执行）。",
          "pitfall": null
        },
        {
          "ln": 109,
          "code": "                params={\"task\": bg_task},",
          "explain": "附带具体被拦截的后台任务名，方便定位排查。",
          "pitfall": null
        },
        {
          "ln": 110,
          "code": "            )",
          "explain": "异常构造结束。",
          "pitfall": null
        },
        {
          "ln": 111,
          "code": "        return",
          "explain": "用户确实显式把该后台任务路由给了这个本地模型，放行返回。",
          "pitfall": "B"
        },
        {
          "ln": 112,
          "code": "    if explicit_override:",
          "explain": "走到这里说明是前台交互任务；如果用户当场手动点名选了这个本地模型...",
          "pitfall": "C"
        },
        {
          "ln": 113,
          "code": "        return",
          "explain": "尊重用户当场选择，放行。",
          "pitfall": "C"
        },
        {
          "ln": 114,
          "code": "    if not is_local_model_explicitly_routed(mid, t_low or \"chat\", routes=routes):",
          "explain": "既非当场点名，又没在有效路由表里找到它...",
          "pitfall": "C"
        },
        {
          "ln": 115,
          "code": "        raise ProviderError(\"ERR_PROVIDER_LOCAL_LOCK_UNROUTED\", status_code=403)",
          "explain": "同样抛出 403 ERR_PROVIDER_LOCAL_LOCK_UNROUTED，绝不允许任何隐式回退偷偷唤醒本地模型！",
          "pitfall": "C"
        }
      ],
      "testFile": "backend/tests/test_budget_and_local_lock.py",
      "testNames": "test_background_local_model_absolute_lock_zero_ollama_requests",
      "testCmd": "$env:PYTHONPATH='backend'; $env:KW_TESTING='1'; $env:KW_DATA='.pytest_tmp/ob_data'; $env:KW_VAULT='.pytest_tmp/ob_vault'; backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_budget_and_local_lock.py -k test_background_local_model_absolute_lock -q"
    }
  ],
  "glossary": [
    {
      "id": "frontend",
      "term": "前端",
      "en": "Frontend",
      "category": "基础架构",
      "plain": "软件里用户眼睛看得到、鼠标点得到的那一层（按钮、文字、弹窗、排版），像餐厅里装修整洁的迎客大厅。",
      "repo": "本仓库的 frontend/ 目录（index.html + css/ + js/）就是全部前端界面。"
    },
    {
      "id": "backend",
      "term": "后端",
      "en": "Backend",
      "category": "基础架构",
      "plain": "藏在幕后默默干重活的程序，负责算分数、读写硬盘文件、查数据库、调用 AI 模型和做安全安检，就像餐厅里的后厨。",
      "repo": "本仓库的 backend/app/ 目录用 Python + FastAPI 实现全部后端逻辑。"
    },
    {
      "id": "api",
      "term": "API 接口",
      "en": "Application Programming Interface",
      "category": "前后端通信",
      "plain": "前端和后端之间提前约定好的“点菜窗口”。前端按固定地址和格式递单子，后端照单做好再把结果递出来。",
      "repo": "例如前端调用 POST /api/notes/create，后端 backend/app/api/notes.py 就负责新建一篇笔记。"
    },
    {
      "id": "route",
      "term": "路由",
      "en": "Route / Router",
      "category": "前后端通信",
      "plain": "后端的“前台分诊台”：根据请求网址（如 /api/notes/write 还是 /api/learn/cards/due），把活精准派给对应的处理函数。",
      "repo": "backend/app/main.py 一次性挂载了 backend/app/api/ 下的 11 个业务路由模块。"
    },
    {
      "id": "http-json",
      "term": "HTTP 与 JSON",
      "en": "HTTP & JSON",
      "category": "前后端通信",
      "plain": "HTTP 是浏览器和服务器说话的交通规则（GET 拿数据、POST 新建、PUT 覆盖写、DELETE 删除）；JSON 是它们传纸条时用的统一键值对文本格式。",
      "repo": "前后端传笔记和复习卡都走 JSON，例如 {\"rating\": 3} 表示“这次闪卡选了良好”。"
    },
    {
      "id": "sse",
      "term": "SSE 流式推送",
      "en": "Server-Sent Events",
      "category": "前后端通信",
      "plain": "一种让后端像“接水管”一样把文字一段段实时推给前端的技术，不用等 AI 全部想完才一次性弹出整篇回答。",
      "repo": "对话流式打字机（backend/app/api/chat.py 的 _sse）和磁盘变更通知（/api/notes/events）都靠 SSE。"
    },
    {
      "id": "sqlite",
      "term": "SQLite 数据库与 WAL",
      "en": "SQLite & Write-Ahead Logging",
      "category": "数据与存储",
      "plain": "把成千上万条结构化记录整齐存进电脑里单个 .sqlite 文件的轻量数据库；WAL（预写日志）模式允许边读边写、减少卡顿和损坏风险。",
      "repo": "backend/app/db.py 负责打开 kw.sqlite、开启 WAL 并按 PRAGMA user_version 自动升级表结构。"
    },
    {
      "id": "fts",
      "term": "全文索引",
      "en": "Full-Text Search (FTS5)",
      "category": "数据与存储",
      "plain": "就像厚书后面的“按词检字表”，提前把每篇笔记里的词拆好建表，搜关键词时不用逐个打开几千个文件也能毫秒出结果。",
      "repo": "backend/app/db.py 用 SQLite FTS5 trigram 为 notes_fts、chunks_fts、messages_fts 建立中文友好索引。"
    },
    {
      "id": "pure-function",
      "term": "纯函数",
      "en": "Pure Function",
      "category": "基础架构",
      "plain": "只看你给它的输入、算出一个结果就返回，绝不偷偷改硬盘、连网络或改外部变量的函数；同样输入永远得同样输出，最适合新人第一天读。",
      "repo": "backend/app/vault/parser.py 的 split_frontmatter、split_link_inner 与 fsrs.py 的 forgetting_curve 都是典型纯函数。"
    },
    {
      "id": "edge-case",
      "term": "边界坑点",
      "en": "Edge Case",
      "category": "工程质检与安全",
      "plain": "平时少见但一旦碰到就会让程序崩溃或出错的“刁钻情况”，比如空字符串、文件名带问号、熬夜过零点、断电写一半等。",
      "repo": "本学习站第 03 板块的 12 道闯关题，每一道都会带你亲手揪出真实源码里防过的边界坑点。"
    },
    {
      "id": "error-code",
      "term": "异常与英文错误码",
      "en": "Exception & ERR_* Code",
      "category": "工程质检与安全",
      "plain": "程序遇到非法情况时主动“拉响警报”停下来。本项目规定后端只抛统一英文错误码（如 ERR_VAULT_PATH_TRAVERSAL），再由前端按当前语言翻译成中文或英文提示。",
      "repo": "定义在 backend/app/errors.py，前端翻译映射在 frontend/js/i18n_errors.js。"
    },
    {
      "id": "pytest",
      "term": "自动化测试",
      "en": "Automated Tests (pytest)",
      "category": "工程质检与安全",
      "plain": "一群永不疲倦的“机器人质检员”。每改完代码就跑一遍，自动模拟正常和刁钻操作，确认老功能没被意外改坏。",
      "repo": "backend/tests/ 里放着 60 多份 pytest 测试文件，外加 scripts/preflight.py 四层自动化门禁。"
    },
    {
      "id": "gitignore",
      "term": "Git 与忽略清单",
      "en": "Git & .gitignore",
      "category": "工程质检与安全",
      "plain": "Git 是给代码拍“历史快照”的版本管理工具；.gitignore 是“绝不上传清单”，专门把个人笔记、密钥、数据库和临时缓存挡在代码仓库外面。",
      "repo": "根目录 .gitignore 明确屏蔽了 backend/data/、backend/vault/、secrets.dpapi 和派生目录 mobile/www/。"
    },
    {
      "id": "venv",
      "term": "Python 虚拟环境",
      "en": "Virtual Environment (.venv)",
      "category": "基础架构",
      "plain": "专门为当前项目隔出来的“独立工具箱”，里面装着本项目需要的所有第三方 Python 扩展包，避免跟电脑里其他软件的版本打架。",
      "repo": "本仓库统一使用 backend/.venv/Scripts/python.exe 运行后端和测试。"
    },
    {
      "id": "env-var",
      "term": "环境变量",
      "en": "Environment Variable",
      "category": "基础架构",
      "plain": "启动程序前贴在门上的“临时工作条”，告诉程序今天按什么模式跑——比如 KW_TESTING=1 表示“现在是测试模式，严禁碰用户真实数据目录”。",
      "repo": "backend/app/config.py 通过 KW_TESTING、KW_DATA、KW_VAULT 实现测试与真实数据的硬隔离。"
    },
    {
      "id": "atomic-write",
      "term": "原子写入",
      "en": "Atomic Write",
      "category": "数据与存储",
      "plain": "保存重要文件时不直接抹掉旧文件，而是先在旁边写好一张完整的临时草稿，确认写全后再“瞬间换名替换”，哪怕写到一半断电，旧文件也完好无损。",
      "repo": "backend/app/vault/store.py 的 _atomic_write() 守护每一篇笔记的安全落盘。"
    },
    {
      "id": "path-traversal",
      "term": "路径穿越",
      "en": "Path Traversal (../)",
      "category": "工程质检与安全",
      "plain": "攻击者在文件名里偷偷塞入 ../../ 企图跳出笔记目录、去偷看或篡改电脑其他文件夹的漏洞手法。",
      "repo": "backend/app/vault/store.py 的 _norm_rel() 逐段拦死 ..、盘符、隐藏目录与越界符号链接。"
    },
    {
      "id": "ssrf",
      "term": "SSRF 攻击",
      "en": "Server-Side Request Forgery",
      "category": "工程质检与安全",
      "plain": "骗后端服务器去访问本不该访问的内网地址（比如家里路由器 192.168.1.1 或本机端口 127.0.0.1），借后端之手窥探内部网络。",
      "repo": "backend/app/net_guard.py 的 validate_outbound_url_detail() 在所有外发网络请求前把关。"
    },
    {
      "id": "fail-closed",
      "term": "默认拒绝原则",
      "en": "Fail-Closed",
      "category": "工程质检与安全",
      "plain": "安全领域的保底铁律：遇到看不懂、解析失败或出错的情况时，宁可先拦下拒绝，也绝不睁一只眼闭一只眼放行。",
      "repo": "net_guard.py DNS 解析失败直接拦截、config.py 读隐私设置报错时自动切回最严断网模式，都是 Fail-Closed。"
    },
    {
      "id": "loopback",
      "term": "回环地址",
      "en": "Loopback (127.0.0.1 / localhost)",
      "category": "前后端通信",
      "plain": "电脑用来“自己跟自己说话”的专用门牌号。绑定 127.0.0.1 后，只有你这台电脑上的浏览器能连到后端，外网陌生人根本连不进来。",
      "repo": "start.bat 默认绑定 127.0.0.1:8765，backend/app/main.py 校验请求来源是否来自本机回环。"
    },
    {
      "id": "cors",
      "term": "跨源资源共享",
      "en": "CORS",
      "category": "前后端通信",
      "plain": "浏览器的安保规则：默认不让来路不明的陌生网页偷偷调用你本地电脑上运行的后端接口，除非后端明确点头放行该来源。",
      "repo": "backend/app/main.py 用 _LOOPBACK_ORIGIN_RE 与 _guard_sensitive_local_origins 中间件严控来源。"
    },
    {
      "id": "markdown-fm",
      "term": "Markdown 与 Frontmatter",
      "en": "Markdown & YAML Frontmatter",
      "category": "知络专有概念",
      "plain": "Markdown 是用简单符号（# 标题、**加粗**）写排版的纯文本笔记；Frontmatter 是笔记最开头夹在两行 --- 之间的属性卡片（记录标题、标签、别名）。",
      "repo": "知络规定硬盘上的 .md 文件是笔记唯一真相来源，由 backend/app/vault/parser.py 负责解析。"
    },
    {
      "id": "wikilink",
      "term": "双链",
      "en": "Wikilink ([[...]])",
      "category": "知络专有概念",
      "plain": "在笔记正文里用双方括号 [[另一篇笔记]] 直接连到其他笔记的写法（支持 #标题 锚点和 |别名），让零散笔记织成一张网。",
      "repo": "由 parser.py 的 split_link_inner() 拆解，store.py 的 rename_note() 在改名时自动同步改写全库双链。"
    },
    {
      "id": "fsrs",
      "term": "FSRS 间隔重复",
      "en": "Free Spaced Repetition Scheduler",
      "category": "知络专有概念",
      "plain": "现代科学的记忆复习算法：根据你每次背完闪卡点的“重来/困难/良好/简单”，动态推算记忆稳固度并安排恰到好处的下次复习间隔。",
      "repo": "完整数学公式与排期逻辑位于 backend/app/learn/fsrs.py。"
    },
    {
      "id": "staging-drafts",
      "term": "草稿箱把关",
      "en": "Staging Drafts Box",
      "category": "知络专有概念",
      "plain": "知络的“人工验货区”原则：所有 AI 生成的新笔记、复习卡和练习题都不准直接改正式仓库，必须先放进草稿箱等你预览点“确认入库”。",
      "repo": "唯一事实源为 SQLite 的 study_drafts 表，核心实现在 backend/app/learn/drafts.py。"
    },
    {
      "id": "dual-evidence",
      "term": "双证据评估",
      "en": "Dual-Evidence Mastery",
      "category": "知络专有概念",
      "plain": "防刷分规则：只打开笔记扫两眼最多算 0.72 熟练度，必须既有笔记沉淀又经过测验/闪卡/费曼口述主动验证，系统才会自动把概念晋升为“已掌握”。",
      "repo": "状态机核心实现在 backend/app/graph/graph.py 的 _apply_mastery_transition()。"
    }
  ]
};
