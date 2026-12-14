# src/bookfriend/harness/jobs/__init__.py
- sha256: cf8984565e3c563cf0996ec8b4fcd3104620d3884729cefeb9858893ae5fe0d4
- category: code
- loc: 59
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为后台作业子包门面，聚合作业注册表、环形输出、通知渲染、投影与工具注册。
- 统一导出作业状态常量、类型词汇与作业工具提示文本，供运行时与 API 层共用。
- 用 `__all__` 固定 28 个公开符号。

## 关键实现
- 控制与工具（L3）：`JOBS_PROMPT_TEXT`、`PUBLIC_JOB_SCHEMA`、`register_job_tools`。
- 通知（L4-L9）：`JobsNotifier`、`public_job`、`render_model_delta`、`status_line`。
- 投影（L10）：`JobCatalogProjection`、`jobs_registry`。
- 注册表（L11）：`JobHandle`、`JobRegistry`。
- 类型（L12-L29）：`ACTIVE_STATUSES`、`TERMINAL_STATUSES`、`JobChannel`、`JobChunk`、`JobError`、`JobOutcome`、`JobOutputRead`、`JobOutputSource`、`JobRead`、`JobRun`、`JobSettleCause`、`JobSourceRead`、`JobSpec`、`JobStatus`、`JobView`、`is_terminal`。
- `__all__`（L31-L59）：常量置顶，其余按名称排序。

## 依赖与契约
- 仅包内相对导入；导入本模块即加载 controls/notify/projection/registry 全部实现。
- 契约：作业状态词表（`ACTIVE_STATUSES`/`TERMINAL_STATUSES`/`is_terminal`）与视图类型是本包对外的主接口，`JobRegistry` 的状态机所依赖的判定由此集中导出。
- 未导出 `Pump`（`jobs/pump.py` L20）：拉取泵属包内实现细节，只由 `jobs/registry.py` L275 使用。
- 使用方：`app/runtime.py` L44 导入 `JobRegistry`；`harness/knowledge/jobs.py` L13 导入本包类型；`server.py` 导入 `JobError` 做异常映射。

## 风险与边界
- 门面同时导出工具注册函数与投影工厂，装配方需要自行选择 `register_job_tools` 与 `jobs_registry` 的组合，本文件不作说明。
- `jobs_registry` 与 `JobRegistry` 名字近似但职责完全不同（投影 vs 执行），易误用。
- 本文件不含逻辑，未发现显式风险。
