# src/bookfriend/harness/llm/adapters/anthropic_messages.py
- sha256: 67019fbc0f6ea3fe9794d517fc631e714f2f2a6e35b74f9349a1b035bf5c27be
- category: code
- loc: 283
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现 Anthropic Messages 协议的 LLM 适配器（注释说明供 DeepSeek 与 MiMo 路由共用）。
- 装配端点、鉴权头与请求体，发起 SSE 流式请求并把事件翻译为 StreamChunk。
- 统一把 HTTP 失败、传输异常、空闲超时与取消映射为 LlmError 错误码。

## 关键实现
- `AnthropicMessagesConfig`（L47-L87）：provider / display_name / messages_base_url / api_key / auth_style / headers / request_timeout_s(120) / stream_idle_timeout_s(360) / max_output_tokens(65536) / models / retry_policy / supports_output_effort / extra_body；构造时校验非空、鉴权风格枚举、超时与 max_output_tokens 为正；`model()`（L86-L87）按 id 查找模型配置。
- `AnthropicMessagesAdapter.__init__`（L91-L97）：默认使用 UrllibHttpTransport；`provider_info`（L99-L103）与 `provider_retry_policy`（L105-L106）暴露元数据与重试策略。
- `resolve_model`（L108-L137）：未配置模型时回退为 text 模态、默认 max_output_tokens；已配置时透传 context_window、reasoning_efforts、system_prompt_update、tool_update 等。
- `prepare_call`（L139-L148）/`stream`（L150-L151）：返回 PreparedAdapterCall 并把流式生成委托给 `_generate`。
- `_generate`（L153-L224）：组合调用方 token 与 IdleWatchdog token（L156-L158）；POST 请求带 request_timeout_s 与 read_timeout_s；非 2xx 走 `http_failure`；用 `parse_event_stream` 解析并以 `watchdog.pulse` 作为活动回调，事件经 `translate_messages` 转为 StreamChunk；异常分支按 watchdog.timed_out → TIMEOUT、caller.cancelled → ABORTED 优先映射，TransportError 交给 `transport_failure`，其余包装为 TRANSPORT；finally 关闭响应与 watchdog。
- `_body`（L226-L233）：`serialize_request` 注入 max_tokens（缺省用配置值）与 supports_output_effort，再经 `body_for` 合并 extra_body 等配置。
- `_endpoint`（L235-L241）：去尾部斜杠；已以 /messages 结尾直接使用；path 不以 /v1 结尾时补 /v1，再拼 /messages。
- `_headers`（L243-L260）：固定 Content-Type、Accept: text/event-stream、anthropic-version: 2023-06-01；按 auth_style 写入 Authorization / x-api-key / api-key；最后合并配置 headers。
- `_require_provider`（L262-L268）不匹配抛 INVALID_REQUEST；`_require_credential`（L270-L280）api_key 为空且配置头中无凭证头时抛 MISSING_CREDENTIAL。

## 依赖与契约
- 依赖 `..adapter`（LlmAdapter、PreparedAdapterCall）、`..cancel`（CancelToken、IdleWatchdog）、`..config.LlmModelConfig`、`..errors` 错误码、`..retry.RetryPolicy`、`..sse.parse_event_stream`、`..transport`（HttpRequest/HttpResponse/HttpTransport/TransportError/UrllibHttpTransport）、`..types`（GenerateOptions、LlmProviderInfo、LlmResolvedModelInfo、StreamChunk）、`.common`（body_for、http_failure、read_body、transport_failure）、`.messages_serialize.serialize_request`、`.messages_translate.translate_messages`。
- 协议契约：SSE 事件流 + anthropic-version 头；错误必须为 LlmError（带 code），以便重试层按 DEFAULT_RETRYABLE_CODES 判定。

## 风险与边界
- `_endpoint` 依赖 /v1 与 /messages 后缀启发式，base_url 形态异常（如自带其他路径前缀）会拼出非预期地址。
- 异常映射存在优先级：先看 watchdog 超时、再看调用方取消，最后才按原始错误类型分类，可能掩盖底层错误码（cause 保留）。
- 判断凭证时仅识别 authorization / x-api-key / api-key 三类头，其他自定义鉴权头不参与校验。
