# Chat workbench

The `对话` workspace lets a learner open a new conversation session, send a prompt and receive a streamed reply (using the built-in offline mock model when no API key is configured), search and switch sessions, and open the `Ctrl+K` command palette.

## Sub-features

- `chat-enter` switches from `今日` into the `对话` workspace.
- `chat-new-session` creates a fresh server-backed session from the sidebar.
- `chat-send-stream` submits a user message and streams an assistant reply into the conversation thread.
- `chat-persist` retains both user and assistant messages after a full page reload and in `/api/chat/sessions`.
- `chat-cmd-palette` opens the `Ctrl+K` command palette and filters actions.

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
- **Verify persistence across reload.** Run `reload`, click `#mainNav button[data-view="chat"]`, wait for `.msg-row.user` and `.msg-row.ai`, and run `api_check` on `/api/chat/sessions` verifying the session exists.
- **Verify `Ctrl+K` command palette.** Press `Control+k` (`{"action": "press", "key": "Control+k"}`), `wait_visible "#cmdPalFilter"`, fill `#cmdPalFilter` with `"笔记"`, `assert_text` `"打开笔记"` inside `#cmdPalList`, then press `Escape` and verify `#modalRoot` hides.
- **Proof.** Capture `chat-reply.aria.txt`, `chat-reply.png`, and `cmd-palette.png` inside `.scratch/verify-knowweave/<run-id>/`.

## Gotchas

- Pressing `Enter` while an IME composition is active is intentionally blocked by `index.html`'s capture-phase `compositionend` guard; click `[data-send-btn]` for deterministic submission.
- While a turn is streaming, `[data-send-btn]` is replaced by `[data-stop-run]`. Wait for `[data-send-btn]` to reappear before reloading or taking the final screenshot.
- Without a configured cloud API key, replies come from `backend/app/providers/mock.py` (`离线模拟模型`). Record in your report that mock streaming proved UI/SSE/DB persistence, not live LLM reasoning.
- On narrow viewports (`<= 860px`), split chat (`Ctrl+\`) is disabled by design (`main.js`).
- Triggering chat summary (`#btnTopSummarize` / `[data-end-summarize]`, `POST /api/chat/sessions/{sid}/end`) or single-message save (`[data-msg-act="save-note"]`, `POST /api/chat/sessions/{sid}/message-draft`) creates a `kind="note"` draft in `study_drafts` using default style `style:deep_logic` with `0` formal vault writes until explicitly approved; `#modalQuickStyleSeg` toggles `deep_logic` <-> `outline` in-place via `POST /api/chat/drafts/{did}/restyle`.
