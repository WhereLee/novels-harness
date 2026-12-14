# src/bookfriend/harness/compaction/region.py
- sha256: 7d9901b17cdac22dc85eb28d8a39cb88f162e94122fdefac27ca732e33899e69
- category: code
- loc: 415
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 在会话 surface（可见消息序列）上选择可压缩的连续区域：保留尾部若干 token，向前扩展最大可压缩前缀。
- 校验给定区间的合法性（端点存在、系统消息不参与压缩、区间成对平衡）。
- 执行一次持久化的压缩事务：发 `compaction/start` → 生成摘要 → `compaction/summary` → 用 `user/message` 以 replace 替换被遮蔽区间 → `compaction/end`，失败时补发带 error 的 `compaction/end`。

## 关键实现
- `PREAMBLE`（L27-L30）：摘要检查点的固定引导语。
- `SelectedRange`（L33-L39）：start_seq/end_seq/entries/shadowed_seqs/shadowed_token_count；`RangeChangedError`（L42-L43）继承 `CompactionError`。
- `inspect_open_turn`（L46-L53）：顺序扫描事件，`turn/start` 记录 turn 号、`turn/end` 清空，返回仍未闭合的 turn。
- `unmatched_compaction_start`（L56-L69）：维护 compactionId→seq，`compaction/end` 弹出；`session/end-seed` 时丢弃早于该事件的 start；返回最早未闭合的 id。
- `select_range`（L72-L133）：先用 `surface_entries(session)` 的 seq 元组与传入 nodes 的 seq 元组严格比对（不一致抛 `RangeChangedError("surface changed since measurement")`）；entry 少于 2 条返回 None；系统消息必须位于索引 0；`balance_profile` 与 `prices`（node.heuristic）决定可切位置：先按保留 token 从尾部回退得到 `keep_index`，`end_index` 不得越过系统消息，再沿 profile 为 0 的位置回退，`start_index = balanced_cut_before(profile, first_index)`，最后拒绝覆盖系统消息、用 `assert_balanced_region` 断言，返回选中区间及遮蔽 token 数。
- `validate_region`（L136-L168）：端点必须在 surface 上、start 不晚于 end、首个系统消息必须在索引 0 且区间两端都不是系统消息、区间平衡；token 数用 `estimate_message` 现算。
- `frame_summary`（L171-L187）：只接受 text 块（reasoning 跳过，其他类型抛 `CompactionError(code="summary")`），去空后拼成 PREAMBLE + `<compacted-summary>` 包裹的单个 text 块。
- `_close_once`（L190-L208）：尝试追加 `compaction/end`（带 turn 与 error），异常吞掉并返回 False。
- `_stability_check`（L211-L235）：`selected-span` 模式重校验端点与 shadowed_seqs 是否变化；`whole-surface` 模式要求当前 surface seq 元组与 prepared 完全一致。
- `compact_region`（L238-L393）：先校验 stability 取值；`owner is None` 时要求无未闭合 turn（否则 `ManualCompactionError(code="busy")`），`owner` 必须等于未闭合 turn；在 `session.lock` 内检查无未完成 compaction 后追加 `compaction/start`；随后在锁外调用 `summarize(SummaryInput(messages, tools))`（tools 取最近 `request/header` 的 tools，`_latest_header` L396-L402）；用 `estimate_message` 计算 framed 摘要 token，若不小于原区间 token 数则抛 `CompactionError(code="summary")`；`_stability_check` 之后再依次 append 三个事件，summary 事件的 payload 含 shadowedRange/shadowedSeqs/shadowedTokenCount/provider/model 及可选的 maxTokens/usage/rawOutput/llmStreamCall。
- 替换消息（L336-L356）：checkpoint 为 role=user、带 `source.kind="compact-checkpoint"`，`surface_op=SurfaceOp("replace", start, end)`，`source_event_seqs` 去重后包含区间起点、摘要事件 seq 与全部被遮蔽 seq。
- 成功路径返回 `CompactionResult`（含 compaction_id、message/summary/end 三个 seq、framed 摘要、遮蔽区间与 token 数）；可选 `flush` 失败会抛 `ManualCompactionError(code="persistence")`（此时事件已落盘）。
- 异常处理（L380-L393）：`ManualCompactionError` 直接抛；其他异常在未闭合时补发 `compaction/end`，并把 code 归一化为 `ManualCompactionError.CODES` 中的值（否则 "commit"）。

## 依赖与契约
- imports：`uuid`、`dataclasses`、`typing`，`..meter.estimate.estimate_message`、`..session.session.Session`、`..session.types.SurfaceOp`、`.pairing`（`SurfaceEntry`、`assert_balanced_region`、`balanced_cut_before`、`balance_profile`、`surface_entries`）、`.types`（`CompactionError`、`CompactionResult`、`ManualCompactionError`、`SummaryInput`、`SummaryOutput`）。
- 会话事件契约：`turn/start|turn/end`、`compaction/start|summary|end`、`session/end-seed`、`request/header`（`data.header.tools`）、以及带 `surfaceOp=replace` 与 `sourceEventSeqs` 的 `user/message`。
- 对 `summarize` 回调的契约：接收 `SummaryInput(messages, tools)`，返回带 blocks/provider/model 及可选 max_tokens/usage/raw_output/llm_stream_call 的 `SummaryOutput`。
- 对 `Session` 的契约：`events`、`append(...)`、`lock`；`__all__`（L405-L415）导出公开符号。

## 风险与边界
- `compact_region` 只在开始阶段持 `session.lock`，摘要生成与三次 append 都在锁外完成，靠 `_stability_check` 事后检测；检查与 append 之间仍有竞态窗口。
- `frame_summary` 丢弃 reasoning 块，若摘要模型只回 reasoning 会得到近乎空的检查点。
- 摘要 token 用 `estimate_message({"role":"user","content":[...]})` 估算，与原区间用不同口径（`heuristic` vs `estimate_message`），比较结果依赖估算器一致性。
- `_close_once` 失败被静默吞掉，可能遗留未闭合的 compaction/start，后续压缩会一直报 busy。
- `flush` 失败已被归为 persistence 错误，但事件已提交，调用方若据此重试会造成重复压缩。
- `unmatched_compaction_start` 只以 compactionId 配对，若摘要阶段异常且 `_close_once` 也失败，需要人工清理事件日志。
