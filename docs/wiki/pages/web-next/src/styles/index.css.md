# web-next/src/styles/index.css
- sha256: 1a84ac2a6480c78abf4f438adfbfdcc0147715f88659568dc4a78fb60736adb3
- category: code
- loc: 6
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
样式入口聚合文件，按固定顺序把六份 CSS 引入单一入口，供 `main.tsx` L7 的 `import "./styles/index.css"` 使用。

## 关键实现
- `@import "./tokens.css"`（L1）：设计变量层，必须最先加载，供后续文件引用 `var(--*)`。
- `@import "./base.css"`（L2）：重置与全局排版、滚动条、焦点样式。
- `@import "./layout.css"`（L3）：页面骨架布局（本批次未包含该文件内容）。
- `@import "./library.css"`（L4）：书房/书架页样式（本批次未包含）。
- `@import "./citations.css"`（L5）：引用抽屉相关样式（本批次未包含）。
- `@import "./harness.css"`（L6）：会话运行台页样式（本批次未包含）。

## 依赖与契约
- 依赖同目录六个 CSS 文件同时存在；任何一处改名即导致构建期解析失败。
- 顺序即层叠优先级：`tokens.css` 的 `:root` 变量需要先于使用者出现，base 的重置需先于各业务样式。
- 由 Vite 的 CSS 处理链内联，最终注入 `index.html` 的 `#root` 页面。

## 风险与边界
- 使用 `@import` 而非 JS 侧多入口导入，级联顺序隐式依赖文件行序，调整顺序可能改变覆盖关系。
- 单文件引入使全部样式进入同一 bundle，未做按路由拆分；对首屏体积的影响取决于各文件体量（本文件未体现）。
- 未发现显式的 media 查询入口或主题切换入口，主题能力完全由 `tokens.css` 的静态变量承担。
