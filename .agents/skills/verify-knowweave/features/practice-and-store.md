# Practice and content store

The `练习` center combines question sets with grading feedback, spaced-repetition review cards, wrong-question review, a staging drafts inbox, and the `资料商城` content store backed by offline seed packs in `knowweave-content-packs/`.

## Sub-features

- `learn-grade-question` enters an answer in a question set and displays graded feedback.
- `learn-tabs` switches between `题库` (`practice`), `计划与闪卡` (`overview`), `错题本` (`wrong`), and `草稿箱` (`drafts`).
- `staging-drafts-box` previews all pending AI-generated notes (`kind="note"`), flashcards (`kind="card"`), and practice questions (`kind="question"`) from `study_drafts`, allows inline editing and in-place `deep_logic` (default) <-> `outline` style toggling on note drafts, and supports single or batch approve/discard before anything enters formal vault/cards/questions.
- `store-browse` opens `资料商城` from the `练习` topbar and lists all-stage (`幼儿园` / `小学` / `初中` / `高中` / `大学` / `考研` / `竞赛`) packs + `基础文献参考箱` from `knowweave-content-packs/MANIFEST.json` and `store_catalog_index.json`.
- `store-mini-window` opens the 6-tab compact floating store (`#btnOpenMiniStore` / `#miniStorePanel`) cleanly on both desktop (`1440x900`) and mobile (`390x844`) with 1-row 6-tab bar (`#miniStoreTabSeg`) and unobstructed `#btnMiniStoreClose`.
- `store-custom-translate` opens the multi-language translation modal (`[data-translate-pack]` / `#btnDetTranslate`), supports following UI language or any custom target language (`#trCustomLangInp`), pops up `#kwBatchTranslateConfirmBox` when uncached batch count > 5, enforces dual-track budget gates (`providers.registry`), caches only real online translations (`mock_fallback=0`), and purges legacy `mock_fallback=1` rows.
- `store-public-extract` opens `#btnOpenPublicExtract` (`POST /api/store/extract/public-web` and `/api/store/extract/public-pdf`), enforcing Fail-Closed SSRF, Airgapped Offline, and zero login/captcha/paywall bypass while routing 100% of extracted items into `study_drafts` (`练习 → 草稿箱`).
- `store-versioned-split` inspects `GET /api/store/packs/upgrade-status` and runs `POST /api/store/packs/upgrade-split` to safely split legacy `pack_version < 2` (`local-kb-downloaded-cs-core`) monolithic packs with code-fence state tracking (` ``` ` / ` ~~~ `), preserving SPDX attribution and existing concepts/review links while leaving single-lesson notes intact.
- `store-install-pack` installs an offline quiz pack (e.g., `digital-logic-zh`) into question sets without network access.
- `store-persist` shows the newly installed question set in `练习` and `/api/learn/sets`.

## How to get to it (user POV)

- Click `练习` (`#mainNav button[data-view="learn"]`) in the desktop sidebar.
- Inside `练习`, click `#btnLearnOpenStore` (`资料商城`) in the topbar tab strip (`#learnTabSeg`).
- Press `Ctrl+K` and choose `打开练习` or `打开资料商城（开放题库与讲义下载）`.
- On mobile (`<= 860px`), tap `.kw-mob-menu-btn` and pick `练习` (`#sidebar.mob-open #mainNav button[data-view="learn"]`).

## Driving it with kw_verify

Preconditions:

- Isolated instance launched with `--seed-demo` (`onboarded: true`) and healthy per `kw_verify.py doctor`.
- Offline seed packs are present in `knowweave-content-packs/MANIFEST.json` (including `digital-logic-zh`).

- **Open practice view.** Run `goto "/?lang=zh-CN"`, click `#mainNav button[data-view="learn"]`, and `wait_visible "#questionArena"`. The seeded set `微积分与傅里叶精选题` loads with question cards and `[data-submit-q]` buttons.
- **Submit an answer and check grading.** Wait for the first `[data-submit-q]` button, fill the corresponding answer input (`input[id^="qans-"], input.inline-blank-inp` `nth: 0`) with `"0"`, click `[data-submit-q]` `nth: 0`, and wait for `.qa-answer-box` (`nth: 0`) to become visible with grading breakdown text. Capture `learn-graded.png` and `learn-graded.aria.txt`.
- **Inspect wrong book and drafts tabs.** Click `#learnTabSeg button[data-t="wrong"]` and assert seeded wrong questions appear (`api_check /api/learn/wrong`). Click `#learnTabSeg button[data-t="drafts"]` and assert the drafts inbox renders cleanly.
- **Open content store and install offline pack.** Click `#btnLearnOpenStore`, wait for `#view-store.active` (or mini-store `[data-pack-id="digital-logic-zh"]`), locate pack `digital-logic-zh`, click `[data-install-pack="digital-logic-zh"]`, and wait for installation confirmation (`api_check /api/learn/sets` containing `"数字逻辑"` or `"digital-logic-zh"`).
- **Confirm installed pack in practice.** Return to `练习` (`#mainNav button[data-view="learn"]`), reload if needed, and verify the new question set appears in `#view-learn`.
- **Proof.** Capture `learn-graded.png`, `store-catalog.png`, `store-installed.aria.txt`, and `/api/learn/sets` JSON.

## Gotchas

- `store_view.js` supports both full-screen `#view-store` and compact mini-window (`{ mini: true }`). Check which mode `#btnLearnOpenStore` opens on the current checkout before choosing `#storeSearchInp` vs `#miniStoreSearchInp`.
- Perceptual invariants (`U1`/`U6`/`U7`/`U9`): `#learnTabSeg` and `#storeCatSeg` clicks must not jump sibling tabs (`check_tab_jump`, `<= 1.5px`); `.kw-utab-cnt.is-accent` (`草稿箱` count) stays a clean unclipped accent number; `#practiceTopicInp` must not prefill raw daily task strings; mobile `#storeCatSeg` must not orphan-wrap onto a second row.
- Question grading for math blanks uses SymPy equivalence; invalid syntax or blank submission returns feedback rather than throwing an error.
- Only lightweight seed packs (`<= 8 MB`, marked `"on_box": true` in `knowweave-content-packs/MANIFEST.json`) work fully offline; remote catalog indexes require internet access and must not be assumed available in isolated offline runs.
- Ticket `08-staging-drafts-box-gate-and-deep-logic-notes.md` enforces the Staging Drafts Box gate: clicking `#btnAiGenQ` (`/api/learn/generate`), `#btnClassicQ` (`/api/learn/search-classic`), or `#btnOverviewAiFlash` (`/api/learn/ai-arrange {kind: "review"}`) stages items into `study_drafts` with `0` formal writes until approved in `#learnTabSeg button[data-t="drafts"]` (`[data-draft-commit]`, `#btnDraftCommitSelected`, `#btnDraftCommitAll`).
- Single-note style toggling in the Drafts Box (`[data-draft-restyle][data-style="outline"]` / `deep_logic`) calls `POST /api/learn/drafts/{id}/restyle` in-place without duplicating drafts or writing to the vault.
- Ticket `12-all-stage-content-store-custom-translation-and-pack-split.md`: `store_catalog_index.json` lives tracked in `knowweave-content-packs/store_catalog_index.json` (total pack dir `<= 8 MB`). `#btnOpenMiniStore` launches the 6-tab compact modal (`#miniStoreTabSeg button` count = 6, single row, `#btnMiniStoreClose` unobstructed on both `1440x900` and `390x844`). Multi-language translation via `[data-translate-pack]` triggers `#kwBatchTranslateConfirmBox` when uncached items > 5 and never persists offline/error fallbacks to `store_question_translations`. Public web/PDF extraction (`#btnOpenPublicExtract`) stages 100% into `study_drafts` with `formal_writes: 0`.
