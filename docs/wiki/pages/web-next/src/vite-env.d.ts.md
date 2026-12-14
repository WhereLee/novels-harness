# web-next/src/vite-env.d.ts
- sha256: 424faf9241dd699dda995b367ed36665732da1e6ec1f33b2fd40394488ecac92
- category: code
- loc: 1
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
唯一一行三斜线引用声明，把 Vite 客户端类型（含 `import.meta.env`）注入 TypeScript 编译上下文。

## 关键实现
- `/// <reference types="vite/client" />`（L1）：仅引用类型包，不产生任何运行时代码；`tsconfig.json` 的 `include: ["src"]` 使其自动被纳入。

## 依赖与契约
- 依赖 devDependencies 中的 `vite`（^6.0.5）提供的 `vite/client` 类型定义。
- 为 `import.meta.env.DEV` 等断言提供类型：`HarnessChatPage.tsx` L53 直接使用 `import.meta.env.DEV` 守卫调试接口，其类型来源即本行。
- 文件为 `.d.ts`，`tsc --noEmit` 阶段只做声明合并，不参与打包。

## 风险与边界
- 未声明项目自定义环境变量（如 `ImportMetaEnv` 扩展）；若新增 `VITE_*` 变量并希望在类型层面校验，需在此扩展，当前源码未发现此类扩展。
- 引用缺失会导致 `import.meta.env` 类型报错，属于隐式编译期契约；运行时行为不受影响。
- `loc` 为 1，页面信息量有限，其余结论均来自本行与其被引用点的交叉阅读。
