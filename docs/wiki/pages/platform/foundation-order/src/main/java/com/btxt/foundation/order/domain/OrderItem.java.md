# platform/foundation-order/src/main/java/com/btxt/foundation/order/domain/OrderItem.java

- sha256: 12bd8152ee95715ad35dd75561cc6521b1532a44aa88a54c540f2af9769367a8
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单行的领域模型：以 `record` 表达某订单中一行商品的快照信息（SKU、名称、额度数、数量、单价），是金额与履约明细的最小单位。

## 关键实现

- 结构（L3-L4）：`record OrderItem(long id, long orderId, long productId, String sku, String name, long tokenAmount, int quantity, long unitPriceCents)`。
- 归属（L3）：`id`、`orderId`（外键指向 `Order.id`）、`productId`（原始商品）。
- 快照（L4）：`sku`、`name`、`tokenAmount` 为下单时的拷贝，商品后续改名/改价不影响本行。
- 计价（L4）：`quantity`（int）与 `unitPriceCents`（long，分）配对，总价需调用方自乘，记录内不含行小计。

## 依赖与契约

仅依赖 JDK 基础类型。与 `Order` 通过 `orderId` 关联（`Order` 自身不持有行集合，聚合由应用层拼装）。金额一致性契约：`Order.amountCents` 应等于各行 `unitPriceCents * quantity` 之和，该校验不在本文件执行。字段与订单行 Mapper 的列别名对应（文件未包含该 Mapper）。

## 风险与边界

- 无行小计字段，总价每次重算，若与其他地方的取整逻辑不一致会出现分差异。
- `quantity` 为 int 且无正数约束，0 或负数量可被构造。
- 快照字段为裸字符串/长整型，缺少快照版本标识，无法判断快照来自哪版商品模型。
- 未发现显式安全风险。
