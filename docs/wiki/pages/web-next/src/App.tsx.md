# web-next/src/App.tsx
- sha256: 0d512131247bfcff42661cb6d0cb86078375b0c2c2e9f99c516064c208ca914c
- category: code
- loc: 57
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
应用路由表与页面级懒加载外壳：三个路由页面按需加载，加载期间显示书房风格占位，未命中路径显示 404 文案。

## 关键实现
- 懒加载声明（L4-L18）：`LibraryPage`、`HarnessBookPage`、`HarnessChatPage` 各自 `lazy(() => import(...).then(m => ({ default: m.X })))`，把具名导出适配为 default。
- `LoadingPage`（L20-L27）：`<main class="page">` 内显示「书房 / 正在打开…」，作为 `Suspense` fallback。
- `NotFound`（L29-L40）：kicker 为 `404`，标题「这一页不在书房里。」，并提供指向 `/` 的「回书房」链接。
- `App`（L42-L57）：外层 `<Suspense fallback={<LoadingPage />}>` 包裹 `<Routes>`；路由为 `/`、`/books/:bookId`、`/books/:bookId/sessions/:sessionId`（后两者均渲染 `HarnessBookPage`）、`/harness/:sessionId`、以及 `path="*"`。
- 路由层次（L46-L53）：`/` 指向书房，`/harness/:sessionId` 指向独立运行台页，`*` 兜底 404。

## 依赖与契约
- 依赖 `react-router-dom` 的 `Route/Routes`，且运行于 `main.tsx` L22 的 `BrowserRouter` 之内。
- 依赖三个页面模块导出同名具名组件：`LibraryPage`、`HarnessBookPage`、`HarnessChatPage`。
- 与 e2e 的导航契约：`reader.spec.ts` 访问 `/` 与 `picked.url`，`model-switch.spec.ts` 同样经 `pickSession` 拿到的 URL 进入会话页。

## 风险与边界
- `LoadingPage` 与 `NotFound` 复用 `page`/`library-kicker`/`library-title` 等书房样式类，若样式重构将同时影响占位与 404 页。
- 404 的「回书房」用原生 `<a href="/">` 而非路由 Link，会触发整页刷新。
- 三条路由的懒加载无错误边界包裹（仅有全局 `ErrorBoundary`），chunk 加载失败将落到全局错误页；源码中未见重试逻辑。
