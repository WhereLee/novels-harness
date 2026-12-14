# tests/test_contract_c0_vectors.py
- sha256: e9aae4d283a614124839f98807dd08010b2c5e1d4da2afd9ff63f18cfd4b5a64
- category: test
- loc: 46
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以固定测试向量锁定内部鉴权签名算法，保证与 Java 实现互通（用例名标注 java vector）。
- 覆盖规范化字符串布局、WS 握手签名、query 顺序与请求体参与签名。
- 覆盖上下文令牌的原始 HMAC 签名与方法名大小写归一。

## 关键实现
- 常量（L5-L6）：SECRET="test-secret"；EMPTY_SHA256 为空体哈希常量。
- `test_canonical_matches_java_vector`（L9-L15）：canonical_string 结果为 METHOD、PATH_AND_QUERY、TIMESTAMP、NONCE、EMPTY_SHA256 依次以换行拼接的五段式。
- `test_ws_handshake_signature_matches_java_vector`（L18-L22）：sign(GET, /api/remote.mux?generation=1, 1750000000, 0123456789abcdef, 空体) 等于硬编码十六进制串 db014418...5a56c43。
- `test_query_order_and_body_are_signed`（L25-L33）：参数顺序不同的两次签名不相等；body 改为 {"text":"ho"} 后 verify 返回 False。
- `test_context_signature_is_raw_hmac_of_payload`（L36-L39）：sign_payload 对 JWT 载荷结果为硬编码十六进制 d4eea4a9...5dc2e02。
- `test_method_is_uppercased`（L42-L46）：小写 get 与大写 GET 的签名结果相同。

## 依赖与契约
- 被测模块：bookfriend.internal_auth 的 canonical_string、sign、sign_payload、verify。
- 跨语言契约：签名输入五段以 "\n" 连接，空体 SHA256 为 e3b0c442...b855；输出为小写十六进制 HMAC-SHA256。
- 无 fixture、网络或磁盘依赖。

## 风险与边界
- 硬编码向量一旦算法或编码微调即失败，这是有意为之的兼容性闸门，但排障成本高。
- verify 只覆盖 body 不一致的拒绝，未覆盖时间戳过期、nonce 重放。
- 测试向量来源（Java 端）不在本仓库测试内，跨端一致性依赖外部实现同步。
