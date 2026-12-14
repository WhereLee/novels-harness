# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/service/ProductService.java

- sha256: bd21be57313c6747fc89f7b09c834a16c84667873894ed0d6d1cd3a0c0a6def9
- category: code
- loc: 56
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

商品服务：创建 token 包商品（SKU 规则、名称与正数校验、重复 SKU 冲突翻译）、查询在售商品列表与按 id 取 ACTIVE 商品供订单/秒杀使用。

## 关键实现

- SKU 规则（L18）：`^[A-Za-z0-9_-]{2,64}$`。
- `create`（L28-L46）：SKU 不匹配、名称空或超 100、token 数与价格非正均抛 `ProductConflictException`（L30-L38）；插入时 kind 固定 `TOKEN_PACK`、status 固定 `ACTIVE`（L40-L41）；`DuplicateKeyException` 翻译为「SKU 已存在」（L42-L44）；回读返回。
- `listActive`（L48-L50）：直通 Mapper。
- `findActive`（L52-L55）：查不到或状态非 ACTIVE 返回 null，作为订单/秒杀的可售性门槛。

## 依赖与契约

依赖 `ProductMapper`（insert/lastInsertId/findById/listActive）、`Clock`、`ProductKind`/`ProductStatus` 枚举。被 `OrderService`、`FlashSaleService`、`CatalogController` 调用；异常经全局 handler 映射 409 `STATE_CONFLICT`。

## 风险与边界

- 只创建 TOKEN_PACK 类型且立即 ACTIVE（L40-L41），无草稿/下架状态流，商品一旦创建即上架。
- 价格单位为分且要求正数（L36-L38），无上限校验。
- 冲突异常类型复用于参数错误（L31、L34、L37），均为 409；参数非法与重复 SKU 对外状态码相同。
