# web-next/src/harness/jobsApi.test.ts
- sha256: 183d4f58598bcd0be540575fd58ba8de7d906ea9c33ad304bfabd019cb8dacfe
- category: code
- loc: 87
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`jobsApi` 的单元测试：锁定 URL 编码、输出偏移参数、kill 的 HTTP 方法，以及结构化错误到 `JobsApiError` 的映射。

## 关键实现
- `fakeResponse`（L10-L17）：按状态码推导 `ok`，`statusText` 在 200 时为 `OK`，并把对象包成 `as unknown as Response`。
- 行夹具（L19-L27）：一条 `stats` 类作业，`source: "live"`，带 `output: { total: 10, earliest: 0 }`。
- 名册用例（L30-L39）：`fetchJobs("s/1")` 断言请求 `/api/harness/sessions/s%2F1/jobs`，即会话 id 中的斜杠被编码；返回项 `id/status` 匹配。
- 输出用例（L41-L58）：`fetchJobOutput("s1", "stats-1", 10)` 断言 URL 为 `/api/harness/sessions/s1/jobs/stats-1/output?from=10`，并校验 `next === 13`、首个 chunk 的 `at/text`。
- kill 用例（L60-L70）：`killJob` 断言 URL 以 `/kill` 结尾且 `init.method === "POST"`，返回 `outcome === "requested"`。
- 错误用例（L72-L86）：404 + `{ error: { code: "JOB_NOT_FOUND", message: "unknown job ghost" } }` 时 reject 对象含正确 `name/code/message`，且是 `JobsApiError` 实例。

## 依赖与契约
- 依赖参数注入的 `fetchImpl`，不使用全局打桩，故与 `runtime.test.ts` 的 `vi.stubGlobal` 策略不同但互不冲突。
- 断言固化了三项外部契约：会话 id 必须编码、输出用 `from` 查询参数、kill 走 POST。

## 风险与边界
- 未覆盖 `already-finished` 这一 `JobKill.outcome` 分支，也未覆盖 `job: null` 的情形。
- 未覆盖错误体既无 `error` 也无 `detail`、或响应体非 JSON 时的 `HTTP_<status>` 回退路径。
- `fakeResponse` 只实现被读取的字段，真实 `Response` 的头部与流式行为不在测试范围内。
