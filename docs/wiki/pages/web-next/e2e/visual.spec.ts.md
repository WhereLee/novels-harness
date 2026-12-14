# web-next/e2e/visual.spec.ts
- sha256: 805e5d1f08609a0736b3c7334fa6fedb6cd58227806ae48304504f78e821bc09
- category: code
- loc: 31
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书房首页的视觉回归用例：在 390、768、1440 三种宽度下对整页截图做像素比对，并屏蔽易变内容。

## 关键实现
- 错误收集（L4-L8）：`pageerror` 与 `console` 的 error 级消息入数组，末尾断言为空。
- 首屏前置（L10-L13）：`goto("/")` 后断言一级标题可见、`.book-row` 首个可见，确保截图不是空壳。
- 遮罩定义（L14-L17）：`mask` 覆盖 `.book-row` 与 `.shelf-count`，即书籍行与统计数字不参与像素比较。
- 三档循环（L18-L28）：逐档设置视口 1440x900 高、重新 goto、等待书行可见后 `toHaveScreenshot("library-<width>.png", { fullPage, mask, maskColor: "#f7f1e6", animations: "disabled" })`。
- 收尾（L30）：错误列表必须为空。

## 依赖与契约
- 依赖基线快照文件 `library-390.png`、`library-768.png`、`library-1440.png`（首次运行生成，需入库）。
- 依赖首页存在 `.book-row` 与 `.shelf-count` 结构，以及 `label` 一级标题。
- `maskColor: "#f7f1e6"` 与 `tokens.css` 的 `--paper #f4efe6` 不同值，遮罩色为独立常量。
- `animations: "disabled"` 依赖 Playwright 的动画冻结；`base.css` 的减弱动效规则不参与本用例（此处未模拟 reducedMotion）。

## 风险与边界
- 快照对不同平台的字体渲染敏感，跨机器/CI 易产生像素差异；用例未设置阈值参数（`maxDiffPixels`/`threshold`）。
- 仅遮罩两处内容，若书架数据条目数变化（book-row 被遮罩但其容器高度仍变化），整页高度变化会导致失败。
- 只覆盖首页，阅读器与会话页无视觉基线。
