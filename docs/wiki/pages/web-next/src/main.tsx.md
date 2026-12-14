# web-next/src/main.tsx
- sha256: b16a261c8d5d2339597b14383550164998dafa39156417fa595b99de42baff45
- category: code
- loc: 29
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
前端应用引导入口：创建 QueryClient、按 Provider → Router → ErrorBoundary → App 的顺序挂载 React 树，并注入全局样式。

## 关键实现
- 导入（L1-L7）：`StrictMode`、`createRoot`、`QueryClient/QueryClientProvider`、`BrowserRouter`、`App`、`ErrorBoundary`、`./styles/index.css`。
- `queryClient`（L9-L17）：`staleTime: 15_000`、`retry: 1`、`refetchOnWindowFocus: false` 作为全部查询的默认策略。
- 挂载（L19-L29）：`createRoot(document.getElementById("root")!)`，树顺序为 `StrictMode > QueryClientProvider > BrowserRouter > ErrorBoundary > App`。
- StrictMode（L20）：开发期双调用渲染与 effect，`useSessionRuntime` 的 connect/dispose 需可重入。

## 依赖与契约
- 依赖 `index.html` L15 的 `#root` 节点，此处用非空断言，无运行期兜底。
- `BrowserRouter` 位于 `ErrorBoundary` 之外层，因此路由层错误由 ErrorBoundary 捕获，但 Provider 层错误不被捕获。
- 全局查询默认 `retry: 1`，单查询可覆盖（如 `ModelPicker.tsx` L12-L16 设置 `staleTime: 60_000`）。
- 与 `e2e/reader.spec.ts` 的 SPA 行为相关：BrowserRouter 需要服务端对所有前端路由返回同一 HTML。

## 风险与边界
- ErrorBoundary 在 `BrowserRouter` 之内还是之外的顺序决定了边界覆盖范围：此处 Router 在外，故边界不覆盖路由自身抛错。
- `refetchOnWindowFocus: false` 全局关闭，页面切回不会自动刷新，数据新鲜度依赖 `staleTime` 与手动失效。
- 无 SSR 或首屏水合逻辑，首帧完全依赖客户端 JS 执行。
