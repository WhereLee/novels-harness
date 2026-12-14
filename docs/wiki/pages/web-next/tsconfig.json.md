# web-next/tsconfig.json
- sha256: 269cb596aa6097a98423a8cc37f83508dea224dbf0d4d1f96c719ac9f54ee3d4
- category: config
- loc: 21
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
TypeScript 编译口径：ES2022 目标、Bundler 模块解析、React 17+ JSX 转换、严格模式与只做类型检查不产出文件。

## 关键实现
- 目标与类字段（L3-L4）：`target: ES2022`、`useDefineForClassFields: true`。
- 库与模块（L5-L8）：`lib` 含 DOM 与 DOM.Iterable；`module: ESNext`；`moduleResolution: Bundler`；`skipLibCheck: true`。
- 导入与输出（L9-L12）：`allowImportingTsExtensions: false`、`resolveJsonModule: true`、`isolatedModules: true`、`noEmit: true`。
- JSX 与严格性（L13-L18）：`jsx: "react-jsx"`、`strict: true`、`noUnusedLocals`、`noUnusedParameters`、`noFallthroughCasesInSwitch`、`forceConsistentCasingInFileNames`。
- 范围（L20）：`include: ["src"]`。

## 依赖与契约
- `noEmit: true` 与 `package.json` L8 的 `tsc --noEmit` 一致，类型检查与 Vite 打包解耦。
- `resolveJsonModule` 支撑 `src/harness/contract.test.ts` L2 直接 import `docs/harness-v1/V1-06-contract.json`（该路径位于 `include` 之外仍可解析，因其为 import 目标）。
- `jsx: react-jsx` 决定组件文件无需显式 `import React`。

## 风险与边界
- 未设置 `paths` 别名，全部使用相对路径，深层目录（如 `features/*` 引 `../../api`）耦合路径深度。
- `include` 仅 `src`，`e2e/**`、`playwright.config.ts`、`vite.config.ts` 不在同一类型检查范围，其类型正确性依赖运行期工具与 ESLint。
- `noUnusedLocals`/`noUnusedParameters` 已开启，未使用的参数必须以下划线或省略处理，编译期即报错。
