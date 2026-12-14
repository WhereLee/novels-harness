# src/bookfriend/harness/llm/adapters/openai_chat.py
- sha256: 0dc925f6aab918d35c0dbfd900f0ca971a1ff281b44fc3177ce18d250a5e59a9
- category: code
- loc: 496
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现 OpenAI Chat Completions 协议的 `LlmAdapter`，把 harness 的统一消息/工具结构翻译成 `/chat/completions` 请求体。
- 以 SSE 流式消费响应，并把 `delta` 片段（文本、推理、工具调用、usage、finish_reason）翻译为统一的 `StreamChunk` 事件序列。
- 负责凭据缺失、HTTP 非 2xx、流空闲超时、调用方取消等错误的归一化。

## 关键实现
- `_Block`（L72-L80）：流内累积块，记录 index、kind、text、tool_id、tool_name、args、closed；文本固定 index 0、推理固定 index 1、工具块从 2 起。
- `OpenAIChatAdapter.__init__`（L84-L90）：保存 `LlmProviderConfig`，transport 默认为 `UrllibHttpTransport`。
- `provider_info` / `provider_retry_policy` / `resolve_model`（L92-L129）：直接把配置映射为 `LlmProviderInfo`、重试策略与 `LlmResolvedModelInfo`；模型未配置时用配置默认 max_output_tokens 兜底并仅声明 text 模态。
- `prepare_call` / `stream`（L131-L143）：返回 `PreparedAdapterCall(model=..., stream=self.stream)`，`stream` 直接委托 `_generate`。
- `_payload`（L145-L218）：system/developer 消息压平成 `system` 角色，user/assistant/tool 分别映射；assistant 的 `tool-call` 块转成 `tool_calls` 数组（L160-L171）；未知角色抛 `INVALID_REQUEST`（L186-L189）。恒定 `stream=True`，按配置加 `stream_options.include_usage`，可选 temperature/stop/reasoning_effort/tools，并把 `extra_body` 覆盖进 payload（L216-L217）。
- `_generate`（L220-L286）：`_require_credential` 后构造 `IdleWatchdog` 并把调用方 token 与 watchdog token 合并（L224）；发 POST 到 `base_url + /chat/completions`，非 2xx 走 `http_failure`；SSE 解析时用 `watchdog.pulse` 刷新空闲计时（L242）。三类异常分支（LlmError/TransportError/其他）都优先判定空闲超时（TIMEOUT）与调用方取消（ABORTED），finally 关闭响应与 watchdog。
- `_require_credential`（L288-L294）：无 api_key 且 headers 中没有 authorization 时抛 `MISSING_CREDENTIAL`。
- `_translate`（L296-L424）：逐事件 `cancel.raise_if_cancelled()`；`[DONE]` 前若从未收到 finish_reason 抛 `STREAM_CLOSED`；payload 带 error 时抛 `provider_error`；choices 非数组或工具调用 index 非整数抛 `MALFORMED_RESPONSE`；finish 之后再出现内容也判 malformed（L338-L347）。推理文本兼容 `reasoning_content` 与 `reasoning` 两个键（L348-L350），首个片段时发 `BlockStart`。
- 工具调用累积（L364-L414）：用 `2 + item.index` 作为槽位，首片记录 id/name 并发 `BlockStart` 与空参数 `ToolCallDelta`；后续片段追加 name 与 arguments 并发增量事件。
- `_settle`（L426-L476）：为未关闭的文本/推理/工具块补发 `BlockEnd`（工具参数缺失时 id 兜底为 `call-{index}`）；`content_filter` 分支先取 `_finish_reason`，而该函数对 content_filter 直接抛 `CONTENT_REFUSED`，因此该分支必然以异常结束；非 MaxTokens 时对每个工具块调用 `tool_text` 校验名称与参数 JSON（L462-L470）；三类块都为空抛 `EMPTY_RESPONSE`；最后发 `UsageChunk` 与 `FinishChunk`。
- `_finish_reason`（L478-L493）：stop→`Stop`、tool_calls→`ToolCalls`、length→`MaxTokens`、content_filter→抛 `CONTENT_REFUSED`、其他→`INVALID_RESPONSE`。

## 依赖与契约
- imports：`..adapter`（`LlmAdapter`、`PreparedAdapterCall`）、`..cancel`（`CancelToken`、`IdleWatchdog`）、`..config.LlmProviderConfig`、`..errors` 错误码常量、`..sse.parse_event_stream`、`..transport`（`HttpRequest`/`HttpResponse`/`HttpTransport`/`TransportError`/`UrllibHttpTransport`）、`..types` 全部统一消息与 chunk 类型、`..usage.normalize_chat_usage`、`.common` 的请求/错误/文本辅助函数。
- 与 `common.py` 的契约：`endpoint`/`headers_for`/`body_for`/`read_body`/`http_failure`/`provider_error`/`sse_json`/`ensure_object`/`text_of`/`tool_text`/`transport_failure`。
- 配置键：`base_url`、`api_key`、`headers`、`max_output_tokens`、`include_usage`、`request_timeout_s`、`stream_idle_timeout_s`、`retry_policy`、`display_name`、`provider`。
- 协议：请求为 OpenAI Chat Completions JSON；响应为 `data: {...}` 的 SSE 事件流，以 `[DONE]` 结束；工具调用按 `index` 分片。

## 风险与边界
- `_settle` 的 content_filter 分支（L455-L458）调用 `_finish_reason` 必抛 `CONTENT_REFUSED`，该分支内先 yield 的 `UsageChunk` 是唯一可观察副作用，分支本身不可达至 FinishChunk。
- 工具块按 `2 + index` 固定槽位，若模型复用同一 index 但属于另一个调用，会被合并成一个块（代码只按 index 归并，未按 id 去重）。
- `_payload` 中 assistant 只保留 text 拼接结果作为 content，多模态/图片块不会发送，也不报错。
- `resolve_model` 对未配置模型不校验 context_window（为 None），依赖上层容错。
- `_translate` 对 `choices` 为空列表的事件直接忽略，若服务端只回 usage 事件仍可通过；但 finish_reason 缺失时会以 `STREAM_CLOSED` 结束。
- 未发现显式死代码，但 `tool_text` 的返回值被丢弃，仅起校验作用，属于隐式校验契约。
