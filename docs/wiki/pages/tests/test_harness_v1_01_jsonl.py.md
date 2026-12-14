# tests/test_harness_v1_01_jsonl.py
- sha256: 34d11b638dc9736579a7f9f65d6a70037e92c2d79fbacc941e9bfea867080a1d
- category: test
- loc: 240
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 JsonlSessionPersistence 的创建、追加、flush、重开与 stat/list。
- 验证空会话物化、撕裂尾部只读忽略/可写裁剪、中部损坏与版本不匹配 fail-closed。
- 验证写租约独占、只读句柄限制、关闭后访问错误与负长度参数校验。
- 验证 ignorable 未知事件可读回、surface replace 经 JSONL 往返后仍生效。

## 关键实现
- `make_header`（L22-L27）：固定 id/created_at/metadata 的 SessionHeader。
- `test_create_append_flush_reopen`（L30-L65）：写四类事件后重开，read() 事件类型顺序一致；derive_messages 末条文本为"回答"；read_only 为 True；stat.event_count=4，persistence.list() 返回 ["s1"]。
- `test_empty_session_is_materialized_and_reopenable`（L68-L74）：空会话重开 read() 为空。
- `test_torn_tail_is_ignored_readonly_and_trimmed_writable`（L77-L97）：追加半行 JSON 后只读打开不修改字节（前后 read_bytes 相等），写打开后文件仅剩 header 行，且不残留 .tmp 文件。
- `test_middle_corruption_fails_closed`（L100-L126）：header 之后出现非 JSON 行时抛 CorruptSessionError。
- `test_unknown_required_event_on_last_line_fails_closed`（L129-L153）：最后一行是未知必需事件类型时抛 CorruptSessionError。
- `test_version_mismatch_fails_closed`（L156-L173）：header.version=99 抛 UnsupportedSessionVersionError。
- `test_write_lease_is_exclusive_but_read_is_not`（L176-L191）：重复写打开抛 SessionAlreadyOwnedError；只读 append 抛 SessionReadOnlyError；关闭后 read 抛 SessionClosedError；负 length 抛 SessionValidationError。
- `test_ignorable_unknown_event_is_readable`（L194-L202）：ignorable=True 的 future/optional 事件可读回。
- `test_surface_replace_roundtrips_through_jsonl`（L205-L240）：compact 生成的 replace 事件重开后 derive_messages 只剩摘要，且事件流中存在 surface_op.op=="replace" 的记录。

## 依赖与契约
- 依赖 bookfriend.harness 顶层异常（SessionAlreadyOwnedError、SessionClosedError、SessionReadOnlyError、SessionValidationError、CorruptSessionError、UnsupportedSessionVersionError）与 session.jsonl.HEADER_TYPE。
- 文件契约：会话文件含 header 行（type=HEADER_TYPE、header、inheritedEventCount）与事件行；stat 暴露 event_count；path("s1") 可直接读写。
- 全部使用 tmp_path，无外部服务。

## 风险与边界
- 断言依赖 HEADER_TYPE 常量与 header 记录字段名（inheritedEventCount 等），格式演进会破坏中段构造。
- 只读/写租约语义以进程内句柄为准，未验证跨进程文件锁。
- 未覆盖 flush 失败或磁盘写入部分成功的路径。
