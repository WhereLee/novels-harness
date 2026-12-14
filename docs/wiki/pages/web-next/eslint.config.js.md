# web-next/eslint.config.js
- sha256: 90102b6d70807284ce291cdc347f595fa83e67373279a0355b923035567b809e
- category: code
- loc: 34
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
ESLint 扁平配置：为 TS/TSX 源文件装配 JS 推荐规则、typescript-eslint 推荐规则、React Hooks 与 React Refresh 插件，并为 e2e 与 Playwright 配置补 Node 全局。

## 关键实现
- `ignores: ["dist", "node_modules"]`（L8）：构建产物与依赖不参与 lint。
- TS 规则块（L9-L27）：`files: ["**/*.{ts,tsx}"]`，`extends` 叠加 `js.configs.recommended` 与 `tseslint.configs.recommended`，`ecmaVersion: 2022`，全局变量取 `globals.browser`。
- React 规则（L20-L26）：展开 `reactHooks.configs.recommended.rules`；`react-refresh/only-export-components` 设为 warn 且 `allowConstantExport: true`。
- 测试/配置文件块（L28-L33）：`playwright.config.ts` 与 `e2e/**/*.ts` 追加 `globals.node`，使 `process.env` 等不报未定义。

## 依赖与契约
- 依赖 `@eslint/js`、`globals`、`eslint-plugin-react-hooks`、`eslint-plugin-react-refresh`、`typescript-eslint` 五个包。
- `allowConstantExport` 允许组件文件额外导出常量，否则 `views.ts`/`icons.tsx` 一类的常量导出会触发警告。
- `CitationDrawer.tsx` L36-L64 用注释成对 `eslint-disable/enable react-hooks/set-state-in-effect`，说明该 hooks 规则在推荐集中已生效。

## 风险与边界
- `e2e/perf-first-frame.mjs` 为 `.mjs`，不在 `**/*.{ts,tsx}` 规则范围，且未配置其他 file 匹配，perf 脚本实际不受 lint 规则约束。
- 未引入 `eslint-config-prettier`，Prettier 与 ESLint 的格式类规则可能互相覆盖。
- 仅给出 `files` 作用域，未配置 `ignores` 之外的 parserOptions 项目信息，故不做类型感知规则校验。
