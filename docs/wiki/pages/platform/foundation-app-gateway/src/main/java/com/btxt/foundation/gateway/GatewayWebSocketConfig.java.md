# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewayWebSocketConfig.java

- sha256: f58f97ede3bc5b1be67e633f6525b6afcd11cf969ea1e99e936c2dd0a1469ef5
- category: code
- loc: 38
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关的 WebSocket 装配：把 `MuxProxyHandler` 包装成 URL 处理器并绑定握手拦截器，挂到 `/api/remote.mux`；同时配置容器级消息缓冲与空闲超时。

## 关键实现

- `MAX_MESSAGE_BYTES`（L16）：`4 * 1024 * 1024`，文本与二进制共用同一上限。
- `muxHandlerMapping`（L19-L28）：`WebSocketHttpRequestHandler(handler, new DefaultHandshakeHandler())`（L21-L22）；握手拦截器列表只含 `MuxHandshakeInterceptor`（L23）。
- 路由（L24-L27）：`SimpleUrlHandlerMapping`，`order = -1`、`urlMap` 仅一项 `/api/remote.mux`。
- 顺序意图（L18 注释）：-1 使握手先于 `@RequestMapping("/api/**")` 的 MVC 处理器匹配。
- `webSocketContainer`（L30-L37）：`maxTextMessageBufferSize`/`maxBinaryMessageBufferSize` 均 4MB（L33-L34），`maxSessionIdleTimeout` 设为 `0L`（L35）。

## 依赖与契约

依赖同包 `MuxProxyHandler`（`AbstractWebSocketHandler` 子类）与 `MuxHandshakeInterceptor`、Spring `ServletServerContainerFactoryBean`。该配置只在 servlet 容器（Tomcat/Jetty）下生效；`0L` 空闲超时的语义由容器解释，通常表示"永不超时"。本类以 `@Configuration` 注册两个 `@Bean`，与 `QuotaGatewayApplication` 的组件扫描范围一致。

## 风险与边界

- `maxSessionIdleTimeout=0` 意味着连接可长期保持，缺心跳/回收策略时连接数会持续累积，资源释放依赖对端关闭。
- 4MB 缓冲上限同时作用于文本与二进制，超限消息由容器直接断开，业务层拿不到可读原因。
- 路由只覆盖字面 `/api/remote.mux`，无通配，路径带尾斜杠不会被该映射接管。
- 握手只校验票据，本文件未配置来源域（Origin）校验。
