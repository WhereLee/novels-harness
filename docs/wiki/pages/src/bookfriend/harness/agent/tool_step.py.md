# src/bookfriend/harness/agent/tool_step.py
- sha256: 925e3be12f6c7258769c91421aaa05aff7b301579c91892a874772f54ddcf3eb
- category: code
- loc: 57
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把某一步声明的工具集合固化成不可变快照，隔离后续注册表变更。
- 提供按名查找、声明判定、重建冻结注册表与产出 `ToolSchema` 的能力。
- 保证同一步内 schema 与派发身份一致，避免中途换工具造成协议错位。

## 关键实现
- `ToolStep`（L14-L54）：frozen dataclass，唯一字段 `entries`（L22），值类型为 `ToolDefinition`。
- `capture`（L25-L36）：`allow=None` 表示不限（L30），否则转 frozenset 过滤（L31-L35）；结果包进 `MappingProxyType`（L36）防止就地修改。
- `definition`（L38-L39）：按名取定义，未声明返回 None。
- `declares`（L41-L45）：只传名字判断存在性（L43-L44）；传定义时用 `is` 身份比较（L45），同名但不同实例视为未声明。
- `frozen_registry`（L47-L51）：新建名为 `step tools` 的 `ToolRegistry`（L48）并逐条注册，供本步派发使用。
- `tool_schemas`（L53-L54）：按 entries 顺序把每个定义转成 `ToolSchema` 元组。
- `__all__`（L57）：仅导出 `ToolStep`。

## 依赖与契约
- 导入 `ToolSchema`（L9）、`ToolRegistry`（L10）与 `ToolDefinition`（L11），因此本模块承担 agent 步骤与工具注册表之间的桥接。
- 使用方：`agent/loop.py` L71 导入，L452 以 `ToolStep.capture(self.registry, self.options.tool_filter)` 在每步开始时抓取快照，随后多个步骤方法以 `tool_step` 参数贯穿（L507、L566、L891、L939、L964）。
- 语义契约见 docstring（L16-L20）：抓取之后的注册表变更不得影响本步 schema 与派发身份；下一步重新抓取。
- `agent/__init__.py` L15、L51 将其作为公开符号再导出。

## 风险与边界
- `MappingProxyType` 只防增删改顶层映射，`ToolDefinition` 本身未被冻结，定义对象内部可变仍可被外部改动。
- `declares` 的定义比较依赖对象身份，若上游每次重建等价定义，判定会退化为 False（L45）。
- `frozen_registry` 每次调用都新建注册表并注册全部条目，重复调用有构造开销，不做缓存。
- 顺序由 dict 插入序决定（L31-L35），schema 列表顺序随注册表枚举顺序变化。
