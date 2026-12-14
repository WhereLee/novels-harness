# src/bookfriend/domains/novel/pack.py
- sha256: d709abd9856b3c9bd34f4cdc6185f0b1e76ee92a12809b692bf4ce43c85683c1
- category: code
- loc: 824
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义小说领域包：11 个工具的 spec（名称、描述、参数 schema、输出 schema、执行器）、prompt 段与域策略。
- 把宿主能力（`NovelToolHost`：book/web/usage/memory/book_map/knowledge/research/profile）适配成 `ToolDefinition`。
- 提供 `build_novel_pack` 组装 `DomainPack`，以及旧式 `book_tool_schemas` 函数调用格式。

## 关键实现
- `NovelToolHost`（L27-L39）：Protocol 声明宿主字段，含检索上限 `search_max_hits/search_hit_cap` 与读取上限 `read_max_lines/read_max_chars`。
- `_compact_search_result`（L46-L63）：命中文本截到 180 字并写 note 提示精确引文用 read_chapter。
- `extract_sources`（L66-L85）：从 annotations 提取 url/title/snippet 去重，缺失时用 `_URL_RE` 正则从正文抓 URL。
- `_run_search_text`（L94-L135）：pattern 非空且 ≤200 字；含空格时先尝试去空格连续短语检索，若短语有命中且不超宽匹配十分之一则用短语结果并标注 matched_as=phrase；截断结果附提示 note。
- `_run_read_chapter`（L138-L149）：按 chapter/start/end 调 `book.read`，行数与字符上限取自 host 配置。
- `_run_book_memory`（L159-L235）：优先 book_map 再 memory；命中为空时统计卡片总数并给出“换关键词、勿断言无卡”的 note；场景查询还会借人物卡给出关键章节。
- `_run_wiki_search` / `_run_wiki_get`（L238-L270）：仅查 active 条目，返回 note 强调 Wiki 只是导航不是证据。
- `_run_update_reading_profile`（L273-L292）：kind 限 preference/boundary/angle，action 限 add/remove，note 为空或超 300 字时拒绝写入。
- `_run_ask_user`（L295-L305）与 `_run_research`（L308-L318）：构造 ask 载荷；research 在无 runner 时返回 available=false。
- `_dispatch`（L321-L334）：research 工具若宿主提供 `research_with_context` 则带 context 调用，否则走默认 run。
- `_run_web_search`（L337-L342）：调用前先 `host.usage.web_calls += 1` 计数。
- 输出 schema 构造（L345-L504）：`_object` 强制 additionalProperties=False，`_success_or_error` 生成 oneOf 成功/错误双分支；LIST_CHAPTERS/SEARCH_TEXT/READ_CHAPTER/STATS/ASK_USER 各有完整 schema。
- `NOVEL_TOOL_SPECS`（L517-L752）：list_chapters、search_text、read_chapter、stats、book_memory、wiki_search、wiki_get、update_reading_profile、ask_user、research、web_search 的完整定义，描述中写明分页、短语检索、read_hint 与代称回读等约束。
- `_tool_definition`（L759-L767）：把 spec 包装为 ToolDefinition，execute 闭包经 `_dispatch` 带 ctx 派发，输出由 `_render_output`（L755-L756）JSON 序列化为 TextBlock。
- `build_novel_pack`（L770-L800）：DomainPack id=novel、order=100，含 novel-domain prompt 段与 novel-session 上下文（book 标题），DomainPolicies.tool_order 按 spec 顺序。
- `book_tool_schemas`（L803-L814）：把参数深拷贝后输出 function 调用格式，供旧客户端。

## 依赖与契约
- imports：`harness.context`（PromptContext/PromptSection）、`harness.domain`（DomainPack/DomainPolicies）、`harness.llm.types.TextBlock`、`harness.tools`（ToolDefinition/ToolGuidance/ToolInputError/ToolOutput）。
- 宿主契约：`host.book` 需提供 describe/search/read/stats/title；book_map 或 memory 提供 query/counts；knowledge 提供 wiki.search/current。
- 输出 schema 是工具输出校验契约（pipeline 会按 schema 校验返回值）。

## 风险与边界
- 执行器大量 `int(args.get(...))` 直接转换（L89-L91、L139-L142、L160-L162），非数值或缺失时抛 ValueError/TypeError，由管线归为工具错误而非输入校验错误。
- `_run_web_search` 在真正检索前就递增 web_calls 计数（L341），检索失败也计入用量。
- 若 `book_map.query` 返回 results 为真，note 固定覆盖为统一导航提示（L226-L235），book_map 自带 note 被丢弃。
- research 描述承诺“只读子 Agent”，但本文件不校验子 Agent 行为，只透传 question/focus。
