# src/bookfriend/harness/api/subagent.py
- sha256: a107f70f11e60095fa6a65e91b7ea249488426075f870ad3b26f0a0765710aad
- category: code
- loc: 266
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现 subagent 控制面：把 SubagentRuntime 的子代理树绑定到 HTTP 路由（列表、投递消息、中断）。
- 提供 SubagentControlService，将根会话与子代理视图、运行时容量与诊断合成为列表响应。
- 提供 tree_authorizer：owner 专用、沿会话祖先链回溯到根的授权器。

## 关键实现
- `_STATUS_BY_CODE`（L19-L31）：错误码到 HTTP 状态映射（404/403/409/400/429）；`_error`（L34-L37）统一 {"error": {"code", "message"}} 响应体。
- `tree_authorizer`（L40-L63）：principal 必须为 "owner" 且 resource 以 "session:" 开头；沿 parent_of 链上溯，KeyError 返回 False，seen 集合防环，链终点为 None 才放行。
- `SubagentControlService.__init__`（L69-L79）：持有 runtime 与 HarnessSessionService，注册 runtime.add_session_listener 以便子会话出现时自动 service.register；close 置 _closed 并退订。
- `bind_root`（L86-L88）/`unbind_root`（L90-L92）/`_root`（L98-L105）：维护 session_id 到根 Agent 的映射，未绑定抛 ServiceError("NOT_FOUND")。
- `_run_view`（L107-L116）：从子会话快照的 "subagentRun" 投影取运行视图，缺失或非 dict 返回 None；`_lineage`（L118-L120）取 list_descendants 的成员 id 集合。
- `list_view`（L122-L156）：合并 descendants 与 capacity；每个成员取 live_agent 与运行视图，status 为 running/inactive，activationStatus 为 live/orphaned/settled（orphaned 判定为 status=="aborted" 且 diagnostic 以 "orphaned" 开头）；输出 running/limit/agents/diagnostics。
- `prompt`（L158-L173）：校验 agent、message 非空，delivery 仅 steer/queue；经 runtime.send_message 发送单个 text 块，返回 messageId。
- `interrupt`（L175-L187）：resolve_name 得到 target_id；仅当 target_id 在 list_descendants 成员内才执行 runtime.interrupt(target_id, {"kind": "user"})，否则抛 SubagentError("AGENT_NAME_NOT_FOUND")。
- `register_subagent_routes`（L190-L259）：`check` 先做 authorize(read/write)，control 未配置返回 404 NOT_CONFIGURED；`failure` 把 ServiceError/SubagentError 按映射转状态码，未知码记录 warning 后回 500 INTERNAL；注册 GET /api/harness/sessions/{session_id}/subagents、POST .../subagents/prompt、POST .../subagents/interrupt 三个路由。

## 依赖与契约
- 依赖 fastapi（APIRouter、JSONResponse）、`..agent.loop.Agent`、`..subagent`（SubagentError、SubagentRuntime）、`.controller`（HarnessSessionService、ServiceError）。
- runtime 契约：add_session_listener、list_descendants(root_id) -> (members, diagnostics)、capacity_of(root)、live_agent(id)、send_message(root, agent, blocks, delivery=...)、resolve_name、interrupt(id, reason)。
- 投影契约：子会话快照需含 key 为 "subagentRun" 的投影条目。

## 风险与边界
- `_lineage` 的第二个参数 target_id 未在函数体内使用；interrupt 的成员校验依赖 list_descendants 的实时结果，若目标在解析后退出树则报 AGENT_NAME_NOT_FOUND。
- 未映射的子代理错误码统一回 500 INTERNAL，客户端无法区分具体原因。
- list_view 中 live_agent 为 None 时即使最近运行成功也标记 settled/inactive，状态粒度受运行时实现约束。
