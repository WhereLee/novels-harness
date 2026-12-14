# tests/test_harness_v1_02b_messages_serialize.py
- sha256: c33f236b1711d6baa1bd700ea35b1d7e405c7c2e173c1111861294cd28319991
- category: test
- loc: 391
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 serialize_request 把内部消息模型转换为 Anthropic Messages 请求体的全部规则。
- 覆盖 thinking/output_config/temperature 的启用条件、跨 provider 签名剥离、工具结果重排。
- 覆盖历史非法结构（非首条 system/developer、孤立 tool_result、重复 call id、延迟工具）的拒绝码。

## 关键实现
- `options`（L28-L34）：以 provider="deepseek-messages"、model="deepseek-flash" 包装消息元组。
- `assistant_with_replay`（L37-L58）：用 make_replay_envelope 生成含 text/reasoning(sig-1)/tool-call 的 replay_state 并挂到 ModelMessageSource。
- `test_serializes_system_messages_tools_and_signature`（L61-L110）：system 与 options.system 以空行合并、thinking=enabled、output_config.effort=high、无 temperature、stop_sequences、tools 映射为 input_schema，thinking 带 signature，tool_use.input 解析为对象，tool_result 角色为 user 且 is_error=True。
- `test_mimo_does_not_send_output_effort_or_cross_provider_signature`（L112-L129）：supports_output_effort=False 时无 output_config，且跨 provider 的 thinking 不带 signature。
- `test_disabled_thinking_keeps_temperature`（L132-L144）：reasoning_effort="off" 时 thinking=disabled 且保留 temperature。
- `test_non_leading_system_is_rejected`（L147-L160）与 `test_non_leading_developer_message_is_rejected`（L221-L234）：非首条 system/developer 判 INVALID_REQUEST。
- `test_tool_results_are_moved_before_text_in_the_same_user_turn`（L163-L188）：tool_result 被前置到同轮 text 之前。
- `test_tool_call_requires_immediate_results`（L190-L202）、`test_tool_result_without_call_is_rejected`（L205-L218）、`test_duplicate_tool_call_ids_are_rejected`（L237-L252）：均判 INVALID_REQUEST。
- `test_developer_message_is_folded_into_system`（L255-L267）：developer 文本折叠为 system。
- `test_invalid_history_tool_arguments_become_empty_object`（L270-L287）：历史 tool_use 的非法 JSON 参数降级为 {}。
- `test_unspecified_effort_omits_temperature_and_thinking`（L290-L301）：未指定 effort 时既无 thinking 也无 temperature。
- `test_user_text_blocks_keep_their_boundaries`（L304-L320）：多个 text 块各自成项，空块被丢弃。
- `test_system_text_blocks_join_with_blank_line`（L323-L335）：system 多块以空行连接。
- `test_deferred_tool_is_rejected`（L338-L356）与 `test_empty_tool_tuple_omits_tools`（L359-L366）：defer_loading 判 INVALID_REQUEST，空工具元组省略 tools。
- `test_unsupported_effort_is_rejected`（L369-L380）：effort="medium" 判 UNSUPPORTED_REASONING_EFFORT。
- `test_request_contains_no_done_marker_and_stream_true`（L383-L391）：stream=True 且整包 JSON 不含 "done"。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.adapters.messages_serialize.serialize_request、messages_replay（MessagesReplayBlock/make_replay_envelope）。
- 输入模型来自 bookfriend.harness.llm：SystemMessage/DeveloperMessage/UserMessage/AssistantMessage/ToolResultMessage/TextBlock/ReasoningBlock/ToolCallBlock/ToolSchema/ModelMessageSource/GenerateOptions。
- 签名契约：serialize_request(options, provider=..., max_tokens=..., supports_output_effort=...)。

## 风险与边界
- 只断言请求体结构，不覆盖服务端真实接受度；provider 白名单差异是否与适配器一致需另测。
- 结论基于 LlmError.failure.code 字符串，错误码重命名会同时影响多条断言。
- 未覆盖图片/文件类内容块与 cache_control 等可选字段。
