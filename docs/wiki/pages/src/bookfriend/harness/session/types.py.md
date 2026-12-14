# src/bookfriend/harness/session/types.py
- sha256: defbeca9ce01cf54a03039b4c5d872430e7b9b8cf889d439b9299771043f9d54
- category: code
- loc: 453
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 harness V1 会话内核的持久化词汇：会话头、事件信封、surface 操作、错误类型与常量集合。
- 提供 JSON 形状的不可变容器（`FrozenDict`/`FrozenList`）与递归冻结函数 `freeze_json`，保证写入事件后不可篡改。
- 定义已知事件类型白名单、surface 事件集合、turn 结束原因、子代理停止原因与 surface 操作种类。
- 负责事件与 header 的 dict 记录（camelCase 键）双向转换及构造期校验。

## 关键实现
- `FrozenDict` / `FrozenList`（L17-L50）：覆盖全部变更方法为抛 `TypeError("session event data is immutable")`，但保留 dict/list 类型以便 JSON 序列化。
- `freeze_json`（L53-L79）：已冻结值直接返回；拒绝非有限浮点、负零、非字符串键以及非 JSON 类型（L79）；dict→`FrozenDict`，list/tuple→`FrozenList`。
- 常量（L84-L147）：`KNOWN_SESSION_EVENT_TYPES` 覆盖 turn/step 生命周期、四类消息、`assistant/attempt`/`assistant/stream`、tool 调用与结果、`request/header`/`request/context`、`session/end-seed`、inbox 拼接、llm 重试、审批、ask 澄清、compaction、subagent、job、`citation/attached`；`SURFACE_EVENT_TYPES`（L129-L137）为 system/developer/user/assistant 消息与 `tool/result`；`TURN_END_KINDS`（L139-L141）含 forked/interrupted；`SUBAGENT_STOP_REASONS` 含 refusal；`SURFACE_OPS` 为 append/replace。
- 错误层级（L150-L187）：`SessionError` 为根；`SessionValidationError(SessionError, ValueError)`；`UnknownSessionEventTypeError` 继承它；`CorruptSessionError` 及其子类 `UnsupportedSessionVersionError`；`SessionNotFoundError(FileNotFoundError)`、`SessionAlreadyExistsError(FileExistsError)`、`SessionAlreadyOwnedError`、`SessionReadOnlyError`、`SessionClosedError`。
- `SurfaceOp.__post_init__`（L203-L213）：op 必须属于 {append, replace}；append 不得带范围；replace 必须同时给 start/end 且非负；`to_record`（L215-L222）在 append 时输出字符串 `"append"`，replace 输出 `{op, startSeq, endSeq}`；`from_record`（L224-L242）做反向解析，缺键抛 `SessionValidationError`。
- `SessionHeader.__post_init__`（L260-L275）：id 非空、created_at 非负、version 必须等于 `SESSION_FORMAT_VERSION`（否则 `UnsupportedSessionVersionError`）、origin 限 None/"subagent"/"side"、delegation_depth 非负、metadata 用 `object.__setattr__` 冻结。`to_record`（L277-L293）省略值为 None 的可选键；`from_record`（L295-L315）用默认值补齐缺失字段。
- `SessionEvent.__post_init__`（L330-L357）：seq/time 非负、type 非空、ignorable 必须 bool、source_event_seqs 非负且唯一；SURFACE_EVENT_TYPES 必须带 surface_op，非 surface 事件不得带 surface_op 或 source_event_seqs；data 必须 dict 并冻结。`to_record`/`from_record`（L359-L395）按需输出 surfaceOp/sourceEventSeqs/ignorable（camelCase）。
- `EventInput`（L398-L407）：调用方在 seq/time 分配前提交的事件，字段与 SessionEvent 对齐但无 seq。`SessionStat`（L410-L425）汇总 id/header/event_count/updatedAt。

## 依赖与契约
- imports：`math`、`dataclasses`（dataclass/field）、`typing.Any`，无包内依赖，属于会话内核的叶子模块。
- 序列化契约：落盘键为 camelCase（`createdAt`、`isSeeded`、`delegationDepth`、`agentPreset`、`parentSession`、`surfaceOp`、`startSeq`/`endSeq`、`sourceEventSeqs`、`eventCount`、`updatedAt`）。
- 白名单契约：持久化读取器只接受 `KNOWN_SESSION_EVENT_TYPES`，未知类型必须标 `ignorable` 才被容忍（见 L81-L83 注释）。
- `__all__`（L428-L453）声明全部公开符号，其他模块据此导入。

## 风险与边界
- `freeze_json` 只冻结 dict/list 结构，冻结后的对象仍是 dict 子类，`json.dumps` 可序列化但 `copy.deepcopy` 等会再次构造 `FrozenDict`，语义依赖构造顺序。
- `SessionHeader.agent_preset` 默认空串，`from_record` 用 `str()` 强转，损坏记录（如数字）会被静默转字符串而非报错。
- `SurfaceOp.from_record` 对 `startSeq > endSeq` 等顺序问题不做校验，交由上层。
- `SessionEvent` 不校验 type 是否在 `KNOWN_SESSION_EVENT_TYPES` 中，白名单检查属于持久化读取层的职责。
- `TURN_END_KINDS` 与 `SUBAGENT_STOP_REASONS` 仅在类型层暴露，本文件无使用点，属于声明式常量。
- 未发现显式死代码。
