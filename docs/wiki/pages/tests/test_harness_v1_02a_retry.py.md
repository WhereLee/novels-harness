# tests/test_harness_v1_02a_retry.py
- sha256: 6c5aa90706fe7a4ce65bb5eca26bf9fa4c91248925d1934c640a38b6a2d7940d
- category: test
- loc: 292
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 RetryExecutor 的重试决策：可重试码、最大次数、always 模式、非重试码直接终止。
- 覆盖回调与取消时序（scheduled/started）、consumer 异常透传、既有 RetryState 复用。
- 覆盖 Retry-After 超过 max_delay 的终态与 local_delay 的上下界钳制。

## 关键实现
- `execute`/`run`/`failure`/`success`/`policy`（L25-L52）：统一以 provider="p"、model="m" 调用 RetryExecutor().stream，默认初始/最大延迟 1/10ms 且 jitter=0。
- `test_retries_transient_failure_then_succeeds`（L55-L86）：两次 AttemptStart 的 attempt_id 不同，AttemptEnd 为 failure→success，RetrySchedule.retry=1 且 failure.code=RATE_LIMIT，RetryStarted.retry=1。
- `test_normal_policy_stops_at_max_retries`（L88-L111）：max_retries=1 时共 2 次调用、两次 AttemptEnd 均 failure。
- `test_non_retryable_failure_does_not_retry`（L113-L132）：INVALID_REQUEST 只调用 1 次且无 RetrySchedule。
- `test_cancel_during_wait_skips_started_callback`（L134-L164）：on_scheduled 内取消 token 后只产生 1 次 scheduled、started 为空、后续无 AttemptStart。
- `test_retry_after_beyond_max_delay_is_terminal_for_normal`（L166-L188）：provider_retry_after_ms=5000 超过 max_delay=100 时不再重试。
- `test_always_policy_ignores_max_retries`（L190-L214）：mode="always" 且 max_retries=0 仍重试并成功。
- `test_factory_failure_is_framed_and_retryable`（L216-L240）：factory 抛 LlmError(SERVER) 时被包装为 AttemptEnd failure，仍安排重试。
- `test_consumer_exception_propagates_without_retry`（L242-L262）：对生成器 throw(RuntimeError) 后异常直接向外传播，调用次数仍为 1。
- `test_existing_retry_state_is_used_and_reused`（L264-L286）：传入 RetryState(retry=1, retry_id="existing") 时不再重试也不安排 schedule。
- `test_local_delay_is_bounded_and_jittered`（L288-L293）：retry=2 且 random=1.0 时延迟落在 [100,250]，retry=100 且 random=0.0 时不超过 250。

## 依赖与契约
- 被测模块：bookfriend.harness.llm 的 RetryExecutor/RetryPolicy/RetryState/RetrySchedule/RetryStarted/AttemptRun/AttemptStart/AttemptEnd/FinishChunk/Error/LlmFailure/Stop/TextDelta，harness.llm.errors.LlmError，harness.llm.retry.local_delay，harness.llm.cancel（CancelToken/CancelReason）。
- 执行器签名契约：stream(factory, policy, state, cancel, provider=..., model=..., on_scheduled=..., on_started=..., clock=...)；clock 注入固定时间以跳过真实睡眠。

## 风险与边界
- 断言依赖 attempt_id 重新生成与帧类型序列，执行器帧结构变化会破坏多条用例。
- 使用 clock=lambda: 1 回避真实等待，未覆盖真实定时器精度；取消用例设置 1000ms 延迟但靠回调内取消即时生效。
- 未覆盖 Retry-After 在允许范围内如何影响延迟值（仅覆盖越界终态），也未覆盖 mode 取其他非法值的行为。
