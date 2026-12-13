# P7 跨语言契约证据（2026-12-13）

- 向量一致性：Java `HmacCanonicalTest` 与 Python `tests/test_contract_c0_vectors.py` 断言同一 canonical 串与 WS 签名 `db0144184012b8f5f4ba9eea30649d3184e0feea3023308b3b5bb5ed65a56c43`；query 顺序、body 参与、method 大写均有反例；C2 上下文签名（裸 HMAC）向量 `d4eea4a936fc5077e570ef94f2e98b4041d137d53eb77fa6dfcaf63af5dc2e02` 两端一致。
- 真实进程互通：服务器上 `python:3.12-slim` 启动真实 `bookfriend.server:app`（开启 `BOOKFRIEND_INTERNAL_AUTH_SECRET`），Java 21 Maven 容器运行 `PythonLiveContractTest`：
  - Java 签名的 GET `/api/does-not-exist?probe=1` → Python 通过 HMAC 后返回 404；
  - 篡改签名 → 401；时间戳过期 → 401；
  - `Tests run: 1, Failures: 0`，BUILD SUCCESS。
- CI：`.github/workflows/foundation.yml` 新增 `cross-language` job（Python 3.12 启动真实服务 + Java 21 发签名请求）与 surefire 报告上传。
- 向量测试：Python 侧 `tests/test_contract_c0_vectors.py` 4/4。
- 说明：Python 侧 C1 用量上报、C2 身份校验/过滤、C3 导入端点仍属垂直侧实现，未在本次治理中改变行为；按架构 §9/§15，它们是生产合并 gate 项。
