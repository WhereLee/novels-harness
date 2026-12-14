# src/bookfriend/harness/llm/stream.py
- sha256: c24d9167df5a3a9666d7dcb2cebe4f7ef22b5124de9f16bca0129f4c0c924905
- category: code
- loc: 447
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义一次模型尝试（attempt）流式输出的紧凑、无损持久化表示：把连续的 text/reasoning/tool-call 增量合并为"run"记录，其余块原样保存为 `RawChunk`。
- 提供记录与 dict 的双向编解码（`assistant_stream_record_to_record` / `..._from_record`）。
- 提供累加器（`AssistantStreamAccumulator`）、展开器（`expand_assistant_stream`）以及若干分析辅助（拼接文本、首个 token 时间、是否有可见内容、重放装配）。

## 关键实现
- `_safe_int` / `_safe_gap`（L22-L34）：整数校验（拒绝 bool、负数），gap 非法返回 None 表示不能并入当前 run。
- 记录类型：`TimedStreamChunk`（L37-L43，time+chunk）；`TextChunks`（L46-L55）/`ReasoningChunks`（L58-L67）字段为 `time0/index/dt/texts`；`ToolCallChunks`（L70-L85）额外带非空 `id` 与可选 `name`；`RawChunk`（L88-L95）承载任意 chunk（含 BlockStart/BlockEnd/Usage/Finish）。
- `_validate_run`（L172-L186）：time0/index 非负，members 非空，`dt` 长度必须恰为 members-1，每个 gap 非负。
- `assistant_stream_record_to_record`（L101-L134）：run 记录输出 `type/time0/index/dt(list)/texts 或 args`，ToolCallChunks 仅在 name 非 None 时输出 name；RawChunk 输出 `{"type":"chunk","time":...,"chunk": chunk_to_record(...)}`。
- `assistant_stream_record_from_record`（L137-L169）：按 `type` 分派，字段直接透传给构造函数（依赖构造器 `__post_init__` 做校验，含 L143-L167 的 `type: ignore`）；未知 type 抛 `TypeError`。
- `_MutableRun`（L189-L208）：可变 run 槽，`__slots__` 限制字段，维护 dt/members/last_time。
- `AssistantStreamAccumulator.push`（L217-L273）：文本/推理增量在"同 kind 且同 index 且 gap 合法（同向递增）"时并入上一个 run，否则新开 run 并追加到 `_records`；`ToolCallDelta` 若 id 或 name 为空串则退化为 `RawChunk`（无法稳定归并），否则要求同 index、同 id、同 name 才并入；其他 chunk 一律 `RawChunk`。每次都返回 `TimedStreamChunk`。
- `snapshot`（L275-L309）：把可变 run 固化为不可变记录元组，ToolCallChunks 的 id 用 `record.id or ""`。
- `expand_assistant_stream`（L312-L345）：按 `dt` 累加时间还原每个增量；tool-call 的 args 与 name 原样带出。
- `last_chunk`（L348-L356）：返回最后一个指定 type 的 RawChunk chunk（只看 RawChunk，不展开 run）。
- `join_text`（L359-L366）：拼接所有 TextChunks 文本 + RawChunk 中的 `TextDelta`（不包含 BlockEnd 里的完整文本）。
- `first_token_time`（L369-L389)：RawChunk 看非空 text 或 tool 的 name/非空参数；ToolCallChunks 有 name 时取 time0，否则取首个非空参数处的累计时间；文本 run 同理。
- `has_visible_content`（L392-L409）：非空白 text/reasoning 增量、非空白 TextBlock/ReasoningBlock 均算可见；`ToolCallChunks` 明确不算可见内容（L405-L406）。
- `assemble_stream`（L412-L419）：展开后逐块推入 `BlockAssembler`（可传入既有实例继续装配）。`validate_stream_record`（L422-L429）：仅检查类型四选一，不通过抛 `MALFORMED_RESPONSE`。

## 依赖与契约
- imports：`dataclasses`、`typing`（Iterable/Mapping/Union）、`.assembler.BlockAssembler`、`.errors`（`MALFORMED_RESPONSE`、`LlmError`）、`.types`（`BlockEnd`、`ContentBlock`、各种 Delta、`chunk_from_record`/`chunk_to_record`）。
- 持久化契约：dict 键固定为 `type/time0/index/dt/texts|args|id|name` 或 `type/time/chunk`，`dt[i]` 是第 i+1 个成员相对第 i 个成员的毫秒差。
- 与 `chunk_to_record`/`chunk_from_record` 的契约决定 RawChunk 的序列化能力。
- `__all__`（L432-L447）导出全部公开符号。

## 风险与边界
- run 合并要求时间单调递增；时钟回拨或并发乱序会导致同类型增量被拆成多个 run（无损但记录数增加），并不报错。
- `ToolCallDelta` 空 id 或空 name 退化为 RawChunk（L239-L241），意味着 OpenAI 风格"首片只带 id、name 后续增量到达"的流无法形成 run，只能逐片保存。
- `join_text` 只统计 TextChunks 与 TextDelta，若流中只有 BlockEnd(TextBlock)（例如某些 provider 不发 delta），返回空串，与 `has_visible_content` 的判定口径不一致。
- `last_chunk` 只扫描 RawChunk，不展开 run，因此对纯 run 记录永远返回 None。
- `has_visible_content` 把 `ToolCallChunks` 视为不可见（L405-L406），但仍会把含 name 的 RawChunk tool 调用视为可见（L374-L377），两者口径不一致。
- `assistant_stream_record_from_record` 对记录字段不做类型转换校验（除 id 强制 str），错误类型会在 dataclass `__post_init__` 里抛 `TypeError`，调用方需捕获。
