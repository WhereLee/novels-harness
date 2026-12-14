# src/bookfriend/harness/agent/loop.py
- sha256: d98e7ce5732cfd0ba0b7a1ffa7daab96082fa94d306f068c5847ab5abfb2a716
- category: code
- loc: 1161
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 依赖容器与 Agent 工厂：`AgentLoop.create/resume`，恢复时调用 `inbox.restore_interrupted()`（L104-L160）。
- 单 Agent 驱动：每轮起一个 daemon 线程跑步骤循环，所有请求与结果都落到会话日志（L319-L437）。
- 消息面：`followup/steer/inject/cancel` 与唤醒语义（L206-L283）。
- 步骤执行：提示装配、上下文投影、压缩、LLM 流、工具批执行、重试与回退（L439-L1035）。

## 关键实现
- `Agent.__init__`（L164-L195）：从既有事件恢复 `_header`、`_context`、`_system_record` 与 last_turn，并构建 inbox 与 `RuntimeContextProjection`。
- `send`（L206-L219）：已取消后的唤醒改投 `next-turn`；`followup/steer/inject` 分别是 next-turn 唤醒、next-step 唤醒、next-step 不唤醒。
- `cancel`（L230-L239）：默认清空 inbox，运行或维护阶段取消 token。
- `when_idle`（L265-L275）/`dispose`（L277-L283）：join 活动线程；dispose 置位后 cancel 并等待归零。
- `_wake_driver`（L295-L317）：仅 IdlePhase 拉起线程，其余阶段置 `wake_requested`。
- `_kick`（L319-L341）：循环 `_turn()` 直到返回 False，异常交给 `error_listener`，收尾按 `wake_requested` 重启驱动。
- `_turn`（L343-L437）：写 `turn/start`，可选 `threading.Timer` 触发时间预算取消；异常路径用 `ToolCallRecovery` 补齐 `tool/result`，finally 必写 `turn/end`。
- `_pre_step`（L439-L466）：checkpoint、压缩、claim inbox、执行 `pre_step_hook`、捕获 ToolStep、装配提示，并把上下文渲染成 runtime-context 消息拼接。
- `_compact_before_step`（L468-L493）：provider/model 变化时强制压缩且错误上抛，否则压缩失败只走告警回调。
- `_step`（L503-L560）：捕获 `CONTEXT_WINDOW_EXCEEDED`，优先给 `request_error_hook`，否则压缩；仅当 surface_generation 前进才重试。
- `_step_attempts`（L562-L687）：FallbackExecutor 产出 AttemptStart/Chunk/End；成功后按 finish.kind 与是否含工具调用决定返回 completed、max-tokens 或继续。
- `_settle_attempt`（L727-L802）：成功、失败、中断三路落 `assistant/message` 或 `assistant/attempt`；中断但有可见块时带 `interrupted` 落消息。
- `_execute_tools`（L961-L1035）：ToolPipeline 加 `execute_tool_batch`，on_start/on_settle 写 `tool/call|result`，附加上下文回投 next-step。

## 依赖与契约
- 依赖 `..llm`（attempts/cancel/errors/fallback/retry/runtime/types）、`..compaction`、`..context.runtime`、`..session`、`..tools`。
- 事件契约：`turn/start|end`、`step/start|end`、`user/message`、`system/message`、`assistant/message|attempt|stream`、`tool/call|result`、`request/header|context`、`llm/retry`、`llm/retry-started`、`approval/asked|decided`。
- 流式增量按 `STREAM_PROGRESS_MIN_MS=150`（L88）节流写 `assistant/stream`，最终消息仍以 `assistant/message` 为准。
- 生产装配见 `app/runtime.py` L1265-L1274；子 Agent 复用同一 loop 与工具注册表。

## 风险与边界
- `_kick` 只把异常交给 `error_listener`（L325-L330），未挂监听时驱动失败仅体现为日志里的 error 收尾。
- `_admit_system` 只与最近一条 `_system_record` 比较（L825-L834），重复内容仍可能被再次写盘。
- `_check_budget` 与 `_expire_time_budget` 都用 `CancelReason.USER` 取消（L855-L871），日志无法区分预算超时与用户取消。
- 未发现其他显式风险。
