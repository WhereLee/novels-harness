# src/bookfriend/harness/subagent/types.py
- sha256: 91ef7adcb29db21fb628eb1378c6f6806d70565ed582d7cad5ff46b0bff171de
- category: code
- loc: 137
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义与 DSH 接缝对应的子代理激活契约：容量、结果、运行信息、激活规格与激活回执。
- 提供各记录的 camelCase 序列化方法。
- 在激活规格上做参数校验（标签、provider、prompt 块、投递方式、深度等）。

## 关键实现
- `SubagentStopReason`（L10-L12）：completed/aborted/error/max-tokens/refusal；`SubagentDelivery`（L13）：parent 或 caller。
- `SubagentCapacity.to_record`（L23-L24）：输出 running 与 limit。
- `SubagentResult.to_record`（L36-L45）：output 转 list、stopReason；可选 structured 与 diagnostic。
- `SubagentRunInfo.start_record`（L56-L63）：runId/provider/parentSessionId/id/local。
- `SubagentActivationSpec.__post_init__`（L84-L104）：label 必须为 str；provider 非空 str；prompt 非空 tuple 且元素均为 dict；delivery 必须为 parent/caller；output_schema 若给须为 Mapping；tool_filter 若给须为 tuple；max_depth 若给须为非负 int 且非 bool。
- `SubagentActivation`（L107-L126）：持有 child_id/name/run_id/message_id 与私有 _wait/_dispose 回调（repr=False），`wait(timeout)` 阻塞取结果，`dispose()` 幂等释放；注释声明处置不跨后续 resume。

## 依赖与契约
- 依赖 `..agent.types.AgentOptions`、dataclasses、typing。
- 契约：prompt 采用内容块字典序列；投递目标决定简报交给父会话还是调用方。
- `__all__`（L129-L137）导出全部类型。

## 风险与边界
- `parent`、`signal` 字段为 Any，形态不做校验。
- 校验只检查结构不检查语义（如 output_schema 是否为合法 JSON Schema）。
- 未发现其他显式风险。
