# web-next/src/styles/tokens.css
- sha256: d3ce51352269d182b6e3820b18a28fb226bd6d1d461553c1225ddaf2067cba7d
- category: code
- loc: 60
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
以 `:root` 自定义属性集中定义整套设计令牌：纸质暖色配色、中文字体栈、字号/间距刻度、圆角、阴影、动效时长与关键布局宽度。

## 关键实现
- `color-scheme: light`（L2）：锁定浅色方案，浏览器原生控件不随系统深色模式反转。
- 配色（L4-L15）：`--paper #f4efe6` 作背景、`--surface/--surface-raised` 作卡片层、`--ink/--ink-soft/--muted/--faint` 四级文字、`--line/--line-soft` 分隔线、`--accent #9b3f2c` 赭红强调与 `--accent-soft` 选中底色。
- 字体（L17-L22）：`--font-reading` 为思源/Noto 衬线中文栈，`--font-ui` 为无衬线 UI 栈；`base.css` L45 取 `--font-ui`。
- 字号（L24-L30）：`--text-xs 12px` 到 `--text-2xl 42px` 共 7 档。
- 间距（L32-L40）：`--space-1 4px` 起倍增到 `--space-9 96px`。
- 圆角与阴影（L42-L48）：`--radius-sm/md/lg/pill`，`--shadow-soft` 与 `--shadow-drawer` 两级投影。
- 动效（L50-L53）：`--motion-fast 120ms`、`--motion-base 180ms`、`--motion-slow 260ms`，`--ease-out` 统一缓动。
- 布局宽度（L55-L59）：正文 720px、输入区 760px、外壳 1240px、侧栏 284px、顶栏 64px。

## 依赖与契约
- 必须在 `index.css` L1 首个导入；`base.css` 消费 `--paper/--ink/--font-ui/--text-base/--line/--muted/--accent/--accent-soft`。
- `index.html` L6 的 `theme-color` 手工写成 `#f4efe6`，与 `--paper` 重复但并非变量引用。

## 风险与边界
- 令牌值存在重复表达：`theme-color` 与 `--paper` 需人工同步，改色时易遗漏。
- 只定义浅色令牌，无 `prefers-color-scheme: dark` 覆盖，深色模式无支持。
- `--muted #6f6455` 与 `--faint #756957` 明度接近，二者语义差异在令牌层不可辨，具体对比度未做断言。
