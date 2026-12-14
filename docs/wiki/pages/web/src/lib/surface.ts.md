# web/src/lib/surface.ts

- sha256: be9cce93b54ae84fb11ef3bad11c1be22070e0a3aeaa0bd882a0e12b82deffd5
- category: code
- loc: 12
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

定义并解析界面"表面"模式：默认 `reader`（产品阅读面），只有显式带 `?lab=1` 才切到 `lab`（内部知识/评测工具面），以避免实验能力泄漏到普通阅读会话。

## 关键实现

- 类型（L1）：`SurfaceMode = "reader" | "lab"`。
- `readSurfaceMode`（L8-L12）：优先用传入的 `search` 字符串，否则在非 SSR 环境读 `window.location.search`（L10 做 `typeof window` 判空）；用 `URLSearchParams(query).get("lab") === "1"` 判定，其余一律回落 `reader`。
- 设计说明写在注释中（L3-L7）：lab 为 opt-in。

## 依赖与契约

无 import，仅依赖浏览器全局 `window`、`URLSearchParams`。调用方是 `App.tsx`（L6、L14），解析结果以 `labMode` 布尔透传给 `ChatView`，进而控制知识库面板、上下文档位与过程面板的详略。

## 风险与边界

- 该开关纯前端、无任何服务端校验：任何访问者手工加 `?lab=1` 即可打开知识库与上下文面板，注释宣称的"不泄漏"只在这层可见性上成立。
- 只在 `App` 挂载时读取一次（App.tsx L14），不监听 `popstate`，因此同一页面内改查询串不会切换模式。
- 只认字面值 `"1"`，`?lab=true` 等其他写法会静默回落 reader。
