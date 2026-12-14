# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/internal/InternalHmacFilter.java

- sha256: 04383d6abd5e75f3c6a6a3046e33497f9dbfb929d219342ec9f94034ef07b41f
- category: code
- loc: 205
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`/internal/**` 内部接口的 HMAC 签名校验过滤器（`@Order(-200)`，先于 Spring Security）：校验时间戳窗口、nonce 防重放与请求签名，验证通过后用缓存 body 的包装请求继续链路；未配置密钥时仅在 local profile 直通，其余 profile 一律 401。

## 关键实现

- 头常量（L30-L32）：`X-Bookfriend-Timestamp/Nonce/Signature`。
- 构造器（L39-L50）：secret 非空即 `enforced`；prod 下 `DevSecrets.isPlaceholder` 命中抛启动异常（L43-L47）；`localDirectPass = !enforced && matchesProfiles("local")`（L49）。
- `shouldNotFilter`（L52-L57）：仅拦截解码路径以 `/internal/` 开头且非 OPTIONS 的请求；用 `decodePath` 防止 `%2F` 类绕过（L54-L56）。
- `decodePath`（L60-L79）：单次百分号解码，非法序列原样保留、`+` 不解码，语义与网关一致。
- `doFilterInternal`（L81-L98）：未 enforced 时 local 直通或 `rejectUnconfigured` 401（L140-L145）；enforced 时读全部 body 校验，通过后包装 `CachedBodyRequest` 继续。
- `verified`（L100-L125）：三头齐全、nonce 长度 ≥16、时间戳可解析且与当前时间差 ≤300 秒（L113）、目标为「原始 URI+原始 query」（L116-L119）、`HmacSigner.verify` 常量时间比较，最后 `registerNonce`。
- `registerNonce`（L127-L133）：表超 10000 条时清理 600 秒前的记录，`putIfAbsent` 拒绝重放。
- `writeUnauthorized`（L147-L158）：固定 JSON 401，request_id 取头或生成 UUID。
- `CachedBodyRequest`（L160-L204）：把已读 body 回放为 ServletInputStream，`setReadListener` 不支持。

## 依赖与契约

依赖 `HmacSigner.verify`（与 Python `internal_auth.py` canonical 一致）、`DevSecrets`；配置键 `btxt.internal.secret`（L39，环境变量 BOOKFRIEND_INTERNAL_AUTH_SECRET，见 L45、L144 文案）。调用方须按「METHOD\nTARGET\nTIMESTAMP\nNONCE\nSHA256(body)」签名且 TARGET 为原始 path+query。

## 风险与边界

- nonce 去重表为进程内 `ConcurrentHashMap`（L37），多实例部署时同一 nonce 可在不同实例重放。
- 整段读取 body（L92）使大上传类内部请求内存翻倍占用。
- 时间窗口 300 秒（L113）与网关签名时间戳生成口径耦合，两边时钟漂移超过窗口即全部 401。
