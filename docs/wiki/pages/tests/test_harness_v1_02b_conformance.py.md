# tests/test_harness_v1_02b_conformance.py
- sha256: 5e489d2cd3b872bffb4a1c8311f8092400c6fa1d03763af34e83a94cf73d7417
- category: test
- loc: 249
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以 SSE 事件流覆盖 Anthropic Messages 风格适配器的一致性：文本/思考/工具调用块的组装与 replay 元数据。
- 验证工具结果消息的 is_error 序列化、replay 信封与 assistant 内容块的对应关系。
- 用录制的 deepseek/mimo .sse fixture 做往返校验（块、usage、replay blocks）。
- 验证 max_tokens 截断时剪除不完整工具调用并同步裁剪 replay 条目。

## 关键实现
- `FIXTURES`（L31）：指向 tests/fixtures 目录；`event`（L34-L35）：把 dict 包装成 SseEvent。
- `test_dsh_style_fixture_assembles_text_thinking_tool`（L38-L94）：手工事件序列经 translate_messages 与 BlockAssembler 得到 TextBlock/ReasoningBlock/ToolCallBlock；finish.replay_state.blocks 为 text/reasoning(带 signature)/tool-call 三类。
- `test_tool_result_is_error_is_serialized`（L97-L115）：serialize_request 输出中 ToolResultMessage 的 content[0]["is_error"] 为 True。
- `test_replay_blocks_match_assistant_content`（L118-L128）：make_replay_envelope 生成的 record 可挂到 ModelMessageSource。
- `test_recorded_provider_fixtures_round_trip`（L131-L199，参数化）：读取 messages_deepseek_stream.sse 与 messages_mimo_stream.sse，解析后块内容、UsageChunk（含 cache/reasoning 计数）、finish.reason==ToolCalls()、replay_state.response 的 provider/model 全部匹配。
- `test_max_tokens_prunes_tool_call_and_replay`（L202-L249）：stop_reason=max_tokens 且工具参数只到一半时，assembler.finish 为 MaxTokens()，只保留 TextBlock("partial")，replay_state.blocks 同步只剩 text。

## 依赖与契约
- 依赖 bookfriend.harness.llm（BlockAssembler、各 block/chunk 类型）、adapters.messages_replay、adapters.messages_serialize、adapters.messages_translate、llm.sse.parse_event_stream。
- fixture 文件：tests/fixtures/messages_deepseek_stream.sse、tests/fixtures/messages_mimo_stream.sse（作为字节流喂入 parse_event_stream）。
- 契约：translate_messages 产出以 FinishChunk 收尾；replay_state.blocks 顺序与 assistant content 一一对应；usage 使用 TokenUsage 全字段。

## 风险与边界
- fixture 往返断言绑定具体 token 计数（如 169/74/371、cache_read 128），重录 fixture 必须同步改断言。
- 参数化中 `chunks[:-1]` 与 `chunks[:-2]` 的切分依赖 translate_messages 末尾固定顺序（blocks → usage → finish），顺序变更会破坏用例。
- 未覆盖真实网络；live 行为另见 test_harness_v1_02b_live.py。
