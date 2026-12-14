# src/bookfriend/harness/tools/schema.py
- sha256: 95d961c03008b490843a3e9abc00feff8683f527ef38e8c21996875ef7eea778
- category: code
- loc: 457
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现工具系统支持的 JSON Schema 子集：声明期静态校验（`assert_supported_schema`）与运行期取值校验（`validate_schema_value`）。
- 提供无损 JSON 快照（`snapshot_json`）与只读冻结（`freeze_json`/`FrozenDict`），用于把工具入参固化成不可变快照。
- 解析模型返回的工具参数文本（`parse_tool_arguments`），空串视为 `{}`、非法 JSON 原样保留为字符串。

## 关键实现
- `FrozenDict`（L24-L43）：继承 `dict`，构造后把 `__setitem__`/`clear`/`pop`/`update` 等全部替换为抛 `TypeError` 的 `_readonly`，实现只读但仍是 `dict`（保证可序列化）。
- `assert_supported_schema`（L76-L85）：收集 violations，`RecursionError` 记为 "too deeply nested"，非空则抛 `ToolSchemaError(violations)`。
- `assert_object_root`（L88-L90）：顶层 `type` 必须是 `"object"`。
- `_check_schema`（L152-L279）：递归校验，`seen` 集检测循环引用并在 finally 中 `discard`（同一节点可在不同分支复用）。关键规则：
  - 键必须属于 `_CONSTRAINT_KEYWORDS`（L55-L64）或 `_ANNOTATION_KEYWORDS`（L65-L73 不含），其余报 "not supported"；
  - `description`/`title` 必须字符串，`default`/`examples` 必须无损 JSON；
  - `type` 与 `oneOf` 互斥（L185-L189）；两者都没有却带其他约束则报错（L190-L194）；
  - `oneOf` 至少两个分支，且旁边不允许 `properties`/`required`/`additionalProperties`/`items`/`enum`/`const`（`_ONE_OF_SIBLING_KEYWORDS`，L203-L205）；
  - `type` 必须是单一受支持类型；`enum`/`const` 仅允许标量类型，`properties`/`required`/`additionalProperties` 仅 object，`items` 仅 array（L213-L225）；
  - object 的 `required` 名字必须出现在 `properties` 中（L236-L248），`additionalProperties` 必须是 bool。
- `_validate_value`（L282-L341）：先按 `type` 匹配（不匹配即返回），再处理 oneOf（恰好命中一支，L298-L309）、object 的 required/properties/additionalProperties=false、array 的 items、以及 `enum`/`const` 的 `_json_equal` 比较。
- `_is_finite_number`（L344-L357）：排除 bool、NaN/Inf、负零（`-0.0`）与溢出为无穷的整数。
- `_matches_type`（L360-L377）：`integer` 允许整数值的 float；`number`/`integer` 都要求有限；boolean 不视为 integer。
- `_json_equal`（L388-L403）：bool 与数字严格区分，数字按值比较（1 == 1.0），对象比较键集合，递归比较 list/tuple。
- `_assert_lossless_json`（L406-L447）：显式栈遍历（避免递归深度），用 `active` 集合检测环，拒绝非字符串键、非有限数、非 JSON 类型（如 set/bytes/自定义对象）。
- `snapshot_json`（L106-L126）：校验后 `json.dumps(allow_nan=False)` 再 `json.loads`，返回与原对象完全解耦的副本。
- `_safe_exception_message`（L12-L21）：异常字符串化失败时退化为类型名。

## 依赖与契约
- imports：`json`、`math`、`typing.Any`/`Mapping`，以及 `.errors` 的 `JsonSnapshotError`、`ToolSchemaError`。
- 对外契约（`__all__`，L450-L457）：`assert_object_root`、`assert_supported_schema`、`freeze_json`、`parse_tool_arguments`、`snapshot_json`、`validate_schema_value`。
- 数据契约：仅接受 JSON 无损值（null/bool/str/有限数/数组/字符串键对象），其余类型统一报 `JsonSnapshotError`。
- 与工具注册/执行层的隐含契约：工具参数的 JSON Schema 必须先过 `assert_supported_schema` 才能保证 `validate_schema_value` 语义完整（例如 `additionalProperties` 只支持 bool，不支持 schema）。

## 风险与边界
- `except (TypeError, ValueError, RecursionError)`（L119）：`json.dumps` 的循环引用只抛 `ValueError`，但 L109-L116 的预检已先拦截，故实际以预检为准。
- `validate_schema_value` 不做 schema 自身合法性检查，直接喂未校验 schema 时可能出现类型未匹配即返回的宽松行为（L292-L296 早退）。
- `_check_schema` 对 `oneOf` 分支不校验类型一致性，depth 限制只依赖 `RecursionError`（L82），极深但未触栈限制的 schema 会正常通过。
- `enum` 用 `_json_equal` 比较，因此 `True` 与 `1` 不会被当作相等（L389-L390），与 JSON Schema 字面语义存在差异。
- `freeze_json` 把 tuple 与 list 都转 tuple，原类型信息丢失；仅面向只读消费方。
- `_safe_exception_message` 中 `type(text) is str` 与 `isinstance(text, str)` 两条分支高度重叠（L17-L20），后者仅对 str 子类生效。
