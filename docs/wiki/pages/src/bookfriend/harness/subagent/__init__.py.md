# src/bookfriend/harness/subagent/__init__.py
- sha256: 122b42be4086e87f78870f9c4db2f17dbb1c198f4d0894066fb5343e04316b8f
- category: code
- loc: 62
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为子代理激活运行时子包门面，聚合控制工具、错误、命名、投影、运行时与类型六个模块。
- 统一导出等待时长常量与三类工具注册函数，供装配层一次性接入子代理能力。
- 用 `__all__` 固定 26 个公开符号。

## 关键实现
- 控制层（L3-L10）：`WAIT_DEFAULT_MS`、`WAIT_MAX_MS`、`WAIT_MIN_MS` 与 `register_control_tools`、`register_delegate_tool`、`register_subagent_tools`。
- 错误与命名（L11-L12）：`SubagentError`、`ROOT_AGENT_NAME`、`NameReservations`、`is_agent_name`、`join_agent_path`。
- 投影（L13-L17）：`SubagentCatalogProjection`、`SubagentRunProjection`、`subagent_registry`。
- 运行时（L18-L24）：`CATALOG_VERSION`、`DESCRIPTOR_VERSION`、`STRUCTURED_OUTPUT_TOOL`、`SubagentRuntime`、`settlement_summary`。
- 类型（L25-L33）：`SubagentActivation`、`SubagentActivationSpec`、`SubagentCapacity`、`SubagentDelivery`、`SubagentResult`、`SubagentRunInfo`、`SubagentStopReason`。
- `__all__`（L35-L62）：常量在前、类与函数按字母序混排。

## 依赖与契约
- 仅包内相对导入；导入本模块即加载 control/runtime/projection 等较重实现。
- 三个版本/标识常量（L19-L21）经此对外，与投影键、结构化输出工具名一同构成可观察契约。
- `register_subagent_tools` 聚合 `register_control_tools` 与 `register_delegate_tool`，装配方通常只调聚合函数。
- 使用方：`app/runtime.py` L62 起从本包导入子代理运行时与常量；`jobs/projection.py` L79 经 `subagent_registry()` 复用两个子代理投影键。

## 风险与边界
- 门面把运行时与控制层一起导入，任何子模块导入期错误都会阻断整个子包。
- `SubagentError` 与 `harness.jobs` 的 `JobError` 分属不同子包，异常处理需分别捕获。
- 本文件不含逻辑，未发现显式风险。
