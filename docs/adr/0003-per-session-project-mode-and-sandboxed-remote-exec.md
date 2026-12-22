# Per-Session Project Mode Isolation and Diff-Confirmed Collaborative Editing

We decided to move mounted local code workspace bindings from global application settings to explicit single-session Project Mode chat bindings, require visual red-green diff confirmation (with optional session-scoped allowance and one-click rollback snapshots) before writing project files, hard-block `.env`/private-key/`.git` paths, disallow project disk mutations in tutor/quiz/reading modes, and limit remote mobile code checks strictly to sandboxed runner commands.

## Considered Options

- **Keep global workspace binding & silent direct overwrites**: Convenient for autonomous coding agents, but lets study modes leak disk access and risks corrupting learner repositories or leaking secrets without educational diff review.
- **Disallow paired mobile code execution completely**: Eliminates remote risk, but breaks the dual mobile role as both a light reviewer and a remote terminal.

## Consequences

- Red-green diff preview cards double as a transparent "learn-by-doing" teaching aid while safeguarding local project integrity.
- Paired remote execution reuses hardened sandbox boundaries rather than arbitrary host shell access.
