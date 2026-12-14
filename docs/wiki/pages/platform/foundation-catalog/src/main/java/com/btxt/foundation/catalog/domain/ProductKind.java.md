# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/ProductKind.java

- sha256: 392ea5b743282cef3bd2626508c336e795ad7a72741743b81957cd05a9f9cd8a
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

商品类型枚举：当前仅定义 `TOKEN_PACK` 一个常量，作为 `Product.kind` 的取值集合，声明本系统的商品只有"额度包"一种形态。

## 关键实现

- 枚举声明（L3）：`public enum ProductKind`，包 `com.btxt.foundation.catalog.domain`（L1）。
- 常量（L4）：唯一取值 `TOKEN_PACK`，无注释说明业务含义。
- 无成员：无字段、无方法、无注解，类型差异不携带行为。

## 依赖与契约

无 import。被 `Product` 记录（L9）作为 `kind` 字段类型引用，并以枚举名写入 `cat_products.kind`（`ProductMapper.insert` 以 `String kind` 形参传递，L23、L28）。`OrderExceptions.ProductUnavailableException` 与下单校验通常按 `kind` 判断能否兑换额度的逻辑存在于服务层，本文件不含判定。

## 风险与边界

- 单常量枚举意味着"类型"维度暂时无信息量，任何按 `kind` 的分支都是死代码或过度设计。
- 新增类型（如订阅、实体商品）需改枚举、SQL 取值与订单履约分支，本文件无法提供迁移能力。
- 持久化以字符串传递，枚举改名不会引发编译错误。
- 未发现显式安全风险。
