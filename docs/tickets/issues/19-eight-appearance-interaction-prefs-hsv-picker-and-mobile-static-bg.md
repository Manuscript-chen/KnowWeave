# 19: 八项精细外观与交互手感全量真接线、手机自定义 HSV 调色盘与省电静态默认

**What to build:** 把保留的 8 个精细外观和手感开关（字号大小、公式单独大小、界面松紧密度、深浅色跟随系统、回车发送、`/` 快捷命令、自动弹出右侧栏、操作提示音效）一个不砍全部做成真正在全站生效的实功能——最高频的 4 项顺手摆在设置首屏第一眼，其余 4 项规整收在紧挨着的小折叠栏里（将实验性记忆基线对比与底层百项工程参数彻底收进开发者折叠实验室）；在手机端用好按的大触控自定义 HSV 调色板替换简陋的原生取色框，并将手机端动态背景设为默认静止省电、保留手动开启开关。

**Blocked by:** 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐, 18: 清零样式表 !important 与生效毛玻璃及模态弹窗/移动抽屉无障碍收口（Contract）

**Status:** resolved

- [x] 8 项外观与手感偏好逐一操作均产生可自动观测的真实效果：全局字号与公式字号可彼此独立缩放；界面密度实时切换紧凑/标准间距；深浅跟随系统实时响应操作系统主题切换；关闭回车发送或处于中文/多语输入法合成态（`isComposing`）时按回车绝不误发消息；`/` 快捷命令、自动弹右侧参考/图解栏及微操作提示音均可真实启停。
- [x] 设置界面严格按“首屏高频 4 项 + 紧邻折叠 4 项”组织且日常界面零暴露实验性 `V0–V5` 切换器；手机视口下完全替换原生 `<input type="color">` 为触控热区 `>= 44×44px` 的自定义 HSV 调色盘；手机首次启动背景着色器默认静止低耗（`motion=0`）并支持用户手动开启流动效果。

## Comments

### Implementation Summary (Branch `feat/ticket-19`)
- **Backend schema (`backend/app/config.py`)**: Extended `AppearancePrefs` with `theme: Literal["light", "dark", "system", "auto"]`, `density: Literal["compact", "comfortable", "spacious"]`, `mobile_motion: StrictIntField | None = Field(default=None, ge=0, le=3)`, and `math_scale: StrictFloatField` (preserving Ticket 02 defaults/bounds and Ticket 21 English `ERR_*` codes; `backend/app/db.py` untouched).
- **8 Real Appearance & Interaction Preferences**:
  1. `font_size` (`tokens.css`, `app.css`, `main.js`, `studio_view.js`): `--font-size-body` / `--fs-base` scales cleanly across desktop & mobile views without being clobbered by mobile prose overrides or density.
  2. `math_scale` (`app.css`, `main.js`, `studio_view.js`): `.katex` scales independently (`0.85–1.35`) without mutating body font size.
  3. `density` (`tokens.css`, `app.css`, `skins.css`, `main.js`): `html[data-density="compact"|"comfortable"|"spacious"]` drives card padding, nav height, settings rows, `.messages-inner` row-gap (`10px / 16px / 24px`), and `.msg-user-bubble` padding (`6px / 10px / 14px`) across all skins.
  4. `theme: "system"` (`main.js`, `studio_view.js`): Explicit `跟随系统` / `System` option with live `matchMedia('(prefers-color-scheme: dark)')` `'change'` listener flipping `html[data-theme]` immediately.
  5. `send_on_enter` + IME composition guard (`chat_view.js`, `main.js`): Enter inserts newline & `Ctrl/Cmd+Enter` sends when OFF; `e.isComposing`, `keyCode === 229`, and `compositionstart`/`compositionend` guard prevents accidental send even when ON; composer `enterkeyhint` & hint copy sync live.
  6. `slash_autocomplete` (`chat_view.js`): Toggles class-driven `.slash-popup.hidden` popover on `/` input cleanly.
  7. `auto_open_inspector` (`chat_view.js`, `chat_inspector_panel.js`): Controls auto-expansion of `#chatInspector` on completed replies with Stepboard/sources/logic nodes (guarded against aborted/errored/stale turns).
  8. `sound_cue` (`ui.js`, `chat_view.js`, `studio_view.js`): Zero-dependency Web Audio API `playSoundCue()` soft chime safely guarded for headless/suspended AudioContext with `0` console errors.
- **Settings IA, Developer Lab, Mobile HSV Picker & Static Default**:
  - Primary 4 controls (`#kwPrefsPrimary4` / `#mobPrefsPrimary4`) sit in the first viewport fold on both `1440×900` and `390×844` with immediately adjacent collapsed `<details>` (`#kwPrefsMore4` / `#mobPrefsMore4`) for the remaining 4 controls.
  - Experimental `V0–V5` memory comparison (`#kwMemDevLabFold`), low-level Harness parameters (`#kwHarnessDevLabFold`), and A/B/C mounting protocol (`#kwProtocolDevLabFold`) are tucked inside collapsed Developer Lab `<details>` with `0` daily-surface `V0–V5` switchers.
  - Native `<input type="color">` completely removed (`0` matches in `frontend/`), replaced by touch-friendly custom HSV color picker (`openHsvColorPickerModal` in `ui.js`, exact hex preservation `#9A521E`/`#1F6E54`, live `--accent` preview with cancel rollback, all mobile hit targets `>= 44×44px`).
  - Mobile (`<= 860px`) first launch defaults to `data-motion="0"` (`appearance.mobile_motion: null -> 0`, zero continuous `shader_bg.js` and `#mobBgLiveCanvas` rAF loops), while preserving explicit user opt-in across reload and keeping desktop default `motion=2` isolated.

### Verification Commands & Evidence
- **Syntax, Sync, Zero-Emoji & Eval Suite**:
  - `node --check` on all 7 edited JS files (`main.js`, `ui.js`, `shader_bg.js`, `studio_view.js`, `studio_harness_panel.js`, `chat_view.js`, `chat_inspector_panel.js`) → **7/7 PASS**.
  - `node mobile\scripts\sync_web.mjs` → **PASS** (`frontend/` ↔ `mobile/www/` SHA-256 parity).
  - Zero-Emoji regex scan across `frontend/**/*.{js,css,html}` → **PASS (0 matches)**.
  - `$env:PYTHONPATH="<WT>\backend"; $env:KW_TESTING="1"; backend\.venv\Scripts\python.exe -m app.harness.eval_suite` → **30/30 PASS**.
- **Pytest (TDD + CSS/Settings/RAG/Plan Regressions)**:
  - Command: `$env:PYTHONPATH="<WT>\backend"; $env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"; backend\.venv\Scripts\python.exe -m pytest -v -o cache_dir=<WT>\.pytest_cache --basetemp=<WT>\.pytest_tmp backend/tests/test_appearance_prefs_hsv_and_mobile_bg.py backend/tests/test_css_layer_and_tokens_expand.py backend/tests/test_css_zero_important_blur_and_a11y_contract.py backend/tests/test_settings_and_rollover.py backend/tests/test_clean_rag_and_v6_memory.py backend/tests/test_plan_state_and_spill.py`
  - Result: **42 passed in 73.89s** (`6/6` Ticket 19 slices + `5/5` Ticket 17 CSS layers/tokens + `5/5` Ticket 18 zero-`!important`/zero-blur/a11y + `9/9` settings/rollover + `10/10` RAG/V6 memory + `7/7` plan-state/spill).
- **Independent Dual-Viewport `/verify-knowweave` Acceptance (`t19-v1` & `t19-v1-clean`)**:
  - Proof directory: `.scratch/verify-knowweave/t19-v1/`
  - Session A (`--run-id t19-v1 --seed-demo`): Doctor PASS; Desktop `1440×900` (`desk-t19.transcript.json`) **58/58 PASS** (`0` console / `0` page / `0` HTTP errors); Mobile `390×844` (`mob-t19.transcript.json`) **26/26 PASS** (`0` console / `0` page / `0` HTTP errors; all touch targets `>= 44×44px`; all mobile text `>= 13px`; `0` horizontal overflow); `post-review-metrics.json` confirmed first-fold Primary-4 on both viewports and strictly monotonic chat message density (`10px / 16px / 24px` row-gap, `6px / 10px / 14px` bubble padding).
  - Session B (`--run-id t19-v1-clean`, blank cold-start DB): Doctor PASS; Mobile `390×844` (`mob-clean-motion0.transcript.json`) **22/22 PASS** (`0/0/0` errors); `clean-coldstart-shader.json` confirmed `data-motion="0"`, `shader.loopRunning=false`, `#mobBgLiveCanvas` `preview_frame_delta=0`, and explicit `mobile_motion=1` opt-in persisted across reload while desktop `motion=2` stayed intact.
  - Visual proof PNGs inspected: `desk-settings-primary4.png`, `desk-settings-more4.png`, `desk-mem-v6-collapsed-devlab.png`, `desk-skills-collapsed-protocol.png`, `mob-settings-primary4.png`, `mob-hsv-picker.png`, `mob-hsv-applied.png`, `mob-clean-static-motion0.png`.
  - Cleanup confirmed: `kw_verify.py list` → `{"ok": true, "instances": []}`.
- **Independent Two-Axis Code Review (Standards + Spec)**:
  - All genuine findings resolved and re-verified: message density `@layer skins` cascade override, mobile floor legibility `>= 13px`, `.slash-popup` `.hidden` class parity, `streamTurn` abort/error guard on `auto_open_inspector` & `playSoundCue('receive')`, `interaction` merge preservation across offline/sync/reset paths, `#mobBgLiveCanvas` static-mode zero-rAF idle behavior, first-screen fold ordering of Primary-4 + More-4, EN bilingual labels, `#harnessProtocolCard` tucked into `#kwProtocolDevLabFold`, and `pickContrastInkForHex` deduplication.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-19` onto `main` (fixed pre-existing midnight-hour `00:00–00:59` clock-split flake in `backend/tests/test_daily_dynamic_engine.py::test_active_session_windowing_and_afk_cap` and appended Ticket 24 sync UI handles to `settings-and-media.md`); full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 159.09s (`378 passed` in pytest, `30/30` `eval_suite`, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji). Ticket closed as `resolved`.
