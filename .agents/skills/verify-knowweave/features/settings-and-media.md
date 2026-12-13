# Settings and media companion

The `设置` studio configures skins, light/dark theme, bilingual UI (`zh-CN` / `en`), model routing, Harness extensions, and local diagnostics, while `网课` provides the audio/video course companion with timestamped notes and sample lesson playback.

## Sub-features

- `studio-open` opens `设置` as a centered desktop modal overlay (`#view-studio.is-modal-overlay`) or full mobile index.
- `studio-appearance-persist` switches theme (`light` / `dark`), skin (`atelier` / `classic` / `pure`), and UI language (`zh-CN` / `en`) and persists them across reload and `/api/system/preferences`.
- `studio-privacy-locks` exposes independent `私密目录隔离保护` (`#prPrivateVaultEnabled`) and `纯断网模式` (`#prAirgappedOffline`) toggles in `外观与通用`, `允许连接本机 / 局域网 Ollama 模型服务` (`#chkAllowLanOllama`) + `#kwKeyStorageBadge` in `模型服务`, and `允许连接局域网服务（如家庭 NAS WebDAV）` (`#chkAllowLanWebdav`) in `同步与状态 -> 外部云数据库`.
- `studio-tabs` navigates studio groups (`外观与通用`, `模型服务`, `AI 教学偏好`, `资料与记忆`, `同步与状态`).
- `studio-kb-clean-rag` shows `#kwKbEmbedStatusBanner` (pure FTS5/BM25 keyword retrieval status, zero `mock_embed` residual counter, and `#btnKbRunBackfill` when a real embed model has actionable pending items) in `资料与记忆 -> 参考资料库`; both `GET` and `POST /api/kb/search` align with zero 404s; chat KB mount popover (`#btnKbPick-0`) exposes explicit `#kbDeepReadingToggle`.
- `studio-v6-memory-isolation` shows `#kwMemV6IsoBanner` (`KW_DATA/memory_v6/`, zero Vault leakage, isolated from V0–V5 Dev Lab baselines) in `资料与记忆 -> 长期记忆（V6）`; daily Chat tuning modal (`#tuneMemSel`) exposes V6 (plus installed non-builtin plugins) only, demoting V0–V5 to Dev Lab.
- `studio-habits-bounded` shows `#lpHabitStatsCard` (real 30-day `active_days`, `streak_days`, `note_cnt`, `rev_cnt`) and `#lpHabitBudgetMeter` (bounded slots/chars + pinned count) in `AI 教学偏好 -> 讲解习惯`; `+ 新学科` (`#btnAddHabitSubject`) opens an accessible modal (`#newHabitSubjInp` / `#btnConfirmHabitSubj`, zero `window.prompt`).
- `media-enter` reaches the `网课` view directly via desktop `#mainNav button[data-view="media"]`, mobile floating dial `[data-dial-id="nav_media"]`, `Ctrl+K`, or `/?view=media`.
- `media-sample-lesson` loads the built-in sample micro-lesson (`#btnMediaTrySample`) and creates a timestamped lesson record.

## How to get to it (user POV)

- Click `设置` (`#mainNav button[data-view="studio"]`) or user profile pill (`#btnUserPrefs`) in the desktop sidebar.
- Use sidebar quick toggles `#btnThemeInvert` (light/dark) and `#btnSkinQuick` (skin popover).
- Open `网课` directly from desktop `#mainNav button[data-view="media"]`, via the mobile floating dial (`#spiroCoreHit` → `[data-dial-id="nav_media"]`), `Ctrl+K` → `打开网课字幕与听记`, or `/?view=media`.

## Driving it with kw_verify

Preconditions:

- Isolated instance launched with `--seed-demo` (`onboarded: true`) and healthy per `kw_verify.py doctor`.

- **Open settings studio.** Run `goto "/?lang=zh-CN"`, click `#mainNav button[data-view="studio"]`, and `wait_visible "#apSkinGrid"`. On desktop, `#view-studio` opens with class `is-modal-overlay`.
- **Switch skin, theme, and language.** Click `#apSkinGrid [data-skin="classic"]`, assert `html` has `data-skin="classic"`; click `#apThemeSeg button[data-v="dark"]`, assert `html` has `data-theme="dark"`; click `#apLangSeg button[data-v="en"]`, wait for `html[lang="en"]` (`assert_attr` `lang="en"` on `html`). Wait `600ms` for the `350ms` debounced `PUT /api/system/preferences` save, then verify with `api_check /api/system/preferences` containing `"classic"`, `"dark"`, and `"en"`.
- **Confirm persistence across reload.** Run `reload`, assert `html` still has `data-skin="classic"` and `data-theme="dark"`. Capture `settings-dark-en.png` and `settings-dark-en.aria.txt`.
- **Restore `zh-CN` and light `atelier` (optional clean reset)** or open `网课`: run `goto "/?view=media&lang=zh-CN"` (or open via `Ctrl+K` → `打开网课字幕与听记`), `wait_visible "#btnMediaTrySample"`, capture `media-empty.png`, click `#btnMediaTrySample`, and wait for the sample lesson workspace (`#mediaNotesRender` or `#mediaQaInp`) to render. Verify persistence via `api_check /api/media/lessons`.
- **Proof.** Capture `settings-dark-en.png`, `media-sample-loaded.png`, `media-sample-loaded.aria.txt`, and `/api/system/preferences` response.

## Gotchas

- `persistAppearancePatch` in `main.js` debounces `PUT /api/system/preferences` by `350ms`; reloading immediately after a skin/theme/language click can race the server write (though `localStorage` updates immediately). Wait briefly or confirm `/api/system/preferences` before reloading.
- Passing `/?lang=zh-CN` in the URL overrides saved `appearance.language` on boot (`main.js` line 390); when testing language persistence across reload, navigate to `/` without `?lang=`.
- Both desktop `#mainNav` and mobile `#spiroDialRing` now enforce the unified 7-destination order `今日 → 对话 → 笔记 → 知识网 → 练习 → 网课 → 设置` (`#mainNav button[data-view="media"]` is primary, and legacy `#mobileTabbar` is completely removed). Course notes & quizzes generated in `网课` stage into `study_drafts` (`练习 → 草稿箱`) before approval.
- Local microphone ASR (`Web Speech API` / `/api/media/asr`) requires real audio hardware and microphone permission and is unavailable in headless Chromium; mark live mic dictation `verified-unreachable` in headless runs.
- Custom `.switch` toggles hide the native `<input type="checkbox">` visually; wait for and click `label.switch:has(#<id>)`, then assert checked state with `assert_count "#<id>:checked"`.
- On mobile (`390x844`), `#spiroDialRing` is a zero-size anchor wrapper (`width: 0; height: 0`); wait for the petal button itself (e.g. `[data-dial-id="nav_studio"]`), then click `#mobSettingsTabBar [data-mob-st-tab="ai"]` -> `[data-open-st-tab="prefs"]` to open full preferences and privacy locks.
- In `同步与状态` (`#studioNavBar button[data-st-tab="sync"]` on desktop, or `系统` -> `[data-open-st-tab="sync"]` on mobile), `#pcPermanentQrCard` renders out of the box with `#pcPairQrSvgWrap svg`, `#syncFriendlyHostName`, `#syncMdnsBadge`, `#syncAeadBadge` (`AES-256-GCM · relay_protocol_v1`), `#syncPairPinChip`, and `#btnRotatePairPin`; `外部云数据库` (`#syncModeSeg button[data-smode="cloud_db"]`) exposes `#chkCloudEncryptEnvelope` and `#cdbE2ePassphrase`. All sync DOM text, `data-*` attributes, and `/api/sync/{info,ping,mdns/peers}` responses must contain zero plaintext private IPv4 addresses.
- In `讲解习惯` (`habits`), `#lpNewSubj` uses custom select wrapping (`dataset.kwEnhanced`); switching subject tabs or adding a subject via `#btnAddHabitSubject` modal must preserve both `.kw-habit-add-row .kw-select-wrap` controls (`#lpNewSubj` and `#lpNewCat`). In `参考资料库` (`kb`) and `长期记忆（V6）` (`memlab`), `#kwKbEmbedStatusBanner` and `#kwMemV6IsoBanner` must persist across in-tab mutations (`#btnRefreshKB`, `#btnAddMemItem`, `#inspMemSel` switches).
- All 4 core stylesheets (`tokens.css`, `app.css`, `spiro.css`, `skins.css`) share the canonical `@layer vendor, tokens, reset, base, layout, components, views, spiro, skins, utilities, a11y;` cascade order with `frontend/css/tokens.css` as the single DTCG token source for all 6 `atelier`/`classic`/`pure` × `light`/`dark` combinations (WCAG AA `>= 4.5:1`), canonical z-index hierarchy (`--z-drawer-backdrop: 195 < --z-drawer: 200 < --z-modal: 220`), `.hidden` / `[hidden]` inside `@layer utilities`, `0` active `backdrop-filter` rules, and `0` business `!important` declarations (only `@media (prefers-reduced-motion: reduce)` inside `@layer a11y` retains inventoried `!important`).
- Direct URLs `/?view=studio` (and `/?view=studio&tab=...` / `/?view=daily`) boot directly into Settings (desktop `.is-modal-overlay` or mobile `.st-mob-index-page`). Desktop `#view-studio.is-modal-overlay`, `openModal()` (now supporting true stacked LIFO dialogs via `.kw-modal-stack-layer`), and `#kwModelPickerOverlay` share the unified `pushOverlayLayer()` keyboard focus trap (`Tab` / `Shift+Tab`) and LIFO `Esc` dismissal stack in `ui.js`, restoring focus to the triggering control on close. Crossing the `860px` breakpoint calls `closeAllMobileDrawers()` immediately so `#sidebar.mobile-open` and `#sbBackdrop` never stay stuck blocking clicks.
