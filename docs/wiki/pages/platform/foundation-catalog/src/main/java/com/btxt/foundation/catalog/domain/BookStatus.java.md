# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/BookStatus.java

- sha256: f51762254965e30e296891a889a16cf98aa349178a201df2adc8ac26b9626121
- category: code
- loc: 8
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

书目处理状态枚举：定义 `REGISTERED`、`PARSING`、`READY`、`FAILED` 四个常量，作为 `Book.status` 的取值集合，无字段、无方法、无显式取值编码。

## 关键实现

- 枚举声明（L3）：`public enum BookStatus`，包 `com.btxt.foundation.catalog.domain`（L1）。
- 常量（L4-L7）：`REGISTERED`（已登记）、`PARSING`（解析中）、`READY`（可用）、`FAILED`（失败），各占一行且无注释。
- 无构造器、无字段、无 `@JsonValue`/`@EnumValue` 之类注解，序列化与持久化均依赖枚举常量名。

## 依赖与契约

无 import。被 `Book` 记录（L11）作为 `status` 字段类型引用，进而与 `cat_books.status` 列（字符串）对应；持久化写入使用的是字符串参数而非本枚举（见 `BookMapper.insert` 的 `String status` 形参），因此枚举名必须与 SQL 中出现的字符串取值完全一致。`READY` 是下游（会话/解析）可开始使用的前置条件。

## 风险与边界

- 状态迁移合法性未声明：本文件不表达哪些迁移允许，任意赋值都不会被枚举阻止。
- 持久化链路以字符串传值，枚举改名不会引发编译错误，只会造成运行期数据不匹配。
- 常量顺序隐式决定 `values()` 顺序与 `ordinal()`，若按序号落库或比较，调整顺序会静默改变语义。
- 未发现显式安全风险。
