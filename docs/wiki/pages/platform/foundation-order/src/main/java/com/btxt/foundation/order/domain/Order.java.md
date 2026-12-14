# platform/foundation-order/src/main/java/com/btxt/foundation/order/domain/Order.java

- sha256: 9c5f0889254e4cb7f37599da4b05107630bf1f77431f98fb5569cd18f612e316
- category: code
- loc: 20
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单聚合的领域读模型：以不可变 `record` 表达一笔订单的标识、归属、商品快照、数量金额、状态、幂等键、四个业务时间戳与乐观锁版本。

## 关键实现

- 标识与归属（L6-L9）：`id`、`orderNo`（对外单号）、`userId`、`productId`。
- 商品快照（L10）：`productSnapshotJson` 以字符串保存下单时的商品信息，结构由序列化侧决定。
- 金额与数量（L11-L12）：`quantity`（int）、`amountCents`（long，单位分），无单价字段（单价在 `OrderItem`）。
- 状态（L13）：`OrderStatus` 枚举，取值 `CREATED/PENDING_PAYMENT/PAID/FULFILLED/REFUNDED/CLOSED`。
- 幂等（L14）：`idempotencyKey`，用于重复下单的识别。
- 时间戳（L15-L17）：`paidAt`、`closedAt`、`refundedAt` 三个可空 `LocalDateTime`，用 null 表示"尚未发生"。
- 并发（L18-L19）：`version`（int，乐观锁）与 `createdAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `OrderStatus`。字段名与 `OrderMapper` 的列别名一一对应（`amount_cents AS amountCents` 等），新增字段需同步改映射与 SQL。作为 `record`，它没有行为方法：状态迁移规则、`version` 递增均由服务层与 Mapper 的条件更新实现。

## 风险与边界

- 状态迁移合法性不在本文件表达，任何状态组合都可被构造，校验责任完全在服务层。
- `productSnapshotJson` 为裸字符串，无类型约束，快照与当前商品结构脱钩后无法在反序列化期发现。
- 缺少订单行集合（明细由 `OrderItem` 独立承载），聚合边界不完整，读模型与写模型分离。
- 三个时间戳的一致性（如 `REFUNDED` 必须有 `refundedAt`）无构造期校验。
