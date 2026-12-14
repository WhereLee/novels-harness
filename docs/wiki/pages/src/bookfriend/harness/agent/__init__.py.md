# src/bookfriend/harness/agent/__init__.py
- sha256: 17c032421f025643a70d43002a7ba0c8ea68ad82919e4c8c6746c28e5a952a67
- category: code
- loc: 56
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 agent 子包门面，聚合错误、持久收件箱、回合/步骤驱动、消息构造、提示装配、流尝试与工具快照。
- 统一导出 agent 选项与阶段类型，供 app 层构造 `AgentLoop` 与 `AgentOptions`。
- 用 `__all__` 固定 28 个公开符号，docstring 标明属 V1-04 agent 循环。

## 关键实现
- 错误（L3-L9）：`AgentBudgetExceeded`、`AgentCancelled`、`AgentDisposed`、`AgentError`、`AgentStepRecoveryError`。
- 收件箱（L10）：`AgentInbox`、`InboxProjection`、`InboxState`、`new_user_message`。
- 循环（L11）：`Agent`、`AgentHandle`、`AgentLoop`、`TurnStoppingHook`。
- 消息与提示（L12-L13）：`request_message`、`request_messages` 与 `PromptAssembler`、`PromptAssembly`、`StaticSystemPrompt`。
- 流与步骤（L14-L15）：`AssistantStreamAttempt`、`ToolStep`。
- 类型（L16-L25）：`AgentCancelCause`、`AgentOptions`、`AgentStatus`、`IdlePhase`、`MaintenancePhase`、`Phase`、`PreStepDecision`、`RunningPhase`。
- `__all__`（L27-L56）：类与函数按字母序排列。

## 依赖与契约
- 仅包内相对导入；导入本模块会加载 loop.py、inbox.py、stream.py 等较重实现。
- 契约：`AgentOptions` 与 `Phase` 家族是驱动层与装配层之间的配置/状态词表；`PreStepDecision` 与循环的前置钩子配合。
- 使用方：`app/runtime.py` L30 从本包导入驱动组件；`app/probe.py` L17 导入 `AgentLoop`、`AgentOptions`、`new_user_message`；测试亦以本门面为入口。
- 本文件不导出 `harness.agent.errors` 之外的异常基类，错误层级以 `AgentError` 为根。

## 风险与边界
- 门面把驱动循环与消息/提示装配一起加载，导入成本较高且耦合面宽。
- `Phase`、`IdlePhase`、`MaintenancePhase`、`RunningPhase` 并列导出，阶段模型的关系需查 types.py，本文件不体现继承与判别方式。
- 本文件不含逻辑，未发现显式风险。
