# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/WsTicketController.java

- sha256: cf94f9dd4ed20d3aaa6dd86d9a21ed8a68fd9bde939d8af0b0f9e0c869b649dc
- category: code
- loc: 62
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

WS ticket 签发端点 `POST /api/ws-tickets`：要求已认证 JWT 与 session_id，校验会话归属后签发一次性 ticket 并返回 ticket 与生效秒数；归属服务不可用映射 503。

## 关键实现

- 身份解析（L29-L33）：`jwt.getSubject()` 解析 long，失败返回 401 `UNAUTHORIZED`。
- 参数校验（L34-L37）：`session_id` 为空返回 422 `VALIDATION_FAILED`；请求体可省略（`required=false`，L24）。
- 归属校验（L38-L42）：`core.sessionOwner(sessionId)` 必须 owned 且 userId 匹配，否则 404 `NOT_FOUND`（不区分不存在与无权限）。
- 签发（L43-L47）：`tickets.issue(userId, sessionId)`，响应体手工拼 `{"ticket":...,"expires_in":ttlSeconds}`。
- 异常处理（L48-L50）：`CoreUnavailableException` → 503 `UNAVAILABLE`。
- `error`（L53-L58）：经 `GatewayErrors.body` 生成统一错误体，显式 UTF-8。

## 依赖与契约

依赖 `CoreInternalClient.sessionOwner`、`WsTicketService.issue/ttlSeconds`、`GatewaySecurityConfig.requestId`、`GatewayErrors`。契约：ticket 与 user+session 绑定、一次性消费，TTL 由 `btxt.gateway.ws-ticket-ttl-seconds` 控制（见 WsTicketService L22-L24）。

## 风险与边界

- ticket 存于单实例内存（WsTicketService），多实例网关需会话粘滞或共享存储，本文件无跨实例方案。
- 归属查询同步阻塞（5 秒超时见 CoreInternalClient），失败即 503，属可用性单点。
- 响应为手拼 JSON（L44-L45），ticket 为 Base64URL 字符集，转义风险低但非序列化器输出。
