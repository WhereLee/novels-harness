# tests/test_library_memory_db.py
- sha256: 52bd5a61c7fad6f24cd5c1fc7a4fff08f8795c72021cc9330aa5b521a11698ce
- category: test
- loc: 360
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 library.py 的 slugify、new_id 去重、记录创建/读取/排序/删除与字典序列化。
- 覆盖 memory.py 的 BookMemory 查询：分类型、别名/关键词匹配、limit 截断与缺卡降级。
- 覆盖 knowledge_db.py 的 SQLite 只读视图：状态/页过滤、短查询回落、JSON 字段还原、sync 幂等与按书统计。

## 关键实现
- `test_slugify_keeps_chinese_and_truncates`（L22-L27）：中文保留、空格与大写归一为小写连字符、超长截 48、全符号回落 "book"、空串用 fallback。
- `test_new_id_disambiguates_within_the_same_second`（L30-L39）：已存在目录时新 id 以首个 id 为前缀递增。
- `test_create_record_starts_in_processing_and_saves`（L42-L49）：初始 status=processing 且 book.json 落盘、library.get 可取回。
- `test_get_returns_none_for_missing_or_broken_book`（L52-L60）：不存在 id 与损坏 book.json 均返回 None。
- `test_list_sorts_by_updated_at_descending`（L63-L72）：按 updated_at 倒序返回。
- `test_to_dict_does_not_leak_the_bound_root`（L75-L83）：序列化不含 _root/root。
- `test_delete_removes_the_book_directory`（L86-L92）：删除返回 True，再次删除返回 False。
- `test_from_dict_ignores_unknown_fields`（L95-L103）：未知字段被忽略，corpus_fingerprint 缺省为空串。
- `_memory`（L111-L160）：在临时目录写入 chapter_map/characters/scenes 三个 JSON fixture 后构造 BookMemory。
- `test_memory_query_returns_each_kind`（L163-L179）：chapters/characters/scenes 各自可取，all 返回 counts={2,2,1}。
- `test_memory_query_scores_and_orders_matches`（L182-L188）与 `test_memory_query_matches_aliases_and_keywords`（L191-L198）：直接命中与别名/关键词命中均排首位。
- `test_memory_query_caps_limit_at_forty`（L201-L214）：limit=1000 截到 40，limit=2 生效。
- `test_memory_query_falls_back_to_all_for_unknown_kind`（L217-L222）：未知 kind 回落 all。
- `test_memory_without_cards_returns_empty_results`（L225-L233）：目录缺失时 results 为空、counts 全 0。
- `_seeded_db`（L241-L292）：经 KnowledgeStore 写入 w1(active)/w2(candidate)/w3(另一本书)、先验 p1、探针 pr1/pr2（holdout），再以 KnowledgeDB(knowledge.root) 建立视图。
- `test_list_wiki_filters_by_status_page_and_book`（L295-L305）：status/page 过滤正确且跨书 w3 不出现。
- `test_list_wiki_clamps_limit`（L308-L312）：limit=0 仍返回至少 1 条，limit=10000 不超过 500。
- `test_search_wiki_falls_back_for_short_and_empty_queries`（L315-L331）：两字查询走 LIKE，空串回落 list_wiki 且默认 status=active，status="" 不过滤。
- `test_list_priors_and_probes_restore_json_fields`（L334-L343）：evidence_ids 还原为 []，expect 字典与 holdout 布尔被还原。
- `test_sync_returns_false_when_nothing_changed`（L346-L350）：连续 sync 首次 True、再次 False。
- `test_overview_counts_are_scoped_to_the_book`（L353-L360）：wiki 计数与 probes.active、journal=0 按书隔离。

## 依赖与契约
- 被测模块：bookfriend.library（Library/BookRecord/slugify）、bookfriend.memory.BookMemory、bookfriend.knowledge_db.KnowledgeDB、bookfriend.knowledge（KnowledgeStore/WikiEntry/PriorVersion/ProbeCase）。
- 磁盘契约：library/<id>/book.json；memory/{chapter_map,characters,scenes}.json；knowledge 根下的 jsonl 存储经 KnowledgeDB 同步为 SQLite。
- 所有 fixture 走 tmp_path，无外部服务或端口依赖。

## 风险与边界
- 断言依赖具体上限常量（slug 48、limit 40/500），常量调整会导致失败。
- KnowledgeDB 视图的字段名与 JSON 还原行为是白盒契约；排序只断言首位，未覆盖同分并列顺序。
- 未覆盖并发写入 KnowledgeDB 与损坏 JSONL 的同步容错。
