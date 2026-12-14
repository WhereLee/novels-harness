# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/internal/InternalHmacFilterProfileTest.java

- sha256: 6383506a73c5c8aaeced5861de0123d82dc2f293cc600b4513b536fa23bb03c9
- category: test
- loc: 106
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

契约 §10 的内部过滤器 profile 语义：dev 本地直通仅限 `local` profile；非 local 且未配置密钥时 `/internal/**` 一律 401（fail-closed）；prod 守卫拒绝公开 dev 占位值（L14-L18 类注释）。

## 关键实现

- 观测手段 `passes(env, secret)`（L34-L39）：构造 `InternalHmacFilter`，用 `MockHttpServletRequest` + `MockFilterChain` 直接 `doFilter`，以 `chain.getRequest() != null` 判定是否放行，不经 MVC。
- 直通与拒绝：local + 空密钥放行（L41-L44）；默认 profile + 空密钥得 401，体含 `UNAUTHORIZED`、`local profile` 与 `X-Request-Id` 值 `g0j-core-test`（L46-L58，证明错误体带请求号）；`dev` 与 `staging` + 空密钥均拒绝（L60-L64）。
- 范围控制：空密钥下 `/api/catalog/books` 仍放行，证明 fail-closed 只针对 `/internal/`（L66-L74）。
- 非 prod 占位值语义：`dev` 下密钥 `dev-secret` 不放行（L76-L80）；`dev` 下 `DEV-SECRET`、`local` 下 `Change-Me` 同样不放行，即"构造不抛但按已配置密钥验签"（L82-L87，注释标注 G0-O）。
- prod 参数化拒绝（L89-L97）：`""`、空白、`dev-secret`、`change-me`、`dev-only-local-*` 及其大小写变体共 9 例，构造抛 `IllegalStateException` 且消息含 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 与 `dev-secret`；prod 强密钥不抛（L99-L105）。

## 依赖与契约

不启 Spring 上下文、不连库；依赖 `InternalHmacFilter(String secret, Environment)` 构造与 Spring Test 的 `MockEnvironment`/`MockFilterChain`/`MockHttpServletRequest`。被验证的配置键为 `btxt.internal.secret`（由 `@SpringBootTest` 环境注入后的值），请求头常量 `X-Request-Id` 参与错误体回显。

## 风险与边界

- `passes()` 只判 `chain.getRequest()!=null`，若过滤器改为"放行但改写请求"仍会误判通过。
- 空密钥 401 体断言的是中文片段 `local profile`，文案改动即失败。
- 只覆盖 GET 与单个 `/internal/books/7` 路径，未覆盖 POST 带 body 的验签差异。
- prod 拒绝矩阵未包含 `null` 密钥，`null` 分支在本文件未被断言。
