# src/bookfriend/harness/tools/batch.py
- sha256: 15c783e12bc5675d1514c6e04a69698df2c51c331bd5739059e36983ce45fa82
- category: code
- loc: 184
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现有序、带屏障（barrier）语义的工具调用批量执行。
- 将连续的 parallel 调用并发派发，exclusive 或屏障候选调用单独串行执行。
- 汇总结果、附加上下文、是否含结束回合的调用与取消状态。

## 关键实现
- `ToolBatchResult`（L15-L26）：冻结结果容器，results/additional_contexts 在 post_init 中转 tuple。
- `execute_tool_batch`（L29-L181）：校验 max_parallel 为正整数；`start`/`settle` 包装回调（L46-L53）。
- 取消处理（L58-L68）：已取消时为剩余调用发出 abort_before_dispatch 结果；对已预取并写过 tool/call 的屏障候选不重复 start，只置 aborted。
- 准备阶段（L69-L85）：优先消费上一轮 pending 候选；prepare 抛异常转 internal_failure 并前进。
- 独占路径（L86-L102）：execution_mode 为 exclusive 时先执行 before_dispatch 检查点，再串行 dispatch；异常统一转 internal_failure。
- 并行填充（L104-L128）：最多 max_parallel 槽位；进池前用 execution_mode_for 预分类，非 parallel 立即停止；候选在准备后若变为非 parallel 则记为 pending 屏障候选；取消时停止填充。
- 派发与收集（L130-L169）：先对全部 PreparedToolCall 执行 before_dispatch，失败者就地替换为失败结果；其余用 ThreadPoolExecutor（线程名前缀 harness-tool-batch）并发 dispatch，future.result 异常转 internal_failure；按槽位顺序 settle 保证有序。
- 汇总（L171-L181）：aborted 亦在结束时复查 cancel；additional_contexts 平铺；concluded 取任一结果 concludes_turn。

## 依赖与契约
- 依赖 `..llm.cancel.CancelToken`、`..llm.types.ToolCallBlock`、`.pipeline`（PreparedToolCall/ToolPipeline）与 `.types.ToolResult`。
- 契约：pipeline.prepare 可返回 PreparedToolCall 或直接返回 ToolResult；结果顺序与输入顺序一致。

## 风险与边界
- 线程池按当前派发数量临时创建，每批一个池，频繁调用有线程创建开销。
- 卷积较多 assert（L158/L167），在带 -O 运行时会被移除，异常槽位可能暴露为 KeyError。
- 未发现其他显式风险。
