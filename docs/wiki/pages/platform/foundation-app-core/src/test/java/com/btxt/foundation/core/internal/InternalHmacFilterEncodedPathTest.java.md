# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/internal/InternalHmacFilterEncodedPathTest.java

- sha256: 0fd9258863dd20128e4a1b7e47953f07ff4b880651af16b52b8fc7fd18492136
- category: test
- loc: 137
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

B1 绕过回归：容器与 Spring MVC 按解码路径路由，若 `InternalHmacFilter.shouldNotFilter` 用原始 URI 判断 `/internal/` 前缀，则 `/%69nternal/ping` 之类编码路径可跳过 HMAC 直达控制器。本类用 standalone MockMvc 复现，并用控制器调用计数证明断言非空转（L23-L27）。

## 关键实现

- `ProbeController`（L33-L46）：`/internal/ping` 累加 `PING_HITS` 返回 `pong`；`/api/catalog/books` 返回空数组，作为"非 internal 路径"对照。
- `rawGet`（L67-L73）：先以字面量 `/internal/ping` 建 `get()` 模板（模板不含 `%`），再在 request post-processor 里 `setRequestURI(rawUri)`，从而真实构造编码 URI。
- `encodedInternalPathsAreIntercepted`（L86-L97）：`/%69nternal/ping` 与 `/inte%72nal/ping` 均得 401、体含 `UNAUTHORIZED`，且 `PING_HITS` 为 0（控制器未被调用）。
- 非空转控制 `encodedPathsReallyRouteToControllerWithoutFilter`（L99-L108）：同一编码请求在无过滤器时得 200 且 `PING_HITS=1`，证明 401 来自过滤器而非容器不认该路径。
- `literalInternalPathWithoutSignatureIsRejected`（L110-L115）：字面量路径无签名同样 401。
- `validSignatureStillPassesAndReachesController`（L117-L123）：`signedGet` 以 target `/internal/ping` 签名后得 200 且命中 1 次。
- `nonInternalPathsAreNotAffected`（L125-L129）：`/api/catalog/books` 不受过滤器影响；`localProfileBlankSecretKeepsDirectPass`（L131-L136）：local profile + 空 secret 时编码路径放行且命中 1 次。

## 依赖与契约

`MockMvcBuilders.standaloneSetup(...).addFilters(filter)`（L59-L65），不启 Spring 上下文、不连库。依赖 `InternalHmacFilter(SECRET, env)` 构造与 `TS_HEADER/NONCE_HEADER/SIG_HEADER` 常量；`signedGet`（L75-L84）用 `HmacSigner.sign` 生成头部，nonce 去横线。`@BeforeEach`（L48-L51）清零计数。

## 风险与边界

- 只覆盖 401 与放行两个方向，未断言过滤器对已签名但 target 不匹配（如带 query）的拒绝行为。
- standalone MockMvc 的 URI 解析与真实 Tomcat 存在差异，属容器语义的模拟近似。
- `PING_HITS` 为静态字段，`encodedInternalPathsAreIntercepted` 循环内不复位（仅依赖方法起始复位），新增断言时需注意顺序。
- 只用 `%69`、`%72` 两个字符级编码，未覆盖 `//internal`、`..;` 等路径归一化变体。
