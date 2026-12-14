# scripts/v1_10b_export_legacy.py

- sha256: bf1f0c6cb44db3e49e36d67e14a1a5c798f330deb6b0a419e338e1172f2ae85a
- category: code
- loc: 54
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

回滚工具（D-58）：把一个 harness 会话导出回 legacy JSONL 形态，默认写入 `data/backups/rollback-export-<UTC 时间戳>/<bookId>/sessions`（L37-L44）。运行 `python scripts/v1_10b_export_legacy.py <session_id> [--out DIR] [--data-root DIR]`；成功 0，会话或所属书不明确时返回 2（L30、L36）。

## 关键实现

- 参数（L20-L24）：位置参数 `session_id`；`--out` 默认空串（走默认备份目录）；`--data-root` 默认仓库 `data`。
- 定位会话（L26-L31）：以 `<data_root>/harness/sessions` 建 `JsonlSessionPersistence`；`persistence.path(session_id).is_file()` 为假则打印 `unknown session` 并返回 2；否则 `persistence.stat(session_id)` 取 header。
- 定位书（L32-L36）：从 `stat.header.metadata.get("bookId")` 取书 id，非空则 `Library(data_root/"library").get(book_id)`；取不到打印 `unknown book for session` 并返回 2。
- 输出目录（L37-L44）：`--out` 为空时用 `data_root/backups/rollback-export-%Y%m%d-%H%M%S`（UTC），最终目标为 `out_root/<record.id>/sessions`。
- 导出（L45-L50）：调 `export_session(persistence, session_id, record, out_dir)`，打印 `exported session=... turns=... meta=... log=...` 后返回 0；不写 docs 证据、不采集 provenance。

## 依赖与契约

依赖 `bookfriend.app.legacy.export_session`（src/bookfriend/app/legacy.py L1049，返回 sessionId/turns/metaPath/logPath）、`bookfriend.harness.session.jsonl.JsonlSessionPersistence`、`bookfriend.library.Library`，通过 `sys.path.insert(0, ROOT/"src")` 解析（L11-L16）。读真实 `data/harness/sessions` 与 `data/library`，写 `data/backups`（或 `--out` 指定目录）。

## 风险与边界

- `JsonlSessionPersistence.stat` 声明返回 `SessionStat | None`，脚本在 `is_file()` 之后直接访问 `stat.header`（L31-L32）；会话文件存在但不可解析时会是 AttributeError，而非清晰的退出码 2。
- 不检查目标目录是否已存在，也不检查是否会覆盖既有 legacy 文件；`--out` 指向真实书目录时导出行写进该目录的 `sessions/`。
- 默认目录按秒级时间戳命名，同一秒内两次运行会落到同一目录。
- 无 dry-run 与确认提示，属对 `data/` 的写操作；`bookId` 依赖会话 header 元数据，缺失时无法定位书。
