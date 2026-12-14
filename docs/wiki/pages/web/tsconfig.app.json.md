# web/tsconfig.app.json

- sha256: cbdfaf97b7b710e6b84606628ea929d44e9c48eba61c2690a76d723180257b4a
- category: config
- loc: 21
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

浏览器侧（`src/**`）的 TypeScript 编译配置：面向 ES2022 + DOM 的严格类型检查，只做检查不产出文件。

## 关键实现

- 增量缓存（L3）：`tsBuildInfoFile` 指向 `./node_modules/.tmp/tsconfig.app.tsbuildinfo`。
- 目标与库（L4-L6）：`target: ES2022`、`useDefineForClassFields`、`lib: ["ES2022","DOM","DOM.Iterable"]`。
- 模块解析（L7-L12）：`module: ESNext`、`moduleResolution: Bundler`、`allowImportingTsExtensions`、`verbatimModuleSyntax`、`moduleDetection: force`。
- 输出（L13-L14）：`noEmit: true` 配合 `jsx: "react-jsx"`，由 Vite 负责转译。
- 严格性（L15-L18）：`strict`、`noUnusedLocals`、`noUnusedParameters`、`noFallthroughCasesInSwitch` 全开。
- 范围（L20）：`include: ["src"]`，即 `main.tsx`、`App.tsx`、`api.ts`、`types.ts`、`components/*`、`lib/*` 全部纳入。

## 依赖与契约

由 `web/tsconfig.json` 以 `references` 引用（L3-L6），在 `npm run build` 的 `tsc -b` 阶段生效。`verbatimModuleSyntax` 要求纯类型导入必须写成 `import type`（源码中 `types.ts` 的引用已遵循此约定）。

## 风险与边界

- `noUnusedLocals/noUnusedParameters` 打开后，任何遗留变量都会让 `build` 直接失败，属于最常触发的中断点。
- `allowImportingTsExtensions` 依赖 `noEmit`，若将来改成产出 JS 需同步调整。
- `strict` 下 `noUncheckedIndexedAccess` 未启用，数组越界访问（如 `KnowledgePanel` 的 `item.sources[0]`）不会被类型系统提示。
