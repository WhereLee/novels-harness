# tests/test_app_v1_10b_legacy.py
- sha256: 4e1c95255ca760aaa3e2a1f274c23e27e2255dd7b3687aa9098390ec01aeb634
- category: test
- loc: 1421
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 `bookfriend.app.legacy` 的导入、导出与 parity 三向契约（L7-L13）。
- 用临时目录里的旧 `.json`/`.jsonl` 夹具驱动 `import_session`，再读回 harness 事件流（L38-L105、L201-L246）。
- 验证隐藏轮（cancelled/error/failed）保留原文、引用与状态，不进入可见 transcript（L108-L149、L570-L604）。
- 覆盖 history 锚点、pending ask、快照轮、压缩记录等边界在导入/导出往返中的语义（L378-L443、L897-L989）。

## 关键实现
- `make_filtered_legacy`（L38-L105）：写入 5 条旧 turn（含 cancelled/error/failed），把 `record.corpus_fingerprint` 设为 `fp-new` 以便触发旧轮隐藏。
- `test_hidden_turns_keep_text_and_parity`（L108-L149）：断言 `legacy/turn` 携带 4 条隐藏问题、`turn/start` 仍为 5 条，导出后 `t2` 的 answer/status 全保留。
- `test_parity_detects_missing_message`（L152-L172）：删掉含“新答”的 `assistant/message` 后，`parity["diffs"]` 必须含 `messages differ`。
- `test_import_maps_compaction_events`（L175-L198）：压缩记录映射为 `compaction/start`、`compaction/end`、`legacy/compaction`，且不产生 `compaction/summary`。
- `test_import_is_idempotent_and_parity_passes`（L249-L269）：首次导入返回 True、二次 False；事件首为 `turn/start`、末为 `legacy/import`。
- `test_export_roundtrip_reads_back_as_legacy`（L272-L297）：导出后 `read_legacy_sessions` 读回同名会话，且 `pending_ask` 保留。
- `test_snapshot_only_turn_stays_out_of_transcript`（L378-L442）：仅 `turn_snapshot` 的轮写成 `legacy/pending-turn`，transcript 只 1 轮，导出 `active_turn_id` 为 `t2`。
- `test_history_replaces_transcript_and_roundtrips`（L445-L493）：锚点 history 4 条消息，可见 user 文本只保留“历史问”。
- `_new_messages`（L709-L712）直接调用私有 `_new_transcript` 断言折叠后的消息序列。
- `test_export_stamps_post_import_turns_with_current_fingerprint`（L1313-L1385）：手工追加 `legacy/turn-meta` 后 `_legacy_messages` 只输出新轮。

## 依赖与契约
- 依赖 `LegacySession`、`export_session`、`import_session`、`parity_session`、`read_legacy_sessions` 与私有 `_new_transcript`、`_legacy_messages`。
- 使用 `JsonlSessionPersistence`（`tmp_path/harness/sessions`）与 `BookRecord.bind` 生成 `sessions_dir`。
- 事件类型契约：`turn/start`、`turn/end`、`ask/request|resolved`、`citation/attached`、`system/message`、`developer/message`、`legacy/*`。
- 投影侧使用 `SessionListProjection`、`TranscriptProjection`（L1146-L1174）。

## 风险与边界
- 多处直接断言私有函数与私有字段（L709-L712、L1316），重构内部命名即会失败。
- `test_parity_detects_missing_message` 以 3 个参数调用 `parity_session`（L170），依赖 header 形参有默认值。
- `make_filtered_legacy` 与 `make_legacy` 定义在首个用例之后（L38、L201），顺序依赖仅为可读性问题。
- 夹具时间戳固定为 `2026-12-11`，但断言均不含时间，未见对时钟的隐式依赖。
