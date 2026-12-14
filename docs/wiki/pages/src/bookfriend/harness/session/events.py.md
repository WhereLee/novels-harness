# src/bookfriend/harness/session/events.py
- sha256: b07dc29d1f7d8d98b135fbf7f6b0d315e32d330f724fa55e092f26486b01f6b8
- category: code
- loc: 872
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 会话内核的事件校验与消息派发：为每种已知会话事件校验 data 结构，拒绝不合法载荷。
- 校验事件信封（未知类型、surface 元数据、source_event_seqs 指向）并在读取与写入两侧统一使用。
- 把 surface 事件投影为模型可见消息，并提供文本拼接等小工具。

## 关键实现
- `json_value`（L21-L35）：先做无损断言再 json 往返复制，禁止 NaN/Inf 与负零；`_assert_lossless`（L38-L61）递归校验 int/float/str/list/dict 与字符串键。
- 基础校验器（L64-L89）：`_require_dict/_require_list/_require_int/_require_str` 统一抛 `SessionValidationError`。
- `_validate_blocks`（L92-L128）：text 块允许空串；reasoning/tool-call 由 allow 开关控制，tool-call 要求 id/name 非空；未知块类型直接拒绝。
- `_validate_message`（L131-L161）：按 expected_role 分派，assistant 校验 source，user/developer 走用户来源校验，tool 要求 toolCallId 并校验 isError 为布尔。
- `_validate_message_source`（L164-L179）：assistant 的 source.kind 必须为 model，replayState 必须无损 JSON。
- `_validate_user_message_source`（L206-L276）：compact-checkpoint 要求 compactionId；runtime-context 要求 form=snapshot 与带 text 的 sections；其余上下文类 kind 允许 snapshot/recall；agent-message 只允许 relay；subagent-settled 要求 notice 与 stopReason 枚举；tool-jobs 要求 notice。
- `_validate_system_message_source`（L279-L318）：只接受 system-prompt，sections 需 name/contentIndex/state（active|retired），order 若给必须整数。
- `_validate_shadowed_ref`（L321-L344）：shadowedRange 起止、非空且唯一的 shadowedSeqs、shadowedTokenCount。
- `_validate_usage`（L347-L362）与 `_validate_stream`（L365-L375）：usage 计数校验，stream 记录 kind 仅 text/reasoning。
- `validate_event_data`（L378-L589）：按事件类型长链分派——turn、step、各类 message、tool/call、tool/result、request、agent/inbox/spliced、llm/retry、approval、compaction、subagent、job、citation 等；未知类型直接返回不校验。
- 子校验 helper：`_validate_citation_attached`（L592-L607）、`_validate_job_registered`（L610-L619）、`_validate_job_settled`（L622-L636）、`_validate_subagent_catalog`（L665-L673）、`_validate_subagent_descriptor`（L676-L706，拒绝未知键）、`_validate_subagent_run`（L709-L732，diagnostic 限 4096 字节）。
- `validate_event`（L735-L762）：未知类型且不可忽略时抛 `UnknownSessionEventTypeError`；surface 事件必须有 surface_op，非 surface 事件不得携带 surface 元数据；source_event_seqs 必须指向更早事件；replace 操作要求非空来源。
- `parse_event_record`（L765-L770）：先 `SessionEvent.from_record` 再校验，供 JSONL 读取路径。
- surface 判定与投影：`is_surface_event`（L773-L774）等三个判定（L777-L782）、`derive_event_message`（L785-L817）把 user/developer/system/assistant/tool 结果事件投影为消息 dict，空内容返回 None。
- 工具函数：`message_text`（L820-L834）拼接 text 块、`stream_text`（L837-L846）、`text_message`（L849-L857）构造测试用文本消息。

## 依赖与契约
- imports：`json`、`math`、`re`、`typing`，以及 `.types` 的 `KNOWN_SESSION_EVENT_TYPES`、`SURFACE_EVENT_TYPES`、`SUBAGENT_STOP_REASONS`、`TURN_END_KINDS`、`SessionEvent`、错误类。
- 事件类型字符串与 `SessionEvent.from_record` 的字段（type/data/seq/surface_op/source_event_seqs/ignorable）是会话日志的持久化契约。
- 被会话内核的写入与读取两侧调用，保证事件日志是唯一真相。

## 风险与边界
- `validate_event_data` 对未知事件类型静默放行（L381-L382），类型名单一变化不会自动获得校验。
- `_validate_blocks` 未对 tool-call 的 arguments 做 JSON 解析，非法 JSON 字符串可进入事件，留给执行层失败。
- user/system/developer 消息实际只允许 text 块（L199/L214/L232），但 `_validate_blocks` 的 reasoning 分支对 user/developer 永远报错（allow_reasoning 默认 False），两处约束需同步维护。
- 分派链很长，新增事件类型必须在多层同步登记，遗漏只会退化为不校验而非报错。
