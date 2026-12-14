# tests/fixtures/messages_mimo_stream.sse
- sha256: 8eaba58ccbe7a2b60c1198160a2dc760522ed212eb060f52323fba51e971c8ec
- category: test
- loc: 20
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供 mimo messages 流式响应的离线录制样本，供 V1-02b 一致性用例回放。
- 覆盖无文本块、仅推理块 + 工具调用块的精简序列。
- 携带 cache_read_input_tokens 便于校验缓存计数归一。

## 关键实现
- L1 message_start：model 为 mimo-v2.6-flash，usage 含 input_tokens=25、output_tokens=0、cache_read_input_tokens=64。
- L3-L9 推理块 index=0：thinking 块 start，L5 thinking_delta 文本 "Thinking."，L7 signature_delta 为 "fixture-signature"，L9 stop。
- L11-L15 工具块 index=1：tool_use(id=call_fixture, name=echo)，L13 input_json_delta 分片 '{"text": "ok"}'，L15 stop。
- L17 message_delta：stop_reason 为 tool_use，usage 汇总 input_tokens=25、output_tokens=37、cache_read_input_tokens=64；L19 message_stop 结束。帧间空行符合 SSE 分帧要求。

## 依赖与契约
- 消费方：tests/test_harness_v1_02b_conformance.py 的参数化用例，期望 blocks 为 ReasoningBlock("Thinking.") 与 ToolCallBlock("call_fixture","echo",'{"text": "ok"}')。
- 期望 usage：input=25、output=37、total=126、cache_read=64；回放块类型为 reasoning(signature)/tool-call。
- 纯数据文件，无 import，由测试以 fixtures 相对路径读取。

## 风险与边界
- 无 text 块，因此不覆盖文本增量与文本+工具并存的顺序组合。
- 数值与文本被一致性用例逐字断言，改动需两侧同步。
- 不含错误帧与 usage 缺失场景，属于 happy path 录制。
