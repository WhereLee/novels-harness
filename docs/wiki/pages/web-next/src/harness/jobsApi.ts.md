# web-next/src/harness/jobsApi.ts
- sha256: 65e9c85aa2ca385b7ae45f37e5bcd1c83cd2ed3d7cb22c031f3135a3f98fc5bc
- category: code
- loc: 100
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
后台作业（jobs）HTTP 客户端与数据形状定义：列出会话作业、按偏移读取输出分片、提交人工 kill，并把结构化错误转成带 code 的异常。

## 关键实现
- 类型（L1-L36）：`JobRow` 含 `id/kind/label/status/startedAt/source("live"|"durable")` 与可选 `progress/detail/exitCode/finishedAt/cause/producerReported/output`；`JobChunk` 含 `at/text/channel?/gapBefore?`；`JobList`、`JobOutput`（`chunks/next/lossy`）、`JobKill`（`outcome: "requested" | "already-finished"` 与可为空的 `job`）。
- `JobsApiError`（L38-L46）：继承 `Error`，保留 `code`，`name` 设为 `"JobsApiError"`。
- `base`（L48-L51）：`/api/harness/sessions/{sessionId}/jobs`，带 `jobId` 时追加 `/{jobId}`，两段均 `encodeURIComponent`。
- `failure`（L53-L68）：默认 `code = "HTTP_<status>"`、`message = statusText`；能解析 JSON 时优先 `error.code`/`error.message`，否则取 `detail`。
- `fetchJobs`（L70-L77）：GET 作业名册，非 2xx 抛 `JobsApiError`。
- `fetchJobOutput`（L79-L88）：GET `.../output?from=<n>`，默认从 0 开始。
- `killJob`（L90-L100）：POST `.../kill`。

## 依赖与契约
- 所有函数接受可选 `fetchImpl`（默认全局 `fetch`），便于测试注入；`jobsApi.test.ts` 即以此断言 URL 与 method。
- 与 `views.ts` 契约：`mergeJobRows` 把 `JobCatalogEntry` 转成 `JobRow` 并使用 `source: "durable"`；`jobRowObservable/jobRowKillable` 只认 `source === "live"`。
- 错误体契约：`{ error: { code, message } }` 优先于 `{ detail }`。

## 风险与边界
- `JobOutput.lossy` 与 `gapBefore` 字段仅定义未在客户端处理，丢帧语义需消费者自行表达。
- `failure` 中 `HTTP_` 拼接依赖 `Response.status`；若响应体解析抛错则静默回退，原始错误信息丢失。
- 无 `AbortSignal`、无轮询封装，输出读取的节流与去重完全由调用方（JobsPanel）承担。
