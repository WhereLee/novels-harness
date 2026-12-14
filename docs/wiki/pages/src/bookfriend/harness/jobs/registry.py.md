# src/bookfriend/harness/jobs/registry.py
- sha256: 9d91a12ff74101b66f999e8891f43c7040c0a48349991b8c34e91c1d2050cbc0
- category: code
- loc: 811
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 进程内内存作业注册表：作业注册、所有者隔离、并发限额、输出环读取、取消、等待、拆除与重启恢复。
- 把作业生命周期写入所属会话（job/registered、job/settled 事件），并由 `recover` 为无结算记录的注册补记孤儿失败。
- 通过监听器向外发布 registered/stopping/output/progress/settled/removed 事件。

## 关键实现
- 默认配置（L29-L37）：每 owner 并发 10、环保留 256KB、结算后 16KB、pump 轮询 150ms；`_TERMINAL` 与 `_UNOWNED` 哨兵。
- `JobHandle`（L46-L78）：producer 面；`append` 经 `_handle_append` 进入环，`update_progress` 更新进度；结算后写入被丢弃而不是抛错。
- `_TrackedJob`（L81-L108）：单个作业的全部状态（ring、model_cursor、waiters、settled Event、pump、spill_paths、tool_call、scope 等）。
- `subscribe`（L142-L155）返回移除回调；`_emit`（L157-L164）逐监听器调用并吞掉异常只记 warning。
- `attach_controller`（L166-L174）：未挂 controller 时 `start` 直接拒绝（JOB_CONTROLLER_UNAVAILABLE）。
- `start`（L178-L308）：先解析 owner agent 与 session（owner 不活则 JOB_OWNER_NOT_LIVE），校验 kind/label/outputLimitBytes；持锁检查限额与 disposed，生成 `kind-hex` 形式的 job id 并预留 starting 计数；在锁外执行 `spec.run(handle)`（注释说明避免 producer 内 join 死锁），提交阶段再次检查 disposed 与 owner 已被拆除；提交失败时锁外 `hooks.cancel` 并抛错；成功后发 registered、按 spec.output 启动 `Pump`，并给 `hooks.done` 注册 `_on_done`（L287-L305）做结算。
- 读接口：`list`（L312-L321）按 caller 过滤只显示无主或自己的作业；`get`/`result`（L323-L331）；`read`（L333-L352）从 model_cursor 消费输出并在终点一次性交付 result，且把环裁剪到结算保留上限；`read_at`（L354-L371）校验非负字节偏移。
- 控制接口：`kill`（L375-L397）先在锁外 cancel，再把状态改为 stopping 并置 settle_cause=kill；`wait`（L399-L437）校验正超时，注册 Event 等待并支持 CancelToken 中断（ABORTED），finally 清理；`remove`（L439-L447）只允许已结束作业。
- 拆除：`dispose_owner`（L451-L459）把 agent 记入 WeakSet 退役集，取消并等待其全部作业后移除；`dispose_all`（L461-L472）先置 `_disposed` 关闭提交窗口再取消全部。
- `recover`（L476-L516）：扫描会话中继承计数之后的 job/registered 与 job/settled，对未结算者追加 status=failed、cause=teardown、detail=orphaned 的 job/settled，最后 flush，返回标记数。
- 内部：`_commit_job`（L528-L558）构造 `_TrackedJob` 并写 job/registered；`_expect`（L567-L580）做 id 校验与所有者隔离（JOB_FOREIGN_SESSION）；`_view`（L582-L602）汇总视图并对 spill_paths 去重；`_record`（L604-L630）把生命周期事件写入会话，异常只记日志。
- `_append_ring`（L650-L683）持锁检查终态并追加环、发 output 事件；`_handle_progress`（L685-L696）终态后丢弃；`_spill`（L698-L702）按 index 记录 spill 路径。
- `_settle`（L704-L765）：只结算一次；非法 outcome 状态降级为 failed；killed 时拼接 kill_reason；写结算事件、裁剪环（不低于未消费字节）、唤醒 waiters 并置 settled；随后锁外停 pump 并发 settled/output 事件。
- `_cancel_for_teardown`（L767-L795）：先置 settle_cause=teardown 再锁外 cancel，cancel 抛错时直接结算为 failed；`_drop`（L797-L801）移除并广播 removed。

## 依赖与契约
- imports：`..session.Session/now_ms`、`pump.Pump`、`ring.OutputRing`、`types`（JobSpec/JobRun/JobOutcome/JobView/JobError/is_terminal/ACTIVE_STATUSES）。
- 事件契约：job/registered 与 job/settled 的字段（jobId/owner/kind/label/startedAt/finishedAt/status/cause/producerReported/detail）与 `session/events.py` 的 `_validate_job_registered`/`_validate_job_settled` 对齐。
- 作业状态集合 running/stopping/completed/killed/failed，终态为后三者。

## 风险与边界
- `start` 在锁外执行 `spec.run`，若 producer 长时间阻塞在 run 内，starting 计数会占用并发名额（提交前已计入配额）。
- `_on_done` 里 `job` 变量是提交成功后的局部名，若 `hooks.done` 已完成回调早于提交，回调仍会在提交后触发，但两条路径间的抢占顺序仅靠 Future 语义保证。
- `wait` 只保证超时与取消语义，超时返回时作业并未停止，调用方需自行 kill。
- `recover` 对 session.append/flush 异常只记 warning，孤儿结算可能缺失而不影响返回计数。
- `dispose_all` 后 `_listeners` 清空，后续 subscribe 仍会追加，但注册表已拒绝新作业。
