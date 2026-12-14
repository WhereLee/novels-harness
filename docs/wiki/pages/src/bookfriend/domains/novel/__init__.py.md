# src/bookfriend/domains/novel/__init__.py
- sha256: ef7885289e4a24fe790fa7218ae804d3e46cc5cc68cb02c49a77f68f9579d47d
- category: code
- loc: 15
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为小说领域包的门面，导出通过领域缝隙注册的书工具与打包函数。
- 把 `pack.py` 中的工具规格、宿主协议与 schema 生成函数集中到单一导入面。
- 用 `__all__` 固定 4 个公开符号。

## 关键实现
- 导入（L3-L8）：从 `.pack` 引入 `NOVEL_TOOL_SPECS`、`NovelToolHost`、`book_tool_schemas`、`build_novel_pack`。
- `__all__`（L10-L15）：四个名字按字母序排列。
- docstring（L1）：说明本包是"通过领域缝隙注册书工具"的小说领域包。

## 依赖与契约
- 唯一内部依赖是同目录 `pack.py`；导入本模块会连带加载 pack.py 及其依赖。
- 契约：`build_novel_pack` 是装配入口，`NOVEL_TOOL_SPECS` 是声明式工具清单，`NovelToolHost` 是工具实现所依赖的宿主协议，`book_tool_schemas` 产出对外 schema。
- 与 `harness/domain` 的关系：这些工具通过 `DomainPack`/`DomainPackRegistry` 缝隙注册（`harness/domain/__init__.py` L3-L5），本文件只暴露小说领域的产物。
- 使用方：`app/runtime.py` 与 `app/probe.py` 通过领域注册表装配；本文件是外部获取小说领域打包函数的入口。

## 风险与边界
- 门面不含版本或包标识常量，无法从本文件判断小说领域包的身份与兼容版本。
- 导入即加载全部工具实现，工具依赖（如阅读画像、联网搜索）在导入期被一并引入。
- 本文件不含逻辑，未发现显式风险。
