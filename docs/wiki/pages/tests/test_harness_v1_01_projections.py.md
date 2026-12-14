# tests/test_harness_v1_01_projections.py
- sha256: efb283ebf7f1d4539a8b2b527d222cd8b7d2e928fd90ce321cee218d077486ff
- category: test
- loc: 155
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖默认投影注册表中 activeTurn/latestTurn/sessionList 的状态迁移（running→completed/interrupted）。
- 验证 assistant/stream 增量拼接进活动与最近回合、step 切换重置文本。
- 验证 pendingAsk 的设置与清除（ask/resolved 与用户消息两种清除路径）。
- 验证快照确定性、五投影齐备与重复键注册被拒绝。

## 关键实现
- `make_session`（L12-L19）/`assistant`（L22-L34）：构造带 title 元数据的会话与含 reasoning/text 的 assistant 消息。
- `test_active_latest_and_session_list`（L37-L67）：assistant/attempt 后 activeTurn.text 为 "半"、status=running，sessionList user_message_count=1、active_turn=0；回合结束后 activeTurn 为 None，latestTurn 为 completed 且 reasoning="想一想"、ended_at>=started_at，assistant_message_count=1。
- `test_stream_progress_feeds_active_and_latest_turn`（L70-L94）：assistant/stream 的 reasoning 与两次 text 增量拼接为 "半句"；新 step/start 后文本与 reasoning 清空。
- `test_pending_ask_sets_and_clears`（L97-L115）：ask/request 写入 question/options；ask/resolved 后为 None；再次 ask 后 user/message 也清除。
- `test_interrupted_latest_keeps_partial`（L118-L128）：interrupted 回合的 latestTurn 保留 "写到一半"，sessionList.status 为 interrupted。
- `test_projection_snapshot_is_deterministic`（L131-L143）：同会话两次 snapshot 相等；五投影键齐全。
- `test_registry_rejects_duplicate_keys`（L146-L155）：重复注册同一投影抛 ValueError 且消息含 "already registered"。

## 依赖与契约
- 依赖 bookfriend.harness 顶层（ProjectionRegistry、Session、SessionHeader、default_registry、text_message）。
- 事件契约：turn/start、user/message、step/start、assistant/attempt、assistant/stream（kind/delta）、assistant/message、turn/end（reason.kind）、ask/request、ask/resolved。
- 投影字段名契约：activeTurn.text/status/reasoning、latestTurn（text/reasoning/status/started_at/ended_at）、sessionList（user_message_count/assistant_message_count/active_turn/status）。

## 风险与边界
- 断言直接绑定投影字段命名与取值语义，视图 schema 演进会集中破坏。
- assistant/attempt 的覆盖语义（attempt 文本覆盖已流式文本）未显式与 assistant/message 交互验证。
- 重复键用例仅在 else 分支手工抛 AssertionError，依赖异常消息文本。
