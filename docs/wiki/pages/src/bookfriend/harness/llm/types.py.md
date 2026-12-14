# src/bookfriend/harness/llm/types.py
- sha256: fe58cfc24cd0b8f71fc42645b0f50b5d565f497ea31ac7ac0995ad883e49bbe1
- category: code
- loc: 879
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 harness 运行时与 Provider 无关的 LLM 值类型：内容块、消息、请求信封、流式 chunk、结束原因与 token 记账。
- Provider 适配器把各自线格式翻译成本模块类型，运行时不对具体协议分支。
- 同时提供 `to_record`/`from_record` 一类的持久化记录转换，供会话事件 JSON 落盘与回读。

## 关键实现
- `_require_str/_require_int/_optional_int/_require_index`（L23-L44）：统一类型校验，bool 被显式排除在 int 之外。
- `_freeze_block`（L47-L62）与 `_freeze_blocks`（L65-L66）：把 dict 形式的内容块升级为 `TextBlock`/`ReasoningBlock`/`ToolCallBlock`；`_freeze_request_message`（L69-L101）按 role 把 dict 消息升级为对应消息类。
- `TextBlock`/`ReasoningBlock`/`ToolCallBlock`（L104-L158）：frozen dataclass；tool-call 的 name 允许为空（L143-L146），以便 max-token 截断时仍可表示被丢弃的调用。
- `ModelMessageSource`（L161-L187）：assistant 的 provider/model 归属，replay_state 经 `freeze_json` 冻结。
- 消息类（L190-L291）：user/system/developer/tool 消息只允许 text 块；user 用 text 块校验（L196-L199），tool 结果要求 tool_call_id 非空。
- `ToolSchema`（L300-L320）：parameters 冻结为 Mapping，defer_loading 序列化为 deferLoading。
- `LlmResolvedModelInfo`（L346-L387）：校验 context_window ≥1、input_modalities 仅 text/image、reasoning effort id 唯一且默认值必须已列出。
- `LlmCallConfig.__post_init__`（L398-L416）：temperature 必须有限数值，max_tokens ≥1，stop 元组化。
- `call_config_equals`（L425-L438）：字段级比较，stop 为 None 时用同一性判断。
- `GenerateOptions.__post_init__`（L457-L490）：消息非空、逐条冻结，并用内建 `LlmCallConfig` 复核采样参数后写回。
- `LlmFailure`（L493-L525）：code/message 必填，status 限制 100..599，providerRetryAfterMs ≥1。
- `TokenUsage.__post_init__`（L537-L556）：reasoning_tokens 不得超过 output_tokens，total 必须覆盖输入+输出+缓存计数。
- `ReplayEnvelope`（L574-L592）：把 provider 原始响应与 blocks 冻结为不可变结构。
- 结束原因（L595-L654）：`Stop`/`ToolCalls`/`MaxTokens`/`Aborted`/`Error` 联合，`finish_to_record`/`finish_from_record` 双向转换。
- 流式 chunk（L657-L785）：`BlockStart/TextDelta/ReasoningDelta/ToolCallDelta/BlockEnd/UsageChunk/FinishChunk`，`chunk_to_record`/`chunk_from_record`（L788-L833）按 type 分派重建。

## 依赖与契约
- imports：`dataclasses`、`typing`，以及 `..session.types.freeze_json`；`CancelToken` 仅在 TYPE_CHECKING 下引用。
- 被所有 LLM 适配器（如 `adapters/openai_responses.py`）、会话内核与工具层共同依赖，是跨层交换格式。
- record 键名（toolCallId、isError、replayState、argumentsDelta 等）即持久化 JSON 契约，`__all__`（L836-L879）列出全部公开符号。

## 风险与边界
- `UserMessage` 等消息类只接受 TextBlock（L196-L199 等），reasoning/tool-call 只存在于 assistant 与 tool 结果处，扩展 block 类型需同时改多处校验。
- `ToolCallBlock.name` 允许空串（L146），执行层必须在派发前自行拒绝，否则会以空名查注册表。
- frozen dataclass 内部只做浅冻结，parameters 依赖 `freeze_json` 深冻结；直接构造同类型 dict 字段可能绕过冻结。
- `chunk_from_record`（L792-L833）直接按下标取键（record["index"] 等），缺键抛 KeyError 而非 TypeError，错误不在本模块归一。
- `call_config_equals` 对 stop 的 None 判断用同一性（L437），语义等价但调用方需注意。
