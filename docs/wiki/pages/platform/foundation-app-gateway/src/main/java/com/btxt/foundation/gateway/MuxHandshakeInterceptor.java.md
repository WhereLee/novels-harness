# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/MuxHandshakeInterceptor.java

- sha256: 888804b472535ef1878eed836fbc9bd00032cad78137f6fa8d66c92862c20ec8
- category: code
- loc: 46
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

WebSocket 握手拦截器（L11 注释：校验一次性 ticket）。在 `beforeHandshake` 阶段只接受形如 `ticket=<value>` 的原始查询串，向 `WsTicketService` 兑换票据，成功后把用户与会话标识写入握手属性供上层处理器使用。

## 关键实现

- `ATTR_USER_ID`/`ATTR_SESSION_ID`（L15-L16）：握手属性键常量 `btxt.userId`、`btxt.sessionId`，包级可见。
- `MuxHandshakeInterceptor(WsTicketService)`（L20-L22）：构造注入票据服务，无其他配置项。
- `beforeHandshake`（L24-L40）：`getRawQuery()` 为 null、不以 `ticket=` 开头或含 `&` 一律 `401 UNAUTHORIZED` 返回 false（L27-L31）。
- 票据兑换（L32）：`consume(query.substring("ticket=".length()))` 一次性消费；返回 null 同样 401（L33-L36）。
- 成功路径（L37-L39）：写入 `userId`、`sessionId` 到 attributes 后返回 true，放行握手。
- `afterHandshake`（L42-L45）：空实现，不记录失败原因。

## 依赖与契约

实现 Spring `HandshakeInterceptor` 并以 `@Component` 注册（L12-L13）；由 `GatewayWebSocketConfig.muxHandlerMapping` 挂到 `/api/remote.mux` 的握手链上（同包配置类，L23）。依赖同包 `WsTicketService` 及其 `Ticket(userId, sessionId, ...)` 记录（其定义在另一文件）。属性键契约与 `MuxProxyHandler` 读取侧共享，改名会同时影响两侧。

## 风险与边界

- 只按字符串前缀判断，`ticket=` 后为空串时仍会调用 `consume("")`，本文件不校验非空，是否拒绝取决于票据服务。
- 查询串要求"恰好"是 `ticket=` 单参数（含 `&` 即拒绝），因此任何附加参数（如 `v=1`）都会 401，属于硬约束而非告警。
- 未对原始查询串做 URL 解码，`%` 编码值原样交给票据服务，编码差异可能导致兑换失败。
- 失败统一 401，无诊断日志，握手失败原因在本类不可观测。
