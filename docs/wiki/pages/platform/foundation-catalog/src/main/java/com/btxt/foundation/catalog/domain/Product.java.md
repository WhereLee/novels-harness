# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/Product.java

- sha256: 95f7a113a0ebf2147d31a9d9fd778ab6dfce4834f767ffe09b453f3e1a2d1cd3
- category: code
- loc: 16
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

商品聚合的领域读模型：以 `record` 表达 SKU、名称、商品类型、可兑额度、单价、上下架状态、乐观锁版本与时间戳。

## 关键实现

- 标识与展示（L6-L8）：`id`、`sku`（对外唯一编码）、`name`。
- 类型（L9）：`ProductKind`，当前只有 `TOKEN_PACK` 一个取值。
- 计价（L10-L11）：`tokenAmount`（一份商品可兑额度数）、`priceCents`（单位分）。
- 状态（L12）：`ProductStatus`，取值 `ACTIVE/INACTIVE`，SQL 侧以 `'ACTIVE'` 字符串过滤。
- 并发与时间（L13-L15）：`version`、`createdAt`、`updatedAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `ProductKind`、`ProductStatus`。字段与 `ProductMapper.COLUMNS` 的列别名一一对应（`token_amount AS tokenAmount`、`price_cents AS priceCents`）；`ProductMapper.insert` 将 `version` 固定写 0，因此本记录的 `version` 初值由插入语句决定。被订单/抢购模块读取以计算金额与额度。

## 风险与边界

- `priceCents` 与 `tokenAmount` 均为基本类型 long，无正数校验，非法值可被构造后传入 SQL。
- `ProductKind` 只有一个取值，扩展类型时需同时改枚举与序列化/持久化约定。
- `version` 在本模块没有配套更新语句，乐观锁实际未被使用。
- 未发现显式安全风险。
