# tests/fixtures/messages_deepseek_stream.sse
- sha256: f2cf28bf21ddd51f97ed8d3490e19fa2cb5e1fda57ce0ce0f6c90ad77e1b1e8e
- category: test
- loc: 28
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供 deepseek messages 流式响应的离线录制样本，供 V1-02b 一致性用例回放。
- 覆盖 message_start/内容块增量/签名增量/message_delta 的完整序列。
- 携带 usage（含 cache_read 与 thinking_tokens）以便校验 token 归一化。

## 关键实现
- L1 message_start：model 为 deepseek-flash，usage 含 input_tokens=169、cache_creation_input_tokens=0、cache_read_input_tokens=128、output_tokens=0。
- L3-L11 推理块 index=0：content_block_start 为 thinking 块，L7 thinking_delta 文本 "Let me think."，L9 signature_delta 为 "fixture-signature"，L11 content_block_stop。
- L13-L17 文本块 index=1：start 为 text 块，L15 text_delta 为 "I'll call echo."，L17 stop。
- L19-L23 工具块 index=2：tool_use(id=call_fixture, name=echo)，L21 input_json_delta 分片 '{"text": "ok"}'，L23 stop。
- L25 message_delta：stop_reason 为 tool_use，usage 汇总 output_tokens=74 且 output_tokens_details.thinking_tokens=18；L27 message_stop 收尾。每帧之间以空行分隔，符合 SSE 分帧。

## 依赖与契约
- 消费方：tests/test_harness_v1_02b_conformance.py 的 parametrize 用例，Config 期望 blocks 为 ReasoningBlock("Let me think.")、TextBlock("I'll call echo.")、ToolCallBlock("call_fixture","echo",'{"text": "ok"}')。
- 期望 usage：input=169、output=74、total=371、cache_read=128、cache_write=0、reasoning=18；回放块类型为 reasoning(signature)/text/tool-call。
- 文件为纯数据，无 import；由测试以 fixtures 目录相对路径读取。

## 风险与边界
- 数值与文本被一致性用例逐字断言，任何微调都会同时改动测试。
- 录制不含错误帧、超长增量切分与多工具并行，覆盖的是单工具 happy path。
- provider 名 deepseek-messages 不在本文件内出现，映射关系由消费方 parametrize 决定。
