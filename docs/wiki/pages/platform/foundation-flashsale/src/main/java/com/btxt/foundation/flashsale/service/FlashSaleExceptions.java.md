# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/service/FlashSaleExceptions.java

- sha256: 686b59b1ed6f5f73709367b5f35c9f5552c4ecaabb6200511d3c36e1c7940d6a
- category: code
- loc: 37
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

抢购域的业务异常容器：声明 5 种活动/名额相关失败场景，全部继承 `RuntimeException` 并携带调用方 message，供秒杀流程在状态或配额不满足时抛出。

## 关键实现

- 容器（L3-L6）：`final class` + 私有构造，无字段无方法。
- `ActivityNotFoundException`（L8-L12）：活动不存在，message 由调用方给出。
- `ActivityNotActiveException`（L14-L18）：活动未开始/已结束等非活跃态。
- `SoldOutException`（L20-L24）：总库存耗尽。
- `LimitReachedException`（L26-L30）：单用户限额已达上限。
- `InvalidActivityException`（L32-L36）：活动参数不合法（时间为空/倒挂、折扣越界等，具体判定在服务层）。

## 依赖与契约

仅依赖 JDK。与 `FlashSaleService`、`FlashSaleReleaseService` 的抛出点配合；在 `core.web.ApiExceptionHandler` 中分别对应活动不存在→404、非活跃→`NOT_ACTIVE`、售罄→`SOLD_OUT`、限额→`LIMIT_REACHED`、参数不合法→`VALIDATION_FAILED`。异常类型与 `ErrorCode` 常量名一一对应，但对应关系不在本文件维护。

## 风险与边界

- 与同族异常容器一致：无错误码字段，code/HTTP 映射完全外置，新增异常需同步改处理器。
- 文案完全由调用方传入，无法从类型本身区分"限流"与"库存不足"的细节，客户端只能依赖 code。
- 全部为运行时异常，未被处理器覆盖时表现为 500。
- 未发现显式风险。
