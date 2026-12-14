# tests/test_librarian.py
- sha256: 9cd2af6ea579ed1ce1f4cd82daac4c1d50354ab7ff94d8dcce425eaf2e9c017e
- category: test
- loc: 548
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 LibrarianRunner 的整条离线整理链路：journal 读取、来源装配与预算、LLM 调用、JSON 重试、候选写入、游标推进。
- 验证 wiki/priors 只落 candidate 状态，active 集合在整理后仍为空。
- 验证二次校验（verifier）对无据主张的丢弃与纠正文案替换。
- 验证 dry_run、来源预算不足、批次分批处理等控制流边界。

## 关键实现
- `make_record`（L14-L44）：在 tmp_path 下构造 book-1/raw（章节 txt + manifest.json），再用 BookRecord.bind 绑定根目录。
- `make_journal`（L47-L69）：向 knowledge_root/journal.jsonl 追加一条 turn=1 的 JournalEntry，带 read_chapter 工具名与一条章节引用。
- `valid_payload`/`valid_verification`（L72-L112）：构造合法的整理 JSON（wiki/priors/notes）与校验 JSON（results[].supported）。
- `FakeClient`（L115-L134）：按顺序弹出预置 content 并记录每次 messages/kwargs，返回 prompt_tokens=100 的 LLMResponse。
- `test_build_sources_marks_entries_starved_by_budget`（L154-L203）：设 max_source_chars=10 后调用 `_build_sources`，断言第一条有来源、第二条进入 starved 集合。
- `test_librarian_reads_truncated_answer_from_session`（L206-L257）：journal 摘要被截断时 answer_truncated 为 True，`_build_messages` 会回读 sessions/session-1.jsonl 的完整回答（尾部文案进入第二条消息）。
- `test_librarian_creates_candidates_and_advances_cursor`（L260-L285）：run() 两次调用产生 usage prompt_tokens=200、llm_calls=2，wiki/priors 均为 candidate，librarian.json 的 last_journal_id 推进到 session-1:1。
- `test_librarian_is_noop_without_new_journal`（L288-L299）：第二次 run() 返回 noop 且模型调用数仍为 2。
- `test_librarian_retries_invalid_json`（L302-L313）：首个响应非 JSON，重试后成功，总调用 3 次。
- `test_librarian_skips_unknown_sources`（L316-L350）、`test_librarian_rejects_overlong_prior`（L368-L391）：未知 source_ids 与超 800 字先验均被计入 skipped 并写 warnings，不落盘。
- `test_librarian_dry_run_does_not_call_or_write`（L353-L365）：dry_run 返回 status=dry_run、prompt 含 "[原文片段]"，无模型调用且不生成 librarian.json。
- verifier 两例（L394-L451）：supported=False 时丢弃并告警；supported=True 时用 corrected_claim 覆盖原 claim。
- `test_librarian_does_not_advance_past_a_starved_entry`（L454-L508）：max_entries=2 且预算不足时游标停在 session-1:1，warnings 含"来源预算不足"。
- `test_librarian_processes_batches_and_keeps_remaining`（L511-L548）：4 条 journal 分两批（2+2），remaining_entries 依次为 2 与 0。

## 依赖与契约
- 被测模块：bookfriend.librarian.LibrarianRunner、bookfriend.journal（JournalEntry/JournalStore）、bookfriend.library.BookRecord、novel_harness.book.Book。
- 通过 FakeClient.chat 注入 bookfriend.harness.llm.compat.LLMResponse，避免真实网络。
- fixture：tmp_path；磁盘契约包括 raw/manifest.json、knowledge_root/journal.jsonl、knowledge_root/librarian.json、sessions/<sid>.jsonl。

## 风险与边界
- FakeClient 按固定顺序出栈，一旦被测实现调整调用次数或顺序，多个用例会连锁失败。
- 断言依赖中文文案片段（"[原文片段]"、"来源预算不足"），提示词改写会直接打破断言。
- `_build_sources`、`_build_messages` 为下划线私有接口，属白盒测试，重构内部签名即失效。
