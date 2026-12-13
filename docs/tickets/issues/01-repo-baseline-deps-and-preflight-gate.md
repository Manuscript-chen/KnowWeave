# 01: 全仓源码安全纳管、缺失依赖锁定与无端口四层预检脚手架

**What to build:** 将全栈业务源码、测试集、移动端原生壳源码与轻量离线种子包安全纳入 Git 基线管理（把移动端 Web 打包拷贝目录设为纯构建派生项，脱敏种子清单中的构建机本地路径），补齐后端运行、加密互联与浏览器自动化缺失依赖，并提供一条不触碰正式运行端口的单命令预检入口完成全套静态与回归检查，打好 `v0.4.0-baseline` 基线标签。

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] 提交后工作区 `git status --porcelain` 为空；已追踪文件集中不含任何 SQLite 数据库、环境变量密钥文件、编译二进制（`.exe`/`.dll`/`.apk`）或移动端派生 Web 拷贝目录，且全仓文本扫描零 API 密钥特征与构建机遗留绝对路径。
- [x] 后端依赖清单完整声明运行时与加密发现所需依赖（含文件热监听、HTML/XML 解析、SOCKS 代理、AEAD 密码学原语、mDNS 局域网发现、字体子集工具及自动化浏览器驱动），虚拟环境安装后全量后端回归测试 100% 通过且无 `PySocks` 缺失告警。
- [x] 单命令预检入口在零占用 `8765`/`8767` 端口的前提下串联跑通：全量后端回归测试、Agent Harness 离线评测集、全部前端与构建脚本 ES Module 语法校验、前端源码与移动端派生 Web 目录同步后 SHA-256 零差异校验、以及界面与提示词零彩色系统 Emoji 校验。

## Comments

- **2026-12-13 验收记录**：`backend\.venv\Scripts\python.exe scripts\preflight.py` 6/6 全绿通过（审计 986 个入库文件零密钥与零构建机残留路径；`mobile/www/` 设为构建派生并同步 172 文件 SHA-256 100% 一致；`node --check` 42 模块全绿；零彩色系统 Emoji；`eval_suite` 18/18 通过；隔离 `pytest` `210 passed` 且 `urllib3 PySocks DependencyWarning` 归零），已打 `v0.4.0-baseline` 标签推送远端。
