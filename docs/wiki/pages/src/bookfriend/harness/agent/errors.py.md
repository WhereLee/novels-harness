# src/bookfriend/harness/agent/errors.py
- sha256: 7036d800df24b62de86ebe53dee7e27c5daec48d5797f38f23c537df2c9d4420
- category: code
- loc: 46
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 agent 驱动层的异常层级，统一以 `AgentError` 为基类。
- 为取消、句柄销毁、预算耗尽与步骤恢复失败四类情形提供可捕获的具体异常。
- 在异常对象上保留原始原因，便于上层分类处理与日志记录。

## 关键实现
- `AgentError`（L8-L9）：所有驱动失败的基类，无附加字段。
- `AgentCancelled`（L12-L17）：构造时接收 `AgentCancelCause`，消息为 `agent cancelled: {cause.kind}`（L16），并把原因保存在 `self.cause`（L17）。
- `AgentDisposed`（L20-L21）：句柄已释放、不再接受工作。
- `AgentBudgetExceeded`（L24-L25）：命名回合预算耗尽。
- `AgentStepRecoveryError`（L28-L37）：同时携带 `step_error` 与 `recovery_error`（L36-L37），消息拼接两项原因（L32-L35），表达"步骤失败且合成恢复结果也写不进"的双重故障。
- `__all__`（L40-L46）：导出五个异常名。

## 依赖与契约
- 依赖 `AgentCancelCause`（L5，来自 `agent/types.py`），使取消异常与取消原因类型强绑定。
- 使用方：`agent/loop.py` 在驱动中抛出这些异常；`agent/__init__.py` L3-L9 与 L27-L39 再导出。
- 语义契约：`AgentCancelled` 属预期终止路径，`AgentStepRecoveryError` 属不可恢复的一致性故障，二者在捕获时需区分处理。

## 风险与边界
- 所有异常都不带结构化错误码，仅靠类型与消息区分，跨进程边界序列化时信息有限。
- `AgentStepRecoveryError` 保留了两个底层异常引用，若其携带大对象会增加内存驻留时间。
- 未定义超时类异常，超时情形需复用 `AgentCancelled` 或预算异常，本文件未提供明确指引。
