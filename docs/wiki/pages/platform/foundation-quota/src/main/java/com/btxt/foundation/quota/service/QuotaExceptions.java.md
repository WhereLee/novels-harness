# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/service/QuotaExceptions.java

- sha256: 788188091e63c0ad68db2e71f8250b06ef469bc455aaa66af7a15e98ed4fee75
- category: code
- loc: 19
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度域的业务异常容器：声明"预留不存在"与"额度参数不合法"两种失败场景，供额度预留/结算流程抛出。

## 关键实现

- 容器（L3-L6）：`final class` + 私有构造，无状态。
- `ReservationNotFoundException`（L8-L12）：继承 `RuntimeException`，message 由调用方给出，用于按预留号/id 查不到 `Reservation`。
- `QuotaValidationException`（L14-L18）：继承 `RuntimeException`，message 由调用方给出，用于预留参数（额度、会话、jobType、幂等键等）不合规。
- 两者均无错误码、无字段、无重载构造。

## 依赖与契约

仅依赖 JDK。与 `Reservation`（`qt_reservations` 读模型）配合：预留记录的查不到与参数校验失败分别由这两个类型表达。在 `core.web.ApiExceptionHandler` 中，前者通常映射为 404，后者映射为 `VALIDATION_FAILED`（422/400），映射关系不在本文件维护。

## 风险与边界

- 参数不合法统一用一个类型表达，无法区分"额度为负""会话缺失""幂等键冲突"等具体原因。
- message 自由拼装，可能泄露内部 id 或数据统计信息。
- 无错误码字段，HTTP 状态完全外置。
- 未发现显式风险。
