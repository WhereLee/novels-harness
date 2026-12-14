# src/bookfriend/harness/llm/adapters/openai_responses.py
- sha256: ac6701d3b19b45cc8dbb3c7da3a9ad771ff832acc8e0eb9a74ef9090fc22c191
- category: code
- loc: 581
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- OpenAI Responses 协议适配器：把 `GenerateOptions` 翻译为 /responses 请求体，把 SSE 事件流翻译为中性 `StreamChunk`。
- 实现模型解析（`resolve_model`）、provider 信息与重试策略暴露、凭证缺失检查、空闲看门狗与错误归一。

## 关键实现
- `_Block`（L72-L80）：流式装配中间态，记录 index/kind/累积文本/工具 id 名与参数/closed。
- `provider_info`/`provider_retry_policy`（L92-L99）：从 `LlmProviderConfig` 取 display_name 与 retry_policy。
- `resolve_model`（L101-L130）：配置未登记时回退为同 id/name、default_max_tokens 取全局上限；已登记则透传 context_window、input_modalities、reasoning_efforts 与 system_prompt_update/tool_update。
- `prepare_call`（L132-L141）：返回 PreparedAdapterCall（包含解析后的模型与 stream 函数）。
- `_payload`（L146-L231）：system/developer 消息并入 instructions（以双换行连接）；user 转 input_text、assistant 转 output_text 并把 tool-call 拆为 function_call 项（reasoning 块跳过），tool 结果转 function_call_output；固定 stream=True、store=False、max_output_tokens 回退全局；可选 temperature、reasoning.effort、tools（含 defer_loading）与 extra_body 覆盖。
- `_generate`（L233-L288）：先 `_require_credential`；组合 caller 与 IdleWatchdog token；端点 `/responses`，用 config 的 headers/body/超时构造 HttpRequest；非 2xx 走 `http_failure`；`parse_event_stream` 以 watchdog.pulse 作为活动回调；LlmError/TransportError/其他异常分别按 watchdog.timed_out、caller.cancelled 归为 TIMEOUT/ABORTED/TRANSPORT；finally 关闭响应与 watchdog。
- `_require_credential`（L290-L296）：无 api_key 且 headers 中没有 authorization 时抛 MISSING_CREDENTIAL。
- `_translate`（L298-L519）：逐事件先 `cancel.raise_if_cancelled`；`[DONE]` 前若未 finished 抛 STREAM_CLOSED；校验 SSE event 名与 payload.type 一致否则 MALFORMED_RESPONSE；error 事件转 provider_error。
- 事件映射：output_item.added 按 message/reasoning/function_call 产出 BlockStart 与首个 delta，未知 item 抛 UNSUPPORTED_CONTENT；三类 delta 事件（output_text、reasoning_summary_text、reasoning_text）累积并产 TextDelta/ReasoningDelta，closed 后忽略；function_call_arguments.delta 累积参数并产 ToolCallDelta；output_item.done 在缺失 block 时补 BlockStart，关闭块并产 BlockEnd（tool-call 无 id 时用 `call-{index}` 兜底）。
- completed/incomplete（L481-L512）：存在未关闭块抛 MALFORMED_RESPONSE；有 usage 则 `normalize_responses_usage` 并产 UsageChunk；按 `_finish_reason` 判定原因，非 MaxTokens 时对每个 tool-call 调 `tool_text` 做参数校验（预检）；无任何块且 Stop 时抛 EMPTY_RESPONSE；产 FinishChunk 并返回。
- `_index`（L521-L536）：优先 output_index，否则按 item id 映射回退 0，并回写 item_index。
- `_content_text`/`_reasoning_text`（L538-L561）：拼接 output_text/text 片段与 summary/content 文本。
- `_finish_reason`（L563-L578）：completed 时有工具块为 ToolCalls 否则 Stop；incomplete 时 max_output_tokens 为 MaxTokens、content_filter 抛 CONTENT_REFUSED，其余抛 INVALID_RESPONSE。

## 依赖与契约
- imports：`..adapter`（LlmAdapter/PreparedAdapterCall）、`..cancel`（CancelToken/IdleWatchdog）、`..config`、`..errors` 错误码、`..sse.parse_event_stream`、`..transport`（HttpRequest/UrllibHttpTransport 等）、`..types` 值类型、`..usage.normalize_responses_usage`、`.common` 共享 helper。
- 请求契约：input 项类型 input_text/output_text/function_call/function_call_output；响应 SSE 事件名与 payload.type 必须一致。
- 被 harness 的 LLM 客户端按 provider 协议注册选用（具体注册点未在本文件出现）。

## 风险与边界
- `_translate` 对未知事件类型静默跳过（无 else 分支），协议新增事件不会报错也不会报缺失。
- 空块列表 + Stop 视为 EMPTY_RESPONSE（L505-L509），模型只回 reasoning 无文本时可能被误判。
- `_payload` 中 extra_body 在末尾 `payload.update`（L229-L230），可覆盖 model/input 等关键键，属信任调用方输入。
- 工具调用参数用 `tool_text` 预检（L496-L504），非法 JSON 会在适配器层直接失败而非交给执行管线。
- 空闲超时依赖 watchdog.pulse 收到字节活动，长时间无事件但连接存活会触发 TIMEOUT。
