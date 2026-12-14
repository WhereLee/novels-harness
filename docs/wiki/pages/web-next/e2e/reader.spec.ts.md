# web-next/e2e/reader.spec.ts
- sha256: 1ed906f3d5f058cefbde68b73dba1580ceceeed0ecf1f75f2b204c74ccc55bcd
- category: code
- loc: 263
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
阅读器主链路的 Playwright 端到端用例集：书房列表与进入会话、上传弹窗预填、会话删除 API、删除当前会话、引用抽屉打开与焦点、多宽度响应式、长答案滚动、减弱动效、1440 布局可读性。

## 关键实现
- `library lists books and opens the reader`（L12-L30）：先断言首页 h1 含「继续读，继续聊」，再进入会话页断言输入框与「回书房」按钮可见，并 hover 会话行验证删除按钮出现，末尾 `expect(errors).toEqual([])`。
- `upload dialog prefills the title`（L32-L50）：用 `setInputFiles` 注入内存 txt，断言弹窗含「放进来的是哪本书？」且书名输入值被去扩展名预填为「我的小说」，点取消后弹窗隐藏。
- `session delete API removes a disposable session`（L52-L63）：通过 `createSession` 建后即时删，再请求 `/api/sessions/{id}/journal` 断言 404，证明删除生效。
- `deleting the active session asks in-app`（L65-L97）：监听所有 404 响应收集到 `failed`，点删除先取消（URL 仍含会话 id），再确认真删后 URL 不再含 id 且页面仍可用，最终 `failed` 与 `errors` 均为空。
- `citation drawer opens the original text`（L99-L120）：点「引用 N 处」打开 `.dialog-content.citation`，断言含「原文」与页脚说明，Escape 关闭。
- `citation drawer traps focus and restores it`（L122-L149）：Tab 后判断 `activeElement` 仍在抽屉内，关闭后断言触发按钮重新获得焦点。
- `responsive widths keep the reader usable`（L151-L177）：390/768/1440 三档下 `.chat-inner` 宽度 ≤780，`scrollWidth - innerWidth ≤ 1`，390 时「会话列表」按钮可见。
- `long answer scrolls`（L179-L217）：轮询 `.chat-scroll` 的 `scrollHeight - clientHeight > 0`，再校验滚到底后输入框仍可见。
- `reduced motion collapses animations`（L219-L240）：`emulateMedia({ reducedMotion: "reduce" })` 后断言 `animationDuration/transitionDuration` 为 `0.001s`、迭代为 1。
- `1440 layout keeps a readable measure`（L242-L263）：断言行宽落在 560-780 之间，且输入框可聚焦。

## 依赖与契约
- 依赖同目录 `./harness` 提供的 `pickSession`、`pickSessionWithCitations`、`pickLongSession`、`createSession`、`deleteSession`、`listBooks`、`trackErrors`。
- 依赖稳定的可访问名契约：`textbox[name=输入问题]`、`button[引用 N 处]`、`button[删除会话]`、`button[会话列表]`、`button[回书房]`。
- 依赖选择器契约 `.session-row-wrap`、`.session-row.is-active`、`.chat-inner`、`.chat-scroll`、`.dialog-content.citation`。
- 依赖后端接口：`/api/sessions/{id}/journal`、会话创建/删除、书库列表。

## 风险与边界
- 用例依赖本地书库「至少一本书」（L56 断言），数据被清空即失败；`pickSessionWithCitations` 依赖历史数据含引用，属数据前置而非代码保证。
- 多处用固定超时（15s 等待引用；总体 45s 用例超时），在慢环境下可能不稳定。
- 直接断言 CSS 具体数值（780/560/0.001s），样式重构即令测试失败，属感知性耦合。
