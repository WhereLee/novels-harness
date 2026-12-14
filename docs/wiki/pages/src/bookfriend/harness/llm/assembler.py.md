# src/bookfriend/harness/llm/assembler.py
- sha256: 4aecaf62a8e0df79586f8f81b47ed77898e124a15c2da59d661e36b63ace7673
- category: code
- loc: 196
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 将 LLM 流式 chunk 增量装配为有序的内容块序列（text/reasoning/tool-call）。
- 处理 usage、finish reason 与 replay envelope 的收集，并支持 max-tokens 截断时丢弃工具调用块。
- 产出 AssistantMessage 与“被打断时的可保留块”。

## 关键实现
- `_PartialBlock`（L28-L37）：以 block_type 为键维护累积文本、tool_call_id/name/arguments 与最终块。
- `push`（L51-L111）：已终止后再收到 chunk 抛 MALFORMED_RESPONSE；FinishChunk 记录 reason 与 replay_state 并置终止；UsageChunk 记录 usage；BlockStart/TextDelta/ReasoningDelta/ToolCallDelta/BlockEnd 按索引归并，类型不匹配时报 MALFORMED_RESPONSE；未知类型抛 TypeError。
- `_ensure`（L113-L119）：按 index 惰性创建 partial 并维护出现顺序 `_order`。
- `_assemble`（L121-L137）：无显式块时由累积内容合成 TextBlock/ReasoningBlock/ToolCallBlock（缺 id 时生成 `call-{index}`）；不支持的类型报错。
- `_assembled`（L139-L163）：finish 为 max-tokens 时过滤 tool-call 块，并按同样掩码裁剪 replay envelope 的 blocks；长度不一致则丢弃 envelope。
- `interrupted_blocks`（L168-L178）：只保留非空白文本/推理块；`usage`、`finish`、`replay_state`、`message`（L180-L193）为访问器，finish 缺省为 Stop()。

## 依赖与契约
- 依赖 `.types` 中的流式 chunk 与内容块类型、`.errors` 的 MALFORMED_RESPONSE/LlmError。
- 契约：chunk 必须按 index 描述同一块；终止（FinishChunk）后不得再推送。

## 风险与边界
- `_assemble` 在缺 id 时生成占位 `call-{index}`，可能与真实调用 id 冲突，且工具调用缺 name 时存空串。
- 终止后 push 报错、重复 BlockEnd 被静默忽略（partial.block 已存在即 return）。
- max-tokens 下 replay envelope 长度不匹配会被整体丢弃而非修复。
