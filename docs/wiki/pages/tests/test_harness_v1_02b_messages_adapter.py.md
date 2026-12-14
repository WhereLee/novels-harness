# tests/test_harness_v1_02b_messages_adapter.py
- sha256: 53fda4be6c4a84c1fa12c08ad221bbfad8fa87c44bc9c7b134147289174ce588
- category: test
- loc: 293
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 AnthropicMessagesAdapter 的端点拼接、三种鉴权头形状与请求体（model/thinking/stream/output_config）。
- 覆盖凭证缺失（含空白 key、空头值）在发请求前失败，以及 HTTP/传输层错误分类。
- 覆盖 provider 名不匹配拒绝与 LlmRuntime 注册后的端到端流式输出。

## 关键实现
- `FakeResponse`/`FakeTransport`/`FailingTransport`（L26-L92）：按 5 字节分块迭代 SSE 体；FailingTransport 直接抛 TransportError。
- `sse`/`text_stream`（L52-L82）：构造 message_start → content_block_start/delta/stop → message_delta(end_turn) → message_stop 的完整文本流。
- `EFFORTS`/`config`/`options`（L95-L137）：为 deepseek-flash 与 mimo-v2.6-flash 提供 off/low/high/max 四档 effort，可配置 base、auth_style、supports_output_effort。
- `test_deepseek_endpoint_auth_and_body`（L140-L153）：URL 为 https://api.deepseek.com/anthropic/v1/messages，Authorization: Bearer key，anthropic-version: 2023-06-01，thinking=disabled，stream=True。
- `test_mimo_token_plan_endpoint_and_no_output_effort`（L155-L171）：token-plan 域名拼接正确且无 output_config。
- `test_auth_styles`（L174-L183）：x-api-key 与 api-key 两种头名各自带上原始 key。
- `test_full_v1_or_messages_base_is_not_duplicated`（L185-L193）：base 已含 /v1 或 /v1/messages 时不再重复拼接。
- `test_http_error_is_classified`（L196-L204）：429 + rate_limit_error 映射 RATE_LIMIT。
- `test_missing_credential_fails_before_request`（L207-L218）与 `test_whitespace_api_key_is_missing`（L250-L261）：空/空白 key 判 MISSING_CREDENTIAL 且 transport.requests 为空。
- `test_transport_timeout_is_classified`/`test_transport_cancel_is_classified`（L221-L238）：TransportError(timeout/cancelled) 映射 TIMEOUT/ABORTED。
- `test_adapter_rejects_a_different_provider_name`（L241-L247)：provider 不匹配判 INVALID_REQUEST 且不发请求。
- `test_credential_check_ignores_empty_header_values`（L264-L276）：headers.authorization 仅为空白不视为凭证。
- `test_runtime_streams_through_messages_adapter`（L279-L293）：LlmRuntime 注册后末帧为 FinishChunk(Stop())，请求 URL 与 model 正确。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.adapters（AnthropicMessagesAdapter/AnthropicMessagesConfig）、harness.llm（FinishChunk/GenerateOptions/LlmError/LlmRuntime/Stop/TextBlock/UserMessage）、harness.llm.transport（HttpRequest/HttpResponse/TransportError）、harness.llm.config.LlmModelConfig、harness.llm.types.ReasoningEffort、harness.llm.cancel.CancelToken。
- 传输契约：open(request, cancel) 返回带 status/headers/iter_bytes/close 的响应，或抛 TransportError(kind)。

## 风险与边界
- 未使用真实网络：域名与头形状仅由 FakeTransport 记录比对，不验证真实服务端兼容性。
- 依赖固定 URL 拼接规则与头名集合，切换供应商或代理网关时需同步修改断言。
- 未覆盖 SSE 事件乱序、缺 message_stop、content_block 多索引等异常流。
