# 13: 双端统一七项一级目的地与合规双模网课伴学工作台

**What to build:** 将网课伴学（`Media Course Companion`）正式排进双端顶层导航，使电脑左侧栏与手机底部圆形功能球 7 枚花瓣完全统一为 `今日 → 对话 → 笔记 → 知识网 → 练习 → 网课 → 设置`（彻底清退历史残留的手机底部横条标签栏）；电脑本地音视频拖入网课板块即可流畅断点播放并点击字幕跳秒；填入网络课程链接时，公开有字幕页面直接抓下时间轴字幕，遇到有加密防盗或需登录的商业网课绝不偷盗视频源，而是在内置分屏播原网页的同时在本地实时听写记录讲稿；无论播到第几分第几秒卡住了，随手点一下就能召唤导师紧盯卡住前后的画面字幕专门讲透，生成的随堂笔记和练习题顺手送入草稿箱。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF, 08: 全 AI 产物草稿箱统一审核闸门与深度逻辑默认笔记风格

**Status:** resolved

- [x] 桌面端一级导航与手机底部圆形功能球均按 `今日 → 对话 → 笔记 → 知识网 → 练习 → 网课 → 设置` 顺序完整呈现 7 项一级目的地，DOM 与样式脚本中零 `#mobileTabbar` 残留；手机未配对电脑时依赖桌面处理的导入按钮明确灰置提示，环境能力探测接口如实反映真实可用组件、零虚标未接入工具。
- [x] 本地音视频支持 HTTP `Range` `206` 流式拖动播放与字幕时间轴点击跳转；公开带字幕课程链接可提取时间轴片段，受保护商业网课可通过分屏浏览原网页配合本地实时听写持续积累带时间戳讲稿。
- [x] 在任意播放进度 `[mm:ss]` 点击卡点提问时，系统通过标准受控上下文模板自动携带该时间戳前后讲稿片段生成针对性讲解，一键提炼的随堂笔记与随堂题 100% 进入草稿箱待本人审核确认。

## Comments

### Track C-Media Implementation & Verification Evidence (`feat/ticket-13`)
- **Public Seams & TDD (`backend/tests/test_media_companion_and_seven_nav.py`)**: 7 vertical-slice tests covering unified 7-destination navigation + zero `#mobileTabbar` + unpaired mobile disabled controls, honest `/api/media/capabilities` probe (zero `yt_dlp` / unintegrated binary false claims), HTTP `Range` `206`/`416` + path-traversal defense, `POST /api/media/import-url` compliant public subtitle extraction via `app.net_guard` + protected commercial course `split_companion` fallback, `POST /api/media/lessons/{id}/transcript` live dictation/manual cue persistence, `POST /api/media/lessons/{id}/ask` stuck-point `[mm:ss]` chronological surrounding window + slide context via `T1`/`media_qa` template, and `POST /api/media/lessons/{id}/generate` 100% staging to `study_drafts` via `app.learn.drafts` (0 premature formal vault/question writes before explicit commit).
- **Pytest**:
  `PYTHONPATH=<WT_DIR>\backend KW_TESTING=1 NO_PROXY=127.0.0.1,localhost backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_media_companion_and_seven_nav.py backend/tests/test_core.py backend/tests/test_drafts_staging_gate.py backend/tests/test_budget_and_local_lock.py backend/tests/test_ddl_contract_and_roundtrip.py` -> **33 passed** (0 failed).
- **Eval Suite & Static Gates**:
  - `python -m app.harness.eval_suite` -> **18/18 passed** (`pass_rate: 1.0`).
  - `node --check` on `main.js`, `spiro_actions.js`, `spiro_floating.js`, `media_view.js` -> PASS.
  - Zero colorful system Emoji in `frontend/` (`0 hits`), zero new `!important` in `frontend/css/app.css` (`0 hits`).
- **Independent Dual-Viewport `/verify-knowweave` (`--run-id t13-v1`)**:
  - Desktop (`1440x900`, 69/69 steps) & Mobile (`390x844`, 30/30 steps): **0 console errors, 0 page errors, 0 HTTP errors**, live Range `206` & `416` verified (`range-206-proof.json`), 0 premature formal vault writes (`staging-vault-proof.json`), visual PNG inspection passed with 0 defects after fixing `linkifyTimestampsHTML` tag-skipping and in-place right-panel re-render.
  - Surviving artifacts: `.scratch/verify-knowweave/t13-v1/` (`doctor.json`, `t13-desktop.transcript.json`, `t13-mobile.transcript.json`, `media-capabilities.json`, `staging-vault-proof.json`, `range-206-proof.json`, `desktop-nav-7.png`, `desktop-media-staged.png`, `desktop-media-stuck-qa.png`, `desktop-media-split-persisted.png`, `mobile-dial-7.png`, `mobile-media-loaded.png`, `mobile-media-split.png`, `mobile-media-stuck-qa.png`, plus matching `*.aria.txt`).
- **Two-Axis Code Review**: Standards + Spec parallel review completed; all hard & edge-case defects resolved and re-verified. Note: `.agents/skills/verify-knowweave/features/settings-and-media.md` line 36 (out of Track C-Media lock scope) can be updated post-merge to note desktop `#mainNav button[data-view="media"]`.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-13` onto `main` (and updated `.agents/skills/verify-knowweave/features/settings-and-media.md` to record desktop `#mainNav button[data-view="media"]`); full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 80.49s (`308 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
