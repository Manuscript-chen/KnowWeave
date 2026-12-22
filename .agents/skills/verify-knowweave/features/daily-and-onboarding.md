# Daily home and onboarding

First-time users see the onboarding wizard to skip into a clean workspace or import starter demo data, then land on the `今日` daily overview with desktop sidebar and mobile dial navigation.

## Sub-features

- `ob-auto-open` displays the onboarding modal automatically when `profile.onboarded` is `false`, leading with `#obCloudGuideCard` (Cloud PAYG & Token Plan / Coding Plan quick setup plus honest Offline Demo Mode badge `#obDemoModeBadge`).
- `ob-skip` enters a neutral blank `今日` workspace without injecting a forced default major, keeping `#kwDemoModeSidebarBadge` (desktop) and `[data-kw-demo-strip="1"]` (mobile) visible across all 7 destinations until a live model is routed.
- `ob-demo-seed` imports starter notes, concepts, question set, and FSRS cards from the onboarding button.
- `daily-overview` renders the daily plan, goal ring, quick question input, dynamic cross-subject Daily Mainline (`#dailyHeroLiveTag` when rerouted), Pin Lock (`#btnDailyPinMainline`, `#dailyHeroPinnedTag`), honest empty state (`#dailyEmptyHonestHint` with zero static template cards on empty DB), detail-modal draft card staging (`#btnModalGenCards`, `#btnModalOpenDrafts`), and quick flashcard re-queue (`#dailyFlashStage[data-card-id][data-requeued]`) with live review/progress badges (`#dailyTodayReviewsBadge`, `#dailyHeroReviewsBadge`).
- `nav-responsive` switches views via the desktop sidebar (`1440x900`) and the ADR-0010 Scheme 2 mobile unified drawer (`.kw-mob-menu-btn` -> `#sidebar.mob-open`, `390x844`; optional floating dial `#spiroCoreHit` stays off by default).
- `models-health-and-budget` provides one-click cloud key health check (`#btnHealthCheckAllModels` highlighting `401/403` invalid keys in `#kwHealthCheckSummary`) and the Dual-Track AI Budget panel (`#kwDualTrackBudgetCard`, with `#kwBudgetTrackSub` quota bars free of phantom USD, `#kwBudgetTrackPayg` editable reference price table + USD redline aligned to `rollover_hour`, and `#kwBgLocalLockChip` background local-model lock status).

## How to get to it (user POV)

- Open `/` on a clean data directory (`onboarded: false`) to trigger the onboarding modal automatically.
- Click the `今日` button (`#mainNav button[data-view="daily"]`) or brand logo (`#btnRailBrand`) in the desktop sidebar.
- Press `Ctrl+K` and select `修改学段、年级与在学方向` or `回到今日`.
- On mobile (`<= 860px`), tap the top-left `≡` drawer trigger (`.kw-mob-menu-btn`) and select `今日` (`#sidebar.mob-open #mainNav button[data-view="daily"]`). When the optional `interaction.floating_ball` setting is enabled, `#spiroCoreHit` -> `[data-dial-id="nav_daily"]` also navigates here.

## Driving it with kw_verify

Preconditions:

- For `ob-*`: launch a clean blank instance (`kw_verify.py launch` without `--seed-demo`); `doctor` reports `onboarded: false` and `notes: 0`.
- For `daily-overview` and `nav-responsive`: launch with `--seed-demo` (or finish `ob-demo-seed`); `doctor` reports `onboarded: true`.

- **Verify first-launch onboarding.** Run `drive` with `{"action": "goto", "path": "/?lang=zh-CN"}` and `{"action": "wait_visible", "selector": "#btnObDemo"}`. The onboarding modal opens inside `#modalRoot` with `#btnObSkip`, `#btnObDemo`, `#btnObBlank`, and `#btnObAiStart`.
- **Import starter demo from UI.** Capture action state (`screenshot` + `aria_snapshot` named `onboarding-modal`), then run `{"action": "click", "selector": "#btnObDemo"}` and `{"action": "wait_hidden", "selector": "#modalRoot", "timeout_ms": 25000}`. The modal closes and `#homeDailyLayer` becomes active with seeded daily plan and recommendations.
- **Confirm seeded side effects.** Run `{"action": "api_check", "path": "/api/system/preferences", "contains": "\"onboarded\":true"}` and `{"action": "api_check", "path": "/api/notes/list", "contains": "傅里叶级数"}`. Preferences persist `onboarded: true` and 6 seeded notes exist.
- **Alternative clean skip path.** On a separate blank instance, click `#btnObSkip`, wait for `#modalRoot` hidden, reload, and verify `#modalRoot` stays hidden while `/api/notes/list` returns `[]`.
- **Mobile navigation drawer (Scheme 2 default).** Run `drive --viewport mobile --feature daily-and-onboarding --entry-point mobile-drawer` with `goto "/?lang=zh-CN"`, `click "#homeDailyLayer.active .kw-mob-menu-btn"`, `wait_visible "#sidebar.mob-open"`, `screenshot "mobile-drawer-open"`, `click "#sidebar.mob-open #mainNav button[data-view=\"notes\"]"`, `wait_visible "#view-notes.active"`, and `{"action": "ui_audit", "view": "notes"}`. The unified drawer opens cleanly with zero floating-ball obstruction.
- **Models one-click health check & dual-track budget.** Navigate to `设置` -> `模型服务` (`#studioNavBar [data-st-tab="models"]` on desktop; `#spiroCoreHit` -> `[data-dial-id="nav_studio"]` -> `[data-mob-st-tab="ai"]` -> `[data-open-st-tab="models"]` on mobile), verify `#kwDualTrackBudgetCard` (`#kwBudgetTrackSub` shows call/token quota bars without `$`, `#kwBudgetTrackPayg` shows editable reference pricing & USD redline), save limits with `#btnSaveDualBudget`, reload to verify persistence, and click `#btnHealthCheckAllModels` to confirm `#kwHealthCheckSummary` flags invalid/missing cloud keys (`[data-health-badge="auth_invalid"]`) while skipping unrouted local Ollama models.
- **Proof.** Capture `daily-loaded.aria.txt`, `daily-loaded.png`, and `mobile-dial-open.png`; confirm clean `.transcript.json`.

## Gotchas

- `kw_verify.py launch --seed-demo` sets `onboarded: true`, so the onboarding modal will not open automatically on a `--seed-demo` instance; use a clean launch to test `ob-*`.
- `#mobileTabbar` has been completely removed from DOM, JS, and CSS; mobile (`<= 860px`) defaults to ADR-0010 Scheme 2 (48px topbar + `.kw-mob-menu-btn` -> `#sidebar.mob-open`) with the unified 7 destinations (`今日 → 对话 → 笔记 → 知识网 → 练习 → 网课 → 设置`), while `#spiroCoreHit` / `#spiroDialRing` is opt-in via `interaction.floating_ball` and strictly non-blocking when off.
- Desktop `.daily-goal-box` retains the goal countdown ring, while mobile `.daily-goal-box` renders frameless (`border: 0`, transparent background) and hero astrolabe carries no native `title` tooltip (`U2`/`U9`).
- Desktop `#mainNav` presents all 7 primary destinations in the same canonical order: `daily` (`今日`), `chat` (`对话`), `notes` (`笔记`), `graph` (`知识网`), `learn` (`练习`), `media` (`网课`, `#mainNav button[data-view="media"]`), and `studio` (`设置`).
