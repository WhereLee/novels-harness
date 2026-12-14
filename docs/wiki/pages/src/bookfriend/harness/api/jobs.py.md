# src/bookfriend/harness/api/jobs.py
- sha256: 74a3d58786d2710bad6324e633b8eea01954c5efcef471fe020f2a01e114a53f
- category: code
- loc: 261
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现 job 控制面：把 JobRegistry 与投影中的 jobCatalog 合并为统一作业名册，提供详情、输出读取与人工终止。
- 定义 JobControlService 业务方法及错误码到 HTTP 状态的映射，并把四个 REST 路由挂到 APIRouter。
- 区分 live（进程内注册表）与 durable（会话投影）两类作业来源。

## 关键实现
- `_live_row`（L42-L43）把 JobView.to_dict 标记 source="live"；`_durable_row`（L46-L58）把投影行映射为 id/kind/label/status/startedAt/source="durable"，并携带可选 finishedAt/cause/detail/producerReported。
- `_require_registry`（L72-L77）：未配置 registry 抛 ServiceError("NOT_CONFIGURED")。
- `_durable_rows`（L79-L88）：从会话快照取 "jobCatalog" 投影的 value.jobs 列表，非法结构返回空。
- `list_view`（L90-L112）：status 必须属于 _STATUS_VALUES（L16-L18），否则 INVALID_ARGS；live 行来自 registry.list(session_id)，durable 行过滤掉与 live 同 id 者，可按 status 过滤，返回 {"jobs": [...]}。
- `detail`（L122-L132）：先查 live，JobError 的 JOB_NOT_FOUND/JOB_FOREIGN_SESSION 时回退 durable 查找，仍无则 ServiceError("JOB_NOT_FOUND")。
- `output`（L134-L165）：校验 from_byte 为 int 且非 bool；live 不存在时若 durable 存在则抛 JOB_OUTPUT_UNAVAILABLE（输出不持久化），否则 JOB_NOT_FOUND；registry.read_at 的 ValueError 转 INVALID_ARGS；返回 job/chunks/next/lossy。
- `kill`（L167-L182）：先确认作业存在（否则 JOB_NOT_FOUND），调用 registry.kill(job_id, session_id, KILL_REASON="cancelled by the user")；随后重取作业，JobError 时 job 置 None；返回 outcome 与 job。
- `register_job_routes`（L185-L259）：check 先做 authorize(read/write)，control 为 None 回 404 NOT_CONFIGURED；failure 将 ServiceError/JobError 按 _STATUS_BY_CODE（L20-L31）映射，未映射码记 warning 后回 500 INTERNAL；路由为 GET /api/harness/sessions/{session_id}/jobs、GET .../jobs/{job_id}、GET .../jobs/{job_id}/output（query 参数 from，默认 0，别名映射到 from_）、POST .../jobs/{job_id}/kill。

## 依赖与契约
- 依赖 fastapi（APIRouter、Query、JSONResponse）、`..jobs`（JobError、JobRegistry、JobView）、`.controller`（HarnessSessionService、ServiceError）。
- JobRegistry 契约：list(session_id)、get(job_id, session_id)（抛 JobError）、read_at(job_id, from_byte, session_id) 返回含 chunks/next_offset/lossy 的读取结果、kill(job_id, session_id, reason)。
- 投影契约：会话快照需含 "jobCatalog" 投影，value.jobs 为 durable 作业行。

## 风险与边界
- output 的 from_byte 只校验类型不校验非负，负值依赖 registry.read_at 抛 ValueError 兜底为 INVALID_ARGS。
- durable 作业没有 live 注册表时不可读取输出，接口以 JOB_OUTPUT_UNAVAILABLE 明确该边界。
- kill 可能因竞态在 registry.kill 后作业消失，故重取失败时 job 返回 None 而不报错。
