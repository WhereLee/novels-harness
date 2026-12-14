# tests/fixtures/responses_mimo_stream.sse
- sha256: 4724c8b5f1c2b6be422f99575170bff23a955a7ae09c563826b94d07c0ae8186
- category: test
- loc: 8
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供 mimo responses 协议（非 chat/messages）的流式事件录制样本。
- 覆盖函数调用参数分片、推理文本与输出文本增量、结束事件的 usage 汇总。
- 作为 responses 协议解析的离线夹具数据。

## 关键实现
- L1 response.created：流开始事件，无负载。
- L2 response.output_item.added：新增 function_call 项，id 为 fc_1、name 为 search_text、call_id 为 call_1、arguments 为空串。
- L3-L4 response.function_call_arguments.delta：两段增量拼接为 '{"pattern":"信"}'（分别为 '{"pattern":' 与 '"信"}'）。
- L5 response.function_call_arguments.done：回传完整 arguments 字符串与 call_id/name。
- L6 response.reasoning_text.delta 为 "先查信。"；L7 response.output_text.delta 为 "我先翻一下。"，验证推理与可见文本分别增量下发。
- L8 response.completed：status 为 completed，usage 含 input_tokens=20、input_tokens_details.cached_tokens=7、output_tokens=12、output_tokens_details.reasoning_tokens=7。全文件无空行分隔，每行一个 SSE data 帧。

## 依赖与契约
- 事件名契约：response.created、response.output_item.added、response.function_call_arguments.delta/done、response.reasoning_text.delta、response.output_text.delta、response.completed。
- 期望 usage 折算：input 20、cached 7、output 12、reasoning 7，可由归一化逻辑推导为 input_tokens=13。
- 纯数据文件，无 import；供 responses 流解析相关测试按 fixtures 相对路径读取。

## 风险与边界
- 本批次内未见对该文件的直接引用（未发现明确证据表明具体消费方，仅从协议形态判断用途）。
- 帧之间无空行，严格依赖 parser 对行内 data 前缀的容错。
- 只含单工具调用，未覆盖多项并行、失败事件与 arguments 非法 JSON。
