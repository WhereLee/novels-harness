# src/bookfriend/harness/domain/types.py
- sha256: f46b77ba22daf4ee1578b591f365ba178e3cc981310e2c1677b7dcc4320aba80
- category: code
- loc: 122
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义声明式领域包（DomainPack）与组合策略（DomainPolicies）类型。
- 在构造期校验工具/提示段/上下文名称唯一性、类型合法性与策略形态。
- 提供工具名列表与 guidance 段名推导辅助。

## 关键实现
- `_names`（L12-L22）：要求 tuple、元素为非空 str、不得重复，否则抛 TypeError/ValueError。
- `DomainPolicies`（L25-L55）：tool_order、tool_allow（None 表示不启用掩码）、tool_deny；post_init 规范化三个字段；tool_allow 显式为空元组时报错（注释说明空掩码无意义）；三者皆空时报“必须声明 order/allow/deny 之一”；to_record 输出 camelCase（toolOrder/toolAllow/toolDeny）。
- `DomainPack`（L58-L101）：id 非空白、order 为 int 且非 bool、name 为 str；构造时把 tools/prompt_sections/prompt_contexts 转 tuple 并逐项类型校验（ToolDefinition/PromptSection/PromptContext）；policies 若给须为 DomainPolicies；工具名唯一、提示段名（含工具 guidance 段名）唯一、上下文名唯一。
- `tool_names`（L99-L100）：返回工具名元组。
- `guidance_section_name`（L103-L107）：guidance 为空抛错，否则返回 section 或 `tool:{name}` 兜底名。
- `_unique`（L110-L115）：重复名检测并抛 ValueError。

## 依赖与契约
- 依赖 `..context.system_prompt`（PromptContext/PromptSection）与 `..tools.types.ToolDefinition`。
- 契约：DomainPack 为 frozen，挂载方按 order 排序；policies 在挂载期间生效（注释引 D-47/D-48）。
- 工具 guidance 段与显式 prompt_sections 共享命名空间，避免重复。

## 风险与边界
- `_names` 允许 tuple 子类与含空白字符的名字（仅要求非空 str）。
- 唯一性只在名称层面校验，语义冲突（如 deny 与 allow 同名）不被检查。
- 未发现其他显式风险。
