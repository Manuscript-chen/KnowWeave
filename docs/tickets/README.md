# 知络 KnowWeave v6.0 · 垂直切片与宽重构工单总表

本目录承载知络 v6.0 公开发行版的全套可执行工单（共 **27 张主仓工单 `01`–`27`** + **1 项解耦外部中继子工程 `EXT-01`**），严格对齐 [GLOSSARY.md](../../GLOSSARY.md)、[PRODUCT.md](../../PRODUCT.md)、[DESIGN.md](../../DESIGN.md) 与 [docs/adr/0001–0010](../adr/0001-client-first-remote-envelope-and-external-relay.md)。

## 已锁定的五项工程与治理基准

1. **工单纳管（D1=A）**：单票单文件存放于 `docs/tickets/issues/<NN>-<slug>.md`，随 Git 主仓同步至 GitHub。
2. **移动端派生资产（D2=A）**：`mobile/www/` 与 `mobile/android/app/src/main/assets/public/` 作为纯构建派生目录加入 `.gitignore`，统一由 `node mobile/scripts/sync_web.mjs` 与 `scripts/preflight.py` 生成并校验 SHA-256 一致性。
3. **内容包分仓边界（D3=A）**：主仓 `knowweave-content-packs/` 仅保留 `<=8 MB` 基础离线种子包；全学段（幼儿园至考研竞赛及开放文献参考箱）大规模扩充包拆入独立开放内容仓库，通过目录索引与 SHA-256 校验按需拉取。
4. **一级目的地顺序（D4=A）**：桌面侧栏、手机统一顶栏 `≡` 侧滑主导航抽屉（[ADR-0010](../adr/0010-whole-app-visual-consistency-mobile-drawer-and-interactive-learning-profile.md) 现行默认）以及可选悬浮球 7 枚花瓣统一固定为 **`今日 → 对话 → 笔记 → 知识网 → 练习 → 网课 → 设置`**。
5. **基线入库策略（D5=A）**：首票 `01` 完成后立即将全栈源码安全入库并标记 `v0.4.0-baseline` 推送至 `origin/main`。

## 六条工程轨道与工单索引

> **当前总进度（2026-12-21 核验）**：主仓 `01`–`25` 及 `27` 全部 **`resolved`**；发版收官票 `26` 已全绿通关四层自动化预检门禁、Android Debug 构建与原生单测及 Windows 启动与装卸校验，依治理策略 A5（当前开发机无正式发布 `.jks` 签名密钥库且未连接实体 Android 真机）置为 **`ready-for-human`**，待人工完成最终 Release 签名与真机安装冒烟。后续在 2026-12-20 至 12-21 完成的 v0.4.0 独立打包/更新器及 ADR-0009/0010 升级详见 [HANDOFF.md](../../HANDOFF.md)。

| 编号 | 轨道 | 类型 | 状态 | 工单文件 | Blocked by |
|---|---|---|---|---|---|
| `01` | 轨道 A · 基座与存储 | 预重构/基座 | `resolved` | [01-repo-baseline-deps-and-preflight-gate.md](./issues/01-repo-baseline-deps-and-preflight-gate.md) | None |
| `02` | 轨道 A · 基座与存储 | 预重构/基座 | `resolved` | [02-single-settings-ssot-and-midnight-rollover.md](./issues/02-single-settings-ssot-and-midnight-rollover.md) | `01` |
| `03` | 轨道 A · 基座与存储 | Expand | `resolved` | [03-sqlite-user-version-migrations-expand.md](./issues/03-sqlite-user-version-migrations-expand.md) | `01` |
| `04` | 轨道 A · 基座与存储 | Contract | `resolved` | [04-sqlite-peripheral-ddl-contract-and-lossless-snapshots.md](./issues/04-sqlite-peripheral-ddl-contract-and-lossless-snapshots.md) | `02`, `03` |
| `05` | 轨道 B · 安全配额记忆 | 垂直切片 | `resolved` | [05-dual-privacy-locks-dpapi-and-fail-closed-ssrf.md](./issues/05-dual-privacy-locks-dpapi-and-fail-closed-ssrf.md) | `02`, `04` |
| `06` | 轨道 B · 安全配额记忆 | 垂直切片 | `resolved` | [06-cloud-onboarding-dual-track-budget-and-local-model-lock.md](./issues/06-cloud-onboarding-dual-track-budget-and-local-model-lock.md) | `02`, `05` |
| `07` | 轨道 B · 安全配额记忆 | 垂直切片 | `resolved` | [07-clean-keyword-rag-and-v6-memory-habit-isolation.md](./issues/07-clean-keyword-rag-and-v6-memory-habit-isolation.md) | `05`, `06` |
| `08` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [08-staging-drafts-box-gate-and-deep-logic-notes.md](./issues/08-staging-drafts-box-gate-and-deep-logic-notes.md) | `04`, `05` |
| `09` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [09-dual-track-concept-mastery-and-clean-knowledge-graph.md](./issues/09-dual-track-concept-mastery-and-clean-knowledge-graph.md) | `04`, `08` |
| `10` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [10-dynamic-cross-subject-daily-mainline-and-pin-lock.md](./issues/10-dynamic-cross-subject-daily-mainline-and-pin-lock.md) | `02`, `09` |
| `11` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [11-external-file-watch-dirty-draft-protection-and-obsidian-compat.md](./issues/11-external-file-watch-dirty-draft-protection-and-obsidian-compat.md) | `05` |
| `12` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [12-all-stage-content-store-custom-translation-and-pack-split.md](./issues/12-all-stage-content-store-custom-translation-and-pack-split.md) | `05`, `08` |
| `13` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [13-unified-seven-destinations-and-media-course-companion.md](./issues/13-unified-seven-destinations-and-media-course-companion.md) | `05`, `08` |
| `14` | 轨道 D · 对话与 Harness | 垂直切片 | `resolved` | [14-stepboard-synergy-faithful-logic-dag-and-inline-code-cards.md](./issues/14-stepboard-synergy-faithful-logic-dag-and-inline-code-cards.md) | `06`, `08` |
| `15` | 轨道 D · 对话与 Harness | 垂直切片 | `resolved` | [15-plan-state-tail-anchoring-and-harness-eval-expansion.md](./issues/15-plan-state-tail-anchoring-and-harness-eval-expansion.md) | `14` |
| `16` | 轨道 D · 对话与 Harness | 垂直切片 | `resolved` | [16-per-session-project-mode-diff-approval-and-rollback.md](./issues/16-per-session-project-mode-diff-approval-and-rollback.md) | `15` |
| `17` | 轨道 E · 视觉分层与双语 | Expand | `resolved` | [17-dtcg-tokens-and-unified-css-layer-expand.md](./issues/17-dtcg-tokens-and-unified-css-layer-expand.md) | `01`, `13` |
| `18` | 轨道 E · 视觉分层与双语 | Contract | `resolved` | [18-css-important-and-backdrop-blur-zero-contract.md](./issues/18-css-important-and-backdrop-blur-zero-contract.md) | `17` |
| `19` | 轨道 E · 视觉分层与双语 | 垂直切片 | `resolved` | [19-eight-appearance-interaction-prefs-hsv-picker-and-mobile-static-bg.md](./issues/19-eight-appearance-interaction-prefs-hsv-picker-and-mobile-static-bg.md) | `02`, `18` |
| `20` | 轨道 E · 视觉分层与双语 | Expand | `resolved` | [20-structured-english-error-codes-expand.md](./issues/20-structured-english-error-codes-expand.md) | `02` |
| `21` | 轨道 E · 视觉分层与双语 | Migrate 1 | `resolved` | [21-domain-layer-english-error-codes-migrate.md](./issues/21-domain-layer-english-error-codes-migrate.md) | `07`, `10`, `12`, `20` |
| `22` | 轨道 E · 视觉分层与双语 | Contract | `resolved` | [22-router-sse-error-codes-contract-and-full-en-parity.md](./issues/22-router-sse-error-codes-contract-and-full-en-parity.md) | `16`, `19`, `21` |
| `23` | 轨道 F · 加密互联与发版 | 垂直切片 | `resolved` | [23-mdns-qr-pairing-and-aead-encrypted-remote-envelope.md](./issues/23-mdns-qr-pairing-and-aead-encrypted-remote-envelope.md) | `05` |
| `24` | 轨道 F · 加密互联与发版 | 垂直切片 | `resolved` | [24-append-only-sync-conflict-backups-and-paired-remote-terminal.md](./issues/24-append-only-sync-conflict-backups-and-paired-remote-terminal.md) | `09`, `14`, `23` |
| `25` | 轨道 F · 加密互联与发版 | 垂直切片 | `resolved` | [25-two-crash-safe-recovery-and-sanitized-crash-bundle.md](./issues/25-two-crash-safe-recovery-and-sanitized-crash-bundle.md) | `05`, `19` |
| `26` | 轨道 F · 加密互联与发版 | 垂直切片 | `ready-for-human` | [26-android-minsdk23-windows-installer-and-four-layer-release-gate.md](./issues/26-android-minsdk23-windows-installer-and-four-layer-release-gate.md) | `11`, `18`, `22`, `24`, `25` |
| `27` | 轨道 C · 学习商城网课 | 垂直切片 | `resolved` | [27-three-tier-knowledge-graph-and-obsidian-workbench.md](./issues/27-three-tier-knowledge-graph-and-obsidian-workbench.md) | `09` |

## 独立外部子工程（不阻塞客户端发版）

- **`EXT-01` · 官方公网中继（Official Public Relay）**：详见 [docs/官方公网中继外部子工程立项书_20261213.md](../官方公网中继外部子工程立项书_20261213.md)，在独立外部后端仓库实现零知识密文 WebSocket 转发服务，对接 `23` 号工单冻结的 `relay_protocol_v1` 信封协议。
