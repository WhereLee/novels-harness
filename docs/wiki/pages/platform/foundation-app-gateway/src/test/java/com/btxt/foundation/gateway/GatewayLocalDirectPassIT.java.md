# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayLocalDirectPassIT.java

- sha256: 046f4d4fa1500c4ee986bb82190795266d58962cefe4139b5e357329cf889d5c
- category: test
- loc: 109
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

G0-J / A-B4 的正控制：`@ActiveProfiles("local")` 且未配置内部密钥时，网关按契约 §10 允许 dev 本地直通，把请求无签名转发给 Python；与 `GatewayPythonForwardBlockedIT` 的 fail-closed 行为成对（L27-L30 类注释）。

## 关键实现

- Python 桩（L40-L52）：`/api/harness/ping` 记录收到的 `X-Bookfriend-Signature` 与 `X-Btxt-Context`，响应体里回报 `signed` 是否为非 null。
- `localProfileWithBlankSecretForwardsWithoutSignature`（L72-L84）：带 JWT 的 GET 得 200；响应体含 `"signed":false`；并且 `LAST_SIGNATURE` 与 `LAST_CONTEXT` 均为 null——两条独立断言证明直通既不签名也不伪造上下文头，避免"只验响应体被桩自证"的空转。
- `jwt()`（L86-L99）手写 HS256 令牌，载荷含 `roles:["USER"]` 与 300 秒过期。

## 依赖与契约

`@SpringBootTest(RANDOM_PORT)` + `@ActiveProfiles("local")`（L31-L32），真实 HTTP 栈与 `java.net.http.HttpClient`。`@DynamicPropertySource`（L54-L60）把 `btxt.gateway.context-secret` 显式置空，并注入 `btxt.security.jwt-secret`、`btxt.gateway.python-base-url`；未配置 `commerce-base-url`，本类也不触达 commerce。`@AfterAll` 停桩（L62-L65）。

## 风险与边界

- 只覆盖一条路径（`/api/harness/ping`）的直通，未覆盖 POST/带 query/需要归属校验的路径在 local 下的行为。
- 直通判定依赖 secret 为空字符串这一具体形态；未覆盖 local 下已配置密钥（应改为签名转发）的分支。
- 未配置 commerce 上游，若被测路径误路由到 commerce 会以连接失败暴露，但错误信息不具指向性。
- 静态桩与静态引用使该用例不可并行执行同一 JVM 内的多个网关测试类。
