# tests/test_api_mux.py
- sha256: 530072752510aed9a7b7fdf1ee94b6770914f4379422ba56fb956f2a1cfcedb0
- category: test
- loc: 261
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 MuxConnection 的多路复用协议：open/accept/cancel 帧、鉴权拒绝、重复流与未知会话。
- 验证 emit 按已提交 seq 连续产出 item 帧，静默事件只推进 seq 不产生 patches。
- 验证 read_page 修复读、STALE_CURSOR 错误，以及读模型收缩/删除时的 resync 结束语义。
- 覆盖 keys 过滤快照与补丁、unregister 订阅通知与连接关闭的结束帧。

## 关键实现
- `_open`（L9-L12）/`_accept`（L15-L25）：构造 open 帧并回读首帧；accept 帧携带 connection.generation 与 open 帧的 seq。
- `test_denied_open_has_no_side_effect`（L28-L36）：authorizer 恒 False 时返回 error/ACCESS_DENIED，connection.streams 保持空。
- `test_open_emit_and_cancel`（L39-L69）：open 帧带 generation 与 snapshot.sessionId；未 accept 前 emit 为空；accept 后追加 assistant/message，emit 产出含 transcript 补丁的 item；cancel 返回 end/cancelled。
- `test_emit_is_contiguous_per_committed_seq`（L72-L91）：两条 user/message 之后 emit 的 seq 序列为 [3, 4]，二次 emit 为空。
- `test_emit_advances_seq_for_silent_events`（L94-L116）：request/header 无补丁，帧 seq=1 且 patches 为空列表。
- `test_read_page_and_stale_cursor`（L119-L131）：read_page(0) 返回 repair=True、seq=2；游标超前返回 STALE_CURSOR。
- `test_unknown_session_and_duplicate_stream`（L134-L144）：未知会话 NOT_FOUND，同 streamId 重复 open 为 PROTOCOL_ERROR。
- `test_accept_requires_baseline_seq_and_rejects_reaccept`（L147-L171）：基线 seq 偏小返回 STALE_CURSOR；重复 accept 返回 PROTOCOL_ERROR。
- `test_open_keys_filter_snapshot_and_patches`（L174-L202）：keys=["sessionList"] 时快照与补丁键均只含 sessionList。
- `test_unregister_notifies_subscribers_and_ends_streams`（L205-L220）：通过 service.subscribe 驱动 emit_all，unregister 后收到 end/session-ended。
- `test_close_ends_streams`（L223-L231）：close 产生 end/carrier-lost。
- `test_stale_cursor_ends_stream_for_resync`（L234-L261）：重新注册截短的会话后 emit 返回 end/resync 而非错误帧。

## 依赖与契约
- 依赖 `v1_06_helpers.live_session`（构造已提交 2 个事件的 s1 会话）与 bookfriend.harness.api 的 HarnessSessionService、MuxConnection。
- 依赖 bookfriend.harness.session 的 Session/SessionHeader 以及事件类型 turn/start 等默认投影。
- 协议契约：帧类型 open/accept/cancel/end/error/item；错误码 ACCESS_DENIED、NOT_FOUND、PROTOCOL_ERROR、STALE_CURSOR；end 原因 cancelled/session-ended/carrier-lost/resync。

## 风险与边界
- 断言依赖 live_session 事件数固定为 2（seq 从 3 开始），该 helper 变更会连带多个 seq 断言失效。
- 未覆盖并发 emit、多连接同会话、authorizer 在 accept 阶段的行为。
- 测试均同步调用，不验证真实网络/WebSocket 传输（那部分在 test_api_fastapi 中）。
