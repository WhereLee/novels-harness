# web-next/src/harness/subagentApi.ts
- sha256: 459f7ca6988f0896d11ee3777f81f978ba6f27637c14fd6d067620c9723bf7d6
- category: code
- loc: 86
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
子代理控制面客户端：列出会话下的子代理与诊断、向指定子代理投递消息（steer 或 queue）、请求中断，并把服务端错误转成带 code 的异常。

## 关键实现
- 类型（L1-L16）：`SubagentAgent` 含 `name/path/childId/label/status("running"|"inactive")/activationStatus("live"|"settled"|"orphaned")/stopReason`；`SubagentList` 含 `running/limit/agents/diagnostics[{id,reason}]`。
- `SubagentApiError`（L18-L26）：继承 `Error`，保留 `code`，`name` 为 `"SubagentApiError"`。
- `base`（L28-L30）：`/api/harness/sessions/{sessionId}/subagents`，会话 id 编码。
- `failure`（L32-L47）：默认 `HTTP_<status>` 与 `statusText`；优先 `error.code`/`error.message`，其次 `detail`。
- `fetchSubagents`（L49-L56）：GET 列表。
- `sendSubagentMessage`（L58-L72）：POST `/prompt`，body `{ agent, message, delivery }`，`delivery` 默认 `"steer"`，返回 `{ messageId }`。
- `interruptSubagent`（L74-L86）：POST `/interrupt`，body `{ agent }`，返回 `{ accepted }`。

## 依赖与契约
- 所有函数接受可选 `fetchImpl`（默认全局 `fetch`），`subagent.test.ts` 以此注入伪造实现。
- 契约与 `views.mergeSubagentRows` 对接：实时列表按 `childId` 合并，故该字段是两侧唯一关联键。
- 错误码契约示例 `ACTIVATION_CLOSING`（见 `subagent.test.ts` L134），客户端按 code 判断可重试性。

## 风险与边界
- `delivery` 为字面量联合 `"steer" | "queue"`，后端若新增投递方式需改类型；源码中未见运行时校验。
- `activationStatus` 与 `diagnostics.reason` 在本文件仅定义，未见消费逻辑，语义依赖后端文档。
- 无超时与取消支持；`path` 可为 null 而未被任何函数使用。
