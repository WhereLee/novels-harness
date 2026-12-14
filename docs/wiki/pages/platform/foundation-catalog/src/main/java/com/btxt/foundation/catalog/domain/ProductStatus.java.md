# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/ProductStatus.java

- sha256: 13ec7bcf3266d84af717604a3bb73cd8629feb8fdab950921e967990ee9f7238
- category: code
- loc: 6
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

商品上下架状态枚举：仅定义 `ACTIVE` 与 `INACTIVE` 两个常量，作为 `Product.status` 的取值集合，用于控制商品是否可被售卖与列出。

## 关键实现

- 枚举声明（L3）：`public enum ProductStatus`，包 `com.btxt.foundation.catalog.domain`（L1）。
- 常量（L4-L5）：`ACTIVE`（上架/可用）、`INACTIVE`（下架/不可售）。
- 无成员：不提供布尔便捷方法，是否可售由调用方比较常量名。

## 依赖与契约

无 import。被 `Product` 记录（L12）作为 `status` 字段类型引用；`ProductMapper.listActive` 在 SQL 中以字符串字面量 `'ACTIVE'` 过滤（L43），因此本枚举 `ACTIVE` 的常量名与 SQL 直接耦合。下单与抢购流程以该状态判断商品是否可售，`OrderExceptions.ProductUnavailableException` 对应不可售分支。

## 风险与边界

- SQL 侧写死 `'ACTIVE'` 字符串而非参数化枚举，枚举改名会静默导致列表为空或过滤失效。
- 两态模型无法表达"草稿/预售/售罄"等中间状态，扩展需改枚举与全部过滤语句。
- 状态与库存无关：`INACTIVE` 商品的既有订单不受影响，本文件不表达该语义。
- 未发现显式安全风险。
