# web/package.json

- sha256: d2584e8587b8fd0f5b3f3eed1f182d02d52c71c5e1c8e6da9bcf4a03e39e299a
- category: config
- loc: 22
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

前端独立包清单：声明 `bookfriend-web` 包身份、三条 npm 脚本，以及 React 19 + Vite 6 的运行/开发依赖集合。

## 关键实现

- 包身份（L2-L5）：`name: bookfriend-web`、`private: true`（禁止误发布）、`version: 0.1.0`、`type: module`（ESM）。
- 脚本（L6-L10）：`dev` 直接跑 `vite`；`build` 为 `tsc -b && vite build`，即先做全量 TypeScript 解决方案构建再打包；`preview` 预览产物。
- 运行依赖（L11-L14）：仅 `react` 与 `react-dom`，均为 `^19.1.0`。
- 开发依赖（L15-L21）：`@types/react`、`@types/react-dom`、`@vitejs/plugin-react ^4.3.4`、`typescript ^5.7.2`、`vite ^6.0.5`。

## 依赖与契约

脚本与 `web/tsconfig.json`（含 `tsconfig.app.json`、`tsconfig.node.json` 两个引用）配合才能执行 `tsc -b`；打包行为由 `web/vite.config.ts` 定义，HTML 入口为 `web/index.html`。前端无运行期第三方依赖（无路由库、无状态库、无 UI 库），全部交互依赖手写组件。

## 风险与边界

- 没有 `test` 与 `lint` 脚本，前端质量门完全依赖 `tsc -b` 类型检查与外部脚本。
- 依赖版本全部用 `^` 浮动，缺少 lockfile 进入版本库（manifest 将 `package-lock.json` 归入依赖锁排除类），不同机器安装结果可能不同。
- `build` 与 `dev` 使用同一份 `base` 配置，部署到子路径时需通过 `VITE_BASE` 环境变量控制（见 `vite.config.ts` L4-L9）。
