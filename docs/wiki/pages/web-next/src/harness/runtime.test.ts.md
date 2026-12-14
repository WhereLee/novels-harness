# web-next/src/harness/runtime.test.ts
- sha256: f1b148d6b8c98ba83adf8c428f8eccb91921d0540d91ae0b81d957b6e640fbd2
- category: code
- loc: 88
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`SessionRuntime` 的三条行为契约测试：提交后立即回显并在持久消息到达时退役、失败提交保留至显式移除、取消失败只返回错误而不冻结实时流。

## 关键实现
- 清理（L5-L7）：`afterEach` 调 `vi.unstubAllGlobals()`，撤销每个用例的 `fetch` 打桩。
- 「immediate echo」用例（L10-L52）：打桩 `fetch` 返回 `ok: true` 与 `{ accepted: true }`；用 `makeSnapshot` 建 `seq 4` 含「hello / hi」两条消息的基线并 `acceptBaseline`；`await runtime.submit("draft")` 后断言 pending 只有 1 条且 `state === "accepted"`、`fetch` 恰调用 1 次；随后应用 `seq 5` 的 `transcript.v2` 补丁（追加带同一 `clientMessageId` 的 user 条目），断言 pending 清空。
- 「failed submission」用例（L54-L73）：打桩返回 409 且 `detail: "turn already running"`；提交后 pending 项为 `failed` 且 `error` 为服务端 detail；调用 `dismissFailed()` 后 pending 为空。
- 「cancel failure」用例（L75-L87）：打桩 `ok: false` 且 `detail: "stop failed"`；`cancelTurn()` 返回 `"stop failed"`，并断言 `store.status` 仍为 `"connecting"`、`lastError` 为 `null`。

## 依赖与契约
- 依赖 `./runtime` 的 `SessionRuntime`、`./testing` 的 `assistantEntry/makeItem/makeSnapshot/userEntry`。
- 构造时传入 `{ url: "ws://test/api/remote.mux" }`，仅用于满足传输选项，未真正连接。
- 契约核心：`clientMessageId` 是 pending 与 durable 消息的关联键，且失败项不会自动清理。

## 风险与边界
- 断言依赖快照与补丁的完整形状（`sessionList.v1`、`transcript.v2` 等），协议演进会直接破坏用例。
- 未覆盖连接建立、重连、`debugDropNextItem`/`debugDelayAccept` 等 transport 行为，这些由其它测试承担。
- 打桩的 `fetch` 用对象字面量模拟 `Response`，仅含被读取的字段，无法暴露真实响应解析的边界情况。
