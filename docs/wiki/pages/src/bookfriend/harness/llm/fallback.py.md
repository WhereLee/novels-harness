# src/bookfriend/harness/llm/fallback.py
- sha256: e3216d7bcf6a82f9ba14d47f106992e7f7a7f248c6333949e9f89e6c7d387421
- category: code
- loc: 187
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现显式路由计划（RoutePlan）的回退策略：在尚未产出可见内容前按计划切换到下一条路由。
- 定义回退帧 FallbackSchedule 与可回退错误码集合。
- 组合 RetryExecutor 完成单路由内的重试，再在路由间做有限回退。

## 关键实现
- `DEFAULT_FALLBACK_CODES`（L20-L31）：AUTH、QUOTA、RATE_LIMIT、SERVER、TIMEOUT、TRANSPORT、NO_ADAPTER、EMPTY_RESPONSE 八类可回退错误。
- `Route`（L34-L44）：provider/model 非空校验，可选路由级 retry_policy。
- `RoutePlan`（L47-L66）：至少一条路由、禁止重复 (provider, model)；allow_fallback_codes 归一为 frozenset[str]。
- `FallbackSchedule`（L69-L76）：记录 from/to 路由与触发 failure，type 固定为 "fallback-schedule"。
- `_chunk_has_content`（L87-L100）：文本增量非空、任何 ToolCallDelta（含仅 id）均视为内容；BlockEnd 中文本/推理块需 strip 后非空，tool-call 块一律算内容。
- `FallbackExecutor.stream`（L106-L177）：逐路由串行；取消即返回；用 retry.stream 产出帧并追踪 route_content 与最后 AttemptEnd outcome；finally 中关闭内层生成器；成功或中止停止；失败且无内容、错误码可回退、还有下一条路由时 yield FallbackSchedule 继续；否则终止。

## 依赖与契约
- 依赖 `.attempts`（AttemptChunk/AttemptEnd/AttemptRun/CallFrame/SuccessOutcome/AbortedOutcome/FailureOutcome）、`.retry`（RetryExecutor/RetryPolicy/RetrySchedule/RetryStarted/RetryState）、`.cancel.CancelToken`、`.types`（流式 chunk 与 LlmFailure）。
- 输出契约：帧序列可含重试调度/启动帧与回退调度帧，消费方按 type 字段分派。

## 风险与边界
- 一旦路由内已产出内容（含仅 id 的 tool-call 增量）即锁定路由，不再回退。
- `bound_factory` 依赖闭包默认参数绑定 route；若 attempt_factory 抛异常未被捕获，会向上冒泡。
- 无取消时 last_outcome 为 None 直接终止，隐式放弃后续路由；未发现其他风险。
