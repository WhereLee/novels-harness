# web/src/main.tsx

- sha256: ccbefe7be6c69706a1bb01c4c3f20492eb002435af6ba7e5a6d45f7c6aa3a140
- category: code
- loc: 10
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

浏览器入口：把全局样式挂进模块图，在 `#root` 上创建 React 19 根并渲染 `App`，外层包 `StrictMode`。

## 关键实现

- 导入（L1-L4）：`StrictMode`、`createRoot`、`App` 与全局 `./styles.css`（样式只有这一处入口）。
- 挂载（L6-L10）：`document.getElementById("root")!` 配合非空断言直接 `createRoot`，随后 `render(<StrictMode><App /></StrictMode>)`。

## 依赖与契约

依赖 `react`、`react-dom/client`、`./App`、`./styles.css`；宿主 DOM 契约是 `web/index.html` 中的 `<div id="root">` 与指向 `/src/main.tsx` 的 module 脚本（index.html L15-L16）。

## 风险与边界

- `getElementById("root")!` 用非空断言跳过判空（L6），若 HTML 模板改动导致容器缺失，会在启动时抛运行时错误而非给出可读信息。
- 开发模式下 `StrictMode` 会双跑 effect，`App` 的首次书单/健康请求与 `ChatView` 的会话装载会各执行两次，仅靠各处的 `cancelled` 标记与代次守卫兜底。
- 未挂载 ErrorBoundary，任一子树渲染异常会导致整页空白；未发现显式风险以外的其他处理。
