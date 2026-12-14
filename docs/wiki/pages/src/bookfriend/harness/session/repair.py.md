# src/bookfriend/harness/session/repair.py
- sha256: 0547a4a1ce1a7f483a4955978a59be59e8a27f2301587f3ab3882f52a8d40770
- category: code
- loc: 205
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为崩溃或分叉后遗留的“开放回合尾巴”生成确定性的合成收尾事件。
- 追踪已记录但缺少持久化结果的助手工具调用，并为它们补发错误结果。
- 分别支持中断（interrupted）与分叉（forked）两种收尾原因，输出不同的提示文案与 turn/end 原因。

## 关键实现
- `_CLOSER_TEXT`（L15-L39）：按 cause 与是否已记录 tool/call 组合出四段英文提示文本，作为合成错误结果的 content。
- `ToolCallRecovery`（L42-L135）：`observe`（L50-L90）在 turn/start、turn/end、step/end 时清空待定表；从 assistant/message 的 tool-call 块登记 call_id 与 turn/step；tool/call 事件记录 call_seq；只有带 surface_op=append 的 tool/result 且 turn、step 匹配时才移除待定项。
- `results`（L92-L135）：基于最后一个事件构造 seq 递增的 tool/result 事件，started 时用 ToolOutcomeUnknownError/TOOL_OUTCOME_UNKNOWN，否则用 ToolNotStartedError/TOOL_NOT_STARTED，并调用 validate_event 校验。
- `open_turn_closers`（L138-L191）：顺序扫描事件求最后未闭合的 turn 与 step；先追加未匹配工具调用的错误结果，再视情况补 step/end，最后补 turn/end；合成时间戳复用最后真实事件时间；事件流平衡或为空时返回空列表。
- `interrupted_turn_closers`（L194-L195）：以 interrupted 为默认 cause 的便捷封装。

## 依赖与契约
- 依赖 `.events.validate_event` 校验合成事件合法性，依赖 `.types` 的 SessionEvent、SurfaceOp。
- 事件类型契约：turn/start、turn/end、step/start、step/end、assistant/message、tool/call、tool/result；tool/result 需 data.message.toolCallId。
- 通过 `__all__` 导出常量、类型别名与三个收尾入口，供会话加载/恢复流程调用。

## 风险与边界
- 合成事件仅内存构造，本文件不负责持久化，调用方需自行写回。
- `ToolCallRecovery.observe` 依赖 tool/result 的 turn、step 与登记值严格相等才清除，若上游字段缺失会残留待定项并被补发错误结果。
- 未发现其他显式风险。
