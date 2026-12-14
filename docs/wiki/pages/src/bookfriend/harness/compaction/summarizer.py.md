# src/bookfriend/harness/compaction/summarizer.py
- sha256: 0b6ee1f16ee1e81525041dad9a33cd061ea1b52d2d0f9a3d882568aced65237c
- category: code
- loc: 130
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 基于 LlmRuntime 实现压缩摘要器：一次补全调用，自身不做任何持久化写入。
- 把摘要输入的消息转换为 LLM 消息序列并追加固定指令，流式装配结果。
- 统一把取消、错误与空输出映射为带稳定 code 的 CompactionError。

## 关键实现
- `INSTRUCTION`（L20-L25）：英文摘要指令，要求保留用户目标、决策、未决问题、文件路径、工具结果与精确标识，且只返回纯文本、不调用工具。
- `LlmSummarizer.__init__`（L31-L42）：持有 llm 运行时与回退 provider/model/max_tokens（默认 2048）。
- `__call__`（L44-L127）：provider/model 优先取输入再取实例配置，缺失抛 code="summary"；max_tokens 同理；逐条消息仅提取 type=text 的块为 TextBlock，system 角色映射 SystemMessage，user/developer/assistant 统一映射 UserMessage，无文本消息被跳过；无可用消息抛 code="summary"；末尾追加 INSTRUCTION 的 UserMessage；构造 LlmCallConfig 与 GenerateOptions（purpose="compaction"）后流式推入 BlockAssembler，每次迭代检查取消；LlmError 在已取消时映射为 code="cancelled"，否则 code="summary"；finish 为 error/aborted/max-tokens 时抛错；输出块只保留 text 类型，无文本抛错；返回 SummaryOutput（含 usage.to_record、raw_output 与 llm_stream_call=True）。

## 依赖与契约
- 依赖 `..llm.assembler.BlockAssembler`、`..llm.cancel.CancelToken`、`..llm.errors.LlmError`、`..llm.runtime.LlmRuntime`、`..llm.types` 与 `.types`（CompactionError/SummaryInput/SummaryOutput）。
- 契约：输入消息为 {role, content:[{type:"text",text}]} 形态；输出 blocks 为 text 类型块记录元组。
- 取消通过 CancelToken 贯穿 prepare_call 与 options。

## 风险与边界
- assistant 角色被降级为 UserMessage，模型上下文中原始角色信息丢失（本文件注释未说明动机）。
- 工具调用/图片等非文本块全部丢弃，重压缩可能丢失结构信息。
- max-tokens 结束被视为失败而非部分可用摘要。
