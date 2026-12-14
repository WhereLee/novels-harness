# src/bookfriend/book_map.py
- sha256: 5445293e839db430e4fb54068d26523a5932e734f928b5cf94534535e3d9818a
- category: code
- loc: 795
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供 SQLite 版阅读导航地图：章节摘要、人物卡、场景卡的结构化查询；JSON memory 文件仍是真相，本模块是可由其重建的只读派生视图。
- 用 LLM 从章节样本生成导航地图（`build_book_map`），并写出 chapter_map.json/characters.json/scenes.json 后强制同步。
- 通过输入文件 mtime 判定是否需要重建，避免每次查询都全量重灌。

## 关键实现
- `_BUILD_PROMPT`（L17-L45）：建图提示词，要求严格 JSON、seq 用输入文件序号、标题原样复制、chapters 只写 12-20 章、人物最多 30、场景最多 40。
- 字段裁剪工具（L48-L83）：`_clip` 压缩空白并截断加省略号；`_as_int`/`_as_list`/`_as_chapter_list` 负责类型归一与去重排序。
- `BookMap.__init__`（L94-L99）：book_root/memory_root 与 `book_map.db` 路径，进程内 RLock。
- `_connect`（L100-L107）：mkdir 父目录、timeout=30、Row 工厂、WAL 与 synchronous=NORMAL，随后 `_ensure_schema`。
- `_ensure_schema`（L109-L139）：建 meta/chapters/entities/scenes 四表与两个索引。
- `_read_memory`（L141-L149）：读 JSON 列表，OSError/JSON 错误返回空列表，非 dict 项过滤。
- `_mtimes`（L151-L158）：取三份 memory JSON 的 st_mtime_ns，缺失记 0。
- `sync`（L160-L179）：持锁连接后比较 meta.input_mtimes 与当前 mtimes，相同且非 force 返回 False，否则 `_rebuild_locked`。
- `_rebuild_locked`（L181-L253）：清空三表，逐条 INSERT OR REPLACE（chapters 丢弃 seq≤0；entities 要求 name；scenes 要求 title），列内 JSON 序列化列表字段，最后写回 mtimes 并 commit。
- `counts`（L255-L280）：sync 后统计三表行数。
- `query`（L282-L353）：kind 归一为 chapters/characters/scenes/all；limit 夹在 1..40；all 分支返回三类计数与轻量列表并提示“先选 kind”。
- `_query_chapters`（L355-L374）：query 非空时 title/summary LIKE 双匹配，按 seq 排序。
- `_query_entities`（L376-L410）：name/aliases_json/description LIKE 加 `instr(query, name)>0` 子串包含，按 first_chapter=0 后排、再按章号与名字排序；行内 JSON 列反序列化。
- `_query_scenes`（L412-L448）：title/summary/keywords_json LIKE 加 instr 反向包含；结果按首章号（空则极大值）与标题再排序。
- `_json_list`（L451-L456）与 `_parse_json`（L459-L475）：后者先剥 Markdown 代码栅栏再取首尾花括号间的 JSON。
- `_complete_chapter_summaries`（L496-L587）：对缺摘要章节按批（默认 6 章）读取开头 40 行，必要时补读中段 20 行，单批样本 ≤24000 字，调 `client.chat`（temperature 0.2、max_tokens 2500），按标题映射或 seq 回填摘要；解析失败跳过该批，返回批数。
- `build_book_map`（L590-L775）：`_sample_text` 取样本；用“文件序号:标题”清单与样本拼提示；首次解析失败时带 assistant 回复要求重试一次，两次失败抛 ValueError；章节按标题→seq 映射回填，缺失章节用开头 1-3 行文本兜底保证每章可导航；人物/场景按白名单章节过滤并受 `_CHARACTER_LIMIT/_SCENE_LIMIT` 截断；返回 chapters/characters/scenes/sample_chars/max_chapters/summary_batches。
- `write_book_map`（L778-L795）：把三类列表写入 memory 目录三份 JSON（UTF-8、缩进 2），再构造 `BookMap` 并 `sync(force=True)`。

## 依赖与契约
- imports：`novel_harness.book.Book`、`.profile._sample_text`（复用采样）、`.usage.Usage`。
- 表结构（chapters/entities/scenes/meta）与 `meta.input_mtimes` 是派生视图内部契约；memory JSON 三文件的字段名（seq/title/summary/chars、name/aliases/first_chapter/key_chapters/description、title/chapters/summary/keywords）是上游契约。
- 被 `domains/novel/pack.py` 的 book_memory 工具通过 query/counts 消费。

## 风险与边界
- 查询 sqlite 的 LIKE 拼接未转义 `%`/`_`（L362-L368 等），查询词含通配符会放宽匹配。
- `sync` 只比较 mtime，同一纳秒内改写会漏重建；DB 损坏无自愈逻辑，只能靠 force 重建覆盖。
- `build_book_map` 的 LLM 两次失败直接抛 ValueError，`complete_chapters` 批次异常被吞（summary_batches 归 0），失败不阻断主流程。
- `_complete_chapter_summaries` 用 `title_to_seq` 精确匹配标题，标题被模型改写时回退到 seq 或丢弃。
