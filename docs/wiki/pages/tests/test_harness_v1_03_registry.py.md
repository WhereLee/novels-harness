# tests/test_harness_v1_03_registry.py
- sha256: 68d301b96b0293073b6306108118e9b1dac4a106b1b682a46b987e411c9e5fbd
- category: test
- loc: 69
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 ToolRegistry 的注册、查询、移除与模型 schema 投影。
- 验证重名注册与自包含被拒绝，组合冲突在失败时闭合（fail closed）。
- 验证 include 为活引用（源注销即生效）且 remove 幂等。

## 关键实现
- `test_register_get_remove_and_model_schemas`（L13-L27）：注册 echo 后 get 返回原对象、get_all 为单元素元组；model_schemas()[0] 的 name/parameters.type/required 与 v1_03_helpers 默认值一致，且 schema 无 execute 属性；remove() 连续调用两次后 get 为 None。
- `test_duplicate_names_and_self_include_fail`（L29-L36）：同名工具二次注册与 registry.include(registry) 均抛 ToolCompositionError。
- `test_include_is_live_and_remove_is_idempotent`（L38-L49）：target 包含 source 后可见 echo；移除 source 中的工具后 target 不再可见；remove_include() 重复调用后 get_all 为空元组。
- `test_duplicate_across_includes_fails_closed`（L51-L60）：两个被包含注册表都提供 echo 时，get_all() 抛 ToolCompositionError。
- `test_include_cycle_fails_closed`（L63-L69）：left 与 right 互相 include 后调用 left.get_all() 抛 ToolCompositionError。

## 依赖与契约
- 被测模块：bookfriend.harness.tools 的 ToolRegistry 与 ToolCompositionError。
- 工具定义来自 tests/v1_03_helpers.py 的 make_tool（默认参数 schema 为单个 text 必填字段）。
- 注册表名称参数仅用于错误信息与区分实例（L39-L40、L52-L56）。

## 风险与边界
- 断言依赖 ToolDefinition 不暴露 execute 到模型 schema 这一隔离约定。
- 组合错误统一以 ToolCompositionError 表达，未校验具体错误信息。
- 未覆盖并发注册、包含链深度上限或后注册同名的跨包含场景。
