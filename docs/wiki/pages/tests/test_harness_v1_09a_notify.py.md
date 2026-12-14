# tests/test_harness_v1_09a_notify.py
- sha256: 805cacd78d2acf5aec1506dbbe3ecd1cf2830c28e46f7561c8cca29f94510cbe
- category: test
- loc: 258
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖后台作业完成后 JobsNotifier 的投递策略：空闲唤醒 followup、忙碌注入 inject。
- 验证唤醒预算降级、静默交付、模型主动 kill、被 await 的结算不投递。
- 验证 released-read 抑制与恢复投递、consume 后不再投递。
- 覆盖通知文本回退、消息形状与 producer 输出上限。

## 关键实现
- `setup`（L26-L30）：JobRegistry 附加 controller，并以 agents 回调（仅 root 返回 FakeAgent）构造 JobsNotifier。
- `start`（L33-L36）：以 instant_producer 启动作业，label 固定为 "count chapter 3"。
- `test_idle_owner_is_woken_with_a_notice`（L39-L50）：空闲 owner 收到一条 followup，source.kind=tool-jobs、form=notice，文本含 job_id 与 "Output:"，take_pending 可取到挂起项。
- `test_busy_owner_is_injected`（L53-L58）：owner 为 running 时走 injects，followups 为空。
- `test_teardown_and_ownerless_settlements_skip_delivery`（L61-L80）：dispose_owner 后门控作业与 owner=None 作业均不产生通知。
- `test_wake_budget_degrades_to_inject_and_resets_on_user_claim`（L82-L100）：max_consecutive_wakes=1 时第二次结算降级为 inject，用户 claim 后恢复 followup。
- `test_model_kill_and_awaited_settlements_are_not_delivered`（L103-L129）：note_model_kill 后 kill 的作业不通知；另一作业经 registry.wait 被消费后也不通知。
- `test_released_read_suppresses_then_delivers_when_uncommitted`（L132-L144）：begin_released_read 抑制通知，release 后补投。
- `test_released_read_commit_consumes_settlement`（L147-L159）：consume_released 后 release 不再投递。
- `test_completion_text_fallbacks`（L162-L174）：fit_completion_notice 以 "background job <id>" 开头、以 "Read its output with job_output." 结尾；inline_completion_notice 对空输出写 "No new output."。
- `test_notice_message_shape_and_summary_bound`（L187-L197）：通知消息 role=user、id 非空字符串、summary 含 kind 与 label；status_line 生成 "[status: completed]"。
- `test_quiet_delivery_never_wakes`（L200-L211）：completion_delivery="quiet" 时只 inject。
- `test_awaited_settlement_is_not_suppressed_as_released_read`（L214-L234）：await 消费优先，released-read 结束后也不重复投递。
- `test_notice_respects_producer_output_limit`（L237-L258）：output_limit_bytes=40 与 inline_output_bytes=0 时通知 UTF-8 字节数不超过 40 且提示 job_output/job_list。

## 依赖与契约
- 依赖 `v1_09_helpers`（FakeAgent、gated_producer、instant_producer、user_message、wait_until）与 bookfriend.harness.jobs（JobSpec/JobRegistry/JobsNotifier、notify 模块的 fit_completion_notice、inline_completion_notice、public_job、status_line）。
- 契约：通知以 user/message 形式进入 agent.followup（next-turn）或 agent.inject（next-step）；source.kind 为 tool-jobs。
- 不依赖真实数据库或端口，全部内存与线程门控。

## 风险与边界
- 直接访问 `registry._store[job_id].waiters` 私有状态，内部结构变化会破坏用例。
- 大量 wait_until 轮询，存在时序抖动可能；`time.monotonic` 断言未在此文件出现，但线程 join 依赖 completed 状态先行。
- 未覆盖多层 agents 回调同时命中的场景；take_pending 后续语义仅断言非 None。
