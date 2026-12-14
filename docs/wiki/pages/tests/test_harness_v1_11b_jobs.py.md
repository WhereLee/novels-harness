# tests/test_harness_v1_11b_jobs.py
- sha256: 7824ccf7ffbde8cd92eba9231f9a6835e1c359e0394528745020879538d4ec60
- category: test
- loc: 274
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 KnowledgeJobs 把知识任务挂载到 harness JobRegistry 的对接层（模块文档串标注 D-65 收口）。
- 覆盖 legacy 负载字段、错误详情（KnowledgeJobError 原文、意外异常截断）、并发上限与保留裁剪。
- 覆盖 scope 序列化规则与运行中作业不被裁剪的计数语义。

## 关键实现
- `make_jobs`（L19-L22）：构造 JobRegistry（可设每 owner 并发上限）并 attach_controller，返回 registry/KnowledgeJobs/detach。
- `wait_settled`（L25-L37）：以 0.01s 轮询 jobs.poll 直到 status != running，超时抛 AssertionError。
- `test_submit_requires_attached_controller`（L40-L52）：未挂控制器时 submit 抛 JobError(JOB_CONTROLLER_UNAVAILABLE)。
- `test_completed_job_maps_to_legacy_payload`（L54-L93）：负载键集合固定为 job_id/book_id/kind/status/result/error/created_at/finished_at；result 为 work 返回值，error 为空串；registry.get 的 scope={"bookId":"book-1"}，registry.result 重复调用返回同一 JSON 串；跨书 poll 抛 KeyError。
- `test_knowledge_job_error_detail_is_user_facing`（L96-L115）：KnowledgeJobError 的文本原样进入 payload.error，result 为 None。
- `test_unexpected_error_detail_is_typed_and_truncated`（L118-L137）：RuntimeError 详情以 "RuntimeError: " 开头且整体截断为 300 字符。
- `test_job_limit_keeps_legacy_detail_path`（L140-L162）：owner_limit=1 时第二个 submit 抛 JobError(JOB_LIMIT_REACHED)，首个仍能正常结算。
- `_sleep_until`/`_noop_producer`（L165-L176）：时间门控 producer 与立即完成的 JobRun 替身。
- `test_scope_serializes_only_when_present`（L189-L209）：带 book_id 的作业 to_dict 含 scope，普通作业字典不含 scope 键。
- `test_settled_jobs_are_pruned_to_the_retention_bound`（L212-L233）：retain=2 时提交并等待 3 个后，最早的 id 在 registry.get 处抛 JobError，后两个仍可读。
- `test_prune_keeps_running_jobs_and_counts_them`（L236-L274）：允许 4 并发、保留 2；一个慢作业 + 3 个快作业后慢作业仍 running、内部 `_order` 长度不超过 3、最早快作业已被裁剪；放行后慢作业变 succeeded。

## 依赖与契约
- 被测模块：bookfriend.harness.knowledge（KnowledgeJobs/KnowledgeJobError）、harness.jobs（JobRegistry/JobSpec/JobRun/JobOutcome/JobError）。
- API 契约：submit(kind=..., book_id=..., label=..., work=callable) 返回 job_id；poll(book_id, job_id) 返回 legacy 字典；registry.get/result/start/dispose_all。
- 时间契约：所有等待有 5s 上限，轮询间隔 0.01s。

## 风险与边界
- 依赖真实线程池与轮询，慢环境下 5s 上限可能触发 AssertionError；`_sleep_until` 以 2s 硬截止制造并发窗口。
- 断言内部属性 `jobs._order` 与错误详情长度 300、前缀 "RuntimeError: " 等实现细节。
- dispose_all 需在每个用例 finally 中调用，否则线程池残留会污染后续用例；未覆盖进程重启后 durable 名册的读取（由 API 层用例承担）。
