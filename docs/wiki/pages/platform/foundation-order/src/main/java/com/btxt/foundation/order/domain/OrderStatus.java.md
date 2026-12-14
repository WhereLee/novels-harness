# platform/foundation-order/src/main/java/com/btxt/foundation/order/domain/OrderStatus.java

- sha256: cb33aec11dd9b033c331a34ce74db02b6a7315b3119a6b9f19e9e57258d23761
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单状态枚举：定义 `CREATED`、`PENDING_PAYMENT`、`PAID`、`FULFILLED`、`REFUNDED`、`CLOSED` 六个常量，作为 `Order.status` 的取值集合，隐含"创建 → 待支付 → 已支付 → 已履约"的主链与退款/关闭两条终止分支。

## 关键实现

- 枚举声明（L3）：`public enum OrderStatus`，包 `com.btxt.foundation.order.domain`（L1）。
- 常量（L4）：六个取值同处一行、逗号分隔，无注释与显式顺序语义说明。
- 无成员：不提供 `isFinal()`、`canTransitTo()` 之类的判定方法。

## 依赖与契约

无 import。被 `Order` 记录（L13）作为 `status` 字段类型引用；`OrderTimeoutJob` 通过 `OrderService.closeExpired` 把超时未付订单迁移到 `CLOSED`（具体 SQL 在订单 Mapper 内，本文件不含）。`OrderExceptions.OrderStateConflictException` 对应非法迁移。支付成功后进入 `PAID`、发放额度后进入 `FULFILLED` 的推进由支付/履约服务完成。

## 风险与边界

- 合法迁移图在本文件中完全缺失，任何跳转（如 `CREATED → REFUNDED`）都不会被类型系统阻止。
- `REFUNDED` 与 `CLOSED` 均为终止态但无显式标注，新增状态时容易漏改各处的终止态判断。
- 常量名进入持久化字符串，改名会导致历史数据无法映射。
- 未发现显式安全风险。
