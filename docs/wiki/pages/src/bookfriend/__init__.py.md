# src/bookfriend/__init__.py
- sha256: c0d38b7c36bf8664a53cecf0ca3a0eea86cd32499b68ada5af3490aaa5ba2a1f
- category: code
- loc: 3
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为顶层包初始化文件，声明包用途与版本号。
- 定义 `__version__ = "0.2.0"`，作为包版本的单一声明点。
- 不导入任何子模块，保证导入顶层包时无副作用。

## 关键实现
- docstring（L1）：`"""Book Friend: an evidence-grounded novel companion."""`，标明产品定位为有证据依据的小说伴读。
- `__version__`（L2）：字符串 "0.2.0"。
- 文件共 3 行，无导入、无 `__all__`、无运行逻辑。

## 依赖与契约
- 无任何依赖，属叶子模块。
- 契约：`bookfriend.__version__` 是本包版本的唯一源码声明；打包配置若另行声明版本，两者需人工保持一致（本文件不校验）。
- 使用方：通常由打包/诊断代码读取版本字符串；本仓库源码内未发现对其的显式引用（未发现明确证据）。

## 风险与边界
- 版本号硬编码，与发行配置（如 pyproject）之间无自动同步机制，可能漂移。
- 未声明 `__all__`，`from bookfriend import *` 只会暴露 `__version__` 等少量名字。
- 本文件不含逻辑，未发现其他显式风险。
