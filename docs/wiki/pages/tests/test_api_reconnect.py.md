# tests/test_api_reconnect.py
- sha256: 783117211e1b0fe9ea01304580c1cf794310d5ccfce85d26597f19ee3728c089
- category: test
- loc: 135
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖客户端/服务端帧的解码协议校验与错误清单。
- 验证重连后 ProjectionStream 的 generation 切换：pending 期间保留已接受状态，接受后刷新到最新 seq。
- 验证重连后继续接收新提交事件。

## 关键实现
- `test_protocol_rejects_bad_client_frames`（L18-L32）：空帧、未知类型、open 缺字段、空 sessionId、负 afterSeq、未知 keys、keys 类型错、generation 为布尔、空 streamId cancel 共 9 例抛 ProtocolError。
- `test_protocol_server_frame_validation`（L34-L67）：error_frame 正常解码；未知错误码、非 error 类型却按 error 解码、generation 为字符串或缺失的 error 帧均抛 ProtocolError。
- `test_reconnect_generation_switch_preserves_and_refreshes_state`（L69-L135）：首个连接 stream 应用一条 user/message 后 last_seq 记为 live_seq；first.close() 后新连接重新 open，`stream.open` 期间 last_seq 保持 live_seq（已接受值仍可见），accept 后 generation 切换到新连接且 last_seq 等于 session.seq；applied.sessionList.message_count>=1；再追加事件后新帧 item 仍可应用。

## 依赖与契约
- 依赖 bookfriend.harness.api（HarnessSessionService、MuxConnection、ProjectionStream、ProtocolError、decode_client_frame、decode_server_frame、error_frame）与 `v1_06_helpers.live_session`。
- 客户端帧契约：open{streamId, sessionId, afterSeq>=0, keys 白名单}、accept{streamId, generation:int, seq}、cancel{streamId 非空}。
- 服务端帧契约：error 帧必须携带 int 型 streamId/generation 与合法 code。

## 风险与边界
- 依赖 live_session 的初始 seq=2 与 five 投影中 sessionList 字段（message_count），helper 变更会破坏断言。
- 重连语义断言 `stream.open` 不清空已接受值，属于协议实现细节，重构可能触发。
- 未覆盖重连时游标超前（需修复读）的组合路径（该分支在其他文件覆盖）。
