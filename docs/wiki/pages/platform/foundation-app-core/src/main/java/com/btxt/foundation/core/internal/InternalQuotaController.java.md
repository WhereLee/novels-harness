# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/internal/InternalQuotaController.java

- sha256: 725ff72e6a7c7cceeef0870f400189feac28d25631e3e326b8b8b809da0cf2c5
- category: code
- loc: 70
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度模块的内部 HTTP 接口（`/internal/quota`）：供 Python 侧调用预留、释放与用量上报；请求/响应记录使用 snake_case 字段，鉴权由 `/internal/**` 的 HMAC 过滤器承担。

## 关键实现

- `reserve`（L23-L29）：`POST /internal/quota/reservations`，透传 user_id/session_id/client_message_id/job_type/estimate_credits 给 `QuotaService.reserve`，返回预约号、预留额度与到期时间。
- `release`（L31-L35）：`POST /internal/quota/reservations/{no}/release`，返回预约号与最新状态。
- `reportUsage`（L37-L47）：`POST /internal/quota/usages`，把请求体组装成 `UsageCommand`，outcome 空值转空串并统一大写（L40-L41），调用 `QuotaService.settle` 返回结算结果（status/actual/unbilled/charged）。
- 记录定义（L49-L69）：`ReserveRequest`、`ReserveResponse`、`ReleaseResponse`、`UsageRequest`、`SettleResponse`，字段名即 JSON 键。

## 依赖与契约

依赖 `QuotaService`（reserve/release/settle）与 `Reservation` 领域对象。调用契约：字段名固定 snake_case；缺省 outcome 归一为空串后由服务层按非法 outcome 拒绝（见 QuotaService.validate）。鉴权与防重放依赖 `InternalHmacFilter`。

## 风险与边界

- 请求记录未加 Jakarta 校验注解（L49-L69），空值/负数校验完全落在 `QuotaService` 内。
- `occurred_at` 由调用方提供（L63），可回填历史时间写入用量表，未见过期限制。
- 本控制器不做用户身份校验，user_id 直接取自请求体，信任内部签名调用方。
