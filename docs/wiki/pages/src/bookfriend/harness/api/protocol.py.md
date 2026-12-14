# src/bookfriend/harness/api/protocol.py
- sha256: fa48a61c4c417cc06bd64309bff053ca92679500348f135877c9ae7e8bd43160
- category: code
- loc: 255
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义单 WebSocket 流传输（注释标注 D-04）的 mux 帧词汇：客户端帧 open/accept/cancel，服务端帧 open/item/end/error。
- 提供严格的帧解码（decode_client_frame / decode_server_frame）与帧构造（open_frame / item_frame / end_frame / error_frame）。
- 固化投影 key 合同：基础键 transcript、sessionList、activeTurn、latestTurn、pendingAsk 与扩展键 subagentCatalog、subagentRun、jobCatalog。

## 关键实现
- 常量（L7-L25）：CLIENT_FRAME_TYPES、SERVER_FRAME_TYPES、ERROR_CODES（PROTOCOL_ERROR、STALE_GENERATION、STALE_CURSOR、ACCESS_DENIED、SEQ_GAP、NOT_FOUND）与 PROJECTION_KEYS 并集。
- `ProtocolError`（L28-L33）：携带 code、message、details。
- 校验辅助：`_require_mapping`（L36-L39）要求 Mapping；`_require_str`（L42-L46）要求非空字符串；`_require_int`（L49-L57）拒绝 bool 并要求 >= minimum。
- `decode_client_frame`（L60-L95）：type 必须合法；open 需 streamId/sessionId，afterSeq 可选非负整数，keys 必须是投影 key 列表并保序去重；accept 需 streamId/generation/seq；cancel 仅需 streamId。
- `decode_server_frame`（L98-L175）：open 必带 snapshot 对象；item 必带 patches 数组，逐条要求 key 在 PROJECTION_KEYS 且含 value，可选 repair 布尔；end 的 reason 缺省 "ended"；error 校验 error.code 合法、streamId 可选（缺省空串）、generation 为非负整数。
- `open_frame`（L178-L190）/`item_frame`（L193-L205）/`end_frame`（L208-L218）：直接组装服务端帧；`error_frame`（L221-L238）对不在 ERROR_CODES 内的 code 静默改写为 PROTOCOL_ERROR，details 非 None 时附加。

## 依赖与契约
- 仅依赖 typing（Any、Mapping），无内部模块依赖，是 api 层与客户端之间的协议基线。
- 解码器输出规范化 dict：open 含 type/streamId/sessionId/afterSeq/keys；accept 含 type/streamId/generation/seq；cancel 含 type/streamId。
- 服务端 error 帧结构固定为 {"type": "error", "streamId", "generation", "error": {"code", "message", "details"?}}。

## 风险与边界
- 投影 key 集合封闭：新增投影必须在 PROJECTION_KEYS 登记，否则客户端订阅与服务端 patch 都会被拒。
- error_frame 会把未知错误码改写为 PROTOCOL_ERROR，可能掩盖内部错误码（decode_server_frame 则直接报错）。
- afterSeq 在客户端帧中允许缺省（None），由上层决定基线与恢复行为；协议层不做语义校验。
