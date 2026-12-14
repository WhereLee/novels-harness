# web/vite.config.ts

- sha256: bac5a62c713056a6b6fc220c25d01015bdc72679504d3c9a3400e82fb990b12c
- category: code
- loc: 19
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

Vite 构建与开发服务器配置：解析部署 base、启用 React 插件、并把开发期 `/api` 请求代理到本地后端。

## 关键实现

- 引入（L1-L2）：`defineConfig` 与 `@vitejs/plugin-react`。
- `envBase`（L4-L9）：通过 `(globalThis as {...}).process?.env?.VITE_BASE` 读取环境变量，未设置时回落到 `"/"`；用 `globalThis` 结构化断言而非直接引用 `process`，说明该文件未引入 Node 类型。
- 配置对象（L11-L19）：`base: envBase`、`plugins: [react()]`、`server.proxy` 把 `/api` 代理到 `http://127.0.0.1:8000`。

## 依赖与契约

由 `vite` CLI（`npm run dev`/`build`）加载，受 `web/tsconfig.node.json` 类型检查约束（其 include 仅本文件）。代理契约：前端所有请求使用相对 `/api`（见 `src/api.ts`），开发期由本代理转发到 8000 端口；生产期要求前端与 API 同源部署。

## 风险与边界

- 后端地址硬编码为 `127.0.0.1:8000`（L16），改端口必须改代码，未提供环境变量覆盖。
- `VITE_BASE` 依赖 `process.env`，类型层面靠断言绕过；若构建在受限运行环境中没有 `process`，会回落 `/`。
- 未配置 `build.outDir`、`define`、`resolve.alias`，产物沿用默认 `dist`（该目录被 wiki 清单按前端产物排除）。
