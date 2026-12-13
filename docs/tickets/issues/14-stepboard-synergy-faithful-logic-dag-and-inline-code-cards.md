# 14: 分步白板去锁多能力协奏、对话忠实逻辑链与聊天内嵌可运行代码题

**What to build:** 彻底治好分步白板（`Stepboard`）“抢风头、字太少、跟其他能力互斥”的老毛病——开启分步白板画图时，图解专注呈现空间关系与演化过程，下方正文完整保留深度来龙去脉推导、参考资料库原文引文 `[n]`（点击引文角标直接切开原文高亮溯源，桌面双栏切会话零传参错位）以及紧跟的巩固练习，用户同期勾选的其他辅助技能也照常协同生效；因果逻辑图只在确实需要梳理知识脉络或联系笔记题目时才围绕本场对话主干拉出，日常闲聊绝不胡乱匹配冒出无关幽灵节点；聊到编程内容时，聊天框下方直接挂出可当场点开写代码的小题（电脑端直接跑；配对连上电脑的手机让电脑安全代跑；出门未连电脑时轻量网页脚本在手机隔离沙箱内直接跑，复杂语言由智能助手逐行批改并提示回连电脑实跑）。

**Blocked by:** 06: 云端与包月套餐首屏引导、预算双轨闸门与后台本地模型绝对禁用锁, 08: 全 AI 产物草稿箱统一审核闸门与深度逻辑默认笔记风格

**Status:** resolved

- [x] 同时启用分步白板、参考资料库检索与任一辅助技能进行推导问答时，系统提示词与后处理层无“正文不超过 4 句”截断锁，单条回答内可同时完整输出闭合分步白板 SVG、多段深度推导正文、`[1]` 原文引用与随堂练习；点击引文角标右侧栏准确切换至参考来源标签页，桌面双栏切换会话传参准确无误。
- [x] 在存有数百个其他学科概念的数据库中新开单主题对话或日常闲聊，思维逻辑链画布不再因两字子串偶然撞词而凭空插入无关幽灵前置节点。
- [x] 编程相关对话可在消息流内原地展开代码练习卡编写与运行；前端本地轻量脚本运行器采用无父窗口凭据访问权限的隔离沙箱 `iframe` Worker（彻底替换同源 `new Function` 执行），无法读取宿主 `localStorage` 或设备令牌。

## Comments

### Track D Implementation & Verification Evidence (`feat/ticket-14`)

- **Public `/tdd` Seams & Vertical-Slice Tests (`backend/tests/test_stepboard_synergy_and_code_cards.py` — 7/7 PASSED):**
  1. `GET /api/harness/skills` + `prompts.build_static` + `agent.run_turn`: removed all legacy `"正文不超过 4 句"` / `"<= 4 sentences"` / `"合計4文以内"` / `"再用 2–3 句"` truncation locks across `seed.py`, `prompts.py`, `agent.py`, and `mobile_direct_llm.js`; added `<stepboard_synergy>` multi-skill coordination and `>= 20480` output token headroom when Stepboard co-runs with co-skills or RAG sources.
  2. `expression.close_unclosed_stepboard_blocks` / `expression.sanitize_learner_text` (+ `mobile_direct_llm.js` direct-LLM guard): auto-closes truncated mid-SVG tags (including Way-B multi-frame Stepboards and trailing unclosed comments while preserving valid `<!-- title: ... -->`) and closes forgotten fences right after `</svg>` so trailing prose, `[n]` citations, and ` ```quiz ` blocks are never swallowed.
  3. `GET /api/chat/sessions/{sid}/logic-chain`: eliminated 2-char/generic substring ghost matching (`_GENERIC_CONCEPT_TERMS`, `_concept_matches_text_strict`, `_match_faithful_session_concepts`, `_turn_needs_logic_dag`); verified against 218–249 seeded multi-discipline concepts + auto-titled multi-turn casual chat (`is_empty: true, nodes: []`).
  4. Frontend `code_ide.js` (`runSandboxedJsInIframe`, `isLightweightBrowserJs`), `code_practice_deck.js` (`detectInlineCodeCard`), `chat_view.js` (`slotOf`, dual-pane `targetSlot` routing, `[data-cite]` focusing & cross-session highlight reset, lazy-mounted `details[data-inline-code-card]`), and `chat_inspector_panel.js` (`[data-insp-sources-panel="1"]`, `[data-source-num].is-cite-highlighted`, mobile sheet handle label). Completely eliminated same-origin `new Function` / `eval(` and replaced with `<iframe sandbox="allow-scripts">` (strictly NO `allow-same-origin`) spawning an isolated Blob Web Worker (`worker-src blob:; connect-src 'none'`) + `postMessage` + `finally` completion guard + hard timeout termination.

- **Automated Verification Commands & Results:**
  - `node --check` on all edited frontend JS files (`chat_view.js`, `chat_inspector_panel.js`, `reasoning_context_panel.js`, `code_ide.js`, `code_practice_deck.js`, `mobile_direct_llm.js`): **6/6 PASS**.
  - `pytest` (9 suites: `test_stepboard_synergy_and_code_cards.py`, `test_harness.py`, `test_context_architecture.py`, `test_stress_report_fixes.py`, `test_drafts_staging_gate.py`, `test_core.py`, `test_vibe_learning_integration.py`, `test_expression_and_presets.py`, `test_daily_dynamic_engine.py`): **74 passed, 0 failed**.
  - `python -m app.harness.eval_suite`: **18/18 passed (`pass_rate: 1.0`)**.
  - Zero-Emoji & secret hygiene scan across `frontend/`, `backend/app/harness/`, `backend/tests/`: **CLEAN (0 violations)**.

- **Independent Dual-Viewport `/verify-knowweave` Acceptance (Desktop `1440x900` + Mobile `390x844`):**
  - Run 1 (`t14-v1`, `.scratch/verify-knowweave/t14-v1/`): proved Stepboard SVG (`742x519` px) + 7-paragraph deep prose + `[1]` cite click -> Inspector `sources` tab highlight + quiz card + reload persistence; desktop dual-pane (`#btnToggleSplit`, `[data-switch-split-pane]`, `+ 新建独立对照会话`, clean swap); 249-concept DB casual chat (`is_empty: true`, `nodes: []`) & single-topic chat (`ghost_hits: []`); inline code card + live Chromium SOP isolation (`0 console / 0 page / 0 http` errors across all 3 transcripts).
  - Run 2 (`t14-v2`, `.scratch/verify-knowweave/t14-v2/`, post-review verification): proved `#btnNewChat` -> `[data-open-kb-pick="0"]` stale-`sid` fix, `[data-insp-sources-panel="1"] [data-source-num="1"].is-cite-highlighted[aria-current="true"]` wrapper + mobile drag handle `上下拖动调高 · 参考来源` + cross-session highlight clear, real Blob Web Worker (`浏览器隔离沙箱 (sandbox iframe Worker)`) running top-level `return;` + `Promise` microtask + `onCodeChange` draft persistence + blocking `localStorage` / `window.parent.localStorage` / `window.parent.document.title` / `fetch` (`LEAK_COUNT:0`, `sandbox="allow-scripts"`, `remainingIframes: 0`), and multi-turn auto-titled casual chat (`is_empty: true`, `nodes: []`); **0 console / 0 page / 0 HTTP errors** on both Desktop (`1440x900`) and Mobile (`390x844`), visually inspected all PNGs, cleanup verified (`instances: []`).
  - Note: chat turns in isolated verification used the built-in offline `mock` provider (`离线模拟模型`), proving UI/SSE/DB persistence, Stepboard/RAG/skill synergy wiring, Logic DAG filtering, and real Chromium sandbox `iframe` Worker SOP isolation.

- **Independent Two-Axis Code Review (Standards + Spec) Findings & Resolutions:**
  - Fixed all genuine defects surfaced across both parallel review axes: `onCodeChange` string vs `{ code }` destructuring in `chat_view.js`, destructive `<!--` regex & Way-B multi-frame SVG truncation in `expression.py`, real Blob Web Worker + `finally` guard + paired-mobile runtime check in `code_ide.js`, stale `sid` closures & cross-session cite highlight reset & unique inline host `id` in `chat_view.js`, multi-turn auto-titled casual chat filter in `chat.py` & `chat_view.js`, `[data-insp-sources-panel="1"]` wrapper & mobile drag handle label in `chat_inspector_panel.js`, topic-adaptive `_mock_chat` in `agent.py`, mobile-direct Stepboard closing guard / headroom / source excerpts in `mobile_direct_llm.js`, and deduplicated language/starter helpers in `code_practice_deck.js`.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-14` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 88.84s (`352 passed` in pytest, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.

