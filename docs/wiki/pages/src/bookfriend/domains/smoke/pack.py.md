# src/bookfriend/domains/smoke/pack.py
- sha256: 7d7e35dbb3205541feb8239e25b2157f651fef0b577f480cf5a5ef4d33bcf9cc
- category: code
- loc: 244
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义示例域包 "smoke-notes"：把内置的机械计时史语料（3 条笔记）包装成可挂载的 DomainPack。
- 提供四个工具：notes_list、notes_search、notes_read 与受策略隐藏的 notes_private。
- 声明提示段落、动态提示上下文与工具策略（tool_order / tool_deny），作为域注册表组合的样例。

## 关键实现
- `CORPUS`（L21-L49）：三条只读笔记，字段为 id/title/text（n1 擒纵机构、n2 摆钟、n3 航海天文钟）。
- `_render`（L52-L53）：把工具输出统一 json.dumps 为单个 TextBlock。
- `_notes_list`（L56-L62）：返回 id/title 列表与总数；`_notes_search`（L65-L81）：query 为空抛 ToolInputError，按小写子串匹配 title 或 text，snippet 截取前 120 字符；`_notes_read`（L84-L93）：按 id 精确查找，缺失或未知 id 抛 ToolInputError。
- `_notes_private`（L96-L99）：固定返回 {"error": "restricted"}，配合策略被排除在组合之外。
- `_tool`（L111-L126）：构造 ToolDefinition 并包装 ToolOutput(schema, render=_render)。
- `build_notes_pack`（L129-L241）：DomainPack(id="smoke-notes", name="Timekeeping notes", order=10)；四个工具的参数与输出 schema 均为 object 且 additionalProperties=False；notes_search 附 ToolGuidance（order=5，提示搜索片段仅用于定位、引用前须先读全文，L181-L184）。
- 提示与策略（L215-L240）：段落 "smoke-domain"（order=20，文本要求仅依据笔记回答、引用笔记 id，含 {{tools}} 插值）；上下文 "smoke-session"（order=20、required=False、interpolate=False，回调输出 domain/session/turn）；DomainPolicies 设 tool_order=(notes_list, notes_search, notes_read) 与 tool_deny=(notes_private,)。

## 依赖与契约
- 依赖 `...harness.context`（PromptContext、PromptSection）、`...harness.domain`（DomainPack、DomainPolicies）、`...harness.llm.types.TextBlock`、`...harness.tools`（ToolDefinition、ToolGuidance、ToolInputError、ToolOutput、ToolRunContext）。
- 工具执行契约为 (arguments: Mapping, ctx: ToolRunContext) -> dict；ToolRunContext 在本包内未被使用。
- 提示段落文本含 `{{tools}}`，依赖 SystemPrompt 渲染时注入已排序工具名列表。

## 风险与边界
- 语料硬编码在本文件内，模块注释却称语料"不在代码库中"（L1），注释与实现不一致。
- notes_private 依赖 tool_deny 才能隐藏；若被单独挂载或策略缺失则会作为可用工具出现。
- 搜索为朴素子串匹配、不分词，存在跨词误命中与大小写以外的语义盲区。
