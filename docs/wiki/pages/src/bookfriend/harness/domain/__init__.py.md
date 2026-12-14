# src/bookfriend/harness/domain/__init__.py
- sha256: 0133b0b8c245eff2c58fae10b4ae5be51ea46dd7cd75f4f2b7b13f1c91ffdf3c
- category: code
- loc: 13
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为领域缝隙包的门面，导出声明的领域包类型、注册表与组合错误。
- 把工具错误 `DomainCompositionError` 与领域词汇一并对外，方便装配方统一处理。
- 用 `__all__` 固定 4 个公开符号。

## 关键实现
- 错误再导出（L3）：从 `..tools.errors` 引入 `DomainCompositionError`，说明领域组合失败复用工具层错误类型。
- 注册表（L4）：从 `.registry` 引入 `DomainPackRegistry`。
- 类型（L5）：从 `.types` 引入 `DomainPack`、`DomainPolicies`、`guidance_section_name`。
- `__all__`（L7-L13）：四个名字按字母序，`DomainCompositionError` 置首。
- docstring（L1）：定义为"某个领域的声明式工具、提示与策略的缝隙"。

## 依赖与契约
- 依赖父包 `harness.tools.errors`（L3），是本包对工具层的唯一反向依赖。
- 契约：`DomainPack` 是领域包的声明结构，`DomainPolicies` 承载策略，`guidance_section_name` 生成提示段落名，`DomainPackRegistry` 负责注册与查找。
- 使用方：`app/runtime.py` L43 与 `app/probe.py` L19 导入 `DomainPackRegistry` 以装配领域包。
- 领域包实现示例：`domains/novel`（书工具）与 `domains/smoke`（非小说冒烟域），后者用于证明缝隙可脱离小说领域工作。

## 风险与边界
- 本文件把工具层错误混入领域词汇，读者可能误以为领域错误独立于工具错误体系。
- 未导出任何默认注册表工厂，装配方必须自行实例化 `DomainPackRegistry` 并逐个注册。
- 本文件不含逻辑，未发现显式风险。
