# 25: 纯本地两连崩安全自愈模式与零静默遥测的脱敏故障包手动导出

**What to build:** 让软件在极端故障下也能体面自救且绝不偷传用户半点隐私——遇到异常配置或显卡驱动问题导致连续闪退/启动失败两次时，第三次打开自动切入安全修复模式（临时静置高阶动态着色器与自定义扩展插件，提供一键自救恢复外观而不动任何学习数据与密钥）；需要反馈排障时，由用户亲自点击导出脱敏故障包（`Sanitized Crash Bundle`），在本地打包前自动将所有私人笔记字句、对话正文、电脑系统用户名、API 密钥令牌和局域网地址刮得一干二净，软件在后台永远保持零静默错误上报与零遥测追踪。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF, 19: 八项精细外观与交互手感全量真接线、手机自定义 HSV 调色盘与省电静态默认

**Status:** resolved

- [x] 模拟客户端连续两次启动未完成就绪握手即异常中断，第三次启动自动进入安全修复模式（静置背景动效、停用第三方自定义插件并展示自救恢复横幅），用户笔记仓库、数据库与系统密钥完好无损。
- [x] 在包含真实笔记正文、对话记录、模拟 `sk-` 密钥、操作系统用户名路径及 `192.168.x.x` 内网地址的环境中手动导出脱敏故障包：对导出归档内全部文件做全文扫描，上述五类隐私与凭据特征命中数均为 `0`；全应用运行期后台自动遥测出站请求数为 `0`。

## Comments

### Verification Evidence (Track F · `feat/ticket-25`)
- **TDD & Regression Suite (`pytest` + `eval_suite` + `node --check`):**
  - `node --check frontend/js/{boot_guard,main,shader_bg,studio_view}.js` -> 4/4 valid; static hygiene check -> 0 colorful system Emoji, 0 secret-pattern hits.
  - `backend\.venv\Scripts\python.exe -m app.harness.eval_suite` -> 30/30 passed (100%).
  - `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_crash_safe_recovery_and_sanitized_bundle.py -v` -> 6/6 passed (`Slice 1` 5-class zip sanitizer & auditor, `Slice 2` loopback-only safe-mode/crash-bundle HTTP APIs with `ERR_FORBIDDEN`, `Slice 3` zero backend outbound telemetry & URI credential scrubbing, `Slice 4` Chromium 2-crash handshake + one-click self-heal zero HTTP>=400 errors, `Slice 5` desktop/mobile Settings diagnostics `.zip` export, `Slice 6` spaced OS paths, common short OS usernames JSON key preservation & offline JSON fallback allowlist).
  - Related error-code regression suites (`test_error_codes_base.py`, `test_domain_error_codes_migrate.py`) -> 24/24 passed with Ticket 25 suite.
- **Independent Dual-Viewport `/verify-knowweave` (`--run-id t25-v4`):**
  - Proof directory: `.scratch/verify-knowweave/t25-v4/` (21 preserved artifacts; isolated ephemeral port `23317`, `kw_verify.py cleanup --run-id t25-v4` verified `kw_verify.py list` empty).
  - `doctor.json`: `ok: true` (all 11 routers, isolated DB, `sqlite_quick_check: "ok"`).
  - `desktop-safe-and-diag.transcript.json` (`1440x900`): `ok: true` (22/22 steps, 0 console/page/HTTP errors).
  - `mobile-safe-and-diag.transcript.json` (`390x844`): `ok: true` (19/19 steps, 0 console/page/HTTP errors; real unforced clicks through `#mobSettingsTabBar [data-mob-st-tab="system"]` -> `[data-open-st-tab="stack"]`).
  - `deep-probe-report.json`: 10/10 criteria PASS — real 2-crash handshake on both Desktop & Mobile pauses third-party plugin `third-party-verify-ext` before `chat.init()` (`0` custom commands in `/api/harness/commands`), silences shader (`loopRunning: false`, `effectiveMotion: 0`), single solid primary CTA in `renderStack`, desktop export toast clears `#kwSafeModeBanner` by `13.61px` (`0px` overlap), mobile banner clears `#mobSettingsTabBar` and `#spiroCoreHit` (`96px` bottom clearance, `10px` side margins, `0px` horizontal overflow), both `verified-crash-bundle-desktop.zip` and `verified-crash-bundle-mobile.zip` audit **`0/5`** sensitive leaks (including spaced paths & real host OS username) with `sqlite_quick_check: "ok"`, `#btnGbOneClickHeal` returns `HTTP 200` (`density: "comfortable"`) and `#btnGbExitSafe` restores custom plugins across 2 reloads while preserving 100% of notes, `_private/` diary, chat messages, DB, and model API keys; English banner (`en-safe-mode-banner.png`) renders clean English copy; session-wide `external_request_count: 0`, `console_error_count: 0`, `page_error_count: 0`, `http_error_count: 0`.
- **Two-Axis Code Review (Standards + Spec):**
  - Resolved all Axis 1 (Standards) & Axis 2 (Spec) findings: switched diagnostics 403s to registered `ERR_FORBIDDEN`, raised mobile dock to `96px`/`10px` (`DESIGN.md`), enforced Single Solid CTA Rule in `renderStack` and `renderPluginsWithSafeModeNotice`, fixed spaced-path scrubbing and short-username JSON key protection, tightened offline JSON fallback to strict allowlist, awaited `syncSafeModeToBackend` before `chat.init()`, reverted unrelated `index.html` pre-boot edits, fixed `oneClickSelfHeal` full appearance reset (`density: 'comfortable'`), synced `#btnRepDisableRecent` safe-mode state, lifted desktop `#toastRoot` to `100px`, and added EN bilingual UI copy.
- **Root Integrator Preflight Gate (2026-12-14):** Rebased onto `main` (`5502026`) with 0 conflicts, fast-forward merged, and verified full 6-gate `backend\.venv\Scripts\python.exe scripts\preflight.py` (`1037` repo files clean, `174` web assets SHA-256 identical, `43` ES modules valid, `72` UI/harness files zero-Emoji, `eval_suite` `33/33` passed, `pytest` `390 passed`). Status flipped to `resolved`.
