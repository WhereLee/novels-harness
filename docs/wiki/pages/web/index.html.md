# web/index.html

- sha256: 985671770e29ce2f29819fec4efb3cd9c1d403842b11030f50f891f452e00365
- category: code
- loc: 18
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

Vite 的 HTML 入口与宿主文档：声明中文语言、视口与主题色、站点描述与标题，提供 React 挂载点 `#root` 并加载 `/src/main.tsx`。

## 关键实现

- 文档头（L2-L13）：`lang="zh-CN"`、UTF-8、`viewport` 自适应、`theme-color: #f5f0e6`、`rel="icon"` 使用相对路径 `./favicon.svg`（L7）、`description` 文案为"上传一本小说，和读过它的书友 agent 聊人物、情节和判断。"（L8-L11）、标题 `书房 · Book Friend`（L12）。
- 主体（L14-L17）：仅一个 `<div id="root">` 与 `<script type="module" src="/src/main.tsx">`。

## 依赖与契约

脚本路径 `/src/main.tsx` 为 Vite 约定的源码入口，`main.tsx` 通过 `getElementById("root")!` 依赖本文件的挂载点（main.tsx L6）。`favicon.svg` 使用相对路径，与 `vite.config.ts` 的 `base` 配置兼容子路径部署；`theme-color` 与样式表中的 `--paper` 需人为保持一致。

## 风险与边界

- `theme-color` 为 `#f5f0e6`（L6），而 `styles.css` 中 `--paper` 是 `#f6f1e7`（styles.css L3），两者不一致，移动端浏览器栏与页面底色会出现轻微色差。
- 无 `<noscript>` 兜底，脚本失败时页面为空白。
- `favicon.svg` 按清单规则被归入二进制/静态资源排除类，未纳入本 wiki 覆盖范围，此处无法验证其内容。
