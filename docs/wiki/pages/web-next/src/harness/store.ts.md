# web-next/src/harness/store.ts
- sha256: 09bc4891ae2866428ef032574ba315821aee2c80cb7f13c7f42bf51b61e1a7b1
- category: code
- loc: 302
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`ProjectionStore`：客户端投影状态机。保存连接状态、generation、cursor、按投影键存放的整值行与待发提交队列；实现基线暂存/提升、序号连续 item 应用、修复页应用、乐观提交回声回收，并以订阅者模式通知 React 外部状态更新。

## 关键实现
- 状态类型：`ConnectionStatus`（L11-L18）七态；`PendingSubmission`（L20-L25）含 sending/accepted/failed；`ProjectionRow`（L27）带 seq；`ProjectionState`（L29-L39）含 sessionId/status/generation/cursor/rows/pending/repairs/lastError/endReason。
- `update`（L76-L79）：整体替换 state 后遍历监听者副本通知，保证订阅变更即时可见。
- 状态迁移：`markConnecting`/`markReconnecting`/`markResync` 在 ended/error 时短路（L81-L98）；`markRepairing`（L100-L102）不设短路；`fail`/`end`（L104-L112）清空暂存基线。
- `proposeBaseline`（L119-L134）：终态抛「baseline is not accepted in a terminal state」；快照中出现契约外投影键抛异常；generation 落后抛 stale；成功后状态转 awaiting_accept。
- `acceptBaseline`（L137-L189）：无暂存帧抛异常；传入 generation/seq 必须与帧一致；`rewind`（显式或 markResync 置位）时整表重建为新快照，非 rewind 时按 `baselineSeq` 合并：快照缺失且行 seq ≤ 基线则删除，已有行 seq 更大则保留；提交后 cursor/generation 推进并 `reconcilePending`。
- `applyItem`（L191-L207）：generation 落后返回 ignored、超前抛异常、awaiting_accept 时抛「item arrived before accept」、非 live 忽略、`seq <= cursor` 忽略、`seq > cursor+1` 返回 gap，连续帧一次 update 应用全部补丁。
- `applyRepair`（L209-L233）：只允许 repairing 态、必须同代、必须带 repair 标志、seq 不得落后 cursor，且补丁键集合必须覆盖当前所有已应用行，否则抛「repair page does not cover applied projections」；成功后 repairs 加一并回 live。
- 乐观提交（L248-L284）：`addPending` 按 clientMessageId 去重；`markAccepted`/`markFailed` 映射状态；`clearFailed` 过滤失败项。
- `reconcilePending`（L286-L301）：从 `rows.transcript.value.messages` 收集持久 `message.id`，移除已落库的 pending 项。

## 依赖与契约
依赖 `./contract` 的 `PROJECTION_KEYS`、`ProjectionKey`、`ProtocolViolation`、`ItemFrame`、`OpenFrame`、`Patch`、`TranscriptView`；被 `MuxTransport` 驱动、被 UI 层（如 `useSessionRuntime`）读取 `getState()` 并 `subscribe()`；`rows.transcript.value.messages[].message.id` 被约定为与 `clientMessageId` 同值。

## 风险与边界
`getState` 返回内部对象引用，外部修改 `rows`/`pending` 会绕过 `update` 而不触发通知；`applyRepair` 要求覆盖所有已应用键，若某键在修复页中缺失即整体失败关闭；`reconcilePending` 依赖 transcript 形状，`messages` 非数组时静默跳过，回声可能永久残留；状态机对顺序敏感（awaiting_accept 期间任何 item 都会抛异常），乱序到达的帧会让连接直接进入 error。
