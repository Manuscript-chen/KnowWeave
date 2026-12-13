# 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF

**What to build:** 为学习者提供两把彼此独立的隐私与网络开关——锁入私密目录（`Private Vault`）的笔记绝不流入云端大模型、公用检索索引与跨端同步通道（即便在正常联网学习普通笔记时也严格保密），而开启纯断网模式（`Airgapped Offline Mode`）则一键切断全软件一切对外网络连接；桌面端模型密钥采用操作系统硬件级凭据加密存储（淘汰明文密钥文件持久化）；一切外部网页、资料商城与模型发现请求默认禁止探测家庭路由器或内网地址，仅在用户主动勾选确认允许连接局域网服务时才向自家私有网盘或局域网模型放行。

**Blocked by:** 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐, 04: 移除业务模块运行时动态建表并修复全表备份与配置导入无损往返（Contract）

**Status:** resolved

- [x] 开启私密目录保护且关闭纯断网模式时：普通笔记正常支持云端对话与同步，而私密目录笔记在全文检索、向量检索、AI 上下文装配、云端外发、同步出站以及同步入站覆盖六条路径中均被 100% 阻断；开启纯断网模式时，所有外网抓取与云端模型调用立即本地拦截且离线学习浏览零报错。
- [x] 桌面端录入或更新云端 API 密钥后，本地数据目录中不生成任何明文 `secrets.json` 文件。
- [x] 默认未开启局域网服务放行开关时，向模型自动发现、远程资料包拉取、网页抓取与外部同步接口传入回环地址、RFC1918/CGNAT 私网地址、云元数据地址、DNS 解析失败主机或经 `302` 重定向跳往内网地址的公网链接，全部按 Fail-Closed 策略拒绝且零内网套接字连接发生；用户显式开启局域网放行开关后，受控私有网盘（WebDAV）与局域网模型服务正常连通。

## Comments

- Resolved via `/tdd` (`backend/tests/test_privacy_dual_locks.py`, `backend/tests/test_dpapi_and_model_ssrf.py`, `backend/tests/test_ssrf_fail_closed.py`, 15 passed; code-review refactor unified `backend/app/util.py:validate_safe_external_url`, `backend/app/harness/hooks.py:_webhook`, and `backend/app/harness/tools.py` HTTP custom tool onto Fail-Closed `net_guard`).
- Live isolated `/verify-knowweave` (`--run-id t05-verify-04`, complementing `--run-id w3-priv-05`): verified desktop `1440x900` (`t05-desktop-privacy.transcript.json`, 51/51 steps ok, zero console/page/HTTP errors) and mobile `390x844` via `#spiroCoreHit` radial dial (`t05-mobile-privacy.transcript.json`, 31/31 steps ok, zero console/page/HTTP errors) including reload persistence of independent `private_vault_enabled` & `airgapped_offline` locks, offline note browsing, and `allow_lan_ollama` / `allow_lan_webdav` toggles; live API/Vault/Disk proof (`api-disk-proof.json`) confirmed `_private/实测机密.md` excluded from list/search/sync manifest, zero plaintext `secrets.json` created after cloud API key save, Fail-Closed SSRF rejection across loopback/RFC1918/CGNAT/metadata/DNS-fail, and controlled LAN WebDAV opt-in (`200`) while keeping `169.254.169.254` blocked (`400`). Cleanup verified zero residual processes (`kw_verify.py list` -> `[]`). Artifacts preserved in `.scratch/verify-knowweave/t05-verify-04/`.
- Full preflight gate (`backend\.venv\Scripts\python.exe scripts\preflight.py`) passed 6/6 gates in 43.53s (`247 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed).
