# web-next/e2e/mobile.spec.ts
- sha256: 81349bb7ff519dd31e21eefbc6835bef6b66947144b26a883ce3e20457a5be20
- category: code
- loc: 27
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
移动端专用用例：在 iPhone 13 项目下验证会话抽屉能打开、按 Escape 关闭、且页面不产生横向溢出。

## 关键实现
- `trackErrors(page)`（L8）：收集 pageerror 与 console error，末尾断言为空。
- 进入会话（L10-L13）：`pickSession(request)` 取会话 URL 后 `page.goto`，断言 `textbox[name=输入问题]` 可见。
- 打开抽屉（L14-L17）：点击 `button[name=会话列表]`，断言抽屉内 `button[name=新对话]` 首个可见。
- 关闭与溢出（L18-L24）：Escape 后断言 `[role=dialog]` 隐藏，再用 `documentElement.scrollWidth - window.innerWidth` 断言 ≤1。
- 收尾断言（L26）：`expect(errors).toEqual([])`。

## 依赖与契约
- 依赖 `./harness` 的 `pickSession` 与 `trackErrors`。
- 依赖 `playwright.config.ts` 的 `mobile` 项目通过 `testMatch: /mobile\.spec\.ts/` 选中本文件，否则会被 desktop 项目排除（`testIgnore`）。
- 依赖抽屉由 `[role=dialog]` 承载（Radix Dialog 的角色契约），以及可访问名「会话列表」「新对话」。

## 风险与边界
- 键盘 Escape 关闭在真机触屏场景不可达，此处仅验证模拟视口下的行为。
- 溢出容差为 1px，亚像素取整可能导致临界失败；仅在单一宽度（iPhone 13 视口）验证。
- 抽屉打开后未断言列表内容或滚动行为，覆盖范围限于开合与整体无横向滚动。
