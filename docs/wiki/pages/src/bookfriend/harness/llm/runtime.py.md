# src/bookfriend/harness/llm/runtime.py
- sha256: 23af60db7bbc38a1e42361110c5b4888b2a9956e68e68755557b4cf0618aface
- category: code
- loc: 480
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 维护 provider → adapter 的路由注册表（`LlmRuntime`），支持一次性注册、原子替换与释放。
- 把 `LlmCallConfig` 解析为一次可派发的调用：校验 adapter 返回的模型元数据，补全 max_tokens 与 reasoning effort。
- 提供 `PreparedLlmCall`（仅可派发一次、派发前校验配置未变）与统一的流式执行入口，把异常收敛为 `failure_finish` 终止块。
- 在跨 adapter 转发前剥离不可重放的 assistant 状态（`replay_state`）。

## 关键实现
- `AdapterRegistration`（L38-L42）：不可变三元组 adapter/provider 信息/重试策略；`PreparedDispatch`（L45-L50）：注册信息 + 已解析配置 + 模型信息 + 派发函数。
- `PreparedLlmCall.__init__`（L56-L73）：暴露 config、retry_policy、context_window、input_modalities、system_prompt_update、tool_update、adapter_defaults，内部持 `_dispatch_lock` 与 `_dispatched`。
- `PreparedLlmCall.stream`（L75-L88）：持锁检查是否已派发（否则 `INVALID_PREPARED_CALL`），再用 `call_config_equals` 校验传入 options 与已解析配置一致，通过后置位并转 `_stream_with_registration`。
- `AdapterRegistrationHandle`（L91-L141）：构造时在 runtime 锁内 `_replace(providers)`；`dispose` 幂等（L107-L116），只删除仍指向自身 adapter 的 provider；`replace` 在已释放后抛 `REGISTRATION_DISPOSED`，允许空列表。`_replace`（L127-L141）先移除旧的自身路由，再写入新注册。
- `LlmRuntime.__init__`（L147-L149）：`dict` 路由表 + `RLock`。
- `register_adapter`（L151-L158）：非 `LlmAdapter` 实例直接 `TypeError`；`list_providers`（L160-L165）锁内返回 provider 信息元组拷贝。
- `prepare_call`（L170-L214）：前后都检查 cancel；取注册后调用 `adapter.prepare_call`，`_normalize_model_info` 校验元数据，`configure` 回调不得改 provider/model（L192-L197），`_resolve_call_config` 补全配置，并记录 adapter_defaults（哪些字段是由 adapter 默认值填充的），最终构造 `PreparedDispatch`。
- `_registration`（L219-L227）：未注册 provider 抛 `NO_ADAPTER`。
- `_prepare_routes`（L229-L291）：禁止传入裸 str（`INVALID_ADAPTER`）、默认至少一条路由（allow_empty 时才允许空）；逐个 provider 校验非空字符串、不重复、未被他人占用（`DUPLICATE_ADAPTER`）；`provider_info` 必须是 `LlmProviderInfo` 且 id 与 name 匹配；`provider_retry_policy` 为 None 时用默认 `RetryPolicy()`，类型不符抛错。
- `_normalize_model_info`（L293-L328）：校验返回类型、provider/id 与请求一致、name 非空、context_window > 0、default_max_tokens > 0，否则分别抛 `INVALID_MODEL_INFO`/`INVALID_MODEL_CONTEXT`/`INVALID_MODEL_MAX_TOKENS`。
- `_resolve_call_config`（L330-L363）：max_tokens 缺省时取 `model_info.default_max_tokens`；显式 requested reasoning_effort 不属于模型能力列表时抛 `UNSUPPORTED_REASONING_EFFORT`，未指定则取模型默认值，默认值非法同样抛错。
- `_stream_with_registration` / `_adapter_stream`（L365-L450）：prepared 为 None 时即席解析配置，否则复用并再次校验 `call_config_equals`；`resolved_options` 用解析后的 reasoning_effort/temperature/max_tokens/stop 替换（L404-L414），再经 `_for_adapter` 投影；建立迭代器后逐块透传，遇到 `FinishChunk` 立即返回；初始化或迭代中的任何异常都转成 `failure_finish(error, cancelled=...)` 后结束；finally 关闭底层迭代器（吞掉关闭异常）。
- `_for_adapter`（L452-L472）：对带 `replay_state` 的 `AssistantMessage`，查其 `source.provider` 的注册是否就是当前 adapter，不是则 `without_replay_state()` 清空，并按需 `replace` 生成新 options。

## 依赖与契约
- imports：`.adapter.LlmAdapter`、`.cancel.CancelToken`、`.errors` 的多个错误码与 `failure_finish`、`.retry.RetryPolicy`、`.types`（消息/chunk/config 及 `call_config_equals`）。
- 对 adapter 的契约：提供 `provider_info`、`provider_retry_policy`、`prepare_call`、`stream`；返回 `PreparedAdapterCall`（含 model 与 stream）。
- 对调用方契约：`PreparedLlmCall` 只能派发一次；`GenerateOptions` 的业务字段必须与 prepared 时的配置相等；`configure` 不得改 provider/model。
- 数据契约：`LlmResolvedModelInfo` 的 `id` 必须等于请求的 model，`provider` 必须等于注册 provider。

## 风险与边界
- `_for_adapter` 的 provider 查表用 `self._lock`，但注册可能已被 dispose；查不到时一律剥离 replay_state，属于保守降级。
- `failure_finish` 把一切异常（含编程错误）都转成流终止块，调用方只能从 FinishChunk 读错误，异常栈会丢失。
- `PreparedLlmCall.stream` 在锁内完成检查后即释放锁，真正的派发在锁外；两个线程同时调用时第二个必失败，但派发本身没有并发保护要求。
- `_resolve_call_config` 只在 reasoning_effort 上做能力校验，temperature/stop 未做范围校验。
- dispose 后旧 handle 的 `_owned` 已清空，无法恢复；若外部保留被删除 provider 的引用，后续调用只能得到 `NO_ADAPTER`。
- 未发现显式死代码。
