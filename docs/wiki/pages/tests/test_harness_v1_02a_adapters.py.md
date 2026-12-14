# tests/test_harness_v1_02a_adapters.py
- sha256: 06552077262558a5c6bd29c00fa72890357be7569672ce7679ea85dee9734050
- category: test
- loc: 509
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 OpenAI Responses 与 OpenAI Chat 两个 SSE 适配器的块/增量/用量/结束原因映射。
- 覆盖凭证缺失、HTTP 错误分类、空响应、流未结束、内容过滤、参数非法等失败码。
- 覆盖 LlmRuntime 透传到真实适配器的注册路径，以及 chat 请求体可配置项。

## 关键实现
- `FakeResponse`/`FakeTransport`（L26-L49）：按 3 字节切块迭代 body，记录 HttpRequest，可指定 status。
- `config`/`options`/`sse`（L52-L74）：构造 provider 配置、GenerateOptions 与以 `data: ...\n\n` 拼接并以 `data: [DONE]` 收尾的 SSE 体。
- `test_responses_adapter_emits_text_reasoning_and_usage`（L77-L142）：块序为 BlockStart/TextDelta×2/BlockEnd/BlockStart/ReasoningDelta/BlockEnd/UsageChunk/FinishChunk，BlockEnd 携带 TextBlock 全文。
- `test_responses_adapter_tool_call_and_finish`（L145-L184）：function_call 项产生 ToolCallDelta，结束原因为 tool-calls。
- `test_adapters_require_a_credential`（L187-L199）：api_key 为空时两种适配器均抛 MISSING_CREDENTIAL。
- `test_responses_adapter_http_error_is_classified`（L202-L208）：429 + rate_limit_error 映射 RATE_LIMIT 且保留 status。
- `test_responses_adapter_empty_response`（L211-L220）：仅 completed 无用量的响应判 EMPTY_RESPONSE。
- `test_runtime_streams_through_a_real_adapter`（L223-L264）：register_adapter(["p"], ...) 后 runtime.stream 输出 5 个块。
- `test_chat_usage_stream_option_is_configurable`（L267-L279）：include_usage=False 时请求体不含 stream_options。
- `test_chat_adapter_emits_text_tool_and_usage`（L282-L330）：reasoning_content、content 与 tool_calls 分片重组，usage 出现在倒数第二块。
- `test_chat_adapter_empty_response`（L333-L337）与 `test_chat_adapter_requires_done_or_finish`（L340-L344）：分别判 EMPTY_RESPONSE 与 STREAM_CLOSED。
- `test_chat_content_filter_reports_usage_before_raising`（L347-L368）：先 yield UsageChunk（total 6）再抛 CONTENT_REFUSED。
- `test_chat_adapter_rejects_a_nameless_tool_call`（L371-L392）：缺失 function.name 判 MALFORMED_RESPONSE。
- `test_chat_adapter_rejects_bad_tool_arguments_after_usage`（L395-L424）：非法 JSON 参数在用量之后抛 INVALID_TOOL_ARGUMENTS。
- Responses 结束态四例（L427-L509）：max_output_tokens→max-tokens、未知 reason→INVALID_RESPONSE、content_filter→CONTENT_REFUSED、response.failed→SERVER。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.adapters（OpenAIResponsesAdapter/OpenAIChatAdapter）、harness.llm（块类型、LlmRuntime、LlmError）、harness.llm.cancel.CancelToken、harness.llm.config.LlmProviderConfig、harness.llm.transport（HttpRequest/HttpResponse）。
- 传输层契约：open(request, cancel) 返回拥有 status/headers/iter_bytes/close 的响应对象。

## 风险与边界
- 全为假传输体断言，未覆盖真实 HTTP/TLS、重定向与分块边界；SSE 分片按 3 字节硬切，若解析器改缓冲策略断言仍稳定但覆盖不到真实网络分包。
- 断言依赖块类名列表顺序，适配器新增块类型（例如 citation）会使多个 types 相等断言失败。
- 未覆盖 reasoning 的加密 signature 或多次 tool_calls 并行索引场景。
