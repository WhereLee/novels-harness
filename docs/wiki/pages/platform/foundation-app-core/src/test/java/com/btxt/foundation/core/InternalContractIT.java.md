# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/InternalContractIT.java

- sha256: a4eb61a54d22336a1849184cc38e8022e55d5eda20ef0b91ce8f9a63c2aa8c52
- category: test
- loc: 198
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

验证 Python 侧调用的核心内部契约面：`/internal/quota/reservations`、`/internal/quota/usages`、reservations/{no}/release、`/internal/session-owners`（POST/GET/DELETE）在 HMAC 过滤器下的签名、重放与过期行为，以及这些接口对钱包余额的真实影响。

## 关键实现

- `internalContracts`（L81-L160）：注册 alice 并发放 1000 额度；签名 POST 预约得 200、`reserved_credits=500`，取出 `reservation_no`（L87-L96）。
- 三类负控制（L98-L105）：同一 timestamp+nonce 重放 → 401；时间戳回拨 1000 秒 → 401；完全不带签名头 → 401。
- 结算：usage 体含 2000/1000 token 与 `user_id:0`（证明服务端以 reservation 归属为准），得 `status=SETTLED`、`actual_credits=4`、`charged=true`，钱包剩 996（L107-L116）。
- 参数校验：`prompt_tokens=-1` 得 422 且 `code=VALIDATION_FAILED`（L118-L121）。
- release：第二笔预约 100 后释放，状态 `RELEASED`，余额仍 996（L123-L132）。
- 归属接口：上传书（L134）后 POST `/internal/session-owners`（sess-9）→ GET 带 `?probe=1` 得 `owned=true`、`user_id`、`book_id` 与入参一致（L135-L143）。
- 签名目标含 query 的证据：用不带 `?probe=1` 的 target 签同一请求 → 401（L145-L153）；DELETE 后 GET 得 `owned=false`（L155-L159）。
- 辅助：`signedWith`（L162-L177）用 `HmacSigner.sign` 对 `pathAndQuery` 原文签名并塞入 `InternalHmacFilter.TS_HEADER/NONCE_HEADER/SIG_HEADER`；`upload`/`register` 取 id 与 accessToken。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L41-L43），`MySQLContainer("mysql:8.4.13")`（L58）。`@DynamicPropertySource`（L60-L67）注入 datasource 三键、`btxt.uploads.dir` 与 `btxt.internal.secret=internal-contract-secret-0123456789`（L46）。被验证的契约键：内部签名头名常量来自 `InternalHmacFilter`，非 local profile 下 secret 非空即强制验签。

## 风险与边界

- 时间戳新鲜窗口用例只验证"回拨 1000 秒被拒"，未覆盖未来时间戳、边界 ±300 秒。
- usage 体里 `user_id:0` 仅反映服务端忽略该字段，未断言传他人 user_id 时不被越权扣费。
- `upload` 与 `register` 依赖 `$.id`/`$.accessToken` 的响应结构；字段改名即碎。
- 未覆盖 `/internal/quota/reservations/{no}/release` 对不存在或已结算预约的幂等/错误码。
