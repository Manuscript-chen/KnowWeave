# 12: 全学段开源资料商城、任意目标语言无毒化翻译与历史 794 篇长包安全拆卡

**What to build:** 在练习板块顶部常驻入口与各处可唤出的紧凑小窗中完善资料商城（`Content Store`）：目录覆盖幼儿园、小学、初中、高中、大学、考研一直到竞赛全阶段的经典开源教材、学科知识点、真题与基础文献参考箱（主仓保留 `<=8 MB` 轻量离线种子包，大规模扩充包通过开放内容仓索引与哈希校验按需获取），并支持从免登录公共教育网页与公开试卷 PDF 合法抽题送入草稿箱核对（支持插件扩展合规公开源，绝不夹带绕过登录、破解验证码或盗爬商业付费站代码）；碰到外国真题或外文资料，既可默认跟随当前界面语言翻译，也可随手指定翻成任意目标语言（仅缓存真实成功译文免反复花钱，彻底杜绝缓存出错假译文）；软件升级时自动把老版本糊成巨长合集的 794 篇旧资料包安全拆成带独立许可证署名的按小节卡片，同时保护结构化单课讲义不被误拆。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF, 08: 全 AI 产物草稿箱统一审核闸门与深度逻辑默认笔记风格

**Status:** ready-for-agent

- [ ] 资料商城完整检索与筛选覆盖幼儿园至考研竞赛 7 大学段与基础文献参考箱，直达链接与 6 标签紧凑小窗在桌面和窄屏手机下均无错行或关闭按钮遮挡；公共免登录网页与公开 PDF 抽题结果 100% 存入草稿箱待用户确认，全仓零绕过登录/验证码/付费墙抓取逻辑。
- [ ] 支持跟随偏好语言及任意自定义目标语言翻译题目与资料：在线模型真实译文二次请求实现 100% 缓存命中（`0` 额外调用），离线或异常回退态绝不持久化写入译文缓存表（并自动清理历史 `mock_fallback=1` 毒化记录）；未缓存批量翻译超过 5 题时先弹出预估额度确认并接入预算双轨闸门。
- [ ] 版本化拆包升级遵循原型验证的围栏与单课保护规则（源自隔离原型实测结论）：
  ```text
  Prototype-verified split rule:
  - Track code-fence state (``` / ~~~) so `#` or `##` inside code blocks never triggers a split.
  - Only split legacy monolithic compilation packs (pack_version < 2 / local-kb-downloaded-cs-core 794-doc structure),
    preserving SPDX attribution and existing concept/review links; leave structured single-lesson notes intact.
  ```
