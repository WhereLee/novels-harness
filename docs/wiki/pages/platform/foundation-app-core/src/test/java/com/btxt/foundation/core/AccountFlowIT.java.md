# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/AccountFlowIT.java

- sha256: 0244434f017d4caf94df6d2543266f85d21f4e7451d3b016aed32d133faba1db
- category: test
- loc: 143
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

账户域端到端流程：注册、重名、错误口令、改密后旧口令失效、refresh 轮换与重用检测、弱口令校验、登出，全部通过 MockMvc 打到真实 handler 与 MySQL。

## 关键实现

- `accountLifecycle`（L55-L130）单方法串行覆盖：
  - 注册 alice 得 201 并取出 `$.refreshToken`（L59-L61）；同体重复注册得 409 且体含 `USERNAME_TAKEN`（L63-L65）。
  - 错误口令登录得 401 且含 `AUTH_FAILED`（L67-L72）；正确口令 200 取 `$.accessToken`（L74-L79）。
  - 改密 `POST /api/auth/change-password` 期望 204（L81-L86）；随后旧口令登录 401（L88-L89），旧 refresh 换token 401（L91-L93）。
  - 新口令登录后再 refresh，得新 refresh（L95-L105）；用已轮换的旧 refresh 再换 → 401 且含 `TOKEN_REUSE`（L107-L110）；新 refresh 在重用检测后被吊销，再换同样 401（L112-L114）。
  - 弱口令 `"short"` 注册得 422（L116-L120）；注册 bob 后 `POST /api/auth/logout` 期望 204（L122-L129）。
- 负控制通过状态码 + 错误码片段组合实现（`assertContains`，L140-L142），避免只断言 HTTP 码而放过错误语义。`perform`（L132-L138）统一断言期望状态并返回 UTF-8 响应体。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L25-L27），`MySQLContainer("mysql:8.4.13")`（L41）；`@DynamicPropertySource`（L43-L49）注入 datasource 三键与 `btxt.uploads.dir`。被验证的键与接口：`/api/auth/register|login|refresh|change-password|logout`，注册响应含 `refreshToken`/`accessToken`，改密与登出返回 204。

## 风险与边界

- 强依赖响应字段名 `refreshToken`、`accessToken` 与错误码字符串，字段或文案改动即碎。
- refresh 轮换与重用检测的状态全部落在同一容器库内，用例顺序不可乱（旧 token 被吊销后新 token 也失效，L112-L114 依赖此副作用）。
- 未覆盖并发 refresh、令牌过期时间边界、登出后 access token 是否立即失效。
- 仅使用一个容器、一条用例，失败时定位粒度较粗（单方法内 15+ 断言）。
