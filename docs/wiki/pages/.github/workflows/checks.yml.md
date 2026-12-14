# .github/workflows/checks.yml

- sha256: 646386ac1fc46b937943b8323563b0c7087bc7a73a7a7562b4109801279a3f31
- category: config
- loc: 41
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`checks` 工作流：所有分支 push 与全部 PR 上执行后端 Python 质量门禁（ruff + pytest）与前端 Next.js 构建门禁（lint、单测、build），是仓库最基础的双端绿灯约束。

## 关键实现

- 触发（L3-L5）：`push:` 与 `pull_request:` 均未加分支/路径过滤，即任意分支 push 与任意 PR 都会运行。
- backend（L8-L20）：`ubuntu-latest`；`actions/checkout@v4`（L11）；`actions/setup-python@v5` 固定 Python 3.13（L12-L14）；`pip install -e ".[dev]"` 走 `pyproject.toml` 的 dev 组（L16）；`ruff check src/bookfriend src/novel_harness tests`（L18）；`python -m pytest tests -q --ignore=tests/e2e`（L20）。
- frontend（L22-L41）：`defaults.run.working-directory: web-next`（L24-L26）；`actions/setup-node@v4` 固定 Node 22，启用 npm 缓存并以 `web-next/package-lock.json` 作为缓存键（L29-L33）；依次 `npm ci`、`npm run lint`、`npm test`、`npm run build`（L35-L41）。
- 两个 job 无 `needs` 关系，独立并行执行，不共享产物。

## 依赖与契约

- 后端依赖 `pyproject.toml`：`[dev]` 组提供 pytest/httpx/ruff（`ruff>=0.15,<0.16`），`[tool.pytest.ini_options]` 的 `testpaths=tests`、`pythonpath=src` 使 `-e` 安装后可直接导入；ruff 规则集与行宽同样取自 `pyproject.toml`。
- 前端依赖 `web-next/package-lock.json` 与 `package.json` 脚本名 `lint`/`test`/`build`，三者缺失或改名即 job 失败。
- 显式排除 `tests/e2e`，意味着 e2e 用例不在本 workflow 范围（未发现替代的 e2e workflow 引用）。

## 风险与边界

- Python 3.13 运行、`pyproject.toml` 声明 `requires-python >= 3.10` 且 ruff `target-version = py310`：3.10/3.11/3.12 的实际兼容性未被任何 job 验证。
- action 主版本落后于 `foundation.yml`（此处 checkout@v4 / setup-python@v5 / setup-node@v4，对面为 @v7 / @v6），同仓库存在两套 action 版本口径。
- 无 `permissions` 收敛、无 `concurrency`：权限取仓库默认，且 push 与 PR 会对同一提交重复跑一遍。
- `pip install -e ".[dev]"` 不锁定版本，`ruff` 在 `>=0.15,<0.16` 区间内漂移可能改变检查结果；fastapi/uvicorn 无上界。
- 前端 job 只做构建与单测，不消费后端产物；`web-next/dist` 被 `.gitignore` 排除，构建结果不跨 job 传递。
