# src/bookfriend/harness/projection/registry.py
- sha256: d5189be8dfa18b0f9221e86f7c3fb47aa1f2003fe9a2b6fcbfa05b21e654d1d0
- category: code
- loc: 85
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义投影协议 `ProjectionDefinition`（key/state_version + init/apply/view）。
- 提供 `ProjectionRegistry`：把已注册投影在完整会话日志上做纯折叠，产出各键视图。
- 提供 `default_registry()`：装配会话内核默认的五个投影。

## 关键实现
- `ProjectionDefinition`（L11-L19）：Protocol，仅声明四个成员，`key` 与 `state_version` 为属性（L12-L13）。
- `ProjectionRegistry.__init__`（L29-L30）：可注入初始投影列表，内部复制为 list。
- `projections`（L32-L34）：以元组暴露只读快照，防止外部就地改写。
- `register`（L36-L39）：键重复立即抛 `ValueError`（L37-L38），注册后不可替换。
- `snapshot`（L41-L51）：对每个投影先 `init(header, inherited_event_count)`（L44-L47），再按 `session.events` 顺序逐事件 `apply`（L48-L49），最后 `view` 收进 `values[key]`（L50）。
- `session_view`（L53-L58）：输出 `header.to_record()`、`session.seq` 与全部投影快照三键结构。
- `default_registry`（L61-L78）：函数内延迟导入 definitions，注册 Transcript、SessionList、ActiveTurn、LatestTurn、PendingAsk 五个投影（L70-L78）。
- `__all__`（L81-L85）：导出协议、注册表与默认工厂。

## 依赖与契约
- 依赖 `Session`（L7，读取 `header`、`inherited_event_count`、`events`、`seq`）与 `SessionEvent`/`SessionHeader`（L8）。
- 纯折叠契约：注释明确 V1-01 每次重算快照，缓存属后续优化且不得改变语义（L23-L27）。
- 下游：`api/controller.py` 默认使用 `default_registry()`（L35），`api/contract.py` 用于生成契约夹具（L132）；`subagent/projection.py` 与 `jobs/projection.py` 在其上追加投影。
- 投影键唯一性是注册表的唯一硬约束，键名由各投影类自带。

## 风险与边界
- 每次 `snapshot` 全量重放事件，日志很长时为 O(投影数 × 事件数)；无增量或缓存路径。
- 任一投影的 `apply` 抛异常会使整个快照失败，注册表不做隔离。
- `register` 只比较 `key`，不校验 `state_version` 冲突或协议完整性（鸭子类型）。
