# src/bookfriend/harness/api/mux.py
- sha256: a2b1b9f444df9dbedf2a0db944b91ce6b8edae275cc1656141154410d8a4ae1f
- category: code
- loc: 273
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现服务端 mux 连接 MuxConnection：在 HarnessSessionService 之上服务一条逻辑 WebSocket 连接上的多个流（stream）。
- 处理 open / cancel / accept 客户端帧，维护每条流的基线 seq、订阅 keys 与最近补丁条目。
- 在会话事件提交后（emit / emit_all）向已接受的流推送增量 item 帧，并处理会话消失、读模型回退等终止场景。

## 关键实现
- `StreamHandle`（L19-L28）：流状态，含 stream_id、session_id、generation、keys、last_entries、baseline_seq、last_seq、accepted；类注释明确连接非线程安全，须单线程驱动。
- `MuxConnection.__init__`（L37-L45）：从 service.next_generation() 取本连接代次，所有流共享；`handle`（L58-L70）先解码客户端帧，ProtocolError 以空 streamId 返回错误帧，再分发 open / cancel / accept。
- `_open`（L72-L126）：以 action="stream" 做授权（失败 ACCESS_DENIED）；同 id 重复 open 报 PROTOCOL_ERROR；先取 snapshot，afterSeq 超前报 STALE_CURSOR；keys 非空时过滤 snapshot 的 projections；建立 handle（baseline_seq=last_seq=snapshot.seq），返回 open_frame。
- `_cancel`（L128-L135）：移除流并返回 reason="cancelled" 的 end 帧，未知流报 NOT_FOUND。
- `_accept`（L137-L165）：未知流 NOT_FOUND；帧代次与连接代次不符报 STALE_GENERATION；重复 accept 报 PROTOCOL_ERROR；accept.seq 必须等于 baseline_seq，否则 STALE_CURSOR；通过后置 accepted=True。
- `_end_session`（L167-L178）：为指定会话的全部流产出 end 帧并移除。
- `emit`（L180-L227）：会话不存在则整体 session-ended；仅对 accepted 流调用 patches_since，NOT_FOUND 结束会话、STALE_CURSOR 以 reason="resync" 结束该流（注释 L203-L205 说明让客户端重建基线），其他 ServiceError 回错误帧；对每个 (seq, patches) 更新 last_entries / last_seq 并产出 item 帧。
- `emit_all`（L229-L239）：对全部已知会话 emit，并结束已不在 service 中的会话流；`read_page`（L241-L262）经 service.read_page 组装 repair=True 的 item 帧；`close`（L264-L270）对所有流返回默认 reason="carrier-lost" 的 end 帧并清空。

## 依赖与契约
- 依赖 `.controller`（HarnessSessionService、ServiceError）与 `.protocol`（ProtocolError、decode_client_frame、end_frame、error_frame、item_frame、open_frame）。
- 客户端帧协议：open/accept 携带 streamId、sessionId、generation、seq/afterSeq、keys；服务端返回 open/item/end/error 帧。
- 授权动作字符串为 "stream"；会话资源标识由 controller 拼成 "session:<id>"。

## 风险与边界
- 非 accepted 流不会收到 emit 帧，客户端必须先 accept 才能进入增量阶段。
- STALE_CURSOR 被设计成 resync（断流重连）而非错误，客户端若不处理 end(cause=resync) 会静默丢更新。
- 每连接一个 generation，accept 帧代次不匹配即拒绝，跨重连复用旧帧会失败。
