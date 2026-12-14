# src/bookfriend/harness/api/fastapi.py
- sha256: fa3b589581f6cddab25aa450144cc396b8fc7d976c3e6eeb76cf8e9912fb5de9
- category: code
- loc: 197
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把 harness 的会话投影服务与多路复用连接适配为 FastAPI 路由。
- 暴露会话快照、投影分页（HTTP）与 `/api/remote.mux`（WebSocket）三类接口。
- 提供 `create_app` 组装独立 FastAPI 应用。

## 关键实现
- `_default_principal`（L27-L29）：默认主体固定为 "owner"，注释说明线路不携带身份，仅可信中间件可解析主体。
- `create_router`（L32-L172）：注册子代理与任务路由（L42-L43）；`record`（L45-L51）吞掉 trace 异常；`require_read`（L53-L55）做读权限校验并抛 403。
- 会话快照 `session_snapshot`（L57-L63）：ServiceError 统一映射 404。
- 分页 `session_page`（L65-L108）：校验 streamId 非空、generation 非负、keys 必须属于 PROJECTION_KEYS 并去重保序；ServiceError 按 STALE_CURSOR→409、NOT_FOUND→404、其余 400 映射；返回 item_frame 并强制 `repair=True`。
- WebSocket `remote_mux`（L110-L170）：用 asyncio.Queue 作 outbox，通过 service.subscribe 的线程安全回调 call_soon_threadsafe 推送；sender 任务负责发送；收帧异常时注入 `__invalid__` 帧后断开；finally 中退订、发送 close 帧、以 None 哨兵停止 sender，5 秒超时后取消任务。
- `create_app`（L175-L189）：构造 FastAPI 应用并挂载上述路由。

## 依赖与契约
- 依赖 fastapi（APIRouter/FastAPI/HTTPException/WebSocket/WebSocketDisconnect/JSONResponse）。
- 依赖同包 controller（HarnessSessionService、ServiceError）、mux（MuxConnection）、protocol（PROJECTION_KEYS、item_frame）、jobs 与 subagent 的路由注册函数。
- HTTP 契约：GET `/api/harness/sessions/{session_id}`、GET `.../pages?streamId&generation&afterSeq&keys`；错误码 400/403/404/409。

## 风险与边界
- 主体解析默认恒为 "owner"，若部署方未提供 principal_resolver，WebSocket 与 HTTP 权限边界等同单用户。
- sender 内部捕获所有异常并尝试关闭 socket，排障信息可能被吞没。
- unsubscribe 与 sender 的生命周期依赖 asyncio 单事件循环，跨线程调用 emit_all 的正确性依赖 service.subscribe 的线程语义（本文件未定义）。
