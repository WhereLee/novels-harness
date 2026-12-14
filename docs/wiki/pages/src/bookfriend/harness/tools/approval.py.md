# src/bookfriend/harness/tools/approval.py
- sha256: db088902b7f91bfc19c9026d0dcda4d91ffc70f6d128c3134dee8760c0e4f3c8
- category: code
- loc: 85
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义危险工具调用的审批缝隙：请求、结果、审计与前后置钩子的决策词汇。
- 以 Protocol 描述审批提供者与审计记录者，供 agent 循环与工具流水线注入实现。
- 提供 `PreToolDecision` 的运行时取值校验，把类型错误提前到构造期。

## 关键实现
- `ApprovalOutcome`（L10-L15）：字面量 `allow_once|rejected|cancelled|unavailable`，与 provider 协议拼写一致。
- `ApprovalRequest`（L18-L24）：tool_name、call_id、arguments（Mapping）、可选 reason 与 `CancelToken`。
- `ApprovalDecision`（L27-L36）：持久化审计身份，`request_id`（L35）与 `outcome`（L36）；docstring 说明 outcome 用 DSH 词汇（如 allowed-once），provider 协议仍用本地 `allow_once`（L29-L33）。
- `ApprovalAudit`（L39-L42）：`asked` 返回请求 id（L40），`decided` 落库结果（L42）。
- `PostToolDecision`（L45-L50）：后置钩子可追加 `additional_contexts` 元组与 `concludes_turn` 标志。
- `PreToolDecision`（L53-L70）：kind 为 allow/deny/ask/cancel；`__post_init__` 校验 kind 必须恰为 str 且在集合内（L60-L66），reason/code 要么 None 要么 str（L67-L70）。
- `ApprovalProvider`（L73-L74）：单个 `request(...)` 返回 `ApprovalOutcome`。
- `__all__`（L77-L85）：导出全部七个符号。

## 依赖与契约
- 导入 `CancelToken`（L8），审批等待可被取消；取消态由 `cancelled` 结果表达。
- 下游契约：`agent/loop.py` 以 `ApprovalProvider`、`PreToolDecision`、`PostToolDecision` 作为构造参数与钩子类型（L48-L50、L116-L118）；`tools/pipeline.py` 同样使用三者与 `ApprovalAudit`（L14-L18、L161）。
- 审计回调形态为 `asked() -> request_id` 再 `decided(request_id, outcome)`，两步分离以便先落"已询问"再落结果。
- `PostToolDecision.additional_contexts` 以普通 dict 承载，未定义字段模式。

## 风险与边界
- `PreToolDecision.kind` 标注为 Literal，但校验抛的是 `ValueError` 而非 TypeError，调用方按异常类型分支时需注意（L59-L66）。
- `ApprovalDecision` 与 `ApprovalOutcome` 词汇不一致（DSH 的 allowed-once 对本地 allow_once），转换责任落在实现方，本文件不做映射。
- `ApprovalRequest.arguments` 为只读 dataclass 中的可变 Mapping 引用，未做快照或深拷贝。
- 本文件只是声明层，无默认实现；未发现其他显式风险。
