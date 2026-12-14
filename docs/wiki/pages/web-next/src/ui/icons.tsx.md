# web-next/src/ui/icons.tsx
- sha256: 3a1410801f4b094eb4917c26ae2e213e34e20fafbabbbe0a78764a4db64fef30
- category: code
- loc: 82
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
手写 SVG 图标集：以统一基准属性渲染线性图标，供按钮与状态标签使用，避免引入图标库。

## 关键实现
- `base(props)`（L5-L18）：返回 `width/height 18`、`viewBox "0 0 24 24"`、`fill none`、`stroke currentColor`、`strokeWidth 1.7`、圆头圆角的公共属性，`aria-hidden: true` 且允许 `...props` 覆盖。
- 图标（L20-L82）：`MenuIcon`（三条横线）、`ArrowLeftIcon`（左箭头）、`PlusIcon`（加号）、`SendIcon`（上箭头）、`StopIcon`（空心方块）、`CloseIcon`（叉）、`ArrowUpRightIcon`（右上箭头）、`QuoteIcon`（左右引号，基准尺寸改为 14）。
- 覆盖优先级（L16-L17）：`...props` 在最后展开，调用点可改尺寸，如 `Composer.tsx` L69 用 `width={15} height={15}`、L78 用 17。

## 依赖与契约
- 依赖 React 的 `SVGProps<SVGSVGElement>` 类型，组件为纯函数、无状态。
- 调用方：`Composer.tsx`（`SendIcon/StopIcon`）、`MessageRow.tsx`（`QuoteIcon`）、`SessionSidebar.tsx`（`PlusIcon`）、`CitationDrawer.tsx` 与 `Modal.tsx`（`CloseIcon`）。
- 因 `aria-hidden: true`，图标的可访问名必须由父级按钮的 `aria-label` 提供，构成隐式契约。

## 风险与边界
- 全部图标硬编码 `aria-hidden`，若某处需要独立语义（例如只含图标的可聚焦元素）需在调用点显式覆盖。
- 无 `title` 元素与 `<symbol>` 复用，路径数据重复出现在各函数中，体积随图标数线性增长。
- `QuoteIcon` 在 `base()` 内先合并尺寸再展开 `props`，其默认 14 只是基准覆盖，调用点仍可改回 18，存在尺寸口径不一致的可能。
