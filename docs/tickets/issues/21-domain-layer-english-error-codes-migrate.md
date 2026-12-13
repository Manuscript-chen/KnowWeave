# 21: 核心领域与存储服务层英文错误码批量迁移与关键路径去吞错（Migrate Batch 1）

**What to build:** 将笔记仓库、知识网图谱、今日计划编排、练习判分、资料商城、检索与模型配额等全部后端核心业务领域抛出的中文校验错误与运行提示统一替换为稳定英文错误码与结构化参数，同时清理关键写入与状态更新路径上的静默吞错，确保英文界面用户在触发任何业务边界提示时都能获得准确清晰的英文反馈。

**Blocked by:** 07: 轻纯净零伪向量 RAG 冷启动与 V6 混合记忆及有界习惯卡物理隔离, 10: 今日主线跨专业实时改道、主线锁定图钉与首页闪卡闭环修复, 12: 全学段开源资料商城、任意目标语言无毒化翻译与历史 794 篇长包安全拆卡, 20: 后端结构化英文错误码异常基座与前端模块化双语错误词典（Expand）

**Status:** resolved

- [x] 后端笔记、图谱、学习、练习、商城、检索、记忆与模型服务层中，面向用户抛出的异常信息硬编码中文残留行数为 `0`，全部转为标准英文 `error_code` 且在前端 `zh-CN` / `en` 双语词典中 100% 配有完整译文。
- [x] 核心数据写入与配置变更路径清除无日志裸吞错（`except: pass`），全量后端回归测试 100% 通过。

## Comments

### Implementation & Verification Summary (feat/ticket-21)

- **Structured Exception Hierarchy (`backend/app/errors.py`)**: Added `coerce_error_code`, `AppError.__str__`, `DomainValueError`, `DomainNotFoundError`, `DomainKeyError`, `DomainTypeError`, `DomainRuntimeError`, and `DomainOSError`; upgraded existing domain subclasses (`UnsafeOutboundUrlError`, `AirgappedBlockedError`, `NoteNotFoundError`, `learn.NotFound`, `RemoteFetchError`, `PublicExtractError`, `ProviderError`, `BudgetExceededError`) to inherit `AppError` while preserving stdlib/domain subclass compatibility.
- **Zero-CJK Domain Migration & Pydantic 422 JSON Safety**: Migrated all user-facing `raise` statements across `config.py` (using `PydanticCustomError` so FastAPI 422 `exc.errors()` stays 100% JSON-serializable), `db.py` (logging & `quick_check` error code only; zero DDL/schema changes), `util.py`, `net_guard.py`, `vault/*`, `graph/*`, `learn/*`, `store/*`, `rag/*`, `memory/*`, and `providers/*` to structured English `ERR_*` codes with `params`; eliminated indirect Chinese `params["reason"]` strings in `catalog_store.py` and `learn/exercises.py`.
- **Frontend Bilingual Error Dictionary (`frontend/js/i18n_errors.js`)**: Expanded to 294 symmetric `zh-CN` / `en` keys (0 duplicates, 100% `{placeholder}` parity, 0 CJK in rendered `en`, 0 colorful Emoji, `frontend/js/i18n_phrases.js` untouched), with recursive localization for nested `ERR_*` param codes, Pydantic 422 array formatting, and unmigrated-router plain `ERR_*` string decoding.
- **Silent Swallow Cleanup**: Replaced all `except: pass`, `except Exception: pass`, `except sqlite3.Error: pass`, and `except OSError: pass` blocks (plus critical non-`pass` silent swallows in `_read_dpapi_map`, `_safe_add_link`, and `rename_note`) across owned domain modules with explicit `log.warning` / `log.debug`.

### Verification Commands & Proof Artifacts

- **TDD & AST/Node Gate Suite (`backend/tests/test_domain_error_codes_migrate.py` + `test_error_codes_base.py`)**:
  - `pytest backend/tests/test_domain_error_codes_migrate.py backend/tests/test_error_codes_base.py` -> **18 passed** (Slices 1–10: domain exception hierarchy, per-layer HTTP/Python seams, AST 0-CJK raise gate, 294-key bilingual Node.js ESM rendering parity gate, AST 0-silent-swallow gate, Pydantic 422 & indirect-CJK regression proofs).
- **Full Isolated Backend Suite**:
  - `pytest backend/tests` inside worktree -> **337 passed**, 0 regressions (the only 3 failures are the baseline gitignored `backend/native/kw_accel.dll` native-load tests absent in a fresh worktree; `test_store_mall.py` updated 2 legacy Chinese prose assertions to English `ERR_STORE_*` codes).
- **Syntax, Harness Eval & Hygiene**:
  - `node --check frontend/js/i18n_errors.js` -> OK; `python -m app.harness.eval_suite` -> **18/18 passed (100%)**; Lock Table / Emoji / secret scan -> 0 violations.
- **Independent Dual-Viewport `/verify-knowweave` (`--run-id t21-v1`)**:
  - Proof directory: `.scratch/verify-knowweave/t21-v1/` (`doctor.json`, `domain-error-api-probes.json`, `desktop-en-clean.*`, `desktop-zh-clean.*`, `mobile-en-clean.*`, `mobile-zh-clean.*`, `desktop-en-ssrf-error.*`, `desktop-zh-ssrf-error.*`, `mobile-en-ssrf-error.*`).
  - Clean desktop (`1440x900`) & mobile (`390x844`) drives: 0 `console_errors`, 0 `page_errors`, 0 `http_errors`, reload persistence confirmed.
  - Real SSRF UI toast drives: rendered `"Security policy blocks restricted IP address"` (`en`, 0 CJK, 0 `ERR_`, 0 `{host}`) and `"安全策略禁止访问受限 IP 地址"` (`zh-CN`, 0 `ERR_`, 0 `{host}`).
  - Live HTTP domain error probes (`domain-error-api-probes.json`): **11/11 structured 4xx**, **0 HTTP 500s**, **0 CJK** across all 11 payloads.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-21` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 93.32s (`345 passed` in pytest, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.

