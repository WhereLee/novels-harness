# tests/test_harness_v1_02a_stream.py
- sha256: f479e7679c47db0cd1cabea3ded667183837ec132cc21157b04d3f2cf6eb663b
- category: test
- loc: 100
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖流式增量记录 AssistantStreamAccumulator 的压缩成组规则：文本、工具调用、推理、usage/finish。
- 验证 expand/join/first_token_time/has_visible_content 等读取型工具函数。
- 验证 assemble_stream 的块装配与流记录的序列化往返。

## 关键实现
- `test_text_runs_preserve_delta_boundaries`（L23-L35）：同一 index 的 TextDelta 合并为 TextChunks(time0=100, index=0, dt=(20,), texts=("a","b"))，换 index 另起记录；expand 得到时间 [100,120,150]；join_text 得 "abc"；first_token_time 为 100；has_visible_content 为真。
- `test_tool_call_run_requires_matching_id_name_and_gap`（L38-L46）：第三段 name 从 search 变为 other 时断组，记录 0 的 args 为 ("{", '"q":')，记录 1 的 args 为 ("}",)。
- `test_reasoning_run_and_visible_content`（L49-L54）：仅空白的文本不视为可见内容，追加 "answer" 后转为可见。
- `test_last_chunk_reads_usage_and_finish`（L57-L65）：last_chunk(records,"usage") 与 "finish" 分别取回对应 chunk 对象。
- `test_assemble_stream_uses_compact_runs`（L68-L74）：两次同 index 文本增量装配为单个 TextBlock("ab")。
- `test_block_end_is_raw_and_preserved`（L77-L81）：BlockEnd 被原样保留在 RawChunk.chunk 中。
- `test_stream_record_round_trip`（L84-L100）：TextChunks/ToolCallChunks/RawChunk 三种记录经 to_record 再 from_record 后与原对象相等。

## 依赖与契约
- 被测模块：bookfriend.harness.llm 的流累加与记录转换 API，以及 stream.last_chunk、types 的 Stop/TextBlock/UsageChunk/TokenUsage/FinishChunk。
- 结构契约：TextChunks.dt 为同一时间起点的增量间隔序列；ToolCallChunks.args 按增量片段保存。

## 风险与边界
- 断言对时间戳与 dt 元组做精确比较，累加器内部计时口径变化即失败。
- 未覆盖乱序 index、交错文本与工具增量、错误 chunk 等异常流。
- 记录往返只比较相等，不校验序列化后的字段名稳定性。
