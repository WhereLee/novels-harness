# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/WsTicketServiceTest.java

- sha256: 93989badd5b8ecd9fcc3f9f18075d743a128344b6a4804098c7d51edaeac30a9
- category: test
- loc: 29
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

WebSocket 一次性 ticket 服务的两条核心性质：ticket 只能消费一次且携带签发时的 userId/sessionId 绑定；ticket 超过 TTL 后不可消费。纯单测，无 Spring 上下文。

## 关键实现

- `ticketIsOneTimeAndBound`（L11-L20）：`new WsTicketService(60)`（TTL 60）签发 `issue(42,"s1")`；首次 `consume` 返回非 null 且 `userId()==42`、`sessionId()=="s1"`（L16-L18）；再次 `consume` 同一 ticket 返回 null（L19），证明消费即删除/失效。
- `ticketExpires`（L22-L28）：TTL 设为 1（秒），签发后 `Thread.sleep(1200)`，`consume` 返回 null；说明过期由时间比较决定而非仅靠一次性删除。
- 断言全部用 `assertNotNull/assertEquals/assertNull`，不涉及网络与容器。

## 依赖与契约

依赖 `WsTicketService(int ttlSeconds)` 构造、`issue(long userId, String sessionId)` 返回 String、`consume(String)` 返回内部 `Ticket` 记录（含 `userId()`、`sessionId()` 访问器）。与网关 `muxTunnel` 的端到端用例互补：本文件锁定服务语义，端到端用例锁定 ticket 在 `/api/ws-tickets` 与 `/api/remote.mux` 之间的可用性。

## 风险与边界

- `Thread.sleep(1200)` 依赖挂钟进度，TTL=1 秒的边界极窄，高负载机器上可能因时钟粒度或调度延迟产生不稳定；同时未测试 1 秒内仍有效的边界。
- 未覆盖并发 `consume`（同 ticket 被两个线程同时消费只能一个成功）这一关键性质。
- 未验证 ticket 与用户/会话不匹配时的校验逻辑（该逻辑在网关 handle 层，本文件未涉及）。
- 无清理/容量上限相关断言，ticket 累积行为未覆盖。
