# tests/test_harness_v1_02b_messages_translate.py
- sha256: 04b8e4cba01809f251828332b48a6a7515c603157ecf389f44f70e24f59ab3c3
- category: test
- loc: 686
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 Anthropic Messages SSE 到 harness chunk 的翻译器 `translate_messages`（L22、L125-L142）。
- 验证 usage 合并规则：message_start 仅作兜底、message_delta 补齐、message_stop 覆盖终值（L145-L257）。
- 覆盖拒绝/内容过滤、空响应、开块未闭合、乱序事件等失败分类（L260-L520）。
- 校验 wire 索引被压缩为发出顺序，并可被 `BlockAssembler` 重组（L522-L561）。

## 关键实现
- `event`（L26-L27）把 dict 包成 `SseEvent`；`base_events`（L30-L122）生成 text、thinking+signature、tool_use 三段完整流。
- `test_translates_text_thinking_tool_usage_and_replay`（L125-L142）：`FinishChunk.reason == ToolCalls()`，replay 为 `anthropic-messages`，blocks[1] 为带 signature 的 reasoning。
- `test_initial_usage_is_fallback_and_not_summed`（L145-L169）：只有 message_start 用量时直接用 5/1，不做相加。
- `test_partial_message_delta_usage_merges_with_message_start`（L172-L217）：input/cache 沿用 start，output 用 delta，total 为 19。
- `test_message_stop_usage_is_merged_as_final_values`（L220-L257）：message_stop 的 output 3 与 thinking 1 覆盖旧值。
- `test_inconsistent_usage_is_malformed`（L260-L279）：thinking 数大于 output 判 `MALFORMED_RESPONSE`。
- `test_refusal_reports_usage_before_raising`（L316-L348）：先产出 `UsageChunk` 再抛 `CONTENT_REFUSED`。
- `test_refusal_wins_over_open_block_validation_and_reports_usage`（L460-L494）：拒绝优先于开块校验，usage 为 7/3/total 10。
- `test_wire_block_indices_are_compacted_to_emission_order`（L522-L561）：wire 索引 4 与 9 被压成 0/1，`BlockAssembler` 得 `TextBlock("ab")`、`TextBlock("c")`。
- `test_repetition_truncation_maps_to_stop_and_preserves_raw_reason`（L419-L441）：映射为 `Stop()` 但 replay 保留原始 `repetition_truncation`。
- `test_event_type_mismatch_is_rejected`（L681-L686）：SSE `event` 名与 payload `type` 不一致即报错。

## 依赖与契约
- 依赖 `bookfriend.harness.llm` 的 chunk 类型：`BlockStart`、`BlockEnd`、`TextDelta`、`ReasoningDelta`、`ToolCallDelta`、`UsageChunk`、`FinishChunk`、`Stop`、`ToolCalls`、`TokenUsage`、`BlockAssembler`、`LlmError`。
- 被测入口签名 `translate_messages(iterator, provider=..., model=...)`，输入为 `SseEvent` 序列。
- 断言载体为 `LlmError.failure.code`，取值含 `MALFORMED_RESPONSE`、`CONTENT_REFUSED`、`EMPTY_RESPONSE`、`STREAM_CLOSED`、`SERVER`。

## 风险与边界
- 全部为离线 SSE 夹具，未覆盖真实网络断连、分片粘包与超时重试路径。
- `test_refusal_without_usage_reports_zero_usage`（L497-L519）断言 `TokenUsage(0,0,0)` 的三项字段，字段扩充后需同步。
- `test_stream_closed_before_message_stop`（L587-L590）依赖 `base_events()[:-1]` 恰好去掉 message_stop，夹具顺序变动会削弱该用例。
- `test_stop_reasons_map_to_stop`（L593-L615）参数化为 `end_turn`、`stop_sequence`，其余合法 reason 未逐一覆盖。
