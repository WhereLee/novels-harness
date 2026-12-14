# scripts/v1_10b_conformance.py

- sha256: ed0b49b770ff74e29293487dc8020e829f5f17179937eba3753f48afbb0547b7
- category: code
- loc: 385
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

C2/C3/C4/C5 字段级探针：按冻结的旧格式规格构造 legacy 会话样本，经 harness 导入后再校验可观测行为（隐藏类会话、历史锚点事件序列、压缩记录往返字段差、待答快照保真），把四例结果写入 `docs/harness-v1/V1-10b-conformance.json`。四例全 passed 才退出 0（L359-L381）。

## 关键实现

- `_record`/`_write`（L41-L69）：在临时根下构造 `BookRecord(id="book-1")` 并建 `sessions_dir`；写 `<id>.jsonl`（逐行 JSON）与 `<id>.json` meta（id/title/created_at/corpus_fingerprint，`meta_extra` 覆盖合并）。
- `_import`（L72-L84）：在 `root/harness/sessions` 建 `JsonlSessionPersistence`，用 `read_legacy_sessions` 取目标会话后 `import_session`，再以只读打开快照 `events` 与 `header`。
- `_case_hidden`（L87-L148）：样本含 cancelled+ask、error、旧指纹、正常四个 turn；期望 `legacy/turn` 事件恰好 3 条、可见 user 消息不含隐藏文本、无 `ask/request` 事件、`parity.messages == 2`。
- `_case_history`（L151-L227）：第三 turn 携带 system/developer/user/assistant 历史锚点；校验 turn<=2 的 legacy 事件恰 2 条且可见 user 仅"历史问"、system/developer 事件存在、旧侧消息序列等于新 transcript、UI transcript 类型子集仅 user/assistant。
- `_case_compaction`（L230-L289）：导出后逐键比对 compaction 记录（`missing`/`mismatched` 为空）、记录顺序仍为 `["turn","compaction","turn"]`、并以导出物重新做 `parity_session`。
- `_case_snapshot`（L292-L356）：待答样本（`turn_start` + `turn_snapshot`）不得被伪造成 user 消息，`legacy/pending-turn` 的 snapshot 与输入全等，导出类型序列为 `["turn_start","turn_snapshot"]`，meta 的 `active_turn_id`/`active_status` 与快照一致。
- `main`（L359-L381）：四个 case 分别在 `TemporaryDirectory` 下的 `c0..c3` 子目录运行，汇总 `status/passed/total/cases` 并写产物；退出码与 `status` 一致。

## 依赖与契约

依赖 `bookfriend.app.legacy` 的 `_legacy_messages`、`_new_transcript`、`_value_digest`、`export_session`、`import_session`、`parity_session`、`read_legacy_sessions`（L23-L31），`TranscriptProjection`、`JsonlSessionPersistence`、`BookRecord`，以及 `evidence_provenance.provenance`（L21）。`sys.path` 插入 `<root>/src`（L19）；无命令行参数、不读环境变量。除 `docs/harness-v1/V1-10b-conformance.json` 外只写临时目录。

## 风险与边界

- 直接调用下划线私有函数（L24-L31、L216-L217），旧格式侧重构会破坏探针而非给出可读结论。
- 夹具把旧格式字段名、时间戳与中文文案硬编码（L60-L69、L232-L249、L294-L302），格式演进后必须同步维护，否则失败原因指向实现而非规格变化。
- `_case_history` 的 `preAnchorOnlyLegacy` 依赖 `event.data["turn"]` 数值与可见文本精确匹配（L191-L196、L202-L207），属强耦合断言。
