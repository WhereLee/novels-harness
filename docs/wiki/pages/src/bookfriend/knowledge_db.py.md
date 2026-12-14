# src/bookfriend/knowledge_db.py
- sha256: c054c797546a428f0af05c96940f8e57cade8a20a9f8eee35c76ba47c5bde9f0
- category: code
- loc: 507
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 维护 `knowledge.db`（SQLite）作为只读派生视图（read model），数据源是 JSONL 真相文件 `journal.jsonl`、`wiki.jsonl`、`priors.jsonl`、`probes.jsonl`。
- 按输入文件 mtime 判断是否需要全量重建，避免每次查询都重扫 JSONL。
- 为上层提供 book 维度的概览、wiki/priors/probes 列表与 wiki 全文检索。
- 用 FTS5 trigram 索引 wiki 的页面名、claim 与引用原文，短查询退化为 LIKE。

## 关键实现
- `_lock_for(path)`（L17-L20）：进程内按解析后的绝对路径（`os.path.normcase`）注册全局 `RLock`，保证同库实例串行化；`_REGISTRY_LOCK`（L14）保护注册表本身。
- `KnowledgeDB.__init__`（L37-L42）：拼出 DB 路径，同时构造 `KnowledgeStore` 与 `JournalStore`（后者指向 `journal.jsonl`），并取得路径锁。
- `_connect`（L44-L51）：每次连接都 `mkdir` 父目录、`timeout=30`、`Row` 工厂、WAL 与 `synchronous=NORMAL`，随后调用 `_ensure_schema`。
- `_ensure_schema`（L53-L138）：建 `meta`、`journal`、`wiki_current`、`priors_current`、`probes_current` 及索引，再建 `wiki_fts`（L111-L118，trigram 分词，id/book_id 为 UNINDEXED 列）。L121-L138 检测既有 `wiki_fts` 的建表 SQL，若不含 trigram 则 DROP 重建并删除 `meta.input_mtimes`，强制下次全量重建。
- `_mtimes` / `_stored_mtimes`（L140-L157）：把四个 JSONL 的 `st_mtime_ns` 收集为 dict，缺失文件记 0；存储值经 `_load_json` 解析，非法则返回 None。
- `sync`（L159-L170）：持锁连接后比较 mtime 快照，相同返回 False，否则 `_rebuild_locked` 并返回 True；`rebuild`（L172-L179）无条件重建。
- `_rebuild_locked`（L181-L294）：先清空五张表，再依次从 `journal.entries()`、`knowledge.wiki.entries()`、`knowledge.priors.entries()`、`knowledge.probes.entries()` 逐条 `INSERT OR REPLACE`；wiki 行同时写入 `wiki_fts`（sources_text 取每条 source 的 `quote` 拼接，L235-L252）；最后写回 `meta.input_mtimes`。
- `overview`（L296-L325）：先 `sync` 再统计各表按 status 分组计数（`_counts`，L327-L338），并取最近更新的 active prior。
- `list_wiki` / `list_priors` / `list_probes`（L340-L505）：动态拼 WHERE 子句（book_id + 可选 status/page），limit 夹在 1..500，按 `updated_at DESC, id DESC` 排序；json 列在返回前反序列化为 `sources`、`evidence_ids`、`expect`，`holdout` 转 bool。
- `search_wiki`（L370-L435）：空白归一化；空查询回退 `list_wiki`。仅当查询无空格且长度 ≥3 时走 FTS5 MATCH（引号包裹并转义内部双引号，L393），失败（`OperationalError`）或空结果则回退为多词 AND 的 LIKE 检索（page/claim/sources_json），limit 夹在 1..100。
- `sync` 外的读路径都先调 `sync()` 再 `_connect()`，因此每次查询都会检查 mtime，代价是一次 stat 集合并可能触发重建。

## 依赖与契约
- imports：`json`、`os`、`sqlite3`、`threading`、`pathlib.Path`、`typing.Any`，以及同包 `JournalStore`（journal.py）、`KnowledgeStore`（knowledge.py）。
- 依赖 `KnowledgeStore` 暴露 `.wiki`、`.priors`、`.probes` 三类条目集合，条目字段为 id/book_id/page/claim/status/confidence/version/sources/evidence_ids/expect/holdout/updated_at。
- 依赖 sqlite3 编译进 FTS5 且支持 `tokenize='trigram'`，否则 L111/L128 会在建表时报错。
- 表结构与 `meta.key='input_mtimes'` 是本模块与自身历史版本的内部契约（schema 变更靠 DROP 重建处理）。
- 被上层（服务层/工具层）当作知识库的查询入口；返回值统一为 `dict[str, Any]`。

## 风险与边界
- `_counts`（L333）用 f-string 拼接表名，虽仅由内部常量调用，但属于字符串拼 SQL 的写法，新增调用方时需保持常量来源。
- `sync` 在每次公开读方法里都会打开连接、执行 PRAGMA 与 `_ensure_schema`，热路径上有额外开销；重建为全表 delete+insert，库大时会在持锁期间阻塞其他线程。
- FTS 查询路径在异常时静默回退 LIKE（L409-L410），检索排序（rank）与 LIKE 结果不一致且不易察觉。
- `search_wiki` 的 FTS 分支仅对无空格查询生效，含空格查询永远走 LIKE，trigram 索引实际只服务单词查询。
- 锁只在单进程内有效；多进程并发写同一 `knowledge.db` 依赖 SQLite 的 WAL 与 timeout=30，未做跨进程协调。
- mtime 相同的极端情况（同一纳秒内改写）会漏掉重建；文件不存在记为 0，删除源文件也能触发重建。
