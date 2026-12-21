# 27: 知识网三级真实拓扑（学科 → 分支 Tag → 具体笔记）与 Obsidian 专业图谱工作台

**What to build:** 将知识网升级为兼顾 Obsidian 直觉手感与知络双轨学习闭环的专业知识图谱工作台：在不污染 `concepts` 表、不影响今日主线与掌握度统计的前提下，后端在 `_enrich_graph_export()` 增量输出严格隔离私密目录的 `note_nodes`（全部可见笔记）、`note_links`（笔记间真实 `[[双链]]`）与 `unresolved_links`（未创建双链虚线占位节点），并确保多层 `#学科/分支/概念` 中间分支节点（`tag_group`）在存在活跃后代时默认可见、在脉络树中按父→子正确展开；前端在知识网画布与列表视图构建「L1 学科总节点 → L2 小分支 Tag / 概念节点 → L3 具体笔记叶节点 / 未创建双链」真实三级拓扑，默认采用智能三级策略（笔记数 `<= 120` 展开完整三级，大库自动收拢到分支层并支持点击逐分支展开）且默认包含无 `#Tag` 笔记（按目录归属学科，可一键隐藏），同时支持「学科→分支→笔记 / 学科→分支 / 纯笔记双链」三档模式切换、双击直达笔记与一键新建未创建双链、Obsidian 风格组合查询（`tag:` / `path:` / `subject:` / `-排除`）、自定义矿物墨色组着色、显示与力导向物理滑块（含 `graph_worker.js` 参数透传）、`1/2/3` 跳与入/出链方向过滤、生长时间轴回放，以及桌面右键/手机长按快捷上下文菜单。

**Blocked by:** 09: 概念掌握度双轨状态机（双证据从严 + 用户手标掌握 + 错题温和回落）与清爽知识网

**Status:** resolved

- [x] 后端 `export_graph(enriched=True)` 与 `GET /api/graph` 保持向后兼容，增量输出 `note_nodes`、`note_links`、`unresolved_links` 与结构可见性元数据，且 `_private/`、`_memories/`、`.conflict` 与归档笔记及其双向链接与未解析引用全部硬隔离零泄露。
- [x] 多段层级标签（如 `#数学/微积分/泰勒展开`）的中间分支节点（`tag_group`）在下方挂有在学概念或笔记时默认可见，且脉络树对 `part` 边按 `父 → 子` 正确展开为「L1 学科总节点 → L2 分支 Tag / 概念 → L3 具体笔记叶节点」清晰层级。
- [x] 前端知识网支持「学科→分支→笔记」「学科→分支」「纯笔记双链」三档视图模式与智能三级默认值（`<= 120` 篇展开三级，大库收至分支并支持按节点懒展开），默认包含无 Tag 笔记（可一键隐藏），支持显示/隐藏未创建双链虚线节点（点击/双击一键新建 `.md` 笔记）、双击笔记节点直达原文与三级列表视图。
- [x] 补齐 Obsidian 专业图谱控制项：组合查询语法（`#tag` / `tag:` / `path:` / `subject:` / `-排除`）与学科快捷筛选、自定义矿物墨色组着色、方向箭头/文字阈值/节点尺寸/连线粗细与时间轴生长回放、`graph_worker.js` 中心引力/排斥力/连线弹力/连线距离实时滑块、`1/2/3` 跳与入/出链方向局部视野，以及桌面右键/手机长按快捷上下文菜单。
- [x] 完整补齐 `zh-CN` / `en` 双语文案（`i18n_ui_en.js`，严禁触碰冻结的 `i18n_phrases.js`），严守 CSS `@layer`、零 `backdrop-filter`、零业务 `!important`、零新增裸 `z-index >= 50`、零彩色系统 Emoji 与手机端底部圆形功能球 `>= 96px` 留白；通过新增单元测试、完整四层 `scripts/preflight.py` 门禁及 `verify-knowweave` 桌面(`1440×900`)/手机(`390×844`)双视口验收。

## Comments

### Implementation & Verification Evidence

- **Backend Projection & Privacy Boundary:**
  - `backend/app/graph/graph.py`: `_enrich_graph_export()` appends `note_nodes`, `note_links`, `unresolved_links`, and concept metadata (`is_tag_branch`, `has_active_descendant`, `created`) without polluting `concepts` or breaking existing mastery/planner invariants; `_private/`, `_memories/`, `.conflict`, archived notes, media embeds, and private-note wikilinks/titles are hard-isolated.
  - `backend/app/graph/auto_link.py`: `subgraph_for_note()` adds privacy-filtered `in_notes` and `out_notes`.
- **Frontend 3-Tier Topology & Obsidian Workbench:**
  - `frontend/js/graph_topology.js`: pure projection engine (`buildGraphProjection` with `AUTO_FULL_NOTE_LIMIT = 120`, `auto/full/branch/notes` tiers), Obsidian query parser (`#tag`, `tag:`, `path:`, `subject:`, `file:`, `is:`, `-negation`), 7-color mineral ink group evaluator (`evaluateGroupColor`), and directional local neighborhood BFS (`computeLocalNeighborhood`, `1..3` hops, `both/in/out`, reversing `part` edges).
  - `frontend/js/graph_worker.js`: configurable `forces` (`center`, `repel`, `link`, `distance`), per-node `anchorWeight`, and 3-tier edge rest-lengths/stiffness.
  - `frontend/js/graph_view.js` & `frontend/css/app.css` (`@layer views`) & `frontend/js/i18n_ui_en.js`: L1 Subject Hubs (double-ring + mastery arc + collapse/expand), L2 Branch Tag diamonds (`#`) & Concept mastery rings, L3 Note Leaf rounded squares & dashed Unresolved Link ghosts (double-click to open/create), 4-group accordion workbench panel (dynamically anchored below mobile HUD above Function Ball), timelapse playback bar, right-click/long-press context menu, specialized L1/L3/Ghost drawers, and 3-tier indented list view.
- **Automated Gate & Live Dual-Viewport Proof:**
  - Full 4-layer `scripts/preflight.py`: **`[PREFLIGHT OK]`** in `308.74s` — `504 passed, 1 skipped` (including new `backend/tests/test_graph_three_tier_and_obsidian_parity.py`), `eval_suite` `33/33`, `179` frontend/mobile/Android files SHA-256 identical, `48` JS ESM modules valid, `0` active blur, `0` business `!important`, `0` unlayered CSS, `0` undefined `var(--*)`, `0` new bare `z-index >= 50`, `0` color Emoji, full-site EN zero-CJK Chromium gate passed, Layer 4 dual-viewport 7/7 clean (`0` errors, `0px` overflow).
  - Independent `verify-knowweave` runs (`t27-v3`, `t27-v4`, `t27-v5`) visually inspected on Desktop (`1440×900`) & Mobile (`390×844`) across zh-CN & EN (`0` console/page/http errors; cleanup verified).
