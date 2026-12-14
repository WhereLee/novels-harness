# web/src/api.ts

- sha256: a740d763abb78019e5facb9f35259d050271006b88981551e89e410665ebe8e6
- category: code
- loc: 450
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

前端唯一 HTTP 客户端：封装 REST 调用与 SSE 流解析，覆盖健康检查、书籍列表/详情/上传、会话与轮次、上下文查询与压缩、知识库读写与异步任务、章节原文回读。

## 关键实现

- `readJson`（L21-L33）：非 2xx 先尝试解析 `detail` 字段，失败则退回 `statusText` 并抛 `Error`。
- 书籍与会话（L35-L141）：`/api/health`、`/api/books`（GET/POST FormData，L47-L59）、`/api/books/{id}`、会话列表与创建、`/api/sessions/{id}`、`/cancel`、`/context`、`/compact`。
- 知识库（L143-L217）：`overview/wiki(q,status)/priors/probes/reports` 读取，`promote`/`archive` 写操作；`archiveWiki` 固定提交 `{reason:"手动归档"}`（L213）。
- `postKnowledgeJob`（L230-L241）：URL 统一追加 `?async=1`、JSON body，返回 `KnowledgeJob`（L219-L228 定义 job 字段）。
- 四个异步任务（L243-L279）：`consolidate`、`book-map/build`、`select-prior`、`eval`，各自带默认参数（12/24/3/0.8）；`getKnowledgeJob`（L281-L290）供轮询。
- `readChapter`（L292-L305）：客户端把请求区间外扩为 `line-3` 到 `max(line+3, lineEnd+2)`。
- 流事件（L307-L322）：`StreamEvent` 为九类带 `id` 的判别联合，`SseResult` 含 `lastEventId/terminal`。
- `readEventStream`（L335-L375）：`getReader` + `TextDecoder` 增量解码，按 `\n\n` 切块，`done/cancelled/error` 置 `terminal`，结束时冲掉尾块（L370-L373）。
- `streamMessage`（L377-L397）：POST `{text, turn_id}`，仅当 `lastEventId > 0` 才发 `Last-Event-ID` 头。
- `resumeTurnStream`（L399-L415）：404 时抛固定串 `TURN_NOT_FOUND`，供上层重置轮次。
- `parseBlock`（L417-L446）：逐行识别 `event:/id:/data:`，多行 data 以换行拼接后 `JSON.parse`。
- `citationKey`（L448-L450）：章、行与正文前 24 字符拼键。

## 依赖与契约

全部请求走相对路径 `/api`，开发期由 `vite.config.ts` 的 proxy 转发到 `http://127.0.0.1:8000`；生产需同源部署。类型全部来自 `./types`，SSE 帧为 `event:` + `data:`(JSON) + 可选 `id:` 的文本协议。

## 风险与边界

- SSE 仅以 `\n\n` 切分（L361），未归一 `\r\n`，后端换行风格变化会导致整帧丢弃。
- `parseBlock` 对 JSON 解析失败静默返回 null（L442-L445），坏帧无日志可查。
- 上传与普通请求均无超时或进度（L47-L59），完全依赖浏览器默认行为。
- 续传仅取最大事件 id（L345-L355），同一 id 的重放不会去重。
