# tests/test_journal.py
- sha256: ece2ab417e97dd2a8435f6ff96cced957f8bba9ca9912869b6e8533396a18265
- category: test
- loc: 202
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 JournalStore 的 JSONL 追加、读取、会话过滤与摘要/锚点生成。
- 验证引用去重与 12 条上限下优先保留 quoted 引用、excerpt 截断与工具名去重。
- 验证重复 id 幂等、since 游标、按会话删除。
- 验证损坏/半行容错、并发追写不交错。

## 关键实现
- `make_entry`（L10-L37）：构造 JournalEntry，tool_names 故意含重复，citations 默认一条带章节/行号/标题/原文。
- `test_append_and_read`（L40-L53）：两次 append 均 True；entries 顺序与 id 一致；tool_names 去重为 ["search_text", "read_chapter"]；answer_excerpt 长度不超过 500；created_at 非空；entries(session_id=...) 过滤生效。
- `test_quoted_citation_survives_the_twelve_citation_cap`（L56-L85）：12 条 search 加 1 条 quoted 时仅存 12 条且首条为 chapter 99 的 quoted。
- `test_duplicate_id_is_idempotent`（L88-L94）：同 id 二次 append 返回 False，存储仍 1 条。
- `test_digest_deduplicates_and_limits`（L97-L124）：digest 合并同章同行引用，按章节/行号排序，输出 "- 第 17 章 第 331 行" 开头；其他会话返回空。
- `test_anchors_by_question_groups_citations`（L127-L144）：anchors_by_question 仅含"问题 1"，其引用 2 条。
- `test_since_returns_entries_after_cursor`（L147-L154）：since(None) 全量；since("session-1:2") 返回 turn 3、4；未知游标返回全量。
- `test_delete_session_removes_only_its_entries`（L157-L168）：delete_session 返回 2，仅剩 session-2；重新追加 session-1 成功。
- `test_corrupt_and_partial_lines_are_skipped`（L171-L185）：文件末尾半行 JSON 被跳过，追加后仍可读出 2 条且文件以换行结尾。
- `test_concurrent_appends_are_not_interleaved`（L188-L202）：8 线程写 24 条全部成功，重读 24 条且 turn 集合完整、question 非空。

## 依赖与契约
- 仅依赖 bookfriend.journal（JournalEntry、JournalStore）与标准库 json/concurrent.futures。
- 文件契约：JSONL 每行一条 entry（to_dict 序列化），使用 tmp_path 隔离；append 返回布尔表示是否实际写入。
- 无网络与外部数据库。

## 风险与边界
- 并发用例依赖文件追加的 O_APPEND 原子性，跨平台文件系统语义不同可能导致偶发失败。
- 断言摘要文本格式（"- 第 N 章 第 M 行"）与 tool_names 去重顺序，格式调整会破坏用例。
- 未覆盖 journal 超大文件读取性能与跨进程并发。
