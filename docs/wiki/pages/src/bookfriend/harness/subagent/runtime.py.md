# src/bookfriend/harness/subagent/runtime.py
- sha256: ed407f4014138c9494761ec2ef871948f1ffe22c304d982f2c85eebb4177eedb
- category: code
- loc: 1585
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 在单进程内维护子 Agent 树：注册/注销活 Agent、名称与路径解析、容量与深度控制（L299-L576）。
- 把一次激活落成持久会话：写 descriptor/start 事件、创建子 Agent、投递任务并登记父会话 catalog（L580-L885）。
- 用 daemon 线程监视子 Agent 空闲，结算出 SubagentResult，并把终结通知回注父 Agent（L889-L1025）。
- 提供父子消息投递、已落盘子 Agent 的恢复、中断、后代列举、重启后的孤儿标记与等待输入（L1058-L1536）。

## 关键实现
- `SubagentRuntime.__init__`（L302-L338）：校验 `max_active_subagents>=1`、`max_depth>=0`，初始化 `_agents/_resident/_slots/_names` 与 RLock 条件变量。
- `root_of`（L397-L412）与 `_exact_live`（L390-L395）：要求调用者是注册表中同一实例，否则抛 `UNAUTHORIZED`。
- `_reserve_slot`（L438-L462）：按 root 维度计活跃子 Agent，超限抛 `ACTIVATION_LIMIT_REACHED`；release 幂等。
- `start_activation`（L580-L632）：校验 provider 只能是 spawn/fork，预留名字与槽位，异常路径回滚 `release_name`。
- `_materialize`（L748-L885）：fork 以 `_completed_turn_prefix`（L92-L99）为种子；依次写 `subagent/descriptor`、`subagent/start`，创建 Agent 后 followup 任务并向父会话追加 `subagent/catalog`。
- `_child_registry`/`_structured_tool`（L697-L746）：有 output_schema 时注册 `structured_output` 工具，参数不合 schema 抛 `INVALID_ARGS`，重复提交抛 `INPUT_CLOSED`。
- `_watch`（L889-L904）/`_settle`（L941-L1000）：空闲且 inbox 无待处理即结算；结算内写 `subagent/end`、释放槽位与名字、dispose 子 Agent 并唤醒等待者。
- `send_message`（L1058-L1118）：目标无 resident 时最多等 `SETTLE_WAIT_SECONDS`（5 秒，L76）再尝试恢复；若收件人正是发送者父节点则置 `omit_closing_text`。
- `_restore`（L1184-L1319）：读 descriptor 校验版本与字段，`persistence.open(access="write")` 冲突时转成 `ACTIVATION_CLOSING`。
- `wait_for_input`（L1457-L1509）：按 root_call_id 记录已见消息 id，0.1 秒粒度轮询条件等待，超时返回 True。
- `recover`（L1404-L1453）：对最后一次 run 无对应 `subagent/end` 的子会话补写 `stopReason=aborted` 的孤儿记录。

## 依赖与契约
- 依赖 `..agent.loop`（Agent/AgentLoop）、`..session`（Session/SessionHeader/SessionPersistence/now_ms）、`..tools`、`.names`、`.types`、`.errors`。
- 事件契约：`subagent/descriptor`（版本固定 3，键白名单见 L47-L59）、`subagent/start`、`subagent/catalog`（`CATALOG_VERSION=3`，L44）、`subagent/end`。
- 对外错误码：`UNKNOWN_PROVIDER`、`DUPLICATE_CHILD`、`DEPTH_EXCEEDED`、`AGENT_NAME_NOT_FOUND`、`ACTIVATION_CLOSING`、`INPUT_CLOSED`、`ACTIVATION_LIMIT_REACHED`。
- 生产装配见 `bookfriend/app/runtime.py`：`BookSessionRuntime.start` 以 `max_active_subagents=4`、`max_depth=MAX_DEPTH` 构造，并注册 session 监听转发给投影服务。

## 风险与边界
- `_settle` 中 dispose、写 `subagent/end`、关闭 handle 均包在空 `except` 里（L974-L994），持久化失败无任何告警。
- `_notify` 整段吞异常（L1017-L1025），父 Agent 可能收不到结算通知而无处感知。
- `recover` 对每条会话 `except Exception: continue`（L1448-L1449），损坏会话被静默跳过且不计数。
- `_descriptor_of` 对 descriptor 字段做严格白名单校验（L1162-L1168），后续新增字段会让旧读取路径报 `NOT_RESUMABLE`。
- `shutdown` 仅 join watcher 5 秒（L1533-L1536），超时后监视线程仍可能存活。
