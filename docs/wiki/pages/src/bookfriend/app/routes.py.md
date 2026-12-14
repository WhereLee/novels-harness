# src/bookfriend/app/routes.py
- sha256: 704556c413173aa46cd34a0383162b550d14f392575f6cc2e6e90de0001631c2
- category: code
- loc: 111
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 在 harness 投影 API 之上提供生产环境 HTTP 路由（消息提交、取消、会话增删查、模型列表与选择）。
- 把 ProductionHarness 抛出的领域异常统一映射为 HTTP 状态码。
- 作为 create_production_router 工厂返回 APIRouter。

## 关键实现
- `submit_message`（L20-L51）：text 去空白后为空报 400；clientMessageId 仅接受非空 str；SessionBusy→409、KeyError/SessionNotFoundError→404、ValueError→400、CorruptSessionError→500、其余 SessionError→409（注释：租约/归属冲突是瞬时冲突）、RuntimeError→503；成功返回 accepted 与会话 id。
- `cancel_turn`（L53-L59）：KeyError/SessionValidationError 映射 404，返回 cancelled 布尔。
- `list_sessions`（L61-L68）：按 book_id 列会话；KeyError→404、CorruptSessionError→500。
- `create_session`（L70-L78）：title 从可选 body 取字符串；KeyError→404、SessionBusy→409。
- `delete_session`（L80-L90）：校验失败→404；SessionBusy→409；删除结果为假时 404；成功返回 deleted 与 sessionId。
- `list_models`（L92-L94）：直接返回 models_overview。
- `select_model`（L96-L106）：alias 去空白后为空报 400；SessionBusy→409、ValueError→400。

## 依赖与契约
- 依赖 fastapi（APIRouter/HTTPException/JSONResponse）与 bookfriend.app.runtime（ProductionHarness/SessionBusy）、bookfriend.harness.session.types（CorruptSessionError/SessionError/SessionNotFoundError/SessionValidationError）。
- 路由契约：POST `/api/harness/sessions/{session_id}/messages|cancel`、GET/POST `/api/harness/books/{book_id}/sessions`、DELETE `/api/harness/sessions/{session_id}`、GET `/api/models`、POST `/api/models/select`。
- 请求体为裸 dict，非 pydantic 模型。

## 风险与边界
- body 声明为 dict，若客户端发送非对象 JSON 会得到 FastAPI 422 而非本文件的错误码。
- CorruptSessionError 返回 500 并带内部错误文本，可能暴露路径等细节。
- 未发现其他显式风险。
