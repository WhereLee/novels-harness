# src/bookfriend/harness/projection/definitions.py
- sha256: 55df7447b9690698d86b4b728734ffb16762967723a00fa044f2a4a29d830262
- category: code
- loc: 312
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义面向读者侧的会话投影：完整转录（TranscriptProjection）、会话列表（SessionListProjection）、当前轮（ActiveTurnProjection）、最近轮（LatestTurnProjection）与待回答提问（PendingAskProjection）。
- 全部以 SessionEvent 流为唯一输入，按 key/state_version 约定做可重放折叠。
- 提供引用附加、轮次状态归一与流式文本重组等共用折叠辅助。

## 关键实现
- `_reason`（L18-L20）/`_status`（L23-L28）：无 reason 时视为 completed；completed 且 legacyStatus=="refused" 时返回 refused。
- `_assistant_text`（L31-L36）：从 message 与 stream 中分别取最终文本与 reasoning；`_is_context_message`（L39-L44）依据 message.source.kind 是否属于 CONTEXT_SOURCE_KINDS 识别上下文消息。
- `_attach_citations`（L47-L63）：按 messageSeq 找到 assistant/message 条目，写入 citations（优先 rawCitations，其次 citations）与可选 observedSpans。
- `_turn_started`（L66-L76）与 `_fold_turn`（L79-L121）：turn/start 初始化轮次；step/start 重置文本；assistant/stream 按 kind 增量拼接 text / reasoning；assistant/attempt 与 assistant/message 用完整流覆盖；turn/end 记录 status/reason/ended_at，clear_on_end 为真时返回 None。
- `TranscriptProjection`（L124-L178）：key="transcript"、state_version=2；只接收 `is_append_surface_event` 的追加来源事件，跳过 system/developer 消息与上下文 user 消息；turn/end 时把 aborted 映射为 cancelled、legacyStatus 优先覆盖对应轮次条目；引用事件单独处理；条目携带 seq/type/message 与可选 turn、callView、resultView；类注释明确压缩产生的替换副本仅面向模型、不覆盖读者已见内容（L126-L130）。
- `SessionListProjection`（L181-L239）：init 从 header 取 id/title/created_at；apply 维护 user/assistant/tool_result/message 计数、active_turn 与 status，首条用户消息去空白后截 28 字符作为标题，updated_at 随关键事件推进。
- `ActiveTurnProjection`（L242-L258）/`LatestTurnProjection`（L261-L277）：共用 `_fold_turn`，前者 turn/end 后清空，后者保留最近一轮状态。
- `PendingAskProjection`（L280-L303）：ask/request 生成 question/options；ask/resolved、turn/start、user/message 时清空。

## 依赖与契约
- 依赖 `..session.events`（CONTEXT_SOURCE_KINDS、derive_event_message、is_append_surface_event、message_text、stream_text）与 `..session.types`（SessionEvent、SessionHeader）。
- 每个投影需实现 init/apply/view 与 key、state_version 属性，供会话投影引擎按序重放并输出视图。
- view 输出：transcript 为 {"messages": [...]}，其余返回状态字典副本或 None。

## 风险与边界
- transcript 有意忽略压缩替换事件，模型上下文与读者视图可能不同步，这是文档化的设计取舍而非缺陷。
- SessionListProjection 不区分上下文来源的 user/message，计数会包含这类事件（与 transcript 过滤口径不同）。
- `_fold_turn` 对 assistant/message 中 interrupted 仅置位、不改变 status；轮次状态最终以 turn/end 的 reason 为准。
