# scripts/v1_10b_parity.py

- sha256: 5bcc3371d391f45cd5fb9f0434d9beee7c2a4c8c4c80dfead55f5726247887eb
- category: code
- loc: 154
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

对比每个留存 legacy 会话与其 harness 导入结果：活跃会话（`data/library/*/sessions`）导入生产 store 后逐条做 parity；2026-12-10 清理归档的会话在临时 store 中校验以不复活历史数据（L2-L7 docstring）。汇总写 `docs/harness-v1/V1-10b-parity.json`，失败条数为 0 才返回 0（L150）。

## 关键实现

- `collect`（L34-L69）：对 record 的每个 legacy 会话调 `import_session(persistence, legacy, record, backup_root=...)`，以 `access="read"` 打开导入结果取 events 与 header（L45-L50），再 `parity_session(record, legacy, events, header)` 得 `pass`/`diffs`；补 `imported`、`logPath`、`recordCount`、`hasLog`（log 文件存在性，L55-L57），并按 `source["history"]` 的 role 计数 `historyRoles`（L58-L67）。
- `main` 数据面（L72-L93）：`Library(ROOT/"data"/"library")`；生产持久化 `data/harness/sessions`；`backup_root` 为 `data/backups/legacy-parity`；遍历 `library.list()` 先收活跃会话；每个 record 再 glob `data/backups/sessions-cleanup-*` 取字典序最后目录（L80-L84），`copy.copy(record)` 后 `bind(sessions_dir.parent)`（L86-L87），在 `TemporaryDirectory` 内新建 `JsonlSessionPersistence(Path(tmp)/"sessions")` 收归档会话（L88-L92）。
- 标注与去重（L94-L107）：分别打 `source="active"/"archived"`；按 sessionId 统计出现次数，重复行附加 `duplicateOf` 但不剔除；结果按 `(sessionId, source)` 排序。
- 汇总（L108-L138）：total/passed/failed、`uniqueSessions`、`duplicateRows`、`metadataOnly`（`hasLog` 为假的元数据会话，L109）、active/archived 分项、`historyRoles` 合计，连同 UTC `generatedAt` 与 provenance 落盘。
- 输出（L139-L153）：打印 total/passed/failed 与分项；逐条失败打印 `FAIL <sessionId>: <diffs 前 500 字>`；`failed==0` 返回 0。

## 依赖与契约

依赖 `bookfriend.app.legacy` 的 `read_legacy_sessions/import_session/parity_session`、`harness.session.jsonl.JsonlSessionPersistence`、`bookfriend.library.Library`，并通过 `sys.path.insert(0, ROOT/"src")` 解析（L19）；`evidence_provenance` 由脚本目录隐式导入（L21）。读写真实数据：`data/library`（读）、`data/harness/sessions`（写入导入结果）、`data/backups`（只读 glob）与 `data/backups/legacy-parity`。

## 风险与边界

- 对生产 harness store 有写操作（L74、L79），重复运行会重复导入并追加备份。
- 归档采集写在 record 循环内（L80-L92）：`library.list()` 多于一本时同一归档目录会被重复采集，重复行只标 `duplicateOf`，仍计入 total/passed。
- `archives[-1]` 依赖 `sessions-cleanup-*` 命名的字典序，多批次或改名会选错目录。
- 仅按 `failed==0` 决定退出码，失败详情只留在 JSON 与 stdout，无重试与部分通过语义。
