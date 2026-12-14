# src/novel_harness/__init__.py

- sha256: eb867c563d11deef7119434d33ffdeb8f189950fe3837bcd567408180079148a
- category: code
- loc: 3
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`novel_harness` 包的入口文件，声明包级文档字符串并导出唯一常量 `__version__`，不导入任何子模块。

## 关键实现

- 包文档字符串（L1）：`"""Shared corpus and provider adapters for Book Friend."""`，概括该包的定位——为 Book Friend 提供共享语料与供应商适配层。
- 版本常量（L3）：`__version__ = "0.2.0"`，为包唯一公开属性。
- 无副作用：不 import `book`/`config` 等子模块，`import novel_harness` 不会触发 `.env` 加载或文件读取。

## 依赖与契约

- 版本号与 `pyproject.toml` L3 的 `version = "0.2.0"` 相同，两处手工维护、无自动同步；本文件不含读取打包元数据的代码。
- 子模块由调用方显式导入（如 `from novel_harness.book import Book`、`from novel_harness.config import get_provider_config`），包级未做重导出，故不构成 `__all__` 契约。
- 打包侧由 `pyproject.toml` L22-L23 的 `packages.find(where=["src"])` 自动收录本包。

## 风险与边界

- 版本号在 `pyproject.toml` 与本文件重复声明，任一改动遗漏即产生不一致；未发现校验二者一致的脚本或测试。
- 缺少 `__all__` 与重导出，包级 API 完全由子模块路径决定，后续重命名子模块属于破坏性变更。
- 未在包级 `import` 中暴露任何适配器，使用者必须了解内部模块布局，未发现稳定公共入口的明确证据。
