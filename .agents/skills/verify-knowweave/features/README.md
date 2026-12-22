# KnowWeave verification map

This directory is the maintained verification source for KnowWeave's user-facing behavior across its desktop (`1440x900`) and mobile (`390x844`) web UI and FastAPI backend. Read this index before driving the app, then follow the matching feature file.

## Baseline preconditions

- Launch an isolated instance with `backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py launch --run-id <id> --foreground` (started with `IsDaemon: true` for multi-call sessions, or omit `--foreground` inside a single `try / finally` script); add `--seed-demo` when a feature requires seeded notes, concepts, question sets, and FSRS cards.
- Confirm `KW_DATA` and `KW_VAULT` live under `%TEMP%\kw-verify-<run-id>\`, the port is `>= 18765` (never `8765` or `8767`), and `PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring` is active.
- Run `kw_verify.py doctor --run-id <run-id>` before the first drive and verify `ok: true`, all 11 routers loaded, and isolated `kw.sqlite` present.
- Refuse to drive any instance not launched by this verification run.

## Driving conventions

- Start each recipe from the precondition state listed in that feature file (clean blank vs `--seed-demo`).
- Prefer accessible roles/names (`role` + `name`, `label`, `placeholder`) and stable DOM IDs / `data-*` handles over layout coordinates or CSS class chains.
- Pass JSON actions to `kw_verify.py drive --actions -` via a single-quoted PowerShell here-string (`@' ... '@`) so PowerShell 5.1 does not strip quotes.
- Treat the offline `mock` provider (`离线模拟模型`) honestly: it verifies SSE streaming, UI rendering, tool wiring, and persistence without network keys, not real cloud LLM quality.
- Always run `kw_verify.py cleanup --run-id <run-id>` after both passing and failing runs; cleanup removes the server and `%TEMP%\kw-verify-<run-id>\` while preserving proof artifacts under `.scratch/verify-knowweave/<run-id>/`.

## Proof and skip reporting

- Capture both the user action state and the resulting state, not only the final screen.
- UI proof requires an ARIA snapshot (`.aria.txt`), a screenshot (`.png`) with KnowWeave identity visible, and a clean `.transcript.json` with zero uncaught `page_errors`, `console_errors`, and unexpected `http_errors`.
- Persistence proof requires a second user-facing view (reload/reopen) plus a read-only `api_check` or `vault_check` confirming stored files or SQLite records.
- Record `--feature` and `--entry-point` on every `kw_verify.py drive` call.
- Report an unreachable or unshipped entry point with the attempted handle and unmet precondition (for example, a planned ticket not yet merged on the current checkout). Do not report a skipped entry point as verified through a different path.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior, followed by exactly four H2 sections in this order:

1. `Sub-features` lists short IDs with one line per behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with kw_verify` starts with `Preconditions:` and uses labeled bullets pairing each user action with exact steps and observable results.
4. `Gotchas` lists real traps, seed dependencies, and baseline vs planned-ticket boundaries.

## Features

- [Daily home and onboarding](./daily-and-onboarding.md) covers first-launch cloud/demo onboarding (skip vs demo seed), honest offline demo badges, dynamic cross-subject `今日` mainline with pin lock, one-click cloud key health checks & dual-track AI budget (`06`), and unified 7-destination desktop/mobile navigation chrome.
- [Chat workbench](./chat-workbench.md) covers `对话` session creation, offline mock SSE reply, Stepboard + RAG `[1]` citation tracing, desktop dual-pane switching, inline sandboxed code cards, stealth 3+ step `plan_state` checklists (`15`), per-session isolated Project Mode with red-green diff approval, byte-exact rollback & sensitive-path hard walls (`16`), and the `Ctrl+K` command palette.
- [Notes vault](./notes-vault.md) covers `笔记` creation, live Markdown/KaTeX split editing, external file-watch dirty-draft protection & conflict modal, Obsidian encoding/wikilink compatibility, save and disk persistence, and hybrid search.
- [Knowledge graph](./knowledge-graph.md) covers `知识网` canvas and list layouts, hidden-by-default unlearned node toggles, dual-track manual mastery & attribution, adding concepts with achievement pulse, and quick search.
- [Practice and content store](./practice-and-store.md) covers `练习` question grading, wrong book, staging drafts inbox (`deep_logic` ↔ `outline` restyling), and all-stage `资料商城` (full catalog + 6-tab mini-window, custom-language translation, public web/PDF extraction, versioned pack splitting, and offline seed pack install).
- [Settings and media companion](./settings-and-media.md) covers `设置` unified `@layer` skins/themes, full-site `zh-CN`/`en` parity & `ERR_*` bilingual error mapping (`22`), 8 fine appearance/interaction preferences, mobile HSV picker & static-motion default, dual privacy locks, clean keyword RAG & V6 memory isolation, mDNS/QR AEAD pairing, append-only sync conflict backups & paired remote terminal (`23`–`24`), two-crash Safe Recovery Mode & zero-telemetry Sanitized Crash Bundle (`25`), and `网课` course companion with a sample lesson.
- **Perceptual UI patrol (`U1`–`U12`)**: after driving feature flows, run `kw_verify.py ui-patrol --run-id <id> --viewport both` and open the saved desktop/mobile PNGs with `read_file` against [`../ui-audit-rubric.md`](../ui-audit-rubric.md) to verify zero clipping, dual tooltips, raw selects, static chevrons, menu duplication, click-jumping tabs, multiline blank rows, or mobile switch/strip wrapping.
- Release gate & Android `minSdk 23+` / dual-viewport 7-destination smoke (`26`): run `scripts/preflight.py` (`--fast` during iteration, full 4-layer gate before release) per [`SKILL.md`](../SKILL.md).
