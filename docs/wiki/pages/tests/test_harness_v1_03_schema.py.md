# tests/test_harness_v1_03_schema.py
- sha256: 349e06cd4fbaa7d3f9920e73cef1978864be1018ecc19b65ffadba087c5b24e7
- category: test
- loc: 159
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖工具参数 JSON Schema 子集的校验：嵌套对象/数组、oneOf、enum/const 的类型敏感比较。
- 验证不支持或错位关键字被拒绝、工具 parameters 必须以 object 为根。
- 验证 json 快照拒绝非 JSON 值/键、循环与超深结构、超大整数与 -0.0。
- 验证 freeze_json 深度只读与 parse_tool_arguments 的容错（空串、非 JSON、超长整数）。

## 关键实现
- `test_supported_schema_accepts_nested_objects_and_arrays`（L17-L36）：合法值返回空元组；limit 为 2.5 报 "value.limit must be integer"，多余键报 "value.extra is not allowed"，缺 required 报 "value.query is required"。
- `test_one_of_requires_exactly_one_branch`（L39-L51）：字符串/整数分别匹配；布尔 True 匹配 0 个分支即报错。
- `test_enum_and_const_are_type_sensitive`（L54-L64）：True 不满足 integer enum；3 不在 enum；null/const 校验 0 不通过。
- `test_unsupported_or_misplaced_keywords_are_rejected`（L67-L86）：pattern、缺少 type 的 properties、required 指向不存在属性、object 上 items、单分支 oneOf、与 type 并存的 oneOf、无 type 的 enum/const、description/title 非字符串、default 非 JSON 等 14 例均抛 ToolSchemaError。
- `test_object_root_is_required_for_tool_parameters`（L89-L92）：type=string 作为根被拒。
- `test_snapshot_rejects_non_json_values_and_keys`（L95-L104）：合法 list 保留；set、非字符串键、NaN 抛 JsonSnapshotError。
- `test_freeze_is_deep_and_read_only`（L107-L118）：嵌套 list 冻结为元组；赋值、|=、嵌套赋值、重新 __init__ 均抛 TypeError，冻结值仍可比较。
- `test_cyclic_and_deep_values_are_rejected_without_recursion_error`（L121-L135）：自引用列表抛 JsonSnapshotError；5000 层嵌套要么成功要么抛 JsonSnapshotError，不得 RecursionError。
- `test_large_integers_and_negative_zero_are_not_finite_json_numbers`（L138-L148）：10**400 不满足 number；快照拒绝它和 -0.0；enum 含超大整数视为不支持的 schema。
- `test_parse_tool_arguments_handles_long_integer_limit`（L151-L153）/`test_parse_tool_arguments_preserves_invalid_json_text`（L156-L159）：超 5000 位整数保留原文；空串为 {}，合法 JSON 解析，非法 JSON 原样返回。

## 依赖与契约
- 依赖 bookfriend.harness.tools（JsonSnapshotError、ToolSchemaError、assert_object_root、assert_supported_schema、freeze_json、parse_tool_arguments、snapshot_json、validate_schema_value）。
- 契约：validate_schema_value 返回错误消息元组而非抛异常；parse_tool_arguments 返回 dict 或原始字符串。
- 纯内存测试，无外部依赖。

## 风险与边界
- 错误消息文本（"value.x must be integer" 等）是硬编码断言，措辞改动即失败。
- 5000 层嵌套用例仅要求不出现 RecursionError，允许两种结果，判定较宽松。
- 未覆盖对外部 $ref/format 等关键字的显式拒绝清单以外的组合。
