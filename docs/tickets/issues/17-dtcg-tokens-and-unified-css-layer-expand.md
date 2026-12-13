# 17: 单一设计令牌源与三样式表同步包裹原生 CSS @layer 级联基座（Expand）

**What to build:** 在保持现有零构建原生前端轻巧结构的条件下，用现代浏览器原生 CSS `@layer` 把全部样式表的覆盖优先级彻底理顺，建立单一设计令牌源补齐纸墨（`classic`）、素白（`pure`）、书卷（`atelier`）三套皮肤令牌与规范的抽屉/弹窗纵深层级，并将脚本中零散的内联 `style.display` 显隐写入收敛为标准工具类切换，确保在不改变现有视觉外观的前提下消除样式优先级混战。

**Blocked by:** 01: 全仓源码安全纳管、缺失依赖锁定与无端口四层预检脚手架, 13: 双端统一七项一级目的地与合规双模网课伴学工作台

**Status:** resolved

- [x] 遵循真机无头浏览器原型验证的级联定律（源自隔离原型实测结论：未分层样式无视选择器权重永远压制任何 `@layer` 样式），一次性同步完成三张核心样式表入层：
  ```css
  /* Prototype-verified cascade order: all 3 stylesheets must enter layers simultaneously */
  @layer vendor, tokens, reset, base, layout, components, views, spiro, skins, utilities, a11y;
  ```
  主样式表、功能球样式表与皮肤样式表中不存在游离在 `@layer` 之外的普通业务覆盖规则。
- [x] `classic`、`pure`、`atelier` 三套皮肤在亮色与暗色主题下经无头浏览器计算样式校验：背景与正文对比度全部满足 `>= WCAG AA 4.5:1`，移动抽屉层级严格低于模态弹窗层级（`--z-drawer < --z-modal`），且 `.hidden` / `[hidden]` 显隐状态不再被脚本内联 `.style.display` 击穿。

## Comments

### 2026-12-13 — Track E-Visual Implementation & Verification Evidence (`feat/ticket-17`)

- **Public Seams & Single DTCG Token Source:**
  - Created `frontend/css/tokens.css` (`@layer tokens`) as the single DTCG-aligned design-token source for `classic` (纸墨), `pure` (素白), and `atelier` (书卷) across both `light` and `dark` themes, 7 mineral-ink palettes, typography/spacing/radius/motion tokens, and canonical monotonic z-index scale (`--z-base: 1 < --z-sticky: 20 < --z-sidebar: 40 < --z-sheet: 100 < --z-ball: 140 < --z-overlay: 180 < --z-drawer-backdrop: 195 < --z-drawer: 200 < --z-modal: 220 < --z-popover: 280 < --z-toast: 340`).
  - Linked `frontend/css/tokens.css` before `app.css`, `spiro.css`, `skins.css` in `frontend/index.html`, wrapped vendor KaTeX & Highlight.js (`github.css` / `github-dark.css`) into `@layer vendor` (with `media="not all"` + `sheet.disabled` switching in `index.html` and `frontend/js/main.js`), and wrapped all rules in `tokens.css`, `app.css`, `spiro.css`, `skins.css`, and runtime-injected `store_view.js` styles into the canonical `@layer` hierarchy (0 unlayered ordinary rules, 0 new `!important` or active `backdrop-filter`).
  - Added `@layer utilities` (`.kw-u-flex`, `.kw-u-grid`, `.kw-u-inline`, `.kw-u-block`, `.hidden, [hidden] { display: none; }` without `!important`) and migrated all owned non-chat JS visibility toggles (`studio_view.js`, `notes_view.js`, `learn_view.js`, `graph_view.js`, `media_view.js`, `store_view.js`, `spiro_floating.js`, `onboarding_goals.js`) from inline `.style.display` / `style="display:none"` to `.hidden` utility toggling.
  - Note for Contract Ticket `18`: sibling-locked chat/code/i18n/api JS files (including `chat_inspector_panel.js:1122` paired with `daily_home.js:839`) and non-lock-list panel helpers (`studio_harness_panel.js`, `studio_models_panel.js`, `studio_sync_panel.js`, `qr_scanner.js`, `markdown.js`) plus pre-existing `!important` and active `backdrop-filter` cleanup remain intentionally scoped to Ticket `18`.
- **TDD & Pre-Merge Gate Results:**
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_css_layer_and_tokens_expand.py backend\tests\test_media_companion_and_seven_nav.py -v -W error::urllib3.exceptions.DependencyWarning` → **12 passed** (`5/5` new Ticket 17 slices including real headless Chromium CSSOM, 6-combo WCAG AA `>= 4.5:1`, mobile z-index, `hljs` `@layer vendor` contrast `>= 10:1`, `prefers-reduced-motion` non-inversion, and `.hidden`/`[hidden]` anti-breakthrough + `7/7` Ticket 13 regression slices).
  - `backend\.venv\Scripts\python.exe scripts\preflight.py --fast` → **PASS** (1031 clean repo files, 174 `frontend/` ↔ `mobile/www/` files SHA-256 identical including `css/tokens.css`, 43 ES modules valid under `node --check`, 72 UI/harness files zero colorful Emoji, `eval_suite` PASS).
- **Independent Dual-Viewport `/verify-knowweave` Proof:**
  - Primary run `t17-v1` (`--seed-demo`, desktop `1440x900` 114/114 steps + mobile `390x844` 62/62 steps, `0` console/page/HTTP errors): `.scratch/verify-knowweave/t17-v1/` (`t17-desktop.transcript.json`, `t17-mobile.transcript.json`, `t17-computed-audit.json` proving min WCAG AA ratio `4.65:1` across all 60 surface×ink pairs, `140 < 195 < 200 < 220` z-index, `42/42` `.hidden`/`[hidden]` pass, and screenshots for all 6 skin×theme combinations).
  - Post-review spot verification `t17-v2` (desktop 18/18 steps + mobile 11/11 steps, `0` errors): `.scratch/verify-knowweave/t17-v2/` (`t17-postfix-desktop.transcript.json`, `t17-postfix-mobile.transcript.json`), plus settled mobile drawer scrim proof `.scratch/verify-knowweave/t17-v3/mobile-drawer-open-settled.png`.
- **Two-Axis Code Review Summary (Standards + Spec):**
  - Fixed all critical findings before commit: moved `hljs/github.css` & `github-dark.css` into `@layer vendor` (fixing dark-on-dark VS Code IDE plain code contrast in light mode), fixed CSS Cascade Level 5 `!important` layer-inversion on `skins.css` `@media (prefers-reduced-motion: reduce)`, removed duplicate view rules from `skins.css`, deduplicated `classic` tokens in `tokens.css`, tightened `atelier` light `--warn` to `#925B20` (`>= 4.5:1`), and deduplicated test helpers.
- **Root Merge Integrator Gate**: Merged `feat/ticket-17` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 87.12s (`332 passed` in pytest, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
