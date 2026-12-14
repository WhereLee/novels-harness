# src/bookfriend/harness/llm/compat.py
- sha256: a742a583a15ed7045db67496fbe2c032dba2459d7f44295973222c5cadb6c91a
- category: code
- loc: 436
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供遗留形状的 `ChatClient.chat(messages, ...)` 接口，供 librarian、评估、prior 选择、book map、profile 等知识侧调用方继续使用。
- 把 OpenAI 风格的 messages/tools 字典翻译为 harness 的 `RequestMessage`/`ToolSchema`/`GenerateOptions`，并把流式 chunk 装配回 `LLMResponse`。
- 实现 responses 协议优先、chat completions 协议回退的路由，以及一批全局计数器。

## 关键实现
- `_Provider` / `_Model` Protocol（L37-L48）：只要求 name/base_url/api_key/timeout/stream_timeout/max_output_tokens 与 model 字段，避免依赖旧 LLM 类型。
- `_CompatAbort`（L50-L53）：携带 "cancelled" 或 "deadline" 的内部控制异常。
- 计数器（L56-L82）：`_COUNTERS` 含 primary/fallback/protocol_fallback/circuit_open 等键，`_inc_counter` 加锁累加，`llm_counters()` 返回副本；`circuit_snapshot()` 固定返回空 dict（L81-L82）。
- `ToolCall`（L85-L89）与 `LLMResponse`（L92-L104）：后者含 content/tool_calls/annotations/token 统计/finish_reason/usage/latency_ms/reasoning 等字段。
- `_provider_config`（L107-L117）：把旧 provider 映射为 `LlmProviderConfig`，stream_idle_timeout 缺省回退 timeout；provider 名为 `mimo` 时注入 `headers={"api-key": ...}`（L116）。
- `_text_of`（L120-L131）：兼容 str、`[{"text": ...}]` 列表与 None。
- `_tool_schemas`（L134-L155）：只保留 `type=="function"` 且 name 非空的工具，parameters 非 dict 时用 `{}`；全部被过滤时返回 None。
- `_request_messages`（L158-L211）：system/developer 都映射为 `SystemMessage`；user 映射 `UserMessage`；assistant 拼接文本块与 `ToolCallBlock`（arguments 缺省 `"{}"`），无块则跳过；tool 要求非空 `tool_call_id`，否则跳过；assistant 消息的 `ModelMessageSource` 填 provider/model。
- `_Client.__init__`（L217-L238）：为同一 provider 注册两个路由 id（原名给 `OpenAIResponsesAdapter`，`{name}-chat` 给 `OpenAIChatAdapter`），构建 `RoutePlan` 为两条 `Route`；`protocol` 初始为 "responses"。
- `_collect`（L260-L315）：用 `BlockAssembler` 逐块装配，期间检查 `cancel_check()` 与 `deadline`（超时抛 `_CompatAbort`），把 TextDelta/ReasoningDelta 转发给回调；结束后从 assembler 取 usage、ToolCallBlock、TextBlock、reasoning 块与 finish，把 finish.kind 映射为旧 finish_reason（L296-L302）。
- `chat`（L317-L399）：先翻译消息（空则 `INVALID_REQUEST`），递增 primary_attempts，走 responses 路由；捕获 `LlmError` 后若已向前端发出过任何 delta 则记 `protocol_fallback_skipped` 并原样抛出（避免重复内容）；否则递增 protocol_fallback_attempts，改用 chat 路由重试，成功后置 `protocol="chat_completions"` 并记录 `last_fallback_reason`（截断 200 字符）；再次失败记 failures 并抛出。
- `make_client` / `make_resilient_client`（L408-L425）：忽略 protocol/fallback/fallback_model 参数，直接返回 `ChatClient`。

## 依赖与契约
- imports：`threading`、`time`、`dataclasses`、`typing`，`.adapters`（`OpenAIChatAdapter`、`OpenAIResponsesAdapter`）、`.config.LlmProviderConfig`、`.errors.LlmError`、`.runtime.LlmRuntime`、`.types` 消息与配置类型、`.assembler.BlockAssembler`、`.fallback`（`Route`、`RoutePlan`）。
- 对外契约（`__all__`，L428-L436）：`ChatClient`、`LLMResponse`、`ToolCall`、`circuit_snapshot`、`llm_counters`、`make_client`、`make_resilient_client`。
- 对旧调用方的字段契约：`LLMResponse.content/tool_calls/prompt_tokens/completion_tokens/finish_reason/reasoning` 等保持不变。
- 工具 schema 契约：仅接受 OpenAI function 工具形态，其他形态静默丢弃。

## 风险与边界
- `ChatClient` 类级 `protocol = "chat_completions"`（L405）会被 `_Client.__init__` 的实例属性 "responses" 覆盖，类属性的声明与实际行为相反，容易误读。
- `chat` 的 `tool_choice` 被显式丢弃（L331），调用方传的强制工具选择不会生效；`extra_body` 原样透传给两个协议适配器，键冲突风险由适配器承担。
- 回退只覆盖 `LlmError`；`_CompatAbort`（取消/超时）不走回退，符合预期但未在文档中声明。
- `circuit_snapshot()` 恒返回空 dict，`circuit_open`、`fallback_attempts`、`fallback_success`、`fallback_failures` 四个计数器在本文件内从未递增，属于只增不用的统计位。
- `_request_messages` 对非法 role 与缺 tool_call_id 的消息静默跳过，可能把调用方错误变成"消息缺失"的隐性行为。
- 每个 `_Client` 实例都会新建 `LlmRuntime` 并注册两个适配器，客户端数量多时重复注册开销与 adapter 生命周期各自独立。
