# tests/test_api_fastapi.py
- sha256: 9ca739d7b05967406ea803d966f115d752c502871a3bd6c8fb8501056d429690
- category: test
- loc: 234
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 FastAPI 传输层：单次快照/分页查询的状态码与错误映射。
- 验证分页修复补齐增量缺口（5 个补丁）后投影流回到 live。
- 验证非 owner 主体访问返回 403。
- 验证 WebSocket /api/remote.mux 的 open/accept/推送/cancel、trace 钩子与协议错误帧。

## 关键实现
- `_app_with`（L19-L22）：注册单个会话并用 TestClient 包装 create_app。
- `test_unary_snapshot_and_missing_session`（L25-L32）：GET 快照 200，seq=2 且含 transcript；未知会话 404。
- `test_unary_page_stale_cursor_is_conflict`（L35-L63）：afterSeq=0 返回 repair=True 的 item；afterSeq=99 为 409；afterSeq=-1 为 400；缺 streamId/generation 为 422；未知 keys 为 400。
- `test_unary_page_repairs_a_gapped_stream`（L66-L131）：客户端流只应用了第二条 item 进入 gap；仅请求 transcript 时 repair 抛 PROTOCOL_ERROR 且状态保持 gap；全量分页给出 5 个补丁，repair 后 state=live、last_seq=session.seq，transcript 末条为 "two"。
- `test_unary_read_denied_for_non_owner`（L134-L141）：http_principal="guest" 时快照与分页均 403。
- `test_websocket_open_accept_push_cancel`（L144-L183）：无额外客户端帧时，追加事件即推送 item（seq=session.seq、含 transcript 补丁）；cancel 收到 end/cancelled。
- `test_websocket_trace_hook_records_frames`（L186-L225）：trace 回调须记录 in/open、in/accept、out/open、out/item、out/end。
- `test_websocket_protocol_error_frame`（L228-L234）：未知帧类型返回 error/PROTOCOL_ERROR。

## 依赖与契约
- 依赖 fastapi.testclient.TestClient 与 bookfriend.harness.api.fastapi.create_app；服务层 HarnessSessionService、MuxConnection、ProjectionStream、decode_server_frame、StreamProtocolError。
- HTTP 契约：GET /api/harness/sessions/{id}、GET .../pages（streamId、generation、afterSeq、keys 参数）、WebSocket /api/remote.mux。
- 使用 `v1_06_helpers.live_session` 构造 seq=2 的会话；无独立数据库或端口。

## 风险与边界
- 断言固定 5 个补丁数量与 repair=True 行为，投影键集合增加会导致该计数变化。
- 依赖 TestClient 的同步 WebSocket 行为与 FastAPI 版本；升级可能改变异常转状态码。
- 未覆盖鉴权在 WebSocket 路径上的拒绝分支与多客户端并发推送。
