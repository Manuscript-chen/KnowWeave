# 18: 清零样式表 !important 与生效毛玻璃及模态弹窗/移动抽屉无障碍收口（Contract）

**What to build:** 在原生 CSS `@layer` 级联秩序就位后，彻底清除全站三张样式表中残留的 28 处生效装饰性毛玻璃与 396 处 `!important` 覆盖补丁；一并修好切换“黄金螺线”背景刷新后白屏、链接直达设置视图空白、窄屏抽屉遮罩偶发残留阻断点击、以及模态弹窗缺少键盘焦点环陷阱与 `Esc` 逐层关闭的交互顽疾。

**Blocked by:** 17: 单一设计令牌源与三样式表同步包裹原生 CSS @layer 级联基座（Expand）

**Status:** resolved

- [x] 全站样式表静态与计算样式扫描：非 `none` 的生效 `backdrop-filter` 数量为 `0`；普通业务选择器中的 `!important` 数量清零为 `0`（仅允许系统级 `@media (prefers-reduced-motion: reduce)` 标准无障碍减动效规则保留并显式备案）。
- [x] 无头浏览器在桌面与手机四组标准视口（`1360×860`、`880×800`、`390×844`、`360×780`）遍历全部 7 项一级目的地、切换黄金螺线纹理后刷新页面、直接访问 `?view=studio` 以及跨 `860px` 断点动态缩放窗口：横向滚动溢出为 `0`，遮罩阻断底层控件点击为 `0`，模态框具备完整键盘焦点陷阱且按 `Esc` 键按打开栈顺序逐层关闭。

## Comments

### 2026-12-13 — Track E-Visual Contract Implementation & Verification Evidence (`feat/ticket-18`)

- **Public Seams & Contract Deliverables:**
  - **Zero Active `backdrop-filter` & Matte Surfaces:** Cleared all 24 active `backdrop-filter` / `-webkit-backdrop-filter` declarations from `frontend/css/app.css` and converted `classic` `--panel` tokens in `frontend/css/tokens.css` to solid matte surfaces (`#F9F9F6` light / `#171B25` dark), matching `pure` and `atelier` (`0` static and `0` computed active blur across all 6 `atelier`/`classic`/`pure` × `light`/`dark` combinations, with `--panel` vs `--ink`/`--ink-2`/`--ink-3` contrast `>= 4.5:1`, minimum `14.92:1` on primary ink).
  - **Zero Business `!important` & `@layer` Integrity:** Eliminated all business-selector `!important` declarations across `frontend/css/app.css` (334 removed), `frontend/css/skins.css` (30 removed), `frontend/css/spiro.css` (12 removed), `frontend/index.html`, and `frontend/js/store_view.js` runtime `<style>` (41 removed). Moved utility visibility rules (`.kw-native-hidden`, mobile `.hide-on-mobile`, mobile `.sidebar #mainNav.kw-sb-nav`) into `@layer utilities`, wrapped `:not(...)` chains with `:where(...)` in `skins.css` and `@layer a11y`, and consolidated all reduced-motion rules into `@layer a11y` (the sole explicitly inventoried 7 `@media (prefers-reduced-motion: reduce)` `!important` declarations: 5 in `app.css` + 2 in `skins.css`). Zero unlayered ordinary rules across all stylesheets; all Ticket 17 invariants preserved.
  - **Four Interaction Bugs Resolved:**
    1. *Golden-spiral reload white-screen:* Guarded GLSL `atan(0, 0)` zero-origin singularity in `frontend/shaders/mathematical_field.frag`, added `isContextLost()` / `try-catch` / caller-config preservation in `frontend/js/shader_bg.js`, disabled cold-boot root `startViewTransition` in `frontend/js/main.js`, and added `pagehide` `keepalive` flush via `apiUrl('/api/system/preferences')` for fast reloads.
    2. *Direct URL `/?view=studio`:* Hardened `/?view=studio` (plus `&tab=` and `/?view=daily`) boot routing in `frontend/js/main.js`, removed duplicate exit-button listeners and racing resize handler from `frontend/js/studio_view.js`, and centralized desktop-overlay ↔ mobile-index transitions.
    3. *Cross-`860px` drawer backdrop cleanup:* Added `closeAllMobileDrawers()` in `frontend/js/main.js` invoked on `switchView`, immediate `> 860px` resize, and `matchMedia('(max-width: 860px)')` transitions, paired with explicit `pointer-events: none` on closed `.sb-backdrop` in `frontend/css/app.css`.
    4. *Unified Modal Focus Trap & LIFO `Esc` Stack:* Implemented `_overlayStack`, `pushOverlayLayer()`, `closeTopOverlay()`, `closeAllModals()`, and true stacked `openModal()` (`.kw-modal-stack-layer` deriving z-index from `--z-modal`/`--z-popover`) in `frontend/js/ui.js`, wired desktop `#view-studio.is-modal-overlay` (`role="dialog" aria-modal="true"`) in `main.js` and `#kwModelPickerOverlay` in `studio_models_panel.js`, with full `Tab` / initial `Shift+Tab` focus wrapping, stale-overlay pruning, single-shot FLIP close guard, and strict LIFO `Esc` dismissal + focus restoration.
- **TDD & Pre-Merge Gate Results:**
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_css_zero_important_blur_and_a11y_contract.py backend\tests\test_css_layer_and_tokens_expand.py backend\tests\test_media_companion_and_seven_nav.py -v` → **17 passed** (`5/5` new Ticket 18 contract slices + `5/5` Ticket 17 + `7/7` Ticket 13).
  - `node --check` on all 6 edited JS modules → **PASS** (`0` syntax errors).
  - Zero colorful system Emoji scan across `frontend/` and `backend/app/harness/` → **PASS**.
  - `backend\.venv\Scripts\python.exe -m app.harness.eval_suite` → **PASS** (`18/18`, `pass_rate: 1.0`).
  - `node mobile/scripts/sync_web.mjs` → **PASS** (`frontend/` ↔ `mobile/www/` synced).
- **Independent Dual/Four-Viewport `/verify-knowweave` Proof:**
  - Primary run `t18-v1` (`--seed-demo`, ephemeral port, isolated `KW_DATA`/`KW_VAULT`, zero leaked processes): `.scratch/verify-knowweave/t18-v1/`
    - `t18-desktop-1360.transcript.json` (`35/35`, 0 errors), `t18-desktop-1440.transcript.json` (`33/33`, 0 errors), `t18-tablet-880.transcript.json` (`29/29`, 0 errors), `t18-mobile-390.transcript.json` (`60/60`, 0 errors), `t18-mobile-360.transcript.json` (`58/58`, 0 errors), `t18-deep-audit.json` (`35/35` viewport×destination checks at `0px` horizontal overflow, `0` active blur, `0` stuck backdrop; 6 skin×theme matte contrast `14.92:1`–`17.85:1`; golden-spiral reload, direct `/?view=studio`, `860px` drawer resize, 3-layer modal focus trap & LIFO `Esc` × 3 all PASS), plus 81 PNG/ARIA/JSON proof artifacts.
  - Post-review spot run `t18-v2` (`--seed-demo`): `.scratch/verify-knowweave/t18-v2/` (`t18-v2-postfix.json` proving `tablet_880_graph_overflow_x: 0`, initial `Shift+Tab` trapped on Layers 1/2/3, LIFO `Esc` focus restored to `#btnStDeskRepair` → `#btnRailStudio`, `data-motion="0"` toast `0.12s`, `0` errors; `t18-v2-tablet-880-graph.png` visually inspected).
- **Two-Axis Code Review Summary (Standards + Spec):**
  - Fixed all genuine findings before commit: initial `Shift+Tab` escape from container-focused modals (`ui.js`), `apiUrl('/api/system/preferences')` in `flushPendingAppearancePatch()` (`main.js`), once-guarded FLIP `finish()` timer cleanup (`ui.js`), stale/disconnected overlay pruning (`ui.js`), CSS token `--z-modal`/`--z-popover` z-index derivation (`ui.js`), `:where(...)` specificity scoping in `@layer a11y` (`app.css`), `880px` tablet `.graph-hud-primary` wrap polish (`app.css`), and hardened `test_slice1`/`2`/`4`/`5` (all 3 ink tiers, exact 5+2 a11y inventory, initial `Shift+Tab` on all 3 layers, exact `0px` overflow, real mobile ball navigation across all 7 destinations including `nav_dialogue`).
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-18` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 143.91s (`357 passed` in pytest, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
