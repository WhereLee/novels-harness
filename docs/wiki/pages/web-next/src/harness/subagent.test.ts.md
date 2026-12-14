# web-next/src/harness/subagent.test.ts
- sha256: a8bd04d55b23f648e48ba302d57ce14765d68ff5f09e35efbe598b78a4e6aeb3
- category: code
- loc: 153
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
子代理相关的双重覆盖：投影读取与合并逻辑（`views.ts`），以及子代理 HTTP 客户端的 URL 拼装、请求体与类型化错误（`subagentApi.ts`）。

## 关键实现
- `stateWith`（L16-L25）：把普通对象包装为 `ProjectionState.rows` 形状（每行含 `key/stateVersion/viewSchema/value`），便于构造最小状态。
- 目录夹具（L27-L30）：两个 `SubagentCatalogEntry`（`researcher` 有标签、`scribe` 标签为空），均为 `mode: "continuable"`。
- 投影断言（L32-L55）：`subagentChildren` 原样返回目录；`subagentRunView` 可读出 `stopReason === "completed"`；空状态下分别返回 `[]` 与 `null`。
- 合并断言（L57-L78）：实时列表按 `childId` 覆盖目录行的 `status/stopReason`；传入 `null` 时全部为 `"unknown"`，且 `stopReason` 为 `null`。
- API 断言（L81-L128）：`fetchSubagents("root/s")` 请求 `/api/harness/sessions/root%2Fs/subagents`（会话 id 被 URL 编码），解析 `limit`；`sendSubagentMessage` 请求 `/subagents/prompt` 且 body 恰为 `{ agent, message, delivery }`；`interruptSubagent` 请求 `/subagents/interrupt` 且 body 为 `{ agent }`。
- 错误断言（L130-L152）：409 + `{ error: { code, message } }` 时抛出 `name === "SubagentApiError"`、`code === "ACTIVATION_CLOSING"`、`message` 透传的错误。

## 依赖与契约
- 依赖 `vitest` 的 `vi.fn` 伪造 `fetch`，通过参数注入 `fetchImpl` 避免全局打桩。
- 依赖 `./views` 的 `mergeSubagentRows/subagentChildren/subagentRunView` 与 `./subagentApi` 的三个函数及错误类。
- 契约：路径前缀 `/api/harness/sessions/{sessionId}/subagents`，会话 id 必须 `encodeURIComponent`；错误体优先取 `error.code/message`，其次 `detail`。

## 风险与边界
- `stateWith` 结果用 `as unknown as ProjectionState` 断言，缺少 store 的方法，若被测函数改为读取其他字段会静默失败。
- 未覆盖 `activationStatus`（`live/settled/orphaned`）的消费，也未覆盖 `diagnostics` 数组含义。
- 合并用例把 `agents` 参数写成 `as never`，类型层面并不校验实时列表真实形状。
