# Knowledge graph

The `知识网` view visualizes concepts and typed relationships in `脉络树`, `关联图`, and `列表` layouts, defaults to hiding unlearned planned nodes, supports live search, and lets learners add new concept nodes.

## Sub-features

- `graph-load` mounts `#graphCanvas` cleanly and keeps `#graphNodeCountLbl` hidden/empty (zero `已藏 N 未学` chrome clutter, enforced by `U6_GRAPH_STALE_HIDDEN_TEXT`).
- `graph-three-tier-topology` projects `L1 学科总节点` → `L2 分支 Tag / 原子概念` → `L3 具体笔记叶节点 / 待创建双链` (auto-expanding all 3 tiers when notes `<= 120`, collapsing to branches on large vaults with click-to-expand, and including untagged notes by default with `#gShowUntaggedChk` / `#gShowUnresolvedChk` / `#gTierSeg` toggles).
- `graph-layouts` switches between `脉络树` (`tree`), `关联图` (`force`), and `列表` (`list`) modes.
- `graph-display-toggles` opens `#graphDisplayPanel` (4 collapsible `<details>` groups: `层级与筛选`, `分组着色`, `显示与回放`, `物理引擎（关联图）`) supporting `#gTierSeg`, `#gSubjectFilterSelect`, `1/2/3` hops + `#gScopeDirSeg` (`both/in/out`), `#gShowUnlearnedChk`, `#btnAddColorGroup`, `#btnGraphTimelapse`, and force sliders (`#gForceCenter`, `#gForceRepel`, `#gForceLink`, `#gForceDist`).
- `graph-add-concept` creates a new concept via `#btnAddConcept` modal, persists it in `/api/graph`, and triggers `#graphAchievementBadge` + canvas pulse feedback (respecting `prefers-reduced-motion`).
- `graph-manual-mastery` opens `#graphDrawer` on any node to adjust mastery via `#btnMarkConceptMastered` ("标为学会"), `#graphMasterySlider` (`0..100%`), or status buttons (`[data-set-node-st]`), persisting `user_manual_mastery` via `record_concept_event()` and displaying dual-track attribution & wrong-debt decay reasons in `#graphMasteryAttribution`.
- `graph-search` filters nodes through `#gQuickSearchInp` with Obsidian-style query syntax (`#tag`, `tag:`, `path:`, `subject:`, `is:`, `-exclude`) and `#btnGraphClearSearch`.

## How to get to it (user POV)

- Click `知识网` (`#mainNav button[data-view="graph"]`) in the desktop sidebar.
- Press `Ctrl+K` and select `打开知识网`.
- Navigate directly to `/?view=graph`.
- On mobile (`<= 860px`), tap `.kw-mob-menu-btn` and pick `知识网` (`#sidebar.mob-open #mainNav button[data-view="graph"]`).

## Driving it with kw_verify

Preconditions:

- Isolated instance launched with `--seed-demo` (`onboarded: true`) and healthy per `kw_verify.py doctor`.
- Seeded graph contains 14 concepts + 2 idea nodes (including 2 unlearned `new` nodes: `傅里叶变换` and `主成分分析`).

- **Open knowledge graph.** Run `goto "/?lang=zh-CN"`, click `#mainNav button[data-view="graph"]`, and `wait_visible "#graphCanvas"`. `#graphEmptyState` remains hidden and `ui_audit` confirms zero `已藏` chrome clutter and healthy `#graphCanvas` dimensions (`U6`/`U11`).
- **Toggle display popover & unlearned nodes.** Click `#btnGraphDisplayToggle`, `wait_visible "#graphDisplayPanel"`, assert `#gShowUnlearnedChk` is initially unchecked, then run `{"action": "check", "selector": "#gShowUnlearnedChk"}` and capture `graph-unlearned-shown` screenshot. The node count label reflects previously hidden planned nodes.
- **Switch to list view.** Click `#gLayoutSeg button[data-l="list"]` and wait for seeded concept names (`傅里叶级数`, `欧拉公式`) to render as readable DOM text; capture `graph-list.aria.txt` and `graph-list.png`.
- **Add a new concept.** Click `#btnAddConcept`, `wait_visible "#gcName"`, fill `#gcName` with `"拉普拉斯变换"`, fill `#gcSubj` with `"数学"`, fill `#gcSum` with `"将微分方程转为代数方程"`, click `#btnConfirmAddConcept`, and wait for `#modalRoot` hidden.
- **Verify persistence.** Run `api_check` on `/api/graph` containing `"拉普拉斯变换"`, then search `"拉普拉斯变换"` in `#gQuickSearchInp` in list mode and assert `"拉普拉斯变换"` is visible.
- **Proof.** Capture `graph-canvas.png`, `graph-list.aria.txt`, and `graph-added.png`.

## Gotchas

- `showUnlearned` defaults to `false` (`PRODUCT.md` requirement). On a completely blank instance with zero learned/note concepts, `#graphEmptyState` is intentionally displayed instead of nodes.
- Canvas rendering (`#graphCanvas`) uses a Web Worker + WASM physics core (`frontend/wasm/physics.wasm`) and does not expose individual graph nodes to the ARIA tree; switch to `列表` (`#gLayoutSeg button[data-l="list"]`) plus `api_check /api/graph` to assert concept text deterministically alongside canvas screenshots.
- Switching away from `知识网` calls `graph.hide()` and tears down the canvas animation loop; reopen the view cleanly if testing cross-view navigation.
