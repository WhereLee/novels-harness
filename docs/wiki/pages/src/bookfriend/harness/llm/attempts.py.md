# src/bookfriend/harness/llm/attempts.py
- sha256: 4ef2e3c1b657d0da14f307f3227c2ddbf379b41570a6e344fcd5d584015c0538
- category: code
- loc: 230
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义尝试级（attempt）帧与结局类型：AttemptStart / AttemptChunk / AttemptEnd 与 SuccessOutcome / FailureOutcome / AbortedOutcome。
- 实现 AttemptAccumulator：把单次尝试的 StreamChunk 流装配为消息、用量与耐久流快照，并保证只结算一次。
- 定义 AttemptRun 与 CallFrame 联合类型，供 retry / fallback 执行器共享。

## 关键实现
- 数据类型：`AttemptStart`（L26-L31）含 attempt_id/provider/model；`AttemptChunk`（L34-L40）含索引与单调时间；`SuccessOutcome`（L43-L50）携带 message/usage/finish/stream/replay_state；`FailureOutcome`（L53-L58）；`AbortedOutcome`（L61-L68）额外携带可见块与 replay_state；`AttemptEnd`（L74-L79）；`AttemptRun`（L82-L86）为 provider/model 与 chunk 迭代器；`CallFrame`（L89）为三者联合。
- `_now_ms`（L94-L95）：time_ns 转毫秒，作为默认时钟。
- `AttemptAccumulator.__init__`（L101-L122）：校验 attempt_id/provider/model 非空，持有 AssistantStreamAccumulator、BlockAssembler、时钟、索引与 ended 标志。
- `push`（L132-L144）：已结算则 RuntimeError；用给定或当前时间推入流累加器（获得按时间排序的 chunk），再推入 BlockAssembler，返回带索引的 AttemptChunk 并自增索引。
- `finish`（L146-L182）：结算一次；assembler.finish 为 Aborted 时返回 AbortedOutcome（附 interrupted_blocks 与 replay_state），为 Error 时返回 FailureOutcome，否则用 assembler.message(ModelMessageSource(provider, model, replay_state.to_record())) 构造 SuccessOutcome。
- `finish_failure`（L184-L192）/`finish_aborted`（L194-L204）：由执行器在流外失败或取消时直接结算，同样只允许一次。
- `end`（L206-L211）：把结局包装为 AttemptEnd；`new_attempt_id`（L214-L215）返回 uuid4 hex。

## 依赖与契约
- 依赖 `.assembler.BlockAssembler`、`.stream`（AssistantStreamAccumulator、AssistantStreamRecord）、`.types`（Aborted、AssistantMessage、ContentBlock、Error、FinishReason、LlmFailure、ModelMessageSource、ReplayEnvelope、StreamChunk、TokenUsage）。
- 契约：push 的 chunk 必须属于同一次尝试；结算后任何 push/finish 调用都会抛 RuntimeError。
- replay_state 以 ReplayEnvelope 保存并在成功/中止结局中透传，成功消息通过 source.replay_state 记录其可重放快照。

## 风险与边界
- AttemptAccumulator 非线程安全，且不校验 chunk 来源是否与本尝试 provider/model 一致。
- 结算后状态不可恢复；上层重试必须新建 accumulator（new_attempt_id）。
- AbortedOutcome 的 visible_blocks 依赖 assembler.interrupted_blocks，其内容取决于 BlockAssembler 的中断语义，本文件不定义。
