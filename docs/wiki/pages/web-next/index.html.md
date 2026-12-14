# web-next/index.html
- sha256: f429f561fa40a91814dc7955e24c183b067fc66cd9f45f382061b899ee376058
- category: code
- loc: 18
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
Vite 单页应用宿主文档：声明语言、字符集、视口、主题色、图标与描述，并提供 `#root` 挂载点与入口脚本。

## 关键实现
- `lang="zh-CN"`（L2）：整页语言声明，影响朗读与浏览器换行策略。
- 元信息（L4-L6）：UTF-8、`width=device-width, initial-scale=1.0` 视口、`theme-color #f4efe6`（与 `tokens.css` 的 `--paper` 同值）。
- `link rel="icon"`（L7）：指向 `/favicon.svg`，`type="image/svg+xml"`。
- `meta name="description"`（L8-L11）：书房产品定位文案。
- `title`（L12）：`书房 · Book Friend`。
- 挂载点与入口（L14-L17）：`<div id="root">` 与 `<script type="module" src="/src/main.tsx">`。

## 依赖与契约
- 依赖 `src/main.tsx` 存在，且 `main.tsx` L19 用 `document.getElementById("root")!` 取同一 id，非空断言即以此节点为前提。
- `/favicon.svg` 由 public 目录或根路径提供（本批次未包含该资源，路径契约来自本行）。
- `theme-color` 决定移动端浏览器工具栏底色，与设计令牌重复维护。

## 风险与边界
- `main.tsx` 对被断言非空的 `#root` 无运行时兜底，若模板与脚本失调将由 `createRoot(null)` 抛错，最终落到 `ErrorBoundary` 之前的白屏。
- 无 CSP、无 `referrer` 策略、无 Open Graph 标签，源码中未发现相关元信息。
- 未内联首屏骨架，首帧内容依赖 React 与路由懒加载完成，首屏性能由 `e2e/perf-first-frame.mjs` 外部测量。
