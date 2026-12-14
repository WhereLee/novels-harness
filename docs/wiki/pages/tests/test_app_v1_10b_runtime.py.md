# tests/test_app_v1_10b_runtime.py
- sha256: cc877245f9922ba718c3725820f3723e32052c55c5b8a603310f0d63c79871f4
- category: test
- loc: 1138
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 `ProductionHarness` 的会话 CRUD、日志（journal）、bootstrap 导入与墓碑删除（L93-L250）。
- 验证并发与生命周期闸门：删除中拒写、替换保护、`_deleting` 集合、关闭后才释放 guard（L512-L547、L727-L796）。
- 校验 HTTP 路由对不存在/损坏/占用/忙碌四类错误的映射（L404-L442、L837-L861）。
- 覆盖 journal 的指纹过滤、实时事件读取、迟到导入与并发导入串行化（L168-L178、L369-L401、L654-L687、L1024-L1084）。

## 关键实现
- `make_harness`（L31-L39）：用 `StubLibrary` 与 `data_root` 构造 harness，book 绑定到 `tmp_path/library/book-1`。
- `seed_turn`（L42-L90）：写入完整一轮（`turn/start`、`user/message`、带 stream 的 `assistant/message`、`citation/attached`、`turn/end`）。
- `test_create_list_journal_and_delete`（L93-L117）：断言 `message_count==2`、`answered_count==1`、journal 摘要含“第 2 章”。
- `test_delete_is_tombstoned_and_survives_bootstrap`（L209-L250）：删除保留原 `.jsonl`，写 tombstone，二次 bootstrap `imported==0`。
- `test_session_list_reflects_live_turn`（L180-L206）：注入 `_runtimes` 伪对象后列表状态为 `running`、`active_turn==1`，`turn/end` 后回落。
- `test_submit_forwards_client_message_id`（L304-L320）：`FakeRuntime.submit` 收到 `clientMessageId="c-1"`。
- `test_routes_map_unknown_and_busy_sessions`（L404-L442）：分别断言 409/404 与 `/api/harness/books/b/sessions` 的 409。
- `test_clear_pending_asks_appends_resolution`（L339-L366）：清空后 `pendingAsk` 为 None 且日志出现 `ask/resolved`。
- `test_clear_and_journal_import_serialize`（L1024-L1084）：monkeypatch `import_session` 变慢，断言只导入一次、`legacy/import` 与 ask 事件各 1 条。
- `test_journal_refuses_import_while_session_deleting`（L1086-L1138）：删除竞态后 `.deleted` 文件存在，读方错误只能是 `KeyError`。

## 依赖与契约
- 依赖 `bookfriend.app.routes.create_production_router`、`bookfriend.app.runtime.ProductionHarness`、`SessionBusy`。
- 依赖会话错误类型 `CorruptSessionError`、`SessionAlreadyOwnedError`、`SessionNotFoundError`、`SessionValidationError`。
- 使用 `harness.service`（snapshot/register/session）、`harness.persistence`、`harness._tombstone_path`、`_deleting`、`_replacing`、`_starting` 等内部成员。
- 路由前缀 `/api/harness/...`，JSON 请求体 `{"text": ...}`。

## 风险与边界
- 大量直接操作私有成员（`_runtimes`、`_books`、`_deleting`、`_replacing`），内部结构变更会成片失败。
- 多线程用例以 `started.wait(2)`、`join(5)` 等超时兜底（L539-L546、L786-L795），机器极慢时可能误报。
- `test_end_replace_keeps_guard_until_close`（L763-L796）依赖 `end_replace` 在 close 期间仍持锁，属时序敏感断言。
- 未覆盖 `ProductionHarness` 的真实 LLM 调用路径，`submit` 全部以伪 runtime 替换。
