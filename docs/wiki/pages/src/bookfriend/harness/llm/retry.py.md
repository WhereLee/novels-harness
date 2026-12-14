# src/bookfriend/harness/llm/retry.py
- sha256: 9a52a96ff5b112b8f4b239e9003acbdf0fa10ece8f624125294ba0a5a21bb9eb
- category: code
- loc: 337
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义按 provider 路由的重试策略 RetryPolicy（normal / always 模式、可重试错误码、指数退避参数）。
- 实现 RetryExecutor：在单条路由上逐次执行 AttemptRun，产出 AttemptStart / RetrySchedule / RetryStarted 等帧并触发持久化回调。
- 提供 local_delay 退避计算，以及 provider 建议重试延迟（retry-after）与策略上限的裁决逻辑。
- 通过 RetryState 携带重试轮次与 retry_id，支持跨调用延续重试状态。

## 关键实现
- `RetryPolicy`（L34-L98）：默认 max_retries=5、initial_delay_ms=500、max_delay_ms=10000、jitter_ratio=0.1；normal 模式要求 retryable_codes 非空（L57-L58）；`policy_key()`（L81-L98）生成紧凑 JSON 作为策略标识，always 模式不含 max_retries 与可重试码。
- `RetryState`（L101-L112）：retry 计数须为非负整数，retry_id 若给出则非空。
- `RetrySchedule`（L115-L124）与 `RetryStarted`（L127-L131）：面向持久化的事件帧，携带 provider、policy_key、delay_ms、failure。
- `local_delay`（L134-L146）：指数取 min(max(retry-1,0), MAX_EXPONENT)（L31，1024），基准延迟乘 2^指数并封顶 max_delay_ms，再乘抖动系数后取整并再次封顶。
- `RetryExecutor.stream`（L152-L220）：取消则直接返回；成功或中止即结束；normal 模式下错误码不在白名单或 retry>=max_retries 则停止；否则生成 retry_id、计算 delay，触发 on_scheduled 并 yield RetrySchedule，`cancel.wait` 期间被取消则返回；随后触发 on_started、yield RetryStarted 并推进 RetryState。
- `_attempt`（L222-L256）：创建 AttemptAccumulator 与 AttemptStart；attempt_factory 异常经 normalize_failure 归一，按取消状态记为 aborted / failure 并 yield end 帧。
- `_consume`（L258-L296）：逐块 push 进累加器并 yield 帧；StopIteration 时若已取消按 ABORTED 中止，否则 finish；适配器异常交由 `_settle_failure`（L298-L311）区分 LlmError 的 ABORTED 与取消状态；finally 中关闭上游迭代器。
- `_delay_ms`（L313-L326）：provider_retry_after_ms 不超过上限则直接采用；normal 模式超过上限则放弃重试（返回 None），always 模式回退本地退避。

## 依赖与契约
- 依赖 `.attempts`（AbortedOutcome、AttemptAccumulator、AttemptRun、AttemptStart、FailureOutcome、SuccessOutcome、new_attempt_id）、`.cancel.CancelToken`、`.errors`（ABORTED、DEFAULT_RETRYABLE_CODES、LlmError、normalize_failure）、`.types.LlmFailure`。
- 消费方需提供 attempt_factory(state)->AttemptRun 与 provider / model 标识；on_scheduled / on_started 回调用于把重试事件落盘。
- 取消契约：cancel.cancelled 属性与 cancel.wait(秒) 的布尔返回值共同控制提前退出。

## 风险与边界
- always 模式无次数上限（RetrySchedule.max_retries 为 None），终止完全依赖上层对事件的干预，存在无限重试的调用方风险。
- local_delay 默认取全局 random_module.random，未注入 random 时结果不可复现。
- 消费方在 yield 处抛出的异常按注释要求向上传播且不触发重试（L287-L289），但 finally 会关闭迭代器，适配器需容忍被提前 close。
