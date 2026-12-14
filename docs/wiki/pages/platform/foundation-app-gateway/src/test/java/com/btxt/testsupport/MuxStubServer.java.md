# platform/foundation-app-gateway/src/test/java/com/btxt/testsupport/MuxStubServer.java

- sha256: a15476f3fa4d1d46fd5983a475eb243180fc8442920395aefd8dd690227f56b0
- category: test
- loc: 151
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

测试辅助组件（非可运行测试）：启动一个独立的 Spring Boot 内嵌 WebSocket 上游桩，端点 `/api/remote.mux`，握手时校验网关内部签名与上下文签名并记录全部握手头，连上后把收到的文本帧包装成 `{"type":"end","echo":...}` 回显。位于 gateway 组件扫描范围之外，避免被 `@SpringBootTest` 误加载（L30-L33）。

## 关键实现

- `start(...)`（L39-L49）：用 `SpringApplicationBuilder(Config.class)` 启动，通过 initializer 把 `HeadersRef`（持有 `AtomicReference<Map<String,List<String>>>` 与 secret）注册为单例 `headersRef` 供 `Config` 构造注入；命令行固定 `--server.port=0`、`--spring.main.web-application-type=servlet`、关闭 banner 与 JMX、`--logging.level.root=WARN`。
- `port(...)`（L51-L53）：从 `WebServerApplicationContext.getWebServer().getPort()` 取随机端口。
- `Config`（L65-L91）：`@EnableAutoConfiguration(exclude = DataSourceAutoConfiguration.class)` 保证不因缺数据源启动失败；`@EnableWebSocket` + `registerWebSocketHandlers` 注册 `EchoHandler` 到 `/api/remote.mux`，挂 `HeaderCaptureInterceptor`，`setAllowedOrigins("*")`；`stubChain` 关闭 csrf 并 permitAll，避免安全默认值拦截握手。
- `EchoHandler`（L93-L99）：`handleTextMessage` 直接回 `{"type":"end","echo":<原负载>}`。
- `HeaderCaptureInterceptor.beforeHandshake`（L111-L136）：把请求头深拷贝进 `AtomicReference`；缺 `X-Bookfriend-Timestamp/Nonce/Signature` 或不满足 `HmacSigner.verify(secret,"GET","/api/remote.mux",ts,nonce,new byte[0],sig)` 则置 401 返回 false；再要求 `X-Btxt-Context-Signature` 等于 `HmacSigner.hmacHex(secret, context 字节)`，否则 401。`first()`（L138-L144）大小写不敏感取首值。

## 依赖与契约

被 `GatewayProxyIT` 引用（`MuxStubServer.start` / `MuxStubServer.port`）。依赖 Spring WebSocket 与 Spring Security 测试类路径；`@Configuration` 为非 public 静态内部类，只能通过 `start()` 引导。验签目标固定为签名原文 `GET\n/api/remote.mux\n<ts>\n<nonce>\n<sha256(body)>` 语义，即网关必须以该目标签发。

## 风险与边界

- 验签把 target 硬编码为 `/api/remote.mux`，若网关改带 query（如 `?generation=1`）握手即 401，需同步改桩。
- 回显固定 `type=end`，无法模拟分片、二进制帧、慢速上游或异常关闭。
- `headersRef` 以字符串 bean 名注册，重命名或注入方式变化会在启动期失败而非编译期。
- 每次 `start()` 都新起一个完整 Spring 上下文，未提供复用/关闭的便捷封装，调用方需自行 `close()`。
