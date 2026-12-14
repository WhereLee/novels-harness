# tests/test_harness_v1_09a_registry.py
- sha256: 43f842986cbe4ef4023a028c25f3763fc047f58cd67810330d00dd26c314bae2
- category: test
- loc: 591
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 `JobRegistry` 的启动校验、所有者解析、并发配额与跨会话隔离（L41-L130）。
- 验证 job 生命周期事件：`registered`、`stopping`、`settled`、`removed` 的顺序与载荷（L132-L163、L341-L354）。
- 覆盖输出游标的消费、结算裁剪与丢弃标记（lossy）（L258-L302、L405-L422）。
- 覆盖崩溃恢复 `recover`、owner 销毁、dispose_all 的终态语义（L357-L402、L567-L591）。

## 关键实现
- `make_registry`（L31-L34）统一调用 `attach_controller`；无 controller 时 `start` 报 `JOB_CONTROLLER_UNAVAILABLE`（L41-L45）。
- `test_start_validates_kind_label_and_limit`（L48-L56）：空 kind、空 label、`output_limit_bytes=0` 均抛 `ValueError`。
- `test_owner_resolution_errors`（L59-L68）：无 `agents` 解析器报 `JOB_OWNER_REGISTRY_UNAVAILABLE`，解析为 None 报 `JOB_OWNER_NOT_LIVE`。
- `test_registration_records_durable_event_and_staged_output`（L71-L88）：`job/registered` 携带 jobId/owner/kind/label，`output_total` 为 6。
- `test_foreign_session_cannot_read_or_control`（L91-L106）：外部会话读得 `JOB_FOREIGN_SESSION`，`list` 为空，`kill` 同样被拒。
- `test_concurrency_limit_per_owner`（L109-L129）：第三个并发任务报 `JOB_LIMIT_REACHED`。
- `test_kill_requests_cancellation_then_settles_killed_with_reason`（L132-L163）：`kill` 返回 `requested`，detail 拼接为 `exit code: 3; no longer needed`，二度 kill 返回 `already-finished`。
- `test_first_terminal_wins_over_late_producer`（L166-L197）：teardown 强制失败后，晚到 producer 不得改写终态（`producerReported=False`）。
- `test_wait_timeout_returns_running_view_and_settlement_reports_awaited`（L212-L230）：超时返回 `running`，结算事件标记 `awaited=True`。
- `test_settlement_keeps_unread_bytes_then_trims_to_settled_cap`（L280-L302）：`settled_retain_bytes=8` 时 `read_at(0)` 得 `23456789` 且 `lossy=True`。
- `test_recover_marks_orphaned_registrations`（L357-L402）：仅注册未结算的 job 补写 failed/teardown，detail 以 `orphaned:` 开头，二次 recover 返回 0。
- `test_reservation_held_at_commit_entry`（L548-L564）：在 `_commit_job` 入口观测到 `_starting` 计数为 1。

## 依赖与契约
- 依赖 `bookfriend.harness.jobs`：`JobRegistry`、`JobSpec`、`JobRun`、`JobOutcome`、`JobOutputSource`、`JobSourceRead`、`JobError`。
- 依赖 `v1_09_helpers`：`FakeAgent`、`instant_producer`、`gated_producer`、`buffer_source`、`failing_source`、`wait_until`、`collect_events`、`events_of`。
- 会话事件契约：`job/registered` 与 `job/settled` 由 `agent.session` 持久化，字段含 `jobId`、`status`、`cause`、`producerReported`。
- 取消契约：`CancelToken.cancel(CancelReason.USER)` 使 `wait` 抛 `JobError(name="AbortError")`。

## 风险与边界
- 直接读取私有成员 `registry._store[job_id].waiters`、`registry._starting`、`registry._disposed`（L225、L249、L559、L585），内部结构变更即失败。
- 多线程用例依赖 `wait_until` 与 5 秒 join（L226、L251），CI 高负载时可能抖动。
- `test_pump_final_drain_captures_late_bytes`（L425-L451）以调用计数区分首轮空读与末轮取字节，对 pump 次数敏感。
- 未覆盖 Windows 进程句柄与真实子进程退出码路径，producer 均为内存桩。
