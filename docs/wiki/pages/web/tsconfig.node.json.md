# web/tsconfig.node.json

- sha256: 2fba2f25e1859f193b54edef5d2d2cd08cae2a37fab64c08699f6f8672bea2cc
- category: config
- loc: 16
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

Node 侧（仅构建配置文件）的 TypeScript 编译配置，用于对 `vite.config.ts` 做类型检查，与浏览器侧配置分离。

## 关键实现

- 增量缓存（L3）：`tsBuildInfoFile` 指向 `./node_modules/.tmp/tsconfig.node.tsbuildinfo`。
- 目标与库（L4-L5）：`target: ES2023`、`lib: ["ES2023"]`，不含 DOM。
- 模块（L6-L9）：`module: ESNext`、`moduleResolution: Bundler`、`allowImportingTsExtensions`、`verbatimModuleSyntax`、`moduleDetection: force`。
- 输出与严格性（L11-L13）：`noEmit: true`、`strict: true`；未开启 `noUnusedLocals` 等 app 侧额外规则。
- 范围（L15）：`include: ["vite.config.ts"]`，只覆盖这一个文件。

## 依赖与契约

由 `web/tsconfig.json` 的 `references` 引用（L4-L6）。因为未声明 `types: ["node"]` 且未引入 `@types/node`，`vite.config.ts` 只能通过 `globalThis` 断言访问 `process.env`（见该文件 L4-L9）。

## 风险与边界

- 缺少 Node 类型声明，配置文件中任何直接使用 `process`、`__dirname`、`path` 的写法都会类型报错。
- 库集合排除 DOM，若未来在配置里引用浏览器全局需显式加忽略或断言语义。
- 未发现此文件内的其他风险；改动 `vite.config.ts` 之外的文件不会进入本配置的检查范围。
