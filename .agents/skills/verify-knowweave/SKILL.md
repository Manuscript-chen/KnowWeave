---
name: verify-knowweave
description: >-
  Drive a live isolated KnowWeave desktop or mobile web instance and FastAPI backend
  end-to-end with Playwright, perceptual UI/UX probes (U1-U12), and HTTP checks to prove
  UI quality, visual ergonomics, API, and vault behavior with screenshots, ARIA snapshots,
  and side-effect evidence. Use when verifying KnowWeave features, patrolling UI regressions,
  checking ticket acceptance criteria, reproducing visual or runtime bugs, or confirming
  regressions before finishing work.
---

# Verify KnowWeave

Drive a real, isolated **KnowWeave** instance (FastAPI backend + zero-build ES Modules web frontend) the way a learner uses it on desktop (`1440x900`) and mobile (`390x844`), and capture surviving proof artifacts.

**Always read the maintained feature map first:** [`features/README.md`](./features/README.md) indexes every mapped user-facing feature (`daily-and-onboarding`, `chat-workbench`, `notes-vault`, `knowledge-graph`, `practice-and-store`, `settings-and-media`), preconditions, and gotchas.

**For any UI, layout, CSS, motion, or visual regression check**, also read [`ui-audit-rubric.md`](./ui-audit-rubric.md) (`U1`–`U12` human-eye observation checklist + screenshot review protocol) and run `kw_verify.py ui-patrol`.

## Surface & Isolation

- **Primary surface:** Web UI served by `uvicorn app.main:app` (`frontend/index.html` + `frontend/js/*.js`), shared by browser, Windows WebView2 shell (`知络 KnowWeave.exe`), and Android Capacitor shell (`mobile/`).
- **Secondary surfaces:** FastAPI REST/SSE endpoints (`/api/*`) and the 4-layer release gate CLI (`scripts/preflight.py`, plus `--fast` for the ~6s inner loop).
- **Concurrency & isolation:** Multiple verification instances can run side by side because `kw_verify.py` allocates a unique `run_id`, an ephemeral port in `18765..28765`, and disposable `KW_DATA` / `KW_VAULT` directories under `%TEMP%\kw-verify-<run-id>\`.
- **Hard guardrails:**
  - Leave live port `8765`, reserved port `8767`, `backend/data/`, and `backend/vault/` completely untouched.
  - Set `PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring` (done automatically by `kw_verify.py launch`) so verification never reads or mutates Windows Credential Manager.
  - Run `kw_verify.py doctor --run-id <run-id>` before driving, and refuse to drive any instance not launched by this verification run.

## Launch

Invoke the workspace Python 3.13 runtime (`backend\.venv\Scripts\python.exe`) with [`scripts/kw_verify.py`](./scripts/kw_verify.py).

**Multi-step session across separate tool calls (recommended in Antigravity):** start `launch --foreground` as a background daemon (`run_command` with `IsDaemon: true`, `WaitMsBeforeAsync: 5000`) with an explicit `--run-id`, so the host job object keeps uvicorn alive until you run `cleanup`:

```powershell
# Pre-seeded demo instance (6 notes, 14 concepts + 2 ideas, 1 KB, 1 question set, 3 FSRS cards, onboarded=true)
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py launch --run-id demo-01 --seed-demo --foreground

# Or clean blank instance (triggers first-launch onboarding modal)
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py launch --run-id blank-01 --foreground
```

Wait until stdout prints `KW_VERIFY_READY run_id=<id> base_url=...` (or run `doctor --run-id <id>`).

**Single-command session:** when running `launch`, `doctor`, `drive`, and `cleanup` in one PowerShell script (same process lifetime), omit `--foreground` and wrap in `try { ... } finally { ... cleanup ... }`:

```powershell
$launch = backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py launch --seed-demo | ConvertFrom-Json
$runId = $launch.run_id
try {
  backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py doctor --run-id $runId
  # ... drive calls ...
} finally {
  backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py cleanup --run-id $runId
}
```

What `launch` does under the hood:
1. Starts `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port <PORT> --no-access-log` with `KW_DATA`, `KW_VAULT`, `NO_PROXY=127.0.0.1,localhost`, and `PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring`.
2. Waits until the process is alive **and** usable: `GET /api/health` returns `ok: true` with all 11 routers (`system`, `notes`, `kb`, `graph`, `learn`, `memory`, `chat`, `harness`, `sync`, `media`, `store`), `GET /api/system/preferences` returns `200` (SQLite init + `ensure_defaults` + `seed.on_startup` finished), and `GET /` serves the frontend shell.
3. With `--seed-demo`, calls `POST /api/system/seed-demo` and verifies `ok: true`.
4. Records PID, port, `base_url`, temp dirs, and evidence dir in `%TEMP%\kw-verify-<run-id>\instance.json`.

Without API keys, `ensure_defaults()` routes all tasks to the built-in `mock` provider (`离线模拟模型`), so chat SSE streaming, grading, and tools work offline with zero network calls or background Ollama wakeups.

Always run **Cleanup** after both passing and failing runs so no server process or temp directory is stranded.

## Doctor

Run this read-only check before your first drive and whenever anything looks off:

```powershell
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py doctor --run-id $runId
```

`doctor` exits `0` only when:
- Recorded `pid` is alive and its image is `python`.
- Recorded `port` is outside `{8765, 8767}` and `>= 18765`.
- `KW_DATA/kw.sqlite` exists inside the disposable temp dir (never `backend/data`).
- `/api/health` matches the launched `version` and reports all 11 routers.
- `/api/system/preferences` returns `200` and read-only counts (`notes`, `concepts`, `sessions`) succeed.

## Drive

Drive the live browser via `kw_verify.py drive` (launches headless Playwright Chromium via system `chrome`, falling back to `msedge` then bundled Chromium). Pass declarative JSON steps over stdin (`--actions -`) using a PowerShell single-quoted here-string with UTF-8 `$OutputEncoding` so PowerShell 5.1 preserves both quotes and Chinese characters:

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
{
  "steps": [
    {"action": "goto", "path": "/?lang=zh-CN"},
    {"action": "click", "selector": "#mainNav button[data-view=\"notes\"]"},
    {"action": "wait_visible", "selector": "#btnNewNote"},
    {"action": "click", "selector": "#btnNewNote"},
    {"action": "fill", "selector": "#newNoteTitle", "value": "验证笔记"},
    {"action": "click", "selector": "#confirmCreateNote"},
    {"action": "wait_visible", "selector": "#noteSourceArea"},
    {"action": "aria_snapshot", "name": "notes-created"},
    {"action": "screenshot", "name": "notes-created"},
    {"action": "api_check", "path": "/api/notes/list", "contains": "验证笔记"},
    {"action": "vault_check", "rel_path": "学习笔记/验证笔记.md", "contains": "验证笔记"}
  ]
}
'@ | backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py drive `
  --run-id $runId --feature notes-vault --entry-point sidebar-notes `
  --evidence-prefix notes-vault --viewport desktop --actions -
```

Supported step actions in `drive`:
- Navigation & input: `goto`, `reload`, `click`, `hover`, `fill`, `type`, `press`, `check`, `uncheck`.
- Waiting: `wait_visible`, `wait_hidden`, `wait_text`, `wait_not_text`, `wait_value`, `wait_ms` (prefer state/text/value waits over `wait_ms`).
- Assertions: `assert_visible`, `assert_hidden`, `assert_text`, `assert_not_text`, `assert_value`, `assert_attr`, `assert_count`.
- Perceptual UI probes (`U1`–`U12`): `ui_audit` (`view`, optional `checks`, `fail_on: "error"|"warn"|"none"`), `check_tab_jump` (`selector`, `max_shift_px`), `check_multiline`, `check_chevron` (`selector`), plus `--auto-ui-audit` on `drive` to run `U1`–`U12` automatically at the end of a journey.
- Evidence & side effects: `aria_snapshot`, `screenshot`, `api_check`, `vault_check`.
- Locator keys: `role` + `name` (preferred when accessible names exist), `label`, `placeholder`, `selector` (stable IDs / `data-*` handles), `text`, plus optional `within` and `nth`.

## Perceptual UI Patrol (Human-Simulating Eyes)

Functional pass (`console_errors == 0`) misses clipped subtabs, wrapped mobile toggles, raw native `<select>`, dual tooltips, static chevrons, multiline blank rows, click-jumping tabs, and visual text walls. Run the built-in dual-viewport patrol on a `--seed-demo` instance whenever UI, CSS, copy, or interaction code changed:

```powershell
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py ui-patrol `
  --run-id $runId --viewport both --lang zh-CN
```

Completion criterion for UI verification:
1. `ui-patrol` exits `0` (`error_count == 0`, `runtime_error_count == 0`) and writes `.scratch/verify-knowweave/<run-id>/ui-patrol/ui-patrol-report.json`.
2. Open the captured desktop and mobile screenshots with `read_file` and audit them against [`ui-audit-rubric.md`](./ui-audit-rubric.md) (`U1`–`U12`), reporting any warnings or visual flaws honestly in the rubric's defect table. Never mark a visual check passed without inspecting the rendered images.

Use `api` for standalone read-only inspection against the running instance:

```powershell
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py api --run-id $runId GET /api/notes/list --save notes-list.json
```

Pair UI verification with the repository's 4-layer release gate documented in [`AGENTS.md`](../../../AGENTS.md) (`--fast`, `--check-only`, or full 4-layer):

```powershell
backend\.venv\Scripts\python.exe scripts\preflight.py --fast
backend\.venv\Scripts\python.exe scripts\preflight.py
```

## Evidence

- **Proof location:** `.scratch/verify-knowweave/<run-id>/` (gitignored, outside `%TEMP%\kw-verify-<run-id>`, never deleted by `cleanup`).
- **Required artifacts per feature proof:**
  1. Action transcript JSON (`<prefix>.transcript.json`) recording `feature`, `entry_point`, viewport, every step result, and zero `console_errors` / `page_errors` / unexpected `http_errors`.
  2. ARIA snapshot (`<name>.aria.txt`) and screenshot (`<name>.png`) showing both the user action state and the resulting state with KnowWeave identity visible.
  3. Side-effect verification via a second user-facing view (reload/reopen) **and** `api_check` or `vault_check` confirming Markdown files on disk or SQLite rows persisted.
- **Proof standards:**
  - Exercise real user entry points (sidebar, modals, keyboard shortcuts, mobile dial), never internal JS setters (`window.KWApp.*`) or test-only shortcuts.
  - Note honestly when the offline `mock` provider stood in for a live cloud LLM — mock chat proves streaming/persistence/UI wiring, not cloud model reasoning quality.
  - Note honestly if a planned entry point from `PRODUCT.md` / `docs/tickets/` is not yet shipped on the current checkout; never weaken a journey to pass.

## Cleanup

Tear down after every run (including failed runs):

```powershell
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py cleanup --run-id $runId
```

`cleanup` kills only the recorded PID tree (`taskkill /PID <pid> /T /F`), verifies the ephemeral port closed, deletes `%TEMP%\kw-verify-<run-id>\`, and confirms `.scratch/verify-knowweave/<run-id>\` still exists with all proof files intact. Never kill by process name (`python.exe` or `uvicorn`).

To inspect and clean any stranded runs:

```powershell
backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py list
```

## Helpers

| File | Purpose | Invocation |
| --- | --- | --- |
| [`scripts/kw_verify.py`](./scripts/kw_verify.py) | Launch, doctor, Playwright drive, `ui-patrol`, API probe, cleanup, list | `backend\.venv\Scripts\python.exe .agents\skills\verify-knowweave\scripts\kw_verify.py <subcommand> ...` |
| [`scripts/ui_probes.py`](./scripts/ui_probes.py) | Shared `U1`–`U12` perceptual DOM/geometry/motion/ergonomics probes | Imported by `kw_verify.py` (`ui_audit` / `ui-patrol`) and `scripts/preflight.py` Layer 4 |
| [`ui-audit-rubric.md`](./ui-audit-rubric.md) | 12-dimension human-eye visual audit checklist & defect report table | Read before visually inspecting patrol screenshots |
| [`features/README.md`](./features/README.md) | Maintained verification feature map index & contract | Read before choosing recipes; update `features/*.md` when entry points or gotchas change |
| [`scripts/preflight.py`](../../../scripts/preflight.py) | 4-layer release gate (layer definitions live in [`AGENTS.md`](../../../AGENTS.md)) | `backend\.venv\Scripts\python.exe scripts\preflight.py` (supports `--fast` / `--check-only`) |
