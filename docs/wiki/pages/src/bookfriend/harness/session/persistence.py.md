# src/bookfriend/harness/session/persistence.py
- sha256: 98ab0a3474b7112e4871f6a4ae20981f1fa57dfea164e92e8085ce48ffc2d8ce
- category: code
- loc: 89
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 声明会话持久化与写归属（lease）的接口协议（Protocol）。
- 定义读写访问模式、握有写所有权的租约、单会话句柄与持久化后端契约。
- 注释说明 V1-01 只定义接口与一个本地 JSONL 实现，多进程租约与替代后端后续实现同一契约。

## 关键实现
- `SessionAccess`（L14）：Literal["read", "write"]。
- `SessionLease`（L17-L28）：属性 session_id 与方法 release；注释要求 release 幂等、归属丢失需显式。
- `SessionHandle`（L31-L59）：暴露 session、access、id、header、inherited_event_count；read(offset, length) 返回事件列表，append(events)、flush()、close()。
- `SessionPersistence`（L62-L81）：create(header, inherited_event_count=0) 返回句柄；open(session_id, access="read") 打开句柄；stat(session_id) 返回 SessionStat 或 None；list() 列出全部状态。
- `__all__`（L84-L89）：导出四个协议名。

## 依赖与契约
- 依赖 `.session.Session` 与 `.types`（SessionEvent/SessionHeader/SessionStat）。
- 契约：句柄读偏移以事件条数为单位（offset/length）；open 默认只读；create 支持继承事件数以支持分叉。
- 作为结构化协议，具体实现（本地 JSONL 等）需满足相同签名。

## 风险与边界
- Protocol 无运行时校验，任何属性/签名偏差只能在调用点暴露。
- 接口未声明线程安全与并发语义，多写者互斥依赖 lease 实现。
- 未发现其他显式风险。
