# src/bookfriend/harness/knowledge/policy.py
- sha256: 516954f8d889522451b656ab6129221a2d797dc2a31510b2029a045d1ca02087
- category: code
- loc: 26
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义无人值守知识探测运行的工具黑名单（决策 D-93）。
- 提供 `knowledge_tool_filter`，在已挂载工具名集合上剔除黑名单项。
- 说明黑名单成因：探测无人在环，需禁用等待用户、改写读者画像与派生子代理树的工具。

## 关键实现
- `KNOWLEDGE_DENY`（L12-L16）：三元组 `ask_user`、`update_reading_profile`、`research`。
- `knowledge_tool_filter`（L19-L23）：把黑名单转 set（L22），按输入顺序过滤返回元组（L23），保留其余全部工具。
- `__all__`（L26）：导出常量与过滤函数。
- 模块 docstring（L1-L6）交代背景：novel pack 会注册这些工具，因此必须在探测链路上以过滤器方式收窄，而非依赖工具是否注册。

## 依赖与契约
- 仅依赖 `typing.Iterable`，无项目内导入。
- 契约：入参为工具名可迭代对象，返回过滤后的名字元组；顺序保留，重复名不会被去重。
- 使用方：`app/probe.py` L20 导入，L172 作为 `tool_filter=knowledge_tool_filter(...)` 传入 agent 选项，即过滤结果最终成为 `AgentOptions.tool_filter`（被 `ToolStep.capture` 消费）。
- 与 `harness/knowledge/__init__.py` L4 的再导出共同构成该策略的公开面。

## 风险与边界
- 白名单式收窄未实现，任何新增的危险工具必须显式加入黑名单才会被禁用，默认放行。
- 黑名单以字面工具名为键，改名后过滤器静默失效且无测试保障提示。
- 未对入参去重或排序，输出顺序依赖调用方传入顺序。
