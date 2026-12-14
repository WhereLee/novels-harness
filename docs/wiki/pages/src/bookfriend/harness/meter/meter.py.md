# src/bookfriend/harness/meter/meter.py
- sha256: 36af393c805a4eb04ab56a32ee1541cd6e5da7820b594023098a7f7bd745cba0
- category: code
- loc: 124
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以持久化的 provider usage 为锚点测量会话 token 用量（启发式表面价格 + 锚点校正）。
- 折叠 surface 事件（append/替换）计算当前表面 token 数与节点明细。
- 结合 request/header 一致性决定锚点是否可用。

## 关键实现
- `_canonical`（L15-L16）：JSON 规范化（排序键、紧凑分隔符）用于 header 相等比较。
- `TokenMeasurement`（L19-L25）：baseline、surface_delta、total、surface_tokens 与价格节点元组。
- `TokenMeter.__init__`（L31-L32）：预计算工具 schema 的 token 估算。
- `measure`（L34-L118）：先单遍扫描事件：request/header 更新 latest_header；assistant/message 的 usage 连同当时的 fold.total 与 header 记为新锚点；compaction/summary 与 compaction/prune 跳过（第二遍再折叠）；surface_op 为 append 时按 seq 记节点并累加 total，其他 op 则移除被 source_event_seqs 遮蔽的节点并按差值修正 total。
- 随后用 `fold_surface(session.events)` 重算得到 current_surface（含压缩遮蔽价），锚点可用性要求 header 参数为空或与锚点 header 规范化相等；usage_total 优先 totalTokens，否则 input+output 相加；若 usage_total 覆盖工具与表面估算则以其为 baseline，否则 baseline=anchor_surface+tool_tokens；total=max(0, baseline+surface_delta)；无锚点时 baseline=current_surface+tool_tokens。
- `estimate_messages`（L120-L121）：委托 estimate_messages 估算给定消息。

## 依赖与契约
- 依赖 `..session.events.derive_event_message`、`..session.session.Session`、`.estimate`（estimate_message/estimate_messages/estimate_tools）与 `.surface_fold`（SurfaceFold/SurfacePriceNode/fold_surface）。
- 事件契约：usage 记录键含 totalTokens/inputTokens/outputTokens；request/header 事件的 data.header 为 dict。
- Node 明细通过 fold.nodes() 对外暴露。

## 风险与边界
- 第一遍扫描结束即被 fold_surface 整体重算覆盖，第一遍的 fold 只用于记录锚点时的 fold.total，两遍口径必须一致才能自洽。
- header 比较用 JSON 规范化，键序无关但任何字段变化都会使锚点失效。
- 若 usage_total 低于工具+表面估算，会退化为纯启发式基线。
