# src/bookfriend/harness/tools/presentation.py
- sha256: 3b22a1f4f2442048554a8c8fae5c09b742442d46eb8f49ac25bda7624608cd57
- category: code
- loc: 195
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义与具体模型供应商无关的工具调用/结果展示词汇表（数据类与字面量类型）。
- 通过 card 字段区分 generic/terminal/diff/search/read/web 等 UI 卡片形态。
- 为调用视图与结果视图提供可哈希的冻结数据类和联合类型别名。

## 关键实现
- `ToolCallKind`（L10-L19）：八种调用类别字面量（read/edit/delete/move/search/execute/fetch/other）。
- 调用视图：`FileLocation`（L22-L25）、`FileDiff`（L28-L32）、`GenericCallView`（L35-L46）、`TerminalCallView`（L49-L54）、`DiffCallView`（L57-L66）；联合别名 `ToolCallView`（L69）。
- 结果视图：`GenericResultView`（L72-L79）、`TerminalResultView`（L82-L88，含 output/exit_code/signal）、`DiffResultView`（L91-L98）、搜索相关 `SearchLineMatch`（L101-L104）、`SearchFileMatches`（L107-L113）、`SearchMatchesResultView`（L116-L124）、`SearchPathsResultView`（L127-L135），联合别名 `SearchResultView`（L138）。
- 读取与网页结果：`ReadFileLine`（L141-L144）、`ReadResultView`（L147-L155）、`WebResultView`（L158-L162）；联合别名 `ToolResultView`（L165-L172）。
- 所有容器字段在 `__post_init__` 中通过 object.__setattr__ 转为 tuple，保证冻结数据类可哈希与不可变。

## 依赖与契约
- 仅依赖 dataclasses、typing 与 `..llm.types.TextBlock`。
- 契约：card 字面量是序列化/渲染端的分派键；shape 字面量（matches/paths）区分搜索结果形态。
- `__all__`（L175-L195）列出全部导出符号。

## 风险与边界
- 纯数据定义，无运行时校验：字段语义（如 line 从 1 还是 0 起）由调用方保证。
- GenericCallView.raw_input 为 Any，序列化端需自行处理不可序列化对象。
- 未发现其他显式风险。
