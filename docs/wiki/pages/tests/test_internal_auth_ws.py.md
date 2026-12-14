# tests/test_internal_auth_ws.py
- sha256: 64b7b9b3957e6b60f1f14c4a1c87b6855240a73ece154b68effea0a0605fd136
- category: test
- loc: 63
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 InternalAuthMiddleware 对 WebSocket 升级请求的签名校验闸门。
- 验证缺少签名时连接被 1008 关闭且下游应用不被调用。
- 验证带合法签名时请求直达应用且不发送额外消息。

## 关键实现
- `run_scope`（L16-L37）：构造最小 ASGI websocket scope（path=/api/remote.mux、空 query、给定 headers），下游 app 仅记录被调用，receive 返回 websocket.connect，send 收集消息；用 asyncio.run 驱动 InternalAuthMiddleware(app, secret="s3cret")，返回 (是否调达下游, 已发送消息)。
- `signed_headers`（L40-L51）：以当前秒级时间戳、随机 uuid nonce 与 sign("s3cret","GET","/api/remote.mux",timestamp,nonce,b"") 生成签名，拼成小写字节头列表。
- `test_websocket_without_signature_is_closed`（L54-L57）：空 headers 时下游未调用，且仅发送 {"type":"websocket.close","code":1008}。
- `test_websocket_with_valid_signature_reaches_app`（L60-L63）：合法签名时下游被调用且 sent 为空列表（中间件不吞事件）。

## 依赖与契约
- 被测模块：bookfriend.internal_auth 的 HEADER_NONCE/HEADER_SIGNATURE/HEADER_TIMESTAMP、InternalAuthMiddleware、sign。
- ASGI 契约：中间件以 (scope, receive, send) 三参数被调用；websocket 拒绝使用 close code 1008。
- 签名契约：方法 GET、路径与 query_string 参与签名，请求体为空字节。

## 风险与边界
- 使用真实 time.time() 生成时间戳，若实现加入时间窗校验，该用例在时钟漂移或缓存过期时会偶发失败。
- 下游 app 桩不消费 receive/send，未覆盖握手后消息转发路径。
- 未覆盖时间戳过期、nonce 重放、路径不匹配等拒绝分支。
