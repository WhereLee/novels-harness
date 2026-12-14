# src/bookfriend/harness/session/jsonl.py
- sha256: 4fdc187ef4924565de7779e23bc78e120cb61cfcd50188164cf4f670a7c86458
- category: code
- loc: 452
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现 `SessionPersistence` 的 JSONL 后端：每个会话一个追加写文件，首行为 header 记录，后续每行一个事件。
- 提供进程内写租约（`InProcessLeaseManager`）以保证同一会话单写者。
- 负责创建（临时文件 + `os.replace` 原子落盘）、冷读（内存补 turn 终止事件）、撕裂尾部修复与目录列举。

## 关键实现
- `_validate_session_id`（L35-L40）：会话 id 必须匹配 `^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`，兼作路径注入防护。
- `_HeldLease` / `InProcessLeaseManager`（L43-L83）：`acquire` 持锁检查 `_held` 集合，重复则抛 `SessionAlreadyOwnedError`；`release` 幂等。注释明确（L60-L66）跨进程租约是后续外部 seam，不得用陈旧锁文件模拟。
- `_JsonlSink`（L86-L113）：`append` 逐事件 `json.dumps`（紧凑分隔符）后一次写入并 flush；`flush` 以 `rb+` 打开并 `os.fsync`；`close` 为空实现。
- `JsonlSessionHandle`（L116-L187）：封装 `Session` + access + lease；`persisted_event_count` 访问前 `_assert_open`；`read`（L158-L166）校验 offset/length 非负并从 `persisted_events` 切片；`append` 在只读句柄上抛 `SessionReadOnlyError`；`close` 先关 session 再 finally 释放租约。
- `JsonlSessionPersistence.__init__`（L193-L201）：建根目录，未传 leases 时自建 `InProcessLeaseManager`。
- `create`（L206-L240）：已存在抛 `SessionAlreadyExistsError`；inherited_event_count 缺省取 seed 长度且必须落在 [0, len(seed)]；先取租约，再写 `.tmp`（header + seed），`os.replace` 后构造 `Session`，句柄为 write 模式；任何异常释放租约并删除 tmp 与目标文件。
- `open`（L242-L295）：校验 id 与 access 取值；write 模式先取租约；`_read_file` 返回 torn 标记，写模式下调用 `_trim_torn_tail` 重写文件；读模式用 `open_turn_closers(events)` 在内存补终止事件（注释 L261-L263 说明不回写），并以 `read_only=True`、`persisted_event_count=len(events)` 构造会话；写模式则把 closers 逐条 `session.append` 后 flush，从而物理写入。异常时释放租约并抛出。
- `stat`（L297-L308）：文件不存在返回 None；`updated_at` 取最后事件 time，否则 header.created_at。
- `list`（L310-L323）：按文件名排序遍历 `*.jsonl`，`CorruptSessionError` 时若文件仍在则重抛，否则视为并发删除跳过。
- `_write_header`（L325-L340）：写入 `{"type": "session/header", "header": ..., "inheritedEventCount": ...}` 并 fsync。
- `_read_file`（L342-L407）：读取全部行；空文件或首行非 header 抛 `CorruptSessionError`；header 解析失败、版本不符（`UnsupportedSessionVersionError`）、id 与文件名不符、inherited 为负都判损坏；事件逐行 `parse_event_record`，**仅最后一行的 JSON 解析失败**视为撕裂并置 `torn=True`，中间行损坏或事件结构非法一律 `CorruptSessionError`（注释 L396-L398 说明必须 fail closed）；seq 必须严格等于已读条数（连续无缺口）。
- `_trim_torn_tail`（L409-L444）：把 header 与已解析事件重写到 `.tmp`，fsync 后 `os.replace` 覆盖，finally 清理残留 tmp。

## 依赖与契约
- imports：`json`、`os`、`re`、`threading`、`pathlib.Path`、`typing.Sequence`，以及 `.events.parse_event_record`、`.persistence`（`SessionAccess`、`SessionHandle`、`SessionLease`、`SessionPersistence`）、`.repair.open_turn_closers`、`.session.Session`、`.types` 各类型与错误。
- 文件格式契约：第 1 行 `{"type":"session/header","header":{...},"inheritedEventCount":N}`，其下每行一个 `SessionEvent.to_record()`，seq 从 0 连续递增。
- 与 `Session` 的契约：`append_committed`、`append`、`flush`、`close`、`persisted_events`、`persisted_event_count`、`inherited_event_count`、`read_only`、`sink`。
- 与 `open_turn_closers` 的契约：返回带 type/data/surface_op/source_event_seqs/time 的闭合事件。

## 风险与边界
- 租约仅进程内有效；多进程同时写同一 jsonl 无互斥，注释已声明（L60-L66），当前实现依赖部署形态。
- `create` 的异常清理会 `path.unlink(missing_ok=True)`（L239），若 `os.replace` 已成功而后继构造失败，会删除已落盘会话。
- `_read_file` 用 `errors="replace"` 读文本（L348），非 UTF-8 字节会变成替换字符而非报错，可能把编码损坏伪装成合法内容。
- 撕裂判定只看最后一行 JSON 解析失败；最后一行的结构非法（能解析但字段错）会直接判损坏，不会修复。
- 读模式补 closers 只在内存生效，`persisted_event_count` 保证调用方能看到"未落盘"的边界；写模式会把 closers 写入磁盘，同一会话被反复以写模式打开会累计补写历史 closers（是否重复取决于 `open_turn_closers` 对已闭合 turn 的判断）。
- `list` 的 `path.stem` 若含非法字符会在 `stat` 内抛 `SessionValidationError`（非 CorruptSessionError），不会被跳过。
