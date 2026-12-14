# tests/test_harness_v1_02a_assembler.py
- sha256: f8de5e25c853969cf7be28c723268665ccc4feef98c9feb86293ea20ac217b9a
- category: test
- loc: 146
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 BlockAssembler 对交错块流的组装顺序（按首次出现）与 usage/finish 汇总。
- 验证纯增量流（无 BlockStart/End）也能组装文本块。
- 验证 max_tokens 截断时丢弃工具调用并同步裁剪 replay 条目。
- 验证 interrupted_blocks 排除工具调用与空白 reasoning、usage 后者胜出、finish 默认 Stop。
- 验证 finish 之后继续 push 被拒绝、replay 块数不匹配时丢弃 replay、error finish 携带 failure。

## 关键实现
- `source`（L29-L30）：构造 ModelMessageSource("p","m")。
- `test_assembles_interleaved_blocks_in_first_seen_order`（L33-L64）：文本/思考/工具交错推送后 blocks 为 (TextBlock, ReasoningBlock, ToolCallBlock) 且 arguments 拼接为 '{"q":"x"}'；usage 与 finish 正确；assembler.message(source()) 的 content 等于 blocks。
- `test_delta_only_stream_assembles`（L67-L72）：仅 TextDelta 输出 "ab"。
- `test_max_tokens_drops_tool_calls_and_replay_entries`（L75-L90）：MaxTokens 丢弃工具调用保留文本，replay_state 裁剪为仅首条 blocks 条目。
- `test_max_tokens_can_drop_a_nameless_truncated_tool_call`（L93-L100）：无名工具调用同样被丢弃。
- `test_interrupted_prefix_excludes_tool_calls_and_whitespace`（L103-L110）：interrupted_blocks 只保留非空文本块。
- `test_usage_last_wins_and_finish_defaults_to_stop`（L113-L118）：两次 UsageChunk 取后者；未收到 finish 时默认 Stop()。
- `test_chunk_after_finish_is_rejected`（L121-L125）：finish 后 push TextDelta 抛 LlmError。
- `test_replay_state_dropped_when_block_count_mismatches`（L128-L137）：replay blocks 数与实际块数不符时为 None。
- `test_error_finish_carries_failure`（L140-L146）：Error(LlmFailure("boom","SERVER")) 作为 finish，interrupted_blocks 保留部分文本。

## 依赖与契约
- 依赖 bookfriend.harness.llm 的 BlockAssembler、BlockStart/BlockEnd、TextDelta/ReasoningDelta/ToolCallDelta、UsageChunk、FinishChunk、ReplayEnvelope 及 reason 类型（Stop/MaxTokens/ToolCalls/Error/LlmFailure）。
- 契约：assembler.push 接受 chunk；blocks() 返回 tuple；finish 默认 Stop；max_tokens 场景自动裁剪 replay。
- 纯内存，无外部依赖。

## 风险与边界
- 断言依赖 replay 裁剪策略（保留首条）与 interrupted_blocks 的空白过滤规则，策略调整会破坏。
- 未覆盖 image 等非文本块或重复 BlockStart 的防御行为。
- 依赖 ReplayEnvelope 相等性比较（dataclass 语义），字段增加会改变相等判定。
