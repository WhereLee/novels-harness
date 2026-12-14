# web-next/e2e/stream-states.spec.ts
- sha256: ae0901d41ab7933eece0ad019b962de69cd5684628be4788c72a713f106117ec
- category: code
- loc: 536
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
Playwright 端到端用例集，验证会话流在各种传输状态下的读者可见行为：ask 选项、取消/中断提示、过程叙述折叠、进行中草稿与思考、吸底滚动、断流重连去重、刷新后重挂活动轮次、请求失败提示。

## 关键实现
- 「ask card offers options」（L11-L63）：`mockSubmit` 首次调用回传 transcript+ask，第二次回传含用户选择与 assistant 文本；断言选项按钮点击后问题被发送且答案可见。
- 「cancelled turn renders stopped state」（L65-L161）：第 1 次调用给出 `turnStatus:"cancelled"` 的 assistant 条目，第 2 次给出两个内容为空的 tool-call/reasoning 条目，第 3 次只有 latestTurn 终止而无 assistant 条目；断言「这次已停止。」依次出现 1/2/3 条、每轮只留一条、且不出现「（没有返回内容）」占位。
- 「progress narration」（L163-L236）：先发 tool-call 条目并置 active running，600ms 后补 tool/result 与完成条目；断言 `progress-current` 含「检索原文」与查询词，完成后 `progress-summary` 显示「过程 1 步」并可展开。
- 「live turn streams draft text」（L238-L333）：分三步推送仅 reasoning、reasoning+text、最终落库条目；断言 `reasoning-live` 可见、`progress-writing` 出现、草稿被切成两段 `<p>`，最终消息带 `reasoning-note`「思考过程 · 10 字」。
- 「streaming follows the bottom」（L335-L424）：先铺 24 轮历史，再断言距底 <8px；用户上滚后新 delta 不得改变 `scrollTop`（误差 <4px），重新贴底后恢复跟随。
- 「reconnect after dropped stream」（L426-L466）：回包后修改 mock 内部状态再 `closeAll()`，断言重连后答案与用户消息各只出现一次。
- 「active turn snapshot reattaches after reload」（L468-L500）：预先在 snapshot 中放入 running 的 active/latest，刷新页面后草稿仍可见。
- 「error turn shows failure note」（L502-L536）：直接 500 响应，断言「这次没有顺利完成，可以再问一次。」可见、输入框仍在，且除 500 状态外的控制台错误为空。
- 每个用例都以 `trackErrors(page)` 收集 pageerror/console.error，并以 `expect(errors).toEqual([])` 收尾，形成无异常侧断言。

## 依赖与契约
依赖 `./harness` 的 `MuxMock`、`mockSubmit`、`trackErrors`、`userEntry`、`assistantEntry`、`pickSession`；依赖真实后端接口存在至少一本书与一个会话（`request` fixture 直连 `/api/books`）；通过 `page.getByRole("textbox", { name: "输入问题" })`、`data-testid`（progress-current / progress-summary / progress-writing / reasoning-live / reasoning-note）与 `.chat-scroll` 选择器与 UI 契约耦合。

## 风险与边界
用例强依赖本地书库与已存在会话，`pickSession` 失败会直接抛「E2E 需要本地书库」而非跳过；多处 `setTimeout` 等待（600/500/150/400ms）在慢机器上可能不稳定；mock 只覆盖 5 个基础投影键，扩展键（子代理/任务）路径未被这些用例触及；`mockSubmit` 固定返回 202，真实后端语义未校验。
