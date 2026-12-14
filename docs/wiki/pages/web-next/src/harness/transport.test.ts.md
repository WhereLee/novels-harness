# web-next/src/harness/transport.test.ts
- sha256: b4da3c55f2ed949ff74b2a86393cc5fcd12088823fe59128ad0a4fed95cc1d2d
- category: code
- loc: 555
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`MuxTransport` 的行为测试（vitest）。用 `FakeSocket` 与 `FakeScheduler` 替代真实 WebSocket 和定时器，覆盖打开/接受基线、丢帧修复、重连与 resync 回退、终态与故障关闭、多标签一致性等线路场景。

## 关键实现
- `setup`（L13-L53）：每个用例重置 `FakeSocket`，注入 `createSocket`、`fetchPage`（可切换为手动 resolve 模式）、`setTimer/clearTimer` 与 `reconnectDelays: [500]`；返回 `socket()/flush()` 等句柄。
- `allKeyPatches`（L55-L74）：构造覆盖 transcript、sessionList、activeTurn、latestTurn、pendingAsk 的修复页补丁。
- `openLive`（L76-L88）：connect → socket.open → 收到 snapshot，作为多数用例的公共前置。
- 基线流程（L91-L109）：断言先发 `open{afterSeq:0}`，再发 `accept{generation:1,seq:4}`，store 进入 live 且 cursor 为 4。
- 丢帧修复（L111-L132）：`debugDropNextItem` 丢弃 seq 6，收到 seq 7 时进入 repairing，`fetchPage` 返回修复页后回到 live，URL 含 `afterSeq=5`、`generation=1`。
- 延迟接受（L134-L165、L385-L403）：`debugDelayAccept` 让基线停留在 awaiting_accept，旧投影在 accept 前保持不变；期间到达的修复页不得应用。
- 终态语义（L176-L200）：`end{reason:"carrier-lost"}` 触发重连；`generation:2` 上的 `session-ended` 进入 ended 并清空定时器。
- 故障关闭（L202-L222）：`ACCESS_DENIED` 与非法 JSON 帧都进入 error 且不再重连。
- resync（L248-L317）：`reason:"resync"` 与重连时收到 `STALE_CURSOR` 都置 `resyncNeeded` 并以 `afterSeq:0` 重新 open，允许回退到更小 cursor。
- 竞态（L355-L421）：重连后到达的旧 generation 修复页被丢弃；`carrier-lost` 先于 socket close 时只排一次重连。
- 其余边界：未来 generation 的 item 立即失败（L441-L447）、落后 cursor 的修复页被拒（L449-L459）、重复 open 同一代即失败并清定时器（L461-L473）、更新代可替换已暂存基线（L475-L491）、服务端代回退报 stale（L493-L499）、被替换 socket 的迟到帧被忽略（L501-L518）、dispose 后重连仍只有一个活动 socket（L423-L439）。

## 依赖与契约
依赖 `./store` 的 `ProjectionStore`、`./transport` 的 `MuxTransport`，以及 `./testing` 暴露的 `FakeScheduler`、`FakeSocket`、`assistantEntry`、`makeItem`、`makeSnapshot`、`userEntry`；断言对象为 `MuxTransport` 的公开/调试方法（`debugDropNextItem`、`debugClose`、`debugDelayAccept`）与 store 的 `ProjectionState` 字段。

## 风险与边界
`./testing` 的假件不在本批次清单内，其行为变化会影响全部断言；多个用例依赖 `await env.flush()`（`setTimeout 0`）等待异步修复页，改成微任务实现后可能失效；`reconnectDelays` 被固定为 `[500]`，退避序列本身未被覆盖；文件末尾 L536-L554 的最后一个用例复用同名变量 `second`，仅靠块级作用域区分。
