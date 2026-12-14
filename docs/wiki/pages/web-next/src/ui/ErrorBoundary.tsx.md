# web-next/src/ui/ErrorBoundary.tsx
- sha256: ad0fa8fdbdc68b61e9855657228be6b157fd8c31909f8b778b49b97d8ff68177
- category: code
- loc: 36
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
类组件形式的全局渲染错误边界：捕获子树渲染异常，记录组件栈到控制台，并把整页替换为可刷新的错误提示。

## 关键实现
- 类型（L3-L4）：`Props = { children: ReactNode }`，`State = { error: Error | null }`。
- 初始状态（L7）：`{ error: null }`。
- `getDerivedStateFromError`（L9-L11）：把抛出的 `Error` 写入 state，触发重渲染。
- `componentDidCatch`（L13-L15）：`console.error("ui error", error, info.componentStack)`，仅日志，无上报通道。
- `render`（L17-L35）：无错误时透传 `children`；有错误时输出 `<main role="alert">`，含英文 kicker「Something went wrong」、标题「页面出了点问题。」、错误 message（空则「刷新一下再试。」）与「刷新页面」按钮，按钮执行 `window.location.reload()`。

## 依赖与契约
- 由 `main.tsx` L23-L25 包裹 `<App />`，位置在 `BrowserRouter` 之内、页面之外，故只覆盖页面级渲染错误。
- 依赖 `base.css`/书房样式类 `page`、`library-kicker`、`library-title`、`library-lede`、`primary-button`。
- 错误内容来自 `Error.message` 原文，可能包含技术细节。

## 风险与边界
- 无重置状态入口，只能整页刷新恢复；错误态一旦进入即无法在应用内返回。
- 直接把 `error.message` 呈现给用户，可能泄露内部信息或显示英文原文。
- 不使用 `componentDidCatch` 之外的遥测手段，线上错误仅停留在浏览器控制台；异步/事件处理器中的异常不被 React 边界捕获。
