# web/src/types.ts

- sha256: ea778961111843dc257109153953a6bbbda073f4eefb25b4ffd9a48ed5181d63
- category: code
- loc: 291
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

前端共享类型契约层：用 TypeScript `type` 声明后端 JSON 结构与前端 UI 消息模型，不含任何运行时代码与 import，是 `api.ts` 与各组件之间的唯一数据形状来源。

## 关键实现

- 健康与上下文预算（L1-L44）：`Health` 含 `model/provider/api_key_configured/web_built/library/context/max_output_tokens`；`ContextBudget` 六个 token 水位；`CompactionInfo` 记录压缩前后与覆盖轮数；`ContextInfo` 合并预算与 `last_compaction`。
- 知识库（L46-L119）：`KnowledgeOverview`（按状态计数的 wiki/priors/probes、journal、`active_prior`、`last_selection`、`last_eval`）、`KnowledgeWikiItem`（sources 为章/起止行/quote 数组）、`KnowledgePriorItem`、`KnowledgeProbeItem`、`KnowledgeReports`。
- 压缩结果（L121-L134）：`CompactResult` 用 `compacted` 布尔加 `reason` 表达未压缩原因。
- 书籍与档案（L136-L198）：`BookRecord.status` 为 `processing|profiling|ready|error` 四值联合（L140）；`BookProfile` 覆盖 genre/cast/terms/themes/boundaries/angles/overlay/confidence；`ReaderProfile` 记录偏好、边界、进度与开放问题；`BookDetail` 聚合 `book/profile/reader_profile/chapters`。
- 会话与消息（L200-L253）：`Ask`、`SessionMeta`（含 `pending_ask` 与 `message_count/answered_count`）、`Citation`（chapter/line/end/text/kind/quote_hash）、`ProcessStep.status` 三值、`ChatMessage` 扩展前端字段（`errorDetail/staleCorpus/observedSpans/reasoning/timings/protocol/turnId`）。
- 流终态负载（L255-L291）：`DonePayload`、`StatusPayload`、`CancelledPayload`、`ErrorPayload.kind`（含 deadline/rate_limit/timeout 等取值，由 ChatView 映射文案）。

## 依赖与契约

无 import、无副作用，全部为类型别名；字段名即后端 JSON 键（snake_case），由 `api.ts` 的泛型返回直接套用。`SessionDetail` 与 `KnowledgeJob` 因只服务单处调用，被定义在 `api.ts` 而非本文件。

## 风险与边界

- 大量字段标 `?` 可选，渲染层需自行兜底，否则会出现 `undefined` 文本或运行时异常。
- `BookRecord.status` 为封闭字面量联合，后端新增状态时 TS 不报错但 `LibraryView` 会落入"在读"默认文案。
- `usage/timings` 等用 `Record<string, number>`，无字段约束与版本号，后端改名无法在编译期暴露。
- 未发现显式运行时校验逻辑；类型在构建后全部擦除，接口漂移只能靠人工核对。
