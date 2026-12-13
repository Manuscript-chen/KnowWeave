# Chat workbench

The `对话` workspace lets a learner open a new conversation session, send a prompt and receive a streamed reply (using the built-in offline mock model when no API key is configured), search and switch sessions, and open the `Ctrl+K` command palette.

## Sub-features

- `chat-enter` switches from `今日` into the `对话` workspace.
- `chat-new-session` creates a fresh server-backed session from the sidebar.
- `chat-send-stream` submits a user message and streams an assistant reply into the conversation thread.
- `chat-persist` retains both user and assistant messages after a full page reload and in `/api/chat/sessions`.
- `chat-cmd-palette` opens the `Ctrl+K` command palette and filters actions.
- `chat-stepboard-synergy` co-enables Stepboard (`[data-toggle-skill="visual"]`), mounted reference KBs (`[data-open-kb-pick="0"]`), and auxiliary skills (`[data-open-skills-pick="0"]`, e.g., `quiz_check`) in a single turn without truncation locks, and clicks `[data-cite="1"]` to open the Inspector `sources` tab highlighting `[data-source-num="1"].is-cite-highlighted[aria-current="true"]`.
- `chat-dual-pane` toggles desktop split view (`#btnToggleSplit`) and switches each pane independently via `[data-switch-split-pane="0"|"1"]` (including `+ 新建独立对照会话` and clean pane swapping without cross-pane corruption).
- `chat-faithful-dag` keeps casual chitchat empty (`is_empty: true`, `nodes: []`) and builds single-topic logic chains without 2-char/generic substring ghost prerequisites.
- `chat-inline-code-sandbox` renders expandable inline code practice cards (`details[data-inline-code-card]`) below programming answers and runs lightweight JS inside an isolated `<iframe sandbox="allow-scripts">` (no `allow-same-origin`) via `postMessage`.
- `chat-plan-state` stays completely hidden on 1–2 step lightweight Q&A (`[data-plan-state-bar]` count `0`, zero anchor overhead) and renders a collapsible top progress checklist (`details[data-plan-state-bar]`) on 3+ step complex tasks, persisting step completion, focus auto-advance, and collapse state across reloads, session switches, compaction, and cross-device session sync while keeping the frozen static system prefix SHA-256 invariant.

## How to get to it (user POV)

- Click `对话` (`#mainNav button[data-view="chat"]`) in the desktop sidebar.
- Click `新开对话` (`#btnNewChat`) or the mode menu (`#btnNewModeMenu`) in the sidebar.
- Press `Ctrl+K` from any view and select `切到对话` or `新开自由问答`.
- On mobile (`<= 860px`), open `#spiroCoreHit` and tap `[data-dial-id="nav_dialogue"]`.

## Driving it with kw_verify

Preconditions:

- Isolated instance launched with `--seed-demo` (`onboarded: true`) and healthy per `kw_verify.py doctor`.
- Default offline `mock` model is active (no cloud API keys required).

- **Enter chat workbench.** Run `goto "/?lang=zh-CN"`, then `click "#mainNav button[data-view=\"chat\"]"` and `wait_visible "#input-0"`. `#homeChatLayer.active` is shown with composer `#input-0`.
- **Create a new session.** Run `click "#btnNewChat"` and `wait_visible "#input-0"`. A new session appears in `#sessionList`.
- **Send a question.** Fill `#input-0` with `"请简述傅里叶级数的核心思想"`, capture action screenshot (`chat-before-send`), and click `"[data-send-btn]"`. A `.msg-row.user` bubble renders the question and `.msg-row.ai` appears once SSE streaming completes (`wait_visible ".msg-row.ai"`, `wait_visible "[data-send-btn]"` confirming streaming finished and the stop button reverted to send).
- **Stepboard synergy + RAG `[1]` citation tracing.** Mount a KB via `[data-open-kb-pick="0"]`, enable `[data-toggle-skill="visual"]` and an auxiliary skill via `[data-open-skills-pick="0"]`, send a derivation prompt, verify `.kw-stepboard-card svg`, multi-paragraph prose, `[data-cite="1"]`, and quiz card coexist in one reply; click `[data-cite="1"]` and verify `[data-insp-sources-panel="1"] [data-source-num="1"].is-cite-highlighted[aria-current="true"]` (both desktop side panel and mobile bottom sheet).
- **Desktop dual-pane switching.** Click `#btnToggleSplit`, then verify `[data-switch-split-pane="1"]` -> `+ 新建独立对照会话` creates a new session exclusively in Pane 1 (`[data-slot="1"]`) without changing Pane 0 (`[data-slot="0"]`), and picking the opposite pane's session cleanly swaps them so `activeSid !== splitSid`.
- **Inline code practice card & sandbox iframe isolation.** Send a JavaScript programming prompt, expand `details[data-inline-code-card] > summary`, click `[data-vsc-run]` to confirm stdout inside `.vsc-term-pre` and `浏览器隔离沙箱 (sandbox iframe)` runtime badge; run a probe accessing `localStorage` / `window.parent.localStorage` / `window.parent.document.title` to prove browser SOP throws `SecurityError` with zero secret leak and `iframe[data-kw-code-sandbox="1"]` has `sandbox="allow-scripts"` (no `allow-same-origin`).
- **Plan State stealth rule & 3+ step collapsible checklist.** In a new session, send a 1-turn lightweight Q&A and assert `[data-plan-state-bar]` count == `0`. In another new session, send a 3+ step complex prompt (e.g. numbered 4-step study plan), wait for `[data-plan-state-bar]` and `[data-plan-progress-badge]` (`0/4`), click `[data-plan-step-toggle="step_1"]` to advance progress (`1/4`, `step_1` `done`, `step_2` `in_progress`), toggle collapse/expand via `[data-plan-toggle-summary]`, reload and switch between sessions to confirm exact step restoration, and verify zero horizontal overflow on mobile `390x844`.
- **Verify persistence across reload.** Run `reload`, click `#mainNav button[data-view="chat"]`, wait for `.msg-row.user` and `.msg-row.ai`, and run `api_check` on `/api/chat/sessions` verifying the session exists.
- **Verify `Ctrl+K` command palette.** Press `Control+k` (`{"action": "press", "key": "Control+k"}`), `wait_visible "#cmdPalFilter"`, fill `#cmdPalFilter` with `"笔记"`, `assert_text` `"打开笔记"` inside `#cmdPalList`, then press `Escape` and verify `#modalRoot` hides.
- **Proof.** Capture `chat-reply.aria.txt`, `chat-reply.png`, and `cmd-palette.png` inside `.scratch/verify-knowweave/<run-id>/`.

## Gotchas

- Pressing `Enter` while an IME composition is active is intentionally blocked by `index.html`'s capture-phase `compositionend` guard; click `[data-send-btn]` for deterministic submission.
- While a turn is streaming, `[data-send-btn]` is replaced by `[data-stop-run]`. Wait for `[data-send-btn]` to reappear before reloading or taking the final screenshot.
- Without a configured cloud API key, replies come from `backend/app/providers/mock.py` (`离线模拟模型`). Record in your report that mock streaming proved UI/SSE/DB persistence, not live LLM reasoning.
- On narrow viewports (`<= 860px`), split chat (`Ctrl+\`) is disabled by design (`main.js`).
- Inline code cards (`details[data-inline-code-card]`) lazy-mount `.vsc-ide-card` only when expanded (`toggle` event) to keep collapsed chat threads lightweight; lightweight JS runs inside an ephemeral `<iframe data-kw-code-sandbox="1" sandbox="allow-scripts">` removed immediately after completion.
- Triggering chat summary (`#btnTopSummarize` / `[data-end-summarize]`, `POST /api/chat/sessions/{sid}/end`) or single-message save (`[data-msg-act="save-note"]`, `POST /api/chat/sessions/{sid}/message-draft`) creates a `kind="note"` draft in `study_drafts` using default style `style:deep_logic` with `0` formal vault writes until explicitly approved; `#modalQuickStyleSeg` toggles `deep_logic` <-> `outline` in-place via `POST /api/chat/drafts/{did}/restyle`.
- Plan State (`GET/PUT /api/chat/sessions/{sid}/plan`, `PATCH /api/chat/sessions/{sid}/plan/steps/{step_id}`, `POST /api/chat/sessions/{sid}/plan/restore`) enforces a `< 3` steps stealth rule: 1–2 step Q&A never mounts `[data-plan-state-bar]` or injects `<plan_state_checkpoint>`; 3+ step tasks inject `<plan_state_checkpoint>` strictly in tail `system_dynamic` without mutating frozen `system_static` SHA-256.
