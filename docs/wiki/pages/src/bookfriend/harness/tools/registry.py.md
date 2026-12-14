# src/bookfriend/harness/tools/registry.py
- sha256: e7b00ab2319a479ec5fe62e69d971399d63617fe30204b095e509d120d223a34
- category: code
- loc: 96
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现扁平工具注册表：自有工具 + 动态 include 的子注册表。
- 提供注册/注销与包含/取消包含的幂等 dispose 句柄。
- 在名称解析与展平时做 fail-closed 的重复与循环检测。

## 关键实现
- `ToolRegistry.__init__`（L13-L16）：名称、`_own` 字典与按 id 键控的 `_includes`。
- `register`（L18-L36）：非 ToolDefinition 抛 TypeError；同名已存在抛 ToolCompositionError；返回幂等 dispose，仅在当前登记仍为该工具对象时删除。
- `include`（L38-L56）：拒绝非注册表、自包含与重复包含（按 id）；返回幂等 dispose 从 `_includes` 移除。
- `get`（L58-L62）：遍历 get_all 线性匹配名称。
- `get_all`（L64-L67）：调用 _flatten 展平。
- `model_schemas`（L69-L70）：将全部工具转为 ToolSchema 元组。
- `_flatten`（L72-L93）：用 visiting 集合检测包含环并抛错；先收集自身再递归子注册表；展平后统一查重，跨注册表重名抛 ToolCompositionError。

## 依赖与契约
- 依赖 `..llm.types.ToolSchema`、`.errors.ToolCompositionError`、`.types.ToolDefinition`。
- 契约：工具名在展平结果全局唯一；dispose 可重复调用；include 关系可嵌套。
- 展平顺序为先自有工具（按插入序）再按 include 顺序递归。

## 风险与边界
- `get` 每调用一次即完整展平，高频解析为 O(n)。
- 展平中先收集全部再查重（L87-L93），每次 get_all 都会做全量去重扫描。
- 使用 id(registry) 作 include 键，同一注册表被移除后重新 include 依赖对象仍存活，无异常。
