# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayEncodedPathIT.java

- sha256: 3874078c1350e70f7f534f77a40df320584b2f97982a07eb0b7fd97480c5a191
- category: test
- loc: 187
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

B2 越权回归：网关的路由与归属判定必须使用解码后的路径。若按原始 URI 判定，编码数字（`%37`）或编码 sessionId（`%61bc`）会落入兜底转发分支、绕过 owner 校验直通 Python。本类用计数桩证明 core 归属查询按解码值发出、Python 收到 0 次请求（L32-L36 类注释）。

## 关键实现

- 桩布置（L48-L71）：`PYTHON` 挂 `/api/` 兜底并累加 `PYTHON_HITS`，命中即返回 `UNEXPECTED_PYTHON_HIT`；`CORE` 对 `/internal/books` 一律 404（制造 `CoreUnavailableException` → 网关 503，用以证明查询确实发出）、对 `/internal/session-owners` 返回 `owned:false`。
- `encodedBookIdStillTriggersOwnershipCheck`（L101-L110）：字面量与 `%37` 两种写法都返回 503，且 `/internal/books/7` 命中 2 次，`PYTHON_HITS=0`，内部签名校验未被标记失败。
- `encodedSessionIdStillTriggersOwnershipCheck`（L112-L121）：`/api/harness/sessions/%61bc` 得 404 且体含 `NOT_FOUND`，`/internal/session-owners/abc` 命中 1 次，Python 0 次。
- `encodedNonOwnedBookRouteStillTriggersOwnershipCheck`（L123-L129）：`/api/books/%37` 得 503、core 命中 1 次、Python 0 次。
- 观测设施：`hit()`（L136-L152）以 `getPath()`（解码后）为键累加 `CORE_HITS`，同时用 rawPath+原始 query 验 `HmacSigner.verify`，失败置 `INTERNAL_SIGNATURE_OK=false`；`hits()`（L131-L134）缺省返回 0；`@BeforeEach`（L89-L94）清计数与标记。

## 依赖与契约

`@SpringBootTest(RANDOM_PORT)`（L37）真实 HTTP 栈，`HttpClient` 直接发原始编码 URI（避免客户端二次编码）。`@DynamicPropertySource`（L73-L81）注入 `btxt.security.jwt-secret`、`btxt.gateway.context-secret`、`python-base-url`、`commerce-base-url`（此处指向 CORE 桩）。`jwt()`（L165-L178）手写 HS256 令牌。不依赖数据库与容器。

## 风险与边界

- 归属查询"失败也不得直通"依赖 core 侧返回 404 触发 503 的映射，若映射改 500/502 断言即碎。
- 只覆盖 `%37`、`%61` 两类单字符编码，未覆盖双重编码、矩阵参数、大小写十六进制等变体。
- `INTERNAL_SIGNATURE_OK` 只在两处用例中被查询，其余用例即使验签失败也不会单独断言。
- `CORE_HITS` 为静态并跨用例共享，若新增用例忘记清理会互相污染（当前靠 `@BeforeEach` 兜住）。
