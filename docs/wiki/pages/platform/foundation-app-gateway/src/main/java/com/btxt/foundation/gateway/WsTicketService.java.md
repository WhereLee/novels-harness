# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/WsTicketService.java

- sha256: ae074b26309b30c92027397d58186992c7c2bba1472ced77278537daca22e1a2
- category: code
- loc: 57
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

一次性 WS ticket 服务：为 user+session 生成 24 字节随机 Base64URL ticket，默认 60 秒 TTL，消费即删除，单实例内存表在超过 10000 条时清理过期项。

## 关键实现

- 配置（L22-L24）：`btxt.gateway.ws-ticket-ttl-seconds` 默认 60 构造 TTL；`ttlSeconds`（L26-L28）供签发接口回显。
- `issue`（L30-L37）：先 `purge`（L31），`SecureRandom` 取 24 字节（L32-L34）编码后写入 `Ticket(userId, sessionId, now+ttl)`。
- `consume`（L39-L45）：`remove` 保证一次性；不存在或 `now > expiresAt` 返回 null（过期项顺带被移除）。
- `purge`（L47-L53）：仅在表大小达到 `MAX_ENTRIES`（10000，L16）时清理所有已过期条目，防止无限增长。
- `Ticket` 记录（L55-L56）：userId/sessionId/expiresAt。

## 依赖与契约

被 `WsTicketController.issue` 调用；消费方应为 mux 握手拦截器（`MuxHandshakeInterceptor`，本文件未见调用）。契约：ticket 与 user+session 绑定、一次性、TTL 由配置控制；类注释明确与 nonce 去重同为单实例内存边界（L12）。

## 风险与边界

- 内存表不跨实例共享（L19），多副本网关需粘滞路由，否则他实例 consume 失败。
- `purge` 只在容量阈值触发（L48-L50），低速场景下过期条目滞留内存直至阈值或消费删除。
- `consume` 与 `issue` 之间无时钟注入，直接使用 `Instant.now()`，测试可控性有限。
