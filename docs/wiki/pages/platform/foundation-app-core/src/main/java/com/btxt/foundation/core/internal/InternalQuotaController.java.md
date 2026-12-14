# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/internal/InternalQuotaController.java

- sha256: 92e45846bbb86d1a7b60c1fc64264c5a94931dd8419bc75c1c7092c0936d4942
- category: code
- loc: 79
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度模块的内部 HTTP 接口（`/internal/quota`）：供 Python 侧调用预留（V2-D09 起可带 provider/model 与 token 估算）、释放与用量上报；请求/响应记录使用 snake_case 字段，鉴权由 `/internal/**` 的 HMAC 过滤器承担。

## 关键实现

- `reserve`（L23-L35）：`POST /internal/quota/reservations`，透传 user_id/session_id/client_message_id/job_type 与可选 `estimate_credits`，V2-D09 新增可选 `provider`/`model`/`prompt_tokens`/`max_output_tokens`；L25 注释说明 Jackson 3 对 record 缺省 primitive 传 null 且默认拒映射，可选数值字段用包装类型 `Long`，缺失按 0 处理（L26-L28）；调 `QuotaService.reserve` 的 token 估算重载，返回预约号、预留额度、到期时间并回显 provider/model/prompt_tokens/max_output_tokens（L32-L34）。
- `release`（L37-L41）：`POST /internal/quota/reservations/{no}/release`，返回预约号与最新状态。
- `reportUsage`（L43-L54）：`POST /internal/quota/usages`，把请求体组装成 `UsageCommand`（V2-D09 起含 `provider`/`model` 供模型差异化计价），outcome 空值转空串并统一大写（L46），调用 `QuotaService.settle` 返回结算结果（status/actual_credits/unbilled_credits/charged，L52-L53）。
- 记录定义（L56-L78）：`ReserveRequest`、`ReserveResponse`、`ReleaseResponse`、`UsageRequest`、`SettleResponse`，字段名即 JSON 键。

## 依赖与契约

依赖 `QuotaService`（reserve token 重载/release/settle）与 `Reservation` 领域对象。调用契约：字段名固定 snake_case；`usages` 响应的 `unbilled_credits`/`charged` 是软预付结算新契约——Python 侧据 `charged=false`/unbilled>0 判断余额不足部分未扣；缺省 outcome 归一为空串后由服务层按非法 outcome 拒绝（见 QuotaService.validate）。鉴权与防重放依赖 `InternalHmacFilter`。

## 风险与边界

- 请求记录未加 Jakarta 校验注解（L56-L78），空值/负数校验完全落在 `QuotaService` 内；包装类型字段的 null→0 转换发生在控制器（L26-L28），服务层收到的一律是 0。
- `occurred_at` 由调用方提供（L73），可回填历史时间写入用量表，未见过期限制。
- `reserve` 的 token 估算仅决定冻结额度，实际扣费以结算时 `actualCredits` 为准，调用方无法通过虚报 token 低估预留（预留多冻结少结算，差额自动释放）。
- 本控制器不做用户身份校验，user_id 直接取自请求体，信任内部签名调用方。
