# web-next/package.json
- sha256: e4e1876fe7685904d9dd379b70d181a47f664f38ae3a71fb0601c3702bd3cf83
- category: config
- loc: 39
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
web-next 前端工程的包清单：标识、ESM 类型声明、脚本入口与运行时/开发依赖版本区间。

## 关键实现
- 标识（L2-L5）：`bookfriend-web-next`、`private: true`、`0.1.0`、`"type": "module"`。
- 脚本（L6-L15）：`dev` 固定 5174 端口；`build` 为 `tsc --noEmit && vite build`（先类型检查再打包）；`lint` 跑 eslint；`format` 跑 prettier --write；`test` 为 `vitest run`；`test:e2e` / `test:e2e:ui` 走 Playwright；`preview` 固定 4174。
- 运行时依赖（L16-L22）：`@radix-ui/react-dialog`、`@tanstack/react-query`、`react`/`react-dom` 19、`react-router-dom` 7。
- 开发依赖（L23-L38）：ESLint 10 系与其 TS/React 插件、Playwright、TS 5.7、Vite 6、Vitest 5。

## 依赖与契约
- `playwright.config.ts` L42 的 `webServer.command` 调用 `bookfriend` CLI，说明端到端测试依赖 Python 侧服务，而非本包脚本。
- `vite.config.ts` 的测试 `exclude: ["e2e/**"]` 与 `test:e2e` 分工，保证 vitest 不误跑 Playwright 用例。
- 版本区间均为 caret，未提交 lock 文件（manifest 将 `package-lock.json` 列为排除项之一）。

## 风险与边界
- 无 `engines` 字段，Node 版本不受约束；构建工具链（Vite 6 / ESLint 10 / Vitest 5）对 Node 版本有隐含要求，源码中未声明。
- 依赖全部使用 `^`，可解析到不同小版本，工程内无 lock 文件（本目录未见）意味着构建非完全可复现。
- `build` 与 `lint`、`format` 彼此独立，`build` 不做格式化或 lint 检查，质量门禁依赖外部 CI 串联。
