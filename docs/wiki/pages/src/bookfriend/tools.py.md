# src/bookfriend/tools.py
- sha256: f0a5961015fabd2559b71f3ae37f9bbe3e4de1e345f792151012b54f1b6ebb2b
- category: code
- loc: 127
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 生产侧的书籍工具适配器：把小说域工具包（novel pack）注册进 harness ToolRegistry。
- 从环境变量读取检索/阅读上限等配置，并持有 Book、WebSearcher、Usage、BookMemory、BookMap、KnowledgeStore 等依赖。
- 提供统一 execute 入口与 research_with_context 子 Agent 委派入口。

## 关键实现
- `BOOK_TOOL_SCHEMAS`（L22）：导入时即由 book_tool_schemas() 生成工具 schema 列表。
- `_accepts_context`（L25-L42）：用 inspect 判断 runner 是否有可变参数或至少 3 个位置参数，用于决定是否把上下文传入研究子 Agent。
- `BookTools.__init__`（L48-L85）：保存各依赖；以 `BOOKFRIEND_SEARCH_MAX_HITS`（默认 24）、`BOOKFRIEND_SEARCH_HIT_CAP`（默认 200，最小 1）、`BOOKFRIEND_READ_MAX_LINES`（默认 1000）、`BOOKFRIEND_READ_MAX_CHARS`（默认 60000）读取限制；创建名为 "novel tools" 的 ToolRegistry 并注册 build_novel_pack(self).tools。
- `execute`（L87-L104）：工具不存在返回“未知工具”；构造空 call_id、新 CancelToken 的 ToolRunContext；ToolInputError 与 TypeError/ValueError 分别映射为参数错误文案，其他异常返回 `异常类: 消息`，任何错误都以 {"error": ...} 形式返回而不抛出。
- `research_with_context`（L106-L119）：无 research_runner 时返回 available=False 与引导文案；有则按签名决定传 2 参或 3 参调用。
- `parse_tool_arguments`（L122-L127）：JSON 解析失败或非 dict 返回空字典。

## 依赖与契约
- 依赖 novel_harness.book.Book、bookfriend.book_map.BookMap、domains.novel.pack（book_tool_schemas/build_novel_pack）、domains.web.WebSearcher、harness.llm.cancel.CancelToken、harness.tools（ToolInputError/ToolRegistry/ToolRunContext）、knowledge.KnowledgeStore、memory.BookMemory、usage.Usage。
- 契约：execute 始终返回 dict，错误用 error 键表达；ToolRunContext 的 call_id 为空串表示非会话内直接调用。

## 风险与边界
- execute 吞掉所有异常转为错误字典，调用方无法区分工具内部故障与参数错误（除文案前缀外）。
- 环境变量无类型容错：非整数取值会在构造时抛 ValueError。
- 本文件被 architecture.py 登记为存量循环债务的枢纽节点。
