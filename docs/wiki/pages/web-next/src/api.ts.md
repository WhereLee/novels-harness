# web-next/src/api.ts
- sha256: 38b722ac290a2659a65c8dcf7fac3c8af87f6d1c86e3d54796f77951cf1a799a
- category: code
- loc: 218
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书房（书籍/知识库）HTTP 客户端：封装书库读写、知识库视图查询、Wiki 条目提升与归档、异步知识任务提交与轮询、章节原文读取，以及引用键生成。

## 关键实现
- `readJson<T>`（L13-L25）：非 2xx 时尝试解析 `detail`，失败则退到 `statusText`，统一抛 `Error`；成功直接 `response.json()`。
- 健康与书库（L27-L51）：`getHealth` GET `/api/health`；`listBooks` GET `/api/books`；`getBook` GET `/api/books/{id}`；`uploadBook` 以 `FormData` 提交 `file/title/author` 到 POST `/api/books`。
- 知识视图（L53-L99）：`getKnowledgeOverview`、`getKnowledgeWiki`（支持 `q`、`status` 查询参数拼装）、`getKnowledgePriors`（`status` 走 `encodeURIComponent`）、`getKnowledgeProbes`、`getKnowledgeReports`。
- 条目动作（L101-L127）：`promoteWiki` POST `.../wiki/{entryId}/promote`；`archiveWiki` POST `.../archive` 且固定 body `{ reason: "手动归档" }`。
- `KnowledgeJob` 与 `postKnowledgeJob`（L129-L151）：任务形状含 `job_id/kind/status/result/error/created_at/finished_at`；统一以 `${path}?async=1` 提交 JSON。
- 四个异步任务封装（L153-L187）：`consolidateKnowledgeAsync`（`max_entries` 默认 12）、`buildBookMapAsync`（`max_chapters` 默认 24）、`selectPriorAsync`（`max_candidates` 默认 3）、`runKnowledgeEvalAsync`（`min_pass_rate` 默认 0.8）。
- 任务查询（L189-L198）：`getKnowledgeJob` GET `/api/books/{bookId}/knowledge/jobs/{jobId}`。
- `readChapter`（L200-L214）：以 `line` 为中心前后各扩 `context`（默认 3），终点取 `max(line+context, (lineEnd ?? line)+context)`，起止不得小于 1，走 `?start=&end=` 查询。
- `citationKey`（L216-L218）：`章节:行:文本前 24 字`，作为引用的稳定标识。

## 依赖与契约
- 类型契约来自 `./types`：`BookDetail/BookRecord/Citation/Health/Knowledge*` 系列。
- 服务端契约：知识库路径前缀 `/api/books/{bookId}/knowledge/*`，书库 `/api/books`，章节 `/api/books/{bookId}/chapters/{seq}?start&end`；异步任务统一以 `async=1` 触发。
- 被 `CitationDrawer.tsx` L44 调用 `readChapter(..., 8)`，把上下文窗口从默认 3 扩到 8。

## 风险与边界
- 全部请求未设 `AbortSignal` 与超时，取消依赖调用方；`CitationDrawer` 用 `cancelled` 标志位软取消，请求仍在飞行。
- `archiveWiki` 的 `reason` 硬编码为「手动归档」，调用方无法自定义原因。
- `readChapter` 的 `line` 未做整数校验，传入小数会产生非整数查询参数，行为由服务端决定。
- 未统一处理 401/403 或重试退避，错误一律折叠为 `Error(detail)`。
