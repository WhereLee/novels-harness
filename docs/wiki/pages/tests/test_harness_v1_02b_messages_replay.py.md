# tests/test_harness_v1_02b_messages_replay.py
- sha256: 58d565ee84fe187e7be4952f66861393288cbcb223313cbfb6b675b7ea0ee5f0
- category: test
- loc: 101
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 Messages 协议回放记录（replay envelope）的读取与逐项校验。
- 验证 provider/model 不匹配、块数量/类型错位、签名位置错误、kind/version 非法时的降级返回 None。
- 验证 on_degrade 回调能收到降级原因。

## 关键实现
- `message`（L19-L32）：构造含 TextBlock、ReasoningBlock、ToolCallBlock 三个内容块的 AssistantMessage，source 带 replay_state。
- `valid_replay`（L35-L46）：用 make_replay_envelope("p","m",[text, reasoning(sig), tool-call], stop_reason="end_turn") 生成记录并做 json 序列化往返，模拟持久化后读回。
- `test_read_replay_returns_index_aligned_blocks`（L49-L53）：blocks 类型序列与内容顺序一致，reasoning 块 signature 为 "sig"。
- `test_read_replay_rejects_other_provider_or_model`（L56-L58）：provider 或 model 任一不匹配返回 None。
- `test_read_replay_rejects_block_count_mismatch`（L61-L64）、`test_read_replay_rejects_block_type_mismatch`（L67-L70）：块数被截断或首块类型被改为 reasoning 时返回 None。
- `test_read_replay_rejects_signature_on_non_reasoning_block`（L73-L76）：text 块携带 signature 视为非法。
- `test_read_replay_rejects_bad_kind_or_version`（L79-L85）：response.kind 非预期值或 version=2 返回 None。
- `test_read_replay_rejects_boolean_version`（L88-L93）：version=True（布尔被当整数）同样拒绝，并断言 on_degrade 收到至少一条原因。
- `test_read_replay_degrades_with_callback`（L96-L101）：response.provider 被改为 other 时返回 None 且回调被触发。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.adapters.messages_replay 的 MessagesReplayBlock/make_replay_envelope/read_replay，以及 bookfriend.harness.llm 的 AssistantMessage/ModelMessageSource/ReasoningBlock/TextBlock/ToolCallBlock。
- 记录结构契约：response 内嵌 kind、version、provider、model 字段，blocks 数组与 message.content 按下标一一对应。

## 风险与边界
- 断言依赖记录字段名（blocks/response.kind/response.version）与布尔特判规则，schema 演进会集中破坏。
- 用例直接改写 replay 字典的局部字段，未覆盖 stop_reason 不一致等其它组合。
- on_degrade 只断言列表非空，不校验原因文案。
