# src/bookfriend/harness/compaction/engine.py
- sha256: 6c43716e9d59d0f151f0b5c709424a5e9c1b6c6481a4496569b80aee069ac51f
- category: code
- loc: 268
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现压缩引擎 BasicCompactionEngine：在自动触发（pre-step / context-overflow）与手动入口 compact_now 下执行会话区域压缩。
- 负责阈值判定、裁剪（prune）、区间选择、摘要调用与压缩重试，并把错误归一为 CompactionError / ManualCompactionError。
- 通过路由解析确定摘要所用 provider/model。

## 关键实现
- `__init__`（L35-L54）：接收 ask_model、TokenMeter、CompactSpec、PruneConfig、可选 provider/model 与 summary_error_recover；用 `inspect.signature` 检测 ask_model 是否声明 signal 参数（L48-L49）。
- `_summarize`（L56-L83）：取路由；用 `surface_entries(session)` 找到首条 system 消息并入摘要消息列表，其后追加区间内非 system 的 dict 消息；构造 SummaryInput（含 summary_max_tokens）并按是否支持 signal 调用 ask_model。
- `_route`（L85-L103）：显式 provider/model 优先；否则倒序扫描事件，先取 request/header 的 header.provider/model，再取 assistant/message 的 message.source。
- `_compact`（L105-L151）：先 measure，再 `prune_session` 后重测；trigger="pre-step" 且 total 低于 spec.threshold 时返回 None；select_range 为空且 require_below_threshold 时抛 MODEL_SWITCH_COMPACTION_FAILED；摘要包装器在未取消且 summary_error_recover 判定可恢复时重试一次；最终 `compact_region(owner=..., stability="whole-surface")`。
- `compact_if_needed`（L153-L207）：signal 先检查取消；pre-step 以测量阈值门控，context-overflow 先 prune，其余 trigger 抛 ValueError；按 max(1, spec.compaction_retries) 循环执行，ManualCompactionError 的 "busy" 直接返回 None；压缩后重测低于阈值即成功返回，overflow 触发时无论结果直接返回；循环耗尽且 require_below_threshold 时抛错。
- `compact_now`（L209-L265）：要求无进行中的轮次（inspect_open_turn → busy）且无未配对的压缩开始事件（unmatched_compaction_start → busy）；select_range 的 RangeChangedError/ValueError 与 validate_region 失败统一转 ManualCompactionError("changed")；空区间返回 None；执行 compact_region(owner=None, stability="selected-span", flush=session.flush)；RangeChangedError 转 changed，CompactionError 的 code 仅在 ManualCompactionError.CODES 内保留，否则归为 "summary"。

## 依赖与契约
- 依赖 `..llm.cancel.CancelToken`、`..meter.meter.TokenMeter`、`..session.session.Session`、`.pruner`（PruneConfig、prune_session）、`.pairing.surface_entries`、`.region`（RangeChangedError、SelectedRange、compact_region、inspect_open_turn、select_range、unmatched_compaction_start、validate_region）、`.types`（CompactSpec、CompactionError、CompactionResult、ManualCompactionError、SummaryInput、SummaryOutput）。
- ask_model 签名为 (SummaryInput) -> SummaryOutput，可选接受 keyword `signal`；summary_error_recover 返回 True 表示可重试一次摘要。
- 压缩写入依赖 compact_region 的稳定性策略：自动路径 whole-surface，手动路径 selected-span 并调用 session.flush。

## 风险与边界
- 摘要重试包装器在 `_compact` 与 `compact_now` 中重复实现（L133-L143 与 L239-L249），两处逻辑需保持一致。
- 手动路径只允许 ManualCompactionError.CODES 内的码透传，其余压缩错误统一降级为 "summary"，可能丢失具体错误分类。
- trigger 门控在 pre-step 时先测量原始会话，随后 `_compact` 内部又裁剪并重测，测量口径依赖 TokenMeter 的一致性。
