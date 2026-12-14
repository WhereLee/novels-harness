# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/MuxProxyHandler.java

- sha256: 39f150c815d8a2bb482549bdbfe2d4c91a59a08712ebf42bbe890a61d67c2f21
- category: code
- loc: 378
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

mux 隧道 WebSocket 透传处理器：浏览器连接建立后连接 Python `/api/remote.mux`，首帧必须是合法 `open` 帧（sessionId 与归属校验通过），随后逐帧双向转发文本/二进制消息，不改帧序、不缓存；单连接生命周期默认 30 分钟由网关主动关闭。

## 关键实现

- 构造器（L65-L84）：ws 基址优先 `btxt.gateway.python-ws-base-url` 否则回退 `python-base-url`（L73-L75）；prod 下 dev 占位密钥直接抛异常（L77-L79）；注册 `gateway_mux_rejected_total`、`gateway_mux_connections_total` 计数与 `gateway_mux_active` 仪表（L81-L83）。
- `afterConnectionEstablished`（L87-L120）：从握手属性取 userId/sessionId（L88-L89）；`secret` 为空直接关闭 1011（L90-L92）；`connectUpstream` 成功后建 `Bridge` 并登记两张映射表（L108-L110），用单线程调度器在 `lifetimeMinutes` 后关闭（L117-L119）。
- `handleTextMessage`（L123-L153）：未验证时把分片累积到 `firstFrame`，超 `MAX_FIRST_FRAME_BYTES`（4MB，L43）关闭 1008 PROTOCOL_ERROR；`validOpenFrame` 通过后置位 `validated` 并转发。
- `validOpenFrame`（L228-L241）：要求 `type=open`、`sessionId` 与握手一致、`streamId` 非空，且 `core.sessionOwner` 返回 owned 与 userId 匹配。
- `handleBinaryMessage`（L156-L174）：未完成首帧验证前的二进制帧视为违规，关闭 1008。
- `connectUpstream`（L205-L226）：对 `GET /api/remote.mux` 做 HMAC 签名，附带 60 秒 `X-Btxt-Context`，`http`→`ws` 改写后 6 秒超时建连。
- `UpstreamListener`（L295-L358）：`onText`/`onBinary` 在 `synchronized(bridge)` 下写回浏览器；`onClose`/`onError` 反向关闭浏览器侧。
- `cleanup`（L259-L269）与 `close`（L271-L288）：用 `cleaned`/`closed` 原子位保证映射移除、计数器递减与上游 sendClose 只执行一次。

## 依赖与契约

依赖 `CoreInternalClient.sessionOwner`、`HmacSigner`、`MuxHandshakeInterceptor` 写入的属性键（L88-L89）、`InternalSecrets` prod 守卫；配置键 `btxt.gateway.python-base-url`、`python-ws-base-url`、`context-secret`、`mux-max-lifetime-minutes`（L67-L70）。上游须校验同名 HMAC 头与上下文头。

## 风险与边界

- 首帧在内存中拼接，最长 4MB 分片累积（L131-L136）。
- `byUpstream` 以 WebSocket 实例为键（L58），依赖 JDK WebSocket 对象身份稳定。
- 生命周期定时器与 `close` 并发时靠原子位去重，但上游关闭与浏览器关闭同时发生时仍可能产生一次无效 sendClose（L189-L194、L281-L286）。
