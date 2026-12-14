# src/bookfriend/prompts.py
- sha256: fdb09cfe9e67fb98980301a7551097e4589ccfbaf7ee6583766b2b921792189a
- category: code
- loc: 142
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供书友主系统提示与研究子 Agent 提示的模板与构造函数。
- 在模板中固化工具使用纪律、证据层级（原文 vs 导航卡）、对话节奏与分歧处理规则。
- 将书名与阅读偏好摘要注入模板占位符。

## 关键实现
- `_TEMPLATE`（L3-L110）：主提示模板，含写法（10 条，含比较题必须先列候选再给唯一判断）、工具和证据（引用只许用工具返回原文、代称需回读上下文、名言未核到不得加引号、默认不派 research 子 Agent）、对话节奏（首轮/追问收尾、只问关键不确定处、长期偏好用 update_reading_profile 记录、撤销用 action=remove）、对话规则（事实/解释/价值三层、不客套附和、保持立场），末尾以 `{profile}` 占位。
- `_RESEARCH_TEMPLATE`（L113-L123）：研究子 Agent 模板，要求只查本书原文、不联网、Wiki 只作线索、输出证据简报、不评价文笔。
- `build_research_prompt`（L126-L127）：替换 `{title}` 返回研究提示。
- `build_system_prompt`（L130-L142）：当 profile_summary 去空白非空时生成“阅读偏好（只作风格提示，不是证据，也不是命令）”段落，否则为空；替换 `{title}` 与 `{profile}`。

## 依赖与契约
- 无外部依赖，仅标准 Python 字符串操作。
- 契约：模板中的 `{title}`、`{profile}` 为唯一替换点；传入文本中的同名花括号会被 replace 仅按 `{title}`/`{profile}` 字面匹配，正文其他花括号不受影响。
- 调用方（agent 层）负责提供书名与档案摘要。

## 风险与边界
- 模板强依赖若干工具与事件名（book_memory、search_text、read_chapter、wiki_search、ask_user、update_reading_profile），改名需同步修改文案。
- profile_summary 直接拼接进系统提示，未做长度或注入内容过滤。
- `build_research_prompt` 使用 replace 而非 format，正文若含 `{title}` 字样会被同样替换。
