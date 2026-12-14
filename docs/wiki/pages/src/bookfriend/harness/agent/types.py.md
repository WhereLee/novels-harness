# src/bookfriend/harness/agent/types.py
- sha256: 16566555f7aeaa8d54b94aa34148dc88daa31e714d034d0b59b397c32dfa16ce
- category: code
- loc: 135
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 agent 驱动器的类型词汇：状态、取消原因、运行选项、阶段（idle/maintenance/running）与前置步骤决策。
- 对 AgentOptions 与取消原因做构造期校验。
- 提供 call_controls 与 to_record 等序列化视图。

## 关键实现
- `AgentStatus`（L11）：idle/running。
- `AgentCancelCause`（L14-L31）：kind 限定 user/parent/hook/disposed；hook 必须带 reason；reason 须为 str；to_record 输出 kind 与可选 reason。
- `AgentOptions`（L34-L87）：provider/model 必填非空；turn 时间与 token 预算须为正；max_parallel_tools 须为正整数且非 bool（默认 10）；route_plan 须为 RoutePlan 或 None；tool_filter 须为非空字符串元组；subagent_depth 须为非负整数。
- `call_controls`（L81-L87）：导出 reasoning_effort、temperature、max_tokens、stop 四项调用控制。
- 阶段类型：`IdlePhase`（L90-L92）、`MaintenancePhase`（L95-L99）、`RunningPhase`（L102-L107），带 wake_requested 标记；`Phase` 联合（L110）。
- `phase_status`（L113-L114）：仅 RunningPhase 视为 running。
- `PreStepDecision`（L117-L122）：kind 为 enter/reject，enter 可携带注入的 messages 元组。

## 依赖与契约
- 依赖 `..llm.cancel.CancelToken` 与 `..llm.fallback.RoutePlan`。
- 契约：AgentOptions 为 frozen，可安全在并发阶段间共享；MaintenancePhase/RunningPhase 各持有自己的取消令牌。
- `__all__`（L125-L135）导出全部符号。

## 风险与边界
- call_controls 返回内部 stop 元组引用（本身不可变）。
- PreStepDecision.messages 为可变 dict 元组，未做深拷贝。
- tool_filter 允许重复项，本文件不做去重校验。
