# src/bookfriend/harness/api/__init__.py
- sha256: d8d5ae4b4ba481707fe632f1e0e5ec043dc322c29cb452874578516319311745
- category: code
- loc: 71
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 harness API 层门面，聚合契约生成、会话服务、作业路由、多路复用协议、帧编解码、流状态机与子代理控制。
- 统一对外导出 wire 层常量与错误码，供客户端测试与服务端共用同一词表。
- 用 `__all__` 固定 32 个公开符号，覆盖帧工厂函数与路由注册函数。

## 关键实现
- 契约（L3-L12）：`CONTRACT_VERSION`、`EXTENSIONS`、`build_contract_fixture`、`patch_entries`、`projection_entries`、`snapshot_contract`、`view_schema`、`write_contract_fixture`。
- 服务与作业（L13-L14）：`HarnessSessionService`、`ServiceError` 与 `JobControlService`、`register_job_routes`。
- 多路复用与流（L15、L31）：`MuxConnection`、`StreamHandle`、`ProjectionStream`、`StreamProtocolError`。
- 协议词表（L16-L30）：`BASE_PROJECTION_KEYS`、`CLIENT_FRAME_TYPES`、`ERROR_CODES`、`EXTENSION_PROJECTION_KEYS`、`PROJECTION_KEYS`、`SERVER_FRAME_TYPES`、`ProtocolError` 与 `decode_client_frame`/`decode_server_frame`/`end_frame`/`error_frame`/`item_frame`/`open_frame`。
- 子代理（L32-L36）：`SubagentControlService`、`register_subagent_routes`、`tree_authorizer`。
- `__all__`（L38-L71）：按字母序排列的 32 个名字。

## 依赖与契约
- 内部相对导入，导入本模块即加载 contract/controller/jobs/mux/protocol/stream/subagent 七个模块。
- 帧词表与错误码在此集中再导出，意味着协议契约（帧类型、投影键、错误码）以 `protocol.py` 为唯一来源。
- 使用方：`tests/test_api_client_stream.py`、`tests/test_api_contract.py`、`tests/test_api_mux.py`、`tests/test_api_reconnect.py` 等直接 `from bookfriend.harness.api import ...`。
- 未导出 `create_router`（位于 `api/fastapi.py`），FastAPI 装配须直接引用该子模块；`app/runtime.py` L36 亦直接引用 `api.controller`。

## 风险与边界
- 门面聚合了服务、协议与路由函数，导入成本较高且耦合面宽，任一子模块导入期错误会整体失败。
- `HarnessSessionService` 与 `JobControlService`、`SubagentControlService` 三个服务对象并列导出，读者容易误判依赖方向。
- 本文件不含逻辑，未发现显式风险。
