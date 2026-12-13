# 26: Android minSdk 23+ 安全升级、Windows 装卸加固与四层公开发版质量总门禁通关

**What to build:** 完成面向陌生大众公开发行前的最后一道跨端封装加固与总体验收——手机端淘汰十年前老旧的 Android 5.x 系统（升级至 Android 6.0 `minSdkVersion 23+` 硬件密钥库与分域网络安全配置，彻底移除旧版伪加密明文回退），桌面端加固安装与卸载流程（自动过滤系统应用商店空壳 Python 占位程序，确保安装稳妥、卸载干净无残留）；一次性串联跑通四层自动化质量体检总门禁，确保双端静态资产零漂移、中英双语全打通、安全隐私零敞口。

**Blocked by:** 11: 外部改盘热监听、窗口未保存脏草稿优先保护与 Obsidian 编码及公式兼容加固, 18: 清零样式表 !important 与生效毛玻璃及模态弹窗/移动抽屉无障碍收口（Contract）, 22: 全部 API 路由与流式通知英文错误码收口及全站英文模式零中文残留门禁（Contract）, 24: 双端离线流水无损合并、笔记冲突备份副本与配对远程终端（白名单调参 + 防爆沙箱代跑）, 25: 纯本地两连崩安全自愈模式与零静默遥测的脱敏故障包手动导出

**Status:** ready-for-human

- [x] Android 工程最低版本升至 `minSdkVersion = 23`，原生代码中 `b64:` 明文回退分支彻底清零，全局明文流量开关替换为分域网络安全策略文件且具备正式签名构建配置；执行移动端同步与构建脚本后编译与原生单测退出码为 `0`，且前端源码与移动端打包资产 SHA-256 差异文件数为 `0`。
- [x] Windows 启动器与安装卸载器通过重编译校验，准确过滤 `WindowsApps` 空壳 Python 占位路径且支持进程占用检测输出。
- [x] 单命令总门禁一次性全绿通过四层体检：① 隔离后端全量回归单测全绿且 `PRAGMA quick_check` 为 `ok`；② Agent Harness 离线评测集 `>= 28` 项全绿；③ OpenAPI 与前端客户端接口契约、零生效毛玻璃、零业务 `!important`、零彩色系统 Emoji、中英双语错误码 100% 映射静态检查全绿；④ 无头浏览器在桌面（`1280×800`）与手机（`360×780`）双视口走通全部 7 项一级目的地核心交互零报错。

## Comments

### 2026-12-13 — Track F-Release Automation & Verification Summary (`feat/ticket-26`)

- **Android 6.0+ (`minSdkVersion = 23`) Security, Network Policy, Release Signing & Build:**
  - Upgraded `mobile/android/variables.gradle` (`minSdkVersion = 23`), extracted pure fail-closed `SecretVaultCodec.java` (AES-256-GCM `gcm:<iv>.<ct>`, zero `b64:` plaintext fallback), replaced global `android:usesCleartextTraffic="true"` in `AndroidManifest.xml` with `android:networkSecurityConfig="@xml/network_security_config"` (`res/xml/network_security_config.xml`: `<base-config cleartextTrafficPermitted="false">` + scoped loopback/local domains), hardened `mobile/capacitor.config.json` (`server.cleartext = false`, removed hardcoded `webContentsDebuggingEnabled = true`), added fail-closed `keystore.properties`-driven `signingConfigs.release` in `mobile/android/app/build.gradle` + tracked template `mobile/android/keystore.properties.example` + `.gitignore` rules, and updated `mobile/build_apk.bat` & `mobile/package.json`.
  - Verified commands (all exit code `0` except intentional fail-closed release check):
    - `node mobile/scripts/sync_web.mjs` + `npx cap sync android` (`175/175` `mobile/www/` + `175/175` `android/app/src/main/assets/public/` SHA-256 identical)
    - `gradlew.bat testDebugUnitTest --rerun-tasks --no-daemon` (`LaunchSafetyTest`: 2/2, `SecurityContractTest`: 5/5, `ExampleUnitTest`: 1/1 -> **8/8 passed**)
    - `gradlew.bat assembleDebug --no-daemon` (`app-debug.apk` built cleanly; merged manifest verified `minSdkVersion="23"`, `networkSecurityConfig`, zero `usesCleartextTraffic="true"`)
    - `gradlew.bat assembleRelease --no-daemon` without `keystore.properties` failed closed (`rc=1`, actionable `keystore.properties` message)
- **Windows Launcher & Installer/Uninstaller Hardening:**
  - Hardened `backend/native/launcher.cs` and `backend/native/installer.cs` with `WindowsApps` path rejection, Win32 `IO_REPARSE_TAG_APPEXECLINK` (`0x8000001B`) + 0-byte stub detection (preserving legitimate NTFS symlinks), Microsoft Store exit-9009 / redirect message probe (`ProbeUsablePython`), numeric `Python3*` sorting, Win32 Restart Manager (`rstrtmgr.dll`) + `QueryFullProcessImageName` active lock detection with exact PID/path attribution, lock-first abort ordering before shortcut/registry/file mutations, `/NOSHORTCUTS` isolation, Zip Slip trailing-separator enforcement, `WorkingDirectory = TEMP` self-delete cleanup, and CLI diagnostics (`--check-python`, `/CHECKPYTHON`, `/CHECKLOCKS`).
  - Verified via `backend/tests/test_release_packaging_and_four_layer_gate.py` compiling BOTH `launcher.cs` and `installer.cs` with `C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe` (`rc=0`) and executing runtime stub filtering, live Restart Manager PID lock attribution, locked install/uninstall fail-closed abort, user-data preservation (`backend/data` + `backend/vault`), and self-invoked zero-residue uninstall.
- **Single-Command Four-Layer Release Gate (`backend\.venv\Scripts\python.exe scripts\preflight.py`):**
  - Exit code `0` in `253.75s`:
    - Layer 1A: Isolated SQLite migration + `PRAGMA quick_check=ok`, `user_version=2`
    - Layer 1B: Full isolated `pytest` (**401 passed**, 0 PySocks/urllib3 `DependencyWarning`; auto-compiles & cleans temporary `kw_accel.dll` on clean worktrees)
    - Layer 2: Isolated `app.harness.eval_suite` (**33/33 passed**, `pass_rate=1.0`, `>= 28` threshold enforced)
    - Layer 3A–3H: 1044 clean repo files, Android `minSdk=23` XML/signing check, `175+175` SHA-256 parity, 44 ES modules `node --check`, 462 frontend API calls matched vs 293 OpenAPI routes, 0 active `backdrop-filter`, 0 business `!important` (exact 7 `@layer a11y` reduced-motion), 0 color Emoji across 73 files, 518 backend `ERR_*` codes 100% aligned across `zh-CN`/`en` (539 total keys, `i18n_phrases.js` frozen)
    - Layer 4: Isolated ephemeral port (`21948`, never `8765`/`8767`) headless Chromium smoke across Desktop (`1280×800`) and Mobile (`360×780`) covering all 7 primary destinations (`daily`, `chat`, `notes`, `graph`, `learn`, `media`, `studio`) with core interactions, `0` console/page/HTTP errors, `0px` horizontal overflow, and verified server teardown.
- **Independent Dual-Viewport `/verify-knowweave` Acceptance (`--run-id t26-v1`):**
  - Proof artifacts preserved at `.scratch/verify-knowweave/t26-v1/` (40 files: 4 clean transcripts covering `1280x800`, `1440x900`, `360x780`, `390x844` × all 7 primary destinations with reload & `api_check`, 0 console/page/HTTP errors; 8 ARIA snapshots; 24 PNG screenshots visually inspected; `kw_verify.py list` empty after teardown).
- **Human-Only Final Release Handoff (Host Constraints per Policy A5 — No Release Keystore & No Physical Android Device Attached):**
  1. **Release Signing:** Copy `mobile/android/keystore.properties.example` to `mobile/android/keystore.properties` (gitignored), place your release `.jks` keystore at the configured `storeFile` path, and run `mobile\build_apk.bat release` to build and sign `mobile\android\app\build\outputs\apk\release\app-release.apk`.
  2. **Physical Android Device Smoke:** Connect an Android 6.0+ (API 23+) device (`adb devices`), install the signed release APK (`adb install -r ...`), and confirm on-device AndroidKeyStore AES-GCM secret save/load plus HTTPS cloud / scoped local LAN pairing.
- **Root Integrator Main-Tree Gate & Policy A5 Handoff (2026-12-14):** Fast-forward merged onto `main` (`0237bc0`). Verified on `main`: (1) `node mobile/scripts/sync_web.mjs` + `npx cap sync android` + `gradlew.bat testDebugUnitTest assembleDebug --no-daemon` (`BUILD SUCCESSFUL in 16s`, `app-debug.apk` `11,382,750 B`); (2) single-command 4-layer `backend\.venv\Scripts\python.exe scripts\preflight.py` (`[PREFLIGHT OK]` in `249.1s`: `1044` clean repo files, Android `minSdk=23`/0 `b64:`/XML/fail-closed signing, `175+175` SHA-256 identical, `44` ES modules valid, `462` frontend API calls vs `293` OpenAPI routes, `0` active blur, `0` business `!important` [`7` `@layer a11y`], `73` files zero-Emoji, `518` backend `ERR_*` 100% `zh-CN`/`en` aligned, `PRAGMA quick_check=ok`, `eval_suite` `33/33`, `pytest` `401 passed`, Layer 4 `1280×800` [7/7] & `360×780` [7/7] `0` errors & `0px` overflow). Per user governance policy A5 (no host release `.jks` keystore and no physical Android device attached), flipped status to `ready-for-human` for the final two human-only physical steps above.
