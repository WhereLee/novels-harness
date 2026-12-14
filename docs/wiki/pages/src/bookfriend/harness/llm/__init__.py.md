# src/bookfriend/harness/llm/__init__.py
- sha256: b889f253b4f0a0373497374e987dcf37ebd827c6b704bac833a6607f1ded620a
- category: code
- loc: 164
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 harness LLM 运行时的公共门面，集中重导出各子模块的公开符号。
- 统一暴露适配器、装配器、尝试结果、取消、配置、错误、回退、重试、运行时、流工具与消息类型。
- 以 `__all__` 固定对外 API 清单（L80-L164）。

## 关键实现
- 适配器层重导出（L3-L4）：LlmAdapter、PreparedAdapterCall、AnthropicMessagesAdapter、AnthropicMessagesConfig。
- 装配与尝试（L5-L16）：BlockAssembler；AbortedOutcome、AttemptAccumulator、AttemptChunk、AttemptEnd、AttemptOutcome、AttemptRun、AttemptStart、FailureOutcome、SuccessOutcome。
- 取消与配置（L17-L19）：CancelReason、CancelToken、IdleWatchdog、LlmModelConfig、LlmProviderConfig、LlmError。
- 回退与重试（L20-L21）：FallbackExecutor、FallbackSchedule、Route、RoutePlan；RetryExecutor、RetryPolicy、RetrySchedule、RetryStarted、RetryState。
- 运行时（L22）：LlmRuntime、PreparedLlmCall。
- 流工具（L23-L38）：AssistantStreamAccumulator、AssistantStreamRecord、RawChunk、ReasoningChunks、TextChunks、TimedStreamChunk、ToolCallChunks 及 assemble_stream、expand_assistant_stream、first_token_time、has_visible_content、join_text 等函数。
- 类型与记录编解码（L39-L78）：消息/块/失败/用量等类型，以及 chunk_to_record、message_to_record、finish_to_record 与对应 from_record、call_config_equals。

## 依赖与契约
- 本文件只做导入与再导出，不定义新逻辑；导入路径即子模块（adapter、adapters.anthropic_messages、assembler、attempts、cancel、config、errors、fallback、retry、runtime、stream、types）。
- 契约：下游代码应通过 `bookfriend.harness.llm` 门面导入，保持内部模块可重构。

## 风险与边界
- 包初始化即导入全部子模块，任一子模块导入失败会使整个包不可用。
- 若子模块 `__all__` 与这里不符，缺失符号只能靠回归测试发现；未发现其他显式风险。
