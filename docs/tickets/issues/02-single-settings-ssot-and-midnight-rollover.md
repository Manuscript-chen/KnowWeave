# 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐

**What to build:** 全站所有学习任务、月历账单、周报统计、复习队列与预算双轨闸门统一采用同一套切日时间（`Rollover Hour`）计算逻辑日——出厂默认一过半夜 `00:00` 统一清零重算，同时允许习惯熬夜的学习者自定义 `0–12` 点换天并在全站各板块即时同口径生效；收敛前后端配置参数至单一配置 Schema，打通个人资料与 AI 学习者画像的唯一数据源，并修正目标列表隐藏已暂停目标与跳过入驻引导暗套默认画像的问题。

**Blocked by:** 01: 全仓源码安全纳管、缺失依赖锁定与无端口四层预检脚手架

**Status:** resolved

- [x] 全站可调参数的默认值与合法边界由单一配置 Schema 统一校验导出，越界参数（如非正整数每日学习分钟或超出 `0..12` 的切日时间）稳定返回客户端校验错误。
- [x] 在模拟本地时间 `02:30` 下：默认 `rollover_hour=0` 时，今日计划、今日复习队列、月历单日账单与 AI 日配额统计全部归属新一天；将切日时间设为 `4` 后，上述全部入口同步归属前一天，不存在跨模块差天或 UTC 零点错位。
- [x] 修改个人昵称、学段或每日目标时长后，用户偏好读取接口与注入对话上下文的学习者画像字段 100% 一致；目标管理视图可完整查看并重新启用已暂停目标；全新空库点击跳过入驻引导后保持纯净中立空态且不额外生成空白会话。

## Comments

- Resolved via `/tdd` (`backend/tests/test_settings_and_rollover.py`, 9 passed), `backend\.venv\Scripts\python.exe scripts\preflight.py` (6/6 passed in 44.65s, `223 passed` in pytest), and isolated `/verify-knowweave` (`--run-id w1-blank-02b`: verified `#btnObSkip` leaves `GET /api/chat/sessions == []`, `#btnSprintCfg` + `#pfRolloverHour` persistence, and `对话` ephemeral draft -> session creation on first send; artifacts in `.scratch/verify-knowweave/w1-blank-02b/`).
