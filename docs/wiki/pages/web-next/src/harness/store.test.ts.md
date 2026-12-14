# web-next/src/harness/store.test.ts
- sha256: 9ccbb8e9d508e4e80a3cec580abec194921d05ed55f2ad0f8987f8232192fb5f
- category: code
- loc: 297
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`ProjectionStore` 状态机单元测试：覆盖基线暂存与提升、accept 参数校验、cursor 回退拒绝、resync 后允许回退、item 连续应用与 gap、reconnect 期间忽略、终态拒绝基线、generation 前后关系、修复页覆盖要求、乐观提交回收。

## 关键实现
- `liveStore`（L6-L18）：构造 seq=4、含一轮问答（user u1 / assistant）的 live store，供各用例复用。
- 基线（L20-L102）：暂存新基线后旧行仍为 2 条，`acceptBaseline` 后 cursor=6 且 transcript 变为 1 条；`acceptBaseline(1,5)` 因 seq 不符抛 `ProtocolViolation`，`acceptBaseline(1,4)` 正常；应用 seq=5 后提交 seq=4 基线在 accept 时抛 `/behind the cursor/` 且 cursor 与行数不变。
- resync（L71-L101）：`markResync` 使状态为 reconnecting，随后 generation 2 / seq 2 的基线被接受，cursor 回退到 2、generation 变 2、transcript 被整体替换为 1 条。
- item（L104-L177）：连续 seq 应用只触发一次订阅回调（`updates` 等于 `[5]`）；重复 seq 与更小 seq 返回 ignored；seq 跳跃返回 gap 且 cursor 与内容不变；`markReconnecting` 期间返回 ignored；`fail` 后 `proposeBaseline` 抛 `/terminal state/`；旧代返回 ignored、新代抛异常。
- 修复（L179-L241）：只带 transcript 的修复页因未覆盖已应用的 sessionList 等键而抛 `/does not cover applied projections/`，cursor 与 repairs 保持不变；覆盖 transcript、sessionList、activeTurn、latestTurn、pendingAsk 五个键后 cursor 前进到 6、repairs 变 1 并回到 live。
- 乐观提交（L243-L297）：`addPending` 初值为 sending；收到带同 clientMessageId 的持久条目后 pending 清空；`markFailed` 只改状态不新增持久消息；重连基线中已含该 clientMessageId 时，accept 阶段即完成回收。

## 依赖与契约
依赖 `vitest` 的 describe/expect/it、`./contract` 的 `ProtocolViolation`、`./store` 的 `ProjectionStore`，以及 `./testing` 的 `assistantEntry`、`makeItem`、`makeSnapshot`、`userEntry`；`makeItem(seq, patches, {generation, repair})` 与 `makeSnapshot({generation, seq, messages})` 的选项形状构成测试夹具契约。

## 风险与边界
用例逐字依赖错误消息文本（`/behind the cursor/`、`/terminal state/`、`/does not cover applied projections/`），改文案即失败；多处手写 `stateVersion`/`viewSchema`（如 `transcript.v2`），与 `contract.ts` 常量无共享引用；「一次更新只通知一次」由单一用例覆盖，`update` 实现改为多次通知时不易被发现；未覆盖 `clearFailed`、`markAccepted` 与 `applyRepair` 在非 repairing 态的异常路径。
