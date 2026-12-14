# web-next/src/ui/Modal.tsx
- sha256: 15c32fb9b38c19af5f1515cc97432d2be81e37b5a42196814081a527337d083d
- category: code
- loc: 41
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
基于 Radix Dialog 的通用模态框封装：统一遮罩、内容容器、标题、可选描述、右上角关闭按钮与自定义内容插槽。

## 关键实现
- 依赖导入（L1-L3）：`@radix-ui/react-dialog` 全量命名空间、`ReactNode`、`CloseIcon`。
- `Props`（L5-L12）：`open`、`onOpenChange`、`title`、`description?`、`children`、`className?`。
- 结构（L22-L40）：`Dialog.Root` 由受控 `open` 驱动，`Dialog.Portal` 内依次渲染 `Overlay.dialog-overlay`、`Content.dialog-content modal {className}`、`Title.drawer-title`、条件渲染的 `Description.library-upload-copy`，最后是 `Close.icon-button.dialog-close`（`aria-label="关闭"`）。
- 描述省略策略（L28-L32）：仅当传入 `description` 时渲染 `Dialog.Description`，否则 Radix 缺少描述会有无障碍告警（源码未做补偿）。

## 依赖与契约
- 受控组件契约：开合状态完全由父组件 `open` + `onOpenChange` 承担，Modal 自身不持有状态。
- 与 `CitationDrawer.tsx` 复用同一 `@radix-ui/react-dialog` 与 `dialog-overlay`/`dialog-content` 类名，样式由 `citations.css` 一类的文件统一承担（该文件不在本批次）。
- `e2e/reader.spec.ts` 依赖 `getByRole("dialog")` 定位弹窗，Radix 提供该角色。

## 风险与边界
- `className` 直接拼接到内容容器，`modal` 为固定基类，外部只能追加无法移除。
- 未透传 `onEscapeKeyDown`、`onPointerDownOutside` 等行为钩子，关闭行为全部取 Radix 默认。
- 无 `aria-describedby` 兜底：未传 `description` 时无障碍描述缺失，源码中未见 `VisuallyHidden` 补偿。
