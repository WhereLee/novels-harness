# .github/workflows/checks.yml

- sha256: 74a5f20e32ecf15086b1c429a960819e710c854a227eb1e076096f895cb44bca
- category: config
- loc: 48
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`checks` 工作流：所有分支 push 与全部 PR 上执行后端 Python 质量门禁（ruff + pytest）与前端 Next.js 构建门禁（lint、单测、build），是仓库最基础的双端绿灯约束。

## 关键实现

- 触发（L3-L5）：`push:` 与 `pull_request:` 均未加分支/路径过滤，即任意分支 push 与任意 PR 都会运行。
- 权限收敛（L7-L8）：`permissions: contents: read`，workflow 级只读仓库内容。
- 并发控制（L10-L12）：`concurrency.group = ${{ github.workflow }}-${{ github.ref }}` 且 `cancel-in-progress: true`，同一分支新提交会取消在跑的旧一轮。
- backend（L15-L27）：`ubuntu-latest`；`actions/checkout@v7`（L18）；`actions/setup-python@v6` 固定 Python 3.13（L19-L21）；`pip install -e ".[dev]"` 走 `pyproject.toml` 的 dev 组（L22-L23）；`ruff check src/bookfriend src/novel_harness tests`（L24-L25）；`python -m pytest tests -q --ignore=tests/e2e`（L26-L27）。
- frontend（L29-L48）：`defaults.run.working-directory: web-next`（L31-L33）；`actions/checkout@v7`（L35）；`actions/setup-node@v4` 固定 Node 22，启用 npm 缓存并以 `web-next/package-lock.json` 作为缓存键（L36-L40）；依次 `npm ci`（L41-L42）、`npm run lint`（L43-L44）、`npm test`（L45-L46）、`npm run build`（L47-L48）。
- 两个 job 无 `needs` 关系，独立并行执行，不共享产物。

## 依赖与契约

- 后端依赖 `pyproject.toml`：`[dev]` 组提供 pytest/httpx/ruff（`ruff>=0.15,<0.16`），`[tool.pytest.ini_options]` 的 `testpaths=tests`、`pythonpath=src` 使 `-e` 安装后可直接导入；ruff 规则集与行宽同样取自 `pyproject.toml`。
- 前端依赖 `web-next/package-lock.json` 与 `package.json` 脚本名 `lint`/`test`/`build`，三者缺失或改名即 job 失败。
- 显式排除 `tests/e2e`，意味着 e2e 用例不在本 workflow 范围（未发现替代的 e2e workflow 引用）。
- action 版本已与 `foundation.yml` 对齐：本文件 checkout@v7 / setup-python@v6 与对面一致，仅 setup-node@v4 两边共用。

## 风险与边界

- Python 3.13 运行、`pyproject.toml` 声明 `requires-python >= 3.10` 且 ruff `target-version = py310`：3.10/3.11/3.12 的实际兼容性未被任何 job 验证。
- `pip install -e ".[dev]"` 不锁定版本，`ruff` 在 `>=0.15,<0.16` 区间内漂移可能改变检查结果；fastapi/uvicorn 无上界。
- `permissions` 收敛到 contents: read 后，任何需要写权限（发评论、传产物）的步骤都不可加入本 workflow；目前无此类步骤，不受影响。
- 前端 job 只做构建与单测，不消费后端产物；`web-next/dist` 被 `web-next/.gitignore` 排除，构建结果不跨 job 传递。
