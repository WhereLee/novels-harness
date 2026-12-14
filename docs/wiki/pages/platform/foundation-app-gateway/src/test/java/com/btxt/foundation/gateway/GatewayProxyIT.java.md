# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayProxyIT.java

- sha256: d3e19af6edff9a7f562707a3e4b3476febfcde99a495c47512c37efaee07ce16
- category: test
- loc: 569
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关端到端契约（随机端口起真服务）：JWT 鉴权、禁用路由、Python 与 commerce 双上游转发、内部 HMAC 签名、会话/书归属校验与失败补偿、remote.mux WebSocket 隧道与一次性 ticket。上游全部为本进程内 `com.sun.net.httpserver` 桩，在静态块中创建并启动（L59-L148）。

## 关键实现

- `gatewayContracts`（L186-L245）：匿名 GET 得 401 且体含 `UNAUTHORIZED`；带 JWT 转发后 Python 桩回声 Authorization、`hasContext`、`hasContextSig`、`signed:true`；query 原样保留（L200-L203）；`/api/%65ncoded` 证明签名按解码路径（L206-L208）；上游 500/404 映射为 `INTERNAL`/`NOT_FOUND` 并保留 detail；`/api/books` POST 得 410 `USE_COMMERCE_UPLOAD` 且 `BANNED_HITS` 仍为 0（负控制：桩未被打到，L219-L226）；`/commerce/orders` 保留 `Idempotency-Key`；`/api/auth/login` 免鉴权。
- `ownershipGuardsAndSessionLinkage`（L247-L306）：owner 对 events、books/7/pages、journal 均 200，stranger 均 404；book 8 属他人 404；创建会话时 core 收到 `session_id/book_id/user_id` 且内部签名未被标记失败（L269-L273）；`REGISTER_FAILS=true` 时返回 503 且触发对 Python 的 DELETE 补偿（`PYTHON_SESSION_DELETES>=1`，L291-L298）；尾斜杠变体 `/api/books/7/replace/` 同样 410（L300-L305）。
- `muxTunnel`（L308-L366）：缺失 ticket 握手 401；有效 ticket 发 open 帧后收到 `type=end` 回声；校验握手头时间戳/nonce/签名、`X-Btxt-Context` 的 HMAC 与 base64 载荷 `sub=42`、`exp` 距今不超过 61 秒（L324-L343）；`S1_OWNED` 翻转后 open 触发 1008 关闭；已消费 ticket 再握手 401；他人申请 ticket 404；sessionId 不匹配 1008。
- 断言辅助：`jwt`（L422-L435）手写 HS256；`verifyIncoming`（L437-L448）以解码 path + 原始 query 验签；`internalSessionOwners`/`internalBooks`（L458-L508）验签失败时把 `INTERNAL_SIGNATURE_OK` 置 false；`QueueListener`（L542-L568）用 BlockingQueue 收敛异步消息与关闭码，onError 记 -1。

## 依赖与契约

`@SpringBootTest(RANDOM_PORT)`（L40）+ `@DynamicPropertySource`（L150-L160）注入 `btxt.security.jwt-secret`、`btxt.gateway.context-secret`、`btxt.gateway.python-base-url`、`btxt.gateway.python-ws-base-url`、`btxt.gateway.commerce-base-url`。WS 上游由 `MuxStubServer.start`（L146-L147）另起独立 Spring 上下文。静态块先设 `jdk.httpclient.allowRestrictedHeaders=upgrade`（L60）否则无法发 WebSocket。不依赖 MySQL/Redis 容器，`@AfterAll` 停桩（L162-L170）。

## 风险与边界

- 断言几乎全是 `body.contains(...)` 字符串匹配，响应多字段或换序不会失败。
- `muxTunnel` 用正则抽 `exp`（L342），context 载荷结构变化会抛异常而非给出可读失败。
- 只覆盖 happy path 与少量反例，未覆盖 Python 连接拒绝、超时、ticket 自然过期窗口。
- `@BeforeEach`（L172-L179）未重置 `WS_HANDSHAKE_HEADERS` 与 `BANNED_HITS`，跨方法残留依赖执行顺序。
