# src/bookfriend/domains/__init__.py
- sha256: b278f20d247a2dfc4eff96fd40a030ca6cf8f5a03f5f04c3004fa3ae4faf22d7
- category: code
- loc: 1
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 `bookfriend/domains` 领域包集合的标记文件，仅承载一句模块 docstring。
- 说明该包收录随 bookfriend 一起发布的领域包实现。
- 不导入任何子包，保证 `import bookfriend.domains` 无副作用。

## 关键实现
- docstring（L1）：`"""Domain packs shipped with bookfriend."""`。
- 文件仅 1 行，无导入、无 `__all__`、无可执行语句。

## 依赖与契约
- 无依赖，属叶子模块。
- 契约：子包按目录约定组织——`domains/novel`（小说书工具域）与 `domains/smoke`（非小说冒烟域），各自在自身 `__init__.py` 中声明导出。
- 使用方须按完整子包路径导入（如 `bookfriend.domains.novel`），本包不提供聚合导出，因此不存在"从 domains 直接取领域包"的入口。
- 领域缝隙的协议与注册表由 `harness/domain` 提供，本包只承载具体实现。

## 风险与边界
- 无聚合导出让领域包的发现依赖硬编码路径，新增领域需调用方显式引用。
- 作为包标记文件，当前无副作用；未来若加入聚合导入会使所有领域包在导入期被加载。
- 本文件不含逻辑，未发现显式风险。
