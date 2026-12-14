# web-next/src/types.ts
- sha256: 887d7ac50b55f4a403f824fa5f05ff1f8de130560a5e678ff640f0c3e83075ba
- category: code
- loc: 310
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
前端共享 TypeScript 类型声明集合（纯类型文件，无运行时代码）：覆盖健康检查与上下文预算、压缩信息、知识库概览/词条/探针/报告、书目与书籍档案、会话摘要与轮次、引用与过程步骤、聊天消息，以及 SSE 风格的服务端负载（done/status/cancelled/error）。

## 关键实现
- 健康与上下文：`Health`（L1-L10）含 ok/model/provider/api_key_configured/web_built/library 与可选 `context`、`max_output_tokens`；`ContextBudget`（L12-L19）六个 token 额度字段；`CompactionInfo`（L21-L32）记录压缩前后 token、覆盖率、mode、manual；`ContextInfo`（L34-L44）含 calibration、turns、`last_compaction`。
- 知识库：`KnowledgeOverview`（L46-L78）聚合 wiki/priors/probes 计数与 active_prior、last_selection、last_eval；`KnowledgeWikiItem`（L80-L94）sources 带 chapter/start/end/quote；`KnowledgePriorItem`（L96-L104）、`KnowledgeProbeItem`（L106-L114，含 holdout 标志）、`KnowledgeReports`（L116-L119）。
- 压缩结果：`CompactResult`（L121-L134）在 `CompactionInfo` 字段之外增加 `compacted`、`reason`、`budget`。
- 书籍域：`BookRecord`（L136-L150）status 为 processing/profiling/ready/error 四态字面量联合，另有 profile_version/reader_version；`CastMember`（L152-L156）、`BookProfile`（L158-L172）、`ChapterInfo`（L174-L178）、`ReaderProfile`（L180-L191）、`BookDetail`（L193-L198）。
- 会话与回话：`Ask`（L200-L203）问题加可选选项；`SessionSummary`（L205-L219）含 pending_ask 与 message/turn 计数及 active_* 字段；`ActiveTurn`（L221-L233）含 status_text、text、reasoning、process、last_event_seq、elapsed_ms、interrupted。
- 消息域：`Citation`（L235-L243）带 chapter/title/line/end/text/kind/quote_hash；`ProcessStep`（L245-L253）status 限 running/done/error；`ChatMessage`（L255-L272）聚合 citations/ask/error/staleCorpus/observedSpans/process/reasoning/elapsedMs/timings/protocol/turnId。
- SSE 负载：`DonePayload`（L274-L289）、`StatusPayload`（L291-L295）、`CancelledPayload`（L297-L300）、`ErrorPayload`（L302-L310，含 request_id 与 kind）。

## 依赖与契约
无 import，被 UI 组件与 API 层以 `import type` 方式引用（如 `HarnessBookPage` 取 `BookRecord`、`ChatMessage`、`Citation`、`SessionSummary`；`LibraryPage` 取 `BookRecord`）；字段命名与后端 JSON 字段逐一对齐（下划线命名如 `message_count`、`chapter_count`、`clientMessageId` 除外）。

## 风险与边界
所有字段均为编译期约束，无运行时校验，后端字段改名不会报错只会静默变 undefined；`BookRecord.status` 是字面量联合但读取处仍要处理未知值；`ChatMessage` 与 `DonePayload` 的字段命名风格混用（`elapsedMs`/`timings` 与 `elapsed_ms`/`observed_spans`），映射遗漏不会被类型系统发现；`KnowledgeOverview` 的 last_eval/last_selection 内部大量可选字段，取值方需自行兜底。
