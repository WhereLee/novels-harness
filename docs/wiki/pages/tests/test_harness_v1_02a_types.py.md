# tests/test_harness_v1_02a_types.py
- sha256: 4c86ff4dc94592ab3b13b18f145e8a9e9e87de4b2702a99a729e22dd3ffbaac3
- category: test
- loc: 134
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 LLM 消息/块/使用量的序列化记录结构（to_record 与往返函数）。
- 验证 TokenUsage 拒绝自相矛盾的计数、finish/chunk 记录往返。
- 验证 GenerateOptions 拒绝空消息、ToolSchema 分离并冻结 parameters、UserMessage 拒绝 reasoning 块。
- 验证 call_config_equals 含 stop 比较、空工具名被允许、AttemptAccumulator 的成功/中止结果。

## 关键实现
- `source`（L32-L33）：ModelMessageSource("p","m")。
- `test_assistant_message_serializes_all_blocks`（L36-L53）：record.role=assistant，source 记录为 {kind: "model", provider, model}，content 块类型顺序 text/reasoning/tool-call，工具参数保留字符串。
- `test_token_usage_rejects_contradictory_counts`（L56-L66）：reasoning 大于 output、total 小于分项之和时 TypeError；to_record 输出三个驼峰键。
- `test_finish_reason_round_trip`（L69-L78）：Aborted(LlmFailure(...status=500)) 记录为 kind=aborted + failure 字段并可反向还原；Stop 记录为 {"kind": "stop"}。
- `test_stream_chunk_round_trip`（L81-L85）：FinishChunk(Stop()) 记录为 {"type": "finish", "reason": {"kind": "stop"}}。
- `test_generate_options_rejects_empty_messages`（L88-L90）：messages=() 抛 TypeError。
- `test_tool_schema_detaches_parameters`（L93-L99）：外部修改不影响 schema.parameters，写冻结参数抛 TypeError。
- `test_call_config_equals_compares_stop`（L102-L107）：stop 相同才相等。
- `test_tool_call_delta_accepts_an_empty_name`（L110-L112）：name="" 合法。
- `test_user_message_rejects_reasoning`（L115-L117）：用户消息含 ReasoningBlock 抛 TypeError。
- `test_attempt_accumulator_success_and_aborted_prefix`（L120-L134）：成功时 kind=success 且 content 为 TextBlock("ok")；中止时 kind=aborted 且 visible_blocks 保留部分文本。

## 依赖与契约
- 依赖 bookfriend.harness.llm 的 AssistantMessage、AttemptAccumulator、FinishChunk、GenerateOptions、LlmCallConfig、LlmFailure、ModelMessageSource、各块类型与记录函数（call_config_equals、chunk_from_record/to_record、finish_from_record/to_record），以及 errors.ABORTED。
- 记录契约为驼峰命名（inputTokens/outputTokens/totalTokens、replayState）；Aborted 记录含 failure{message, code, status}。
- 纯内存测试。

## 风险与边界
- 断言记录键名与嵌套结构，序列化格式演进（例如新增字段）会使等值断言失败。
- TokenUsage 一致性规则（total 与分项关系）是隐式契约，仅通过 TypeError 验证。
- 未覆盖 cacheReadTokens/cacheWriteTokens 在 round trip 中的保留（仅 usage 校验一侧出现）。
