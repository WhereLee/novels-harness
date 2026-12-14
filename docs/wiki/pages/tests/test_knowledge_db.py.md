# tests/test_knowledge_db.py
- sha256: 97b1f4983b52e54d75c1cc4a925c27da9bbb27a3c4aaa55fe9b77670f745be94
- category: test
- loc: 110
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 KnowledgeDB 从 knowledge 目录 JSONL 重建索引并对外查询的整条链路。
- 验证 active/candidate 计数、active 先验、journal 计数等 overview 聚合口径。
- 验证 search_wiki 只命中已 promote 条目，list_priors/list_probes 返回结构正确。
- 验证 sync 的增量语义：无变化返回 False，新增内容后返回 True。

## 关键实现
- `make_knowledge`（L15-L17）：在 tmp_path/book-1/knowledge 下构造 KnowledgeStore。
- `test_knowledge_db_rebuild_and_query`（L20-L89）：写入 wiki-1（已 promote）与 wiki-2（保持 candidate）、一条 promote 的 prior、一条 probe，并向 journal.jsonl 追加 turn=1 记录（L57-L67）；`db.sync()` 连续两次分别返回 True/False（L70-L71），表示内容未变时不重建。
- 同用例 L73-L79：overview 断言 wiki active=1、candidate=1、priors active=1、probes active=1、journal=1、active_prior.id 为 prior-1。
- 同用例 L81-L89：search_wiki 以"一阳指"命中 [wiki-1] 且首个来源 chapter=34，未 promote 的 wiki-2 用"弹指神通"检索返回空；list_priors/list_probes 按 id 与 expect.must_include 断言。
- `test_knowledge_db_picks_up_jsonl_changes`（L92-L110）：空库 sync 后 overview["wiki"] 为空字典；新增并 promote 后 sync 返回 True，search_wiki 立即命中"洪七公"页。

## 依赖与契约
- 被测模块：bookfriend.knowledge_db.KnowledgeDB；数据源为 bookfriend.knowledge 的 KnowledgeStore/WikiEntry/PriorVersion/ProbeCase 与 bookfriend.journal 的 JournalStore/JournalEntry。
- 磁盘契约：book-1/knowledge 下的 wiki/priors/probes 存储与 journal.jsonl（L57 经 knowledge.root 定位）。
- fixture：pytest tmp_path，无外部网络或端口。

## 风险与边界
- 空库时 overview 的 wiki 子项为空字典（L96），调用方若假设固定键结构会踩空。
- 断言依赖精确计数与固定 id，fixture 增改条目即连锁失败。
- 仅覆盖同步重建路径，未覆盖并发写入或损坏 JSONL 的容错。
