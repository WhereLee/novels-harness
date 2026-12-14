# scripts/v1_10b_rollback.py

- sha256: 60cd6ba3447abca474f50d882ad7b3202e8ad693d94a7abb5e01cd932700c352
- category: code
- loc: 295
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

C8 回滚演练：把 `data/harness/sessions` 下每个存活会话导出为 legacy（旧服务器）JSONL+meta 格式，再用旧读取面重新读取，并与 harness 事件侧的视图比对，证明旧服务器能以相同消息、引用、计数、状态、标题与待答问题回放会话。结果写入 `docs/harness-v1/V1-10b-rollback.json`，全部通过且路由扫描干净才退出 0。

## 关键实现

- `_route_scan`（L56-L71）：在 `src/bookfriend/server.py` 源码中查找 `FORBIDDEN_ROUTES`（L45-L53，7 条旧 `/api/sessions/*`、`/api/books/{book_id}/sessions` 路由），并在 `src`、`scripts`、`web-next/src` 的 `.py/.ts/.tsx` 中搜索字符串 `BOOKFRIEND_`+`HARNESS`；两者皆空才 `pass=True`。needle 用字面量拼接（L60）以免脚本自身命中。
- `main` 数据装载（L188-L190）：`Library(<root>/data/library)` + `JsonlSessionPersistence(<root>/data/harness/sessions)`；遍历 `persistence.list()`，若 `<id>.deleted` 文件存在则跳过（L194-L195）；缺失书或缺失导出分别记为 `missing-book`/`missing-export` 且 `pass=False`。
- 导出与回读（L207-L233）：以只读打开取 `events` 与 `header`；调用 `export_session` 写入临时目录，对 `copy.copy(record)` 重新 `bind(tmp)` 后 `read_legacy_sessions` 读回，确保读的是回滚导出而不是原始数据；随后读 meta JSON。
- 分支判定（L234-L249）：事件中出现 `legacy/import` 的会话走库内 `parity_session` 比对；harness 原生会话走 `_native_result`（L76-L184）自行推导回合视图。
- `_native_result`（L76-L184）：按 `turn/start` 建回合、`user/message`/`assistant/message` 填问答、`legacy/turn` 记 failed/ask/refused、`turn/end` 的 reason.kind 映射为 `completed→ok`、`aborted→cancelled`（L124-L131）；再比对旧侧 turn 三元组、`SessionListProjection` 推导标题、引用数、状态计数、状态值与 `pending_ask`，任一不等即写入 `diffs`。
- 汇总（L271-L291）：`ok = 有会话 且 全部 pass 且 route_scan.pass`；产物含 `generatedAt`、`provenance()`、`status`、`routeScan`、`total`/`passed`/`sessions`；退出码 `0` 仅当 `status == "passed"`。

## 依赖与契约

依赖 `bookfriend.app.legacy` 的导出/回读与 parity 辅助函数（L24-L36）、`bookfriend.harness.projection.definitions.SessionListProjection`、`bookfriend.harness.session.jsonl.JsonlSessionPersistence`、`bookfriend.library.Library`，以及 `bookfriend.harness.session.events` 的 `derive_event_message/message_text`（L90-L93）。`sys.path` 插入 `<root>/src`（L20）；`evidence_provenance` 由脚本目录 `scripts/` 解析（L22）。读取 `data/library`、`data/harness/sessions`、`src/bookfriend/server.py` 及源码树，仅写 `docs/harness-v1/V1-10b-rollback.json`；不接收命令行参数。

## 风险与边界

- 会遍历并读取全部会话文件与 `src`、`scripts`、`web-next/src` 下所有 `.py/.ts/.tsx`（L61-L66），大型数据目录下耗时随规模增长；单个损坏会话文件异常未被捕获，会中断整轮演练。
- 路由扫描只覆盖 `src/bookfriend/server.py` 一个文件（L57-L58），路由若迁至其他模块，扫描仍显示通过。
- 导出发生在 `tempfile.TemporaryDirectory` 内（L191-L192），不会污染仓库；但 `bind()` 作用于 `copy.copy` 记录（L216-L217），共享内部状态时仍有耦合风险。
- `ok` 要求 `rows` 非空（L273），空数据目录会被判为失败而非跳过。
