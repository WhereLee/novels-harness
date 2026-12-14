# web-next/src/harness/runtime.ts
- sha256: 3b13df357a7dd1e656282d1f9da1b3e414f29005ed4187241c9e60e37449c2f1
- category: code
- loc: 109
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
单会话运行时门面：组合投影存储与多路传输，向上提供连接/销毁、消息提交（悲观确认）、回合取消与失败消息清理，并暴露开发期调试钩子。

## 关键实现
- `RuntimeOptions`（L4-L10）：在传输选项（去掉 `sessionId`）之上追加可选 `submitUrl`、`cancelUrl`。
- `newId`（L12-L17）：优先 `crypto.randomUUID()`，否则退化为时间戳 36 进制 + 随机串，作为客户端消息幂等键。
- `errorDetail`（L19-L28）：优先取响应 JSON 的 `detail`，否则 `statusText`，最终兜底「请求失败了。」。
- 构造（L37-L50）：保存 `sessionId`，创建 `ProjectionStore`，默认 `submitUrl = /api/harness/sessions/{id}/messages`、`cancelUrl = .../cancel`（均 `encodeURIComponent`），并以其创建 `MuxTransport`。
- `submit`（L60-L81）：trim 后空串直接返回；生成 `clientMessageId` 并 `store.addPending` 先行上屏；POST JSON `{ text, clientMessageId }`；非 2xx 抛错；成功调用 `store.markAccepted`；异常走 `store.markFailed(id, message)` 并吞掉错误（不向上抛出）。
- `cancelTurn`（L83-L92）：POST 取消；失败时返回错误消息字符串而非抛出，注释说明「停止失败不能冻结实时流」。
- `dismissFailed`（L94-L96）：调用 `store.clearFailed()`。
- 调试（L98-L108）：`debugDropNextItem`、`debugClose`、`debugDelayAccept` 直接转发到 transport。

## 依赖与契约
- 依赖 `./store` 的 `ProjectionStore` 与 `./transport` 的 `MuxTransport`/`TransportOptions`。
- 与后端契约：提交体字段名 `text` 与 `clientMessageId`；取消为无 body 的 POST。
- 与 `runtime.test.ts` 契约：成功提交后 pending 项为 `accepted`，durable 回显到达后 pending 清空；失败项保留至 `dismissFailed`；取消失败返回字符串且不污染 `store.status/lastError`。

## 风险与边界
- `submit` 吞掉异常，调用方无法感知失败，只能通过 store 的 pending 状态间接判断。
- 无请求超时与重试；POST 与 WebSocket 通道之间无序号关联，若 durable 回显早于 POST 响应到达，依赖 store 的按 id 去重而非顺序。
- `newId` 的退化分支在非安全上下文（无 `crypto.randomUUID`）依赖 `Math.random`，幂等性强度下降。
