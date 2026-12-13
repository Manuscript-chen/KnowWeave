# 23: 同 Wi-Fi mDNS 自动发现、扫码安全配对与应用层 AEAD 端到端加密信封

**What to build:** 让手机连电脑既省心又安全——电脑端开箱默认处于可安全配对状态（不用去角落里找隐藏开关，彻底淘汰插数据线 `adb reverse` 的老办法）；手机在同一无线网络下自动发现电脑（界面只显示友好设备名称，绝不裸露局域网数字 IP），扫一下二维码即完成安全配对，并在客户端之间建立应用层端到端 AEAD 加密打包通道（先在同 Wi-Fi、自家私有 WebDAV 网盘与自建隧道上完整跑通，同时固化标准密文信封头供独立外部子工程「官方公网中继」后续无缝接入）；一并封堵未授权注册导出数据、空 Host 绕过、PIN 暴力试探与已撤销手机自动复活的安全漏洞。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF

**Status:** resolved

- [x] 同步与鉴权防线全面闭合：① 非本机且未持有效配对鉴权调用账号注册接口返回 `403`，严禁倾倒数据库快照；② 空客户端地址绝不被当作本机回环放行；③ 连续输错配对码触发退避限流锁定；④ 在电脑端被撤销授权的设备令牌在任何 PIN 策略下重新发起同步均被拒绝（`401/403`），绝不自动复活重签新令牌。
- [x] 扫码配对完成密钥协商后，双端同步与远控报文全部经应用层 `AES-256-GCM` AEAD 加密信封（带单调递增序号防重放校验）封装；篡改任意密文字节或重放历史序号的数据包 100% 被验签层拒绝，且所有界面、日志与安装包中零明文内网 IP 暴露。

## Comments

- **Track F Implementation & TDD Seams (`feat/ticket-23`)**:
  - New modules: `backend/app/sync_crypto.py` (X25519 + HKDF-SHA256 pairing key exchange, `relay_protocol_v1` `AES-256-GCM` AEAD envelope with canonical header AAD, atomic locked monotonic `seq` anti-replay & TTL verification, exponential-backoff PIN rate limiter, strict loopback helper, and Python `LanIpRedactingFilter`) and `backend/app/mdns_discovery.py` (`_knowweave._tcp.local.` advertiser & discovery manager with test-safe `standby` mode and zero-IP peer sanitization).
  - Updated: `backend/app/api/sync.py`, `backend/app/main.py`, `frontend/js/sync_manager.js` (RFC 7748 X25519 + WebCrypto HKDF-SHA256 / PBKDF2-HMAC-SHA256 + `AES-256-GCM` `relay_protocol_v1` client for LAN sync, remote actions, and mobile WebDAV), `frontend/js/studio_sync_panel.js` (out-of-the-box pairing-ready QR card, friendly device name, mDNS & AEAD badges, zero raw LAN IP in text or `data-*` attributes, Cloud DB AEAD toggle), and `.agents/skills/verify-knowweave/features/settings-and-media.md`.
- **Automated Verification Evidence**:
  - Ticket 23 vertical-slice + review-hardening suite (incl. Node.js ↔ Python X25519/HKDF/AES-256-GCM interop and concurrent TOCTOU replay race):
    `PYTHONPATH=<WT_DIR>\backend KW_TESTING=1 NO_PROXY=127.0.0.1,localhost backend\.venv\Scripts\python.exe -m pytest backend\tests\test_sync_pairing_and_aead.py -q` → **10/10 passed**.
  - Related regression suites (`test_sync_pairing_and_aead.py`, `test_core.py`, `test_ddl_contract_and_roundtrip.py`, `test_audit_report_fixes.py`, `test_ssrf_fail_closed.py`, `test_new_features.py`, excluding worktree-unbuilt `kw_accel.dll` / external remote pack catalog cases): **66/66 passed**.
  - `node --check` on `sync_manager.js`, `studio_sync_panel.js`, `qr_scanner.js`, `qr_svg.js`: **PASS**.
  - Zero colorful system Emoji scan (`frontend/` + `backend/app/harness/`): **PASS**.
  - Deterministic Harness `eval_suite` (`python -m app.harness.eval_suite`): **18/18 passed (1.0, 379ms)**.
- **Independent Dual-Viewport `/verify-knowweave` Acceptance (`run-id: t23-v1`)**:
  - Proof directory: `.scratch/verify-knowweave/t23-v1/`
  - Desktop (`1440x900`): `desktop-sync-pairing.transcript.json` (**47/47 PASS**, 0 console/page/HTTP errors, 0 overflow, 0 private IPv4 in DOM text or `data-*` attributes), `desktop-sync-lan.png`, `desktop-sync-lan.aria.txt`, `desktop-sync-cloud.png`, `desktop-sync-cloud.aria.txt`.
  - Mobile (`390x844`): `mobile-sync-pairing.transcript.json` (**20/20 PASS**, 0 console/page/HTTP errors, 0 overflow, 0 private IPv4 in DOM text or `data-*` attributes), `mobile-sync-lan.png`, `mobile-sync-lan.aria.txt`.
  - Live HTTP API cryptographic & security proof: `live-api-proof.json` (`ok: true` — discovery zero-IP, X25519 key exchange, `relay_protocol_v1` AEAD roundtrip, concurrent duplicate-`seq` race `[200, 403]`, ciphertext/MAC/AAD tamper & replay `403`, bad pubkey pre-validation `400`, revoked token rejection under `pin_required=false` `401/403`, PIN backoff lockout `429` + `Retry-After: 30`). Cleanup verified (`instances: []`).
- **Two-Axis Code Review (Standards + Spec)**:
  - All genuine defects fixed and re-verified: atomic locked replay-seq commit before `await` (TOCTOU fix), strict cloud AEAD downgrade & rollback rejection, pre-validation of `client_public_key` before device token issuance, keyring warning log + `LanIpRedactingFilter`, mobile WebDAV AEAD envelope support, fail-closed client AEAD exchange with pre-send `txSeq` persistence and scoped peer session lookup, `X-Device-Token` on remote account registration, zero raw URL in `data-*` attributes, and helper deduplication.
- **Root Merge Integrator Gate**: Merged `feat/ticket-23` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 42.43s (`257 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.

