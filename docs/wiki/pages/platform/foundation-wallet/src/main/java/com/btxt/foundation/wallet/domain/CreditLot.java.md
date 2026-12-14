# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/domain/CreditLot.java

- sha256: 74ca7f051e4d64dbd96da9a4380db7a678f152db95b442fb62f12af9cf2b4f6a
- category: code
- loc: 11
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度批次（lot）的领域模型：记录一笔授予来源、授予总量、已消耗量、状态与创建时间，并提供剩余额度的即时计算。

## 关键实现

- 结构（L5-L6）：`record CreditLot(long id, long userId, long sourceOrderId, long grantedCredits, long consumedCredits, String status, LocalDateTime createdAt)`。
- 授予来源（L5）：`sourceOrderId` 指向产生该批次的订单，溯源粒度到订单。
- 余量方法（L8-L10）：`remaining()` 返回 `grantedCredits - consumedCredits`，纯计算、无校验、无缓存。
- 状态（L6）：`status` 为 `String` 而非枚举，取值由 `CreditLotStatus`（`ACTIVE/DEPLETED/REFUNDED`）约定，本记录不做类型约束。
- 时间（L6）：`createdAt`，用于批次先后排序（本文件无排序逻辑）。

## 依赖与契约

依赖 `java.time.LocalDateTime`。被 `WalletService.lots(userId)` 返回并经 `WalletController.LotView.from` 投影给前端（后者只取 `id/sourceOrderId/grantedCredits/consumedCredits/status`，丢弃 `userId/createdAt`）。被退款流程读取以判断批次是否已被消耗，进而抛 `RefundLotUsedException`。

## 风险与边界

- `remaining()` 可为负：若 `consumedCredits` 超过 `grantedCredits`（数据异常或并发超扣），方法不会报错而是返回负数。
- `status` 用字符串，`DEPLETED` 与实际余量为 0 之间没有强制同步，可能长期不一致。
- 无过期时间字段，批次过期语义无法在本模型表达。
- 未发现显式安全风险。
