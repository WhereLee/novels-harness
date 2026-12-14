# web-next/src/harness/contract.ts
- sha256: 4be21f62489cf4f99b4795e8312399dd79863f55b0053b9cd6e1b8a331e4eaa0
- category: code
- loc: 358
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
V1-06 harness 投影契约的唯一事实源：定义投影键集合、错误码、服务端/客户端帧与各投影视图类型，并提供运行时帧校验（`decodeServerFrame`、`validateSnapshot`）与客户端帧编码。文件头注释明确客户端不折叠领域状态，只保存 Host 下发的整体值。

## 关键实现
- 键集合：`BASE_PROJECTION_KEYS`（L6-L12）含 transcript/sessionList/activeTurn/latestTurn/pendingAsk；`EXTENSION_PROJECTION_KEYS`（L14-L18）含 subagentCatalog/subagentRun/jobCatalog；合成 `PROJECTION_KEYS`（L20-L23）并导出 `ProjectionKey`。
- 错误码：`ERROR_CODES`（L27-L34）为 ACCESS_DENIED/NOT_FOUND/PROTOCOL_ERROR/SEQ_GAP/STALE_CURSOR/STALE_GENERATION。
- `ProtocolViolation`（L38-L45）：固定 `code = "PROTOCOL_ERROR"` 的 Error 子类。
- 内容与视图类型：内容块 union（L47-L55）、`TranscriptMessage`/`TranscriptEntry`/`TranscriptView`（L57-L77）、`SessionListView`（L79-L89）、`TurnView`（L91-L103）、`PendingAskView`（L105）、子代理目录与运行视图（L107-L143）、任务目录（L117-L129）、`ProjectionViewMap`（L145-L154）把键映射到值类型。
- 帧与快照：`Snapshot`（L163-L169）只允许部分键；`OpenFrame`/`ItemFrame`/`EndFrame`/`ServerErrorFrame` 组成 `ServerFrame`（L178-L209）；`ClientFrame`（L211-L214）为 open/accept/cancel 三态。
- 校验原语：`isRecord`/`requireRecord`/`requireString`/`requireInt`/`isProjectionKey`（L216-L244）在失败时抛 `ProtocolViolation`。
- `decodePatch`（L246-L261）：键必须在契约内且必须带 `value`，`stateVersion` 缺省 0、`viewSchema` 缺省空串。
- `validateSnapshot`（L263-L287）：校验 seq、sessionId，逐键检查投影合法性；`contractVersion` 缺省 0、`header` 非对象时归空。
- `decodeServerFrame`（L289-L354）：按 type 分派；item 的 `patches` 必须是数组；end 的 reason 为空时回落 "ended"，generation 仍需整数；error 的 code 必须在白名单内，`streamId` 允许缺省为空串。
- `encodeClientFrame`（L356-L358）：直接 JSON.stringify。

## 依赖与契约
无外部 import，是纯 TS 模块；被 `store.ts`（PROJECTION_KEYS、ProtocolViolation、帧类型）与 `transport.ts`（解码/编码）依赖；类型与 e2e `harness.ts` 中手工构造的 snapshot 形状同构；服务端需按同一 `viewSchema` 字符串（如 `transcript.v2`）下发。

## 风险与边界
`viewSchema` 与 `stateVersion` 只做类型兜底、不与值内容交叉校验，视图结构变化不会被客户端发现；`Snapshot.projections` 类型断言 `as Snapshot["projections"]`（L285）跳过逐项 value 结构校验；`decodeServerFrame` 对 error 帧仍强制要求整数 `generation`，与可缺省 `streamId` 的处理不一致；未知 type 直接抛异常，新增服务端帧类型会导致客户端整体失败关闭。
