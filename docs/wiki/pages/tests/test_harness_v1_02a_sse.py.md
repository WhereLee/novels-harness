# tests/test_harness_v1_02a_sse.py
- sha256: 4a9358b890b402d431dd43c2772bafbb009acad345aae8477d85f727a5f15738
- category: test
- loc: 91
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 SSE 事件流解析器 parse_event_stream 的分帧与字段解析行为。
- 验证多行 data 合并、注释忽略、CRLF 跨块、BOM 忽略与尾部未终结帧丢弃。
- 验证帧大小上限与活动回调。

## 关键实现
- `test_parses_event_data_and_multiline_data`（L9-L20）：event 名与两行 data 合并为 "first\nsecond"。
- `test_ignores_comments_and_handles_crlf`（L23-L33）：": keep-alive" 注释行被忽略，CRLF 行尾正常出事件。
- `test_unterminated_tail_is_not_an_event`（L36-L37）：缺少空行终结的 "data: tail" 不出事件。
- `test_done_is_delivered_as_data`（L40-L43）：[DONE] 作为普通 data 值交付，不做特殊处理。
- `test_retry_and_id_fields_are_parsed`（L46-L57）：id="7" 与 retry:1500 解析为 SseEvent 的 id/retry_ms。
- `test_frame_limit_rejects_oversized_data`（L60-L62）：max_frame_bytes=3 时超限抛 LlmError。
- `test_utf8_bom_is_ignored`（L65-L68）与 `test_split_utf8_bom_is_ignored`（L71-L74）：BOM 整体或跨块切分都被剔除。
- `test_crlf_split_across_chunks_keeps_multiline_data`（L77-L80）："\r" 与 "\n" 分属两个块时仍合并为 "a\nb"。
- `test_activity_callback_runs_for_comments_and_events`（L83-L91）：注释与数据事件都会触发 on_activity。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.sse 的 SseEvent 与 parse_event_stream，异常为 bookfriend.harness.llm.errors.LlmError。
- 输入契约为 bytes 行序列，等价于逐行读取的 HTTP 流。

## 风险与边界
- 断言使用 SseEvent 整体相等，数据类字段增改即失败。
- 未覆盖 SSE 规范中 event 后跟 data 被空行中断、多 event 字段覆盖等边缘组合。
- 未直接读取 tests/fixtures 下的 .sse 文件，fixture 与解析器的联动由其它测试覆盖。
