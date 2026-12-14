# src/bookfriend/harness/session/__init__.py
- sha256: 3850e344b2fb7202eedec8ff42991f65c2ae85db95208695e9f278a92fc3b6fe
- category: code
- loc: 73
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 `harness/session` 包的门面，聚合会话内核事件、持久化、修复、表面与类型模块的公开符号。
- 为上层（app、api）提供稳定的导入面，避免直接依赖内部子模块路径。
- 通过 `__all__` 显式声明该包对外承诺的名字集合。

## 关键实现
- 事件层再导出（L3-L15）：`derive_event_message`、`is_append_surface_event`、`is_replacement_surface_event`、`is_surface_event`、`json_value`、`message_text`、`parse_event_record`、`stream_text`、`text_message`、`validate_event`、`validate_event_data`。
- 持久化层（L16-L17）：`InProcessLeaseManager`、`JsonlSessionPersistence` 与 `SessionAccess`、`SessionHandle`、`SessionLease`、`SessionPersistence` 两个来源的协议/实现一并导出。
- 修复层（L18-L24）：`TOOL_NOT_STARTED`、`TOOL_OUTCOME_UNKNOWN` 两个常量与 `ToolCallRecovery`、`interrupted_turn_closers`、`open_turn_closers`。
- 会话与表面（L25-L26）：`Session`、`SessionSink`、`now_ms`、`SessionSurface`。
- 类型层（L27-L36）：`KNOWN_SESSION_EVENT_TYPES`、`SESSION_FORMAT_VERSION`、`SURFACE_EVENT_TYPES`、`EventInput`、`SessionEvent`、`SessionHeader`、`SessionStat`、`SurfaceOp`。
- `__all__`（L38-L73）：逐名列出上述 34 个符号，顺序为常量、类、函数三段。

## 依赖与契约
- 全部为本包内相对导入，无第三方依赖，导入本模块即触发 events/jsonl/persistence/repair/session/surface/types 的加载。
- 与 `harness/__init__.py` 的差异：后者只再导出 `Session`、`now_ms` 与类型层错误类，不含 `SessionAccess`、`SessionSurface`、`KNOWN_SESSION_EVENT_TYPES`、`SURFACE_EVENT_TYPES`、事件校验函数。
- 使用方示例：`app/citations.py` L16、`app/legacy.py` L26、`app/probe.py` L22、`app/runtime.py` L56 均从本包导入 `Session`/`SessionHeader`。

## 风险与边界
- 门面会连带加载 JSONL 持久化与事件校验等较重模块，仅在需要类型的场景也产生导入副作用（未发现显式副作用代码）。
- `__all__` 与导入列表需人工保持同步，新增符号漏登记时 `from ... import *` 行为与文档不一致。
- 本文件不含逻辑，未发现显式风险。
