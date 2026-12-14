# tests/test_server.py
- sha256: 48090b5ea2bb1f8deff589dc171c4445cf5941bcfc49da69003cbf4c5539b157
- category: test
- loc: 424
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 bookfriend.server 的 FastAPI 路由：健康检查、书籍上传/列表/详情、阅读器缓存。
- 覆盖知识库动作端点（consolidate/select-prior/eval）与只读端点（overview/wiki/priors/probes/reports）。
- 覆盖知识异步作业（?async=1）的 legacy 负载、冲突 409、失败详情、429 限流与提交失败回滚。

## 关键实现
- `make_client`（L19-L24）：monkeypatch server.library 与 LIBRARY_ROOT 到 tmp_path，并设 BOOKFRIEND_AUTO_PROFILE=off 阻止上传后后台建档打模型。
- `upload_book`（L27-L42）：以 multipart 上传两章纯文本，断言 200 并返回 JSON。
- `test_book_cache_reuses_one_reader_per_fingerprint`（L45-L58）：`server._book_for` 同记录两次返回同一对象。
- `test_health_reports_setup_state`（L60-L72）：ok/model/api_key_configured/web_built/library 字段齐备。
- `test_upload_book_and_list`（L74-L84）：title、chapter_count=2，详情状态 ready 且章节数 2。
- `test_knowledge_action_endpoints_are_wired`（L87-L141）：替换 get_provider_config/make_client/LibrarianRunner/PriorSelectionRunner/EvalRunner 后三个 POST 均返回 {"status": "ok"}。
- `test_knowledge_endpoints_read_wiki_priors_and_probes`（L144-L231）：直写 KnowledgeStore 后校验 overview 计数、wiki 搜索、promote 返回 active、priors/probes 列表与空 reports。
- `test_journal_route_maps_session_errors`（L234-L255）：SessionNotFoundError→404、CorruptSessionError→500。
- `test_knowledge_async_job_returns_legacy_payload`（L258-L300）：异步启动返回 running/kind/job_id，轮询至 succeeded 并核对 result/error/book_id；不存在 job 与其他 book 路径均 404。
- `test_server_probe_runner_is_the_harness_runner`（L303-L319）：`_make_probe_runner` 返回 HarnessProbeRunner 且 prior_text/prior_id 透传。
- `test_knowledge_async_job_conflicts_and_failure_detail`（L322-L383）：同书并发提交第二次 409；created_at 稳定、重复读取结果一致；后台抛 HTTPException 时 status=failed 且 error 为 detail 文本。
- `test_knowledge_async_job_limit_maps_to_429`（L386-L403）：submit 抛 JobError(JOB_LIMIT_REACHED) 时两次请求均 429。
- `test_knowledge_async_submit_failure_releases_busy_flag`（L406-L424）：submit 抛 RuntimeError 时两次均 500，证明失败后忙标志被释放。

## 依赖与契约
- 被测模块：bookfriend.server.app（模块级 library/LIBRARY_ROOT/_book_for/_make_probe_runner/_knowledge_jobs/_do_eval/production_harness）、bookfriend.knowledge（KnowledgeStore/WikiEntry/PriorVersion/ProbeCase）、bookfriend.library.Library。
- 依赖 fastapi.testclient.TestClient 与 monkeypatch 环境变量 BOOKFRIEND_AUTO_PROFILE=off。
- 使用 tmp_path 隔离书库目录，不监听真实端口。

## 风险与边界
- 异步作业用例以 5 秒 deadline 轮询并 sleep(0.01)，慢机器上可能超时；断言依赖 job 字典字段名（job_id/created_at/error）。
- `_do_eval`、`_book_for`、`_knowledge_jobs` 等私有符号被直接 monkeypatch，属白盒耦合。
- 章节切分逻辑只覆盖两章简单文本，未覆盖上传失败、超大文件或 pdf/epub 分支。
