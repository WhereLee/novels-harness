# src/bookfriend/harness/knowledge/__init__.py
- sha256: c1ff47774a29879b9e903978ee08fb4b12a8ec97f5c6a80ada6d17d7841242a3
- category: code
- loc: 15
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为知识子包门面，聚合知识作业映射、无人值守探测策略与探测执行器。
- 导出知识作业错误与探测答案折叠函数，供 app 层发起无人值守探测。
- 用 `__all__` 固定 6 个公开符号。

## 关键实现
- 作业层（L3）：从 `.jobs` 引入 `KnowledgeJobError`、`KnowledgeJobs`。
- 策略层（L4）：从 `.policy` 引入 `KNOWLEDGE_DENY`、`knowledge_tool_filter`。
- 探测层（L5）：从 `.probe` 引入 `ProbeAgent`、`ProbeAnswer`、`fold_events`。
- `__all__`（L7-L15）：六个名字按字母序排列。
- docstring（L1）标注版本与决策依据："V1-11b: knowledge job mapping and unattended probe policy (D-93/D-65)"。

## 依赖与契约
- 仅包内相对导入；导入本模块会加载 jobs.py（依赖 `harness.jobs`）与 probe.py（依赖 agent 循环）。
- 契约：`KnowledgeJobs` 包装 `harness.jobs.JobRegistry`（见 `app/compose.py` L28 以 `harness.jobs` 构造），因此知识探测以通用后台作业承载。
- 无人值守约束由 `knowledge_tool_filter` 表达（黑名单 `ask_user`、`update_reading_profile`、`research`）。
- 使用方：`app/compose.py` L6 导入 `KnowledgeJobs`；`app/probe.py` L20 导入 `ProbeAnswer` 与 `knowledge_tool_filter`；`server.py` 导入 `KnowledgeJobError` 做异常映射。

## 风险与边界
- 门面同时耦合作业注册表与 agent 驱动，导入面较重；任一子模块的导入错误会阻断知识能力。
- `ProbeAgent` 与 `KnowledgeJobs` 的调用顺序未在本文件说明，使用方需自行确保作业注册表已挂控制器。
- 本文件不含逻辑，未发现显式风险。
