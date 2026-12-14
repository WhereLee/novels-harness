# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayCorsConfigTest.java

- sha256: fe50374b7c128b929ae1fecb76b5b25162ff44d1aa1546041204fb88cb9c566c
- category: test
- loc: 166
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

针对 `btxt.gateway.cors.allowed-origins` 的配置化行为做纯单测：dev 保留既有 Vite 来源，prod 只接受显式来源且拒绝空值、通配、localhost、回环与各类本机别名（L10 类注释）。

## 关键实现

- 工具：`env(...)`（L16-L20）构造带 profile 的 `MockEnvironment`；所有用例直接 `new GatewaySecurityConfig(env, jwtSecret, originsCsv)` 并断言构造抛错或 `corsConfiguration()` 内容，不启 Spring 上下文。
- dev 默认（L22-L29）：`DEFAULT_ALLOWED_ORIGINS` 解析出且仅解析出 `http://localhost:5173` 与 `http://127.0.0.1:5173`，`allowCredentials` 为真。
- prod 解析（L31-L37）：CSV 带前后空格与多余空白时被 trim 后精确得到两个来源。
- prod 拒绝矩阵：空白（L39-L44）、含 `localhost`（L46-L52）、含 `127.0.0.1`（L54-L60）、`*`（L62-L67）、`0.0.0.0`（L69-L76，注释标注 G0-J/B-OB2）、`[::1]` 与 `::1`（L78-L88）；参数化大小写不敏感拒绝 7 例（L107-L117）；`http://LOCALHOST:5173` 断言消息含 `本机通配地址` 与原文（L119-L126）。
- 合法放行：两个公网域名（L90-L95）、公网 IPv6 `[2001:db8::1]`（L99-L105，说明不再用 `::1` 子串匹配）、`localhost.example.com`（L156-L165 末段）。
- 语义细化（G0-O）：`localhost.` 尾点、`127.0.0.2`、IPv4-mapped `[::ffff:127.0.0.1]` 与 `[::ffff:7f00:1]` 均按本机拒绝（L144-L154）；`http://::1:5173` 与 `localhost:5173` 因解析不出 host 归入"无效 origin"，消息含 `无效 origin`（L128-L140）。

## 依赖与契约

依赖 `GatewaySecurityConfig` 的三参构造（environment、jwt-secret、origins）、`DEFAULT_ALLOWED_ORIGINS` 常量与 `corsConfiguration()` 返回值；prod 用例统一用强密钥绕过 JWT 守卫，避免被 §10 的密钥检查抢先失败。校验的配置键语义为 `btxt.gateway.cors.allowed-origins`（CSV）。未使用容器、端口或数据库。

## 风险与边界

- 多处断言依赖中文错误文案（`本机通配地址`、`无效 origin`、`白名单`），文案调整即全体失败。
- 结论基于 JVM 内 `URI` 解析行为，未覆盖 Punycode、带用户信息（`user@host`）或端口省略等形态。
- 只断言构造与 CORS 对象，不验证真实预检（OPTIONS）响应头。
- `prodRejectsLocalOrInvalidOriginsCaseInsensitively` 只看异常类型与"白名单"关键字，未区分具体拒绝分支。
