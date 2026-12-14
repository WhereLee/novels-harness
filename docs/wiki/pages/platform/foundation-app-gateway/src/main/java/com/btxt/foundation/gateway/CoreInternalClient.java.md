# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/CoreInternalClient.java

- sha256: cb6d838a9b4b6511f59f6799a5e45cbaf71f0d58f779415eabbb2075d3e0cc4f
- category: code
- loc: 124
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

commerce-core 内部接口的 HMAC 客户端：查询会话归属、查询书籍归属、登记会话归属、移除会话归属；所有调用带时间戳/nonce/签名三头，非 2xx 或 IO 异常统一抛 `CoreUnavailableException` 供网关映射 503。

## 关键实现

- 头常量（L24-L26）：与核心侧 `InternalHmacFilter` 同名 `X-Bookfriend-*` 三头。
- 构造器（L35-L45）：baseUrl 去尾斜杠；prod 下密钥占位值抛 `InternalSecrets.prodGuardFailure()`（L42-L44）。
- `sessionOwner`（L47-L52）：`GET /internal/session-owners/{id}`，解析 owned/user_id/book_id（缺失字段为 null）。
- `bookOwner`（L54-L58）：`GET /internal/books/{id}`，解析 exists/owner_user_id。
- `registerSession`（L60-L66）：`POST /internal/session-owners`，JSON 体为 snake_case 的 session_id/book_id/user_id。
- `removeSession`（L68-L70）：`DELETE /internal/session-owners/{id}?user_id=...`，userId 走 query。
- `call`（L72-L103）：secret 为空直接抛不可用（L73-L75）；对 pathAndQuery 签名（L79）；5 秒超时（L81）；非 2xx 抛「返回 N」（L92-L94）；空响应体返回空对象节点（L95-L96）；IOException/InterruptedException 转为不可用异常（L97-L102）。
- 记录与异常（L113-L123）：`SessionOwner`、`BookOwner`、`CoreUnavailableException`。

## 依赖与契约

依赖 `HmacSigner.sign`、tools-jackson `JsonMapper`、JDK `HttpClient`。配置键 `btxt.gateway.commerce-base-url`（L37）、`btxt.gateway.context-secret`（L38）。契约：签名目标为 path+query 原文，body 为发送字节，与核心侧过滤器校验口径一致。

## 风险与边界

- 密钥缺失时抛的是 `CoreUnavailableException`（L73-L75），调用方会当作 503 处理而非配置错误。
- 所有请求固定 5 秒超时且同步阻塞（L81、L90），归属查询处于用户请求关键路径。
- 非 2xx 一律折叠为不可用，无法区分 404 与后端故障；区分逻辑在上游接口返回值中（owned/exists 字段）。
