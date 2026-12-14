# pyproject.toml

- sha256: 4fc3b33b12e757fc9e720669841c46ff4c1834b0d1b90eadf118cfbee9905f6a
- category: config
- loc: 35
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

唯一的 Python 打包与工具配置入口：声明 `novel-harness` 发行包元数据、运行/开发依赖、`bookfriend` 命令行入口、setuptools 构建后端、pytest 与 ruff 配置。

## 关键实现

- 项目元数据（L1-L5）：`name = "novel-harness"`、`version = "0.2.0"`、`requires-python = ">=3.10"`。
- 运行依赖（L6-L10）：`fastapi>=0.110`、`uvicorn>=0.29`、`python-multipart>=0.0.9`，均为下限约束、无上界。
- 开发依赖（L12-L13）：`pytest>=8`、`httpx>=0.27`、`ruff>=0.15,<0.16`（仅 ruff 有上界）。
- 命令行入口（L15-L16）：`bookfriend = "bookfriend.__main__:main"`，对应 `src/bookfriend/__main__.py` 的 `main`。
- 构建系统（L18-L20）：`setuptools>=68` + `setuptools.build_meta`。
- 包发现（L22-L23）：`[tool.setuptools.packages.find]` 的 `where = ["src"]`，源码布局为 src-layout（`src/bookfriend`、`src/novel_harness`）。
- pytest（L25-L27）：`testpaths = ["tests"]`、`pythonpath = ["src"]`，因此无需安装即可导入。
- ruff（L29-L35）：`target-version = "py310"`、`line-length = 88`，lint 仅选 `E4`、`E7`、`E9`、`F`；L34 注释说明该基线用于在 ruff 版本变动下保持 CI 稳定。

## 依赖与契约

- 被 CI 直接消费：`.github/workflows/checks.yml` 以 `pip install -e ".[dev]"` 安装本文件的 `[dev]` 组，随后 `ruff check src/bookfriend src/novel_harness tests` 与 `python -m pytest tests -q --ignore=tests/e2e`。
- 入口点契约：`bookfriend.__main__:main` 必须是可调用对象，`src/bookfriend/__main__.py` L6 定义 `def main(argv: list[str] | None = None) -> int`。
- 版本一致性：`version = "0.2.0"` 与 `src/novel_harness/__init__.py` L3 的 `__version__ = "0.2.0"` 手工重复声明，无代码同步机制。
- 固定策略：仅 ruff 用 `>=0.15,<0.16` 锁小版本区间，其余依赖只有下限，解析结果随索引漂移。

## 风险与边界

- 发行名 `novel-harness` 与入口包 `bookfriend` 不同名，`pythonpath = ["src"]` 掩盖了安装后两者的耦合关系，仅打包元数据可解释。
- 无 `[tool.setuptools.package-data]`，非 `.py` 资源（如前端产物）不会进入 wheel；后端静态资源只能靠运行时路径（`BOOKFRIEND_WEB_DIST`）提供。
- `requires-python >= 3.10` 与 `checks.yml` 的 Python 3.13、ruff `target-version = py310` 三处不一致：只用新版本解释器验证，3.10 兼容性未在 CI 覆盖。
- 除 ruff 外所有依赖只有下限，fastapi/uvicorn/pytest 等的上游小版本变化会直接进入 CI，未发现额外的依赖锁定约定（`checks.yml` 用 `pip install -e` 而非锁定安装）。
