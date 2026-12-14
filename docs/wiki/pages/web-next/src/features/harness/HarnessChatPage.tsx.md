# web-next/src/features/harness/HarnessChatPage.tsx
- sha256: af779f8d4f1978acad6c42a8b067f36aa811e0aa3d0f1c213743c3100778d2ba
- category: code
- loc: 243
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
基于投影（projection）协议的会话运行台页面：把 store 状态投影成消息列表、草稿、待确认提问、子代理与作业面板，并提供发送、停止、失败消息移除与开发期调试注入。

## 关键实现
- 状态标签（L18-L26）：`STATUS_LABEL` 把 `connecting/awaiting_accept/live/repairing/reconnecting/ended/error` 映射为中文，直接以 `status` 索引。
- 调试接口（L28-L33）：`DebugApi` 暴露 `dropNext/close/delayAccept/state`。
- 取数（L37-L50）：`useSessionRuntime(sessionId)` 取得 `runtime/state/submit/cancelTurn`；用 `useMemo` 分别投影 `conversation`、`renderWindow`、`subagentChildren`、`jobCatalogEntries`；直接调用 `assistantDraft/pendingAsk/sessionSummary/activeTurn`；`canSubmit` 仅 `live` 或 `repairing`；`canSend` 还需非运行中且草稿非空；`hasFailed` 取 `pending` 中 `state === "failed"`。
- 调试挂载（L52-L65）：仅在 `import.meta.env.DEV` 下把 api 挂到 `window.__harnessDebug`，卸载时比对同一引用再删除。
- 发送（L67-L72）：`draft.trim()` 后清空并 `void submit(text)`。
- 根节点数据属性（L74-L84）：`data-status/generation/seq/repairs/message-count/pending-count/subagent-count`，供测试与排障读取。
- 顶栏（L85-L100）：标题取 `summary.title` 或「会话 <id>」，右侧连接状态 chip 与 `gen / seq / repairs` 元信息。
- 消息列表（L104-L130）：`windowed.hidden > 0` 时提示「更早的 N 条消息已折叠」；每条渲染 `data-seq/data-message-id/data-role`，待发消息带「发送失败」或「发送中」标记，空正文显示「（空消息）」。
- 草稿与提问（L132-L165）：`assistantDraft` 存在时渲染 `harness-draft` 并用「正在生成…」或状态字符串；`pendingAsk` 且无草稿时显示问题与选项按钮，按钮受 `canSubmit && !running` 约束，点击即提交该选项文本。
- 横幅（L168-L187）：`lastError` 优先，否则「会话已结束（endReason）」；失败消息另有横幅带「移除失败消息」按钮调 `runtime.dismissFailed()`。
- 输入区（L189-L221）：`textarea` Enter 发送、Shift+Enter 换行（此处未判 `isComposing`）；运行中显示「停止」按钮调 `cancelTurn`，否则「发送」按钮受 `canSend` 禁用。
- 页脚与侧栏（L223-L239）：页脚显示 session id、事件游标与消息数（`summary.message_count ?? messages.length`）；右侧挂 `SubagentPanel` 与 `JobsPanel`，均接收 `sessionId`、`cursor` 与投影数据。

## 依赖与契约
- 依赖 `harness/useSessionRuntime`、`harness/views` 的七个投影函数、`harness/store` 的 `ConnectionStatus`，以及同目录 `JobsPanel`/`SubagentPanel`。
- 协议契约：`assistant/message`、`tool/result` 等条目经 `views.conversation` 投影；`activeTurn`、`pendingAsk`、`sessionList`、`subagentCatalog`、`jobCatalog` 分属不同 projection key。
- 与 `runtime.ts` 契约：`submit` 先本地入队再 POST，`cancelTurn` 返回错误字符串，`dismissFailed` 清空失败项。

## 风险与边界
- `window.__harnessDebug` 仅在 DEV 注入，生产环境同名属性不存在；e2e 若依赖该接口需以 dev server 运行。
- 输入框 Enter 分支未排除输入法组合态，与 `Composer.tsx` L49-L58 的处理不一致，中文输入时可能误发送。
- 消息渲染为纯文本 `harness-text`，长消息与富文本不支持；`renderWindow` 只保留最近 200 条，早期内容仅在折叠提示中体现条数。
