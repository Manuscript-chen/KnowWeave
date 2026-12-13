# 03: SQLite PRAGMA user_version 集中迁移框架与全量业务表幂等注册（Expand）

**What to build:** 为本地主数据库建立基于 `PRAGMA user_version` 的单事务幂等版本升级机制，在数据库初始化阶段集中创建并演进全部业务表与索引（保持编程题临时内存 SQL 练习沙箱表物理独立），让 `user_version = 0` 的存量老用户库在升级时零丢数据平滑演进并通过数据库完整性自检，同时在过渡期保持对外围旧建表调用的兼容。

**Blocked by:** 01: 全仓源码安全纳管、缺失依赖锁定与无端口四层预检脚手架

**Status:** resolved

- [x] 全新空库启动后 `PRAGMA user_version >= 2`，主数据库一次性建齐全部正式业务表（覆盖网课伴学、学习草稿箱、画像快照、概念行为事件、资料商城题目译文缓存与跨端同步表），且主库中不混入临时编程练习沙箱示例表（`students`/`courses`/`scores`）。
- [x] 针对写入真实业务记录的 `user_version = 0` 旧版数据库连续执行两次启动初始化：首次在原子事务内推进版本号，二次幂等无副作用跳过，`PRAGMA quick_check` 返回 `ok` 且存量记录 100% 保留。

## Comments

- Resolved via `/tdd` (`backend/tests/test_db_migrations.py`, 4 passed) and integrated Wave 1 verification (`backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 41.04s, `222 passed` in pytest; isolated `/verify-knowweave` `--run-id w1-blank-02` verified clean DB boot with all 11 routers loaded).
