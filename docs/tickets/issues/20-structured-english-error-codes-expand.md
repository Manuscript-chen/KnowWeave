# 20: 后端结构化英文错误码异常基座与前端模块化双语错误词典（Expand）

**What to build:** 为全链路中英双语打下前后端解耦的错误与状态通知底座——后端提供统一的结构化英文错误码与参数插值响应通道，前端根据用户当前所选的简体中文或英文界面将错误码即时渲染为地道自然的母语提示（同时冻结历史单文件巨型短语表不再继续膨胀，日语保留现有轻量前端兼容壳），并在过渡期内保持对尚未迁移旧异常的平滑兼容。

**Blocked by:** 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐

**Status:** resolved

- [x] 后端统一异常处理器支持输出稳定的英文 `error_code` 与结构化插值 `params`（同时保留向后兼容字段确保未迁移模块不破测试）；前端请求层与流式通知层在 `zh-CN` 与 `en` 语言下均能将错误码与动态参数准确渲染为对应语言提示。
- [x] 旧巨型短语表文件冻结不再新增膨胀条目，新增错误码与界面词条统一归入模块化双语词典且扫描零重复键，既有全部后端单测保持 100% 全绿。

## Comments

- Resolved via `/tdd` (`backend/tests/test_error_codes_base.py`, 5 passed; `i18n_phrases.js` untouched/frozen) and integrated Wave 2 verification (`backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 36.65s, `232 passed` in pytest; isolated `/verify-knowweave` `--run-id w2-err-20` verified `i18n_errors.js` load & `zh-CN`/`en` shell boot with zero console/page/HTTP errors).
