# src/bookfriend/domains/smoke/__init__.py
- sha256: 2746332851fa26a0790742ebbf176c16000f16bd52cf98bf1438c3eb75cd6dd9
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为非小说冒烟领域包的门面，导出领域标识与打包函数两个符号。
- 用最小领域实现验证领域缝隙独立于小说领域可用。
- 用 `__all__` 固定 2 个公开符号。

## 关键实现
- 导入（L3）：从 `.pack` 引入 `NOTES_PACK_ID` 与 `build_notes_pack`。
- `__all__`（L5）：`["NOTES_PACK_ID", "build_notes_pack"]`，按字母序。
- docstring（L1）：说明该域是"非小说冒烟域，用于证明缝隙在小说域之外成立"。

## 依赖与契约
- 唯一内部依赖是同目录 `pack.py`；本文件不含任何逻辑。
- 契约：`build_notes_pack` 应返回 `harness/domain` 定义的 `DomainPack` 实例，`NOTES_PACK_ID` 是其在注册表中的标识。
- 与 `harness/domain` 的关系：该包通过 `DomainPackRegistry` 注册，用于对缝隙做端到端验证。
- 使用方：测试与装配层按需导入本包以注册冒烟域；未在 `domains/__init__.py` 中再导出，需按完整路径导入。

## 风险与边界
- 本文件仅 5 行，无版本或依赖说明，无法判断与 `DomainPack` 契约的兼容性。
- "冒烟"属性仅由 docstring 声明，源码中无标记或开关可控制其是否在生产装配中启用。
- 本文件不含逻辑，未发现显式风险。
