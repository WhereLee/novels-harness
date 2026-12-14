# tests/test_book_map.py
- sha256: 609e5c7bbd58f0479a04931552203351b3d1ab1efe3d55acc640d0b5f6571b5c
- category: test
- loc: 295
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 BookMap 对 memory 目录三类卡片的查询、同步与缓存刷新。
- 覆盖 build_book_map 的分批补全缺失章节摘要、按标题回填序号、非法章节号清洗与文件落盘。
- 覆盖大书（250 章）不丢章节的完整性约束。

## 关键实现
- `make_book`（L13-L46）：在 book-1/raw 下写两章 txt 与 manifest.json（seq/kind/title/file/chars），返回 Book(tmp_path, "book-1")。
- `write_memory`（L49-L60）：按 chapters/characters/scenes 映射写出 memory 下三个 JSON 文件。
- `test_book_map_queries_structured_memory`（L63-L97）：章节按摘要文本命中 seq=1；角色按别名"小张"命中张三；场景按关键词/文本命中"房间"。
- `test_book_map_sync_picks_up_memory_changes`（L100-L107)：同一 BookMap 实例在 memory 文件改写后读到新标题，验证按需重载。
- `FakeClient`（L110-L124）与 `SequenceClient`（L127-L146）：返回固定/顺序 JSON 内容并记录 messages；SequenceClient 耗尽后回退空结构。
- `test_build_book_map_completes_missing_chapter_summaries`（L149-L184）：首轮只给第 1 章，complete_chapters=True 触发第二轮补第 2 章，summary_batches=1、llm_calls=2。
- `test_book_map_keeps_every_chapter_for_large_books`（L187-L227）：250 章时 result 与写入的 chapter_map.json 各 250 条。
- `test_build_book_map_prefers_chapter_title_over_numeric_seq`（L230-L250）：模型给出的 seq=1 但标题为"第二章 转折"时，结果落在 seq=2 且摘要归位。
- `test_build_book_map_validates_chapters_and_writes_files`（L253-L295）：越界章节号（99）被剔除为 [1]、usage.llm_calls=1、characters.json 落盘且 BookMap 可反查张三。

## 依赖与契约
- 被测模块：bookfriend.book_map（BookMap/build_book_map/write_book_map）、bookfriend.usage.Usage、novel_harness.book.Book。
- 通过 FakeClient.chat 返回 bookfriend.harness.llm.compat.LLMResponse，避免真实模型调用。
- 磁盘契约：raw/manifest.json（sections）、memory/{chapter_map,characters,scenes}.json；返回字典键为 chapters/characters/scenes，另有 summary_batches。

## 风险与边界
- 断言依赖 summary_batches 与 usage.llm_calls 的精确计数，分批策略调整会连锁失败。
- 用假模型输出驱动，未覆盖真实模型返回缺字段/类型错误等异常分支。
- 仅覆盖两章与 250 章两个规模，未覆盖超长章节截断与 token 预算触发的拆分。
