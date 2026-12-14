# src/bookfriend/harness/session/session.py
- sha256: 18f4ddc7c49659e1ca7c39f61c9e810fdc2147a75861df97ecf7050aafb24105
- category: code
- loc: 387
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现事件溯源的内存 `Session`：加载既有事件、校验连续性、维护 surface 投影，并提供 append/flush/close 生命周期。
- 提供批量原子追加（先全量校验、再经可选 sink 落盘、最后提交内存）与提交后监听器通知。
- 提供压缩辅助 `compact`：把 surface 上一段连续节点替换为单条消息，原始日志保留。

## 关键实现
- `SessionSink` Protocol（L23-L30）：`append(events)` / `flush()` / `close()`，是会话与持久化后端的唯一接口面。
- `now_ms()`（L33-L34）：毫秒时间戳，批量追加时同一批次共用一个 stamp。
- `__init__`（L46-L93）：校验 inherited_event_count 非负；逐条加载事件时要求 seq 等于当前长度（严格连续），`validate_event` 校验结构，`source_event_seqs` 必须引用已加载事件（L74-L79），随后 `SessionSurface.apply` 建立投影；inherited 不得大于事件数；`persisted_event_count` 缺省为全部，越界抛错。
- 属性区（L95-L146）：`id`、`lock`（RLock，供外部在稳定快照上做复合读）、`seq`（事件数）、`events`（元组副本）、`snapshot()`（锁内返回 seq+事件元组）、`persisted_event_count`/`persisted_events`（只读打开可能只在内存补 closers）、`surface_nodes`、`surface_generation`、`read_only`、`closed`。
- `_assert_open` / `_assert_writable`（L148-L155）：关闭抛 `SessionClosedError`，只读写入抛 `SessionReadOnlyError`。
- `event_at` / `read_events`（L157-L172）：越界返回 None；`read_events` 校验 offset/length 非负后切片。
- `derive_messages`（L177-L182）：锁内取事件映射并委托 `SessionSurface.derive_messages`，得到经过 replace 遮蔽后的模型可见历史。
- `append`（L187-L223）：source_event_seqs 转 int 元组；surface 事件在未给 surface_op 时默认 `append`；非 surface 事件带 surface_op 或 sources 直接抛错；构造单个 `EventInput` 转 `append_events` 并返回首个事件。
- `append_events`（L225-L267）：锁内断言可写；空列表返回空；为每个输入生成 seq（`len+index`）与 time（缺省共享 stamp）、`json_value(data)` 规范化数据并构造 `SessionEvent`；逐个 `validate_event` 并校验 sources 已知；再用 surface 副本 `probe` 预演全部 apply（失败则不落盘）；然后 `sink.append(candidates)`、`extend` 内存、对真实 surface apply、更新 persisted 计数；最后在锁外 `_notify`。
- `append_committed`（L269-L299）：用于已分配 seq 的事件（如 jsonl 写模式补写 closers），要求 seq 连续，其余流程与 `append_events` 相同；通知用列表副本。
- `add_listener` / `_notify`（L301-L327）：注册返回取消函数；通知时复制监听器列表，单个监听器异常被吞掉（注释说明观察者失败不得影响已提交的追加）。
- `compact`（L329-L364）：范围端点必须是当前 surface 节点且顺序正确（否则 `SessionValidationError`），source 取该段 surface seq 列表，最终以 `SurfaceOp("replace", start, end)` 追加指定 event_type（默认 `user/message`）。
- `flush` / `close`（L366-L381）：flush 在锁内断言打开后调用 sink；close 幂等，flush 后 close sink，异常时仍标记 `_closed`。

## 依赖与契约
- imports：`threading`、`time`、`typing`（Any/Callable/Iterable/Protocol/Sequence），以及 `.events`（`derive_event_message`、`json_value`、`validate_event`）、`.surface.SessionSurface`、`.types`（`SURFACE_EVENT_TYPES`、`EventInput`、`SessionEvent`、`SessionHeader`、`SurfaceOp` 及错误类）。
- 与持久化后端的契约：sink 收到的事件 seq 已连续分配；sink 抛异常则整批不提交内存（但 sink 自身可能已部分写出，需后端保证原子性）。
- 与 surface 的契约：`apply(event)` 维护节点与 generation，`derive_messages(event_map)` 返回模型可见消息；`nodes` 为当前可见 seq 元组。
- `__all__`（L387）：`Session`、`SessionSink`、`now_ms`。

## 风险与边界
- `append_events` 的 surface 预演用 `SessionSurface(list(self._surface.nodes))`（L256），只复制节点列表，若 `SessionSurface` 还含其他可变状态，预演可能不完整；真实 apply 失败时 sink 已写入，内存与磁盘会不一致。
- `read_events` 不检查 offset 越界，返回空列表；与 `event_at` 的 None 语义不同，调用方需区分。
- `derive_messages` 与 `compact` 内部调用 `self.append` 时使用可重入锁，若外部已持 `session.lock` 长时间操作，会阻塞其他线程的追加。
- `_notify` 吞掉所有监听器异常（L324-L327），监听器逻辑错误不会暴露。
- `close` 先 flush 再 close，任一失败都会把 `_closed` 置真，之后 flush 会抛 `SessionClosedError`，无法重试。
- `append` 中 `sources` 转 int 时若传入非数字会直接抛 ValueError，而非 `SessionValidationError`（L203）。
