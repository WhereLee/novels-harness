# web-next/src/styles/base.css
- sha256: a296c7d42818b1b19ef3125491c3caecedc5e8b26277850e41a2ef4649773389
- category: code
- loc: 132
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
全局重置与基础排版层：盒模型、滚动条外观、页面底色与字体、表单控件继承、焦点可见性、选区色、标题与列表归零、无障碍隐藏类、减弱动效策略。

## 关键实现
- `*` 选择器（L1-L5）：统一 `box-sizing: border-box`，并设置 `scrollbar-width/color` 供 Firefox 使用。
- `::-webkit-scrollbar*`（L7-L33）：12px 细滚动条，滑块用 `--line` 作底色、3px 透明边框加 `background-clip: padding-box` 形成内缩，hover 切 `--muted`，隐藏按钮与角落。
- `html, body, #root`（L35-L39）：`min-height: 100%` 保证全屏底色。
- `body`（L41-L50）：`margin: 0`，背景 `--paper`、前景 `--ink`、字体 `--font-ui`、字号 `--text-base`，并开启抗锯齿与 `optimizeLegibility`。
- 表单与按钮（L52-L66）：`font: inherit` 打通继承；`button` 手型光标，`:disabled` 降到 `opacity: 0.52`。
- 焦点环（L68-L75）：`button/a/[role=button]/input/textarea` 的 `:focus-visible` 统一 2px `--accent` 外描边、偏移 2px。
- 文本层（L77-L104）：链接继承色且去下划线，`::selection` 用 `--accent-soft`，`h1-h3/p` 与 `ul/ol` 外边距归零（列表去符号），`pre` 预换行并断词。
- `img, svg`（L106-L109）：`display: block` 消除行内基线间隙。
- `.sr-only`（L111-L121）：1px 剪裁式屏读文本。
- `prefers-reduced-motion`（L123-L132）：动画/过渡压缩到 1ms 且迭代 1 次，`scroll-behavior: auto`。

## 依赖与契约
- 消费 `tokens.css` 的 `--line/--muted/--paper/--ink/--font-ui/--text-base/--accent/--accent-soft`。
- `e2e/reader.spec.ts` L219-L240 断言减弱动效下 `animationDuration/transitionDuration` 为 `0.001s`、迭代为 `1`，即本文件 L123-L132 的外部行为契约。
- 全局清零 `ul/ol` 列表样式与 `h1-h3/p` 外边距，所有业务样式必须自行补足间距。

## 风险与边界
- 滚动条规则同时使用标准属性与 `::-webkit-*`，两套并存；`::-webkit-scrollbar-thumb` 的 `border` 颜色透明依赖 `background-clip`，在部分浏览器下可能表现为细缝。
- `.sr-only` 使用 `clip: rect(...)` 旧语法，未配 `clip-path` 回退。
- 全局 `button { cursor: pointer }` 与 `:disabled` 降透明会影响所有按钮，业务层若要改禁用态表现需显式覆盖。
