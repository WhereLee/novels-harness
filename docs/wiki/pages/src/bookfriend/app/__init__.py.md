# src/bookfriend/app/__init__.py
- sha256: 2384e79fb640da6d1f490d396acc6d14c1809f95d56adfc715cf3bfa933e20e8
- category: code
- loc: 1
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 `bookfriend/app` 应用层的包标记文件，仅承载一句模块 docstring。
- 声明该包属于生产 harness 应用层（V1-10b）。
- 不导入任何子模块，保证 `import bookfriend.app` 无副作用。

## 关键实现
- docstring（L1）：`"""Production harness application layer (V1-10b)."""`，同时充当包说明与版本标注。
- 文件仅 1 行，无导入、无 `__all__`、无可执行语句。

## 依赖与契约
- 无依赖，属叶子模块。
- 契约：本包的公开能力由兄弟模块提供——`settings.py`（配置加载）、`compose.py`（组件装配）、`runtime.py`（生产运行）、`probe.py`（探测）、`citations.py`（引用后置钩子）、`legacy.py`（旧版路径）、`routes.py`（路由）。
- 使用方按模块路径导入（如 `from .app.compose import compose_app`，见 `server.py` L27），不依赖本包门面导出。
- 由于不做再导出，本文件不构成导入面，仅承担包身份标识。

## 风险与边界
- 版本标注 "V1-10b" 只存在于 docstring，无结构化常量，程序无法读取或校验。
- 作为包标记文件，若后续在此添加导入会产生导入期副作用，目前未发现。
- 本文件不含逻辑，未发现显式风险。
