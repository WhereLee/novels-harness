# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayPythonForwardBlockedIT.java

- sha256: 1b11627bdddd447a956dc3f1169e0873044fd515479a74892151d575e58bb8ce
- category: test
- loc: 168
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

G0-J / A-B4 的 fail-closed 侧证明：非 local profile 且内部密钥为空时，网关禁止对 Python `/api/**` 做无签名转发，一律 503 + 统一错误体；同时 `/commerce/**` 与匿名 `/api/auth/**` 不受该缺失影响（L26-L29 类注释）。

## 关键实现

- 桩布置（L38-L56）：`PYTHON` 对 `/api/` 兜底计数并返回 `UNEXPECTED_UPSTREAM`；`COMMERCE` 提供 `/api/orders`（回声 path 与 `Idempotency-Key`）与 `/api/auth/login`（返回 `stub-token`）。
- `pythonForwardsAreBlockedWith503AndUnifiedErrorBody`（L80-L100）：对 ping、sessions/{id}/events、sessions/{id}/journal、books/{id}/pages 的 GET，以及创建/删除会话的 POST/DELETE 共 6 条路径逐一断言被拦截；末行 `assertEquals(before, PYTHON_HITS.get())` 证明上游一次都没被打到。
- `assertBlocked`（L123-L128）：状态 503、体含 `code=UNAVAILABLE`、含提示文本 `local profile`、含 `request_id`，即统一错误体三要素。
- `commerceAndAnonymousAuthAreNotBlocked`（L102-L121）：带 JWT 的 `/commerce/orders` 得 200 且保留幂等键；无 Authorization 的 `/api/auth/login` 得 200 且体含 `stub-token`。

## 依赖与契约

`@SpringBootTest(RANDOM_PORT)`（L30）+ 真实 `java.net.http.HttpClient`。`@DynamicPropertySource`（L58-L67）显式把 `btxt.gateway.context-secret` 置为 `""` 模拟未配置 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 的非 local 部署（L61-L62 注释），并注入 `btxt.security.jwt-secret`、`python-base-url`、`commerce-base-url`。`jwt()`（L145-L158）手写 HS256。不依赖 MySQL/Redis 与容器。

## 风险与边界

- 与 `GatewayLocalDirectPassIT` 成对：本类只能证明非 local 下空密钥被拒，local 直通的正控制不在本文件内。
- 仅断言响应体包含提示片段 `local profile`，该文案变更会导致失败。
- 未断言 503 时是否还返回 `Retry-After` 或具体错误码枚举值，除 `UNAVAILABLE` 之外的细节未覆盖。
- 测试默认激活 profile 取决于测试类路径配置，若默认 profile 被改为 `local`，本类的前提失效。
