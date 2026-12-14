# src/bookfriend/harness/__init__.py
- sha256: 906313068d489adcb2c3caa35c46c9eada59236c9810782f8d8f7f60fd876be0
- category: code
- loc: 72
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 harness V1 会话内核包的门面，聚合投影注册表、会话事件工具、持久化与错误类型。
- 为上层提供单一入口，使调用方不必了解 `projection/` 与 `session/` 的内部拆分。
- 用 `__all__` 固定对外承诺的 33 个符号。

## 关键实现
- 投影（L3）：从 `.projection.registry` 导出 `ProjectionRegistry` 与 `default_registry`。
- 事件工具（L4-L9）：`derive_event_message`、`json_value`、`message_text`、`text_message`。
- 持久化（L10-L11）：`InProcessLeaseManager`、`JsonlSessionPersistence` 与 `SessionHandle`、`SessionLease`、`SessionPersistence`。
- 修复（L12-L17）：`TOOL_NOT_STARTED`、`TOOL_OUTCOME_UNKNOWN` 与 `interrupted_turn_closers`、`open_turn_closers`。
- 会话核心（L18）：`Session`、`now_ms`。
- 类型与错误（L19-L36）：`SESSION_FORMAT_VERSION`、`EventInput`、`Session*` 数据类与 `SessionError`、`CorruptSessionError`、`SessionAlreadyExistsError`、`SessionAlreadyOwnedError`、`SessionClosedError`、`SessionNotFoundError`、`SessionReadOnlyError`、`SessionValidationError`、`UnknownSessionEventTypeError`、`UnsupportedSessionVersionError`、`SurfaceOp`。
- `__all__`（L38-L72）：三类错误与常量、类、函数分组列出。

## 依赖与契约
- 只做本包内相对导入，导入本模块即加载 projection.registry 与 session 的事件/持久化/修复模块。
- 与 `session/__init__.py` 相比不导出 `SessionAccess`、`SessionSurface`、`SessionSink`、`KNOWN_SESSION_EVENT_TYPES`、`SURFACE_EVENT_TYPES` 与事件校验函数，需要这些符号的调用方须走子包。
- 使用方示例：`tests/test_app_v1_10b_citations.py` L7 以 `from bookfriend.harness import Session, SessionHeader` 使用本门面。
- 会话格式版本 `SESSION_FORMAT_VERSION` 经此入口对外暴露，供持久化兼容判断。

## 风险与边界
- 顶层导入 `.projection.registry`，而该模块的 `default_registry` 采用延迟导入，避免循环；本文件本身不触发投影定义加载。
- 门面导出的错误类型较多，但 `SubagentError`、`JobError` 等各自在自己的子包，容易误以为此处统一。
- 本文件不含运行逻辑，未发现显式风险。
