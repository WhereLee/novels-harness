# web-next/src/harness/sessionsApi.ts
- sha256: 8fe7360b434b680db2e8e35c2f9e396dea9226ef93a399b068c72ea0882ec26d
- category: code
- loc: 88
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
运行台会话的 HTTP 客户端与形状适配：按书列出会话、创建与删除会话，并把服务端会话行转换为书房侧使用的 `SessionSummary`。

## 关键实现
- `readJson<T>`（L3-L15）：非 2xx 优先取 `detail`，再退 `statusText`，最后「请求失败（状态码）」，统一抛 `Error`。
- `HarnessSessionRow`（L17-L28）：`id/bookId/title/created_at/updated_at/status/message_count/answered_count/turn_count?/active_turn`。
- `listHarnessSessions`（L30-L36）：GET `/api/harness/books/{bookId}/sessions`（bookId 编码）。
- `createHarnessSession`（L38-L52）：POST 同路径，body `{ title }`（默认空串）。
- `deleteHarnessSession`（L54-L63）：DELETE `/api/harness/sessions/{sessionId}`，返回 `{ deleted }`。
- `toSessionSummary`（L65-L82）：映射到 `SessionSummary`，`title` 空则「新对话」，`pending_ask` 恒为 null，`turn_count` 缺省 0，`active_turn` 非 0 时转字符串填入 `active_turn_id`，`status === "running"` 才置 `active_status`。
- `citationsOf`（L84-L88）：仅当 `citations` 为数组时返回，否则空数组。

## 依赖与契约
- 依赖 `../types` 的 `BookRecord`、`Citation`、`SessionSummary`。
- 与 `SessionSidebar` 的消费契约：其过滤逻辑依赖 `answered_count/message_count/turn_count/active_turn_id`，本文件的映射正是这些字段的唯一产出口。
- 与 e2e 契约：`reader.spec.ts` 通过 `createSession`/`deleteSession` 走同一后端路径。

## 风险与边界
- `active_turn` 为数字型，映射为字符串并靠真假判断决定是否活跃；若服务端改用字符串 id，`row.active_turn ? ...` 对空串与非空串的行为仍成立但语义依赖弱类型。
- `pending_ask` 恒为 null，侧栏无法据此展示待确认提示。
- 三个函数各自复制了 `readJson` 同类逻辑的又一次实例，与 `api.ts`、`modelsApi.ts` 的实现存在细微差异（错误文案不同）。
