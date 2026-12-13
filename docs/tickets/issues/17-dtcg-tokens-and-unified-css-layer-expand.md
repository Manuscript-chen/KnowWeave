# 17: 单一设计令牌源与三样式表同步包裹原生 CSS @layer 级联基座（Expand）

**What to build:** 在保持现有零构建原生前端轻巧结构的条件下，用现代浏览器原生 CSS `@layer` 把全部样式表的覆盖优先级彻底理顺，建立单一设计令牌源补齐纸墨（`classic`）、素白（`pure`）、书卷（`atelier`）三套皮肤令牌与规范的抽屉/弹窗纵深层级，并将脚本中零散的内联 `style.display` 显隐写入收敛为标准工具类切换，确保在不改变现有视觉外观的前提下消除样式优先级混战。

**Blocked by:** 01: 全仓源码安全纳管、缺失依赖锁定与无端口四层预检脚手架, 13: 双端统一七项一级目的地与合规双模网课伴学工作台

**Status:** ready-for-agent

- [ ] 遵循真机无头浏览器原型验证的级联定律（源自隔离原型实测结论：未分层样式无视选择器权重永远压制任何 `@layer` 样式），一次性同步完成三张核心样式表入层：
  ```css
  /* Prototype-verified cascade order: all 3 stylesheets must enter layers simultaneously */
  @layer vendor, tokens, reset, base, layout, components, views, spiro, skins, utilities, a11y;
  ```
  主样式表、功能球样式表与皮肤样式表中不存在游离在 `@layer` 之外的普通业务覆盖规则。
- [ ] `classic`、`pure`、`atelier` 三套皮肤在亮色与暗色主题下经无头浏览器计算样式校验：背景与正文对比度全部满足 `>= WCAG AA 4.5:1`，移动抽屉层级严格低于模态弹窗层级（`--z-drawer < --z-modal`），且 `.hidden` / `[hidden]` 显隐状态不再被脚本内联 `.style.display` 击穿。
