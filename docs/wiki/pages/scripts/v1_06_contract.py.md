# scripts/v1_06_contract.py

- sha256: a977366d3eab1171949b9545e1d2dbfa81273e077b95ab7a5dc3d66c81b0aca1
- category: code
- loc: 52
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

重新生成 V1-06 机器可读契约夹具：构造一个含 `turn/start`、`user/message`、`assistant/message`、`ask/request` 的固定会话，取 `HarnessSessionService.snapshot` 后用 `write_contract_fixture` 写 `docs/harness-v1/V1-06-contract.json`（L2、L42-L48）。运行 `python scripts/v1_06_contract.py`，打印 `wrote ... seq=...` 并返回 0。

## 关键实现

- `PATH`（L9）：相对路径 `docs/harness-v1/V1-06-contract.json`，即产物位置与文件名契约。
- `contract_session`（L12-L39）：`Session(SessionHeader(id="contract-session", created_at=0))`；依次 append 四类事件，全部显式 `time=0` 以稳定输出：
  - `turn/start`，`{"turn": 1}`（L14）；
  - `user/message`，单文本块 "Hello contract"（L15-L19）；
  - `assistant/message`，含 `turn=1`、`step=1`、`source={"kind":"model","provider":"p","model":"m"}`、空 `stream`（L20-L33）；
  - `ask/request`，`{"question": "Continue?", "options": ["yes", "no"]}`（L34-L38）。
- `main`（L42-L48）：新建 `HarnessSessionService` → `service.register(contract_session())` → `service.snapshot("contract-session")` → `write_contract_fixture(PATH, snapshot)` → 打印 `seq=snapshot["seq"]` → 返回 0（无失败分支）。

## 依赖与契约

依赖 `bookfriend.harness.api` 的 `HarnessSessionService` 与 `write_contract_fixture`（src/bookfriend/harness/api/contract.py L166），以及 `bookfriend.harness.session`；脚本未插入 sys.path，需已安装包或 `PYTHONPATH=src`。写入的是 docs 下的契约夹具（供前端/测试对照），路径相对 cwd，须在仓库根执行；无环境变量、不读写运行时数据、不采集 provenance。

## 风险与边界

- 会话内容与 `time=0` 全部写死在脚本内：事件 schema 或投影规则变化时夹具随之变化，但脚本不会报错或提示"契约已变更"。
- 缺少异常处理与目录创建；`write_contract_fixture` 的路径处理不在本文件内，目标目录不存在时的行为不由本脚本保证。
- 固定 `session_id` 与固定事件序，使输出可复现；代价是产物无法区分由哪次代码状态生成（不含 commit 等标记）。
- 唯一副作用是覆写 docs 下的夹具文件，不触碰 `data/` 与源码。
