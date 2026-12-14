# tests/v1_06_helpers.py
- sha256: 05b3e988e1335d65a2b844a02ef4df8cad6ec0edd16f9491d0eb6d9d5f973cc0
- category: test
- loc: 96
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为 V1-06 会话契约测试提供共享 fixture 构造器（非测试用例文件）。
- 提供固定四事件的契约会话与两事件的活动会话两种基线。
- 提供注册好会话的 HarnessSessionService 与客户端快照字典构造器。

## 关键实现
- `contract_session`（L7-L34）：id 为 contract-session，依次追加 turn/start(turn=1)、user/message(Hello contract)、assistant/message（含 source kind=model/provider=p/model=m 与 stream 空列表）、ask/request(Continue?)。四次 append 得到 seq=4，与 test_api_contract 对 seq 的断言配套。
- `live_session`（L37-L44）：id 默认 s1，仅追加 turn/start 与 user/message，供需要"活动会话"的用例使用。
- `service_with`（L47-L50）：new HarnessSessionService() 后注册给定会话或 live_session()。
- `client_snapshot`（L53-L96）：构造 contractVersion=1 的客户端快照，五个投影 transcript/sessionList/activeTurn/latestTurn/pendingAsk 分别带 key、stateVersion（transcript 为 2，其余为 1）、viewSchema 与 value；transcript、sessionList 可通过入参覆盖，其余 value 固定为 None。

## 依赖与契约
- 依赖被测模块：bookfriend.harness.api.HarnessSessionService、bookfriend.harness.session.Session/SessionHeader。
- 调用方：test_api_contract.py（contract_session）、test_api_client_stream.py（client_snapshot）、test_api_controller.py（live_session/service_with）、test_api_fastapi.py 与 test_api_mux.py、test_api_reconnect.py（live_session）。
- 事件类型字符串（turn/start、user/message、assistant/message、ask/request）即为会话日志契约。

## 风险与边界
- 非 test_ 前缀文件不被 pytest 收集，但任意签名变更会同时打断多个测试模块。
- 事件负载为手写字典，字段名若与投影实现漂移仅在调用方断言中暴露。
- client_snapshot 固定 stateVersion 组合，投影版本升级需同步修改。
