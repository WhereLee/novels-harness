# src/bookfriend/harness/llm/adapters/messages_translate.py
- sha256: c1b802b38a39e7d7820bc7c3db9cd2f46a52f532cf38fb70d2835f352a045771
- category: code
- loc: 411
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把 Anthropic Messages 协议的 SSE 事件流翻译为 harness 的统一 `StreamChunk` 序列（BlockStart / TextDelta / ReasoningDelta / ToolCallDelta / BlockEnd / Usage / Finish）。
- 合并 Messages 的累积式 usage 字段（`input_tokens`、`output_tokens`、缓存读写、thinking 明细）。
- 在 message_stop 时生成重放信封（`make_replay_envelope`）并随 `FinishChunk` 返回。

## 关键实现
- `_count` / `_optional_count`（L38-L47）：usage 字段必须是非负 int（排除 bool），否则抛 `MALFORMED_RESPONSE`。
- `merge_messages_usage`（L50-L104）：基于上一次 `TokenUsage` 保留缺省字段（`message_delta.usage` 通常只带 output_tokens），`cache_read_input_tokens`/`cache_creation_input_tokens`/`output_tokens_details.thinking_tokens` 可选解析；total = input + output + cache_read + cache_write；`TokenUsage` 构造抛 `TypeError` 时转 `MALFORMED_RESPONSE`。`normalize_messages_usage`（L107-L108）即以 None 为基线合并。
- `_Block`（L111-L121）：index/kind/text/tool_id/tool_name/args/input/signature/closed，用于累积单个内容块。
- `translate_messages`（L124-L333）主循环：
  - 跳过 `[DONE]`、`event=="ping"` 与空 data；`payload.error` 走 `provider_error`；若 SSE 的 event 名与 payload.type 不一致判 malformed（L145-L149）。
  - `message_start` 只允许一次（L152-L159），并从 `message.usage` 初始化 usage。
  - `content_block_start`（L160-L193）：必须在 message_start 之后且未收到 stop_reason；wire index 不可重复；`_start_block` 按 native type 建块并立即发出 BlockStart，若初始已带文本/输入参数则补发首个 delta（tool_use 发空参数 ToolCallDelta 携带 id 与 name）。
  - `content_block_delta`（L194-L224）：按 delta.type 分派，要求与块 kind 匹配：text_delta↔text、thinking_delta/signature_delta↔reasoning（signature 累积到 block 不产生 chunk）、input_json_delta↔tool-call；其他组合抛 malformed。
  - `content_block_stop`（L225-L250）：标记 closed 并发出对应 BlockEnd；tool-call 若从未收到参数增量则把 start 时的 `input` 对象 JSON 化（紧凑分隔符）作为参数（L236-L241），工具 id 缺失时兜底 `call-{index}`。
  - `message_delta`（L251-L269）：从 `delta.stop_reason` 或顶层 `stop_reason` 记录停止原因；usage 优先取顶层 `usage`（非空 Mapping），否则回退 `delta.usage`。
  - `message_stop`（L270-L325）：必须先 message_start；可带最终 usage；`refusal`/`content_filter` 先 yield UsageChunk 再抛 `CONTENT_REFUSED`；存在未关闭块、缺少 stop_reason 都判 malformed；`_finish_reason` 映射 end_turn/stop_sequence/repetition_truncation→Stop、tool_use→ToolCalls、max_tokens→MaxTokens、其他→malformed；无任何块且 Stop 时抛 `EMPTY_RESPONSE`；非 MaxTokens 时对每个 tool-call 调用 `tool_text` 校验参数 JSON；最后用全部块构造 replay 信封，先 yield UsageChunk 再 yield 带 `replay_state` 的 FinishChunk 并返回。
  - 循环自然结束（未收到 message_stop）抛 `STREAM_CLOSED`；`kind=="error"` 走 `provider_error`；未知 kind 静默忽略（L328-L329 注释说明兼容非内容事件）。
- `_start_block`（L336-L368）：text/thinking/tool_use 三类；tool_use 要求 id 与 name 非空、`input` 必须是对象；其他类型抛 `UNSUPPORTED_CONTENT`。
- `_open_block`（L384-L391）：delta/stop 只能作用于存在且未关闭的块；`_index`（L394-L398）要求非负 int；`_string`（L401-L404）要求字符串。

## 依赖与契约
- imports：`json`、`dataclasses`、`typing`，`..errors` 错误码、`..sse.SseEvent`、`..types`（块与 chunk 类型、`TokenUsage`）、`.common`（`ensure_object`、`provider_error`、`sse_json`、`tool_text`）、`.messages_replay`（`MessagesReplayBlock`、`make_replay_envelope`）。
- 事件契约：Anthropic Messages SSE 事件 `message_start`/`content_block_start`/`content_block_delta`/`content_block_stop`/`message_delta`/`message_stop`/`ping`/`error`，块类型 text/thinking/tool_use，delta 类型 text_delta/thinking_delta/signature_delta/input_json_delta。
- 输出契约：块索引使用本地递增序号（`len(ordered)`），与 wire index 解耦；`FinishChunk.replay_state` 由 provider/model/块类型/签名/stop_reason 组成。
- `__all__`（L407-L411）：`merge_messages_usage`、`normalize_messages_usage`、`translate_messages`。

## 风险与边界
- `content_block_start` 之后若 provider 复用同一 wire index 开启新块会判 malformed（L172-L176），但块序号已与 wire index 解耦，错误信息里的 index 语义容易混淆。
- thinking 块的 signature 只累积不校验完整性，重放信封携带 None 或部分签名时不报错。
- `messages_translate` 对 `message_stop` 之前的未知 `kind` 静默跳过（L328-L329），拼写错误的已知事件会被无声忽略，可能导致后续缺少 stop_reason 而报 malformed。
- `merge_messages_usage` 以 `input+output+缓存` 计算 total，若 provider 的 output 已包含缓存计数会重复累加（代码不做去重）。
- `_start_block` 对 tool_use 要求 `input` 必须是对象，Anthropic 流式场景通常为空对象，若 provider 传 null 会直接报 malformed。
- refusal/content_filter 路径先 yield UsageChunk 再抛错，部分消费方可能已消费 usage 后仍收到异常，需要保证异常可安全传播。
