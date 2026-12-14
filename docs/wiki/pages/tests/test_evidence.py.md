# tests/test_evidence.py
- sha256: 6b51130b907083f1cc7705c886004f279bf93ea1cdf372d94e5e99ff04ae2fa1
- category: test
- loc: 148
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖证据跨度抽取：read_chapter 与 search_text 观察转 span，非原文工具不产 span。
- 验证 tool_trace 展平只保留 read/search 类原始文本工具。
- 验证 mark_quoted 的包含匹配、宽松空格匹配与编号行定位。
- 验证 citations 去重、文本截断与按引用/答案重叠的排序。

## 关键实现
- `test_read_and_search_observations_produce_spans`（L14-L42）：read 观察生成 chapter/start/end/kind="read"/title 齐全的 1 条 span；search 命中过滤掉缺章号与空文本，仅留 (1, 5, "search")；web_search 返回空。
- `test_tool_trace_flattens_only_original_text_tools`（L45-L64）：read_chapter 与 search_text 各产 1 条，ask_user 被忽略，顺序为 (1,"read")、(2,"search")。
- `test_mark_quoted_marks_contained_quote_and_keeps_others`（L67-L79）：包含引号文本的 span 标记为 quoted；不包含时保持 read。
- `test_citations_dedup_and_truncate`（L82-L95）：同一 span 两次生成 1 条 citation 且 quote_hash 存在；text_limit=5 时文本被截断并以省略号结尾。
- `test_rank_spans_prefers_quoted_then_answer_overlap`（L98-L117）：排序后 quoted 在前，与答案重叠的第二章命中次之。
- `test_mark_quoted_matches_loose_spacing`（L120-L129）：引号文本与 span 文本存在空格差异时仍判定包含。
- `test_mark_quoted_points_read_citation_at_numbered_quote_line`（L132-L148）：带行号前缀的多行文本中，引用"李四离开。"时 start/end 定位到第 2 行且 text 含"李四"。

## 依赖与契约
- 依赖 bookfriend.evidence（citations_from_spans、mark_quoted、rank_spans_for_answer、spans_from_observation、spans_from_tool_trace）。
- 契约：span 含 chapter/start/end/text/title/kind；citation 含 quote_hash 与可截断 text；kind 取 "read"/"search"/"quoted"。
- 观察数据契约为 dict：read 类含 start/end/text/title，search 类含 hits[{chapter,line,text}]。

## 风险与边界
- 模块 docstring 说明 agent 相关测试已移除，本文件只覆盖 evidence 纯函数层。
- 断言依赖 kind 字符串与标题透传，语义标签调整会破坏。
- 未覆盖 span 跨章、超长文本分段或引号含标点差异（如全角/半角）的匹配。
