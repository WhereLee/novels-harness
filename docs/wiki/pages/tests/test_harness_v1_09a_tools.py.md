# tests/test_harness_v1_09a_tools.py
- sha256: 92818e0aa8aa2e3e247d74778515e1562a45e2f1bb847cb2363b27d8d91f5d4e
- category: test
- loc: 209
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 register_job_tools 注册的 job_output/job_list/job_kill 工具语义。
- 验证增量输出读取（stdout/stderr/result）与状态行渲染、二次读取为空。
- 验证 wait 超时、用户 steer 提前释放、pending 通知撤回、kill 结果分类。
- 验证跨会话访问、非法参数、缺失 agent 上下文的错误码。

## 关键实现
- `setup`（L27-L41）：以 agents 回调与可选 inline_output_bytes 构造 JobRegistry/JobsNotifier，并注册作业工具到独立 ToolRegistry。
- `run_tool`（L44-L53）：用 ToolRunContext（call_id、cancel、agent）直接调用 tool.execute。
- `test_job_output_reads_delta_then_result_and_renders_status`（L56-L80）：首次读取含 "one "、"[stderr]\nerr" 与 "RESULT"；render 文本以 "[status: completed]" 结尾；第二次读取返回空串。
- `test_job_output_wait_timeout_returns_running_state`（L83-L101）：timeout_ms=50 时约 2 秒内返回，status 属于 running/stopping。
- `test_user_steer_releases_wait_and_marks_detail`（L104-L124）：用户消息进入 next-step 后 wait 提前返回，job.detail 含 "user steered"。
- `test_job_output_withdraws_pending_notice`（L127-L145）：读取输出后先前 followup 通知 id 从 inbox.next_turn 消失，文本含内联输出。
- `test_job_list_and_kill_outcomes`（L148-L171）：列表渲染格式 "<id> [stats] completed — count chapter 3"；已完成作业 kill 返回 already-finished 且不新增通知；运行中作业 kill 返回 cancellation-requested 并最终 killed。
- `test_foreign_and_invalid_arguments`（L174-L198）：他会话访问 JOB_FOREIGN_SESSION；空 job_id 与负 timeout_ms 为 INVALID_ARGS。
- `test_missing_agent_context_is_rejected`（L201-L209）：agent=None 时 job_list 抛 TOOL_ERROR。

## 依赖与契约
- 依赖 `v1_09_helpers`（FakeAgent、gated_producer、instant_producer、user_message、wait_until）与 bookfriend.harness.jobs（JobOutcome、JobSpec、JobRegistry、JobsNotifier、register_job_tools）。
- 依赖 harness.llm.cancel.CancelToken 与 harness.tools（ToolRegistry、ToolRunContext、ToolRuntimeError）。
- 工具契约：job_output 参数 job_id/wait/timeout_ms；job_kill 返回 outcome 枚举值 already-finished/cancellation-requested；错误码 JOB_FOREIGN_SESSION、INVALID_ARGS、TOOL_ERROR。

## 风险与边界
- 断言输出渲染的精确字符串（含 em dash "—"），格式微调即失败。
- 时间断言（< 2s）依赖调度速度，重负载 CI 下可能抖动。
- 未覆盖 stderr 与 result 交错顺序、job_output 重复 wait 组合以及 notifier 关闭后的行为。
