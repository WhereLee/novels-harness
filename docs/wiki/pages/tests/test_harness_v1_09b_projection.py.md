# tests/test_harness_v1_09b_projection.py
- sha256: d4b700cc55d144c6e836e3ed93a4c7f6332a323b3878fc8b5fd8fb9d3fbb4261
- category: test
- loc: 151
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 JobCatalogProjection 的折叠语义：注册行 running、结算后 completed 与 detail 传递。
- 验证首次结算胜出、重复注册被忽略、未知作业结算被忽略。
- 验证 inheritedEventCount 之前的事件不进入目录视图。
- 验证 JobRegistry 产生的事件可折叠进目录，且 jobs_registry 契约快照包含 jobCatalog 条目。

## 关键实现
- `registered`（L10-L20）/`settled`（L23-L38）：构造 job/registered 与 job/settled 事件数据；producerReported 由 status/cause 推导。
- `fold`（L41-L49）：用 JobCatalogProjection 初始化后逐条 append 事件并 apply，返回 view。
- `test_registered_row_is_running_then_settled`（L52-L61）：仅注册时 status=running；补结算后 finishedAt=20、cause=producer、detail="exit code: 0"。
- `test_first_settlement_wins_over_late_duplicate`（L64-L74）：第二次 completed 结算不覆盖首个 failed 状态与 detail。
- `test_duplicate_registration_is_ignored`（L77-L97）：重复 jobId 注册不更新 startedAt 与 label。
- `test_settlement_of_unknown_job_is_ignored`（L100-L102）：无注册行的结算被忽略，jobs 为空。
- `test_inherited_events_are_pre_fold_history`（L105-L111）：inherited=1 时首条事件视为历史，视图为空。
- `test_registry_events_fold_into_the_catalog`（L114-L129）：真实 JobRegistry 启动并完成后，目录行 jobId 与状态、cause 一致。
- `test_jobs_registry_includes_catalog_and_contract_entry`（L132-L151）：jobs_registry 键含 jobCatalog 及 subagentCatalog/subagentRun/transcript；EXTENSIONS["jobs"] stateVersion=1、keys=["jobCatalog"]；snapshot_contract 条目 viewSchema 为 "jobCatalog.v1"。

## 依赖与契约
- 依赖 bookfriend.harness.api.contract（EXTENSIONS、snapshot_contract）、harness.jobs（JobCatalogProjection、JobRegistry、JobSpec、jobs_registry）、harness.session.Session/SessionHeader。
- 依赖 `v1_09_helpers`（FakeAgent、instant_producer、wait_until）。
- 事件契约：job/registered 与 job/settled 的字段（jobId、owner、kind、label、startedAt/finishedAt、status、cause、producerReported、detail）。

## 风险与边界
- 视图字段名与事件 JSON 键硬编码，事件 schema 调整会直接破坏折叠断言。
- 直接构造 Session 事件绕过注册的工具路径，未验证与真实通知/工具的联动。
- inherited 语义只覆盖整条事件边界，未覆盖继承中截断的半行场景。
