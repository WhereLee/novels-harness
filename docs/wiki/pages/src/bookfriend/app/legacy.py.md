# src/bookfriend/app/legacy.py
- sha256: d0cc6eecb9a07da3ae832939eb00895a7f51ea5fa035824a974e0f848d44ebeb
- category: code
- loc: 1375
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 只读读取旧版 `<session>.json` 与 `.jsonl` 会话记录，不改写旧日志（L41-L108）。
- 把旧 turn 记录映射为受校验的事件流，并一次性创建新会话日志（L249-L702）。
- 提供旧读面与新事件流的对照指标，供 parity 脚本核对（L709-L1040）。
- 把 harness 会话回写成旧版 JSONL/JSON 形状，用于回滚（L1049-L1363）。

## 关键实现
- `read_legacy_sessions`（L86-L108）：按 `.json`/`.jsonl` 的 stem 合并会话，meta 缺 `book_id` 时用 record.id 兜底。
- `_time_ms`（L111-L121）兼容 ISO 与秒/毫秒数字；`header_for`（L128-L152）写入 `legacy` 元数据（source、sessionId、corpusFingerprint、answeredCount）。
- `import_events`（L249-L669）：按 `turn_start`/`turn`/`compaction`/`turn_snapshot` 分派；内部 `emit` 对每个事件调用 `validate_event` 后再累加 seq。
- 历史锚点（L287-L298）：取最后一个非失效的 `history` 记录；锚点前后内容按可见性折叠（L299-L354、L433-L434）。
- `_legacy_citations`（L207-L234）：cancelled/error 或语料失效轮隐藏引用；有存储引用原样返回，否则从 `tool_trace` 还原 span 并 `rank_spans_for_answer(limit=12)`。
- `_status_reason`（L237-L246）：把旧 status 映射为 `turn/end.reason`，failed/ask/refused 记为 completed 并附 `legacyStatus`。
- 尾部收口（L599-L649）：仅有 `turn_start` 的快照写成 `legacy/pending-turn`；meta 的 `pending_ask` 转 `ask/request`，meta 为空时补 `ask/resolved`。
- `import_session`（L682-L702）：目标路径已存在直接返回 False；否则可选备份、生成事件、`persistence.create(seed_events=...)` 并 flush。
- `parity_session`（L953-L1040）：比较 transcript、逐轮引用、turn/answered/interrupted 计数、状态、标题与 pending ask，输出 diffs 列表。
- `export_session`（L1049-L1363）：反向派生 turn 记录与 meta（answered_count、pending_ask、active_*），并补写 pending 的 turn_start 与快照行。

## 依赖与契约
- 依赖 `bookfriend.evidence`（spans/rank/citations）、`app.citations.quoted_texts`、`harness.session`（`SURFACE_EVENT_TYPES`、`SurfaceOp`、`SessionEvent`）与 `harness.session.events.validate_event`。
- 产出事件类型：`turn/start`、`user/message`、`assistant/message`、`system/message`、`developer/message`、`ask/request|resolved`、`citation/attached`、`legacy/*`、`turn/end`、`compaction/start|end`。
- 被 `app/runtime.py` 的 bootstrap、`_ensure_imported`、`journal_entries`、`delete_session` 调用；`parity_session` 供 `scripts/v1_10b_parity.py` 使用。

## 风险与边界
- `import_session` 自身不加锁，并发安全依赖调用方在 import 锁与 harness 锁内串行（见 `app/runtime.py` L489-L502）。
- `_read_records` 对坏行静默跳过（L79-L80），损坏 JSONL 导入时会静默丢记录且无计数。
- `_legacy_citations` 原样返回存储引用（L219-L223），可能缺 `end` 字段，下游需自行容忍。
- `export_session` 的 `answered_count` 直接继承 `answeredCount` 基线（L1314-L1337），旧基线失真会被复制进导出 meta。
- `header_for` 把 `cwd` 固定为 record.root（L150），不保留旧会话原始工作目录。
