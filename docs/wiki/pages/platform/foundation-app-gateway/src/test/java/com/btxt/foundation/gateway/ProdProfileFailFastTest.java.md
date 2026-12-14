# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/ProdProfileFailFastTest.java

- sha256: f5cf914a92525ba3a3dc0988e6045c667dd2554110f2ca8ac4e4cba5e96bfc07
- category: test
- loc: 203
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

验证契约 §10：prod profile 下网关 JWT 密钥与内部签发密钥缺失、为空白或为公开 dev 占位值时启动即失败；非 prod 保持原有宽松行为。全类为纯单测，不启容器、不连库（L14-L18 注释明确"负控制用轻量 ApplicationContextRunner（不依赖 MySQL）"）。

## 关键实现

- `prodRunner()`（L24-L27）：`ApplicationContextRunner` + initializer 激活 `prod`。
- 上下文级负控制：dev 默认 JWT → `hasFailed()`，异常根因 `IllegalStateException` 且消息含 `BTXT_JWT_SECRET`（L29-L42）；CORS origins 为空且 JWT 合法 → 消息含 `allowed-origins`（L44-L57）。
- 占位值参数化（L62-L75）：`dev-secret`、`change-me`、空白、`dev-only-*` 及其大写/前后空格变体共 11 例，直接构造 `GatewaySecurityConfig(prod, secret, PROD_ORIGIN)` 断言消息同时含 `BTXT_JWT_SECRET`、`dev-secret`、`change-me`、`dev-only*`；`null` 密钥单独一例（L77-L84）。
- 正控制：强密钥在 prod 不抛（L86-L92）；非 prod 下 `dev-secret`/`change-me`/`DEV-SECRET`/`Change-Me` 均不抛（L94-L106，注释标注 G0-O 大小写归一化不得误杀）。
- 内部密钥守卫在两个出站组件上各自成立：`CoreInternalClient` 缺 `btxt.gateway.context-secret` 时上下文启动失败（L108-L119）、提供则 `hasSingleBean`（L121-L131）；`MuxProxyHandler` 缺密钥或为 `dev-secret`/`DEV-SECRET` 时构造抛 `IllegalStateException`（L133-L143、L177-L192），提供强密钥则不抛（L145-L154）。
- 非 prod 直通控制：`CoreInternalClient` 在 dev 且密钥为 `""`/`dev-secret`/`DEV-SECRET` 时均可构造（L156-L161、L194-L202）。

## 依赖与契约

依赖网关类 `GatewaySecurityConfig`、`CoreInternalClient`、`MuxProxyHandler` 的构造签名，以及 `GatewaySecurityConfig.DEFAULT_ALLOWED_ORIGINS` 常量（L98）。上下文级用例需 `tools.jackson.JsonMapper` bean（L111、L124 手动注册）。校验的配置键：`btxt.security.jwt-secret`、`btxt.gateway.cors.allowed-origins`、`btxt.gateway.context-secret`。`SimpleMeterRegistry` 供 `MuxProxyHandler` 构造（L140）。

## 风险与边界

- 断言依赖异常消息中文/英文关键字（`BTXT_JWT_SECRET`、`dev-only*`），改文案即碎。
- 参数化用例传入的 `" "` 与 `"   "` 在类名同为占位值分支，`null` 另测，未覆盖仅含制表符等其它空白形态。
- 只断言构造期抛错，未验证真实进程启动时环境变量缺失的端到端失败路径。
- `ProdProfileFailFastTest` 的 CORS 空值用例只断言消息含 `allowed-origins`，未断言具体建议值。
