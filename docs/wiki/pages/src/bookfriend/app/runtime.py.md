# src/bookfriend/app/runtime.py
- sha256: 6d5cab29eeb841a5357ffabaf5ec9e8c1695dc81ca263cd9385ae606e7f670db
- category: code
- loc: 1556
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 进程级生产装配：书库、JSONL 会话持久化、LLM 路由、后台任务注册表与投影服务（L139-L179）。
- 管理会话全生命周期：定位、按需导入、创建、删除、读句柄注册、journal 派生与启动 bootstrap（L344-L1101）。
- 按会话打开 `BookSessionRuntime`：系统提示、工具注册表、AgentLoop、压缩引擎与子 Agent 树（L1185-L1332）。
- 驱动一次对话轮：刷新提示与内部账本、处理 pending ask、投递用户消息、取消（L1498-L1548）。

## 关键实现
- `ProductionHarness.__init__`（L142-L179）：持久化根为 `root/harness/sessions`；读取 `BOOKFRIEND_JOB_LIMIT`（64）、`BOOKFRIEND_TEMPERATURE`（0.5）、`BOOKFRIEND_MAX_OUTPUT_TOKENS`（4096）、`BOOKFRIEND_TIME_BUDGET_S`（180）、`BOOKFRIEND_ENABLE_RESEARCH`。
- `_resolve_alias`（L212-L224）与 `_save_model_alias`（L194-L210）：优先 `BOOKFRIEND_MODEL`，其次 settings.json；落盘走临时文件加 `os.replace`，失败只写 warning 日志。
- `_register_routes`（L249-L265）/`_build_route_plan`（L267-L290）：按 `MODELS` 去重 provider 注册 responses 与 `-chat` 适配器，`{PROVIDER}_PROTOCOL` 决定优先顺序，无可用 provider 时退回 `missing` 路由。
- `set_model`（L307-L340）：任一 runtime busy 即抛 `SessionBusy`；切换后关闭全部 runtime 并重建读句柄，使下一轮按新模型从日志重开。
- `book_sessions`（L504-L579）：活跃会话直接对 live events 投影，避免冷读合成 interrupted；`answered_count` 叠加 `_legacy_answered_count`（L106-L129）基线。
- `delete_session`（L628-L679）：同一临界区内检查 busy、置 `_deleting`、弹出 runtime 与读句柄，随后先写 `.deleted` 墓碑再 unlink。
- `journal_entries`（L681-L906）：由事件流派生逐轮 question/answer/tools/status，并生成最多 8 条语料锚点；按 `corpus_fingerprint` 过滤失效轮。
- `clear_pending_asks`（L1020-L1101）：为书内会话补写 `ask/resolved`，对尚未导入的 legacy 会话按需导入后再清理。
- `BookSessionRuntime.start`（L1215-L1285）：挂载 novel pack、注册 `novel-turn-state` 上下文、构造 `BasicCompactionEngine`（窗口 650k、阈值 0.8、保留 120k）与 `SubagentRuntime`。
- `_research`（L1442-L1496）：以 `RESEARCH_TOOLS`（L76-L84）过滤启动 spawn 子 Agent，`activation.wait(90)` 后 dispose，异常转成 `available: false` 文案。
- `submit`（L1504-L1537）：非 idle 抛 `SessionBusy`；先 resolve pending ask、刷新 system 段与 `_fresh_state`（L1415-L1429），写 `legacy/turn-meta` 后 followup。

## 依赖与契约
- 依赖 `novel_harness`（Book/MODELS/get_model）、`bookfriend.app.legacy`（`read_legacy_sessions`/`import_session`/`_read_json`）以及 `harness` 的 llm/session/subagent/compaction/jobs/domain 子包。
- 事件类型契约：`turn/start`、`turn/end`、`ask/request`、`ask/resolved`、`citation/attached`、`legacy/turn-meta`、`legacy/import`、`subagent/*`。
- 由 `bookfriend/server.py` 经 `compose_app` 构造并通过 `create_production_router` 暴露；`SessionBusy` 是 API 层 409 的直接来源。
- 会话 header metadata 键：`bookId`、`title`、`corpusFingerprint`、`legacy`。

## 风险与边界
- `end_replace` 在 finally 中再次 `_replacing.discard`（L435-L437），与 L420-L421 重复释放，目前仅靠集合幂等掩盖。
- `_locate` 会遍历整库 legacy 会话（L465-L470），书多时放大磁盘 IO。
- `_build_profile_async` 与知识失效等失败只记日志，不向调用方回传错误。
- `_research` 固定等待 90 秒，超时即 dispose，长任务无处续跑。
- 未发现其他显式风险。
