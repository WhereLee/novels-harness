# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/web/ApiExceptionHandler.java

- sha256: 2dca696a0bf44a4ab5574f80e9116eda38560f3316d6176d62e3f5a8a778af92
- category: code
- loc: 213
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

核心服务的全局 REST 异常翻译层：把账户、目录、订单、支付、钱包、秒杀、额度等模块的领域异常映射为固定的 HTTP 状态与 `ApiError` 错误体（code/message/detail/request_id），并兜底所有未捕获异常。

## 关键实现

- 账户类（L28-L58）：用户名冲突 409 `USERNAME_TAKEN`、认证失败 401 `AUTH_FAILED`、刷新令牌复用 401 `TOKEN_REUSE`、弱口令 422 `VALIDATION_FAILED`、注册关闭 403 `REGISTRATION_CLOSED`。
- 目录类（L60-L89）：书不存在 404、上传非法 400、文件过大 413 `UPLOAD_TOO_LARGE`、商品/会话冲突 409 `STATE_CONFLICT`。
- 参数校验（L91-L99）：`MethodArgumentNotValidException` 取首个字段错误拼 detail，返回 422。
- 订单/支付合并处理（L107-L113）：订单状态冲突、商品不可用、支付冲突、退款不允许统一 409。
- 钱包类（L115-L133）：额度不足 402 `INSUFFICIENT_CREDITS`、lot 已消费/可用不足 409。
- 秒杀类（L148-L180）：活动不存在 404、未开始 409、售罄与限购 429、参数非法 422。
- 额度类（L182-L193）：预留不存在 404、校验失败 422。
- 兜底（L195-L201）：`Exception` 记 error 日志后返回 500 `INTERNAL`，不泄漏堆栈。
- `requestId`（L209-L212）：优先 `X-Request-Id` 头，缺失生成 UUID；所有 handler 经 `error()`（L203-L207）统一构造。

## 依赖与契约

依赖各模块异常类（AccountExceptions、CatalogExceptions、OrderExceptions、PaymentExceptions、WalletExceptions、FlashSaleExceptions、QuotaExceptions）与 `com.btxt.foundation.common.ApiError`/`ErrorCode`。契约：响应体字段固定为 code/message/detail/request_id，状态码与错误码一一对应上表。

## 风险与边界

- `IllegalArgumentException` 统一 400（L135-L139），业务层若用它表达内部不一致会被误判为客户端错误。
- 兜底 handler 捕获 `Exception`（L195），会一并掩盖编程错误，仅剩日志可见。
- 秒杀售罄/限购使用 429（L161-L173），与限流语义复用同一状态码，客户端需依赖 code 区分。
