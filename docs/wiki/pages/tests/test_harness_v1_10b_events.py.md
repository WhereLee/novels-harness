# tests/test_harness_v1_10b_events.py
- sha256: ceb8445cf1265bda6622f92b4ab740051f77342c692aa51fef358c26afcb6f05
- category: test
- loc: 112
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 验证 citation/attached 事件把引用合并进 transcript 投影（含 observedSpans）。
- 验证 transcript 跳过 system/message 与 runtime-context 用户消息。
- 验证 citation/attached 要求完整 citation 字段，否则抛会话校验错误。
- 验证未知事件类型 fail-closed。

## 关键实现
- `CITATION`（L16-L24）：含 chapter/title/line/end/text/kind="quoted"/quote_hash 的完整引用记录。
- `make_session`（L27-L33）/`assistant`（L37-L46）：构造带 title 元数据的会话与 assistant 消息。
- `test_citation_attached_merges_into_transcript_view`（L49-L68）：在 assistant 消息后追加 citation/attached（messageSeq 指向该消息），transcript 末条 message 的 citations 等于 CITATION 且 observedSpans 为 1。
- `test_transcript_skips_system_and_runtime_context`（L71-L96）：system/message 与 source.kind=runtime-context 的 user/message 均不出现在 transcript，文本序列仅 ["真正的问题", "答案"]。
- `test_citation_attached_requires_complete_citation`（L99-L106）：citation 仅含 chapter 时 append 抛 SessionValidationError。
- `test_unknown_event_type_fails_closed`（L109-L112）：citation/unknown 抛 UnknownSessionEventTypeError。

## 依赖与契约
- 依赖 bookfriend.harness 顶层（Session、SessionHeader、default_registry、text_message）与 session.types（SessionValidationError、UnknownSessionEventTypeError）。
- 事件契约：citation/attached 数据含 turn、messageSeq、citations、observedSpans；citations 元素需完整字段（chapter/title/line/end/text/kind/quote_hash 等）。
- 投影契约：transcript.messages 每条为 {message: {...}}，引用与 observedSpans 挂在 message 下。

## 风险与边界
- 断言依赖 citation 记录字段全集与 transcript 的 message 包装层级，视图结构变化会破坏。
- runtime-context 过滤以 source.kind 为判据，未覆盖 source.form 或 sections 缺失的畸形数据。
- 未验证 citation 指向不存在 messageSeq 的行为（仅验证字段完整性）。
