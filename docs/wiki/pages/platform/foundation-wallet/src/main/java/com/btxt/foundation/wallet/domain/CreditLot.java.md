# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/domain/CreditLot.java

- sha256: 5741e32c860bc02168b667d02316a25024be54b15158ee968bbcc1ebb8135782
- category: code
- loc: 12
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度批次（lot）的领域模型：记录一笔授予来源、授予总量、已消耗量、已退款量、状态与创建时间，并提供剩余额度的即时计算。

## 关键实现

- 结构（L5-L7）：`record CreditLot(long id, long userId, long sourceOrderId, long grantedCredits, long consumedCredits, long refundedCredits, String status, LocalDateTime createdAt)`。
- 授予来源（L5）：`sourceOrderId` 指向产生该批次的订单，溯源粒度到订单。
- `refundedCredits`（L6）：V11 部分退款语义新增字段，记录批次上已 claw 回的额度。
- 余量方法（L9-L11）：`remaining()` 返回 `grantedCredits - consumedCredits - refundedCredits`，新口径把退款计入扣减——lot 的可退/可消费余量都是这个值；纯计算、无校验、无缓存。
- 状态（L6）：`status` 为 `String` 而非枚举，取值由 mapper 层约定（`ACTIVE/DEPLETED/REFUNDED`），本记录不做类型约束。
- 时间（L7）：`createdAt`，用于批次先后排序（本文件无排序逻辑）。

## 依赖与契约

依赖 `java.time.LocalDateTime`。被 `WalletService.lots(userId)` 返回并经 `WalletController.LotView.from` 投影给前端；`remaining()` 新口径同时被三处消费：`refundCreditsFromLot` 的退款上限校验、`consumeLotsFifo` 的 FIFO 取量、`CreditLotMapper.listConsumable` SQL 里的等价表达式。退款判断不再问"是否已消耗"，而是比较退款额与 `remaining()`。

## 风险与边界

- `remaining()` 可为负：若 `consumedCredits + refundedCredits` 超过 `grantedCredits`（数据异常或并发超扣），方法不会报错而是返回负数。
- `status` 用字符串，`DEPLETED`/`REFUNDED` 与实际余量为 0 之间由 mapper 的 `IF(...)` 条件更新维持，本模型不强制同步。
- 无过期时间字段，批次过期语义无法在本模型表达。
- 未发现显式安全风险。
