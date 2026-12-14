# src/bookfriend/harness/llm/cancel.py
- sha256: a321464bb32014b35d275ab54dc9e78c4082a0fce2498378ecb4d0f9dd96a180
- category: code
- loc: 194
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供线程安全、幂等的取消令牌（CancelToken）与空闲超时看门狗（IdleWatchdog）。
- 支持取消原因枚举、回调注册/注销、令牌组合与截止时间自动取消。
- 为 LLM 调用层提供协作式取消原语。

## 关键实现
- `CancelReason`（L15-L19）：USER/DEADLINE/IDLE_TIMEOUT/DISPOSED 四种原因。
- `CancelToken.cancel`（L40-L53）：RLock 下首次设置原因与事件，取出并清空回调；逐个执行回调并吞掉异常，注释强调单个坏观察者不得破坏取消。
- `add_callback`（L55-L69）：若已取消则立即执行回调，否则登记；返回移除函数。`raise_if_cancelled`（L78-L80）抛 ABORTED 的 LlmError；`wait`（L82-L85）带超时等待并返回是否已取消。
- `combine`（L87-L109）：任一源令牌取消即以其原因取消组合令牌并移除全部回调；源已取消时立即返回组合令牌。
- `deadline`（L111-L126）：seconds<=0 立即取消；否则用 daemon 的 threading.Timer 定时取消，timer 挂在 `_timer` 私有属性。
- `dispose`（L128-L132）：取消定时器并以 DISPOSED 原因取消。
- `IdleWatchdog`（L135-L191）：独立守护线程轮询 `_activity` 事件；`pulse` 刷新活动；超时后置 `_timed_out` 并以 IDLE_TIMEOUT 取消自有 token；父令牌取消时通过回调触发 close；close 停止线程、注销父回调并以 DISPOSED 取消 token，join 最多 1 秒。

## 依赖与契约
- 依赖 threading、time、enum 与 `.errors` 的 ABORTED/LlmError。
- 契约：取消令牌被取消后所有后续 add_callback 立即执行；`_run` 中用活动事件与单调时钟双重检查避免漏脉冲。

## 风险与边界
- `deadline` 的动态属性 `_timer` 未在 `__init__` 声明，仅有 `# type: ignore` 注释，读取方需用 getattr 防御。
- IdleWatchdog 每实例一个守护线程，频繁创建会产生线程开销；close 的 join 超时 1 秒后线程可能仍在运行。
- 回调异常被静默吞掉，取消链路中的错误不可观测。
