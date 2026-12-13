# AGENTS.md

## Agent skills

### Issue tracker

Issues, specs, and vertical-slice tickets live as Git-tracked markdown files under `docs/tickets/` (one file per ticket at `docs/tickets/issues/<NN>-<slug>.md`). See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical triage roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) recorded in each ticket's `**Status:**` field. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout rooted at `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.

## Environment & Release Invariants

- **Python runtime**: invoke `backend\.venv\Scripts\python.exe` explicitly (Python 3.13); run tests on isolated temp directories (`KW_DATA`, `KW_VAULT`) and ephemeral high ports (`18765+` or port `0`), leaving live port `8765` and reserved port `8767` untouched.
- **Preflight gate**: run `backend\.venv\Scripts\python.exe scripts\preflight.py` before finishing any ticket (`pytest`, `eval_suite`, `node --check`, `frontend/` ↔ `mobile/www/` SHA-256 parity, zero-Emoji & secret hygiene).
- **Mobile derived web bundle**: `mobile/www/` and `mobile/android/app/src/main/assets/public/` are build-derived from `frontend/` via `node mobile/scripts/sync_web.mjs` (gitignored); Android Gradle builds require `JAVA_HOME=C:\Android\jdk-17` and `ANDROID_HOME=C:\Android\Sdk` (see `mobile\build_apk.bat`).
- **Content packs**: `knowweave-content-packs/` holds only the lightweight (`<=8 MB`) offline seed packs; full-stage K–12 through competition expansion packs live in an external open-content repository referenced via catalog manifests, and `Official Public Relay` lives in its own external backend repository (`docs/官方公网中继外部子工程立项书_20261213.md`).
