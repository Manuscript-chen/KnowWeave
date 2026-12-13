# 04: 移除业务模块运行时动态建表并修复全表备份与配置导入无损往返（Contract）

**What to build:** 清理散落在各路由与业务模块中的运行时动态建表分支，确保数据库结构唯一由集中版本迁移器托管；修复配置导入时的角色/模板列映射错误、全库快照导出对网课数量与讲义幻灯片时间轴的截断丢失、以及导入知识库时覆盖云端隐私标志的缺陷，保证备份还原与“恢复默认状态（保留 API 密钥）”100% 真实无损。

**Blocked by:** 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐, 03: SQLite PRAGMA user_version 集中迁移框架与全量业务表幂等注册（Expand）

**Status:** resolved

- [x] 除集中数据库迁移模块、隔离的临时 SQL 编程沙箱及外部远端云存储适配层外，业务服务与路由模块中零运行时 `CREATE TABLE` 调用。
- [x] 导出并重新导入含自定义导师角色（含完整角色设置 JSON）与自定义模板（含模板类型 `kind`）的配置包，接口成功落库且字段与导出前完全一致。
- [x] 在写入超过 40 节网课（含非空时间轴与讲义片段）及 `allow_cloud=false` 本地保密知识库后执行全库快照导出 → 清空 → 导入还原：全部网课记录与时间轴片段 100% 无截断恢复，且知识库 `allow_cloud` 保持 `false`；执行保留密钥的恢复默认状态操作后，全部用户学习表与目录清零而模型凭据完好保留。

## Comments

- Resolved via `/tdd` (`backend/tests/test_ddl_contract_and_roundtrip.py`, 4 passed) and integrated Wave 2 verification (`backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 36.65s, `232 passed` in pytest; isolated `/verify-knowweave` `--run-id w2-err-20` verified `export-config`, `export-db`, `health`, and clean SQLite state).
