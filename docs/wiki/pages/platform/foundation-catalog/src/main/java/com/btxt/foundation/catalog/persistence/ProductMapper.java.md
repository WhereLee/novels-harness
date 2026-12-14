# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/persistence/ProductMapper.java

- sha256: ec415972fbdb9a2b188bd168121b4ee320fd606a2a7f9bd48c1473db7f899047
- category: code
- loc: 45
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`cat_products` 商品表的注解映射：插入商品（SKU、名称、类型、可兑 token 数、单价分），按 id/SKU 读取，以及按价格升序列出上架商品。

## 关键实现

- `COLUMNS`（L14-L17）：含 `token_amount AS tokenAmount`、`price_cents AS priceCents`、`version`、双时间戳别名。
- `insert`（L19-L32）：显式写 9 列，`version` 固定字面量 `0`（L23），`created_at` 与 `updated_at` 同取 `#{now}`。
- `lastInsertId`（L34-L35）：`LAST_INSERT_ID()` 回填主键。
- `findById`（L36-L38）：主键单行查询。
- `findBySku`（L40-L41）：`WHERE sku = ?`，无 `LIMIT`，唯一性完全依赖库表约束。
- `listActive`（L43-L44）：状态硬编码 `'ACTIVE'`，按 `price_cents` 升序，未加 LIMIT/分页。

## 依赖与契约

映射到 `com.btxt.foundation.catalog.domain.Product`（`kind` 字段为 `ProductKind`，`status` 为 `ProductStatus`，MyBatis 依赖枚举名与列值一致）。表 `cat_products` 需 `sku` 唯一约束支撑 `findBySku`，`id` 自增支撑 `lastInsertId`。`@Mapper` 由 `MyBatisConfig` 统一扫描。

## 风险与边界

- `version` 在插入时写死 0，且本文件没有任何 update/乐观锁语句，并发改价防护不在此处落实。
- `findBySku` 缺 `LIMIT 1`，若 `sku` 无唯一索引，重复行会抛 MyBatis `TooManyResults`。
- `listActive` 无分页，商品量增长后单次全量返回；`ACTIVE` 以字符串字面量写死在 SQL，与枚举改名不同步。
- `updated_at` 仅在插入时赋值，本文件不提供更新路径，字段语义依赖外部 Mapper。
