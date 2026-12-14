# src/bookfriend/harness/agent/messages.py
- sha256: c268750f85415f9dc4f4c432f01b93269ca6506c852f19be56d4186d350f7609
- category: code
- loc: 103
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把持久化会话中的消息记录（dict）转换为类型化的 LLM 请求消息。
- 覆盖 user/system/developer/tool/assistant 五种角色与块级转换。
- 对不可用记录返回 None 并由批量函数过滤。

## 关键实现
- `_block`（L22-L36）：按 type 生成 TextBlock/ReasoningBlock/ToolCallBlock；未知类型与非 dict 返回 None；tool-call 的 id/name/arguments 一律 str() 化。
- `_blocks`（L39-L44）：content 非列表返回空元组，过滤无法转换的块。
- `_replay_state`（L47-L51）：仅接受 dict 型 replayState，否则 None。
- `request_message`（L54-L91）：user/system/developer 直接包装块序列；tool 角色要求非空 str 的 toolCallId，isError 转 bool；assistant 要求 source 为 dict 且 provider/model 均为 str，并用 ModelMessageSource 携带 replay_state；其他角色返回 None。
- `request_messages`（L94-L100）：逐条转换并收集非 None 结果。

## 依赖与契约
- 依赖 `..llm.types`（AssistantMessage/ContentBlock/DeveloperMessage/ModelMessageSource/ReasoningBlock/RequestMessage/SystemMessage/TextBlock/ToolCallBlock/ToolResultMessage/UserMessage）。
- 记录契约：role 决定目标类型；assistant 记录必须带 source.provider/source.model；tool 记录必须带 toolCallId；块记录键为 type/text/id/name/arguments。
- 与 session 记录格式（camelCase replayState、toolCallId、isError）保持一致。

## 风险与边界
- 缺 source 的 assistant 记录被整体丢弃，可能导致上下文缺失而无提示。
- 块转换用 str() 兜底，None 会变成字符串 "None" 进入文本。
- 未知块类型被静默跳过，不做告警。
