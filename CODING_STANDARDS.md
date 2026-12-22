# CODING_STANDARDS.md

Judgement-call standards for KnowWeave code reviews (`/code-review` Standards axis). Apply every rule below to the diff. Mechanical invariants live in `scripts/preflight.py` (indexed in `AGENTS.md`) and do not need manual re-checking.

## 1. Single Owner & Seam Design

- **Privacy & settings SSOT**: read and validate privacy locks, preferences schema, data/vault roots, and rollover dates strictly through `backend/app/config.py`, and route all preference mutation side effects & remote whitelisted preference patches through `backend/app/preferences.py`.
- **Vault truth & isolation**: route every Markdown read/write, link resolution, and `_private`/`_memories`/`.conflict` boundary check through `backend/app/vault/store.py`.
- **Outbound HTTP boundary**: funnel every external network request, redirect hop, SSRF check, and airgapped-mode gate through `backend/app/net_guard.py`.
- **AI staging gate**: stage all AI-generated notes, flashcards, and practice questions through `backend/app/learn/drafts.py` before user approval writes to formal stores.
- **Session grants & hard walls**: evaluate tool approvals, per-session Project Mode scoping, and sensitive-path blocks solely through `backend/app/harness/permissions.py`.
- **Deep modules**: expose narrow public functions that hide storage layout, retries, and lock management; avoid shallow wrappers that leak internal invariants.
- **Public-seam tests**: assert behavior across public HTTP routes, service functions, or rendered UI rather than coupling to private `_helper` internals.
- **Modular bilingual UI copy**: place new UI strings in `frontend/js/i18n.js` / `frontend/js/i18n_ui_en.js` so English UI parity stays modular and maintainable.

## 2. Security & Trust Boundaries

- **Default-deny non-loopback & strict CORS**: keep non-loopback requests denied by default and CORS restricted to loopback origins in `backend/app/main.py`; expose LAN sync/remote endpoints only via explicit path allowlists paired with AEAD envelopes.
- **Fail closed without destroying keys**: fail closed on crypto, KeyStore/DPAPI, privacy-lock, SSRF, and sandbox errors; on transient OS KeyStore/DPAPI failures, surface an error and leave existing encrypted key stores intact instead of wiping keys or falling back to plaintext.
- **Origin-bound credentials**: bind stored credentials and auth tokens to immutable `(scheme, host, port)` origins so host/port/scheme mutations cannot replay secrets.
- **Cross-origin redirect stripping**: strip `Authorization`, `Proxy-Authorization`, `Cookie`, and API key headers whenever an outbound redirect crosses origin boundaries.
- **Atomic SQLite transactions**: wrap multi-table or read-modify-write SQLite mutations inside `with db.tx():`.
- **Never hold locks across `await`**: release synchronous, file, or DB locks before yielding to `await` so async endpoints remain deadlock-free.
- **Unbypassable sensitive-path wall**: keep `.env*`, `secrets.json`, `secrets.dpapi`, private key/keystore extensions, `.git/**`, `.ssh/**`, symlinks/junctions, and Windows NTFS ADS (`:$DATA`) blocked across read, write, tree, search, command, and rollback paths under every approval tier.

## 3. Frontend State & DOM Safety

- **DOMPurify last or DOM `Text` walker**: run `DOMPurify.sanitize()` as the final HTML transformation step, or transform only parsed DOM `Text` nodes via `TreeWalker` after sanitization—avoid regex mutations on already-sanitized HTML strings.
- **Monotonic `_seq` async guards**: guard every async view, panel, search, and preview loader with a monotonic `_seq` token (and `isConnected` check) so stale responses drop cleanly.
- **Escaped attributes & selectors**: escape HTML and `data-*` attribute interpolations with `esc()`, and wrap dynamic selector arguments with `CSS.escape()` before passing them to `querySelector`.
- **Complete teardown**: close SSE streams/generators, abort in-flight requests, clear timers, and unregister `window`/`document` listeners when views or modals unmount.

## 4. `DESIGN.md` Aesthetic Judgement Calls

- **Single Solid CTA Rule**: permit at most one solid `.btn.primary` per active view; style peer actions as secondary or ghost buttons (`<= 10%` accent viewport area).
- **Chip-vs-pill semantics**: render static metadata, counters, and non-interactive tags as neutral rectangular chips (avoid `999px` pill capsules or fake `pointer-events: none` buttons); reserve status dots strictly for live connection, execution, or mastery states.
- **Single-border surfaces**: apply at most one outer `1px` border per block, separating inner regions with `border-top` hairlines or `--bg-subtle` tonal fills.
- **No-Side-Tab Rule**: indicate active or semantic state with a full `1px` border, subtle `--accent-soft` tint, status dot, or fixed `8px` horizontal dash rather than a thick `border-left: 3px` accent bar.
- **Mobile navigation clearance & tabular counters**: keep the unified `48px` mobile topbar with top-left `≡` drawer trigger as the default mobile navigation (`interaction.floating_ball` defaults off, with hidden ball controls strictly `pointer-events: none; visibility: hidden;`), maintain `>= 96px + env(safe-area-inset-bottom)` bottom clearance on mobile sheets/drawers when the optional floating ball is enabled, and apply `font-variant-numeric: tabular-nums` to live counters and numbered indices.

## 5. Test Hygiene

- **Deterministic clocks**: drive date and rollover logic through `config.logical_today()` or injected/frozen clocks rather than wall-clock `date.today()` / `datetime.now()`.
- **Deterministic performance assertions**: verify algorithmic bounds, row counts, or numerical parity instead of live wall-clock CPU-ratio microbenchmarks that flake under load.
- **Loud failures over silent skips**: let broken paths or missing test fixtures fail; use `pytest.skip` solely for genuinely absent optional host hardware (such as physical microphones or attached Android devices).
