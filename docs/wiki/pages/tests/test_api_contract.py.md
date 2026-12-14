# tests/test_api_contract.py
- sha256: 2f59473c002a5097bfe13fdf7fa8d5ab1ae9c191ac74052299c69a063d7eb417
- category: test
- loc: 102
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以 docs/harness-v1/V1-06-contract.json 为基准，校验序列化契约快照与代码生成结果完全一致。
- 覆盖投影声明（stateVersion/viewSchema）、扩展归属（jobs/activations）与错误码全集。
- 覆盖客户端/服务端帧可解码，以及 ProjectionStream 应用帧后的状态与补丁效果。
- 覆盖快照值为投影视图（transcript/activeTurn/pendingAsk）。

## 关键实现
- `_fixture`（L19-L22）：以相对路径 open 读取契约 JSON，隐含依赖当前工作目录为仓库根。
- `test_fixture_matches_generated_snapshot`（L25-L32）：注册 contract_session() 后取 snapshot，断言 contractVersion 等于 CONTRACT_VERSION、fixture 等于 build_contract_fixture(snapshot)、且 snapshot["seq"] 为 4。
- `test_projection_metadata_and_extensions`（L35-L56）：五个投影键齐全，各自 stateVersion 与 viewSchema 形如 "<key>.v<n>"；extensions 等于 EXTENSIONS，jobs.owner 为 V1-09、activations.owner 为 V1-08。
- `test_fixture_frames_are_decodable`（L59-L76）：逐帧 decode_client_frame/decode_server_frame 且类型回读一致；item 帧首个 patch 的 stateVersion=2、viewSchema="transcript.v2"；patchShape.type 为 "item"；errors 等于排序后的 ERROR_CODES。
- `test_fixture_frames_are_client_applicable`（L79-L92）：ProjectionStream("st1") 打开首帧并 accept 后 state 为 "live"，transcript 首消息 role 为 user；应用 item 帧返回 "applied"、transcript 重置为空、last_seq 为 5。
- `test_snapshot_values_are_projection_views`（L95-L102）：transcript 首条 role=user、activeTurn.status=running、pendingAsk.question="Continue?"。

## 依赖与契约
- 被测模块：bookfriend.harness.api 的 CONTRACT_VERSION/ERROR_CODES/EXTENSIONS/HarnessSessionService/ProjectionStream/build_contract_fixture/decode_client_frame/decode_server_frame。
- fixture 来源：tests/v1_06_helpers.py 的 contract_session（四事件、seq 4）与磁盘文件 docs/harness-v1/V1-06-contract.json。

## 风险与边界
- 契约 JSON 用相对路径打开（L21），CWD 不是仓库根时直接失败。
- fixture 与生成逻辑必须逐字节等价，任何字段顺序或新增键都会触发整体相等失败。
- 断言硬编码 seq 4/5、stateVersion 2 等数值，契约升级需同步多处。
