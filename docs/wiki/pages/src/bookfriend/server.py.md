# src/bookfriend/server.py
- sha256: f38beb4ca5b23c13b220baacf87a2305d91ec42b6de316543ccf4a0adda23b77
- category: code
- loc: 1018
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- FastAPI 应用装配：加载 settings 与日志、请求 ID 中间件、内部鉴权、CORS、挂载 harness 与生产路由（L56-L162）。
- 书库 API：健康检查、书目列表与详情、上传/替换正文、章节读取、后台生成阅读档案（L404-L633）。
- 知识、建图、先验选择与评测任务：同步直跑与异步 job registry 两套入口（L220-L953）。
- 会话 journal 端点，以及静态前端托管与 SPA 回退（L971-L1018）。

## 关键实现
- 模块级 settings（L56-L64）：`claim_check`、`library_root`、`max_upload_bytes`、`internal_auth_secret`；`_lifespan` 在线程池里 bootstrap 导入旧会话，失败不阻塞启动（L71-L77）。
- `RequestIdMiddleware`（L84-L129）：纯 ASGI 实现，读取或生成 `x-request-id`，绑定日志上下文并回写响应头，同时记录状态码与耗时。
- `_book_for`（L165-L179）：以 `(record.id, fingerprint 或 created_at)` 为键的 LRU 缓存，容量取自 `settings.book_cache_size`。
- 工作锁（L153-L213）：`_begin_knowledge_run`、`_begin_book_replace`、`_end_book_replace` 在 `_work_lock` 下协调聊天、知识任务与换正文，实际工作在锁外执行。
- `_submit_knowledge_job`（L220-L271）：先占住 book，`work` 异常包成 `KnowledgeJobError`；`JOB_LIMIT_REACHED` 转 429，其他异常转 500 并释放占用。
- `replace_book`（L560-L615）：取得占位后重读 record，指纹变化时清理 pending ask、归档知识并重启档案构建。
- `_build_profile_async`（L477-L520）：后台线程建档案；写回前在工作锁内复核指纹，保留旧 overlay/boundaries/angles 并递增版本。
- `_knowledge_overview`（L300-L340）：合并 `KnowledgeDB.overview` 与 `prior_selection.json`、`eval_report.json` 的精选字段。
- Wiki 状态端点（L717-L770）：promote/quarantine/archive 调 `KnowledgeStore.wiki` 后 `KnowledgeDB.sync()`，KeyError 转 404、ValueError 转 400。
- `spa_fallback`（L1002-L1018）：拒绝 `api/`、`v1/`、`health` 前缀，先用 `relative_to` 做目录逃逸校验，再回退 `index.html`。

## 依赖与契约
- 依赖 `novel_harness.config`（PROJECT_ROOT/get_model/get_provider_config/load_env）、`.app.compose`（library/harness/metrics/knowledge_jobs）、`.app.routes`、`.harness.api.fastapi`。
- 环境键：`BOOKFRIEND_PROTOCOL`、`BOOKFRIEND_PROTOCOL_FALLBACK`、`BOOKFRIEND_FALLBACK_MODEL`、`BOOKFRIEND_WEB_DIST`、`BOOKFRIEND_LIBRARY_ROOT`、`BOOKFRIEND_AUTO_PROFILE`、`BOOKFRIEND_USE_PRIOR`。
- HTTP 契约：`/api/health`、`/api/metrics`、`/v1/models`、`/api/books*`、`/api/books/{id}/knowledge/*`、`/api/sessions/{id}/journal` 与 SPA 兜底。
- 上传体积上限来自 `settings.max_upload_bytes`，超限返回 413；换正文要求该书无活跃对话且无知识任务。

## 风险与边界
- 健康检查重新 `get_model(model_alias)` 取 provider（L406-L407），可能与 harness 内部已注册的 provider 状态不一致。
- CORS 只放行 5173 的两个本地源（L136-L145），开发端口变化会被浏览器拒绝。
- `_replacing_books` 与 harness 内部 `_replacing` 是两套状态，依赖调用顺序保持一致。
- `_use_prior` 默认关闭（L464-L474），先验选择实验在默认配置下不会生效。
- `_WEB_DIST` 在导入期求值（L987-L992），运行期修改环境变量不会生效。
