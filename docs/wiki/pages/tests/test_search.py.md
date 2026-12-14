# tests/test_search.py
- sha256: 7153ee784615f7b767f08e06b9fba5fe0bf1162c7ac6c62396e8d04d617722e9
- category: test
- loc: 90
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 novel_harness.book.Book 的全文检索、按章节检索、正则检索与命中计数。
- 覆盖 describe 的分页参数与 read 的范围截断报告。
- 以手工构造的 raw 目录验证 manifest.json 章节发现逻辑。

## 关键实现
- `make_book`（L9-L41）：在 tmp_path/测试书/raw 写两章文本（第一章两句含"谭处端/欧阳锋"，第二章一句）与 manifest.json（sections 含 seq/kind/title/file/chars），再 Book(tmp_path, "测试书") 定位书籍。
- `test_plain_query_ranks_lines_with_more_terms`（L44-L53）：查询"谭处端 欧阳锋"首选命中第一章第 1 行，正文同时包含两个词，说明按词命中数排序。
- `test_search_can_be_limited_to_one_chapter`（L56-L61）：chapter=2 时所有命中章节号均为 2。
- `test_regex_search_still_works`（L64-L70）：模式"谭处端|欧阳锋"的 total 与 hits 长度均为 3。
- `test_describe_can_page_large_directories`（L73-L79）：start=2、limit=1 返回 total_chapters=2、start=2、returned=1，首项 seq=2。
- `test_read_reports_when_the_requested_range_was_truncated`（L82-L90）：请求 1-10 行但 max_lines=1 时 end 收敛为 1、requested_end 保留 10、truncated 为 True。

## 依赖与契约
- 被测模块：novel_harness.book.Book（search/describe/read）。
- 磁盘契约：raw/manifest.json 的 sections[].seq/kind/title/file/chars 与按 file 命名的章节 txt（UTF-8）。
- fixture：pytest tmp_path。

## 风险与边界
- 手工字符长度 chars=len(text) 与实际字节无关，若实现改按字节统计会失配。
- 排序断言只验证首选命中，未固定完整命中顺序。
- 仅两章两行的小样本，未覆盖跨章大批量与正则非法模式。
