# KnowWeave Perceptual UI Audit Rubric (`U1`–`U12`)

This rubric equips human-simulating AI testers with **human-grade visual and ergonomic observation** across desktop (`1440×900`) and mobile (`390×844`). Functional checks (`console_errors == 0`, element exists) never prove a UI looks clean or feels right.

Every UI-touching verification run combines:
1. **Mechanical DOM / geometry / motion patrol** (`kw_verify.py ui-patrol` and `drive` step `ui_audit` / `check_tab_jump` / `check_multiline` / `check_chevron`, implemented in [`scripts/ui_probes.py`](./scripts/ui_probes.py)).
2. **Eyes-on screenshot inspection** — open the captured PNGs from `.scratch/verify-knowweave/<run-id>/ui-patrol/` via `read_file` and inspect every view against the visual criteria below before declaring pass.

## The 12 Observation Dimensions (`U1`–`U12`)

| Code | Target State (What Good Looks Like) | Automated Probe (`ui_probes.py`) | Eyes-On Screenshot Check (`read_file`) |
| --- | --- | --- | --- |
| **`U1` Box Fit & Clipping** | Zero horizontal overflow; every tab/subtab fits its bar cleanly without right-edge fade clipping; numeric counters render as clean accent numbers without sharp clipped rectangles; note tags stay compact (`<= 30px`). | `U1_OVERFLOW_X`, `U1_SUBTAB_CLIPPED`, `U1_COUNTER_RECT_CLIP`, `U1_COUNTER_CLIPPED`, `U1_NOTE_TAG_OVERSIZED` | Scan right edges of tab strips, badge corners, and pill padding for awkward truncation or oversized hollow pills. |
| **`U2` Tooltip Hygiene** | Hovering a collapsed sidebar item shows one warm right-aligned bubble; interactive controls never pair `[data-tip]` with native `[title]`; decorative visuals (hero astrolabe) stay tooltip-free. | `U2_DUAL_TIP_ATTR`, `U2_ASTROLABE_TITLE`, `U2_COLLAPSED_DUAL_TOOLTIP`, `U2_COLLAPSED_NATIVE_TITLE` | Confirm collapsed-rail hover screenshot shows one crisp bubble with zero stacked dark/native boxes. |
| **`U3` Unified Custom Controls** | Every visible `<select>` uses KnowWeave's custom `.kw-select-wrap` dropdown; color picking uses the custom HSV picker (zero OS native black-bordered dropdowns or color inputs). | `U3_RAW_SELECT`, `U3_RAW_COLOR_INPUT` | Check dropdowns inside modals (`网课` speed/import, `今日` modals, `对话` inspector) match KnowWeave's matte rounded style. |
| **`U4` Chevrons & Icon Spacing** | Icons and labels never overlap (`gap >= 4px`); every disclosure chevron rotates/flips on click and follows physical open direction (downward dropdown rests `∨` -> opens `∧`; bottom-anchored upward popover rests `∧` -> opens `∨`). | `U4_ICON_TEXT_OVERLAP`, `U4_ICON_TEXT_CROWDED`, `U4_CHEVRON_STATIC` | Spot-check fold headers (`折叠 ∧`, Settings `<details>`, model picker) for crisp alignment and truthful direction. |
| **`U5` Zero Sibling Duplication** | Adjacent menus and panels own distinct jobs: desktop `+` menu omits `切换模型` (already in composer bar); `+` and topbar `⋯` share zero duplicate items; `自定义知络` links to `讲解习惯` instead of embedding a second editor. | `U5_PLUS_MENU_DUP_MODEL`, `U5_MENU_SIBLING_OVERLAP`, `U5_CUSTOM_DUP_HABITS` | Compare visible controls on the same screen; flag any action repeated twice within one glance. |
| **`U6` Quiet Resting Text** | Zero stale debug/hidden chrome (`已藏` on Graph, `mock_embed` on KB, raw `ERR_*`, plaintext LAN IPs); `#ctx-ring-0` stays a bare circle without box or `%`; Practice topic input stays free of daily task strings; helper prose stays concise and scannable instead of dense jargon walls. | `U6_GRAPH_STALE_HIDDEN_TEXT`, `U6_CTX_RING_TEXT_CLUTTER`, `U6_CTX_RING_BOXED`, `U6_PRACTICE_TASK_LEAK`, `U6_RAW_ERR_CODE`, `U6_MOCK_EMBED_LEAK`, `U6_TEXT_WALL`, `U6_MOB_SETTINGS_NOISY_GROUP_HD` | Read the screen as a first-time learner: flag any paragraph that looks like a wall of unexplained jargon or redundant chrome labels. |
| **`U7` Smooth Motion & Zero Click-Jump** | Clicking sibling tabs causes `<= 1.5px` layout shift (no bold-width bounce or scrollbar jump); view transitions and folds glide smoothly with GPU transforms and zero active `backdrop-filter`. | `U7_TAB_CLICK_JUMP`, `U7_BACKDROP_FILTER_ACTIVE` | Note whether modals, folds, and tab switches feel calm and anchored rather than snapping or jumping. |
| **`U8` Multiline Input Fit** | Growing `#input-0` into `.is-multiline` fits text height tightly with zero phantom empty bottom line. | `U8_COMPOSER_BLANK_LINE` | Confirm chat composer bottom padding stays even across single-line and multi-line input. |
| **`U9` Mobile Ergonomics (`390×844`)** | Settings toggles stay inline on the right (never dropped onto a stray left line below long text); segmented strips stay on one horizontal row (scrollable when wide, never orphan-wrapped); mobile `距目标` ring stays frameless; desktop scrollbars stay hidden; high-frequency touch buttons stay `>= 36–44px`; default-off floating ball never blocks taps. | `U9_MOBILE_SWITCH_WRAP`, `U9_MOBILE_SEG_WRAP`, `U9_MOBILE_GOAL_BOXED`, `U9_MOBILE_TOUCH_SMALL` | Inspect mobile screenshots top-to-bottom as a thumb user: check cramped rows, stray boxes, awkward line wraps, and bottom clearance. |
| **`U10` Symmetry & Tactility** | Collapsed rail icons share identical bounding dimensions and horizontal axis; peer icon buttons match stroke weight and visual weight. | `U10_COLLAPSED_RAIL_ASYM` | Check collapsed rail, KB popover refresh/action buttons, and card headers for uneven icon thickness or lopsided proportions. |
| **`U11` Live Visual Stage Health** | Background live preview (`#apBgLiveCard` / `#mobBgLiveCanvas`), `#graphCanvas`, astrolabe, and cross-disciplinary prism render at healthy non-empty dimensions. | `U11_BG_PREVIEW_EMPTY`, `U11_GRAPH_CANVAS_TINY` | Verify previews visibly draw their motif/grid/nodes rather than a blank rectangle. |
| **`U12` Contrast & Visual Hierarchy** | Primary labels, tabs, and controls meet legible contrast (`>= 4.5:1` body, `>= 3:1` large/controls); at most one solid `.btn.primary` CTA competes per active screen; quiet neutral cards let the primary action stand out immediately. | `U12_CONTRAST_UNREADABLE`, `U12_CONTRAST_LOW` | Squint test on every screenshot: can you tell the main action in 1 second, and is every visible word effortless to read? |

## Mandatory Human-Simulating Inspection Flow

1. Run `kw_verify.py ui-patrol --run-id <id> --viewport both` on a `--seed-demo` isolated instance.
2. Inspect every finding in `ui-patrol-report.json` (`errors` block sign-off; `warnings` require explicit triage).
3. Open the captured desktop and mobile PNGs in `.scratch/verify-knowweave/<run-id>/ui-patrol/` with `read_file` — at minimum `01_daily`, `02_chat_plus`, `03_graph`, `04_practice`, `05_store`, `06_notes`, `08_studio_bg`, and `08_studio_privacy` on both viewports.
4. Record every defect (mechanical or eyes-only) using the structured report format below. Never summarize an uninspected screenshot as "looks good".

## Defect Report Format

When reporting UI issues to the user or fixing agent, report each finding with concrete evidence:

```markdown
| Class | Viewport | View & Selector | Screenshot | Human Observation | Severity |
| --- | --- | --- | --- | --- | --- |
| `U9` | `390×844` | `studio:set_bg` `.kw-set-row` | `mobile_08_studio_bg.png` | Long description pushes the toggle onto a left-aligned second line while the row above keeps its toggle on the right. | Blocker |
```
