# tests/test_harness_v1_02a_cancel.py
- sha256: 226428e0b52c259e6473216ee78bae7344a88ba9acf097ed71d07b8578d5784c
- category: test
- loc: 63
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖取消令牌 CancelToken 的幂等取消、首因保留与取消时抛错。
- 覆盖 combine 组合令牌的级联取消（含子令牌已取消的情形）。
- 覆盖 deadline 定时取消与 IdleWatchdog 的空闲超时/心跳保活。

## 关键实现
- `test_cancel_is_idempotent_and_keeps_first_reason`（L11-L18）：先 USER 后 DEADLINE 取消，reason 仍为 USER，cancelled 为真，raise_if_cancelled 抛 LlmError。
- `test_combine_cancels_when_child_cancels`（L21-L27）：组合令牌在 right 以 IDLE_TIMEOUT 取消后同步变为已取消且原因一致。
- `test_combine_already_cancelled_child`（L30-L35）：子令牌先取消，新建组合立即处于 DEADLINE 状态。
- `test_deadline_cancels_after_timeout`（L38-L42）：CancelToken.deadline(0.02) 的 wait(1.0) 返回真，reason 为 DEADLINE，随后 dispose()。
- `test_idle_watchdog_times_out_without_pulse`（L45-L52）：IdleWatchdog(0.02) 未被 pulse 时令牌超时，timed_out 为真、原因为 IDLE_TIMEOUT，finally 中 close()。
- `test_idle_watchdog_pulse_keeps_it_alive`（L55-L63）：超时设为 0.05，四轮 sleep(0.01)+pulse 后令牌未取消，finally 中 close()。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.cancel 的 CancelReason/CancelToken/IdleWatchdog，错误类型 bookfriend.harness.llm.errors.LlmError。
- 依赖真实线程与时钟：deadline 与 watchdog 使用真实定时器，wait(timeout) 返回是否已取消。

## 风险与边界
- 时间敏感用例：0.02/0.05 秒阈值在负载高的机器上可能抖动，pulse 用例对调度延迟敏感。
- 未覆盖 dispose 后再次 cancel、组合令牌的子令牌动态加入等场景。
- 断言只校验 reason 枚举值，不校验 LlmError 的错误码或消息。
