# tests/test_harness_v1_03_presentation.py
- sha256: 22c46f84d2fd58963d52c60d6285212242f404573dadcff55ea91ccc12157224
- category: test
- loc: 55
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖工具展示视图的 card 标签体系：调用视图与结果视图各自的卡片类型映射。
- 验证各视图类构造可用且 card 值固定。
- 验证视图对序列字段做不可变包装（tuple）。

## 关键实现
- `test_card_vocabulary_is_tagged_and_immutable`（L22-L49）：调用视图三种卡片：GenericCallView（即使 kind="search" 仍映射 card="generic"）、TerminalCallView 为 "terminal"、DiffCallView 为 "diff"；结果视图依次断言 GenericResultView、TerminalResultView、DiffResultView、SearchMatchesResultView、SearchPathsResultView、ReadResultView、WebResultView 的 card 为 generic/terminal/diff/search/search/read/web（L30-L49）。
- `test_views_freeze_their_sequence_fields`（L52-L55）：GenericCallView 的 content 与 locations 断言为 tuple 实例，说明构造时冻结序列。

## 依赖与契约
- 被测模块：bookfriend.harness.tools 的 13 个视图/数据类（DiffCallView、DiffResultView、FileDiff、GenericCallView、GenericResultView、ReadFileLine、ReadResultView、SearchFileMatches、SearchLineMatch、SearchMatchesResultView、SearchPathsResultView、TerminalCallView、TerminalResultView、WebResultView）。
- 依赖 bookfriend.harness.llm.TextBlock 作为内容块类型。
- 卡片契约：前端按 card 字段分派渲染，取值即本用例断言的七个字符串。

## 风险与边界
- GenericCallView("search", kind="search") 的卡片仍为 generic，kind 与 card 的语义差异在本文件未被解释，属易误读点。
- 仅覆盖构造与 card 标签，未覆盖这些视图在投影/序列化中的字段落地。
- 断言依赖固定字段名 content/locations 必为元组，实现改为列表即失败。
