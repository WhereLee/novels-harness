# tests/test_harness_v1_11a_recovery.py
- sha256: c4da29229eb25c96aa2933338f391f8ed645328ed943f6b3ccae37acc7d5e4df
- category: test
- loc: 346
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 ProductionHarness 的 end_replace（正文替换）对读模型重注册与 mux 推流的影响。
- 覆盖并发场景：替换期间发生的运行时接管、删除会话不误伤其他会话。
- 覆盖 clear_pending_asks 的通知与向已 accept 的 mux 客户端推送补丁；未 accept 的客户端不得收条目。

## 关键实现
- `StubLibrary`（L14-L22）：仅实现 list/get 的最小书库替身。
- `make_harness`（L25-L32）：构造 BookRecord（含 corpus_fingerprint）并 bind 到 tmp 库目录，创建 ProductionHarness 后 bootstrap。
- `seed_pending_ask`（L35-L47）：向会话追加 ask/request（问题 + 选项），flush 后调用 `_register_read` 注册读模型。
- `test_end_replace_re_registers_read_models_for_mux`（L49-L84）：end_replace 后会话仍在 service 中、快照 seq>=2，book_sessions/journal_entries 可读；WebSocket 打开 /api/remote.mux 得到 open 帧且 snapshot.seq>=2。
- `test_end_replace_does_not_clobber_concurrent_runtime`（L87-L141）：monkeypatch `_register_read` 在首次调用处暂停，另一线程持 harness._lock 打开写会话并注册；释放后断言 service.session 仍是接管会话，快照 seq 与接管会话一致。
- `test_delete_during_end_replace_keeps_other_sessions_registered`（L144-L198）：替换中途删除另一会话，两侧线程均无异常，kept 仍在、doomed 已移除。
- `test_end_replace_keeps_accepted_mux_stream_alive`（L201-L251）：已 accept 的流在 end_replace 后不应收到 end(session-ended)，快照 seq 与 open 帧一致。
- `test_idle_clear_pending_asks_notifies_subscribers`（L254-L267）：clear_pending_asks 返回 1，订阅者收到一次会话 id，快照 pendingAsk.value 为 None。
- `test_idle_clear_pending_asks_pushes_to_accepted_mux_clients`（L270-L346）：tab_a/tab_b accept 后各收到 type=item 且 seq 相同、patches 一致并含 pendingAsk=None；tab_c 只 open 不 accept，不得收到任何帧。

## 依赖与契约
- 被测模块：bookfriend.app.runtime.ProductionHarness（create_session/end_replace/delete_session/clear_pending_asks/book_sessions/journal_entries/_register_read/_lock/persistence/service）、bookfriend.harness.api.fastapi.create_app、bookfriend.library.BookRecord。
- mux 协议：客户端发送 {type:open,streamId,sessionId,afterSeq}，服务端回 open（含 generation/snapshot/seq）；随后 {type:accept,generation,seq} 才开始收 item 补丁。
- 使用 fastapi.testclient 的 websocket_connect，不监听真实端口。

## 风险与边界
- 多线程 + Event 门控 + 固定 sleep(0.2) 的时序组合，在慢机器上存在抖动风险；reader 线程 0.5-0.6s join 靠"未收到帧"判定。
- 直接依赖私有成员 `_register_read`、`_lock`、`service.session`，内部重构会破坏用例。
- 只覆盖 ask/request 一种投影清理，未覆盖运行中 turn 的替换一致性与磁盘重写失败路径。
