# Issue tracker: Git-Tracked Markdown

Issues, specs, and implementation tickets for KnowWeave live as version-controlled markdown files under `docs/tickets/` so they travel with the repository across machines and GitHub pushes without requiring the `gh` CLI.

## Conventions

- Roadmap & frontier index: `docs/tickets/README.md`
- Implementation tickets: one file per ticket at `docs/tickets/issues/<NN>-<slug>.md`, numbered from `01` in dependency order (never a single combined tickets file)
- Triage state is recorded as a `**Status:**` line near the top of each ticket file (`ready-for-agent`, `claimed`, `resolved`, or a role from `triage-labels.md`)
- Blocking edges are recorded as a `**Blocked by:**` line listing gating ticket numbers/titles, or `None (can start immediately)`
- Throwaway prototypes stay isolated in gitignored `.scratch/` while validated state machines or schemas are inlined directly into the relevant ticket
- Comments and execution notes append to the bottom of the ticket file under a `## Comments` heading

## When a skill says "publish to the issue tracker"

Create one file per ticket under `docs/tickets/issues/<NN>-<slug>.md` (and update `docs/tickets/README.md` when adding or reordering tickets).

## When a skill says "fetch the relevant ticket"

Read the ticket file at `docs/tickets/issues/<NN>-*.md` matching the requested ticket number or path.

## Frontier & Wayfinding operations

- **Frontier**: scan `docs/tickets/issues/` in numeric order for tickets whose `**Status:**` is `ready-for-agent` and whose `**Blocked by:**` tickets are all `resolved`.
- **Claim**: set `**Status:** claimed` before modifying business code, respecting single-writer serialization on shared mega-files (`frontend/css/app.css`, `frontend/js/chat_view.js`, `backend/app/harness/agent.py`, `backend/app/api/sync.py`).
- **Resolve**: check off all `- [x]` acceptance criteria after running `backend\.venv\Scripts\python.exe scripts\preflight.py`, append verification output under `## Comments`, and set `**Status:** resolved`.
