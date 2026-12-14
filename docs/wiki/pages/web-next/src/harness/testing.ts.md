# web-next/src/harness/testing.ts
- sha256: 814ece807ebaef0002af0aefb86905afd42389a6468938d62593d23eaa82b04c
- category: code
- loc: 203
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
测试辅助层：构造协议帧（快照与增量补丁）、伪造 WebSocket 与可控定时器，供 vitest 用例在无后端条件下驱动投影运行时。

## 关键实现
- `userEntry`（L5-L15）：生成 `user/message` 条目，可选带 `message.id` 供去重使用。
- `assistantEntry`（L17-L27）：生成 `assistant/message`，附带 `source: { kind: "model", provider: "p", model: "m" }`。
- `makeSnapshot`（L29-L109）：组装 `open` 帧，含 `streamId "st1"`、`generation`（默认 1）、`seq`；`activeText` 为 null 时 `activeTurn` 与 `latestTurn` 均为 null，否则生成 `turn_id "t1"`、`status "running"`、`text/reasoning/step` 的回合；同时生成 `transcript.v2`、`sessionList.v1`（统计 user/assistant 条数与活跃数）、`pendingAsk.v1`；最终经 `decodeServerFrame` 校验后断言为 `OpenFrame`。
- `makeItem`（L111-L129）：把简写的 patch 列表补全为 `{ key, stateVersion, viewSchema, value }`，`viewSchema` 缺省为 `<key>.v1`，可选 `repair: true`。
- `FakeSocket`（L131-L171）：实现 `SocketLike`，静态 `instances` 记录全部实例并提供 `reset`；`send` 入列、`open/receive/serverClose` 手动触发回调；`sentFrames()` 解析已发帧；`receive` 内部 `JSON.stringify` 后再经 `onmessage` 回调，模拟真实消息管线。
- `FakeScheduler`（L173-L203）：以 Map 管理定时器，`setTimer/clearTimer` 返回与清除 id；`pending` 返回待执行数量，`nextDelay` 取首个定时器延时，`runNext` 按插入顺序取首个并执行。

## 依赖与契约
- 依赖 `./contract` 的 `ItemFrame/OpenFrame/TranscriptEntry` 与 `decodeServerFrame`、`./transport` 的 `SocketLike`。
- 被 `contract.test.ts`（仅 `userEntry/assistantEntry`）、`runtime.test.ts`（`makeSnapshot/makeItem`）使用；`FakeSocket`/`FakeScheduler` 供 transport 层测试注入。
- 契约：所有帧经真实解码器校验，因此测试数据必须符合协议，构造错误会立即抛 `ProtocolViolation`。

## 风险与边界
- 快照中固定 `contractVersion: 1`、`streamId "st1"`、`turn_id "t1"`，多流场景无法表达。
- `FakeSocket.instances` 为静态可变数组，跨用例残留需显式 `reset()`，否则断言可能命中旧实例。
- 帧构造均返回断言类型，若协议新增必填字段，本文件需同步，否则解码阶段直接抛错。
