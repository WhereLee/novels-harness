# platform/foundation-common/src/main/java/com/btxt/foundation/common/HmacSigner.java

- sha256: 71756f1a78cf2ee701873f7fdd31c654052d5ca9c1b416bcb828dbbb41369cfc
- category: code
- loc: 65
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

跨语言 HMAC 签名工具：定义与 Python 侧逐字节一致的 canonical 串（METHOD/TARGET/TIMESTAMP/NONCE/SHA256(body)），提供签名、裸 HMAC（上下文签名）与常量时间校验。

## 关键实现

- `canonical`（L21-L28）：五行以 `\n` 连接，方法转大写、末行为 body 的 SHA-256 hex。
- `sign`（L30-L33）：对 canonical 的 UTF-8 字节做 HMAC-SHA256 并输出 hex。
- `hmacHex`（L35-L44）：裸 HMAC（用于 C2 上下文签名：HMAC(secret, base64payload)），按字节入参不预哈希。
- `verify`（L46-L55）：签名空直接 false；计算期望值后用 `MessageDigest.isEqual` 做常量时间比较。
- `sha256Hex`（L57-L64）：私有摘要工具，异常包装为 IllegalState。
- 契约注释（L9-L12）：明确与 `src/bookfriend/internal_auth.py` 的 canonical 逐字节一致，TARGET 为 path+原始 query。

## 依赖与契约

仅 JDK（javax.crypto.Mac、MessageDigest、HexFormat）。被网关 `GatewayProxyController`/`MuxProxyHandler`/`CoreInternalClient`、核心 `InternalHmacFilter`/`PythonImportClient` 复用；secret 以 UTF-8 字节作为 HMAC 密钥。

## 风险与边界

- canonical 中 target 必须与接收方完全一致（含 query 编码与解码口径），网关对解码路径签名、核心过滤器对原始 URI 验签，两侧口径由各自注释固化（见 GatewayProxyController L341-L344、InternalHmacFilter L116-L119）。
- `verify` 未校验签名长度/格式（L48-L55），任意非空串都会进入计算。
- `hmacHex` 与 `sign` 用途不同，误用会得到对方无法验证的签名；本文件通过注释区分（L35）。
