# 11: 外部改盘热监听、窗口未保存脏草稿优先保护与 Obsidian 编码及公式兼容加固

**What to build:** 坚守“学习者在窗口里写的字比天大”——在笔记窗口写了一半还没点保存时，无论切去其他板块再切回来，还是同时用电脑上的外部笔记软件直接改了硬盘上的同一篇文件，系统无条件优先保住窗口里写到一半的草稿（切页自动暂存不丢字，撞上外部改盘时弹出改前改后对比提醒让本人挑选合并，绝不静默覆盖丢失心血）；同时无损识别外部非 UTF-8 编码笔记、让点击未建双链跟随当前笔记目录与界面语言，并补齐多货币符号 `$100-$200`、Shell 变量 `$HOME` 与化学式渲染边界。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF

**Status:** ready-for-agent

- [ ] 磁盘热监听采用经 Windows NTFS 原型验证的自写回声抑制与去重状态机（源自隔离原型实测结论：Windows 原子替换单次保存会连续派发 2 条文件系统事件）：
  ```python
  # Prototype-verified invariant (Windows NTFS watchfiles):
  # 1. Record app self-writes as self_writes[rel_path] = (content_sha256, monotonic_now + 2.0)
  #    and keep matching throughout the TTL window (never pop on first event).
  # 2. Deduplicate outbound external_note_changed notifications by (rel_path, disk_sha256).
  ```
  应用内点击保存笔记触发 `0` 次外部冲突弹窗；当窗口存在未保存修改（切换一级目的地再返回一字不丢）且外部编辑器修改硬盘同名文件时，`<=1s` 内仅弹出 `1` 次保留窗口草稿的对比选择弹窗。
- [ ] 读取外部 GBK 或 UTF-16 编码 Markdown 文件不发生乱码替换写坏；点击未创建双链默认落在当前笔记所在目录并按当前界面语言排序；同一段落出现 `$100-$200` 或 `$HOME` 不误触发公式解析，化学式 `\ce{...}` 与裸 `\begin{aligned}` 正常渲染。
