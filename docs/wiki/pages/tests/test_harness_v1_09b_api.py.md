# tests/test_harness_v1_09b_api.py
- sha256: 75b73279fbe99524f92a22f3994b885a4ec8c102ba160de52d986130a1d34ec2
- category: test
- loc: 378
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖后台作业（jobs）HTTP 面：会话级名册合并 live 与 durable 行、状态过滤、详情与输出读取。
- 覆盖 kill 语义（requested/already-finished）、越权与归属隔离、未拥有作业对所有会话可见。
- 覆盖孤儿作业恢复、结算保留上限导致的 lossy 读取、参数校验与鉴权/未配置分支。

## 关键实现
- `make_world`（L29-L38）：用 FakeAgent 注册会话，JobRegistry(agents=...) 挂控制器，create_app(service, jobs=control) 返回 TestClient 与 service/registry。
- `job_payload`（L41-L43）：统一断言 200 并取 JSON。
- `test_roster_merges_live_rows_and_reports_source`（L46-L72）：门控 producer 使行 source=live、status=running、progress=1/3；放行后 completed，status=running 过滤为空。
- `test_durable_rows_back_the_roster_after_restart`（L75-L112）：新建 JobRegistry（agents 恒 None）后行 source=durable、cause=producer，按 completed 可筛出，output 端点 404 JOB_OUTPUT_UNAVAILABLE。
- `test_orphan_recovery_shows_up_in_the_roster`（L115-L136）：仅写 job/registered 事件时 recover 后行 status=failed、detail 以 "orphaned:" 开头。
- `test_output_reads_are_non_consuming_and_offset_bound`（L139-L174）：from=0 重复读取得到同内容，from=10 返回空 chunks，模型侧 registry.read 不影响观察者偏移。
- `test_human_kill_stops_the_job_and_keeps_the_reason`（L177-L195）：首次 kill 返回 requested，作业变 killed 且 detail 含 "cancelled by the user"，二次 kill 返回 already-finished。
- `test_foreign_and_unknown_jobs_are_invisible_and_un_killable`（L198-L223）：他人作业不出现在名册，详情/output 均 404 JOB_NOT_FOUND，kill 404。
- `test_unowned_jobs_are_visible_to_every_session`（L226-L237）：无 owner 的作业对所有会话可见可读。
- `test_status_and_offset_validation`（L240-L257）：status=bogus 与 from=-1 均 400 INVALID_ARGS，未知会话 404。
- `test_authorization_and_unconfigured_surface`（L260-L272）：http_principal=guest 时 403 ACCESS_DENIED；未挂 jobs 时 404 NOT_CONFIGURED。
- `test_settled_retention_loss_is_reported`（L275-L300）：settled_retain_bytes=4 时读取 lossy=True。
- `stuck_producer`（L303-L309）与 `test_status_filter_never_resurrects_a_live_job_from_the_fold`（L312-L333）：kill 后状态 stopping，status=running 过滤不会从 durable 折叠中复活该作业。
- `test_kill_requires_write_authority`（L336-L356）：仅 read 权限时 kill 403。
- `test_kill_tolerates_record_removal_after_admission`（L359-L378）：kill 过程中记录被 dispose，仍返回 requested 且 job 为 None。

## 依赖与契约
- 被测模块：bookfriend.harness.api（HarnessSessionService/JobControlService）、harness.api.fastapi.create_app、harness.jobs（JobOutcome/JobRegistry/JobRun/JobSpec/jobs_registry）。
- 辅助模块：v1_09_helpers（FakeAgent/gated_producer/instant_producer/wait_until）。
- HTTP 契约：作业行为 {id,status,source,cause,progress,output:{total},detail,scope}；错误体 {"error":{"code":...}}。

## 风险与边界
- 以线程门控与 wait_until 驱动，依赖调度及时性；stuck_producer 使用未完成的 Future 模拟挂起，需要用例末 dispose_all 兜底。
- 直接注入 registry.kill 等内部方法（白盒），并断言私有属性 `_order` 之外的实现细节较少，但仍耦合 JobRegistry 构造参数。
- 未覆盖真实进程级重启（durable 路径以新 JobRegistry 模拟）与输出跨进程落盘的完整链路。
