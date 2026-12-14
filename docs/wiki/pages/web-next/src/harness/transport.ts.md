# web-next/src/harness/transport.ts
- sha256: f475bf1c8e501cae355ecc78c1def90e6af014f2dce58c99692415f7d6ab9c69
- category: code
- loc: 439
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
WebSocket mux 传输层：把 socket 帧解码后驱动 `ProjectionStore`，负责 open/accept 握手、丢帧时经 unary 分页接口修复、断线按退避重连、服务端 resync 与 STALE_CURSOR 时以 `afterSeq=0` 重新拉基线，以及终态/故障时的关闭语义。

## 关键实现
- `defaultMuxUrl`（L33-L36）：按 location.protocol 选 wss/ws，固定路径 `/api/remote.mux`。
- 构造（L61-L82）：`createSocket`、`fetchPage`、`setTimer`、`clearTimer` 均可注入；默认 `streamId = "st1"`、退避 `[500,1000,2000,4000]`。
- `connect`（L84-L111）：terminal 或已 ended/error 直接返回；已有 socket 或待重连定时器时不重复建连；非 reconnecting 时 `markConnecting`；onopen 发 `open`，`afterSeq` 在 `resyncNeeded` 时为 0 否则为当前 cursor。
- `handleMessage`（L113-L129）：解析失败即 `fail`，否则按 type 分派到 open/item/end/error。
- `handleOpen`（L131-L167）：清理 accept 定时器与修复态；generation 小于已知值报 stale，等于已知值报「重复打开当前代」；`proposeBaseline` 成功后将 attempt 归零；`acceptDelayMs > 0` 时延后 accept。
- `acceptNow`（L169-L191）：仅当状态为 awaiting_accept 且存在暂存基线时提交，随后发 `accept{streamId,generation,seq}`，提交失败即 `fail`。
- `handleItem`/`applyOrRepair`（L193-L220）：`dropNext` 用于调试丢弃一帧；repairing 期间新帧入队；generation 超前直接失败，落后静默忽略；`applyItem` 返回 `"gap"` 触发 `requestRepair`。
- `requestRepair`（L222-L256）：GET `/api/harness/sessions/{id}/pages?streamId&generation&afterSeq&keys`，用 `repairEpoch` 与当前状态/代做双重校验，返回帧必须是 `type:"item" && repair` 才调用 `applyRepair`，随后 `drainQueue`。
- `invalidateRepair`（L258-L262）：自增 epoch 并清空队列，使在途修复页作废。
- `drainQueue`（L264-L287）：按序逐帧应用；遇到非连续 seq 时回退队列触发新修复。
- `handleEnd`（L289-L327）：`carrier-lost` 走重连；`resync` 清定时器、置 `resyncNeeded`、`markResync` 后重连；其他 reason 置 terminal 并 `store.end`。
- `handleError`（L329-L356）：在 connecting/reconnecting 且无暂存基线时收到 STALE_CURSOR 视为读模型收缩，转 resync 重连；否则 generation 不符即失败，相等则 `fail("CODE: message")`。
- `handleClose`（L369-L388）：清定时器、作废修复；若无终态则 `markReconnecting` 并按 `delays[min(attempt, len-1)]` 排程，attempt 自增。
- 其他：`dispose`（L390-L402）置 disposed 并清全部定时器；`closeSocket`（L404-L416）先摘除回调再 close；`send`（L418-L425）失败转 `handleClose`；调试入口 `debugDropNextItem`/`debugClose`/`debugDelayAccept`（L427-L438）。

## 依赖与契约
依赖 `./contract` 的 `decodeServerFrame`、`encodeClientFrame`、`PROJECTION_KEYS`、帧类型与 `ProtocolViolation`，以及 `./store` 的 `ProjectionStore`；服务端契约：WS `/api/remote.mux`（客户端帧 open/accept/cancel）与 HTTP `/api/harness/sessions/{sessionId}/pages`（返回 repair item 帧）；`SocketLike` 结构定义（L12-L19）使浏览器 WebSocket 以 `as unknown as SocketLike` 传入。

## 风险与边界
`createSocket` 中 `new WebSocket(url)` 与默认定时器依赖 `window`，非浏览器环境必须注入替身；`fetchPage` 直接用 `response.json()`，未检查 HTTP 状态码，错误页会被当作无效帧处理；`queue` 无上限，长时间 repairing 会持续堆积；`handleError` 对 `generation` 做严格相等比较，缺字段的 error 帧会被 `requireInt` 判为协议错误；`debugDropNextItem` 等调试方法编译进产物，可被外部调用破坏连接状态。
