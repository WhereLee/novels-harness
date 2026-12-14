# web-next/src/features/models/ModelPicker.tsx
- sha256: c7512d7a6dab110aa44341dc58376517092504864fad4ef17ed3f0073049f529
- category: code
- loc: 61
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
模型选择下拉：加载可用模型列表，展示当前模型，切换时提交变更并用返回状态覆盖缓存，失败时在控件下方显示错误。

## 关键实现
- 查询（L12-L16）：`useQuery({ queryKey: ["models"], queryFn: listModels, staleTime: 60_000 })`。
- 切换（L17-L26）：`useMutation` 调 `selectModel(alias)`；成功清空错误并 `setQueryData(["models"], data)`；失败把异常转成字符串错误或「切换失败了。」。
- 空态（L28-L29）：无数据时直接返回 `null`，不渲染骨架或占位。
- 控件（L33-L53）：`<label class="model-picker">` 包 `<span>` 与 `select.model-select`，`aria-label="切换模型"`，`value={data.current}`，`disabled` 取 `disabled || switching.isPending`；`title` 在错误时显示错误文案，否则「下一轮对话起使用所选模型」。
- 选项（L43-L52）：按 `data.models` 渲染，`value=alias`，`disabled={!available}`，未配置的模型名后追加「（未配置）」。
- 错误提示（L54-L58）：`role="status"` 的错误行。

## 依赖与契约
- 依赖 `@tanstack/react-query` 的缓存键 `["models"]`，其它位置若复用同键须保持形状一致。
- 依赖 `modelsApi` 的 `ModelsState` 形状，`select` 的受控值来自服务端返回的 `current`。
- 与 `e2e/model-switch.spec.ts` 的契约：`combobox[name=切换模型]`、`selectOption(alias)`、POST body `{ alias }`。

## 风险与边界
- 控件值完全由服务端 `current` 驱动：切换进行中 `value` 仍为旧值，乐观更新缺失，弱网下表现为「选了没变」。
- 无数据时返回 `null`，页面布局会因加载完成而跳动；查询失败时错误不展示（`modelsQuery.error` 未被读取）。
- `title` 同时承担错误展示，鼠标悬停提示与错误语义混用；错误仅呈现一行，无重试入口。
