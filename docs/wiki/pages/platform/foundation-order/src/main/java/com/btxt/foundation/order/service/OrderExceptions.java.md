# platform/foundation-order/src/main/java/com/btxt/foundation/order/service/OrderExceptions.java

- sha256: ebf9756ebb4ea1ccb6cba9cdb22bac5dbeb9c713ff7ad3ac3fe7ef84045e3203
- category: code
- loc: 25
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单域的业务异常容器：集中声明 3 种失败场景（订单不存在、状态冲突、商品不可售），供订单服务在读取或状态迁移失败时抛出。

## 关键实现

- 容器（L3-L6）：`final class` + 私有构造，仅作命名空间，无字段。
- `OrderNotFoundException`（L8-L12）：message 由调用方提供，用于按 id 查不到订单。
- `OrderStateConflictException`（L14-L18）：message 由调用方提供，用于非法状态迁移或并发版本冲突。
- `ProductUnavailableException`（L20-L24）：message 由调用方提供，用于下单时商品下架/不存在。
- 三者均为静态嵌套类且继承 `RuntimeException`（L8、L14、L20），无序列化/错误码成员。

## 依赖与契约

仅依赖 JDK，无 import。与 `OrderService` 的抛出点配套；在 `core.web.ApiExceptionHandler` 中分别映射为 404（订单不存在）、409（状态冲突）、以及商品不可售对应的冲突/不可用响应。异常类型本身不携带订单号或商品 id，具体上下文只能放进 message 字符串。

## 风险与边界

- 无错误码字段，HTTP 状态与 `ErrorCode` 的对应完全依赖集中处理器，新增异常需两处同步。
- message 由调用方自由拼装，可能携带内部标识并直接出现在响应 detail 中，本文件无法约束。
- 全部为运行时异常，未被处理器覆盖时表现为 500。
- 未发现显式风险。
