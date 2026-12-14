# src/bookfriend/harness/agent/stream.py
- sha256: 5d258be0b5fc9e967da91d5e99d4e9697113ea069f4caf66d6a3ea25c7af90bb
- category: code
- loc: 158
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 表示单次模型尝试（attempt）的实时助手流帧与持久化结算。
- 同时维护紧凑流累积器、内容块装配器与可选的实时帧发射回调。
- 对外提供持久化流记录、已装配块、受打断块、usage 与 finish 视图。

## 关键实现
- `AssistantStreamAttempt.__init__`（L23-L46）：保存 session/attempt/provider/model/turn/step、revision 回调与 emit_frame；内部创建 AssistantStreamAccumulator 与 BlockAssembler，状态含 started/terminal。
- `stream` 属性（L48-L71）：从累积器快照展开，仅保留 TextDelta 与 ReasoningDelta 记录（kind/text/time）；注释说明工具调用增量不入持久流，因为会话 schema 只接受文本/推理记录。
- `blocks`/`interrupted_blocks`/`usage`/`finish`（L73-L87）：直接代理装配器。
- `start`（L89-L92）：重复启动抛 RuntimeError。
- `push`（L94-L111）：已终止不得再推；未给 time_ms 时用 `_now_ms` 补当前毫秒；同时推入装配器；有回调时发射含 attemptId/revision/index/time/chunk（chunk_to_record）的帧；index 自增。
- `settle`（L113-L135）：先 append 持久事件，失败则 abandon 并重抛；成功后置 terminal 并发射 outcome=committed（含 eventType 与 seq）的帧，返回 seq。
- `abandon`（L137-L149）：幂等，置 terminal 并发射 outcome=abandoned 帧。
- `_now_ms`（L152-L155）：惰性导入 time 后取毫秒。

## 依赖与契约
- 依赖 `..llm.assembler.BlockAssembler`、`..llm.stream.AssistantStreamAccumulator/expand_assistant_stream`、`..llm.types`（ContentBlock/FinishReason/StreamChunk/chunk_to_record 等）。
- 帧契约：chunk 帧带 attemptId/revision/index/time/chunk，结算帧带 outcome.kind 为 committed/abandoned。
- settle 的 append 回调由调用方提供，负责写会话事件。

## 风险与边界
- 若 emit_frame 回调抛异常，push/settle 不会被保护，可能中断流处理（本文件无兜底）。
- revision 由外部回调分配，本文件不校验单调性。
- 未发现其他显式风险。
