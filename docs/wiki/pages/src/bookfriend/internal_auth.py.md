# src/bookfriend/internal_auth.py
- sha256: 950f3dbe612f0ad8c109ef6356d3b8f3999bbe9c5871bd31b7a33f2c5f6bc1ac
- category: code
- loc: 214
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现 Java → Python 服务间 HMAC 鉴权：规范串构造、签名计算与校验（时间戳偏移、nonce 长度与防重放）。
- 提供纯 ASGI 中间件 InternalAuthMiddleware：缓冲请求体完成校验后重放给下游，避免破坏 StreamingResponse。
- 另提供裸 HMAC 的 sign_payload（注释标注为 C2 上下文签名）供非 HTTP 载荷使用。

## 关键实现
- 常量（L10-L17）：请求头 X-Bookfriend-Timestamp / Nonce / Signature；MAX_SKEW_SECONDS=300，nonce 存活 600 秒；豁免路径 /api/health 与 /health；_seen_nonces 为带锁的进程内字典。
- `canonical_string`（L23-L42）：把 method（大写）、target（path+query 原样）、timestamp、nonce、body 的 sha256 hex 以换行符连接；注释明确 Java 侧必须严格按相同顺序与分隔符实现。
- `sign`（L45-L58）：HMAC-SHA256(secret, canonical) 的 hexdigest；`sign_payload`（L61-L67）：直接对 payload 字节做 HMAC-SHA256，不构造规范串。
- `verify`（L76-L104）：缺头、非整数时间戳、超出允许偏移、nonce 短于 16 均失败并返回中文原因；用 `hmac.compare_digest` 比对签名；在锁内先清理过期 nonce，再拒绝重复 nonce 并以 now+600 登记。
- `InternalAuthMiddleware.__call__`（L124-L214）：非 http/websocket 或 secret 为空直接放行；豁免路径放行；websocket 以 GET + path?query + 空体校验，失败发 websocket.close(1008)；http 先循环 receive 汇总 body（遇 http.disconnect 直接返回），再以小写头映射与 path?query 调用 verify。
- 认证失败响应（L183-L199）：401 JSON {"detail": "服务间鉴权失败：<原因>"}；成功后用 replay 闭包先把缓冲体作为 http.request 重放一次，之后返回 http.disconnect（L201-L214）。

## 依赖与契约
- 仅依赖标准库（hashlib、hmac、json、threading、time）与 ASGI 协议。
- 跨语言契约：签名串五段换行拼接、method 大写、target 不归一化、body 用 sha256 hex；nonce 至少 16 字符且全局一次性。
- ASGI 契约：中间件必须包在最外层，receive 只允许重放一次请求体（注释 L110-L112）。

## 风险与边界
- nonce 防重放是进程内状态，多实例/多进程部署时同一 nonce 可在不同进程重复使用；进程重启后记录丢失。
- _seen_nonces 仅在 verify 时清理，长期无请求时字典不增长但也不会缩小；高频请求下清理为全量扫描。
- secret 为空时静默跳过全部鉴权（L131-L133），部署时必须依赖配置保证非空。
