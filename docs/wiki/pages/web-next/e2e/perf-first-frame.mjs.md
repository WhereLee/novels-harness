# web-next/e2e/perf-first-frame.mjs
- sha256: cebd15de65a85d56d0ea5cce394cdd6263d0400f70b7aff549bcef7ee9d5d981
- category: code
- loc: 25
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
独立的性能打点脚本（非 Playwright 测试用例）：用 Chromium 打开指定路径，测量从导航开始到输入框可见的毫秒数，并以 JSON 输出。

## 关键实现
- 参数解析（L3-L7）：`base`、`path`、可选 `channel`；缺参时打印用法并以退出码 2 退出。
- 启动浏览器（L8-L11）：`chromium.launch({ channel: channel || "chrome", headless: true })`。
- 页面与计时（L12-L18）：视口 1440x900、`locale: "zh-CN"`，`started = Date.now()` 后 `goto(base + path, { waitUntil: "domcontentloaded" })`。
- 可见性门槛（L19-L21）：等待 `textbox[name=输入问题]` 可见，超时 15s，即把「输入框可交互」作为首帧完成标志。
- 输出与清理（L22-L24）：打印 `{"ms": ...}` 并在 `finally` 中关闭浏览器。

## 依赖与契约
- 依赖 `playwright` 包在运行时可直接 `import { chromium }`；该包经 `@playwright/test` 间接提供，未在 devDependencies 显式列出（源码层面未见直接声明）。
- 依赖被测页面存在可访问名「输入问题」的输入框，与实际阅读器 Composer 的 `aria-label` 一致。
- 顶层 `await` 要求 Node 支持 ESM 模块顶层 await（`package.json` 已声明 `"type": "module"`）。

## 风险与边界
- 只做单次采样，无预热与重复取中位数，数值受冷启动与网络抖动影响。
- `waitUntil: "domcontentloaded"` 只保证 DOM 就绪，真正指标混入了后续 JS 渲染时间，含义是「到可交互」而非「首帧绘制」。
- 脚本不是 Playwright 用例，`vite.config.ts` 的 vitest 排除规则与 `test:e2e` 均不覆盖它，仓库内未见调用方。
