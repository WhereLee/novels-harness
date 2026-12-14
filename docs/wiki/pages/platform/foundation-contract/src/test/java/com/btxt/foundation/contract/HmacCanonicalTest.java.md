# platform/foundation-contract/src/test/java/com/btxt/foundation/contract/HmacCanonicalTest.java

- sha256: 00afdde1865fc88e3ea71e2ab60aa6f2a783322b60dffbe4d51906a8aefbb881
- category: test
- loc: 62
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

Java 侧 HMAC 规范化串与签名的跨语言固定向量：用硬编码期望值锁定与 Python 实现一致的 canonical 字符串、签名十六进制与上下文签名，防止任一侧重排或改分隔符导致签名漂移。

## 关键实现

- `EMPTY_SHA256`（L15-L16）为硬编码空 body 的 SHA-256，作为规范化串末段的期望值。
- `canonical_matches_python_for_query_target_and_empty_body`（L18-L24）：断言 `HmacSigner.canonical("GET","/api/remote.mux?generation=1","1750000000","0123456789abcdef",new byte[0])` 等于 `GET\n/api/remote.mux?generation=1\n1750000000\n0123456789abcdef\n<EMPTY_SHA256>`，即换行分隔、五段结构、query 参与。
- `ws_handshake_vector_matches_python`（L26-L34）：同一目标签名等于固定值 `db0144...56c43`，且 `HmacSigner.verify` 对同输入返回 true。
- `query_order_and_body_are_signed`（L36-L45）：`?a=1&b=2` 与 `?b=2&a=1` 签名不同（证明不重排 query）；用不同 body 验签原签名返回 false（证明 body 进入签名）。
- `method_is_uppercased`（L47-L53）：`GET` 与 `get` 产生相同签名，锁定方法名归一化。
- `context_signature_is_raw_hmac_of_payload`（L55-L61）：`hmacHex` 对 JWT 载荷字节串的 HMAC 等于固定值 `d4eea4...e02`，说明上下文签名是"载荷原样 HMAC"而非二次规范化。

## 依赖与契约

依赖 `foundation-common` 的 `HmacSigner.canonical/sign/verify/hmacHex` 四个静态方法签名。与 Python 侧的契约由这些固定向量固化：分隔符为换行、段序为 method→target→timestamp→nonce→bodyHash、method 大写、query 原序不重排。测试本身无网络、无 Spring 上下文、无容器。

## 风险与边界

- 固定向量只覆盖一个目标示例（`/api/remote.mux?generation=1`）与一个上下文载荷，未覆盖含 `+`、空格、`~` 等需编码差异的 query（Python 与 Java 的 URL 编码差异是常见漂移点）。
- 断言 `verify` 在 body 不同时返回 false，但未覆盖 timestamp/nonce 不同的组合。
- 未包含密钥长度或非 ASCII 密钥的用例。
- 全部为常量比对，无法自证与当前 Python 代码同步；需靠 `PythonLiveContractTest` 之类的跨进程用例补位。
